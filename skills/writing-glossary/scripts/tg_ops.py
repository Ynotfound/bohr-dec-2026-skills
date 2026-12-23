"""Audit helpers: normalize existing tables and evidence, verify quotes, classify maintenance requests."""
from __future__ import annotations
import re
import tg_util as U


def normalize_existing(library):
    if isinstance(library, list):
        items = library
    elif isinstance(library, dict):
        items = U.first(library, ['terms', 'items', 'entries', 'rows', 'library', 'table']) or []
    else:
        items = []
    rows = []
    for i, r in enumerate(U.as_list(items)):
        if not isinstance(r, dict):
            continue
        aliases_v = U.first(r, ['aliases', 'alias', 'variants']) or []
        ev_v = U.first(r, ['evidence_ids', 'evidence_id', 'evidence', 'evidence_refs']) or []
        rows.append({
            'id': str(U.first(r, ['id', 'term_id', 'tid', 'key']) or ('OLD-%03d' % (i + 1))),
            'zh': str(U.first(r, ['zh', 'cn', 'chinese', 'term_zh', 'term_cn', '中文']) or '').strip(),
            'en': str(U.first(r, ['en', 'english', 'term_en', '英文']) or '').strip(),
            'subfield': str(U.first(r, ['subfield', 'sub_field', 'field', 'direction', '子方向']) or '').strip(),
            'definition': str(U.first(r, ['definition', 'meaning', 'def', '简要定义', '含义']) or '').strip(),
            'boundary': str(U.first(r, ['boundary', 'usage_boundary', 'scope_note', '使用边界', '边界']) or '').strip(),
            'aliases': [str(a) for a in U.as_list(aliases_v) if str(a).strip()],
            'evidence_ids': [str(e) for e in U.as_list(ev_v) if str(e).strip()],
            'status': str(U.first(r, ['status', '收录状态']) or 'collected').strip().lower(),
            'provenance': str(U.first(r, ['provenance', 'source_note', 'source_kind', 'origin', 'remark', '备注']) or '').strip(),
        })
    return rows


def normalize_existing_evidence(evd):
    if isinstance(evd, list):
        items = evd
    elif isinstance(evd, dict):
        items = U.first(evd, ['evidence', 'items', 'entries', 'rows', 'records']) or []
    else:
        items = []
    out = []
    for i, e in enumerate(U.as_list(items)):
        if not isinstance(e, dict):
            continue
        out.append({
            'id': str(U.first(e, ['id', 'evidence_id', 'eid', 'key']) or ('OLD-EV-%03d' % (i + 1))),
            'source_id': str(U.first(e, ['source_id', 'source', 'source_ref', 'ref']) or '').strip(),
            'quote': str(U.first(e, ['quote', 'excerpt', 'text', '原文短引文', '引文']) or '').strip(),
            'locator': str(U.first(e, ['locator', 'location', 'position', '定位', '位置']) or '').strip(),
            'read_scope': str(U.first(e, ['read_scope', 'scope', 'reading_scope', '阅读范围']) or '').strip(),
            'term_ids': [str(x) for x in U.as_list(U.first(e, ['term_ids', 'terms']) or []) if str(x).strip()],
        })
    return out


def quote_in_source(quote, text):
    q = U.norm_quote(quote)
    if not q:
        return False
    return q in U.norm_quote(text)


REQUEST_TYPES = ['verify_mapping', 'merge_duplicates', 'dedupe_sources', 'check_boundary', 'add_term', 'access_impact']


def classify_request(text, explicit=''):
    t = (explicit or '').strip().lower().replace('-', '_').replace(' ', '_')
    m = {'verify': 'verify_mapping', 'verify_mapping': 'verify_mapping', 'check_mapping': 'verify_mapping',
         'merge': 'merge_duplicates', 'merge_duplicates': 'merge_duplicates', 'merge_duplicate': 'merge_duplicates',
         'dedupe_sources': 'dedupe_sources', 'source_dedupe': 'dedupe_sources', 'dedupe': 'dedupe_sources',
         'check_boundary': 'check_boundary', 'boundary': 'check_boundary',
         'add_term': 'add_term', 'add': 'add_term',
         'access_impact': 'access_impact', 'access': 'access_impact', 'fulltext': 'access_impact'}
    if t in m:
        return m[t]
    s = str(text or '')
    if any(k in s for k in ('合并', '重复词形', '重复表达', 'merge', 'duplicate')):
        return 'merge_duplicates'
    if any(k in s for k in ('同一论文', '不同入口', '入口', 'dedupe source', '去重', 'route')):
        return 'dedupe_sources'
    if any(k in s for k in ('边界', '适用范围', 'boundary')):
        return 'check_boundary'
    if any(k in s for k in ('新增', '补充', '添加', 'add term', 'add_term')):
        return 'add_term'
    if any(k in s for k in ('全文', '访问', '受限', '未取得', 'access', 'full text', 'fulltext', '影响')):
        return 'access_impact'
    if any(k in s for k in ('核对', '对应', 'verify', 'mapping', 'confirm')):
        return 'verify_mapping'
    return 'unknown'


def id_candidates(text):
    toks = []
    for m in re.finditer(r'(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*[-_]\d{1,4}|[A-Za-z]{1,6}\d{1,4})(?![A-Za-z0-9])', str(text or '')):
        tok = m.group(1)
        if tok not in toks:
            toks.append(tok)
    return toks


def normalize_request(raw, index, srcinfo):
    if isinstance(raw, str):
        rq = {'text': raw}
    elif isinstance(raw, dict):
        rq = dict(raw)
    else:
        rq = {}
    rid = str(U.first(rq, ['id', 'request_id', 'rid']) or ('R%d' % (index + 1)))
    text = str(U.first(rq, ['text', 'request', 'description', 'detail', 'content', 'issue']) or '').strip()
    explicit = str(U.first(rq, ['type', 'action', 'kind', 'request_type']) or '')
    zh = str(U.first(rq, ['zh', 'term_zh']) or '').strip()
    en = str(U.first(rq, ['en', 'term_en']) or '').strip()
    pairs = []
    for zh0, en0 in U.as_list(U.first(rq, ['pairs']) or []):
        if isinstance(zh0, str) and isinstance(en0, str):
            pairs.append((zh0, en0))
    if not pairs:
        s = ' '.join(x for x in (zh, en, text) if x)
        for m in U.GLOSS_ZH_EN.finditer(s):
            z = U.trim_zh(m.group(1))
            e = U.clean_en(m.group(2))
            if len(z) >= 2 and len(e) >= 3:
                pairs.append((z, e))
        if not pairs:
            for m in U.GLOSS_EN_ZH.finditer(s):
                z = U.trim_zh(m.group(2))
                e = U.clean_en(m.group(1))
                if len(z) >= 2 and len(e) >= 3:
                    pairs.append((z, e))
    return {'id': rid, 'text': text, 'explicit_type': explicit, 'type': classify_request(text, explicit),
            'zh': zh, 'en': en, 'pairs': pairs, 'id_candidates': id_candidates(text), 'raw': rq}


def looks_academic_unit(src):
    return bool(src.get('academic')) and src.get('access') == 'full_text'


def fallback_quotes(names, srcinfo):
    names = [n for n in names if n]
    pats = []
    for n in names:
        rx = U.word_regex(n)
        if rx is not None:
            pats.append(rx)
    cands = []
    for src in srcinfo['sources']:
        if src['access'] not in ('full_text', 'abstract_only') or not src['sections']:
            continue
        for loc, stext in src['sections']:
            for si, sent in enumerate(U.split_sentences(stext)):
                if not any(p.search(sent) for p in pats):
                    continue
                dhit = U.cue_hit(sent, U.DEF_CUES)
                bhit = U.cue_hit(sent, U.BOUNDARY_CUES)
                gloss = ('（' in sent or '(' in sent) and any(n in sent for n in names)
                rec = {
                    'source_id': src['id'], 'locator': '%s#s%d' % (loc, si + 1), 'quote': sent,
                    'read_scope': 'full_text' if src['access'] == 'full_text' else 'abstract',
                    'access': src['access'], 'academic': src['academic'], 'kind': src['kind'],
                    'is_gloss': gloss, 'def_hit': dhit, 'bound_hit': bhit, 'matched': [], 'origin': 'extracted',
                }
                rank = (0 if looks_academic_unit(src) else 1, 0 if dhit else 1, 0 if gloss else 1,
                        0 if src['access'] == 'full_text' else 1, src['id'], '%s#s%d' % (loc, si + 1))
                cands.append((rank, rec))
    cands.sort(key=lambda x: x[0])
    return [rec for _, rec in cands]
