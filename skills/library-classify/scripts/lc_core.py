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
SKILL_VERSION = '1.3.1'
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
        raise LCError('cannot read ' + p.name + ': ' + (exc.strerror or type(exc).__name__)) from exc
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


def _author_name(v):
    if isinstance(v, str):
        return collapse_ws(v)
    if isinstance(v, dict):
        for k in ('name', 'full_name', 'fullName', 'display_name', 'displayName', 'author'):
            if isinstance(v.get(k), str) and v[k].strip():
                return collapse_ws(v[k])
        given = v.get('given') or v.get('first') or v.get('given_name') or ''
        family = v.get('family') or v.get('last') or v.get('surname') or ''
        if isinstance(given, str) and isinstance(family, str):
            return collapse_ws((given + ' ' + family) if given else family)
    return ''


def split_authors(value):
    if isinstance(value, list):
        out = []
        for v in value:
            nm = _author_name(v)
            if nm:
                out.append(nm)
        return out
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
    name = re.sub('(?i)\\bet\\s+al\\.?', ' ', name)
    name = re.sub('(?i)\\band\\s+others\\b', ' ', name)
    name = re.sub('\\b[A-Z]\\.', ' ', name)
    tokens = [t for t in re.split('\\s+', name) if t and t.lower() not in ('and', 'jr.', 'sr.')]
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
    '标题': 'title', '题目': 'title', '篇名': 'title', '作者': 'authors', '作者列表': 'authors',
    '年份': 'year', '出版年': 'year', '发表年份': 'year', '期刊': 'journal', '刊名': 'journal',
    '会议': 'journal', '会议名称': 'journal', '关键词': 'keywords', '关键字': 'keywords',
    '摘要': 'abstract', '类型': 'declared_type', '文献类型': 'declared_type', '文档类型': 'declared_type',
    '版本': 'declared_version', '版本说明': 'declared_version', '备注': 'notes', '注释': 'notes',
    '说明': 'notes', '相关doi': 'related_doi', '关联doi': 'related_doi', '语言': 'language',
    '出版社': 'publisher', '卷': 'volume', '期': 'issue', '页码': 'pages', '学位': 'degree',
    '机构': 'institution', '学校': 'institution', '链接': 'url', '网址': 'url',
    '重复于': 'duplicate_of', '版本属于': 'version_of', '替代': 'version_of',
}

FIELD_ALIASES = {
    'article title': 'title', 'article_title': 'title', 'paper_title': 'title', 'document_title': 'title',
    'author(s)': 'authors', 'creator': 'authors', 'creators': 'authors', 'author_list': 'authors',
    'publication year': 'year', 'publication_year': 'year', 'pub_year': 'year', 'published': 'year',
    'published_date': 'year', 'pub_date': 'year', 'publish_year': 'year',
    'venue': 'journal', 'publication': 'journal', 'publication_title': 'journal', 'container_title': 'journal',
    'journal_title': 'journal', 'source_title': 'journal', 'booktitle': 'journal', 'conference': 'journal',
    'kw': 'keywords', 'keyword': 'keywords', 'key words': 'keywords', 'tags': 'keywords', 'tag': 'keywords',
    'labels': 'keywords', 'subject': 'keywords', 'subjects': 'keywords',
    'doc_type': 'declared_type', 'document_type': 'declared_type', 'document type': 'declared_type',
    'genre': 'declared_type', 'doctype': 'declared_type',
    'version_label': 'declared_version', 'version_note': 'declared_version', 'version_type': 'declared_version',
    'summary': 'abstract', 'description': 'notes', 'comment': 'notes', 'comments': 'notes',
    'remark': 'notes', 'remarks': 'notes',
    'related-doi': 'related_doi', 'relateddoi': 'related_doi', 'related doi': 'related_doi',
    'is_version_of': 'related_doi', 'is version of': 'related_doi', 'version_of_doi': 'related_doi',
    'same_as': 'duplicate_of', 'same as': 'duplicate_of', 'identical_to': 'duplicate_of',
    'copy_of': 'duplicate_of', 'alias_of': 'duplicate_of', 'dupe_of': 'duplicate_of',
    'supersedes': 'version_of', 'replaces': 'version_of', 'previous_version': 'version_of',
    'previous': 'version_of', 'prev': 'version_of', 'superseded_by': 'version_of',
    'new_version_of': 'version_of', 'preprint_of': 'version_of', 'published_as': 'version_of',
    'renamed_from': 'version_of', 'older_version_of': 'version_of',
    'lang': 'language', 'link': 'url', 'uri': 'url', 'school': 'institution', 'university': 'institution',
    'degree_type': 'degree', 'page': 'pages', 'publisher_name': 'publisher',
    'arxiv': 'arxiv_id', 'arxiv_id': 'arxiv_id', 'eprint': 'arxiv_id', 'archive_id': 'arxiv_id',
    'type': 'declared_type', 'kind': 'declared_type', 'role': 'declared_version',
}


def normalize_fields(raw, source):
    meta = {}
    evidence = {}
    for key, value in (raw or {}).items():
        k = collapse_ws(str(key)).lower()
        k = KEY_ALIASES.get(k, k)
        k = FIELD_ALIASES.get(k, k)
        if value is None or value == '' or value == [] or value == {}:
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
        elif k in ('title', 'journal', 'volume', 'issue', 'pages', 'publisher', 'institution', 'degree', 'notes', 'issn', 'isbn', 'url', 'language', 'duplicate_of', 'version_of'):
            if isinstance(value, str):
                val = collapse_ws(value)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                val = str(value)
            else:
                val = ''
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


FILENAME_GENERIC = {'paper', 'download', 'downloads', 'fulltext', 'full text', 'scan', 'scanned', 'document', 'doc', 'file', 'final', 'preprint', 'article', 'main', 'manuscript', 'data', 'dataset', 'table', 'figure', 'figures', 'notes', 'note', 'draft', 'version', 'report', 'chapter', 'slides', 'poster', 'cover', 'letter', '正文', '论文', '补充材料', '数据', '备注', '草稿', '图表'}


def _strip_copy_marker(stem):
    out = re.sub('(?i)\\s*\\((?:[0-9]{1,3}|copy(?:\\s*[0-9]+)?|\\u526f\\u672c)[\\)]\\s*$', '', stem).strip()
    out = re.sub('(?i)[\\s_-]+(?:copy|\\u526f\\u672c)(?:\\s*[0-9]+)?$', '', out).strip()
    return out or stem


def parse_filename(rel_path):
    name = Path(str(rel_path)).name
    stem = name.rsplit('.', 1)[0] if '.' in name else name
    raw = {}
    ev = {}
    parse_stem = _strip_copy_marker(stem)
    rest = re.sub(DOI_FIND, ' ', parse_stem)
    d = find_doi(parse_stem)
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

    def usable_author(author):
        low = author.lower()
        return bool(author) and low not in FILENAME_GENERIC and not re.fullmatch('[0-9.]+', author)

    m = re.match('^([^-]{1,40}?)[\\s-]+((?:19|20)\\d{2})[\\s-]+(.+)$', cleanstem) if not d else None
    if m:
        author = m.group(1).strip(' -.')
        if usable_author(author):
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
    if not m and not raw.get('year'):
        pm = re.match('^(.{1,60}?)\\s*[\\(\\uff08\\[]((?:19|20)\\d{2})[\\)\\uff09\\]]\\s*(.*)$', cleanstem)
        if pm:
            author = pm.group(1).strip(' -.')
            title = re.sub('\\s+', ' ', pm.group(3)).strip(' -.')
            if usable_author(author):
                raw['authors'] = author
                ev['authors'] = 'filename prefix'
            raw['year'] = pm.group(2)
            ev['year'] = 'filename year token'
            if title:
                raw['title'] = title
                ev['title'] = 'filename remainder'
    if not m and not raw.get('year'):
        ym0 = re.match('^((?:19|20)\\d{2})[\\s._-]+([A-Za-z\\u4e00-\\u9fff][\\w.]{1,30})[\\s._-]+(.+)$', cleanstem)
        if ym0 and usable_author(ym0.group(2).strip(' -.')):
            raw['year'] = ym0.group(1)
            ev['year'] = 'filename year token'
            raw['authors'] = ym0.group(2).strip(' -.')
            ev['authors'] = 'filename prefix'
            title = re.sub('\\s+', ' ', ym0.group(3)).strip(' -.')
            if title:
                raw['title'] = title
                ev['title'] = 'filename remainder'
    if not m and not raw.get('year'):
        gm = re.match('^([A-Za-z\\u4e00-\\u9fff][A-Za-z\\u4e00-\\u9fff.\\-]{1,29})[\\s._-]*((?:19|20)\\d{2})$', cleanstem)
        if gm and usable_author(gm.group(1).strip(' -.')):
            raw['authors'] = gm.group(1).strip(' -.')
            raw['year'] = gm.group(2)
            ev['authors'] = 'filename prefix'
            ev['year'] = 'filename year token'
    if not raw.get('year'):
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


def _hex_bytes(text):
    s = re.sub('[^0-9A-Fa-f]', '', text or '')
    if len(s) % 2:
        s = '0' + s
    try:
        return bytes.fromhex(s)
    except ValueError:
        return b''


def _parse_pdf_cmap(text):
    cmap = {}
    if not isinstance(text, str):
        return cmap
    for m in re.finditer('beginbfchar(.*?)endbfchar', text, re.S):
        for sm in re.finditer('<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>', m.group(1)):
            src = _hex_bytes(sm.group(1))
            dst = _hex_bytes(sm.group(2))
            if not src:
                continue
            if len(dst) % 2:
                dst = b'\x00' + dst
            cmap[src] = dst.decode('utf-16-be', 'replace')
    for m in re.finditer('beginbfrange(.*?)endbfrange', text, re.S):
        for rm in re.finditer('<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>\\s*(?:<([0-9A-Fa-f]+)>|\\[(.*?)\\])', m.group(1), re.S):
            src_lo = _hex_bytes(rm.group(1))
            src_hi = _hex_bytes(rm.group(2))
            if not src_lo or not src_hi or len(src_lo) != len(src_hi):
                continue
            nbytes = len(src_lo)
            lo = int.from_bytes(src_lo, 'big')
            hi = int.from_bytes(src_hi, 'big')
            if hi < lo or hi - lo > 65535:
                continue
            if rm.group(3) is not None:
                base = _hex_bytes(rm.group(3))
                if not base:
                    continue
                start = int.from_bytes(base, 'big')
                width = len(base) + (len(base) % 2)
                if width < 2:
                    width = 2
                for code in range(lo, hi + 1):
                    try:
                        dst = (start + code - lo).to_bytes(width, 'big')
                        cmap[code.to_bytes(nbytes, 'big')] = dst.decode('utf-16-be', 'replace')
                    except (OverflowError, UnicodeDecodeError):
                        break
            else:
                items = re.findall('<([0-9A-Fa-f]+)>', rm.group(4) or '')
                for idx, code in enumerate(range(lo, hi + 1)):
                    if idx >= len(items):
                        break
                    dst = _hex_bytes(items[idx])
                    if len(dst) % 2:
                        dst = b'\x00' + dst
                    if dst:
                        cmap[code.to_bytes(nbytes, 'big')] = dst.decode('utf-16-be', 'replace')
    return cmap


def _pdf_cmap_groups(streams):
    maps = []
    for chunk in streams:
        if b'beginbfchar' in chunk or b'beginbfrange' in chunk:
            parsed = _parse_pdf_cmap(chunk.decode('latin-1', 'replace'))
            if parsed:
                maps.append(parsed)
    groups = []
    for parsed in maps:
        target = None
        for grp in groups:
            overlap = [k for k in parsed if k in grp]
            if not overlap:
                continue
            same = sum(1 for k in overlap if grp[k] == parsed[k])
            if same * 5 >= len(overlap) * 4:
                target = grp
                break
        if target is None:
            groups.append(dict(parsed))
        else:
            for k, v in parsed.items():
                target.setdefault(k, v)
    return groups


def _pdf_ascii_plausible(buf):
    if not buf:
        return False
    good = sum(1 for b in buf if 32 <= b <= 126 or b in (9, 10, 13))
    return good * 10 >= len(buf) * 9


def _pdf_lookup(buf, cmap):
    for size in (2, 1):
        if len(buf) < size:
            continue
        found = []
        total = 0
        ok = 0
        for i in range(0, len(buf) - (len(buf) % size), size):
            code = buf[i:i + size]
            total += 1
            if code in cmap:
                found.append(cmap[code])
                ok += 1
        if total and (ok == total or (size == 2 and ok * 5 >= total * 3)):
            out = ''.join(found).strip()
            if out:
                return out, ok == total
    return None


def _pdf_decode_bytes(buf, cmaps, literal=True):
    if not buf:
        return ''
    hits = []
    for cmap in (cmaps or ()):
        got = _pdf_lookup(buf, cmap)
        if got is not None:
            hits.append(got)
    exact = [out for out, is_exact in hits if is_exact]
    pool = exact if exact else [out for out, is_exact in hits]
    uniq = []
    for out in pool:
        if out not in uniq:
            uniq.append(out)
    if len(uniq) == 1:
        return uniq[0]
    if uniq:
        return decode_pdf_string(buf) if (literal and _pdf_ascii_plausible(buf)) else ''
    if literal or _pdf_ascii_plausible(buf):
        return decode_pdf_string(buf)
    return ''


def _pdf_strings(chunk, accept_all=False, cmap=None):
    res = []
    i = 0
    n = len(chunk)
    while i < n:
        c = chunk[i]
        if c == 40:
            buf, j = _pdf_read_paren(chunk, i)
            k = j
            while k < n and chunk[k] in b' \t\r\n':
                k += 1
            if accept_all or chunk[k:k+2] == b'Tj' or chunk[k:k+1] in (b"'", b'"'):
                res.append(_pdf_decode_bytes(buf, cmap, literal=True))
            i = j
            continue
        if c == 60 and i + 1 < n and chunk[i + 1] != 60:
            j = chunk.find(b'>', i + 1)
            if j == -1:
                i += 1
                continue
            raw = chunk[i + 1:j]
            if not raw or len(raw) > 6000 or re.search(b'[^0-9A-Fa-f\\s]', raw):
                i = j + 1
                continue
            k = j + 1
            while k < n and chunk[k] in b' \t\r\n':
                k += 1
            if accept_all or chunk[k:k+2] == b'Tj' or chunk[k:k+1] in (b"'", b'"'):
                res.append(_pdf_decode_bytes(bytes.fromhex(re.sub(b'\\s+', b'', raw).decode('ascii')), cmap, literal=False))
            i = k
            continue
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
        if b'BT' in cand or b'Tj' in cand or b'TJ' in cand or b'beginbfchar' in cand or b'beginbfrange' in cand or len(cand) < 4000:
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
    streams = list(_iter_pdf_streams(data))
    cmap = _pdf_cmap_groups(streams)
    scan_parts = [data[:300000]]
    for chunk in streams[:80]:
        if len(chunk) <= 400000:
            scan_parts.append(chunk)
    scan = b'\n'.join(scan_parts)[:2000000]
    for key, field in ((b'Title', 'title'), (b'Author', 'authors'), (b'Subject', 'notes'), (b'Keywords', 'keywords')):
        pat = re.compile(b'/' + key + b'\\s*(?:\\(((?:\\\\.|[^\\\\()])*)\\)|<([0-9A-Fa-f\\s]+)>)')
        m = pat.search(scan)
        if not m:
            continue
        try:
            if m.group(1) is not None:
                val = collapse_ws(decode_pdf_string(m.group(1)))
            else:
                val = collapse_ws(decode_pdf_string(bytes.fromhex(re.sub(b'\\s+', b'', m.group(2)).decode('ascii'))))
        except ValueError:
            val = ''
        if val and not val.startswith('/') and len(val) < 500:
            meta_raw[field] = val
    xm_area = data if len(data) <= 4000000 else (data[:2000000] + data[-2000000:])
    xm = re.search(b'<x:xmpmeta.*?</x:xmpmeta>', xm_area, re.S)
    if xm:
        packet = xm.group(0).decode('utf-8', 'replace')

        def _xmp_items(tag):
            vals = []
            for im in re.finditer('(?is)<' + tag + '[^>]*>(.*?)</' + tag + '>', packet):
                for li in re.findall('(?is)<rdf:li[^>]*>(.*?)</rdf:li>', im.group(1)):
                    txt = collapse_ws(re.sub('<[^>]+>', ' ', li))
                    if txt:
                        vals.append(txt)
            return vals

        xt = _xmp_items('dc:title')
        if xt and 'title' not in meta_raw:
            meta_raw['title'] = xt[0][:300]
        if 'authors' not in meta_raw:
            xa = _xmp_items('dc:creator')
            if xa:
                meta_raw['authors'] = '; '.join(xa)
        if 'keywords' not in meta_raw:
            xk = _xmp_items('dc:subject')
            if xk:
                meta_raw['keywords'] = '; '.join(xk)
        if 'doi' not in meta_raw:
            for tag in ('prism:doi', 'pdfx:doi', 'dc:identifier', 'prism:url'):
                m = re.search('(?is)<' + tag + '[^>]*>(.*?)</' + tag + '>', packet)
                if m:
                    d = norm_doi(re.sub('<[^>]+>', ' ', m.group(1)))
                    if d:
                        meta_raw['doi'] = d
                        break
    info['meta'] = meta_raw
    parts = []
    total = 0
    for chunk in streams:
        chunk = chunk[:TEXT_LIMIT]
        txt = ''
        if b'Tj' in chunk or b"'" in chunk or b'"' in chunk:
            txt = ' '.join(_pdf_strings(chunk, cmap=cmap))
        if b'TJ' in chunk:
            for tm in re.finditer(b'\\[(.*?)\\]\\s*TJ', chunk, re.S):
                txt += ' ' + ' '.join(_pdf_strings(tm.group(1), accept_all=True, cmap=cmap))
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


def _norm_key(value):
    s = str(value or '').replace('\\', '/').strip()
    while s.startswith('./'):
        s = s[2:]
    return s.lower()


ENTRY_STRUCT_KEYS = {
    'path', 'name', 'relpath', 'rel_path', 'file', 'filename', 'file_name', 'relative_path', 'original_path',
    'source', 'location', 'metadata', 'meta', 'text', 'content', 'text_content', 'ocr_text', 'sidecar_text',
    'body', 'render', 'format_hint', 'format', 'permission', 'readable', 'source_path', 'file_path', 'abs_path',
    'absolute_path', 'local_path', 'src_path', 'url_path', 'id', 'data', 'note',
}
META_FIELD_TARGETS = {
    'title', 'authors', 'year', 'journal', 'doi', 'arxiv_id', 'keywords', 'abstract', 'declared_type',
    'declared_version', 'related_doi', 'duplicate_of', 'version_of', 'notes', 'language', 'volume', 'issue',
    'pages', 'publisher', 'institution', 'degree', 'url', 'issn', 'isbn',
}


def _entry_meta(entry):
    out = {}
    for k, v in entry.items():
        lk = collapse_ws(str(k)).lower()
        if lk in ENTRY_STRUCT_KEYS:
            continue
        target = KEY_ALIASES.get(lk, lk)
        target = FIELD_ALIASES.get(target, target)
        if target in META_FIELD_TARGETS:
            out[str(k)] = v
    return out


def _overlay_lookup(mapping, rel):
    if not isinstance(mapping, dict) or not mapping:
        return None
    name = rel.rsplit('/', 1)[-1]
    stem = name.rsplit('.', 1)[0]
    keys = (rel, name, stem)
    for key in keys:
        if key in mapping:
            return mapping[key]
    wanted = {_norm_key(k) for k in keys}
    for k, v in mapping.items():
        if _norm_key(k) in wanted:
            return v
    return None


def _overlay_map(value, base=None, path_keys=('path', 'file', 'name', 'relpath', 'rel_path', 'relative_path', 'filename', 'file_name', 'target', 'source', 'new', 'new_name', 'new_path', 'target_path')):
    mapping = {}
    unkeyed = []
    if base is not None and isinstance(value, str) and value.strip():
        cand = Path(value)
        if not cand.is_absolute():
            cand = Path(base) / cand
        if cand.is_file():
            try:
                value = read_json(cand)
            except LCError:
                value = None
    if isinstance(value, dict):
        for k, v in value.items():
            mapping[str(k)] = v
        return mapping, unkeyed
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                unkeyed.append(item)
                continue
            if not isinstance(item, dict):
                continue
            key = None
            for pk in path_keys:
                if isinstance(item.get(pk), str) and item[pk].strip():
                    key = item[pk].strip()
                    break
            if key is None:
                if isinstance(item.get('files'), list):
                    rest = {k: v for k, v in item.items() if k != 'files'}
                    for f in item['files']:
                        if isinstance(f, str):
                            prev = mapping.get(f)
                            mapping[f] = {**(prev if isinstance(prev, dict) else {}), **rest}
                    continue
                unkeyed.append(item)
                continue
            rest = {k: v for k, v in item.items() if k not in path_keys}
            prev = mapping.get(key)
            if isinstance(prev, dict):
                mapping[key] = {**prev, **rest}
            else:
                mapping[key] = rest
    return mapping, unkeyed


def _split_alias_value(value):
    note_keys = {'alias', 'aliases', 'note', 'notes', 'alias_note', 'renamed_from', 'previous_name', 'old_name', 'former_name', 'old', 'former', 'formerly', 'was', 'previous'}
    notes = []
    meta = {}
    if isinstance(value, str):
        if value.strip():
            notes.append(value.strip())
        return meta, notes
    if isinstance(value, (list, tuple)):
        for v in value:
            m, n = _split_alias_value(v)
            meta.update(m)
            notes.extend(n)
        return meta, notes
    if isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in note_keys:
                _, n = _split_alias_value(v)
                notes.extend(n)
            else:
                meta[str(k)] = v
    return meta, notes


def _alias_target_keys(value):
    out = []
    if isinstance(value, str) and value.strip():
        s = value.replace('\\', '/').strip()
        while s.startswith('./'):
            s = s[2:]
        name = s.rsplit('/', 1)[-1]
        stem = name.rsplit('.', 1)[0]
        for cand in (s, name, stem):
            if cand:
                out.append(_norm_key(cand))
    elif isinstance(value, list):
        for v in value:
            out.extend(_alias_target_keys(v))
    return out


def _restricted_keys(view):
    keys = set()
    deny = (False, 0, 'denied', 'none', 'restricted', 'blocked', 'unreadable', 'no', 'read_denied', 'forbidden', 'inaccessible')
    for key in ('permissions', 'access', 'restricted_files', 'denied_files', 'unreadable_files', 'inaccessible_files', 'blocked_files', 'restrictions', 'permission_denied', 'denied_paths', 'restricted_paths', 'locked_files', 'no_read_files'):
        v = view.get(key)
        if isinstance(v, dict):
            for k, vv in v.items():
                if vv in deny or (isinstance(vv, str) and vv.lower() in deny):
                    keys.add(_norm_key(k))
                elif isinstance(vv, dict) and any(vv.get(f) in deny for f in ('readable', 'read', 'can_read')):
                    keys.add(_norm_key(k))
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, str):
                    keys.add(_norm_key(item))
                elif isinstance(item, dict):
                    path = item.get('path') or item.get('file') or item.get('name')
                    if isinstance(path, str):
                        keys.add(_norm_key(path))
    return keys


def _extract_queries(view, base):
    queries = []
    seen = set()

    def add_item(q):
        if isinstance(q, str):
            if q.strip():
                queries.append(q.strip())
            return
        if isinstance(q, dict):
            text = ''
            qid = q.get('id') or q.get('query_id') or q.get('question_id')
            for tk in ('query', 'question', 'text', 'q', 'prompt', 'ask', 'request'):
                if isinstance(q.get(tk), str) and q[tk].strip():
                    text = q[tk].strip()
                    break
            if not text:
                return
            item = dict(q)
            item['text'] = text
            if qid is not None:
                item['id'] = str(qid)
            queries.append(item)

    for key in ('queries', 'questions', 'searches', 'search_requests', 'asks', 'prompts', 'qa', 'query', 'question', 'search', 'search_questions', 'question_list', 'search_queries', 'questions_and_searches', 'information_needs', 'user_questions'):
        v = view.get(key)
        if isinstance(v, str) and v.strip():
            cand = Path(v)
            if not cand.is_absolute():
                cand = Path(base) / cand
            if cand.is_file():
                try:
                    v = read_json(cand)
                except LCError:
                    v = None
            else:
                add_item(v)
                break
        if isinstance(v, list):
            for q in v:
                add_item(q)
            break
        if isinstance(v, dict):
            if any(k in v for k in ('query', 'question', 'text', 'q', 'prompt')):
                add_item(v)
            else:
                for k in sorted(v.keys(), key=lambda x: str(x)):
                    q = v[k]
                    if isinstance(q, str):
                        add_item({'id': str(k), 'question': q})
                    elif isinstance(q, dict):
                        qq = dict(q)
                        qq.setdefault('id', str(k))
                        add_item(qq)
            break
    if not queries:
        for name in ('questions.json', 'queries.json', 'searches.json', 'search_questions.json'):
            fp = Path(base) / name
            if fp.is_file():
                try:
                    loaded = read_json(fp)
                except LCError:
                    loaded = None
                if isinstance(loaded, (list, dict)):
                    tmp = {'queries': loaded}
                    sub = _extract_queries(tmp, base)
                    queries.extend(sub)
                    break
    return queries


CASE_LIST_KEYS = ('files', 'library', 'items', 'materials', 'entries', 'documents', 'docs', 'records', 'corpus', 'resources', 'papers', 'file_list', 'filelist', 'library_files', 'manuscripts', 'file_entries', 'library_records', 'document_entries', 'document_list')
CASE_DIR_KEYS = ('library_dir', 'input_dir', 'materials_dir', 'root_dir', 'input_path', 'library_path', 'root', 'library_root', 'materials_root', 'corpus_dir', 'corpus_root', 'files_dir', 'documents_dir', 'docs_dir', 'source_dir', 'data_dir', 'base_dir', 'workspace', 'library_dir_path', 'library')
CASE_DIR_SKIP = {'case.json', 'task.md', 'metadata.json', 'aliases.json', 'alias_map.json', 'alias.json', 'duplicate_aliases.json', 'version_notes.json', 'admin_version_notes.json', 'administrative_version_notes.json', 'version_relations.json', 'administrative_notes.json', 'admin_notes.json', 'questions.json', 'queries.json', 'searches.json', 'search_questions.json', 'manifest.json', 'index.json', 'inventory.json', 'library.json', 'output_contract.json'}


def _case_listing(case, base):
    for key in CASE_LIST_KEYS:
        v = case.get(key)
        if isinstance(v, list):
            return v, key
        if isinstance(v, dict):
            for sub in ('files', 'items', 'entries', 'documents', 'docs'):
                if isinstance(v.get(sub), list):
                    return v[sub], key + '.' + sub
                if isinstance(v.get(sub), dict):
                    return ('MAP', v[sub]), key + '.' + sub
            for sub in ('root', 'dir', 'directory', 'path', 'library_dir', 'input_dir'):
                sv = v.get(sub)
                if isinstance(sv, str) and sv.strip():
                    p = Path(sv)
                    if not p.is_absolute():
                        p = base / p
                    if p.is_dir():
                        return 'DIR:' + str(p), key + '.' + sub
            if v and all(isinstance(x, (dict, list, str)) for x in v.values()):
                return ('MAP', v), key
    for key in CASE_DIR_KEYS:
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            p = Path(v)
            if not p.is_absolute():
                p = base / p
            if p.is_dir():
                return 'DIR:' + str(p), key
            if p.is_file():
                if p.suffix.lower() == '.json':
                    try:
                        loaded = read_json(p)
                    except LCError:
                        loaded = None
                    if isinstance(loaded, list):
                        return loaded, key + ':' + p.name
                    if isinstance(loaded, dict) and loaded and all(isinstance(x, dict) for x in loaded.values()):
                        return ('MAP', loaded), key + ':' + p.name
                return 'DIR:' + str(p.parent), key + ':parent_of_' + p.name
            raise LCError('input directory in case.' + key + ' not found: ' + p.name)
    for name in ('library', 'files', 'materials', 'data', 'input', 'documents', 'docs', 'corpus'):
        p = base / name
        if p.is_dir():
            return 'DIR:' + str(p), 'sibling:' + name
    try:
        subs = sorted(x for x in base.iterdir() if x.is_dir() and not x.name.startswith('.'))
        loose = [x for x in base.iterdir() if x.is_file() and x.name not in CASE_DIR_SKIP]
    except OSError:
        subs, loose = [], []
    if len(subs) == 1 and not loose:
        return 'DIR:' + str(subs[0]), 'sibling:' + subs[0].name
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


def _unpack_nested(case):
    view = dict(case)
    for key in ('library', 'input', 'materials', 'corpus', 'collection', 'case_input', 'data'):
        v = case.get(key)
        if isinstance(v, dict) and not isinstance(case.get('files'), list):
            for k, vv in v.items():
                view.setdefault(k, vv)
            break
    return view


TASK_KEYS = ('task', 'task_md', 'task_text', 'workorder', 'work_order', 'instructions', 'instruction', 'brief', 'requirement', 'requirements', 'case_brief', 'workorder_text', 'work_order_text', 'task_description', 'work_order_md', 'workorder_md', 'operator_instructions')
TASK_FILES = ('task.md', 'task.txt', 'workorder.md', 'instructions.md')
KNOWN_TEMPLATE_TOKENS = {'first_author', 'author', 'year', 'title', 'short_title', 'doi', 'arxiv', 'journal', 'kind', 'topic', 'id'}
TEMPLATE_RE = re.compile('(?:\\{[A-Za-z_][A-Za-z0-9_]*\\}[A-Za-z0-9._/-]*){2,}')
QUESTION_SECTION_RE = re.compile('(?im)^\\s{0,3}(?:#{1,6}\\s*)?(?:questions?|queries|searches|search\\s+questions|retrieval\\s+questions|检索问题|问题清单|待回答的问题|待回答问题|问题|查询问题)\\s*[:：]?\\s*$')
REL_DUP_RE = re.compile('(?i)(duplicate|duplicated|copy\\s+of|same\\s+file|same\\s+as|identical|重复|副本|同一文件|同一篇|相同文件|复制)')
REL_VER_RE = re.compile('(?i)(version|preprint|supersed|replace|earlier|older|newer|latest|revis|updated|更新|取代|替代|旧版|新版|旧版本|新版本|预印本|正式版|修订|版本)')
REL_NEG_RE = re.compile('(?i)(not\\s+(?:a\\s+|an\\s+|the\\s+)?(?:[a-z]+\\s+)?(?:version|duplicate|copy|same|related|relation)|no\\s+(?:version|duplicate|relation|relationship)|unrelated|independent\\s+(?:paper|work|study|article|file|document|record)|different\\s+(?:paper|work|study|article)|不同(?:的)?(?:论文|文献|文件)|无关|并非|没有关系|无关联|不是同一|不是(?:旧|新|一个)?(?:版本|副本|重复))')


def _read_task_text(view, base):
    for k in TASK_KEYS:
        v = view.get(k)
        if isinstance(v, str) and v.strip():
            return v[:50000], 'case.' + k
    for name in TASK_FILES:
        p = Path(base) / name
        if p.is_file():
            try:
                return p.read_text('utf-8-sig', errors='replace')[:50000], name
            except OSError:
                continue
    return '', None


def extract_task_hints(task_text):
    hints = {'name_template': None, 'dir_template': None, 'questions': []}
    if not isinstance(task_text, str) or not task_text.strip():
        return hints
    dir_tokens = {'kind', 'topic', 'year', 'first_author', 'author', 'journal', 'id'}
    for m in TEMPLATE_RE.finditer(task_text):
        raw = m.group(0).rstrip('._/-')
        tokens = [t for t in re.findall('[A-Za-z_][A-Za-z0-9_]*', raw) if '{' + t + '}' in raw]
        if len(tokens) < 2 or not set(tokens) <= KNOWN_TEMPLATE_TOKENS:
            continue
        if '/' in raw and set(tokens) <= dir_tokens and hints['dir_template'] is None:
            hints['dir_template'] = raw
        elif '/' not in raw and hints['name_template'] is None:
            hints['name_template'] = raw
    lines = task_text.split('\n')
    i = 0
    while i < len(lines):
        if QUESTION_SECTION_RE.match(lines[i]):
            i += 1
            while i < len(lines):
                ln = lines[i]
                if re.match('^\\s{0,3}#{1,6}\\s', ln):
                    break
                m = re.match('^\\s*(?:[-*+]|\\d+[.)]|\\(\\d+\\)|\\[\\d+\\]|Q\\d+[:：]|问题\\s*\\d+[:：])\\s*(.+)$', ln)
                if m:
                    q = re.sub('[*_`]', '', m.group(1)).strip()
                    if 2 <= len(q) <= 300 and q not in hints['questions'] and len(hints['questions']) < 20:
                        hints['questions'].append(q)
                i += 1
            continue
        i += 1
    return hints


def _apply_note_relations(entries, note_texts):
    def mentions(text):
        low = text.lower()
        flat = norm_title(text)
        found = []
        for e in entries:
            if e.get('error') == 'unsafe_or_empty_path':
                continue
            rel = e['rel']
            name = rel.rsplit('/', 1)[-1]
            stem = name.rsplit('.', 1)[0]
            hit = None
            for cand in (name.lower(), stem.lower(), rel.lower()):
                if len(cand) >= 3 and cand in low:
                    hit = (low.find(cand), -len(cand))
                    break
            if hit is None and len(flat) >= 12:
                meta_e = e.get('metadata') if isinstance(e.get('metadata'), dict) else {}
                title = norm_title(meta_e.get('title') or '')
                if len(title) >= 12 and title in flat:
                    hit = (500000 + flat.find(title), -len(title))
            if hit is not None:
                found.append((hit[0], hit[1], e['rel'], e))
        found.sort(key=lambda x: (x[0], x[1], x[2]))
        out = []
        seen = set()
        for _, _, rel, e in found:
            if rel not in seen:
                seen.add(rel)
                out.append(e)
        return out
    added = []
    for text, owner in note_texts:
        if not isinstance(text, str) or not text.strip():
            continue
        if REL_NEG_RE.search(text):
            continue
        found = mentions(text)
        if len(found) < 2:
            continue
        src = owner if (owner is not None and any(e is owner for e in found)) else found[0]
        others = [e for e in found if e is not src]
        is_dup = bool(REL_DUP_RE.search(text))
        is_ver = bool(REL_VER_RE.search(text))
        field = 'duplicate_of' if (is_dup and not is_ver) else ('version_of' if (is_ver or is_dup) else None)
        if not field:
            continue
        note = 'version_note: ' + collapse_ws(text)[:160]
        if note not in src.setdefault('notes', []):
            src['notes'].append(note)
        for other in others:
            meta = src.setdefault('metadata', {})
            if not meta.get(field) and other['rel'] != src['rel']:
                meta[field] = other['rel']
                rel_note = 'note_relation: ' + field + ' -> ' + other['rel']
                if rel_note not in src['notes']:
                    src['notes'].append(rel_note)
                added.append({'source': src['rel'], 'field': field, 'target': other['rel']})
                break
    return added


def collect_case(case_path, sidecar_dir=None):
    cp = Path(case_path)
    case = read_json(cp)
    if isinstance(case, list) and case and all(isinstance(x, (str, dict)) for x in case):
        case = {'files': case}
    if not isinstance(case, dict):
        raise LCError('case.json must contain a JSON object')
    base = cp.parent
    view = _unpack_nested(case)
    case_id = None
    for key in ('case_id', 'id', 'caseId', 'caseID', 'task_id'):
        if view.get(key) is not None:
            case_id = view[key]
            break
    notes = []
    if case_id is None:
        case_id = cp.stem
        notes.append('case_id missing from input; used file stem')
    case_id = str(case_id)
    meta_overlay, meta_unkeyed = _overlay_map(view.get('metadata') if view.get('metadata') is not None else view.get('metadata_overrides'), base)
    if not meta_overlay:
        for k in ('metadata_overrides', 'meta', 'file_metadata', 'metadata_table', 'metadata_catalog', 'catalog', 'catalog_metadata', 'extra_metadata', 'metadata_map', 'meta_table', 'metadata_records', 'bibliographic_metadata'):
            if view.get(k) is not None:
                meta_overlay, mu = _overlay_map(view.get(k), base)
                meta_unkeyed.extend(mu)
                if meta_overlay:
                    break
    aliases, alias_unkeyed = _overlay_map(view.get('aliases'))
    if not aliases:
        for k in ('alias_map', 'duplicate_aliases', 'alias', 'name_aliases', 'file_aliases', 'aliases_map', 'old_names'):
            if view.get(k) is not None:
                aliases, au = _overlay_map(view.get(k))
                alias_unkeyed.extend(au)
                if aliases:
                    break
    version_notes, vn_unkeyed = _overlay_map(view.get('version_notes'))
    if not version_notes:
        for k in ('admin_version_notes', 'version_relations', 'version_history', 'administrative_version_notes', 'admin_version_relations', 'version_admin_notes'):
            if view.get(k) is not None:
                version_notes, vu = _overlay_map(view.get(k))
                vn_unkeyed.extend(vu)
                if version_notes:
                    break
    admin_notes, an_unkeyed = _overlay_map(view.get('administrative_notes') if view.get('administrative_notes') is not None else view.get('admin_notes'))
    if not admin_notes:
        for k in ('admin_notes', 'administrative_notes', 'admin_memos', 'administrative_memos'):
            if view.get(k) is not None:
                admin_notes, au2 = _overlay_map(view.get(k))
                an_unkeyed.extend(au2)
                if admin_notes:
                    break
    sidecars, _ = _overlay_map(view.get('sidecars'))
    if not sidecars:
        for k in ('sidecar_texts', 'text_sidecars'):
            if view.get(k) is not None:
                sidecars, _ = _overlay_map(view.get(k))
                if sidecars:
                    break
    if sidecar_dir is None:
        sd_cands = []
        for k in ('sidecar_dir', 'text_dir'):
            if isinstance(view.get(k), str) and view[k].strip():
                sd_cands.append(view[k])
        if isinstance(view.get('sidecars'), str) and view['sidecars'].strip():
            sd_cands.append(view['sidecars'])
        for c in sd_cands:
            sd_p = Path(c)
            if not sd_p.is_absolute():
                sd_p = Path(base) / sd_p
            if sd_p.is_dir():
                sidecar_dir = str(sd_p)
                break
    restricted = _restricted_keys(view)
    contract = view.get('output_contract')
    if contract is None:
        contract = view.get('contract')
    if contract is None:
        contract = view.get('output_schema')
    listing, how = _case_listing(view, base)
    root_overlays = {'metadata': {}, 'aliases': {}, 'version_notes': {}, 'admin_notes': {}}
    if isinstance(listing, str) and listing.startswith('DIR:'):
        root = Path(listing[4:])
        for fname, bucket in (('metadata.json', 'metadata'), ('aliases.json', 'aliases'), ('alias_map.json', 'aliases'), ('alias.json', 'aliases'), ('version_notes.json', 'version_notes'), ('admin_version_notes.json', 'version_notes'), ('administrative_version_notes.json', 'version_notes'), ('admin_notes.json', 'admin_notes'), ('administrative_notes.json', 'admin_notes')):
            fp = root / fname
            if fp.is_file():
                try:
                    loaded = read_json(fp)
                except LCError:
                    loaded = None
                if isinstance(loaded, (dict, list)):
                    m, _ = _overlay_map(loaded)
                    for k, v in m.items():
                        root_overlays[bucket].setdefault(k, v)
        for bucket, mp in (('metadata', meta_overlay), ('aliases', aliases), ('version_notes', version_notes), ('admin_notes', admin_notes)):
            for k, v in root_overlays[bucket].items():
                mp.setdefault(k, v)
    entries = []
    if isinstance(listing, str) and listing.startswith('DIR:'):
        root = Path(listing[4:])
        for p in sorted(root.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            if any(part.startswith('.') for part in rel.split('/')):
                continue
            if rel in CASE_DIR_SKIP or (root / rel).name in CASE_DIR_SKIP and rel.count('/') == 0:
                continue
            err = None
            source_path = str(p)
            if p.is_symlink():
                err = 'symlink_not_followed'
                source_path = None
            else:
                try:
                    with open(p, 'rb') as fh:
                        fh.read(1)
                except OSError:
                    err = 'permission_denied'
                    source_path = None
            entries.append({'rel': rel, 'source_path': source_path, 'data': None, 'metadata': {}, 'notes': [], 'error': err, 'sidecar_text': None})
    else:
        if isinstance(listing, tuple) and listing and listing[0] == 'MAP':
            raw_map = listing[1]
            conv = []
            for k in sorted(raw_map.keys(), key=lambda x: str(x)):
                v = raw_map[k]
                if isinstance(v, dict):
                    e = dict(v)
                    e.setdefault('path', str(k))
                    conv.append(e)
                elif isinstance(v, str):
                    rel_key = safe_relpath(k)
                    if rel_key and (base / rel_key).is_file():
                        conv.append(str(k))
                    elif rel_key:
                        conv.append({'path': str(k), 'text': v})
                    else:
                        conv.append(str(k))
                else:
                    conv.append(str(k))
            listing = conv
        if not isinstance(listing, list):
            raise LCError('case.' + str(how) + ' must be a list of file entries')
        for i, e in enumerate(listing):
            meta = {}
            err = None
            data = None
            render = None
            text = None
            rel_raw = ''
            inline_readable = None
            if isinstance(e, str):
                rel_raw = e
            elif isinstance(e, dict):
                for pk in ('path', 'name', 'relpath', 'rel_path', 'file', 'filename', 'file_name', 'relative_path', 'original_path', 'source', 'location'):
                    if isinstance(e.get(pk), str) and e[pk].strip():
                        rel_raw = e[pk]
                        break
                if isinstance(e.get('metadata'), dict):
                    meta = dict(e['metadata'])
                elif isinstance(e.get('meta'), dict):
                    meta = dict(e['meta'])
                for k in ('metadata', 'meta'):
                    if isinstance(e.get(k), dict):
                        meta = {**meta, **e[k]}
                top_meta = _entry_meta(e)
                if top_meta:
                    meta = {**top_meta, **meta}
                if e.get('readable') is False or str(e.get('permission', '')).lower() in ('denied', 'none', 'read_denied', 'restricted', 'blocked', 'unreadable'):
                    err = 'permission_denied'
                if isinstance(e.get('permission'), bool):
                    inline_readable = e['permission']
                render = e.get('render') or e.get('format_hint') or e.get('format')
                for tk in ('text', 'content', 'text_content', 'ocr_text', 'sidecar_text', 'body'):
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
                    for sk in ('source_path', 'file_path', 'abs_path', 'absolute_path', 'local_path', 'src_path', 'url_path'):
                        cand = e.get(sk)
                        if isinstance(cand, str) and cand.strip() and Path(cand).is_file():
                            p = Path(cand)
                            break
                if not p.is_file():
                    err = 'missing_file'
                elif p.is_symlink():
                    err = 'symlink_not_followed'
                else:
                    try:
                        with open(p, 'rb') as fh:
                            fh.read(1)
                        source_path = str(p)
                    except OSError:
                        err = 'permission_denied'
            entries.append({'rel': rel, 'source_path': source_path, 'data': data, 'metadata': meta, 'notes': [], 'error': err, 'sidecar_text': None})
    rels = {e['rel'] for e in entries}
    rev_alias = {}
    for k, v in aliases.items():
        nk = _norm_key(k)
        if nk in {_norm_key(r) for r in rels}:
            continue
        for target in _alias_target_keys(v):
            rev_alias.setdefault(target, []).append(str(k))
    for e in entries:
        rel = e['rel']
        if e.get('error') == 'unsafe_or_empty_path':
            continue
        meta = dict(e.get('metadata') or {})
        notes_e = list(e.get('notes') or [])
        alias_names = []
        alias_val = _overlay_lookup(aliases, rel)
        if alias_val is not None:
            am, an = _split_alias_value(alias_val)
            if am:
                from_meta = {}
                meta = {**from_meta, **am, **meta}
            notes_e.extend('alias: ' + x for x in an)
            for ax in an:
                if ax not in alias_names:
                    alias_names.append(ax)
        name = rel.rsplit('/', 1)[-1]
        stem = name.rsplit('.', 1)[0]
        for cand in (rel, name, stem):
            for ak in rev_alias.get(_norm_key(cand), []):
                note = 'alias: ' + ak
                if note not in notes_e:
                    notes_e.append(note)
                if ak not in alias_names:
                    alias_names.append(ak)
        ov = _overlay_lookup(meta_overlay, rel)
        if ov is None:
            ov = _overlay_lookup(root_overlays['metadata'], rel)
        if isinstance(ov, dict):
            meta = {**ov, **meta}
        elif isinstance(ov, str) and ov.strip():
            notes_e.append('metadata_note: ' + ov.strip())
        vn = _overlay_lookup(version_notes, rel)
        if vn is None:
            vn = _overlay_lookup(root_overlays['version_notes'], rel)
        if isinstance(vn, str) and vn.strip():
            notes_e.append('version_note: ' + vn.strip())
        elif isinstance(vn, dict):
            for k in ('note', 'notes', 'text', 'comment'):
                vv = vn.get(k)
                if isinstance(vv, str) and vv.strip():
                    notes_e.append('version_note: ' + vv.strip())
                elif isinstance(vv, list):
                    for x in vv:
                        if isinstance(x, str) and x.strip():
                            notes_e.append('version_note: ' + x.strip())
            rest = {k: v for k, v in vn.items() if k not in ('note', 'notes', 'text', 'comment')}
            if rest:
                meta = {**rest, **meta}
        elif isinstance(vn, list):
            for vv in vn:
                if isinstance(vv, str) and vv.strip():
                    notes_e.append('version_note: ' + vv.strip())
                elif isinstance(vv, dict):
                    for k in ('note', 'notes', 'text', 'comment'):
                        nx = vv.get(k)
                        if isinstance(nx, str) and nx.strip():
                            notes_e.append('version_note: ' + nx.strip())
                        elif isinstance(nx, list):
                            for x in nx:
                                if isinstance(x, str) and x.strip():
                                    notes_e.append('version_note: ' + x.strip())
                    rest = {k: v for k, v in vv.items() if k not in ('note', 'notes', 'text', 'comment')}
                    if rest:
                        meta = {**rest, **meta}
        an = _overlay_lookup(admin_notes, rel)
        if an is None:
            an = _overlay_lookup(root_overlays['admin_notes'], rel)
        if isinstance(an, str) and an.strip():
            notes_e.append('admin_note: ' + an.strip())
        elif isinstance(an, dict):
            for k in ('note', 'notes', 'text', 'comment'):
                if isinstance(an.get(k), str) and an[k].strip():
                    notes_e.append('admin_note: ' + an[k].strip())
            rest = {k: v for k, v in an.items() if k not in ('note', 'notes', 'text', 'comment')}
            if rest:
                meta = {**rest, **meta}
        elif isinstance(an, list):
            for vv in an:
                if isinstance(vv, str) and vv.strip():
                    notes_e.append('admin_note: ' + vv.strip())
        sc = _overlay_lookup(sidecars, rel)
        sidecar_text = None
        if isinstance(sc, str) and sc.strip():
            sp = Path(sc)
            if not sp.is_absolute():
                sp = base / sp
            if sp.is_file():
                try:
                    sidecar_text = sp.read_text('utf-8-sig')
                except (OSError, UnicodeDecodeError):
                    sidecar_text = None
            else:
                sidecar_text = sc
        if sidecar_text is None:
            sidecar_text = _sidecar_text(base, sidecar_dir, rel)
        if e.get('error') is None and (_norm_key(rel) in restricted or _norm_key(name) in restricted):
            e['error'] = 'permission_denied'
            e['source_path'] = None
        if e.get('error') == 'permission_denied':
            e['source_path'] = None
            e['data'] = None
        e['metadata'] = meta
        e['notes'] = notes_e
        e['aliases'] = alias_names
        e['sidecar_text'] = sidecar_text
    for txt in meta_unkeyed + alias_unkeyed + vn_unkeyed + an_unkeyed:
        if isinstance(txt, str) and txt.strip():
            notes.append('case_note: ' + collapse_ws(txt)[:200])
        elif isinstance(txt, dict):
            for k in ('note', 'notes', 'text', 'content', 'message'):
                if isinstance(txt.get(k), str) and txt[k].strip():
                    notes.append('case_note: ' + collapse_ws(txt[k])[:200])
                    break
    queries = _extract_queries(view, base)
    task_text, task_source = _read_task_text(view, base)
    wo = view.get('workorder')
    if not isinstance(wo, dict):
        wo = view.get('work_order')
    if isinstance(wo, dict):
        for wk in ('text', 'instructions', 'brief', 'description', 'content'):
            if isinstance(wo.get(wk), str) and wo[wk].strip() and not task_text:
                task_text = wo[wk][:50000]
                task_source = 'case.workorder.' + wk
                break
        wq = wo.get('questions') or wo.get('queries') or wo.get('searches')
        if isinstance(wq, list):
            for q in wq:
                if isinstance(q, str) and q.strip():
                    queries.append(q.strip())
                elif isinstance(q, dict):
                    qq = dict(q)
                    qt = qq.get('question') or qq.get('query') or qq.get('text')
                    if isinstance(qt, str) and qt.strip():
                        qq['text'] = qt.strip()
                        queries.append(qq)
        elif isinstance(wq, dict):
            for qk in sorted(wq.keys(), key=lambda x: str(x)):
                qv = wq[qk]
                if isinstance(qv, str) and qv.strip():
                    queries.append({'id': str(qk), 'text': qv.strip()})
                elif isinstance(qv, dict):
                    qq = dict(qv)
                    qt = qq.get('question') or qq.get('query') or qq.get('text')
                    if isinstance(qt, str) and qt.strip():
                        qq['text'] = qt.strip()
                        qq.setdefault('id', str(qk))
                        queries.append(qq)
    task_hints = extract_task_hints(task_text)
    wo_view = wo if isinstance(wo, dict) else {}
    for tk in ('name_template', 'naming_template', 'file_name_template', 'filename_template', 'rename_template'):
        for src in (view, wo_view):
            if isinstance(src.get(tk), str) and src[tk].strip() and not task_hints.get('name_template'):
                task_hints['name_template'] = src[tk].strip()
    for tk in ('dir_template', 'directory_template', 'folder_template', 'directory_naming'):
        for src in (view, wo_view):
            if isinstance(src.get(tk), str) and src[tk].strip() and not task_hints.get('dir_template'):
                task_hints['dir_template'] = src[tk].strip()
    for key in ('name_template', 'dir_template'):
        tpl = task_hints.get(key)
        if tpl:
            toks = re.findall('\\{([A-Za-z_][A-Za-z0-9_]*)\\}', tpl)
            if not toks or not set(toks) <= KNOWN_TEMPLATE_TOKENS:
                task_hints[key] = None
    if task_hints['questions']:
        seen_q = set()
        for q in queries:
            if isinstance(q, str):
                qt = q
            elif isinstance(q, dict):
                qt = q.get('text') or q.get('question') or q.get('query') or ''
            else:
                qt = ''
            seen_q.add(collapse_ws(str(qt)).lower())
        for qt in task_hints['questions']:
            key = collapse_ws(qt).lower()
            if key not in seen_q:
                queries.append(qt)
                seen_q.add(key)
        notes.append('questions extracted from task text: ' + str(len(task_hints['questions'])))
    rel_notes = []
    for item in vn_unkeyed + an_unkeyed:
        if isinstance(item, str) and item.strip():
            rel_notes.append((item.strip(), None))
        elif isinstance(item, dict):
            for kk in ('note', 'notes', 'text', 'comment'):
                vv = item.get(kk)
                if isinstance(vv, str) and vv.strip():
                    rel_notes.append((vv.strip(), None))
                elif isinstance(vv, list):
                    rel_notes.extend((x.strip(), None) for x in vv if isinstance(x, str) and x.strip())
    for mapping in (version_notes, admin_notes, root_overlays['version_notes'], root_overlays['admin_notes'], aliases):
        if not isinstance(mapping, dict):
            continue
        for k, v in mapping.items():
            nk = _norm_key(k)
            owner = None
            for e in entries:
                nm = e['rel'].rsplit('/', 1)[-1]
                if nk in {_norm_key(e['rel']), _norm_key(nm), _norm_key(nm.rsplit('.', 1)[0])}:
                    owner = e
                    break
            texts = []
            if isinstance(v, str) and v.strip():
                texts.append(v.strip())
            elif isinstance(v, list):
                texts.extend(x.strip() for x in v if isinstance(x, str) and x.strip())
            elif isinstance(v, dict):
                for kk in ('note', 'notes', 'alias', 'aliases', 'alias_note', 'text', 'comment', 'old', 'previous_name', 'renamed_from'):
                    vv = v.get(kk)
                    if isinstance(vv, str) and vv.strip():
                        texts.append(vv.strip())
                    elif isinstance(vv, list):
                        texts.extend(x.strip() for x in vv if isinstance(x, str) and x.strip())
            for t in texts:
                rel_notes.append((t, owner))
    rel_added = _apply_note_relations(entries, rel_notes)
    if rel_added:
        notes.append('version relations derived from free-text notes: ' + str(len(rel_added)))
    entries.sort(key=lambda x: (x['rel'], str(x.get('error') or '')))
    if not entries:
        notes.append('no input files found; result will be partial')
    return {'case_id': case_id, 'case': case, 'view': view, 'base_dir': str(base), 'entries': entries, 'notes': notes, 'how': how, 'queries': queries, 'contract': contract, 'task_text': task_text, 'task_source': task_source, 'task_hints': task_hints}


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
