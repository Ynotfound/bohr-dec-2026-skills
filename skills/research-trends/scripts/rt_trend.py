'''Time windows, annual counts, turning points and year-basis sensitivity.'''
from __future__ import annotations


def build_windows(years, cfg):
    size = max(1, int(cfg.get('window_size', 3)))
    if not years:
        return []
    data_lo, data_hi = min(years), max(years)
    lo = min(max(int(cfg.get('min_year') or data_lo), data_lo), data_hi)
    hi = max(min(int(cfg.get('max_year') or data_hi), data_hi), lo)
    windows = []
    start = lo
    idx = 1
    while start <= hi:
        end = min(start + size - 1, hi)
        windows.append({'id': 'W%d' % idx, 'label': '%d-%d' % (start, end), 'start': start, 'end': end,
                        'years': list(range(start, end + 1)),
                        'complete': (end - start + 1) == size,
                        'n': sum(1 for y in years if start <= y <= end)})
        start = end + 1
        idx += 1
    return windows


def annual_counts(records):
    table = {}
    for rec in records:
        year = rec.get('year')
        if year is None:
            continue
        row = table.setdefault(year, {'year': year, 'n': 0, 'ids': [], 'citations_sum': 0})
        row['n'] += 1
        row['ids'].append(rec['id'])
        row['citations_sum'] += rec.get('citations', 0)
    out = []
    for year in sorted(table):
        row = table[year]
        row['ids'] = sorted(row['ids'])
        row['mean_citations'] = round(row['citations_sum'] / row['n'], 2)
        out.append(row)
    return out


def detect_spikes(counts, params):
    factor = float(params.get('spike_factor', 2.0))
    min_abs = int(params.get('spike_min_abs', 2))
    spikes = []
    for i in range(1, len(counts) - 1):
        year, n = counts[i]
        left, right = counts[i - 1][1], counts[i + 1][1]
        base = max(left, right)
        if n >= min_abs and n >= factor * max(base, 1) and n - base >= 1 and left < n and right < n:
            spikes.append({'year': year, 'n': n, 'neighbors': [left, right]})
    return spikes


def turning_points(counts, params=None):
    '''counts is a list of (year, n) for contiguous years.'''
    params = params or {}
    up_ratio = float(params.get('turn_ratio', 1.5))
    min_delta = float(params.get('turn_min_delta', 1.5))
    if len(counts) < 4:
        return {'turning_points': [], 'fluctuations': [], 'status': 'insufficient_span',
                'smoothed': [[y, n] for y, n in counts]}
    years = [y for y, _ in counts]
    raw = [n for _, n in counts]
    spikes = detect_spikes(counts, params)
    smooth = [float(n) for n in raw]
    for spike in spikes:
        i = years.index(spike['year'])
        smooth[i] = (raw[i - 1] + raw[i + 1]) / 2.0
    candidates = []
    for i in range(2, len(smooth) - 1):
        left = smooth[i - 2:i]
        right = smooth[i:i + 2]
        lm = sum(left) / 2.0
        rm = sum(right) / 2.0
        if rm >= up_ratio * max(lm, 0.5) and rm - lm >= min_delta:
            direction = 'rise'
        elif lm >= up_ratio * max(rm, 0.5) and lm - rm >= min_delta:
            direction = 'fall'
        else:
            continue
        strength = abs(rm - lm) / max(lm + rm, 1e-9)
        sustained = all(v > lm for v in right) if direction == 'rise' else all(v < lm for v in right)
        candidates.append({
            'boundary_year': years[i], 'direction': direction,
            'before_mean': round(lm, 3), 'after_mean': round(rm, 3),
            'ratio': round(max(rm, lm) / max(min(rm, lm), 0.5), 3),
            'strength': round(strength, 4), 'sustained': sustained,
            'confidence': 'high' if sustained and strength >= 0.4 else 'medium',
            'before_years': {str(y): n for y, n in counts[i - 2:i]},
            'after_years': {str(y): n for y, n in counts[i:i + 2]}})
    chosen = []
    used = []
    for cand in sorted(candidates, key=lambda c: (-c['strength'], c['boundary_year'])):
        idx = years.index(cand['boundary_year'])
        if any(abs(idx - u) <= 1 for u in used):
            continue
        used.append(idx)
        clean = dict(cand)
        clean.pop('strength')
        chosen.append(clean)
    chosen.sort(key=lambda c: c['boundary_year'])
    return {'turning_points': chosen, 'fluctuations': spikes,
            'status': 'ok' if chosen else ('spikes_only' if spikes else 'no_sustained_turn'),
            'smoothed': [[y, round(v, 3)] for y, v in zip(years, smooth)]}


def basis_sensitivity(records, params):
    bases = ('stated', 'print', 'online', 'preprint')
    per_basis = {}
    for basis in bases:
        series = {}
        for rec in records:
            year = rec.get('years', {}).get(basis)
            if year is not None:
                series[year] = series.get(year, 0) + 1
        if len(series) >= 2:
            counts = [(y, series.get(y, 0)) for y in range(min(series), max(series) + 1)]
            result = turning_points(counts, params)
            per_basis[basis] = {
                'n': sum(series.values()), 'span': [min(series), max(series)],
                'annual': {str(y): series.get(y, 0) for y in range(min(series), max(series) + 1)},
                'turning_points': [{'boundary_year': tp['boundary_year'], 'direction': tp['direction']}
                                   for tp in result['turning_points']],
                'status': result['status']}
        elif series:
            per_basis[basis] = {'n': sum(series.values()), 'span': [min(series), max(series)],
                                'annual': {str(y): series[y] for y in sorted(series)},
                                'turning_points': [], 'status': 'insufficient_span'}
    shifts = []
    for rec in records:
        ys = rec.get('years', {})
        avail = {b: ys[b] for b in ('print', 'online', 'preprint') if b in ys}
        if len(set(avail.values())) > 1:
            shifts.append({'id': rec['id'], 'years': avail,
                           'delta': max(avail.values()) - min(avail.values())})
    turn_sets = {b: tuple((tp['boundary_year'], tp['direction']) for tp in info['turning_points'])
                 for b, info in per_basis.items()}
    differs = len(set(turn_sets.values())) > 1 if len(turn_sets) > 1 else False
    return {'per_basis': per_basis, 'shifted_records': sorted(shifts, key=lambda s: s['id']),
            'max_year_delta': max((s['delta'] for s in shifts), default=0),
            'turning_point_differs_across_bases': differs,
            'note': 'each basis series uses only records carrying that date; moving online/print/preprint years can move boundary years'}


def analyze_trends(records, cfg):
    yearly = [rec for rec in records if rec.get('year') is not None]
    years = [rec['year'] for rec in yearly]
    params = cfg.get('turning') or {}
    windows = build_windows(years, cfg)
    annual = annual_counts(records)
    tp_result = {'turning_points': [], 'fluctuations': [], 'status': 'insufficient_span', 'smoothed': []}
    if years:
        by_year = {row['year']: row['n'] for row in annual}
        counts = [(y, by_year.get(y, 0)) for y in range(min(years), max(years) + 1)]
        tp_result = turning_points(counts, params)
    for i, win in enumerate(windows):
        win['ids'] = sorted(rec['id'] for rec in yearly if win['start'] <= rec['year'] <= win['end'])
        win['growth_vs_prev'] = None
        if i > 0 and windows[i - 1]['n']:
            win['growth_vs_prev'] = round((win['n'] - windows[i - 1]['n']) / windows[i - 1]['n'], 4)
    overall = None
    if annual:
        first, last = annual[0], annual[-1]
        span = last['year'] - first['year']
        cagr = round((last['n'] / first['n']) ** (1.0 / span) - 1.0, 4) if first['n'] and span > 0 else None
        overall = {'first_year': first['year'], 'first_n': first['n'], 'last_year': last['year'],
                   'last_n': last['n'], 'span_years': span, 'cagr': cagr}
    return {
        'annual': annual,
        'windows': windows,
        'turning_points': tp_result['turning_points'],
        'fluctuations': tp_result['fluctuations'],
        'turn_status': tp_result['status'],
        'smoothed_series': tp_result['smoothed'],
        'basis_sensitivity': basis_sensitivity(records, params),
        'overall': overall,
        'year_range': [min(years), max(years)] if years else None,
        'n_with_year': len(yearly),
        'n_missing_year': len(records) - len(yearly),
    }
