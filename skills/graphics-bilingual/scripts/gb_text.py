"""gb_text.py - deterministic text, symbol and language checks for G04 label correction.

Python 3.10+, standard library only, offline and deterministic.
"""
import difflib
import re
import unicodedata

NBSP = '\u00a0'
SUPERSCRIPTS = '\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b'
SUBSCRIPTS = '\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b'
_SUP_MAP = {'-': '\u207b', '+': '\u207a', '0': '\u2070', '1': '\u00b9', '2': '\u00b2', '3': '\u00b3', '4': '\u2074', '5': '\u2075', '6': '\u2076', '7': '\u2077', '8': '\u2078', '9': '\u2079'}
_TO_ASCII = {ord(v): k for k, v in _SUP_MAP.items()}
for _k, _v in zip('0123456789', SUBSCRIPTS[:10]):
    _TO_ASCII[ord(_v)] = _k

UNIT_WORDS = set('m cm mm nm um \u03bcm km s ms min h g kg mg \u03bcg L mL \u03bcL mol mmol M mM eV keV MeV V mV kV A mA W mW kW Hz kHz MHz K Pa kPa MPa GPa dec ppm ppb wt at rpm C N O H S P Fe Pt Cu Au Ag Ti Zn'.split())
QUALIFIERS_EN = ['not', 'only', 'non', 'without', 'before', 'after', 'control', 'pristine', 'fresh', 'used', 'spent', 'initial', 'final', 'total', 'vs', 'versus', 'diluted', 'concentrated', 'saturated', 'room']
QUALIFIERS_ZH = ['\u975e', '\u4ec5', '\u53ea', '\u672a', '\u65e0', '\u4e0d', '\u5bf9\u7167', '\u524d', '\u540e', '\u539f\u59cb', '\u521d\u59cb', '\u6700\u7ec8', '\u603b', '\u7a00', '\u6d53', '\u9971\u548c', '\u5ba4\u6e29', '\u9ad8\u6e29', '\u4f4e\u6e29', '\u5355', '\u53cc']


def nfc(s):
    if not isinstance(s, str):
        s = '' if s is None else str(s)
    return unicodedata.normalize('NFC', s)


def is_cjk(ch):
    o = ord(ch)
    return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF


def _is_wide_punct(ch):
    o = ord(ch)
    return 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF


def cjk_count(s):
    return sum(1 for c in s if is_cjk(c))


def latin_words(s):
    return re.findall(r'[A-Za-z]{2,}', s)


def compare_key(s):
    s = nfc(s).replace(NBSP, ' ').replace('\u2009', ' ').replace('\u200a', ' ').replace('\u202f', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def loose_key(s):
    s = compare_key(s)
    out = []
    for i, ch in enumerate(s):
        if ch == ' ':
            prev = s[i - 1] if i else ''
            nxt = s[i + 1] if i + 1 < len(s) else ''
            if (prev and (is_cjk(prev) or _is_wide_punct(prev))) or (nxt and (is_cjk(nxt) or _is_wide_punct(nxt))):
                continue
        out.append(ch)
    return ''.join(out)


def glyph_name(ch):
    return 'U+%04X %s' % (ord(ch), unicodedata.name(ch, 'UNNAMED'))


def detect_language(text):
    s = nfc(text)
    han = cjk_count(s)
    words = latin_words(s)
    if han and words:
        return 'mixed'
    if han:
        return 'zh'
    if words:
        return 'en'
    return 'neutral'


def superscript(s):
    s = s.replace('\u2212', '-')
    return ''.join(_SUP_MAP.get(c, c) for c in s)


_UNIT = r'(?:cm|mm|nm|m|km|dm|s|ms|min|h|g|kg|mg|L|mL|mol|mmol|eV|keV|MeV|V|mV|kV|A|mA|W|mW|kW|Hz|kHz|MHz|K|Pa|kPa|MPa|GPa|dec|M|mM)'
_RULES = [
    ('um_ascii', re.compile(r'(?<![A-Za-z])[uU](m|L|g|M)(?![A-Za-z])')),
    ('celsius_ascii', re.compile(r'(?<=\d)\s?[oO0]\s?C(?![A-Za-z])')),
    ('celsius_ligature', re.compile(r'\u2103')),
    ('plus_minus_ascii', re.compile(r'\+/-|\+-')),
    ('mult_x', re.compile(r'(?<=\d)\s*[xX]\s*(?=\d)')),
    ('unit_hyphen_exp', re.compile(r'(?<![A-Za-z])(' + _UNIT + r')\s?[-\u2212]\s?(\d+)(?![0-9])')),
    ('unit_digit_exp', re.compile(r'(?<![A-Za-z])(' + _UNIT + r')([23])(?![A-Za-z0-9])')),
]


def notation_issues(text):
    """Return non-canonical symbol/unit notation hints (sorted by position)."""
    s = nfc(text)
    out = []
    for code, rx in _RULES:
        for m in rx.finditer(s):
            if code == 'um_ascii':
                sug = '\u03bc' + m.group(1)
            elif code in ('celsius_ascii', 'celsius_ligature'):
                sug = '\u00b0C'
            elif code == 'plus_minus_ascii':
                sug = '\u00b1'
            elif code == 'mult_x':
                sug = '\u00d7'
            elif code == 'unit_hyphen_exp':
                sug = m.group(1) + superscript('-' + m.group(2))
            elif code == 'unit_digit_exp':
                sug = m.group(1) + superscript(m.group(2))
            else:
                sug = ''
            out.append({'code': code, 'match': m.group(0), 'suggestion': sug, 'span': [m.start(), m.end()]})
    for i, c in enumerate(s):
        o = ord(c)
        if c == '\u00b5':
            out.append({'code': 'micro_sign_u00b5', 'match': c, 'suggestion': '\u03bc (U+03BC)', 'span': [i, i + 1]})
        elif 0xFF01 <= o <= 0xFF5E and unicodedata.normalize('NFKC', c).isalnum():
            out.append({'code': 'fullwidth_ascii', 'match': c, 'suggestion': unicodedata.normalize('NFKC', c), 'span': [i, i + 1]})
        elif o < 32 or o in (0xFEFF, 0x200B, 0x200C, 0x200D):
            out.append({'code': 'invisible_or_control', 'match': 'U+%04X' % o, 'suggestion': 'remove', 'span': [i, i + 1]})
    out.sort(key=lambda d: (d['span'][0], d['code']))
    return out


def char_diffs(required, rendered):
    a = loose_key(required)
    b = loose_key(rendered)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    ops = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        ops.append({'op': tag, 'required': a[i1:i2], 'rendered': b[j1:j2], 'at': i1})
    return ops


def diagnose_mismatch(required, rendered):
    a = loose_key(required)
    b = loose_key(rendered)
    if a == b:
        return {'equal': True, 'diffs': [], 'hints': []}
    diffs = char_diffs(a, b)
    hints = []
    norm_minus = lambda x: x.replace('\u2212', '-')
    norm_micro = lambda x: x.replace('\u00b5', '\u03bc')
    desub = lambda x: x.translate(_TO_ASCII)
    if a != b and norm_minus(a) == norm_minus(b) and ('\u2212' in a or '\u2212' in b):
        hints.append('minus_vs_hyphen')
    elif norm_micro(a) == norm_micro(b):
        hints.append('micro_sign_mu_vs_micro')
    elif a.lower() == b.lower():
        hints.append('case_only')
    elif desub(a) == desub(b):
        hints.append('sub_superscript_changed')
    elif unicodedata.normalize('NFKC', a) == unicodedata.normalize('NFKC', b):
        hints.append('fullwidth_vs_halfwidth')
    elif a.replace(' ', '') == b.replace(' ', ''):
        hints.append('whitespace_only')
    else:
        hints.append('text_content')
    return {'equal': False, 'diffs': diffs, 'hints': hints}


def check_rendered(required, rendered, target, order='zh_first'):
    """Compare a readback string with the required texts for the target language version."""
    req = required if isinstance(required, dict) else {}
    issues = []
    need = [target] if target in ('zh', 'en') else ['zh', 'en']
    for lang in need:
        if not req.get(lang):
            issues.append({'code': 'missing_required_translation', 'lang': lang})
    if issues:
        return {'ok': False, 'issues': issues, 'diffs': []}
    obs = loose_key(rendered or '')
    if not obs:
        return {'ok': False, 'issues': [{'code': 'empty_observed_text'}], 'diffs': []}
    diffs = []
    if target in ('zh', 'en'):
        rk = loose_key(req[target])
        if obs != rk:
            d = diagnose_mismatch(req[target], rendered)
            diffs = d['diffs']
            issues.append({'code': 'text_mismatch', 'lang': target, 'hints': d['hints']})
            other = 'en' if target == 'zh' else 'zh'
            other_key = loose_key(req.get(other) or '')
            if other_key and other_key in obs:
                issues.append({'code': 'partner_language_leak', 'lang': other})
            if target == 'en' and cjk_count(rendered or '') > 0:
                issues.append({'code': 'chinese_characters_in_english_target'})
            if target == 'zh':
                allowed = set(w.lower() for w in latin_words(req['zh'])) | set(w.lower() for w in UNIT_WORDS)
                foreign = [w for w in latin_words(rendered or '') if w.lower() not in allowed]
                if foreign:
                    issues.append({'code': 'foreign_latin_words', 'words': foreign[:8]})
    else:
        zhk = loose_key(req['zh'])
        enk = loose_key(req['en'])
        has_zh = zhk in obs
        has_en = enk in obs
        if not has_zh and not has_en:
            exp = (req['zh'] + ' / ' + req['en']) if order != 'en_first' else (req['en'] + ' / ' + req['zh'])
            d = diagnose_mismatch(exp, rendered)
            diffs = d['diffs']
            issues.append({'code': 'text_mismatch', 'lang': 'bilingual', 'hints': d['hints']})
        else:
            if not has_zh:
                code = 'missing_zh_text' if cjk_count(rendered or '') == 0 else 'zh_text_differs_from_required'
                issues.append({'code': code, 'expected': req['zh']})
            if not has_en:
                rest = obs.replace(zhk, ' ', 1) if has_zh else obs
                rest_clean = re.sub(r'[\s/|;\u00b7,\uff0c\u3001\u2014\u2013\-()\uff08\uff09\[\]]+', '', rest)
                code = 'en_text_differs_from_required' if rest_clean else 'missing_en_text'
                issues.append({'code': code, 'expected': req['en']})
            if has_zh and has_en:
                pz = obs.index(zhk)
                pe = obs.index(enk)
                if order == 'en_first' and not (pe < pz):
                    issues.append({'code': 'order_violation', 'expected': 'en_first'})
                if order != 'en_first' and not (pz < pe):
                    issues.append({'code': 'order_violation', 'expected': 'zh_first'})
                rest = obs.replace(zhk, ' ', 1).replace(enk, ' ', 1)
                rest = re.sub(r'[\s/|;\u00b7,\uff0c\u3001\u2014\u2013\-()\uff08\uff09\[\]]+', '', rest)
                if rest:
                    issues.append({'code': 'extra_text', 'text': rest[:40]})
    return {'ok': not issues, 'issues': issues, 'diffs': diffs}


check_language = check_rendered


def qualifier_guard(original, required):
    """Warn when numbers or qualifier words of the original are not carried into required."""
    notes = []
    orig = nfc(original or '')
    req = nfc(required or '')
    if not orig or not req:
        return notes
    orig_num = orig.translate(_TO_ASCII)
    req_num = req.translate(_TO_ASCII)
    req_nums = re.findall(r'\d+(?:\.\d+)?', req_num)
    req_vals = []
    for x in req_nums:
        try:
            req_vals.append(float(x))
        except ValueError:
            pass
    for num in re.findall(r'\d+(?:\.\d+)?', orig_num):
        if num in req_nums:
            continue
        try:
            v = float(num)
        except ValueError:
            continue
        if not any(abs(v - x) < 1e-12 for x in req_vals):
            notes.append('number_not_carried:' + num)
    if cjk_count(orig) > 0:
        for q in QUALIFIERS_ZH:
            if q in orig and q not in req:
                notes.append('qualifier_not_carried:' + q)
    else:
        ow = set(w.lower() for w in re.findall(r'[A-Za-z]+', orig))
        rw = set(w.lower() for w in re.findall(r'[A-Za-z]+', req))
        for q in QUALIFIERS_EN:
            if q in ow and q not in rw:
                notes.append('qualifier_not_carried:' + q)
    return notes


def text_guard(original, texts):
    req = texts if isinstance(texts, dict) else {}
    o = nfc(original or '')
    if not o:
        return []
    if cjk_count(o) > 0 and req.get('zh'):
        return qualifier_guard(o, req['zh'])
    if cjk_count(o) == 0 and req.get('en'):
        return qualifier_guard(o, req['en'])
    return []


def audit_text(original, texts, target):
    """Collect advisory warnings for one label before generation."""
    warnings = []
    req = texts if isinstance(texts, dict) else {}
    for lang in ('zh', 'en'):
        t = req.get(lang)
        if not t:
            continue
        for it in notation_issues(t):
            warnings.append({'code': 'required_notation:' + it['code'], 'lang': lang, 'match': it['match'], 'suggestion': it['suggestion']})
    if target in ('zh', 'en'):
        if not req.get(target):
            warnings.append({'code': 'missing_required_translation', 'lang': target})
    elif target == 'bilingual':
        for lang in ('zh', 'en'):
            if not req.get(lang):
                warnings.append({'code': 'missing_required_translation', 'lang': lang})
    for n in text_guard(original, req):
        warnings.append({'code': n})
    return warnings
