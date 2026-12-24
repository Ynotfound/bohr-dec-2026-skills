#!/usr/bin/env python3
"""Command line entry point for the research-slr skill (offline, stdlib only, deterministic)."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from slr_util import (SlrError, clean_text, compact_json, default_search_dirs, discover_material_files,
                      write_json, write_json_compact)
from slr_core import normalize_records
from slr_case import (SKILL, SKILL_VERSION, build_result, collect_scope, find_record_items,
                      parse_contract, question_breakdown)
from slr_report import (build_protocol_md, build_report, build_search_md, csv_appraisal, csv_evidence,
                        csv_screening, failed_result, verify_result)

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


def _cap(v, n):
    s = v if isinstance(v, str) else ('' if v is None else str(v))
    return s if len(s) <= n else s[:n - 3] + '...'


def _cap_obj(obj, str_cap=240, list_cap=30, depth=0):
    if isinstance(obj, str):
        return _cap(obj, str_cap)
    if isinstance(obj, list):
        return [_cap_obj(x, str_cap, list_cap, depth + 1) for x in obj[:list_cap]]
    if isinstance(obj, dict) and depth < 5:
        return {str(k): _cap_obj(v, str_cap, list_cap, depth + 1) for k, v in obj.items()}
    if obj is None or isinstance(obj, (int, float, bool)):
        return obj
    return _cap(str(obj), str_cap)


def _fit_compact(obj, limit=1900):
    s = compact_json(obj)
    if len(s.encode('utf-8')) <= limit:
        return s
    keep = {}
    if isinstance(obj, dict) and isinstance(obj.get('case_id'), str):
        keep['case_id'] = obj['case_id']
    for str_cap, list_cap in ((120, 12), (60, 6), (40, 4), (28, 3), (18, 2)):
        tight = _cap_obj(obj, str_cap, list_cap)
        if keep and isinstance(tight, dict):
            tight.update(keep)
        s = compact_json(tight)
        if len(s.encode('utf-8')) <= limit:
            return s
    return s


def _write_companions(res, out_path):
    """Best-effort standalone review artifacts written next to result.json."""
    written = []
    try:
        out_dir = Path(out_path).resolve().parent
        docs = [('report.md', build_report(res)), ('protocol.md', build_protocol_md(res)),
                ('search_strategy.md', build_search_md(res)), ('screening_log.csv', csv_screening(res)),
                ('evidence_matrix.csv', csv_evidence(res)), ('quality_appraisal.csv', csv_appraisal(res))]
        for name, text in docs:
            try:
                with open(str(out_dir / name), 'w', encoding='utf-8', newline='\n') as f:
                    f.write(text)
                written.append(name)
            except (OSError, ValueError, TypeError):
                pass
    except Exception:
        pass
    return written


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
        'synthesis.json': {'case_id': cid, 'executive_summary': result.get('executive_summary'), 'synthesis': result.get('synthesis'),
                           'confidence': result.get('confidence'), 'conflicts': result.get('conflicts'),
                           'constraints': result.get('constraints'), 'bounded_proposal': result.get('bounded_proposal')},
        'gaps_uncertainty.json': {'case_id': cid, 'research_gaps': result.get('research_gaps'), 'uncertainty': result.get('uncertainty')},
        'verification.json': {'case_id': cid, 'verification': result.get('verification'), 'contract': result.get('contract')},
    }
    for name in WORK_FILES:
        write_json_compact(str(w / name), parts[name])
    return list(WORK_FILES)


def _summary(result, output=None, work_files=None, artifacts=None):
    pr = result.get('prisma') or {}
    v = result.get('verification') or {}
    inc = list(pr.get('included_ids') or [])
    unr = list((result.get('contract') or {}).get('unresolved_fields') or [])
    ob = result.get('output_budget') or {}
    return {'skill': SKILL, 'version': SKILL_VERSION, 'case_id': _cap(result.get('case_id'), 80),
            'status': result.get('status'), 'status_detail': _cap(result.get('status_detail'), 200),
            'prisma': {k: pr.get(k) for k in ('identified', 'duplicates_removed', 'screened', 'title_abstract_excluded',
                                              'title_abstract_uncertain', 'fulltext_assessed', 'fulltext_excluded',
                                              'fulltext_uncertain', 'included')},
            'prisma_consistent': pr.get('consistent'), 'included_ids': inc[:40],
            'included_ids_omitted': max(0, len(inc) - 40),
            'flow_boxes': len(pr.get('flow') or []),
            'proposal_steps': len((result.get('bounded_proposal') or {}).get('proposed_next_steps') or []),
            'constraints': len(result.get('constraints') or []),
            'contract_unresolved': unr[:10], 'contract_unresolved_omitted': max(0, len(unr) - 10),
            'question_breakdown_status': (result.get('question_breakdown') or {}).get('decomposition_status'),
            'material_files_discovered': (result.get('materials') or {}).get('discovered_count', 0),
            'verification': {'ok': v.get('ok'), 'checks_passed': v.get('checks_passed'),
                             'checks_total': v.get('checks_total'), 'failed': (v.get('failed') or [])[:10]},
            'output_budget': {'compact_bytes': ob.get('compact_bytes'), 'budget_bytes': ob.get('budget_bytes'),
                              'trimmed': ob.get('trimmed', False)},
            'output': _cap(str(output), 160) if output else None, 'work_files': list(work_files or []),
            'artifacts': list(artifacts or [])}


def cmd_inspect(args):
    case_path = args.case or ('/input/case.json' if os.path.isfile('/input/case.json') else None)
    if not case_path:
        raise SlrError('usage: slr.py inspect <case.json> (or provide /input/case.json)')
    raw = _load_json(case_path, 'case')
    if not isinstance(raw, (dict, list)):
        raise SlrError('case JSON must be an object or an array of records')
    items, info = find_record_items(raw)
    scope, notes = collect_scope(raw)
    task_text = None
    task_path = getattr(args, 'task', None) or '/input/task.md'
    try:
        if task_path and os.path.isfile(task_path):
            task_text = Path(task_path).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeDecodeError, ValueError):
        task_text = None
    contract = parse_contract(raw, task_text)
    case_dir = str(Path(case_path).resolve().parent)
    mfiles = discover_material_files(case_dir, default_search_dirs(case_dir, getattr(args, 'fulltext_dir', None)))
    embedded = 0
    retrieval_errors = 0
    for it in items:
        if isinstance(it, dict):
            for k, v in it.items():
                if str(k).lower() in ('fulltext', 'full_text', 'text', 'content') and isinstance(v, str) and len(v.strip()) >= 60:
                    embedded += 1
                    break
            low = {str(k).lower(): v for k, v in it.items()}
            st = str(low.get('status') or low.get('retrieval_status') or '').lower()
            if low.get('error') or low.get('retrieval_error') or any(w in st for w in ('error', 'fail', 'unavailable')):
                retrieval_errors += 1
    summary = {'case_id': _cap(_peek_case_id(raw, case_path), 80), 'records_found': len(items),
               'record_list_path': (info.get('found_at') or [None])[0], 'aux_merge': _cap_obj(info.get('aux')),
               'embedded_fulltext_records': embedded, 'retrieval_error_records': retrieval_errors,
               'question': _cap(scope.get('question'), 400),
               'scope': _cap_obj({k: v for k, v in scope.items() if k != 'question'}),
               'scope_notes': _cap_obj(notes, 160, 10),
               'contract_declared': bool(contract.get('declared')),
               'contract_source': contract.get('source'),
               'contract_fields': [f['name'] for f in contract.get('fields', [])][:60],
               'material_files': [p.name for p in mfiles][:20],
               'material_file_count': len(mfiles),
               'question_breakdown': _cap_obj(question_breakdown(scope, scope.get('question') or ''), 200, 20),
               'top_level_keys': (sorted(raw.keys()) if isinstance(raw, dict) else ['<root list>'])[:60]}
    if args.out:
        write_json_compact(args.out, summary)
    print(_fit_compact(summary))
    return 0


def _run_paths(args):
    case_opt = getattr(args, 'case_opt', None)
    out_opt = getattr(args, 'output_opt', None)
    p1, p2 = args.case, args.output
    case_path, out_path = case_opt, out_opt
    if case_path and not out_path:
        out_path = p2 or p1
    elif out_path and not case_path:
        case_path = p1
    elif not case_path and not out_path:
        case_path, out_path = p1, p2
    if not case_path and os.path.isfile('/input/case.json'):
        case_path = '/input/case.json'
    if not out_path:
        out_path = '/app/output/result.json' if os.path.isdir('/app/output') else 'result.json'
    if not case_path:
        raise SlrError('usage: slr.py run <case.json> <result.json> or slr.py run --case <case.json> --output <result.json> (defaults: /input/case.json, /app/output/result.json)')
    return case_path, out_path


def cmd_run(args):
    try:
        case_path, out_path = _run_paths(args)
    except SlrError as e:
        print(compact_json({'ok': False, 'error': _cap(str(e), 240)}))
        return 2
    overrides = {}
    work_files = []
    try:
        raw = _load_json(case_path, 'case')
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
                task_text = task_path if (len(str(task_path)) > 60 or chr(10) in str(task_path)) else None
        res = build_result(raw, case_path, overrides, protocol, task_text, getattr(args, 'fulltext_dir', None))
    except SlrError as e:
        res = failed_result(case_path, str(e), overrides if isinstance(overrides, dict) else None)
    except Exception as e:  # defensive: always emit an honest result file instead of crashing
        res = failed_result(case_path, type(e).__name__ + ': ' + str(e)[:200], overrides if isinstance(overrides, dict) else None)
    write_json_compact(out_path, res)
    companions = _write_companions(res, out_path)
    if args.work:
        work_files = _write_work(res, args.work)
    print(_fit_compact(_summary(res, out_path, work_files, companions)))
    return 0 if res.get('status') in ('ok', 'partial') else 2


def cmd_verify(args):
    out_path = args.output or ('/app/output/result.json' if os.path.isdir('/app/output') else 'result.json')
    case_path = args.case or ('/input/case.json' if os.path.isfile('/input/case.json') else None)
    if not case_path:
        print(compact_json({'ok': False, 'error': 'usage: slr.py verify <result.json> <case.json> (or provide /input/case.json)'}))
        return 2
    try:
        res = _load_json(out_path, 'result')
        raw = _load_json(case_path, 'case')
    except SlrError as e:
        print(compact_json({'ok': False, 'error': _cap(str(e), 240)}))
        return 2
    if not isinstance(res, dict):
        print(compact_json({'ok': False, 'error': 'result JSON must be an object'}))
        return 2
    items, _ = find_record_items(raw)
    case_dir = str(Path(case_path).resolve().parent)
    records, _, _ = normalize_records(items, case_dir, default_search_dirs(case_dir, getattr(args, 'fulltext_dir', None)))
    v = verify_result(res, records)
    checks = [{'id': c.get('id'), 'ok': c.get('ok'), 'skipped': bool(c.get('skipped')), 'detail': _cap(c.get('detail'), 100)}
              for c in (v.get('checks') or [])]
    out = {'ok': v.get('ok'), 'checks_passed': v.get('checks_passed'), 'checks_total': v.get('checks_total'),
           'failed': v.get('failed'), 'skipped': v.get('skipped'), 'checks': checks,
           'output': _cap(str(out_path), 160), 'case': _cap(str(case_path), 160)}
    text = _fit_compact(out)
    if len(text.encode('utf-8')) > 1900:
        out['checks'] = [{'id': c['id'], 'ok': c['ok']} for c in checks]
        text = _fit_compact(out)
    print(text)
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
            'flow_boxes': len((res.get('prisma') or {}).get('flow') or []),
            'proposal_steps': len(((res.get('bounded_proposal') or {}).get('proposed_next_steps')) or []),
            'constraints_count': len(res.get('constraints') or []),
            'executive_summary_present': bool(res.get('executive_summary')),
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
            'flow_boxes': facts.get('flow_boxes', 0), 'proposal_steps': facts.get('proposal_steps', 0),
            'constraints_count': facts.get('constraints_count', 0),
            'executive_summary_present': bool(facts.get('executive_summary_present')),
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
            'prisma_consistent': False, 'flow_boxes': 0, 'proposal_steps': 0, 'constraints_count': 0,
            'executive_summary_present': False,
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
                              and m['quotes_verified'] > 0 and m['prisma_consistent']
                              and m.get('flow_boxes', 0) >= 10 and m.get('proposal_steps', 0) >= 1
                              and m.get('constraints_count', 0) >= 3 and m.get('executive_summary_present'))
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
        ('PRISMA flow boxes with record ids', m.get('flow_boxes', 0), n.get('flow_boxes', 0)),
        ('Bounded proposal next steps', m.get('proposal_steps', 0), n.get('proposal_steps', 0)),
        ('Recorded constraints', m.get('constraints_count', 0), n.get('constraints_count', 0)),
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
    write_json_compact(str(out_dir / 'result.json'), res)
    companions = _write_companions(res, str(out_dir / 'result.json'))
    work_files = _write_work(res, out_dir / 'work' / 'slr')
    comp = compare_demo(res, expected, raw)
    comp['artifacts'] = {'result': str(out_dir / 'result.json'), 'comparison': str(out_dir / 'comparison.json'),
                         'reports': companions,
                         'work_dir': str(out_dir / 'work' / 'slr'), 'work_files': work_files}
    write_json_compact(str(out_dir / 'comparison.json'), comp)
    _print_demo(comp, res, out_dir)
    return 0 if comp.get('passed') else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog='slr.py', description='Executable systematic literature review pipeline (offline, stdlib only, deterministic).')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('inspect', help='inspect how a case file will be parsed without running the review')
    p.add_argument('case', nargs='?', default=None)
    p.add_argument('--out')
    p.add_argument('--task', '--task-text', dest='task', help='task text markdown used as contract fallback (default: /input/task.md if present)')
    p.add_argument('--fulltext-dir', action='append', dest='fulltext_dir', help='extra directory to search for full-text material files')
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('run', help='run the SLR pipeline on a case JSON and write result.json')
    p.add_argument('case', nargs='?', help='case JSON path (positional form: run CASE OUTPUT)')
    p.add_argument('output', nargs='?', help='output result JSON path (positional form or --output)')
    p.add_argument('-c', '--case', '--input', dest='case_opt', help='case JSON path (option form: run --case CASE --output OUT)')
    p.add_argument('-o', '--output', '--out', dest='output_opt', help='output result JSON path (option form)')
    p.add_argument('--work', help='directory for per-stage JSON artifacts')
    p.add_argument('--overrides', help='agent decisions / contract field overrides JSON (default: /app/work/overrides.json if present)')
    p.add_argument('--protocol', help='protocol overlay JSON (default: /app/work/protocol.json if present)')
    p.add_argument('--task', '--task-text', dest='task', help='task text markdown or its path, used for research-question and output-contract fallback (default: /input/task.md if present)')
    p.add_argument('--fulltext-dir', action='append', dest='fulltext_dir', help='extra directory to search for full-text material files (repeatable)')
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('verify', help='re-verify a result.json against its case records')
    p.add_argument('output', nargs='?', default=None)
    p.add_argument('case', nargs='?', default=None)
    p.add_argument('--fulltext-dir', action='append', dest='fulltext_dir', help='extra directory to search for full-text material files')
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('demo', help='run the synthetic demo case, compare with expectations and a naive baseline')
    p.add_argument('outdir')
    p.set_defaults(func=cmd_demo)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SlrError as e:
        print(compact_json({'ok': False, 'error': _cap(str(e), 240)}))
        return 2


if __name__ == '__main__':
    sys.exit(main())
