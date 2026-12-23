"""Verification engine: per-target fidelity checks, verdicts and result contract check."""
from __future__ import annotations

import re

from rw_protect import compare
from rw_tells import analyze, content_units, soft_mask_spans

KEEP_HINT_RE = re.compile(r"(原样|保留|不改|无需|保持不变|保持原样|keep as is|keep it|unchanged|no change|leave as)", re.I)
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


EMPTY_FACTS = {
    "numbers": {"total": 0, "missing": [], "added": []},
    "citations": {"total": 0, "missing": [], "added": []},
    "quotes": {"total": 0}, "locators": {"total": 0}, "terms": {"total": 0, "extra": 0},
}
EMPTY_CLAIMS = {
    "plan": {"original": [], "rewrite": []}, "done": {"original": [], "rewrite": []},
    "tentative": {"original": [], "rewrite": []},
    "hedges": {"original": 0, "rewrite": 0}, "negations": {"original": 0, "rewrite": 0},
    "directions": {"original": [], "rewrite": []}, "scope": {"original": [], "rewrite": []},
}


def verify_target(original: str, rewrite: str, *, note: str = "", policy: dict | None = None,
                  lang: str | None = None, locked: list[str] | None = None,
                  target_id: str | None = None) -> dict:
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
        "length_ratio": length_ratio,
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
            r = verify_target(t["paragraph"], "", note=t["note"], policy=policy, lang=case.get("language"), locked=t.get("locked"), target_id=t["id"])
            r["failures"].insert(0, {"code": "F_MISSING_DRAFT", "detail": f"草稿中缺少目标 {t['id']} 的改写文本"})
            r["verdict"] = "fail"
            results.append(r)
            continue
        results.append(verify_target(t["paragraph"], drafts[t["id"]], note=t["note"], policy=policy,
                                     lang=case.get("language"), locked=t.get("locked"), target_id=t["id"]))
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
    return out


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
                for key in ("id", "original", "rewrite", "fidelity_checklist", "verdict"):
                    if key not in d:
                        problems.append(f"deliverables[{i}] 缺少字段 {key}")
                if d.get("verdict") != "fail" and (not isinstance(d.get("rewrite"), str) or not d["rewrite"].strip()):
                    problems.append(f"{d.get('id')} 的 rewrite 为空但状态不是 fail")
                if not isinstance(d.get("fidelity_checklist"), dict):
                    problems.append(f"{d.get('id')} 的 fidelity_checklist 必须是对象")
            if len(seen) != len(set(map(str, seen))):
                problems.append("result.deliverables 中存在重复编号")
            if case is not None:
                want = [t["id"] for t in case["targets"]]
                if seen != want:
                    problems.append(f"deliverables 编号与输入不一致: 结果={seen} 输入={want}")
        if not isinstance(res.get("fidelity_checklist"), list):
            problems.append("result.fidelity_checklist 必须是数组")
    ev = obj.get("evidence")
    if not isinstance(ev, dict) or not ev:
        problems.append("evidence 必须是非空对象")
    unc = obj.get("uncertainties")
    if not isinstance(unc, list):
        problems.append("uncertainties 必须是数组")
    return problems
