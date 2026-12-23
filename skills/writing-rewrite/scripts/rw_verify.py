"""Verification engine: per-target fidelity checks, verdicts and result contract check."""
from __future__ import annotations

import re

from rw_diff import build_edit_map
from rw_protect import compare
from rw_tells import analyze, content_units, mask_spans, soft_mask_spans

KEEP_HINT_RE = re.compile(r"(原样保留|保持原样|保持不变|原封不动|无需(?:改动|修改|改写|处理|调整)|不做(?:任何)?(?:改动|修改)|可原样|可保留|保留原文|不改动|直接保留|keep as is|keep it as is|keep it unchanged|leave as is|leave unchanged|unchanged|no change|can be kept|retain as is)", re.I)
REQUIRED_TOP = ("case_id", "result", "evidence", "status", "uncertainties")
DEFAULT_STATUS = ["成功", "部分完成", "无法判断", "失败"]


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _lang_code(text: str, lang: str | None) -> str:
    if lang in {"zh", "en"}:
        return lang
    return "zh" if len(re.findall(r"[\u4e00-\u9fff]", text)) >= 6 else "en"


def content_recall(original: str, rewrite: str) -> dict:
    orig_units = content_units(original)
    if not orig_units:
        return {"recall": 1.0, "total": 0, "dropped": []}
    rw_units = content_units(rewrite)
    dropped = sorted(orig_units - rw_units)
    return {"recall": round(len(orig_units & rw_units) / len(orig_units), 3), "total": len(orig_units), "dropped": dropped[:12]}


def language_check(original: str, rewrite: str) -> str | None:
    if not rewrite.strip():
        return None
    cjk_o = len(re.findall(r"[\u4e00-\u9fff]", original))
    cjk_r = len(re.findall(r"[\u4e00-\u9fff]", rewrite))
    en_o = len(re.findall(r"[A-Za-z]{2,}", original))
    en_r = len(re.findall(r"[A-Za-z]{2,}", rewrite))
    if cjk_o >= 6:
        if cjk_r < max(3, int(cjk_o * 0.3)) and en_r > en_o + 4:
            return f"原稿为中文（汉字 {cjk_o} 个），改稿汉字仅 {cjk_r} 个且英文词增至 {en_r} 个，疑似改变了原文语言"
    elif en_o >= 4:
        if en_r < max(2, int(en_o * 0.4)) and cjk_r > cjk_o + 4:
            return f"原稿为英文（英文词 {en_o} 个），改稿英文词仅 {en_r} 个且汉字增至 {cjk_r} 个，疑似改变了原文语言"
    return None


def information_recall(original: str, rewrite: str, lang: str | None = None) -> dict:
    sig = _lang_code(original, lang)
    ana = analyze(original, sig)
    masked = mask_spans(original, soft_mask_spans(ana))
    orig_units = content_units(masked)
    if not orig_units:
        return {"recall": 1.0, "total": 0, "dropped": []}
    rw_units = content_units(rewrite)
    dropped = sorted(orig_units - rw_units)
    return {"recall": round(len(orig_units & rw_units) / len(orig_units), 3), "total": len(orig_units), "dropped": dropped[:12]}


EMPTY_FACTS = {
    "numbers": {"total": 0, "missing": [], "added": []},
    "citations": {"total": 0, "missing": [], "added": []}, "citation_checks": [],
    "quotes": {"total": 0}, "locators": {"total": 0}, "terms": {"total": 0, "extra": 0},
    "cn_numbers": {"total": 0, "missing": [], "added": []},
    "formulas": {"total": 0, "changed": []}, "code": {"total": 0}, "urls": {"total": 0},
}
EMPTY_CLAIMS = {
    "plan": {"original": [], "rewrite": []}, "done": {"original": [], "rewrite": []},
    "tentative": {"original": [], "rewrite": []},
    "hedges": {"original": 0, "rewrite": 0}, "negations": {"original": 0, "rewrite": 0},
    "negation_classes": {"original": [], "rewrite": []},
    "directions": {"original": [], "rewrite": []}, "scope": {"original": [], "rewrite": []},
    "conditions": {"original": {}, "rewrite": {}}, "comparators": {"original": {}, "rewrite": {}},
    "definitions": {"original": {}, "rewrite": {}}, "examples": {"original": {}, "rewrite": {}},
    "causal": {"original": [], "rewrite": []}, "consequence": {"original": [], "rewrite": []},
    "contrast": {"original": [], "rewrite": []}, "boundary": {"original": [], "rewrite": []},
    "order": {"original": [], "rewrite": []},
}


def verify_target(original: str, rewrite: str, *, note: str = "", policy: dict | None = None,
                  lang: str | None = None, locked: list[str] | None = None,
                  target_id: str | None = None, highlights: list[str] | None = None) -> dict:
    policy = policy or {}
    extra_terms = policy.get("extra_terms", [])
    lang_code = _lang_code(original, lang)
    failures: list[dict] = []
    warnings: list[dict] = []
    infos: list[str] = []

    def fail(code: str, detail: str) -> None:
        failures.append({"code": code, "detail": detail})

    def warn(code: str, detail: str) -> None:
        warnings.append({"code": code, "detail": detail})

    rewrite_s = rewrite if isinstance(rewrite, str) else ""
    ana_b = analyze(original, lang_code)
    ana_c = analyze(rewrite_s, lang_code) if rewrite_s.strip() else {"score": 0.0, "hits": [], "by_category": {}, "hit_count": 0}
    if not rewrite_s.strip():
        fail("F_EMPTY", "改写文本为空或不是字符串")
        facts = EMPTY_FACTS
        claims = EMPTY_CLAIMS
    else:
        cmp = compare(original, rewrite_s, extra_terms)
        failures.extend(cmp["failures"])
        warnings.extend(cmp["warnings"])
        facts = cmp["facts"]
        claims = cmp["claims"]

    language_ok = True
    if rewrite_s.strip():
        lang_problem = language_check(original, rewrite_s)
        if lang_problem:
            language_ok = False
            fail("F_LANGUAGE_MISMATCH", lang_problem)

    locked_ok = True
    for seg in locked or []:
        if not seg:
            continue
        if seg in rewrite_s:
            continue
        if _norm_ws(seg) in _norm_ws(rewrite_s):
            warn("W_LOCKED_SPACING", "锁定片段仅空白差异: " + seg[:24])
            continue
        locked_ok = False
        fail("F_LOCKED_CHANGED", "锁定片段未保留: " + seg[:30])

    unchanged = bool(rewrite_s.strip()) and _norm_ws(original) == _norm_ws(rewrite_s)
    kept = False
    kept_reason = None
    if rewrite_s.strip() and unchanged:
        score_b = ana_b["score"]
        hint = bool(note and KEEP_HINT_RE.search(note))
        if not ana_b["hits"] or score_b <= float(policy.get("keep_threshold", 8.0)):
            kept = True
            kept_reason = f"原稿已清楚：未检出或仅检出低于保留阈值的 AI 特征（tell={score_b}），原样保留"
        elif hint and score_b <= float(policy.get("keep_hint_threshold", 18.0)):
            kept = True
            kept_reason = f"材料注明可原样保留，且检出特征低于带提示保留阈值（tell={score_b}）"
        else:
            rules = "、".join(sorted({h["rule"] for h in ana_b["hits"]}))
            warn("W_UNCHANGED_TELLS", f"未改动但仍有 AI 特征（tell={score_b}，命中: {rules}）")

    if rewrite_s.strip() and not unchanged:
        residual = ana_c["hits"]
        before_rules = {h["rule"] for h in ana_b["hits"]}
        after_rules = {h["rule"] for h in residual}
        if residual:
            warn("W_RESIDUAL_TELLS", f"改稿仍残留 {len(residual)} 处规则特征: {'、'.join(sorted(after_rules))}")
        added_rules = sorted(after_rules - before_rules)
        if added_rules:
            warn("W_TELL_ADDED", f"改稿新增原稿没有的规则特征: {'、'.join(added_rules)}")
        if ana_b["score"] > 0:
            drop = (ana_b["score"] - ana_c["score"]) / ana_b["score"]
            if ana_c["score"] >= ana_b["score"]:
                warn("W_NO_IMPROVEMENT", f"tell 分未下降（{ana_b['score']} → {ana_c['score']}）")
            elif drop < float(policy.get("min_tell_drop_ratio", 0.2)):
                warn("W_WEAK_IMPROVEMENT", f"tell 分仅下降 {round(drop * 100, 1)}%（{ana_b['score']} → {ana_c['score']}）")

    length_ratio = round(len(rewrite_s) / max(len(original), 1), 3)
    if rewrite_s.strip() and not unchanged:
        lo = float(policy.get("length_ratio_min", 0.45))
        hi = float(policy.get("length_ratio_max", 1.4))
        if length_ratio < lo or length_ratio > hi:
            warn("W_LENGTH_OUTLIER", f"长度比 {length_ratio} 超出 [{lo}, {hi}]，核对是否漏写或扩写")
    if rewrite_s.strip():
        content = content_recall(original, rewrite_s)
    else:
        content = {"recall": 0.0, "total": 0, "dropped": []}
    if rewrite_s.strip() and not unchanged and content["total"]:
        floor = float(policy.get("content_recall_min", 0.5))
        if content["recall"] < floor:
            warn("W_LOW_CONTENT_RECALL", f"内容单元保持率 {content['recall']} 低于阈值 {floor}；可能丢失: {'、'.join(content['dropped'][:6])}")
    if rewrite_s.strip():
        information = information_recall(original, rewrite_s, lang)
    else:
        information = {"recall": 0.0, "total": 0, "dropped": []}
    if rewrite_s.strip() and not unchanged and information["total"]:
        mfloor = float(policy.get("masked_recall_min", 0.55))
        if information["recall"] < mfloor:
            warn("W_LOW_INFORMATION_RECALL", f"屏蔽可删 AI 套话后的信息单元保持率 {information['recall']} 低于阈值 {mfloor}；可能丢失: {'、'.join(information['dropped'][:6])}")

    hl_total = hl_resolved = 0
    hl_unresolved: list[str] = []
    if highlights and rewrite_s.strip():
        low_rw = rewrite_s.lower()
        for raw_hl in highlights:
            hl = (raw_hl or "").strip().strip("，,。.；;：:、 ")
            if not hl:
                continue
            hl_total += 1
            if hl.lower() in low_rw:
                hl_unresolved.append(hl)
            else:
                hl_resolved += 1
        if hl_unresolved and not (unchanged and kept):
            warn("W_HIGHLIGHT_UNCHANGED", "改稿仍逐字包含高亮表达（应改写或删除）: " + "、".join(hl_unresolved[:5]))

    edit_map = build_edit_map(original, rewrite_s, ana_b["hits"], ana_c["hits"], extra_terms, lang_code,
                              max_edits=int(policy.get("edit_map_limit", 40)))

    if kept and kept_reason:
        infos.append(kept_reason)
    if failures:
        verdict = "fail"
    elif warnings:
        verdict = "needs_review"
    else:
        verdict = "pass"
    before = ana_b["score"]
    after = ana_c["score"]
    drop_ratio = round((before - after) / before, 3) if before > 0 else (1.0 if after == 0 else 0.0)
    return {
        "target_id": target_id,
        "original": original,
        "rewrite": rewrite_s,
        "unchanged": unchanged,
        "kept": kept,
        "kept_reason": kept_reason,
        "tell_before": before,
        "tell_after": after,
        "tell_drop_ratio": drop_ratio,
        "hits_before": [{"rule": h["rule"], "category": h["category"], "match": h["match"]} for h in ana_b["hits"]],
        "hits_after": [{"rule": h["rule"], "category": h["category"], "match": h["match"]} for h in ana_c["hits"]],
        "by_category_before": ana_b["by_category"],
        "facts": facts,
        "claims": claims,
        "content": content,
        "information": information,
        "edit_map": edit_map,
        "language_ok": language_ok,
        "length_ratio": length_ratio,
        "highlights": {"total": hl_total, "resolved": hl_resolved, "unresolved": hl_unresolved},
        "locked_ok": locked_ok,
        "failures": failures,
        "warnings": warnings,
        "infos": infos,
        "verdict": verdict,
    }


def verify_case(case: dict, drafts: dict, policy: dict | None = None) -> dict:
    policy = policy or {}
    results: list[dict] = []
    target_ids = [t["id"] for t in case["targets"]]
    extra_drafts = sorted(set(drafts) - set(target_ids))
    for t in case["targets"]:
        if t["id"] not in drafts:
            r = verify_target(t["paragraph"], "", note=t["note"], policy=policy, lang=case.get("language"), locked=t.get("locked"), target_id=t["id"], highlights=t.get("highlights"))
            r["failures"].insert(0, {"code": "F_MISSING_DRAFT", "detail": f"草稿中缺少目标 {t['id']} 的改写文本"})
            r["verdict"] = "fail"
            results.append(r)
            continue
        results.append(verify_target(t["paragraph"], drafts[t["id"]], note=t["note"], policy=policy,
                                     lang=case.get("language"), locked=t.get("locked"), target_id=t["id"], highlights=t.get("highlights")))
    counts = {
        "targets": len(results),
        "pass": sum(r["verdict"] == "pass" for r in results),
        "needs_review": sum(r["verdict"] == "needs_review" for r in results),
        "fail": sum(r["verdict"] == "fail" for r in results),
        "kept": sum(1 for r in results if r.get("kept")),
    }
    notes = [f"W_EXTRA_DRAFT: 草稿包含输入中不存在的目标编号 {x}，已忽略" for x in extra_drafts]
    notes.extend(case.get("warnings", []))
    return {"case_id": case["case_id"], "results": results, "counts": counts, "extra_drafts": extra_drafts, "notes": notes}


def drafts_from_result(obj: dict) -> dict:
    out: dict[str, str] = {}
    res = obj.get("result") if isinstance(obj, dict) else None
    if isinstance(res, dict) and isinstance(res.get("deliverables"), list):
        for d in res["deliverables"]:
            if isinstance(d, dict) and isinstance(d.get("id"), str) and isinstance(d.get("rewrite"), str):
                out[d["id"].strip().upper()] = d["rewrite"]
    if isinstance(res, dict) and isinstance(res.get("replacements"), dict):
        for k, v in res["replacements"].items():
            if isinstance(k, str) and isinstance(v, str) and k.strip().upper() not in out:
                out[k.strip().upper()] = v
    return out


def contract_type_ok(value, t) -> bool:
    if not t or t == "null":
        return True
    if value is None:
        return True
    if t == "string":
        return isinstance(value, str)
    if t == "array":
        return isinstance(value, list)
    if t == "object":
        return isinstance(value, dict)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    return True


def check_contract(obj, case: dict | None = None, policy: dict | None = None) -> list[str]:
    problems: list[str] = []
    if not isinstance(obj, dict):
        return ["结果文件顶层必须是 JSON 对象"]
    for key in REQUIRED_TOP:
        if key not in obj:
            problems.append(f"缺少顶层字段 {key}")
    if not isinstance(obj.get("case_id"), str) or not obj.get("case_id", "").strip():
        problems.append("case_id 必须是非空字符串")
    elif case is not None and obj["case_id"] != case["case_id"]:
        problems.append(f"case_id 不一致: 结果={obj['case_id']!r} 输入={case['case_id']!r}")
    vocab = (policy or {}).get("status_vocabulary", DEFAULT_STATUS)
    if obj.get("status") not in vocab:
        problems.append(f"status 必须是 {vocab} 之一，当前为 {obj.get('status')!r}")
    res = obj.get("result")
    if not isinstance(res, dict):
        problems.append("result 必须是对象")
    else:
        dlist = res.get("deliverables")
        if not isinstance(dlist, list) or not dlist:
            problems.append("result.deliverables 必须是非空数组")
        else:
            seen: list = []
            for i, d in enumerate(dlist):
                if not isinstance(d, dict):
                    problems.append(f"result.deliverables[{i}] 不是对象")
                    continue
                seen.append(d.get("id"))
                for key in ("id", "original", "rewrite", "fidelity_checklist", "verdict", "replace_ready", "action", "unresolved", "metrics", "edit_map"):
                    if key not in d:
                        problems.append(f"deliverables[{i}] 缺少字段 {key}")
                if d.get("verdict") != "fail" and (not isinstance(d.get("rewrite"), str) or not d["rewrite"].strip()):
                    problems.append(f"{d.get('id')} 的 rewrite 为空但状态不是 fail")
                if d.get("verdict") not in ("pass", "needs_review", "fail"):
                    problems.append(f"{d.get('id')} 的 verdict 必须是 pass/needs_review/fail")
                fc = d.get("fidelity_checklist")
                if not isinstance(fc, dict):
                    problems.append(f"{d.get('id')} 的 fidelity_checklist 必须是对象")
                else:
                    want_groups = {"facts_and_terms", "citations_and_quotes", "evidence_and_claim", "ai_style_fix", "scope_and_length"}
                    if set(fc) != want_groups:
                        problems.append(f"{d.get('id')} 的 fidelity_checklist 必须恰好包含 5 个分组: {sorted(want_groups)}")
                    for g, row in fc.items():
                        if isinstance(row, dict) and row.get("status") not in ("pass", "warn", "fail"):
                            problems.append(f"{d.get('id')} 的 fidelity_checklist.{g}.status 非法")
                if "replace_ready" in d and d.get("replace_ready") != (d.get("verdict") != "fail" and isinstance(d.get("rewrite"), str) and bool(d["rewrite"].strip())):
                    problems.append(f"{d.get('id')} 的 replace_ready 与 verdict/rewrite 不一致")
                if "metrics" in d and not isinstance(d.get("metrics"), dict):
                    problems.append(f"{d.get('id')} 的 metrics 必须是对象")
                if "edit_map" in d:
                    em = d.get("edit_map")
                    if not isinstance(em, dict) or not isinstance(em.get("edits"), list):
                        problems.append(f"{d.get('id')} 的 edit_map 必须是含 edits 数组的对象")
                    else:
                        for k, e in enumerate(em["edits"]):
                            if not isinstance(e, dict) or not all(x in e for x in ("op", "original_span", "rewrite_span", "rules", "reason")):
                                problems.append(f"{d.get('id')} 的 edit_map.edits[{k}] 缺少定位或理由字段")
                                break
                if "unresolved" in d and not isinstance(d.get("unresolved"), list):
                    problems.append(f"{d.get('id')} 的 unresolved 必须是数组")
            if len(seen) != len(set(map(str, seen))):
                problems.append("result.deliverables 中存在重复编号")
            if case is not None:
                want = [t["id"] for t in case["targets"]]
                if seen != want:
                    problems.append(f"deliverables 编号与输入不一致: 结果={seen} 输入={want}")
        reps = res.get("replacements")
        if reps is not None:
            if not isinstance(reps, dict):
                problems.append("result.replacements 必须是对象")
            elif isinstance(dlist, list):
                by_id = {d.get("id"): d for d in dlist if isinstance(d, dict)}
                for rid, d in by_id.items():
                    if d.get("verdict") != "fail" and reps.get(rid) != d.get("rewrite"):
                        problems.append(f"result.replacements[{rid}] 与 deliverables 的 rewrite 不一致")
                extra = sorted(set(reps) - set(by_id))
                if extra:
                    problems.append(f"result.replacements 含未知编号: {extra}")
        lps = res.get("locked_paragraphs")
        if lps is not None:
            if not isinstance(lps, list) or any(not isinstance(x, dict) for x in lps):
                problems.append("result.locked_paragraphs 必须是对象数组")
            else:
                if case is not None:
                    want_l = [lp["text"] for lp in case.get("locked_paragraphs", [])]
                    got_l = [lp.get("text") for lp in lps]
                    if got_l != want_l:
                        problems.append("result.locked_paragraphs 与输入的锁定段落不一致")
                if any(lp.get("changed") not in (False, None) for lp in lps):
                    problems.append("result.locked_paragraphs.changed 必须为 false")
        if "pending_review" in res and not isinstance(res.get("pending_review"), list):
            problems.append("result.pending_review 必须是数组")
        if not isinstance(res.get("fidelity_checklist"), list):
            problems.append("result.fidelity_checklist 必须是数组")
        else:
            rows = res["fidelity_checklist"]
            row_ids = [r.get("id") for r in rows if isinstance(r, dict)]
            if isinstance(dlist, list) and row_ids != [d.get("id") for d in dlist if isinstance(d, dict)]:
                problems.append(f"result.fidelity_checklist 编号与 deliverables 不一致: {row_ids}")
            for j, r in enumerate(rows):
                if not isinstance(r, dict) or not all(k in r for k in ("id", "verdict", "group_status")):
                    problems.append(f"result.fidelity_checklist[{j}] 缺少 id/verdict/group_status")
                    break
    ev = obj.get("evidence")
    if not isinstance(ev, dict) or not ev:
        problems.append("evidence 必须是非空对象")
    elif isinstance(res, dict) and isinstance(res.get("deliverables"), list):
        ev_targets = ev.get("targets")
        if not isinstance(ev_targets, list):
            problems.append("evidence.targets 必须是数组")
        elif [x.get("id") for x in ev_targets if isinstance(x, dict)] != [d.get("id") for d in res["deliverables"] if isinstance(d, dict)]:
            problems.append("evidence.targets 编号与 deliverables 不一致")
    unc = obj.get("uncertainties")
    if not isinstance(unc, list):
        problems.append("uncertainties 必须是数组")
    else:
        for i, u in enumerate(unc):
            if not isinstance(u, dict) or not all(k in u for k in ("target", "code", "level", "detail", "action")):
                problems.append(f"uncertainties[{i}] 缺少 target/code/level/detail/action")
                break
    if case is not None and isinstance(case.get("output_contract"), dict):
        cfields = case["output_contract"].get("fields") or []
        for f in cfields:
            if not isinstance(f, dict):
                continue
            fname = str(f.get("name") or "").strip()
            if not fname:
                continue
            if fname not in obj:
                problems.append(f"输出契约要求顶层字段 {fname} 缺失")
                continue
            val = obj[fname]
            ftype = f.get("type")
            if ftype and val is not None and not contract_type_ok(val, ftype):
                problems.append(f"输出契约字段 {fname} 类型应为 {ftype}，当前为 {type(val).__name__}")
            if f.get("children") and isinstance(val, dict):
                for ch in f["children"]:
                    if not isinstance(ch, dict) or not ch.get("name"):
                        continue
                    cname = str(ch["name"]).strip()
                    if cname not in val:
                        problems.append(f"输出契约要求 {fname}.{cname} 缺失")
                    elif ch.get("type") and val[cname] is not None and not contract_type_ok(val[cname], ch["type"]):
                        problems.append(f"输出契约字段 {fname}.{cname} 类型应为 {ch['type']}")
    return problems
