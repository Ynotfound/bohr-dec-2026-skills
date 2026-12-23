'''Extended panel readers for the reading-figures skill.

Box plots, heatmaps (colorbar calibration plus printed-cell cross-checks),
scatter correlation, caption coverage, image-quality flags and the second
fictional multi-panel demo builder. Standard library only; every helper is
deterministic and reports gaps through the shared flag list instead of guessing.
'''
from __future__ import annotations

import math
import re

from figio import FigError, convert_unit, parse_number, round_with_sigma
from figcal import calibrate_axis, is_extrapolated, value_with_sigma

ERR_KIND_ALIASES = {
    'sd': 'sd', 'std': 'sd', 'stdev': 'sd', 'standard deviation': 'sd', '标准差': 'sd',
    'se': 'se', 'sem': 'se', 'standard error': 'se', 'standard error of mean': 'se', '标准误': 'se',
    'ci': 'ci', '95ci': 'ci', '95% ci': 'ci', '95 % ci': 'ci', '95% confidence interval': 'ci',
    '置信区间': 'ci', '95%置信区间': 'ci',
    'unspecified': 'unspecified', 'unknown': 'unspecified', 'none': 'unspecified', '': 'unspecified',
}


def add_flag(flags, code, severity, message, **extra):
    item = {'code': code, 'severity': severity, 'message': message}
    item.update(extra)
    flags.append(item)


def normalize_err_kind(raw):
    '''Map common SD/SE/CI labels to canonical codes; None means unknown.'''
    if raw is None:
        return 'unspecified'
    text = re.sub(r'[\s_]+', ' ', str(raw).strip().lower())
    if text in ('s.d.', 's.d'):
        text = 'sd'
    elif text in ('s.e.', 's.e'):
        text = 'se'
    elif text in ('c.i.', 'c.i'):
        text = 'ci'
    return ERR_KIND_ALIASES.get(text)


def _sig(x, digits=6):
    if x is None:
        return None
    if x == 0 or not math.isfinite(x):
        return float(x)
    return float(f'{x:.{digits}g}')


def correlation(points):
    '''Pearson correlation on calibrated points; undetermined for degenerate data.'''
    n = len(points)
    if n < 3:
        return {'pearson_r': None, 'n': n, 'reason': 'fewer than 3 points', 'evidence_class': 'undetermined'}
    xs = [p['x'] for p in points]
    ys = [p['y'] for p in points]
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return {'pearson_r': None, 'n': n, 'reason': 'zero variance in x or y', 'evidence_class': 'undetermined'}
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    return {'pearson_r': _sig(r, 6), 'n': n, 'method': 'Pearson correlation on calibrated points', 'evidence_class': 'inferred'}


def axis_summary(cal):
    '''Serialisable summary of one calibrated axis (shared with audit lookup).'''
    return {
        'label': cal.get('label'), 'unit': cal.get('unit'), 'scale': cal.get('scale'),
        'calibrated': bool(cal.get('calibrated')), 'anchors': cal.get('anchors'),
        'residual_px_max': _sig(cal.get('residual_px_max')), 'residual_px_rms': _sig(cal.get('residual_px_rms')),
        'span_value': cal.get('span_value'), 'span_px': cal.get('span_px'), 'direction': cal.get('direction'),
        'a': _sig(cal.get('a'), 8), 'b': _sig(cal.get('b'), 8), 'px_sigma': cal.get('px_sigma'),
        'categories': cal.get('categories') or None,
        'flags': [f['code'] for f in cal.get('flags', [])],
    }


def build_boxes(panel, cals, flags, px_sigma, pid):
    '''Convert box-plot line pixels into median, quartiles, whiskers and outliers.'''
    out = []
    for bi, box in enumerate(panel.get('boxes') or []):
        if not isinstance(box, dict):
            raise FigError(f'panel {pid}: box #{bi + 1} must be an object')
        name = str(box.get('name') or f'box-{bi + 1}')
        wants_right = str(box.get('axis', 'y')).lower() in ('y2', 'right', 'y2_axis')
        axis_key = 'y2_axis' if wants_right else 'y_axis'
        y_cal = cals.get('y2_axis') if wants_right else cals.get('y_axis')
        rec = {'name': name, 'axis': axis_key, 'unit': None, 'evidence_class': 'inferred',
               'status': 'success', 'flags': [], 'locator': box.get('locator')}
        if y_cal is None or not y_cal.get('calibrated'):
            add_flag(flags, 'box_uncalibrated', 'error', f'panel {pid} box {name}: {axis_key} is not calibrated; box statistics are withheld')
            rec['status'] = 'undetermined'
            out.append(rec)
            continue
        rec['unit'] = y_cal.get('unit')
        fields = (('median', 'median_px'), ('q1', 'q1_px'), ('q3', 'q3_px'),
                  ('whisker_low', 'whisker_low_px'), ('whisker_high', 'whisker_high_px'))
        sigmas = {}
        for field, key in fields:
            raw_px = box.get(key)
            if raw_px is None:
                rec[field] = None
                rec[f'{field}_sigma'] = None
                sigmas[field] = None
                continue
            px = parse_number(raw_px, f'panel {pid} box {name} {key}')
            info = value_with_sigma(y_cal, px, px_sigma)
            rec[field] = _sig(info['value'])
            rec[f'{field}_px'] = px
            rec[f'{field}_sigma'] = _sig(info['sigma'])
            sigmas[field] = info['sigma']
            if is_extrapolated(y_cal, px):
                add_flag(flags, 'extrapolated_points', 'warning', f'panel {pid} box {name}: {field} pixel lies outside the tick-anchor span; value is extrapolated')
        core_missing = [f for f in ('median', 'q1', 'q3') if rec.get(f) is None]
        if core_missing:
            text = ', '.join(core_missing)
            add_flag(flags, 'box_incomplete', 'warning', f'panel {pid} box {name}: missing {text} pixel reading(s); those statistics are omitted')
            if rec.get('median') is None:
                rec['status'] = 'undetermined'
        if rec.get('q1') is not None and rec.get('q3') is not None:
            q3v, q1v = rec['q3'], rec['q1']
            rec['iqr'] = _sig(q3v - q1v)
            rec['iqr_sigma'] = _sig(math.hypot(sigmas['q3'] or 0.0, sigmas['q1'] or 0.0))
            if rec['iqr'] < 0:
                add_flag(flags, 'box_order_inconsistent', 'warning', f'panel {pid} box {name}: q3 reads below q1 ({q3v} < {q1v}); check quartile assignments')
        else:
            rec['iqr'] = None
            rec['iqr_sigma'] = None
        for hi_f, lo_f in (('q3', 'median'), ('median', 'q1'), ('whisker_high', 'q3'), ('q1', 'whisker_low')):
            hv, lv = rec.get(hi_f), rec.get(lo_f)
            if hv is not None and lv is not None and hv < lv:
                add_flag(flags, 'box_order_inconsistent', 'warning', f'panel {pid} box {name}: {hi_f} ({hv}) is below {lo_f} ({lv})')
        outliers = []
        for oi, raw in enumerate(box.get('outliers_px') or []):
            px = parse_number(raw, f'panel {pid} box {name} outlier #{oi + 1}')
            info = value_with_sigma(y_cal, px, px_sigma)
            outliers.append({'value': _sig(info['value']), 'sigma': _sig(info['sigma']), 'px': px})
            if is_extrapolated(y_cal, px):
                add_flag(flags, 'extrapolated_points', 'warning', f'panel {pid} box {name}: outlier #{oi + 1} lies outside the tick-anchor span')
        rec['outliers'] = outliers
        rec['n_outliers'] = len(outliers)
        if outliers:
            add_flag(flags, 'outliers_present', 'info', f'panel {pid} box {name}: {len(outliers)} outlier marker(s) recorded separately from whiskers')
        out.append(rec)
    return out


def build_heatmap(panel, pid, px_sigma, flags):
    '''Calibrate a heatmap colorbar and convert recorded cells to data values.'''
    hm = panel.get('heatmap')
    if hm is None and (panel.get('cells') or panel.get('colorbar')):
        hm = {'colorbar': panel.get('colorbar'), 'cells': panel.get('cells'),
              'row_labels': panel.get('row_labels'), 'col_labels': panel.get('col_labels')}
    if hm is None:
        return None
    if not isinstance(hm, dict):
        raise FigError(f'panel {pid}: heatmap must be an object')
    rec = {'row_labels': list(hm.get('row_labels') or []), 'col_labels': list(hm.get('col_labels') or []),
           'cells': [], 'summary': None, 'status': 'success', 'unit': None}
    cb = hm.get('colorbar') or panel.get('colorbar')
    if not isinstance(cb, dict):
        add_flag(flags, 'colorbar_missing', 'error', f'panel {pid}: heatmap has no colorbar/scale definition; cell values are withheld')
        rec['status'] = 'undetermined'
        return {'record': rec, 'colorbar_axis': None}
    try:
        cal = calibrate_axis(cb, what=f'panel {pid} colorbar', px_sigma=px_sigma)
    except FigError as exc:
        raise FigError(f'panel {pid}: {exc}')
    for fl in cal.get('flags', []):
        f2 = dict(fl)
        f2['panel'] = pid
        f2['axis'] = 'colorbar'
        f2['message'] = f'panel {pid} colorbar: {fl["message"]}'
        flags.append(f2)
    axis_info = axis_summary(cal)
    if not cal.get('calibrated'):
        add_flag(flags, 'heatmap_uncalibrated', 'error', f'panel {pid}: colorbar could not be calibrated; cell values are withheld')
        rec['status'] = 'undetermined'
        return {'record': rec, 'colorbar_axis': axis_info}
    rec['unit'] = cal.get('unit')
    row_labels, col_labels = rec['row_labels'], rec['col_labels']
    cells = hm.get('cells') or []
    if not isinstance(cells, list) or not cells:
        add_flag(flags, 'heatmap_empty', 'warning', f'panel {pid}: heatmap has no recorded cells')
        rec['status'] = 'undetermined'
        return {'record': rec, 'colorbar_axis': axis_info}
    seen = set()
    for ci, cell in enumerate(cells):
        if not isinstance(cell, dict):
            add_flag(flags, 'heatmap_cell_invalid', 'error', f'panel {pid}: heatmap cell #{ci + 1} must be an object')
            continue
        row = cell.get('row')
        col = cell.get('col')
        if row is None or col is None:
            add_flag(flags, 'heatmap_cell_invalid', 'error', f'panel {pid}: heatmap cell #{ci + 1} needs row and col')
            continue
        if isinstance(row, int) and 0 <= row < len(row_labels):
            row = row_labels[row]
        if isinstance(col, int) and 0 <= col < len(col_labels):
            col = col_labels[col]
        key = (str(row), str(col))
        if key in seen:
            rk, ck = key
            add_flag(flags, 'heatmap_duplicate_cell', 'error', f'panel {pid}: heatmap cell ({rk}, {ck}) appears more than once; later reading skipped')
            continue
        seen.add(key)
        bar_px = cell.get('bar_px', cell.get('colorbar_px'))
        printed = cell.get('printed', cell.get('printed_value'))
        entry = {'row': key[0], 'col': key[1], 'bar_px': None, 'printed': None, 'pixel_value': None,
                 'pixel_sigma': None, 'value': None, 'sigma': None, 'unit': cal.get('unit'),
                 'evidence_class': 'undetermined', 'locator': cell.get('locator')}
        pixel_ok = False
        if bar_px is not None:
            rk, ck = key
            px = parse_number(bar_px, f'panel {pid} heatmap cell ({rk}, {ck}) bar_px')
            info = value_with_sigma(cal, px, px_sigma)
            entry['bar_px'] = px
            entry['pixel_value'] = _sig(info['value'])
            entry['pixel_sigma'] = _sig(info['sigma'])
            pixel_ok = True
            if is_extrapolated(cal, px):
                add_flag(flags, 'extrapolated_points', 'warning', f'panel {pid} heatmap cell ({rk}, {ck}): colorbar pixel lies outside the tick-anchor span')
        printed_ok = False
        if printed is not None:
            rk, ck = key
            pv = parse_number(printed, f'panel {pid} heatmap cell ({rk}, {ck}) printed value')
            entry['printed'] = _sig(pv)
            printed_ok = True
        if pixel_ok and printed_ok:
            rk, ck = key
            tol = max(2.5 * entry['pixel_sigma'], 0.005 * abs(entry['pixel_value']), 1e-9)
            diff = abs(entry['printed'] - entry['pixel_value'])
            agrees = diff <= tol
            entry['printed_agrees'] = agrees
            if not agrees:
                pv_s, pix_s = entry['printed'], entry['pixel_value']
                add_flag(flags, 'printed_pixel_mismatch', 'warning', f'panel {pid} heatmap cell ({rk}, {ck}): printed {pv_s} differs from colorbar-calibrated {pix_s} by {diff:.4g} (tolerance {tol:.4g})')
        if printed_ok:
            entry['value'] = entry['printed']
            entry['sigma'] = entry['pixel_sigma']
            entry['evidence_class'] = 'direct'
        elif pixel_ok:
            entry['value'] = entry['pixel_value']
            entry['sigma'] = entry['pixel_sigma']
            entry['evidence_class'] = 'inferred'
        else:
            rk, ck = key
            add_flag(flags, 'heatmap_cell_invalid', 'error', f'panel {pid} heatmap cell ({rk}, {ck}): no bar_px or printed value recorded')
            rec['cells'].append(entry)
            continue
        rec['cells'].append(entry)
    expected = []
    if row_labels and col_labels:
        expected = [(str(r), str(c)) for r in row_labels for c in col_labels]
    observed = {(c['row'], c['col']) for c in rec['cells'] if c.get('value') is not None}
    missing = [{'row': r, 'col': c} for r, c in expected if (r, c) not in observed]
    for item in hm.get('missing_cells') or []:
        if isinstance(item, dict) and item.get('row') is not None and item.get('col') is not None:
            pair = (str(item['row']), str(item['col']))
            if pair not in observed and all((m['row'], m['col']) != pair for m in missing):
                missing.append({'row': pair[0], 'col': pair[1]})
    if missing:
        parts = []
        for m in missing:
            parts.append('(' + m['row'] + ', ' + m['col'] + ')')
        add_flag(flags, 'heatmap_missing_cells', 'warning', f'panel {pid}: {len(missing)} heatmap cell(s) have no reading: ' + '; '.join(parts))
    numeric = [c for c in rec['cells'] if c.get('value') is not None]
    if not numeric:
        add_flag(flags, 'heatmap_empty', 'warning', f'panel {pid}: no numeric heatmap cell could be calibrated')
        rec['status'] = 'undetermined'
        rec['summary'] = {'n_cells': 0, 'n_expected': len(expected) or None, 'missing_cells': missing, 'evidence_class': 'undetermined'}
        return {'record': rec, 'colorbar_axis': axis_info}
    lo = min(numeric, key=lambda c: c['value'])
    hi = max(numeric, key=lambda c: c['value'])
    mean = sum(c['value'] for c in numeric) / len(numeric)
    rec['summary'] = {
        'n_cells': len(numeric), 'n_expected': len(expected) or None,
        'min': {'value': _sig(lo['value']), 'sigma': lo.get('sigma'), 'row': lo['row'], 'col': lo['col']},
        'max': {'value': _sig(hi['value']), 'sigma': hi.get('sigma'), 'row': hi['row'], 'col': hi['col']},
        'mean': _sig(mean), 'missing_cells': missing, 'evidence_class': 'inferred',
    }
    return {'record': rec, 'colorbar_axis': axis_info}


def check_quality(panel, pid, flags, out):
    '''Record image-quality caveats and flag measurement locator gaps.'''
    for meas in out.get('measurements') or []:
        if not str(meas.get('locator') or '').strip():
            item = meas.get('item')
            add_flag(flags, 'measurement_locator_missing', 'warning', f'panel {pid} measurement {item}: no locator recorded')
    qual = panel.get('quality')
    if not isinstance(qual, dict):
        return
    clipped = qual.get('clipped')
    if isinstance(clipped, str):
        sides = [clipped] if clipped.strip() else []
    elif isinstance(clipped, (list, tuple)):
        sides = [str(x) for x in clipped]
    else:
        sides = []
    res = qual.get('resolution_px')
    out['quality'] = {'resolution_px': res, 'blurry': bool(qual.get('blurry')),
                      'overexposed': bool(qual.get('overexposed')), 'clipped': sides, 'note': qual.get('note')}
    low = bool(qual.get('blurry'))
    if isinstance(res, (list, tuple)) and len(res) == 2:
        try:
            if min(float(res[0]), float(res[1])) < 300:
                low = True
        except (TypeError, ValueError):
            pass
    if low:
        add_flag(flags, 'low_resolution', 'warning', f'panel {pid}: low-resolution or blurry preview ({res}); pixel readings carry extra uncertainty')
    if qual.get('overexposed'):
        add_flag(flags, 'overexposed', 'warning', f'panel {pid}: overexposed region reported; saturated features are not quantitative')
    if sides:
        add_flag(flags, 'panel_clipped', 'warning', f'panel {pid}: panel is clipped on side(s) ' + ', '.join(sides) + '; missing frame or ticks must not be reconstructed')


def check_captions(sheet, panels):
    '''Validate caption coverage across panels; return (sheet_flags, captions_list, map).'''
    sheet_flags = []
    captions = sheet.get('captions')
    if captions is None:
        captions = []
    if not isinstance(captions, list):
        add_flag(sheet_flags, 'caption_invalid', 'warning', 'reading sheet: captions must be a list of {panel, locator, quote} objects')
        captions = []
    ids = {str(p['id']) for p in panels}
    cap_map, cap_list = {}, []
    for ci, cap in enumerate(captions):
        if not isinstance(cap, dict):
            add_flag(sheet_flags, 'caption_invalid', 'warning', f'reading sheet: caption #{ci + 1} must be an object')
            continue
        pid = str(cap.get('panel') or '').strip()
        item = {'panel': pid, 'locator': cap.get('locator'), 'quote': cap.get('quote'), 'kind': cap.get('kind')}
        cap_list.append(item)
        if not pid or pid not in ids:
            add_flag(sheet_flags, 'caption_panel_unknown', 'warning', f'reading sheet: caption #{ci + 1} refers to panel {pid!r} which is not in panels')
            continue
        if not str(cap.get('locator') or '').strip():
            add_flag(sheet_flags, 'caption_locator_missing', 'warning', f'reading sheet: caption for panel {pid} has no locator')
        if not str(cap.get('quote') or '').strip():
            add_flag(sheet_flags, 'caption_quote_missing', 'warning', f'reading sheet: caption for panel {pid} has no quoted caption text')
        cap_map.setdefault(pid, []).append(item)
    for p in panels:
        pid = str(p['id'])
        if not str(p.get('caption_locator') or '').strip() and not cap_map.get(pid):
            add_flag(p.setdefault('flags', []), 'caption_missing', 'warning', f'panel {pid}: no caption locator or quoted caption entry; reading relies on the image alone')
            if p.get('status') == 'success':
                p['status'] = 'partial'
    return sheet_flags, cap_list, cap_map


def _rounded_pair(value, sigma):
    r = round_with_sigma(value, sigma)
    return r['value'], r['sigma']


def build_case2_result(case, report):
    '''Assemble the answer sheet for the fictional multi-panel Fig. 2 case.'''
    panels = {p['id']: p for p in report['panels']}
    pa, pb, pc, pd, pe = panels['a'], panels['b'], panels['c'], panels['d'], panels['e']
    trend = next(s for s in pa['series'] if s['name'] == 'trend')
    corr = trend['summary']['correlation']['pearson_r']
    box = next(x for x in pb['boxes'] if x['name'] == '低剂量')
    r3_v, r3_s = _rounded_pair(box['median'], box['median_sigma'])
    r4_v, r4_s = _rounded_pair(box['iqr'], box['iqr_sigma'])
    hm = pc['heatmap']
    cell_direct = next(c for c in hm['cells'] if c['row'] == '基因A' and c['col'] == '对照')
    hm_max = hm['summary']['max']
    r7_v, r7_s = _rounded_pair(hm_max['value'], hm_max['sigma'])
    bar = next(x for x in pd['bars'] if x['name'] == '给药')
    r8_v, r8_s = _rounded_pair(bar['value'], bar['sigma'])
    r9_v = bar['error_bar']['upper']
    meas = pe['measurements'][0]
    conv = meas['converted']
    r11_v, r11_s = _rounded_pair(conv['value'], conv['sigma'])
    ann = next(a for a in pd['annotations'] if a.get('type') == 'significance')
    evidence = [
        {'id': 'E1', 'figure': 'Fig. 2', 'panel': 'a', 'kind': 'axis_ticks',
         'locator': 'Fig. 2 panel a, x ticks ０,25,50,75,100 and y ticks 0.01,0.1,1,10',
         'text': 'y tick labels 0.01, 0.1, 1 and 10 are equally spaced; log10 fits with max residual 0.00 px'},
        {'id': 'E2', 'figure': 'Fig. 2', 'panel': 'a', 'kind': 'scatter_points',
         'locator': 'Fig. 2 panel a, series trend, 5 pixel points from px 100 to 420',
         'text': 'caption panel a: black circles show trend; grey triangles show ctrl'},
        {'id': 'E3', 'figure': 'Fig. 2', 'panel': 'b', 'kind': 'box_lines',
         'locator': 'Fig. 2 panel b, box 低剂量: median px 120, q1 px 140, q3 px 100, whiskers px 70 and 180, outlier px 50',
         'text': 'caption panel b: Box plots show median, first and third quartiles and 1.5 IQR whiskers; circles mark outliers.'},
        {'id': 'E4', 'figure': 'Fig. 2', 'panel': 'c', 'kind': 'heatmap_colorbar',
         'locator': 'Fig. 2 panel c, colorbar ticks 0.1/1/10 and cell row 基因A, column 对照 at bar_px 200',
         'text': 'caption panel c: color scale is logarithmic from 0.1 to 10; cell (基因A, 对照) is printed as 1.00.'},
        {'id': 'E5', 'figure': 'Fig. 2', 'panel': 'c', 'kind': 'heatmap_cells',
         'locator': 'Fig. 2 panel c, grid row 基因B, column 处理 has no recorded bar_px or printed value',
         'text': 'no pixel or printed reading is available for cell (基因B, 处理)'},
        {'id': 'E6', 'figure': 'Fig. 2', 'panel': 'd', 'kind': 'bar_and_error_caps',
         'locator': 'Fig. 2 panel d, bar 给药 top px 100, baseline px 280, error caps px 80 and 110',
         'text': 'caption panel d: bars start at the 4 mV baseline; error bars are SD for 对照 and 95% CI for 给药'},
        {'id': 'E7', 'figure': 'Fig. 2', 'panel': 'd', 'kind': 'caption_quote',
         'locator': 'Fig. 2 caption sentence 4, panel d significance bracket',
         'text': '* p<0.05, 双侧 t 检验'},
        {'id': 'E8', 'figure': 'Fig. 2', 'panel': 'e', 'kind': 'scale_bar',
         'locator': 'Fig. 2 panel e, bottom-right scale bar 5 微米 = 80 px; dashed circle 36 px',
         'text': 'scale bar label printed in panel e: 5 微米 (no caption provided for panel e)'},
    ]
    answers = [
        {'id': 'R1', 'value': pa['axes']['y_axis']['scale'], 'evidence_class': 'inferred', 'evidence': ['E1'],
         'locator': 'Fig. 2 panel a, y-axis tick geometry',
         'uncertainty': {'note': 'decided from four log-spaced tick labels at equal pixel steps'},
         'recompute': {'panel': 'a', 'kind': 'axis_scale', 'axis': 'y_axis'}},
        {'id': 'R2', 'value': corr, 'unit': '1', 'evidence_class': 'inferred', 'evidence': ['E2'],
         'locator': 'Fig. 2 panel a, scatter series trend',
         'uncertainty': {'note': 'Pearson r from 5 pixel-calibrated points; unitless and not a causal claim'},
         'recompute': {'panel': 'a', 'kind': 'correlation', 'series': 'trend'}},
        {'id': 'R3', 'value': r3_v, 'unit': 'mV', 'evidence_class': 'inferred', 'evidence': ['E3'],
         'locator': 'Fig. 2 panel b, box 低剂量 median line',
         'uncertainty': {'sigma': r3_s, 'unit': 'mV', 'note': 'median line pixel row 120 on a 0.5 mV per px axis'},
         'recompute': {'panel': 'b', 'kind': 'box', 'name': '低剂量', 'field': 'median'}},
        {'id': 'R4', 'value': r4_v, 'unit': 'mV', 'evidence_class': 'inferred', 'evidence': ['E3'],
         'locator': 'Fig. 2 panel b, box 低剂量 q3 and q1 lines',
         'uncertainty': {'sigma': r4_s, 'unit': 'mV', 'note': 'IQR = q3 minus q1; sigma combines both pixel readings'},
         'recompute': {'panel': 'b', 'kind': 'box', 'name': '低剂量', 'field': 'iqr'}},
        {'id': 'R5', 'value': cell_direct['value'], 'unit': 'a.u.', 'evidence_class': 'direct', 'evidence': ['E4'],
         'locator': 'Fig. 2 panel c, cell row 基因A, column 对照',
         'uncertainty': {'sigma': cell_direct['sigma'], 'unit': 'a.u.', 'note': 'printed cell value 1.00; colorbar pixel reading agrees within tolerance'},
         'recompute': {'panel': 'c', 'kind': 'heatmap_cell', 'row': '基因A', 'col': '对照'}},
        {'id': 'R6', 'value': None, 'evidence_class': 'undetermined', 'evidence': ['E5'],
         'locator': 'Fig. 2 panel c, cell row 基因B, column 处理',
         'reason': 'The cell has no bar_px colour reading and no printed value in the provided material; heatmap_missing_cells flags the gap, so no value is claimed.'},
        {'id': 'R7', 'value': r7_v, 'unit': 'a.u.', 'evidence_class': 'inferred', 'evidence': ['E4'],
         'locator': 'Fig. 2 panel c, observed cells and colorbar',
         'uncertainty': {'sigma': r7_s, 'unit': 'a.u.', 'note': 'maximum observed cell; sigma is that cell colorbar calibration'},
         'recompute': {'panel': 'c', 'kind': 'heatmap_stat', 'field': 'max'}},
        {'id': 'R8', 'value': r8_v, 'unit': 'mV', 'evidence_class': 'inferred', 'evidence': ['E6'],
         'locator': 'Fig. 2 panel d, bar 给药 top and baseline',
         'uncertainty': {'sigma': r8_s, 'unit': 'mV', 'note': 'baseline at 4 mV subtracted; both ends carry 0.5 px uncertainty'},
         'recompute': {'panel': 'd', 'kind': 'bar', 'name': '给药'}},
        {'id': 'R9', 'value': r9_v, 'unit': 'mV', 'evidence_class': 'inferred', 'evidence': ['E6'],
         'locator': 'Fig. 2 panel d, bar 给药 upper error cap',
         'uncertainty': {'sigma': 0.1, 'unit': 'mV', 'note': '95% CI is asymmetric: upper 4.0 mV, lower 2.0 mV; only the upper side is quoted'},
         'recompute': {'panel': 'd', 'kind': 'bar_error', 'name': '给药', 'bound': 'upper'}},
        {'id': 'R10', 'value': ann['p_definition'], 'evidence_class': 'direct', 'evidence': ['E7'],
         'locator': 'Fig. 2 panel d, * bracket over 对照 and 给药; caption sentence 4',
         'uncertainty': {'note': 'threshold wording copied from the caption; no numeric conversion applied'}},
        {'id': 'R11', 'value': r11_v, 'unit': 'nm', 'evidence_class': 'inferred', 'evidence': ['E8'],
         'locator': 'Fig. 2 panel e, dashed circle diameter versus 5 微米 scale bar',
         'uncertainty': {'sigma': r11_s, 'unit': 'nm', 'note': 'scale bar 80 px = 5 微米; low-resolution preview and cropped right edge limit precision'},
         'recompute': {'panel': 'e', 'kind': 'scale_measure', 'item': 'cell diameter'}},
    ]
    return {
        'case_id': case['case_id'],
        'status': report['status'],
        'status_reason': 'Panel c has one cell without any reading (heatmap_missing_cells) and panel e lacks a caption and is a low-resolution, right-cropped preview (caption_missing, low_resolution, panel_clipped, axis_missing); R6 is left undetermined while other answers come from calibrated readings.',
        'figure_id': case.get('figure_id'),
        'results': {'answers': answers,
                    'figure': {'panels': report['panels'], 'counts': report['counts'],
                               'flags': [{'code': f['code'], 'severity': f['severity'], 'panel': f.get('panel'), 'message': f['message']} for f in report['flags']]}},
        'evidence': evidence,
        'uncertainty': [
            {'id': 'U1', 'scope': 'pixel reading', 'note': 'each axis value carries 0.5 px reading uncertainty plus calibration residual RMS'},
            {'id': 'U2', 'scope': 'R5', 'note': 'printed heatmap cell value is direct; the colorbar pixel reading is checked against it within 2.5 sigma'},
            {'id': 'U3', 'scope': 'R3/R4', 'note': 'box quartiles are line positions on a linear axis; whiskers and outliers are reported separately'},
            {'id': 'U4', 'scope': 'R11', 'note': 'panel e is a low-resolution preview with a cropped right edge; pixel uncertainty is not a statistical confidence interval'},
        ],
        'missing': [
            {'id': 'M1', 'what': 'caption for panel e in the supplied material', 'handling': 'caption_missing flagged; the printed scale-bar label in the image is used and the gap is listed'},
            {'id': 'M2', 'what': 'colour and printed value for heatmap cell (基因B, 处理)', 'handling': 'heatmap_missing_cells flagged; R6 left undetermined instead of interpolating'},
            {'id': 'M3', 'what': 'full-resolution image and right frame of panel e', 'handling': 'low_resolution and panel_clipped flagged; no missing ticks or features are reconstructed'},
        ],
        'verification': {'checked': 0, 'issues': 0, 'note': 'pending audit'},
        'changes': [
            {'rev': 1, 'note': 'initial calibrated extraction from assets/example_reading_b.json'},
            {'rev': 2, 'note': 'verification block filled after scripts/figaudit.py recomputed each claim'},
        ],
        'notes': ['Fictional synthetic multi-panel example (Fig. 2) bundled with the skill; mixed Chinese and English labels; not real research data and not official case results.'],
    }
