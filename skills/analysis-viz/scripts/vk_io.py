'''vizkit data layer: load tables (csv/tsv/json/sqlite), infer column kinds, profile data, compute deterministic summary statistics. Standard library only, UTF-8, offline.'''
import csv
import io
import json
import math
import os
import pathlib
import re
import sqlite3
from collections import OrderedDict

MISSING_TOKENS = {'', 'na', 'n/a', 'nan', 'null', 'none', 'nil', 'missing', '-', '--', '?', '.', 'inf', '-inf', '#n/a', 'nd'}
_DATA_PATTERNS = (
    re.compile(r'^\d{4}-\d{1,2}-\d{1,2}([ tT]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?)?$'),
    re.compile(r'^\d{4}/\d{1,2}/\d{1,2}([ tT]\d{1,2}:\d{2}(:\d{2})?)?$'),
    re.compile(r'^\d{4}-\d{1,2}$'),
    re.compile(r'^\d{4}$'),
)
_NUM_RE = re.compile(r'^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$')
DATA_EXTS = ('.csv', '.tsv', '.txt', '.json', '.db', '.sqlite', '.sqlite3')


class SourceError(Exception):
    pass


class NeedTable(SourceError):
    def __init__(self, tables):
        self.tables = tables
        SourceError.__init__(self, 'sqlite source defines several tables; choose one with table/query')


def is_missing(raw):
    if raw is None:
        return True
    return str(raw).strip().lower() in MISSING_TOKENS


def parse_number(raw):
    '''Return float or None. Handles unicode minus, thousands separators, percent sign, trailing bracket units, inequality prefixes.'''
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v if math.isfinite(v) else None
    s = str(raw).strip()
    if s.lower() in MISSING_TOKENS:
        return None
    s = s.replace(chr(0x2212), '-').replace(chr(0x2013), '-').replace(chr(0xa0), ' ').strip()
    if s.endswith('%'):
        s = s[:-1].strip()
    if s[:1] in ('<', '>', chr(0x2264), chr(0x2265), '~'):
        return None
    s = re.sub(r'\s*[\(\[][^\)\]]*[\)\]]\s*$', '', s)
    s = s.replace(',', '').replace(' ', '')
    if not _NUM_RE.match(s):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def is_date(raw):
    s = str(raw).strip()
    return any(p.match(s) for p in _DATA_PATTERNS)


def norm_date(raw):
    s = str(raw).strip().replace('T', ' ').replace('t', ' ')
    m = re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(.*)$', s)
    if m:
        rest = m.group(4).strip()
        return '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3))) + (' ' + rest if rest else '')
    m = re.match(r'^(\d{4})[-/](\d{1,2})$', s)
    if m:
        return '%s-%02d' % (m.group(1), int(m.group(2)))
    return s


def _clean_header(h, i):
    h = str(h if h is not None else '').strip().lstrip('\ufeff').replace(chr(13), ' ').replace(chr(10), ' ')
    return h or ('col%d' % (i + 1))


def _dedupe(header):
    seen = {}
    out = []
    for h in header:
        if h in seen:
            seen[h] += 1
            out.append('%s_%d' % (h, seen[h]))
        else:
            seen[h] = 0
            out.append(h)
    return out


def _read_text_auto(path):
    """Read a text file trying UTF-8 (with or without BOM), then GB18030, then Latin-1. Returns (text, encoding name)."""
    with open(path, 'rb') as f:
        data = f.read()
    for enc in ('utf-8-sig', 'gb18030'):
        try:
            return data.decode(enc), ('utf-8' if enc == 'utf-8-sig' else enc)
        except UnicodeDecodeError:
            continue
    return data.decode('latin-1'), 'latin-1'


_OPEN_BR = '([{'
_CLOSE_BR = ')]}'


def _bracket_balance(s):
    return sum((1 if c in _OPEN_BR else (-1 if c in _CLOSE_BR else 0)) for c in str(s))


def _repair_header_tokens(tokens, data_rows):
    """Merge trailing header cells that an unquoted delimiter inside brackets split into extra names.

    Fires only when every data row has the same field count D < len(tokens), the first D-1 header
    tokens are bracket-balanced, and the trailing tokens re-join into one bracket-balanced name whose
    opening bracket is still unclosed at the split point. Raw file bytes are never modified."""
    n = len(tokens)
    if n < 2 or not data_rows:
        return list(tokens), []
    width = len(data_rows[0])
    if width < 1 or width >= n or width < n - 6:
        return list(tokens), []
    if any(len(r) != width for r in data_rows):
        return list(tokens), []
    head, tail = list(tokens[:width - 1]), list(tokens[width - 1:])
    if any(_bracket_balance(t) != 0 for t in head):
        return list(tokens), []
    if any(not str(t).strip() for t in tail):
        return list(tokens), []
    running = 0
    for t in tail[:-1]:
        running += _bracket_balance(t)
        if running <= 0:
            return list(tokens), []
    if _bracket_balance(''.join(tail)) != 0:
        return list(tokens), []
    joined = ', '.join(str(t).strip() for t in tail)
    merged = head + [joined]
    repair = OrderedDict([
        ('merged_from', [str(t).strip() for t in tail]),
        ('merged_name', _clean_header(joined, width - 1)),
        ('header_cells', n),
        ('data_fields', width),
        ('reason', 'unquoted delimiter inside brackets in the last header name; trailing header cells were joined so the name count matches the uniform data row width'),
    ])
    return merged, [repair]


def load_delimited(path, delimiter=None):
    text, enc = _read_text_auto(path)
    sample = text[:8400]
    ext = os.path.splitext(path)[1].lower()
    if delimiter:
        delim = delimiter
    elif ext == '.tsv':
        delim = '\t'
    else:
        try:
            sniffed = csv.Sniffer().sniff(sample, delimiters=',;\t|').delimiter
        except csv.Error:
            sniffed = None
        first = ''
        for line in sample.splitlines():
            if line.strip():
                first = line
                break
        counts = dict((c, first.count(c)) for c in ',;\t|')
        best = max(',;\t|', key=lambda c: counts[c])
        if counts[best] <= 0:
            best = ','
        delim = sniffed if (sniffed and counts.get(sniffed, 0) > 0) else best
    table = [r for r in csv.reader(io.StringIO(text, newline=''), delimiter=delim)]
    table = [r for r in table if any(str(c).strip() for c in r)]
    if not table:
        raise SourceError('empty table: ' + os.path.basename(path))
    raw_header, raw_rows = table[0], table[1:]
    fixed_header, repairs = _repair_header_tokens(raw_header, raw_rows)
    header = _dedupe([_clean_header(h, i) for i, h in enumerate(fixed_header)])
    rows = []
    ragged = 0
    for r in raw_rows:
        if len(r) != len(fixed_header):
            ragged += 1
        rows.append(OrderedDict((h, (str(r[i]).strip() if i < len(r) else '')) for i, h in enumerate(header)))
    note = {'format': 'delimited', 'delimiter': delim, 'encoding': enc, 'data_rows': len(rows), 'ragged_rows': ragged}
    if repairs:
        note['header_repairs'] = repairs
    return header, rows, note


def _records_from_list(lst):
    cols = []
    for it in lst:
        for k in it:
            if k not in cols:
                cols.append(k)
    return cols, [OrderedDict((c, it.get(c, '')) for c in cols) for it in lst]


def load_json_table(path):
    text, enc = _read_text_auto(path)
    obj = json.loads(text)
    header = None
    rows = None
    if isinstance(obj, list) and obj and all(isinstance(it, dict) for it in obj):
        header, rows = _records_from_list(obj)
    elif isinstance(obj, dict):
        for key in ('rows', 'records', 'data', 'items'):
            val = obj.get(key)
            if isinstance(val, list) and val and all(isinstance(it, dict) for it in val):
                header, rows = _records_from_list(val)
                break
        if rows is None and isinstance(obj.get('columns'), list) and isinstance(obj.get('rows'), list):
            header = [str(c) for c in obj['columns']]
            rows = [OrderedDict((header[i], r[i] if i < len(r) else '') for i in range(len(header))) for r in obj['rows']]
        if rows is None:
            cols = [k for k, v in obj.items() if isinstance(v, list) and v and not any(isinstance(x, (dict, list)) for x in v)]
            if cols:
                header = cols
                n = max(len(obj[c]) for c in cols)
                rows = [OrderedDict((c, (obj[c][i] if i < len(obj[c]) else '')) for c in cols) for i in range(n)]
    if rows is None:
        raise SourceError('unsupported JSON table layout (expected list of objects, {columns, rows} or column arrays)')
    return header, rows, {'format': 'json', 'encoding': enc, 'data_rows': len(rows)}


def is_sqlite(path):
    try:
        with open(path, 'rb') as f:
            return f.read(16) == b'SQLite format 3\x00'
    except OSError:
        return False


def sqlite_tables(path):
    uri = pathlib.Path(os.path.abspath(path)).as_uri() + '?mode=ro'
    con = sqlite3.connect(uri, uri=True)
    try:
        out = []
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        for n in names:
            q = n.replace('"', '""')
            cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % q)]
            cnt = con.execute('SELECT COUNT(*) FROM "%s"' % q).fetchone()[0]
            out.append({'table': n, 'columns': cols, 'n_rows': cnt})
        return out
    finally:
        con.close()


def load_sqlite(path, table=None, query=None):
    con = sqlite3.connect(path)
    try:
        if query:
            cur = con.execute(query)
            sql = query
        elif table:
            q = table.replace('"', '""')
            cur = con.execute('SELECT * FROM "%s"' % q)
            sql = 'SELECT * FROM "%s"' % table
        else:
            tabs = sqlite_tables(path)
            if len(tabs) == 1:
                return load_sqlite(path, table=tabs[0]['table'])
            raise NeedTable(tabs)
        header = _dedupe([str(d[0]) for d in cur.description])
        rows = [OrderedDict((header[i], ('' if r[i] is None else r[i])) for i in range(len(header))) for r in cur.fetchall()]
        return header, rows, {'format': 'sqlite', 'sql': sql, 'data_rows': len(rows)}
    finally:
        con.close()


def load_source(spec, base_dir='.'):
    '''spec: path string or {path|file, table, query, delimiter}. Returns (header, rows, note).'''
    if isinstance(spec, str):
        spec = {'path': spec}
    raw = spec.get('path') or spec.get('file')
    if not raw:
        raise SourceError('source spec has no path')
    path = raw if os.path.isabs(str(raw)) else os.path.join(base_dir, str(raw))
    if not os.path.isfile(path):
        raise SourceError('source file not found: ' + str(raw))
    ext = os.path.splitext(path)[1].lower()
    if is_sqlite(path):
        return load_sqlite(path, table=spec.get('table'), query=spec.get('query'))
    if ext in ('.csv', '.tsv', '.txt'):
        header, rows, note = load_delimited(path, delimiter=spec.get('delimiter'))
    elif ext == '.json':
        header, rows, note = load_json_table(path)
    else:
        raise SourceError('unsupported source type: ' + ext)
    note['path'] = str(raw)
    return header, rows, note


def split_unit(name):
    m = re.match(r'^(.*?)\s*[\(\[\uff08]([^()\[\]\uff08\uff09]{1,24})[\)\]\uff09]\s*$', str(name))
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    return str(name), None


def infer_kind(values):
    nonmiss = [v for v in values if not is_missing(v)]
    n = len(nonmiss)
    if n == 0:
        return {'kind': 'empty'}
    nums = [parse_number(v) for v in nonmiss]
    if all(x is not None for x in nums):
        return {'kind': 'numeric', 'all_int': all(abs(x - round(x)) < 1e-9 for x in nums), 'n_unique': len({round(x, 9) for x in nums})}
    if all(is_date(v) for v in nonmiss):
        return {'kind': 'datetime', 'n_unique': len({norm_date(v) for v in nonmiss})}
    uniq = {str(v).strip() for v in nonmiss}
    return {'kind': 'categorical', 'n_unique': len(uniq), 'mixed_numeric': sum(x is not None for x in nums) / n > 0.5}


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if not n:
        return None
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def _r(v):
    if v is None:
        return None
    return round(v, 6)


def summarize(values):
    vals = sorted(v for v in values if v is not None and math.isfinite(v))
    n = len(vals)
    if not n:
        return {'n': 0}
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    return OrderedDict([('n', n), ('mean', mean), ('sd', sd), ('sem', sd / math.sqrt(n)), ('min', vals[0]), ('q1', quantile(vals, 0.25)), ('median', quantile(vals, 0.5)), ('q3', quantile(vals, 0.75)), ('max', vals[-1])])


_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def t_crit95(df):
    if df is None or df < 1:
        return None
    df = int(df)
    return _T95.get(df, 1.96)


def error_magnitude(s, kind='sd'):
    '''Half-width of the error bar for summary dict s with kind in sd|sem|ci95.'''
    if not s or s.get('n', 0) < 2:
        return None
    if kind == 'sd':
        return s['sd']
    if kind == 'sem':
        return s['sem']
    if kind == 'ci95':
        t = t_crit95(s['n'] - 1)
        return None if t is None else t * s['sem']
    return None


def profile_table(header, rows, max_categories=30):
    n = len(rows)
    seen_rows = set()
    dup_rows = 0
    for r in rows:
        key = tuple(str(r.get(h, '')) for h in header)
        if key in seen_rows:
            dup_rows += 1
        else:
            seen_rows.add(key)
    cols = []
    for h in header:
        raw = [r.get(h, '') for r in rows]
        info = infer_kind(raw)
        label, unit = split_unit(h)
        nonmiss = [v for v in raw if not is_missing(v)]
        col = OrderedDict([('name', h), ('label', label), ('unit', unit), ('kind', info['kind']), ('n_rows', n), ('n_missing', n - len(nonmiss))])
        col['missing_pct'] = round(100.0 * (n - len(nonmiss)) / n, 2) if n else None
        col['n_unique'] = info.get('n_unique', 0)
        if info['kind'] == 'numeric':
            nums = [parse_number(v) for v in nonmiss]
            st = summarize(nums)
            col['all_int'] = info['all_int']
            col['stats'] = OrderedDict((k, _r(st[k])) for k in ('mean', 'sd', 'min', 'q1', 'median', 'q3', 'max'))
            col['n_negative'] = sum(1 for x in nums if x < 0)
            col['n_zero'] = sum(1 for x in nums if x == 0)
            col['id_like'] = bool(info['all_int'] and info['n_unique'] == len(nonmiss) and len(nonmiss) > 8 and col['n_negative'] == 0)
            q1, q3 = st['q1'], st['q3']
            iqr = q3 - q1
            lo_o, hi_o = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            col['n_outliers_iqr'] = sum(1 for x in nums if x < lo_o or x > hi_o)
        elif info['kind'] == 'datetime':
            ds = sorted(norm_date(v) for v in nonmiss)
            col['min'] = ds[0]
            col['max'] = ds[-1]
            col['duplicate_timestamps'] = len(ds) - len(set(ds))
        elif info['kind'] == 'categorical':
            cnt = {}
            order = []
            for v in nonmiss:
                k = str(v).strip()
                if k not in cnt:
                    cnt[k] = 0
                    order.append(k)
                cnt[k] += 1
            col['top_values'] = [[k, cnt[k]] for k in order[:max_categories]]
            has_num = any(parse_number(v) is not None for v in nonmiss)
            col['n_unparseable'] = sum(1 for v in nonmiss if parse_number(v) is None) if has_num else 0
            col['mixed_numeric'] = bool(info.get('mixed_numeric'))
            col['id_like'] = bool(info['n_unique'] > 12 and info['n_unique'] >= 0.9 * len(nonmiss) and not info.get('mixed_numeric'))
        cols.append(col)
    return OrderedDict([('n_rows', n), ('n_columns', len(header)), ('duplicate_rows', dup_rows), ('columns', cols)])


def pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def linreg(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    n = len(pairs)
    if n < 2:
        return None
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    if sxx <= 0:
        return None
    slope = sum((p[0] - mx) * (p[1] - my) for p in pairs) / sxx
    intercept = my - slope * mx
    return OrderedDict([('n', n), ('slope', slope), ('intercept', intercept), ('mean_x', mx), ('mean_y', my)])


def _ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    return pearson(_ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs]))


def group_summary(rows, group_col, value_col, sort='input'):
    '''Per-group summary. sort: input (first appearance), label, value_desc, value_asc.'''
    groups = OrderedDict()
    dropped = 0
    for idx, r in enumerate(rows):
        g = r.get(group_col, '')
        v = parse_number(r.get(value_col, ''))
        if is_missing(g):
            dropped += 1
            continue
        g = str(g).strip()
        if g not in groups:
            groups[g] = {'group': g, 'values': [], 'rows': []}
        if v is not None:
            groups[g]['values'].append(v)
            groups[g]['rows'].append(idx)
        else:
            dropped += 1
    out = []
    for g, d in groups.items():
        s = summarize(d['values'])
        item = OrderedDict([('group', g), ('n', s.get('n', 0)), ('values', d['values']), ('row_index', d['rows'])])
        for k in ('mean', 'sd', 'sem', 'min', 'q1', 'median', 'q3', 'max'):
            item[k] = s.get(k)
        out.append(item)
    if sort == 'label':
        out.sort(key=lambda d: d['group'])
    elif sort == 'value_desc':
        out.sort(key=lambda d: (-(d['mean'] if d['mean'] is not None else float('-inf')), d['group']))
    elif sort == 'value_asc':
        out.sort(key=lambda d: (d['mean'] if d['mean'] is not None else float('inf'), d['group']))
    return out, dropped


def series_summary(rows, x_col, y_col, series_col=None):
    '''Group numeric y by series (or single series) preserving input order.'''
    series = OrderedDict()
    dropped = 0
    for idx, r in enumerate(rows):
        y = parse_number(r.get(y_col, ''))
        xv = r.get(x_col, '')
        if y is None or is_missing(xv):
            dropped += 1
            continue
        s = 'all' if not series_col else (str(r.get(series_col, '')).strip() or 'NA')
        if s not in series:
            series[s] = {'series': s, 'points': []}
        series[s]['points'].append(OrderedDict([('x_raw', str(xv).strip()), ('y', y), ('row_index', idx)]))
    return list(series.values()), dropped


def find_files(directory, max_depth=2):
    found = []
    if not directory or not os.path.isdir(directory):
        return found
    base = os.path.abspath(directory)
    for root, dirs, files in os.walk(base):
        rel_depth = os.path.relpath(root, base).count(os.sep)
        dirs.sort()
        if rel_depth >= max_depth:
            dirs[:] = []
        for fn in sorted(files):
            if os.path.splitext(fn)[1].lower() in DATA_EXTS:
                found.append(os.path.join(root, fn))
    return found


def _walk_strings(obj, path=''):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k in obj:
            yield from _walk_strings(obj[k], path + '/' + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, path + '/%d' % i)


def _walk_pairs(obj, path=''):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path + '/' + str(k), k, v
            yield from _walk_pairs(v, path + '/' + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_pairs(v, path + '/%d' % i)


def collect_text(case, extra_text=''):
    parts = [extra_text]
    for p, s in _walk_strings(case):
        if len(s) < 4000 and not s.lower().endswith(DATA_EXTS):
            parts.append(s)
    try:
        cfields, _craw = extract_output_contract(case)
    except Exception:
        cfields = []
    for f in cfields:
        nm = str(f.get('name') if isinstance(f, dict) else f).lower()
        if nm in ('tests', 'test', 'significance', 'inference', 'p_values') or any(w in nm for w in ('significan', 'hypothesis', 'p_value', 'effect_size', 'confidence_interval')):
            parts.append('significance tests')
            break
    return chr(10).join(parts)


CONTRACT_KEYS = ('output_contract', 'output_fields', 'required_output', 'required_outputs',
                 'required_output_fields', 'required_fields', 'output_schema', 'result_contract',
                 'result_schema', 'output_requirements')
CONTRACT_CONTAINERS = ('fields', 'required', 'required_fields', 'properties', 'outputs', 'must_include',
                       'items', 'contract', 'schema', 'columns', 'field_list')
CONTRACT_STOPWORDS = {'fields', 'field', 'and', 'or', 'with', 'the', 'a', 'an', 'json', 'result',
                      'output', 'include', 'includes', 'must', 'return', 'returns', 'list', 'of', 'to'}


def _contract_spec(v):
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, dict):
        for k in ('description', 'spec', 'desc', 'requirement', 'help', 'hint', 'detail', 'details'):
            if isinstance(v.get(k), str) and v.get(k).strip():
                extra = ''
                if v.get('type'):
                    extra += ' (type: %s)' % str(v.get('type'))[:30]
                if v.get('required') is not None:
                    extra += ' (required: %s)' % ('yes' if v.get('required') else 'no')
                return v.get(k).strip() + extra
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return '; '.join(str(x) for x in v if isinstance(x, (str, int, float)))
    return json.dumps(v, ensure_ascii=False)


def _contract_field_name(v, fallback):
    for k in ('name', 'field', 'key', 'id', 'title'):
        if isinstance(v.get(k), str) and v.get(k).strip():
            return v.get(k).strip()
    return fallback


def _contract_key_ok(name):
    n = str(name).strip()
    if not n or len(n) > 60 or '/' in n or '\\' in n or n.startswith('_'):
        return False
    return not n.lower().endswith(('.svg', '.html', '.json', '.csv', '.png', '.pdf', '.md', '.txt', '.db'))


def _contract_fields_from(raw, depth=0):
    fields = []
    if isinstance(raw, dict):
        containers = [(k, v) for k, v in raw.items()
                      if str(k).lower().replace('-', '_') in CONTRACT_CONTAINERS and isinstance(v, (dict, list))]
        if containers and depth < 2:
            for k, v in containers:
                fields.extend(_contract_fields_from(v, depth + 1))
            if fields:
                meta_keys = ('type', 'title', 'description', '$schema', 'additionalproperties', 'definitions', '$defs')
                for k, v in raw.items():
                    if not (str(k).lower().replace('-', '_') in CONTRACT_CONTAINERS and isinstance(v, (dict, list))):
                        if str(k).lower() not in meta_keys and _contract_key_ok(k):
                            fields.append({'name': str(k).strip(), 'spec': _contract_spec(v)[:400]})
                return fields
        for k, v in raw.items():
            if not _contract_key_ok(k):
                continue
            if isinstance(v, str):
                m = re.match(r'^([A-Za-z_][A-Za-z0-9_]{1,40})\s*:\s+(.+)$', v.strip())
                if m and m.group(1) not in CONTRACT_STOPWORDS:
                    fields.append({'name': m.group(1), 'spec': m.group(2).strip()[:400]})
                else:
                    fields.append({'name': str(k).strip(), 'spec': v.strip()[:400]})
            else:
                fields.append({'name': str(k).strip(), 'spec': _contract_spec(v)[:400]})
    elif isinstance(raw, list):
        for i, v in enumerate(raw):
            if isinstance(v, str):
                t = v.strip()
                if not t:
                    continue
                m = re.match(r'^([A-Za-z_][A-Za-z0-9_ .-]{0,48}?)\s*:\s+(.+)$', t)
                if m:
                    fields.append({'name': m.group(1).strip(), 'spec': m.group(2).strip()[:400]})
                elif re.match(r'^[A-Za-z_][A-Za-z0-9_ -]{0,39}$', t):
                    fields.append({'name': t, 'spec': ''})
            elif isinstance(v, dict):
                name = _contract_field_name(v, 'field_%d' % i)
                fields.append({'name': str(name)[:60], 'spec': _contract_spec(v)[:400]})
    elif isinstance(raw, str):
        seen = []
        for tok in re.findall(r'[A-Za-z_][A-Za-z0-9_]{1,40}', raw):
            if tok.lower() in CONTRACT_STOPWORDS or tok in seen:
                continue
            seen.append(tok)
            fields.append({'name': tok, 'spec': ''})
    return fields


def extract_output_contract(case):
    '''Return (fields, raw) where fields is an ordered list of {name, spec}.

    Accepts the canonical output_contract key plus common aliases (output_fields,
    required_fields, output_schema, result_contract, ...) and nested containers such as
    {"output_contract": {"required_fields": [...]}} or {"output_schema": {"properties": {...}}}.
    Entries may be plain names, "name: description" strings or dicts with name/field/key plus
    description/spec (type/required are appended to the spec).
    '''
    raw = None
    pairs = list(_walk_pairs(case))
    for key in CONTRACT_KEYS:
        for p, k, v in pairs:
            if str(k).lower().replace('-', '_').replace(' ', '_') == key and isinstance(v, (dict, list, str)):
                raw = v
                break
        if raw is not None:
            break
    if raw is None:
        return [], None
    fields = _contract_fields_from(raw)
    return fields, raw


def extract_unit_hints(case):
    '''Collect explicit column->unit mappings from keys like units/data_dictionary/dictionary.'''
    hints = {}
    for p, k, v in _walk_pairs(case):
        kl = str(k).lower()
        if kl in ('units', 'unit_map', 'column_units') and isinstance(v, dict):
            for ck, uv in v.items():
                if isinstance(uv, str):
                    hints[str(ck)] = uv
        if kl in ('data_dictionary', 'dictionary', 'columns', 'fields') and isinstance(v, dict):
            for ck, dv in v.items():
                if isinstance(dv, dict):
                    for uk in ('unit', 'units'):
                        if isinstance(dv.get(uk), str) and ck not in hints:
                            hints[str(ck)] = dv[uk]
    return hints


def find_case_sources(case, input_dir):
    '''Locate data files referenced by case.json and present under input_dir. Returns list of {path(abs), display, origin, tables?}.'''
    out = []
    seen = set()
    base = os.path.abspath(input_dir) if input_dir else '.'

    def consider(raw, origin):
        cand = []
        s = str(raw).strip()
        if not s:
            return
        if os.path.isabs(s):
            cand.append(s)
        else:
            cand.append(os.path.join(base, s))
            cand.append(os.path.join(base, os.path.basename(s)))
        for c in cand:
            c = os.path.normpath(c)
            if os.path.isfile(c) and os.path.splitext(c)[1].lower() in DATA_EXTS and c not in seen:
                seen.add(c)
                item = {'path': c, 'display': os.path.relpath(c, base).replace(os.sep, '/'), 'origin': origin}
                if is_sqlite(c):
                    try:
                        item['tables'] = sqlite_tables(c)
                    except sqlite3.Error as e:
                        item['error'] = 'sqlite error: ' + str(e)[:120]
                out.append(item)
                return

    for p, v in _walk_strings(case):
        s = v.strip()
        if len(s) <= 260 and os.path.splitext(s.rstrip('/\\'))[1].lower() in DATA_EXTS:
            consider(s, 'case.json' + p)
    for f in find_files(base):
        consider(f, 'input_dir scan')
    return out
