"""Assemble the contract-shaped result.json from verified drafts and a fidelity checklist."""
from __future__ import annotations

from rw_io import CaseError
from rw_rewrite import rewrite_text
from rw_tells import CATALOG_VERSION
from rw_verify import check_contract, verify_case, verify_target

TOOL_NAME = "writing-rewrite"
VERDICT_ZH = {"pass": "通过", "needs_review": "需复核", "fail": "未通过"}
GROUP_STATUS_ZH = {"pass": "通过", "warn": "需复核", "fail": "未通过"}
GROUP_ORDER = ["facts_and_terms", "citations_and_quotes", "evidence_and_claim", "ai_style_fix", "scope_and_length"]
GROUP_CODES = {
    "facts_and_terms": {
        "label": "事实与术语保真（数字、术语、定位、锁定片段）",
        "fail": {"F_EMPTY", "F_NUMBER_MISSING", "F_NUMBER_ADDED", "F_TERM_MISSING", "F_LOCATOR_MISSING", "F_LOCKED_CHANGED"},
        "warn": {"W_LOCKED_SPACING"},
    },
    "citations_and_quotes": {
        "label": "引文、归属与引语",
        "fail": {"F_CITATION_MISSING", "F_CITATION_ADDED", "F_CITATION_MOVED", "F_QUOTE_CHANGED"},
        "warn": set(),
    },
    "evidence_and_claim": {
        "label": "研究状态、否定范围与论断强度",
        "fail": {"F_STATUS_PLAN_ERASED", "F_STATUS_UPGRADED", "F_HEDGE_REDUCED", "F_NEGATION_DROPPED", "F_NEGATION_ADDED", "F_DIRECTION_DROPPED", "F_DIRECTION_ADDED", "F_SCOPE_DROPPED", "F_SCOPE_ADDED"},
        "warn": {"W_EVIDENCE_WEAKENED", "W_TENTATIVE_REMOVED", "W_HEDGE_ADDED"},
    },
    "ai_style_fix": {
        "label": "AI 特征清理与表达改善",
        "fail": set(),
        "warn": {"W_RESIDUAL_TELLS", "W_TELL_ADDED", "W_NO_IMPROVEMENT", "W_WEAK_IMPROVEMENT", "W_UNCHANGED_TELLS"},
    },
    "scope_and_length": {
        "label": "锁定范围、长度与内容保持",
        "fail": {"F_LOCKED_CHANGED"},
        "warn": {"W_LENGTH_OUTLIER", "W_LOW_CONTENT_RECALL", "W_LOCKED_SPACING"},
    },
}


def build_checklist(v: dict) -> dict:
    fails = v["failures"]
    warns = v["warnings"]
    out: dict[str, dict] = {}
    for g in GROUP_ORDER:
        spec = GROUP_CODES[g]
        gf = [x for x in fails if x["code"] in spec["fail"]]
        gw = [x for x in warns if x["code"] in spec["warn"]]
        status = "fail" if gf else ("warn" if gw else "pass")
        out[g] = {
            "label": spec["label"],
            "status": status,
            "status_zh": GROUP_STATUS_ZH[status],
            "checks": [x["code"] for x in gf + gw],
            "details": [f"{x['code']}: {x['detail']}" for x in gf + gw],
            "summary": "",
        }
    f = v["facts"]
    num, cit = f["numbers"], f["citations"]
    out["facts_and_terms"]["summary"] = (
        f"数字 {num['total'] - len(num['missing'])}/{num['total']}，术语 {f['terms']['total']}，"
        f"定位 {f['locators']['total']}；锁定片段{'完好' if v['locked_ok'] else '被改动'}"
    )
    moved = any(c["code"] == "F_CITATION_MOVED" for c in fails)
    out["citations_and_quotes"]["summary"] = (
        f"引文 {cit['total'] - len(cit['missing'])}/{cit['total']} 保留、归属{'异常' if moved else '正常'}；"
        f"引语 {f['quotes']['total']} 处逐字保留"
    )
    cl = v["claims"]
    out["evidence_and_claim"]["summary"] = (
        f"计划标记 {len(cl['plan']['rewrite'])}/{len(cl['plan']['original'])}，完成标记 {len(cl['done']['rewrite'])}/{len(cl['done']['original'])}，"
        f"限定 {cl['hedges']['rewrite']}/{cl['hedges']['original']}，否定 {cl['negations']['rewrite']}/{cl['negations']['original']}，"
        f"方向 {cl['directions']['rewrite'] or '无'}，范围 {cl['scope']['rewrite'] or '无'}"
    )
    if v["kept"]:
        out["ai_style_fix"]["summary"] = f"原样保留：{v['kept_reason']}（tell {v['tell_before']} → {v['tell_after']}）"
    else:
        out["ai_style_fix"]["summary"] = (
            f"tell {v['tell_before']} → {v['tell_after']}（降幅 {round(v['tell_drop_ratio'] * 100, 1)}%），"
            f"改稿残留规则命中 {len(v['hits_after'])} 处"
        )
    out["scope_and_length"]["summary"] = (
        f"长度比 {v['length_ratio']}，内容单元保持率 {v['content']['recall']}，"
        f"锁定片段{'完好' if v['locked_ok'] else '被改动'}"
    )
    return out


def build_deliverable(t: dict, v: dict, action: str) -> dict:
    checklist = build_checklist(v)
    unresolved = [f"{x['code']}: {x['detail']}" for x in v["failures"] + v["warnings"]]
    return {
        "id": t["id"],
        "action": action,
        "note": t["note"],
        "highlights": t["highlights"],
        "original": v["original"],
        "rewrite": v["rewrite"],
        "replace_ready": v["verdict"] != "fail" and bool(v["rewrite"].strip()),
        "reason_if_kept": v["kept_reason"] if v["kept"] else None,
        "verdict": v["verdict"],
        "fidelity_checklist": checklist,
        "unresolved": unresolved,
        "metrics": {
            "tell_before": v["tell_before"],
            "tell_after": v["tell_after"],
            "tell_drop_ratio": v["tell_drop_ratio"],
            "length_ratio": v["length_ratio"],
            "content_recall": v["content"]["recall"],
            "unchanged": v["unchanged"],
            "kept": v["kept"],
        },
    }


def _global_uncertainties(case: dict, fallback_used: list[str]) -> list[dict]:
    out = [
        {
            "target": None, "code": "U_SCOPE", "level": "info",
            "detail": "确定性核对只覆盖可精确比对的项目（数字与单位、引文、引语、定位、缩写/配置术语、研究状态、限定、否定、方向与范围量词、锁定片段）；等义改写、隐含语义等价、领域术语与引文真实性仍需作者或评审复核。",
            "action": "保留在交付说明中，供复核者定位核对范围",
        },
        {
            "target": None, "code": "U_NOT_CHECKED", "level": "info",
            "detail": "未联网核验引文与原文献；中文数词（如“三座”“百分之十”）以及不借助线索词的隐含因果、外推与断言强度变化不在脚本比对范围。",
            "action": "涉及此类改写时由作者人工比对原稿",
        },
        {
            "target": None, "code": "U_TOOL_SCOPE", "level": "info",
            "detail": "规则改写器（guarded）只是保真下限与回退稿，语言质量有限；最终替换稿应由执行代理按编辑目标撰写，并经 verify 核对后交付。",
            "action": "仅作为回退与对照",
        },
    ]
    for w in case.get("warnings", []):
        out.append({"target": None, "code": "U_INPUT_WARNING", "level": "review", "detail": w, "action": "核对输入材料中的编号、高亮与格式"})
    if fallback_used:
        out.append({
            "target": ",".join(fallback_used), "code": "U_FALLBACK_USED", "level": "review",
            "detail": "以下目标的自拟草稿未通过保真核对，已替换为 guarded 规则回退稿: " + "、".join(fallback_used),
            "action": "复核回退稿的表达质量，条件允许时按 references/rules.md 重新撰写",
        })
    return out


def build_result(case: dict, drafts: dict, policy: dict | None = None, fallback: str | None = None,
                 source_cmd: str | None = None) -> dict:
    policy = policy or {}
    drafts = drafts or {}
    no_drafts = not drafts
    verify = verify_case(case, drafts, policy)
    deliverables: list[dict] = []
    evidence_targets: list[dict] = []
    checklist_rows: list[dict] = []
    uncertainties: list[dict] = []
    fallback_used: list[str] = []
    review_ids: list[str] = []
    for t, v in zip(case["targets"], verify["results"]):
        action = "keep" if v["kept"] else "rewrite"
        chosen = v
        if v["verdict"] == "fail" and fallback == "guarded":
            cand = rewrite_text(t["paragraph"], "guarded", policy, case.get("language"))
            cand_v = verify_target(t["paragraph"], cand["text"], note=t["note"], policy=policy,
                                   lang=case.get("language"), locked=t.get("locked"), target_id=t["id"])
            if cand_v["verdict"] != "fail":
                chosen = cand_v
                action = "rule_fallback"
                fallback_used.append(t["id"])
        d = build_deliverable(t, chosen, action)
        deliverables.append(d)
        evidence_targets.append({
            "id": t["id"],
            "note": t["note"],
            "highlights": t["highlights"],
            "tell_before": chosen["tell_before"],
            "tell_after": chosen["tell_after"],
            "tell_hits_before": [f"{h['rule']}:{h['match']}" for h in chosen["hits_before"]],
            "tell_hits_after": [f"{h['rule']}:{h['match']}" for h in chosen["hits_after"]],
            "facts": chosen["facts"],
            "claims": chosen["claims"],
            "content_recall": chosen["content"]["recall"],
            "content_units_total": chosen["content"]["total"],
            "content_units_dropped": chosen["content"]["dropped"],
            "length_ratio": chosen["length_ratio"],
            "locked_ok": chosen["locked_ok"],
            "failures": [x["code"] for x in chosen["failures"]],
            "warnings": [x["code"] for x in chosen["warnings"]],
            "rule_fallback": t["id"] in fallback_used,
        })
        checklist_rows.append({
            "id": d["id"],
            "changed": not d["metrics"]["unchanged"],
            "kept": d["metrics"]["kept"],
            "verdict": d["verdict"],
            "status_zh": VERDICT_ZH[d["verdict"]],
            "group_status": {g: d["fidelity_checklist"][g]["status"] for g in GROUP_ORDER},
            "original_excerpt": t["paragraph"][:48] + ("…" if len(t["paragraph"]) > 48 else ""),
            "rewrite_excerpt": d["rewrite"][:48] + ("…" if len(d["rewrite"]) > 48 else ""),
            "review_flags": list(d["unresolved"]),
        })
        if chosen["verdict"] != "pass":
            review_ids.append(t["id"])
        for x in chosen["failures"]:
            uncertainties.append({
                "target": t["id"], "code": x["code"], "level": "blocking", "detail": x["detail"],
                "action": "该段未达可交付标准：按 references/rules.md 重写后重新运行 verify，或用 --fallback guarded 的保守结果并人工复核",
            })
        for x in chosen["warnings"]:
            uncertainties.append({
                "target": t["id"], "code": x["code"], "level": "review", "detail": x["detail"],
                "action": "复核该段语义等价与表达质量，必要时回到原稿核对",
            })
    if no_drafts:
        uncertainties.insert(0, {"target": None, "code": "U_NO_DRAFTS", "level": "blocking", "detail": "未提供任何改写草稿，result 中仅保留原稿占位。", "action": "先用 draft 或人工撰写生成草稿，再用 assemble 重新组装"})
    for u in _global_uncertainties(case, fallback_used):
        uncertainties.append(u)

    final_verdicts = [d["verdict"] for d in deliverables]
    counts = {
        "targets": len(deliverables),
        "pass": final_verdicts.count("pass"),
        "needs_review": final_verdicts.count("needs_review"),
        "fail": final_verdicts.count("fail"),
        "kept": sum(1 for d in deliverables if d.get("action") == "keep"),
        "fallback_used": len(fallback_used),
    }
    if no_drafts:
        status = "无法判断"
        reason = "没有可核对的改写草稿，无法判断交付质量"
    elif counts["fail"] == 0 and counts["needs_review"] == 0:
        status = "成功"
        reason = "全部编号目标通过保真与 AI 特征核对，可直接替换"
    elif counts["fail"] == 0:
        status = "部分完成"
        reason = f"保真核对全部通过，但有 {counts['needs_review']} 个目标留有复核项: {', '.join(review_ids)}"
    elif counts["pass"] + counts["needs_review"] > 0:
        bad = [d["id"] for d in deliverables if d["verdict"] == "fail"]
        status = "部分完成"
        reason = f"{counts['fail']} 个目标未通过保真核对（{', '.join(bad)}），其余目标可交付"
    else:
        status = "失败"
        reason = "全部编号目标未通过保真核对，需按 verify 报告修正或改用 guarded 回退后重试"

    tbs = [d["metrics"]["tell_before"] for d in deliverables]
    tas = [d["metrics"]["tell_after"] for d in deliverables]
    summary = {
        "targets": len(deliverables),
        "pass": counts["pass"],
        "needs_review": counts["needs_review"],
        "fail": counts["fail"],
        "kept": counts["kept"],
        "fallback_used": len(fallback_used),
        "tell_before_mean": round(sum(tbs) / len(tbs), 2) if tbs else 0.0,
        "tell_after_mean": round(sum(tas) / len(tas), 2) if tas else 0.0,
        "fully_delivered": counts["fail"] == 0 and not no_drafts,
    }
    locked_info = {
        "count": len(case["locked_paragraphs"]),
        "refs": [p["ref"] for p in case["locked_paragraphs"]],
        "statement": "未编号/锁定段落不在编辑范围，未作任何改动；仅交付编号目标的替换稿。" if case["locked_paragraphs"] else "输入未提供锁定段落；仍只处理编号目标。",
    }
    evidence = {
        "source": case["source"],
        "case_id": case["case_id"],
        "language": case["language"],
        "tool": {
            "name": TOOL_NAME,
            "catalog": CATALOG_VERSION,
            "policy": policy.get("policy_version", "rw-policy-v1"),
            "command": source_cmd or "assemble",
        },
        "policy_snapshot": {k: policy.get(k) for k in ("keep_threshold", "keep_hint_threshold", "min_tell_drop_ratio", "length_ratio_min", "length_ratio_max", "content_recall_min", "extra_terms")},
        "targets": evidence_targets,
        "locked_paragraphs": [p["ref"] for p in case["locked_paragraphs"]],
        "deterministic": True,
        "external_lookup": False,
        "notes": "所有保护项与规则特征均由 scripts/rewrite.py verify 从原文与改稿重新计算；同一输入重复运行输出逐字节一致。",
    }
    result_obj = {
        "case_id": case["case_id"],
        "result": {
            "language": case["language"],
            "instructions": case["instructions"],
            "deliverables": deliverables,
            "fidelity_checklist": checklist_rows,
            "locked_paragraphs_untouched": locked_info,
            "summary": summary,
        },
        "evidence": evidence,
        "status": status,
        "status_detail": {"reason": reason, "counts": counts, "requires_review": review_ids},
        "uncertainties": uncertainties,
    }
    problems = check_contract(result_obj, case, policy)
    if problems:
        raise CaseError("E_CONTRACT", "内部组装的结果未通过契约自检: " + "；".join(problems[:4]))
    return result_obj


def summarize_result(obj: dict) -> str:
    detail = obj.get("status_detail", {})
    lines = [f"case_id={obj.get('case_id')} status={obj.get('status')} | {detail.get('reason', '')}"]
    res = obj.get("result", {})
    for d in res.get("deliverables", []):
        m = d.get("metrics", {})
        lines.append(
            f"  {d['id']} [{d['verdict']}] {d['action']}: tell {m.get('tell_before')}→{m.get('tell_after')} "
            f"len×{m.get('length_ratio')} recall {m.get('content_recall')} unresolved={len(d.get('unresolved', []))}"
        )
        for u in d.get("unresolved", []):
            lines.append(f"      - {u}")
    s = res.get("summary", {})
    lines.append(
        f"  合计: pass={s.get('pass')} needs_review={s.get('needs_review')} fail={s.get('fail')} "
        f"kept={s.get('kept')} fallback={s.get('fallback_used')} tell均值 {s.get('tell_before_mean')}→{s.get('tell_after_mean')}"
    )
    return "\n".join(lines)
