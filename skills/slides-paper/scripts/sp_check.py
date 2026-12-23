"""Preview rendering, integrity checks and analysis for slides-paper (pure stdlib).

Honest rendering: Office previews are produced only when a local LibreOffice
binary is found and succeeds; otherwise a clearly labelled HTML fallback is
written from the outline text. Nothing here claims an HTML fallback is a
pixel-accurate render of the .pptx.
"""
import glob
import html
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

from sp_extract import display_units, load_paper_source, numeric_set, numeric_tokens
from sp_plan import SAFE_FONTS, notes_trigram_dup, page_text
from sp_pptx import esc

CHECK_SCHEMA = "slides-paper.verify/1"
RENDER_SCHEMA = "slides-paper.render-record/1"
ANALYSIS_SCHEMA = "slides-paper.analysis/1"
COMPARE_SCHEMA = "slides-paper.compare/1"
NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
REQUIRED_PARTS = ("[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels",
                  "ppt/slideMasters/slideMaster1.xml", "ppt/slideLayouts/slideLayout1.xml", "ppt/slideLayouts/slideLayout2.xml",
                  "ppt/notesMasters/notesMaster1.xml", "ppt/theme/theme1.xml", "docProps/core.xml", "docProps/app.xml")
_PRIVACY = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]|/mnt/[a-z]/|" + "/" + "home/|" + "/" + "users/" + r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.I)


def _which(name):
    try:
        return shutil.which(name)
    except Exception:
        return None


def find_soffice():
    cands = []
    for nm in ("soffice", "libreoffice"):
        p = _which(nm)
        if p:
            cands.append(p)
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            cands.append(os.path.join(base, "LibreOffice", "program", "soffice.exe"))
            cands.append(os.path.join(base, "LibreOffice", "program", "soffice"))
    for base in ("/usr/bin", "/usr/local/bin", "/opt/libreoffice/program", "/snap/bin"):
        cands.append(os.path.join(base, "soffice"))
        cands.append(os.path.join(base, "libreoffice"))
    for c in cands:
        try:
            if c and os.path.isfile(c):
                return c
        except OSError:
            continue
    return None


def find_pdftoppm():
    return _which("pdftoppm")


def probe_office():
    so = find_soffice()
    pd = find_pdftoppm()
    return {"libreoffice": bool(so), "pdftoppm": bool(pd),
            "methods": ["shutil.which", "env:ProgramFiles", "env:LOCALAPPDATA", "unix-common-dirs"]}


def html_preview(outline, template):
    color_accent = (template.get("colors") or {}).get("accent", "1F3864")
    color_panel = (template.get("colors") or {}).get("panel", "F2F4F8")
    lang = outline.get("language", "en")
    zh = lang == "zh"
    banner = (("\u975e Office \u6e32\u67d3\u9884\u89c8\uff1a\u672c\u9875\u7531 outline \u6587\u672c\u751f\u6210\uff0c\u4ec5\u7528\u4e8e\u5feb\u901f\u6838\u5bf9\u6587\u5b57\uff0c\u4e0d\u4ee3\u8868 .pptx \u7684\u50cf\u7d20\u7ea7\u6392\u7248\u6548\u679c" if zh else
              "Non-Office preview: generated from outline text for quick proofreading only; it is NOT a pixel-accurate render of the .pptx"))
    out = ["<!DOCTYPE html><html lang='%s'><head><meta charset='utf-8'><title>slides-paper preview</title>" % ("zh-CN" if zh else "en"),
           "<style>body{font-family:Arial,Helvetica,sans-serif;background:#e9ecf1;margin:0;padding:18px;color:#222}",
           ".banner{background:#fff3cd;border:1px solid #d9b64a;padding:8px 12px;margin:0 0 14px;font-size:13px}",
           ".slide{background:#fff;max-width:960px;margin:0 auto 20px;padding:20px 26px;border-top:6px solid %s;box-shadow:0 1px 4px rgba(0,0,0,.18);position:relative}" % color_accent,
           ".idx{position:absolute;right:18px;bottom:10px;color:#777;font-size:12px}",
           "h2{margin:0 0 6px;color:%s;font-size:22px}" % color_accent,
           ".claim{font-size:16px;margin:6px 0 10px;padding-left:10px;border-left:4px solid %s}" % color_accent,
           "ul{margin:6px 0 0 18px;padding:0}li{margin:4px 0;font-size:14px}li.meta{color:#666;font-style:italic}",
           ".ev{background:%s;border:1px solid #d0d5dd;border-radius:6px;padding:8px 12px;font-size:12px;margin-top:12px;white-space:pre-wrap}" % color_panel,
           ".notes{font-size:12px;color:#444;margin-top:10px;white-space:pre-wrap;border-top:1px dashed #bbb;padding-top:6px}",
           ".foot{font-size:11px;color:#777;margin-top:8px}</style></head><body>",
           "<div class='banner'>%s</div>" % html.escape(banner)]
    for pg in outline.get("pages", []):
        out.append("<section class='slide' id='%s'>" % html.escape(pg.get("id", "")))
        out.append("<h2>%s</h2>" % html.escape(pg.get("title", "")))
        if pg.get("claim"):
            out.append("<div class='claim'>%s</div>" % html.escape(pg["claim"]))
        if pg.get("bullets"):
            out.append("<ul>")
            for b in pg["bullets"]:
                out.append("<li class='%s'>%s</li>" % ("meta" if b.get("meta") else "txt", html.escape(b.get("text", ""))))
            out.append("</ul>")
        if pg.get("evidence"):
            lines = []
            for ev in pg["evidence"]:
                if ev.get("type") == "section":
                    lines.append("[%s] %s %s span %s" % (ev.get("type"), ev.get("section", ""), ev.get("para_id", ""), ev.get("span", "")))
                else:
                    lines.append("[%s] %s%s [%s] role=%s caption=%s" % (ev.get("type"), ev.get("label", ""), ev.get("panel", ""), ev.get("kind", ""), ev.get("role", ""), ev.get("caption_para", "")))
            out.append("<div class='ev'>%s</div>" % html.escape("\n".join(lines)))
        if pg.get("notes"):
            out.append("<div class='notes'><b>Notes</b><br>%s</div>" % html.escape(pg["notes"]).replace("\n", "<br>"))
        out.append("<div class='foot'>%s</div><div class='idx'>%d / %d</div></section>" % (html.escape(pg.get("footer", "")), int(pg.get("index", 0)), len(outline.get("pages", []))))
    out.append("</body></html>")
    return "\n".join(out)


def render_previews(outline, template, pptx_path, out_dir, renderer="auto"):
    rec = {"schema": RENDER_SCHEMA, "requested_renderer": renderer, "office_available": False, "office_renderer": None,
           "office_attempted": False, "office_ok": False, "office_error": None,
           "previews": {"pdf": None, "png": [], "html_fallback": None}, "mode": "none", "is_office_render": False,
           "notes": []}
    if renderer == "none":
        rec["notes"].append("preview rendering disabled by request")
        return rec
    probe = probe_office()
    rec["office_available"] = probe["libreoffice"]
    pdf_path = None
    if probe["libreoffice"]:
        so = find_soffice()
        rec["office_renderer"] = "libreoffice-headless"
        rec["office_attempted"] = True
        try:
            cp = subprocess.run([so, "--headless", "--norestore", "--convert-to", "pdf", "--outdir", out_dir, pptx_path],
                                capture_output=True, timeout=240, env=os.environ.copy())
            cand = os.path.join(out_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
            if os.path.isfile(cand) and os.path.getsize(cand) > 0:
                rec["office_ok"] = True
                pdf_path = cand
                rec["previews"]["pdf"] = os.path.basename(cand)
            else:
                rec["office_error"] = "pdf_not_produced_exit_%d" % int(cp.returncode)
        except Exception as exc:
            rec["office_error"] = "office_convert_failed_" + type(exc).__name__
    if not rec["office_ok"] and renderer in ("auto", "office", "pdf"):
        rec["notes"].append("LibreOffice/soffice not found or failed; PDF/PNG not produced, HTML fallback written instead")
    if pdf_path:
        rec["mode"] = "office_pdf"
        rec["is_office_render"] = True
        rec["notes"].append("PDF produced by local LibreOffice headless conversion of the generated pptx")
        pd = find_pdftoppm()
        if pd:
            stem = os.path.join(out_dir, "preview")
            try:
                subprocess.run([pd, "-png", "-r", "60", pdf_path, stem], capture_output=True, timeout=120, env=os.environ.copy())
                pngs = sorted(os.path.basename(p) for p in glob.glob(os.path.join(out_dir, "preview-*.png")))
                rec["previews"]["png"] = pngs
                if pngs:
                    rec["notes"].append("PNG previews rendered from the PDF via pdftoppm")
            except Exception:
                rec["notes"].append("pdftoppm conversion failed; only PDF preview is available")
    if not rec["office_ok"]:
        hp = os.path.join(out_dir, "preview.html")
        with open(hp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(html_preview(outline, template))
        rec["previews"]["html_fallback"] = os.path.basename(hp)
        rec["mode"] = "html_fallback"
        rec["is_office_render"] = False
        rec["notes"].append("html_fallback preview is outline text only; it is not an Office render of the pptx")
    return rec


def _join_rel(base, tgt):
    if tgt.startswith("/"):
        return tgt.lstrip("/")
    parts = [p for p in base.split("/") if p]
    for seg in tgt.split("/"):
        if seg == "..":
            if parts:
                parts.pop()
        elif seg and seg != ".":
            parts.append(seg)
    return "/".join(parts)


def _a_texts(xml_bytes):
    txt = xml_bytes.decode("utf-8", "replace")
    return [html.unescape(m) for m in re.findall(r"<a:t>(.*?)</a:t>", txt, re.S)]


def inspect_pptx(path, outline=None):
    res = {"exists": os.path.isfile(path), "zip_ok": False, "parts": 0, "xml_parts": 0, "slides": 0, "notes_slides": 0,
           "issues": []}
    if not res["exists"]:
        res["issues"].append({"code": "pptx_missing", "detail": "file not found"})
        return res
    try:
        zf = zipfile.ZipFile(path)
        bad = zf.testzip()
        if bad is not None:
            res["issues"].append({"code": "zip_corrupt_member", "detail": str(bad)[:60]})
        res["zip_ok"] = bad is None
    except Exception as exc:
        res["issues"].append({"code": "zip_open_failed", "detail": type(exc).__name__})
        return res
    names = zf.namelist()
    nameset = set(names)
    res["parts"] = len(names)
    for rp in REQUIRED_PARTS:
        if rp not in nameset:
            res["issues"].append({"code": "part_missing", "detail": rp})
    slide_files = sorted(n for n in names if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", n))
    notes_files = sorted(n for n in names if re.fullmatch(r"ppt/notesSlides/notesSlide[0-9]+\.xml", n))
    res["slides"] = len(slide_files)
    res["notes_slides"] = len(notes_files)
    parsed = {}
    for n in names:
        if n.endswith(".xml") or n.endswith(".rels"):
            try:
                parsed[n] = ET.fromstring(zf.read(n))
                res["xml_parts"] += 1
            except Exception as exc:
                res["issues"].append({"code": "xml_parse_error", "detail": "%s: %s" % (n, type(exc).__name__)})
    for n in sorted(parsed):
        if not n.endswith(".rels"):
            continue
        base = "" if n == "_rels/.rels" else n.rsplit("/_rels/", 1)[0]
        for rel in list(parsed[n]):
            if rel.get("TargetMode") == "External":
                continue
            full = _join_rel(base, rel.get("Target") or "")
            if full not in nameset:
                res["issues"].append({"code": "relationship_target_missing", "detail": "%s -> %s" % (n, rel.get("Target"))})
    pres = parsed.get("ppt/presentation.xml")
    if pres is not None:
        sids = pres.findall(".//p:sldId", NS)
        if sids and len(sids) != len(slide_files):
            res["issues"].append({"code": "slide_id_count_mismatch", "detail": "%d vs %d" % (len(sids), len(slide_files))})
    if outline is not None:
        pages = outline.get("pages", [])
        if len(pages) != len(slide_files):
            res["issues"].append({"code": "slide_count_mismatch", "detail": "outline %d vs pptx %d" % (len(pages), len(slide_files))})
        for i, pg in enumerate(pages):
            sx = "ppt/slides/slide%d.xml" % (i + 1)
            nx = "ppt/notesSlides/notesSlide%d.xml" % (i + 1)
            if sx in nameset:
                if pg.get("title", "") not in " ".join(_a_texts(zf.read(sx))):
                    res["issues"].append({"code": "slide_title_not_found", "detail": "slide %d" % (i + 1)})
            else:
                res["issues"].append({"code": "slide_part_missing", "detail": sx})
            if pg.get("notes"):
                if nx in nameset:
                    first = [ln.strip() for ln in pg["notes"].split("\n") if ln.strip()]
                    if first and first[0] not in " ".join(_a_texts(zf.read(nx))):
                        res["issues"].append({"code": "notes_text_not_found", "detail": "notesSlide %d" % (i + 1)})
                else:
                    res["issues"].append({"code": "notes_part_missing", "detail": nx})
    return res


def verify_all(outline, evmap, template, index, pptx_path, render_record=None, norm_text=None, artifact_dir=None):
    checks = []

    def add(cid, name, ok, detail="", warn_only=False):
        checks.append({"id": cid, "name": name, "status": "pass" if ok else ("warn" if warn_only else "fail"), "detail": str(detail)[:400]})

    pages = outline.get("pages", [])
    density = dict(outline.get("density") or {})
    budget = (outline.get("constraints") or {}).get("budget")
    inv = index.get("figures_tables", {})
    rr = render_record or {}
    if norm_text is None:
        p = (index.get("source") or {}).get("path") or ""
        if p and os.path.isfile(p):
            try:
                norm_text = load_paper_source(p)["text"]
            except Exception:
                norm_text = None
    insp = inspect_pptx(pptx_path, outline)
    add("V01", "pptx_package_integrity", bool(insp["zip_ok"]) and not insp["issues"],
        "parts=%d xml=%d slides=%d notes=%d issues=%s" % (insp["parts"], insp["xml_parts"], insp["slides"], insp["notes_slides"],
                                                           [x["code"] for x in insp["issues"]][:6]))
    struct_codes = {"slide_count_mismatch", "slide_title_not_found", "notes_part_missing", "notes_text_not_found",
                    "slide_id_count_mismatch", "slide_part_missing"}
    struct_bad = sorted({x["code"] for x in insp["issues"] if x["code"] in struct_codes})
    add("V02", "slide_and_notes_structure", insp["zip_ok"] and insp["slides"] == len(pages) and insp["notes_slides"] == len(pages) and not struct_bad,
        "outline_pages=%d pptx_slides=%d pptx_notes=%d issues=%s" % (len(pages), insp["slides"], insp["notes_slides"], struct_bad))
    min_chars = int(density.get("notes_min_chars", 30))
    max_dup = float(density.get("notes_max_trigram_dup", 0.30))
    bad_chars = []
    bad_dup = []
    for pg in pages:
        n = pg.get("notes") or ""
        if len(n.strip()) < min_chars:
            bad_chars.append(str(pg.get("id")))
        dup = notes_trigram_dup(n, page_text(pg))
        if dup > max_dup + 1e-9:
            bad_dup.append("%s=%.2f" % (pg.get("id"), dup))
    add("V03", "speaker_notes_quality", not bad_chars and not bad_dup,
        "pages=%d min_chars=%d max_trigram_dup=%.2f too_short=%s too_similar=%s" % (len(pages), min_chars, max_dup, bad_chars[:5], bad_dup[:5]))
    max_t = int(density.get("max_title_units", 68))
    max_c = int(density.get("max_claim_units", 150))
    max_bu = int(density.get("max_bullet_units", 92))
    max_bul = int(density.get("max_bullets", 4))
    viol = []
    for pg in pages:
        if display_units(pg.get("title", "")) > max_t:
            viol.append("title:" + str(pg.get("id")))
        if pg.get("claim") and display_units(pg["claim"]) > max_c:
            viol.append("claim:" + str(pg.get("id")))
        for b in pg.get("bullets", []):
            if b.get("meta"):
                continue
            if display_units(b.get("text", "")) > max_bu:
                viol.append("bullet:" + str(pg.get("id")))
        cap = 8 if pg.get("kind") == "backup" else max_bul
        if len(pg.get("bullets", [])) > cap:
            viol.append("bullet_count:" + str(pg.get("id")))
    add("V04", "density_limits", not viol, "limits title<=%d claim<=%d bullet<=%d bullets<=%d violations=%s" % (max_t, max_c, max_bu, max_bul, viol[:8]))
    if norm_text is None:
        add("V05", "quote_integrity", False, "normalized source text unavailable for re-check")
    else:
        bad = []
        n_quotes = 0
        strlen = len(norm_text)

        def _chk(quote, span, who):
            nonlocal n_quotes
            n_quotes += 1
            if not isinstance(quote, str) or not quote.strip():
                bad.append(who + ":empty")
                return
            try:
                s0, s1 = int(span[0]), int(span[1])
            except Exception:
                bad.append(who + ":bad_span")
                return
            if s0 < 0 or s1 > strlen or s1 <= s0:
                bad.append(who + ":span_out_of_range")
                return
            if norm_text[s0:s1].strip() != quote.strip():
                bad.append(who + ":slice_mismatch")

        for pg in pages:
            cs = pg.get("claim_source")
            if cs:
                _chk(cs.get("quote"), cs.get("span"), "claim:" + str(pg.get("id")))
            for j, b in enumerate(pg.get("bullets", [])):
                if b.get("meta") or not b.get("source"):
                    continue
                _chk(b["source"].get("quote"), b["source"].get("span"), "bullet:%s:%d" % (pg.get("id"), j))
            for ev in pg.get("evidence", []):
                if ev.get("type") in ("figure", "table"):
                    who = "%s:%s" % (pg.get("id"), ev.get("key"))
                    _chk(ev.get("caption_quote"), ev.get("caption_span"), "caption:" + who)
                    if ev.get("mention_quote") and ev.get("mention_span"):
                        _chk(ev["mention_quote"], ev["mention_span"], "mention:" + who)
                elif ev.get("type") == "section":
                    _chk(ev.get("quote"), ev.get("span"), "section:" + str(pg.get("id")))
        add("V05", "quote_integrity", not bad, "quotes_checked=%d mismatches=%s" % (n_quotes, bad[:6]))
    on = 0
    traced = 0
    missing = []
    for pg in pages:
        if pg.get("kind") in ("title", "backup"):
            continue
        checks2 = []
        if pg.get("claim") and pg.get("claim_source"):
            checks2.append((pg["claim"], pg["claim_source"].get("quote", ""), "claim"))
        for j, b in enumerate(pg.get("bullets", [])):
            if b.get("meta") or not b.get("source"):
                continue
            checks2.append((b.get("text", ""), b["source"].get("quote", ""), "bullet%d" % j))
        for text, quote, who in checks2:
            srcset = numeric_set(quote)
            for tok in numeric_tokens(text):
                on += 1
                if tok in srcset:
                    traced += 1
                else:
                    missing.append("%s:%s:%s" % (pg.get("id"), who, tok))
    add("V06", "numeric_traceability", not missing, "numbers_on_pages=%d traced=%d untraced=%s" % (on, traced, missing[:8]))
    bad = []
    if evmap.get("schema") != "slides-paper.evidence-map/1":
        bad.append("schema")
    ep = evmap.get("pages") or []
    if len(ep) != len(pages):
        bad.append("page_count")
    ev_pages = 0
    ev_refs = 0
    for pg, e in zip(pages, ep):
        if e.get("page") != pg.get("index") or e.get("slide_id") != pg.get("id") or e.get("kind") != pg.get("kind"):
            bad.append("align:" + str(pg.get("id")))
        if e.get("title") != pg.get("title"):
            bad.append("title:" + str(pg.get("id")))
        if (e.get("claim") or "") != (pg.get("claim") or ""):
            bad.append("claim:" + str(pg.get("id")))
        fe = [ev for ev in pg.get("evidence", []) if ev.get("type") in ("figure", "table")]
        for ev in fe:
            key = ev.get("key")
            item = inv.get(key)
            if not item:
                bad.append("unknown_key:" + str(key))
                continue
            if ev.get("caption_para") != item.get("caption_para") or list(ev.get("caption_span") or []) != list(item.get("caption_span") or []):
                bad.append("caption_locator:" + str(key))
            if ev.get("kind") != item.get("kind"):
                bad.append("kind:" + str(key))
        if fe:
            ev_pages += 1
            ev_refs += len(fe)
    audit = evmap.get("audit") or {}
    if audit.get("pages_total") != len(pages):
        bad.append("audit.pages_total")
    if audit.get("numbers_on_pages") != on or audit.get("numbers_traced") != traced:
        bad.append("audit.numeric_recount_mismatch")
    if audit.get("numbers_on_pages") != audit.get("numbers_traced"):
        bad.append("audit.numeric_incomplete")
    if audit.get("pages_with_evidence") != ev_pages or audit.get("evidence_refs") != ev_refs:
        bad.append("audit.evidence_counts")
    add("V07", "evidence_map_integrity", not bad, "evidence_pages=%d refs=%d quotes_recorded=%s issues=%s" % (ev_pages, ev_refs, audit.get("quotes_recorded"), bad[:8]))
    bad = []
    for pg in pages:
        for ev in pg.get("evidence", []):
            if ev.get("type") in ("figure", "table") and ev.get("kind") == "schematic":
                if ev.get("role") == "primary" or any(str(u).startswith("claim") or str(u).startswith("bullet") for u in (ev.get("used_for") or [])):
                    bad.append("schematic_as_claim:" + str(ev.get("key")))
        if pg.get("kind") == "method":
            sch = [ev for ev in pg.get("evidence", []) if ev.get("kind") == "schematic"]
            if sch:
                has_meta = any(b.get("meta") and ("schematic" in b.get("text", "").lower() or "\u793a\u610f\u56fe" in b.get("text", "")) for b in pg.get("bullets", []))
                has_warn = any(str(w).startswith("schematic_illustration:") for w in (pg.get("warnings") or []))
                if not has_meta or not has_warn:
                    bad.append("method_schematic_disclosure_missing:" + str(pg.get("id")))
        if pg.get("kind") == "evidence":
            prim = [ev for ev in pg.get("evidence", []) if ev.get("role") == "primary"]
            if not prim or any(ev.get("kind") != "data" for ev in prim):
                bad.append("evidence_primary_not_data:" + str(pg.get("id")))
    add("V08", "schematic_vs_data_guard", not bad, "issues=%s" % (bad[:8],))
    bad = []
    known = set(inv.keys())
    dangling = index.get("dangling_refs", [])
    supp = index.get("supplementary_refs", [])
    supp_keys = {s.get("key") for s in supp if s.get("key")}
    for pg in pages:
        for ev in pg.get("evidence", []):
            if ev.get("type") in ("figure", "table"):
                if ev.get("key") not in known:
                    bad.append("ev_key_not_in_inventory:" + str(ev.get("key")))
                if ev.get("key") in supp_keys:
                    bad.append("supplementary_used_as_evidence:" + str(ev.get("key")))
    backup = next((p for p in pages if p.get("kind") == "backup"), None)
    if backup is not None:
        btxt = " ".join(b.get("text", "") for b in backup.get("bullets", []))
        for d in dangling:
            if d.get("label") and d["label"] not in btxt:
                bad.append("dangling_not_listed:" + str(d["label"]))
        for s in supp:
            if s.get("label") and s["label"] not in btxt:
                bad.append("supplementary_not_listed:" + str(s["label"]))
    if len(evmap.get("dangling_refs") or []) != len(dangling) or len(evmap.get("supplementary_refs") or []) != len(supp):
        bad.append("evmap_refs_mismatch")
    add("V09", "dangling_and_supplementary_refs", not bad,
        "dangling=%d supplementary=%d backup_page=%s issues=%s" % (len(dangling), len(supp), backup is not None, sorted(set(bad))[:6]))
    issues = []
    if budget is not None and len(pages) > int(budget):
        issues.append("pages_exceed_budget")
    dropped = outline.get("dropped_pages") or []
    w_trunc = [w for w in (outline.get("warnings") or []) if w.get("code") == "slide_budget_truncation"]
    if dropped and not w_trunc:
        issues.append("truncation_not_recorded")
    if dropped and w_trunc and len(w_trunc[0].get("dropped") or []) != len(dropped):
        issues.append("truncation_count_mismatch")
    if not dropped and w_trunc:
        issues.append("spurious_truncation_warning")
    for pg in pages:
        tu = display_units(pg.get("title", ""))
        if pg.get("title_shortened"):
            if not any(c.get("code") == "title_shortened" and c.get("page") == pg.get("id") for c in (outline.get("changes") or [])):
                issues.append("title_shortened_not_recorded:" + str(pg.get("id")))
            if display_units(pg.get("title_full", "")) <= max_t:
                issues.append("unneeded_title_shortening:" + str(pg.get("id")))
        elif tu > max_t:
            issues.append("title_too_long:" + str(pg.get("id")))
    add("V10", "budget_and_title_rules", not issues, "pages=%d budget=%s dropped=%d issues=%s" % (len(pages), budget, len(dropped), issues[:8]))

    tpl_bad = []
    r_pptx = rr.get("pptx") or {}
    exp_fonts = r_pptx.get("fonts") or template.get("fonts") or {}
    geo = r_pptx.get("geometry") or {}
    exp_w = int(geo.get("slide_w") or template.get("slide_width_emu") or 12192000)
    exp_h = int(geo.get("slide_h") or template.get("slide_height_emu") or 6858000)
    if not insp["zip_ok"]:
        tpl_bad.append("pptx_unavailable")
    else:
        zf = zipfile.ZipFile(pptx_path)
        try:
            th = ET.fromstring(zf.read("ppt/theme/theme1.xml"))
            mj = th.find(".//a:fontScheme/a:majorFont/a:latin", NS)
            mn = th.find(".//a:fontScheme/a:minorFont/a:latin", NS)
            ea = th.find(".//a:fontScheme/a:minorFont/a:ea", NS)
            if exp_fonts.get("title") and (mj is None or mj.get("typeface") != exp_fonts["title"]):
                tpl_bad.append("theme_title_font")
            if exp_fonts.get("body") and (mn is None or mn.get("typeface") != exp_fonts["body"]):
                tpl_bad.append("theme_body_font")
            if exp_fonts.get("ea") and (ea is None or ea.get("typeface") != exp_fonts["ea"]):
                tpl_bad.append("theme_ea_font")
            pres = ET.fromstring(zf.read("ppt/presentation.xml"))
            sz = pres.find("p:sldSz", NS)
            if sz is None or int(sz.get("cx")) != exp_w or int(sz.get("cy")) != exp_h:
                tpl_bad.append("slide_size_mismatch")
            lay = ET.fromstring(zf.read("ppt/slideLayouts/slideLayout1.xml"))
            types_set = {ph.get("type") for ph in lay.iter() if ph.tag.endswith("}ph")}
            for need in ("title", "body", "ftr", "sldNum"):
                if need not in types_set:
                    tpl_bad.append("layout_placeholder_missing:" + need)
        except Exception as exc:
            tpl_bad.append("pptx_template_parts_unreadable:" + type(exc).__name__)
    add("V11", "template_layout_theme_compliance", not tpl_bad,
        "theme_fonts=%s size=%sx%s issues=%s" % ([exp_fonts.get("title"), exp_fonts.get("body"), exp_fonts.get("ea")], exp_w, exp_h, tpl_bad[:6]))
    risky = sorted({f for k, f in exp_fonts.items() if f and f not in SAFE_FONTS})
    r12 = []
    if r_pptx:
        if sorted(r_pptx.get("font_risky") or []) != risky:
            r12.append("font_risky_mismatch")
        if r_pptx.get("font_substitution_risk") != ("high" if risky else "low"):
            r12.append("font_risk_level_mismatch")
        warns = r_pptx.get("warnings") or []
        has_warn = any(str(w).startswith("font_substitution_risk:") for w in warns)
        if bool(risky) != has_warn:
            r12.append("font_risk_warning_mismatch")
        if risky and template.get("font_substitution_risk") != "high":
            r12.append("template_risk_not_flagged")
    add("V12", "font_substitution_risk_consistency", not r12, "risky_fonts=%s issues=%s" % (risky, r12), warn_only=not bool(r_pptx))
    hits = 0
    if insp["zip_ok"]:
        zf = zipfile.ZipFile(pptx_path)
        for n in zf.namelist():
            if n.endswith(".xml") or n.endswith(".rels"):
                hits += len(_PRIVACY.findall(zf.read(n).decode("utf-8", "replace")))
    for blob in (outline, evmap):
        hits += len(_PRIVACY.findall(json.dumps(blob, ensure_ascii=False)))
    add("V13", "output_privacy_hygiene", hits == 0, "suspicious_path_or_email_matches=%d" % hits)
    r14 = []
    mode = rr.get("mode")
    prev = rr.get("previews") or {}
    if rr.get("schema") != "slides-paper.render-record/1":
        r14.append("schema")
    if mode not in ("office_pdf", "html_fallback", "none"):
        r14.append("unknown_mode")
    if rr.get("is_office_render") and mode != "office_pdf":
        r14.append("is_office_render_mismatch")
    if rr.get("office_ok") and mode != "office_pdf":
        r14.append("office_ok_without_office_pdf")
    if mode == "office_pdf" and not prev.get("pdf"):
        r14.append("pdf_preview_missing")
    if mode == "html_fallback":
        if not prev.get("html_fallback"):
            r14.append("html_fallback_missing")
        if not any("not" in str(x).lower() for x in (rr.get("notes") or [])):
            r14.append("fallback_disclaimer_missing")
        if artifact_dir and prev.get("html_fallback") and not os.path.isfile(os.path.join(artifact_dir, str(prev["html_fallback"]))):
            r14.append("html_fallback_file_missing")
    add("V14", "render_record_honesty", not r14, "mode=%s is_office_render=%s issues=%s" % (mode, rr.get("is_office_render"), r14))
    fails = [c["id"] for c in checks if c["status"] == "fail"]
    warns = [c["id"] for c in checks if c["status"] == "warn"]
    passed = sum(1 for c in checks if c["status"] == "pass")
    add("V15", "overall_verification", not fails, "pass=%d fail=%d warn=%d failing=%s" % (passed, len(fails), len(warns), fails))
    return {"schema": CHECK_SCHEMA, "checks": checks, "passed": sum(1 for c in checks if c["status"] == "pass"),
            "failed": sum(1 for c in checks if c["status"] == "fail"), "warned": sum(1 for c in checks if c["status"] == "warn"),
            "total": len(checks), "ok": not fails, "failures": fails}


def measure(outline, evmap=None):
    pages = outline.get("pages") or []
    density = dict(outline.get("density") or {})
    max_t = int(density.get("max_title_units", 68))
    max_c = int(density.get("max_claim_units", 150))
    max_bu = int(density.get("max_bullet_units", 92))
    max_bul = int(density.get("max_bullets", 4))
    min_chars = int(density.get("notes_min_chars", 30))
    max_dup = float(density.get("notes_max_trigram_dup", 0.30))
    budget = (outline.get("constraints") or {}).get("budget")
    m = {"schema": "slides-paper.metrics/1", "pages": len(pages), "budget": budget, "slides_over_budget": 0,
         "pages_with_claim": 0, "pages_with_figure_evidence": 0, "evidence_refs": 0, "quotes_linked": 0,
         "numeric_claims_checked": 0, "numeric_claims_traced": 0, "trace_rate": 0.0, "density_violations": 0,
         "notes_missing": 0, "notes_duplicate": 0, "notes_total_chars": 0, "schematic_misuse": 0, "meta_disclosures": 0}
    if budget is not None and len(pages) > int(budget):
        m["slides_over_budget"] = 1
    for pg in pages:
        if pg.get("claim"):
            m["pages_with_claim"] += 1
        if display_units(pg.get("title", "")) > max_t:
            m["density_violations"] += 1
        if pg.get("claim") and display_units(pg["claim"]) > max_c:
            m["density_violations"] += 1
        for b in pg.get("bullets", []):
            if b.get("meta"):
                m["meta_disclosures"] += 1
            elif display_units(b.get("text", "")) > max_bu:
                m["density_violations"] += 1
        cap = 8 if pg.get("kind") == "backup" else max_bul
        if len(pg.get("bullets", [])) > cap:
            m["density_violations"] += 1
        fe = [ev for ev in pg.get("evidence", []) if ev.get("type") in ("figure", "table")]
        if fe:
            m["pages_with_figure_evidence"] += 1
        m["evidence_refs"] += len(fe)
        for ev in fe:
            if ev.get("kind") == "schematic" and (ev.get("role") == "primary" or any(str(u).startswith(("claim", "bullet")) for u in (ev.get("used_for") or []))):
                m["schematic_misuse"] += 1
        n = pg.get("notes") or ""
        m["notes_total_chars"] += len(n.strip())
        if len(n.strip()) < min_chars:
            m["notes_missing"] += 1
        if n and notes_trigram_dup(n, page_text(pg)) > max_dup + 1e-9:
            m["notes_duplicate"] += 1
        checks = []
        if pg.get("claim") and pg.get("claim_source"):
            m["quotes_linked"] += 1
            if pg.get("kind") not in ("title", "backup"):
                checks.append((pg["claim"], pg["claim_source"].get("quote", "")))
        for b in pg.get("bullets", []):
            if b.get("meta") or not b.get("source"):
                continue
            m["quotes_linked"] += 1
            if pg.get("kind") not in ("title", "backup"):
                checks.append((b.get("text", ""), b["source"].get("quote", "")))
        for text, quote in checks:
            srcset = numeric_set(quote)
            for tok in numeric_tokens(text):
                m["numeric_claims_checked"] += 1
                if tok in srcset:
                    m["numeric_claims_traced"] += 1
    m["trace_rate"] = round(m["numeric_claims_traced"] / m["numeric_claims_checked"], 3) if m["numeric_claims_checked"] else 0.0
    return m


def naive_outline(index, constraints, template, case):
    lang = constraints.get("language", "auto")
    if lang == "auto":
        lang = index.get("language", "en")
    zh = lang == "zh"
    pages = []
    title = index.get("title") or ("\u672a\u547d\u540d\u8bba\u6587" if zh else "Untitled paper")
    pages.append({"id": "n01", "kind": "title", "title": title, "title_full": title, "title_shortened": False, "claim": "",
                  "claim_source": None, "bullets": [], "evidence": [], "notes": title, "warnings": []})
    sents = index.get("sentences") or []
    for p in index.get("paragraphs", []):
        if p.get("kind") != "para" or p.get("caption_key"):
            continue
        if display_units(p.get("text", "")) < 40:
            continue
        first = ""
        for s in sents:
            if s.get("para_id") == p["id"]:
                first = s["text"]
                break
        if not first:
            first = p["text"][:120]
        pages.append({"id": "n%02d" % (len(pages) + 1), "kind": "naive", "title": first, "title_full": first,
                      "title_shortened": False, "claim": "", "claim_source": None,
                      "bullets": [{"text": p["text"], "source": None, "evidence": [], "meta": False, "trimmed": False}],
                      "evidence": [], "notes": p["text"], "warnings": []})
    for i, pg in enumerate(pages):
        pg["index"] = i + 1
        pg["footer"] = ""
        pg["notes_parts"] = {}
        pg["notes_stats"] = {"chars": len(pg["notes"]), "trigram_dup": notes_trigram_dup(pg["notes"], page_text(pg))}
    return {"schema": "slides-paper.outline/1", "version": "slides-paper/1.0.0", "naive_baseline": True,
            "case_id": case.get("case_id", ""), "language": lang,
            "constraints": {"minutes": constraints.get("minutes"), "max_slides": constraints.get("max_slides"),
                            "budget": constraints.get("budget"), "audience": constraints.get("audience")},
            "density": template.get("density") or {}, "mainline": {}, "pages": pages, "changes": [], "dropped_pages": [],
            "mainline_gaps": [],
            "warnings": [{"code": "naive_baseline", "detail": "one slide per body paragraph, full paragraphs as bullets, no evidence map, no claim layer, notes copy slide text"}]}


def analyze_paper(index, outline, evmap, template, case):
    inv = index.get("figures_tables", {})
    ml = index.get("mainline", {})
    roles_present = [r for r in ("problem", "gap", "method", "evidence", "limitations", "conclusion") if ml.get(r)]
    figs = []
    for key, e in inv.items():
        figs.append({"key": key, "type": e.get("type"), "kind": e.get("kind"), "panels": sorted((e.get("panels") or {}).keys()),
                     "citations": len(e.get("mentions") or [])})
    nums = []
    seen = set()
    for item in ml.get("evidence", []):
        for pair in numeric_tokens(item.get("text", "")):
            val, unit = pair[0], pair[1]
            if (val, unit) in seen:
                continue
            seen.add((val, unit))
            nums.append({"value": val, "unit": unit, "source": item.get("para_id"), "figure_or_table": item.get("primary_key") or ""})
    pages = outline.get("pages") or []
    primary_data_pages = sum(1 for pg in pages if pg.get("kind") == "evidence" and any(ev.get("role") == "primary" and ev.get("kind") == "data" for ev in pg.get("evidence", [])))
    text_only_pages = sum(1 for pg in pages if pg.get("kind") == "text_evidence")
    risks = []
    for key, e in inv.items():
        if e.get("kind") == "schematic":
            risks.append({"code": "schematic_item", "key": key, "detail": "illustration only; never used as numeric evidence"})
    for g in index.get("dangling_refs", [])[:3]:
        risks.append({"code": "dangling_ref", "label": g.get("label"), "para_id": g.get("para_id")})
    for s in index.get("supplementary_refs", [])[:3]:
        risks.append({"code": "supplementary_ref", "label": s.get("label"), "para_id": s.get("para_id")})
    if template.get("font_substitution_risk") == "high":
        risks.append({"code": "font_substitution_risk", "fonts": template.get("font_risky")})
    for g in template.get("gaps", []):
        risks.append({"code": g.get("code"), "slot": g.get("slot")})
    secs = []
    for s in (index.get("sections") or [])[:12]:
        nm = (s.get("title") or s.get("name") or "") if isinstance(s, dict) else str(s)
        if nm:
            secs.append(nm)
    return {"schema": ANALYSIS_SCHEMA,
            "paper": {"title": index.get("title"), "language": index.get("language"), "sentences": index.get("sentence_count"),
                      "paragraphs": len(index.get("paragraphs", [])), "figures_tables": len(inv), "sections": secs},
            "mainline": {"roles_covered": roles_present, "gaps": ml.get("gaps", []), "evidence_items": len(ml.get("evidence", []))},
            "evidence_profile": {"primary_data_pages": primary_data_pages, "text_only_pages": text_only_pages, "items": figs},
            "key_quantities": nums[:12], "risks": risks}


def compare(outline, evmap, naive, constraints=None):
    ours = measure(outline, evmap)
    base = measure(naive, None)
    notes = []
    notes.append("pages: ours=%d (budget %s) vs naive=%d (over budget=%d)" % (ours["pages"], ours["budget"], base["pages"], base["slides_over_budget"]))
    notes.append("density violations: ours=%d vs naive=%d" % (ours["density_violations"], base["density_violations"]))
    notes.append("pages with figure/table evidence mapping: ours=%d vs naive=%d (naive has no evidence layer)" % (ours["pages_with_figure_evidence"], base["pages_with_figure_evidence"]))
    notes.append("numeric claims traced to own source quote: ours=%d/%d (%.0f%%) vs naive=%d/%d" % (
        ours["numeric_claims_traced"], ours["numeric_claims_checked"], 100.0 * ours["trace_rate"], base["numeric_claims_traced"], base["numeric_claims_checked"]))
    notes.append("notes too close to slide text: ours=%d vs naive=%d" % (ours["notes_duplicate"], base["notes_duplicate"]))
    notes.append("schematic items misused as numeric evidence: ours=%d vs naive=%d" % (ours["schematic_misuse"], base["schematic_misuse"]))
    notes.append("naive baseline is a deterministic paragraph-dump produced by the same tool for comparison; it is not an official score")
    return {"schema": COMPARE_SCHEMA, "ours": ours, "naive": base, "notes": notes}
