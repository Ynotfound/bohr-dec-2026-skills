"""Analysis engine for experimental-result interpretation and anomaly triage.

Standard library only (Python 3.10+), deterministic, no I/O.
Statistics: Theil-Sen slope, Mann-Kendall trend test, trend-robust change-point
(two-segment robust line gap; a classic Pettitt helper is kept but not used for decisions),
MAD-based modified z-score on detrended residuals, leave-one-out local deviation.
"""
from __future__ import annotations

import math
import re
from statistics import median

DEFAULTS = {
    'min_series_points': 4,
    'min_change_points': 6,
    'max_change_points': 600,
    'modz_threshold': 3.5,
    'mk_alpha': 0.05,
    'change_point_alpha': 0.01,
    'local_window': 3,
    'local_ratio_threshold': 5.0,
    'saturation_min_run': 3,
    'min_replicates': 3,
    'group_shift_threshold': 3.5,
    'plateau_frac_range': 0.05,
    'max_slope_points': 300,
    'max_mk_points': 500,
    'naive_z_threshold': 2.0,
    'control_names': [],
    'sensor_range': None,
}

CONTROL_KEYS = ('control', 'ctrl', '对照', '空白', 'blank', 'vehicle', 'baseline', 'sham', 'placebo', 'reference')


def merged_options(options=None):
    opts = dict(DEFAULTS)
    for k, v in (options or {}).items():
        if k in opts and v is not None:
            opts[k] = v
    return opts


def is_control_name(name, extra=()):
    if name is None:
        return False
    s = str(name).strip()
    if not s:
        return False
    low = s.lower()
    if any(low == str(e).strip().lower() for e in (list(extra or []) + list(CONTROL_KEYS))):
        return True
    return any(k in low for k in CONTROL_KEYS)


def mad(values, center=None):
    vals = list(values)
    if not vals:
        return 0.0
    c = median(vals) if center is None else center
    return median([abs(v - c) for v in vals])


def quantile(values, p):
    vals = sorted(values)
    if not vals:
        return 0.0
    if len(vals) == 1:
        return float(vals[0])
    k = (len(vals) - 1) * p
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def robust_sigma(values):
    vals = list(values)
    if len(vals) < 2:
        return 0.0
    s = 1.4826 * mad(vals)
    if s > 0:
        return s
    iqr = quantile(vals, 0.75) - quantile(vals, 0.25)
    if iqr > 0:
        return iqr / 1.349
    m = median(vals)
    return 1.2533 * (sum(abs(v - m) for v in vals) / len(vals))


def theil_sen(xs, ys, max_points=300):
    px, py = list(xs), list(ys)
    n = len(px)
    method = 'exact_pairwise_median'
    if n > max_points:
        blocks = 12
        bx, by = [], []
        step = n / float(blocks)
        for b in range(blocks):
            a, z = int(round(b * step)), int(round((b + 1) * step))
            if z > a:
                bx.append(median(px[a:z]))
                by.append(median(py[a:z]))
        px, py = bx, by
        method = 'block_median_pairwise_n_gt_%d' % max_points
    slopes = []
    m = len(px)
    for i in range(m):
        for j in range(i + 1, m):
            dx = px[j] - px[i]
            if dx != 0:
                slopes.append((py[j] - py[i]) / dx)
    if not slopes:
        return {'slope': 0.0, 'intercept': median(list(ys)) if ys else 0.0, 'method': method, 'n_slopes': 0}
    slope = median(slopes)
    intercept = median([y - slope * x for x, y in zip(xs, ys)])
    return {'slope': slope, 'intercept': intercept, 'method': method, 'n_slopes': len(slopes)}


def mann_kendall(ys, alpha=0.05):
    n = len(ys)
    s = 0
    for i in range(n):
        for j in range(i + 1, n):
            d = ys[j] - ys[i]
            s += 1 if d > 0 else (-1 if d < 0 else 0)
    counts = {}
    for y in ys:
        counts[y] = counts.get(y, 0) + 1
    tie = sum(c * (c - 1) * (2 * c + 5) for c in counts.values() if c > 1)
    var = (n * (n - 1) * (2 * n + 5) - tie) / 18.0
    if var <= 0 or n < 3:
        return {'S': s, 'Z': 0.0, 'p': 1.0, 'significant': False, 'direction': 'flat'}
    if s > 0:
        z = (s - 1) / math.sqrt(var)
    elif s < 0:
        z = (s + 1) / math.sqrt(var)
    else:
        z = 0.0
    p = math.erfc(abs(z) / math.sqrt(2.0))
    sig = p < alpha
    return {'S': s, 'Z': round(z, 4), 'p': p, 'significant': sig,
            'direction': 'flat' if not sig else ('increasing' if z > 0 else 'decreasing')}


def pettitt(xs, ys, alpha=0.05, min_points=6, max_points=600):
    n = len(ys)
    if n < min_points:
        return None
    if n > max_points:
        return {'skipped': True, 'reason': 'n=%d exceeds max_change_points=%d' % (n, max_points)}
    uvals = []
    for t in range(n - 1):
        u = 0
        for i in range(t + 1):
            yi = ys[i]
            for j in range(t + 1, n):
                d = yi - ys[j]
                u += 1 if d > 0 else (-1 if d < 0 else 0)
        uvals.append(u)
    k = max(abs(u) for u in uvals)
    if k == 0:
        return {'index': None, 'significant': False, 'p': 1.0, 'K': 0}
    t_idx = max(range(len(uvals)), key=lambda i: abs(uvals[i]))
    p = min(1.0, 2.0 * math.exp(-6.0 * k * k / float(n ** 3 + n ** 2)))
    left = ys[:t_idx + 1]
    right = ys[t_idx + 1:]
    return {'index': t_idx, 'x': xs[t_idx], 'next_x': xs[t_idx + 1], 'K': k, 'p': p, 'significant': p < alpha,
            'left_median': median(left), 'right_median': median(right), 'shift': median(right) - median(left)}


def plateau_segments(xs, ys, frac=0.05, min_windows=2):
    n = len(ys)
    if n < 5:
        return []
    rng = max(ys) - min(ys)
    w = max(3, n // 5)
    flags = []
    for start in range(0, n - w + 1):
        dx = xs[start + w - 1] - xs[start]
        dy = ys[start + w - 1] - ys[start]
        flags.append(abs(dy) <= frac * rng if dx != 0 else True)
    segs = []
    run_start = None
    for i in range(len(flags) + 1):
        f = flags[i] if i < len(flags) else False
        if f and run_start is None:
            run_start = i
        if not f and run_start is not None:
            if i - run_start >= min_windows:
                a = run_start
                b = min(n, i + w - 1)
                segs.append({'x_start': xs[a], 'x_end': xs[b - 1], 'y_median': median(ys[a:b]),
                             'from_index': a, 'to_index': b - 1})
            run_start = None
    return segs


def naive_baseline(series_list, z_threshold=2.0):
    """Naive comparator: one global mean/SD over raw values, no grouping, no detrending, no artifact handling."""
    allvals = [p['y'] for s in series_list for p in s['points']]
    out = {'method': 'global mean +/- SD on raw values; flags |z| > threshold', 'threshold': z_threshold,
           'mean': None, 'sd': None, 'n_values': len(allvals), 'flagged': []}
    if len(allvals) < 3:
        return out
    m = sum(allvals) / len(allvals)
    sd = math.sqrt(sum((v - m) ** 2 for v in allvals) / (len(allvals) - 1))
    out['mean'] = m
    out['sd'] = sd
    if sd <= 0:
        return out
    for s in series_list:
        for p in s['points']:
            z = (p['y'] - m) / sd
            if abs(z) > z_threshold:
                out['flagged'].append({'source': s['source'], 'sheet': s.get('sheet'), 'row': p['row'], 'metric': s['metric'],
                                       'sample': s['dims'].get('sample'), 'batch': s['dims'].get('batch'),
                                       'channel': s['dims'].get('channel'), 'x': p['x'], 'value': p['y'], 'naive_z': round(z, 4)})
    return out


DIM_ROLES = ('sample', 'batch', 'channel', 'group', 'replicate')
_LOW_EMPTY = ('', 'nan', 'none', 'null', 'na', 'n/a')


def _clean_dim(v):
    if v is None:
        return ''
    s = str(v).strip()
    return '' if s.lower() in _LOW_EMPTY else s


def build_series(tables, roles_list, opts):
    """Convert unified tables into per-(source, metric, dims) point series with canonical units.

    Returns (series_list, gaps, quality_flags, unit_notes). Every point keeps its 1-based source row.
    """
    from tables import parse_number, normalize_unit, resolve_unit, MISSING_TOKENS, SENTINEL_VALUES
    smap = {}
    gaps = []
    quality = []
    unit_notes = []
    for table, roles in zip(tables, roles_list):
        rows = table['rows']
        src = table['source']
        sheet = table.get('sheet')
        time_col = roles.get('time')
        x_kind = 'time' if time_col else 'row_index'
        dim_cols = {r: roles.get(r) for r in DIM_ROLES}
        for metric in roles.get('metrics', []):
            col = metric['column']
            for row in rows:
                dims = {r: (_clean_dim(row.get(dim_cols[r])) if dim_cols.get(r) else '') for r in DIM_ROLES}
                rnum = row['_row']
                if x_kind == 'time':
                    x, _xu = parse_number(row.get(time_col))
                    if x is None:
                        gaps.append({'source': src, 'sheet': sheet, 'row': rnum, 'metric': col, 'x': None, 'reason': 'x_not_numeric', 'dims': dims})
                        continue
                else:
                    x = float(row['_data_index'])
                key = (src, sheet or '', col, dims['sample'], dims['batch'], dims['channel'], dims['group'], dims['replicate'])
                if key not in smap:
                    smap[key] = {'source': src, 'sheet': sheet, 'metric': col, 'base': metric['base'], 'x_column': time_col or '_row_index_',
                                 'x_kind': x_kind, 'dims': dict(dims), 'unit_original': metric['unit'], 'unit_canonical': metric['canonical_unit'],
                                 'quantity': metric['quantity'], 'factor': metric['factor'], 'offset': metric['offset'], 'hint': metric['hint'],
                                 'points': [], 'gaps': [], 'unit_mixed': [], 'x_values_seen': []}
                s = smap[key]
                raw = row.get(col)
                if raw is None or (isinstance(raw, str) and raw.strip().lower() in MISSING_TOKENS):
                    g = {'source': src, 'sheet': sheet, 'row': rnum, 'metric': col, 'x': x, 'reason': 'missing', 'raw': '' if raw is None else str(raw)[:20], 'dims': dims}
                    s['gaps'].append(g)
                    gaps.append(g)
                    continue
                val, cell_unit = parse_number(raw)
                if val is None:
                    g = {'source': src, 'sheet': sheet, 'row': rnum, 'metric': col, 'x': x, 'reason': 'non_numeric', 'raw': str(raw)[:40], 'dims': dims}
                    s['gaps'].append(g)
                    gaps.append(g)
                    continue
                if val in SENTINEL_VALUES:
                    g = {'source': src, 'sheet': sheet, 'row': rnum, 'metric': col, 'x': x, 'reason': 'sentinel_suspect', 'raw': str(raw)[:20], 'dims': dims,
                         'note': 'numeric value equals a common missing-code sentinel; excluded from statistics and kept for review'}
                    s['gaps'].append(g)
                    gaps.append(g)
                    quality.append({'flag': 'sentinel_suspect', 'source': src, 'sheet': sheet, 'row': rnum, 'metric': col, 'raw': str(raw)[:20],
                                    'detail': 'value %s looks like a missing-code sentinel (e.g. -999); excluded, not treated as a real reading' % val})
                    continue
                factor, offset, canonical, quantity, unit_used = metric['factor'], metric['offset'], metric['canonical_unit'], metric['quantity'], metric['unit']
                if cell_unit:
                    u = resolve_unit(cell_unit, metric.get('base') or col)
                    if u is None:
                        quality.append({'flag': 'unit_unrecognized', 'source': src, 'sheet': sheet, 'row': rnum, 'metric': col,
                                        'detail': 'cell unit %r is not in the unit table; column unit %r applied unchanged' % (cell_unit, metric['unit'])})
                    else:
                        if canonical is not None and u['canonical'] != canonical:
                            unit_notes.append({'source': src, 'sheet': sheet, 'metric': col, 'detail': 'cell unit %r overrides header unit %r; converted to %s' % (cell_unit, metric['unit'], u['canonical'])})
                            if u['input'] not in s['unit_mixed']:
                                s['unit_mixed'].append(u['input'])
                        factor, offset, canonical, quantity, unit_used = u['factor'], u['offset'], u['canonical'], u['quantity'], u['input']
                y = val * factor + offset
                if x in s['x_values_seen']:
                    quality.append({'flag': 'duplicate_x', 'source': src, 'sheet': sheet, 'row': rnum, 'metric': col, 'x': x,
                                    'detail': 'x value repeated inside one series; both points kept'});
                s['x_values_seen'].append(x)
                s['points'].append({'x': x, 'y': y, 'y_raw': val, 'unit': unit_used, 'row': rnum, 'data_index': row['_data_index']})
    series_list = []
    for key in sorted(smap):
        s = smap[key]
        s['points'].sort(key=lambda p: (p['x'], p['row']))
        s['x_values_seen'] = sorted(set(s['x_values_seen']))
        if s['points']:
            series_list.append(s)
    for i, s in enumerate(series_list, 1):
        s['series_id'] = 'S-%03d' % i
    return series_list, gaps, quality, unit_notes


def _noise_sigma_from_diffs(xs, ys):
    """Robust per-point noise scale from lag-1 differences (unaffected by a single step or outlier)."""
    sl = []
    for i in range(len(xs) - 1):
        dx = xs[i + 1] - xs[i]
        if dx:
            sl.append((ys[i + 1] - ys[i]) / dx)
    if len(sl) < 2:
        return 0.0
    med = median(sl)
    mad_sl = median([abs(v - med) for v in sl])
    return 1.4826 * mad_sl / math.sqrt(2.0) if mad_sl > 0 else 0.0


def change_point_test(xs, ys, sigma_noise, alpha=0.05, min_points=6, max_points=600):
    """Level-shift test: fit a robust line on each side of every split and take the largest normalised gap.

    Pure monotonic trends produce near-zero gaps because each side line follows the trend;
    a genuine step yields a gap at the step location. p is Bonferroni-adjusted over the number of splits.
    """
    n = len(xs)
    if n < max(6, min_points):
        return {'skipped': True, 'reason': 'series shorter than min_change_points=%d' % min_points}
    if n > max_points:
        return {'skipped': True, 'reason': 'n=%d exceeds max_change_points=%d' % (n, max_points)}
    min_side = 3
    min_jump = max(1e-12, 1e-6 * ((max(ys) - min(ys)) if ys else 0.0))
    best = None
    n_splits = 0
    for k in range(min_side - 1, n - min_side):
        xl, yl = xs[:k + 1], ys[:k + 1]
        xr, yr = xs[k + 1:], ys[k + 1:]
        tl = theil_sen(xl, yl, 600)
        tr = theil_sen(xr, yr, 600)
        x_mid = 0.5 * (xs[k] + xs[k + 1])
        jump = (tr['intercept'] + tr['slope'] * x_mid) - (tl['intercept'] + tl['slope'] * x_mid)
        lev = 0.0
        ok = True
        for xseg in (xl, xr):
            m = len(xseg)
            xbar = sum(xseg) / float(m)
            sxx = sum((x - xbar) ** 2 for x in xseg)
            if sxx <= 0:
                ok = False
                break
            lev += 1.0 / m + (x_mid - xbar) ** 2 / sxx
        if not ok:
            continue
        n_splits += 1
        sd = sigma_noise * math.sqrt(lev) if sigma_noise > 0 else 0.0
        if abs(jump) <= min_jump:
            z = 0.0
            p_raw = 1.0
        elif sd > 0:
            z = abs(jump) / sd
            p_raw = math.erfc(z / math.sqrt(2.0))
        elif abs(jump) > 1e-12:
            z = float('inf')
            p_raw = 0.0
        else:
            z = 0.0
            p_raw = 1.0
        if best is None or z > best['z']:
            best = {'index': k, 'x': xs[k], 'next_x': xs[k + 1], 'jump': jump, 'z': z, 'p_raw': p_raw,
                    'left_median': median(yl), 'right_median': median(yr), 'left_slope': tl['slope'], 'right_slope': tr['slope']}
    if best is None:
        return {'skipped': True, 'reason': 'no split with at least %d points on each side' % min_side}
    p_adj = min(1.0, best['p_raw'] * max(1, n_splits))
    return {'index': best['index'], 'x': best['x'], 'next_x': best['next_x'], 'jump': best['jump'], 'z': best['z'],
            'p': p_adj, 'alpha': alpha, 'n_splits': n_splits, 'significant': p_adj < alpha,
            'left_median': best['left_median'], 'right_median': best['right_median'], 'shift': best['jump'],
            'left_slope': best['left_slope'], 'right_slope': best['right_slope']}


def analyze_series(s, opts):
    """Trend, change point, plateau and detrended anomaly screening for one numeric series."""
    pts = s['points']
    n = len(pts)
    xs = [p['x'] for p in pts]
    ys = [p['y'] for p in pts]
    ts = theil_sen(xs, ys, opts['max_slope_points'])
    mk_ys = ys
    mk_note = ''
    mk_cap = int(opts.get('max_mk_points') or 0)
    if mk_cap and n > mk_cap:
        step = int(math.ceil(float(n) / mk_cap))
        mk_ys = ys[::step]
        mk_note = '; mann-kendall subsampled every %d of %d points (max_mk_points=%d)' % (step, n, mk_cap)
    mk = mann_kendall(mk_ys, opts['mk_alpha'])
    plat = plateau_segments(xs, ys, opts['plateau_frac_range'])
    span = xs[-1] - xs[0] if n else 0.0
    resid = [y - (ts['intercept'] + ts['slope'] * x) for x, y in zip(xs, ys)]
    cp = None
    med_res = median(resid) if resid else 0.0
    mad_res = mad(resid, med_res)
    sigma = 1.4826 * mad_res
    scale_zero = sigma <= 0
    sigma_eff = sigma if sigma > 0 else robust_sigma(resid)
    if sigma_eff <= 0:
        sigma_eff = robust_sigma(ys)
    lo, hi = min(ys), max(ys)
    rng = hi - lo
    tol = max(1e-12, rng * 1e-9)
    runs = []
    start = 0
    for i in range(1, n + 1):
        if i < n and abs(ys[i] - ys[start]) <= tol:
            continue
        runs.append((start, i - 1, ys[start]))
        start = i
    sat = set()
    sensor_range = opts.get('sensor_range')
    for a, b, v in runs:
        length = b - a + 1
        at_bound = abs(v - lo) <= tol or abs(v - hi) <= tol
        if length >= opts['saturation_min_run'] and at_bound:
            sat.update(range(a, b + 1))
        elif rng == 0 and length >= opts['min_series_points']:
            sat.update(range(a, b + 1))
    if isinstance(sensor_range, (list, tuple)) and len(sensor_range) == 2:
        for i, y in enumerate(ys):
            for bound in sensor_range:
                try:
                    bf = float(bound)
                except (TypeError, ValueError):
                    continue
                if abs(y - bf) <= max(1e-9, abs(bf) * 1e-9):
                    sat.add(i)
    clean_res = [resid[i] for i in range(n) if i not in sat] or list(resid)
    med_res = median(clean_res)
    mad_res = mad(clean_res, med_res)
    sigma = 1.4826 * mad_res
    # residuals at floating-point noise level (<= 1e-9 of the y range) are treated as zero
    scale_zero = sigma <= tol
    sigma_eff = sigma if sigma > tol else robust_sigma(clean_res)
    if sigma_eff <= tol:
        sigma_eff = 0.0
    clean_idx = [i for i in range(n) if i not in sat]
    cp_x = [xs[i] for i in clean_idx]
    cp_y = [ys[i] for i in clean_idx]
    cp_sig = _noise_sigma_from_diffs(cp_x, cp_y)
    cp = change_point_test(cp_x, cp_y, cp_sig if cp_sig > 0 else sigma_eff, opts['change_point_alpha'], opts['min_change_points'], opts['max_change_points'])
    if cp and not cp.get('skipped') and cp.get('index') is not None:
        cp['index'] = clean_idx[cp['index']]
    flags = []
    if sat:
        sat_rows = [pts[i]['row'] for i in sorted(sat)]
        flags.append({'flag': 'saturated', 'source': s['source'], 'sheet': s.get('sheet'), 'metric': s['metric'], 'series_id': s['series_id'],
                      'rows': sat_rows, 'x_values': [xs[i] for i in sorted(sat)], 'value_canonical': ys[min(sat)],
                      'detail': 'run of >=%d identical readings pinned at a series extreme or declared sensor bound; excluded from anomaly candidates' % opts['saturation_min_run']})
    if scale_zero and n >= opts['min_series_points']:
        flags.append({'flag': 'zero_residual_mad', 'series_id': s['series_id'], 'source': s['source'], 'metric': s['metric'],
                      'detail': 'residual MAD is 0; modified z fell back to IQR/MAD-of-values scale or local deviation only'})
    if s['gaps']:
        flags.append({'flag': 'series_gaps', 'series_id': s['series_id'], 'source': s['source'], 'metric': s['metric'],
                      'rows': [g['row'] for g in s['gaps']], 'n_gaps': len(s['gaps']), 'reasons': sorted(set(g['reason'] for g in s['gaps'])),
                      'detail': 'missing or unusable cells were kept as gaps; they were not filled with zero or interpolated'})
    if s.get('unit_mixed'):
        flags.append({'flag': 'mixed_cell_units', 'series_id': s['series_id'], 'source': s['source'], 'metric': s['metric'],
                      'units_seen': [s['unit_original']] + list(s['unit_mixed']), 'detail': 'cell-level units differed from the header unit; all converted to %s' % s['unit_canonical']})
    anomalies = []
    w = int(opts['local_window'])
    for i in range(n):
        if i in sat:
            continue
        mz = None
        if mad_res > 0 and 1.4826 * mad_res > tol:
            mz = 0.6745 * (resid[i] - med_res) / mad_res
        elif sigma_eff > 0:
            mz = 0.6745 * (resid[i] - med_res) / (sigma_eff / 1.4826)
        nb = [resid[j] for j in range(max(0, i - w), min(n, i + w + 1)) if j != i and j not in sat]
        local_resid = None
        local_ratio = None
        if nb:
            local_resid = resid[i] - median(nb)
            if sigma_eff > 0:
                local_ratio = abs(local_resid) / sigma_eff
            elif abs(local_resid) > tol:
                local_ratio = float('inf')
            else:
                local_ratio = 0.0
        hit_modz = mz is not None and abs(mz) > opts['modz_threshold']
        hit_local = local_ratio is not None and local_ratio > opts['local_ratio_threshold'] and ((resid[i] - med_res) * (local_resid or 0) > 0 or local_ratio == float('inf'))
        if not (hit_modz or hit_local):
            continue
        methods = []
        if hit_modz:
            methods.append('modified_z')
        if hit_local:
            methods.append('local_deviation')
        score = 0.0
        if mz is not None and math.isfinite(mz):
            score = max(score, abs(mz))
        if local_ratio is not None:
            score = max(score, 99.0 if local_ratio == float('inf') else local_ratio * 0.7)
        severity = 'high' if ((mz is not None and abs(mz) >= 5.0) or (local_ratio is not None and local_ratio >= 10.0)) else 'medium'
        anomalies.append({'series_id': s['series_id'], 'source': s['source'], 'sheet': s.get('sheet'), 'row': pts[i]['row'], 'data_index': pts[i].get('data_index'),
                          'metric': s['metric'], 'base': s['base'], 'sample': s['dims'].get('sample', ''), 'batch': s['dims'].get('batch', ''),
                          'channel': s['dims'].get('channel', ''), 'group': s['dims'].get('group', ''), 'replicate': s['dims'].get('replicate', ''),
                          'x': xs[i], 'y_value': ys[i], 'y_raw': pts[i]['y_raw'], 'unit_original': pts[i].get('unit'), 'unit_canonical': s['unit_canonical'],
                          'residual': round(resid[i], 8), 'modified_z': None if mz is None or not math.isfinite(mz) else round(mz, 4),
                          'local_residual': None if local_resid is None else round(local_resid, 8),
                          'local_ratio': None if local_ratio is None or not math.isfinite(local_ratio) else round(local_ratio, 4),
                          'local_ratio_unbounded': local_ratio == float('inf'), 'score': round(score, 4), 'severity': severity,
                          'methods': methods, 'kind': 'series_point'})
    cp_summary = None
    if cp and not cp.get('skipped'):
        cp_summary = {'x': cp.get('x'), 'next_x': cp.get('next_x'), 'index': cp.get('index'),
                      'method': 'two-segment Theil-Sen line gap at every split, max |z|, Bonferroni-adjusted p',
                      'jump': round(cp['jump'], 8), 'z': None if not math.isfinite(cp['z']) else round(cp['z'], 4),
                      'n_splits': cp.get('n_splits'), 'p_value': round(cp['p'], 6) if cp.get('p') is not None else None,
                      'significant': cp.get('significant'), 'alpha': cp.get('alpha'),
                      'left_median': round(cp['left_median'], 8), 'right_median': round(cp['right_median'], 8),
                      'shift': round(cp['shift'], 8), 'left_slope': round(cp['left_slope'], 10), 'right_slope': round(cp['right_slope'], 10)}
        cp_summary['row_before'] = pts[cp['index']]['row'] if cp.get('index') is not None else None
        cp_summary['row_after'] = pts[cp['index'] + 1]['row'] if cp.get('index') is not None and cp['index'] + 1 < n else None
    elif cp and cp.get('skipped'):
        cp_summary = {'skipped': True, 'reason': cp.get('reason')}
    return {'series_id': s['series_id'], 'source': s['source'], 'sheet': s.get('sheet'), 'metric': s['metric'], 'base': s['base'],
            'x_column': s['x_column'], 'x_kind': s['x_kind'], 'dims': dict(s['dims']), 'unit_original': s['unit_original'],
            'unit_canonical': s['unit_canonical'], 'quantity': s['quantity'], 'n_points': n, 'n_gaps': len(s['gaps']),
            'x_range': [xs[0], xs[-1]] if n else [], 'rows': [pts[0]['row'], pts[-1]['row']] if n else [],
            'trend': {'method': 'theil-sen slope + mann-kendall test (%s)%s' % (ts['method'], mk_note), 'slope_per_x': round(ts['slope'], 10),
                      'total_change': round(ts['slope'] * span, 8), 'intercept': round(ts['intercept'], 8), 'span_x': span,
                      'mk_S': mk['S'], 'mk_Z': mk['Z'], 'mk_p': round(mk['p'], 6), 'significant': mk['significant'], 'direction': mk['direction']},
            'change_point': cp_summary,
            'plateau': [{'x_start': p['x_start'], 'x_end': p['x_end'], 'y_median': round(p['y_median'], 8), 'from_row': pts[p['from_index']]['row'], 'to_row': pts[p['to_index']]['row']} for p in plat],
            'stats': {'n': n, 'n_saturated': len(sat), 'resid_mad': round(mad_res, 10), 'resid_sigma': round(sigma, 10), 'sigma_eff': round(sigma_eff, 10), 'scale_zero': scale_zero},
            'anomalies': anomalies, 'flags': flags}


def _tab_anomaly(b, gid, p, kind, methods, score, severity, modified_z, residual, note):
    return {'series_id': gid, 'group_id': gid, 'source': b['source'], 'sheet': b['sheet'], 'row': p['row'], 'rows': [p['row']],
            'data_index': p.get('data_index'), 'metric': b['metric'], 'base': b['base'], 'sample': b['sample'], 'batch': b['batch'],
            'channel': b['channel'], 'group': b['group'], 'replicate': '', 'x': p['x'], 'y_value': p['y'], 'y_raw': p['y_raw'],
            'unit_original': p.get('unit') or b['unit_original'], 'unit_canonical': b['unit_canonical'], 'residual': round(residual, 8),
            'modified_z': None if modified_z is None else round(modified_z, 4), 'local_residual': None, 'local_ratio': None,
            'local_ratio_unbounded': False, 'score': round(score, 4), 'severity': severity, 'methods': methods, 'kind': kind, 'note': note}


def _group_anomaly(r, kind, methods, score, severity, residual, note):
    return {'series_id': r['group_id'], 'group_id': r['group_id'], 'source': r['source'], 'sheet': r['sheet'],
            'row': r['rows'][0] if r['rows'] else None, 'rows': list(r['rows']), 'data_index': None, 'metric': r['metric'], 'base': r['base'],
            'sample': r['sample'], 'batch': r['batch'], 'channel': r['channel'], 'group': r['group'], 'replicate': '', 'x': None,
            'y_value': r['median'], 'y_raw': r['median'], 'unit_original': r['unit_original'], 'unit_canonical': r['unit_canonical'],
            'residual': round(residual, 8), 'modified_z': None, 'local_residual': None, 'local_ratio': None, 'local_ratio_unbounded': False,
            'score': round(score, 4), 'severity': severity, 'methods': methods, 'kind': kind, 'note': note}


def analyze_tabular(short_series, opts):
    """Replicate-level screening for short series (n < min_series_points) plus control-group comparison."""
    buckets = {}
    for s in short_series:
        d = s['dims']
        gk = (s['source'], s.get('sheet') or '', s['metric'], d.get('sample', ''), d.get('batch', ''), d.get('channel', ''), d.get('group', ''))
        b = buckets.get(gk)
        if b is None:
            b = {'source': s['source'], 'sheet': s.get('sheet'), 'metric': s['metric'], 'base': s['base'], 'sample': d.get('sample', ''),
                 'batch': d.get('batch', ''), 'channel': d.get('channel', ''), 'group': d.get('group', ''), 'unit_original': s['unit_original'],
                 'unit_canonical': s['unit_canonical'], 'quantity': s['quantity'], 'points': [], 'x_kinds': set()}
            buckets[gk] = b
        b['points'].extend(s['points'])
        b['x_kinds'].add(s['x_kind'])
    groups = []
    anomalies = []
    flags = []
    scope_flags = []
    short_pending = []
    for n_i, gk in enumerate(sorted(buckets), 1):
        b = buckets[gk]
        b['group_id'] = 'G-%03d' % n_i
        pts = b['points']
        vals = [p['y'] for p in pts]
        n = len(vals)
        med = median(vals) if n else 0.0
        m = mad(vals, med)
        sig = 1.4826 * m
        lo, hi = (min(vals), max(vals)) if n else (0.0, 0.0)
        tol = max(1e-12, (hi - lo) * 1e-9)
        r = {'group_id': b['group_id'], 'source': b['source'], 'sheet': b['sheet'], 'metric': b['metric'], 'base': b['base'],
             'sample': b['sample'], 'batch': b['batch'], 'channel': b['channel'], 'group': b['group'], 'unit_original': b['unit_original'],
             'unit_canonical': b['unit_canonical'], 'quantity': b['quantity'], 'n_values': n, 'median': round(med, 8), 'mad': round(m, 8),
             'robust_sigma': round(sig, 8), 'min': round(lo, 8), 'max': round(hi, 8), 'rows': [p['row'] for p in pts],
             'x_kind': 'pooled' if len(b['x_kinds']) > 1 else sorted(b['x_kinds'])[0],
             'is_control': is_control_name(b['group'], opts['control_names']) or is_control_name(b['sample'], opts['control_names'])}
        groups.append(r)
        if n < 2 or hi - lo <= tol:
            if n < opts['min_replicates']:
                short_pending.append(r)
            continue
        short_note = ('n=%d < min_replicates=%d: small-sample outlier, low confidence' % (n, opts['min_replicates'])) if n < opts['min_replicates'] else ''
        if sig > tol:
            for p in pts:
                mz = 0.6745 * (p['y'] - med) / m
                if abs(mz) > opts['modz_threshold']:
                    anomalies.append(_tab_anomaly(b, r['group_id'], p, 'replicate_outlier', ['modified_z'], abs(mz), 'high' if abs(mz) >= 5.0 else 'medium', mz, p['y'] - med, short_note))
        else:
            counts = {}
            for v in vals:
                counts[v] = counts.get(v, 0) + 1
            mode_val = max(counts.items(), key=lambda kv: (kv[1], -kv[0]))[0]
            for p in pts:
                if abs(p['y'] - mode_val) > tol and p['y'] != mode_val:
                    anomalies.append(_tab_anomaly(b, r['group_id'], p, 'differing_replicate', ['mode_consistency'], 2.0, 'low', None, p['y'] - mode_val,
                                                  'MAD=0: value differs from the repeated majority value; verify transcription before calling it an outlier'))
        if n < opts['min_replicates']:
            flags.append({'flag': 'replicate_shortfall', 'group_id': r['group_id'], 'source': r['source'], 'sheet': r['sheet'], 'metric': r['metric'],
                          'sample': b['sample'], 'batch': b['batch'], 'channel': b['channel'], 'group': b['group'], 'n_values': n,
                          'min_replicates': opts['min_replicates'], 'detail': 'fewer than min_replicates usable values; outlier statistics are weak'})
    scopes = {}
    for r in groups:
        scopes.setdefault((r['source'], r['sheet'] or '', r['metric']), []).append(r)
    pending_by_scope = {}
    for r in short_pending:
        pending_by_scope.setdefault((r['source'], r['sheet'] or '', r['metric']), []).append(r)
    control_scopes = []
    no_control_scopes = []
    for scope in sorted(scopes):
        recs = scopes[scope]
        pend = pending_by_scope.get(scope) or []
        if pend:
            if len(recs) >= 4 and all(r['n_values'] == 1 for r in recs):
                scope_flags.append({'flag': 'single_value_per_sample', 'source': scope[0], 'sheet': scope[1] or None, 'metric': scope[2],
                                    'n_groups': len(recs), 'group_ids': [r['group_id'] for r in recs[:12]], 'min_replicates': opts['min_replicates'],
                                    'detail': 'each group holds a single value (one reading per sample/condition): treated as one-point-per-group data and compared across factor levels instead of emitting one shortfall flag per group'})
            else:
                for r in pend:
                    flags.append({'flag': 'replicate_shortfall', 'group_id': r['group_id'], 'source': r['source'], 'sheet': r['sheet'], 'metric': r['metric'],
                                  'sample': r['sample'], 'batch': r['batch'], 'channel': r['channel'], 'group': r['group'], 'n_values': r['n_values'],
                                  'min_replicates': opts['min_replicates'], 'detail': 'fewer than min_replicates usable values; outlier statistics are weak or undefined'})
        ctrls = [r for r in recs if r['is_control']]
        if ctrls:
            control_scopes.append({'source': scope[0], 'sheet': scope[1] or None, 'metric': scope[2], 'control_groups': [r['group_id'] for r in ctrls]})
            cvals = [p['y'] for r in ctrls for p in buckets_by_id(buckets, r['group_id'])['points']]
            ccenter = median(cvals)
            cscale = robust_sigma(cvals) if len(cvals) >= 2 else 0.0
            scale_source = 'control robust sigma (1.4826*MAD)'
            if cscale <= 0:
                spreads = [r['mad'] * 1.4826 for r in recs if not r['is_control'] and r['mad'] > 0]
                cscale = median(spreads) if spreads else 0.0
                scale_source = 'pooled within-group MAD of non-control groups' if spreads else 'unavailable'
            for r in recs:
                if r['is_control'] or cscale <= 0:
                    continue
                shift = r['median'] - ccenter
                ratio = abs(shift) / cscale
                if ratio > opts['group_shift_threshold']:
                    anomalies.append(_group_anomaly(r, 'group_shift', ['control_shift'], ratio, 'high' if ratio >= 6.0 else 'medium', shift,
                                                    'group median differs from control by %.2f robust sigma (%s)' % (ratio, scale_source)))
        else:
            no_control_scopes.append({'source': scope[0], 'sheet': scope[1] or None, 'metric': scope[2], 'n_groups': len(recs)})
            if len(recs) >= 4:
                for r in recs:
                    others = [o['median'] for o in recs if o['group_id'] != r['group_id']]
                    center = median(others)
                    sc = 1.4826 * mad(others, center)
                    if sc > 0:
                        ratio = abs(r['median'] - center) / sc
                        if ratio > opts['group_shift_threshold']:
                            anomalies.append(_group_anomaly(r, 'extreme_group', ['leave_one_out_group_median'], ratio, 'medium', r['median'] - center,
                                                            'no control arm in this scope; flagged only against peer group medians'))
    return {'groups': groups, 'anomalies': anomalies, 'flags': flags, 'scope_flags': scope_flags, 'control_scopes': control_scopes, 'no_control_scopes': no_control_scopes}


def buckets_by_id(buckets, gid):
    for b in buckets.values():
        if b.get('group_id') == gid:
            return b
    return {'points': []}


def attribute_anomalies(anomalies, series_list, opts):
    """Bind anomalies to batch / channel / sample / time-point dimensions and label each anomaly."""
    total = len(anomalies)
    out = {'clusters': [], 'control_involved': False, 'shared_timepoints': [], 'assignments': []}
    if total == 0:
        return out
    ctrl_flags = [bool(is_control_name(a.get('group'), opts['control_names']) or is_control_name(a.get('sample'), opts['control_names'])) for a in anomalies]
    out['control_involved'] = any(ctrl_flags)
    by_x = {}
    for idx, a in enumerate(anomalies, 1):
        if a.get('x') is None:
            continue
        by_x.setdefault(round(float(a['x']), 9), []).append((idx, a, ctrl_flags[idx - 1]))
    shared_x = set()
    for x in sorted(by_x):
        items = by_x[x]
        if len(set(a.get('series_id') for _, a, _c in items)) >= 2:
            shared_x.add(x)
            out['shared_timepoints'].append({'x': x, 'n_anomalies': len(items), 'control_involved': any(c for _i, _a, c in items),
                                             'refs': [[a['source'], a.get('sheet'), a.get('row')] for _i, a, _c in items],
                                             'anomaly_ids': ['AN-%03d' % i for i, _a, _c in items]})
    clusters = []
    for dim in ('batch', 'channel', 'sample', 'group'):
        d = {}
        for idx, a in enumerate(anomalies, 1):
            v = str(a.get(dim) or '').strip()
            if v:
                d.setdefault(v, []).append((idx, a))
        for v in sorted(d):
            items = d[v]
            k = len(items)
            share = k / float(total)
            if k < 2 or share < 0.6:
                continue
            exposure = max(1, sum(1 for s in series_list if str(s['dims'].get(dim) or '') == v))
            clusters.append({'type': dim + '_cluster', 'dimension': dim, 'value': v, 'size': k, 'share': round(share, 4),
                             'enrichment': round(share / (exposure / float(max(1, len(series_list)))), 4), 'exposure_series': exposure,
                             'series_affected': len(set(a.get('series_id') for _i, a in items)), 'control_involved': any(ctrl_flags[i - 1] for i, _a in items),
                             'anomaly_ids': ['AN-%03d' % i for i, _a in items], 'rows': [[a['source'], a.get('sheet'), a.get('row')] for _i, a in items],
                             'outside': total - k})
    out['clusters'] = []
    by_dim = {}
    for c in clusters:
        by_dim.setdefault(c['dimension'], {})[c['value']] = c
    for idx, a in enumerate(anomalies, 1):
        aid = 'AN-%03d' % idx
        a['id'] = aid
        a['is_control'] = bool(ctrl_flags[idx - 1])
        choice = None
        xkey = None if a.get('x') is None else round(float(a['x']), 9)
        if xkey in shared_x:
            st = next(t for t in out['shared_timepoints'] if t['x'] == xkey)
            label = 'shared_with_control' if (st['control_involved'] or ctrl_flags[idx - 1]) else 'shared_timepoint'
            choice = {'label': label, 'dimension': 'x', 'value': xkey, 'cluster_size': st['n_anomalies'], 'share': round(st['n_anomalies'] / total, 4)}
        if choice is None:
            for dim in ('batch', 'channel', 'sample', 'group'):
                v = str(a.get(dim) or '').strip()
                if v and v in by_dim.get(dim, {}):
                    if dim == 'group' and is_control_name(v, opts['control_names']):
                        continue
                    c = by_dim[dim][v]
                    choice = {'label': dim + '_cluster', 'dimension': dim, 'value': v, 'cluster_size': c['size'], 'share': c['share']}
                    break
        if choice is None:
            choice = {'label': 'isolated', 'dimension': 'point', 'value': '%s#%s' % (a['source'], a.get('row')), 'cluster_size': 1, 'share': round(1 / float(total), 4)}
        a['attribution'] = choice
        out['assignments'].append({'id': aid, 'ref': [a['source'], a.get('sheet'), a.get('row')], 'attribution': choice})
    for i, c in enumerate(clusters, 1):
        c['id'] = 'CL-%02d' % i
    out['clusters'] = clusters
    return out


def _strength(consistency, coverage, artifact_free, control_status):
    """Evidence-strength score in [0, 1]: 0.35 recurrence + 0.25 coverage + 0.20 artifact-free + 0.20 control logic."""
    s = 0.35 * consistency + 0.25 * coverage + 0.20 * artifact_free + 0.20 * control_status
    return round(max(0.0, min(1.0, s)), 3)


def _atoms(ids, amap):
    out = []
    for i in ids:
        a = amap.get(i)
        if a:
            out.append([a['source'], a.get('sheet'), a.get('row')])
    return out


def _srcs(rows):
    return sorted(set(str(r[0]) for r in rows if r))


def _is_ctrl_dims(dims, opts):
    return any(is_control_name(dims.get(k), opts['control_names']) for k in ('group', 'sample'))


def build_causes(anomalies, attr, series_results, tab, quality, gaps, series_list, opts, ctx):
    """Rule-based cause candidates ranked by evidence strength; each keeps support, counter-evidence and confounds."""
    amap = {a['id']: a for a in anomalies}
    total = len(anomalies)
    n_points = sum(r['stats']['n'] for r in series_results)
    sat_points = sum(r['stats']['n_saturated'] for r in series_results)
    sat_flags = [f for r in series_results for f in r['flags'] if f['flag'] == 'saturated']
    artifact_free = round(1.0 - (sat_points / float(n_points)), 3) if n_points else 1.0
    control_present = bool(ctx.get('control_present'))
    causes = []

    def add(rule, statement, ids, support, against, confound, strength, confirm, context):
        causes.append({'id': None, 'rule': rule, 'statement': statement, 'status': 'hypothesis_ranked_by_evidence',
                       'target_anomalies': list(ids), 'target_rows': _atoms(ids, amap), 'support': support, 'against': against,
                       'confound_risk': confound, 'evidence_strength': strength,
                       'confidence': 'high' if strength >= 0.75 else ('medium' if strength >= 0.5 else 'low'),
                       'what_would_confirm': confirm, 'requires_expert_confirmation': True, 'context': context})

    if sat_flags:
        rows = [[f['source'], f.get('sheet'), r] for f in sat_flags for r in f['rows']]
        add('R01_SATURATION_OR_CLIPPING',
            '部分读数连续重复并钉在序列极值或量程边界（疑似量程饱和/传感器截断），应先按测量伪迹处理，不计入原因推断',
            [], [{'claim': 'saturated run(s) of >=%d identical readings pinned at a series extreme or declared sensor bound' % opts['saturation_min_run'],
                  'rows': rows, 'source': _srcs(rows)}],
            ['个别饱和点也可能是真实超量程事件而非截断，需核对设备量程与原始记录'],
            '把截断值当作真实物理响应会低估响应幅度并误导趋势判断', _strength(1.0, 1.0, 1.0, 0.5),
            ['回查原始记录确认是否等于设备满量程', '降量程或换量程复测同一点'], {'dimension': 'range', 'value': opts.get('sensor_range')})

    gap_flags = [f for r in series_results for f in r['flags'] if f['flag'] == 'series_gaps']
    if quality or gap_flags:
        dq_rows = [[q['source'], q.get('sheet'), q.get('row')] for q in quality if q.get('row') is not None]
        gap_rows = [[f['source'], f.get('sheet'), row] for f in gap_flags for row in f['rows']]
        kinds = sorted(set([q['flag'] for q in quality] + (['series_gaps'] if gap_flags else [])))
        n_flagged = len(quality) + sum(f['n_gaps'] for f in gap_flags)
        add('R02_DATA_QUALITY', '数据质量疑点（%s）：缺测按空缺保留、未插补；哨兵值/未知单位/重复 x 已单列，需在解释前修正或确认' % ', '.join(kinds), [],
            [{'claim': 'data-quality flags: ' + ', '.join(kinds), 'rows': (dq_rows + gap_rows)[:60], 'source': _srcs(dq_rows + gap_rows)}],
            ['缺测与哨兵值可能只是录入习惯（如用 -999 表示无信号），并非真实读数'],
            '把缺测当 0 或把哨兵值当读数会制造假异常', _strength(1.0, min(1.0, n_flagged / float(max(1, n_flagged + n_points))), 1.0, 0.5),
            ['核对缺测/哨兵来源与设备日志', '确认单位定义与列含义'], {'dimension': 'quality', 'value': kinds})

    for c in attr['clusters']:
        dim, v, ids = c['dimension'], c['value'], c['anomaly_ids']
        consistency = 1.0 if c['series_affected'] >= 2 else 0.6
        coverage = min(1.0, c['share'])
        control_status = 0.2 if c['control_involved'] else (1.0 if _scope_has_control(c.get('scope'), series_list, tab, opts) else 0.5)
        strength = _strength(consistency, coverage, artifact_free, control_status)
        outside = c['outside']
        if dim == 'batch':
            rule = 'R03_BATCH_FACTOR'
            statement = '异常集中在批次 %s（%d/%d 条，覆盖 %d 条序列），优先排查该批次的材料/试剂批号、装夹与操作差异' % (v, c['size'], total, c['series_affected'])
            confound = '批次常与时间、操作人员共线；若该批次集中在某时间段，无法与时间因素区分'
            confirm = ['调取该批次耗材/试剂批号与操作记录', '更换批次后盲法复测同类样本', '核对同批次未异常序列是否使用同一耗材']
        elif dim == 'channel':
            rule = 'R04_CHANNEL_FACTOR'
            statement = '异常集中在通道/传感器 %s（%d/%d 条，覆盖 %d 条序列），优先排查该通道的接线、零点、校准与量程设置' % (v, c['size'], total, c['series_affected'])
            confound = '通道效应可能与样本位置/测量顺序混淆；换通道复测才能确认'
            confirm = ['交换通道或更换传感器复测同一样本', '核对该通道的校准与零点记录', '比较同一样本在其他通道的读数']
        elif dim == 'sample':
            rule = 'R05_SAMPLE_FACTOR'
            statement = '异常集中在样本 %s（%d/%d 条，覆盖 %d 条序列），提示样本个体差异或该样本的制备/装夹问题' % (v, c['size'], total, c['series_affected'])
            confound = '单个样本的问题可能与它所在的批次/通道重叠，需交叉核对'
            confirm = ['复核该样本的制备、装夹与原始记录', '取同批次平行样本复测', '检查样本编号是否在现场被写错']
        else:
            rule = 'R05_GROUP_LEVEL'
            statement = '异常集中在组别 %s（%d/%d 条），该组可能受处理以外的组水平因素影响' % (v, c['size'], total)
            confound = '组别差异可能来自分组时已存在的基线差异或测量位置，不必然是处理造成的'
            confirm = ['核对分组与随机化记录', '补测基线/对照', '按组核对测量顺序与位置']
        support = [{'claim': '%d of %d anomalies share %s=%s across %d series (enrichment %.2fx over exposed-series share)' % (c['size'], total, dim, v, c['series_affected'], c['enrichment']),
                    'rows': c['rows'], 'source': _srcs(c['rows'])}]
        against = []
        if outside > 0:
            outside_rows = _atoms([a['id'] for a in anomalies if a['id'] not in ids and str(a.get(dim) or '') != v][:10], amap)
            against.append('%d anomalies fall outside %s=%s (%s)' % (outside, dim, v, ', '.join('%s#%s' % (r[0], r[2]) for r in outside_rows[:5])))
        if c['exposure_series'] > c['series_affected']:
            against.append('%d of %d exposed series in %s=%s show no anomaly' % (c['exposure_series'] - c['series_affected'], c['exposure_series'], dim, v))
        if c['control_involved']:
            against.append('control arm is also anomalous: weakens a treatment-specific attribution')
        add(rule, statement, ids, support, against, confound, strength, confirm, {'dimension': dim, 'value': v, 'cluster_id': c['id']})

    for st in attr['shared_timepoints']:
        ids = st['anomaly_ids']
        n_series_st = len(set(amap[i]['series_id'] for i in ids))
        coverage = min(1.0, st['n_anomalies'] / float(total))
        consistency = 1.0 if n_series_st >= 2 else 0.6
        control_status = 1.0 if st['control_involved'] else (0.3 if _scope_has_control(st.get('scope'), series_list, tab, opts) else 0.5)
        strength = _strength(consistency, coverage, artifact_free, control_status)
        if st['control_involved']:
            rule = 'R06_SHARED_WITH_CONTROL'
            statement = '处理组与对照组在 x=%s 同时出现异常，提示共性因素（环境波动、设备漂移、试剂批次或操作事件），而非处理效应本身' % st['x']
            confound = '对照同时异常也可能因对照在处理组附近测量而产生串扰；需核对测量顺序'
            confirm = ['核对 x=%s 前后的设备日志、环境记录与操作变更' % st['x'], '比较同时间点对照与处理组的偏移方向与幅度', '重测该时间点']
        else:
            rule = 'R07_SHARED_TIMEPOINT'
            statement = '多个序列在 x=%s 同时出现异常点，提示一次性共同事件（操作、设备、环境）或记录错位' % st['x']
            confound = '多个序列同一 x 异常可能只是偶然同点或该 x 处采样条件变化'
            confirm = ['核对 x=%s 的原始记录与设备日志' % st['x'], '重测该时间点并检查相邻点']
        support = [{'claim': '%d anomalies at x=%s across %d series' % (st['n_anomalies'], st['x'], n_series_st),
                    'rows': st['refs'], 'source': _srcs(st['refs'])}]
        add(rule, statement, ids, support, ['not all series show an anomaly at this x'], confound, strength, confirm, {'dimension': 'x', 'value': st['x']})

    cps = [(r, r['change_point']) for r in series_results if r['change_point'] and r['change_point'].get('significant')]
    if cps:
        coverage = min(1.0, len(cps) / float(max(1, len(series_results))))
        consistency = sum(max(0.0, 1.0 - float(cp['p_value'] or 0.0) / opts['change_point_alpha']) for _r, cp in cps) / len(cps)
        ctrl_cp = any(_is_ctrl_dims(r['dims'], opts) for r, _cp in cps)
        control_status = 1.0 if ctrl_cp else (0.3 if any(_scope_has_control([r['source'], r['metric']], series_list, tab, opts) for r, _cp in cps) else 0.5)
        rows = [[r['source'], r.get('sheet'), cp['row_before']] for r, cp in cps] + [[r['source'], r.get('sheet'), cp['row_after']] for r, cp in cps]
        detail = '; '.join('%s: x=%s p=%.4g shift=%.4g' % (r['series_id'], cp['x'], cp['p_value'], cp['shift']) for r, cp in cps[:6])
        add('R08_CHANGE_POINT', '检测到显著阶梯/拐点（两段稳健直线外推差检验，Bonferroni 校正 p<%.2g）：%s；可能对应中途参数或流程变更、试件进入新阶段，需对照日志确认' % (opts['change_point_alpha'], detail),
            [], [{'claim': 'significant change points in %d of %d analysed series' % (len(cps), len(series_results)), 'rows': rows, 'source': _srcs(rows)}],
            ['阶跃也可能来自试件本身的物理转折（如屈服、饱和前非线性），不必然是操作变更'],
            '把阶跃当工艺变更会误导后续实验；把工艺变更当物理转折会错过关键日志线索',
            _strength(consistency, coverage, artifact_free, control_status),
            ['核对拐点前后参数设置/操作日志', '在拐点附近加密采样确认渐变还是突变', '检查不同序列拐点是否同一日历时间'],
            {'dimension': 'x', 'value': [cp['x'] for _r, cp in cps[:6]]})

    sig_trends = [r for r in series_results if r['trend']['significant']]
    if sig_trends:
        up = sum(1 for r in sig_trends if r['trend']['direction'] == 'increasing')
        down = len(sig_trends) - up
        consistency = max(up, down) / float(len(sig_trends))
        coverage = len(sig_trends) / float(max(1, len(series_results)))
        ctrl_trend = any(_is_ctrl_dims(r['dims'], opts) for r in sig_trends)
        control_status = 1.0 if ctrl_trend else (0.5 if not any(_scope_has_control([r['source'], r['metric']], series_list, tab, opts) for r in sig_trends) else 0.3)
        rows = [[r['source'], r.get('sheet'), rw] for r in sig_trends for rw in (r['rows'] or [])]
        detail = '; '.join('%s %s slope/x=%.4g (MK Z=%.2f, p=%.4g)' % (r['series_id'], r['trend']['direction'], r['trend']['slope_per_x'], r['trend']['mk_Z'], r['trend']['mk_p']) for r in sig_trends[:6])
        if ctrl_trend:
            statement = '单调趋势（Theil–Sen + Mann–Kendall）：%d/%d 序列显著（上 %d / 下 %d），对照序列同样变化 → 优先怀疑基线漂移或系统趋势' % (len(sig_trends), len(series_results), up, down)
        elif consistency >= 0.8 and len(sig_trends) >= 2:
            statement = '单调趋势（Theil–Sen + Mann–Kendall）：%d/%d 序列同向显著（上 %d / 下 %d），提示共性时间因素或全局漂移，也可能是各组的共同响应' % (len(sig_trends), len(series_results), up, down)
        else:
            statement = '单调趋势（Theil–Sen + Mann–Kendall）：%d/%d 序列显著（上 %d / 下 %d），方向不一致，更可能是各组自身响应' % (len(sig_trends), len(series_results), up, down)
        add('R09_TREND_OR_DRIFT', statement, [], [{'claim': detail, 'rows': rows, 'source': _srcs(rows)}],
            ['显著趋势也可能是真实处理效应（如加载过程中读数递增）'], '把真实剂量/加载响应误判为漂移，或反之；趋势≠因果',
            _strength(consistency, coverage, artifact_free, control_status),
            ['核对对照/空白序列在相同 x 下的趋势', '检查设备零点漂移记录', '比较处理组与对照的斜率差'],
            {'direction': 'increasing' if up >= down else 'decreasing', 'n_significant': len(sig_trends)})

    if tab and tab['flags']:
        rs = tab['flags']
        rows = [[f['source'], f.get('sheet'), (f.get('rows') or [None])[0]] for f in rs]
        add('R10_REPLICATE_SHORTFALL', '部分组可用重复数不足（< min_replicates=%d），离群判定与组间比较功效不足' % opts['min_replicates'], [],
            [{'claim': '%d group(s) below min_replicates: %s' % (len(rs), ', '.join('%s n=%d' % (f['group_id'], f['n_values']) for f in rs[:10])),
              'rows': rows, 'source': _srcs(rows)}],
            ['低重复组的偏差可能来自真实个体差异而非测量误差'], '把功效不足导致的“未达显著”当成“无效应”',
            _strength(1.0, min(1.0, len(rs) / float(max(1, len(tab['groups'])))), 1.0, 0.5),
            ['补足到 >= %d 个独立重复' % max(3, int(opts['min_replicates'])), '检查重复是否真正独立（同一孔或同一次装夹不算独立）'],
            {'n_groups_short': len(rs)})

    gs = [a['id'] for a in anomalies if a['kind'] == 'group_shift']
    if gs:
        rows = _atoms(gs, amap)
        values = ', '.join(sorted(set('%s (score %.2f)' % (amap[i]['group'] or amap[i]['sample'] or amap[i]['group_id'], amap[i]['score']) for i in gs))[:8])
        add('R11_GROUP_SHIFT_VS_CONTROL', '组水平相对对照的稳健偏移：%s；可能反映处理效应，也可能来自分组基线差异、批次或位置混杂' % values, gs,
            [{'claim': '%d group(s) differ from control or peers beyond %.1fx robust sigma' % (len(gs), opts['group_shift_threshold']), 'rows': rows, 'source': _srcs(rows)}],
            ['全组整体偏移也可能由测量批次或位置效应造成'], '把组间差异直接当作处理效应（相关不等于因果）',
            _strength(0.8, min(1.0, len(gs) / float(max(1, len(tab['groups'])))), artifact_free, 0.8),
            ['设置空白/阴性对照并随机化分组与测量顺序', '核对偏离组是否集中于同一批次或通道'], {'groups': [amap[i]['group'] for i in gs]})

    covered = set()
    for c in causes:
        covered.update(c['target_anomalies'])
    uncovered = [a['id'] for a in anomalies if a['id'] not in covered]
    if uncovered:
        rows = _atoms(uncovered, amap)
        add('R12_UNEXPLAINED', '有 %d 条异常未被任何维度（批次/通道/样本/时间点）或规则解释；现有数据不足以归因，先按未解释异常处理并复测' % len(uncovered), uncovered,
            [{'claim': 'anomalies without cluster or rule coverage', 'rows': rows, 'source': _srcs(rows)}],
            ['样本量小或阈值偏严时，孤立异常可能只是尾部波动'], '未排除测量误差/录入错误就构造机理故事',
            _strength(0.6, len(uncovered) / float(max(1, total)), artifact_free, 0.5),
            ['按原条件盲法复测这些点（n>=3）', '核对原始记录与录入', '检查是否与设备换档或校准时间重合'], {'n_uncovered': len(uncovered)})

    causes.sort(key=lambda c: (-c['evidence_strength'], c['rule']))
    for i, c in enumerate(causes, 1):
        c['id'] = 'C-%02d' % i
    return causes


def _rows_text(rows, limit=8):
    if not rows:
        return '(no rows)'
    parts = ['%s#%s' % (r[0], r[2] if len(r) > 2 and r[2] is not None else '?') for r in rows[:limit]]
    more = '' if len(rows) <= limit else ' (+%d more)' % (len(rows) - limit)
    return ', '.join(parts) + more


def _metrics_for_rows(rows, anomalies, series_results):
    want = set((str(r[0]), r[2]) for r in rows)
    ms = set()
    for a in anomalies:
        if (str(a['source']), a.get('row')) in want:
            ms.add(a['metric'])
    for s in series_results:
        hit = any((str(s['source']), rw) in want for rw in (s.get('rows') or []))
        if not hit:
            for f in s['flags']:
                if any((str(f.get('source') or s['source']), rw) in want for rw in (f.get('rows') or [])):
                    hit = True
                    break
        if hit:
            ms.add(s['metric'])
    return sorted(ms)


def build_review_steps(causes, anomalies, series_results, tab, quality, opts, ctx):
    """Turn each cause candidate into concrete, executable second-person checks with pass/fail criteria."""
    steps = []

    def add_step(cause, action_type, rows, fields, instruction, pass_criterion, fail_action, minutes, owner):
        rows = list(rows or [])
        steps.append({'id': 'RV-%02d' % (len(steps) + 1), 'cause_id': cause['id'] if cause else None, 'rule': cause['rule'] if cause else 'GLOBAL_RECHECK',
                      'action_type': action_type, 'targets': {'files': _srcs(rows), 'rows': rows[:60],
                                                              'row_refs': ['%s#%s' % (r[0], r[2] if len(r) > 2 and r[2] is not None else '?') for r in rows[:60]], 'fields': fields},
                      'instruction': instruction, 'pass_criterion': pass_criterion, 'fail_action': fail_action,
                      'estimated_minutes': minutes, 'owner_hint': owner})

    def rows_of(c):
        return c['target_rows'] or (c['support'][0]['rows'] if c['support'] else [])

    mr = int(opts['min_replicates'])
    thr = float(opts['modz_threshold'])
    for c in causes:
        rows = rows_of(c)
        files = _srcs(rows) or ['-']
        ftxt = ', '.join(files)
        rtxt = _rows_text(rows)
        fields = _metrics_for_rows(rows, anomalies, series_results) or ['value']
        ftxt2 = '/'.join(fields)
        x = c.get('context') or {}
        rule = c['rule']
        if rule == 'R01_SATURATION_OR_CLIPPING':
            add_step(c, 'log_crosscheck', rows, fields,
                     '打开 %s，定位 %s 行的 %s 列：逐行核对原始读数是否等于或接近设备量程边界（配置 sensor_range 或设备满量程），并确认连续重复次数 >= %d；同时调取对应时段的量程/增益档位日志。' % (ftxt, rtxt, ftxt2, int(opts['saturation_min_run'])),
                     '若原始记录同样钉在边界且连续 >= %d 点 → 判定为饱和伪迹并从原因推断中剔除；用剩余非饱和点重跑脚本。' % int(opts['saturation_min_run']),
                     '若原始记录未达到量程或与表格不一致 → 回到原始导出文件核对换算与录入，更正后重跑。', 15, 'experiment operator')
        elif rule == 'R02_DATA_QUALITY':
            add_step(c, 'data_lookup', rows, fields,
                     '逐行打开 %s 的 %s 行，对照原始记录确认：缺测单元格是否确实未记录、哨兵值（如 -999）是否表示“无信号”、单元格单位是否与表头一致、x 是否重复。' % (ftxt, rtxt),
                     '每个被标记单元格都有明确处置（缺失 / 哨兵 / 更正后的真实读数）；缺失保持空缺、不插补为 0。',
                     '无法确认来源的值继续保持 excluded，并在结果中维持该不确定性。', 20, 'data analyst')
        elif rule == 'R03_BATCH_FACTOR':
            v = x.get('value')
            add_step(c, 'batch_check', rows, fields,
                     '调取批次 %s 的样本清单、耗材/试剂批号与当日操作记录；打开 %s 的 %s 行（%s）逐行核对原始读数与录入；对该批次涉及的样本更换批次后盲法复测（每样本 >= %d 个重复）。' % (v, ftxt, rtxt, ftxt2, mr),
                     '更换批次复测后异常消失或偏移缩小到 < %.1f 倍稳健 σ，且同批次未异常序列使用不同耗材 → 支持批次因素。' % thr,
                     '若更换批次后异常仍在 → 排除批次因素，转向通道/样本假设。', 45, 'experiment operator')
        elif rule == 'R04_CHANNEL_FACTOR':
            v = x.get('value')
            add_step(c, 'channel_check', rows, fields,
                     '检查通道/传感器 %s 的接线、零点与校准记录；将同一样本交换到备用通道或更换传感器，复测 %s 的 %s 行（%s）；比对同一样本在其他通道的读数。' % (v, ftxt, rtxt, ftxt2),
                     '换通道后异常消失或仅在该通道复现 → 支持通道因素。',
                     '换通道后异常随样本移动 → 排除通道因素，转向样本/批次假设。', 40, 'instrument engineer')
        elif rule == 'R05_SAMPLE_FACTOR':
            v = x.get('value')
            add_step(c, 'rerun', rows, fields,
                     '复核样本 %s 的制备、装夹与编号记录；取同批次平行样本复测；核对 %s 的 %s 行（%s）原始值是否存在样本串号或录入错位。' % (v, ftxt, rtxt, ftxt2),
                     '平行样本不复现该异常且原样本号记录有误 → 支持样本/记录问题；平行样本复现 → 样本真实差异。',
                     '平行样本与原始记录均一致 → 排除样本因素，回到通道/批次假设。', 35, 'experiment operator')
        elif rule == 'R05_GROUP_LEVEL':
            v = x.get('value')
            add_step(c, 'control_check', rows, fields,
                     '核对组别 %s 的分组、随机化与测量顺序记录；补测基线或空白对照；核对 %s 的 %s 行（%s）。' % (v, ftxt, rtxt, ftxt2),
                     '随机化记录完整且补测基线后差异仍存在 → 组别差异更可能真实；若基线与测量位置已不平衡 → 记为混杂。',
                     '分组记录缺失或与测量顺序严重共线 → 该组结论降级为待确认。', 30, 'data analyst')
        elif rule == 'R06_SHARED_WITH_CONTROL':
            add_step(c, 'log_crosscheck', rows, fields,
                     '核对 x=%s 前后的设备日志、环境记录与操作变更；比较同时间点对照与处理组的偏移方向与幅度；用原始导出文件重算 %s 的 %s 行（%s）。' % (x.get('value'), ftxt, rtxt, ftxt2),
                     '对照与处理组同向偏移且日志显示共同事件 → 支持共性因素，不归因于处理。',
                     '对照无偏移或方向相反 → 排除共性因素，回到处理/样本假设。', 25, 'experiment operator')
        elif rule == 'R07_SHARED_TIMEPOINT':
            add_step(c, 'log_crosscheck', rows, fields,
                     '核对 x=%s 的原始记录、采样顺序与设备日志；重测该时间点并检查相邻 x 点是否同时偏移；核对 %s 的 %s 行（%s）。' % (x.get('value'), ftxt, rtxt, ftxt2),
                     '重测后该时间点异常消失且日志显示一次性事件 → 支持共同事件；重测稳定复现 → 记为真实同步异常。',
                     '日志与记录均无异常且重测不复现 → 归为记录错位或瞬时干扰。', 25, 'experiment operator')
        elif rule == 'R08_CHANGE_POINT':
            add_step(c, 'rerun', rows, fields,
                     '核对拐点 x=%s 前后的参数设置与操作日志（%s 的 %s 行，%s）；在拐点附近加密采样确认渐变还是突变；检查不同序列的拐点是否发生在同一日历时间。' % (x.get('value'), ftxt, rtxt, ftxt2),
                     '拐点与日志中的参数/流程变更时间一致 → 支持流程变更解释；拐点位置随序列而变且日志无变更 → 更可能是物理转折。',
                     '无法从日志确认 → 在结果中保留两种候选为并列假设，不做单一归因。', 35, 'experiment operator')
        elif rule == 'R09_TREND_OR_DRIFT':
            add_step(c, 'recompute', rows, fields,
                     '回看对照/空白序列在相同 x 区间的趋势（%s 的 %s 行首末点，%s）；比较处理组与对照的斜率差；检查设备零点漂移记录与校准时间。' % (ftxt, rtxt, ftxt2),
                     '对照同向、同量级斜率 → 支持漂移/系统趋势；仅处理组显著 → 更可能是处理响应。',
                     '对照序列不足或缺失 → 该归因保持待确认，先补对照。', 25, 'data analyst')
        elif rule == 'R10_REPLICATE_SHORTFALL':
            add_step(c, 'replicate', rows, fields,
                     '对重复数不足的组（%s）补足到 >= %d 个独立重复；核对现有重复是否真正独立（同一孔、同一次装夹不算独立）；在 %s 的 %s 行核对现有读数。' % (x.get('n_groups_short'), max(3, mr), ftxt, rtxt),
                     '补足后重新计算中位数、MAD 与组间比较，结论方向不变 → 维持原判定；方向改变 → 以补足后的结果为准。',
                     '无法补足 → 在结果中把相关判定的置信度标为 low。', 30, 'experiment operator')
        elif rule == 'R11_GROUP_SHIFT_VS_CONTROL':
            add_step(c, 'control_check', rows, fields,
                     '核对偏离对照的组（%s）是否集中于同一批次/通道；随机化分组与测量顺序后补测；核对 %s 的 %s 行（%s）。' % (x.get('groups'), ftxt, rtxt, ftxt2),
                     '偏离组分散在不同批次/通道且补测复现 → 支持处理效应；偏离组集中于同一批次/通道 → 记为批次/位置混杂。',
                     '无法拆开混杂 → 该组结论只写“与对照存在差异”，不写因果。', 30, 'data analyst')
        elif rule == 'R12_UNEXPLAINED':
            add_step(c, 'rerun', rows, fields,
                     '按原条件盲法复测 %s 的 %s 行（每点 n>=3）并核对原始记录与录入；检查异常时刻是否与设备换档或校准重合。' % (ftxt, rtxt),
                     '复测重现 → 保留为真实异常并升级排查；不复现 → 归为测量/录入误差。',
                     '复测部分重现 → 记录重现比例，按未解释异常保留不确定性。', 30, 'experiment operator')
        else:
            add_step(c, 'data_lookup', rows, fields, '打开 %s 的 %s 行（%s）逐行核对原始记录与录入，确认异常值与判定规则一致。' % (ftxt, rtxt, ftxt2),
                     '核对结果与脚本判定一致。', '不一致则以原始记录为准并重跑。', 15, 'data analyst')
    all_rows = []
    for c in causes:
        for r in rows_of(c):
            if r not in all_rows:
                all_rows.append(r)
    add_step(None, 'recompute', all_rows or [[f, None, None] for f in ctx.get('input_files', [])], ['all analysed fields'],
             '运行 scripts/anomaly_audit.py verify <result.json> <case.json>，确认每条异常可回到原始文件行且阈值与结果一致；随机抽查 >= 2 条异常，按 modified z = 0.6745*(r-median)/MAD 手动重算。',
             'verify 返回 ok=true 且抽查重算一致。', '若 verify 报告不一致 → 以原始输入重跑 run，不手改结果。', 10, 'data analyst')
    return steps


def build_next_experiments(causes, anomalies, attr, series_results, tab, quality, opts, ctx):
    """Suggest concrete changes for the next round, each tied to a cause and an evidence gap."""
    items = []

    def add(priority, change, rationale, linked, evidence, resource_note):
        items.append({'id': None, 'priority': priority, 'change': change, 'rationale': rationale, 'linked_causes': linked,
                      'linked_evidence': evidence, 'resource_note': resource_note, 'confirmation_required': True})

    by_rule = {}
    for c in causes:
        by_rule.setdefault(c['rule'], []).append(c['id'])
    mr = int(opts['min_replicates'])
    if not ctx.get('control_present'):
        add('high', '补设空白/阴性对照与基线测量：与处理组同批次、同通道、同时间窗采集，并在结果表中显式标注对照组',
            '当前数据缺少可识别的对照组，无法区分处理效应与批次/通道/时间共性因素',
            [i for r in ('R03_BATCH_FACTOR', 'R04_CHANNEL_FACTOR', 'R06_SHARED_WITH_CONTROL', 'R09_TREND_OR_DRIFT', 'R11_GROUP_SHIFT_VS_CONTROL') for i in by_rule.get(r, [])],
            'no control arm detected in any analysed scope', '每组增加 1 个对照序列；无需新设备')
    if 'R01_SATURATION_OR_CLIPPING' in by_rule:
        add('high', '对饱和位点降低增益或放大量程后重测：预估所需量程 = 趋势外推峰值 x 1.2 余量，并在配置中写入 sensor_range',
            '饱和/截断点不含真实响应幅度，会低估峰值并扭曲趋势斜率', by_rule['R01_SATURATION_OR_CLIPPING'], 'saturated runs pinned at series extreme or sensor bound', '同一试件可重测，取决于设备量程档位')
    if 'R10_REPLICATE_SHORTFALL' in by_rule:
        add('high', '将每组独立重复补足到 >= %d（来自独立装夹/独立孔位/独立批次轮次），并记录每个重复的来源编号' % max(4, mr + 2),
            '重复数不足使 MAD/稳健 σ 与组间比较不稳定，异常判定易受单个点主导', by_rule['R10_REPLICATE_SHORTFALL'], 'replicate_shortfall flags', '每补 1 个重复增加 1 次测量')
    if 'R03_BATCH_FACTOR' in by_rule:
        add('high', '使用另一批次材料/试剂对异常样本做平行复测，并记录批号；同批次未异常样本同时复测作为对照',
            '换批次复测可区分批次因素与样本自身问题', by_rule['R03_BATCH_FACTOR'], 'anomalies clustered in one batch', '需要 1 个新批次耗材/试剂')
    if 'R04_CHANNEL_FACTOR' in by_rule:
        add('high', '异常样本在备用通道/传感器上平行测量，并与原通道交叉换位一次',
            '通道交叉换位能区分传感器漂移与样本真实差异', by_rule['R04_CHANNEL_FACTOR'], 'anomalies clustered in one channel', '需要 1 个空闲通道或备用传感器')
    if 'R08_CHANGE_POINT' in by_rule:
        add('medium', '在检出拐点的 x 附近加密采样：步长缩为当前最小步长的 1/3，覆盖拐点两侧各 2~3 个新步长',
            '加密采样可区分渐变物理转折与突变流程事件，并收窄拐点位置不确定度', by_rule['R08_CHANGE_POINT'], 'change-point gap test p < alpha', '采样点数增加约 6~8 个/序列')
    if 'R06_SHARED_WITH_CONTROL' in by_rule or 'R07_SHARED_TIMEPOINT' in by_rule:
        add('medium', '重复相同时间窗并插入空白/标准样监测漂移；随机化测量顺序，使对照与处理交替出现',
            '随机化与空白样可检验共同时间事件，并避免对照-处理串扰', by_rule.get('R06_SHARED_WITH_CONTROL', []) + by_rule.get('R07_SHARED_TIMEPOINT', []), 'shared-timepoint anomalies across series', '不增加样本数，只调整顺序并加空白样')
    if 'R09_TREND_OR_DRIFT' in by_rule:
        add('medium', '在序列首末各插入 1 个对照/标准样用于漂移校正，并记录每次零点校准时间',
            '首末标准样可量化并扣除基线漂移，验证趋势是否来自处理', by_rule['R09_TREND_OR_DRIFT'], 'significant monotone trend (Mann-Kendall)', '每序列增加 2 次标准样测量')
    if 'R11_GROUP_SHIFT_VS_CONTROL' in by_rule or 'R05_GROUP_LEVEL' in by_rule:
        add('medium', '采用随机区组设计：组别与批次、通道、测量顺序交叉平衡，并保持读数盲法',
            '组别与位置/批次共线时无法把组间差异归因于处理', by_rule.get('R11_GROUP_SHIFT_VS_CONTROL', []) + by_rule.get('R05_GROUP_LEVEL', []), 'control-shift anomalies', '同等工作量，需重排测量计划')
    if 'R12_UNEXPLAINED' in by_rule or 'R05_SAMPLE_FACTOR' in by_rule:
        add('medium', '对未被解释或样本特异的异常点原位盲法复测 n>=3，并复核原始记录与样本编号',
            '区分真实异常与测量/录入误差，避免把偶然点写进机理', by_rule.get('R12_UNEXPLAINED', []) + by_rule.get('R05_SAMPLE_FACTOR', []), 'unexplained anomalies', '每异常点增加 2~3 次测量')
    if 'R02_DATA_QUALITY' in by_rule:
        add('medium', '统一报告单位并在表头标注，提供数据字典（缺测码、量程、单位）；缺失不要用数值哨兵表示',
            '单位与缺测码不一致会制造假异常并阻断复算', by_rule['R02_DATA_QUALITY'], 'quality flags / gaps', '仅需模板与导出设置修改')
    if tab and tab.get('no_control_scopes'):
        add('medium', '为缺少对照的小表补一组对照（同批次同通道），以满足组间比较前提',
            '无对照范围内的组间比较只能相对同侪，不能声称处理效应', [i for r in ('R11_GROUP_SHIFT_VS_CONTROL',) for i in by_rule.get(r, [])], 'no_control_scopes: ' + ', '.join('%s/%s' % (s['source'], s['metric']) for s in tab['no_control_scopes'][:3]), '增加 1 组')
    if not items:
        add('low', '保持现有设计并追加 1 次独立重复，用于估计批内变异', '当前数据未触发特定缺口，追加重复可作为后续异常判定的基线', [], 'no specific gap detected', '1 次重复')
    order = {'high': 0, 'medium': 1, 'low': 2}
    items.sort(key=lambda it: order.get(it['priority'], 3))
    for i, it in enumerate(items, 1):
        it['id'] = 'NX-%02d' % i
    return items


def _counts(values):
    out = {}
    for v in values:
        k = str(v)
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items()))


def build_plan(tables, roles_list, series_results, tab, anomalies, causes, opts, ctx, summary):
    dirs = [r['trend']['direction'] for r in series_results]
    x_cols = sorted(set(roles.get('time') for roles in roles_list if roles.get('time')))
    metrics = sorted(set(m['column'] for roles in roles_list for m in roles.get('metrics', [])))
    grouping = sorted(set(r for roles in roles_list for r in ('sample', 'batch', 'channel', 'group', 'replicate') if roles.get(r)))
    n_series = len(series_results)
    n_sig = sum(1 for d in dirs if d != 'flat')
    outcome1 = ('%d/%d analysed series significant (increasing %d, decreasing %d, flat/ns %d)' % (n_sig, n_series, dirs.count('increasing'), dirs.count('decreasing'), dirs.count('flat'))) if n_series else 'no series met min_series_points=%d for trend testing' % opts['min_series_points']
    hypotheses = [
        {'id': 'H1', 'statement': '各指标随 %s 的变化趋势可由对照一致或处理因素解释，不存在未预期的系统性漂移' % ('/'.join(x_cols) or '采样顺序'),
         'test': 'Theil-Sen 斜率 + Mann-Kendall 检验（alpha=%.2g）；与对照同向同量级显著时判为不成立' % opts['mk_alpha'], 'outcome': outcome1},
        {'id': 'H2', 'statement': '观测点来自同一稳定过程，不存在偏离主体趋势或同组重复的异常点',
         'test': '去趋势残差 modified z > %.1f，或留一局部偏离 > %.1fx 稳健 sigma；饱和/缺失单列为数据质量项，不当作真实读数' % (opts['modz_threshold'], opts['local_ratio_threshold']),
         'outcome': '%d anomaly candidate(s) flagged; %d saturated point(s) and %d gap(s) excluded' % (len(anomalies), summary['n_saturated_points'], summary['n_gaps'])},
        {'id': 'H3', 'statement': '异常可由批次、通道、样本、组别或时间点等可核查因素解释，且可由第二人按复核清单验证',
         'test': '同一维度值覆盖 >=2 条异常且占全部异常 >=60%% 记为该维度聚类；多条序列同一 x 记为共同时间点；按证据强度排序',
         'outcome': '%d cluster(s), %d shared timepoint(s); top candidate: %s' % (summary['n_clusters'], summary['n_shared_timepoints'], (causes[0]['rule'] + ' (strength %.2f)' % causes[0]['evidence_strength']) if causes else 'none')},
    ]
    controls = {'status': 'present' if ctx.get('control_present') else 'absent', 'detected_control_groups': tab.get('control_scopes', []),
                'no_control_scopes': tab.get('no_control_scopes', []),
                'note': 'control arms identified by name keywords (control/ctrl/对照/blank/空白/vehicle/baseline/sham/placebo/reference)'}
    steps = [
        '1. 读取实际输入材料（%s），记录文件、表/工作表、行数、表头行与版本，不做补造。' % ', '.join(ctx.get('input_files', []) or ['-']),
        '2. 识别列角色（time/sample/batch/channel/group/replicate/metric）并解析表头或单元格单位，换算到统一单位同时保留原始单位与行号。',
        '3. 按 (来源, 指标, 样本, 批次, 通道, 组别, 重复) 拆分序列；有数值 time 列且点数 >= %d 的序列做趋势与异常分析，其余汇总为组内重复做稳健离群与对照比较。' % opts['min_series_points'],
        '4. 饱和/缺失/哨兵值/未知单位/重复 x 单列为数据质量标记并排除出异常候选；不对缺失插补。',
        '5. 去趋势残差 modified z 与留一局部偏离双通道判定异常，绑定来源文件与行号。',
        '6. 将异常按批次/通道/样本/组别/时间点聚类归因，据证据强度生成原因候选及其支持/反对证据与混杂风险。',
        '7. 为每条候选生成可执行复核步骤（文件、行号、字段、通过标准、失败处置）与下一轮实验改动，写出 result.json 并运行 verify。',
    ]
    parameters = {k: opts[k] for k in ('min_series_points', 'modz_threshold', 'local_window', 'local_ratio_threshold', 'mk_alpha', 'change_point_alpha',
                                        'saturation_min_run', 'min_replicates', 'group_shift_threshold', 'plateau_frac_range', 'naive_z_threshold', 'sensor_range')}
    return {'hypotheses': hypotheses, 'variables': {'independent': x_cols or ['row_index (no numeric time column found)'], 'dependent': metrics,
                                                   'grouping_factors': grouping, 'controlled': controls['status'], 'nuisance': ['batch', 'channel', 'x-order / run order']},
            'controls': controls, 'steps': steps, 'parameters': parameters,
            'resources': {'inputs': ctx.get('input_files', []), 'n_tables': len(tables), 'n_rows_total': summary['n_rows'],
                          'n_series_analysed': summary['n_series_analysed'], 'n_tab_groups': summary['n_tab_groups'], 'dependencies': 'Python 3.10+ standard library only; offline'},
            'decision_criteria': [
                '趋势显著：Mann-Kendall p < %.2g；幅度用 Theil-Sen 斜率 x x 跨度报告（对离群点稳健）。' % opts['mk_alpha'],
                '异常点：|modified z| > %.1f 或留一局部偏离 > %.1fx 稳健 sigma；severity high 当 |modified z| >= 5 或局部比 >= 10。' % (opts['modz_threshold'], opts['local_ratio_threshold']),
                '饱和：>= %d 个连续相同读数钉在序列极值或 sensor_range 边界，不计入异常候选。' % opts['saturation_min_run'],
                '拐点：对每个切分点分别拟合两段 Theil–Sen 直线，取切分处外推跳跃 |z| 最大者，Bonferroni 校正 p < %.2g，两段各 >= 3 点且总点数 >= %d。' % (opts['change_point_alpha'], opts['min_change_points']),
                '组间偏移：与对照中位数之差 > %.1f 倍稳健 sigma（对照不可用时相对同侪中位数并标注）。' % opts['group_shift_threshold'],
                '原因排序：0.35 复现一致性 + 0.25 覆盖比例 + 0.20 伪迹自由 + 0.20 对照逻辑；>= 0.75 high，>= 0.50 medium。',
            ]}


def build_basis_and_risks(tables, roles_list, series_results, tab, anomalies, causes, quality, gaps, unit_notes, opts, ctx):
    basis = [
        {'type': 'data', 'detail': 'Inputs read as-is: %s' % ', '.join(ctx.get('input_files', []) or ['-']), 'source': ctx.get('input_files', [])},
        {'type': 'data', 'detail': '%d table(s), %d row(s) read; %d series analysed with >= %d points; %d short series pooled into %d replicate group(s)' % (len(tables), sum(len(t['rows']) for t in tables), len(series_results), opts['min_series_points'], ctx.get('n_short_series', 0), len(tab.get('groups', []))), 'source': 'data_inventory'},
        {'type': 'method', 'detail': 'Theil-Sen slope (Theil 1950; Sen 1968) with Mann-Kendall trend test and tie-corrected Z; trend-robust change-point test (two-segment Theil-Sen line gap at every split, noise scale from lag-1 differences, Bonferroni-adjusted); Iglewicz-Hoaglin modified z (0.6745) on MAD residuals; leave-one-out local deviation on residuals. A classic Pettitt helper stays in engine.py but is not used for decisions because raw Pettitt is not trend-robust.', 'source': 'references/rules.md'},
        {'type': 'method', 'detail': 'Artifact-first screening: saturated runs, missing gaps, sentinel suspects and unknown units are flagged and excluded from anomaly candidates before cause ranking.', 'source': 'references/rules.md'},
        {'type': 'method', 'detail': 'Cause candidates are hypotheses ranked by evidence strength; support, counter-evidence and confound notes are stored with file/row citations. No causality is asserted.', 'source': 'references/cause_rules.md'},
    ]
    risks = []
    risks.append({'risk': '小样本/短序列下稳健统计不稳定', 'level': 'medium' if any(r['stats']['n'] < 8 for r in series_results) or tab.get('flags') else 'low',
                  'detail': 'n < 8 时 MAD 与拐点检验的功效和假阳性率都会漂移；n=4~6 的 modified z 阈值 3.5 偏保守。', 'mitigation': '在 uncertainties 标注；短序列只作筛选线索并优先复测。'})
    risks.append({'risk': '把相关当因果', 'level': 'medium', 'detail': '批次、通道、时间与操作记录常彼此共线；任何聚类只说明“数据与该因素一致”，不证明该因素导致异常。', 'mitigation': '每条候选列出 against 证据与 confound_risk；复核步骤用换批次/换通道/补对照来区分。'})
    if not ctx.get('control_present'):
        risks.append({'risk': '对照缺失', 'level': 'high', 'detail': '未识别到对照组；无法把处理效应与漂移、批次、通道效应分开。', 'mitigation': '结果 status=partial；next_experiments 首条建议补对照。'})
    if any(q['flag'] == 'sentinel_suspect' for q in quality) or unit_notes:
        risks.append({'risk': '哨兵值或单位不一致', 'level': 'medium', 'detail': '哨兵值可能被误当读数；单元格单位与表头不一致时换算依赖内置单位表。', 'mitigation': '哨兵值已排除并列出原始值；换算记录写入 unit_normalization。'})
    risks.append({'risk': '阈值未按案例校准', 'level': 'low', 'detail': 'modified z 3.5、alpha 0.05、min_replicates 3 等为通用经验值，不同测量体系的最优阈值可能不同。', 'mitigation': '阈值全部写入 experiment_plan.parameters 并可由 case.json options 覆盖。'})
    handling = [
        {'situation': '缺失/空单元格/NA 等缺失记号', 'handling': '记为 gap（保留行号与原因），不插补、不按 0 计；在 data_quality.gaps 输出。', 'residual_gap': '缺失原因仍需回查原始记录。'},
        {'situation': '哨兵值（-999/-9999/9999/-99999）', 'handling': '按缺失处理并标记 sentinel_suspect，保留原始字面量供复核。', 'residual_gap': '若该数值确为合法读数（如温度 -999 不现实但需确认），需人工确认。'},
        {'situation': '读数饱和/钉在量程边界', 'handling': '标记 saturated，排除出异常候选与趋势拟合解释；在原因候选中作为伪迹候选。', 'residual_gap': '饱和区间的真实响应幅度未知，需要换量程重测。'},
        {'situation': '单位不一致（表头 vs 单元格、同序列混合单位）', 'handling': '按内置单位表换算到统一单位，保留原始单位与换算系数；未知单位不换算并记 unit_unrecognized。', 'residual_gap': '未知单位需对照设备说明确认。'},
        {'situation': '对照缺失或重复数不足', 'handling': 'status 记为 partial，原因候选中给出 R10/R11 说明，复核步骤与下一轮实验给出补齐方案。', 'residual_gap': '结论只能作为线索，不能作为确证。'},
        {'situation': '未聚类的孤立异常', 'handling': '归入 R12_UNEXPLAINED，不构造机理，直接建议盲法复测。', 'residual_gap': '需要复测才能区分真实异常与测量/录入误差。'},
    ]
    return {'basis': basis, 'risks': risks, 'anomaly_handling': handling}


def build_confirmation_items(causes, anomalies, quality, unit_notes, opts, ctx):
    items = []

    def add(item, why, owner, priority):
        items.append({'id': 'CF-%02d' % (len(items) + 1), 'item': item, 'why': why, 'owner': owner, 'priority': priority, 'blocking': priority == 'high'})

    if causes:
        add('对原因候选 %s 的因果解释由领域专家确认后再写入实验结论' % ', '.join('%s(%s)' % (c['id'], c['rule']) for c in causes[:4]),
            '规则只给证据强度与支持/反对证据，不构成因果证明', 'domain expert', 'high')
    if unit_notes or any(q['flag'] == 'unit_unrecognized' for q in quality):
        add('确认单位口径与换算系数（见 unit_normalization）', '单位换算依赖内置单位表；表头/单元格单位不一致或未知单位会影响数值与阈值', 'data owner', 'medium')
    add('确认阈值设置（modified z %.1f、MK/拐点检验 alpha %.2g、min_replicates %d）适用于本实验体系' % (opts['modz_threshold'], opts['mk_alpha'], opts['min_replicates']),
        '阈值是通用经验值；不同测量体系的噪声结构与样本量不同', 'data analyst + domain expert', 'medium')
    if not ctx.get('control_present'):
        add('确认是否确实没有对照组（而不是命名未含对照关键词）', '对照识别基于名称关键词；若对照实际存在但命名不同，需在 case.json options.control_names 或 group 列中标注', 'experiment operator', 'high')
    add('任何涉及设备操作（降增益/扩量程、换通道、拆装传感器）的复核步骤，执行前须由设备负责人确认安全边界与量程设置', '避免在未确认量程/安全限值的情况下改档或超量程测量', 'instrument engineer / safety officer', 'medium')
    add('若实验涉及人/动物样本、危险试剂或伦理审批，本 Skill 不生成相关操作建议，须走机构审查', 'Skill 只做读数解释与排查，不判断伦理与生物安全合规', 'PI / ethics board', 'low')
    return items


def build_uncertainties(series_results, tab, anomalies, causes, quality, gaps, unit_notes, opts, ctx, summary):
    items = []
    if summary['n_gaps']:
        items.append({'topic': 'missing_or_suspect_cells', 'level': 'medium' if summary['n_gaps'] / float(max(1, summary['n_rows'] * max(1, summary['n_metrics']))) > 0.05 else 'low',
                      'detail': '%d cell(s) excluded as gaps (%s); their effect on trend/anomaly calls is untested.' % (summary['n_gaps'], ', '.join('%s:%d' % kv for kv in summary['n_gap_reasons'].items()))})
    if summary['n_saturated_points']:
        items.append({'topic': 'saturation', 'level': 'high', 'detail': '%d point(s) saturated; true response magnitude in that range is unknown.' % summary['n_saturated_points']})
    if unit_notes or any(q['flag'] == 'unit_unrecognized' for q in quality):
        items.append({'topic': 'unit_ambiguity', 'level': 'medium', 'detail': '%d unit conversion note(s) and %d unrecognized-unit cell(s); values kept in canonical unit per built-in table.' % (len(unit_notes), sum(1 for q in quality if q['flag'] == 'unit_unrecognized'))})
    if not ctx.get('control_present'):
        items.append({'topic': 'no_control_arm', 'level': 'high', 'detail': 'No control group detected; attribution to treatment vs nuisance factors is uncertain.'})
    multi = [a['id'] for a in anomalies if a.get('attribution', {}).get('label') == 'isolated']
    if multi:
        items.append({'topic': 'unattributed_anomalies', 'level': 'medium', 'detail': '%d anomaly(ies) could not be bound to a batch/channel/sample/time cluster: %s' % (len(multi), ', '.join(multi[:10]))})
    if any(c['rule'] == 'R08_CHANGE_POINT' for c in causes):
        items.append({'topic': 'change_point_location', 'level': 'medium', 'detail': 'Change-point x is located only to the nearest sampled point; true transition may lie between adjacent x values.'})
    short = [r['series_id'] for r in series_results if r['stats']['n'] < 8]
    if short:
        items.append({'topic': 'short_series', 'level': 'medium', 'detail': '%d series have fewer than 8 points (%s); MAD-based thresholds are unstable at this size.' % (len(short), ', '.join(short[:10]))})
    if tab.get('flags'):
        items.append({'topic': 'replicate_shortfall', 'level': 'medium', 'detail': '%d group(s) have fewer than min_replicates=%d values.' % (len(tab['flags']), opts['min_replicates'])})
    items.append({'topic': 'cause_candidates_are_hypotheses', 'level': 'high', 'detail': 'Every cause in cause_candidates is a ranked hypothesis with support and counter-evidence; none is an established causal claim.'})
    return items


def build_limitations(tables, tab, causes, quality, unit_notes, opts, ctx, summary):
    lim = [
        '本 Skill 直接解析表格/序列读数（CSV/TSV/JSON/XLSX/文本表格），并对 MATLAB .m/.mat、PDF 文字层、DOCX、IPYNB 与 ZIP 内材料做基础提取；图片曲线、扫描谱图与 PDF 矢量曲线数值不解析，需先用运行环境工具转成表格放入 /app/work/extracted/ 后重跑。',
        'XLSX 日期时间单元格按 Excel 序列号读取，未转换为日期；如需按日期分析请先转换。',
        '原因候选来自数据证据规则，不含文献/机理推断库；置信度只表示证据强度，不是概率，也不代表因果。',
        '阈值（modified z 3.5、alpha 0.05、min_replicates 3 等）是通用经验值，未针对具体测量体系校准，可通过 case.json options 覆盖。',
        '拐点检验对每个切分点拟合两段 Theil–Sen 直线（点数超过 max_change_points(=%d) 时跳过并记录原因）；对极平滑序列的微小斜率偏差仍可能给出可疑跳跃，因此拐点只作待确认假设；Mann–Kendall 检验在点数超过 max_mk_points(=%d) 时按等步长抽样计算。' % (opts['max_change_points'], opts['max_mk_points']),
    ]
    if not ctx.get('control_present'):
        lim.append('输入中未识别到对照组：与处理效应相关的结论保持 partial，不能作为确证。')
    if tab.get('no_control_scopes'):
        lim.append('%d 个小表范围内没有对照，组间比较只相对同侪中位数。' % len(tab['no_control_scopes']))
    if summary['n_series_analysed'] == 0:
        lim.append('没有序列满足“有数值 time 列且点数 >= %d”，趋势与拐点分析未执行，仅做了组内重复与对照比较。' % opts['min_series_points'])
    if unit_notes or any(q['flag'] == 'unit_unrecognized' for q in quality):
        lim.append('存在单位不一致或未知单位，换算依赖内置单位表，需对照原始设备说明确认。')
    return lim


def _peer_stem(name):
    s = re.sub(r'[\s_\-\.]*\d+$', '', str(name or '').strip().lower()).strip(' _-.')
    return s or str(name or '').strip().lower()


def series_peer_outliers(series_results, series_list, opts, max_records=12):
    """Curve-level screening: flag whole series whose shape is far from same-stem peers (wide trace tables).

    Peers share source/sheet/metric stem and need >= 8 series. Each feature is compared with the
    leave-one-out peer median/MAD (modified z); |z| >= 4 AND relative gap >= 10% (or MAD = 0 with >5% relative gap) is flagged.
    Returns (records, n_peer_groups); this is a screening hint, not a correctness judgement.
    """
    by_id = {}
    for s in series_list:
        if s.get('series_id'):
            by_id[s['series_id']] = s
    groups = {}
    for r in series_results:
        gk = (str(r.get('source')), str(r.get('sheet') or ''), _peer_stem(r.get('base') or r.get('metric')))
        groups.setdefault(gk, []).append(r)
    records = []
    n_groups = 0
    for gk in sorted(groups):
        peers = groups[gk]
        if len(peers) < 8:
            continue
        n_groups += 1
        feats = {}
        for r in peers:
            s = by_id.get(r.get('series_id'))
            pts = (s or {}).get('points') or []
            if len(pts) < 3:
                continue
            ys = [p['y'] for p in pts]
            xs = [p['x'] for p in pts]
            imax = max(range(len(ys)), key=lambda i: ys[i])
            tr = r.get('trend') or {}
            slope = tr.get('slope_per_x')
            feats[r['series_id']] = {
                'r': r, 'peak_y': ys[imax], 'peak_x': xs[imax], 'peak_row': pts[imax].get('row'),
                'median_y': median(ys), 'slope_per_x': slope if isinstance(slope, (int, float)) else None,
            }
        ids = sorted(feats)
        if len(ids) < 8:
            continue
        for fid in ids:
            curf = feats[fid]
            flags = []
            for fname in ('peak_y', 'median_y', 'slope_per_x', 'peak_x'):
                val = curf.get(fname)
                if not isinstance(val, (int, float)):
                    continue
                others = [feats[o][fname] for o in ids if o != fid and isinstance(feats[o].get(fname), (int, float))]
                if len(others) < 7:
                    continue
                med = median(others)
                md = mad(others, med)
                gap = abs(val - med)
                if gap <= max(1e-9, 1e-9 * max(abs(med), abs(val))):
                    continue
                rel = gap / max(abs(val), abs(med))
                if md > 0:
                    z = 0.6745 * (val - med) / md
                    if abs(z) >= 4.0 and rel >= 0.10:
                        flags.append({'feature': fname, 'value': round(val, 8), 'peer_median': round(med, 8),
                                      'peer_mad': round(md, 8), 'modified_z': round(z, 3), 'rel_gap': round(rel, 4)})
                elif rel > 0.05:
                    flags.append({'feature': fname, 'value': round(val, 8), 'peer_median': round(med, 8),
                                  'peer_mad': 0.0, 'modified_z': None, 'rel_gap': round(rel, 4),
                                  'note': 'peer MAD=0; flagged by >5% relative gap'})
            if not flags:
                continue
            zs = [abs(f['modified_z']) for f in flags if f.get('modified_z') is not None]
            r = curf['r']
            label = '%s/%s' % (gk[0], gk[2]) if gk[1] in ('', 'None') else '%s/%s/%s' % (gk[0], gk[1], gk[2])
            records.append({
                'kind': 'series_peer', 'peer_group': label, 'source': r.get('source'), 'sheet': r.get('sheet'),
                'baseline': gk[2], 'x_column': r.get('x_column'), 'n_peers': len(ids), 'series_id': fid,
                'metric': r.get('metric'), 'dims': dict(r.get('dims') or {}), 'n_points': r.get('n_points'),
                'features': {'peak_y': round(curf['peak_y'], 8), 'peak_x': round(curf['peak_x'], 8),
                             'peak_row': curf.get('peak_row'), 'median_y': round(curf['median_y'], 8),
                             'slope_per_x': None if curf.get('slope_per_x') is None else round(curf['slope_per_x'], 8)},
                'flags': flags[:4], 'n_flags': len(flags), 'severity': 'high' if (zs and max(zs) >= 8.0) else 'medium',
                'note': 'whole-series peer screening within source/sheet/metric stem (leave-one-out peer median/MAD); review the flagged trace against its raw rows; this is not proof of error',
            })
    records.sort(key=lambda x: (-int(x.get('n_flags') or 0),
                                -max([abs(f.get('modified_z') or 0) for f in (x.get('flags') or [])] or [0]),
                                str(x.get('series_id'))))
    return records[:max_records], n_groups


def interpret(tables, roles_list, context=None, options=None):
    """Run the full pipeline on parsed tables and return the structured result dictionary (minus contract echo)."""
    opts = merged_options(options)
    ctx = dict(context or {})
    ctx['input_files'] = sorted(set(t['source'] for t in tables))
    try:
        import factors as _factors
    except Exception:
        _factors = None
    anno_idx = []
    pre_quality = []
    if _factors is not None:
        try:
            anno_idx = _factors.detect_annotation_tables(tables, roles_list)
        except Exception as exc:
            anno_idx = []
            pre_quality.append({'flag': 'annotation_detect_error', 'source': '-', 'sheet': None, 'row': None, 'metric': '-',
                                'detail': 'metadata-table detection skipped: %s' % str(exc)[:120]})
    anno_set = set(anno_idx)
    analysis_tables = [t for i, t in enumerate(tables) if i not in anno_set]
    analysis_roles = [r for i, r in enumerate(roles_list) if i not in anno_set]
    series_list, gaps, quality, unit_notes = build_series(analysis_tables, analysis_roles, opts)
    if pre_quality:
        quality = pre_quality + quality
    annotation = {'n_metadata_tables': len(anno_idx), 'metadata_tables': [], 'links': [], 'notes': [], 'n_linked': 0}
    factor_analysis = {'n_factors': 0, 'n_comparisons': 0, 'n_notable': 0, 'levels': [], 'comparisons': [],
                       'comparisons_notable': [], 'verdict_counts': {}, 'uncertainties': []}
    if _factors is not None:
        if anno_idx:
            try:
                annotation = _factors.link_annotation_tables([(tables[i], roles_list[i]) for i in anno_idx], series_list, opts)
            except Exception as exc:
                annotation['notes'].append('annotation linking skipped: %s' % str(exc)[:120])
        try:
            factor_analysis = _factors.analyze(series_list, opts)
        except Exception as exc:
            factor_analysis = {'n_factors': 0, 'n_comparisons': 0, 'n_notable': 0, 'levels': [], 'comparisons': [],
                               'comparisons_notable': [], 'verdict_counts': {}, 'uncertainties': [],
                               'error': 'factor analysis skipped: %s' % str(exc)[:160]}
    else:
        factor_analysis['error'] = 'factors module unavailable; factor comparisons skipped'
    long_series = [s for s in series_list if s['x_kind'] == 'time' and len(s['points']) >= opts['min_series_points']]
    long_ids = set(id(s) for s in long_series)
    short_series = [s for s in series_list if id(s) not in long_ids]
    series_results = [analyze_series(s, opts) for s in long_series]
    if short_series:
        tab = analyze_tabular(short_series, opts)
    else:
        tab = {'groups': [], 'anomalies': [], 'flags': [], 'scope_flags': [], 'control_scopes': [], 'no_control_scopes': []}
    try:
        series_outliers, n_peer_groups = series_peer_outliers(series_results, series_list, opts)
    except Exception as exc:
        series_outliers, n_peer_groups = [], 0
        quality.append({'flag': 'peer_screen_error', 'source': '-', 'sheet': None, 'row': None, 'metric': '-',
                        'detail': 'series peer screening skipped: %s' % str(exc)[:120]})
    anomalies = []
    for r in series_results:
        anomalies.extend(r['anomalies'])
    anomalies.extend(tab['anomalies'])
    control_present = bool(tab['control_scopes']) or any(_is_ctrl_dims(s['dims'], opts) for s in series_list)
    ctx['control_present'] = control_present
    ctx['n_short_series'] = len(short_series)
    attr = attribute_anomalies_by_scope(anomalies, series_list, opts)
    causes = build_causes(anomalies, attr, series_results, tab, quality, gaps, series_list, opts, ctx)
    n_points_series = sum(r['stats']['n'] for r in series_results)
    sat_points = sum(r['stats']['n_saturated'] for r in series_results)
    n_rows = sum(len(t['rows']) for t in tables)
    n_metrics = sum(len(r.get('metrics', [])) for r in analysis_roles)
    gap_reasons = {}
    for g in gaps:
        gap_reasons[g['reason']] = gap_reasons.get(g['reason'], 0) + 1
    summary = {
        'n_tables': len(tables), 'n_rows': n_rows, 'n_metrics': n_metrics, 'n_series_total': len(series_list),
        'n_series_analysed': len(series_results), 'n_tab_groups': len(tab['groups']),
        'n_points_analysed': n_points_series + sum(g['n_values'] for g in tab['groups']),
        'n_gaps': len(gaps), 'n_gap_reasons': gap_reasons, 'n_quality_flags': len(quality) + sum(len(r['flags']) for r in series_results) + len(tab['flags']) + len(tab.get('scope_flags', [])),
        'n_saturated_points': sat_points, 'n_anomalies': len(anomalies),
        'anomalies_by_kind': _counts(a['kind'] for a in anomalies), 'anomalies_by_severity': _counts(a.get('severity') for a in anomalies),
        'anomalies_by_attribution': _counts(a.get('attribution', {}).get('label') for a in anomalies),
        'n_clusters': len(attr['clusters']), 'n_shared_timepoints': len(attr['shared_timepoints']),
        'n_cause_candidates': len(causes), 'top_cause': (causes[0]['rule'] if causes else None),
        'trend_counts': {'increasing': sum(1 for r in series_results if r['trend']['direction'] == 'increasing'),
                         'decreasing': sum(1 for r in series_results if r['trend']['direction'] == 'decreasing'),
                         'flat_or_ns': sum(1 for r in series_results if r['trend']['direction'] == 'flat'),
                         'significant_change_points': sum(1 for r in series_results if r['change_point'] and r['change_point'].get('significant')),
                         'plateau_series': sum(1 for r in series_results if r['plateau'])},
        'control_present': control_present,
        'n_annotation_tables': len(anno_idx),
        'n_metadata_linked': annotation.get('n_linked', 0),
        'n_factors': factor_analysis.get('n_factors', 0),
        'n_factor_comparisons': factor_analysis.get('n_comparisons', 0),
        'n_factor_notable': factor_analysis.get('n_notable', 0),
        'n_series_outlier_groups': n_peer_groups,
        'n_series_outliers': len(series_outliers),
    }
    review_steps = build_review_steps(causes, anomalies, series_results, tab, quality, opts, ctx)
    next_experiments = build_next_experiments(causes, anomalies, attr, series_results, tab, quality, opts, ctx)
    summary['n_review_steps'] = len(review_steps)
    summary['n_next_experiments'] = len(next_experiments)
    plan = build_plan(analysis_tables, analysis_roles, series_results, tab, anomalies, causes, opts, ctx, summary)
    plan['resources']['n_tables'] = len(tables)
    plan['resources']['n_annotation_tables'] = len(anno_idx)
    if factor_analysis.get('n_comparisons'):
        plan['factor_checks'] = [{'id': rec.get('id'), 'dimension': rec.get('dimension'), 'design': rec.get('design'),
                                  'levels': rec.get('levels'), 'metric': rec.get('metric'), 'n_blocks': rec.get('n_blocks'),
                                  'median_diff': rec.get('median_diff'), 'verdict': rec.get('verdict')}
                                 for rec in (factor_analysis.get('comparisons_notable') or [])[:8]]
    basis = build_basis_and_risks(tables, roles_list, series_results, tab, anomalies, causes, quality, gaps, unit_notes, opts, ctx)
    confirms = build_confirmation_items(causes, anomalies, quality, unit_notes, opts, ctx)
    uncertainties = build_uncertainties(series_results, tab, anomalies, causes, quality, gaps, unit_notes, opts, ctx, summary)
    for u in (factor_analysis.get('uncertainties') or []):
        if isinstance(u, dict):
            uncertainties.append(u)
    if tab.get('scope_flags'):
        uncertainties.append({'topic': 'single_value_per_sample', 'level': 'low',
                              'detail': '%d scope(s) contain one value per sample/condition; they are summarised group-by-group and compared via factor_analysis rather than treated as replicate shortfall.' % len(tab['scope_flags'])})
    if annotation.get('n_metadata_tables'):
        caveats = [l.get('caveat') for l in (annotation.get('links') or []) if isinstance(l, dict) and l.get('caveat')]
        uncertainties.append({'topic': 'metadata_links', 'level': 'medium' if annotation.get('links') else 'low',
                              'detail': '%d metadata table(s) were detected and excluded from numeric series; %d series received linked attributes. %s' % (
                                  annotation.get('n_metadata_tables', 0), annotation.get('n_linked', 0), '; '.join(caveats[:3]) or 'No rows were linked automatically; verify IDs manually.')})
    limitations = build_limitations(tables, tab, causes, quality, unit_notes, opts, ctx, summary)
    if annotation.get('links'):
        limitations.append('元数据表与数据序列的连接按 ID/后缀/列顺序推断（见 annotation_links），将关联协变量用于因子对比前需人工确认。')
    if n_peer_groups and series_outliers:
        uncertainties.append({'topic': 'series_peer_outliers', 'level': 'low',
                              'detail': '%d 条整条序列被同侪筛查标记（同文件/工作表内指标主名相同、曲线数≥8，留一法同侪中位数/MAD，|修正 z|≥4 且相对偏差≥10%%，或 MAD=0 时相对差>5%%）：只说明该曲线相对同侪整体偏高/偏低、斜率或峰值位置异常，不等于数据错误，需回读原始行确认。' % len(series_outliers)})
    if n_peer_groups:
        limitations.append('跨曲线同侪筛查仅在文件/工作表内指标主名相同且序列数≥8 的组上执行（稳健中位数/MAD，留一法）；量纲或 x 范围不同的曲线不互相比较，筛查结果只作复核线索，不会自动判错或改动数据。命中还要求相对同侪中位数偏差≥10%（MAD=0 时>5%），以抑制同侪噪声极小时的微小差异误报。')
    status = 'complete'
    reasons = []
    if summary['n_points_analysed'] == 0:
        status = 'insufficient_data'
        reasons.append('no numeric readings were found in the provided materials')
    else:
        if not control_present:
            status = 'partial'
            reasons.append('no control arm detected; treatment and nuisance factors cannot be separated from these files alone')
        if any(c['rule'] == 'R12_UNEXPLAINED' for c in causes):
            status = 'partial'
            reasons.append('some anomalies are not attributed to any dimension or rule')
        if any(c['rule'] == 'R10_REPLICATE_SHORTFALL' for c in causes):
            status = 'partial'
            reasons.append('at least one group has fewer than min_replicates values')
        if tab.get('no_control_scopes'):
            status = 'partial'
            reasons.append('tabular scopes without a control arm were compared only against peer groups')
        if any(q['flag'] in ('unit_unrecognized', 'sentinel_suspect') for q in quality):
            status = 'partial'
            reasons.append('unrecognized units or sentinel-like values need confirmation')
        if not reasons:
            reasons.append('all analysed series and groups returned trends, anomaly screening, ranked cause candidates, executable review steps and next-round suggestions')
    inventory = []
    for t, roles in zip(tables, roles_list):
        item = {'source': t['source'], 'sheet': t.get('sheet'), 'format': t.get('format'), 'n_rows': len(t['rows']), 'n_columns': len(t.get('columns', [])),
                'header_line': t.get('header_line'), 'notes': list(t.get('notes', [])[:5])}
        if roles.get('annotation'):
            item['annotation'] = True
            item['annotation_reason'] = roles.get('annotation_reason')
            item['notes'] = item['notes'] + ['metadata/annotation table: excluded from numeric series and used to link covariates to series (see annotation_links)']
        inventory.append(item)
    column_mapping = [{'source': t['source'], 'sheet': t.get('sheet'), 'header_line': t.get('header_line'),
                       'roles': {k: v for k, v in roles.items() if k not in ('other', 'metrics', 'annotation', 'annotation_reason')},
                       'annotation': bool(roles.get('annotation')), 'annotation_reason': roles.get('annotation_reason'),
                       'metrics': roles.get('metrics', []), 'other_columns': roles.get('other', [])} for t, roles in zip(tables, roles_list)]
    conversions = []
    seen_conv = set()
    for roles in roles_list:
        for m in roles.get('metrics', []):
            key = (m['column'], m['unit'], m['canonical_unit'], m['factor'], m['offset'])
            if key not in seen_conv:
                seen_conv.add(key)
                conversions.append({'column': m['column'], 'unit_reported': m['unit'], 'canonical_unit': m['canonical_unit'], 'quantity': m['quantity'], 'factor': m['factor'], 'offset': m['offset']})
    all_flags = list(quality)
    for r in series_results:
        all_flags.extend(r['flags'])
    all_flags.extend(tab['flags'])
    all_flags.extend(tab.get('scope_flags', []))
    trends = [{k: v for k, v in r.items() if k not in ('anomalies', 'flags')} for r in series_results]
    change_log = [
        {'step': 'load', 'detail': 'read %d table(s), %d row(s), %d metric column(s) from %s' % (len(tables), n_rows, n_metrics, ', '.join(ctx['input_files']) or '-')},
        {'step': 'normalize', 'detail': 'converted units to canonical units where recognized (%d conversion rule(s)); %d unit note(s); original units and row numbers kept' % (len(conversions), len(unit_notes))},
        {'step': 'screen', 'detail': '%d series with numeric time axis and n >= %d analysed for trend/change-point/anomaly; %d short series pooled into %d replicate group(s); %d saturated point(s), %d gap(s) excluded' % (len(series_results), opts['min_series_points'], len(short_series), len(tab['groups']), sat_points, len(gaps))},
        {'step': 'peer_screen', 'detail': '%d same-stem peer group(s) with >=8 series screened for whole-curve outliers; %d series flagged (%s)' % (n_peer_groups, len(series_outliers), ', '.join('%s %s' % (x['series_id'], x['metric']) for x in series_outliers[:6]) or 'none')},
        {'step': 'interpret', 'detail': '%d anomaly(ies), %d cluster(s), %d shared timepoint(s), %d cause candidate(s), %d review step(s), %d next-round suggestion(s)' % (len(anomalies), len(attr['clusters']), len(attr['shared_timepoints']), len(causes), len(review_steps), len(next_experiments))},
        {'step': 'factors', 'detail': '%d metadata table(s) excluded from numeric series; %d series linked; %d factor comparison(s) across shared blocks, %d notable (%s)' % (len(anno_idx), annotation.get('n_linked', 0), factor_analysis.get('n_comparisons', 0), factor_analysis.get('n_notable', 0), ', '.join('%s=%d' % kv for kv in sorted((factor_analysis.get('verdict_counts') or {}).items())) or 'none')},
        {'step': 'status', 'detail': 'status=%s (%s)' % (status, '; '.join(reasons))},
    ]
    return {
        'schema': 'experiment-anomalies/result/v1', 'skill': {'name': 'experiment-anomalies', 'version': '1.0.0'},
        'case_id': ctx.get('case_id'), 'status': status, 'status_reasons': reasons, 'summary': summary,
        'data_inventory': inventory, 'column_mapping': column_mapping,
        'unit_normalization': {'conversions': conversions, 'notes': unit_notes[:40]},
        'trends': trends, 'anomalies': anomalies, 'clusters': attr['clusters'], 'shared_timepoints': attr['shared_timepoints'],
        'group_summaries': tab['groups'], 'control_scopes': tab['control_scopes'], 'no_control_scopes': tab['no_control_scopes'],
        'data_quality': {'flags': all_flags, 'n_flags': len(all_flags), 'gaps': gaps[:100], 'n_gaps': len(gaps), 'gap_reasons': gap_reasons},
        'cause_candidates': causes, 'review_steps': review_steps, 'next_experiments': next_experiments,
        'annotation_links': annotation, 'factor_analysis': factor_analysis, 'series_outliers': series_outliers,
        'experiment_plan': plan, 'basis_and_risks': basis, 'confirmation_items': confirms,
        'uncertainties': uncertainties, 'limitations': limitations, 'change_log': change_log,
    }


def _exposure_of(series_list, dim, value, scope):
    return sum(1 for s in series_list if str(s['dims'].get(dim) or '') == value and str(s['source']) == scope[0] and str(s['metric']) == scope[1])


def attribute_anomalies_by_scope(anomalies, series_list, opts):
    """Cluster attribution inside each (source, metric) scope, then label every anomaly globally."""
    out = {'clusters': [], 'control_involved': False, 'shared_timepoints': [], 'assignments': []}
    if not anomalies:
        return out
    scopes = {}
    for idx, a in enumerate(anomalies, 1):
        scopes.setdefault((str(a['source']), str(a.get('metric') or '')), []).append((idx, a))
    for scope in sorted(scopes):
        items = scopes[scope]
        total = len(items)
        ctrl = {idx: bool(is_control_name(a.get('group'), opts['control_names']) or is_control_name(a.get('sample'), opts['control_names'])) for idx, a in items}
        if any(ctrl.values()):
            out['control_involved'] = True
        by_x = {}
        for idx, a in items:
            if a.get('x') is not None:
                by_x.setdefault(round(float(a['x']), 9), []).append(idx)
        shared_x = set()
        for x in sorted(by_x):
            ids = by_x[x]
            if len(set(anomalies[i - 1].get('series_id') for i in ids)) >= 2:
                shared_x.add(x)
                out['shared_timepoints'].append({'scope': list(scope), 'x': x, 'n_anomalies': len(ids), 'control_involved': any(ctrl[i] for i in ids),
                                                 'anomaly_ids': ['AN-%03d' % i for i in ids],
                                                 'refs': [[anomalies[i - 1]['source'], anomalies[i - 1].get('sheet'), anomalies[i - 1].get('row')] for i in ids]})
        by_dim = {}
        for dim in ('batch', 'channel', 'sample', 'group'):
            d = {}
            for idx, a in items:
                v = str(a.get(dim) or '').strip()
                if v:
                    d.setdefault(v, []).append(idx)
            for v in sorted(d):
                ids = d[v]
                k = len(ids)
                share = k / float(total)
                if k < 2 or share < 0.6:
                    continue
                exposure = max(1, _exposure_of(series_list, dim, v, scope))
                c = {'id': None, 'scope': list(scope), 'type': dim + '_cluster', 'dimension': dim, 'value': v, 'size': k, 'share': round(share, 4),
                     'enrichment': round(share / (exposure / float(max(1, len(series_list)))), 4), 'exposure_series': exposure,
                     'series_affected': len(set(anomalies[i - 1].get('series_id') for i in ids)), 'control_involved': any(ctrl[i] for i in ids),
                     'anomaly_ids': ['AN-%03d' % i for i in ids],
                     'rows': [[anomalies[i - 1]['source'], anomalies[i - 1].get('sheet'), anomalies[i - 1].get('row')] for i in ids], 'outside': total - k}
                by_dim.setdefault(dim, {})[v] = c
                out['clusters'].append(c)
    for i, c in enumerate(out['clusters'], 1):
        c['id'] = 'CL-%02d' % i
    for idx, a in enumerate(anomalies, 1):
        scope = (str(a['source']), str(a.get('metric') or ''))
        ctrl_here = bool(is_control_name(a.get('group'), opts['control_names']) or is_control_name(a.get('sample'), opts['control_names']))
        aid = 'AN-%03d' % idx
        a['id'] = aid
        a['is_control'] = ctrl_here
        choice = None
        xkey = None if a.get('x') is None else round(float(a['x']), 9)
        if xkey is not None:
            st = next((t for t in out['shared_timepoints'] if tuple(t['scope']) == scope and t['x'] == xkey), None)
            if st is not None:
                label = 'shared_with_control' if (st['control_involved'] or ctrl_here) else 'shared_timepoint'
                choice = {'label': label, 'dimension': 'x', 'value': xkey, 'cluster_size': st['n_anomalies'], 'share': None}
        if choice is None:
            for dim in ('batch', 'channel', 'sample', 'group'):
                v = str(a.get(dim) or '').strip()
                if not v or (dim == 'group' and is_control_name(v, opts['control_names'])):
                    continue
                hit = next((c for c in out['clusters'] if tuple(c['scope']) == scope and c['dimension'] == dim and c['value'] == v), None)
                if hit is not None:
                    choice = {'label': dim + '_cluster', 'dimension': dim, 'value': v, 'cluster_size': hit['size'], 'share': hit['share'], 'cluster_id': hit['id']}
                    break
        if choice is None:
            choice = {'label': 'isolated', 'dimension': 'point', 'value': '%s#%s' % (a['source'], a.get('row')), 'cluster_size': 1, 'share': None}
        if choice.get('share') is None:
            scope_n = sum(1 for x in anomalies if str(x['source']) == scope[0] and str(x.get('metric') or '') == scope[1])
            choice['share'] = round(choice['cluster_size'] / float(max(1, scope_n)), 4)
            choice['scope_anomalies'] = scope_n
        a['attribution'] = choice
        out['assignments'].append({'id': aid, 'ref': [a['source'], a.get('sheet'), a.get('row')], 'attribution': choice})
    return out


def _scope_has_control(scope, series_list, tab, opts):
    """Control presence inside one (source, metric) scope; falls back to the whole dataset when scope is missing."""
    if not scope:
        return bool((tab or {}).get('control_scopes')) or any(_is_ctrl_dims(s['dims'], opts) for s in series_list)
    src, metric = str(scope[0]), str(scope[1] if len(scope) > 1 else '')
    for s in series_list:
        if str(s['source']) == src and str(s['metric']) == metric and _is_ctrl_dims(s['dims'], opts):
            return True
    for cs in ((tab or {}).get('control_scopes') or []):
        if str(cs.get('source')) == src and str(cs.get('metric') or '') == metric:
            return True
    return False
