"""Shared deterministic helpers for library-ingest (Python 3.10+, stdlib only)."""
import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

CJK = '\u3400-\u4dbf\u4e00-\u9fff'

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()

def hash_bytes(data, algo):
    algo = (algo or 'sha256').lower()
    if algo not in ('sha256', 'sha1', 'md5'):
        return None
    try:
        return hashlib.new(algo, data).hexdigest()
    except ValueError:
        return None

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + '\n'

def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf8', newline='\n')

def write_bytes(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)

def nfkc(text):
    return unicodedata.normalize('NFKC', text or '')

def norm_key(text):
    """Identity key: lowercase alphanumerics only (CJK kept, separators dropped)."""
    return ''.join(ch for ch in nfkc(text).lower() if ch.isalnum())

def norm_ident(text):
    return re.sub(r'[^a-z0-9]+', '', nfkc(text or '').lower())

_SAFE_EXT = re.compile(r'^[a-z0-9]{1,10}$')

def split_ext(name):
    base = nfkc(name or '').replace('\\', '/').rstrip('/').split('/')[-1]
    if '.' in base:
        stem, ext = base.rsplit('.', 1)
        if stem and _SAFE_EXT.match(ext.lower()):
            return stem, ext.lower()
    return base, ''

def normalize_filename(name, fallback='file'):
    """Normalize a basename: NFKC, safe chars, lowercase ASCII, collapsed separators."""
    stem, ext = split_ext(name)
    stem = ''.join(ch for ch in stem if unicodedata.category(ch)[0] != 'C' and ch not in '\u200b\u200c\u200d\ufeff')
    out = []
    for ch in nfkc(stem):
        if ch.isalnum() or ch in '._-':
            out.append(ch.lower() if ch.isascii() else ch)
        else:
            out.append('_')
    s = re.sub(r'_+', '_', ''.join(out))
    s = re.sub(r'[._-]{2,}', '_', s).strip('._-')
    if len(s) > 100:
        s = s[:100].rstrip('._-')
    if not s:
        s = fallback
    return s + ('.' + ext if ext else '')

def sanitize_component(value, fallback='_unfiled'):
    s = nfkc(str(value)).strip()
    out = []
    for ch in s:
        if ch.isalnum() or ch in '-_':
            out.append(ch)
        else:
            out.append('_')
    r = re.sub(r'_+', '_', ''.join(out)).strip('_-')
    return r[:60] or fallback

def parse_date(value):
    """Return {year, month, day, iso, precision} or None."""
    if value is None or isinstance(value, bool):
        return None
    s = nfkc(str(value)).strip()
    m = re.match(r'^((?:19|20)\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            date(y, mo, d)
        except ValueError:
            return None
        return {'year': y, 'month': mo, 'day': d, 'iso': '%04d-%02d-%02d' % (y, mo, d), 'precision': 'day'}
    m = re.match(r'^((?:19|20)\d{2})\s*年\s*(\d{1,2})\s*月', s)
    if m and 1 <= int(m.group(2)) <= 12:
        y, mo = int(m.group(1)), int(m.group(2))
        return {'year': y, 'month': mo, 'day': None, 'iso': '%04d-%02d' % (y, mo), 'precision': 'month'}
    m = re.match(r'^((?:19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            date(y, mo, d)
        except ValueError:
            return None
        return {'year': y, 'month': mo, 'day': d, 'iso': '%04d-%02d-%02d' % (y, mo, d), 'precision': 'day'}
    m = re.match(r'^((?:19|20)\d{2})(\d{2})(\d{2})$', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            date(y, mo, d)
        except ValueError:
            return None
        return {'year': y, 'month': mo, 'day': d, 'iso': '%04d-%02d-%02d' % (y, mo, d), 'precision': 'day'}
    m = re.match(r'^((?:19|20)\d{2})[-/.](\d{1,2})$', s)
    if m and 1 <= int(m.group(2)) <= 12:
        y, mo = int(m.group(1)), int(m.group(2))
        return {'year': y, 'month': mo, 'day': None, 'iso': '%04d-%02d' % (y, mo), 'precision': 'month'}
    m = re.match(r'^((?:19|20)\d{2})$', s)
    if m:
        y = int(m.group(1))
        return {'year': y, 'month': None, 'day': None, 'iso': '%04d' % y, 'precision': 'year'}
    return None

def plus_years(y, m, d, years):
    try:
        return date(y + years, m, d)
    except ValueError:
        return date(y + years, m, 28)

_WORD = re.compile(r'[a-z0-9]+|[\u3400-\u4dbf\u4e00-\u9fff]+')

def tokenize(text):
    """ASCII words (len>=2) plus CJK bigrams; order-preserving unique."""
    out = []
    for m in _WORD.finditer(nfkc(text).lower()):
        t = m.group(0)
        if ord(t[0]) >= 128:
            if len(t) == 1:
                out.append(t)
            else:
                out.extend(t[i:i + 2] for i in range(len(t) - 1))
        elif len(t) >= 2:
            out.append(t)
    seen, res = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            res.append(t)
    return res

def decode_text(data, cap=262144):
    """Best-effort text decode for metadata/diff; returns (text, encoding) or (None, None)."""
    if data is None:
        return None, None
    chunk = data[:cap]
    for enc in ('utf-8-sig', 'utf-16', 'gb18030'):
        try:
            return chunk.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return None, None

def is_hex(text, lengths):
    return isinstance(text, str) and len(text) in lengths and all(c in '0123456789abcdefABCDEF' for c in text)
