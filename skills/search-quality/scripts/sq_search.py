'''search-quality: deterministic screening, ranking, dedup and omission ledger (stdlib only).'''
from __future__ import annotations
import re

STOPWORDS = set('the and for with from that this these those are was were been being have has had not but into among between during after before over under about more most less least can may might should would could does did done also our their its it is an or of in on to by as at if then than we you they he she all any each other such only own same so too very just'.split())
CJK_RUN = re.compile('[' + chr(0x4e00) + '-' + chr(0x9fff) + ']+')
LATIN_WORD = re.compile('[a-z][a-z0-9]+')
NON_ALNUM = re.compile('[^a-z0-9' + chr(0x4e00) + '-' + chr(0x9fff) + ']+')
FIELD_WEIGHTS = (('title', 4), ('keywords', 3), ('abstract', 2), ('body', 1))
INCLUDE_THRESHOLD = 2.0
BORDERLINE_THRESHOLD = 1.0
CJK_GLOSSARY = (
    ('高血压', ('hypertension', 'blood pressure')),
    ('血压', ('blood pressure',)),
    ('糖尿病', ('diabetes',)),
    ('远程监测', ('telemonitoring', 'telehealth', 'remote monitoring')),
    ('远程医疗', ('telemedicine', 'telehealth')),
    ('随机对照', ('randomized controlled trial', 'randomised controlled trial')),
    ('随机', ('randomized', 'randomly assigned')),
    ('对照', ('control group', 'control')),
    ('队列研究', ('cohort study',)),
    ('队列', ('cohort',)),
    ('病例对照', ('case-control',)),
    ('横断面', ('cross-sectional',)),
    ('系统评价', ('systematic review',)),
    ('荟萃分析', ('meta-analysis',)),
    ('meta分析', ('meta-analysis',)),
    ('综述', ('review',)),
    ('指南', ('guideline',)),
    ('干预', ('intervention',)),
    ('治疗', ('treatment', 'therapy')),
    ('疗效', ('efficacy', 'effectiveness')),
    ('预后', ('prognosis', 'outcome')),
    ('筛查', ('screening',)),
    ('诊断', ('diagnosis', 'diagnostic')),
    ('预防', ('prevention',)),
    ('疫苗', ('vaccine', 'vaccination')),
    ('感染', ('infection',)),
    ('心血管', ('cardiovascular',)),
    ('卒中', ('stroke',)),
    ('肥胖', ('obesity',)),
    ('吸烟', ('smoking',)),
    ('运动', ('exercise',)),
    ('饮食', ('diet',)),
    ('睡眠', ('sleep',)),
    ('儿童', ('children',)),
    ('老年', ('older adults', 'elderly')),
    ('孕妇', ('pregnancy', 'pregnant')),
    ('肿瘤', ('cancer', 'tumor')),
    ('抑郁', ('depression',)),
    ('焦虑', ('anxiety',)),
    ('患者', ('patients',)),
    ('机器学习', ('machine learning',)),
    ('人工智能', ('artificial intelligence',)),
    ('问卷', ('questionnaire', 'survey')),
    ('护理', ('nursing',)),
    ('安全性', ('safety',)),
    ('依从性', ('adherence', 'compliance')),
)

def stem(w):
    if len(w) > 4 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 4 and w.endswith('es') and not w.endswith('ses'):
        return w[:-1]
    if len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
        return w[:-1]
    return w

def tokenize(text):
    low = str(text).lower()
    toks = []
    for m in LATIN_WORD.finditer(low):
        w = m.group(0)
        if len(w) < 3 or w in STOPWORDS:
            continue
        toks.append(stem(w))
    for m in CJK_RUN.finditer(low):
        run = m.group(0)
        if len(run) == 1:
            toks.append(run)
        else:
            for i in range(len(run) - 1):
                toks.append(run[i:i + 2])
    return toks

def query_terms(query):
    seen = []
    for t in tokenize(query):
        if t not in seen:
            seen.append(t)
    low = str(query or '')
    if CJK_RUN.search(low):
        for zh, ens in CJK_GLOSSARY:
            if zh in low:
                for en in ens:
                    for t in tokenize(en):
                        if t not in seen:
                            seen.append(t)
    return seen

def _norm_title(title):
    return NON_ALNUM.sub('', str(title).lower())

def _norm_doi(doi):
    d = str(doi or '').strip().lower()
    d = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:[ \t]*)', '', d)
    return d.rstrip('.')

def dedup_key(cand):
    d = _norm_doi(cand.get('doi'))
    if d:
        return 'doi:' + d
    t = _norm_title(cand.get('title'))
    if len(t) >= 8:
        return 'title:' + t
    return 'id:' + str(cand.get('doc_id'))

AVAIL_ORDER = {'full_text': 0, 'abstract_only': 1, 'restricted': 2, 'metadata_only': 3}

def _field_tokens(cand):
    return {
        'title': set(tokenize(cand.get('title', ''))),
        'keywords': set(tokenize(' '.join(cand.get('keywords', [])))),
        'abstract': set(tokenize(cand.get('abstract', ''))),
        'body': set(tokenize(' '.join(b.get('text', '') for b in cand.get('blocks', [])))),
    }

def score_candidate(cand, q_terms):
    fields = _field_tokens(cand)
    matched = {}
    score = 0.0
    for t in q_terms:
        best_w = 0
        best_f = None
        for name, w in FIELD_WEIGHTS:
            if t in fields[name] and w > best_w:
                best_w = w
                best_f = name
        if best_f:
            matched[t] = best_f
            score += best_w
    title_low = str(cand.get('title', '')).lower()
    q_clean = ' '.join(str(' ' + str(q_terms)).split())
    return round(score, 3), matched, fields

def _phrase_in_text(phrase, text):
    p = ' '.join(str(phrase).lower().split())
    t = ' '.join(str(text).lower().split())
    if not p:
        return False
    if not p.isascii():
        return p in t
    pt = [stem(w) for w in re.findall('[a-z0-9]+', p) if w not in STOPWORDS]
    if not pt:
        return False
    tt = set(tokenize(t))
    return all(w in tt for w in pt)

def is_filter_phrase(phrase):
    s = str(phrase).strip()
    if not s or s.endswith('.') and len(s.split()) > 8:
        return False
    if len(s.split()) > 8:
        return False
    return True

def _detect_conflicts(case):
    conflicts = []
    by_id = {}
    by_doi = {}
    by_title = {}
    for c in case.get('candidates', []):
        by_id.setdefault(c['doc_id'], []).append(c)
        d = _norm_doi(c.get('doi'))
        if d:
            by_doi.setdefault(d, []).append(c)
        t = _norm_title(c.get('title'))
        if len(t) >= 8:
            by_title.setdefault(t, []).append(c)
    for did, group in sorted(by_id.items()):
        if len(group) > 1:
            titles = sorted(set(_norm_title(c.get('title')) for c in group))
            years = sorted(set(str(c.get('year')) for c in group))
            if len(titles) > 1 or len(years) > 1:
                conflicts.append({'type': 'same_id_different_metadata', 'doc_ids': [did],
                                  'detail': 'repeated id with differing title/year; kept as separate input records'})
    for doi, group in sorted(by_doi.items()):
        if len(group) > 1:
            titles = sorted(set(_norm_title(c.get('title')) for c in group))
            years = sorted([c.get('year') for c in group if c.get('year') is not None])
            bad_year = bool(years) and (max(years) - min(years) > 1)
            if len(titles) > 1 or bad_year:
                conflicts.append({'type': 'same_doi_different_metadata', 'doc_ids': sorted(c['doc_id'] for c in group),
                                  'detail': 'same DOI but differing title or year; duplicate merged, conflict flagged for review'})
    for t, group in sorted(by_title.items()):
        dois = sorted(set(_norm_doi(c.get('doi')) for c in group if _norm_doi(c.get('doi'))))
        if len(dois) > 1:
            conflicts.append({'type': 'same_title_different_doi', 'doc_ids': sorted(c['doc_id'] for c in group),
                              'detail': 'identical title with different DOIs; kept separate, flagged for review'})
    return conflicts

def _reference_graph(case):
    cands = case.get('candidates', [])
    doi_map = {}
    title_map = {}
    for c in cands:
        d = _norm_doi(c.get('doi'))
        if d and d not in doi_map:
            doi_map[d] = c['doc_id']
        t = _norm_title(c.get('title'))
        if len(t) >= 8 and t not in title_map:
            title_map[t] = c['doc_id']
    ref_index = []
    cites = {}
    cited_by = {}
    edges = []
    counter = 0
    unresolved = 0
    self_refs = 0
    for c in cands:
        src = c['doc_id']
        for ref in (c.get('references') or []):
            counter += 1
            rid = 'R%04d' % counter
            rd = _norm_doi(ref.get('doi'))
            rt = _norm_title(ref.get('title'))
            target = doi_map.get(rd) if rd else None
            via = 'doi' if target else None
            if target is None and len(rt) >= 8 and rt in title_map:
                target = title_map[rt]
                via = 'title'
            self_ref = bool(target == src)
            if self_ref:
                self_refs += 1
            entry = {'ref_id': rid, 'source_doc_id': src, 'ref_key': ref.get('ref_key'),
                     'doi': ref.get('doi', ''), 'title': ref.get('title', ''), 'year': ref.get('year'),
                     'venue': ref.get('venue', ''), 'authors': list(ref.get('authors', [])),
                     'resolved_doc_id': target, 'match_by': via, 'self_reference': self_ref}
            ref_index.append(entry)
            if target and not self_ref:
                if target not in cites.setdefault(src, []):
                    cites[src].append(target)
                if src not in cited_by.setdefault(target, []):
                    cited_by[target].append(src)
                edges.append({'from': src, 'to': target, 'via': via, 'ref_id': rid})
            elif not target:
                unresolved += 1
    stats = {'references_total': counter, 'resolved_in_corpus': counter - unresolved,
             'unresolved_external_or_missing': unresolved, 'self_references': self_refs,
             'edges': len(edges),
             'note': 'only references present in the supplied records were linked; external references are not fetched or verified'}
    return ref_index, {'cites': cites, 'cited_by': cited_by}, edges, stats



def _graph_values(case):
    wf = case.get('workflow_input') or {}
    out = []
    for k, v in wf.items():
        low = str(k).lower()
        if v in (None, '', [], {}):
            continue
        if ('reference' in low or 'citation' in low or 'ref_' in low) and ('graph' in low or 'network' in low or low in ('references_index',)):
            out.append((str(k), v))
    return out

def _edge_from(e, keys):
    for k in keys:
        if k in e and e[k] not in (None, '', [], {}):
            v = e[k]
            if isinstance(v, dict):
                v = v.get('id') or v.get('doc_id') or v.get('node_id') or v.get('key') or ''
            if isinstance(v, (str, int)):
                return str(v).strip()
    return ''

def _merge_input_graph(case, ref_index, ref_maps, ref_edges, ref_stats):
    gvals = _graph_values(case)
    if not gvals:
        return
    cands = case.get('candidates', [])
    docs = set(c['doc_id'] for c in cands)
    doi_map = {}
    title_map = {}
    for c in cands:
        d = _norm_doi(c.get('doi'))
        if d and d not in doi_map:
            doi_map[d] = c['doc_id']
        t = _norm_title(c.get('title'))
        if len(t) >= 8 and t not in title_map:
            title_map[t] = c['doc_id']
    nodes = {}
    node_total = 0
    raw_edges = []
    keys_seen = []
    for gk, gv in gvals:
        keys_seen.append(gk)
        shapes = []
        if isinstance(gv, list):
            shapes.append({'edges': gv})
        elif isinstance(gv, dict):
            nested = None
            for wk in ('reference_graph', 'graph', 'citation_graph', 'data', 'graph_data'):
                if isinstance(gv.get(wk), (dict, list)):
                    nested = gv[wk]
                    break
            if isinstance(nested, list):
                shapes.append({'edges': nested})
            elif isinstance(nested, dict):
                shapes.append(nested)
            shapes.append(gv)
        for sh in shapes:
            nd = sh.get('nodes')
            if isinstance(nd, dict):
                for nid, meta in nd.items():
                    node_total += 1
                    if isinstance(meta, dict):
                        nodes[str(meta.get('id') or meta.get('doc_id') or nid)] = meta
                    else:
                        nodes[str(nid)] = {}
            elif isinstance(nd, list):
                for meta in nd:
                    if isinstance(meta, dict):
                        nid = meta.get('id') or meta.get('doc_id') or meta.get('key') or meta.get('doi')
                        if nid is not None:
                            node_total += 1
                            nodes[str(nid)] = meta
            ed = sh.get('edges') or sh.get('links') or sh.get('relations') or sh.get('citations')
            if isinstance(ed, dict):
                ed = [dict(v, **({'from': k} if isinstance(v, dict) and not any(x in v for x in ('from', 'source', 'source_doc_id', 'citing')) else {})) for k, v in ed.items()]
            if isinstance(ed, list):
                raw_edges.extend(x for x in ed if isinstance(x, dict))

    def resolve(node_id, meta=None):
        if not node_id:
            return None
        if node_id in docs:
            return node_id
        m = meta if isinstance(meta, dict) else nodes.get(node_id) or {}
        d = _norm_doi(m.get('doi') or m.get('DOI'))
        if d and d in doi_map:
            return doi_map[d]
        t = _norm_title(m.get('title'))
        if len(t) >= 8 and t in title_map:
            return title_map[t]
        return None

    counts = ref_maps.setdefault('input_counts', {})
    total = 0
    resolved = 0
    unresolved = 0
    self_refs = 0
    appended = 0
    ext_source = 0
    for e in raw_edges:
        total += 1
        a_raw = _edge_from(e, ('from', 'from_doc', 'from_doc_id', 'source', 'source_doc_id', 'citing', 'citing_doc_id', 'citer', 'src', 'source_id'))
        b_raw = _edge_from(e, ('to', 'to_doc', 'to_doc_id', 'target', 'target_doc_id', 'cited', 'cited_doc_id', 'cited_by', 'dst', 'target_id', 'reference', 'ref'))
        rel = str(e.get('relation') or e.get('type') or e.get('edge_type') or 'cites').lower()
        direction = 'cites'
        if 'cited_by' in rel or rel in ('citedby', 'cited-by'):
            direction = 'cited_by'
        if direction == 'cited_by':
            a_raw, b_raw = b_raw, a_raw
        a = resolve(a_raw)
        b = resolve(b_raw)
        if a is None:
            ext_source += 1
            continue
        appended += 1
        rid = 'G%04d' % appended
        via = str(e.get('via') or e.get('match_by') or ('id' if a_raw in docs or b_raw in docs else 'input_graph'))
        is_self = bool(b == a)
        ref_index.append({'ref_id': rid, 'source_doc_id': a, 'ref_key': e.get('ref_key') or e.get('id'),
                          'doi': e.get('doi', ''), 'title': e.get('title', ''), 'year': e.get('year'),
                          'venue': e.get('venue', ''), 'authors': list(e.get('authors', []) or []),
                          'resolved_doc_id': b, 'match_by': via, 'self_reference': is_self,
                          'origin': 'input_reference_graph'})
        counts.setdefault(a, []).append(rid)
        if is_self:
            self_refs += 1
        elif b is not None:
            resolved += 1
            if b not in ref_maps['cites'].setdefault(a, []):
                ref_maps['cites'][a].append(b)
            if a not in ref_maps['cited_by'].setdefault(b, []):
                ref_maps['cited_by'][b].append(a)
            ref_edges.append({'from': a, 'to': b, 'via': via, 'ref_id': rid, 'origin': 'input_reference_graph'})
        else:
            unresolved += 1
    ref_stats['references_total'] = int(ref_stats.get('references_total', 0)) + appended
    ref_stats['resolved_in_corpus'] = int(ref_stats.get('resolved_in_corpus', 0)) + resolved
    ref_stats['unresolved_external_or_missing'] = int(ref_stats.get('unresolved_external_or_missing', 0)) + unresolved
    ref_stats['self_references'] = int(ref_stats.get('self_references', 0)) + self_refs
    ref_stats['edges'] = len(ref_edges)
    ref_stats['input_graph_present'] = True
    ref_stats['input_graph'] = {
        'source_keys': keys_seen, 'nodes_total': node_total, 'edges_total': total,
        'edges_indexed': appended, 'edges_resolved_in_corpus': resolved,
        'edges_external_or_unresolved': unresolved + ext_source,
        'applied': False,
        'note': 'input reference graph echoed and indexed as supplied; no new citations fetched, verified or inferred',
    }

def _enrich_candidate(keeper, donors):
    changed = False
    for d in donors:
        for k in ('abstract', 'study_type_declared'):
            if not keeper.get(k) and d.get(k):
                keeper[k] = d[k]
                changed = True
        if keeper.get('year') is None and d.get('year') is not None:
            keeper['year'] = d['year']
            changed = True
        for k in ('venue', 'doi'):
            if not keeper.get(k) and d.get(k):
                keeper[k] = d[k]
                changed = True
        if not keeper.get('title') and d.get('title'):
            keeper['title'] = d['title']
            changed = True
        for k in ('authors', 'keywords', 'urls'):
            if not keeper.get(k) and d.get(k):
                keeper[k] = list(d[k])
                changed = True
        if not keeper.get('blocks') and d.get('blocks') and d.get('availability') == 'full_text':
            keeper['blocks'] = list(d['blocks'])
            keeper['availability'] = d.get('availability', keeper.get('availability'))
            keeper['source_kind'] = d.get('source_kind', keeper.get('source_kind'))
            changed = True
    if changed:
        missing = list(keeper.get('missing_fields') or [])
        present = {'title': keeper.get('title'), 'abstract': keeper.get('abstract'), 'year': keeper.get('year'),
                   'venue': keeper.get('venue'), 'authors': keeper.get('authors'), 'doi': keeper.get('doi')}
        missing = [m for m in missing if not present.get(m)]
        if keeper.get('urls') or keeper.get('doi') or any(keeper.get('extra', {}).get(k) for k in ('pmid', 'pmcid', 'pmc', 'arxiv_id', 'arxiv', 'openalex_id')):
            missing = [m for m in missing if m != 'identifier_url']
        keeper['missing_fields'] = missing
        notes = list(keeper.get('notes') or [])
        if 'metadata_enriched_from_duplicate_record' not in notes:
            notes.append('metadata_enriched_from_duplicate_record')
        keeper['notes'] = notes
    return changed

def screen_case(case):
    query = case.get('query', '')
    q_terms = query_terms(query)
    crit = case.get('criteria') or {}
    ymin, ymax = crit.get('year_min'), crit.get('year_max')
    excl_raw = crit.get('exclude', []) or []
    excl = [e for e in excl_raw if is_filter_phrase(e)]
    ignored_excl = [e for e in excl_raw if not is_filter_phrase(e)]
    notes = []
    if ignored_excl:
        notes.append('long exclusion criteria not auto-applied; review manually: ' + str(len(ignored_excl)))
    has_cjk = bool(CJK_RUN.search(str(query or '')))
    if has_cjk:
        notes.append('cjk_query_terms_expanded_with_bilingual_glossary')
    if not q_terms:
        notes.append('query_empty_or_no_terms; decisions fall back to borderline_review')
    cands = case.get('candidates', [])
    ref_index, ref_maps, ref_edges, ref_stats = _reference_graph(case)
    _merge_input_graph(case, ref_index, ref_maps, ref_edges, ref_stats)
    prelim = []
    for c in cands:
        score, matched, _ = score_candidate(c, q_terms)
        prelim.append({'cand': c, 'score': score, 'matched': matched, 'key': dedup_key(c)})
    groups = {}
    for p in prelim:
        groups.setdefault(p['key'], []).append(p)
    duplicate_of = {}
    for key, group in groups.items():
        if len(group) < 2:
            continue
        c = group[0]['cand']
        ordered = sorted(group, key=lambda p: (AVAIL_ORDER.get(p['cand']['availability'], 9), -p['score'],
                                               -(p['cand'].get('year') or 0), str(p['cand']['doc_id'])))
        keep = ordered[0]['cand']['doc_id']
        for p in ordered[1:]:
            duplicate_of[p['cand']['doc_id']] = keep
        if _enrich_candidate(ordered[0]['cand'], [p['cand'] for p in ordered[1:]]):
            try:
                sc2, mt2, _ = score_candidate(ordered[0]['cand'], q_terms)
                ordered[0]['score'] = sc2
                ordered[0]['matched'] = mt2
            except Exception:
                pass
    screened = []
    for p in prelim:
        c = p['cand']
        did = c['doc_id']
        codes = []
        reasons = []
        decision = None
        if not c.get('title') and not c.get('abstract'):
            decision = 'exclude'
            codes.append('missing_metadata')
            reasons.append('no title and no abstract')
        if ymin is not None and (c.get('year') is None or c['year'] < ymin):
            decision = 'exclude'
            codes.append('year_out_of_range')
            reasons.append('year ' + str(c.get('year')) + ' below min ' + str(ymin))
        if ymax is not None and c.get('year') is not None and c['year'] > ymax:
            decision = 'exclude'
            codes.append('year_out_of_range')
            reasons.append('year ' + str(c.get('year')) + ' above max ' + str(ymax))
        haystack = (str(c.get('title', '')) + ' ' + str(c.get('abstract', '')) + ' ' + ' '.join(str(k) for k in c.get('keywords', []))).strip()
        for e in excl:
            if _phrase_in_text(e, haystack):
                decision = 'exclude'
                codes.append('exclusion_criterion')
                reasons.append('matched exclusion criterion: ' + e)
        dup = duplicate_of.get(did)
        if dup:
            decision = 'exclude'
            codes.append('duplicate_record')
            reasons.append('duplicate of ' + dup + ' (same DOI or title); kept record with fuller text / higher score')
        if decision is None:
            if not q_terms:
                decision = 'borderline_review'
                codes.append('query_missing')
                reasons.append('query missing; ranked by metadata only, needs human screening')
            elif p['score'] >= INCLUDE_THRESHOLD:
                decision = 'include'
                codes.append('relevant_by_lexical_rank')
                reasons.append('weighted query overlap ' + str(p['score']) + ' >= ' + str(INCLUDE_THRESHOLD))
            elif p['score'] >= BORDERLINE_THRESHOLD:
                decision = 'borderline_review'
                codes.append('weak_query_overlap')
                reasons.append('weighted query overlap ' + str(p['score']) + ' in [1, 2); needs human screening')
            elif has_cjk:
                decision = 'borderline_review'
                codes.append('cross_language_low_overlap')
                reasons.append('query contains CJK text and no glossary-expanded query term matched; needs human screening rather than silent exclusion')
            else:
                decision = 'exclude'
                codes.append('no_query_overlap')
                reasons.append('no query term found in metadata or text')
        screened.append({
            'doc_id': did, 'title': c.get('title', ''), 'year': c.get('year'), 'venue': c.get('venue', ''),
            'doi': c.get('doi', ''), 'authors': c.get('authors', []), 'availability': c.get('availability'),
            'study_type_declared': c.get('study_type_declared', ''), 'missing_fields': list(c.get('missing_fields', [])),
            'score': p['score'], 'matched_terms': p['matched'], 'decision': decision,
            'reason_codes': codes, 'reason': '; '.join(reasons), 'duplicate_of': dup,
            'urls': list(c.get('urls', [])), 'identifiers': dict(c.get('extra', {})),
            'keywords': list(c.get('keywords', [])),
            'reference_count': len(c.get('references') or []) + len(ref_maps.get('input_counts', {}).get(did, [])),
            'references_resolved': list(ref_maps['cites'].get(did, [])),
            'cited_by_in_corpus': list(ref_maps['cited_by'].get(did, [])),
            'source': {'kind': c.get('source_kind'), 'notes': c.get('notes', [])},
        })
    order = {'include': 0, 'borderline_review': 1, 'exclude': 2}
    screened.sort(key=lambda s: (order[s['decision']], -s['score'], -(s['year'] or 0), s['doc_id']))
    for i, s in enumerate(screened):
        s['rank'] = i + 1
    omissions = []
    for s in screened:
        if s['duplicate_of']:
            omissions.append({'doc_id': s['doc_id'], 'reason_code': 'duplicate_record',
                              'detail': 'merged into ' + s['duplicate_of'], 'affects_decision': True})
        if s['decision'] == 'exclude':
            for code in s['reason_codes']:
                if code != 'duplicate_record':
                    omissions.append({'doc_id': s['doc_id'], 'reason_code': code, 'detail': s['reason'], 'affects_decision': True})
        if s['missing_fields']:
            omissions.append({'doc_id': s['doc_id'], 'reason_code': 'missing_metadata',
                              'detail': 'missing fields: ' + ', '.join(s['missing_fields']),
                              'affects_decision': not bool(s['title'] or s['abstract'])})
        if s['availability'] != 'full_text':
            omissions.append({'doc_id': s['doc_id'], 'reason_code': 'limited_availability',
                              'detail': s['availability'] + '; full-text checkpoints abstain', 'affects_decision': False})
    counts = {'total': len(screened), 'include': 0, 'borderline_review': 0, 'exclude': 0}
    for s in screened:
        counts[s['decision']] = counts.get(s['decision'], 0) + 1
    return {
        'method': 'weighted_lexical_rank_v1',
        'query': query, 'query_terms': q_terms,
        'criteria': {'year_min': ymin, 'year_max': ymax, 'exclude_applied': excl, 'exclude_manual': ignored_excl,
                     'include_noted': crit.get('include', [])},
        'thresholds': {'include': INCLUDE_THRESHOLD, 'borderline': BORDERLINE_THRESHOLD},
        'field_weights': dict(FIELD_WEIGHTS),
        'ranking_basis': 'decision group, then weighted lexical score desc, year desc, doc_id asc; dedup by DOI or normalized title keeping fuller text',
        'counts': counts, 'screened': screened,
        'omissions': omissions, 'conflicts': _detect_conflicts(case), 'notes': notes,
        'references': ref_index,
        'reference_graph': {'stats': ref_stats, 'edges': ref_edges},
        'tracking_input': case.get('workflow_input') or {},
    }

def naive_screen(case):
    q = set(query_terms(case.get('query', '')))
    rows = []
    for c in case.get('candidates', []):
        hits = len(q & set(tokenize(c.get('title', ''))))
        rows.append({'doc_id': c['doc_id'], 'title': c.get('title', ''), 'hits': hits,
                     'decision': 'include' if hits > 0 else 'exclude'})
    rows.sort(key=lambda r: (-r['hits'], r['doc_id']))
    return {'method': 'naive_title_keyword_count', 'query_terms': sorted(q),
            'included': [r['doc_id'] for r in rows if r['decision'] == 'include'], 'rows': rows,
            'dedup': False, 'year_filter': False, 'exclude_criteria': False, 'metadata_notes': False}
