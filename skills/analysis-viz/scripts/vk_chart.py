'''vizkit rendering core: deterministic SVG (text vector) charts for bar, grouped_bar, line, scatter, box, histogram and correlation heatmap panels, composed into single or multi-panel figures with embedded metadata, captions and provenance attributes. Standard library only.'''
import json
import math
from collections import OrderedDict
import vk_io
import vk_stats
import vk_style as S

PALETTE = S.OKABE_ITO
CHARTS = ('bar', 'grouped_bar', 'line', 'scatter', 'box', 'histogram', 'heatmap_corr')
MAX_SERIES = 8
GENERATOR = 'vizkit 1.0'
HATCH_SVG = {
    'hatch-a': '<pattern id="hatch-a" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="4" height="4" fill="none"/><line x1="0" y1="0" x2="0" y2="4" stroke="#222222" stroke-width="1.0"/></pattern>',
    'hatch-b': '<pattern id="hatch-b" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><rect width="4" height="4" fill="none"/><line x1="0" y1="0" x2="0" y2="4" stroke="#222222" stroke-width="1.0"/></pattern>',
    'hatch-c': '<pattern id="hatch-c" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="4" height="4" fill="none"/><line x1="0" y1="0" x2="0" y2="4" stroke="#222222" stroke-width="0.9"/><line x1="0" y1="0" x2="4" y2="0" stroke="#222222" stroke-width="0.9"/></pattern>',
    'hatch-d': '<pattern id="hatch-d" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="4" fill="none"/><circle cx="1.2" cy="1.2" r="0.7" fill="#222222"/><circle cx="3.2" cy="3.2" r="0.7" fill="#222222"/></pattern>',
}


class ChartError(Exception):
    pass


def nstr(v):
    if v is None:
        return ''
    return '%.6g' % float(v)


def require_col(name, header, role):
    if not name:
        raise ChartError('encoding.%s is missing' % role)
    if name not in header:
        raise ChartError('column %r (encoding.%s) not found; available columns: %s' % (name, role, ', '.join(header)))


def col_list(pcols):
    if isinstance(pcols, dict):
        return pcols.get('columns') or []
    return pcols or []


def col_meta(pcols, name):
    for c in col_list(pcols):
        if c['name'] == name:
            return c
    return None


def axis_title(label, unit):
    label = (label or '').strip()
    if unit:
        return ('%s (%s)' % (label, unit)) if label else '(%s)' % unit
    return label


def error_label(kind, aggregate='mean'):
    word = 'Mean' if aggregate == 'mean' else ('Median' if aggregate == 'median' else 'Sum')
    if kind == 'sd':
        return word + ' \u00b1 1 SD'
    if kind == 'sem':
        return word + ' \u00b1 1 SEM'
    if kind == 'ci95':
        return word + ' with 95% CI'
    return word


series_style = lambda i: {'color': PALETTE[i % len(PALETTE)], 'marker': S.MARKERS[i % len(S.MARKERS)], 'dash': S.DASHES[i % len(S.DASHES)], 'hatch': S.HATCH_IDS[i % len(S.HATCH_IDS)]}


class Canvas:
    def __init__(self, width_mm=89.0, height_mm=70.0, font_pt=8.0):
        self.width_mm = float(width_mm)
        self.height_mm = float(height_mm)
        self.font_pt = float(font_pt)
        self.W = self.width_mm * 96.0 / 25.4
        self.H = self.height_mm * 96.0 / 25.4
        self.fpx = self.font_pt * 96.0 / 72.0
        self.body = []
        self.defs = []
        self._def_ids = set()

    def add(self, s):
        self.body.append(s)

    def ensure_def(self, raw):
        key = raw[:40]
        if key not in self._def_ids:
            self._def_ids.add(key)
            self.defs.append(raw)

    def ensure_hatch(self, hid):
        if hid and hid in HATCH_SVG:
            self.ensure_def(HATCH_SVG[hid])

    def rect(self, x, y, w, h, fill='none', stroke='none', sw=0.6, extra=''):
        self.add('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s" stroke="%s" stroke-width="%.2f"%s/>' % (x, y, w, h, fill, stroke, sw, extra))

    def line(self, x1, y1, x2, y2, stroke='#333333', sw=0.8, dash=None, extra=''):
        d = (' stroke-dasharray="%s"' % dash) if dash else ''
        self.add('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%.2f"%s%s/>' % (x1, y1, x2, y2, stroke, sw, d, extra))

    def path(self, d, stroke='#333333', sw=0.9, fill='none', extra=''):
        self.add('<path d="%s" fill="%s" stroke="%s" stroke-width="%.2f" stroke-linecap="round"%s/>' % (d, fill, stroke, sw, extra))

    def text(self, x, y, s, size=None, anchor='middle', weight=None, fill='#000000', rotate=None, extra=''):
        size = self.fpx * 0.92 if size is None else size
        size = max(size, 6.0 * 96.0 / 72.0) if extra.find('tick-label') >= 0 else size
        tr = (' transform="rotate(%.1f %.2f %.2f)"' % (rotate, x, y)) if rotate is not None else ''
        wt = (' font-weight="%s"' % weight) if weight else ''
        self.add('<text x="%.2f" y="%.2f" font-size="%.2f" text-anchor="%s" fill="%s"%s%s%s>%s</text>' % (x, y, size, anchor, fill, wt, tr, extra, S.esc(s)))

    def poly(self, pts, fill, stroke, sw, extra=''):
        s = ' '.join('%.2f,%.2f' % (x, y) for x, y in pts)
        self.add('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%.2f" stroke-linejoin="round"%s/>' % (s, fill, stroke, sw, extra))

    def marker(self, shape, cx, cy, r, fill, stroke=None, sw=0.55, extra=''):
        stroke = fill if stroke is None else stroke
        if shape == 'square':
            self.rect(cx - r, cy - r, 2 * r, 2 * r, fill=fill, stroke=stroke, sw=sw, extra=extra)
        elif shape == 'triangle':
            self.poly([(cx, cy - r), (cx - r, cy + r), (cx + r, cy + r)], fill, stroke, sw, extra)
        elif shape == 'diamond':
            self.poly([(cx, cy - r * 1.2), (cx + r, cy), (cx, cy + r * 1.2), (cx - r, cy)], fill, stroke, sw, extra)
        elif shape == 'plus':
            a = r * 0.36
            self.poly([(cx - a, cy - r), (cx + a, cy - r), (cx + a, cy - a), (cx + r, cy - a), (cx + r, cy + a), (cx + a, cy + a), (cx + a, cy + r), (cx - a, cy + r), (cx - a, cy + a), (cx - r, cy + a), (cx - r, cy - a), (cx - a, cy - a)], fill, stroke, sw, extra)
        elif shape == 'cross':
            a = r * 0.36
            k = 0.70710678
            base = [(cx - a, cy - r), (cx + a, cy - r), (cx + a, cy - a), (cx + r, cy - a), (cx + r, cy + a), (cx + a, cy + a), (cx + a, cy + r), (cx - a, cy + r), (cx - a, cy + a), (cx - r, cy + a), (cx - r, cy - a), (cx - a, cy - a)]
            pts = [(cx + (x - cx) * k - (y - cy) * k, cy + (x - cx) * k + (y - cy) * k) for x, y in base]
            self.poly(pts, fill, stroke, sw, extra)
        elif shape == 'hexagon':
            pts = [(cx + r * math.cos(math.radians(60 * i + 30)), cy + r * math.sin(math.radians(60 * i + 30))) for i in range(6)]
            self.poly(pts, fill, stroke, sw, extra)
        else:
            self.add('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="%s" stroke="%s" stroke-width="%.2f"%s/>' % (cx, cy, r, fill, stroke, sw, extra))


def draw_panel_header(cnv, rect, letter, title):
    if letter:
        cnv.text(rect['x'], rect['y'] + cnv.fpx * 0.95, letter, size=cnv.fpx * 1.12, anchor='start', weight='bold', extra=' data-role="panel-letter"')
    if title:
        off = cnv.fpx * 1.55 if letter else 0.0
        cnv.text(rect['x'] + off, rect['y'] + cnv.fpx * 0.95, title, size=cnv.fpx, anchor='start', weight='bold', extra=' data-role="panel-title"')


def panel_layout(cnv, rect, xlabels, ylabels, xtitle, ytitle, legend_items, xkind='band'):
    fpx = cnv.fpx
    fs_tick = fpx * 0.92
    fs_title = fpx * 1.0
    fs_leg = fpx * 0.92
    fs_band = fpx * 1.25
    ytick_w = max([S.est_text_w(l, fs_tick) for l in ylabels] or [0.0]) + 5.0
    ytitle_w = (fs_title * 1.5 + 3.0) if ytitle else 0.0
    xtitle_h = (fs_title * 1.45 + 2.0) if xtitle else 0.0
    leg_w = 0.0
    if legend_items:
        leg_w = 10.0 + 4.0 + max(S.est_text_w(it['label'], fs_leg) for it in legend_items) + 8.0
    x0 = rect['x'] + ytitle_w + ytick_w
    x1 = rect['x'] + rect['w'] - leg_w
    y0 = rect['y'] + fs_band * 0.3 + fs_band
    y1 = rect['y'] + rect['h'] - xtitle_h
    pw = max(20.0, x1 - x0)
    rotate_x = False
    tick_h = fs_tick * 1.3 + 3.0
    if xlabels:
        maxw = max(S.est_text_w(l, fs_tick) for l in xlabels)
        step = pw / max(1, len(xlabels))
        if maxw + 4.0 > step:
            rotate_x = True
            tick_h = min(maxw * 0.64 + fs_tick * 1.2 + 2.0, rect['h'] * 0.38)
    py0 = y0
    py1 = max(y0 + 12.0, y1 - tick_h)
    return {'x0': x0, 'x1': x0 + pw, 'py0': py0, 'py1': py1, 'pw': pw, 'ph': py1 - py0, 'fs_tick': fs_tick, 'fs_title': fs_title, 'fs_leg': fs_leg, 'fs_band': fs_band, 'ytick_w': ytick_w, 'ytitle_w': ytitle_w, 'rotate_x': rotate_x, 'tick_h': tick_h, 'xtitle_h': xtitle_h, 'leg_w': leg_w, 'rect': rect}


def draw_frame(cnv, lay, pid, xticks, yticks, xtitle, ytitle, legend_items, xminors=None, zero_px=None):
    x0, x1, py0, py1 = lay['x0'], lay['x1'], lay['py0'], lay['py1']
    fs_tick, fs_title = lay['fs_tick'], lay['fs_title']
    rect = lay['rect']
    cnv.rect(x0, py0, x1 - x0, py1 - py0, fill='#FFFFFF', stroke='none', extra=' data-role="plot-bg" data-panel="%s"' % pid)
    for tk in yticks:
        cnv.line(x0, tk['px'], x1, tk['px'], stroke='#E3E3E3', sw=0.5, extra=' data-role="grid" data-panel="%s"' % pid)
        cnv.text(x0 - 4.0, tk['px'] + fs_tick * 0.33, tk['label'], size=fs_tick, anchor='end', extra=' data-role="tick-label" data-axis="y" data-value="%s" data-panel="%s"' % (S.esc_attr(tk['value']), pid))
    for mx in (xminors or []):
        cnv.line(mx, py1, mx, py1 + 1.8, stroke='#666666', sw=0.5, extra=' data-role="minor-tick" data-panel="%s"' % pid)
    cnv.line(x0, py0, x0, py1, stroke='#333333', sw=0.8, extra=' data-role="axis" data-axis="y" data-panel="%s"' % pid)
    cnv.line(x0, py1, x1, py1, stroke='#333333', sw=0.8, extra=' data-role="axis" data-axis="x" data-panel="%s"' % pid)
    for tk in xticks:
        cnv.line(tk['px'], py1, tk['px'], py1 + 2.6, stroke='#333333', sw=0.7, extra=' data-role="tick-mark" data-axis="x" data-panel="%s"' % pid)
        if lay['rotate_x']:
            cnv.text(tk['px'] + 1.6, py1 + 6.2, tk['label'], size=fs_tick, anchor='end', rotate=-35, extra=' data-role="tick-label" data-axis="x" data-value="%s" data-panel="%s"' % (S.esc_attr(tk['value']), pid))
        else:
            cnv.text(tk['px'], py1 + fs_tick * 1.12 + 2.2, tk['label'], size=fs_tick, anchor='middle', extra=' data-role="tick-label" data-axis="x" data-value="%s" data-panel="%s"' % (S.esc_attr(tk['value']), pid))
    if xtitle:
        cnv.text((x0 + x1) / 2.0, py1 + lay['tick_h'] + fs_title * 0.98 + 1.0, xtitle, size=fs_title, anchor='middle', extra=' data-role="axis-title" data-axis="x" data-panel="%s"' % pid)
    if ytitle:
        cnv.text(rect['x'] + fs_title * 0.95, (py0 + py1) / 2.0, ytitle, size=fs_title, anchor='middle', rotate=-90.0, extra=' data-role="axis-title" data-axis="y" data-panel="%s"' % pid)
    draw_legend(cnv, lay, legend_items, pid)


def draw_legend(cnv, lay, legend_items, pid):
    if not legend_items:
        return
    fs = lay['fs_leg']
    lx = lay['x1'] + 8.0
    ly = lay['py0'] + fs * 0.5
    for i, it in enumerate(legend_items):
        cy = ly + i * fs * 1.55
        color = it.get('color', '#333333')
        fill = it.get('fill', color)
        shape = it.get('shape', 'box')
        extra_item = ' data-role="legend-item" data-panel="%s" data-series="%s"' % (pid, S.esc_attr(str(it['label'])))
        if shape == 'box':
            if it.get('hatch'):
                cnv.ensure_hatch(it['hatch'])
                cnv.rect(lx, cy - 3.6, 9.0, 7.2, fill=fill, stroke='none', sw=0)
                cnv.rect(lx, cy - 3.6, 9.0, 7.2, fill='url(#%s)' % it['hatch'], stroke='#333333', sw=0.5, extra=extra_item)
            else:
                cnv.rect(lx, cy - 3.6, 9.0, 7.2, fill=fill, stroke='#333333', sw=0.5, extra=extra_item)
        elif shape == 'line':
            cnv.line(lx, cy, lx + 10.0, cy, stroke=color, sw=1.4, dash=it.get('dash'), extra=extra_item)
            cnv.marker(it.get('marker', 'circle'), lx + 5.0, cy, 2.6, fill=color, stroke=color, sw=0.4)
        elif shape == 'errorbar':
            d = 'M %.2f %.2f V %.2f M %.2f %.2f H %.2f M %.2f %.2f V %.2f M %.2f %.2f H %.2f' % (lx + 5.0, cy - 3.6, cy + 3.6, lx, cy - 3.6, lx + 10.0, lx + 5.0, cy + 3.6, cy - 3.6, lx, cy + 3.6, lx + 10.0)
            cnv.path(d, stroke=color, sw=0.9, extra=extra_item)
        else:
            cnv.marker(it.get('marker', 'circle'), lx + 4.5, cy, 3.0, fill=fill, stroke='#333333', sw=0.5, extra=extra_item)
        cnv.text(lx + 14.0, cy + fs * 0.33, it['label'], size=fs, anchor='start', extra=' data-role="legend-label" data-panel="%s"' % pid)


def y_axis_setup(lo, hi, zero, scale_type='linear', target=6):
    if scale_type == 'log':
        if lo is None or hi is None or lo <= 0 or hi <= 0:
            raise ChartError('log y-axis needs strictly positive data; got min=%s max=%s (use linear or a symmetric transform)' % (lo, hi))
        a_lo, a_hi, ticks, minors = S.log_bounds(lo, hi)
        return {'type': 'log', 'lo': a_lo, 'hi': a_hi, 'ticks': ticks, 'minors': minors, 'labels': [(t, S.log_label(t)) for t in ticks], 'step': None, 'zero': False}
    a_lo, a_hi, ticks, step = S.axis_bounds(lo, hi, zero, target)
    return {'type': 'linear', 'lo': a_lo, 'hi': a_hi, 'ticks': ticks, 'minors': [], 'labels': [(t, S.tick_label(t, step)) for t in ticks], 'step': step, 'zero': bool(zero)}


def make_yscale(ax, py0, py1):
    if ax['type'] == 'log':
        return S.LogScale(ax['lo'], ax['hi'], py1, py0)
    return S.LinearScale(ax['lo'], ax['hi'], py1, py0)


def ytick_items(ax, ys):
    return [{'px': ys.map(v), 'label': lab, 'value': nstr(v)} for v, lab in ax['labels']]


def grouped_values(rows, xcol, ycol, ccol=None):
    '''Collect numeric y per (x category, series) preserving first-appearance order. Returns cats, series, data, dropped, empty_cells.'''
    cats = []
    seriess = []
    data = {}
    seen_cell = []
    dropped = 0
    for idx, r in enumerate(rows):
        xv = r.get(xcol, '')
        yv = vk_io.parse_number(r.get(ycol, ''))
        c = str(xv).strip()
        s = 'all' if not ccol else (str(r.get(ccol, '')).strip() or 'NA')
        if vk_io.is_missing(xv) or yv is None:
            dropped += 1
            continue
        if c not in cats:
            cats.append(c)
        if s not in seriess:
            seriess.append(s)
        key = (c, s)
        if key not in data:
            data[key] = {'values': [], 'rows': []}
            seen_cell.append(key)
        data[key]['values'].append(yv)
        data[key]['rows'].append(idx)
    empty = [k for k in [(c, s) for c in cats for s in seriess] if k not in data]
    return cats, seriess, data, dropped, empty


def wide_series(enc):
    '''Measure columns of a wide-format grouped bar (encoding.series list, no colour column), else [].'''
    enc = enc or {}
    ser = enc.get('series')
    if isinstance(ser, (list, tuple)) and ser and not (enc.get('color') or enc.get('group')):
        return [str(x) for x in ser if str(x).strip()]
    return []


def bar_values(enc, rows):
    '''Collect bar cells for bar / grouped_bar / wide grouped bar.

    Returns (cats, seriess, data, dropped, empty, wide). Wide encoding (enc['series'] = measure columns,
    x = category) melts several numeric columns into series named after the measure column; a row is
    dropped only when x is missing or none of the measures is numeric.'''
    enc = enc or {}
    xcol = enc.get('x')
    wide = wide_series(enc)
    if not wide:
        cats, seriess, data, dropped, empty = grouped_values(rows, xcol, enc.get('y'), enc.get('color') or enc.get('group'))
        return cats, seriess, data, dropped, empty, False
    cats, seriess, data, dropped = [], list(wide), {}, 0
    for idx, r in enumerate(rows):
        xv = r.get(xcol, '')
        if vk_io.is_missing(xv):
            dropped += 1
            continue
        c = str(xv).strip()
        vals = []
        for sr in wide:
            v = vk_io.parse_number(r.get(sr, ''))
            if v is not None:
                vals.append((sr, v))
        if not vals:
            dropped += 1
            continue
        if c not in cats:
            cats.append(c)
        for sr, v in vals:
            key = (c, sr)
            if key not in data:
                data[key] = {'values': [], 'rows': []}
            data[key]['values'].append(v)
            data[key]['rows'].append(idx)
    empty = [k for k in [(c, sr) for c in cats for sr in seriess] if k not in data]
    return cats, seriess, data, dropped, empty, True


def agg_value(vals, how='mean'):
    if not vals:
        return None
    s = vk_io.summarize(vals)
    if how == 'median':
        return s.get('median')
    if how == 'sum':
        return sum(vals)
    return s.get('mean')


def sort_categories(cats, data, series, how, aggregate):
    if how == 'label':
        return sorted(cats)
    if how in ('value_desc', 'value_asc'):
        def key(c):
            vals = []
            for s in series:
                vals.extend(data.get((c, s), {}).get('values', []))
            a = agg_value(vals, aggregate)
            a = 0.0 if a is None else a
            return (-a if how == 'value_desc' else a, c)
        return sorted(cats, key=key)
    return list(cats)


DATE_STEPS = [1, 2, 5, 7, 14, 30, 60, 90, 182, 365, 730, 1095, 1825, 3650, 7300]


def date_axis(lo, hi, target=5):
    '''Nice day-ordinal axis for date x values. Returns dict like y_axis_setup.'''
    import datetime
    span = max(1.0, float(hi) - float(lo))
    raw = span / max(1.0, target - 1.0)
    step = min(DATE_STEPS, key=lambda c: abs(c - raw))
    a_lo = int(math.floor(lo / step)) * step
    a_hi = int(math.ceil(hi / step)) * step
    if a_hi <= a_lo:
        a_hi = a_lo + step
    ticks = []
    v = a_lo
    while v <= a_hi + 1e-9:
        ticks.append(v)
        v += step
    y0 = datetime.date.fromordinal(max(1, a_lo)).year
    y1 = datetime.date.fromordinal(max(1, a_hi)).year
    labels = []
    for t in ticks:
        d = datetime.date.fromordinal(max(1, t))
        if step >= 365:
            lab = '%d' % d.year if d.month <= 1 or step >= 730 else '%d-%02d' % (d.year, d.month)
        elif y0 == y1 and step < 300:
            lab = '%02d-%02d' % (d.month, d.day)
        else:
            lab = '%d-%02d' % (d.year, d.month)
        labels.append((t, lab))
    return {'type': 'date', 'lo': float(a_lo), 'hi': float(a_hi), 'ticks': ticks, 'minors': [], 'labels': labels, 'step': step, 'zero': False}


def _axes_spec(spec):
    return spec.get('axes') or {}


def _title_for(spec, pcols, col, axis):
    meta = col_meta(pcols, col) or {}
    ax = (_axes_spec(spec).get(axis) or {})
    label = ax.get('label') if ax.get('label') is not None else (meta.get('label') or col)
    unit = ax.get('unit') if 'unit' in ax else meta.get('unit')
    return axis_title(label, unit), unit


def fmt_p(v):
    if v is None:
        return 'n/a'
    try:
        return '%.3g' % float(v)
    except (TypeError, ValueError):
        return str(v)


def _sig_requested(spec):
    st = spec.get('stats') or {}
    op = spec.get('options') or {}
    v = st.get('significance', op.get('significance'))
    if v is None or v is False or str(v).lower() in ('none', 'off', 'no', 'false'):
        return None
    try:
        alpha = float(st.get('alpha') or op.get('significance_alpha') or 0.05)
    except (TypeError, ValueError):
        alpha = 0.05
    if not (0.0001 <= alpha <= 0.2):
        alpha = 0.05
    return alpha


def _sig_group_p(sig):
    out = {}
    for p in sig.get('pairs') or []:
        pa = p.get('p_adj')
        if pa is None:
            continue
        for g in (p.get('a'), p.get('b')):
            if g not in out or pa < out[g]:
                out[g] = pa
    return dict((g, fmt_p(v)) for g, v in out.items())


def _sig_bracket_layout(pairs, labels):
    idx = dict((g, i) for i, g in enumerate(labels or []))
    sigs = [p for p in (pairs or []) if p.get('significant') and p.get('a') in idx and p.get('b') in idx]
    sigs.sort(key=lambda p: (abs(idx[p['a']] - idx[p['b']]), min(idx[p['a']], idx[p['b']]), max(idx[p['a']], idx[p['b']]), str(p.get('a'))))
    placed = []
    out = []
    for p in sigs:
        lo, hi = min(idx[p['a']], idx[p['b']]), max(idx[p['a']], idx[p['b']])
        lvl = 0
        while any(not (hi < q[0] or lo > q[1]) and lvl == q[2] for q in placed):
            lvl += 1
        placed.append((lo, hi, lvl))
        out.append((p, lvl))
    return out, (max(q[2] for q in placed) if placed else -1)


def _sig_headroom(hi, lo, n_levels, has_brackets, est_ph, fs_px):
    span = max(hi if hi is not None else 0.0, 0.0) - min(lo if lo is not None else 0.0, 0.0)
    if span <= 0:
        span = abs(hi or 0.0) or 1.0
    gap_px = 0.085 * est_ph
    if has_brackets:
        extra_px = fs_px * 1.35 + gap_px * (n_levels + 1) + 4.0
    else:
        extra_px = fs_px * 1.5 + 4.0
    return span * extra_px / max(24.0, est_ph), gap_px


def sig_sentence(sig, noun='bars'):
    if not sig or not sig.get('performed'):
        return ''
    alpha = float(sig.get('alpha') or 0.05)
    within = sig.get('structure') == 'within_series'
    s = '; significance: two-sided Welch t-tests on raw observations%s, %s-adjusted' % (' within each series' if within else '', sig.get('correction') or 'Holm')
    om = sig.get('omnibus') or {}
    if within:
        bits = []
        for ps in sig.get('per_series') or []:
            omp = ps.get('omnibus') or {}
            if not ps.get('performed') or not omp:
                continue
            if omp.get('method') == 'one_way_anova':
                bits.append('%s: one-way ANOVA F(%d, %d) = %.4g, p = %s, eta2 = %.2f' % (ps.get('series'), omp.get('df1'), omp.get('df2'), omp.get('F'), fmt_p(omp.get('p')), omp.get('eta2') or 0.0))
            elif omp.get('method') == 'welch_t':
                bits.append('%s: Welch t = %.4g, df = %.4g, p = %s' % (ps.get('series'), omp.get('statistic'), omp.get('df'), fmt_p(omp.get('p'))))
            elif omp.get('method') == 'kruskal_wallis':
                bits.append('%s: Kruskal-Wallis H(%d) = %.4g, p = %s' % (ps.get('series'), omp.get('df'), omp.get('H'), fmt_p(omp.get('p'))))
        if bits:
            s += '; omnibus per series: ' + '; '.join(bits[:3])
            if len(bits) > 3:
                s += ' +%d more in result.json' % (len(bits) - 3)
    elif om.get('method') == 'one_way_anova':
        s += '; omnibus one-way ANOVA F(%d, %d) = %.4g, p = %s, eta2 = %.2f' % (om.get('df1'), om.get('df2'), om.get('F'), fmt_p(om.get('p')), om.get('eta2') or 0.0)
    elif om.get('method') == 'welch_t':
        s += '; omnibus Welch t = %.4g, df = %.4g, p = %s' % (om.get('statistic'), om.get('df'), fmt_p(om.get('p')))
    elif om.get('method') == 'kruskal_wallis':
        s += '; omnibus Kruskal-Wallis H(%d) = %.4g, p = %s' % (om.get('df'), om.get('H'), fmt_p(om.get('p')))
    labfmt = (lambda x: str(x).replace('|', ' ')) if within else (lambda x: str(x))
    pairs = sig.get('pairs') or []
    sigp = [p for p in pairs if p.get('significant')]
    if sigp:
        shown = sigp[:3]
        s += '; %d of %d pairs significant (alpha = %s): ' % (len(sigp), len(pairs), fmt_p(alpha)) + ', '.join('%s vs %s %s' % (labfmt(p['a']), labfmt(p['b']), p['stars']) for p in shown)
        if len(sigp) > len(shown):
            s += ' +%d more in result.json' % (len(sigp) - len(shown))
    else:
        s += '; 0 of %d pairs significant (alpha = %s)' % (len(pairs), fmt_p(alpha))
    s += '; * p<%s, ** p<%s, *** p<%s adjusted; %s sharing a letter do not differ' % (fmt_p(alpha), fmt_p(alpha / 5.0), fmt_p(alpha / 100.0), noun)
    if sig.get('untested'):
        s += '; not tested (n < 3): ' + ', '.join(labfmt(g) for g in sig['untested'])
    return s


def chart_bar(cnv, spec, rect, pid, letter, header, rows, pcols):
    enc = spec.get('encoding') or {}
    opts = spec.get('options') or {}
    stats = spec.get('stats') or {}
    xcol = enc.get('x')
    ycol = enc.get('y')
    scol = wide_series(enc)
    ccol = enc.get('color') or enc.get('group')
    require_col(xcol, header, 'x')
    if scol:
        for sc in scol:
            require_col(sc, header, 'series')
        grouped = True
    else:
        require_col(ycol, header, 'y')
        grouped = bool(ccol)
        if grouped:
            require_col(ccol, header, 'color')
    aggregate = str(stats.get('aggregate') or 'mean').lower()
    err_kind = stats.get('error_bar', 'sd')
    err_kind = None if err_kind in (None, '', 'none') else str(err_kind).lower()
    if err_kind not in (None, 'sd', 'sem', 'ci95'):
        raise ChartError('stats.error_bar must be sd, sem, ci95 or none; got %r' % err_kind)
    cats, seriess, data, dropped, empty, _wide = bar_values(enc, rows)
    if not cats or not seriess or not data:
        raise ChartError('no valid (category, numeric value) rows for %s: x=%s y=%s' % (spec.get('chart'), xcol, ycol or (scol[0] if scol else '')))
    cats = sort_categories(cats, data, seriess, opts.get('sort', 'input'), aggregate)
    if grouped and opts.get('sort_series', 'input') == 'label':
        seriess = sorted(seriess)
    if len(seriess) > MAX_SERIES:
        raise ChartError('too many series for one colour scale (%d > %d): reduce categories or split into facet panels' % (len(seriess), MAX_SERIES))
    bars = []
    for c in cats:
        for s in seriess:
            cell = data.get((c, s))
            if not cell or not cell['values']:
                continue
            vals = cell['values']
            sm = vk_io.summarize(vals)
            m = agg_value(vals, aggregate)
            e = vk_io.error_magnitude(sm, err_kind) if err_kind else None
            bars.append({'cat': c, 'series': s, 'value': m, 'err': e, 'n': sm['n'], 'sd': sm['sd'], 'sem': sm['sem'], 'median': sm['median'], 'q1': sm['q1'], 'q3': sm['q3'], 'rows': cell['rows'], 'values': vals})
    if not bars:
        raise ChartError('no usable group means for bar chart')
    sig = None
    alpha = _sig_requested(spec)
    sig_labels = []
    if alpha is not None:
        if scol:
            buckets = OrderedDict((sr, (list(cats), {})) for sr in seriess)
            for b in bars:
                buckets[b['series']][1][b['cat']] = b['values']
            sig_labels = ['%s|%s' % (c, sr) for c in cats for sr in seriess]
            sig = vk_stats.compare_groups_within(seriess, buckets, alpha=alpha)
        else:
            sig_map = OrderedDict()
            for b in bars:
                lab = b['cat'] if not grouped else '%s|%s' % (b['cat'], b['series'])
                sig_map[lab] = b['values']
            sig_labels = list(sig_map.keys())
            sig = vk_stats.compare_groups(sig_labels, sig_map, alpha=alpha)
        if sig is None:
            sig = OrderedDict([('performed', False), ('reason', 'fewer than two groups with n >= 3; no significance test computed')])
    zero = bool(opts.get('zero_baseline', True))
    lo = None
    hi = None
    for b in bars:
        e = b['err'] or 0.0
        for v in (b['value'] - e, b['value'] + e):
            lo = v if lo is None else min(lo, v)
            hi = v if hi is None else max(hi, v)
    yscale_type = opts.get('y_scale', 'linear')
    if yscale_type == 'log' and lo is not None and lo <= 0:
        raise ChartError('log y axis requested but bars/error bars reach %s <= 0; bars encode length and cannot use a log axis' % lo)
    bracket_layout, bracket_max, sig_gap_px = [], -1, 0.0
    if sig and sig.get('performed'):
        bracket_layout, bracket_max = _sig_bracket_layout(sig.get('pairs') or [], sig_labels)
        if grouped or yscale_type == 'log':
            bracket_layout, bracket_max = [], -1
        fs_s0 = max(cnv.fpx * 0.95, 6.0 * 96.0 / 72.0)
        est_ph = max(24.0, rect['h'] * 0.62)
        head, sig_gap_px = _sig_headroom(hi, lo, max(bracket_max, 0) if bracket_layout else 0, bool(bracket_layout), est_ph, fs_s0)
        if yscale_type == 'log':
            hi = hi * 1.25
        else:
            hi = hi + head
            if lo < 0:
                lo = lo - head * 0.5
    ax = y_axis_setup(lo, hi, zero, yscale_type)
    legend = []
    if grouped:
        for i, s in enumerate(seriess):
            st = series_style(i)
            legend.append({'label': s, 'color': st['color'], 'hatch': st['hatch'] if i > 0 else None, 'shape': 'box'})
    else:
        legend.append({'label': error_label(err_kind, aggregate) if err_kind else ('Mean' if aggregate == 'mean' else aggregate.capitalize()), 'color': series_style(0)['color'], 'shape': 'box'})
    if err_kind:
        el = {'sd': '\u00b1 1 SD (error bar)', 'sem': '\u00b1 1 SEM (error bar)', 'ci95': '95% CI (error bar)'}[err_kind]
        legend.append({'label': el, 'color': '#222222', 'shape': 'errorbar'})
    xt, xunit = _title_for(spec, pcols, xcol, 'x')
    if scol:
        axy = (_axes_spec(spec).get('y') or {})
        if axy.get('label'):
            yt, yunit = _title_for(spec, pcols, ycol, 'y')
        else:
            yt, yunit = 'Value', None
    else:
        yt, yunit = _title_for(spec, pcols, ycol, 'y')
        yt = yt or ycol
    xt = xt or 'Category'
    lay = panel_layout(cnv, rect, cats, [lab for _, lab in ax['labels']], xt, yt, legend, 'band')
    xs = S.BandScale(cats, lay['x0'], lay['x1'], 0.74 if grouped else 0.58)
    ys = make_yscale(ax, lay['py0'], lay['py1'])
    xticks = [{'px': xs.center(i), 'label': c, 'value': c} for i, c in enumerate(cats)]
    draw_panel_header(cnv, rect, letter, opts.get('panel_title'))
    draw_frame(cnv, lay, pid, xticks, ytick_items(ax, ys), xt, yt, legend)
    ns = len(seriess)
    sub_w = xs.band / ns
    base_px = ys.lo if ax['type'] == 'log' else 0.0
    base_v = 0.0 if ax['type'] != 'log' else ax['lo']
    if ax['type'] != 'log' and not (ax['lo'] <= 0.0 <= ax['hi']):
        base_v = ax['lo'] if ax['lo'] > 0.0 else ax['hi']
    baseline_px = ys.map(base_v)
    used_colors = []
    for b in bars:
        ci = cats.index(b['cat'])
        si = seriess.index(b['series'])
        st = series_style(si)
        if st['color'] not in used_colors:
            used_colors.append(st['color'])
        bx = xs.left(ci) + si * sub_w
        bw = sub_w * (0.9 if ns > 1 else 1.0)
        bx += (sub_w - bw) / 2.0
        vpx = ys.map(b['value'])
        top = min(vpx, baseline_px)
        h = abs(baseline_px - vpx)
        extra = ' data-role="mark" data-panel="%s" data-series="%s" data-x="%s" data-y="%s" data-n="%d" data-err="%s"' % (pid, S.esc_attr(b['series']), S.esc_attr(b['cat']), nstr(b['value']), b['n'], nstr(b['err']) if b['err'] is not None else '')
        cnv.rect(bx, top, bw, h, fill=st['color'], stroke='#333333', sw=0.45, extra=extra)
        if ns > 1 and si > 0 and st['hatch']:
            cnv.ensure_hatch(st['hatch'])
            cnv.rect(bx, top, bw, h, fill='url(#%s)' % st['hatch'], stroke='none', sw=0, extra=' data-role="hatch" data-panel="%s"' % pid)
        y_hi = top
        y_lo = top + h
        if b['err'] is not None and b['err'] > 0:
            cx = bx + bw / 2.0
            y_hi = ys.map(b['value'] + b['err'])
            y_lo = ys.map(b['value'] - b['err'])
            cap = min(3.2, max(1.5, bw * 0.28))
            d = 'M %.2f %.2f V %.2f M %.2f %.2f H %.2f M %.2f %.2f H %.2f' % (cx, y_lo, y_hi, cx - cap, y_hi, cx + cap, cx - cap, y_lo, cx + cap)
            cnv.path(d, stroke='#1A1A1A', sw=0.9, extra=' data-role="errorbar" data-panel="%s" data-series="%s" data-x="%s" data-y="%s" data-err="%s" data-kind="%s"' % (pid, S.esc_attr(b['series']), S.esc_attr(b['cat']), nstr(b['value']), nstr(b['err']), err_kind))
        if opts.get('show_n', True):
            lab = 'n=%d' % b['n']
            fs_n = max(cnv.fpx * 0.78, 6.0 * 96.0 / 72.0)
            inside = h > fs_n * 1.7 and bw > S.est_text_w(lab, fs_n) + 2.0
            if inside:
                cnv.text(bx + bw / 2.0, baseline_px - 2.4, lab, size=fs_n, fill='#FFFFFF', extra=' data-role="n-label" data-panel="%s"' % pid)
            else:
                ty = (y_hi - 2.4) if b['value'] >= 0 else (y_lo + fs_n + 1.5)
                if lay['py0'] + fs_n <= ty <= lay['py1'] - 1.0:
                    cnv.text(bx + bw / 2.0, ty, lab, size=fs_n, fill='#333333', extra=' data-role="n-label" data-panel="%s"' % pid)
    if sig and sig.get('performed'):
        fs_s = max(cnv.fpx * 0.95, 6.0 * 96.0 / 72.0)
        letters = sig.get('letters') or {}
        gp = _sig_group_p(sig)
        for b in bars:
            lab = b['cat'] if not grouped else '%s|%s' % (b['cat'], b['series'])
            lt = letters.get(lab) or ''
            if not lt:
                continue
            ci = cats.index(b['cat'])
            si = seriess.index(b['series'])
            cxp = xs.left(ci) + (si + 0.5) * sub_w
            if b['value'] >= 0:
                yp = ys.map(b['value'] + (b['err'] or 0.0)) - fs_s * 0.5
            else:
                yp = ys.map(b['value'] - (b['err'] or 0.0)) + fs_s * 0.95
            cnv.text(cxp, yp, lt, size=fs_s, anchor='middle', fill='#111111', weight='bold', extra=' data-role="sig-letter" data-panel="%s" data-x="%s" data-letter="%s" data-p="%s"' % (pid, S.esc_attr(lab), S.esc_attr(lt), S.esc_attr(gp.get(lab) or '')))
        if bracket_layout and ax['type'] != 'log':
            for pr, lvl in bracket_layout:
                ia, ib = cats.index(pr['a']), cats.index(pr['b'])
                xa, xb = xs.center(min(ia, ib)), xs.center(max(ia, ib))
                ba = next(b for b in bars if b['cat'] == pr['a'])
                bb = next(b for b in bars if b['cat'] == pr['b'])
                top_px = min(ys.map(ba['value'] + (ba['err'] or 0.0)), ys.map(bb['value'] + (bb['err'] or 0.0)))
                yp = top_px - fs_s * 1.3 - sig_gap_px * (lvl + 1)
                d = 'M %.2f %.2f V %.2f H %.2f V %.2f' % (xa, yp + 3.0, yp, xb, yp + 3.0)
                cnv.path(d, stroke='#1A1A1A', sw=0.8, extra=' data-role="sig-bracket" data-panel="%s" data-a="%s" data-b="%s" data-stars="%s" data-p-adj="%s"' % (pid, S.esc_attr(pr['a']), S.esc_attr(pr['b']), S.esc_attr(pr['stars']), S.esc_attr(fmt_p(pr['p_adj']))))
                cnv.text((xa + xb) / 2.0, yp - 1.6, pr['stars'], size=fs_s * 0.92, anchor='middle', fill='#111111', extra=' data-role="sig-stars" data-panel="%s" data-a="%s" data-b="%s"' % (pid, S.esc_attr(pr['a']), S.esc_attr(pr['b'])))
    pmeta = OrderedDict([
        ('panel', pid), ('chart', 'grouped_bar' if grouped else 'bar'),
        ('encoding', ({'x': xcol, 'y': ycol, 'series': list(seriess)} if scol else {'x': xcol, 'y': ycol, 'color': ccol})),
        ('x', {'type': 'band', 'categories': cats, 'px': [lay['x0'], lay['x1']], 'band_ratio': 0.74 if grouped else 0.58}),
        ('y', {'type': ax['type'], 'min': ax['lo'], 'max': ax['hi'], 'px': [lay['py0'], lay['py1']], 'zero': ax['zero']}),
        ('series_list', seriess), ('aggregate', aggregate), ('error_bar', err_kind),
        ('n_source_rows', len(rows)), ('n_values', sum(b['n'] for b in bars)), ('dropped_rows', dropped),
        ('empty_cells', ['%s|%s' % k for k in empty]), ('unit_y', yunit), ('unit_x', xunit), ('palette', used_colors),
        ('stats', {'bars': [{'category': b['cat'], 'series': b['series'], 'n': b['n'], 'value': b['value'], 'err': b['err'], 'sd': b['sd'], 'sem': b['sem'], 'median': b['median']} for b in bars]}),
        ('notes', []),
    ])
    if sig is not None:
        pmeta['significance'] = sig
    return pmeta


def collect_xy(rows, xcol, ycol, ccol=None, is_date=False):
    '''Collect (x, y) points grouped by series; invalid rows are counted as dropped.'''
    series = OrderedDict()
    dropped = 0
    for idx, r in enumerate(rows):
        xr = r.get(xcol, '')
        yv = vk_io.parse_number(r.get(ycol, ''))
        if vk_io.is_missing(xr) or yv is None:
            dropped += 1
            continue
        if is_date:
            d = S.parse_day(xr)
            if d is None:
                dropped += 1
                continue
            xv = float(d)
            xkey = S.day_label(d)
        else:
            xv = vk_io.parse_number(xr)
            if xv is None:
                dropped += 1
                continue
            xkey = nstr(xv)
        s = 'all' if not ccol else (str(r.get(ccol, '')).strip() or 'NA')
        if s not in series:
            series[s] = []
        series[s].append({'x': xv, 'xkey': xkey, 'y': yv, 'row': idx})
    return series, dropped


def x_axis_setup(lo, hi, zero, scale_type, is_date=False, target=6):
    if is_date or scale_type == 'date':
        return date_axis(lo, hi, 5)
    if scale_type == 'log':
        if lo <= 0 or hi <= 0:
            raise ChartError('log x-axis needs strictly positive data; got min=%s max=%s' % (lo, hi))
        a_lo, a_hi, ticks, minors = S.log_bounds(lo, hi)
        return {'type': 'log', 'lo': a_lo, 'hi': a_hi, 'ticks': ticks, 'minors': minors, 'labels': [(t, S.log_label(t)) for t in ticks], 'step': None, 'zero': False}
    a_lo, a_hi, ticks, step = S.axis_bounds(lo, hi, zero, target)
    return {'type': 'linear', 'lo': a_lo, 'hi': a_hi, 'ticks': ticks, 'minors': [], 'labels': [(t, S.tick_label(t, step)) for t in ticks], 'step': step, 'zero': bool(zero)}


def make_xscale(ax, px0, px1):
    if ax['type'] == 'log':
        return S.LogScale(ax['lo'], ax['hi'], px0, px1)
    return S.LinearScale(ax['lo'], ax['hi'], px0, px1)


def x_axis_spec_ok(spec, pcols, xcol):
    xm = col_meta(pcols, xcol) or {}
    mode = ((spec.get('axes') or {}).get('x') or {}).get('scale')
    return bool(mode == 'date' or xm.get('kind') == 'datetime')


def chart_line(cnv, spec, rect, pid, letter, header, rows, pcols):
    enc = spec.get('encoding') or {}
    opts = spec.get('options') or {}
    xcol = enc.get('x')
    ycol = enc.get('y')
    ccol = enc.get('color') or enc.get('group')
    require_col(xcol, header, 'x')
    require_col(ycol, header, 'y')
    if ccol:
        require_col(ccol, header, 'color')
    xm = col_meta(pcols, xcol) or {}
    is_date = x_axis_spec_ok(spec, pcols, xcol)
    if xm.get('kind') == 'categorical' and not is_date:
        raise ChartError('line charts need an ordered x axis (date or numeric); column %r is categorical - use a bar or box chart instead' % xcol)
    series, dropped = collect_xy(rows, xcol, ycol, ccol, is_date)
    if not series:
        raise ChartError('no valid (x, y) points for line chart: x=%s y=%s' % (xcol, ycol))
    if len(series) > MAX_SERIES:
        raise ChartError('too many series for one colour scale (%d > %d): split into facet panels' % (len(series), MAX_SERIES))
    for s in series:
        series[s].sort(key=lambda p: (p['x'], p['row']))
    xs_all = [p['x'] for pts in series.values() for p in pts]
    ys_all = [p['y'] for pts in series.values() for p in pts]
    xax = x_axis_setup(min(xs_all), max(xs_all), False, opts.get('x_scale', 'linear'), is_date, 6)
    yax = y_axis_setup(min(ys_all), max(ys_all), bool(opts.get('zero_baseline', False)), opts.get('y_scale', 'linear'))
    xt, xunit = _title_for(spec, pcols, xcol, 'x')
    yt, yunit = _title_for(spec, pcols, ycol, 'y')
    xt = xt or ('Date' if is_date else xcol)
    yt = yt or ycol
    legend = []
    if ccol:
        for i, s in enumerate(series):
            st = series_style(i)
            legend.append({'label': s, 'color': st['color'], 'dash': st['dash'] or None, 'marker': st['marker'], 'shape': 'line'})
    else:
        st = series_style(0)
        legend.append({'label': opts.get('series_label') or yt, 'color': st['color'], 'marker': 'circle', 'shape': 'line'})
    xlabels = [lab for _, lab in xax['labels']]
    ylabels = [lab for _, lab in yax['labels']]
    lay = panel_layout(cnv, rect, xlabels, ylabels, xt, yt, legend, 'linear')
    xsc = make_xscale(xax, lay['x0'], lay['x1'])
    ysc = make_yscale(yax, lay['py0'], lay['py1'])
    xticks = [{'px': xsc.map(t), 'label': lab, 'value': (S.day_label(t) if is_date else nstr(t))} for t, lab in xax['labels']]
    xminors = [xsc.map(t) for t in xax.get('minors', [])]
    draw_panel_header(cnv, rect, letter, opts.get('panel_title'))
    draw_frame(cnv, lay, pid, xticks, ytick_items(yax, ysc), xt, yt, legend, xminors)
    total_pts = sum(len(v) for v in series.values())
    show_markers = bool(opts.get('markers', True)) and total_pts <= 120
    r = 2.3 if total_pts <= 60 else 1.5
    used_colors = []
    stats_series = []
    for si, s in enumerate(series):
        st = series_style(si) if ccol else series_style(0)
        if st['color'] not in used_colors:
            used_colors.append(st['color'])
        pts = series[s]
        d = ' '.join(('M' if k == 0 else 'L') + '%.2f %.2f' % (xsc.map(p['x']), ysc.map(p['y'])) for k, p in enumerate(pts))
        dash_attr = (' stroke-dasharray="%s"' % st['dash']) if (ccol and st['dash']) else ''
        cnv.path(d, stroke=st['color'], sw=1.35, extra=' data-role="series-line" data-panel="%s" data-series="%s" data-n="%d"%s' % (pid, S.esc_attr(s), len(pts), dash_attr))
        if show_markers:
            for p in pts:
                cnv.marker(st['marker'] if ccol else 'circle', xsc.map(p['x']), ysc.map(p['y']), r, fill=st['color'], stroke='#FFFFFF', sw=0.45, extra=' data-role="mark" data-panel="%s" data-series="%s" data-x="%s" data-y="%s" data-row="%d"' % (pid, S.esc_attr(s), S.esc_attr(p['xkey']), nstr(p['y']), p['row']))
        stats_series.append({'series': s, 'n': len(pts), 'x_min': min(p['x'] for p in pts), 'x_max': max(p['x'] for p in pts), 'y_min': min(p['y'] for p in pts), 'y_max': max(p['y'] for p in pts), 'rows': [p['row'] for p in pts]})
    notes = []
    if len(series) > 1:
        notes.append('Series are separated by colour AND marker shape/dash so they stay distinguishable in grayscale print.')
    pmeta = OrderedDict([
        ('panel', pid), ('chart', 'line'),
        ('encoding', {'x': xcol, 'y': ycol, 'color': ccol}),
        ('x', {'type': xax['type'], 'min': xax['lo'], 'max': xax['hi'], 'px': [lay['x0'], lay['x1']], 'is_date': is_date}),
        ('y', {'type': yax['type'], 'min': yax['lo'], 'max': yax['hi'], 'px': [lay['py0'], lay['py1']], 'zero': yax['zero']}),
        ('series_list', list(series.keys())), ('n_points', total_pts), ('n_source_rows', len(rows)), ('dropped_rows', dropped),
        ('markers_shown', show_markers), ('unit_y', yunit), ('unit_x', xunit), ('palette', used_colors),
        ('stats', {'series': stats_series}), ('notes', notes),
    ])
    return pmeta


def chart_scatter(cnv, spec, rect, pid, letter, header, rows, pcols):
    enc = spec.get('encoding') or {}
    opts = spec.get('options') or {}
    xcol = enc.get('x')
    ycol = enc.get('y')
    ccol = enc.get('color') or enc.get('group')
    require_col(xcol, header, 'x')
    require_col(ycol, header, 'y')
    if ccol:
        require_col(ccol, header, 'color')
    is_date = x_axis_spec_ok(spec, pcols, xcol)
    series, dropped = collect_xy(rows, xcol, ycol, ccol, is_date)
    if not series:
        raise ChartError('no valid (x, y) points for scatter: x=%s y=%s' % (xcol, ycol))
    if len(series) > MAX_SERIES:
        raise ChartError('too many colour groups (%d > %d): split into facet panels' % (len(series), MAX_SERIES))
    for s in series:
        series[s].sort(key=lambda p: (p['x'], p['row']))
    xs_all = [p['x'] for pts in series.values() for p in pts]
    ys_all = [p['y'] for pts in series.values() for p in pts]
    xax = x_axis_setup(min(xs_all), max(xs_all), bool(opts.get('zero_x', False)), opts.get('x_scale', 'linear'), is_date, 6)
    do_reg = bool(opts.get('regression', True))
    fits = {}
    fit_ys = []
    if do_reg:
        for s in series:
            pts = series[s]
            if len(pts) >= 3:
                xs = [p['x'] for p in pts]
                ys = [p['y'] for p in pts]
                lr = vk_io.linreg(xs, ys)
                if lr is not None:
                    r = vk_io.pearson(xs, ys)
                    rho = vk_io.spearman(xs, ys)
                    fits[s] = {'r': r, 'rho': rho, 'slope': lr['slope'], 'intercept': lr['intercept'], 'n': len(pts), 'x_min': min(xs), 'x_max': max(xs)}
                    for xv in (min(xs), max(xs)):
                        fit_ys.append(lr['intercept'] + lr['slope'] * xv)
    yax = y_axis_setup(min(ys_all + fit_ys), max(ys_all + fit_ys), bool(opts.get('zero_baseline', False)), opts.get('y_scale', 'linear'))
    xt, xunit = _title_for(spec, pcols, xcol, 'x')
    yt, yunit = _title_for(spec, pcols, ycol, 'y')
    xt = xt or ('Date' if is_date else xcol)
    yt = yt or ycol
    legend = []
    if ccol:
        for i, s in enumerate(series):
            st = series_style(i)
            legend.append({'label': s, 'color': st['color'], 'marker': st['marker'], 'shape': 'marker'})
    else:
        legend.append({'label': opts.get('series_label') or yt, 'color': series_style(0)['color'], 'marker': 'circle', 'shape': 'marker'})
    if fits:
        legend.append({'label': 'OLS fit', 'color': '#444444', 'shape': 'line'})
    xlabels = [lab for _, lab in xax['labels']]
    ylabels = [lab for _, lab in yax['labels']]
    lay = panel_layout(cnv, rect, xlabels, ylabels, xt, yt, legend, 'linear')
    xsc = make_xscale(xax, lay['x0'], lay['x1'])
    ysc = make_yscale(yax, lay['py0'], lay['py1'])
    xticks = [{'px': xsc.map(t), 'label': lab, 'value': (S.day_label(t) if is_date else nstr(t))} for t, lab in xax['labels']]
    xminors = [xsc.map(t) for t in xax.get('minors', [])]
    draw_panel_header(cnv, rect, letter, opts.get('panel_title'))
    draw_frame(cnv, lay, pid, xticks, ytick_items(yax, ysc), xt, yt, legend, xminors)
    names = list(series.keys())
    for s, f in fits.items():
        st = series_style(names.index(s)) if ccol else series_style(0)
        xa = max(f['x_min'], xax['lo'])
        xb = min(f['x_max'], xax['hi'])
        if xb > xa:
            seg = 24
            d = ''
            for k in range(seg + 1):
                xv = xa + (xb - xa) * k / seg
                d += ('M' if k == 0 else 'L') + '%.2f %.2f' % (xsc.map(xv), ysc.map(f['intercept'] + f['slope'] * xv))
            cnv.path(d, stroke=st['color'], sw=1.25, extra=' data-role="fit-line" data-panel="%s" data-series="%s" data-slope="%s" data-intercept="%s" data-r="%s"' % (pid, S.esc_attr(s), nstr(f['slope']), nstr(f['intercept']), nstr(f['r']) if f['r'] is not None else ''))
    total_pts = sum(len(v) for v in series.values())
    r_mark = 2.5 if total_pts <= 150 else 1.7
    pts_meta = []
    stats_series = []
    used_colors = []
    for si, s in enumerate(names):
        st = series_style(si) if ccol else series_style(0)
        if st['color'] not in used_colors:
            used_colors.append(st['color'])
        for p in series[s]:
            cnv.marker(st['marker'] if ccol else 'circle', xsc.map(p['x']), ysc.map(p['y']), r_mark, fill=st['color'], stroke='#FFFFFF', sw=0.4, extra=' data-role="mark" data-panel="%s" data-series="%s" data-x="%s" data-y="%s" data-row="%d"' % (pid, S.esc_attr(s), S.esc_attr(p['xkey']), nstr(p['y']), p['row']))
            pts_meta.append({'series': s, 'x': p['xkey'], 'y': p['y'], 'row': p['row']})
        f = fits.get(s) or {}
        stats_series.append({'series': s, 'n': len(series[s]), 'r': f.get('r'), 'rho': f.get('rho'), 'slope': f.get('slope'), 'intercept': f.get('intercept'), 'x_min': min(p['x'] for p in series[s]), 'x_max': max(p['x'] for p in series[s]), 'y_min': min(p['y'] for p in series[s]), 'y_max': max(p['y'] for p in series[s]), 'rows': [p['row'] for p in series[s]]})
    ann = []
    for si, s in enumerate(names):
        f = fits.get(s)
        col = (series_style(si) if ccol else series_style(0))['color']
        if f:
            lab = ('r = %.2f, n = %d' % (f['r'], f['n'])) if f['r'] is not None else ('r n/a, n = %d' % f['n'])
            ann.append(((s + ': ' + lab) if ccol else lab, col))
        elif len(series[s]) < 3:
            ann.append(((s + ': n < 3, no fit') if ccol else 'n < 3: no fit', '#333333'))
    for k, (lab, col) in enumerate(ann[:4]):
        cnv.text(lay['x0'] + 5.0, lay['py0'] + lay['fs_tick'] * 1.3 * (k + 1) + 1.0, lab, size=lay['fs_tick'], anchor='start', fill=col, extra=' data-role="annotation" data-panel="%s"' % pid)
    notes = []
    if total_pts > 150:
        notes.append('n = %d points: markers overlap; consider faceting or fewer categories.' % total_pts)
    if opts.get('x_scale') == 'log' or opts.get('y_scale') == 'log':
        notes.append('log axis used: tick labels are original values, spacing is logarithmic.')
    pmeta = OrderedDict([
        ('panel', pid), ('chart', 'scatter'),
        ('encoding', {'x': xcol, 'y': ycol, 'color': ccol}),
        ('x', {'type': xax['type'], 'min': xax['lo'], 'max': xax['hi'], 'px': [lay['x0'], lay['x1']], 'is_date': is_date}),
        ('y', {'type': yax['type'], 'min': yax['lo'], 'max': yax['hi'], 'px': [lay['py0'], lay['py1']], 'zero': yax['zero']}),
        ('series_list', names), ('n_points', total_pts), ('n_source_rows', len(rows)), ('dropped_rows', dropped),
        ('unit_x', xunit), ('unit_y', yunit), ('palette', used_colors),
        ('stats', {'series': stats_series, 'points': pts_meta}), ('notes', notes),
    ])
    return pmeta


def box_stats(vals):
    s = vk_io.summarize(vals)
    q1 = s['q1']
    q3 = s['q3']
    iqr = q3 - q1
    lo_f = q1 - 1.5 * iqr
    hi_f = q3 + 1.5 * iqr
    inside = [v for v in vals if lo_f <= v <= hi_f]
    ws_lo = min(inside) if inside else q1
    ws_hi = max(inside) if inside else q3
    outs = sorted(v for v in vals if v < lo_f or v > hi_f)
    return {'n': s['n'], 'min': s['min'], 'max': s['max'], 'q1': q1, 'median': s['median'], 'q3': q3, 'iqr': iqr, 'ws_lo': ws_lo, 'ws_hi': ws_hi, 'outliers': outs, 'mean': s['mean'], 'sd': s['sd'], 'vals': list(vals)}


def chart_box(cnv, spec, rect, pid, letter, header, rows, pcols):
    enc = spec.get('encoding') or {}
    opts = spec.get('options') or {}
    xcol = enc.get('x')
    ycol = enc.get('y')
    ccol = enc.get('color') or enc.get('group')
    require_col(xcol, header, 'x')
    require_col(ycol, header, 'y')
    if ccol:
        require_col(ccol, header, 'color')
    cats, seriess, data, dropped, empty = grouped_values(rows, xcol, ycol, ccol)
    if not cats or not data:
        raise ChartError('no valid (group, numeric value) rows for box plot: x=%s y=%s' % (xcol, ycol))
    if len(seriess) > 4:
        raise ChartError('too many box series (%d > 4): use facet panels or fewer groups' % len(seriess))
    cats = sort_categories(cats, data, seriess, opts.get('sort', 'input'), 'median')
    boxes = []
    for c in cats:
        for s in seriess:
            cell = data.get((c, s))
            if not cell or not cell['values']:
                continue
            b = box_stats(cell['values'])
            b['cat'] = c
            b['series'] = s
            b['rows'] = cell['rows']
            boxes.append(b)
    if not boxes:
        raise ChartError('no usable groups for box plot')
    sig = None
    alpha = _sig_requested(spec)
    if alpha is not None:
        sig_map = OrderedDict()
        for b in boxes:
            lab = '%s|%s' % (b['cat'], b['series']) if ccol else b['cat']
            sig_map[lab] = list(b.get('vals') or [])
        sig = vk_stats.compare_groups(list(sig_map.keys()), sig_map, alpha=alpha)
        if sig is None:
            sig = OrderedDict([('performed', False), ('reason', 'fewer than two groups with n >= 3; no significance test computed')])
    ylo = min(b['min'] for b in boxes)
    yhi = max(b['max'] for b in boxes)
    if sig and sig.get('performed'):
        fs_s0 = max(cnv.fpx * 0.95, 6.0 * 96.0 / 72.0)
        est_ph = max(24.0, rect['h'] * 0.62)
        head, _gp = _sig_headroom(yhi, ylo, 0, False, est_ph, fs_s0)
        yhi = yhi + head
        if ylo < 0:
            ylo = ylo - head * 0.5
    yax = y_axis_setup(ylo, yhi, bool(opts.get('zero_baseline', False)), opts.get('y_scale', 'linear'))
    xt, xunit = _title_for(spec, pcols, xcol, 'x')
    yt, yunit = _title_for(spec, pcols, ycol, 'y')
    xt = xt or 'Group'
    yt = yt or ycol
    legend = []
    if ccol:
        for i, s in enumerate(seriess):
            st = series_style(i)
            legend.append({'label': s, 'color': st['color'], 'hatch': st['hatch'] if i > 0 else None, 'shape': 'box'})
    legend.append({'label': 'median', 'shape': 'line', 'color': '#1A1A1A'})
    legend.append({'label': 'box: IQR (Q1-Q3)', 'shape': 'box', 'color': '#FFFFFF'})
    legend.append({'label': 'whisker: 1.5\u00d7IQR', 'shape': 'errorbar', 'color': '#222222'})
    legend.append({'label': 'outlier', 'shape': 'marker', 'marker': 'circle', 'fill': '#FFFFFF', 'color': '#222222'})
    lay = panel_layout(cnv, rect, cats, [lab for _, lab in yax['labels']], xt, yt, legend, 'band')
    xs = S.BandScale(cats, lay['x0'], lay['x1'], 0.78)
    ysc = make_yscale(yax, lay['py0'], lay['py1'])
    xticks = [{'px': xs.center(i), 'label': c, 'value': c} for i, c in enumerate(cats)]
    draw_panel_header(cnv, rect, letter, opts.get('panel_title'))
    draw_frame(cnv, lay, pid, xticks, ytick_items(yax, ysc), xt, yt, legend)
    ns = len(seriess)
    sub_w = xs.band / ns
    total_vals = sum(b['n'] for b in boxes)
    jitter = bool(opts.get('jitter_points', True)) and total_vals <= 300
    used_colors = []
    for b in boxes:
        ci = cats.index(b['cat'])
        si = seriess.index(b['series']) if ccol else 0
        stl = series_style(si) if ccol else series_style(0)
        if stl['color'] not in used_colors:
            used_colors.append(stl['color'])
        cx = xs.left(ci) + si * sub_w + sub_w / 2.0
        bw = sub_w * (0.52 if ns > 1 else 0.4)
        if jitter:
            for k, v in enumerate(b['vals']):
                j = ((k * 0.6180339887 + 0.5) % 1.0) - 0.5
                cnv.add('<circle cx="%.2f" cy="%.2f" r="1.1" fill="%s" stroke="none" data-role="rawpoint" data-panel="%s" data-x="%s" data-y="%s"/>' % (cx + j * bw * 1.2, ysc.map(v), stl['color'], pid, S.esc_attr(b['cat']), nstr(v)))
        y_hi = ysc.map(b['ws_hi'])
        y_lo = ysc.map(b['ws_lo'])
        y_q3 = ysc.map(b['q3'])
        y_q1 = ysc.map(b['q1'])
        y_med = ysc.map(b['median'])
        cap = max(1.6, bw * 0.32)
        d = 'M %.2f %.2f V %.2f M %.2f %.2f H %.2f M %.2f %.2f V %.2f M %.2f %.2f H %.2f' % (cx, y_q3, y_hi, cx - cap, y_hi, cx + cap, cx, y_q1, y_lo, cx - cap, y_lo, cx + cap)
        cnv.path(d, stroke='#222222', sw=0.85, extra=' data-role="whisker" data-panel="%s" data-series="%s" data-x="%s" data-lo="%s" data-hi="%s"' % (pid, S.esc_attr(b['series']), S.esc_attr(b['cat']), nstr(b['ws_lo']), nstr(b['ws_hi'])))
        cnv.rect(cx - bw / 2.0, y_q3, bw, max(0.8, y_q1 - y_q3), fill=stl['color'], stroke='#222222', sw=0.6, extra=' data-role="box" data-panel="%s" data-series="%s" data-x="%s" data-q1="%s" data-median="%s" data-q3="%s" data-n="%d"' % (pid, S.esc_attr(b['series']), S.esc_attr(b['cat']), nstr(b['q1']), nstr(b['median']), nstr(b['q3']), b['n']))
        if ns > 1 and si > 0 and stl['hatch']:
            cnv.ensure_hatch(stl['hatch'])
            cnv.rect(cx - bw / 2.0, y_q3, bw, max(0.8, y_q1 - y_q3), fill='url(#%s)' % stl['hatch'], stroke='none', sw=0, extra=' data-role="hatch" data-panel="%s"' % pid)
        cnv.line(cx - bw / 2.0, y_med, cx + bw / 2.0, y_med, stroke='#1A1A1A', sw=1.3, extra=' data-role="median" data-panel="%s" data-series="%s" data-x="%s" data-median="%s"' % (pid, S.esc_attr(b['series']), S.esc_attr(b['cat']), nstr(b['median'])))
        for v in b['outliers']:
            cnv.add('<circle cx="%.2f" cy="%.2f" r="1.9" fill="#FFFFFF" stroke="#222222" stroke-width="0.7" data-role="outlier" data-panel="%s" data-series="%s" data-x="%s" data-y="%s"/>' % (cx, ysc.map(v), pid, S.esc_attr(b['series']), S.esc_attr(b['cat']), nstr(v)))
    if sig and sig.get('performed'):
        fs_s = max(cnv.fpx * 0.95, 6.0 * 96.0 / 72.0)
        letters = sig.get('letters') or {}
        gp = _sig_group_p(sig)
        for b in boxes:
            lab = '%s|%s' % (b['cat'], b['series']) if ccol else b['cat']
            lt = letters.get(lab) or ''
            if not lt:
                continue
            ci = cats.index(b['cat'])
            si = seriess.index(b['series']) if ccol else 0
            cxp = xs.left(ci) + si * sub_w + sub_w / 2.0
            yp = ysc.map(b['ws_hi']) - fs_s * 0.55
            cnv.text(cxp, yp, lt, size=fs_s, anchor='middle', fill='#111111', weight='bold', extra=' data-role="sig-letter" data-panel="%s" data-x="%s" data-letter="%s" data-p="%s"' % (pid, S.esc_attr(lab), S.esc_attr(lt), S.esc_attr(gp.get(lab) or '')))
    pmeta = OrderedDict([
        ('panel', pid), ('chart', 'box'),
        ('encoding', {'x': xcol, 'y': ycol, 'color': ccol}),
        ('x', {'type': 'band', 'categories': cats, 'px': [lay['x0'], lay['x1']], 'band_ratio': 0.78}),
        ('y', {'type': yax['type'], 'min': yax['lo'], 'max': yax['hi'], 'px': [lay['py0'], lay['py1']], 'zero': yax['zero']}),
        ('series_list', seriess), ('n_source_rows', len(rows)), ('n_values', total_vals), ('dropped_rows', dropped),
        ('unit_y', yunit), ('unit_x', xunit), ('palette', used_colors), ('jitter_points', jitter),
        ('stats', {'boxes': [{'category': b['cat'], 'series': b['series'], 'n': b['n'], 'min': b['min'], 'q1': b['q1'], 'median': b['median'], 'q3': b['q3'], 'max': b['max'], 'iqr': b['iqr'], 'ws_lo': b['ws_lo'], 'ws_hi': b['ws_hi'], 'outliers': b['outliers']} for b in boxes]}),
        ('notes', ['Whiskers extend to the most extreme values within 1.5 x IQR; values beyond are drawn as outliers.']),
    ])
    if sig is not None:
        pmeta['significance'] = sig
    return pmeta


def choose_bins(vals, requested=None):
    vals = sorted(vals)
    n = len(vals)
    lo, hi = vals[0], vals[-1]
    if hi <= lo:
        return 1, lo - 0.5, hi + 0.5, 'degenerate (single distinct value)'
    if requested:
        return max(1, min(200, int(requested))), lo, hi, 'user-specified'
    s = vk_io.summarize(vals)
    iqr = s['q3'] - s['q1']
    k = 0
    rule = ''
    if iqr > 0:
        w = 2.0 * iqr / (n ** (1.0 / 3.0))
        if w > 0:
            k = int(math.ceil((hi - lo) / w))
            rule = 'Freedman-Diaconis'
    if k < 5 or k > 40 or iqr <= 0:
        k = int(math.ceil(math.log2(n) + 1)) if n > 1 else 1
        rule = 'Sturges' + ('' if iqr > 0 else ' (IQR = 0)')
    k = max(3, min(40, k)) if n >= 3 else max(1, n)
    return k, lo, hi, rule


def histogram_counts(vals, k, lo, hi):
    width = (hi - lo) / float(k)
    counts = [0] * k
    for v in vals:
        i = int((v - lo) / width)
        i = max(0, min(k - 1, i))
        counts[i] += 1
    edges = [lo + i * width for i in range(k + 1)]
    return edges, counts, width


def int_ticks(ymax, target=6):
    step = max(1, int(math.ceil(S.nice_step(max(1.0, float(ymax)), target) - 1e-9)))
    top = int(math.ceil(ymax / float(step)) * step)
    ticks = [float(t) for t in range(0, top + 1, step)]
    return float(top), ticks, float(step)


def chart_histogram(cnv, spec, rect, pid, letter, header, rows, pcols):
    enc = spec.get('encoding') or {}
    opts = spec.get('options') or {}
    vcol = enc.get('y') or enc.get('x')
    require_col(vcol, header, 'y' if enc.get('y') else 'x')
    vals = []
    dropped = 0
    for r in rows:
        v = vk_io.parse_number(r.get(vcol, ''))
        if v is None:
            dropped += 1
        else:
            vals.append(v)
    if not vals:
        raise ChartError('no numeric values for histogram in column %r' % vcol)
    k, lo, hi, rule = choose_bins(vals, opts.get('bins'))
    edges, counts, width = histogram_counts(vals, k, lo, hi)
    sm = vk_io.summarize(vals)
    ticks = []
    xstep = None
    for target in (6, 5, 4, 3):
        ticks, xstep = S.linear_ticks_in(lo, hi, target)
        if len(ticks) >= 3:
            break
    if len(ticks) < 3:
        ticks = [lo, (lo + hi) / 2.0, hi]
        xstep = (hi - lo) / 2.0
    xax = {'type': 'linear', 'lo': lo, 'hi': hi, 'ticks': ticks, 'labels': [(t, S.tick_label(t, xstep)) for t in ticks], 'step': xstep}
    top, yticks, ystep = int_ticks(max(counts))
    yax = {'type': 'linear', 'lo': 0.0, 'hi': top, 'ticks': yticks, 'minors': [], 'labels': [(t, '%d' % int(t)) for t in yticks], 'step': ystep, 'zero': True}
    xt, xunit = _title_for(spec, pcols, vcol, 'x')
    yt = opts.get('y_label') or 'Count'
    xt = xt or vcol
    legend = [{'label': 'bin width = %s' % nstr(width), 'color': series_style(0)['color'], 'shape': 'box'}]
    lay = panel_layout(cnv, rect, [lab for _, lab in xax['labels']], [lab for _, lab in yax['labels']], xt, yt, legend, 'linear')
    xsc = S.LinearScale(lo, hi, lay['x0'], lay['x1'])
    ysc = make_yscale(yax, lay['py0'], lay['py1'])
    xticks = [{'px': xsc.map(t), 'label': lab, 'value': nstr(t)} for t, lab in xax['labels']]
    draw_panel_header(cnv, rect, letter, opts.get('panel_title'))
    draw_frame(cnv, lay, pid, xticks, ytick_items(yax, ysc), xt, yt, legend)
    color = series_style(0)['color']
    base = ysc.map(0.0)
    for i, c in enumerate(counts):
        if c <= 0:
            continue
        bx0 = xsc.map(edges[i])
        bx1 = xsc.map(edges[i + 1])
        yv = ysc.map(c)
        cnv.rect(bx0 + 0.15, yv, max(0.5, bx1 - bx0 - 0.3), max(0.5, base - yv), fill=color, stroke='#FFFFFF', sw=0.4, extra=' data-role="mark" data-panel="%s" data-series="count" data-x="%s" data-y="%s" data-w="%s"' % (pid, nstr((edges[i] + edges[i + 1]) / 2.0), nstr(c), nstr(width)))
    pmeta = OrderedDict([
        ('panel', pid), ('chart', 'histogram'),
        ('encoding', {'x': vcol, 'y': None}),
        ('x', {'type': 'linear', 'min': lo, 'max': hi, 'px': [lay['x0'], lay['x1']]}),
        ('y', {'type': 'linear', 'min': 0.0, 'max': top, 'px': [lay['py0'], lay['py1']], 'zero': True}),
        ('n_values', len(vals)), ('n_source_rows', len(rows)), ('dropped_rows', dropped), ('unit_x', xunit), ('unit_y', None),
        ('palette', [color]),
        ('bins', {'edges': edges, 'counts': counts, 'width': width, 'rule': rule, 'k': k}),
        ('stats', {'n': sm['n'], 'mean': sm['mean'], 'sd': sm['sd'], 'min': sm['min'], 'q1': sm['q1'], 'median': sm['median'], 'q3': sm['q3'], 'max': sm['max']}),
        ('notes', ['Bins are half-open [lower, upper); the last bin is closed on the right. %d of %d values counted; mean = %s, median = %s.' % (sum(counts), len(vals), nstr(sm['mean']), nstr(sm['median']))]),
    ])
    return pmeta


def corr_matrix(rows, fields):
    vecs = {}
    for f in fields:
        vecs[f] = [vk_io.parse_number(r.get(f, '')) for r in rows]
    mat = []
    nmat = []
    for a in fields:
        row = []
        nrow = []
        for b in fields:
            pairs = [(x, y) for x, y in zip(vecs[a], vecs[b]) if x is not None and y is not None]
            if a == b:
                row.append(1.0 if len(pairs) >= 2 else None)
            else:
                row.append(vk_io.pearson([p[0] for p in pairs], [p[1] for p in pairs]))
            nrow.append(len(pairs))
        mat.append(row)
        nmat.append(nrow)
    return vecs, mat, nmat


def heatmap_fields(spec, pcols):
    opts = spec.get('options') or {}
    fields = opts.get('fields')
    if not fields:
        fields = [c['name'] for c in col_list(pcols) if c['kind'] == 'numeric' and not c.get('id_like')]
    return list(fields)


def _heatmap_labels(fields, fs_tick, max_px):
    """Display labels for a heatmap: trailing bracketed units dropped when unambiguous, else full names; truncated to max_px."""
    out = [S.short_label(f, 32) for f in fields]
    if len(set(out)) != len(out):
        out = list(fields)
    res = []
    for l in out:
        t = l
        while len(t) > 4 and S.est_text_w(t, fs_tick) > max_px:
            t = t[:-2].rstrip() + chr(0x2026)
        res.append(t)
    return res


def chart_heatmap_corr(cnv, spec, rect, pid, letter, header, rows, pcols):
    opts = spec.get('options') or {}
    fields = heatmap_fields(spec, pcols)
    if len(fields) < 2:
        raise ChartError('correlation heatmap needs at least 2 numeric columns; found %d (%s)' % (len(fields), ', '.join(fields)))
    if len(fields) > 16:
        raise ChartError('too many variables for one heatmap (%d > 16): select a subset with options.fields' % len(fields))
    for f in fields:
        require_col(f, header, 'fields')
    vecs, mat, nmat = corr_matrix(rows, fields)
    n_cols = len(fields)
    maxabs = max([abs(v) for row in mat for v in row if v is not None] or [0.0])
    lim = float(opts.get('limit') or min(1.0, max(0.2, math.ceil(maxabs * 10.0 - 1e-9) / 10.0)))
    off_ns = [nmat[i][j] for i in range(n_cols) for j in range(i + 1, n_cols)]
    fpx = cnv.fpx
    fs_tick = max(fpx * 0.92, 6.0 * 96.0 / 72.0)
    fs_title = fpx * 1.0
    top = fpx * 1.3 + 4.0
    cb_ticks_px = [('0' if abs(v) < 1e-12 else '%.2f' % v) for v in (-lim, -lim / 2.0, 0.0, lim / 2.0, lim)]
    cb_lab_w = max(S.est_text_w(t, fs_tick * 0.92) for t in cb_ticks_px)
    cb_title = opts.get('colorbar_label') or 'Pearson r'
    right = 9.0 + max(12.0 + cb_lab_w, S.est_text_w(cb_title, fs_tick * 0.95)) + 3.0
    labels, maxw, avail_w, avail_h, bottom = None, 0.0, 0.0, 0.0, 0.0
    left = 0.0
    for max_px in (None, 240.0, 190.0, 150.0, 115.0, 86.0, 62.0, 44.0):
        labels = _heatmap_labels(fields, fs_tick, max_px or 1e6)
        maxw = max(S.est_text_w(l, fs_tick) for l in labels)
        left = fs_title * 1.5 + 3.0 + maxw + 8.0
        bottom = 6.5 + maxw * 0.60 + fs_tick * 0.9 + 4.0 + fs_title * 1.45 + 3.0
        avail_w = rect['w'] - left - right
        avail_h = rect['h'] - top - bottom
        if avail_w >= n_cols * 9.0 and avail_h >= n_cols * 9.0:
            break
    if avail_w < n_cols * 4.0 or avail_h < n_cols * 4.0:
        raise ChartError('canvas too small for a %d x %d heatmap: available %.0f x %.0f px after labels and colour bar; use the 183 mm double-column canvas' % (n_cols, n_cols, max(0.0, avail_w), max(0.0, avail_h)))
    size = min(avail_w, avail_h) / float(n_cols)
    cx0 = rect['x'] + left
    cx1 = rect['x'] + rect['w'] - right
    cy0 = rect['y'] + top
    cy1 = rect['y'] + rect['h'] - bottom
    ox = (cx0 + cx1) / 2.0 - size * n_cols / 2.0
    oy = (cy0 + cy1) / 2.0 - size * n_cols / 2.0
    ox = max(cx0, min(ox, cx1 - size * n_cols))
    oy = max(cy0, min(oy, cy1 - size * n_cols))
    draw_panel_header(cnv, rect, letter, opts.get('panel_title'))
    cnv.rect(ox, oy, size * n_cols, size * n_cols, fill='#FFFFFF', stroke='#333333', sw=0.7, extra=' data-role="plot-bg" data-panel="%s"' % pid)
    fs_cell = max(6.0 * 96.0 / 72.0, min(fs_tick * 0.95, size * 0.34))
    for i, rf in enumerate(fields):
        for j, cf in enumerate(fields):
            r = mat[i][j]
            fill = '#DDDDDD' if r is None else S.diverging_color(r / lim)
            x = ox + j * size
            y = oy + i * size
            cnv.rect(x, y, size, size, fill=fill, stroke='#FFFFFF', sw=0.7, extra=' data-role="cell" data-panel="%s" data-x="%s" data-y="%s" data-r="%s" data-n="%d"' % (pid, S.esc_attr(cf), S.esc_attr(rf), (nstr(r) if r is not None else ''), nmat[i][j]))
            lab = 'NA' if r is None else '%.2f' % r
            dark = (r is None) or abs(r / lim) <= 0.62
            cnv.text(x + size / 2.0, y + size / 2.0 + fs_cell * 0.33, lab, size=fs_cell, fill=('#111111' if dark else '#FFFFFF'), extra=' data-role="cell-label" data-panel="%s"' % pid)
        cnv.text(ox - 4.0, oy + (i + 0.5) * size + fs_tick * 0.33, labels[i], size=fs_tick, anchor='end', extra=' data-role="tick-label" data-axis="y" data-value="%s" data-panel="%s"' % (S.esc_attr(rf), pid))
    for j, cf in enumerate(fields):
        xx = ox + (j + 0.5) * size + 1.6
        ylab = oy + size * n_cols + 6.5
        cnv.text(xx, ylab, labels[j], size=fs_tick, anchor='end', rotate=-35.0, extra=' data-role="tick-label" data-axis="x" data-value="%s" data-panel="%s"' % (S.esc_attr(cf), pid))
    xtitle = opts.get('x_label') or 'Variable'
    ytitle = opts.get('y_label') or 'Variable'
    cnv.text(ox + size * n_cols / 2.0, oy + size * n_cols + bottom - 2.0, xtitle, size=fs_title, anchor='middle', extra=' data-role="axis-title" data-axis="x" data-panel="%s"' % pid)
    cnv.text(rect['x'] + fs_title * 0.95, oy + size * n_cols / 2.0, ytitle, size=fs_title, anchor='middle', rotate=-90.0, extra=' data-role="axis-title" data-axis="y" data-panel="%s"' % pid)
    stops = ''.join('<stop offset="%.3f" stop-color="%s"/>' % (k / float(len(S.DIVERGING) - 1), c) for k, c in enumerate(S.DIVERGING))
    cnv.ensure_def('<linearGradient id="cbar" x1="0" y1="1" x2="0" y2="0">%s</linearGradient>' % stops)
    cbx = ox + size * n_cols + 9.0
    cbh = size * n_cols * 0.82
    cby = oy + (size * n_cols - cbh) / 2.0
    cbw = 9.0
    cnv.rect(cbx, cby, cbw, cbh, fill='url(#cbar)', stroke='#333333', sw=0.6, extra=' data-role="colorbar" data-panel="%s" data-min="%s" data-max="%s"' % (pid, nstr(-lim), nstr(lim)))
    cb_ticks = [-lim, -lim / 2.0, 0.0, lim / 2.0, lim]
    for v in cb_ticks:
        py = cby + cbh - (v + lim) / (2.0 * lim) * cbh
        cnv.text(cbx + cbw + 3.0, py + fs_tick * 0.33, ('0' if abs(v) < 1e-12 else '%.2f' % v), size=fs_tick * 0.92, anchor='start', extra=' data-role="colorbar-label" data-panel="%s" data-value="%s"' % (pid, nstr(v)))
    cnv.text(cbx, cby - 4.0, cb_title, size=fs_tick * 0.95, anchor='start', extra=' data-role="colorbar-title" data-panel="%s"' % pid)
    notes = ['Colour encodes Pearson r, clipped to [-%s, %s]; exact values are printed in every cell.' % (nstr(lim), nstr(lim))]
    if labels != fields:
        notes.append('Axis tick labels abbreviate long column names (trailing bracketed units dropped); full names are kept in data-value attributes, stats.fields and result.json.')
    pmeta = OrderedDict([
        ('panel', pid), ('chart', 'heatmap_corr'),
        ('encoding', {'fields': fields}),
        ('display_labels', labels),
        ('x', {'type': 'band', 'categories': fields, 'px': [ox, ox + size * n_cols], 'band_ratio': 1.0}),
        ('y', {'type': 'band', 'categories': fields, 'px': [oy, oy + size * n_cols], 'band_ratio': 1.0}),
        ('series_list', fields), ('n_source_rows', len(rows)), ('n_cells', n_cols * n_cols),
        ('method', 'Pearson r on complete pairs'), ('limit', lim), ('colorbar_range', [-lim, lim]),
        ('palette', ['#2166AC', '#F7F7F7', '#B2182B']),
        ('stats', {'fields': fields, 'matrix': mat, 'n_pairs': nmat, 'pair_n_min': (min(off_ns) if off_ns else None), 'pair_n_max': (max(off_ns) if off_ns else None)}),
        ('notes', notes),
    ])
    return pmeta


def render_panel(cnv, spec, rect, pid, letter, header, rows, pcols):
    chart = spec.get('chart')
    if chart == 'bar':
        return chart_bar(cnv, spec, rect, pid, letter, header, rows, pcols)
    if chart == 'grouped_bar':
        if not ((spec.get('encoding') or {}).get('color') or (spec.get('encoding') or {}).get('group') or wide_series(spec.get('encoding') or {})):
            raise ChartError('grouped_bar needs encoding.color (the grouping column) or encoding.series (measure columns); use bar for a single series')
        return chart_bar(cnv, spec, rect, pid, letter, header, rows, pcols)
    if chart == 'line':
        return chart_line(cnv, spec, rect, pid, letter, header, rows, pcols)
    if chart == 'scatter':
        return chart_scatter(cnv, spec, rect, pid, letter, header, rows, pcols)
    if chart == 'box':
        return chart_box(cnv, spec, rect, pid, letter, header, rows, pcols)
    if chart == 'histogram':
        return chart_histogram(cnv, spec, rect, pid, letter, header, rows, pcols)
    if chart == 'heatmap_corr':
        return chart_heatmap_corr(cnv, spec, rect, pid, letter, header, rows, pcols)
    raise ChartError('unknown chart type %r; supported: %s' % (chart, ', '.join(CHARTS)))


def _tokens(s):
    out = []
    buf = ''
    for ch in s:
        if ord(ch) >= 0x2E80:
            if buf:
                out.append(buf)
                buf = ''
            out.append(ch)
        elif ch == ' ':
            if buf:
                out.append(buf)
                buf = ''
            out.append(' ')
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def wrap_text(s, size_px, max_w, max_lines=9):
    s = ' '.join(str(s).split())
    if not s:
        return []
    lines = []
    cur = ''
    for tok in _tokens(s):
        trial = cur + tok
        if cur and S.est_text_w(trial, size_px) > max_w:
            lines.append(cur.rstrip())
            cur = '' if tok == ' ' else tok
            if len(lines) >= max_lines:
                break
        else:
            cur = trial
    if cur.strip() and len(lines) < max_lines:
        lines.append(cur.rstrip())
    if len(lines) == max_lines and S.est_text_w(cur, size_px) > max_w:
        lines[-1] = lines[-1][:-1] + '...'
    return lines


def describe_panel(pmeta):
    c = pmeta['chart']
    enc = pmeta.get('encoding') or {}
    if c in ('bar', 'grouped_bar'):
        scol = wide_series(enc)
        if scol:
            s = 'Grouped bar chart of %d measures (%s) by %s; each bar = %s of one measure within a group; all measures share one raw value axis' % (len(scol), ', '.join(scol), enc.get('x'), pmeta.get('aggregate'))
        else:
            s = 'Bar chart of %s%s against %s' % (enc.get('y'), (' (' + pmeta['unit_y'] + ')') if pmeta.get('unit_y') else '', enc.get('x'))
            if enc.get('color'):
                s += ', grouped by %s' % enc.get('color')
            s += '; bar height = %s' % pmeta.get('aggregate')
        eb = pmeta.get('error_bar')
        if eb:
            s += '; error bars = %s' % {'sd': '1 SD (sample SD, n-1 denominator)', 'sem': '1 SEM (SD/sqrt(n))', 'ci95': '95% CI (t-based, mean +/- t*SEM)'}[eb]
        bars = (pmeta.get('stats') or {}).get('bars') or []
        s += '; n = %d valid observations across %d bars' % (pmeta.get('n_values', 0), len(bars))
        if (pmeta.get('y') or {}).get('zero'):
            s += '; y axis includes zero'
        sg = sig_sentence(pmeta.get('significance'), 'bars')
        if sg:
            s += sg
        return s
    if c == 'line':
        s = 'Line chart of %s against ordered %s' % (enc.get('y'), enc.get('x'))
        if enc.get('color'):
            s += ' (series = %s, distinguished by colour + marker shape + dash pattern)' % enc.get('color')
        s += '; n = %d points plotted; %d rows lacked a valid (x, y) pair and were excluded' % (pmeta.get('n_points', 0), pmeta.get('dropped_rows', 0))
        return s
    if c == 'scatter':
        parts = []
        for st in (pmeta.get('stats') or {}).get('series', []):
            if st.get('r') is not None:
                parts.append('%s: r = %.2f, slope = %s, n = %d' % (st['series'], st['r'], nstr(st.get('slope')), st['n']))
        s = 'Scatter plot of %s against %s' % (enc.get('y'), enc.get('x'))
        if parts:
            s += '; Pearson r from OLS on raw values (' + '; '.join(parts) + ')'
        s += '; n = %d points' % pmeta.get('n_points', 0)
        return s
    if c == 'box':
        s = 'Box plot of %s by %s' % (enc.get('y'), enc.get('x'))
        if enc.get('color'):
            s += ' (series = %s)' % enc.get('color')
        s += '; box = IQR (Q1-Q3), centre line = median, whiskers = most extreme values within 1.5 x IQR, points beyond = outliers'
        if pmeta.get('jitter_points'):
            s += '; individual observations jittered behind each box'
        s += '; n = %d values in %d boxes' % (pmeta.get('n_values', 0), len((pmeta.get('stats') or {}).get('boxes') or []))
        sg = sig_sentence(pmeta.get('significance'), 'boxes')
        if sg:
            s += sg
        return s
    if c == 'histogram':
        b = pmeta.get('bins') or {}
        st = pmeta.get('stats') or {}
        return 'Histogram of %s: %d bins of width %s (%s rule), n = %d, mean = %s, median = %s, SD = %s' % (enc.get('x'), b.get('k'), nstr(b.get('width')), b.get('rule'), st.get('n', 0), nstr(st.get('mean')), nstr(st.get('median')), nstr(st.get('sd')))
    if c == 'heatmap_corr':
        st = pmeta.get('stats') or {}
        labs = pmeta.get('display_labels') or st.get('fields') or []
        s = 'Correlation heatmap (Pearson r on complete pairs) of %s' % ', '.join(labs)
        if pmeta.get('display_labels') and pmeta.get('display_labels') != (st.get('fields') or []):
            s += ' (labels abbreviated; full column names in metadata)'
        return s + '; pairwise n = %s-%s; colour clipped to +/-%s with exact values printed in every cell' % (st.get('pair_n_min'), st.get('pair_n_max'), nstr(pmeta.get('limit')))
    return c


def auto_caption(metas):
    parts = []
    multi = len(metas) > 1
    for p in metas:
        prefix = (p['panel'] + ': ') if (multi and p.get('panel')) else ''
        parts.append(prefix + describe_panel(p))
    return ' '.join(parts) + '.'


def _grid(n, x, y, w, h, gap_x=14.0, gap_y=12.0):
    cols = 1 if n == 1 else (n if n <= 3 else 2)
    rows = int(math.ceil(n / float(cols)))
    cw = (w - gap_x * (cols - 1)) / cols
    ch = (h - gap_y * (rows - 1)) / rows
    rects = []
    for i in range(n):
        r = i // cols
        c = i % cols
        rects.append({'x': x + c * (cw + gap_x), 'y': y + r * (ch + gap_y), 'w': cw, 'h': ch})
    return rects


def _draw_panels(cnv, fig, panels, rects, load_source_fn, base_dir):
    metas = []
    cache = {}
    for i, spec in enumerate(panels):
        src = spec.get('source') or fig.get('source')
        if src is None:
            raise ChartError('panel %d has no data source (set source.path on the figure or on each panel)' % (i + 1))
        key = json.dumps(src, sort_keys=True, ensure_ascii=False)
        if key not in cache:
            header, rows, note = load_source_fn(src, base_dir)
            cache[key] = (header, rows, note, vk_io.profile_table(header, rows))
        header, rows, note, pcols = cache[key]
        pid = spec.get('panel_id') or ('p%d' % (i + 1))
        letter = ''
        if len(panels) > 1:
            letter = ((spec.get('options') or {}).get('panel_letter')) or chr(65 + i)
        metas.append(render_panel(cnv, spec, rects[i], pid, letter, header, rows, pcols))
    return metas


def svg_document(cnv, meta):
    title = meta.get('title') or meta.get('figure_id') or 'figure'
    desc = meta.get('caption') or title
    meta_json = json.dumps(meta, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    font_stack = "'DejaVu Sans','Noto Sans CJK SC','Source Han Sans SC','WenQuanYi Zen Hei','Microsoft YaHei','PingFang SC',Arial,Helvetica,sans-serif"
    parts = []
    parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" width="%smm" height="%smm" viewBox="0 0 %.2f %.2f" font-family="%s" font-size="%.2f" role="img" aria-labelledby="fig-title fig-desc">' % (nstr(cnv.width_mm), nstr(cnv.height_mm), cnv.W, cnv.H, S.esc_attr(font_stack), cnv.fpx))
    parts.append('<title id="fig-title">%s</title>' % S.esc(title))
    parts.append('<desc id="fig-desc">%s</desc>' % S.esc(desc))
    parts.append('<metadata id="vizkit-meta">%s</metadata>' % S.esc(meta_json))
    if cnv.defs:
        parts.append('<defs>%s</defs>' % ''.join(cnv.defs))
    parts.extend(cnv.body)
    parts.append('</svg>')
    return chr(10).join(parts) + chr(10)


def render_figure(fig, load_source_fn, base_dir='.'):
    panels = fig.get('panels') or [fig]
    n = len(panels)
    width_mm = float(fig.get('width_mm') or (89.0 if n == 1 else 183.0))
    height_mm = float(fig.get('height_mm') or (72.0 if n == 1 else (82.0 if n <= 3 else 150.0)))
    font_pt = float(fig.get('font_pt') or 8.0)
    pad = 5.0
    title = (fig.get('title') or '').strip()
    tmp = Canvas(width_mm, height_mm, font_pt)
    top_h = pad + (tmp.fpx * 1.6 if title else 0.0)
    cap_fs = tmp.fpx * 0.9
    rects0 = _grid(n, pad, top_h, tmp.W - 2.0 * pad, tmp.H - top_h - pad - tmp.fpx * 4.0)
    metas = _draw_panels(tmp, fig, panels, rects0, load_source_fn, base_dir)
    caption = (fig.get('caption') or '').strip()
    if not caption:
        caption = auto_caption(metas)
    lines = wrap_text(caption, cap_fs, tmp.W - 2.0 * pad)
    cap_h = len(lines) * cap_fs * 1.42 + 3.0
    cnv = Canvas(width_mm, height_mm, font_pt)
    cnv.rect(0, 0, cnv.W, cnv.H, fill='#FFFFFF', stroke='none', extra=' data-role="background"')
    if title:
        cnv.text(cnv.W / 2.0, pad + cnv.fpx * 1.05, title, size=cnv.fpx * 1.12, anchor='middle', weight='bold', extra=' data-role="figure-title"')
    rects = _grid(n, pad, top_h, cnv.W - 2.0 * pad, cnv.H - top_h - pad - cap_h)
    metas = _draw_panels(cnv, fig, panels, rects, load_source_fn, base_dir)
    cy = cnv.H - pad - cap_h + cap_fs
    for k, line in enumerate(lines):
        cnv.text(pad, cy + k * cap_fs * 1.42, line, size=cap_fs, anchor='start', fill='#111111', extra=' data-role="caption"')
    meta = OrderedDict([
        ('generator', GENERATOR), ('figure_id', fig.get('figure_id') or 'figure'),
        ('width_mm', width_mm), ('height_mm', height_mm), ('font_pt', font_pt),
        ('width_px', round(cnv.W, 2)), ('height_px', round(cnv.H, 2)),
        ('title', title), ('caption', caption), ('panels', metas),
        ('palette_okabe_ito', PALETTE),
    ])
    svg = svg_document(cnv, meta)
    return {'svg': svg, 'meta': meta, 'caption': caption, 'title': title}


def html_wrapper(rendered, provenance=None):
    meta = rendered['meta']
    svg = rendered['svg']
    svg_inline = svg.split('?>', 1)[-1].strip()
    rows = []
    for p in meta.get('panels', []):
        rows.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (S.esc(p.get('panel') or '-'), S.esc(p['chart']), S.esc(', '.join(p.get('series_list') or [])[:80]), S.esc(str(p.get('n_points') if p.get('n_points') is not None else (p.get('n_values') if p.get('n_values') is not None else p.get('n_cells', '')))), S.esc(str(p.get('dropped_rows', '')))))
    prov = ''
    if provenance:
        prov = '<h2>Provenance</h2><ul>' + ''.join('<li>%s</li>' % S.esc(str(x)) for x in provenance) + '</ul>'
    meta_pretty = json.dumps(meta, ensure_ascii=False, indent=1)
    return chr(10).join([
        '<!DOCTYPE html>', '<html lang="en">', '<head>', '<meta charset="utf-8">',
        '<title>%s</title>' % S.esc(rendered.get('title') or meta.get('figure_id') or 'figure'),
        '<style>body{font-family:Arial,Helvetica,sans-serif;margin:24px;max-width:1100px;color:#111}figure{margin:0 0 16px}svg{max-width:100%;height:auto}figcaption{font-size:14px;line-height:1.5;margin-top:8px}table{border-collapse:collapse;font-size:13px;margin:12px 0}td,th{border:1px solid #bbb;padding:4px 8px;text-align:left}pre{background:#f5f5f5;padding:10px;font-size:12px;overflow:auto;max-height:420px}</style>',
        '</head>', '<body>',
        '<figure>%s<figcaption>%s</figcaption></figure>' % (svg_inline, S.esc(rendered.get('caption') or meta.get('caption') or '')),
        '<h2>Panels</h2><table><tr><th>Panel</th><th>Chart</th><th>Series / groups</th><th>n</th><th>rows dropped</th></tr>%s</table>' % ''.join(rows),
        prov,
        '<details><summary>Machine-readable metadata (embedded in the SVG)</summary><pre>%s</pre></details>' % S.esc(meta_pretty),
        '</body>', '</html>', '',
    ])
