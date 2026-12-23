'''Independent self-verification of a library-qa result.json against the case and library.'''
import json
import os

import lq_extract
import lq_io
import lq_library

VALID_STATUSES = ('answered', 'partial', 'insufficient', 'conflict')
VALID_LEVELS = ('low', 'medium', 'high')
LOCATOR_KEYS = ('line_start', 'line_end', 'page', 'pointer', 'row', 'sheet')


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _add(checks, errors, warnings, name, errs):
    checks.append({'name': name, 'ok': not errs, 'errors': len(errs)})
    errors.extend(errs)


def _verify_impl(result, case_path, library_override=None):
    errors = []
    warnings = []
    checks = []
    stats = {'files_checked': 0, 'citations_checked': 0, 'questions_checked': 0, 'errors': 0, 'warnings': 0}
    if not isinstance(result, dict):
        return {'ok': False, 'errors': ['result is not a JSON object'], 'warnings': [], 'checks': [], 'stats': stats}
    try:
        info = lq_io.detect_case(case_path, library_override=library_override)
    except lq_io.LqError as exc:
        return {'ok': False, 'errors': ['case_load_failed: ' + str(exc)], 'warnings': [], 'checks': [], 'stats': stats}
    errs = []
    want_case = info.get('case_id')
    if not result.get('case_id'):
        errs.append('case_id_missing')
    elif want_case and str(result.get('case_id')) != str(want_case):
        errs.append('case_id_mismatch: result=%r case=%r' % (result.get('case_id'), want_case))
    _add(checks, errors, warnings, 'case_id', errs)
    errs = []
    req = (info.get('contract') or {}).get('required_fields') or []
    cov = result.get('contract_coverage') if isinstance(result.get('contract_coverage'), dict) else {}
    for f in req:
        val, _k = lq_io.ci_get(result, [str(f)])
        if val is None:
            if cov.get(str(f)) == 'unfilled_placeholder':
                warnings.append('contract_field_unfilled: ' + str(f))
            else:
                errs.append('contract_field_missing_or_null: ' + str(f))
    _add(checks, errors, warnings, 'contract_fields', errs)
    cov_errs = []
    if result.get('contract_coverage') is not None and not isinstance(result.get('contract_coverage'), dict):
        cov_errs.append('contract_coverage_mismatch: contract_coverage is not an object')
    for f in req:
        state = cov.get(str(f))
        val, _k = lq_io.ci_get(result, [str(f)])
        if state is not None and not isinstance(state, str):
            cov_errs.append('contract_coverage_mismatch: %s: non-string state' % (f,))
        elif val is None and state is not None and state != 'unfilled_placeholder':
            cov_errs.append('contract_coverage_mismatch: %s: state=%r but value is null' % (f, state))
        elif val is not None and state == 'unfilled_placeholder':
            cov_errs.append('contract_coverage_mismatch: %s: state=unfilled_placeholder but value is present' % (f,))
    _add(checks, errors, warnings, 'contract_coverage', cov_errs)
    swap = []
    scan = lq_library.scan_library(info['library_root'], info['entries'], info['meta_overrides'], info['aliases'], info['permissions'], swap, info.get('notes') or [], info.get('skip_rel') or [])
    rescan = {r['path']: r for r in scan['files']}
    lib = result.get('library') if isinstance(result.get('library'), dict) else {}
    files = lib.get('files') if isinstance(lib.get('files'), list) else []
    result_files = {}
    errs = []
    for rec in files:
        if not isinstance(rec, dict) or not rec.get('path'):
            errs.append('library_file_record_invalid')
            continue
        if rec['path'] in result_files:
            errs.append('duplicate_inventory_path: ' + rec['path'])
        result_files[rec['path']] = rec
    for path in sorted(rescan):
        if path not in result_files:
            errs.append('inventory_missing_file: ' + path)
    for path in sorted(result_files):
        if path not in rescan:
            errs.append('phantom_file_not_on_disk: ' + path)
    for path in sorted(set(rescan) & set(result_files)):
        a = rescan[path]
        b = result_files[path]
        stats['files_checked'] += 1
        for key in ('size', 'sha256', 'text_status', 'permission', 'authority', 'version_state', 'duplicate_of', 'alias_of', 'superseded_by', 'doc_group', 'is_active'):
            if key in b and b.get(key) != a.get(key):
                errs.append('file_record_mismatch: %s: %s result=%r disk=%r' % (path, key, b.get(key), a.get(key)))
        if a['permission'] == 'restricted' and b.get('sha256') is not None:
            errs.append('restricted_file_hash_present: ' + path)
    for d in lib.get('duplicates') or []:
        if not isinstance(d, dict) or d.get('canonical') not in result_files:
            errs.append('duplicate_group_invalid')
            continue
        for cp in d.get('copies') or []:
            if cp not in result_files:
                errs.append('duplicate_copy_unknown: ' + str(cp))
            elif result_files[cp].get('duplicate_of') != d['canonical']:
                errs.append('duplicate_copy_not_linked: ' + str(cp))
    for g in lib.get('version_groups') or []:
        if not isinstance(g, dict):
            errs.append('version_group_invalid')
            continue
        for m in g.get('members') or []:
            if m.get('path') not in result_files:
                errs.append('version_member_unknown: ' + str(m.get('path')))
        if g.get('active') is not None and g['active'] not in result_files:
            errs.append('version_active_unknown: ' + str(g.get('active')))
    for path in sorted(result_files):
        for key in ('duplicate_of', 'alias_of', 'superseded_by'):
            ref = result_files[path].get(key)
            if ref is not None and ref not in result_files:
                errs.append('dangling_reference: %s: %s -> %s' % (path, key, ref))
    _add(checks, errors, warnings, 'library_inventory', errs)
    extract_cache = {}

    def paras_of(path):
        if path not in extract_cache:
            full = os.path.join(scan['root'], *path.split('/'))
            try:
                extract_cache[path] = lq_extract.extract_path(full)['paragraphs']
            except Exception as exc:
                extract_cache[path] = None
                warnings.append('verify_could_not_extract: %s: %s: %s' % (path, type(exc).__name__, exc))
        return extract_cache[path]

    questions = result.get('questions') if isinstance(result.get('questions'), list) else []
    citations_flat = result.get('citations') if isinstance(result.get('citations'), list) else []
    cite_by_id = {}
    cite_errs = []
    if not isinstance(result.get('questions'), list):
        cite_errs.append('questions_not_a_list')
    if not isinstance(result.get('citations'), list):
        cite_errs.append('citations_not_a_list')
    for c in citations_flat:
        if not isinstance(c, dict) or not c.get('id'):
            cite_errs.append('citation_record_invalid')
            continue
        if c['id'] in cite_by_id:
            cite_errs.append('citation_id_duplicate: ' + str(c['id']))
        cite_by_id[c['id']] = c
    q_by_id = {}
    for q in questions:
        if not isinstance(q, dict) or not q.get('id'):
            cite_errs.append('question_record_invalid')
            continue
        if q['id'] in q_by_id:
            cite_errs.append('question_id_duplicate: ' + str(q['id']))
        q_by_id[q['id']] = q
    referenced = set()
    cited_ok = {}
    for c in citations_flat:
        if not isinstance(c, dict) or not c.get('id'):
            continue
        stats['citations_checked'] += 1
        cid = c['id']
        errs_c = []
        fpath = c.get('file')
        rec = result_files.get(fpath)
        drec = rescan.get(fpath)
        if rec is None or drec is None:
            errs_c.append('citation_unknown_file: %s: %s' % (cid, fpath))
        else:
            if drec['permission'] == 'restricted':
                errs_c.append('citation_restricted_file: %s: %s' % (cid, fpath))
            if not drec['searchable']:
                errs_c.append('citation_file_not_searchable: %s: %s' % (cid, fpath))
            if c.get('sha256') != drec.get('sha256') or c.get('sha256') != rec.get('sha256'):
                errs_c.append('citation_sha_mismatch: ' + cid)
            if 'version_state' in c and c.get('version_state') != drec.get('version_state'):
                errs_c.append('citation_version_metadata_mismatch: %s: version_state result=%r disk=%r' % (cid, c.get('version_state'), drec.get('version_state')))
            if 'doc_group' in c and c.get('doc_group') != drec.get('doc_group'):
                errs_c.append('citation_version_metadata_mismatch: %s: doc_group result=%r disk=%r' % (cid, c.get('doc_group'), drec.get('doc_group')))
            if 'version' in c and c.get('version') != drec.get('version_label'):
                errs_c.append('citation_version_metadata_mismatch: %s: version result=%r disk=%r' % (cid, c.get('version'), drec.get('version_label')))
            if 'historical' in c and bool(c.get('historical')) != (drec.get('authority') in ('superseded', 'draft')):
                errs_c.append('citation_historical_flag_mismatch: %s: historical=%r authority=%r' % (cid, c.get('historical'), drec.get('authority')))
            paras = paras_of(fpath) if drec['permission'] != 'restricted' else None
            loc = c.get('locator') if isinstance(c.get('locator'), dict) else {}
            pi = loc.get('paragraph')
            para = None
            if paras is not None:
                if not _is_int(pi) or pi < 1:
                    errs_c.append('citation_paragraph_missing: %s: %r' % (cid, pi))
                else:
                    for cand_p in paras:
                        if cand_p.get('i') == pi:
                            para = cand_p
                            break
                    if para is None:
                        errs_c.append('citation_paragraph_missing: %s: %r' % (cid, pi))
            if para is not None:
                for key in LOCATOR_KEYS:
                    if key in para and para[key] is not None:
                        if loc.get(key) != para[key]:
                            errs_c.append('citation_locator_mismatch: %s: %s result=%r disk=%r' % (cid, key, loc.get(key), para[key]))
                    elif key in loc and loc[key] is not None:
                        errs_c.append('citation_locator_unexpected: %s: %s' % (cid, key))
                text = para.get('text', '')
                quote = c.get('quote')
                if not isinstance(quote, str) or not quote:
                    errs_c.append('citation_quote_empty: ' + cid)
                else:
                    if quote not in text:
                        errs_c.append('citation_quote_not_substring: ' + cid)
                    cs, ce = c.get('char_start'), c.get('char_end')
                    if not _is_int(cs) or not _is_int(ce) or cs < 0 or ce > len(text) or text[cs:ce] != quote:
                        errs_c.append('citation_quote_offset_mismatch: %s text[%r:%r]!=quote' % (cid, cs, ce))
            qid = c.get('question_id')
            if qid not in q_by_id:
                errs_c.append('citation_question_unknown: %s: %r' % (cid, qid))
            else:
                q = q_by_id[qid]
                if cid not in (q.get('citations') or []):
                    errs_c.append('citation_not_listed_in_question: %s: %s' % (cid, qid))
                claim = None
                for cl in (q.get('claims') or []):
                    if isinstance(cl, dict) and cl.get('claim_id') == c.get('claim_id'):
                        claim = cl
                        break
                if claim is None:
                    errs_c.append('citation_claim_unknown: %s: %r' % (cid, c.get('claim_id')))
                elif cid not in (claim.get('citations') or []):
                    errs_c.append('citation_not_referenced_by_claim: ' + cid)
                elif claim.get('text') != c.get('quote'):
                    errs_c.append('claim_text_differs_from_quote: %s: %s' % (qid, c.get('claim_id')))
                elif len(claim.get('citations') or []) == 1 and (claim.get('file') != c.get('file') or claim.get('paragraph') != loc.get('paragraph')):
                    errs_c.append('claim_location_mismatch: %s: %s' % (qid, c.get('claim_id')))
        cited_ok[cid] = not errs_c
        cite_errs.extend(errs_c)
        referenced.add(cid)
    for cid in sorted(cite_by_id):
        if cid not in referenced:
            cite_errs.append('citation_orphan: ' + cid)
    _add(checks, errors, warnings, 'citations', cite_errs)
    q_errs = []
    for qid in sorted(q_by_id):
        q = q_by_id[qid]
        stats['questions_checked'] += 1
        st = q.get('status')
        claims = q.get('claims') if isinstance(q.get('claims'), list) else []
        qcites = q.get('citations') if isinstance(q.get('citations'), list) else []
        unc = q.get('uncertainties') if isinstance(q.get('uncertainties'), list) else []
        codes = set(u.get('code') for u in unc if isinstance(u, dict))
        for cid in qcites:
            if cid not in cite_by_id:
                q_errs.append('citation_reference_unknown: %s: %s' % (qid, cid))
        claim_cites = []
        for cl in claims:
            if isinstance(cl, dict):
                for cid in (cl.get('citations') or []):
                    if cid not in cite_by_id:
                        q_errs.append('citation_reference_unknown: %s: %s' % (qid, cid))
                    if cid not in claim_cites:
                        claim_cites.append(cid)
        if claims and st in ('answered', 'partial', 'conflict'):
            for cid in qcites:
                if cid not in claim_cites:
                    q_errs.append('question_citations_not_bound_to_claims: %s: %s' % (qid, cid))
        for u in unc:
            if not isinstance(u, dict) or not u.get('code') or not u.get('message') or u.get('level') not in VALID_LEVELS:
                q_errs.append('uncertainty_schema_invalid: %s: %r' % (qid, str(u)[:80]))
        if st not in VALID_STATUSES:
            q_errs.append('question_status_invalid: %s: %r' % (qid, st))
            continue
        if st in ('answered', 'partial'):
            if not claims or not qcites:
                q_errs.append('answer_without_evidence: ' + qid)
            hist = bool(q.get('historical'))
            for cid in qcites:
                c = cite_by_id.get(cid)
                if c is None or not cited_ok.get(cid):
                    continue
                drec = rescan.get(c.get('file'))
                if drec and drec.get('authority') != 'active':
                    if not (hist and c.get('historical')):
                        q_errs.append('non_authoritative_source_in_answer: %s: %s (%s)' % (qid, cid, c.get('file')))
            if st == 'partial' and 'partial_coverage' not in codes:
                q_errs.append('partial_without_partial_coverage_note: ' + qid)
        elif st == 'conflict':
            groups = set()
            for cid in qcites:
                c = cite_by_id.get(cid)
                if c:
                    groups.add(c.get('doc_group') or ('file:' + str(c.get('file'))))
            if len(groups) < 2:
                q_errs.append('conflict_without_multiple_sources: ' + qid)
            if 'evidence_conflict' not in codes:
                q_errs.append('conflict_without_evidence_conflict_note: ' + qid)
            if not claims:
                q_errs.append('conflict_without_claims: ' + qid)
        else:
            if claims or qcites:
                q_errs.append('insufficient_status_with_citations: ' + qid)
            if not (codes & {'insufficient_evidence', 'version_not_found', 'empty_library', 'scope_not_found'}):
                q_errs.append('insufficient_without_reason: ' + qid)
            if not unc:
                q_errs.append('insufficient_without_uncertainty: ' + qid)
        if st in ('answered', 'partial', 'conflict') and qcites:
            ans_text = q.get('answer') if isinstance(q.get('answer'), str) else ''
            missing_markers = [cid for cid in qcites if ('[' + str(cid) + ']') not in ans_text]
            if missing_markers:
                warnings.append('answer_missing_citation_marker: %s: %s' % (qid, ', '.join(missing_markers[:3])))
        if q.get('short_answer') is not None and not isinstance(q.get('short_answer'), str):
            q_errs.append('short_answer_not_string_or_null: ' + qid)
        conf = q.get('confidence')
        if not isinstance(conf, (int, float)) or isinstance(conf, bool) or conf < 0 or conf > 1:
            q_errs.append('confidence_out_of_range: ' + qid)
    _add(checks, errors, warnings, 'questions', q_errs)
    top_errs = []
    if not isinstance(result.get('operations'), list):
        top_errs.append('operations_not_a_list')
    u = result.get('uncertainty')
    if not isinstance(u, dict) or not isinstance(u.get('items'), list):
        top_errs.append('uncertainty_not_structured')
    if not isinstance(result.get('failures_and_recovery'), dict):
        top_errs.append('failures_and_recovery_not_object')
    if result.get('status') not in ('complete', 'partial', 'blocked'):
        top_errs.append('run_status_invalid: %r' % result.get('status'))
    _add(checks, errors, warnings, 'structure', top_errs)
    der_errs = []
    der_warn = []
    summary = result.get('summary')
    if isinstance(summary, dict):
        if summary.get('question_count') != len(questions):
            der_errs.append('summary_mismatch: question_count result=%r actual=%d' % (summary.get('question_count'), len(questions)))
        if summary.get('citations') != len(citations_flat):
            der_errs.append('summary_mismatch: citations result=%r actual=%d' % (summary.get('citations'), len(citations_flat)))
        st_counts = {}
        for q in questions:
            if isinstance(q, dict):
                st_counts[q.get('status')] = st_counts.get(q.get('status'), 0) + 1
        s_st = summary.get('question_statuses') if isinstance(summary.get('question_statuses'), dict) else {}
        for k in sorted(set(list(st_counts.keys()) + list(s_st.keys()))):
            if st_counts.get(k, 0) != s_st.get(k, 0):
                der_errs.append('summary_mismatch: question_statuses.%s result=%r actual=%d' % (k, s_st.get(k), st_counts.get(k, 0)))
    elif summary is not None:
        der_errs.append('summary_mismatch: summary is not an object')
    perms = result.get('permissions')
    if isinstance(perms, dict):
        want_r = sorted(p for p, r in rescan.items() if r['permission'] == 'restricted')
        if sorted(perms.get('restricted_files') or []) != want_r:
            der_errs.append('permissions_section_mismatch: restricted_files')
        for p, r in rescan.items():
            ent = (perms.get('by_file') or {}).get(p)
            if isinstance(ent, dict) and ent.get('restricted') != (r['permission'] == 'restricted'):
                der_errs.append('permissions_section_mismatch: by_file.%s.restricted' % p)
    idx = result.get('index')
    if isinstance(idx, dict):
        idx_list = idx.get('indexed_files') if isinstance(idx.get('indexed_files'), list) else []
        if idx.get('indexed_files_count') != len(idx_list):
            der_errs.append('index_section_mismatch: indexed_files_count')
        want_idx = sorted(r['path'] for r in scan['files'] if r.get('searchable') and r.get('authority') in ('active', 'superseded', 'draft'))
        got_idx = sorted(str(x.get('file')) for x in idx_list if isinstance(x, dict))
        if got_idx != want_idx:
            der_errs.append('index_section_mismatch: indexed_files')
        excl = idx.get('excluded_files') if isinstance(idx.get('excluded_files'), list) else []
        if sorted(got_idx + [str(x.get('file')) for x in excl if isinstance(x, dict)]) != sorted(rescan.keys()):
            der_errs.append('index_section_mismatch: excluded_files')
    md = result.get('metadata')
    if isinstance(md, dict) and isinstance(md.get('field_names'), list):
        mf = scan.get('metadata_fields')
        want_fields = sorted(mf.keys()) if isinstance(mf, dict) else sorted(str(x) for x in (mf or []))
        if sorted(str(x) for x in md.get('field_names')) != want_fields:
            der_errs.append('metadata_section_mismatch: field_names')
    rec_sec = result.get('recovery')
    if isinstance(rec_sec, dict):
        rc = rec_sec.get('counts') if isinstance(rec_sec.get('counts'), dict) else {}
        acts = rec_sec.get('actions') if isinstance(rec_sec.get('actions'), list) else []
        unres = rec_sec.get('unresolved') if isinstance(rec_sec.get('unresolved'), list) else []
        if rc.get('actions') != len(acts) or rc.get('unresolved') != len(unres):
            der_errs.append('recovery_section_mismatch: counts')
    sr = result.get('search_results')
    if isinstance(sr, dict):
        entries = sr.get('entries') if isinstance(sr.get('entries'), list) else []
        sc = sr.get('counts') if isinstance(sr.get('counts'), dict) else {}
        if sc.get('requests') != len(entries) or sc.get('total_hits') != sum(len(e.get('hits') or []) for e in entries if isinstance(e, dict)):
            der_errs.append('search_results_mismatch: counts')
        for ent in entries:
            if not isinstance(ent, dict):
                der_errs.append('search_entry_invalid')
                continue
            eid = ent.get('id')
            hits = ent.get('hits') if isinstance(ent.get('hits'), list) else []
            if ent.get('status') not in ('hits', 'no_match'):
                der_errs.append('search_entry_invalid: %s: status=%r' % (eid, ent.get('status')))
            if ent.get('status') != ('hits' if hits else 'no_match'):
                der_errs.append('search_entry_status_mismatch: %s: status=%r hits=%d' % (eid, ent.get('status'), len(hits)))
            if ent.get('hit_count') != len(hits):
                der_errs.append('search_entry_status_mismatch: %s: hit_count' % (eid,))
            for hit in hits:
                if not isinstance(hit, dict):
                    der_errs.append('search_hit_invalid: %s' % (eid,))
                    continue
                hp = hit.get('file')
                hrec = rescan.get(hp)
                hres = result_files.get(hp)
                if hrec is None or hres is None:
                    der_errs.append('search_hit_unknown_file: %s: %s' % (eid, hp))
                    continue
                if hrec['permission'] == 'restricted':
                    der_errs.append('search_hit_restricted_file: %s: %s' % (eid, hp))
                    continue
                if not hrec.get('searchable') or hrec.get('authority') not in ('active', 'superseded', 'draft'):
                    der_errs.append('search_hit_file_not_indexed: %s: %s' % (eid, hp))
                if hit.get('sha256') != hrec.get('sha256') or hit.get('sha256') != hres.get('sha256'):
                    der_errs.append('search_hit_sha_mismatch: %s: %s' % (eid, hp))
                if hit.get('version_state') != hrec.get('version_state') or hit.get('doc_group') != hrec.get('doc_group') or hit.get('version') != hrec.get('version_label'):
                    der_errs.append('search_hit_version_metadata_mismatch: %s: %s' % (eid, hp))
                if bool(hit.get('authoritative')) != bool(hrec.get('is_active')) or bool(hit.get('historical')) != (hrec.get('authority') in ('superseded', 'draft')):
                    der_errs.append('search_hit_version_metadata_mismatch: %s: %s flags' % (eid, hp))
                paras = paras_of(hp)
                hpara = None
                if paras is not None:
                    for cand_p in paras:
                        if cand_p.get('i') == hit.get('paragraph'):
                            hpara = cand_p
                            break
                if hpara is None:
                    der_errs.append('search_hit_paragraph_missing: %s: %s: %r' % (eid, hp, hit.get('paragraph')))
                    continue
                hloc = hit.get('locator') if isinstance(hit.get('locator'), dict) else {}
                for key in LOCATOR_KEYS:
                    if key in hpara and hpara[key] is not None:
                        if hloc.get(key) != hpara[key]:
                            der_errs.append('search_hit_locator_mismatch: %s: %s: %s' % (eid, hp, key))
                    elif key in hloc and hloc[key] is not None:
                        der_errs.append('search_hit_locator_mismatch: %s: %s: unexpected %s' % (eid, hp, key))
                hq = hit.get('quote')
                htext = hpara.get('text', '')
                if not isinstance(hq, str) or not hq or hq not in htext:
                    der_errs.append('search_hit_quote_not_substring: %s: %s' % (eid, hp))
                else:
                    hs, he = hit.get('char_start'), hit.get('char_end')
                    if not _is_int(hs) or not _is_int(he) or hs < 0 or he > len(htext) or htext[hs:he] != hq:
                        der_errs.append('search_hit_quote_offset_mismatch: %s: %s' % (eid, hp))
    _add(checks, errors, warnings, 'derived_sections', der_errs)
    stats['errors'] = len(errors)
    stats['warnings'] = len(warnings)
    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'checks': checks, 'stats': stats}


def verify_result(result, case_path, library_override=None):
    # Any unexpected structure or scanner failure becomes a structured report instead of a crash.
    try:
        return _verify_impl(result, case_path, library_override=library_override)
    except Exception as exc:
        return {'ok': False, 'errors': ['verify_internal_error: %s: %s' % (type(exc).__name__, exc)], 'warnings': [], 'checks': [], 'stats': {'files_checked': 0, 'citations_checked': 0, 'questions_checked': 0, 'errors': 1, 'warnings': 0}}
