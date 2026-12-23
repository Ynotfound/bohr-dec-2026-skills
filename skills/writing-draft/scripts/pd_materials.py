"""Offline stdlib document readers: PDF, DOCX, XLSX, PPTX and HTML to text blocks.

Each reader returns (blocks, warnings) where a block is a tuple
(suffix, kind, text, row_dict_or_None) and suffix locates the text inside the
file (for example "page[1]:para[0]" or "row[3]"). Readers never network and
never write files; unreadable input yields a warning instead of an exception.
"""
from __future__ import annotations
import base64
import html as _html
import re
import zipfile
import zlib
from pathlib import Path

PDF_EXTS = {".pdf"}
OOXML_EXTS = {".docx", ".xlsx", ".pptx"}
HTML_EXTS = {".html", ".htm", ".xhtml"}
SUPPORTED_EXTS = PDF_EXTS | OOXML_EXTS | HTML_EXTS
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".svg"}
OFFICE_LEGACY_EXTS = {".doc", ".xls", ".ppt"}


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def _decode_pdf_stream(dict_bytes, stream):
    filters = []
    fm = re.search(rb"/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)", dict_bytes)
    if fm:
        filters = re.findall(rb"/([A-Za-z0-9]+)", fm.group(1))
    data = stream
    for raw_filter in filters:
        name = raw_filter.decode("latin-1", "ignore")
        if name in ("FlateDecode", "Fl"):
            done = False
            for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS, zlib.MAX_WBITS | 32):
                try:
                    data = zlib.decompress(data, wbits)
                    done = True
                    break
                except zlib.error:
                    try:
                        data = zlib.decompressobj(wbits).decompress(data)
                        done = True
                        break
                    except zlib.error:
                        continue
            if not done:
                return b""
        elif name in ("ASCIIHexDecode", "AHx"):
            hexpart = data.split(b">", 1)[0]
            hx = re.sub(rb"[^0-9A-Fa-f]", b"", hexpart)
            if len(hx) % 2:
                hx += b"0"
            try:
                data = bytes.fromhex(hx.decode("ascii"))
            except ValueError:
                return b""
        elif name in ("ASCII85Decode", "A85"):
            try:
                data = base64.a85decode(data, adobe=True)
            except Exception:
                return b""
        elif name in ("LZWDecode", "DCTDecode", "JPXDecode", "JBIG2Decode", "CCITTFaxDecode", "RunLengthDecode"):
            return b""
    return data


def _has_stream(body):
    return re.search(rb"(?<!end)stream\r?\n", body) is not None


def _split_stream(body):
    m = re.search(rb"(?<!end)stream(\r\n|\n|\r)", body)
    if not m:
        return body, None
    dict_part = body[:m.start()]
    rest = body[m.end():]
    e = rest.rfind(b"endstream")
    stream = rest[:e] if e >= 0 else rest
    return dict_part, stream


def pdf_objects(data):
    objs = {}
    for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", data):
        num = int(m.group(1))
        start = m.end()
        end = data.find(b"endobj", start)
        if end < 0:
            end = len(data)
        body = data[start:end]
        dict_part, stream = _split_stream(body)
        if num not in objs or objs[num].get("stream") is None:
            objs[num] = {"dict": dict_part, "stream": stream}
    for num, obj in list(objs.items()):
        if obj["stream"] is None:
            continue
        d = obj["dict"]
        if not re.search(rb"/Type\s*/ObjStm\b", d):
            continue
        dec = _decode_pdf_stream(d, obj["stream"])
        if not dec:
            continue
        nm = re.search(rb"/N\s+(\d+)", d)
        fm = re.search(rb"/First\s+(\d+)", d)
        if not nm or not fm:
            continue
        count, first = int(nm.group(1)), int(fm.group(1))
        header = dec[:first].split()
        pairs = []
        for i in range(count):
            if 2 * i + 1 >= len(header):
                break
            try:
                pairs.append((int(header[2 * i]), int(header[2 * i + 1])))
            except ValueError:
                break
        ordered = sorted(pairs, key=lambda p: p[1])
        for i, (onum, off) in enumerate(ordered):
            if onum in objs:
                continue
            a = first + off
            b = first + ordered[i + 1][1] if i + 1 < len(ordered) else len(dec)
            objs[onum] = {"dict": dec[a:b], "stream": None}
    return objs


def _utf16_hex(hexstr):
    if not hexstr:
        return ""
    if len(hexstr) % 4 == 0:
        try:
            return bytes.fromhex(hexstr).decode("utf-16-be", errors="ignore")
        except ValueError:
            return ""
    try:
        return chr(int(hexstr, 16))
    except ValueError:
        return ""


def parse_cmap(data):
    text = data.decode("latin-1", errors="ignore")
    cmap, widths = {}, set()
    for m in re.finditer(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", m.group(1)):
            cmap[int(src, 16)] = _utf16_hex(dst)
            widths.add(max(1, len(src) // 2))
    for m in re.finditer(r"beginbfrange(.*?)endbfrange", text, re.S):
        for lm in re.finditer(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[([^\]]*)\])",
                m.group(1)):
            lo, hi = int(lm.group(1), 16), int(lm.group(2), 16)
            widths.add(max(1, len(lm.group(1)) // 2))
            if hi < lo or hi - lo > 65535:
                continue
            if lm.group(3) is not None:
                base = int(lm.group(3), 16) if lm.group(3) else 0
                for i in range(hi - lo + 1):
                    cmap[lo + i] = _utf16_hex("%04x" % (base + i))
            else:
                for i, dst in enumerate(re.findall(r"<([0-9A-Fa-f]*)>", lm.group(4))):
                    if lo + i > hi:
                        break
                    cmap[lo + i] = _utf16_hex(dst)
    width = 2 if any(w >= 2 for w in widths) else 1
    return {"map": cmap, "width": width}


def _pdf_fonts(objs, res_num, res_inline, cache):
    fonts = {}
    res_dict = b""
    if res_num is not None and res_num in objs:
        res_dict = objs[res_num]["dict"]
    elif res_inline:
        res_dict = res_inline
    fm = re.search(rb"/Font\s*(\d+)\s+0\s+R", res_dict)
    if fm and int(fm.group(1)) in objs:
        res_dict = objs[int(fm.group(1))]["dict"]
    for block in re.findall(rb"/Font\s*<<(.*?)>>", res_dict, re.S):
        for name, ref in re.findall(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", block):
            fonts[name.decode("latin-1", "ignore")] = int(ref)
    if fonts:
        return fonts
    # some producers nest the font dictionary directly inside resources
    inner = re.search(rb"/Font\s*<<(.*?)>>", res_dict, re.S)
    if inner:
        for name, ref in re.findall(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", inner.group(1)):
            fonts[name.decode("latin-1", "ignore")] = int(ref)
    return fonts


def _font_cmap(objs, font_num, cache):
    if font_num in cache:
        return cache[font_num]
    info = {"map": {}, "width": 1}
    obj = objs.get(font_num)
    if obj is not None:
        d = obj["dict"]
        if re.search(rb"/Subtype\s*/Type0\b", d) or re.search(rb"/Identity-[HV]", d):
            info["width"] = 2
        tm = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", d)
        if tm and int(tm.group(1)) in objs:
            tobj = objs[int(tm.group(1))]
            if tobj["stream"] is not None:
                dec = _decode_pdf_stream(tobj["dict"], tobj["stream"])
                if dec:
                    parsed = parse_cmap(dec)
                    info["map"] = parsed["map"]
                    if parsed["width"] == 2:
                        info["width"] = 2
    cache[font_num] = info
    return info


def _decode_pdf_text(raw, cmap_info):
    if not raw:
        return ""
    cmap = cmap_info.get("map") if cmap_info else None
    width = cmap_info.get("width", 1) if cmap_info else 1
    if cmap and width == 2 and len(raw) % 2 == 0:
        out = []
        for i in range(0, len(raw), 2):
            code = (raw[i] << 8) | raw[i + 1]
            if code in cmap:
                out.append(cmap[code])
            elif raw[i] == 0 and 32 <= raw[i + 1] < 127:
                out.append(chr(raw[i + 1]))
        return "".join(out)
    if cmap:
        out = []
        for b in raw:
            if b in cmap:
                out.append(cmap[b])
            elif 32 <= b < 127:
                out.append(chr(b))
        return "".join(out)
    if width == 2 and len(raw) % 2 == 0:
        try:
            guess = raw.decode("utf-16-be", errors="ignore")
            if sum(1 for ch in guess if ord(ch) >= 32) >= len(guess) * 0.8:
                return guess
        except Exception:
            pass
    return "".join(ch for ch in raw.decode("latin-1", "ignore")
                   if ch in "\n\t" or ord(ch) >= 32)


def _read_lstring(data, i):
    depth, i = 1, i + 1
    out = bytearray()
    esc = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
    while i < len(data) and depth:
        c = data[i]
        if c == 92:
            i += 1
            if i >= len(data):
                break
            d = data[i]
            if d in esc:
                out.append(esc[d])
                i += 1
            elif d in (10, 13):
                i += 1
                if d == 13 and i < len(data) and data[i] == 10:
                    i += 1
            elif 48 <= d <= 55:
                digits = chr(d)
                i += 1
                for _ in range(2):
                    if i < len(data) and 48 <= data[i] <= 55:
                        digits += chr(data[i])
                        i += 1
                    else:
                        break
                out.append(int(digits, 8) & 0xFF)
            else:
                out.append(d)
                i += 1
        elif c == 40:
            depth += 1
            out.append(c)
            i += 1
        elif c == 41:
            depth -= 1
            if depth:
                out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return bytes(out), i


def content_text(content, fonts_map, cmap_cache, objs):
    lines, cur = [], []

    def flush():
        if cur:
            lines.append("".join(cur))
            cur.clear()

    def newline():
        flush()

    font = None
    last_y = None
    operands = []
    i, n = 0, len(content)
    while i < n:
        c = content[i]
        if c in b" \t\r\n\x00\x0c":
            i += 1
            continue
        if c == 37:  # comment
            j = content.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == 40:  # literal string
            raw, i = _read_lstring(content, i)
            operands.append(("str", raw))
            continue
        if c == 60:  # hex string or dict
            if i + 1 < n and content[i + 1] == 60:
                depth, i = 1, i + 2
                while i < n and depth:
                    if content[i:i + 2] == b"<<":
                        depth += 1
                        i += 2
                    elif content[i:i + 2] == b">>":
                        depth -= 1
                        i += 2
                    elif content[i] == 40:
                        _, i = _read_lstring(content, i)
                    elif content[i] == 60:
                        j = content.find(b">", i + 1)
                        i = n if j < 0 else j + 1
                    else:
                        i += 1
                operands.append(("dict", None))
                continue
            j = content.find(b">", i + 1)
            if j < 0:
                break
            hx = re.sub(rb"[^0-9A-Fa-f]", b"", content[i + 1:j])
            if len(hx) % 2:
                hx += b"0"
            try:
                raw = bytes.fromhex(hx.decode("ascii"))
            except ValueError:
                raw = b""
            operands.append(("str", raw))
            i = j + 1
            continue
        if c == 91:  # [
            operands.append(("arr_open", None))
            i += 1
            continue
        if c == 93:  # ]
            items = []
            while operands and operands[-1][0] != "arr_open":
                items.append(operands.pop())
            if operands:
                operands.pop()
            items.reverse()
            operands.append(("arr", items))
            i += 1
            continue
        if c == 47:  # /Name
            j = i + 1
            while j < n and content[j] not in b" \t\r\n\x00\x0c[]<>()/%":
                j += 1
            operands.append(("name", content[i + 1:j].decode("latin-1", "ignore")))
            i = j
            continue
        if c in b"+-.0123456789":
            j = i + 1
            while j < n and content[j] in b"0123456789.":
                j += 1
            try:
                num = float(content[i:j])
            except ValueError:
                num = None
            operands.append(("num", num))
            i = j
            continue
        if (65 <= c <= 90) or (97 <= c <= 122) or c in b"'\"*":
            j = i + 1
            while j < n and ((65 <= content[j] <= 90) or (97 <= content[j] <= 122)
                             or content[j] in b"*'\"0123456789"):
                j += 1
            op = content[i:j].decode("latin-1", "ignore")
            i = j
            if op == "BI":
                end = content.find(b"EI", i)
                i = n if end < 0 else end + 2
                operands = []
                continue
            if op == "Tf":
                names = [v for k, v in operands if k == "name"]
                if names:
                    fnum = fonts_map.get(names[-1])
                    font = _font_cmap(objs, fnum, cmap_cache) if fnum is not None else None
            elif op in ("Tj", "'", '"'):
                if op in ("'", '"'):
                    newline()
                strs = [v for k, v in operands if k == "str"]
                if strs:
                    cur.append(_decode_pdf_text(strs[-1], font))
            elif op == "TJ":
                arrs = [v for k, v in operands if k == "arr"]
                if arrs:
                    for kind, val in arrs[-1]:
                        if kind == "str":
                            cur.append(_decode_pdf_text(val, font))
                        elif kind == "num" and val is not None and val < -170:
                            if cur and not cur[-1].endswith(" "):
                                cur.append(" ")
            elif op == "T*":
                newline()
            elif op in ("Td", "TD"):
                nums = [v for k, v in operands if k == "num" and v is not None]
                if len(nums) >= 2:
                    if abs(nums[-1]) > 0.5:
                        newline()
                    elif abs(nums[-2]) > 8 and cur and not cur[-1].endswith(" "):
                        cur.append(" ")
            elif op == "Tm":
                nums = [v for k, v in operands if k == "num" and v is not None]
                if len(nums) >= 6:
                    y = nums[-1]
                    if last_y is None or abs(y - last_y) > 1.0:
                        newline()
                    last_y = y
            elif op == "ET":
                newline()
            operands = []
            continue
        i += 1
    flush()
    return lines


def _lines_to_paragraphs(lines):
    paras, cur = [], []
    for line in lines:
        text = re.sub(r"[ \t]+", " ", line).strip()
        if not text:
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        if cur:
            prev = cur[-1]
            if prev.endswith("-") and not prev.endswith(" -"):
                cur[-1] = prev[:-1]
                cur.append(text)
                continue
            if re.search(r"[.!?:;]$", prev) and re.match(r"[A-Z0-9\u4e00-\u9fff]", text):
                paras.append(" ".join(cur))
                cur = []
            elif re.search(r"[.。!?！？]$", prev) and re.match(r"[\u4e00-\u9fff]", text):
                paras.append(" ".join(cur))
                cur = []
        cur.append(text)
    if cur:
        paras.append(" ".join(cur))
    return [p for p in (re.sub(r"\s+", " ", x).strip() for x in paras) if len(p) >= 2]


def _pdf_page_list(objs):
    root = None
    for num in sorted(objs):
        if re.search(rb"/Type\s*/Catalog\b", objs[num]["dict"]):
            root = num
            break
    pages = []
    if root is not None:
        m = re.search(rb"/Pages\s+(\d+)\s+0\s+R", objs[root]["dict"])
        if m:
            seen = set()

            def walk(num, inherited):
                if num in seen or num not in objs:
                    return
                seen.add(num)
                d = objs[num]["dict"]
                res = inherited
                rm = re.search(rb"/Resources\s+(\d+)\s+0\s+R", d)
                if rm:
                    res = (int(rm.group(1)), None)
                elif re.search(rb"/Resources\s*<<", d):
                    inline = _balanced_dict(d, d.find(b"/Resources"))
                    res = (None, inline)
                if re.search(rb"/Type\s*/Pages\b", d):
                    km = re.search(rb"/Kids\s*\[(.*?)\]", d, re.S)
                    if km:
                        for kid in re.findall(rb"(\d+)\s+0\s+R", km.group(1)):
                            walk(int(kid), res)
                elif re.search(rb"/Type\s*/Page\b", d):
                    pages.append((num, res))

            walk(int(m.group(1)), (None, None))
    if not pages:
        for num in sorted(objs):
            d = objs[num]["dict"]
            if re.search(rb"/Type\s*/Page\b", d):
                rm = re.search(rb"/Resources\s+(\d+)\s+0\s+R", d)
                pages.append((num, (int(rm.group(1)), None) if rm else (None, None)))
    return pages


def _balanced_dict(data, start):
    i = data.find(b"<<", max(0, start))
    if i < 0:
        return b""
    depth, j = 0, i
    while j < len(data):
        if data[j:j + 2] == b"<<":
            depth += 1
            j += 2
        elif data[j:j + 2] == b">>":
            depth -= 1
            j += 2
            if depth == 0:
                return data[i:j]
        elif data[j] == 40:
            _, j = _read_lstring(data, j)
        else:
            j += 1
    return data[i:]


def _page_content(objs, page_num):
    d = objs[page_num]["dict"]
    refs = []
    single = re.search(rb"/Contents\s+(\d+)\s+0\s+R", d)
    if single:
        refs = [int(single.group(1))]
    else:
        arr = re.search(rb"/Contents\s*\[(.*?)\]", d, re.S)
        if arr:
            refs = [int(x) for x in re.findall(rb"(\d+)\s+0\s+R", arr.group(1))]
    chunks = []
    for ref in refs:
        obj = objs.get(ref)
        if obj and obj["stream"] is not None:
            chunks.append(_decode_pdf_stream(obj["dict"], obj["stream"]))
    return b"\n".join(chunks)


def extract_pdf(path):
    """Extract text blocks from a PDF file. Returns (blocks, warnings)."""
    warnings = []
    blocks = []
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        return [], ["cannot read PDF (%s)" % exc.__class__.__name__]
    if not data.lstrip().startswith(b"%PDF"):
        warnings.append("not a PDF header; trying opportunistic object scan")
    if b"/Encrypt" in data:
        warnings.append("PDF looks encrypted; text extraction may be incomplete")
    try:
        objs = pdf_objects(data)
        pages = _pdf_page_list(objs)
        cmap_cache = {}
        for pageno, (page_num, res) in enumerate(pages, start=1):
            res_num, res_inline = res if res else (None, None)
            fonts = _pdf_fonts(objs, res_num, res_inline, cmap_cache)
            content = _page_content(objs, page_num)
            if not content:
                continue
            lines = content_text(content, fonts, cmap_cache, objs)
            for pidx, para in enumerate(_lines_to_paragraphs(lines)):
                blocks.append(("page[%d]:para[%d]" % (pageno, pidx), "passage", para, None))
    except Exception as exc:  # never crash the pipeline on a malformed PDF
        warnings.append("PDF parse error: %s" % exc.__class__.__name__)
    if not blocks:
        warnings.append("no extractable text (scanned or image-only PDF?); convert with OCR/PDF tools "
                        "and feed the text via --extra")
    return blocks, warnings


# ---------------------------------------------------------------------------
# OOXML (DOCX / XLSX / PPTX)
# ---------------------------------------------------------------------------

def _read_zip_text(zf, name):
    try:
        return zf.read(name).decode("utf-8", errors="replace")
    except KeyError:
        return None
    except Exception:
        return None


def _xml_unescape(text):
    return _html.unescape(text)


def _docx_blocks(path):
    blocks, warnings = [], []
    try:
        with zipfile.ZipFile(path) as zf:
            xml = _read_zip_text(zf, "word/document.xml")
            if xml is None:
                return [], ["missing word/document.xml"]
            para_re = re.compile(r"<w:p[ >].*?</w:p>", re.S)
            body = re.sub(r"<w:tbl[ >].*?</w:tbl>", " ", xml, flags=re.S)
            pidx = 0
            for pm in para_re.finditer(body):
                chunk = pm.group(0)
                parts = []
                for tm in re.finditer(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>|<w:tab\s*/>|<w:br\s*/>", chunk, re.S):
                    tok = tm.group(0)
                    if tok.startswith("<w:t"):
                        parts.append(_xml_unescape(tm.group(1)))
                    elif tok.startswith("<w:tab"):
                        parts.append("\t")
                    else:
                        parts.append("\n")
                text = re.sub(r"[ \t]+", " ", "".join(parts)).strip()
                if len(text) >= 2:
                    blocks.append(("para[%d]" % pidx, "passage", text, None))
                    pidx += 1
            ridx = 0
            for tr in re.finditer(r"<w:tr[ >].*?</w:tr>", xml, re.S):
                cells = []
                for tc in re.finditer(r"<w:tc[ >].*?</w:tc>", tr.group(0), re.S):
                    txt = "".join(_xml_unescape(t.group(1)) for t in
                                  re.finditer(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", tc.group(0), re.S)).strip()
                    cells.append(re.sub(r"\s+", " ", txt))
                if any(cells):
                    blocks.append(("row[%d]" % ridx, "row", " | ".join(cells), None))
                    ridx += 1
            if not blocks:
                warnings.append("docx contains no paragraph or table text")
    except zipfile.BadZipFile:
        return [], ["not a valid .docx archive"]
    except Exception as exc:
        return [], ["docx parse error: %s" % exc.__class__.__name__]
    return blocks, warnings


def _xlsx_blocks(path):
    blocks, warnings = [], []
    try:
        with zipfile.ZipFile(path) as zf:
            shared = []
            sst = _read_zip_text(zf, "xl/sharedStrings.xml")
            if sst:
                for si in re.findall(r"<si>(.*?)</si>", sst, re.S):
                    shared.append("".join(_xml_unescape(t) for t in
                                          re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
            names = sorted(n for n in zf.namelist()
                           if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            sheet_names = {}
            wb = _read_zip_text(zf, "xl/workbook.xml")
            rels = _read_zip_text(zf, "xl/_rels/workbook.xml.rels")
            if wb and rels:
                rid_target = dict(re.findall(r'Id="([^"]+)"[^>]*Target="([^"]+)"', rels))
                rid_target.update({k: v for v, k in re.findall(r'Target="([^"]+)"[^>]*Id="([^"]+)"', rels)})
                for sm in re.finditer(r'<sheet[^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', wb):
                    target = rid_target.get(sm.group(2), "")
                    sheet_names[target.split("/")[-1]] = _xml_unescape(sm.group(1))
            for sheet_path in names:
                sheet_xml = _read_zip_text(zf, sheet_path)
                if not sheet_xml:
                    continue
                sheet_name = sheet_names.get(sheet_path.split("/")[-1], Path(sheet_path).stem)
                rows = []
                for row_xml in re.findall(r"<row[ >].*?</row>|<row[^>]*/>", sheet_xml, re.S):
                    cells = {}
                    for cm in re.finditer(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", row_xml, re.S):
                        attrs = cm.group(1)
                        body = cm.group(2) or ""
                        ref = re.search(r'r="([A-Z]+)\d+"', attrs)
                        col = ref.group(1) if ref else "?"
                        ctype = re.search(r't="([^"]+)"', attrs)
                        ctype = ctype.group(1) if ctype else "n"
                        if ctype == "s":
                            vm = re.search(r"<v>(\d+)</v>", body)
                            val = shared[int(vm.group(1))] if vm and int(vm.group(1)) < len(shared) else ""
                        elif ctype == "inlineStr":
                            val = "".join(_xml_unescape(t) for t in
                                          re.findall(r"<t[^>]*>(.*?)</t>", body, re.S))
                        else:
                            vm = re.search(r"<v>(.*?)</v>", body, re.S)
                            val = _xml_unescape(vm.group(1)) if vm else ""
                        if str(val).strip():
                            cells[col] = str(val).strip()
                    if cells:
                        rows.append(cells)
                if not rows:
                    continue
                header = list(rows[0].values()) if len(rows) > 1 else None
                header_cols = {c: v for c, v in rows[0].items()} if len(rows) > 1 else {}
                start = 1 if header else 0
                for r_i, cells in enumerate(rows[start:], start=1):
                    pairs = []
                    for col, val in cells.items():
                        name = header_cols.get(col, col)
                        pairs.append("%s=%s" % (name, val))
                    text = "; ".join(pairs)
                    row_dict = dict(p.split("=", 1) for p in pairs if "=" in p)
                    blocks.append(("sheet[%s]:row[%d]" % (sheet_name, r_i), "row", text, row_dict))
            if not blocks:
                warnings.append("xlsx contains no cell text")
    except zipfile.BadZipFile:
        return [], ["not a valid .xlsx archive"]
    except Exception as exc:
        return [], ["xlsx parse error: %s" % exc.__class__.__name__]
    return blocks, warnings


def _pptx_blocks(path):
    blocks, warnings = [], []
    try:
        with zipfile.ZipFile(path) as zf:
            slides = sorted((n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                            key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
            for slide in slides:
                snum = int(re.search(r"(\d+)\.xml$", slide).group(1))
                xml = _read_zip_text(zf, slide)
                if not xml:
                    continue
                pidx = 0
                for pm in re.finditer(r"<a:p[ >].*?</a:p>", xml, re.S):
                    parts = [_xml_unescape(t) for t in
                             re.findall(r"<a:t[^>]*>(.*?)</a:t>", pm.group(0), re.S)]
                    text = re.sub(r"\s+", " ", "".join(parts)).strip()
                    if len(text) >= 2:
                        blocks.append(("slide[%d]:para[%d]" % (snum, pidx), "passage", text, None))
                        pidx += 1
            if not blocks:
                warnings.append("pptx contains no slide text")
    except zipfile.BadZipFile:
        return [], ["not a valid .pptx archive"]
    except Exception as exc:
        return [], ["pptx parse error: %s" % exc.__class__.__name__]
    return blocks, warnings


def _html_blocks(path):
    raw = Path(path).read_bytes().decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h[1-6]>|</table>", "\n", text)
    text = re.sub(r"(?i)</t[dh]>", "\t", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = _html.unescape(text)
    blocks = []
    for i, para in enumerate(re.split(r"\n\s*\n|\n", text)):
        para = re.sub(r"[ \t]+", " ", para).strip()
        if len(para) >= 2:
            blocks.append(("para[%d]" % len(blocks), "passage", para, None))
    if not blocks:
        return [], ["html contains no text"]
    return blocks, []


def extract_blocks(path):
    """Extract blocks from a supported binary/structured document.

    Returns (blocks, warnings). Text formats (md/txt/csv/tsv/json) are handled
    by pd_extract; this function returns an empty list for unsupported types.
    """
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in PDF_EXTS:
        return extract_pdf(p)
    if suffix == ".docx":
        return _docx_blocks(p)
    if suffix == ".xlsx":
        return _xlsx_blocks(p)
    if suffix == ".pptx":
        return _pptx_blocks(p)
    if suffix in HTML_EXTS:
        try:
            return _html_blocks(p)
        except Exception as exc:
            return [], ["html parse error: %s" % exc.__class__.__name__]
    return [], []
