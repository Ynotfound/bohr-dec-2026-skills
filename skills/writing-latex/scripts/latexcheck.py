#!/usr/bin/env python3
"""latexcheck: offline LaTeX preflight, minimal repair, TeX log attribution and result.json emission.

Commands: inspect, check, repair, verify, log, plan, emit, compare, demo.
Exit codes: 0 ok, 1 blocking errors / failed verification, 2 bad input, 3 strict warning gate.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from latex_io import dump_json, load_json
from tex_build import build_plan, emit_result, run_compare
from tex_log import correlate_errors, parse_log
from tex_repair import repair_project, verify_repair
from tex_rules import normalize_spec
from tex_scan import audit_project

SKILL_ROOT = Path(__file__).resolve().parent.parent
ASSETS = SKILL_ROOT / "assets"
EXIT_OK, EXIT_FAIL, EXIT_INPUT, EXIT_STRICT = 0, 1, 2, 3


def _load_spec(path):
    if not path:
        return None
    try:
        return normalize_spec(load_json(path))
    except ValueError as exc:
        raise ValueError("spec: " + str(exc)) from None


def _read_text(path, what):
    p = Path(path)
    try:
        return p.read_text("utf-8")
    except FileNotFoundError:
        raise ValueError(what + " file not found: " + p.name) from None
    except UnicodeDecodeError:
        raise ValueError(what + " file is not UTF-8: " + p.name) from None


def _maybe_json(obj, path):
    if path:
        dump_json(path, obj)


def materialize_sample(dest):
    """Copy the bundled fictional project to dest and restore its .bib text asset as refs.bib."""
    dest = Path(dest)
    shutil.copytree(ASSETS / "sample_project", dest)
    (dest / "refs_bib.txt").rename(dest / "refs.bib")
    return dest


def report_lines(report):
    s = report["summary"]
    lines = ["main: %s" % report.get("main"),
             "gate: %s | errors: %d (auto-fixable %d, manual %d) | warnings: %d | info: %d | files: %d"
             % (s["gate"], s["counts"]["error"], s["fixable"], s["manual_errors"],
                s["counts"]["warning"], s["counts"]["info"], s["files_scanned"])]
    for i in report["issues"]:
        tag = " [auto-fixable]" if i["fixable"] else ""
        lines.append("%s %-7s %-28s %s:%s%s" % (i["id"], i["severity"], i["code"], i["file"], i["line"], tag))
        lines.append("    " + i["message"])
    return lines


def cmd_inspect(args):
    report = audit_project(args.project, main=args.main, spec=_load_spec(args.spec))
    _maybe_json(report, args.json)
    print("\n".join(report_lines(report)))
    return EXIT_OK


def cmd_check(args):
    report = audit_project(args.project, main=args.main, spec=_load_spec(args.spec))
    _maybe_json(report, args.json)
    print("\n".join(report_lines(report)))
    gate = report["summary"]["gate"]
    if gate == "blocked":
        return EXIT_FAIL
    if args.fail_on == "warning" and report["summary"]["counts"]["warning"]:
        return EXIT_STRICT
    return EXIT_OK


def cmd_repair(args):
    spec = _load_spec(args.spec)
    res = repair_project(args.project, main=args.main, spec=spec, out_dir=args.out)
    pre, post = res["pre"]["summary"], res["post"]["summary"]
    print("main: %s" % res["main"])
    print("before: gate %s | errors %d | fixable %d" % (pre["gate"], pre["counts"]["error"], pre["fixable"]))
    print("after:  gate %s | errors %d | fixable %d | manual %d"
          % (post["gate"], post["counts"]["error"], post["fixable"], post["manual_errors"]))
    for c in res["changes"]:
        txt = c["after"][0] if c["after"] else ("(removed) " + (c["before"][0] if c["before"] else ""))
        print("%s %-24s %s:%s  %s" % (c["id"], c["rule"], c["file"], c["line"], txt))
    for u in res["unapplied"]:
        print("UNAPPLIED %s %s %s:%s (%s)" % (u["issue"], u["rule"], u["file"], u["line"], u["reason"]))
    payload = {"pre": res["pre"], "post": res["post"], "changes": res["changes"],
               "unapplied": res["unapplied"], "manifest": res["manifest"]}
    ok = post["fixable"] == 0
    if args.verify:
        ver = verify_repair(args.out, spec=spec)
        payload["verification"] = ver
        print("verify: ok=%s checks=%s" % (ver["ok"], ", ".join("%s=%s" % (k, v) for k, v in sorted(ver["checks"].items()))))
        for e in ver["errors"]:
            print("  verify-error: " + e)
        ok = ok and ver["ok"]
    _maybe_json(payload, args.json)
    return EXIT_OK if ok else EXIT_FAIL


def cmd_verify(args):
    ver = verify_repair(args.out, spec=_load_spec(args.spec))
    print("verify: ok=%s" % ver["ok"])
    for k, v in sorted(ver["checks"].items()):
        print("  %-22s %s" % (k, v))
    for e in ver["errors"]:
        print("  error: " + e)
    _maybe_json(ver, args.json)
    return EXIT_OK if ver["ok"] else EXIT_FAIL


def cmd_log(args):
    spec = _load_spec(args.spec)
    files = None
    base = None
    if args.project:
        rep = audit_project(args.project, main=args.main, spec=spec)
        files = rep["project_files"]
        base = args.project
    report = parse_log(_read_text(args.log, "log"), files)
    if base:
        correlate_errors(report, base)
    if args.json:
        dump_json(args.json, report)
    c = report["counts"]
    print("log: errors %d (root causes %d, cascades %d) | warnings %d | rerun suggested %s | bibliography step suggested %s"
          % (c["errors"], c["root_errors"], c["cascades"], c["warnings"], report["rerun_suggested"], report["bibtex_suggested"]))
    for e in report["errors"]:
        loc = "%s:%s" % (e["file"], e["line"]) if e["file"] else "?"
        extra = " (cascade of %s)" % e["cascade_of"] if e["cascade"] else ""
        print("%s %-10s %s%s" % (e["id"], loc, e["message"], extra))
        if e.get("source_line"):
            print("    source: " + e["source_line"])
        if e.get("line_verified") is False:
            print("    note: line number not verified against the project file")
    for w in report["warnings"]:
        print("%s %-14s %-20s %s" % (w["id"], w["code"], w["key"] or "", w["message"]))
    if args.fail_on_errors and c["root_errors"]:
        return EXIT_FAIL
    return EXIT_OK


def cmd_plan(args):
    plan = build_plan(args.project, main=args.main, spec=_load_spec(args.spec))
    _maybe_json(plan, args.json)
    print("main: %s | engine: %s (%s) | bibliography: %s (%s)"
          % (plan["main"], plan["engine"], plan["engine_source"], plan["bib_backend"], plan["bib_source"]))
    for st in plan["steps"]:
        rep = " x%d" % st["repeat"] if st.get("repeat") else ""
        print("%d. %-18s %s %s%s" % (st["order"], st["name"], st["tool"], " ".join(st["args"]), rep))
        print("    " + st["purpose"])
    alt = plan["latexmk_alternative"]
    print("latexmk alternative: %s %s" % (alt["tool"], " ".join(alt["args"])))
    print("expected outputs: " + ", ".join(plan["expected_outputs"]))
    return EXIT_OK


def cmd_emit(args):
    case = load_json(args.case)
    spec = _load_spec(args.spec)
    fields = load_json(args.fields) if args.fields else None
    if fields is not None and not isinstance(fields, dict):
        raise ValueError("fields file must contain a JSON object mapping field names to values")
    audit = plan = log_report = repair = verify = None
    base_for_extra = None
    project_files = None
    if args.repair_out:
        out = Path(args.repair_out)
        changes_doc = load_json(out / "changes.json")
        manifest = load_json(out / "manifest.json")
        repaired = out / "repaired"
        if not repaired.is_dir():
            raise ValueError("repair output has no repaired/ directory: " + out.name)
        audit = audit_project(str(repaired), main=args.main or manifest.get("main"),
                              spec=spec or changes_doc.get("spec"))
        verify = verify_repair(str(out), spec=spec)
        repair = {"main": manifest.get("main"), "changes": changes_doc.get("changes"),
                  "unapplied": changes_doc.get("unapplied"), "manifest": manifest, "pre": None, "post": audit}
        project_files = audit["project_files"]
        base_for_extra = str(repaired)
    elif args.project:
        audit = audit_project(args.project, main=args.main, spec=spec)
        project_files = audit["project_files"]
        base_for_extra = args.project
    if args.plan:
        plan = load_json(args.plan)
    elif base_for_extra:
        plan = build_plan(base_for_extra, main=(audit or {}).get("main"), spec=spec)
    if args.log:
        log_report = parse_log(_read_text(args.log, "log"), project_files)
        if base_for_extra:
            correlate_errors(log_report, base_for_extra)
    result = emit_result(case, audit=audit, plan=plan, log_report=log_report, repair=repair,
                         verify=verify, fields=fields, out_path=args.out)
    fill = result["contract_fill"]
    print("result: status %s | contract %d/%d fields filled | written %s"
          % (result["status"], fill["filled"], fill["total"], Path(args.out).name))
    for name in fill["missing"]:
        print("  unfilled field: " + name)
    for w in result["contract_warnings"]:
        print("  warning: " + w)
    return EXIT_OK


def cmd_compare(args):
    spec = _load_spec(args.spec)
    log_text = _read_text(args.log, "log") if args.log else None
    cmp_ = run_compare(args.project, main=args.main, spec=spec, log_text=log_text)
    _maybe_json(cmp_, args.json)
    n, f = cmp_["naive_static"], cmp_["full_static"]
    print("main: %s" % cmp_["main"])
    print("static naive: %d error(s), %d located, codes: %s"
          % (n["static_error_count"], n["located_error_count"], ",".join(n["codes"]) or "-"))
    print("static full : %d error(s), %d located, %d fixable, %d warning(s), codes: %s"
          % (f["static_error_count"], f["located_error_count"], f["fixable_count"], f["warning_count"],
             ",".join(f["codes"]) or "-"))
    if cmp_.get("log"):
        nl, fl, dl = cmp_["log"]["naive"], cmp_["log"]["full"], cmp_["log"]["delta"]
        print("log naive   : %d error(s), %d root, %d cascade(s), %d warning(s), %d located"
              % (nl["errors"], nl["root_errors"], nl["cascades"], nl["warnings"], nl["located_errors"]))
        print("log full    : %d error(s), %d root, %d cascade(s), %d warning(s), %d located (%d source-verified)"
              % (fl["errors"], fl["root_errors"], fl["cascades"], fl["warnings"], fl["located_errors"],
                 fl["source_verified_errors"]))
        print("log delta   : +%d errors, +%d root causes, +%d cascades, +%d warnings, +%d located"
              % (dl["errors_found"], dl["root_causes"], dl["cascades_separated"], dl["warnings_found"], dl["located_errors"]))
    return EXIT_OK


def cmd_demo(args):
    workdir = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="writing-latex-demo-"))
    out = workdir / "output"
    spec = normalize_spec(load_json(ASSETS / "spec.json"))
    log_text = _read_text(ASSETS / "sample_log.txt", "log")
    with tempfile.TemporaryDirectory(prefix="writing-latex-sample-") as scratch:
        sample = materialize_sample(Path(scratch) / "sample_project")
        pre = audit_project(str(sample), spec=spec)
        res = repair_project(str(sample), spec=spec, out_dir=str(out))
        ver = verify_repair(str(out), spec=spec)
        plan = build_plan(str(sample), spec=spec)
        dump_json(out / "plan.json", plan)
        lr = parse_log(log_text, pre["project_files"])
        correlate_errors(lr, str(sample))
        cmp_ = run_compare(str(sample), spec=spec, log_text=log_text)
    case = {"case_id": "synthetic-sample-demo",
            "output_contract": {"fixed_project_dir": "path to the repaired project directory",
                                "change_log": "list of applied changes",
                                "verification_report": "object describing repair verification",
                                "build_plan": "object with engine, bibliography backend and pass sequence",
                                "log_findings": "object with parsed compiler log errors and warnings",
                                "result_json": "this result file"}}
    result = emit_result(case, audit=res["post"], plan=plan, log_report=lr, repair=res, verify=ver,
                         out_path=str(out / "result.json"))
    print("demo (fictional synthetic sample; numbers are self-test measurements, not official scores)")
    print("static  : pre errors %d (fixable %d) -> post errors %d (fixable %d, manual %d)"
          % (pre["summary"]["counts"]["error"], pre["summary"]["fixable"],
             res["post"]["summary"]["counts"]["error"], res["post"]["summary"]["fixable"],
             res["post"]["summary"]["manual_errors"]))
    print("changes : %d applied, %d unapplied" % (len(res["changes"]), len(res["unapplied"])))
    print("verify  : ok=%s checks=%s"
          % (ver["ok"], ", ".join("%s=%s" % (k, v) for k, v in sorted(ver["checks"].items()))))
    print("log     : errors %d (root %d, cascades %d), located %d, warnings %d; naive baseline found %d error, 0 located"
          % (lr["counts"]["errors"], lr["counts"]["root_errors"], lr["counts"]["cascades"],
             cmp_["log"]["full"]["located_errors"], lr["counts"]["warnings"], cmp_["log"]["naive"]["errors"]))
    print("static baseline: naive %d vs full %d errors (%d located), files scanned %d vs 1"
          % (cmp_["naive_static"]["static_error_count"], cmp_["full_static"]["static_error_count"],
             cmp_["full_static"]["located_error_count"], cmp_["full_static"]["files_scanned"]))
    print("result  : status %s | contract %d/%d fields filled | artifacts: %s"
          % (result["status"], result["contract_fill"]["filled"], result["contract_fill"]["total"],
             ", ".join(result["target_artifacts"])))
    return EXIT_OK if ver["ok"] else EXIT_FAIL


def build_parser():
    p = argparse.ArgumentParser(prog="latexcheck",
                                description="Offline LaTeX preflight, repair, log attribution and result emission.")
    sub = p.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("inspect", help="full audit report as text")
    sp.add_argument("--project", required=True)
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_inspect)
    sp = sub.add_parser("check", help="audit; exit 1 when blocking errors remain, 3 with --fail-on warning")
    sp.add_argument("--project", required=True)
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--json")
    sp.add_argument("--fail-on", choices=["error", "warning"], default="error")
    sp.set_defaults(func=cmd_check)
    sp = sub.add_parser("repair", help="write repaired/ with changes.json, manifest.json, report.json")
    sp.add_argument("--project", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--json")
    sp.add_argument("--verify", action="store_true")
    sp.set_defaults(func=cmd_repair)
    sp = sub.add_parser("verify", help="re-verify a repair output directory")
    sp.add_argument("--out", required=True)
    sp.add_argument("--spec")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_verify)
    sp = sub.add_parser("log", help="parse a TeX log into errors, cascades and warnings")
    sp.add_argument("--log", required=True)
    sp.add_argument("--project")
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--json")
    sp.add_argument("--fail-on-errors", action="store_true")
    sp.set_defaults(func=cmd_log)
    sp = sub.add_parser("plan", help="print engine, bibliography backend and pass sequence")
    sp.add_argument("--project", required=True)
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_plan)
    sp = sub.add_parser("emit", help="build result.json honouring an arbitrary output_contract")
    sp.add_argument("--case", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--project")
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--repair-out")
    sp.add_argument("--plan")
    sp.add_argument("--log")
    sp.add_argument("--fields")
    sp.set_defaults(func=cmd_emit)
    sp = sub.add_parser("compare", help="measure naive baseline vs full pipeline")
    sp.add_argument("--project", required=True)
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--log")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_compare)
    sp = sub.add_parser("demo", help="run the bundled fictional sample end-to-end")
    sp.add_argument("--workdir")
    sp.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ValueError as exc:
        print("error: " + str(exc), file=sys.stderr)
        return EXIT_INPUT
    except OSError as exc:
        name = (" (" + Path(str(exc.filename)).name + ")") if exc.filename else ""
        print("error: " + (exc.strerror or str(exc)) + name, file=sys.stderr)
        return EXIT_INPUT


if __name__ == "__main__":
    sys.exit(main())
