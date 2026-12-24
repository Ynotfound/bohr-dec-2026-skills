'''search-quality: rubric-driven quality evaluation, abstention and naive baseline (stdlib only).'''
from __future__ import annotations
from sq_rules import (RUBRIC_VERSION, BY_ID, applicable_checkpoints, detect_doc_type, detect_preprint,
                      aggregate_overall, summarize_bias, GRADE_LABELS, STATUS_LABELS)
from sq_locate import find_evidence

INPUT_RUBRIC_VERSION = 'input-rubric/1.0'

def evaluate_checkpoint(cand, cp, availability):
    if availability != 'full_text':
        out = {
            'id': cp['id'], 'dimension': cp['dimension'], 'dimension_label': cp['dimension_label'],
            'question': cp['question'], 'status': 'insufficient_evidence',
            'status_label': STATUS_LABELS['insufficient_evidence'],
            'grade': 'insufficient', 'grade_label': GRADE_LABELS['insufficient'],
            'rationale': 'only ' + str(availability) + ' available; cannot verify reporting or method quality at full-text level; abstain instead of guessing',
            'evidence': [], 'risk_evidence': [],
        }
        if cp.get('bias_domain'):
            out['bias_domain'] = cp['bias_domain']
        if cp.get('cue_source'):
            out['cue_source'] = cp['cue_source']
        return out
    pos = find_evidence(cand, cp['cues'], 'positive', limit=2)
    neg = find_evidence(cand, cp['risk_cues'], 'risk', limit=2)
    severe_neg = [e for e in neg if e.get('severe')]
    has_full = True
    if pos and neg:
        status = 'reported_with_concern'
        grade = 'high_concern' if severe_neg else 'some_concern'
        rationale = 'positive cue and risk cue both present; risk cue: ' + neg[0]['cue']
    elif pos:
        status = 'reported'
        grade = 'low_concern'
        rationale = 'positive cue present: ' + pos[0]['cue']
    elif neg:
        status = 'concern_only'
        grade = 'high_concern' if severe_neg else 'some_concern'
        rationale = 'risk cue present without positive cue: ' + neg[0]['cue']
    elif has_full:
        status = 'not_reported'
        grade = 'unclear'
        rationale = 'no cue found in the provided full text; counted as a reporting gap, not proof that the method was absent'
    else:
        status = 'insufficient_evidence'
        grade = 'insufficient'
        rationale = 'only ' + str(availability) + ' available; cannot judge; abstain instead of guessing'
    out = {
        'id': cp['id'], 'dimension': cp['dimension'], 'dimension_label': cp['dimension_label'],
        'question': cp['question'], 'status': status, 'status_label': STATUS_LABELS[status],
        'grade': grade, 'grade_label': GRADE_LABELS[grade], 'rationale': rationale,
        'evidence': pos[:1] if status in ('reported', 'reported_with_concern') else [],
        'risk_evidence': neg[:1],
    }
    if cp.get('bias_domain'):
        out['bias_domain'] = cp['bias_domain']
    if cp.get('cue_source'):
        out['cue_source'] = cp['cue_source']
        if cp['cue_source'] == 'derived':
            out['rationale'] = out['rationale'] + ' [cue terms derived from input rubric item text; confirm against source]'
    return out

def evaluate_candidate(cand, rubric_items=None):
    dtype, dtype_source = detect_doc_type(cand)
    availability = cand.get('availability', 'metadata_only')
    rubric_items = rubric_items or []
    cps = rubric_items if rubric_items else applicable_checkpoints(dtype)
    results = [evaluate_checkpoint(cand, cp, availability) for cp in cps]
    overall = aggregate_overall(results, availability)
    bias = summarize_bias(results)
    evidence = []
    for r in results:
        for ev in r['evidence']:
            evidence.append(dict(ev, checkpoint_id=r['id'], evidence_role='supporting'))
        for ev in r['risk_evidence']:
            evidence.append(dict(ev, checkpoint_id=r['id'], evidence_role='risk'))
    uncertainty = []
    if availability != 'full_text':
        uncertainty.append('full_text_unavailable:' + str(availability) + '; quality checkpoints abstained')
    if dtype_source == 'declared':
        uncertainty.append('study_type_from_input_declaration:' + dtype)
    else:
        uncertainty.append('study_type_inferred_by_rule:' + dtype + '; verify against source text')
    if dtype == 'unclear':
        uncertainty.append('study_type_unclear; only general checkpoints applied')
    if detect_preprint(cand):
        uncertainty.append('preprint_or_venue_unclear; peer-review status not verified')
    nr = overall['counts']['not_reported']
    if availability == 'full_text' and nr:
        uncertainty.append('not_reported=' + str(nr) + ': cue absence in supplied full text is not proof of non-performance')
    if cand.get('notes'):
        for n in cand['notes']:
            uncertainty.append('input_note:' + n)
    if cand.get('missing_fields'):
        uncertainty.append('missing_metadata:' + ','.join(cand['missing_fields']))
    if rubric_items:
        uncertainty.append('checkpoint_rubric_from_input:' + str(len(rubric_items)) + ' items')
        if any(cp.get('cue_source') == 'derived' for cp in rubric_items):
            uncertainty.append('rubric_cue_terms_derived_from_item_text; reported/not_reported judgments need manual confirmation')
    return {
        'doc_id': cand['doc_id'], 'title': cand.get('title', ''), 'year': cand.get('year'),
        'study_type': dtype, 'study_type_source': dtype_source,
        'availability': availability, 'preprint': detect_preprint(cand),
        'rubric_version': INPUT_RUBRIC_VERSION if rubric_items else RUBRIC_VERSION,
        'rubric_source': 'input' if rubric_items else 'builtin',
        'missing_fields': list(cand.get('missing_fields', [])),
        'checkpoints': results, 'bias_domains': bias, 'overall': overall,
        'appraisal_dimensions': _appraisal_dimensions(results, overall, bias, availability),
        'evidence': evidence, 'uncertainty': uncertainty,
    }



APPRAISAL_LABELS = {
    'low_concern': '低担忧', 'some_concern': '存在一定担忧', 'high_concern': '高度担忧',
    'not_reported': '未报告/无法确认', 'insufficient_evidence': '证据不足（已弃权）',
    'not_assessed': '未评估', 'sufficient': '证据较充分', 'limited': '证据有限',
}

def _appraisal_dimensions(results, overall, bias, availability):
    by_dim = {}
    for cp in results:
        if cp.get('status') == 'not_applicable':
            continue
        by_dim.setdefault(cp.get('dimension') or 'other', []).append(cp)

    def block(did, label, cps, level, extra_summary=None):
        quotes = []
        for cp in cps:
            for ev in (cp.get('risk_evidence') or []) + (cp.get('evidence') or []):
                q = ev.get('quote')
                if q and q not in quotes:
                    quotes.append(q)
        counts = {}
        for cp in cps:
            g = str(cp.get('grade'))
            counts[g] = counts.get(g, 0) + 1
        if extra_summary:
            summ = extra_summary
        elif cps:
            summ = '; '.join(sorted(set(str(cp.get('rationale', ''))[:140] for cp in cps if cp.get('rationale')))[:2])
        else:
            summ = 'no checkpoints assessed in this dimension'
        return {'id': did, 'label_zh': label, 'level': level,
                'level_label': APPRAISAL_LABELS.get(level, level),
                'checkpoint_ids': [cp['id'] for cp in cps], 'grade_counts': counts,
                'evidence_quotes': quotes[:3], 'summary': summ}

    def level_from(grades):
        if availability != 'full_text':
            return 'insufficient_evidence'
        if 'high_concern' in grades:
            return 'high_concern'
        if 'some_concern' in grades:
            return 'some_concern'
        if 'low_concern' in grades:
            return 'low_concern'
        return 'not_reported'

    design_cps = by_dim.get('design', []) + by_dim.get('sample', [])
    measure_cps = by_dim.get('measurement', []) + by_dim.get('analysis_reporting', [])
    design_lv = level_from([cp.get('grade') for cp in design_cps]) if design_cps else 'not_assessed'
    measure_lv = level_from([cp.get('grade') for cp in measure_cps]) if measure_cps else 'not_assessed'
    # bias risk from bias domains
    order = {'high_concern': 3, 'some_concern': 2, 'low_concern': 1, 'insufficient': 0}
    bias_lv = 'insufficient_evidence' if availability != 'full_text' else 'not_assessed'
    bias_quotes = []
    bias_ids = []
    worst_rank = -1
    if bias:
        for dom, info in bias.items():
            bias_ids.extend(info.get('checkpoint_ids') or [])
            lv = info.get('level')
            r = order.get(lv, 0)
            if r > worst_rank:
                worst_rank = r
                bias_lv = {'high_concern': 'high_concern', 'some_concern': 'some_concern',
                           'low_concern': 'low_concern', 'insufficient': 'insufficient_evidence'}.get(lv, 'insufficient_evidence')
                bias_quotes = list(info.get('evidence_quotes') or [])[:3]
        if availability != 'full_text':
            bias_lv = 'insufficient_evidence'
            bias_quotes = []
    # evidence sufficiency
    counts = overall.get('counts') or {}
    app = counts.get('applicable', 0)
    judged = counts.get('low_concern', 0) + counts.get('some_concern', 0) + counts.get('high_concern', 0)
    if availability != 'full_text':
        ev_lv = 'insufficient_evidence'
        ev_sum = 'only ' + str(availability) + ' available; full-text appraisal abstained'
    elif overall.get('grade') == 'insufficient_evidence':
        ev_lv = 'insufficient_evidence'
        ev_sum = 'insufficient evidence across checklist items; abstained'
    elif app and judged * 2 >= app:
        ev_lv = 'sufficient'
        ev_sum = str(judged) + '/' + str(app) + ' applicable checkpoints resolved from text evidence; concern ratio ' + str(overall.get('concern_ratio'))
    else:
        ev_lv = 'limited'
        ev_sum = str(judged) + '/' + str(app) + ' applicable checkpoints resolved from text evidence; not_reported=' + str(counts.get('not_reported', 0))
    return [
        block('research_design', '研究设计与样本', design_cps, design_lv),
        block('measurement_and_analysis', '测量、统计分析与报告完整性', measure_cps, measure_lv),
        {'id': 'bias_risk', 'label_zh': '偏倚风险', 'level': bias_lv,
         'level_label': APPRAISAL_LABELS.get(bias_lv, bias_lv),
         'checkpoint_ids': sorted(bias_ids), 'grade_counts': {},
         'evidence_quotes': bias_quotes[:3],
         'summary': 'worst bias domain level across ' + str(len(bias or {})) + ' domains; concern ratio ' + str(overall.get('concern_ratio'))},
        {'id': 'evidence_sufficiency', 'label_zh': '证据充分性', 'level': ev_lv,
         'level_label': APPRAISAL_LABELS.get(ev_lv, ev_lv),
         'checkpoint_ids': [cp['id'] for cp in results if cp.get('status') != 'not_applicable'],
         'grade_counts': dict(counts), 'evidence_quotes': [],
         'summary': ev_sum},
    ]

def build_review_queue(screening, evalres):
    items = []

    def add(doc_id, code, priority, detail, action):
        items.append({'doc_id': doc_id or '', 'reason_code': code, 'priority': priority,
                      'detail': detail, 'suggested_action': action})

    for s in screening.get('screened', []):
        did = s.get('doc_id')
        if s.get('decision') == 'borderline_review':
            add(did, 'borderline_review', 'high', s.get('reason', ''),
                'manual title/abstract screening against eligibility criteria')
        if s.get('decision') == 'include' and s.get('missing_fields'):
            add(did, 'missing_metadata', 'low', 'missing fields: ' + ','.join(s['missing_fields']),
                'verify metadata against source record before citing')
        if s.get('decision') == 'exclude' and s.get('duplicate_of'):
            add(did, 'duplicate_merged', 'low', 'merged into ' + str(s.get('duplicate_of')),
                'confirm duplicate grouping keeps the fuller record')
    for c in screening.get('conflicts', []):
        add(','.join(c.get('doc_ids') or []), 'conflict:' + str(c.get('type', '')),
            'medium', str(c.get('detail') or 'conflicting metadata across supplied records'),
            'resolve conflicting metadata manually; do not silently pick one value')
    for e in evalres.get('evaluations', []):
        did = e.get('doc_id')
        ov = e.get('overall') or {}
        g = ov.get('grade')
        if g == 'high':
            add(did, 'high_concern', 'high', 'overall grade high: ' + '; '.join(ov.get('rule_trace') or [])[:160],
                'manual full-text appraisal; do not rely on automated grade alone')
        elif g == 'some_concerns':
            add(did, 'some_concern', 'medium', 'overall grade some_concerns',
                'manual check of flagged risk cues and reporting gaps')
        elif g == 'insufficient_evidence':
            add(did, 'abstained_insufficient_evidence', 'medium',
                'availability=' + str(e.get('availability')) + '; appraisal abstained',
                'obtain full text before judging quality')
        nr = sum(1 for cp in (e.get('checkpoints') or []) if cp.get('status') == 'not_reported')
        if nr and g in ('low', 'some_concerns', 'high'):
            add(did, 'not_reported_checkpoints', 'low', str(nr) + ' checkpoints not reported in supplied text',
                'confirm whether the item was truly unreported or only absent from supplied text')
    prio = {'high': 0, 'medium': 1, 'low': 2}
    items.sort(key=lambda x: (prio.get(x.get('priority'), 3), x.get('doc_id', ''), x.get('reason_code', '')))
    for i, it in enumerate(items):
        it['queue_id'] = 'H%04d' % (i + 1)
    return items

def build_evidence_index(evals):
    flat = []
    for ev in evals:
        for e in ev.get('evidence', []):
            flat.append({
                'doc_id': e.get('doc_id', ev.get('doc_id')), 'checkpoint_id': e.get('checkpoint_id'),
                'evidence_role': e.get('evidence_role', 'supporting'), 'match_type': e.get('match_type'),
                'quote': e.get('quote'), 'block_id': e.get('block_id'), 'page': e.get('page'),
                'section': e.get('section'), 'paragraph': e.get('paragraph'),
                'sentence_index': e.get('sentence_index'), 'char_start': e.get('char_start'),
                'char_end': e.get('char_end'), 'cue': e.get('cue'), 'quote_sha256': e.get('quote_sha256'),
            })
    for i, e in enumerate(flat):
        e['evidence_id'] = 'E%04d' % (i + 1)
    return flat

def evaluate_case(case):
    rubric_items = case.get('input_rubric') or []
    evals = [evaluate_candidate(c, rubric_items) for c in case.get('candidates', [])]
    grades = {}
    avail = {}
    abstained = 0
    for e in evals:
        g = e['overall']['grade']
        grades[g] = grades.get(g, 0) + 1
        a = e.get('availability', 'unknown')
        avail[a] = avail.get(a, 0) + 1
        if e['overall'].get('abstained'):
            abstained += 1
    counts = {
        'documents': len(evals),
        'checkpoints_total': sum(len(e['checkpoints']) for e in evals),
        'checkpoints_reported': sum(1 for e in evals for c in e['checkpoints'] if c['status'] in ('reported', 'reported_with_concern')),
        'checkpoints_not_reported': sum(1 for e in evals for c in e['checkpoints'] if c['status'] == 'not_reported'),
        'checkpoints_abstained': sum(1 for e in evals for c in e['checkpoints'] if c['status'] == 'insufficient_evidence'),
        'evidence_items': sum(len(e['evidence']) for e in evals),
        'abstained_documents': abstained,
        'overall_grades': grades,
        'availability': avail,
        'rubric_source': 'input' if rubric_items else 'builtin',
    }
    return {
        'method': 'rubric_cue_match_with_abstention_v1',
        'rubric_version': INPUT_RUBRIC_VERSION if rubric_items else RUBRIC_VERSION,
        'evaluations': evals, 'evidence_index': build_evidence_index(evals), 'counts': counts,
    }

def naive_evaluate_case(case):
    rows = []
    for c in case.get('candidates', []):
        rows.append({
            'doc_id': c['doc_id'], 'title': c.get('title', ''),
            'overall': {'grade': 'acceptable', 'label': '设计合理、样本量适中、结论可靠'},
            'summary': '该研究设计合理、样本量适中、结论可靠。',
            'checkpoints': [], 'evidence': [], 'abstain': False,
        })
    return {'method': 'naive_summary_v0', 'evaluations': rows}

def _screen_metrics_from_full(screening, gold_included=None):
    inc = sorted(s['doc_id'] for s in screening.get('screened', []) if s['decision'] == 'include')
    out = {'included': inc, 'count': len(inc),
           'borderline_review': sorted(s['doc_id'] for s in screening.get('screened', []) if s['decision'] == 'borderline_review'),
           'duplicates_merged': sum(1 for s in screening.get('screened', []) if s.get('duplicate_of'))}
    if gold_included is not None:
        gold = set(gold_included)
        tp = len(set(inc) & gold)
        out['gold_included'] = sorted(gold)
        out['true_positive'] = tp
        out['precision'] = round(tp / len(inc), 3) if inc else 0.0
        out['recall'] = round(tp / len(gold), 3) if gold else 0.0
    return out

def _screen_metrics_from_naive(naive_screen_result, gold_included=None):
    inc = sorted(naive_screen_result.get('included', []))
    out = {'included': inc, 'count': len(inc), 'borderline_review': [], 'duplicates_merged': 0}
    if gold_included is not None:
        gold = set(gold_included)
        tp = len(set(inc) & gold)
        out['gold_included'] = sorted(gold)
        out['true_positive'] = tp
        out['precision'] = round(tp / len(inc), 3) if inc else 0.0
        out['recall'] = round(tp / len(gold), 3) if gold else 0.0
    return out

def _eval_metrics(evals):
    docs = evals.get('evaluations', [])
    cps = [cp for d in docs for cp in d.get('checkpoints', [])]
    judged = [cp for cp in cps if cp.get('status') in ('reported', 'reported_with_concern', 'concern_only')]
    with_ev = [cp for cp in cps if cp.get('evidence') or cp.get('risk_evidence')]
    dims = []
    grades = {}
    abstained = 0
    for d in docs:
        seen = set(cp['dimension'] for cp in d.get('checkpoints', []) if cp.get('status') not in (None, 'not_applicable'))
        dims.append(len(seen))
        g = (d.get('overall') or {}).get('grade')
        grades[str(g)] = grades.get(str(g), 0) + 1
        if (d.get('overall') or {}).get('abstained'):
            abstained += 1
    return {
        'documents': len(docs), 'checkpoints_total': len(cps), 'checkpoints_judged': len(judged),
        'checkpoints_with_evidence': len(with_ev), 'evidence_items': sum(len(d.get('evidence', [])) for d in docs),
        'dimensions_covered_total': sum(dims),
        'dimensions_covered_avg': round(sum(dims) / float(len(docs)), 2) if docs else 0.0,
        'abstained_documents': abstained, 'overall_grades': grades,
    }

def compare_methods(case, screening, eval_case_result, naive_screen_result, naive_eval_result, gold=None):
    gold = gold or {}
    gold_inc = gold.get('included')
    gold_overall = gold.get('overall') or {}
    full_m = _eval_metrics(eval_case_result)
    naive_m = _eval_metrics(naive_eval_result)
    agree_full = 0
    agree_naive = 0
    total_gold = 0
    per_doc = []
    full_by_id = {d['doc_id']: d for d in eval_case_result.get('evaluations', [])}
    naive_by_id = {d['doc_id']: d for d in naive_eval_result.get('evaluations', [])}
    for did in sorted(gold_overall):
        expected = gold_overall[did]
        total_gold += 1
        fg = ((full_by_id.get(did) or {}).get('overall') or {}).get('grade')
        ng = (naive_by_id.get(did) or {}).get('overall') or {}
        ok_full = fg == expected
        ok_naive = ng.get('grade') == expected
        agree_full += 1 if ok_full else 0
        agree_naive += 1 if ok_naive else 0
        per_doc.append({'doc_id': did, 'expected': expected, 'full': fg, 'naive': ng.get('grade'),
                        'full_match': ok_full, 'naive_match': ok_naive})
    return {
        'note': 'self-test comparison on synthetic or given labels only; not official scoring',
        'screening': {
            'full': _screen_metrics_from_full(screening, gold_inc),
            'naive': _screen_metrics_from_naive(naive_screen_result, gold_inc),
        },
        'evaluation': {
            'full': full_m, 'naive': naive_m,
            'gold_overall': {'total': total_gold, 'full_agree': agree_full, 'naive_agree': agree_naive, 'per_doc': per_doc},
        },
    }
