"""Command line entry for writing-glossary.

Subcommands: build, audit, verify, baseline, demo, inspect.
Exit codes: 0 ok; 1 verification failed; 2 bad input or usage error.
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import tg_util as U
import tg_sources as S
import tg_ops as O
import tg_engine as E
import tg_verify as V

SIDE = [('terms', 'terms.json'), ('pending', 'pending.json'), ('sources', 'sources.json'),
        ('evidence', 'evidence.json'), ('changes', 'changes.json'), ('run_log', 'run-log.json')]


def _print_json(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        h.update(f.read())
    return h.hexdigest()


def build(case_path, task_path=None, out_dir=None):
    """Run the pipeline, embed the self-check report and optionally write all artifacts."""
    cp = Path(case_path)
    raw = U.read_json(cp, 'case')
    if not isinstance(raw, dict):
        raise U.GlossaryError('case_json', 'case file must contain a JSON object')
    out = E.run_case(cp, task_path)
    diag = []
    lib, _, _, _ = E._resolve_existing(raw, cp.parent, diag)
    old_rows = O.normalize_existing(lib)
    srcinfo = S.normalize_sources(raw, cp.parent, diag)
    report = V.verify_result(out['result'], raw=raw, srcinfo=srcinfo, old_rows=old_rows)
    out['result']['verification'] = report
    out['verification'] = report
    if out_dir is not None:
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        for k, fn in SIDE:
            U.write_json(d / fn, out['result'][k])
        U.write_text(d / 'summary.md', out['summary_md'])
        U.write_json(d / 'result.json', out['result'])
    return out


def cmd_build(args):
    out = build(args.case, args.task, args.out)
    rep = out['verification']
    payload = {'ok': bool(rep['ok']), 'case_id': out['result'].get('case_id'),
               'out_dir': str(args.out) if args.out else '', 'counts': out['run_log']['counts'],
               'verification': {'ok': rep['ok'], 'checks_run': rep['checks_run'], 'passed': rep['passed'], 'failed': rep['failed']}}
    if args.out:
        payload['result_sha256'] = _sha256_file(Path(args.out) / 'result.json')
        payload['files'] = [fn for _, fn in SIDE] + ['summary.md', 'result.json']
    else:
        payload['result'] = out['result']
    _print_json(payload)
    return 0 if rep['ok'] else 1


def cmd_audit(args):
    _print_json(E.inspect_case(args.case))
    return 0


def cmd_verify(args):
    if not args.out:
        sys.stderr.write('error[usage]: verify requires --out <dir>\n')
        return 2
    rep = V.verify_output(args.out, args.case)
    _print_json(rep)
    return 0 if rep['ok'] else 1


def cmd_baseline(args):
    out = build(args.case, args.task, None)
    _print_json({'case_id': out['result'].get('case_id'), 'baseline': out['baseline']})
    return 0


def cmd_demo(args):
    out_dir = args.out
    if not out_dir:
        out_dir = tempfile.mkdtemp(prefix='tg-demo-')
    out = build(args.case, args.task, out_dir)
    rep = V.verify_output(out_dir, args.case)
    payload = {'ok': bool(rep['ok']), 'case_id': out['result'].get('case_id'), 'out_dir': out_dir,
               'counts': out['run_log']['counts'], 'baseline': out['baseline'],
               'verification': {'ok': rep['ok'], 'checks_run': rep['checks_run'], 'passed': rep['passed'],
                                'failed': rep['failed'], 'errors': rep['errors'][:10]},
               'terms': [{'id': t['id'], 'zh': t['zh'], 'en': t['en']} for t in out['terms']],
               'pending': [{'id': p['id'], 'zh': p['zh'], 'en': p['en'], 'reason': p['reason']} for p in out['pending']]}
    _print_json(payload)
    return 0 if rep['ok'] else 1


COMMANDS = {'build': cmd_build, 'audit': cmd_audit, 'inspect': cmd_audit, 'verify': cmd_verify,
            'baseline': cmd_baseline, 'demo': cmd_demo}


def main(argv=None):
    ap = argparse.ArgumentParser(prog='tg_cli.py',
                                 description='writing-glossary: offline deterministic bilingual term glossary builder and auditor')
    sub = ap.add_subparsers(dest='command')
    for name in sorted(COMMANDS):
        p = sub.add_parser(name)
        p.add_argument('--case', required=True, help='path to the case JSON file')
        p.add_argument('--task', default=None, help='optional task markdown, context only')
        p.add_argument('--out', default=None, help='output directory for artifacts')
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help(sys.stderr)
        return 2
    try:
        return COMMANDS[args.command](args)
    except U.GlossaryError as e:
        sys.stderr.write(U.err_text(e) + '\n')
        return 2
    except (OSError, ValueError) as e:
        sys.stderr.write('error[unexpected]: %s: %s\n' % (type(e).__name__, e))
        return 2


if __name__ == '__main__':
    sys.exit(main())
