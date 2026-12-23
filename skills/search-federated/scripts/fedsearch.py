#!/usr/bin/env python3
# fedsearch.py - CLI for the search-federated skill (stdlib only, offline)
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import fs_core
import fs_verify


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def load_cfg_arg(args):
    cfg = None
    if getattr(args, 'config', None):
        cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))
    return cfg


def cmd_inspect(args):
    try:
        case = fs_core.load_case(args.case)
    except Exception as e:
        print(json.dumps({'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:300]}, ensure_ascii=False, indent=2))
        return 2
    info = fs_core.inspect_case(case, args.case, load_cfg_arg(args))
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    out_path = Path(args.out) / 'result.json'
    try:
        case = fs_core.load_case(args.case)
    except Exception as e:
        res = fs_core.failed_result(args.case, e)
        write_json(out_path, res)
        print(json.dumps({'status': 'failed', 'error': type(e).__name__ + ': ' + str(e)[:300], 'result': str(out_path)}, ensure_ascii=False, indent=2))
        return 2
    res = fs_core.run_case(case, args.case, load_cfg_arg(args), not args.no_scan)
    write_json(out_path, res)
    brief = {'result': str(out_path), 'case_id': res['case_id'], 'status': res['status'], 'summary': res['summary'], 'contract_missing': res.get('contract_check', {}).get('unmapped_fields', [])}
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    report = fs_verify.verify(args.case, args.result, skip_recompute=args.skip_recompute, config_path=args.config)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get('ok') else 1


def cmd_compare(args):
    case = fs_core.load_case(args.case)
    comp = fs_core.compare_naive(case, args.case, load_cfg_arg(args))
    if args.out:
        write_json(args.out, comp)
    print(json.dumps(comp, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args):
    base = Path(args.dir)
    base.mkdir(parents=True, exist_ok=True)
    case_path = HERE.parent / 'assets' / 'demo_case.json'
    case = fs_core.load_case(case_path)
    res = fs_core.run_case(case, case_path, None, True)
    write_json(base / 'result.json', res)
    comp = fs_core.compare_naive(case, case_path, None)
    write_json(base / 'compare.json', comp)
    rep = fs_verify.verify(case_path, base / 'result.json', skip_recompute=False)
    write_json(base / 'verify.json', rep)
    print(json.dumps({'result': str(base / 'result.json'), 'status': res['status'], 'summary': res['summary'], 'compare': comp, 'verify_ok': rep['ok'], 'verify_errors': rep['errors']}, ensure_ascii=False, indent=2))
    return 0 if rep['ok'] else 1


def build_parser():
    p = argparse.ArgumentParser(prog='fedsearch.py', description='Federated multi-database literature search (offline, deterministic)')
    sub = p.add_subparsers(dest='cmd')
    pi = sub.add_parser('inspect', help='detect sources, records and contract fields without writing')
    pi.add_argument('case')
    pi.add_argument('--config')
    pi.set_defaults(func=cmd_inspect)
    pr = sub.add_parser('run', help='run the full pipeline and write result.json')
    pr.add_argument('case')
    pr.add_argument('--out', default='out')
    pr.add_argument('--config')
    pr.add_argument('--no-scan', action='store_true')
    pr.set_defaults(func=cmd_run)
    pv = sub.add_parser('verify', help='verify result.json against case.json')
    pv.add_argument('case')
    pv.add_argument('result')
    pv.add_argument('--config')
    pv.add_argument('--skip-recompute', action='store_true')
    pv.set_defaults(func=cmd_verify)
    pc = sub.add_parser('compare', help='naive concatenation vs skill pipeline comparison')
    pc.add_argument('case')
    pc.add_argument('--config')
    pc.add_argument('--out')
    pc.set_defaults(func=cmd_compare)
    pd = sub.add_parser('demo', help='run bundled synthetic demo and self-check')
    pd.add_argument('dir', nargs='?', default='demo-out')
    pd.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except BrokenPipeError:
        return 0
    except Exception as e:
        print(json.dumps({'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:300]}, ensure_ascii=False, indent=2))
        return 2


if __name__ == '__main__':
    sys.exit(main())
