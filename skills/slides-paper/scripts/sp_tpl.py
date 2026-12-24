"""Template-preserving PPTX builder for slides-paper.

When a real .pptx/.potx template or starting deck is supplied, this module
keeps its slide masters, layouts, themes, notes masters and media parts, and
instantiates slides on chosen cover/content layouts. Placeholder attributes
(type/idx/sz/orient) are cloned from the layout so PowerPoint keeps
placeholder semantics. If the package cannot be rewritten safely a
TemplateError is raised and the caller falls back to the synthetic writer.
"""
import hashlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import sp_pptx as X
from sp_plan import SAFE_FONTS

NS = {"a": X.NS_A, "p": X.NS_P, "r": X.NS_R}
RT = X.RT
FIXED_DT = X.FIXED_DT
WRITER_SCHEMA = "slides-paper.pptx-writer/1"


class TemplateError(Exception):
    pass


def _dirname(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _basename(path):
    return path.rsplit("/", 1)[-1]


def _parse(zf, name):
    try:
        return ET.fromstring(zf.read(name))
    except Exception:
        raise TemplateError("xml:" + _basename(name))


def _rels_map(zf, names, rels_path, base):
    out = {}
    if rels_path not in names:
        return out
    try:
        root = ET.fromstring(zf.read(rels_path))
    except Exception:
        return out
    for rel in list(root):
        rid = rel.get("Id")
        if rid:
            out[rid] = {"type": rel.get("Type") or "", "target": X._resolve_target(base, rel.get("Target") or ""),
                        "raw": rel.get("Target") or "", "mode": rel.get("TargetMode") or ""}
    return out


def _scan_phs(root):
    found = []
    tree = root.find("p:cSld/p:spTree", NS)
    if tree is None:
        return found
    for sp in tree.findall("p:sp", NS):
        ph = sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
        if ph is None:
            continue
        attrs = {k: v for k, v in ph.attrib.items()}
        box = None
        xfrm = sp.find("p:spPr/a:xfrm", NS)
        if xfrm is not None:
            off = xfrm.find("a:off", NS)
            ext = xfrm.find("a:ext", NS)
            if off is not None and ext is not None:
                try:
                    box = (int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0)))
                except ValueError:
                    box = None
        size = None
        dr = sp.find(".//a:lstStyle/a:lvl1pPr/a:defRPr", NS)
        if dr is None:
            for el in sp.iter():
                if el.tag.endswith("}defRPr") and el.get("sz"):
                    dr = el
                    break
        if dr is not None and dr.get("sz"):
            try:
                size = int(dr.get("sz")) / 100.0
            except ValueError:
                size = None
        found.append({"attrs": attrs, "dtype": attrs.get("type") or "obj", "box": box, "size_pt": size})
    return found


def _slots(phs):
    out = {}
    for rec in phs:
        d = rec["dtype"]
        if d in ("title", "ctrTitle") and "title" not in out:
            out["title"] = rec
        elif d == "subTitle" and "subtitle" not in out:
            out["subtitle"] = rec
        elif d == "body" and "body" not in out:
            out["body"] = rec
        elif d == "obj" and "obj" not in out:
            out["obj"] = rec
        elif d == "ftr" and "footer" not in out:
            out["footer"] = rec
        elif d == "sldNum" and "pagenum" not in out:
            out["pagenum"] = rec
    if "body" not in out and "obj" in out:
        out["body"] = out["obj"]
    return out


def _template_map(zf, names):
    if "ppt/presentation.xml" not in names:
        raise TemplateError("no_presentation")
    pres = _parse(zf, "ppt/presentation.xml")
    prels = _rels_map(zf, names, "ppt/_rels/presentation.xml.rels", "ppt")
    master = None
    for rid in sorted(prels):
        t = prels[rid]
        if t["type"].endswith("/slideMaster") and t["target"] in names:
            master = t["target"]
            break
    if not master:
        raise TemplateError("no_slide_master")
    mrels = _rels_map(zf, names, _dirname(master) + "/_rels/" + _basename(master) + ".rels", _dirname(master))
    layouts, theme = [], None
    for rid in sorted(mrels):
        t = mrels[rid]
        if t["type"].endswith("/slideLayout") and t["target"] in names and t["target"] not in layouts:
            layouts.append(t["target"])
        elif t["type"].endswith("/theme") and theme is None and t["target"] in names:
            theme = t["target"]
    if not layouts:
        raise TemplateError("no_layouts")
    if theme is None:
        for n in sorted(names):
            if n.startswith("ppt/theme/") and n.endswith(".xml"):
                theme = n
                break
    if theme is None:
        raise TemplateError("no_theme")
    notes_master = None
    for rid in sorted(prels):
        t = prels[rid]
        if t["type"].endswith("/notesMaster") and t["target"] in names:
            notes_master = t["target"]
            break
    lay_info = []
    for lp in layouts:
        root = _parse(zf, lp)
        cs = root.find("p:cSld", NS)
        nm = (cs.get("name") if cs is not None else "") or _basename(lp)
        phs = _scan_phs(root)
        lay_info.append({"path": lp, "name": nm, "type": root.get("type") or "", "slots": _slots(phs), "phs": phs})
    return {"pres": pres, "prels": prels, "master": master, "layouts": lay_info, "theme": theme,
            "notes_master": notes_master, "names": names}


def _is_vertical_layout(lay):
    if str(lay.get("type") or "").lower().startswith("vert"):
        return True
    if re.search(r"vertical|\u7ad6\u6392|\u7eb5\u6392|\u7ad6\u5411|\u5782\u76f4", lay.get("name") or "", re.I):
        return True
    for rec in (lay.get("slots") or {}).values():
        if (rec.get("attrs") or {}).get("orient") == "vert":
            return True
    return False


def _choose_layouts(layouts):
    horiz = [l for l in layouts if not _is_vertical_layout(l)] or list(layouts)
    content = None
    for l in horiz:
        s = l["slots"]
        if "title" in s and "body" in s and re.search(r"content|body|text|\u6b63\u6587|\u5185\u5bb9|\u6807\u9898\u548c", l["name"], re.I):
            content = l
            break
    if content is None:
        best = None
        for l in horiz:
            if "title" in l["slots"] and "body" in l["slots"]:
                box = l["slots"]["body"].get("box")
                score = (box[2] * box[3]) if box else 0
                if best is None or score > best[0]:
                    best = (score, l)
        content = best[1] if best else None
    cover = None
    for l in horiz:
        if "title" in l["slots"] and "subtitle" in l["slots"]:
            cover = l
            break
    if cover is None:
        for l in horiz:
            if "title" in l["slots"] or "subtitle" in l["slots"]:
                cover = l
                break
    if cover is None:
        cover = content
    if content is None or cover is None:
        raise TemplateError("no_usable_layout")
    return cover, content


def _ph_attr(rec):
    if not rec:
        return None
    parts = []
    for k in sorted(rec.get("attrs") or {}):
        v = rec["attrs"][k]
        if v is not None:
            parts.append("%s='%s'" % (k, X.esc(v)))
    return (" " + " ".join(parts)) if parts else ""


def _slot_box(lay, *names):
    slots = (lay or {}).get("slots") or {}
    for nm in names:
        rec = slots.get(nm)
        if rec and rec.get("box"):
            return rec["box"]
    return None


def _intersect(a, b):
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def _clamp_box(box, w, h):
    x, y, bw, bh = [int(v) for v in box]
    x = max(0, min(x, w - 1))
    y = max(0, min(y, h - 1))
    bw = max(1, min(bw, w - x))
    bh = max(1, min(bh, h - y))
    return (x, y, bw, bh)


def _content_geometry(template, baseline, lay, total, tmap):
    base = X.compute_geometry(template, baseline, total=total)
    geo = dict(base)
    geo["sizes"] = dict(base["sizes"])
    geo["mins"] = dict(base["mins"])
    geo["colors"] = dict(base["colors"])
    geo["fonts"] = dict(base["fonts"])
    geo["warnings"] = list(base["warnings"])
    w, h = int(geo["slide_w"]), int(geo["slide_h"])
    try:
        sz = tmap["pres"].find("p:sldSz", NS)
        if sz is not None:
            w, h = int(sz.get("cx")), int(sz.get("cy"))
    except Exception:
        pass
    geo["slide_w"], geo["slide_h"] = w, h
    tb = _slot_box(lay, "title")
    bb = _slot_box(lay, "body")
    fb = _slot_box(lay, "footer")
    pb = _slot_box(lay, "pagenum")
    title = _clamp_box(tb, w, h) if tb else _clamp_box(base["title"], w, h)
    body = _clamp_box(bb, w, h) if bb else _clamp_box(base["body"], w, h)
    geo["evidence"] = _clamp_box(base["evidence"], w, h)
    geo["footer"] = _clamp_box(fb, w, h) if fb else _clamp_box(base["footer"], w, h)
    geo["pagenum"] = _clamp_box(pb, w, h) if pb else _clamp_box(base["pagenum"], w, h)
    tx, ty, tw, th = title
    bx, by, bw, bh = body
    if bb is not None and by < ty + th:
        new_by = min(h - 1, ty + th + X.GAP_EMU)
        body = _clamp_box((bx, new_by, bw, max(914400, (by + bh) - new_by)), w, h)
        bx, by, bw, bh = body
    ev = geo["evidence"]
    if _intersect(body, ev):
        if bw > 3048000:
            bw_new = int(bw * 0.62)
            body = _clamp_box((bx, by, bw_new, bh), w, h)
            bx, by, bw, bh = body
            ex = bx + bw + 228600
            ew = max(914400, w - ex - max(0, min(bx, 457200)))
            ev = _clamp_box((ex, by, ew, bh), w, h)
            geo["warnings"].append("evidence_panel_repositioned_for_template_layout")
        else:
            ey = by + bh + X.GAP_EMU
            ev = _clamp_box((bx, ey, bw, max(1, h - 457200 - ey)), w, h)
            geo["warnings"].append("evidence_panel_below_body_for_template_layout")
    if bh >= 914400:
        claim_h = min(841248, int(bh * 0.30))
        gap = X.GAP_EMU
    else:
        claim_h = max(91440, int(bh * 0.40))
        gap = 0
    claim = (bx, by, bw, claim_h)
    bullets = (bx, by + claim_h + gap, bw, max(1, bh - claim_h - gap))
    geo.update({"title": title, "body": body, "claim": claim, "bullets": bullets, "evidence": ev,
                "total": total, "line": base.get("line", "D0D5DD")})
    return geo


def _cover_geometry(geo, lay):
    g = dict(geo)
    w, h = geo["slide_w"], geo["slide_h"]
    tb = _slot_box(lay, "title")
    sb = _slot_box(lay, "subtitle") or _slot_box(lay, "body")
    fb = _slot_box(lay, "footer")
    pb = _slot_box(lay, "pagenum")
    g["title"] = _clamp_box(tb, w, h) if tb else geo["title"]
    g["cover_body"] = _clamp_box(sb, w, h) if sb else geo["body"]
    g["footer"] = _clamp_box(fb, w, h) if fb else geo["footer"]
    g["pagenum"] = _clamp_box(pb, w, h) if pb else geo["pagenum"]
    return g


def _footer_shapes(shapes, sid, pg, geo, tpl, fonts, info, slots):
    c = geo["colors"]
    la = info["lang_attr"]
    footer = pg.get("footer") or ""
    if footer:
        fpt, _, _ = X.fit_pt([footer], geo["footer"][2], geo["footer"][3], geo["sizes"]["footer"], geo["mins"]["footer"])
        fph = _ph_attr(slots.get("footer")) or " type='ftr' sz='quarter' idx='11'"
        shapes.append(X.text_sp(sid, "Footer Placeholder 3", geo["footer"], X.para_xml([
            X.run_xml(footer, fpt, c["muted"], latin=fonts["body"], ea=fonts["ea"], lang=la)]), ph=fph, anchor="b"))
        sid += 1
    ppt_, _, _ = X.fit_pt(["%d / %d" % (pg["index"], geo.get("total", pg["index"]))], geo["pagenum"][2],
                          geo["pagenum"][3], geo["sizes"]["footer"], geo["mins"]["footer"])
    fld = ("<a:fld id='{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}' type='slidenum'><a:rPr lang='%s' altLang='%s' sz='%d' dirty='0'>"
           "<a:solidFill><a:srgbClr val='%s'/></a:solidFill><a:latin typeface='%s'/><a:ea typeface='%s'/></a:rPr><a:t>%d</a:t></a:fld>") % (
        la, "zh-CN" if la == "en-US" else "en-US", int(round(ppt_ * 100)), X._hex(c["muted"], "666666"),
        X.esc(fonts["body"]), X.esc(fonts["ea"]), pg["index"])
    pph = _ph_attr(slots.get("pagenum")) or " type='sldNum' sz='quarter' idx='12'"
    shapes.append(X.text_sp(sid, "Slide Number Placeholder 4", geo["pagenum"], X.para_xml([fld], algn="r"), ph=pph, anchor="b"))
    return sid + 1


def _build_cover(pg, geo, tpl, fonts, info, lay):
    slots = lay["slots"]
    c = geo["colors"]
    la = info["lang_attr"]
    shapes, sid, ovf = [], 2, []
    tx, ty, tw, th = geo["title"]
    tpt, _, ov = X.fit_pt([pg["title"]], tw, th, min(36, geo["sizes"]["title"] + 2), geo["mins"]["title"], char_em=0.56)
    if ov:
        ovf.append("title")
    tph = _ph_attr(slots.get("title")) or " type='title'"
    shapes.append(X.text_sp(sid, "Title 1", geo["title"], X.para_xml([X.run_xml(
        pg["title"], tpt, c["accent"], bold=True, latin=fonts["title"], ea=fonts["ea"], lang=la)]), ph=tph))
    sid += 1
    bullets = pg.get("bullets") or []
    body_pt = None
    if bullets:
        bbox = geo["cover_body"]
        texts = [b["text"] for b in bullets]
        bpt, _, bov = X.fit_pt(texts, bbox[2], bbox[3], max(14, geo["sizes"]["body"] - 2), geo["mins"]["body"], char_em=0.54)
        if bov:
            ovf.append("body")
        body_pt = bpt
        paras = []
        for b in bullets:
            meta = bool(b.get("meta"))
            col = c["muted"] if meta else c["text"]
            paras.append(X.para_xml([X.run_xml(b["text"], bpt - (1 if meta and bpt > geo["mins"]["body"] else 0), col,
                                               italic=meta, latin=fonts["body"], ea=fonts["ea"], lang=la)],
                                    algn="l", spc_bef=8, line_pct=110))
        brec = slots.get("subtitle") or slots.get("body")
        bph = _ph_attr(brec)
        if bph:
            shapes.append(X.text_sp(sid, "Content Placeholder 2", bbox, "".join(paras), ph=bph, anchor="t"))
        else:
            shapes.append(X.text_sp(sid, "Cover Body", bbox, "".join(paras), anchor="t"))
        sid += 1
    w, h = geo["slide_w"], geo["slide_h"]
    bar_h = max(27432, int(round(h * 0.007)))
    shapes.insert(0, X.rect_xml(sid + 20, "Cover Underline", (tx, min(h - 91440, ty + th + 18288),
                                                              max(1828800, int(tw * 0.34)), max(36576, bar_h)), fill=c["accent"]))
    shapes.append(X.rect_xml(sid + 21, "Cover Bottom Bar", (0, h - bar_h, w, bar_h), fill=c["accent"]))
    sid = _footer_shapes(shapes, sid, pg, geo, tpl, fonts, info, slots)
    xml = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
           "<p:sld xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>"
           "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>") % (X.NS_A, X.NS_R, X.NS_P, X.grp_xml(), "".join(shapes))
    return xml, {"layout": lay["name"], "title_pt": tpt, "claim_pt": None, "body_pt": body_pt,
                 "evidence_pt": None, "overflow": ovf, "shapes": len(shapes)}


def _build_content(pg, geo, tpl, fonts, info, lay):
    slots = lay["slots"]
    c = geo["colors"]
    la = info["lang_attr"]
    shapes, sid, ovf = [], 2, []
    tx, ty, tw, th = geo["title"]
    tpt, _, ov = X.fit_pt([pg["title"]], tw, th, geo["sizes"]["title"], geo["mins"]["title"], char_em=0.56)
    sinfo = {"layout": lay["name"], "title_pt": tpt, "claim_pt": None, "body_pt": None, "evidence_pt": None, "overflow": ovf}
    if ov:
        ovf.append("title")
    tph = _ph_attr(slots.get("title")) or " type='title'"
    shapes.append(X.text_sp(sid, "Title 1", geo["title"], X.para_xml([X.run_xml(
        pg["title"], tpt, c["accent"], bold=True, latin=fonts["title"], ea=fonts["ea"], lang=la)]), ph=tph))
    sid += 1
    claim = pg.get("claim") or ""
    if claim:
        cx, cy, cw, ch = geo["claim"]
        cpt, _, cov = X.fit_pt([claim], cw, ch, geo["sizes"]["claim"], geo["mins"]["claim"], char_em=0.52)
        sinfo["claim_pt"] = cpt
        if cov:
            ovf.append("claim")
        bar_w = 45720
        if cx - bar_w - 45720 >= 18288 and ch > 137160:
            shapes.append(X.rect_xml(sid, "Claim Marker", (cx - bar_w - 45720, cy + 27432, bar_w, ch - 54864), fill=c["accent"]))
            sid += 1
        shapes.append(X.text_sp(sid, "Claim", geo["claim"], X.para_xml([X.run_xml(
            claim, cpt, c["text"], bold=False, latin=fonts["body"], ea=fonts["ea"], lang=la)], spc_bef=0, line_pct=105), anchor="ctr"))
        sid += 1
    bullets = pg.get("bullets") or []
    if bullets:
        bx, by, bw, bh = geo["bullets"]
        texts = [b["text"] for b in bullets]
        bpt, _, bov = X.fit_pt(texts, bw, bh, geo["sizes"]["body"], geo["mins"]["body"], indent_pt=18.0, char_em=0.54)
        sinfo["body_pt"] = bpt
        if bov:
            ovf.append("body")
        paras = []
        for b in bullets:
            meta = bool(b.get("meta"))
            col = c["muted"] if meta else c["text"]
            paras.append(X.para_xml([X.run_xml(b["text"], bpt, col, italic=meta, latin=fonts["body"], ea=fonts["ea"], lang=la)],
                                    bullet=("\u2013" if meta else "\u2022"), mar_l=228600, indent=-228600, spc_bef=6, line_pct=104))
        bph = _ph_attr(slots.get("body"))
        if bph:
            shapes.append(X.text_sp(sid, "Content Placeholder 2", geo["bullets"], "".join(paras), ph=bph))
        else:
            shapes.append(X.text_sp(sid, "Body", geo["bullets"], "".join(paras)))
        sid += 1
    lines = X.evidence_lines(pg, info["lang"], tpl) if pg.get("kind") != "title" else []
    if lines:
        ex, ey, ew, eh = geo["evidence"]
        ept, _, eov = X.fit_pt([t for t, _ in lines], ew, eh, geo["sizes"]["evidence"], geo["mins"]["evidence"], indent_pt=14.0, char_em=0.54)
        sinfo["evidence_pt"] = ept
        if eov:
            ovf.append("evidence")
        paras = []
        for i, (t, sty) in enumerate(lines):
            col = c["accent"] if sty == "h" else (c["muted"] if sty == "m" else c["text"])
            paras.append(X.para_xml([X.run_xml(t, ept, col, bold=(sty == "h"), italic=(sty == "m"), latin=fonts["body"], ea=fonts["ea"], lang=la)],
                                    bullet=None, spc_bef=0 if i == 0 else 5, line_pct=104))
        shapes.append(X.text_sp(sid, "Evidence Panel", geo["evidence"], "".join(paras), anchor="t", fill=c["panel"],
                                line=geo["line"], prst="roundRect", adj=2500, ins=(109728, 73152, 109728, 73152)))
        sid += 1
    sid = _footer_shapes(shapes, sid, pg, geo, tpl, fonts, info, slots)
    sinfo["shapes"] = len(shapes)
    xml = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
           "<p:sld xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>"
           "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>") % (X.NS_A, X.NS_R, X.NS_P, X.grp_xml(), "".join(shapes))
    return xml, sinfo


def _notes_slide_xml(notes, fonts, lang, notes_ph):
    paras = []
    for ln in [x.strip() for x in (notes or "").split("\n") if x.strip()]:
        la = "zh-CN" if lang == "zh" else "en-US"
        paras.append(X.para_xml([X.run_xml(ln, 12, "222222", latin=fonts["body"], ea=fonts["ea"], lang=la)], algn="l", spc_bef=4, line_pct=110))
    if not paras:
        paras.append("<a:p><a:endParaRPr lang='en-US'/></a:p>")
    box = (notes_ph or {}).get("box") or (685800, 4343400, 5486400, 4114800)
    ph = _ph_attr(notes_ph) or " type='body' idx='1'"
    body = X.text_sp(2, "Notes Placeholder 1", box, "".join(paras), ph=ph, anchor="t")
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<p:notes xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>") % (X.NS_A, X.NS_R, X.NS_P, X.grp_xml(), body)


def _update_content_types(ct, n_slides, notes_master_added):
    for pat in (r"<Override\s+PartName=['\"]/ppt/slides/slide\d+\.xml['\"][^>]*/>",
                r"<Override\s+PartName=['\"]/ppt/notesSlides/notesSlide\d+\.xml['\"][^>]*/>",
                r"<Override\s+PartName=['\"]/ppt/comments/comment\d+\.xml['\"][^>]*/>",
                r"<Override[^>]*PartName=['\"]/ppt/presentation\.xml['\"][^>]*/>"):
        ct = re.sub(pat, "", ct, flags=re.I)
    extra = ["<Override PartName='/ppt/presentation.xml' ContentType='%s'/>" % X.MIME["presentation"]]
    if notes_master_added and "/ppt/notesMasters/notesMaster1.xml" not in ct:
        extra.append("<Override PartName='/ppt/notesMasters/notesMaster1.xml' ContentType='%s'/>" % X.MIME["notesMaster"])
    if not re.search(r"Extension=['\"]rels['\"]", ct, re.I):
        extra.append("<Default Extension='rels' ContentType='%s'/>" % X.STATIC_EXT["rels"])
    if not re.search(r"Extension=['\"]xml['\"]", ct, re.I):
        extra.append("<Default Extension='xml' ContentType='%s'/>" % X.STATIC_EXT["xml"])
    for i in range(1, n_slides + 1):
        extra.append("<Override PartName='/ppt/slides/slide%d.xml' ContentType='%s'/>" % (i, X.MIME["slide"]))
        extra.append("<Override PartName='/ppt/notesSlides/notesSlide%d.xml' ContentType='%s'/>" % (i, X.MIME["notesSlide"]))
    if extra:
        ct = re.sub(r"</Types>\s*$", "".join(extra) + "</Types>", ct)
    return ct


def build_from_template(outline, template, baseline_path, baseline=None):
    try:
        with open(baseline_path, "rb") as fh:
            raw = fh.read()
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        raise TemplateError("template_unreadable")
    names = set(zf.namelist())
    tmap = _template_map(zf, names)
    cover_l, content_l = _choose_layouts(tmap["layouts"])
    pages = outline.get("pages") or []
    lang = outline.get("language", "en")
    geo_c = _content_geometry(template, baseline, content_l, len(pages), tmap)
    geo_cover = _cover_geometry(geo_c, cover_l)
    fonts = geo_c["fonts"]
    eff = dict(template)
    eff["fonts"] = fonts
    info = {"schema": WRITER_SCHEMA, "slides": [], "overflow_slots": [], "lang": lang,
            "lang_attr": "zh-CN" if lang == "zh" else "en-US", "warnings": list(geo_c["warnings"]),
            "adjusted": geo_c["adapted"], "template_mode": "preserved",
            "template_sha256": hashlib.sha256(raw).hexdigest(), "layout_parts_count": len(tmap["layouts"]),
            "theme_part": _basename(tmap["theme"])}
    parts = {}
    skip_pref = ("ppt/slides/", "ppt/notesSlides/", "ppt/comments/")
    skip_exact = {"ppt/presentation.xml", "ppt/_rels/presentation.xml.rels", "[Content_Types].xml"}
    for n in zf.namelist():
        if n.endswith("/") or any(n.startswith(p) for p in skip_pref) or n in skip_exact:
            continue
        parts[n] = zf.read(n)
    notes_master_path = tmap["notes_master"]
    notes_added = False
    notes_ph = None
    if notes_master_path:
        nm_root = _parse(zf, notes_master_path)
        for rec in _scan_phs(nm_root):
            if rec["dtype"] in ("body", "obj"):
                notes_ph = rec
                break
    else:
        theme = tmap["theme"]
        rel_theme = "../" + theme.split("/", 1)[1] if theme.startswith("ppt/") else theme
        parts["ppt/notesMasters/notesMaster1.xml"] = X.notes_master_xml(geo_c, eff)
        parts["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = X.rels_xml([("rId1", RT + "theme", rel_theme)])
        notes_master_path = "ppt/notesMasters/notesMaster1.xml"
        notes_added = True
    prels_path = "ppt/_rels/presentation.xml.rels"
    rel_entries = []
    max_id = 0
    has_notes_rel = False
    notes_rid = ""
    if prels_path in names:
        root = ET.fromstring(zf.read(prels_path))
        for rel in list(root):
            rid = rel.get("Id") or ""
            rtype = rel.get("Type") or ""
            m = re.match(r"rId(\d+)$", rid)
            if m:
                max_id = max(max_id, int(m.group(1)))
            if rtype.endswith("/slide"):
                continue
            if rtype.endswith("/notesMaster"):
                if notes_added:
                    continue
                has_notes_rel = True
                notes_rid = rid
            rel_entries.append({"Id": rid, "Type": rtype, "Target": rel.get("Target") or "", "TargetMode": rel.get("TargetMode") or ""})
    if notes_added or not has_notes_rel:
        max_id += 1
        notes_rid = "rId%d" % max_id
        rel_target = notes_master_path.split("/", 1)[1] if notes_master_path.startswith("ppt/") else notes_master_path
        rel_entries.append({"Id": notes_rid, "Type": RT + "notesMaster", "Target": rel_target, "TargetMode": ""})
    slide_rids = []
    for i in range(1, len(pages) + 1):
        max_id += 1
        rid = "rId%d" % max_id
        slide_rids.append(rid)
        rel_entries.append({"Id": rid, "Type": RT + "slide", "Target": "slides/slide%d.xml" % i, "TargetMode": ""})
    rxml = ["<?xml version='1.0' encoding='UTF-8' standalone='yes'?>", "<Relationships xmlns='%s'>" % X.NS_REL]
    for e in rel_entries:
        attrs = "Id='%s' Type='%s' Target='%s'" % (X.esc(e["Id"]), X.esc(e["Type"]), X.esc(e["Target"]))
        if e["TargetMode"]:
            attrs += " TargetMode='%s'" % X.esc(e["TargetMode"])
        rxml.append("<Relationship %s/>" % attrs)
    rxml.append("</Relationships>")
    parts[prels_path] = "".join(rxml)
    pxml = zf.read("ppt/presentation.xml").decode("utf-8")
    pxml = re.sub(r"<p:sldIdLst\s*/>", "", pxml)
    pxml = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>", "", pxml, flags=re.S)
    pxml = re.sub(r"<p14:sectionLst\b[^>]*>.*?</p14:sectionLst>", "", pxml, flags=re.S)
    sld_ids = "".join("<p:sldId id='%d' r:id='%s'/>" % (256 + i, slide_rids[i]) for i in range(len(slide_rids)))
    new_list = "<p:sldIdLst>%s</p:sldIdLst>" % sld_ids
    m = re.search(r"<p:sldSz\b", pxml)
    if m:
        pxml = pxml[:m.start()] + new_list + pxml[m.start():]
    else:
        pxml = pxml.replace("</p:presentation>", new_list + "</p:presentation>")
    if notes_added or "<p:notesMasterIdLst" not in pxml:
        pxml = re.sub(r"<p:notesMasterIdLst\s*/>", "", pxml)
        pxml = re.sub(r"<p:notesMasterIdLst>.*?</p:notesMasterIdLst>", "", pxml, flags=re.S)
        nm_lst = "<p:notesMasterIdLst><p:notesMasterId r:id='%s'/></p:notesMasterIdLst>" % notes_rid
        pxml = pxml.replace(new_list, nm_lst + new_list)
    parts["ppt/presentation.xml"] = pxml
    ct = zf.read("[Content_Types].xml").decode("utf-8")
    parts["[Content_Types].xml"] = _update_content_types(ct, len(pages), notes_added)
    title = outline.get("footer_paper") or outline.get("case_id") or "slides-paper"
    if "docProps/core.xml" in parts:
        parts["docProps/core.xml"] = X.core_xml(title)
    if "docProps/app.xml" in parts:
        parts["docProps/app.xml"] = X.app_xml(len(pages))
    for i, pg in enumerate(pages):
        n = i + 1
        is_cover = pg.get("kind") == "title"
        lay = cover_l if is_cover else content_l
        geo = geo_cover if is_cover else geo_c
        if is_cover:
            sxml, sinfo = _build_cover(pg, geo, eff, fonts, info, lay)
        else:
            sxml, sinfo = _build_content(pg, geo, eff, fonts, info, lay)
        sinfo = dict(sinfo)
        sinfo["index"] = pg.get("index", n)
        sinfo["kind"] = pg.get("kind", "")
        if sinfo.get("overflow"):
            info["overflow_slots"].append({"page": sinfo["index"], "slots": sinfo["overflow"]})
        info["slides"].append(sinfo)
        parts["ppt/slides/slide%d.xml" % n] = sxml
        rel_layout = "../" + lay["path"].split("/", 1)[1] if lay["path"].startswith("ppt/") else lay["path"]
        parts["ppt/slides/_rels/slide%d.xml.rels" % n] = X.rels_xml([
            ("rId1", RT + "slideLayout", rel_layout),
            ("rId2", RT + "notesSlide", "../notesSlides/notesSlide%d.xml" % n)])
        parts["ppt/notesSlides/notesSlide%d.xml" % n] = _notes_slide_xml(pg.get("notes", ""), fonts, lang, notes_ph)
        rel_nm = "../" + notes_master_path.split("/", 1)[1] if notes_master_path.startswith("ppt/") else notes_master_path
        parts["ppt/notesSlides/_rels/notesSlide%d.xml.rels" % n] = X.rels_xml([
            ("rId1", RT + "notesMaster", rel_nm),
            ("rId2", RT + "slide", "../slides/slide%d.xml" % n)])
    for nm in list(parts):
        if not (nm.endswith(".xml") or nm.endswith(".rels")):
            continue
        val = parts[nm]
        b = val.encode("utf-8") if isinstance(val, str) else val
        try:
            ET.fromstring(b)
        except Exception:
            raise TemplateError("invalid_xml:" + _basename(nm))
    for nm in list(parts):
        if not nm.endswith(".rels"):
            continue
        base = "" if nm == "_rels/.rels" else nm.rsplit("/_rels/", 1)[0]
        val = parts[nm]
        b = val.encode("utf-8") if isinstance(val, str) else val
        try:
            root = ET.fromstring(b)
        except Exception:
            raise TemplateError("invalid_rels")
        for rel in list(root):
            if rel.get("TargetMode") == "External":
                continue
            tgt = X._resolve_target(base, rel.get("Target") or "")
            if tgt not in parts:
                raise TemplateError("dangling_rel:" + _basename(nm))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for nm in sorted(parts):
            zi = zipfile.ZipInfo(nm, date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o600 << 16
            v = parts[nm]
            out.writestr(zi, v.encode("utf-8") if isinstance(v, str) else v)
    data = buf.getvalue()
    risky = sorted({f for k, f in fonts.items() if f and f not in SAFE_FONTS})
    media = sum(1 for nm in parts if nm.startswith("ppt/media/"))
    info.update({"slide_count": len(pages), "notes_count": len(pages), "size_bytes": len(data),
                 "sha256": hashlib.sha256(data).hexdigest(), "fonts": fonts,
                 "fonts_used": sorted({fonts["title"], fonts["body"]}), "font_risky": risky,
                 "font_substitution_risk": "high" if risky else "low",
                 "layouts": [content_l["name"], cover_l["name"]], "sizes_pt": geo_c["sizes"], "mins_pt": geo_c["mins"],
                 "colors": geo_c["colors"],
                 "geometry": {"slide_w": geo_c["slide_w"], "slide_h": geo_c["slide_h"], "title": geo_c["title"],
                              "claim": geo_c["claim"], "bullets": geo_c["bullets"], "evidence": geo_c["evidence"],
                              "footer": geo_c["footer"], "pagenum": geo_c["pagenum"]},
                 "placeholder_mode": "slides instantiate the template's own layout placeholders (ph attrs cloned); claim/evidence are explicit shapes",
                 "preserved_parts": len(parts), "preserved_media": media,
                 "preserved_theme": tmap["theme"]})
    if risky:
        info["warnings"].append("font_substitution_risk:" + ",".join(risky))
    if info["overflow_slots"]:
        info["warnings"].append("possible_text_overflow")
    return data, info
