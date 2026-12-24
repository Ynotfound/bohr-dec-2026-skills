"""Dependency-free readers, column-role detection and unit normalization.

Standard library only (Python 3.10+). Deterministic: no network, no writes.
Used by anomaly_audit.py; every record keeps its source file, sheet and 1-based line.
"""
from __future__ import annotations

import csv
import json
import math
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

DATA_SUFFIXES = ('.csv', '.tsv', '.txt', '.json', '.xlsx')
MISSING_TOKENS = {'', 'na', 'n/a', 'nan', 'null', 'none', '--', '-', '?', 'missing', '缺', '缺失', '无'}
SENTINEL_VALUES = (-999.0, -9999.0, 9999.0, -99999.0)

_NUM = re.compile(r'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$')
_NUM_UNIT = re.compile(r'^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s+\-].*)?$')
_THOUSANDS = re.compile(r'^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$')


def parse_number(value):
    """Return (float, trailing_unit) or (None, None). Unicode minus is accepted."""
    if value is None or isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float)):
        f = float(value)
        return (f, None) if math.isfinite(f) else (None, None)
    s = str(value).strip().replace('\u2212', '-')
    if s.lower() in MISSING_TOKENS:
        return None, None
    if _NUM.match(s):
        f = float(s)
        return (f, None) if math.isfinite(f) else (None, None)
    if _THOUSANDS.match(s):
        return float(s.replace(',', '')), None
    m = _NUM_UNIT.match(s)
    if m:
        f = float(m.group(1))
        unit = (m.group(2) or '').strip() or None
        if unit and len(unit) > 16:
            return None, None
        return (f, unit) if math.isfinite(f) else (None, None)
    return None, None


def _norm_unit_text(text):
    s = str(text).strip().lower()
    s = s.replace('\u00b5', 'u').replace('\u03bc', 'u').replace('\u00a0', '').replace(' ', '')
    return s


_UNIT_ROWS = [
    ('strain', 'microstrain', 1.0, 0.0, ['microstrain', 'ustrain', 'ue', 'u\u03b5', '10^-6', 'micro-epsilon']),
    ('strain', 'millistrain', 1000.0, 0.0, ['millistrain', 'mstrain', 'm\u03b5']),
    ('strain', 'strain', 1e6, 0.0, ['strain', '\u03b5', 'epsilon', 'mm/mm', 'm/m']),
    ('strain', 'percent', 1e4, 0.0, ['%', 'pct', 'percent', '百分比']),
    ('length', 'mm', 1.0, 0.0, ['mm', 'millimeter', '毫米']),
    ('length', 'mm', 10.0, 0.0, ['cm', 'centimeter', '厘米']),
    ('length', 'mm', 1000.0, 0.0, ['m', 'meter', '米']),
    ('length', 'mm', 0.001, 0.0, ['um', 'micrometer', '微米']),
    ('length', 'mm', 1e-6, 0.0, ['nm', 'nanometer', '纳米']),
    ('temperature', 'degC', 1.0, 0.0, ['degc', 'c', 'celsius', '摄氏度']),
    ('temperature', 'degC', 1.0, -273.15, ['k', 'kelvin', '开尔文']),
    ('voltage', 'V', 1.0, 0.0, ['v', 'volt', '伏']),
    ('voltage', 'V', 1e-3, 0.0, ['mv']),
    ('voltage', 'V', 1e-6, 0.0, ['uv', 'microvolt']),
    ('time', 's', 1.0, 0.0, ['s', 'sec', 'second', '秒']),
    ('time', 's', 1e-3, 0.0, ['ms']),
    ('time', 's', 60.0, 0.0, ['min', 'minute', '分钟']),
    ('time', 's', 3600.0, 0.0, ['h', 'hr', 'hour', '小时']),
    ('angle', 'deg', 1.0, 0.0, ['deg', 'degree', '度']),
    ('angle', 'deg', 57.29577951308232, 0.0, ['rad', 'radian', '弧度']),
    ('pressure', 'Pa', 1.0, 0.0, ['pa']),
    ('pressure', 'Pa', 1e3, 0.0, ['kpa']),
    ('pressure', 'Pa', 1e6, 0.0, ['mpa']),
    ('pressure', 'Pa', 1e5, 0.0, ['bar']),
    ('pressure', 'Pa', 6894.757293168, 0.0, ['psi']),
    ('force', 'N', 1.0, 0.0, ['n', 'newton', '牛']),
    ('force', 'N', 1e3, 0.0, ['kn']),
    ('force', 'N', 1e-3, 0.0, ['mn']),
    ('force', 'N', 4.4482216152605, 0.0, ['lbf']),
]
UNIT_INFO = {}
for _q, _c, _f, _o, _names in _UNIT_ROWS:
    for _alias in _names:
        UNIT_INFO.setdefault(_norm_unit_text(_alias), (_q, _c, _f, _o, _alias))


def normalize_unit(text):
    """Map a unit string to {input, quantity, canonical, factor, offset} or None."""
    if text is None:
        return None
    key = _norm_unit_text(text)
    if key in UNIT_INFO:
        q, c, f, o, _a = UNIT_INFO[key]
        return {'input': str(text).strip(), 'quantity': q, 'canonical': c, 'factor': f, 'offset': o}
    return None


_STRAIN_HINTS = ('strain', 'epsilon', 'ue', 'microstrain', 'ε', '应变')
_PERCENT_KEYS = ('%', 'pct', 'percent', '百分比')


def resolve_unit(text, base=''):
    """Context-aware unit lookup: '%' on non-strain columns stays percent (factor 1.0, not strain percent)."""
    u = normalize_unit(text)
    if not u:
        return None
    key = _norm_unit_text(text)
    if key in _PERCENT_KEYS and u.get('quantity') == 'strain' and u.get('canonical') == 'percent':
        b = str(base or '').lower()
        if not any(h in b for h in _STRAIN_HINTS):
            return {'input': str(text).strip(), 'quantity': 'percent', 'canonical': 'percent', 'factor': 1.0, 'offset': 0.0}
    return u


_METRIC_HINTS = ('strain', 'force', 'load', 'temp', 'temperature', 'time', 'displacement', 'deflect',
                 'voltage', 'signal', 'value', 'length', 'angle', 'pressure', 'stress', 'stress',
                 'reading', 'measure', 'moment', 'score', 'accuracy', 'rmse', 'mae', 'metric',
                 '读数', '数值', '位移', '温度', '应力', '应变', '指标')
_BRACKET = re.compile(r'^(?P<base>.*?)\s*[\(\[]\s*(?P<unit>[^\)\]]+?)\s*[\)\]]\s*$')


def split_header(header):
    """Split 'strain (uE)' or 'load_kN' into (base_name, unit_info_or_None)."""
    h = str(header).strip()
    m = _BRACKET.match(h)
    if m and m.group('base').strip():
        u = resolve_unit(m.group('unit'), m.group('base'))
        if u:
            return m.group('base').strip(), u
    for sep in ('_', '/', ' ', '-'):
        if sep in h:
            base, tail = h.rsplit(sep, 1)
            u = resolve_unit(tail, base)
            if not u or not base.strip():
                continue
            key = _norm_unit_text(tail)
            if len(key) >= 2 or any(t in base.lower() for t in _METRIC_HINTS):
                return base.strip(), u
    return h, None


_ROLE_WORDS = {
    'time': {'time', 'timestamp', 't', 'x', 'cycle', 'step', 'epoch', 'iteration', 'iter', 'round',
             'split', 'fold', 'dose', 'concentration', 'conc', 'period', 'index', 'idx', 'date', 'day', 'week', 'month',
             'x_index', 'row_index', 'sample_index', 'point_index', '时间', '周期', '轮次', '步', '序号', '采样点', '时间点'},
    'sample': {'sample', 'specimen', 'sampleid', 'specimenid', 'object', 'subject', 'id', 'name', 'estimator', 'model',
               'method', 'algorithm', 'pipeline', 'approach', 'classifier', 'regressor', 'variant', 'implementation',
               'trace', 'curve', 'series', 'factor', 'level', 'category', '样本', '样品', '试件', '试样', '模型', '估计器', '方法', '曲线', '序列'},
    'batch': {'batch', 'lot', 'run', 'plate', 'batchid', 'lotid', '批次', '批'},
    'channel': {'channel', 'chan', 'ch', 'sensor', 'gauge', 'probe', 'station', 'well', 'position', 'site', 'electrode',
                'sensor_id', 'probe_id', 'detector', '通道', '测点', '传感器', '孔位', '位置'},
    'group': {'group', 'condition', 'treatment', 'arm', 'class', 'label', 'cohort', 'split_name', 'genotype',
              '组别', '分组', '处理', '条件', '类别', '类型', '实验组', '对照组'},
    'replicate': {'replicate', 'rep', 'repeat', 'trial', 'repetition', 'rep_id', '重复'},
    'unit': {'unit', 'units', '单位'},
    'flag': {'flag', 'status', 'quality', 'note', 'notes', 'remark', 'comment', '备注', '标记'},
}
_ROLE_ORDER = ('unit', 'flag', 'replicate', 'time', 'sample', 'batch', 'channel', 'group')


def _tokens(name):
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(name))
    out = set()
    for t in re.split(r'[^a-zA-Z0-9\u4e00-\u9fff]+', s.lower()):
        if t:
            out.add(t)
            out.add(t.replace('_', ''))
    out.add(re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', str(name).lower()))
    return out


def _role_of(header):
    h = str(header).strip()
    low = h.lower()
    toks = _tokens(h)
    for role in _ROLE_ORDER:
        words = _ROLE_WORDS[role]
        if toks & words:
            return role
        for w in words:
            if not w.isascii() and w in low:
                return role
    return None


def _exact_role_name(header, role):
    h = str(header).strip().lower()
    toks = _tokens(h)
    return role in toks or (role + 'id') in toks or (role + '_id') in h


def column_profile(rows, col, limit=200000):
    """Classify cells of one column: numeric / missing / sentinel / nonnumeric (+shape stats)."""
    numeric = missing = sentinel = nonnumeric = 0
    unit_counts = {}
    samples = []
    all_int = True
    mono_up = mono_down = True
    prev = None
    uniq = set()
    vals = 0
    for r in rows[:limit]:
        raw = r.get(col)
        if raw is None or (isinstance(raw, str) and raw.strip().lower() in MISSING_TOKENS):
            missing += 1
            continue
        val, unit = parse_number(raw)
        if val is None:
            nonnumeric += 1
            if len(samples) < 5:
                samples.append(str(raw)[:40])
            continue
        numeric += 1
        if unit:
            unit_counts[unit] = unit_counts.get(unit, 0) + 1
        if val in SENTINEL_VALUES:
            sentinel += 1
            continue
        vals += 1
        if all_int and not (abs(val) < 1e15 and val == int(val)):
            all_int = False
        if prev is not None:
            if val <= prev:
                mono_up = False
            if val >= prev:
                mono_down = False
        prev = val
        if len(uniq) < 513:
            uniq.add(val)
    total = numeric + missing + nonnumeric
    return {'numeric': numeric, 'missing': missing, 'sentinel': sentinel, 'nonnumeric': nonnumeric,
            'numeric_fraction': (numeric / total) if total else 0.0,
            'unit_counts': unit_counts, 'nonnumeric_samples': samples,
            'all_integer': bool(all_int and vals > 0), 'n_distinct': len(uniq),
            'monotonic_up': bool(vals >= 2 and mono_up), 'monotonic_down': bool(vals >= 2 and mono_down)}


_X_TIME = {'x', 'time', 't', 'index', 'idx', 'step', 'cycle', 'epoch', 'iteration', 'iter', 'round',
           'row_index', 'point_index', 'x_index', '时间', '周期', '轮次', '步', '序号'}
_AXIS_WORDS = {'x', 'disp', 'displacement', 'deflect', 'deflection', 'extension', 'stroke', 'position',
               'pos', 'coord', 'coordinate', 'distance', 'depth', 'wavelength', 'wavenumber', 'freq',
               'frequency', 'angle', 'dose', 'concentration', 'conc', 'voltage', 'potential', 'temp',
               'temperature', 'strain', '位移', '挠度', '应变', '浓度', '波长', '温度', '频率', '角度', '电压', '深度', '位置', '长度'}
_SAMPLE_RANKS = (
    ({'sample', 'specimen', 'subject', 'object', '样本', '样品', '试件', '试样'}, 0),
    ({'estimator', 'model', 'method', 'algorithm', 'pipeline', 'approach', 'classifier', 'regressor',
      'variant', 'implementation', '模型', '估计器', '方法'}, 1),
    ({'trace', 'curve', 'series', '曲线', '序列'}, 2),
    ({'id', 'name', 'sampleid', 'specimenid'}, 3),
)


def _stem(name):
    s = re.sub(r'[\s_\-\.]*\d+$', '', str(name).strip().lower()).strip(' _-.')
    return s or str(name).strip().lower()


def _is_axis_name(base, col):
    toks = _tokens(base) | _tokens(col)
    low = str(base).strip().lower()
    if any((not w.isascii()) and w in low for w in _AXIS_WORDS):
        return True
    if toks & _AXIS_WORDS:
        return True
    return bool(re.match(r'^(?:c|col|v|var|x|f|s)?\d+$', low)) or low in ('x', 'y')


def _sample_rank(col):
    toks = _tokens(col)
    low = str(col).strip().lower()
    for words, rank in _SAMPLE_RANKS:
        if toks & words or any((not w.isascii()) and w in low for w in words):
            return rank
    return 4


def detect_roles(columns, rows):
    """Assign column roles with data-aware checks (wide tables, trace columns, numeric dims)."""
    roles = {'time': None, 'sample': None, 'batch': None, 'channel': None, 'group': None,
             'replicate': None, 'unit': None, 'flag': None, 'other': []}
    cols = [c for c in columns if not c.startswith('_')]
    profs = {c: column_profile(rows, c) for c in cols}
    bases = {c: split_header(c) for c in cols}
    num_dom = {c: (profs[c]['numeric'] > 0 and profs[c]['numeric_fraction'] >= 0.6) for c in cols}
    stems = {}
    for c in cols:
        if num_dom[c]:
            st = _stem(bases[c][0])
            stems[st] = stems.get(st, 0) + 1
    role_map = {}
    for c in cols:
        role_map[c] = _role_of(c) or (_role_of(bases[c][0]) if bases[c][1] else None)
    # 1) dimension-named columns stay dimensions only when the data is ID/category-like
    for c in cols:
        r = role_map[c]
        if r not in ('sample', 'batch', 'channel', 'group', 'replicate', 'unit', 'flag') or not num_dom[c]:
            continue
        p = profs[c]
        shared = stems.get(_stem(bases[c][0]), 0) >= 2
        if r in ('sample', 'batch', 'channel', 'replicate'):
            keep = p['all_integer'] and not shared
        elif r == 'group':
            keep = p['all_integer'] and not shared and (p['n_distinct'] <= 12 or (p['n_distinct'] < 513 and p['n_distinct'] <= 0.2 * p['numeric']))
        else:
            keep = p['all_integer'] and not shared and p['n_distinct'] <= 8
        if not keep:
            role_map[c] = 'metric'
    # 2) time candidates: numeric time-like columns (strong axis names first), soft groups for text ones
    time_cands = []
    for i, c in enumerate(cols):
        if role_map[c] != 'time':
            continue
        p = profs[c]
        if p['numeric'] >= 2 and p['numeric_fraction'] >= 0.5:
            toks = _tokens(c) | _tokens(bases[c][0])
            strong = bool(toks & _X_TIME)
            low = str(c).strip().lower()
            weak = bool(re.match(r'^(row|rowid|row_id|dose|split|fold|period|date|day|week|month)$', low)) \
                or bool(re.match(r'^unnamed[:\s_]*0$', low))
            time_cands.append((0 if strong else 1, 1 if weak else 0, i, c))
        elif p['numeric_fraction'] < 0.5:
            role_map[c] = 'group_soft'
        else:
            role_map[c] = 'other'
    time_cands.sort()
    if time_cands:
        roles['time'] = time_cands[0][3]
        for _, _, _, c in time_cands[1:]:
            p = profs[c]
            role_map[c] = 'group_soft' if (p['all_integer'] and p['n_distinct'] <= 12) else 'metric'
    # 3) assign dimensions (sample prefers sample/specimen names over estimator/trace/id names)
    for c in cols:
        r = role_map[c]
        if r == 'group_soft':
            r = 'group'
        if r in ('sample', 'batch', 'channel', 'group', 'replicate', 'unit', 'flag'):
            cur = roles[r]
            if cur is None:
                roles[r] = c
            elif r == 'sample' and _sample_rank(c) < _sample_rank(cur):
                roles['other'].append(cur)
                roles[r] = c
            elif _exact_role_name(c, r) and not _exact_role_name(cur, r):
                roles['other'].append(cur)
                roles[r] = c
            else:
                roles['other'].append(c)
    # 4) no time-like column: a strictly monotonic axis-like/leading numeric column becomes shared x-axis
    metric_cols = [c for c in cols if role_map[c] in (None, 'metric') and num_dom[c]]
    if roles['time'] is None and len(metric_cols) >= 2:
        strict = [c for c in metric_cols
                  if profs[c]['numeric'] >= 3 and profs[c]['sentinel'] == 0
                  and (profs[c]['monotonic_up'] or profs[c]['monotonic_down'])]
        pick = None
        for c in strict:
            if _is_axis_name(bases[c][0], c):
                pick = c
                break
        has_dim = any(roles[r] is not None for r in ('sample', 'batch', 'channel', 'group', 'replicate'))
        if pick is None and not has_dim and strict and strict[0] == metric_cols[0] and cols.index(strict[0]) <= 1 and len(metric_cols) >= 3:
            pick = strict[0]
        if pick is not None:
            roles['time'] = pick
            metric_cols = [c for c in metric_cols if c != pick]
    metrics = []
    for c in metric_cols:
        base, unit_info = bases[c]
        prof = profs[c]
        hint = any(t in base.lower() for t in _METRIC_HINTS)
        metrics.append({
            'column': c, 'base': base,
            'unit': unit_info['input'] if unit_info else None,
            'quantity': unit_info['quantity'] if unit_info else None,
            'canonical_unit': unit_info['canonical'] if unit_info else None,
            'factor': unit_info['factor'] if unit_info else 1.0,
            'offset': unit_info['offset'] if unit_info else 0.0,
            'numeric_fraction': round(prof['numeric_fraction'], 4),
            'hint': hint, 'cell_units': prof['unit_counts'],
        })
    for c in cols:
        if role_map[c] == 'other' or (role_map[c] in (None, 'metric') and not num_dom[c]):
            roles['other'].append(c)
    metrics.sort(key=lambda m: (not m['hint'], -m['numeric_fraction'], cols.index(m['column'])))
    roles['metrics'] = metrics
    return roles


def _dedupe(names):
    out = []
    seen = {}
    for n in names:
        n = (str(n).strip() if n is not None else '') or ('col_%d' % (len(out) + 1))
        if n in seen:
            seen[n] += 1
            n = '%s__%d' % (n, seen[n])
        else:
            seen[n] = 0
        out.append(n)
    return out


def _table_from_dicts(source, sheet, fmt, records, col_order=None, header_line=None, notes=None):
    cols = list(col_order or [])
    seen = set(cols)
    for rec in records:
        for k in rec:
            if k not in seen and not k.startswith('_'):
                seen.add(k)
                cols.append(k)
    cols = _dedupe(cols)
    rows = []
    for i, rec in enumerate(records, 1):
        d = {c: rec.get(c, '') for c in cols}
        d['_row'] = rec.get('_row', i)
        d['_data_index'] = i
        rows.append(d)
    return {'source': source, 'sheet': sheet, 'format': fmt, 'columns': cols, 'rows': rows,
            'header_line': header_line, 'notes': list(notes or [])}


def _sniff_delim(line):
    counts = {d: line.count(d) for d in [',', ';', '\t', '|']}
    best = ','
    for d in [',', ';', '\t', '|']:
        if counts[d] > counts[best]:
            best = d
    return best if counts[best] > 0 else ','


def read_csv_like(path):
    path = Path(path)
    text = path.read_text('utf-8-sig', errors='replace')
    lines = text.splitlines()
    header = None
    header_line = None
    delim = ','
    notes = []
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        if ln.lstrip().startswith('#'):
            notes.append('comment line %d: %s' % (i, ln.strip()[:160]))
            continue
        delim = _sniff_delim(ln)
        try:
            header = [c.strip() for c in next(csv.reader([ln], delimiter=delim))]
        except Exception:
            header = [c.strip() for c in ln.split(delim)]
        header_line = i
        break
    if header is None:
        raise ValueError('empty table, no header line: ' + path.name)
    records = []
    for i, ln in enumerate(lines[header_line:], header_line + 1):
        if not ln.strip():
            continue
        if ln.lstrip().startswith('#'):
            notes.append('comment line %d: %s' % (i, ln.strip()[:160]))
            continue
        if delim == '\t':
            cells = ln.rstrip('\r\n').split('\t')
        else:
            try:
                cells = next(csv.reader([ln], delimiter=delim))
            except Exception:
                cells = ln.split(delim)
        cells = [c.strip() for c in cells]
        if len(cells) < len(header):
            cells += [''] * (len(header) - len(cells))
        rec = {header[j]: cells[j] for j in range(len(header))}
        rec['_row'] = i
        records.append(rec)
    fmt = path.suffix.lower().lstrip('.') or 'csv'
    return [_table_from_dicts(path.name, None, fmt, records, header, header_line, notes)]


def _series_items(series):
    if isinstance(series, dict):
        return list(series.items())
    out = []
    for i, s in enumerate(series):
        name = str(i + 1)
        if isinstance(s, dict):
            name = str(s.get('name', s.get('series', s.get('sample', name))))
        out.append((name, s))
    return out


def _tables_from_json(obj, source):
    if isinstance(obj, dict):
        if 'series' in obj and isinstance(obj['series'], (dict, list)):
            meta_keys = ('sample', 'batch', 'channel', 'group', 'replicate', 'unit')
            records = []
            order = ['series', 'sample', 'batch', 'channel', 'group', 'replicate', 'x', 'value', 'unit']
            available = set()
            for name, s in _series_items(obj['series']):
                if isinstance(s, list):
                    s = {'x': list(range(1, len(s) + 1)), 'value': s}
                if not isinstance(s, dict):
                    continue
                xs = None
                for k in ('x', 'time', 't', 'cycle', 'split', 'step', 'index'):
                    if k in s:
                        xs = s[k]
                        break
                ys = None
                for k in ('y', 'value', 'values', 'reading', 'readings', 'data'):
                    if isinstance(s.get(k), list):
                        ys = s[k]
                        break
                if ys is None:
                    continue
                if xs is None:
                    xs = list(range(1, len(ys) + 1))
                rec = {'series': name}
                for k in meta_keys:
                    if k in s and not isinstance(s[k], (list, dict)):
                        rec[k] = s[k]
                        available.add(k)
                if 'unit' in obj and 'unit' not in rec and not isinstance(obj['unit'], (list, dict)):
                    rec['unit'] = obj['unit']
                    available.add('unit')
                for i in range(min(len(xs), len(ys))):
                    r = dict(rec)
                    r['x'] = xs[i]
                    r['value'] = ys[i]
                    records.append(r)
            cols = [c for c in order if c in available or c in ('series', 'x', 'value')]
            notes = []
            for k in ('unit', 'note', 'description', 'source'):
                if k in obj and isinstance(obj[k], str):
                    notes.append('%s: %s' % (k, obj[k][:200]))
            return [_table_from_dicts(source, None, 'json', records, cols, None, notes)]
        if 'columns' in obj and 'rows' in obj and isinstance(obj['rows'], list):
            cols = [str(c) for c in obj['columns']]
            recs = []
            for i, r in enumerate(obj['rows'], 1):
                if isinstance(r, dict):
                    d = dict(r)
                    d.setdefault('_row', i)
                    recs.append(d)
                elif isinstance(r, list):
                    d = {c: (r[j] if j < len(r) else '') for j, c in enumerate(cols)}
                    d['_row'] = i
                    recs.append(d)
            return [_table_from_dicts(source, None, 'json', recs, cols)]
        if 'sheets' in obj and isinstance(obj['sheets'], dict):
            out = []
            for sname, sval in obj['sheets'].items():
                for t in _tables_from_json(sval, source):
                    t['sheet'] = sname
                    out.append(t)
            return out
        for key in ('data', 'records', 'rows', 'tables', 'items'):
            if key in obj and isinstance(obj[key], list):
                return _tables_from_json(obj[key], source)
    if isinstance(obj, list):
        if not obj:
            raise ValueError('empty JSON list in ' + source)
        if all(isinstance(r, dict) for r in obj):
            recs = []
            for i, r in enumerate(obj, 1):
                d = dict(r)
                d.setdefault('_row', i)
                recs.append(d)
            return [_table_from_dicts(source, None, 'json', recs)]
        if all(isinstance(r, list) for r in obj):
            header = _dedupe([str(c) for c in obj[0]])
            recs = []
            for i, r in enumerate(obj[1:], 2):
                d = {c: (r[j] if j < len(r) else '') for j, c in enumerate(header)}
                d['_row'] = i
                recs.append(d)
            return [_table_from_dicts(source, None, 'json', recs, header)]
    raise ValueError('unsupported JSON layout in %s (expected records, {columns, rows} or {series})' % source)


def read_json_tables(path):
    path = Path(path)
    obj = json.loads(path.read_text('utf-8-sig'))
    return _tables_from_json(obj, path.name)


_NS_MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_NS_REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def _xlsx_col(ref):
    m = re.match(r'([A-Z]+)', str(ref))
    if not m:
        return None
    n = 0
    for ch in m.group(1):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xlsx_sheet_rows(xml_bytes, shared):
    root = ET.fromstring(xml_bytes)
    out = []
    for row in root.iter(_NS_MAIN + 'row'):
        r = str(row.attrib.get('r', ''))
        rnum = int(r) if r.isdigit() else (out[-1][0] + 1 if out else 1)
        cells = {}
        seq = 0
        for c in row.findall(_NS_MAIN + 'c'):
            ci = _xlsx_col(c.attrib.get('r')) if c.attrib.get('r') else None
            if ci is None:
                ci = seq
            seq = ci + 1
            t = c.attrib.get('t', 'n')
            v = c.find(_NS_MAIN + 'v')
            is_el = c.find(_NS_MAIN + 'is')
            if t == 's' and v is not None and v.text is not None:
                try:
                    val = shared[int(v.text)]
                except Exception:
                    val = ''
            elif t == 'inlineStr' and is_el is not None:
                val = ''.join(x.text or '' for x in is_el.iter(_NS_MAIN + 't'))
            elif t == 'b' and v is not None:
                val = 'TRUE' if v.text == '1' else 'FALSE'
            elif v is not None and v.text is not None:
                try:
                    val = float(v.text)
                except ValueError:
                    val = v.text
            else:
                val = ''
            cells[ci] = val
        if cells:
            out.append((rnum, [cells.get(i, '') for i in range(max(cells) + 1)]))
    return out


def read_xlsx_tables(path):
    """Minimal XLSX reader (shared strings, inline strings, numbers). Dates stay serial."""
    path = Path(path)
    tables = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if 'xl/sharedStrings.xml' in names:
            sroot = ET.fromstring(z.read('xl/sharedStrings.xml'))
            for si in sroot.findall(_NS_MAIN + 'si'):
                shared.append(''.join(t.text or '' for t in si.iter(_NS_MAIN + 't')))
        rels = {}
        if 'xl/_rels/workbook.xml.rels' in names:
            for rel in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')):
                rels[rel.attrib.get('Id')] = rel.attrib.get('Target', '')
        sheets = []
        if 'xl/workbook.xml' in names:
            wroot = ET.fromstring(z.read('xl/workbook.xml'))
            for sh in wroot.iter(_NS_MAIN + 'sheet'):
                tgt = rels.get(sh.attrib.get(_NS_REL + 'id'), '')
                if tgt.startswith('/'):
                    tgt = tgt[1:]
                elif tgt and not tgt.startswith('xl/'):
                    tgt = 'xl/' + tgt
                if tgt in names:
                    sheets.append((sh.attrib.get('name', 'sheet'), tgt))
        if not sheets:
            sheets = [(n.split('/')[-1].replace('.xml', ''), n) for n in sorted(names)
                      if n.startswith('xl/worksheets/') and n.endswith('.xml')]
        for sname, target in sheets:
            matrix = _xlsx_sheet_rows(z.read(target), shared)
            header_row = None
            header = None
            for rnum, cells in matrix:
                if any(str(c).strip() for c in cells):
                    header_row = rnum
                    header = [str(c).strip() for c in cells]
                    break
            if header is None:
                continue
            hdr = _dedupe(header)
            recs = []
            for rnum, cells in matrix:
                if rnum <= header_row or not any(str(c).strip() for c in cells):
                    continue
                d = {c: (cells[j] if j < len(cells) else '') for j, c in enumerate(hdr)}
                d['_row'] = rnum
                recs.append(d)
            tables.append(_table_from_dicts(path.name, sname, 'xlsx', recs, hdr, header_row))
    if not tables:
        raise ValueError('no readable sheets in xlsx: ' + path.name)
    return tables


def read_tables(path):
    """Dispatch on suffix and return a list of unified tables."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == '.json':
        return read_json_tables(path)
    if suffix == '.xlsx':
        return read_xlsx_tables(path)
    if suffix in ('.csv', '.tsv', '.txt'):
        return read_csv_like(path)
    raise ValueError('unsupported file type: ' + path.name)


def table_summary(table):
    rows = table['rows']
    cols = table.get('columns', [])
    roles = detect_roles(cols, rows)
    profiles = {}
    for c in cols:
        p = column_profile(rows, c)
        profiles[c] = {'numeric': p['numeric'], 'missing': p['missing'], 'sentinel': p['sentinel'],
                       'nonnumeric': p['nonnumeric'], 'numeric_fraction': round(p['numeric_fraction'], 3),
                       'cell_units': p['unit_counts'], 'nonnumeric_samples': p['nonnumeric_samples']}
    return {'source': table['source'], 'sheet': table.get('sheet'), 'format': table.get('format'),
            'n_rows': len(rows), 'n_columns': len(cols), 'columns': cols,
            'header_line': table.get('header_line'), 'notes': table.get('notes', []),
            'roles': {k: v for k, v in roles.items() if k not in ('other', 'metrics')},
            'metrics': roles['metrics'], 'other_columns': roles['other'], 'profiles': profiles}
