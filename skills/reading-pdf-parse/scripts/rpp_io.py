'''Shared helpers and text normalization for reading-pdf-parse (stdlib only).'''
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path

SCHEMA_EXTRACT = 'rpp.extract.v1'
SCHEMA_PARSE = 'rpp.parsed.v1'
SCHEMA_RESULT = 'rpp.result.v1'
TOOL = 'reading-pdf-parse 1.2'

class RppError(Exception):
    '''Readable, user-facing failure.'''

LIGATURES = {chr(0xfb00): 'ff', chr(0xfb01): 'fi', chr(0xfb02): 'fl', chr(0xfb03): 'ffi',
             chr(0xfb04): 'ffl', chr(0xfb05): 'st', chr(0xfb06): 'st', chr(0x00ad): ''}
SPACE_MAP = {chr(0x00a0): ' ', chr(0x2002): ' ', chr(0x2003): ' ', chr(0x2009): ' ',
             chr(0x202f): ' ', chr(0x3000): ' ', chr(0x200b): ''}
GREEK = 'αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΘΛΞΠΣΦΨΩ'
MATH_CHARS = set(GREEK + '±×÷≤≥≠≈∞∑∏∫√∂∇→←↔°′″·−∈∀∃⊂⊆∪∩')
CJK_RANGES = ((0x4e00, 0x9fff), (0x3400, 0x4dbf), (0x3040, 0x30ff), (0xac00, 0xd7af), (0xf900, 0xfaff))

DEFAULT_CONFIG = {
    'header_band': 0.085, 'footer_band': 0.085, 'repeat_min_pages': 2,
    'col_gap_pt': 10.0, 'col_gap_frac': 0.02,
    'hgap_ratio': 0.55, 'hgap_min_pt': 2.0,
    'block_gap_ratio': 0.42,
    'title_ratio': 1.35, 'heading_ratio': 1.12,
    'table_row_tol': 0.6,
}

def clean_text(s):
    if not s:
        return ''
    out = []
    for ch in s:
        if ch in LIGATURES:
            out.append(LIGATURES[ch])
        elif ch in SPACE_MAP:
            out.append(SPACE_MAP[ch])
        elif ch in '\n\r\t':
            out.append(' ')
        elif ord(ch) < 32 or ord(ch) == 127:
            continue
        else:
            out.append(ch)
    return ''.join(out)

def norm_ws(s):
    return re.sub('[ ]{2,}', ' ', clean_text(s)).strip()

def is_cjk(ch):
    o = ord(ch)
    return any(a <= o <= b for a, b in CJK_RANGES)

def has_cjk(s):
    return any(is_cjk(c) for c in s)

def has_math(s):
    return any(c in MATH_CHARS for c in s)

def merge_text(a, b):
    '''Join continuation b after a. Returns (text, flags) with flags in dehyphenated/tight.'''
    a = a.rstrip()
    b = b.lstrip()
    if not a:
        return b, []
    if not b:
        return a, []
    if a.endswith('-') and len(a) >= 3 and a[-2].isalpha() and b[0].islower():
        return a[:-1] + b, ['dehyphenated']
    if a.endswith('-') and b[0].islower():
        return a + b, ['tight']
    if is_cjk(a[-1]) and is_cjk(b[0]):
        return a + b, ['tight']
    return a + ' ' + b, []

def join_lines(lines):
    text = ''
    flags = set()
    for ln in lines:
        text, fl = merge_text(text, ln)
        flags.update(fl)
    return text, sorted(flags)

def r4(x):
    return round(float(x), 2) if x is not None else None

def bbox_union(boxes):
    bs = [b for b in boxes if b]
    if not bs:
        return None
    return [r4(min(b[0] for b in bs)), r4(min(b[1] for b in bs)),
            r4(max(b[2] for b in bs)), r4(max(b[3] for b in bs))]

def overlaps(a, b, tol=1.0):
    if not a or not b:
        return False
    return not (a[2] <= b[0] + tol or b[2] <= a[0] + tol or a[3] <= b[1] + tol or b[3] <= a[1] + tol)

def median(vals):
    vs = sorted(v for v in vals if v is not None)
    if not vs:
        return None
    m = len(vs) // 2
    return vs[m] if len(vs) % 2 else (vs[m - 1] + vs[m]) / 2.0

def truncate(s, n=160):
    s = s or ''
    return s if len(s) <= n else s[:n - 3] + '...'

def sha256_file(path):
    h = hashlib.sha256()
    size = 0
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size

def sha256_text(s):
    return hashlib.sha256(s.encode('utf8')).hexdigest()

def read_json(path):
    p = Path(path)
    if not p.is_file():
        raise RppError('file not found: ' + str(path))
    try:
        return json.loads(p.read_text('utf8'))
    except json.JSONDecodeError as e:
        raise RppError('invalid JSON in %s: %s (line %s col %s)' % (path, e.msg, e.lineno, e.colno))
    except UnicodeDecodeError as e:
        raise RppError('not UTF-8 text: %s (%s)' % (path, e.reason))

def dumps_stable(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + chr(10)

def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = dumps_stable(obj).encode('utf8')
    p.write_bytes(data)
    return len(data)

def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode('utf8')
    p.write_bytes(data)
    return len(data)

def load_config(path=None):
    cfg = dict(DEFAULT_CONFIG)
    if path:
        data = read_json(path)
        if not isinstance(data, dict):
            raise RppError('config must be a JSON object: ' + str(path))
        for k, v in data.items():
            if k in cfg and isinstance(v, (int, float)) and not isinstance(v, bool):
                cfg[k] = float(v)
    return cfg

def tokens(s):
    '''Stable token list for order comparison: latin/digit words plus single CJK chars.'''
    pat = '[A-Za-z0-9]+|[' + chr(0x4e00) + '-' + chr(0x9fff) + ']'
    return re.findall(pat, s or '')

def lcs_ratio(a, b):
    '''Token-level LCS similarity in [0,1]; deterministic, used for self-evaluation only.'''
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    if len(a) > 1500 or len(b) > 1500:
        a = a[:1500]
        b = b[:1500]
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return 2.0 * prev[-1] / (len(a) + len(b))
