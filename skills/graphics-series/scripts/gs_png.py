"""PNG preview backends: built-in stdlib rasterizer, optional Pillow, optional external SVG converters."""
import os
import shutil
import struct
import subprocess
import tempfile
import zlib

import gs_style

_BLANK = '00000/00000/00000/00000/00000/00000/00000'

_FONT_SPEC = {
    'A': '01110/10001/10001/11111/10001/10001/10001',
    'B': '11110/10001/10001/11110/10001/10001/11110',
    'C': '01110/10001/10000/10000/10000/10001/01110',
    'D': '11110/10001/10001/10001/10001/10001/11110',
    'E': '11111/10000/10000/11110/10000/10000/11111',
    'F': '11111/10000/10000/11110/10000/10000/10000',
    'G': '01110/10001/10000/10111/10001/10001/01111',
    'H': '10001/10001/10001/11111/10001/10001/10001',
    'I': '01110/00100/00100/00100/00100/00100/01110',
    'J': '00111/00010/00010/00010/00010/10010/01100',
    'K': '10001/10010/10100/11000/10100/10010/10001',
    'L': '10000/10000/10000/10000/10000/10000/11111',
    'M': '10001/11011/10101/10101/10001/10001/10001',
    'N': '10001/11001/10101/10011/10001/10001/10001',
    'O': '01110/10001/10001/10001/10001/10001/01110',
    'P': '11110/10001/10001/11110/10000/10000/10000',
    'Q': '01110/10001/10001/10001/10101/10010/01101',
    'R': '11110/10001/10001/11110/10100/10010/10001',
    'S': '01111/10000/10000/01110/00001/00001/11110',
    'T': '11111/00100/00100/00100/00100/00100/00100',
    'U': '10001/10001/10001/10001/10001/10001/01110',
    'V': '10001/10001/10001/10001/10001/01010/00100',
    'W': '10001/10001/10001/10101/10101/11011/10001',
    'X': '10001/10001/01010/00100/01010/10001/10001',
    'Y': '10001/10001/01010/00100/00100/00100/00100',
    'Z': '11111/00001/00010/00100/01000/10000/11111',
    '0': '01110/10001/10011/10101/11001/10001/01110',
    '1': '00100/01100/00100/00100/00100/00100/01110',
    '2': '01110/10001/00001/00010/00100/01000/11111',
    '3': '11111/00010/00100/00010/00001/10001/01110',
    '4': '00010/00110/01010/10010/11111/00010/00010',
    '5': '11111/10000/11110/00001/00001/10001/01110',
    '6': '00110/01000/10000/11110/10001/10001/01110',
    '7': '11111/00001/00010/00100/01000/01000/01000',
    '8': '01110/10001/10001/01110/10001/10001/01110',
    '9': '01110/10001/10001/01111/00001/00010/01100',
    ' ': _BLANK,
    '.': '00000/00000/00000/00000/00000/01100/01100',
    ',': '00000/00000/00000/00000/01100/00100/01000',
    ':': '00000/01100/01100/00000/01100/01100/00000',
    ';': '00000/01100/01100/00000/01100/00100/01000',
    '!': '00100/00100/00100/00100/00100/00000/00100',
    '?': '01110/10001/00001/00010/00100/00000/00100',
    '-': '00000/00000/00000/11111/00000/00000/00000',
    '_': '00000/00000/00000/00000/00000/00000/11111',
    '/': '00001/00010/00010/00100/01000/01000/10000',
    '(': '00010/00100/01000/01000/01000/00100/00010',
    ')': '01000/00100/00010/00010/00010/00100/01000',
    '[': '01110/01000/01000/01000/01000/01000/01110',
    ']': '01110/00010/00010/00010/00010/00010/01110',
    '+': '00000/00100/00100/11111/00100/00100/00000',
    '=': '00000/00000/11111/00000/11111/00000/00000',
    '%': '11001/11010/00010/00100/01000/01011/10011',
    '#': '01010/01010/11111/01010/11111/01010/01010',
    '&': '01100/10010/10100/01000/10101/10010/01101',
    '*': '00000/00100/10101/01110/10101/00100/00000',
    "'": '00100/00100/01000/00000/00000/00000/00000',
    '"': '01010/01010/01010/00000/00000/00000/00000',
    '@': '01110/10001/10111/10101/10111/10000/01110',
    '<': '00010/00100/01000/10000/01000/00100/00010',
    '>': '01000/00100/00010/00001/00010/00100/01000',
    '^': '00100/01110/10101/00100/00100/00100/00100',
    '~': '00000/00000/01000/10101/00010/00000/00000',
    '|': '00100/00100/00100/00100/00100/00100/00100',
    '$': '00100/01111/10100/01110/00101/11110/00100',
}

GLYPHS = {}
for _k, _v in _FONT_SPEC.items():
    GLYPHS[_k] = tuple(_v.split('/'))
GLYPH_W = 5
GLYPH_H = 7
ADVANCE = 6
DEFAULT_ROWS = ('11111', '10001', '10001', '10001', '10001', '10001', '11111')

_SUBST = {
    '\uff0c': ',', '\u3002': '.', '\uff1a': ':', '\uff1b': ';', '\uff08': '(', '\uff09': ')',
    '\u3001': ',', '\uff01': '!', '\uff1f': '?', '\u201c': '"', '\u201d': '"', '\u2018': "'",
    '\u2019': "'", '\u2014': '-', '\uff0d': '-', '\u00b7': '.', '\uff05': '%', '\uff0b': '+',
    '\uff1d': '=', '\u300a': '(', '\u300b': ')', '\u3010': '[', '\u3011': ']',
}


def glyph_for(ch):
    if ch in GLYPHS:
        return GLYPHS[ch], 'ok'
    up = ch.upper()
    if up in GLYPHS:
        return GLYPHS[up], 'ok'
    sub = _SUBST.get(ch)
    if sub is not None and sub in GLYPHS:
        return GLYPHS[sub], 'sub'
    return DEFAULT_ROWS, 'fallback'


def _has_non_ascii(text):
    return any(ord(c) > 126 for c in text)


def _iter_drawables(nodes):
    for node in nodes or []:
        t = node.get('t')
        if t == 'g':
            for k in _iter_drawables(node.get('kids')):
                yield k
        elif t == 'title':
            continue
        else:
            yield node


def _parse_color(value):
    if not isinstance(value, str) or value == 'none' or not value:
        return None
    return gs_style.hex_to_rgb(value)


def _num(attrs, key, default=0.0):
    v = attrs.get(key, default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(default)
def _sd_round_rect(px, py, x, y, w, h, r):
    hx = w / 2.0
    hy = h / 2.0
    if r > hx:
        r = hx
    if r > hy:
        r = hy
    if r < 0.0:
        r = 0.0
    qx = abs(px - (x + hx)) - hx + r
    qy = abs(py - (y + hy)) - hy + r
    ax = qx if qx > 0.0 else 0.0
    ay = qy if qy > 0.0 else 0.0
    m = qx if qx > qy else qy
    if m > 0.0:
        m = 0.0
    return (ax * ax + ay * ay) ** 0.5 + m - r


def _sd_circle(px, py, cx, cy, r):
    dx = px - cx
    dy = py - cy
    return (dx * dx + dy * dy) ** 0.5 - r


def _seg_dist(px, py, x1, y1, x2, y2):
    dx = x2 - x1
    dy = y2 - y1
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        ex = px - x1
        ey = py - y1
        return (ex * ex + ey * ey) ** 0.5
    t = ((px - x1) * dx + (py - y1) * dy) / l2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    ex = px - (x1 + t * dx)
    ey = py - (y1 + t * dy)
    return (ex * ex + ey * ey) ** 0.5


def _points_dist(px, py, pts, closed):
    n = len(pts)
    best = float('inf')
    last = n if closed else n - 1
    for i in range(last):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        d = _seg_dist(px, py, x1, y1, x2, y2)
        if d < best:
            best = d
    return best


def _inside_poly(px, py, pts):
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > py) != (yj > py):
            xc = xi + (py - yi) * (xj - xi) / (yj - yi)
            if px < xc:
                inside = not inside
        j = i
    return inside


def _poly_sdf(px, py, pts, closed):
    d = _points_dist(px, py, pts, closed)
    if closed and _inside_poly(px, py, pts):
        return -d
    return d


def _parse_points(text):
    pts = []
    if not text:
        return pts
    raw = str(text).replace(',', ' ').split()
    for i in range(0, len(raw) - 1, 2):
        try:
            pts.append((float(raw[i]), float(raw[i + 1])))
        except (TypeError, ValueError):
            return []
    return pts


def _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, rgb, alpha_max, dist_fn):
    if alpha_max <= 0.0:
        return
    r, g, b = rgb
    if ix0 < 0:
        ix0 = 0
    if iy0 < 0:
        iy0 = 0
    if ix1 > W - 1:
        ix1 = W - 1
    if iy1 > H - 1:
        iy1 = H - 1
    if ix1 < ix0 or iy1 < iy0:
        return
    full = alpha_max >= 0.999
    stride = W * 3
    for iy in range(iy0, iy1 + 1):
        py = iy + 0.5
        base = iy * stride
        for ix in range(ix0, ix1 + 1):
            cov = 0.5 - dist_fn(ix + 0.5, py)
            if cov <= 0.0:
                continue
            if cov > 1.0:
                cov = 1.0
            a = alpha_max * cov
            o = base + ix * 3
            if full and cov >= 0.999:
                buf[o] = r
                buf[o + 1] = g
                buf[o + 2] = b
            else:
                ia = 1.0 - a
                buf[o] = int(buf[o] * ia + r * a + 0.5)
                buf[o + 1] = int(buf[o + 1] * ia + g * a + 0.5)
                buf[o + 2] = int(buf[o + 2] * ia + b * a + 0.5)


def _paint_alpha(attrs, key):
    if key not in attrs:
        return 1.0
    try:
        v = float(attrs.get(key))
    except (TypeError, ValueError):
        return 1.0
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def _draw_rect(buf, W, H, a, scale):
    x = _num(a, 'x') * scale
    y = _num(a, 'y') * scale
    w = _num(a, 'width') * scale
    h = _num(a, 'height') * scale
    if w <= 0.0 or h <= 0.0:
        return
    r = _num(a, 'rx', 0.0) * scale
    fill = _parse_color(a.get('fill'))
    stroke = _parse_color(a.get('stroke'))
    sw = _num(a, 'stroke-width', 1.0) * scale
    ix0 = int(x) - 2
    iy0 = int(y) - 2
    ix1 = int(x + w) + 2
    iy1 = int(y + h) + 2
    if fill is not None:
        fo = _paint_alpha(a, 'fill-opacity')
        _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, fill, fo, lambda px, py: _sd_round_rect(px, py, x, y, w, h, r))
    if stroke is not None and sw > 0.0:
        so = _paint_alpha(a, 'stroke-opacity')
        half = sw / 2.0
        _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, stroke, so,
                     lambda px, py: abs(_sd_round_rect(px, py, x, y, w, h, r)) - half)


def _draw_circle(buf, W, H, a, scale):
    cx = _num(a, 'cx') * scale
    cy = _num(a, 'cy') * scale
    r = _num(a, 'r') * scale
    if r <= 0.0:
        return
    fill = _parse_color(a.get('fill'))
    stroke = _parse_color(a.get('stroke'))
    sw = _num(a, 'stroke-width', 1.0) * scale
    ix0 = int(cx - r) - 2
    iy0 = int(cy - r) - 2
    ix1 = int(cx + r) + 2
    iy1 = int(cy + r) + 2
    if fill is not None:
        fo = _paint_alpha(a, 'fill-opacity')
        _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, fill, fo, lambda px, py: _sd_circle(px, py, cx, cy, r))
    if stroke is not None and sw > 0.0:
        so = _paint_alpha(a, 'stroke-opacity')
        half = sw / 2.0
        _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, stroke, so, lambda px, py: abs(_sd_circle(px, py, cx, cy, r)) - half)


def _draw_line(buf, W, H, a, scale):
    x1 = _num(a, 'x1') * scale
    y1 = _num(a, 'y1') * scale
    x2 = _num(a, 'x2') * scale
    y2 = _num(a, 'y2') * scale
    stroke = _parse_color(a.get('stroke'))
    sw = _num(a, 'stroke-width', 1.0) * scale
    if stroke is None or sw <= 0.0:
        return
    so = _paint_alpha(a, 'stroke-opacity')
    half = sw / 2.0
    pad = int(half) + 2
    ix0 = int(min(x1, x2)) - pad
    iy0 = int(min(y1, y2)) - pad
    ix1 = int(max(x1, x2)) + pad
    iy1 = int(max(y1, y2)) + pad
    _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, stroke, so,
                 lambda px, py: _seg_dist(px, py, x1, y1, x2, y2) - half)


def _draw_poly(buf, W, H, a, scale, closed):
    pts = _parse_points(a.get('points'))
    if len(pts) < 2:
        return
    pts = [(px * scale, py * scale) for px, py in pts]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    pad = int(_num(a, 'stroke-width', 1.0) * scale) + 2
    ix0 = int(min(xs)) - pad
    iy0 = int(min(ys)) - pad
    ix1 = int(max(xs)) + pad
    iy1 = int(max(ys)) + pad
    fill = _parse_color(a.get('fill'))
    stroke = _parse_color(a.get('stroke'))
    sw = _num(a, 'stroke-width', 1.0) * scale
    if closed and fill is not None:
        fo = _paint_alpha(a, 'fill-opacity')
        _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, fill, fo, lambda px, py: _poly_sdf(px, py, pts, True))
    if stroke is not None and sw > 0.0:
        so = _paint_alpha(a, 'stroke-opacity')
        half = sw / 2.0
        _blend_solid(buf, W, H, ix0, iy0, ix1, iy1, stroke, so,
                     lambda px, py: _points_dist(px, py, pts, closed) - half)
def _fill_box(buf, W, H, x0, y0, w, h, rgb):
    r, g, b = rgb
    if w <= 0 or h <= 0:
        return
    if x0 < 0:
        w += x0
        x0 = 0
    if y0 < 0:
        h += y0
        y0 = 0
    if x0 + w > W:
        w = W - x0
    if y0 + h > H:
        h = H - y0
    if w <= 0 or h <= 0:
        return
    stride = W * 3
    for iy in range(y0, y0 + h):
        base = iy * stride + x0 * 3
        for i in range(base, base + w * 3, 3):
            buf[i] = r
            buf[i + 1] = g
            buf[i + 2] = b


def _text_lines(a, node):
    lines = node.get('lines')
    if lines:
        return lines
    return [{'x': a.get('x', 0), 'y': a.get('y', 0), 'text': a.get('text', '')}]


def _draw_text_native(buf, W, H, a, node, scale, stats):
    color = _parse_color(a.get('fill'))
    if color is None:
        return
    size = _num(a, 'font-size', 12.0) * scale
    gs = int(round(size / 10.0))
    if gs < 1:
        gs = 1
    anchor = str(a.get('text-anchor') or 'start')
    for ln in _text_lines(a, node):
        text = str(ln.get('text') or '')
        if not text:
            continue
        stats['texts'] += 1
        x = float(ln.get('x', a.get('x', 0))) * scale
        y = float(ln.get('y', a.get('y', 0))) * scale
        n = len(text)
        width = (n * ADVANCE - 1) * gs
        if anchor == 'middle':
            x0 = x - width / 2.0
        elif anchor == 'end':
            x0 = x - width
        else:
            x0 = x
        x0 = int(round(x0))
        top = int(round(y)) - GLYPH_H * gs
        for ci, ch in enumerate(text):
            rows, kind = glyph_for(ch)
            if kind == 'fallback':
                stats['fallback'] += 1
            elif kind == 'sub':
                stats['sub'] += 1
            gx = x0 + ci * ADVANCE * gs
            for r in range(GLYPH_H):
                rowstr = rows[r]
                for c in range(GLYPH_W):
                    if rowstr[c] == '1':
                        _fill_box(buf, W, H, gx + c * gs, top + r * gs, gs, gs, color)


def native_render_bytes(doc, scale=1):
    W = int(doc['canvas']['width']) * scale
    H = int(doc['canvas']['height']) * scale
    buf = bytearray([255] * (W * H * 3))
    stats = {'fallback': 0, 'sub': 0, 'glyphs': 0, 'texts': 0}
    for node in _iter_drawables(doc.get('ops')):
        t = node.get('t')
        a = node.get('attrs') or {}
        if t == 'rect':
            _draw_rect(buf, W, H, a, scale)
        elif t == 'circle':
            _draw_circle(buf, W, H, a, scale)
        elif t == 'line':
            _draw_line(buf, W, H, a, scale)
        elif t == 'polygon':
            _draw_poly(buf, W, H, a, scale, True)
        elif t == 'polyline':
            _draw_poly(buf, W, H, a, scale, False)
        elif t == 'text':
            _draw_text_native(buf, W, H, a, node, scale, stats)
    data = encode_png_rgb(W, H, buf)
    notes = ['native stdlib rasterizer at %dx%d' % (W, H)]
    if stats['fallback'] > 0:
        notes.append('native rasterizer: %d non-ASCII glyphs drawn as boxes; use pillow for full Unicode text' % stats['fallback'])
    if stats['sub'] > 0:
        notes.append('native rasterizer: %d full-width punctuation glyphs mapped to ASCII' % stats['sub'])
    return data, notes


def _png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


def encode_png_rgb(width, height, rgb):
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + _png_chunk(b'IHDR', ihdr) + _png_chunk(b'IDAT', zlib.compress(bytes(raw), 6))
            + _png_chunk(b'IEND', b''))


def native_render_png(doc, path, scale=1):
    data, notes = native_render_bytes(doc, scale=scale)
    with open(path, 'wb') as fh:
        fh.write(data)
    return notes
_CJK_HINTS = ('msyh', 'simhei', 'simsun', 'deng', 'noto', 'wqy', 'droid', 'pingfang', 'heiti', 'unicode', 'yahei',
              'ukai', 'uming', 'arphic', 'sourcehan', 'source han', 'fangsong', 'simkai', 'simfang', 'msjh',
              'hiragino', 'cjk', 'han', 'songti', 'kaiti', 'stsong', 'stkaiti', 'stxihei', 'stfangso', 'stzhongs',
              'simyou', 'youyuan', 'lisu')
_FONT_CACHE = {}


def _scan_font_dirs(roots):
    found = []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        try:
            for cur, dirs, files in os.walk(root):
                dirs.sort()
                for fn in sorted(files):
                    low = fn.lower()
                    if low.endswith(('.ttf', '.otf', '.ttc')):
                        found.append(os.path.join(cur, fn))
        except OSError:
            pass
    return found


def _font_paths():
    cache_key = (os.environ.get('SystemRoot') or '', os.environ.get('WINDIR') or '')
    if cache_key in _FONT_CACHE:
        return list(_FONT_CACHE[cache_key])
    paths = []
    sysroot = os.environ.get('SystemRoot') or os.environ.get('WINDIR')
    if sysroot:
        fdir = os.path.join(sysroot, 'Fonts')
        for name in ('msyh.ttc', 'msyh.ttf', 'simhei.ttf', 'Deng.ttf', 'simsun.ttc', 'arial.ttf'):
            paths.append(os.path.join(fdir, name))
    paths.extend([
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
        '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
        '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
        '/System/Library/Fonts/PingFang.ttc',
        '/System/Library/Fonts/STHeiti Light.ttc',
        '/System/Library/Fonts/Supplemental/Arial.ttf',
        '/Library/Fonts/Arial Unicode.ttf',
    ])
    scan_roots = ['/usr/share/fonts', '/usr/local/share/fonts', '/System/Library/Fonts', '/Library/Fonts']
    if sysroot:
        scan_roots.insert(0, os.path.join(sysroot, 'Fonts'))
    scanned = _scan_font_dirs(scan_roots)
    scanned.sort(key=lambda p: (0 if _is_cjk_font(p) else 1, p.lower()))
    paths.extend(scanned)
    out = []
    seen = set()
    for p in paths:
        if p not in seen and os.path.isfile(p):
            seen.add(p)
            out.append(p)
    _FONT_CACHE[cache_key] = list(out)
    return out


def _is_cjk_font(path):
    low = os.path.basename(path).lower()
    return any(h in low for h in _CJK_HINTS)


def _rgba(color, alpha):
    if color is None:
        return None
    return (color[0], color[1], color[2], int(round(alpha * 255)))


def _pillow_render_png(doc, path):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception as exc:
        raise RuntimeError('pillow is not importable: %s' % exc)
    fonts = _font_paths()
    if not fonts:
        raise RuntimeError('no usable system font found for pillow backend')
    need_cjk = False
    for node in _iter_drawables(doc.get('ops')):
        if node.get('t') == 'text':
            for ln in _text_lines(node.get('attrs') or {}, node):
                if _has_non_ascii(str(ln.get('text') or '')):
                    need_cjk = True
    font_path = fonts[0]
    if need_cjk:
        cjk = [p for p in fonts if _is_cjk_font(p)]
        if cjk:
            font_path = cjk[0]
    W = int(doc['canvas']['width'])
    H = int(doc['canvas']['height'])
    img = Image.new('RGBA', (W, H), (255, 255, 255, 255))
    cache = {}

    def get_font(size):
        key = (font_path, size)
        if key not in cache:
            cache[key] = ImageFont.truetype(font_path, size)
        return cache[key]

    def with_draw(rgba_fill, rgba_outline, fn):
        nonlocal img
        translucent = ((rgba_fill is not None and rgba_fill[3] < 250)
                       or (rgba_outline is not None and rgba_outline[3] < 250))
        if translucent:
            ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            fn(ImageDraw.Draw(ov))
            img.alpha_composite(ov)
        else:
            fn(ImageDraw.Draw(img))

    for node in _iter_drawables(doc.get('ops')):
        t = node.get('t')
        a = node.get('attrs') or {}
        if t == 'rect':
            x = _num(a, 'x')
            y = _num(a, 'y')
            w = _num(a, 'width')
            h = _num(a, 'height')
            if w <= 0 or h <= 0:
                continue
            r = min(_num(a, 'rx', 0.0), w / 2.0, h / 2.0)
            fill = _rgba(_parse_color(a.get('fill')), _paint_alpha(a, 'fill-opacity'))
            stroke = _rgba(_parse_color(a.get('stroke')), _paint_alpha(a, 'stroke-opacity'))
            sw = max(1, int(round(_num(a, 'stroke-width', 1.0)))) if stroke is not None else 0
            box = [x, y, x + w, y + h]

            def fn_rect(d, box=box, r=r, fill=fill, stroke=stroke, sw=sw):
                if r > 0:
                    d.rounded_rectangle(box, radius=r, fill=fill, outline=stroke, width=sw)
                else:
                    d.rectangle(box, fill=fill, outline=stroke, width=sw)

            with_draw(fill, stroke, fn_rect)
        elif t == 'circle':
            cx = _num(a, 'cx')
            cy = _num(a, 'cy')
            r = _num(a, 'r')
            fill = _rgba(_parse_color(a.get('fill')), _paint_alpha(a, 'fill-opacity'))
            stroke = _rgba(_parse_color(a.get('stroke')), _paint_alpha(a, 'stroke-opacity'))
            sw = max(1, int(round(_num(a, 'stroke-width', 1.0)))) if stroke is not None else 0
            box = [cx - r, cy - r, cx + r, cy + r]

            def fn_circ(d, box=box, fill=fill, stroke=stroke, sw=sw):
                d.ellipse(box, fill=fill, outline=stroke, width=sw)

            with_draw(fill, stroke, fn_circ)
        elif t == 'line':
            x1 = _num(a, 'x1')
            y1 = _num(a, 'y1')
            x2 = _num(a, 'x2')
            y2 = _num(a, 'y2')
            col = _rgba(_parse_color(a.get('stroke')), _paint_alpha(a, 'stroke-opacity'))
            if col is None:
                continue
            sw = max(1, int(round(_num(a, 'stroke-width', 1.0))))
            rr = sw / 2.0

            def fn_line(d, x1=x1, y1=y1, x2=x2, y2=y2, col=col, sw=sw, rr=rr):
                d.line([(x1, y1), (x2, y2)], fill=col, width=sw)
                d.ellipse([x1 - rr, y1 - rr, x1 + rr, y1 + rr], fill=col)
                d.ellipse([x2 - rr, y2 - rr, x2 + rr, y2 + rr], fill=col)

            with_draw(None, col, fn_line)
        elif t in ('polygon', 'polyline'):
            pts = _parse_points(a.get('points'))
            if len(pts) < 2:
                continue
            closed = t == 'polygon'
            fill = _rgba(_parse_color(a.get('fill')), _paint_alpha(a, 'fill-opacity')) if closed else None
            stroke = _rgba(_parse_color(a.get('stroke')), _paint_alpha(a, 'stroke-opacity'))
            sw = max(1, int(round(_num(a, 'stroke-width', 1.0)))) if stroke is not None else 0
            rr = sw / 2.0

            def fn_poly(d, pts=pts, closed=closed, fill=fill, stroke=stroke, sw=sw, rr=rr):
                if closed and fill is not None:
                    d.polygon(pts, fill=fill)
                if stroke is not None and sw > 0:
                    seq = list(pts) + [pts[0]] if closed else list(pts)
                    d.line(seq, fill=stroke, width=sw, joint='curve')
                    if not closed:
                        for px, py in (pts[0], pts[-1]):
                            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=stroke)

            with_draw(fill, stroke, fn_poly)
        elif t == 'text':
            color = _rgba(_parse_color(a.get('fill')), 1.0)
            if color is None:
                continue
            size = max(6, int(round(_num(a, 'font-size', 12.0))))
            font = get_font(size)
            anchor = str(a.get('text-anchor') or 'start')
            hmap = {'middle': 'ms', 'end': 'rs'}

            def fn_text(d, a=a, node=node, color=color, font=font, anchor=anchor, hmap=hmap):
                pa = hmap.get(anchor, 'ls')
                for ln in _text_lines(a, node):
                    txt = str(ln.get('text') or '')
                    if not txt:
                        continue
                    lx = float(ln.get('x', a.get('x', 0)))
                    ly = float(ln.get('y', a.get('y', 0)))
                    d.text((lx, ly), txt, font=font, fill=color, anchor=pa)

            fn_text(ImageDraw.Draw(img))
    out = img.convert('RGB')
    out.save(path, 'PNG')
    notes = ['pillow backend, font: ' + os.path.basename(font_path)]
    if need_cjk and not _is_cjk_font(font_path):
        notes.append('pillow font has no known CJK coverage; CJK text may show as boxes')
    return notes
def _external_render_png(doc, path, backend='external'):
    import gs_scene
    tools = ['rsvg-convert', 'inkscape', 'magick']
    if os.name != 'nt':
        tools.append('convert')
    found = None
    for name in tools:
        exe = shutil.which(name)
        if exe:
            found = (name, exe)
            break
    if found is None:
        raise RuntimeError('no external converter found (tried %s)' % ', '.join(tools))
    name, exe = found
    svg_text = gs_scene.to_svg(doc)
    tmpdir = os.path.dirname(os.path.abspath(path)) or '.'
    svg_path = os.path.join(tmpdir, os.path.splitext(os.path.basename(path))[0] + '.gs_tmp.svg')
    with open(svg_path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(svg_text)
    try:
        if name == 'rsvg-convert':
            cmd = [exe, '-o', path, svg_path]
        elif name == 'inkscape':
            cmd = [exe, svg_path, '--export-type=png', '--export-filename=' + path]
        else:
            cmd = [exe, svg_path, path]
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        except Exception as exc:
            raise RuntimeError('%s could not run: %s' % (name, exc))
        if proc.returncode != 0 or not os.path.isfile(path):
            lines = proc.stderr.decode('utf-8', 'replace').strip().splitlines()
            tail = lines[-1] if lines else 'no output file'
            raise RuntimeError('%s exited with code %s: %s' % (name, proc.returncode, tail))
    finally:
        if os.path.isfile(svg_path):
            try:
                os.remove(svg_path)
            except OSError:
                pass
    return ['external converter: ' + name]


BACKENDS = ('auto', 'pillow', 'external', 'native', 'none')


def _remove_quiet(path):
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def render_png(doc, path, backend='auto'):
    backend = str(backend or 'auto').lower()
    if backend not in BACKENDS:
        raise ValueError('unknown png backend: %s (choose from %s)' % (backend, ', '.join(BACKENDS)))
    if backend == 'none':
        raise ValueError('png backend is none; caller must skip png rendering')
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    if backend == 'native':
        return 'native', native_render_png(doc, path)
    if backend == 'pillow':
        return 'pillow', _pillow_render_png(doc, path)
    if backend == 'external':
        return 'external', _external_render_png(doc, path)
    notes = []
    for name, fn in (('pillow', _pillow_render_png), ('external', _external_render_png)):
        try:
            res = fn(doc, path)
            return name, list(res)
        except Exception as exc:
            notes.append('%s unavailable: %s' % (name, exc))
            _remove_quiet(path)
    nnotes = native_render_png(doc, path)
    return 'native', list(nnotes) + notes
