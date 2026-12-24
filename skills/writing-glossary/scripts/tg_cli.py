"""Command line entry for writing-glossary.

Subcommands: build, run, audit, verify, baseline, demo, inspect.
Exit codes: 0 ok; 1 verification failed or partial fallback; 2 bad input or usage error.
"""
import argparse
import hashlib
import json
import re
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


def _write_side(d, result):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    for k, fn in SIDE:
        U.write_json(d / fn, result.get(k, []))
    U.write_text(d / 'summary.md', result.get('summary_md', ''))
    U.write_json(d / 'result.json', result)


def _fallback_result(case_path, err, task_path=None):
    cp = Path(case_path)
    raw = {}
    try:
        loaded = U.read_json(cp, 'case')
        if isinstance(loaded, dict):
            raw = loaded
    except Exception:
        raw = {}
    case_id = str(U.first(raw, ['case_id', 'caseId', 'case-id', 'caseID', 'case_key', 'caseKey', 'case_name'])
                  or cp.stem or 'case')
    domain = str(U.lookup(raw, ['domain', 'field', 'discipline', 'area', 'subject', '领域']) or '未声明领域').strip() or '未声明领域'
    subfield = str(U.lookup(raw, ['subfield', 'sub_field', 'subDirection', 'sub_direction', 'direction', 'focus',
                                  '子方向', '细分领域', '方向']) or '').strip()
    msg = U.safe_msg(err)
    run_log = {'skill': U.SKILL_NAME, 'version': U.SKILL_VERSION, 'case_id': case_id, 'mode': 'build',
               'mode_source': 'fallback', 'deterministic': True, 'offline': True, 'third_party': False, 'python': '3.10+',
               'inputs': {'case_file': cp.name, 'task_file': bool(task_path and Path(task_path).is_file()), 'brief': '',
                          'existing_library': '', 'provenance': '', 'existing_evidence': '', 'change_requests': '',
                          'sources_raw': 0, 'sources_merged': 0},
               'steps': [{'step': 1, 'action': 'read_inputs', 'detail': 'fallback: inputs could not be fully processed'},
                         {'step': 2, 'action': 'extract_glosses', 'detail': 'fallback: 0 bilingual gloss pairs extracted'},
                         {'step': 3, 'action': 'cluster_terms', 'detail': 'fallback: 0 concepts clustered; 0 seed conflicts'},
                         {'step': 4, 'action': 'audit_existing', 'detail': 'fallback: 0 old rows audited; 0 audit issues'},
                         {'step': 5, 'action': 'decide_inclusion', 'detail': 'fallback: 0 terms collected; 0 pending'},
                         {'step': 6, 'action': 'maintain_requests', 'detail': 'fallback: 0 change requests processed'},
                         {'step': 7, 'action': 'verify_and_write', 'detail': 'fallback: verification skipped; honest empty lists written'}],
               'counts': {'terms': 0, 'pending': 0, 'sources': 0, 'evidence': 0, 'changes': 0, 'audit_issues': 0,
                          'gloss_pairs': 0, 'target_count': None, 'target_met': False},
               'tools_used': ['scripts/tg_cli.py fallback'],
               'unfinished': ['pipeline stopped before completion: ' + msg]}
    baseline = {'naive': {'collected': 0, 'grounded': 0, 'old_ids_retained': 0, 'sources_counted': 0, 'pending': 0,
                          'verifiable_quotes_with_locator': 0, 'sentences_found': 0, 'pending_items_wrongly_collected': 0},
                'skill': {'collected': 0, 'grounded': 0, 'old_ids_retained': 0, 'sources_counted': 0, 'pending': 0,
                          'verifiable_quotes_with_locator': 0, 'pending_items_wrongly_collected': 0, 'changes_recorded': 0},
                'old_rows_total': 0, 'pending_total': 0,
                'note': 'fallback run: no input was processed and no metric is claimed'}
    uncertainty = {'unfinished': ['pipeline stopped before completion: ' + msg], 'human_review': [],
                   'diagnostics': ['internal error; fallback result written: ' + msg],
                   'notes': ['fallback result: no term, quote, source or evidence is fabricated',
                             'fix the internal error and rerun to obtain real outputs'],
                   'suspended_requests': [],
                   'scope': {'domain': domain, 'subfield': subfield, 'concepts_declared': 0}, 'target_count': None}
    summary_md = ('# 术语库结果摘要 · ' + case_id + '\n\n'
                  '## 术语表\n\n（本次运行未完成，未生成术语）\n\n'
                  '## 待补证表\n\n（无）\n\n## 来源卡\n\n（无）\n\n## 变更记录\n\n（无）\n\n'
                  '## 不确定性与未完成项\n\n- pipeline stopped before completion: ' + msg + '\n')
    ours = {'skill': {'name': U.SKILL_NAME, 'version': U.SKILL_VERSION, 'language': 'zh-en'}, 'case_id': case_id,
            'mode': 'build', 'status': 'partial', 'domain': domain,
            'scope': {'domain': domain, 'subfield': subfield, 'target_count': None, 'concepts': []},
            'terms': [], 'pending': [], 'sources': [], 'evidence': [], 'changes': [], 'audit_issues': [],
            'library_info': {'present': False, 'library_file': '', 'provenance_file': '', 'version': '', 'source': '',
                             'usage': '', 'description': '', 'rows_total': 0, 'rows_digest': '', 'original_rows': [],
                             'row_provenance_records': 0, 'kept_existing_terms': 0, 'pending_from_existing': 0,
                             'merged_existing_ids': [], 'new_terms': 0, 'request_terms': 0, 'pending_new': 0,
                             'usage_note': 'fallback run: no existing library was processed'},
            'run_log': run_log, 'summary_md': summary_md, 'baseline': baseline, 'uncertainty': uncertainty,
            'verification': {'ok': False, 'checks_run': 0, 'passed': 0, 'failed': 0,
                             'errors': ['not run: pipeline stopped before verification'],
                             'skipped': True}}
    result = dict(raw)
    preserved = {}
    for k, v in ours.items():
        if k == 'case_id' or k not in result:
            result[k] = v
        elif result[k] != v:
            preserved[k] = result[k]
            result[k] = v
    if preserved:
        result['contract_preserved'] = preserved
    return result


def _fallback_cmd(args, err):
    res = _fallback_result(args.case, err, getattr(args, 'task', None))
    wrote = False
    if getattr(args, 'out', None):
        try:
            _write_side(args.out, res)
            wrote = True
        except Exception:
            wrote = False
    payload = {'ok': False, 'status': 'partial', 'case_id': res['case_id'],
               'out_dir': str(args.out) if getattr(args, 'out', None) else '',
               'counts': res['run_log']['counts'],
               'error': {'type': type(err).__name__, 'message': U.safe_msg(err)},
               'verification': {'ok': False, 'checks_run': 0, 'passed': 0, 'failed': 0,
                                'skipped': 'pipeline error before verification'}}
    if wrote:
        payload['result_sha256'] = _sha256_file(Path(args.out) / 'result.json')
        payload['files'] = [fn for _, fn in SIDE] + ['summary.md', 'result.json']
    else:
        payload['result'] = res
    _print_json(payload)
    return 1


def _case_label(case_path, idx):
    p = Path(case_path)
    name = p.parent.name if p.parent.name else ''
    if not name or name.lower() in ('input', 'inputs', 'cases', 'case', 'environment', 'app', 'tmp', 'temp'):
        name = p.stem
    label = re.sub(r'[^A-Za-z0-9._-]+', '-', name).strip('-') or ('case%d' % idx)
    return label[:40]


def _run_extra(cp, task_path, out_root, idx, extras):
    base = _case_label(cp, idx)
    label, n = base, 2
    used = {x['label'] for x in extras}
    while label in used:
        label = '%s-%d' % (base, n)
        n += 1
    sub = Path(out_root) / 'cases' / label
    entry = {'case_file': cp.name, 'label': label, 'out_subdir': 'cases/' + label}
    try:
        o = build(cp, task_path, sub)
        rep = o['verification']
        entry.update({'ok': bool(rep['ok']), 'case_id': o['result'].get('case_id'), 'counts': o['run_log']['counts'],
                      'verification': {'ok': rep['ok'], 'checks_run': rep['checks_run'], 'passed': rep['passed'],
                                       'failed': rep['failed']},
                      'result_sha256': _sha256_file(sub / 'result.json')})
    except U.GlossaryError as e:
        entry.update({'ok': False, 'case_id': '', 'error': {'type': e.code, 'message': e.message}})
    except Exception as e:
        res = _fallback_result(cp, e, task_path)
        try:
            _write_side(sub, res)
        except Exception:
            pass
        entry.update({'ok': False, 'case_id': res['case_id'],
                      'error': {'type': type(e).__name__, 'message': U.safe_msg(e)}})
    return entry


def cmd_build(args):
    prime, others = U.resolve_case(args.case)
    if getattr(args, '_others', None):
        others = list(args._others) + [x for x in others if x not in args._others]
    try:
        out = build(prime, args.task, args.out)
    except U.GlossaryError:
        raise
    except Exception as e:
        fb_args = argparse.Namespace(case=str(prime), task=args.task, out=args.out)
        return _fallback_cmd(fb_args, e)
    rep = out['verification']
    overall = bool(rep['ok'])
    payload = {'ok': overall, 'case_id': out['result'].get('case_id'), 'case_file': prime.name,
               'out_dir': str(args.out) if args.out else '', 'counts': out['run_log']['counts'],
               'verification': {'ok': rep['ok'], 'checks_run': rep['checks_run'], 'passed': rep['passed'], 'failed': rep['failed']}}
    if args.out:
        payload['result_sha256'] = _sha256_file(Path(args.out) / 'result.json')
        payload['files'] = [fn for _, fn in SIDE] + ['summary.md', 'result.json']
        if others:
            extras = []
            for i, cp in enumerate(others):
                extras.append(_run_extra(cp, args.task, args.out, i + 1, extras))
            payload['extra_cases'] = extras
            overall = bool(overall and all(x.get('ok') for x in extras))
            payload['ok'] = overall
            payload['all_ok'] = overall
    else:
        payload['result'] = out['result']
    _print_json(payload)
    return 0 if overall else 1


def cmd_run(args):
    prime, others = U.resolve_case(args.case)
    task = args.task
    if task is None:
        for cand in (Path('/input/task.md'), prime.parent / 'task.md'):
            if cand.is_file():
                task = str(cand)
                break
    out = args.out or '/app/output'
    ns = argparse.Namespace(case=str(prime), task=task, out=out, _others=others)
    return cmd_build(ns)


def cmd_audit(args):
    cp, _ = U.resolve_case(args.case)
    _print_json(E.inspect_case(cp))
    return 0


def cmd_verify(args):
    if not args.out:
        sys.stderr.write('error[usage]: verify requires --out <dir>\n')
        return 2
    try:
        cp, _ = U.resolve_case(args.case)
    except U.GlossaryError:
        if args.case is not None:
            raise
        cp = None
    rep = V.verify_output(args.out, cp)
    _print_json(rep)
    return 0 if rep['ok'] else 1


def cmd_baseline(args):
    cp, _ = U.resolve_case(args.case)
    out = build(cp, args.task, None)
    _print_json({'case_id': out['result'].get('case_id'), 'baseline': out['baseline']})
    return 0


def cmd_demo(args):
    out_dir = args.out
    if not out_dir:
        out_dir = tempfile.mkdtemp(prefix='tg-demo-')
    default_case = U.SKILL_DIR / 'assets' / 'synthetic_case.json'
    cp, _ = U.resolve_case(args.case or default_case)
    out = build(cp, args.task, out_dir)
    rep = V.verify_output(out_dir, cp)
    payload = {'ok': bool(rep['ok']), 'case_id': out['result'].get('case_id'), 'out_dir': out_dir,
               'counts': out['run_log']['counts'], 'baseline': out['baseline'],
               'verification': {'ok': rep['ok'], 'checks_run': rep['checks_run'], 'passed': rep['passed'],
                                'failed': rep['failed'], 'errors': rep['errors'][:10]},
               'terms': [{'id': t['id'], 'zh': t['zh'], 'en': t['en']} for t in out['terms']],
               'pending': [{'id': p['id'], 'zh': p['zh'], 'en': p['en'], 'reason': p['reason']} for p in out['pending']]}
    _print_json(payload)
    return 0 if rep['ok'] else 1


COMMANDS = {'build': cmd_build, 'run': cmd_run, 'audit': cmd_audit, 'inspect': cmd_audit, 'verify': cmd_verify,
            'baseline': cmd_baseline, 'demo': cmd_demo}


def main(argv=None):
    ap = argparse.ArgumentParser(prog='tg_cli.py',
                                 description='writing-glossary: offline deterministic bilingual term glossary builder and auditor')
    sub = ap.add_subparsers(dest='command')
    for name in sorted(COMMANDS):
        p = sub.add_parser(name)
        if name == 'run':
            p.add_argument('--case', default=None, help='path to a case JSON file or a directory containing input.json/case.json (default: auto-discover /input/case.json, then */input.json under /input, /app/input, /app/environment, environment, cases, inputs)')
            p.add_argument('--task', default=None, help='optional task markdown (default /input/task.md when present)')
            p.add_argument('--out', default=None, help='output directory (default /app/output)')
        else:
            p.add_argument('--case', default=None, help='path to a case JSON file or a directory containing input.json/case.json (default: auto-discover like run; demo falls back to the bundled assets/synthetic_case.json)')
            p.add_argument('--task', default=None, help='optional task markdown, context only')
            p.add_argument('--out', default=None, help='output directory for artifacts')
    argv2 = list(sys.argv[1:] if argv is None else argv)
    if not any(a in COMMANDS or a in ('-h', '--help') for a in argv2) and any(a.startswith(('--case', '--out')) for a in argv2):
        argv2 = ['build'] + argv2
    args = ap.parse_args(argv2)
    if not args.command:
        ap.print_help(sys.stderr)
        return 2
    try:
        return COMMANDS[args.command](args)
    except U.GlossaryError as e:
        sys.stderr.write(U.err_text(e) + '\n')
        return 2
    except Exception as e:
        sys.stderr.write('error[unexpected]: %s\n' % U.safe_msg(e))
        return 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as _e:
        sys.stderr.write('error[unexpected]: %s\n' % U.safe_msg(_e))
        sys.exit(2)
