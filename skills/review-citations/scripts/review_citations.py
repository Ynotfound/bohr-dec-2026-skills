#!/usr/bin/env python3
"""review-citations: offline, deterministic citation and claim checker CLI.

Commands:
  inspect  <case.json|dir> [--task task.md] [--with-dir DIR]... [--json]
  run      <case.json|dir> --out OUTDIR [--task task.md] [--with-dir DIR]...
           [--extra extra.json] [--suppress R1,R2] [--draft] [--fresh]
  verify   <result.json> <case.json|dir> [--task task.md] [--with-dir DIR]...
  compare  <case.json|dir> --labels labels.json --out OUTDIR [--task task.md] [--with-dir DIR]...
  demo     <outdir> [--force]
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from rc_io import Harvester, InputError, segment_document
import rc_audit
from rc_contract import verify_result


def _resolve_inputs(case_arg, task_arg, with_dirs):
    with_dirs = list(with_dirs or [])
    case_path = case_arg
    task_path = task_arg
    if case_arg and os.path.isdir(case_arg):
        d = case_arg
        cj = os.path.join(d, "case.json")
        case_path = cj if os.path.isfile(cj) else None
        if task_path is None and os.path.isfile(os.path.join(d, "task.md")):
            task_path = os.path.join(d, "task.md")
        if d not in with_dirs:
            with_dirs = [d] + with_dirs
    if case_path is not None and not os.path.isfile(case_path):
        raise InputError(f"case file not found: {os.path.basename(str(case_path))}")
    if case_path is not None and task_path is None:
        sib = os.path.join(os.path.dirname(os.path.abspath(case_path)), "task.md")
        if os.path.isfile(sib):
            task_path = sib
    if task_path is not None and not os.path.isfile(task_path):
        raise InputError(f"task file not found: {os.path.basename(str(task_path))}")
    if case_path is None and task_path is None and not with_dirs:
        raise InputError("no input given: provide a case.json file, an input directory, or --with-dir")
    return case_path, task_path, with_dirs


def _harvest(case_path, task_path, with_dirs):
    if case_path is None:
        h = Harvester(case_obj={}, task_path=task_path, with_dirs=with_dirs)
    else:
        h = Harvester(case_path=case_path, task_path=task_path, with_dirs=with_dirs)
    return h.harvest()


def _print_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_inspect(args):
    case_path, task_path, with_dirs = _resolve_inputs(args.case, args.task, args.with_dir)
    bundle = _harvest(case_path, task_path, with_dirs)
    docs = []
    for d in bundle["docs"]:
        head = d["text"].strip().replace("\r", "").split("\n")[0][:100]
        docs.append({"name": d["name"], "role": d["role"], "chars": len(d["text"]),
                     "origin": d.get("origin"), "encoding": d.get("encoding"),
                     "first_line": head})
    info = {
        "case_id": bundle.get("case_id"),
        "task_title": bundle.get("task_title"),
        "task_chars": len(bundle.get("task_text") or ""),
        "documents": docs,
        "references_structured": len(bundle.get("references") or []),
        "refs_raw_texts": len(bundle.get("refs_raw_texts") or []),
        "sources": len(bundle.get("sources") or []),
        "sources_with_text": sum(1 for s in bundle.get("sources") or [] if (s.get("text") or "").strip()),
        "claims_input": len(bundle.get("claims_input") or []),
        "rubric_requested_facets": bundle.get("rubric_requested_facets") or [],
        "output_contract": bundle.get("output_contract"),
        "contract_fields": bundle.get("contract_fields") or [],
        "warnings": bundle.get("warnings") or [],
        "not_checked": bundle.get("not_checked") or [],
        "pdf_attempts": bundle.get("pdf_attempts") or [],
        "input_files": bundle.get("input_files") or [],
    }
    if args.json:
        _print_json(info)
        return 0
    print(f"case_id: {info['case_id']}")
    print(f"task_title: {info['task_title']}")
    print(f"documents ({len(docs)}):")
    for d in docs:
        print(f"  - {d['name']} [{d['role']}] {d['chars']} chars ({d['encoding']}): {d['first_line']}")
    print(f"references: {info['references_structured']} structured, {info['refs_raw_texts']} raw text block(s)")
    print(f"sources: {info['sources']} ({info['sources_with_text']} with text)")
    print(f"input claims: {info['claims_input']}")
    print(f"contract fields: {', '.join(info['contract_fields']) or '(none declared)'}")
    print(f"requested facets: {', '.join(info['rubric_requested_facets']) or '(auto)'}")
    if info["warnings"]:
        print("warnings:")
        for w in info["warnings"]:
            print(f"  - {w}")
    if info["not_checked"]:
        print("input-level not_checked:")
        for n in info["not_checked"]:
            print(f"  - {n.get('item')}: {n.get('reason')}")
    return 0


def cmd_run(args):
    case_path, task_path, with_dirs = _resolve_inputs(args.case, args.task, args.with_dir)
    suppress = [x.strip() for x in (args.suppress or "").split(",") if x.strip()]
    outdir = args.out
    if case_path is None:
        run = rc_audit.run_audit(case_obj={}, task_path=task_path, with_dirs=with_dirs, outdir=outdir,
                                 extra_path=args.extra, suppress=suppress, draft=args.draft, fresh=args.fresh)
    else:
        run = rc_audit.run_audit(case_path=case_path, task_path=task_path, with_dirs=with_dirs, outdir=outdir,
                                 extra_path=args.extra, suppress=suppress, draft=args.draft, fresh=args.fresh)
    res = run["result"]
    ver = run["verification"]
    s = res["summary"]
    print(f"case_id: {res.get('case_id')}")
    print(f"status: {res.get('status')} (mode={res['method']['mode']})")
    print(f"findings: {s['total_findings']} "
          f"[critical {s['by_severity']['critical']}, major {s['by_severity']['major']}, "
          f"minor {s['by_severity']['minor']}, info {s['by_severity']['info']}]")
    print(f"claims: {s['claims_total']} (cited {s['cited_claims']}); citation links: {s['citation_links_total']}; "
          f"verdicts: " + ", ".join(f"{k}={v}" for k, v in s["verdict_counts"].items()))
    print(f"references: {s['references_total']} (cited {s['references_cited']}, uncited {s['references_uncited']}); "
          f"sources: {s['sources_total']} ({s['sources_with_text']} with text)")
    print(f"numeric checks: {s['numeric_checks_total']} ({s['numeric_checks_failed']} failed); "
          f"norm checks: {s['norm_checks_total']} ({s['norm_checks_missing']} missing)")
    print(f"result: {run['paths']['result']}")
    print(f"report: {run['paths']['report_md']} | {run['paths']['report_html']}")
    print(f"verification: {'OK' if ver['ok'] else 'FAILED'} ({len(ver['errors'])} errors, {len(ver['warnings'])} warnings)")
    for e in ver["errors"][:20]:
        print(f"  ! {e}")
    if (res.get("method") or {}).get("mode") == "fallback_partial":
        print("WARNING: the audit pipeline raised an unexpected error; this is an honest partial result "
              "(see uncertainties and run_log.warnings). Fix the input or environment and re-run.")
    return 0 if ver["ok"] else 1


def cmd_verify(args):
    case_path, task_path, with_dirs = _resolve_inputs(args.case, args.task, args.with_dir)
    if not os.path.isfile(args.result):
        raise InputError(f"result file not found: {os.path.basename(args.result)}")
    try:
        with open(args.result, "r", encoding="utf-8-sig") as fh:
            result = json.load(fh)
    except Exception as exc:
        raise InputError(f"result JSON is not valid JSON: {exc}")
    bundle = _harvest(case_path, task_path, with_dirs)
    segs = {d["name"]: segment_document(d) for d in bundle["docs"]}
    ver = verify_result(result, bundle, segs)
    print(f"verification: {'OK' if ver['ok'] else 'FAILED'} ({len(ver['errors'])} errors, {len(ver['warnings'])} warnings)")
    for e in ver["errors"][:50]:
        print(f"  ! {e}")
    for w in ver["warnings"][:20]:
        print(f"  ~ {w}")
    print("checks: " + json.dumps(ver["checks"], ensure_ascii=False))
    return 0 if ver["ok"] else 1


def cmd_compare(args):
    case_path, task_path, with_dirs = _resolve_inputs(args.case, args.task, args.with_dir)
    if case_path is None:
        raise InputError("compare needs a case JSON file (not only a directory)")
    report = rc_audit.compare_audits(case_path, args.labels, outdir=args.out, task_path=task_path, with_dirs=with_dirs)
    print(rc_audit.render_compare(report))
    print(f"compare written to: {os.path.join(args.out, 'compare.json')}")
    return 0


def cmd_demo(args):
    run = rc_audit.demo(args.outdir, force=args.force)
    res = run["result"]
    s = res["summary"]
    print(f"demo case: {res.get('case_id')} ({res.get('task_title')})")
    print(f"status: {res.get('status')}")
    print(f"findings: {s['total_findings']} [critical {s['by_severity']['critical']}, major {s['by_severity']['major']}, "
          f"minor {s['by_severity']['minor']}, info {s['by_severity']['info']}]")
    print(f"claims: {s['claims_total']} (cited {s['cited_claims']}); citation links: {s['citation_links_total']}; "
          f"verdicts: " + ", ".join(f"{k}={v}" for k, v in s["verdict_counts"].items()))
    print(f"references: {s['references_total']}; sources: {s['sources_total']}; numeric checks: {s['numeric_checks_total']}; "
          f"norm checks: {s['norm_checks_total']}")
    print(f"verification: {'OK' if run['verification']['ok'] else 'FAILED'} ({len(run['verification']['errors'])} errors)")
    for e in run["verification"]["errors"][:20]:
        print(f"  ! {e}")
    print("")
    print(rc_audit.render_compare(run["compare"]))
    print(f"demo output: {run['outdir']}")
    return 0 if run["verification"]["ok"] else 1


def build_parser():
    p = argparse.ArgumentParser(prog="review_citations.py",
                                description="Offline citation, numeric and claim-support checker for research papers.")
    sub = p.add_subparsers(dest="command")

    pi = sub.add_parser("inspect", help="summarize what the input package contains")
    pi.add_argument("case", help="case.json or input directory")
    pi.add_argument("--task", default=None, help="task.md path (optional)")
    pi.add_argument("--with-dir", action="append", default=[], help="extra directory with materials (repeatable)")
    pi.add_argument("--json", action="store_true", help="machine-readable output")
    pi.set_defaults(func=cmd_inspect)

    pr = sub.add_parser("run", help="run the audit and write result.json/report/verification")
    pr.add_argument("case", help="case.json or input directory")
    pr.add_argument("--out", required=True, help="output directory")
    pr.add_argument("--task", default=None, help="task.md path")
    pr.add_argument("--with-dir", action="append", default=[], help="extra directory with materials (repeatable)")
    pr.add_argument("--extra", default=None, help="extra JSON with manual add/exclude/set_fields/notes")
    pr.add_argument("--suppress", default="", help="comma-separated rule ids to suppress")
    pr.add_argument("--draft", action="store_true", help="early partial snapshot (status=partial)")
    pr.add_argument("--fresh", action="store_true", help="ignore previous result.json in OUTDIR")
    pr.set_defaults(func=cmd_run)

    pv = sub.add_parser("verify", help="verify result.json against the input case")
    pv.add_argument("result", help="result.json to verify")
    pv.add_argument("case", help="case.json or input directory")
    pv.add_argument("--task", default=None)
    pv.add_argument("--with-dir", action="append", default=[])
    pv.set_defaults(func=cmd_verify)

    pc = sub.add_parser("compare", help="compare naive/numeric/full audit levels against labels")
    pc.add_argument("case", help="case.json")
    pc.add_argument("--labels", required=True, help="labels JSON")
    pc.add_argument("--out", required=True, help="output directory for compare.json/compare.md")
    pc.add_argument("--task", default=None)
    pc.add_argument("--with-dir", action="append", default=[])
    pc.set_defaults(func=cmd_compare)

    pd = sub.add_parser("demo", help="run the bundled synthetic demo case end-to-end")
    pd.add_argument("outdir", help="new or empty output directory")
    pd.add_argument("--force", action="store_true", help="allow writing into a non-empty directory")
    pd.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
    except Exception as exc:  # defensive: no traceback for end users unless debug env is set
        if os.environ.get("REVIEW_CITATIONS_DEBUG"):
            raise
        print(f"error: unexpected failure ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
