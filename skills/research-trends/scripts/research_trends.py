'''Command line for the research-trends skill. Standard library only, offline.'''
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / 'assets'
sys.path.insert(0, str(HERE))
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except (AttributeError, ValueError):
        pass

from rt_agent import (apply_digest_to_case, attach_answer, build_agent_meta,  # noqa: E402
                      load_work_inputs, merge_config)
from rt_io import collect_corpus, dump_json, load_case  # noqa: E402
from rt_result import (build_result, collect_contract_fields, compare_with_naive,  # noqa: E402
                       error_result, naive_analysis, render_report, verify_result)


def resolve_config(path):
    target = Path(path) if path else (ASSETS / 'config.json')
    if not target.is_file():
        if path:
            raise ValueError('config not found: ' + target.name)
        return {}
    try:
        data = json.loads(target.read_text(encoding='utf-8-sig'))
    except ValueError as exc:
        raise ValueError('config is not valid JSON: ' + str(exc)[:140])
    except (OSError, UnicodeError) as exc:
        raise ValueError('cannot read config: ' + type(exc).__name__)
    if not isinstance(data, dict):
        raise ValueError('config must be a JSON object')
    return data


def write_text(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding='utf-8', newline='\n')
    return target


DEFAULT_CASE_PATH = '/input/case.json'
DEFAULT_OUT_PATH = '/app/output/result.json'


def resolve_case_arg(value):
    if value:
        return value
    if Path(DEFAULT_CASE_PATH).is_file():
        return DEFAULT_CASE_PATH
    if Path('case.json').is_file():
        return 'case.json'
    return DEFAULT_CASE_PATH


def resolve_out_arg(value):
    if value:
        return value
    if Path('/app').is_dir():
        return DEFAULT_OUT_PATH
    return 'result.json'


def resolve_result_arg(value):
    if value:
        return value
    if Path(DEFAULT_OUT_PATH).is_file():
        return DEFAULT_OUT_PATH
    return 'result.json'


def resolve_report_arg(value, out_path):
    if value:
        return value
    try:
        if Path(out_path).resolve() == Path(DEFAULT_OUT_PATH).resolve() and Path('/app').is_dir():
            return str(Path(out_path).parent / 'report.md')
    except OSError:
        pass
    return None


def load_inputs(args):
    try:
        return load_work_inputs(work_dir=getattr(args, 'workdir', None), digest=getattr(args, 'digest', None),
                                overrides=getattr(args, 'overrides', None),
                                answer=getattr(args, 'answer_file', None))
    except Exception:
        return {'warnings': ['work_inputs_unavailable'], 'overrides': {}}


def resolve_cfg_for_args(args, inputs):
    if args.config:
        return resolve_config(args.config), 'explicit'
    cfg = resolve_config(None)
    source = 'default'
    work_cfg = inputs.get('config') if isinstance(inputs, dict) else None
    if isinstance(work_cfg, dict):
        cfg = merge_config(cfg, work_cfg)
        source = 'work_config'
    digest_cfg = inputs.get('digest_config') if isinstance(inputs, dict) else None
    if isinstance(digest_cfg, dict):
        cfg = merge_config(cfg, digest_cfg)
        source = source + '+digest_config'
    return cfg, source


def effective_case(case, inputs):
    try:
        return apply_digest_to_case(case, inputs.get('digest_path'), inputs.get('digest_records'))
    except Exception:
        return case


def case_id_of(case):
    if isinstance(case, dict):
        for key in ('case_id', 'id', 'caseId'):
            if isinstance(case.get(key), (str, int)) and str(case[key]).strip():
                return str(case[key]).strip()
    return 'unknown-case'


def safe_write_result(path, result):
    try:
        return write_text(path, dump_json(result))
    except Exception:
        try:
            return write_text('result.json', dump_json(result))
        except Exception:
            return None


def report_case_error(err):
    print(dump_json({'ok': False, 'error': err}))
    return 2


def cmd_inspect(args):
    args.case = resolve_case_arg(args.case)
    case, err = load_case(args.case)
    if err:
        return report_case_error(err)
    inputs = load_inputs(args)
    corpus = collect_corpus(effective_case(case, inputs), args.case, args.materials)
    rows = [r for r in corpus['records'] if isinstance(r, dict)]
    n = len(rows)

    def cover(*keys):
        hits = 0
        for row in rows:
            if any(k in row and row[k] not in (None, '', [], {}) for k in keys):
                hits += 1
        return round(hits / n, 3) if n else 0.0

    if isinstance(case, dict):
        case_id = str(case.get('case_id') or case.get('id') or 'unknown-case')
        top_keys = sorted(case.keys())
    else:
        case_id = 'unknown-case'
        top_keys = ['<list>']
    date_keys = ('print_date', 'issue_date', 'cover_date', 'online_date', 'online', 'published',
                 'date', 'publication_date', 'issued', 'preprint_date', 'posted_date', 'preprint')
    out = {
        'ok': True,
        'case_id': case_id,
        'top_level_keys': top_keys,
        'contract_fields': collect_contract_fields(case),
        'corpus_sources': corpus['sources'],
        'resources': corpus.get('resources') or [],
        'skipped_materials': corpus['skipped'],
        'warnings': corpus['warnings'],
        'n_records': n,
        'field_coverage': {
            'id': cover('id', 'record_id', 'rid', 'paper_id', 'key'),
            'title': cover('title', 'name', 'headline'),
            'explicit_year': cover('year', 'pub_year', 'publication_year', 'published_year'),
            'any_date': cover(*date_keys),
            'citations': cover('citations', 'cited_by', 'cited_by_count', 'citation_count', 'cites'),
            'abstract': cover('abstract', 'summary', 'description'),
            'keywords': cover('keywords', 'topics', 'topic', 'tags', 'terms'),
            'doi': cover('doi'),
            'limitations': cover('limitations', 'limitation', 'open_questions', 'challenges', 'future_work',
                                 'caveats', 'open_problems', 'future_directions'),
            'fulltext': cover('text', 'fulltext', 'source_text', 'content', 'passage', 'excerpt'),
        },
        'first_record_keys': sorted(rows[0].keys()) if rows else [],
        'work_inputs': {
            'work_dir_present': bool(inputs.get('work_dir_present')),
            'config_found': bool(inputs.get('config_found')),
            'digest_found': bool(inputs.get('digest_found')),
            'n_digest_records': len(inputs.get('digest_records') or []),
            'override_fields': list(inputs.get('override_fields') or []),
            'answer_found': bool(inputs.get('answer_text')),
            'warnings': list(inputs.get('warnings') or []),
        },
    }
    print(dump_json(out))
    return 0


def cmd_run(args):
    args.case = resolve_case_arg(args.case)
    case, err = load_case(args.case)
    if err:
        return report_case_error(err)
    inputs = load_inputs(args)
    try:
        cfg, cfg_source = resolve_cfg_for_args(args, inputs)
    except ValueError as exc:
        return report_case_error({'error': str(exc)})
    out_arg = resolve_out_arg(args.out)
    report_arg = resolve_report_arg(args.report, out_arg)
    overrides = inputs.get('overrides') or {}
    case_eff = effective_case(case, inputs)
    try:
        result = build_result(case_eff, args.case, cfg, args.materials, overrides=overrides)
        report = verify_result(case_eff, args.case, result, cfg, args.materials, overrides=overrides)
    except Exception as exc:
        fields = collect_contract_fields(case)
        fallback = error_result(case_id_of(case), str(exc), fields, case, detail=type(exc).__name__)
        written = safe_write_result(out_arg, fallback)
        print(dump_json({'ok': False, 'case_id': fallback['case_id'], 'status': fallback['status'],
                         'out': written.name if written else None,
                         'error': 'analysis failed; wrote honest fallback result',
                         'detail': type(exc).__name__,
                         'n_verification_checks': 0, 'verification_passed': False}))
        return 1
    result['verification'] = {'checked': True, 'passed': report['passed'], 'n_checks': report['n_checks'],
                              'n_failed': report['n_failed'], 'failed': report['failed']}
    meta = None
    try:
        meta = build_agent_meta(inputs, cfg_source, result)
        if meta is not None:
            result['agent_inputs'] = meta
        if inputs.get('answer_text'):
            attach_answer(result, inputs['answer_text'], inputs.get('answer_name') or 'answer.md')
    except Exception:
        meta = None
    out_path = safe_write_result(out_arg, result)
    if report_arg:
        try:
            write_text(report_arg, render_report(result))
        except Exception:
            pass
    if out_path is not None and isinstance(result.get('answer_synthesis'), dict):
        try:
            write_text(str(Path(out_path).parent / 'answer.md'), result['answer_synthesis'].get('text', '') + '\n')
        except Exception:
            pass
    if out_path is None:
        print(dump_json({'ok': False, 'error': 'cannot write output result.json',
                         'n_verification_checks': report['n_checks'],
                         'verification_passed': report['passed']}))
        return 1
    summary = {
        'ok': True,
        'case_id': result['case_id'],
        'status': result['status'],
        'out': out_path.name,
        'n_included': result['scope']['n_included'],
        'n_turning_points': len(result['time_trends']['turning_points']),
        'n_stages': len(result['topic_evolution']['stages']),
        'n_gaps': result['research_gaps']['n_gaps'],
        'n_single_source_leads': result['research_gaps']['n_single_source'],
        'n_claims': len(result['claims']),
        'frontier_topics': result['research_frontier']['candidate_topics'][:5],
        'frontier_signal': result['research_frontier'].get('signal'),
        'n_conflicts': result['conflict_evidence']['n_conflicts'],
        'proposal_status': result['research_proposal']['status'],
        'n_verification_checks': report['n_checks'],
        'verification_passed': report['passed'],
        'verification_failed': report['failed'],
        'n_review_sections': len((result.get('literature_review') or {}).get('sections', [])),
        'bias_level': (result.get('bias_assessment') or {}).get('level'),
        'n_facts': ((result.get('fact_inference_unknown') or {}).get('counts') or {}).get('n_facts', 0),
        'n_unknowns': ((result.get('fact_inference_unknown') or {}).get('counts') or {}).get('n_unknowns', 0),
        'protocol_source': (result.get('search_protocol') or {}).get('source'),
        'n_recommendations': len((result.get('recommendations') or {}).get('items', [])),
        'config_source': cfg_source,
        'n_digest_records': len(inputs.get('digest_records') or []),
        'n_unresolved_contract_fields': len((result.get('completion') or {}).get('unresolved_contract_fields') or []),
        'override_fields_applied': len((meta or {}).get('override_fields_applied') or []),
        'answer_loaded': bool(result.get('answer_synthesis')),
    }
    if report_arg:
        summary['report'] = Path(report_arg).name
    print(dump_json(summary))
    return 0 if report['passed'] else 1

def load_result_file(path):
    target = Path(path)
    if not target.is_file():
        return None, {'error': 'file not found', 'name': target.name}
    try:
        return json.loads(target.read_text(encoding='utf-8-sig')), None
    except ValueError as exc:
        return None, {'error': 'not valid JSON', 'detail': str(exc)[:140], 'name': target.name}
    except (OSError, UnicodeError) as exc:
        return None, {'error': 'cannot read file', 'detail': type(exc).__name__, 'name': target.name}


def cmd_verify(args):
    args.case = resolve_case_arg(args.case)
    args.result = resolve_result_arg(args.result)
    case, err = load_case(args.case)
    if err:
        return report_case_error(err)
    result, err = load_result_file(args.result)
    if err:
        return report_case_error(err)
    inputs = load_inputs(args)
    try:
        cfg, _src = resolve_cfg_for_args(args, inputs)
    except ValueError as exc:
        return report_case_error({'error': str(exc)})
    report = verify_result(effective_case(case, inputs), args.case, result, cfg, args.materials,
                           overrides=inputs.get('overrides') or {})
    out = {'ok': report['passed'],
           'case_id': result.get('case_id') if isinstance(result, dict) else None,
           'passed': report['passed'], 'n_checks': report['n_checks'], 'n_failed': report['n_failed'],
           'failed': report['failed'], 'failed_details': [c for c in report['checks'] if not c['ok']]}
    print(dump_json(out))
    return 0 if report['passed'] else 1


def cmd_baseline(args):
    args.case = resolve_case_arg(args.case)
    case, err = load_case(args.case)
    if err:
        return report_case_error(err)
    inputs = load_inputs(args)
    try:
        cfg, _src = resolve_cfg_for_args(args, inputs)
    except ValueError as exc:
        return report_case_error({'error': str(exc)})
    try:
        naive = naive_analysis(effective_case(case, inputs), args.case, cfg, args.materials)
    except Exception as exc:
        return report_case_error({'error': 'baseline failed', 'detail': type(exc).__name__})
    if args.out:
        try:
            write_text(args.out, dump_json(naive))
        except OSError as exc:
            return report_case_error({'error': 'cannot write baseline output', 'detail': type(exc).__name__})
    summary = {key: naive[key] for key in ('case_id', 'n_records', 'year_coverage', 'trend_verdict',
                                           'n_raw_keyword_variants', 'n_gaps', 'gaps_with_ge2_records')}
    summary['ok'] = True
    print(dump_json(summary))
    return 0


def cmd_compare(args):
    result, err = load_result_file(args.result)
    if err:
        return report_case_error(err)
    naive, err = load_result_file(args.naive)
    if err:
        return report_case_error(err)
    if not isinstance(result, dict) or not isinstance(naive, dict):
        return report_case_error({'error': 'result and naive must both be JSON objects'})
    comp = compare_with_naive(result, naive)
    if args.out:
        write_text(args.out, dump_json(comp))
    print(dump_json({'ok': True, 'metrics': comp['metrics'], 'note': comp['note']}))
    return 0


def cmd_demo(args):
    dest = Path(args.dest)
    if dest.exists():
        return report_case_error({'error': 'choose a new demo directory', 'name': dest.name})
    case_path = ASSETS / 'case.json'
    case, err = load_case(case_path)
    if err:
        return report_case_error(err)
    try:
        cfg = resolve_config(str(ASSETS / 'demo-config.json'))
    except ValueError as exc:
        return report_case_error({'error': str(exc)})
    result = build_result(case, case_path, cfg)
    report = verify_result(case, case_path, result, cfg)
    result['verification'] = {'checked': True, 'passed': report['passed'], 'n_checks': report['n_checks'],
                              'n_failed': report['n_failed'], 'failed': report['failed']}
    naive = naive_analysis(case, case_path, cfg)
    comp = compare_with_naive(result, naive)
    dest.mkdir(parents=True)
    files = {
        'result.json': dump_json(result),
        'naive.json': dump_json(naive),
        'compare.json': dump_json(comp),
        'verify.json': dump_json(report),
        'report.md': render_report(result, comp),
    }
    for name, text in sorted(files.items()):
        write_text(dest / name, text)
    summary = {
        'ok': report['passed'],
        'demo_dir': dest.name,
        'case_id': result['case_id'],
        'status': result['status'],
        'n_raw': result['screening']['n_raw_records'],
        'n_included': result['scope']['n_included'],
        'turning_points': [t['boundary_year'] for t in result['time_trends']['turning_points']],
        'fluctuations': [s['year'] for s in result['time_trends']['fluctuations']],
        'topic_states': {k: v['state'] for k, v in result['topic_evolution']['topics'].items()},
        'n_stages': len(result['topic_evolution']['stages']),
        'n_gaps': result['research_gaps']['n_gaps'],
        'n_single_source': result['research_gaps']['n_single_source'],
        'frontier_topics': result['research_frontier']['candidate_topics'][:5],
        'n_conflicts': result['conflict_evidence']['n_conflicts'],
        'proposal_status': result['research_proposal']['status'],
        'n_claims': len(result['claims']),
        'n_verification_checks': report['n_checks'],
        'verification_passed': report['passed'],
        'n_review_sections': len((result.get('literature_review') or {}).get('sections', [])),
        'bias_level': (result.get('bias_assessment') or {}).get('level'),
        'n_facts': ((result.get('fact_inference_unknown') or {}).get('counts') or {}).get('n_facts', 0),
        'n_unknowns': ((result.get('fact_inference_unknown') or {}).get('counts') or {}).get('n_unknowns', 0),
        'protocol_source': (result.get('search_protocol') or {}).get('source'),
        'n_recommendations': len((result.get('recommendations') or {}).get('items', [])),
        'files': sorted(files),
    }
    print(dump_json(summary))
    return 0 if report['passed'] else 1


def build_parser():
    parser = argparse.ArgumentParser(description='Offline research frontier and trend analysis')
    sub = parser.add_subparsers(dest='command', required=True)

    def add_common(p):
        p.add_argument('--config', default=None,
                       help='JSON config file; defaults to /app/work/config.json, then assets/config.json')
        p.add_argument('--materials', action='append', default=None,
                       help='extra directory with json/jsonl/csv/pdf/md/txt records (repeatable)')
        p.add_argument('--workdir', default=None,
                       help='work dir with optional config.json/corpus_digest.json/contract_overrides.json/answer.md; defaults to /app/work')
        p.add_argument('--digest', default=None, help='corpus digest JSON with records/config/contract_fields')
        p.add_argument('--overrides', default=None, help='JSON mapping contract fields to agent-authored values')
        p.add_argument('--answer-file', default=None, help='agent-authored synthesis markdown embedded as answer_synthesis')

    p = sub.add_parser('inspect', help='summarize a case file without printing full records')
    p.add_argument('case', nargs='?', default=None, help='case JSON; defaults to /input/case.json')
    add_common(p)
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser('run', help='analyze a case and write result.json')
    p.add_argument('case', nargs='?', default=None, help='case JSON; defaults to /input/case.json')
    p.add_argument('--out', default=None, help='output result.json path; defaults to /app/output/result.json')
    p.add_argument('--report', default=None, help='optional markdown report path')
    add_common(p)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser('verify', help='recompute from input and compare with result.json')
    p.add_argument('case', nargs='?', default=None, help='case JSON; defaults to /input/case.json')
    p.add_argument('result', nargs='?', default=None, help='result JSON; defaults to /app/output/result.json')
    add_common(p)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser('baseline', help='naive baseline analysis')
    p.add_argument('case', nargs='?', default=None, help='case JSON; defaults to /input/case.json')
    p.add_argument('--out', default=None)
    add_common(p)
    p.set_defaults(func=cmd_baseline)

    p = sub.add_parser('compare', help='compare a result with a naive baseline file')
    p.add_argument('result')
    p.add_argument('--naive', required=True)
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser('demo', help='run the synthetic demo into a new directory')
    p.add_argument('dest')
    p.set_defaults(func=cmd_demo)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as exc:
        detail = type(exc).__name__ + ': ' + str(exc)[:160]
        if getattr(args, 'command', '') == 'run':
            try:
                out = resolve_out_arg(getattr(args, 'out', None))
                fallback = error_result(None, str(exc), [], None, detail=type(exc).__name__)
                safe_write_result(out, fallback)
            except Exception:
                pass
        try:
            print(dump_json({'ok': False, 'error': 'unexpected_error', 'detail': detail}))
        except Exception:
            pass
        return 1


if __name__ == '__main__':
    sys.exit(main())
