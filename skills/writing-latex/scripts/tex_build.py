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
_WRAPPER_KEYS = {"fields", "required", "properties", "schema", "format", "description",
                 "type", "title", "additionalproperties", "definitions", "defs", "items",
                 "examples", "optional", "notes"}
_CORE_KEYS = ("schema", "status", "verification", "changes", "case_id")
LIMITATIONS = [
    "Static analysis only: compilation is unverified unless a compiler log is supplied (log command) or the runtime has a TeX toolchain that ran the build plan.",
    "Package and command tables cover common LaTeX packages; unlisted commands or environments raise advisory issues that may be false positives.",
    "Repairs are deliberately narrow (six reversible fix rules: duplicate package removal, cleveref reordering, missing package insertion, appended end-of-document, and escaping raw underscore/caret and ampersand text); structural, math, table and reference errors are reported with file and line for manual editing. New manuscripts can also be authored from a structured plan (compose) and reviewed with writing checks.",
    "Log parsing handles classic and -file-line-error output; hard-wrapped lines are joined at 79 characters and unusual multi-file jobnames may need manual inspection.",
]


def _contract_fields(value, warnings, source):
    fields = []
    if isinstance(value, dict):
        low = {str(k).lower(): k for k in value}
        wrapperish = bool(value) and all(str(k).lower() in _WRAPPER_KEYS for k in value)
        if wrapperish and any(k in low for k in ("fields", "required", "properties", "optional")):
            for key in ("fields", "properties", "required", "optional"):
                if key in low:
                    fields += _contract_fields(value[low[key]], warnings, source + "." + key)
            return fields
        if isinstance(low.get("properties"), dict):
            for key in low["properties"]:
                fields.append(str(key))
            req = value.get(low.get("required")) if "required" in low else None
            if isinstance(req, list):
                for name in req:
                    if isinstance(name, str) and name.strip():
                        fields.append(name.strip())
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
        if "/" in value or "\\" in value:
            warnings.append("contract value in " + source + " looks like a path, not a field list")
            return []
        return [p.strip() for p in value.replace(";", ",").split(",") if p.strip()]
    warnings.append("unsupported contract value in " + source)
    return fields


def extract_contract(case):
    warnings = []
    if not isinstance(case, dict):
        return {"case_id": "unknown", "fields": [], "source": None, "warnings": ["case is not a JSON object"]}
    pools = [case]
    for key in ("case", "task", "input", "data", "instance", "problem"):
        val = case.get(key)
        if isinstance(val, dict) and val not in pools:
            pools.append(val)
    for pool in list(pools):
        for key in ("case", "input", "data"):
            val = pool.get(key)
            if isinstance(val, dict) and val not in pools:
                pools.append(val)
    case_id = None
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
        for pool in pools:
            if key in pool and pool[key] is not None:
                cand = _contract_fields(pool[key], warnings, key)
                if cand:
                    source = key
                    fields = cand
                    break
        if fields:
            break
    seen, uniq = set(), []
    for f in fields:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return {"case_id": case_id or "unknown", "fields": uniq, "source": source, "warnings": warnings}


def build_references_report(audit):
    info = (audit or {}).get("info") or {}
    issues = (audit or {}).get("issues") or []

    def detail(item):
        return item.get("detail") or item.get("extra") or {}

    def entries(*codes):
        out = []
        for item in issues:
            if item.get("code") in codes:
                extra = detail(item)
                out.append({"id": item.get("id"), "code": item.get("code"),
                            "severity": item.get("severity"), "file": item.get("file"),
                            "line": item.get("line"), "message": item.get("message"),
                            "key": extra.get("key"), "keys": extra.get("keys")})
        return out

    cites = [c for c in info.get("cites") or [] if c.get("key") and c.get("key") != "*"]
    refs = info.get("refs") or []
    labels = info.get("labels") or []
    bibs = info.get("bib_entries") or []
    unused_bib = sorted({k for item in issues if item.get("code") == "BIB_ENTRIES_UNUSED"
                         for k in (detail(item).get("keys") or [])})
    unused_labels = sorted({str(detail(item).get("key")) for item in issues
                            if item.get("code") == "LABEL_UNUSED" and detail(item).get("key")})
    undefined_citations = entries("CITE_UNDEFINED")
    undefined_references = entries("REF_UNDEFINED")
    duplicate_labels = entries("LABEL_DUPLICATE")
    duplicate_bib_keys = entries("BIB_DUPLICATE_KEY")
    missing_bib = entries("BIB_MISSING")
    return {
        "schema": "writing-latex/references/1",
        "bib_files": list(info.get("bib_files") or []),
        "bib_entry_count": len(bibs),
        "bib_keys": sorted({str(b["key"]) for b in bibs if b.get("key")}),
        "bibitems": list(info.get("bibitems") or []),
        "citation_count": len(cites),
        "citation_keys": sorted({str(c["key"]) for c in cites}),
        "label_count": len(labels),
        "label_keys": sorted({str(l["key"]) for l in labels if l.get("key")}),
        "ref_count": len(refs),
        "ref_keys": sorted({str(r["key"]) for r in refs if r.get("key")}),
        "undefined_citations": undefined_citations,
        "undefined_references": undefined_references,
        "duplicate_labels": duplicate_labels,
        "duplicate_bib_keys": duplicate_bib_keys,
        "missing_bib_files": missing_bib,
        "unused_bib_entries": unused_bib,
        "unused_labels": unused_labels,
        "consistent": not (undefined_citations or undefined_references or duplicate_labels
                           or duplicate_bib_keys or missing_bib),
    }


def auto_fill(name, ctx):
    n = re.sub(r"[^a-z0-9]", "", name.lower())
    if not n:
        return None, False

    def has(*words):
        return any(w in n for w in words)

    def value(key):
        v = ctx.get(key)
        return v, v is not None

    def writing():
        return ctx.get("writing")

    if n in ("caseid", "instanceid", "taskid"):
        return ctx["case_id"], True
    if n in ("main", "mainfile", "mainfilename", "maintexname", "mainrel", "mainpath"):
        mf = ctx.get("main_file")
        return (mf, True) if mf else (None, False)
    if has("manualreview", "needsmanual", "humanreview", "manualfix", "needsreview", "tbd") or n in (
            "manual", "remainingissues", "todos"):
        return ctx["manual_review"], True
    if has("uncertainty", "limitation", "caveat", "risk", "assumption", "openquestion", "unresolved"):
        return ctx["uncertainty"], True
    if has("verif", "selftest", "checkresult", "validation", "qualitycheck", "selfcheck",
           "selfassess", "qualityreport", "validationreport") or n in ("checks", "qa"):
        return ctx["verification"], True
    if has("handedit", "adopted", "manualpatch", "manualdiff", "manualedit", "humanedit"):
        return value("hand_edits")
    if has("change", "modification", "diff", "editlog", "patch", "delta", "revision",
           "editrecord", "editsummary", "editslist", "appliedchange") or n in ("edits", "changeslist"):
        return ctx["changes"], True
    if has("path") and has("tex", "latex", "manuscript", "draft", "document", "main"):
        mtp = ctx.get("main_tex_path")
        return (mtp, True) if mtp else (None, False)
    tex_exact = ("tex", "latex", "maintex", "finaltex", "fixedtex", "repairedtex", "latexsource",
                 "texsource", "sourcecode", "document", "manuscript", "article", "paper", "draft",
                 "content", "code", "finaldocument", "fixeddocument", "revisedtex", "outputtex",
                 "manuscripttex", "articletex", "drafttex", "papertex", "documenttex", "texcontent",
                 "latexcontent", "deliverabletex", "deliveredtex", "authoredtex", "cleantex",
                 "finalmanuscript", "cleanmanuscript", "texfilecontent", "manuscriptsource")
    if n in tex_exact or has("texsource", "latexcode", "finaldocument", "maindocument",
                             "manuscripttex", "articletex", "drafttex", "papertex", "documenttex",
                             "deliverabletex", "deliveredtex", "authoredtex", "revisedtex",
                             "outputtex", "texcontent", "latexcontent", "finalmanuscript",
                             "cleanmanuscript"):
        return value("tex")
    if has("content") and has("tex", "latex", "manuscript", "article", "paper", "document",
                             "draft", "main", "final", "fixed", "repaired", "revised",
                             "authored", "delivered", "output"):
        return value("tex")
    if n.endswith("tex") and not has("report", "check", "spec", "log", "path", "file", "dir",
                                  "bib", "cite", "ref", "pdf"):
        return value("tex")
    if has("artifact", "deliverable", "outputfile", "filelist", "produced", "generatedfile",
           "outputpath", "targetfile", "createdfile", "writtenfile") or n in (
            "files", "outputs", "output"):
        return ctx["target_artifacts"], True
    if has("repair", "fixedproject", "fixedfile", "corrected", "projectdir", "fixeddir", "repaired",
           "deliveredproject", "deliveredtree", "delivereddir", "finalproject", "outputproject",
           "deliverydir"):
        return ctx["repaired"], True
    if has("log", "diagnostic", "compileroutput", "errorlog"):
        return ctx["log"], ctx["log"] is not None
    if has("reference", "citation", "bibliograph", "cite", "bib") or has("label", "crossref"):
        return value("references")
    if has("issue", "problem", "violation", "defect") or n in ("errors", "linter"):
        return value("issues")
    if n in ("warnings", "warninglist", "auditwarnings"):
        issues = ctx.get("issues")
        if issues is None:
            return None, False
        return ([i for i in issues if i.get("severity") == "warning"], True)
    if has("factsource", "sourcemap", "sourceloc", "claimmap", "citationmap", "factmap",
           "evidence", "traceab", "provenance", "sourcetrace", "attribution", "grounding",
           "numbermap", "claimsource", "factcheck", "traceability"):
        w = writing() or {}
        if w.get("source_mapping") is not None:
            return w.get("source_mapping"), True
        return ctx["sources"], True
    if has("sectionword", "wordsper", "sectionlength", "wordcount", "wordlimit", "lengthlimit",
           "wordcap", "wordbudget", "wordtotal", "totalwords", "wordsnumber", "numberofwords",
           "wordamount") and not has("check", "report", "compliance"):
        w = writing()
        if w is None:
            return None, False
        wc = w.get("word_count") or {}
        if has("section", "perchapter", "persection"):
            return w.get("sections") or [], True
        if "abstract" in n:
            return wc.get("abstract"), True
        if (has("limit", "max", "budget", "cap", "bound", "total", "number", "amount")
                or n.endswith("count") or n.endswith("counts")
                or n in ("words", "length", "wordlength", "wordcount", "wordcounts",
                         "wordlimit", "totalwords", "wordscount")):
            return wc.get("total_words"), True
        return {"total": wc.get("total_words"), "abstract": wc.get("abstract"),
                "chars": wc.get("chars"), "sections": w.get("sections") or []}, True
    if has("requirement"):
        w = writing()
        if w is None:
            return None, False
        return {"constraint_checks": w.get("constraint_checks") or [],
                "required_sections": w.get("required_sections") or [],
                "checks": w.get("checks") or []}, True
    if has("constraint", "compliance") and not has("writing"):
        w = writing()
        if w is None:
            return None, False
        if has("check"):
            return w.get("constraint_checks") or [], True
        return w, True
    if has("writingreport", "writingcheck", "constraint", "wordcount", "wordlimit", "compliance",
           "formatcheck", "templatecheck", "lengthcheck"):
        w = writing()
        return (w, True) if w is not None else (None, False)
    if has("tablelist", "figurelist", "equationlist") or n in ("tables", "figures", "equations"):
        w = writing()
        if w is None:
            return None, False
        base = "tables" if n.startswith("table") else ("figures" if n.startswith("figure") else "equations")
        return {"count": (w.get("counts") or {}).get(base),
                "locations": (w.get("source_mapping") or {}).get(base) or []}, True
    if has("title"):
        w = writing()
        if w is not None and w.get("title") is not None:
            return w.get("title"), True
        return None, False
    if n in ("language", "lang", "manuscriptlanguage"):
        w = writing()
        if w is not None and w.get("language") is not None:
            return w.get("language"), True
        return None, False
    if n in ("abstract", "abstracttext", "manuscriptabstract"):
        w = writing()
        if w is not None and w.get("abstract_text"):
            return w.get("abstract_text"), True
        return ctx["summary"], True
    if n in ("sections", "sectionlist", "sectionoutline", "outline"):
        w = writing()
        if w is None:
            return None, False
        return w.get("sections") or [], True
    if n in ("metadata", "meta", "manuscriptinfo", "documentinfo", "paperinfo", "articleinfo"):
        w = writing() or {}
        return {"main": ctx.get("main_file"), "title": w.get("title"), "language": w.get("language"),
                "word_count": w.get("word_count"), "counts": w.get("counts")}, True
    if n in ("documentclass", "documentclassname", "docclass", "classname", "documentstyle"):
        env = ctx.get("environment") or {}
        if env.get("documentclass") is not None:
            return env.get("documentclass"), True
        return None, False
    if n in ("packages", "packagelist", "requiredpackages", "usedpackages", "package"):
        plan = ctx.get("plan") or {}
        pkgs = (plan.get("toolchain") or {}).get("packages")
        if pkgs is not None:
            return pkgs, True
        return None, False
    if n in ("engineversion", "compilerversion", "texversion", "latexversion"):
        env = ctx.get("environment") or {}
        if env.get("engine_version"):
            return env.get("engine_version"), True
        return None, False
    if has("source", "inputfile") or n in ("inputs", "input", "original"):
        return ctx["sources"], True
    if has("buildplan", "plan", "reproduc", "reproduction", "rerun") or n in (
            "commands", "reproduce", "build", "buildcommand", "buildcommands", "buildsteps",
            "buildinstructions", "commandslist", "steps", "stepslist", "passes", "compilecommand",
            "compilationsteps", "howtoreproduce"):
        return ctx["plan"], ctx["plan"] is not None
    if has("compile", "buildresult", "buildstatus", "buildlog", "runstatus", "execution") or n in (
            "compiled", "pdf", "outputpdf", "compilelog"):
        v = ctx.get("compile")
        if v is not None:
            return v, True
        return ctx["log"], ctx["log"] is not None
    if n in ("pdffile", "pdfpath", "outputpdfpath", "pdffilename"):
        v = ctx.get("compile")
        if isinstance(v, dict):
            return v.get("pdf_file"), v.get("pdf_file") is not None
        return None, False
    if has("environment", "toolchain", "version", "engine", "compiler"):
        return ctx["environment"], True
    if has("status", "outcome", "state", "verdict"):
        return ctx["status"], True
    if n in ("checklist", "selfchecklist", "verificationchecklist"):
        w = writing()
        if w is not None:
            return {"writing_checks": w.get("checks") or [],
                    "verification": ctx.get("verification")}, True
        return ctx["verification"], True
    if has("summary", "overview", "notes", "rationale", "explanation", "approach", "method",
           "solution", "answer", "analysis", "description"):
        return ctx["summary"], True
    if has("result", "report"):
        return ctx["result_envelope"], True
    return None, False


def emit_result(case, audit=None, plan=None, log_report=None, repair=None, verify=None,
                fields=None, out_path=None, compiled=None, extra=None, failure=None, early=False,
                extra_artifacts=None, notes=None):
    contract = extract_contract(case if isinstance(case, dict) else {})
    warnings = list(contract["warnings"])
    explicit = dict(fields or {})
    extras = dict(extra or {})
    final_audit = audit
    final_summary = summarize(final_audit) if final_audit else None
    issues = (final_audit or {}).get("issues", [])
    manual_errors = [i for i in issues if i["severity"] == "error" and not i["fixable"]]
    fixable_left = [i for i in issues if i["fixable"]]
    verify_ok = verify.get("ok") if verify else None
    hand_info = extras.get("hand_edits")
    hand_count = hand_info.get("count") if isinstance(hand_info, dict) else 0
    reasons = []
    if failure:
        status = "blocked"
        reasons.append(str(failure))
    elif early:
        status = "partial"
        reasons.append("initial honest partial result saved before the full pipeline completed")
    elif final_audit is None:
        status = "blocked"
        reasons.append("no audit was run")
    elif final_summary["gate"] == "blocked":
        status = "blocked"
        reasons.append("%d blocking error(s) remain after automatic repair" % final_summary["counts"]["error"])
    elif verify is not None and not verify_ok:
        status = "blocked"
        reasons.append("repair verification failed")
    elif isinstance(compiled, dict) and compiled.get("attempted") and not compiled.get("succeeded"):
        status = "blocked"
        reasons.append("a real compilation was attempted but did not succeed")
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
    for name in extra_artifacts or []:
        artifacts.append(str(name))
    artifacts = sorted(set(artifacts))
    ref_report = extras.get("references")
    if ref_report is None and final_audit is not None and final_audit.get("main"):
        ref_report = build_references_report(final_audit)
    tools = {t: bool(shutil.which(t)) for t in ("pdflatex", "xelatex", "lualatex", "latexmk", "bibtex", "biber")}
    compiled_flag = None
    if isinstance(compiled, dict):
        compiled_flag = compiled.get("succeeded") if compiled.get("attempted") else None
    elif compiled is not None:
        compiled_flag = compiled
    environment = {"engine": plan.get("engine") if plan else None,
                   "engine_source": plan.get("engine_source") if plan else None,
                   "engine_version": (compiled.get("engine_version")
                                      if isinstance(compiled, dict) else None),
                   "bib_backend": plan.get("bib_backend") if plan else None,
                   "documentclass": ((final_audit or {}).get("info") or {}).get("documentclass"),
                   "tools_available": tools, "compiled": compiled_flag}
    repaired_ctx = None
    if repair:
        man = repair.get("manifest") or {}
        files_meta = man.get("files") or []
        repaired_ctx = {"path": "repaired/", "main": repair.get("main"),
                        "file_count": man.get("file_count"),
                        "modified_files": sorted(f["path"] for f in files_meta if f.get("modified")),
                        "verified": verify_ok}
    if verify is not None:
        verification = {"ran": True, "ok": bool(verify.get("ok")), "checks": verify.get("checks"),
                        "errors": verify.get("errors"), "remaining_fixable": verify.get("remaining_fixable"),
                        "introduced_errors": verify.get("introduced_errors"),
                        "pre_summary": verify.get("pre_summary"), "post_summary": verify.get("post_summary")}
        if hand_count:
            verification["hand_edits"] = True
            verification["post_hand_edit_ok"] = final_summary["gate"] != "blocked" if final_summary else None
    else:
        verification = {"ran": False, "ok": None, "reason": "repair verification was not run",
                        "audit_gate": final_summary["gate"] if final_summary else None,
                        "fixable_remaining": len(fixable_left),
                        "remaining_fixable": [{"id": i["id"], "code": i["code"], "file": i["file"], "line": i["line"]}
                                              for i in fixable_left]}
    manual_review = [{"id": i["id"], "code": i["code"], "severity": i["severity"], "file": i["file"],
                      "line": i["line"], "message": i["message"]} for i in manual_errors]
    uncertainty = []
    if notes:
        uncertainty.extend(str(n) for n in notes if str(n).strip())
    if failure:
        uncertainty.append("Pipeline stopped early: " + str(failure))
    if log_report is None:
        uncertainty.append("No compiler log was supplied, so compilation itself was not verified; run the build plan on a machine with TeX and feed the log back to the log command.")
    if isinstance(compiled, dict):
        if not compiled.get("attempted"):
            uncertainty.append("No TeX engine was available for a real build (" + str(compiled.get("reason") or "tools missing") + "); results are static-only.")
        elif not compiled.get("succeeded"):
            uncertainty.append("A real compilation was attempted and did not succeed; see compile.log_file and compile.log_summary.")
        elif not compiled.get("pdf_produced"):
            uncertainty.append("Compilation ran but no PDF output was found.")
    if manual_errors:
        uncertainty.append("%d blocking error(s) are not auto-fixable and need manual edits: %s"
                           % (len(manual_errors), ", ".join(sorted({i["code"] for i in manual_errors}))))
    if unapplied:
        uncertainty.append("%d recorded repair candidate(s) were not applied: %s"
                           % (len(unapplied), ", ".join(sorted({u.get("rule") or "?" for u in unapplied}))))
    if hand_count:
        uncertainty.append("Files in repaired/ differ from the automatic repair baseline; the differences are recorded in hand_edits.json.")
    wr_extra = extras.get("writing")
    if isinstance(wr_extra, dict) and wr_extra.get("ok") is False:
        failed_wr = [c.get("name") for c in (wr_extra.get("checks") or []) if not c.get("passed")]
        if failed_wr:
            uncertainty.append("Writing checks failed and need manual follow-up: %s"
                               % ", ".join(str(x) for x in failed_wr[:12]))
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
           "result_envelope": {"case_id": contract["case_id"], "status": status, "summary": summary},
           "references": ref_report, "issues": issues if final_audit is not None else None,
           "compile": compiled, "hand_edits": extras.get("hand_edits"), "tex": extras.get("tex"),
           "writing": extras.get("writing"),
           "main_tex_path": (("repaired/" + str((final_audit or {}).get("main")))
                             if (final_audit or {}).get("main") else None),
           "main_file": ((final_audit or {}).get("main") or None)}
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
              "contract_fields": list(contract["fields"]), "contract_warnings": warnings,
              "references": ref_report, "issues": issues if final_audit is not None else [],
              "compile": compiled}
    if failure:
        result["error"] = str(failure)
    for key, val in extras.items():
        if key == "references" or val is None:
            continue
        if key not in result:
            result[key] = val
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
    if not failure and not early and final_audit is not None:
        if any(i["code"] == "MAIN_NOT_FOUND" for i in manual_errors):
            uncertainty.append("No main LaTeX document was found in the discovered project; check that the case materials were mounted under the input directory.")
    result["status"] = status
    result["summary"]["status"] = status
    result["summary"]["reasons"] = reasons
    result["contract_warnings"] = warnings
    if missing:
        result["uncertainty"].append("Contract field(s) left null because no reliable value was available: " + ", ".join(missing))
    if out_path:
        dump_json(out_path, result)
    return result


def fill_result(result, fields):
    """Merge explicit values into an emitted result.json and recompute honest fill/status."""
    if not isinstance(result, dict):
        raise ValueError("result must be a JSON object")
    if not isinstance(fields, dict):
        raise ValueError("fields file must contain a JSON object mapping field names to values")
    warnings = list(result.get("contract_warnings") or [])
    contract_fields = list(result.get("contract_fields") or [])
    changed = []
    for name, value in fields.items():
        if name == "case_id":
            if value != result.get("case_id"):
                warnings.append("case_id is preserved; the patch value was ignored")
            continue
        if name not in contract_fields and name not in result:
            contract_fields.append(name)
            warnings.append("explicit field %r is not part of the detected contract" % name)
        result[name] = value
        changed.append(name)
    for name in contract_fields:
        if name not in result:
            result[name] = None
    missing = [f for f in contract_fields if result.get(f) is None]
    filled = [f for f in contract_fields if result.get(f) is not None]
    result["contract_fields"] = contract_fields
    result["contract_fill"] = {"total": len(contract_fields), "filled": len(filled), "missing": missing}
    result["unfilled_contract_fields"] = missing
    result["contract_warnings"] = warnings
    summary = result.get("summary") or {}
    gate = summary.get("gate")
    verification = result.get("verification") or {}
    comp = result.get("compile") or {}
    reasons = [r for r in (summary.get("reasons") or []) if "could not be filled automatically" not in str(r)]
    if result.get("error") or gate == "blocked" or (verification.get("ran") and verification.get("ok") is False):
        status = "blocked"
    elif isinstance(comp, dict) and comp.get("attempted") and not comp.get("succeeded"):
        status = "blocked"
    elif missing:
        status = "partial"
        reasons.append("%d contract field(s) are still null" % len(missing))
    elif result.get("status") == "blocked":
        status = "blocked"
    elif not gate and not summary.get("post_summary"):
        status = result.get("status") or "partial"
    else:
        status = "complete"
    result["status"] = status
    summary["status"] = status
    summary["reasons"] = reasons
    result["summary"] = summary
    uncertainty = [u for u in (result.get("uncertainty") or [])
                   if not str(u).startswith("Contract field(s) left null")]
    if missing:
        uncertainty.append("Contract field(s) left null because no reliable value was available: " + ", ".join(missing))
    result["uncertainty"] = uncertainty
    result["filled_in_this_call"] = changed
    return result


def render_report(result):
    """Render a deterministic human-readable summary for output/report.md."""
    r = result or {}
    s = r.get("summary") or {}
    lines = ["# writing-latex run report", ""]
    lines.append("- case_id: `%s`" % r.get("case_id"))
    lines.append("- status: `%s`" % r.get("status"))
    lines.append("- gate: `%s` | files scanned: %s | changes applied: %s | verify ok: %s"
                 % (s.get("gate"), s.get("files_scanned"), s.get("changes_applied"), s.get("verify_ok")))
    for reason in s.get("reasons") or []:
        lines.append("- reason: " + str(reason))
    if r.get("error"):
        lines.append("- error: " + str(r.get("error")))
    lines += ["", "## Audit", ""]
    if s.get("pre_summary"):
        c = (s["pre_summary"] or {}).get("counts") or {}
        lines.append("- before repair: errors %s, warnings %s, info %s"
                     % (c.get("error"), c.get("warning"), c.get("info")))
    if s.get("post_summary"):
        c = (s["post_summary"] or {}).get("counts") or {}
        lines.append("- after repair: errors %s, warnings %s, info %s; gate %s"
                     % (c.get("error"), c.get("warning"), c.get("info"), (s["post_summary"] or {}).get("gate")))
    lines += ["", "## Automatic changes", ""]
    changes = r.get("changes") or []
    if changes:
        for ch in changes:
            lines.append("- %s %s %s:%s" % (ch.get("id"), ch.get("rule"), ch.get("file"), ch.get("line")))
    else:
        lines.append("- none")
    lines += ["", "## Manual review", ""]
    manual = r.get("manual_review") or []
    if manual:
        for m in manual:
            lines.append("- %s:%s %s %s" % (m.get("file"), m.get("line"), m.get("code"), m.get("message")))
    else:
        lines.append("- none")
    log = r.get("log")
    lines += ["", "## Compiler log", ""]
    if isinstance(log, dict):
        c = log.get("counts") or {}
        lines.append("- errors %s (root %s, cascades %s), warnings %s; rerun suggested %s; bibliography step suggested %s"
                     % (c.get("errors"), c.get("root_errors"), c.get("cascades"), c.get("warnings"),
                        log.get("rerun_suggested"), log.get("bibtex_suggested")))
        for e in log.get("errors") or []:
            loc = "%s:%s" % (e.get("file") or "?", e.get("line") if e.get("line") is not None else "?")
            extra = " (cascade of %s)" % e.get("cascade_of") if e.get("cascade") else ""
            lines.append("- %s %s %s%s" % (e.get("id"), loc, e.get("message"), extra))
    else:
        lines.append("- no compiler log was supplied")
    plan = r.get("plan")
    lines += ["", "## Build plan", ""]
    if isinstance(plan, dict):
        lines.append("- engine: %s (%s) | bibliography: %s (%s)"
                     % (plan.get("engine"), plan.get("engine_source"), plan.get("bib_backend"), plan.get("bib_source")))
        for st in plan.get("steps") or []:
            rep = " x%s" % st.get("repeat") if st.get("repeat") else ""
            lines.append("- %s. %s: %s %s%s" % (st.get("order"), st.get("name"), st.get("tool"),
                                                " ".join(st.get("args") or []), rep))
    else:
        lines.append("- no build plan")
    refs = r.get("references")
    lines += ["", "## References", ""]
    if isinstance(refs, dict):
        lines.append("- consistent: %s | bib entries: %s | citations: %s | labels: %s | refs: %s"
                     % (refs.get("consistent"), refs.get("bib_entry_count"), refs.get("citation_count"),
                        refs.get("label_count"), refs.get("ref_count")))
        for key in ("undefined_citations", "undefined_references", "duplicate_labels",
                    "duplicate_bib_keys", "missing_bib_files"):
            items = refs.get(key) or []
            if items:
                lines.append("- %s: %s" % (key, ", ".join(str(i.get("key") or i.get("message")) for i in items[:12])))
        if refs.get("unused_bib_entries"):
            lines.append("- unused bib entries: " + ", ".join(refs["unused_bib_entries"][:12]))
    else:
        lines.append("- no reference data")
    wr = r.get("writing")
    lines += ["", "## Writing checks", ""]
    if isinstance(wr, dict):
        wc = wr.get("word_count") or {}
        nums = wr.get("numbers") or {}
        cits = wr.get("citations") or {}
        sm = wr.get("source_mapping") or {}
        lines.append("- ok: %s | language: %s | words: %s (abstract %s) | chars: %s"
                     % (wr.get("ok"), wr.get("language"), wc.get("total_words"),
                        wc.get("abstract"), wc.get("chars")))
        if wr.get("title"):
            lines.append("- title: " + str(wr.get("title")))
        for c in wr.get("constraint_checks") or []:
            lines.append("- constraint %s %s %s: observed %s, limit %s -> %s (%s)"
                         % (c.get("scope"), c.get("op"), c.get("kind"), c.get("observed"),
                            c.get("limit"), "pass" if c.get("passed") else "FAIL", c.get("source")))
        checks = wr.get("checks") or []
        failed = [c for c in checks if not c.get("passed")]
        lines.append("- checks: %d passed, %d failed" % (len(checks) - len(failed), len(failed)))
        for c in failed[:12]:
            lines.append("- failed check: %s (%s)" % (c.get("name"), c.get("detail")))
        lines.append("- numbers verified: %s/%s | citation keys: %s | undefined citations: %s"
                     % (nums.get("verified"), nums.get("total"), len(cits.get("cite_keys") or []),
                        ", ".join(cits.get("undefined") or []) or "none"))
        for u in (nums.get("unverified") or [])[:10]:
            if isinstance(u, dict):
                lines.append("- unverified number: %s" % u.get("number"))
            else:
                lines.append("- unverified number: " + str(u))
        if sm.get("materials_files"):
            lines.append("- material files: " + ", ".join(str(x) for x in sm.get("materials_files")[:12]))
        if sm.get("number_map") is not None:
            lines.append("- traceability: %d number map entries, %d citation map entries, %d section map entries"
                         % (len(sm.get("number_map") or []), len(sm.get("citation_map") or []),
                            len(sm.get("section_map") or [])))
    else:
        lines.append("- no writing report was built")
    comp = r.get("compile")
    lines += ["", "## Real compilation", ""]
    if isinstance(comp, dict):
        if comp.get("attempted"):
            lines.append("- attempted with %s: succeeded=%s pdf=%s log=%s"
                         % (comp.get("engine"), comp.get("succeeded"), comp.get("pdf_produced"), comp.get("log_file")))
            if comp.get("engine_version"):
                lines.append("- engine version: " + str(comp.get("engine_version")))
        else:
            lines.append("- not attempted: " + str(comp.get("reason")))
    else:
        lines.append("- not attempted")
    lines += ["", "## Artifacts", ""]
    for a in sorted(set(r.get("target_artifacts") or ["result.json"])):
        lines.append("- " + str(a))
    if r.get("sources"):
        lines += ["", "## Sources", ""]
        for src in r.get("sources"):
            lines.append("- " + str(src))
    lines += ["", "## Uncertainty", ""]
    for u in r.get("uncertainty") or []:
        lines.append("- " + str(u))
    return "\n".join(lines) + "\n"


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
