'''search-quality: sentence-level evidence location and quote verification (stdlib only).'''
from __future__ import annotations
from sq_io import sha, split_sentences
from sq_rules import compile_cue

def normalize_ws(s):
    return ' '.join(str(s).split())

def block_map(cand):
    return {b['block_id']: b for b in cand.get('blocks', [])}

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
                if rx.search(sent):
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
