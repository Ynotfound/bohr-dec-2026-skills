"""Audit helpers: normalize existing tables and evidence, verify quotes, classify maintenance requests."""
from __future__ import annotations
import re
import tg_util as U


_STATUS_ZH = {'已收录': 'collected', '收录': 'collected', '已采集': 'collected', '已核验': 'collected',
              '待补证': 'pending', '待补充': 'pending', '待定': 'pending', '待确认': 'pending',
              '待复核': 'review', '复核中': 'review', '需复核': 'review',
              '已废弃': 'deprecated', '废弃': 'deprecated', '停用': 'deprecated',
              '已合并': 'merged', '合并': 'merged'}


def norm_status(value):
    raw = str(value or '').strip()
    if raw in _STATUS_ZH:
        return _STATUS_ZH[raw]
    low = raw.lower().replace('-', '_').replace(' ', '_')
    m = {'collected': 'collected', 'active': 'collected', 'kept': 'collected', 'accepted': 'collected',
         'pending': 'pending', 'needs_evidence': 'pending', 'draft': 'pending',
         'review': 'review', 'needs_review': 'review',
         'deprecated': 'deprecated', 'retired': 'deprecated', 'archived': 'deprecated',
         'merged': 'merged', 'duplicate': 'merged'}
    return m.get(low, low or 'collected')


def pair_from_label(text):
    t = str(text or '').strip()
    if not t:
        return '', ''
    for rx, zfirst in ((U.GLOSS_ZH_EN, True), (U.GLOSS_EN_ZH, False)):
        m = rx.search(t)
        if m:
            if zfirst:
                z, e = U.trim_zh(m.group(1)), U.clean_en(m.group(2))
            else:
                e, z = U.clean_en(m.group(1)), U.trim_zh(m.group(2))
            if len(z) >= 1 and len(e) >= 2:
                return z, e
    return '', ''


def normalize_existing(library):
    if isinstance(library, list):
        items = library
    elif isinstance(library, dict):
        items = U.first(library, ['terms', 'items', 'entries', 'rows', 'library', 'table', 'records', 'data']) or []
    else:
        items = []
    rows = []
    for i, r in enumerate(U.as_list(items)):
        if not isinstance(r, dict):
            continue
        aliases_v = U.first(r, ['aliases', 'alias', 'alias_list', 'variants', 'synonyms']) or []
        ev_v = U.first(r, ['evidence_ids', 'evidenceIds', 'evidence_id', 'evidence', 'evidence_refs', 'evidenceRefs']) or []
        zh = str(U.first(r, ['zh', 'cn', 'chinese', 'term_zh', 'term_cn', 'termZh', 'zh_term', 'name_zh', '中文']) or '').strip()
        en = str(U.first(r, ['en', 'english', 'term_en', 'termEn', 'en_term', 'name_en', 'nameEn', '英文']) or '').strip()
        if not zh and not en:
            zh, en = pair_from_label(U.first(r, ['label', 'term', 'name', 'title', 'expression', '词条', '术语']))
        rows.append({
            'id': str(U.first(r, ['id', 'term_id', 'termId', 'tid', 'row_id', 'key']) or ('OLD-%03d' % (i + 1))),
            'zh': zh,
            'en': en,
            'subfield': str(U.first(r, ['subfield', 'sub_field', 'subField', 'field', 'direction', '子方向']) or '').strip(),
            'definition': str(U.first(r, ['definition', 'meaning', 'def', 'desc', 'summary', 'definition_zh', '简要定义', '含义', '定义']) or '').strip(),
            'boundary': str(U.first(r, ['boundary', 'usage_boundary', 'usageBoundary', 'boundary_note', 'scope_note', '使用边界', '适用边界', '边界']) or '').strip(),
            'aliases': [str(a) for a in U.as_list(aliases_v) if str(a).strip()],
            'evidence_ids': [str(e) for e in U.as_list(ev_v) if str(e).strip()],
            'status': norm_status(U.first(r, ['status', 'state', '收录状态', '状态']) or 'collected'),
            'provenance': str(U.first(r, ['provenance', 'source_note', 'sourceNote', 'source_kind', 'origin', 'remark', '备注', '来源']) or '').strip(),
        })
    return rows


def norm_read_scope(value):
    raw = str(value or '').strip()
    low = raw.lower().replace('-', '_').replace(' ', '_')
    m = {'全文': 'full_text', 'fulltext': 'full_text', 'full': 'full_text', 'full_text': 'full_text',
         '摘要': 'abstract', '仅摘要': 'abstract', 'abstract': 'abstract', 'abstract_only': 'abstract',
         'abstract_text': 'abstract', '元数据': 'metadata_only', 'metadata': 'metadata_only',
         '仅元数据': 'metadata_only', 'metadata_only': 'metadata_only', '': ''}
    return m.get(raw, m.get(low, low))


def normalize_existing_evidence(evd):
    if isinstance(evd, list):
        items = evd
    elif isinstance(evd, dict):
        items = U.first(evd, ['evidence', 'items', 'entries', 'rows', 'records', 'data']) or []
    else:
        items = []
    out = []
    for i, e in enumerate(U.as_list(items)):
        if not isinstance(e, dict):
            continue
        out.append({
            'id': str(U.first(e, ['id', 'evidence_id', 'evidenceId', 'ev_id', 'eid', 'key']) or ('OLD-EV-%03d' % (i + 1))),
            'source_id': str(U.first(e, ['source_id', 'sourceId', 'source', 'source_ref', 'sourceRef', 'ref']) or '').strip(),
            'quote': str(U.first(e, ['quote', 'quote_text', 'excerpt', 'snippet', 'text', '原文短引文', '引文']) or '').strip(),
            'locator': str(U.first(e, ['locator', 'location', 'position', 'page', '定位', '位置', '页码']) or '').strip(),
            'read_scope': norm_read_scope(U.first(e, ['read_scope', 'readScope', 'scope', 'reading_scope', '阅读范围'])),
            'term_ids': [str(x) for x in U.as_list(U.first(e, ['term_ids', 'termIds', 'term_id', 'terms']) or []) if str(x).strip()],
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
         'mapping_check': 'verify_mapping', 'consistency_check': 'verify_mapping', 'cross_check': 'verify_mapping',
         'confirm_mapping': 'verify_mapping', 'verification': 'verify_mapping', 'mapping': 'verify_mapping',
         'term_mapping': 'verify_mapping', 'glossary_mapping': 'verify_mapping', 'pair_check': 'verify_mapping',
         '核对': 'verify_mapping', '核对对应': 'verify_mapping',
         'merge': 'merge_duplicates', 'merge_duplicates': 'merge_duplicates', 'merge_duplicate': 'merge_duplicates',
         'merge_terms': 'merge_duplicates', 'dedupe_terms': 'merge_duplicates', '合并': 'merge_duplicates',
         '合并词形': 'merge_duplicates', '合并重复词形': 'merge_duplicates',
         'dedupe_sources': 'dedupe_sources', 'source_dedupe': 'dedupe_sources', 'dedupe': 'dedupe_sources',
         'deduplicate_sources': 'dedupe_sources', 'source_merge': 'dedupe_sources', 'route_merge': 'dedupe_sources',
         '同一论文': 'dedupe_sources', '来源去重': 'dedupe_sources', '合并同一论文': 'dedupe_sources',
         'check_boundary': 'check_boundary', 'boundary': 'check_boundary', 'boundary_check': 'check_boundary',
         'check_boundaries': 'check_boundary', 'usage_boundary': 'check_boundary', '边界': 'check_boundary',
         '核对边界': 'check_boundary', '边界核对': 'check_boundary',
         'add_term': 'add_term', 'add': 'add_term', 'add_terms': 'add_term', 'new_term': 'add_term', 'add_missing': 'add_term',
         '新增': 'add_term', '新增术语': 'add_term', '补充术语': 'add_term', '补录': 'add_term',
         'access_impact': 'access_impact', 'access': 'access_impact', 'fulltext': 'access_impact',
         'access_check': 'access_impact', 'access_review': 'access_impact', 'access_restriction': 'access_impact',
         'fulltext_access': 'access_impact', '访问影响': 'access_impact', '全文影响': 'access_impact',
         '未取得全文': 'access_impact'}
    if t in m:
        return m[t]
    for key in sorted(m.keys(), key=len, reverse=True):
        if len(key) >= 4 and key in t:
            return m[key]
    s = str(text or '')
    low = s.lower()
    if any(k in s or k in low for k in ('同一论文', '同一篇', '同一文献', '不同入口', '入口', 'dedupe source', '去重', 'route', '重复来源', '来源重复', 'same paper', 'same work', 'alternate route')):
        return 'dedupe_sources'
    if any(k in s or k in low for k in ('合并', '重复词形', '重复表达', 'merge', 'duplicate', '同义重复')):
        return 'merge_duplicates'
    if any(k in s or k in low for k in ('边界', '适用范围', '使用范围', 'boundary')):
        return 'check_boundary'
    if any(k in s or k in low for k in ('新增', '补充', '添加', '补录', 'add term', 'add_term', 'add missing')):
        return 'add_term'
    if any(k in s or k in low for k in ('全文', '访问', '受限', '未取得', '只读摘要', '仅摘要', 'access', 'full text', 'fulltext', '影响', '权限')):
        return 'access_impact'
    if any(k in s or k in low for k in ('核对', '对应', '验证', 'verify', 'mapping', 'confirm', 'cross-check', '一致')):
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
    rid = str(U.first(rq, ['id', 'request_id', 'requestId', 'rid', 'req_id']) or ('R%d' % (index + 1)))
    text = str(U.first(rq, ['text', 'request_text', 'requestText', 'request', 'description', 'detail', 'content',
                            'issue', 'summary', 'message', '需求', '说明']) or '').strip()
    explicit = str(U.first(rq, ['type', 'action', 'kind', 'request_type', 'requestType', 'action_type', 'actionType',
                                'op', 'operation', '操作', '类型']) or '')
    zh = str(U.first(rq, ['zh', 'term_zh', 'termZh', 'zh_term', '中文']) or '').strip()
    en = str(U.first(rq, ['en', 'term_en', 'termEn', 'en_term', 'english', '英文']) or '').strip()
    pairs = []
    for item in U.as_list(U.first(rq, ['pairs', 'term_pairs', 'termPairs']) or []):
        if isinstance(item, str):
            pair = pair_from_label(item)
            if pair[0] or pair[1]:
                pairs.append(pair)
        elif isinstance(item, dict):
            z0 = str(U.first(item, ['zh', 'cn', 'chinese', 'term_zh', '中文']) or '').strip()
            e0 = str(U.first(item, ['en', 'english', 'term_en', '英文']) or '').strip()
            if not z0 and not e0:
                z0, e0 = pair_from_label(U.first(item, ['label', 'term', 'name']))
            if z0 or e0:
                pairs.append((z0, e0))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            pairs.append((str(item[0]), str(item[1])))
    term_obj = U.first(rq, ['term', 'concept'])
    if isinstance(term_obj, dict):
        z0 = str(U.first(term_obj, ['zh', 'cn', 'chinese', 'term_zh', '中文']) or '').strip()
        e0 = str(U.first(term_obj, ['en', 'english', 'term_en', '英文']) or '').strip()
        if z0 or e0:
            pairs.append((z0, e0))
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
