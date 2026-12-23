import json
import math
import re

from la_common import (as_list, clean_ws, norm_key, round6, sha256_text,
                       tokenize_query, tokens, truncate)
from la_extract import norm_type, normalize_date


def norm_type_name(v):
    r = norm_type(v)
    if isinstance(r, (tuple, list)) and r:
        return str(r[0])
    return str(r)

INDEX_FIELDS = [('claim', 2.0), ('evidence', 1.0), ('tags', 3.0), ('entities', 2.5), ('doc_title', 1.5), ('category', 1.0), ('author', 1.5), ('doc_year', 0.5)]
CATEGORY_SYNONYMS = {
    'question': 'question', 'issue': 'question', 'open_question': 'question', '疑问': 'question', '待确认': 'question', '问题': 'question',
    'caveat': 'caveat', 'limitation': 'caveat', 'risk': 'caveat', '局限': 'caveat', '注意事项': 'caveat', '注意': 'caveat',
    'method': 'method', 'protocol': 'method', '方法': 'method', '步骤': 'method',
    'reusable': 'reusable', 'definition': 'reusable', 'reuse': 'reusable', '可复用': 'reusable', '复用': 'reusable', '定义': 'reusable',
    'finding': 'finding', 'result': 'finding', 'conclusion': 'finding', '结论': 'finding', '发现': 'finding', '结果': 'finding',
}
INTENT_KINDS = {
    'search': 'search', 'search_notes': 'search', 'keyword': 'search', 'keyword_search': 'search', 'text': 'search', 'notes': 'search',
    'versions': 'versions', 'version_history': 'versions', 'duplicates': 'versions', 'duplicate': 'versions',
    'permissions': 'permissions', 'access': 'permissions', 'permission': 'permissions',
    'colors': 'colors', 'color_legend': 'colors', 'legend': 'colors',
    'types': 'types', 'annotation_types': 'types', 'type_taxonomy': 'types',
    'summary': 'summary', 'overview': 'summary', 'stats': 'summary',
    'recovery': 'recovery', 'resume': 'recovery', 'prior_state': 'recovery',
    'artifacts': 'artifacts', 'archive': 'artifacts', 'manifest': 'artifacts',
    'index': 'index', 'vocabulary': 'index', 'index_summary': 'index',
}
TEXT_INTENTS = [
    ('artifacts', ('产物', '归档', '清单', 'artifact', 'artifacts', 'manifest', 'checksum', 'checksums')),
    ('index', ('索引', '词表', 'index', 'vocabulary', 'postings')),
    ('colors', ('颜色', '色标', '图例', 'color legend', 'colors', 'colour', 'color meaning', '哪些颜色', '颜色代表', '颜色含义')),
    ('types', ('批注类型', '标注类型', 'annotation type', 'annotation types', 'type taxonomy', '标记类型', '高亮类型', '类型分布')),
    ('versions', ('版本', '重复', '副本', '取代', '替换', 'version', 'versions', 'duplicate', 'duplicates', 'copy', 'copies', 'supersede', 'supersedes', 'replaces')),
    ('permissions', ('权限', '保密', '机密', '受限', '访问', 'confidential', 'restricted', 'permission', 'permissions', 'access')),
    ('recovery', ('恢复', '中断', '未完成', '续跑', 'recover', 'recovery', 'resume', 'interrupted', 'pending')),
    ('summary', ('总结', '概览', '统计', '多少条', 'summary', 'overview', 'how many')),
]


def _uniq(seq):
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _sdict(d):
    return {k: d[k] for k in sorted(d)}


def build_index(notes, docs):
    doc_by_id = {d['id']: d for d in docs}
    per_note = []
    df = {}
    weights = dict(INDEX_FIELDS)
    for note in notes:
        dv = doc_by_id.get(note.get('doc_id')) or {}
        fields = {
            'claim': tokens(note.get('claim') or ''),
            'evidence': tokens(note.get('evidence_quote') or ''),
            'tags': tokens(' '.join(note.get('tags') or [])),
            'entities': tokens(' '.join(note.get('entities') or [])),
            'doc_title': tokens(str(dv.get('title') or (dv.get('meta') or {}).get('title') or dv.get('name') or '').replace('_', ' ').replace('-', ' ')),
            'category': tokens(note.get('category') or ''),
            'author': tokens(' '.join(str(x) for x in ([note.get('author') or ''] + list(note.get('doc_authors') or [])))),
            'doc_year': tokens(str(note.get('doc_year') or '')),
        }
        tf = {}
        for fname, weight in INDEX_FIELDS:
            for t in fields.get(fname) or []:
                slot = tf.setdefault(t, {})
                slot[fname] = slot.get(fname, 0) + 1
        per_note.append(tf)
        for t in tf:
            df[t] = df.get(t, 0) + 1
    n = max(1, len(notes))
    idf = {}
    for t, d in df.items():
        idf[t] = round6(math.log(1.0 + (n - d + 0.5) / (d + 0.5)))
    postings = {}
    for idx, note in enumerate(notes):
        nid = note['id']
        for t, fmap in per_note[idx].items():
            score = 0.0
            for fname, cnt in fmap.items():
                score += weights[fname] * (1.0 + math.log(cnt)) * idf[t]
            postings.setdefault(t, {})[nid] = round6(score)
    tag_counts = {}
    entity_counts = {}
    type_counts = {}
    cat_counts = {}
    for note in notes:
        for tg in note.get('tags') or []:
            k = tg.casefold()
            tag_counts[k] = tag_counts.get(k, 0) + 1
        for en in note.get('entities') or []:
            k = en.casefold()
            entity_counts[k] = entity_counts.get(k, 0) + 1
        at = note.get('annotation_type') or 'unknown'
        type_counts[at] = type_counts.get(at, 0) + 1
        cc = note.get('category') or 'unknown'
        cat_counts[cc] = cat_counts.get(cc, 0) + 1
    pub_postings = {t: _sdict(postings[t]) for t in sorted(postings)}
    index = {
        'method': 'field_weighted_tf_idf_lite',
        'fields': weights,
        'note_count': len(notes),
        'vocab_size': len(pub_postings),
        'idf': _sdict(idf),
        'postings': pub_postings,
        'tag_counts': _sdict(tag_counts),
        'entity_counts': _sdict(entity_counts),
        'annotation_type_counts': _sdict(type_counts),
        'category_counts': _sdict(cat_counts),
    }
    summary = {k: index[k] for k in ['method', 'fields', 'note_count', 'vocab_size', 'tag_counts', 'entity_counts', 'annotation_type_counts', 'category_counts']}
    summary['postings_sha256'] = sha256_text(json.dumps(pub_postings, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    summary['query_ready'] = True
    return index, summary


def norm_category_filter(v):
    raw = str(v or '').strip()
    key = raw.casefold()
    if key in CATEGORY_SYNONYMS:
        return CATEGORY_SYNONYMS[key]
    for k, target in CATEGORY_SYNONYMS.items():
        if k in key:
            return target
    return key


def filter_lists(filters):
    filters = filters or {}

    def collect(names):
        vals = []
        for nm in names:
            if nm in filters and filters[nm] not in (None, '', [], ()):
                v = filters[nm]
                if isinstance(v, (list, tuple)):
                    vals.extend(v)
                else:
                    vals.append(v)
        return [str(x).strip() for x in vals if str(x).strip()]

    out = {'tags': [], 'entities': [], 'types': [], 'docs': [], 'categories': [], 'colors': [], 'authors': [], 'years': [], 'dates': [], 'date_from': None, 'date_to': None, 'page': None, 'page_from': None, 'page_to': None, 'doc_group': None, 'sort': 'score', 'order': 'desc', 'active': []}
    out['tags'] = _uniq([x.casefold() for x in collect(['tags', 'tag'])])
    out['entities'] = _uniq([x.casefold() for x in collect(['entities', 'entity'])])
    out['types'] = _uniq([norm_type_name(x) for x in collect(['annotation_type', 'type', 'types', 'annotation_types'])])
    out['docs'] = _uniq([x.casefold() for x in collect(['doc', 'doc_id', 'docs', 'document', 'documents', 'file']) ])
    out['categories'] = _uniq([norm_category_filter(x) for x in collect(['category', 'categories'])])
    out['colors'] = _uniq([x.casefold() for x in collect(['color', 'colors', 'color_name'])])
    out['authors'] = _uniq([x.casefold() for x in collect(['author', 'authors', 'by'])])
    out['years'] = _uniq([str(x) for x in collect(['year', 'years'])])
    out['dates'] = _uniq([normalize_date(x) for x in collect(['date', 'dates']) if normalize_date(x)])
    dfrom = collect(['date_from', 'after', 'since'])
    dto = collect(['date_to', 'before', 'until'])
    out['date_from'] = normalize_date(dfrom[0]) if dfrom else None
    out['date_to'] = normalize_date(dto[0]) if dto else None
    grp = collect(['doc_group', 'group', 'group_id'])
    out['doc_group'] = grp[0] if grp else None
    pg = collect(['page'])
    if pg:
        try:
            out['page'] = int(pg[0])
        except Exception:
            out['page'] = -1
    plo = collect(['page_from', 'page_min'])
    phi = collect(['page_to', 'page_max'])
    if plo or phi:
        try:
            out['page_from'] = int(plo[0]) if plo else None
            out['page_to'] = int(phi[0]) if phi else None
            out['page'] = None
        except Exception:
            out['page_from'], out['page_to'] = -1, -1
    sort = collect(['sort', 'sort_by', 'order_by'])
    if sort:
        sv = sort[0].casefold()
        alias = {'date': 'date', 'time': 'date', 'chronological': 'date', 'page': 'page', 'doc': 'doc', 'doc_id': 'doc', 'document': 'doc', 'category': 'category', 'author': 'author', 'score': 'score', 'relevance': 'score', 'rank': 'score'}
        out['sort'] = alias.get(sv, 'score')
    order = collect(['order', 'direction'])
    if order:
        ov = order[0].casefold()
        if ov in ('asc', 'ascending', 'oldest', 'earliest', '升序'):
            out['order'] = 'asc'
        elif ov in ('desc', 'descending', 'newest', 'latest', '降序'):
            out['order'] = 'desc'
    if out['sort'] != 'score' and not order:
        out['order'] = 'asc'
    for k in ['tags', 'entities', 'types', 'docs', 'categories', 'colors', 'authors', 'years', 'dates']:
        if out[k]:
            out['active'].append(k)
    for k in ['date_from', 'date_to', 'page', 'page_from', 'page_to', 'doc_group']:
        if out[k] not in (None, '', []):
            out['active'].append(k)
    return out


def filter_check(note, fl):
    failed = []
    if fl.get('tags'):
        have = {str(t).casefold() for t in note.get('tags') or []}
        if not set(fl['tags']).issubset(have):
            failed.append('tags')
    if fl.get('entities'):
        have = {str(e).casefold() for e in note.get('entities') or []}
        amap = fl.get('_alias_map') or {}
        ok_all = True
        for fe in fl['entities']:
            targets = {fe}
            for a, canon in amap.items():
                if str(canon).casefold() == fe or a == fe:
                    targets.add(a)
                    targets.add(str(canon).casefold())
            if not (targets & have):
                ok_all = False
                break
        if not ok_all:
            failed.append('entities')
    if fl.get('types'):
        if norm_type_name(note.get('annotation_type') or '') not in fl['types']:
            failed.append('types')
    if fl.get('docs'):
        nid = str(note.get('doc_id') or '').casefold()
        aid = str(note.get('annotation_id') or '').casefold()
        if nid not in fl['docs']:
            failed.append('docs')
    if fl.get('categories'):
        if str(note.get('category') or '').casefold() not in fl['categories']:
            failed.append('categories')
    if fl.get('colors'):
        cn = str(note.get('color_name') or '').casefold()
        if cn not in fl['colors']:
            failed.append('colors')
    if fl.get('authors'):
        have_a = []
        for x in [note.get('author')] + list(note.get('doc_authors') or []):
            if x:
                have_a.append(str(x).casefold())
        if not any(any(fa in ha for ha in have_a) for fa in fl['authors']):
            failed.append('authors')
    if fl.get('years'):
        y = note.get('doc_year')
        ys = str(y) if y is not None else str(note.get('date') or '')[:4]
        if ys not in fl['years']:
            failed.append('years')
    if fl.get('dates'):
        nd = normalize_date(note.get('date') or '')
        if nd not in fl['dates'] and 'date' not in failed:
            failed.append('date')
    if fl.get('date_from') or fl.get('date_to'):
        d = str(note.get('date') or '')
        ok = bool(d)
        if ok and fl.get('date_from') and d < str(fl['date_from']):
            ok = False
        if ok and fl.get('date_to') and d > str(fl['date_to']):
            ok = False
        if not ok:
            failed.append('date')
    if fl.get('page') is not None:
        try:
            if int(note.get('page')) != fl['page']:
                failed.append('page')
        except Exception:
            failed.append('page')
    if fl.get('page_from') is not None or fl.get('page_to') is not None:
        try:
            pv = int(note.get('page'))
            bad_p = False
            if fl.get('page_from') is not None and pv < int(fl['page_from']):
                bad_p = True
            if fl.get('page_to') is not None and pv > int(fl['page_to']):
                bad_p = True
            if bad_p and 'page' not in failed:
                failed.append('page')
        except Exception:
            if 'page' not in failed:
                failed.append('page')
    if fl.get('doc_group'):
        if str(note.get('doc_group') or '') != str(fl['doc_group']):
            failed.append('doc_group')
    return failed


SEARCH_MARKERS = ('哪些批注提到', '哪些笔记提到', '批注提到', '批注中提到', '批注提及', '笔记提到', '笔记提及', 'notes about', 'annotations about', 'annotation about', 'notes mentioning', 'annotations mentioning', 'which notes mention', 'which annotations mention', 'find notes', 'find annotations', 'search for', 'search notes', 'search annotations')
# Weak cues such as mention/提到/关于/about never override a structured intent on
# their own; when no structured cue exists the fallback is already a search.
WEAK_SEARCH_CUES = ('mentions', 'mention', '提到', '提及', '关于', 'about')


def detect_intent_detail(query_obj, fl):
    kind = str(query_obj.get('kind') or query_obj.get('intent') or query_obj.get('type') or '').strip().casefold()
    text = query_text(query_obj)
    low = text.casefold()
    if kind:
        if kind in INTENT_KINDS:
            return INTENT_KINDS[kind], 'explicit', []
        return 'search', 'explicit_default', []
    if fl.get('active'):
        return 'search', 'filters', []
    cands = []
    for intent, cues in TEXT_INTENTS:
        for cue in cues:
            if cue in low:
                if intent not in cands:
                    cands.append(intent)
                break
    if not cands:
        return 'search', 'default', []
    if any(m in low for m in SEARCH_MARKERS):
        return 'search', 'search_marker', cands
    return cands[0], 'text_cues', cands[1:]


def detect_intent(query_obj, fl):
    return detect_intent_detail(query_obj, fl)[0]


def query_text(query_obj):
    for k in ['text', 'query', 'question', 'keyword', 'keywords', 'q']:
        v = query_obj.get(k)
        if isinstance(v, (list, tuple)):
            return ' '.join(str(x) for x in v)
        if v:
            return str(v)
    return ''


def entity_alias_map(entity_lex):
    out = {}
    if isinstance(entity_lex, (list, tuple)):
        for item in entity_lex:
            if not isinstance(item, dict):
                continue
            canon = str(item.get('canonical') or item.get('name') or '')
            if not canon:
                continue
            out.setdefault(canon.casefold(), canon)
            for a in (item.get('aliases') or item.get('synonyms') or []):
                out.setdefault(str(a).casefold(), canon)
        return out
    if not isinstance(entity_lex, dict):
        return out
    for name, val in entity_lex.items():
        canon = str(name)
        out.setdefault(canon.casefold(), canon)
        if isinstance(val, str):
            out.setdefault(val.casefold(), canon)
        elif isinstance(val, (list, tuple)):
            for a in val:
                out.setdefault(str(a).casefold(), canon)
        elif isinstance(val, dict):
            for key in ['name', 'canonical']:
                if val.get(key):
                    out.setdefault(str(val[key]).casefold(), canon)
            for key in ['aliases', 'synonyms', 'variants', 'alt', 'zh']:
                v = val.get(key)
                if isinstance(v, str):
                    out.setdefault(v.casefold(), canon)
                elif isinstance(v, (list, tuple)):
                    for a in v:
                        out.setdefault(str(a).casefold(), canon)
    return out


from la_common import NOTE_CATEGORY_CUES
from la_notes import classify_category


def _edit_distance(a, b, cap=3):
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) >= cap:
        return cap
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        best = cur[0]
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if cur[j] < best:
                best = cur[j]
        if best >= cap:
            return cap
        prev = cur
    return prev[lb]


def suggest_terms(terms, vocab, max_n=5):
    out = []
    vlist = sorted(vocab)
    for t in terms:
        if len(t) < 3:
            continue
        lim = 2 if len(t) >= 5 else 1
        for v in vlist:
            if v == t or len(v) < 3:
                continue
            if t in v or v in t:
                d = 0
            else:
                d = _edit_distance(t, v, lim + 1)
            if d <= lim:
                out.append((d, -len(v), v))
    out.sort()
    res = []
    for d, nl, v in out:
        if v not in res:
            res.append(v)
        if len(res) >= max_n:
            break
    return res


def query_terms(qtext, alias_map):
    terms = []
    matched_entities = []
    low = qtext.casefold()
    for alias, canon in sorted(alias_map.items(), key=lambda kv: (-len(kv[0]), kv[0])):
        if len(alias) >= 2 and alias in low:
            if canon not in matched_entities:
                matched_entities.append(canon)
            for t in tokens(canon):
                terms.append(t)
    for t in tokenize_query(qtext):
        terms.append(t)
    return _uniq(terms), matched_entities


def infer_categories(qtext):
    low = qtext.casefold()
    cats = set()
    if isinstance(NOTE_CATEGORY_CUES, dict):
        for cat, cues in NOTE_CATEGORY_CUES.items():
            for cue in cues or []:
                if str(cue).casefold() in low:
                    cats.add(cat)
                    break
    try:
        cc = classify_category(qtext)
        if cc and cc not in ('general', 'other'):
            cats.add(cc)
    except Exception:
        pass
    return sorted(cats)


def run_search(index, notes, docs, qtext, fl, entity_lex, limit):
    notes_by_id = {n['id']: n for n in notes}
    alias_map = entity_alias_map(entity_lex)
    terms, matched_entities = query_terms(qtext, alias_map)
    inferred = [] if fl.get('categories') else infer_categories(qtext)
    postings = index.get('postings') or {}
    scores = {}
    matched = {}
    for t in terms:
        slot = postings.get(t) or {}
        for nid, s in slot.items():
            scores[nid] = scores.get(nid, 0.0) + float(s)
            lst = matched.setdefault(nid, [])
            if t not in lst:
                lst.append(t)
    nq = norm_key(qtext)
    phrase = len(nq) >= 4
    ent_low = {str(e).casefold() for e in matched_entities}
    for note in notes:
        nid = note['id']
        if phrase:
            hay = norm_key(' '.join([note.get('claim') or '', note.get('evidence_quote') or '', ' '.join(note.get('tags') or []), ' '.join(note.get('entities') or [])]))
            if nq in hay:
                scores[nid] = scores.get(nid, 0.0) + 1.5
                lst = matched.setdefault(nid, [])
                if 'phrase' not in lst:
                    lst.append('phrase')
        if ent_low:
            ents = {str(e).casefold() for e in note.get('entities') or []}
            hit = len(ent_low & ents)
            if hit:
                scores[nid] = scores.get(nid, 0.0) + 0.4 * hit
        if inferred and note.get('category') in inferred:
            scores[nid] = scores.get(nid, 0.0) + 0.5
    relaxed = []
    if not terms and not inferred and fl.get('active'):
        for note in notes:
            relaxed.append((0.0, note['id']))
    else:
        for nid, s in scores.items():
            if nid in notes_by_id and s > 0:
                relaxed.append((round6(s), nid))
    relaxed.sort(key=lambda x: (-x[0], x[1]))
    passed = []
    fail_counts = {}
    for s, nid in relaxed:
        failed = filter_check(notes_by_id[nid], fl)
        if failed:
            for f in failed:
                fail_counts[f] = fail_counts.get(f, 0) + 1
            continue
        passed.append((s, nid))
    groups = {}
    order = []
    for s, nid in passed:
        note = notes_by_id[nid]
        key = note.get('logical_id') or ('note:' + nid)
        g = groups.get(key)
        if g is None:
            groups[key] = {'score': s, 'note': note, 'members': [note]}
            order.append(key)
        else:
            g['members'].append(note)
    sort_mode = fl.get('sort') or 'score'
    sort_order = fl.get('order') or ('asc' if sort_mode != 'score' else 'desc')
    if sort_mode == 'score' and sort_order == 'asc':
        ordered = sorted([groups[k] for k in order], key=lambda g: (g['score'], g['note']['id']))
    else:
        ordered = sorted([groups[k] for k in order], key=lambda g: (-g['score'], g['note']['id']))
    if sort_mode in ('date', 'page', 'doc', 'category', 'author'):
        def _mode_val(g):
            note = g['note']
            if sort_mode == 'date':
                return (str(note.get('date') or ''),)
            if sort_mode == 'page':
                try:
                    return (int(note.get('page')),)
                except Exception:
                    return (10 ** 9,)
            if sort_mode == 'doc':
                return (str(note.get('doc_id') or ''),)
            if sort_mode == 'author':
                return (str(note.get('author') or ' '.join(note.get('doc_authors') or [])),)
            return (str(note.get('category') or ''),)
        ordered = sorted(ordered, key=_mode_val, reverse=(sort_order == 'desc'))
    hits = []
    for g in ordered[:limit]:
        note = g['note']
        m_terms = []
        for m in g['members']:
            for t in matched.get(m['id'], []):
                if t not in m_terms:
                    m_terms.append(t)
        hits.append({
            'note_id': note['id'], 'annotation_id': note.get('annotation_id'),
            'annotation_ids': sorted({m.get('annotation_id') for m in g['members'] if m.get('annotation_id')}),
            'note_ids': [m['id'] for m in g['members']],
            'logical_id': note.get('logical_id'), 'doc_id': note.get('doc_id'), 'doc_group': note.get('doc_group'),
            'category': note.get('category'), 'score': g['score'], 'matched_terms': sorted(m_terms),
            'claim': note.get('claim'), 'evidence_quote': note.get('evidence_quote'), 'evidence_status': note.get('evidence_status'),
            'page': note.get('page'), 'tags': note.get('tags') or [], 'entities': note.get('entities') or [],
            'annotation_type': note.get('annotation_type'), 'color_name': note.get('color_name'),
            'author': note.get('author'), 'date': note.get('date'), 'doc_year': note.get('doc_year'), 'doc_authors': note.get('doc_authors') or [],
        })
    recall_notes = []
    oov = [t for t in terms if t not in postings]
    for t in oov:
        recall_notes.append('term_not_in_vocabulary: ' + t)
    if not terms and not inferred and not fl.get('active'):
        recall_notes.append('empty_query_terms')
    if len(terms) == 1 and not inferred:
        recall_notes.append('single_term_query_low_precision')
    suggestions = {'did_you_mean': suggest_terms(oov or terms, postings.keys()), 'too_strict_filters': [], 'relaxed_match_count': len(relaxed), 'relaxed_top': [{'note_id': nid, 'score': s} for s, nid in relaxed[:limit]]}
    result = {'terms': terms, 'matched_entities': matched_entities, 'inferred_categories': inferred, 'sort': {'by': sort_mode, 'order': sort_order}}
    if hits:
        top = ', '.join([h['annotation_id'] or h['note_id'] for h in hits[:3]])
        answer = 'Matched %d candidate note(s), returned %d grouped hit(s); top: %s.' % (len(passed), len(hits), top)
        result.update({'status': 'answered', 'answer': answer, 'hits': hits, 'suggestions': None, 'recall_notes': recall_notes})
    else:
        if relaxed and fl.get('active'):
            for f in sorted(fail_counts):
                suggestions['too_strict_filters'].append(f)
        result.update({'status': 'not_found', 'answer': None, 'hits': [], 'suggestions': suggestions, 'recall_notes': recall_notes})
    return result


def answer_query(index, notes, docs, query_obj, entity_lex=None, structured=None, rules=None):
    query_obj = dict(query_obj or {})
    qid = str(query_obj.get('id') or query_obj.get('query_id') or '')
    nested = query_obj.get('filters') if isinstance(query_obj.get('filters'), dict) else {}
    top = {}
    for k in ['tags', 'tag', 'entities', 'entity', 'annotation_type', 'types', 'type', 'doc', 'doc_id', 'docs', 'category', 'categories', 'color', 'colors', 'author', 'authors', 'year', 'years', 'date', 'dates', 'date_from', 'date_to', 'after', 'before', 'since', 'until', 'page', 'page_from', 'page_to', 'page_min', 'page_max', 'doc_group', 'group', 'sort', 'sort_by', 'order', 'order_by', 'direction']:
        if k in query_obj:
            top[k] = query_obj[k]
    merged = dict(nested)
    for k, v in top.items():
        merged.setdefault(k, v)
    fl = filter_lists(merged)
    fl['_alias_map'] = entity_alias_map(entity_lex)
    qtext = query_text(query_obj)
    intent, intent_source, alt_intents = detect_intent_detail(query_obj, fl)
    try:
        limit = int(query_obj.get('limit') or query_obj.get('top_k') or merged.get('limit') or merged.get('top_k') or 10)
    except Exception:
        limit = 10
    limit = max(1, min(50, limit))
    fl_pub = {k: fl[k] for k in ['tags', 'entities', 'types', 'docs', 'categories', 'colors', 'authors', 'years', 'dates', 'date_from', 'date_to', 'page', 'page_from', 'page_to', 'doc_group'] if fl[k] not in (None, '', [])}
    if fl.get('sort') != 'score' or fl.get('order') != 'desc':
        fl_pub['sort'] = fl.get('sort')
        fl_pub['order'] = fl.get('order')
    out = {'query_id': qid, 'query': qtext, 'intent': intent, 'intent_source': intent_source, 'alternate_intents': alt_intents, 'limit': limit, 'filters': fl_pub}
    if intent == 'search':
        r = run_search(index, notes, docs, qtext, fl, entity_lex, limit)
        if r.get('status') == 'not_found' and alt_intents and isinstance(r.get('suggestions'), dict):
            r['suggestions']['intent_alternatives'] = list(alt_intents)
        out.update(r)
        return out
    sec = (structured or {}).get(intent)
    if not sec or not isinstance(sec, dict):
        if qtext and intent_source == 'text_cues' and index and notes:
            r = run_search(index, notes, docs, qtext, fl, entity_lex, limit)
            r['recall_notes'] = ['structured_section_missing_fallback_search'] + list(r.get('recall_notes') or [])
            out.update(r)
            out['intent'] = 'search'
            out['intent_source'] = 'fallback_search'
            out['alternate_intents'] = list(alt_intents) + [intent]
            return out
        out.update({'status': 'not_found', 'answer': None, 'hits': [], 'items': [], 'explanation': 'no structured section is available for intent ' + intent, 'suggestions': None, 'recall_notes': ['structured_section_missing']})
        return out
    items = sec.get('items')
    if not isinstance(items, list):
        items = []
    answer = sec.get('answer')
    status = 'answered' if (answer or items) else 'not_found'
    out.update({'status': status, 'answer': answer, 'hits': [], 'items': items, 'explanation': sec.get('explanation'), 'suggestions': None, 'recall_notes': []})
    return out


def answer_queries(index, notes, docs, queries, entity_lex=None, structured=None, rules=None):
    results = []
    for qi, q in enumerate(queries or []):
        if isinstance(q, str):
            q = {'text': q}
        q = dict(q or {})
        if not q.get('id'):
            q['id'] = 'Q%02d' % (qi + 1)
        results.append(answer_query(index, notes, docs, q, entity_lex, structured, rules))
    return results
