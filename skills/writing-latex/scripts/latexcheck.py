#!/usr/bin/env python3
"""latexcheck: offline LaTeX preflight, minimal repair, TeX log attribution and result.json emission.

Commands: run (harness entry), inspect, check, repair, verify, log, plan, emit, fill, compare, demo.
Exit codes: 0 ok (run) / ok, 1 blocking errors / failed verification, 2 bad input, 3 strict warning gate.
"""
from __future__ import annotations

import argparse
import difflib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from latex_io import dump_json, load_json, sha256_bytes, sha256_file
from tex_build import (
    build_plan, build_references_report, emit_result, fill_result, plan_from_report,
    render_report, run_compare,
)
from tex_case import discover, list_project_files
from tex_log import correlate_errors, parse_log
from tex_repair import issue_fingerprint, repair_project, verify_repair
from tex_rules import SCHEMA_CHANGES, SCHEMA_MANIFEST, normalize_spec
from tex_scan import audit_project, summarize
from tex_write import (brief_digest, build_writing_report, compact_writing, compose_project,
                       extract_constraints, gather_materials, render_brief)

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


def cmd_fill(args):
    result_path = Path(args.result)
    data = load_json(result_path)
    if not isinstance(data, dict):
        raise ValueError("result file must contain a JSON object")
    fields = load_json(args.fields)
    if not isinstance(fields, dict):
        raise ValueError("fields file must contain a JSON object mapping field names to values")
    updated = fill_result(data, fields)
    dump_json(result_path, updated)
    fill = updated["contract_fill"]
    changed = updated.get("filled_in_this_call") or []
    print("fill: status %s | contract %d/%d fields filled | updated: %s"
          % (updated["status"], fill["filled"], fill["total"], ", ".join(changed) or "-"))
    for name in fill["missing"]:
        print("  still missing: " + name)
    report_path = result_path.parent / "report.md"
    if report_path.is_file():
        try:
            report_path.write_text(render_report(updated), encoding="utf-8", newline="\n")
        except OSError:
            pass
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


def _hand_verify(pre, final_audit, hand_info):
    rem = [i for i in (final_audit.get("issues") or []) if i.get("fixable")]

    def counts(report):
        out = {}
        for item in (report or {}).get("issues") or []:
            if item.get("severity") == "error":
                fp = issue_fingerprint(item)
                out[fp] = out.get(fp, 0) + 1
        return out

    pre_counts, post_counts = counts(pre), counts(final_audit)
    introduced = [{"fingerprint": fp, "pre": pre_counts.get(fp, 0), "post": post_counts[fp]}
                  for fp in sorted(post_counts) if post_counts[fp] > pre_counts.get(fp, 0)]
    errors = []
    if rem:
        errors.append("hand-edited tree still has %d fixable issue(s): %s"
                      % (len(rem), ", ".join(i["id"] + ":" + i["code"] for i in rem[:10])))
    if introduced:
        errors.append("hand edits introduced %d new error fingerprint(s): %s"
                      % (len(introduced), ", ".join(x["fingerprint"] for x in introduced[:10])))
    checks = {"verification_ran": True, "hand_edits_adopted": True,
              "no_remaining_fixable": not rem, "no_introduced_errors": not introduced,
              "manifest_regenerated": True}
    return {"ok": not errors, "checks": checks, "errors": errors, "remaining_fixable": rem,
            "introduced_errors": introduced, "hand_edits": hand_info,
            "pre_summary": summarize(pre) if pre else None,
            "post_summary": summarize(final_audit) if final_audit else None,
            "note": "replay verification applies to the automatic baseline in changes.json; "
                    "hand-edited files were verified by re-audit and the diff is stored in hand_edits.json"}


def _resolve_engine(plan):
    planned = (plan or {}).get("engine") or "pdflatex"
    font_pkgs = ((plan or {}).get("toolchain") or {}).get("font_packages") or []
    if shutil.which(planned):
        return planned, planned, None
    order = ["xelatex", "lualatex", "pdflatex"] if font_pkgs else ["pdflatex", "xelatex", "lualatex"]
    for cand in order:
        if shutil.which(cand):
            return cand, planned, "planned engine %s is not installed; used %s" % (planned, cand)
    return None, planned, None


def parse_engine_version(log_text):
    """Extract the engine/version banner line from a TeX log (deterministic)."""
    m = re.search(r"This is\s+([A-Za-z]+TeX,\s*Version\s*[^\s()]+(?:\s*\([^)]*\))?)",
                  str(log_text or "")[:4000])
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def attempt_compile(repaired_dir, plan, out_dir, work_dir, timeout=60):
    """Run diagnose -> bibliography -> build -> resolve passes when the tools really exist.

    The output records only deterministic facts (no wall-clock timings), so two runs that
    compile the same tree produce byte-identical result.json and compile.json files.
    """
    planned = (plan or {}).get("engine") or "pdflatex"
    job = (plan or {}).get("jobname") or "main"
    main_rel = (plan or {}).get("main") or "main.tex"
    bib_backend = (plan or {}).get("bib_backend") or "none"
    result = {"attempted": False, "engine": planned, "engine_used": None, "engine_note": None,
              "engine_version": None, "bib_backend": bib_backend, "bib_note": None,
              "reason": None, "steps_run": 0, "passes": 0, "returncodes": [],
              "succeeded": False, "pdf_produced": False, "log_file": None, "pdf_file": None,
              "log_summary": None}
    if not repaired_dir or not Path(repaired_dir).is_dir():
        result["reason"] = "no delivered project directory"
        return result, None
    engine, planned, note = _resolve_engine(plan)
    if engine is None:
        result["reason"] = "tools not found in PATH: " + planned
        return result, None
    result["engine_used"] = engine
    result["engine_note"] = note
    src = Path(work_dir) / "build" / "src"
    try:
        if src.exists():
            shutil.rmtree(src)
        shutil.copytree(repaired_dir, src)
    except OSError as exc:
        result["reason"] = "could not stage build copy: " + type(exc).__name__
        return result, None
    result["attempted"] = True
    stopped = None

    def parse_src_log():
        log_path = src / (job + ".log")
        if not log_path.is_file():
            return None, None
        try:
            return log_path, parse_log(log_path.read_text("utf-8", errors="replace"), None)
        except OSError:
            return None, None

    def run_tool(step, tool, tool_args):
        nonlocal stopped
        try:
            exe = shutil.which(tool) or tool
            proc = subprocess.run([exe] + [str(a) for a in tool_args], cwd=str(src),
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            stopped = "%s timed out after %ds" % (tool, timeout)
            return None
        except OSError as exc:
            stopped = "could not start %s: %s" % (tool, type(exc).__name__)
            return None
        result["steps_run"] += 1
        result["returncodes"].append({"step": step, "tool": tool, "returncode": proc.returncode})
        return proc.returncode

    common = ["-interaction=nonstopmode", "-file-line-error", main_rel]
    log_src, log_rep = None, None
    run_tool("diagnose", engine, common)
    result["passes"] = 1
    if engine == "tectonic" and not (src / (job + ".log")).is_file():
        try:
            extra = src / (main_rel + ".log")
            if extra.is_file():
                extra.rename(src / (job + ".log"))
        except OSError:
            pass
    log_src, log_rep = parse_src_log()
    errors_now = ((log_rep or {}).get("counts") or {}).get("errors", 0)
    if not stopped and errors_now == 0:
        if bib_backend in ("bibtex", "biber"):
            if shutil.which(bib_backend):
                rc = run_tool("bibliography", bib_backend, [job])
                if rc not in (None, 0):
                    result["bib_note"] = bib_backend + " exited with status %s; bibliography may be incomplete" % rc
            else:
                result["bib_note"] = bib_backend + " not found in PATH; bibliography step skipped"
        if not stopped:
            run_tool("build", engine, common)
            result["passes"] += 1
            log_src, log_rep = parse_src_log()
            errors_now = ((log_rep or {}).get("counts") or {}).get("errors", 0)
        if not stopped and errors_now == 0 and log_rep is not None:
            warn_codes = {w.get("code") for w in log_rep.get("warnings") or []}
            if log_rep.get("rerun_suggested") or "CITE_UNDEFINED" in warn_codes:
                run_tool("resolve-references", engine, common)
                result["passes"] += 1
                log_src, log_rep = parse_src_log()

    out_build = Path(out_dir) / "build"
    try:
        out_build.mkdir(parents=True, exist_ok=True)
    except OSError:
        out_build = None
    compile_log_report = None
    if log_src is not None and log_src.is_file():
        try:
            if out_build is not None:
                shutil.copyfile(log_src, out_build / (job + ".log"))
                result["log_file"] = "build/" + job + ".log"
            text = log_src.read_text("utf-8", errors="replace")
            result["engine_version"] = parse_engine_version(text)
            compile_log_report = parse_log(text, None)
            c = compile_log_report["counts"]
            result["log_summary"] = {"errors": c["errors"], "root_errors": c["root_errors"],
                                     "cascades": c["cascades"], "warnings": c["warnings"],
                                     "rerun_suggested": compile_log_report.get("rerun_suggested")}
        except OSError:
            compile_log_report = None
    pdf_src = src / (job + ".pdf")
    if pdf_src.is_file():
        result["pdf_produced"] = True
        if out_build is not None:
            try:
                shutil.copyfile(pdf_src, out_build / (job + ".pdf"))
                result["pdf_file"] = "build/" + job + ".pdf"
            except OSError:
                result["pdf_file"] = None
    if stopped:
        result["reason"] = stopped
    clean_log = bool(result["log_summary"]) and result["log_summary"]["errors"] == 0
    result["succeeded"] = bool(result["attempted"] and not stopped and clean_log and result["pdf_produced"])
    if result["attempted"] and not result["succeeded"] and not result["reason"]:
        if result["log_summary"] and result["log_summary"]["errors"]:
            result["reason"] = "compilation log still contains %d error(s)" % result["log_summary"]["errors"]
        elif not result["pdf_produced"]:
            result["reason"] = "compilation did not produce a PDF"
        else:
            result["reason"] = "compilation log was not available"
    return result, compile_log_report

def _prepare_authored_delivery(out, notes):
    """Adopt .tex deliverables authored directly under output/repaired when no input project exists."""
    out = Path(out)
    delivered = out / "repaired"
    if not delivered.is_dir():
        extra = [p for p in sorted(out.iterdir())
                 if p.is_file() and p.suffix.lower() in (".tex", ".bib", ".sty", ".cls", ".bst", ".def", ".clo")]
        if extra:
            try:
                delivered.mkdir(parents=True, exist_ok=True)
                for p in extra:
                    shutil.copyfile(p, delivered / p.name)
                notes.append("copied %d top-level source file(s) from the output directory into output/repaired"
                             % len(extra))
            except OSError:
                return None
    if not delivered.is_dir():
        return None
    if not any(p.is_file() and p.suffix.lower() == ".tex" for p in delivered.rglob("*")):
        return None
    files = []
    try:
        for p in sorted(delivered.rglob("*")):
            if p.is_file():
                rel = p.relative_to(delivered).as_posix()
                if "__pycache__" in rel.split("/"):
                    continue
                files.append(rel)
    except OSError:
        return None
    if not files:
        return None
    notes.append("no input LaTeX project was found; adopted %d authored file(s) under output/repaired"
                 % len(files))
    return {"files": files}


def _write_authored_manifest(out, delivered, audit):
    """Write manifest/changes/report for a directly authored delivered tree (no auto baseline)."""
    out = Path(out)
    delivered = Path(delivered)
    entries = []
    for p in sorted(delivered.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(delivered).as_posix()
        if "__pycache__" in rel.split("/") or rel.endswith((".pyc", ".pyo")):
            continue
        entries.append({"path": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p),
                        "modified": False})
    manifest = {"schema": SCHEMA_MANIFEST, "main": (audit or {}).get("main"), "file_count": len(entries),
                "total_bytes": sum(e["bytes"] for e in entries), "files": entries,
                "method": "generated from the authored deliverables under output/repaired",
                "hand_edited_files": [], "delivered_files": [e["path"] for e in entries]}
    dump_json(out / "manifest.json", manifest)
    summary = summarize(audit)
    changes_doc = {"schema": SCHEMA_CHANGES, "main": (audit or {}).get("main"),
                   "spec": (audit or {}).get("spec"), "delivery_mode": "authored_deliverables",
                   "edits": {}, "changes": [], "unapplied": [],
                   "files": {e["path"]: {"sha256_original": e["sha256"], "sha256_repaired": e["sha256"],
                                         "lines_original": None, "lines_repaired": None, "modified": False}
                             for e in entries},
                   "pre_summary": summary, "post_summary": summary, "pre_error_counts": {}}
    dump_json(out / "changes.json", changes_doc)
    report_doc = {"schema": "writing-latex/repair-report/1", "main": (audit or {}).get("main"),
                  "pre": summary, "post": summary, "changes": [], "unapplied": [],
                  "skipped_files": [], "delivery_mode": "authored_deliverables"}
    dump_json(out / "report.json", report_doc)
    return manifest

def _run_pipeline(args, case, out, case_path, case_error):
    work = Path(args.work)
    try:
        work.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RuntimeError("work directory could not be created: " + type(exc).__name__) from None
    notes = []
    disc_warnings = []
    task_path = Path(args.task)
    extra_roots = [args.input_dir] if getattr(args, "input_dir", None) else []
    if args.project:
        psrc = Path(args.project)
        if not psrc.is_dir():
            raise ValueError("project path is not a directory: " + psrc.name)
        root = psrc.resolve()
        spec_obj = None
        if args.spec:
            try:
                spec_obj = load_json(args.spec)
            except (ValueError, OSError) as exc:
                notes.append("spec argument could not be read: " + str(exc)[:100])
        disc = {"case": case, "case_path": str(case_path) if case_path.is_file() else None,
                "case_label": case_path.name if case_path.is_file() else None,
                "task_label": task_path.name if task_path.is_file() else None,
                "task_text": "", "project_root": str(root),
                "project_source": "explicit --project directory",
                "project_files": list_project_files(root, warnings=disc_warnings),
                "main_hint": args.main, "logs": [], "spec": spec_obj,
                "spec_source": "spec argument" if spec_obj else None,
                "resources_yaml": None, "embedded_files": [], "notes": [], "warnings": disc_warnings}
    else:
        try:
            disc = discover(case_path=case_path if case_path.is_file() else None,
                            task_path=task_path if task_path.is_file() else None,
                            case=case, work_dir=work, extra_roots=extra_roots,
                            warnings=disc_warnings)
        except Exception as exc:
            disc = {"case": case, "case_path": None,
                    "case_label": case_path.name if case_path.is_file() else None,
                    "task_label": task_path.name if task_path.is_file() else None,
                    "task_text": "", "project_root": None, "project_source": None,
                    "project_files": [], "main_hint": None, "logs": [], "spec": None,
                    "spec_source": None, "resources_yaml": None, "embedded_files": [],
                    "notes": [], "warnings": disc_warnings}
            notes.append("discovery failed (" + type(exc).__name__ + "); continuing with an empty project")
    if case_error:
        notes.append(case_error)
    for w in disc_warnings:
        notes.append("discovery: " + str(w))
    for n in disc.get("notes") or []:
        notes.append("discovery note: " + str(n))

    spec = None
    raw_spec = None
    if args.spec:
        raw_spec = load_json(args.spec)
    elif disc.get("spec") is not None:
        raw_spec = disc["spec"]
    if raw_spec is not None:
        try:
            spec = normalize_spec(raw_spec)
        except ValueError as exc:
            notes.append("template spec ignored: " + str(exc))
    spec_source = "spec argument" if args.spec else disc.get("spec_source")

    project_copy = work / "project"
    if project_copy.exists():
        shutil.rmtree(project_copy, ignore_errors=True)
    project_copy.mkdir(parents=True, exist_ok=True)
    copied = []
    src_root = disc.get("project_root")
    if src_root:
        for rel in disc.get("project_files") or []:
            try:
                src = Path(src_root) / rel
                dst = project_copy / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                copied.append(rel)
            except OSError:
                notes.append("could not copy project file: " + rel)
    else:
        notes.append("no LaTeX project was found in the input; the audit reports MAIN_NOT_FOUND")
    main_hint = args.main or disc.get("main_hint")
    if main_hint and not (project_copy / main_hint).is_file():
        notes.append("main hint is not present in the staged project: " + str(main_hint))
        main_hint = None
    try:
        pre = audit_project(str(project_copy), main=main_hint, spec=spec)
    except ValueError as exc:
        notes.append("audit failed: " + str(exc))
        pre = audit_project(str(project_copy), main=None, spec=spec)
    main_rel = pre.get("main") if (pre.get("main") and (project_copy / pre["main"]).is_file()) else None
    delivered_repaired = out / "repaired"
    authored = None
    if not main_rel:
        authored = _prepare_authored_delivery(out, notes)
        if authored:
            try:
                pre = audit_project(str(delivered_repaired), main=None, spec=spec)
            except ValueError as exc:
                notes.append("audit of authored deliverables failed: " + str(exc))
            main_rel = (pre.get("main") if (pre.get("main") and (delivered_repaired / pre["main"]).is_file())
                        else None)
            if main_rel:
                for rel in authored["files"]:
                    try:
                        dst = project_copy / rel
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(delivered_repaired / rel, dst)
                        copied.append(rel)
                    except OSError:
                        pass
            else:
                notes.append("files exist under output/repaired but no main LaTeX document could be audited")

    repair_dir = work / "repair"
    if repair_dir.exists():
        shutil.rmtree(repair_dir, ignore_errors=True)
    repair = None
    if main_rel and not authored:
        try:
            repair = repair_project(str(project_copy), main=main_rel, spec=spec, out_dir=str(repair_dir))
        except ValueError as exc:
            notes.append("automatic repair was not run: " + str(exc))
        except OSError as exc:
            notes.append("automatic repair failed: " + type(exc).__name__)
    elif not main_rel:
        notes.append("automatic repair was not run because no main document was found")

    hand_edits, hand_extra, restored = [], [], []
    adopted = False
    hand_info = None
    if repair is not None:
        base_repaired = repair_dir / "repaired"
        pre_existing = delivered_repaired.is_dir() and any(p.is_file() for p in delivered_repaired.rglob("*"))
        if pre_existing:
            adopted = True
            base_files = sorted(p.relative_to(base_repaired).as_posix()
                                for p in base_repaired.rglob("*") if p.is_file())
            existing_files = {p.relative_to(delivered_repaired).as_posix()
                              for p in delivered_repaired.rglob("*") if p.is_file()}
            for rel in base_files:
                src = base_repaired / rel
                dst = delivered_repaired / rel
                if not dst.is_file():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, dst)
                    restored.append(rel)
                    continue
                old_b, new_b = src.read_bytes(), dst.read_bytes()
                if old_b == new_b:
                    continue
                entry = {"file": rel, "baseline_sha256": sha256_bytes(old_b),
                         "adopted_sha256": sha256_bytes(new_b),
                         "baseline_bytes": len(old_b), "adopted_bytes": len(new_b),
                         "binary": False, "diff": None, "lines_added": None, "lines_removed": None}
                try:
                    old_lines = old_b.decode("utf-8").split("\n")
                    new_lines = new_b.decode("utf-8").split("\n")
                    diff = list(difflib.unified_diff(old_lines, new_lines, fromfile="baseline/" + rel,
                                                     tofile="repaired/" + rel, lineterm=""))
                    entry["diff"] = diff[:200]
                    entry["diff_truncated"] = len(diff) > 200
                    entry["lines_added"] = sum(1 for l in diff if l.startswith("+") and not l.startswith("+++"))
                    entry["lines_removed"] = sum(1 for l in diff if l.startswith("-") and not l.startswith("---"))
                except UnicodeDecodeError:
                    entry["binary"] = True
                hand_edits.append(entry)
            for rel in sorted(existing_files - set(base_files)):
                p = delivered_repaired / rel
                hand_extra.append({"file": rel, "sha256": sha256_file(p), "bytes": p.stat().st_size})
        else:
            if delivered_repaired.exists():
                shutil.rmtree(delivered_repaired, ignore_errors=True)
            shutil.copytree(base_repaired, delivered_repaired)
        for name in ("changes.json", "report.json"):
            try:
                shutil.copyfile(repair_dir / name, out / name)
            except OSError:
                notes.append("could not copy " + name + " into the output directory")
        orig_hashes = {}
        changes_doc = None
        try:
            changes_doc = load_json(repair_dir / "changes.json")
            orig_hashes = {rel: (fm or {}).get("sha256_original")
                           for rel, fm in (changes_doc.get("files") or {}).items()}
        except (ValueError, OSError):
            orig_hashes = {}
        files_entries = []
        for p in sorted(delivered_repaired.rglob("*")):
            if p.is_file():
                rel = p.relative_to(delivered_repaired).as_posix()
                digest = sha256_file(p)
                files_entries.append({"path": rel, "bytes": p.stat().st_size, "sha256": digest,
                                      "modified": orig_hashes.get(rel) != digest})
        manifest = dict(repair.get("manifest") or {})
        manifest["files"] = files_entries
        manifest["file_count"] = len(files_entries)
        manifest["total_bytes"] = sum(f["bytes"] for f in files_entries)
        manifest["hand_edited_files"] = sorted(e["file"] for e in hand_edits)
        manifest["method"] = "regenerated from the delivered repaired/ tree"
        dump_json(out / "manifest.json", manifest)
        hand_files = sorted(e["file"] for e in hand_edits)
        if changes_doc is not None and (hand_edits or hand_extra):
            changes_doc["hand_edits_file"] = "hand_edits.json"
            changes_doc["hand_edited_files"] = hand_files
            changes_doc["adopted_extra_files"] = sorted(e["file"] for e in hand_extra)
            dump_json(out / "changes.json", changes_doc)
        repair["manifest"] = manifest
        hand_count = len(hand_edits) + len(hand_extra)
        if hand_count:
            dump_json(out / "hand_edits.json", {
                "schema": "writing-latex/hand-edits/1",
                "adoption": "existing output/repaired files were kept instead of the baseline repair",
                "files": hand_edits, "extra_files": hand_extra,
                "restored_missing_files": restored})
        else:
            try:
                if (out / "hand_edits.json").is_file():
                    (out / "hand_edits.json").unlink()
            except OSError:
                notes.append("a stale hand_edits.json could not be removed")
        hand_info = {"detected": bool(hand_count), "count": hand_count,
                     "file": "hand_edits.json" if hand_count else None,
                     "files": sorted(hand_files + [e["file"] for e in hand_extra]),
                     "lines_added": sum(e.get("lines_added") or 0 for e in hand_edits),
                     "lines_removed": sum(e.get("lines_removed") or 0 for e in hand_edits)}
        if restored:
            notes.append("restored %d file(s) missing from the delivered repaired/ tree: %s"
                         % (len(restored), ", ".join(restored[:8])))
        if adopted:
            notes.append("existing output/repaired was kept as manually edited: %d modified, %d extra file(s)"
                         % (len(hand_edits), len(hand_extra)))

    if repair is not None and delivered_repaired.is_dir():
        try:
            final_audit = audit_project(str(delivered_repaired), main=main_rel, spec=spec)
        except ValueError as exc:
            notes.append("final audit failed: " + str(exc))
            final_audit = pre
    elif authored and main_rel and delivered_repaired.is_dir():
        try:
            final_audit = audit_project(str(delivered_repaired), main=main_rel, spec=spec)
        except ValueError as exc:
            notes.append("authored deliverable audit failed: " + str(exc))
            final_audit = pre
        manifest = _write_authored_manifest(out, delivered_repaired, final_audit)
        repair = {"main": main_rel, "changes": [], "unapplied": [], "manifest": manifest,
                  "pre": final_audit, "post": final_audit, "delivered": True}
    else:
        final_audit = pre

    verify = None
    if repair is not None and delivered_repaired.is_dir():
        if repair.get("delivered"):
            rem = [i for i in (final_audit.get("issues") or []) if i.get("fixable")]
            gate = (final_audit.get("summary") or {}).get("gate")
            checks = {"verification_ran": True, "delivered_project_audited": True,
                      "no_remaining_fixable": not rem, "no_blocking_errors": gate != "blocked",
                      "manifest_generated": True}
            verify = {"ok": checks["no_remaining_fixable"] and checks["no_blocking_errors"],
                      "checks": checks, "errors": [],
                      "remaining_fixable": [{"id": i["id"], "code": i["code"], "file": i["file"],
                                             "line": i["line"]} for i in rem],
                      "introduced_errors": [], "pre_summary": summarize(final_audit),
                      "post_summary": summarize(final_audit),
                      "note": "authored deliverables were verified by re-audit and manifest generation"}
        elif (hand_info or {}).get("count"):
            verify = _hand_verify(pre, final_audit, hand_info)
        else:
            try:
                verify = verify_repair(str(out), spec=spec)
            except (ValueError, OSError) as exc:
                notes.append("repair verification could not run: " + str(exc))
                verify = {"ok": False, "checks": {"verification_ran": False}, "errors": [str(exc)],
                          "remaining_fixable": None, "introduced_errors": None}

    plan = None
    if final_audit is not None and final_audit.get("main"):
        try:
            plan = plan_from_report(str(delivered_repaired), final_audit)
            dump_json(out / "plan.json", plan)
        except ValueError as exc:
            notes.append("build plan skipped: " + str(exc))
            plan = None

    log_report = None
    log_label = None
    if args.log:
        try:
            log_text = _read_text(args.log, "log")
            log_label = Path(args.log).name
            log_report = parse_log(log_text, pre.get("project_files"))
            correlate_errors(log_report, str(project_copy))
        except (ValueError, OSError) as exc:
            notes.append("explicit log could not be parsed: " + str(exc))
            log_report = None
            log_label = None
    elif disc.get("logs"):
        entry = disc["logs"][0]
        log_label = entry.get("label")
        try:
            log_report = parse_log(entry.get("_text") or "", pre.get("project_files"))
            correlate_errors(log_report, str(project_copy))
        except Exception as exc:
            notes.append("discovered log could not be parsed: " + type(exc).__name__)
            log_report = None
            log_label = None
    if log_report is not None:
        log_report["source"] = log_label
        dump_json(out / "log_report.json", log_report)

    ref_report = None
    if final_audit is not None and final_audit.get("main"):
        ref_report = build_references_report(final_audit)
        dump_json(out / "references.json", ref_report)

    material_roots = []
    for cand in [case_path.parent if case_path.is_file() else None,
                 task_path.parent if task_path.is_file() else None,
                 Path(args.input_dir) if getattr(args, "input_dir", None) else None,
                 Path("/input")]:
        if cand is None:
            continue
        try:
            if Path(cand).is_dir():
                rp = Path(cand).resolve()
                if rp not in material_roots:
                    material_roots.append(rp)
        except OSError:
            continue
    exclude_paths = [q for q in [case_path if case_path.is_file() else None,
                                 task_path if task_path.is_file() else None, out, work] if q]
    if disc.get("project_root"):
        for rel in disc.get("project_files") or []:
            if str(rel).lower().endswith((".tex", ".bib", ".sty", ".cls", ".bst", ".def", ".clo")):
                try:
                    exclude_paths.append(Path(disc["project_root"]) / rel)
                except (TypeError, ValueError):
                    continue
    materials = gather_materials(material_roots, exclude_paths=exclude_paths, case=case,
                                 task_text=disc.get("task_text") or "", warnings=disc_warnings)
    constraints = extract_constraints(case, disc.get("task_text") or "", spec)
    writing_compact = None
    if final_audit is not None and final_audit.get("main") and delivered_repaired.is_dir():
        try:
            writing_full = build_writing_report(str(delivered_repaired), final_audit, spec=spec,
                                                constraints=constraints,
                                                materials_text=materials["text"],
                                                task_text=disc.get("task_text") or "",
                                                materials_files=materials.get("files"),
                                                materials_sources=materials.get("sources"))
            dump_json(out / "writing_report.json", writing_full)
            writing_compact = compact_writing(writing_full)
        except Exception as exc:
            notes.append("writing report could not be built: " + type(exc).__name__)

    compiled = {"attempted": False, "engine": (plan or {}).get("engine"), "reason": None,
                "succeeded": False, "pdf_produced": False, "steps_run": 0, "returncodes": [],
                "engine_version": None, "log_file": None, "pdf_file": None, "log_summary": None}
    compile_artifacts = []
    if args.no_compile:
        compiled["reason"] = "real compilation was skipped (--no-compile)"
    elif plan is None:
        compiled["reason"] = "no build plan was available"
    elif repair is not None and delivered_repaired.is_dir():
        try:
            compiled, compile_log_report = attempt_compile(
                str(delivered_repaired), plan, str(out), str(work), timeout=args.compile_timeout)
        except Exception as exc:
            compiled = dict(compiled)
            compiled["reason"] = "compile helper failed: " + type(exc).__name__
            compile_log_report = None
        if compiled.get("attempted"):
            if compile_log_report is not None and final_audit is not None:
                try:
                    correlate_errors(compile_log_report, str(delivered_repaired))
                except Exception:
                    pass
            if compiled.get("log_file") or compiled.get("pdf_file"):
                compile_artifacts.append("build/")
            if compile_log_report is not None and log_report is None:
                compile_log_report["source"] = compiled.get("log_file") or "compile log"
                log_report = compile_log_report
                log_label = compile_log_report["source"]
                dump_json(out / "log_report.json", log_report)
            elif compile_log_report is not None:
                try:
                    dump_json(out / "build" / "compile_log_report.json", compile_log_report)
                    compile_artifacts.append("build/compile_log_report.json")
                except OSError:
                    pass
    else:
        compiled["reason"] = "no delivered project was available to compile"
    dump_json(out / "compile.json", compiled)

    dump_json(out / "audit.json", final_audit)

    main_tex = None
    if main_rel and delivered_repaired.is_dir():
        try:
            main_tex = (delivered_repaired / main_rel).read_text("utf-8")
            if len(main_tex) > 150000:
                main_tex = main_tex[:150000] + "\n% [truncated by latexcheck]"
        except (OSError, UnicodeDecodeError):
            main_tex = None

    inputs = {"case_file": disc.get("case_label"), "task_file": disc.get("task_label"),
              "resources_yaml": disc.get("resources_yaml"),
              "project_source": disc.get("project_source"),
              "delivery_mode": "authored_deliverables" if authored else "input_project",
              "project_files": copied, "main": main_rel,
              "spec_source": spec_source, "log": log_label,
              "logs_found": [l.get("label") for l in disc.get("logs") or []],
              "embedded_files": disc.get("embedded_files") or [],
              "materials": materials["files"][:30], "material_chars": materials["chars"],
              "constraints": constraints}
    extra = {"inputs": inputs, "hand_edits": hand_info, "tex": main_tex,
             "writing": writing_compact,
             "materials": {"files": materials["files"][:30], "chars": materials["chars"],
                           "notes": materials["notes"][:5]}}

    extra_artifacts = ["audit.json", "compile.json", "report.md"]
    if plan is not None:
        extra_artifacts.append("plan.json")
    if log_report is not None:
        extra_artifacts.append("log_report.json")
    if ref_report is not None:
        extra_artifacts.append("references.json")
    if writing_compact is not None:
        extra_artifacts.append("writing_report.json")
    if (hand_info or {}).get("detected"):
        extra_artifacts.append("hand_edits.json")
    extra_artifacts.extend(compile_artifacts)

    fields = None
    if getattr(args, "fields", None):
        try:
            loaded = load_json(args.fields)
            if isinstance(loaded, dict):
                fields = loaded
            else:
                notes.append("--fields must contain a JSON object; ignored")
        except (ValueError, OSError) as exc:
            notes.append("--fields could not be read: " + str(exc)[:100])

    result = emit_result(case, audit=final_audit, plan=plan, log_report=log_report,
                         repair=repair, verify=verify, fields=fields,
                         out_path=str(out / "result.json"), compiled=compiled, extra=extra,
                         notes=notes, extra_artifacts=extra_artifacts)
    try:
        (out / "report.md").write_text(render_report(result), encoding="utf-8", newline="\n")
    except OSError:
        notes.append("report.md could not be written")
    return result


def _load_optional_case(path):
    p = Path(path)
    if not p.is_file():
        return {}, None
    try:
        obj = load_json(p)
        return (obj, None) if isinstance(obj, dict) else ({}, "case JSON root is not an object")
    except (ValueError, OSError) as exc:
        return {}, "case JSON could not be parsed: " + str(exc)[:100]


def _material_roots(case_path, task_path, input_dir):
    roots = []
    for cand in [case_path.parent if case_path.is_file() else None,
                 task_path.parent if task_path.is_file() else None,
                 Path(input_dir) if input_dir else None, Path("/input")]:
        if cand is None:
            continue
        try:
            if Path(cand).is_dir():
                rp = Path(cand).resolve()
                if rp not in roots:
                    roots.append(rp)
        except OSError:
            continue
    return roots


def cmd_brief(args):
    case_path = Path(args.case)
    task_path = Path(args.task)
    case, case_err = _load_optional_case(case_path)
    task_text = ""
    if task_path.is_file():
        try:
            task_text = task_path.read_text("utf-8", errors="replace")
        except OSError:
            task_text = ""
    warnings = []
    if case_err:
        warnings.append(case_err)
    extra_roots = [args.input_dir] if getattr(args, "input_dir", None) else []
    try:
        disc = discover(case_path=case_path if case_path.is_file() else None,
                        task_path=task_path if task_path.is_file() else None,
                        case=case, extra_roots=extra_roots, warnings=warnings)
    except Exception as exc:
        disc = {"project_files": [], "notes": [], "warnings": warnings}
        warnings.append("discovery failed: " + type(exc).__name__)
    roots = _material_roots(case_path, task_path, getattr(args, "input_dir", None))
    exclude = [q for q in [case_path if case_path.is_file() else None,
                           task_path if task_path.is_file() else None] if q]
    materials = gather_materials(roots, exclude_paths=exclude, case=case, task_text=task_text,
                                 warnings=warnings)
    spec = None
    raw_spec = disc.get("spec")
    if raw_spec is not None:
        try:
            spec = normalize_spec(raw_spec)
        except ValueError as exc:
            warnings.append("template spec ignored: " + str(exc))
    constraints = extract_constraints(case, task_text, spec)
    digest = brief_digest(case, task_text, disc, materials, constraints, spec=spec)
    digest["discovery_warnings"] = warnings[:10]
    if args.json:
        dump_json(args.json, digest)
    print(render_brief(digest))
    return EXIT_OK


def cmd_compose(args):
    plan = load_json(args.plan)
    summary = compose_project(plan, args.out)
    if args.json:
        dump_json(args.json, summary)
    c = summary["counts"]
    print("compose: wrote %d file(s): %s | packages: %s | bib: %s | sections %d tables %d equations %d figures %d | warnings %d"
          % (len(summary["files"]), ", ".join(summary["files"]), ", ".join(summary["packages"]) or "-",
             summary["bib_backend"], c["sections"], c["tables"], c["equations"], c["figures"],
             len(summary["warnings"])))
    for w in summary["warnings"][:5]:
        print("  warning: " + str(w))
    return EXIT_OK


def cmd_writing(args):
    spec = _load_spec(args.spec)
    try:
        audit = audit_project(args.project, main=args.main, spec=spec)
    except ValueError as exc:
        raise ValueError("writing: " + str(exc)) from None
    case, _ = _load_optional_case(args.case) if args.case else ({}, None)
    task_text = ""
    if args.task:
        tp = Path(args.task)
        if tp.is_file():
            try:
                task_text = tp.read_text("utf-8", errors="replace")
            except OSError:
                task_text = ""
    materials_text = ""
    materials_files = []
    materials_sources = None
    if args.materials:
        mp = Path(args.materials)
        if mp.is_dir():
            try:
                mats = gather_materials([mp], exclude_paths=[Path(args.project)], case=case,
                                        task_text=task_text)
            except Exception as exc:
                raise ValueError("materials could not be collected: " + type(exc).__name__) from None
            materials_text = mats["text"]
            materials_files = mats["files"]
            materials_sources = mats.get("sources")
        elif mp.is_file():
            try:
                materials_text = mp.read_text("utf-8", errors="replace")
            except OSError as exc:
                raise ValueError("materials could not be read: " + type(exc).__name__) from None
            materials_files = [mp.name]
            materials_sources = [{"label": mp.name, "start": 0, "end": len(materials_text)}]
        else:
            raise ValueError("materials path was not found: " + mp.name)
    constraints = extract_constraints(case, task_text, spec)
    report = build_writing_report(args.project, audit, spec=spec, constraints=constraints,
                                  materials_text=materials_text, task_text=task_text,
                                  materials_files=materials_files,
                                  materials_sources=materials_sources)
    if args.json:
        dump_json(args.json, report)
    wc = report.get("word_count") or {}
    checks = report.get("constraint_checks") or []
    print("writing: ok=%s | main=%s | words=%s chars=%s | abstract words=%s | constraints passed %d/%d"
          % (report.get("ok"), report.get("main"), wc.get("total_words"), wc.get("chars"),
             wc.get("abstract"), len([c for c in checks if c.get("passed")]), len(checks)))
    sm = report.get("source_mapping") or {}
    nums = report.get("numbers") or {}
    print("writing: numbers verified %s/%s | unverified listed %d | citation map entries %d"
          % (nums.get("verified"), nums.get("total"), len(nums.get("unverified") or []),
             len(sm.get("citation_map") or [])))
    for chk in report.get("checks") or []:
        if not chk.get("passed"):
            print("  check failed: %s (%s)" % (chk.get("name"), chk.get("detail")))
    nums = report.get("numbers") or {}
    if nums.get("unverified"):
        print("  unverified numbers: " + ", ".join(str(u.get("number")) for u in nums["unverified"][:12]))
    if report.get("main") is None:
        print("  note: " + str(report.get("reason")))
    return EXIT_OK if report.get("ok") else EXIT_FAIL


def cmd_run(args):
    out = Path(args.output)
    result_path = out / "result.json"
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print("error: cannot create output directory (" + type(exc).__name__ + ")", file=sys.stderr)
        return EXIT_INPUT
    case = {}
    case_error = None
    case_path = Path(args.case)
    if case_path.is_file():
        try:
            case = load_json(case_path)
            if not isinstance(case, dict):
                case_error = "case JSON root is not an object"
                case = {}
        except (ValueError, OSError) as exc:
            case_error = "case JSON could not be parsed: " + str(exc)[:120]
            case = {}
    else:
        case_error = "case file was not found: " + case_path.name
    try:
        emit_result(case, early=True, out_path=str(result_path))
    except Exception as exc:
        try:
            dump_json(result_path, {"schema": "writing-latex/result/1", "case_id": "unknown",
                                    "status": "partial", "note": "early honest partial result",
                                    "error": type(exc).__name__})
        except Exception:
            pass
    try:
        result = _run_pipeline(args, case, out, case_path, case_error)
    except Exception as exc:
        msg = "pipeline stopped unexpectedly: " + type(exc).__name__ + ": " + str(exc)[:180]
        try:
            result = emit_result(case, failure=msg, out_path=str(result_path),
                                 extra_artifacts=["report.md"])
            try:
                (out / "report.md").write_text(render_report(result), encoding="utf-8", newline="\n")
            except OSError:
                pass
        except Exception:
            print("error: " + msg, file=sys.stderr)
            return EXIT_FAIL
        print("run: " + msg, file=sys.stderr)
    fill = result.get("contract_fill") or {"filled": 0, "total": 0, "missing": []}
    print("run: status %s | gate %s | contract %d/%d | changes %s | verify %s"
          % (result.get("status"), (result.get("summary") or {}).get("gate"),
             fill["filled"], fill["total"], len(result.get("changes") or []),
             (result.get("verification") or {}).get("ok")))
    comp = result.get("compile") or {}
    print("run: compile attempted=%s succeeded=%s engine=%s reason=%s"
          % (comp.get("attempted"), comp.get("succeeded"), comp.get("engine_used") or comp.get("engine"),
             comp.get("reason")))
    wr = result.get("writing") or {}
    if wr:
        print("run: writing ok=%s words=%s constraints=%d unverified_numbers=%d"
              % (wr.get("ok"), (wr.get("word_count") or {}).get("total_words"),
                 len(wr.get("constraint_checks") or []),
                 len(((wr.get("numbers") or {}).get("unverified")) or [])))
    for item in (result.get("manual_review") or [])[:8]:
        print("  manual: %s %s:%s %s" % (item.get("code"), item.get("file"), item.get("line"),
                                         str(item.get("message"))[:110]))
    print("run: wrote result.json for case %s" % result.get("case_id"))
    for name in fill.get("missing") or []:
        print("  unfilled field: " + name + " (patch later with: latexcheck fill --fields fields.json)")
    if (result.get("issues") or []) and any(i.get("severity") == "error" for i in result.get("issues") or []):
        print("run: fix the remaining errors in the output repaired/ directory, then rerun the same command "
              "(edits are adopted, re-audited, compiled and reported)")
    return EXIT_OK


def build_parser():
    p = argparse.ArgumentParser(prog="latexcheck",
                                description="Offline LaTeX preflight, repair, log attribution and result emission.")
    sub = p.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("run", help="harness entry: discover inputs, audit, repair, log, plan, emit result.json")
    sp.add_argument("--case", default="/input/case.json")
    sp.add_argument("--task", default="/input/task.md")
    sp.add_argument("--output", default="/app/output")
    sp.add_argument("--work", default="/app/work")
    sp.add_argument("--project", help="override discovery and use this project directory")
    sp.add_argument("--spec")
    sp.add_argument("--main")
    sp.add_argument("--log")
    sp.add_argument("--fields")
    sp.add_argument("--no-compile", action="store_true")
    sp.add_argument("--compile-timeout", type=int, default=60)
    sp.add_argument("--input-dir", help="additional directory to search for case materials")
    sp.set_defaults(func=cmd_run)
    sp = sub.add_parser("fill", help="patch explicit values into result.json and recompute honest fill/status")
    sp.add_argument("--result", default="/app/output/result.json")
    sp.add_argument("--fields", required=True)
    sp.set_defaults(func=cmd_fill)
    sp = sub.add_parser("brief", help="digest of case.json, task, project, materials and constraints")
    sp.add_argument("--case", default="/input/case.json")
    sp.add_argument("--task", default="/input/task.md")
    sp.add_argument("--input-dir")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_brief)
    sp = sub.add_parser("compose", help="render a LaTeX project from a structured JSON plan")
    sp.add_argument("--plan", required=True)
    sp.add_argument("--out", default="/app/output/repaired")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_compose)
    sp = sub.add_parser("writing", help="check length, template, citation and number provenance")
    sp.add_argument("--project", required=True)
    sp.add_argument("--main")
    sp.add_argument("--spec")
    sp.add_argument("--materials")
    sp.add_argument("--case")
    sp.add_argument("--task")
    sp.add_argument("--json")
    sp.set_defaults(func=cmd_writing)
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
    except Exception as exc:
        print("error: unexpected " + type(exc).__name__, file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
