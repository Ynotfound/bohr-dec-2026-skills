#!/usr/bin/env python3
"""Command line entry for the search-coverage skill (standard library only, offline)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import cov_core as core

USAGE = """usage: coverage.py <command> [args]
commands:
  inspect <case.json>            detect structure, candidate fields and mapping problems
  run <case.json> <out_dir>      write report.json and summary.md into out_dir
  verify <case.json> <out_dir>   recompute from case.json and verify out_dir/report.json (and result.json if present)
  result <case.json> <out_dir> [result_path]  write a contract-shaped result.json from the report
  baseline <case.json>           print naive vs verified comparison
  demo <out_dir>                 run the bundled fictional asset and print the comparison
"""


def load_json(path):
    target = Path(path)
    if not target.is_file():
        raise core.InputError("input file not found: %s" % path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise core.InputError("input is not valid UTF-8 text: %s (%s)" % (path, exc))
    except OSError as exc:
        raise core.InputError("cannot read %s: %s" % (path, exc))
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise core.InputError("invalid JSON in %s at line %d column %d: %s" % (path, exc.lineno, exc.colno, exc.msg))


def write_text(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def emit_run(raw, out_dir):
    report = core.run_case(raw)
    out = Path(out_dir)
    write_text(out / "report.json", dump_json(report))
    write_text(out / "summary.md", core.render_summary(report))
    cov = report["coverage"]
    return report, {
        "ok": True,
        "case_id": report["case_id"],
        "out_dir": str(out),
        "report": str(out / "report.json"),
        "summary": str(out / "summary.md"),
        "eligible": cov["eligible"],
        "matched": cov["matched"],
        "coverage": cov["coverage"],
        "misses": len(report["misses"]),
        "warnings": len(report["diagnostics"]["warnings"]),
        "errors": len(report["diagnostics"]["errors"]),
        "stop": report["supplement"]["recommended_stop"]["decision"],
    }


def cmd_inspect(args):
    if len(args) != 1:
        raise core.InputError(USAGE)
    raw = load_json(args[0])
    info = core.inspect_case(raw)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    if len(args) != 2:
        raise core.InputError(USAGE)
    raw = load_json(args[0])
    _, brief = emit_run(raw, args[1])
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    if len(args) != 2:
        raise core.InputError(USAGE)
    raw = load_json(args[0])
    report_path = Path(args[1]) / "report.json"
    if not report_path.is_file():
        raise core.InputError("report.json not found in %s; run the run command first" % args[1])
    report = load_json(str(report_path))
    result = core.verify_report(raw, report)
    result_path = Path(args[1]) / "result.json"
    if result_path.is_file():
        try:
            stored = load_json(str(result_path))
        except core.InputError as exc:
            result["checks"].append({"name": "result_json_readable", "ok": False, "detail": str(exc)})
        else:
            result["checks"].extend(core.verify_result(raw, report, stored)["checks"])
        result["result_checked"] = True
        result["ok"] = all(item["ok"] for item in result["checks"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def cmd_result(args):
    if len(args) not in (2, 3):
        raise core.InputError(USAGE)
    raw = load_json(args[0])
    out = Path(args[1])
    report, _ = emit_run(raw, out)
    result = core.build_result(raw, report)
    target = Path(args[2]) if len(args) == 3 else out / "result.json"
    write_text(target, dump_json(result))
    contract = result.get("contract_fields_status") or {}
    brief = {
        "ok": True,
        "case_id": result["case_id"],
        "status": result["status"],
        "result": str(target),
        "report": str(out / "report.json"),
        "summary": str(out / "summary.md"),
        "eligible": report["coverage"]["eligible"],
        "matched": report["coverage"]["matched"],
        "coverage": report["coverage"]["coverage"],
        "misses": len(report["misses"]),
        "missing_contract_fields": contract.get("missing", []),
        "uncertainties": len(result["uncertainties"]),
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_baseline(args):
    if len(args) != 1:
        raise core.InputError(USAGE)
    raw = load_json(args[0])
    report = core.run_case(raw)
    brief = {
        "case_id": report["case_id"],
        "coverage": report["coverage"],
        "miss_category_counts": report["miss_category_counts"],
        "baseline": report["baseline"],
        "stop": report["supplement"]["recommended_stop"],
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args):
    if len(args) != 1:
        raise core.InputError(USAGE)
    asset = HERE.parent / "assets" / "demo_case.json"
    raw = load_json(str(asset))
    report, brief = emit_run(raw, args[0])
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    print("")
    print(core.render_summary(report))
    return 0


COMMANDS = {
    "inspect": cmd_inspect,
    "run": cmd_run,
    "verify": cmd_verify,
    "result": cmd_result,
    "baseline": cmd_baseline,
    "demo": cmd_demo,
}


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0 if argv else 2
    command = COMMANDS.get(argv[0])
    if command is None:
        sys.stderr.write("error: unknown command %r\n%s" % (argv[0], USAGE))
        return 2
    try:
        return command(argv[1:])
    except core.InputError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2
    except core.QueryError as exc:
        sys.stderr.write("error: query expression rejected: %s\n" % exc)
        return 2
    except OSError as exc:
        sys.stderr.write("error: file system problem: %s\n" % exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
