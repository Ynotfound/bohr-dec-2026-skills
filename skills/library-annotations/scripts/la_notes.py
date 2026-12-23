'''Note structuring, cross-version annotation merge and guarded knowledge links.'''
import html
from difflib import SequenceMatcher
from la_common import *
from la_extract import resolve_doc_ref, build_doc_lookup, split_tags, normalize_date
from la_anchor import resolve_anchor

PROPAGATE_FLAGS = ['low_confidence_anchor', 'fuzzy_anchor', 'ambiguous_anchor', 'low_ocr_confidence', 'page_corrected', 'unknown_color', 'doc_content_unavailable', 'offset_claim_mismatch', 'bbox_mismatch']


def find_entities(text, lexicon, extra=None):
    low = str(text or '').casefold()
    found = set()
    for ent in lexicon or []:
        for al in ent.get('aliases') or []:
            a = al.casefold().strip()
            if not a:
                continue
            if a.isascii():
                start = 0
                while True:
                    k = low.find(a, start)
                    if k < 0:
                        break
                    before = low[k - 1] if k > 0 else ' '
                    after = low[k + len(a)] if k + len(a) < len(low) else ' '
                    if not (before.isascii() and before.isalnum()) and not (after.isascii() and after.isalnum()):
                        found.add(ent['canonical'])
                        break
                    start = k + 1
            elif a in low:
                found.add(ent['canonical'])
    for e in extra or []:
        t = clean_ws(e)
        if t:
            found.add(t)
    return sorted(found, key=lambda s: (s.casefold(), s))


def classify_category(text):
    s = str(text or '').casefold()
    for cat in ('question', 'caveat', 'method', 'reusable', 'finding'):
        for cue in NOTE_CATEGORY_CUES[cat]:
            if cue in s:
                return cat
    return 'other'


CATEGORY_ALIASES = {
    'question': 'question', 'issue': 'question', 'open_question': 'question', '疑问': 'question', '待确认': 'question', '问题': 'question',
    'caveat': 'caveat', 'limitation': 'caveat', 'risk': 'caveat', '局限': 'caveat', '注意事项': 'caveat', '注意': 'caveat',
    'method': 'method', 'protocol': 'method', '方法': 'method', '步骤': 'method',
    'reusable': 'reusable', 'definition': 'reusable', 'reuse': 'reusable', '可复用': 'reusable', '复用': 'reusable', '定义': 'reusable',
    'finding': 'finding', 'result': 'finding', 'conclusion': 'finding', '结论': 'finding', '发现': 'finding', '结果': 'finding',
    'other': 'other', 'general': 'other', 'misc': 'other', '其他': 'other',
}


def normalize_category_value(raw, fallback_text=''):
    s = clean_ws(str(raw or '')).lower()
    if not s:
        return classify_category(fallback_text)
    if s in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[s]
    for k, target in CATEGORY_ALIASES.items():
        if k in s:
            return target
    return s.replace(' ', '_')


def doc_meta_fields(doc):
    if not isinstance(doc, dict):
        return {'doc_year': None, 'doc_authors': [], 'doc_title': None}
    meta = doc.get('meta') or {}
    year = meta.get('year')
    y = None
    if year is not None:
        m = re.search(r'(19|20)\d{2}', str(year))
        if m:
            y = int(m.group(0))
    if y is None:
        for key in ('date', 'published', 'created'):
            v = meta.get(key)
            if v:
                m = re.search(r'(19|20)\d{2}', str(v))
                if m:
                    y = int(m.group(0))
                    break
    authors = split_tags(meta.get('author') or meta.get('authors') or meta.get('creator'))
    title = meta.get('title')
    return {'doc_year': y, 'doc_authors': authors, 'doc_title': str(title) if title else None}


def build_notes(anns, docs, doc_groups, entity_lex, rules=None):
    by_id = {d['id']: d for d in docs}
    notes = []
    seq = 0
    for ann in anns:
        seq += 1
        nid = 'N%03d' % seq
        anchor = ann.get('anchor') or {}
        comment = ann.get('comment') or ''
        quote = anchor.get('resolved_quote') or ann.get('quote_raw') or ''
        category = normalize_category_value(ann.get('declared_category'), comment if comment else quote)
        if comment:
            claim = truncate(comment, 300)
            claim_source = 'comment'
        elif quote:
            claim = truncate(quote, 300)
            claim_source = 'quote_only'
        else:
            claim = ''
            claim_source = 'none'
        ent_text = ' '.join([comment, quote])
        entities = find_entities(ent_text, entity_lex, ann.get('declared_entities'))
        ann['entities'] = entities
        dm = doc_meta_fields(by_id.get(ann.get('doc_id')))
        if anchor.get('verified'):
            ev_status = 'verified'
        elif anchor.get('match_mode') == 'page_level':
            ev_status = 'page_level'
        elif anchor.get('match_mode') == 'uncertain_candidate':
            ev_status = 'uncertain'
        else:
            ev_status = 'not_found'
        fl = [f for f in (ann.get('flags') or []) if f in PROPAGATE_FLAGS]
        notes.append({
            'id': nid, 'annotation_id': ann.get('id'), 'annotation_ids': [ann.get('id')] if ann.get('id') else [], 'logical_id': None,
            'doc_id': ann.get('doc_id'), 'doc_group': doc_groups.get(ann.get('doc_id')), 'category': category,
            'claim': claim, 'claim_source': claim_source, 'comment': comment, 'evidence_quote': quote, 'evidence_status': ev_status,
            'doc_year': dm['doc_year'], 'doc_authors': dm['doc_authors'], 'doc_title': dm['doc_title'],
            'evidence_anchor': {'page': anchor.get('page'), 'char_start': anchor.get('char_start'), 'char_end': anchor.get('char_end'), 'anchor_sha256': anchor.get('anchor_sha256'), 'match_mode': anchor.get('match_mode')},
            'page': anchor.get('page'), 'tags': list(ann.get('tags') or []), 'entities': entities,
            'annotation_type': ann.get('type'), 'color_name': ann.get('color_name'), 'color_meaning': ann.get('meaning'),
            'author': ann.get('author'), 'date': ann.get('date'), 'source_url': ann.get('source_url'),
            'confidence': anchor.get('confidence', 0.0), 'flags': fl,
        })
    return notes


def parse_provided_notes(case, docs, doc_preps, entity_lex, start_seq=0, annotations=None):
    raw = None
    for key in ['structured_notes', 'provided_notes', 'notes', 'reading_notes']:
        v = pick(case, [key])
        if isinstance(v, list) and any(isinstance(it, dict) and pick(it, ['claim', 'statement']) is not None for it in v):
            raw = v
            break
    lookup = build_doc_lookup(docs)
    ann_by_id = {a['id']: a for a in (annotations or [])}
    doc_by_id = {d['id']: d for d in docs}
    notes = []
    conflicts = []
    seq = start_seq
    for it in as_list(raw):
        if not isinstance(it, dict):
            continue
        if pick(it, ['claim', 'statement']) is None:
            continue
        seq += 1
        nid = pick(it, ['id', 'note_id', 'key'], 'C%02d' % seq)
        nid = str(nid)
        claim = clean_ws(pick(it, ['claim', 'statement', 'text', 'content'], ''))
        ev = pick(it, ['evidence_quote', 'evidence', 'quote', 'selected_text', 'excerpt'])
        ev = html.unescape(str(ev)).strip() if ev is not None else None
        if ev == '':
            ev = None
        doc_ref = pick(it, ['doc', 'document', 'doc_id', 'file', 'file_id', 'source_document', 'doc_title', 'document_title'])
        doc_id = None
        if doc_ref is not None:
            doc_id, dstat = resolve_doc_ref(docs, lookup, doc_ref)
            if doc_id is None:
                conflicts.append({'code': 'provided_note_unknown_doc', 'note_id': nid, 'detail': 'provided note references an unknown document', 'doc_ref': str(doc_ref)})
        annot_ids = [str(x) for x in as_list(pick(it, ['annotation_id', 'annotations', 'annotation_ids', 'from_annotation']))]
        if doc_id is None and annot_ids:
            for aid in annot_ids:
                an = ann_by_id.get(aid)
                if an is not None and an.get('doc_id'):
                    doc_id = an.get('doc_id')
                    break
        cat_raw = pick(it, ['category', 'type', 'kind', 'note_category'])
        category = normalize_category_value(cat_raw, claim)
        tags = split_tags(pick(it, ['tags', 'labels', 'keywords']))
        declared = split_tags(pick(it, ['entities', 'entity', 'terms']))
        anchor = None
        ev_status = 'missing'
        inferred_doc = False
        if ev and doc_id:
            prep = doc_preps.get(doc_id)
            miniann = {'id': nid, 'doc_id': doc_id, 'quote_raw': ev, 'page_claim': pick(it, ['page', 'page_number']), 'page_basis': 'declared', 'bbox': None, 'offset_claim': None, 'flags': []}
            r = resolve_anchor(miniann, prep, {})
            anchor = r['anchor']
            if anchor.get('verified'):
                ev_status = 'verified'
            elif anchor.get('match_mode') == 'page_level':
                ev_status = 'page_level'
            else:
                ev_status = 'not_found'
                conflicts.append({'code': 'note_evidence_not_found', 'note_id': nid, 'doc_id': doc_id, 'detail': 'provided note evidence quote could not be anchored in the source document', 'evidence_quote': ev, 'anchor_mode': anchor.get('match_mode'), 'best_similarity': anchor.get('similarity', anchor.get('confidence'))})
        elif not ev:
            conflicts.append({'code': 'note_without_evidence', 'note_id': nid, 'detail': 'provided note has no evidence quote', 'severity': 'warning'})
        if ev and doc_id is None and doc_ref is None:
            best = None
            for d in docs:
                prep = doc_preps.get(d['id'])
                if not prep:
                    continue
                miniann = {'id': nid, 'doc_id': d['id'], 'quote_raw': ev, 'page_claim': pick(it, ['page', 'page_number']), 'page_basis': 'declared', 'bbox': None, 'offset_claim': None, 'flags': []}
                r = resolve_anchor(miniann, prep, {})
                a = r['anchor']
                if a.get('verified') and (best is None or a.get('confidence', 0.0) > best[0]):
                    best = (a.get('confidence', 0.0), d['id'], a)
            if best is not None:
                doc_id = best[1]
                anchor = best[2]
                ev_status = 'verified'
                inferred_doc = True
        if not claim and ev:
            claim = truncate(ev, 300)
        if ev_status == 'missing':
            ev_status = 'not_found'
        entities = find_entities(' '.join([claim, ev or '', ' '.join(tags)]), entity_lex, declared)
        dm = doc_meta_fields(doc_by_id.get(doc_id))
        flags = ['provided_note']
        if inferred_doc:
            flags.append('doc_inferred')
        if ev_status != 'verified':
            flags.append('evidence_unverified')
        notes.append({
            'id': nid, 'annotation_id': annot_ids[0] if annot_ids else None, 'annotation_ids': annot_ids, 'logical_id': None,
            'doc_id': doc_id, 'doc_group': None, 'category': category, 'claim': claim, 'claim_source': 'provided', 'comment': claim,
            'evidence_quote': ev, 'evidence_status': ev_status,
            'doc_year': dm['doc_year'], 'doc_authors': dm['doc_authors'], 'doc_title': dm['doc_title'],
            'evidence_anchor': {'page': anchor.get('page') if anchor else None, 'char_start': anchor.get('char_start') if anchor else None, 'char_end': anchor.get('char_end') if anchor else None, 'anchor_sha256': anchor.get('anchor_sha256') if anchor else None, 'match_mode': anchor.get('match_mode') if anchor else None},
            'page': anchor.get('page') if anchor else pick(it, ['page', 'page_number']), 'tags': tags, 'entities': entities,
            'annotation_type': 'provided_note', 'color_name': None, 'color_meaning': None,
            'author': pick(it, ['author', 'by']), 'date': normalize_date(pick(it, ['date', 'created'])), 'source_url': None,
            'confidence': anchor.get('confidence', 0.0) if anchor else 0.0, 'flags': flags,
        })
    return notes, conflicts


import re

REF_RX = re.compile('(?<![A-Za-z0-9])(LA-[0-9]{3}|[A-Z][0-9]{2,4})(?![A-Za-z0-9])')


def numbers_in(s):
    out = []
    i = 0
    n = len(s)
    while i < n:
        if s[i].isdigit():
            j = i
            while j < n and (s[j].isdigit() or (s[j] == '.' and j + 1 < n and s[j + 1].isdigit())):
                j += 1
            out.append(s[i:j])
            i = j
        else:
            i += 1
    return out


def digit_skeleton(s):
    out = []
    i = 0
    n = len(s)
    while i < n:
        if s[i].isdigit():
            while i < n and (s[i].isdigit() or (s[i] == '.' and i + 1 < n and s[i + 1].isdigit())):
                i += 1
            out.append('#')
            continue
        out.append(s[i])
        i += 1
    return ''.join(out)


def merge_versions(anns, docs, version_info, rules=None):
    rules = rules or {}
    near_thr = 0.97
    drift_thr = 0.85
    try:
        near_thr = float(rules.get('merge_similarity_threshold', 0.97))
    except Exception:
        near_thr = 0.97
    try:
        drift_thr = float(rules.get('value_drift_floor', 0.85))
    except Exception:
        drift_thr = 0.85
    doc_by_id = {d['id']: d for d in docs}
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    ann_by_id = {a['id']: a for a in anns}
    merged = []
    conflicts = []
    version_specific = []
    logical_map = {}
    flags_map = {}
    gorder = 0
    for gid, grp in (version_info.get('groups') or {}).items():
        gorder += 1
        vdocs = list(grp.get('versions') or [])
        vrank = {d: k for k, d in enumerate(vdocs)}
        dups = {}
        for dd in grp.get('duplicates') or []:
            dd_id = dd.get('doc_id') if isinstance(dd, dict) else dd
            dd_of = dd.get('duplicate_of') if isinstance(dd, dict) else None
            if dd_id:
                dups[dd_id] = dd_of
        for dd_id, dd_of in dups.items():
            base_r = vrank.get(dd_of, vrank.get(grp.get('canonical_doc'), 0))
            vrank.setdefault(dd_id, base_r + 0.5)
        canon = grp.get('canonical_doc')
        primary = set(vdocs)
        members = []
        for ann in anns:
            if ann.get('doc_id') not in vrank:
                continue
            anchor = ann.get('anchor') or {}
            if not anchor.get('verified') or not ann.get('quote_raw'):
                continue
            members.append(ann)
        info = {}
        for ann in members:
            qn = make_page_index(html.unescape(ann.get('quote_raw') or ''))['norm'].strip()
            info[ann['id']] = {'norm': qn, 'skel': digit_skeleton(qn), 'nums': numbers_in(ann.get('quote_raw') or '')}
            find(ann['id'])
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a = members[i]
                b = members[j]
                if a.get('doc_id') == b.get('doc_id'):
                    continue
                ia = info[a['id']]
                ib = info[b['id']]
                if not ia['norm'] or not ib['norm']:
                    continue
                if ia['norm'] == ib['norm']:
                    union(a['id'], b['id'])
                    continue
                ratio = SequenceMatcher(None, ia['norm'], ib['norm']).ratio()
                if ia['skel'] == ib['skel'] and ia['nums'] != ib['nums'] and ratio >= drift_thr:
                    da = a.get('doc_id')
                    db = b.get('doc_id')
                    if vrank.get(da, 0) > vrank.get(db, 0):
                        a, b = b, a
                        ia, ib = ib, ia
                    conflicts.append({'code': 'value_changed_across_versions', 'group_id': gid, 'doc_old': a.get('doc_id'), 'doc_new': b.get('doc_id'), 'ann_old': a['id'], 'ann_new': b['id'], 'quote_old': a.get('quote_raw'), 'quote_new': b.get('quote_raw'), 'numbers_old': ia['nums'], 'numbers_new': ib['nums'], 'similarity': round6(ratio), 'detail': 'quotes align across versions except for numeric values; kept separate for verification'})
                elif ratio >= near_thr:
                    union(a['id'], b['id'])
        comps = {}
        for ann in members:
            comps.setdefault(find(ann['id']), []).append(ann)

        def mem_key(a):
            did_a = a.get('doc_id')
            rk = 0 if did_a == canon else (1 if did_a in primary else 2)
            return (rk, vrank.get(did_a, 99), a.get('index', 0), a['id'])

        def comp_key(pair):
            root, ms = pair
            first = sorted(ms, key=mem_key)[0]
            return mem_key(first)

        ordered = sorted(comps.items(), key=comp_key)
        lseq = 0
        for root, ms in ordered:
            ms_sorted = sorted(ms, key=mem_key)
            if len(ms_sorted) >= 2:
                lseq += 1
                lid = 'LA-%02d-%03d' % (gorder, lseq)
                canon_members = [a for a in ms_sorted if a.get('doc_id') == canon]
                primary_ms = [a for a in ms_sorted if a.get('doc_id') in primary]
                canon_ann = canon_members[0] if canon_members else (primary_ms[-1] if primary_ms else ms_sorted[0])
                base_norm = info[canon_ann['id']]['norm']
                m_list = []
                for a in ms_sorted:
                    sim = SequenceMatcher(None, info[a['id']]['norm'], base_norm).ratio()
                    dv = doc_by_id.get(a.get('doc_id'), {})
                    m_list.append({'annotation_id': a['id'], 'doc_id': a.get('doc_id'), 'version': str(dv.get('version') or ''), 'page': (a.get('anchor') or {}).get('page'), 'match_mode': (a.get('anchor') or {}).get('match_mode'), 'similarity_to_canonical': round6(sim)})
                    logical_map[a['id']] = lid
                merged.append({'logical_id': lid, 'group_id': gid, 'quote_key': base_norm, 'canonical_annotation': canon_ann['id'], 'members': m_list, 'conflict': None})
            else:
                a = ms_sorted[0]
                if canon and a.get('doc_id') != canon:
                    fl = flags_map.setdefault(a['id'], [])
                    did_a = a.get('doc_id')
                    if did_a in dups:
                        if 'duplicate_doc_annotation' not in fl:
                            fl.append('duplicate_doc_annotation')
                    else:
                        if 'only_in_version' not in fl:
                            fl.append('only_in_version')
                        version_specific.append({'annotation_id': a['id'], 'doc_id': did_a, 'doc_group': gid, 'canonical_doc': canon, 'detail': 'no matching annotation in other versions; retained on its own version'})
    return {'merged': merged, 'conflicts': conflicts, 'version_specific': version_specific, 'logical_map': logical_map, 'flags_map': flags_map}


def note_token_set(note):
    parts = [note.get('claim') or '', note.get('evidence_quote') or '', ' '.join(note.get('tags') or []), ' '.join(note.get('entities') or [])]
    return set(tokens(' '.join(parts)))


def build_links(notes):
    n = len(notes)
    ref_index = {}
    for idx, note in enumerate(notes):
        keys = [note.get('id'), note.get('annotation_id'), note.get('logical_id')] + list(note.get('annotation_ids') or [])
        for k in keys:
            if k:
                ref_index.setdefault(str(k).upper(), set()).add(idx)
    refs_found = {}
    for idx, note in enumerate(notes):
        txt = ' '.join([note.get('claim') or '', note.get('evidence_quote') or ''])
        targets = set()
        names = []
        for m in REF_RX.finditer(txt):
            tok = m.group(1).upper()
            for t in ref_index.get(tok, set()):
                if t != idx:
                    targets.add(t)
                    if tok not in names:
                        names.append(tok)
        refs_found[idx] = (targets, names)
    toks = [note_token_set(nt) for nt in notes]
    ent_sets = [set(nt.get('entities') or []) for nt in notes]
    tag_sets = [set(nt.get('tags') or []) for nt in notes]
    raw_links = []
    for i in range(n):
        for j in range(i + 1, n):
            ni = notes[i]
            nj = notes[j]
            if ni.get('logical_id') and ni.get('logical_id') == nj.get('logical_id'):
                continue
            explicit = (j in refs_found[i][0]) or (i in refs_found[j][0])
            shared_ent = sorted(ent_sets[i] & ent_sets[j], key=lambda s: (s.casefold(), s))
            tag_map = {}
            for t in nj.get('tags') or []:
                tag_map[t.casefold()] = t
            shared_tags = []
            for cf in sorted({t.casefold() for t in tag_sets[i]} & {t.casefold() for t in tag_sets[j]}):
                shared_tags.append(tag_map.get(cf, cf))
            shared_terms = sorted(toks[i] & toks[j])
            union = toks[i] | toks[j]
            jacc = round6(len(toks[i] & toks[j]) / float(len(union))) if union else 0.0
            if not explicit and not shared_ent and not shared_tags and not shared_terms:
                continue
            ltype = None
            weight = 0.0
            if explicit:
                ltype = 'explicit_reference'
                weight = 1.0
            elif len(shared_ent) >= 2:
                ltype = 'shared_entities'
                weight = 0.6 + 0.1 * len(shared_ent) + 0.1 * jacc
            elif len(shared_ent) >= 1 and len(shared_tags) >= 1:
                ltype = 'shared_entity_tag'
                weight = 0.55 + 0.05 * (len(shared_ent) + len(shared_tags)) + 0.1 * jacc
            elif len(shared_tags) >= 2:
                ltype = 'shared_tags'
                weight = 0.5 + 0.05 * len(shared_tags) + 0.1 * jacc
            elif jacc >= 0.35 and len(shared_terms) >= 3:
                ltype = 'lexical_overlap'
                weight = min(0.85, 0.3 + jacc)
            refs_detail = sorted(set(refs_found[i][1]) | set(refs_found[j][1])) if explicit else []
            basis = {'shared_entities': shared_ent, 'shared_tags': shared_tags, 'shared_terms': shared_terms[:8], 'shared_term_count': len(shared_terms), 'token_jaccard': jacc, 'explicit_refs': refs_detail}
            if ltype:
                raw_links.append({'status': 'accepted', 'type': ltype, 'weight': round6(min(1.0, weight)), 'reason': 'accepted_by_rule', 'i': i, 'j': j, 'ni': ni['id'], 'nj': nj['id'], 'basis': basis})
            else:
                if len(shared_ent) == 1 and not shared_tags and len(shared_terms) <= 1:
                    reason = 'single_shared_entity'
                elif len(shared_tags) == 1 and not shared_ent and len(shared_terms) <= 1:
                    reason = 'single_shared_tag'
                elif shared_terms:
                    reason = 'low_lexical_overlap'
                else:
                    reason = 'single_shared_signal'
                raw_links.append({'status': 'suppressed', 'type': 'weak_candidate', 'weight': 0.0, 'reason': reason, 'i': i, 'j': j, 'ni': ni['id'], 'nj': nj['id'], 'basis': basis})
    raw_links.sort(key=lambda x: (0 if x['status'] == 'accepted' else 1, x['i'], x['j']))
    links = []
    for seq, x in enumerate(raw_links):
        ni = notes[x['i']]
        nj = notes[x['j']]
        links.append({
            'id': 'L%03d' % (seq + 1), 'source': x['ni'], 'target': x['nj'], 'source_annotation': ni.get('annotation_id'), 'target_annotation': nj.get('annotation_id'),
            'type': x['type'], 'status': x['status'], 'weight': x['weight'], 'reason': x['reason'], 'basis': x['basis'],
        })
    by_type = {}
    for lk in links:
        if lk['status'] == 'accepted':
            by_type[lk['type']] = by_type.get(lk['type'], 0) + 1
    stats = {'total': len(links), 'accepted': sum(1 for lk in links if lk['status'] == 'accepted'), 'suppressed': sum(1 for lk in links if lk['status'] == 'suppressed'), 'accepted_by_type': by_type}
    return links, stats
