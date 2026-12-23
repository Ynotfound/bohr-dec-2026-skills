#!/usr/bin/env python3
"""Command line entry point for the research-slr skill (offline, stdlib only, deterministic)."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from slr_util import SlrError, clean_text, write_json
from slr_core import normalize_records
from slr_case import SKILL, SKILL_VERSION, build_result, collect_scope, find_record_items, parse_contract
from slr_report import failed_result, verify_result

WORK_FILES = ('protocol.json', 'search.json', 'deduplication.json', 'screening.json', 'prisma.json',
              'quality_appraisal.json', 'evidence_matrix.json', 'synthesis.json', 'gaps_uncertainty.json',
              'verification.json')


def _load_json(path, label):
    p = Path(path)
    try:
        with p.open('r', encoding='utf-8-sig') as f:
            return json.load(f)
    except FileNotFoundError:
        raise SlrError(label + ' file not found: ' + str(p))
    except UnicodeDecodeError as e:
        raise SlrError(label + ' file is not valid UTF-8: ' + str(e)[:120])
    except json.JSONDecodeError as e:
        raise SlrError(label + ' file is not valid JSON: line ' + str(e.lineno) + ' col ' + str(e.colno))
    except OSError as e:
        raise SlrError(label + ' file could not be read: ' + str(e)[:120])


def _default_path(arg_value, fallback):
    if arg_value:
        return arg_value
    return fallback if fallback and os.path.isfile(fallback) else None


def _peek_case_id(raw, path):
    if isinstance(raw, dict):
        for k in ('case_id', 'caseId', 'caseID', 'task_id', 'challenge_id', 'id'):
            v = raw.get(k)
            if isinstance(v, (str, int)) and not isinstance(v, bool) and clean_text(v, False):
                return clean_text(v, False)
    return Path(path).stem


def _write_work(result, work_dir):
    w = Path(work_dir)
    w.mkdir(parents=True, exist_ok=True)
    cid = result.get('case_id')
    parts = {
        'protocol.json': {'case_id': cid, 'research_question': result.get('research_question'), 'protocol': result.get('protocol'), 'change_log': result.get('change_log')},
        'search.json': {'case_id': cid, 'search_strategy': result.get('search_strategy')},
        'deduplication.json': {'case_id': cid, 'deduplication': result.get('deduplication')},
        'screening.json': {'case_id': cid, 'screening': result.get('screening')},
        'prisma.json': {'case_id': cid, 'prisma': result.get('prisma')},
        'quality_appraisal.json': {'case_id': cid, 'quality_appraisal': result.get('quality_appraisal')},
        'evidence_matrix.json': {'case_id': cid, 'rows': result.get('evidence_matrix')},
        'synthesis.json': {'case_id': cid, 'synthesis': result.get('synthesis'), 'confidence': result.get('confidence'), 'conflicts': result.get('conflicts')},
        'gaps_uncertainty.json': {'case_id': cid, 'research_gaps': result.get('research_gaps'), 'uncertainty': result.get('uncertainty')},
        'verification.json': {'case_id': cid, 'verification': result.get('verification'), 'contract': result.get('contract')},
    }
    for name in WORK_FILES:
        write_json(str(w / name), parts[name])
    return list(WORK_FILES)


def _summary(result, output=None, work_files=None):
    pr = result.get('prisma') or {}
    v = result.get('verification') or {}
    return {'skill': SKILL, 'version': SKILL_VERSION, 'case_id': result.get('case_id'),
            'status': result.get('status'), 'status_detail': result.get('status_detail'),
            'prisma': {k: pr.get(k) for k in ('identified', 'duplicates_removed', 'screened', 'title_abstract_excluded',
                                              'title_abstract_uncertain', 'fulltext_assessed', 'fulltext_excluded',
                                              'fulltext_uncertain', 'included')},
            'prisma_consistent': pr.get('consistent'), 'included_ids': pr.get('included_ids') or [],
            'verification': {'ok': v.get('ok'), 'checks_passed': v.get('checks_passed'),
                             'checks_total': v.get('checks_total'), 'failed': v.get('failed') or []},
            'output': str(output) if output else None, 'work_files': work_files or []}


def cmd_inspect(args):
    raw = _load_json(args.case, 'case')
    if not isinstance(raw, (dict, list)):
        raise SlrError('case JSON must be an object or an array of records')
    items, info = find_record_items(raw)
    scope, notes = collect_scope(raw)
    contract = parse_contract(raw)
    embedded = 0
    for it in items:
        if isinstance(it, dict):
            for k, v in it.items():
                if str(k).lower() in ('fulltext', 'full_text', 'text', 'content') and isinstance(v, str) and len(v.strip()) >= 60:
                    embedded += 1
                    break
    summary = {'case_id': _peek_case_id(raw, args.case), 'records_found': len(items),
               'record_list_path': (info.get('found_at') or [None])[0], 'aux_merge': info.get('aux'),
               'embedded_fulltext_records': embedded, 'question': scope.get('question'),
               'scope': {k: v for k, v in scope.items() if k != 'question'}, 'scope_notes': notes,
               'contract_declared': bool(contract.get('declared')),
               'contract_fields': [f['name'] for f in contract.get('fields', [])],
               'top_level_keys': sorted(raw.keys()) if isinstance(raw, dict) else ['<root list>']}
    if args.out:
        write_json(args.out, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    overrides = {}
    work_files = []
    try:
        raw = _load_json(args.case, 'case')
        if not isinstance(raw, (dict, list)):
            raise SlrError('case JSON must be an object or an array of records')
        overrides_path = _default_path(args.overrides, '/app/work/overrides.json')
        protocol_path = _default_path(args.protocol, '/app/work/protocol.json')
        task_path = _default_path(args.task, '/input/task.md')
        if overrides_path:
            overrides = _load_json(overrides_path, 'overrides')
            if not isinstance(overrides, dict):
                raise SlrError('overrides JSON must be an object')
        protocol = _load_json(protocol_path, 'protocol') if protocol_path else None
        task_text = None
        if task_path:
            try:
                task_text = Path(task_path).read_text(encoding='utf-8-sig')
            except (OSError, UnicodeDecodeError):
                task_text = None
        res = build_result(raw, args.case, overrides, protocol, task_text)
    except SlrError as e:
        res = failed_result(args.case, str(e), overrides if isinstance(overrides, dict) else None)
    except Exception as e:  # defensive: always emit an honest result file instead of crashing
        res = failed_result(args.case, type(e).__name__ + ': ' + str(e)[:300], overrides if isinstance(overrides, dict) else None)
    write_json(args.output, res)
    if args.work:
        work_files = _write_work(res, args.work)
    print(json.dumps(_summary(res, args.output, work_files), ensure_ascii=False, indent=2))
    return 0 if res.get('status') in ('ok', 'partial') else 2


def cmd_verify(args):
    try:
        res = _load_json(args.output, 'result')
        raw = _load_json(args.case, 'case')
    except SlrError as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False, indent=2))
        return 2
    if not isinstance(res, dict):
        print(json.dumps({'ok': False, 'error': 'result JSON must be an object'}, ensure_ascii=False, indent=2))
        return 2
    items, _ = find_record_items(raw)
    case_dir = str(Path(args.case).resolve().parent)
    records, _, _ = normalize_records(items, case_dir)
    v = verify_result(res, records)
    out = {'ok': v.get('ok'), 'checks_passed': v.get('checks_passed'), 'checks_total': v.get('checks_total'),
           'failed': v.get('failed'), 'skipped': v.get('skipped'), 'checks': v.get('checks'),
           'output': str(args.output), 'case': str(args.case)}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if v.get('ok') else 1


def _prf(exp_ids, pred_ids):
    exp, pred = set(exp_ids), set(pred_ids)
    tp = len(exp & pred)
    fp = len(pred - exp)
    fn = len(exp - pred)
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
    return {'tp': tp, 'fp': fp, 'fn': fn, 'precision': round(p, 4), 'recall': round(r, 4), 'f1': round(f1, 4),
            'false_positives': sorted(pred - exp), 'false_negatives': sorted(exp - pred)}


def _result_facts(res):
    rounds = (res.get('screening') or {}).get('rounds') or {}
    reasons = {}
    for stage in ('title_abstract', 'fulltext'):
        for d in rounds.get(stage) or []:
            if d.get('decision') == 'exclude':
                reasons[d.get('record_id')] = d.get('reason_code')
    grades = {a.get('record_id'): a.get('grade') for a in ((res.get('quality_appraisal') or {}).get('assessments') or [])}
    directions = {}
    for row in res.get('evidence_matrix') or []:
        f = (row.get('fields') or {}).get('direction')
        if isinstance(f, dict) and f.get('value'):
            directions[row.get('record_id')] = f.get('value')
    dup_map = {d.get('id'): d.get('merged_into') for d in ((res.get('deduplication') or {}).get('duplicates') or [])}
    v = res.get('verification') or {}
    quotes = 0
    for c in v.get('checks') or []:
        if c.get('id') == 'evidence_grounding':
            m = re.search(r'verified_quotes=(\d+)', str(c.get('detail') or ''))
            if m:
                quotes = int(m.group(1))
    return {'included_ids': list((res.get('prisma') or {}).get('included_ids') or []), 'duplicates': dup_map,
            'duplicates_removed': (res.get('deduplication') or {}).get('duplicates_removed', 0), 'reasons': reasons,
            'grades': grades, 'directions': directions,
            'conflict_types': sorted(c.get('type') for c in (res.get('conflicts') or [])),
            'gap_types': sorted(g.get('type') for g in (res.get('research_gaps') or [])),
            'uncertainty_types': sorted(set(u.get('type') for u in (res.get('uncertainty') or []))),
            'quotes_verified': quotes, 'prisma_consistent': bool((res.get('prisma') or {}).get('consistent')),
            'self_check': {'ok': v.get('ok'), 'passed': v.get('checks_passed'), 'total': v.get('checks_total'), 'failed': v.get('failed') or []},
            'status': res.get('status')}


def _score(facts, expected):
    exp_inc = expected.get('included_ids') or []
    exp_reason = {rid: code for code, ids in (expected.get('exclusion_reasons') or {}).items() for rid in ids}
    reason_hits = sum(1 for rid, code in exp_reason.items() if facts['reasons'].get(rid) == code)
    exp_grades = expected.get('grades') or {}
    grade_hits = sum(1 for rid, g in exp_grades.items() if facts['grades'].get(rid) == g)
    exp_dirs = expected.get('directions') or {}
    dir_hits = sum(1 for rid, d in exp_dirs.items() if facts['directions'].get(rid) == d)
    exp_dups = expected.get('duplicates') or {}
    dup_ok = facts['duplicates'] == {str(k): v for k, v in exp_dups.items()}
    return {'inclusion': _prf(exp_inc, facts['included_ids']), 'duplicates_expected': len(exp_dups),
            'duplicates_removed': facts['duplicates_removed'], 'duplicates_match': dup_ok,
            'reason_correct': reason_hits, 'reason_total': len(exp_reason),
            'reason_accuracy': round(reason_hits / len(exp_reason), 4) if exp_reason else 1.0,
            'grades_correct': grade_hits, 'grades_total': len(exp_grades),
            'directions_correct': dir_hits, 'directions_total': len(exp_dirs),
            'conflicts_found': len(facts['conflict_types']),
            'conflicts_match': facts['conflict_types'] == sorted(expected.get('conflict_types') or []),
            'gaps_found': len(facts['gap_types']),
            'gaps_match': facts['gap_types'] == sorted(expected.get('gap_types') or []),
            'uncertainty_types_match': all(t in facts['uncertainty_types'] for t in (expected.get('uncertainty_types_present') or [])),
            'quotes_verified': facts['quotes_verified'], 'prisma_consistent': facts['prisma_consistent'],
            'self_check': facts['self_check']}


def _naive_facts(raw, expected):
    naive_ids = (expected.get('naive_baseline') or {}).get('included_ids')
    if naive_ids is None:
        naive_ids = []
        items = raw.get('records') if isinstance(raw, dict) else raw
        for i, it in enumerate(items or []):
            if isinstance(it, dict) and 'fasting' in str(it.get('title') or '').lower():
                naive_ids.append(str(it.get('id') or ('N' + str(i + 1))))
    return {'included_ids': list(naive_ids), 'duplicates': {}, 'duplicates_removed': 0, 'reasons': {}, 'grades': {},
            'directions': {}, 'conflict_types': [], 'gap_types': [], 'uncertainty_types': [], 'quotes_verified': 0,
            'prisma_consistent': False,
            'self_check': {'ok': False, 'passed': 0, 'total': 0, 'failed': ['not_run']}, 'status': 'naive_baseline'}


def compare_demo(res, expected, raw):
    """Compare the pipeline result with hand-written expectations and a naive single-keyword baseline."""
    facts = _result_facts(res)
    comp = {'case_id': res.get('case_id'),
            'disclaimer': 'Synthetic demo with hand-written fictional records; these numbers are self-tests, not an official score.',
            'method': _score(facts, expected) if expected else None,
            'naive_title_keyword': _score(_naive_facts(raw, expected), expected) if expected else None}
    if expected:
        m = comp['method']
        comp['passed'] = bool(res.get('status') == 'ok' and facts['self_check']['ok'] and m['inclusion']['f1'] == 1.0
                              and m['duplicates_match'] and m['reason_accuracy'] == 1.0
                              and m['grades_correct'] == m['grades_total'] and m['directions_correct'] == m['directions_total']
                              and m['conflicts_match'] and m['gaps_match'] and m['uncertainty_types_match']
                              and m['quotes_verified'] > 0 and m['prisma_consistent'])
    else:
        comp['passed'] = bool(res.get('status') == 'ok' and facts['self_check']['ok'])
    return comp


def _print_demo(comp, res, out_dir):
    m = comp.get('method') or {}
    n = comp.get('naive_title_keyword') or {}
    print('Demo case: ' + str(comp.get('case_id')))
    print('Note: ' + str(comp.get('disclaimer')))
    print('Artifacts: ' + str(out_dir))
    print('')
    print('  ' + 'Metric'.ljust(42) + 'Method'.ljust(22) + 'Naive title filter')
    print('  ' + '-' * 80)
    rows = [
        ('Inclusion precision', '{:.2f} (TP={} FP={})'.format(m['inclusion']['precision'], m['inclusion']['tp'], m['inclusion']['fp']), '{:.2f} (TP={} FP={})'.format(n['inclusion']['precision'], n['inclusion']['tp'], n['inclusion']['fp'])),
        ('Inclusion recall', '{:.2f} (FN={})'.format(m['inclusion']['recall'], m['inclusion']['fn']), '{:.2f} (FN={})'.format(n['inclusion']['recall'], n['inclusion']['fn'])),
        ('Inclusion F1', '{:.2f}'.format(m['inclusion']['f1']), '{:.2f}'.format(n['inclusion']['f1'])),
        ('Duplicates removed (expected {})'.format(m.get('duplicates_expected')), '{} (match={})'.format(m.get('duplicates_removed'), m.get('duplicates_match')), '{} (match={})'.format(n.get('duplicates_removed'), n.get('duplicates_match'))),
        ('Exclusion reason-code accuracy', '{}/{}'.format(m.get('reason_correct'), m.get('reason_total')), '{}/{}'.format(n.get('reason_correct'), n.get('reason_total'))),
        ('Quality grade accuracy', '{}/{}'.format(m.get('grades_correct'), m.get('grades_total')), '{}/{}'.format(n.get('grades_correct'), n.get('grades_total'))),
        ('Direction extraction accuracy', '{}/{}'.format(m.get('directions_correct'), m.get('directions_total')), '{}/{}'.format(n.get('directions_correct'), n.get('directions_total'))),
        ('Conflicts found (match expected)', '{} ({})'.format(m.get('conflicts_found'), m.get('conflicts_match')), '{} ({})'.format(n.get('conflicts_found'), n.get('conflicts_match'))),
        ('Gap types found (match expected)', '{} ({})'.format(m.get('gaps_found'), m.get('gaps_match')), '{} ({})'.format(n.get('gaps_found'), n.get('gaps_match'))),
        ('Evidence quotes verified against text', m.get('quotes_verified'), n.get('quotes_verified')),
        ('PRISMA identities hold', m.get('prisma_consistent'), n.get('prisma_consistent')),
        ('Deterministic self-check', '{}/{} ok={}'.format((m.get('self_check') or {}).get('passed'), (m.get('self_check') or {}).get('total'), (m.get('self_check') or {}).get('ok')), 'not run'),
    ]
    for name, a, b in rows:
        print('  ' + str(name).ljust(42) + str(a).ljust(22) + str(b))
    print('')
    print('Result: ' + ('PASS' if comp.get('passed') else 'FAIL'))


def cmd_demo(args):
    out_dir = Path(args.outdir)
    case_path = SKILL_ROOT / 'assets' / 'demo_case.json'
    expected_path = SKILL_ROOT / 'assets' / 'demo_expected.json'
    raw = _load_json(str(case_path), 'demo case')
    expected = _load_json(str(expected_path), 'demo expected') if expected_path.is_file() else None
    res = build_result(raw, str(case_path))
    write_json(str(out_dir / 'result.json'), res)
    work_files = _write_work(res, out_dir / 'work' / 'slr')
    comp = compare_demo(res, expected, raw)
    comp['artifacts'] = {'result': str(out_dir / 'result.json'), 'comparison': str(out_dir / 'comparison.json'),
                         'work_dir': str(out_dir / 'work' / 'slr'), 'work_files': work_files}
    write_json(str(out_dir / 'comparison.json'), comp)
    _print_demo(comp, res, out_dir)
    return 0 if comp.get('passed') else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog='slr.py', description='Executable systematic literature review pipeline (offline, stdlib only, deterministic).')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('inspect', help='inspect how a case file will be parsed without running the review')
    p.add_argument('case')
    p.add_argument('--out')
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('run', help='run the SLR pipeline on a case JSON and write result.json')
    p.add_argument('case')
    p.add_argument('output')
    p.add_argument('--work', help='directory for per-stage JSON artifacts')
    p.add_argument('--overrides', help='agent decisions / contract field overrides JSON (default: /app/work/overrides.json if present)')
    p.add_argument('--protocol', help='protocol overlay JSON (default: /app/work/protocol.json if present)')
    p.add_argument('--task', help='task text markdown, used only if the case has no research question (default: /input/task.md if present)')
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('verify', help='re-verify a result.json against its case records')
    p.add_argument('output')
    p.add_argument('case')
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('demo', help='run the synthetic demo case, compare with expectations and a naive baseline')
    p.add_argument('outdir')
    p.set_defaults(func=cmd_demo)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SlrError as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    sys.exit(main())
