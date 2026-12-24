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


def verify_result(result, case_path, library_override=None):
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
        for cl in claims:
            if isinstance(cl, dict):
                for cid in (cl.get('citations') or []):
                    if cid not in cite_by_id:
                        q_errs.append('citation_reference_unknown: %s: %s' % (qid, cid))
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
    stats['errors'] = len(errors)
    stats['warnings'] = len(warnings)
    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'checks': checks, 'stats': stats}
