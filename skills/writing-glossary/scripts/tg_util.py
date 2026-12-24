"""Shared helpers for writing-glossary: JSON IO, normalization, bilingual gloss patterns and cue lookup."""
from __future__ import annotations
import json
import re
import unicodedata
from pathlib import Path

SKILL_NAME = 'writing-glossary'
SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_VERSION = '1.0.0'


class GlossaryError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def err_text(exc):
    if isinstance(exc, GlossaryError):
        return 'error[%s]: %s' % (exc.code, exc.message)
    return 'error[internal]: %s: %s' % (type(exc).__name__, exc)


def read_json(path, label='json'):
    p = Path(path)
    if not p.is_file():
        raise GlossaryError(label + '_missing', 'file not found: ' + p.name)
    try:
        raw = p.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as e:
        raise GlossaryError(label + '_encoding', 'not valid UTF-8: %s (%s)' % (p.name, e.reason))
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise GlossaryError(label + '_json', 'cannot parse %s line %d col %d: %s' % (p.name, e.lineno, e.colno, e.msg))


def write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8', newline='\n')


def norm_ws(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def norm_quote(s):
    s = unicodedata.normalize('NFKC', s or '')
    for a, b in (('“', '"'), ('”', '"'), ('‘', "'"), ('’', "'"), ('–', '-'), ('—', '-'), ('−', '-'), ('‐', '-')):
        s = s.replace(a, b)
    return norm_ws(s)


HAN = chr(0x4e00) + '-' + chr(0x9fff)


def has_han(s):
    return bool(re.search('[' + HAN + ']', s or ''))


def norm_en(s):
    s = unicodedata.normalize('NFKC', s or '').lower()
    for a in ('–', '—', '−', '‐'):
        s = s.replace(a, '-')
    s = re.sub(r'[\s\-_]+', ' ', s).strip(' .,;:()[]')
    out = []
    for w in s.split(' '):
        if len(w) > 4 and w.endswith('ies'):
            w = w[:-3] + 'y'
        elif len(w) > 4 and w.endswith(('ses', 'xes', 'zes', 'ches', 'shes')):
            w = w[:-2]
        elif len(w) > 3 and w.endswith('s') and not w.endswith(('ss', 'is', 'us')):
            w = w[:-1]
        out.append(w)
    return ' '.join(out)


def norm_zh(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub('[\\s\u3000]+', '', s)
    return s.strip('()·-')


def word_regex(term):
    t = (term or '').strip()
    if not t:
        return None
    if has_han(t):
        return re.compile(re.escape(t))
    parts = [re.escape(x) for x in re.split(r'\s+', t) if x]
    if not parts:
        return None
    body = r'[\s\-]+'.join(parts)
    return re.compile(r'(?<![A-Za-z])' + body + r'(?![A-Za-z])', re.I)


ZH_BREAK = set('的了和与及为是指称将把对在即或而并等由从到以之于其该本此这那有中上里采用')


def trim_zh(buf):
    z = re.sub('[^' + HAN + ']', '', buf or '')
    if len(z) > 8:
        z = z[-8:]
    cut = -1
    for i, ch in enumerate(z[:-1]):
        if ch in ZH_BREAK:
            cut = i
    if cut >= 0 and len(z) - cut - 1 >= 2:
        z = z[cut + 1:]
    return z


STOP_EN = {'the', 'a', 'an', 'this', 'that', 'these', 'those', 'of', 'and', 'or', 'for', 'with', 'in', 'on',
           'by', 'to', 'from', 'as', 'is', 'are', 'was', 'were', 'be', 'study', 'studies', 'paper', 'review',
           'figure', 'fig', 'table', 'section', 'note', 'notes', 'abstract', 'method', 'methods', 'result',
           'results', 'we', 'our', 'it', 'its', 'here', 'there'}
UNIT_LIKE = {'mah', 'cm', 'ev', 'mev', 'kev', 'nm', 'um', 'mm', 'c', 'k', 'v', 'mv', 'ma', 'hz', 'khz', 's',
             'g', 'mg', 'ml', 'mol', 'w', 'kw', 'vs', 'e.g', 'i.e', 'et al'}


def clean_en(raw):
    s = norm_ws(raw).strip(' ,;:.-')
    if not s:
        return ''
    low = s.lower()
    if low in UNIT_LIKE or low in STOP_EN:
        return ''
    if any(ch.isdigit() for ch in s):
        return ''
    words = low.split(' ')
    if len(words) > 6:
        return ''
    if not any(len(w) >= 3 and w.replace('-', '').replace('–', '').replace('—', '').isalpha() for w in words):
        return ''
    if words[0] in STOP_EN or words[-1] in STOP_EN:
        return ''
    if len(words) == 1 and words[0].isupper():
        return ''
    return s


GLOSS_ZH_EN = re.compile(
    r"([" + HAN + r"][" + HAN + r"A-Za-z0-9'–—\-]{0,9})\s*[（(]\s*([A-Za-z][A-Za-z0-9'–—\- ]{1,58}?)\s*"
    r"(?:[，,;；]\s*([A-Za-z][A-Za-z0-9\-]{1,10}))?\s*[）)]")
GLOSS_EN_ZH = re.compile(
    r"([A-Za-z][A-Za-z0-9'–—\- ]{1,58}?)\s*[（(]\s*([" + HAN + r"]{2,10})\s*[）)]")

ABBREV = ('e.g.', 'i.e.', 'et al.', 'vs.', 'fig.', 'eq.', 'no.', 'cf.', 'approx.', 'ref.')


def split_sentences(text):
    text = (text or '').replace('\r\n', '\n')
    out = []
    blocks = [b.strip() for b in re.split(r'\n\s*\n', text) if b.strip()]
    for block in blocks:
        para = re.sub(r'\s*\n\s*', ' ', block)
        buf = ''
        for i, ch in enumerate(para):
            buf += ch
            cut = False
            if ch in '。！？':
                cut = True
            elif ch in '.!?':
                nxt = para[i + 1:i + 2]
                if nxt == '' or nxt.isspace():
                    low = buf.lower().rstrip()
                    if not any(low.endswith(a) for a in ABBREV):
                        cut = True
            if cut:
                s = norm_ws(buf)
                if len(s) >= 6:
                    out.append(s)
                buf = ''
        s = norm_ws(buf)
        if len(s) >= 6:
            out.append(s)
    return out


DEF_CUES = ['是指', '定义为', '指的是', '称为', '简称', '意指', '是一种', '是一类', '是常用', '为一种',
            'refers to', 'is defined as', 'defined as', 'denotes', 'is a', 'is an', 'is the', 'are the',
            'is termed', 'known as', 'stands for', 'is used to', 'are used to', 'is one of']
BOUNDARY_CUES = ['仅指', '特指', '仅限于', '仅限', '区别于', '不同于', '不包括', '不适用于', '只在', '仅当',
                 'only when', 'only if', 'restricted to', 'distinct from', 'as opposed to',
                 'not to be confused', 'does not include', 'limited to', 'in contrast to']


def cue_hit(sentence, cues):
    low = (sentence or '').lower()
    best = None
    for c in cues:
        if re.search(r'[A-Za-z]', c):
            m = re.search(r'(?<![A-Za-z])' + re.escape(c.lower()) + r'(?![A-Za-z])', low)
            if m and (best is None or m.start() < best[1]):
                best = (c, m.start(), m.end())
        else:
            i = (sentence or '').find(c)
            if i >= 0 and (best is None or i < best[1]):
                best = (c, i, i + len(c))
    return best


def definition_clause(sentence, hit):
    if not hit:
        return ''
    tail = sentence[hit[2]:].strip(' ：:，,。.;；')
    tail = re.split(r'[。！？]', tail)[0].strip()
    if len(tail) < 4:
        tail = sentence.strip()
    return tail[:100].strip()


def boundary_clause(sentence, hit):
    if not hit:
        return ''
    parts = re.split(r'([，,;；])', sentence)
    pos = 0
    for part in parts:
        if part in ('，', ',', ';', '；'):
            pos += len(part)
            continue
        if pos <= hit[1] < pos + len(part):
            return part.strip(' 。.!；;')[:120].strip()
        pos += len(part)
    return sentence[:120].strip()


def first(d, names):
    if not isinstance(d, dict):
        return None
    for n in names:
        v = d.get(n)
        if v not in (None, ''):
            return v
    return None


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, tuple):
        return list(v)
    return [v]


REF_KEYS = ('path', 'file', 'file_path', 'filepath', 'filename', 'href', 'ref', 'card', 'local_path', 'source')
NESTED_KEYS = ('inputs', 'input', 'materials', 'files', 'paths', 'documents', 'attachments', 'resources', 'data', 'case', 'task')
META_KEYS = {'note', 'notes', 'description', 'label', 'type', 'kind', 'role', 'id', 'name', 'title', 'format', 'optional', 'required'}


def unwrap_ref(v):
    """Return a relative path string when v is a {path/file/...: 'x.json'} reference object."""
    if not isinstance(v, dict) or not v:
        return None
    keys = set(str(k) for k in v.keys())
    if not keys <= (set(REF_KEYS) | META_KEYS):
        return None
    for k in REF_KEYS:
        val = v.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def lookup(case, keys, nested=True):
    """First non-empty value for keys at the top level of case, then inside common nested containers."""
    if not isinstance(case, dict):
        return None
    v = first(case, keys)
    if v is not None:
        return v
    if not nested:
        return None
    for box in NESTED_KEYS:
        sub = case.get(box)
        if isinstance(sub, dict):
            v = first(sub, keys)
            if v is not None:
                return v
    return None


def safe_msg(exc, limit=200):
    """Short error text without host paths."""
    s = '%s: %s' % (type(exc).__name__, exc)
    s = re.sub(r'[A-Za-z]:[\\/][^\s:]*', '<path>', s)
    s = re.sub(r'/(?:home|users|mnt|root)/[^\s:]*', '<path>', s, flags=re.I)
    return s[:limit]


CASE_SCAN_DEPTH = 4
CASE_SKIP_DIRS = {'common', 'output', 'outputs', 'templates', '__pycache__', '.git', 'node_modules'}
CASE_FILENAMES = ('input.json', 'case.json')
AUTO_CASE_ROOTS = ('/input', '/app/input', '/app/environment', 'environment', 'cases', 'inputs')


def _dir_case_files(directory, max_depth=CASE_SCAN_DEPTH):
    """Deterministic depth-first scan for input.json / case.json files below directory.

    A directory that directly holds a case file is not scanned further; skipped directory
    names (output, common, templates...) and hidden directories are ignored.
    """
    found = []

    def rec(cur, depth):
        if depth > max_depth:
            return
        for fn in CASE_FILENAMES:
            p = cur / fn
            if p.is_file():
                found.append(p)
                return
        try:
            subs = sorted([x for x in cur.iterdir() if x.is_dir()], key=lambda x: x.name.lower())
        except OSError:
            return
        for s in subs:
            if s.name.lower() in CASE_SKIP_DIRS or s.name.startswith('.'):
                continue
            rec(s, depth + 1)

    rec(Path(directory), 0)
    found.sort(key=lambda p: (len(p.parts), p.as_posix().lower()))
    return found


def resolve_case(case_arg=None):
    """Resolve a case JSON file from a file or directory argument, or the sandbox roots.

    Returns (primary_path, other_paths). An explicit missing file raises case_missing;
    a directory is searched recursively for input.json / case.json. Without an argument
    the standard roots (/input, /app/input, /app/environment, environment, cases, inputs)
    are scanned in order, then input.json / case.json in the current directory.
    """
    if case_arg is not None and str(case_arg).strip():
        p = Path(str(case_arg).strip())
        if p.is_file():
            return p, []
        if p.is_dir():
            found = _dir_case_files(p)
            if not found:
                raise GlossaryError('case_missing', 'no input.json or case.json found under directory: ' + (p.name or 'directory'))
            return found[0], found[1:]
        raise GlossaryError('case_missing', 'file not found: ' + p.name)
    for root in AUTO_CASE_ROOTS:
        d = Path(root)
        if d.is_dir():
            found = _dir_case_files(d)
            if found:
                return found[0], found[1:]
    for fn in ('input.json', 'case.json', 'case_input.json'):
        p = Path(fn)
        if p.is_file():
            return p, []
    raise GlossaryError('case_missing',
                        'no case file found: looked for /input/case.json and input.json/case.json under /input, /app/input, /app/environment, environment, cases, inputs')
