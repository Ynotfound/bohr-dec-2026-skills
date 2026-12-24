"""Dependency-free image reading for graphics-curve (Python 3.8+ stdlib).

load_image(path) -> (width, height, rgb_bytearray)

Order of attempts:
1. Pillow (PIL) when installed: fastest and handles progressive JPEG etc.
2. Pure-Python PNG decoder (depth 1/2/4/8/16; gray, RGB, palette, gray+alpha, RGBA).
3. Pure-Python baseline JPEG decoder (SOF0/SOF1, 8-bit, gray or YCbCr, 4:4:4/4:2:2/4:2:0).
Unsupported or corrupt input raises ImageError with a readable reason.
"""
import math
import os
import struct
import zlib


class ImageError(Exception):
    pass


def _clamp8(v):
    v = int(v)
    return 0 if v < 0 else (255 if v > 255 else v)


def load_image(path, prefer_pil=True):
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError as exc:
        raise ImageError('cannot read image file: ' + str(exc))
    if prefer_pil and not os.environ.get('GC_NO_PIL'):
        try:
            from PIL import Image  # type: ignore
            im = Image.open(path)
            im = im.convert('RGB')
            w, h = im.size
            return w, h, bytearray(im.tobytes())
        except Exception:
            pass
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return decode_png(data)
    if data[:2] == b'\xff\xd8':
        return decode_jpeg(data)
    raise ImageError('unsupported image format (expected PNG or JPEG signature)')


def decode_png(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ImageError('not a PNG file')
    pos = 8
    width = height = depth = color = interlace = None
    plte = trns = None
    idat = []
    while pos + 8 <= len(data):
        length, ctype = struct.unpack('>I4s', data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b'IHDR':
            width, height, depth, color, _comp, _flt, interlace = struct.unpack('>IIBBBBB', chunk)
        elif ctype == b'PLTE':
            plte = chunk
        elif ctype == b'tRNS':
            trns = chunk
        elif ctype == b'IDAT':
            idat.append(chunk)
        elif ctype == b'IEND':
            break
    if width is None:
        raise ImageError('PNG missing IHDR chunk')
    if interlace:
        raise ImageError('interlaced (Adam7) PNG is not supported by the built-in decoder; install Pillow or re-save without interlacing')
    if color not in (0, 2, 3, 4, 6):
        raise ImageError('unsupported PNG color type %r' % (color,))
    if depth not in (1, 2, 4, 8, 16):
        raise ImageError('unsupported PNG bit depth %r' % (depth,))
    try:
        raw = zlib.decompress(b''.join(idat))
    except zlib.error as exc:
        raise ImageError('corrupt PNG image data: %s' % exc)
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    bpp = max(1, channels * depth // 8)
    stride = (width * channels * depth + 7) // 8
    if len(raw) < (stride + 1) * height:
        raise ImageError('truncated PNG image data')
    lines = []
    prev = bytearray(stride)
    ip = 0
    for _y in range(height):
        ft = raw[ip]
        ip += 1
        line = bytearray(raw[ip:ip + stride])
        ip += stride
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        elif ft != 0:
            raise ImageError('unsupported PNG filter type %r' % ft)
        lines.append(line)
        prev = line
    if color == 3 and not plte:
        raise ImageError('palette PNG missing PLTE chunk')
    rgb = bytearray(width * height * 3)

    def unpack(line, n):
        if depth == 8:
            return line[:n]
        if depth == 16:
            return line[0:2 * n:2]
        out = bytearray(n)
        per = 8 // depth
        mask = (1 << depth) - 1
        scale = 255 // mask
        for i in range(n):
            byte = line[i // per]
            shift = 8 - depth * ((i % per) + 1)
            out[i] = ((byte >> shift) & mask) * scale
        return out

    o = 0
    for y in range(height):
        line = lines[y]
        if color == 0:
            s = unpack(line, width)
            for x in range(width):
                g = s[x]
                rgb[o] = g
                rgb[o + 1] = g
                rgb[o + 2] = g
                o += 3
        elif color == 2:
            s = unpack(line, width * 3)
            rgb[o:o + width * 3] = s
            o += width * 3
        elif color == 4:
            s = unpack(line, width * 2)
            for x in range(width):
                g = s[2 * x]
                a = s[2 * x + 1]
                v = (g * a + 255 * (255 - a)) // 255
                rgb[o] = v
                rgb[o + 1] = v
                rgb[o + 2] = v
                o += 3
        elif color == 6:
            s = unpack(line, width * 4)
            for x in range(width):
                a = s[4 * x + 3]
                if a == 255:
                    rgb[o:o + 3] = s[4 * x:4 * x + 3]
                else:
                    ia = 255 - a
                    rgb[o] = (s[4 * x] * a + 255 * ia) // 255
                    rgb[o + 1] = (s[4 * x + 1] * a + 255 * ia) // 255
                    rgb[o + 2] = (s[4 * x + 2] * a + 255 * ia) // 255
                o += 3
        else:
            idx = unpack(line, width)
            for x in range(width):
                k = idx[x]
                p = 3 * k
                if p + 2 >= len(plte):
                    raise ImageError('PNG palette index out of range')
                if trns is not None and k < len(trns):
                    a = trns[k]
                    ia = 255 - a
                    rgb[o] = (plte[p] * a + 255 * ia) // 255
                    rgb[o + 1] = (plte[p + 1] * a + 255 * ia) // 255
                    rgb[o + 2] = (plte[p + 2] * a + 255 * ia) // 255
                else:
                    rgb[o] = plte[p]
                    rgb[o + 1] = plte[p + 1]
                    rgb[o + 2] = plte[p + 2]
                o += 3
    return width, height, rgb


# ---------------------------------------------------------------- baseline JPEG

_ZIGZAG = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
]
_COS = [[(1.0 / math.sqrt(2.0) if u == 0 else 1.0) * math.cos((2 * x + 1) * u * math.pi / 16.0) * 0.5
         for u in range(8)] for x in range(8)]


class _BitReader:
    __slots__ = ('data', 'pos', 'buf', 'n')

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.buf = 0
        self.n = 0

    def bit(self):
        if self.n == 0:
            if self.pos < len(self.data):
                self.buf = self.data[self.pos]
                self.pos += 1
            else:
                self.buf = 0
            self.n = 8
        self.n -= 1
        return (self.buf >> self.n) & 1

    def receive(self, s):
        v = 0
        for _ in range(s):
            v = (v << 1) | self.bit()
        return v


def _extend(v, s):
    if s and v < (1 << (s - 1)):
        v -= (1 << s) - 1
    return v


def _build_huff(counts, symbols):
    table = {}
    code = 0
    k = 0
    for length in range(1, 17):
        for _ in range(counts[length - 1]):
            table[(length, code)] = symbols[k]
            k += 1
            code += 1
        code <<= 1
    return table


def _huff_decode(reader, table):
    code = 0
    length = 0
    while length < 16:
        code = (code << 1) | reader.bit()
        length += 1
        sym = table.get((length, code))
        if sym is not None:
            return sym
    raise ImageError('invalid JPEG Huffman code')


def _idct_store(coefs, plane, pw, x0, y0):
    if not any(coefs[1:]):
        v = _clamp8(coefs[0] / 8.0 + 128.5)
        row = bytes([v]) * 8
        for r in range(8):
            o = (y0 + r) * pw + x0
            plane[o:o + 8] = row
        return
    tmp = [[0.0] * 8 for _ in range(8)]
    for v in range(8):
        rv = coefs[v * 8:v * 8 + 8]
        if not any(rv):
            continue
        for x in range(8):
            c = _COS[x]
            tmp[v][x] = (c[0] * rv[0] + c[1] * rv[1] + c[2] * rv[2] + c[3] * rv[3] +
                         c[4] * rv[4] + c[5] * rv[5] + c[6] * rv[6] + c[7] * rv[7])
    for y in range(8):
        cy = _COS[y]
        base = (y0 + y) * pw + x0
        for x in range(8):
            val = (cy[0] * tmp[0][x] + cy[1] * tmp[1][x] + cy[2] * tmp[2][x] + cy[3] * tmp[3][x] +
                   cy[4] * tmp[4][x] + cy[5] * tmp[5][x] + cy[6] * tmp[6][x] + cy[7] * tmp[7][x] + 128.5)
            plane[base + x] = _clamp8(val)


def _decode_block(reader, comp, pred):
    t = _huff_decode(reader, comp['dc'])
    diff = _extend(reader.receive(t), t) if t else 0
    pred += diff
    qt = comp['qt']
    coefs = [0.0] * 64
    coefs[0] = float(pred * qt[0])
    k = 1
    huff_ac = comp['ac']
    while k < 64:
        rs = _huff_decode(reader, huff_ac)
        r = rs >> 4
        s = rs & 15
        if s == 0:
            if r == 15:
                k += 16
                continue
            break
        k += r
        if k >= 64:
            break
        z = _ZIGZAG[k]
        coefs[z] = float(_extend(reader.receive(s), s) * qt[z])
        k += 1
    return pred, coefs


def decode_jpeg(data):
    if data[:2] != b'\xff\xd8':
        raise ImageError('not a JPEG file')
    pos = 2
    n = len(data)
    qtables = {}
    huffs = {}
    frame = None
    restart_interval = 0
    segments = None
    scan = None
    while pos < n:
        if data[pos] != 0xFF:
            pos += 1
            continue
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        pos += 1
        if marker == 0xD9:
            break
        if marker == 0xD8 or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            continue
        if pos + 2 > n:
            break
        length = struct.unpack('>H', data[pos:pos + 2])[0]
        seg = data[pos + 2:pos + length]
        pos += length
        if marker == 0xDB:
            i = 0
            while i < len(seg):
                pq = seg[i] >> 4
                tq = seg[i] & 15
                i += 1
                tbl = [0] * 64
                for k in range(64):
                    if pq:
                        v = struct.unpack('>H', seg[i:i + 2])[0]
                        i += 2
                    else:
                        v = seg[i]
                        i += 1
                    tbl[_ZIGZAG[k]] = v
                qtables[tq] = tbl
        elif marker in (0xC0, 0xC1):
            if seg[0] != 8:
                raise ImageError('unsupported JPEG sample precision %d' % seg[0])
            height, width = struct.unpack('>HH', seg[1:5])
            nc = seg[5]
            comps = []
            j = 6
            for _ in range(nc):
                comps.append({'id': seg[j], 'h': seg[j + 1] >> 4, 'v': seg[j + 1] & 15, 'tq': seg[j + 2]})
                j += 3
            frame = {'width': width, 'height': height, 'comps': comps}
        elif marker == 0xC2:
            raise ImageError('progressive JPEG is not supported by the built-in decoder; install Pillow or re-save as baseline JPEG')
        elif 0xC3 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            raise ImageError('unsupported JPEG frame marker 0x%02X' % marker)
        elif marker == 0xC4:
            i = 0
            while i < len(seg):
                tc = seg[i] >> 4
                th = seg[i] & 15
                counts = list(seg[i + 1:i + 17])
                total = sum(counts)
                symbols = list(seg[i + 17:i + 17 + total])
                huffs[(tc, th)] = _build_huff(counts, symbols)
                i += 17 + total
        elif marker == 0xDD:
            restart_interval = struct.unpack('>H', seg[:2])[0]
        elif marker == 0xDA:
            ns = seg[0]
            scomps = []
            j = 1
            for _ in range(ns):
                scomps.append((seg[j], seg[j + 1] >> 4, seg[j + 1] & 15))
                j += 2
            ss, se, ah, al = seg[j], seg[j + 1], seg[j + 2] >> 4, seg[j + 2] & 15
            if ss != 0 or se != 63 or ah != 0 or al != 0:
                raise ImageError('non-baseline JPEG scan parameters are not supported')
            segments = []
            cur = bytearray()
            i = pos
            while i < n:
                b = data[i]
                if b != 0xFF:
                    cur.append(b)
                    i += 1
                    continue
                nxt = data[i + 1] if i + 1 < n else 0xD9
                if nxt == 0x00:
                    cur.append(0xFF)
                    i += 2
                elif 0xD0 <= nxt <= 0xD7:
                    segments.append(bytes(cur))
                    cur = bytearray()
                    i += 2
                elif nxt == 0xFF:
                    i += 1
                else:
                    break
            segments.append(bytes(cur))
            scan = scomps
            break
    if frame is None:
        raise ImageError('JPEG missing SOF frame header')
    if scan is None:
        raise ImageError('JPEG missing SOS scan header')
    width = frame['width']
    height = frame['height']
    if width <= 0 or height <= 0:
        raise ImageError('invalid JPEG dimensions')
    comps = frame['comps']
    by_id = {c['id']: c for c in comps}
    max_h = max(c['h'] for c in comps)
    max_v = max(c['v'] for c in comps)
    for c in comps:
        c['qt'] = qtables.get(c['tq'])
        if c['qt'] is None:
            raise ImageError('JPEG references a missing quantization table')
    scan_comps = []
    for cs, td, ta in scan:
        c = by_id.get(cs)
        if c is None:
            raise ImageError('JPEG scan references an unknown component')
        c['dc'] = huffs.get((0, td))
        c['ac'] = huffs.get((1, ta))
        if c['dc'] is None or c['ac'] is None:
            raise ImageError('JPEG scan references a missing Huffman table')
        scan_comps.append(c)
    interleaved = len(scan_comps) > 1
    if interleaved:
        mcu_cols = -(-width // (8 * max_h))
        mcu_rows = -(-height // (8 * max_v))
        for c in scan_comps:
            c['pw'] = mcu_cols * c['h'] * 8
            c['ph'] = mcu_rows * c['v'] * 8
    else:
        c = scan_comps[0]
        cw = -(-width * c['h'] // max_h)
        chh = -(-height * c['v'] // max_v)
        c['pw'] = -(-cw // 8) * 8
        c['ph'] = -(-chh // 8) * 8
        c['bw'] = c['pw'] // 8
        c['bh'] = c['ph'] // 8
    for c in scan_comps:
        c['plane'] = bytearray(c['pw'] * c['ph'])
    seg_idx = 0
    reader = _BitReader(segments[0] if segments else b'')
    preds = [0] * len(scan_comps)
    total_mcus = 0
    if interleaved:
        for my in range(mcu_rows):
            for mx in range(mcu_cols):
                if restart_interval and total_mcus and total_mcus % restart_interval == 0:
                    seg_idx += 1
                    reader = _BitReader(segments[seg_idx] if seg_idx < len(segments) else b'')
                    preds = [0] * len(scan_comps)
                total_mcus += 1
                for ci, c in enumerate(scan_comps):
                    pred = preds[ci]
                    for by in range(c['v']):
                        for bx in range(c['h']):
                            pred, coefs = _decode_block(reader, c, pred)
                            _idct_store(coefs, c['plane'], c['pw'], (mx * c['h'] + bx) * 8, (my * c['v'] + by) * 8)
                    preds[ci] = pred
    else:
        c = scan_comps[0]
        for by in range(c['bh']):
            for bx in range(c['bw']):
                if restart_interval and total_mcus and total_mcus % restart_interval == 0:
                    seg_idx += 1
                    reader = _BitReader(segments[seg_idx] if seg_idx < len(segments) else b'')
                    preds = [0]
                total_mcus += 1
                pred, coefs = _decode_block(reader, c, preds[0])
                preds[0] = pred
                _idct_store(coefs, c['plane'], c['pw'], bx * 8, by * 8)

    def upsample(c):
        cw = min(c['pw'], -(-width * c['h'] // max_h))
        chh = min(c['ph'], -(-height * c['v'] // max_v))
        pw = c['pw']
        plane = c['plane']
        hs, vs = c['h'], c['v']
        out = bytearray(width * height)
        if hs == max_h and vs == max_v:
            for y in range(height):
                o = y * width
                out[o:o + width] = plane[y * pw:y * pw + width]
            return out
        xs0 = [0] * width
        xs1 = [0] * width
        xw = [0] * width
        for x in range(width):
            fx = (x + 0.5) * hs / max_h - 0.5
            if fx <= 0:
                xs0[x] = xs1[x] = 0
            elif int(fx) >= cw - 1:
                xs0[x] = xs1[x] = cw - 1
            else:
                x0 = int(fx)
                xs0[x] = x0
                xs1[x] = x0 + 1
                xw[x] = int((fx - x0) * 256)
        for y in range(height):
            fy = (y + 0.5) * vs / max_v - 0.5
            if fy <= 0:
                y0 = y1 = 0
                wy = 0
            elif int(fy) >= chh - 1:
                y0 = y1 = chh - 1
                wy = 0
            else:
                y0 = int(fy)
                y1 = y0 + 1
                wy = int((fy - y0) * 256)
            r0 = y0 * pw
            r1 = y1 * pw
            o = y * width
            for x in range(width):
                a = xs0[x]
                b = xs1[x]
                wx = xw[x]
                top = plane[r0 + a] * (256 - wx) + plane[r0 + b] * wx
                bot = plane[r1 + a] * (256 - wx) + plane[r1 + b] * wx
                out[o + x] = (top * (256 - wy) + bot * wy) >> 16
        return out

    planes = [upsample(c) for c in scan_comps]
    ids = [c['id'] for c in scan_comps]
    rgb = bytearray(width * height * 3)
    npix = width * height
    if len(planes) == 1:
        yp = planes[0]
        for i in range(npix):
            g = yp[i]
            rgb[3 * i] = g
            rgb[3 * i + 1] = g
            rgb[3 * i + 2] = g
    elif len(planes) == 3:
        if ids == [82, 71, 66]:
            rp, gp, bp = planes
            for i in range(npix):
                rgb[3 * i] = rp[i]
                rgb[3 * i + 1] = gp[i]
                rgb[3 * i + 2] = bp[i]
        else:
            if set(ids) == {1, 2, 3}:
                yp = planes[ids.index(1)]
                cbp = planes[ids.index(2)]
                crp = planes[ids.index(3)]
            else:
                yp, cbp, crp = planes
            for i in range(npix):
                yv = yp[i]
                cb = cbp[i] - 128
                cr = crp[i] - 128
                rgb[3 * i] = _clamp8(yv + 1.402 * cr + 0.5)
                rgb[3 * i + 1] = _clamp8(yv - 0.344136 * cb - 0.714136 * cr + 0.5)
                rgb[3 * i + 2] = _clamp8(yv + 1.772 * cb + 0.5)
    else:
        raise ImageError('unsupported JPEG component count %d' % len(planes))
    return width, height, rgb
