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
                  "output_field_list", "schema_fields", "field_list", "selected_fields",
                  "deliverables", "deliverable", "required_deliverables", "output_deliverables"}
SKIP_KEYS = META_KEYS | {"optional", "optional_fields", "recommended", "hints", "hint", "examples", "example",
                         "alias", "aliases", "mapping", "comment", "comments", "guidance",
                         "why", "how", "constraints", "label", "display_name", "priority",
                         "weight", "scope", "applies_to", "purpose",
                         "file", "files", "filename", "filenames", "file_name", "path", "paths", "file_path",
                         "id"}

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
    "sources": "sources", "inputs": "inputs", "input_files": "inputs", "raw_inputs": "inputs",
    "data_sources": "sources", "source": "sources",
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
    # --- v3: artifacts / self-check / dictionary / evidence-style contract names ---
    "artifacts": "artifacts", "artifact": "artifacts", "artifacts_list": "artifacts",
    "output_artifacts": "artifacts", "output_files": "artifacts", "files_created": "artifacts",
    "generated_files": "artifacts", "artifact_files": "artifacts", "result_json": "artifacts",
    "result_file": "artifacts", "output_json": "artifacts", "结果文件": "artifacts", "产物": "artifacts",
    "self_check": "self_check", "selfcheck": "self_check", "verification": "self_check",
    "verification_checks": "self_check", "verify": "self_check", "self_verification": "self_check",
    "quality_self_check": "self_check", "自检": "self_check",
    "data_dictionary": "dictionary", "dictionary": "dictionary", "variable_definitions": "dictionary",
    "variables": "dictionary", "column_definitions": "dictionary", "field_definitions": "dictionary",
    "数据字典": "dictionary", "字段定义": "dictionary", "变量定义": "dictionary",
    "cleaning_summary": "cleaning", "cleaning_info": "cleaning", "cleaning_details": "cleaning",
    "cleaning_notes": "cleaning", "cleaning_actions": "cleaning", "cleaning_overview": "cleaning",
    "清洗摘要": "cleaning", "清洗记录": "cleaning",
    "missing_summary": "missing_report", "missingness": "missing_report", "missing_value_report": "missing_report",
    "missing_count": "missing_report",
    "duplicate_check": "duplicates_report", "outlier_check": "outliers_report", "outlier_rows": "outliers_report",
    "statistical_assumption_checks": "assumptions", "assumption_check": "assumptions",
    "normality_and_variance_checks": "assumptions", "homogeneity_tests": "assumptions",
    "normality_assumption": "assumptions",
    "inferential_results": "hypothesis_tests", "inferential_analysis": "hypothesis_tests",
    "hypothesis_testing": "hypothesis_tests", "statistical_inference": "hypothesis_tests",
    "inference_tests": "hypothesis_tests", "test_statistics": "hypothesis_tests",
    "tests_performed": "hypothesis_tests", "hypothesis_test_results": "hypothesis_tests",
    "推断结果": "hypothesis_tests", "统计推断": "hypothesis_tests",
    "effect_size_estimates": "effect_sizes", "effect_size_results": "effect_sizes",
    "confidence_interval_estimates": "confidence_intervals", "ci_estimates": "confidence_intervals",
    "interpretation_and_findings": "interpretation_zh", "key_findings": "interpretation_zh",
    "findings": "interpretation_zh", "main_findings": "interpretation_zh", "conclusions_zh": "interpretation_zh",
    "narrative": "interpretation_zh", "result_interpretation_zh": "interpretation_zh",
    "chart_rationale": "chart_selection", "chart_reasoning": "chart_selection",
    "chart_justification": "chart_selection", "figure_selection": "chart_selection",
    "chart_explanations": "chart_selection", "figure_specs": "chart_plan",
    "chart_specifications": "chart_plan", "figures_or_charts": "charts",
    "code_evidence": "code", "reproducibility_evidence": "code", "reproduction_steps": "code",
    "reproduce_commands": "code", "run_commands": "code", "how_to_reproduce": "code",
    "commands_used": "code", "script_inventory": "code", "reproducibility_notes": "code", "代码证据": "code",
    "db_schema_check": "database_fields", "sqlite_field_check": "database_fields",
    "sqlite_fields": "database_fields", "sql_field_types": "database_fields",
    "table_schema_check": "database_fields", "database_fields_check": "database_fields",
    "quality_assurance": "data_quality", "qa_checks": "data_quality", "data_quality_checks": "data_quality",
    "multiple_comparison_correction": "multiple_comparisons", "multiple_testing_correction": "multiple_comparisons",
    "p_value_adjustment": "multiple_comparisons", "p_adjustment_method": "multiple_comparisons",
    "posthoc": "multiple_comparisons", "post_hoc": "multiple_comparisons",
    "review_items": "manual_review", "manual_review_items": "manual_review",
    "human_confirmation": "manual_review", "人工复核": "manual_review",
    "failure_notes": "anomalies", "failed_steps": "anomalies", "warnings": "anomalies",
    "limitations_and_caveats": "limitations", "限制": "limitations",
    "uncertainties": "uncertainty", "uncertainty_analysis": "uncertainty",
    "provenance_log": "provenance", "raw_data_snapshot": "sources", "input_evidence": "sources",
    "source_files": "sources", "input_snapshot": "sources", "input_data": "sources",
    "environment_details": "environment", "runtime_environment": "environment",
    "dependencies": "environment", "software_versions": "environment", "python_version": "environment",
    "task_id": "case_id", "example_id": "case_id", "analysis_id": "case_id",
    "group_comparisons": "analyses", "group_tests": "analyses", "correlation_results": "analyses",
    "regression_results": "analyses", "statistical_results": "analyses",
    # --- v4: method-selection summary, handling policies, deliverables, Chinese names ---
    "method_selection": "method_selection", "method_choice": "method_selection",
    "method_choices": "method_selection", "method_rationale": "method_selection",
    "method_reason": "method_selection", "method_reasoning": "method_selection",
    "methodology": "method_selection", "test_selection": "method_selection",
    "test_methods": "method_selection", "methods_used": "method_selection",
    "methods_summary": "method_selection", "statistical_methods": "method_selection",
    "analysis_methods": "method_selection", "selected_methods": "method_selection",
    "方法选择": "method_selection", "方法选择理由": "method_selection", "方法选择策略": "method_selection",
    "检验方法": "method_selection", "统计方法": "method_selection", "方法说明": "method_selection",
    "deliverables": "artifacts", "deliverable": "artifacts", "deliverable_files": "artifacts",
    "missing_handling": "cleaning", "missing_value_handling": "cleaning", "missing_values_handling": "cleaning",
    "missing_handling_rule": "cleaning", "missing_policy": "cleaning", "missing_value_policy": "cleaning",
    "missing_treatment": "cleaning", "missing_value_analysis": "missing_report",
    "缺失值处理": "cleaning", "缺失值处理方式": "cleaning", "缺失值处理规则": "cleaning",
    "outlier_handling": "cleaning", "outlier_policy": "cleaning", "outliers_policy": "cleaning",
    "outlier_treatment": "cleaning", "outlier_rules": "cleaning",
    "异常值处理": "cleaning", "异常值处理方式": "cleaning", "离群值处理": "cleaning",
    "duplicate_handling": "cleaning", "duplicate_policy": "cleaning", "duplicate_treatment": "cleaning",
    "duplicate_removal": "cleaning", "duplicates_handling": "cleaning",
    "重复记录处理": "cleaning", "重复值处理": "cleaning", "重复处理": "cleaning",
    "posthoc_tests": "multiple_comparisons", "post_hoc_tests": "multiple_comparisons",
    "posthoc_comparisons": "multiple_comparisons", "post_hoc_comparisons": "multiple_comparisons",
    "pairwise_comparisons": "multiple_comparisons", "pairwise_tests": "multiple_comparisons",
    "事后检验": "multiple_comparisons", "事后比较": "multiple_comparisons", "两两比较": "multiple_comparisons",
    "random_seed": "environment", "seed": "environment", "rng_seed": "environment",
    "environment_info": "environment", "env_info": "environment", "runtime_info": "environment",
    "environment_versions": "environment", "随机种子": "environment", "运行环境": "environment",
    "data_summary": "descriptive_stats", "dataset_summary": "descriptive_stats",
    "descriptive_summary": "descriptive_stats", "table_summary": "descriptive_stats",
    "variable_summary": "descriptive_stats", "column_summary": "descriptive_stats",
    "data_overview": "descriptive_stats", "dataset_overview": "descriptive_stats",
    "数据概览": "descriptive_stats", "数据摘要": "descriptive_stats", "变量汇总": "descriptive_stats",
    "column_info": "dictionary", "column_profiles": "dictionary", "column_profile": "dictionary",
    "table_columns": "dictionary", "field_info": "dictionary", "field_profiles": "dictionary",
    "字段信息": "dictionary", "列信息": "dictionary",
    "sample_size": "accounting", "row_count": "accounting", "row_counts": "accounting",
    "n_rows": "accounting", "sample_sizes": "accounting", "样本量": "accounting", "记录数": "accounting",
    "statistical_hypotheses": "assumptions",
    "统计假设": "assumptions", "前提检验": "assumptions", "前提假设": "assumptions",
    "homogeneity_test": "assumptions", "variance_homogeneity": "assumptions", "homoscedasticity": "assumptions",
    "假设检验结果": "hypothesis_tests", "假设检验结论": "hypothesis_tests",
    "verifiability": "self_check", "可核验性": "self_check", "核验": "self_check",
    "复现说明": "code", "复现方式": "code", "复现步骤": "code", "可复现性": "code",
    "数据质量": "data_quality", "数据质量报告": "data_quality",
}


def normalize(name):
    s = str(name).strip().lower()
    s = re.sub(r"[\s\-/\.]+", "_", s)
    s = re.sub(r"[^0-9a-z_\u4e00-\u9fff]+", "", s)
    return s.strip("_")


_LIST_MARK = re.compile(r"^\s*(?:[-–—•*]|\(?\d+[\.\)、])\s*")
_EXT_ALT = r"json|jsonl|md|txt|csv|tsv|svg|png|jpe?g|pdf|docx?|pptx?|xlsx?|zip|ya?ml|log|db|sqlite3?|parquet|tex|bib|html?|py|sh"
_FILELIKE = re.compile(r"\.(?:" + _EXT_ALT + r")\b", re.I)
_FILE_KEY_RE = re.compile(r"\.(?:" + _EXT_ALT + r")$", re.I)
_STOPWORDS = {"all", "and", "are", "is", "the", "per", "with", "for", "must", "should", "required",
              "include", "includes", "including", "following", "fields", "field", "output", "outputs",
              "return", "returns", "please", "以下", "包括", "包含", "必须", "需要", "返回", "输出",
              "以及", "和", "与", "字段", "说明", "备注", "注意", "提示", "要求", "格式", "示例", "例如",
              "必须包含", "需要包含", "应包含", "应当包含", "应该包含", "至少包含", "必须返回", "需要返回",
              "必须输出", "需要输出", "请返回", "请输出", "请提供", "输出字段", "返回字段", "包含字段",
              "以下字段", "如下字段", "字段列表", "字段名", "字段名称"}
_CN_INSTR_PREFIX = ("必须", "需要", "请", "至少", "以下", "如下", "不要", "不要求", "无需", "不必", "应当", "应该", "应包")
_CN_LABEL_END = ("包含", "包括", "返回", "输出", "字段", "内容", "要求", "列表", "如下", "所示", "说明", "名称")
_NOTE_RE = re.compile(r"\s*[（(][^（）()]*[）)]\s*")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CJK_IDENT_RE = re.compile(r"[\u4e00-\u9fff]{2,12}")


def _is_ident(tok):
    t = str(tok).strip()
    return bool(_IDENT_RE.fullmatch(t) or _CJK_IDENT_RE.fullmatch(t))


def _is_label(tok):
    """True when one side of an inline "label: value" looks like an instruction label, not a field."""
    t = str(tok).strip().lower()
    if not t or t in META_KEYS or t in _STOPWORDS:
        return True
    if t.startswith(_CN_INSTR_PREFIX) or t.endswith(_CN_LABEL_END):
        return True
    if "包含" in t or "必须" in t or "需要" in t:
        return True
    words = [w for w in re.split(r"\s+", t) if w]
    return bool(words) and all(w in _STOPWORDS for w in words)


def _strip_note(tok):
    """Drop parenthetical explanations such as "case_id（案例ID）" or "charts (list of file names)"."""
    t = str(tok).strip()
    q = re.sub(r"\s+", " ", _NOTE_RE.sub(" ", t)).strip()
    if q and q != t and (_is_ident(q) or _is_field_token(q)):
        return q
    return t


def _clean_field_piece(piece):
    """Clean one delimiter-split piece: list marks, quotes, notes, trailing colons, inline explanations."""
    p = _LIST_MARK.sub("", str(piece)).strip().strip("`'\"* ").strip()
    p = _strip_note(p).strip().strip("`'\"* ").rstrip(":：").strip()
    for sep in ("：", ":"):
        if sep in p:
            left, right = [_strip_note(x.strip()).strip() for x in p.split(sep, 1)]
            if not right:
                p = left
            elif not left:
                p = right
            elif _is_label(left) and not _is_label(right) and _is_ident(right):
                p = right
            elif _is_ident(left):
                p = left
            else:
                p = right
            p = _strip_note(p).strip().strip("`'\"* ").rstrip(":：").strip()
            break
    return p


def _split_field_text(text):
    """Field list given as free text: split on ASCII/Chinese comma, semicolon, newline, tab, dunhao."""
    if re.search(r"[,;\n\r\t，；、。]", text):
        parts = []
        for p in re.split(r"[,;\n\r\t，；、。]+", text):
            p = _clean_field_piece(p)
            if p and p.lower() not in META_KEYS:
                parts.append(p)
        return parts
    p = _clean_field_piece(text)
    return [p] if p else []


def _is_field_token(tok):
    tok = tok.strip()
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_ ]*", tok) or re.fullmatch(r"[\u4e00-\u9fff]{2,12}", tok))


def _keep_field(tok):
    """Filter non-field tokens (file names, paths, prose) collected while walking a contract node."""
    t = str(tok).strip().strip("`'\"* ").rstrip(":：").strip()
    if not t or len(t) > 60:
        return None
    if _FILELIKE.search(t) or "/" in t or "\\" in t:
        return None
    if ":" in t or "：" in t:
        return None
    if re.search(r"[。；;!?！？]", t):
        return None
    if not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", t):
        return None
    words = [w for w in re.split(r"\s+", t.lower()) if w]
    if len(words) > 5 or any(w in _STOPWORDS for w in words):
        return None
    if t.startswith(_CN_INSTR_PREFIX) and len(t) > 4:
        return None
    return t


def _walk_fields(node, out, depth=0):
    if depth > 3:
        return
    if isinstance(node, str):
        out.extend(_split_field_text(node))
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str) and item.strip():
                out.extend(_split_field_text(item))
            elif isinstance(item, dict):
                ik = {normalize(k) for k in item}
                strong = ik & (CONTAINER_KEYS - {"required", "properties", "items"})
                fileish = ik & {"file", "filename", "file_name", "path", "file_path"}
                file_keyed = any(_FILE_KEY_RE.search(str(k)) or "/" in str(k) or "\\" in str(k) for k in item)
                name_val = None
                for k in ("name", "field", "key"):
                    if isinstance(item.get(k), str) and item[k].strip():
                        name_val = item[k].strip()
                        break
                named_file = bool(name_val) and bool(_FILELIKE.search(name_val) or "/" in name_val or "\\" in name_val)
                if name_val and not named_file and "id" not in ik:
                    out.append(name_val)
                    if not (strong or fileish or file_keyed):
                        continue
                if strong or fileish or file_keyed:
                    _walk_fields(item, out, depth + 1)
                    continue
                if name_val and not named_file:
                    out.append(name_val)
                    continue
                if isinstance(item.get("id"), str) and item["id"].strip():
                    out.append(item["id"].strip())
                else:
                    _walk_fields(item, out, depth + 1)
    elif isinstance(node, dict):
        for k, v in node.items():
            nk = normalize(k)
            if nk in CONTAINER_KEYS:
                _walk_fields(v, out, depth + 1)
            elif _FILE_KEY_RE.search(str(k)) or "/" in str(k) or "\\" in str(k):
                # {"result.json": {"required_fields": [...]}} style file-keyed containers
                if isinstance(v, (dict, list)):
                    _walk_fields(v, out, depth + 1)
            elif nk in ("field", "field_name") and isinstance(v, str) and v.strip():
                out.append(v.strip())
            elif nk not in SKIP_KEYS and not nk.startswith("_"):
                out.append(str(k).strip())


CONTRACT_SEARCH_SKIP = ("data", "tables", "columns", "inputs", "files", "resources", "data_files",
                        "attachments", "dataset", "datasets", "metadata", "task", "question", "questions")


def _find_contract_node(case, depth=0):
    """Find the output-contract node: top-level keys first, then nested dicts (depth<=3)."""
    if not isinstance(case, dict) or depth > 3:
        return None
    for k in CONTRACT_KEYS:
        if k in case:
            return case[k]
    if isinstance(case.get("contract"), (dict, list)):
        return case["contract"]
    for k, v in case.items():
        if normalize(k) in CONTRACT_SEARCH_SKIP:
            continue
        if isinstance(v, dict):
            node = _find_contract_node(v, depth + 1)
            if node is not None:
                return node
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict):
                    node = _find_contract_node(item, depth + 1)
                    if node is not None:
                        return node
    return None


def extract_contract_fields(case):
    """Return ordered unique list of field names requested by the case."""
    node = _find_contract_node(case, 0) if isinstance(case, dict) else None
    if node is None:
        return []
    if isinstance(node, str):
        out = [t for t in _split_field_text(node) if _is_field_token(t)]
    else:
        if isinstance(node, dict) and not any(normalize(k) in CONTAINER_KEYS for k in node):
            single = node.get("name") or node.get("field") or node.get("key")
            if isinstance(single, str) and single.strip():
                return [single.strip()]
        out = []
        _walk_fields(node, out, 0)
    seen, res = set(), []
    for f in out:
        f = _keep_field(f)
        if not f:
            continue
        key = f.lower()
        if key in META_KEYS or key in seen:
            continue
        seen.add(key)
        res.append(f)
    return res


FUZZY_RULES = [
    (("method_sel", "method_choice", "method_rational", "method_reason", "test_select", "methods_used",
      "statistical_method", "methodolog", "方法选择", "检验方法", "统计方法", "方法说明"), "method_selection"),
    (("artifact", "产物", "output_file", "generated_file", "result_json", "output_json", "deliverable"), "artifacts"),
    (("self_check", "selfcheck", "self_verif", "verification", "verif", "自检", "核验"), "self_check"),
    (("cleaning", "清洗"), "cleaning"),
    (("descriptiv", "描述统计", "stat_summary", "summary_stat", "summary_metric", "statistics", "stats"), "descriptive_stats"),
    (("dictionary", "data_dict", "字段说明", "变量说明"), "dictionary"),
    (("accounting", "row_count", "行数核对", "数据核对"), "accounting"),
    (("confidence", "置信", "_ci", "ci_"), "confidence_intervals"),
    (("effect", "效应"), "effect_sizes"),
    (("multiple", "multiplicity", "p_adjust", "correction", "posthoc", "post_hoc", "pairwise", "多重", "事后", "两两"), "multiple_comparisons"),
    (("contract", "契约"), "output_contract"),
    (("clean", "清洗"), "cleaned_data"),
    (("missing", "缺失"), "missing_report"),
    (("duplicate", "dedup", "重复"), "duplicates_report"),
    (("outlier", "anomal", "异常", "离群"), "outliers_report"),
    (("assumption", "normality", "homoscedas", "homogen", "variance_test", "levene", "前提", "统计假设", "正态性", "方差齐"), "assumptions"),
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
    if "cleaning" in available and n.startswith("cleaning"):
        return "cleaning", "rule"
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
