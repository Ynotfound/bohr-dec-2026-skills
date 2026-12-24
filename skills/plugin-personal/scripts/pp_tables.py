"""Table loaders (delimiter text, Markdown pipe tables, JSON tables) with physical row tracking."""

import csv
import io
import json
import re
from hashlib import sha256
from pathlib import Path


class TableError(Exception):
    pass


_MD_SEP_RE = re.compile(r'^\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?$')
_FORMAT_BY_SUFFIX = {
    '.json': 'json', '.md': 'markdown', '.markdown': 'markdown',
    '.tsv': 'tsv', '.tab': 'tsv', '.csv': 'csv', '.txt': 'delimited',
}


def _cell(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    return str(v).strip()


def _detect_delimiter(first_line):
    best, best_n = ',', -1
    for cand in (',', '\t', ';'):
        n, inq = 0, False
        for ch in first_line:
            if ch == '"':
                inq = not inq
            elif ch == cand and not inq:
                n += 1
        if n > best_n:
            best, best_n = cand, n
    return best


def _finish(fmt, delimiter, header, rows, row_lines, row_start_lines):
    header = [str(h).strip() for h in header]
    rows = [[str(c).strip() for c in r] for r in rows]
    ncols = max([len(header)] + [len(r) for r in rows])
    header = header + ['col%d' % (j + 1) for j in range(len(header), ncols)]
    rows = [r + [''] * (ncols - len(r)) for r in rows]
    if not header or ncols == 0:
        raise TableError('table has no columns')
    return {'format': fmt, 'delimiter': delimiter, 'header': header, 'rows': rows,
            'row_lines': row_lines, 'row_start_lines': row_start_lines,
            'n_rows': len(rows), 'n_cols': ncols}


def _parse_delimited(text, lines, first_line, suffix):
    delim = _detect_delimiter(first_line)
    if suffix == '.tsv' and delim == ',' and first_line.count('\t') > 0:
        delim = '\t'
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    all_rows, starts, ends = [], [], []
    prev = 0
    try:
        for row in reader:
            end = reader.line_num
            start = prev + 1
            prev = end
            if not row or all(str(c).strip() == '' for c in row):
                continue
            all_rows.append(row)
            starts.append(start)
            ends.append(end)
    except csv.Error as exc:
        raise TableError('delimited parse error: %s' % exc)
    if not all_rows:
        raise TableError('empty table file')
    header, body = all_rows[0], all_rows[1:]
    if delim == ',':
        fmt = 'csv'
    elif delim == '\t':
        fmt = 'tsv'
    else:
        fmt = 'semicolon'
    return _finish(fmt, delim, header, body, ends[1:], starts[1:])


def _split_md_row(line):
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    cells, cur, i = [], [], 0
    while i < len(s):
        ch = s[i]
        if ch == '\\' and i + 1 < len(s) and s[i + 1] == '|':
            cur.append('|')
            i += 2
            continue
        if ch == '|':
            cells.append(''.join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append(''.join(cur))
    return [c.strip() for c in cells]


def _parse_markdown(lines, first_idx):
    header, rows, row_lines = None, [], []
    for i in range(first_idx, len(lines)):
        line = lines[i]
        if not line.strip() or '|' not in line:
            break
        stripped = line.strip()
        if _MD_SEP_RE.match(stripped) and '-' in stripped:
            continue
        cells = _split_md_row(line)
        if header is None:
            header = cells
        else:
            rows.append(cells)
            row_lines.append(i + 1)
    if header is None:
        raise TableError('markdown table not found')
    return _finish('markdown', '|', header, rows, row_lines, list(row_lines))


def _parse_json_table(obj):
    header, rows = None, []
    if isinstance(obj, dict):
        cols = obj.get('columns') or obj.get('header')
        raw_rows = obj.get('rows')
        if raw_rows is None and isinstance(obj.get('data'), list):
            raw_rows = obj['data']
        if not isinstance(raw_rows, list):
            raise TableError('json table needs a rows list')
        if raw_rows and isinstance(raw_rows[0], dict):
            header = [_cell(c) for c in cols] if cols else []
            if not header:
                for r in raw_rows:
                    for k in r:
                        if k not in header:
                            header.append(str(k))
            rows = [[_cell(r.get(h, '')) for h in header] for r in raw_rows]
        else:
            if not isinstance(cols, list) or not cols:
                raise TableError('json table needs a columns list')
            header = [_cell(c) for c in cols]
            for r in raw_rows:
                if isinstance(r, dict):
                    rows.append([_cell(r.get(h, '')) for h in header])
                elif isinstance(r, (list, tuple)):
                    rows.append([_cell(v) for v in r])
                else:
                    raise TableError('unsupported json row type')
    elif isinstance(obj, list) and obj and all(isinstance(r, dict) for r in obj):
        header = []
        for r in obj:
            for k in r:
                if k not in header:
                    header.append(str(k))
        rows = [[_cell(r.get(h, '')) for h in header] for r in obj]
    else:
        raise TableError('unrecognized json table layout')
    return _finish('json', '', header or [], rows, [None] * len(rows), [None] * len(rows))


def load_table(path, fmt=None):
    """Load a table file. Returns table dict with sha256, bytes and raw lines."""
    p = Path(path)
    if not p.is_file():
        raise TableError('source file not found: %s' % p.name)
    data = p.read_bytes()
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise TableError('source file is not valid UTF-8: %s' % p.name)
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    suffix = p.suffix.lower()
    kind = (fmt or '').strip().lower()
    if kind in ('', 'auto'):
        kind = _FORMAT_BY_SUFFIX.get(suffix, 'delimited')
    if kind in ('md', 'markdown'):
        kind = 'markdown'
    if kind == 'json':
        try:
            obj = json.loads(text)
        except ValueError as exc:
            raise TableError('invalid json table: %s' % exc)
        table = _parse_json_table(obj)
    elif kind == 'markdown':
        lines = text.split('\n')
        first_idx = next((i for i, l in enumerate(lines) if l.strip()), None)
        if first_idx is None:
            raise TableError('empty table file')
        table = _parse_markdown(lines, first_idx)
    else:
        lines = text.split('\n')
        first_idx = next((i for i, l in enumerate(lines) if l.strip()), None)
        if first_idx is None:
            raise TableError('empty table file')
        table = _parse_delimited(text, lines, lines[first_idx], suffix)
    if table['n_rows'] == 0:
        raise TableError('table has a header but no data rows')
    table['sha256'] = sha256(data).hexdigest()
    table['bytes'] = len(data)
    table['lines'] = text.split('\n')
    return table


def col_letter(idx):
    """0-based column index -> spreadsheet letters (0 -> A, 25 -> Z, 26 -> AA)."""
    n = int(idx) + 1
    out = ''
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _norm(text):
    return re.sub(r'\s+', ' ', str(text)).strip().lower()


def _letters_to_idx(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def resolve_column(table, spec):
    """Resolve a header name, column letter ('C') or 1-based index ('#3') to 0-based index."""
    headers = table['header']
    if isinstance(spec, bool):
        raise TableError('bad column selector')
    if isinstance(spec, int):
        idx = spec - 1
    elif isinstance(spec, str):
        s = spec.strip()
        if not s:
            raise TableError('empty column selector')
        exact = [i for i, h in enumerate(headers) if h == s]
        if len(exact) == 1:
            idx = exact[0]
        else:
            ci = [i for i, h in enumerate(headers) if _norm(h) == _norm(s)]
            if len(ci) == 1:
                idx = ci[0]
            elif s.isalpha() and len(s) <= 2 and s.isascii():
                idx = _letters_to_idx(s) - 1
            elif re.fullmatch(r'#?\d+', s):
                idx = int(s.lstrip('#')) - 1
            else:
                raise TableError('column not found: %r' % s)
    else:
        raise TableError('bad column selector')
    if idx < 0 or idx >= len(headers):
        raise TableError('column out of range: %r' % (spec,))
    return idx


def resolve_row(table, row=None, row_key=None):
    """Resolve a 1-based data row number or a {column: value} key to a 0-based index."""
    n = table['n_rows']
    if row_key is not None:
        if not isinstance(row_key, dict) or not row_key:
            raise TableError('row_key must be a non-empty object')
        conds = [(resolve_column(table, k), _norm(_cell(v))) for k, v in row_key.items()]
        hits = [i for i, r in enumerate(table['rows'])
                if all(_norm(r[c]) == v for c, v in conds)]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise TableError('row_key matched no row')
        raise TableError('row_key matched %d rows' % len(hits))
    if row is None:
        raise TableError('selection needs row or row_key')
    if isinstance(row, bool):
        raise TableError('row must be a 1-based integer')
    if not isinstance(row, int):
        try:
            row = int(str(row).strip())
        except Exception:
            raise TableError('row must be a 1-based integer')
    if row < 1 or row > n:
        raise TableError('row out of range: %d (table has %d data rows)' % (row, n))
    return row - 1
