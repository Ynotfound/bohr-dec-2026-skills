"""Single-command runner for the experiment-anomalies skill (stdlib only).

Usage:
  python3 -B analyze.py                 # auto: /input/case.json -> /app/output/result.json
  python3 -B analyze.py auto --case CASE.json --outdir DIR --workdir DIR
  python3 -B analyze.py check [RESULT.json] [--case CASE.json]

auto never skips result.json: on missing/unreadable inputs or internal errors it
still writes an honest skeleton (status partial/insufficient_data) with the
materials inventory, conversion hints and five_sections.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import anomaly_audit as A  # noqa: E402
import engine  # noqa: E402
import sources as S  # noqa: E402
import tables as T  # noqa: E402
try:
    import budget as B  # noqa: E402
except Exception:  # pragma: no cover - budget pass is best effort
    B = None

VERSION = '1.4.0'
DEFAULT_OUTDIR = '/app/output'
DEFAULT_WORKDIR = '/app/work'
DEFAULT_CASE_CANDIDATES = ('/input/case.json', '/app/work/case.json', '/input/input.json',
                           '/input/workorder.json', '/input/case_input.json', '/input/task_case.json')
FIVE_SECTIONS = ('结果趋势', '异常点', '可能原因', '复核步骤', '后续实验建议')
DOMAIN_TERMS = ('异常', '趋势', '拐点', '单位', '阈值', '方法', '批次', '通道', '重复', '对照', '饱和', '截断',
                '缺失', '冲突', '不确定', '复核', '假设', '变量', '偏差', '离群', '校准', '量程', '证据', '结论',
                'anomaly', 'outlier', 'trend', 'change point', 'unit', 'threshold', 'method', 'batch', 'channel',
                'replicate', 'control', 'saturat', 'clip', 'missing', 'conflict', 'uncertain', 'review',
                'hypothes', 'variable', 'bias', 'calibrat', 'range', 'evidence', 'split', 'estimator',
                'baseline', 'noise', 'drift', 'plateau', 'hold-out', 'cross-validation', 'test', 'train')
STOPWORDS = {'with', 'from', 'that', 'this', 'have', 'been', 'were', 'will', 'each', 'which', 'their', 'there',
             'these', 'those', 'into', 'than', 'then', 'them', 'they', 'your', 'about', 'after', 'before',
             'should', 'would', 'could', 'also', 'such', 'only', 'more', 'most', 'some', 'other', 'when',
             'what', 'where', 'while', 'using', 'used', 'file', 'files', 'data', 'result', 'results', 'case',
             'please', 'must', 'need', 'needs', 'make', 'made', 'does', 'not', 'and', 'the', 'for', 'are',
             'you', 'can', 'all', 'any', 'has', 'how', 'its', 'may', 'per', 'see', 'use', 'via', 'was', 'one',
             'two', 'who', 'why', 'our', 'out', 'but', 'let', 'new', 'now', 'own', 'same', 'so', 'too', 'up'}


def find_default_case(workdir=None):
    for c in DEFAULT_CASE_CANDIDATES:
        p = Path(c)
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    if workdir:
        p = Path(workdir) / 'case.json'
        if p.is_file():
            return p
    inp = Path('/input')
    try:
        if inp.is_dir():
            cands = sorted([p for p in inp.glob('*.json') if p.name.lower() not in S.SKIP_NAMES], key=lambda x: x.name.lower())
            for p in cands:
                if p.name.lower() in ('case.json', 'input.json', 'workorder.json', 'case_input.json'):
                    return p
            if cands:
                return cands[0]
    except OSError:
        pass
    return None


def read_task_md(workdir=None):
    for c in ('/input/task.md', '/app/work/task.md'):
        p = Path(c)
        try:
            if p.is_file():
                return p.name, p.read_text('utf-8-sig', errors='replace')[:24000]
        except OSError:
            continue
    if workdir:
        p = Path(workdir) / 'task.md'
        try:
            if p.is_file():
                return p.name, p.read_text('utf-8-sig', errors='replace')[:24000]
        except OSError:
            pass
    return None, ''


def parse_options(case_raw):
    opts = {}
    if isinstance(case_raw, dict):
        for k in ('options', 'analysis_options', 'config', 'settings'):
            sub = case_raw.get(k)
            if isinstance(sub, dict):
                for ok in engine.DEFAULTS:
                    if ok in sub and sub[ok] is not None:
                        opts[ok] = sub[ok]
        for ok in ('sensor_range', 'control_names', 'min_replicates'):
            if case_raw.get(ok) is not None:
                opts[ok] = case_raw[ok]
    return opts


def _inject_index(table, roles):
    cols = list(table['columns'])
    name, k = 'x_index', 2
    while name in cols:
        name = 'x_index_%d' % k
        k += 1
    cols.append(name)
    for i, row in enumerate(table['rows'], 1):
        row[name] = row.get('_data_index', i)
    table['columns'] = cols
    table['notes'] = list(table.get('notes') or []) + ['no time column found; injected 1-based row index %r as x axis' % name]
    return T.detect_roles(cols, table['rows'])


def prepare_tables(tables, opts):
    """Filter empty tables, make (source, sheet) unique, inject x when needed, tune options."""
    kept, roles_list, seen_keys = [], [], set()
    for t in tables:
        rows = t.get('rows') or []
        cols = t.get('columns') or []
        if not rows or not cols:
            continue
        key = (t.get('source'), t.get('sheet'))
        if key in seen_keys:
            j = 2
            while (t.get('source'), '%s#%d' % (t.get('sheet'), j)) in seen_keys:
                j += 1
            t['sheet'] = '%s#%d' % (t.get('sheet'), j)
            key = (t.get('source'), t.get('sheet'))
        seen_keys.add(key)
        roles = T.detect_roles(cols, rows)
        dims = any(roles.get(r) for r in ('sample', 'batch', 'channel', 'group', 'replicate'))
        if roles.get('time') is None and not dims and roles.get('metrics'):
            if len(roles['metrics']) >= 2 or (8 <= len(rows) <= 5000 and len(roles['metrics']) == 1 and roles['metrics'][0]['numeric_fraction'] >= 0.9):
                roles = _inject_index(t, roles)
        kept.append(t)
        roles_list.append(roles)
    est_points = sum(len(t['rows']) * max(1, len(r.get('metrics') or [])) for t, r in zip(kept, roles_list))
    cp_cost = 0.0
    for t, r in zip(kept, roles_list):
        cp_cost += max(1, len(r.get('metrics') or [])) * (len(t['rows']) ** 3) / 4.0
    opts = dict(opts)
    if cp_cost > 1_500_000:
        opts['max_change_points'] = min(int(opts.get('max_change_points') or 600), 12)
        opts['max_slope_points'] = min(int(opts.get('max_slope_points') or 300), 150)
    if cp_cost > 6_000_000:
        opts['max_change_points'] = min(int(opts.get('max_change_points') or 600), 8)
    if cp_cost > 25_000_000:
        opts['max_change_points'] = min(int(opts.get('max_change_points') or 600), 6)
    if est_points > 50000:
        opts['max_mk_points'] = min(int(opts.get('max_mk_points') or 500), 250)
    if est_points > 150000:
        opts['max_mk_points'] = min(int(opts.get('max_mk_points') or 500), 150)
        opts['max_slope_points'] = min(int(opts.get('max_slope_points') or 300), 80)
    return kept, roles_list, opts, est_points


def collect_materials(files, workdir):
    """Read every material, extract zips, and build inventory + text sources + tables."""
    workdir = Path(workdir)
    inventory, text_sources, all_tables, load_errors = [], [], [], []
    parse_list = []
    archive_entries = []
    for p in files:
        if p.suffix.lower() in S.ZIP_SUFFIXES:
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            _zdir, zfiles, znotes = S.extract_zip(p, workdir)
            archive_entries.append({'file': p.name, 'kind': 'archive', 'bytes': size, 'status': 'extracted' if zfiles else 'unparsed',
                                    'tables': 0, 'rows': 0, 'text_chars': 0, 'text_method': None,
                                    'notes': (znotes + ['extracted %d supported file(s) into work/extracted/' % len(zfiles)])[:6]})
            parse_list.extend(zfiles)
        else:
            parse_list.append(p)
    labels = S.label_paths(parse_list)
    for p in parse_list:
        src = labels[p]
        m = S.read_material(p, src)
        tabs = m['tables']
        rows_total = sum(len(t['rows']) for t in tabs)
        has_text = bool(m['text'].strip())
        if tabs:
            status = 'parsed'
        elif has_text and not m['error']:
            status = 'text_only'
        elif m['error']:
            status = 'error'
        else:
            status = 'unparsed'
        entry = {'file': src, 'kind': m['kind'], 'bytes': m['bytes'], 'status': status, 'tables': len(tabs),
                 'rows': rows_total, 'text_chars': len(m['text']), 'text_method': m.get('text_method'),
                 'notes': list(m.get('notes', []))[:6]}
        if m['error']:
            entry['error'] = m['error']
            load_errors.append({'file': src, 'error': m['error']})
        inventory.append(entry)
        all_tables.extend(tabs)
        if has_text:
            text_sources.append({'file': src, 'kind': m['kind'], 'text': m['text'], 'method': m.get('text_method')})
    inventory = archive_entries + inventory
    return inventory, text_sources, all_tables, load_errors


def build_conversion_hints(inventory):
    hints = []
    for e in inventory:
        kind = e.get('kind')
        status = e.get('status')
        if kind == 'pdf' and status != 'parsed' and (e.get('text_chars', 0) < 40 or status == 'error'):
            hints.append({'file': e.get('file'), 'issue': 'PDF text not extracted or incomplete',
                          'action': 'use the runtime pdf-text-tool (or ocr-tool for scans) to dump text/tables, save the numeric tables as CSV/JSON under /app/work/extracted/, then re-run analyze.py auto',
                          'target': '/app/work/extracted/'})
        elif kind == 'image':
            hints.append({'file': e.get('file'), 'issue': 'image-only material (curve/plate/scan)',
                          'action': 'use the runtime ocr-tool to digitize readings into CSV with time/value columns under /app/work/extracted/, then re-run analyze.py auto',
                          'target': '/app/work/extracted/'})
        elif kind == 'legacy_spreadsheet' and status in ('unparsed', 'error'):
            hints.append({'file': e.get('file'), 'issue': 'legacy spreadsheet (.xls/.ods) not readable with the standard library',
                          'action': 'convert to .xlsx/.csv with office-renderer or scientific-python (pandas) into /app/work/extracted/, then re-run analyze.py auto',
                          'target': '/app/work/extracted/'})
        elif kind == 'mat' and status in ('unparsed', 'error'):
            hints.append({'file': e.get('file'), 'issue': 'MAT file had no stdlib-readable numeric array (e.g. v7.3/HDF5 or struct/cell)',
                          'action': 'export numeric arrays to CSV with scientific-python (scipy.io.loadmat / h5py) into /app/work/extracted/, then re-run analyze.py auto',
                          'target': '/app/work/extracted/'})
        elif kind == 'docx' and status == 'unparsed':
            hints.append({'file': e.get('file'), 'issue': 'DOCX text not readable (unexpected package layout)',
                          'action': 'convert to text/markdown with office-renderer into /app/work/extracted/, then re-run analyze.py auto',
                          'target': '/app/work/extracted/'})
        elif kind in ('binary_or_unknown', 'large', 'archive') and status == 'unparsed':
            hints.append({'file': e.get('file'), 'issue': 'unsupported or oversized file',
                          'action': 'inspect manually; if it holds numeric readings, export CSV/JSON under /app/work/extracted/ and re-run analyze.py auto',
                          'target': '/app/work/extracted/'})
    return hints


def _task_terms(case_info, task_md):
    terms = set(DOMAIN_TERMS)
    text = ((case_info or {}).get('task_text') or '') + '\n' + (task_md or '')
    for tok in re.findall(r'[A-Za-z][A-Za-z0-9_-]{3,}', text):
        tl = tok.lower().strip('_-')
        if tl and tl not in STOPWORDS and len(tl) >= 4:
            terms.add(tl)
    for seg in re.findall(r'[\u4e00-\u9fff]{2,8}', text):
        if len(seg) <= 4:
            terms.add(seg)
        else:
            for i in range(0, len(seg) - 1, 2):
                terms.add(seg[i:i + 2])
    # keep the high-signal ones first; cap
    return sorted(terms, key=lambda t: (-(len(t)), t))[:90]


def build_document_evidence(text_sources, case_info, task_md, max_items=26):
    terms = _task_terms(case_info, task_md)
    if not terms:
        return []
    scored = []
    for idx, ts in enumerate(text_sources):
        lines = ts['text'].splitlines()
        for ln_no, line in enumerate(lines[:4000], 1):
            s = line.strip()
            if len(s) < 8 or len(s) > 1200:
                continue
            low = s.lower()
            hits = [t for t in terms if t in low]
            if not hits:
                continue
            scored.append((len(hits), idx, ln_no, s[:220], hits[:6], ts['file']))
    if not scored:
        return []
    scored.sort(key=lambda x: (-x[0], x[1], x[2]))
    picked = sorted(scored[:max_items], key=lambda x: (x[5], x[2]))
    out = []
    for n, (_score, _idx, ln_no, excerpt, hits, fname) in enumerate(picked, 1):
        out.append({'id': 'DOC-%02d' % n, 'source': fname, 'line': ln_no, 'excerpt': excerpt, 'matched_terms': hits})
    return out


def _num(v, nd=4):
    if v is None:
        return 'n/a'
    try:
        f = float(v)
        if math.isfinite(f):
            if abs(f - round(f)) < 1e-9 and abs(f) < 1e15:
                return str(int(round(f)))
            return ('%.' + str(nd) + 'g') % f
    except Exception:
        pass
    return str(v)


def _dims_str(d):
    if not isinstance(d, dict):
        return ''
    parts = ['%s=%s' % (k, d[k]) for k in ('sample', 'batch', 'channel', 'group', 'replicate') if d.get(k) not in (None, '')]
    return '，'.join(parts)


def _pair(v, i):
    if isinstance(v, (list, tuple)) and len(v) > i:
        return v[i]
    return None


def _is_true(v):
    return bool(v)


def build_evidence(result, doc_evidence):
    """Ordered evidence list: anomaly rows first, then trends, causes, quality items, document excerpts."""
    ev, maps = [], {'anomaly': {}, 'cause': {}, 'trend': {}, 'doc': {}, 'factor': {}}
    seen = set()

    def add(item, bucket=None, key=None):
        sig = (item.get('kind'), item.get('source'), item.get('row'), item.get('metric'), item.get('excerpt'))
        if sig in seen:
            return None
        seen.add(sig)
        item = dict(item)
        item['id'] = 'EV-%04d' % (len(ev) + 1)
        ev.append(item)
        if bucket is not None and key is not None:
            maps[bucket][key] = item['id']
        return item['id']

    for a in (result.get('anomalies') or [])[:1500]:
        if not isinstance(a, dict):
            continue
        src = '%s%s' % (a.get('source'), ('/' + str(a.get('sheet'))) if a.get('sheet') not in (None, '') else '')
        exc = 'anomaly %s at %s row %s: %s=%s (x=%s), attribution=%s' % (
            a.get('id'), src, a.get('row'), a.get('metric'), _num(a.get('y_value', a.get('y_raw'))),
            _num(a.get('x')) if a.get('x') is not None else 'n/a', (a.get('attribution') or {}).get('label'))
        add({'kind': 'anomaly_row', 'anomaly_id': a.get('id'), 'source': a.get('source'), 'sheet': a.get('sheet'), 'row': a.get('row'),
             'rows': a.get('rows'), 'metric': a.get('metric'), 'x': a.get('x'), 'y_value': a.get('y_value'), 'y_raw': a.get('y_raw'),
             'excerpt': exc}, 'anomaly', a.get('id'))
    n_trend_ev = 0
    for t in result.get('trends') or []:
        if not isinstance(t, dict) or n_trend_ev >= 220:
            continue
        tr = t.get('trend') or {}
        cp = t.get('change_point') or {}
        plat = t.get('plateau') or []
        sig_cp = bool(cp.get('significant'))
        if not (tr.get('significant') or sig_cp or plat):
            continue
        n_trend_ev += 1
        add({'kind': 'trend', 'series_id': t.get('series_id'), 'source': t.get('source'), 'sheet': t.get('sheet'), 'metric': t.get('metric'),
             'slope_per_x': tr.get('slope_per_x'), 'mk_p': tr.get('mk_p'), 'direction': tr.get('direction'),
             'change_point_x': cp.get('x') if sig_cp else None, 'change_point_p': cp.get('p_value') if sig_cp else None,
             'plateau': plat[:2],
             'excerpt': 'series %s %s/%s: slope=%s mk_p=%s signif=%s cp_x=%s cp_p=%s plateau=%d' % (
                 t.get('series_id'), t.get('source'), t.get('metric'), _num(tr.get('slope_per_x')), _num(tr.get('mk_p')), bool(tr.get('significant')),
                 _num(cp.get('x')) if sig_cp else 'none', _num(cp.get('p_value')) if sig_cp else 'none', len(plat))}, 'trend', t.get('series_id'))
    for c in result.get('cause_candidates') or []:
        if not isinstance(c, dict):
            continue
        sup = c.get('support') or []
        first = sup[0].get('claim') if sup and isinstance(sup[0], dict) else ''
        add({'kind': 'cause', 'cause_id': c.get('id'), 'rule': c.get('rule'), 'evidence_strength': c.get('evidence_strength'),
             'source': 'derived:cause_candidates', 'row': None, 'metric': None,
             'excerpt': '%s [%s] strength=%s: %s | support: %s' % (c.get('id'), c.get('rule'), _num(c.get('evidence_strength')), str(c.get('statement') or '')[:180], str(first)[:140])},
            'cause', c.get('id'))
    fa = result.get('factor_analysis') or {}
    for rec in (fa.get('comparisons_notable') or [])[:60]:
        if not isinstance(rec, dict):
            continue
        minfo = 'factor %s %s levels=%s metric=%s design=%s n_blocks=%s median_diff=%s wins=%s sign_test_p=%s verdict=%s' % (
            rec.get('dimension'), rec.get('id'), '/'.join(str(x) for x in (rec.get('levels') or [])),
            rec.get('metric'), rec.get('design'), rec.get('n_blocks'), _num(rec.get('median_diff')),
            rec.get('wins'), _num(rec.get('sign_test_p')), rec.get('verdict'))
        obl = [b for b in (rec.get('outlier_blocks') or [])[:3] if isinstance(b, dict)]
        if obl:
            minfo += ' | outlier_blocks: ' + '; '.join('x=%s diff=%s rows_a=%s rows_b=%s' % (
                _num(b.get('x')), _num(b.get('diff')), (b.get('rows_a') or ['?'])[0], (b.get('rows_b') or ['?'])[0]) for b in obl)
        add({'kind': 'factor_comparison', 'factor_id': rec.get('id'), 'dimension': rec.get('dimension'), 'levels': rec.get('levels'),
             'design': rec.get('design'), 'source': rec.get('source'), 'sheet': rec.get('sheet'), 'row': None, 'metric': rec.get('metric'),
             'n_blocks': rec.get('n_blocks'), 'median_diff': rec.get('median_diff'), 'sign_test_p': rec.get('sign_test_p'),
             'verdict': rec.get('verdict'), 'excerpt': minfo}, 'factor', rec.get('id'))
    ann = result.get('annotation_links') or {}
    for lk in (ann.get('links') or [])[:12]:
        if not isinstance(lk, dict):
            continue
        add({'kind': 'metadata_link', 'source': lk.get('metadata_table'), 'sheet': lk.get('metadata_sheet'), 'row': None, 'metric': None,
             'method': lk.get('method'), 'n_linked': lk.get('n_linked'), 'fields_added': lk.get('fields_added'),
             'excerpt': 'metadata %s%s linked to %s series by %s; fields=%s; caveat=%s' % (
                 lk.get('metadata_table'), ('/' + str(lk.get('metadata_sheet'))) if lk.get('metadata_sheet') not in (None, '') else '',
                 lk.get('n_linked'), lk.get('method'), ', '.join(lk.get('fields_added') or [])[:8], str(lk.get('caveat') or '')[:160])})
    dq = result.get('data_quality') or {}
    for g in (dq.get('gaps') or [])[:80]:
        if not isinstance(g, dict):
            continue
        add({'kind': 'data_quality_gap', 'source': g.get('source'), 'sheet': g.get('sheet'), 'row': g.get('row'), 'metric': g.get('metric'),
             'excerpt': 'quality gap %s at %s row %s: raw=%s (%s)' % (g.get('reason'), g.get('source'), g.get('row'), _num(g.get('raw')), str(g.get('note') or '')[:140])})
    for f in (dq.get('flags') or [])[:60]:
        if not isinstance(f, dict):
            continue
        add({'kind': 'data_quality_flag', 'source': f.get('source'), 'sheet': f.get('sheet'), 'row': f.get('row'), 'metric': f.get('metric'),
             'excerpt': 'flag %s at %s row %s: %s' % (f.get('flag'), f.get('source'), f.get('row'), str(f.get('detail') or '')[:160])})
    for d in doc_evidence or []:
        add({'kind': 'document_excerpt', 'source': d.get('source'), 'line': d.get('line'), 'row': d.get('line'), 'metric': None,
             'excerpt': d.get('excerpt'), 'matched_terms': d.get('matched_terms')}, 'doc', d.get('id'))
    return ev, maps


def build_result_trends(result, ev_maps):
    out = []
    s = result.get('summary') or {}
    opts = result.get('options_used') or {}
    trends = [t for t in (result.get('trends') or []) if isinstance(t, dict)]
    out.append('数据概况：解析 %d 个数据表（%d 行、%d 个指标列），构建 %d 条序列；其中 %d 条满足 ≥%s 点用于趋势/拐点检验，%d 条短序列归入 %d 个重复组（共 %d 个参与统计的点）。当前状态：%s。' % (
        s.get('n_tables', 0), s.get('n_rows', 0), s.get('n_metrics', 0), s.get('n_series_total', 0), s.get('n_series_analysed', 0),
        opts.get('min_series_points', 4), max(0, (s.get('n_series_total', 0) or 0) - (s.get('n_series_analysed', 0) or 0)),
        s.get('n_tab_groups', 0), s.get('n_points_analysed', 0), result.get('status')))
    if not trends:
        out.append('本次没有形成可检验的数值序列（缺失/未解析材料与转换建议见 materials_inventory 与 conversion_hints）；以下不包含趋势判断，需先补充或转换材料后重跑。')
        out.extend(_factor_narrative(result, ev_maps))
        return out
    sig = [t for t in trends if _is_true((t.get('trend') or {}).get('significant'))]
    inc = [t for t in sig if (t.get('trend') or {}).get('direction') == 'increasing']
    dec = [t for t in sig if (t.get('trend') or {}).get('direction') == 'decreasing']
    cps = [t for t in trends if _is_true((t.get('change_point') or {}).get('significant'))]
    plats = [t for t in trends if t.get('plateau')]
    if sig:
        out.append('趋势检验：%d/%d 条序列通过 Mann-Kendall 显著趋势（上升 %d 条、下降 %d 条，alpha=%s）；%d 条序列检出显著拐点（alpha=%s）；%d 条序列存在平台/饱和段。' % (
            len(sig), len(trends), len(inc), len(dec), _num(opts.get('mk_alpha', 0.05)), len(cps), _num(opts.get('change_point_alpha', 0.01)), len(plats)))
    else:
        out.append('趋势检验：%d 条序列均未达到 Mann-Kendall 显著趋势（alpha=%s）；%d 条序列检出显著拐点（alpha=%s）；%d 条序列存在平台/饱和段。' % (
            len(trends), _num(opts.get('mk_alpha', 0.05)), len(cps), _num(opts.get('change_point_alpha', 0.01)), len(plats)))

    def keyf(t):
        return (0 if _is_true((t.get('trend') or {}).get('significant')) else 1,
                0 if _is_true((t.get('change_point') or {}).get('significant')) else 1,
                0 if t.get('plateau') else 1, str(t.get('series_id')))
    ordered = sorted(trends, key=keyf)
    interesting = [t for t in ordered if _is_true((t.get('trend') or {}).get('significant')) or _is_true((t.get('change_point') or {}).get('significant')) or t.get('plateau')]
    for t in interesting[:12]:
        tr = t.get('trend') or {}
        cp = t.get('change_point') or {}
        dims = _dims_str(t.get('dims'))
        bits = ['%s（%s 指标 %s%s，n=%s，x∈[%s, %s]）' % (
            t.get('series_id'), t.get('source'), t.get('metric'), ('，' + dims) if dims else '', t.get('n_points'),
            _num(_pair(t.get('x_range'), 0)), _num(_pair(t.get('x_range'), 1)))]
        if _is_true(tr.get('significant')):
            bits.append('%s趋势 Theil-Sen 斜率 %s/单位x（总变化 %s，MK Z=%s，p=%s）' % (
                '上升' if tr.get('direction') == 'increasing' else '下降', _num(tr.get('slope_per_x')), _num(tr.get('total_change')),
                _num(tr.get('mk_Z')), _num(tr.get('mk_p'))))
        if _is_true(cp.get('significant')):
            lmed, rmed = cp.get('left_median'), cp.get('right_median')
            mdiff = (rmed - lmed) if isinstance(lmed, (int, float)) and isinstance(rmed, (int, float)) else None
            bits.append('显著拐点位于 x=%s（行 %s→%s）：两段稳健直线在断点处的外推差 %s（z=%s，Bonferroni 校正 p=%s），左右中位数 %s→%s（中位数差 %s）' % (
                _num(cp.get('x')), cp.get('row_before'), cp.get('row_after'), _num(cp.get('jump')), _num(cp.get('z')),
                _num(cp.get('p_value')), _num(lmed), _num(rmed), _num(mdiff)))
        for p in (t.get('plateau') or [])[:2]:
            bits.append('平台段 x∈[%s, %s]（行 %s–%s，中位值 %s）' % (
                _num(p.get('x_start')), _num(p.get('x_end')), p.get('from_row'), p.get('to_row'), _num(p.get('y_median'))))
        eid = ev_maps.get('trend', {}).get(t.get('series_id'))
        if eid:
            bits.append('证据 %s' % eid)
        out.append('；'.join(bits) + '。')
    if len(interesting) > 12:
        out.append('其余 %d 条有显著趋势/拐点/平台的序列详见 trends 与 evidence。' % (len(interesting) - 12))
    nsig = [t for t in trends if t not in sig]
    if nsig:
        sample = '、'.join('%s(%s)' % (t.get('series_id'), t.get('metric')) for t in nsig[:5])
        out.append('%d 条序列未见显著单调趋势（如 %s）；这不等于无变化，可能为平稳过程、噪声主导或需要更多重复/更长窗口。' % (len(nsig), sample))
    groups = [g for g in (result.get('group_summaries') or []) if isinstance(g, dict)]
    if groups:
        short = [g for g in groups if isinstance(g.get('n_values'), int) and g['n_values'] < 3]
        meds = [g.get('median') for g in groups if isinstance(g.get('median'), (int, float))]
        out.append('短序列重复组：共 %d 组（按样本/批次/通道/组别聚合）；中位数范围 %s–%s；重复数不足（<3）的组 %d 个%s。' % (
            len(groups), _num(min(meds) if meds else None), _num(max(meds) if meds else None), len(short),
            ('，例如 ' + '、'.join('%s/%s(n=%s)' % (g.get('group_id'), g.get('metric'), g.get('n_values')) for g in short[:4])) if short else ''))
    ctrl = [g for g in groups if g.get('is_control')]
    out.append('对照组：%s。' % (
        ('识别到 %d 个对照重复组（%s）' % (len(ctrl), '、'.join('%s/%s' % (g.get('group_id'), g.get('metric')) for g in ctrl[:4]))) if ctrl
        else '未在列名/样本名/组别中识别到对照（若实际存在对照组但命名不同，请在 case.json options.control_names 中指定后重跑）'))
    out.extend(_factor_narrative(result, ev_maps))
    return out


def _factor_narrative(result, ev_maps):
    out = []
    fa = result.get('factor_analysis') or {}
    ann = result.get('annotation_links') or {}
    n_comp = fa.get('n_comparisons') or 0
    if n_comp or fa.get('n_factors'):
        vc = fa.get('verdict_counts') or {}
        out.append('因子/设计对比：共 %d 个因子维度、%d 组共享区组配对比较（%d 组达到可报告差异：%s）。比较只使用各水平共同出现的区组（x/数据划分/类别组合），报告区组数、差值方向、符号检验 p 与逐区组差值。' % (
            fa.get('n_factors') or 0, n_comp, fa.get('n_notable') or 0, '、'.join('%s=%s' % (k, vc[k]) for k in sorted(vc)) or '无'))
        for rec in (fa.get('comparisons_notable') or [])[:10]:
            if not isinstance(rec, dict):
                continue
            lv = rec.get('levels') or []
            wins = rec.get('wins') or {}
            bits = ['%s 维度 %s：%s 对比 %s（指标 %s，设计 %s）' % (
                rec.get('id'), rec.get('dimension'), lv[0] if len(lv) > 0 else '?', lv[1] if len(lv) > 1 else '?', rec.get('metric'), rec.get('design'))]
            bits.append('共享区组 %s 个，中位差 %s（范围 %s–%s）' % (rec.get('n_blocks'), _num(rec.get('median_diff')), _num(rec.get('diff_min')), _num(rec.get('diff_max'))))
            if wins:
                bits.append('胜出计数 %s' % ', '.join('%s=%s' % (k, wins[k]) for k in sorted(wins)))
            bits.append('符号检验 p=%s，判定 %s' % (_num(rec.get('sign_test_p')), rec.get('verdict')))
            obs = [b for b in (rec.get('outlier_blocks') or []) if isinstance(b, dict)]
            if obs:
                bits.append('区组特异离群块：%s' % '；'.join('x=%s 差值 %s（行 %s vs %s）' % (
                    _num(b.get('x')), _num(b.get('diff')), (b.get('rows_a') or ['?'])[0], (b.get('rows_b') or ['?'])[0]) for b in obs[:4]))
            eid = ev_maps.get('factor', {}).get(rec.get('id'))
            if eid:
                bits.append('证据 %s' % eid)
            out.append('；'.join(bits) + '。')
        if (fa.get('n_notable') or 0) > 10:
            out.append('其余 %d 组显著/离群因子对比见 factor_analysis.comparisons_notable 与 evidence。' % ((fa.get('n_notable') or 0) - 10))
    elif fa.get('error'):
        out.append('因子/设计对比未完成：%s。' % str(fa.get('error'))[:160])
    if ann.get('n_metadata_tables'):
        lks = ann.get('links') or []
        out.append('元数据/注释表：检测到 %d 个元数据表（已从数值序列中排除，避免把协变量当读数分析），按 %s 将属性关联到 %d 条序列；推断方式（后缀/列序等）需按 annotation_links.caveat 人工核对。' % (
            ann.get('n_metadata_tables', 0), '、'.join(sorted(set(str(l.get('method')) for l in lks if isinstance(l, dict)))) or '无可用键', ann.get('n_linked', 0)))
    return out


def build_result_anomalies(result, ev_maps):
    out = []
    s = result.get('summary') or {}
    opts = result.get('options_used') or {}
    anomalies = [a for a in (result.get('anomalies') or []) if isinstance(a, dict)]
    if not anomalies:
        out.append('在已解析的 %d 条序列 / %d 个重复组中未检出超过阈值的异常点（去趋势残差 modified z 阈值 %s；局部偏离比阈值 %s；重复组内偏离阈值 %s）。未检出不等于数据无问题，仍需核对未解析材料、数据质量标记与对照设置。' % (
            s.get('n_series_analysed', 0), s.get('n_tab_groups', 0), _num(opts.get('modz_threshold')), _num(opts.get('local_ratio_threshold')), _num(opts.get('group_shift_threshold'))))
    else:
        by_sev = s.get('anomalies_by_severity') or {}
        by_kind = s.get('anomalies_by_kind') or {}
        out.append('共检出 %d 个异常点（严重度 high=%s / medium=%s / low=%s；类型 %s）。判定依据：去趋势残差 modified z>%s、局部偏离比>%s、重复组内稳健偏离>%s 以及饱和重复段检测。' % (
            len(anomalies), by_sev.get('high', 0), by_sev.get('medium', 0), by_sev.get('low', 0),
            ', '.join('%s=%s' % (k, by_kind[k]) for k in sorted(by_kind)) or 'n/a',
            _num(opts.get('modz_threshold')), _num(opts.get('local_ratio_threshold')), _num(opts.get('group_shift_threshold'))))
        rank = {'high': 0, 'medium': 1, 'low': 2}
        try:
            ordered = sorted(anomalies, key=lambda a: (rank.get(a.get('severity'), 3), -float(a.get('score') or 0), str(a.get('id'))))
        except Exception:
            ordered = anomalies
        for a in ordered[:30]:
            dims = ['%s=%s' % (dn, a.get(dn)) for dn in ('sample', 'batch', 'channel', 'group', 'replicate') if a.get(dn) not in (None, '')]
            attr = a.get('attribution') or {}
            bits = ['%s [%s/%s] %s%s 第 %s 行指标 %s%s' % (
                a.get('id'), a.get('kind'), a.get('severity'), a.get('source'), ('/' + str(a.get('sheet'))) if a.get('sheet') not in (None, '') else '',
                a.get('row'), a.get('metric'), ('（' + '，'.join(dims) + '）') if dims else '')]
            if a.get('x') is not None or a.get('y_value') is not None:
                bits.append('x=%s，观测值 %s' % (_num(a.get('x')) if a.get('x') is not None else 'n/a', _num(a.get('y_value'))))
            if a.get('y_raw') is not None and a.get('y_value') is not None and a.get('y_raw') != a.get('y_value'):
                bits.append('原始值 %s' % _num(a.get('y_raw')))
            if a.get('unit_original') and a.get('unit_canonical') and a.get('unit_original') != a.get('unit_canonical'):
                bits.append('单位已由 %s 规范化为 %s' % (a.get('unit_original'), a.get('unit_canonical')))
            if a.get('residual') is not None:
                bits.append('残差 %s，modified z=%s' % (_num(a.get('residual')), _num(a.get('modified_z'))))
            if a.get('local_residual') is not None:
                bits.append('局部残差 %s（局部比值 %s）' % (_num(a.get('local_residual')), _num(a.get('local_ratio'))))
            if attr:
                bits.append('归因 %s（维度 %s=%s）' % (attr.get('label'), attr.get('dimension'), attr.get('value')))
            eid = ev_maps.get('anomaly', {}).get(a.get('id'))
            if eid:
                bits.append('证据 %s' % eid)
            out.append('；'.join(bits) + '。')
        if len(anomalies) > 30:
            out.append('其余 %d 个异常点已在 anomalies 与 evidence 中逐条给出（如 %s 等）。' % (len(anomalies) - 30, ', '.join(str(a.get('id')) for a in ordered[30:42])))
    so = [x for x in (result.get('series_outliers') or []) if isinstance(x, dict)]
    if so:
        cnt = s.get('n_series_outliers', len(so))
        parts = []
        for x in so[:8]:
            fl = []
            for f in (x.get('flags') or [])[:3]:
                if not isinstance(f, dict):
                    continue
                z = f.get('modified_z')
                fl.append('%s=%s（同侪中位 %s%s）' % (
                    f.get('feature'), _num(f.get('value')), _num(f.get('peer_median')),
                    ('，z=%s' % _num(z)) if z is not None else '，MAD=0 相对差超限'))
            parts.append('%s %s（%s，峰值行 %s）：%s' % (
                x.get('series_id'), x.get('metric'), x.get('peer_group'), (x.get('features') or {}).get('peak_row'),
                '；'.join(fl) or '见记录'))
        out.append('整曲线同侪离群（跨曲线筛查，非单点异常）：%d 条被标记（同文件/工作表内指标主名相同、曲线数≥8，留一法同侪中位数/MAD，|修正 z|≥4 且相对偏差≥10%%，或 MAD=0 时相对差>5%%）；%s%s。这类结果只提示该曲线相对同侪整体偏高/偏低、斜率或峰值位置异常，不判定对错，应回读峰值行与原始曲线核对。' % (
            cnt, '；'.join(parts), '；其余见 series_outliers' if len(so) > 8 else ''))
    clusters = result.get('clusters') or []
    if clusters:
        parts = []
        for c in clusters[:10]:
            if not isinstance(c, dict):
                continue
            total = (c.get('size') or 0) + (c.get('outside') or 0)
            parts.append('%s(%s %s=%s，%s/%s 条序列，富集倍数 %s%s)' % (
                c.get('id'), c.get('type'), c.get('dimension'), c.get('value'), c.get('size'), total, _num(c.get('enrichment')),
                '，含对照' if c.get('control_involved') else ''))
        out.append('异常聚类：%d 个簇；%s%s。' % (len(clusters), '；'.join(parts), '；其余见 clusters' if len(clusters) > 10 else ''))
    sht = result.get('shared_timepoints') or []
    if sht:
        parts = ['x=%s 处 %s 个异常共享（%s）' % (_num(e.get('x')), e.get('n_anomalies'), ','.join(str(x) for x in (e.get('anomaly_ids') or [])[:6])) for e in sht[:8] if isinstance(e, dict)]
        out.append('共享 x 异常点：%d 组；%s；提示优先排查同一时刻的共因（进样、换批、采集触发等）。' % (len(sht), '；'.join(parts)))
    fa = result.get('factor_analysis') or {}
    obs_recs = [r for r in (fa.get('comparisons_notable') or []) if isinstance(r, dict) and r.get('verdict') == 'block_specific_outlier']
    if obs_recs:
        parts = []
        for rec in obs_recs[:8]:
            lv = rec.get('levels') or []
            obl = [b for b in (rec.get('outlier_blocks') or []) if isinstance(b, dict)]
            parts.append('%s（%s：%s vs %s，%s 个区组中离群块 %s）' % (
                rec.get('id'), rec.get('dimension'), lv[0] if lv else '?', lv[1] if len(lv) > 1 else '?', rec.get('n_blocks'),
                '、'.join('x=%s(差值 %s)' % (_num(b.get('x')), _num(b.get('diff'))) for b in obl[:4]) or '见记录'))
        out.append('区组特异离群（因子对比判定 block_specific_outlier）：%d 组；%s。这类差异只在个别区组出现，提示该区组的数据质量/操作异常或交互效应，应先复核该区组原始记录，不宜直接当作主效应。' % (len(obs_recs), '；'.join(parts)))
    dq = result.get('data_quality') or {}
    if dq.get('n_gaps') or dq.get('n_flags'):
        out.append('数据质量/缺口：%d 个缺失/哨兵/单位类缺口，%d 条质量标记（详见 data_quality 与 evidence 中的 data_quality_gap/flag 项）；缺失与哨兵值已从统计中排除，未当作真实读数。' % (dq.get('n_gaps', 0), dq.get('n_flags', 0)))
    return out


def build_cause_narrative(result, ev_maps):
    out = []
    causes = [c for c in (result.get('cause_candidates') or []) if isinstance(c, dict)]
    if not causes:
        out.append('未产生原因候选（没有异常，或数据不足以支撑假设）；请结合 uncertainties 与 conversion_hints 先行补充数据。')
        return out
    out.append('以下 %d 条为按证据强度降序排列的候选原因（假设而非结论；evidence_strength 由一致性、覆盖度、无伪迹支持、对照状态加权，范围 0–1，不是概率）：' % len(causes))
    for c in causes[:12]:
        sup = c.get('support') or []
        claim = sup[0].get('claim') if sup and isinstance(sup[0], dict) else ''
        against = c.get('against') or []
        bits = ['%s [%s] 证据强度 %s：%s' % (c.get('id'), c.get('rule'), _num(c.get('evidence_strength')), c.get('statement'))]
        if claim:
            bits.append('主要证据：%s（支持项 %d 条）' % (claim, len(sup)))
        if against:
            bits.append('反证/局限：%s' % str(against[0])[:180])
        if c.get('confound_risk'):
            bits.append('混淆风险：%s' % str(c.get('confound_risk'))[:140])
        if c.get('target_anomalies'):
            bits.append('涉及异常：%s' % ','.join(str(x) for x in c.get('target_anomalies')[:10]))
        eid = ev_maps.get('cause', {}).get(c.get('id'))
        if eid:
            bits.append('证据 %s' % eid)
        out.append('；'.join(bits) + '。')
    if len(causes) > 12:
        out.append('其余 %d 条较低强度候选见 cause_candidates。' % (len(causes) - 12))
    out.append('注意：以上原因均由数据证据规则（批次/通道/样本/时间点聚集、对照一致性、饱和/平台、重复不足、趋势/拐点）生成，不含文献或机理推断；所有候选均为待确认假设，需按 review_steps 复核后再定论。')
    return out


def _row_ref(x):
    if isinstance(x, (list, tuple)) and len(x) >= 3:
        where = str(x[0]) + (('/' + str(x[1])) if x[1] not in (None, '') else '')
        return '%s 第 %s 行' % (where[:40], x[2] if x[2] is not None else '?')
    if isinstance(x, (list, tuple)) and len(x) == 2:
        return '%s 第 %s 行' % (str(x[0])[:40], x[1] if x[1] is not None else '?')
    return str(x)


def build_review_narrative(result):
    out = []
    steps = [s for s in (result.get('review_steps') or []) if isinstance(s, dict)]
    if not steps:
        out.append('未生成复核步骤（没有异常或原因候选）；至少应核对原始数据与材料完整性。')
        return out
    out.append('共有 %d 条可执行复核步骤（每步含操作类型、目标文件/行/字段、通过标准与失败处理）：' % len(steps))
    for st in steps[:16]:
        tg = st.get('targets') or {}
        files = tg.get('files') or []
        rows = tg.get('rows') or []
        fields = tg.get('fields') or []
        bits = ['%s（对应原因 %s，操作 %s）' % (st.get('id'), st.get('cause_id') or '全局', st.get('action_type'))]
        tgt = []
        if files:
            tgt.append('文件 ' + ','.join(str(x)[:40] for x in files[:4]))
        if rows:
            tgt.append('行 ' + '、'.join(_row_ref(x) for x in rows[:8]))
        if fields:
            tgt.append('字段/指标 ' + ','.join(str(x)[:24] for x in fields[:4]))
        if tgt:
            bits.append('目标：' + '；'.join(tgt))
        bits.append('操作：%s' % str(st.get('instruction') or '')[:320])
        bits.append('通过标准：%s' % str(st.get('pass_criterion') or '')[:220])
        bits.append('不通过时：%s' % str(st.get('fail_action') or '')[:200])
        out.append('；'.join(bits) + '。')
    if len(steps) > 16:
        out.append('其余 %d 条复核步骤（含每条原因对应的专项复核）见 review_steps。' % (len(steps) - 16))
    fa = result.get('factor_analysis') or {}
    ann = result.get('annotation_links') or {}
    if fa.get('comparisons_notable'):
        out.append('因子对比复核：%d 组可报告差异中，level_difference 需检查区组是否独立、效应量是否有实际意义；block_specific_outlier 应优先复核离群区组对应的原始文件与行（见 factor_analysis.comparisons_notable 的 outlier_blocks.rows_a/rows_b 及 evidence 的 factor_comparison 项）。' % len(fa.get('comparisons_notable') or []))
    if ann.get('links'):
        out.append('元数据关联复核：按 annotation_links 每条 link 的 method 与 caveat 核对 ID 映射（numeric-suffix/row-order/index-suffix 属于推断方式），确认后再引用关联因子的对比结论。')
    if result.get('series_outliers'):
        out.append('同侪离群曲线复核：按 series_outliers 每条记录的 source/sheet/metric 与 features.peak_row 回读该曲线峰值行及相邻点原始读数，核对是否整条曲线平移/量程档位不同/装夹或通道异常，再决定保留或复测。')
    return out


def build_next_narrative(result):
    out = []
    nxt = [n for n in (result.get('next_experiments') or []) if isinstance(n, dict)]
    if not nxt:
        out.append('未生成后续实验建议；请先补充材料并复核。')
        return out
    out.append('共 %d 条后续实验/补充采集建议（按优先级 high→medium→low）：' % len(nxt))
    for n in nxt[:14]:
        bits = ['%s [%s] %s' % (n.get('id'), n.get('priority'), str(n.get('change') or '')[:260])]
        if n.get('rationale'):
            bits.append('理由：%s' % str(n.get('rationale'))[:200])
        if n.get('linked_causes'):
            bits.append('关联原因：%s' % ','.join(str(x) for x in n.get('linked_causes')[:8]))
        if n.get('resource_note'):
            bits.append('资源：%s' % str(n.get('resource_note'))[:140])
        if n.get('linked_evidence'):
            bits.append('依据：%s' % str(n.get('linked_evidence'))[:140])
        out.append('；'.join(bits) + '。')
    if len(nxt) > 14:
        out.append('其余 %d 条见 next_experiments。' % (len(nxt) - 14))
    plan = result.get('experiment_plan') or {}
    if plan:
        n_h = len(plan.get('hypotheses') or [])
        n_c = len(plan.get('controls') or [])
        n_s = len(plan.get('steps') or [])
        out.append('配套实验方案见 experiment_plan：%d 条假设、%d 条控制/对照设置、%d 条步骤、%d 条决策标准；方案依据与风险见 basis_and_risks。' % (
            n_h, n_c, n_s, len(plan.get('decision_criteria') or [])))
    fa = result.get('factor_analysis') or {}
    if fa.get('n_comparisons'):
        design = sorted(set(str(r.get('design')) for r in (fa.get('comparisons') or []) if isinstance(r, dict)))
        vc = fa.get('verdict_counts') or {}
        recs = []
        if 'block_specific_outlier' in vc:
            recs.append('对 block_specific_outlier 涉及的区组按原条件盲法复测并保留逐区组记录，确认是交互效应还是区组意外')
        if 'level_difference' in vc:
            recs.append('将因子对比扩展到更多独立区组（建议 6~10 个以上）并预先登记主比较，避免多重比较与事后挑选')
        if not recs:
            recs.append('保持现有区组设计并增加独立重复，以估计因子效应区间')
        out.append('基于因子/设计对比（%d 组比较，判定 %s，设计 %s）的后续建议：%s；下一轮可按 experiment_plan.factor_checks 指定主因子与区组，并报告效应量与符号检验。' % (
            fa.get('n_comparisons') or 0, '、'.join('%s=%s' % (k, vc[k]) for k in sorted(vc)) or '无', '、'.join(design) or 'n/a', '；'.join(recs)))
    return out


def build_five_sections(result, ev_maps):
    trends = build_result_trends(result, ev_maps)
    anoms = build_result_anomalies(result, ev_maps)
    causes = build_cause_narrative(result, ev_maps)
    reviews = build_review_narrative(result)
    nxt = build_next_narrative(result)
    result['result_trends'] = trends
    result['result_anomalies'] = anoms
    result['cause_narrative'] = causes
    result['five_sections'] = {'结果趋势': trends, '异常点': anoms, '可能原因': causes, '复核步骤': reviews, '后续实验建议': nxt}
    return result


CONTRACT_ALIAS_RULES = (
    ('case_id', 'case_id'), ('caseid', 'case_id'), ('case_no', 'case_id'), ('input_id', 'case_id'),
    ('案例编号', 'case_id'), ('任务编号', 'case_id'), ('输入标识', 'case_id'), ('任务标识', 'case_id'),
    ('运行状态', 'status'), ('状态', 'status'),
    ('factor', 'factor_analysis'), ('comparison', 'factor_analysis'), ('pairwise', 'factor_analysis'), ('contrast', 'factor_analysis'),
    ('anova', 'factor_analysis'), ('因子', 'factor_analysis'), ('因素', 'factor_analysis'), ('对比分析', 'factor_analysis'), ('对比结果', 'factor_analysis'),
    ('annotation', 'annotation_links'), ('metadata', 'annotation_links'), ('元数据', 'annotation_links'), ('注释表', 'annotation_links'),
    ('covariate', 'annotation_links'), ('协变量', 'annotation_links'), ('sample_sheet', 'annotation_links'),
    ('conclusion', 'five_sections'), ('five_section', 'five_sections'), ('五段', 'five_sections'), ('answer', 'five_sections'),
    ('主结果', 'five_sections'), ('final_answer', 'five_sections'),
    ('summary', 'summary'), ('概述', 'summary'), ('摘要', 'summary'),
    ('trend', 'result_trends'), ('趋势', 'result_trends'),
    ('anomal', 'anomalies'), ('异常', 'anomalies'), ('outlier', 'anomalies'), ('离群', 'anomalies'),
    ('possible_cause', 'cause_candidates'), ('cause', 'cause_candidates'), ('原因', 'cause_candidates'), ('reason', 'cause_candidates'),
    ('hypothes', 'cause_candidates'), ('归因', 'cause_candidates'), ('attribution', 'cause_candidates'),
    ('review_step', 'review_steps'), ('review', 'review_steps'), ('复核', 'review_steps'), ('recheck', 'review_steps'),
    ('verif', 'review_steps'), ('核查', 'review_steps'), ('checklist', 'review_steps'),
    ('follow_up', 'next_experiments'), ('followup', 'next_experiments'), ('next_experiment', 'next_experiments'),
    ('next_round', 'next_experiments'), ('后续', 'next_experiments'), ('future_experiment', 'next_experiments'), ('recommend', 'next_experiments'),
    ('experiment_plan', 'experiment_plan'), ('experimental_plan', 'experiment_plan'), ('plan', 'experiment_plan'), ('方案', 'experiment_plan'), ('protocol', 'experiment_plan'),
    ('实验设计', 'experiment_plan'), ('study_design', 'experiment_plan'), ('experimental_design', 'experiment_plan'),
    ('basis', 'basis_and_risks'), ('risk', 'basis_and_risks'), ('依据', 'basis_and_risks'),
    ('confirm', 'confirmation_items'), ('确认', 'confirmation_items'),
    ('uncertain', 'uncertainties'), ('不确定', 'uncertainties'),
    ('limitation', 'limitations'), ('限制', 'limitations'),
    ('change', 'change_log'), ('变更', 'change_log'), ('changelog', 'change_log'),
    ('evidence', 'evidence'), ('citation', 'evidence'), ('source', 'evidence'), ('来源', 'evidence'), ('证据', 'evidence'),
    ('material', 'materials_inventory'), ('材料', 'materials_inventory'), ('文件清单', 'materials_inventory'),
    ('inventory', 'data_inventory'), ('数据清单', 'data_inventory'), ('file', 'materials_inventory'),
    ('task', 'task_context'), ('context', 'task_context'), ('input', 'task_context'),
    ('status', 'status'), ('quality', 'data_quality'), ('数据质量', 'data_quality'), ('gap', 'data_quality'), ('缺失', 'data_quality'),
    ('cluster', 'clusters'), ('group_summar', 'group_summaries'),
)


def _norm_key(s):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', str(s).lower())


def _map_contract_name(name):
    low = str(name).lower()
    for keyword, target in CONTRACT_ALIAS_RULES:
        if keyword in low:
            return target
    return None


def _zh_section_for(key):
    s = str(key)
    k = s.lower()
    if s in FIVE_SECTIONS:
        return s
    if '趋势' in s or 'trend' in k:
        return '结果趋势'
    if '异常' in s or 'anomal' in k or 'outlier' in k:
        return '异常点'
    if '原因' in s or 'cause' in k or 'hypothes' in k:
        return '可能原因'
    if '复核' in s or 'review' in k or 'check' in k:
        return '复核步骤'
    if '后续' in s or '建议' in s or 'next' in k or 'follow' in k or 'suggest' in k:
        return '后续实验建议'
    return None


def _to_items(v):
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, str):
                if x.strip():
                    out.append(x.strip())
            elif x is None:
                continue
            else:
                out.append(json.dumps(x, ensure_ascii=False))
        return out
    return [json.dumps(v, ensure_ascii=False)]


def _check_source_ref(ref, labels, extra_bases):
    if isinstance(ref, dict):
        f = str(ref.get('file') or ref.get('source') or ref.get('path') or '')
    else:
        f = str(ref)
    base = Path(f.replace('\\', '/')).name
    labset = set(labels)
    found = (f in labset) or (base in labset)
    if not found:
        for b in extra_bases:
            try:
                if b and (Path(b) / f).is_file():
                    found = True
                    break
            except OSError:
                continue
    return {'file': f, 'exists_in_inventory': bool(found)}


def merge_supplement(result, supplement_path, inventory):
    sp = Path(supplement_path)
    if not sp.is_file():
        return result, None
    try:
        data = json.loads(sp.read_text('utf-8-sig'))
    except Exception as exc:
        result.setdefault('warnings', []).append('supplement unreadable: %s' % str(exc)[:120])
        return result, None
    if not isinstance(data, dict):
        data = {'notes': data}
    labels = [e.get('file') for e in inventory if e.get('file')]
    applied = []
    sec_in = data.get('five_sections') or data.get('sections')
    if isinstance(sec_in, dict):
        for k, v in sec_in.items():
            target = _zh_section_for(k)
            if not target:
                continue
            items = _to_items(v)
            if items:
                result['five_sections'][target] = items + list(result['five_sections'].get(target) or [])
                applied.append('five_sections/%s' % target)
    key_alias = {'possible_causes': 'cause_candidates', 'follow_up_experiments': 'next_experiments',
                 'change_records': 'change_log', 'sources': 'evidence', 'result_trends': 'result_trends',
                 'result_anomalies': 'result_anomalies'}
    known = ('trends', 'anomalies', 'cause_candidates', 'review_steps', 'next_experiments', 'experiment_plan',
             'basis_and_risks', 'clusters', 'group_summaries', 'data_quality', 'result_trends', 'result_anomalies',
             'cause_narrative')
    for k, v in data.items():
        if not isinstance(k, str) or k in ('five_sections', 'sections', 'claims', 'notes', 'agent_summary', 'status',
                                            'uncertainties', 'confirmation_items', 'status_reason', 'status_reasons'):
            continue
        k2 = key_alias.get(k, k)
        if k2 in known and v not in (None, '', [], {}):
            result[k2] = v
            applied.append(k2)
        elif k == 'evidence' and isinstance(v, list):
            existing = list(result.get('evidence') or [])
            for item in v:
                if isinstance(item, dict):
                    item = dict(item)
                    item.setdefault('kind', 'agent_evidence')
                    item.setdefault('source', sp.name)
                    item.setdefault('agent_authored', True)
                    existing.append(item)
                elif isinstance(item, str):
                    existing.append({'kind': 'agent_evidence', 'source': sp.name, 'row': None, 'metric': None, 'excerpt': item, 'agent_authored': True})
            result['evidence'] = existing
            applied.append('evidence')
        elif k2 in result and k2 in known:
            result[k2] = v
            applied.append(k2)
        elif k not in result:
            result[k] = v
            applied.append(k)
    order = {'complete': 0, 'partial': 1, 'insufficient_data': 2}
    want = data.get('status')
    if isinstance(want, str) and want in order:
        cur = result.get('status')
        if cur not in order or order[want] > order[cur]:
            result['status'] = want
            extra_reason = '; '.join(_to_items(data.get('status_reason') or data.get('status_reasons') or 'agent notes set a stricter status'))
            result.setdefault('status_reasons', []).append('agent_notes: ' + extra_reason[:200])
            applied.append('status')
    for key, prefix in (('uncertainties', 'UN'), ('confirmation_items', 'CF')):
        extra = data.get(key)
        if isinstance(extra, (str, dict)):
            extra = [extra]
        if not isinstance(extra, list):
            continue
        existing = list(result.get(key) or [])
        have = set(json.dumps(x, ensure_ascii=False, sort_keys=True) for x in existing)
        for item in extra:
            if key == 'confirmation_items' and isinstance(item, str):
                item = {'item': item, 'why': 'agent-authored confirmation item', 'owner': 'domain expert', 'priority': 'medium', 'blocking': False}
            elif key == 'uncertainties' and isinstance(item, str):
                item = {'topic': 'agent_note', 'level': 'medium', 'detail': item}
            if not isinstance(item, dict):
                continue
            sig = json.dumps(item, ensure_ascii=False, sort_keys=True)
            if sig in have:
                continue
            item = dict(item)
            item['agent_authored'] = True
            if key == 'confirmation_items' and not item.get('id'):
                item['id'] = '%s-A%02d' % (prefix, len(existing) + 1)
            if key == 'uncertainties' and not item.get('topic'):
                item['topic'] = 'agent_note'
            existing.append(item)
            have.add(sig)
            applied.append(key)
        result[key] = existing
    checked_claims = []
    claims = data.get('claims')
    if isinstance(claims, list):
        bases = ['/input', '/app/work/extracted', '/app/work']
        ev_list = list(result.get('evidence') or [])
        base_idx = len(ev_list)
        for i, cl in enumerate(claims, 1):
            if isinstance(cl, str):
                cl = {'claim': cl, 'sources': []}
            if not isinstance(cl, dict):
                continue
            refs = cl.get('sources')
            if refs is None:
                refs = cl.get('evidence')
            if refs is None:
                refs = cl.get('source') or []
            if isinstance(refs, (str, dict)):
                refs = [refs]
            checked = [_check_source_ref(ref, labels, bases) for ref in refs]
            rec = {'id': cl.get('id') or 'CLM-%02d' % i, 'claim': cl.get('claim') or cl.get('statement') or '',
                   'sources': checked, 'agent_authored': True, 'status': 'needs_review',
                   'all_sources_found': bool(checked) and all(c['exists_in_inventory'] for c in checked)}
            checked_claims.append(rec)
            ev_list.append({'id': 'EV-A%04d' % (base_idx + i), 'kind': 'agent_claim', 'source': sp.name, 'row': None, 'metric': None,
                            'agent_authored': True, 'excerpt': '%s | sources: %s' % (str(rec['claim'])[:220], ', '.join(c['file'] for c in checked) or 'none')})
        result['evidence'] = ev_list
        result['agent_claims'] = checked_claims
        if isinstance(result.get('evidence_summary'), dict):
            result['evidence_summary'] = {'n_evidence': len(ev_list), 'by_kind': _kind_counts(ev_list)}
        applied.append('claims')
    result['agent_synthesis'] = dict(result.get('agent_synthesis') or {})
    result['agent_synthesis'].update({'source': sp.name, 'provided': True, 'keys': sorted(str(k) for k in data.keys()),
                                      'applied': sorted(set(applied)),
                                      'status_rule': 'agent fields override auto fields; status can only be stricter; claims are agent-authored and not re-verified by rules',
                                      'content': data})
    if data.get('notes') is not None:
        result['agent_synthesis']['notes'] = _to_items(data.get('notes'))
    result['change_log'].append({'step': 'supplement', 'detail': 'merged %s: keys=%s; applied=%s' % (
        sp.name, ','.join(sorted(str(k) for k in data.keys()))[:160], ','.join(sorted(set(applied)))[:220] or 'none')})
    return result, data


def _kind_counts(ev_list):
    out = {}
    for e in ev_list:
        k = e.get('kind') or 'unknown'
        out[k] = out.get(k, 0) + 1
    return out


def build_contract_echo(result, case_info):
    raw = [str(x) for x in (case_info.get('contract_fields') or [])]
    echo = {'present': case_info.get('contract_raw') is not None,
            'source': case_info.get('contract_source') or 'case.json:output_contract',
            'required_fields': list(raw), 'fields_present': {}, 'missing_fields': [],
            'filled_fields': {}, 'notes': []}
    index = {}
    for k in result:
        index.setdefault(_norm_key(k), k)
    for name in raw:
        if name in result:
            echo['fields_present'][name] = name
            continue
        nn = _norm_key(name)
        if nn in index:
            src = index[nn]
            result[name] = result[src]
            echo['fields_present'][name] = src
            continue
        target = _map_contract_name(name)
        if target and target in result:
            result[name] = result[target]
            echo['fields_present'][name] = target
            continue
        fa = result.get('factor_analysis') or {}
        ann = result.get('annotation_links') or {}
        result[name] = {'note': 'auto-filled from the derived five-section analysis; contract field name had no exact or alias match',
                        'summary': result.get('summary', {}), 'five_sections': result.get('five_sections', {}),
                        'result_trends': (result.get('result_trends') or [])[:12],
                        'result_anomalies': (result.get('result_anomalies') or [])[:12],
                        'cause_candidates': [{'id': c.get('id'), 'rule': c.get('rule'), 'statement': c.get('statement'), 'evidence_strength': c.get('evidence_strength')} for c in (result.get('cause_candidates') or [])[:8] if isinstance(c, dict)],
                        'factor_highlights': [{'id': r.get('id'), 'dimension': r.get('dimension'), 'levels': r.get('levels'), 'verdict': r.get('verdict'), 'median_diff': r.get('median_diff'), 'n_blocks': r.get('n_blocks')} for r in (fa.get('comparisons_notable') or [])[:8] if isinstance(r, dict)],
                        'annotation_linked_series': ann.get('n_linked', 0),
                        'evidence_ids': [e.get('id') for e in (result.get('evidence') or [])[:25]]}
        echo['fields_present'][name] = 'five_sections(summary+evidence fallback)'
        echo['filled_fields'][name] = 'generic_fallback'
        echo['notes'].append('field %r had no exact/alias match; filled from five_sections, check semantics against task.md' % name)
    if not raw:
        echo['notes'].append('no output_contract field list found in case.json; standard fields and five_sections included')
    result['output_contract'] = echo
    return result


def add_aliases(result):
    if 'possible_causes' not in result and 'cause_candidates' in result:
        result['possible_causes'] = result['cause_candidates']
    if 'follow_up_experiments' not in result and 'next_experiments' in result:
        result['follow_up_experiments'] = result['next_experiments']
    if 'change_records' not in result and 'change_log' in result:
        result['change_records'] = result['change_log']
    if 'sources' not in result and 'evidence' in result:
        result['sources'] = result['evidence']
    if 'factor_comparison' not in result and 'factor_analysis' in result:
        result['factor_comparison'] = result['factor_analysis']
    if 'factor_comparisons' not in result and 'factor_analysis' in result:
        result['factor_comparisons'] = (result['factor_analysis'] or {}).get('comparisons') or []
    if 'annotation' not in result and 'annotation_links' in result:
        result['annotation'] = result['annotation_links']
    return result


def finalize_result(result, case_info, supplement_path):
    doc_ev = result.get('document_evidence') or []
    ev, ev_maps = build_evidence(result, doc_ev)
    result['evidence'] = ev
    result['evidence_summary'] = {'n_evidence': len(ev), 'by_kind': _kind_counts(ev)}
    build_five_sections(result, ev_maps)
    if supplement_path is not None:
        result, _ = merge_supplement(result, supplement_path, result.get('materials_inventory') or [])
    result = build_contract_echo(result, case_info)
    result = add_aliases(result)
    oc = result.get('output_contract') or {}
    fp = oc.get('fields_present') or {}
    n_alias = len([v for v in fp.values() if v != 'five_sections(summary+evidence fallback)'])
    result['change_log'].append({'step': 'contract', 'detail': 'output_contract present=%s required=%d exact_or_alias=%d generic_fallback=%d missing=%d' % (
        bool(oc.get('present')), len(oc.get('required_fields') or []), n_alias, len(oc.get('filled_fields') or {}), len(oc.get('missing_fields') or []))})
    return result


def _sanitize_options(opts):
    clean = {}
    for k, v in (opts or {}).items():
        if k not in engine.DEFAULTS:
            continue
        dv = engine.DEFAULTS[k]
        if isinstance(dv, bool):
            clean[k] = bool(v)
        elif isinstance(dv, (int, float)):
            try:
                f = float(v)
                if math.isfinite(f):
                    clean[k] = int(f) if isinstance(dv, int) else f
            except Exception:
                pass
        elif isinstance(dv, list):
            if isinstance(v, list):
                clean[k] = v
        elif dv is None:
            if v is not None:
                clean[k] = v
        else:
            clean[k] = v
    return clean


def _apply_honesty(result, inventory, input_errors, load_errors, fatal):
    order = {'complete': 0, 'partial': 1, 'insufficient_data': 2}
    reasons = result.setdefault('status_reasons', [])

    def down(to, reason):
        cur = result.get('status') or 'complete'
        if order.get(to, 1) > order.get(cur, 0):
            result['status'] = to
        if reason and reason not in reasons:
            reasons.append(reason)

    if fatal:
        down('partial', 'internal analysis error: ' + str(fatal)[:160])
    errs = list(input_errors or []) + list(load_errors or [])
    if errs:
        down('partial', 'input/material problem: ' + '; '.join('%s: %s' % (e.get('file'), str(e.get('error'))[:100]) for e in errs[:3]))
    unparsed = [str(e.get('file')) for e in inventory if e.get('status') in ('unparsed', 'error')]
    if unparsed:
        down('partial', 'materials not fully parsed: ' + ', '.join(unparsed[:6]))
        lim = '未解析或解析不完整的材料: ' + ', '.join(unparsed[:8]) + '；其内容未进入统计，相关结论仅基于已解析的表格与文本。'
        lims = list(result.get('limitations') or [])
        if lim not in lims:
            result['limitations'] = [lim] + lims
    pdf_texts = [str(e.get('file')) for e in inventory if e.get('kind') == 'pdf' and e.get('status') == 'text_only']
    if pdf_texts:
        lim = 'PDF 仅提取文本用于证据摘录（未结构化）: ' + ', '.join(pdf_texts[:6]) + '；若其中含关键数值表，请按 conversion_hints 转为 CSV 后重跑。'
        lims = list(result.get('limitations') or [])
        if lim not in lims:
            result['limitations'].append(lim)
    if not ((result.get('summary') or {}).get('n_points_analysed') or 0):
        down('insufficient_data', 'no numeric readings were parsed from the discovered materials')


def _skeleton_result(ctx, opts, reason):
    try:
        return engine.interpret([], [], ctx, opts)
    except Exception:
        return {
            'schema': 'experiment-anomalies/result/v1', 'case_id': ctx.get('case_id'), 'status': 'insufficient_data',
            'status_reasons': [reason], 'skill': {'name': 'experiment-anomalies'},
            'summary': {'n_tables': 0, 'n_rows': 0, 'n_metrics': 0, 'n_series_total': 0, 'n_series_analysed': 0,
                        'n_tab_groups': 0, 'n_points_analysed': 0, 'n_gaps': 0, 'n_gap_reasons': {}, 'n_quality_flags': 0,
                        'n_saturated_points': 0, 'n_anomalies': 0, 'anomalies_by_kind': {}, 'anomalies_by_severity': {},
                        'anomalies_by_attribution': {}, 'n_clusters': 0, 'n_shared_timepoints': 0, 'n_cause_candidates': 0,
                        'top_cause': None, 'n_review_steps': 0, 'n_next_experiments': 0, 'control_present': False,
                        'n_series_short': 0, 'trend_counts': {}},
            'data_inventory': [], 'data_quality': {'gaps': [], 'flags': [], 'n_gaps': 0, 'n_flags': 0, 'gap_reasons': {}},
            'trends': [], 'anomalies': [], 'clusters': [], 'shared_timepoints': [], 'cause_candidates': [],
            'review_steps': [], 'next_experiments': [], 'experiment_plan': {}, 'basis_and_risks': {},
            'confirmation_items': [], 'uncertainties': [], 'limitations': [reason], 'change_log': []}


def run_auto(case_path=None, outdir=None, workdir=None, extra_dirs=None, supplement=None, max_bytes=None, max_report_bytes=None):
    outdir = Path(outdir or DEFAULT_OUTDIR)
    workdir = Path(workdir or DEFAULT_WORKDIR)
    outdir.mkdir(parents=True, exist_ok=True)
    try:
        workdir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    input_errors, fatal = [], None
    resolved_case = Path(case_path) if case_path else find_default_case(workdir)
    if case_path and (resolved_case is None or not resolved_case.is_file()):
        input_errors.append({'file': resolved_case.name if resolved_case is not None else 'case.json', 'error': 'case file not found'})
    elif resolved_case is None:
        input_errors.append({'file': 'case.json', 'error': 'no case.json found (looked for /input/case.json; pass --case or place the file)'})
    case_raw, case_info = None, None
    if resolved_case is not None and resolved_case.is_file():
        try:
            case_raw, _b = A.load_case(resolved_case)
            case_info = S.extract_case_info(case_raw, resolved_case)
        except Exception as exc:
            input_errors.append({'file': resolved_case.name, 'error': 'case.json parse error: %s' % str(exc)[:200]})
    if not case_info:
        case_info = {'case_id': (resolved_case.stem if resolved_case is not None else 'unknown-case'), 'title': None,
                     'task_texts': [], 'task_text': '', 'referenced': [], 'contract_raw': None, 'contract_source': None,
                     'contract_fields': [], 'options_raw': None}
    task_md_name, task_md = read_task_md(workdir)
    task_text = case_info.get('task_text') or ''
    if len(task_text) < 40 and task_md:
        task_text = task_md[:24000]
    ctx = {'case_id': case_info['case_id'], 'title': case_info.get('title'),
           'case_file': resolved_case.name if resolved_case is not None else None, 'task_text': task_text[:2000]}
    opts = _sanitize_options(parse_options(case_raw))
    inventory, text_sources, load_errors, doc_ev, conversion_hints = [], [], [], [], []
    tables, loaded_sources, tuned_opts = [], [], dict(opts)
    try:
        extra = list(extra_dirs or [])
        for sub in ('extracted', 'materials', 'sources', 'data', ''):
            extra.append(str(workdir / sub) if sub else str(workdir))
        files = S.discover_files(case_info, resolved_case, extra_dirs=extra, exclude_dirs=[outdir, Path('/app/output')])
        inventory, text_sources, all_tables, load_errors = collect_materials(files, workdir)

        def _has_metric_tables(tabs):
            for _t in tabs:
                try:
                    if (_t.get('rows') or []) and T.detect_roles(_t.get('columns') or [], _t['rows']).get('metrics'):
                        return True
                except Exception:
                    continue
            return False

        want_inline = False
        if isinstance(case_raw, (dict, list)) and resolved_case is not None:
            if not _has_metric_tables(all_tables):
                want_inline = True
            elif isinstance(case_raw, dict):
                inl_keys = set(str(k).lower() for k in case_raw.keys())
                if inl_keys & {'records', 'measurements', 'observations', 'values', 'results', 'scores', 'metrics', 'traces', 'rows', 'data', 'curves', 'series'}:
                    want_inline = True
        if want_inline:
            inline_tabs, inline_notes = S.deep_json_tables(case_raw, resolved_case.name, max_tables=80)
            if inline_tabs:
                all_tables.extend(inline_tabs)
                _nrows = sum(len(t.get('rows') or []) for t in inline_tabs)
                inventory.append({'file': resolved_case.name, 'kind': 'json', 'bytes': resolved_case.stat().st_size,
                                  'status': 'parsed', 'tables': len(inline_tabs), 'rows': _nrows, 'text_chars': 0,
                                  'text_method': 'inline_json',
                                  'notes': list(inline_notes or [])[:4] + ['inline data extracted from case file']})
        conversion_hints = build_conversion_hints(inventory)
        doc_ev = build_document_evidence(text_sources, case_info, task_md)
        tables, roles_list, tuned_opts, _est = prepare_tables(all_tables, opts)
        loaded_sources = sorted(set(str(t.get('source')) for t in tables if t.get('source')))
        result = engine.interpret(tables, roles_list, ctx, tuned_opts)
    except Exception as exc:
        fatal = '%s: %s' % (type(exc).__name__, str(exc)[:220])
        result = _skeleton_result(ctx, opts, 'internal analysis error: ' + fatal)
    if fatal:
        result.setdefault('status_reasons', []).append('internal analysis error: ' + fatal)
        if result.get('status') == 'complete':
            result['status'] = 'partial'
    result['options_used'] = dict(engine.merged_options(tuned_opts))
    result['skill'] = {'name': 'experiment-anomalies', 'version': VERSION, 'entry': 'scripts/analyze.py auto'}
    result['schema'] = result.get('schema') or 'experiment-anomalies/result/v1'
    result['case_id'] = result.get('case_id') or case_info.get('case_id') or 'unknown-case'
    result['case_file'] = resolved_case.name if resolved_case is not None else None
    result['input_files_loaded'] = loaded_sources
    result['input_errors'] = list(input_errors) + list(load_errors) + ([{'file': 'analysis', 'error': fatal}] if fatal else [])
    case_text = case_info.get('task_text') or ''
    result['task_context'] = {
        'case_file': result['case_file'], 'title': case_info.get('title'),
        'task_md_file': task_md_name, 'task_md_chars': len(task_md or ''),
        'task_text': task_text[:12000], 'task_text_chars': len(task_text or ''),
        'task_text_source': ('case.json text fields' if len(case_text) >= 40 else ('task.md' if task_md else ('case.json (short)' if case_text else 'not provided'))),
        'task_md_excerpt': (task_md or '')[:2000],
        'referenced_files': list(case_info.get('referenced') or []),
        'declared_contract_source': case_info.get('contract_source'),
        'declared_contract_fields': list(case_info.get('contract_fields') or []),
        'materials_inventory_files': [e.get('file') for e in inventory],
    }
    result['materials_inventory'] = inventory
    result['text_sources_summary'] = [{'file': ts['file'], 'kind': ts['kind'], 'chars': len(ts['text']), 'method': ts.get('method')} for ts in text_sources]
    result['document_evidence'] = doc_ev
    result['conversion_hints'] = conversion_hints
    result['runtime'] = {'python': sys.version.split()[0],
                         'dependencies': 'stdlib only (optional pandas/scipy/pypdf/fitz used only if already installed, never required)',
                         'deterministic': True}
    result['change_log'] = list(result.get('change_log') or [])
    result['change_log'].append({'step': 'entry', 'detail': 'analyze.py auto; case_file=%s; case_id=%s; task_text_chars=%d; materials=%d' % (
        result['case_file'], result['case_id'], len(task_text or ''), len(inventory))})
    result['change_log'].append({'step': 'materials', 'detail': 'materials=%d; parsed=%d; text_only=%d; unparsed_or_error=%d; tables_with_rows=%d; kinds=%s' % (
        len(inventory), sum(1 for e in inventory if e.get('status') == 'parsed'), sum(1 for e in inventory if e.get('status') == 'text_only'),
        sum(1 for e in inventory if e.get('status') in ('unparsed', 'error')), len(tables),
        ','.join(sorted(set(str(e.get('kind')) for e in inventory))) or 'none')})
    _apply_honesty(result, inventory, input_errors, load_errors, fatal)
    sup = Path(supplement) if supplement else None
    if sup is None:
        for cand in (workdir / 'agent_notes.json', workdir / 'supplement.json'):
            try:
                if cand.is_file():
                    sup = cand
                    break
            except OSError:
                continue
    result = finalize_result(result, case_info, sup)
    if B is not None:
        try:
            result = B.apply_output_budget(result, max_bytes=max_bytes, max_report_bytes=max_report_bytes)
        except Exception as exc:
            result.setdefault('warnings', []).append('output budget pass failed: %s' % str(exc)[:140])
    ob = result.get('output_budget') or {}
    result['change_log'].append({'step': 'budget', 'detail': 'result.json bytes=%s budget=%s truncated=%s omitted=%s' % (
        B.finalize_budget(result) if B is not None else '-', ob.get('result_budget_bytes'),
        ob.get('truncated'), ','.join(sorted(ob.get('omitted') or {}))[:140] or 'none')})
    result['change_log'].append({'step': 'write', 'detail': 'wrote result.json, report.md, evidence.json; top-level keys=%d; status=%s' % (len(result), result.get('status'))})
    try:
        A.write_json(outdir / 'result.json', result)
    except Exception as exc:
        (outdir / 'result.json').write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8', newline='\n')
        result.setdefault('warnings', []).append('indented write failed, compact JSON written: %s' % str(exc)[:120])
    try:
        if B is not None:
            ev_payload = B.evidence_payload(result)
        else:
            ev_payload = {'case_id': result['case_id'], 'n_evidence': len(result.get('evidence') or []),
                          'evidence': result.get('evidence') or []}
        (outdir / 'evidence.json').write_text(json.dumps(ev_payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    except Exception:
        pass
    try:
        report = render_full_report(result)
    except Exception as exc:
        report = '# experiment-anomalies report (fallback)\n\n- case_id: %s\n- status: %s\n- report render error: %s\n' % (result.get('case_id'), result.get('status'), str(exc)[:160])
    if B is not None:
        try:
            report = B.cap_report(report, max_report_bytes)
        except Exception:
            pass
    (outdir / 'report.md').write_text(report, encoding='utf-8', newline='\n')
    return result


def check_result(result_path, case_path=None, extra_dirs=None):
    """verify_result (internal consistency + row re-read) plus five-section/contract/honesty checks."""
    result_path = Path(result_path)
    if not result_path.is_file():
        return {'ok': False, 'checks': [{'name': 'result_file_exists', 'ok': False, 'detail': str(result_path)}],
                'errors': ['result_file_exists: %s' % result_path], 'warnings': [], 'stats': {}}
    ver = A.verify_result(result_path, case_path, extra_dirs)
    checks = list(ver.get('checks') or [])
    errors = list(ver.get('errors') or [])
    warnings = list(ver.get('warnings') or [])
    try:
        r = json.loads(result_path.read_text('utf-8-sig'))
    except Exception:
        return ver
    if not isinstance(r, dict):
        return ver

    def chk(name, ok, detail=''):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        if not ok:
            errors.append('%s: %s' % (name, detail))

    oc = r.get('output_contract') or {}
    req = oc.get('required_fields') or []
    if req:
        missing = [f for f in req if f not in r]
        chk('output_contract_fields_present', not missing and not (oc.get('missing_fields') or []),
            'missing=%s echo_missing=%s' % (missing[:8], oc.get('missing_fields')))
        fp = oc.get('fields_present') or {}
        chk('output_contract_echo_present', isinstance(fp, dict) and all(f in fp for f in req),
            'mapped=%d/%d' % (len([f for f in req if f in fp]) if isinstance(fp, dict) else 0, len(req)))
    else:
        checks.append({'name': 'output_contract_fields_present', 'ok': True, 'detail': 'no contract field list declared in case.json'})
    fs = r.get('five_sections') or {}
    bad_sec = [k for k in FIVE_SECTIONS if not (isinstance(fs, dict) and isinstance(fs.get(k), list) and len(fs[k]) >= 1 and all(isinstance(x, str) and x.strip() for x in fs[k]))]
    chk('five_sections_present', not bad_sec, 'missing_or_empty=%s' % bad_sec)
    chk('result_trends_present', isinstance(r.get('result_trends'), list) and len(r.get('result_trends')) >= 1, 'n=%s' % len(r.get('result_trends') or []))
    chk('result_anomalies_present', isinstance(r.get('result_anomalies'), list) and len(r.get('result_anomalies')) >= 1, 'n=%s' % len(r.get('result_anomalies') or []))
    npts = (r.get('summary') or {}).get('n_points_analysed') or 0
    ev = r.get('evidence')
    chk('evidence_index_present', isinstance(ev, list) and (len(ev) >= 1 or npts == 0), 'n=%s' % (len(ev) if isinstance(ev, list) else None))
    mi = r.get('materials_inventory')
    chk('materials_inventory_present', isinstance(mi, list), 'n=%s' % (len(mi) if isinstance(mi, list) else 'None'))
    stats_note = {}
    ob = r.get('output_budget')
    if isinstance(ob, dict):
        lim = ob.get('result_budget_bytes') or 0
        try:
            actual = result_path.stat().st_size
        except OSError:
            actual = 0
        chk('output_within_budget', (not lim) or actual <= lim,
            'bytes=%s budget=%s truncated=%s omitted=%d' % (actual, lim, ob.get('truncated'), len(ob.get('omitted') or {})))
        stats_note = {'truncated': bool(ob.get('truncated')), 'omitted_keys': sorted((ob.get('omitted') or {}).keys())}
    else:
        checks.append({'name': 'output_within_budget', 'ok': True, 'detail': 'output_budget not recorded (older result)'})
    txt = json.dumps(r, ensure_ascii=False).lower()
    bad_ph = [w for w in ('analysis in progress', 'placeholder text', 'lorem ipsum', 'todo: fill', 'fixme') if w in txt]
    chk('no_placeholder_markers', not bad_ph, 'found=%s' % bad_ph)
    if npts == 0:
        chk('honest_empty_status', r.get('status') in ('partial', 'insufficient_data'), 'status=%r' % (r.get('status'),))
    unparsed = [m.get('file') for m in (mi or []) if isinstance(m, dict) and m.get('status') in ('unparsed', 'error')]
    if unparsed:
        disclosed = bool(r.get('conversion_hints')) or any(
            any(str(u) in str(x) for x in (r.get('limitations') or []) + (r.get('uncertainties') or [])) for u in unparsed[:5])
        checks.append({'name': 'unparsed_materials_disclosed', 'ok': bool(disclosed), 'detail': 'unparsed=%s' % unparsed[:5]})
        if not disclosed:
            warnings.append('unparsed materials are not mentioned in conversion_hints/limitations/uncertainties')
    for claim in r.get('agent_claims') or []:
        if not isinstance(claim, dict):
            continue
        for sref in claim.get('sources') or []:
            if isinstance(sref, dict) and not sref.get('exists_in_inventory'):
                warnings.append('agent claim %s cites a source not found in the materials inventory: %s' % (claim.get('id'), str(sref.get('file'))[:80]))
    stats = dict(ver.get('stats') or {})
    stats.update({'n_checks': len(checks), 'n_failed_checks': sum(1 for c in checks if not c['ok']),
                  'n_trends': len(r.get('trends') or []), 'n_anomalies': len(r.get('anomalies') or []),
                  'n_causes': len(r.get('cause_candidates') or []), 'n_review_steps': len(r.get('review_steps') or []),
                  'n_next_experiments': len(r.get('next_experiments') or []), 'n_evidence': len(r.get('evidence') or []),
                  'n_materials': len(r.get('materials_inventory') or []), 'status': r.get('status'),
                  'contract_missing': oc.get('missing_fields', [])})
    stats.update(stats_note)
    return {'ok': not errors, 'checks': checks, 'errors': errors, 'warnings': warnings, 'stats': stats}


def render_full_report(result):
    try:
        base = A.render_report(result)
    except Exception as exc:
        base = '# 实验结果解读与异常排查报告\n\n(core report render unavailable: %s)\n' % str(exc)[:160]
    out = [base.rstrip(), '']
    inv = result.get('materials_inventory') or []
    out.append('## 10. 输入材料与解析状态')
    if inv:
        out.append('')
        out.append('| 文件 | 类型 | 字节 | 状态 | 表数 | 行数 | 文本字符 | 备注 |')
        out.append('|---|---|---|---|---|---|---|---|')
        for e in inv[:80]:
            note = '; '.join(str(x) for x in (e.get('notes') or [])[:2]) + (('; ' + str(e.get('error'))) if e.get('error') else '')
            note = note.replace('|', '/')[:180]
            out.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (
                str(e.get('file')).replace('|', '/'), e.get('kind'), e.get('bytes'), e.get('status'),
                e.get('tables'), e.get('rows'), e.get('text_chars'), note))
        if len(inv) > 80:
            out.append('')
            out.append('（其余 %d 个材料见 result.json 的 materials_inventory）' % (len(inv) - 80))
    else:
        out.append('')
        out.append('（未发现输入材料）')
    out.append('')
    if result.get('conversion_hints'):
        out.append('### 未解析材料的转换建议')
        for h in result['conversion_hints'][:30]:
            out.append('- `%s`：%s → %s（输出到 %s）' % (h.get('file'), h.get('issue'), h.get('action'), h.get('target')))
        out.append('')
    doc_ev = result.get('document_evidence') or []
    if doc_ev:
        out.append('## 11. 文档/文本证据摘录')
        for d in doc_ev[:26]:
            out.append('- [%s] `%s` L%s：%s' % (d.get('id'), d.get('source'), d.get('line'), str(d.get('excerpt')).replace('\n', ' ')[:200]))
        out.append('')
    out.append('## 12. 五段结论')
    fs = result.get('five_sections') or {}
    for zh in FIVE_SECTIONS:
        out.append('')
        out.append('### %s' % zh)
        for item in (fs.get(zh) or []):
            out.append('- %s' % item)
    if result.get('agent_synthesis'):
        out.append('')
        out.append('## 13. Agent 补充结论（agent_notes.json）')
        ag = result['agent_synthesis']
        out.append('- 来源: `%s`；键: %s；应用: %s' % (ag.get('source'), ', '.join(ag.get('keys') or []), ', '.join(ag.get('applied') or []) or 'none'))
        for n in (ag.get('notes') or [])[:40]:
            out.append('- %s' % n)
        if result.get('agent_claims'):
            out.append('')
            out.append('### Agent 结论的可核查引用（待人工复核）')
            for c in result['agent_claims']:
                out.append('- [%s] %s（来源: %s；全部可在材料清单中找到: %s）' % (
                    c.get('id'), str(c.get('claim'))[:300], ', '.join(str(s.get('file', '')) for s in (c.get('sources') or [])) or '未提供',
                    '是' if c.get('all_sources_found') else '否/未验证'))
    out.append('')
    out.append('## 14. 复现与校验')
    out.append('- 生成命令: `python3 -B /skills/weekly-skill/scripts/analyze.py auto`（默认读 `/input/case.json` 与 `/input` 下材料，写 `/app/output/result.json`）')
    out.append('- 校验命令: `python3 -B /skills/weekly-skill/scripts/analyze.py check /app/output/result.json /input/case.json`')
    out.append('- 本文件由脚本自动生成；证据编号见 `evidence.json` 与 `result.json` 的 `evidence`。')
    out.append('')
    out.append('## 15. 因子/设计对比摘要')
    fa = result.get('factor_analysis') or {}
    if not fa.get('n_comparisons'):
        out.append('- 未形成共享区组配对对比（原因：%s）。' % (str(fa.get('error'))[:160] if fa.get('error') else '无符合条件的多水平因子或共享区组'))
    else:
        out.append('- 因子 %s 个，对比 %s 组，可报告 %s 组；判定分布 %s。' % (
            fa.get('n_factors', 0), fa.get('n_comparisons', 0), fa.get('n_notable', 0),
            '、'.join('%s=%s' % (k, (fa.get('verdict_counts') or {})[k]) for k in sorted(fa.get('verdict_counts') or {})) or '无'))
        for rec in (fa.get('comparisons_notable') or [])[:12]:
            if not isinstance(rec, dict):
                continue
            lv = rec.get('levels') or []
            out.append('- %s 维度 %s：%s vs %s（指标 %s，%s 个区组，中位差 %s，p=%s，判定 %s）' % (
                rec.get('id'), rec.get('dimension'), lv[0] if lv else '?', lv[1] if len(lv) > 1 else '?',
                rec.get('metric'), rec.get('n_blocks'), _num(rec.get('median_diff')), _num(rec.get('sign_test_p')), rec.get('verdict')))
    ann = result.get('annotation_links') or {}
    if ann.get('n_metadata_tables'):
        out.append('- 元数据/注释表 %s 个（已从数值序列排除），关联 %s 条序列；明细见 annotation_links（含 caveat）。' % (
            ann.get('n_metadata_tables', 0), ann.get('n_linked', 0)))
    out.append('')
    return '\n'.join(out)


USAGE = '''experiment-anomalies analyze.py (v%s)

  python3 -B analyze.py
      auto mode with defaults: case=/input/case.json, outdir=/app/output, workdir=/app/work
  python3 -B analyze.py auto [--case CASE.json] [--outdir DIR] [--workdir DIR] [--extra-dir DIR ...] [--supplement FILE]
                             [--max-bytes N] [--max-report-bytes N]
  python3 -B analyze.py check [RESULT.json] [--case CASE.json] [--extra-dir DIR ...]

auto always writes result.json/report.md/evidence.json (honest skeleton on failure).
''' % VERSION


def _print_json(obj):
    """Print JSON without ever failing on a narrow console encoding.

    When stdout is captured/redirected, UTF-8 bytes are written directly so the JSON
    stays readable; on an interactive console the text is checked against the console
    encoding and falls back to ASCII escapes instead of raising UnicodeEncodeError.
    """
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    try:
        if not sys.stdout.isatty():
            buf = getattr(sys.stdout, 'buffer', None)
            if buf is not None:
                buf.write((text + '\n').encode('utf-8', errors='replace'))
                buf.flush()
                return
    except Exception:
        pass
    enc = getattr(sys.stdout, 'encoding', None) or 'utf-8'
    try:
        text.encode(enc)
    except (UnicodeEncodeError, LookupError):
        text = json.dumps(obj, ensure_ascii=True, indent=2)
    try:
        print(text)
    except UnicodeEncodeError:
        print(json.dumps(obj, ensure_ascii=True, indent=2))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = 'auto'
    if argv and argv[0] in ('auto', 'check', 'help', '--help', '-h'):
        cmd = argv.pop(0)
    if cmd in ('help', '--help', '-h') or (argv and argv[0] in ('-h', '--help')):
        print(USAGE)
        return 0
    if cmd == 'auto':
        ap = argparse.ArgumentParser(prog='analyze.py auto')
        ap.add_argument('--case', default=None)
        ap.add_argument('--outdir', default=DEFAULT_OUTDIR)
        ap.add_argument('--workdir', default=DEFAULT_WORKDIR)
        ap.add_argument('--extra-dir', action='append', default=[])
        ap.add_argument('--supplement', default=None)
        ap.add_argument('--max-bytes', dest='max_bytes', type=int, default=None,
                        help='result.json output budget in bytes (default 120000)')
        ap.add_argument('--max-report-bytes', dest='max_report_bytes', type=int, default=None,
                        help='report.md output budget in bytes (default 70000)')
        try:
            a = ap.parse_args(argv)
        except SystemExit as exc:
            return int(exc.code or 0)
        try:
            result = run_auto(case_path=a.case, outdir=a.outdir, workdir=a.workdir, extra_dirs=a.extra_dir,
                              supplement=a.supplement, max_bytes=a.max_bytes, max_report_bytes=a.max_report_bytes)
        except Exception as exc:
            _print_json({'ok': False, 'error': '%s: %s' % (type(exc).__name__, str(exc)[:200])})
            return 2
        summary = {'ok': True, 'mode': 'auto', 'case_id': result.get('case_id'), 'status': result.get('status'),
                   'result_path': str(Path(a.outdir) / 'result.json'), 'report_path': str(Path(a.outdir) / 'report.md'),
                   'n_tables': (result.get('summary') or {}).get('n_tables'), 'n_rows': (result.get('summary') or {}).get('n_rows'),
                   'n_series_analysed': (result.get('summary') or {}).get('n_series_analysed'),
                   'n_anomalies': len(result.get('anomalies') or []), 'n_causes': len(result.get('cause_candidates') or []),
                   'n_review_steps': len(result.get('review_steps') or []), 'n_materials': len(result.get('materials_inventory') or []),
                   'materials_unparsed': [e.get('file') for e in (result.get('materials_inventory') or []) if e.get('status') in ('unparsed', 'error')],
                   'contract_missing': (result.get('output_contract') or {}).get('missing_fields', []),
                   'n_factors': (result.get('summary') or {}).get('n_factors'),
                   'n_factor_comparisons': (result.get('summary') or {}).get('n_factor_comparisons'),
                   'n_factor_notable': (result.get('summary') or {}).get('n_factor_notable'),
                   'n_annotation_tables': (result.get('summary') or {}).get('n_annotation_tables'),
                   'n_metadata_linked': (result.get('summary') or {}).get('n_metadata_linked'),
                   'evidence_path': str(Path(a.outdir) / 'evidence.json'),
                   'five_sections': list((result.get('five_sections') or {}).keys())}
        ob = result.get('output_budget') or {}
        summary['output_budget'] = {'result_bytes': ob.get('result_bytes'), 'result_budget_bytes': ob.get('result_budget_bytes'),
                                    'truncated': bool(ob.get('truncated')), 'omitted': sorted((ob.get('omitted') or {}).keys())}
        try:
            summary['output_budget']['report_bytes'] = (Path(a.outdir) / 'report.md').stat().st_size
            summary['output_budget']['evidence_bytes'] = (Path(a.outdir) / 'evidence.json').stat().st_size
        except OSError:
            pass
        _print_json(summary)
        return 0
    if cmd == 'check':
        ap = argparse.ArgumentParser(prog='analyze.py check')
        ap.add_argument('result', nargs='?', default=str(Path(DEFAULT_OUTDIR) / 'result.json'))
        ap.add_argument('case', nargs='?', default=None)
        ap.add_argument('--case', dest='case_opt', default=None)
        ap.add_argument('--extra-dir', action='append', default=[])
        try:
            a = ap.parse_args(argv)
        except SystemExit as exc:
            return int(exc.code or 0)
        case_path = a.case_opt or a.case
        if case_path is None:
            cand = find_default_case(Path(DEFAULT_WORKDIR))
            case_path = str(cand) if cand is not None else None
        extra = list(a.extra_dir or [])
        for sub in ('/app/work', '/app/work/extracted'):
            try:
                if Path(sub).is_dir() and sub not in extra:
                    extra.append(sub)
            except OSError:
                continue
        res = check_result(a.result, case_path, extra)
        _print_json(res)
        return 0 if res.get('ok') else 1
    print(USAGE)
    return 2


if __name__ == '__main__':
    sys.exit(main())
