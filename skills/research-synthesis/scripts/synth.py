#!/usr/bin/env python3
'''Command line entry for the research-synthesis skill (stdlib only).'''
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synth_core as core

DEFAULT_CASE = '/input/case.json'
DEFAULT_OUT = '/app/output/result.json'

USAGE = '''usage:
  synth.py run [<case.json> <out.json>] [--case-id ID] [--allow-empty-question]
  synth.py verify <result.json> --case <case.json>
  synth.py baseline <case.json> <out.json>
  synth.py compare <case.json> <out.json>
  synth.py demo <outdir>
  synth.py inspect <case.json>

run defaults: case=/input/case.json out=/app/output/result.json (override with RS_CASE / RS_OUT env vars)
run always writes an honest result (fallback skeleton on failure) and exits 0; verify exits 1 when checks fail.'''


def _console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def _fail(msg, code=1):
    print('error: ' + msg, file=sys.stderr)
    return code


def _default_case():
    return os.environ.get('RS_CASE') or DEFAULT_CASE


def _default_out():
    return os.environ.get('RS_OUT') or DEFAULT_OUT


def _summary(result, fallback=False):
    v = result.get('verification') or {}
    dec = result.get('decomposition') or {}
    em = result.get('evidence_matrix') or {}
    syn = result.get('synthesis') or {}
    line = (f"case_id={result.get('case_id')} status={result.get('status')} "
            f"sub_questions={len(dec.get('sub_questions') or [])} evidence={len(em.get('evidence') or [])} "
            f"conflicts={len(result.get('conflicts') or [])} gaps={len(result.get('gaps') or [])} "
            f"claims={len(syn.get('claims') or [])} verify_ok={v.get('ok')} checks={v.get('checks')}")
    return line + (' fallback=True' if fallback else '')


def _emergency(case_path, exc, cid):
    err = {'type': type(exc).__name__, 'message': core.safe_error_text(exc)}
    return {'case_id': cid or Path(str(case_path)).stem or 'unknown', 'status': 'insufficient',
            'research_question': {'text': '', 'title': '', 'slots': {}}, 'output_contract': {},
            'error': err, 'verification': {'ok': False, 'errors': ['run failed: ' + err['message']], 'checks': 0}}


def cmd_run(args):
    pos, cid, allow_empty = [], None, False
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--case-id' and i + 1 < len(args):
            cid = args[i + 1]; i += 2; continue
        if a == '--allow-empty-question':
            allow_empty = True; i += 1; continue
        if a.startswith('--'):
            return _fail('unknown option: ' + a, 2)
        pos.append(a); i += 1
    if len(pos) > 2:
        return _fail('run accepts at most <case.json> <out.json>\n' + USAGE, 2)
    case_path = pos[0] if len(pos) >= 1 else _default_case()
    out_path = pos[1] if len(pos) >= 2 else _default_out()
    fallback = False
    try:
        case = core.load_json(case_path)
        result = core.run_case(case, label=Path(case_path).name, case_id_override=cid, allow_empty_question=allow_empty)
    except Exception as e:
        fallback = True
        print('error: ' + core.safe_error_text(e), file=sys.stderr)
        try:
            result = core.fallback_result(case_path, e, case_id_override=cid, label=Path(case_path).name)
        except Exception:
            result = _emergency(case_path, e, cid)
    try:
        core.dump_json(result, out_path)
    except Exception as e:
        return _fail('cannot write result file: ' + core.safe_error_text(e), 1)
    print(_summary(result, fallback))
    if fallback:
        print('honest fallback result written; no evidence or conclusion fabricated', file=sys.stderr)
    return 0


def cmd_verify(args):
    pos, case_path = [], None
    i = 0
    while i < len(args):
        if args[i] == '--case' and i + 1 < len(args):
            case_path = args[i + 1]; i += 2; continue
        if args[i].startswith('--'):
            return _fail('unknown option: ' + args[i], 2)
        pos.append(args[i]); i += 1
    if len(pos) != 1 or not case_path:
        return _fail('verify needs <result.json> --case <case.json>\n' + USAGE, 2)
    v = core.verify_file(pos[0], case_path)
    print(f"verify_ok={v['ok']} checks={v.get('checks')} verified_spans={v.get('verified_spans')} "
          f"evidence_rows={v.get('evidence_rows')} claims={v.get('claims')} conflicts={v.get('conflicts')}")
    for e in v.get('errors', []):
        print(' - ' + e)
    return 0 if v['ok'] else 1


def cmd_baseline(args):
    if len(args) != 2:
        return _fail('baseline needs <case.json> <out.json>', 2)
    naive = core.naive_case(core.load_json(args[0]))
    core.dump_json(naive, args[1])
    print(f"baseline case_id={naive['case_id']} evidence={len(naive['evidence'])} status={naive['status']}")
    return 0


def cmd_compare(args):
    if len(args) != 2:
        return _fail('compare needs <case.json> <out.json>', 2)
    comp = core.compare_methods(core.load_json(args[0]))
    core.dump_json(comp, args[1])
    f, n = comp['full'], comp['naive']
    print(f"facets full={f['facets_covered']}/6 naive={n['facets_covered']}/6; "
          f"verified_spans full={f['verified_evidence_spans']}/{f['evidence_rows']} naive={n['verified_evidence_spans']}/{n['evidence_rows']}; "
          f"conflicts_honest full={f['conflicts_reported_with_both_sides']} naive={n['conflicts_reported_with_both_sides']}; "
          f"gaps_with_counts full={f['gaps_with_counts']} naive={n['gaps_with_counts']}")
    return 0


def cmd_inspect(args):
    if len(args) != 1:
        return _fail('inspect needs <case.json>', 2)
    nc = core.normalize_case(core.load_json(args[0]), Path(args[0]).name)
    c = nc['contract']
    ckeys = list(c.keys()) if isinstance(c, dict) else (['<list>'] if isinstance(c, list) else [])
    dups = nc.get('duplicates') or []
    print(f"case_id={nc['case_id']} question_chars={len(nc['question'])} usable_sources={len(nc['sources'])} "
          f"failed_sources={len(nc['failed_sources'])} duplicate_records={len(dups)} segments={sum(len(s['segments']) for s in nc['sources'])}")
    print(f"time_range={nc['time_range']} include_rules={len(nc['rules']['include'])} exclude_rules={len(nc['rules']['exclude'])} "
          f"contract_keys={ckeys}")
    for s in nc['sources']:
        print(f"  {s['source_id']} orig={s['orig_id']} year={s['year']} design={s['design']} segments={len(s['segments'])}")
    for d in dups:
        print(f"  {d['source_id']} DUPLICATE of {d['duplicate_of']} matched_on={d['matched_on']} orig={d.get('orig_id')}")
    for f in nc['failed_sources']:
        print(f"  {f['source_id']} FAILED orig={f.get('orig_id')} reason={f['reason']}")
    return 0


def cmd_demo(args):
    if len(args) != 1:
        return _fail('demo needs <outdir>', 2)
    info = core.demo(args[0])
    print(f"demo outdir={info['outdir']} status={info['status']} sub_questions={info['sub_questions']} evidence={info['evidence']} "
          f"excluded_sources={info['excluded_sources']} conflicts={info['conflicts']} gaps={info['gaps']} claims={info['claims']} "
          f"verify_ok={info['verify_ok']} checks={info['verify_checks']}")
    f, n = info['full'], info['naive']
    print('naive baseline: sub_questions=%d evidence=%d verified_spans=%d conflicts_reported=%d gaps_with_counts=%d facets=%d/6' % (
        n['sub_questions'], n['evidence_rows'], n['verified_evidence_spans'], n['conflicts_reported_with_both_sides'],
        n['gaps_with_counts'], n['facets_covered']))
    print('full method:    sub_questions=%d evidence=%d verified_spans=%d conflicts_reported=%d gaps_with_counts=%d facets=%d/6' % (
        f['sub_questions'], f['evidence_rows'], f['verified_evidence_spans'], f['conflicts_reported_with_both_sides'],
        f['gaps_with_counts'], f['facets_covered']))
    return 0


def main(argv):
    _console()
    if len(argv) < 2 or argv[1] in ('-h', '--help', 'help'):
        print(USAGE)
        return 0 if len(argv) >= 2 else 2
    cmd, rest = argv[1], argv[2:]
    table = {'run': cmd_run, 'verify': cmd_verify, 'baseline': cmd_baseline, 'compare': cmd_compare,
             'demo': cmd_demo, 'inspect': cmd_inspect}
    if cmd not in table:
        return _fail('unknown command: ' + cmd + '\n' + USAGE, 2)
    try:
        return table[cmd](rest)
    except core.SynthError as e:
        return _fail(core.safe_error_text(e))
    except KeyboardInterrupt:
        return _fail('interrupted', 130)
    except Exception as e:
        return _fail('unexpected failure: ' + core.safe_error_text(e))


if __name__ == '__main__':
    sys.exit(main(sys.argv))
