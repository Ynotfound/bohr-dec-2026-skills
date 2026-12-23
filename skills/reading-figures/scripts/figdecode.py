"""Image decoding and RGB PNG writing for the reading-figures skill.

One RGB representation is used for every input image. Built-in pure standard
library decoders cover PNG (gray, RGB, palette, gray+alpha, RGBA; 1-16 bit;
plain or Adam7), BMP (1/4/8/24/32-bit uncompressed), PNM/PPM (P2/P3/P5/P6) and
baseline sequential JPEG (SOF0/SOF1, grayscale or YCbCr). When Pillow happens
to be importable it is tried first for speed and wider coverage; the built-in
decoders remain the offline fallback. Unreadable input raises FigError with a
readable diagnostic instead of a traceback.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

from figio import FigError

PNG_SIG = b"\x89PNG\r\n\x1a\n"
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
_JPEG_ZIGZAG = (
    0, 1, 8, 16, 9, 2, 3, 10,
    17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34,
    27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36,
    29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46,
    53, 60, 61, 54, 47, 55, 62, 63,
)


def make_image(width, height, rows, source, fmt, note=None):
    """Bundle RGB rows (bytes of length 3*width) with basic metadata."""
    return {"width": int(width), "height": int(height), "rows": rows, "source": source,
            "format": fmt, "note": note}


def rgb_at(img, x, y):
    row = img["rows"][y]
    i = x * 3
    return row[i], row[i + 1], row[i + 2]


def luma(r, g, b):
    return (299 * r + 587 * g + 114 * b) // 1000


def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _unfilter(raw, offset, width, height, bits_per_pixel):
    stride = (width * bits_per_pixel + 7) // 8
    bpp = max(1, bits_per_pixel // 8)
    lines = []
    prev = bytearray(stride)
    pos = offset
    for _ in range(height):
        if pos + 1 + stride > len(raw):
            raise FigError("png: image data is truncated")
        ft = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += stride + 1
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                c = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(a, prev[i], c)) & 0xFF
        elif ft != 0:
            raise FigError(f"png: unknown scanline filter {ft}")
        lines.append(line)
        prev = line
    return lines, pos


def _row_samples(line, count, channels, depth, scale=True):
    total = count * channels
    if depth == 8:
        return list(line[:total])
    if depth == 16:
        return [line[i * 2] for i in range(total)]
    per_byte = 8 // depth
    mask = (1 << depth) - 1
    mul = (255 // mask) if scale else 1
    out = []
    for byte in line:
        for k in range(per_byte):
            if len(out) >= total:
                return out
            shift = 8 - depth * (k + 1)
            out.append(((byte >> shift) & mask) * mul)
    return out


def decode_png(data, name="image"):
    """Decode a PNG file (any standard color type, 1-16 bit, plain or Adam7)."""
    if not data.startswith(PNG_SIG):
        raise FigError(f"{name}: not a PNG file (bad signature)")
    pos = 8
    ihdr = None
    plte = None
    trns = None
    idat = []
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        pos += 8
        if pos + length + 4 > len(data):
            raise FigError(f"{name}: truncated PNG chunk")
        chunk = data[pos:pos + length]
        crc = struct.unpack(">I", data[pos + length:pos + length + 4])[0]
        if zlib.crc32(ctype + chunk) & 0xFFFFFFFF != crc:
            raise FigError(f"{name}: CRC mismatch in PNG chunk {ctype.decode('latin1', 'replace')}")
        pos += length + 4
        if ctype == b"IHDR":
            if length != 13:
                raise FigError(f"{name}: malformed IHDR header")
            ihdr = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"PLTE":
            plte = chunk
        elif ctype == b"tRNS":
            trns = chunk
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise FigError(f"{name}: missing IHDR header")
    w, h, depth, color_type, comp, filt, interlace = ihdr
    if w <= 0 or h <= 0 or w * h > 40000000:
        raise FigError(f"{name}: invalid or oversized PNG dimensions {w}x{h}")
    if depth not in (1, 2, 4, 8, 16):
        raise FigError(f"{name}: unsupported PNG bit depth {depth}")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise FigError(f"{name}: unsupported PNG color type {color_type}")
    if comp != 0 or filt != 0 or interlace not in (0, 1):
        raise FigError(f"{name}: unsupported PNG header flags")
    if color_type == 3 and (not plte or len(plte) % 3 != 0):
        raise FigError(f"{name}: palette PNG needs a valid PLTE chunk")
    if not idat:
        raise FigError(f"{name}: PNG has no IDAT data")
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise FigError(f"{name}: corrupt PNG image data ({exc})")
    bpp_bits = channels * depth
    is_index = color_type == 3
    grid = [bytearray(w * channels) for _ in range(h)]
    if interlace == 0:
        lines, _ = _unfilter(raw, 0, w, h, bpp_bits)
        for y, line in enumerate(lines):
            grid[y][:] = bytes(_row_samples(line, w, channels, depth, not is_index))
    else:
        offset = 0
        for (x0, y0, dx, dy) in _ADAM7:
            pw = (w - x0 + dx - 1) // dx
            ph = (h - y0 + dy - 1) // dy
            if pw <= 0 or ph <= 0:
                continue
            lines, offset = _unfilter(raw, offset, pw, ph, bpp_bits)
            for py, line in enumerate(lines):
                samples = _row_samples(line, pw, channels, depth, not is_index)
                yy = y0 + py * dy
                for px in range(pw):
                    xx = x0 + px * dx
                    grid[yy][xx * channels:(xx + 1) * channels] = bytes(samples[px * channels:(px + 1) * channels])
    pal = []
    if plte:
        pal = [(plte[i], plte[i + 1], plte[i + 2]) for i in range(0, len(plte) - 2, 3)]
    rows = []
    for y in range(h):
        g = grid[y]
        if color_type == 0:
            trans8 = -1
            if trns and len(trns) >= 2:
                tv = struct.unpack(">H", trns[:2])[0]
                if depth == 16:
                    trans8 = tv >> 8
                elif depth == 8:
                    trans8 = tv & 0xFF
                else:
                    trans8 = (tv & ((1 << depth) - 1)) * (255 // ((1 << depth) - 1))
            out = bytearray(w * 3)
            for x in range(w):
                v = g[x]
                if trans8 >= 0 and v == trans8:
                    v = 255
                out[x * 3] = out[x * 3 + 1] = out[x * 3 + 2] = v
        elif color_type == 2:
            out = bytearray(g[:w * 3])
            if trns and len(trns) >= 6:
                tw = []
                for i in (0, 2, 4):
                    tv = struct.unpack(">H", trns[i:i + 2])[0]
                    tw.append(tv >> 8 if depth == 16 else tv & 0xFF)
                for x in range(w):
                    if [g[x * 3], g[x * 3 + 1], g[x * 3 + 2]] == tw:
                        out[x * 3:x * 3 + 3] = b"\xff\xff\xff"
        elif color_type == 3:
            out = bytearray(w * 3)
            for x in range(w):
                idx = g[x]
                if idx < len(pal):
                    r, gg, b = pal[idx]
                    a = trns[idx] if trns and idx < len(trns) else 255
                    if a < 255:
                        r = (r * a + 255 * (255 - a)) // 255
                        gg = (gg * a + 255 * (255 - a)) // 255
                        b = (b * a + 255 * (255 - a)) // 255
                    out[x * 3], out[x * 3 + 1], out[x * 3 + 2] = r, gg, b
                else:
                    out[x * 3] = out[x * 3 + 1] = out[x * 3 + 2] = 255
        elif color_type == 4:
            out = bytearray(w * 3)
            for x in range(w):
                v = g[x * 2]
                a = g[x * 2 + 1]
                c = (v * a + 255 * (255 - a)) // 255
                out[x * 3] = out[x * 3 + 1] = out[x * 3 + 2] = c
        else:
            out = bytearray(w * 3)
            for x in range(w):
                r, gg, b, a = g[x * 4], g[x * 4 + 1], g[x * 4 + 2], g[x * 4 + 3]
                if a < 255:
                    r = (r * a + 255 * (255 - a)) // 255
                    gg = (gg * a + 255 * (255 - a)) // 255
                    b = (b * a + 255 * (255 - a)) // 255
                out[x * 3], out[x * 3 + 1], out[x * 3 + 2] = r, gg, b
        rows.append(bytes(out))
    return make_image(w, h, rows, name, "png")

def _le16(b, o):
    return b[o] | (b[o + 1] << 8)


def _le32(b, o):
    return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)


def decode_bmp(data, name="image"):
    """Decode uncompressed 1/4/8/24/32-bit Windows BMP files."""
    if len(data) < 26 or data[:2] != b"BM":
        raise FigError(f"{name}: not a BMP file (bad signature)")
    pixel_off = _le32(data, 10)
    dib = _le32(data, 14)
    if dib == 12:
        w = _le16(data, 18)
        h = _le16(data, 20)
        planes, bpp = _le16(data, 22), _le16(data, 24)
        comp, used, pal_entry, pal_off = 0, 0, 3, 26
    elif dib >= 40 and len(data) >= 14 + 40:
        w = struct.unpack("<i", data[18:22])[0]
        h = struct.unpack("<i", data[22:26])[0]
        planes = _le16(data, 26)
        bpp = _le16(data, 28)
        comp = _le32(data, 30)
        used = _le32(data, 46)
        pal_entry, pal_off = 4, 14 + dib
    else:
        raise FigError(f"{name}: unsupported BMP header size {dib}")
    if planes != 1 or bpp not in (1, 4, 8, 24, 32):
        raise FigError(f"{name}: unsupported BMP layout (bpp={bpp})")
    if comp == 3 and bpp == 32:
        comp = 0
    if comp != 0:
        raise FigError(f"{name}: compressed BMP (biCompression={comp}) is not supported; re-save as 24-bit BMP or PNG")
    top_down = h < 0
    h = abs(h)
    if w <= 0 or h <= 0 or w * h > 40000000:
        raise FigError(f"{name}: invalid BMP dimensions {w}x{h}")
    palette = []
    if bpp <= 8:
        count = used if used else (1 << bpp)
        p = pal_off
        for _ in range(count):
            if p + pal_entry > len(data):
                break
            palette.append((data[p + 2], data[p + 1], data[p]))
            p += pal_entry
    stride = ((w * bpp + 31) // 32) * 4
    rows = []
    for y in range(h):
        sy = y if top_down else h - 1 - y
        start = pixel_off + sy * stride
        if start + stride > len(data):
            raise FigError(f"{name}: BMP pixel data is truncated")
        line = data[start:start + stride]
        out = bytearray(w * 3)
        if bpp == 24:
            for x in range(w):
                out[x * 3], out[x * 3 + 1], out[x * 3 + 2] = line[x * 3 + 2], line[x * 3 + 1], line[x * 3]
        elif bpp == 32:
            for x in range(w):
                out[x * 3], out[x * 3 + 1], out[x * 3 + 2] = line[x * 4 + 2], line[x * 4 + 1], line[x * 4]
        else:
            mask = (1 << bpp) - 1
            per_byte = 8 // bpp
            for x in range(w):
                byte = line[x // per_byte]
                idx = (byte >> (8 - bpp * (x % per_byte + 1))) & mask
                if idx < len(palette):
                    r, g, b = palette[idx]
                else:
                    r = g = b = 255
                out[x * 3], out[x * 3 + 1], out[x * 3 + 2] = r, g, b
        rows.append(bytes(out))
    return make_image(w, h, rows, name, "bmp")


def _pnm_tokens(data):
    out = []
    i = 0
    n = len(data)
    while i < n:
        c = data[i:i + 1]
        if c in b" \t\r\n":
            i += 1
        elif c == b"#":
            while i < n and data[i:i + 1] not in b"\r\n":
                i += 1
        else:
            j = i
            while j < n and data[j:j + 1] not in b" \t\r\n#":
                j += 1
            out.append((data[i:j], j))
            i = j
    return out


def decode_pnm(data, name="image"):
    """Decode binary/ASCII PGM and PPM files (P2, P3, P5, P6)."""
    if len(data) < 2 or data[0:1] != b"P" or data[1:2] not in b"2356":
        raise FigError(f"{name}: not a PNM/PPM file (bad magic)")
    magic = data[1:2]
    toks = _pnm_tokens(data)
    if len(toks) < 4:
        raise FigError(f"{name}: truncated PNM header")
    try:
        w, h, maxv = int(toks[1][0]), int(toks[2][0]), int(toks[3][0])
    except ValueError:
        raise FigError(f"{name}: malformed PNM header")
    if w <= 0 or h <= 0 or maxv <= 0 or w * h > 40000000:
        raise FigError(f"{name}: invalid PNM dimensions or maxval")
    if magic in b"25":
        raw = data[toks[3][1] + 1:] if magic == b"5" else None
        rows = []
        if raw is None:
            try:
                vals = [int(tk) for tk, _ in toks[4:4 + w * h]]
            except ValueError:
                raise FigError(f"{name}: non-numeric PGM sample value")
            if len(vals) < w * h:
                raise FigError(f"{name}: truncated PGM raster")
            for y in range(h):
                out = bytearray(w * 3)
                for x in range(w):
                    v = min(255, vals[y * w + x] * 255 // maxv)
                    out[x * 3] = out[x * 3 + 1] = out[x * 3 + 2] = v
                rows.append(bytes(out))
        else:
            step = 2 if maxv > 255 else 1
            if len(raw) < w * h * step:
                raise FigError(f"{name}: truncated PGM raster")
            for y in range(h):
                out = bytearray(w * 3)
                for x in range(w):
                    o = (y * w + x) * step
                    v = (raw[o] << 8 | raw[o + 1]) if step == 2 else raw[o]
                    v = min(255, v * 255 // maxv)
                    out[x * 3] = out[x * 3 + 1] = out[x * 3 + 2] = v
                rows.append(bytes(out))
        return make_image(w, h, rows, name, "pnm")
    rows = []
    try:
        vals = [int(tk) for tk, _ in toks[4:4 + w * h * 3]]
    except ValueError:
        raise FigError(f"{name}: non-numeric PPM sample value")
    if len(vals) < w * h * 3:
        raise FigError(f"{name}: truncated PPM raster")
    for y in range(h):
        out = bytearray(w * 3)
        for x in range(w):
            for c in range(3):
                out[x * 3 + c] = min(255, vals[(y * w + x) * 3 + c] * 255 // maxv)
        rows.append(bytes(out))
    return make_image(w, h, rows, name, "pnm")


def decode_ppm_bin(data, name="image"):
    """Decode binary P6 PPM specifically (the format written by tools)."""
    if data[:2] != b"P6":
        raise FigError(f"{name}: not a binary PPM (P6)")
    toks = _pnm_tokens(data)
    if len(toks) < 4:
        raise FigError(f"{name}: truncated PPM header")
    w, h, maxv = int(toks[1][0]), int(toks[2][0]), int(toks[3][0])
    raw = data[toks[3][1] + 1:]
    step = 2 if maxv > 255 else 1
    if len(raw) < w * h * 3 * step:
        raise FigError(f"{name}: truncated PPM raster")
    rows = []
    for y in range(h):
        out = bytearray(w * 3)
        base = y * w * 3 * step
        if step == 1 and maxv == 255:
            out[:] = raw[base:base + w * 3]
        else:
            for i in range(w * 3):
                o = base + i * step
                v = (raw[o] << 8 | raw[o + 1]) if step == 2 else raw[o]
                out[i] = min(255, v * 255 // maxv)
        rows.append(bytes(out))
    return make_image(w, h, rows, name, "ppm")


def _png_chunk(ctype, payload):
    return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF)


def write_rgb_png(path, width, height, rows):
    """Write RGB rows (bytes of 3*width each) as an 8-bit truecolor PNG."""
    raw = bytearray()
    for line in rows:
        raw.append(0)
        raw.extend(line)
    ihdr = struct.pack(">IIBBBBB", int(width), int(height), 8, 2, 0, 0, 0)
    blob = PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _png_chunk(b"IEND", b"")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)
    return p

def _build_huff(counts, vals):
    table = {}
    code = 0
    k = 0
    for length in range(1, 17):
        for _ in range(counts[length - 1]):
            if k < len(vals):
                table[(length, code)] = vals[k]
            k += 1
            code += 1
        code <<= 1
    return table


class _BitReader:
    """MSB-first bit reader over one already unstuffed entropy segment."""

    __slots__ = ("buf", "pos", "bitbuf", "bitcnt", "n")

    def __init__(self, buf):
        self.buf = buf
        self.pos = 0
        self.bitbuf = 0
        self.bitcnt = 0
        self.n = len(buf)

    def get(self, k):
        if k == 0:
            return 0
        bb = self.bitbuf
        bc = self.bitcnt
        pos = self.pos
        buf = self.buf
        n = self.n
        while bc < k:
            if pos >= n:
                raise FigError("jpeg: entropy data is truncated")
            bb = (bb << 8) | buf[pos]
            pos += 1
            bc += 8
        bc -= k
        self.pos = pos
        self.bitbuf = bb & ((1 << bc) - 1) if bc else 0
        self.bitcnt = bc
        return (bb >> bc) & ((1 << k) - 1)

    def huff(self, table):
        bb = self.bitbuf
        bc = self.bitcnt
        pos = self.pos
        buf = self.buf
        n = self.n
        code = 0
        for length in range(1, 17):
            if bc == 0:
                if pos >= n:
                    raise FigError("jpeg: entropy data is truncated")
                bb = buf[pos]
                pos += 1
                bc = 8
            bc -= 1
            code = (code << 1) | ((bb >> bc) & 1)
            sym = table.get((length, code))
            if sym is not None:
                self.pos = pos
                self.bitbuf = bb & ((1 << bc) - 1) if bc else 0
                self.bitcnt = bc
                return sym
        raise FigError("jpeg: invalid Huffman code in entropy data")


def _extend(v, t):
    if t == 0:
        return 0
    if v < (1 << (t - 1)):
        return v - (1 << t) + 1
    return v


def _make_basis():
    out = []
    for u in range(8):
        cu = math.sqrt(0.5) if u == 0 else 1.0
        out.append([cu * math.cos((2 * x + 1) * u * math.pi / 16.0) * 0.5 for x in range(8)])
    return out


_IDCT_BASIS = _make_basis()
_IDCT_HALF = _IDCT_BASIS[0][0]


def _jpeg_block(br, c, plane, ox, oy, stride):
    """Decode one 8x8 block (Huffman + dequant + IDCT) into a component plane."""
    dq = c["dq"]
    t = br.huff(c["dc"])
    diff = _extend(br.get(t), t) if t else 0
    pred = c["pred"] + diff
    c["pred"] = pred
    coef = [0.0] * 64
    coef[0] = pred * dq[0]
    k = 1
    ac = c["ac"]
    nonzero = pred != 0
    while k < 64:
        rs = br.huff(ac)
        r = rs >> 4
        s = rs & 15
        if s == 0:
            if r != 15:
                break
            k += 16
            continue
        k += r
        if k > 63:
            break
        val = _extend(br.get(s), s) * dq[k]
        if val:
            coef[_JPEG_ZIGZAG[k]] = val
            nonzero = True
        k += 1
    if not nonzero or not any(coef[1:]):
        iv = int(round(coef[0] / 8.0)) + 128
        iv = 0 if iv < 0 else (255 if iv > 255 else iv)
        for y in range(8):
            base = (oy + y) * stride + ox
            for x in range(8):
                plane[base + x] = iv
        return
    basis = _IDCT_BASIS
    tmp = [0.0] * 64
    for u in range(8):
        c0, c1, c2, c3 = coef[u], coef[u + 8], coef[u + 16], coef[u + 24]
        c4, c5, c6, c7 = coef[u + 32], coef[u + 40], coef[u + 48], coef[u + 56]
        if not (c1 or c2 or c3 or c4 or c5 or c6 or c7):
            v = c0 * _IDCT_HALF
            for y in range(8):
                tmp[y * 8 + u] = v
            continue
        for y in range(8):
            tmp[y * 8 + u] = (basis[0][y] * c0 + basis[1][y] * c1 + basis[2][y] * c2 + basis[3][y] * c3
                              + basis[4][y] * c4 + basis[5][y] * c5 + basis[6][y] * c6 + basis[7][y] * c7)
    for y in range(8):
        base = y * 8
        r0, r1, r2, r3 = tmp[base], tmp[base + 1], tmp[base + 2], tmp[base + 3]
        r4, r5, r6, r7 = tmp[base + 4], tmp[base + 5], tmp[base + 6], tmp[base + 7]
        row = (oy + y) * stride + ox
        if not (r1 or r2 or r3 or r4 or r5 or r6 or r7):
            iv = int(r0 * _IDCT_HALF + 128.5)
            iv = 0 if iv < 0 else (255 if iv > 255 else iv)
            for x in range(8):
                plane[row + x] = iv
            continue
        for x in range(8):
            s = (basis[0][x] * r0 + basis[1][x] * r1 + basis[2][x] * r2 + basis[3][x] * r3
                 + basis[4][x] * r4 + basis[5][x] * r5 + basis[6][x] * r6 + basis[7][x] * r7)
            iv = int(s + 128.5)
            plane[row + x] = 0 if iv < 0 else (255 if iv > 255 else iv)


def _split_entropy(data, pos):
    """Split a JPEG entropy-coded segment at restart markers, removing stuffing."""
    segs = []
    cur = bytearray()
    i = pos
    n = len(data)
    while i < n:
        b = data[i]
        if b != 0xFF:
            cur.append(b)
            i += 1
            continue
        j = i + 1
        while j < n and data[j] == 0xFF:
            j += 1
        if j >= n:
            break
        nxt = data[j]
        if nxt == 0x00:
            cur.append(0xFF)
            i = j + 1
        elif 0xD0 <= nxt <= 0xD7:
            segs.append(bytes(cur))
            cur = bytearray()
            i = j + 1
        else:
            break
    segs.append(bytes(cur))
    return segs

def _upsample_plane(plane, stride, cw, ch, fh, fv, ow, oh):
    """Upsample one component plane to output size (ow x oh).

    Uses libjpeg-style triangle ('fancy') interpolation for 2x factors and
    nearest-neighbour sampling for other integer factors. Returns a flat
    list of ow*oh samples.
    """
    rows = []
    if fv == 2:
        for y in range(oh):
            iy = y >> 1
            ny = iy - 1 if (y & 1) == 0 else iy + 1
            if ny < 0:
                ny = 0
            elif ny >= ch:
                ny = ch - 1
            a = iy * stride
            b = ny * stride
            rows.append([plane[a + x] * 3 + plane[b + x] for x in range(cw)])
    elif fv == 1:
        for y in range(oh):
            a = (y if y < ch else ch - 1) * stride
            rows.append([plane[a + x] * 4 for x in range(cw)])
    else:
        for y in range(oh):
            iy = y // fv
            if iy >= ch:
                iy = ch - 1
            a = iy * stride
            rows.append([plane[a + x] * 4 for x in range(cw)])
    out = []
    if fh == 2:
        n = cw
        for colsum in rows:
            if n == 1:
                out.extend([(colsum[0] * 4 + 8) >> 4] * ow)
                continue
            line = [0] * (2 * n)
            line[0] = (colsum[0] * 4 + 8) >> 4
            line[1] = (colsum[0] * 3 + colsum[1] + 7) >> 4
            for i in range(1, n - 1):
                cur = colsum[i] * 3
                line[2 * i] = (cur + colsum[i - 1] + 8) >> 4
                line[2 * i + 1] = (cur + colsum[i + 1] + 7) >> 4
            line[2 * n - 2] = (colsum[n - 1] * 3 + colsum[n - 2] + 8) >> 4
            line[2 * n - 1] = (colsum[n - 1] * 4 + 7) >> 4
            out.extend(line[:ow])
        return out
    if fh == 1:
        for colsum in rows:
            out.extend([(colsum[x] * 4 + 8) >> 4 for x in range(ow)])
        return out
    for colsum in rows:
        out.extend([(colsum[x // fh if x // fh < cw else cw - 1] * 4 + 8) >> 4 for x in range(ow)])
    return out


def _jpeg_color(scan, width, height, hmax, vmax, name):
    planes = []
    for c in scan:
        cw = c["stride"]
        ch = len(c["plane"]) // cw if cw else 0
        fh = max(1, hmax // c["h"])
        fv = max(1, vmax // c["v"])
        planes.append(_upsample_plane(c["plane"], cw, cw, ch, fh, fv, width, height))
    if len(scan) == 1:
        yp = planes[0]
        rows = []
        for y in range(height):
            base = y * width
            out = bytearray(width * 3)
            for x in range(width):
                v = yp[base + x]
                out[x * 3] = out[x * 3 + 1] = out[x * 3 + 2] = v
            rows.append(bytes(out))
        return make_image(width, height, rows, name, "jpeg")
    if len(scan) == 3:
        yp, cp, rp = planes
        rows = []
        for y in range(height):
            base = y * width
            out = bytearray(width * 3)
            for x in range(width):
                yy = yp[base + x]
                cbv = cp[base + x] - 128
                crv = rp[base + x] - 128
                r = yy + ((91881 * crv) >> 16)
                g = yy - ((22554 * cbv + 46802 * crv) >> 16)
                b = yy + ((116130 * cbv) >> 16)
                out[x * 3] = 0 if r < 0 else (255 if r > 255 else r)
                out[x * 3 + 1] = 0 if g < 0 else (255 if g > 255 else g)
                out[x * 3 + 2] = 0 if b < 0 else (255 if b > 255 else b)
            rows.append(bytes(out))
        return make_image(width, height, rows, name, "jpeg")
    raise FigError(f"{name}: JPEG with {len(scan)} scan components is not supported (grayscale or YCbCr expected)")


def _decode_scan(data, pos, frame, scomps, qt, hts, restart_interval, name):
    if frame is None:
        raise FigError(f"{name}: JPEG scan appears before the frame header")
    if frame["prec"] != 8:
        raise FigError(f"{name}: only 8-bit JPEG precision is supported (got {frame['prec']})")
    width, height = frame["width"], frame["height"]
    if width <= 0 or height <= 0 or width * height > 40000000:
        raise FigError(f"{name}: invalid or oversized JPEG dimensions {width}x{height}")
    hmax = max(c["h"] for c in frame["comps"])
    vmax = max(c["v"] for c in frame["comps"])
    if hmax < 1 or vmax < 1 or hmax > 4 or vmax > 4:
        raise FigError(f"{name}: invalid JPEG sampling factors")
    mcus_x = (width + hmax * 8 - 1) // (hmax * 8)
    mcus_y = (height + vmax * 8 - 1) // (vmax * 8)
    by_id = {c["id"]: c for c in frame["comps"]}
    scan = []
    for sc in scomps:
        comp = by_id.get(sc["id"])
        if comp is None:
            raise FigError(f"{name}: JPEG scan references an unknown component")
        if comp["h"] < 1 or comp["v"] < 1:
            raise FigError(f"{name}: invalid JPEG component sampling")
        c = {"h": comp["h"], "v": comp["v"], "td": sc["td"], "ta": sc["ta"], "pred": 0}
        c["dc"] = hts.get((0, c["td"]))
        c["ac"] = hts.get((1, c["ta"]))
        c["dq"] = qt.get(comp["tq"])
        if c["dc"] is None or c["ac"] is None or c["dq"] is None:
            raise FigError(f"{name}: JPEG scan is missing a Huffman or quantization table")
        c["stride"] = mcus_x * c["h"] * 8
        c["plane"] = [0] * (c["stride"] * mcus_y * c["v"] * 8)
        scan.append(c)
    segs = _split_entropy(data, pos)
    seg_i = 0
    br = _BitReader(segs[0])
    mcu = 0
    for my in range(mcus_y):
        for mx in range(mcus_x):
            if restart_interval and mcu and mcu % restart_interval == 0:
                seg_i += 1
                br = _BitReader(segs[seg_i] if seg_i < len(segs) else b"")
                for c in scan:
                    c["pred"] = 0
            for c in scan:
                for by in range(c["v"]):
                    for bx in range(c["h"]):
                        _jpeg_block(br, c, c["plane"], (mx * c["h"] + bx) * 8, (my * c["v"] + by) * 8, c["stride"])
            mcu += 1
    return _jpeg_color(scan, width, height, hmax, vmax, name)


def decode_jpeg(data, name="image"):
    """Decode a baseline sequential 8-bit JPEG (SOF0/SOF1, gray or YCbCr)."""
    if data[:2] != b"\xff\xd8":
        raise FigError(f"{name}: not a JPEG file (missing SOI marker)")
    pos = 2
    qt = {}
    hts = {}
    frame = None
    restart_interval = 0
    n = len(data)
    while pos + 1 < n:
        if data[pos] != 0xFF:
            raise FigError(f"{name}: malformed JPEG marker stream at byte {pos}")
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        pos += 1
        if marker == 0xD9:
            break
        if marker == 0xD8 or marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > n:
            raise FigError(f"{name}: truncated JPEG segment header")
        seglen = (data[pos] << 8) | data[pos + 1]
        if seglen < 2 or pos + seglen > n:
            raise FigError(f"{name}: malformed JPEG segment length")
        seg = data[pos + 2:pos + seglen]
        pos += seglen
        if marker == 0xDB:
            i = 0
            while i < len(seg):
                pq, tq = seg[i] >> 4, seg[i] & 15
                i += 1
                if pq == 0:
                    if i + 64 > len(seg):
                        raise FigError(f"{name}: truncated JPEG quantization table")
                    qt[tq] = list(seg[i:i + 64])
                    i += 64
                else:
                    if i + 128 > len(seg):
                        raise FigError(f"{name}: truncated JPEG quantization table")
                    qt[tq] = [(seg[i + 2 * k] << 8) | seg[i + 2 * k + 1] for k in range(64)]
                    i += 128
        elif marker == 0xC4:
            i = 0
            while i < len(seg):
                tc, th = seg[i] >> 4, seg[i] & 15
                i += 1
                if i + 16 > len(seg):
                    raise FigError(f"{name}: truncated JPEG Huffman table")
                counts = list(seg[i:i + 16])
                i += 16
                total = sum(counts)
                if i + total > len(seg):
                    raise FigError(f"{name}: truncated JPEG Huffman table")
                vals = list(seg[i:i + total])
                i += total
                hts[(tc, th)] = _build_huff(counts, vals)
        elif marker == 0xDD:
            if len(seg) >= 2:
                restart_interval = (seg[0] << 8) | seg[1]
        elif marker in (0xC0, 0xC1):
            if len(seg) < 6:
                raise FigError(f"{name}: truncated JPEG frame header")
            prec = seg[0]
            height = (seg[1] << 8) | seg[2]
            width = (seg[3] << 8) | seg[4]
            nc = seg[5]
            if nc < 1 or len(seg) < 6 + 3 * nc:
                raise FigError(f"{name}: malformed JPEG frame header")
            comps = []
            for k in range(nc):
                o = 6 + 3 * k
                comps.append({"id": seg[o], "h": seg[o + 1] >> 4, "v": seg[o + 1] & 15, "tq": seg[o + 2]})
            frame = {"prec": prec, "width": width, "height": height, "comps": comps}
        elif marker in (0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            raise FigError(f"{name}: progressive, arithmetic or lossless JPEG is not supported by the built-in decoder; re-save as baseline JPEG or PNG")
        elif marker == 0xDA:
            if len(seg) < 1:
                raise FigError(f"{name}: truncated JPEG scan header")
            ns = seg[0]
            if ns < 1 or len(seg) < 1 + 2 * ns + 3:
                raise FigError(f"{name}: malformed JPEG scan header")
            scomps = []
            for k in range(ns):
                cs = seg[1 + 2 * k]
                tdta = seg[2 + 2 * k]
                scomps.append({"id": cs, "td": tdta >> 4, "ta": tdta & 15})
            return _decode_scan(data, pos, frame, scomps, qt, hts, restart_interval, name)
    if frame is None:
        raise FigError(f"{name}: JPEG contains no frame header")
    raise FigError(f"{name}: JPEG contains no scan data")


def decode_image(path, prefer_pillow=True):
    """Decode any supported image file into the RGB row representation.

    Pillow is used when importable (fast, wide format coverage); the pure
    standard library decoders above stay as the offline fallback. Every
    failure is reported as FigError with an actionable message.
    """
    p = Path(path)
    if not p.exists():
        raise FigError(f"{p.name}: image file not found")
    if p.is_dir():
        raise FigError(f"{p.name}: expected an image file, got a directory")
    data = p.read_bytes()
    name = p.name
    if not data:
        raise FigError(f"{name}: image file is empty")
    if prefer_pillow:
        try:
            from PIL import Image as _PILImage  # type: ignore
        except Exception:
            _PILImage = None
        if _PILImage is not None:
            try:
                with _PILImage.open(str(p)) as im:
                    mode = im.mode
                    if mode in ("1", "L", "LA", "P", "PA", "RGB", "RGBA", "CMYK", "YCbCr"):
                        im.load()
                        fmt = (im.format or "").lower() or "pillow"
                        if mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in im.info):
                            rgba = im.convert("RGBA")
                            bg = _PILImage.new("RGBA", rgba.size, (255, 255, 255, 255))
                            rgb = _PILImage.alpha_composite(bg, rgba).convert("RGB")
                        else:
                            rgb = im.convert("RGB")
                        w, h = rgb.size
                        raw = rgb.tobytes()
                        rows = [raw[y * w * 3:(y + 1) * w * 3] for y in range(h)]
                        return make_image(w, h, rows, name, fmt, note="decoded with Pillow")
            except Exception:
                pass
    if data.startswith(PNG_SIG):
        return decode_png(data, name)
    if data[:2] == b"BM":
        return decode_bmp(data, name)
    if data[:2] == b"P6":
        return decode_ppm_bin(data, name)
    if data[:2] in (b"P2", b"P3", b"P5"):
        return decode_pnm(data, name)
    if data[:2] == b"\xff\xd8":
        return decode_jpeg(data, name)
    if data[:6] in (b"GIF87a", b"GIF89a"):
        raise FigError(f"{name}: GIF images are not supported by the built-in decoders; convert to PNG or install Pillow")
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        raise FigError(f"{name}: TIFF images are not supported by the built-in decoders; convert to PNG or install Pillow")
    raise FigError(f"{name}: unrecognized image format (built-in decoders support PNG, BMP, PNM/PPM and baseline JPEG)")


def image_info(img):
    return {"source": img.get("source"), "format": img.get("format"), "width": img["width"],
            "height": img["height"], "note": img.get("note")}
