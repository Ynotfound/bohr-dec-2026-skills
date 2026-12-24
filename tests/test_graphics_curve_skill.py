"""End-to-end tests for the graphics-curve skill.

All charts used here are synthetic samples (虚构样例) rendered by the tiny PNG
writer + bitmap font defined in this file, so the tests need only the Python
standard library (no matplotlib, no Pillow, no network).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p "test_graphics_curve_skill.py" -v
"""
import base64
import csv
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = Path(os.environ.get('GC_SKILL_DIR') or (REPO_ROOT / 'skills' / 'graphics-curve'))
ROOT_ENTRY = SKILL_DIR / 'digitize.py'
SCRIPTS_ENTRY = SKILL_DIR / 'scripts' / 'digitize.py'

DARK = (30, 30, 30)
TEXT = (45, 45, 45)
GRID = (204, 204, 204)
WHITE = (255, 255, 255)

FONT = {
    ' ': ('00000',) * 7,
    '0': ('01110', '10001', '10011', '10101', '11001', '10001', '01110'),
    '1': ('00100', '01100', '00100', '00100', '00100', '00100', '01110'),
    '2': ('01110', '10001', '00001', '00010', '00100', '01000', '11111'),
    '3': ('11110', '00001', '00001', '01110', '00001', '00001', '11110'),
    '4': ('00010', '00110', '01010', '10010', '11111', '00010', '00010'),
    '5': ('11111', '10000', '11110', '00001', '00001', '10001', '01110'),
    '6': ('00110', '01000', '10000', '11110', '10001', '10001', '01110'),
    '7': ('11111', '00001', '00010', '00100', '01000', '01000', '01000'),
    '8': ('01110', '10001', '10001', '01110', '10001', '10001', '01110'),
    '9': ('01110', '10001', '10001', '01111', '00001', '00010', '01100'),
    '.': ('00000', '00000', '00000', '00000', '00000', '01100', '01100'),
    '-': ('00000', '00000', '00000', '11111', '00000', '00000', '00000'),
    '(': ('00010', '00100', '01000', '01000', '01000', '00100', '00010'),
    ')': ('01000', '00100', '00010', '00010', '00010', '00100', '01000'),
    '%': ('11001', '11010', '00010', '00100', '01000', '01011', '10011'),
    '/': ('00001', '00001', '00010', '00100', '01000', '10000', '10000'),
    '#': ('11111', '11111', '11111', '11111', '11111', '11111', '11111'),
    'A': ('01110', '10001', '10001', '11111', '10001', '10001', '10001'),
    'B': ('11110', '10001', '10001', '11110', '10001', '10001', '11110'),
    'C': ('01110', '10001', '10000', '10000', '10000', '10001', '01110'),
    'D': ('11110', '10001', '10001', '10001', '10001', '10001', '11110'),
    'E': ('11111', '10000', '10000', '11110', '10000', '10000', '11111'),
    'F': ('11111', '10000', '10000', '11110', '10000', '10000', '10000'),
    'G': ('01110', '10001', '10000', '10111', '10001', '10001', '01111'),
    'H': ('10001', '10001', '10001', '11111', '10001', '10001', '10001'),
    'I': ('01110', '00100', '00100', '00100', '00100', '00100', '01110'),
    'J': ('00111', '00010', '00010', '00010', '00010', '10010', '01100'),
    'K': ('10001', '10010', '10100', '11000', '10100', '10010', '10001'),
    'L': ('10000', '10000', '10000', '10000', '10000', '10000', '11111'),
    'M': ('10001', '11011', '10101', '10101', '10001', '10001', '10001'),
    'N': ('10001', '11001', '10101', '10011', '10001', '10001', '10001'),
    'O': ('01110', '10001', '10001', '10001', '10001', '10001', '01110'),
    'P': ('11110', '10001', '10001', '11110', '10000', '10000', '10000'),
    'Q': ('01110', '10001', '10001', '10001', '10101', '10010', '01101'),
    'R': ('11110', '10001', '10001', '11110', '10100', '10010', '10001'),
    'S': ('01111', '10000', '10000', '01110', '00001', '00001', '11110'),
    'T': ('11111', '00100', '00100', '00100', '00100', '00100', '00100'),
    'U': ('10001', '10001', '10001', '10001', '10001', '10001', '01110'),
    'V': ('10001', '10001', '10001', '10001', '10001', '01010', '00100'),
    'W': ('10001', '10001', '10001', '10101', '10101', '11011', '10001'),
    'X': ('10001', '10001', '01010', '00100', '01010', '10001', '10001'),
    'Y': ('10001', '10001', '01010', '00100', '00100', '00100', '00100'),
    'Z': ('11111', '00001', '00010', '00100', '01000', '10000', '11111'),
}


def hex_rgb(text):
    text = text.lstrip('#')
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


class Canvas(object):
    def __init__(self, w, h, bg=WHITE):
        self.w = w
        self.h = h
        row = bytes(bg) * w
        self.buf = [bytearray(row) for _ in range(h)]

    def put(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = 3 * x
            self.buf[y][i:i + 3] = bytes(rgb)

    def blend(self, x, y, rgb, t):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = 3 * x
            for k in range(3):
                self.buf[y][i + k] = int(round(255 + (rgb[k] - 255) * t))

    def fill_rect(self, x0, y0, x1, y1, rgb):
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            for x in range(max(0, x0), min(self.w - 1, x1) + 1):
                self.put(x, y, rgb)

    def hline(self, x0, x1, y, rgb):
        for x in range(x0, x1 + 1):
            self.put(x, y, rgb)

    def vline(self, x, y0, y1, rgb):
        for y in range(y0, y1 + 1):
            self.put(x, y, rgb)

    def outline(self, x0, y0, x1, y1, rgb):
        self.hline(x0, x1, y0, rgb)
        self.hline(x0, x1, y1, rgb)
        self.vline(x0, y0, y1, rgb)
        self.vline(x1, y0, y1, rgb)

    def write_png(self, path):
        raw = bytearray()
        for y in range(self.h):
            raw.append(0)
            raw.extend(self.buf[y])

        def chunk(tag, data):
            body = tag + data
            return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body) & 0xffffffff)

        ihdr = struct.pack('>IIBBBBB', self.w, self.h, 8, 2, 0, 0, 0)
        blob = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
                + chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + chunk(b'IEND', b''))
        with open(path, 'wb') as fh:
            fh.write(blob)


def draw_text(cv, x, y, text, rgb=TEXT, anchor='left'):
    s = str(text).upper()
    width = len(s) * 6 - 1
    if anchor == 'center':
        x = x - width // 2
    elif anchor == 'right':
        x = x - width
    for k, ch in enumerate(s):
        glyph = FONT.get(ch, FONT['#'])
        for ry in range(7):
            row = glyph[ry]
            for rx in range(5):
                if row[rx] == '1':
                    cv.put(x + k * 6 + rx, y + ry, rgb)


def draw_legend(cv, lx, ly, items):
    w = 104
    h = 12 + 14 * len(items) + 4
    cv.fill_rect(lx, ly, lx + w, ly + h, WHITE)
    cv.outline(lx, ly, lx + w, ly + h, GRID)
    for k, (name, rgb) in enumerate(items):
        y = ly + 8 + 14 * k
        cv.fill_rect(lx + 6, y, lx + 26, y + 3, rgb)
        draw_text(cv, lx + 32, y - 2, name, TEXT, 'left')


def tick_fmt(v):
    return ('%g' % v)


def build_line_chart(directory, yscale='linear', grid=False):
    """Synthetic 2-series line chart (虚构样例). Returns a dict with paths and truth."""
    w, h = 640, 420
    left, right, top, bottom = 80, 600, 40, 350
    cv = Canvas(w, h)
    xlim = (0.0, 10.0)
    if yscale == 'log':
        ylim = (0.1, 100.0)
        yticks = [0.1, 1.0, 10.0, 100.0]
        minors = [dec * m for dec in (0.1, 1.0, 10.0) for m in range(2, 10)
                  if ylim[0] < dec * m < ylim[1]]
    else:
        ylim = (0.0, 100.0)
        yticks = [0.0, 20.0, 40.0, 60.0, 80.0, 100.0]
        minors = []

    def xpx(v):
        return int(round(left + (v - xlim[0]) / (xlim[1] - xlim[0]) * (right - left)))

    def ypx(v):
        if yscale == 'log':
            t = (math.log10(v) - math.log10(ylim[0])) / (math.log10(ylim[1]) - math.log10(ylim[0]))
        else:
            t = (v - ylim[0]) / (ylim[1] - ylim[0])
        return int(round(bottom - t * (bottom - top)))

    if grid:
        for v in yticks:
            y = ypx(v)
            if top < y < bottom:
                cv.hline(left + 1, right - 1, y, GRID)
        for v in (0.0, 2.0, 4.0, 6.0, 8.0, 10.0):
            x = xpx(v)
            if left < x < right:
                cv.vline(x, top + 1, bottom - 1, GRID)
    cv.outline(left, top, right, bottom, DARK)
    for v in (0.0, 2.0, 4.0, 6.0, 8.0, 10.0):
        x = xpx(v)
        cv.vline(x, bottom + 1, bottom + 5, DARK)
        draw_text(cv, x, bottom + 10, tick_fmt(v), TEXT, 'center')
    for v in yticks:
        y = ypx(v)
        cv.hline(left - 5, left - 1, y, DARK)
        draw_text(cv, left - 10, y - 3, tick_fmt(v), TEXT, 'right')
    for v in minors:
        y = ypx(v)
        cv.hline(left - 3, left - 1, y, DARK)
    if yscale == 'log':
        series = [('Control', '#1f77b4', lambda x: 0.4 * math.exp(0.38 * x)),
                  ('Catalyst', '#d62728', lambda x: 0.25 * math.exp(0.5 * x))]
    else:
        series = [('Control', '#1f77b4', lambda x: 20.0 + 18.0 * math.sin(x / 2.0) + 2.5 * x),
                  ('Catalyst', '#d62728', lambda x: 70.0 - 3.0 * x + 6.0 * math.cos(x / 1.5))]
    for name, color, fn in series:
        rgb = hex_rgb(color)
        prev = None
        for x in range(left + 2, right - 1):
            xv = xlim[0] + (x - left) / float(right - left) * (xlim[1] - xlim[0])
            y = ypx(fn(xv))
            lo, hi = (y, y) if prev is None else (min(prev, y), max(prev, y))
            for yy in range(max(top + 2, lo - 1), min(bottom - 2, hi + 1) + 1):
                cv.put(x, yy, rgb)
            for yy in (lo - 2, hi + 2):
                if top + 1 < yy < bottom - 1:
                    cv.blend(x, yy, rgb, 0.45)
            prev = y
    draw_legend(cv, 90, 48, [(name, hex_rgb(color)) for name, color, _ in series])
    draw_text(cv, (left + right) // 2, 16, 'SYNTH LINE', TEXT, 'center')
    draw_text(cv, (left + right) // 2, bottom + 28, 'TIME (S)', TEXT, 'center')
    draw_text(cv, 6, (top + bottom) // 2 - 14, 'RATE (A.U.)', TEXT, 'left')
    img = os.path.join(directory, 'chart.png')
    cv.write_png(img)
    meta = {
        'case_id': 'synth-line-' + yscale + ('-grid' if grid else ''),
        'title': 'SYNTH LINE',
        'x_axis': {'label': 'Time (s)', 'scale': 'linear', 'ticks': [0, 2, 4, 6, 8, 10], 'range': [0, 10]},
        'y_axis': {'label': 'Rate (a.u.)', 'scale': yscale, 'ticks': yticks, 'range': list(ylim)},
        'series': [{'name': name, 'color': color, 'type': 'line'} for name, color, _ in series],
    }
    xs = [i * 10.0 / 40 for i in range(41)]
    truth = {'kind': 'line', 'yscale': yscale, 'ylim': ylim, 'xlim': xlim,
             'series': [{'name': name, 'points': [(x, fn(x)) for x in xs]} for name, _, fn in series]}
    with open(os.path.join(directory, 'meta.json'), 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return {'id': 'line-' + yscale + ('-grid' if grid else ''), 'dir': directory, 'image': img,
            'meta': os.path.join(directory, 'meta.json'), 'truth': truth}


BAR_VALUES = [('Yield-A', '#2ca02c', [12.0, 18.0, 9.0, 22.0, 15.0]),
              ('Yield-B', '#9467bd', [8.0, 14.0, 16.0, 10.0, 19.0])]


def build_bar_chart(directory):
    """Synthetic grouped vertical bar chart with a legend overlapping bar columns (虚构样例)."""
    w, h = 800, 500
    left, right, top, bottom = 90, 740, 50, 420
    cv = Canvas(w, h)
    xlim = (-0.5, 4.5)
    ylim = (0.0, 25.0)
    cats = ['A', 'B', 'C', 'D', 'E']
    yticks = [0.0, 5.0, 10.0, 15.0, 20.0, 25.0]

    def xpx(v):
        return int(round(left + (v - xlim[0]) / (xlim[1] - xlim[0]) * (right - left)))

    def ypx(v):
        return int(round(bottom - (v - ylim[0]) / (ylim[1] - ylim[0]) * (bottom - top)))

    cv.outline(left, top, right, bottom, DARK)
    for i, cat in enumerate(cats):
        x = xpx(float(i))
        cv.vline(x, bottom + 1, bottom + 5, DARK)
        draw_text(cv, x, bottom + 10, cat, TEXT, 'center')
    for v in yticks:
        y = ypx(v)
        cv.hline(left - 5, left - 1, y, DARK)
        draw_text(cv, left - 10, y - 3, tick_fmt(v), TEXT, 'right')
    width_px = int(round(0.36 / (xlim[1] - xlim[0]) * (right - left)))
    for k, (name, color, vals) in enumerate(BAR_VALUES):
        rgb = hex_rgb(color)
        off = -0.18 if k == 0 else 0.18
        for i, v in enumerate(vals):
            cx = left + (i + 0.5 + off) / (xlim[1] - xlim[0]) * (right - left)
            x0 = int(round(cx - width_px / 2.0))
            y0 = ypx(v)
            cv.fill_rect(x0, y0, x0 + width_px - 1, bottom - 1, rgb)
    draw_legend(cv, 620, 58, [(name, hex_rgb(color)) for name, color, _ in BAR_VALUES])
    draw_text(cv, (left + right) // 2, 18, 'SYNTH BAR', TEXT, 'center')
    draw_text(cv, (left + right) // 2, bottom + 30, 'BATCH', TEXT, 'center')
    draw_text(cv, 6, (top + bottom) // 2 - 14, 'YIELD (%)', TEXT, 'left')
    img = os.path.join(directory, 'chart.png')
    cv.write_png(img)
    meta = {
        'case_id': 'synth-bar-linear',
        'title': 'SYNTH BAR',
        'x_axis': {'label': 'Batch', 'scale': 'linear', 'ticks': [0, 1, 2, 3, 4],
                   'tick_labels': cats, 'range': list(xlim)},
        'y_axis': {'label': 'Yield (%)', 'scale': 'linear', 'ticks': yticks, 'range': list(ylim)},
        'series': [{'name': name, 'color': color, 'type': 'bar'} for name, color, _ in BAR_VALUES],
    }
    truth = {'kind': 'bar', 'xlim': xlim, 'ylim': ylim,
             'series': [{'name': name, 'points': [(float(i), v) for i, v in enumerate(vals)]}
                        for name, _, vals in BAR_VALUES]}
    with open(os.path.join(directory, 'meta.json'), 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return {'id': 'bar-linear', 'dir': directory, 'image': img,
            'meta': os.path.join(directory, 'meta.json'), 'truth': truth}


def build_neg_bar_chart(directory):
    """Synthetic bar chart with positive and negative bars around a zero baseline (虚构样例)."""
    w, h = 640, 420
    left, right, top, bottom = 80, 600, 40, 360
    cv = Canvas(w, h)
    xlim = (-0.5, 3.5)
    ylim = (-10.0, 20.0)
    vals = [15.0, -6.0, 10.0, -8.0]
    cats = ['A', 'B', 'C', 'D']
    yticks = [-10.0, -5.0, 0.0, 5.0, 10.0, 15.0, 20.0]

    def xpx(v):
        return int(round(left + (v - xlim[0]) / (xlim[1] - xlim[0]) * (right - left)))

    def ypx(v):
        return int(round(bottom - (v - ylim[0]) / (ylim[1] - ylim[0]) * (bottom - top)))

    cv.outline(left, top, right, bottom, DARK)
    for i, cat in enumerate(cats):
        x = xpx(float(i))
        cv.vline(x, bottom + 1, bottom + 5, DARK)
        draw_text(cv, x, bottom + 10, cat, TEXT, 'center')
    for v in yticks:
        y = ypx(v)
        cv.hline(left - 5, left - 1, y, DARK)
        draw_text(cv, left - 10, y - 3, tick_fmt(v), TEXT, 'right')
    width_px = int(round(0.5 / (xlim[1] - xlim[0]) * (right - left)))
    y0 = ypx(0.0)
    rgb = hex_rgb('#1f77b4')
    for i, v in enumerate(vals):
        cx = xpx(float(i))
        x0 = int(round(cx - width_px / 2.0))
        yv = ypx(v)
        if v >= 0:
            cv.fill_rect(x0, yv, x0 + width_px - 1, y0, rgb)
        else:
            cv.fill_rect(x0, y0, x0 + width_px - 1, yv, rgb)
    draw_text(cv, (left + right) // 2, 16, 'SYNTH NEG', TEXT, 'center')
    draw_text(cv, (left + right) // 2, bottom + 28, 'CAT', TEXT, 'center')
    draw_text(cv, 6, (top + bottom) // 2 - 14, 'DELTA', TEXT, 'left')
    img = os.path.join(directory, 'chart.png')
    cv.write_png(img)
    meta = {
        'case_id': 'synth-bar-neg',
        'title': 'SYNTH NEG',
        'x_axis': {'label': 'Cat', 'scale': 'linear', 'ticks': [0, 1, 2, 3],
                   'tick_labels': cats, 'range': list(xlim)},
        'y_axis': {'label': 'Delta', 'scale': 'linear', 'ticks': yticks, 'range': list(ylim)},
        'series': [{'name': 'Delta', 'color': '#1f77b4', 'type': 'bar'}],
    }
    truth = {'kind': 'bar', 'xlim': xlim, 'ylim': ylim,
             'series': [{'name': 'Delta', 'points': [(float(i), v) for i, v in enumerate(vals)]}]}
    with open(os.path.join(directory, 'meta.json'), 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return {'id': 'bar-neg', 'dir': directory, 'image': img,
            'meta': os.path.join(directory, 'meta.json'), 'truth': truth}


def run_cli(args, cwd, env=None):
    cmd = [sys.executable, '-B', '-X', 'utf8'] + [str(a) for a in args]
    e = dict(os.environ)
    e.pop('GC_INPUT_DIR', None)
    e.pop('GC_OUTPUT_DIR', None)
    if env:
        e.update(env)
    return subprocess.run(cmd, cwd=str(cwd), env=e, capture_output=True, text=True,
                          encoding='utf-8', errors='replace')


def load_json(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def save_json(path, obj):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def read_rows(path):
    with open(path, 'r', encoding='utf-8', newline='') as fh:
        rows = list(csv.reader(fh))
    return rows


def rows_by_series(rows):
    header, body = rows[0], rows[1:]
    out = {}
    for r in body:
        out.setdefault(r[0], []).append((float(r[1]), float(r[2])))
    return header, out


def norm_y(truth, y):
    lo, hi = truth['ylim']
    if truth.get('yscale') == 'log':
        return (math.log10(y) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    return (y - lo) / (hi - lo)


def accuracy_report(truth, series_rows):
    """Worst normalized deviation, coverage and per-series details."""
    report = []
    for s in truth['series']:
        pts = s['points']
        rec = series_rows.get(s['name'], [])
        xs = [p[0] for p in pts]
        dx = (xs[-1] - xs[0]) / max(1, len(xs) - 1)
        tol_x = 0.35 * dx if truth['kind'] == 'line' else 0.25
        errs = []
        matched = 0
        for x, y in pts:
            cand = [r for r in rec if abs(r[0] - x) <= tol_x]
            if not cand:
                continue
            r = min(cand, key=lambda r: abs(r[0] - x))
            matched += 1
            errs.append(abs(norm_y(truth, r[1]) - norm_y(truth, y)))
        report.append({'name': s['name'], 'n_rec': len(rec), 'n_true': len(pts),
                       'coverage': matched / float(len(pts)),
                       'max_err': max(errs) if errs else 1.0,
                       'mean_err': sum(errs) / len(errs) if errs else 1.0})
    return report


def svg_info(path):
    root = ET.parse(str(path)).getroot()

    def local(tag):
        return tag.split('}')[-1]

    texts = [''.join(el.itertext()).strip() for el in root.iter() if local(el.tag) == 'text']
    series_pts = {}
    series_bars = {}
    for el in root.iter():
        name = el.get('data-series')
        if name is None:
            continue
        if local(el.tag) == 'polyline':
            series_pts[name] = len((el.get('points') or '').split())
        elif local(el.tag) == 'rect':
            series_bars[name] = series_bars.get(name, 0) + 1
    raw = Path(path).read_text(encoding='utf-8')
    return {'root': root, 'texts': texts, 'series_pts': series_pts, 'series_bars': series_bars,
            'raw': raw, 'tags': [local(el.tag) for el in root.iter()]}


class GraphicsCurveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='gc_test_')
        cls.work = os.path.join(cls.tmp, 'unrelated_cwd')
        os.makedirs(cls.work)
        cls.samples = {}
        for key, kw in (('line', {}), ('grid', {'grid': True}), ('log', {'yscale': 'log'})):
            d = os.path.join(cls.tmp, 'sample_' + key)
            os.makedirs(d)
            cls.samples[key] = build_line_chart(d, **kw)
        d = os.path.join(cls.tmp, 'sample_bar')
        os.makedirs(d)
        cls.samples['bar'] = build_bar_chart(d)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def out_dir(self, name):
        path = os.path.join(self.tmp, 'out_' + name)
        shutil.rmtree(path, ignore_errors=True)
        return path

    def run_sample(self, key, out_name=None, entry=None):
        sample = self.samples[key]
        out = self.out_dir(out_name or key)
        cp = run_cli([entry or ROOT_ENTRY, sample['image'], sample['meta'], out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-800:])
        return out, cp

    def assert_three_artifacts(self, out):
        for name in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(out, name)), 'missing ' + name)
        res = load_json(os.path.join(out, 'result.json'))
        for key in ('case_id', 'status', 'output_files', 'uncertainties'):
            self.assertIn(key, res)
        self.assertEqual(sorted(res['output_files']), ['data.csv', 'figure.svg', 'result.json'])
        return res

    def assert_svg_editable(self, out, res, series_names, expected_labels):
        info = svg_info(os.path.join(out, 'figure.svg'))
        root = info['root']
        self.assertTrue(root.tag.endswith('svg'))
        self.assertEqual(root.get('viewBox'), '0 0 %s %s' % (res['summary']['image_size'][0],
                                                            res['summary']['image_size'][1]))
        self.assertNotIn('image', info['tags'])
        self.assertNotIn('data:image', info['raw'])
        self.assertNotIn('base64', info['raw'].lower())
        for label in expected_labels:
            self.assertIn(label, info['texts'], 'label %r missing from SVG text' % label)
        for name in series_names:
            self.assertTrue(name in info['series_pts'] or name in info['series_bars'],
                            'series %r has no vector objects' % name)
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        for name in series_names:
            n = len(by_series.get(name, []))
            if name in info['series_pts']:
                self.assertEqual(info['series_pts'][name], n)
            else:
                self.assertEqual(info['series_bars'][name], n)
        return info

    def test_01_line_linear_end_to_end(self):
        out, cp = self.run_sample('line')
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['error'], None)
        self.assertEqual(res['case_id'], 'synth-line-linear')
        self.assertEqual(res['axes']['x']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['y']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['x']['tick_values'], [0.0, 2.0, 4.0, 6.0, 8.0, 10.0])
        self.assertEqual(sorted(res['axes']['y']['tick_values']), [0.0, 20.0, 40.0, 60.0, 80.0, 100.0])
        self.assertTrue(res['verification']['ok'], res['verification'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        self.assertEqual(rows[0], ['series', 'x', 'y'])
        for r in rows[1:]:
            self.assertEqual(len(r), 3)
            self.assertTrue(math.isfinite(float(r[1])) and math.isfinite(float(r[2])))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(self.samples['line']['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)
            self.assertLess(s['mean_err'], 0.01, rep)
            self.assertGreaterEqual(s['n_rec'], 480)
        self.assertTrue(res['uncertainties'])
        self.assertTrue(any('视觉估计' in u for u in res['uncertainties']))
        info = self.assert_svg_editable(out, res, ['Control', 'Catalyst'],
                                        ['Time (s)', 'Rate (a.u.)', 'SYNTH LINE', 'Control', 'Catalyst',
                                         '0', '20', '100'])
        self.assertEqual(info['series_pts'].keys(), {'Control', 'Catalyst'})
        self.assertIn('verify: OK', cp.stdout)

    def test_02_line_log_with_minor_ticks(self):
        out, _ = self.run_sample('log')
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['y']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['y']['n_ticks'], 4)
        self.assertEqual(res['axes']['y']['tick_values'], [100.0, 10.0, 1.0, 0.1])
        self.assertEqual(res['axes']['y']['transform'], 'log')
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(self.samples['log']['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)
            self.assertGreater(s['n_rec'], 0.9 * (600 - 80))
        info = self.assert_svg_editable(out, res, ['Control', 'Catalyst'],
                                        ['Rate (a.u.)', 'Time (s)', '0.1', '1', '10', '100'])
        self.assertIn('Control', info['texts'])

    def test_03_line_grid_does_not_corrupt(self):
        out, _ = self.run_sample('grid')
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(self.samples['grid']['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)
        # the light grid lines must not leak into the series masks
        plain = rows_by_series(read_rows(os.path.join(self.run_sample('line', 'grid_ref')[0],
                                                      'data.csv')))[1]
        for name in ('Control', 'Catalyst'):
            self.assertEqual(len(by_series[name]), len(plain[name]))

    def test_04_bar_grouped_with_legend_regression(self):
        out, _ = self.run_sample('bar')
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['x']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['y']['method'], 'detected_ticks')
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        self.assertEqual(len(by_series.get('Yield-A', [])), 5)
        self.assertEqual(len(by_series.get('Yield-B', [])), 5)
        for name in ('Yield-A', 'Yield-B'):
            xs = sorted(round(x, 6) for x, _ in by_series[name])
            self.assertEqual(xs, [0.0, 1.0, 2.0, 3.0, 4.0])
        rep = accuracy_report(self.samples['bar']['truth'], by_series)
        for s in rep:
            self.assertEqual(s['n_rec'], 5)
            self.assertLess(s['max_err'], 0.02, rep)
        info = self.assert_svg_editable(out, res, ['Yield-A', 'Yield-B'],
                                        ['Batch', 'Yield (%)', 'SYNTH BAR', 'Yield-A', 'Yield-B', 'A', 'E'])
        self.assertEqual(info['series_bars'], {'Yield-A': 5, 'Yield-B': 5})
        self.assertIn('rect', info['tags'])

    def test_05_bar_height_ratio(self):
        sample = self.samples['bar']
        meta = load_json(sample['meta'])
        meta['case_id'] = 'synth-bar-ratio'
        meta['y_axis'] = {'label': 'Ratio', 'scale': 'height_ratio', 'vmin': 0.0, 'vmax': 1.0}
        meta_path = os.path.join(self.tmp, 'bar_ratio_meta.json')
        save_json(meta_path, meta)
        out = self.out_dir('bar_ratio')
        cp = run_cli([ROOT_ENTRY, sample['image'], meta_path, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['axes']['y']['method'], 'frame_height_ratio')
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        truth = {'kind': 'bar', 'ylim': (0.0, 1.0),
                 'series': [{'name': name, 'points': [(float(i), v / 25.0) for i, v in enumerate(vals)]}
                            for name, _, vals in BAR_VALUES]}
        rep = accuracy_report(truth, by_series)
        for s in rep:
            self.assertEqual(s['n_rec'], 5)
            self.assertLess(s['max_err'], 0.02, rep)

    def test_06_scripts_entry_and_swapped_args(self):
        sample = self.samples['line']
        out_a, _ = self.run_sample('line', 'entry_root', entry=ROOT_ENTRY)
        out_b = self.out_dir('entry_scripts')
        cp = run_cli([SCRIPTS_ENTRY, sample['meta'], sample['image'], out_b], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        for name in ('data.csv', 'figure.svg', 'result.json'):
            with open(os.path.join(out_a, name), 'rb') as f1, open(os.path.join(out_b, name), 'rb') as f2:
                self.assertEqual(f1.read(), f2.read(), name)

    def test_07_no_arg_auto_discovery_with_env_out(self):
        sandbox = os.path.join(self.tmp, 'auto_case')
        shutil.rmtree(sandbox, ignore_errors=True)
        os.makedirs(os.path.join(sandbox, 'input'))
        sample = self.samples['line']
        shutil.copyfile(sample['image'], os.path.join(sandbox, 'input', 'chart.png'))
        shutil.copyfile(sample['meta'], os.path.join(sandbox, 'input', 'meta.json'))
        out = os.path.join(sandbox, 'results')
        cp = run_cli([ROOT_ENTRY], sandbox, env={'GC_OUTPUT_DIR': out})
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_id'], 'synth-line-linear')

    def test_08_input_dir_option_and_directory_positional(self):
        sample = self.samples['bar']
        src = os.path.join(self.tmp, 'bar_input')
        shutil.rmtree(src, ignore_errors=True)
        os.makedirs(src)
        shutil.copyfile(sample['image'], os.path.join(src, 'figure.png'))
        shutil.copyfile(sample['meta'], os.path.join(src, 'meta.json'))
        out1 = self.out_dir('bar_opt')
        cp = run_cli([ROOT_ENTRY, '--input-dir', src, '--out', out1, '--quiet'], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out1)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(cp.stdout.strip(), '')
        out2 = self.out_dir('bar_dirpos')
        cp = run_cli([ROOT_ENTRY, src, out2], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res2 = self.assert_three_artifacts(out2)
        self.assertEqual(res2['status'], 'completed')

    def test_09_bad_image_missing_fallback(self):
        sample = self.samples['line']
        out = self.out_dir('bad_missing')
        missing = os.path.join(self.tmp, 'does_not_exist.png')
        cp = run_cli([ROOT_ENTRY, missing, sample['meta'], out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'error')
        self.assertTrue(res['error'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        self.assertEqual(rows, [['series', 'x', 'y']])
        info = svg_info(os.path.join(out, 'figure.svg'))
        self.assertTrue(info['texts'])
        self.assertNotIn('image', info['tags'])

    def test_10_corrupt_image_fallback(self):
        sample = self.samples['line']
        bad = os.path.join(self.tmp, 'corrupt.png')
        with open(bad, 'wb') as fh:
            fh.write(b'this is not a png file at all')
        out = self.out_dir('bad_corrupt')
        cp = run_cli([ROOT_ENTRY, bad, sample['meta'], out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'error')
        self.assertTrue(res['uncertainties'])
        info = svg_info(os.path.join(out, 'figure.svg'))
        self.assertTrue(info['texts'])
        self.assertEqual(info['tags'].count('image'), 0)

    def test_11_invalid_meta_fallback(self):
        sample = self.samples['line']
        bad_meta = os.path.join(self.tmp, 'broken_meta.json')
        with open(bad_meta, 'w', encoding='utf-8') as fh:
            fh.write('{not valid json')
        out = self.out_dir('bad_meta')
        cp = run_cli([ROOT_ENTRY, sample['image'], bad_meta, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'error')
        self.assertEqual(read_rows(os.path.join(out, 'data.csv')), [['series', 'x', 'y']])

    def test_12_deterministic_outputs(self):
        out1, _ = self.run_sample('line', 'det_a')
        out2, _ = self.run_sample('line', 'det_b')
        for name in ('data.csv', 'figure.svg', 'result.json'):
            a = Path(out1, name).read_bytes()
            b = Path(out2, name).read_bytes()
            self.assertEqual(a, b, name)

    def test_13_two_different_charts_differ_clearly(self):
        out_line, _ = self.run_sample('line', 'diff_line')
        out_bar, _ = self.run_sample('bar', 'diff_bar')
        csv_line = Path(out_line, 'data.csv').read_text(encoding='utf-8')
        csv_bar = Path(out_bar, 'data.csv').read_text(encoding='utf-8')
        self.assertNotEqual(csv_line, csv_bar)
        _, line_rows = rows_by_series(read_rows(os.path.join(out_line, 'data.csv')))
        _, bar_rows = rows_by_series(read_rows(os.path.join(out_bar, 'data.csv')))
        self.assertEqual(sorted(line_rows), ['Catalyst', 'Control'])
        self.assertEqual(sorted(bar_rows), ['Yield-A', 'Yield-B'])
        self.assertGreater(len(line_rows['Control']), 500)
        self.assertEqual(len(bar_rows['Yield-A']), 5)
        svg_line = Path(out_line, 'figure.svg').read_text(encoding='utf-8')
        svg_bar = Path(out_bar, 'figure.svg').read_text(encoding='utf-8')
        self.assertNotEqual(svg_line, svg_bar)
        self.assertNotIn('Yield-A', svg_line)
        self.assertNotIn('Catalyst', svg_bar)
        res_line = load_json(os.path.join(out_line, 'result.json'))
        res_bar = load_json(os.path.join(out_bar, 'result.json'))
        self.assertEqual(res_line['summary']['chart_type'], 'line')
        self.assertEqual(res_bar['summary']['chart_type'], 'bar')

    def test_14_meta_alias_variants(self):
        sample = self.samples['line']
        meta = {
            'chart': {
                'chart_title': 'SYNTH LINE',
                'axes': {
                    'x': {'name': 'Time (s)', 'type': 'linear', 'tick_values': ['0', '2', '4', '6', '8', '10']},
                    'y': {'name': 'Rate (a.u.)', 'type': 'linear',
                          'tick_values': [0, 20, 40, 60, 80, 100]},
                },
                'datasets': [
                    {'label': 'Control', 'color': [31, 119, 180], 'type': 'curve'},
                    {'label': 'Catalyst', 'color': 'rgb(214, 39, 40)', 'type': 'curve'},
                ],
            }
        }
        meta_path = os.path.join(self.tmp, 'alias_meta.json')
        save_json(meta_path, meta)
        out = self.out_dir('alias')
        cp = run_cli([ROOT_ENTRY, sample['image'], meta_path, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual([s['name'] for s in res['series']], ['Control', 'Catalyst'])
        self.assertEqual(res['summary']['title'], 'SYNTH LINE')
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(self.samples['line']['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)
        info = svg_info(os.path.join(out, 'figure.svg'))
        self.assertIn('Control', info['texts'])
        self.assertIn('Rate (a.u.)', info['texts'])

    def test_15_verify_subcommand(self):
        out, _ = self.run_sample('line', 'verify_ok')
        cp = run_cli([ROOT_ENTRY, 'verify', out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:])
        report = json.loads(cp.stdout)
        self.assertTrue(report['ok'])
        self.assertEqual(report['counts']['csv_series'], 2)
        empty = self.out_dir('verify_empty')
        os.makedirs(empty)
        cp2 = run_cli([ROOT_ENTRY, 'verify', empty], self.work)
        self.assertEqual(cp2.returncode, 3)
        report2 = json.loads(cp2.stdout)
        self.assertFalse(report2['ok'])
        self.assertTrue(report2['issues'])

    def test_16_help_flag(self):
        cp = run_cli([ROOT_ENTRY, '--help'], self.work)
        self.assertEqual(cp.returncode, 0)
        self.assertIn('usage: digitize.py', cp.stdout)
        self.assertIn('verify', cp.stdout)


    def test_17_number_and_tick_parsing(self):
        scripts_dir = str(SCRIPTS_ENTRY.parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import curve_core as cc
        cases = {'10⁻³': 0.001, '10³': 1000.0, '10^3': 1000.0, '1.5×10⁻²': 0.015,
                 '1.2e-3': 0.0012, '−2.5': -2.5, '-2.5': -2.5, '1,000': 1000.0,
                 '3/4': 0.75, '2.5k': 2500.0, '0.25': 0.25, '10': 10.0}
        for raw, want in cases.items():
            got = cc.parse_number(raw)
            self.assertIsNotNone(got, raw)
            self.assertAlmostEqual(got, want, places=9, msg=raw)
        vals, labels, categorical = cc.parse_ticks(['10⁻¹', '1', '10', '10²'])
        self.assertFalse(categorical)
        self.assertEqual([float(v) for v in vals], [0.1, 1.0, 10.0, 100.0])
        vals2, labels2, _ = cc.parse_ticks({'0.5': 'low', '2': 'high'})
        self.assertEqual([float(v) for v in vals2], [0.5, 2.0])
        self.assertEqual(labels2, ['low', 'high'])
        self.assertEqual(tuple(cc.parse_color('C0')), (31, 119, 180))
        self.assertEqual(tuple(cc.parse_color('C3')), (214, 39, 40))

    def test_18_superscript_log_ticks_and_color_aliases(self):
        sample = self.samples['log']
        meta = {
            'case_id': 'synth-log-sup',
            'title': 'SYNTH LINE',
            'x_axis': {'label': 'Time (s)', 'scale': 'linear', 'ticks': [0, 2, 4, 6, 8, 10]},
            'y_axis': {'label': 'Rate (a.u.)', 'scale': 'log',
                       'ticks': ['10⁻¹', '1', '10', '10²']},
            'series': [{'name': 'Control', 'color': 'C0', 'type': 'line'},
                       {'name': 'Catalyst', 'color': 'C3', 'type': 'line'}],
        }
        meta_path = os.path.join(self.tmp, 'log_sup_meta.json')
        save_json(meta_path, meta)
        out = self.out_dir('log_sup')
        cp = run_cli([ROOT_ENTRY, sample['image'], meta_path, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['y']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['y']['n_ticks'], 4)
        self.assertAlmostEqual(res['axes']['y']['tick_values'][0], 100.0, places=6)
        self.assertAlmostEqual(res['axes']['y']['tick_values'][-1], 0.1, places=6)
        self.assertEqual([s['color'].lower() for s in res['series']], ['#1f77b4', '#d62728'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(sample['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)

    def test_19_single_series_meta_fallback(self):
        sample = self.samples['line']
        meta = {
            'case_id': 'single-series-meta',
            'title': 'SYNTH LINE',
            'name': 'Control',
            'color': '#1f77b4',
            'type': 'line',
            'x_axis': {'label': 'Time (s)', 'scale': 'linear', 'ticks': [0, 2, 4, 6, 8, 10]},
            'y_axis': {'label': 'Rate (a.u.)', 'scale': 'linear',
                       'ticks': [0, 20, 40, 60, 80, 100]},
        }
        meta_path = os.path.join(self.tmp, 'single_meta.json')
        save_json(meta_path, meta)
        out = self.out_dir('single')
        cp = run_cli([ROOT_ENTRY, sample['image'], meta_path, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual([s['name'] for s in res['series']], ['Control'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        truth = {'kind': 'line', 'yscale': 'linear', 'ylim': [0.0, 100.0], 'xlim': [0.0, 10.0],
                 'series': [{'name': 'Control', 'points': sample['truth']['series'][0]['points']}]}
        rep = accuracy_report(truth, by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)

    def test_20_image_hint_flags_and_contract(self):
        sample = self.samples['line']
        ind = os.path.join(self.tmp, 'hint_in')
        os.makedirs(ind)
        shutil.copyfile(sample['image'], os.path.join(ind, 'myplot.png'))
        with open(os.path.join(ind, 'aaa.png'), 'wb') as fh:
            fh.write(b'not a real image')
        meta = load_json(sample['meta'])
        meta['image'] = 'myplot.png'
        save_json(os.path.join(ind, 'meta.json'), meta)
        save_json(os.path.join(ind, 'case.json'), {
            'case_id': 'hint-contract-case',
            'output_contract': {'required': ['case_id', 'status', 'axes', 'series',
                                             'uncertainties', 'verification', 'not_a_field']},
        })
        out = self.out_dir('hint')
        cp = run_cli([ROOT_ENTRY, '--input-dir', ind, '--out', out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_id'], 'hint-contract-case')
        for f in ('case_id', 'status', 'axes', 'series', 'uncertainties', 'verification'):
            self.assertIn(f, res['contract_required_fields'])
        self.assertIn('not_a_field', res['contract_missing_fields'])
        self.assertEqual(res.get('not_a_field'), '')
        self.assertEqual(res['files'], res['output_files'])
        self.assertIsInstance(res['output_contract'], dict)
        out2 = self.out_dir('hint_flags')
        cp2 = run_cli([ROOT_ENTRY, '--image', os.path.join(ind, 'myplot.png'),
                       '--meta', os.path.join(ind, 'meta.json'), out2], self.work)
        self.assertEqual(cp2.returncode, 0, cp2.stderr[-600:])
        res2 = self.assert_three_artifacts(out2)
        self.assertEqual(res2['status'], 'completed')
        self.assertEqual(res2['summary']['n_series'], 2)

    def test_21_bar_negative_values(self):
        d = os.path.join(self.tmp, 'sample_bar_neg')
        os.makedirs(d)
        sample = build_neg_bar_chart(d)
        out = self.out_dir('bar_neg')
        cp = run_cli([ROOT_ENTRY, sample['image'], sample['meta'], out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        self.assertEqual(len(by_series.get('Delta', [])), 4)
        rep = accuracy_report(sample['truth'], by_series)
        for s in rep:
            self.assertEqual(s['n_rec'], 4)
            self.assertLess(s['max_err'], 0.02, rep)
        ys = sorted(y for _, y in by_series['Delta'])
        self.assertLess(ys[0], 0.0)
        self.assertGreater(ys[-1], 0.0)
        info = self.assert_svg_editable(out, res, ['Delta'], ['Cat', 'Delta', 'SYNTH NEG', '0', '-10'])
        self.assertEqual(info['series_bars'], {'Delta': 4})

    def test_22_case_json_embedded_meta_zero_arg(self):
        sample = self.samples['line']
        sandbox = os.path.join(self.tmp, 'case_only')
        shutil.rmtree(sandbox, ignore_errors=True)
        ind = os.path.join(sandbox, 'input')
        os.makedirs(ind)
        shutil.copyfile(sample['image'], os.path.join(ind, 'chart.png'))
        meta = load_json(sample['meta'])
        save_json(os.path.join(ind, 'case.json'), {
            'case_id': 'case-only-22',
            'task': 'S05',
            'meta': meta,
            'output_contract': {
                'case_id': 'unique case id',
                'status': 'completed or partial',
                'data_csv': 'path of csv',
                'figure_svg': 'path of svg',
                'chart_type': 'line or bar',
                'series_names': 'names of series',
                'n_points': 'number of rows',
                'title': 'chart title',
                'made_up_field': 'not available',
            },
        })
        out = os.path.join(sandbox, 'results')
        cp = run_cli([ROOT_ENTRY], sandbox, env={'GC_OUTPUT_DIR': out})
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_id'], 'case-only-22')
        self.assertEqual(res['axes']['x']['method'], 'detected_ticks')
        self.assertEqual([s['name'] for s in res['series']], ['Control', 'Catalyst'])
        for f in ('case_id', 'status', 'data_csv', 'figure_svg', 'chart_type', 'series_names', 'n_points', 'title'):
            self.assertIn(f, res['contract_required_fields'])
            self.assertNotIn(f, res['contract_missing_fields'])
        self.assertEqual(res['data_csv'], 'data.csv')
        self.assertEqual(res['figure_svg'], 'figure.svg')
        self.assertEqual(res['chart_type'], 'line')
        self.assertEqual(res['series_names'], ['Control', 'Catalyst'])
        self.assertEqual(res['title'], 'SYNTH LINE')
        self.assertGreater(res['n_points'], 500)
        self.assertIn('made_up_field', res['contract_missing_fields'])
        self.assertEqual(res.get('made_up_field'), '')

    def test_23_embedded_base64_image_in_case(self):
        sample = self.samples['line']
        sandbox = os.path.join(self.tmp, 'embedded_img')
        shutil.rmtree(sandbox, ignore_errors=True)
        ind = os.path.join(sandbox, 'input')
        os.makedirs(ind)
        with open(sample['image'], 'rb') as fh:
            raw = fh.read()
        b64 = base64.b64encode(raw).decode('ascii')
        meta = load_json(sample['meta'])
        save_json(os.path.join(ind, 'case.json'), {
            'case_id': 'embedded-23',
            'image': {'filename': 'chart.png', 'encoding': 'base64', 'base64': b64},
            'meta': meta,
            'output_contract': ['case_id', 'status', 'series', 'uncertainties'],
        })
        out = os.path.join(sandbox, 'out')
        cp = run_cli([ROOT_ENTRY], self.work, env={'GC_INPUT_DIR': ind, 'GC_OUTPUT_DIR': out})
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_id'], 'embedded-23')
        self.assertEqual([s['name'] for s in res['series']], ['Control', 'Catalyst'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        self.assertGreater(len(rows), 500)

    def test_24_latex_ticks_and_modern_rgb_colors(self):
        sample = self.samples['line']
        meta = load_json(sample['meta'])
        meta['x_axis']['ticks'] = ['$0$', '$2$', '$4$', '$6$', '$8$', '$10$']
        meta['y_axis']['ticks'] = ['$0$', '$20$', '$40$', '$60$', '$80$', '$100$']
        meta['series'][0]['color'] = [31, 119, 180]
        meta['series'][1]['color'] = 'rgb(214 39 40 / 1)'
        meta_path = os.path.join(self.tmp, 'latex_meta.json')
        save_json(meta_path, meta)
        out = self.out_dir('latex_ticks')
        cp = run_cli([ROOT_ENTRY, sample['image'], meta_path, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['x']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['x']['tick_values'], [0.0, 2.0, 4.0, 6.0, 8.0, 10.0])
        self.assertEqual([s['color'].lower() for s in res['series']], ['#1f77b4', '#d62728'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(sample['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)

    def test_25_auto_bar_detection_without_type(self):
        sample = self.samples['bar']
        meta = load_json(sample['meta'])
        for s in meta['series']:
            s.pop('type', None)
        meta['series'][0]['name'] = 'Yield-A'
        meta['series'][1]['name'] = 'Yield-B'
        meta_path = os.path.join(self.tmp, 'bar_nokind_meta.json')
        save_json(meta_path, meta)
        out = self.out_dir('auto_bar')
        cp = run_cli([ROOT_ENTRY, sample['image'], meta_path, out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['summary']['chart_type'], 'bar')
        self.assertEqual([s['kind'] for s in res['series']], ['bar', 'bar'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(sample['truth'], by_series)
        for s in rep:
            self.assertEqual(s['n_rec'], 5)
            self.assertLess(s['max_err'], 0.02, rep)
        info = svg_info(os.path.join(out, 'figure.svg'))
        self.assertEqual(info['series_bars'], {'Yield-A': 5, 'Yield-B': 5})

    def test_26_error_artifacts_keep_case_id_and_contract(self):
        sample = self.samples['line']
        d = os.path.join(self.tmp, 'err_contract')
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        save_json(os.path.join(d, 'meta.json'), load_json(sample['meta']))
        save_json(os.path.join(d, 'case.json'), {
            'case_id': 'err-case-26',
            'output_contract': {'required': ['case_id', 'status', 'error', 'summary',
                                             'series_names', 'nope_field']},
        })
        out = self.out_dir('err_contract_out')
        missing = os.path.join(self.tmp, 'missing_chart_26.png')
        cp = run_cli([ROOT_ENTRY, missing, os.path.join(d, 'meta.json'), out], self.work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'error')
        self.assertEqual(res['case_id'], 'err-case-26')
        self.assertTrue(res['error'])
        self.assertIn('nope_field', res['contract_missing_fields'])
        self.assertEqual(res.get('nope_field'), '')
        self.assertEqual(read_rows(os.path.join(out, 'data.csv')), [['series', 'x', 'y']])
        info = svg_info(os.path.join(out, 'figure.svg'))
        self.assertNotIn('image', info['tags'])

    def test_27_helper_parsing_extended(self):
        scripts_dir = str(SCRIPTS_ENTRY.parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import curve_core as cc
        self.assertEqual(tuple(cc.parse_color('steelblue')), (70, 130, 180))
        self.assertEqual(tuple(cc.parse_color('grey')), (128, 128, 128))
        self.assertEqual(tuple(cc.parse_color('rgb(214 39 40 / 1)')), (214, 39, 40))
        self.assertEqual(tuple(cc.parse_color('#abc')), (170, 187, 204))
        self.assertAlmostEqual(cc.parse_number('$1.5' + chr(92) + 'times10^{-2}$'), 0.015, places=9)
        self.assertAlmostEqual(cc.parse_number('$6.02' + chr(92) + 'times10^{1}$'), 60.2, places=9)
        self.assertAlmostEqual(cc.parse_number('$42$'), 42.0, places=9)
        spec = cc.parse_meta({'case': {'meta': {'title': 'T', 'axes': {
            'x': {'label': 'X', 'scale': 'Normalized', 'ticks': [{'value': 0, 'px': 10}, {'value': 1, 'px': 20}]},
            'y': {'label': 'Y', 'scale': 'relative height',
                  'ticks': [{'label': '0', 'pixel': 100}, {'label': '1', 'pixel': 20}]}}},
            'series': [{'name': 'A', 'color': 'tomato', 'series_type': 'step'}]}})
        self.assertEqual(spec['title'], 'T')
        self.assertEqual(spec['x']['scale'], 'height_ratio')
        self.assertEqual(spec['x']['tick_px'], [10.0, 20.0])
        self.assertEqual(spec['y']['scale'], 'height_ratio')
        self.assertEqual(spec['y']['tick_px'], [100.0, 20.0])
        self.assertEqual(tuple(spec['series'][0]['color']), (255, 99, 71))
        self.assertEqual(spec['series'][0]['kind'], 'line')
        self.assertTrue(spec['series'][0]['kind_explicit'])
        req = cc._extract_contract({'output_contract': {'case_id': 'id', 'series': 'list',
                                                        'data.csv': 'file'}}, None)
        self.assertIn('case_id', req)
        self.assertIn('series', req)
        self.assertNotIn('data.csv', req)

    def test_28_pure_png_decoder_without_pillow(self):
        sample = self.samples['line']
        out = self.out_dir('pure_png')
        cp = run_cli([ROOT_ENTRY, sample['image'], sample['meta'], out], self.work,
                     env={'GC_NO_PIL': '1'})
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['x']['method'], 'detected_ticks')
        self.assertTrue(res['verification']['ok'], res['verification'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(sample['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)

    def test_29_jpeg_input_pure_decoder(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest('Pillow not available to encode a JPEG sample')
        sample = self.samples['line']
        d = os.path.join(self.tmp, 'jpeg_case')
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        jpg = os.path.join(d, 'chart.jpg')
        Image.open(sample['image']).convert('RGB').save(jpg, quality=92)
        out = self.out_dir('jpeg_pure')
        cp = run_cli([ROOT_ENTRY, jpg, sample['meta'], out], self.work,
                     env={'GC_NO_PIL': '1'})
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = self.assert_three_artifacts(out)
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['y']['method'], 'detected_ticks')
        self.assertTrue(res['verification']['ok'], res['verification'])
        rows = read_rows(os.path.join(out, 'data.csv'))
        _, by_series = rows_by_series(rows)
        rep = accuracy_report(sample['truth'], by_series)
        for s in rep:
            self.assertGreaterEqual(s['coverage'], 0.95, rep)
            self.assertLess(s['max_err'], 0.02, rep)


if __name__ == '__main__':
    unittest.main()
