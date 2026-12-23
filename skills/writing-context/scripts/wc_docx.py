"""Minimal DOCX reader/writer using only the Python standard library.

Reads word/document.xml, keeps non-empty paragraphs in document order and records
yellow-highlighted run spans (candidate anchors). Can also build a tiny valid
.docx for synthetic demos and tests.
"""
from __future__ import annotations
import io
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
YELLOW_VALS = {"yellow", "lightyellow", "darkyellow"}
YELLOW_FILLS = {"FFFF00", "FFF2CC", "FFE699"}


def _q(tag):
    return "{%s}%s" % (W_NS, tag)


def _run_text(run):
    parts = []
    for child in run:
        tag = child.tag.split("}")[-1]
        if tag == "t":
            parts.append(child.text or "")
        elif tag == "tab":
            parts.append("\t")
        elif tag in ("br", "cr"):
            parts.append("\n")
    return "".join(parts)


def _run_highlighted(run):
    rpr = run.find(_q("rPr"))
    if rpr is None:
        return False
    hl = rpr.find(_q("highlight"))
    if hl is not None and (hl.get(_q("val"), "") or "").lower() in YELLOW_VALS:
        return True
    shd = rpr.find(_q("shd"))
    if shd is not None and (shd.get(_q("fill"), "") or "").upper() in YELLOW_FILLS:
        return True
    return False


def parse_docx_bytes(data):
    """Return non-empty paragraphs: [{index(1-based), text, style, highlights:[[s,e]]}]."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = zf.namelist()
        if "word/document.xml" not in names:
            raise ValueError("docx archive has no word/document.xml")
        root = ET.fromstring(zf.read("word/document.xml"))
    except zipfile.BadZipFile as exc:
        raise ValueError("not a valid docx zip archive: %s" % exc)
    except ET.ParseError as exc:
        raise ValueError("word/document.xml is not valid XML: %s" % exc)
    body = root.find(_q("body"))
    if body is None:
        body = root
    paras = []
    for p in body.iter(_q("p")):
        text_parts, spans = [], []
        pos = 0
        style = ""
        ppr = p.find(_q("pPr"))
        if ppr is not None:
            ps = ppr.find(_q("pStyle"))
            if ps is not None:
                style = ps.get(_q("val"), "") or ""
        for run in p.iter(_q("r")):
            piece = _run_text(run)
            if not piece:
                continue
            if _run_highlighted(run):
                spans.append([pos, pos + len(piece)])
            text_parts.append(piece)
            pos += len(piece)
        text = "".join(text_parts)
        if not text.strip():
            continue
        merged = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        paras.append({"index": len(paras) + 1, "text": text, "style": style, "highlights": merged})
    return paras


def parse_docx_file(path):
    return parse_docx_bytes(Path(path).read_bytes())


def _esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _p_xml(para):
    text = para.get("text", "")
    spans = sorted((int(s), int(e)) for s, e in (para.get("highlights") or []))
    style = para.get("style") or ""
    runs = []
    bounds = [0]
    for s, e in spans:
        s = max(0, min(s, len(text)))
        e = max(s, min(e, len(text)))
        if e > s:
            bounds.extend([s, e])
    bounds.append(len(text))
    for a, b in zip(bounds, bounds[1:]):
        if b <= a:
            continue
        chunk = text[a:b]
        hl = any(s <= a and b <= e for s, e in spans if e > s)
        rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ""
        for i, part in enumerate(chunk.split("\n")):
            if i:
                runs.append("<w:r><w:br/></w:r>")
            if part:
                runs.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, _esc(part)))
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % _esc(style) if style else ""
    return "<w:p>%s%s</w:p>" % (ppr, "".join(runs))


def build_docx_bytes(paragraphs):
    body = "".join(_p_xml(p) for p in paragraphs)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="%s"><w:body>%s<w:sectPr/></w:body></w:document>' % (W_NS, body))
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" '
          'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc)
    return buf.getvalue()


def build_docx_file(path, paragraphs):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(build_docx_bytes(paragraphs))
    return p
