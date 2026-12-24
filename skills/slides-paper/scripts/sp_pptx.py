"""Deterministic minimal OOXML (.pptx) writer and starting-deck reader for slides-paper.

Pure standard library. Every part is generated from the outline and the resolved
template spec, so identical inputs give byte-identical packages (fixed zip
timestamps). No network, no Office installation required.
"""
import hashlib
import io
import math
import re
import xml.etree.ElementTree as ET
import zipfile

from sp_extract import display_units
from sp_plan import SAFE_FONTS, sec_label

WRITER_SCHEMA = "slides-paper.pptx-writer/1"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
FIXED_DT = (2026, 1, 1, 0, 0, 0)
FIXED_ISO = "2026-01-01T00:00:00Z"
EMU_PER_PT = 12700.0
SLIDE_16x9 = (12192000, 6858000)
GAP_EMU = 45720
STATIC_EXT = {"rels": "application/vnd.openxmlformats-package.relationships+xml", "xml": "application/xml"}
MIME = {
    "presentation": "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    "master": "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml",
    "layout": "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml",
    "slide": "application/vnd.openxmlformats-officedocument.presentationml.slide+xml",
    "notesMaster": "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml",
    "notesSlide": "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml",
    "theme": "application/vnd.openxmlformats-officedocument.theme+xml",
    "presProps": "application/vnd.openxmlformats-officedocument.presentationml.presProps+xml",
    "viewProps": "application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml",
    "tableStyles": "application/vnd.openxmlformats-officedocument.presentationml.tableStyles+xml",
    "core": "application/vnd.openxmlformats-package.core-properties+xml",
    "app": "application/vnd.openxmlformats-officedocument.extended-properties+xml",
}
ROLE_LABELS = {"primary": ("\u652f\u6491\u4e3b\u5f20", "supports claim"), "context": ("\u4e0a\u4e0b\u6587", "context"),
               "method_illustration": ("\u65b9\u6cd5\u793a\u610f", "method illustration"),
               "conclusion": ("\u7ed3\u8bba\u56de\u6263", "takeaway"), "index": ("\u7d22\u5f15", "index")}
KIND_TAGS = {"schematic": ("\u793a\u610f\u56fe", "schematic"), "data": ("\u6570\u636e", "data")}
LAYOUT_CONTENT = "Title and Content"
LAYOUT_COVER = "Title Slide"


class BaselineError(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, code + ((": " + detail) if detail else ""))
        self.code = code
        self.detail = detail


_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufeff\ufffe\uffff]")


def esc(s):
    s = _BAD_XML.sub("", str(s))
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s.replace('"', "&quot;")


def _hex(v, default):
    return v.upper() if isinstance(v, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", v) else default


def _box(b):
    b = b if isinstance(b, dict) else {}
    return (int(b.get("x", 0)), int(b.get("y", 0)), int(b.get("w", 0)), int(b.get("h", 0)))


def fit_pt(paragraphs, box_w, box_h, start_pt, min_pt, indent_pt=0.0, line=1.24, char_em=0.54):
    """Deterministic font-size estimate: largest size in [min_pt, start_pt] that
    fits the paragraph list, else min_pt with overflow=True. Unit = half an em
    for Latin, one em per wide glyph (display_units)."""
    w = max(8.0, box_w / EMU_PER_PT - 14.4 - indent_pt)
    h = max(8.0, box_h / EMU_PER_PT - 7.2)
    mn = float(min_pt)
    pt = max(float(start_pt), mn)
    last_lines = 1
    while pt >= mn - 1e-9:
        cap = max(1.0, w / (char_em * pt))
        lines = 0
        for t in paragraphs:
            lines += max(1, int(math.ceil(display_units(t) / cap - 1e-9)))
        need = lines * pt * line + max(0, len(paragraphs) - 1) * 0.45 * pt
        last_lines = lines
        if need <= h:
            return int(round(pt)), lines, False
        pt -= 0.5
    return int(round(mn)), last_lines, True


def run_xml(text, pt, color, bold=False, italic=False, latin="Arial", ea="Microsoft YaHei", lang="en-US"):
    rpr = ("<a:rPr lang='%s' altLang='%s' sz='%d' b='%d' i='%d' dirty='0'><a:solidFill><a:srgbClr val='%s'/></a:solidFill>"
           "<a:latin typeface='%s'/><a:ea typeface='%s'/><a:cs typeface='%s'/></a:rPr>") % (
        lang, "zh-CN" if lang == "en-US" else "en-US", int(round(pt * 100)), 1 if bold else 0, 1 if italic else 0,
        _hex(color, "222222"), esc(latin), esc(ea), esc(latin))
    return "<a:r>%s<a:t>%s</a:t></a:r>" % (rpr, esc(text))


def para_xml(runs, algn="l", bullet=None, mar_l=0, indent=0, spc_bef=0, line_pct=100):
    attrs = " algn='%s'" % algn
    if mar_l or indent:
        attrs += " marL='%d' indent='%d'" % (int(mar_l), int(indent))
    inner = ""
    if line_pct and int(line_pct) != 100:
        inner += "<a:lnSpc><a:spcPct val='%d'/></a:lnSpc>" % (int(line_pct) * 1000)
    if spc_bef:
        inner += "<a:spcBef><a:spcPts val='%d'/></a:spcBef>" % int(round(spc_bef * 100))
    if bullet:
        inner += "<a:buFont typeface='Arial'/><a:buChar char='%s'/>" % esc(bullet)
    else:
        inner += "<a:buNone/>"
    ppr = "<a:pPr%s>%s</a:pPr>" % (attrs, inner)
    if not runs:
        return "<a:p>%s<a:endParaRPr lang='en-US'/></a:p>" % ppr
    return "<a:p>%s%s</a:p>" % (ppr, "".join(runs))


def grp_xml():
    return ("<p:nvGrpSpPr><p:cNvPr id='1' name=''/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>"
            "<a:off x='0' y='0'/><a:ext cx='0' cy='0'/><a:chOff x='0' y='0'/><a:chExt cx='0' cy='0'/></a:xfrm></p:grpSpPr>")


def rect_xml(sid, name, box, fill=None, line=None, prst="rect", adj=None):
    x, y, w, h = box
    av = "<a:gd name='adj' fmla='val %d'/>" % adj if adj is not None else ""
    fillx = ("<a:solidFill><a:srgbClr val='%s'/></a:solidFill>" % _hex(fill, "1F3864")) if fill else "<a:noFill/>"
    ln = ("<a:ln w='9525'><a:solidFill><a:srgbClr val='%s'/></a:solidFill></a:ln>" % _hex(line, "D9D9D9")) if line else "<a:ln><a:noFill/></a:ln>"
    return ("<p:sp><p:nvSpPr><p:cNvPr id='%d' name='%s'/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm>"
            "<a:off x='%d' y='%d'/><a:ext cx='%d' cy='%d'/></a:xfrm><a:prstGeom prst='%s'><a:avLst>%s</a:avLst></a:prstGeom>%s%s"
            "</p:spPr></p:sp>") % (sid, esc(name), x, y, w, h, prst, av, fillx, ln)


def text_sp(sid, name, box, paras_xml, ph=None, anchor="t", fill=None, line=None, prst="rect", adj=None,
            ins=(91440, 45720, 91440, 45720)):
    x, y, w, h = box
    if ph is not None:
        nv = ("<p:nvSpPr><p:cNvPr id='%d' name='%s'/><p:cNvSpPr><a:spLocks noGrp='1'/></p:cNvSpPr>"
              "<p:nvPr><p:ph%s/></p:nvPr></p:nvSpPr>") % (sid, esc(name), ph)
        sppr = ("<p:spPr><a:xfrm><a:off x='%d' y='%d'/><a:ext cx='%d' cy='%d'/></a:xfrm></p:spPr>"
                % (x, y, w, h))
    else:
        av = "<a:gd name='adj' fmla='val %d'/>" % adj if adj is not None else ""
        fillx = ("<a:solidFill><a:srgbClr val='%s'/></a:solidFill>" % _hex(fill, "F2F4F8")) if fill else "<a:noFill/>"
        ln = ("<a:ln w='9525'><a:solidFill><a:srgbClr val='%s'/></a:solidFill></a:ln>" % _hex(line, "D9D9D9")) if line else "<a:ln><a:noFill/></a:ln>"
        nv = "<p:nvSpPr><p:cNvPr id='%d' name='%s'/><p:cNvSpPr%s/><p:nvPr/></p:nvSpPr>" % (
            sid, esc(name), " txBox='1'" if (prst == "rect" and not fill and not line) else "")
        sppr = ("<p:spPr><a:xfrm><a:off x='%d' y='%d'/><a:ext cx='%d' cy='%d'/></a:xfrm><a:prstGeom prst='%s'>"
                "<a:avLst>%s</a:avLst></a:prstGeom>%s%s</p:spPr>") % (x, y, w, h, prst, av, fillx, ln)
    bodypr = ("<a:bodyPr wrap='square' lIns='%d' tIns='%d' rIns='%d' bIns='%d' anchor='%s'><a:normAutofit/></a:bodyPr>" % (
        ins[0], ins[1], ins[2], ins[3], anchor))
    return "<p:sp>%s%s<p:txBody>%s<a:lstStyle/>%s</p:txBody></p:sp>" % (nv, sppr, bodypr, paras_xml)


def rels_xml(pairs):
    out = ["<?xml version='1.0' encoding='UTF-8' standalone='yes'?>", "<Relationships xmlns='%s'>" % NS_REL]
    for rid, rtype, target in pairs:
        out.append("<Relationship Id='%s' Type='%s' Target='%s'/>" % (rid, rtype, target))
    out.append("</Relationships>")
    return "".join(out)


def _lvl(sz_pt, color, latin, ea, bold=False, mar_l=0, indent=0, bullet=None, algn="l"):
    attrs = " algn='%s'" % algn
    if mar_l or indent:
        attrs += " marL='%d' indent='%d'" % (int(mar_l), int(indent))
    inner = ""
    if bullet:
        inner += "<a:buFont typeface='Arial'/><a:buChar char='%s'/>" % esc(bullet)
    else:
        inner += "<a:buNone/>"
    inner += ("<a:defRPr sz='%d' b='%d'><a:solidFill><a:srgbClr val='%s'/></a:solidFill><a:latin typeface='%s'/>"
              "<a:ea typeface='%s'/></a:defRPr>") % (int(round(sz_pt * 100)), 1 if bold else 0, _hex(color, "222222"), esc(latin), esc(ea))
    return "<a:lvl1pPr%s>%s</a:lvl1pPr>" % (attrs, inner)


def layout_ph(sid, name, box, ph, lst, anchor="t"):
    x, y, w, h = box
    nv = ("<p:nvSpPr><p:cNvPr id='%d' name='%s'/><p:cNvSpPr><a:spLocks noGrp='1'/></p:cNvSpPr>"
          "<p:nvPr><p:ph%s/></p:nvPr></p:nvSpPr>") % (sid, esc(name), ph)
    sppr = ("<p:spPr><a:xfrm><a:off x='%d' y='%d'/><a:ext cx='%d' cy='%d'/></a:xfrm><a:prstGeom prst='rect'><a:avLst/></a:prstGeom>"
            "<a:noFill/><a:ln><a:noFill/></a:ln></p:spPr>") % (x, y, w, h)
    return ("<p:sp>%s%s<p:txBody><a:bodyPr wrap='square' lIns='91440' tIns='45720' rIns='91440' bIns='45720' anchor='%s'>"
            "<a:normAutofit/></a:bodyPr><a:lstStyle>%s</a:lstStyle><a:p><a:endParaRPr lang='en-US'/></a:p></p:txBody></p:sp>") % (
        nv, sppr, anchor, lst)


def _title_lst(geo, tpl, algn="l"):
    return _lvl(geo["sizes"]["title"], geo["colors"]["accent"], tpl["fonts"].get("title", "Georgia"),
                tpl["fonts"].get("ea", "Microsoft YaHei"), bold=True, algn=algn)


def _body_lst(geo, tpl, algn="l"):
    fonts = tpl["fonts"]
    return _lvl(geo["sizes"]["body"], geo["colors"]["text"], fonts.get("body", fonts.get("latin", "Arial")),
                fonts.get("ea", "Microsoft YaHei"), mar_l=228600, indent=-228600, bullet="\u2022", algn=algn)


def _footer_lst(geo, tpl):
    fonts = tpl["fonts"]
    return _lvl(geo["sizes"]["footer"], geo["colors"]["muted"], fonts.get("body", "Arial"), fonts.get("ea", "Microsoft YaHei"))


def master_xml(geo, tpl):
    w, h = geo["slide_w"], geo["slide_h"]
    bar_h = max(45720, int(round(h * 0.013)))
    shapes = [rect_xml(2, "Accent Bar", (0, 0, w, bar_h), fill=geo["colors"]["accent"])]
    shapes.append(layout_ph(3, "Title Placeholder 1", geo["title"], " type='title' style='title'", _title_lst(geo, tpl), anchor="b"))
    shapes.append(layout_ph(4, "Body Placeholder 2", geo["bullets"], " type='body' idx='1' style='body'", _body_lst(geo, tpl)))
    shapes.append(layout_ph(5, "Footer Placeholder 3", geo["footer"], " type='ftr' sz='quarter' idx='11'", _footer_lst(geo, tpl)))
    shapes.append(layout_ph(6, "Slide Number Placeholder 4", geo["pagenum"], " type='sldNum' sz='quarter' idx='12'", _footer_lst(geo, tpl), anchor="r"))
    cmap = ("<p:clrMap bg1='lt1' tx1='dk1' bg2='lt2' tx2='dk2' accent1='accent1' accent2='accent2' accent3='accent3' "
            "accent4='accent4' accent5='accent5' accent6='accent6' hlink='hlink' folHlink='folHlink'/>")
    tx = ("<p:txStyles><p:titleStyle>%s</p:titleStyle><p:bodyStyle>%s</p:bodyStyle><p:otherStyle>%s</p:otherStyle></p:txStyles>" % (
        _title_lst(geo, tpl), _body_lst(geo, tpl), _footer_lst(geo, tpl)))
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<p:sldMaster xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:bg><p:bgRef idx='1001'><a:schemeClr val='bg1'/></p:bgRef></p:bg>"
            "<p:spTree>%s%s</p:spTree></p:cSld>%s<p:sldLayoutIdLst><p:sldLayoutId id='2147483649' r:id='rId1'/>"
            "<p:sldLayoutId id='2147483650' r:id='rId2'/></p:sldLayoutIdLst>%s</p:sldMaster>") % (
        NS_A, NS_R, NS_P, grp_xml(), "".join(shapes), cmap, tx)


def layout_xml(kind, geo, tpl):
    is_cover = kind == "cover"
    name = LAYOUT_COVER if is_cover else LAYOUT_CONTENT
    ltype = "title" if is_cover else "obj"
    body_anchor = "ctr" if is_cover else "t"
    shapes = [layout_ph(2, "Title 1", geo["title"], " type='title'", _title_lst(geo, tpl), anchor="b"),
              layout_ph(3, "Content Placeholder 2", geo["body"], " type='body' idx='1'", _body_lst(geo, tpl), anchor=body_anchor),
              layout_ph(4, "Footer Placeholder 3", geo["footer"], " type='ftr' sz='quarter' idx='11'", _footer_lst(geo, tpl)),
              layout_ph(5, "Slide Number Placeholder 4", geo["pagenum"], " type='sldNum' sz='quarter' idx='12'", _footer_lst(geo, tpl), anchor="r")]
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<p:sldLayout xmlns:a='%s' xmlns:r='%s' xmlns:p='%s' type='%s' preserve='1'><p:cSld name='%s'><p:spTree>%s%s</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>") % (
        NS_A, NS_R, NS_P, ltype, esc(name), grp_xml(), "".join(shapes))


def notes_master_xml(geo, tpl):
    fonts = tpl["fonts"]
    box = (685800, 4343400, 5486400, 4114800)
    lst = _lvl(12, geo["colors"]["text"], fonts.get("body", "Arial"), fonts.get("ea", "Microsoft YaHei"))
    cmap = ("<p:clrMap bg1='lt1' tx1='dk1' bg2='lt2' tx2='dk2' accent1='accent1' accent2='accent2' accent3='accent3' "
            "accent4='accent4' accent5='accent5' accent6='accent6' hlink='hlink' folHlink='folHlink'/>")
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<p:notesMaster xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:bg><p:bgRef idx='1001'><a:schemeClr val='bg1'/></p:bgRef></p:bg>"
            "<p:spTree>%s%s</p:spTree></p:cSld>%s<p:notesStyle>%s</p:notesStyle></p:notesMaster>") % (
        NS_A, NS_R, NS_P, grp_xml(), layout_ph(2, "Notes Placeholder 1", box, " type='body' idx='1'", lst), cmap, lst)


def theme_xml(geo, tpl, name):
    c = geo["colors"]
    fonts = tpl["fonts"]
    accents = [c["accent"], "2E75B6", "548235", "BF8F00", "C55A11", "7030A0"]
    if any(x.upper() == c["accent"] for x in accents[1:]):
        accents = [c["accent"], "4472C4", "70AD47", "ED7D31", "FFC000", "5B9BD5"]
    clr = ("<a:clrScheme name='%s'><a:dk1><a:sysClr val='windowText' lastClr='000000'/></a:dk1><a:lt1><a:sysClr val='window' lastClr='FFFFFF'/></a:lt1>"
           "<a:dk2><a:srgbClr val='%s'/></a:dk2><a:lt2><a:srgbClr val='%s'/></a:lt2>") % (esc(name), c["text"], c["panel"])
    for i, a in enumerate(accents):
        clr += "<a:accent%d><a:srgbClr val='%s'/></a:accent%d>" % (i + 1, a, i + 1)
    clr += "<a:hlink><a:srgbClr val='0563C1'/></a:hlink><a:folHlink><a:srgbClr val='954F72'/></a:folHlink></a:clrScheme>"
    fnt = ("<a:fontScheme name='%s'><a:majorFont><a:latin typeface='%s'/><a:ea typeface='%s'/><a:cs typeface='%s'/></a:majorFont>"
           "<a:minorFont><a:latin typeface='%s'/><a:ea typeface='%s'/><a:cs typeface='%s'/></a:minorFont></a:fontScheme>") % (
        esc(name), esc(fonts.get("title", "Georgia")), esc(fonts.get("ea", "Microsoft YaHei")), esc(fonts.get("latin", "Arial")),
        esc(fonts.get("body", fonts.get("latin", "Arial"))), esc(fonts.get("ea", "Microsoft YaHei")), esc(fonts.get("latin", "Arial")))
    solid = "<a:solidFill><a:schemeClr val='phClr'/></a:solidFill>"
    ln = "<a:ln w='6350' cap='flat' cmpd='sng' algn='ctr'><a:solidFill><a:schemeClr val='phClr'/></a:solidFill><a:prstDash val='solid'/></a:ln>"
    fmt = ("<a:fmtScheme name='slides-paper'><a:fillStyleLst>%s</a:fillStyleLst><a:lnStyleLst>%s</a:lnStyleLst>"
           "<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>"
           "<a:bgFillStyleLst>%s</a:bgFillStyleLst></a:fmtScheme>") % (solid * 3, ln * 3, solid * 3)
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<a:theme xmlns:a='%s' name='%s'><a:themeElements>%s%s%s</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>") % (
        NS_A, esc(name), clr, fnt, fmt)


def presentation_xml(n_slides, w, h):
    ids = "".join("<p:sldId id='%d' r:id='rId%d'/>" % (256 + i, 6 + i) for i in range(n_slides))
    sz = " cx='%d' cy='%d'" % (w, h) + (" type='screen16x9'" if (w, h) == SLIDE_16x9 else "")
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<p:presentation xmlns:a='%s' xmlns:r='%s' xmlns:p='%s' saveSubsetFonts='1'>"
            "<p:sldMasterIdLst><p:sldMasterId id='2147483648' r:id='rId1'/></p:sldMasterIdLst>"
            "<p:notesMasterIdLst><p:notesMasterId r:id='rId2'/></p:notesMasterIdLst>"
            "<p:sldIdLst>%s</p:sldIdLst><p:sldSz%s/><p:notesSz cx='6858000' cy='9144000'/></p:presentation>") % (
        NS_A, NS_R, NS_P, ids, sz)


def presentation_rels(n_slides):
    pairs = [("rId1", RT + "slideMaster", "slideMasters/slideMaster1.xml"),
             ("rId2", RT + "notesMaster", "notesMasters/notesMaster1.xml"),
             ("rId3", RT + "presProps", "presProps.xml"),
             ("rId4", RT + "viewProps", "viewProps.xml"),
             ("rId5", RT + "tableStyles", "tableStyles.xml")]
    for i in range(n_slides):
        pairs.append(("rId%d" % (6 + i), RT + "slide", "slides/slide%d.xml" % (i + 1)))
    return rels_xml(pairs)


def content_types_xml(n_slides):
    out = ["<?xml version='1.0' encoding='UTF-8' standalone='yes'?>", "<Types xmlns='%s'>" % NS_CT]
    for ext, ct in STATIC_EXT.items():
        out.append("<Default Extension='%s' ContentType='%s'/>" % (ext, ct))
    parts = [("/ppt/presentation.xml", "presentation"), ("/ppt/slideMasters/slideMaster1.xml", "master"),
             ("/ppt/slideLayouts/slideLayout1.xml", "layout"), ("/ppt/slideLayouts/slideLayout2.xml", "layout"),
             ("/ppt/notesMasters/notesMaster1.xml", "notesMaster"), ("/ppt/theme/theme1.xml", "theme"),
             ("/ppt/presProps.xml", "presProps"), ("/ppt/viewProps.xml", "viewProps"),
             ("/ppt/tableStyles.xml", "tableStyles"), ("/docProps/core.xml", "core"), ("/docProps/app.xml", "app")]
    for i in range(n_slides):
        parts.append(("/ppt/slides/slide%d.xml" % (i + 1), "slide"))
        parts.append(("/ppt/notesSlides/notesSlide%d.xml" % (i + 1), "notesSlide"))
    for pn, key in parts:
        out.append("<Override PartName='%s' ContentType='%s'/>" % (pn, MIME[key]))
    out.append("</Types>")
    return "".join(out)


def pres_props_xml():
    return "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n<p:presentationPr xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'/>" % (NS_A, NS_R, NS_P)


def view_props_xml():
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n<p:viewPr xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'>"
            "<p:normalViewPr><p:restoredLeft sz='15620'/><p:restoredTop sz='94660'/></p:normalViewPr><p:slideViewPr><p:cSldViewPr>"
            "<p:cViewPr varScale='1'><p:scale><a:sx n='100' d='100'/><a:sy n='100' d='100'/></p:scale><p:origin x='0' y='0'/></p:cViewPr>"
            "<p:guideLst/></p:cSldViewPr></p:slideViewPr><p:notesTextViewPr><p:cViewPr><p:scale><a:sx n='100' d='100'/>"
            "<a:sy n='100' d='100'/></p:scale><p:origin x='0' y='0'/></p:cViewPr></p:notesTextViewPr><p:gridSpacing cx='76200' cy='76200'/></p:viewPr>") % (
        NS_A, NS_R, NS_P)


def table_styles_xml():
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<a:tblStyleLst xmlns:a='%s' def='{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}'/>") % NS_A


def core_xml(title, author="slides-paper"):
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<cp:coreProperties xmlns:cp='http://schemas.openxmlformats.org/package/2006/metadata/core-properties' "
            "xmlns:dc='http://purl.org/dc/elements/1.1/' xmlns:dcterms='http://purl.org/dc/terms/' "
            "xmlns:dcmitype='http://purl.org/dc/dcmitype/' xmlns:xsi='http://www.w3.org/2001/XMLSchema-instance'>"
            "<dc:title>%s</dc:title><dc:creator>%s</dc:creator><cp:lastModifiedBy>%s</cp:lastModifiedBy>"
            "<dcterms:created xsi:type='dcterms:W3CDTF'>%s</dcterms:created>"
            "<dcterms:modified xsi:type='dcterms:W3CDTF'>%s</dcterms:modified></cp:coreProperties>") % (
        esc(title), esc(author), esc(author), FIXED_ISO, FIXED_ISO)


def app_xml(n_slides):
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<Properties xmlns='http://schemas.openxmlformats.org/officeDocument/2006/extended-properties' "
            "xmlns:vt='http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes'><Application>slides-paper (python stdlib)</Application>"
            "<PresentationFormat>Widescreen</PresentationFormat><Slides>%d</Slides><Notes>%d</Notes><Company></Company><AppVersion>1.0</AppVersion></Properties>") % (n_slides, n_slides)


def _role_label(role, lang):
    head = role.split(":")[0]
    pair = ROLE_LABELS.get(head)
    if pair:
        return pair[0 if lang == "zh" else 1]
    if head == "bullet" and ":" in role:
        n = role.split(":", 1)[1]
        return ("\u8981\u70b9 " + n) if lang == "zh" else ("bullet " + n)
    return role


def evidence_lines(pg, lang, tpl):
    zh = lang == "zh"
    lines = []
    if pg.get("kind") == "backup":
        inv_ev = [e for e in pg.get("evidence", []) if e.get("type") in ("figure", "table")]
        n_schem = sum(1 for e in inv_ev if e.get("kind") == "schematic")
        n_data = len(inv_ev) - n_schem
        lines.append(("\u56fe\u4f8b" if zh else "Legend", "h"))
        lines.append((("schematic\uff08%d\uff09\uff1a\u65b9\u6cd5\u793a\u610f\uff0c\u4e0d\u80fd\u5f53\u4f5c\u5b9e\u9a8c\u6570\u636e" if zh else "schematic (%d): method illustration, never numeric evidence") % n_schem, "b"))
        lines.append((("data\uff08%d\uff09\uff1a\u5b9e\u6d4b/\u8ba1\u7b97\u6570\u636e\uff0c\u53ef\u652f\u6491\u6570\u503c\u4e3b\u5f20" if zh else "data (%d): measured or computed data supporting numeric claims") % n_data, "b"))
        lines.append((("\u89c4\u5219\uff1a\u6b63\u6587\u63d0\u5230\u4f46\u6e05\u5355\u7f3a\u5931\u7684\u7f16\u53f7\u4e0d\u4f1a\u88ab\u6807\u4e3a\u8bc1\u636e\uff1b\u8865\u5145\u6750\u6599\u5f15\u7528\u5355\u5217\uff0c\u4e0d\u6df7\u5165\u4e3b\u6587\u8bc1\u636e\u3002" if zh else
                   "Rule: labels mentioned in text but absent from the inventory are never marked as evidence; supplementary items stay separate."), "m"))
        return lines
    seen = set()
    for ev in pg.get("evidence", []):
        t = ev.get("type")
        if t in ("figure", "table"):
            panel = ev.get("panel") or ""
            tag = (ev.get("key"), panel, ev.get("role"))
            if tag in seen:
                continue
            seen.add(tag)
            label = (ev.get("label_zh") if zh else ev.get("label")) or ev.get("label") or ev.get("key") or ""
            ktag = KIND_TAGS.get(ev.get("kind"), (str(ev.get("kind")), str(ev.get("kind"))))[0 if zh else 1]
            lines.append(("%s%s  [%s]" % (label, panel, ktag), "h"))
            cs = ev.get("caption_span") or [0, 0]
            det = (("\u56fe\u6ce8\u5b9a\u4f4d %s \u00b7 \u5b57\u7b26 %d-%d \u00b7 %s" if zh else "caption %s \u00b7 span %d-%d \u00b7 %s") % (
                ev.get("caption_para") or "-", cs[0], cs[1], _role_label(ev.get("role", ""), lang)))
            mp = ev.get("mention_para")
            if mp and ev.get("role") not in ("index", "method_illustration"):
                det += ((" \u00b7 \u6b63\u6587 %s" if zh else " \u00b7 cited at %s") % mp)
            lines.append((det, "b"))
        elif t == "section" and ev.get("role") != "title":
            sp = ev.get("span") or [0, 0]
            sec = sec_label(ev.get("section", "other"), lang)
            lines.append(("\u539f\u6587\u5b9a\u4f4d" if zh else "Source locator", "h"))
            if zh:
                lines.append(("%s %s \u00b7 \u5b57\u7b26 %d-%d" % (sec, ev.get("para_id") or "-", sp[0], sp[1]), "b"))
            else:
                lines.append(("%s %s \u00b7 span %d-%d" % (sec, ev.get("para_id") or "-", sp[0], sp[1]), "b"))
        if len(lines) >= 14:
            break
    return lines


def notes_slide_xml(notes, fonts, lang):
    paras = []
    for ln in [x.strip() for x in (notes or "").split("\n") if x.strip()]:
        la = "zh-CN" if lang == "zh" else "en-US"
        paras.append(para_xml([run_xml(ln, 12, "222222", latin=fonts["body"], ea=fonts["ea"], lang=la)], algn="l", spc_bef=4, line_pct=110))
    if not paras:
        paras.append("<a:p><a:endParaRPr lang='en-US'/></a:p>")
    body = text_sp(2, "Notes Placeholder 1", (685800, 4343400, 5486400, 4114800), "".join(paras), ph=" type='body' idx='1'", anchor="t")
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            "<p:notes xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>") % (NS_A, NS_R, NS_P, grp_xml(), body)


def _footer_shapes(shapes, sid, pg, geo, tpl, fonts, info):
    c = geo["colors"]
    la = info["lang_attr"]
    footer = pg.get("footer") or ""
    if footer:
        fpt, _, _ = fit_pt([footer], geo["footer"][2], geo["footer"][3], geo["sizes"]["footer"], geo["mins"]["footer"])
        shapes.append(text_sp(sid, "Footer Placeholder 3", geo["footer"], para_xml([
            run_xml(footer, fpt, c["muted"], latin=fonts["body"], ea=fonts["ea"], lang=la)]), ph=" type='ftr' sz='quarter' idx='11'", anchor="b"))
        sid += 1
    ppt_, _, _ = fit_pt(["%d / %d" % (pg["index"], geo.get("total", pg["index"]))], geo["pagenum"][2], geo["pagenum"][3], geo["sizes"]["footer"], geo["mins"]["footer"])
    fld = ("<a:fld id='{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}' type='slidenum'><a:rPr lang='%s' altLang='%s' sz='%d' dirty='0'>"
           "<a:solidFill><a:srgbClr val='%s'/></a:solidFill><a:latin typeface='%s'/><a:ea typeface='%s'/></a:rPr><a:t>%d</a:t></a:fld>") % (
        la, "zh-CN" if la == "en-US" else "en-US", int(round(ppt_ * 100)), _hex(c["muted"], "666666"), esc(fonts["body"]), esc(fonts["ea"]), pg["index"])
    shapes.append(text_sp(sid, "Slide Number Placeholder 4", geo["pagenum"], para_xml([fld], algn="r"), ph=" type='sldNum' sz='quarter' idx='12'", anchor="b"))
    sid += 1
    return sid


def build_cover(pg, geo, tpl, fonts, info):
    c = geo["colors"]
    la = info["lang_attr"]
    shapes = []
    sid = 2
    tx, ty, tw, th = geo["title"]
    tpt, _, ov = fit_pt([pg["title"]], tw, th, min(36, geo["sizes"]["title"] + 2), geo["mins"]["title"], char_em=0.56)
    ovf = ["title"] if ov else []
    shapes.append(text_sp(sid, "Title 1", geo["title"], para_xml([run_xml(pg["title"], tpt, c["accent"], bold=True, latin=fonts["title"], ea=fonts["ea"], lang=la)]), ph=" type='title'"))
    sid += 1
    bullets = pg.get("bullets") or []
    body_pt = None
    if bullets:
        texts = [b["text"] for b in bullets]
        bpt, _, bov = fit_pt(texts, geo["body"][2], geo["body"][3], max(14, geo["sizes"]["body"] - 2), geo["mins"]["body"], char_em=0.54)
        if bov:
            ovf.append("body")
        body_pt = bpt
        paras = []
        for b in bullets:
            meta = bool(b.get("meta"))
            col = c["muted"] if meta else c["text"]
            paras.append(para_xml([run_xml(b["text"], bpt - (1 if meta and bpt > geo["mins"]["body"] else 0), col, italic=meta,
                                             latin=fonts["body"], ea=fonts["ea"], lang=la)], algn="l", spc_bef=8, line_pct=110))
        shapes.append(text_sp(sid, "Content Placeholder 2", geo["body"], "".join(paras), ph=" type='body' idx='1'", anchor="t"))
        sid += 1
    w, h = geo["slide_w"], geo["slide_h"]
    shapes.insert(0, rect_xml(sid + 20, "Cover Underline", (tx, min(h - 91440, ty + th + 18288), max(1828800, int(tw * 0.34)), max(36576, int(round(h * 0.007)))), fill=c["accent"]))
    shapes.append(rect_xml(sid + 21, "Cover Bottom Bar", (0, h - max(27432, int(round(h * 0.007))), w, max(27432, int(round(h * 0.007)))), fill=c["accent"]))
    sid = _footer_shapes(shapes, sid, pg, geo, tpl, fonts, info)
    xml = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
           "<p:sld xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>"
           "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>") % (NS_A, NS_R, NS_P, grp_xml(), "".join(shapes))
    return xml, {"layout": LAYOUT_COVER, "title_pt": tpt, "claim_pt": None, "body_pt": body_pt, "evidence_pt": None, "overflow": ovf, "shapes": len(shapes)}


def build_content(pg, geo, tpl, fonts, info):
    c = geo["colors"]
    la = info["lang_attr"]
    zh = info["lang"] == "zh"
    shapes = []
    sid = 2
    ovf = []
    sinfo = {"layout": LAYOUT_CONTENT, "title_pt": None, "claim_pt": None, "body_pt": None, "evidence_pt": None, "overflow": ovf}
    tx, ty, tw, th = geo["title"]
    tpt, _, ov = fit_pt([pg["title"]], tw, th, geo["sizes"]["title"], geo["mins"]["title"], char_em=0.56)
    sinfo["title_pt"] = tpt
    if ov:
        ovf.append("title")
    shapes.append(text_sp(sid, "Title 1", geo["title"], para_xml([run_xml(pg["title"], tpt, c["accent"], bold=True, latin=fonts["title"], ea=fonts["ea"], lang=la)]), ph=" type='title'"))
    sid += 1
    claim = pg.get("claim") or ""
    if claim:
        cx, cy, cw, ch = geo["claim"]
        cpt, _, cov = fit_pt([claim], cw, ch, geo["sizes"]["claim"], geo["mins"]["claim"], char_em=0.52)
        sinfo["claim_pt"] = cpt
        if cov:
            ovf.append("claim")
        bar_w = 45720
        if cx - bar_w - 45720 >= 18288 and ch > 137160:
            shapes.append(rect_xml(sid, "Claim Marker", (cx - bar_w - 45720, cy + 27432, bar_w, ch - 54864), fill=c["accent"]))
            sid += 1
        shapes.append(text_sp(sid, "Claim", geo["claim"], para_xml([run_xml(claim, cpt, c["text"], bold=False, latin=fonts["body"], ea=fonts["ea"], lang=la)], spc_bef=0, line_pct=105), anchor="ctr"))
        sid += 1
    bullets = pg.get("bullets") or []
    if bullets:
        bx, by, bw, bh = geo["bullets"]
        texts = [b["text"] for b in bullets]
        bpt, _, bov = fit_pt(texts, bw, bh, geo["sizes"]["body"], geo["mins"]["body"], indent_pt=18.0, char_em=0.54)
        sinfo["body_pt"] = bpt
        if bov:
            ovf.append("body")
        paras = []
        for b in bullets:
            meta = bool(b.get("meta"))
            col = c["muted"] if meta else c["text"]
            paras.append(para_xml([run_xml(b["text"], bpt, col, italic=meta, latin=fonts["body"], ea=fonts["ea"], lang=la)], bullet=("\u2013" if meta else "\u2022"), mar_l=228600, indent=-228600, spc_bef=6, line_pct=104))
        shapes.append(text_sp(sid, "Content Placeholder 2", geo["bullets"], "".join(paras), ph=" type='body' idx='1'"))
        sid += 1
    lines = evidence_lines(pg, info["lang"], tpl) if pg.get("kind") != "title" else []
    if lines:
        ex, ey, ew, eh = geo["evidence"]
        ept, _, eov = fit_pt([t for t, _ in lines], ew, eh, geo["sizes"]["evidence"], geo["mins"]["evidence"], indent_pt=14.0, char_em=0.54)
        sinfo["evidence_pt"] = ept
        if eov:
            ovf.append("evidence")
        paras = []
        for i, (t, sty) in enumerate(lines):
            col = c["accent"] if sty == "h" else (c["muted"] if sty == "m" else c["text"])
            paras.append(para_xml([run_xml(t, ept, col, bold=(sty == "h"), italic=(sty == "m"), latin=fonts["body"], ea=fonts["ea"], lang=la)],
                                  bullet=None, spc_bef=0 if i == 0 else 5, line_pct=104))
        shapes.append(text_sp(sid, "Evidence Panel", geo["evidence"], "".join(paras), anchor="t", fill=c["panel"], line=geo["line"], prst="roundRect", adj=2500, ins=(109728, 73152, 109728, 73152)))
        sid += 1
    sid = _footer_shapes(shapes, sid, pg, geo, tpl, fonts, info)
    sinfo["shapes"] = len(shapes)
    xml = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
           "<p:sld xmlns:a='%s' xmlns:r='%s' xmlns:p='%s'><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>"
           "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>") % (NS_A, NS_R, NS_P, grp_xml(), "".join(shapes))
    return xml, sinfo


_NS = {"a": NS_A, "p": NS_P, "r": NS_R}


def _dirname(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _basename(path):
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def _resolve_target(base_dir, target):
    if target.startswith("/"):
        return target.lstrip("/")
    parts = [p for p in base_dir.split("/") if p]
    for seg in target.split("/"):
        if seg == "..":
            if parts:
                parts.pop()
        elif seg and seg != ".":
            parts.append(seg)
    return "/".join(parts)


def _zip_rels(zf, names, rels_path, base_dir):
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
            out[rid] = (rel.get("Type") or "", _resolve_target(base_dir, rel.get("Target") or ""))
    return out


def _ph_scan(sp_tree):
    found = {}
    if sp_tree is None:
        return found
    for sp in sp_tree.findall("p:sp", _NS):
        ph = sp.find("p:nvSpPr/p:nvPr/p:ph", _NS)
        if ph is None:
            continue
        dtype = ph.get("type") or "obj"
        box = None
        xfrm = sp.find("p:spPr/a:xfrm", _NS)
        if xfrm is not None:
            off = xfrm.find("a:off", _NS)
            ext = xfrm.find("a:ext", _NS)
            if off is not None and ext is not None:
                box = (int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0)))
        size = None
        dr = sp.find(".//a:lstStyle/a:lvl1pPr/a:defRPr", _NS)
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
        rec = {"box": box, "size_pt": size, "dtype": dtype, "orient": ph.get("orient") or ""}
        slot = None
        if dtype in ("title", "ctrTitle"):
            slot = "title"
        elif dtype == "body":
            slot = "body"
        elif dtype in ("subTitle", "obj") and "body" not in found:
            slot = "body"
        elif dtype == "ftr":
            slot = "footer"
        elif dtype == "sldNum":
            slot = "pagenum"
        if slot and slot not in found:
            found[slot] = rec
    return found


def read_pptx_baseline(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    sha = hashlib.sha256(raw).hexdigest()
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        raise BaselineError("pptx_baseline_not_zip")
    names = set(zf.namelist())
    if "ppt/presentation.xml" not in names:
        raise BaselineError("pptx_baseline_no_presentation")
    try:
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        sz = pres.find("p:sldSz", _NS)
        w = int(sz.get("cx"))
        h = int(sz.get("cy"))
    except Exception:
        raise BaselineError("pptx_baseline_unreadable", "presentation.xml")
    rels = _zip_rels(zf, names, "ppt/_rels/presentation.xml.rels", "ppt")
    master_path = None
    for rid in sorted(rels):
        if rels[rid][0].endswith("/slideMaster"):
            master_path = rels[rid][1]
            break
    theme_path = None
    layout_paths = []
    if master_path and master_path in names:
        mrels = _zip_rels(zf, names, _dirname(master_path) + "/_rels/" + _basename(master_path) + ".rels", _dirname(master_path))
        for rid in sorted(mrels):
            rtype, tgt = mrels[rid]
            if rtype.endswith("/theme") and theme_path is None:
                theme_path = tgt
            elif rtype.endswith("/slideLayout"):
                layout_paths.append(tgt)
    theme_colors = {}
    fonts = {}
    if theme_path and theme_path in names:
        try:
            th = ET.fromstring(zf.read(theme_path))
            cs = th.find(".//a:clrScheme", _NS)
            if cs is not None:
                for ch in list(cs):
                    tag = ch.tag.split("}")[-1]
                    val = None
                    for sub in list(ch):
                        cand = sub.get("val") or sub.get("lastClr")
                        if cand and re.fullmatch(r"[0-9A-Fa-f]{6}", cand):
                            val = cand.upper()
                            break
                    if val:
                        theme_colors[tag] = val
            fs = th.find(".//a:fontScheme", _NS)
            if fs is not None:
                mj = fs.find("a:majorFont", _NS)
                mn = fs.find("a:minorFont", _NS)
                def _face(parent, tag):
                    el = parent.find(tag, _NS) if parent is not None else None
                    return (el.get("typeface") or "") if el is not None else ""
                fonts = {"title": _face(mj, "a:latin"), "body": _face(mn, "a:latin"), "latin": _face(mn, "a:latin"),
                         "ea": _face(mn, "a:ea") or _face(mj, "a:ea")}
        except Exception:
            pass
    boxes = {}
    sizes = {}
    cmap = {}
    if master_path and master_path in names:
        try:
            master = ET.fromstring(zf.read(master_path))
            cm_el = master.find("p:clrMap", _NS)
            if cm_el is not None:
                cmap = dict(cm_el.attrib)
            for slot, rec in _ph_scan(master.find("p:cSld/p:spTree", _NS)).items():
                if rec["box"]:
                    boxes[slot] = rec["box"]
                if rec["size_pt"]:
                    sizes[slot] = rec["size_pt"]
        except Exception:
            pass
    layout_names = []
    chosen = None
    chosen_rank = None
    slides_count = 0
    for nm in names:
        if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", nm):
            slides_count += 1
    for lp in layout_paths:
        if lp not in names:
            continue
        try:
            lay = ET.fromstring(zf.read(lp))
        except Exception:
            continue
        cs_el = lay.find("p:cSld", _NS)
        lname = (cs_el.get("name") if cs_el is not None else "") or _basename(lp)
        ltype = (lay.get("type") or "").lower()
        layout_names.append(lname)
        scan = _ph_scan(lay.find("p:cSld/p:spTree", _NS))
        if "title" not in scan or "body" not in scan:
            continue
        vertical = ltype.startswith("vert") or bool(re.search(r"vertical|\u7ad6\u6392|\u7eb5\u6392|\u7ad6\u5411|\u5782\u76f4", lname, re.I)) or any(
            r.get("orient") == "vert" for r in scan.values())
        content_body = scan["body"].get("dtype") in ("body", "obj")
        named = bool(re.search(r"content|body|text|\u6b63\u6587|\u5185\u5bb9|\u6807\u9898\u548c", lname, re.I))
        rank = (0 if not vertical else 1, 0 if content_body else 1, 0 if named else 1)
        if chosen_rank is None or rank < chosen_rank:
            chosen_rank = rank
            chosen = scan
    if chosen:
        for slot in ("title", "body", "footer", "pagenum"):
            rec = chosen.get(slot)
            if rec and rec["box"]:
                boxes[slot] = rec["box"]
            if rec and rec["size_pt"]:
                sizes[slot] = rec["size_pt"]

    def scheme(name):
        return theme_colors.get(cmap.get(name, name))

    colors = {"accent": scheme("accent1") or theme_colors.get("accent1") or "1F3864",
              "text": scheme("tx1") or theme_colors.get("dk1") or "222222",
              "muted": theme_colors.get("dk2") or "666666",
              "panel": scheme("bg2") or theme_colors.get("lt2") or "F2F4F8"}
    gaps = []
    for slot in ("title", "body"):
        if slot not in boxes:
            gaps.append({"code": "baseline_placeholder_missing", "slot": slot})
    return {"name": _basename(path), "sha256": sha, "slide_width_emu": w, "slide_height_emu": h, "colors": colors,
            "fonts": {k: v for k, v in fonts.items() if v}, "boxes": {k: {"x": v[0], "y": v[1], "w": v[2], "h": v[3],
            "size_pt": sizes.get(k)} for k, v in boxes.items()}, "layout_names": layout_names,
            "layouts_count": len(layout_paths), "slides_count": slides_count, "gaps": gaps}


def compute_geometry(tpl, baseline=None, total=0):
    ph = tpl.get("placeholders") or {}

    def _b(name):
        b = ph.get(name) or {}
        return (int(b.get("x", 0)), int(b.get("y", 0)), int(b.get("w", 1)), int(b.get("h", 1)))

    sizes = {"title": int(round(float((ph.get("title") or {}).get("size_pt", 30)))),
             "body": int(round(float((ph.get("body") or {}).get("size_pt", 16)))),
             "evidence": int(round(float((ph.get("evidence") or {}).get("size_pt", 11)))),
             "footer": int(round(float((ph.get("footer") or {}).get("size_pt", 10)))), "claim": 17}
    mins = {"title": int(round(float((ph.get("title") or {}).get("min_pt", 20)))),
            "body": int(round(float((ph.get("body") or {}).get("min_pt", 11)))),
            "evidence": int(round(float((ph.get("evidence") or {}).get("min_pt", 9)))),
            "footer": int(round(float((ph.get("footer") or {}).get("min_pt", 8)))), "claim": 12}
    if isinstance(ph.get("claim"), dict):
        sizes["claim"] = int(round(float(ph["claim"].get("size_pt", 17))))
        mins["claim"] = int(round(float(ph["claim"].get("min_pt", 12))))
    colors = {"accent": "1F3864", "text": "222222", "muted": "666666", "panel": "F2F4F8"}
    for k, v in (tpl.get("colors") or {}).items():
        if k in colors and isinstance(v, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", v):
            colors[k] = v.upper()
    fonts = {"title": "Georgia", "body": "Arial", "latin": "Arial", "ea": "Microsoft YaHei"}
    for k, v in (tpl.get("fonts") or {}).items():
        if k in fonts and isinstance(v, str) and v.strip():
            fonts[k] = v.strip()
    w = int(tpl.get("slide_width_emu") or SLIDE_16x9[0])
    h = int(tpl.get("slide_height_emu") or SLIDE_16x9[1])
    boxes = {"title": _b("title"), "body": _b("body"), "evidence": _b("evidence"), "footer": _b("footer"), "pagenum": _b("pagenum")}
    warnings = []
    adapted = None
    if isinstance(baseline, dict):
        w = int(baseline.get("slide_width_emu") or w)
        h = int(baseline.get("slide_height_emu") or h)
        for k, v in (baseline.get("colors") or {}).items():
            if k in colors and isinstance(v, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", v):
                colors[k] = v.upper()
        bfonts = {}
        for k, v in (baseline.get("fonts") or {}).items():
            if k in fonts and isinstance(v, str) and v.strip():
                fonts[k] = v.strip()
                bfonts[k] = v.strip()
        bboxes = baseline.get("boxes") or {}
        used = []
        for slot in ("title", "body", "footer", "pagenum"):
            bb = bboxes.get(slot)
            if isinstance(bb, dict) and int(bb.get("w", 0)) > 0 and int(bb.get("h", 0)) > 0:
                boxes[slot] = (int(bb.get("x", 0)), int(bb.get("y", 0)), int(bb.get("w", 0)), int(bb.get("h", 0)))
                used.append(slot)
                sz = bb.get("size_pt")
                if isinstance(sz, (int, float)) and sz > 0:
                    sizes[slot] = max(mins.get(slot, 8), min(60, int(round(sz))))
        bx, by, bw, bh = boxes["body"]
        ex = bx + bw + 228600
        if "title" in used and "body" in used and ex <= w - 914400:
            boxes["evidence"] = (ex, by, w - ex - max(0, min(bx, 457200)), bh)
        adapted = {"baseline_name": baseline.get("name", ""), "baseline_sha256": baseline.get("sha256", ""),
                   "adapted_slots": used, "fonts_from_baseline": bfonts, "layout_names": baseline.get("layout_names", []),
                   "layouts_count": baseline.get("layouts_count", 0)}
        for g in baseline.get("gaps", []):
            warnings.append("baseline_%s_%s" % (g.get("code", "gap"), g.get("slot", "")))

    def _clamp(b):
        x, y, bw, bh = b
        x = max(0, min(int(x), w - 1))
        y = max(0, min(int(y), h - 1))
        bw = max(1, min(int(bw), w - x))
        bh = max(1, min(int(bh), h - y))
        return (x, y, bw, bh)

    for k in list(boxes):
        boxes[k] = _clamp(boxes[k])
    px, py, pw, phh = boxes["pagenum"]
    if pw < 365760:
        boxes["pagenum"] = _clamp((max(0, px + pw - 914400), py, 914400, phh))
    tx, ty, tw, th = boxes["title"]
    bx, by, bw, bh = boxes["body"]
    if by < ty + th:
        warnings.append("title_body_overlap_fixed")
        new_by = min(h - 1, ty + th + GAP_EMU)
        boxes["body"] = _clamp((bx, new_by, bw, max(914400, (by + bh) - new_by)))
        bx, by, bw, bh = boxes["body"]
    ex, ey, ew, eh = boxes["evidence"]
    if bx < ex + ew and ex < bx + bw and by < ey + eh and ey < by + bh:
        if bw > 3048000:
            bw_new = int(bw * 0.62)
            ex_new = bx + bw_new + 228600
            ew_new = max(914400, w - ex_new - max(0, min(bx, 457200)))
            boxes["body"] = _clamp((bx, by, bw_new, bh))
            boxes["evidence"] = _clamp((ex_new, by, ew_new, bh))
            warnings.append("evidence_panel_repositioned_for_body_overlap")
        else:
            ey_new = by + bh + GAP_EMU
            boxes["evidence"] = _clamp((bx, ey_new, bw, max(1, h - 457200 - ey_new)))
            warnings.append("evidence_panel_below_body_for_overlap")
        bx, by, bw, bh = boxes["body"]
    if bh >= 914400:
        claim_h = min(841248, int(bh * 0.30))
        gap = GAP_EMU
    else:
        claim_h = max(91440, int(bh * 0.40))
        gap = 0
    claim = (bx, by, bw, claim_h)
    bullets = (bx, by + claim_h + gap, bw, max(1, bh - claim_h - gap))
    return {"slide_w": w, "slide_h": h, "title": boxes["title"], "body": boxes["body"], "claim": claim, "bullets": bullets,
            "evidence": boxes["evidence"], "footer": boxes["footer"], "pagenum": boxes["pagenum"], "sizes": sizes, "mins": mins,
            "colors": colors, "fonts": fonts, "line": "D0D5DD", "adapted": adapted, "warnings": warnings, "total": total}


def render_pptx(outline, template, baseline=None):
    lang = outline.get("language", "en")
    pages = outline.get("pages") or []
    geo = compute_geometry(template, baseline, total=len(pages))
    eff_tpl = dict(template)
    eff_tpl["fonts"] = geo["fonts"]
    fonts = geo["fonts"]
    info = {"schema": WRITER_SCHEMA, "slides": [], "overflow_slots": [], "lang": lang,
            "lang_attr": "zh-CN" if lang == "zh" else "en-US", "warnings": list(geo["warnings"]), "adjusted": geo["adapted"]}
    dyn = []
    slide_infos = []
    for i, pg in enumerate(pages):
        if pg.get("kind") == "title":
            sxml, sinfo = build_cover(pg, geo, eff_tpl, fonts, info)
        else:
            sxml, sinfo = build_content(pg, geo, eff_tpl, fonts, info)
        sinfo = dict(sinfo)
        sinfo["index"] = pg.get("index", i + 1)
        sinfo["kind"] = pg.get("kind", "")
        if sinfo.get("overflow"):
            info["overflow_slots"].append({"page": sinfo["index"], "slots": sinfo["overflow"]})
        slide_infos.append(sinfo)
        n = i + 1
        dyn.append(("ppt/slides/slide%d.xml" % n, sxml))
        dyn.append(("ppt/slides/_rels/slide%d.xml.rels" % n, rels_xml([
            ("rId1", RT + "slideLayout", "../slideLayouts/slideLayout%d.xml" % (2 if pg.get("kind") == "title" else 1)),
            ("rId2", RT + "notesSlide", "../notesSlides/notesSlide%d.xml" % n)])))
        dyn.append(("ppt/notesSlides/notesSlide%d.xml" % n, notes_slide_xml(pg.get("notes", ""), fonts, lang)))
        dyn.append(("ppt/notesSlides/_rels/notesSlide%d.xml.rels" % n, rels_xml([
            ("rId1", RT + "notesMaster", "../notesMasters/notesMaster1.xml"),
            ("rId2", RT + "slide", "../slides/slide%d.xml" % n)])))
    n_slides = len(pages)
    title = outline.get("footer_paper") or outline.get("case_id") or "slides-paper"
    fixed = [
        ("[Content_Types].xml", content_types_xml(n_slides)),
        ("_rels/.rels", rels_xml([("rId1", RT + "officeDocument", "ppt/presentation.xml"),
                                  ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml"),
                                  ("rId3", RT + "extended-properties", "docProps/app.xml")])),
        ("docProps/core.xml", core_xml(title)),
        ("docProps/app.xml", app_xml(n_slides)),
        ("ppt/presentation.xml", presentation_xml(n_slides, geo["slide_w"], geo["slide_h"])),
        ("ppt/_rels/presentation.xml.rels", presentation_rels(n_slides)),
        ("ppt/presProps.xml", pres_props_xml()),
        ("ppt/viewProps.xml", view_props_xml()),
        ("ppt/tableStyles.xml", table_styles_xml()),
        ("ppt/theme/theme1.xml", theme_xml(geo, eff_tpl, template.get("name") or "slides-paper")),
        ("ppt/slideMasters/slideMaster1.xml", master_xml(geo, eff_tpl)),
        ("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels_xml([("rId1", RT + "slideLayout", "../slideLayouts/slideLayout1.xml"),
                                                                    ("rId2", RT + "slideLayout", "../slideLayouts/slideLayout2.xml"),
                                                                    ("rId3", RT + "theme", "../theme/theme1.xml")])),
        ("ppt/slideLayouts/slideLayout1.xml", layout_xml("content", geo, eff_tpl)),
        ("ppt/slideLayouts/_rels/slideLayout1.xml.rels", rels_xml([("rId1", RT + "slideMaster", "../slideMasters/slideMaster1.xml")])),
        ("ppt/slideLayouts/slideLayout2.xml", layout_xml("cover", geo, eff_tpl)),
        ("ppt/slideLayouts/_rels/slideLayout2.xml.rels", rels_xml([("rId1", RT + "slideMaster", "../slideMasters/slideMaster1.xml")])),
        ("ppt/notesMasters/notesMaster1.xml", notes_master_xml(geo, eff_tpl)),
        ("ppt/notesMasters/_rels/notesMaster1.xml.rels", rels_xml([("rId1", RT + "theme", "../theme/theme1.xml")])),
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in fixed + dyn:
            zi = zipfile.ZipInfo(name, date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o600 << 16
            zf.writestr(zi, text.encode("utf-8"))
    data = buf.getvalue()
    risky = sorted({f for k, f in fonts.items() if f and f not in SAFE_FONTS})
    info.update({"slides": slide_infos, "slide_count": n_slides, "notes_count": n_slides, "size_bytes": len(data),
                 "sha256": hashlib.sha256(data).hexdigest(), "fonts": fonts, "fonts_used": sorted({fonts["title"], fonts["body"]}),
                 "font_risky": risky, "font_substitution_risk": "high" if risky else "low",
                 "layouts": [LAYOUT_CONTENT, LAYOUT_COVER], "sizes_pt": geo["sizes"], "mins_pt": geo["mins"], "colors": geo["colors"],
                 "geometry": {"slide_w": geo["slide_w"], "slide_h": geo["slide_h"], "title": geo["title"], "claim": geo["claim"],
                              "bullets": geo["bullets"], "evidence": geo["evidence"], "footer": geo["footer"], "pagenum": geo["pagenum"]},
                 "placeholder_mode": "title/body/footer/slidenum instantiate layout placeholders; claim and evidence are explicit shapes"})
    if risky:
        info["warnings"].append("font_substitution_risk:" + ",".join(risky))
    if info["overflow_slots"]:
        info["warnings"].append("possible_text_overflow")
    return data, info
