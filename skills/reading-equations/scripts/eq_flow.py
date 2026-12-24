"""Case inspection, result assembly, self-check and verification."""
from __future__ import annotations

import csv
import re
from pathlib import Path

from eq_claims import audit_claims
from eq_core import (TOOL, VERSION, STATUSES, EqError, canon, load_json, local, parse_xml, read_text,
                     sha256_file, sha256_text, write_json)
from eq_derive import run_derive
from eq_draft import draft_checks, draft_derivation, draft_symbols
from eq_eval import run_checks
from eq_mathml import extract_formulas
from eq_symbols import check_symbols

ASSETS = Path(__file__).resolve().parents[1] / "assets"
DATA_EXT = (".csv", ".tsv")
META_KEYS = {"description", "notes", "instructions", "note", "comment", "version", "type", "title"}
CANDIDATE_KEYS = ("fields", "required_fields", "required", "result_fields", "output_fields", "schema",
                  "properties", "expected_fields", "outputs", "deliverables")
DEFAULT_LIMITATIONS = [
    "Numeric checking uses only Presentation MathML; matrices, piecewise tables, limit operators and content MathML stay structure-only.",
    "PDF and image text layers are not parsed by these stdlib scripts; use the environment PDF/OCR tools and record uncertainty.",
]
FIELD_ALIASES = {"formulas": "equations", "formula_table": "equations", "formula_list": "equations",
                 "parsed_formulas": "equations", "formula_parsing": "equations", "equations_list": "equations",
                 "variables": "symbols", "variable_table": "symbols", "symbol_definitions": "symbols",
                 "symbols_table": "symbols", "variable_explanations": "symbols", "symbol_explanations": "symbols",
                 "explained_variables": "symbols", "numeric_checks": "checks", "substitution_checks": "checks",
                 "consistency_checks": "checks", "verification_checks": "checks",
                 "numeric_verification": "checks", "check_results": "check_results",
                 "derivations": "derivation", "derivation_report": "derivation", "derivation_chain": "derivation",
                 "steps": "derivation_steps", "deduction_steps": "derivation_steps",
                 "reasoning_steps": "derivation_steps", "derivation_steps_list": "derivation_steps",
                 "dependencies": "formula_dependencies", "formula_dependency_graph": "formula_dependencies",
                 "formula_graph": "formula_dependencies",
                 "claims": "claims_audit", "claims_audit": "claims_audit", "explicit_claims": "claims_audit",
                 "reported_claims": "claims_audit", "claim_audit": "claims_audit",
                 "stated_claims": "claims_audit", "claim_table": "claims_audit"}
FUZZY_RULES = (
    ("checkresult", "check_results"),
    ("derivationstep", "derivation_steps"),
    ("deductionstep", "derivation_steps"),
    ("reasoningstep", "derivation_steps"),
    ("dependenc", "formula_dependencies"),
    ("derivation", "derivation"),
    ("formula", "equations"),
    ("equation", "equations"),
    ("latex", "equations"),
    ("variable", "symbols"),
    ("symbol", "symbols"),
    ("numericcheck", "checks"),
    ("substitution", "checks"),
    ("consistencycheck", "checks"),
    ("verification", "checks"),
    ("recomput", "checks"),
    ("uncertaint", "uncertainty"),
    ("limitation", "limitations"),
    ("evidence", "evidence"),
    ("citation", "evidence"),
    ("changelog", "change_log"),
    ("changerecord", "change_log"),
    ("revision", "change_log"),
    ("statusreason", "status_reasons"),
    ("summary", "summary"),
    ("overview", "summary"),
    ("source", "sources"),
    ("inputfile", "sources"),
    ("inspection", "inspection"),
    ("claims", "claims_audit"),
    ("claim", "claims_audit"),
    ("metric", "metrics"),
    ("condition", "conditions"),
)
_MISSING = object()


def _norm_field_name(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def fuzzy_field_target(name):
    norm = _norm_field_name(name)
    if not norm:
        return None
    best = None
    for token, target in FUZZY_RULES:
        if token in norm and (best is None or len(token) > best[0]):
            best = (len(token), target)
    return best[1] if best else None


def _split_names(text):
    return [part.strip() for part in re.split(r"[,;\n]+", text) if part.strip()]


def _count_records(path: Path) -> int:
    suffix = path.suffix.lower()
    if suffix in DATA_EXT:
        text = path.read_bytes().decode("utf-8-sig")
        delim = "\t" if suffix == ".tsv" else ","
        rows = [r for r in csv.reader(text.splitlines(), delimiter=delim) if any(c.strip() for c in r)]
        return max(len(rows) - 1, 0) if rows else 0
    doc = load_json(path)
    if isinstance(doc, list):
        return len(doc)
    if isinstance(doc, dict):
        for key in ("records", "rows", "items", "data", "checks", "predictions", "per_item"):
            value = doc.get(key)
            if isinstance(value, list):
                return len(value)
    return 0


def _xml_summary(path: Path, rel: str) -> dict:
    info = {"path": rel, "math_nodes": 0, "math_ids": [], "formula_ids": [], "presentation_nodes": 0,
            "content_nodes": 0, "tolerant_math_blocks": 0, "parse_error": None}
    try:
        root = parse_xml(path)
    except EqError as exc:
        info["parse_error"] = exc.message
        try:
            text = read_text(path)
        except EqError:
            return info
        opens = re.findall(r"<(?:[A-Za-z_][\w.-]*:)?math(?=[\s/>])", text)
        if opens:
            info["tolerant_math_blocks"] = len(opens)
            info["math_nodes"] = len(opens)
            info["formula_ids"] = re.findall(
                r"<(?:[A-Za-z_][\w.-]*:)?(?:disp-formula|formula|equation)\b[^>]*\bid\s*=\s*[\"']([^\"']+)[\"']", text)
        return info
    for el in root.iter():
        tag = local(el.tag)
        if tag == "math":
            info["math_nodes"] += 1
            if el.get("id"):
                info["math_ids"].append(el.get("id"))
        elif tag in ("mfrac", "msub", "msup", "msubsup", "msqrt", "mroot", "mtable", "mfenced", "mover", "munder", "munderover"):
            info["presentation_nodes"] += 1
        elif tag in ("apply", "ci", "cn", "csymbol"):
            info["content_nodes"] += 1
    for el in root.iter():
        if local(el.tag) in ("disp-formula", "formula", "equation") and el.get("id"):
            info["formula_ids"].append(el.get("id"))
    return info


XML_START = re.compile(r"^<\?xml|^<[A-Za-z][\w:.-]*(\s|>)")


def _looks_like_xml(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            head = handle.read(512)
    except OSError:
        return False
    text = head.decode("utf-8-sig", "ignore").lstrip()
    return bool(XML_START.match(text))


def inspect_input(root) -> dict:
    root = Path(root)
    if not root.exists():
        raise EqError("E_NO_INPUT", f"input path not found: {root.as_posix()}")
    if root.is_file():
        root = root.parent
    files = []
    xmls = []
    pdf_files = []
    warnings = []
    recompute = 0
    total_math = 0
    candidates = [p for p in root.rglob("*") if p.is_file() and not p.is_symlink()]
    for p in sorted(candidates, key=lambda x: x.relative_to(root).as_posix()):
        rel = p.relative_to(root).as_posix()
        suffix = p.suffix.lower()
        files.append({"path": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p), "suffix": suffix})
        if suffix == ".pdf":
            pdf_files.append(rel)
        elif suffix == ".xml" or (suffix == ".txt" and _looks_like_xml(p)):
            info = _xml_summary(p, rel)
            if info["parse_error"]:
                if info["tolerant_math_blocks"]:
                    warnings.append(f"{rel}: {info['parse_error']} (tolerant scan found {info['tolerant_math_blocks']} <math> block(s); extract will attempt recovery)")
                else:
                    warnings.append(f"{rel}: {info['parse_error']}")
            total_math += info["math_nodes"]
            xmls.append(info)
        elif suffix in DATA_EXT or (suffix == ".json" and rel != "case.json"):
            try:
                recompute += _count_records(p)
            except EqError as exc:
                warnings.append(f"{rel}: {exc.message}")
    formula_files = [x["path"] for x in xmls if x["math_nodes"] > 0]
    forbidden = ["back-inferring formulas from results or narrative",
                 "filling unknown or missing values with 0",
                 "presenting guessed definitions or derivations as reported facts"]
    if formula_files and recompute > 0:
        recommended = "ready"
        guidance = ["Formula nodes and numeric records are both present: extract, build the located symbol table, then run numeric checks."]
    elif formula_files:
        recommended = "partial_numeric_data_missing"
        guidance = ["Formula nodes are present but no numeric data table was found: parse and explain formulas, and run numeric checks only on values stated in the text; otherwise report partial."]
    elif recompute > 0:
        recommended = "partial_formula_representation_missing"
        guidance = ["Numeric records exist but no MathML formula nodes were found: check explicit metrics and conditions; report partial for derivation or formula reconstruction."]
    else:
        recommended = "insufficient_evidence_for_formula_or_recompute"
        guidance = ["No MathML formula nodes and no recomputable data were found: verify only explicit metrics, conditions and claims stated in the text.",
                    "Report partial or insufficient_evidence for derivation or recomputation according to the task output contract, list missing objects and handoff points."]
    return {"tool": TOOL, "version": VERSION, "input_root": root.as_posix(), "files": files, "xml": xmls,
            "pdf_files": pdf_files,
            "availability": {"formula_representation": bool(formula_files), "formula_files": formula_files,
                             "formula_nodes": total_math, "recomputable_data_rows": recompute,
                             "tolerant_math_blocks": sum(x.get("tolerant_math_blocks", 0) for x in xmls),
                             "xml_files": len(xmls), "pdf_files": len(pdf_files)},
            "recommended_status": recommended, "guidance": guidance, "forbidden_actions": forbidden,
            "warnings": sorted(warnings)}


def _dedupe(items):
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _names_from(obj):
    names = []
    if isinstance(obj, str):
        return _split_names(obj)
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, str) and item.strip():
                names.extend(_split_names(item))
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id"):
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        names.extend(_split_names(value))
                        break
    elif isinstance(obj, dict):
        names = [k.strip() for k in obj if isinstance(k, str) and k.strip()]
    return names


def contract_fields(case):
    if not isinstance(case, dict):
        return [], "case_not_object"
    contract = None
    origin = None
    for key in ("output_contract", "outputContract", "contract", "result_schema", "result_contract",
                "required_fields", "expected_output", "expected_outputs"):
        if key in case and case[key] is not None:
            contract, origin = case[key], key
            break
    if contract is None:
        return [], "not_declared"
    if isinstance(contract, str):
        return _dedupe(_names_from(contract)), origin
    if isinstance(contract, list):
        return _dedupe(_names_from(contract)), origin
    if isinstance(contract, dict):
        for key in CANDIDATE_KEYS:
            if key in contract:
                return _dedupe(_names_from(contract[key])), f"{origin}.{key}"
        inner_keys = [k for k in contract if k not in META_KEYS]
        if len(inner_keys) == 1 and isinstance(contract[inner_keys[0]], dict):
            inner = contract[inner_keys[0]]
            for key in CANDIDATE_KEYS:
                if key in inner:
                    return _dedupe(_names_from(inner[key])), f"{origin}.{inner_keys[0]}.{key}"
        return _dedupe(inner_keys), f"{origin} (keys)"
    return [], "unrecognized_contract_shape"


def _cid_text(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def case_id_of(case):
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "caseID", "id"):
            text = _cid_text(case.get(key))
            if text is not None:
                return text, key
        for nest in ("case", "input", "meta", "metadata"):
            inner = case.get(nest)
            if isinstance(inner, dict):
                for key in ("case_id", "caseId", "caseID", "id"):
                    text = _cid_text(inner.get(key))
                    if text is not None:
                        return text, f"{nest}.{key}"
    return None, None


def _slim_equations(formulas):
    out = []
    src = formulas.get("source") if isinstance(formulas.get("source"), dict) else {}
    src_file = src.get("file")
    for eq in formulas.get("equations", []):
        locator = {"file": src_file, "line": eq.get("line"), "source_id": eq.get("source_id"),
                   "label": eq.get("label")}
        out.append({"index": eq.get("index"), "source_id": eq.get("source_id"), "label": eq.get("label"),
                    "line": eq.get("line"), "locator": locator,
                    "latex": eq.get("latex"), "linear": eq.get("linear"), "symbols": eq.get("symbols", []),
                    "eval_ready": eq.get("eval_ready"), "diagnostics": eq.get("diagnostics", []),
                    "digest": eq.get("digest")})
    return out


def _auto_evidence(equations, symbols_doc, symbol_report, checks_report, derivation=None, claims_audit=None):
    items = []
    for eq in equations:
        items.append({"kind": "formula", "source_id": eq["source_id"], "label": eq.get("label"),
                      "line": eq.get("line"), "locator": eq.get("locator"),
                      "latex": eq.get("latex"), "eval_ready": eq.get("eval_ready")})
    if isinstance(symbols_doc, dict):
        table = symbols_doc.get("symbols")
        if isinstance(table, dict):
            table = [dict(v, symbol=k) if isinstance(v, dict) else {"symbol": k} for k, v in table.items()]
        if isinstance(table, list):
            for entry in table:
                if isinstance(entry, dict) and entry.get("symbol"):
                    items.append({"kind": "symbol_definition", "symbol": entry.get("symbol"),
                                  "origin": entry.get("origin"), "locator": entry.get("locator")})
    if isinstance(derivation, dict):
        graph = derivation.get("graph") or {}
        for node in graph.get("nodes", []):
            for dep in node.get("depends_on", []):
                items.append({"kind": "formula_dependency", "source_id": node.get("source_id"),
                              "depends_on": dep.get("source_id"), "via_symbol": dep.get("via_symbol")})
        steps = (derivation.get("steps") or {}).get("steps") or []
        for step in steps:
            items.append({"kind": "derivation_step", "step_id": step.get("id"), "claim": step.get("claim"),
                          "uses_formulas": step.get("uses_formulas"), "locator": step.get("locator")})
    if checks_report:
        for rec in checks_report.get("checks", []):
            items.append({"kind": "numeric_check", "check_id": rec.get("id"), "source_id": rec.get("source_id"),
                          "status": rec.get("status"), "reason": rec.get("reason")})
    if isinstance(claims_audit, dict):
        for item in claims_audit.get("claims", []):
            items.append({"kind": "explicit_" + str(item.get("kind", "claim")), "claim_id": item.get("id"),
                          "name": item.get("name"), "value": item.get("value"), "unit": item.get("unit"),
                          "conditions": item.get("conditions"),
                          "check_status": (item.get("check") or {}).get("status"),
                          "locator": item.get("locator")})
        for conf in claims_audit.get("conflicts", []):
            items.append({"kind": "claim_conflict", "name": conf.get("name"), "values": conf.get("values"),
                          "locators": conf.get("locators")})
    return items


def _auto_uncertainty(inspection, formulas, symbol_report, checks_report, derivation=None, claims_audit=None):
    notes = []
    if inspection:
        for w in inspection.get("warnings", []):
            notes.append("inspection: " + w)
        if not inspection.get("availability", {}).get("formula_representation"):
            notes.append("inspection: no MathML formula representation found; derivation and recomputation cannot be verified")
    if formulas:
        for eq in formulas.get("equations", []):
            for d in eq.get("diagnostics", []):
                notes.append(f"formula {eq.get('source_id')}: {d.get('code')} {d.get('message')}")
    if symbol_report:
        for f in symbol_report.get("findings", []):
            if f["severity"] in ("warning", "error"):
                notes.append(f"symbol {f.get('symbol')}: {f['code']} {f['message']}")
    if checks_report:
        for rec in checks_report.get("checks", []):
            if rec.get("status") in ("fail", "insufficient_evidence", "not_applicable", "error"):
                extra = (" missing: " + ", ".join(rec["missing_symbols"])) if rec.get("missing_symbols") else ""
                notes.append(f"check {rec.get('id')} ({rec.get('source_id')}): {rec.get('status')} / {rec.get('reason')}{extra}")
    if isinstance(derivation, dict):
        graph = derivation.get("graph") or {}
        for cycle in graph.get("cycles", []):
            notes.append("derivation: dependency cycle detected: " + " -> ".join(str(c) for c in cycle))
        steps = derivation.get("steps") or {}
        for f in steps.get("findings", []):
            if f.get("severity") in ("warning", "error"):
                notes.append(f"derivation step {f.get('step_id')}: {f.get('code')} {f.get('message')}")
    if isinstance(claims_audit, dict):
        summary = claims_audit.get("summary") or {}
        for conf in claims_audit.get("conflicts", []):
            notes.append("claims audit: conflicting explicit values for " + str(conf.get("name")) + ": "
                         + ", ".join(str(x) for x in conf.get("values", [])) + " at "
                         + ", ".join(str(x) for x in conf.get("locators", [])[:4]))
        if summary.get("total", 0) == 0:
            notes.append("claims audit: no explicit numeric metric or condition statements were found in the provided materials")
    return _dedupe(notes)


def _auto_change_log(formulas, symbols_doc, symbol_report, checks_doc, checks_report, derivation=None, claims_audit=None):
    steps = []
    if formulas is not None:
        steps.append({"step": "extract", "detail": f"{formulas.get('count', 0)} formula(s) from {formulas.get('source', {}).get('file')}"})
    if symbols_doc is not None:
        table = symbols_doc.get("symbols", []) if isinstance(symbols_doc, dict) else []
        count = len(table) if isinstance(table, (list, dict)) else 0
        suffix = " (auto-drafted from source contexts; refine before citing)" if isinstance(symbols_doc, dict) and symbols_doc.get("auto_draft") else ""
        steps.append({"step": "symbols", "detail": f"{count} table entries checked{suffix}"})
    if checks_doc is not None:
        table = checks_doc.get("checks") if isinstance(checks_doc, dict) else None
        count = len(table) if isinstance(table, list) else 0
        suffix = " (auto-drafted from explicit values in the materials)" if isinstance(checks_doc, dict) and checks_doc.get("auto_draft") else ""
        steps.append({"step": "substitute", "detail": f"{count} numeric checks run{suffix}"})
    if isinstance(derivation, dict):
        counts = derivation.get("counts") or {}
        steps_info = derivation.get("steps") or {}
        steps.append({"step": "derive", "detail": f"dependency graph {counts.get('edge_count', 0)} edge(s), {counts.get('cycle_count', 0)} cycle(s); {steps_info.get('count', 0)} derivation step(s) checked"})
    if isinstance(claims_audit, dict):
        csum = claims_audit.get("summary") or {}
        steps.append({"step": "claims", "detail": f"{csum.get('total', 0)} explicit metric/condition claim(s) recorded with locators (conflicts {csum.get('conflicts', 0)})"})
    steps.append({"step": "assemble", "detail": "contract fields kept; missing values stay null and are listed"})
    return steps


def assemble(case_path, workdir, analysis_path=None):
    case = load_json(case_path)
    work = Path(workdir)

    def opt(name):
        p = work / name
        return load_json(p) if p.is_file() else None

    inspection = opt("inspection.json")
    formulas = opt("formulas.json")
    symbols_doc = opt("symbols.json")
    symbol_report = opt("symbol_report.json")
    checks_doc = opt("checks.json")
    checks_report = opt("checks_report.json")
    derivation_steps_doc = opt("derivation.json")
    derivation_report = opt("derivation_report.json")
    claims_audit = opt("claims_audit.json")
    if derivation_report is None and formulas is not None:
        derivation_report = run_derive(formulas, symbols_doc, derivation_steps_doc)
    analysis = load_json(analysis_path) if analysis_path else (opt("analysis.json") or {})
    if not isinstance(analysis, dict):
        raise EqError("E_BAD_ANALYSIS", "analysis override must be a JSON object")
    cid, cid_source = case_id_of(case)
    required, contract_source = contract_fields(case)
    equations = _slim_equations(formulas) if formulas else []
    inspection_slim = None
    if inspection:
        inspection_slim = {k: inspection.get(k) for k in ("availability", "recommended_status", "guidance", "forbidden_actions")}
    reasons = []
    if formulas and formulas.get("count", 0) > 0:
        derived = "success"
        if checks_report:
            counts = checks_report.get("counts", {})
            if counts.get("error", 0):
                derived = "partial"
                reasons.append(f"{counts['error']} numeric check(s) ended in error")
            if counts.get("insufficient_evidence", 0):
                derived = "partial"
                reasons.append(f"{counts['insufficient_evidence']} numeric check(s) lack required values or units")
            if counts.get("not_applicable", 0):
                derived = "partial"
                reasons.append(f"{counts['not_applicable']} numeric check(s) target structure-only formulas")
            if counts.get("fail", 0):
                reasons.append(f"{counts['fail']} numeric check(s) failed verification (discrepancies reported)")
        else:
            derived = "partial"
            reasons.append("no numeric checks were run")
        if symbol_report is None:
            derived = "partial"
            reasons.append("symbol table report is missing")
        elif symbol_report.get("counts", {}).get("error", 0):
            reasons.append(f"{symbol_report['counts']['error']} symbol table error(s) found; see symbol_report")
        structure_only = [eq for eq in equations if not eq.get("eval_ready")]
        if structure_only:
            reasons.append(f"{len(structure_only)} formula(s) are structure-only and were not evaluated numerically")
        if isinstance(derivation_report, dict):
            step_counts = (derivation_report.get("steps") or {}).get("counts") or {}
            if step_counts.get("error", 0):
                reasons.append(f"{step_counts['error']} derivation step error(s) found; see derivation_report (derivation step checks are advisory and do not change status)")
            if (derivation_report.get("graph") or {}).get("cycles"):
                reasons.append("formula dependency graph contains a cycle; topological order is incomplete")
    else:
        derived = "insufficient_evidence"
        reasons.append("no MathML formulas were extracted from the materials")
        if symbol_report and symbol_report.get("table_count"):
            derived = "partial"
            reasons.append("explicit symbol definitions were checked without parsed formulas")
        claims_total0 = (claims_audit.get("summary") or {}).get("total", 0) if isinstance(claims_audit, dict) else 0
        if claims_total0:
            derived = "partial"
            reasons.append(f"{claims_total0} explicit metric/condition claim(s) were audited from the materials without parsed formulas")
    status = analysis.get("status") if analysis.get("status") in STATUSES else derived
    override_reasons = analysis.get("status_reasons")
    if isinstance(override_reasons, list) and override_reasons:
        status_reasons = override_reasons
    else:
        status_reasons = reasons
    if status != "success" and not status_reasons:
        status_reasons = ["status set without a recorded reason"]
    if isinstance(analysis.get("summary"), str) and analysis["summary"].strip():
        summary = analysis["summary"].strip()
    else:
        bits = []
        if formulas:
            bits.append(f"解析 {formulas.get('count', 0)} 条公式")
        if symbol_report:
            bits.append(f"符号表 {symbol_report.get('table_count', 0)} 项（错误 {symbol_report['counts']['error']}，警告 {symbol_report['counts']['warning']}）")
        if checks_report:
            counts = checks_report.get("counts", {})
            bits.append("数值核验 " + str(checks_report.get("count", 0)) + " 项：" + "、".join(f"{k} {v}" for k, v in counts.items()))
        if isinstance(derivation_report, dict):
            dcounts = derivation_report.get("counts") or {}
            bits.append(f"推导 {dcounts.get('step_count', 0)} 步（依赖边 {dcounts.get('edge_count', 0)}，环 {dcounts.get('cycle_count', 0)}）")
        if isinstance(claims_audit, dict):
            csum = claims_audit.get("summary") or {}
            bits.append(f"显式指标/条件核对 {csum.get('total', 0)} 项（冲突 {csum.get('conflicts', 0)}）")
        if not bits:
            bits.append("未产出公式、符号表或数值核验结果")
        summary = "；".join(bits) + "。"
    sources = inspection.get("files", []) if inspection else (analysis.get("sources") if isinstance(analysis.get("sources"), list) else [])
    auto = {}
    if formulas is not None:
        auto["equations"] = equations
        auto["formulas"] = equations
        auto["symbols"] = {"table": symbols_doc.get("symbols", []) if isinstance(symbols_doc, dict) else [], "report": symbol_report}
        auto["symbol_table"] = auto["symbols"]["table"]
        auto["symbol_report"] = symbol_report
    if checks_report is not None:
        auto["checks"] = checks_report
        auto["checks_report"] = checks_report
        auto["verification"] = checks_report
        auto["check_results"] = [{"check_id": rec.get("check_id", rec.get("id")), "id": rec.get("id"),
                                  "source_id": rec.get("source_id"), "status": rec.get("status"),
                                  "passed": rec.get("passed"), "reason": rec.get("reason"),
                                  "detail": rec.get("detail"), "evidence": rec.get("evidence")}
                                 for rec in checks_report.get("checks", [])]
    if isinstance(derivation_report, dict):
        auto["derivation"] = derivation_report
        auto["derivation_report"] = derivation_report
        auto["derivation_steps"] = (derivation_report.get("steps") or {}).get("steps") or []
        auto["formula_dependencies"] = (derivation_report.get("graph") or {}).get("nodes") or []
    if inspection_slim is not None:
        auto["inspection"] = inspection_slim
    if claims_audit is not None and formulas is None:
        auto["equations"] = []
        auto["formulas"] = []
        auto["symbols"] = {"table": [], "report": None}
        auto["symbol_table"] = []
        auto["checks"] = {"status": "not_applicable_no_formulas", "count": 0, "checks": [], "counts": {},
                          "note": "no formulas were extracted; explicit metric/condition claims are audited in claims_audit"}
        auto["checks_report"] = auto["checks"]
        auto["verification"] = auto["checks"]
        auto["check_results"] = []
    if isinstance(claims_audit, dict):
        auto["claims_audit"] = claims_audit
        claim_list = claims_audit.get("claims") if isinstance(claims_audit.get("claims"), list) else []
        auto["claims"] = claim_list
        auto["explicit_claims"] = claim_list
        auto["metrics"] = [c for c in claim_list if c.get("kind") in ("metric", "table_value", "json_value", "stated_number")]
        auto["conditions"] = [c for c in claim_list if c.get("kind") == "condition"]
    auto.update({"status": status, "case_id": cid, "summary": summary, "sources": sources})
    fields_override = analysis.get("fields") if isinstance(analysis.get("fields"), dict) else {}
    result = {"case_id": cid}
    if isinstance(case, dict):
        result["task"] = case.get("title") or case.get("title_zh") or ""
    result["status"] = status
    result["status_reasons"] = status_reasons
    result["summary"] = summary
    auto_ev = analysis.get("evidence") if isinstance(analysis.get("evidence"), list) else _auto_evidence(equations, symbols_doc, symbol_report, checks_report, derivation_report, claims_audit)
    auto_unc = analysis.get("uncertainty") if isinstance(analysis.get("uncertainty"), list) else _auto_uncertainty(inspection, formulas, symbol_report, checks_report, derivation_report, claims_audit)
    auto_lim = analysis.get("limitations") if isinstance(analysis.get("limitations"), list) else list(DEFAULT_LIMITATIONS)
    if not isinstance(analysis.get("limitations"), list) and isinstance(claims_audit, dict):
        auto_lim = list(auto_lim) + ["Explicit metrics and conditions are copied from the materials without recomputation; single-source statements are not independently verified results."]
    auto_log = analysis.get("change_log") if isinstance(analysis.get("change_log"), list) else _auto_change_log(formulas, symbols_doc, symbol_report, checks_doc, checks_report, derivation_report, claims_audit)
    auto_symbols = isinstance(symbols_doc, dict) and symbols_doc.get("auto_draft") is True
    auto_checks = isinstance(checks_doc, dict) and checks_doc.get("auto_draft") is True
    auto_steps = isinstance(derivation_steps_doc, dict) and derivation_steps_doc.get("auto_draft") is True
    if not isinstance(analysis.get("uncertainty"), list):
        draft_notes = []
        if auto_symbols:
            draft_notes.append("symbol table was auto-drafted from source contexts: entries marked inferred/unspecified are not published definitions and must be verified before citing")
        if auto_checks:
            draft_notes.append("numeric checks were auto-drafted from explicit values stated in the materials: assignments carry locators and no expected value was invented")
        if auto_steps:
            draft_notes.append("derivation steps were auto-drafted from parsed formula structure: they restate source equations and symbol dependencies without new algebraic claims")
        if isinstance(claims_audit, dict) and claims_audit.get("auto_draft") is True:
            draft_notes.append("explicit metric/condition claims were auto-collected from the provided materials with locators and no recomputation: values are reported statements, not independently verified results")
        if draft_notes:
            auto_unc = _dedupe(list(auto_unc) + draft_notes)
    if not isinstance(analysis.get("change_log"), list) and auto_steps:
        for item in auto_log:
            if isinstance(item, dict) and item.get("step") == "derive":
                item["detail"] = str(item.get("detail", "")) + " (steps auto-drafted from parsed formula structure)"
                break
    auto.update({"evidence": auto_ev, "uncertainty": auto_unc, "limitations": auto_lim, "change_log": auto_log})
    provided = []
    missing = []
    for name in required:
        auto_name = FIELD_ALIASES.get(name, name)
        if name in fields_override:
            result[name] = fields_override[name]
            provided.append(name)
            continue
        value = _MISSING
        if auto_name in auto and auto[auto_name] is not None:
            value = auto[auto_name]
        elif name in analysis and name not in ("fields",):
            value = analysis[name]
        elif auto_name in analysis and auto_name not in ("fields",):
            value = analysis[auto_name]
        else:
            target = fuzzy_field_target(name)
            if target and target in auto and auto[target] is not None:
                value = auto[target]
            elif target and target in analysis and target != "fields":
                value = analysis[target]
        if value is not _MISSING:
            result[name] = value
            provided.append(name)
        else:
            result[name] = None
            missing.append(name)
    for key, value in fields_override.items():
        if key not in result:
            result[key] = value
    for key in ("equations", "formulas", "symbols", "symbol_table", "checks", "check_results",
                "derivation", "derivation_steps", "formula_dependencies", "inspection", "claims_audit"):
        if key not in result and key in auto and auto[key] is not None:
            result[key] = auto[key]
    result["analysis"] = {"equations": equations, "symbol_report": symbol_report,
                          "checks_report": checks_report, "derivation": derivation_report,
                          "inspection": inspection_slim, "claims_audit": claims_audit}
    result["evidence"] = auto_ev
    result["uncertainty"] = auto_unc
    result["limitations"] = auto_lim
    result["sources"] = sources
    result["change_log"] = auto_log
    result["contract_check"] = {"contract_source": contract_source, "required_fields": required, "provided_fields": provided,
                                "missing_fields": missing, "case_id_source": cid_source, "case_id_found": cid is not None}
    digest_payload = {"status": status, "equations": equations, "symbol_report": symbol_report,
                      "checks_report": checks_report, "derivation": derivation_report,
                      "inspection": inspection_slim, "claims_audit": claims_audit}
    result["provenance"] = {"tool": TOOL, "version": VERSION,
                            "synthetic_example": bool(case.get("synthetic", False)) if isinstance(case, dict) else False,
                            "inputs_digest": sha256_text(canon(sources)), "analysis_digest": sha256_text(canon(digest_payload))}
    return result


def check_result(result_path, case_path):
    result = load_json(result_path)
    case = load_json(case_path)
    if not isinstance(result, dict):
        raise EqError("E_BAD_RESULT", "result.json must contain a JSON object")
    problems = []
    warnings = []
    cid, _ = case_id_of(case)
    result_cid = result.get("case_id")
    if "case_id" not in result:
        problems.append("result is missing top-level case_id")
    if cid is None:
        warnings.append("case.json has no case_id to compare against")
    elif result_cid != cid:
        problems.append(f"case_id mismatch: result has {result_cid!r}, case has {cid!r}")
    required, source = contract_fields(case)
    missing = [f for f in required if f not in result]
    if missing:
        problems.append("missing output_contract fields: " + ", ".join(missing))
    nulls = [f for f in required if f in result and result[f] is None]
    if nulls:
        warnings.append("contract fields left null (must be explained in uncertainty/status_reasons): " + ", ".join(nulls))
    status = result.get("status")
    if status not in STATUSES:
        problems.append(f"status {status!r} is not one of {', '.join(STATUSES)}")
    reasons = result.get("status_reasons")
    if status in ("partial", "insufficient_evidence", "error") and (not isinstance(reasons, list) or not reasons):
        problems.append(f"status {status!r} requires non-empty status_reasons")
    if status == "insufficient_evidence" and not result.get("uncertainty") and not result.get("limitations"):
        problems.append("insufficient_evidence result must record uncertainty or limitations")
    cc = result.get("contract_check")
    if isinstance(cc, dict) and isinstance(cc.get("missing_fields"), list) and cc["missing_fields"] and status == "success":
        warnings.append("contract_check.missing_fields is non-empty while status is success: " + ", ".join(map(str, cc["missing_fields"])))
    for key in ("sources", "evidence", "uncertainty", "limitations", "status_reasons"):
        if key not in result or result[key] is None:
            warnings.append(f"top-level {key} is missing")
    if status != "success" and not result.get("status_reasons"):
        warnings.append("status_reasons is empty for a non-success status")
    return {"ok": not problems, "case_id": result_cid, "expected_case_id": cid, "status": status,
            "contract_source": source, "required_fields": required, "missing_fields": missing,
            "problems": problems, "warnings": warnings}


import re
import shutil

from eq_eval import evaluate_naive, to_decimal


def run_pipeline(input_root, source_rel, symbols_path, checks_path, work, steps_path=None):
    input_root = Path(input_root)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    inspection = inspect_input(input_root)
    write_json(work / "inspection.json", inspection)
    label = Path(source_rel).as_posix()
    formulas = extract_formulas(input_root / source_rel, label)
    write_json(work / "formulas.json", formulas)
    table = load_json(symbols_path)
    write_json(work / "symbols.json", table)
    symbol_report = check_symbols(formulas, table)
    write_json(work / "symbol_report.json", symbol_report)
    checks_doc = load_json(checks_path)
    write_json(work / "checks.json", checks_doc)
    checks_report = run_checks(formulas, checks_doc, table)
    write_json(work / "checks_report.json", checks_report)
    steps_doc = load_json(steps_path) if steps_path else None
    if steps_doc is None and (work / "derivation.json").is_file():
        steps_doc = load_json(work / "derivation.json")
    if steps_doc is not None:
        write_json(work / "derivation.json", steps_doc)
    derivation_report = run_derive(formulas, table, steps_doc)
    write_json(work / "derivation_report.json", derivation_report)
    return {"inspection": inspection, "formulas": formulas, "symbol_report": symbol_report,
            "checks_report": checks_report, "derivation_report": derivation_report}


def verify_work(work, input_root, out_path=None, result_path=None):
    work = Path(work)
    input_root = Path(input_root)
    problems = []
    notes = []
    fresh = inspect_input(input_root)
    inspection_path = work / "inspection.json"
    if inspection_path.is_file():
        inspection = load_json(inspection_path)
        if canon(inspection.get("files")) != canon(fresh.get("files")):
            problems.append("input files changed since inspection.json was written (sha256/size mismatch)")
    else:
        problems.append("inspection.json missing from work directory")
    formulas = None
    formulas_path = work / "formulas.json"
    if not formulas_path.is_file():
        if (work / "claims_audit.json").is_file():
            notes.append("no formulas.json in work directory; claims-only audit recomputed")
        else:
            problems.append("formulas.json missing from work directory")
    else:
        formulas = load_json(formulas_path)
        src = formulas.get("source") if isinstance(formulas, dict) else None
        rel = src.get("file") if isinstance(src, dict) else None
        if not isinstance(rel, str) or not rel:
            problems.append("formulas.json has no source.file reference")
        else:
            target = input_root / rel
            if not target.is_file():
                problems.append(f"source XML referenced by formulas.json not found: {rel}")
            elif sha256_file(target) != src.get("sha256"):
                problems.append(f"sha256 mismatch for {rel}: formulas.json is stale")
            else:
                try:
                    ref = extract_formulas(target, rel)
                except EqError as exc:
                    problems.append(f"re-extraction failed: {exc}")
                    ref = None
                if ref is not None and canon(ref) != canon(formulas):
                    problems.append("formulas.json differs from re-extracted formulas (edited or stale)")
                    notes.append(f"re-extracted digest {ref['digest']} vs recorded {formulas.get('digest')}")
    symbols_path = work / "symbols.json"
    table = load_json(symbols_path) if symbols_path.is_file() else None
    symbol_report = None
    if table is not None and formulas is not None:
        ref = check_symbols(formulas, table)
        recorded_path = work / "symbol_report.json"
        recorded = load_json(recorded_path) if recorded_path.is_file() else None
        if recorded is None:
            problems.append("symbol_report.json missing though symbols.json exists")
        elif canon(recorded) != canon(ref):
            problems.append("symbol_report.json differs from recomputed report")
        symbol_report = ref
    checks_path = work / "checks.json"
    checks_doc = load_json(checks_path) if checks_path.is_file() else None
    checks_report = None
    if checks_doc is not None and formulas is not None:
        ref = run_checks(formulas, checks_doc, table)
        recorded_path = work / "checks_report.json"
        recorded = load_json(recorded_path) if recorded_path.is_file() else None
        if recorded is None:
            problems.append("checks_report.json missing though checks.json exists")
        elif canon(recorded) != canon(ref):
            problems.append("checks_report.json differs from recomputed report")
        checks_report = ref
    derivation_report = None
    if formulas is not None:
        steps_path = work / "derivation.json"
        steps_doc = load_json(steps_path) if steps_path.is_file() else None
        ref = run_derive(formulas, table, steps_doc)
        derivation_report = ref
        recorded_path = work / "derivation_report.json"
        recorded = load_json(recorded_path) if recorded_path.is_file() else None
        if recorded is None:
            notes.append("no derivation_report.json in work directory; derivation graph recomputed only")
        elif canon(recorded) != canon(ref):
            problems.append("derivation_report.json differs from recomputed report")
    claims_audit = None
    claims_path = work / "claims_audit.json"
    if claims_path.is_file():
        try:
            ref = audit_claims(input_root)
            recorded_claims = load_json(claims_path)
        except EqError as exc:
            problems.append("claims_audit.json unreadable: " + exc.message)
            ref = None
            recorded_claims = None
        if ref is not None:
            if canon(recorded_claims) != canon(ref):
                problems.append("claims_audit.json differs from recomputed audit (edited or stale)")
            claims_audit = ref
    if formulas is not None and table is None:
        notes.append("no symbols.json in work directory; symbol checks skipped")
    if formulas is not None and table is not None and checks_doc is None:
        notes.append("no checks.json in work directory; numeric checks skipped")
    result_digest = None
    result_path = Path(result_path) if result_path else work / "result.json"
    case_path = input_root / "case.json"
    if result_path.is_file() and case_path.is_file():
        report = check_result(result_path, case_path)
        if not report["ok"]:
            problems.extend("result.json: " + p for p in report["problems"])
        notes.extend("result.json: " + w for w in report["warnings"])
        result = load_json(result_path)
        recorded_digest = (result.get("provenance") or {}).get("analysis_digest") if isinstance(result, dict) else None
        rebuilt = assemble(case_path, work)
        expected_digest = rebuilt["provenance"]["analysis_digest"]
        if recorded_digest != expected_digest:
            problems.append("result.json analysis_digest does not match recomputed analysis (stale or edited); re-run assemble")
        elif canon(result) != canon(rebuilt):
            problems.append("result.json content differs from the reassembled result (stale or edited); re-run assemble")
        result_digest = expected_digest
    else:
        problems.append("result.json or case.json missing; cannot verify final deliverable")
    report = {"tool": TOOL, "version": VERSION, "ok": not problems, "problems": problems, "notes": notes,
              "checked": {"input_files": len(fresh.get("files", [])), "formulas": (formulas or {}).get("count"),
                          "symbol_report": symbol_report is not None, "checks_report": checks_report is not None,
                          "derivation_report": derivation_report is not None,
                          "claims_audit": claims_audit is not None,
                          "result_analysis_digest": result_digest}}
    if out_path:
        write_json(out_path, report)
    return report


def _naive_verdict(check, eq):
    try:
        if eq is None:
            raise EqError("E_UNKNOWN_SOURCE", "no parsed formula for source_id")
        if not eq.get("eval_ready"):
            raise EqError("E_NOT_EVALUABLE", "formula is structure-only")
        raw_env = {}
        for sym, spec in (check.get("assignments") or {}).items():
            if isinstance(spec, dict) and spec.get("value") is not None:
                raw_env[sym] = spec["value"]
        _, val = evaluate_naive(eq.get("naive", ""), raw_env)
        expected = check.get("expected")
        if expected is None:
            return "computed", None
        exp_val = to_decimal(expected.get("value"), "expected")
        tol = check.get("tolerance") or {}
        rel = to_decimal(tol.get("rel", "1e-6"), "tolerance.rel")
        ab = to_decimal(tol.get("abs", "0"), "tolerance.abs")
        if abs(val - exp_val) <= max(ab, rel * abs(exp_val)):
            return "pass", None
        return "fail", "value_mismatch_naive"
    except EqError as exc:
        if exc.code == "E_MISSING_SYMBOL":
            return "insufficient_evidence", exc.code
        return "error", exc.code


def bench(assets_dir=None) -> dict:
    base = Path(assets_dir) if assets_dir else ASSETS
    case_dir = base / "demo-case"
    xml_rel = "artifacts/source-formulas.txt"
    symbols_doc = load_json(case_dir / "symbols.json")
    checks_doc = load_json(case_dir / "checks.json")
    formulas = extract_formulas(case_dir / xml_rel, xml_rel)
    all_checks = list(checks_doc.get("checks") or []) + list(checks_doc.get("probes") or [])
    structured_checks = run_checks(formulas, {"checks": all_checks}, symbols_doc)
    by_source = {eq["source_id"]: eq for eq in formulas["equations"]}
    numeric = []
    s_match = 0
    n_match = 0
    unit_sensitive = {"total": 0, "structured_correct": 0, "naive_correct": 0}
    for check, rec in zip(all_checks, structured_checks["checks"]):
        label = check.get("expect_verdict", rec["status"])
        n_status, n_detail = _naive_verdict(check, by_source.get(check.get("source_id")))
        s_ok = rec["status"] == label
        n_ok = n_status == label
        s_match += 1 if s_ok else 0
        n_match += 1 if n_ok else 0
        if check.get("probe") in ("unit_conversion", "unit_mismatch"):
            unit_sensitive["total"] += 1
            unit_sensitive["structured_correct"] += 1 if s_ok else 0
            unit_sensitive["naive_correct"] += 1 if n_ok else 0
        numeric.append({"id": rec["id"], "source_id": rec.get("source_id"), "probe": check.get("probe"),
                        "label": label, "structured": rec["status"], "structured_reason": rec.get("reason"),
                        "naive": n_status, "naive_detail": n_detail, "naive_matches_label": n_ok})
    table_keys = {s["symbol"].strip() for s in symbols_doc["symbols"] if isinstance(s, dict) and isinstance(s.get("symbol"), str)}
    structured_keys = set(formulas["symbols"].keys())
    naive_tokens = set()
    token_re = re.compile("[A-Za-z_]+")
    for eq in formulas["equations"]:
        for tok in token_re.findall(eq["linear"]):
            naive_tokens.add(tok)

    def score(found, truth):
        tp = len(found & truth)
        fp = len(found - truth)
        fn = len(truth - found)
        precision = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
        recall = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
        return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall,
                "false_positives": sorted(found - truth), "missed": sorted(truth - found)}

    incomplete = {"symbols": [s for s in symbols_doc["symbols"] if not (isinstance(s, dict) and s.get("symbol") == "p")]}
    structured_issue = check_symbols(formulas, incomplete)
    incomplete_keys = {s["symbol"].strip() for s in incomplete["symbols"] if isinstance(s, dict) and isinstance(s.get("symbol"), str)}
    naive_undefined = sorted(naive_tokens - incomplete_keys)
    summary = {
        "numeric": {"total": len(numeric), "structured_matches_label": s_match, "naive_matches_label": n_match,
                    "unit_sensitive": unit_sensitive},
        "symbols": {"table_symbols": len(table_keys),
                    "structured_inventory": score(structured_keys, table_keys),
                    "naive_inventory": score(naive_tokens, table_keys),
                    "incomplete_table_detection": {"truth": ["p"], "structured_flagged": structured_issue["undefined_symbols"],
                                                   "naive_flagged": naive_undefined}},
    }
    return {"tool": TOOL, "version": VERSION, "synthetic": True,
            "note": "Synthetic demo assets only; not official cases or scores.",
            "numeric_checks": numeric, "summary": summary}


def run_demo(outdir) -> dict:
    out = Path(outdir)
    if out.exists():
        raise EqError("E_OUT_EXISTS", f"choose a new output directory; {out.as_posix()} already exists")
    case_dir = ASSETS / "demo-case"
    out.mkdir(parents=True)
    input_dir = out / "input"
    shutil.copytree(case_dir / "artifacts", input_dir / "artifacts")
    shutil.copyfile(case_dir / "case.json", input_dir / "case.json")
    work = out / "work"
    steps_path = case_dir / "derivation.json"
    run_pipeline(input_dir, "artifacts/source-formulas.txt", case_dir / "symbols.json", case_dir / "checks.json", work,
                 steps_path=steps_path if steps_path.is_file() else None)
    result = assemble(input_dir / "case.json", work)
    write_json(work / "result.json", result)
    verification = verify_work(work, input_dir, work / "verification.json")
    checks_report = result["analysis"]["checks_report"] or {}
    symbol_report = result["analysis"]["symbol_report"] or {}
    return {"outdir": out.as_posix(), "status": result["status"], "summary": result["summary"],
            "result_path": (work / "result.json").as_posix(), "verification_ok": verification["ok"],
            "check_counts": checks_report.get("counts", {}), "symbol_counts": symbol_report.get("counts", {})}


def discover_sources(inspection):
    """Rank XML-like candidate sources from an inspection document (best first)."""
    xmls = (inspection or {}).get("xml") or []
    ranked = []
    for info in xmls:
        rel = info.get("path") or ""
        if not isinstance(rel, str) or not rel:
            continue
        math_nodes = info.get("math_nodes", 0) or 0
        tolerant = info.get("tolerant_math_blocks", 0) or 0
        if math_nodes <= 0 and tolerant <= 0:
            continue
        low = rel.lower()
        base = low.rsplit("/", 1)[-1]
        score = 0
        if "source-formulas" in base or "source_formulas" in base or "sourceformulas" in base:
            score += 100
        elif "formula" in base or "equation" in base:
            score += 60
        if "publisher" in base or "source" in base:
            score += 40
        if "artifact" in low:
            score += 15
        if base.endswith(".xml"):
            score += 5
        if tolerant and not math_nodes:
            score -= 10
        if info.get("parse_error"):
            score -= 5
        ranked.append((-score, rel))
    ranked.sort()
    return [rel for _, rel in ranked]


def fallback_result(case_path, message):
    """Honest error result that keeps case_id and fills every contract field."""
    case = None
    try:
        case = load_json(case_path)
    except Exception:
        case = None
    cid, cid_source = case_id_of(case)
    required, contract_source = contract_fields(case)
    task = ""
    if isinstance(case, dict):
        task = case.get("title") or case.get("title_zh") or ""
    note = str(message).strip()[:300] or "unknown error"
    result = {
        "case_id": cid,
        "task": task,
        "status": "error",
        "status_reasons": ["pipeline stopped before a verified analysis was produced: " + note],
        "summary": "流水线在产出可验证分析前中断；该结果如实记录故障与缺失字段，未填入任何未核实的数值或公式。",
        "sources": [],
        "evidence": [],
        "uncertainty": ["internal error: " + note],
        "limitations": list(DEFAULT_LIMITATIONS) + ["This fallback result was written by the top-level error handler."],
        "change_log": [{"step": "fallback", "detail": "error handler wrote an honest partial result instead of crashing"}],
        "analysis": {"equations": [], "symbol_report": None, "checks_report": None,
                     "derivation": None, "inspection": None},
    }
    provided = []
    for name in required:
        if name in result:
            provided.append(name)
        else:
            result[name] = None
    result["contract_check"] = {"contract_source": contract_source, "required_fields": required,
                                "provided_fields": provided,
                                "missing_fields": [f for f in required if f not in provided],
                                "case_id_source": cid_source, "case_id_found": cid is not None}
    result["provenance"] = {"tool": TOOL, "version": VERSION, "synthetic_example": False,
                            "inputs_digest": sha256_text(""),
                            "analysis_digest": sha256_text(canon({"status": "error", "message": note}))}
    return result


GREEK_NAMES = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
               "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι",
               "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
               "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ",
               "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ",
               "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
               "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω"}
BLOCK_SPLIT_RE = re.compile(r"(?i)<\s*/?\s*(?:title|p|abstract|caption|label|td|th|list-item|term|def|para|section-title|fig|table-wrap-footnote|li|h[1-6]|disp-formula|table-wrap)\b[^>]*>")
TAG_STRIP_RE = re.compile(r"<[^>]{0,4000}>")


def _read_text_lenient(path, limit=800000):
    try:
        raw = path.read_bytes()[:limit]
    except OSError:
        return ""
    return raw.decode("utf-8-sig", "replace")


def _strip_markup(segment):
    text = TAG_STRIP_RE.sub(" ", segment)
    try:
        import html as _html
        text = _html.unescape(text)
    except Exception:
        pass
    return re.sub(r"\s+", " ", text).strip()


def _symbol_pattern(sym):
    s = str(sym).strip()
    if not s:
        return None
    variants = [s]
    core = s.strip("$")
    if core != s:
        variants.append(core)
    for cand in list(variants):
        if cand.startswith("\\") and " " in cand:
            head, _, tail = cand.partition(" ")
            name = head[1:]
            if name in GREEK_NAMES:
                variants.append(GREEK_NAMES[name] + tail.lstrip())
            elif name.lower() in GREEK_NAMES:
                variants.append(GREEK_NAMES[name.lower()] + tail.lstrip())
    for cand in list(variants):
        if cand.startswith("\\"):
            name = cand[1:]
            if name in GREEK_NAMES:
                variants.append(GREEK_NAMES[name])
            elif name.lower() in GREEK_NAMES:
                variants.append(GREEK_NAMES[name.lower()])
    pats = []
    for v in variants:
        if not v:
            continue
        if "_" in v and not v.startswith("\\") and len(v) > 1:
            head, _, tail = v.partition("_")
            body = re.escape(head) + r"[\s_]?" + re.escape(tail.strip("{}"))
        else:
            body = re.escape(v)
        if body not in pats:
            pats.append(body)
    if not pats:
        return None
    return "(?:" + "|".join(pats) + ")"


def collect_symbol_contexts(formulas, input_root, max_contexts=6, symbols=None):
    input_root = Path(input_root)
    if input_root.is_file():
        input_root = input_root.parent
    wanted = []
    if isinstance(symbols, (list, tuple)):
        wanted = [str(x).strip() for x in symbols if str(x).strip()]
    elif isinstance(formulas, dict) and isinstance(formulas.get("symbols"), dict):
        wanted = sorted(formulas["symbols"].keys())
    else:
        eqs = formulas.get("equations", []) if isinstance(formulas, dict) else (formulas if isinstance(formulas, list) else [])
        for eq in eqs:
            if not isinstance(eq, dict):
                continue
            for sym in eq.get("symbols") or []:
                if isinstance(sym, str):
                    wanted.append(sym)
        wanted.sort()
    wanted = list(dict.fromkeys(wanted))
    patterns = {}
    for sym in wanted:
        pat = _symbol_pattern(sym)
        if pat:
            try:
                patterns[sym] = re.compile(r"(?<![A-Za-z0-9_])" + pat + r"(?![A-Za-z0-9_])")
            except re.error:
                continue
    contexts = {sym: [] for sym in wanted}
    try:
        max_contexts = max(1, int(max_contexts))
    except (TypeError, ValueError):
        max_contexts = 6
    files = []
    if input_root.is_dir():
        files = sorted((f for f in input_root.rglob("*") if f.is_file() and not f.is_symlink()),
                       key=lambda x: x.relative_to(input_root).as_posix())
    for path in files:
        rel = path.relative_to(input_root).as_posix()
        if rel == "case.json":
            continue
        suffix = path.suffix.lower()
        if suffix not in (".xml", ".txt", ".tex", ".md", ".csv", ".tsv", ".html", ".htm"):
            continue
        text = _read_text_lenient(path)
        if not text.strip():
            continue
        markup = suffix in (".xml", ".html", ".htm") or (suffix == ".txt" and _looks_like_xml(path))
        if markup:
            raw_segments = BLOCK_SPLIT_RE.split(text)
        elif suffix in (".csv", ".tsv"):
            raw_segments = text.splitlines()
        else:
            raw_segments = re.split(r"\n\s*\n", text)
            if len(raw_segments) < 3:
                raw_segments = text.splitlines()
        expanded = []
        for raw in raw_segments:
            if len(raw) <= 3500:
                expanded.append(raw)
            else:
                for start in range(0, len(raw), 3000):
                    expanded.append(raw[start:start + 3000])
        seg_index = 0
        for raw in expanded:
            if markup or "<" in raw:
                seg = _strip_markup(raw)
            else:
                seg = re.sub(r"\s+", " ", raw).strip()
            if len(seg) < 4:
                continue
            seg_index += 1
            locator = f"{rel}#seg-{seg_index}"
            for sym, rx in patterns.items():
                if len(contexts[sym]) >= max_contexts:
                    continue
                m = rx.search(seg)
                if not m:
                    continue
                start = max(0, m.start() - 120)
                end = min(len(seg), m.end() + 200)
                snippet = ("…" if start > 0 else "") + seg[start:end].strip() + ("…" if end < len(seg) else "")
                contexts[sym].append({"file": rel, "locator": locator, "offset": m.start(), "snippet": snippet})
    missing = [sym for sym in wanted if not contexts[sym]]
    return {"tool": TOOL, "version": VERSION, "input_root": input_root.as_posix(),
            "symbol_count": len(wanted), "contexts": contexts, "missing": missing,
            "max_contexts": max_contexts}


def run_case(input_root, work, out=None, case_path=None, analysis_path=None):
    input_root = Path(input_root)
    if not input_root.exists():
        raise EqError("E_NO_INPUT", f"input path not found: {input_root.as_posix()}")
    if input_root.is_file():
        input_root = input_root.parent
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    case_file = Path(case_path) if case_path else input_root / "case.json"
    out_path = Path(out) if out else work / "result.json"
    if not out_path.parent.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)
    report = {"tool": TOOL, "version": VERSION, "input": input_root.as_posix(),
              "steps": [], "attempts": [], "warnings": [], "auto_drafted": []}
    inspection = inspect_input(input_root)
    write_json(work / "inspection.json", inspection)
    report["steps"].append("inspect")
    formulas = None
    chosen = None
    formulas_path = work / "formulas.json"
    if formulas_path.is_file():
        try:
            formulas = load_json(formulas_path)
            chosen = (formulas.get("source") or {}).get("file") if isinstance(formulas, dict) else None
            report["steps"].append(f"reuse formulas.json ({chosen})")
        except EqError as exc:
            report["warnings"].append("existing formulas.json unreadable: " + exc.message)
            formulas = None
    if formulas is None:
        zero_candidate = None
        zero_rel = None
        for rel in discover_sources(inspection):
            try:
                candidate = extract_formulas(input_root / rel, rel)
            except EqError as exc:
                report["attempts"].append({"source": rel, "error": exc.code})
                continue
            count = candidate.get("count", 0) if isinstance(candidate, dict) else 0
            report["attempts"].append({"source": rel, "count": count})
            if count > 0:
                formulas = candidate
                chosen = rel
                break
            if zero_candidate is None:
                zero_candidate = candidate
                zero_rel = rel
        if formulas is None and zero_candidate is not None:
            formulas = zero_candidate
            chosen = zero_rel
        if formulas is not None:
            write_json(formulas_path, formulas)
            report["steps"].append(f"extract {formulas.get('count', 0)} formula(s) from {chosen}")
        else:
            report["warnings"].append("no XML source with formula nodes was found; formulas.json not written")
    claims_audit = None
    try:
        claims_audit = audit_claims(input_root)
        csummary = claims_audit.get("summary") or {}
        ctotal = csummary.get("total", 0)
        if ctotal > 0:
            write_json(work / "claims_audit.json", claims_audit)
            report["steps"].append(f"claims: {ctotal} explicit metric/condition claim(s) audited (conflicts {csummary.get('conflicts', 0)})")
        else:
            report["steps"].append("claims: no explicit numeric metric or condition statements found")
            if (work / "claims_audit.json").is_file():
                (work / "claims_audit.json").unlink()
    except Exception as exc:
        report["warnings"].append("claims audit skipped: " + type(exc).__name__)
        claims_audit = None
    symbols_doc = None
    symbols_path = work / "symbols.json"
    if symbols_path.is_file():
        try:
            symbols_doc = load_json(symbols_path)
        except EqError as exc:
            report["warnings"].append("symbols.json unreadable: " + exc.message)
    if symbols_doc is None and formulas is not None and formulas.get("count", 0) > 0:
        try:
            symbols_doc = draft_symbols(formulas, input_root)
            write_json(symbols_path, symbols_doc)
            report["auto_drafted"].append("symbols.json")
            counts = symbols_doc.get("origin_counts", {})
            detail = ", ".join(f"{k} {v}" for k, v in counts.items())
            report["steps"].append(f"auto-draft symbols.json from source contexts ({detail})")
        except EqError as exc:
            report["warnings"].append("auto-draft symbols skipped: " + exc.code + " " + exc.message)
            symbols_doc = None
    symbol_report = None
    if formulas is not None and symbols_doc is not None:
        try:
            symbol_report = check_symbols(formulas, symbols_doc)
            write_json(work / "symbol_report.json", symbol_report)
            report["steps"].append(f"symbols: {symbol_report.get('table_count', 0)} table entries checked")
        except EqError as exc:
            report["warnings"].append("symbol checks skipped: " + exc.code + " " + exc.message)
    elif symbols_doc is not None and formulas is None:
        report["warnings"].append("symbols.json present but no formulas.json; symbol report skipped")
    checks_doc = None
    checks_path = work / "checks.json"
    if checks_path.is_file():
        try:
            checks_doc = load_json(checks_path)
        except EqError as exc:
            report["warnings"].append("checks.json unreadable: " + exc.message)
    if checks_doc is None and formulas is not None and formulas.get("count", 0) > 0:
        try:
            drafted = draft_checks(formulas, symbols_doc, input_root)
            if drafted.get("checks"):
                checks_doc = drafted
                write_json(checks_path, checks_doc)
                report["auto_drafted"].append("checks.json")
                report["steps"].append(f"auto-draft checks.json ({len(drafted['checks'])} explicit-value check(s))")
            else:
                report["steps"].append("auto-draft checks: no formula had complete explicit values and units; checks.json not written")
        except EqError as exc:
            report["warnings"].append("auto-draft checks skipped: " + exc.code + " " + exc.message)
    checks_report = None
    if formulas is not None and checks_doc is not None:
        try:
            checks_report = run_checks(formulas, checks_doc, symbols_doc)
            write_json(work / "checks_report.json", checks_report)
            report["steps"].append(f"checks: {checks_report.get('count', 0)} check(s)")
        except EqError as exc:
            report["warnings"].append("numeric checks skipped: " + exc.code + " " + exc.message)
    derivation_report = None
    if formulas is not None:
        steps_doc = None
        derivation_path = work / "derivation.json"
        if derivation_path.is_file():
            try:
                steps_doc = load_json(derivation_path)
            except EqError as exc:
                report["warnings"].append("derivation.json unreadable: " + exc.message)
        if steps_doc is None and formulas.get("count", 0) > 0:
            try:
                drafted = draft_derivation(formulas, symbols_doc, input_root)
                if drafted.get("steps"):
                    steps_doc = drafted
                    write_json(derivation_path, steps_doc)
                    report["auto_drafted"].append("derivation.json")
                    report["steps"].append(f"auto-draft derivation.json ({len(drafted['steps'])} structural step(s))")
            except EqError as exc:
                report["warnings"].append("auto-draft derivation skipped: " + exc.code + " " + exc.message)
        try:
            derivation_report = run_derive(formulas, symbols_doc, steps_doc)
        except EqError as exc:
            report["warnings"].append("derivation skipped: " + exc.code + " " + exc.message)
            try:
                derivation_report = run_derive(formulas, symbols_doc, None)
            except EqError:
                derivation_report = None
        if derivation_report is not None:
            write_json(work / "derivation_report.json", derivation_report)
            report["steps"].append("derive")
    result = assemble(case_file, work, str(analysis_path) if analysis_path else None)
    write_json(out_path, result)
    report["steps"].append("assemble")
    check = None
    try:
        check = check_result(out_path, case_file)
    except EqError as exc:
        report["warnings"].append("check-result skipped: " + exc.code)
    report.update({"formula_source": chosen,
                   "formula_count": formulas.get("count", 0) if isinstance(formulas, dict) else 0,
                   "claims_audited": claims_audit.get("summary") if isinstance(claims_audit, dict) else None,
                   "result_path": out_path.as_posix(), "status": result.get("status"),
                   "status_reasons": result.get("status_reasons"),
                   "contract_check": result.get("contract_check"), "check_result": check})
    write_json(work / "run_report.json", report)
    return {"result": result, "result_path": out_path.as_posix(), "report": report}
