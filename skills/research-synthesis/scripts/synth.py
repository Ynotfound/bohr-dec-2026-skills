#!/usr/bin/env python3
'''Command line entry for the research-synthesis skill (stdlib only, offline).'''
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        try:
            _stream.reconfigure(encoding='utf-8')
        except Exception:
            pass
import synth_core as core

USAGE = '''usage:
  synth.py                        zero-arg main command: run /input/case.json -> /app/output/result.json
  synth.py run [<case.json> <out.json>] [--case-id ID] [--allow-empty-question]
  synth.py verify [<result.json>] [--case <case.json>] [--allow-empty-question]
  synth.py baseline <case.json> <out.json>
  synth.py compare <case.json> <out.json>
  synth.py demo <outdir>
  synth.py inspect <case.json>
  synth.py ingest <input_dir_or_case.json> <out_case.json> [--case-id ID]
default paths can be overridden with env RS_CASE (default /input/case.json) and RS_OUT (default /app/output/result.json)'''
DEFAULT_CASE = '/input/case.json'
DEFAULT_OUT = '/app/output/result.json'


def _default_case():
    return os.environ.get('RS_CASE') or DEFAULT_CASE


def _default_out():
    return os.environ.get('RS_OUT') or DEFAULT_OUT


def _fail(msg, code=1):
    msg = ' '.join(str(msg).split())
    if len(msg) > 400:
        msg = msg[:400].rstrip() + ' ... [truncated]'
    print('error: ' + msg, file=sys.stderr)
    return code


def _fail(msg, code=1):
    print('error: ' + msg, file=sys.stderr)
    return code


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
    if len(pos) == 0:
        pos = [_default_case(), _default_out()]
    elif len(pos) == 1:
        pos = [pos[0], _default_out()]
    elif len(pos) != 2:
        return _fail('run needs at most <case.json> <out.json>; zero-arg defaults to ' + DEFAULT_CASE + ' -> ' + DEFAULT_OUT, 2)
    case = core.load_json(pos[0])
    ingest_meta = case.get('_ingest') if isinstance(case.get('_ingest'), dict) else None
    out_path = Path(pos[1])
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return _fail('cannot create output directory: ' + core.safe_error_text(e))
    try:
        result = core.run_case(case, allow_empty_question=allow_empty, case_id_override=cid, ingest_meta=ingest_meta)
    except core.SynthError:
        raise
    except Exception as e:
        result = core.emergency_result(case, e, case_id_override=cid)
        try:
            core.dump_json(pos[1], result)
        except Exception:
            pass
        print(f"case_id={result['case_id']} status={result['status']} fallback=True verify_ok=False error={result['error']['message'][:160]}")
        return 1
    core.dump_json(pos[1], result)
    v = result['verification']
    ob = result.get('output_budget') if isinstance(result.get('output_budget'), dict) else {}
    try:
        out_bytes = out_path.stat().st_size
    except OSError:
        out_bytes = 0
    print(f"case_id={result['case_id']} status={result['status']} sub_questions={len(result['decomposition']['sub_questions'])} "
          f"evidence={len(result['evidence_matrix']['evidence'])} conflicts={len(result['conflicts'])} gaps={len(result['gaps'])} "
          f"claims={len(result['synthesis']['claims'])} verify_ok={v.get('ok')} checks={v.get('checks')} "
          f"out_bytes={out_bytes} truncated={bool(ob.get('truncated'))}")
    return 0 if v.get('ok') else 1


def cmd_verify(args):
    pos, case_path, allow_empty = [], None, False
    i = 0
    while i < len(args):
        if args[i] == '--case' and i + 1 < len(args):
            case_path = args[i + 1]; i += 2; continue
        if args[i] == '--allow-empty-question':
            allow_empty = True; i += 1; continue
        if args[i].startswith('--'):
            return _fail('unknown option: ' + args[i], 2)
        pos.append(args[i]); i += 1
    if len(pos) == 0:
        pos = [_default_out()]
    if len(pos) != 1:
        return _fail('verify takes at most one <result.json>; zero-arg defaults to ' + DEFAULT_OUT + ' --case ' + DEFAULT_CASE, 2)
    if not case_path:
        case_path = _default_case()
    v = core.verify_file(pos[0], case_path, allow_empty_question=allow_empty)
    print(f"verify_ok={v['ok']} checks={v.get('checks')} passed_checks={v.get('passed_checks')} error_count={v.get('error_count')}")
    for e in v.get('errors', []):
        print(' - ' + e)
    return 0 if v['ok'] else 1


def cmd_baseline(args):
    if len(args) != 2:
        return _fail('baseline needs <case.json> <out.json>', 2)
    naive = core.naive_case(core.load_json(args[0]))
    core.dump_json(args[1], naive)
    print(f"baseline case_id={naive['case_id']} evidence={len(naive['evidence'])} sub_questions={len(naive['sub_questions'])} method={naive['method']}")
    return 0


def cmd_compare(args):
    if len(args) != 2:
        return _fail('compare needs <case.json> <out.json>', 2)
    comp = core.compare_methods(core.load_json(args[0]))
    comp.pop('full_result', None)
    comp.pop('naive_result', None)
    core.dump_json(args[1], comp)
    f, n = comp['full'], comp['naive']
    print(f"facets full={f['facets_covered']}/6 naive={n['facets_covered']}/6; "
          f"verified_spans full={f['verified_evidence_spans']}/{f['evidence_rows']} naive={n['verified_evidence_spans']}/{n['evidence_rows']}; "
          f"conflicts_honest full={f['conflicts_reported_with_both_sides']} naive={n['conflicts_reported_with_both_sides']}; "
          f"gaps_with_counts full={f['gaps_with_counts']} naive={n['gaps_with_counts']}")
    return 0


def cmd_inspect(args):
    if len(args) != 1:
        return _fail('inspect needs <case.json>', 2)
    print(core.inspect_case(core.load_json(args[0])))
    return 0


def cmd_demo(args):
    if len(args) != 1:
        return _fail('demo needs <outdir>', 2)
    core.demo(args[0])
    return 0


def cmd_ingest(args):
    pos, cid = [], None
    i = 0
    while i < len(args):
        if args[i] == '--case-id' and i + 1 < len(args):
            cid = args[i + 1]; i += 2; continue
        if args[i].startswith('--'):
            return _fail('unknown option: ' + args[i], 2)
        pos.append(args[i]); i += 1
    if len(pos) != 2:
        return _fail('ingest needs <input_dir_or_case.json> <out_case.json>\n' + USAGE, 2)
    info = core.ingest_path(pos[0], pos[1])
    if cid:
        data = core.load_json(pos[1])
        data['case_id'] = cid
        core.dump_json(pos[1], data)
    print(f"ingest files={info.get('files_ingested', 0)} records_added={info.get('records_added', 0)} "
          f"pdf_placeholders={info.get('pdf_placeholders', 0)} skipped={len(info.get('skipped', []))} out={Path(pos[1]).name}")
    return 0


def main(argv):
    if len(argv) < 2:
        try:
            return cmd_run([])
        except core.SynthError as e:
            return _fail(str(e))
        except Exception as e:
            return _fail('unexpected error: ' + core.safe_error_text(e), 1)
    if argv[1] in ('-h', '--help', 'help'):
        print(USAGE)
        return 0
    cmd, rest = argv[1], argv[2:]
    table = {'run': cmd_run, 'verify': cmd_verify, 'baseline': cmd_baseline, 'compare': cmd_compare,
             'demo': cmd_demo, 'inspect': cmd_inspect, 'ingest': cmd_ingest}
    if cmd not in table:
        return _fail('unknown command: ' + cmd + '; valid commands: ' + ', '.join(sorted(table)), 2)
    try:
        return table[cmd](rest)
    except core.SynthError as e:
        return _fail(str(e))
    except KeyboardInterrupt:
        return _fail('interrupted', 130)
    except Exception as e:
        return _fail('unexpected error: ' + core.safe_error_text(e), 1)


if __name__ == '__main__':
    sys.exit(main(sys.argv))
