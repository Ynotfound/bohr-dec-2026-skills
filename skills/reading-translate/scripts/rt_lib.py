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
TOOL_VERSION = '1.0.0'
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


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + '\n'
    p.write_bytes(data.encode('utf-8'))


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
                where.setdefault(n, set()).add(pno)
    boiler = {n for n, pageset in where.items() if len(pageset) >= 2}
    words = _doc_words([ln for _, plines in pages for ln in plines])
    blocks = []
    boiler_removed = []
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
            if n in boiler:
                if n not in boiler_removed:
                    boiler_removed.append(n)
                flush()
                continue
            if not s:
                flush()
                continue
            hm = HEADING_MD_RE.match(s)
            if hm:
                flush()
                blocks.append({'kind': 'heading', 'lines': [hm.group(2)], 'page_start': pno, 'page_end': pno})
                continue
            if CAPTION_RE.match(s):
                flush()
                cur_block = {'kind': 'caption', 'lines': [s], 'page_start': pno, 'page_end': pno}
                continue
            if cur_block is None and HEADING_NUM_RE.match(s):
                blocks.append({'kind': 'heading', 'lines': [s], 'page_start': pno, 'page_end': pno})
                continue
            if cur_block is None:
                cur_block = {'kind': 'body', 'lines': [], 'page_start': pno, 'page_end': pno}
            cur_block['lines'].append(s)
            cur_block['page_end'] = pno
    flush()
    paras = []
    section = ''
    dehy_total = 0
    for b in blocks:
        if len(paras) >= MAX_PARAGRAPHS:
            raise RTError('source has more than %d paragraphs; split the document first' % MAX_PARAGRAPHS)
        body, dehy = _join_lines(b['lines'], words)
        dehy_total += dehy
        if not body:
            continue
        if b['kind'] == 'heading':
            section = body
        paras.append({
            'id': 'P%03d' % (len(paras) + 1),
            'kind': b['kind'],
            'section': body if b['kind'] == 'heading' else section,
            'page': b['page_start'],
            'pages': [b['page_start'], b['page_end']],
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


def parse_glossary(obj):
    errors = []
    if isinstance(obj, dict):
        terms = obj.get('terms', obj.get('glossary'))
    else:
        terms = obj
    if not isinstance(terms, list):
        raise RTError('glossary must be a JSON list of term objects or an object with a terms list')
    entries = []
    seen = {}
    for i, t in enumerate(terms):
        if not isinstance(t, dict):
            errors.append('entry #%d: expected an object with source and target' % (i + 1))
            continue
        src = str(t.get('source', '')).strip()
        tgt = str(t.get('target', '')).strip()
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
            'aliases': [str(a).strip() for a in (t.get('aliases') or []) if str(a).strip()],
            'forbidden': [str(a).strip() for a in (t.get('forbidden') or []) if str(a).strip()],
            'case_sensitive': bool(t.get('case_sensitive', False)),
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
REF_RE = re.compile(r'\b(Figs?|Figures?|Tables?|Tabs?|Eqs?|Equations?|Sections?|Secs?|Appendices|Appendix)\b\.?\s*\(?\s*(\d+(?:\.\d+)?[A-Za-z]?)\s*\)?|(图|表|式|方程|公式|附录)\s*\(?\s*(\d+(?:\.\d+)?[A-Za-z]?)\s*\)?|第\s*(\d+(?:\.\d+)?)\s*节')
ACRONYM_RE = re.compile(r'\b[A-Z]{2,}[A-Za-z0-9]*(?:[-/][A-Z0-9]+)*\b')
NUMBER_RE = re.compile(r'(?:^|(?<=[\s(（,;:–—~\-。；：、，]))([-−+]?\d+(?:[.,]\d+)*)(?:\s*([%‰]))?')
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
    if m.group(1):
        kind = REF_KIND.get(m.group(1).lower(), 'ref')
        num = m.group(2)
    elif m.group(3):
        kind = REF_KIND.get(m.group(3), 'ref')
        num = m.group(4)
    else:
        kind = 'sec'
        num = m.group(5)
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
        term_rows.append({'source': e['source'], 'target': e['target'], 'ok': ok, 'forbidden_found': bad})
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
            paragraphs.append({'id': p['id'], 'kind': p['kind'], 'section': p['section'], 'page': p['page'], 'draft_id': None, 'alignment': 'unmatched', 'shared_anchors': 0, 'confidence': 0.0, 'source': p['text'], 'target': '', 'spans': {}, 'terms': [], 'issues': ['UNTRANSLATED']})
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
        paragraphs.append({'id': p['id'], 'kind': p['kind'], 'section': p['section'], 'page': p['page'], 'draft_id': b['id'], 'alignment': rec['method'], 'shared_anchors': rec['shared'], 'confidence': conf, 'source': p['text'], 'target': b['text'], 'spans': spans, 'terms': term_rows, 'issues': sorted(x['code'] for x in p_issues)})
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
        term_stats.append({'source': e['source'], 'target': e['target'], 'occurrences_in_source': occ, 'aligned_paragraphs': [x for x, _ in rows], 'rendered_ok': [x for x, o in rows if o], 'missing': [x for x, o in rows if not o], 'forbidden_hits': forbidden_hits, 'untranslated_paragraphs': term_untranslated.get(e['source'], [])})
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
    computed = audit(source_text, draft_text, glossary_obj, stored.get('case_id'))
    mismatches = []
    for k in sorted(set(stored) | set(computed)):
        if canon(stored.get(k)) != canon(computed.get(k)):
            mismatches.append('top-level field %r differs from recomputation' % k)
    checks = []
    s = stored.get('summary', {})
    issues = stored.get('issues', [])
    paras = stored.get('paragraphs', [])
    aligned = sum(1 for p in paras if p.get('draft_id'))
    if s.get('aligned_pairs') != aligned:
        checks.append('aligned_pairs != paragraphs with draft_id')
    if aligned + s.get('untranslated', 0) != s.get('source_paragraphs'):
        checks.append('aligned + untranslated != source_paragraphs')
    if len(paras) != s.get('source_paragraphs'):
        checks.append('paragraph rows != source_paragraphs')
    if aligned + s.get('extra_draft', 0) != s.get('draft_blocks'):
        checks.append('aligned + extra_draft != draft_blocks')
    if s.get('issues_total') != len(issues):
        checks.append('issues_total != len(issues)')
    if s.get('errors', 0) + s.get('warnings', 0) + s.get('infos', 0) != len(issues):
        checks.append('severity counts do not sum to issues_total')
    ids = [it.get('id') for it in issues]
    if len(ids) != len(set(ids)):
        checks.append('issue ids are not unique')
    known = {p.get('id') for p in paras} | {p.get('draft_id') for p in paras if p.get('draft_id')} | {'G'}
    for b in stored.get('alignment', {}).get('extra_draft_blocks', []):
        known.add(b.get('id'))
    for it in issues:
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


def build_result(case_obj, report, extra=None):
    out = json.loads(json.dumps(case_obj)) if isinstance(case_obj, dict) else {}
    cid = report.get('case_id') or out.get('case_id') or out.get('id') or 'unknown-case'
    out['case_id'] = cid
    out['status'] = report['status']
    out['status_reason'] = report['status_reason']
    out['translation'] = {
        'paragraphs': [{'id': p['id'], 'kind': p['kind'], 'section': p['section'], 'page': p['page'], 'draft_id': p['draft_id'], 'alignment': p['alignment'], 'confidence': p['confidence'], 'source': p['source'], 'target': p['target'], 'spans': p.get('spans', {}), 'terms': p.get('terms', []), 'issues': p['issues']} for p in report['paragraphs']],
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
    out['sources'] = {'tool': '%s %s' % (report.get('tool'), report.get('version')), 'schema': report.get('schema'), 'report_status': report.get('status')}
    out['change_log'] = ['build-result: preserved every input case field, then added audit fields (status, translation, issues, evidence, uncertainty).']
    if isinstance(extra, dict):
        for k, v in extra.items():
            out[k] = v
        out['change_log'].append('merged %d extra field(s) from agent-provided JSON' % len(extra))
    return out
