'''search-quality: tolerant input loading and text normalization (stdlib only).'''
from __future__ import annotations
import json
import re
import zlib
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
CAND_KEYS = ('candidates', 'records', 'documents', 'papers', 'articles', 'items', 'results', 'studies', 'search_results', 'works', 'hits', 'corpus', 'library', 'bibliography', 'collection', 'sources', 'docs')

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
    if isinstance(v, dict):
        for k in ('keyword', 'keywords', 'url', 'value', 'items', 'list', 'name', 'text'):
            if isinstance(v.get(k), (list, str, dict)):
                return _maybe_list(v[k])
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                x = x.get('name') or x.get('text') or x.get('keyword') or x.get('term') or x.get('value') or ''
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
        if 'abstract' in d or 'summary' in d:
            return 'abstract_only'
        if 'restrict' in d or 'paywall' in d or 'closed' in d or 'embargo' in d or 'subscription' in d or 'paid' in d:
            return 'restricted'
        if 'metadata' in d or d in ('none', 'no', 'unavailable', 'not_available', 'no_access'):
            return 'metadata_only'
        if 'full' in d or 'open' in d or 'complete' in d or 'free' in d or 'green' in d or 'gold' in d or 'hybrid' in d:
            pass
        else:
            declared = ''
    if source_kind in ('full_text', 'passages', 'sections', 'file'):
        return 'full_text'
    if declared:
        return 'full_text'
    if has_abstract:
        return 'abstract_only'
    return 'metadata_only'

EXTRA_SCALARS = ('pmid', 'pmcid', 'pmc', 'arxiv_id', 'arxiv', 'openalex_id', 'corpus_id', 'language', 'lang', 'publication_type', 'is_preprint', 'access_note', 'source', 'database', 'provider', 'retrieved_at', 'license', 'volume', 'issue', 'pages', 'publisher', 'isOpenAccess', 'is_open_access', 'inEPMC', 'in_pmc', 'hasPDF', 'has_pdf', 'citedByCount', 'cited_by_count', 'is_referenced_by_count', 'publicationStatus', 'publication_status', 'is_retracted', 'isRetracted')

KNOWN_RAW = set(['id', 'record_id', 'paper_id', 'candidate_id', 'case_id', 'title', 'name', 'abstract', 'summary', 'year', 'pub_year', 'publication_year', 'date', 'issued', 'venue', 'journal', 'source_name', 'publication', 'container', 'publisher', 'authors', 'author', 'doi', 'DOI', 'url', 'urls', 'link', 'links', 'keywords', 'terms', 'concepts', 'passages', 'sections', 'full_text', 'fulltext', 'text', 'content', 'body', 'manuscript', 'file', 'path', 'filename', 'availability', 'access', 'access_status', 'full_text_status', 'fulltext_status', 'evidence_level', 'study_type', 'design', 'article_type', 'doc_type', 'type'])

GENERIC_WORDS = set(('study studies papers article articles report reports reported describe described describes clear clearly adequate adequately sufficient sufficiently appropriate appropriately present presented given provide provided using used method methods author authors whether there their explicitly detailed detail poorly quality assess assessed assessment evaluate evaluated evaluation research result results finding findings data information evidence level based were was been being have has had does did done also more most less least such other than then them these those this that with from into during after before about over under between among within without might could should would may can will shall not and the for are but all any each both few many much some own same too very just only however moreover therefore thus overall general specific'.split()))

def _as_str(v):
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return ' '.join(x for x in (_as_str(y).strip() for y in v) if x).strip()
    if isinstance(v, dict):
        for k in ('title', 'name', 'value', 'text', 'url'):
            if v.get(k):
                return _as_str(v[k])
        return ''
    return str(v)

TAG_RX = re.compile(r'</?[a-zA-Z][a-zA-Z0-9:_-]*(?:\s[^<>]{0,120})?/?>')
KNOWN_TAG_RX = re.compile(r'</?(?:jats:)?(?:p|title|sec|div|span|h[1-6]|br|sub|sup|italic|bold|em|strong|i|b|abstract|table|thead|tbody|tr|td|th|list|list-item|ref-list|xref|ext-link|caption|fig|label)\b[^<>]{0,120}?/?>', re.I)
ENTITIES = (('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&apos;', "'"), ('&#39;', "'"), ('&nbsp;', ' '))

def _has_markup(s):
    if len(TAG_RX.findall(s)) >= 3:
        return True
    return bool(KNOWN_TAG_RX.search(s))

def _clean_markup(text):
    s = str(text or '')
    if not _has_markup(s):
        return s
    s = re.sub(r'<jats:title[^>]*>', NL + NL + '## ', s, flags=re.I)
    s = re.sub(r'<h[1-4][^>]*>', NL + NL + '## ', s, flags=re.I)
    s = re.sub(r'</(?:jats:)?(?:p|title|sec|div|li|tr|h[1-4]|section|abstract)>', NL + NL, s, flags=re.I)
    s = re.sub(r'<(?:jats:)?(?:br|break)\s*/?>', NL, s, flags=re.I)
    s = TAG_RX.sub(' ', s)
    for a, b in ENTITIES:
        s = s.replace(a, b)
    s = re.sub(r'&#x([0-9a-fA-F]{1,5});', lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r'&#([0-9]{1,5});', lambda m: chr(int(m.group(1))), s)
    s = re.sub(r'[ \t]+', ' ', s)
    s = re.sub(r'\n{3,}', NL + NL, s)
    return s.strip()

def _to_year(v):
    if v is None or v == '' or isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if 1000 <= v <= 2999 else None
    if isinstance(v, dict):
        for k in ('date-parts', 'date_parts', 'year', 'value'):
            if k in v:
                y = _to_year(v[k])
                if y is not None:
                    return y
        return None
    if isinstance(v, list):
        for x in v:
            y = _to_year(x)
            if y is not None:
                return y
        return None
    m = re.search(r'(?<![0-9])(1[5-9][0-9]{2}|20[0-9]{2}|21[0-9]{2})(?![0-9])', str(v))
    if m:
        return int(m.group(1))
    return _to_int(v)

def _venue(raw):
    for k in ('venue', 'journal', 'journalTitle', 'journal_title', 'journalName', 'journal_name', 'source_name', 'publication', 'container', 'container-title', 'container_title', 'proceedingsTitle', 'bookTitle'):
        if raw.get(k) not in (None, '', [], {}):
            return _as_str(raw[k]).strip()
    ji = raw.get('journalInfo') or raw.get('journal_info')
    if isinstance(ji, dict):
        j = ji.get('journal') or ji.get('journal_title') or ji
        return _as_str(j).strip()
    return ''

def _author_name(x):
    if isinstance(x, str):
        return x.strip()
    if not isinstance(x, dict):
        return str(x).strip()
    for k in ('fullName', 'full_name', 'name', 'literal', 'display_name'):
        if x.get(k):
            return str(x[k]).strip()
    fam = x.get('family') or x.get('last') or x.get('surname') or ''
    giv = x.get('given') or x.get('first') or x.get('fore') or ''
    if fam or giv:
        return (str(giv) + ' ' + str(fam)).strip()
    return ''

def _authors(v):
    if v is None:
        return []
    if isinstance(v, dict):
        for k in ('author', 'authors', 'authorList', 'list', 'items'):
            if isinstance(v.get(k), (list, dict, str)):
                return _authors(v[k])
        nm = _author_name(v)
        return [nm] if nm else []
    if isinstance(v, str):
        parts = re.split(r';|,| and ', v)
    elif isinstance(v, list):
        parts = v
    else:
        parts = [v]
    out = []
    for x in parts:
        nm = _author_name(x)
        if nm:
            out.append(nm)
    return out

def _urls(v):
    if v is None:
        return []
    if isinstance(v, dict):
        for k in ('fullTextUrl', 'fullTextUrlList', 'urlList', 'urls', 'url', 'value', 'href'):
            if v.get(k) not in (None, '', [], {}):
                return _urls(v[k])
        return []
    items = [v] if isinstance(v, str) else (v if isinstance(v, list) else [v])
    out = []
    for x in items:
        if isinstance(x, dict):
            u = x.get('url') or x.get('value') or x.get('href') or ''
            if not u and x.get('fullTextUrl') not in (None, '', [], {}):
                out.extend(_urls(x.get('fullTextUrl')))
                continue
        else:
            u = x
        u = str(u).strip()
        if u:
            out.append(u)
    return out

def _norm_ref_doi(s):
    m = re.search(r'10\.[0-9]{4,9}/[^\s"<>]+', str(s or ''))
    return m.group(0).rstrip('.,;)') if m else ''

def _ref_list(v):
    if v is None:
        return []
    if isinstance(v, dict):
        for k in ('reference', 'references', 'referenceList', 'items', 'list'):
            if isinstance(v.get(k), (list, dict)):
                return _ref_list(v[k])
        v = [v]
    if isinstance(v, str):
        lines = [ln.strip() for ln in v.splitlines() if ln.strip()]
        return [{'ref_key': 'ref-%03d' % (i + 1), 'doi': _norm_ref_doi(ln), 'title': ln[:300], 'year': None, 'venue': '', 'authors': []} for i, ln in enumerate(lines)]
    if not isinstance(v, list):
        return []
    out = []
    for i, x in enumerate(v):
        if isinstance(x, str):
            out.append({'ref_key': 'ref-%03d' % (i + 1), 'doi': _norm_ref_doi(x), 'title': x.strip()[:300], 'year': None, 'venue': '', 'authors': []})
            continue
        if not isinstance(x, dict):
            continue
        key = str(x.get('key') or x.get('id') or x.get('ref_id') or ('ref-%03d' % (i + 1)))
        doi = _as_str(x.get('DOI') or x.get('doi') or x.get('DOI_URL') or '').strip()
        m = re.search(r'10\.[0-9]{4,9}/[^\s"<>]+', doi)
        if m:
            doi = m.group(0).rstrip('.,;)')
        title = _as_str(x.get('article-title') or x.get('article_title') or x.get('title') or x.get('unstructured') or '').strip()
        yr = _to_year(x.get('year') or x.get('issued') or x.get('publication-year') or x.get('publication_year'))
        venue = _as_str(x.get('journal-title') or x.get('journal_title') or x.get('journal') or x.get('container-title') or '').strip()
        auth = _authors(x.get('author') or x.get('authors') or x.get('authorString') or '')
        out.append({'ref_key': key, 'doi': doi, 'title': title[:300], 'year': yr, 'venue': venue[:200], 'authors': auth[:12]})
    return out

def _sections_blocks(cid, mapping):
    blocks = []
    for name in mapping:
        txt = _clean_markup(_as_text(mapping[name]))
        h = str(name).strip()
        m = re.search(r'[0-9]+', h)
        pno = int(m.group(0)) if m else 1
        clean = re.sub(r'^[ \t]*(?:page|p\.)[ \t]*[0-9]+[ \t]*[:：.-]?[ \t]*', '', h, flags=re.I) or 'body'
        blocks.extend(parse_blocks(txt, cid, pno, clean))
    return blocks

PDF_STR = re.compile(rb'\((?:\\.|[^()\\])*\)|<[0-9A-Fa-f \t\r\n]+>')
PDF_ESC = {'n': NL, 'r': NL, 't': ' ', 'b': '', 'f': ''}

def _pdf_decode(payload):
    out = payload.decode('latin-1')
    res = []
    i = 0
    n = len(out)
    while i < n:
        c = out[i]
        if c == '\\' and i + 1 < n:
            nx = out[i + 1]
            if nx in PDF_ESC:
                res.append(PDF_ESC[nx])
                i += 2
            elif nx in '()\\':
                res.append(nx)
                i += 2
            elif nx.isdigit():
                j = i + 1
                digs = ''
                while j < n and len(digs) < 3 and out[j] in '01234567':
                    digs += out[j]
                    j += 1
                try:
                    res.append(chr(int(digs, 8)))
                except Exception:
                    pass
                i = j
            else:
                res.append(nx)
                i += 1
        else:
            res.append(c)
            i += 1
    return ''.join(res)

def _pdf_strings(content):
    parts = []
    for m in PDF_STR.finditer(content):
        tok = m.group(0)
        if tok.startswith(b'('):
            parts.append(_pdf_decode(tok[1:-1]))
        else:
            hx = re.sub(rb'[^0-9A-Fa-f]', b'', tok[1:-1])
            if len(hx) % 2:
                hx += b'0'
            try:
                raw = bytes.fromhex(hx.decode('ascii'))
            except Exception:
                continue
            if raw[:2] == b'\xfe\xff':
                parts.append(raw[2:].decode('utf-16-be', 'ignore'))
            else:
                parts.append(raw.decode('latin-1', 'ignore'))
        parts.append(' ')
    return ''.join(parts)

def extract_pdf_text(path):
    raw = Path(path).read_bytes()
    chunks = []
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, re.S):
        data = m.group(1)
        text = None
        try:
            text = _pdf_strings(zlib.decompress(data))
        except Exception:
            text = None
        if text is None and (b' Tj' in data or b' TJ' in data) and len(data) < 500000:
            cand = _pdf_strings(data)
            if cand.strip():
                text = cand
        if text and text.strip():
            chunks.append(text)
    joined = ' '.join(chunks)
    joined = ''.join(ch if (ch in (NL, ' ') or ch.isprintable()) else ' ' for ch in joined)
    joined = re.sub(r'[ \t]+', ' ', joined)
    joined = re.sub(r'[ ]{2,}', ' ', joined).strip()
    letters = sum(1 for ch in joined if ch.isalpha())
    if len(joined) < 200 or letters < 80:
        return None
    printable = sum(1 for ch in joined if ch.isprintable() or ch in NL)
    if printable / float(len(joined)) < 0.9:
        return None
    return joined

def normalize_candidate(raw, idx, base_dir=None):
    if isinstance(raw, str):
        raw = {'text': raw}
    if not isinstance(raw, dict):
        raw = {'text': str(raw)}
    notes = []
    cid = str(_first(raw, ['id', 'record_id', 'paper_id', 'candidate_id', 'case_id', 'doi', 'DOI', 'pmid'], '') or '').strip()
    if not cid:
        cid = 'rec-%02d' % (idx + 1)
    title = _as_str(_first(raw, ['title', 'name'], '')).strip()
    abstract = _clean_markup(_as_text(_first(raw, ['abstract', 'summary', 'abstractText', 'abstract_text'], ''))).strip()
    year = _to_year(_first(raw, ['year', 'pub_year', 'pubYear', 'publication_year', 'year_published', 'published_year', 'published', 'published-print', 'published-online', 'published_print', 'published_online', 'firstPublicationDate', 'publicationDate', 'date', 'issued'], None))
    venue = _venue(raw)
    authors = _authors(_first(raw, ['authors', 'author', 'authorList', 'authorString', 'author_list'], []))
    doi = _as_str(_first(raw, ['doi', 'DOI', 'doi_url'], '')).strip()
    urls = _urls(_first(raw, ['url', 'urls', 'link', 'links', 'fullTextUrlList', 'fullTextUrl', 'fullTextURL', 'fulltext_url'], []))
    keywords = _maybe_list(_first(raw, ['keywords', 'terms', 'concepts', 'keywordList', 'keyword_list'], []))
    declared_type = _as_str(_first(raw, ['study_type', 'design', 'article_type', 'doc_type', 'publication_type', 'pub_type', 'pubType', 'type'], '')).strip()
    blocks = []
    source_kind = 'none'
    passages = raw.get('passages')
    sections = raw.get('sections')
    fulltext = _first(raw, ['full_text', 'fulltext', 'text', 'content', 'body', 'manuscript'], None)
    fpath = _first(raw, ['file', 'path', 'filename', 'file_path', 'fulltext_path', 'full_text_path', 'text_path', 'pdf_path', 'pdf', 'local_path'], None)
    if isinstance(fpath, dict):
        fpath = fpath.get('path') or fpath.get('name')
    if isinstance(fpath, str) and base_dir is not None:
        p = Path(fpath)
        if not p.is_absolute():
            cand = Path(base_dir) / p
            if cand.is_file():
                p = cand
        if p.is_file():
            suffix = p.suffix.lower()
            if suffix in TEXT_SUFFIXES:
                fulltext = _clean_markup(read_text(p))
                source_kind = 'file'
                notes.append('text_loaded_from:' + p.name)
            elif suffix == '.pdf':
                pdf_text = None
                try:
                    pdf_text = extract_pdf_text(p)
                except Exception:
                    pdf_text = None
                if pdf_text:
                    fulltext = pdf_text
                    source_kind = 'file'
                    notes.append('pdf_text_extracted:' + p.name)
                else:
                    notes.append('pdf_text_extraction_failed:' + p.name)
            else:
                notes.append('unsupported_binary_source:' + p.name)
        else:
            notes.append('source_file_missing:' + p.name)
    if isinstance(passages, list) and passages:
        for pg in passages:
            if isinstance(pg, str):
                sub = parse_blocks(pg, cid, 1, 'body')
            elif isinstance(pg, dict):
                txt = _clean_markup(_as_text(pg.get('text') or pg.get('content') or pg.get('quote') or ''))
                pno = _to_int(pg.get('page', pg.get('page_number', pg.get('p', 1)))) or 1
                sec = str(pg.get('section') or pg.get('heading') or 'body')
                sub = parse_blocks(txt, cid, pno, sec)
            else:
                sub = []
            blocks.extend(sub)
        source_kind = 'passages'
    elif isinstance(sections, dict) and sections:
        blocks = _sections_blocks(cid, sections)
        source_kind = 'sections'
    elif isinstance(fulltext, dict) and fulltext:
        blocks = _sections_blocks(cid, fulltext)
        source_kind = 'sections'
    elif fulltext not in (None, ''):
        blocks = parse_blocks(_clean_markup(_as_text(fulltext)), cid, 1, 'body')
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
    if not urls and not doi and not any(raw.get(k) for k in ('pmid', 'pmcid', 'pmc', 'arxiv_id', 'arxiv', 'openalex_id')):
        missing.append('identifier_url')
    extra = {}
    for k in EXTRA_SCALARS:
        if k in raw and isinstance(raw[k], (str, int, float, bool)):
            extra[k] = raw[k]
    refs = _ref_list(_first(raw, ['reference', 'references', 'referenceList', 'reference_list'], None))
    return {
        'doc_id': cid, 'title': title, 'abstract': abstract, 'year': year, 'venue': venue,
        'authors': authors, 'doi': doi, 'urls': urls, 'keywords': keywords,
        'study_type_declared': declared_type, 'availability': avail, 'source_kind': source_kind,
        'blocks': blocks, 'missing_fields': missing, 'notes': sorted(set(notes)),
        'references': refs, 'input_index': idx, 'extra': extra,
    }

def _record_candidates_from_json(obj):
    best = []

    def consider(lst):
        if isinstance(lst, list):
            recs = [x for x in lst if isinstance(x, dict) and any(k in x for k in ('title', 'DOI', 'doi', 'abstract', 'abstractText', 'id'))]
            if len(recs) > len(best):
                best[:] = recs

    def walk(o, depth=0):
        if depth > 3 or not isinstance(o, (dict, list)):
            return
        if isinstance(o, list):
            consider(o)
            return
        if any(k in o for k in ('title', 'DOI', 'doi')):
            consider([o])
        for k in ('message', 'items', 'works', 'resultList', 'result', 'records', 'documents', 'papers', 'results', 'data', 'candidates', 'response', 'hits', 'corpus', 'library'):
            if k in o:
                walk(o[k], depth + 1)

    walk(obj)
    return best

def _scan_input_files(base, notes):
    if base is None:
        return []
    out = []
    try:
        paths = sorted((p for p in Path(base).iterdir() if p.is_file()), key=lambda p: p.name.lower())
    except OSError as e:
        notes.append('input_dir_unreadable:' + str(e.strerror))
        return []
    skip_names = ('task.md', 'case.json', 'readme.md', 'resources.yaml', 'environment.yaml', 'manifest.json')
    skip_stems = ('reference', 'query', 'rubric', 'import', 'state', 'criteria', 'log', 'history', 'contract', 'manifest', 'timeline', 'queries')
    for p in paths:
        low = p.name.lower()
        stem = p.stem.lower()
        if low in skip_names or low.startswith('.'):
            continue
        if p.stat().st_size > 400 * 1024:
            notes.append('skipped_large_file:' + p.name)
            continue
        suffix = p.suffix.lower()
        if suffix in ('.txt', '.md', '.markdown', '.csv', '.tsv', '.html', '.htm', '.xml'):
            try:
                body = _clean_markup(read_text(p))
            except ValueError:
                notes.append('unreadable_file:' + p.name)
                continue
            out.append({'id': p.stem, 'title': p.stem, 'full_text': body, 'source': 'directory_scan', 'file': p.name})
            continue
        if suffix == '.json':
            if any(w in stem for w in skip_stems):
                notes.append('skipped_state_or_index_json:' + p.name)
                continue
            try:
                obj = read_json(p)
            except ValueError:
                notes.append('unreadable_file:' + p.name)
                continue
            recs = _record_candidates_from_json(obj)
            if recs:
                for rec in recs:
                    rec2 = dict(rec)
                    rec2.setdefault('source', 'directory_json_scan')
                    rec2.setdefault('source_file', p.name)
                    out.append(rec2)
                notes.append('json_records_loaded:%s:%d' % (p.name, len(recs)))
            else:
                notes.append('skipped_non_record_json:' + p.name)
            continue
        if suffix == '.pdf':
            try:
                body = extract_pdf_text(p)
            except Exception:
                body = None
            if body:
                out.append({'id': p.stem, 'title': p.stem, 'full_text': body, 'source': 'directory_pdf_scan', 'file': p.name})
                notes.append('pdf_text_extracted:' + p.name)
            else:
                notes.append('skipped_unparseable_pdf:' + p.name)
            continue
        notes.append('skipped_non_text_file:' + p.name)
    return out

NON_CANDIDATE_KEYS = ('rubric', 'quality_rubric', 'rubric_items', 'appraisal_items', 'quality_checklist', 'checklist',
                      'quality_items', 'assessment_items', 'quality_criteria', 'criteria', 'eligibility',
                      'screening_criteria', 'inclusion_exclusion', 'inclusion_criteria', 'exclusion_criteria',
                      'output_contract', 'outputContract', 'contract', 'required_output', 'required_fields',
                      'queries', 'query_log', 'search_log', 'iterations', 'rounds', 'workflow', 'workflow_trace',
                      'import_state', 'imports', 'incremental_import', 'import_history', 'previous_state', 'history',
                      'local_state', 'reference_graph', 'citation_graph', 'retained_reference_graph', 'tracking',
                      'provenance', 'steps', 'reference', 'references', 'referenceList', 'reference_list')

RECORD_HINTS = ('abstract', 'abstractText', 'author', 'authorString', 'authorList', 'issued', 'published', 'pubYear', 'container-title', 'journalTitle', 'venue')

def _nested_candidates(obj):
    out = []
    seen = set()

    def add(x):
        if not isinstance(x, dict) or not any(k in x for k in ('title', 'DOI', 'doi', 'abstract', 'abstractText')):
            return
        try:
            key = repr(sorted((str(k), repr(v)[:200]) for k, v in x.items()))
        except Exception:
            key = repr(x)
        if key not in seen:
            seen.add(key)
            out.append(x)

    def walk(o, depth):
        if depth > 4:
            return
        if isinstance(o, list):
            for x in o:
                add(x)
            return
        if not isinstance(o, dict):
            return
        if any(k in o for k in ('title', 'DOI', 'doi')) and any(h in o for h in RECORD_HINTS):
            add(o)
        for k, v in o.items():
            if k in NON_CANDIDATE_KEYS:
                continue
            if isinstance(v, (dict, list)):
                walk(v, depth + 1)
    walk(obj, 0)
    return out

def normalize_case(obj, input_dir=None):
    if not isinstance(obj, dict):
        raise ValueError('case JSON must be an object, got ' + type(obj).__name__)
    base = Path(input_dir) if input_dir else None
    notes = []
    case_id = str(_first(obj, ['case_id', 'caseId', 'id', 'task_id'], '') or 'unknown-case').strip()
    query = _as_text(_first(obj, ['research_question', 'question', 'research_query', 'search_query', 'search_queries', 'queries', 'query', 'topic', 'objective', 'research_topic', 'information_need', 'title'], '')).strip()
    raw_cands = None
    found_key = None
    for k in CAND_KEYS:
        if k in obj and isinstance(obj.get(k), list):
            raw_cands = obj[k]
            found_key = k
            break
    if raw_cands is None:
        for k in ('input', 'search', 'data', 'payload', 'case', 'materials', 'corpus', 'library', 'collection', 'source_data'):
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
        recs = _nested_candidates(obj)
        if recs:
            raw_cands = recs
            found_key = 'nested_record_scan'
    if raw_cands is None:
        raw_cands = _scan_input_files(base, notes)
        found_key = 'directory_scan'
        if not raw_cands:
            notes.append('no_candidate_list_and_no_text_files_found')
    if found_key:
        notes.append('candidate_source:' + found_key)
    cands = [normalize_candidate(x, i, base) for i, x in enumerate(raw_cands)]
    crit_src = _first(obj, ['criteria', 'eligibility', 'screening_criteria', 'inclusion_exclusion'], None)
    incl = _crit_list(_first(obj, ['inclusion_criteria', 'include_criteria', 'inclusion', 'include_terms', 'must_include'], None))
    excl = _crit_list(_first(obj, ['exclusion_criteria', 'exclude_criteria', 'exclusion', 'exclude_terms', 'exclusions', 'exclude'], None))
    ymin = _to_int(_first(obj, ['year_min', 'min_year', 'year_from', 'from_year', 'start_year'], None))
    ymax = _to_int(_first(obj, ['year_max', 'max_year', 'year_to', 'to_year', 'end_year'], None))
    yrange = _first(obj, ['year_range', 'years', 'date_range'], None)
    if isinstance(yrange, (list, tuple)) and len(yrange) == 2:
        if ymin is None:
            ymin = _to_int(yrange[0])
        if ymax is None:
            ymax = _to_int(yrange[1])
    elif isinstance(yrange, dict):
        if ymin is None:
            ymin = _to_int(_first(yrange, ['min', 'from', 'start'], None))
        if ymax is None:
            ymax = _to_int(_first(yrange, ['max', 'to', 'end'], None))
    if isinstance(crit_src, dict):
        if not incl:
            incl = _crit_list(_first(crit_src, ['inclusion', 'include', 'inclusion_criteria', 'include_criteria', 'include_terms'], None))
        if not excl:
            excl = _crit_list(_first(crit_src, ['exclusion', 'exclude', 'exclusion_criteria', 'exclude_criteria', 'exclude_terms', 'exclusions'], None))
        if ymin is None:
            ymin = _to_int(_first(crit_src, ['year_min', 'min_year', 'year_from', 'from_year', 'start_year'], None))
        if ymax is None:
            ymax = _to_int(_first(crit_src, ['year_max', 'max_year', 'year_to', 'to_year', 'end_year'], None))
        cr = _first(crit_src, ['year_range', 'years', 'date_range'], None)
        if isinstance(cr, (list, tuple)) and len(cr) == 2:
            if ymin is None:
                ymin = _to_int(cr[0])
            if ymax is None:
                ymax = _to_int(cr[1])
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
    workflow = {}
    for k in WORKFLOW_KEYS:
        if k in obj and obj[k] not in (None, '', [], {}):
            workflow[k] = obj[k]
    input_rubric = _normalize_rubric(_first(obj, RUBRIC_KEYS, None))
    return {
        'schema': SCHEMA, 'case_id': case_id, 'query': query, 'candidates': cands, 'notes': notes,
        'criteria': {'include': incl, 'exclude': excl, 'year_min': ymin, 'year_max': ymax},
        'contract_fields': clean, 'contract_raw': contract if isinstance(contract, dict) else {},
        'workflow_input': workflow, 'input_rubric': input_rubric,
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

WORKFLOW_KEYS = ('queries', 'query_log', 'search_log', 'iterations', 'rounds', 'workflow', 'workflow_trace',
                 'import_state', 'imports', 'incremental_import', 'import_history', 'previous_state', 'history',
                 'local_state', 'reference_graph', 'citation_graph', 'retained_reference_graph', 'tracking',
                 'provenance', 'steps')
RUBRIC_KEYS = ('rubric', 'quality_rubric', 'rubric_items', 'appraisal_items', 'quality_checklist', 'checklist',
               'quality_items', 'assessment_items', 'quality_criteria')
RUBRIC_CUE_STOP = set(GENERIC_WORDS) | set(('considered', 'addressed', 'handled', 'specified', 'stated', 'mentioned', 'documented', 'trial', 'trials', 'participants', 'patients', 'subjects', 'people', 'item', 'items', 'reported', 'described', 'presented', 'provided', 'complete', 'completely', 'ensured', 'ensure', 'avoid', 'avoided'))
RUBRIC_DIMENSION_HINTS = (
    ('measurement', ('outcome', 'measure', 'instrument', 'valid', 'reliab', 'endpoint', 'scale', 'tool', 'blinded assessment', '指标', '测量', '结局', '信度', '效度')),
    ('sample', ('sample', 'participant', 'subject', 'patient', 'size', 'sampling', 'recruit', 'enrol', 'inclusion', 'exclusion', 'attrition', 'follow-up', 'loss to follow', 'respondent', '样本', '抽样', '纳排', '失访')),
    ('design', ('design', 'random', 'control', 'comparator', 'blind', 'mask', 'allocat', 'conceal', 'protocol', 'sequence', 'study type', '设计', '随机', '对照', '盲法', '分配', '隐匿')),
)
RUBRIC_DEFAULT_DIM_DOMAIN = {'design': 'other', 'sample': 'selection', 'measurement': 'detection_measurement', 'analysis_reporting': 'reporting'}

def _str_list(v):
    if v is None:
        return []
    if isinstance(v, str):
        parts = re.split(r'[;；]', v)
    elif isinstance(v, (list, tuple)):
        parts = []
        for x in v:
            if isinstance(x, dict):
                parts.append(str(x.get('text') or x.get('name') or x.get('value') or ''))
            else:
                parts.append(str(x))
    else:
        parts = [str(v)]
    out = []
    for x in parts:
        x = x.strip()
        if x:
            out.append(x)
    return out

def _derive_cues(text):
    src = str(text or '')
    low = src.lower()
    cues = []
    for m in re.finditer(r'[a-z][a-z-]{4,}', low):
        w = m.group(0).strip('-')
        if len(w) < 5 or w in RUBRIC_CUE_STOP or (w.endswith('ing') and len(w) < 7):
            continue
        if w not in cues:
            cues.append(w)
        if len(cues) >= 6:
            break
    if len(cues) < 8:
        for m in re.finditer('[' + chr(0x4e00) + '-' + chr(0x9fff) + ']+', src):
            run = m.group(0)
            for j in range(max(0, len(run) - 1)):
                bg = run[j:j + 2]
                if bg in ('是否', '研究', '报告', '文献', '评价', '质量', '论文', '文章', '试验', '作者', '结果'):
                    continue
                if bg not in cues:
                    cues.append(bg)
                if len(cues) >= 8:
                    break
            if len(cues) >= 8:
                break
    return cues[:8]

def _guess_dimension(text):
    low = str(text or '').lower()
    for dim, keys in RUBRIC_DIMENSION_HINTS:
        for k in keys:
            if k in low:
                return dim
    return 'analysis_reporting'

def _normalize_rubric(raw):
    if raw in (None, '', [], {}):
        return []
    if isinstance(raw, str):
        raw = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if isinstance(raw, dict):
        sub = None
        for k in ('items', 'checkpoints', 'criteria', 'questions', 'fields', 'dimensions', 'rubric'):
            if isinstance(raw.get(k), (list, dict)):
                sub = raw[k]
                break
        if sub is None:
            converted = []
            for k, v in raw.items():
                if isinstance(v, dict):
                    item = dict(v)
                    item.setdefault('id', k)
                    converted.append(item)
                else:
                    converted.append({'id': k, 'question': str(v)})
            sub = converted
        raw = sub
    if isinstance(raw, dict):
        converted = []
        for k, v in raw.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault('id', k)
                converted.append(item)
            else:
                converted.append({'id': k, 'question': str(v)})
        raw = converted
    if not isinstance(raw, list):
        return []
    try:
        from sq_rules import DIM_LABELS, DOMAIN_ORDER
    except Exception:
        DIM_LABELS = {'design': '研究设计', 'sample': '样本与抽样', 'measurement': '测量与结局', 'analysis_reporting': '统计分析与报告完整性'}
        DOMAIN_ORDER = ('selection', 'performance_detection', 'attrition', 'detection_measurement', 'reporting', 'funding', 'other')
    seen = set()
    items = []
    for i, it in enumerate(raw):
        if isinstance(it, str):
            it = {'question': it}
        if not isinstance(it, dict):
            continue
        q = ''
        for k in ('question', 'text', 'name', 'item', 'description', 'criterion', 'requirement', 'label', 'title'):
            if it.get(k) not in (None, '', [], {}):
                q = _as_str(it[k]).strip()
                break
        if not q:
            continue
        iid = ''
        for k in ('id', 'item_id', 'code', 'key', 'number', 'no'):
            if it.get(k) not in (None, ''):
                iid = str(it[k]).strip()[:24]
                break
        if not iid:
            iid = 'Q%02d' % (i + 1)
        base_id = iid
        n = 2
        while iid in seen:
            iid = base_id + '-' + str(n)
            n += 1
        seen.add(iid)
        dim_raw = ''
        for k in ('dimension', 'dim', 'category', 'domain'):
            if it.get(k) not in (None, ''):
                dim_raw = str(it[k]).strip()
                break
        dim = None
        lowdim = dim_raw.lower()
        for known in DIM_LABELS:
            if known in lowdim or DIM_LABELS[known] in dim_raw:
                dim = known
                break
        if dim is None:
            dim = _guess_dimension(dim_raw + ' ' + q)
        bias_raw = ''
        for k in ('bias_domain', 'domain_code', 'bias'):
            if it.get(k) not in (None, ''):
                bias_raw = str(it[k]).strip().lower()
                break
        bias_domain = bias_raw if bias_raw in DOMAIN_ORDER else RUBRIC_DEFAULT_DIM_DOMAIN.get(dim, 'other')
        explicit = []
        for k in ('cues', 'keywords', 'evidence_cues', 'terms', 'indicators', 'markers', 'signals'):
            explicit.extend(_str_list(it.get(k)))
        risks = []
        for k in ('risk_cues', 'risk_keywords', 'red_flags', 'risks', 'warning_signs'):
            risks.extend(_str_list(it.get(k)))
        if explicit:
            cues = explicit[:12]
            cue_source = 'explicit'
        else:
            cues = _derive_cues(q)
            cue_source = 'derived'
        items.append({'id': iid, 'dimension': dim, 'dimension_label': DIM_LABELS.get(dim, dim), 'question': q,
                      'cues': cues, 'risk_cues': risks[:12], 'bias_domain': bias_domain,
                      'cue_source': cue_source, 'types': ['all']})
    return items
