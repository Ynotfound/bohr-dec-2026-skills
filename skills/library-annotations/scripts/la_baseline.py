'''Naive keyword baseline and gold-metric scoring for the library-annotations skill.'''
import json

from la_common import round6, sha256_text, tokenize_query, tokens, truncate
from la_extract import build_doc_lookup, extract_case, resolve_doc_ref

RESTRICTED = ('confidential', 'restricted', 'private', 'secret', 'internal', 'embargo', '机密', '保密', '受限')


def _restricted(doc):
    a = str(doc.get('access') or '').casefold()
    return any(m in a for m in RESTRICTED)


def naive_pipeline(case, case_dir):
    extracted = extract_case(case, case_dir)
    docs = extracted['docs']
    lookup = build_doc_lookup(docs)
    restricted = {d['id'] for d in docs if _restricted(d)}
    doc_by_id = {d['id']: d for d in docs}
    anns = []
    for a in extracted['annotations']:
        if a.get('doc_id') in restricted:
            continue
        d = doc_by_id.get(a.get('doc_id'))
        q = a.get('quote_raw') or ''
        page = a.get('page_claim')
        verified = False
        if d and q and page is not None:
            for pg in d.get('pages') or []:
                if pg.get('page') == page:
                    if q.lower() in (pg.get('text') or '').lower():
                        verified = True
                    break
        anns.append({'id': a['id'], 'doc_id': a.get('doc_id'), 'annotation_type': 'mark', 'type_status': 'unmapped_naive', 'color_name': str(a.get('color_raw') or '').lower() or None, 'color_meaning': None, 'color_known': bool(a.get('color_raw')), 'quote_raw': q, 'comment': a.get('comment'), 'verified': verified, 'page': page, 'match_mode': 'exact_naive' if verified else 'claimed_page_only', 'flags': [], 'tags': [], 'doc_status': 'raw'})
    notes = []
    seq = 0
    for a in anns:
        seq += 1
        notes.append({'id': 'N%03d' % seq, 'annotation_id': a['id'], 'annotation_ids': [a['id']], 'logical_id': None, 'doc_id': a['doc_id'], 'category': 'unclassified', 'claim': truncate(a.get('quote_raw') or '', 300), 'evidence_quote': a.get('quote_raw'), 'evidence_status': 'verified' if a['verified'] else 'not_found', 'page': a.get('page'), 'tags': [], 'entities': []})
    raw_prov = None
    for key in ['structured_notes', 'provided_notes', 'notes', 'reading_notes']:
        v = case.get(key)
        if isinstance(v, list) and any(isinstance(it, dict) and (it.get('claim') or it.get('statement')) for it in v):
            raw_prov = v
            break
    for it in raw_prov or []:
        if not isinstance(it, dict) or not (it.get('claim') or it.get('statement')):
            continue
        seq += 1
        nid = str(it.get('id') or ('C%02d' % seq))
        doc_ref = it.get('doc') or it.get('doc_id') or it.get('document')
        did, st = resolve_doc_ref(docs, lookup, doc_ref)
        if did in restricted:
            continue
        aid = it.get('annotation_id') or it.get('from_annotation')
        if isinstance(aid, list):
            aid = aid[0] if aid else None
        notes.append({'id': nid, 'annotation_id': aid, 'annotation_ids': [aid] if aid else [], 'logical_id': None, 'doc_id': did, 'category': 'unclassified', 'claim': str(it.get('claim') or it.get('statement') or ''), 'evidence_quote': it.get('evidence_quote') or it.get('evidence'), 'evidence_status': 'verified', 'page': it.get('page'), 'tags': [], 'entities': []})
    links = []
    lseq = 0
    toks = [set(tokens(' '.join([n.get('claim') or '', n.get('evidence_quote') or '']))) for n in notes]
    for i in range(len(notes)):
        for j in range(i + 1, len(notes)):
            sh = sorted(toks[i] & toks[j])
            if not sh:
                continue
            lseq += 1
            links.append({'id': 'L%03d' % lseq, 'source': notes[i]['id'], 'target': notes[j]['id'], 'type': 'shared_token', 'status': 'accepted', 'weight': 1.0, 'reason': 'any shared token', 'basis': {'shared_terms': sh[:8]}})
    qr = []
    for qi, q in enumerate(extracted.get('queries') or []):
        qid = q.get('id') or ('Q%02d' % (qi + 1))
        qtext = q.get('query') or ''
        qt = tokenize_query(qtext)
        scored = []
        for nt in notes:
            hay = set(tokens(' '.join([nt.get('claim') or '', nt.get('evidence_quote') or ''])))
            hit_terms = sorted({t for t in qt if t in hay})
            if hit_terms:
                scored.append((-len(hit_terms), nt['id'], nt, hit_terms))
        scored.sort(key=lambda x: (x[0], x[1]))
        hits = []
        for neg, nid, nt, mt in scored[:5]:
            hits.append({'note_id': nid, 'annotation_id': nt.get('annotation_id'), 'annotation_ids': nt.get('annotation_ids') or ([nt['annotation_id']] if nt.get('annotation_id') else []), 'score': -neg, 'matched_terms': mt, 'claim': nt.get('claim'), 'evidence_quote': nt.get('evidence_quote')})
        if hits:
            qr.append({'query_id': qid, 'query': qtext, 'intent': 'keyword_naive', 'status': 'answered', 'answer': 'Found %d matching note(s) by keyword.' % len(hits), 'hits': hits, 'items': [], 'suggestions': None})
        else:
            qr.append({'query_id': qid, 'query': qtext, 'intent': 'keyword_naive', 'status': 'not_found', 'answer': None, 'hits': [], 'items': [], 'suggestions': None})
    return {'case_id': extracted['case_id'], 'baseline': 'naive_keyword', 'status': 'partial', 'annotations': anns, 'notes': notes, 'links': links, 'query_results': qr, 'conflicts': [], 'summary': {'document_count': len(docs), 'annotation_count': len(anns), 'note_count': len(notes), 'link_count': len(links), 'query_count': len(qr)}}


def _frac(a, b):
    return round6(float(a) / float(b)) if b else 0.0


def _pairs(seq):
    out = set()
    for p in seq or []:
        if isinstance(p, (list, tuple)) and len(p) == 2:
            out.add(tuple(sorted((str(p[0]), str(p[1])))))
    return out


def _hit_ids(h):
    ids = list(h.get('annotation_ids') or [])
    if not ids and h.get('annotation_id'):
        ids = [h['annotation_id']]
    return ids


def _query_ok(q, exp):
    if q.get('status') != exp.get('status'):
        return False
    if exp.get('status') == 'answered':
        hits = q.get('hits') or []
        if exp.get('top_k'):
            want = [tuple(sorted(w)) for w in exp['top_k']]
            got = [tuple(sorted(_hit_ids(h))) for h in hits[:len(want)]]
            if got != want:
                return False
        lim = int(exp.get('within_top') or 1000)
        for aid in exp.get('must_include') or []:
            if not any(aid in _hit_ids(h) for h in hits[:lim]):
                return False
        if exp.get('must_mention'):
            blob = json.dumps({'answer': q.get('answer'), 'items': q.get('items')}, ensure_ascii=False)
            for tok in exp['must_mention']:
                if tok not in blob:
                    return False
    return True


def score_result(result, gold):
    anns = {a.get('id'): a for a in result.get('annotations') or []}
    notes = result.get('notes') or []
    queries = {q.get('query_id'): q for q in result.get('query_results') or []}
    links = result.get('links') or []
    conflicts = result.get('conflicts') or []
    g_ann = gold.get('annotations') or {}
    n_anchor = len(g_ann)
    anchor_ok = 0
    type_tot = 0
    type_ok = 0
    cm_tot = 0
    cm_ok = 0
    conflict_tot = 0
    conflict_ok = 0
    for aid in sorted(g_ann):
        exp = g_ann[aid]
        a = anns.get(aid)
        if a is not None and bool(a.get('verified')) == bool(exp.get('verified', True)) and a.get('page') == exp.get('page'):
            anchor_ok += 1
        if 'annotation_type' in exp:
            type_tot += 1
            if a is not None and a.get('annotation_type') == exp['annotation_type']:
                type_ok += 1
        if exp.get('color_meaning'):
            cm_tot += 1
            if a is not None and a.get('color_meaning'):
                cm_ok += 1
        if exp.get('require_conflict_with'):
            conflict_tot += 1
            pair = {aid, exp['require_conflict_with']}
            for c in conflicts:
                if c.get('code') == 'value_changed_across_versions' and {c.get('ann_old'), c.get('ann_new')} == pair:
                    conflict_ok += 1
                    break
    note_by_ann = {}
    for n in notes:
        aid = n.get('annotation_id')
        if aid:
            note_by_ann.setdefault(aid, []).append(n)
    cat_tot = 0
    cat_ok = 0
    for aid in sorted(gold.get('categories') or {}):
        cat_tot += 1
        ns = note_by_ann.get(aid) or []
        if ns and ns[0].get('category') == gold['categories'][aid]:
            cat_ok += 1
    pred_members = {}
    for n in notes:
        lid = n.get('logical_id')
        aid = n.get('annotation_id')
        if lid and aid:
            pred_members.setdefault(lid, set()).add(aid)
    pred_sets = {frozenset(v) for v in pred_members.values() if len(v) > 1}
    gold_sets = {frozenset(g) for g in gold.get('merged_groups') or []}
    m_tp = len(pred_sets & gold_sets)
    m_prec = _frac(m_tp, len(pred_sets)) if pred_sets else (1.0 if not gold_sets else 0.0)
    m_rec = _frac(m_tp, len(gold_sets)) if gold_sets else 1.0
    m_f1 = round6(2 * m_prec * m_rec / (m_prec + m_rec)) if (m_prec + m_rec) else 0.0
    note_by_id = {n.get('id'): n for n in notes}
    pred_links = set()
    for l in links:
        st = l.get('status', 'accepted')
        if st != 'accepted':
            continue
        a = (note_by_id.get(l.get('source')) or {}).get('annotation_id')
        b = (note_by_id.get(l.get('target')) or {}).get('annotation_id')
        if a and b:
            pred_links.add(tuple(sorted((str(a), str(b)))))
    gold_links = _pairs(gold.get('links_accepted'))
    l_tp = len(pred_links & gold_links)
    l_prec = _frac(l_tp, len(pred_links))
    l_rec = _frac(l_tp, len(gold_links))
    l_f1 = round6(2 * l_prec * l_rec / (l_prec + l_rec)) if (l_prec + l_rec) else 0.0
    suppressed_violations = len(pred_links & _pairs(gold.get('links_suppressed')))
    q_tot = 0
    q_ok = 0
    for qid in sorted(gold.get('queries') or {}):
        q_tot += 1
        q = queries.get(qid)
        if q is not None and _query_ok(q, gold['queries'][qid]):
            q_ok += 1
    ev_ok = sum(1 for n in notes if n.get('evidence_status') == 'verified')
    m = {
        'anchor_accuracy': _frac(anchor_ok, n_anchor), 'type_accuracy': _frac(type_ok, type_tot), 'color_meaning_rate': _frac(cm_ok, cm_tot),
        'category_accuracy': _frac(cat_ok, cat_tot), 'merge_precision': m_prec, 'merge_recall': m_rec, 'merge_f1': m_f1,
        'conflict_detection_rate': _frac(conflict_ok, conflict_tot), 'link_precision': l_prec, 'link_recall': l_rec, 'link_f1': l_f1,
        'link_suppressed_violations': suppressed_violations, 'query_pass_rate': _frac(q_ok, q_tot), 'query_passed': q_ok, 'query_total': q_tot,
        'note_evidence_support': _frac(ev_ok, len(notes)), 'notes_verified': ev_ok, 'notes_total': len(notes), 'conflicts_detected': len(conflicts),
        'counts': {'documents': len(result.get('documents') or []), 'annotations': len(anns), 'notes': len(notes), 'links_total': len(links), 'links_accepted': len(pred_links), 'queries': len(queries), 'merged_groups': len([s for s in pred_sets])},
    }
    main_keys = ['anchor_accuracy', 'type_accuracy', 'color_meaning_rate', 'category_accuracy', 'merge_f1', 'conflict_detection_rate', 'link_f1', 'query_pass_rate', 'note_evidence_support']
    m['overall_mean'] = round6(sum(m[k] for k in main_keys) / float(len(main_keys)))
    return m
