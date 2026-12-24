'''Command line for search-tracking: inspect, run, verify, replay, baseline, evaluate, demo.'''
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from track_io import read_json, require, serialize, write_json
from track_run import (
    build_rounds, collect_queries, contract_names, extract_case, normalize_record, replay_check, resolve_case_refs,
    run_case, verify_case, write_outputs,
)
from track_naive import evaluate, naive_run

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / 'assets'


def load_case(path):
    return resolve_case_refs(read_json(path), Path(path).resolve().parent)


def input_dir_listing(path):
    base = Path(path).resolve().parent
    names = []
    try:
        for p in sorted(base.iterdir()):
            if p.is_file() and not p.is_symlink() and p.suffix.lower() in (
                    '.json', '.jsonl', '.xml', '.html', '.htm', '.txt', '.md', '.yaml', '.yml'):
                names.append(p.name)
    except OSError:
        pass
    return names[:40]


def inspect_warnings(case, info):
    warns = []
    total = sum(r.get('records', 0) for r in info.get('rounds', []))
    if total == 0:
        warns.append('no_records_recognized: inspect top_level_keys/sample_field_names or pass --config overrides')
    sub = info.get('subscription', {}) or {}
    if not sub.get('topic') and not sub.get('include_terms'):
        warns.append('no_topic_or_terms_configured: relevance stays unscored')
    if info.get('rounds') and not any(r.get('declared_window') or r.get('windows') for r in info['rounds']):
        warns.append('windows_not_declared: windows are inferred from record timestamps')
    if info.get('snapshot') == 'absent':
        warns.append('no_previous_snapshot: bootstrap run, every in-window work is new')
    preprint_records = sum(cnt for r in info.get('rounds', []) for s, cnt in (r.get('source_counts') or {}).items()
                           if s in ('arxiv', 'biorxiv', 'medrxiv', 'chemrxiv', 'ssrn'))
    if preprint_records and not sub.get('notify_preprints'):
        warns.append('preprint_records_present_but_notify_preprints_disabled: pass --config with notify_preprints=true to deliver preprints')
    if info.get('rounds') and not info.get('queries_detected') and not sub.get('include_terms'):
        warns.append('no_queries_detected: add queries/topic in the case or config so relevance and query log are populated')
    return warns


def inspect_case(case):
    case_id, cfg, tz, snap_raw, case_obj = extract_case(case)
    rounds, mode = build_rounds(case_obj, cfg, tz)
    if snap_raw in (None, '', {}, []):
        snap_kind = 'absent'
    elif isinstance(snap_raw, dict) and 'works' in snap_raw:
        snap_kind = 'state'
    else:
        snap_kind = type(snap_raw).__name__
    info = {
        'case_id': case_id, 'mode': mode, 'top_level_keys': sorted(case_obj)[:40],
        'subscription': {'topic': cfg['topic'], 'include_terms': cfg['include_terms'][:12],
                         'exclude_terms': cfg['exclude_terms'][:12], 'sources': cfg['sources'],
                         'timezone': cfg['timezone'], 'schedule': cfg['schedule'], 'max_items': cfg['max_items'],
                         'require_topic_match': cfg['require_topic_match'], 'paused': cfg['paused'],
                         'notify_preprints': cfg['notify_preprints']},
        'snapshot': snap_kind,
        'queries_detected': len(collect_queries(case_obj, rounds, cfg)),
        'reference_input_keys': [k for k in sorted(case_obj)
                                 if ('reference' in str(k).lower() or 'citation' in str(k).lower())
                                 and isinstance(case_obj[k], (list, dict)) and case_obj[k]][:12],
        'rounds': [],
    }
    for r in rounds:
        src_counts, fields = {}, []
        for hint, raw in r['pairs'][:400]:
            rec = normalize_record(raw, 'X', hint, tz, cfg)
            src_counts[rec['source']] = src_counts.get(rec['source'], 0) + 1
            if len(fields) < 3 and isinstance(raw, dict):
                fields.append(sorted(raw.keys())[:24])
        info['rounds'].append({
            'round_id': r['round_id'], 'window_id': r['window_id'], 'records': len(r['pairs']),
            'declared_window': bool(r.get('window_spec')),
            'windows': len(r.get('windows', [])) if 'windows' in r else 0,
            'source_status': {s: v['status'] for s, v in r.get('status', {}).items()},
            'source_counts': dict(sorted(src_counts.items())), 'sample_field_names': fields,
        })
    return info


def summary_of(result):
    return {'case_id': result['case_id'], 'status': result['status'], 'has_new': result['has_new'],
            'counts': result['counts'], 'status_notes': result['status_notes'],
            'queries': len(result.get('queries', [])),
            'reference_edges': result.get('reference_graph', {}).get('edge_count', 0),
            'quality_ok': result.get('quality', {}).get('invariants_ok'),
            'uncertainty': {k: result['uncertainty'][k] for k in ('identity_confidence', 'undated_records',
                                                                  'field_conflicts', 'late_indexed', 'recovered',
                                                                  'partial_windows', 'pending_sources')}}


def run_demo(outdir):
    case = read_json(ASSETS / 'demo_case.json')
    truth = read_json(ASSETS / 'demo_truth.json')
    result = run_case(case)
    dest = Path(outdir)
    require(not dest.exists() or not any(dest.iterdir()), 'choose a new output directory')
    files = write_outputs(result, dest)
    checked = verify_case(case, dest)
    replay = replay_check(case)
    naive = naive_run(case)
    evaluation = evaluate(result, truth, naive)
    write_json(dest / 'evidence' / 'evaluation.json', evaluation)
    write_json(dest / 'evidence' / 'baseline.json', naive)
    return {'action': 'demo', 'case_id': result['case_id'], 'status': result['status'], 'files': files,
            'counts': result['counts'], 'verify': checked['status'], 'replay': replay, 'evaluation': evaluation}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest='action', required=True)
    p = subs.add_parser('inspect', help='show detected case structure, sources and counts without modifying anything')
    p.add_argument('case')
    p = subs.add_parser('run', help='run the tracker and write result.json plus audit artifacts')
    p.add_argument('case')
    p.add_argument('outdir')
    p.add_argument('--config', help='optional JSON subscription overrides merged over the case config')
    p.add_argument('--result', help='also write the main result JSON to this path (for example /app/output/result.json)')
    p.add_argument('--force', action='store_true', help='overwrite a non-empty output directory')
    p = subs.add_parser('verify', help='recompute from inputs and compare every output file byte for byte')
    p.add_argument('case')
    p.add_argument('outdir')
    p.add_argument('--config')
    p.add_argument('--strict', action='store_true', help='exit 3 when status is partial')
    p = subs.add_parser('replay', help='replay the final round against the final state and expect zero deliveries')
    p.add_argument('case')
    p.add_argument('--config')
    p = subs.add_parser('baseline', help='run the naive contrast baseline and write its deliveries')
    p.add_argument('case')
    p.add_argument('out')
    p = subs.add_parser('evaluate', help='score deliverables against a synthetic truth file')
    p.add_argument('case')
    p.add_argument('outdir')
    p.add_argument('truth')
    p.add_argument('--config')
    p.add_argument('--out', help='optional path for the evaluation JSON')
    p = subs.add_parser('demo', help='run the bundled fictional sample end to end into a new directory')
    p.add_argument('outdir')
    args = cli.parse_args(argv)
    try:
        if args.action == 'inspect':
            case = load_case(args.case)
            info = inspect_case(case)
            info['available_input_files'] = input_dir_listing(args.case)
            info['contract_fields'] = contract_names(case)
            info['warnings'] = inspect_warnings(case, info)
            print(serialize(info, pretty=True), end='')
            return 0
        if args.action == 'demo':
            report = run_demo(args.outdir)
            print(serialize(report, pretty=True), end='')
            return 0
        overlay = read_json(args.config) if getattr(args, 'config', None) else None
        if overlay is not None:
            require(isinstance(overlay, dict), 'config overlay must be a JSON object')
        case = load_case(args.case)
        if args.action == 'run':
            result = run_case(case, overlay)
            files = write_outputs(result, args.outdir, force=args.force)
            if args.result:
                write_json(args.result, result, pretty=False)
            print(serialize({'action': 'run', 'outdir_files': files, **summary_of(result)}, pretty=True), end='')
            return 0
        if args.action == 'verify':
            checked = verify_case(case, args.outdir, overlay)
            result = run_case(case, overlay)
            print(serialize({'action': 'verify', 'verified': True, 'files': checked['files'],
                             'status': result['status'], 'counts': result['counts']}, pretty=True), end='')
            if args.strict and result['status'] != 'complete':
                return 3
            return 0
        if args.action == 'replay':
            report = replay_check(case, overlay)
            print(serialize({'action': 'replay', **report}, pretty=True), end='')
            return 0 if report.get('ok') or not report.get('replayed') else 1
        if args.action == 'baseline':
            naive = naive_run(case)
            write_json(args.out, naive)
            print(serialize({'action': 'baseline', **naive['counts']}, pretty=True), end='')
            return 0
        if args.action == 'evaluate':
            result = run_case(case, overlay)
            verify_case(case, args.outdir, overlay)
            truth = read_json(args.truth)
            require(isinstance(truth, dict) and isinstance(truth.get('works'), dict), 'truth file needs a works object')
            evaluation = evaluate(result, truth, naive_run(case))
            if args.out:
                write_json(args.out, evaluation)
            print(serialize({'action': 'evaluate', **evaluation}, pretty=True), end='')
            return 0
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as e:
        print('search-tracking:', str(e)[:450], file=sys.stderr)
        return 2
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
