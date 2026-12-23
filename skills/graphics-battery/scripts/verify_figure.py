#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_figure.py -- Deterministic, stdlib-only verifier for plot_cycles outputs.

It checks the generated SVG (structure, ids, fonts, ticks, geometry) and
metrics.json against the contract, and optionally against an expected report
produced by make_samples.py.

Usage:
  python -B scripts/verify_figure.py <outdir> [--expected expected.json]

Python API:
  verify_figure(outdir, expected=None) -> report dict
"""

from __future__ import annotations

import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

XLINK = '{http://www.w3.org/1999/xlink}'
PT_PER_CM = 72.0 / 2.54
REQUIRED_LABELS = [
    'mAh g\u207b\u00b9',
    'Voltage (V)',
    'Cycle number',
    'Capacity retention (%)',
    'Coulombic efficiency (%)',
]
PANEL_LABELS = {
    1: ['mAh g\u207b\u00b9', 'Voltage (V)'],
    2: ['Cycle number', 'Capacity retention (%)'],
    3: ['Cycle number', 'Coulombic efficiency (%)'],
}


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _text_of(el):
    return ''.join(el.itertext()).strip()


def _parse_style(style):
    out = {}
    for part in (style or '').split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip()] = v.strip()
    return out


_NUM_RE = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')
_CMD_RE = re.compile(r'([A-Za-z])([^A-Za-z]*)')


def _path_points(d):
    """Return list of (x, y) absolute points for an M/L polyline path."""
    pts = []
    ok = True
    for m in _CMD_RE.finditer(d or ''):
        cmd = m.group(1)
        nums = [float(x) for x in _NUM_RE.findall(m.group(2))]
        if cmd in ('M', 'L'):
            for k in range(0, len(nums) - 1, 2):
                pts.append((nums[k], nums[k + 1]))
        elif cmd in ('z', 'Z'):
            continue
        else:
            ok = False
    return pts, ok


def _fit_linear(pairs):
    """Least-squares fit value = a*pos + b; returns (a, b, max_residual)."""
    n = len(pairs)
    sx = sum(p for p, _ in pairs)
    sy = sum(v for _, v in pairs)
    sxx = sum(p * p for p, _ in pairs)
    sxy = sum(p * v for p, v in pairs)
    den = n * sxx - sx * sx
    if abs(den) < 1e-12:
        return None
    a = (n * sxy - sx * sy) / den
    b = (sy - a * sx) / n
    resid = max(abs(a * p + b - v) for p, v in pairs)
    return a, b, resid


def _to_float(text):
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return None


def _close(a, b, tol):
    return a is not None and b is not None and abs(a - b) <= tol


class _Verifier:
    def __init__(self, outdir, expected=None, allow_missing_png=False):
        self.outdir = Path(outdir)
        self.expected = expected
        self.allow_missing_png = allow_missing_png
        self.checks = 0
        self.failures = []
        self.summary = {}
        self.root = None
        self.ids = {}
        self.clip_rects = {}
        self.metrics = None
        self.panels = {}

    def check(self, cond, msg):
        self.checks += 1
        if not cond:
            self.failures.append(msg)
        return bool(cond)

    # ------------------------------------------------------------------
    # loading
    # ------------------------------------------------------------------
    def load(self):
        svg_path = self.outdir / 'figure.svg'
        metrics_path = self.outdir / 'metrics.json'
        if not self.check(svg_path.is_file(), 'missing output file: figure.svg'):
            return False
        if not self.check(metrics_path.is_file(), 'missing output file: metrics.json'):
            return False
        try:
            tree = ET.parse(str(svg_path))
            self.root = tree.getroot()
        except ET.ParseError as exc:
            self.check(False, 'figure.svg is not well-formed XML: %s' % exc)
            return False
        try:
            self.metrics = json.loads(metrics_path.read_text(encoding='utf-8'))
        except (ValueError, UnicodeDecodeError) as exc:
            self.check(False, 'metrics.json is not valid UTF-8 JSON: %s' % exc)
            return False
        self.check(_local(self.root.tag) == 'svg', 'root element is not <svg>')
        return True

    def index_ids(self):
        dup = []
        for el in self.root.iter():
            gid = el.get('id')
            if gid:
                if gid in self.ids:
                    dup.append(gid)
                else:
                    self.ids[gid] = el
        self.check(not dup, 'duplicate SVG ids: %s' % ', '.join(sorted(set(dup))[:8]))
        # clip rects
        for el in self.root.iter():
            if _local(el.tag) != 'clipPath':
                continue
            cid = el.get('id')
            rect = None
            for sub in el.iter():
                if _local(sub.tag) == 'rect':
                    vals = [_to_float(sub.get(key)) for key in ('x', 'y', 'width', 'height')]
                    if all(v is not None for v in vals) and vals[2] > 0 and vals[3] > 0:
                        rect = tuple(vals)
                        break
            if cid and rect is not None:
                self.clip_rects[cid] = rect

    # ------------------------------------------------------------------
    # svg root and text checks
    # ------------------------------------------------------------------
    def check_root_and_fonts(self):
        root = self.root
        w = _to_float((root.get('width') or '').replace('pt', ''))
        h = _to_float((root.get('height') or '').replace('pt', ''))
        self.summary['width_pt'] = w
        self.summary['height_pt'] = h
        self.check(w is not None and w > 50, 'svg root width must be in pt, got %r' % root.get('width'))
        self.check(h is not None and h > 50, 'svg root height must be in pt, got %r' % root.get('height'))
        vb = (root.get('viewBox') or '').split()
        self.check(len(vb) == 4 and all(_to_float(v) is not None for v in vb),
                   'svg viewBox missing or invalid: %r' % root.get('viewBox'))
        width_cm = None
        if self.expected:
            width_cm = self.expected.get('request', {}).get('width_cm')
        if width_cm is None and isinstance(self.metrics, dict):
            width_cm = self.metrics.get('config', {}).get('width_cm')
        if width_cm is not None and w is not None:
            self.summary['expected_width_pt'] = round(width_cm * PT_PER_CM, 4)
            self.check(abs(w - width_cm * PT_PER_CM) <= 0.15,
                       'svg width %.4fpt does not match width_cm %s' % (w, width_cm))

        font_sizes = set()
        families = set()
        texts = []
        for el in root.iter():
            if _local(el.tag) != 'text':
                continue
            st = _parse_style(el.get('style'))
            size = _to_float((st.get('font-size') or '').replace('px', ''))
            family = st.get('font-family', '')
            if size is None:
                self.check(False, 'text without px font-size: %r' % _text_of(el))
            else:
                font_sizes.add(round(size, 3))
                self.check(5.0 - 1e-6 <= size <= 7.0 + 1e-6,
                           'font-size %.2f outside 5-7pt for text %r' % (size, _text_of(el)))
            if not family:
                self.check(False, 'text without font-family: %r' % _text_of(el))
            else:
                families.add(family)
                self.check('arial' in family.lower(),
                           'font-family must list Arial first: %r' % family[:60])
            content = _text_of(el)
            self.check(bool(content), 'empty <text> element')
            texts.append(content)
        self.summary['font_sizes'] = sorted(font_sizes)
        self.summary['text_nodes'] = len(texts)
        self.check(len(texts) >= 20, 'too few editable <text> nodes: %d' % len(texts))
        joined = '\n'.join(texts)
        for token in REQUIRED_LABELS:
            self.check(token in joined, 'literal label missing from SVG text: %r' % token)

    # ------------------------------------------------------------------
    # per-panel calibration
    # ------------------------------------------------------------------
    def extract_panels(self):
        for k in (1, 2, 3):
            ax = self.ids.get('axes_%d' % k)
            if not self.check(ax is not None, 'missing axes group: axes_%d' % k):
                continue
            xticks = []
            yticks = []
            for el in ax.iter():
                if _local(el.tag) != 'g':
                    continue
                gid = el.get('id') or ''
                if gid.startswith('xtick'):
                    kind = 'x'
                elif gid.startswith('ytick'):
                    kind = 'y'
                else:
                    continue
                use = None
                label = None
                for sub in el.iter():
                    tag = _local(sub.tag)
                    if tag == 'use' and use is None:
                        use = sub
                    elif tag == 'text' and label is None:
                        label = _text_of(sub)
                if use is None or label is None:
                    continue
                pos = _to_float(use.get('y' if kind == 'y' else 'x'))
                val = _to_float(label)
                if pos is None or val is None:
                    continue
                (yticks if kind == 'y' else xticks).append((pos, val))
            rect = None
            refs = []
            for el in ax.iter():
                cp = el.get('clip-path') or ''
                m = re.search(r'url\(#([^)]+)\)', cp)
                if m and m.group(1) in self.clip_rects:
                    refs.append(self.clip_rects[m.group(1)])
            if refs:
                rect = max(refs, key=lambda r: r[2] * r[3])
            elif len(self.clip_rects) == 3:
                rect = list(self.clip_rects.values())[k - 1]
            self.check(rect is not None, 'no axes clip rectangle found for axes_%d' % k)
            if len(xticks) < 2 or len(yticks) < 2:
                self.check(False, 'axes_%d has fewer than 2 calibrated ticks' % k)
                continue
            fx = _fit_linear(xticks)
            fy = _fit_linear(yticks)
            if not self.check(fx is not None and fy is not None,
                              'axes_%d tick calibration failed' % k):
                continue
            ax_x, bx, rx = fx
            ax_y, by, ry = fy
            self.check(ax_x > 0, 'axes_%d x axis is not increasing (nonlinear?)' % k)
            self.check(ax_y < 0, 'axes_%d y display mapping is not inverted' % k)
            sx = sorted(xticks)
            sy = sorted(yticks)
            self.check(all(sx[i][1] < sx[i + 1][1] for i in range(len(sx) - 1)),
                       'axes_%d x tick values are not strictly increasing' % k)
            self.check(all(sy[i][1] > sy[i + 1][1] for i in range(len(sy) - 1)),
                       'axes_%d y tick values are not strictly decreasing' % k)
            xspan_disp = max(p for p, _ in xticks) - min(p for p, _ in xticks)
            yspan_disp = max(p for p, _ in yticks) - min(p for p, _ in yticks)
            span_x_val = abs(ax_x * xspan_disp)
            span_y_val = abs(ax_y * yspan_disp)
            self.check(rx <= 1e-3 * span_x_val + 1e-6,
                       'axes_%d x ticks not linear (residual %.6g)' % (k, rx))
            self.check(ry <= 1e-3 * span_y_val + 1e-6,
                       'axes_%d y ticks not linear (residual %.6g)' % (k, ry))
            panel = {
                'index': k, 'ax': ax, 'rect': rect,
                'fx': (ax_x, bx), 'fy': (ax_y, by),
                'xtick_count': len(xticks), 'ytick_count': len(yticks),
            }
            if rect is not None:
                x0, y0, rw, rh = rect
                xmin = ax_x * x0 + bx
                xmax = ax_x * (x0 + rw) + bx
                ymax = ax_y * y0 + by
                ymin = ax_y * (y0 + rh) + by
                if xmin > xmax:
                    xmin, xmax = xmax, xmin
                if ymin > ymax:
                    ymin, ymax = ymax, ymin
                panel['xlim'] = (xmin, xmax)
                panel['ylim'] = (ymin, ymax)
                self.check(xmax > xmin and ymax > ymin,
                           'axes_%d calibrated limits are degenerate' % k)
            self.panels[k] = panel

    def map_point(self, k, x, y):
        p = self.panels[k]
        ax, bx = p['fx']
        ay, by = p['fy']
        return ax * x + bx, ay * y + by

    def inside_rect(self, rect, x, y, eps=0.08):
        x0, y0, w, h = rect
        return (x0 - eps <= x <= x0 + w + eps) and (y0 - eps <= y <= y0 + h + eps)

    def check_panel_texts(self):
        for k, tokens in PANEL_LABELS.items():
            p = self.panels.get(k)
            if p is None:
                continue
            texts = [_text_of(el) for el in p['ax'].iter() if _local(el.tag) == 'text']
            joined = '\n'.join(texts)
            for token in tokens:
                self.check(token in joined, 'axes_%d missing label %r' % (k, token))

    # ------------------------------------------------------------------
    # curve and marker geometry
    # ------------------------------------------------------------------
    def _group_paths(self, gid):
        el = self.ids.get(gid)
        if el is None:
            return None
        paths = []
        def walk(node, in_defs):
            for child in node:
                tag = _local(child.tag)
                if tag == 'defs':
                    continue
                if tag == 'path':
                    paths.append(child)
                else:
                    walk(child, in_defs)
        walk(el, False)
        return paths

    def _curve_points(self, gid):
        el = self.ids.get(gid)
        if el is None:
            return None, 'missing group %s' % gid
        direct = [c for c in list(el) if _local(c.tag) == 'path']
        best = None
        for c in direct:
            pts, ok = _path_points(c.get('d'))
            if len(pts) > len(best or []):
                best = pts
        if best is None:
            for c in list(el):
                if _local(c.tag) == 'g':
                    for sub in c:
                        if _local(sub.tag) == 'path':
                            pts, ok = _path_points(sub.get('d'))
                            if len(pts) > len(best or []):
                                best = pts
        return best or [], None

    def check_curves(self, expected_curves):
        metrics = self.metrics if isinstance(self.metrics, dict) else {}
        mcurves = metrics.get('curves') or {}
        p1 = self.panels.get(1)
        found = set()
        for gid, el in self.ids.items():
            m = re.match(r'^(chg|dchg)-(\d+)$', gid)
            if m:
                found.add(gid)
        self.check(found == set(expected_curves),
                   'curve gids mismatch: found %s expected %s'
                   % (sorted(found), sorted(expected_curves)))
        for gid in sorted(expected_curves):
            pts, err = self._curve_points(gid)
            if err:
                self.check(False, err)
                continue
            self.check(len(pts) >= 2, '%s has fewer than 2 SVG points' % gid)
            mc = mcurves.get(gid)
            if self.check(mc is not None, 'metrics missing curve %s' % gid):
                self.check(len(pts) == mc.get('points'),
                           '%s SVG point count %d != metrics %s' % (gid, len(pts), mc.get('points')))
            if p1 is None or 'rect' not in p1 or p1.get('rect') is None:
                continue
            rect = p1['rect']
            for px, py in pts:
                if not self.inside_rect(rect, px, py):
                    self.check(False, '%s point (%.3f, %.3f) outside axes clip rect' % (gid, px, py))
                    break
            if mc is None:
                continue
            x0, y0, rw, rh = rect
            xlo, xhi = p1['xlim']
            ylo, yhi = p1['ylim']
            xtol = max(0.05, 0.004 * (xhi - xlo))
            ytol = max(0.02, 0.004 * (yhi - ylo))
            dx0, dy0 = self.map_point(1, pts[0][0], pts[0][1])
            dx1, dy1 = self.map_point(1, pts[-1][0], pts[-1][1])
            start = mc.get('start') or [None, None]
            end = mc.get('end') or [None, None]
            self.check(_close(dx0, start[0], xtol) and _close(dy0, start[1], ytol),
                       '%s start geometry (%.4f, %.4f) != metrics %s' % (gid, dx0, dy0, start))
            self.check(_close(dx1, end[0], xtol) and _close(dy1, end[1], ytol),
                       '%s end geometry (%.4f, %.4f) != metrics %s' % (gid, dx1, dy1, end))
            for px, py in pts:
                dx, dy = self.map_point(1, px, py)
                if dx < xlo - xtol or dx > xhi + xtol or dy < ylo - ytol or dy > yhi + ytol:
                    self.check(False, '%s point (%.4f, %.4f) outside calibrated axes range' % (gid, dx, dy))
                    break
        self.summary['curve_gids'] = sorted(found)

    def _marker_points(self, gid):
        el = self.ids.get(gid)
        if el is None:
            return None
        pts = []
        for sub in el.iter():
            tag = _local(sub.tag)
            if tag == 'use':
                x = _to_float(sub.get('x'))
                y = _to_float(sub.get('y'))
                if x is not None and y is not None:
                    pts.append((x, y))
            elif tag == 'circle':
                cx = _to_float(sub.get('cx'))
                cy = _to_float(sub.get('cy'))
                if cx is not None and cy is not None:
                    pts.append((cx, cy))
        return pts

    def check_metric_series(self, gid, panel_index, points, label):
        el = self.ids.get(gid)
        if not points:
            raw = self._marker_points(gid) if el is not None else []
            self.check(not raw, '%s should have no markers when metrics points are empty' % gid)
            self.summary['%s_markers' % label] = 0
            return
        if not self.check(el is not None, 'missing metric group: %s' % gid):
            return
        p = self.panels.get(panel_index)
        raw = self._marker_points(gid)
        self.check(raw is not None, '%s marker extraction failed' % gid)
        if raw is None or p is None or p.get('rect') is None:
            return
        self.check(len(raw) == len(points),
                   '%s marker count %d != metrics points %d' % (gid, len(raw), len(points)))
        rect = p['rect']
        for px, py in raw:
            if not self.inside_rect(rect, px, py):
                self.check(False, '%s marker (%.3f, %.3f) outside axes clip rect' % (gid, px, py))
                break
        mapped = [self.map_point(panel_index, px, py) for px, py in raw]
        mapped.sort(key=lambda t: t[0])
        xlo, xhi = p['xlim']
        ylo, yhi = p['ylim']
        xtol = max(0.05, 0.005 * (xhi - xlo))
        ytol = max(0.05, 0.005 * (yhi - ylo))
        ordered = sorted(points, key=lambda pt: pt.get('cycle', 0))
        for (dx, dy), pt in zip(mapped, ordered):
            self.check(_close(dx, pt.get('cycle'), xtol),
                       '%s marker cycle %.3f != metrics cycle %s' % (gid, dx, pt.get('cycle')))
            self.check(_close(dy, pt.get('value'), ytol),
                       '%s marker value %.4f != metrics value %s for cycle %s'
                       % (gid, dy, pt.get('value'), pt.get('cycle')))
        self.summary['%s_markers' % label] = len(raw)

    def check_cyclic_labels(self, expected_cycles, skipped_cycles):
        labels = set()
        for gid in self.ids:
            if gid.startswith('cyclabel-'):
                labels.add(gid)
        expected_labels = {'cyclabel-%d' % n for n in expected_cycles}
        self.check(labels == expected_labels,
                   'cyclabel gids mismatch: found %s expected %s'
                   % (sorted(labels), sorted(expected_labels)))
        for n in expected_cycles:
            el = self.ids.get('cyclabel-%d' % n)
            if el is None:
                continue
            texts = [_text_of(t) for t in el.iter() if _local(t.tag) == 'text']
            self.check(texts == [str(n)],
                       'cyclabel-%d text mismatch: %r' % (n, texts))
        for item in skipped_cycles:
            n = item.get('cycle') if isinstance(item, dict) else item[0]
            self.check(('cyclabel-%d' % n) not in self.ids,
                       'stale label group cyclabel-%d for skipped cycle' % n)
            self.check(('chg-%d' % n) not in self.ids and ('dchg-%d' % n) not in self.ids,
                       'stale curve group for skipped cycle %d' % n)
        # no stale legend text inside legend containers
        for gid in ('legend_1', 'legend_cycle'):
            el = self.ids.get(gid)
            if el is None:
                continue
            legend_texts = {_text_of(t) for t in el.iter() if _local(t.tag) == 'text'}
            for item in skipped_cycles:
                n = item.get('cycle') if isinstance(item, dict) else item[0]
                self.check(str(n) not in legend_texts,
                           'legend still shows skipped cycle label %d' % n)
        # direct labels must be placed inside the profile panel
        p1 = self.panels.get(1)
        if p1 is not None and p1.get('rect') is not None:
            for n in expected_cycles:
                el = self.ids.get('cyclabel-%d' % n)
                if el is None:
                    continue
                x = y = None
                for t in el.iter():
                    if _local(t.tag) == 'text':
                        x = _to_float(t.get('x'))
                        y = _to_float(t.get('y'))
                        break
                if x is not None and y is not None:
                    self.check(self.inside_rect(p1['rect'], x, y, eps=0.5),
                               'cyclabel-%d placed outside profile axes' % n)
        self.summary['cyclabel_gids'] = sorted(labels)

    # ------------------------------------------------------------------
    # metrics.json checks
    # ------------------------------------------------------------------
    def _require_metrics(self):
        m = self.metrics
        if not isinstance(m, dict):
            self.check(False, 'metrics.json is not a JSON object')
            return None
        for key in ('status', 'renderer', 'version', 'config', 'outputs', 'curves',
                    'cycle_metrics', 'retention', 'coulombic_efficiency', 'skipped_cycles',
                    'warnings', 'plotted'):
            self.check(key in m, 'metrics.json missing key %r' % key)
        self.check(m.get('status') in ('ok', 'partial'),
                   'metrics status must be ok or partial: %r' % m.get('status'))
        self.check(m.get('renderer') in ('matplotlib', 'stdlib'),
                   'metrics renderer invalid: %r' % m.get('renderer'))
        self.check(m.get('version') == '1.0.0',
                   'metrics version unexpected: %r' % m.get('version'))
        warnings = m.get('warnings')
        if isinstance(warnings, list):
            self.check(m.get('status') == ('ok' if not warnings else 'partial'),
                       'metrics status inconsistent with warnings')
        outputs = m.get('outputs') or {}
        self.check(outputs.get('svg') == 'figure.svg',
                   'metrics outputs.svg must be figure.svg')
        if outputs.get('png') and not self.allow_missing_png:
            self.check((self.outdir / outputs['png']).is_file(),
                       'metrics lists png that does not exist')
        self.check(Path(self.outdir, 'figure.svg').is_file(), 'figure.svg not written')
        return m

    def check_metrics_geometry(self):
        m = self.metrics
        if not isinstance(m, dict):
            return
        plotted = m.get('plotted') or {}
        cycles = plotted.get('cycles')
        chg = plotted.get('chg')
        dchg = plotted.get('dchg')
        if not (isinstance(cycles, list) and isinstance(chg, list) and isinstance(dchg, list)):
            self.check(False, 'metrics plotted lists missing')
            return
        expected_curves = {'chg-%d' % c for c in chg} | {'dchg-%d' % c for c in dchg}
        self.check_curves(expected_curves)
        ret = (m.get('retention') or {}).get('points')
        ce = (m.get('coulombic_efficiency') or {}).get('points')
        if isinstance(ret, list):
            self.check_metric_series('retention', 2, ret, 'retention')
        else:
            self.check(False, 'metrics retention.points missing')
        if isinstance(ce, list):
            self.check_metric_series('ce', 3, ce, 'ce')
        else:
            self.check(False, 'metrics coulombic_efficiency.points missing')
        skipped = m.get('skipped_cycles')
        if isinstance(skipped, list):
            self.check_cyclic_labels(cycles, skipped)

    def check_expected(self):
        exp = self.expected
        if not exp or not isinstance(self.metrics, dict):
            return
        m = self.metrics
        # config echo
        req = exp.get('request') or {}
        cfg = m.get('config') or {}
        unit = req.get('active_mass_unit')
        mass_g = req.get('active_mass', 0) * (0.001 if unit == 'mg' else 1.0)
        self.check(_close(cfg.get('mass_g'), mass_g, max(1e-9, abs(mass_g) * 1e-9)),
                   'config.mass_g %r != expected %r' % (cfg.get('mass_g'), mass_g))
        for key in ('retention_base_cycle', 'retention_of', 'coulombic_efficiency',
                    'width_cm', 'cycles'):
            self.check(cfg.get(key) == req.get(key),
                       'config.%s %r != request %r' % (key, cfg.get(key), req.get(key)))
        # cycle metrics
        got = {row['cycle']: row for row in m.get('cycle_metrics', [])}
        exp_caps = {row[0]: row for row in exp.get('caps', [])}
        self.check(sorted(got.keys()) == sorted(exp_caps.keys()),
                   'cycle_metrics cycles %s != %s' % (sorted(got.keys()), sorted(exp_caps.keys())))
        for cyc, row in exp_caps.items():
            grow = got.get(cyc)
            if grow is None:
                continue
            for idx, key in ((1, 'charge_capacity_mAh_g'), (2, 'discharge_capacity_mAh_g')):
                ev = row[idx]
                gv = grow.get(key)
                if ev is None:
                    self.check(gv is None, 'cycle %d %s expected None got %r' % (cyc, key, gv))
                else:
                    self.check(_close(gv, ev, 0.002),
                               'cycle %d %s %.4f != expected %.4f' % (cyc, key, gv or 0.0, ev))
        # retention
        exp_ret = exp.get('retention_points', [])
        got_ret = (m.get('retention') or {}).get('points', [])
        self.check(len(got_ret) == len(exp_ret),
                   'retention point count %d != %d' % (len(got_ret), len(exp_ret)))
        for got, exp_item in zip(got_ret, exp_ret):
            ec, ev = exp_item[0], exp_item[1]
            gc, gv = got.get('cycle'), got.get('value')
            self.check(gc == ec and _close(gv, ev, 0.003),
                       'retention point (%s, %s) != (%s, %.4f)' % (gc, gv, ec, ev))
        # ce
        exp_ce = exp.get('ce_points', [])
        got_ce = (m.get('coulombic_efficiency') or {}).get('points', [])
        self.check(len(got_ce) == len(exp_ce),
                   'CE point count %d != %d' % (len(got_ce), len(exp_ce)))
        for got, exp_item in zip(got_ce, exp_ce):
            ec, ev = exp_item[0], exp_item[1]
            gc, gv = got.get('cycle'), got.get('value')
            self.check(gc == ec and _close(gv, ev, 0.003),
                       'CE point (%s, %s) != (%s, %.4f)' % (gc, gv, ec, ev))
        # plotted and skipped
        plotted = m.get('plotted') or {}
        self.check(plotted.get('cycles') == exp.get('plotted_cycles'),
                   'plotted cycles %s != %s' % (plotted.get('cycles'), exp.get('plotted_cycles')))
        self.check(plotted.get('chg') == exp.get('plotted_chg'),
                   'plotted chg %s != %s' % (plotted.get('chg'), exp.get('plotted_chg')))
        self.check(plotted.get('dchg') == exp.get('plotted_dchg'),
                   'plotted dchg %s != %s' % (plotted.get('dchg'), exp.get('plotted_dchg')))
        got_skip = sorted([[s.get('cycle'), s.get('reason')] for s in m.get('skipped_cycles', [])])
        exp_skip = sorted(exp.get('skipped_cycles', []))
        self.check(got_skip == exp_skip, 'skipped %s != %s' % (got_skip, exp_skip))
        # expected curve gids
        exp_curves = {'chg-%d' % c for c in exp.get('plotted_chg', [])} | \
                     {'dchg-%d' % c for c in exp.get('plotted_dchg', [])}
        found = {gid for gid in self.ids if re.match(r'^(chg|dchg)-\d+$', gid)}
        self.check(found == exp_curves,
                   'curve gids %s != expected %s' % (sorted(found), sorted(exp_curves)))

    # ------------------------------------------------------------------
    def run(self):
        if not self.load():
            return self._finish()
        self.index_ids()
        self.check_root_and_fonts()
        self.extract_panels()
        self.check_panel_texts()
        self._require_metrics()
        if isinstance(self.metrics, dict):
            self.check_metrics_geometry()
        self.check_expected()
        return self._finish()

    def _finish(self):
        panels = {}
        for k, p in self.panels.items():
            panels[str(k)] = {
                'rect': list(p['rect']) if p.get('rect') else None,
                'xlim': [round(v, 4) for v in p.get('xlim', ())],
                'ylim': [round(v, 4) for v in p.get('ylim', ())],
                'xticks': p['xtick_count'], 'yticks': p['ytick_count'],
            }
        self.summary['panels'] = panels
        return {
            'ok': not self.failures,
            'checks': self.checks,
            'failures': self.failures[:40],
            'summary': self.summary,
        }


def verify_figure(outdir, expected=None, allow_missing_png=False):
    """Verify output dir; expected may be a dict or path to expected JSON."""
    if expected is not None and not isinstance(expected, dict):
        expected = json.loads(Path(expected).read_text(encoding='utf-8'))
    return _Verifier(outdir, expected, allow_missing_png).run()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print('usage: verify_figure.py <outdir> [--expected expected.json]', file=sys.stderr)
        return 2
    outdir = argv[0]
    expected = None
    rest = argv[1:]
    if rest:
        if len(rest) == 2 and rest[0] == '--expected':
            expected = rest[1]
        else:
            print('usage: verify_figure.py <outdir> [--expected expected.json]', file=sys.stderr)
            return 2
    report = verify_figure(outdir, expected)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
