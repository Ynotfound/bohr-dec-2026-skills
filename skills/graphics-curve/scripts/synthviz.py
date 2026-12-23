"""Synthetic chart renderer for demo/tests only (all example data is fictional).

Draws 2D line / vertical-bar charts into an RGB buffer with a tiny 3x5 bitmap
font, writes deterministic PNG bytes, and returns ground-truth geometry
(plot frame, tick pixel positions, series data).
"""
import math
import struct
import zlib

FONT = {
    ' ': ['000', '000', '000', '000', '000'],
    'A': ['010', '101', '111', '101', '101'], 'B': ['110', '101', '110', '101', '110'],
    'C': ['011', '100', '100', '100', '011'], 'D': ['110', '101', '101', '101', '110'],
    'E': ['111', '100', '110', '100', '111'], 'F': ['111', '100', '110', '100', '100'],
    'G': ['011', '100', '101', '101', '011'], 'H': ['101', '101', '111', '101', '101'],
    'I': ['111', '010', '010', '010', '111'], 'J': ['001', '001', '001', '101', '010'],
    'K': ['101', '101', '110', '101', '101'], 'L': ['100', '100', '100', '100', '111'],
    'M': ['101', '111', '111', '101', '101'], 'N': ['110', '101', '101', '101', '101'],
    'O': ['010', '101', '101', '101', '010'], 'P': ['110', '101', '110', '100', '100'],
    'Q': ['010', '101', '101', '110', '011'], 'R': ['110', '101', '110', '101', '101'],
    'S': ['011', '100', '010', '001', '110'], 'T': ['111', '010', '010', '010', '010'],
    'U': ['101', '101', '101', '101', '111'], 'V': ['101', '101', '101', '101', '010'],
    'W': ['101', '101', '111', '111', '101'], 'X': ['101', '101', '010', '101', '101'],
    'Y': ['101', '101', '010', '010', '010'], 'Z': ['111', '001', '010', '100', '111'],
    '0': ['111', '101', '101', '101', '111'], '1': ['010', '110', '010', '010', '111'],
    '2': ['110', '001', '010', '100', '111'], '3': ['110', '001', '010', '001', '110'],
    '4': ['101', '101', '111', '001', '001'], '5': ['111', '100', '110', '001', '110'],
    '6': ['011', '100', '111', '101', '111'], '7': ['111', '001', '010', '010', '010'],
    '8': ['111', '101', '111', '101', '111'], '9': ['111', '101', '111', '001', '110'],
    '.': ['000', '000', '000', '000', '010'], '-': ['000', '000', '111', '000', '000'],
    '%': ['101', '001', '010', '100', '101'], '(': ['001', '010', '010', '010', '001'],
    ')': ['100', '010', '010', '010', '100'], '/': ['001', '001', '010', '100', '100'],
    ':': ['000', '010', '000', '010', '000'], '=': ['000', '111', '000', '111', '000'],
    '+': ['000', '010', '111', '010', '000'], ',': ['000', '000', '000', '010', '100'],
    '_': ['000', '000', '000', '000', '111'], '^': ['010', '101', '000', '000', '000'],
}


def _glyph(ch):
    return FONT.get(ch.upper(), FONT.get(ch, FONT[' ']))


def encode_png(w, h, rgb):
    def chunk(tag, payload):
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack('>I', len(payload)) + tag + payload + struct.pack('>I', crc)
    raw = bytearray()
    row_len = w * 3
    for y in range(h):
        raw.append(0)
        raw.extend(rgb[y * row_len:(y + 1) * row_len])
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(bytes(raw), 6)) +
            chunk(b'IEND', b''))


class Canvas:
    def __init__(self, w, h, bg=(255, 255, 255)):
        self.w = w
        self.h = h
        self.buf = bytearray(bytes(bg) * (w * h))

    def blend(self, x, y, rgb, alpha=1.0):
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        if alpha <= 0.004:
            return
        if alpha > 1.0:
            alpha = 1.0
        i = (y * self.w + x) * 3
        b = self.buf
        ia = 1.0 - alpha
        b[i] = int(b[i] * ia + rgb[0] * alpha + 0.5)
        b[i + 1] = int(b[i + 1] * ia + rgb[1] * alpha + 0.5)
        b[i + 2] = int(b[i + 2] * ia + rgb[2] * alpha + 0.5)

    def fill_rect(self, x0, y0, x1, y1, rgb, alpha=1.0):
        ix0 = max(0, int(math.ceil(x0 - 0.5)))
        ix1 = min(self.w, int(math.ceil(x1 - 0.5)))
        iy0 = max(0, int(math.ceil(y0 - 0.5)))
        iy1 = min(self.h, int(math.ceil(y1 - 0.5)))
        if ix1 <= ix0 or iy1 <= iy0:
            return
        if alpha >= 0.999:
            seg = bytes(rgb) * (ix1 - ix0)
            for y in range(iy0, iy1):
                o = (y * self.w + ix0) * 3
                self.buf[o:o + len(seg)] = seg
        else:
            for y in range(iy0, iy1):
                for x in range(ix0, ix1):
                    self.blend(x, y, rgb, alpha)

    def thick_line(self, x0, y0, x1, y1, rgb, width=2.4, alpha=1.0):
        r_in = max(0.0, width / 2.0 - 0.5)
        r_out = r_in + 1.0
        rng = int(math.ceil(r_out))
        dx = x1 - x0
        dy = y1 - y0
        dist = math.hypot(dx, dy)
        steps = max(1, int(math.ceil(dist * 2.0)))
        for s in range(steps + 1):
            cx = x0 + dx * s / steps - 0.5
            cy = y0 + dy * s / steps - 0.5
            bx = int(math.floor(cx))
            by = int(math.floor(cy))
            for oy in range(by - rng, by + rng + 1):
                for ox in range(bx - rng, bx + rng + 1):
                    d = math.hypot(ox - cx, oy - cy)
                    if d >= r_out:
                        continue
                    wgt = 1.0 if d <= r_in else (r_out - d)
                    self.blend(ox, oy, rgb, wgt * alpha)

    def disc(self, cx, cy, radius, rgb):
        rng = int(math.ceil(radius + 1.0))
        for oy in range(int(cy) - rng, int(cy) + rng + 1):
            for ox in range(int(cx) - rng, int(cx) + rng + 1):
                d = math.hypot(ox + 0.5 - cx, oy + 0.5 - cy)
                if d <= radius + 0.5:
                    wgt = 1.0 if d <= radius - 0.5 else (radius + 0.5 - d)
                    self.blend(ox, oy, rgb, wgt)

    def text(self, x, y, s, rgb, scale=1, anchor='left'):
        s = str(s)
        cw = 4 * scale
        total = cw * len(s) - scale
        if anchor == 'center':
            x = x - total / 2.0
        elif anchor == 'right':
            x = x - total
        x0 = int(round(x))
        y0 = int(round(y))
        cx = x0
        for ch in s:
            rows = _glyph(ch)
            for ry in range(5):
                bits = rows[ry]
                for rx in range(3):
                    if bits[rx] == '1':
                        self.fill_rect(cx + rx * scale, y0 + ry * scale, cx + (rx + 1) * scale, y0 + (ry + 1) * scale, rgb)
            cx += cw
        return total


def _fmt(v):
    if v == 0:
        return '0'
    return '%.4g' % v


def _axis_mapper(ticks, p_start, p_end, scale):
    def trans(v):
        return math.log10(v) if scale == 'log' else v
    t0 = trans(ticks[0])
    t1 = trans(ticks[-1])

    def m(v):
        t = trans(v)
        return p_start + (t - t0) / (t1 - t0) * (p_end - p_start)
    return m


def render_chart(spec, png_path=None):
    w = int(spec['width'])
    h = int(spec['height'])
    cv = Canvas(w, h, (255, 255, 255))
    margin = spec.get('margin') or {'left': 78, 'right': 30, 'top': 48, 'bottom': 58}
    left = int(margin['left'])
    right = w - int(margin['right'])
    top = int(margin['top'])
    bottom = h - int(margin['bottom'])
    ax = spec['x']
    ay = spec['y']
    xt = [float(v) for v in ax['ticks']]
    yt = [float(v) for v in ay['ticks']]
    xmap = _axis_mapper(xt, left, right, ax.get('scale', 'linear'))
    ymap = _axis_mapper(yt, bottom, top, ay.get('scale', 'linear'))
    tick_len = 6
    bar_width = float(spec.get('bar_width', 18))
    bar_series = [s for s in spec['series'] if s.get('kind', 'line') == 'bar']
    n_bar = len(bar_series)
    for s in spec['series']:
        rgb = tuple(s['rgb'])
        pts = [(float(a), float(b)) for a, b in s['points']]
        if s.get('kind', 'line') == 'bar':
            bi = bar_series.index(s)
            gap = 4.0
            dxo = (bi - (n_bar - 1) / 2.0) * (bar_width + gap)
            centers = []
            for vx, vy in pts:
                cx = xmap(vx) + dxo
                cv.fill_rect(cx - bar_width / 2.0, ymap(vy), cx + bar_width / 2.0, bottom, rgb)
                centers.append(round(cx, 4))
            s['_centers'] = centers
        else:
            width = float(s.get('line_width', spec.get('line_width', 2.4)))
            for i in range(len(pts) - 1):
                cv.thick_line(xmap(pts[i][0]), ymap(pts[i][1]), xmap(pts[i + 1][0]), ymap(pts[i + 1][1]), rgb, width=width)
            if s.get('markers'):
                for vx, vy in pts:
                    cv.disc(xmap(vx), ymap(vy), 3.0, rgb)
    ink = (30, 30, 30)
    cv.fill_rect(left - 1, top - 1, left + 1, bottom + 1, ink)
    cv.fill_rect(right - 1, top - 1, right + 1, bottom + 1, ink)
    cv.fill_rect(left - 1, top - 1, right + 1, top + 1, ink)
    cv.fill_rect(left - 1, bottom - 1, right + 1, bottom + 1, ink)
    xlabels = ax.get('labels')
    for i, v in enumerate(xt):
        pv = xmap(v)
        cv.fill_rect(pv - 1, bottom + 1, pv + 1, bottom + 1 + tick_len, ink)
        lab = str(xlabels[i]) if xlabels else _fmt(v)
        cv.text(pv, bottom + tick_len + 6, lab, ink, scale=1, anchor='center')
    ylabels = ay.get('labels')
    for i, v in enumerate(yt):
        pv = ymap(v)
        cv.fill_rect(left - 1 - tick_len, pv - 1, left - 1, pv + 1, ink)
        lab = str(ylabels[i]) if ylabels else _fmt(v)
        cv.text(left - tick_len - 6, pv - 2.5, lab, ink, scale=1, anchor='right')
    if spec.get('title'):
        cv.text((left + right) / 2.0, 12, spec['title'], ink, scale=2, anchor='center')
    if ax.get('label'):
        cv.text((left + right) / 2.0, h - 16, ax['label'], ink, scale=1, anchor='center')
    if ay.get('label'):
        cv.text(left - tick_len - 30, top - 18, ay['label'], ink, scale=1, anchor='center')
    legend_pos = spec.get('legend', 'top-right')
    if legend_pos and legend_pos != 'none':
        names = [s['name'] for s in spec['series']]
        maxlen = max(len(n) for n in names)
        bw_ = 30 + maxlen * 4 + 12
        bh_ = 10 + len(names) * 15
        lx0 = left + 12 if 'left' in legend_pos else right - 12 - bw_
        ly0 = bottom - 12 - bh_ if 'bottom' in legend_pos else top + 12
        cv.fill_rect(lx0, ly0, lx0 + bw_, ly0 + bh_, (255, 255, 255))
        cv.fill_rect(lx0, ly0, lx0 + bw_, ly0 + 1, (120, 120, 120))
        cv.fill_rect(lx0, ly0 + bh_ - 1, lx0 + bw_, ly0 + bh_, (120, 120, 120))
        cv.fill_rect(lx0, ly0, lx0 + 1, ly0 + bh_, (120, 120, 120))
        cv.fill_rect(lx0 + bw_ - 1, ly0, lx0 + bw_, ly0 + bh_, (120, 120, 120))
        for i, s in enumerate(spec['series']):
            rgb = tuple(s['rgb'])
            ry = ly0 + 8 + i * 15
            if s.get('kind', 'line') == 'bar':
                cv.fill_rect(lx0 + 8, ry, lx0 + 20, ry + 9, rgb)
            else:
                cv.thick_line(lx0 + 6, ry + 4.5, lx0 + 24, ry + 4.5, rgb, width=2.4)
            cv.text(lx0 + 28, ry + 2, s['name'], ink, scale=1)
    if png_path:
        with open(png_path, 'wb') as f:
            f.write(encode_png(w, h, cv.buf))
    return {
        'width': w, 'height': h, 'plot_box': [left, top, right, bottom],
        'x_ticks_px': {v: xmap(v) for v in xt}, 'y_ticks_px': {v: ymap(v) for v in yt},
        'x_ticks': xt, 'y_ticks': yt,
        'x_scale': ax.get('scale', 'linear'), 'y_scale': ay.get('scale', 'linear'),
        'series': [{'name': s['name'], 'kind': s.get('kind', 'line'), 'color': s['color'],
                    'points': [[float(a), float(b)] for a, b in s['points']],
                    'centers_px': s.get('_centers')} for s in spec['series']],
    }


def make_meta(spec, style=None):
    style = style or spec.get('meta_style', 'en')
    flags = spec.get('meta', {})
    xs = spec['x'].get('scale', 'linear')
    ys = spec['y'].get('scale', 'linear')
    x = {'label': spec['x'].get('label', ''), 'scale': xs}
    y = {'label': spec['y'].get('label', ''), 'scale': ys}
    if not flags.get('omit_x_ticks'):
        x['ticks'] = [float(v) for v in spec['x']['ticks']]
        if spec['x'].get('labels'):
            x['tick_labels'] = list(spec['x']['labels'])
    if not flags.get('omit_y_ticks'):
        y['ticks'] = [float(v) for v in spec['y']['ticks']]
        if spec['y'].get('labels'):
            y['tick_labels'] = list(spec['y']['labels'])
    if ys == 'height_ratio' and flags.get('percent'):
        y['percent'] = True
    series = [{'name': s['name'], 'color': s['color'], 'type': 'bar' if s.get('kind') == 'bar' else 'line'}
              for s in spec['series']]
    if style == 'zh':
        scale_zh = {'linear': '线性', 'log': '对数', 'height_ratio': '高度比例'}
        xzh = {'轴名称': x.get('label', ''), '类型': scale_zh.get(xs, '线性')}
        yzh = {'轴名称': y.get('label', ''), '类型': scale_zh.get(ys, '线性')}
        if 'ticks' in x:
            xzh['刻度'] = x['ticks']
        if 'tick_labels' in x:
            xzh['刻度标签'] = x['tick_labels']
        if 'ticks' in y:
            yzh['刻度'] = y['ticks']
        if 'tick_labels' in y:
            yzh['刻度标签'] = y['tick_labels']
        if y.get('percent'):
            yzh['百分比'] = True
        meta = {'case_id': spec.get('case_id', spec['name']), 'title': spec.get('title', ''),
                '横轴': xzh, '纵轴': yzh,
                '系列': [{'名称': s['name'], '颜色': s['color'], '图表类型': '竖棒' if s['type'] == 'bar' else '折线'}
                        for s in series]}
        return meta
    return {'case_id': spec.get('case_id', spec['name']), 'title': spec.get('title', ''),
            'x_axis': x, 'y_axis': y, 'series': series}
