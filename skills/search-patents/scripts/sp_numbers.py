"""Patent number normalization. Offline, deterministic, stdlib only."""
import re
import unicodedata

KNOWN_JURISDICTIONS = {
    'US': 'United States', 'WO': 'WIPO (PCT)', 'EP': 'European Patent Office',
    'CN': 'China', 'JP': 'Japan', 'KR': 'Republic of Korea', 'DE': 'Germany',
    'GB': 'United Kingdom', 'FR': 'France', 'TW': 'Taiwan', 'CA': 'Canada',
    'AU': 'Australia', 'IN': 'India', 'RU': 'Russia', 'BR': 'Brazil',
    'ES': 'Spain', 'IT': 'Italy', 'NL': 'Netherlands', 'SE': 'Sweden',
    'CH': 'Switzerland', 'AT': 'Austria', 'DK': 'Denmark', 'FI': 'Finland',
    'PL': 'Poland', 'MX': 'Mexico', 'SG': 'Singapore', 'HK': 'Hong Kong',
    'IL': 'Israel', 'NZ': 'New Zealand', 'ZA': 'South Africa', 'EA': 'Eurasia',
    'AP': 'ARIPO', 'OA': 'OAPI', 'AR': 'Argentina', 'CL': 'Chile', 'TR': 'Turkey',
}

KNOWN_KINDS = set('''
A1 A2 A3 A4 A5 A8 A9 B1 B2 B3 B4 B8 B9 C1 C2 C3 E4 H1 H2 H4 H5 H9 I1 I2 I4 I5
P1 P2 P3 P4 P9 S1 U1 U2 U3 U4 U5 U6 U7 U8 U9 W X Y A B U S C D L
'''.split())

VALID_TYPES = ('publication', 'grant', 'application', 'priority',
               'pct_application', 'utility_model', 'design', 'unknown')

KIND_TAIL = re.compile(r'^(.*?)[\s\-]*([A-Z][0-9]?)$')
LABEL_PREFIX = re.compile(r'^(?:(?:PATENT|PAT\.?|PUBLICATION|PUB\.?|APPLICATION|APPL\.?|GRANT|NO\.?|NUM(?:BER)?\.?|NOS?\.?)\s*)+')
CHECK_TAIL = re.compile(r'^(.*?)\.\s*([0-9X])$')
CANONICAL_RE = re.compile(r'^([A-Z]{2})-([0-9]{4,})(?:-([0-9X]))?(?:-([A-Z][0-9]?))?$')


def _clean(raw):
    s = unicodedata.normalize('NFKC', str(raw))
    for ch in ('\u2010', '\u2011', '\u2012', '\u2013', '\u2014', '\u2015', '\u2212'):
        s = s.replace(ch, '-')
    s = re.sub(r'\s+', ' ', s).strip().upper()
    s = re.sub(r'(?<![A-Z])U\.?\s*S\.?(?![A-Z])', 'US', s)
    return re.sub(r'\s+', ' ', s).strip()


def _diag(code, message):
    return {'code': code, 'message': message}


def _split_country(s):
    m = re.match(r'^PCT\s*[/\-]?\s*([A-Z]{2})\s*[/\-]?\s*(.+)$', s)
    if m:
        return m.group(1), m.group(2), True
    m = re.match(r'^([A-Z]{2})\s*[/\-]?\s*(.+)$', s)
    if m and any(ch.isdigit() for ch in m.group(2)):
        return m.group(1), m.group(2), False
    return None, s, False


LEADING_LABEL_WORDS = frozenset((
    'PUB', 'PUBL', 'PUBLICATION', 'PUBLICATIONS', 'PATENT', 'PATENTS', 'PAT',
    'APPLICATION', 'APPLICATIONS', 'APPL', 'APP', 'GRANT', 'NUM', 'NUMBER',
    'NO', '公开号', '申请号', '公告号', '专利号', '授权号',
))
LEADING_LABEL_RE = re.compile(r'^([A-Z]+|[\u3400-\u9fff]{1,4})(?:\s*\.)?\s*[:：]?\s*(.*)$')


def _strip_leading_labels(s):
    """Strip bibliographic labels (Pub. No.: / Patent No.: / Appl. No.:) before country split."""
    cur = s.strip()
    for _ in range(8):
        m = LEADING_LABEL_RE.match(cur)
        if not m:
            break
        word, cand = m.group(1), m.group(2).strip()
        if word not in LEADING_LABEL_WORDS or not cand or not any(ch.isdigit() for ch in cand):
            break
        if word == 'NO':
            tail = cur[len(word):].lstrip()
            if not tail.startswith(('.', ':', '：')):
                break
        cur = cand
    return cur


def _split_kind(rest):
    m = KIND_TAIL.match(rest.strip())
    if m:
        head = m.group(1).strip(' -/')
        kind = m.group(2)
        if head and any(c.isdigit() for c in head):
            return head, kind
    return rest.strip(), None


def _split_check(rest):
    m = CHECK_TAIL.match(rest.strip())
    if m:
        head = m.group(1).strip()
        if head and any(c.isdigit() for c in head):
            return head, m.group(2)
    return rest.strip(), None


def _infer_type(cc, digits, shape, kind, pct, declared):
    if declared in VALID_TYPES and declared != 'unknown':
        return declared, 'declared'
    if pct:
        return 'pct_application', 'inferred'
    if kind:
        k0 = kind[0]
        if k0 == 'A':
            return 'publication', 'inferred'
        if k0 in ('B', 'C'):
            return 'grant', 'inferred'
        if k0 == 'U':
            return 'utility_model', 'inferred'
        if k0 == 'S':
            return 'design', 'inferred'
        if k0 in ('H', 'I', 'P'):
            return 'publication', 'inferred'
        return 'unknown', 'inferred'
    if cc == 'US':
        if re.match(r'^\d{2}/\d{6}$', shape):
            return 'application', 'inferred'
        if re.match(r'^\d{4}/\d{6,7}$', shape):
            return 'publication', 'inferred'
        if re.match(r'^\d{7}$', shape):
            return 'grant', 'inferred'
        if re.match(r'^\d{8}$', shape):
            return 'application', 'inferred'
        if re.match(r'^20\d{9}$', shape):
            return 'publication', 'inferred'
    elif cc == 'WO':
        if re.match(r'^\d{4}/\d{6}$', shape) or re.match(r'^\d{10}$', shape):
            return 'publication', 'inferred'
    elif cc == 'EP':
        if re.match(r'^\d{7}$', shape):
            return 'publication', 'inferred'
        if re.match(r'^\d{8}$', shape):
            return 'application', 'inferred'
    elif cc == 'CN':
        if re.match(r'^\d{9}$', shape):
            return 'publication', 'inferred'
        if re.match(r'^\d{8}$', shape) or re.match(r'^\d{12}$', shape):
            return 'application', 'inferred'
    elif cc == 'JP':
        if re.match(r'^\d{4}[-/]\d{6}$', shape) or re.match(r'^\d{10}$', shape):
            return 'publication', 'inferred'
        if re.match(r'^\d{7}$', shape):
            return 'grant', 'inferred'
        if re.match(r'^\d{11,12}$', shape):
            return 'application', 'inferred'
    elif cc == 'KR':
        if re.match(r'^\d{4}-\d{7}$', shape) or re.match(r'^\d{11}$', shape):
            return 'publication', 'inferred'
        if re.match(r'^\d{7}$', shape):
            return 'grant', 'inferred'
        if re.match(r'^\d{10}$', shape):
            return 'application', 'inferred'
    return 'unknown', 'inferred'


def normalize_number(raw, declared_type=None):
    """Parse one raw patent number into a normalized record plus diagnostics."""
    raw_text = '' if raw is None else str(raw)
    out = {
        'raw': raw_text, 'cleaned': '', 'jurisdiction': None, 'country_known': False,
        'digits': '', 'check_digit': None, 'kind_code': None, 'kind_known': True,
        'number_type': 'unknown', 'type_source': 'inferred', 'declared_type': declared_type,
        'canonical': None, 'base_key': None, 'is_pct': False,
        'diagnostics': [], 'needs_review': False,
    }
    s = _clean(raw_text)
    out['cleaned'] = s
    if not s:
        out['diagnostics'].append(_diag('SP-NUM-EMPTY', '号码为空'))
        out['needs_review'] = True
        return out
    s = _strip_leading_labels(s)
    cc, rest, pct = _split_country(s)
    stripped = rest.strip()
    for _ in range(3):
        m = LABEL_PREFIX.match(stripped)
        if not m or not m.group(0).strip():
            break
        cand = stripped[m.end():].strip()
        if not cand or not any(ch.isdigit() for ch in cand):
            break
        stripped = cand
    if stripped and any(ch.isdigit() for ch in stripped):
        rest = stripped
    head, kind = _split_kind(rest)
    head, check = _split_check(head)
    if not any(ch.isdigit() for ch in head):
        out['diagnostics'].append(_diag('SP-NUM-NO-DIGITS', '未找到数字核心: %r' % raw_text))
        out['needs_review'] = True
        return out
    shape = re.sub(r'[\s,]', '', head)
    junk = re.sub(r'[0-9/\-.]', '', shape)
    digits = re.sub(r'[^0-9]', '', shape)
    out['jurisdiction'] = cc
    out['is_pct'] = pct
    out['check_digit'] = check
    out['kind_code'] = kind
    out['digits'] = digits
    if cc is None:
        out['diagnostics'].append(_diag('SP-NUM-NO-COUNTRY', '缺少国家/组织代码前缀'))
    elif cc not in KNOWN_JURISDICTIONS:
        out['diagnostics'].append(_diag('SP-NUM-UNKNOWN-COUNTRY', '未登记的国家/组织代码: %s' % cc))
    else:
        out['country_known'] = True
    if junk:
        out['diagnostics'].append(_diag('SP-NUM-JUNK', '号码中有无法识别的字符: %s' % junk))
    if len(digits) < 4:
        out['diagnostics'].append(_diag('SP-NUM-TOO-SHORT', '数字核心少于 4 位'))
    if kind is not None:
        out['kind_known'] = kind in KNOWN_KINDS
        if not out['kind_known']:
            out['diagnostics'].append(_diag('SP-NUM-KIND-UNKNOWN', '未登记的 kind code: %s' % kind))
    ntype, source = _infer_type(cc, digits, shape, kind, pct, declared_type)
    out['number_type'] = ntype
    out['type_source'] = source
    if ntype == 'unknown' and kind is None:
        out['diagnostics'].append(_diag('SP-NUM-TYPE-UNKNOWN', '无法从格式推断号码类型'))
    if digits:
        prefix = cc if cc else '??'
        if len(digits) >= 4:
            out['base_key'] = '%s:%s' % (prefix, digits)
        if cc and len(digits) >= 4:
            canon = [cc, digits]
            if check:
                canon.append(check)
            if kind:
                canon.append(kind)
            out['canonical'] = '-'.join(canon)
    out['needs_review'] = bool(out['diagnostics'])
    return out


def base_key_of(raw):
    """Return the matching base key (CC:digits) for a raw number, or None."""
    return normalize_number(raw).get('base_key')


def is_valid_canonical(text):
    return bool(text and CANONICAL_RE.match(text))
