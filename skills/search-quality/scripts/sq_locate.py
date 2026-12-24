# search-quality: sentence-level evidence location and quote verification (stdlib only).
from __future__ import annotations
import re
from sq_io import sha, split_sentences
from sq_rules import compile_cue

NEG_BEFORE = set(('no', 'not', 'without', 'never', 'neither', 'nor', 'none', 'lacks', 'lacked', 'lacking', 'absent', 'absence', 'cannot'))
NEG_CJK = tuple(chr(c) for c in (0x65e0, 0x672a, 0x4e0d, 0x975e, 0x7f3a)) + ('没有', '缺乏', '缺少', '并无', '并未', '不是')
CLAUSE_SPLIT = re.compile(r'[.;:!?]|(?<![a-z])(?:and|but|while|whereas|although|though|however|yet)(?![a-z])', re.I)
POST_NEG = re.compile(r"^\s*(?:[a-z']+\s+){0,2}(?:not|never)\s+(?:used|performed|done|applied|reported|conducted|described|assessed|mentioned|available|implemented|verified|specified|provided|collected)\b", re.I)
CJK_RX = re.compile('[' + chr(0x4e00) + '-' + chr(0x9fff) + ']')

def normalize_ws(s):
    return ' '.join(str(s).split())

def block_map(cand):
    return {b['block_id']: b for b in cand.get('blocks', [])}

def _clause_prefix(sent, pos):
    pre = sent[:pos]
    cut = 0
    for m in re.finditer(r'[.;:!?]', pre):
        cut = m.end()
    tail = pre[cut:]
    last = None
    for m in CLAUSE_SPLIT.finditer(tail):
        last = m.end()
    if last is not None:
        tail = tail[last:]
    return tail

def _is_negated(sent, start, end):
    matched = sent[start:end]
    pre = _clause_prefix(sent, start)
    low = pre.lower()
    words = re.findall(r"[a-z']+", low)
    if any(w in NEG_BEFORE for w in words[-4:]):
        mlow = matched.lower()
        if mlow.startswith(('conflict', 'competing')) and re.search(r'\bno(?:\s+[a-z]+){0,2}\s*$', low):
            pass
        else:
            return True
    if CJK_RX.search(matched) and any(c in pre[-3:] for c in NEG_CJK):
        return True
    after = sent[end:]
    m = re.search(r'[.;:!?]', after)
    if m:
        after = after[:m.start()]
    if POST_NEG.match(after):
        return True
    return False

def _first_match(rx, sent):
    for m in rx.finditer(sent):
        if not _is_negated(sent, m.start(), m.end()):
            return m
    return None

def find_evidence(cand, cue_strings, match_type='positive', limit=3):
    compiled = []
    for c in cue_strings:
        rx, severe = compile_cue(c)
        compiled.append((c, rx, severe))
    if not compiled:
        return []
    out = []
    for block in cand.get('blocks', []):
        for si, (start, end, sent) in enumerate(split_sentences(block.get('text', ''))):
            best = None
            for cue, rx, severe in compiled:
                if _first_match(rx, sent) is not None:
                    if best is None or (severe and not best[2]):
                        best = (cue, rx, severe)
            if best:
                quote = sent.strip()
                out.append({
                    'doc_id': cand['doc_id'], 'quote': quote, 'block_id': block['block_id'],
                    'page': block['page'], 'section': block['section'], 'paragraph': block['paragraph'],
                    'sentence_index': si, 'char_start': start, 'char_end': end,
                    'match_type': match_type, 'cue': best[0], 'severe': bool(best[2]),
                    'quote_sha256': sha(quote, 16),
                })
                if len(out) >= limit:
                    return out
    return out

def verify_evidence(cand, ev):
    issues = []
    b = block_map(cand).get(ev.get('block_id'))
    if b is None:
        return ['block_not_found:' + str(ev.get('block_id'))]
    quote = str(ev.get('quote', '')).strip()
    if not quote:
        issues.append('empty_quote')
    if normalize_ws(quote) not in normalize_ws(b.get('text', '')):
        issues.append('quote_not_in_block:' + str(ev.get('block_id')))
    if ev.get('page') != b.get('page'):
        issues.append('page_mismatch:' + str(ev.get('block_id')))
    if str(ev.get('section')) != str(b.get('section')):
        issues.append('section_mismatch:' + str(ev.get('block_id')))
    if ev.get('quote_sha256') != sha(quote, 16):
        issues.append('quote_sha_mismatch:' + str(ev.get('block_id')))
    cs = ev.get('char_start')
    ce = ev.get('char_end')
    if isinstance(cs, int) and isinstance(ce, int):
        span = b.get('text', '')[cs:ce]
        if span.strip() != quote:
            issues.append('span_mismatch:' + str(ev.get('block_id')))
    else:
        issues.append('missing_span:' + str(ev.get('block_id')))
    return issues
