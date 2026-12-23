'''Offline IO, normalization and de-duplication for research-trends.

Standard library only. Deterministic. All text is read as UTF-8.
'''
from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import unicodedata
import zipfile
import zlib
from hashlib import sha256
from html import unescape as html_unescape
from pathlib import Path

MIN_YEAR = 1800
MAX_YEAR = 2100
YEAR_RE = re.compile(r'(?<!\d)(1[89]\d{2}|20\d{2}|2100)(?!\d)')
WS_RE = re.compile(r'\s+')
SENT_SPLIT = re.compile(r'(?<=[.!?])\s+|(?<=[。！？；])|\n+')

FIELD_ALIASES = {
    'id': ('id', 'record_id', 'rid', 'source_id', 'paper_id', 'key', 'bibkey', 'ref_id', 'doc_id',
           'item_id', 'entry_id', 'citation_key'),
    'title': ('title', 'name', 'headline', 'paper_title', 'heading'),
    'abstract': ('abstract', 'summary', 'snippet', 'description', 'tldr', 'highlights', 'abstract_text'),
    'text': ('full_text', 'text', 'body', 'content', 'notes', 'source_text', 'fulltext', 'raw_text',
             'document_text', 'body_text', 'excerpt', 'content_text', 'passage', 'transcript'),
    'year': ('year', 'pub_year', 'publication_year', 'published_year', 'year_published'),
    'citations': ('citations', 'cited_by', 'cited_by_count', 'citation_count', 'cites', 'n_citations',
                  'times_cited', 'quote_count', 'n_cited'),
    'venue': ('venue', 'journal', 'container_title', 'conference', 'booktitle', 'journal_title',
              'publication_venue', 'source_title'),
    'authors': ('authors', 'author', 'authors_list', 'author_names', 'byline'),
    'keywords': ('keywords', 'topics', 'topic', 'tags', 'terms', 'subjects', 'subject', 'keyword',
                 'author_keywords', 'index_terms', 'key_terms', 'keywords_list'),
    'doi': ('doi', 'doi_url'),
    'limitations': ('limitations', 'limitation', 'open_questions', 'challenges', 'future_work',
                    'open_issues', 'open_problems', 'gaps', 'caveats', 'limitations_and_future_work',
                    'future_directions', 'outlook', '局限', '不足', '展望', '未来工作'),
    'type': ('type', 'doc_type', 'source_type', 'publication_type', 'kind', 'genre'),
    'locator': ('url', 'link', 'locator', 'source_url', 'path', 'file_path', 'source_path',
                'source_locator', 'citation_url', 'permalink'),
}
DATE_FIELDS = {
    'print': ('print_date', 'issue_date', 'cover_date', 'published_print', 'journal_date',
              'print_publication_date', 'publication_date_print'),
    'online': ('online_date', 'online', 'published_online', 'date', 'publication_date', 'published',
               'issued', 'online_publication_date', 'first_online', 'early_access_date', 'created_date',
               'published_at', 'pub_date', 'date_published'),
    'preprint': ('preprint_date', 'posted_date', 'first_posted', 'preprint', 'preprint_posted'),
}
KNOWN_FIELDS = set()
for _vals in FIELD_ALIASES.values():
    KNOWN_FIELDS.update(_vals)
for _vals in DATE_FIELDS.values():
    KNOWN_FIELDS.update(_vals)
CORPUS_KEYS = ('records', 'papers', 'literature', 'corpus', 'sources', 'items', 'documents',
               'studies', 'articles', 'works', 'entries', 'evidence', 'sample_records',
               'source_records', 'literature_records', 'research_records', 'source_items',
               'documents_list', 'source_documents', 'bibliography', 'bibliographic_records')
CONTAINER_KEYS = ('materials', 'input', 'data', 'dataset', 'resources', 'research', 'case_data',
                  'attachments', 'docs', 'document_set', 'inputs_dir')
RECORD_HINTS = ('title', 'name', 'abstract', 'summary', 'description', 'year', 'published', 'doi',
                'citations', 'venue', 'authors', 'type', 'url', 'locator', 'limitations',
                'path', 'file', 'text', 'content', 'full_text', 'body', 'keywords')
FILE_KEYS = ('files', 'material_files', 'inputs', 'paths', 'source_files', 'materials_files',
             'files_list', 'attachments')
DEFAULT_BASIS_PRIORITY = ('stated', 'print', 'online', 'preprint')
TEXT_SUFFIXES = {'.txt', '.md', '.markdown', '.rst', '.tex', '.text'}
HTML_SUFFIXES = {'.html', '.htm'}
DOCX_SUFFIXES = {'.docx'}
DOC_SUFFIXES = TEXT_SUFFIXES | {'.pdf'} | HTML_SUFFIXES | DOCX_SUFFIXES
DOI_RE = re.compile(r'10\.\d{4,9}/[^\s,;\]\)}]+')
YEAR_CUE_RE = re.compile(r'(?i)(?:published|publication|issued|posted|year|date)(?:\s+(?:online|print|in|on|date|year))?\s*(?:in|on|:)?\s*[\(\[]?(19[5-9]\d|20[0-3]\d)[\)\]]?')
COPYRIGHT_RE = re.compile(r'(?:©|\(c\)|copyright)\s*(19[5-9]\d|20[0-3]\d)', re.I)
RESOURCE_YAML_RELS = ('environment/resources.yaml', 'environment/resources.yml', 'resources.yaml',
                      'resources.yml', 'environment/environment.yaml', 'environment.yaml')
RESOURCE_PATH_KEYS = ('path', 'file', 'filename', 'file_name', 'location', 'local_path', 'source', 'src',
                      'target', 'mount', 'dir', 'directory', 'folder', 'resource', 'url', 'href')
SKIP_AUTO_NAMES = {'task.md', 'skill.md', 'readme.md', 'license.txt', 'submission.md',
                   'github_url.txt', 'config.json', 'resources.yaml', 'resources.yml',
                   'environment.yaml', 'environment.yml'}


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
    if not doi.strip():
        found_doi = DOI_RE.search(rec['title'] + ' ' + rec['abstract'] + ' ' + rec['text'])
        if found_doi:
            doi = found_doi.group(0).rstrip('.,;)')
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
        guess = year_from_text(' '.join([rec['title'], rec['abstract'], rec['text']]))
        if guess is not None:
            rec['year'] = guess
            rec['year_basis'] = 'text'
            rec['years'] = dict(rec['years'], text=guess)
            rec['year_notes'] = dict(rec['year_notes'], text='ok:from_text')
            rec['issues'].append('year_from_text')
    if rec['year'] is None:
        rec['issues'].append('missing_year')
    locator, _ = first_value(raw, FIELD_ALIASES['locator'])
    rec['locator'] = norm_text(locator) or ('record[%d]' % idx)
    rtype, _ = first_value(raw, FIELD_ALIASES['type'])
    rec['type'] = norm_text(rtype)
    rec['first_author_claim'] = bool(raw.get('first_in_field'))
    rec['source_file'] = norm_text(raw.get('_source_file'))
    extra = {}
    for key in sorted(raw.keys(), key=str):
        skey = str(key)
        if skey in KNOWN_FIELDS or skey.startswith('_') or skey == 'first_in_field':
            continue
        val = raw[key]
        if isinstance(val, str):
            text = ' '.join(val.split())
            if text and len(text) <= 300:
                extra[skey] = text
        elif isinstance(val, (bool, int, float)):
            extra[skey] = val
        elif isinstance(val, list) and 0 < len(val) <= 8:
            vals = []
            for x in val:
                if isinstance(x, (bool, int, float)):
                    vals.append(x)
                elif isinstance(x, str):
                    t = ' '.join(x.split())
                    if t and len(t) <= 120:
                        vals.append(t)
                else:
                    vals = []
                    break
            if vals:
                extra[skey] = vals
    rec['extra'] = extra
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
            extras = dict(base.get('extra') or {})
            for i in idxs[1:]:
                for ek, ev in sorted((records[i].get('extra') or {}).items()):
                    if ek not in extras:
                        extras[ek] = ev
            base['extra'] = extras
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


def _decode_pdf_literal(raw):
    out = []
    i = 0
    n = len(raw)
    escapes = {'n': '\n', 'r': '\r', 't': '\t', 'b': '\b', 'f': '\f', '(': '(', ')': ')', '\\': '\\'}
    while i < n:
        ch = raw[i]
        if ch == '\\' and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt in '01234567':
                j = i + 1
                digits = ''
                while j < n and len(digits) < 3 and raw[j] in '01234567':
                    digits += raw[j]
                    j += 1
                try:
                    out.append(chr(int(digits, 8)))
                except ValueError:
                    pass
                i = j
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def _pdf_stream_text(content):
    tokens = re.finditer(r"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|BT|ET|T\*|Td|TD|Tj|TJ", content)
    out = []
    for match in tokens:
        tok = match.group(0)
        if tok.startswith('('):
            out.append(_decode_pdf_literal(tok[1:-1]))
        elif tok.startswith('<') and not tok.startswith('<<'):
            hexstr = re.sub(r'\s+', '', tok[1:-1])
            if len(hexstr) % 2:
                hexstr += '0'
            try:
                raw = bytes.fromhex(hexstr)
            except ValueError:
                continue
            if raw[:2] == b'\xfe\xff':
                out.append(raw[2:].decode('utf-16-be', 'ignore'))
            else:
                out.append(raw.decode('latin-1', 'ignore'))
        elif tok in ('ET', 'T*', 'Td', 'TD'):
            out.append('\n')
    text = ''.join(out)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{2,}', '\n', text)
    return text.strip()


def _pdf_text_stdlib(path):
    try:
        data = path.read_bytes()
    except OSError:
        return ''
    if b'%PDF' not in data[:1024]:
        return ''
    chunks = []
    for match in re.finditer(rb'stream\r?\n', data):
        start = match.end()
        end = data.find(b'endstream', start)
        if end == -1:
            break
        raw = data[start:end]
        header = data[max(0, match.start() - 1024):match.start()]
        payload = raw
        if b'FlateDecode' in header:
            payload = None
            for trim in (0, 1, 2):
                try:
                    payload = zlib.decompress(raw[:len(raw) - trim] if trim else raw)
                    break
                except zlib.error:
                    continue
            if payload is None:
                try:
                    payload = zlib.decompressobj().decompress(raw)
                except zlib.error:
                    payload = None
        if not payload:
            continue
        if b'BT' not in payload and b'Tj' not in payload and b'TJ' not in payload:
            continue
        text = _pdf_stream_text(payload.decode('latin-1', 'ignore'))
        if text and sum(1 for ch in text if ch.isalnum()) >= 3:
            chunks.append(text)
    return '\n\n'.join(chunks)


def pdf_text(path):
    '''Return (text, method): prefer local pdftotext/pdf libs, fall back to stdlib zlib parser.'''
    path = Path(path)
    tool = shutil.which('pdftotext')
    if tool:
        try:
            cp = subprocess.run([tool, '-layout', str(path), '-'], capture_output=True, timeout=30)
            if cp.returncode == 0 and cp.stdout.strip():
                return cp.stdout.decode('utf-8', 'replace'), 'pdftotext'
        except Exception:
            pass
    for modname in ('pypdf', 'PyPDF2', 'fitz'):
        try:
            mod = __import__(modname)
            if modname == 'fitz':
                doc = mod.open(str(path))
                text = '\n'.join(page.get_text() for page in doc)
                try:
                    doc.close()
                except Exception:
                    pass
            else:
                reader = mod.PdfReader(str(path))
                text = '\n'.join((page.extract_text() or '') for page in reader.pages)
            if text and text.strip():
                return text, modname
        except Exception:
            continue
    try:
        from pdfminer.high_level import extract_text as _pdfminer_text
        text = _pdfminer_text(str(path))
        if text and text.strip():
            return text, 'pdfminer'
    except Exception:
        pass
    return _pdf_text_stdlib(path), 'stdlib_zlib'


def html_to_text(markup):
    '''Convert simple HTML into line-oriented plain text (stdlib only).'''
    if not markup:
        return ''
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', markup)
    text = re.sub(r'(?is)<title[^>]*>(.*?)</title>',
                  lambda m: '\n# ' + WS_RE.sub(' ', html_unescape(m.group(1))).strip() + '\n', text)
    text = re.sub(r'(?i)</(?:p|div|li|tr|section|article|h[1-6]|header|footer|blockquote|pre)>|<br\s*/?>',
                  '\n', text)
    text = re.sub(r'(?is)<[^>]+>', ' ', text)
    text = html_unescape(text)
    lines = [WS_RE.sub(' ', ln).strip() for ln in text.splitlines()]
    return '\n'.join(ln for ln in lines if ln)


def docx_text(path):
    '''Extract paragraph text from a .docx (zip + word/document.xml) via stdlib.'''
    try:
        with zipfile.ZipFile(str(path)) as zf:
            names = zf.namelist()
            if 'word/document.xml' not in names:
                return ''
            xml = zf.read('word/document.xml').decode('utf-8', 'ignore')
    except Exception:
        return ''
    xml = re.sub(r'(?i)</w:p>', '\n', xml)
    xml = re.sub(r'(?i)<w:(?:tab|ptab)[^>]*/>', '\t', xml)
    xml = re.sub(r'(?i)<w:br[^>]*/>', '\n', xml)
    text = re.sub(r'(?s)<[^>]+>', '', xml)
    text = html_unescape(text)
    lines = [WS_RE.sub(' ', ln).strip() for ln in text.splitlines()]
    return '\n'.join(ln for ln in lines if ln)


def read_document_text(path):
    '''Return (text, method) for any supported local material file. Never raises.'''
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        try:
            return path.read_text(encoding='utf-8-sig', errors='replace'), 'text'
        except OSError:
            return '', ''
    if suffix == '.pdf':
        return pdf_text(path)
    if suffix in HTML_SUFFIXES:
        try:
            return html_to_text(path.read_text(encoding='utf-8-sig', errors='replace')), 'html'
        except OSError:
            return '', ''
    if suffix in DOCX_SUFFIXES:
        return docx_text(path), 'docx'
    return '', ''


HEADING_RE = re.compile(r'^#{1,3}\s+(.+?)\s*$')
DOC_SEP_RE = re.compile(r'(?m)^\s*(?:-{3,}|={3,}|\*{3,}|~{3,}|_{3,})\s*$')
DOC_LABEL_RE = re.compile(r'(?m)^\s*(?:source|document|paper|doc|record|article|entry|文献|来源|资料)\s*[#\-_ ]?\s*(\d+)\s*[:：.\-]?\s*(.*)$', re.I)
SECTION_PATTERNS = {
    'abstract': r'abstract|summary|摘要',
    'limitations': (r'limitations?|open (?:questions?|problems?|issues?)|future (?:work|research|directions?)|'
                    r'outlook|局限(?:性)?|不足|展望|未来工作|开放问题|未决问题'),
    'keywords': r'key\s?words?|index[ _-]?terms|主题词|关键词',
}
SECTION_HEAD_RE = {k: re.compile(r'^\s*(?:#{1,4}\s*)?(?:\*\*)?(?:' + v + r')(?:\*\*)?\s*[:：]?\s*$', re.I)
                   for k, v in SECTION_PATTERNS.items()}
SECTION_INLINE_RE = {k: re.compile(r'^\s*(?:#{1,4}\s*)?(?:\*\*)?(?:' + v + r')(?:\*\*)?\s*[:：]\s*(.+)$', re.I)
                     for k, v in SECTION_PATTERNS.items()}
LABEL_PATTERNS = {
    'id': r'(?:source[ _-]?|record[ _-]?|doc(?:ument)?[ _-]?)?id|编号',
    'title': r'title|标题|题目',
    'authors': r'authors?|作者',
    'year': r'year|pub(?:lication)?[ _-]?year|published(?:[ _-]?year)?|年份|发表年份|出版年',
    'venue': r'venue|journal|conference|published[ _-]?in|期刊|会议|来源期刊',
    'doi': r'doi',
    'citations': r'citations?|cited[ _-]?by|times[ _-]?cited|被引(?:次数|数)?|引用(?:次数|数)?',
    'keywords': r'key\s?words?|index[ _-]?terms|tags|主题词|关键词',
    'type': r'type|doc(?:ument)?[ _-]?type|类型',
    'url': r'url|link|链接',
}
METADATA_RE = {k: re.compile(r'(?im)^\s*(?:#{1,4}\s*)?(?:[-*]\s*)?(?:\*\*)?(?:' + v + r')(?:\*\*)?\s*[:：]\s*(.+?)\s*$')
                for k, v in LABEL_PATTERNS.items()}


def _clean_doc_parts(parts):
    parts = [p.strip() for p in parts if p and p.strip()]
    merged = []
    for part in parts:
        if merged and len(part) < 60:
            merged[-1] = merged[-1] + '\n' + part
        else:
            merged.append(part)
    if len(merged) > 1 and len(merged[0]) < 60:
        merged[1] = merged[0] + '\n' + merged[1]
        merged = merged[1:]
    return merged


def split_documents(text):
    '''Split a text blob into per-source documents (best effort, deterministic).'''
    text = text.replace('\r\n', '\n').replace('\r', '\n').strip()
    if not text:
        return []
    lines = text.split('\n')
    heads = [i for i, line in enumerate(lines) if HEADING_RE.match(line)]
    if len(heads) >= 2:
        parts = []
        starts = heads + [len(lines)]
        for k, start in enumerate(heads):
            chunk = '\n'.join(lines[start:starts[k + 1]]).strip()
            if chunk:
                parts.append(chunk)
        parts = _clean_doc_parts(parts)
        if len(parts) >= 2:
            return parts
    seps = [m.start() for m in DOC_SEP_RE.finditer(text)]
    if seps:
        parts = []
        last = 0
        for pos in seps:
            parts.append(text[last:pos])
            m = DOC_SEP_RE.match(text, pos)
            last = m.end() if m else pos + 1
        parts.append(text[last:])
        parts = _clean_doc_parts(parts)
        if len(parts) >= 2:
            return parts
    labels = list(DOC_LABEL_RE.finditer(text))
    if len(labels) >= 2:
        parts = []
        last = 0
        for m in labels:
            chunk = text[last:m.start()].strip()
            if chunk:
                parts.append(chunk)
            last = m.start()
        tail = text[last:].strip()
        if tail:
            parts.append(tail)
        parts = _clean_doc_parts(parts)
        if len(parts) >= 2:
            return parts
    return [text]


def _extract_sections(text):
    sections = {}
    current = None
    for line in text.split('\n'):
        matched = False
        for key, pat in SECTION_INLINE_RE.items():
            m = pat.match(line)
            if m:
                sections.setdefault(key, []).append(m.group(1).strip())
                current = key
                matched = True
                break
        if matched:
            continue
        for key, pat in SECTION_HEAD_RE.items():
            if len(line.strip()) <= 80 and pat.match(line):
                current = key
                sections.setdefault(key, [])
                matched = True
                break
        if matched:
            continue
        stripped = line.strip()
        if stripped.startswith('#') and len(stripped) <= 80:
            current = None
            continue
        if current is not None:
            sections[current].append(line)
    out = {}
    for key, lines in sections.items():
        val = '\n'.join(lines).strip()
        if val:
            out[key] = val
    return out


def year_from_text(text):
    '''Conservative year recovery: explicit publication cues/copyright or one unique year.'''
    if not text:
        return None
    sample = text[:4000]
    cue = YEAR_CUE_RE.findall(sample) or COPYRIGHT_RE.findall(sample)
    if cue:
        counts = {}
        for y in cue:
            counts[int(y)] = counts.get(int(y), 0) + 1
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    years = sorted({int(y) for y in re.findall(r'(?<!\d)(19[5-9]\d|20[0-3]\d)(?!\d)', text[:6000])})
    if len(years) == 1:
        return years[0]
    return None


def parse_text_document(doc, label, idx, meta=None):
    '''Turn one free-text source document into a raw record dict.'''
    meta = dict(meta or {})
    text = doc.strip()
    lines = [ln.strip() for ln in text.split('\n') if ln.strip()]
    heading = ''
    if lines:
        m = HEADING_RE.match(lines[0])
        heading = (m.group(1).strip() if m else lines[0])[:200]
    found = {}
    for key, pat in METADATA_RE.items():
        m = pat.search(text)
        if m:
            found[key] = m.group(1).strip()
    sections = _extract_sections(text)
    stem = Path(label).stem or 'doc'
    raw_id = meta.get('id') or found.get('id')
    if raw_id:
        rid = re.sub(r'[`*_]+', ' ', str(raw_id)).strip() or (stem + '-doc%02d' % (idx + 1))
    else:
        rid = stem + '-doc%02d' % (idx + 1)
    rec = {'id': rid, '_source_file': label, 'locator': '%s#%d' % (label, idx + 1)}
    title = norm_text(meta.get('title') or found.get('title') or sections.get('title'))
    if not title:
        cleaned = DOC_LABEL_RE.sub(lambda m: (m.group(2) or '').strip(), heading).strip()
        title = norm_text(cleaned or heading)
    if title:
        rec['title'] = title[:400]
    authors = meta.get('authors') or found.get('authors')
    if authors:
        rec['authors'] = authors
    for src_key in ('venue', 'doi', 'type', 'url'):
        val = meta.get(src_key) or found.get(src_key)
        if val:
            rec['url' if src_key == 'url' else src_key] = val
    for src_key in ('year', 'citations'):
        val = meta.get(src_key) if meta.get(src_key) not in (None, '') else found.get(src_key)
        if val not in (None, ''):
            rec[src_key] = val
    kws = meta.get('keywords') or found.get('keywords') or sections.get('keywords')
    if kws:
        if isinstance(kws, str):
            kws = [k.strip(' .;；') for k in re.split(r'[;；,，、]|(?:\s+and\s+)', kws) if k.strip(' .;；')]
        if kws:
            rec['keywords'] = kws
    abstract = meta.get('abstract') or sections.get('abstract')
    if abstract:
        rec['abstract'] = abstract[:4000]
    limits = meta.get('limitations')
    if limits in (None, '') and sections.get('limitations'):
        limits = sections['limitations']
    if limits not in (None, ''):
        rec['limitations'] = limits
    rec['text'] = text[:20000]
    if 'year' not in rec:
        year = year_from_text(text)
        if year is not None:
            rec['year'] = year
    for key, val in meta.items():
        if key not in rec and val not in (None, '', [], {}):
            rec[key] = val
    return rec


def _path_like(value):
    if not isinstance(value, str):
        return False
    v = value.strip()
    if not v or '\n' in v or len(v) > 260:
        return False
    low = v.lower()
    for suf in ('.json', '.jsonl', '.csv', '.md', '.markdown', '.txt', '.tex', '.rst', '.pdf',
                '.html', '.htm', '.docx'):
        if low.endswith(suf):
            return True
    if ('/' in v or '\\' in v) and ' ' not in v:
        return True
    return False


def _mapping_records(obj):
    '''Convert a dict mapping id -> text/path/object into record dicts, or None.'''
    if not isinstance(obj, dict) or not obj or len(obj) > 5000:
        return None
    if any(k in obj for k in ('case_id', 'output_contract', 'research_question', 'records')):
        return None
    rows = []
    for key in sorted(obj, key=str):
        val = obj[key]
        if isinstance(val, str) and len(val) >= 20:
            rows.append({'id': str(key), 'title': val.strip().splitlines()[0][:200], 'text': val})
        elif isinstance(val, dict) and any(k in val for k in ('text', 'content', 'title', 'abstract', 'path', 'file')):
            row = dict(val)
            row.setdefault('id', str(key))
            rows.append(row)
    return rows if rows else None


def merge_same_id(records):
    '''Merge normalized records that share one explicit id (metadata row + full text doc).'''
    groups = {}
    order = []
    for rec in records:
        rid = rec['id']
        if rid not in groups:
            groups[rid] = []
            order.append(rid)
        groups[rid].append(rec)
    merged = []
    info = []
    for rid in order:
        rows = groups[rid]
        if len(rows) == 1:
            merged.append(rows[0])
            continue
        base = dict(rows[0])
        for other in rows[1:]:
            for key in ('title', 'abstract', 'text', 'venue', 'doi', 'type'):
                if not base.get(key) and other.get(key):
                    base[key] = other[key]
            if base.get('year') is None and other.get('year') is not None:
                base['year'] = other['year']
                base['year_basis'] = other.get('year_basis')
                base['years'] = dict(other.get('years', {}))
            base['citations'] = max(base.get('citations', 0), other.get('citations', 0))
            for key in ('keywords', 'limitations'):
                vals = list(base.get(key) or [])
                for item in other.get(key) or []:
                    if item not in vals:
                        vals.append(item)
                base[key] = vals
            if not base.get('authors') and other.get('authors'):
                base['authors'] = other['authors']
            bx = dict(base.get('extra') or {})
            for ek, ev in sorted((other.get('extra') or {}).items()):
                if ek not in bx:
                    bx[ek] = ev
            base['extra'] = bx
            base['issues'] = sorted(set(base.get('issues', [])) | set(other.get('issues', [])) | {'merged_same_id'})
        info.append({'kept_id': rid, 'merged_ids': [], 'n': len(rows), 'rule': 'same_explicit_id'})
        merged.append(base)
    return merged, info


def looks_like_records(items):
    if not isinstance(items, list) or not items:
        return False
    dicts = [x for x in items if isinstance(x, dict)]
    if len(dicts) < max(1, len(items) // 2):
        return False
    hits = sum(1 for x in dicts if any(k in x for k in RECORD_HINTS))
    return hits >= max(1, len(dicts) // 2)


def _expand_record_files(records, base_dir, skipped):
    '''If a record points to a local source file, read it and merge parsed fields.'''
    out = []
    for row in records:
        if not isinstance(row, dict):
            out.append(row)
            continue
        ref = None
        for key in ('path', 'file', 'file_path', 'document_path', 'source_path', 'pdf', 'document'):
            val = row.get(key)
            if isinstance(val, str) and val.strip():
                ref = val.strip()
                break
        if not ref:
            out.append(row)
            continue
        path = Path(ref)
        if not path.is_absolute():
            path = base_dir / path
        if not path.is_file():
            skipped.append({'name': Path(ref).name, 'reason': 'missing_file_in_record'})
            out.append(row)
            continue
        text, method = read_document_text(path)
        if not text.strip():
            if path.suffix.lower() in ({'.pdf', '.docx'} | HTML_SUFFIXES) and method:
                reason = 'pdf_no_text:' if path.suffix.lower() == '.pdf' else 'document_no_text:'
                skipped.append({'name': path.name, 'reason': reason + method})
            out.append(row)
            continue
        docs = split_documents(text)
        parsed = parse_text_document(docs[0], path.name, 0) if docs else {}
        merged = dict(parsed)
        for key, val in row.items():
            if key in ('path', 'file', 'file_path', 'document_path', 'source_path', 'pdf', 'document'):
                continue
            if val not in (None, '', [], {}):
                merged[key] = val
        for key in ('title', 'abstract', 'keywords', 'limitations', 'venue', 'doi', 'authors'):
            if merged.get(key) in (None, '', [], {}) and row.get(key) not in (None, '', [], {}):
                merged[key] = row[key]
        merged['_source_file'] = path.name
        merged['text'] = text[:20000]
        locator = row.get('locator')
        if not isinstance(locator, str) or not locator.strip():
            merged['locator'] = '%s#1' % path.name
        out.append(merged)
    return out


def _looks_material_ref(value):
    v = (value or '').strip().strip('"').strip("'")
    if not v or '\n' in v or len(v) > 300:
        return False
    low = v.lower()
    if low.startswith(('http://', 'https://')):
        return False
    if low.startswith('file://'):
        return True
    if Path(low).suffix in ALLOWED_MATERIAL_SUFFIXES:
        return True
    return ('/' in v or '\\' in v) and ' ' not in v


def find_resources_yaml(case_path, extra_dirs=None):
    '''Locate environment resource manifests near the case file or sandbox roots.'''
    case_path = Path(case_path)
    cands = []
    for rel in RESOURCE_YAML_RELS:
        cands.append(case_path.parent / rel)
    cands.append(Path.cwd() / 'environment' / 'resources.yaml')
    for base in ('/input', '/environment', '/app', '/app/input', '/app/work'):
        for rel in RESOURCE_YAML_RELS:
            cands.append(Path(base) / rel)
    for extra in extra_dirs or []:
        cands.append(Path(extra) / 'resources.yaml')
        cands.append(Path(extra) / 'resources.yml')
    found = []
    seen = set()
    for cand in cands:
        try:
            if not cand.is_file():
                continue
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        found.append(cand)
    return found


def parse_resources_yaml(path):
    '''Best-effort YAML-lite parse of resources.yaml -> (resolved entries, missing refs).'''
    path = Path(path)
    try:
        text = path.read_text(encoding='utf-8-sig', errors='replace')
    except OSError:
        return [], []
    base = path.parent
    refs = []
    state = {'key': ''}
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        m_key = re.match(r'^\s*-?\s*([A-Za-z_][\w -]*?)\s*:\s*(.*?)\s*$', line)
        if m_key:
            key = m_key.group(1).strip().lower().replace(' ', '_')
            val = m_key.group(2).strip()
            if val.startswith('[') and val.endswith(']'):
                for part in val[1:-1].split(','):
                    part = part.strip().strip('"').strip("'")
                    if part and (key in RESOURCE_PATH_KEYS or _looks_material_ref(part)):
                        refs.append(part)
            elif val:
                if key in RESOURCE_PATH_KEYS or _looks_material_ref(val):
                    refs.append(val.strip('"').strip("'"))
            else:
                state['key'] = key
            continue
        m_item = re.match(r'^\s*-\s+(.+?)\s*$', line)
        if m_item:
            item = m_item.group(1).strip().strip('"').strip("'")
            if item and (_looks_material_ref(item) or state['key'] in RESOURCE_PATH_KEYS):
                refs.append(item)
    resolved = []
    missing = []
    seen = set()
    for ref in refs:
        if not ref:
            continue
        if ref.lower().startswith('file://'):
            ref = ref[7:]
        if ref.lower().startswith(('http://', 'https://')):
            m = re.search(r'(\S+\.(?:json|jsonl|csv|md|txt|pdf|html|htm|docx|rst|tex))$', ref, re.I)
            if not m:
                continue
            ref = m.group(1)
        p = Path(ref)
        options = [p] if p.is_absolute() else [base / p, base.parent / p, base.parent.parent / p,
                                               Path.cwd() / p]
        hit = None
        for opt in options:
            try:
                if opt.exists():
                    hit = opt
                    break
            except OSError:
                continue
        if hit is None:
            if _looks_material_ref(ref):
                missing.append({'name': p.name, 'reason': 'resources_yaml_missing', 'ref': ref[:120]})
            continue
        try:
            key = str(hit.resolve())
        except OSError:
            key = str(hit)
        if key in seen:
            continue
        seen.add(key)
        resolved.append({'path': hit, 'name': hit.name,
                         'kind': 'dir' if hit.is_dir() else 'file'})
    return resolved, missing


def _auto_discover(base_dir, case_path, seen):
    '''Fallback: when the case has no inline records, scan sibling material files.'''
    found = []
    try:
        candidates = sorted(base_dir.rglob('*'))
    except OSError:
        return found
    count = 0
    scanned = 0
    for path in candidates:
        scanned += 1
        if count >= 200 or scanned > 600:
            break
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(base_dir)
        except ValueError:
            continue
        if len(rel.parts) > 5:
            continue
        if path.name.lower() in SKIP_AUTO_NAMES or path.name.startswith('.'):
            continue
        if path.name.lower() == case_path.name.lower():
            continue
        if path.suffix.lower() not in ({'.json', '.jsonl', '.csv'} | DOC_SUFFIXES):
            continue
        try:
            if path.stat().st_size > 5 * 1024 * 1024:
                continue
            resolved = path.resolve()
            if resolved in seen or resolved == case_path.resolve():
                continue
        except OSError:
            continue
        seen.add(resolved)
        rows, status = _read_material_file(path)
        if rows:
            count += 1
            found.append((path, rows, status))
    return found


def strings_as_records(items):
    '''Wrap a list of text strings as text records (>=2 strings or one long text).'''
    if not all(isinstance(x, str) for x in items):
        return None
    texts = [x.strip() for x in items if len(x.strip()) >= 10]
    if not texts:
        return None
    if len(texts) < 2 and len(texts[0]) < 40:
        return None
    rows = []
    for text in texts:
        first = text.splitlines()[0][:200] if text.splitlines() else text[:200]
        rows.append({'title': first, 'text': text})
    return rows


def _iter_corpus_in_obj(obj, depth=0):
    if isinstance(obj, list):
        if looks_like_records(obj):
            return obj
        return strings_as_records(obj)
    if not isinstance(obj, dict) or depth > 2:
        return None
    for key in CORPUS_KEYS:
        if key in obj:
            val = obj[key]
            found = _iter_corpus_in_obj(val, depth + 1)
            if found:
                return found
            if isinstance(val, dict):
                mapped = _mapping_records(val)
                if mapped:
                    return mapped
    for key in CONTAINER_KEYS:
        if key in obj:
            val = obj[key]
            found = _iter_corpus_in_obj(val, depth + 1)
            if found:
                return found
            if isinstance(val, dict):
                mapped = _mapping_records(val)
                if mapped:
                    return mapped
    return None


def _read_material_file(path):
    suffix = path.suffix.lower()
    if suffix in ({'.pdf', '.docx'} | HTML_SUFFIXES):
        text, method = read_document_text(path)
        if not text or not text.strip():
            prefix = 'pdf_no_text:' if suffix == '.pdf' else 'document_no_text:'
            return None, prefix + (method or 'none')
        docs = split_documents(text)
        rows = [parse_text_document(doc, path.name, i) for i, doc in enumerate(docs)]
        return (rows, 'ok:' + method) if rows else (None, 'no_documents')
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError) as exc:
        return None, 'unreadable:' + type(exc).__name__
    try:
        if suffix == '.json':
            data = json.loads(text)
            found = _iter_corpus_in_obj(data)
            if not found:
                found = _mapping_records(data)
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
    if suffix in TEXT_SUFFIXES:
        if not text.strip():
            return None, 'empty_text'
        docs = split_documents(text)
        rows = [parse_text_document(doc, path.name, i) for i, doc in enumerate(docs)]
        return (rows, 'ok:text') if rows else (None, 'no_documents')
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


ALLOWED_MATERIAL_SUFFIXES = {'.json', '.jsonl', '.csv'} | DOC_SUFFIXES
REF_META_KEYS = ('title', 'year', 'doi', 'venue', 'authors', 'type', 'url', 'citations', 'keywords')


def collect_corpus(case, case_path, extra_dirs=None):
    '''Collect raw records from case body, referenced files and optional dirs.'''
    case_path = Path(case_path)
    base_dir = case_path.parent
    records = []
    sources = []
    skipped = []
    warnings = []
    seen_files = set()

    def add_rows(rows, label, meta=None):
        if rows:
            for row in rows:
                if isinstance(row, dict):
                    item = dict(row)
                    if meta:
                        for mk, mv in meta.items():
                            if item.get(mk) in (None, '', [], {}) and mv not in (None, '', [], {}):
                                item[mk] = mv
                    item['_source_file'] = item.get('_source_file') or label
                    records.append(item)
                else:
                    records.append(row)
            sources.append({'name': label, 'n': len(rows)})
        else:
            skipped.append({'name': label, 'reason': 'no records'})

    if isinstance(case, list):
        add_rows(case, case_path.name)
        records = _expand_record_files(records, base_dir, skipped)
        return {'records': records, 'sources': sources, 'skipped': skipped, 'warnings': warnings,
                'resources': []}

    found = _iter_corpus_in_obj(case)
    if found:
        add_rows(found, case_path.name)
    refs = []
    for key in FILE_KEYS + ('materials',):
        val = case.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    refs.append((item, None))
                elif isinstance(item, dict):
                    ref = None
                    for k in ('path', 'file', 'name', 'locator'):
                        if isinstance(item.get(k), str):
                            ref = item[k]
                            break
                    if ref and not ref.lower().startswith(('http://', 'https://')):
                        meta = {k: item[k] for k in REF_META_KEYS if k in item}
                        refs.append((ref, meta or None))
        elif isinstance(val, str) and not val.lower().startswith(('http://', 'https://')):
            refs.append((val, None))
    for ref, meta in refs:
        ref_path = Path(ref)
        if not ref_path.is_absolute():
            ref_path = base_dir / ref
        if ref_path.suffix.lower() not in ALLOWED_MATERIAL_SUFFIXES:
            skipped.append({'name': ref_path.name, 'reason': 'unsupported_material_type'})
            continue
        if not ref_path.is_file():
            skipped.append({'name': ref_path.name, 'reason': 'missing_file'})
            continue
        if ref_path.resolve() == case_path.resolve() or ref_path.resolve() in seen_files:
            continue
        seen_files.add(ref_path.resolve())
        rows, status = _read_material_file(ref_path)
        if rows:
            add_rows(rows, ref_path.name, meta)
        else:
            skipped.append({'name': ref_path.name, 'reason': status})
    for extra in extra_dirs or []:
        extra_path = Path(extra)
        if not extra_path.is_dir():
            skipped.append({'name': extra_path.name, 'reason': 'missing_directory'})
            continue
        for path in sorted(extra_path.iterdir()):
            if not path.is_file() or path.suffix.lower() not in ALLOWED_MATERIAL_SUFFIXES:
                continue
            if path.resolve() == case_path.resolve() or path.resolve() in seen_files:
                continue
            rows, status = _read_material_file(path)
            if rows:
                seen_files.add(path.resolve())
                add_rows(rows, path.name)
            else:
                skipped.append({'name': path.name, 'reason': status})
    resource_index = []
    for manifest in find_resources_yaml(case_path, extra_dirs):
        resolved, missing = parse_resources_yaml(manifest)
        resolved_names = []
        for entry in resolved:
            target = entry['path']
            files = []
            if target.is_dir():
                try:
                    files = sorted(p for p in target.rglob('*') if p.is_file())[:120]
                except OSError:
                    files = []
            elif target.is_file():
                files = [target]
            for path in files:
                if path.suffix.lower() not in ALLOWED_MATERIAL_SUFFIXES:
                    continue
                try:
                    if path.resolve() == case_path.resolve() or path.resolve() in seen_files:
                        continue
                except OSError:
                    continue
                rows, status = _read_material_file(path)
                if rows:
                    seen_files.add(path.resolve())
                    add_rows(rows, path.name)
                    resolved_names.append(path.name)
                else:
                    skipped.append({'name': path.name, 'reason': status})
        for item in missing[:20]:
            skipped.append(item)
        if resolved or missing:
            resource_index.append({'name': manifest.name, 'n_resolved': len(resolved_names),
                                   'resolved': sorted(set(resolved_names))[:50],
                                   'missing': [m['name'] for m in missing[:10]]})
    records = _expand_record_files(records, base_dir, skipped)
    if not records:
        for path, rows, status in _auto_discover(base_dir, case_path, seen_files):
            add_rows(rows, path.name)
    if not records:
        warnings.append('no literature records found in case or materials')
    return {'records': records, 'sources': sources, 'skipped': skipped, 'warnings': warnings,
            'resources': resource_index}


def normalize_corpus(rows, cfg):
    records = []
    rejected = []
    for idx, raw in enumerate(rows):
        if isinstance(raw, str) and len(raw.strip()) >= 40:
            first = raw.strip().splitlines()[0][:200]
            raw = {'title': first, 'text': raw.strip()}
        rec = normalize_record(raw, idx, cfg)
        if rec is None:
            rejected.append({'index': idx, 'reason': 'not_an_object'})
            continue
        records.append(rec)
    return records, rejected
