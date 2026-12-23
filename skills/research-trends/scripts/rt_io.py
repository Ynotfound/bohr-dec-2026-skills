'''Offline IO, normalization and de-duplication for research-trends.

Standard library only. Deterministic. All text is read as UTF-8.
'''
from __future__ import annotations

import csv
import json
import re
import unicodedata
from hashlib import sha256
from pathlib import Path

MIN_YEAR = 1800
MAX_YEAR = 2100
YEAR_RE = re.compile(r'(?<!\d)(1[89]\d{2}|20\d{2}|2100)(?!\d)')
WS_RE = re.compile(r'\s+')
SENT_SPLIT = re.compile(r'(?<=[.!?])\s+|(?<=[。！？；])|\n+')

FIELD_ALIASES = {
    'id': ('id', 'record_id', 'rid', 'source_id', 'paper_id', 'key', 'bibkey', 'ref_id'),
    'title': ('title', 'name', 'headline', 'paper_title'),
    'abstract': ('abstract', 'summary', 'snippet', 'description'),
    'text': ('full_text', 'text', 'body', 'content', 'notes'),
    'year': ('year', 'pub_year', 'publication_year', 'published_year', 'year_published'),
    'citations': ('citations', 'cited_by', 'cited_by_count', 'citation_count', 'cites', 'n_citations'),
    'venue': ('venue', 'journal', 'container_title', 'conference', 'booktitle'),
    'authors': ('authors', 'author', 'authors_list'),
    'keywords': ('keywords', 'topics', 'topic', 'tags', 'terms', 'subjects', 'subject'),
    'doi': ('doi',),
    'limitations': ('limitations', 'limitation', 'open_questions', 'challenges', 'future_work', 'open_issues'),
    'type': ('type', 'doc_type', 'source_type', 'publication_type', 'kind'),
    'locator': ('url', 'link', 'locator', 'source_url', 'path'),
}
DATE_FIELDS = {
    'print': ('print_date', 'issue_date', 'cover_date', 'published_print', 'journal_date'),
    'online': ('online_date', 'online', 'published_online', 'date', 'publication_date', 'published', 'issued'),
    'preprint': ('preprint_date', 'posted_date', 'first_posted', 'preprint'),
}
CORPUS_KEYS = ('records', 'papers', 'literature', 'corpus', 'sources', 'items', 'documents',
               'studies', 'articles', 'works', 'entries', 'evidence', 'sample_records')
CONTAINER_KEYS = ('materials', 'input', 'data', 'dataset', 'resources', 'research', 'case_data')
RECORD_HINTS = ('title', 'name', 'abstract', 'year', 'published', 'doi', 'citations', 'venue')
FILE_KEYS = ('files', 'material_files', 'inputs', 'paths')
DEFAULT_BASIS_PRIORITY = ('stated', 'print', 'online', 'preprint')


def norm_text(value):
    if value is None:
        return ''
    return WS_RE.sub(' ', unicodedata.normalize('NFKC', str(value))).strip()


def norm_key(value):
    return norm_text(value).lower()


def sha256_text(text):
    return sha256(text.encode('utf-8')).hexdigest()


def dump_json(obj, pretty=True):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      indent=2 if pretty else None) + '\n'


def first_value(raw, names):
    for name in names:
        if name in raw and raw[name] not in (None, '', [], {}):
            return raw[name], name
    return None, None


def to_list(value):
    if value is None or value == '':
        return []
    if isinstance(value, list):
        return [norm_text(x) for x in value if norm_text(x)]
    if isinstance(value, str):
        parts = re.split(r'[;；|]|,\s*', value)
        return [p.strip() for p in parts if p.strip()]
    return [norm_text(value)]


def to_sentences(value):
    items = value if isinstance(value, list) else ([value] if value not in (None, '') else [])
    out = []
    for item in items:
        text = norm_text(item)
        if not text:
            continue
        for part in SENT_SPLIT.split(text):
            part = part.strip()
            if part:
                out.append(part)
    return out


def _from_parts(parts):
    if isinstance(parts, list) and parts:
        head = parts[0]
        if isinstance(head, list):
            return head[0] if head else None
        return head
    return None


def parse_year(value):
    '''Return (year or None, note).'''
    if value is None or value == '':
        return None, 'empty'
    if isinstance(value, bool):
        return None, 'invalid'
    if isinstance(value, dict):
        for key in ('year', 'date-parts', 'value', 'date'):
            if key in value:
                inner = _from_parts(value[key]) if key == 'date-parts' else value[key]
                return parse_year(inner)
        return None, 'unparseable_object'
    if isinstance(value, (list, tuple)):
        return parse_year(_from_parts(list(value)))
    if isinstance(value, (int, float)):
        year = int(value)
        return (year, 'ok') if MIN_YEAR <= year <= MAX_YEAR else (None, 'out_of_range')
    text = norm_text(value)
    match = YEAR_RE.search(text)
    if not match:
        return None, 'unparseable'
    year = int(match.group(1))
    return (year, 'ok') if MIN_YEAR <= year <= MAX_YEAR else (None, 'out_of_range')


def parse_citations(value):
    if value is None or value == '':
        return 0, 'missing'
    if isinstance(value, bool):
        return 0, 'invalid'
    if isinstance(value, (int, float)):
        num = int(value)
        return (num, 'ok') if num >= 0 else (0, 'negative')
    text = norm_text(value).replace(',', '')
    match = re.search(r'\d+', text)
    if not match:
        return 0, 'invalid'
    return int(match.group(0)), 'ok'


def normalize_years(raw, cfg):
    years = {}
    notes = {}
    stated, _ = first_value(raw, FIELD_ALIASES['year'])
    if stated not in (None, ''):
        year, note = parse_year(stated)
        notes['stated'] = note
        if year is not None:
            years['stated'] = year
    for basis, names in DATE_FIELDS.items():
        value, used = first_value(raw, names)
        if used is None:
            continue
        year, note = parse_year(value)
        notes[basis] = ('ok:' + used) if note == 'ok' else note
        if year is not None and basis not in years:
            years[basis] = year
    priority = cfg.get('basis_priority') or list(DEFAULT_BASIS_PRIORITY)
    chosen = None
    for basis in priority:
        if basis in years:
            chosen = basis
            break
    if chosen is None and years:
        chosen = sorted(years)[0]
    return {'years': years, 'notes': notes, 'year': years.get(chosen) if chosen else None,
            'basis': chosen}


def normalize_record(raw, idx, cfg):
    if not isinstance(raw, dict):
        return None
    rec = {'input_index': idx, 'issues': []}
    rid, _ = first_value(raw, FIELD_ALIASES['id'])
    if rid in (None, ''):
        rid = 'rec-%03d' % (idx + 1)
        rec['issues'].append('id_generated')
    rec['id'] = norm_text(rid)
    title, _ = first_value(raw, FIELD_ALIASES['title'])
    rec['title'] = norm_text(title)
    if not rec['title']:
        rec['issues'].append('missing_title')
    abstract, _ = first_value(raw, FIELD_ALIASES['abstract'])
    rec['abstract'] = norm_text(abstract)
    text, _ = first_value(raw, FIELD_ALIASES['text'])
    rec['text'] = norm_text(text)
    venue, _ = first_value(raw, FIELD_ALIASES['venue'])
    rec['venue'] = norm_text(venue)
    authors, _ = first_value(raw, FIELD_ALIASES['authors'])
    rec['authors'] = to_list(authors)
    rec['keywords'] = to_list(first_value(raw, FIELD_ALIASES['keywords'])[0])
    doi, _ = first_value(raw, FIELD_ALIASES['doi'])
    if not doi and rec['id'].lower().startswith('10.'):
        doi = rec['id']
    doi = norm_key(doi)
    for prefix in ('https://doi.org/', 'http://doi.org/', 'doi:'):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    rec['doi'] = doi.strip()
    cites, cite_note = parse_citations(first_value(raw, FIELD_ALIASES['citations'])[0])
    rec['citations'] = cites
    if cite_note != 'ok':
        rec['issues'].append('citations_' + cite_note)
    limitations = []
    lim_value, _ = first_value(raw, FIELD_ALIASES['limitations'])
    for item in to_sentences(lim_value):
        if item not in limitations:
            limitations.append(item)
    rec['limitations'] = limitations
    year_info = normalize_years(raw, cfg)
    rec['years'] = year_info['years']
    rec['year_notes'] = year_info['notes']
    rec['year'] = year_info['year']
    rec['year_basis'] = year_info['basis']
    if rec['year'] is None:
        rec['issues'].append('missing_year')
    locator, _ = first_value(raw, FIELD_ALIASES['locator'])
    rec['locator'] = norm_text(locator) or ('record[%d]' % idx)
    rtype, _ = first_value(raw, FIELD_ALIASES['type'])
    rec['type'] = norm_text(rtype)
    rec['first_author_claim'] = bool(raw.get('first_in_field'))
    rec['source_file'] = norm_text(raw.get('_source_file'))
    rec['raw_keys'] = sorted(k for k in raw.keys() if k != '_source_file')
    return rec


def title_key(title):
    key = re.sub(r'[^\w\s\u4e00-\u9fff]', ' ', norm_key(title))
    key = WS_RE.sub(' ', key).strip()
    return key if len(key) >= 12 else ''


def dedupe(records):
    '''Merge records sharing a DOI or normalized title. Keep earliest input id.'''
    n = len(records)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)

    seen = {}
    for i, rec in enumerate(records):
        keys = []
        if rec['doi']:
            keys.append('doi:' + rec['doi'])
        tk = title_key(rec['title'])
        if tk:
            keys.append('title:' + tk)
        for key in keys:
            if key in seen:
                union(i, seen[key])
            else:
                seen[key] = i
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    unique = []
    duplicate_of = {}
    merged_groups = []
    for root in sorted(groups):
        idxs = groups[root]
        base = dict(records[idxs[0]])
        ids = [records[i]['id'] for i in idxs]
        base['aliases'] = ids
        if len(idxs) > 1:
            issues = set(base.get('issues', [])) | {'duplicate_merged'}
            for i in idxs:
                issues.update(records[i].get('issues', []))
            base['issues'] = sorted(issues)
            keywords = []
            limitations = []
            for i in idxs:
                for kw in records[i]['keywords']:
                    if kw not in keywords:
                        keywords.append(kw)
                for item in records[i]['limitations']:
                    if item not in limitations:
                        limitations.append(item)
            base['keywords'] = keywords
            base['limitations'] = sorted(limitations)
            base['citations'] = max(records[i]['citations'] for i in idxs)
            if base['year'] is None:
                for i in idxs:
                    if records[i]['year'] is not None:
                        base['year'] = records[i]['year']
                        base['year_basis'] = records[i]['year_basis']
                        base['years'] = dict(records[i]['years'])
                        break
            merged_groups.append({'kept_id': base['id'], 'merged_ids': ids[1:], 'n': len(idxs)})
        for i in idxs[1:]:
            duplicate_of[records[i]['id']] = base['id']
        unique.append(base)
    return unique, {'duplicate_of': duplicate_of, 'merged_groups': merged_groups,
                    'n_input': n, 'n_unique': len(unique)}


def looks_like_records(items):
    if not isinstance(items, list) or not items:
        return False
    dicts = [x for x in items if isinstance(x, dict)]
    if len(dicts) < max(1, len(items) // 2):
        return False
    hits = sum(1 for x in dicts if any(k in x for k in RECORD_HINTS))
    return hits >= max(1, len(dicts) // 2)


def _iter_corpus_in_obj(obj, depth=0):
    if isinstance(obj, list):
        return obj if looks_like_records(obj) else None
    if not isinstance(obj, dict) or depth > 2:
        return None
    for key in CORPUS_KEYS:
        if key in obj:
            found = _iter_corpus_in_obj(obj[key], depth + 1)
            if found:
                return found
    for key in CONTAINER_KEYS:
        if key in obj:
            found = _iter_corpus_in_obj(obj[key], depth + 1)
            if found:
                return found
    return None


def _read_material_file(path):
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError) as exc:
        return None, 'unreadable:' + type(exc).__name__
    try:
        if suffix == '.json':
            data = json.loads(text)
            found = _iter_corpus_in_obj(data)
            return (found, 'ok') if found else (None, 'no_record_list')
        if suffix == '.jsonl':
            rows = []
            for line in text.splitlines():
                line = line.strip()
                if line:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        rows.append(obj)
            return (rows, 'ok') if rows else (None, 'empty_jsonl')
        if suffix == '.csv':
            rows = [dict(r) for r in csv.DictReader(text.splitlines())]
            return (rows, 'ok') if rows else (None, 'empty_csv')
    except (ValueError, csv.Error) as exc:
        return None, 'parse_error:' + type(exc).__name__
    return None, 'unsupported_type'


def load_case(case_path):
    '''Return (case_object, error_dict_or_None).'''
    case_path = Path(case_path)
    if not case_path.is_file():
        return None, {'error': 'case file not found', 'name': case_path.name}
    try:
        case = json.loads(case_path.read_text(encoding='utf-8-sig'))
    except ValueError as exc:
        return None, {'error': 'case is not valid JSON', 'detail': str(exc)[:160],
                      'name': case_path.name}
    except (OSError, UnicodeError) as exc:
        return None, {'error': 'cannot read case', 'detail': type(exc).__name__,
                      'name': case_path.name}
    if not isinstance(case, (dict, list)):
        return None, {'error': 'case must be a JSON object or list', 'name': case_path.name}
    return case, None


def collect_corpus(case, case_path, extra_dirs=None):
    '''Collect raw records from case body, referenced files and optional dirs.'''
    case_path = Path(case_path)
    base_dir = case_path.parent
    records = []
    sources = []
    skipped = []
    warnings = []
    seen_files = set()

    def add_rows(rows, label):
        if rows:
            for row in rows:
                if isinstance(row, dict):
                    item = dict(row)
                    item['_source_file'] = label
                    records.append(item)
                else:
                    records.append(row)
            sources.append({'name': label, 'n': len(rows)})
        else:
            skipped.append({'name': label, 'reason': 'no records'})

    if isinstance(case, list):
        add_rows(case, case_path.name)
        return {'records': records, 'sources': sources, 'skipped': skipped, 'warnings': warnings}

    found = _iter_corpus_in_obj(case)
    if found:
        add_rows(found, case_path.name)
    refs = []
    for key in FILE_KEYS + ('materials',):
        val = case.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    refs.append(item)
                elif isinstance(item, dict):
                    for k in ('path', 'file', 'name', 'locator'):
                        if isinstance(item.get(k), str):
                            refs.append(item[k])
                            break
        elif isinstance(val, str):
            refs.append(val)
    for ref in refs:
        ref_path = base_dir / ref
        if ref_path.suffix.lower() not in ('.json', '.jsonl', '.csv'):
            skipped.append({'name': Path(ref).name, 'reason': 'not_structured_text'})
            continue
        if not ref_path.is_file():
            skipped.append({'name': Path(ref).name, 'reason': 'missing_file'})
            continue
        if ref_path.resolve() == case_path.resolve() or ref_path.resolve() in seen_files:
            continue
        seen_files.add(ref_path.resolve())
        rows, status = _read_material_file(ref_path)
        if rows:
            add_rows(rows, ref_path.name)
        else:
            skipped.append({'name': ref_path.name, 'reason': status})
    for extra in extra_dirs or []:
        extra_path = Path(extra)
        if not extra_path.is_dir():
            skipped.append({'name': extra_path.name, 'reason': 'missing_directory'})
            continue
        for path in sorted(extra_path.iterdir()):
            if not path.is_file() or path.suffix.lower() not in ('.json', '.jsonl', '.csv'):
                continue
            if path.resolve() == case_path.resolve() or path.resolve() in seen_files:
                continue
            rows, status = _read_material_file(path)
            if rows:
                seen_files.add(path.resolve())
                add_rows(rows, path.name)
            else:
                skipped.append({'name': path.name, 'reason': status})
    if not records:
        warnings.append('no literature records found in case or materials')
    return {'records': records, 'sources': sources, 'skipped': skipped, 'warnings': warnings}


def normalize_corpus(rows, cfg):
    records = []
    rejected = []
    for idx, raw in enumerate(rows):
        rec = normalize_record(raw, idx, cfg)
        if rec is None:
            rejected.append({'index': idx, 'reason': 'not_an_object'})
            continue
        records.append(rec)
    return records, rejected
