import json
import math
import re

from la_common import round6, sha256_file, sha256_text

ALLOWED_EVIDENCE = ('verified', 'page_level', 'uncertain', 'not_found')
ALLOWED_QUERY_STATUS = ('answered', 'not_found')
HEX64 = re.compile('^[0-9a-f]{64}$')


def _chk(checks, name, ok, detail=''):
    checks.append({'name': name, 'ok': bool(ok), 'detail': str(detail)})


def _link_rule_ok(lk):
    basis = lk.get('basis') or {}
    t = lk.get('type')
    if t == 'explicit_reference':
        return bool(basis.get('explicit_refs'))
    if t == 'shared_entities':
        return len(basis.get('shared_entities') or []) >= 2
    if t == 'shared_entity_tag':
        return len(basis.get('shared_entities') or []) >= 1 and len(basis.get('shared_tags') or []) >= 1
    if t == 'shared_tags':
        return len(basis.get('shared_tags') or []) >= 2
    if t == 'lexical_overlap':
        return float(basis.get('token_jaccard') or 0) >= 0.35 and int(basis.get('shared_term_count') or 0) >= 3
    return False


def _bad_numbers(obj, path='root'):
    bad = []
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            bad.append(path)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            bad.extend(_bad_numbers(v, path + '.' + str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            bad.extend(_bad_numbers(v, path + '[' + str(i) + ']'))
    return bad[:5]


def verify_result(result, case=None, index=None):
    checks = []
    if not isinstance(result, dict):
        _chk(checks, 'result_is_object', False, 'result must be a JSON object')
        return {'ok': False, 'passed': 0, 'failed': len(checks), 'checks': checks}
    case_id = result.get('case_id')
    _chk(checks, 'case_id_present', bool(case_id), 'case_id=' + str(case_id))
    if isinstance(case, dict) and case.get('case_id'):
        _chk(checks, 'case_id_matches_case', str(case_id) == str(case.get('case_id')), 'result=%s case=%s' % (case_id, case.get('case_id')))
    contract = result.get('contract') or {}
    declared = list(contract.get('fields') or [])
    missing = [f for f in declared if f not in result]
    _chk(checks, 'contract_fields_present', not missing, 'missing=' + ','.join(missing))
    unc = result.get('uncertainty') or []
    unc_codes = {u.get('code') for u in unc if isinstance(u, dict)}
    null_fields = [f for f in declared if f != 'case_id' and result.get(f) is None]
    _chk(checks, 'null_contract_fields_flagged', (not null_fields) or ('unmapped_contract_field' in unc_codes), 'null_fields=' + ','.join(null_fields))
    bad_num = _bad_numbers(result)
    _chk(checks, 'numbers_finite', not bad_num, ','.join(bad_num))
    docs = [d for d in (result.get('documents') or []) if isinstance(d, dict)]
    doc_ids = [d.get('id') for d in docs]
    _chk(checks, 'document_ids_unique', len(doc_ids) == len(set(doc_ids)), 'docs=%d' % len(doc_ids))
    bad_hash = [d.get('id') for d in docs if d.get('hash_status') not in ('not_declared', 'match', 'mismatch', 'unverifiable')]
    _chk(checks, 'hash_statuses_valid', not bad_hash, ','.join(str(x) for x in bad_hash[:5]))
    doc_id_set = set(doc_ids)
    anns = [a for a in (result.get('annotations') or []) if isinstance(a, dict)]
    ann_ids = [a.get('id') for a in anns]
    _chk(checks, 'annotation_ids_unique', len(ann_ids) == len(set(ann_ids)), 'annotations=%d' % len(ann_ids))
    ann_id_set = set(ann_ids)
    bad_doc = [a.get('id') for a in anns if a.get('doc_id') not in doc_id_set]
    _chk(checks, 'annotation_docs_resolve', not bad_doc, ','.join(str(x) for x in bad_doc[:5]))
    req_ann = ('id', 'doc_id', 'annotation_type', 'type_status', 'color_name', 'color_known', 'flags', 'anchor')
    bad_ann = [a.get('id') for a in anns if any(k not in a for k in req_ann)]
    _chk(checks, 'annotation_fields_present', not bad_ann, ','.join(str(x) for x in bad_ann[:5]))
    anchor_problems = []
    for a in anns:
        an = a.get('anchor') or {}
        mode = an.get('match_mode')
        ver = bool(an.get('verified'))
        conf = an.get('confidence')
        if not isinstance(conf, (int, float)) or conf < 0 or conf > 1:
            anchor_problems.append('%s:confidence' % a.get('id'))
        if ver and mode == 'unanchored':
            anchor_problems.append('%s:verified_without_match' % a.get('id'))
        if (not ver) and mode != 'unanchored' and an.get('page') is None:
            anchor_problems.append('%s:no_page_no_unanchored' % a.get('id'))
        if ver and (not an.get('resolved_quote') or an.get('page') is None):
            anchor_problems.append('%s:verified_without_quote' % a.get('id'))
    _chk(checks, 'anchors_consistent', not anchor_problems, ','.join(anchor_problems[:5]))
    notes = [n for n in (result.get('notes') or []) if isinstance(n, dict)]
    note_ids = [n.get('id') for n in notes]
    note_id_set = set(note_ids)
    _chk(checks, 'note_ids_unique', len(note_ids) == len(set(note_ids)), 'notes=%d' % len(note_ids))
    bad_note_ann = [n.get('id') for n in notes if n.get('annotation_id') is not None and n.get('annotation_id') not in ann_id_set]
    _chk(checks, 'note_annotations_resolve', not bad_note_ann, ','.join(str(x) for x in bad_note_ann[:5]))
    bad_ev = [n.get('id') for n in notes if n.get('evidence_status') not in ALLOWED_EVIDENCE]
    _chk(checks, 'note_evidence_status_valid', not bad_ev, ','.join(str(x) for x in bad_ev[:5]))
    ev_problems = []
    for n in notes:
        st = n.get('evidence_status')
        ea = n.get('evidence_anchor') or {}
        if st == 'verified' and not (ea.get('anchor_sha256') and n.get('page') is not None and n.get('evidence_quote')):
            ev_problems.append(str(n.get('id')))
    _chk(checks, 'verified_notes_have_anchor_proof', not ev_problems, ','.join(ev_problems[:5]))
    links = [l for l in (result.get('links') or []) if isinstance(l, dict)]
    link_ids = [l.get('id') for l in links]
    _chk(checks, 'link_ids_unique', len(link_ids) == len(set(link_ids)), 'links=%d' % len(link_ids))
    bad_end = [l.get('id') for l in links if l.get('source') not in note_id_set or l.get('target') not in note_id_set]
    _chk(checks, 'link_endpoints_resolve', not bad_end, ','.join(str(x) for x in bad_end[:5]))
    bad_acc = []
    for l in links:
        st = l.get('status')
        w = l.get('weight')
        if st == 'accepted':
            if l.get('type') == 'weak_candidate' or not _link_rule_ok(l) or not isinstance(w, (int, float)) or w <= 0 or w > 1:
                bad_acc.append(str(l.get('id')))
        elif st == 'suppressed':
            if not l.get('reason') or (isinstance(w, (int, float)) and w != 0):
                bad_acc.append(str(l.get('id')))
        else:
            bad_acc.append(str(l.get('id')))
    _chk(checks, 'link_rules_consistent', not bad_acc, ','.join(bad_acc[:5]))
    versions = result.get('versions')
    if isinstance(versions, dict):
        groups = versions.get('groups') or []
        seen_docs = []
        grp_problems = []
        for g in groups:
            vdocs = [v.get('doc_id') if isinstance(v, dict) else v for v in (g.get('versions') or [])]
            seen_docs.extend(vdocs)
            if g.get('canonical_doc') not in vdocs:
                grp_problems.append('canonical_not_in_versions:' + str(g.get('group_id')))
            for dup in g.get('duplicates') or []:
                if dup.get('doc_id') == g.get('canonical_doc'):
                    grp_problems.append('duplicate_is_canonical:' + str(dup.get('doc_id')))
        _chk(checks, 'version_groups_consistent', (not grp_problems) and len(seen_docs) == len(set(seen_docs)), ','.join(grp_problems[:5]) or 'groups=%d' % len(groups))

    dup_list = []
    if isinstance(versions, dict):
        for g in versions.get('groups') or []:
            for dup in g.get('duplicates') or []:
                dup_list.append(dup)
    dup_problems = []
    for dup in dup_list:
        did = dup.get('doc_id')
        dof = dup.get('duplicate_of')
        if did not in doc_id_set or dof not in doc_id_set or did == dof:
            dup_problems.append(str(did))
    dup_sec = result.get('duplicates')
    if isinstance(dup_sec, dict) and isinstance(dup_sec.get('items'), list) and dup_sec.get('duplicate_count') != len(dup_sec['items']):
        dup_problems.append('duplicates_count_mismatch')
    _chk(checks, 'duplicate_documents_consistent', not dup_problems, ','.join(dup_problems[:5]) or 'duplicates=%d' % len(dup_list))

    merged_sec = result.get('merged_annotations')
    merge_problems = []
    merged_list = [m for m in merged_sec if isinstance(m, dict)] if isinstance(merged_sec, list) else []
    seen_members = []
    for m in merged_list:
        lid = m.get('logical_id')
        mem_ids = list(m.get('annotation_ids') or [])
        mem_aids = [x.get('annotation_id') for x in (m.get('members') or []) if isinstance(x, dict)]
        if not lid or len(mem_ids) < 2 or set(mem_ids) != set(mem_aids) or m.get('canonical_annotation') not in mem_ids:
            merge_problems.append(str(lid))
        seen_members.extend(mem_ids)
        expect_n = sorted(n.get('id') for n in notes if n.get('annotation_id') in set(mem_ids))
        if sorted(m.get('note_ids') or []) != expect_n:
            merge_problems.append('note_ids:' + str(lid))
    if len(seen_members) != len(set(seen_members)):
        merge_problems.append('member_reused')
    merged_lids = {m.get('logical_id') for m in merged_list}
    for n in notes:
        lid = n.get('logical_id')
        if lid and lid not in merged_lids:
            merge_problems.append('unknown_logical:' + str(n.get('id')))
    _chk(checks, 'merged_annotations_consistent', not merge_problems, ','.join(merge_problems[:5]) or 'merged=%d' % len(merged_list))
    queries = [q for q in (result.get('query_results') or []) if isinstance(q, dict)]
    qids = [q.get('query_id') for q in queries]
    _chk(checks, 'query_ids_unique', len(qids) == len(set(qids)), 'queries=%d' % len(qids))
    q_problems = []
    for q in queries:
        st = q.get('status')
        if st not in ALLOWED_QUERY_STATUS:
            q_problems.append('%s:status' % q.get('query_id'))
            continue
        if q.get('intent') == 'search':
            hits = q.get('hits') or []
            if st == 'answered':
                if not hits or not q.get('answer'):
                    q_problems.append('%s:answered_without_hits' % q.get('query_id'))
                scores = [h.get('score') for h in hits]
                sort_info = q.get('sort') or {}
                sby = sort_info.get('by') or (q.get('filters') or {}).get('sort') or 'score'
                sorder = sort_info.get('order') or (q.get('filters') or {}).get('order') or 'desc'
                if sby == 'score' and sorder != 'asc' and scores != sorted(scores, reverse=True):
                    q_problems.append('%s:hits_not_sorted' % q.get('query_id'))
                badh = [h.get('note_id') for h in hits if h.get('note_id') not in note_id_set]
                if badh:
                    q_problems.append('%s:unknown_hit' % q.get('query_id'))
            else:
                if hits or q.get('answer') is not None:
                    q_problems.append('%s:not_found_with_content' % q.get('query_id'))
        else:
            if st == 'not_found' and q.get('answer') is not None:
                q_problems.append('%s:structured_not_found_with_answer' % q.get('query_id'))
    _chk(checks, 'queries_consistent', not q_problems, ','.join(q_problems[:5]))
    summary = result.get('summary') or {}
    s_problems = []
    pairs = [('document_count', len(doc_ids)), ('annotation_count', len(ann_ids)), ('note_count', len(note_ids)), ('link_count', len(link_ids)), ('query_count', len(queries))]
    for key, actual in pairs:
        if key in summary and summary[key] != actual:
            s_problems.append('%s:%s!=%s' % (key, summary[key], actual))
    _chk(checks, 'summary_counts_consistent', not s_problems, ','.join(s_problems))
    conf = result.get('permissions') or {}
    conf_ids = set()
    for item in conf.get('restricted_documents') or []:
        if isinstance(item, dict) and item.get('doc_id'):
            conf_ids.add(item['doc_id'])
    leak = [a.get('id') for a in anns if a.get('doc_id') in conf_ids] + [n.get('id') for n in notes if n.get('doc_id') in conf_ids]
    for q in queries:
        for h in q.get('hits') or []:
            if h.get('doc_id') in conf_ids:
                leak.append(q.get('query_id'))
        if q.get('intent') != 'permissions':
            for it in q.get('items') or []:
                if isinstance(it, dict) and it.get('doc_id') in conf_ids:
                    leak.append(q.get('query_id'))
    _chk(checks, 'restricted_documents_not_exposed', not leak, ','.join(str(x) for x in leak[:5]))
    arts = result.get('artifacts')
    if isinstance(arts, dict) and isinstance(arts.get('files'), list):
        art_problems = []
        for ent in arts['files']:
            p = str(ent.get('path') or '')
            h = str(ent.get('sha256') or '')
            if not p or p.startswith('/') or '..' in p.replace('\\', '/').split('/') or not HEX64.match(h):
                art_problems.append(p or '?')
        _chk(checks, 'artifact_manifest_valid', not art_problems, ','.join(art_problems[:5]))
    if isinstance(index, dict):
        idx_sum = result.get('index') or {}
        post = index.get('postings') or {}
        calc = sha256_text(json.dumps(post, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
        ok_idx = idx_sum.get('postings_sha256') == calc and idx_sum.get('note_count') == len(notes)
        _chk(checks, 'index_checksum_matches', ok_idx, 'sha=%s' % calc[:12])
    passed = sum(1 for c in checks if c['ok'])
    failed = len(checks) - passed
    return {'ok': failed == 0, 'passed': passed, 'failed': failed, 'checks': checks}


def verify_artifacts(out_dir):
    checks = []
    manifest_path = out_dir.rstrip('/\\') + '/manifest.json'
    ck_path = out_dir.rstrip('/\\') + '/checksums.sha256'
    manifest = None
    try:
        with open(manifest_path, 'r', encoding='utf-8') as f:
            manifest = json.load(f)
        _chk(checks, 'manifest_readable', True, manifest_path)
    except Exception as e:
        _chk(checks, 'manifest_readable', False, str(e))
    listed = {}
    ok_ck = True if manifest is not None else False
    try:
        with open(ck_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = line.split('  ', 1)
                if len(parts) != 2 or not HEX64.match(parts[0]):
                    ok_ck = False
                    continue
                listed[parts[1]] = parts[0]
    except Exception:
        ok_ck = False
    _chk(checks, 'checksums_readable', ok_ck, 'entries=%d' % len(listed))
    mism = []
    for rel, digest in sorted(listed.items()):
        full = out_dir.rstrip('/\\') + '/' + rel
        try:
            if sha256_file(full) != digest:
                mism.append(rel)
        except Exception:
            mism.append(rel)
    _chk(checks, 'checksum_files_match', not mism, ','.join(mism[:5]))
    man_mism = []
    if isinstance(manifest, dict):
        for ent in manifest.get('files') or []:
            rel = ent.get('path')
            full = out_dir.rstrip('/\\') + '/' + str(rel)
            try:
                h = sha256_file(full)
                if h != ent.get('sha256') or listed.get(rel) != h:
                    man_mism.append(str(rel))
            except Exception:
                man_mism.append(str(rel))
    _chk(checks, 'manifest_matches_files', (manifest is not None) and not man_mism, ','.join(man_mism[:5]))
    passed = sum(1 for c in checks if c['ok'])
    failed = len(checks) - passed
    return {'ok': failed == 0, 'passed': passed, 'failed': failed, 'checks': checks}


def format_report(report):
    lines = ['verify: %s (%d passed, %d failed)' % ('OK' if report.get('ok') else 'FAILED', report.get('passed', 0), report.get('failed', 0))]
    for c in report.get('checks') or []:
        lines.append('  [%s] %s%s' % ('PASS' if c.get('ok') else 'FAIL', c.get('name'), (' - ' + str(c.get('detail'))) if c.get('detail') else ''))
    return chr(10).join(lines)
