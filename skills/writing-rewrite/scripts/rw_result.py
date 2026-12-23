"""Assemble the contract-shaped result.json from verified drafts and a fidelity checklist."""
from __future__ import annotations

from rw_io import CaseError
from rw_rewrite import rewrite_text
from rw_tells import CATALOG_VERSION
from rw_verify import check_contract, contract_type_ok, verify_case, verify_target

TOOL_NAME = "writing-rewrite"
VERDICT_ZH = {"pass": "通过", "needs_review": "需复核", "fail": "未通过"}
GROUP_STATUS_ZH = {"pass": "通过", "warn": "需复核", "fail": "未通过"}
GROUP_ORDER = ["facts_and_terms", "citations_and_quotes", "evidence_and_claim", "ai_style_fix", "scope_and_length"]
GROUP_CODES = {
    "facts_and_terms": {
        "label": "事实与术语保真（数字、中文数词、公式与链接、术语、定义、语言、定位、锁定片段）",
        "fail": {"F_EMPTY", "F_NUMBER_MISSING", "F_NUMBER_ADDED", "F_CN_NUM_MISSING", "F_CN_NUM_ADDED", "F_TERM_MISSING", "F_DEFINITION_DROPPED", "F_LOCATOR_MISSING", "F_LOCKED_CHANGED", "F_LANGUAGE_MISMATCH", "F_FORMULA_CHANGED", "F_URL_CHANGED"},
        "warn": {"W_LOCKED_SPACING", "W_DEFINITION_ADDED"},
    },
    "citations_and_quotes": {
        "label": "引文、归属与引语",
        "fail": {"F_CITATION_MISSING", "F_CITATION_ADDED", "F_CITATION_MOVED", "F_QUOTE_CHANGED"},
        "warn": set(),
    },
    "evidence_and_claim": {
        "label": "研究状态、条件、比较基准、示例状态、序次、否定范围、因果与转折连接、适用边界与论断强度",
        "fail": {"F_STATUS_PLAN_ERASED", "F_STATUS_UPGRADED", "F_HEDGE_REDUCED", "F_NEGATION_DROPPED", "F_NEGATION_ADDED", "F_NEGATION_CLASS_DROPPED", "F_DIRECTION_DROPPED", "F_DIRECTION_ADDED", "F_SCOPE_DROPPED", "F_SCOPE_ADDED", "F_CONDITION_DROPPED", "F_COMPARATOR_DROPPED", "F_EXAMPLE_ERASED", "F_ORDER_REVERSED", "F_CAUSAL_DROPPED", "F_BOUNDARY_DROPPED"},
        "warn": {"W_EVIDENCE_WEAKENED", "W_TENTATIVE_REMOVED", "W_HEDGE_ADDED", "W_CONDITION_ADDED", "W_COMPARATOR_ADDED", "W_EXAMPLE_ADDED", "W_ORDER_SIMPLIFIED", "W_ORDER_ADDED", "W_CAUSAL_ADDED", "W_CONSEQ_DROPPED", "W_CONSEQ_ADDED", "W_CONTRAST_ADDED"},
    },
    "ai_style_fix": {
        "label": "AI 特征清理、高亮表达处理与表达改善",
        "fail": set(),
        "warn": {"W_RESIDUAL_TELLS", "W_TELL_ADDED", "W_NO_IMPROVEMENT", "W_WEAK_IMPROVEMENT", "W_UNCHANGED_TELLS", "W_HIGHLIGHT_UNCHANGED"},
    },
    "scope_and_length": {
        "label": "锁定范围、长度与信息保持",
        "fail": {"F_LOCKED_CHANGED", "F_MISSING_DRAFT"},
        "warn": {"W_LENGTH_OUTLIER", "W_LOW_CONTENT_RECALL", "W_LOW_INFORMATION_RECALL", "W_LOCKED_SPACING"},
    },
}


def protected_count(facts: dict, claims: dict) -> int:
    hard = sum(facts.get(k, {}).get("total", 0) for k in ("numbers", "citations", "quotes", "locators", "terms", "cn_numbers", "formulas", "code", "urls"))
    soft = claims.get("hedges", {}).get("original", 0) + claims.get("negations", {}).get("original", 0)
    soft += len(claims.get("negation_classes", {}).get("original", []))
    soft += sum(len(claims.get(k, {}).get("original", [])) for k in ("directions", "scope", "order", "causal", "consequence", "contrast", "boundary"))
    soft += sum(len(claims.get(k, {}).get("original", {})) for k in ("conditions", "comparators", "definitions", "examples"))
    return hard + soft


def _items(v: dict) -> dict:
    f, cl = v["facts"], v["claims"]
    num, cit, cn = f["numbers"], f["citations"], f["cn_numbers"]
    fm = f.get("formulas", {"total": 0, "changed": []})
    code_total = f.get("code", {}).get("total", 0)
    url_total = f.get("urls", {}).get("total", 0)
    out: dict[str, list] = {g: [] for g in GROUP_ORDER}
    out["facts_and_terms"] = [
        f"数字与单位：保留 {num['total'] - len(num['missing'])}/{num['total']}" + (f"，缺失 {num['missing']}" if num["missing"] else "") + (f"，新增 {num['added']}" if num["added"] else ""),
        f"中文数词：保留 {cn['total'] - len(cn['missing'])}/{cn['total']}" + (f"，缺失 {cn['missing']}" if cn["missing"] else "") + (f"，新增 {cn['added']}" if cn["added"] else ""),
        f"公式/行内代码/链接：共 {fm['total'] + code_total + url_total} 处" + (f"，被改动 {fm['changed']}" if fm.get("changed") else "，全部原样保留"),
        f"术语 {f['terms']['total']} 个、定位 {f['locators']['total']} 处、锁定片段{'完好' if v['locked_ok'] else '被改动'}；语言{'一致' if v.get('language_ok', True) else '疑似切换'}",
    ]
    checks = f.get("citation_checks", [])
    moved = any(c["code"] == "F_CITATION_MOVED" for c in v["failures"])
    anchor_txt = ("归属锚点最低重合度 " + str(min(c["anchor_overlap"] for c in checks))) if checks else "无引文"
    out["citations_and_quotes"] = [
        f"引文：保留 {cit['total'] - len(cit['missing'])}/{cit['total']}" + (f"，缺失 {cit['missing']}" if cit["missing"] else "") + (f"，新增 {cit['added']}" if cit["added"] else ""),
        f"引文归属：{anchor_txt}" + ("，存在被移动的引文" if moved else "，均紧随其支持的主张"),
        f"引语：{f['quotes']['total']} 处" + ("，存在缺失或改写" if any(c["code"] == "F_QUOTE_CHANGED" for c in v["failures"]) else "，逐字保留"),
    ]
    ncls = cl.get("negation_classes", {"original": [], "rewrite": []})
    out["evidence_and_claim"] = [
        f"研究状态：计划标记 {cl['plan']['rewrite'] or '无'}（原稿 {cl['plan']['original'] or '无'}）；完成标记 {cl['done']['rewrite'] or '无'}（原稿 {cl['done']['original'] or '无'}）",
        f"强度与否定：限定 {cl['hedges']['rewrite']}/{cl['hedges']['original']}，否定 {cl['negations']['rewrite']}/{cl['negations']['original']}，否定类型 {ncls.get('rewrite') or '无'}（原稿 {ncls.get('original') or '无'}）",
        f"方向与范围：方向 {cl['directions']['rewrite'] or '无'}（原稿 {cl['directions']['original'] or '无'}），范围 {cl['scope']['rewrite'] or '无'}（原稿 {cl['scope']['original'] or '无'}）",
        f"逻辑连接：因果 {cl.get('causal', {}).get('rewrite') or '无'}（原稿 {cl.get('causal', {}).get('original') or '无'}），结果连接 {cl.get('consequence', {}).get('rewrite') or '无'}（原稿 {cl.get('consequence', {}).get('original') or '无'}），转折 {cl.get('contrast', {}).get('rewrite') or '无'}（原稿 {cl.get('contrast', {}).get('original') or '无'}）",
        f"条件/比较/示例/序次：条件 {cl['conditions']['rewrite'] or '无'}（原稿 {cl['conditions']['original'] or '无'}），比较基准 {cl['comparators']['rewrite'] or '无'}，示例状态 {cl['examples']['rewrite'] or '无'}，序次 {cl['order']['original']}→{cl['order']['rewrite']}",
        f"适用边界：{cl.get('boundary', {}).get('rewrite') or '无'}（原稿 {cl.get('boundary', {}).get('original') or '无'}）",
    ]
    hl = v.get("highlights") or {"total": 0, "resolved": 0, "unresolved": []}
    if v["kept"]:
        out["ai_style_fix"] = [f"原样保留理由：{v['kept_reason']}"]
    else:
        residual = [h["rule"] + ":" + h["match"] for h in v["hits_after"]][:5]
        out["ai_style_fix"] = [
            f"tell 分：{v['tell_before']} → {v['tell_after']}（降幅 {round(v['tell_drop_ratio'] * 100, 1)}%）",
            f"原稿高亮表达：已处理 {hl['resolved']}/{hl['total']}" + (f"，仍逐字残留 {hl['unresolved'][:4]}" if hl["unresolved"] else ""),
            f"改稿残留规则命中：{residual or '无'}",
        ]
    em = v["edit_map"]["stats"]
    out["scope_and_length"] = [
        f"原稿 {len(v['original'])} 字符 → 改稿 {len(v['rewrite'])} 字符（长度比 {v['length_ratio']}）；内容单元保持率 {v['content']['recall']}，去套话信息保持率 {v['information']['recall']}",
        f"逐处改动 {v['edit_map']['edits_total']} 条（改 {em['sentences_modified']}/删 {em['sentences_removed']}/增 {em['sentences_added']} 句），触及保护项 {em['protected_touch_count']} 处",
        f"编辑范围：仅编号段 {v.get('target_id') or ''}；锁定片段{'完好' if v['locked_ok'] else '被改动'}",
    ]
    return out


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
            "items": [],
        }
    f = v["facts"]
    num, cit = f["numbers"], f["citations"]
    cn = f.get("cn_numbers", {"total": 0, "missing": [], "added": []})
    fm = f.get("formulas", {"total": 0, "changed": []})
    total_special = fm["total"] + f.get("code", {}).get("total", 0) + f.get("urls", {}).get("total", 0)
    out["facts_and_terms"]["summary"] = (
        f"数字 {num['total'] - len(num['missing'])}/{num['total']}，中文数词 {cn['total'] - len(cn['missing'])}/{cn['total']}，"
        f"公式/代码/链接 {total_special} 处（改动 {len(fm.get('changed', []))}），术语 {f['terms']['total']}，定位 {f['locators']['total']}，"
        f"语言{'一致' if v.get('language_ok', True) else '疑似被切换'}；锁定片段{'完好' if v['locked_ok'] else '被改动'}"
    )
    moved = any(c["code"] == "F_CITATION_MOVED" for c in fails)
    checks = f.get("citation_checks", [])
    anchor_min = min((c["anchor_overlap"] for c in checks), default=None)
    anchor_txt = f"（归属锚点重合度最低 {anchor_min}）" if anchor_min is not None else ""
    out["citations_and_quotes"]["summary"] = (
        f"引文 {cit['total'] - len(cit['missing'])}/{cit['total']} 保留、归属{'异常' if moved else '正常'}{anchor_txt}；"
        f"引语 {f['quotes']['total']} 处逐字保留"
    )
    cl = v["claims"]
    ncls = cl.get("negation_classes", {})
    out["evidence_and_claim"]["summary"] = (
        f"计划标记 {len(cl['plan']['rewrite'])}/{len(cl['plan']['original'])}，完成标记 {len(cl['done']['rewrite'])}/{len(cl['done']['original'])}，"
        f"限定 {cl['hedges']['rewrite']}/{cl['hedges']['original']}，否定 {cl['negations']['rewrite']}/{cl['negations']['original']}（类型 {ncls.get('rewrite') or '无'}），"
        f"方向 {cl['directions']['rewrite'] or '无'}，范围 {cl['scope']['rewrite'] or '无'}，"
        f"条件 {len(cl['conditions']['rewrite'])}/{len(cl['conditions']['original'])}，比较基准 {len(cl['comparators']['rewrite'])}/{len(cl['comparators']['original'])}，"
        f"定义 {len(cl['definitions']['rewrite'])}/{len(cl['definitions']['original'])}，示例状态 {len(cl['examples']['rewrite'])}/{len(cl['examples']['original'])}，"
        f"因果 {cl.get('causal', {}).get('rewrite') or '无'}，结果连接 {cl.get('consequence', {}).get('rewrite') or '无'}，转折 {cl.get('contrast', {}).get('rewrite') or '无'}，"
        f"边界 {cl.get('boundary', {}).get('rewrite') or '无'}，序次 {cl['order']['original']}→{cl['order']['rewrite']}"
    )
    if v["kept"]:
        out["ai_style_fix"]["summary"] = f"原样保留：{v['kept_reason']}（tell {v['tell_before']} → {v['tell_after']}）"
    else:
        hl = v.get("highlights") or {"total": 0, "resolved": 0, "unresolved": []}
        out["ai_style_fix"]["summary"] = (
            f"tell {v['tell_before']} → {v['tell_after']}（降幅 {round(v['tell_drop_ratio'] * 100, 1)}%），"
            f"高亮表达处理 {hl['resolved']}/{hl['total']}，改稿残留规则命中 {len(v['hits_after'])} 处，逐处改动 {v['edit_map']['edits_total']} 条"
        )
    em_stats = v["edit_map"]["stats"]
    out["scope_and_length"]["summary"] = (
        f"长度比 {v['length_ratio']}，内容单元保持率 {v['content']['recall']}，去套话信息保持率 {v['information']['recall']}，"
        f"句改动 {em_stats['sentences_modified']}/删 {em_stats['sentences_removed']}/增 {em_stats['sentences_added']}，"
        f"触及保护项 {em_stats['protected_touch_count']} 处，锁定片段{'完好' if v['locked_ok'] else '被改动'}"
    )
    item_map = _items(v)
    for g in GROUP_ORDER:
        out[g]["items"] = item_map[g]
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
        "edit_map": v["edit_map"],
        "unresolved": unresolved,
        "metrics": {
            "tell_before": v["tell_before"],
            "tell_after": v["tell_after"],
            "tell_drop_ratio": v["tell_drop_ratio"],
            "length_ratio": v["length_ratio"],
            "content_recall": v["content"]["recall"],
            "information_recall": v["information"]["recall"],
            "edit_count": v["edit_map"]["edits_total"],
            "protected_touch_count": v["edit_map"]["stats"]["protected_touch_count"],
            "language_ok": v["language_ok"],
            "unchanged": v["unchanged"],
            "kept": v["kept"],
            "highlight_total": (v.get("highlights") or {}).get("total", 0),
            "highlight_resolved": (v.get("highlights") or {}).get("resolved", 0),
            "highlight_unresolved": len((v.get("highlights") or {}).get("unresolved", [])),
        },
    }


def _global_uncertainties(case: dict, fallback_used: list[str], fallback: str | None = None) -> list[dict]:
    out = [
        {
            "target": None, "code": "U_SCOPE", "level": "info",
            "detail": "确定性核对只覆盖可精确比对的项目（数字与单位、中文数词、引文及其归属锚点、引语、定位、缩写/配置术语与自定义术语、定义/命名句式、公式与等式、行内代码、链接与 DOI、研究状态、条件前提、比较基准、示例/假想状态、序次词、限定、否定及其类型、方向与范围量词、因果/结果/转折连接、适用边界、高亮表达处理、语言一致性、锁定片段）；等义改写、隐含语义等价、领域术语与引文真实性仍需作者或评审复核。",
            "action": "保留在交付说明中，供复核者定位核对范围",
        },
        {
            "target": None, "code": "U_NOT_CHECKED", "level": "info",
            "detail": "未联网核验引文与原文献；英文拼写数词（如 three、twelve percent）、公式与符号的语义推导、不借助线索词的隐含因果/外推/断言强度变化，以及用同义说法绕过因果与边界线索的改写，不在脚本比对范围，需人工比对。",
            "action": "涉及此类改写时由作者人工比对原稿",
        },
        {
            "target": None, "code": "U_TOOL_SCOPE", "level": "info",
            "detail": "规则改写器（guarded/polish）只是保真下限与回退稿，语言质量有限；最终替换稿必须由执行代理按 plan 的编辑目标撰写 drafts.json，并经 verify 核对后交付。",
            "action": "仅作为回退与对照",
        },
        {
            "target": None, "code": "U_EDIT_MAP", "level": "info",
            "detail": "逐处改动定位（edit_map）由句级对齐与字符级差异自动生成，理由为对应规则/结构的提示，不等同于语义等价证明；触及保护项的改动已标注 protected_kinds，需逐条复核。",
            "action": "按 deliverables[].edit_map.edits 的 original_span/rewrite_span 定位并人工复核",
        },
    ]
    for w in case.get("warnings", []):
        out.append({"target": None, "code": "U_INPUT_WARNING", "level": "review", "detail": w, "action": "核对输入材料中的编号、高亮与格式"})
    if fallback_used:
        out.append({
            "target": ",".join(fallback_used), "code": "U_FALLBACK_USED", "level": "review",
            "detail": f"以下目标的自拟草稿未通过保真核对，已替换为 {fallback or 'guarded'} 规则回退稿: " + "、".join(fallback_used),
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
    fail_codes: dict[str, int] = {}
    warn_codes: dict[str, int] = {}
    edits_total = 0
    protected_total = 0
    changed_sentences = 0
    info_recalls: list[float] = []
    for t, v in zip(case["targets"], verify["results"]):
        action = "keep" if v["kept"] else "rewrite"
        chosen = v
        if v["verdict"] == "fail" and fallback in ("guarded", "polish"):
            cand = rewrite_text(t["paragraph"], fallback, policy, case.get("language"))
            cand_v = verify_target(t["paragraph"], cand["text"], note=t["note"], policy=policy,
                                   lang=case.get("language"), locked=t.get("locked"), target_id=t["id"],
                                   highlights=t.get("highlights"))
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
            "highlight_resolution": chosen.get("highlights", {}),
            "tell_before": chosen["tell_before"],
            "tell_after": chosen["tell_after"],
            "tell_hits_before": [f"{h['rule']}:{h['match']}" for h in chosen["hits_before"]],
            "tell_hits_after": [f"{h['rule']}:{h['match']}" for h in chosen["hits_after"]],
            "facts": chosen["facts"],
            "claims": chosen["claims"],
            "content_recall": chosen["content"]["recall"],
            "information_recall": chosen["information"]["recall"],
            "edits_total": chosen["edit_map"]["edits_total"],
            "protected_touch_count": chosen["edit_map"]["stats"]["protected_touch_count"],
            "sentences_changed": sum(chosen["edit_map"]["stats"].get(k, 0) for k in ("sentences_modified", "sentences_removed", "sentences_added")),
            "language_ok": chosen["language_ok"],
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
            "tell_before": chosen["tell_before"],
            "tell_after": chosen["tell_after"],
            "information_recall": chosen["information"]["recall"],
            "highlight_unresolved": len(chosen.get("highlights", {}).get("unresolved", [])),
            "edit_stats": {k: chosen["edit_map"]["stats"].get(k, 0) for k in ("sentences_modified", "sentences_removed", "sentences_added", "protected_touch_count")},
            "original_excerpt": t["paragraph"][:48] + ("…" if len(t["paragraph"]) > 48 else ""),
            "rewrite_excerpt": d["rewrite"][:48] + ("…" if len(d["rewrite"]) > 48 else ""),
            "review_flags": list(d["unresolved"]),
        })
        for x in chosen["failures"]:
            fail_codes[x["code"]] = fail_codes.get(x["code"], 0) + 1
        for x in chosen["warnings"]:
            warn_codes[x["code"]] = warn_codes.get(x["code"], 0) + 1
        edits_total += chosen["edit_map"]["edits_total"]
        protected_total += chosen["edit_map"]["stats"].get("protected_touch_count", 0)
        changed_sentences += sum(chosen["edit_map"]["stats"].get(k, 0) for k in ("sentences_modified", "sentences_removed", "sentences_added"))
        info_recalls.append(chosen["information"]["recall"])
        if chosen["verdict"] != "pass":
            review_ids.append(t["id"])
        for x in chosen["failures"]:
            uncertainties.append({
                "target": t["id"], "code": x["code"], "level": "blocking", "detail": x["detail"],
                "action": "该段未达可交付标准：按 references/rules.md 重写后重新运行 verify，或用 --fallback guarded/polish 的保守结果并人工复核",
            })
        for x in chosen["warnings"]:
            uncertainties.append({
                "target": t["id"], "code": x["code"], "level": "review", "detail": x["detail"],
                "action": "复核该段语义等价与表达质量，必要时回到原稿核对",
            })
    if no_drafts:
        uncertainties.insert(0, {"target": None, "code": "U_NO_DRAFTS", "level": "blocking", "detail": "未提供任何改写草稿，result 中仅保留原稿占位。", "action": "先用 draft 或人工撰写生成草稿，再用 assemble 重新组装"})
    for u in _global_uncertainties(case, fallback_used, fallback):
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
        reason = "全部编号目标未通过保真核对，需按 verify 报告修正或改用 guarded/polish 回退后重试"

    tbs = [d["metrics"]["tell_before"] for d in deliverables]
    tas = [d["metrics"]["tell_after"] for d in deliverables]
    summary = {
        "targets": len(deliverables),
        "pass": counts["pass"],
        "needs_review": counts["needs_review"],
        "fail": counts["fail"],
        "kept": counts["kept"],
        "fallback_used": len(fallback_used),
        "fallback_mode": fallback if fallback_used else None,
        "tell_before_mean": round(sum(tbs) / len(tbs), 2) if tbs else 0.0,
        "tell_after_mean": round(sum(tas) / len(tas), 2) if tas else 0.0,
        "tell_drop_ratio_mean": round(sum(d["metrics"]["tell_drop_ratio"] for d in deliverables) / len(deliverables), 3) if deliverables else 0.0,
        "fidelity_pass_rate": round(counts["pass"] / len(deliverables), 3) if deliverables else 0.0,
        "information_recall_mean": round(sum(info_recalls) / len(info_recalls), 3) if info_recalls else 0.0,
        "edits_total": edits_total,
        "sentences_changed_total": changed_sentences,
        "protected_touch_total": protected_total,
        "highlight_total": sum(d["metrics"]["highlight_total"] for d in deliverables),
        "highlight_resolved": sum(d["metrics"]["highlight_resolved"] for d in deliverables),
        "highlight_unresolved": sum(d["metrics"]["highlight_unresolved"] for d in deliverables),
        "fail_codes": dict(sorted(fail_codes.items())),
        "warn_codes": dict(sorted(warn_codes.items())),
        "fully_delivered": counts["fail"] == 0 and not no_drafts,
    }
    locked_items = [{"ref": p["ref"], "text": p["text"], "changed": False} for p in case["locked_paragraphs"]]
    locked_info = {
        "count": len(case["locked_paragraphs"]),
        "refs": [p["ref"] for p in case["locked_paragraphs"]],
        "items": locked_items,
        "statement": "未编号/锁定段落不在编辑范围，未作任何改动；仅交付编号目标的替换稿。" if case["locked_paragraphs"] else "输入未提供锁定段落；仍只处理编号目标。",
    }
    evidence = {
        "source": case["source"],
        "case_id": case["case_id"],
        "language": case["language"],
        "tool": {
            "name": TOOL_NAME,
            "catalog": CATALOG_VERSION,
            "policy": policy.get("policy_version", "rw-policy-v3"),
            "command": source_cmd or "assemble",
        },
        "policy_snapshot": {k: policy.get(k) for k in ("keep_threshold", "keep_hint_threshold", "min_tell_drop_ratio", "length_ratio_min", "length_ratio_max", "content_recall_min", "masked_recall_min", "edit_map_limit", "extra_terms")},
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
            "locked_paragraphs": locked_items,
            "replacements": {d["id"]: d["rewrite"] for d in deliverables if d["verdict"] != "fail" and d["rewrite"].strip()},
            "pending_review": [f"{d['id']}: {u}" for d in deliverables for u in d["unresolved"]],
            "summary": summary,
        },
        "evidence": evidence,
        "status": status,
        "status_detail": {"reason": reason, "counts": counts, "requires_review": review_ids},
        "uncertainties": uncertainties,
    }
    apply_output_contract(result_obj, case)
    problems = check_contract(result_obj, case, policy)
    if problems:
        raise CaseError("E_CONTRACT", "内部组装的结果未通过契约自检: " + "；".join(problems[:4]))
    return result_obj


def _contract_default(t):
    if t == "string":
        return ""
    if t == "array":
        return []
    if t == "object":
        return {}
    if t == "number":
        return 0
    if t == "boolean":
        return False
    return None


def _contract_lookup(name: str, obj: dict, case: dict):
    low = str(name).strip().lower()
    res = obj.get("result") if isinstance(obj.get("result"), dict) else {}
    ev = obj.get("evidence") if isinstance(obj.get("evidence"), dict) else {}
    sd = obj.get("status_detail") if isinstance(obj.get("status_detail"), dict) else {}
    if low in ("case_id", "caseid", "case", "案例编号", "编号"):
        return obj.get("case_id")
    if low in ("result", "main_result", "output", "结果", "主结果"):
        return res
    if low in ("evidence", "依据", "证据"):
        return ev
    if low in ("status", "状态"):
        return obj.get("status")
    if low in ("status_detail", "statusdetail", "状态详情"):
        return sd
    if low in ("uncertainties", "uncertainty", "不确定", "不确定项"):
        return obj.get("uncertainties")
    if low in ("pending_review", "待复核", "待复核项", "待复核列表"):
        return res.get("pending_review")
    if low in ("replacements", "rewritten_passages", "rewrite_passages", "rewrites", "替换稿", "改写稿", "替换文本", "替换映射"):
        return res.get("replacements")
    if low in ("fidelity_checklist", "checklist", "保真核对表", "核对表", "检查报告", "检查清单"):
        return res.get("fidelity_checklist")
    if low in ("deliverables", "per_passage", "passages", "paragraphs", "交付", "交付项", "交付物"):
        return res.get("deliverables")
    if low in ("summary", "汇总", "摘要", "统计", "统计摘要"):
        return res.get("summary")
    if low in ("locked_paragraphs", "locked_paragraphs_untouched", "locked_scope", "locked", "锁定段落", "只读上下文", "只读段落", "锁定范围"):
        return res.get("locked_paragraphs")
    if low in ("instructions", "编辑要求", "编辑说明", "要求说明"):
        return res.get("instructions")
    if low in ("language", "lang", "语言"):
        return res.get("language")
    if low in ("rewrite_diff", "diff", "edits", "edit_map", "改写记录", "修订记录", "修改记录", "改动记录"):
        out = []
        for d in res.get("deliverables", []) or []:
            if isinstance(d, dict):
                out.append({"id": d.get("id"), "action": d.get("action"), "verdict": d.get("verdict"),
                            "edit_map": d.get("edit_map", {})})
        return out
    if low in ("revision_log", "revision_record", "change_log", "版本记录"):
        out = []
        for d in res.get("deliverables", []) or []:
            if isinstance(d, dict):
                kept = None
                if isinstance(d.get("metrics"), dict):
                    kept = bool(d["metrics"].get("kept"))
                out.append({"id": d.get("id"), "action": d.get("action"), "verdict": d.get("verdict"),
                            "kept": kept, "reason": d.get("reason_if_kept") or ""})
        return out
    if low in ("notes", "note", "remarks", "备注", "说明", "review_notes"):
        return f"{obj.get('status', '')}；{sd.get('reason', '')}"
    if low in ("confidence", "confidence_score", "置信度", "可信度"):
        s = res.get("summary") if isinstance(res.get("summary"), dict) else {}
        return s.get("fidelity_pass_rate", 0)
    if low in ("source", "input", "source_info", "来源", "输入来源"):
        return ev.get("source")
    if "." in low:
        cur = obj
        ok = True
        for part in str(name).strip().split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                ok = False
                break
        if ok:
            return cur
    for key in (str(name).strip(), low):
        if key in res:
            return res[key]
        if key in ev:
            return ev[key]
        if key in obj:
            return obj[key]
    return None


def _coerce_contract_value(val, ftype):
    if not ftype or ftype == "null":
        return val, False
    if val is None:
        return _contract_default(ftype), False
    if contract_type_ok(val, ftype):
        return val, False
    if ftype == "string" and isinstance(val, (int, float, bool)):
        return str(val), False
    if ftype == "boolean":
        return bool(val), False
    return _contract_default(ftype), True


def _apply_contract_children(parent: dict, children: list, obj: dict, case: dict, prefix: str, report: dict) -> None:
    for ch in children or []:
        if not isinstance(ch, dict) or not ch.get("name"):
            continue
        cname = str(ch["name"]).strip()
        ftype = ch.get("type")
        path = f"{prefix}.{cname}"
        if cname in parent:
            val, coerced = _coerce_contract_value(parent[cname], ftype)
            if coerced or (ftype and parent[cname] is not None and not contract_type_ok(val, ftype)):
                parent[cname] = val
                report["coerced"].append(path)
            report["mapped"].append(path)
            if ch.get("children") and isinstance(parent[cname], dict):
                _apply_contract_children(parent[cname], ch["children"], obj, case, path, report)
            continue
        val = _contract_lookup(cname, obj, case)
        if val is None and ch.get("children") and ftype == "object":
            val = {}
        if val is None:
            parent[cname] = _contract_default(ftype)
            report["defaulted"].append(path)
            report["unmapped"].append(path)
        else:
            new_val, coerced = _coerce_contract_value(val, ftype)
            parent[cname] = new_val
            report["filled"].append(path)
            report["mapped"].append(path)
            if coerced:
                report["coerced"].append(path)
            if ch.get("children") and isinstance(parent[cname], dict):
                _apply_contract_children(parent[cname], ch["children"], obj, case, path, report)


def apply_output_contract(obj: dict, case: dict) -> dict:
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if not isinstance(contract, dict):
        return obj
    fields = contract.get("fields")
    if not isinstance(fields, list) or not fields:
        return obj
    report = {"found": True, "source": str(contract.get("source") or "output_contract"),
              "fields": [], "mapped": [], "filled": [], "defaulted": [], "coerced": [], "unmapped": []}
    for f in fields:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        name = str(f["name"]).strip()
        ftype = f.get("type")
        report["fields"].append({"name": name, "type": ftype, "required": bool(f.get("required", True))})
        if name in obj:
            val, coerced = _coerce_contract_value(obj[name], ftype)
            if coerced or (ftype and obj[name] is not None and not contract_type_ok(val, ftype)):
                obj[name] = val
                report["coerced"].append(name)
            report["mapped"].append(name)
            if f.get("children") and isinstance(obj[name], dict):
                _apply_contract_children(obj[name], f["children"], obj, case, name, report)
            continue
        val = _contract_lookup(name, obj, case)
        if val is None and f.get("children") and ftype in ("object", None):
            val = {}
        if val is None:
            obj[name] = _contract_default(ftype)
            report["defaulted"].append(name)
            report["unmapped"].append(name)
        else:
            new_val, coerced = _coerce_contract_value(val, ftype)
            obj[name] = new_val
            report["filled"].append(name)
            report["mapped"].append(name)
            if coerced:
                report["coerced"].append(name)
            if f.get("children") and isinstance(obj[name], dict):
                _apply_contract_children(obj[name], f["children"], obj, case, name, report)
    ev = obj.get("evidence")
    if isinstance(ev, dict):
        ev["output_contract"] = report
    unc = obj.get("uncertainties")
    if isinstance(unc, list):
        codes = {u.get("code") for u in unc if isinstance(u, dict)}
        if report["defaulted"] and "U_CONTRACT_DEFAULT" not in codes:
            unc.append({"target": None, "code": "U_CONTRACT_DEFAULT", "level": "review",
                        "detail": "输出契约要求但无法从结果映射的字段已按类型置默认值: " + "、".join(report["defaulted"][:8]),
                        "action": "核对这些字段是否需要手工补充；默认值不代表真实结论"})
        if report["filled"] and "U_CONTRACT_FILL" not in codes:
            unc.append({"target": None, "code": "U_CONTRACT_FILL", "level": "info",
                        "detail": "已按输入声明的 output_contract 补齐字段: " + "、".join(report["filled"][:10]),
                        "action": "无需操作；字段已由本次结果映射或补齐"})
    return obj


def summarize_result(obj: dict) -> str:
    detail = obj.get("status_detail", {})
    lines = [f"case_id={obj.get('case_id')} status={obj.get('status')} | {detail.get('reason', '')}"]
    res = obj.get("result", {})
    for d in res.get("deliverables", []):
        m = d.get("metrics", {})
        lines.append(
            f"  {d['id']} [{d['verdict']}] {d['action']}: tell {m.get('tell_before')}→{m.get('tell_after')} "
            f"len×{m.get('length_ratio')} recall {m.get('content_recall')} info {m.get('information_recall')} "
            f"hl {m.get('highlight_resolved')}/{m.get('highlight_total')} edits {m.get('edit_count')} "
            f"protected {m.get('protected_touch_count')} unresolved={len(d.get('unresolved', []))}"
        )
        for u in d.get("unresolved", []):
            lines.append(f"      - {u}")
    s = res.get("summary", {})
    lines.append(
        f"  合计: pass={s.get('pass')} needs_review={s.get('needs_review')} fail={s.get('fail')} "
        f"kept={s.get('kept')} fallback={s.get('fallback_used')} tell均值 {s.get('tell_before_mean')}→{s.get('tell_after_mean')} "
        f"保真通过率 {s.get('fidelity_pass_rate')} 信息保持率均值 {s.get('information_recall_mean')} "
        f"高亮 {s.get('highlight_resolved')}/{s.get('highlight_total')} 改动 {s.get('edits_total')} 处"
    )
    return "\n".join(lines)
