"""Extended material readers and case-metadata helpers (stdlib only).

Base readers for CSV/TSV/JSON/XLSX live in tables.py. This module adds:
- case.json metadata/contract extraction regardless of key nesting,
- material discovery across the input dir, case directory and work extracted dirs,
- recursive JSON -> tables/series extraction,
- XLSX header-row selection and whitespace/Markdown table parsing,
- MATLAB .m matrix literals and MAT v5/v6/v7 numeric arrays,
- best-effort PDF/DOCX/IPYNB text extraction,
- zip archive extraction into the work directory.

Offline and deterministic; only extract_zip writes files (into workdir/extracted).
"""
from __future__ import annotations

import csv
import json
import math
import re
import struct
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

import tables as T

TABLE_SUFFIXES = ('.csv', '.tsv', '.dat', '.json', '.xlsx', '.xlsm', '.mat')
TEXT_SUFFIXES = ('.txt', '.md', '.markdown', '.log', '.tex', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.m', '.r', '.py', '.jsonl')
PDF_SUFFIXES = ('.pdf',)
DOC_SUFFIXES = ('.docx',)
IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.gif', '.webp')
ZIP_SUFFIXES = ('.zip',)
LEGACY_TABLE_SUFFIXES = ('.xls', '.ods')
KNOWN_SUFFIXES = TABLE_SUFFIXES + TEXT_SUFFIXES + PDF_SUFFIXES + DOC_SUFFIXES + IMAGE_SUFFIXES + ZIP_SUFFIXES + LEGACY_TABLE_SUFFIXES + ('.ipynb',)
SKIP_NAMES = {'task.md', 'result.json', 'report.md', 'evidence.json', 'agent_notes.json', 'supplement.json',
              'conversions.json', 'provenance.md', 'baseline.json', 'demo_summary.json', 'truth.json'}
MAX_FILE_BYTES = 60 * 1024 * 1024
MAX_ROWS = 200000
MAX_COLS = 400

CASE_ID_KEYS = ('case_id', 'caseId', 'caseID', 'case_no', 'task_id', 'id', 'name')
TASK_KEY_HINTS = ('task', 'prompt', 'instruction', 'requirement', 'question', 'description', 'objective',
                  'goal', 'background', 'scenario', 'context', 'title', 'note', 'rubric', 'criteria',
                  'deliverable', 'output', 'ask', 'constraint')
CONTRACT_KEYS = ('output_contract', 'outputcontract', 'required_fields', 'required_outputs', 'output_fields',
                 'result_fields', 'deliverables_schema')
REF_SUFFIXES = ('csv', 'tsv', 'dat', 'txt', 'json', 'xlsx', 'xlsm', 'mat', 'm', 'pdf', 'docx', 'png', 'jpg',
                'jpeg', 'tif', 'tiff', 'zip', 'xls', 'ods', 'ipynb', 'md')
REF_RE = re.compile(r'[A-Za-z0-9_.\-/]+\.(?:' + '|'.join(REF_SUFFIXES) + r')(?![A-Za-z0-9_])', re.I)


def _iter_kv(obj, path=''):
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = path + '/' + str(k)
            yield p, str(k), v
            yield from _iter_kv(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_kv(v, path + '/%d' % i)


def _iter_strings(obj, path=''):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(v, path + '/' + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_strings(v, path + '/%d' % i)
    elif isinstance(obj, str):
        yield path, obj


def read_json_any(path):
    raw = Path(path).read_bytes()
    for enc in ('utf-8-sig', 'utf-16', 'gb18030', 'latin-1'):
        try:
            return json.loads(raw.decode(enc))
        except Exception:
            continue
    raise ValueError('not valid JSON: ' + Path(path).name)


def _contract_from_value(v):
    names = []
    if isinstance(v, str):
        s = v.strip()
        parts = re.split(r'[\n,，;；、]+', s) if ('\n' in s or ',' in s or '，' in s or '、' in s or ';' in s) else [s]
        for part in parts:
            part = part.strip().strip('`"\' ')
            toks = re.findall(r'[A-Za-z_][A-Za-z0-9_]{1,60}|[\u4e00-\u9fff]{2,12}', part)
            names.extend(toks or ([part] if part else []))
    elif isinstance(v, list):
        for item in v:
            if isinstance(item, str):
                names.append(item.strip())
            elif isinstance(item, dict):
                hit = None
                for k in ('field', 'name', 'key', 'id', 'title'):
                    if isinstance(item.get(k), str) and item[k].strip():
                        hit = item[k].strip()
                        break
                if hit:
                    names.append(hit)
                else:
                    names.extend(str(x) for x in item.keys())
    elif isinstance(v, dict):
        meta = {'type', 'title', 'description', 'desc', 'notes', 'note', 'version', 'schema_version',
                'example', 'examples', 'additionalproperties', 'required', 'properties', 'items', 'schema',
                'fields', 'required_fields', 'output_fields', 'keys'}
        handled = False
        if 'properties' in v and isinstance(v['properties'], dict):
            req = [k for k in (v.get('required') or []) if isinstance(k, str)]
            names.extend(req)
            for k in v['properties'].keys():
                if str(k) not in names:
                    names.append(str(k))
            handled = True
        for key in ('fields', 'required_fields', 'output_fields', 'required', 'keys', 'schema', 'items', 'outputs'):
            if key in v:
                sub = _contract_from_value(v[key])
                if sub:
                    names.extend(sub)
                    handled = True
        if not handled:
            for k in v.keys():
                if str(k).lower() not in meta:
                    names.append(str(k))
    out, seen = [], set()
    for n in names:
        s = str(n).strip().strip('`"\' ')
        if s and len(s) <= 80 and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def extract_case_info(case, case_path):
    """Pull id/title/task text/referenced files/contract fields out of any case.json shape."""
    case_path = Path(case_path)
    info = {'case_id': None, 'title': None, 'task_texts': [], 'task_text': '', 'referenced': [],
            'contract_raw': None, 'contract_source': None, 'contract_fields': [], 'options_raw': None}
    if isinstance(case, dict):
        for k in CASE_ID_KEYS:
            v = case.get(k)
            if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                info['case_id'] = str(v).strip()
                break
        if info['case_id'] is None:
            for k in ('case', 'meta', 'metadata', 'task', 'input', 'info'):
                sub = case.get(k)
                if isinstance(sub, dict):
                    for kk in CASE_ID_KEYS:
                        v = sub.get(kk)
                        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                            info['case_id'] = str(v).strip()
                            break
                    if info['case_id']:
                        break
        for k in ('title', 'title_en', 'title_zh', 'name', 'case_title'):
            if isinstance(case.get(k), str) and case[k].strip():
                info['title'] = case[k].strip()[:200]
                break
    if not info['case_id']:
        info['case_id'] = case_path.stem or 'unknown-case'
    tasks, refs = [], []
    for path, key, val in _iter_kv(case):
        kl = key.lower()
        if isinstance(val, str):
            s = val.strip()
            if len(s) >= 12 and any(h in kl for h in TASK_KEY_HINTS) and s not in tasks:
                tasks.append(s)
            for m in REF_RE.finditer(s):
                tok = m.group(0).lstrip('./')
                if tok not in refs:
                    refs.append(tok)
        if info['contract_raw'] is None and any(k2 in kl for k2 in CONTRACT_KEYS) and isinstance(val, (dict, list, str)):
            info['contract_raw'] = val
            info['contract_source'] = path
    if info['contract_raw'] is None:
        for path, key, val in _iter_kv(case):
            if 'contract' in key.lower() and isinstance(val, (dict, list, str)):
                info['contract_raw'] = val
                info['contract_source'] = path
                break
    if info['contract_raw'] is not None:
        info['contract_fields'] = _contract_from_value(info['contract_raw'])
    if not tasks and isinstance(case, dict):
        for k, v in case.items():
            if isinstance(v, str) and len(v.strip()) >= 40:
                tasks.append(v.strip())
    info['task_texts'] = tasks[:10]
    info['task_text'] = '\n\n'.join(tasks)[:24000]
    info['referenced'] = refs[:80]
    if isinstance(case, dict):
        for k in ('options', 'analysis_options', 'config', 'settings'):
            if isinstance(case.get(k), dict):
                info['options_raw'] = case[k]
                break
    return info


def resolve_declared(refs, bases):
    out = []
    for ref in refs:
        t = str(ref).strip().replace('\\', '/').lstrip('./')
        if not t:
            continue
        cands = []
        for b in bases:
            if not b:
                continue
            b = Path(b)
            cands.append(b / t)
            if b.name and t.startswith(b.name + '/'):
                cands.append(b.parent / t)
        cands.append(Path(t))
        for c in cands:
            try:
                if c.is_file():
                    rp = c.resolve()
                    if rp not in out:
                        out.append(rp)
                    break
            except OSError:
                continue
    return out


def discover_files(info, case_path, extra_dirs=None, exclude_dirs=None, limit=800):
    """Declared files first, then every known-suffix file under the input/case/work dirs."""
    case_path = Path(case_path).resolve() if case_path else None
    bases = [Path('/input')]
    bases.append(case_path.parent if case_path is not None else Path('/app/work'))
    for d in extra_dirs or []:
        if d:
            bases.append(Path(d))
    exclusions = []
    for d in exclude_dirs or []:
        if d:
            try:
                exclusions.append(Path(d).resolve())
            except OSError:
                pass
    found, seen = [], set()

    def add(p):
        try:
            rp = p.resolve()
        except OSError:
            return
        if rp in seen or rp == case_path or not rp.is_file():
            return
        if any(rp == ex or ex in rp.parents for ex in exclusions):
            return
        if rp.name.startswith('~$') or rp.name.startswith('.') or rp.name.lower() in SKIP_NAMES:
            return
        if any(part in ('__pycache__', '.git') for part in rp.parts):
            return
        seen.add(rp)
        found.append(rp)

    for p in resolve_declared(info.get('referenced', []), bases):
        add(p)
    scan = ([case_path.parent] if case_path is not None else []) + [Path(b) for b in bases if Path(b).is_dir()]
    seen_dirs = set()
    for d in scan:
        try:
            key = str(d.resolve())
        except OSError:
            continue
        if key in seen_dirs:
            continue
        seen_dirs.add(key)
        try:
            entries = sorted(d.rglob('*'), key=lambda x: x.as_posix())
        except OSError:
            entries = []
        for p in entries:
            if len(found) >= limit:
                break
            if p.suffix.lower() in KNOWN_SUFFIXES:
                add(p)
    return found[:limit]


def label_paths(paths):
    """Stable short labels for tables/evidence; disambiguate duplicate basenames."""
    paths = list(paths)
    counts = {}
    for p in paths:
        counts[p.name] = counts.get(p.name, 0) + 1
    out, used = {}, {}
    for p in paths:
        lab = (p.parent.name + '/' + p.name) if counts[p.name] > 1 else p.name
        if lab in used:
            used[lab] += 1
            lab = '%s#%d' % (lab, used[lab])
        else:
            used[lab] = 1
        out[p] = lab
    return out


def extract_zip(path, workdir, max_entries=400, max_entry=20 * 1024 * 1024, max_total=100 * 1024 * 1024):
    """Extract supported data files from a zip into workdir/extracted/_zip_<name>/."""
    path = Path(path)
    safe_stem = re.sub(r'[^A-Za-z0-9_.-]+', '_', path.stem)[:80] or 'archive'
    outdir = Path(workdir) / 'extracted' / ('_zip_' + safe_stem)
    outdir.mkdir(parents=True, exist_ok=True)
    extracted, notes, total = [], [], 0
    allowed = set(KNOWN_SUFFIXES) | {'.ipynb'}
    try:
        with zipfile.ZipFile(path) as z:
            for info in sorted(z.infolist(), key=lambda i: i.filename)[:max_entries]:
                n = info.filename.replace('\\', '/')
                if info.is_dir() or n.startswith('__MACOSX/') or '/.' in n:
                    continue
                suf = Path(n).suffix.lower()
                if suf not in allowed:
                    continue
                if info.file_size <= 0 or info.file_size > max_entry:
                    if info.file_size > max_entry:
                        notes.append('zip entry skipped (too large): ' + n[:120])
                    continue
                if total + info.file_size > max_total:
                    notes.append('zip extraction stopped at total size cap')
                    break
                rel = re.sub(r'[^A-Za-z0-9_.\-/]+', '_', n).lstrip('/')
                if '..' in rel.split('/') or not rel:
                    continue
                dest = outdir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src:
                    data = src.read(max_entry + 1)
                if len(data) > max_entry:
                    notes.append('zip entry skipped (too large): ' + n[:120])
                    continue
                dest.write_bytes(data)
                total += len(data)
                extracted.append(dest)
    except Exception as exc:
        notes.append('zip read error: %s: %s' % (type(exc).__name__, str(exc)[:120]))
    return outdir, extracted, notes


def _split_line(line, delim):
    if delim == '\t':
        return [c.strip() for c in line.rstrip('\r\n').split('\t')]
    try:
        return [c.strip() for c in next(csv.reader([line], delimiter=delim))]
    except Exception:
        return [c.strip() for c in line.split(delim)]


def smart_csv_tables(path):
    """CSV/TSV/DAT reader that tolerates preamble lines and picks the widest header row."""
    path = Path(path)
    text = path.read_text('utf-8-sig', errors='replace')
    lines = text.splitlines()
    notes, cand = [], []
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        if ln.lstrip().startswith('#'):
            if len(notes) < 8:
                notes.append('comment L%d: %s' % (i, ln.strip()[:160]))
            continue
        cand.append((i, ln))
    if not cand:
        raise ValueError('empty table (no data lines): ' + path.name)
    head = cand[:80]
    counts = {d: sum(ln.count(d) for _i, ln in head) for d in (',', ';', '\t', '|')}
    delim = max(counts, key=lambda d: counts[d]) if counts else ','
    if not counts.get(delim):
        raise ValueError('no delimiter found (not a delimited table): ' + path.name)
    widths = [(i, len(_split_line(ln, delim)), ln) for i, ln in cand[:30]]
    maxw = max(w for _i, w, _l in widths)
    if maxw < 2:
        raise ValueError('single-column delimited file: ' + path.name)
    header_line, header_txt = next((i, ln) for i, w, ln in widths if w >= maxw)
    header = T._dedupe(_split_line(header_txt, delim))
    recs = []
    for i, ln in cand:
        if i <= header_line:
            continue
        cells = _split_line(ln, delim)
        if len(cells) < len(header):
            cells += [''] * (len(header) - len(cells))
        rec = {c: (cells[j] if j < len(cells) else '') for j, c in enumerate(header)}
        rec['_row'] = i
        recs.append(rec)
        if len(recs) >= MAX_ROWS:
            notes.append('row cap %d reached' % MAX_ROWS)
            break
    if not recs:
        raise ValueError('header only, no data rows: ' + path.name)
    # keep pre-header lines that carried a unit hint
    for i, ln in cand:
        if i < header_line and re.search(r'\(\s*[a-zA-Z\u00b0\u00b5%\u4e00-\u9fff]+\s*\)', ln):
            notes.append('pre-header L%d: %s' % (i, ln.strip()[:160]))
    return [T._table_from_dicts(path.name, None, path.suffix.lower().lstrip('.') or 'csv', recs, header, header_line, notes)]


def _xlsx_cell_is_num(c):
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        return True
    val, _u = T.parse_number(c)
    return val is not None


def _xlsx_header_like(cells):
    nz = [c for c in cells if str(c).strip() != '']
    if len(nz) < 2:
        return False
    non_text = sum(1 for c in nz if _xlsx_cell_is_num(c))
    if non_text > len(nz) * 0.4:
        return False
    return len(set(str(c).strip() for c in nz)) >= max(2, len(nz) - 1)


def _xlsx_row_numericish(cells):
    nz = [c for c in cells if str(c).strip() != '']
    if not nz:
        return False
    return sum(1 for c in nz if _xlsx_cell_is_num(c)) >= max(1, len(nz) // 2)


def xlsx_smart_tables(path):
    """XLSX reader that skips title/preamble rows, splits stacked tables on blank-row gaps, keeps physical rows."""
    path = Path(path)
    tables = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if 'xl/sharedStrings.xml' in names:
            sroot = ET.fromstring(z.read('xl/sharedStrings.xml'))
            for si in sroot.findall(T._NS_MAIN + 'si'):
                shared.append(''.join(t.text or '' for t in si.iter(T._NS_MAIN + 't')))
        rels = {}
        if 'xl/_rels/workbook.xml.rels' in names:
            for rel in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')):
                rels[rel.attrib.get('Id')] = rel.attrib.get('Target', '')
        sheets = []
        if 'xl/workbook.xml' in names:
            wroot = ET.fromstring(z.read('xl/workbook.xml'))
            for sh in wroot.iter(T._NS_MAIN + 'sheet'):
                tgt = rels.get(sh.attrib.get(T._NS_REL + 'id'), '')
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
            matrix = T._xlsx_sheet_rows(z.read(target), shared)
            nonempty = [(rnum, cells) for rnum, cells in matrix if any(str(c).strip() for c in cells)]
            if not nonempty:
                continue
            notes = []
            best_idx, best_score = 0, None
            for idx, (rnum, cells) in enumerate(nonempty[:12]):
                nz = [c for c in cells if str(c).strip() != '']
                width = len(nz)
                if width == 0:
                    continue
                non_text = 0
                for c in nz:
                    if _xlsx_cell_is_num(c):
                        non_text += 1
                text_frac = 1.0 - non_text / float(width)
                nxt_num = 0
                if idx + 1 < len(nonempty):
                    for c in nonempty[idx + 1][1]:
                        if str(c).strip() != '':
                            val, _u = T.parse_number(c)
                            if val is not None:
                                nxt_num += 1
                score = width * 2.0 + text_frac * 3.0 + (1.0 if width >= 2 else 0.0) + (0.5 if nxt_num >= 1 else 0.0) - idx * 0.05
                if best_score is None or score > best_score:
                    best_score, best_idx = score, idx
            for idx, (rnum, cells) in enumerate(nonempty[:12]):
                nz0 = [c for c in cells if str(c).strip() != '']
                if len(nz0) < 2 or not _xlsx_header_like(cells):
                    continue
                if idx + 1 < len(nonempty) and _xlsx_row_numericish(nonempty[idx + 1][1]):
                    best_idx = idx
                    break
            hrnum, hcells = nonempty[best_idx]
            for rnum, cells in nonempty[:best_idx]:
                txt = ' | '.join(str(c).strip() for c in cells if str(c).strip())
                if txt:
                    notes.append('pre-header row %d: %s' % (rnum, txt[:180]))
            blocks = []
            cur_hnum, cur_hcells, cur_rows, prev_rnum = hrnum, hcells, [], hrnum
            rest = nonempty[best_idx + 1:]
            for ri, (rnum, cells) in enumerate(rest):
                if not any(str(c).strip() for c in cells):
                    continue
                gap = rnum > prev_rnum + 1
                nxt_cells = rest[ri + 1][1] if ri + 1 < len(rest) else None
                nz = [c for c in cells if str(c).strip() != '']
                text_only = all(not _xlsx_cell_is_num(c) for c in nz)
                same_hdr = [str(c).strip() for c in cells] == [str(c).strip() for c in cur_hcells]
                new_header = False
                if nxt_cells is not None and len(nz) >= 2 and _xlsx_row_numericish(nxt_cells):
                    if same_hdr:
                        new_header = True
                    elif (gap or (cur_rows and _xlsx_row_numericish(cur_rows[-1][1]))) and text_only and _xlsx_header_like(cells):
                        new_header = True
                if new_header:
                    blocks.append((cur_hnum, cur_hcells, cur_rows))
                    cur_hnum, cur_hcells, cur_rows = rnum, cells, []
                    prev_rnum = rnum
                    continue
                cur_rows.append((rnum, cells))
                prev_rnum = rnum
                if len(cur_rows) >= MAX_ROWS:
                    notes.append('row cap %d reached' % MAX_ROWS)
                    break
            if cur_rows or not blocks:
                blocks.append((cur_hnum, cur_hcells, cur_rows))
            for bi, (bhnum, bhcells, body) in enumerate(blocks):
                if not body and bi > 0:
                    notes.append('sheet %s block at row %d has header only; skipped' % (sname, bhnum))
                    continue
                raw_hdr = [str(c).strip() if str(c).strip() != '' else ('col_%d' % (j + 1)) for j, c in enumerate(bhcells)][:MAX_COLS]
                header = T._dedupe(raw_hdr)
                bnotes = list(notes)
                if bi > 0:
                    bnotes.append('stacked table #%d on the same sheet starting row %d (split at blank row / repeated header)' % (bi + 1, bhnum))
                recs = []
                for rnum, cells in body:
                    rec = {c: (cells[j] if j < len(cells) else '') for j, c in enumerate(header)}
                    rec['_row'] = rnum
                    recs.append(rec)
                for c in header:
                    cl = c.lower()
                    if any(w in cl for w in ('date', 'day', '日期')) and recs:
                        vals = []
                        for rec in recs[:50]:
                            val, _u = T.parse_number(rec.get(c))
                            if val is not None:
                                vals.append(val)
                        if vals and all(20000 <= val <= 80000 for val in vals):
                            bnotes.append('column %r looks like Excel date serials (kept numeric, not converted)' % c)
                tag = sname if bi == 0 else '%s#%d' % (sname, bi + 1)
                if recs:
                    tables.append(T._table_from_dicts(path.name, tag, 'xlsx', recs, header, bhnum, bnotes))
                elif bi == 0:
                    bnotes.append('sheet %s has header only (no data rows)' % sname)
    if not tables:
        raise ValueError('no readable data rows in xlsx: ' + path.name)
    return tables


def _is_num_tok(s):
    s = str(s).strip()
    if not s:
        return False
    val, _u = T.parse_number(s)
    return val is not None


def _split_ws(line):
    s = line.strip()
    if '\t' in s:
        return [c.strip() for c in s.split('\t') if c.strip() != '']
    if ',' in s and s.count(',') >= max(1, s.count(' ') // 2):
        parts = [c.strip() for c in s.split(',')]
        trimmed = [c for c in parts if c != '']
        return trimmed or parts
    if ';' in s and s.count(';') >= 2 and ' ' not in s.strip(';'):
        return [c.strip() for c in s.split(';') if c.strip() != '']
    return [c for c in re.split(r'\s+', s) if c]


def text_tables(text, source, suffix='txt'):
    """Markdown pipe tables and whitespace-aligned numeric blocks from any text."""
    lines = text.splitlines()
    tables = []
    i = 0
    while i < len(lines) - 1:
        ln = lines[i].strip()
        nxt = lines[i + 1].strip()
        if '|' in ln and '-' in nxt and re.match(r'^[\s|:\-]+$', nxt):
            hdr = T._dedupe([c.strip() for c in ln.strip('|').split('|')])
            rows = []
            j = i + 2
            while j < len(lines) and '|' in lines[j]:
                cells = [c.strip() for c in lines[j].strip().strip('|').split('|')]
                if len(cells) < len(hdr):
                    cells += [''] * (len(hdr) - len(cells))
                rec = {hdr[k]: cells[k] for k in range(len(hdr))}
                rec['_row'] = j + 1
                rows.append(rec)
                j += 1
            if rows and len(hdr) >= 2:
                tables.append(T._table_from_dicts(source, 'md@L%d' % (i + 1), 'markdown', rows, hdr, i + 1))
            i = j
            continue
        i += 1
    block, start = [], None

    def flush():
        nonlocal block, start
        cur, cur_start = block, start
        block, start = [], None
        if len(cur) < 2:
            return
        widths = {}
        for _ln_no, cells in cur:
            widths[len(cells)] = widths.get(len(cells), 0) + 1
        width = max(widths, key=lambda w: (widths[w], -abs(w - 2)))
        rows_cells = [(ln_no, cells) for ln_no, cells in cur if len(cells) == width]
        if len(rows_cells) < 2 or width < 2:
            return
        header = None
        if cur_start is not None:
            k = cur_start - 2
            while k >= 0:
                cand = lines[k].strip()
                if not cand:
                    k -= 1
                    continue
                cand = cand.lstrip('#').strip()
                hcells = _split_ws(cand)
                if len(hcells) == width and not all(_is_num_tok(c) for c in hcells):
                    header = hcells
                break
        if header:
            cols = T._dedupe(header)
        elif width == 2:
            cols = ['x', 'value']
        elif not all(_is_num_tok(cells[0]) for _l, cells in rows_cells[:5]):
            cols = ['c%d' % (k + 1) for k in range(width)]
        else:
            cols = ['x'] + ['v%d' % k for k in range(2, width + 1)]
        recs = []
        for ln_no, cells in rows_cells:
            rec = {c: (cells[k] if k < len(cells) else '') for k, c in enumerate(cols)}
            rec['_row'] = ln_no
            recs.append(rec)
        notes = ['whitespace numeric block, lines %d-%d' % (rows_cells[0][0], rows_cells[-1][0])]
        tables.append(T._table_from_dicts(source, 'block@L%d' % rows_cells[0][0], suffix, recs, cols, None, notes))

    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith('#') or s.startswith('|'):
            flush()
            continue
        cells = _split_ws(s)
        num = sum(1 for c in cells if _is_num_tok(c))
        if len(cells) >= 2 and num >= max(2, int(math.ceil(len(cells) * 0.5))):
            if not block:
                start = idx
            block.append((idx, cells))
        else:
            flush()
    flush()
    return tables[:30]


MAT_NUM = re.compile(r'[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?')


def _matrix_table_from_rows(source, sheet, rows, fmt, name='var', notes=None):
    """Build a table from a numeric matrix (rows of values); no header info."""
    width = max(len(r) for r in rows)
    if width < 1 or width > MAX_COLS or not rows:
        return None
    first = [r[0] for r in rows]
    is_axis = len(first) >= 2 and all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in first) and \
        all(first[i] < first[i + 1] for i in range(len(first) - 1))
    if width == 1:
        cols = ['value']
        recs = [{'value': r[0], '_row': i + 1} for i, r in enumerate(rows[:MAX_ROWS])]
    elif is_axis:
        cols = ['x'] + ['%s_%03d' % (name, j) for j in range(1, width)]
        recs = []
        for i, r in enumerate(rows[:MAX_ROWS]):
            rec = {'x': r[0], '_row': i + 1}
            for j in range(1, width):
                rec[cols[j]] = r[j] if j < len(r) else None
            recs.append(rec)
    else:
        cols = ['%s_%03d' % (name, j + 1) for j in range(width)]
        recs = []
        for i, r in enumerate(rows[:MAX_ROWS]):
            rec = {'_row': i + 1}
            for j, c in enumerate(cols):
                rec[c] = r[j] if j < len(r) else None
            recs.append(rec)
    return T._table_from_dicts(source, sheet, fmt, recs, T._dedupe(cols), None, notes or [])


def matlab_m_tables(text, source):
    """Numeric matrix literals assigned in MATLAB .m source (name = [ ... ];)."""
    tables, notes = [], []
    joined = re.sub(r'\.\.\.[ \t]*(?:\r?\n)[ \t]*', ' ', text)
    for m in re.finditer(r'(?m)^[ \t]*([A-Za-z_]\w*)\s*=\s*(\[[^\]]*\]|[^;\n]+)', joined):
        name, rhs = m.group(1), m.group(2).strip()
        if not rhs.startswith('['):
            continue
        body = rhs[1:-1] if rhs.endswith(']') else rhs[1:]
        rows = []
        for rt in re.split(r'[;\n]+', body):
            nums = [float(x) for x in MAT_NUM.findall(rt.split('%')[0])]
            if nums:
                rows.append(nums)
        if len(rows) < 2 or len(rows) > MAX_ROWS:
            continue
        width = max(len(r) for r in rows)
        if width > MAX_COLS:
            notes.append('matrix %s has %d columns (> cap); skipped' % (name, width))
            continue
        mat_name = re.sub(r'[^A-Za-z0-9_]+', '_', name)[:24] or 'var'
        tbl = _matrix_table_from_rows(source, 'matlab:%s' % name, rows, 'matlab', name=mat_name,
                                      notes=['MATLAB matrix literal %r (%dx%d); units/axis not assumed' % (name, len(rows), width)])
        if tbl:
            tables.append(tbl)
        if len(tables) >= 20:
            break
    return tables


MI_FMT = {1: 'b', 2: 'B', 3: 'h', 4: 'H', 5: 'i', 6: 'I', 7: 'f', 9: 'd', 12: 'q', 13: 'Q'}


def _parse_mat_elements(data, endian):
    out, pos, n = [], 0, len(data)
    while pos + 8 <= n:
        t = struct.unpack(endian + 'I', data[pos:pos + 4])[0]
        if (t >> 16) != 0:
            if endian == '<':
                typ, size = t & 0xFFFF, t >> 16
            else:
                typ, size = t >> 16, t & 0xFFFF
            if size > 4:
                break
            out.append((typ, data[pos + 4:pos + 4 + size]))
            pos += 8
            continue
        nb = struct.unpack(endian + 'I', data[pos + 4:pos + 8])[0]
        if pos + 8 + nb > n:
            break
        out.append((t, data[pos + 8:pos + 8 + nb]))
        pos += 8 + nb + ((8 - (nb % 8)) % 8)
    return out


def _mat_tables_from_payload(payload, endian, source):
    subs = _parse_mat_elements(payload, endian)
    if not subs:
        return []
    flags_t, flags_p = subs[0]
    if len(flags_p) < 8:
        return []
    f0, _f1 = struct.unpack(endian + 'II', flags_p[:8])
    mclass = f0 & 0xFF
    if mclass not in (6, 7, 11, 12, 13, 14, 15):  # numeric/object classes only, skip cell/struct/char
        return []
    idx, dims, name = 1, None, ''
    if idx < len(subs) and subs[idx][0] in (5, 6):
        p = subs[idx][1]
        cnt = len(p) // 4
        if cnt >= 2:
            dims = list(struct.unpack(endian + ('i' if subs[idx][0] == 5 else 'I') * cnt, p[:4 * cnt]))
            idx += 1
    if idx < len(subs) and subs[idx][0] in (1, 2, 4):
        try:
            name = subs[idx][1].split(b'\x00')[0].decode('utf-8', errors='replace')
        except Exception:
            name = ''
        idx += 1
    if dims is None or idx >= len(subs):
        return []
    rtype, rpay = subs[idx]
    if rtype not in MI_FMT:
        return []
    fmt = MI_FMT[rtype]
    isz = struct.calcsize(fmt)
    cnt = len(rpay) // isz
    vals = struct.unpack(endian + fmt * cnt, rpay[:isz * cnt])
    rows_n, cols_n = int(dims[0]), int(dims[1]) if len(dims) > 1 else 1
    if rows_n <= 0 or cols_n <= 0 or rows_n * cols_n > cnt:
        return []
    if rows_n > MAX_ROWS or cols_n > MAX_COLS:
        # transpose if that helps
        if cols_n <= MAX_ROWS and rows_n <= MAX_COLS:
            rows_m = []
            for c in range(cols_n):
                rows_m.append([float(vals[r + c * rows_n]) for r in range(rows_n)])
            rows_n, cols_n = cols_n, rows_n
            mat = rows_m
        else:
            return []
    else:
        mat = [[float(vals[r + c * rows_n]) for c in range(cols_n)] for r in range(rows_n)]
    mat_name = re.sub(r'[^A-Za-z0-9_]+', '_', name)[:24] or 'var'
    if rows_n == 1:
        tbl = _matrix_table_from_rows(source, 'mat:%s' % (name or 'var'), [[v] for v in mat[0]], 'mat', name=mat_name,
                                      notes=['MAT v5 array %r is a row vector; stored as one series' % (name or 'var')])
    elif cols_n <= 400 and rows_n > 400:
        tbl = _matrix_table_from_rows(source, 'mat:%s' % (name or 'var'), mat, 'mat', name=mat_name,
                                      notes=['MAT v5 array %r (%dx%d, column-major read)' % (name or 'var', rows_n, cols_n)])
    elif rows_n > 400 and cols_n > 400:
        tbl = _matrix_table_from_rows(source, 'mat:%s' % (name or 'var'), mat[:400], 'mat', name=mat_name,
                                      notes=['MAT v5 array %r truncated to first 400 rows' % (name or 'var')])
    else:
        tbl = _matrix_table_from_rows(source, 'mat:%s' % (name or 'var'), mat, 'mat', name=mat_name,
                                      notes=['MAT v5 array %r (%dx%d, column-major read)' % (name or 'var', rows_n, cols_n)])
    return [tbl] if tbl else []


def _scipy_mat_tables(path, source):
    try:
        import scipy.io as sio  # type: ignore
    except Exception:
        return []
    try:
        mat = sio.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except Exception:
        return []
    out = []
    for key in sorted(mat.keys()):
        if key.startswith('__'):
            continue
        val = mat[key]
        try:
            arr = val.tolist() if hasattr(val, 'tolist') else val
            if not isinstance(arr, list):
                continue
            rows = arr if isinstance(arr[0], list) else [[v] for v in arr]
            rows = [[float(v) if isinstance(v, (int, float)) else v for v in r] for r in rows]
            tbl = _matrix_table_from_rows(source, 'mat:%s' % key, rows[:MAX_ROWS], 'mat', name=re.sub(r'[^A-Za-z0-9_]+', '_', key)[:24] or 'var',
                                          notes=['MAT array %r read via scipy' % key])
            if tbl:
                out.append(tbl)
        except Exception:
            continue
    return out[:80]


def mat_tables(path):
    """Numeric arrays from MAT v4/v5/v6/v7 (zlib) and optional v7.3/HDF5 via scipy if installed."""
    path = Path(path)
    raw = path.read_bytes()
    head = raw[:128]
    if b'MATLAB 7.3' in head or raw[:8] == b'\x89HDF\r\n\x1a\n':
        return _scipy_mat_tables(path, path.name)
    if b'MATLAB 5.0 MAT-file' not in head and b'MATLAB 5.0' not in head[:64]:
        tabs = _scipy_mat_tables(path, path.name)
        if tabs:
            return tabs
        raise ValueError('not a MAT v5/v6/v7 file (header mismatch): ' + path.name)
    endian = '<' if raw[126:128] == b'IM' else '>'
    tables = []
    for typ, payload in _parse_mat_elements(raw[128:], endian):
        try:
            if typ == 15:
                inner = zlib.decompress(payload)
                for t2, p2 in _parse_mat_elements(inner, endian):
                    if t2 == 14:
                        tables.extend(_mat_tables_from_payload(p2, endian, path.name))
            elif typ == 14:
                tables.extend(_mat_tables_from_payload(payload, endian, path.name))
        except Exception:
            continue
        if len(tables) >= 80:
            break
    if not tables:
        tables = _scipy_mat_tables(path, path.name)
    return tables[:80]


def _pdf_unescape(s):
    s = re.sub(r'\\([nrtbf])', lambda m: {'n': '\n', 'r': '\r', 't': '\t', 'b': '', 'f': ''}[m.group(1)], s)
    s = re.sub(r'\\([()\\])', r'\1', s)
    s = re.sub(r'\\([0-7]{1,3})', lambda m: chr(int(m.group(1), 8)), s)
    return s


def _pdf_stream_text(data):
    s = data.decode('latin-1', errors='replace')
    out = []
    for block in re.findall(r'BT(.*?)ET', s, re.S):
        for m in re.finditer(r'\((?:\\.|[^\\()])*\)|<([0-9A-Fa-f\s]{4,})>', block):
            if m.group(1) is not None:
                try:
                    raw = bytes.fromhex(re.sub(r'\s+', '', m.group(1)))
                    txt = raw.decode('utf-16-be', errors='replace') if raw[:2] == b'\xfe\xff' else raw.decode('latin-1', errors='replace')
                    out.append(txt)
                except Exception:
                    pass
            else:
                out.append(_pdf_unescape(m.group(0)[1:-1]))
    return ' '.join(x.strip() for x in out if x.strip()).strip()


def pdf_text(path):
    """Best-effort PDF text: optional pypdf/PyPDF2/fitz first, then stdlib stream scan."""
    path = Path(path)
    for mod in ('pypdf', 'PyPDF2'):
        try:
            m = __import__(mod)
            reader = m.PdfReader(str(path))
            parts = []
            for page in list(reader.pages)[:120]:
                try:
                    parts.append(page.extract_text() or '')
                except Exception:
                    continue
            text = '\n'.join(parts).strip()
            if text:
                return text[:400000], mod
        except Exception:
            continue
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        text = '\n'.join(page.get_text() for page in list(doc)[:120]).strip()
        if text:
            return text[:400000], 'fitz'
    except Exception:
        pass
    raw = path.read_bytes()[:48 * 1024 * 1024]
    pieces = []
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, re.S):
        blob = m.group(1)
        data = None
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                data = zlib.decompress(blob, wbits)
                break
            except Exception:
                data = None
        if data is None:
            if b'BT' in blob and b'ET' in blob:
                data = blob
            else:
                continue
        if b'BT' not in data:
            continue
        txt = _pdf_stream_text(data)
        if txt:
            pieces.append(txt)
        if sum(len(p) for p in pieces) > 400000:
            break
    text = '\n'.join(pieces)
    return text[:400000], ('builtin_stream_scan' if text.strip() else 'none')


def docx_text(path):
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        if 'word/document.xml' not in z.namelist():
            return ''
        root = ET.fromstring(z.read('word/document.xml'))
    ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    lines = []
    for p in root.iter(ns + 'p'):
        txt = ''.join(t.text or '' for t in p.iter(ns + 't'))
        if txt.strip():
            lines.append(txt)
    for tbl in root.iter(ns + 'tbl'):
        rows = []
        for tr in tbl.iter(ns + 'tr'):
            cells = []
            for tc in tr.iter(ns + 'tc'):
                cells.append(' '.join(''.join(t.text or '' for t in p.iter(ns + 't')) for p in tc.iter(ns + 'p')).strip())
            if any(cells):
                rows.append(cells)
        if rows:
            lines.append('')
            for r in rows:
                lines.append(' | '.join(r))
    return '\n'.join(lines)


def ipynb_text(path):
    """Code/markdown/output text from a Jupyter notebook plus parsed JSON object."""
    obj = read_json_any(path)
    lines = []
    for cell in (obj.get('cells') or []) if isinstance(obj, dict) else []:
        if not isinstance(cell, dict):
            continue
        src = cell.get('source')
        src = ''.join(src) if isinstance(src, list) else str(src or '')
        if cell.get('cell_type') == 'markdown':
            lines.extend(src.splitlines())
        elif cell.get('cell_type') == 'code':
            for ln in src.splitlines():
                if ln.strip() and not ln.strip().startswith('#'):
                    lines.append(ln)
            for out in cell.get('outputs') or []:
                if not isinstance(out, dict):
                    continue
                txt = out.get('text')
                if txt is None and isinstance(out.get('data'), dict):
                    txt = out['data'].get('text/plain')
                if isinstance(txt, list):
                    txt = ''.join(txt)
                if txt:
                    lines.extend(str(txt).splitlines())
    return '\n'.join(lines)[:300000], obj


def legacy_pandas_tables(path):
    path = Path(path)
    try:
        import pandas as pd  # type: ignore
    except Exception:
        return [], 'pandas unavailable'
    try:
        sheets = pd.read_excel(str(path), sheet_name=None)
    except Exception as exc:
        return [], '%s: %s' % (type(exc).__name__, str(exc)[:100])
    tables = []
    for sname, df in sheets.items():
        if df is None or df.empty:
            continue
        cols = [str(c) for c in df.columns]
        recs = []
        for i, row in df.iterrows():
            rec = {}
            for c in cols:
                v = row[c]
                if hasattr(v, 'item'):
                    try:
                        v = v.item()
                    except Exception:
                        pass
                if isinstance(v, float) and math.isnan(v):
                    v = ''
                if v is None:
                    v = ''
                rec[c] = v
            rec['_row'] = i + 2 if isinstance(i, int) else len(recs) + 2
            recs.append(rec)
        if recs:
            tables.append(T._table_from_dicts(path.name, str(sname), path.suffix.lower().lstrip('.'), recs,
                                              T._dedupe(cols), 1, ['legacy spreadsheet read via pandas']))
    if not tables:
        return [], 'no sheets'
    return tables, None


def _numeric(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return math.isfinite(float(v))
    if isinstance(v, str):
        val, _u = T.parse_number(v)
        return val is not None
    return False


def _numeric_ratio(vals):
    if not vals:
        return 0.0
    return sum(1 for v in vals if _numeric(v)) / float(len(vals))


def _flatten_record(d, prefix='', depth=0):
    out = {}
    for k, v in d.items():
        key = str(k)
        if key.startswith('_row') or key.startswith('_data_index'):
            continue
        full = prefix + key
        if isinstance(v, dict):
            if depth < 3:
                out.update(_flatten_record(v, full + '/', depth + 1))
            continue
        if isinstance(v, list):
            if 0 < len(v) <= 12 and all(not isinstance(x, (dict, list)) for x in v):
                out[full] = ' | '.join(str(x) for x in v)
            continue
        if v is None:
            out[full] = ''
        elif isinstance(v, bool):
            out[full] = 'TRUE' if v else 'FALSE'
        else:
            out[full] = v
    return out


_X_LIKE = {'x', 't', 'ts', 'time', 'epoch', 'index', 'idx', 'step', 'cycle', 'row',
           'disp', 'displacement', 'deflect', 'deflection', 'extension', 'stroke', 'position', 'pos',
           'strain', 'wavelength', 'wavenumber', 'freq', 'frequency', 'angle', 'dose', 'concentration',
           'conc', 'voltage', 'potential', 'temp', 'temperature', 'depth', 'distance', 'coord', 'coordinate'}


def _strict_monotonic(vals):
    """True when every value parses to a number and the sequence is strictly up or down."""
    nums = []
    for x in vals:
        p = T.parse_number(x)[0]
        if p is None:
            return False
        nums.append(p)
    if len(nums) < 2:
        return False
    return all(a < b for a, b in zip(nums, nums[1:])) or all(a > b for a, b in zip(nums, nums[1:]))


def _array_records_table(records, max_rows, max_cols):
    """Flatten records that carry equal-length numeric arrays (per-trace x/y lists) into one long table.

    Returns (cols, recs) or None when the records do not qualify; scalar metadata is repeated per point
    and label keys such as x_column / y_column are kept out of the data columns.
    """
    if not records:
        return None
    meta_keys = []
    arr_keys = []
    plan = []
    for rec in records:
        if not isinstance(rec, dict):
            return None
        arrays = {}
        for k, v in rec.items():
            ks = str(k)
            if ks.startswith('_') or ks.endswith('_column') or ks.endswith('_columns'):
                continue
            if isinstance(v, list):
                if len(v) < 2 or not all(not isinstance(y, (dict, list)) for y in v) or _numeric_ratio(v) < 0.8:
                    return None
                arrays[ks] = v
            elif isinstance(v, dict):
                return None
            elif ks not in meta_keys:
                meta_keys.append(ks)
        if not arrays:
            return None
        if len(set(len(a) for a in arrays.values())) != 1:
            return None
        for k in arrays:
            if k not in arr_keys:
                arr_keys.append(k)
        plan.append((rec, arrays))
    x_name = None
    for k in arr_keys:
        low = k.lower()
        toks = set(re.split(r'[^a-z0-9]+', low))
        if (low in _X_LIKE or toks & _X_LIKE or low.endswith('_x') or low.endswith('_t')) and \
                all(k in arrays for _r, arrays in plan):
            x_name = k
            break
    if x_name is None:
        x_name = 'x_index'
        val_keys = list(arr_keys)
    else:
        val_keys = [k for k in arr_keys if k != x_name]
    if not val_keys:
        return None
    val_keys = val_keys[:max(1, max_cols - len(meta_keys) - 1)]
    cols = meta_keys + [x_name] + val_keys
    recs = []
    for rec, arrays in plan:
        n = len(next(iter(arrays.values())))
        for i in range(n):
            row = {mk: rec.get(mk, '') for mk in meta_keys}
            xa = arrays.get(x_name)
            row[x_name] = xa[i] if xa is not None else i + 1
            for vk in val_keys:
                va = arrays.get(vk)
                row[vk] = va[i] if (va is not None and i < len(va)) else ''
            row['_row'] = len(recs) + 1
            recs.append(row)
            if len(recs) >= max_rows:
                break
        if len(recs) >= max_rows:
            break
    if not recs:
        return None
    return cols, recs


def deep_json_tables(obj, source, max_tables=100, max_rows=MAX_ROWS, max_cols=MAX_COLS):
    """Recursively turn arbitrary JSON (nested records, columns, matrices, series) into tables."""
    tables, notes = [], []

    def label(path):
        p = str(path).strip('/')
        return p if p else '$'

    def add_table(sheet, cols, recs, fmt='json', header_line=None, note_list=None):
        if not recs or not cols or len(tables) >= max_tables:
            return
        clean_cols = []
        seen = set()
        for c in cols:
            c = str(c)
            if c.startswith('_') or c in seen:
                continue
            seen.add(c)
            clean_cols.append(c)
        clean_cols = clean_cols[:max_cols]
        if not clean_cols:
            return
        clean = []
        for i, rec in enumerate(recs[:max_rows], 1):
            d = {}
            for c in clean_cols:
                v = rec.get(c, '')
                if isinstance(v, (dict, list)):
                    v = ''
                d[c] = v
            d['_row'] = rec.get('_row', i)
            d['_data_index'] = i
            clean.append(d)
        tables.append(T._table_from_dicts(source, label(sheet), fmt, clean, T._dedupe(clean_cols), header_line, list(note_list or [])))

    def emit_records(path, recs, note_list=None):
        cols = []
        seen = set()
        for r in recs:
            for k in r:
                if not str(k).startswith('_') and k not in seen:
                    seen.add(k)
                    cols.append(k)
        if cols:
            add_table(path, cols, recs, note_list=note_list or ['JSON records; _row = record index within this JSON path'])

    def emit_columns(path, keys, arrays):
        n = min(len(a) for a in arrays)
        if n < 1:
            return
        recs = []
        for i in range(min(n, max_rows)):
            rec = {k: arr[i] for k, arr in zip(keys, arrays)}
            rec['_row'] = i + 1
            recs.append(rec)
        add_table(path, T._dedupe([str(k) for k in keys]), recs,
                  note_list=['JSON columns layout; x/row = 1-based index in each equal-length array'])

    def emit_series(path, vals):
        recs = [{'x': i, 'value': v, '_row': i} for i, v in enumerate(vals[:max_rows], 1)]
        add_table(path, ['x', 'value'], recs, note_list=['JSON numeric array; x = 1-based position in array'])

    def emit_matrix(path, rows, header=None):
        if not rows:
            return
        width = max(len(r) for r in rows)
        if width < 1 or width > max_cols:
            return
        if header:
            cols = T._dedupe([str(h) for h in header][:width])
        else:
            first = [r[0] for r in rows] if rows else []
            axis = len(first) >= 2 and all(_numeric(v) for v in first) and \
                all(float(T.parse_number(v)[0]) < float(T.parse_number(w)[0]) for v, w in zip(first, first[1:]))
            if width == 1:
                cols = ['value']
            elif width == 2 and axis:
                cols = ['x', 'value']
            elif axis:
                cols = ['x'] + ['c%d' % j for j in range(2, width + 1)]
            else:
                cols = ['c%d' % j for j in range(1, width + 1)]
        recs = []
        for i, r in enumerate(rows[:max_rows], 1):
            rec = {c: (r[j] if j < len(r) else '') for j, c in enumerate(cols)}
            rec['_row'] = i
            recs.append(rec)
        add_table(path, cols, recs, note_list=['JSON nested numeric arrays (matrix)'])

    def walk(node, path, depth=0):
        if len(tables) >= max_tables or depth > 12:
            return
        if isinstance(node, dict):
            if not node:
                return
            if isinstance(node.get('cols'), list) and isinstance(node.get('values'), list):
                rh, ch = node['values'], node['cols']
                if rh and all(isinstance(r, list) for r in rh) and len(rh[0]) == len(ch) and \
                        all(not isinstance(c, (dict, list)) for c in ch):
                    emit_matrix(path, rh, header=[str(c) for c in ch])
                    return
            if isinstance(node.get('rows'), list) and 'columns' in node:
                cols = [str(c) for c in node['columns']] if isinstance(node['columns'], list) else []
                recs = []
                for i, r in enumerate(node['rows'], 1):
                    if isinstance(r, dict):
                        d = _flatten_record(r)
                        d['_row'] = i
                        recs.append(d)
                    elif isinstance(r, list) and cols:
                        d = {cols[j]: (r[j] if j < len(r) else '') for j in range(len(cols))}
                        d['_row'] = i
                        recs.append(d)
                if recs:
                    emit_records(path, recs, ['JSON {columns, rows} table'])
                return
            items = list(node.items())
            keys = [str(k) for k, _v in items]
            vals = [v for _k, v in items]
            axis_hit = None
            for k, v in items:
                if not (isinstance(v, list) and len(v) >= 2 and all(not isinstance(x, (dict, list)) for x in v)
                        and _numeric_ratio(v) >= 0.8 and _strict_monotonic(v)):
                    continue
                ser = []
                for sk, sv in items:
                    if sk == k or not isinstance(sv, dict) or not sv:
                        continue
                    picked = []
                    ok = True
                    for ck, arr in sv.items():
                        if isinstance(arr, list) and len(arr) == len(v) and all(not isinstance(x, (dict, list)) for x in arr) \
                                and _numeric_ratio(arr) >= 0.8:
                            picked.append((str(ck), arr))
                        elif isinstance(arr, (dict, list)):
                            ok = False
                            break
                    if not ok or not picked:
                        continue
                    for name, arr in picked:
                        if name in [s[0] for s in ser]:
                            name = '%s_%s' % (str(sk), name)
                        ser.append((name, arr))
                if ser:
                    axis_hit = (str(k), v, ser)
                    break
            if axis_hit is not None:
                k0, xv, ser = axis_hit
                ser = ser[:max(1, max_cols - 1)]
                recs = []
                for i in range(min(len(xv), max_rows)):
                    rec = {k0: xv[i]}
                    for name, arr in ser:
                        rec[name] = arr[i]
                    rec['_row'] = i + 1
                    recs.append(rec)
                if recs:
                    add_table(path, [k0] + [nm for nm, _a in ser], recs,
                              note_list=['JSON axis array + dict of equal-length series flattened to one wide table'])
                    return
            if len(items) >= 2 and all(isinstance(v, list) for v in vals) and \
                    len(set(len(v) for v in vals)) == 1 and len(vals[0]) >= 1 and \
                    all(all(not isinstance(x, (dict, list)) for x in v) for v in vals):
                emit_columns(path, keys, vals)
                return
            if len(items) == 1 and isinstance(vals[0], dict) and any(isinstance(x, (dict, list)) for x in vals[0].values()):
                walk(vals[0], path + '/' + str(items[0][0]), depth + 1)
                return
            if len(items) >= 2 and all(isinstance(v, dict) for v in vals) and all(
                    isinstance(sv, (int, float)) and not isinstance(sv, bool) for v in vals for sv in v.values()):
                recs = []
                for lv, sub in items:
                    for bx, sv in sub.items():
                        recs.append({'estimator': str(lv), 'split': str(bx), 'value': sv, '_row': len(recs) + 1})
                if recs:
                    add_table(path, ['estimator', 'split', 'value'], recs,
                              note_list=['JSON 2-level numeric map expanded to long rows (estimator, split, value)'])
                    return
            if len(items) >= 2 and all(isinstance(v, dict) for v in vals) and all(
                    isinstance(sv, dict) and all(_numeric(x) for x in sv.values()) for v in vals for sv in v.values()):
                mkeys = []
                for v in vals:
                    for sdict in v.values():
                        for mk in sdict:
                            if str(mk) not in mkeys:
                                mkeys.append(str(mk))
                mkeys = sorted(mkeys)[:max(1, max_cols - 2)]
                recs = []
                for lv, sub in items:
                    for bx, sdict in sub.items():
                        rec = {'estimator': str(lv), 'split': str(bx)}
                        for mk in mkeys:
                            hit = ''
                            for kk, vv in sdict.items():
                                if str(kk) == mk:
                                    hit = vv
                                    break
                            rec[mk] = hit
                        rec['_row'] = len(recs) + 1
                        recs.append(rec)
                if recs:
                    add_table(path, ['estimator', 'split'] + mkeys, recs,
                              note_list=['JSON 3-level numeric map expanded to long rows (estimator, split, metric columns)'])
                    return
            if len(items) >= 2 and all(isinstance(v, dict) for v in vals) and all(
                    isinstance(sv, list) and len(sv) >= 2 and all(not isinstance(x, (dict, list)) for x in sv) and _numeric_ratio(sv) >= 0.8
                    for v in vals for sv in v.values()):
                lens = set(len(sv) for v in vals for sv in v.values())
                L = next(iter(lens)) if len(lens) == 1 else None
                if L is not None and L <= max_rows:
                    outer_keys = [str(k) for k, _v in items]
                    metric_words = ('score', 'acc', 'rmse', 'mae', 'mse', 'f1', 'loss', 'error', 'auc', 'precision', 'recall', 'r2', 'metric', 'value')
                    outer_metric_like = all(any(w in k.lower() for w in metric_words) for k in outer_keys)
                    recs = []
                    if outer_metric_like:
                        levels = sorted(set(str(k) for v in vals for k in v.keys()))
                        for i in range(L):
                            for lev in levels:
                                rec = {'estimator': lev, 'split': i + 1}
                                for mk, sub in items:
                                    hit = ''
                                    for kk, vv in sub.items():
                                        if str(kk) == lev and isinstance(vv, list) and i < len(vv):
                                            hit = vv[i]
                                            break
                                    rec[str(mk)] = hit
                                rec['_row'] = len(recs) + 1
                                recs.append(rec)
                        cols = ['estimator', 'split'] + outer_keys
                    else:
                        inner_keys = []
                        for v in vals:
                            for kk in v:
                                if str(kk) not in inner_keys:
                                    inner_keys.append(str(kk))
                        inner_keys = sorted(inner_keys)
                        for lv, sub in items:
                            for i in range(L):
                                rec = {'estimator': str(lv), 'split': i + 1}
                                for mk, arr in sub.items():
                                    if isinstance(arr, list) and i < len(arr):
                                        rec[str(mk)] = arr[i]
                                rec['_row'] = len(recs) + 1
                                recs.append(rec)
                        cols = ['estimator', 'split'] + inner_keys
                    if recs:
                        add_table(path, cols, recs,
                                  note_list=['JSON nested numeric lists expanded to long rows (estimator, split, metric columns)'])
                        return
            if len(items) >= 1 and all(isinstance(v, dict) for v in vals):
                if any(isinstance(sv, list) for _k, sub in items for sv in sub.values()):
                    grouped = []
                    for k, sub in items:
                        r2 = dict(sub)
                        r2.setdefault('series', str(k))
                        grouped.append(r2)
                    flat = _array_records_table(grouped, max_rows, max_cols)
                    if flat is not None:
                        add_table(path, flat[0], flat[1],
                                  note_list=['JSON object of trace records with x/y arrays flattened to one long table'])
                        return
                recs = []
                for k, sub in items:
                    if any(isinstance(sv, list) for sv in sub.values()):
                        walk(sub, path + '/' + str(k), depth + 1)
                        meta = {mk: mv for mk, mv in sub.items() if not isinstance(mv, (list, dict))}
                        rec = _flatten_record(meta) if meta else {}
                        rec['series'] = str(k)
                        rec['_row'] = len(recs) + 1
                        recs.append(rec)
                    else:
                        rec = _flatten_record(sub)
                        rec['name'] = str(k)
                        rec['_row'] = len(recs) + 1
                        recs.append(rec)
                if recs:
                    emit_records(path, recs)
                return
            for k, v in items:
                if isinstance(v, (dict, list)):
                    walk(v, path + '/' + str(k), depth + 1)
                elif isinstance(v, str):
                    s = v.strip()
                    if 30 <= len(s) <= 4000 and len(notes) < 60:
                        notes.append('text %s: %s' % (label(path + '/' + str(k)), s[:220].replace('\n', ' ')))
            return
        if isinstance(node, list):
            if not node:
                return
            if all(isinstance(x, dict) for x in node):
                if any(any(isinstance(v, list) for v in item.values()) for item in node):
                    flat = _array_records_table(node, max_rows, max_cols)
                    if flat is not None:
                        add_table(path, flat[0], flat[1],
                                  note_list=['JSON record list with x/y arrays flattened to one long table (metadata repeated per point)'])
                        return
                recs = []
                for i, item in enumerate(node, 1):
                    meta = {}
                    for k, v in item.items():
                        if isinstance(v, (dict, list)):
                            walk(v, path + '/%d/%s' % (i, k), depth + 1)
                        else:
                            meta[k] = v
                    rec = _flatten_record(meta)
                    rec['_row'] = i
                    recs.append(rec)
                if any(len(r) > 1 for r in recs):
                    emit_records(path, recs)
                return
            if all(isinstance(x, list) for x in node):
                widths = set(len(x) for x in node)
                scalar_lists = all(all(not isinstance(y, (dict, list)) for y in x) for x in node)
                if len(widths) == 1 and scalar_lists:
                    width = next(iter(widths))
                    if width >= 1:
                        if len(node) >= 2 and all(isinstance(y, str) for y in node[0]) and _numeric_ratio(node[0]) < 0.5:
                            emit_matrix(path, node[1:], header=node[0])
                        else:
                            emit_matrix(path, node)
                    return
                for i, sub in enumerate(node):
                    walk(sub, path + '/%d' % i, depth + 1)
                return
            if all(not isinstance(x, (dict, list)) for x in node):
                if len(node) >= 2 and _numeric_ratio(node) >= 0.8:
                    emit_series(path, node)
                return
            for i, sub in enumerate(node):
                walk(sub, path + '/%d' % i, depth + 1)
    try:
        walk(obj, '')
    except Exception as exc:
        notes.append('deep JSON walk error: %s: %s' % (type(exc).__name__, str(exc)[:120]))
    return tables[:max_tables], notes


def _read_text(path):
    raw = Path(path).read_bytes()
    for enc in ('utf-8-sig', 'utf-16', 'gb18030', 'latin-1'):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode('utf-8', errors='replace')


def _retag(tables, src):
    for t in tables:
        t['source'] = src
    return tables


def _read_json_material(path, src, out, force_deep=False):
    out['kind'] = 'json'
    obj = read_json_any(path)
    tabs, t_err = [], None
    if not force_deep:
        try:
            tabs = T.read_json_tables(path)
        except Exception as exc:
            t_err = exc
    have_metrics = False
    for t in tabs:
        try:
            if T.detect_roles(t['columns'], t['rows']).get('metrics'):
                have_metrics = True
                break
        except Exception:
            continue
    if not tabs or not have_metrics:
        deep, notes = deep_json_tables(obj, src)
        if deep:
            tabs = deep
            out['notes'].extend(notes[:12])
        elif t_err is not None:
            out['error'] = '%s: %s' % (type(t_err).__name__, str(t_err)[:160])
    texts = []
    for _pth, s in _iter_strings(obj):
        s = s.strip()
        if 20 <= len(s) <= 2000:
            texts.append(s)
            if len(texts) >= 40:
                break
    out['text'] = '\n'.join(texts)[:100000]
    out['text_method'] = 'json_string_leaves'
    out['tables'] = _retag(tabs[:80], src)
    return out


def read_material(path, label=None):
    """Read one material file into tables/text plus honest status notes. Never raises."""
    path = Path(path)
    src = label or path.name
    out = {'file': src, 'path': path, 'suffix': path.suffix.lower(), 'kind': 'unknown', 'tables': [],
           'text': '', 'text_method': None, 'notes': [], 'error': None, 'bytes': 0}
    try:
        out['bytes'] = path.stat().st_size
    except OSError:
        pass
    if out['bytes'] > MAX_FILE_BYTES:
        out['kind'] = 'large'
        out['error'] = 'file larger than %d bytes, skipped' % MAX_FILE_BYTES
        return out
    suf = out['suffix']
    try:
        if suf == '.json':
            return _read_json_material(path, src, out, force_deep=(path.name.lower() == 'case.json'))
        if suf in ('.xlsx', '.xlsm'):
            out['kind'] = 'spreadsheet'
            out['tables'] = _retag(xlsx_smart_tables(path), src)
            return out
        if suf in ('.csv', '.tsv', '.dat'):
            out['kind'] = 'table'
            tabs, err = [], None
            try:
                tabs = smart_csv_tables(path)
            except Exception as exc:
                err = exc
            if not tabs:
                txt = _read_text(path)
                out['text'] = txt[:200000]
                out['text_method'] = 'read_text'
                tabs = _retag(text_tables(txt, src, suf.lstrip('.')), src)
            if not tabs and err is not None:
                out['error'] = '%s: %s' % (type(err).__name__, str(err)[:160])
            out['tables'] = tabs
            return out
        if suf in TEXT_SUFFIXES or suf == '':
            out['kind'] = 'text'
            txt = _read_text(path)
            out['text'] = txt[:300000]
            out['text_method'] = 'read_text'
            tabs = []
            if suf == '.m':
                tabs = matlab_m_tables(txt, src)
            elif suf != '.py':
                tabs = text_tables(txt, src, suf.lstrip('.') or 'txt')
            out['tables'] = _retag(tabs[:40], src)
            return out
        if suf == '.mat':
            out['kind'] = 'mat'
            tabs = mat_tables(path)
            out['tables'] = _retag(tabs[:80], src)
            if not tabs:
                out['notes'].append('MAT file had no numeric 2-D arrays readable with the stdlib parser')
            return out
        if suf == '.pdf':
            out['kind'] = 'pdf'
            txt, method = pdf_text(path)
            out['text'] = txt
            out['text_method'] = method
            if not txt.strip():
                out['error'] = 'pdf_text_unavailable'
                out['notes'].append('no embedded text extracted (scanned PDF or unsupported encoding); convert with the runtime pdf-text-tool or ocr-tool into /app/work/extracted/ and re-run')
            return out
        if suf == '.docx':
            out['kind'] = 'docx'
            txt = docx_text(path)
            out['text'] = txt[:300000]
            out['text_method'] = 'docx_xml'
            out['tables'] = _retag(text_tables(txt, src, 'docx')[:20], src)
            return out
        if suf == '.ipynb':
            out['kind'] = 'notebook'
            txt, obj = ipynb_text(path)
            out['text'] = txt[:300000]
            out['text_method'] = 'ipynb_json'
            tabs = []
            try:
                deep, _n = deep_json_tables(obj, src, max_tables=40)
                tabs.extend(deep)
            except Exception:
                pass
            tabs.extend(text_tables(txt, src, 'ipynb'))
            out['tables'] = _retag(tabs[:40], src)
            return out
        if suf in IMAGE_SUFFIXES:
            out['kind'] = 'image'
            out['notes'].append('image material is not parsed by the stdlib; use the runtime ocr-tool to export readings as CSV into /app/work/extracted/ and re-run')
            return out
        if suf in ZIP_SUFFIXES:
            out['kind'] = 'archive'
            out['notes'].append('archive contents are extracted separately into /app/work/extracted/')
            return out
        if suf in LEGACY_TABLE_SUFFIXES:
            out['kind'] = 'legacy_spreadsheet'
            tabs, err = legacy_pandas_tables(path)
            out['tables'] = _retag(tabs[:40], src)
            if not tabs:
                out['notes'].append('legacy spreadsheet format; convert to xlsx/csv under /app/work/extracted/ with office-renderer or scientific-python (pandas) and re-run')
                if err:
                    out['notes'].append(err)
            return out
        out['kind'] = 'binary_or_unknown'
        out['notes'].append('unsupported file type; listed for completeness only')
        return out
    except Exception as exc:
        out['error'] = '%s: %s' % (type(exc).__name__, str(exc)[:200])
        return out
