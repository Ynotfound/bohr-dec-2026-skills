"""Policy layer for research-novelty: contract aliasing, novelty classes,
confidence/follow-up estimates, search coverage, decision gates and
deliverable checks. Deterministic, stdlib only, scope-bounded."""
import re

from nv_text import COMPONENT_LABELS, top_terms

RESULT_KEYS = (
    "case_id", "schema_version", "skill", "status", "input_summary",
    "research_question", "screening", "search_coverage", "comparison_matrix",
    "evidence_matrix", "novelty_assessment", "research_gaps", "conflicts",
    "feasibility", "uncertainties", "issues", "summary", "sources",
    "method_meta", "change_log", "limitations", "output_contract",
    "contract_check", "verification", "decision", "deliverable_check",
)

ALIAS_RULES = (
    (("case",), "case_id"),
    (("status", "状态"), "status"),
    (("search_cov", "retrieval_cov", "search_coverage", "search_plan", "search_strategy",
      "search_protocol", "retrieval_protocol", "retrieval_plan", "retrieval_strategy",
      "protocol", "protocol_spec", "query", "queries",
      "检索覆盖", "检索式", "检索协议", "检索策略", "检索计划", "检索范围", "检索方案",
      "检索词", "检索关键词"), "search_coverage"),
    (("novel", "创新", "增量", "新颖", "覆盖", "coverage"), "novelty_assessment"),
    (("feasib", "可行", "premise", "前提", "constraint", "约束", "resource", "资源", "prerequisite"), "feasibility"),
    (("conflict", "冲突", "contradict"), "conflicts"),
    (("uncertain", "不确定", "limitation", "限制", "bias", "偏倚", "risk", "风险", "局限", "caveat"), "uncertainties"),
    (("gap", "空白"), "research_gaps"),
    (("screen", "filter", "eligib", "inclusion", "exclusion", "检索", "筛选", "纳排", "入选", "排除"), "screening"),
    (("reference", "bibliography", "参考文献", "文献列表", "资料列表", "source_list", "sources_list",
      "reference_list"), "sources"),
    (("evidence", "证据", "回链", "source", "locator", "citation", "quote", "grounding", "records",
      "record_list", "引用", "引文", "原文", "出处"), "evidence_matrix"),
    (("novelty_claim", "claim", "innovation_claim", "innovation_point", "claimed_contribution",
      "proposed_contribution", "contribution", "claim_audit"), "novelty_assessment"),
    (("matrix", "compar", "比较", "对比", "prior", "related", "文献", "已有工作", "相关工作", "研究现状"),
     "comparison_matrix"),
    (("question", "problem", "定义", "拆解", "testab", "研究问题", "topic", "proposal", "hypothesis",
      "objective", "aim", "假设", "研究目标", "研究假设", "boundar", "边界"), "research_question"),
    (("deliverable", "交付", "自查", "自检", "verif", "check", "校验", "核验", "checklist"), "deliverable_check"),
    (("decision", "recommend", "建议", "决策"), "decision"),
    (("summary", "conclusion", "executive", "abstract", "brief", "主结果", "产物", "结论", "assessment",
      "verdict", "overview", "摘要", "概览"), "summary"),
    (("issue", "diagnos", "问题"), "issues"),
    (("change", "record", "更新", "变更", "修改记录", "记录"), "change_log"),
)

NOVELTY_CLASSES = ("new_in_scope", "incremental", "duplicate", "cross_domain_transfer", "undetermined")
NOVELTY_CLASS_ZH = {
    "new_in_scope": "全新（仅限给定证据范围）",
    "incremental": "增量",
    "duplicate": "重复",
    "cross_domain_transfer": "跨领域迁移",
    "undetermined": "无法确定",
}
TYPE_ZH = {"method": "方法", "data": "数据", "scenario_transfer": "场景迁移",
           "conclusion_revision": "结论修正", "unspecified": "类型待定"}
CATEGORY_ZH = {"data": "数据", "compute": "算力", "experimental": "实验条件",
               "time": "时间窗口", "personnel": "人员能力", "other": "其他"}
NEXT_STEPS = {
    "data": "补充数据规模、许可与获取方式的来源定位；无法取得时改为显式假设并给出替代数据方案。",
    "compute": "补充算力/GPU 型号与训练时长依据；无法核实时改为显式假设并预留余量。",
    "experimental": "补充实验设备、场地或传感器可用性的来源定位。",
    "time": "补充时间计划与里程碑依据，或把时间窗口显式列为假设并设截止检查点。",
    "personnel": "补充团队履历与分工依据，或把人员能力显式列为假设并安排培训。",
    "other": "补充可核实来源，或将该前提显式标为假设并在计划中验证。",
}
REC_ZH = {
    "insufficient_evidence": "证据不足，暂缓立项",
    "revise_question": "先改写研究问题为可检验表述",
    "fix_contract": "按输入输出契约补齐结果字段",
    "revise_claims": "现有证据下创新点已被覆盖，需重写增量边界",
    "resolve_premises": "先补齐或核实可行性前提",
    "proceed_conditional": "有条件推进（按条件清单与补检方向执行）",
    "proceed": "可按当前边界推进（仅限给定证据范围）",
}


def alias_canonical(name):
    if name in RESULT_KEYS:
        return name
    low = str(name).lower()
    if ("screen" in low or "筛选" in low or "纳排" in low) and "coverage" not in low and "覆盖" not in low:
        return "screening"
    for needles, canonical in ALIAS_RULES:
        if any(n in low for n in needles) and canonical in RESULT_KEYS:
            return canonical
    target = subalias_target(name)
    if target is not None and target[0] in RESULT_KEYS:
        return target[0]
    return None


SUBALIAS_RULES = (
    (("novelty_claim", "claim", "innovation_claim", "innovation_point", "claimed_contribution",
      "proposed_contribution", "claim_audit", "创新陈述", "创新点", "创新贡献", "贡献点", "贡献"),
     ("novelty_assessment", "claims")),
    (("feasibility_premise", "premise", "feasibility_constraint", "assumption_audit",
      "premise_audit", "可行性前提", "约束条件", "前提条件", "前提核查", "前提"), ("feasibility", "premises")),
    (("boundar", "边界", "研究边界", "边界声明"), ("research_question", "boundaries")),
    (("evidence_record", "evidence_quote", "evidence_row", "records", "record_list", "quote_list",
      "quotes_list", "回链记录", "证据行"), ("evidence_matrix", None)),
    (("retrieval_quer", "search_quer", "queries", "query_list", "检索式", "检索词", "检索关键词"),
     ("search_coverage", "queries")),
)


def subalias_target(name):
    """Return (section, subkey) for contract names that ask for a sub-field.

    subkey None means the whole section payload is the answer.
    """
    low = str(name).lower()
    for needles, target in SUBALIAS_RULES:
        if any(n in low for n in needles):
            return target
    return None


def resolve_contract(required):
    present, missing, aliases = [], [], {}
    for name in required or []:
        if name in RESULT_KEYS:
            present.append(name)
            continue
        canonical = alias_canonical(name)
        if canonical is not None and canonical != name:
            aliases[name] = canonical
            present.append(name)
        elif canonical == name:
            present.append(name)
        else:
            missing.append(name)
    return present, missing, aliases


def novelty_class(ctype, verdict):
    if verdict == "cannot_determine":
        cls = "undetermined"
    elif ctype == "scenario_transfer" and verdict in ("covered", "partially_covered"):
        cls = "cross_domain_transfer"
    elif verdict == "covered":
        cls = "duplicate"
    elif verdict == "partially_covered":
        cls = "incremental"
    else:
        cls = "new_in_scope"
    return cls, NOVELTY_CLASS_ZH[cls]


def build_search_coverage(scope, screening, sources, dims):
    records = screening["records"]
    matched_by_term = {}
    for row in records:
        for term in row.get("matched_terms", []):
            matched_by_term.setdefault(term, []).append(row["source_id"])
    inc_kw = list(scope.get("include_keywords", []))
    exc_kw = list(scope.get("exclude_keywords", []))
    queries = list(scope.get("queries") or [])
    if not queries and inc_kw:
        queries = [" AND ".join(inc_kw)] if len(inc_kw) > 1 else list(inc_kw)

    def crit_list(terms, kind):
        return [{"term": t, "kind": kind, "matched_sources": sorted(matched_by_term.get(t, []))} for t in terms]

    date_range = scope.get("date_range", "")
    target_years = [int(x) for x in re.findall(r"(?:19|20)\d{2}", str(date_range or ""))]
    years, outside, unknown = {}, [], []
    for s in sources:
        m = re.search(r"(?:19|20)\d{2}", str(s.get("year", "") or ""))
        if m is None:
            unknown.append(s["id"])
            continue
        y = int(m.group(0))
        years[s["id"]] = y
        if target_years and not (min(target_years) <= y <= max(target_years)):
            outside.append(s["id"])
    known = sorted(years.values())
    field_cov = {}
    for dim in dims:
        present_ids = [s["id"] for s in sources if s.get("fields", {}).get(dim)]
        missing_ids = [s["id"] for s in sources if not s.get("fields", {}).get(dim)]
        field_cov[dim] = {"present": len(present_ids), "total": len(sources),
                          "missing_sources": missing_ids}
    return {
        "queries": queries,
        "databases": list(scope.get("databases") or []),
        "language": scope.get("language", ""),
        "protocol_status": scope.get("protocol_status", ""),
        "criteria": {
            "include": crit_list(inc_kw, "include"),
            "exclude": crit_list(exc_kw, "exclude"),
            "inclusion_raw": scope.get("inclusion_raw", ""),
            "exclusion_raw": scope.get("exclusion_raw", ""),
        },
        "date_coverage": {
            "target": date_range,
            "min_source_year": known[0] if known else None,
            "max_source_year": known[-1] if known else None,
            "outside_target": outside,
            "unknown_year": unknown,
            "source_years": {k: years[k] for k in sorted(years)},
        },
        "field_coverage": field_cov,
        "pool_composition": dict(screening["counts"], pool_size=screening["pool_size"]),
        "coverage_note": "检索覆盖仅限输入提供的来源与纳排规则，不代表领域完整检索；未给出检索式时由纳入关键词推导。",
        "reproduce_steps": [
            "核对 criteria 中每个纳入/排除词命中的来源 id 与 screening.records 一致；",
            "核对 date_coverage 的目标区间与来源年份；",
            "核对 field_coverage 缺失维度是否已在 comparison_matrix.comparability_notes 标出；",
            "用同一输入重复运行 run 并比对 result.json 字节一致、verify 通过。",
        ],
    }


def premise_next_step(category, status):
    if status == "supported_by_material":
        return ""
    return NEXT_STEPS.get(category, NEXT_STEPS["other"])


def build_feasibility_plan(premises_out):
    cats = []
    for cat in ("data", "compute", "experimental", "time", "personnel", "other"):
        items = [p for p in premises_out if p["category"] == cat]
        if not items:
            continue
        st = {"supported_by_material": 0, "assumption": 0, "unsupported": 0, "unverified": 0}
        for p in items:
            st[p["status"]] += 1
        blocking = [p["premise_id"] for p in items if p["status"] in ("unsupported", "unverified")]
        if blocking:
            worst = "blocked"
        elif st["assumption"]:
            worst = "conditional"
        else:
            worst = "supported"
        cats.append({"category": cat, "label_zh": CATEGORY_ZH[cat], "count": len(items),
                     "status_counts": st, "worst_status": worst,
                     "premise_ids": [p["premise_id"] for p in items],
                     "blocking_premise_ids": blocking,
                     "next_step": "" if worst == "supported" else NEXT_STEPS.get(cat, NEXT_STEPS["other"])})
    steps = []
    for p in premises_out:
        if p["status"] == "supported_by_material":
            continue
        steps.append({"premise_id": p["premise_id"], "status": p["status"],
                      "category": p["category"], "action": premise_next_step(p["category"], p["status"])})
    return {"resource_requirements": cats, "next_steps": steps}


def claim_confidence(verdict, best_score, best_shared, nearest_sources, ref_issues,
                     ctype, pool_size, contested, high, partial):
    score = 0.85
    basis = ["确定性规则推断（词面相似度 + 引文核实 + 冲突登记），非语义置信概率"]
    if verdict == "cannot_determine":
        return {"score": 0.2, "level": "low", "basis": ["创新陈述为空或没有可用证据范围，无法判断"]}
    if verdict == "not_found_in_scope":
        if pool_size < 3:
            score -= 0.3
            basis.append("候选文献仅 %d 篇" % pool_size)
        if best_score >= partial - 0.08:
            score -= 0.15
            basis.append("最接近来源接近部分阈值")
        if pool_size >= 5 and best_score < partial - 0.15:
            score += 0.05
            basis.append("候选池非空且最高相似度远低于部分阈值")
    else:
        margin = abs(best_score - high) if verdict == "covered" else abs(best_score - partial)
        if margin < 0.05:
            score -= 0.2
            basis.append("相似度位于阈值边界附近")
        if nearest_sources and nearest_sources[0].get("evidence_id"):
            score += 0.05
            basis.append("已定位到具体证据记录")
        if not best_shared:
            score -= 0.1
            basis.append("没有可自动比较的字段维度重合")
    if ref_issues:
        score -= 0.2
        basis.append("陈述引用存在 %d 处引文/来源问题" % len(ref_issues))
    if contested:
        score -= 0.15
        basis.append("涉及方向相反的冲突证据")
    if ctype == "unspecified":
        score -= 0.1
        basis.append("创新类型未能自动归类")
    score = round(max(0.05, min(0.95, score)), 2)
    level = "high" if score >= 0.75 else ("medium" if score >= 0.45 else "low")
    return {"score": score, "level": level, "basis": basis}


def followup_search(text, ctype, nearest_sources, idf, n_docs):
    kws = top_terms(text, idf, n_docs, 6) if str(text or "").strip() else []
    queries = []
    if nearest_sources:
        ns = nearest_sources[0]
        queries.append("围绕最近来源 %s《%s》补检其引文、被引与后续工作"
                       % (ns["source_id"], ns.get("source_title", "")))
    if kws:
        queries.append("用关键词组合“%s”在更广数据库与最新时间窗复核" % " / ".join(kws))
    if str(text or "").strip():
        queries.append("按%s类创新检索同任务、同数据与同评价口径的对照工作" % TYPE_ZH.get(ctype, ctype))
    if not queries:
        queries.append("先补写可检验的创新陈述，再按类型与关键词组合检索。")
    return {
        "keywords": kws,
        "queries": queries,
        "note": "检索方向仅由输入陈述词面与最近来源确定，供人工补检；不联网、不代表领域完整检索。",
    }


def build_decision(status, research_question, claims, feasibility, pool_size,
                   conflicts, contract_missing, research_gaps, class_summary):
    covered = [c for c in claims if c["verdict"] == "covered"]
    partial = [c for c in claims if c["verdict"] == "partially_covered"]
    not_found = [c for c in claims if c["verdict"] == "not_found_in_scope"]
    undetermined = [c for c in claims if c["verdict"] == "cannot_determine"]
    bad_prem = [p for p in feasibility["premises"] if p["status"] in ("unsupported", "unverified")]
    assumptions = [p for p in feasibility["premises"] if p["status"] == "assumption"]
    gates = []

    def gate(name, label, ok, detail):
        gates.append({"gate": name, "label_zh": label, "ok": bool(ok), "detail": detail})

    gate("evidence_base", "存在可用证据池", pool_size > 0,
         "候选池 %d 篇（仅限输入证据范围）" % pool_size)
    gate("testable_question", "研究问题可检验", research_question["testable"],
         "可检验性 %s；缺失：%s" % (research_question["score"],
                                   "、".join(research_question["missing"]) or "无"))
    covered_all = bool(claims) and len(covered) == len(claims)
    gate("novelty_boundary", "创新陈述未被已有工作完全覆盖", not covered_all,
         "covered %d / %d；partially_covered %d；not_found_in_scope %d；cannot_determine %d"
         % (len(covered), len(claims), len(partial), len(not_found), len(undetermined)))
    feas_ok = feasibility["verdict"] in ("feasible_evidence_backed", "feasible_conditional")
    gate("feasibility_premises", "可行性前提有据或已列为假设", feas_ok,
         "可行性结论：%s（unsupported/unverified %d，assumption %d）"
         % (feasibility["verdict"], len(bad_prem), len(assumptions)))
    gate("output_contract", "输出契约字段齐全或已列入缺口", not contract_missing,
         "缺失字段：" + ("、".join(contract_missing) if contract_missing else "无"))
    if status == "insufficient_evidence":
        rec = "insufficient_evidence"
    elif not research_question["testable"]:
        rec = "revise_question"
    elif contract_missing:
        rec = "fix_contract"
    elif covered_all:
        rec = "revise_claims"
    elif bad_prem:
        rec = "resolve_premises"
    elif (feasibility["verdict"] == "feasible_conditional" or assumptions or partial
          or not_found or conflicts or research_question.get("weak")):
        rec = "proceed_conditional"
    else:
        rec = "proceed"

    actions = []
    if not research_question["testable"]:
        actions.append("补写研究问题缺失要素：" + "、".join(COMPONENT_LABELS[m] for m in research_question["missing"]))
    for c in covered:
        near = c["nearest_sources"][0]["source_id"] if c["nearest_sources"] else "最近来源"
        actions.append("创新陈述 %s 与 %s 重合（%s），需重写增量边界或给出差异证据。"
                       % (c["claim_id"], near, c["novelty_class_zh"]))
    for c in partial + not_found + undetermined:
        actions.append("按陈述 %s 的 followup_search 方向补检并锁定增量证据；当前结论仅限给定证据范围。"
                       % c["claim_id"])
    for p in bad_prem:
        actions.append("补齐或降级前提 %s（%s）：%s"
                       % (p["premise_id"], p["status"],
                          p.get("next_step") or premise_next_step(p["category"], p["status"])))
    for p in assumptions:
        actions.append("把前提 %s 列为推进条件并在阶段门验证：%s" % (p["premise_id"], p["text"]))
    for c in conflicts:
        actions.append("对冲突字段 %s 设计判别性核对或实验，保留双方证据：%s"
                       % (c["field"], "、".join(sorted({p["source_id"] for p in c["positions"]}))))
    for fname in contract_missing:
        actions.append("按输入 output_contract 补齐结果字段 %s。" % fname)
    if not actions:
        actions.append("按当前范围与条件推进，并在更广检索范围复核 not_found_in_scope 结论。")
    conditions = list(feasibility.get("conditions", []))
    if not_found or partial:
        conditions.append("对部分重合或 not_found_in_scope 陈述，需在更广检索范围复核后再作为立项创新点。")
    if research_question.get("boundaries"):
        conditions.append("遵守设想自带边界声明：" + "；".join(research_question["boundaries"]))
    rationale = [
        "状态 %s；可用证据 %d 篇；创新陈述 %d 条（covered %d、partially_covered %d、not_found_in_scope %d、cannot_determine %d）。"
        % (status, pool_size, len(claims), len(covered), len(partial), len(not_found), len(undetermined)),
        "研究问题可检验性 %s；可行性结论 %s；冲突证据 %d 组；范围内候选空白 %d 条。"
        % (research_question["score"], feasibility["verdict"], len(conflicts), len(research_gaps)),
        "新颖性类别分布：%s。" % "、".join("%s=%d" % (k, class_summary.get(k, 0)) for k in NOVELTY_CLASSES),
        "立项建议只依据给定输入证据与确定性规则，不代表全球新颖性，也不代表实验已经完成。",
    ]
    return {
        "recommendation": rec,
        "recommendation_zh": REC_ZH[rec],
        "gate_checks": gates,
        "rationale": rationale,
        "conditions": conditions,
        "required_actions": actions,
        "scope_limit_note": "not_found_in_scope 仅表示给定证据范围未见覆盖；不声称全球首创或已完成实验。",
    }


def build_deliverable_check(research_question, matrix, claims, conflicts, feasibility,
                            evidence_rows, research_gaps, summary, search_coverage,
                            contract_missing):
    grounded = [r for r in evidence_rows if r.get("grounded")]
    miss = [p["premise_id"] for p in feasibility.get("premises", []) if p["status"] in ("unsupported", "unverified")]
    deliverables = {
        "problem_definition": {
            "label_zh": "研究问题定义",
            "present": bool(research_question.get("original") or research_question.get("components")),
            "status": "testable" if research_question["testable"] else "needs_revision",
            "evidence_sections": ["research_question"],
            "summary": "可检验性 %s；缺失要素：%s；缺失项以【待补充】标出。"
                       % (research_question["score"], "、".join(research_question["missing"]) or "无"),
        },
        "prior_work_comparison": {
            "label_zh": "已有工作比较",
            "present": len(matrix) > 0,
            "status": "complete" if matrix else "missing_material",
            "evidence_sections": ["screening", "search_coverage", "comparison_matrix", "evidence_matrix"],
            "summary": "比较矩阵 %d 篇来源；证据记录 %d 条（可回链 %d 条）；缺失字段已在 comparability_notes 标出。"
                       % (len(matrix), len(evidence_rows), len(grounded)),
        },
        "innovation_identification": {
            "label_zh": "创新点识别",
            "present": len(claims) > 0,
            "status": "assessed" if claims else "no_claims",
            "evidence_sections": ["novelty_assessment", "research_gaps", "uncertainties"],
            "summary": "创新陈述 %d 条；未全覆盖 %d 条；范围受限候选空白 %d 条。"
                       % (len(claims), sum(1 for c in claims if c["verdict"] != "covered"), len(research_gaps)),
        },
        "feasibility_judgment": {
            "label_zh": "可行性判断",
            "present": len(feasibility.get("premises", [])) > 0,
            "status": feasibility.get("verdict", "cannot_determine"),
            "evidence_sections": ["feasibility", "conflicts"],
            "summary": "可行性结论 %s；前提 %d 条；阻断项 %d 条；假设 %d 条。"
                       % (feasibility.get("verdict", "cannot_determine"),
                          len(feasibility.get("premises", [])), len(miss),
                          feasibility.get("status_counts", {}).get("assumption", 0)),
        },
    }
    inc_terms = search_coverage.get("criteria", {}).get("include", [])
    field_cov = search_coverage.get("field_coverage", {})
    missing_dims = sum(1 for v in field_cov.values() if v.get("missing_sources"))
    content = {
        "question_decomposition": {
            "label_zh": "问题拆解", "present": bool(research_question.get("components")),
            "detail": "五要素显式/线索/缺失状态齐全；当前得分 %s。" % research_question["score"],
        },
        "search_coverage": {
            "label_zh": "检索覆盖", "present": bool(search_coverage.get("criteria")),
            "detail": "检索式 %d 条；纳入词 %d 个；字段覆盖不完整的维度 %d 个。"
                      % (len(search_coverage.get("queries", [])), len(inc_terms), missing_dims),
        },
        "evidence_backlinks": {
            "label_zh": "证据回链", "present": len(evidence_rows) > 0,
            "detail": "证据 %d 条，其中可回链（grounded）%d 条。" % (len(evidence_rows), len(grounded)),
        },
        "conflicting_evidence": {
            "label_zh": "冲突证据", "present": True,
            "detail": ("登记冲突 %d 组，全部保留双方且不做多数裁决。" % len(conflicts))
                      if conflicts else "未登记方向相反的冲突；conflicts 输出空列表并在 uncertainties 说明检查范围。",
        },
        "synthesis": {
            "label_zh": "综合结论", "present": bool(str(summary).strip()),
            "detail": str(summary)[:180],
        },
        "research_gaps": {
            "label_zh": "研究空白", "present": True,
            "detail": ("候选空白 %d 条（仅限给定证据范围）。" % len(research_gaps))
                      if research_gaps else "给定证据范围内未产生候选空白条目。",
        },
    }
    return {
        "deliverables": deliverables,
        "all_four_deliverables_present": all(d["present"] for d in deliverables.values()),
        "content_coverage": content,
        "all_six_content_items_present": all(v["present"] for v in content.values()),
        "contract_missing": list(contract_missing),
    }
