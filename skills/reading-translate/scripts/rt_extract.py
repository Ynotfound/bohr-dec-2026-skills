"""Best-effort material extraction for reading-translate (Python standard library only).

Text-layer PDF extraction and DOCX paragraph extraction. Scanned pages, image-only
formulas or unsupported font encodings raise a readable RTError instead of
fabricating text, so the caller can record the unreadable range honestly.
"""
from __future__ import annotations

import base64
import html
import unicodedata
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


GLYPH_NAMES = {
    'ff': 'ff', 'fi': 'fi', 'fl': 'fl', 'ffi': 'ffi', 'ffl': 'ffl',
    'dotlessi': 'ı', 'dotlessj': 'ȷ', 'germandbls': 'ß', 'Germandbls': 'ẞ',
    'ae': 'æ', 'AE': 'Æ', 'oe': 'œ', 'OE': 'Œ', 'oslash': 'ø', 'Oslash': 'Ø',
    'lslash': 'ł', 'Lslash': 'Ł', 'eth': 'ð', 'ETH': 'Ð', 'thorn': 'þ', 'THORN': 'Þ',
    'quoteleft': '‘', 'quoteright': '’', 'quotedblleft': '“', 'quotedblright': '”',
    'quotesinglbase': '‚', 'quotedblbase': '„', 'endash': '–', 'emdash': '—',
    'bullet': '•', 'ellipsis': '…', 'hyphen': '-', 'minus': '−', 'periodcentered': '·',
    'dagger': '†', 'daggerdbl': '‡', 'section': '§', 'paragraph': '¶', 'degree': '°',
    'plusminus': '±', 'multiply': '×', 'divide': '÷', 'fraction': '⁄',
    'guilsinglleft': '‹', 'guilsinglright': '›', 'guillemotleft': '«', 'guillemotright': '»',
    'exclamdown': '¡', 'questiondown': '¿', 'cent': '¢', 'sterling': '£', 'yen': '¥',
    'Euro': '€', 'trademark': '™', 'copyright': '©', 'registered': '®', 'perthousand': '‰',
    'ordmasculine': 'º', 'ordfeminine': 'ª', 'nbspace': ' ', 'sfthyphen': '-', 'space': ' ',
    'florin': 'ƒ', 'circumflex': '^', 'tilde': '~', 'grave': '`', 'acute': '´',
    'dieresis': '¨', 'macron': '¯', 'breve': '˘', 'caron': 'ˇ', 'ring': '˚',
    'cedilla': '¸', 'ogonek': '˛', 'hungarumlaut': '˝', 'dotaccent': '˙',
    'quotedbl': '"', 'quotesingle': "'", 'backslash': '\\', 'asciitilde': '~',
    'asciicircum': '^', 'underscore': '_', 'braceleft': '{', 'braceright': '}',
    'bracketleft': '[', 'bracketright': ']', 'parenleft': '(', 'parenright': ')',
    'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4',
    'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9',
}
_ACCENT_WORDS = {
    'acute': 'ACUTE', 'grave': 'GRAVE', 'circumflex': 'CIRCUMFLEX', 'dieresis': 'DIAERESIS',
    'tilde': 'TILDE', 'ring': 'RING ABOVE', 'cedilla': 'CEDILLA', 'caron': 'CARON',
    'breve': 'BREVE', 'macron': 'MACRON', 'ogonek': 'OGONEK', 'dotaccent': 'DOT ABOVE',
    'hungarumlaut': 'DOUBLE ACUTE',
}
_ACCENT_RE = re.compile(r'^([A-Za-z])(acute|grave|circumflex|dieresis|tilde|ring|cedilla|caron|breve|macron|ogonek|dotaccent|hungarumlaut)$')


def _glyph_unicode(name):
    '''Map a PDF glyph name from /Encoding /Differences to Unicode text.'''
    if name in GLYPH_NAMES:
        return GLYPH_NAMES[name]
    if len(name) == 1 and name.isalpha():
        return name
    m = _ACCENT_RE.match(name)
    if m:
        base, acc = m.group(1), m.group(2)
        case = 'CAPITAL' if base.isupper() else 'SMALL'
        try:
            return unicodedata.lookup('LATIN %s LETTER %s WITH %s' % (case, base.upper(), _ACCENT_WORDS[acc]))
        except KeyError:
            return None
    return None


def _decode_font_string(data, is_hex, info):
    '''Decode a shown string with one font's ToUnicode CMap, /Differences map, then cp1252.'''
    if not data:
        return ''
    cmap = info.get('cmap') or {}
    enc = info.get('enc') or {}
    if cmap:
        if len(data) % 2 == 0 and len(data) >= 2:
            codes = [int.from_bytes(data[i:i + 2], 'big') for i in range(0, len(data), 2)]
            if all(c in cmap for c in codes):
                return ''.join(cmap[c] for c in codes)
        if all(b in cmap for b in data):
            return ''.join(cmap[b] for b in data)
    chars = []
    for b in data:
        if b in enc:
            chars.append(enc[b])
            continue
        if b < 0x20:
            if b in (0x09, 0x0a, 0x0d):
                chars.append(' ')
            continue
        if b < 0x7f:
            chars.append(chr(b))
            continue
        try:
            chars.append(bytes([b]).decode('cp1252'))
        except UnicodeDecodeError:
            chars.append(chr(b))
    return ''.join(chars)


def _show_item(item, font, cmap):
    if font:
        return _decode_font_string(item[1], item[2], font)
    return _decode_pdf_string(item[1], item[2], cmap)


def _dict_scan(data, start):
    '''Return the index just past the matching >> of the dictionary starting at data[start:start+2] == b'<<'.'''
    depth = 0
    i = start
    n = len(data)
    while i < n - 1:
        two = data[i:i + 2]
        if two == b'<<':
            depth += 1
            i += 2
            continue
        if two == b'>>':
            depth -= 1
            i += 2
            if depth == 0:
                return i
            continue
        if data[i:i + 1] == b'(':
            d = 1
            i += 1
            while i < n and d:
                c = data[i]
                if c == 0x5c:
                    i += 2
                    continue
                if c == 0x28:
                    d += 1
                elif c == 0x29:
                    d -= 1
                i += 1
            continue
        i += 1
    return -1


def _dict_value(data, key):
    '''Value of /Key as (inner_dict_bytes, indirect_ref_number); either may be None.'''
    idx = 0
    while True:
        j = data.find(key, idx)
        if j < 0:
            return None, None
        k = j + len(key)
        nxt = data[k:k + 1]
        if nxt.isalnum() or nxt == b'_':
            idx = k
            continue
        while k < len(data) and data[k] in b' \t\r\n\x0c':
            k += 1
        if data[k:k + 2] == b'<<':
            end = _dict_scan(data, k)
            if end > 0:
                return data[k + 2:end - 2], None
            return None, None
        m = re.match(rb'(\d+)\s+\d+\s+R', data[k:k + 40])
        if m:
            return None, int(m.group(1))
        idx = k


def _expand_object_streams(objs):
    '''Add objects stored inside /Type /ObjStm streams (PDF 1.5+ compressed object streams).'''
    extra = {}
    for num in sorted(objs):
        head, data = objs[num]
        if data is None or not re.search(rb'/Type\s*/ObjStm\b', head):
            continue
        dec = _decode_stream(head, data)
        if not dec:
            continue
        nm = re.search(rb'/N\s+(\d+)', head)
        fm = re.search(rb'/First\s+(\d+)', head)
        if not nm or not fm:
            continue
        count = int(nm.group(1))
        first = int(fm.group(1))
        toks = dec[:first].split()
        if len(toks) < 2:
            continue
        pairs = []
        try:
            for i in range(0, min(len(toks), 2 * count), 2):
                pairs.append((int(toks[i]), int(toks[i + 1])))
        except ValueError:
            continue
        for i, (onum, off) in enumerate(pairs):
            start = first + off
            end = first + pairs[i + 1][1] if i + 1 < len(pairs) else len(dec)
            if start < first or end > len(dec) or end <= start:
                continue
            if onum not in objs and onum not in extra:
                extra[onum] = (dec[start:end], None)
    objs.update(extra)


def _build_font_info(objs, decoded, num):
    '''Collect one font's ToUnicode CMap and /Encoding /Differences glyph map.'''
    info = {'cmap': {}, 'enc': {}, 'two_byte': False}
    if num not in objs:
        return info
    head = objs[num][0]
    if re.search(rb'/Subtype\s*/Type0\b', head):
        info['two_byte'] = True
    tm = re.search(rb'/ToUnicode\s+(\d+)\s+\d+\s+R', head)
    if tm:
        tu_num = int(tm.group(1))
        tu = decoded.get(tu_num)
        if tu is None and tu_num in objs and objs[tu_num][1] is not None:
            tu = _decode_stream(objs[tu_num][0], objs[tu_num][1])
        if tu:
            info['cmap'] = _parse_cmap(tu.decode('latin-1', errors='ignore'))
    inner, ref = _dict_value(head, b'/Encoding')
    enc_data = inner
    if enc_data is None and ref is not None and ref in objs:
        enc_data = objs[ref][0]
    if enc_data:
        dm = re.search(rb'/Differences\s*\[(.*?)\]', enc_data, re.S)
        if dm:
            code = 0
            for tok in re.finditer(rb'/([^\s/\[\]<>()]+)|(\d+)', dm.group(1)):
                if tok.group(1) is not None:
                    uni = _glyph_unicode(tok.group(1).decode('latin-1'))
                    if uni is not None and 0 <= code < 256:
                        info['enc'][code] = uni
                    code += 1
                else:
                    code = int(tok.group(2))
    return info


def _page_font_map(objs, pnum):
    '''Resource font name -> font object number for a page, following /Parent for inherited /Resources.'''
    seen = set()
    cur = pnum
    res = None
    while cur is not None and cur in objs and cur not in seen and len(seen) < 64:
        seen.add(cur)
        head = objs[cur][0]
        inner, ref = _dict_value(head, b'/Resources')
        if inner is not None:
            res = inner
            break
        if ref is not None and ref in objs:
            res = objs[ref][0]
            break
        pm = re.search(rb'/Parent\s+(\d+)\s+\d+\s+R', head)
        cur = int(pm.group(1)) if pm else None
    if not res:
        return {}
    inner, ref = _dict_value(res, b'/Font')
    if inner is None and ref is not None and ref in objs:
        inner = objs[ref][0]
    if not inner:
        return {}
    fonts = {}
    for name, num in re.findall(rb'/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R', inner):
        fonts[name.decode('latin-1')] = int(num)
    return fonts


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


def _content_text(data, cmap, fonts=None):
    out = []
    breaks = []
    stack = []
    last_x = None
    last_y = None
    cur = None
    leading = 0.0
    fresh = False

    def newline(kind, gap=0.0):
        try:
            gap = abs(float(gap))
        except (TypeError, ValueError):
            gap = 0.0
        if not out:
            return
        if out[-1].endswith('\n'):
            if kind != 'bt' and breaks and breaks[-1][0] == len(out) - 1 and breaks[-1][1] == 'bt':
                breaks[-1] = (len(out) - 1, kind, gap)
            return
        out.append('\n')
        breaks.append((len(out) - 1, kind, gap))

    def put(s):
        if s:
            out.append(s)

    for kind, val, is_hex in _tokens(data):
        if kind != 'op':
            stack.append((kind, val, is_hex))
            continue
        op = val
        if op in ('[', ']'):
            continue
        if op == 'Tf':
            name = None
            for item in reversed(stack):
                if item[0] == 'name':
                    name = item[1]
                    break
            cur = (fonts or {}).get(name)
        elif op == 'BT':
            fresh = True
            newline('bt')
        elif op == 'Tj':
            for item in reversed(stack):
                if item[0] == 'str':
                    put(_show_item(item, cur, cmap))
                    break
        elif op == 'TJ':
            for item in stack:
                if item[0] == 'str':
                    put(_show_item(item, cur, cmap))
                elif item[0] == 'num' and item[1] <= -120:
                    out.append(' ')
        elif op in ("'", '"'):
            newline('lead', leading)
            fresh = False
            if last_y is not None:
                last_y -= leading
            for item in reversed(stack):
                if item[0] == 'str':
                    put(_show_item(item, cur, cmap))
                    break
        elif op == 'TL':
            nums = [item[1] for item in stack if item[0] == 'num']
            if nums:
                leading = nums[-1]
        elif op in ('Td', 'TD'):
            nums = [item[1] for item in stack if item[0] == 'num']
            if len(nums) >= 2:
                tx, ty = nums[-2], nums[-1]
                if op == 'TD':
                    leading = -ty
                if fresh:
                    fresh = False
                    if last_y is not None and abs(ty - last_y) > 0.01:
                        newline('td', ty - last_y)
                    last_y = ty
                elif abs(ty) > 0.01:
                    newline('td', ty)
                    if last_y is not None:
                        last_y += ty
                elif tx > 0.01 and out:
                    out.append(' ')
        elif op == 'Tm':
            nums = [item[1] for item in stack if item[0] == 'num']
            if len(nums) >= 6:
                x, y = nums[-2], nums[-1]
                fresh = False
                if last_y is not None and abs(y - last_y) > 1.0:
                    newline('tm', y - last_y)
                elif last_x is not None and abs(x - last_x) > 1.0 and out:
                    out.append(' ')
                last_x, last_y = x, y
        elif op == 'T*':
            newline('lead', leading)
            fresh = False
            if last_y is not None:
                last_y -= leading
        stack = []
    text = ''.join(out)
    if breaks:
        group = {'td': 'text', 'lead': 'text', 'tm': 'tm'}
        limits = {}
        for grp in ('text', 'tm'):
            vals = sorted(g for _, k, g in breaks if group.get(k) == grp and g > 0.001)
            if len(vals) >= 3:
                limits[grp] = vals[(len(vals) - 1) // 2] * 1.25
        if limits:
            marks = {idx: (bk, g) for idx, bk, g in breaks}
            parts = []
            for i, chunk in enumerate(out):
                parts.append(chunk)
                info = marks.get(i)
                if info and group.get(info[0]) in limits and info[1] > limits[group[info[0]]]:
                    parts.append('\n')
            text = ''.join(parts)
    return text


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
    _expand_object_streams(objs)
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
    font_cache = {}

    def font_info(num):
        if num not in font_cache:
            font_cache[num] = _build_font_info(objs, decoded, num)
        return font_cache[num]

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
        fonts = {}
        for fname, fnum in _page_font_map(objs, pnum).items():
            fonts[fname] = font_info(fnum)
        pages.append(_clean_page_text(_content_text(b'\n'.join(chunks), cmap, fonts)))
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
