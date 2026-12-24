'''Offline CLI for library-classify: run, inspect, plan, apply, verify, rollback, demo.
Python 3.10+ standard library only; deterministic; UTF-8 without BOM.
'''
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

from lc_core import LCError, read_json, write_json, dump_json, sha256_bytes, safe_relpath, SKILL_NAME, SKILL_VERSION
from lc_engine import plan_case, verify_output, evaluate_gold, adapt_contract, contract_keys

MARKER = '.library-classify'
REQUIRED_OUTPUTS = ('result.json', 'manifest.json', 'operations.jsonl', 'rollback.json', 'rules.snapshot.json', 'index.json', 'inventory.json', 'versions.json', 'recovery_log.json')
DEFAULT_CASE_PATH = '/input/case.json'
DEFAULT_WORKDIR = '/app/output/library'
DEFAULT_RESULT = '/app/output/result.json'
DEFAULT_REPORT = '/app/work/verify-report.json'


def _print(obj):
    sys.stdout.write(dump_json(obj))


def _read_item_bytes(item):
    data = item.get('data')
    if data is not None:
        return data
    path = item.get('source_path')
    if not path:
        raise LCError('missing bytes for item ' + item['id'])
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise LCError('cannot read input for ' + item['id'] + ': ' + type(exc).__name__) from exc


def _check_managed(out):
    if out.exists():
        if not out.is_dir():
            raise LCError('output path exists and is not a directory: ' + out.name)
        marker = out / MARKER
        if not marker.is_file():
            if any(out.iterdir()):
                raise LCError('output directory is not empty and not managed by library-classify; choose a new directory')
        else:
            content = marker.read_text('utf8', errors='replace').strip()
            if not content.startswith(SKILL_NAME):
                raise LCError('output directory marker is not from library-classify')


def apply_case(case_path, outdir, rules_path=None, sidecar_dir=None, result_path=None):
    plan = plan_case(case_path, rules_path=rules_path, sidecar_dir=sidecar_dir)
    result = plan['result']
    out = Path(outdir)
    _check_managed(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.lc-stage-', dir=str(out.parent)))
    try:
        lib = stage / 'library'
        lib.mkdir()
        for item in sorted(plan['items'], key=lambda x: x['id']):
            final = item.get('organized_path') or item.get('archive_path')
            if not final:
                continue
            data = _read_item_bytes(item)
            if sha256_bytes(data) != item['sha256']:
                raise LCError('input changed while applying: ' + item['rel_path'])
            target = lib / final
            if target.exists():
                raise LCError('target collision in plan: ' + final)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        result['verification'] = {'method': 'internal_self_check', 'ok': False}
        write_json(stage / 'result.json', result)
        write_json(stage / 'manifest.json', result['manifest'])
        write_json(stage / 'rollback.json', [{'id': m['id'], 'path': m['output_path'], 'sha256': m['sha256']} for m in result['manifest']])
        write_json(stage / 'rules.snapshot.json', plan['rules'])
        write_json(stage / 'index.json', result['index'])
        write_json(stage / 'inventory.json', result['inventory'])
        write_json(stage / 'versions.json', result['versions'])
        write_json(stage / 'recovery_log.json', result['recovery_log'])
        ops_text = ''.join(json.dumps(op, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n' for op in result['operations'])
        (stage / 'operations.jsonl').write_text(ops_text, encoding='utf8', newline='\n')
        (stage / MARKER).write_text(SKILL_NAME + ' ' + SKILL_VERSION + '\n', encoding='utf8', newline='\n')
        check = verify_output(case_path, stage, rules_path=rules_path, sidecar_dir=sidecar_dir)
        if not check['ok']:
            raise LCError('self verification failed before publish: ' + '; '.join(check['errors'][:3]))
        result['verification'] = {
            'method': 'internal_self_check', 'ok': True,
            'checks_passed': check['summary'].get('checks', 0),
            'library_files': check['summary'].get('library_files', 0),
            'operations': check['summary'].get('operations', 0),
        }
        write_json(stage / 'result.json', result)
        backup = None
        if out.exists():
            backup = Path(tempfile.mkdtemp(prefix='.lc-old-', dir=str(out.parent)))
            backup.rmdir()
            out.rename(backup)
        stage.rename(out)
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    if result_path:
        rp = Path(result_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_bytes((out / 'result.json').read_bytes())
        if rp.parent.resolve() != out.resolve():
            for name in ('manifest.json', 'operations.jsonl', 'rollback.json', 'rules.snapshot.json', 'index.json', 'inventory.json', 'versions.json', 'recovery_log.json'):
                src = out / name
                if src.is_file():
                    try:
                        (rp.parent / name).write_bytes(src.read_bytes())
                    except OSError:
                        pass
    return result


def _safe_error(exc):
    if isinstance(exc, LCError):
        return str(exc)[:500]
    msg = getattr(exc, 'strerror', None) or str(exc) or type(exc).__name__
    return (type(exc).__name__ + ': ' + str(msg))[:500]


def _failure_payload(case_path, error):
    case_id = None
    contract = None
    try:
        case = read_json(case_path)
        if isinstance(case, dict):
            for k in ('case_id', 'id', 'caseId', 'caseID', 'task_id'):
                if case.get(k) is not None:
                    case_id = case[k]
                    break
            contract = case.get('output_contract')
            if contract is None:
                contract = case.get('contract')
    except Exception:
        pass
    msg = str(error)[:300]
    result = {
        'case_id': None if case_id is None else str(case_id),
        'skill': {'name': SKILL_NAME, 'version': SKILL_VERSION},
        'status': 'failed',
        'status_reasons': ['run_failed: ' + msg],
        'error': {'type': 'run_failed', 'message': msg},
        'summary': {'input_files': 0, 'placed': 0, 'archived': 0, 'skipped': 0, 'canonical': 0, 'related_material': 0,
                    'duplicates': 0, 'versions_archived': 0, 'conflict_retained': 0, 'needs_review': 0, 'groups': 0,
                    'conflicts': 0, 'tags': 0, 'directories': 0},
        'output_contract': contract,
        'library': [], 'manifest': [], 'metadata': [], 'directories': [], 'versions': [], 'tags': {}, 'topics': {},
        'operations': [], 'path_changes': [], 'sources': [], 'skipped': [],
        'failures': [{'id': 'CASE', 'original_path': None, 'stage': 'input', 'reason': msg[:200]}],
        'conflicts': [], 'uncertainty': [{'id': 'CASE', 'issue': 'run_failed', 'detail': msg[:200]}],
        'inventory': [], 'index': {'terms': {}, 'by_tag': {}, 'by_directory': {}, 'by_kind': {}, 'by_topic': {}, 'term_count': 0},
        'duplicates': [], 'file_types': {},
        'recovery_log': [{'event': 'run_failed', 'reason': msg[:200], 'recommended_action': 'fix_input_and_rerun', 'needs_review': True}],
        'recovery': {'strategy': 'not_started', 'managed_library': None,
                     'notes': ['apply did not complete; no files were organized or modified']},
        'notes': ['apply did not complete; this result is an honest failure record'],
        'limits': ['failed run: no organized library was produced'],
    }
    try:
        result = adapt_contract(result, contract)
    except Exception:
        pass
    return result


def _write_failure_result(result_path, payload):
    if not result_path:
        return
    try:
        write_json(Path(result_path), payload)
    except OSError:
        pass


def cmd_run(args):
    case_path = Path(args.case)
    try:
        if not case_path.is_file():
            raise LCError('case file not found: ' + case_path.name + ' (pass --case <path> or provide /input/case.json)')
        result = apply_case(case_path, args.outdir, rules_path=args.rules, sidecar_dir=args.sidecars, result_path=args.result)
        check = verify_output(case_path, args.outdir, rules_path=args.rules, sidecar_dir=args.sidecars)
        if args.report:
            write_json(Path(args.report), check)
        _print({
            'case_id': result['case_id'], 'status': result['status'], 'outdir': args.outdir,
            'result_path': args.result, 'report_path': args.report,
            'summary': result['summary'], 'verification': check.get('summary'),
            'verify_ok': check.get('ok'),
            'artifact_files': ['result.json', 'manifest.json', 'operations.jsonl', 'rollback.json', 'rules.snapshot.json', 'index.json', 'inventory.json', 'versions.json', 'recovery_log.json'],
            'next_step': 'read result.json for library, versions, evidence, inventory, index, topics, recovery_log, task_context and operations',
        })
        return 0 if check.get('ok') else 1
    except (LCError, OSError) as exc:
        err = _safe_error(exc)
        _write_failure_result(args.result, _failure_payload(case_path, err))
        if args.report:
            try:
                write_json(Path(args.report), {'ok': False, 'checks': [], 'errors': ['run_failed: ' + err], 'summary': {}})
            except OSError:
                pass
        sys.stderr.write('error: ' + err + '\n')
        return 2


def cmd_inspect(args):
    plan = plan_case(args.case, rules_path=args.rules, sidecar_dir=args.sidecars)
    res = plan['result']
    files = []
    for p in res['library']:
        meta = p['metadata']
        files.append({
            'id': p['id'], 'original_path': p['original_path'], 'kind': p['kind'],
            'status': p['status'], 'planned_path': p['final_path'], 'tags': p['tags'],
            'title': meta.get('title'), 'year': meta.get('year'),
            'authors': meta.get('authors'), 'doi': meta.get('doi'),
            'warnings': p['warnings'], 'skip_reason': p['skip_reason'],
        })
    contract = plan['prep'].get('contract')
    _print({
        'case_id': res['case_id'], 'status': res['status'], 'summary': res['summary'],
        'rules': res['input']['rules'], 'files': files,
        'questions_detected': len(plan['prep'].get('queries') or []),
        'contract_fields': contract_keys(contract) if contract is not None else [],
        'next_step': 'python3 -B scripts/library_classify.py run (or apply <case.json> <new-outdir> --result <result.json>)',
    })
    return 0


def cmd_plan(args):
    plan = plan_case(args.case, rules_path=args.rules, sidecar_dir=args.sidecars)
    res = plan['result']
    if args.out:
        out = Path(args.out)
        write_json(out / 'plan-preview.json', res)
    _print({'case_id': res['case_id'], 'status': res['status'], 'summary': res['summary'], 'conflicts': res['conflicts'], 'skipped': res['skipped'], 'groups': len(res['versions'])})
    return 0


def cmd_apply(args):
    try:
        res = apply_case(args.case, args.outdir, rules_path=args.rules, sidecar_dir=args.sidecars, result_path=args.result)
    except (LCError, OSError) as exc:
        err = _safe_error(exc)
        _write_failure_result(args.result, _failure_payload(args.case, err))
        raise LCError(err) from None
    _print({
        'case_id': res['case_id'], 'status': res['status'], 'outdir': args.outdir,
        'summary': res['summary'], 'verification': res.get('verification'),
        'result_path': args.result or str(Path(args.outdir) / 'result.json'),
        'verify_command': 'python3 -B scripts/library_classify.py verify <case.json> <outdir>',
    })
    return 0


def cmd_verify(args):
    rep = verify_output(args.case, args.outdir, rules_path=args.rules, sidecar_dir=args.sidecars)
    if args.report:
        write_json(Path(args.report), rep)
    _print(rep)
    return 0 if rep['ok'] else 1


def cmd_rollback(args):
    out = Path(args.outdir)
    if not (out / MARKER).is_file():
        raise LCError('not a managed output directory: missing marker ' + MARKER)
    rb_p = out / 'rollback.json'
    if not rb_p.is_file():
        raise LCError('missing rollback.json')
    rb = read_json(rb_p)
    if not isinstance(rb, list):
        raise LCError('rollback.json must be a list')
    lib = out / 'library'
    removed = []
    missing = []
    kept = []
    for entry in rb:
        if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
            continue
        rel = safe_relpath(entry['path'])
        if rel is None or rel != entry['path'].replace('\\', '/').strip():
            kept.append(str(entry.get('path'))[:200])
            continue
        p = lib / rel
        if not p.is_file():
            missing.append(rel)
            continue
        try:
            data = p.read_bytes()
        except OSError:
            kept.append(rel)
            continue
        if sha256_bytes(data) != entry.get('sha256'):
            kept.append(rel)
            continue
        p.unlink()
        removed.append(rel)
    if lib.is_dir():
        for d in sorted((x for x in lib.rglob('*') if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
        try:
            lib.rmdir()
        except OSError:
            pass
    record = {
        'rolled_back': True, 'removed': len(removed), 'missing': len(missing),
        'kept_modified': sorted(kept), 'inputs_untouched': True,
        'note': 'original inputs are never modified; only managed copies under library/ are removed',
    }
    write_json(out / 'rolled_back.json', record)
    _print(record)
    return 0


SKILL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASE = SKILL_ROOT / 'assets' / 'synthetic_case.json'


def cmd_demo(args):
    case_path = Path(args.case) if args.case else DEFAULT_CASE
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise LCError('demo case must contain a JSON object')
    out = Path(args.outdir)
    result = apply_case(case_path, out, rules_path=args.rules)
    check = verify_output(case_path, out, rules_path=args.rules)
    gold = case.get('gold') if isinstance(case.get('gold'), dict) else {}
    plan = plan_case(case_path, rules_path=args.rules)
    comp = evaluate_gold(plan['prep'], plan, gold) if gold else None
    report = {
        'synthetic': True, 'case_id': result['case_id'], 'status': result['status'],
        'summary': result['summary'], 'verification': check,
        'comparison_vs_naive_baseline': comp,
        'note': 'synthetic self-test data only; not official grading',
    }
    write_json(out / 'demo-report.json', report)
    _print(report)
    return 0 if check['ok'] else 1


def build_parser():
    p = argparse.ArgumentParser(prog='library_classify.py', description='Classify, name, deduplicate and organize a research material library deterministically.')
    sub = p.add_subparsers(dest='command', required=False)

    def common(sp):
        sp.add_argument('--rules', help='optional rules JSON file; overrides inline case rules')
        sp.add_argument('--sidecars', help='optional directory of pre-extracted text sidecars (<rel>.txt)')

    sp = sub.add_parser('run', help='one-command pipeline: apply then verify with sandbox defaults')
    sp.add_argument('--case', default=DEFAULT_CASE_PATH, help='case JSON path (default /input/case.json)')
    sp.add_argument('--outdir', default=DEFAULT_WORKDIR, help='managed output directory (default /app/work/library)')
    sp.add_argument('--result', default=DEFAULT_RESULT, help='result.json destination (default /app/output/result.json)')
    sp.add_argument('--report', default=DEFAULT_REPORT, help='verification report destination (default /app/work/verify-report.json)')
    common(sp)
    sp.set_defaults(func=cmd_run)
    sp = sub.add_parser('inspect', help='summarize case inputs and planned classification')
    sp.add_argument('case')
    common(sp)
    sp.set_defaults(func=cmd_inspect)
    sp = sub.add_parser('plan', help='dry-run plan with optional preview JSON')
    sp.add_argument('case')
    sp.add_argument('--out', help='directory where plan-preview.json is written')
    common(sp)
    sp.set_defaults(func=cmd_plan)
    sp = sub.add_parser('apply', help='organize a copy of the library and write result.json')
    sp.add_argument('case')
    sp.add_argument('outdir')
    sp.add_argument('--result', help='also copy result.json to this path')
    common(sp)
    sp.set_defaults(func=cmd_apply)
    sp = sub.add_parser('verify', help='recompute from case and audit an output directory')
    sp.add_argument('case')
    sp.add_argument('outdir')
    sp.add_argument('--report', help='write verification JSON report to this path')
    common(sp)
    sp.set_defaults(func=cmd_verify)
    sp = sub.add_parser('rollback', help='remove managed copies listed in rollback.json')
    sp.add_argument('outdir')
    sp.set_defaults(func=cmd_rollback)
    sp = sub.add_parser('demo', help='run bundled synthetic demo case end to end')
    sp.add_argument('outdir')
    sp.add_argument('--case', help='override synthetic case path')
    sp.add_argument('--rules')
    sp.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ['run']
    args = parser.parse_args(argv)
    try:
        return args.func(args) or 0
    except LCError as exc:
        sys.stderr.write('error: ' + str(exc) + '\n')
        return 2
    except OSError as exc:
        sys.stderr.write('error: ' + _safe_error(exc) + '\n')
        return 2
    except Exception as exc:
        sys.stderr.write('error: ' + type(exc).__name__ + ': ' + str(exc)[:300] + '\n')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
