#!/usr/bin/env python3
"""slides-paper: deterministic paper-to-academic-deck CLI (pure standard library).

Subcommands: inspect | run | verify | demo | version
Inputs: case.json (+ paper .md/.txt/.tex/.json/.pdf + optional template JSON or .pptx/.potx),
optional task.md constraints.
Outputs in --out: deck.pptx, outline.json, evidence_map.json, evidence_map.md,
version_record.json, paper_index.json, analysis.json, naive_compare.json,
render_record.json, preview.* and result.json.
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import sp_check as C
import sp_extract as E
import sp_plan as P
import sp_pptx as X
import sp_tools
import sp_tpl

VERSION = "slides-paper/1.1.0"
SKILL_DIR = os.path.dirname(HERE)
ASSETS_DIR = os.path.join(SKILL_DIR, "assets")
DECK_NAME = "deck.pptx"
OUTPUT_NAMES = ("result.json", "outline.json", "evidence_map.json", "evidence_map.md", "paper_index.json",
                "analysis.json", "naive_compare.json", "render_record.json", "version_record.json", "verify.json",
                "deck.pptx", "preview.pdf", "preview.html")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _sha_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _read_json(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def _write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _display_path(path):
    s = str(path).replace("\\", "/")
    if os.path.isabs(s) or (len(s) > 1 and s[1] == ":"):
        return s.rsplit("/", 1)[-1]
    return s


def _resolve(base_dir, rel, cwd=None):
    rel = str(rel or "")
    if not rel:
        return None
    if os.path.isabs(rel):
        return rel if os.path.isfile(rel) else None
    for base in (base_dir, cwd or os.getcwd()):
        cand = os.path.join(base, rel) if base else rel
        if os.path.isfile(cand):
            return cand
    if os.path.isfile(rel):
        return rel
    return None


def _autodiscover_case_file(case_dir, exts, exclude=()):
    if not case_dir or not os.path.isdir(case_dir):
        return None
    excl = {x.lower() for x in exclude}
    cands = []
    for fn in sorted(os.listdir(case_dir)):
        p = os.path.join(case_dir, fn)
        if not os.path.isfile(p) or fn.lower() in excl:
            continue
        if os.path.splitext(fn)[1].lower() in exts:
            cands.append(p)
    if not cands:
        return None
    pref = [p for p in cands if any(k in os.path.basename(p).lower() for k in ("paper", "manuscript", "source"))]
    return (pref or cands)[0]


def _task_text(task_arg, case, case_dir):
    def _from_path(p, display):
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read(120000), display, _sha_file(p)
        except OSError:
            return "", None, None

    if isinstance(task_arg, str) and task_arg.strip():
        if os.path.isfile(task_arg):
            return _from_path(task_arg, os.path.basename(task_arg))
        return task_arg[:120000], "(inline task)", _sha(task_arg.encode("utf-8"))
    if isinstance(case, dict):
        for k in ("task_md", "task_text", "task", "task_description", "instructions", "brief"):
            v = case.get(k)
            if isinstance(v, str) and v.strip():
                if "\n" not in v and len(v) < 260:
                    p = _resolve(case_dir, v)
                    if p:
                        return _from_path(p, os.path.basename(p))
                if "\n" in v or len(v) > 200:
                    return v[:120000], "(inline task)", _sha(v.encode("utf-8"))
    seen = set()
    for base in (case_dir, "/input"):
        if not base:
            continue
        p = os.path.abspath(os.path.join(base, "task.md"))
        if p in seen:
            continue
        seen.add(p)
        if os.path.isfile(p):
            return _from_path(p, os.path.basename(p))
    return "", None, None


_FILE_KEYS = ("files", "required_files", "artifacts", "deliverables", "output_files", "file_outputs", "attachments")


def _contract_obj(case):
    if not isinstance(case, dict):
        return None
    for key in ("output_contract", "contract", "output_spec"):
        oc = case.get(key)
        if isinstance(oc, dict):
            return oc
    return None


def _contract_file_requirements(case):
    oc = _contract_obj(case)
    if isinstance(oc, dict):
        nested = [oc.get(k) for k in ("result", "output") if isinstance(oc.get(k), dict)]
        for src in [oc] + nested:
            for key in _FILE_KEYS:
                v = src.get(key)
                if isinstance(v, list):
                    return [str(x) for x in v if isinstance(x, str) and x.strip()]
    return []


def _apply_contract_files(result, case, out_dir):
    req = _contract_file_requirements(case)
    if not req:
        return result
    present = {d.get("file") for d in (result.get("deliverables") or [])}
    missing = []
    for f in req:
        rel = f.replace("\\", "/").lstrip("/")
        if f in present or os.path.isfile(os.path.join(out_dir, rel)):
            continue
        missing.append(f)
    rep = result.setdefault("output_contract_report", {})
    rep["required_files"] = req
    rep["missing_files"] = missing
    if missing:
        result.setdefault("uncertainty", []).append(
            {"code": "contract_file_missing", "detail": "output files required by output_contract were not produced: " + ", ".join(missing[:8])})
    return result


def _unc(codes, code, detail):
    codes.append({"code": code, "detail": str(detail)[:300]})


def _base_limitations():
    return ["Mainline roles, claims and bullets are selected by deterministic extractive heuristics (cue phrases, section bias, numeric/unit tokens); they are not a semantic proof of the paper's argument.",
            "Condensation removes clauses but never rewrites numbers, units or hedges; omitted clauses are marked with an ellipsis and can be inspected through the recorded spans.",
            "Figures and tables are referenced by caption/panel text and locators only; images are not extracted, re-plotted or embedded, and no experiment was re-run.",
            "PPTX layout is generated from the template spec, an adapted starting deck, or by preserving a supplied .pptx/.potx package; visual overflow is estimated from font metrics, so open the deck in Office for final typographic polish.",
            "When no external office renderer is available, preview.pdf is drawn by the builtin layout renderer from outline and template geometry; it is a layout-level preview, not a Microsoft Office render.",
            "Speaker notes are scripted from the outline and locators, not generated from an external model; review them for your own audience and time limit before presenting."]


_INPUT_BUCKETS = ("input", "inputs", "case_input", "materials", "files", "assets")
_PAPER_KEYS = ("paper", "paper_path", "paper_file", "paper_pdf", "manuscript", "pdf", "article", "source")
_INLINE_KEYS = ("paper_text", "paper_markdown", "paper_content", "paper_inline", "paper_md", "manuscript_text")
_TEMPLATE_KEYS = ("template", "template_path", "template_json", "template_file", "template_spec")
_DECK_KEYS = ("template_pptx", "pptx_template", "starting_deck", "starting_slides", "starter_pptx", "starter_deck",
              "base_pptx", "template_deck", "deck_template")


def _case_lookup(case, keys):
    """Resolve an input field from the case root or from a nested input bucket."""
    if not isinstance(case, dict):
        return None, None
    for k in keys:
        v = case.get(k)
        if v is not None and v != "":
            return v, k
    for b in _INPUT_BUCKETS:
        sub = case.get(b)
        if isinstance(sub, dict):
            for k in keys:
                v = sub.get(k)
                if v is not None and v != "":
                    return v, b + "." + k
    return None, None


def run_pipeline(case_path, out_dir, overrides=None, renderer="auto", template_pptx=None, task_text=None):
    overrides = dict(overrides or {})
    if template_pptx:
        overrides["template_pptx"] = template_pptx
    out_dir = os.path.abspath(out_dir or ".")
    os.makedirs(out_dir, exist_ok=True)
    uncertainty = []
    changes = []
    sources = {}
    case_id = "unknown-case"
    case = None
    case_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else ""
    if not case_path or not os.path.isfile(case_path):
        return _fail(out_dir, case_id, "needs_input", "case_missing", "case file not found", uncertainty, changes, sources)
    try:
        case = _read_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case root is not a JSON object")
    except Exception as exc:
        return _fail(out_dir, case_id, "needs_input", "case_invalid_json", type(exc).__name__ + ": case file is not valid JSON", uncertainty, changes, sources)
    case_id = str(case.get("case_id") or case.get("id") or os.path.splitext(os.path.basename(case_path))[0])
    sources["case"] = {"file": os.path.basename(case_path), "sha256": _sha_file(case_path)}
    paper_arg, _ = _case_lookup(case, _PAPER_KEYS)
    paper_path = _resolve(case_dir, paper_arg) if isinstance(paper_arg, str) else None
    paper_display = _display_path(paper_arg) if isinstance(paper_arg, str) else ""
    _inline, _ = _case_lookup(case, _INLINE_KEYS)
    inline_text = _inline if isinstance(_inline, str) else None
    if not paper_path:
        found = _autodiscover_case_file(case_dir, (".md", ".txt", ".tex", ".pdf", ".json"),
                                        exclude=set(OUTPUT_NAMES) | {"case.json", "task.md", "template.json"})
        if found and not inline_text:
            paper_path = found
            paper_arg = os.path.basename(found)
            paper_display = os.path.basename(found)
            changes.append({"code": "paper_auto_discovered", "file": paper_display})
            _unc(uncertainty, "paper_auto_discovered", "case did not name a paper file; used the only plausible paper source in the case directory: " + paper_display)
        elif not inline_text:
            return _fail(out_dir, case_id, "needs_input", "paper_missing", "paper file not found next to case or in cwd, and no inline paper_text was given", uncertainty, changes, sources, case=case)
    tpl_spec, _ = _case_lookup(case, _TEMPLATE_KEYS)
    tpl_path = None
    tpl_kind = "default"
    tpl_display = ""
    tpl_sha = ""
    tpl_obj = {}
    tpl_is_pptx = isinstance(tpl_spec, str) and os.path.splitext(tpl_spec.strip())[1].lower() in (".pptx", ".potx")
    tpl_defaulted_pending = False
    if tpl_is_pptx:
        tpl_path = _resolve(case_dir, tpl_spec)
        if tpl_path:
            tpl_display = _display_path(tpl_spec)
            tpl_sha = _sha_file(tpl_path)
        else:
            _unc(uncertainty, "template_missing", "template pptx referenced by case was not found; built-in default layout used")
            changes.append({"code": "template_pptx_missing_fallback"})
    elif isinstance(tpl_spec, str) and tpl_spec.strip():
        tpl_path = _resolve(case_dir, tpl_spec)
        if not tpl_path:
            _unc(uncertainty, "template_missing", "template JSON referenced by case was not found; built-in default template spec used")
            changes.append({"code": "template_json_missing_fallback"})
        else:
            try:
                tpl_obj = _read_json(tpl_path)
                if not isinstance(tpl_obj, dict):
                    raise ValueError("template root is not an object")
                tpl_kind = "json"
                tpl_display = _display_path(tpl_spec)
                tpl_sha = _sha_file(tpl_path)
            except Exception as exc:
                tpl_obj = {}
                _unc(uncertainty, "template_invalid_json", type(exc).__name__ + ": template JSON could not be parsed; built-in default template spec used")
                changes.append({"code": "template_json_invalid_fallback"})
    elif isinstance(tpl_spec, dict):
        tpl_obj = tpl_spec
        tpl_kind = "inline"
        tpl_display = "(inline in case)"
        tpl_sha = _sha(json.dumps(tpl_obj, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    else:
        tpl_obj = {}
        tpl_defaulted_pending = True
    _deck, _ = _case_lookup(case, _DECK_KEYS)
    paper_pptx_arg = overrides.get("template_pptx") or _deck
    if not paper_pptx_arg and tpl_is_pptx and tpl_path:
        paper_pptx_arg = tpl_spec
    if not paper_pptx_arg:
        found_t = _autodiscover_case_file(case_dir, (".pptx", ".potx"), exclude=set(OUTPUT_NAMES) | {"case.json", "task.md"})
        if found_t:
            paper_pptx_arg = os.path.basename(found_t)
            changes.append({"code": "template_pptx_auto_discovered", "file": os.path.basename(found_t)})
    baseline = None
    baseline_pptx_path = _resolve(case_dir, paper_pptx_arg) if isinstance(paper_pptx_arg, str) else None
    baseline_error = None
    if isinstance(paper_pptx_arg, str) and paper_pptx_arg.strip():
        if not baseline_pptx_path:
            baseline_error = {"code": "pptx_template_missing"}
        else:
            try:
                baseline = X.read_pptx_baseline(baseline_pptx_path)
                tpl_kind = "pptx-baseline"
                if not tpl_display:
                    tpl_display = _display_path(paper_pptx_arg)
                if not tpl_sha:
                    tpl_sha = baseline.get("sha256") or _sha_file(baseline_pptx_path)
            except X.BaselineError as exc:
                baseline_error = {"code": exc.code, "detail": exc.detail}
            except Exception as exc:
                baseline_error = {"code": "pptx_baseline_unreadable", "detail": type(exc).__name__}
    if baseline_error:
        _unc(uncertainty, baseline_error["code"], "starting deck/template could not be used; fell back to template spec / built-in layout (" + str(baseline_error.get("detail", "")) + ")")
        changes.append({"code": "template_pptx_fallback", "reason": baseline_error["code"]})
    if tpl_defaulted_pending and baseline is None:
        _unc(uncertainty, "template_defaulted", "no template or starting deck usable from case; built-in default 16:9 spec used")
    if baseline is not None and not (isinstance(tpl_obj, dict) and isinstance(tpl_obj.get("placeholders"), dict) and tpl_obj.get("placeholders")):
        _derived = dict(tpl_obj) if isinstance(tpl_obj, dict) else {}
        _bph = {}
        for _k, _v in (baseline.get("boxes") or {}).items():
            if isinstance(_v, dict):
                _bph[_k] = dict(_v)
        if "pagenum" in _bph and "footer" not in _bph:
            _bph["footer"] = dict(_bph["pagenum"])
        _derived["placeholders"] = _bph
        if not _derived.get("slide_width_emu") and baseline.get("slide_width_emu"):
            _derived["slide_width_emu"] = baseline["slide_width_emu"]
        if not _derived.get("slide_height_emu") and baseline.get("slide_height_emu"):
            _derived["slide_height_emu"] = baseline["slide_height_emu"]
        tpl_obj = _derived
    template = P.resolve_template(tpl_obj, tpl_kind, tpl_display, tpl_sha)
    if baseline is not None:
        template["baseline"] = {"name": baseline.get("name"), "sha256": baseline.get("sha256"), "layout_names": baseline.get("layout_names", []),
                                "layouts_count": baseline.get("layouts_count", 0), "slides_count": baseline.get("slides_count", 0), "gaps": baseline.get("gaps", [])}
        sources["template_pptx"] = {"file": baseline.get("name"), "sha256": baseline.get("sha256")}
    _geo0 = X.compute_geometry(template, baseline)
    template["fonts"] = _geo0["fonts"]
    template["colors"] = dict(_geo0["colors"])
    _risky = sorted({f for f in template["fonts"].values() if f and f not in P.SAFE_FONTS})
    template["font_risky"] = _risky
    template["font_substitution_risk"] = "high" if _risky else "low"
    if _risky:
        _unc(uncertainty, "font_substitution_risk", "fonts not in the safe list may be substituted by the viewer: " + ", ".join(_risky))
    for g in template.get("gaps", []):
        _unc(uncertainty, g.get("code", "template_gap"), "required template placeholder missing: " + str(g.get("slot")) + " (layout synthesized from defaults)")
    if baseline is not None:
        for g in baseline.get("gaps", []):
            _unc(uncertainty, g.get("code", "baseline_gap"), "starting deck placeholder missing: " + str(g.get("slot")) + " (template spec/default used for that slot)")
        changes.append({"code": "template_pptx_adapted", "baseline": baseline.get("name"), "slots": sorted((baseline.get("boxes") or {}).keys()),
                        "fonts": {k: v for k, v in (baseline.get("fonts") or {}).items() if v}, "colors": baseline.get("colors")})
    if template.get("gaps"):
        changes.append({"code": "template_gaps_recorded", "count": len(template.get("gaps"))})
    load = None
    if paper_path:
        try:
            load = E.load_paper_source(paper_path)
        except E.LoadError as exc:
            if exc.code in ("pdf_text_unavailable", "pdf_naive_weak"):
                env = sp_tools.discover_environment(case_dir)
                try:
                    txt, eng = sp_tools.extract_pdf_text(paper_path, env, out_dir, timeout=90)
                except Exception:
                    txt, eng = "", ""
                if txt and len(txt.strip()) >= 80:
                    load = {"text": E.norm_text(txt), "encoding": eng or "pdf-tool", "parse_mode": "pdf_tool",
                            "pdf_info": {"tool": eng or "pdf-text-tool"}, "notes": []}
                    changes.append({"code": "pdf_text_tool_used", "engine": eng or "pdf-text-tool"})
                    _unc(uncertainty, "pdf_text_tool_used", "naive PDF text extraction was insufficient; text was obtained with the discovered environment pdf-text tool")
            if load is None:
                return _fail(out_dir, case_id, "needs_input", exc.code, str(exc)[:200], uncertainty, changes, sources, template, case=case)
        except OSError as exc:
            return _fail(out_dir, case_id, "needs_input", "paper_unreadable", type(exc).__name__, uncertainty, changes, sources, template, case=case)
        if load is not None and load.get("parse_mode") == "pdf_naive" and E.text_quality(load.get("text") or "") < 0.65:
            env = sp_tools.discover_environment(case_dir)
            try:
                txt, eng = sp_tools.extract_pdf_text(paper_path, env, out_dir, timeout=90)
            except Exception:
                txt, eng = "", ""
            if txt:
                q_new = E.text_quality(E.norm_text(txt))
                q_old = E.text_quality(load.get("text") or "")
                if q_new > q_old + 0.05:
                    load = {"text": E.norm_text(txt), "encoding": eng or "pdf-tool", "parse_mode": "pdf_tool",
                            "pdf_info": load.get("pdf_info"), "notes": []}
                    changes.append({"code": "pdf_text_tool_used", "engine": eng or "pdf-text-tool"})
                    _unc(uncertainty, "pdf_text_tool_used", "naive PDF text extraction was weaker than the discovered environment pdf-text tool; the tool text was used")
        paper_display = paper_display or _display_path(paper_arg) if isinstance(paper_arg, str) else os.path.basename(paper_path)
        source_name = os.path.basename(paper_path)
    else:
        txt = E.norm_text(inline_text or "")
        if not txt.strip():
            return _fail(out_dir, case_id, "needs_input", "paper_empty", "inline paper_text is empty", uncertainty, changes, sources, template, case=case)
        mode = "markdown" if ("\n#" in txt or txt.lstrip().startswith("#")) else "text"
        load = {"text": txt, "encoding": "utf-8-inline", "parse_mode": mode, "pdf_info": None,
                "notes": ["inline paper_text from case.json was used because no paper file was found"]}
        paper_display = "(inline paper_text)"
        source_name = "inline_paper"
        changes.append({"code": "paper_inline_text_used"})
    sources["paper"] = {"file": source_name, "path": paper_display, "sha256": _sha(load["text"].encode("utf-8")),
                        "parse_mode": load["parse_mode"], "encoding": load["encoding"], "chars": len(load["text"])}
    for nt in load.get("notes") or []:
        _unc(uncertainty, "extraction_note", nt)
    sources["template"] = {"name": template.get("name"), "source_kind": tpl_kind, "file": tpl_display, "sha256": tpl_sha}
    index = E.build_index(load, source_name, paper_display)
    t_text, t_display, t_sha = _task_text(task_text, case, case_dir)
    if t_display:
        sources["task_md"] = {"file": t_display, "sha256": t_sha, "chars": len(t_text)}
    constraints = P.resolve_constraints(case, template, overrides, task_text=t_text)
    outline, evmap = P.build_outline(index, constraints, template, case)
    pptx_writer = "synthetic"
    if baseline is not None and baseline_pptx_path:
        try:
            data, info = sp_tpl.build_from_template(outline, template, baseline_pptx_path, baseline)
            pptx_writer = "template_preserved"
            changes.append({"code": "template_pptx_preserved", "template_sha256": info.get("template_sha256"),
                            "layouts": info.get("layouts"), "preserved_parts": info.get("preserved_parts"),
                            "preserved_media": info.get("preserved_media"), "preserved_theme": info.get("preserved_theme")})
        except sp_tpl.TemplateError as exc:
            _unc(uncertainty, "template_preserve_failed", "preserving template package failed (%s); fell back to synthetic OOXML writer" % str(exc)[:80])
            changes.append({"code": "template_pptx_fallback", "reason": "preserve_failed:" + str(exc)[:60]})
            data, info = X.render_pptx(outline, template, baseline)
        except Exception as exc:
            _unc(uncertainty, "template_preserve_failed", "unexpected template writer error (%s); fell back to synthetic OOXML writer" % type(exc).__name__)
            changes.append({"code": "template_pptx_fallback", "reason": "writer_error:" + type(exc).__name__})
            data, info = X.render_pptx(outline, template, baseline)
    else:
        data, info = X.render_pptx(outline, template, baseline)
    info.setdefault("template_mode", "synthetic")
    info["pptx_writer"] = pptx_writer
    pptx_path = os.path.join(out_dir, DECK_NAME)
    with open(pptx_path, "wb") as fh:
        fh.write(data)

    render_record = C.render_previews(outline, template, pptx_path, out_dir, renderer=renderer, case_dir=case_dir)
    render_record["pptx"] = {"file": DECK_NAME, "sha256": info["sha256"], "size_bytes": info["size_bytes"], "slide_count": info["slide_count"],
                             "notes_count": info["notes_count"], "fonts": info["fonts"], "fonts_used": info["fonts_used"],
                             "font_risky": info["font_risky"], "font_substitution_risk": info["font_substitution_risk"],
                             "layouts": info["layouts"], "sizes_pt": info["sizes_pt"], "mins_pt": info["mins_pt"], "colors": info["colors"],
                             "geometry": info["geometry"], "overflow_slots": info["overflow_slots"], "warnings": info["warnings"],
                             "placeholder_mode": info["placeholder_mode"], "deterministic": True,
                             "template_mode": info.get("template_mode"), "pptx_writer": pptx_writer,
                             "template_sha256": info.get("template_sha256"), "layout_parts_count": info.get("layout_parts_count"),
                             "preserved_parts": info.get("preserved_parts"), "preserved_media": info.get("preserved_media"),
                             "preserved_theme": info.get("preserved_theme")}
    render_record["template"] = {k: template.get(k) for k in ("name", "source_kind", "gaps", "fonts", "font_risky", "font_substitution_risk", "density", "colors", "required_placeholders", "footer_format", "baseline")}
    mode = render_record.get("mode")
    if mode == "html_fallback":
        _unc(uncertainty, "office_preview_unavailable", "no office renderer or builtin PDF renderer produced preview.pdf; preview.html is an outline-text fallback and is NOT a pixel-accurate Office render")
    elif mode == "builtin_pdf":
        _unc(uncertainty, "builtin_pdf_preview", "preview.pdf was drawn by the builtin pure-stdlib layout renderer from outline and template geometry; it is a layout-level preview, not a Microsoft Office render of the pptx")
    elif mode == "none":
        _unc(uncertainty, "preview_disabled", "no preview was produced (renderer disabled or requested office renderer unavailable)")
    if render_record.get("office_error") and renderer not in ("none", "html", "builtin"):
        _unc(uncertainty, "office_convert_error", "external office conversion failed with: " + str(render_record["office_error"]))
    for o in info.get("overflow_slots") or []:
        _unc(uncertainty, "possible_text_overflow", "page %s: text may overflow at the minimum font size in slot(s) %s" % (o.get("page"), o.get("slots")))
    for w in outline.get("warnings") or []:
        if w.get("code") == "evidence_pages_omitted_due_to_budget":
            _unc(uncertainty, "evidence_pages_omitted", "slide budget kept %d of %d evidence items" % (w.get("used", 0), w.get("available", 0)))
        elif w.get("code") == "slide_budget_truncation":
            _unc(uncertainty, "slide_budget_truncation", "slide budget forced dropping %d planned page(s)" % len(w.get("dropped") or []))
        elif w.get("code") == "slide_count_target_shortfall":
            _unc(uncertainty, "slide_count_target_shortfall", "exact slide target %s could not be met; produced %s pages" % (w.get("target"), w.get("produced")))
    for g in outline.get("mainline_gaps") or []:
        _unc(uncertainty, g.get("code", "mainline_gap"), g.get("detail", ""))
    for pg in outline.get("pages", []):
        for w in pg.get("warnings") or []:
            if str(w).startswith("schematic_illustration:"):
                _unc(uncertainty, "schematic_illustration", "%s is a schematic illustration and is disclosed as non-data on the method slide" % str(w).split(":", 1)[1])
    for d in index.get("dangling_refs") or []:
        _unc(uncertainty, "dangling_reference", "%s is mentioned in text but has no caption in the paper; it is listed honestly and never used as evidence" % d.get("label"))
    for s in index.get("supplementary_refs") or []:
        _unc(uncertainty, "supplementary_reference", "%s is a supplementary item; it is listed separately and not used as main-text evidence" % s.get("label"))
    analysis = C.analyze_paper(index, outline, evmap, template, case)
    naive = C.naive_outline(index, constraints, template, case)
    comparison = C.compare(outline, evmap, naive, constraints)
    metrics = comparison["ours"]
    for ch in outline.get("changes") or []:
        changes.append(ch)
    _write_text(os.path.join(out_dir, "paper_normalized.txt"), load["text"])
    _write_json(os.path.join(out_dir, "paper_index.json"), index)
    _write_json(os.path.join(out_dir, "outline.json"), outline)
    _write_json(os.path.join(out_dir, "evidence_map.json"), evmap)
    _write_text(os.path.join(out_dir, "evidence_map.md"), C.evidence_markdown(outline, evmap, template))
    _write_json(os.path.join(out_dir, "analysis.json"), analysis)
    _write_json(os.path.join(out_dir, "naive_compare.json"), comparison)
    _write_json(os.path.join(out_dir, "render_record.json"), render_record)
    vr_outputs = {}
    for fn in ("deck.pptx", "outline.json", "evidence_map.json", "evidence_map.md", "paper_index.json",
               "analysis.json", "naive_compare.json", "render_record.json"):
        fp = os.path.join(out_dir, fn)
        if os.path.isfile(fp):
            vr_outputs[fn] = {"sha256": _sha_file(fp), "bytes": os.path.getsize(fp)}
    for fn in sorted(os.listdir(out_dir)):
        fp = os.path.join(out_dir, fn)
        if os.path.isfile(fp) and (fn == "preview.pdf" or fn == "preview.html" or (fn.startswith("preview-") and fn.endswith(".png"))):
            vr_outputs[fn] = {"sha256": _sha_file(fp), "bytes": os.path.getsize(fp)}
    version_record = {
        "schema": "slides-paper.version-record/1", "tool": "slides-paper", "tool_version": VERSION,
        "case_id": case_id, "render_mode": mode, "template_mode": info.get("template_mode") or pptx_writer,
        "deterministic": True,
        "source": {"name": source_name, "sha256": _sha(load["text"].encode("utf-8")), "parse_mode": load["parse_mode"],
                   "encoding": load["encoding"], "chars": len(load["text"])},
        "template": {"name": template.get("name"), "source_kind": tpl_kind, "sha256": tpl_sha, "writer": pptx_writer,
                     "preserved_theme": info.get("preserved_theme"), "layouts": info.get("layouts"),
                     "layout_parts_count": info.get("layout_parts_count")},
        "constraints": {"minutes": constraints.get("minutes"), "max_slides": constraints.get("max_slides"),
                        "target_slides": constraints.get("target_slides"), "budget": constraints.get("budget"),
                        "language": outline.get("language"), "audience": constraints.get("audience"),
                        "sources": constraints.get("sources")},
        "outputs": vr_outputs,
        "changes": [c.get("code") for c in changes if isinstance(c, dict)][:64],
        "uncertainty_codes": sorted({u.get("code") for u in uncertainty if isinstance(u, dict)}),
    }
    _write_json(os.path.join(out_dir, "version_record.json"), version_record)
    verification = C.verify_all(outline, evmap, template, index, pptx_path, render_record=render_record, norm_text=load["text"], artifact_dir=out_dir)
    degrade = []
    if template.get("gaps"):
        degrade.append("template_gaps")
    if baseline is not None and (baseline.get("gaps") or baseline_error):
        degrade.append("baseline_gaps")
    if outline.get("mainline_gaps"):
        degrade.append("mainline_gaps")
    if baseline_error:
        degrade.append("baseline_error")
    if any(c.get("code") == "template_pptx_fallback" and str(c.get("reason", "")).startswith("preserve_failed") for c in changes):
        degrade.append("template_preserve_fallback")
    status = "complete" if (verification["ok"] and not degrade) else "partial"
    result = _assemble_result(case, case_id, status, out_dir, outline, evmap, render_record, verification, metrics, analysis, comparison, sources, template, uncertainty, changes, degrade, index)
    result["verification"]["degradations"] = degrade
    _apply_contract_files(result, case, out_dir)
    _write_json(os.path.join(out_dir, "result.json"), result)
    return result


def _tpl_public(template):
    if not isinstance(template, dict):
        return None
    return {k: template.get(k) for k in ("name", "source_kind", "source_sha256", "gaps", "fonts", "colors", "font_risky",
                                         "font_substitution_risk", "required_placeholders", "footer_format", "density", "baseline")}


def _fail(out_dir, case_id, status, code, detail, uncertainty, changes, sources, template=None, case=None):
    _unc(uncertainty, code, detail)
    result = {"schema": "slides-paper.result/1", "version": VERSION, "case_id": case_id, "status": status,
              "summary": "%s: %s" % (status, code), "error": {"code": code, "detail": str(detail)[:300]},
              "mainline": None, "slide_outline": None, "evidence_map": None, "render_record": None, "deliverables": [],
              "uncertainty": uncertainty, "limitations": _base_limitations(), "changes": changes,
              "verification": {"ok": False, "passed": 0, "failed": 0, "warned": 0, "total": 0, "checks": [], "failures": []},
              "metrics": None, "sources": sources, "analysis": None, "naive_comparison": None, "preview": None,
              "template": _tpl_public(template) if template else None,
              "status_detail": {"degradations": [code], "verification_failed": []}}
    _apply_contract(result, case if isinstance(case, dict) else {})
    if isinstance(case, dict):
        _apply_contract_files(result, case, out_dir)
    try:
        _write_json(os.path.join(out_dir, "result.json"), result)
    except OSError:
        pass
    return result


_CONTRACT_ALIASES = {"outline": "slide_outline", "slides": "slide_outline", "slide_outline": "slide_outline",
                     "slides_outline": "slide_outline", "outline_json": "slide_outline",
                     "outline_file": "slide_outline", "outline_path": "slide_outline",
                     "slide_outline_json": "slide_outline", "slide_outline_file": "slide_outline",
                     "slides_json": "slide_outline", "slides_file": "slide_outline", "slides_path": "slide_outline",
                     "evidence": "evidence_map", "evidence_map": "evidence_map", "evmap": "evidence_map",
                     "audit": "evidence_map", "evidence_map_json": "evidence_map",
                     "evidence_file": "evidence_map", "evidence_path": "evidence_map",
                     "evidence_json": "evidence_map", "evidence_map_file": "evidence_map",
                     "evidence_map_path": "evidence_map",
                     "compare": "naive_comparison", "naive": "naive_comparison", "naive_comparison": "naive_comparison",
                     "naive_compare": "naive_comparison", "comparison": "naive_comparison",
                     "previews": "preview", "preview": "preview", "preview_pdf": "preview", "pdf": "preview",
                     "render": "render_record", "render_record": "render_record", "render_json": "render_record",
                     "render_file": "render_record", "render_path": "render_record",
                     "verification": "verification", "checks": "verification", "template": "template",
                     "template_info": "template", "template_baseline": "template",
                     "metrics": "metrics", "stats": "metrics", "statistics": "metrics",
                     "sources": "sources", "findings": "mainline", "mainline": "mainline", "claims": "mainline",
                     "versions": "version_record", "version_record": "version_record", "version": "version_record",
                     "version_json": "version_record", "version_file": "version_record",
                     "analysis_json": "analysis", "analysis_file": "analysis",
                     "deck": "deck", "deck_file": "deck", "deck_path": "deck", "deck_json": "deck",
                     "pptx": "deck", "pptx_file": "deck", "pptx_path": "deck", "pptx_name": "deck",
                     "presentation": "deck", "presentation_file": "deck", "presentation_path": "deck",
                     "slide_deck": "deck", "editable_deck": "deck", "editable_pptx": "deck",
                     "output_deck": "deck", "output_pptx": "deck",
                     "artifacts": "deliverables", "outputs": "deliverables", "output_files": "deliverables",
                     "files": "deliverables", "produced_files": "deliverables"}
_REQ_KEYS = ("required_fields", "required", "must_include", "required_outputs", "must_have", "required_keys", "include")
_CONTRACT_META_KEYS = ("required_fields", "required", "must_include", "required_outputs", "must_have", "required_keys",
                       "include", "fields", "files", "required_files", "artifacts", "deliverables", "output_files",
                       "file_outputs", "attachments")


def _apply_contract(result, case):
    oc = _contract_obj(case)
    required = []
    preserved = []
    if isinstance(oc, dict):
        nested = None
        for key in ("result", "output", "schema"):
            if isinstance(oc.get(key), dict):
                nested = oc[key]
                break
        for src in (oc, nested):
            if not isinstance(src, dict):
                continue
            for key in _REQ_KEYS:
                if not required and isinstance(src.get(key), list):
                    required = [str(x) for x in src[key]]
            if not required and isinstance(src.get("fields"), list):
                required = [str(x) for x in src["fields"]]
            if isinstance(src.get("fields"), dict):
                for k, v in src["fields"].items():
                    result[k] = v
                    if k not in preserved:
                        preserved.append(k)
        for src, is_nested in ((oc, False), (nested, True)):
            if not isinstance(src, dict):
                continue
            for k, v in src.items():
                if k in _CONTRACT_META_KEYS:
                    continue
                if isinstance(v, dict) and k in ("result", "output", "schema"):
                    continue
                if is_nested and isinstance(v, dict):
                    continue
                if k not in result:
                    result[k] = v
                    preserved.append(k)
    elif isinstance(oc, list):
        required = [str(x) for x in oc]
    missing = []
    for name in required:
        if name in result and result[name] is not None:
            continue
        tgt = _CONTRACT_ALIASES.get(name)
        if tgt and tgt in result and result[tgt] is not None:
            result[name] = result[tgt]
        else:
            if name not in result:
                result[name] = None
            missing.append(name)
    if missing:
        result["uncertainty"].append({"code": "contract_field_unmapped", "detail": "required output_contract fields without a pipeline value: " + ", ".join(missing)})
    result["output_contract_report"] = {"required_fields": required, "all_present": not missing, "unmapped": missing,
                                        "preserved_contract_keys": preserved}
    return result


def _deliverables(out_dir):
    roles = {"deck.pptx": "editable OOXML presentation (slides + speaker notes)",
             "outline.json": "page outline with spans, quotes and notes",
             "evidence_map.json": "page-to-source evidence map and audit",
             "evidence_map.md": "human-readable evidence map with page, bullet and figure provenance",
             "version_record.json": "deterministic source/output hash and render-mode record",
             "paper_index.json": "parsed paper index with spans",
             "analysis.json": "deterministic paper analysis",
             "naive_compare.json": "metrics vs naive paragraph-dump baseline",
             "render_record.json": "render honesty record (office render, builtin layout PDF, html fallback or none)",
             "preview.html": "non-Office preview generated from outline text only",
             "preview.pdf": "PDF preview (external office render when available, otherwise builtin layout renderer)",
             "paper_normalized.txt": "normalized paper text used to re-verify quotes and numbers"}
    out = []
    for fn in sorted(os.listdir(out_dir)):
        if fn.endswith(".png") and fn.startswith("preview-"):
            role = "PNG preview rasterized from preview.pdf"
        else:
            role = roles.get(fn)
        if not role:
            continue
        p = os.path.join(out_dir, fn)
        if not os.path.isfile(p):
            continue
        out.append({"file": fn, "role": role, "bytes": os.path.getsize(p), "sha256": _sha_file(p)})
    return out


def _assemble_result(case, case_id, status, out_dir, outline, evmap, render_record, verification, metrics, analysis, comparison,
                     sources, template, uncertainty, changes, degrade, index):
    pages = outline.get("pages") or []
    cons = outline.get("constraints") or {}
    slide_outline = {"file": "outline.json", "language": outline.get("language"),
                     "budget": cons.get("budget"), "minutes": cons.get("minutes"),
                     "target_slides": cons.get("target_slides"), "max_slides": cons.get("max_slides"),
                     "slide_count_satisfied": cons.get("slide_count_satisfied"),
                     "constraint_sources": cons.get("sources") or {},
                     "audience": cons.get("audience"),
                     "pages": [{"index": pg.get("index"), "id": pg.get("id"), "kind": pg.get("kind"), "title": pg.get("title"),
                                "claim": pg.get("claim") or "", "claim_source": pg.get("claim_source"),
                                "bullets": [{"text": b.get("text"), "meta": bool(b.get("meta")), "trimmed": bool(b.get("trimmed")),
                                             "source": b.get("source"), "evidence": b.get("evidence") or []} for b in pg.get("bullets", [])],
                                "evidence": pg.get("evidence") or [],
                                "notes": pg.get("notes") or "",
                                "notes_parts": pg.get("notes_parts") or {},
                                "notes_chars": (pg.get("notes_stats") or {}).get("chars", len(pg.get("notes") or "")),
                                "notes_trigram_dup": (pg.get("notes_stats") or {}).get("trigram_dup"),
                                "footer": pg.get("footer") or "", "warnings": pg.get("warnings") or []} for pg in pages],
                     "changes": outline.get("changes") or [], "warnings": outline.get("warnings") or [],
                     "dropped_pages": outline.get("dropped_pages") or [], "mainline_gaps": outline.get("mainline_gaps") or []}
    inv = index.get("figures_tables", {})
    figs = [{"key": k, "type": e.get("type"), "kind": e.get("kind"), "label": e.get("label_en"), "label_zh": e.get("label_zh"),
             "caption_para": e.get("caption_para"), "caption_span": e.get("caption_span"),
             "panels": sorted((e.get("panels") or {}).keys()), "citations": len(e.get("mentions") or [])} for k, e in inv.items()]
    evidence_map = {"file": "evidence_map.json", "markdown": "evidence_map.md", "audit": evmap.get("audit"), "figures_tables": figs,
                    "pages": evmap.get("pages") or [],
                    "dangling_refs": evmap.get("dangling_refs") or [], "supplementary_refs": evmap.get("supplementary_refs") or [],
                    "mention_warnings": evmap.get("mention_warnings") or [], "normalization": evmap.get("normalization")}
    pv = render_record.get("pptx") or {}
    rr = {"file": "render_record.json", "mode": render_record.get("mode"), "is_office_render": render_record.get("is_office_render"),
          "office_available": render_record.get("office_available"), "office_renderer": render_record.get("office_renderer"),
          "office_ok": render_record.get("office_ok"), "office_error": render_record.get("office_error"),
          "environment": render_record.get("environment"), "previews": render_record.get("previews"),
          "slides": pv.get("slide_count"), "pptx_sha256": pv.get("sha256"),
          "template_mode": pv.get("template_mode"), "pptx_writer": pv.get("pptx_writer"),
          "layout_parts_count": pv.get("layout_parts_count"), "preserved_theme": pv.get("preserved_theme"),
          "preserved_media": pv.get("preserved_media"), "preserved_parts": pv.get("preserved_parts"),
          "notes": render_record.get("notes")}
    deck_info = {"file": "deck.pptx", "editable": True, "slide_count": pv.get("slide_count"),
                 "notes_count": pv.get("notes_count"), "sha256": pv.get("sha256"),
                 "size_bytes": pv.get("size_bytes"), "template_mode": pv.get("template_mode"),
                 "layouts": pv.get("layouts")}
    deliverables = _deliverables(out_dir)
    deliverables.append({"file": "result.json", "role": "final result object (this file)", "bytes": None, "sha256": None})
    summary = "%s: %d slides, %d/%d checks passed, preview=%s" % (status, len(pages), verification.get("passed", 0), verification.get("total", 0), render_record.get("mode"))
    result = {"schema": "slides-paper.result/1", "version": VERSION, "case_id": case_id, "status": status, "summary": summary,
              "mainline": outline.get("mainline") or {}, "slide_outline": slide_outline, "evidence_map": evidence_map,
              "deck": deck_info, "render_record": rr, "deliverables": deliverables, "uncertainty": uncertainty, "limitations": _base_limitations(),
              "changes": changes, "verification": verification, "metrics": metrics, "sources": sources,
              "analysis": {"file": "analysis.json", "paper": analysis.get("paper"), "mainline": analysis.get("mainline"),
                           "evidence_profile": analysis.get("evidence_profile"), "key_quantities": analysis.get("key_quantities"),
                           "risks": analysis.get("risks")},
              "naive_comparison": {"file": "naive_compare.json", "ours": comparison["ours"], "naive": comparison["naive"],
                                   "notes": comparison["notes"]},
              "preview": render_record.get("previews"), "template": _tpl_public(template),
              "version_record": {"file": "version_record.json", "schema": "slides-paper.version-record/1",
                                 "tool_version": VERSION, "render_mode": render_record.get("mode"),
                                 "template_mode": (render_record.get("pptx") or {}).get("template_mode")},
              "status_detail": {"degradations": degrade, "verification_failed": verification.get("failures") or []}}
    _apply_contract(result, case if isinstance(case, dict) else {})
    return result


def verify_dir(out_dir):
    out_dir = os.path.abspath(out_dir)
    try:
        outline = _read_json(os.path.join(out_dir, "outline.json"))
        evmap = _read_json(os.path.join(out_dir, "evidence_map.json"))
        rr = _read_json(os.path.join(out_dir, "render_record.json"))
        index = _read_json(os.path.join(out_dir, "paper_index.json"))
        tpl = rr.get("template") or {}
    except Exception as exc:
        return {"ok": False, "error": {"code": "artifacts_missing_or_invalid", "detail": type(exc).__name__}}
    nt = None
    np_path = os.path.join(out_dir, "paper_normalized.txt")
    if os.path.isfile(np_path):
        with open(np_path, "r", encoding="utf-8") as fh:
            nt = fh.read()
    return C.verify_all(outline, evmap, tpl, index, os.path.join(out_dir, DECK_NAME), render_record=rr, norm_text=nt, artifact_dir=out_dir)


def inspect_paper(paper_path):
    if not paper_path or not os.path.isfile(paper_path):
        return {"ok": False, "error": {"code": "paper_missing", "detail": "paper file not found"}}, 2
    try:
        load = E.load_paper_source(paper_path)
    except E.LoadError as exc:
        return {"ok": False, "error": {"code": exc.code, "detail": str(exc)[:200]}}, 2
    except OSError as exc:
        return {"ok": False, "error": {"code": "paper_unreadable", "detail": type(exc).__name__}}, 2
    idx = E.build_index(load, os.path.basename(paper_path), _display_path(paper_path))
    ml = idx.get("mainline") or {}
    secs = []
    for s in (idx.get("sections") or [])[:16]:
        nm = (s.get("title") or s.get("heading") or s.get("name") or "") if isinstance(s, dict) else str(s)
        if nm:
            secs.append(nm)
    out = {"ok": True, "title": idx.get("title"), "authors": idx.get("authors"), "language": idx.get("language"),
           "sentence_count": idx.get("sentence_count"), "sections": secs,
           "figures_tables": [{"key": k, "type": e.get("type"), "kind": e.get("kind"), "panels": sorted((e.get("panels") or {}).keys()),
                               "citations": len(e.get("mentions") or [])} for k, e in (idx.get("figures_tables") or {}).items()],
           "dangling_refs": [{"label": d.get("label"), "para_id": d.get("para_id")} for d in idx.get("dangling_refs") or []],
           "supplementary_refs": [{"label": s.get("label"), "para_id": s.get("para_id")} for s in idx.get("supplementary_refs") or []],
           "mainline_roles": [r for r in ("problem", "gap", "method", "evidence", "limitations", "conclusion") if ml.get(r)],
           "mainline_gaps": ml.get("gaps", []), "parse_mode": load.get("parse_mode")}
    return out, 0


def _summary(result):
    v = result.get("verification") or {}
    so = result.get("slide_outline")
    pages = (so.get("pages") or []) if isinstance(so, dict) else []
    return {"schema": "slides-paper.cli-summary/1", "version": VERSION, "case_id": result.get("case_id"), "status": result.get("status"),
            "summary": result.get("summary"), "pages": len(pages),
            "verification": {"ok": v.get("ok"), "passed": v.get("passed"), "failed": v.get("failed"), "total": v.get("total"),
                             "failures": v.get("failures")},
            "deliverables": [d.get("file") for d in (result.get("deliverables") or [])],
            "error": result.get("error")}


def _run_once(case_path, out_dir, overrides, renderer, task_text=None):
    try:
        res = run_pipeline(case_path, out_dir, overrides=overrides, renderer=renderer, task_text=task_text)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": {"code": "internal_error", "detail": type(exc).__name__}}))
        return 2
    print(json.dumps(_summary(res), ensure_ascii=False, indent=2))
    return 0 if res.get("status") in ("complete", "partial") else 2


def build_parser():
    ap = argparse.ArgumentParser(prog="slides-paper", description="Deterministic paper-to-academic-pptx pipeline (pure stdlib, offline).")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="paper + case.json -> deck.pptx, evidence artifacts and result.json")
    r.add_argument("--case", default="/input/case.json")
    r.add_argument("--out", default="/app/output")
    r.add_argument("--renderer", default="auto", choices=["auto", "office", "pdf", "builtin", "html", "none"])
    r.add_argument("--template-pptx", default=None)
    r.add_argument("--task", default=None, help="task.md path or inline task text supplying constraints")
    r.add_argument("--minutes", type=float, default=None)
    r.add_argument("--max-slides", type=int, default=None)
    r.add_argument("--target-slides", type=int, default=None)
    r.add_argument("--audience", default=None)
    r.add_argument("--language", default=None, choices=["auto", "zh", "en"])
    i = sub.add_parser("inspect", help="parse a paper and print mainline / figure inventory summary")
    i.add_argument("--paper", required=True)
    v = sub.add_parser("verify", help="re-run V01-V16 checks on an existing output directory")
    v.add_argument("--dir", default="/app/output")
    d = sub.add_parser("demo", help="run the pipeline on the bundled fictional sample assets")
    d.add_argument("--out", default="/app/output")
    d.add_argument("--renderer", default="auto", choices=["auto", "office", "pdf", "builtin", "html", "none"])
    d.add_argument("--template-pptx", default=None)
    d.add_argument("--task", default=None)
    sub.add_parser("version", help="print version")
    return ap


def main(argv=None):
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    cmd = getattr(args, "cmd", None)
    if cmd == "version":
        print(VERSION)
        return 0
    if cmd == "inspect":
        out, code = inspect_paper(args.paper)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return code
    if cmd == "verify":
        res = verify_dir(args.dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if cmd == "demo":
        overrides = {"template_pptx": args.template_pptx} if args.template_pptx else {}
        return _run_once(os.path.join(ASSETS_DIR, "sample_case.json"), args.out, overrides, args.renderer, task_text=args.task)
    if cmd == "run":
        overrides = {}
        for k in ("minutes", "max_slides", "target_slides", "audience", "language", "template_pptx"):
            v = getattr(args, k, None)
            if v is not None:
                overrides[k] = v
        return _run_once(args.case, args.out, overrides, args.renderer, task_text=args.task)
    if cmd is None and os.path.isfile("/input/case.json"):
        return _run_once("/input/case.json", "/app/output", {}, "auto", task_text=None)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
