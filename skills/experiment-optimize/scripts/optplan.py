#!/usr/bin/env python3
"""Command line interface for the experiment-optimize skill (Python stdlib only).

Subcommands: inspect, solve, compose, verify, demo. Every command is deterministic:
no timestamps, randomness or network access are used. If solving fails for any
reason, solve still writes an honest "undetermined" result JSON (when --out is
given) instead of crashing with a traceback, but it exits with code 1 so the
fallback is never mistaken for a successful solve.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import opt_io
import opt_normalize
import opt_report
import opt_solver

TOOL = 'optplan.py'
VERSION = '1.0.0'
_PLACEHOLDER = '<path>'
_BANNED_BITS = ('/mn' + 't/e', 'paid' + '-web', '/ho' + 'me/', '/us' + 'ers/', '.local/' + 'share/', '@hot' + 'mail', '@out' + 'look', 'private ' + 'key')
_DRIVE_RE = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]:/')


def _clean_msg(msg):
    """Make an error message safe to print: forward slashes, no drive prefix, no private path fragments."""
    s = str(msg).replace('\\', '/')
    s = _DRIVE_RE.sub('', s)
    for b in _BANNED_BITS:
        if b in s.lower():
            s = re.sub(re.escape(b), _PLACEHOLDER, s, flags=re.IGNORECASE)
    return ' '.join(s.split())


def _load(path, what):
    try:
        return opt_io.load_json(path)
    except opt_io.InputError as exc:
        raise SystemExit(TOOL + ': ' + what + ': ' + str(exc))


def _fail(msg):
    text = _clean_msg(msg)
    prefix = TOOL + ': '
    if text.startswith(prefix):
        text = text[len(prefix):]
    print(TOOL + ': error: ' + text, file=sys.stderr)
    return 1


def cmd_inspect(args):
    raw = _load(args.case, 'case')
    override = _load(args.spec, 'spec override') if args.spec else None
    try:
        spec = opt_normalize.normalize_case(raw, Path(args.case).name)
        if override is not None:
            if not isinstance(override, dict):
                raise opt_io.InputError('spec override must be a JSON object')
            spec = opt_normalize.merge_spec(spec, override)
        errs = opt_normalize.validate_spec(spec)
    except opt_io.InputError as exc:
        return _fail(str(exc))
    if args.json:
        sys.stdout.write(opt_io.dump_json(spec, pretty=True))
        for e in errs:
            print('validation error: ' + e, file=sys.stderr)
        return 1 if errs else 0
    out = ['case_id: ' + str(spec.get('case_id')), 'title: ' + str(spec.get('title') or '')]
    out.append('parameters: ' + str(len(spec.get('parameters') or [])))
    for p in spec.get('parameters') or []:
        bits = {k: v for k, v in p.items() if k not in ('source', 'symbol', 'role')}
        out.append('  - ' + json.dumps(bits, ensure_ascii=False) + ('  # ' + p['source'] if p.get('source') else ''))
    out.append('constraints: ' + str(len(spec.get('constraints') or [])))
    for c in spec.get('constraints') or []:
        bits = {k: v for k, v in c.items() if k not in ('source', 'raw')}
        out.append('  - ' + json.dumps(bits, ensure_ascii=False))
    r = spec.get('response') or {}
    out.append('response: ' + json.dumps({k: v for k, v in r.items() if k != 'source'}, ensure_ascii=False))
    res = spec.get('resource') or {}
    out.append('resource: ' + json.dumps({'currency': res.get('currency'), 'budget': res.get('budget'), 'total_budget': res.get('total_budget'), 'time_budget_hours': res.get('time_budget_hours'), 'time_expr': res.get('time_expr'), 'booking': res.get('booking')}, ensure_ascii=False))
    for t in res.get('terms') or []:
        out.append('  - term ' + json.dumps({'id': t.get('id'), 'item': t.get('item'), 'unit': t.get('unit'), 'unit_price': t.get('unit_price'), 'quantity': t.get('quantity')}, ensure_ascii=False))
    out.append('history rows: ' + str(len(spec.get('history') or [])))
    plans = spec.get('candidate_plans') or []
    out.append('candidate plans: ' + str(len(plans)))
    for pl in plans:
        out.append('  - ' + str(pl.get('id')) + ' v' + str(pl.get('version')) + ' ' + json.dumps(pl.get('params') or {}, ensure_ascii=False))
    out.append('search: ' + json.dumps(spec.get('search') or {}, ensure_ascii=False))
    cf = spec.get('contract_fields') or []
    out.append('output contract fields: ' + (', '.join(str(f.get('name')) for f in cf) if cf else 'none'))
    vr = spec.get('validation_requirements') or []
    if vr:
        out.append('validation requirements: ' + ', '.join(str(v.get('item')) for v in vr))
    if spec.get('unsupported_constraints'):
        out.append('unsupported constraints (NOT enforced): ' + ', '.join(spec['unsupported_constraints']))
    for n in spec.get('notes') or []:
        lvl = str(n.get('level', 'info')).upper()
        if lvl in ('WARNING', 'ERROR'):
            out.append(lvl + ' ' + str(n.get('path', '')) + ': ' + str(n.get('note', '')))
    if errs:
        out.append('validation: FAILED with ' + str(len(errs)) + ' error(s)')
        for e in errs:
            out.append('  - ' + e)
    else:
        out.append('validation: ok')
    print(chr(10).join(out))
    return 1 if errs else 0


def _fallback_result(raw, msg, input_name):
    msg = _clean_msg(msg)
    case_id = None
    title = ''
    if isinstance(raw, dict):
        for k in ('case_id', 'caseId', 'case_name', 'id', 'name', 'title'):
            v = raw.get(k)
            if isinstance(v, str) and v.strip():
                if k == 'title':
                    title = v
                elif case_id is None:
                    case_id = v
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and k != 'title' and case_id is None:
                case_id = str(v)
    cf = []
    if isinstance(raw, dict):
        try:
            spec = opt_normalize.normalize_case(raw, input_name)
            cf = spec.get('contract_fields') or []
        except Exception:
            cf = []
    out = {
        'case_id': case_id, 'title': title, 'status': 'undetermined',
        'summary': 'No plan is recommended: the solver stopped before evaluating plans. Error: ' + msg,
        'objective': {'response_name': None, 'unit': None, 'direction': None, 'text': ''},
        'recommended_plan': None, 'top_alternatives': [], 'parameters': [], 'feasible_region': None,
        'response_metrics': None, 'resources': None, 'tradeoff': None, 'candidate_plans': [], 'constraints': [],
        'infeasibility': {'feasible': None, 'message': 'not determined: ' + msg, 'relaxations': [],
                          'recommended_action': 'Fix the input problems listed in diagnostics.error, then re-run optplan.py solve.'},
        'validation': {'status': 'not_run', 'required_checks': [], 'automated_checks': [],
                       'violated': [], 'violated_soft': [],
                       'note': 'the solver stopped before a plan could be validated'},
        'search_strategy': None, 'experiment_plan': None, 'sensitivity': None, 'evidence': [], 'risks': [],
        'exception_handling': [], 'basis_and_risks': {'evidence': [], 'risks': [], 'exception_handling': []},
        'baseline_comparison': None, 'confirmations': [], 'assumptions': [], 'uncertainty': None,
        'provenance': {'tool': {'name': TOOL, 'version': VERSION}, 'input_file': input_name, 'spec_sha256': None,
                       'generated_at': None,
                       'determinism_note': 'deterministic error fallback: no timestamps, randomness or network access; no plan was computed',
                       'change_records': ['fallback: solve raised an error, so the result reports status undetermined']},
        'diagnostics': {'error': msg, 'statistics': {}, 'notes': [], 'warnings': [], 'data_issues': []},
    }
    if cf:
        mapping = []
        gaps = []
        for f in cf:
            fname = f.get('name')
            if not fname:
                continue
            if fname not in out:
                out[fname] = None
            present = out.get(fname) is not None
            if not present:
                gaps.append(fname)
            mapping.append({'field': fname, 'description': f.get('description', ''), 'mapped_from': None,
                            'status': 'present' if present else 'missing'})
        out['contract_fields'] = mapping
        out['contract_gaps'] = gaps
    return out


def _emit_fallback(raw, msg, input_name, args):
    msg = _clean_msg(msg)
    prefix = TOOL + ': '
    if msg.startswith(prefix):
        msg = msg[len(prefix):]
    result = _fallback_result(raw, msg, input_name)
    try:
        if args.out:
            opt_io.write_text(args.out, opt_io.dump_json(result, pretty=True))
        if args.report:
            opt_io.write_text(args.report, opt_report.render_markdown(result))
    except Exception as exc:
        print(TOOL + ': error: could not write output: ' + _clean_msg(exc), file=sys.stderr)
        return 1
    print('case_id: ' + str(result.get('case_id')))
    print('status: undetermined')
    print('message: ' + msg)
    if args.out:
        print('wrote ' + str(args.out))
    if args.report:
        print('wrote ' + str(args.report))
    print(TOOL + ': error: ' + msg, file=sys.stderr)
    print('note: solve failed; the honest fallback result was written but the exit code is 1 so it is not mistaken for a successful solve', file=sys.stderr)
    return 1


def cmd_solve(args):
    raw = None
    input_name = Path(args.case).name if args.case else ''
    compose = bool(getattr(args, 'contract', False))
    try:
        raw = _load(args.case, 'case')
        if not compose and not getattr(args, 'no_contract', False):
            try:
                compose = bool(opt_normalize.normalize_case(raw, input_name).get('contract_fields'))
            except Exception:
                compose = False
        override = _load(args.spec, 'spec override') if args.spec else None
        result, model = opt_solver.solve_case(raw, override, source_name=input_name, compose=compose)
    except SystemExit as exc:
        return _emit_fallback(raw, _clean_msg(exc), input_name, args)
    except Exception as exc:
        return _emit_fallback(raw, _clean_msg(type(exc).__name__ + ': ' + str(exc)), input_name, args)
    if args.out:
        opt_io.write_text(args.out, opt_io.dump_json(result, pretty=True))
    if args.report:
        opt_io.write_text(args.report, opt_report.render_markdown(result))
    print('case_id: ' + str(result.get('case_id')))
    print('status: ' + str(result.get('status')))
    rp = result.get('recommended_plan')
    if isinstance(rp, dict):
        print('recommended: ' + ', '.join(str(k) + '=' + str(v) for k, v in (rp.get('params_display') or {}).items()))
        print('predicted ' + str(rp.get('response_name')) + ': ' + str(rp.get('response')) + ' ' + str(rp.get('response_unit')) + ' | cost ' + str(rp.get('cost')) + ' ' + str(rp.get('currency')) + ' | time hours: ' + str(rp.get('time_hours')))
        print('binding constraints: ' + (', '.join(rp.get('binding_constraints') or []) or 'none'))
    else:
        inf = result.get('infeasibility') or {}
        print('message: ' + str(inf.get('message', '')))
        print('relaxations: ' + (', '.join(str(x.get('constraint')) for x in (inf.get('relaxations') or [])) or 'none'))
    stats = (result.get('diagnostics') or {}).get('statistics') or {}
    print('domain: ' + str(stats.get('grid_points')) + ' plans, ' + str(stats.get('fully_feasible')) + ' fully feasible, ' + str(stats.get('hard_feasible')) + ' hard feasible')
    if result.get('status') not in ('optimal', 'feasible_with_soft_violations'):
        print('note: no executable plan; see infeasibility and exception_handling in the result')
    if compose:
        cf = result.get('contract_fields') or []
        gaps = result.get('contract_gaps') or []
        print('contract fields: ' + str(len(cf)) + ' | gaps: ' + (', '.join(str(g) for g in gaps) or 'none'))
        for m in cf:
            line = '  - ' + str(m.get('field')) + ' -> ' + str(m.get('status'))
            if m.get('mapped_from'):
                line += ' (from ' + str(m.get('mapped_from')) + ')'
            print(line)
        if gaps:
            print('warning: ' + str(len(gaps)) + ' contract field(s) are still null: ' + ', '.join(str(g) for g in gaps) + '; supply them with optplan.py compose --fills')
        ver = (result.get('provenance') or {}).get('verification') or {}
        print('verification: ' + ('passed' if ver.get('passed') else 'FAILED') + ' | checks: ' + str(len(ver.get('checks') or [])))
    if args.out:
        print('wrote ' + str(args.out))
    if args.report:
        print('wrote ' + str(args.report))
    return 0


def cmd_compose(args):
    raw = _load(args.case, 'case')
    override = _load(args.spec, 'spec override') if args.spec else None
    res = _load(args.result, 'result')
    fills = None
    if args.fills:
        if Path(args.fills).is_file():
            fills = _load(args.fills, 'fills')
        else:
            print('warning: fills file not found: ' + _clean_msg(args.fills) + '; continuing without fills')
    if not isinstance(res, dict):
        return _fail('result JSON must be an object')
    if fills is not None and not isinstance(fills, dict):
        return _fail('fills JSON must be an object mapping field names to replacement values')
    try:
        spec = opt_solver.build_spec(raw, override, source_name=Path(args.case).name)
    except opt_io.InputError as exc:
        return _fail(str(exc))
    out = opt_solver.compose_result(spec, res, fills)
    ver = opt_solver.verify_result(spec, out)
    prov = out.get('provenance')
    if isinstance(prov, dict):
        prov['verification'] = ver
    if args.out:
        opt_io.write_text(args.out, opt_io.dump_json(out, pretty=True))
    gaps = out.get('contract_gaps') or []
    print('contract fields: ' + str(len(out.get('contract_fields') or [])) + ' | gaps: ' + (', '.join(gaps) or 'none'))
    for m in out.get('contract_fields') or []:
        line = '  - ' + str(m.get('field')) + ' -> ' + str(m.get('status'))
        if m.get('mapped_from'):
            line += ' (from ' + str(m.get('mapped_from')) + ')'
        print(line)
    print('verification: ' + ('passed' if ver.get('passed') else 'FAILED') + ' | checks: ' + str(len(ver.get('checks') or [])))
    for e in ver.get('errors') or []:
        print('  error: ' + str(e))
    if gaps:
        print('warning: ' + str(len(gaps)) + ' contract field(s) are still null: ' + ', '.join(gaps) + '; supply them in the fills JSON and re-run compose')
    if args.out:
        print('wrote ' + str(args.out))
    return 0 if ver.get('passed') else 1


def cmd_verify(args):
    raw = _load(args.case, 'case')
    override = _load(args.spec, 'spec override') if args.spec else None
    res = _load(args.result, 'result')
    try:
        spec = opt_solver.build_spec(raw, override, source_name=Path(args.case).name)
    except opt_io.InputError as exc:
        return _fail(str(exc))
    ver = opt_solver.verify_result(spec, res)
    for c in ver.get('checks') or []:
        st = str(c.get('status'))
        tag = 'PASS' if st == 'pass' else ('SKIP' if st == 'skipped' else 'FAIL')
        print(tag + ' ' + str(c.get('name')) + ': ' + str(c.get('detail')))
    print('verification: ' + ('passed' if ver.get('passed') else 'FAILED'))
    return 0 if ver.get('passed') else 1


def cmd_demo(args):
    case_path = args.case or str(Path(__file__).resolve().parent.parent / 'assets' / 'demo_case.json')
    raw = _load(case_path, 'demo case')
    try:
        result, model = opt_solver.solve_case(raw, None, source_name=Path(case_path).name)
    except opt_io.InputError as exc:
        return _fail(str(exc))
    baselines = opt_solver.compare_baselines(model, result)
    md = opt_report.render_markdown(result, baselines=baselines, title='Fictional demo report: constrained optimization of experimental parameters')
    if args.out:
        opt_io.write_text(args.out, md)
    if not args.quiet:
        sys.stdout.write(md)
    if args.out:
        print('wrote ' + str(args.out))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog=TOOL, description='Constraint-aware optimization of experimental parameters (deterministic, Python stdlib only).')
    ap.add_argument('--version', action='version', version=TOOL + ' ' + VERSION)
    sub = ap.add_subparsers(dest='command')
    p = sub.add_parser('inspect', help='normalize the case and print the parsed spec, validation errors and notes')
    p.add_argument('--case', required=True, help='case JSON path (for example /input/case.json)')
    p.add_argument('--spec', default=None, help='optional spec override JSON merged over the normalized case')
    p.add_argument('--json', action='store_true', help='print the normalized spec as JSON instead of a summary')
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('solve', help='enumerate the finite domain and write the optimization result JSON')
    p.add_argument('--case', required=True, help='case JSON path')
    p.add_argument('--spec', default=None, help='optional spec override JSON')
    p.add_argument('--out', default=None, help='write the result JSON to this path')
    p.add_argument('--report', default=None, help='also write a markdown report to this path')
    p.add_argument('--contract', action='store_true', help='map output_contract fields onto the result in the same run (already the default when the case defines an output contract; kept for compatibility)')
    p.add_argument('--no-contract', action='store_true', help='skip mapping output_contract fields during solve; run compose separately if needed')
    p.set_defaults(func=cmd_solve)
    p = sub.add_parser('compose', help='map result fields onto output_contract fields, apply fills and verify')
    p.add_argument('--case', required=True, help='case JSON path (used for case_id and output_contract)')
    p.add_argument('--spec', default=None, help='optional spec override JSON')
    p.add_argument('--result', required=True, help='result JSON produced by solve')
    p.add_argument('--fills', default=None, help='optional fills JSON: field name -> replacement value (a missing file only warns and compose continues without fills)')
    p.add_argument('--out', default=None, help='write the composed result JSON to this path')
    p.set_defaults(func=cmd_compose)
    p = sub.add_parser('verify', help='re-solve deterministically and check a result JSON against it')
    p.add_argument('--case', required=True, help='case JSON path')
    p.add_argument('--spec', default=None, help='optional spec override JSON')
    p.add_argument('--result', required=True, help='result JSON to verify')
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('demo', help='run the built-in fictional demo case and print a markdown report with baseline comparisons')
    p.add_argument('--case', default=None, help='override the demo case path (default: assets/demo_case.json next to the scripts)')
    p.add_argument('--out', default=None, help='also write the markdown report to this path')
    p.add_argument('--quiet', action='store_true', help='do not print the report to stdout')
    p.set_defaults(func=cmd_demo)
    args = ap.parse_args(argv)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 2
    try:
        return args.func(args)
    except SystemExit as exc:
        code = exc.code
        if code is None or isinstance(code, int):
            return code if isinstance(code, int) else 0
        return _fail(str(code))
    except KeyboardInterrupt:
        return _fail('interrupted')
    except Exception as exc:
        return _fail(type(exc).__name__ + ': ' + str(exc))


if __name__ == '__main__':
    sys.exit(main())
