'''search-quality command line: inspect, screen, evaluate, run, verify, baseline, demo, rubric.'''
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from sq_io import SCHEMA, read_json, write_json, normalize_case, compact_case, workflow_queries
from sq_rules import RUBRIC_VERSION, THRESHOLDS, rubric_summary
from sq_search import screen_case, naive_screen
from sq_eval import evaluate_case, naive_evaluate_case, compare_methods, build_review_queue
from sq_verify import verify_result

CONTRACT_PATTERNS = [
    ('case_id', ('case_id', 'caseid', 'case id')),
    ('references', ('reference', 'citation_graph', 'citation graph', 'citation_network', 'cited_by', 'cited-by', 'reference_graph', 'retained_reference', 'literature_graph', '参考文献', '引文网络')),
    ('ranking', ('ranking', 'rank', 'ordering', '排序')),
    ('tracking', ('iteration', 'round', 'import', 'workflow', 'tracking', 'history', 'provenance', 'incremental', 'state', 'transcript', '迭代', '导入', '追踪', '过程')),
    ('query_log', ('query_log', 'queries', 'search_log', '检索式', '查询')),
    ('evidence_index', ('evidence', 'quote', 'anchor', 'citation', '证据', '引用')),
    ('evaluations', ('evaluat', 'apprais', 'quality', 'rubric', 'assessment', 'judgment', 'judgement', 'finding', 'rating', 'bias', '评价', '质量')),
    ('omissions', ('omission', 'missing', 'gap', '遗漏', '缺失')),
    ('conflicts', ('conflict', 'duplicate', '冲突', '重复')),
    ('uncertainty', ('uncertain', 'limitation', 'disclaimer', 'abstain', 'claim', '不确定', '局限', '声明')),
    ('candidates', ('candidate', 'screening', 'screen', 'search_result', 'papers', 'literature', 'corpus', 'records', 'selected', '候选', '筛选', '文献')),
    ('search_summary', ('search', 'scope', 'criteria', '检索', '范围')),
    ('status_detail', ('status', '状态')),
    ('review_queue', ('review_queue', 'manual_review', 'human_review', 'needs_review', '待复核')),
    ('scope_limits', ('scope_limit', 'scope', 'boundary', 'coverage', 'claim', '边界', '范围限制')),
]

SCOPE_LIMITS = {
    'live_remote_coverage': False,
    'global_novelty_or_latest_publication_claim': False,
    'fabricated_full_text_or_citation_or_status_claim': False,
    'remote_fetch_or_database_calls': False,
    'citation_verification': 'only supplied records and their listed references are linked; no external lookup or verification',
    'input_scope': 'organizer-supplied local materials only; companion workflow, rubric, contract and reference-graph files are echoed and indexed as given',
    'note': 'deterministic offline pass over supplied materials; output is a screening/appraisal scaffold with explicit abstentions, not a claim of complete coverage or up-to-date status',
}

def _dedupe(items, limit=80):
    out = []
    for x in items:
        if x not in out:
            out.append(x)
        if len(out) >= limit:
            break
    return out

def compute_status(case, screening, evalres):
    cands = case.get('candidates', [])
    notes = list(case.get('notes', []))
    if not cands:
        return {'status': 'empty_no_candidates',
                'detail': 'input case contains no candidate records; no literature or metadata was fabricated',
                'uncertainty': _dedupe(['no_candidates_in_input'] + notes)}
    partial = []
    unc = []
    for e in evalres.get('evaluations', []):
        if e.get('availability') != 'full_text':
            partial.append(e['doc_id'] + ':' + str(e.get('availability')))
            unc.append('abstained_no_full_text:' + e['doc_id'] + ' (' + str(e.get('availability')) + ')')
    borderline = [s['doc_id'] for s in screening.get('screened', []) if s.get('decision') == 'borderline_review']
    if borderline:
        partial.append('borderline_review=' + str(len(borderline)))
        unc.append('manual_screening_needed_for_borderline:' + ','.join(borderline))
    for s in screening.get('screened', []):
        if s.get('missing_fields') and s.get('decision') != 'exclude':
            unc.append('missing_metadata_in_included_record:' + s['doc_id'] + ' (' + ','.join(s['missing_fields']) + ')')
    for c in screening.get('conflicts', []):
        unc.append('conflict:' + c.get('type', '') + ':' + ','.join(c.get('doc_ids', [])))
    for n in screening.get('notes', []):
        unc.append('screening_note:' + n)
    for n in notes:
        unc.append('input_note:' + n)
    if any(e.get('preprint') for e in evalres.get('evaluations', [])):
        unc.append('preprint_or_unclear_venue_present; peer-review status unverified')
    nr = evalres.get('counts', {}).get('checkpoints_not_reported', 0)
    if nr:
        unc.append('not_reported_checkpoints=' + str(nr) + ': cue absence in full text is a reporting gap, not proof of non-performance')
    wf = case.get('workflow_input') or {}
    if wf:
        unc.append('input_workflow_fields_echoed_not_executed:' + ','.join(sorted(wf.keys())))
        if _has_import_scope(wf):
            unc.append('organizer_local_incremental_import_state_echoed_not_applied: no incremental import or state mutation is performed')
    else:
        unc.append('no_query_iteration_reference_graph_or_import_state_supplied; single-pass deterministic screening and appraisal only')
    ir = case.get('input_rubric') or []
    if ir:
        n_derived = sum(1 for it in ir if it.get('cue_source') != 'explicit')
        msg = 'checkpoint_rubric_from_input:' + str(len(ir)) + ' items'
        if n_derived:
            msg += '; cue_terms_derived_from_item_text_for_' + str(n_derived) + '_items_need_manual_confirmation'
        unc.append(msg)
    unc.append('deterministic_offline_lexical_method: no live database coverage, citation search or novelty claim')
    unc.append('scope_limits_declared: no live remote coverage, no global novelty/latest-publication claim, no fabricated full-text/citation/status claim')
    if partial:
        return {'status': 'partial', 'detail': 'completed deterministic screening and appraisal; limits: ' + '; '.join(partial),
                'uncertainty': _dedupe(unc)}
    return {'status': 'complete', 'detail': 'screening, ranking, appraisal and evidence anchoring completed on supplied materials',
            'uncertainty': _dedupe(unc)}



def _has_import_scope(wf):
    keys = ' '.join(str(k).lower() for k in (wf or {}).keys())
    return any(w in keys for w in ('import', 'incremental', 'state', 'batch', 'delta', 'progress'))

def _rubric_overview(case, evalres):
    ir = case.get('input_rubric') or []
    if ir:
        items = []
        for r in ir:
            items.append({'id': r.get('id'), 'dimension': r.get('dimension'),
                          'dimension_label': r.get('dimension_label'), 'question': r.get('question'),
                          'bias_domain': r.get('bias_domain'), 'cue_source': r.get('cue_source')})
        return {'version': evalres.get('rubric_version') or 'input-rubric/1.0', 'source': 'input',
                'checkpoint_count': len(ir), 'items': items, 'thresholds': THRESHOLDS}
    try:
        rs = rubric_summary()
    except Exception:
        rs = {}
    items = []
    for c in rs.get('checkpoints', []):
        items.append({'id': c.get('id'), 'dimension': c.get('dimension'),
                      'dimension_label': c.get('dimension_label'), 'question': c.get('question')})
    return {'version': rs.get('version') or RUBRIC_VERSION, 'source': 'builtin',
            'checkpoint_count': rs.get('checkpoint_count', len(items)),
            'dimensions': rs.get('dimensions', []), 'bias_domains': rs.get('bias_domains', []),
            'items': items, 'thresholds': rs.get('thresholds', THRESHOLDS)}

def build_result(case, screening, evalres):
    st = compute_status(case, screening, evalres)
    screened = screening.get('screened', [])
    search_summary = {k: v for k, v in screening.items()
                      if k not in ('screened', 'references', 'reference_graph', 'tracking_input')}
    search_summary['screened_count'] = len(screened)
    ranking = [{'rank': s.get('rank'), 'doc_id': s.get('doc_id'), 'score': s.get('score'),
                'decision': s.get('decision'), 'reason_codes': s.get('reason_codes', []),
                'duplicate_of': s.get('duplicate_of')} for s in screened]
    wf = case.get('workflow_input') or {}
    q_echo, _qsrc = workflow_queries(wf)
    if q_echo is not None:
        queries, q_src = q_echo, 'input_workflow'
    elif case.get('query'):
        queries, q_src = [case['query']], 'case_query'
    else:
        queries, q_src = [], 'none'
    query_log = {
        'research_query': case.get('query', ''),
        'queries': queries, 'queries_source': q_src,
        'query_terms': screening.get('query_terms', []),
        'field_weights': screening.get('field_weights'),
        'thresholds': screening.get('thresholds'),
        'executed_iterations': 1,
        'note': 'single deterministic offline pass over supplied records only; any input query or iteration log is echoed verbatim, never expanded or regenerated',
    }
    import_scope = 'organizer_local_incremental' if _has_import_scope(wf) else 'none'
    tracking = {
        'input_workflow_present': sorted(wf.keys()),
        'input_workflow_echo': wf,
        'reference_graph': screening.get('reference_graph', {}),
        'reference_graph_applied': False,
        'workflow_executed': False,
        'import_scope': import_scope,
        'import_state_applied': False,
        'note': 'no incremental import or state mutation is performed; organizer-local import states, query/reference/iteration/quality workflows are echoed only to avoid fabricating progress',
    }
    result = {
        'schema': SCHEMA, 'case_id': case['case_id'], 'query': case.get('query', ''),
        'status': st['status'], 'status_detail': st['detail'],
        'candidates': screened,
        'ranking': ranking,
        'evaluations': evalres.get('evaluations', []),
        'evidence_index': evalres.get('evidence_index', []),
        'references': screening.get('references', []),
        'omissions': screening.get('omissions', []),
        'conflicts': screening.get('conflicts', []),
        'query_log': query_log,
        'tracking': tracking,
        'uncertainty': st['uncertainty'],
        'search_summary': search_summary,
        'eval_counts': evalres.get('counts', {}),
        'rubric': _rubric_overview(case, evalres),
        'appraisal_dimensions': [{'doc_id': e.get('doc_id'), 'dimensions': e.get('appraisal_dimensions', [])}
                                 for e in evalres.get('evaluations', [])],
        'review_queue': build_review_queue(screening, evalres),
        'scope_limits': dict(SCOPE_LIMITS),
        'contract_fill': {},
        'run_meta': {
            'skill': 'search-quality', 'schema': SCHEMA,
            'rubric_version': evalres.get('rubric_version') or RUBRIC_VERSION,
            'rubric_source': evalres.get('counts', {}).get('rubric_source', 'builtin'),
            'methods': {'screening': screening.get('method'), 'evaluation': evalres.get('method')},
            'deterministic': True, 'offline': True, 'stdlib_only': True,
            'rubric_thresholds': THRESHOLDS,
            'screening_thresholds': screening.get('thresholds'),
            'reference_graph_stats': (screening.get('reference_graph') or {}).get('stats'),
        },
        'change_log': [
            {'step': 1, 'action': 'deterministic screening, appraisal and verification from input case'},
            {'step': 2, 'action': 'ranking, query log, reference graph and input workflow echo attached without generating new claims'},
            {'step': 3, 'action': 'quality rubric overview, per-document appraisal dimensions, human review queue and explicit scope limits attached'},
        ],
    }
    return result

def fill_contract(result, case):
    sources = {
        'case_id': result.get('case_id'), 'candidates': result.get('candidates'),
        'evaluations': result.get('evaluations'), 'evidence_index': result.get('evidence_index'),
        'omissions': result.get('omissions'), 'conflicts': result.get('conflicts'),
        'uncertainty': result.get('uncertainty'), 'search_summary': result.get('search_summary'),
        'ranking': result.get('ranking'), 'references': result.get('references'),
        'query_log': result.get('query_log'), 'tracking': result.get('tracking'),
        'rubric': result.get('rubric'), 'scope_limits': result.get('scope_limits'),
        'review_queue': result.get('review_queue'), 'appraisal_dimensions': result.get('appraisal_dimensions'),
        'status_detail': {'status': result.get('status'), 'detail': result.get('status_detail')},
    }
    fill = {}
    for field in case.get('contract_fields', []):
        if field in result and field not in ('contract_fill',):
            fill[field] = {'status': 'mapped', 'source': 'native', 'value_type': type(result[field]).__name__}
            if field == 'case_id':
                fill[field]['source'] = 'case_id'
            continue
        low = field.strip().lower()
        target = None
        if ('workflow' in low or 'iteration' in low or 'history' in low or 'log' in low or 'incremental' in low) and ('reference' in low or 'citation' in low or 'import' in low):
            target = 'tracking'
        elif ('rubric' in low or 'checklist' in low or 'instrument' in low) and not any(w in low for w in ('evaluat', 'apprais', 'assess', 'score', 'quality')):
            target = 'rubric'
        elif 'appraisal' in low and ('dimension' in low or 'domain' in low):
            target = 'appraisal_dimensions'
        else:
            for tgt, keys in CONTRACT_PATTERNS:
                if any(k in low for k in keys):
                    target = tgt
                    break
        if target and target in sources:
            result[field] = sources[target]
            fill[field] = {'status': 'mapped', 'source': target, 'value_type': type(result[field]).__name__}
        else:
            result[field] = {'status': 'not_produced', 'reason': 'contract field not mapped to deterministic pipeline output; fill from task.md and actual materials without fabricating'}
            fill[field] = {'status': 'placeholder', 'source': None}
    result['contract_fill'] = fill
    return fill

def run_case(case_path, input_dir=None):
    obj = read_json(case_path)
    base = input_dir if input_dir is not None else str(Path(case_path).resolve().parent)
    case = normalize_case(obj, base)
    screening = screen_case(case)
    evalres = evaluate_case(case)
    return obj, case, screening, evalres

def _guess_case_id(case_path):
    try:
        raw = Path(case_path).read_text(encoding='utf8', errors='replace')[:200000]
        m = re.search(r'"case_id"\s*:\s*"([^"]{1,120})"', raw)
        if m:
            return m.group(1)
    except Exception:
        pass
    return 'unknown-case'

def build_failure_result(case_path, exc):
    msg = (type(exc).__name__ + ': ' + str(exc))[:300]
    return {
        'schema': SCHEMA, 'case_id': _guess_case_id(case_path), 'query': '', 'status': 'failed_input',
        'status_detail': 'input could not be loaded or processed: ' + msg,
        'candidates': [], 'ranking': [], 'evaluations': [], 'evidence_index': [], 'references': [],
        'omissions': [], 'conflicts': [],
        'rubric': {'version': RUBRIC_VERSION, 'source': 'builtin'},
        'appraisal_dimensions': [], 'review_queue': [], 'scope_limits': dict(SCOPE_LIMITS),
        'uncertainty': ['input_failed:' + msg,
                        'no screening, appraisal, evidence or ranking was produced; nothing was fabricated',
                        'deterministic_offline_lexical_method: no live database coverage, citation search or novelty claim'],
        'query_log': {'research_query': '', 'queries': [], 'queries_source': 'none', 'query_terms': [],
                      'executed_iterations': 0,
                      'note': 'pipeline aborted before query processing; no search was run'},
        'tracking': {'input_workflow_present': [], 'input_workflow_echo': {}, 'reference_graph': {},
                     'import_state_applied': False,
                     'note': 'pipeline aborted before workflow input could be read'},
        'search_summary': {'counts': {'total': 0, 'include': 0, 'borderline_review': 0, 'exclude': 0},
                           'screened_count': 0, 'error': 'see status_detail'},
        'eval_counts': {'documents': 0, 'checkpoints_total': 0, 'checkpoints_reported': 0,
                        'checkpoints_not_reported': 0, 'checkpoints_abstained': 0, 'evidence_items': 0,
                        'abstained_documents': 0, 'overall_grades': {}, 'availability': {},
                        'rubric_source': 'builtin'},
        'contract_fill': {},
        'run_meta': {'skill': 'search-quality', 'schema': SCHEMA, 'rubric_version': RUBRIC_VERSION,
                     'rubric_source': 'builtin', 'deterministic': True, 'offline': True, 'stdlib_only': True,
                     'methods': {'screening': None, 'evaluation': None},
                     'rubric_thresholds': THRESHOLDS, 'screening_thresholds': None,
                     'self_check': {'ok': False, 'skipped': 'pipeline failed before a result could be produced'}},
        'change_log': [{'step': 1, 'action': 'input could not be processed; honest failed_input result written without fabricated content'}],
    }

def _failure_run(case_path, outdir, exc):
    result = build_failure_result(case_path, exc)
    out = Path(outdir)
    rep = {'ok': False, 'issues_count': 1, 'issues': ['pipeline_failed_before_verification'],
           'verified_checks': 0, 'verified_evidence': 0,
           'checks': [{'name': 'pipeline_completed', 'ok': False, 'detail': result['status_detail']}],
           'note': 'verification skipped because the input could not be processed; result.json is an honest empty scaffold'}
    written = False
    try:
        out.mkdir(parents=True, exist_ok=True)
        write_json(out / 'result.json', result)
        write_json(out / 'verify.json', rep)
        written = True
    except Exception:
        written = False
    return {'ok': False, 'failed': True, 'error': type(exc).__name__, 'message': str(exc),
            'status': result['status'], 'case_id': result['case_id'], 'outdir': str(out),
            'result': str(out / 'result.json') if written else None, 'written': written,
            'self_check': result['run_meta']['self_check'], 'verify_issues': rep['issues']}

def cmd_run(case_path, outdir, input_dir=None):
    try:
        obj, case, screening, evalres = run_case(case_path, input_dir)
        result = build_result(case, screening, evalres)
        fill_contract(result, case)
    except Exception as e:
        return _failure_run(case_path, outdir, e)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'screening.json', screening)
    write_json(out / 'evaluations.json', evalres)
    write_json(out / 'result.json', result)
    rep = verify_result(case, result)
    result['run_meta']['self_check'] = {'ok': rep['ok'], 'issues_count': rep['issues_count'],
                                        'verified_checks': rep['verified_checks'], 'verified_evidence': rep['verified_evidence']}
    write_json(out / 'result.json', result)
    write_json(out / 'verify.json', rep)
    return {'ok': rep['ok'], 'status': result['status'], 'case_id': result['case_id'],
            'outdir': str(out), 'result': str(out / 'result.json'),
            'counts': {'candidates': len(result['candidates']), 'evaluations': len(result['evaluations']),
                       'evidence': len(result['evidence_index']), 'omissions': len(result['omissions']),
                       'conflicts': len(result['conflicts'])},
            'self_check': result['run_meta']['self_check'], 'verify_issues': rep['issues']}

def cmd_verify(case_path, result_path, input_dir=None):
    obj = read_json(case_path)
    base = input_dir if input_dir is not None else str(Path(case_path).resolve().parent)
    case = normalize_case(obj, base)
    result = read_json(result_path)
    rep = verify_result(case, result)
    return rep

# ---PART2---
USAGE = 'usage: sq_cli.py <inspect|screen|evaluate|run|verify|baseline|demo|rubric> [args] [--input-dir DIR]'

def _base_for(case_path, input_dir):
    return input_dir if input_dir is not None else str(Path(case_path).resolve().parent)

def _emit(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))

def _require(rest, n, usage):
    if len(rest) < n:
        raise ValueError('usage: sq_cli.py ' + usage)

def cmd_screen(case_path, outdir, input_dir=None):
    obj = read_json(case_path)
    case = normalize_case(obj, _base_for(case_path, input_dir))
    sc = screen_case(case)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'screening.json', sc)
    return {'counts': sc['counts'], 'omissions': len(sc['omissions']), 'conflicts': len(sc['conflicts']),
            'query_terms': sc['query_terms'], 'out': str(out / 'screening.json')}

def cmd_evaluate(case_path, outdir, input_dir=None):
    obj = read_json(case_path)
    case = normalize_case(obj, _base_for(case_path, input_dir))
    ev = evaluate_case(case)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'evaluations.json', ev)
    return {'counts': ev['counts'], 'out': str(out / 'evaluations.json')}

def cmd_baseline(case_path, outdir, input_dir=None, gold=None):
    obj, case, screening, evalres = run_case(case_path, input_dir)
    if gold is None:
        g = obj.get('_demo_gold') or obj.get('demo_gold') or obj.get('gold')
        gold = g if isinstance(g, dict) else {}
    ns = naive_screen(case)
    ne = naive_evaluate_case(case)
    comp = compare_methods(case, screening, evalres, ns, ne, gold)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'naive_screening.json', ns)
    write_json(out / 'naive_evaluations.json', ne)
    write_json(out / 'comparison.json', comp)
    return {'outdir': str(out), 'comparison': comp}

def cmd_demo(outdir):
    asset = HERE.parent / 'assets' / 'case_demo.json'
    if not asset.is_file():
        raise ValueError('demo asset missing: assets/case_demo.json')
    obj = read_json(asset)
    gold = obj.get('_demo_gold') or {}
    case = normalize_case(obj, str(asset.parent))
    screening = screen_case(case)
    evalres = evaluate_case(case)
    result = build_result(case, screening, evalres)
    fill_contract(result, case)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'screening.json', screening)
    write_json(out / 'evaluations.json', evalres)
    write_json(out / 'result.json', result)
    rep = verify_result(case, result)
    result['run_meta']['self_check'] = {'ok': rep['ok'], 'issues_count': rep['issues_count'],
                                        'verified_checks': rep['verified_checks'], 'verified_evidence': rep['verified_evidence']}
    write_json(out / 'result.json', result)
    write_json(out / 'verify.json', rep)
    ns = naive_screen(case)
    ne = naive_evaluate_case(case)
    comp = compare_methods(case, screening, evalres, ns, ne, gold)
    write_json(out / 'naive_screening.json', ns)
    write_json(out / 'naive_evaluations.json', ne)
    write_json(out / 'comparison.json', comp)
    return {'ok': rep['ok'], 'synthetic_example': True, 'note': 'fictional demo asset; not an official case or score',
            'outdir': str(out), 'status': result['status'], 'verify': {'ok': rep['ok'], 'issues': rep['issues'],
            'verified_evidence': rep['verified_evidence']}, 'counts': result['eval_counts'],
            'search_counts': screening['counts'], 'comparison': comp}

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    input_dir = None
    rest = []
    i = 0
    while i < len(args):
        if args[i] == '--input-dir':
            if i + 1 >= len(args):
                print(json.dumps({'error': 'ValueError', 'message': 'missing value for --input-dir'}, ensure_ascii=False))
                return 2
            input_dir = args[i + 1]
            i += 2
        else:
            rest.append(args[i])
            i += 1
    if not rest:
        print(USAGE)
        return 2
    cmd = rest[0]
    try:
        if cmd == 'inspect':
            _require(rest, 2, 'inspect <case.json>')
            case = normalize_case(read_json(rest[1]), _base_for(rest[1], input_dir))
            _emit(compact_case(case))
            return 0
        if cmd == 'rubric':
            _emit(rubric_summary())
            return 0
        if cmd == 'screen':
            _require(rest, 3, 'screen <case.json> <outdir>')
            _emit(cmd_screen(rest[1], rest[2], input_dir))
            return 0
        if cmd == 'evaluate':
            _require(rest, 3, 'evaluate <case.json> <outdir>')
            _emit(cmd_evaluate(rest[1], rest[2], input_dir))
            return 0
        if cmd == 'run':
            _require(rest, 3, 'run <case.json> <outdir>')
            res = cmd_run(rest[1], rest[2], input_dir)
            _emit(res)
            if res.get('ok'):
                return 0
            return 2 if res.get('failed') else 1
        if cmd == 'verify':
            _require(rest, 3, 'verify <case.json> <result.json>')
            rep = cmd_verify(rest[1], rest[2], input_dir)
            _emit(rep)
            return 0 if rep.get('ok') else 1
        if cmd == 'baseline':
            _require(rest, 3, 'baseline <case.json> <outdir>')
            res = cmd_baseline(rest[1], rest[2], input_dir)
            _emit(res['comparison'])
            return 0
        if cmd == 'demo':
            _require(rest, 2, 'demo <outdir>')
            _emit(cmd_demo(rest[1]))
            return 0
        print(json.dumps({'error': 'ValueError', 'message': 'unknown command: ' + str(cmd) + '; ' + USAGE}, ensure_ascii=False))
        return 2
    except Exception as e:
        print(json.dumps({'error': type(e).__name__, 'message': str(e)}, ensure_ascii=False))
        return 2

if __name__ == '__main__':
    sys.exit(main())
