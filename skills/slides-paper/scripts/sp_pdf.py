"""Built-in pure-stdlib PDF layout preview renderer for slides-paper.

Draws one PDF page per outline page from the same geometry, colours, font sizes
and evidence lines as the generated .pptx deck. This is a layout preview
generated from the outline, not a pixel-exact Office render; the render record
labels it mode=builtin_pdf with is_office_render=false.
"""
import re

import sp_pptx as X

PDF_SCHEMA = "slides-paper.pdf/1"
PT = 12700.0
_WIN = {"\u2022": "\\225", "\u2013": "\\226", "\u2014": "\\227", "\u2018": "\\221", "\u2019": "\\222",
        "\u201c": "\\223", "\u201d": "\\224", "\u2026": "\\205"}


def _rgb(h, default=(0.12, 0.12, 0.12)):
    if isinstance(h, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", h):
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return default


def _enc(s):
    if any(ord(c) >= 0x2E80 for c in s):
        return "<" + s.encode("utf-16-be").hex().upper() + ">", True
    out = []
    for ch in s:
        o = ord(ch)
        if ch in _WIN:
            out.append(_WIN[ch])
        elif ch in "\\()":
            out.append("\\" + ch)
        elif 32 <= o <= 126:
            out.append(ch)
        elif o < 256:
            out.append("\\%03o" % o)
        else:
            out.append("?")
    return "(" + "".join(out) + ")", False


def _wrap(text, width_pt, size_pt):
    if not text:
        return [""]
    max_w = max(8.0, width_pt)
    lines, cur, cur_w, last_sp = [], [], 0.0, -1
    for ch in text:
        if ch == "\n":
            lines.append("".join(cur))
            cur, cur_w, last_sp = [], 0.0, -1
            continue
        w = size_pt * (1.0 if ord(ch) >= 0x2E80 else 0.55)
        if cur and cur_w + w > max_w:
            if last_sp > 0 and all(ord(c) < 0x2E80 for c in cur):
                lines.append("".join(cur[:last_sp]))
                cur = cur[last_sp + 1:]
                cur_w = sum(size_pt * 0.55 for c in cur)
            else:
                lines.append("".join(cur))
                cur, cur_w = [], 0.0
            last_sp = -1
        if ch == " ":
            last_sp = len(cur)
        cur.append(ch)
        cur_w += w
    if cur:
        lines.append("".join(cur))
    return lines or [""]


class _Page:
    def __init__(self, w_pt, h_pt):
        self.w, self.h, self.ops = w_pt, h_pt, []

    def data(self):
        return "\n".join(self.ops).encode("ascii", "replace")

    def rect(self, box, fill=None, stroke=None):
        x, y, w, h = box[0] / PT, box[1] / PT, box[2] / PT, box[3] / PT
        yy = self.h - y - h
        if fill:
            r, g, b = _rgb(fill)
            self.ops.append("%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (r, g, b, x, yy, max(0.5, w), max(0.5, h)))
        if stroke:
            r, g, b = _rgb(stroke, (0.82, 0.84, 0.87))
            self.ops.append("%.3f %.3f %.3f RG 0.6 w %.2f %.2f %.2f %.2f re S" % (r, g, b, x, yy, max(0.5, w), max(0.5, h)))

    def text(self, x_pt, top_pt, text, pt, color, bold=False):
        if not text:
            return
        r, g, b = _rgb(color, (0.13, 0.13, 0.13))
        enc, cjk = _enc(text)
        f = "F3" if cjk else ("F2" if bold else "F1")
        y = self.h - top_pt - pt * 0.82
        self.ops.append("%.3f %.3f %.3f rg BT /%s %.2f Tf 1 0 0 1 %.2f %.2f Tm %s Tj ET" % (r, g, b, f, pt, x_pt, y, enc))


def _draw_paras(pg, box, items, start, mn, default_color, font="F1", indent=0.0, bullet=None,
                char_em=0.54, anchor="t", line=1.24, insets=(7.2, 3.6)):
    if not items:
        return None, False
    texts = [t for t, _c, _b in items]
    pt, _, ov = X.fit_pt(texts, box[2], box[3], start, mn, indent_pt=indent, char_em=char_em)
    w_pt = max(8.0, box[2] / PT - 2 * insets[0] - indent)
    h_pt = box[3] / PT - 2 * insets[1]
    rows = []
    for t, col, bold in items:
        for j, ln in enumerate(_wrap(t, w_pt, float(pt))):
            rows.append((ln, col or default_color, bold, j == 0))
    lh = pt * line
    total = len(rows) * lh
    x0 = box[0] / PT + insets[0]
    y = box[1] / PT + insets[1]
    if anchor in ("ctr", "b") and h_pt > total:
        y += (h_pt - total) * (0.5 if anchor == "ctr" else 1.0)
    bottom = (box[1] + box[3]) / PT - insets[1] + 1.0
    for ln, col, bold, first in rows:
        if y > bottom:
            break
        x = x0
        if bullet:
            if first:
                pg.text(x, y, bullet, pt, col, bold=False)
            x += indent
        pg.text(x, y, ln, pt, col, bold=bold)
        y += lh
    return pt, ov


def _draw_footer(pg, page, geo):
    c = geo["colors"]
    foot = page.get("footer") or ""
    if foot:
        _draw_paras(pg, geo["footer"], [(foot, c["muted"], False)], geo["sizes"]["footer"], geo["mins"]["footer"],
                    c["muted"], anchor="b")
    pn = "%d / %d" % (page.get("index", 1), geo.get("total", page.get("index", 1)))
    box = geo["pagenum"]
    pt, _, _ = X.fit_pt([pn], box[2], box[3], geo["sizes"]["footer"], geo["mins"]["footer"])
    wpt = max(8.0, box[2] / PT - 14.4)
    x = box[0] / PT + 7.2 + max(0.0, wpt - len(pn) * pt * 0.54)
    pg.text(x, (box[1] + box[3]) / PT - 3.6 - pt, pn, pt, c["muted"])


def _draw_cover(pg, page, geo, tpl, lang):
    c = geo["colors"]
    tx, ty, tw, th = geo["title"]
    tpt, _, _ = X.fit_pt([page.get("title", "")], tw, th, min(36, geo["sizes"]["title"] + 2), geo["mins"]["title"], char_em=0.56)
    _draw_paras(pg, geo["title"], [(page.get("title", ""), c["accent"], True)], tpt, geo["mins"]["title"], c["accent"], char_em=0.56)
    h = geo["slide_h"]
    bar_h = max(27432, int(round(h * 0.007)))
    pg.rect((tx, min(h - 91440, ty + th + 18288), max(1828800, int(tw * 0.34)), max(36576, bar_h)), fill=c["accent"])
    pg.rect((0, h - bar_h, geo["slide_w"], bar_h), fill=c["accent"])
    bullets = page.get("bullets") or []
    if bullets:
        items = [(b.get("text", ""), c["muted"] if b.get("meta") else c["text"], False) for b in bullets]
        _draw_paras(pg, geo["body"], items, max(14, geo["sizes"]["body"] - 2), geo["mins"]["body"], c["text"])
    _draw_footer(pg, page, geo)


def _draw_content(pg, page, geo, tpl, lang):
    c = geo["colors"]
    _draw_paras(pg, geo["title"], [(page.get("title", ""), c["accent"], True)], geo["sizes"]["title"],
                geo["mins"]["title"], c["accent"], char_em=0.56)
    claim = page.get("claim") or ""
    if claim:
        cx, cy, cw, ch = geo["claim"]
        bar_w = 45720
        if cx - bar_w - 45720 >= 18288 and ch > 137160:
            pg.rect((cx - bar_w - 45720, cy + 27432, bar_w, ch - 54864), fill=c["accent"])
        _draw_paras(pg, geo["claim"], [(claim, c["text"], False)], geo["sizes"]["claim"], geo["mins"]["claim"],
                    c["text"], anchor="ctr", char_em=0.52)
    bullets = page.get("bullets") or []
    if bullets:
        items = [(b.get("text", ""), c["muted"] if b.get("meta") else c["text"], False) for b in bullets]
        _draw_paras(pg, geo["bullets"], items, geo["sizes"]["body"], geo["mins"]["body"], c["text"],
                    indent=18.0, bullet="\u2022")
    lines = X.evidence_lines(page, lang, tpl) if page.get("kind") != "title" else []
    if lines:
        ex, ey, ew, eh = geo["evidence"]
        pg.rect((ex, ey, ew, eh), fill=c["panel"], stroke=geo.get("line", "D0D5DD"))
        items = []
        for t, sty in lines:
            col = c["accent"] if sty == "h" else (c["muted"] if sty == "m" else c["text"])
            items.append((t, col, sty == "h"))
        _draw_paras(pg, geo["evidence"], items, geo["sizes"]["evidence"], geo["mins"]["evidence"], c["text"])
    _draw_footer(pg, page, geo)


def build_pdf(outline, template, geo=None, baseline=None):
    lang = outline.get("language", "en")
    pages = outline.get("pages") or []
    geo = dict(geo) if isinstance(geo, dict) else X.compute_geometry(template, baseline, total=len(pages))
    geo["total"] = len(pages)
    w_pt, h_pt = geo["slide_w"] / PT, geo["slide_h"] / PT
    canv = []
    for page in pages:
        pg = _Page(w_pt, h_pt)
        if page.get("kind") == "title":
            _draw_cover(pg, page, geo, template, lang)
        else:
            _draw_content(pg, page, geo, template, lang)
        canv.append(pg)
    return _assemble(canv, w_pt, h_pt)


def _assemble(canv, w, h):
    objs = []

    def add(body):
        objs.append(body if isinstance(body, bytes) else body.encode("latin-1", "replace"))
        return len(objs)

    cat = add(b"")
    pages_id = add(b"")
    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    f3 = add(b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H /DescendantFonts [6 0 R] >>")
    add(b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 2 >> /FontDescriptor 7 0 R /DW 1000 /W [1 95 500] >>")
    add(b"<< /Type /FontDescriptor /FontName /STSong-Light /Flags 6 /FontBBox [-25 -254 1000 880] /ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 880 /StemV 93 >>")
    pids = []
    for pg in canv:
        data = pg.data()
        cid = add(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        pids.append(add(("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R >> >> /Contents %d 0 R >>" % (
            pages_id, w, h, f1, f2, f3, cid)).encode("ascii")))
    objs[cat - 1] = ("<< /Type /Catalog /Pages %d 0 R >>" % pages_id).encode("ascii")
    objs[pages_id - 1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % i for i in pids), len(pids))).encode("ascii")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(len(out))
        out += ("%d 0 obj\n" % i).encode("ascii") + body + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode("ascii")
    for off in offs:
        out += ("%010d 00000 n \n" % off).encode("ascii")
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)).encode("ascii")
    return bytes(out)


def pdf_page_count(data):
    if isinstance(data, str):
        with open(data, "rb") as fh:
            data = fh.read()
    if not data.startswith(b"%PDF-"):
        return 0
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def validate_pdf(data, expected_pages=None):
    if isinstance(data, str):
        with open(data, "rb") as fh:
            data = fh.read()
    header = data.startswith(b"%PDF-")
    eof = b"%%EOF" in data[-64:]
    pages = pdf_page_count(data) if header else 0
    ok = bool(header and eof and pages > 0 and (expected_pages is None or pages == int(expected_pages)))
    return {"ok": ok, "header": header, "eof": eof, "pages": pages, "bytes": len(data)}
