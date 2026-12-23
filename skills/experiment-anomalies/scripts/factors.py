"""Generic factor/design comparison layer and metadata-table linkage (stdlib only).

Works on the series produced by engine.build_series:
- detects metadata/annotation tables (one row per unit: unique ID column, no time or
  replicate axis, low-cardinality covariate columns) or tables whose numeric columns are
  unique IDs matching a wide companion table;
- links metadata rows to series by explicit dim/ID match, ID text inside file/metric labels,
  numeric suffix in file/metric/column names (id suffix first, then row order), or wide-table
  column order, and attaches the covariate columns as factors with a caveat;
- runs paired block comparisons between levels of a factor (dims, linked metadata factors,
  or metric columns of a wide table) across shared blocks (splits/folds/x positions or
  categorical block dims): per-block differences, sign test, block-specific outlier detection.
"""
import math
import re
from pathlib import Path
from statistics import median

DIM_ORDER = ('sample', 'batch', 'channel', 'group')
_ID_HINTS = ('id', 'sample', 'specimen', 'trace', 'curve', 'name', 'code', 'label', 'no', 'num', 'index', '编号', '样本', '试件')


def _distinct_count(rows, col, cap=61):
    seen = set()
    for r in rows:
        v = r.get(col)
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        seen.add(str(v).strip())
        if len(seen) >= cap:
            break
    return len(seen)


def _norm_id(v):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', str(v or '').lower())


def _trailing_int(name):
    m = re.search(r'(\d+)\s*$', str(name))
    return int(m.group(1)) if m else None


def _is_id_name(col):
    toks = set(re.split(r'[^a-zA-Z0-9\u4e00-\u9fff]+', str(col).lower()))
    flat = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', str(col).lower())
    return bool(toks & set(_ID_HINTS)) or any(h in flat for h in _ID_HINTS if not h.isascii())


def _pick_id_column(rows, roles):
    """Best unique-ID column of a metadata table, or None."""
    n = len(rows)
    if n < 2:
        return None
    metric_cols = set(m.get('column') for m in (roles.get('metrics') or []))
    cols = []
    for c in [roles.get('sample')] + list(roles.get('other') or []) + [roles.get('batch'), roles.get('channel'), roles.get('group')]:
        if c and c not in cols and c not in metric_cols:
            cols.append(c)
    if not cols:
        try:
            cols = [c for c in rows[0].keys() if not str(c).startswith('_') and c not in metric_cols]
        except Exception:
            cols = []
    best = None
    for c in cols:
        vals = []
        for r in rows:
            v = r.get(c)
            if v is not None and str(v).strip() != '':
                vals.append(str(v).strip())
        if len(vals) < max(3, int(0.9 * n)):
            continue
        if len(set(vals)) < max(3, int(0.95 * len(vals))):
            continue
        score = (2 if c == roles.get('sample') else 1 if _is_id_name(c) else 0, len(set(vals)), str(c))
        if best is None or score > best[0]:
            best = (score, c)
    return best[1] if best else None


def _other_strong_table(tables, roles_list, skip):
    for j, (t, r) in enumerate(zip(tables, roles_list)):
        if j == skip:
            continue
        rows = t.get('rows') or []
        if not (r.get('metrics') or []) or len(rows) < 3 or r.get('replicate'):
            continue
        if r.get('time'):
            return True
        if len(rows) >= 20:
            return True
        if len(r.get('metrics') or []) >= 5:
            return True
    return False


def detect_annotation_tables(tables, roles_list):
    """Indices of metadata/annotation tables (marked r['annotation']=True with a reason)."""
    out = []
    if len(tables) < 2:
        return out
    for i, (t, r) in enumerate(zip(tables, roles_list)):
        try:
            rows = t.get('rows') or []
            n = len(rows)
            if n < 5 or r.get('time') or r.get('replicate'):
                continue
            metrics = r.get('metrics') or []
            if not metrics:
                continue
            id_col = _pick_id_column(rows, r)
            if not id_col:
                continue
            all_unique = True
            low_card = True
            for m in metrics:
                col = m['column']
                vals = [str(row.get(col)).strip() for row in rows if row.get(col) is not None and str(row.get(col)).strip() != '']
                if len(vals) < max(3, int(0.9 * n)) or len(set(vals)) < 0.95 * len(vals):
                    all_unique = False
                if len(set(vals)) > max(8, int(0.25 * n)):
                    low_card = False
            reason = None
            if all_unique:
                for j, (t2, r2) in enumerate(zip(tables, roles_list)):
                    if j == i:
                        continue
                    w = len(r2.get('metrics') or [])
                    if w >= max(5, n - 2) and (abs(w - n) <= 1 or (n and w % n == 0)):
                        reason = 'wide_companion'
                        break
            if reason is None and low_card and not all_unique and _other_strong_table(tables, roles_list, i):
                reason = 'unit_metadata'
            if reason:
                r['annotation'] = True
                r['annotation_reason'] = reason
                out.append(i)
        except Exception:
            continue
    return out


def _add_factor(s, key, val):
    val = str(val).strip()
    if not val:
        return False
    f = s.setdefault('factors', {})
    if key in f:
        return False
    f[str(key)] = val[:40]
    return True
def link_annotation_tables(anno_pairs, series_list, opts):
    """Attach metadata rows to series by IDs, labels, numeric suffix or wide-table order (inferred)."""
    links, notes = [], []
    meta_tables = []
    if not anno_pairs or not series_list:
        return {'n_metadata_tables': len(anno_pairs), 'metadata_tables': meta_tables, 'links': links, 'notes': notes, 'n_linked': 0}
    for table, roles in anno_pairs:
        try:
            rows = table.get('rows') or []
            n = len(rows)
            m_src, m_sheet = table.get('source'), table.get('sheet')
            if n < 2:
                continue
            id_col = _pick_id_column(rows, roles)
            if not id_col:
                continue
            metric_cols = set(m.get('column') for m in (roles.get('metrics') or []))
            try:
                all_cols = [c for c in rows[0].keys() if not str(c).startswith('_')]
            except Exception:
                all_cols = []
            for c in list(roles.get('other') or []) + list(metric_cols):
                if c not in all_cols:
                    all_cols.append(c)
            dim_roles = {roles.get('batch'): 'batch', roles.get('channel'): 'channel', roles.get('group'): 'group'}
            factor_cols = []
            for col in all_cols:
                if col == id_col:
                    continue
                k = _distinct_count(rows, col, cap=21)
                if 1 < k <= 20 and k < n:
                    factor_cols.append(col)
            meta_tables.append({'source': m_src, 'sheet': m_sheet, 'n_rows': n, 'id_column': id_col,
                                'reason': roles.get('annotation_reason'),
                                'factor_columns': factor_cols, 'dim_assigned': sorted(v for v in dim_roles.values() if v)})
            id_map, suffix_map = {}, {}
            for idx, row in enumerate(rows):
                raw = str(row.get(id_col) or '').strip()
                if not raw:
                    continue
                norm = _norm_id(raw)
                if norm and norm not in id_map:
                    id_map[norm] = idx
                k = _trailing_int(raw)
                if k is not None:
                    suffix_map.setdefault(k, []).append(idx)
            suffix_ok = {k: v[0] for k, v in suffix_map.items() if len(v) == 1}
            zero_based = False
            for s in series_list:
                for txt in (Path(str(s.get('source') or '')).stem, str(s.get('metric') or '')):
                    if _trailing_int(txt) == 0:
                        zero_based = True
            acc = {}

            def apply(s, idx, method):
                row = rows[idx]
                sd = s['dims']
                added = set()
                id_val = str(row.get(id_col) or '').strip()[:60]
                if id_val:
                    cur = str(sd.get('sample') or '').strip()
                    if not cur:
                        sd['sample'] = id_val
                        added.add('sample:' + str(id_col))
                    elif _norm_id(cur) != _norm_id(id_val):
                        if _add_factor(s, id_col, id_val):
                            added.add('factor:' + str(id_col))
                for col, role in sorted(dim_roles.items(), key=lambda kv: kv[1]):
                    if not col:
                        continue
                    val = row.get(col)
                    if val is None or str(val).strip() == '':
                        continue
                    if not str(sd.get(role) or '').strip():
                        sd[role] = str(val).strip()[:60]
                        added.add(role + ':' + str(col))
                    else:
                        if _add_factor(s, col, val):
                            added.add('factor:' + str(col))
                for col in factor_cols:
                    if col in dim_roles:
                        continue
                    if _add_factor(s, col, row.get(col)):
                        added.add('factor:' + str(col))
                rec = acc.setdefault(method, {'n_linked': 0, 'sources': [], 'fields': set()})
                rec['n_linked'] += 1
                src_lbl = str(s.get('source'))
                if src_lbl not in rec['sources'] and len(rec['sources']) < 8:
                    rec['sources'].append(src_lbl)
                rec['fields'].update(added)

            # 1) explicit dims already present on series (from summary/wide tables)
            done = set()
            for s in series_list:
                d = s.get('dims') or {}
                hit = None
                for dv in (d.get('sample'), d.get('batch'), d.get('channel'), d.get('group')):
                    nv = _norm_id(dv)
                    if nv and nv in id_map:
                        hit = id_map[nv]
                        break
                if hit is not None:
                    apply(s, hit, 'dim-id')
                    done.add(id(s))
            # 2) wide companion tables: series sharing (source,sheet) with no dims, m ~ n or m % n == 0
            groups = {}
            for s in series_list:
                d = s.get('dims') or {}
                if any(str(d.get(k) or '').strip() for k in DIM_ORDER):
                    continue
                if 'factors' in s and s['factors']:
                    continue
                groups.setdefault((s['source'], s.get('sheet') or ''), []).append(s)
            for (src, sheet), series in sorted(groups.items()):
                m = len(series)
                if m < 2 or (abs(m - n) > 1 and m % n != 0):
                    continue
                ordered = sorted(series, key=lambda x: str(x['metric']))
                kint = [_trailing_int(x['metric']) for x in ordered]
                by_name = all(k is not None for k in kint)
                valid = by_name and all((k in suffix_ok) or (1 <= k <= n) or (zero_based and k == 0) for k in kint)
                if by_name and not valid:
                    by_name = False
                method = 'numeric-suffix' if by_name else 'row-order'
                for i, s in enumerate(ordered):
                    if by_name:
                        k = kint[i]
                        idx = suffix_ok.get(k, (k if zero_based else k - 1))
                        if not (0 <= idx < n):
                            idx = i % n
                    else:
                        idx = i % n
                    apply(s, idx, method)
                    done.add(id(s))
            # 3) remaining series: ID text in file/metric label, then trailing numeric suffix
            for s in series_list:
                if id(s) in done:
                    continue
                d = s.get('dims') or {}
                if str(d.get('sample') or '') and _norm_id(d.get('sample')) in id_map:
                    continue
                hit, method = None, None
                labels = [_norm_id(Path(str(s.get('source') or '')).stem), _norm_id(s.get('metric'))]
                for tok, idx in sorted(id_map.items()):
                    if len(tok) >= 3 and any(tok in lab for lab in labels if lab):
                        hit, method = idx, 'id-in-label'
                        break
                if hit is None:
                    for txt in (str(s.get('metric') or ''), Path(str(s.get('source') or '')).stem):
                        k = _trailing_int(txt)
                        if k is None:
                            continue
                        if k in suffix_ok:
                            hit, method = suffix_ok[k], 'numeric-suffix'
                            break
                        idx = (k if zero_based else k - 1)
                        if 0 <= idx < n and not (zero_based and k == 0 and 0 not in suffix_ok):
                            hit, method = idx, 'index-suffix'
                            break
                if hit is not None:
                    apply(s, hit, method)
                    done.add(id(s))
            for method in sorted(acc):
                rec = acc[method]
                inferential = method in ('numeric-suffix', 'row-order', 'index-suffix', 'id-in-label')
                caveat = ('link inferred by %s (%d metadata rows); no explicit key column exists in the target, verify before relying on added factors' % (method, n)) if inferential else ('matched by explicit ID value present on both sides (%s)' % method)
                links.append({'metadata_table': m_src, 'metadata_sheet': m_sheet, 'method': method,
                              'n_metadata_rows': n, 'n_linked': rec['n_linked'], 'target_sources': rec['sources'],
                              'fields_added': sorted(rec['fields']), 'caveat': caveat})
                notes.append('metadata table %s%s linked to %d series by %s; added fields: %s%s' % (
                    m_src, ('/' + str(m_sheet)) if m_sheet not in (None, '') else '', rec['n_linked'], method,
                    ', '.join(sorted(rec['fields'])[:8]) or 'none', ' (inferred, verify)' if inferential else ''))
        except Exception as exc:
            notes.append('annotation link error for %s: %s' % (table.get('source') if isinstance(table, dict) else '?', str(exc)[:120]))
    return {'n_metadata_tables': len(anno_pairs), 'metadata_tables': meta_tables, 'links': links, 'notes': notes,
            'n_linked': sum(x['n_linked'] for x in links)}
def _sign_test_p(wins_a, wins_b):
    n = wins_a + wins_b
    if n == 0:
        return 1.0
    k = min(wins_a, wins_b)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / float(2 ** n)
    return min(1.0, 2.0 * tail)


def _xkey(v):
    try:
        return (0, float(v), '')
    except Exception:
        return (1, 0.0, str(v))


def _emit_pairs(out, dim, levels, lvl_summary, block_map, src, sheet, metric, xcol, design):
    if len(lvl_summary) < 2:
        return 0
    out['levels'].append({'dimension': dim, 'design': design, 'source': src, 'sheet': sheet or None,
                          'metric': metric, 'x_column': xcol, 'levels': lvl_summary})
    lv_names = [x['level'] for x in lvl_summary]
    if len(lv_names) <= 4:
        pairs = [(lv_names[i], lv_names[j]) for i in range(len(lv_names)) for j in range(i + 1, len(lv_names))]
    else:
        top = sorted(lv_names, key=lambda v: (-len(levels.get(v) or []), v))[:4]
        pairs = [(top[i], top[j]) for i in range(len(top)) for j in range(i + 1, len(top))]
    ok_pairs = []
    for a, b in pairs[:8]:
        ba, bb = block_map.get(a) or {}, block_map.get(b) or {}
        xs = sorted(set(ba) & set(bb), key=_xkey)
        if len(xs) >= 2:
            ok_pairs.append((a, b, xs, ba, bb))
    if not ok_pairs:
        return 0
    out['n_factors'] += 1
    for a, b, xs, ba, bb in ok_pairs:
        diffs, blocks = [], []
        for x in xs:
            ya = sum(ba[x]['ys']) / float(len(ba[x]['ys']))
            yb = sum(bb[x]['ys']) / float(len(bb[x]['ys']))
            diffs.append(ya - yb)
            blocks.append({'x': x, 'diff': round(ya - yb, 8), 'rows_a': ba[x]['rows'][:4], 'rows_b': bb[x]['rows'][:4]})
        out['n_comparisons'] += 1
        md = median(diffs)
        span = max(diffs) - min(diffs)
        tol = max(1e-12, abs(md) * 1e-12 + span * 1e-9)
        wa = sum(1 for d in diffs if d > tol)
        wb = sum(1 for d in diffs if d < -tol)
        ties = len(diffs) - wa - wb
        p = _sign_test_p(wa, wb)
        outliers = []
        if len(diffs) >= 4:
            mad_d = median([abs(d - md) for d in diffs])
            scale = 1.4826 * mad_d
            for i, d in enumerate(diffs):
                if scale > 0 and abs(d - md) / scale > 3.5:
                    outliers.append((i, abs(d - md) / scale))
                elif scale == 0 and abs(d - md) > tol:
                    others = [v for j, v in enumerate(diffs) if j != i]
                    if len(others) >= 3:
                        om = median(others)
                        thr = max(tol, 0.10 * abs(om), 0.05 * span)
                        if abs(d - om) > thr:
                            outliers.append((i, min(999.0, abs(d - om) / max(thr, 1e-12))))
        verdict = 'no_detectable_difference'
        if outliers:
            verdict = 'block_specific_outlier'
        elif (wa + wb) >= 3 and (p <= 0.05 or (len(xs) >= 4 and min(wa, wb) == 0 and abs(md) > tol)):
            verdict = 'level_difference'
        pair_metric = ('%s vs %s' % (a, b)) if dim == 'metric' else metric
        rec = {'id': 'FC-%02d' % out['n_comparisons'], 'dimension': dim, 'design': design,
               'source': src, 'sheet': sheet or None, 'metric': pair_metric, 'metric_scope': metric, 'x_column': xcol,
               'levels': [a, b], 'n_blocks': len(xs), 'n_pairs': len(xs),
               'mean_diff': round(sum(diffs) / len(diffs), 8), 'median_diff': round(md, 8),
               'diff_min': round(min(diffs), 8), 'diff_max': round(max(diffs), 8),
               'wins': {a: wa, b: wb, 'ties': ties}, 'sign_test_p': round(p, 6),
               'verdict': verdict, 'block_diffs': blocks[:24]}
        if outliers:
            rec['outlier_blocks'] = [{'x': blocks[i]['x'], 'diff': blocks[i]['diff'], 'modified_z': round(sz, 4),
                                      'rows_a': blocks[i]['rows_a'], 'rows_b': blocks[i]['rows_b']} for i, sz in outliers[:6]]
        if len(out['comparisons']) < 80:
            out['comparisons'].append(rec)
        if verdict != 'no_detectable_difference':
            out['n_notable'] += 1
            if len(out['comparisons_notable']) < 40:
                out['comparisons_notable'].append(rec)
    return len(ok_pairs)


def _level_of(s, dim):
    if dim == 'metric':
        return str(s.get('metric') or '').strip()
    return str((s.get('dims') or {}).get(dim) or (s.get('factors') or {}).get(dim) or '').strip()


def _compare_series_levels(out, levels, src, sheet, xcol, design, metric, dim):
    lvl_summary, block_map = [], {}
    for lv in sorted(levels):
        ys = []
        bm = block_map.setdefault(lv, {})
        for s in levels[lv]:
            for p in s.get('points') or []:
                ys.append(p['y'])
                e = bm.setdefault(p['x'], {'ys': [], 'rows': []})
                e['ys'].append(p['y'])
                e['rows'].append([s.get('source'), s.get('sheet'), p['row']])
        if ys:
            lvl_summary.append({'level': lv, 'n_series': len(levels[lv]), 'n_points': len(ys),
                                'median': round(median(ys), 8), 'min': round(min(ys), 8), 'max': round(max(ys), 8)})
    return _emit_pairs(out, dim, levels, lvl_summary, block_map, src, sheet, metric, xcol, design)
def analyze(series_list, opts):
    """Paired block comparisons across factor levels (dims, linked metadata factors, metric columns, categorical blocks)."""
    out = {'n_factors': 0, 'n_comparisons': 0, 'n_notable': 0, 'levels': [],
           'comparisons': [], 'comparisons_notable': [], 'verdict_counts': {}, 'uncertainties': []}
    min_pts = int(opts.get('min_series_points', 4) or 4)
    # A) long time series: levels of one factor compared across shared x blocks
    scopes = {}
    for s in series_list:
        if s.get('x_kind') != 'time' or len(s.get('points') or []) < min_pts:
            continue
        scopes.setdefault((s['source'], s.get('sheet') or '', s['metric'], s.get('x_column') or ''), []).append(s)
    for key in sorted(scopes):
        series = scopes[key]
        src, sheet, metric, xcol = key
        dim_names = list(DIM_ORDER)
        for s in series:
            for k in sorted(s.get('factors') or {}):
                if k not in dim_names:
                    dim_names.append(k)
        for dim in dim_names:
            levels = {}
            for s in series:
                v = _level_of(s, dim)
                if v:
                    levels.setdefault(v, []).append(s)
            if 2 <= len(levels) <= 12 and len(series) >= 2:
                _compare_series_levels(out, levels, src, sheet, xcol, 'shared_x_blocks', metric, dim)
    # A2) per-file single-series sources sharing the same metric/x column: compare linked factors across sources
    xscopes = {}
    for s in series_list:
        if s.get('x_kind') != 'time' or len(s.get('points') or []) < min_pts:
            continue
        xscopes.setdefault((s['metric'], s.get('x_column') or ''), []).append(s)
    for key in sorted(xscopes):
        series = xscopes[key]
        docs = {}
        for s in series:
            docs.setdefault((s['source'], s.get('sheet') or ''), 0)
            docs[(s['source'], s.get('sheet') or '')] += 1
        if len(docs) < 2 or any(v != 1 for v in docs.values()) or len(series) < 4:
            continue
        metric, xcol = key
        dim_names = list(DIM_ORDER)
        for s in series:
            for k in sorted(s.get('factors') or {}):
                if k not in dim_names:
                    dim_names.append(k)
        src_lbl = 'cross-source(%d files)' % len(docs)
        for dim in dim_names:
            levels = {}
            for s in series:
                v = _level_of(s, dim)
                if v:
                    levels.setdefault(v, []).append(s)
            if 2 <= len(levels) <= 8 and len(series) >= 2 * len(levels) and max(len(v) for v in levels.values()) >= 2:
                _compare_series_levels(out, levels, src_lbl, None, xcol, 'cross_source_shared_x', metric, dim)
    # A3) wide sheet with one series per metric column (e.g. specimen columns): compare dims across shared x
    wscopes = {}
    for s in series_list:
        if s.get('x_kind') != 'time' or len(s.get('points') or []) < min_pts:
            continue
        wscopes.setdefault((s['source'], s.get('sheet') or '', s.get('x_column') or ''), []).append(s)
    for key in sorted(wscopes):
        series = wscopes[key]
        mcount = {}
        for s in series:
            mcount[s['metric']] = mcount.get(s['metric'], 0) + 1
        if len(mcount) < 2 or any(v != 1 for v in mcount.values()):
            continue
        src, sheet, xcol = key
        dim_names = list(DIM_ORDER)
        for s in series:
            for k in sorted(s.get('factors') or {}):
                if k not in dim_names:
                    dim_names.append(k)
        for dim in dim_names:
            levels = {}
            for s in series:
                v = _level_of(s, dim)
                if v:
                    levels.setdefault(v, []).append(s)
            if 2 <= len(levels) <= 8 and len(series) >= 2 * len(levels) and max(len(v) for v in levels.values()) >= 2:
                _compare_series_levels(out, levels, src, sheet, xcol, 'wide_columns_shared_x', '%s (%d columns)' % (dim, len(series)), dim)
    # B) wide table: metric columns act as factor levels over shared x blocks (same dims)
    mscopes = {}
    for s in series_list:
        if s.get('x_kind') != 'time' or len(s.get('points') or []) < min_pts:
            continue
        dimsig = tuple(_level_of(s, d) for d in DIM_ORDER)
        mscopes.setdefault((s['source'], s.get('sheet') or '', s.get('x_column') or '', dimsig), {}).setdefault(s['metric'], []).append(s)
    for key in sorted(mscopes):
        mm = mscopes[key]
        src, sheet, xcol, _ds = key
        if 2 <= len(mm) <= 8:
            levels = {m: mm[m] for m in sorted(mm)}
            metric_lbl = '+'.join(sorted(mm))[:120]
            _compare_series_levels(out, levels, src, sheet, xcol, 'metric_columns_shared_x', metric_lbl, 'metric')
    # C) short single-point series: up to 2 factor dims with the fewest levels, other dims define blocks
    cscopes = {}
    for s in series_list:
        if len(s.get('points') or []) == 1:
            cscopes.setdefault((s['source'], s.get('sheet') or '', s['metric']), []).append(s)
    for key in sorted(cscopes):
        series = cscopes[key]
        if len(series) < 4:
            continue
        src, sheet, metric = key
        dims = list(DIM_ORDER)
        for s in series:
            for k in sorted(s.get('factors') or {}):
                if k not in dims:
                    dims.append(k)
        varying = []
        for d in dims:
            vals = [_level_of(s, d) for s in series]
            if all(vals):
                n_lv = len(set(vals))
                if 2 <= n_lv <= 12:
                    varying.append((d, n_lv))
        if len(varying) < 2:
            continue
        min_lv = min(n for _d, n in varying)
        cands = [d for d, n in sorted(varying, key=lambda x: (x[1], x[0])) if n == min_lv and n <= 6][:2]
        for dim in cands:
            others = [d for d, _n in varying if d != dim]
            levels, block_map = {}, {}
            for s in series:
                lv = _level_of(s, dim)
                bk = ';'.join('%s=%s' % (o, _level_of(s, o)) for o in others)
                p = s['points'][0]
                levels.setdefault(lv, []).append(s)
                e = block_map.setdefault(lv, {}).setdefault(bk, {'ys': [], 'rows': []})
                e['ys'].append(p['y'])
                e['rows'].append([src, sheet or None, p['row']])
            lvl_summary = []
            for lv in sorted(levels):
                ys = [s['points'][0]['y'] for s in levels[lv]]
                lvl_summary.append({'level': lv, 'n_series': len(levels[lv]), 'n_points': len(ys),
                                    'median': round(median(ys), 8), 'min': round(min(ys), 8), 'max': round(max(ys), 8)})
            if len(lvl_summary) >= 2:
                _emit_pairs(out, dim, levels, lvl_summary, block_map, src, sheet, metric, None, 'paired_blocks_categorical')
    out['levels'] = out['levels'][:60]
    vc = {}
    for rec in out['comparisons_notable']:
        vc[rec['verdict']] = vc.get(rec['verdict'], 0) + 1
    out['verdict_counts'] = vc
    if out['n_comparisons']:
        out['uncertainties'].append({'topic': 'factor_comparison', 'level': 'medium',
                                     'detail': 'Paired factor comparisons use only shared blocks (n_blocks as listed); sign-test p-values are unadjusted for multiple comparisons and assume blocks are independent. Factor labels come from column/dim names or inferred metadata links.'})
    elif series_list:
        out['uncertainties'].append({'topic': 'factor_comparison', 'level': 'low',
                                     'detail': 'No factor with 2+ levels across shared blocks was found; if the design has factor columns (split/estimator/batch/treatment), declare them in case.json options or convert wide columns to a long table with those columns.'})
    return out
