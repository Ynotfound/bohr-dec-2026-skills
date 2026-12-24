"""Bind case.json output_contract field names to computed result sections.

The hidden cases declare which fields result.json must contain.  We keep an
explicit alias table from typical contract names (English/Chinese, snake_case
or spaced) to the canonical sections produced by analyze.py, copy the matched
value to the top level under the original contract name, and honestly list
fields that were not auto-mapped so the Agent can fill them manually.
"""
import re

CONTRACT_KEYS = ("output_contract", "output_fields", "required_output", "deliverables",
                 "output_schema", "result_contract", "required_fields", "outputs",
                 "output_requirements", "required_output_fields", "result_schema")
META_KEYS = {"description", "desc", "note", "notes", "type", "format", "required", "fields",
             "properties", "version", "schema", "must_include", "items", "title", "reason",
             "details", "explanation", "name", "key", "pointer", "target"}
CONTAINER_KEYS = {"required", "fields", "properties", "outputs", "must_include", "items",
                  "required_fields", "must_include_fields", "required_output_fields",
                  "output_field_list", "schema_fields", "field_list", "selected_fields"}
SKIP_KEYS = META_KEYS | {"optional", "optional_fields", "recommended", "hints", "hint", "examples", "example",
                         "alias", "aliases", "mapping", "comment", "comments", "guidance",
                         "why", "how", "constraints", "label", "display_name", "priority",
                         "weight", "scope", "applies_to", "purpose"}

ALIASES = {
    "case_id": "case_id", "id": "case_id", "status": "status", "run_status": "status",
    "cleaned_data": "cleaned_data", "cleaned_table": "cleaned_data", "clean_data": "cleaned_data",
    "cleaned_records": "cleaned_data", "cleaned_dataset": "cleaned_data", "cleaned": "cleaned_data",
    "cleaned_rows": "cleaned_data", "清洗表": "cleaned_data", "清洗后数据": "cleaned_data",
    "descriptive_stats": "descriptive_stats", "descriptive_statistics": "descriptive_stats",
    "descriptives": "descriptive_stats", "summary_stats": "descriptive_stats",
    "summary_statistics": "descriptive_stats", "statistics": "descriptive_stats",
    "描述统计": "descriptive_stats",
    "cleaning": "cleaning", "cleaning_log": "cleaning", "cleaning_ledger": "cleaning",
    "data_cleaning": "cleaning", "cleaning_report": "cleaning", "cleaning_rules": "cleaning",
    "missing": "missing_report", "missing_values": "missing_report", "missing_report": "missing_report",
    "missing_data": "missing_report", "missing_analysis": "missing_report",
    "duplicates": "duplicates_report", "duplicate_records": "duplicates_report",
    "duplicate_report": "duplicates_report", "duplicate_rows": "duplicates_report",
    "outliers": "outliers_report", "outlier_report": "outliers_report",
    "outlier_analysis": "outliers_report", "outliers_detected": "outliers_report",
    "assumptions": "assumptions", "assumption_checks": "assumptions", "assumption_tests": "assumptions",
    "statistical_assumptions": "assumptions", "hypothesis_assumptions": "assumptions",
    "normality_tests": "assumptions", "假设检验前提": "assumptions",
    "hypothesis_tests": "hypothesis_tests", "inference": "hypothesis_tests",
    "inferential_stats": "hypothesis_tests", "inferential_statistics": "hypothesis_tests",
    "statistical_tests": "hypothesis_tests", "tests": "hypothesis_tests",
    "inference_results": "hypothesis_tests", "test_results": "hypothesis_tests",
    "推断统计": "hypothesis_tests", "假设检验": "hypothesis_tests",
    "effect_sizes": "effect_sizes", "effect_size": "effect_sizes", "effects": "effect_sizes",
    "效应量": "effect_sizes",
    "confidence_intervals": "confidence_intervals", "ci": "confidence_intervals",
    "intervals": "confidence_intervals", "confidence_interval": "confidence_intervals",
    "置信区间": "confidence_intervals",
    "interpretation": "interpretation_zh", "interpretation_zh": "interpretation_zh",
    "conclusion": "interpretation_zh", "conclusions": "interpretation_zh",
    "result_interpretation": "interpretation_zh", "interpretation_and_conclusion": "interpretation_zh",
    "summary": "interpretation_zh", "结果解读": "interpretation_zh",
    "charts": "charts", "figures": "charts", "visualizations": "charts", "plots": "charts",
    "chart_selection": "chart_selection", "chart_choice": "chart_selection",
    "chart_choices": "chart_selection", "chart_plan": "chart_plan", "图表选择": "chart_selection",
    "code": "code", "code_execution": "code", "code_log": "code", "scripts": "code",
    "commands": "code", "reproduce": "code", "reproducibility": "code", "code_run": "code",
    "代码": "code", "代码运行": "code",
    "database_fields": "database_fields", "db_fields": "database_fields",
    "database_field_check": "database_fields", "db_field_check": "database_fields",
    "sql_results": "database_fields", "queries": "database_fields", "database": "database_fields",
    "数据库字段": "database_fields",
    "data_quality": "data_quality", "quality_checks": "data_quality", "quality": "data_quality",
    "quality_evidence": "data_quality", "quality_and_reproducibility": "data_quality",
    "sources": "sources", "inputs": "sources", "data_sources": "sources", "source": "sources",
    "provenance": "provenance",
    "uncertainty": "uncertainty", "limitations": "limitations",
    "manual_review": "manual_review", "needs_manual_review": "manual_review",
    "human_review": "manual_review", "人工确认": "manual_review",
    "change_log": "change_log", "changes": "change_log", "change_records": "change_log",
    "multiple_comparisons": "multiple_comparisons", "multiple_testing": "multiple_comparisons",
    "p_adjustment": "multiple_comparisons", "multiplicity": "multiple_comparisons",
    "environment": "environment", "runtime": "environment", "versions": "environment",
    "analysis_results": "analyses", "analyses": "analyses", "results": "analyses",
    "main_results": "analyses", "分析结果": "analyses",
    "exceptions": "anomalies", "anomalies": "anomalies", "anomaly_notes": "anomalies",
    "异常说明": "anomalies",
}


def normalize(name):
    s = str(name).strip().lower()
    s = re.sub(r"[\s\-/\.]+", "_", s)
    s = re.sub(r"[^0-9a-z_\u4e00-\u9fff]+", "", s)
    return s.strip("_")


def _walk_fields(node, out, depth=0):
    if depth > 3:
        return
    if isinstance(node, str):
        if node.strip():
            out.append(node.strip())
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "id"):
                    if isinstance(item.get(k), str):
                        out.append(item[k].strip())
                        break
                else:
                    _walk_fields(item, out, depth + 1)
    elif isinstance(node, dict):
        for k, v in node.items():
            nk = normalize(k)
            if nk in CONTAINER_KEYS:
                _walk_fields(v, out, depth + 1)
            elif nk in ("field", "field_name") and isinstance(v, str) and v.strip():
                out.append(v.strip())
            elif nk not in SKIP_KEYS and not nk.startswith("_"):
                out.append(str(k).strip())
                if isinstance(v, dict) and depth < 2:
                    # nested contract groups: include leaves too (e.g. {"cleaning": {"missing": ...}})
                    pass


def extract_contract_fields(case):
    """Return ordered unique list of field names requested by the case."""
    node = None
    if isinstance(case, dict):
        for k in CONTRACT_KEYS:
            if k in case:
                node = case[k]
                break
        if node is None and isinstance(case.get("contract"), (dict, list)):
            node = case["contract"]
    if node is None:
        return []
    if isinstance(node, dict) and not any(normalize(k) in CONTAINER_KEYS for k in node):
        single = node.get("name") or node.get("field") or node.get("key")
        if isinstance(single, str) and single.strip():
            return [single.strip()]
    out = []
    _walk_fields(node, out, 0)
    seen, res = set(), []
    for f in out:
        key = f.lower()
        if key in META_KEYS or key in seen:
            continue
        seen.add(key)
        res.append(f)
    return res


FUZZY_RULES = [
    (("descriptiv", "描述统计", "stat_summary", "summary_stat", "summary_metric", "statistics", "stats"), "descriptive_stats"),
    (("dictionary", "data_dict", "字段说明", "变量说明"), "dictionary"),
    (("accounting", "row_count", "行数核对", "数据核对"), "accounting"),
    (("confidence", "置信", "_ci", "ci_"), "confidence_intervals"),
    (("effect", "效应"), "effect_sizes"),
    (("multiple", "multiplicity", "p_adjust", "correction", "多重"), "multiple_comparisons"),
    (("contract", "契约"), "output_contract"),
    (("clean", "清洗"), "cleaned_data"),
    (("missing", "缺失"), "missing_report"),
    (("duplicate", "dedup", "重复"), "duplicates_report"),
    (("outlier", "anomal", "异常", "离群"), "outliers_report"),
    (("assumption", "normality", "homoscedas", "variance_test", "前提"), "assumptions"),
    (("interpret", "summar", "conclusion", "narrative", "finding", "解读", "结论", "摘要", "发现"), "interpretation_zh"),
    (("hypothesis", "inferential", "significance", "statistical_test", "推断", "显著性"), "hypothesis_tests"),
    (("chart_plan", "chart_select", "chart_choice", "chart_reason", "图表选择"), "chart_selection"),
    (("chart", "figure", "plot", "visuali", "图"), "charts"),
    (("code", "script", "reproduc", "command", "代码"), "code"),
    (("database", "db_field", "sql", "数据库"), "database_fields"),
    (("quality", "validation", "data_check", "质量"), "data_quality"),
    (("manual", "human_review", "needs_review", "人工"), "manual_review"),
    (("uncertain", "不确定"), "uncertainty"),
    (("limitation", "caveat", "局限"), "limitations"),
    (("provenance", "来源追溯"), "provenance"),
    (("source", "input", "data_file", "来源"), "sources"),
    (("change", "变更"), "change_log"),
    (("environment", "runtime", "version"), "environment"),
    (("exception", "error", "failed"), "anomalies"),
    (("regress", "correlat", "ttest", "t_test", "group_compare", "comparison", "proportion",
      "回归", "相关", "检验", "比较", "比例", "association"), "analyses"),
    (("analysis", "analyses", "result", "分析", "结果"), "analyses"),
]


def resolve_field(field, available):
    """Return (target_section, method) for a contract field name, or (None, None)."""
    n = normalize(field)
    key = ALIASES.get(n)
    if key is not None and key in available:
        return key, "alias"
    for words, target in FUZZY_RULES:
        if target in available and any(w in n for w in words):
            return target, "rule"
    return None, None


def apply_contract(result, case):
    """Copy mapped sections to top-level contract names; record mapping honestly."""
    fields = extract_contract_fields(case)
    mapped, unmapped = {}, []
    for f in fields:
        key, method = resolve_field(f, result)
        if key is not None:
            result[f] = result[key]
            mapped[f] = {"source": key, "pointer": "/" + key, "method": method}
        else:
            unmapped.append(f)
            result[f] = {"status": "not_auto_mapped", "contract_field": f,
                         "note": "自动映射未识别该字段名；请 Agent 按 case.json/task.md 的字段说明核对后手工补充"}
    result["output_contract"] = {
        "fields_required": fields,
        "mapped": mapped,
        "unmapped": unmapped,
        "all_mapped": not unmapped,
        "fill_rule": "mapped: 顶层以契约原字段名复制自 source 指向的规范小节；unmapped: 标记 not_auto_mapped，需人工/Agent 对照题目补充",
    }
    if unmapped and result.get("status") == "ok":
        result["status"] = "partial"
    return result
