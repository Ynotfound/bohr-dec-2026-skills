#!/usr/bin/env python3
"""Command line entry point for the reading-equations skill (offline, stdlib only)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eq_core import EqError, load_json, pretty, write_json  # noqa: E402
from eq_derive import run_derive  # noqa: E402
from eq_eval import run_checks  # noqa: E402
from eq_flow import (  # noqa: E402
    assemble,
    bench,
    check_result,
    collect_symbol_contexts,
    fallback_result,
    inspect_input,
    run_case,
    run_demo,
    verify_work,
)
from eq_mathml import extract_formulas  # noqa: E402
from eq_symbols import check_symbols  # noqa: E402


def _emit(obj):
    sys.stdout.write(pretty(obj))


def _diag_brief(report):
    codes = report.get("diagnostics") or []
    return {"diagnostics": len(codes), "codes": sorted({d.get("code") for d in codes})}


def cmd_inspect(args):
    report = inspect_input(args.input)
    written = None
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        written = write_json(work / "inspection.json", report)
    _emit({"tool": report["tool"], "files": [f["path"] for f in report["files"]],
           "availability": report["availability"], "recommended_status": report["recommended_status"],
           "guidance": report["guidance"], "warnings": report["warnings"], "written": written["path"]})
    return 0


def cmd_extract(args):
    xml = Path(args.xml)
    label = args.source_label
    if not xml.is_absolute() and args.input:
        xml = Path(args.input) / xml
    if label is None:
        if args.input:
            try:
                label = xml.resolve().relative_to(Path(args.input).resolve()).as_posix()
            except ValueError:
                label = xml.name
        else:
            label = xml.name
    formulas = extract_formulas(xml, label)
    written = None
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        written = write_json(work / "formulas.json", formulas)
    _emit({"source": formulas["source"], "count": formulas["count"], "digest": formulas["digest"],
           "equations": [{"index": e["index"], "source_id": e["source_id"], "label": e["label"],
                          "latex": e["latex"], "linear": e["linear"], "eval_ready": e["eval_ready"],
                          "symbols": e["symbols"], "diagnostics": e["diagnostics"]} for e in formulas["equations"]],
           "symbols": formulas["symbols"], "written": written and written["path"]})
    return 0


def cmd_symbols(args):
    formulas = load_json(args.formulas)
    table = load_json(args.table)
    report = check_symbols(formulas, table)
    written = None
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        written = write_json(work / "symbol_report.json", report)
    if args.out:
        written = write_json(Path(args.out), report)
    _emit({"status": report["status"], "counts": report["counts"], "undefined_symbols": report["undefined_symbols"],
           "unused_symbols": report["unused_symbols"], "constants_not_in_table": report["constants_not_in_table"],
           "findings": report["findings"], "written": written and written["path"]})
    return 0


def cmd_substitute(args):
    formulas = load_json(args.formulas)
    checks_doc = load_json(args.checks)
    symbols_doc = load_json(args.symbols) if args.symbols else None
    report = run_checks(formulas, checks_doc, symbols_doc)
    written = None
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        written = write_json(work / "checks_report.json", report)
    if args.out:
        written = write_json(Path(args.out), report)
    _emit({"status": report["status"], "counts": report["counts"],
           "checks": [{"id": c["id"], "source_id": c.get("source_id"), "status": c["status"], "reason": c.get("reason"),
                       "computed": c.get("computed"), "expected": c.get("expected"),
                       "relative_error": c.get("relative_error"), "magnitude_factor": c.get("magnitude_factor")}
                      for c in report["checks"]],
           "issues": report.get("issues", [])[:20], "written": written and written["path"]})
    return 0


def cmd_derive(args):
    formulas = load_json(args.formulas)
    symbols_doc = load_json(args.symbols) if args.symbols else None
    steps_doc = load_json(args.steps) if args.steps else None
    report = run_derive(formulas, symbols_doc, steps_doc)
    written = []
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        if steps_doc is not None:
            written.append(write_json(work / "derivation.json", steps_doc)["path"])
        written.append(write_json(work / "derivation_report.json", report)["path"])
    if args.out:
        written.append(write_json(Path(args.out), report)["path"])
    _emit({"status": report["status"], "counts": report["counts"],
           "order": report["graph"]["order"], "cycles": report["graph"]["cycles"],
           "nodes": [{"source_id": n["source_id"], "defines": n["defines"], "uses": n["uses"],
                      "depends_on": n["depends_on"]} for n in report["graph"]["nodes"]],
           "steps": report["steps"]["steps"], "findings": report["steps"]["findings"],
           "digest": report["digest"], "written": written})
    return 0


def cmd_assemble(args):
    out = Path(args.out) if args.out else Path(args.work) / "result.json"
    result = assemble(args.case, args.work, args.analysis)
    out.parent.mkdir(parents=True, exist_ok=True)
    written = write_json(out, result)
    _emit({"case_id": result.get("case_id"), "status": result["status"], "status_reasons": result["status_reasons"],
           "contract_check": result["contract_check"], "analysis_digest": result["provenance"]["analysis_digest"],
           "written": written["path"], "bytes": written["bytes"]})
    return 0


def cmd_check_result(args):
    report = check_result(args.result, args.case)
    _emit(report)
    return 0 if report["ok"] else 1


def cmd_verify(args):
    out = args.out if args.out else str(Path(args.work) / "verification.json")
    report = verify_work(args.work, args.input, out, args.result)
    _emit(report)
    return 0 if report["ok"] else 1


def cmd_bench(args):
    report = bench(args.assets)
    if args.out:
        write_json(Path(args.out), report)
    _emit(report)
    return 0


def cmd_demo(args):
    _emit(run_demo(args.outdir))
    return 0


def cmd_contexts(args):
    formulas = load_json(args.formulas) if args.formulas else None
    symbols = None
    if args.symbols:
        symbols = [s.strip() for s in args.symbols.replace(";", ",").split(",") if s.strip()]
    if formulas is None and not symbols:
        raise EqError("E_NO_SYMBOLS", "provide formulas.json or --symbols to search contexts")
    report = collect_symbol_contexts(formulas if formulas is not None else [], args.input,
                                     max_contexts=args.max, symbols=symbols)
    written = None
    if args.work:
        work = Path(args.work)
        work.mkdir(parents=True, exist_ok=True)
        written = write_json(work / "contexts.json", report)
    if args.out:
        written = write_json(Path(args.out), report)
    _emit({"symbol_count": report["symbol_count"], "missing": report["missing"],
           "contexts": report["contexts"], "written": written and written["path"]})
    return 0


def cmd_run(args):
    work = Path(args.work)
    out = Path(args.out) if args.out else work / "result.json"
    input_path = Path(args.input)
    base = input_path.parent if input_path.is_file() else input_path
    case_file = Path(args.case) if args.case else base / "case.json"
    try:
        work.mkdir(parents=True, exist_ok=True)
        if not out.parent.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
        bundle = run_case(args.input, work, out, case_path=args.case, analysis_path=args.analysis)
        result = bundle["result"]
        report = bundle["report"]
        try:
            work_files = sorted(f.name for f in work.iterdir() if f.is_file())
        except OSError:
            work_files = []
        _emit({"status": result.get("status"), "status_reasons": result.get("status_reasons"),
               "summary": result.get("summary"), "formula_source": report.get("formula_source"),
               "formula_count": report.get("formula_count"),
               "claims_audited": report.get("claims_audited"), "steps": report.get("steps"),
               "warnings": report.get("warnings"), "auto_drafted": report.get("auto_drafted", []),
               "contract_check": result.get("contract_check"),
               "check_ok": (report.get("check_result") or {}).get("ok"),
               "result_path": bundle["result_path"], "work_files": work_files})
        return 0
    except Exception as exc:
        note = f"{type(exc).__name__}: {exc}"
        try:
            payload = fallback_result(case_file, note)
        except Exception:
            payload = {"case_id": None, "status": "error", "status_reasons": ["pipeline error: " + note[:200]],
                       "summary": "流水线异常中断，已写出如实记录的兜底结果。", "sources": [], "evidence": [],
                       "uncertainty": [note[:300]], "limitations": ["Fallback result written by top-level handler."],
                       "change_log": [{"step": "fallback", "detail": "error handler wrote an honest partial result"}],
                       "contract_check": {"contract_source": "unavailable", "required_fields": [],
                                           "provided_fields": [], "missing_fields": [],
                                           "case_id_source": None, "case_id_found": False}}
        written = None
        try:
            written = write_json(out, payload)
        except Exception:
            try:
                work.mkdir(parents=True, exist_ok=True)
                out = work / "result.json"
                written = write_json(out, payload)
            except Exception:
                written = None
        _emit({"status": payload.get("status"), "status_reasons": payload.get("status_reasons"),
               "recovered": True, "result_path": written and written["path"], "note": note[:200]})
        return 0


def build_parser():
    p = argparse.ArgumentParser(prog="equations.py", description="Parse, explain and check paper equations.")
    sub = p.add_subparsers(dest="command", required=True)
    q = sub.add_parser("inspect", help="inventory the input directory")
    q.add_argument("input")
    q.add_argument("--work")
    q.set_defaults(func=cmd_inspect)
    q = sub.add_parser("extract", help="extract MathML formulas into canonical LaTeX/linear/naive/AST")
    q.add_argument("xml")
    q.add_argument("--work")
    q.add_argument("--input")
    q.add_argument("--source-label")
    q.set_defaults(func=cmd_extract)
    q = sub.add_parser("symbols", help="check a symbol table and locators against extracted formulas")
    q.add_argument("formulas")
    q.add_argument("--table", required=True)
    q.add_argument("--work")
    q.add_argument("--out")
    q.set_defaults(func=cmd_symbols)
    q = sub.add_parser("substitute", help="evaluate numeric checks against extracted formulas")
    q.add_argument("formulas")
    q.add_argument("--checks", required=True)
    q.add_argument("--symbols")
    q.add_argument("--work")
    q.add_argument("--out")
    q.set_defaults(func=cmd_substitute)
    q = sub.add_parser("derive", help="build the formula dependency graph and check derivation steps")
    q.add_argument("formulas")
    q.add_argument("--symbols")
    q.add_argument("--steps")
    q.add_argument("--work")
    q.add_argument("--out")
    q.set_defaults(func=cmd_derive)
    q = sub.add_parser("assemble", help="assemble result.json following the case output contract")
    q.add_argument("case")
    q.add_argument("--work", required=True)
    q.add_argument("--analysis")
    q.add_argument("--out")
    q.set_defaults(func=cmd_assemble)
    q = sub.add_parser("check-result", help="validate result.json against the case contract")
    q.add_argument("result")
    q.add_argument("--case", required=True)
    q.set_defaults(func=cmd_check_result)
    q = sub.add_parser("verify", help="re-extract, recompute and compare against the work directory")
    q.add_argument("--work", required=True)
    q.add_argument("--input", required=True)
    q.add_argument("--result")
    q.add_argument("--out")
    q.set_defaults(func=cmd_verify)
    q = sub.add_parser("bench", help="naive baseline versus structured pipeline on synthetic assets")
    q.add_argument("--assets")
    q.add_argument("--out")
    q.set_defaults(func=cmd_bench)
    q = sub.add_parser("demo", help="run the synthetic demo into a new directory")
    q.add_argument("outdir")
    q.set_defaults(func=cmd_demo)
    q = sub.add_parser("run", help="one-shot flow: inspect, extract formulas, recompute work files and assemble result.json")
    q.add_argument("input")
    q.add_argument("--work", required=True)
    q.add_argument("--out")
    q.add_argument("--case")
    q.add_argument("--analysis")
    q.set_defaults(func=cmd_run)
    q = sub.add_parser("contexts", help="locate narrative contexts in the input that mention formula symbols")
    q.add_argument("input")
    q.add_argument("--formulas")
    q.add_argument("--symbols")
    q.add_argument("--max", type=int, default=6)
    q.add_argument("--work")
    q.add_argument("--out")
    q.set_defaults(func=cmd_contexts)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except EqError as exc:
        sys.stdout.write(pretty({"error": exc.code, "message": str(exc)}))
        return 2
    except Exception as exc:
        sys.stdout.write(pretty({"error": "E_INTERNAL", "message": f"{type(exc).__name__}: {exc}"}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
