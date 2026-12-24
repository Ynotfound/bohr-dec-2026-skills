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
TEXT_SUFFIXES = {'.txt', '.md', '.markdown', '.csv', '.tsv', '.json', '.yaml', '.yml', '.html', '.htm', '.xml'}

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
SENT_END = re.compile(r'[。！？!?]+|\.(?=[ \t\r\n]|$)')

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
    if source_kind in ('full_text', 'passages', 'sections', 'file', 'pages'):
        return 'full_text'
    if declared:
        return 'full_text'
    if has_abstract:
        return 'abstract_only'
    return 'metadata_only'

EXTRA_SCALARS = ('pmid', 'pmcid', 'pmc', 'arxiv_id', 'arxiv', 'openalex_id', 'corpus_id', 'language', 'lang', 'publication_type', 'is_preprint', 'access_note', 'source', 'database', 'provider', 'retrieved_at', 'license', 'volume', 'issue', 'pages', 'publisher', 'isOpenAccess', 'is_open_access', 'inEPMC', 'in_pmc', 'hasPDF', 'has_pdf', 'citedByCount', 'cited_by_count', 'is_referenced_by_count', 'publicationStatus', 'publication_status', 'is_retracted', 'isRetracted', 'is_fixture', 'fixture', 'synthetic', 'synthetic_fixture', 'input_fixture', 'data_origin', 'record_origin')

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
    try:
        st = _pdf_extract_structured(raw)
    except Exception:
        st = None
    if st and _pdf_text_ok(st):
        return st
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
    if not _pdf_text_ok(joined):
        return None
    return joined

def normalize_candidate(raw, idx, base_dir=None):
    if isinstance(raw, str):
        raw = {'text': raw}
    if not isinstance(raw, dict):
        raw = {'text': str(raw)}
    notes = []
    cid = str(_first(raw, ['id', 'doc_id', 'document_id', 'documentId', 'record_id', 'recordId', 'paper_id', 'paperId', 'item_id', 'itemId', 'source_id', 'sourceId', 'candidate_id', 'case_id', 'key', 'slug', 'uid', 'doi', 'DOI', 'pmid'], '') or '').strip()
    if not cid:
        cid = 'rec-%02d' % (idx + 1)
    title = _as_str(_first(raw, ['title', 'name'], '')).strip()
    abstract = _clean_markup(_as_text(_first(raw, ['abstract', 'summary', 'abstractText', 'abstract_text'], ''))).strip()
    year = _to_year(_first(raw, ['year', 'pub_year', 'pubYear', 'publication_year', 'year_published', 'published_year', 'published', 'published-print', 'published-online', 'published_print', 'published_online', 'firstPublicationDate', 'publicationDate', 'date', 'issued'], None))
    venue = _venue(raw)
    authors = _authors(_first(raw, ['authors', 'author', 'authorList', 'authorString', 'author_list'], []))
    doi = _as_str(_first(raw, ['doi', 'DOI', 'doi_url'], '')).strip()
    aid_ids = {}
    aids = raw.get('articleids') or raw.get('articleIds') or raw.get('article_ids')
    if isinstance(aids, dict):
        aids = [aids]
    if isinstance(aids, list):
        for a in aids:
            if not isinstance(a, dict):
                continue
            typ = str(a.get('idtype') or a.get('id_type') or a.get('type') or '').lower()
            val = str(a.get('value') or a.get('id') or '').strip()
            if not val:
                continue
            if 'doi' in typ and not doi:
                doi = val
            elif 'pmc' in typ:
                aid_ids.setdefault('pmcid', val if val.upper().startswith('PMC') else 'PMC' + val)
            elif 'pubmed' in typ or typ == 'pmid':
                aid_ids.setdefault('pmid', val)
    urls = _urls(_first(raw, ['url', 'urls', 'link', 'links', 'fullTextUrlList', 'fullTextUrl', 'fullTextURL', 'fulltext_url'], []))
    keywords = _maybe_list(_first(raw, ['keywords', 'terms', 'concepts', 'keywordList', 'keyword_list'], []))
    declared_type = _as_str(_first(raw, ['study_type', 'design', 'article_type', 'doc_type', 'publication_type', 'pub_type', 'pubType', 'type'], '')).strip()
    blocks = []
    source_kind = 'none'
    passages = raw.get('passages')
    sections = raw.get('sections')
    pages = raw.get('pages')
    fulltext = _first(raw, ['full_text', 'fulltext', 'fulltext_text', 'extracted_text', 'article_text', 'plain_text', 'text_content', 'textContent', 'ocr_text', 'text', 'content', 'body', 'manuscript'], None)
    fpath = _first(raw, ['file', 'path', 'filename', 'file_path', 'fulltext_path', 'full_text_path', 'text_path', 'pdf_path', 'pdf', 'local_path', 'document_path', 'document_file', 'text_file', 'fulltext_file', 'content_path', 'source_path', 'pdf_file', 'local_file', 'extracted_text_path', 'ocr_text_path'], None)
    if isinstance(fpath, dict):
        fpath = fpath.get('path') or fpath.get('name')
    if isinstance(fpath, str) and base_dir is not None:
        if chr(92) in fpath and not re.match(r'^[A-Za-z]:', fpath):
            fpath = fpath.replace(chr(92), '/')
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
    elif isinstance(pages, list) and pages:
        for pi, pg in enumerate(pages):
            if isinstance(pg, str):
                sub = parse_blocks(pg, cid, pi + 1, 'body')
            elif isinstance(pg, dict):
                txt = _clean_markup(_as_text(pg.get('text') or pg.get('content') or pg.get('body') or ''))
                pno = _to_int(pg.get('page', pg.get('page_number', pg.get('number', pg.get('p'))))) or (pi + 1)
                sec = str(pg.get('section') or pg.get('heading') or 'body')
                sub = parse_blocks(txt, cid, pno, sec)
            else:
                sub = []
            blocks.extend(sub)
        source_kind = 'pages'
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
    for k, v in raw.items():
        lk = str(k).lower()
        if k in extra or not isinstance(v, (str, int, float, bool)):
            continue
        if 'fixture' in lk or 'synthetic' in lk:
            extra[k] = v
    for k, v in aid_ids.items():
        if k not in extra:
            extra[k] = v
    refs = _ref_list(_first(raw, ['reference', 'references', 'referenceList', 'reference_list'], None))
    if not refs:
        refs = _ref_list(_first(raw, ['refs', 'cited_references', 'reference_ids', 'reference_list_ids'], None))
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
    root = Path(base)
    try:
        paths = sorted((p for p in root.iterdir() if p.is_file()), key=lambda p: p.name.lower())
        subdirs = sorted((d for d in root.iterdir() if d.is_dir() and not d.name.startswith('.')), key=lambda d: d.name.lower())
        for d in subdirs:
            try:
                paths.extend(sorted((p for p in d.iterdir() if p.is_file()), key=lambda p: p.name.lower()))
            except OSError:
                continue
        paths = paths[:300]
    except OSError as e:
        notes.append('input_dir_unreadable:' + str(e.strerror))
        return []
    skip_names = ('task.md', 'case.json', 'readme.md', 'resources.yaml', 'environment.yaml', 'manifest.json')
    skip_stems = ('reference', 'query', 'rubric', 'import', 'state', 'criteria', 'log', 'history', 'contract', 'manifest', 'timeline', 'queries', 'workflow', 'iteration', 'round', 'rounds', 'graph', 'own16')
    for p in paths:
        low = p.name.lower()
        stem = p.stem.lower()
        if low in skip_names or low.startswith('.'):
            continue
        suffix = p.suffix.lower()
        try:
            size = p.stat().st_size
        except OSError:
            size = 0
        limit = 25 * 1024 * 1024 if suffix == '.pdf' else 400 * 1024
        if size > limit:
            notes.append('skipped_large_file:' + p.name)
            continue
        if suffix in ('.txt', '.md', '.markdown', '.csv', '.tsv', '.html', '.htm', '.xml'):
            try:
                body = _clean_markup(read_text(p))
            except ValueError:
                notes.append('unreadable_file:' + p.name)
                continue
            rel = p.relative_to(root).as_posix()
            out.append({'id': p.stem if p.parent == root else p.parent.name + '-' + p.stem, 'title': p.stem, 'full_text': body, 'source': 'directory_scan', 'file': rel})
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
                    rec2.setdefault('source_file', p.relative_to(root).as_posix())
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
                out.append({'id': p.stem if p.parent == root else p.parent.name + '-' + p.stem, 'title': p.stem, 'full_text': body, 'source': 'directory_pdf_scan', 'file': p.relative_to(root).as_posix()})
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

    def add(x, hint=None):
        if not isinstance(x, dict) or not any(k in x for k in ('title', 'DOI', 'doi', 'abstract', 'abstractText')):
            return
        if hint and not any(k in x for k in ('id', 'doc_id', 'document_id', 'record_id', 'paper_id', 'item_id', 'source_id', 'candidate_id', 'case_id', 'key', 'slug', 'uid')) and not x.get('DOI') and not x.get('doi'):
            x = dict(x)
            x['id'] = hint
        try:
            key = repr(sorted((str(k), repr(v)[:200]) for k, v in x.items()))
        except Exception:
            key = repr(x)
        if key not in seen:
            seen.add(key)
            out.append(x)

    def walk(o, depth, hint=None):
        if depth > 5:
            return
        if isinstance(o, list):
            for x in o:
                walk(x, depth + 1, None)
            return
        if not isinstance(o, dict):
            return
        if any(k in o for k in ('title', 'DOI', 'doi', 'abstract', 'abstractText')):
            if any(h in o for h in RECORD_HINTS) or any(k in o for k in ('id', 'DOI', 'doi')):
                add(o, hint)
        for k, v in o.items():
            if k in NON_CANDIDATE_KEYS or str(k).startswith('_'):
                continue
            if isinstance(v, list):
                walk(v, depth + 1, None)
            elif isinstance(v, dict):
                walk(v, depth + 1, str(k))

    walk(obj, 0, None)
    return out


def normalize_case(obj, input_dir=None):
    if not isinstance(obj, dict):
        raise ValueError('case JSON must be an object, got ' + type(obj).__name__)
    base = Path(input_dir) if input_dir else None
    notes = []
    case_id = str(_first(obj, ['case_id', 'caseId', 'id', 'task_id'], '') or 'unknown-case').strip()
    query = _as_text(_first(obj, ['research_question', 'research_query', 'question', 'search_query', 'search_queries', 'queries', 'query', 'topic', 'objective', 'research_topic', 'information_need', 'title'], '')).strip()
    if not query:
        query = _as_text(_find_nested_key(obj, ('research_question', 'research_query', 'question', 'search_query', 'query', 'topic', 'objective', 'information_need'))).strip()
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
    if crit_src is None:
        crit_src = _find_nested_key(obj, ('criteria', 'eligibility', 'screening_criteria', 'inclusion_exclusion'))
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
    contract = _find_contract_raw(obj)
    clean = []
    seen = set()
    for f in _contract_names(contract):
        if f and f not in seen:
            seen.add(f)
            clean.append(f)
    workflow = _capture_workflow(obj)
    rubric_raw = _find_rubric_raw(obj)
    rubric_files = []
    comp = _load_companions(base)
    notes.extend(comp.get('notes', []))
    for k, v in comp.get('workflow', {}).items():
        if k not in workflow:
            workflow[k] = v
    if rubric_raw in (None, '', [], {}) and comp.get('rubric'):
        rubric_raw = comp['rubric'][0].get('data')
        rubric_files.append(comp['rubric'][0].get('file', 'rubric'))
    if contract is None and comp.get('contract') is not None:
        contract = comp['contract']
        clean = []
        seen = set()
        for f in _contract_names(contract):
            if f and f not in seen:
                seen.add(f)
                clean.append(f)
    if not query:
        query = _first_query_from_workflow(workflow)
    input_rubric = _normalize_rubric(rubric_raw)
    if input_rubric and rubric_files:
        notes.append('rubric_loaded_from_companion_file:' + ','.join(rubric_files))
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

def _rubric_mapping_items(mapping):
    out = []
    for k, v in mapping.items():
        ks = str(k)
        if isinstance(v, dict):
            nested = None
            for ik in ('items', 'questions', 'checkpoints', 'criteria', 'statements', 'entries', 'dimensions'):
                if isinstance(v.get(ik), (list, dict)):
                    nested = v[ik]
                    break
            if nested is not None:
                src = _rubric_mapping_items(nested) if isinstance(nested, dict) else nested
                for j, x in enumerate(src):
                    if isinstance(x, dict):
                        item = dict(x)
                        item.setdefault('dimension', ks)
                        item.setdefault('id', '%s-%02d' % (ks, j + 1))
                        out.append(item)
                    elif x not in (None, ''):
                        out.append({'id': '%s-%02d' % (ks, j + 1), 'dimension': ks, 'question': str(x)})
                continue
            item = dict(v)
            item.setdefault('id', ks)
            out.append(item)
        elif isinstance(v, list):
            for j, x in enumerate(v):
                if isinstance(x, dict):
                    item = dict(x)
                    item.setdefault('dimension', ks)
                    item.setdefault('id', '%s-%02d' % (ks, j + 1))
                    out.append(item)
                elif x not in (None, ''):
                    out.append({'id': '%s-%02d' % (ks, j + 1), 'dimension': ks, 'question': str(x)})
        elif v not in (None, ''):
            out.append({'id': ks, 'question': str(v)})
    return out

def _normalize_rubric(raw):
    if raw in (None, '', [], {}):
        return []
    if isinstance(raw, str):
        raw = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if isinstance(raw, dict):
        sub = None
        for k in ('items', 'checkpoints', 'criteria', 'questions', 'fields', 'dimensions', 'rubric', 'rubric_items', 'own16rubric', 'public_rubric', 'appraisal_rubric', 'quality_rubric', 'checklist', 'statements', 'entries', 'rubrics'):
            if isinstance(raw.get(k), (list, dict)):
                sub = raw[k]
                break
        if sub is None:
            sub = raw
        raw = _rubric_mapping_items(sub) if isinstance(sub, dict) else sub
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
        for k in ('question', 'text', 'name', 'item', 'description', 'criterion', 'requirement', 'label', 'title', 'prompt', 'statement', 'check', 'indicator', 'criterion_text', 'item_text', 'requirement_text'):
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

def _find_nested_key(obj, keys, containers=None, depth=0):
    if not isinstance(obj, dict) or depth > 3:
        return None
    for k in keys:
        if k in obj and obj[k] not in (None, '', [], {}):
            return obj[k]
    if containers is None:
        containers = ('inputs', 'input', 'task', 'requirements', 'requirement', 'materials', 'payload', 'data', 'case', 'context', 'config', 'request', 'project', 'study', 'workspace', 'scope', 'spec', 'specification')
    for k, v in obj.items():
        if k in containers and isinstance(v, dict):
            r = _find_nested_key(v, keys, containers, depth + 1)
            if r is not None:
                return r
    return None

CONTRACT_META_KEYS = set(('version', 'schema', 'description', 'notes', 'note', 'rubric', 'type', 'title', 'name', 'id', 'format', 'purpose', 'explanation', 'hints', 'constraints', 'instructions', 'language', 'status', 'updated_at', 'author', 'source', 'case_id'))
CONTRACT_WRAP_KEYS = ('fields', 'required_fields', 'output_fields', 'required', 'must_include', 'required_output', 'deliverables', 'items', 'outputs', 'output_contract', 'contract_fields', 'expected_fields', 'result', 'result.json', 'result_json', 'output', 'response', 'payload', 'field_names', 'columns')

def _contract_names(contract):
    if isinstance(contract, str):
        return [x.strip() for x in re.split(r'[;\n]', contract) if x.strip()]
    if isinstance(contract, dict):
        inner = None
        for wk in CONTRACT_WRAP_KEYS:
            v = contract.get(wk)
            if isinstance(v, (list, dict)) and v:
                inner = v
                break
        if inner is not None:
            return _contract_names(inner)
        items = []
        for k in contract.keys():
            lk = str(k).strip().lower()
            if lk in CONTRACT_META_KEYS or lk.startswith('_'):
                continue
            items.append({'name': str(k)})
        if len(items) == 1:
            only = items[0]['name']
            ol = only.lower()
            v = contract.get(only)
            if isinstance(v, (list, dict)) and v and ('.json' in ol or ol in ('result', 'output', 'response', 'payload', 'result_json', 'field_names', 'columns')):
                return _contract_names(v)
        return _contract_names(items)
    if isinstance(contract, list):
        out = []
        for f in contract:
            if isinstance(f, dict):
                nm = None
                for k in ('name', 'field', 'key', 'id', 'field_name'):
                    if f.get(k) not in (None, ''):
                        nm = f[k]
                        break
                if nm:
                    out.append(str(nm))
            elif f not in (None, ''):
                out.append(str(f))
        return out
    return []

def _find_contract_raw(obj):
    r = _first(obj, ['output_contract', 'outputContract', 'contract', 'required_output', 'required_fields', 'output_fields', 'must_include'], None)
    if r is not None:
        return r
    return _find_nested_key(obj, ('output_contract', 'outputContract', 'contract', 'required_output', 'required_fields', 'output_fields'))

WF_TOKEN_HINTS = set(('workflow', 'workflows', 'iteration', 'iterations', 'round', 'rounds', 'import', 'imports', 'queries', 'query_log', 'search_log', 'provenance', 'history', 'tracking', 'timeline', 'incremental', 'steps', 'state', 'states'))
WF_EXCLUDE = set(('candidates', 'records', 'documents', 'papers', 'works', 'articles', 'items', 'results', 'search_results', 'hits', 'corpus', 'library', 'bibliography', 'collection', 'sources', 'docs', 'query', 'research_question', 'question', 'output_contract', 'contract', 'criteria', 'eligibility', 'inclusion_criteria', 'exclusion_criteria', 'rubric', 'quality_rubric', 'rubric_items', 'appraisal_items', 'quality_checklist', 'checklist', 'quality_items', 'assessment_items', 'quality_criteria', 'task', 'title', 'name', 'description', 'notes', 'case_id', 'id', 'metadata'))
WF_NESTED_CONTAINERS = ('inputs', 'input', 'task', 'requirements', 'requirement', 'materials', 'workspace', 'payload', 'case', 'context', 'config', 'request', 'project', 'study', 'workflow_inputs', 'workflows_input', 'metadata')

def _is_workflow_key(k):
    low = str(k).strip().lower()
    if not low or low.startswith('_') or low in WF_EXCLUDE:
        return False
    toks = set(t for t in re.split(r'[^a-z0-9]+', low) if t)
    if toks & WF_TOKEN_HINTS:
        return True
    if ('reference' in toks or 'citation' in toks) and 'graph' in toks:
        return True
    if 'reference' in toks and 'workflow' in low:
        return True
    if 'local' in toks and ('state' in toks or 'import' in toks):
        return True
    if low in ('prior_state', 'previous_state', 'local_state', 'prior_import', 'last_import', 'last_imported'):
        return True
    return False

def _capture_workflow(obj):
    wf = {}

    def visit(o, depth):
        if not isinstance(o, dict) or depth > 2:
            return
        for k, v in o.items():
            if not isinstance(k, str) or k.startswith('_'):
                continue
            if _is_workflow_key(k) and v not in (None, '', [], {}):
                if k not in wf:
                    wf[k] = v
                continue
            if depth < 2 and k.lower() in WF_NESTED_CONTAINERS and isinstance(v, dict):
                visit(v, depth + 1)

    visit(obj, 0)
    return wf

def _is_rubric_key(k):
    low = str(k).strip().lower()
    if not low or low.startswith('_') or low in ('rubric_version', 'rubric_source'):
        return False
    if 'rubric' in low or 'checklist' in low or 'own16' in low:
        return True
    return low in ('appraisal_items', 'quality_items', 'assessment_items', 'quality_criteria', 'appraisal_criteria', 'evaluation_items', 'scoring_items')

def _find_rubric_raw(obj):
    for k in RUBRIC_KEYS:
        if k in obj and obj[k] not in (None, '', [], {}):
            return obj[k]
    for k, v in obj.items():
        if isinstance(k, str) and _is_rubric_key(k) and v not in (None, '', [], {}):
            return v
    return _find_rubric_nested(obj, 0)

def _find_rubric_nested(o, depth):
    if not isinstance(o, dict) or depth > 3:
        return None
    for k, v in o.items():
        if not isinstance(k, str) or k.startswith('_'):
            continue
        low = k.lower()
        if _is_rubric_key(k) and v not in (None, '', [], {}):
            return v
        if isinstance(v, dict) and depth < 3 and (low in WF_NESTED_CONTAINERS or 'workflow' in low or low in ('appraisal', 'evaluation', 'quality_appraisal', 'quality', 'rubrics', 'instruments')):
            for kk in ('rubric', 'rubric_items', 'public_rubric', 'own16rubric', 'appraisal_rubric', 'quality_rubric', 'checklist', 'items', 'checkpoints', 'questions', 'criteria', 'dimensions'):
                if kk in v and v[kk] not in (None, '', [], {}):
                    if kk in ('items', 'checkpoints', 'questions', 'criteria', 'dimensions') and not isinstance(v[kk], (list, dict)):
                        continue
                    if kk == 'criteria' and isinstance(v[kk], dict) and any(x in v[kk] for x in ('year_min', 'year_max', 'include', 'exclude', 'inclusion', 'exclusion')):
                        continue
                    if kk == 'dimensions' and isinstance(v[kk], dict) and not any(isinstance(x, dict) and any(q in x for q in ('question', 'text', 'name', 'description', 'criterion', 'statement', 'prompt', 'label')) for x in v[kk].values()):
                        continue
                    return v[kk]
            r = _find_rubric_nested(v, depth + 1)
            if r is not None:
                return r
    return None
def _load_companions(base):
    res = {'workflow': {}, 'rubric': [], 'contract': None, 'notes': []}
    if base is None:
        return res
    root = Path(base)
    if not root.is_dir():
        return res
    files = []
    try:
        for p in sorted(root.iterdir(), key=lambda x: x.name.lower()):
            if p.is_file() and not p.name.startswith('.'):
                files.append(p)
        for d in sorted((x for x in root.iterdir() if x.is_dir() and not x.name.startswith('.')), key=lambda x: x.name.lower()):
            try:
                for p in sorted(d.iterdir(), key=lambda x: x.name.lower()):
                    if p.is_file() and not p.name.startswith('.'):
                        files.append(p)
            except OSError:
                continue
    except OSError:
        return res
    for p in files[:120]:
        low = p.name.lower()
        stem = p.stem.lower()
        if low in ('task.md', 'case.json', 'readme.md', 'resources.yaml', 'environment.yaml', 'environment.yml', 'manifest.json'):
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size > 2 * 1024 * 1024:
            continue
        suf = p.suffix.lower()
        interesting_wf = (_is_workflow_key(stem) or 'workflow' in stem or 'queries' in stem or 'query_log' in stem or 'iteration' in stem or 'iterations' in stem or 'import' in stem or 'reference_graph' in stem or ('citation' in stem and 'graph' in stem) or ('round' in stem and 'ground' not in stem) or stem in ('reference_graph', 'citation_graph', 'retained_reference_graph', 'import_state', 'import_states'))
        interesting_rub = _is_rubric_key(stem) or 'own16' in stem
        interesting_contract = ('contract' in stem or stem in ('required_fields', 'output_fields', 'result_schema'))
        if not (interesting_wf or interesting_rub or interesting_contract):
            continue
        if suf == '.json':
            try:
                obj = read_json(p)
            except ValueError:
                res['notes'].append('companion_unreadable:' + p.name)
                continue
        elif suf in ('.md', '.txt') and interesting_rub and size <= 200000:
            try:
                obj = read_text(p)
            except ValueError:
                continue
            hits = [ln for ln in obj.splitlines() if re.match(r'^[ \t]*(?:\d+[.)、]|[-*+])[ \t]+\S', ln)]
            if len(hits) < 3:
                continue
            obj = [re.sub(r'^[ \t]*(?:\d+[.)、]|[-*+])[ \t]+', '', ln).strip() for ln in hits]
        else:
            continue
        if interesting_rub:
            res['rubric'].append({'file': p.name, 'data': obj})
        if interesting_wf and p.stem not in res['workflow']:
            res['workflow'][p.stem] = obj
        if interesting_contract and res['contract'] is None and isinstance(obj, dict):
            res['contract'] = obj
        res['notes'].append('companion_loaded:' + p.name)
    return res

def _extract_query_strings(v, depth=0):
    out = []
    if depth > 5:
        return out
    if isinstance(v, str):
        t = v.strip()
        if 2 <= len(t) <= 400 and not t.startswith('{'):
            out.append(t)
        return out
    if isinstance(v, list):
        for x in v:
            out.extend(_extract_query_strings(x, depth + 1))
        return out
    if isinstance(v, dict):
        for k in ('query', 'query_string', 'query_text', 'string', 'q', 'text', 'template', 'expression'):
            if isinstance(v.get(k), str) and v[k].strip():
                out.append(v[k].strip())
                return out
        for k in ('queries', 'query_list', 'steps', 'rounds', 'iterations', 'items', 'log', 'entries', 'history', 'records'):
            if k in v:
                out.extend(_extract_query_strings(v[k], depth + 1))
        return out
    return out

def workflow_queries(wf):
    wf = wf or {}
    for k in ('queries', 'query_log', 'search_log', 'query_history', 'searches'):
        v = wf.get(k)
        if isinstance(v, (list, dict, str)) and v not in ('', [], {}):
            return v, 'input_workflow'
    for k, v in wf.items():
        if 'query' in str(k).lower() and isinstance(v, (list, dict, str)) and v not in ('', [], {}):
            qs = _extract_query_strings(v)
            return (qs if qs else v), 'input_workflow'
    for k, v in wf.items():
        found = _find_query_container(v)
        if found is not None:
            if isinstance(found, str):
                return [found], 'input_workflow'
            return found, 'input_workflow'
    return None, None

def _find_query_container(v, depth=0):
    if depth > 4:
        return None
    if isinstance(v, dict):
        for k in ('queries', 'query_log', 'search_log', 'query_history', 'searches', 'query_list', 'query_strings', 'query'):
            if k in v and v[k] not in (None, '', [], {}):
                return v[k]
        for x in v.values():
            r = _find_query_container(x, depth + 1)
            if r is not None:
                return r
    elif isinstance(v, list):
        for x in v:
            r = _find_query_container(x, depth + 1)
            if r is not None:
                return r
    return None

def _first_query_from_workflow(wf):
    q, _ = workflow_queries(wf)
    if q is None:
        return ''
    qs = _extract_query_strings(q)
    if qs:
        return qs[0]
    if isinstance(q, str):
        return q.strip()
    return ''

def _pdf_text_ok(text):
    if not text:
        return False
    text = text.strip()
    if len(text) < 200:
        return False
    letters = sum(1 for ch in text if ch.isalpha())
    if letters < 80:
        return False
    printable = sum(1 for ch in text if ch.isprintable() or ch in NL)
    if printable / float(len(text)) < 0.9:
        return False
    good = 0
    for ch in text:
        o = ord(ch)
        if ch in (NL, ' ') or 32 <= o < 127 or 0x4e00 <= o <= 0x9fff or 0x3000 <= o <= 0x303f or 0xff00 <= o <= 0xffef:
            good += 1
    if good / float(len(text)) < 0.85:
        return False
    return True

def _pdf_hex_unicode(hx):
    hx = re.sub(rb'[^0-9A-Fa-f]', b'', hx)
    if len(hx) % 2:
        hx += b'0'
    try:
        raw = bytes.fromhex(hx.decode('ascii'))
    except Exception:
        return ''
    if len(raw) >= 2 and len(raw) % 2 == 0:
        try:
            dec = raw.decode('utf-16-be')
            if dec and not all(ord(c) < 32 and c not in (9, 10, 13) for c in dec):
                return dec
        except Exception:
            pass
    try:
        return raw.decode('latin-1')
    except Exception:
        return ''

def _pdf_cmap_parse(data):
    cm = {}
    if not data or b'begincmap' not in data and b'bfchar' not in data and b'bfrange' not in data:
        return cm
    for m in re.finditer(rb'beginbfchar(.*?)endbfchar', data, re.S):
        for pair in re.finditer(rb'<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>', m.group(1)):
            src = re.sub(rb'[^0-9A-Fa-f]', b'', pair.group(1)).upper()
            dst = _pdf_hex_unicode(pair.group(2))
            if src and dst:
                try:
                    cm[bytes.fromhex(src.decode('ascii'))] = dst
                except Exception:
                    continue
    for m in re.finditer(rb'beginbfrange(.*?)endbfrange', data, re.S):
        body = m.group(1)
        for ent in re.finditer(rb'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f\s]+)>|\[(.*?)\])', body, re.S):
            lo = ent.group(1).decode('ascii')
            hi = ent.group(2).decode('ascii')
            try:
                a = int(lo, 16)
                b = int(hi, 16)
            except Exception:
                continue
            if b < a or b - a > 512:
                continue
            if ent.group(3):
                base = _pdf_hex_unicode(ent.group(3))
                if not base:
                    continue
                for i in range(b - a + 1):
                    key = (a + i).to_bytes(max(1, (len(lo) + 1) // 2), 'big')
                    if len(base) == 1:
                        cm[key] = chr(min(0x10ffff, ord(base) + i))
                    else:
                        cm[key] = base + chr(ord(base[-1]) + i) if i else base
            elif ent.group(4):
                parts = re.findall(rb'<([0-9A-Fa-f\s]+)>', ent.group(4))
                for i, hx in enumerate(parts):
                    if a + i > b:
                        break
                    dst = _pdf_hex_unicode(hx)
                    if dst:
                        cm[(a + i).to_bytes(max(1, (len(lo) + 1) // 2), 'big')] = dst
    return cm

def _pdf_objects(raw):
    objs = {}
    for m in re.finditer(rb'(\d+)\s+(\d+)\s+obj\b', raw):
        oid = int(m.group(1))
        start = m.end()
        end = raw.find(b'endobj', start)
        if end == -1:
            end = min(len(raw), start + 400000)
        objs[oid] = raw[start:end]
    extra = {}
    for oid, body in list(objs.items()):
        if b'/ObjStm' not in body:
            continue
        data = _pdf_stream_body(body)
        if not data:
            continue
        mf = re.search(rb'/First\s+(\d+)', body)
        mn = re.search(rb'/N\s+(\d+)', body)
        if not mf or not mn:
            continue
        try:
            first = int(mf.group(1))
            cnt = int(mn.group(1))
        except Exception:
            continue
        header = data[:first].split()
        pairs = []
        for i in range(0, min(len(header), cnt * 2), 2):
            try:
                pairs.append((int(header[i]), int(header[i + 1])))
            except Exception:
                pass
        for i, (num, off) in enumerate(pairs):
            end = first + pairs[i + 1][1] if i + 1 < len(pairs) else len(data)
            if num not in objs:
                extra[num] = data[first + off:end]
    objs.update(extra)
    return objs

def _pdf_stream_body(body):
    i = body.find(b'stream')
    if i == -1:
        return None
    j = i + 6
    if body[j:j + 2] == b'\r\n':
        j += 2
    elif body[j:j + 1] in (b'\n', b'\r'):
        j += 1
    k = body.find(b'endstream', j)
    data = body[j:k] if k != -1 else body[j:]
    if data.endswith(b'\r\n'):
        data = data[:-2]
    elif data.endswith(b'\n') or data.endswith(b'\r'):
        data = data[:-1]
    if b'/FlateDecode' in body[:i] or b'/Fl' in body[:i] and b'/Filter' in body[:i]:
        try:
            return zlib.decompress(data)
        except Exception:
            try:
                return zlib.decompressobj().decompress(data)
            except Exception:
                return None
    return data

def _pdf_literal_bytes(tok):
    content = tok[1:-1]
    out = bytearray()
    i = 0
    n = len(content)
    while i < n:
        c = content[i]
        if c != 92:
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= n:
            break
        nx = content[i:i + 1]
        mp = {b'n': 10, b'r': 13, b't': 9, b'b': 8, b'f': 12}
        if nx in mp:
            out.append(mp[nx])
            i += 1
        elif nx in (b'(', b')', b'\\'):
            out.append(nx[0])
            i += 1
        elif nx == b'\r':
            i += 2 if content[i:i + 2] == b'\r\n' else 1
        elif nx == b'\n':
            i += 1
        elif nx.isdigit():
            digs = b''
            j = i
            while j < n and len(digs) < 3 and content[j:j + 1] in (b'0', b'1', b'2', b'3', b'4', b'5', b'6', b'7'):
                digs += content[j:j + 1]
                j += 1
            try:
                out.append(int(digs, 8) & 0xff)
            except Exception:
                pass
            i = j
        else:
            out.append(nx[0])
            i += 1
    return bytes(out)

def _pdf_decode_bytes(b, cmap):
    if cmap:
        klens = set(len(k) for k in cmap.keys())
        if 2 in klens and len(b) % 2 == 0:
            out = []
            hit = 0
            for i in range(0, len(b), 2):
                k = b[i:i + 2]
                if k in cmap:
                    out.append(cmap[k])
                    hit += 1
                elif k[:1] in cmap:
                    out.append(cmap[k[:1]])
                    hit += 1
            if hit and hit >= len(b) // 2 // 2:
                return ''.join(out)
        out = []
        hit = 0
        for i in range(len(b)):
            k = b[i:i + 1]
            if k in cmap:
                out.append(cmap[k])
                hit += 1
            else:
                try:
                    out.append(bytes([b[i]]).decode('cp1252'))
                except Exception:
                    pass
        if hit:
            return ''.join(out)
    if b[:2] == b'\xfe\xff':
        try:
            return b[2:].decode('utf-16-be', 'ignore')
        except Exception:
            pass
    try:
        return b.decode('utf-8')
    except Exception:
        pass
    try:
        return b.decode('cp1252')
    except Exception:
        return b.decode('latin-1', 'ignore')

PDF_TOK = re.compile(rb'\((?:\\[\s\S]|[^()\\])*\)|<([0-9A-Fa-f\s]+)>|/([A-Za-z0-9_.+#-]+)|(\[)|(\])|(-?\d+(?:\.\d+)?)|([A-Za-z*\'"]+)', re.S)

def _pdf_content_text(data, name_cmaps):
    out = []
    ops = []
    arr = None
    cur = None
    for m in PDF_TOK.finditer(data):
        tok = m.group(0)
        if tok.startswith(b'(') or tok.startswith(b'<'):
            val = ('s', tok)
            if arr is not None:
                arr.append(val)
            else:
                ops.append(val)
            continue
        if m.group(2) is not None:
            val = ('n', m.group(2).decode('latin-1'))
            if arr is not None:
                arr.append(val)
            else:
                ops.append(val)
            continue
        if m.group(3) is not None:
            arr = []
            continue
        if m.group(4) is not None:
            if arr is not None:
                ops.append(('a', arr))
                arr = None
            continue
        if m.group(5) is not None:
            try:
                val = ('d', float(m.group(5)))
            except Exception:
                val = ('d', 0.0)
            if arr is not None:
                arr.append(val)
            else:
                ops.append(val)
            continue
        op = m.group(6).decode('latin-1')
        if op == 'Tf':
            nm = None
            for k, v in reversed(ops):
                if k == 'n':
                    nm = v
                    break
            cur = name_cmaps.get(nm)
        elif op in ('Tj', "'", '\"'):
            s = None
            for k, v in reversed(ops):
                if k == 's':
                    s = v
                    break
            if op in ("'", '\"'):
                out.append(NL)
            if s is not None:
                out.append(_pdf_tok_text(s, cur))
        elif op == 'TJ':
            arrs = [v for k, v in ops if k == 'a']
            if arrs:
                parts = []
                for k, v in arrs[-1]:
                    if k == 's':
                        parts.append(_pdf_tok_text(v, cur))
                    elif k == 'd' and v <= -180:
                        parts.append(' ')
                out.append(''.join(parts))
        elif op in ('Td', 'TD', 'T*', 'Tm', 'ET'):
            if out and not out[-1].endswith(NL):
                out.append(NL)
        ops = []
    return ''.join(out)

def _pdf_tok_text(tok, cmap):
    if tok.startswith(b'('):
        return _pdf_decode_bytes(_pdf_literal_bytes(tok), cmap)
    hx = re.sub(rb'[^0-9A-Fa-f]', b'', tok[1:-1])
    if len(hx) % 2:
        hx += b'0'
    try:
        b = bytes.fromhex(hx.decode('ascii'))
    except Exception:
        return ''
    return _pdf_decode_bytes(b, cmap)

def _pdf_extract_structured(raw):
    objs = _pdf_objects(raw)
    cmap_objs = {}
    name_cmaps = {}
    for oid, body in objs.items():
        m = re.search(rb'/ToUnicode\s+(\d+)\s+0\s+R', body)
        if m:
            cmap_objs[oid] = int(m.group(1))
    cmaps = {}
    for cid in set(cmap_objs.values()):
        cb = objs.get(cid)
        if cb is None:
            continue
        data = _pdf_stream_body(cb)
        if data:
            cm = _pdf_cmap_parse(data)
            if cm:
                cmaps[cid] = cm
    for oid, body in objs.items():
        for m in re.finditer(rb'/Font\s*<<(.*?)>>', body, re.S):
            block = m.group(1)
            for fm in re.finditer(rb'/([A-Za-z0-9_.+-]+)\s+(\d+)\s+0\s+R', block):
                name = fm.group(1).decode('latin-1')
                fid = int(fm.group(2))
                cid = cmap_objs.get(fid)
                if cid in cmaps:
                    name_cmaps[name] = cmaps[cid]
            for fm in re.finditer(rb'/([A-Za-z0-9_.+-]+)\s*<<(.*?)>>', block, re.S):
                name = fm.group(1).decode('latin-1')
                tu = re.search(rb'/ToUnicode\s+(\d+)\s+0\s+R', fm.group(2))
                if tu:
                    cid = int(tu.group(1))
                    if cid in cmaps:
                        name_cmaps[name] = cmaps[cid]
        for fm in re.finditer(rb'/([A-Za-z0-9_.+-]+)\s+(\d+)\s+0\s+R\s*/ToUnicode', body):
            name = fm.group(1).decode('latin-1')
            cid = cmap_objs.get(int(fm.group(2)))
            if cid in cmaps:
                name_cmaps[name] = cmaps[cid]
    chunks = []
    for oid, body in objs.items():
        data = _pdf_stream_body(body)
        if not data or b'begincmap' in data:
            continue
        if b'/ObjStm' in body or b'/XRef' in body:
            continue
        if not (b'BT' in data or b'Tj' in data or b'TJ' in data or b' Tf' in data):
            continue
        if len(data) > 2000000:
            continue
        t = _pdf_content_text(data, name_cmaps)
        if t and t.strip():
            chunks.append(t)
    if not chunks:
        return None
    text = ' '.join(chunks)
    text = ''.join(ch if (ch in (NL, ' ') or ch.isprintable()) else ' ' for ch in text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'[ ]{2,}', ' ', text).strip()
    return text or None
