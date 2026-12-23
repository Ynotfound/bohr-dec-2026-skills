#!/usr/bin/env python3
'''CLI for writing-hedging-prevent: inspect, ledger, plan, lint, build, verify, demo, evaluate.'''
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import hp_io as IO
import hp_analyze as A
import hp_plan as P
import hp_build as B
import hp_demo as D


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_inspect(args):
    loaded = IO.load_case(args.case, args.input_dir)
    ledger = A.build_ledger(loaded)
    out = {'case_id': loaded['case_id'], 'title': loaded['title'], 'language': loaded['language'],
           'word_range': loaded['word_range'], 'outline_items': len(loaded['outline_items']),
           'status_counts': ledger['counts'],
           'ledger_items': [{'id': it['id'], 'status': it['status'], 'basis': it['basis'],
                             'topics': it['topics'], 'text': it['text'][:120]} for it in ledger['items']],
           'record_limits': [it['id'] for it in ledger['record_limits']],
           'record_negatives': [it['id'] for it in ledger['record_negatives']],
           'licensed_topics': ledger['licensed_topics'], 'design': ledger['design'],
           'contract_fields': [f['field'] for f in loaded['fields']],
           'contract_required': [f['field'] for f in loaded['fields'] if f['required']],
           'requirements_chars': len(loaded['requirements_text']),
           'records_chars': len(loaded['records_text']),
           'material_files': loaded['material_files'], 'uncertainty': ledger['uncertainty']}
    _print(out)
    return 0


def cmd_ledger(args):
    loaded = IO.load_case(args.case, args.input_dir)
    ledger = A.build_ledger(loaded)
    IO.dump_json(args.out, ledger)
    _print({'out': str(args.out), 'counts': ledger['counts'], 'licensed_topics': ledger['licensed_topics'],
            'record_limits': len(ledger['record_limits']), 'record_negatives': len(ledger['record_negatives'])})
    return 0


def cmd_plan(args):
    loaded = IO.load_case(args.case, args.input_dir)
    ledger = IO.read_json(args.ledger)
    plan = P.default_plan(ledger, loaded)
    IO.dump_json(args.out, plan)
    _print(P.plan_summary(plan, ledger))
    return 0


def _load_plan_ledger(args):
    return IO.read_json(args.ledger), IO.read_json(args.plan)


def cmd_lint(args):
    loaded = IO.load_case(args.case, args.input_dir)
    ledger, plan = _load_plan_ledger(args)
    draft = IO.read_text(args.draft)
    report = A.lint_draft(draft, ledger, plan, loaded)
    for iss in B._plan_extra_issues(plan, ledger):
        report['findings'].append(iss)
    A.finalize_report(report)
    if args.out:
        IO.dump_json(args.out, report)
    _print({'summary': B.summarize_report(report), 'status_suggestion': report['status_suggestion'],
            'coverage': report['coverage']})
    return 1 if report['counts']['high'] > 0 else 0


def cmd_build(args):
    ledger, plan = _load_plan_ledger(args)
    draft = IO.read_text(args.draft)
    res = B.build_all(args.case, ledger, plan, draft, args.out, input_dir=args.input_dir, report_dir=args.report_dir)
    _print({'status': res['report']['status'], 'counts': res['report']['counts'],
            'word_count': res['report']['word_count'], 'words_ok': res['report']['words_ok'],
            'coverage': res['report']['coverage'], 'result_keys': res['report']['result_keys'],
            'contract_fill': res['fill'], 'out_files': res['out_files'], 'work_files': res['work_files'],
            'findings_by_code': B.count_codes(res['report']['findings'])})
    return 0


def cmd_verify(args):
    ledger, plan = _load_plan_ledger(args)
    draft = IO.read_text(args.draft)
    ver = B.verify_build(args.case, ledger, plan, draft, args.out, input_dir=args.input_dir)
    _print(ver)
    return 0 if ver.get('match') else 1


def cmd_demo(args):
    summary = D.run_demo(args.out_dir)
    _print(summary)
    ok = summary['pipeline']['counts'].get('high', 0) == 0 and summary['verify'].get('match') is True
    return 0 if ok else 1


def cmd_evaluate(args):
    naive = IO.read_text(args.naive)
    curated = IO.read_text(args.curated)
    ev = B.evaluate_texts(args.case, naive, curated, input_dir=args.input_dir)
    if args.out:
        IO.dump_json(args.out, ev)
    _print(ev)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog='hedging.py',
                                description='Prevent redundant defensive expressions when drafting a scientific discussion section.')
    sub = p.add_subparsers(dest='cmd')
    s = sub.add_parser('inspect'); s.add_argument('case'); s.add_argument('--input-dir'); s.set_defaults(func=cmd_inspect)
    s = sub.add_parser('ledger'); s.add_argument('case'); s.add_argument('--input-dir'); s.add_argument('--out', required=True); s.set_defaults(func=cmd_ledger)
    s = sub.add_parser('plan'); s.add_argument('case'); s.add_argument('--ledger', required=True); s.add_argument('--input-dir'); s.add_argument('--out', required=True); s.set_defaults(func=cmd_plan)
    s = sub.add_parser('lint'); s.add_argument('case'); s.add_argument('--ledger', required=True); s.add_argument('--plan', required=True); s.add_argument('--draft', required=True); s.add_argument('--input-dir'); s.add_argument('--out'); s.set_defaults(func=cmd_lint)
    s = sub.add_parser('build'); s.add_argument('case'); s.add_argument('--ledger', required=True); s.add_argument('--plan', required=True); s.add_argument('--draft', required=True); s.add_argument('--out', required=True); s.add_argument('--report-dir'); s.add_argument('--input-dir'); s.set_defaults(func=cmd_build)
    s = sub.add_parser('verify'); s.add_argument('case'); s.add_argument('--ledger', required=True); s.add_argument('--plan', required=True); s.add_argument('--draft', required=True); s.add_argument('--out', required=True); s.add_argument('--input-dir'); s.set_defaults(func=cmd_verify)
    s = sub.add_parser('demo'); s.add_argument('out_dir'); s.set_defaults(func=cmd_demo)
    s = sub.add_parser('evaluate'); s.add_argument('case'); s.add_argument('--naive', required=True); s.add_argument('--curated', required=True); s.add_argument('--input-dir'); s.add_argument('--out'); s.set_defaults(func=cmd_evaluate)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except ValueError as e:
        print('error: %s' % e, file=sys.stderr)
        return 2
    except OSError as e:
        print('error: %s' % e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
