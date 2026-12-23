"""Build plans, result.json emission against arbitrary contracts, and naive baselines."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from latex_io import dump_json, read_text_meta, sha256_file
from tex_rules import SCHEMA_COMPARE, SCHEMA_LOG, SCHEMA_MANIFEST, SCHEMA_PLAN, SCHEMA_RESULT, normalize_spec
from tex_scan import audit_project, summarize

FONT_PACKAGES = ("fontspec", "xeCJK", "unicode-math", "mathptmx", "newtxtext", "newtxmath",
                 "lmodern", "libertine", "tgtermes", "tgheros")
BS = chr(92)


def infer_engine(report, spec=None):
    if spec and spec.get("engine"):
        return spec["engine"], "spec"
    hint = (report.get("info") or {}).get("engine_hint")
    if hint:
        return hint, "magic comment"
    pkgs = set((report.get("info") or {}).get("loaded_packages") or [])
    if pkgs & {"fontspec", "xeCJK", "unicode-math"}:
        return "xelatex", "package heuristic (fontspec/xeCJK/unicode-math need a Unicode engine)"
    return "pdflatex", "default"


def infer_bib_backend(report, spec=None):
    if spec and spec.get("bib_backend"):
        return spec["bib_backend"], "spec"
    info = report.get("info") or {}
    for p in info.get("packages") or []:
        if p.get("name") == "biblatex":
            opts = (p.get("options") or "").replace(" ", "")
            if "backend=bibtex" in opts:
                return "bibtex", "biblatex option backend=bibtex"
            if "backend=biber" in opts:
                return "biber", "biblatex option backend=biber"
            return "biber", "biblatex default backend"
    if info.get("bib_files"):
        return "bibtex", "bibliography database present"
    if info.get("bibitems"):
        return "none", "embedded thebibliography / bibitem entries"
    if [c for c in info.get("cites") or [] if c.get("cmd") != "nocite"]:
        return "bibtex", "citations without embedded bibitems"
    return "none", "no bibliography commands found"


def project_manifest(root, rels):
    root = Path(root)
    files = []
    for rel in sorted(rels):
        p = root / rel
        if p.is_file():
            files.append({"path": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    return {"schema": SCHEMA_MANIFEST, "file_count": len(files),
            "total_bytes": sum(f["bytes"] for f in files), "files": files}


def build_plan(root, main=None, spec=None):
    spec_norm = normalize_spec(spec)
    report = audit_project(str(root), main=main or spec_norm.get("main"), spec=spec_norm or None)
    return plan_from_report(root, report)


def plan_from_report(root, report):
    main_rel = report.get("main")
    if not main_rel:
        raise ValueError("no main LaTeX document found; cannot build a plan")
    info = report.get("info") or {}
    spec_norm = report.get("spec") or {}
    engine, engine_source = infer_engine(report, spec_norm)
    bib_backend, bib_source = infer_bib_backend(report, spec_norm)
    jobname = Path(main_rel).stem
    common = ["-interaction=nonstopmode", "-file-line-error"]
    steps = []

    def add(step):
        step["order"] = len(steps) + 1
        steps.append(step)

    add({"name": "diagnose", "tool": engine, "args": common + [main_rel],
         "purpose": "one pass that writes every error to " + jobname + ".log; do not add -halt-on-error here"})
    if bib_backend in ("bibtex", "biber"):
        add({"name": "bibliography", "tool": bib_backend, "args": [jobname], "depends_on": "diagnose",
             "purpose": "resolve citations via " + jobname + ".aux against " + (
                 ", ".join(info.get("bib_files") or []) or "(no database found)")})
    add({"name": "build", "tool": engine, "args": common + ["-halt-on-error", main_rel],
         "purpose": "final pass once the log is clean; stops at the first error"})
    add({"name": "resolve-references", "tool": engine, "args": common + [main_rel], "repeat": 2,
         "purpose": "rerun until the log stops suggesting a rerun or reporting undefined references"})

    flag = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}.get(engine, "-pdf")
    artifacts = [jobname + ".pdf", jobname + ".log", jobname + ".aux"]
    if bib_backend == "bibtex":
        artifacts += [jobname + ".bbl", jobname + ".blg"]
    elif bib_backend == "biber":
        artifacts += [jobname + ".bcf", jobname + ".bbl", jobname + ".blg"]
    packages = sorted(p["name"] for p in info.get("packages") or [] if p.get("name"))
    return {
        "schema": SCHEMA_PLAN, "main": main_rel, "jobname": jobname,
        "engine": engine, "engine_source": engine_source,
        "bib_backend": bib_backend, "bib_source": bib_source,
        "source_dir": str(Path(main_rel).parent) if "/" in main_rel else ".",
        "steps": steps,
        "latexmk_alternative": {"tool": "latexmk", "args": [flag] + common + [main_rel],
                                "note": "convenience wrapper for the same sequence; still read " + jobname + ".log"},
        "expected_outputs": artifacts, "final_pdf": jobname + ".pdf",
        "toolchain": {"documentclass": info.get("documentclass"), "packages": packages,
                      "font_packages": sorted(p for p in info.get("loaded_packages") or [] if p in FONT_PACKAGES)},
        "reproducibility": {
            "record_from_log": ["the first line 'This is <engine>, Version ...' pins the TeX distribution",
                                "each (file.sty / file.cls) opening in the log records package and class versions",
                                "the pass sequence above plus inputs[].sha256 pin the build"],
            "rerun_until": "no 'Rerun' warning, no undefined references or citations, labels stable",
            "pass_count_hint": len(steps),
        },
        "gate": report.get("summary"),
        "inputs": project_manifest(root, report.get("project_files") or []),
    }

_CASE_ID_KEYS = ("case_id", "id", "task_id", "caseId")
_CONTRACT_KEYS = ("output_contract", "outputs", "output", "expected_output", "expected_outputs",
                  "deliverables", "result_schema", "contract")
_WRAPPER_KEYS = {"fields", "required", "properties", "schema", "format", "description"}
_CORE_KEYS = ("schema", "status", "verification", "changes", "case_id")
LIMITATIONS = [
    "Static analysis only: compilation is unverified unless a compiler log is supplied (log command) or the runtime has a TeX toolchain that ran the build plan.",
    "Package and command tables cover common LaTeX packages; unlisted commands or environments raise advisory issues that may be false positives.",
    "Repairs are deliberately narrow (duplicate package removal, cleveref reorder, missing package insertion, missing " + BS + "end{document}); structural, math, table and reference errors are reported with file and line for manual editing.",
    "Log parsing handles classic and -file-line-error output; hard-wrapped lines are joined at 79 characters and unusual multi-file jobnames may need manual inspection.",
]


def _contract_fields(value, warnings, source):
    fields = []
    if isinstance(value, dict):
        if value and set(value.keys()) <= _WRAPPER_KEYS and any(k in value for k in ("fields", "required", "properties")):
            for key in ("fields", "required", "properties"):
                if key in value:
                    fields += _contract_fields(value[key], warnings, source + "." + key)
            return fields
        for key in value:
            fields.append(str(key))
        return fields
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                if item.strip():
                    fields.append(item.strip())
            elif isinstance(item, dict):
                nm = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if isinstance(nm, str) and nm.strip():
                    fields.append(nm.strip())
                else:
                    warnings.append("contract list item in " + source + " has no name/field/key")
            else:
                warnings.append("unsupported contract list item in " + source)
        return fields
    if isinstance(value, str):
        return [p.strip() for p in value.replace(";", ",").split(",") if p.strip()]
    warnings.append("unsupported contract value in " + source)
    return fields


def extract_contract(case):
    warnings = []
    if not isinstance(case, dict):
        return {"case_id": "unknown", "fields": [], "source": None, "warnings": ["case is not a JSON object"]}
    case_id = None
    pools = [case] + ([case["case"]] if isinstance(case.get("case"), dict) else [])
    for pool in pools:
        for key in _CASE_ID_KEYS:
            val = pool.get(key)
            if isinstance(val, (str, int)) and not isinstance(val, bool) and str(val).strip():
                case_id = str(val).strip()
                break
        if case_id:
            break
    fields, source = [], None
    for key in _CONTRACT_KEYS:
        if key in case and case[key] is not None:
            source = key
            fields = _contract_fields(case[key], warnings, key)
            if fields:
                break
    seen, uniq = set(), []
    for f in fields:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return {"case_id": case_id or "unknown", "fields": uniq, "source": source, "warnings": warnings}


def auto_fill(name, ctx):
    n = re.sub(r"[^a-z0-9]", "", name.lower())
    if not n:
        return None, False

    def has(*words):
        return any(w in n for w in words)

    if n in ("caseid",):
        return ctx["case_id"], True
    if has("manualreview", "needsmanual", "humanreview", "manualfix") or n in ("manual", "remainingissues"):
        return ctx["manual_review"], True
    if has("uncertainty", "limitation", "caveat", "risk", "assumption"):
        return ctx["uncertainty"], True
    if has("verif", "selftest", "checkresult"):
        return ctx["verification"], True
    if has("change", "modification", "diff", "editlog", "patch"):
        return ctx["changes"], True
    if has("artifact", "deliverable", "outputfile", "filelist", "produced"):
        return ctx["target_artifacts"], True
    if has("repair", "fixedproject", "fixedfile", "corrected", "projectdir"):
        return ctx["repaired"], True
    if has("source", "input", "original"):
        return ctx["sources"], True
    if has("buildplan", "plan") or n in ("commands", "reproduce", "reproducibility", "build", "buildcommand", "buildcommands", "passes"):
        return ctx["plan"], True
    if has("log", "diagnostic", "compileroutput", "compilelog"):
        return ctx["log"], True
    if has("environment", "toolchain", "version", "engine"):
        return ctx["environment"], True
    if has("status", "outcome"):
        return ctx["status"], True
    if has("summary", "overview"):
        return ctx["summary"], True
    if has("result", "report"):
        return ctx["result_envelope"], True
    return None, False


def emit_result(case, audit=None, plan=None, log_report=None, repair=None, verify=None,
                fields=None, out_path=None, compiled=None):
    contract = extract_contract(case)
    warnings = list(contract["warnings"])
    explicit = dict(fields or {})
    final_audit = audit
    final_summary = summarize(final_audit) if final_audit else None
    issues = (final_audit or {}).get("issues", [])
    manual_errors = [i for i in issues if i["severity"] == "error" and not i["fixable"]]
    fixable_left = [i for i in issues if i["fixable"]]
    verify_ok = verify.get("ok") if verify else None
    reasons = []
    if final_audit is None:
        status = "blocked"
        reasons.append("no audit was run")
    elif final_summary["gate"] == "blocked":
        status = "blocked"
        reasons.append("%d blocking error(s) remain after automatic repair" % final_summary["counts"]["error"])
    elif verify is not None and not verify_ok:
        status = "blocked"
        reasons.append("repair verification failed")
    elif repair is not None and verify is None:
        status = "partial"
        reasons.append("repairs were produced but not verified")
    else:
        status = "complete"

    changes = list(repair.get("changes") or []) if repair else []
    unapplied = list(repair.get("unapplied") or []) if repair else []
    pre_summary = summarize(repair["pre"]) if repair and repair.get("pre") else final_summary
    src_doc = final_audit if final_audit is not None else (repair.get("pre") if repair else None)
    sources = list((src_doc or {}).get("project_files") or [])
    if not sources and src_doc:
        sources = list((src_doc.get("info") or {}).get("files_scanned") or [])
    artifacts = ["result.json"]
    if repair:
        artifacts += ["changes.json", "manifest.json", "report.json", "repaired/"]
    if plan:
        artifacts.append("plan.json")
    artifacts = sorted(set(artifacts))
    tools = {t: bool(shutil.which(t)) for t in ("pdflatex", "xelatex", "lualatex", "latexmk", "bibtex", "biber")}
    environment = {"engine": plan.get("engine") if plan else None,
                   "engine_source": plan.get("engine_source") if plan else None,
                   "bib_backend": plan.get("bib_backend") if plan else None,
                   "documentclass": ((final_audit or {}).get("info") or {}).get("documentclass"),
                   "tools_available": tools, "compiled": compiled}
    repaired_ctx = None
    if repair:
        man = repair.get("manifest") or {}
        repaired_ctx = {"path": "repaired/", "main": repair.get("main"),
                        "file_count": man.get("file_count"),
                        "modified_files": sorted(k for k, v in (man.get("files") and
                                               {f["path"]: f for f in man["files"]} or {}).items() if v.get("modified")),
                        "verified": verify_ok}
    if verify is not None:
        verification = {"ran": True, "ok": bool(verify.get("ok")), "checks": verify.get("checks"),
                        "errors": verify.get("errors"), "remaining_fixable": verify.get("remaining_fixable"),
                        "introduced_errors": verify.get("introduced_errors"),
                        "pre_summary": verify.get("pre_summary"), "post_summary": verify.get("post_summary")}
    else:
        verification = {"ran": False, "ok": None, "reason": "repair verification was not run",
                        "audit_gate": final_summary["gate"] if final_summary else None,
                        "fixable_remaining": len(fixable_left),
                        "remaining_fixable": [{"id": i["id"], "code": i["code"], "file": i["file"], "line": i["line"]}
                                              for i in fixable_left]}
    manual_review = [{"id": i["id"], "code": i["code"], "severity": i["severity"], "file": i["file"],
                      "line": i["line"], "message": i["message"]} for i in manual_errors]
    uncertainty = []
    if log_report is None:
        uncertainty.append("No compiler log was supplied, so compilation itself was not verified; run the build plan on a machine with TeX and feed the log back to the log command.")
    if manual_errors:
        uncertainty.append("%d blocking error(s) are not auto-fixable and need manual edits: %s"
                           % (len(manual_errors), ", ".join(sorted({i["code"] for i in manual_errors}))))
    if unapplied:
        uncertainty.append("%d recorded repair candidate(s) were not applied: %s"
                           % (len(unapplied), ", ".join(sorted({u.get("rule") or "?" for u in unapplied}))))
    if plan:
        uncertainty.append("Engine choice (%s) comes from %s; if the template documents a different engine, trust the template." % (plan.get("engine"), plan.get("engine_source")))
    if not final_audit or not (final_audit.get("spec") or {}).get("required_sections"):
        uncertainty.append("No template spec requirements were detected, so template compliance was not checked.")
    summary = {"case_id": contract["case_id"], "gate": final_summary["gate"] if final_summary else None,
               "counts": final_summary["counts"] if final_summary else None,
               "files_scanned": final_summary["files_scanned"] if final_summary else None,
               "pre_summary": pre_summary, "post_summary": final_summary,
               "changes_applied": len(changes), "changes_unapplied": len(unapplied),
               "verify_ok": verify_ok, "reasons": reasons}
    ctx = {"case_id": contract["case_id"], "status": status, "summary": summary,
           "verification": verification, "changes": changes, "target_artifacts": artifacts,
           "repaired": repaired_ctx, "sources": sources, "plan": plan, "log": log_report,
           "environment": environment, "manual_review": manual_review, "uncertainty": uncertainty,
           "result_envelope": {"case_id": contract["case_id"], "status": status, "summary": summary}}
    values, filled, missing = {}, [], []
    for name in contract["fields"]:
        if name in explicit:
            values[name] = explicit[name]
        else:
            val, ok = auto_fill(name, ctx)
            values[name] = val if ok else None
    result = {"schema": SCHEMA_RESULT, "case_id": contract["case_id"], "status": status,
              "summary": summary, "target_artifacts": artifacts, "sources": sources,
              "changes": changes, "verification": verification, "plan": plan, "log": log_report,
              "uncertainty": uncertainty, "manual_review": manual_review, "environment": environment,
              "limitations": list(LIMITATIONS), "contract_source": contract["source"],
              "contract_fields": list(contract["fields"]), "contract_warnings": warnings}
    for name in contract["fields"]:
        if name in result:
            if name in explicit and explicit[name] != result[name] and name in _CORE_KEYS:
                warnings.append("field %r collides with a computed result key; the computed value is kept" % name)
            values[name] = result[name]
        else:
            result[name] = values[name]
        if result[name] is None:
            missing.append(name)
        else:
            filled.append(name)
    for name in explicit:
        if name not in result:
            result[name] = explicit[name]
            warnings.append("explicit field %r is not part of the detected contract" % name)
    result["contract_fill"] = {"total": len(contract["fields"]), "filled": len(filled), "missing": missing}
    result["unfilled_contract_fields"] = missing
    if missing and status == "complete":
        status = "partial"
        reasons.append("%d contract field(s) could not be filled automatically" % len(missing))
    result["status"] = status
    result["summary"]["status"] = status
    result["summary"]["reasons"] = reasons
    result["contract_warnings"] = warnings
    if missing:
        result["uncertainty"].append("Contract field(s) left null because no reliable value was available: " + ", ".join(missing))
    if out_path:
        dump_json(out_path, result)
    return result

_NAIVE_ENVS = ("document", "abstract", "table", "figure", "tabular", "equation", "align",
               "itemize", "enumerate")


def naive_static_scan(root, main_rel):
    """A plausible grep-level baseline: main file only, counts only, no line numbers."""
    text = read_text_meta(Path(root) / main_rel)["text"]
    code = "\n".join(line.split("%", 1)[0] for line in text.split("\n"))
    found = []
    for env in _NAIVE_ENVS:
        nb = len(re.findall(re.escape(BS) + "begin[{]" + re.escape(env) + "[}]", code))
        ne = len(re.findall(re.escape(BS) + "end[{]" + re.escape(env) + "[}]", code))
        if nb != ne:
            found.append({"code": "ENV_COUNT_MISMATCH", "env": env, "file": main_rel, "line": None,
                          "message": "begin/end count differs for " + env + " (%d vs %d)" % (nb, ne)})
    if code.count("$") % 2:
        found.append({"code": "DOLLAR_ODD", "file": main_rel, "line": None,
                      "message": "odd number of $ characters in the main file"})
    labels = set(re.findall(re.escape(BS) + "label[{]([^}]*)[}]", code))
    refs = re.findall(re.escape(BS) + "(?:ref|eqref|pageref|autoref|cref|Cref|vref)[{]([^}]*)[}]", code)
    for r in sorted(set(refs)):
        if r not in labels:
            found.append({"code": "REF_UNDEFINED", "key": r, "file": main_rel, "line": None,
                          "message": "reference to " + r + " has no label in the main file"})
    return found


def naive_log_scan(text):
    """Baseline log reader: stops at the first bang-error, no file, no line, no warnings."""
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if line.startswith("!"):
            return {"errors": 1, "root_errors": 1, "cascades": 0, "located_errors": 0, "warnings": 0,
                    "first_message": line[1:].strip()[:120], "files_identified": []}
    return {"errors": 0, "root_errors": 0, "cascades": 0, "located_errors": 0, "warnings": 0,
            "first_message": None, "files_identified": []}


def run_compare(root, main=None, spec=None, log_text=None):
    from tex_log import correlate_errors, parse_log
    spec_norm = normalize_spec(spec)
    audit = audit_project(str(root), main=main or spec_norm.get("main"), spec=spec_norm or None)
    main_rel = audit["main"]
    full_errors = [i for i in audit["issues"] if i["severity"] == "error"]
    full = {"static_error_count": len(full_errors),
            "located_error_count": sum(1 for i in full_errors if i.get("line")),
            "codes": sorted({i["code"] for i in full_errors}),
            "fixable_count": audit["summary"]["fixable"],
            "warning_count": audit["summary"]["counts"]["warning"],
            "files_scanned": audit["summary"]["files_scanned"]}
    naive = {"static_error_count": 0, "located_error_count": 0, "codes": [], "items": []}
    if main_rel:
        ns = naive_static_scan(root, main_rel)
        naive = {"static_error_count": len(ns),
                 "located_error_count": sum(1 for i in ns if i.get("line")),
                 "codes": sorted({i["code"] for i in ns}), "items": ns}
    log_cmp = None
    if log_text is not None:
        full_log = parse_log(log_text, audit["project_files"])
        correlate_errors(full_log, root)
        located = sum(1 for e in full_log["errors"] if e.get("file") and e.get("line"))
        verified = sum(1 for e in full_log["errors"] if e.get("line_verified"))
        naive_log = naive_log_scan(log_text)
        log_cmp = {"naive": naive_log,
                   "full": {"errors": full_log["counts"]["errors"],
                            "root_errors": full_log["counts"]["root_errors"],
                            "cascades": full_log["counts"]["cascades"],
                            "warnings": full_log["counts"]["warnings"],
                            "located_errors": located, "source_verified_errors": verified,
                            "files_identified": sorted({e["file"] for e in full_log["errors"] if e.get("file")}),
                            "warning_by_code": full_log["warning_by_code"],
                            "rerun_suggested": full_log["rerun_suggested"],
                            "bibtex_suggested": full_log["bibtex_suggested"]}}
        log_cmp["delta"] = {
            "errors_found": log_cmp["full"]["errors"] - naive_log["errors"],
            "root_causes": log_cmp["full"]["root_errors"] - naive_log["root_errors"],
            "cascades_separated": log_cmp["full"]["cascades"] - naive_log["cascades"],
            "warnings_found": log_cmp["full"]["warnings"] - naive_log["warnings"],
            "located_errors": log_cmp["full"]["located_errors"] - naive_log["located_errors"],
        }
    delta = {"static_errors_found": full["static_error_count"] - naive["static_error_count"],
             "located_errors": full["located_error_count"] - naive["located_error_count"],
             "files_scanned": full["files_scanned"] - 1}
    return {"schema": SCHEMA_COMPARE, "main": main_rel, "naive_static": naive, "full_static": full,
            "log": log_cmp, "delta": delta}
