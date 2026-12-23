'''search-quality: tolerant input loading and text normalization (stdlib only).'''
from __future__ import annotations
import json
import re
from pathlib import Path
from hashlib import sha256

SCHEMA = 'search-quality/1.0'
NL = chr(10)
CR = chr(13)
TEXT_SUFFIXES = {'.txt', '.md', '.csv', '.tsv', '.json', '.yaml', '.yml', '.html', '.htm', '.xml'}

def sha(text, n=16):
    return sha256(str(text).encode('utf8')).hexdigest()[:n]

def read_text(path):
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as e:
        raise ValueError('cannot read file %s: %s' % (p.name, e.strerror))
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        raise ValueError('file is not valid UTF-8: %s at byte %d' % (p.name, e.start))

def read_json(path):
    text = read_text(path)
    if not text.strip():
        raise ValueError('empty JSON file: %s' % Path(path).name)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError('invalid JSON in %s at line %d column %d: %s' % (Path(path).name, e.lineno, e.colno, e.msg))

def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + NL, encoding='utf8', newline=NL)

PAGE_HEAD = re.compile(r'^[ \t]*\[{0,2}[ \t]*(?:page|pg\.?|p\.)[ \t]*[:#]?[ \t]*([0-9]+)[ \t]*\]{0,2}[ \t]*$', re.I)
PAGE_DASH = re.compile(r'^[ \t]*-{2,}[ \t]*(?:page|p\.)[ \t]*([0-9]+)[ \t]*-{2,}[ \t]*$', re.I)
PAGE_HASH = re.compile(r'^[ \t]*#{1,4}[ \t]*(?:page|p\.)[ \t]*([0-9]+)[^0-9]*$', re.I)
SECTION_HASH = re.compile(r'^[ \t]*#{1,4}[ \t]*(.+?)[ \t]*$')
SECTION_TAG = re.compile(r'^[ \t]*\[{1,2}[ \t]*(?:section|章节|节)[ \t]*[:：][ \t]*(.+?)[ \t]*\]{1,2}[ \t]*$', re.I)
INLINE_PAGE = re.compile(r'(?<!\[)[ \t]*\[(?:p\.?|page|pg\.)[ \t]*([0-9]+)\][ \t]*(?!\])', re.I)
SENT_END = re.compile(r'[。！？!?]+|\.(?=[ \t]|$)')

def normalize_text(text):
    text = str(text).replace(CR + NL, NL).replace(CR, NL)
    def repl(m):
        return NL + NL + '[[page ' + m.group(1) + ']]' + NL + NL
    return INLINE_PAGE.sub(repl, text)

def _heading_page(stripped):
    for rx in (PAGE_HEAD, PAGE_DASH, PAGE_HASH):
        m = rx.match(stripped)
        if m:
            return m.group(1)
    return None

def parse_blocks(text, doc_id, default_page=1, default_section='body'):
    text = normalize_text(text)
    blocks = []
    page = 1
    try:
        page = int(default_page or 1)
    except (TypeError, ValueError):
        page = 1
    section = str(default_section or 'body')
    buf = []
    def flush():
        body = NL.join(buf).strip()
        if body:
            blocks.append({'page': page, 'section': section, 'text': body})
        buf.clear()
    for line in text.splitlines():
        stripped = line.strip()
        pg = _heading_page(stripped)
        if pg is not None:
            flush()
            page = int(pg)
            continue
        m = SECTION_HASH.match(stripped) or SECTION_TAG.match(stripped)
        if m:
            flush()
            section = m.group(1).strip()
            continue
        if not stripped:
            flush()
        else:
            buf.append(line)
    flush()
    out = []
    for i, b in enumerate(blocks):
        out.append({'block_id': '%s-b%03d' % (doc_id, i), 'page': b['page'], 'section': b['section'],
                    'paragraph': i, 'text': b['text']})
    return out

def split_sentences(text):
    text = str(text)
    parts = []
    start = 0
    for m in SENT_END.finditer(text):
        raw = text[start:m.end()]
        seg = raw.strip()
        if seg:
            lead = len(raw) - len(raw.lstrip())
            parts.append([start + lead, start + lead + len(seg), seg])
        start = m.end()
    raw = text[start:]
    seg = raw.strip()
    if seg:
        lead = len(raw) - len(raw.lstrip())
        parts.append([start + lead, start + lead + len(seg), seg])
    merged = []
    for p in parts:
        if merged and len(merged[-1][2]) < 12:
            merged[-1][1] = p[1]
            merged[-1][2] = text[merged[-1][0]:p[1]].strip()
        else:
            merged.append(p)
    return [(a, b, s) for a, b, s in merged]

# ---PART2---
CAND_KEYS = ('candidates', 'records', 'documents', 'papers', 'articles', 'items', 'results', 'studies', 'search_results', 'hits')

def _first(d, keys, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] not in (None, '', [], {}):
            return d[k]
    return default

def _as_text(v):
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        parts = [_as_text(x) for x in v]
        return NL + NL.join(p for p in parts if p)
    if isinstance(v, dict):
        parts = []
        for k in sorted(v):
            t = _as_text(v[k])
            if t:
                parts.append(str(k) + ':' + NL + t)
        return NL + NL.join(parts)
    return str(v)

def _crit_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        items = v
    elif isinstance(v, str):
        items = [p for ln in v.splitlines() for p in ln.split(';')]
    else:
        items = [v]
    out = []
    for x in items:
        if isinstance(x, dict):
            x = x.get('text') or x.get('criterion') or x.get('label') or x.get('name') or ''
        s = str(x).strip().lstrip('-*• ').strip()
        if s:
            out.append(s)
    return out

def _maybe_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                x = x.get('name') or x.get('text') or ''
            s = str(x).strip()
            if s:
                out.append(s)
        return out
    s = str(v).strip()
    if not s:
        return []
    return [p.strip() for p in re.split(r'[;；,，]', s) if p.strip()]

def _to_int(v):
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    m = re.search(r'-?[0-9]+', str(v))
    return int(m.group(0)) if m else None

def _map_availability(raw, source_kind, has_abstract):
    declared = str(_first(raw, ['availability', 'access', 'access_status', 'full_text_status', 'fulltext_status', 'evidence_level'], '') or '').strip().lower()
    if declared:
        d = declared.replace('-', '_').replace(' ', '_')
        if 'full' in d or 'open' in d or 'complete' in d:
            return 'full_text'
        if 'abstract' in d or 'summary' in d:
            return 'abstract_only'
        if 'metadata' in d or 'none' in d or 'unavailable' in d or 'no_access' in d:
            return 'metadata_only'
        if 'restrict' in d or 'paywall' in d or 'closed' in d or 'embargo' in d:
            return 'restricted'
        return d
    if source_kind in ('full_text', 'passages', 'sections', 'file'):
        return 'full_text'
    if has_abstract:
        return 'abstract_only'
    return 'metadata_only'

EXTRA_SCALARS = ('pmid', 'pmcid', 'arxiv_id', 'language', 'lang', 'publication_type', 'is_preprint', 'access_note', 'source', 'database', 'provider', 'retrieved_at', 'license', 'volume', 'issue', 'pages', 'publisher')

KNOWN_RAW = set(['id', 'record_id', 'paper_id', 'candidate_id', 'case_id', 'title', 'name', 'abstract', 'summary', 'year', 'pub_year', 'publication_year', 'date', 'issued', 'venue', 'journal', 'source_name', 'publication', 'container', 'publisher', 'authors', 'author', 'doi', 'DOI', 'url', 'urls', 'link', 'links', 'keywords', 'terms', 'concepts', 'passages', 'sections', 'full_text', 'fulltext', 'text', 'content', 'body', 'manuscript', 'file', 'path', 'filename', 'availability', 'access', 'access_status', 'full_text_status', 'fulltext_status', 'evidence_level', 'study_type', 'design', 'article_type', 'doc_type', 'type'])

def normalize_candidate(raw, idx, base_dir=None):
    if isinstance(raw, str):
        raw = {'text': raw}
    if not isinstance(raw, dict):
        raw = {'text': str(raw)}
    notes = []
    cid = str(_first(raw, ['id', 'record_id', 'paper_id', 'candidate_id', 'case_id', 'doi', 'pmid'], '') or '').strip()
    if not cid:
        cid = 'rec-%02d' % (idx + 1)
    title = str(_first(raw, ['title', 'name'], '') or '').strip()
    abstract = _as_text(_first(raw, ['abstract', 'summary'], '')).strip()
    year = _to_int(_first(raw, ['year', 'pub_year', 'publication_year', 'date', 'issued'], None))
    venue = str(_first(raw, ['venue', 'journal', 'source_name', 'publication', 'container'], '') or '').strip()
    authors = _maybe_list(_first(raw, ['authors', 'author'], []))
    doi = str(_first(raw, ['doi', 'DOI'], '') or '').strip()
    urls = _maybe_list(_first(raw, ['url', 'urls', 'link', 'links'], []))
    keywords = _maybe_list(_first(raw, ['keywords', 'terms', 'concepts'], []))
    declared_type = str(_first(raw, ['study_type', 'design', 'article_type', 'doc_type', 'type'], '') or '').strip()
    blocks = []
    source_kind = 'none'
    passages = raw.get('passages')
    sections = raw.get('sections')
    fulltext = _first(raw, ['full_text', 'fulltext', 'text', 'content', 'body', 'manuscript'], None)
    fpath = _first(raw, ['file', 'path', 'filename'], None)
    if isinstance(fpath, str) and base_dir is not None:
        p = Path(fpath)
        if not p.is_absolute():
            cand = Path(base_dir) / p
            if cand.is_file():
                p = cand
        if p.is_file():
            if p.suffix.lower() in TEXT_SUFFIXES:
                fulltext = read_text(p)
                source_kind = 'file'
                notes.append('text_loaded_from:' + p.name)
            else:
                notes.append('unsupported_binary_source:' + p.name)
        else:
            notes.append('source_file_missing:' + p.name)
    if isinstance(passages, list) and passages:
        for pg in passages:
            if isinstance(pg, str):
                sub = parse_blocks(pg, cid, 1, 'body')
            elif isinstance(pg, dict):
                txt = _as_text(pg.get('text') or pg.get('content') or pg.get('quote') or '')
                pno = _to_int(pg.get('page', pg.get('page_number', pg.get('p', 1)))) or 1
                sec = str(pg.get('section') or pg.get('heading') or 'body')
                sub = parse_blocks(txt, cid, pno, sec)
            else:
                sub = []
            blocks.extend(sub)
        source_kind = 'passages'
    elif isinstance(sections, dict) and sections:
        for name in sections:
            txt = _as_text(sections[name])
            h = str(name).strip()
            m = re.search(r'[0-9]+', h)
            pno = int(m.group(0)) if m else 1
            clean = re.sub(r'^[ \t]*(?:page|p\.)[ \t]*[0-9]+[ \t]*[:：.-]?[ \t]*', '', h, flags=re.I) or 'body'
            blocks.extend(parse_blocks(txt, cid, pno, clean))
        source_kind = 'sections'
    elif fulltext not in (None, ''):
        blocks = parse_blocks(_as_text(fulltext), cid, 1, 'body')
        source_kind = 'full_text'
    elif abstract:
        blocks = parse_blocks(abstract, cid, 1, 'Abstract')
        source_kind = 'abstract'
    for i, b in enumerate(blocks):
        b['block_id'] = '%s-b%03d' % (cid, i)
        b['paragraph'] = i
    if not abstract:
        abs_parts = [b['text'] for b in blocks if str(b.get('section', '')).strip().lower() in ('abstract', 'summary', '摘要')]
        if abs_parts:
            abstract = (NL + NL).join(abs_parts).strip()
    has_body = any(str(b.get('section', '')).strip().lower() not in ('abstract', 'summary', '') for b in blocks)
    avail = _map_availability(raw, source_kind, bool(abstract))
    if avail == 'full_text' and not has_body:
        notes.append('full_text_declared_but_only_abstract_available')
        avail = 'abstract_only' if abstract else 'metadata_only'
    missing = []
    if not title:
        missing.append('title')
    if not abstract:
        missing.append('abstract')
    if year is None:
        missing.append('year')
    if not venue:
        missing.append('venue')
    if not authors:
        missing.append('authors')
    if not doi:
        missing.append('doi')
    if not urls and not any(raw.get(k) for k in ('pmid', 'pmcid', 'arxiv_id')):
        missing.append('identifier_url')
    extra = {}
    for k in EXTRA_SCALARS:
        if k in raw and isinstance(raw[k], (str, int, float, bool)):
            extra[k] = raw[k]
    return {
        'doc_id': cid, 'title': title, 'abstract': abstract, 'year': year, 'venue': venue,
        'authors': authors, 'doi': doi, 'urls': urls, 'keywords': keywords,
        'study_type_declared': declared_type, 'availability': avail, 'source_kind': source_kind,
        'blocks': blocks, 'missing_fields': missing, 'notes': sorted(set(notes)),
        'input_index': idx, 'extra': extra,
    }

def _scan_input_files(base, notes):
    if base is None:
        return []
    out = []
    try:
        paths = sorted((p for p in Path(base).iterdir() if p.is_file()), key=lambda p: p.name.lower())
    except OSError as e:
        notes.append('input_dir_unreadable:' + str(e.strerror))
        return []
    for p in paths:
        low = p.name.lower()
        if low in ('task.md', 'case.json', 'readme.md') or low.startswith('.'):
            continue
        if p.suffix.lower() not in ('.txt', '.md', '.markdown'):
            notes.append('skipped_non_text_file:' + p.name)
            continue
        if p.stat().st_size > 400 * 1024:
            notes.append('skipped_large_file:' + p.name)
            continue
        try:
            body = read_text(p)
        except ValueError:
            notes.append('unreadable_file:' + p.name)
            continue
        out.append({'id': p.stem, 'title': p.stem, 'full_text': body, 'source': 'directory_scan', 'file': p.name})
    return out

def normalize_case(obj, input_dir=None):
    if not isinstance(obj, dict):
        raise ValueError('case JSON must be an object, got ' + type(obj).__name__)
    base = Path(input_dir) if input_dir else None
    notes = []
    case_id = str(_first(obj, ['case_id', 'caseId', 'id', 'task_id'], '') or 'unknown-case').strip()
    query = _as_text(_first(obj, ['research_question', 'question', 'research_query', 'query', 'topic', 'objective', 'title'], '')).strip()
    raw_cands = None
    found_key = None
    for k in CAND_KEYS:
        if k in obj and isinstance(obj.get(k), list):
            raw_cands = obj[k]
            found_key = k
            break
    if raw_cands is None:
        for k in ('input', 'search', 'data', 'payload', 'case', 'materials'):
            sub = obj.get(k)
            if isinstance(sub, dict):
                for kk in CAND_KEYS:
                    if isinstance(sub.get(kk), list):
                        raw_cands = sub[kk]
                        found_key = k + '.' + kk
                        break
            if raw_cands is not None:
                break
    if raw_cands is None:
        raw_cands = _scan_input_files(base, notes)
        found_key = 'directory_scan'
        if not raw_cands:
            notes.append('no_candidate_list_and_no_text_files_found')
    if found_key:
        notes.append('candidate_source:' + found_key)
    cands = [normalize_candidate(x, i, base) for i, x in enumerate(raw_cands)]
    crit_src = _first(obj, ['criteria', 'eligibility', 'screening_criteria', 'inclusion_exclusion'], None)
    incl = _crit_list(_first(obj, ['inclusion_criteria', 'include_criteria', 'inclusion'], None))
    excl = _crit_list(_first(obj, ['exclusion_criteria', 'exclude_criteria', 'exclusion'], None))
    ymin = _to_int(_first(obj, ['year_min', 'min_year'], None))
    ymax = _to_int(_first(obj, ['year_max', 'max_year'], None))
    if isinstance(crit_src, dict):
        if not incl:
            incl = _crit_list(_first(crit_src, ['inclusion', 'include', 'inclusion_criteria'], None))
        if not excl:
            excl = _crit_list(_first(crit_src, ['exclusion', 'exclude', 'exclusion_criteria'], None))
        if ymin is None:
            ymin = _to_int(_first(crit_src, ['year_min', 'min_year'], None))
        if ymax is None:
            ymax = _to_int(_first(crit_src, ['year_max', 'max_year'], None))
    contract = _first(obj, ['output_contract', 'outputContract', 'contract', 'required_output', 'required_fields'], None)
    fields = []
    if isinstance(contract, dict):
        inner = contract.get('fields') if isinstance(contract.get('fields'), (dict, list)) else None
        src = inner if inner is not None else contract
        if isinstance(src, dict):
            fields = [str(k) for k in src.keys()]
        elif isinstance(src, list):
            for f in src:
                if isinstance(f, dict):
                    nm = f.get('name') or f.get('field') or f.get('key')
                    if nm:
                        fields.append(str(nm))
                else:
                    fields.append(str(f))
    elif isinstance(contract, list):
        for f in contract:
            if isinstance(f, dict):
                nm = f.get('name') or f.get('field') or f.get('key')
                if nm:
                    fields.append(str(nm))
            else:
                fields.append(str(f))
    clean = []
    seen = set()
    for f in fields:
        if f and f not in seen:
            seen.add(f)
            clean.append(f)
    return {
        'schema': SCHEMA, 'case_id': case_id, 'query': query, 'candidates': cands, 'notes': notes,
        'criteria': {'include': incl, 'exclude': excl, 'year_min': ymin, 'year_max': ymax},
        'contract_fields': clean, 'contract_raw': contract if isinstance(contract, dict) else {},
    }

def compact_case(case):
    return {
        'schema': case.get('schema'), 'case_id': case.get('case_id'), 'query': case.get('query'),
        'criteria': case.get('criteria'), 'contract_fields': case.get('contract_fields'),
        'notes': case.get('notes'), 'candidate_count': len(case.get('candidates', [])),
        'candidates': [{'doc_id': c['doc_id'], 'title': c['title'], 'year': c['year'],
                        'availability': c['availability'], 'blocks': len(c['blocks']),
                        'missing_fields': c['missing_fields'], 'study_type_declared': c['study_type_declared'],
                        'notes': c['notes']} for c in case.get('candidates', [])],
    }
