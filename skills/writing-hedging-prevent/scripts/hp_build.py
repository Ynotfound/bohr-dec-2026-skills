'''Build, verify and baseline-comparison helpers for writing-hedging-prevent.'''
import hashlib
import tempfile
from pathlib import Path
import hp_io as IO
import hp_analyze as A
import hp_plan as P


def _plan_extra_issues(plan, ledger):
    issues = A.validate_plan(plan or {}, ledger or {})
    plan_ids = {p.get('id') for p in (plan.get('items') or []) if isinstance(p, dict)}
    for it in ledger.get('items') or []:
        if it['status'] in A.FACT_STATUSES and not it.get('optional') and it['id'] not in plan_ids:
            issues.append({'code': 'PLAN_ITEM_MISSING', 'severity': 'medium', 'sentence': it.get('text', '')[:120],
                           'detail': 'verified/negative/boundary item %s is absent from the plan' % it['id']})
    return issues


STATUS_ZH = {'complete': '成功', 'partial': '部分完成', 'needs_review': '部分完成'}


def _localize_status(status, vocab):
    if vocab == 'zh':
        return STATUS_ZH.get(status, status)
    return status


def _status_and_flags(report, plan, ledger):
    high = report['counts']['high']
    plan_status = plan.get('status')
    uncertainty = list(report.get('uncertainty') or [])
    if plan_status in ('complete', 'partial', 'needs_review'):
        status = plan_status
        if high > 0 and status in ('complete', 'partial'):
            uncertainty.append('plan status %s downgraded to needs_review because high-severity findings remain' % status)
            status = 'needs_review'
    else:
        status = report['status_suggestion']
    ambiguous = any(it['status'] == 'ambiguous' for it in ledger.get('items') or [])
    needs_human = bool(plan.get('needs_human_review')) or status != 'complete' or ambiguous
    return status, needs_human, list(dict.fromkeys(uncertainty))


def build_all(case_path, ledger, plan, annotated_draft, out_dir, input_dir=None, report_dir=None):
    loaded = IO.load_case(case_path, input_dir)
    plan = plan or {}
    ledger = ledger or {}
    clean = P.compile_clean(annotated_draft or '')
    report = A.lint_draft(annotated_draft or '', ledger, plan, loaded)
    for iss in _plan_extra_issues(plan, ledger):
        report['findings'].append(iss)
    residual = A.check_clean(clean)
    if residual:
        report['findings'].insert(0, {'code': 'RESIDUAL_MARKER', 'severity': 'high',
                                      'sentence': residual[:120], 'detail': 'compiled body still contains a source marker'})
    if not clean.strip():
        report['findings'].append({'code': 'EMPTY_BODY', 'severity': 'high', 'sentence': '',
                                   'detail': 'compiled discussion body is empty'})
    A.finalize_report(report)
    status, needs_human, uncertainty = _status_and_flags(report, plan, ledger)
    if not clean.strip() and 'discussion body is empty' not in uncertainty:
        uncertainty.append('discussion body is empty')
    m = report['metrics']
    evidence = [
        {'check': 'lint', 'high': report['counts'].get('high', 0), 'medium': report['counts'].get('medium', 0),
         'low': report['counts'].get('low', 0), 'status': status},
        {'check': 'word_count', 'value': m.get('word_count'), 'range': m.get('word_range'), 'ok': m.get('words_ok')},
        {'check': 'coverage', 'required': m.get('required_total'), 'covered': m.get('required_covered'),
         'missing': (report.get('coverage') or {}).get('missing', [])},
        {'check': 'hedges', 'licensed': m.get('licensed_hedges', 0), 'unlicensed': m.get('unlicensed_hedges', 0)},
    ]
    status_out = _localize_status(status, loaded.get('status_vocab'))
    info = {'case_id': loaded.get('case_id') or ledger.get('case_id') or '',
            'discussion': clean,
            'word_count': m.get('word_count'),
            'status': status_out,
            'language': report.get('language'),
            'title': loaded.get('title'),
            'uncertainty': uncertainty,
            'needs_human_review': needs_human,
            'evidence': evidence}
    result, fill = IO.build_result(loaded['fields'], info, plan.get('contract_values') or {})
    if 'uncertainty' in result or 'uncertainties' not in result:
        result['uncertainty'] = fill['uncertainty']
    if result.get('status') is None:
        result['status'] = status_out
    if 'needs_human_review' in result and result['needs_human_review'] is None:
        result['needs_human_review'] = needs_human
    report['contract_fill'] = fill['fill']
    report['contract_source'] = loaded.get('contract_source', 'case')
    report['status'] = status
    report['result_keys'] = list(result.keys())
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    IO.dump_json(out / 'result.json', result)
    (out / 'discussion.md').write_text(clean, encoding='utf-8', newline='\n')
    work = Path(report_dir) if report_dir else out
    work.mkdir(parents=True, exist_ok=True)
    IO.dump_json(work / 'lint_report.json', report)
    IO.dump_json(work / 'plan_used.json', plan)
    IO.dump_json(work / 'ledger_used.json', ledger)
    run_summary = {'rule_version': 'whp-rules-v1', 'case_id': info['case_id'],
                   'status': report['status'], 'counts': report['counts'],
                   'word_count': m.get('word_count'), 'word_range': m.get('word_range'),
                   'words_ok': m.get('words_ok'), 'required': m.get('required_total'),
                   'covered': m.get('required_covered'),
                   'coverage_missing': list((report.get('coverage') or {}).get('missing') or []),
                   'contract_source': loaded.get('contract_source', 'none'),
                   'result_sha256': hashlib.sha256((out / 'result.json').read_bytes()).hexdigest(),
                   'discussion_sha256': hashlib.sha256((out / 'discussion.md').read_bytes()).hexdigest(),
                   'outputs': ['result.json', 'discussion.md']}
    IO.dump_json(work / 'run_summary.json', run_summary)
    return {'result': result, 'report': report, 'fill': fill['fill'], 'clean': clean,
            'out_files': ['result.json', 'discussion.md'],
            'work_files': ['lint_report.json', 'plan_used.json', 'ledger_used.json', 'run_summary.json']}


def verify_build(case_path, ledger, plan, annotated_draft, out_dir, input_dir=None):
    out = Path(out_dir)
    expected = ['result.json', 'discussion.md']
    missing = [f for f in expected if not (out / f).is_file()]
    if missing:
        return {'match': False, 'reason': 'missing output files: %s' % ', '.join(missing), 'files': {}}
    with tempfile.TemporaryDirectory() as tmp:
        res = build_all(case_path, ledger, plan, annotated_draft, tmp, input_dir=input_dir,
                        report_dir=Path(tmp) / 'work')
        rows = {}
        ok = True
        for f in expected:
            a = (out / f).read_bytes()
            b = (Path(tmp) / f).read_bytes()
            same = a == b
            ok = ok and same
            rows[f] = {'same': same, 'bytes': len(a),
                       'sha256_existing': hashlib.sha256(a).hexdigest()[:16],
                       'sha256_rebuilt': hashlib.sha256(b).hexdigest()[:16]}
    return {'match': ok, 'files': rows, 'status': res['report']['status'], 'counts': res['report']['counts']}


def count_codes(findings):
    out = {}
    for f in findings:
        code = f.get('code', '?')
        out[code] = out.get(code, 0) + 1
    return {k: out[k] for k in sorted(out)}


def summarize_report(report):
    m = report.get('metrics') or {}
    c = report.get('counts') or {}
    return {'status_suggestion': report.get('status_suggestion'),
            'high': c.get('high', 0), 'medium': c.get('medium', 0), 'low': c.get('low', 0),
            'hedge_occurrences': m.get('hedge_occurrences', 0),
            'licensed_hedges': m.get('licensed_hedges', 0),
            'unlicensed_hedges': m.get('unlicensed_hedges', 0),
            'boilerplate_hedges': m.get('boilerplate_hedges', 0),
            'epistemic_hedges': m.get('epistemic_hedges', 0),
            'unverified_defect_promotions': m.get('unverified_defect_promotions', 0),
            'unlicensed_defects': m.get('unlicensed_defects', 0),
            'causal_overclaims': m.get('causal_overclaims', 0),
            'fabricated_numbers': m.get('fabricated_numbers', 0),
            'redundant_sentences': m.get('redundant_sentences', 0),
            'required_total': m.get('required_total', 0),
            'required_covered': m.get('required_covered', 0),
            'required_coverage': '%d/%d' % (m.get('required_covered', 0), m.get('required_total', 0)),
            'word_count': m.get('word_count', 0), 'word_range': m.get('word_range'),
            'words_ok': m.get('words_ok'), 'sentences': m.get('sentences', 0),
            'mode': report.get('mode'),
            'findings_by_code': count_codes(report.get('findings') or [])}


def evaluate_texts(case_path, naive_text, curated_text, input_dir=None):
    loaded = IO.load_case(case_path, input_dir)
    ledger = A.build_ledger(loaded)
    plan = P.default_plan(ledger, loaded)
    rows = {}
    for label, text in (('naive', naive_text), ('pipeline', curated_text)):
        rep = A.lint_draft(text, ledger, plan, loaded)
        rep['findings'] = list(rep['findings']) + _plan_extra_issues(plan, ledger)
        A.finalize_report(rep)
        rows[label] = summarize_report(rep)
    return {'case_id': loaded.get('case_id', ''),
            'required': [p['id'] for p in plan['items'] if p.get('must_include') and not p.get('omit')],
            'rows': rows}
