"""Best-effort material extraction for reading-translate (Python standard library only).

Text-layer PDF extraction and DOCX paragraph extraction. Scanned pages, image-only
formulas or unsupported font encodings raise a readable RTError instead of
fabricating text, so the caller can record the unreadable range honestly.
"""
from __future__ import annotations

import base64
import html
import re
import zipfile
import zlib
from pathlib import Path

from rt_lib import RTError, read_text

OBJ_RE = re.compile(rb'(\d+)\s+\d+\s+obj\b(.*?)endobj', re.S)
FILTER_RE = re.compile(rb'/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)')
CONTENT_RE = re.compile(rb'/Contents\s*(\[[^\]]*\]|\d+\s+\d+\s+R)')
REF_RE = re.compile(rb'(\d+)\s+\d+\s+R')
PAGE_TYPE_RE = re.compile(rb'/Type\s*/Page\b')
PAGES_TYPE_RE = re.compile(rb'/Type\s*/Pages\b')
CATALOG_TYPE_RE = re.compile(rb'/Type\s*/Catalog\b')
KIDS_RE = re.compile(rb'/Kids\s*\[([^\]]*)\]')


def _load_objects(raw):
    objs = {}
    for m in OBJ_RE.finditer(raw):
        num = int(m.group(1))
        body = m.group(2)
        si = body.find(b'stream')
        if si < 0:
            objs[num] = (body, None)
            continue
        head = body[:si]
        rest = body[si + 6:]
        if rest.startswith(b'\r\n'):
            rest = rest[2:]
        elif rest[:1] in (b'\n', b'\r'):
            rest = rest[1:]
        ei = rest.rfind(b'endstream')
        if ei >= 0:
            rest = rest[:ei]
        objs[num] = (head, rest)
    return objs


def _decode_stream(head, data):
    if data is None:
        return None
    names = []
    fm = FILTER_RE.search(head)
    if fm:
        names = [x.decode('latin-1') for x in re.findall(rb'/([A-Za-z0-9]+)', fm.group(1))]
    out = data
    for name in names:
        if name in ('FlateDecode', 'Fl'):
            try:
                out = zlib.decompress(out)
            except zlib.error:
                try:
                    out = zlib.decompress(out, -15)
                except zlib.error:
                    return None
        elif name in ('ASCIIHexDecode', 'AHx'):
            hx = re.sub(rb'[^0-9A-Fa-f]', b'', out.split(b'>')[0])
            if len(hx) % 2:
                hx += b'0'
            try:
                out = bytes.fromhex(hx.decode('ascii'))
            except ValueError:
                return None
        elif name in ('ASCII85Decode', 'A85'):
            txt = out.split(b'~>')[0]
            try:
                out = base64.a85decode(txt, adobe=False)
            except Exception:
                try:
                    out = base64.a85decode(txt, adobe=True)
                except Exception:
                    return None
        else:
            return None
    return out


def _hex_to_text(h):
    try:
        b = bytes.fromhex(h if len(h) % 2 == 0 else h + '0')
        if len(b) >= 2 and len(b) % 2 == 0:
            return b.decode('utf-16-be', errors='ignore')
        return b.decode('latin-1', errors='ignore')
    except ValueError:
        return ''


def _parse_cmap(text):
    mapping = {}
    for block in re.findall(r'beginbfchar(.*?)endbfchar', text, re.S):
        for src, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', block):
            mapping[int(src, 16)] = _hex_to_text(dst)
    for block in re.findall(r'beginbfrange(.*?)endbfrange', text, re.S):
        pat = re.compile(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[([^\]]*)\])')
        for m in pat.finditer(block):
            lo, hi = int(m.group(1), 16), int(m.group(2), 16)
            if hi < lo or hi - lo > 65535:
                continue
            if m.group(3) is not None:
                dst = m.group(3)
                width = max(2, len(dst) // 2)
                base = int(dst, 16)
                for i in range(hi - lo + 1):
                    try:
                        mapping[lo + i] = (base + i).to_bytes(width, 'big').decode('utf-16-be', errors='ignore')
                    except OverflowError:
                        break
            else:
                items = re.findall(r'<([0-9A-Fa-f]+)>', m.group(4))
                for i, item in enumerate(items):
                    if lo + i <= hi:
                        mapping[lo + i] = _hex_to_text(item)
    return mapping


def _decode_pdf_string(data, is_hex, cmap):
    if not data:
        return ''
    if cmap:
        if is_hex and len(data) % 2 == 0 and len(data) >= 2:
            codes = [int.from_bytes(data[i:i + 2], 'big') for i in range(0, len(data), 2)]
            if all(c in cmap for c in codes):
                return ''.join(cmap[c] for c in codes)
        if is_hex and all(b in cmap for b in data):
            return ''.join(cmap[b] for b in data)
        if not is_hex and any(b >= 0x80 for b in data) and all(b in cmap for b in data):
            return ''.join(cmap[b] for b in data)
    chars = []
    for b in data:
        if b < 0x20:
            if b in (0x09, 0x0a, 0x0d):
                chars.append(' ')
            continue
        if b < 0x7f:
            chars.append(chr(b))
        else:
            try:
                chars.append(bytes([b]).decode('cp1252'))
            except UnicodeDecodeError:
                chars.append(chr(b))
    return ''.join(chars)


def _tokens(data):
    n = len(data)
    i = 0
    while i < n:
        c = data[i]
        if c in b' \t\r\n\x0c\x00':
            i += 1
            continue
        if c == 0x25:
            j = data.find(b'\n', i)
            i = n if j < 0 else j + 1
            continue
        if c == 0x28:
            depth = 1
            i += 1
            buf = bytearray()
            while i < n and depth:
                ch = data[i]
                if ch == 0x5c:
                    i += 1
                    if i >= n:
                        break
                    esc = data[i]
                    if esc in b'nrtbf':
                        buf.extend({0x6e: b'\n', 0x72: b'\r', 0x74: b'\t', 0x62: b'\b', 0x66: b'\f'}[esc])
                        i += 1
                    elif esc in b'()\\':
                        buf.append(esc)
                        i += 1
                    elif 0x30 <= esc <= 0x37:
                        digits = ''
                        while i < n and len(digits) < 3 and 0x30 <= data[i] <= 0x37:
                            digits += chr(data[i])
                            i += 1
                        buf.append(int(digits, 8) & 0xff)
                    elif esc in (0x0a, 0x0d):
                        i += 1
                        if esc == 0x0d and i < n and data[i] == 0x0a:
                            i += 1
                    else:
                        buf.append(esc)
                        i += 1
                    continue
                if ch == 0x28:
                    depth += 1
                    buf.append(ch)
                    i += 1
                    continue
                if ch == 0x29:
                    depth -= 1
                    if depth:
                        buf.append(ch)
                    i += 1
                    continue
                buf.append(ch)
                i += 1
            yield ('str', bytes(buf), False)
            continue
        if c == 0x3c:
            if data[i + 1:i + 2] == b'<':
                yield ('op', '<<', False)
                i += 2
                continue
            j = data.find(b'>', i)
            if j < 0:
                break
            hx = re.sub(rb'[^0-9A-Fa-f]', b'', data[i + 1:j])
            if len(hx) % 2:
                hx += b'0'
            try:
                val = bytes.fromhex(hx.decode('ascii'))
            except ValueError:
                val = b''
            yield ('str', val, True)
            i = j + 1
            continue
        if c == 0x3e and data[i + 1:i + 2] == b'>':
            yield ('op', '>>', False)
            i += 2
            continue
        if c in b'[]':
            yield ('op', chr(c), False)
            i += 1
            continue
        if c == 0x2f:
            j = i + 1
            while j < n and data[j] not in b' \t\r\n()<>[]{}/%':
                j += 1
            yield ('name', data[i + 1:j].decode('latin-1'), False)
            i = j
            continue
        j = i
        while j < n and data[j] not in b' \t\r\n()<>[]{}/%':
            j += 1
        tok = data[i:j].decode('latin-1')
        i = j
        try:
            yield ('num', float(tok), False)
        except ValueError:
            yield ('op', tok, False)


def _last_string(stack, cmap):
    for item in reversed(stack):
        if item[0] == 'str':
            return _decode_pdf_string(item[1], item[2], cmap)
    return ''


def _content_text(data, cmap):
    out = []
    stack = []
    last_x = None
    last_y = None
    for kind, val, is_hex in _tokens(data):
        if kind != 'op':
            stack.append((kind, val, is_hex))
            continue
        op = val
        if op in ('[', ']'):
            continue
        if op == 'BT':
            if out and not out[-1].endswith('\n'):
                out.append('\n')
        elif op == 'Tj':
            out.append(_last_string(stack, cmap))
        elif op == 'TJ':
            for item in stack:
                if item[0] == 'str':
                    out.append(_decode_pdf_string(item[1], item[2], cmap))
                elif item[0] == 'num' and item[1] <= -120:
                    out.append(' ')
        elif op in ("'", '"'):
            out.append('\n')
            out.append(_last_string(stack, cmap))
        elif op in ('Td', 'TD'):
            nums = [item[1] for item in stack if item[0] == 'num']
            if len(nums) >= 2:
                tx, ty = nums[-2], nums[-1]
                if abs(ty) > 0.01:
                    out.append('\n')
                elif tx > 0.01:
                    out.append(' ')
        elif op == 'Tm':
            nums = [item[1] for item in stack if item[0] == 'num']
            if len(nums) >= 6:
                x, y = nums[-2], nums[-1]
                if last_y is not None and abs(y - last_y) > 1.0:
                    out.append('\n')
                elif last_x is not None and abs(x - last_x) > 1.0:
                    out.append(' ')
                last_x, last_y = x, y
        elif op == 'T*':
            out.append('\n')
        stack = []
    return ''.join(out)


def _clean_page_text(text):
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' ')
    lines = [re.sub(r'[ ]{2,}', ' ', ln).strip() for ln in text.split('\n')]
    text = '\n'.join(lines)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _ordered_pages(objs):
    order = []
    seen = set()

    def visit(num):
        if num in seen or num not in objs:
            return
        seen.add(num)
        head = objs[num][0]
        if PAGE_TYPE_RE.search(head):
            order.append(num)
            return
        km = KIDS_RE.search(head)
        if km:
            for ref in REF_RE.findall(km.group(1)):
                visit(int(ref))

    for num in sorted(objs):
        head = objs[num][0]
        if CATALOG_TYPE_RE.search(head):
            pm = re.search(rb'/Pages\s+(\d+)\s+\d+\s+R', head)
            if pm:
                visit(int(pm.group(1)))
    if not order:
        order = [num for num in sorted(objs) if PAGE_TYPE_RE.search(objs[num][0])]
    return order


def extract_pdf(raw):
    objs = _load_objects(raw)
    if not objs:
        raise RTError('PDF has no readable indirect objects; cannot extract a text layer')
    decoded = {}
    for num, (head, data) in objs.items():
        if data is not None:
            if re.search(rb'/Subtype\s*/Image\b', head) or re.search(rb'/Length[123]\b', head):
                continue
            dec = _decode_stream(head, data)
            if dec is not None:
                decoded[num] = dec
    cmap = {}
    for num in sorted(decoded):
        dec = decoded[num]
        if b'beginbfchar' in dec or b'beginbfrange' in dec:
            for code, txt in _parse_cmap(dec.decode('latin-1', errors='ignore')).items():
                cmap.setdefault(code, txt)
    page_refs = _ordered_pages(objs)
    pages = []
    for pnum in page_refs:
        head = objs[pnum][0]
        chunks = []
        cm = CONTENT_RE.search(head)
        if cm:
            for ref in REF_RE.findall(cm.group(1)):
                ref = int(ref)
                dec = decoded.get(ref)
                if dec is None and ref in objs and objs[ref][1] is not None:
                    dec = _decode_stream(objs[ref][0], objs[ref][1])
                if dec:
                    chunks.append(dec)
        pages.append(_clean_page_text(_content_text(b'\n'.join(chunks), cmap)))
    if not any(t.strip() for t in pages):
        fallback = []
        for num in sorted(decoded):
            dec = decoded[num]
            if b'Tj' in dec or b'TJ' in dec:
                txt = _clean_page_text(_content_text(dec, cmap))
                if txt.strip():
                    fallback.append(txt)
        pages = fallback
    if not any(t.strip() for t in pages):
        raise RTError('PDF has no extractable text layer (scanned image, vector-only text or unsupported encoding); record unreadable pages in uncertainty and transcribe them manually or with an OCR/PDF tool')
    joined = '\n'.join(pages)
    letters = len(re.findall(r'[A-Za-z\u4e00-\u9fff]', joined))
    nonspace = len(re.sub(r'\s+', '', joined))
    ratio = round(letters / nonspace, 4) if nonspace else 0.0
    if letters < 40:
        raise RTError('extracted PDF text is too short (%d letters/CJK characters) to be a usable text layer; verify pages manually' % letters)
    if ratio < 0.35:
        raise RTError('extracted PDF text looks garbled (letter/CJK ratio %.2f); the PDF likely uses subset fonts without a Unicode map; transcribe manually' % ratio)
    warnings = []
    unreadable = [idx for idx, t in enumerate(pages, 1) if not t.strip()]
    if unreadable:
        warnings.append('page(s) %s yielded no text (scanned or image-only); handle them per the uncertainty policy' % ', '.join(str(x) for x in unreadable))
    if ratio < 0.5:
        warnings.append('low letter ratio %.2f: check the extracted text against the PDF before translating' % ratio)
    if '\ufffd' in joined:
        warnings.append('replacement characters found; some glyphs could not be mapped to Unicode')
    lines = []
    for idx, t in enumerate(pages, 1):
        lines.append('=== PAGE %d ===' % idx)
        if t.strip():
            lines.append(t.strip())
        lines.append('')
    text = '\n'.join(lines).rstrip('\n') + '\n'
    return {'format': 'pdf', 'text': text, 'pages': len(pages), 'unreadable_pages': unreadable, 'letter_ratio': ratio, 'warnings': warnings}


def _xml_text(chunk):
    pieces = []
    for tm in re.finditer(r'<w:t(?:\s[^>]*)?>(.*?)</w:t>|<w:tab/>|<w:br/>', chunk, re.S):
        if tm.group(1) is not None:
            pieces.append(html.unescape(tm.group(1)))
        elif tm.group(0).startswith('<w:tab'):
            pieces.append(' ')
        else:
            pieces.append('\n')
    return ''.join(pieces).strip()


def extract_docx(path):
    try:
        with zipfile.ZipFile(path) as zf:
            if 'word/document.xml' not in zf.namelist():
                raise RTError('DOCX archive has no word/document.xml part')
            xml = zf.read('word/document.xml').decode('utf-8', errors='replace')
    except zipfile.BadZipFile as exc:
        raise RTError('cannot read DOCX archive: %s' % exc) from exc
    paras = []
    for chunk in re.findall(r'<w:p[ >].*?</w:p>|<w:p/>', xml, re.S):
        text = _xml_text(chunk)
        if text:
            paras.append(text)
    if not paras:
        raise RTError('DOCX contains no paragraph text')
    return {'format': 'docx', 'text': '\n\n'.join(paras) + '\n', 'pages': 0, 'unreadable_pages': [], 'warnings': ['DOCX has no page numbers; page markers are absent, use paragraph ids instead']}


def extract_material(path):
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise RTError('cannot read %s: %s' % (path, exc.strerror or exc)) from exc
    suffix = p.suffix.lower()
    if raw.startswith(b'%PDF'):
        return extract_pdf(raw)
    if suffix == '.pdf':
        raise RTError('%s has a .pdf suffix but no PDF header' % path)
    if suffix == '.docx' or raw[:2] == b'PK':
        return extract_docx(p)
    if raw.startswith(b'\xd0\xcf\x11\xe0'):
        raise RTError('%s is a legacy binary Office file; convert it to UTF-8 text or DOCX first' % path)
    text = read_text(p)
    if not text.endswith('\n'):
        text += '\n'
    return {'format': 'text', 'text': text, 'pages': 0, 'unreadable_pages': [], 'warnings': ['input is already UTF-8 text; reused as-is']}
