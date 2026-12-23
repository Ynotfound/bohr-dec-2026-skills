"""Case inspection, result assembly, self-check and verification."""
from __future__ import annotations

import csv
import re
from pathlib import Path

from eq_core import (TOOL, VERSION, STATUSES, EqError, canon, load_json, local, parse_xml, read_text,
                     sha256_file, sha256_text, write_json)
from eq_derive import run_derive
from eq_eval import run_checks
from eq_mathml import extract_formulas
from eq_symbols import check_symbols

ASSETS = Path(__file__).resolve().parents[1] / "assets"
DATA_EXT = (".csv", ".tsv")
META_KEYS = {"description", "notes", "instructions", "note", "comment", "version", "type", "title"}
CANDIDATE_KEYS = ("fields", "required_fields", "required", "result_fields", "output_fields", "schema", "properties")
DEFAULT_LIMITATIONS = [
    "Numeric checking uses only Presentation MathML; matrices, piecewise tables, limit operators and content MathML stay structure-only.",
    "PDF and image text layers are not parsed by these stdlib scripts; use the environment PDF/OCR tools and record uncertainty.",
]
FIELD_ALIASES = {"formulas": "equations", "formula_table": "equations", "formula_list": "equations",
                 "variables": "symbols", "variable_table": "symbols", "symbol_definitions": "symbols",
                 "symbols_table": "symbols", "numeric_checks": "checks", "substitution_checks": "checks",
                 "derivations": "derivation", "derivation_report": "derivation", "steps": "derivation_steps",
                 "dependencies": "formula_dependencies"}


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
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
            elif isinstance(item, dict):
                for key in ("name", "field", "key", "id"):
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        names.append(value.strip())
                        break
    elif isinstance(obj, dict):
        names = [k.strip() for k in obj if isinstance(k, str) and k.strip()]
    return names


def contract_fields(case):
    if not isinstance(case, dict):
        return [], "case_not_object"
    contract = None
    origin = None
    for key in ("output_contract", "outputContract", "contract", "result_schema", "required_fields"):
        if key in case and case[key] is not None:
            contract, origin = case[key], key
            break
    if contract is None:
        return [], "not_declared"
    if isinstance(contract, list):
        return _dedupe(_names_from(contract)), origin
    if isinstance(contract, dict):
        for key in CANDIDATE_KEYS:
            if key in contract:
                return _dedupe(_names_from(contract[key])), f"{origin}.{key}"
        return _dedupe([k for k in contract if k not in META_KEYS]), f"{origin} (keys)"
    return [], "unrecognized_contract_shape"


def case_id_of(case):
    if isinstance(case, dict):
        for key in ("case_id", "caseId", "caseID", "id"):
            value = case.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip(), key
        for nest in ("case", "input", "meta"):
            inner = case.get(nest)
            if isinstance(inner, dict):
                for key in ("case_id", "caseId", "caseID", "id"):
                    value = inner.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip(), f"{nest}.{key}"
    return None, None


def _slim_equations(formulas):
    out = []
    for eq in formulas.get("equations", []):
        out.append({"index": eq.get("index"), "source_id": eq.get("source_id"), "label": eq.get("label"),
                    "latex": eq.get("latex"), "linear": eq.get("linear"), "symbols": eq.get("symbols", []),
                    "eval_ready": eq.get("eval_ready"), "diagnostics": eq.get("diagnostics", []),
                    "digest": eq.get("digest")})
    return out


def _auto_evidence(equations, symbols_doc, symbol_report, checks_report, derivation=None):
    items = []
    for eq in equations:
        items.append({"kind": "formula", "source_id": eq["source_id"], "label": eq.get("label"),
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
    return items


def _auto_uncertainty(inspection, formulas, symbol_report, checks_report, derivation=None):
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
    return _dedupe(notes)


def _auto_change_log(formulas, symbols_doc, symbol_report, checks_doc, checks_report, derivation=None):
    steps = []
    if formulas is not None:
        steps.append({"step": "extract", "detail": f"{formulas.get('count', 0)} formula(s) from {formulas.get('source', {}).get('file')}"})
    if symbols_doc is not None:
        steps.append({"step": "symbols", "detail": f"{len(symbols_doc.get('symbols', []))} table entries checked"})
    if checks_doc is not None:
        steps.append({"step": "substitute", "detail": f"{len(checks_doc.get('checks', [])) if isinstance(checks_doc.get('checks'), list) else 0} numeric checks run"})
    if isinstance(derivation, dict):
        counts = derivation.get("counts") or {}
        steps_info = derivation.get("steps") or {}
        steps.append({"step": "derive", "detail": f"dependency graph {counts.get('edge_count', 0)} edge(s), {counts.get('cycle_count', 0)} cycle(s); {steps_info.get('count', 0)} derivation step(s) checked"})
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
                derived = "partial"
                reasons.append(f"{step_counts['error']} derivation step error(s) found; see derivation_report")
            if (derivation_report.get("graph") or {}).get("cycles"):
                reasons.append("formula dependency graph contains a cycle; topological order is incomplete")
    else:
        derived = "insufficient_evidence"
        reasons.append("no MathML formulas were extracted from the materials")
        if symbol_report and symbol_report.get("table_count"):
            derived = "partial"
            reasons.append("explicit symbol definitions were checked without parsed formulas")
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
    if isinstance(derivation_report, dict):
        auto["derivation"] = derivation_report
        auto["derivation_report"] = derivation_report
        auto["derivation_steps"] = (derivation_report.get("steps") or {}).get("steps") or []
        auto["formula_dependencies"] = (derivation_report.get("graph") or {}).get("nodes") or []
    if inspection_slim is not None:
        auto["inspection"] = inspection_slim
    auto.update({"status": status, "case_id": cid, "summary": summary, "sources": sources})
    fields_override = analysis.get("fields") if isinstance(analysis.get("fields"), dict) else {}
    result = {"case_id": cid}
    if isinstance(case, dict):
        result["task"] = case.get("title") or case.get("title_zh") or ""
    result["status"] = status
    result["status_reasons"] = status_reasons
    result["summary"] = summary
    auto_ev = analysis.get("evidence") if isinstance(analysis.get("evidence"), list) else _auto_evidence(equations, symbols_doc, symbol_report, checks_report, derivation_report)
    auto_unc = analysis.get("uncertainty") if isinstance(analysis.get("uncertainty"), list) else _auto_uncertainty(inspection, formulas, symbol_report, checks_report, derivation_report)
    auto_lim = analysis.get("limitations") if isinstance(analysis.get("limitations"), list) else list(DEFAULT_LIMITATIONS)
    auto_log = analysis.get("change_log") if isinstance(analysis.get("change_log"), list) else _auto_change_log(formulas, symbols_doc, symbol_report, checks_doc, checks_report, derivation_report)
    auto.update({"evidence": auto_ev, "uncertainty": auto_unc, "limitations": auto_lim, "change_log": auto_log})
    provided = []
    missing = []
    for name in required:
        auto_name = FIELD_ALIASES.get(name, name)
        if name in fields_override:
            result[name] = fields_override[name]
            provided.append(name)
        elif auto_name in auto and auto[auto_name] is not None:
            result[name] = auto[auto_name]
            provided.append(name)
        elif name in analysis and name not in ("fields",):
            result[name] = analysis[name]
            provided.append(name)
        elif auto_name in analysis and auto_name not in ("fields",):
            result[name] = analysis[auto_name]
            provided.append(name)
        else:
            result[name] = None
            missing.append(name)
    for key, value in fields_override.items():
        if key not in result:
            result[key] = value
    result["analysis"] = {"equations": equations, "symbol_report": symbol_report,
                          "checks_report": checks_report, "derivation": derivation_report,
                          "inspection": inspection_slim}
    result["evidence"] = auto_ev
    result["uncertainty"] = auto_unc
    result["limitations"] = auto_lim
    result["sources"] = sources
    result["change_log"] = auto_log
    result["contract_check"] = {"contract_source": contract_source, "required_fields": required, "provided_fields": provided,
                                "missing_fields": missing, "case_id_source": cid_source, "case_id_found": cid is not None}
    digest_payload = {"status": status, "equations": equations, "symbol_report": symbol_report,
                      "checks_report": checks_report, "derivation": derivation_report,
                      "inspection": inspection_slim}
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
