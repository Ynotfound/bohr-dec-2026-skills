"""Character- and sentence-level edit map with rule-based reasons (deterministic)."""
from __future__ import annotations

import difflib

from rw_protect import extract_hard
from rw_tells import content_units, sentence_spans

SMALL_GAP = 2
MAX_TEXT = 160


def _clip(text):
    text = text or ''
    if len(text) <= MAX_TEXT:
        return text
    return text[:MAX_TEXT - 1] + '…'


def _protected_spans(text, extra_terms=None):
    hard = extract_hard(text, extra_terms or [])
    spans = []
    for key in ('numbers', 'citations', 'quotes', 'locators', 'terms', 'cn_numbers', 'formulas', 'code', 'urls'):
        for item in hard.get(key, []):
            spans.append((item['start'], item['end'], key))
    for term in hard.get('extra_terms', []):
        idx = text.find(term)
        while idx != -1:
            spans.append((idx, idx + len(term), 'extra_term'))
            idx = text.find(term, idx + 1)
    spans.sort()
    return spans


def _overlap_kinds(a, b, spans):
    kinds = set()
    for start, end, kind in spans:
        if not (b <= start or a >= end):
            kinds.add(kind)
    return sorted(kinds)


def _overlap_hits(a, b, hits):
    out = []
    seen = set()
    for h in sorted(hits or [], key=lambda x: (x['start'], x['end'], x['rule'])):
        if h['rule'] in seen or (b <= h['start'] or a >= h['end']):
            continue
        seen.add(h['rule'])
        out.append({'rule': h['rule'], 'category': h['category'], 'directive': h['directive']})
    return out


def _merge_opcodes(opcodes, small_gap=SMALL_GAP):
    merged = []
    pending = None
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == 'equal':
            if pending is not None and (i2 - i1) <= small_gap:
                pending = (pending[0], i2, pending[2], j2)
                continue
            if pending is not None:
                merged.append(pending)
                pending = None
            continue
        if pending is None:
            pending = (i1, i2, j1, j2)
        else:
            pending = (pending[0], i2, pending[2], j2)
    if pending is not None:
        merged.append(pending)
    return merged


def _reason(op, hits, protected):
    if hits:
        text = '；'.join(h['directive'] for h in hits)
        rules = ','.join(h['rule'] for h in hits)
        return '处理 AI 特征[' + rules + ']：' + text, rules
    if protected:
        return '调整受保护项相邻的表达结构（保护项须保持一致，需复核语义等价）', ''
    if op == 'delete':
        return '删除冗余或非信息内容', ''
    if op == 'insert':
        return '新增衔接或改写表达（需复核未新增事实、限定或引用）', ''
    return '重组句内表达（需复核语义等价）', ''


def align_sentences(original, rewrite, lang=None, threshold=0.34):
    def spans(text):
        return [(a, b) for a, b in sentence_spans(text, lang) if text[a:b].strip()]

    os_, rs_ = spans(original), spans(rewrite)
    so = [original[a:b].strip() for a, b in os_]
    sr = [rewrite[a:b].strip() for a, b in rs_]
    n, m = len(so), len(sr)
    if n == 0 and m == 0:
        return []
    uo = [content_units(x) for x in so]
    ur = [content_units(x) for x in sr]

    def sim(i, j):
        a, b = uo[i], ur[j]
        if not a and not b:
            return 1.0 if so[i].strip() == sr[j].strip() else 0.0
        return len(a & b) / max(1, len(a | b))

    sims = [[round(sim(i, j), 3) for j in range(m)] for i in range(n)]
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best = max(dp[i + 1][j], dp[i][j + 1])
            if sims[i][j] >= threshold:
                best = max(best, 2 + int(sims[i][j] * 4) + dp[i + 1][j + 1])
            dp[i][j] = best
    pairs = []
    i = j = 0
    while i < n and j < m:
        s = sims[i][j]
        if s >= threshold and dp[i][j] == 2 + int(s * 4) + dp[i + 1][j + 1]:
            status = 'same' if so[i] == sr[j] else 'modified'
            pairs.append({'original_index': i, 'rewrite_index': j, 'status': status,
                          'similarity': s, 'original': so[i], 'rewrite': sr[j]})
            i += 1
            j += 1
        elif dp[i][j] == dp[i + 1][j]:
            pairs.append({'original_index': i, 'rewrite_index': None, 'status': 'removed',
                          'similarity': 0.0, 'original': so[i], 'rewrite': ''})
            i += 1
        else:
            pairs.append({'original_index': None, 'rewrite_index': j, 'status': 'added',
                          'similarity': 0.0, 'original': '', 'rewrite': sr[j]})
            j += 1
    while i < n:
        pairs.append({'original_index': i, 'rewrite_index': None, 'status': 'removed',
                      'similarity': 0.0, 'original': so[i], 'rewrite': ''})
        i += 1
    while j < m:
        pairs.append({'original_index': None, 'rewrite_index': j, 'status': 'added',
                      'similarity': 0.0, 'original': '', 'rewrite': sr[j]})
        j += 1
    return pairs


def build_edit_map(original, rewrite, hits_before=None, hits_after=None, extra_terms=None,
                   lang=None, max_edits=40):
    original = original or ''
    rewrite = rewrite or ''
    pairs = align_sentences(original, rewrite, lang)
    spans_o = _protected_spans(original, extra_terms)
    spans_r = _protected_spans(rewrite, [])
    opcodes = difflib.SequenceMatcher(a=original, b=rewrite, autojunk=False).get_opcodes()
    merged = _merge_opcodes(opcodes)
    edits = []
    deleted_chars = inserted_chars = protected_touch = 0
    for i1, i2, j1, j2 in merged:
        if j1 == j2:
            op = 'delete'
        elif i1 == i2:
            op = 'insert'
        else:
            op = 'replace'
        deleted_chars += i2 - i1
        inserted_chars += j2 - j1
        hits = _overlap_hits(i1, i2, hits_before) if op != 'insert' else []
        if op == 'insert' and hits_after:
            hits = _overlap_hits(j1, j2, hits_after)
        kinds = _overlap_kinds(i1, i2, spans_o) if op != 'insert' else []
        rkinds = _overlap_kinds(j1, j2, spans_r) if op != 'delete' else []
        protected = sorted(set(kinds) | set(rkinds))
        if protected:
            protected_touch += 1
        reason, rules = _reason(op, hits, protected)
        edits.append({
            'op': op,
            'original_span': [i1, i2],
            'rewrite_span': [j1, j2],
            'original': _clip(original[i1:i2]),
            'rewrite': _clip(rewrite[j1:j2]),
            'rules': [h['rule'] for h in hits],
            'protected_kinds': protected,
            'reason': reason,
        })
    stats = {
        'sentences_original': sum(1 for p in pairs if p['original_index'] is not None),
        'sentences_rewrite': sum(1 for p in pairs if p['rewrite_index'] is not None),
        'sentences_modified': sum(1 for p in pairs if p['status'] == 'modified'),
        'sentences_removed': sum(1 for p in pairs if p['status'] == 'removed'),
        'sentences_added': sum(1 for p in pairs if p['status'] == 'added'),
        'edits_total': len(merged),
        'deleted_chars': deleted_chars,
        'inserted_chars': inserted_chars,
        'unchanged_ratio': round((len(original) - deleted_chars) / max(len(original), 1), 3),
        'protected_touch_count': protected_touch,
    }
    truncated = len(edits) > max_edits
    return {
        'sentence_alignment': pairs,
        'edits': edits[:max_edits],
        'edits_total': len(merged),
        'truncated': truncated,
        'stats': stats,
    }
