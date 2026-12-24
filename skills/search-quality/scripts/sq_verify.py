'''search-quality: independent verification of result.json against case.json and sources.'''
from __future__ import annotations
from sq_io import sha
from sq_rules import aggregate_overall, DOC_TYPES
from sq_locate import verify_evidence

REQUIRED_TOP = ['case_id', 'status', 'query', 'candidates', 'evaluations', 'evidence_index',
                'omissions', 'conflicts', 'uncertainty', 'run_meta', 'contract_fill', 'search_summary',
                'ranking', 'query_log', 'references', 'tracking', 'rubric', 'appraisal_dimensions',
                'review_queue', 'scope_limits']
VALID_STATUS = ('complete', 'partial', 'empty_no_candidates', 'failed_input')
VALID_DECISIONS = ('include', 'borderline_review', 'exclude')
VALID_OVERALL = ('low', 'some_concerns', 'high', 'insufficient_evidence')
VALID_AVAIL = ('full_text', 'abstract_only', 'metadata_only', 'restricted')

def verify_result(case, result):
    checks = []
    issues = []
    def add(name, ok, detail=''):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        if not ok:
            issues.append(name + (': ' + detail if detail else ''))
    if not isinstance(result, dict):
        return {'ok': False, 'checks': [{'name': 'result_is_object', 'ok': False}], 'issues': ['result is not a JSON object'], 'issues_count': 1}
    add('case_id_preserved', result.get('case_id') == case.get('case_id'),
        'result=' + str(result.get('case_id')) + ' case=' + str(case.get('case_id')))
    missing_fields = [f for f in case.get('contract_fields', []) if f not in result]
    add('contract_fields_present', not missing_fields, 'missing: ' + ', '.join(missing_fields))
    missing_top = [k for k in REQUIRED_TOP if k not in result]
    add('required_top_keys', not missing_top, 'missing: ' + ', '.join(missing_top))
    add('status_valid', result.get('status') in VALID_STATUS, 'status=' + str(result.get('status')))
    docs = {c['doc_id']: c for c in case.get('candidates', [])}
    screened = result.get('candidates') or []
    screened_ids = [s.get('doc_id') for s in screened]
    unknown = sorted(set(str(x) for x in screened_ids) - set(docs))
    add('candidate_ids_from_input', not unknown, 'unknown: ' + ', '.join(unknown))
    add('candidate_ids_unique', len(screened_ids) == len(set(screened_ids)), 'duplicates found' if len(screened_ids) != len(set(screened_ids)) else '')
    bad_dec = [s.get('doc_id') for s in screened if s.get('decision') not in VALID_DECISIONS]
    add('screening_decisions_valid', not bad_dec, 'bad: ' + ', '.join(map(str, bad_dec)))
    no_reason = [s.get('doc_id') for s in screened if not str(s.get('reason', '')).strip()]
    add('screening_reasons_present', not no_reason, 'missing reason: ' + ', '.join(map(str, no_reason)))
    evals = result.get('evaluations') or []
    eval_ids = [e.get('doc_id') for e in evals]
    unknown_e = sorted(set(str(x) for x in eval_ids) - set(docs))
    add('evaluation_ids_from_input', not unknown_e, 'unknown: ' + ', '.join(unknown_e))
    add('evaluation_ids_unique', len(eval_ids) == len(set(eval_ids)), '')
    add('evaluations_cover_candidates', set(eval_ids) == set(screened_ids),
        'only in candidates: ' + str(sorted(set(screened_ids) - set(eval_ids))) + '; only in evaluations: ' + str(sorted(set(eval_ids) - set(screened_ids))))
    # evidence check
    ev_checked = 0
    ev_bad = []
    for ev in evals:
        did = ev.get('doc_id')
        cand = docs.get(did)
        cps = ev.get('checkpoints') or []
        for cp in cps:
            for e in (cp.get('evidence') or []) + (cp.get('risk_evidence') or []):
                ev_checked += 1
                if cand is None:
                    ev_bad.append(str(did) + ':doc_missing')
                    continue
                if e.get('doc_id') not in (None, did):
                    ev_bad.append(str(did) + ':doc_id_mismatch')
                for prob in verify_evidence(cand, e):
                    ev_bad.append(str(did) + '/' + str(cp.get('id')) + ':' + prob)
    add('evidence_quotes_verified', not ev_bad, '; '.join(ev_bad[:8]) + (' (+%d)' % (len(ev_bad) - 8) if len(ev_bad) > 8 else ''))
    idx = result.get('evidence_index') or []
    idx_quotes = [e for e in idx]
    in_eval = 0
    for ev in evals:
        for cp in ev.get('checkpoints') or []:
            in_eval += len(cp.get('evidence') or []) + len(cp.get('risk_evidence') or [])
    add('evidence_index_count_matches', len(idx_quotes) == in_eval and ev_checked == in_eval,
        'index=%d eval_slots=%d checked=%d' % (len(idx_quotes), in_eval, ev_checked))
    idx_ids = [e.get('evidence_id') for e in idx]
    add('evidence_index_ids_unique', len(idx_ids) == len(set(idx_ids)), '')
    idx_bad = []
    for e in idx:
        cand = docs.get(e.get('doc_id'))
        if cand is None:
            idx_bad.append(str(e.get('evidence_id')) + ':doc_missing')
            continue
        for prob in verify_evidence(cand, e):
            idx_bad.append(str(e.get('evidence_id')) + ':' + prob)
    add('evidence_index_quotes_verified', not idx_bad, '; '.join(idx_bad[:5]))
    # grade recomputation and abstention
    grade_bad = []
    abstain_bad = []
    avail_bad = []
    for ev in evals:
        did = str(ev.get('doc_id'))
        cps = ev.get('checkpoints') or []
        avail = ev.get('availability')
        if avail not in VALID_AVAIL:
            avail_bad.append(did + ':' + str(avail))
        recomputed = aggregate_overall(cps, avail)
        overall = ev.get('overall') or {}
        if overall.get('grade') != recomputed['grade']:
            grade_bad.append(did + ':stored=' + str(overall.get('grade')) + ',recomputed=' + str(recomputed['grade']))
        if overall.get('counts') != recomputed['counts']:
            grade_bad.append(did + ':counts_mismatch')
        if overall.get('grade') not in VALID_OVERALL:
            grade_bad.append(did + ':invalid_grade')
        if avail != 'full_text':
            if overall.get('grade') != 'insufficient_evidence' or not overall.get('abstained'):
                abstain_bad.append(did)
            for cp in cps:
                if cp.get('status') != 'insufficient_evidence' or cp.get('grade') != 'insufficient':
                    abstain_bad.append(did + '/' + str(cp.get('id')))
        for cp in cps:
            if cp.get('status') in ('reported', 'reported_with_concern') and not cp.get('evidence'):
                grade_bad.append(did + '/' + str(cp.get('id')) + ':reported_without_evidence')
            if cp.get('status') == 'insufficient_evidence' and cp.get('grade') != 'insufficient':
                grade_bad.append(did + '/' + str(cp.get('id')) + ':insufficient_grade_mismatch')
    add('overall_grades_recomputed', not grade_bad, '; '.join(grade_bad[:6]))
    add('availability_values_valid', not avail_bad, '; '.join(avail_bad[:6]))
    add('abstention_rules_respected', not abstain_bad, '; '.join(abstain_bad[:6]))
    # counts consistency
    summ = result.get('search_summary') or {}
    sc = summ.get('counts') or {}
    count_bad = []
    if sc.get('total') != len(screened):
        count_bad.append('search total')
    for dec in VALID_DECISIONS:
        actual = sum(1 for s in screened if s.get('decision') == dec)
        if sc.get(dec, 0) != actual:
            count_bad.append('search ' + dec)
    ec = (result.get('eval_counts') or {})
    if ec and ec.get('documents') != len(evals):
        count_bad.append('eval documents')
    add('counts_consistent', not count_bad, ', '.join(count_bad))
    om_unknown = sorted(set(str(o.get('doc_id')) for o in (result.get('omissions') or []) if o.get('doc_id') not in docs))
    add('omission_ids_from_input', not om_unknown, ', '.join(om_unknown))
    ranking = result.get('ranking')
    rk_bad = []
    if not isinstance(ranking, list):
        rk_bad.append('not_a_list')
    else:
        if [r.get('rank') for r in ranking] != list(range(1, len(screened) + 1)):
            rk_bad.append('rank_sequence')
        if [r.get('doc_id') for r in ranking] != screened_ids:
            rk_bad.append('doc_order_vs_candidates')
        if any(r.get('decision') not in VALID_DECISIONS for r in ranking):
            rk_bad.append('decision')
    add('ranking_consistent', not rk_bad, ', '.join(rk_bad))
    refs = result.get('references')
    ref_bad = []
    if not isinstance(refs, list):
        ref_bad.append('references_not_a_list')
        refs = []
    seen_ref = set()
    for r in refs:
        if not isinstance(r, dict):
            ref_bad.append('reference_entry_not_object')
            continue
        rid = r.get('ref_id')
        if rid in seen_ref:
            ref_bad.append('duplicate_ref_id:' + str(rid))
        seen_ref.add(rid)
        if r.get('source_doc_id') not in docs:
            ref_bad.append('unknown_source:' + str(rid))
        tgt = r.get('resolved_doc_id')
        if tgt is not None and tgt not in docs:
            ref_bad.append('unknown_target:' + str(rid))
    if sum(int(s.get('reference_count', 0) or 0) for s in screened) != len(refs):
        ref_bad.append('reference_count_sum')
    add('references_index_valid', not ref_bad, '; '.join(ref_bad[:6]))
    ql = result.get('query_log')
    add('query_log_present', isinstance(ql, dict) and isinstance(ql.get('query_terms'), list), '')
    add('tracking_present', isinstance(result.get('tracking'), dict), '')
    cf = result.get('contract_fill')
    cf_bad = []
    if isinstance(cf, dict):
        for field, info in cf.items():
            if field not in result:
                cf_bad.append(field)
            if isinstance(info, dict) and info.get('status') not in ('mapped', 'placeholder'):
                cf_bad.append(field + ':bad_status')
    add('contract_fill_consistent', not cf_bad and isinstance(cf, dict), ', '.join(cf_bad[:6]))
    unc = result.get('uncertainty')
    add('uncertainty_list_present', isinstance(unc, list), '')
    run_meta = result.get('run_meta') or {}
    add('run_meta_has_rubric_version', bool(run_meta.get('rubric_version')), '')
    tr = result.get('tracking') or {}
    scope_bad = []
    if tr.get('import_state_applied') is not False:
        scope_bad.append('import_state_applied_not_false')
    if tr.get('workflow_executed') not in (None, False):
        scope_bad.append('workflow_executed_not_false')
    rg = tr.get('reference_graph') or {}
    ig = (rg.get('stats') or {}).get('input_graph') if isinstance(rg, dict) else None
    if isinstance(ig, dict) and ig.get('applied') not in (None, False):
        scope_bad.append('input_graph_applied_not_false')
    sl = result.get('scope_limits')
    if (not isinstance(sl, dict) or sl.get('live_remote_coverage') is not False
            or sl.get('global_novelty_or_latest_publication_claim') is not False
            or sl.get('fabricated_full_text_or_citation_or_status_claim') is not False):
        scope_bad.append('scope_limits_missing_or_overclaim')
    add('scope_limits_and_echo_flags_valid', not scope_bad, '; '.join(scope_bad[:6]))
    rb = result.get('rubric')
    rb_bad = []
    if not isinstance(rb, dict) or not rb.get('version'):
        rb_bad.append('rubric_missing')
    elif rb.get('source') == 'input':
        if int(rb.get('checkpoint_count') or 0) != len(case.get('input_rubric') or []):
            rb_bad.append('rubric_input_count_mismatch')
    elif not int(rb.get('checkpoint_count') or 0):
        rb_bad.append('rubric_empty')
    add('rubric_overview_present', not rb_bad, '; '.join(rb_bad[:6]))
    ad = result.get('appraisal_dimensions')
    ad_bad = []
    if not isinstance(ad, list) or len(ad) != len(evals) or set(x.get('doc_id') for x in ad if isinstance(x, dict)) != set(eval_ids):
        ad_bad.append('appraisal_dimensions_doc_mismatch')
    else:
        for x in ad:
            dims = x.get('dimensions')
            if not isinstance(dims, list) or not dims:
                ad_bad.append('missing_dims:' + str(x.get('doc_id')))
                continue
            for d in dims:
                if not isinstance(d, dict) or not d.get('id'):
                    ad_bad.append('bad_dim:' + str(x.get('doc_id')))
    add('appraisal_dimensions_present', not ad_bad, '; '.join(ad_bad[:6]))
    rq = result.get('review_queue')
    rq_bad = []
    if not isinstance(rq, list):
        rq_bad.append('not_list')
    else:
        seen_q = set()
        for it in rq:
            if not isinstance(it, dict):
                rq_bad.append('entry_not_object')
                continue
            qid = it.get('queue_id')
            if qid in seen_q:
                rq_bad.append('duplicate_queue_id:' + str(qid))
            seen_q.add(qid)
            did = str(it.get('doc_id') or '')
            for part in [p2 for p2 in did.split(',') if p2]:
                if part not in docs:
                    rq_bad.append('unknown_doc:' + part)
            if it.get('priority') not in ('high', 'medium', 'low'):
                rq_bad.append('bad_priority:' + str(qid))
    add('review_queue_valid', not rq_bad, '; '.join(rq_bad[:6]))
    return {
        'ok': len(issues) == 0, 'case_id': result.get('case_id'), 'checks': checks,
        'issues_count': len(issues), 'issues': issues[:50], 'verified_evidence': ev_checked,
        'verified_checks': len(checks),
    }
