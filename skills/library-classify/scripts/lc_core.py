'''Shared helpers for library-classify: IO, text decoding, metadata parsing.
Standard library only; deterministic; UTF-8 without BOM; LF newlines.
'''
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import zipfile
import zlib
from pathlib import Path

SKILL_NAME = 'library-classify'
SKILL_VERSION = '1.0.0'
TEXT_LIMIT = 200000
STOPWORDS = {'the', 'a', 'an', 'of', 'for', 'and', 'or', 'in', 'on', 'to', 'with', 'by', 'from', 'at', 'as', 'is', 'are', 'using', 'via', 'based', 'study', 'analysis', 'new', 'novel', 'toward', 'towards', 'into'}


class LCError(Exception):
    '''Readable error for bad input or configuration.'''


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    p = Path(path)
    if not p.is_file():
        raise LCError('file not found: ' + p.name)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise LCError('cannot read ' + p.name + ': ' + str(exc)) from exc
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise LCError(p.name + ' is not valid UTF-8 JSON: ' + str(exc)) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LCError('invalid JSON in ' + p.name + ': line ' + str(exc.lineno) + ' column ' + str(exc.colno) + ': ' + exc.msg) from exc


def dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n'


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dump_json(obj), encoding='utf-8', newline='\n')


def clean_text(text):
    if not isinstance(text, str):
        return ''
    text = unicodedata.normalize('NFKC', text)
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace(chr(0xa0), ' ')
    buf = []
    for ch in text:
        if ch in '\n\t' or unicodedata.category(ch)[0] != 'C':
            buf.append(ch)
    text = ''.join(buf)
    text = re.sub('[ \t]+', ' ', text)
    text = re.sub('\n{3,}', '\n\n', text)
    return text.strip()


def collapse_ws(text):
    return re.sub('\s+', ' ', clean_text(text)).strip()


def norm_title(text):
    text = collapse_ws(text).lower()
    return ''.join(ch for ch in text if ch.isalnum())


def norm_doi(value):
    if not isinstance(value, str):
        return ''
    s = value.strip().lower()
    s = re.sub('^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', s)
    m = re.search('10\.\\d{4,9}/[^\\s\"<>]+', s)
    return m.group(0).rstrip('.,;)]}') if m else ''


DOI_FIND = re.compile('10\\.\\d{4,9}/[^\\s\"<>]+')
ARXIV_FIND = re.compile('(?i)(?:arxiv[:\\s/_-]*)?((?:0[7-9]|1[0-4]|2\\d)\\d{2}\\.\\d{4,5})(v\\d+)?')
YEAR_FIND = re.compile('(?<!\\d)((?:19|20)\\d{2})(?!\\d)')


def find_doi(text):
    if not isinstance(text, str):
        return ''
    m = DOI_FIND.search(text)
    return norm_doi(m.group(0)) if m else ''


def norm_arxiv(value):
    if not isinstance(value, str):
        return ''
    s = value.strip()
    s = re.sub('(?i)^arxiv[:\\s/_-]*', '', s)
    s = re.sub('(?i)^https?://arxiv\\.org/(?:abs|pdf)/', '', s)
    s = s.removesuffix('.pdf')
    m = re.match('((?:0[7-9]|1[0-4]|2\\d)\\d{2}\\.\\d{4,5})(v\\d+)?$', s)
    if m:
        return m.group(1) + (m.group(2) or '').lower()
    return s.lower()


def parse_year(value):
    if isinstance(value, int) and 1800 <= value <= 2100:
        return value
    if not isinstance(value, str):
        return None
    m = YEAR_FIND.search(value)
    if m:
        y = int(m.group(1))
        if 1800 <= y <= 2100:
            return y
    return None


def split_authors(value):
    if isinstance(value, list):
        return [collapse_ws(v) for v in value if isinstance(v, str) and collapse_ws(v)]
    if not isinstance(value, str):
        return []
    s = collapse_ws(value)
    if not s:
        return []
    if ';' in s or '；' in s:
        parts = re.split('[;；]', s)
    elif ' and ' in s:
        parts = s.split(' and ')
    elif '、' in s or '，' in s:
        parts = re.split('[、，]', s)
    elif ',' in s and not re.match("^[A-Z][\\w'-]+,\\s*[A-Z][\\w'-]+$", s):
        parts = s.split(',')
    else:
        parts = [s]
    return [p.strip() for p in parts if p.strip()]


def split_keywords(value):
    if isinstance(value, list):
        return [collapse_ws(v) for v in value if isinstance(v, str) and collapse_ws(v)]
    if not isinstance(value, str):
        return []
    return [p.strip() for p in re.split('[;；,，、|]', value) if p.strip()]


def slugify(text, maxlen=80):
    if not isinstance(text, str):
        return ''
    s = unicodedata.normalize('NFKD', text)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = unicodedata.normalize('NFKC', s).lower()
    buf = []
    for ch in s:
        buf.append(ch if ch.isalnum() else '-')
    out = re.sub('-+', '-', ''.join(buf)).strip('-')
    if maxlen and len(out) > maxlen:
        cut = out[:maxlen]
        if '-' in cut[maxlen // 2:]:
            cut = cut.rsplit('-', 1)[0]
        out = cut.strip('-')
    return out


INITIALS = set('abcdefghijklmnopqrstuvwxyz')


def first_author_surname(authors):
    if not authors:
        return ''
    name = collapse_ws(authors[0])
    if not name:
        return ''
    if ',' in name:
        return slugify(name.split(',')[0], 30)
    if re.search('[\u3400-\u9fff]', name):
        return slugify(name, 30)
    name = re.sub('\\b[A-Z]\\.', ' ', name)
    tokens = [t for t in re.split('\\s+', name) if t]
    if not tokens:
        return ''
    last = tokens[-1]
    if len(tokens) > 1 and (len(last) <= 2 or last.lower() in INITIALS):
        last = tokens[-2]
    return slugify(last, 30)


RESERVED_NAMES = {'con', 'prn', 'aux', 'nul'}
RESERVED_NAMES.update('com' + str(i) for i in range(1, 10))
RESERVED_NAMES.update('lpt' + str(i) for i in range(1, 10))


def safe_filename(name, maxlen=80):
    s = unicodedata.normalize('NFKC', name or '')
    buf = []
    for ch in s:
        if ch in '<>:"/\\|?*':
            continue
        if ch in ' .-' or unicodedata.category(ch)[0] != 'C':
            buf.append(ch)
    s = re.sub('\\s+', ' ', ''.join(buf)).strip().strip('.')
    stem, dot, ext = s.rpartition('.')
    if not dot or not stem:
        stem, ext = s, ''
    stem = re.sub('-+', '-', stem).strip('- .')
    if len(stem) > maxlen:
        stem = stem[:maxlen].rstrip('- .')
    if not stem:
        stem = 'untitled'
    if stem.lower() in RESERVED_NAMES:
        stem = '_' + stem
    ext = re.sub('[^A-Za-z0-9]', '', ext).lower()
    return stem + ('.' + ext if ext else '')


LINE_KEYS = {
    'title': 'title', 'authors': 'authors', 'author': 'authors', 'year': 'year', 'date': 'year',
    'journal': 'journal', 'venue': 'journal', 'conference': 'journal', 'booktitle': 'journal',
    'doi': 'doi', 'arxiv': 'arxiv_id', 'arxiv id': 'arxiv_id', 'eprint': 'arxiv_id',
    'keywords': 'keywords', 'tags': 'keywords', 'abstract': 'abstract',
    'type': 'declared_type', 'kind': 'declared_type', 'document type': 'declared_type',
    'version': 'declared_version', 'role': 'declared_version', 'note': 'notes', 'notes': 'notes',
    'volume': 'volume', 'pages': 'pages', 'publisher': 'publisher', 'institution': 'institution',
    'degree': 'degree', 'related doi': 'related_doi', 'is version of': 'related_doi',
    'issn': 'issn', 'isbn': 'isbn', 'url': 'url', 'language': 'language',
    '标题': 'title', '题目': 'title', '作者': 'authors', '年份': 'year', '期刊': 'journal',
    '会议': 'journal', '关键词': 'keywords', '摘要': 'abstract', '类型': 'declared_type',
    '文献类型': 'declared_type', '版本': 'declared_version', '备注': 'notes', '注释': 'notes',
    '相关doi': 'related_doi', '关联doi': 'related_doi',
}

TYPE_SYNONYMS = {
    'article': 'article', 'journal-article': 'article', 'journal_article': 'article', 'research-article': 'article',
    'original article': 'article', 'review': 'article', 'paper': 'article', 'fulltext': 'article',
    'preprint': 'preprint', 'preprint-article': 'preprint', 'pre-print': 'preprint', 'unpublished': 'preprint',
    'conference': 'conference', 'conference-paper': 'conference', 'conference_paper': 'conference',
    'proceedings': 'conference', 'inproceedings': 'conference', 'inproceedings-paper': 'conference',
    'thesis': 'thesis', 'phdthesis': 'thesis', 'mastersthesis': 'thesis', 'dissertation': 'thesis',
    'supplement': 'supplement', 'supplementary': 'supplement', 'supplementary-material': 'supplement',
    'supplementary material': 'supplement', 'supporting information': 'supplement', 'si': 'supplement',
    'dataset': 'dataset', 'data': 'dataset', 'data-set': 'dataset',
    'erratum': 'erratum', 'corrigendum': 'erratum', 'correction': 'erratum', 'retraction': 'erratum',
    'revision': 'revision', 'revised': 'revision',
    'scanned': 'scanned', 'scan': 'scanned', 'unknown': 'misc', 'misc': 'misc',
    '期刊论文': 'article', '论文': 'article', '期刊': 'article', '预印本': 'preprint',
    '会议论文': 'conference', '会议': 'conference', '学位论文': 'thesis', '毕业论文': 'thesis',
    '补充材料': 'supplement', '附录': 'supplement', '数据集': 'dataset', '勘误': 'erratum',
    '修订版': 'revision', '扫描件': 'scanned', '其他': 'misc',
}


def map_type(value):
    if not isinstance(value, str):
        return ''
    key = collapse_ws(value).lower()
    if key in TYPE_SYNONYMS:
        return TYPE_SYNONYMS[key]
    for token in re.split('[^a-z0-9]+', key):
        if token in TYPE_SYNONYMS:
            return TYPE_SYNONYMS[token]
    return ''


KEY_ALIASES = {
    '标题': 'title', '题目': 'title', '作者': 'authors', '年份': 'year', '期刊': 'journal',
    '会议': 'journal', '刊名': 'journal', '关键词': 'keywords', '摘要': 'abstract',
    '类型': 'declared_type', '文献类型': 'declared_type', '版本': 'declared_version',
    '备注': 'notes', '注释': 'notes', '相关doi': 'related_doi', '关联doi': 'related_doi',
    '语言': 'language', '出版社': 'publisher', '卷': 'volume', '页码': 'pages',
    '学位': 'degree', '机构': 'institution',
}


def normalize_fields(raw, source):
    meta = {}
    evidence = {}
    for key, value in (raw or {}).items():
        k = str(key).strip().lower()
        k = KEY_ALIASES.get(k, k)
        if value is None or value == '' or value == []:
            continue
        if k in ('authors', 'author'):
            val = split_authors(value)
            if val:
                meta['authors'] = val
                evidence['authors'] = source
        elif k == 'year':
            val = parse_year(value)
            if val:
                meta['year'] = val
                evidence['year'] = source
        elif k == 'doi':
            val = norm_doi(value)
            if val:
                meta['doi'] = val
                evidence['doi'] = source
        elif k == 'related_doi':
            val = norm_doi(value)
            if val:
                meta['related_doi'] = val
                evidence['related_doi'] = source
        elif k in ('arxiv_id', 'arxiv', 'eprint'):
            val = norm_arxiv(value)
            if val:
                meta['arxiv_id'] = val
                evidence['arxiv_id'] = source
        elif k == 'keywords':
            val = split_keywords(value)
            if val:
                meta['keywords'] = val
                evidence['keywords'] = source
        elif k in ('declared_type', 'type', 'kind'):
            mapped = map_type(value)
            val = mapped or collapse_ws(value).lower()
            if val:
                meta['declared_type'] = val
                evidence['declared_type'] = source
        elif k in ('declared_version', 'version', 'role'):
            val = collapse_ws(value)
            if val:
                meta['declared_version'] = val
                evidence['declared_version'] = source
        elif k == 'abstract':
            val = clean_text(value)[:2000]
            if val:
                meta['abstract'] = val
                evidence['abstract'] = source
        elif k in ('title', 'journal', 'volume', 'pages', 'publisher', 'institution', 'degree', 'notes', 'issn', 'isbn', 'url', 'language', 'duplicate_of', 'version_of'):
            val = collapse_ws(value)
            if val:
                meta[k] = val
                evidence[k] = source
        else:
            val = collapse_ws(value) if isinstance(value, str) else value
            meta[k] = val
            evidence[k] = source
    return meta, evidence


def parse_kv_block(text):
    raw = {}
    ev = {}
    for line in text.split('\n')[:120]:
        s = line.strip()
        if not s:
            continue
        found = []
        for cm in re.finditer('[:：]', s):
            pos = cm.start()
            head = s[max(0, pos - 25):pos]
            hm = re.search('([A-Za-z一-龥][A-Za-z /_一-龥-]{0,24})$', head)
            if not hm:
                continue
            tokens = hm.group(1).split()
            chosen = None
            for i in range(len(tokens)):
                sub = ' '.join(tokens[i:])
                key = ' '.join(sub.lower().split())
                if key in LINE_KEYS:
                    chosen = (key, pos - len(sub))
                    break
            if chosen:
                found.append((chosen[1], cm.end(), chosen[0]))
        if not found:
            continue
        found.sort()
        for idx, (start, end, key) in enumerate(found):
            value_end = found[idx + 1][0] if idx + 1 < len(found) else len(s)
            val = s[end:value_end].strip(' -;|,')
            field = LINE_KEYS[key]
            if val and field not in raw:
                raw[field] = val
                ev[field] = 'line: ' + s[start:min(len(s), start + 120)]
    return raw, ev


def parse_bibtex(text):
    raw = {}
    ev = {}
    m = re.search('(?is)@(\\w+)\\s*\\{\\s*([^,]*),', text)
    if not m:
        return raw, ev
    etype = m.group(1).lower()
    body = text[m.end():m.end() + 12000]
    for fm in re.finditer('(\\w+)\\s*=\\s*(?:\\{((?:[^{}]|\\{[^{}]*\\})*)\\}|\"([^\"]*)\")', body):
        name = fm.group(1).lower()
        val = fm.group(2) if fm.group(2) is not None else (fm.group(3) or '')
        val = collapse_ws(val)
        if name in LINE_KEYS and LINE_KEYS[name] not in raw and val:
            raw[LINE_KEYS[name]] = val
            ev[LINE_KEYS[name]] = 'bibtex: ' + fm.group(1) + ' = ' + val[:80]
    if etype in ('article', 'inproceedings', 'conference', 'phdthesis', 'mastersthesis', 'misc', 'unpublished', 'incollection'):
        raw.setdefault('type', etype)
        ev.setdefault('type', 'bibtex entry type ' + etype)
    return raw, ev


def parse_ris(text):
    raw = {}
    ev = {}
    if not re.search('(?m)^TY  - ', text):
        return raw, ev
    authors = []
    keywords = []
    mapping = {'TI': 'title', 'T1': 'title', 'PY': 'year', 'Y1': 'year', 'DA': 'year', 'JO': 'journal', 'JF': 'journal', 'T2': 'journal', 'DO': 'doi', 'AB': 'abstract', 'VL': 'volume', 'PB': 'publisher', 'UR': 'url', 'LA': 'language'}
    ty_map = {'JOUR': 'article', 'CONF': 'conference', 'CPAPER': 'conference', 'THES': 'thesis', 'DATA': 'dataset', 'UNPB': 'preprint', 'SUPP': 'supplement', 'BOOK': 'book', 'GEN': 'misc'}
    for line in text.split('\n'):
        m = re.match('^([A-Z][A-Z0-9])  - ?(.*)$', line)
        if not m:
            continue
        tag = m.group(1)
        val = m.group(2).strip()
        if tag == 'ER':
            break
        if tag == 'TY':
            raw.setdefault('type', ty_map.get(val.upper(), val.lower()))
            ev.setdefault('type', 'ris TY ' + val)
        elif tag in ('AU', 'A1'):
            authors.append(val)
            ev.setdefault('authors', 'ris ' + tag + ': ' + val[:60])
        elif tag == 'KW':
            keywords.append(val)
            ev.setdefault('keywords', 'ris KW')
        elif tag in mapping and mapping[tag] not in raw:
            raw[mapping[tag]] = val
            ev[mapping[tag]] = 'ris ' + tag + ': ' + val[:80]
    if authors:
        raw['authors'] = '; '.join(authors)
    if keywords:
        raw['keywords'] = '; '.join(keywords)
    return raw, ev


def parse_jats(text):
    raw = {}
    ev = {}
    if '<article-title' not in text and '<journal-title' not in text:
        return raw, ev
    def tag(name):
        m = re.search('(?is)<' + name + '[^>]*>(.*?)</' + name + '>', text)
        return re.sub('\\s+', ' ', re.sub('<[^>]+>', ' ', m.group(1))).strip() if m else ''
    t = tag('article-title')
    if t:
        raw['title'] = t
        ev['title'] = 'jats article-title'
    j = tag('journal-title')
    if j:
        raw['journal'] = j
        ev['journal'] = 'jats journal-title'
    m = re.search('(?is)<article-id[^>]*pub-id-type=[\"\']doi[\"\'][^>]*>(.*?)</article-id>', text)
    if m:
        raw['doi'] = collapse_ws(m.group(1))
        ev['doi'] = 'jats article-id doi'
    m = re.search('(?is)<pub-date[^>]*>.*?<year[^>]*>(.*?)</year>', text)
    if m:
        raw['year'] = collapse_ws(m.group(1))
        ev['year'] = 'jats pub-date year'
    auths = []
    for am in re.finditer('(?is)<contrib[^>]*contrib-type=[\"\']author[\"\'][^>]*>(.*?)</contrib>', text):
        sn = re.search('(?is)<surname>(.*?)</surname>', am.group(1))
        gn = re.search('(?is)<given-names>(.*?)</given-names>', am.group(1))
        if sn:
            auths.append(collapse_ws(((gn.group(1) + ' ') if gn else '') + sn.group(1)))
    if auths:
        raw['authors'] = '; '.join(auths)
        ev['authors'] = 'jats contrib authors'
    kws = re.findall('(?is)<kwd>(.*?)</kwd>', text)
    if kws:
        raw['keywords'] = '; '.join(collapse_ws(re.sub('<[^>]+>', ' ', k)) for k in kws)
        ev['keywords'] = 'jats kwd'
    ab = tag('abstract')
    if ab:
        raw['abstract'] = ab
        ev['abstract'] = 'jats abstract'
    return raw, ev


FILENAME_GENERIC = {'paper', 'download', 'downloads', 'fulltext', 'full text', 'scan', 'scanned', 'document', 'doc', 'file', 'final', 'preprint', 'article', 'main', 'manuscript', '正文', '论文', '补充材料'}


def parse_filename(rel_path):
    name = Path(str(rel_path)).name
    stem = name.rsplit('.', 1)[0] if '.' in name else name
    raw = {}
    ev = {}
    rest = re.sub(DOI_FIND, ' ', stem)
    d = find_doi(stem)
    if d:
        raw['doi'] = d
        ev['doi'] = 'filename token'
    am = re.search('(?i)arxiv[:\\s_-]*((?:0[7-9]|1[0-4]|2\\d)\\d{2}\\.\\d{4,5})(v\\d+)?', rest)
    if am:
        raw['arxiv_id'] = am.group(1) + (am.group(2) or '').lower()
        ev['arxiv_id'] = 'filename: ' + am.group(0)[:60]
        rest = rest.replace(am.group(0), ' ')
    else:
        bm = re.match('^((?:0[7-9]|1[0-4]|2\\d)\\d{2}\\.\\d{4,5})(v\\d+)?(?:[\\s_-]+(.*))?$', rest.strip())
        if bm:
            raw['arxiv_id'] = bm.group(1) + (bm.group(2) or '').lower()
            ev['arxiv_id'] = 'filename: ' + bm.group(0)[:60]
            rest = bm.group(3) or ''
    cleanstem = re.sub('_+', ' ', rest).strip()
    m = re.match('^([^-]{1,40}?)[\\s-]+((?:19|20)\\d{2})[\\s-]+(.+)$', cleanstem) if not d else None
    if m:
        author = m.group(1).strip(' -.')
        if author and author.lower() not in FILENAME_GENERIC and not re.fullmatch('[0-9.]+', author):
            raw['authors'] = author
            raw['year'] = m.group(2)
            title = re.sub('\\s+', ' ', m.group(3)).strip(' -.')
            if title:
                raw['title'] = title
            ev['authors'] = 'filename prefix'
            ev['year'] = 'filename year token'
            ev['title'] = 'filename remainder'
        else:
            raw['year'] = m.group(2)
            ev['year'] = 'filename year token'
    else:
        ym = YEAR_FIND.search(cleanstem)
        if ym:
            raw['year'] = ym.group(1)
            ev['year'] = 'filename year token'
    return raw, ev


def decode_text_bytes(data):
    if data.startswith(b'\xef\xbb\xbf'):
        return data.decode('utf-8-sig', 'replace'), 'utf-8-sig', False
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        try:
            return data.decode('utf-16'), 'utf-16', False
        except UnicodeDecodeError:
            return data.decode('utf-16', 'replace'), 'utf-16', True
    if b'\x00' in data[:4096]:
        return '', 'binary', True
    for enc in ('utf-8', 'gb18030', 'big5'):
        try:
            return data.decode(enc), enc, False
        except UnicodeDecodeError:
            continue
    return data[:TEXT_LIMIT].decode('latin-1'), 'latin-1', True


def _pdf_read_paren(chunk, i):
    depth = 1
    j = i + 1
    buf = bytearray()
    n = len(chunk)
    while j < n and depth > 0:
        c = chunk[j]
        if c == 92 and j + 1 < n:
            buf.append(c)
            buf.append(chunk[j + 1])
            j += 2
            continue
        if c == 40:
            depth += 1
        elif c == 41:
            depth -= 1
            if depth == 0:
                break
        buf.append(c)
        j += 1
    return bytes(buf), j + 1


def _pdf_strings(chunk, accept_all=False):
    res = []
    i = 0
    n = len(chunk)
    while i < n:
        if chunk[i] == 40:
            buf, j = _pdf_read_paren(chunk, i)
            k = j
            while k < n and chunk[k] in b' \t\r\n':
                k += 1
            if accept_all or chunk[k:k+2] == b'Tj' or chunk[k:k+1] in (b"'", b'"'):
                res.append(decode_pdf_string(buf))
            i = j
        else:
            i += 1
    return res


def _iter_pdf_streams(data):
    count = 0
    for m in re.finditer(b'stream\\r?\\n(.*?)\\r?\\nendstream', data, re.S):
        count += 1
        if count > 300:
            break
        raw = m.group(1)
        cand = None
        try:
            cand = zlib.decompress(raw)
        except Exception:
            cand = raw
        if b'BT' in cand or b'Tj' in cand or b'TJ' in cand or len(cand) < 4000:
            yield cand


def extract_pdf(data):
    info = {'is_pdf': False, 'text': '', 'meta': {}, 'encrypted': False, 'text_layer_missing': False}
    if not data.startswith(b'%PDF'):
        return info
    info['is_pdf'] = True
    if b'/Encrypt' in data[:50000]:
        info['encrypted'] = True
        return info
    meta_raw = {}
    head = data[:120000]
    for key, field in ((b'Title', 'title'), (b'Author', 'authors'), (b'Subject', 'notes')):
        m = re.search(b'/' + key + b'\\s*\\(((?:\\\\.|[^\\\\()])*)\\)', head)
        if m:
            val = collapse_ws(decode_pdf_string(m.group(1)))
            if val and not val.startswith('/'):
                meta_raw[field] = val
    info['meta'] = meta_raw
    parts = []
    total = 0
    for chunk in _iter_pdf_streams(data):
        chunk = chunk[:TEXT_LIMIT]
        txt = ''
        if b'Tj' in chunk or b"'" in chunk or b'"' in chunk:
            txt = ' '.join(_pdf_strings(chunk))
        if b'TJ' in chunk:
            for tm in re.finditer(b'\\[(.*?)\\]\\s*TJ', chunk, re.S):
                txt += ' ' + ' '.join(_pdf_strings(tm.group(1), accept_all=True))
        if txt.strip():
            parts.append(txt)
            total += len(txt)
        if total > TEXT_LIMIT:
            break
    text = clean_text(' '.join(parts))[:TEXT_LIMIT]
    info['text'] = text
    if len(text) < 30:
        info['text_layer_missing'] = True
    return info


def extract_docx(data):
    import html
    import io
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if 'word/document.xml' not in z.namelist():
                return None
            xml = z.read('word/document.xml').decode('utf-8', 'replace')[:TEXT_LIMIT]
    except Exception:
        return None
    xml = re.sub('</w:p>', '\n', xml)
    text = html.unescape(re.sub('<[^>]+>', '', xml))
    return clean_text(text)[:TEXT_LIMIT]


def make_simple_pdf(text, mode='text'):
    if mode == 'corrupt':
        return b'%PDF-1.4\n' + bytes([0, 255, 254, 1, 2]) + b'corrupt-stream'
    if mode == 'encrypted':
        return b'%PDF-1.4\n1 0 obj << /Encrypt 2 0 R >> endobj\n%%EOF\n'
    lines = [ln for ln in str(text).split('\n')]
    if mode == 'no_text':
        lines = []
    ops = ['BT /F1 12 Tf 72 720 Td']
    for ln in lines[:60]:
        safe = ln.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        ops.append('(' + safe + ') Tj 0 -14 Td')
    ops.append('ET')
    stream = '\n'.join(ops).encode('latin-1', 'replace')
    return (b'%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n'
            b'2 0 obj << /Type /Page /Contents 3 0 R >> endobj\n'
            b'3 0 obj << /Length ' + str(len(stream)).encode() + b' >>\nstream\n'
            + stream + b'\nendstream\nendobj\n%%EOF\n')


DEFAULT_RULES = {
    'version': 1,
    'dir_template': '{kind}/{year}',
    'name_template': '{first_author}-{year}-{short_title}',
    'max_name_length': 80,
    'max_tags': 8,
    'topics': {},
    'topic_priority': [],
    'tag_synonyms': {},
    'keep_priority': ['article', 'conference', 'thesis', 'revision', 'preprint', 'erratum', 'supplement', 'dataset', 'misc', 'scanned'],
    'truncate_title_words': 5,
    'unknown_topic': 'general',
}


def load_rules(case, case_dir, rules_path=None):
    merged = dict(DEFAULT_RULES)
    merged['topics'] = {}
    merged['tag_synonyms'] = {}
    merged['topic_priority'] = []
    merged['keep_priority'] = list(DEFAULT_RULES['keep_priority'])

    def apply(obj, label, base):
        if obj is None:
            return
        if isinstance(obj, str):
            p = Path(obj)
            if not p.is_absolute():
                p = Path(base) / p
            obj = read_json(p)
            label = label + ':' + p.name
        if not isinstance(obj, dict):
            raise LCError('rules from ' + label + ' must be a JSON object')
        for k, v in obj.items():
            if k == 'topics':
                if not isinstance(v, dict):
                    raise LCError('rules.topics must map topic name to keyword list')
                for t, kws in v.items():
                    if isinstance(kws, str):
                        kws = [kws]
                    if not isinstance(kws, list):
                        raise LCError('rules.topics.' + str(t) + ' must be a list of keywords')
                    cleaned = [collapse_ws(str(x)) for x in kws if collapse_ws(str(x))]
                    if cleaned:
                        merged['topics'][str(t)] = cleaned
            elif k == 'tag_synonyms':
                if not isinstance(v, dict):
                    raise LCError('rules.tag_synonyms must be an object')
                merged['tag_synonyms'] = {str(a).lower(): str(b).lower() for a, b in v.items()}
            elif k == 'topic_priority':
                if not isinstance(v, list):
                    raise LCError('rules.topic_priority must be a list')
                merged['topic_priority'] = [str(x) for x in v]
            elif k in ('dir_template', 'name_template', 'unknown_topic'):
                if not isinstance(v, str):
                    raise LCError('rules.' + k + ' must be a string')
                merged[k] = v
            elif k in ('max_name_length', 'max_tags', 'truncate_title_words', 'version'):
                if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                    raise LCError('rules.' + k + ' must be a non-negative integer')
                merged[k] = v
            elif k == 'keep_priority':
                if not isinstance(v, list):
                    raise LCError('rules.keep_priority must be a list')
                merged[k] = [str(x) for x in v]
            else:
                merged[k] = v

    inline = case.get('rules') if isinstance(case, dict) else None
    apply(inline, 'case', case_dir)
    if rules_path:
        apply(read_json(rules_path), str(rules_path), case_dir)
    if merged['max_name_length'] < 16:
        merged['max_name_length'] = 16
    return merged


def make_minimal_docx(text):
    import html
    import io
    body = ''
    for ln in str(text).split('\n'):
        body += '<w:p><w:r><w:t xml:space="preserve">' + html.escape(ln) + '</w:t></w:r></w:p>'
    doc = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>' + body + '</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        def put(name, data):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
        put('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        put('word/document.xml', doc)
    return buf.getvalue()


def safe_relpath(value):
    s = str(value or '').replace('\\', '/').strip()
    while s.startswith('./'):
        s = s[2:]
    if not s or s.startswith('/') or re.match('^[A-Za-z]:', s):
        return None
    parts = [p for p in s.split('/') if p not in ('', '.')]
    if not parts or any(p == '..' for p in parts):
        return None
    return '/'.join(parts)


def _overlay_lookup(mapping, rel):
    if not isinstance(mapping, dict):
        return None
    name = rel.rsplit('/', 1)[-1]
    if rel in mapping:
        return mapping[rel]
    if name in mapping:
        return mapping[name]
    stem = name.rsplit('.', 1)[0]
    if stem in mapping:
        return mapping[stem]
    return None


CASE_LIST_KEYS = ('files', 'library', 'items', 'materials', 'entries')
CASE_DIR_KEYS = ('library_dir', 'input_dir', 'materials_dir', 'root_dir', 'input_path', 'library_path', 'root')


def _case_listing(case, base):
    for key in CASE_LIST_KEYS:
        v = case.get(key)
        if isinstance(v, list):
            return v, key
        if isinstance(v, dict) and isinstance(v.get('files'), list):
            return v['files'], key + '.files'
    for key in CASE_DIR_KEYS:
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            p = Path(v)
            if not p.is_absolute():
                p = base / p
            if not p.is_dir():
                raise LCError('input directory in case.' + key + ' not found: ' + p.name)
            return 'DIR:' + str(p), key
    for name in ('library', 'files', 'materials', 'data', 'input'):
        p = base / name
        if p.is_dir():
            return 'DIR:' + str(p), 'sibling:' + name
    return 'DIR:' + str(base), 'case_dir'


def _sidecar_text(base, sidecar_dir, rel):
    if not sidecar_dir:
        return None
    sd = Path(sidecar_dir)
    if not sd.is_absolute():
        sd = Path(base) / sd
    name = rel.rsplit('/', 1)[-1]
    stem = name.rsplit('.', 1)[0]
    for cand in (sd / (rel + '.txt'), sd / (rel.rsplit('.', 1)[0] + '.txt'), sd / (name + '.txt'), sd / (stem + '.txt')):
        if cand.is_file():
            try:
                return cand.read_text('utf-8-sig')
            except (OSError, UnicodeDecodeError):
                return None
    return None


def collect_case(case_path, sidecar_dir=None):
    cp = Path(case_path)
    case = read_json(cp)
    if not isinstance(case, dict):
        raise LCError('case.json must contain a JSON object')
    base = cp.parent
    case_id = case.get('case_id')
    if case_id is None:
        case_id = case.get('id')
    notes = []
    if case_id is None:
        case_id = cp.stem
        notes.append('case_id missing from input; used file stem')
    case_id = str(case_id)
    aliases = case.get('aliases') if isinstance(case.get('aliases'), dict) else {}
    meta_overlay = case.get('metadata') if isinstance(case.get('metadata'), dict) else {}
    if not meta_overlay and isinstance(case.get('metadata_overrides'), dict):
        meta_overlay = case['metadata_overrides']
    version_notes = case.get('version_notes')
    if not isinstance(version_notes, dict):
        version_notes = {}
    admin_notes = case.get('administrative_notes')
    if admin_notes is None:
        admin_notes = case.get('admin_notes')
    sidecars = case.get('sidecars') if isinstance(case.get('sidecars'), dict) else {}
    listing, how = _case_listing(case, base)
    entries = []
    if listing == 'DIR:' + str(base) or (isinstance(listing, str) and listing.startswith('DIR:')):
        root = Path(listing[4:])
        root_res = root.resolve()
        is_case_dir = root_res == base.resolve()
        for p in sorted(root.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if any(part.startswith('.') for part in rel.split('/')):
                continue
            if is_case_dir and rel in ('case.json', 'task.md'):
                continue
            err = None
            if p.is_symlink():
                err = 'symlink_not_followed'
            entries.append({'rel': rel, 'source_path': None if err else str(p), 'data': None, 'metadata': {}, 'notes': [], 'error': err, 'sidecar_text': None})
    else:
        if not isinstance(listing, list):
            raise LCError('case.' + str(how) + ' must be a list of file entries')
        for i, e in enumerate(listing):
            meta = {}
            err = None
            data = None
            render = None
            text = None
            rel_raw = ''
            if isinstance(e, str):
                rel_raw = e
            elif isinstance(e, dict):
                rel_raw = e.get('path') or e.get('name') or e.get('relpath') or e.get('file') or ''
                if isinstance(e.get('metadata'), dict):
                    meta = dict(e['metadata'])
                if e.get('readable') is False or str(e.get('permission', '')).lower() in ('denied', 'none', 'read_denied'):
                    err = 'permission_denied'
                render = e.get('render') or e.get('format_hint')
                for tk in ('text', 'content', 'text_content', 'ocr_text'):
                    if isinstance(e.get(tk), str):
                        text = e[tk]
                        break
                if text is not None:
                    if render in ('pdf', 'pdf_no_text', 'pdf_corrupt', 'pdf_encrypted'):
                        mode = 'text' if render == 'pdf' else render.removeprefix('pdf_')
                        data = make_simple_pdf(text, mode)
                    elif render == 'docx':
                        data = make_minimal_docx(text)
                    else:
                        data = text.encode('utf-8')
            else:
                err = 'bad_entry'
            rel = safe_relpath(rel_raw)
            if rel is None:
                entries.append({'rel': str(rel_raw or ('entry-' + str(i + 1))), 'source_path': None, 'data': None, 'metadata': meta, 'notes': [], 'error': 'unsafe_or_empty_path', 'sidecar_text': None})
                continue
            source_path = None
            if err is None and data is None:
                p = base / rel
                if not p.is_file() and isinstance(e, dict):
                    for sk in ('source_path', 'file_path', 'abs_path', 'local_path', 'src_path'):
                        cand = e.get(sk)
                        if isinstance(cand, str) and cand.strip() and Path(cand).is_file():
                            p = Path(cand)
                            break
                if not p.is_file():
                    err = 'missing_file'
                elif p.is_symlink():
                    err = 'symlink_not_followed'
                else:
                    source_path = str(p)
            alias = _overlay_lookup(aliases, rel)
            if isinstance(alias, dict):
                meta = {**alias, **meta}
            elif isinstance(alias, str) and alias.strip():
                entries_notes = ['alias: ' + alias.strip()]
            else:
                entries_notes = []
            ov = _overlay_lookup(meta_overlay, rel)
            if isinstance(ov, dict):
                meta = {**ov, **meta}
            vn = _overlay_lookup(version_notes, rel) if version_notes else None
            if isinstance(vn, str) and vn.strip():
                entries_notes.append('version_note: ' + vn.strip())
            elif isinstance(vn, dict):
                meta = {**vn, **meta}
            an = _overlay_lookup(admin_notes, rel)
            if isinstance(an, str) and an.strip():
                entries_notes.append('admin_note: ' + an.strip())
            sc = _overlay_lookup(sidecars, rel)
            sidecar_text = None
            if isinstance(sc, str) and sc.strip():
                sp = base / sc
                if sp.is_file():
                    try:
                        sidecar_text = sp.read_text('utf-8-sig')
                    except (OSError, UnicodeDecodeError):
                        sidecar_text = None
                else:
                    sidecar_text = sc
            if sidecar_text is None:
                sidecar_text = _sidecar_text(base, sidecar_dir, rel)
            entries.append({'rel': rel, 'source_path': source_path, 'data': data, 'metadata': meta, 'notes': entries_notes, 'error': err, 'sidecar_text': sidecar_text})
    entries.sort(key=lambda x: x['rel'])
    if not entries:
        notes.append('no input files found; result will be partial')
    return {'case_id': case_id, 'case': case, 'base_dir': str(base), 'entries': entries, 'notes': notes, 'how': how}


def decode_pdf_string(data):
    if isinstance(data, str):
        data = data.encode('latin-1', 'replace')
    if data.startswith(bytes([254, 255])):
        try:
            return data[2:].decode('utf-16-be')
        except UnicodeDecodeError:
            pass
    out = bytearray()
    i = 0
    n = len(data)
    simple = {110: 10, 114: 13, 116: 9, 98: 8, 102: 12, 40: 40, 41: 41, 92: 92}
    while i < n:
        ch = data[i]
        if ch == 92 and i + 1 < n:
            nxt = data[i + 1]
            if nxt in simple:
                out.append(simple[nxt])
                i += 2
                continue
            if 48 <= nxt <= 55:
                j = i + 1
                digits = ''
                while j < n and len(digits) < 3 and 48 <= data[j] <= 55:
                    digits += chr(data[j])
                    j += 1
                out.append(int(digits, 8) & 255)
                i = j
                continue
            if nxt in (10, 13):
                i += 2
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    try:
        return bytes(out).decode('utf-8')
    except UnicodeDecodeError:
        return bytes(out).decode('latin-1', 'replace')
