'''Shared helpers for library-annotations: normalization, tokens, hashing, IO.'''
import hashlib
import html
import json
import re
import unicodedata
from pathlib import Path

VERSION = '1.0.0'
EXTRACTOR = 'library-annotations/1.0.0'
NEWLINE = chr(10)
FORMFEED = chr(12)

COLOR_HEX = {
    'yellow': '#ffd400', 'green': '#5fb236', 'blue': '#2ea8e5', 'red': '#ff6666',
    'purple': '#a28ae5', 'orange': '#f19837', 'pink': '#e56eee', 'gray': '#aaaaaa',
    'cyan': '#00b7eb',
}
COLOR_SYNONYMS = {
    'yellow': 'yellow', 'y': 'yellow', 'gold': 'yellow', 'amber': 'yellow', '黄': 'yellow', '黄色': 'yellow',
    'green': 'green', 'g': 'green', '绿': 'green', '绿色': 'green',
    'blue': 'blue', 'b': 'blue', 'lightblue': 'blue', 'light_blue': 'blue', '蓝': 'blue', '蓝色': 'blue',
    'red': 'red', 'r': 'red', '红': 'red', '红色': 'red',
    'purple': 'purple', 'violet': 'purple', '紫': 'purple', '紫色': 'purple',
    'orange': 'orange', '橙': 'orange', '橙色': 'orange',
    'pink': 'pink', 'magenta': 'pink', '粉': 'pink', '粉色': 'pink', '玫红': 'pink',
    'gray': 'gray', 'grey': 'gray', '灰': 'gray', '灰色': 'gray',
    'cyan': 'cyan', 'teal': 'cyan', '青': 'cyan', '青色': 'cyan',
}
DEFAULT_COLOR_MEANINGS = {
    'yellow': 'key point or important claim',
    'green': 'method, definition or reusable procedure',
    'blue': 'condition, parameter or protocol',
    'red': 'caveat, limitation or open question',
    'purple': 'finding to cite',
    'orange': 'value or claim to verify',
    'pink': 'secondary note or example',
    'gray': 'background or context',
    'cyan': 'supplementary detail',
}
TYPE_MAP = {
    'highlight': 'highlight', 'highlighter': 'highlight', 'hl': 'highlight', '高亮': 'highlight',
    'underline': 'underline', 'underlining': 'underline', '下划线': 'underline',
    'strikethrough': 'strikethrough', 'strikeout': 'strikethrough', 'strike': 'strikethrough', '删除线': 'strikethrough',
    'note': 'margin_note', 'margin': 'margin_note', 'margin_note': 'margin_note', 'marginnote': 'margin_note',
    'sidenote': 'margin_note', 'sticky': 'margin_note', 'sticky_note': 'margin_note', 'comment': 'margin_note',
    '页边批注': 'margin_note', '旁注': 'margin_note', '批注': 'margin_note',
    'handwritten': 'handwritten', 'handwriting': 'handwritten', 'ink': 'handwritten', 'pen': 'handwritten',
    '手写': 'handwritten', '手写批注': 'handwritten',
    'clip': 'web_clip', 'web_clip': 'web_clip', 'clipping': 'web_clip', 'webclip': 'web_clip',
    '剪藏': 'web_clip', '网页剪藏': 'web_clip',
}
PUNCT_MAP = {'‘': chr(39), '’': chr(39), '“': chr(34), '”': chr(34), '–': '-', '—': '-', '−': '-', '‐': '-', '‑': '-', '`': chr(39)}
FOLD_MAP = {'o': '0', 'l': '1', 'i': '1', '|': '1', '!': '1'}
STOP_EN = {'the', 'a', 'an', 'of', 'and', 'or', 'to', 'in', 'on', 'for', 'is', 'are', 'was', 'were', 'be', 'been', 'by', 'from', 'with', 'what', 'which', 'who', 'how', 'why', 'when', 'where', 'show', 'list', 'find', 'all', 'about', 'into', 'that', 'this', 'these', 'those', 'it', 'its', 'as', 'at', 'do', 'does', 'did', 'can', 'could', 'should', 'would', 'any', 'some', 'notes', 'note', 'annotations', 'annotation'}
STOP_ZH_PHRASES = ['哪些批注', '哪些笔记', '哪些条目', '标记了', '有哪些', '哪些', '什么', '如何', '怎么', '为什么', '是否', '有关', '关于', '列出', '找出', '包含', '涉及', '分别', '批注', '笔记', '标注', '讨论', '标记', '条目', '请', '的', '了', '吗', '呢']
NOTE_CATEGORY_CUES = {
    'question': ['?', '？', 'why', 'whether', 'unclear', '待确认', '待验证', '疑问', '是否', '为什么', '怎么'],
    'caveat': ['caveat', 'limitation', 'limited', 'uncertain', 'small sample', '局限', '不足', '待核', '疑点', 'risk', 'may not'],
    'method': ['method', 'protocol', 'procedure', 'threshold', 'step', '方法', '步骤', '流程', '阈值'],
    'reusable': ['reusable', 'reuse', 'definition', 'template', 'formula', '复用', '定义', '要点', '可直接'],
    'finding': ['finding', 'result', 'conclude', 'conclusion', 'shows', '结论', '结果', '发现', '表明'],
}


def is_cjk(ch):
    return 0x4e00 <= ord(ch) <= 0x9fff


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_text(s):
    return sha256_bytes(s.encode('utf8'))


def sha256_json(obj):
    return sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def round6(x):
    return round(float(x), 6)


def clean_ws(s):
    return ' '.join(str(s or '').split())


def truncate(s, n):
    s = str(s or '')
    return s if len(s) <= n else s[:n]


def as_list(x):
    if x is None:
        return []
    if isinstance(x, list):
        return x
    if isinstance(x, tuple):
        return list(x)
    return [x]


def norm_key(k):
    return str(k).strip().lower().replace('-', '_').replace(' ', '_')


def pick(d, names, default=None):
    if not isinstance(d, dict):
        return default
    m = {}
    for k, v in d.items():
        m.setdefault(norm_key(k), v)
    for nm in names:
        if nm in m and m[nm] is not None:
            return m[nm]
    return default


def read_json_file(path):
    p = Path(path)
    if not p.is_file():
        return None, 'file not found: ' + str(path)
    try:
        raw = p.read_bytes()
    except OSError as e:
        return None, 'cannot read ' + str(path) + ': ' + str(e)
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        return None, 'not valid UTF-8 in ' + str(path) + ': ' + str(e)
    try:
        return json.loads(text), None
    except json.JSONDecodeError as e:
        return None, 'invalid JSON in ' + str(path) + ' line ' + str(e.lineno) + ' col ' + str(e.colno) + ': ' + e.msg


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf8', newline=NEWLINE)


def write_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + NEWLINE)


def make_page_index(text):
    norm = []
    nmap = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            j = i + 1
            while j < n and text[j].isspace():
                j += 1
            norm.append(' ')
            nmap.append((i, j))
            i = j
            continue
        c = PUNCT_MAP.get(ch, ch)
        c = unicodedata.normalize('NFKC', c)
        for cc in c:
            if cc.isspace():
                cc = ' '
            cc = cc.lower()
            norm.append(cc)
            nmap.append((i, i + 1))
        i += 1
    norm_s = ''.join(norm)
    fold = []
    fmap = []
    i = 0
    m = len(norm_s)
    while i < m:
        two = norm_s[i:i + 2]
        if two == 'rn':
            fold.append('m')
            fmap.append((i, i + 2))
            i += 2
            continue
        if two == 'cl':
            fold.append('d')
            fmap.append((i, i + 2))
            i += 2
            continue
        ch = norm_s[i]
        if ch == '-':
            j = i + 1
            if j < m and norm_s[j] == ' ':
                j += 1
            i = j
            continue
        fold.append(FOLD_MAP.get(ch, ch))
        fmap.append((i, i + 1))
        i += 1
    return {'norm': norm_s, 'nmap': nmap, 'fold': ''.join(fold), 'fmap': fmap}


def raw_span(pidx, start, end, key='norm'):
    if start is None or end is None or start >= end:
        return None
    if key == 'norm':
        nmap = pidx['nmap']
        if start >= len(nmap):
            return None
        end = min(end, len(nmap))
        return (nmap[start][0], nmap[end - 1][1])
    fmap = pidx['fmap']
    nmap = pidx['nmap']
    if start >= len(fmap):
        return None
    end = min(end, len(fmap))
    ns = fmap[start][0]
    ne = fmap[end - 1][1]
    if ns >= len(nmap) or ne <= ns:
        return None
    return (nmap[ns][0], nmap[ne - 1][1])


def find_all(hay, needle):
    if not needle:
        return []
    out = []
    pos = 0
    while True:
        k = hay.find(needle, pos)
        if k < 0:
            break
        out.append(k)
        pos = k + 1
    return out


def stem(w):
    if len(w) > 4 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 3 and w.endswith('s') and not w.endswith(('ss', 'us', 'is')):
        return w[:-1]
    return w


def tokens(text, keep_stop=False):
    low = str(text or '').lower()
    out = []
    i = 0
    n = len(low)
    while i < n:
        ch = low[i]
        if ch.isascii() and ch.isalnum():
            j = i
            while j < n and low[j].isascii() and low[j].isalnum():
                j += 1
            w = low[i:j]
            i = j
            if w.isdigit():
                out.append(w)
            elif len(w) >= 2:
                w = stem(w)
                if keep_stop or w not in STOP_EN:
                    out.append(w)
        elif is_cjk(ch):
            j = i
            while j < n and is_cjk(low[j]):
                j += 1
            run = low[i:j]
            i = j
            if len(run) == 1:
                out.append(run)
            else:
                for k in range(len(run) - 1):
                    out.append(run[k:k + 2])
        else:
            i += 1
    return out


def tokenize_query(q):
    text = str(q or '')
    for ph in STOP_ZH_PHRASES:
        if ph in text:
            text = text.replace(ph, ' ')
    toks = tokens(text)
    seen = set()
    out = []
    for t in toks:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def html_to_text(markup):
    s = str(markup or '')
    s = re.sub('<script[^>]*>.*?</script>', ' ', s, flags=re.I | re.S)
    s = re.sub('<style[^>]*>.*?</style>', ' ', s, flags=re.I | re.S)
    s = re.sub('<br[^>]*>', NEWLINE, s, flags=re.I)
    s = re.sub('</(?:p|div|h[1-6]|li|tr|section|article|blockquote|pre|table)[^>]*>', NEWLINE + NEWLINE, s, flags=re.I)
    s = re.sub('<[^>]+>', ' ', s)
    s = html.unescape(s)
    lines = []
    for ln in s.split(NEWLINE):
        ln = clean_ws(ln)
        if ln:
            lines.append(ln)
        elif lines and lines[-1] != '':
            lines.append('')
    return NEWLINE.join(lines).strip()


PAGE_MARK = re.compile('^[ \t]*(?:[-=]{2,}[ \t]*page[ \t]*([0-9]+)[ \t]*[-=]{2,}|\[page[ \t]*([0-9]+)\]|page[ \t]+([0-9]+)[ \t]*[:.]?)[ \t]*$', re.I | re.M)


def split_pages(content):
    text = str(content or '')
    if FORMFEED in text:
        parts = text.split(FORMFEED)
        return [(i + 1, p.strip(NEWLINE)) for i, p in enumerate(parts) if p.strip()]
    marks = list(PAGE_MARK.finditer(text))
    if not marks:
        return [(1, text.strip(NEWLINE))] if text.strip() else []
    out = []
    first = text[:marks[0].start()].strip(NEWLINE)
    if first.strip():
        out.append((1, first))
    for idx, m in enumerate(marks):
        num = None
        for g in m.groups():
            if g:
                num = int(g)
                break
        end = marks[idx + 1].start() if idx + 1 < len(marks) else len(text)
        body = text[m.end():end].strip(NEWLINE)
        out.append((num if num is not None else idx + 1, body))
    return out


def parse_bbox(x):
    if x is None:
        return None
    v = x
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except Exception:
            return None
    if isinstance(v, list):
        if len(v) == 4 and all(isinstance(a, (int, float)) for a in v):
            a, b, c, d = [float(t) for t in v]
            return [min(a, c), min(b, d), max(a, c), max(b, d)]
        if v and isinstance(v[0], (list, dict)):
            return parse_bbox(v[0])
        return None
    if isinstance(v, dict):
        if all(k in v for k in ('x', 'y', 'w', 'h')):
            x0 = float(v['x'])
            y0 = float(v['y'])
            return [x0, y0, x0 + float(v['w']), y0 + float(v['h'])]
        if all(k in v for k in ('x0', 'y0', 'x1', 'y1')):
            return [float(v['x0']), float(v['y0']), float(v['x1']), float(v['y1'])]
        if all(k in v for k in ('left', 'top', 'right', 'bottom')):
            return [float(v['left']), float(v['top']), float(v['right']), float(v['bottom'])]
    return None


def bbox_center(bb):
    if not bb:
        return None
    return ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)


def bbox_overlap(a, b):
    if not a or not b:
        return 0.0
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return float(w * h)


def bbox_distance(a, b):
    ca = bbox_center(a)
    cb = bbox_center(b)
    if not ca or not cb:
        return None
    return ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5
