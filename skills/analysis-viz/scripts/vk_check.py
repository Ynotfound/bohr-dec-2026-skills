'''vizkit verification: re-check that every drawn mark matches the source data and the declared axis scales, plus publication-style checks (axis titles with units, ticks, zero baseline, error-bar definitions, legend/series coverage, colour-vision and grayscale separation, font floor, column width, caption content, result.json contract). Standard library only.'''
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict
import vk_io
import vk_chart
import vk_stats
import vk_style as S

TOL_PX = 0.6
NEUTRAL = {'#FFFFFF', '#111111', '#1A1A1A', '#222222', '#333333', '#444444', '#555555', '#666666', '#E3E3E3', '#DDDDDD', '#D9D9D9', '#000000', '#F5F5F5', '#F7F7F7'}
CVD_MIN_DE = 12.0
GRAY_MIN_DL = 10.0
FONT_MIN_PT = 6.0


class Report:
    def __init__(self):
        self.checks = []

    def add(self, cid, status, detail, panel=None):
        self.checks.append({'id': cid, 'status': status, 'panel': panel, 'detail': str(detail)[:400]})

    def ok(self, cid, detail, panel=None):
        self.add(cid, 'PASS', detail, panel)

    def fail(self, cid, detail, panel=None):
        self.add(cid, 'FAIL', detail, panel)

    def warn(self, cid, detail, panel=None):
        self.add(cid, 'WARN', detail, panel)

    def merge(self, other, prefix=''):
        for c in other.get('checks', []):
            self.checks.append(c)

    def to_dict(self):
        n_fail = sum(1 for c in self.checks if c['status'] == 'FAIL')
        n_warn = sum(1 for c in self.checks if c['status'] == 'WARN')
        n_pass = sum(1 for c in self.checks if c['status'] == 'PASS')
        return {'ok': n_fail == 0, 'summary': {'pass': n_pass, 'warn': n_warn, 'fail': n_fail, 'total': len(self.checks)}, 'checks': self.checks}


def local(tag):
    return tag.split('}')[-1] if '}' in tag else tag


def parse_svg_text(text):
    return ET.fromstring(text)


def read_svg(path):
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def svg_meta(root):
    for el in root.iter():
        if local(el.tag) == 'metadata':
            try:
                return json.loads(el.text or '{}')
            except ValueError as e:
                return {'_error': 'metadata is not valid JSON: ' + str(e)[:80]}
    return {}


def all_elements(root):
    out = []
    for el in root.iter():
        out.append({'tag': local(el.tag), 'a': dict(el.attrib), 'text': (el.text or '').strip()})
    return out


def to_float(s):
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _poly_points(s):
    nums = [n for n in re.split(r'[\s,]+', str(s).strip()) if n]
    pts = []
    for i in range(0, len(nums) - 1, 2):
        x = to_float(nums[i])
        y = to_float(nums[i + 1])
        if x is None or y is None:
            return None
        pts.append((x, y))
    return pts


def _path_bbox(d):
    toks = re.findall(r'[MLHVmlhv]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', str(d))
    pts = []
    i = 0
    cmd = 'M'
    cx = 0.0
    cy = 0.0
    while i < len(toks):
        t = toks[i]
        if t in 'MLHVmlhv':
            cmd = t.upper()
            i += 1
            continue
        if cmd in ('M', 'L'):
            if i + 1 >= len(toks):
                return None
            cx = to_float(toks[i])
            cy = to_float(toks[i + 1])
            i += 2
        elif cmd == 'H':
            cx = to_float(toks[i])
            i += 1
        elif cmd == 'V':
            cy = to_float(toks[i])
            i += 1
        else:
            return None
        if cx is None or cy is None:
            return None
        pts.append((cx, cy))
    if not pts:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def element_bbox(el):
    tag = el['tag']
    a = el['a']

    def g(k, default=None):
        return to_float(a.get(k)) if a.get(k) is not None else default

    if tag == 'circle':
        cx, cy, r = g('cx'), g('cy'), g('r')
        if None in (cx, cy, r):
            return None
        return (cx - r, cy - r, cx + r, cy + r)
    if tag == 'rect':
        x = g('x', 0.0)
        y = g('y', 0.0)
        w, h = g('width'), g('height')
        if None in (w, h):
            return None
        return (x, y, x + w, y + h)
    if tag == 'line':
        x1, y1, x2, y2 = g('x1'), g('y1'), g('x2'), g('y2')
        if None in (x1, y1, x2, y2):
            return None
        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    if tag in ('polygon', 'polyline'):
        pts = _poly_points(a.get('points', ''))
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    if tag == 'path':
        return _path_bbox(a.get('d', ''))
    return None


def bbox_center(bb):
    return ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)


def near(a, b, tol=TOL_PX):
    return a is not None and b is not None and abs(a - b) <= tol


def scales_from(pmeta):
    ax = pmeta.get('x') or {}
    ay = pmeta.get('y') or {}
    sc = {}
    for name, a, vertical in (('x', ax, False), ('y', ay, True)):
        if not a:
            continue
        if a.get('type') == 'band':
            sc[name] = S.BandScale(a['categories'], a['px'][0], a['px'][1], a.get('band_ratio', 0.64))
        elif 'px' not in a or 'min' not in a:
            continue
        elif a.get('type') == 'log':
            sc[name] = S.LogScale(a['min'], a['max'], a['px'][1], a['px'][0]) if vertical else S.LogScale(a['min'], a['max'], a['px'][0], a['px'][1])
        else:
            sc[name] = S.LinearScale(a['min'], a['max'], a['px'][1], a['px'][0]) if vertical else S.LinearScale(a['min'], a['max'], a['px'][0], a['px'][1])
    return sc


def panel_els(els, pid, role=None):
    out = []
    for el in els:
        if el['a'].get('data-panel') != pid:
            continue
        if role is None or el['a'].get('data-role') == role:
            out.append(el)
    return out


def _close(a, b):
    return a is not None and b is not None and abs(a - b) <= 1e-4 * max(1.0, abs(b)) + 1e-6


def check_bar(rep, pmeta, spec, els, header, rows, pcols):
    pid = pmeta['panel']
    sc = scales_from(pmeta)
    xs = sc['x']
    ys = sc['y']
    enc = pmeta['encoding']
    xcol, ycol, ccol = enc.get('x'), enc.get('y'), enc.get('color')
    aggregate = pmeta.get('aggregate', 'mean')
    err_kind = pmeta.get('error_bar')
    cats, seriess, data, dropped, empty, _wide = vk_chart.bar_values(enc, rows)
    expect = {}
    for c in cats:
        for s in seriess:
            cell = data.get((c, s))
            if not cell or not cell['values']:
                continue
            sm = vk_io.summarize(cell['values'])
            expect[(c, s)] = {'n': sm['n'], 'value': vk_chart.agg_value(cell['values'], aggregate), 'err': vk_io.error_magnitude(sm, err_kind) if err_kind else None}
    marks = panel_els(els, pid, 'mark')
    mism = []
    seen = {}
    for el in marks:
        a = el['a']
        key = (a.get('data-x'), a.get('data-series'))
        seen[key] = el
        ex = expect.get(key)
        if ex is None:
            mism.append('unexpected mark %s' % (key,))
            continue
        v = to_float(a.get('data-y'))
        n = int(to_float(a.get('data-n')) or -1)
        if not _close(v, ex['value']):
            mism.append('%s value svg=%s recomputed=%s' % (key, a.get('data-y'), vk_chart.nstr(ex['value'])))
        if n != ex['n']:
            mism.append('%s n svg=%s recomputed=%s' % (key, n, ex['n']))
        e_svg = a.get('data-err', '')
        if err_kind and ex['err'] is not None:
            if e_svg == '' or not _close(to_float(e_svg), ex['err']):
                mism.append('%s err svg=%s recomputed=%s' % (key, e_svg, vk_chart.nstr(ex['err'])))
        elif err_kind and e_svg != '':
            mism.append('%s unexpected error bar svg=%s (recomputed none, n < 2)' % (key, e_svg))
    missing = [str(k) for k in expect if k not in seen]
    if missing:
        mism.append('missing marks for %s' % ', '.join(missing[:5]))
    if mism:
        rep.fail('V10', 'bar marks do not match statistics recomputed from source rows: ' + '; '.join(mism[:4]), pid)
    else:
        rep.ok('V10', 'all %d bar marks match recomputed n / %s / error from source rows' % (len(marks), aggregate), pid)
    ns = len(pmeta.get('series_list') or ['all'])
    ym = pmeta['y']
    if ym['type'] == 'log':
        base_v = ym['min']
    elif ym['min'] <= 0.0 <= ym['max']:
        base_v = 0.0
    else:
        base_v = ym['min'] if ym['min'] > 0.0 else ym['max']
    base_px = ys.map(base_v)
    geo = []
    for el in marks:
        a = el['a']
        bb = element_bbox(el)
        if bb is None:
            geo.append('mark without parseable geometry')
            continue
        v = to_float(a.get('data-y'))
        try:
            ci = xs.categories.index(a.get('data-x'))
            si = (pmeta.get('series_list') or ['all']).index(a.get('data-series')) if ns > 1 else 0
        except ValueError:
            geo.append('unknown category/series %s/%s' % (a.get('data-x'), a.get('data-series')))
            continue
        if v is None:
            geo.append('non-numeric data-y')
            continue
        sub_w = xs.band / ns
        exp_cx = xs.left(ci) + si * sub_w + sub_w / 2.0
        exp_top = min(ys.map(v), base_px)
        exp_h = abs(base_px - ys.map(v))
        cx, cy = bbox_center(bb)
        if not near(cx, exp_cx):
            geo.append('%s/%s centre x %.2f != %.2f' % (a.get('data-x'), a.get('data-series'), cx, exp_cx))
        if not near(bb[1], exp_top) or not near(bb[3] - bb[1], exp_h):
            geo.append('%s/%s top %.2f (exp %.2f) height %.2f (exp %.2f)' % (a.get('data-x'), a.get('data-series'), bb[1], exp_top, bb[3] - bb[1], exp_h))
    if geo:
        rep.fail('V11', 'bar geometry does not reproduce the declared axis mapping: ' + '; '.join(geo[:4]), pid)
    else:
        rep.ok('V11', 'bar tops and heights reproduce y = f(value) on all %d bars (tolerance %.1f px)' % (len(marks), TOL_PX), pid)
    ebs = panel_els(els, pid, 'errorbar')
    n_expected_err = len([k for k, ex in expect.items() if ex['err'] is not None])
    if err_kind:
        egeo = []
        for el in ebs:
            a = el['a']
            bb = element_bbox(el)
            if bb is None:
                egeo.append('errorbar without parseable path')
                continue
            v = to_float(a.get('data-y'))
            e = to_float(a.get('data-err'))
            if v is None or e is None:
                egeo.append('errorbar missing data-y/data-err')
                continue
            cx, cy = bbox_center(bb)
            if not near(cy, ys.map(v)):
                egeo.append('%s centre %.2f != %.2f' % (a.get('data-x'), cy, ys.map(v)))
            if not near((bb[3] - bb[1]) / 2.0, abs(ys.map(v + e) - ys.map(v))):
                egeo.append('%s half-height %.2f != %.2f' % (a.get('data-x'), (bb[3] - bb[1]) / 2.0, abs(ys.map(v + e) - ys.map(v))))
        if len(ebs) != n_expected_err:
            egeo.append('errorbar count %d != expected %d' % (len(ebs), n_expected_err))
        if egeo:
            rep.fail('V12', 'error bar geometry: ' + '; '.join(egeo[:4]), pid)
        else:
            rep.ok('V12', '%d error bars reproduce value +/- error (%s)' % (len(ebs), err_kind), pid)
    tot = sum(int(to_float(el['a'].get('data-n')) or 0) for el in marks)
    if tot == pmeta.get('n_values'):
        rep.ok('V19', 'sum of mark n = %d equals the valid value count; %d rows dropped (missing or non-numeric)' % (tot, dropped), pid)
    else:
        rep.fail('V19', 'sum of mark n = %d differs from valid value count %s' % (tot, pmeta.get('n_values')), pid)
    if dropped and pmeta.get('n_source_rows') and dropped > 0.2 * pmeta['n_source_rows']:
        rep.warn('V19w', '%.0f%% of source rows were dropped (missing or non-numeric x/y); document this in the uncertainty section' % (100.0 * dropped / pmeta['n_source_rows']), pid)
    return dropped


def check_points(rep, pmeta, spec, els, header, rows, pcols):
    pid = pmeta['panel']
    chart = pmeta['chart']
    sc = scales_from(pmeta)
    xs = sc['x']
    ys = sc['y']
    enc = pmeta['encoding']
    xcol, ycol, ccol = enc.get('x'), enc.get('y'), enc.get('color')
    px_meta = pmeta.get('x') or {}
    is_date = bool(px_meta.get('is_date')) or px_meta.get('type') == 'date'
    series, dropped = vk_chart.collect_xy(rows, xcol, ycol, ccol, is_date)
    exp = Counter()
    for s in series:
        for p in series[s]:
            exp[(s, p['xkey'], round(p['y'], 6))] += 1
    marks = panel_els(els, pid, 'mark')
    got = Counter()
    geo = []
    for el in marks:
        a = el['a']
        xkey = a.get('data-x')
        yv = to_float(a.get('data-y'))
        if yv is None:
            geo.append('mark without numeric data-y')
            continue
        got[(a.get('data-series'), xkey, round(yv, 6))] += 1
        bb = element_bbox(el)
        if bb is None:
            geo.append('mark without parseable geometry')
            continue
        xv = float(S.parse_day(xkey)) if is_date else to_float(xkey)
        if xv is None:
            geo.append('mark x=%r not parseable' % xkey)
            continue
        cx, cy = bbox_center(bb)
        if not near(cx, xs.map(xv)):
            geo.append('%s: x px %.2f != %.2f' % (xkey, cx, xs.map(xv)))
        if not near(cy, ys.map(yv)):
            geo.append('%s: y px %.2f != %.2f' % (xkey, cy, ys.map(yv)))
    if got == exp:
        rep.ok('V10', 'all %d plotted marks reproduce the (series, x, y) triples recomputed from source rows' % len(marks), pid)
    else:
        miss = sum((exp - got).values())
        extra = sum((got - exp).values())
        sample = [str(k) for k in list((exp - got).keys())[:2]]
        rep.fail('V10', 'plotted marks differ from source rows: %d missing, %d unexpected (e.g. %s)' % (miss, extra, ', '.join(sample)), pid)
    if geo:
        rep.fail('V11', 'mark centres do not reproduce the axis mapping: ' + '; '.join(geo[:4]), pid)
    else:
        rep.ok('V11', 'all %d mark centres reproduce x = f(x) and y = f(y) within %.1f px' % (len(marks), TOL_PX), pid)
    if chart == 'line' and not pmeta.get('markers_shown'):
        lines = panel_els(els, pid, 'series-line')
        tot = sum(int(to_float(el['a'].get('data-n')) or 0) for el in lines)
        if tot == pmeta.get('n_points'):
            rep.ok('V19', 'line paths carry n = %d points (markers hidden for density); %d rows dropped' % (tot, dropped), pid)
        else:
            rep.fail('V19', 'line path point counts sum to %d but n_points = %s' % (tot, pmeta.get('n_points')), pid)
    elif len(marks) == pmeta.get('n_points') and sum(got.values()) == pmeta.get('n_points'):
        rep.ok('V19', 'mark count %d equals n_points; %d source rows dropped (missing or non-numeric pairs)' % (len(marks), dropped), pid)
    else:
        rep.fail('V19', 'mark count %d != n_points %s' % (len(marks), pmeta.get('n_points')), pid)
    for el in panel_els(els, pid, 'fit-line'):
        a = el['a']
        s = a.get('data-series')
        pts = series.get(s) or []
        xs_v = [p['x'] for p in pts]
        ys_v = [p['y'] for p in pts]
        lr = vk_io.linreg(xs_v, ys_v)
        r = vk_io.pearson(xs_v, ys_v)
        if lr is None:
            rep.fail('V10f', 'fit line drawn for series %s with fewer than 2 points or no x variance' % s, pid)
            continue
        sv = to_float(a.get('data-slope'))
        iv = to_float(a.get('data-intercept'))
        rv = a.get('data-r', '')
        if not _close(sv, lr['slope']) or not _close(iv, lr['intercept']):
            rep.fail('V10f', 'fit line for %s: slope/intercept %s/%s != recomputed %s/%s' % (s, sv, iv, vk_chart.nstr(lr['slope']), vk_chart.nstr(lr['intercept'])), pid)
        elif r is not None and (rv == '' or not _close(to_float(rv), r)):
            rep.fail('V10f', 'fit line for %s: r = %s != recomputed %.4f' % (s, rv, r), pid)
        else:
            rep.ok('V10f', 'OLS fit for %s reproduces slope %s, intercept %s, r = %s on n = %d' % (s, vk_chart.nstr(lr['slope']), vk_chart.nstr(lr['intercept']), (('%.4f' % r) if r is not None else 'n/a'), len(pts)), pid)
    if dropped and pmeta.get('n_source_rows') and dropped > 0.2 * pmeta['n_source_rows']:
        rep.warn('V19w', '%.0f%% of source rows were dropped (missing or non-numeric pairs); document this in the uncertainty section' % (100.0 * dropped / pmeta['n_source_rows']), pid)
    return dropped


def check_box(rep, pmeta, spec, els, header, rows, pcols):
    pid = pmeta['panel']
    sc = scales_from(pmeta)
    xs = sc['x']
    ys = sc['y']
    enc = pmeta['encoding']
    xcol, ycol, ccol = enc.get('x'), enc.get('y'), enc.get('color')
    cats, seriess, data, dropped, empty = vk_chart.grouped_values(rows, xcol, ycol, ccol)
    expect = {}
    for c in cats:
        for s in seriess:
            cell = data.get((c, s))
            if not cell or not cell['values']:
                continue
            expect[(c, s)] = vk_chart.box_stats(cell['values'])
    boxes = panel_els(els, pid, 'box')
    s_list = pmeta.get('series_list') or ['all']
    ns = len(s_list)
    issues = []
    geo = []
    seen = set()
    for el in boxes:
        a = el['a']
        key = (a.get('data-x'), a.get('data-series'))
        seen.add(key)
        ex = expect.get(key)
        if ex is None:
            issues.append('unexpected box %s' % (key,))
            continue
        for attr, ek in (('data-q1', 'q1'), ('data-median', 'median'), ('data-q3', 'q3')):
            if not _close(to_float(a.get(attr)), ex[ek]):
                issues.append('%s %s svg=%s recomputed=%s' % (key, ek, a.get(attr), vk_chart.nstr(ex[ek])))
        n = int(to_float(a.get('data-n')) or -1)
        if n != ex['n']:
            issues.append('%s n svg=%s recomputed=%s' % (key, n, ex['n']))
        bb = element_bbox(el)
        if bb is None:
            geo.append('box without parseable geometry')
            continue
        try:
            ci = xs.categories.index(key[0])
            si = s_list.index(key[1]) if ns > 1 else 0
        except ValueError:
            geo.append('unknown category/series %s' % (key,))
            continue
        sub_w = xs.band / ns
        exp_cx = xs.left(ci) + si * sub_w + sub_w / 2.0
        cx, cy = bbox_center(bb)
        exp_top = ys.map(ex['q3'])
        exp_h = ys.map(ex['q1']) - ys.map(ex['q3'])
        if not near(cx, exp_cx):
            geo.append('%s box centre x %.2f != %.2f' % (key[0], cx, exp_cx))
        if not near(bb[1], exp_top) or not near(bb[3] - bb[1], exp_h):
            geo.append('%s box top/height %.2f/%.2f != %.2f/%.2f' % (key[0], bb[1], bb[3] - bb[1], exp_top, exp_h))
    missing = [str(k) for k in expect if k not in seen]
    if missing:
        issues.append('missing boxes for %s' % ', '.join(missing[:4]))
    if issues:
        rep.fail('V10', 'box statistics do not match recomputed quartiles: ' + '; '.join(issues[:4]), pid)
    else:
        rep.ok('V10', 'all %d boxes reproduce Q1/median/Q3/n recomputed from source rows' % len(boxes), pid)
    wh = panel_els(els, pid, 'whisker')
    med = panel_els(els, pid, 'median')
    outs = Counter()
    for el in panel_els(els, pid, 'outlier'):
        outs[(el['a'].get('data-x'), el['a'].get('data-series'))] += 1
    w_issues = []
    for el in wh:
        a = el['a']
        key = (a.get('data-x'), a.get('data-series'))
        ex = expect.get(key)
        if ex is None:
            w_issues.append('whisker for unknown group %s' % (key,))
            continue
        if not _close(to_float(a.get('data-lo')), ex['ws_lo']) or not _close(to_float(a.get('data-hi')), ex['ws_hi']):
            w_issues.append('%s whiskers svg=%s..%s recomputed=%s..%s' % (key[0], a.get('data-lo'), a.get('data-hi'), vk_chart.nstr(ex['ws_lo']), vk_chart.nstr(ex['ws_hi'])))
        bb = element_bbox(el)
        if bb is not None and key in expect and ns > 0:
            try:
                ci = xs.categories.index(key[0])
                si = s_list.index(key[1]) if ns > 1 else 0
                sub_w = xs.band / ns
                exp_cx = xs.left(ci) + si * sub_w + sub_w / 2.0
                cx, cy = bbox_center(bb)
                if not near(cx, exp_cx) or not near(bb[1], ys.map(ex['ws_hi'])) or not near(bb[3], ys.map(ex['ws_lo'])):
                    geo.append('%s whisker geometry mismatch' % key[0])
            except ValueError:
                pass
    for el in med:
        a = el['a']
        key = (a.get('data-x'), a.get('data-series'))
        ex = expect.get(key)
        if ex is None or not _close(to_float(a.get('data-median')), ex['median']):
            w_issues.append('%s median line value %s != recomputed %s' % (key[0], a.get('data-median'), (vk_chart.nstr(ex['median']) if ex else 'n/a')))
        bb = element_bbox(el)
        if bb is not None and ex is not None and not near(bbox_center(bb)[1], ys.map(ex['median'])):
            geo.append('%s median line y mismatch' % key[0])
    for key, ex in expect.items():
        n_out_svg = outs.get(key, 0)
        if n_out_svg != len(ex['outliers']):
            w_issues.append('%s outlier points %d != recomputed %d' % (key[0], n_out_svg, len(ex['outliers'])))
    if w_issues:
        rep.fail('V12', 'whiskers/median/outliers do not match recomputed 1.5 x IQR rule: ' + '; '.join(w_issues[:4]), pid)
    else:
        rep.ok('V12', 'whiskers (1.5 x IQR), median lines and outlier counts reproduce the recomputed rule on %d boxes' % len(boxes), pid)
    if geo:
        rep.fail('V11', 'box geometry does not reproduce the declared axis mapping: ' + '; '.join(geo[:4]), pid)
    else:
        rep.ok('V11', 'box/whisker/median geometry reproduces y = f(value) on all %d boxes (tolerance %.1f px)' % (len(boxes), TOL_PX), pid)
    tot = sum(int(to_float(el['a'].get('data-n')) or 0) for el in boxes)
    if tot == pmeta.get('n_values'):
        rep.ok('V19', 'sum of box n = %d equals the valid value count; %d rows dropped' % (tot, dropped), pid)
    else:
        rep.fail('V19', 'sum of box n = %d differs from valid value count %s' % (tot, pmeta.get('n_values')), pid)
    return dropped


def check_histogram(rep, pmeta, spec, els, header, rows, pcols):
    pid = pmeta['panel']
    sc = scales_from(pmeta)
    xs = sc['x']
    ys = sc['y']
    vcol = (pmeta['encoding'] or {}).get('x')
    opts = spec.get('options') or {}
    vals = []
    dropped = 0
    for r in rows:
        v = vk_io.parse_number(r.get(vcol, ''))
        if v is None:
            dropped += 1
        else:
            vals.append(v)
    if not vals:
        rep.fail('V10', 'no numeric values to recompute histogram for column %r' % vcol, pid)
        return dropped
    k, lo, hi, rule = vk_chart.choose_bins(vals, opts.get('bins'))
    edges, counts, width = vk_chart.histogram_counts(vals, k, lo, hi)
    exp = [((edges[i] + edges[i + 1]) / 2.0, counts[i]) for i in range(k) if counts[i] > 0]
    marks = panel_els(els, pid, 'mark')
    got = []
    geo = []
    for el in marks:
        a = el['a']
        cx_v = to_float(a.get('data-x'))
        cnt = to_float(a.get('data-y'))
        if cx_v is None or cnt is None:
            geo.append('histogram bar without numeric data-x/data-y')
            continue
        got.append((cx_v, cnt))
        bb = element_bbox(el)
        if bb is None:
            geo.append('histogram bar without geometry')
            continue
        cx, cy = bbox_center(bb)
        if not near(cx, xs.map(cx_v)) or not near(bb[1], ys.map(cnt)) or not near(bb[3], ys.map(0.0)):
            geo.append('bin centre %s: x/top/base px %.2f/%.2f/%.2f != %.2f/%.2f/%.2f' % (a.get('data-x'), cx, bb[1], bb[3], xs.map(cx_v), ys.map(cnt), ys.map(0.0)))
    exp_sorted = sorted(exp)
    got_sorted = sorted(got)
    ok_counts = len(exp_sorted) == len(got_sorted) and all(abs(e[0] - g[0]) <= 1e-4 * max(1.0, abs(e[0])) + 1e-9 and int(round(g[1])) == int(round(e[1])) for e, g in zip(exp_sorted, got_sorted))
    if ok_counts:
        rep.ok('V10', '%d non-empty bins reproduce the recomputed histogram (%s rule, k = %d, width = %s, n = %d)' % (len(marks), rule, k, vk_chart.nstr(width), sum(counts)), pid)
    else:
        rep.fail('V10', 'bar counts/centres differ from the recomputed histogram (expected %d non-empty bins)' % len(exp_sorted), pid)
    if geo:
        rep.fail('V11', 'histogram geometry does not reproduce the axis mapping: ' + '; '.join(geo[:4]), pid)
    else:
        rep.ok('V11', 'bin widths and bar tops reproduce x/y scales on all %d bars' % len(marks), pid)
    tot = sum(int(round(g[1])) for g in got)
    if tot == pmeta.get('n_values') == sum(counts):
        rep.ok('V19', 'sum of bin counts = %d equals n_values and the valid value count; %d rows dropped' % (tot, dropped), pid)
    else:
        rep.fail('V19', 'sum of bin counts = %d != n_values %s (recomputed %d)' % (tot, pmeta.get('n_values'), sum(counts)), pid)
    return dropped


def check_heatmap(rep, pmeta, spec, els, header, rows, pcols):
    pid = pmeta['panel']
    opts = spec.get('options') or {}
    fields = vk_chart.heatmap_fields(spec, pcols)
    vecs, mat, nmat = vk_chart.corr_matrix(rows, fields)
    cells = panel_els(els, pid, 'cell')
    xb = S.BandScale(fields, pmeta['x']['px'][0], pmeta['x']['px'][1], 1.0)
    yb = S.BandScale(fields, pmeta['y']['px'][0], pmeta['y']['px'][1], 1.0)
    issues = []
    geo = []
    seen = set()
    for el in cells:
        a = el['a']
        cf, rf = a.get('data-x'), a.get('data-y')
        seen.add((rf, cf))
        if rf not in fields or cf not in fields:
            issues.append('cell (%s, %s) not in field list' % (rf, cf))
            continue
        i = fields.index(rf)
        j = fields.index(cf)
        r_exp = mat[i][j]
        rv = a.get('data-r', '')
        if r_exp is None:
            if rv != '':
                issues.append('cell (%s, %s) shows r = %s but it is undefined (n < 3 or zero variance)' % (rf, cf, rv))
        elif not _close(to_float(rv), r_exp):
            issues.append('cell (%s, %s) r = %s != recomputed %s' % (rf, cf, rv, vk_chart.nstr(r_exp)))
        n_svg = int(to_float(a.get('data-n')) or -1)
        if n_svg != nmat[i][j]:
            issues.append('cell (%s, %s) n = %s != recomputed %d' % (rf, cf, n_svg, nmat[i][j]))
        bb = element_bbox(el)
        if bb is None:
            geo.append('cell without geometry')
            continue
        cx, cy = bbox_center(bb)
        if not near(cx, xb.center(j)) or not near(cy, yb.center(i)):
            geo.append('cell (%s, %s) centre %.2f/%.2f != %.2f/%.2f' % (rf, cf, cx, cy, xb.center(j), yb.center(i)))
    missing = [(rf, cf) for rf in fields for cf in fields if (rf, cf) not in seen]
    if missing:
        issues.append('missing cells for %s' % ', '.join('%s|%s' % m for m in missing[:4]))
    if issues:
        rep.fail('V10', 'heatmap cells do not match recomputed Pearson r: ' + '; '.join(issues[:4]), pid)
    else:
        rep.ok('V10', 'all %d cells reproduce Pearson r and pairwise n recomputed from source rows' % len(cells), pid)
    if geo:
        rep.fail('V11', 'heatmap cell geometry does not match the band scales: ' + '; '.join(geo[:4]), pid)
    else:
        rep.ok('V11', 'all %d cells sit on the declared square band grid (tolerance %.1f px)' % (len(cells), TOL_PX), pid)
    if len(cells) == pmeta.get('n_cells'):
        rep.ok('V19', 'cell count %d equals n_cells = len(fields)^2' % len(cells), pid)
    else:
        rep.fail('V19', 'cell count %d != n_cells %s' % (len(cells), pmeta.get('n_cells')), pid)
    cb = panel_els(els, pid, 'colorbar')
    labs = panel_els(els, pid, 'colorbar-label')
    cl = panel_els(els, pid, 'cell-label')
    c_issues = []
    if len(cb) != 1:
        c_issues.append('expected 1 colorbar, found %d' % len(cb))
    else:
        lo_c = to_float(cb[0]['a'].get('data-min'))
        hi_c = to_float(cb[0]['a'].get('data-max'))
        exp_rng = pmeta.get('colorbar_range') or []
        if len(exp_rng) != 2 or not _close(lo_c, exp_rng[0]) or not _close(hi_c, exp_rng[1]):
            c_issues.append('colorbar range %s..%s != declared %s' % (lo_c, hi_c, exp_rng))
        if hi_c is None or lo_c is None or hi_c <= lo_c:
            c_issues.append('colorbar range is empty or inverted')
    if len(labs) < 3:
        c_issues.append('colorbar has fewer than 3 labelled ticks')
    if len(cl) != len(cells):
        c_issues.append('%d printed value labels for %d cells' % (len(cl), len(cells)))
    if c_issues:
        rep.fail('V21', 'colour bar / cell labels: ' + '; '.join(c_issues[:4]), pid)
    else:
        rep.ok('V21', 'diverging colour bar spans %s..%s with %d tick labels; every cell prints its value' % (vk_chart.nstr(-(pmeta.get('limit') or 0)), vk_chart.nstr(pmeta.get('limit')), len(labs)), pid)
    return 0


CAPTION_REQS = {
    'bar': [r'(?i)\b(mean|median|average)\b|\u5747\u503c|\u5e73\u5747|\u4e2d\u4f4d', r'(?i)\bn\s*='],
    'grouped_bar': [r'(?i)\b(mean|median|average)\b|\u5747\u503c|\u5e73\u5747|\u4e2d\u4f4d', r'(?i)\bn\s*='],
    'box': [r'(?i)IQR|\u56db\u5206\u4f4d', r'(?i)(median|\u4e2d\u4f4d\u6570)', r'(?i)\bn\s*='],
    'histogram': [r'(?i)\bbins?\b|\u7ec4\u8ddd|\u5206\u7bb1', r'(?i)\bn\s*='],
    'scatter': [r'(?i)(pearson|\br\s*=)|\u76f8\u5173', r'(?i)\bn\s*='],
    'line': [r'(?i)\bn\s*='],
    'heatmap_corr': [r'(?i)(pearson|\br\b)|\u76f8\u5173', r'(?i)\bn\b'],
}


def common_checks(rep, pmeta, spec, els, meta):
    pid = pmeta['panel']
    chart = pmeta['chart']
    titles = {}
    for el in panel_els(els, pid, 'axis-title'):
        titles[el['a'].get('data-axis')] = el['text']
    t_issues = []
    for axis, key in (('x', 'unit_x'), ('y', 'unit_y')):
        t = (titles.get(axis) or '').strip()
        unit = pmeta.get(key)
        if not t:
            t_issues.append('missing %s axis title' % axis)
        elif unit and unit not in t:
            t_issues.append('%s axis title %r does not state the unit %r' % (axis, t, unit))
    if t_issues:
        rep.fail('V13', 'axis labels: ' + '; '.join(t_issues), pid)
    else:
        rep.ok('V13', 'axis titles present and consistent with units: x=%r, y=%r' % (titles.get('x', ''), titles.get('y', '')), pid)
    if chart in ('bar', 'grouped_bar', 'histogram'):
        if (pmeta.get('y') or {}).get('zero'):
            rep.ok('V14', 'length encoding: the value axis includes the zero baseline', pid)
        else:
            just = str(((spec.get('options') or {}).get('zero_justification')) or '').strip()
            if just:
                rep.warn('V14', 'bar axis excludes zero; explicit justification recorded: ' + just[:140], pid)
            else:
                rep.fail('V14', 'bars encode value by length but the y axis excludes zero; set options.zero_baseline=true or justify in options.zero_justification', pid)
    else:
        ym = pmeta.get('y') or {}
        rep.ok('V14', 'position encoding (%s): zero baseline not mandatory; axis spans %s..%s' % (chart, vk_chart.nstr(ym.get('min')), vk_chart.nstr(ym.get('max'))), pid)
    ebs = panel_els(els, pid, 'errorbar')
    if ebs:
        kinds = {el['a'].get('data-kind') for el in ebs}
        text = ' '.join([meta.get('caption') or ''] + [el['text'] for el in panel_els(els, pid, 'legend-label')] + [el['text'] for el in els if el['a'].get('data-role') == 'caption'])
        pats = {'sd': r'(?i)(\bSD\b|std|standard deviation|\u6807\u51c6\u5dee)', 'sem': r'(?i)(\bSEM\b|standard error|\u6807\u51c6\u8bef)', 'ci95': r'(?i)(95%\s*CI|confidence interval|\u7f6e\u4fe1\u533a\u95f4)'}
        missing = [str(k) for k in kinds if not re.search(pats.get(k, r'(?i)(SD|SEM|CI)'), text)]
        if missing:
            rep.fail('V15', 'error bar kind(s) %s not defined in legend or caption (state SD / SEM / 95%% CI explicitly)' % ', '.join(missing), pid)
        else:
            rep.ok('V15', '%d error bars are defined in the legend/caption as %s' % (len(ebs), '/'.join(sorted(str(k) for k in kinds))), pid)
    series = [s for s in (pmeta.get('series_list') or []) if s != 'all']
    legs = panel_els(els, pid, 'legend-item')
    leg_names = {(el['a'].get('data-series') or '') for el in legs} | {el['text'] for el in panel_els(els, pid, 'legend-label')}
    if chart == 'heatmap_corr':
        rep.ok('V16', 'heatmap is keyed by a labelled colour bar (%d tick labels) instead of a categorical legend' % len(panel_els(els, pid, 'colorbar-label')), pid)
    else:
        missing = [s for s in series if s not in leg_names]
        if missing:
            rep.fail('V16', 'legend has no entry for series: ' + ', '.join(missing), pid)
        elif not legs:
            rep.fail('V16', 'no legend entries drawn', pid)
        else:
            rep.ok('V16', '%d legend entries cover %d plotted series%s' % (len(legs), len(series), ' (single-series panel plus encoding keys)' if not series else ''), pid)
    cols = []
    for el in els:
        if el['a'].get('data-panel') != pid:
            continue
        role = el['a'].get('data-role')
        c = ''
        if role in ('mark', 'box', 'rawpoint'):
            c = (el['a'].get('fill') or '').upper()
        elif role in ('series-line', 'fit-line'):
            c = (el['a'].get('stroke') or '').upper()
        if c.startswith('#') and len(c) == 7 and c not in NEUTRAL and c not in cols:
            cols.append(c)
    if chart == 'heatmap_corr':
        rep.ok('V17', 'diverging colour map with printed values; categorical colour-separation check not applicable', pid)
    elif len(cols) <= 1:
        rep.ok('V17', 'single-series colour %s (no pairwise colour separation needed)' % (cols[0] if cols else 'n/a'), pid)
    else:
        pr = S.palette_report(cols)
        base = 'palette %s: min CIELAB dE76 under simulated protanopia/deuteranopia/tritanopia = %.1f / %.1f / %.1f; min grayscale dL* = %.1f' % (','.join(cols), pr['min_de_protan'], pr['min_de_deutan'], pr['min_de_tritan'], pr['min_dl_star'])
        if min(pr['min_de_protan'], pr['min_de_deutan']) >= CVD_MIN_DE:
            if pr['min_dl_star'] >= GRAY_MIN_DL:
                rep.ok('V17', base, pid)
            else:
                hatches = panel_els(els, pid, 'hatch')
                if hatches or chart in ('line', 'scatter'):
                    rep.ok('V17', base + '; low-luminance-contrast pairs are backed up by hatch patterns and/or marker+line-style differences for grayscale print', pid)
                else:
                    rep.fail('V17', base + '; grayscale dL* < %.0f without hatch or marker redundancy' % GRAY_MIN_DL, pid)
            if pr['min_de_tritan'] < 10.0:
                rep.warn('V17t', 'tritanopia-simulated separation is %.1f (below 10); acceptable for the common protan/deutan screen but note it for colour-critical venues' % pr['min_de_tritan'], pid)
        else:
            rep.fail('V17', 'palette %s is not colour-vision-deficiency safe: min dE76 protan/deutan = %.1f / %.1f (threshold %.0f)' % (','.join(cols), pr['min_de_protan'], pr['min_de_deutan'], CVD_MIN_DE), pid)
    cap = ' '.join([meta.get('caption') or ''] + [el['text'] for el in els if el['a'].get('data-role') == 'caption']).strip()
    reqs = CAPTION_REQS.get(chart, [])
    missing = [r for r in reqs if not re.search(r, cap)]
    if not cap:
        rep.fail('V18', 'caption is empty; a caption must let the figure be read without the main text', pid)
    elif missing:
        rep.fail('V18', 'caption lacks required elements for %s (provide an explicit caption in the plan)' % chart, pid)
    else:
        rep.ok('V18', 'caption states sample size and statistic/method (%d characters)' % len(cap), pid)
    bad = []
    for el in els:
        if el['a'].get('data-panel') != pid or el['tag'] not in ('rect', 'line', 'circle', 'text'):
            continue
        for k in ('x', 'y', 'x1', 'y1', 'x2', 'y2', 'cx', 'cy', 'width', 'height', 'r'):
            if k in el['a'] and to_float(el['a'][k]) is None:
                bad.append('%s@%s=%r' % (el['tag'], k, el['a'][k]))
    if bad:
        rep.fail('V20', 'non-numeric or non-finite geometry: ' + ', '.join(bad[:3]), pid)
    else:
        rep.ok('V20', 'geometry attributes on panel elements are all finite numbers', pid)


def tick_checks(rep, pmeta, els):
    pid = pmeta['panel']
    tls = panel_els(els, pid, 'tick-label')
    xs_t = [el for el in tls if el['a'].get('data-axis') == 'x']
    ys_t = [el for el in tls if el['a'].get('data-axis') == 'y']
    ax = pmeta.get('x') or {}
    ay = pmeta.get('y') or {}
    issues = []
    for name, a, items in (('x', ax, xs_t), ('y', ay, ys_t)):
        if a.get('type') == 'band':
            got = sorted(el['a'].get('data-value') or el['text'] for el in items)
            if got != sorted(a.get('categories') or []):
                issues.append('%s tick labels do not list exactly the plotted categories' % name)
            continue
        vals = []
        for el in items:
            dv = el['a'].get('data-value')
            if a.get('is_date') or a.get('type') == 'date':
                d = S.parse_day(dv)
                v = None if d is None else float(d)
            else:
                v = to_float(dv)
            if v is None:
                issues.append('%s tick %r is not numeric' % (name, dv))
            else:
                vals.append(v)
        vals = sorted(vals)
        if len(vals) < 3:
            issues.append('%s axis has fewer than 3 ticks' % name)
            continue
        lo = a.get('min')
        hi = a.get('max')
        eps = 1e-6 * max(1.0, abs(hi or 1.0))
        if vals[0] < lo - eps or vals[-1] > hi + eps:
            issues.append('%s ticks fall outside the declared axis range [%s, %s]' % (name, vk_chart.nstr(lo), vk_chart.nstr(hi)))
        if a.get('type') == 'log':
            lv = [math.log10(v) for v in vals]
            diffs = [lv[i + 1] - lv[i] for i in range(len(lv) - 1)]
        else:
            diffs = [vals[i + 1] - vals[i] for i in range(len(vals) - 1)]
        if diffs and max(diffs) - min(diffs) > 1e-5 * max(1.0, max(abs(d) for d in diffs)):
            issues.append('%s tick spacing is not uniform for a %s axis' % (name, a.get('type')))
        step = abs(diffs[0]) if diffs else abs(hi - lo)
        if vals[0] > lo + step * 1.01 + eps or vals[-1] < hi - step * 1.01 - eps:
            issues.append('%s ticks do not span the declared axis range' % name)
    if issues:
        rep.fail('V13t', 'tick labels inconsistent with the declared axis: ' + '; '.join(issues[:4]), pid)
    else:
        rep.ok('V13t', 'tick labels match axis type, spacing and range (x: %s, y: %s)' % (ax.get('type'), ay.get('type')), pid)


def check_significance(rep, pmeta, spec, els, header, rows, pcols):
    pid = pmeta.get('panel')
    st = pmeta.get('significance')
    spec_st = spec.get('stats') or {}
    spec_op = spec.get('options') or {}
    want = spec_st.get('significance', spec_op.get('significance'))
    want = bool(want) and str(want).lower() not in ('none', 'off', 'no', 'false')
    if not want and not st:
        return
    if want and not st:
        rep.fail('V22', 'significance testing was requested but the panel metadata carries no significance block', pid)
        return
    if not st.get('performed'):
        if want:
            rep.warn('V22', 'significance requested but not computed: ' + str(st.get('reason') or 'fewer than two groups with n >= 3'), pid)
        return
    chart = pmeta.get('chart')
    enc = pmeta.get('encoding') or {}
    xcol, ycol, ccol = enc.get('x'), enc.get('y'), enc.get('color') or enc.get('group')
    grouped = chart in ('grouped_bar', 'box') and bool(ccol)
    wseries = vk_chart.wide_series(enc) if chart in ('bar', 'grouped_bar') else []
    issues = []
    groups, buckets, names = {}, {}, []
    try:
        if wseries:
            _c, _s, wdata, _d, _e, _w = vk_chart.bar_values(enc, rows)
            wcats = list((pmeta.get('x') or {}).get('categories') or [])
            for sr in wseries:
                buckets[sr] = (list(wcats), {})
            for (c, sr), cell in wdata.items():
                if sr in buckets and c in buckets[sr][0]:
                    buckets[sr][1][c] = list(cell.get('values') or [])
        else:
            cats, seriess, data, dropped, empty = vk_chart.grouped_values(rows, xcol, ycol, ccol if grouped else None)
            for (c, sr), cell in data.items():
                lab = '%s|%s' % (c, sr) if grouped else c
                groups[lab] = list(cell.get('values') or [])
            names = list(st.get('groups') or []) + list(st.get('untested') or [])
    except Exception as e:
        rep.fail('V22', 'significance check cannot regroup the source rows: ' + str(e)[:100], pid)
        return
    try:
        alpha = float(st.get('alpha') or 0.05)
    except (TypeError, ValueError):
        alpha = 0.05
    if wseries:
        rec = vk_stats.compare_groups_within(wseries, buckets, alpha=alpha)
    else:
        rec = vk_stats.compare_groups(names, groups, alpha=alpha)
    if rec is None:
        issues.append('recomputed test is undefined (fewer than two groups with n >= 3)')
    else:
        if abs(float(rec.get('alpha') or 0) - alpha) > 1e-12:
            issues.append('alpha %s != %s' % (rec.get('alpha'), alpha))
        mp = dict(((q['a'], q['b']), q) for q in st.get('pairs') or [])
        rp = dict(((q['a'], q['b']), q) for q in rec.get('pairs') or [])
        if set(mp.keys()) != set(rp.keys()):
            issues.append('pair set differs from recomputation (%d vs %d pairs)' % (len(mp), len(rp)))
        else:
            for k in sorted(mp.keys()):
                a, b = mp[k], rp[k]
                for f in ('p_raw', 'p_adj', 'diff', 't', 'df', 'cohen_d'):
                    va, vb = a.get(f), b.get(f)
                    if va is None or vb is None:
                        if (va is None) != (vb is None):
                            issues.append('%s vs %s %s missing on one side' % (k[0], k[1], f))
                    elif abs(float(va) - float(vb)) > 1e-6 * max(1.0, abs(float(vb))):
                        issues.append('%s vs %s %s = %s but recomputes to %.6g' % (k[0], k[1], f, va, vb))
                if a.get('stars') != b.get('stars'):
                    issues.append('%s vs %s stars %r != %r' % (k[0], k[1], a.get('stars'), b.get('stars')))
                if bool(a.get('significant')) != bool(b.get('significant')):
                    issues.append('%s vs %s significance decision differs from recomputation' % (k[0], k[1]))
                ca = a.get('ci95') or []
                cb = b.get('ci95') or []
                if len(ca) != 2 or len(cb) != 2 or max(abs(float(x) - float(y)) for x, y in zip(ca, cb)) > 1e-6 * max(1.0, abs(float(cb[0])), abs(float(cb[1]))):
                    issues.append('%s vs %s 95%% CI %r != %r' % (k[0], k[1], ca, cb))
        if (rec.get('letters') or {}) != (st.get('letters') or {}):
            issues.append('letter display does not match recomputed grouping')
        if sorted(rec.get('untested') or []) != sorted(st.get('untested') or []):
            issues.append('untested group list differs from recomputation')
        om_a, om_b = st.get('omnibus') or {}, rec.get('omnibus') or {}
        if om_a.get('method') != om_b.get('method'):
            issues.append('omnibus method %r != %r' % (om_a.get('method'), om_b.get('method')))
        elif om_a:
            key = 'F' if om_a.get('method') == 'one_way_anova' else ('statistic' if om_a.get('method') == 'welch_t' else 'H')
            va, vb = om_a.get(key), om_b.get(key)
            if va is None or vb is None or abs(float(va) - float(vb)) > 1e-6 * max(1.0, abs(float(vb))):
                issues.append('omnibus %s %r != %r' % (key, va, vb))
            pa, pb = om_a.get('p'), om_b.get('p')
            if pa is None or pb is None or abs(float(pa) - float(pb)) > 1e-6 * max(1.0, abs(float(pb))):
                issues.append('omnibus p %r != %r' % (pa, pb))
            if om_a.get('method') == 'one_way_anova':
                ea, eb = om_a.get('eta2'), om_b.get('eta2')
                if ea is None or eb is None or abs(float(ea) - float(eb)) > 1e-6 * max(1.0, abs(float(eb))):
                    issues.append('omnibus eta2 %r != %r' % (ea, eb))
    letters_meta = st.get('letters') or {}
    drawn = {}
    sig_els = panel_els(els, pid, 'sig-letter')
    for el in sig_els:
        drawn[el['a'].get('data-x') or ''] = (el['text'] or '').strip()
    for lab, lt in letters_meta.items():
        if not lt:
            continue
        if drawn.get(lab) != lt:
            issues.append('letter for %r: metadata %r, drawn %r' % (lab, lt, drawn.get(lab)))
    for lab in drawn:
        if lab not in letters_meta:
            issues.append('unexpected significance letter for unknown group %r' % lab)
    pairs_by_key = dict(((q['a'], q['b']), q) for q in st.get('pairs') or [])
    brack = panel_els(els, pid, 'sig-bracket')
    for el in brack:
        a, b = el['a'].get('data-a'), el['a'].get('data-b')
        pr = pairs_by_key.get((a, b)) or pairs_by_key.get((b, a))
        if pr is None or not pr.get('significant'):
            issues.append('bracket %s vs %s has no significant pair in the metadata' % (a, b))
            continue
        if (el['a'].get('data-stars') or '') != (pr.get('stars') or ''):
            issues.append('bracket %s vs %s stars %r != metadata %r' % (a, b, el['a'].get('data-stars'), pr.get('stars')))
    sigp = [q for q in st.get('pairs') or [] if q.get('significant')]
    if brack and not sigp:
        issues.append('brackets drawn although no pair is significant')
    cap = ' '.join([el['text'] for el in els if el['a'].get('data-role') == 'caption'])
    missing = []
    if cap:
        if not re.search(r'(?i)welch|kruskal|t-test|anova', cap):
            missing.append('test name')
        if not re.search(r'(?i)holm|bonferroni|adjust|corrected', cap):
            missing.append('multiplicity adjustment')
        if not re.search(r'(?i)\*|letter', cap):
            missing.append('star/letter threshold definition')
    kind = 'within-series Welch t-tests' if wseries else 'pairwise Welch t-tests'
    if issues:
        rep.fail('V22', 'significance annotations: ' + '; '.join(issues[:4]), pid)
    elif missing:
        rep.warn('V22', '%d %s with %s adjustment (alpha = %s) and %d letters / %d brackets match the metadata, but the caption does not define: %s' % (len(st.get('pairs') or []), kind, st.get('correction') or 'Holm', alpha, len(drawn), len(brack), ', '.join(missing)), pid)
    else:
        rep.ok('V22', '%d %s with %s adjustment (alpha = %s) reproduce from source rows; %d letters and %d brackets match the metadata' % (len(st.get('pairs') or []), kind, st.get('correction') or 'Holm', alpha, len(drawn), len(brack)), pid)


def check_canvas_bounds(rep, root, vb):
    '''V23: every drawn shape must stay inside the viewBox canvas, so nothing is silently clipped.'''
    if len(vb) != 4 or any(to_float(x) is None for x in vb):
        return
    vx, vy, vw, vh = [to_float(x) for x in vb]
    bad, n = [], [0]
    skip = ('defs', 'symbol', 'pattern', 'clipPath', 'mask', 'marker')

    def walk(node, hidden):
        tag = local(node.tag)
        if tag in skip:
            hidden = True
        a = dict(node.attrib)
        if not hidden and tag in ('rect', 'circle', 'line', 'polygon', 'polyline', 'path') and a.get('data-role') != 'background':
            bb = element_bbox({'tag': tag, 'a': a})
            if bb is not None:
                n[0] += 1
                over = max(vx - bb[0], bb[2] - (vx + vw), vy - bb[1], bb[3] - (vy + vh))
                if over > 1.0:
                    lab = ((str(a.get('data-panel')) + ' ') if a.get('data-panel') else '') + str(a.get('data-role') or tag)
                    bad.append('%s x %.1f..%.1f y %.1f..%.1f overflows the %.1f x %.1f canvas by %.1f px' % (lab, bb[0], bb[2], bb[1], bb[3], vw, vh, over))
        for ch in list(node):
            walk(ch, hidden)

    walk(root, False)
    if bad:
        rep.fail('V23', 'geometry extends beyond the viewBox canvas: ' + '; '.join(bad[:4]))
    elif n[0]:
        rep.ok('V23', 'all %d shape elements stay inside the %.1f x %.1f viewBox canvas (1 px tolerance)' % (n[0], vw, vh))


def verify_figure(fig_spec, svg_text, load_fn):
    rep = Report()
    try:
        root = parse_svg_text(svg_text)
    except ET.ParseError as e:
        rep.fail('V00', 'SVG is not well-formed XML: ' + str(e)[:120])
        return rep.to_dict()
    meta = svg_meta(root)
    els = all_elements(root)
    root_el = {'tag': local(root.tag), 'a': dict(root.attrib), 'text': ''}
    issues = []
    if root_el['tag'] != 'svg':
        issues.append('root element is <%s>, not <svg>' % root_el['tag'])
    w = root_el['a'].get('width', '')
    if not re.match(r'^[0-9.]+mm$', w or ''):
        issues.append('width %r is not declared in mm' % w)
    vb = (root_el['a'].get('viewBox') or '').split()
    if len(vb) != 4 or any(to_float(x) is None for x in vb):
        issues.append('viewBox missing or malformed')
    if root_el['a'].get('role') != 'img':
        issues.append('role="img" missing (accessibility)')
    tags = {el['tag'] for el in els}
    for bad in ('script', 'image', 'foreignObject'):
        if bad in tags:
            issues.append('<%s> is not allowed in a clean vector figure' % bad)
    for el in els:
        for k, v in el['a'].items():
            if k.endswith('href') and not str(v).startswith('#'):
                issues.append('external reference %s=%s' % (k, str(v)[:40]))
    titles = [el['text'] for el in els if el['tag'] == 'title']
    descs = [el['text'] for el in els if el['tag'] == 'desc']
    if not titles or not titles[0].strip():
        issues.append('empty <title>')
    if not descs or not descs[0].strip():
        issues.append('empty <desc>')
    if not meta.get('generator') or not meta.get('panels'):
        issues.append('embedded metadata lacks generator/panels')
    if issues:
        rep.fail('V01', 'SVG container: ' + '; '.join(issues[:5]))
    else:
        rep.ok('V01', 'self-contained SVG: mm canvas, viewBox, role=img, <title>/<desc>, embedded metadata, no external references')
    sizes = []
    for el in els:
        if el['tag'] == 'text':
            fs = to_float(el['a'].get('font-size'))
            if fs is not None:
                sizes.append(fs * 72.0 / 96.0)
    if not sizes:
        rep.fail('V03', 'no text elements found')
    else:
        mn = min(sizes)
        if mn >= FONT_MIN_PT - 1e-6:
            rep.ok('V03', 'minimum font size %.2f pt over %d text elements (max %.2f pt); %.0f pt floor satisfied' % (mn, len(sizes), max(sizes), FONT_MIN_PT))
        else:
            rep.fail('V03', 'minimum font size %.2f pt is below the %.0f pt print floor' % (mn, FONT_MIN_PT))
    wmm = meta.get('width_mm')
    if wmm is not None and (abs(wmm - 89.0) <= 0.5 or abs(wmm - 183.0) <= 0.5):
        rep.ok('V02', 'canvas width %.0f mm matches a standard journal column (89 mm single / 183 mm double)' % wmm)
    else:
        rep.warn('V02', 'canvas width %s mm is neither 89 mm (single column) nor 183 mm (double column); confirm against the target venue' % wmm)
    ff = root_el['a'].get('font-family') or ''
    if 'sans-serif' in ff and any(k in ff for k in ('Noto', 'Source Han', 'WenQuanYi', 'YaHei', 'PingFang')):
        rep.ok('V04', 'text stays live and editable with a generic sans-serif fallback plus CJK-capable families')
    else:
        rep.warn('V04', 'font stack lacks a generic fallback or a CJK-capable family; CJK labels may render inconsistently')
    cap_els = [el['text'] for el in els if el['a'].get('data-role') == 'caption']
    if meta.get('caption') and cap_els:
        rep.ok('V05', 'caption is embedded in <desc> and rendered as %d text lines inside the SVG' % len(cap_els))
        full_w = S.est_text_w(meta.get('caption') or '', 1.0)
        drawn_w = sum(S.est_text_w(t, 1.0) for t in cap_els)
        if drawn_w < 0.85 * full_w and not (meta.get('caption') or '').strip().endswith('...'):
            rep.warn('V05', 'rendered caption text looks shorter than the metadata caption; check line wrapping')
    else:
        rep.fail('V05', 'caption missing from <desc> / rendered text')
    panels_spec = fig_spec.get('panels') or [fig_spec]
    pmetas = meta.get('panels') or []
    if len(pmetas) != len(panels_spec):
        rep.fail('V06', 'metadata lists %d panels while the figure spec has %d' % (len(pmetas), len(panels_spec)))
    cache = {}
    for i, pmeta in enumerate(pmetas):
        spec = panels_spec[i] if i < len(panels_spec) else {}
        src = spec.get('source') or fig_spec.get('source')
        key = json.dumps(src, sort_keys=True, ensure_ascii=False)
        if key not in cache:
            try:
                cache[key] = load_fn(src)
            except Exception as e:
                rep.fail('V09', 'cannot reload source data for panel %s: %s' % (pmeta.get('panel'), str(e)[:120]), pmeta.get('panel'))
                continue
        header, rows, pcols = cache[key]
        chart = pmeta.get('chart')
        if chart in ('bar', 'grouped_bar'):
            check_bar(rep, pmeta, spec, els, header, rows, pcols)
        elif chart in ('line', 'scatter'):
            check_points(rep, pmeta, spec, els, header, rows, pcols)
        elif chart == 'box':
            check_box(rep, pmeta, spec, els, header, rows, pcols)
        elif chart == 'histogram':
            check_histogram(rep, pmeta, spec, els, header, rows, pcols)
        elif chart == 'heatmap_corr':
            check_heatmap(rep, pmeta, spec, els, header, rows, pcols)
        else:
            rep.fail('V09', 'unknown chart type in metadata: %r' % chart, pmeta.get('panel'))
        common_checks(rep, pmeta, spec, els, meta)
        check_significance(rep, pmeta, spec, els, header, rows, pcols)
        tick_checks(rep, pmeta, els)
    check_canvas_bounds(rep, root, vb)
    return rep.to_dict()


def make_loader(base_dir):
    cache = {}

    def load(src):
        key = json.dumps(src, sort_keys=True, ensure_ascii=False)
        if key not in cache:
            header, rows, note = vk_io.load_source(src, base_dir)
            cache[key] = (header, rows, vk_io.profile_table(header, rows))
        return cache[key]

    return load


def verify_result(result, expected_case_id=None, contract_fields=None, out_dir=None):
    rep = Report()
    if not isinstance(result, dict):
        rep.fail('R01', 'result.json is not a JSON object')
        return rep.to_dict()
    cid = result.get('case_id')
    if expected_case_id is not None:
        if cid == expected_case_id:
            rep.ok('R01', 'case_id %r matches the input identifier' % cid)
        else:
            rep.fail('R01', 'case_id %r does not match the input identifier %r' % (cid, expected_case_id))
    elif isinstance(cid, str) and cid.strip():
        rep.ok('R01', 'case_id present: %r' % cid)
    else:
        rep.fail('R01', 'case_id missing (result.json must repeat the input identifier)')
    st = result.get('status')
    if isinstance(st, str) and st.strip():
        rep.ok('R02', 'run status = %r' % st)
    else:
        rep.fail('R02', 'status missing')
    arts = result.get('artifacts')
    if isinstance(arts, list) and arts:
        missing = []
        for a in arts:
            p = a.get('path') if isinstance(a, dict) else a
            if not isinstance(p, str) or not p:
                missing.append(str(a)[:40])
                continue
            full = p if os.path.isabs(p) else os.path.join(out_dir or '.', p)
            if not os.path.isfile(full):
                missing.append(p)
        if missing:
            rep.fail('R03', 'artifacts listed but not found on disk: ' + ', '.join(missing[:5]))
        else:
            rep.ok('R03', '%d listed artifacts exist on disk' % len(arts))
    else:
        rep.fail('R03', 'artifacts list is empty; list every delivered file with its path')
    for key in ('sources', 'uncertainty', 'notes'):
        v = result.get(key)
        n = len(v) if isinstance(v, (list, dict, str)) else 0
        if not v or n == 0:
            rep.warn('R04', '%r section is empty; the brief asks for sources, uncertainty and change/anomaly notes' % key)
        else:
            rep.ok('R04', '%r section present (%d entries)' % (key, n))
    if contract_fields:
        names = [f['name'] if isinstance(f, dict) else str(f) for f in contract_fields]
        missing = [f for f in names if f not in result]
        unmapped = [f for f in names if isinstance(result.get(f), dict) and str(result[f].get('status', '')).lower() == 'unmapped']
        if missing:
            rep.fail('R05', 'output_contract fields missing from result.json: ' + ', '.join(missing))
        elif unmapped:
            rep.warn('R05', 'contract fields present but still unmapped (needs manual completion): ' + ', '.join(unmapped))
        else:
            rep.ok('R05', 'all %d output_contract fields are present and mapped' % len(names))
    else:
        rep.warn('R05', 'no output_contract fields were supplied by case.json; default sections written')
    return rep.to_dict()


def verify_all(plan, out_dir, result=None, expected_case_id=None, contract_fields=None):
    figures = plan.get('figures') or ([plan] if (plan.get('panels') or plan.get('chart')) else [])
    load_fn = make_loader(plan.get('base_dir') or '.')
    out = {'ok': True, 'out_dir': out_dir, 'figures': [], 'result': None, 'summary': {}}
    tot = {'pass': 0, 'warn': 0, 'fail': 0}
    for fig in figures:
        fid = fig.get('figure_id') or 'figure'
        svg_name = fig.get('svg') or (fid + '.svg')
        svg_path = svg_name if os.path.isabs(svg_name) else os.path.join(out_dir, svg_name)
        rep = Report()
        if not os.path.isfile(svg_path):
            rep.fail('V00', 'SVG artifact not found: ' + os.path.basename(svg_path))
            item = {'figure_id': fid, 'svg': os.path.basename(svg_path)}
            item.update(rep.to_dict())
        else:
            try:
                rep_dict = verify_figure(fig, read_svg(svg_path), load_fn)
            except Exception as e:
                r2 = Report()
                r2.fail('V00', 'verification crashed on %s: %s: %s' % (os.path.basename(svg_path), type(e).__name__, str(e)[:140]))
                rep_dict = r2.to_dict()
            item = {'figure_id': fid, 'svg': os.path.basename(svg_path)}
            item.update(rep_dict)
        for k in ('pass', 'warn', 'fail'):
            tot[k] += item['summary'][k]
        out['figures'].append(item)
        if not item['ok']:
            out['ok'] = False
    if result is not None:
        rrep = verify_result(result, expected_case_id=expected_case_id, contract_fields=contract_fields, out_dir=out_dir)
        out['result'] = rrep
        for k in ('pass', 'warn', 'fail'):
            tot[k] += rrep['summary'][k]
        if not rrep['ok']:
            out['ok'] = False
    out['summary'] = tot
    return out
