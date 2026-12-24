# Text segmentation and token utilities (writing-hedging-remove).
# Offline, deterministic, standard library only.
import re
import hx_lexicon as LX

HEADING_MD = re.compile(r'^\s{0,3}#{1,6}\s+\S')
HEADING_PLAIN = re.compile(
    r'^\s*(?:(?:\d+(?:\.\d+)*\.?)\s+)?'
    r'(?:Abstract|Introduction|Background|Methods?|Materials and Methods|Results?|'
    r'Discussion|Conclusions?|Limitations?|References|Acknowledg(?:e)?ments?|Funding|'
    r'Data Availability|Author Contributions|Conflict of Interest|Ethics Statement|'
    r'摘要|引言|方法|结果|讨论|结论|局限性|参考文献|致谢|基金|数据可用性|作者贡献|利益冲突)'
    r'\s*[:：]?\s*$', re.I)
NUM_RE = re.compile(r'\d+(?:,\d{3})*(?:\.\d+)?%?')
CITE_PATTERNS = [
    re.compile(r'\[\d+(?:\s*[-,]\s*\d+)*\]'),
    re.compile(r'\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?(?:,\s*|\s+)(?:19|20)\d{2}[a-z]?(?:;\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?(?:,\s*|\s+)(?:19|20)\d{2}[a-z]?)*\)'),
    re.compile(r'\\cite[a-zA-Z]*\{[^}]+\}'),
]


def normalize_ws(s):
    return re.sub(r'\s+', ' ', s).strip()


def is_heading(line):
    return bool(HEADING_MD.match(line) or HEADING_PLAIN.match(line))


def _is_abbrev(line, dot):
    before = line[:dot]
    m = re.search(r'([A-Za-z]+(?:\.[A-Za-z]+)*)$', before)
    if not m:
        return False
    tok = m.group(1)
    if tok.lower() in LX.ABBREV:
        return True
    if len(tok) == 1 and tok.isupper():
        return True
    return False


def split_line_spans(line):
    spans = []
    n = len(line)
    start = 0
    i = 0
    while i < n:
        ch = line[i]
        boundary = False
        if ch in '。！？':
            boundary = True
        elif ch in '.!?':
            if ch == '.':
                if i + 1 < n and line[i + 1] == '.':
                    i += 1
                    continue
                if i > 0 and line[i - 1].isdigit() and i + 1 < n and line[i + 1].isdigit():
                    i += 1
                    continue
                if _is_abbrev(line, i):
                    i += 1
                    continue
            nxt = line[i + 1] if i + 1 < n else ''
            if nxt == '' or nxt.isspace() or nxt in '"\')]”’':
                boundary = True
        if boundary:
            j = i + 1
            while j < n and line[j] in '"\')]”’':
                j += 1
            spans.append((start, j))
            k = j
            while k < n and line[k] == ' ':
                k += 1
            start = k
            i = j
            continue
        i += 1
    if start < n:
        spans.append((start, n))
    out = []
    for a, b in spans:
        while a < b and line[a].isspace():
            a += 1
        while b > a and line[b - 1].isspace():
            b -= 1
        if a < b:
            out.append((a, b))
    return out


LIST_OR_TABLE = re.compile(r'^\s*(?:[-*\u2022]\s+|\d+[.)]\s+|#|\|)')


def split_sentences_with_offsets(text):
    out = []
    lines = []
    pos = 0
    for li, line in enumerate(text.split('\n')):
        lines.append((li, pos, line))
        pos += len(line) + 1

    def emit_span(line_idx, line_start, line_text):
        for a, b in split_line_spans(line_text):
            s = line_start + a
            e = line_start + b
            out.append({'text': text[s:e], 'start': s, 'end': e, 'line': line_idx, 'heading': False})

    buf_start = None
    buf_end = None
    buf_line = 0

    def flush():
        nonlocal buf_start, buf_end
        if buf_start is None:
            return
        chunk = text[buf_start:buf_end]
        for a, b in split_line_spans(chunk):
            s = buf_start + a
            e = buf_start + b
            out.append({'text': text[s:e], 'start': s, 'end': e,
                        'line': buf_line + chunk[:a].count('\n'), 'heading': False})
        buf_start = None
        buf_end = None

    for li, start, line in lines:
        if not line.strip():
            flush()
            continue
        if is_heading(line):
            flush()
            s = start + (len(line) - len(line.lstrip()))
            e = start + len(line.rstrip())
            out.append({'text': text[s:e], 'start': s, 'end': e, 'line': li, 'heading': True})
            continue
        if LIST_OR_TABLE.match(line):
            flush()
            emit_span(li, start, line)
            continue
        if buf_start is None:
            buf_start = start
            buf_line = li
        buf_end = start + len(line)
    flush()
    return out


def heading_title(line):
    t = line.strip()
    t = re.sub(r'^#{1,6}\s*', '', t)
    t = re.sub(r'^(?:\d+(?:\.\d+)*\.?)\s*', '', t)
    return t.strip().strip(':：').strip()


def section_key(title):
    k = normalize_ws(title).lower()
    k = re.sub(r'[^a-z0-9\u4e00-\u9fff ]', '', k)
    k = re.sub(r'\s+', ' ', k).strip()
    return k


def find_sections(text, sentences=None):
    if sentences is None:
        sentences = split_sentences_with_offsets(text)
    heads = [s for s in sentences if s.get('heading')]
    secs = []
    for j, h in enumerate(heads):
        title = heading_title(h['text'])
        end = len(text)
        for nxt in heads[j + 1:]:
            if nxt['start'] > h['start']:
                end = nxt['start']
                break
        secs.append({'title': title, 'key': section_key(title), 'start': h['start'], 'end': end})
    return secs


def section_of(sections, pos):
    for sec in sections:
        if sec['start'] <= pos < sec['end']:
            return sec
    return None


def inside_quotes(text, pos):
    if text[:pos].count('"') % 2 == 1:
        return True
    if text[:pos].count('“') > text[:pos].count('”'):
        return True
    return False


def extract_quoted_spans(text):
    out = []
    for m in re.finditer(r'"([^"\n]{1,600})"', text):
        out.append((m.start(), m.end(), m.group(0)))
    for m in re.finditer(r'“([^”\n]{1,600})”', text):
        out.append((m.start(), m.end(), m.group(0)))
    out.sort()
    return out


def extract_numbers(text):
    return [m.group(0).replace(',', '') for m in NUM_RE.finditer(text)]


def extract_citations(text):
    found = []
    seen = set()
    for pat in CITE_PATTERNS:
        for m in pat.finditer(text):
            t = normalize_ws(m.group(0))
            if t not in seen:
                seen.add(t)
                found.append(t)
    return found


def content_tokens(text):
    toks = set()
    for m in re.finditer(r'[A-Za-z]{3,}', text):
        w = m.group(0).lower()
        if w not in LX.STOPWORDS:
            toks.add(w)
    for num in extract_numbers(text):
        toks.add('#' + num)
    cjk = re.sub(r'[^\u4e00-\u9fff]+', ' ', text)
    for run in cjk.split():
        if len(run) == 1:
            toks.add(run)
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def containment(a, b):
    if not a:
        return 0.0
    return len(a & b) / float(len(a))


def word_count(text):
    en = len(re.findall(r'[A-Za-z][A-Za-z0-9\-]*', text))
    cjk = len(re.findall(r'[\u4e00-\u9fff]', text))
    return en + cjk


def cjk_ratio(text):
    letters = len(re.findall(r'[A-Za-z\u4e00-\u9fff]', text))
    if not letters:
        return 0.0
    cjk = len(re.findall(r'[\u4e00-\u9fff]', text))
    return cjk / float(letters)
