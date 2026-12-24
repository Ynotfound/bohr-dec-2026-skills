'''reading-translate core library.

Deterministic scaffolding for English-to-Chinese research-paper translation:
paragraph segmentation, paragraph alignment, glossary locking and protected-span
checks. Python 3.10+, standard library only, UTF-8 text, stable ordering.
'''
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

SCHEMA = 'reading-translate.report/1'
TOOL_VERSION = '1.4.0'
MAX_PARAGRAPHS = 4000


class RTError(Exception):
    '''Readable diagnostic for bad input or configuration.'''


def read_text(path):
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise RTError('cannot read %s: %s' % (path, exc.strerror or exc)) from exc
    if raw.startswith(b'%PDF'):
        raise RTError('%s looks like a PDF; extract a UTF-8 text layer first' % path)
    if b'\x00' in raw[:4096]:
        raise RTError('%s looks binary; provide a UTF-8 text file' % path)
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise RTError('%s is not valid UTF-8 (byte %d); save it as UTF-8 text' % (path, exc.start)) from exc
    return text.replace('\r\n', '\n').replace('\r', '\n')


def load_json(path, label='json'):
    text = read_text(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RTError('%s is not valid %s: %s (line %d col %d)' % (path, label, exc.msg, exc.lineno, exc.colno)) from exc


def write_text(path, text):
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode('utf-8'))
    except OSError as exc:
        raise RTError('cannot write %s: %s' % (path, exc.strerror or exc)) from exc


def write_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + '\n')


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def is_cjk(ch):
    o = ord(ch)
    return 0x3400 <= o <= 0x4dbf or 0x4e00 <= o <= 0x9fff


def cjk_ratio(text):
    compact = ''.join(ch for ch in text if not ch.isspace())
    if not compact:
        return 0.0
    return round(sum(1 for ch in compact if is_cjk(ch)) / len(compact), 4)


PAGE_RE = re.compile(r'^\s*(?:=+\s*PAGE\s+(\d+)\s*=+|\[\[\s*page\s+(\d+)\s*\]\]|\[page\s+(\d+)\])\s*$', re.I)
HEADING_MD_RE = re.compile(r'^(#{1,6})\s+(.*\S)\s*$')
HEADING_NUM_RE = re.compile(r'^(\d+(?:\.\d+)*)\.\s+([A-Z][^.;:!?]{0,80})$')
CAPTION_RE = re.compile(r'^(?:Figure|Fig\.?|Table|Tab\.?|Scheme|Box|Algorithm)\s+[A-Z]?\d+[A-Za-z]?\s*[.:|]', re.I)


def _doc_words(lines):
    words = set()
    for ln in lines:
        s = ln.strip()
        if s.endswith('-'):
            s = re.sub(r'[A-Za-z]+$', '', s[:-1])
        words.update(w.lower() for w in re.findall(r'[A-Za-z]{3,}', s))
    return words


def _join_lines(lines, words):
    out = ''
    dehy = 0
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
            continue
        if out.endswith('-') and len(out) >= 2:
            if ln[:1].islower():
                m = re.search(r'([A-Za-z]+)-$', out)
                if m and m.group(1).lower() in words:
                    out = out + ln
                else:
                    out = out[:-1] + ln
                    dehy += 1
            else:
                out = out + ln
        else:
            out = out + ' ' + ln
    return out, dehy


SHORT_LINE_RE = re.compile(r'[.!?。！？]$')
NEXT_START_RE = re.compile(r'^["“(\[]?[A-Z]')


def _split_body_lines(lines):
    # split a no-blank-line wrapped block into paragraphs at short sentence-ending lines
    n = len(lines)
    if n < 4:
        return [(0, n)]
    ref = max(len(ln.strip()) for ln in lines)
    if ref < 30:
        return [(0, n)]
    cuts = [0]
    for i in range(n - 1):
        cur = lines[i].strip()
        nxt = lines[i + 1].strip()
        if len(cur) < 8 or len(cur) > 0.65 * ref:
            continue
        if not SHORT_LINE_RE.search(cur):
            continue
        if not NEXT_START_RE.match(nxt):
            continue
        cuts.append(i + 1)
    cuts.append(n)
    return [(cuts[k], cuts[k + 1]) for k in range(len(cuts) - 1) if cuts[k + 1] > cuts[k]]


def segment(text):
    if not text.strip():
        raise RTError('source text is empty')
    pages = []
    buf = []
    cur = 1
    for ln in text.split('\n'):
        m = PAGE_RE.match(ln)
        if m:
            pages.append((cur, buf))
            cur = int(m.group(1) or m.group(2) or m.group(3))
            buf = []
        else:
            buf.append(ln)
    pages.append((cur, buf))
    where = {}
    for pno, plines in pages:
        for ln in plines:
            n = re.sub(r'\s+', ' ', ln.strip())
            if n and len(n) <= 120 and not n.endswith(('.', '!', '?', '。', '！', '？', ':')) and not n.startswith('#'):
                rec = where.setdefault(n, [])
                if pno not in rec:
                    rec.append(pno)
    boiler = set()
    keep_first = set()
    for n, plist in where.items():
        if len(plist) >= 2:
            if HEADING_NUM_RE.match(n) or CAPTION_RE.match(n):
                keep_first.add(n)
            else:
                boiler.add(n)
    words = _doc_words([ln for _, plines in pages for ln in plines])
    blocks = []
    boiler_removed = []
    kept_once = set()
    cur_block = None

    def flush():
        nonlocal cur_block
        if cur_block and any(x.strip() for x in cur_block['lines']):
            blocks.append(cur_block)
        cur_block = None

    for pno, plines in pages:
        for ln in plines:
            s = ln.strip()
            n = re.sub(r'\s+', ' ', s)
            if n in boiler or (n in keep_first and n in kept_once):
                if n not in boiler_removed:
                    boiler_removed.append(n)
                flush()
                continue
            if n in keep_first:
                kept_once.add(n)
            if not s:
                flush()
                continue
            hm = HEADING_MD_RE.match(s)
            if hm:
                flush()
                blocks.append({'kind': 'heading', 'lines': [hm.group(2)], 'line_pages': [pno], 'page_start': pno, 'page_end': pno})
                continue
            if CAPTION_RE.match(s):
                flush()
                cur_block = {'kind': 'caption', 'lines': [s], 'line_pages': [pno], 'page_start': pno, 'page_end': pno}
                continue
            if cur_block is None and HEADING_NUM_RE.match(s):
                blocks.append({'kind': 'heading', 'lines': [s], 'line_pages': [pno], 'page_start': pno, 'page_end': pno})
                continue
            if cur_block is None:
                cur_block = {'kind': 'body', 'lines': [], 'line_pages': [], 'page_start': pno, 'page_end': pno}
            cur_block['lines'].append(s)
            cur_block['line_pages'].append(pno)
            cur_block['page_end'] = pno
    flush()
    paras = []
    section = ''
    dehy_total = 0
    for b in blocks:
        lines = b['lines']
        line_pages = b.get('line_pages') or [b['page_start']] * len(lines)
        ranges = _split_body_lines(lines) if b['kind'] == 'body' else [(0, len(lines))]
        for a, z in ranges:
            if len(paras) >= MAX_PARAGRAPHS:
                raise RTError('source has more than %d paragraphs; split the document first' % MAX_PARAGRAPHS)
            body, dehy = _join_lines(lines[a:z], words)
            dehy_total += dehy
            if not body:
                continue
            if b['kind'] == 'heading':
                section = body
            paras.append({
                'id': 'P%03d' % (len(paras) + 1),
                'kind': b['kind'],
                'section': body if b['kind'] == 'heading' else section,
                'page': line_pages[a],
                'pages': [line_pages[a], line_pages[z - 1]],
                'text': body,
            })
    if not paras:
        raise RTError('no paragraphs found in source text')
    content_pages = sorted({pno for pno, plines in pages if any(x.strip() for x in plines)})
    return {
        'paragraphs': paras,
        'boilerplate_removed': sorted(boiler_removed),
        'dehyphenated': dehy_total,
        'pages': len(content_pages) if content_pages else 1,
    }


DRAFT_MARK_RE = re.compile(r'^\[(P\d{3,})\]\s*(.*)$')


def _join_draft(lines):
    out = ''
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
        elif is_cjk(out[-1]) and is_cjk(ln[0]):
            out += ln
        else:
            out += ' ' + ln
    return out


def parse_draft(text):
    text = text or ''
    raw_blocks = []
    cur = None
    for ln in text.split('\n'):
        s = ln.strip()
        m = DRAFT_MARK_RE.match(s)
        if m:
            if cur is not None:
                raw_blocks.append(cur)
            cur = {'claim': m.group(1), 'lines': [m.group(2)] if m.group(2) else []}
            continue
        if not s:
            if cur is not None:
                raw_blocks.append(cur)
                cur = None
            continue
        if cur is None:
            cur = {'claim': None, 'lines': []}
        cur['lines'].append(s)
    if cur is not None:
        raw_blocks.append(cur)
    blocks = []
    used = set()
    for rb in raw_blocks:
        body = _join_draft(rb['lines'])
        if not body:
            continue
        bid = rb['claim'] or ('D%03d' % (len(blocks) + 1))
        if bid in used:
            bid = 'D%03d' % (len(blocks) + 1)
        while bid in used:
            bid += 'x'
        used.add(bid)
        blocks.append({'id': bid, 'claim': rb['claim'], 'text': body})
        if len(blocks) >= MAX_PARAGRAPHS:
            raise RTError('draft has more than %d paragraphs; split the document first' % MAX_PARAGRAPHS)
    return blocks


def _as_bool(value):
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'y')
    return bool(value)


def _str_list(value):
    '''Accept one string or a list of strings; ignore empty and non-scalar values.'''
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [str(a).strip() for a in value if isinstance(a, (str, int, float)) and str(a).strip()]


SOURCE_KEYS = ('source', 'term', 'source_term', 'sourceTerm', 'en', 'english', 'src', 'original')
TARGET_KEYS = ('target', 'translation', 'target_term', 'targetTerm', 'zh', 'chinese', 'tgt', 'rendering')
ALIAS_KEYS = ('aliases', 'alias', 'variants', 'variant', 'alternatives', 'alternative', 'forms')
FORBID_KEYS = ('forbidden', 'forbid', 'banned', 'avoid', 'deprecated', 'rejected')


def _pick(entry, keys, default=''):
    for key in keys:
        if key in entry and entry[key] not in (None, ''):
            return entry[key]
    return default


def _glossary_terms(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        if 'terms' in obj:
            return obj['terms']
        if 'glossary' in obj:
            inner = obj['glossary']
            if isinstance(inner, dict) and 'terms' in inner:
                return inner['terms']
            return _glossary_terms(inner)
        if obj and all(isinstance(v, str) for v in obj.values()):
            return [{'source': k, 'target': v} for k, v in obj.items()]
        if obj and all(isinstance(v, dict) for v in obj.values()):
            rows = []
            for k, v in obj.items():
                item = dict(v)
                item.setdefault('source', k)
                rows.append(item)
            return rows
    return None


def parse_glossary(obj):
    errors = []
    terms = _glossary_terms(obj)
    if not isinstance(terms, list):
        raise RTError('glossary must be a JSON list of term objects, a {source: target} mapping or an object with a terms list')
    entries = []
    seen = {}
    for i, t in enumerate(terms):
        if isinstance(t, (list, tuple)) and len(t) >= 2:
            t = {'source': t[0], 'target': t[1]}
        if not isinstance(t, dict):
            errors.append('entry #%d: expected an object with source and target' % (i + 1))
            continue
        src = str(_pick(t, SOURCE_KEYS)).strip()
        tgt = str(_pick(t, TARGET_KEYS)).strip()
        if not src or not tgt:
            errors.append('entry #%d: missing non-empty source or target' % (i + 1))
            continue
        key = src.lower()
        if key in seen:
            errors.append('entry #%d: duplicate source %r (first defined at entry #%d)' % (i + 1, src, seen[key]))
            continue
        seen[key] = i + 1
        entries.append({
            'source': src,
            'target': tgt,
            'aliases': _str_list(_pick(t, ALIAS_KEYS, [])),
            'forbidden': _str_list(_pick(t, FORBID_KEYS, [])),
            'case_sensitive': _as_bool(_pick(t, ('case_sensitive', 'caseSensitive'), False)),
            'note': str(t.get('note', '')),
        })
    entries.sort(key=lambda e: (-len(e['source']), e['source'].lower()))
    for pos, e in enumerate(entries, 1):
        e['index'] = pos
    return entries, errors


def term_pattern(term, case_sensitive=False):
    pat = re.escape(term)
    if re.match(r'[A-Za-z0-9]', term[0]):
        pat = r'(?<![A-Za-z0-9])' + pat
    if re.match(r'[A-Za-z0-9]', term[-1]):
        pat = pat + r'(?![A-Za-z0-9])'
    return re.compile(pat, 0 if case_sensitive else re.I)


def find_terms(text, entries):
    '''Return {entry index: [(start, end), ...]}; entries must be longest-first.'''
    occupied = []
    hits = {}
    for e in entries:
        spans = []
        for surface in [e['source']] + e['aliases']:
            for m in term_pattern(surface, e['case_sensitive']).finditer(text):
                a, b = m.span()
                if any(not (b <= x or a >= y) for x, y in occupied):
                    continue
                if any(not (b <= x or a >= y) for x, y in spans):
                    continue
                spans.append((a, b))
        if spans:
            occupied.extend(spans)
            hits[e['index']] = sorted(spans)
    return hits


FULLWIDTH = str.maketrans('０１２３４５６７８９％＋－．，（）［］', '0123456789%+-.,()[]')
MATH_RE = re.compile(r'\$\$[^$]+\$\$|\$[^$]+\$|\\\([^)]{1,200}\\\)|\\\[[^\]]{1,200}\\\]')
CITE_BRACKET_RE = re.compile(r'[\[［]\s*\d+(?:\s*[-–—,，]\s*\d+)*\s*[\]］]')
CITE_ETAL_RE = re.compile(r'\b([A-Z][A-Za-z-]+)\s*(?:et\s+al\.?|等人?)\s*[（(]?\s*(\d{4})\s*[）)]?|\b([A-Z][A-Za-z-]+)\s*[（(]\s*(\d{4})\s*[）)]')
NUM_REF = r'[（(]?\s*([A-Z](?:\d+[A-Za-z]?)?(?![A-Za-z0-9])|\d+(?:\.\d+)?[A-Za-z]?)\s*[）)]?'
TABLE_STOP = ''.join('(?<!%s)' % c for c in '代列发外仪报表课电水间程')
EQ_STOP = ''.join('(?<!%s)' % c for c in '方模正形仪试格样')
FIG_STOP = ''.join('(?<!%s)' % c for c in '意试地')
REF_RE = re.compile(
    r'\b(Figs?|Figures?|Tables?|Tabs?|Eqs?|Equations?|Sections?|Secs?|Appendices|Appendix)\b\.?\s*' + NUM_REF +
    r'|' + TABLE_STOP + r'表\s*' + NUM_REF +
    r'|' + EQ_STOP + r'式\s*' + NUM_REF +
    r'|(?:(?<=示意)|' + FIG_STOP + r')图\s*' + NUM_REF +
    r'|方程\s*' + NUM_REF +
    r'|公式\s*' + NUM_REF +
    r'|附录\s*' + NUM_REF +
    r'|第\s*(\d+(?:\.\d+)?)\s*节'
)
ACRONYM_RE = re.compile(r'\b[A-Z]{2,}[A-Za-z0-9]*(?:[-/][A-Z0-9]+)*\b')
NUMBER_RE = re.compile(r'(?:^|(?<=[\s(（,;:–—~\-。；：、，]))([-−+＋－]?\d+(?:(?:[.,．]\d+)|(?:，\d{3}(?!\d)))*)(?:\s*([%％‰]))?')
ROMAN = {'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI', 'XVII', 'XVIII', 'XIX', 'XX'}
REF_KIND = {'fig': 'fig', 'figs': 'fig', 'figure': 'fig', 'figures': 'fig', 'table': 'table', 'tables': 'table', 'tab': 'table', 'tabs': 'table', 'eq': 'eq', 'eqs': 'eq', 'equation': 'eq', 'equations': 'eq', 'section': 'sec', 'sections': 'sec', 'sec': 'sec', 'secs': 'sec', 'appendix': 'app', 'appendices': 'app', '图': 'fig', '表': 'table', '式': 'eq', '方程': 'eq', '公式': 'eq', '附录': 'app'}


def norm_number(tok):
    t = tok.translate(FULLWIDTH).replace('−', '-').replace(' ', '').lstrip('+')
    t = re.sub(r'(?<=\d),(?=\d{3}(?!\d))', '', t)
    t = t.replace(',', '.')
    return t


def _cite_bracket(m):
    inner = m.group(0).translate(FULLWIDTH)[1:-1]
    parts = []
    for piece in re.split(r'[,，]', inner):
        piece = piece.strip()
        rm = re.match(r'(\d+)\s*[-–—]\s*(\d+)$', piece)
        if rm:
            parts.append('%s-%s' % (rm.group(1), rm.group(2)))
        elif piece.isdigit():
            parts.append(str(int(piece)))
    return 'cite:' + ','.join(parts) if parts else ''


def _cite_etal(m):
    name = m.group(1) or m.group(3)
    year = m.group(2) or m.group(4)
    return 'etal:%s:%s' % (name.lower(), year)


def _ref_token(m):
    g = m.groups()
    if g[0]:
        kind = REF_KIND.get(g[0].lower(), 'ref')
        num = g[1]
    elif g[2]:
        kind, num = 'table', g[2]
    elif g[3]:
        kind, num = 'eq', g[3]
    elif g[4]:
        kind, num = 'fig', g[4]
    elif g[5] or g[6]:
        kind, num = 'eq', g[5] or g[6]
    elif g[7]:
        kind, num = 'app', g[7]
    else:
        kind, num = 'sec', g[8]
    return '%s:%s' % (kind, num.lower())


def extract_spans(text):
    chars = list(text)

    def mask(a, b):
        for k in range(a, b):
            chars[k] = ' '

    out = {'math': [], 'citations': [], 'refs': [], 'acronyms': [], 'numbers': []}

    def take(pattern, bucket, fn):
        current = ''.join(chars)
        for m in pattern.finditer(current):
            val = fn(m)
            if val:
                bucket.append(val)
            mask(m.start(), m.end())

    take(MATH_RE, out['math'], lambda m: re.sub(r'\s+', '', m.group(0)))
    take(CITE_BRACKET_RE, out['citations'], _cite_bracket)
    take(CITE_ETAL_RE, out['citations'], _cite_etal)
    take(REF_RE, out['refs'], _ref_token)
    take(ACRONYM_RE, out['acronyms'], lambda m: None if m.group(0).upper() in ROMAN else m.group(0))
    take(NUMBER_RE, out['numbers'], lambda m: norm_number(m.group(1) + (m.group(2) or '')))
    return {k: Counter(v) for k, v in out.items()}


NEG_EN_RE = re.compile(r'\b(?:not|no|never|neither|nor|without|cannot|can\'t|doesn\'t|don\'t|didn\'t|isn\'t|aren\'t|wasn\'t|weren\'t|unable|fail(?:s|ed)?\s+to|lack(?:s|ed)?|absent)\b', re.I)
HEDGE_EN_RE = re.compile(r'\b(?:may|might|could|possibly|probably|likely|unlikely|suggests?|suggested|seems?\s+to|appears?\s+to|appeared\s+to|potentially|presumably|tends?\s+to|tended\s+to|approximately|roughly|partially|partly)\b', re.I)
NEG_ZH_DROP_RE = re.compile(r'不得不|无论|无疑|非常|非但|不同|不仅|不但|不只|不管|不乏|不亚于')
NEG_ZH_RE = re.compile(r'并未|尚未|并非|无法|不能|不会|不要|不得|不需|无需|无须|未见|没有|缺乏|缺失|未|无|没|不|非|否|勿')
HEDGE_ZH_RE = re.compile(r'可能|或许|也许|大概|大致|大约|约为|左右|提示|表明|似乎|看似|倾向|有望|潜在|推测|估计|近似|初步')


def cue_counts(text, lang):
    if lang == 'zh':
        t = NEG_ZH_DROP_RE.sub('', text)
        return len(NEG_ZH_RE.findall(t)), len(HEDGE_ZH_RE.findall(text))
    t = re.sub(r'\bnot\s+only\b', ' ', text, flags=re.I)
    return len(NEG_EN_RE.findall(t)), len(HEDGE_EN_RE.findall(t))


TERM_STOPWORDS = {
    'a', 'an', 'the', 'and', 'or', 'but', 'nor', 'of', 'for', 'in', 'on', 'at', 'to', 'by', 'with', 'from',
    'into', 'onto', 'over', 'under', 'as', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 'this', 'that',
    'these', 'those', 'it', 'its', 'their', 'there', 'here', 'we', 'our', 'they', 'them', 'his', 'her', 'not',
    'no', 'than', 'then', 'also', 'such', 'can', 'may', 'might', 'will', 'would', 'could', 'should', 'has',
    'have', 'had', 'do', 'does', 'did', 'more', 'most', 'less', 'least', 'between', 'among', 'using', 'used',
    'use', 'via', 'per', 'each', 'all', 'any', 'both', 'other', 'others', 'same', 'only', 'very', 'which',
    'who', 'whom', 'when', 'where', 'while', 'because', 'however', 'therefore', 'thus', 'et', 'al', 'fig',
    'figs', 'figure', 'table', 'eq', 'eqs', 'section', 'one', 'two', 'three', 'first', 'second', 'third',
    'new', 'well', 'high', 'low', 'shown', 'reported', 'measured', 'results', 'result',
}
TERM_CONNECTORS = {'of', 'for', 'in', 'on', 'and', 'or', 'to', 'by', 'with', 'from', 'at', 'as', 'the', 'a', 'an'}
WORD_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*")
ACRONYM_DEF_RE = re.compile(r'([A-Z][A-Za-z0-9-]*(?:\s+(?:[A-Za-z0-9-]+|of|for|and|the)){0,8})\s*\(\s*([A-Z][A-Za-z0-9-]{1,})\s*\)')


def _acronym_matches(expansion, acronym):
    initials = ''.join(w[0].upper() for w in re.findall(r'[A-Za-z0-9]+', expansion) if w[:1].isalpha())
    core = re.sub(r'[^A-Z]', '', acronym)
    if len(core) < 2 or len(core) > len(initials):
        return False
    it = iter(initials)
    return all(ch in it for ch in core)


def suggest_terms(text, min_count=2, max_terms=60):
    '''Extract candidate glossary terms (targets left empty) deterministically from an English source.'''
    min_count = max(1, int(min_count))
    max_terms = max(1, int(max_terms))
    doc = segment(text)
    paras = doc['paragraphs']
    counts = {}
    for p in paras:
        tokens = [t for t in WORD_TOKEN_RE.findall(p['text']) if len(t) > 1]
        lower = [t.lower() for t in tokens]
        n = len(tokens)
        for size in (1, 2, 3, 4):
            for i in range(0, n - size + 1):
                keys = lower[i:i + size]
                if keys[0] in TERM_STOPWORDS or keys[-1] in TERM_STOPWORDS:
                    continue
                if any((k in TERM_STOPWORDS and k not in TERM_CONNECTORS) for k in keys[1:-1]):
                    continue
                if size == 1 and any(ch.isdigit() for ch in keys[0]):
                    continue
                key = ' '.join(keys)
                rec = counts.get(key)
                if rec is None:
                    rec = {'source': ' '.join(tokens[i:i + size]), 'count': 0, 'size': size, 'paras': []}
                    counts[key] = rec
                rec['count'] += 1
                if p['id'] not in rec['paras']:
                    rec['paras'].append(p['id'])
    candidates = {}
    for key, rec in counts.items():
        src = rec['source']
        keep = rec['count'] >= min_count
        if rec['size'] == 1:
            stylised = any(ch.isupper() for ch in src[1:]) or '-' in src or '/' in src
            keep = (rec['count'] >= min_count + 1) or (stylised and rec['count'] >= 1)
        if keep:
            candidates[key] = {'source': src, 'kind': 'phrase' if rec['size'] > 1 else 'word', 'occurrences': rec['count'], 'paragraphs': list(rec['paras']), 'note': ''}
    expansions = {}
    for m in ACRONYM_DEF_RE.finditer(text):
        expansion, acr = m.group(1).strip(), m.group(2).strip()
        if _acronym_matches(expansion, acr):
            expansions.setdefault(acr, expansion)
    clean_text = '\n'.join(ln for ln in text.split('\n') if not PAGE_RE.match(ln))
    spans = extract_spans(clean_text)
    for acr, cnt in spans['acronyms'].items():
        key = acr.lower()
        if key in candidates:
            candidates[key]['kind'] = 'acronym'
        else:
            paras_hit = [p['id'] for p in paras if term_pattern(acr, False).search(p['text'])]
            candidates[key] = {'source': acr, 'kind': 'acronym', 'occurrences': cnt, 'paragraphs': paras_hit, 'note': ''}
        note = expansions.get(acr) or expansions.get(acr.upper())
        if note:
            candidates[key]['note'] = 'source expansion: %s' % note
    terms = []
    def _rank(key):
        size = len(key.split(' '))
        score = candidates[key]['occurrences'] * (1.0 + 0.4 * (size - 1))
        return (-score, -size, key)

    for key in sorted(candidates, key=_rank):
        rec = dict(candidates[key])
        rec['target'] = ''
        rec['aliases'] = []
        rec['forbidden'] = []
        terms.append(rec)
    terms = terms[:max_terms]
    return {
        'schema': 'reading-translate.glossary-suggestions/1',
        'notice': 'Candidate terms extracted deterministically from the source with empty targets. Fill each target (or delete the entry) before using this file as glossary.json; candidates are prompts for the translator, not domain advice.',
        'min_count': min_count,
        'candidate_count': len(terms),
        'terms': terms,
    }


def render_worksheet(doc, entries, case_id=None):
    '''Render a per-paragraph translation worksheet with locked terms and protected spans.'''
    lines = ['# Translation worksheet', '']
    meta = ['Paragraphs: %d' % len(doc['paragraphs']), 'Pages: %d' % doc['pages'], 'Glossary entries: %d' % len(entries)]
    if case_id:
        meta.insert(0, 'Case: %s' % case_id)
    lines.append('- ' + ' | '.join(meta))
    lines.append('- Fill one draft block per paragraph, keep the [Pxxx] marker at the start of each block, preserve every protected span and use each locked term target exactly.')
    lines.append('')
    for p in doc['paragraphs']:
        lines.append('## %s [%s] page %s - %s' % (p['id'], p['kind'], p['page'], p['section'] or '(no section)'))
        lines.append('')
        lines.append('Source: %s' % p['text'])
        lines.append('')
        hits = find_terms(p['text'], entries)
        if hits:
            req = ', '.join('%s -> %s' % (entries[i - 1]['source'], entries[i - 1]['target']) for i in sorted(hits))
            lines.append('Locked terms: %s' % req)
        spans = extract_spans(p['text'])
        parts = []
        for key in ('numbers', 'citations', 'math', 'refs', 'acronyms'):
            vals = sorted(spans[key])
            if vals:
                parts.append('%s: %s' % (key, '; '.join(vals)))
        if parts:
            lines.append('Protected spans: %s' % ' | '.join(parts))
        lines.append('')
    return '\n'.join(lines) + '\n'


def render_draft_skeleton(doc):
    '''Empty draft blocks with [Pxxx] markers, ready for the translator to fill.'''
    return '\n\n'.join('[%s]' % p['id'] for p in doc['paragraphs']) + '\n'


HEURISTIC_CODES = {'NEG_MISSING', 'NEG_COUNT', 'NEG_EXTRA', 'HEDGE_MISSING', 'HEDGE_COUNT', 'ACRONYM_MISSING', 'ACRONYM_EXTRA', 'LANG_SUSPECT'}
REVIEW_ACTION = {
    'alignment': 'Re-check paragraph order; restore the missing paragraph or remove the extra block.',
    'term': 'Apply the locked glossary target, or record an approved exception with evidence.',
    'numbers': 'Correct the numeral against the source quote.',
    'citations': 'Restore or correct the citation marker; keep numbering identical to the source.',
    'math': 'Reproduce the inline formula verbatim, including symbols, inside $...$.',
    'refs': 'Correct the figure/table/equation number to match the source.',
    'acronyms': 'Keep the source acronym at first use or record a justified rendering.',
    'negation': 'Re-read the source clause manually; confirm negation scope and count.',
    'hedging': 'Re-read the source clause manually; confirm modality and claim strength.',
    'language': 'Check whether the paragraph was left untranslated or written in another language.',
    'glossary': 'Fix the glossary entry before trusting term checks.',
}


def _snippet(text, needle, width=30):
    if not text:
        return ''
    idx = text.find(needle) if needle else -1
    if idx < 0 and needle:
        for piece in re.findall(r'[-−+]?\d+(?:\.\d+)?|[A-Za-z]{2,}', needle):
            idx = text.find(piece)
            if idx >= 0:
                needle = piece
                break
    if idx < 0:
        return text[:width * 2].strip()
    start = max(0, idx - width)
    end = min(len(text), idx + len(needle) + width)
    return ('…' if start > 0 else '') + text[start:end].strip() + ('…' if end < len(text) else '')


def _issue(paragraph, code, severity, category, detail, s_quote='', t_quote=''):
    return {'id': '', 'paragraph': paragraph, 'code': code, 'severity': severity, 'category': category, 'detail': detail, 'evidence': {'source': s_quote, 'target': t_quote}}


def _first_cue_snippet(text, pattern):
    m = pattern.search(text)
    return _snippet(text, m.group(0)) if m else ''


def check_pair(src_para, tgt_text, entries, by_index):
    '''Compare one aligned source/translation pair.

    Returns (issues, spans_summary, term_rows).
    '''
    pid = src_para['id']
    src = src_para['text']
    issues = []
    ss = extract_spans(src)
    ts = extract_spans(tgt_text)
    cfg = (
        ('numbers', 'NUM_MISSING', 'NUM_EXTRA', 'error', 'warn', 'number'),
        ('citations', 'CITE_MISSING', 'CITE_EXTRA', 'error', 'warn', 'citation'),
        ('math', 'MATH_MISSING', 'MATH_EXTRA', 'error', 'warn', 'math'),
        ('refs', 'REF_MISSING', 'REF_EXTRA', 'error', 'warn', 'figure/table/equation reference'),
        ('acronyms', 'ACRONYM_MISSING', 'ACRONYM_EXTRA', 'warn', 'info', 'acronym'),
    )
    for key, mcode, ecode, msev, esev, label in cfg:
        for val in sorted(ss[key]):
            diff = ss[key][val] - ts[key].get(val, 0)
            if diff > 0:
                issues.append(_issue(pid, mcode, msev, key, '%s %r occurs %dx in source but %dx in translation' % (label, val, ss[key][val], ts[key].get(val, 0)), _snippet(src, val), _snippet(tgt_text, val)))
        for val in sorted(ts[key]):
            diff = ts[key][val] - ss[key].get(val, 0)
            if diff > 0:
                issues.append(_issue(pid, ecode, esev, key, '%s %r occurs %dx in translation but %dx in source' % (label, val, ts[key][val], ss[key].get(val, 0)), _snippet(src, val), _snippet(tgt_text, val)))
    hits = find_terms(src, entries)
    term_rows = []
    for idx in sorted(hits):
        e = by_index[idx]
        ok = e['target'] in tgt_text
        bad = [v for v in e['forbidden'] if v in tgt_text]
        term_rows.append({'source': e['source'], 'target': e['target'], 'occurrences': len(hits[idx]), 'ok': ok, 'forbidden_found': bad})
        if not ok:
            issues.append(_issue(pid, 'TERM_MISSING', 'error', 'term', 'locked term %r must render as %r in this paragraph' % (e['source'], e['target']), _snippet(src, e['source']), _snippet(tgt_text, '')))
        for v in bad:
            issues.append(_issue(pid, 'TERM_VARIANT', 'error', 'term', 'forbidden variant %r used for %r (locked target: %r)' % (v, e['source'], e['target']), _snippet(src, e['source']), _snippet(tgt_text, v)))
    compact = re.sub(r'\s+', '', tgt_text)
    ratio = cjk_ratio(tgt_text)
    if len(compact) >= 20 and ratio < 0.10:
        issues.append(_issue(pid, 'LANG_SUSPECT', 'warn', 'language', 'translation paragraph has CJK ratio %.2f (< 0.10); check it is not copied source or another language' % ratio, _snippet(src, ''), _snippet(tgt_text, '')))
    s_neg, s_hedge = cue_counts(src, 'en')
    t_neg, t_hedge = cue_counts(tgt_text, 'zh')
    if s_neg > 0 and t_neg == 0:
        issues.append(_issue(pid, 'NEG_MISSING', 'error', 'negation', 'source has %d negation cue(s), translation has none' % s_neg, _first_cue_snippet(src, NEG_EN_RE), _snippet(tgt_text, '')))
    elif s_neg - t_neg >= 1:
        issues.append(_issue(pid, 'NEG_COUNT', 'warn', 'negation', 'source has %d negation cue(s), translation has %d; verify every negation is rendered' % (s_neg, t_neg), _first_cue_snippet(src, NEG_EN_RE), _snippet(tgt_text, '')))
    elif t_neg - s_neg >= 2:
        issues.append(_issue(pid, 'NEG_EXTRA', 'info', 'negation', 'translation has %d negation cue(s) vs %d in source' % (t_neg, s_neg), '', _snippet(tgt_text, '')))
    if s_hedge > 0 and t_hedge == 0:
        issues.append(_issue(pid, 'HEDGE_MISSING', 'warn', 'hedging', 'source has %d hedging cue(s) (may/might/suggest/...), translation has none' % s_hedge, _first_cue_snippet(src, HEDGE_EN_RE), _snippet(tgt_text, '')))
    elif s_hedge - t_hedge >= 2:
        issues.append(_issue(pid, 'HEDGE_COUNT', 'info', 'hedging', 'source has %d hedging cue(s), translation has %d' % (s_hedge, t_hedge), _first_cue_snippet(src, HEDGE_EN_RE), _snippet(tgt_text, '')))
    spans_summary = {}
    for key in ('numbers', 'citations', 'math', 'refs', 'acronyms'):
        spans_summary[key] = {
            'source_total': sum(ss[key].values()),
            'translation_total': sum(ts[key].values()),
            'preserved': sum(min(v, ts[key].get(k, 0)) for k, v in ss[key].items()),
        }
    return issues, spans_summary, term_rows


def anchor_set(text, entries, side):
    sp = extract_spans(text)
    out = set()
    for key in ('numbers', 'citations', 'math', 'refs', 'acronyms'):
        for val in sp[key]:
            out.add(key + ':' + val)
    if side == 'source':
        for idx in find_terms(text, entries):
            out.add('term:' + entries[idx - 1]['source'].lower())
    else:
        for e in entries:
            if e['target'] in text:
                out.add('term:' + e['source'].lower())
    return out


GAP_PENALTY = -0.45
MATCH_BASE = -1.0
MATCH_WEIGHT = 2.0


def align_blocks(src_paras, draft_blocks, entries):
    '''Anchor-weighted dynamic-programming alignment with context gap filling.'''
    a_sets = [anchor_set(p['text'], entries, 'source') for p in src_paras]
    b_sets = [anchor_set(b['text'], entries, 'draft') for b in draft_blocks]
    n, m = len(a_sets), len(b_sets)
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    bt = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + GAP_PENALTY
        bt[i][0] = 1
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1] + GAP_PENALTY
        bt[0][j] = 2
    def pair_score(i, j):
        inter = len(a_sets[i] & b_sets[j])
        diff = len(a_sets[i] ^ b_sets[j])
        return MATCH_WEIGHT * inter - 1.0 - 0.5 * diff

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            diag = dp[i - 1][j - 1] + pair_score(i - 1, j - 1)
            up = dp[i - 1][j] + GAP_PENALTY
            left = dp[i][j - 1] + GAP_PENALTY
            dp[i][j] = max(diag, up, left)
    path = []
    i, j = n, m
    while i > 0 or j > 0:
        diag = dp[i - 1][j - 1] + pair_score(i - 1, j - 1) if i > 0 and j > 0 else -1e9
        up = dp[i - 1][j] + GAP_PENALTY if i > 0 else -1e9
        left = dp[i][j - 1] + GAP_PENALTY if j > 0 else -1e9
        best = max(diag, up, left)
        if j > 0 and abs(left - best) <= 1e-9:
            path.append((None, j - 1))
            j -= 1
        elif i > 0 and abs(up - best) <= 1e-9:
            path.append((i - 1, None))
            i -= 1
        else:
            path.append((i - 1, j - 1))
            i -= 1
            j -= 1
    path.reverse()
    records = []
    pending_s = []
    pending_d = []

    def seal_pending():
        k = min(len(pending_s), len(pending_d))
        for t in range(k):
            records.append({'src': pending_s[t], 'draft': pending_d[t], 'shared': 0, 'method': 'context_order'})
        for s in pending_s[k:]:
            records.append({'src': s, 'draft': None, 'shared': 0, 'method': 'unmatched'})
        for d in pending_d[k:]:
            records.append({'src': None, 'draft': d, 'shared': 0, 'method': 'unmatched'})
        pending_s.clear()
        pending_d.clear()

    for si, dj in path:
        if si is not None and dj is not None:
            seal_pending()
            records.append({'src': si, 'draft': dj, 'shared': len(a_sets[si] & b_sets[dj]), 'method': 'anchors'})
        elif si is not None:
            pending_s.append(si)
        else:
            pending_d.append(dj)
    seal_pending()
    return records


def paragraph_basis(row):
    """Deterministic one-line translation basis for a result paragraph row."""
    if not row.get('draft_id'):
        return 'no aligned draft block: target left empty and no content fabricated; listed in uncertainty.human_review'
    method = row.get('alignment', '')
    shared = row.get('shared_anchors', 0)
    parts = ['%s alignment with %d shared anchor%s (confidence %s)' % (method, shared, '' if shared == 1 else 's', row.get('confidence'))]
    terms = row.get('terms') or []
    if terms:
        used = ['%s -> %s' % (t.get('source'), t.get('target')) for t in terms if t.get('ok')]
        missing = ['%s -> %s' % (t.get('source'), t.get('target')) for t in terms if not t.get('ok')]
        parts.append('locked terms %d/%d rendered' % (len(used), len(terms)))
        if used:
            parts.append('applied ' + '; '.join(used))
        if missing:
            parts.append('missing ' + '; '.join(missing))
    spans = row.get('spans') or {}
    tot_s = 0
    tot_p = 0
    cats = []
    for key in sorted(spans):
        val = spans[key]
        if not isinstance(val, dict):
            continue
        s_total = val.get('source_total', 0) or 0
        s_keep = val.get('preserved', 0) or 0
        tot_s += s_total
        tot_p += s_keep
        if s_total:
            cats.append('%s %d/%d' % (key, s_keep, s_total))
    if tot_s:
        parts.append('protected spans %d/%d preserved (%s)' % (tot_p, tot_s, ', '.join(cats)))
    codes = row.get('issues') or []
    if codes:
        parts.append('issue codes: ' + ', '.join(str(c) for c in codes))
    else:
        parts.append('no rule violations detected')
    return '; '.join(parts)


def audit(source_text, draft_text, glossary_obj, case_id=None):
    src_doc = segment(source_text)
    entries, gerrs = parse_glossary(glossary_obj)
    by_index = {e['index']: e for e in entries}
    src_paras = src_doc['paragraphs']
    draft_blocks = parse_draft(draft_text)
    src_term_hits = {p['id']: find_terms(p['text'], entries) for p in src_paras}
    issues = []
    for msg in gerrs:
        issues.append(_issue('G', 'GLOSSARY_ERROR', 'error', 'glossary', msg))
    if not entries:
        issues.append(_issue('G', 'GLOSSARY_EMPTY', 'warn', 'glossary', 'glossary has no usable entries; term locking is disabled'))
    seen = {}
    for p in src_paras:
        key = re.sub(r'\s+', ' ', p['text']).strip().lower()
        if key in seen:
            issues.append(_issue(p['id'], 'DUPLICATE_SOURCE', 'info', 'alignment', 'source text repeats paragraph %s' % seen[key]))
        else:
            seen[key] = p['id']
    draft_dup = {}
    dseen = {}
    for j, b in enumerate(draft_blocks):
        key = re.sub(r'\s+', ' ', b['text']).strip()
        if key in dseen:
            draft_dup[j] = dseen[key]
        else:
            dseen[key] = b['id']
    records = align_blocks(src_paras, draft_blocks, entries)
    paragraphs = []
    untranslated = []
    extra = []
    extra_blocks = []
    term_untranslated = {}
    total_src = 0
    total_pres = 0
    cat_totals = {}
    req = 0
    ok_terms = 0
    for rec in records:
        si, dj = rec['src'], rec['draft']
        if si is not None and dj is None:
            p = src_paras[si]
            untranslated.append(p['id'])
            issues.append(_issue(p['id'], 'UNTRANSLATED', 'error', 'alignment', 'source paragraph has no aligned draft block (dropped or merged in translation)', _snippet(p['text'], ''), ''))
            for idx in src_term_hits[p['id']]:
                term_untranslated.setdefault(entries[idx - 1]['source'], []).append(p['id'])
            row = {'id': p['id'], 'kind': p['kind'], 'section': p['section'], 'page': p['page'], 'draft_id': None, 'alignment': 'unmatched', 'shared_anchors': 0, 'confidence': 0.0, 'source': p['text'], 'target': '', 'spans': {}, 'terms': [], 'issues': ['UNTRANSLATED']}
            row['basis'] = paragraph_basis(row)
            paragraphs.append(row)
            continue
        if si is None and dj is not None:
            b = draft_blocks[dj]
            extra.append(b['id'])
            extra_blocks.append({'id': b['id'], 'text': b['text']})
            issues.append(_issue(b['id'], 'EXTRA_DRAFT', 'error', 'alignment', 'draft block has no corresponding source paragraph (possible duplicate or appended translation)', '', _snippet(b['text'], '')))
            if dj in draft_dup:
                issues.append(_issue(b['id'], 'DUPLICATE_DRAFT', 'warn', 'alignment', 'draft block %s repeats draft block %s' % (b['id'], draft_dup[dj])))
            continue
        p = src_paras[si]
        b = draft_blocks[dj]
        p_issues, spans, term_rows = check_pair(p, b['text'], entries, by_index)
        if dj in draft_dup:
            p_issues.append(_issue(p['id'], 'DUPLICATE_DRAFT', 'warn', 'alignment', 'draft block %s repeats draft block %s' % (b['id'], draft_dup[dj])))
        if b.get('claim') and b['claim'] != p['id']:
            p_issues.append(_issue(p['id'], 'CLAIM_MISMATCH', 'warn', 'alignment', 'draft block %s claims %s but aligns to %s' % (b['id'], b['claim'], p['id'])))
        issues.extend(p_issues)
        for row in term_rows:
            req += 1
            if row['ok']:
                ok_terms += 1
        for key, val in spans.items():
            cat = cat_totals.setdefault(key, {'source_total': 0, 'preserved': 0})
            cat['source_total'] += val['source_total']
            cat['preserved'] += val['preserved']
            total_src += val['source_total']
            total_pres += val['preserved']
        conf = round(min(0.99, 0.5 + 0.1 * rec['shared']), 2) if rec['method'] == 'anchors' else 0.4
        row = {'id': p['id'], 'kind': p['kind'], 'section': p['section'], 'page': p['page'], 'draft_id': b['id'], 'alignment': rec['method'], 'shared_anchors': rec['shared'], 'confidence': conf, 'source': p['text'], 'target': b['text'], 'spans': spans, 'terms': term_rows, 'issues': sorted(x['code'] for x in p_issues)}
        row['basis'] = paragraph_basis(row)
        paragraphs.append(row)
    sev_rank = {'error': 0, 'warn': 1, 'info': 2}
    issues.sort(key=lambda x: (x['paragraph'], sev_rank[x['severity']], x['code'], x['detail']))
    for k, it in enumerate(issues, 1):
        it['id'] = 'I%03d' % k
    sev = Counter(it['severity'] for it in issues)
    human_review = []
    for it in issues:
        if it['severity'] in ('error', 'warn'):
            human_review.append({'issue_id': it['id'], 'paragraph': it['paragraph'], 'code': it['code'], 'severity': it['severity'], 'heuristic': it['code'] in HEURISTIC_CODES, 'action': REVIEW_ACTION.get(it['category'], 'Review against the source.')})
    term_stats = []
    for e in entries:
        rows = []
        for pp in paragraphs:
            for r in pp.get('terms', []):
                if r['source'] == e['source']:
                    rows.append((pp['id'], r['ok']))
        forbidden_hits = []
        for b in draft_blocks:
            for v in e['forbidden']:
                if v in b['text']:
                    forbidden_hits.append({'variant': v, 'draft': b['id']})
        occ = sum(len(src_term_hits[pid].get(e['index'], [])) for pid in src_term_hits)
        term_stats.append({'source': e['source'], 'target': e['target'], 'aliases': e['aliases'], 'forbidden': e['forbidden'], 'note': e['note'], 'occurrences_in_source': occ, 'aligned_paragraphs': [x for x, _ in rows], 'rendered_ok': [x for x, o in rows if o], 'missing': [x for x, o in rows if not o], 'forbidden_hits': forbidden_hits, 'untranslated_paragraphs': term_untranslated.get(e['source'], [])})
    errors = sev.get('error', 0)
    warns = sev.get('warn', 0)
    infos = sev.get('info', 0)
    aligned = sum(1 for pp in paragraphs if pp['draft_id'])
    if not draft_blocks:
        status = 'untranslated'
    elif errors == 0 and not untranslated and not extra:
        status = 'ok'
    else:
        status = 'partial'
    reason = '%d aligned, %d untranslated, %d extra draft, %d errors, %d warnings, %d infos' % (aligned, len(untranslated), len(extra), errors, warns, infos)
    summary = {
        'source_paragraphs': len(src_paras),
        'draft_blocks': len(draft_blocks),
        'aligned_pairs': aligned,
        'anchor_pairs': sum(1 for pp in paragraphs if pp['alignment'] == 'anchors'),
        'context_pairs': sum(1 for pp in paragraphs if pp['alignment'] == 'context_order'),
        'untranslated': len(untranslated),
        'extra_draft': len(extra),
        'issues_total': len(issues),
        'errors': errors,
        'warnings': warns,
        'infos': infos,
        'term_requirements': req,
        'term_ok': ok_terms,
        'term_consistency': round(ok_terms / req, 4) if req else None,
        'protected_spans_source': total_src,
        'protected_spans_preserved': total_pres,
        'protected_recall': round(total_pres / total_src, 4) if total_src else None,
        'protected_by_category': {k: (round(v['preserved'] / v['source_total'], 4) if v['source_total'] else None) for k, v in sorted(cat_totals.items())},
    }
    return {
        'schema': SCHEMA,
        'tool': 'reading-translate',
        'version': TOOL_VERSION,
        'case_id': case_id,
        'status': status,
        'status_reason': reason,
        'source': {'paragraphs': len(src_paras), 'pages': src_doc['pages'], 'boilerplate_removed': src_doc['boilerplate_removed'], 'dehyphenated': src_doc['dehyphenated'], 'cjk_ratio': cjk_ratio(source_text)},
        'draft': {'blocks': len(draft_blocks), 'cjk_ratio': cjk_ratio(draft_text or ''), 'duplicates': [{'draft': draft_blocks[j]['id'], 'repeats': draft_dup[j]} for j in sorted(draft_dup)]},
        'glossary': {'entries': len(entries), 'errors': gerrs, 'terms': term_stats},
        'alignment': {'pairs': [{'source': pp['id'], 'draft': pp['draft_id'], 'method': pp['alignment'], 'shared_anchors': pp['shared_anchors'], 'confidence': pp['confidence']} for pp in paragraphs if pp['draft_id']], 'untranslated': untranslated, 'extra_draft': extra, 'extra_draft_blocks': extra_blocks},
        'paragraphs': paragraphs,
        'issues': issues,
        'human_review': human_review,
        'summary': summary,
    }


def verify(stored, source_text, draft_text, glossary_obj):
    if not isinstance(stored, dict):
        return {'ok': False, 'mismatches': ['report root is not an object'], 'checks': []}
    try:
        computed = audit(source_text, draft_text, glossary_obj, stored.get('case_id'))
    except RTError as exc:
        return {'ok': False, 'mismatches': ['cannot recompute report: %s' % exc], 'checks': []}
    mismatches = []
    for k in sorted(set(stored) | set(computed)):
        if canon(stored.get(k)) != canon(computed.get(k)):
            mismatches.append('top-level field %r differs from recomputation' % k)
    checks = []
    s = stored.get('summary')
    issues = stored.get('issues')
    paras = stored.get('paragraphs')
    if not isinstance(s, dict):
        checks.append('summary is not an object')
        s = {}
    if not isinstance(issues, list):
        checks.append('issues is not a list')
        issues = []
    if not isinstance(paras, list):
        checks.append('paragraphs is not a list')
        paras = []

    def num(key):
        value = s.get(key)
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

    aligned = sum(1 for p in paras if isinstance(p, dict) and p.get('draft_id'))
    if s.get('aligned_pairs') != aligned:
        checks.append('aligned_pairs != paragraphs with draft_id')
    if aligned + num('untranslated') != num('source_paragraphs'):
        checks.append('aligned + untranslated != source_paragraphs')
    if len(paras) != num('source_paragraphs'):
        checks.append('paragraph rows != source_paragraphs')
    if aligned + num('extra_draft') != num('draft_blocks'):
        checks.append('aligned + extra_draft != draft_blocks')
    if s.get('issues_total') != len(issues):
        checks.append('issues_total != len(issues)')
    if num('errors') + num('warnings') + num('infos') != len(issues):
        checks.append('severity counts do not sum to issues_total')
    ids = [it.get('id') for it in issues if isinstance(it, dict)]
    if len(ids) != len(set(ids)):
        checks.append('issue ids are not unique')
    known = {'G'}
    for p in paras:
        if isinstance(p, dict):
            if p.get('id'):
                known.add(p['id'])
            if p.get('draft_id'):
                known.add(p['draft_id'])
    align = stored.get('alignment')
    if isinstance(align, dict):
        for b in align.get('extra_draft_blocks', []) or []:
            if isinstance(b, dict) and b.get('id'):
                known.add(b['id'])
    for it in issues:
        if not isinstance(it, dict):
            checks.append('issue entry is not an object')
            continue
        if it.get('paragraph') not in known:
            checks.append('issue %s points to unknown paragraph %r' % (it.get('id'), it.get('paragraph')))
        if not it.get('code') or it.get('severity') not in ('error', 'warn', 'info'):
            checks.append('issue %s has invalid code or severity' % it.get('id'))
    return {'ok': not mismatches and not checks, 'mismatches': mismatches, 'checks': checks}


def baseline_naive(src_paras, draft_blocks):
    '''Naive baseline: check block count equality and non-empty drafts only.'''
    found = set()
    if len(src_paras) != len(draft_blocks):
        found.add(('DOC', 'COUNT_MISMATCH'))
    for b in draft_blocks:
        if not b['text'].strip():
            found.add((b['id'], 'EMPTY_DRAFT'))
    return sorted(found)


def baseline_index(src_paras, draft_blocks, entries):
    '''Naive baseline: pair paragraphs by position, then apply the same checks.'''
    by_index = {e['index']: e for e in entries}
    found = set()
    for i in range(min(len(src_paras), len(draft_blocks))):
        pair_issues, _, _ = check_pair(src_paras[i], draft_blocks[i]['text'], entries, by_index)
        for it in pair_issues:
            found.add((src_paras[i]['id'], it['code']))
    if len(src_paras) != len(draft_blocks):
        found.add(('DOC', 'COUNT_MISMATCH'))
    return sorted(found)


def eval_issue_sets(pred, truth):
    pred_set = {(p, c) for p, c in pred}
    truth_set = {(t['paragraph'], t['code']) for t in truth}
    hit = pred_set & truth_set
    fp = sorted(pred_set - truth_set)
    fn = sorted(truth_set - pred_set)
    return {
        'truth': len(truth_set),
        'predicted': len(pred_set),
        'matched': len(hit),
        'precision': round(len(hit) / len(pred_set), 4) if pred_set else 0.0,
        'recall': round(len(hit) / len(truth_set), 4) if truth_set else 0.0,
        'false_positives': [list(x) for x in fp],
        'missed': [list(x) for x in fn],
        'matched_list': [list(x) for x in sorted(hit)],
    }


CONTRACT_ALIASES = {
    'paragraphs': ('translation', 'paragraphs'),
    'bilingual': ('translation', 'paragraphs'),
    'bilingual_paragraphs': ('translation', 'paragraphs'),
    'translated_paragraphs': ('translation', 'paragraphs'),
    'paragraph_translations': ('translation', 'paragraphs'),
    'translations': ('translation', 'paragraphs'),
    'aligned_paragraphs': ('translation', 'paragraphs'),
    'paragraph_pairs': ('translation', 'paragraphs'),
    'translation_paragraphs': ('translation', 'paragraphs'),
    'bilingual_pairs': ('translation', 'paragraphs'),
    'parallel_paragraphs': ('translation', 'paragraphs'),
    'translation_pairs': ('translation', 'paragraphs'),
    'glossary': ('translation', 'glossary'),
    'glossary_terms': ('translation', 'glossary'),
    'glossary_table': ('translation', 'glossary'),
    'term_table': ('translation', 'glossary'),
    'terms': ('translation', 'glossary'),
    'glossary_entries': ('translation', 'glossary'),
    'term_glossary': ('translation', 'glossary'),
    'issue_list': ('issues',),
    'problems': ('issues',),
    'uncertainties': ('uncertainty',),
    'human_review': ('uncertainty', 'human_review'),
    'summary': ('evidence', 'summary'),
    'metrics': ('evidence', 'summary'),
    'statistics': ('evidence', 'summary'),
    'alignment': ('evidence', 'alignment'),
    'alignment_pairs': ('evidence', 'alignment'),
    'source_evidence': ('evidence', 'source'),
    'untranslated_paragraphs': ('translation', 'untranslated'),
    'untranslated': ('translation', 'untranslated'),
    'uncertainty_notes': ('uncertainty', 'notes'),
    'evidence_summary': ('evidence', 'summary'),
    'review_items': ('uncertainty', 'human_review'),
}
REPORT_REQUIRED = ('status', 'status_reason', 'paragraphs', 'issues', 'glossary', 'source', 'draft', 'alignment', 'summary', 'human_review')


def _field_present(obj, name):
    cur = obj
    for part in str(name).split('.'):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return True


def _copy_path(obj, parts):
    cur = obj
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return json.loads(json.dumps(cur)), True


def contract_required(obj):
    # normalized list of required output fields declared by a case/result, or None
    contract = obj.get('output_contract') if isinstance(obj, dict) else None
    required = None
    if isinstance(contract, dict):
        required = contract.get('required_fields')
        if required is None:
            required = contract.get('fields')
    elif isinstance(contract, list):
        required = contract
    if required is None and isinstance(obj, dict) and isinstance(obj.get('required_fields'), list):
        required = obj['required_fields']
    if isinstance(required, dict):
        required = list(required.keys())
    if isinstance(required, list):
        return [str(f).strip() for f in required if isinstance(f, str) and f.strip()]
    return None


def build_result(case_obj, report, extra=None):
    if not isinstance(report, dict):
        raise RTError('report must be a JSON object written by the check command')
    missing_report = [k for k in REPORT_REQUIRED if k not in report]
    if missing_report:
        raise RTError('report is missing required field(s): %s; run check before build-result' % ', '.join(missing_report))
    if not isinstance(report['paragraphs'], list) or not isinstance(report['issues'], list) or not isinstance(report['glossary'], dict):
        raise RTError('report paragraphs/issues/glossary fields have unexpected types; re-run check')
    out = json.loads(json.dumps(case_obj)) if isinstance(case_obj, dict) else {}
    cid = report.get('case_id') or out.get('case_id') or out.get('id') or out.get('caseId') or 'unknown-case'
    out['case_id'] = cid
    out['status'] = report['status']
    out['status_reason'] = report['status_reason']
    out['translation'] = {
        'paragraphs': [{'id': p['id'], 'kind': p['kind'], 'section': p['section'], 'page': p['page'], 'draft_id': p['draft_id'], 'alignment': p['alignment'], 'confidence': p['confidence'], 'source': p['source'], 'target': p['target'], 'spans': p.get('spans', {}), 'terms': p.get('terms', []), 'issues': p['issues'], 'basis': p.get('basis') or paragraph_basis(p)} for p in report['paragraphs']],
        'glossary': report['glossary']['terms'],
        'untranslated': report['alignment']['untranslated'],
        'extra_draft': report['alignment']['extra_draft'],
        'extra_draft_blocks': report['alignment']['extra_draft_blocks'],
    }
    out['issues'] = report['issues']
    out['evidence'] = {'source': report['source'], 'draft': report['draft'], 'alignment': report['alignment']['pairs'], 'summary': report['summary']}
    out['uncertainty'] = {
        'human_review': report['human_review'],
        'heuristic_codes': sorted(HEURISTIC_CODES),
        'notes': [
            'Checks cover numbers, citations, inline math, figure/table/equation references, acronyms, locked glossary terms, negation/hedging cues and paragraph coverage.',
            'Negation, hedging, acronym and language flags are heuristic; confirm them against the source sentence before publishing.',
            'Term consistency and protected-span recall are computed over aligned pairs only; untranslated paragraphs are listed separately.',
        ],
    }
    unc_notes = out['uncertainty']['notes']
    if report['status'] != 'ok':
        bits = []
        un = report['alignment'].get('untranslated') or []
        ex = report['alignment'].get('extra_draft') or []
        if un:
            bits.append('%d untranslated source paragraph(s) (%s) keep an empty target; nothing was fabricated for them' % (len(un), ', '.join(un[:20]) + ('...' if len(un) > 20 else '')))
        if ex:
            bits.append('%d extra draft block(s) (%s) match no source paragraph' % (len(ex), ', '.join(ex[:20]) + ('...' if len(ex) > 20 else '')))
        if report['summary'].get('errors'):
            bits.append('%d error-level issue(s) need correction or explicit human review before publishing' % report['summary']['errors'])
        if bits:
            unc_notes.append('status=%s: ' % report['status'] + '; '.join(bits) + '.')
    if not report['glossary'].get('entries'):
        unc_notes.append('glossary has no usable entries: term locking was not applied to this result.')
    if report['glossary'].get('errors'):
        unc_notes.append('%d glossary entry error(s) were reported; fix the glossary and rerun check.' % len(report['glossary']['errors']))
    out['sources'] = {'tool': '%s %s' % (report.get('tool'), report.get('version')), 'schema': report.get('schema'), 'report_status': report.get('status')}
    out['change_log'] = ['build-result: preserved every input case field, then added audit fields (status, translation, issues, evidence, uncertainty).']
    if isinstance(extra, dict):
        for k, v in extra.items():
            out[k] = v
        out['change_log'].append('merged %d extra field(s) from agent-provided JSON' % len(extra))
    required = contract_required(out)
    if required is not None:
        aliased = []
        for field in required:
            if _field_present(out, field):
                continue
            parts = CONTRACT_ALIASES.get(field)
            if not parts:
                continue
            value, ok = _copy_path(out, parts)
            if ok:
                out[field] = value
                aliased.append(field)
        present = [f for f in required if _field_present(out, f)]
        missing = [f for f in required if not _field_present(out, f)]
        out['contract_check'] = {'required_fields': required, 'present': present, 'missing': missing, 'aliased': aliased}
        if aliased:
            out['change_log'].append('filled contract field(s) from documented aliases: %s' % ', '.join(aliased))
        if missing:
            unc = out.get('uncertainty')
            if isinstance(unc, dict) and isinstance(unc.get('notes'), list):
                unc['notes'].append('output_contract required field(s) not produced automatically: %s; add them via --extra if the task asks for them.' % ', '.join(missing))
            out['change_log'].append('output_contract check found missing field(s): %s' % ', '.join(missing))
    return out


def selfcheck_result(result, case_obj=None):
    '''Check a built result.json for contract fields and honest status.'''
    checks = []
    warnings = []
    if not isinstance(result, dict):
        return {'ok': False, 'checks': ['result root is not an object'], 'warnings': [], 'summary': {}}

    def bad(msg):
        checks.append(msg)

    cid = result.get('case_id')
    if not isinstance(cid, str) or not cid.strip():
        bad('case_id is missing or empty')
    if isinstance(case_obj, dict):
        want = case_obj.get('case_id') or case_obj.get('id') or case_obj.get('caseId')
        if want and cid != want:
            bad('case_id %r does not match the case input %r' % (cid, want))
    status = result.get('status')
    if status not in ('ok', 'partial', 'untranslated'):
        bad('status must be ok, partial or untranslated (got %r)' % (status,))
    tr = result.get('translation')
    paras = tr.get('paragraphs') if isinstance(tr, dict) else None
    if not isinstance(paras, list) or not paras:
        bad('translation.paragraphs is missing or empty')
        paras = []
    for row in paras:
        if not isinstance(row, dict) or not row.get('id') or 'source' not in row or 'target' not in row:
            bad('paragraph row is missing id/source/target')
            break
    empty_targets = [row.get('id') for row in paras if isinstance(row, dict) and not str(row.get('target') or '').strip()]
    if status == 'ok' and empty_targets:
        bad('status is ok but %d paragraph target(s) are empty: %s' % (len(empty_targets), ', '.join(str(x) for x in empty_targets[:10])))
    if status == 'untranslated' and paras and len(empty_targets) != len(paras):
        bad('status is untranslated but %d paragraph(s) carry a target' % (len(paras) - len(empty_targets)))
    issues = result.get('issues')
    if not isinstance(issues, list):
        bad('issues is missing or not a list')
        issues = []
    errs = [it for it in issues if isinstance(it, dict) and it.get('severity') == 'error']
    if status == 'ok' and errs:
        bad('status is ok but %d error-severity issue(s) are recorded' % len(errs))
    if status == 'partial' and paras and not empty_targets and not issues:
        bad('status is partial but every paragraph has a target and no issue is recorded')
    tr_un = tr.get('untranslated') if isinstance(tr, dict) else None
    if isinstance(tr_un, list):
        if set(str(x) for x in tr_un) != set(str(x) for x in empty_targets):
            bad('translation.untranslated does not match paragraphs with an empty target')
    elif paras:
        warnings.append('translation.untranslated is missing')
    req = contract_required(result)
    if req is not None:
        miss = [f for f in req if not _field_present(result, f)]
        if miss:
            bad('output_contract field(s) missing from result: %s' % ', '.join(miss))
        cc = result.get('contract_check')
        if isinstance(cc, dict) and isinstance(cc.get('missing'), list):
            if sorted(cc['missing']) != sorted(miss):
                bad('contract_check.missing %r disagrees with actual missing fields %r' % (cc['missing'], miss))
    ev = result.get('evidence')
    summ = ev.get('summary') if isinstance(ev, dict) else None
    if isinstance(summ, dict):
        if len(paras) != summ.get('source_paragraphs'):
            bad('translation.paragraphs count != evidence.summary.source_paragraphs')
        if summ.get('issues_total') != len(issues):
            bad('evidence.summary.issues_total != len(issues)')
        if summ.get('errors') != len(errs):
            bad('evidence.summary.errors != number of error-severity issues')
        if any(not isinstance(it, dict) or it.get('severity') not in ('error', 'warn', 'info') for it in issues):
            bad('issue entries with invalid severity')
    else:
        warnings.append('evidence.summary is missing')
    if not isinstance(result.get('uncertainty'), dict):
        bad('uncertainty is missing')
    if not result.get('sources'):
        warnings.append('sources is missing')
    summary = {'case_id': cid, 'status': status, 'paragraphs': len(paras), 'empty_targets': len(empty_targets), 'issues': len(issues), 'errors': len(errs)}
    return {'ok': not checks, 'checks': checks, 'warnings': warnings, 'summary': summary}
