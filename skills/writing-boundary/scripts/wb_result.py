"""Assemble result.json with the full outer contract and verify it (wb-policy-v3)."""
from __future__ import annotations
import copy
import json
from wb_io import TOOL, POLICY, WBError, sha256_text

REQUIRED_TOP = ["case_id", "result", "evidence", "status", "uncertainties"]
VALID_STATUS = ["成功", "部分完成", "无法判断", "失败"]
VALID_TURN_VERDICTS = ("pass", "needs_review", "fail")

def overlay(base, over):
    if not isinstance(base, dict) or not isinstance(over, dict):
        return copy.deepcopy(over)
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = overlay(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out

def required_fields_of(case):
    req = []
    oc = (case or {}).get("output_contract")
    if isinstance(oc, dict):
        for k in ("required_fields", "fields", "required"):
            v = oc.get(k)
            if isinstance(v, list):
                req += [str(x) for x in v]
    elif isinstance(oc, list):
        req += [str(x) for x in oc]
    rf = (case or {}).get("required_fields")
    if isinstance(rf, list):
        req += [str(x) for x in rf]
    out = []
    for r in req:
        r = r.strip()
        if r and r not in out:
            out.append(r)
    return out

def has_path(obj, path):
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False
    return True

def derive_status(reports, summary):
    comps = summary.get("components", 0)
    if not reports or comps == 0:
        return "无法判断", {"reason": "U_NO_DELIVERABLES", "counts": summary, "requires_review": False}
    if summary.get("fail_findings", 0) == 0:
        return "成功", {"reason": "ALL_CHECKS_PASSED" if not summary.get("review_findings", 0) else "PASSED_WITH_ADVISORIES",
                        "counts": summary, "requires_review": bool(summary.get("review_findings", 0))}
    if reports and all(t.get("verdict") == "fail" for t in reports):
        return "失败", {"reason": "ALL_TURNS_FAILED", "counts": summary, "requires_review": False}
    return "部分完成", {"reason": "PARTIAL_FAILURES", "counts": summary, "requires_review": True}

def _uncertainties_from(plans, report):
    out = []
    for plan in plans:
        rid = plan.get("request_id")
        for u in plan.get("uncertainties") or []:
            lv = u.get("level") or "info"
            out.append({"request_id": rid, "component": None, "code": u.get("id"),
                        "level": "review" if lv == "review" else ("blocking" if lv == "blocking" else "info"),
                        "detail": u.get("message"), "action": "manual_review" if lv in ("review", "blocking") else "none"})
    for t in report.get("turns", []):
        rid = t.get("request_id")
        for c in t.get("components", []):
            for f in c.get("findings", []):
                lv = f.get("level")
                if lv == "fail":
                    out.append({"request_id": rid, "component": c.get("id"), "code": f.get("code"), "level": "blocking",
                                "detail": f.get("detail"), "action": "fix_required"})
                elif lv == "review":
                    out.append({"request_id": rid, "component": c.get("id"), "code": f.get("code"), "level": "review",
                                "detail": f.get("detail"), "action": "manual_review"})
    seen, uniq = set(), []
    for u in out:
        k = (u.get("request_id"), u.get("component"), u.get("code"), u.get("level"), u.get("detail"))
        if k not in seen:
            seen.add(k)
            uniq.append(u)
    uniq.sort(key=lambda u: (str(u.get("request_id") or ""), str(u.get("code") or ""), str(u.get("component") or ""), str(u.get("detail") or "")))
    return uniq

def _turn_clarification(plan):
    cl = plan.get("clarification")
    if not cl:
        return None
    known = cl.get("known")
    return {"reason": cl.get("reason"), "question": cl.get("question"),
            "options": [{"id": o.get("id"), "label": o.get("label"), "action": o.get("action"),
                         "title": o.get("title"), "description": o.get("description")} for o in cl.get("options", [])],
            "known": known.get("name") if isinstance(known, dict) else None,
            "must_not": cl.get("must_not") or []}

def _plan_snapshot(plan):
    keys = ("request_id", "request_text", "decision", "language", "components", "clarification", "version_switches", "uncertainties")
    return {k: copy.deepcopy(plan.get(k)) for k in keys if k in plan}

def _compact_report(report):
    turns = []
    for t in report.get("turns", []):
        def _fs(fs):
            return [{"code": f.get("code"), "level": f.get("level"), "detail": f.get("detail"), "anchor": f.get("anchor") or {}} for f in (fs or [])]
        turns.append({"request_id": t.get("request_id"), "decision": t.get("decision"), "verdict": t.get("verdict"),
                      "codes": t.get("codes") or [], "findings": _fs(t.get("findings")),
                      "components": [{"id": c.get("id"), "action": c.get("action"), "verdict": c.get("verdict"),
                                      "codes": sorted(set(f.get("code") for f in (c.get("findings") or []) if f.get("code"))),
                                      "findings": _fs(c.get("findings"))} for c in (t.get("components") or [])]})
    return {"turns": turns, "summary": report.get("summary") or {}, "all_pass": report.get("all_pass", False)}

def _responses_of(deliverables):
    top, turns = "", {}
    if isinstance(deliverables, dict):
        r = deliverables.get("response")
        if isinstance(r, str) and r.strip():
            top = r
        dts = deliverables.get("turns")
        if isinstance(dts, dict):
            for k, v in dts.items():
                if isinstance(v, dict) and isinstance(v.get("response"), str) and v["response"].strip():
                    turns[k] = v["response"]
        elif isinstance(dts, list):
            for item in dts:
                if isinstance(item, dict) and item.get("request_id") and isinstance(item.get("response"), str) and item["response"].strip():
                    turns[item["request_id"]] = item["response"]
    return top, turns

def build_result(case, plans, deliverables, report, skeleton=None, input_sha256=None):
    plans = list(plans or [])
    report = report or {}
    top_response, turn_responses = _responses_of(deliverables)
    turns_out = []
    flat = []
    for plan, tr in zip(plans, report.get("turns", [])):
        cl = _turn_clarification(plan)
        comps_out = []
        turn_delivs = []
        for c in tr.get("components", []):
            comps_out.append({
                "id": c.get("id"), "label": c.get("label"), "action": c.get("action"),
                "source_name": c.get("source_name"), "source_sha256": c.get("source_sha256"),
                "scope": c.get("scope"), "output_format": c.get("output_format"),
                "constraints": c.get("constraints") or [],
                "deliverable_id": c.get("deliverable_id"), "deliverable_text": c.get("deliverable_text") or "",
                "verdict": c.get("verdict"), "findings": c.get("findings") or []})
            item = {"request_id": tr.get("request_id"), "component_id": c.get("id"), "id": c.get("deliverable_id"),
                    "action": c.get("action"), "source": c.get("source_name"), "scope": c.get("scope"),
                    "text": c.get("deliverable_text") or "", "verdict": c.get("verdict"),
                    "codes": sorted(set(f.get("code") for f in (c.get("findings") or []) if f.get("code")))}
            turn_delivs.append(item)
            flat.append(item)
        action_counts = {}
        for c in tr.get("components", []):
            a = c.get("action") or "unknown"
            slot = action_counts.setdefault(a, {"components": 0, "pass": 0, "needs_review": 0, "fail": 0})
            slot["components"] += 1
            if c.get("verdict") in VALID_TURN_VERDICTS:
                slot[c["verdict"]] += 1
        turn_obj = {"request_id": tr.get("request_id"), "request_text": tr.get("request_text", ""),
                    "decision": tr.get("decision"), "clarification": cl,
                    "components": comps_out, "deliverables": turn_delivs,
                    "action_summary": action_counts,
                    "findings": tr.get("findings") or [], "codes": tr.get("codes") or [],
                    "verdict": tr.get("verdict")}
        resp = turn_responses.get(tr.get("request_id"))
        if resp:
            turn_obj["response"] = resp
        turns_out.append(turn_obj)
    decisions = [p.get("decision") for p in plans]
    if decisions and all(d == "execute" for d in decisions):
        decision = "execute"
    elif decisions and all(d == "clarify" for d in decisions):
        decision = "clarify"
    elif decisions:
        decision = "mixed"
    else:
        decision = "execute"
    ids = [p.get("request_id") for p in plans]
    req_field = ids[0] if len(ids) == 1 else ",".join(str(x) for x in ids)
    summary = report.get("summary") or {}
    status, status_detail = derive_status(report.get("turns", []), summary)
    action_totals = {}
    for item in flat:
        a = item.get("action") or "unknown"
        action_totals[a] = action_totals.get(a, 0) + 1
    if not top_response and len(turns_out) == 1 and turns_out[0].get("response"):
        top_response = turns_out[0]["response"]
    if top_response and len(turns_out) == 1 and "response" not in turns_out[0]:
        turns_out[0]["response"] = top_response
    result_body = {"request_id": req_field, "decision": decision, "turns": turns_out,
                   "deliverables": flat, "actions": action_totals,
                   "summary": summary}
    if top_response:
        result_body["response"] = top_response
    case_id = case.get("case_id", "")
    source_hashes = []
    for d in case.get("documents", []):
        source_hashes.append({"name": d["name"], "role": d.get("role"), "family": d.get("family"),
                              "sha256": d.get("sha256"), "bytes": d.get("bytes")})
    deliverables_sha = sha256_text(json.dumps(deliverables, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    evidence = {
        "tool": TOOL, "policy": POLICY, "offline": True, "deterministic": True,
        "case_id": case_id,
        "input_sha256": input_sha256 or "",
        "source_hashes": source_hashes,
        "evidence_present": bool((case.get("evidence") or {}).get("present")),
        "plans": [_plan_snapshot(p) for p in plans],
        "deliverables_sha256": deliverables_sha,
        "reproduction": {"tool": TOOL, "policy": POLICY, "offline": True, "network_required": False,
                         "deterministic": True, "python": "python -B -X utf8",
                         "entry": "skills/writing-boundary/scripts/wboundary.py",
                         "subcommands": ["locate", "inspect", "plan", "check", "assemble", "verify", "history", "demo"],
                         "inputs_sha256": input_sha256 or "", "deliverables_sha256": deliverables_sha},
        "checks": {"fail_findings": summary.get("fail_findings", 0),
                   "review_findings": summary.get("review_findings", 0),
                   "by_action": summary.get("by_action", {}),
                   "codes": summary.get("codes", []),
                   "verdicts": {t.get("request_id"): t.get("verdict") for t in turns_out}},
        "report": _compact_report(report),
    }
    built = {"case_id": case_id, "result": result_body, "evidence": evidence,
             "status": status, "status_detail": status_detail,
             "uncertainties": _uncertainties_from(plans, report)}
    if skeleton:
        return overlay(skeleton, built)
    return built

def verify_result(res, case=None):
    problems = []
    if not isinstance(res, dict):
        return [("WB_CONTRACT", "result.json 顶层必须是对象")]
    for k in REQUIRED_TOP:
        if k not in res:
            problems.append(("WB_CONTRACT_FIELD", "缺少外层字段 %s" % k))
    cid = res.get("case_id")
    if not isinstance(cid, str) or not cid.strip():
        problems.append(("WB_CONTRACT", "case_id 必须是非空字符串"))
    elif case is not None and case.get("case_id") and cid != case["case_id"]:
        problems.append(("WB_CASE_ID", "result.case_id=%s 与输入 case_id=%s 不一致" % (cid, case["case_id"])))
    st = res.get("status")
    if st not in VALID_STATUS:
        problems.append(("WB_CONTRACT", "status 取值非法：%r" % (st,)))
    result = res.get("result")
    if not isinstance(result, dict):
        problems.append(("WB_CONTRACT", "result 必须是对象"))
        result = {}
    if not isinstance(res.get("evidence"), dict):
        problems.append(("WB_CONTRACT", "evidence 必须是对象"))
    unc = res.get("uncertainties")
    if not isinstance(unc, list):
        problems.append(("WB_CONTRACT", "uncertainties 必须是数组"))
        unc = []
    else:
        for i, u in enumerate(unc):
            if not isinstance(u, dict) or "code" not in u or "level" not in u:
                problems.append(("WB_CONTRACT", "uncertainties[%d] 需包含 code 与 level" % i))
            elif u.get("level") not in ("info", "review", "blocking"):
                problems.append(("WB_CONTRACT", "uncertainties[%d].level 非法：%r" % (i, u.get("level"))))
    turns = result.get("turns")
    if not isinstance(turns, list) or not turns:
        problems.append(("WB_CONTRACT", "result.turns 必须是非空数组"))
        turns = []
    total_fail = total_review = total_comps = total_delivs = 0
    for ti, t in enumerate(turns):
        if not isinstance(t, dict):
            problems.append(("WB_CONTRACT", "result.turns[%d] 必须是对象" % ti))
            continue
        for k in ("request_id", "verdict", "deliverables"):
            if k not in t:
                problems.append(("WB_CONTRACT_FIELD", "result.turns[%d] 缺少字段 %s" % (ti, k)))
        if t.get("verdict") not in VALID_TURN_VERDICTS:
            problems.append(("WB_CONTRACT", "result.turns[%d].verdict 非法：%r" % (ti, t.get("verdict"))))
        if not isinstance(t.get("deliverables"), list):
            problems.append(("WB_CONTRACT", "result.turns[%d].deliverables 必须是数组" % ti))
        else:
            total_delivs += len(t.get("deliverables") or [])
            for di, d in enumerate(t.get("deliverables") or []):
                if not isinstance(d, dict):
                    problems.append(("WB_CONTRACT", "result.turns[%d].deliverables[%d] 必须是对象" % (ti, di)))
                    continue
                for k in ("request_id", "action", "text"):
                    if k not in d:
                        problems.append(("WB_DELIVERABLE_FIELD", "result.turns[%d].deliverables[%d] 缺少字段 %s" % (ti, di, k)))
                if d.get("request_id") != t.get("request_id"):
                    problems.append(("WB_DELIVERABLE_FIELD", "result.turns[%d].deliverables[%d].request_id=%r 与所在轮 %r 不一致" % (ti, di, d.get("request_id"), t.get("request_id"))))
        comps = t.get("components")
        t_fail = t_review = 0
        if isinstance(comps, list):
            total_comps += len(comps)
            for c in comps:
                for f in (c.get("findings") or []):
                    if f.get("level") == "fail":
                        total_fail += 1
                        t_fail += 1
                    elif f.get("level") == "review":
                        total_review += 1
                        t_review += 1
        elif t.get("findings"):
            for f in t.get("findings") or []:
                if f.get("level") == "fail":
                    t_fail += 1
                elif f.get("level") == "review":
                    t_review += 1
        expected = "fail" if t_fail else ("needs_review" if t_review else "pass")
        if isinstance(comps, list) and t.get("verdict") in VALID_TURN_VERDICTS and t.get("verdict") != expected:
            problems.append(("WB_TURN_VERDICT", "result.turns[%d].verdict=%s 与 findings 统计（fail=%d, review=%d）不一致，应为 %s" % (ti, t.get("verdict"), t_fail, t_review, expected)))
    if isinstance(result.get("deliverables"), list) and total_delivs and len(result["deliverables"]) != total_delivs:
        problems.append(("WB_CONTRACT", "result.deliverables 扁平列表长度 %d 与各轮交付合计 %d 不一致" % (len(result["deliverables"]), total_delivs)))
    sd = res.get("status_detail")
    if isinstance(sd, dict) and isinstance(sd.get("counts"), dict):
        counts = sd["counts"]
        if "fail_findings" in counts and counts["fail_findings"] != total_fail:
            problems.append(("WB_CONTRACT", "status_detail.counts.fail_findings=%s 与 turns 统计 %d 不一致" % (counts["fail_findings"], total_fail)))
        if "review_findings" in counts and counts["review_findings"] != total_review:
            problems.append(("WB_CONTRACT", "status_detail.counts.review_findings=%s 与 turns 统计 %d 不一致" % (counts["review_findings"], total_review)))
        if "components" in counts and counts["components"] != total_comps:
            problems.append(("WB_CONTRACT", "status_detail.counts.components=%s 与 turns 统计 %d 不一致" % (counts["components"], total_comps)))
        if st in VALID_STATUS and total_comps > 0:
            if total_fail == 0 and st != "成功":
                problems.append(("WB_CONTRACT", "无 fail 发现但 status=%s，应为 成功" % st))
            if total_fail > 0 and st == "成功":
                problems.append(("WB_CONTRACT", "存在 fail 发现但 status=成功"))
    if case is not None:
        for field in required_fields_of(case):
            if not has_path(res, field):
                problems.append(("WB_CONTRACT_FIELD", "缺少输出契约字段 %s" % field))
    return sorted(set(problems), key=lambda p: (p[0], p[1]))
