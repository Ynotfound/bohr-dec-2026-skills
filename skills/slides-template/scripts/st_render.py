"""Deterministic vector PDF preview renderer for slides-template (stdlib only).

This is a layout-approximation preview, NOT a PowerPoint/LibreOffice render.
Every page is the slide area plus a bottom band that carries the marker
"non-Office preview" and the page number, so the band never overlaps content.
"""
import struct
import zlib
from pathlib import Path
import st_core as C
import st_fit as F

BAND = 18.0
MARKER = 'non-Office preview'
SPACING = 1.18


def _num(v):
    s = ('%.3f' % float(v)).rstrip('0').rstrip('.')
    return s if s not in ('-0', '') else '0'


def _rgb(hex6):
    h = F.normalize_hex(hex6)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _escape_lit(raw):
    out = bytearray()
    for b in raw:
        if b in (0x5c, 0x28, 0x29):
            out.append(0x5c)
            out.append(b)
        elif b == 0x0a:
            out.extend(b'\\n')
        elif b == 0x0d:
            out.extend(b'\\r')
        elif b == 0x09:
            out.extend(b'\\t')
        else:
            out.append(b)
    return bytes(out)


def _runs(text):
    out, buf, cur = [], '', None
    for ch in str(text):
        try:
            ch.encode('cp1252')
            ok = True
        except Exception:
            ok = False
        if cur is None or ok == cur:
            buf += ch
            cur = ok
        else:
            out.append((buf, cur))
            buf, cur = ch, ok
    if buf:
        out.append((buf, cur))
    return out


def text_ops(text, pt, color, bold, x_pt, y_pt):
    r, g, b = _rgb(color)
    ops = []
    x = float(x_pt)
    for seg, ok in _runs(text):
        if ok:
            raw = seg.encode('cp1252')
            w = sum(F.char_em(c) for c in seg) * pt
            ops.append('BT /%s %s Tf %s %s %s rg 1 0 0 1 %s %s Tm (%s) Tj ET' % (
                'F2' if bold else 'F1', _num(pt), _num(r), _num(g), _num(b), _num(x), _num(y_pt),
                _escape_lit(raw).decode('latin-1')))
        else:
            w = len(seg) * pt
            hx = seg.encode('utf-16-be').hex().upper()
            ops.append('BT /F3 %s Tf %s %s %s rg 1 0 0 1 %s %s Tm <%s> Tj ET' % (
                _num(pt), _num(r), _num(g), _num(b), _num(x), _num(y_pt), hx))
        x += w
    return ops


def _png_rgb(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    pos, idat, plte = 8, bytearray(), None
    w = h = bd = ct = il = None
    while pos + 8 <= len(data):
        ln, tag = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tag == b'IHDR':
            w, h, bd, ct, _c, _f, il = struct.unpack('>IIBBBBB', body[:13])
        elif tag == b'PLTE':
            plte = body
        elif tag == b'IDAT':
            idat += body
        elif tag == b'IEND':
            break
    if not w or not h or il != 0 or bd not in (8, 16) or ct not in (0, 2, 3, 4, 6):
        return None
    if w * h > 6000000:
        return None
    try:
        raw = zlib.decompress(bytes(idat))
    except Exception:
        return None
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    bpp = ch * (bd // 8)
    stride = w * bpp
    rows, prev, p = [], bytearray(stride), 0
    for _ in range(h):
        if p >= len(raw):
            return None
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if len(line) < stride:
            return None
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xff
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xff
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xff
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xff
        elif ft != 0:
            return None
        prev = line
        rows.append(line)
    out = bytearray()
    for line in rows:
        if bd == 16:
            line = line[0::2]
        if ct == 2:
            out += line
        elif ct == 6:
            for i in range(0, len(line), 4):
                out += line[i:i + 3]
        elif ct == 0:
            for v in line:
                out += bytes((v, v, v))
        elif ct == 4:
            for i in range(0, len(line), 2):
                v = line[i]
                out += bytes((v, v, v))
        else:
            if plte is None:
                return None
            for idx in line:
                j = idx * 3
                out += plte[j:j + 3] if j + 3 <= len(plte) else b'\x00\x00\x00'
    return w, h, bytes(out)


def _jpeg_info(data):
    i, n, w, h, comps = 2, len(data), 0, 0, 3
    while i + 4 <= n:
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        i += 2
        if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7 or m == 0x01:
            continue
        if i + 2 > n:
            break
        seg = int.from_bytes(data[i:i + 2], 'big')
        if seg < 2:
            break
        if m in (0xC0, 0xC1, 0xC2):
            if i + 8 <= n:
                h = int.from_bytes(data[i + 3:i + 5], 'big')
                w = int.from_bytes(data[i + 5:i + 7], 'big')
                comps = data[i + 7]
            break
        i += seg
    return w, h, comps


def render_preview_pdf(plan, template, media, out_path):
    size = template['size']
    W, H = size['w'] * 72.0, size['h'] * 72.0
    PH = H + BAND
    slides = plan.get('slides') or []
    pal = plan.get('palette') or {}
    colors = (template.get('theme') or {}).get('colors') or {}
    tx = pal.get('text') or colors.get('tx1') or colors.get('dk1') or '1F2933'
    muted = pal.get('muted') or colors.get('dk2') or '3E4C59'
    accent = pal.get('accent') or colors.get('accent1') or '1F4E79'
    bg = pal.get('bg') or colors.get('bg1') or colors.get('lt1') or 'FFFFFF'
    hdr_fill = pal.get('table_header_fill') or colors.get('lt2') or 'F5F7FA'
    imgs, img_by_sha, pages = [], {}, []

    def yb(y_in, h_in):
        return BAND + H - (y_in + h_in) * 72.0

    for pos, sl in enumerate(slides, 1):
        ops, used = [], []

        def rect(box, fill=None, stroke=None, lw=0.6, inset=0.3):
            x = box['x'] * 72.0 + inset
            y = yb(box['y'], box['h']) + inset
            w = max(0.4, box['w'] * 72.0 - 2 * inset)
            h = max(0.4, box['h'] * 72.0 - 2 * inset)
            parts = ['q']
            if fill:
                r, g, b = _rgb(fill)
                parts.append('%s %s %s rg' % (_num(r), _num(g), _num(b)))
            if stroke:
                r, g, b = _rgb(stroke)
                parts.append('%s %s %s RG %s w' % (_num(r), _num(g), _num(b), _num(lw)))
            parts.append('%s %s %s %s re' % (_num(x), _num(y), _num(w), _num(h)))
            parts.append('B' if (fill and stroke) else ('f' if fill else 'S'))
            parts.append('Q')
            ops.append(' '.join(parts))

        def text_block(box, text, pt, color, bold=False, align='l', pad=0.06, pad_top=0.05, clip=True):
            txt = str(text or '')
            if not txt.strip():
                return
            bw = max(0.2, box['w'] - 2 * pad)
            lines = F.wrap_text_lines(txt, bw, pt)
            lh = pt * SPACING / 72.0
            x0 = box['x'] * 72.0
            y0 = yb(box['y'], box['h'])
            if clip:
                ops.append('q %s %s %s %s re W n' % (_num(x0), _num(y0), _num(box['w'] * 72.0), _num(box['h'] * 72.0)))
            avail = box['w'] * 72.0 - 2 * pad * 72.0
            for k, line in enumerate(lines):
                if not line:
                    continue
                wline = F.text_width_em(line) * pt
                if align == 'ctr':
                    x_pt = (box['x'] + box['w'] / 2.0) * 72.0 - min(wline, avail) / 2.0
                elif align == 'r':
                    x_pt = (box['x'] + box['w'] - pad) * 72.0 - wline
                else:
                    x_pt = (box['x'] + pad) * 72.0
                x_pt = max(x0 + pad * 72.0, min(x_pt, x0 + box['w'] * 72.0))
                y_pt = BAND + H - (box['y'] + pad_top + k * lh + pt * 0.80 / 72.0) * 72.0
                if y_pt < y0:
                    break
                ops.extend(text_ops(line, pt, color, bold, x_pt, y_pt))
            if clip:
                ops.append('Q')

        def bullet_block(part):
            box = part['box']
            pt = part.get('pt', 14)
            pad = 0.08
            lh = pt * SPACING / 72.0
            y = box['y'] + 0.04
            bottom = box['y'] + box['h'] - 0.01
            ops.append('q %s %s %s %s re W n' % (_num(box['x'] * 72.0), _num(yb(box['y'], box['h'])),
                                                _num(box['w'] * 72.0), _num(box['h'] * 72.0)))
            for it in part.get('items', []):
                lines = F.wrap_text_lines(it.get('text', ''), max(0.3, box['w'] - 2 * pad - 0.20), pt)
                for k, line in enumerate(lines):
                    if y + lh > bottom + 0.02:
                        break
                    base = BAND + H - (y + pt * 0.80 / 72.0) * 72.0
                    if k == 0:
                        ops.extend(text_ops('\u2022', pt, tx, False, (box['x'] + pad) * 72.0, base))
                    if line:
                        ops.extend(text_ops(line, pt, tx, False, (box['x'] + pad + 0.20) * 72.0, base))
                    y += lh
                y += 0.35 * pt / 72.0
            ops.append('Q')

        def draw_image(f):
            data = media.get(f.get('part_name'), b'')
            box = f['render']
            x, y = box['x'] * 72.0, yb(box['y'], box['h'])
            w, h = box['w'] * 72.0, box['h'] * 72.0
            name = None
            meta = None
            if data[:8] == b'\x89PNG\r\n\x1a\n':
                dec = _png_rgb(data)
                if dec:
                    meta = {'pw': dec[0], 'ph': dec[1], 'kind': 'flate', 'data': zlib.compress(dec[2], 6),
                            'cs': 'DeviceRGB', 'bpc': 8}
            elif data[:3] == b'\xff\xd8\xff':
                jw, jh, comps = _jpeg_info(data)
                if jw and jh and comps in (1, 3):
                    meta = {'pw': jw, 'ph': jh, 'kind': 'jpeg', 'data': data,
                            'cs': 'DeviceGray' if comps == 1 else 'DeviceRGB', 'bpc': 8}
            if meta is not None:
                sha = C.sha_bytes(data) + ('g' if meta['cs'] == 'DeviceGray' else '')
                if sha not in img_by_sha:
                    nm = 'Im%d' % (len(imgs) + 1)
                    img_by_sha[sha] = (nm, meta)
                    imgs.append(sha)
                name = img_by_sha[sha][0]
                if name not in used:
                    used.append(name)
                ops.append('q %s 0 0 %s %s %s cm /%s Do Q' % (_num(w), _num(h), _num(x), _num(y), name))
            else:
                ops.append('q 0.93 0.93 0.95 rg 0.35 0.38 0.42 RG 1 w %s %s %s %s re B Q' % (
                    _num(x), _num(y), _num(w), _num(h)))
                lpt = min(10.0, max(6.0, h / 6.0))
                ops.extend(text_ops('[image preview unavailable]', lpt, '3E4C59', False, x + 6, y + h / 2.0 - lpt / 3.0))

        ops.append('q %s %s %s rg 0 0 %s %s re f Q' % (_num(_rgb(bg)[0]), _num(_rgb(bg)[1]), _num(_rgb(bg)[2]),
                                                        _num(W), _num(PH)))
        if sl.get('title'):
            t = sl['title']
            text_block(t['box'], t['text'], t['pt'], tx, True, t.get('align', 'l'))
        if sl.get('subtitle'):
            s = sl['subtitle']
            text_block(s['box'], s['text'], s['pt'], muted, False, 'ctr')
        cl = sl.get('claim')
        if cl:
            text_block(cl['box'], cl['text'], cl['pt'], accent, True, 'l')
            if cl.get('rule'):
                rect(cl['rule'], fill=accent, inset=0.0)
        if sl.get('body'):
            for part in sl['body'].get('parts', []):
                bullet_block(part)
        for f in sl.get('figures') or []:
            draw_image(f)
            if f.get('caption_box'):
                text_block(f['caption_box'], f['caption'], f.get('caption_pt', 10), muted, False, 'l', pad=0.04, pad_top=0.02)
        tb = sl.get('table')
        if tb:
            for c in tb.get('cells', []):
                rect(c['box'], fill=(hdr_fill if c.get('header') else None), stroke=muted, lw=0.5, inset=0.25)
                text_block(c['box'], c.get('text', ''), c.get('pt', tb.get('pt', 10)), tx, bool(c.get('header')), 'l',
                           pad=0.05, pad_top=0.035)
        ft = sl.get('footer')
        if ft:
            text_block(ft['box'], ft['text'], ft.get('pt', 10), muted, False, 'l', pad=0.05, pad_top=0.02)
        if sl.get('slidenum'):
            sb = sl['slidenum']['box']
            text_block(sb, str(pos), 10, muted, False, 'r', pad=0.05, pad_top=0.02)
        ops.append('q 0.95 0.95 0.96 rg 0 0 %s %s re f Q' % (_num(W), _num(BAND)))
        ops.append('q 0.75 0.78 0.82 RG 0.5 w 0 %s m %s %s l S Q' % (_num(BAND), _num(W), _num(BAND)))
        ops.extend(text_ops('%s  |  slide %d/%d  |  vector layout approximation, not PowerPoint/LibreOffice rendering'
                            % (MARKER, pos, len(slides)), 7.5, '4A5568', False, 12, 6.2))
        ops.extend(text_ops('page %d/%d' % (pos, len(slides)), 7.5, '4A5568', False, W - 54, 6.2))
        pages.append({'content': '\n'.join(ops), 'images': used})

    page0 = 8 + len(imgs)
    content0 = page0 + len(pages)
    kids = ' '.join('%d 0 R' % (page0 + i) for i in range(len(pages)))
    objs = {1: b'<< /Type /Catalog /Pages 2 0 R >>',
            2: ('<< /Type /Pages /Kids [%s] /Count %d >>' % (kids, len(pages))).encode('latin-1'),
            3: b'<< /Title (slides-template preview) /Producer (slides-template st_render) /CreationDate (D:20260101000000Z) >>',
            4: b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
            5: b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
            6: b'<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H /DescendantFonts [7 0 R] >>',
            7: b'<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 2 >> /DW 1000 >>'}
    img_num = {}
    for k, sha in enumerate(imgs):
        nm, meta = img_by_sha[sha]
        num = 8 + k
        flt = '/FlateDecode' if meta['kind'] == 'flate' else '/DCTDecode'
        head = ('<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent %d /Filter %s /Length %d >>\nstream\n'
                % (meta['pw'], meta['ph'], meta['cs'], meta['bpc'], flt, len(meta['data']))).encode('latin-1')
        objs[num] = head + meta['data'] + b'\nendstream'
        img_num[nm] = num
    for i, pg in enumerate(pages):
        xo = ''
        if pg['images']:
            xo = ' /XObject << %s >>' % ' '.join('/%s %d 0 R' % (nm, img_num[nm]) for nm in pg['images'])
        objs[page0 + i] = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s %s] /Resources << /Font << /F1 4 0 R /F2 5 0 R /F3 6 0 R >>%s >> /Contents %d 0 R >>'
                           % (_num(W), _num(PH), xo, content0 + i)).encode('latin-1')
        cb = pg['content'].encode('latin-1')
        objs[content0 + i] = ('<< /Length %d >>\nstream\n' % len(cb)).encode('latin-1') + cb + b'\nendstream'
    n = 7 + len(imgs) + 2 * len(pages)
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = {}
    for num in range(1, n + 1):
        offsets[num] = len(out)
        out += ('%d 0 obj\n' % num).encode('latin-1') + objs[num] + b'\nendobj\n'
    xref = len(out)
    out += ('xref\n0 %d\n' % (n + 1)).encode('latin-1') + b'0000000000 65535 f \n'
    for num in range(1, n + 1):
        out += ('%010d 00000 n \n' % offsets[num]).encode('latin-1')
    out += ('trailer\n<< /Size %d /Root 1 0 R /Info 3 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (n + 1, xref)).encode('latin-1')
    out_path = Path(out_path)
    out_path.write_bytes(bytes(out))
    raw = out_path.read_bytes()
    return {'file': out_path.name, 'bytes': len(raw), 'sha256': C.sha_bytes(raw), 'pages': len(pages),
            'images_embedded': len(imgs), 'kind': 'deterministic_vector_preview', 'office_render': False,
            'marker': MARKER}
