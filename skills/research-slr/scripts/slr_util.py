'''Shared helpers for the SLR skill (Python 3.10+, stdlib only, deterministic).'''
import hashlib
import json
import re
import unicodedata
from pathlib import Path


class SlrError(Exception):
    pass


def read_json(path):
    p = Path(path)
    try:
        return json.loads(p.read_text(encoding='utf-8-sig'))
    except FileNotFoundError as exc:
        raise SlrError('file not found: ' + str(p)) from exc
    except json.JSONDecodeError as exc:
        raise SlrError('invalid JSON in ' + str(p) + ' at line ' + str(exc.lineno) + ' col ' + str(exc.colno)) from exc


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def sha16(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]


def clean_text(value, keep_newlines=True):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return '; '.join(x for x in (clean_text(i, False) for i in value) if x)
    if isinstance(value, dict):
        for k in ('text', 'value', 'content', 'name', 'title', 'label'):
            if k in value:
                return clean_text(value[k], keep_newlines)
        return ''
    s = str(value).replace('\r\n', '\n').replace('\r', '\n').replace('\u00a0', ' ')
    s = '\n'.join(re.sub(r'[ \t]+', ' ', line).rstrip() for line in s.split('\n'))
    s = re.sub(r'\n{3,}', '\n\n', s)
    if keep_newlines:
        return s.strip()
    return ' '.join(s.split())


def norm_title(s):
    s = unicodedata.normalize('NFKD', clean_text(s, False))
    s = ''.join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r'[^0-9a-z\u4e00-\u9fff]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def norm_doi(s):
    s = clean_text(s, False).lower()
    s = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)', '', s)
    return s.strip().rstrip('.')


_DOI_RE = re.compile(r'^10\.\d{4,9}/\S+$')


def valid_doi(s):
    d = norm_doi(s)
    return d if _DOI_RE.match(d) else ''


def parse_year(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if 1800 <= v <= 2100 else None
    m = re.search(r'(?<!\d)(1[89]\d{2}|2[01]\d{2})(?!\d)', clean_text(v, False))
    return int(m.group(1)) if m else None


_LANG = {
    'en': 'en', 'eng': 'en', 'english': 'en', '英文': 'en', '英语': 'en',
    'zh': 'zh', 'zho': 'zh', 'chi': 'zh', 'chinese': 'zh', '中文': 'zh', '汉语': 'zh',
    'de': 'de', 'german': 'de', '德语': 'de',
    'fr': 'fr', 'french': 'fr', '法语': 'fr',
    'es': 'es', 'spanish': 'es', '西班牙语': 'es',
    'ja': 'ja', 'japanese': 'ja', '日语': 'ja',
    'ru': 'ru', 'russian': 'ru', '俄语': 'ru',
    'pt': 'pt', 'portuguese': 'pt', '葡萄牙语': 'pt',
}


def norm_lang(v):
    s = clean_text(v, False).lower().strip()
    if not s:
        return ''
    if s in _LANG:
        return _LANG[s]
    for k, val in _LANG.items():
        if len(k) >= 4 and k in s:
            return val
    return s[:8]


_TYPE = {
    'rct': 'rct', 'randomized controlled trial': 'rct', 'randomised controlled trial': 'rct',
    'randomized trial': 'rct', 'randomised trial': 'rct', '随机对照试验': 'rct', '随机试验': 'rct',
    'cohort': 'cohort', 'cohort study': 'cohort', '队列研究': 'cohort',
    'case-control': 'case_control', 'case control': 'case_control', '病例对照': 'case_control',
    'cross-sectional': 'cross_sectional', 'cross sectional': 'cross_sectional', '横断面': 'cross_sectional',
    'systematic review': 'systematic_review', '系统综述': 'systematic_review',
    'meta-analysis': 'meta_analysis', 'meta analysis': 'meta_analysis', '元分析': 'meta_analysis',
    'review': 'review', '综述': 'review',
    'survey': 'survey', '问卷': 'survey', '问卷调查': 'survey',
    'experiment': 'experiment', 'experimental': 'experiment', '实验': 'experiment',
    'trial': 'trial', '试验': 'trial',
    'protocol': 'protocol', 'study protocol': 'protocol', '研究方案': 'protocol',
    'editorial': 'editorial', 'comment': 'comment', 'letter': 'letter',
    'preprint': 'preprint', '预印本': 'preprint', 'thesis': 'thesis', '学位论文': 'thesis',
    'conference paper': 'conference_paper', 'journal article': 'journal_article', 'article': 'article',
    'original article': 'article', 'research article': 'article', '论文': 'article', '期刊论文': 'article',
    'observational': 'observational', 'observational study': 'observational', '观察性研究': 'observational',
}


def norm_type(v):
    s = clean_text(v, False).lower().strip()
    if not s:
        return ''
    if s in _TYPE:
        return _TYPE[s]
    for k in sorted(_TYPE, key=len, reverse=True):
        if k in s:
            return _TYPE[k]
    return s


def type_matches(rec_type, allowed):
    rt = norm_type(rec_type)
    allowed_norm = [norm_type(a) for a in (allowed or []) if clean_text(a)]
    if not rt or not allowed_norm:
        return None
    if rt in allowed_norm:
        return True
    for a in allowed_norm:
        if a and (a in rt or rt in a):
            return True
    return False


_SENT_END = re.compile(r'[。！？!?]+|[.](?=\s|$)')


def sentences(text):
    text = text or ''
    out = []
    start = 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        raw = text[start:end]
        seg = raw.strip()
        if seg:
            s0 = start + (len(raw) - len(raw.lstrip()))
            out.append({'text': seg, 'start': s0, 'end': s0 + len(seg)})
        start = end
    raw = text[start:]
    seg = raw.strip()
    if seg:
        s0 = start + (len(raw) - len(raw.lstrip()))
        out.append({'text': seg, 'start': s0, 'end': s0 + len(seg)})
    return out


def make_locator(field, index, start, end, text=''):
    base = field + '#s' + str(index + 1)
    if field == 'fulltext' and text:
        base += ':L' + str(text.count('\n', 0, start) + 1)
    return base + '[' + str(start) + ':' + str(end) + ']'


def has_cjk(text):
    s = text or ''
    if not s:
        return False
    cjk = sum(1 for ch in s if '\u4e00' <= ch <= '\u9fff')
    return cjk >= 2 and cjk * 5 >= max(1, len(s.replace(' ', '')))


def first_author(authors):
    a = clean_text(authors, False)
    if not a:
        return ''
    parts = re.split(r'[;,]| and ', a)
    return clean_text(parts[0], False)
