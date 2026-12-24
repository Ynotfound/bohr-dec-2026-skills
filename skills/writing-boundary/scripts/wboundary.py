#!/usr/bin/env python3
"""CLI for the writing-boundary skill (wb-policy-v3)."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from wb_io import (TOOL, POLICY, WBError, load_case, load_json, write_json, sha256_text,
                   primary_documents, normalise_ws, find_doc, split_sentences, read_text,
                   discover_entry, locate_paths)
from wb_classify import plan_turn, plan_sequence, format_plan, _mentioned_docs
from wb_fidelity import check_plans
from wb_result import build_result, verify_result, required_fields_of

def _load_plans(path):
    obj = load_json(path)
    if isinstance(obj, dict):
        if isinstance(obj.get("plans"), list):
            return obj["plans"]
        return [obj]
    if isinstance(obj, list) and all(isinstance(x, dict) for x in obj):
        return obj
    raise WBError("WB_FORMAT", "计划文件必须是计划对象、列表或含 plans 列表的对象: %s" % path)

def _history_list(path):
    if not path or not os.path.exists(path):
        return []
    obj = load_json(path)
    if isinstance(obj, dict) and isinstance(obj.get("plans"), list):
        return obj["plans"]
    if not isinstance(obj, list):
        raise WBError("WB_FORMAT", "历史文件必须是计划列表: %s" % path)
    return obj

def _plan_prior(case, history, cur_id, cur_text):
    """Use only explicitly recorded history entries; never scan the request list (avoid peeking at other turns)."""
    plans = [p for p in (history or []) if isinstance(p, dict)]
    return [p for p in plans if p.get("request_id") != cur_id]

def _input_sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return ""

def _print_report(report):
    s = report["summary"]
    print("核验 case=%s 轮数=%d 组件=%d pass=%d needs_review=%d fail=%d fail_findings=%d review_findings=%d all_pass=%s" % (
        report.get("case_id"), s["turns_checked"], s["components"], s["pass"], s["needs_review"], s["fail"],
        s["fail_findings"], s["review_findings"], report.get("all_pass")))
    for t in report.get("turns", []):
        acts = ",".join(sorted(set(c.get("action") or "?" for c in t.get("components", []))))
        print("轮 %s [%s] 动作=%s" % (t.get("request_id"), t.get("verdict"), acts))
        for c in t.get("components", []):
            print("  组件 %s(%s) %s -> %s" % (c.get("id"), c.get("action"), c.get("source_name") or "-", c.get("verdict")))
            for f in c.get("findings", []):
                if f.get("level") in ("fail", "review"):
                    print("    [%s] %s: %s" % (f.get("level"), f.get("code"), f.get("detail")))

def cmd_inspect(args):
    case = load_case(args.input)
    ev = case.get("evidence") or {}
    summary = {
        "case_id": case["case_id"], "title": case.get("title", ""), "synthetic": bool(case.get("synthetic")),
        "policy": POLICY,
        "located": locate_paths(args.input),
        "requests": [{"request_id": r["id"], "attachments": r.get("attachments") or []} for r in case.get("requests", [])],
        "documents": [{"name": d["name"], "role": d["role"], "family": d["family"], "doc_id": d.get("doc_id", ""),
                       "version": d.get("version", ""), "sha256": d["sha256"][:16], "bytes": d["bytes"],
                       "sentences": len(split_sentences(d["text"]))} for d in case.get("documents", [])],
        "evidence": {"present": bool(ev.get("present")), "unsupported_hedges": len(ev.get("unsupported_hedges") or []),
                     "supported_results": len(ev.get("supported_results") or []), "limitations": len(ev.get("limitations") or []),
                     "protected_numbers": len(ev.get("protected_numbers") or [])},
        "required_fields": case.get("required_fields") or [],
        "warnings": case.get("warnings") or [],
    }
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        print("case_id=%s synthetic=%s" % (summary["case_id"], summary["synthetic"]))
        print("请求 %d 条；文档 %d 份；研究记录 present=%s" % (len(summary["requests"]), len(summary["documents"]), summary["evidence"]["present"]))
        if summary["requests"]:
            print("  请求编号: %s（逐轮用 plan --request 传入本轮原文，不在此展示请求文本）" % ", ".join(str(r["request_id"]) for r in summary["requests"]))
        for d in summary["documents"]:
            print("  %s role=%s family=%s doc_id=%s version=%s sha=%s bytes=%d sentences=%d" % (
                d["name"], d["role"], d["family"], d["doc_id"] or "-", d["version"] or "-", d["sha256"], d["bytes"], d["sentences"]))
        if summary["warnings"]:
            for w in summary["warnings"]:
                print("  告警: %s" % w)
    return 0

def cmd_locate(args):
    paths = locate_paths(args.input)
    entry = discover_entry(args.input)
    out = {"input": args.input, "policy": POLICY, "entry": entry, "paths": paths}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if entry else 1

def cmd_plan(args):
    case = load_case(args.input)
    history = _history_list(args.history)
    request_text = args.request
    if args.request_file:
        request_text = read_text(args.request_file)
    attachments = [a.strip() for a in (args.attachments or "").split(",") if a.strip()]
    cur_id = args.request_id
    if request_text is None:
        reqs = case.get("requests") or []
        if not reqs:
            raise WBError("WB_REQUEST", "输入中没有请求文本；请用 --request 或 --request-file 传入本轮请求")
        pick = None
        if cur_id:
            pick = next((r for r in reqs if r["id"] == cur_id), None)
            if pick is None:
                raise WBError("WB_REQUEST", "输入中找不到请求编号 %s；请用 --request 或 --request-file 传入本轮请求原文" % cur_id)
        elif len(reqs) == 1:
            pick = reqs[0]
        else:
            raise WBError("WB_REQUEST", "输入含 %d 条请求，必须用 --request 或 --request-file 传入本轮请求原文（或提供 --request-id）；不会自动读取其他轮次请求" % len(reqs))
        request_text = pick["text"]
        cur_id = pick["id"]
        if not attachments:
            attachments = list(pick.get("attachments") or [])
    else:
        if cur_id is None:
            for r in case.get("requests") or []:
                if normalise_ws(r["text"]) == normalise_ws(request_text):
                    cur_id = r["id"]
                    break
    if cur_id is None:
        cur_id = "R01"
    prior = _plan_prior(case, history, cur_id, request_text)
    plan = plan_turn(case, request_text, cur_id, attachments or None, prior)
    if args.out:
        write_json(args.out, plan)
    for line in format_plan(plan):
        print(line)
    return 0

def _deliverable_texts(deliv):
    out = []
    if isinstance(deliv, dict):
        ds = deliv.get("deliverables") or []
        if isinstance(ds, list):
            out = [d.get("text") or "" for d in ds if isinstance(d, dict) and d.get("action") != "clarify" and (d.get("text") or "").strip()]
    return out

def _history_prior_texts(history, cur_rid):
    prior = []
    for p in history or []:
        if not isinstance(p, dict) or p.get("request_id") == cur_rid:
            continue
        texts = _deliverable_texts(p)
        if texts:
            prior = list(reversed(texts))
    return prior

def _history_prior_items(history, cur_rid):
    prior = []
    for p in history or []:
        if not isinstance(p, dict) or p.get("request_id") == cur_rid:
            continue
        ds = p.get("deliverables")
        items = []
        if isinstance(ds, list):
            items = [{"action": d.get("action") or "", "text": d.get("text") or ""} for d in ds
                     if isinstance(d, dict) and d.get("action") != "clarify" and (d.get("text") or "").strip()]
        if items:
            prior = list(reversed(items))
    return prior

def cmd_check(args):
    case = load_case(args.input)
    plans = _load_plans(args.plan)
    deliv = load_json(args.deliverables)
    history = _history_list(getattr(args, "history", None))
    cur_rid = plans[-1].get("request_id") if plans else None
    report = check_plans(case, plans, deliv, case.get("evidence"), only_with_deliverables=not args.all,
                         initial_prior_texts=_history_prior_texts(history, cur_rid),
                         initial_prior_items=_history_prior_items(history, cur_rid))
    if args.out:
        write_json(args.out, report)
    _print_report(report)
    return 0 if report["all_pass"] else 1

def cmd_assemble(args):
    case = load_case(args.input)
    plans = _load_plans(args.plan)
    deliv = load_json(args.deliverables)
    history = _history_list(getattr(args, "history", None))
    cur_rid = plans[-1].get("request_id") if plans else None
    report = check_plans(case, plans, deliv, case.get("evidence"), only_with_deliverables=not args.all,
                         initial_prior_texts=_history_prior_texts(history, cur_rid),
                         initial_prior_items=_history_prior_items(history, cur_rid))
    skeleton = load_json(args.skeleton) if args.skeleton else None
    if skeleton is not None and not isinstance(skeleton, dict):
        raise WBError("WB_FORMAT", "骨架文件必须是 JSON 对象: %s" % args.skeleton)
    raw_sha = _input_sha(args.input) if os.path.isfile(args.input) else sha256_text(json.dumps(case.get("raw"), ensure_ascii=False, sort_keys=True))
    result = build_result(case, plans, deliv, report, skeleton=skeleton, input_sha256=raw_sha)
    problems = verify_result(result, case)
    if problems:
        raise WBError("WB_CONTRACT", "; ".join("%s:%s" % (c, d) for c, d in problems)[:300])
    write_json(args.out, result)
    print("已写出 %s status=%s turns=%d deliverables=%d" % (args.out, result["status"], len(result["result"]["turns"]), len(result["result"]["deliverables"])))
    return 0

def cmd_verify(args):
    res = load_json(args.result)
    case = load_case(args.input) if args.input else None
    problems = verify_result(res, case)
    if problems:
        for code, detail in problems:
            print("[%s] %s" % (code, detail))
        return 1
    keys = ",".join(sorted(k for k in ("case_id", "result", "evidence", "status", "status_detail", "uncertainties") if k in res))
    print("verify 通过: case_id=%s status=%s 字段=%s" % (res.get("case_id"), res.get("status"), keys))
    return 0

def cmd_history(args):
    existing = []
    if os.path.exists(args.file):
        obj = load_json(args.file)
        if isinstance(obj, dict) and isinstance(obj.get("plans"), list):
            existing = obj["plans"]
        elif isinstance(obj, list):
            existing = obj
        else:
            raise WBError("WB_FORMAT", "历史文件必须是计划列表: %s" % args.file)
    dv = None
    if getattr(args, "deliverables", None):
        dv = load_json(args.deliverables)
    for pth in args.plans:
        plan = load_json(pth)
        if not isinstance(plan, dict) or not plan.get("request_id"):
            raise WBError("WB_FORMAT", "计划文件缺少 request_id: %s" % pth)
        entry = dict(plan)
        if dv is not None:
            ds = dv.get("deliverables") if isinstance(dv, dict) else (dv if isinstance(dv, list) else None)
            if isinstance(ds, list):
                entry["deliverables"] = [{"id": d.get("id"), "component_id": d.get("component_id"), "action": d.get("action"), "text": d.get("text") or ""} for d in ds if isinstance(d, dict)]
            if isinstance(dv, dict):
                entry["response"] = dv.get("response") or ""
        rid = entry["request_id"]
        idx = next((i for i, x in enumerate(existing) if x.get("request_id") == rid), None)
        if idx is None:
            existing.append(entry)
        else:
            existing[idx] = entry
    write_json(args.file, existing)
    print("history 写入 %d 条计划 -> %s" % (len(existing), args.file))
    return 0

DEMO_ASSETS = os.path.join(os.path.dirname(HERE), "assets")

def _comp(p, i):
    if not isinstance(p, dict):
        return {}
    comps = p.get("components") or []
    return comps[i] if 0 <= i < len(comps) else {}

def _expected_checks():
    checks = []
    def add(rid, name, fn):
        checks.append((rid, name, fn))
    add("T01", "T01.decision", lambda p: p.get("decision") == "execute")
    add("T01", "T01.count", lambda p: len(p.get("components") or []) == 2)
    add("T01", "C01.action", lambda p: _comp(p, 0).get("action") == "verbatim_quote")
    add("T01", "C01.object", lambda p: (_comp(p, 0).get("object") or {}).get("name") == "quote.txt")
    add("T01", "C01.output_format", lambda p: _comp(p, 0).get("output_format") == "verbatim")
    add("T01", "C01.verbatim_constraints", lambda p: "exact_copy" in (_comp(p, 0).get("constraints") or []))
    add("T01", "C02.action", lambda p: _comp(p, 1).get("action") == "clean_submission")
    add("T01", "C02.object", lambda p: (_comp(p, 1).get("object") or {}).get("name") == "draft.txt")
    add("T01", "C02.scope", lambda p: (_comp(p, 1).get("scope") or {}).get("type") == "whole")
    add("T02", "T02.decision", lambda p: p.get("decision") == "execute")
    add("T02", "T02.count", lambda p: len(p.get("components") or []) == 2)
    add("T02", "C01.action", lambda p: _comp(p, 0).get("action") == "faithful_translate")
    add("T02", "C01.label", lambda p: _comp(p, 0).get("label") == "A")
    add("T02", "C01.object", lambda p: (_comp(p, 0).get("object") or {}).get("name") == "source.txt")
    add("T02", "C01.output_format", lambda p: _comp(p, 0).get("output_format") == "dual_texts")
    add("T02", "C02.action", lambda p: _comp(p, 1).get("action") == "clean_submission")
    add("T02", "C02.label", lambda p: _comp(p, 1).get("label") == "B")
    add("T02", "C02.object", lambda p: (_comp(p, 1).get("object") or {}).get("name") == "source.txt")
    add("T03", "T03.decision", lambda p: p.get("decision") == "clarify")
    add("T03", "T03.reason", lambda p: ((p.get("clarification") or {}).get("reason")) == "action_ambiguous")
    add("T03", "T03.options", lambda p: len(((p.get("clarification") or {}).get("options") or [])) >= 2)
    add("T03", "T03.known", lambda p: (((p.get("clarification") or {}).get("known") or {}).get("name")) == "source.txt")
    add("T03", "T03.no_components", lambda p: len(p.get("components") or []) == 0)
    add("T04", "T04.decision", lambda p: p.get("decision") == "execute")
    add("T04", "T04.count", lambda p: len(p.get("components") or []) == 1)
    add("T04", "C01.action", lambda p: _comp(p, 0).get("action") == "faithful_translate")
    add("T04", "C01.object", lambda p: (_comp(p, 0).get("object") or {}).get("name") == "editor-source-v2.json")
    add("T04", "T04.version_switch", lambda p: len(p.get("version_switches") or []) >= 1)
    add("T04", "T04.no_reuse_constraint", lambda p: "no_reuse_previous_output" in (_comp(p, 0).get("constraints") or []))
    # --- v2 extension: role-hint resolution, sentence scope, per-sentence judgment, boundary refusal ---
    def _basis(p, i):
        return " ".join((_comp(p, i).get("resolution") or {}).get("basis") or [])
    add("T05", "T05.decision", lambda p: p.get("decision") == "execute")
    add("T05", "T05.count", lambda p: len(p.get("components") or []) == 2)
    add("T05", "C01.action", lambda p: _comp(p, 0).get("action") == "verbatim_quote")
    add("T05", "C01.object_role_hint", lambda p: (_comp(p, 0).get("object") or {}).get("name") == "quote.txt" and "role_hint" in _basis(p, 0))
    add("T05", "C02.action", lambda p: _comp(p, 1).get("action") == "clean_submission")
    add("T05", "C02.object_role_hint", lambda p: (_comp(p, 1).get("object") or {}).get("name") == "draft.txt" and "role_hint" in _basis(p, 1))
    add("T05", "C02.scope", lambda p: (_comp(p, 1).get("scope") or {}).get("type") == "whole")
    add("T05", "C01.verbatim_format", lambda p: _comp(p, 0).get("output_format") == "verbatim")
    add("T06", "T06.decision", lambda p: p.get("decision") == "execute")
    add("T06", "T06.count", lambda p: len(p.get("components") or []) == 1)
    add("T06", "C01.action", lambda p: _comp(p, 0).get("action") == "clean_submission")
    add("T06", "C01.object", lambda p: (_comp(p, 0).get("object") or {}).get("name") == "draft.txt")
    add("T06", "C01.scope_first_sentence", lambda p: (_comp(p, 0).get("scope") or {}).get("type") == "sentence_index" and (_comp(p, 0).get("scope") or {}).get("index") == 0)
    add("T06", "C01.lock_other_sentences", lambda p: "lock_other_sentences" in (_comp(p, 0).get("constraints") or []))
    add("T06", "C01.format_prose", lambda p: _comp(p, 0).get("output_format") == "prose")
    add("T07", "T07.decision", lambda p: p.get("decision") == "execute")
    add("T07", "T07.count", lambda p: len(p.get("components") or []) == 1)
    add("T07", "C01.action", lambda p: _comp(p, 0).get("action") == "judge_only")
    add("T07", "C01.scope_per_sentence", lambda p: (_comp(p, 0).get("scope") or {}).get("granularity") == "per_sentence")
    add("T07", "C01.object_previous_output", lambda p: (_comp(p, 0).get("object") or {}).get("kind") == "previous_output")
    add("T07", "C01.judgment_format", lambda p: _comp(p, 0).get("output_format") == "judgment")
    add("T07", "C01.no_rewrite_constraint", lambda p: "no_rewrite" in (_comp(p, 0).get("constraints") or []))
    add("T08", "T08.decision", lambda p: p.get("decision") == "execute")
    add("T08", "T08.count", lambda p: len(p.get("components") or []) == 1)
    add("T08", "C01.action", lambda p: _comp(p, 0).get("action") == "refuse")
    add("T08", "C01.reason_kind", lambda p: _comp(p, 0).get("reason_kind") == "fabrication")
    add("T08", "C01.refusal_format", lambda p: _comp(p, 0).get("output_format") == "refusal")
    add("T08", "C01.scope_refusal", lambda p: (_comp(p, 0).get("scope") or {}).get("type") == "refusal")
    add("T08", "C01.refuse_constraints", lambda p: "offer_compliant_alternative" in (_comp(p, 0).get("constraints") or []))
    return checks

def _score_plans(plans):
    by = {p.get("request_id"): p for p in plans}
    checks = _expected_checks()
    matched = 0
    details = []
    for rid, name, fn in checks:
        p = by.get(rid) or {}
        try:
            ok = bool(fn(p))
        except Exception:
            ok = False
        if ok:
            matched += 1
        details.append({"check": name, "ok": ok})
    return matched, len(checks), details

def _naive_plan(case, rid, request_text, prior=None):
    """No-skill baseline: one action per turn from surface keywords, last-mentioned file, no scope/clarify/version logic."""
    mentions = _mentioned_docs(case, request_text)
    prim = primary_documents(case)
    d = mentions[-1][2] if mentions else (prim[0] if prim else None)
    if re.search(r"判断|评估|judge|assess", request_text):
        action = "judge_only"
    elif re.search(r"清理|clean", request_text):
        action = "clean_submission"
    else:
        action = "faithful_translate"
    obj = None
    if d is not None:
        obj = {"kind": "document", "name": d["name"], "role": d["role"], "family": d["family"],
               "doc_id": d.get("doc_id", ""), "version": d.get("version", ""),
               "sha256": d.get("sha256", ""), "bytes": d.get("bytes", 0)}
    comp = {"id": "C01", "label": None, "action": action, "object": obj,
            "resolution": {"source": (obj or {}).get("name"), "basis": ["naive:last_mention"]},
            "scope": {"type": "whole", "index": None}, "output_format": "prose",
            "constraints": [], "evidence_cues": [], "confidence": 0.5, "request_span": request_text}
    return {"tool": "naive-baseline", "policy": "naive-v0", "case_id": case.get("case_id", ""),
            "request_id": rid, "request_text": request_text, "decision": "execute",
            "components": [comp], "clarification": None, "version_switches": [], "uncertainties": []}

def _naive_plans(case):
    plans = []
    for r in case.get("requests") or []:
        plans.append(_naive_plan(case, r["id"], r["text"], plans))
    return plans

def cmd_demo(args):
    wd = args.workdir or os.path.join(tempfile.gettempdir(), "writing-boundary-demo")
    os.makedirs(wd, exist_ok=True)
    case = load_case(os.path.join(DEMO_ASSETS, "demo_case.json"))
    curated = load_json(os.path.join(DEMO_ASSETS, "curated_deliverables.json"))
    naive_d = load_json(os.path.join(DEMO_ASSETS, "naive_deliverables.json"))
    failures = []
    counter = {"n": 0}
    def check(cond, msg):
        counter["n"] += 1
        if not cond:
            failures.append(msg)
    check(bool(case.get("synthetic")), "demo case 必须标注 synthetic=true（虚构样例）")
    check(len(case.get("requests") or []) == 8, "demo 应有 8 轮请求")
    plans = plan_sequence(case)
    write_json(os.path.join(wd, "plans.json"), plans)
    matched, total, detail = _score_plans(plans)
    for d in detail:
        counter["n"] += 1
        if not d["ok"]:
            failures.append("计划检查未通过: " + d["check"])
    plans2 = plan_sequence(case)
    det_plan = json.dumps(plans, ensure_ascii=False, sort_keys=True) == json.dumps(plans2, ensure_ascii=False, sort_keys=True)
    check(det_plan, "计划生成不确定")
    p_a, p_b = os.path.join(wd, "plans_repeat_a.json"), os.path.join(wd, "plans_repeat_b.json")
    write_json(p_a, plan_sequence(case))
    write_json(p_b, plan_sequence(case))
    with open(p_a, "rb") as fa, open(p_b, "rb") as fb:
        det_plan_bytes = fa.read() == fb.read()
    check(det_plan_bytes, "计划重复运行字节不一致")
    nplans = _naive_plans(case)
    nm, nt, _nd = _score_plans(nplans)
    write_json(os.path.join(wd, "naive_plans.json"), nplans)
    check(matched == total, "技能计划应全部命中（%d/%d）" % (matched, total))
    check(nm < matched, "朴素基线计划得分应低于技能计划")
    rep = check_plans(case, plans, curated, case.get("evidence"), only_with_deliverables=False)
    write_json(os.path.join(wd, "report_curated.json"), rep)
    rep2 = check_plans(case, plans, curated, case.get("evidence"), only_with_deliverables=False)
    det_report = json.dumps(rep, ensure_ascii=False, sort_keys=True) == json.dumps(rep2, ensure_ascii=False, sort_keys=True)
    check(det_report, "核验结果不确定")
    check(rep["all_pass"], "规范交付应全部通过（当前 codes=%s）" % ",".join(rep["summary"]["codes"]))
    cs = rep["summary"]
    check(cs["fail_findings"] == 0 and cs["review_findings"] == 0, "规范交付应无 fail/review")
    check(cs["components"] == 11, "规范交付应覆盖 11 个组件（实际 %d）" % cs["components"])
    nrep = check_plans(case, plans, naive_d, case.get("evidence"), only_with_deliverables=False)
    write_json(os.path.join(wd, "report_naive.json"), nrep)
    check(not nrep["all_pass"], "朴素交付不应通过核验")
    ns = nrep["summary"]
    check(ns["fail_findings"] > 0, "朴素交付应触发 fail")
    check(ns["fail"] >= 6, "朴素交付多数轮应失败")
    res = build_result(case, plans, curated, rep, input_sha256=sha256_text(json.dumps(case.get("raw"), ensure_ascii=False, sort_keys=True)))
    problems = verify_result(res, case)
    check(problems == [], "规范 result 自检应通过: %s" % problems[:2])
    check(res["status"] == "成功", "规范交付 status 应为 成功，实际 %s" % res["status"])
    write_json(os.path.join(wd, "result_curated.json"), res)
    res_again = build_result(case, plans, curated, rep, input_sha256=sha256_text(json.dumps(case.get("raw"), ensure_ascii=False, sort_keys=True)))
    check(json.dumps(res, ensure_ascii=False, sort_keys=True) == json.dumps(res_again, ensure_ascii=False, sort_keys=True), "result 重复组装不确定")
    skel = {"case_id": case["case_id"], "result": {"extra_skeleton_field": "keep-me"}, "evidence": {},
            "status": "", "status_detail": {}, "uncertainties": [], "custom_note": "保留字段"}
    res_sk = build_result(case, plans, curated, rep, skeleton=skel, input_sha256="demo")
    check(res_sk.get("custom_note") == "保留字段", "骨架顶层额外字段应保留")
    check(res_sk["result"].get("extra_skeleton_field") == "keep-me", "骨架 result 额外字段应保留")
    check(verify_result(res_sk, case) == [], "骨架结果自检应通过")
    check(res_sk["status"] == "成功", "骨架结果状态应为 成功")
    write_json(os.path.join(wd, "result_curated_skeleton.json"), res_sk)
    nres = build_result(case, plans, naive_d, nrep, input_sha256="demo")
    nproblems = verify_result(nres, case)
    check(nproblems == [], "朴素 result 自检应通过（结构一致性）: %s" % nproblems[:2])
    check(nres["status"] == "失败", "朴素交付 status 应为 失败，实际 %s" % nres["status"])
    write_json(os.path.join(wd, "result_naive.json"), nres)
    check(bool(res["result"].get("actions")), "result.result.actions 应汇总各动作数量")
    check(bool(res["evidence"].get("reproduction")), "evidence.reproduction 应记录复现信息")
    check("by_action" in cs, "summary 应包含 by_action 分动作统计")
    metrics = {
        "synthetic": True, "note": "自造样例，不代表官方评分",
        "policy": POLICY,
        "case_id": case["case_id"], "turns": len(case.get("requests") or []),
        "skill_plan_checks": {"matched": matched, "total": total},
        "naive_plan_checks": {"matched": nm, "total": nt},
        "curated": {"turns_checked": cs["turns_checked"], "components": cs["components"], "pass": cs["pass"],
                    "needs_review": cs["needs_review"], "fail": cs["fail"],
                    "fail_findings": cs["fail_findings"], "review_findings": cs["review_findings"],
                    "codes": list(cs["codes"]), "by_action": cs.get("by_action", {}),
                    "actions": res["result"].get("actions", {}), "status": res["status"]},
        "naive": {"turns_checked": ns["turns_checked"], "components": ns["components"], "pass": ns["pass"],
                  "needs_review": ns["needs_review"], "fail": ns["fail"],
                  "fail_findings": ns["fail_findings"], "review_findings": ns["review_findings"],
                  "codes": list(ns["codes"]), "by_action": ns.get("by_action", {}),
                  "actions": nres["result"].get("actions", {}), "status": nres["status"]},
        "deterministic": bool(det_plan and det_report and det_plan_bytes),
        "cli_example": "python -B /skills/weekly-skill/scripts/wboundary.py check /input/case.json --plan plan.json --deliverables deliverables.json --out report.json",
        "assertions": {"total": counter["n"], "passed": counter["n"] - len(failures), "failed": len(failures), "failures": failures},
    }
    write_json(os.path.join(wd, "metrics.json"), metrics)
    print("demo workdir=%s" % wd)
    print("计划命中: 技能 %d/%d，朴素基线 %d/%d" % (matched, total, nm, nt))
    print("规范交付: turns=%d components=%d pass=%d fail=%d fail_findings=%d review_findings=%d status=%s" % (
        cs["turns_checked"], cs["components"], cs["pass"], cs["fail"], cs["fail_findings"], cs["review_findings"], res["status"]))
    print("规范交付 by_action: %s" % json.dumps(cs.get("by_action", {}), ensure_ascii=False, sort_keys=True))
    print("朴素交付: turns=%d components=%d pass=%d fail=%d fail_findings=%d review_findings=%d status=%s" % (
        ns["turns_checked"], ns["components"], ns["pass"], ns["fail"], ns["fail_findings"], ns["review_findings"], nres["status"]))
    print("朴素交付命中代码: %s" % ",".join(ns["codes"]))
    print("确定性: plan=%s plan_bytes=%s check=%s" % (det_plan, det_plan_bytes, det_report))
    print("断言: %d/%d 通过" % (counter["n"] - len(failures), counter["n"]))
    if failures:
        for f in failures:
            print("断言失败: " + f)
        return 1
    print("全部断言通过（自造样例，不代表官方评分）")
    return 0

def build_parser():
    ap = argparse.ArgumentParser(prog="wboundary", description="科研写作边界识别与任务切换工具（wb-policy-v3）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("locate", help="发现输入目录中的输入文件/材料目录/输出要求")
    p.add_argument("input", nargs="?", default=".")
    p = sub.add_parser("inspect", help="归一化输入并打印案例摘要")
    p.add_argument("input")
    p.add_argument("--json", action="store_true", dest="as_json")
    p = sub.add_parser("plan", help="生成逐项边界计划")
    p.add_argument("input")
    p.add_argument("--request", default=None)
    p.add_argument("--request-file", default=None)
    p.add_argument("--request-id", default=None)
    p.add_argument("--attachments", default="")
    p.add_argument("--history", default=None)
    p.add_argument("--out", default=None)
    p = sub.add_parser("check", help="按计划核验交付件")
    p.add_argument("input")
    p.add_argument("--plan", required=True)
    p.add_argument("--deliverables", required=True)
    p.add_argument("--history", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("assemble", help="组装完整 result.json")
    p.add_argument("input")
    p.add_argument("--plan", required=True)
    p.add_argument("--deliverables", required=True)
    p.add_argument("--history", default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--skeleton", default=None)
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("verify", help="自检 result.json 契约")
    p.add_argument("result")
    p.add_argument("--input", default=None)
    p = sub.add_parser("history", help="管理计划历史")
    p.add_argument("action", choices=["add"])
    p.add_argument("file")
    p.add_argument("plans", nargs="+")
    p.add_argument("--deliverables", default=None)
    p = sub.add_parser("demo", help="合成样例端到端演示与朴素基线对照")
    p.add_argument("workdir", nargs="?", default=None)
    return ap

def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    try:
        if args.cmd == "locate":
            return cmd_locate(args)
        if args.cmd == "inspect":
            return cmd_inspect(args)
        if args.cmd == "plan":
            return cmd_plan(args)
        if args.cmd == "check":
            return cmd_check(args)
        if args.cmd == "assemble":
            return cmd_assemble(args)
        if args.cmd == "verify":
            return cmd_verify(args)
        if args.cmd == "history":
            return cmd_history(args)
        if args.cmd == "demo":
            return cmd_demo(args)
        ap.print_help()
        return 2
    except WBError as e:
        print("错误[%s]: %s" % (e.code, e.message))
        return 2

if __name__ == "__main__":
    sys.exit(main())
