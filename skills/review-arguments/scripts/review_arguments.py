"""CLI for review-arguments: inspect / run / verify / add / demo.

Exit codes: 0 ok, 1 verification failed, 2 input or add error.
Python 3.10+ standard library only, offline, deterministic, UTF-8 without BOM.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import ra_core as core  # noqa: E402
import ra_rules as rules  # noqa: E402


def _write(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf8', newline='\n')


def cmd_inspect(args):
    case = core.load_case(args.case)
    if not case.get('ok'):
        print(json.dumps({'ok': False, 'error': case.get('error'), 'path': case.get('path')},
                         ensure_ascii=False, indent=2))
        return 2
    parsed = core.analyze_text(case['text'])
    design, cues = core.detect_design(' '.join(s['quote'] for s in parsed['sentences'] if s['section'] == 'methods'))
    out = {
        'ok': True, 'case_id': case['case_id'], 'chars': len(case['text']),
        'sections': [{'role': s['role'], 'title': s['title'], 'chars': len(s['text'])} for s in parsed['sections']],
        'sentences': len(parsed['sentences']), 'claims': len(parsed['claims']), 'guards': len(parsed['guards']),
        'guard_types': sorted(set(g['guard'] for g in parsed['guards'])),
        'design': design, 'design_cues': cues,
        'references': [{'id': r['id'], 'chars': len(r['text'])} for r in case['references']],
        'contract_fields': case['contract_fields'],
        'uncertainties': case['uncertainties'], 'unchecked': case['unchecked'],
        'data_keys': case.get('data_keys', []), 'materials': case.get('materials', []),
    }
    if getattr(args, 'sentences', False):
        sheet = []
        for s in parsed['sentences']:
            sheet.append({'n': s['index'], 'section': s['section'], 'section_title': s['section_title'],
                          'sentence_index': s['section_index'], 'paragraph': s.get('paragraph'),
                          'chars': [s['char_start'], s['char_end']],
                          'tag': s.get('guard') or s.get('claim_id') or '',
                          'strength': s.get('strength', ''), 'quote': s['quote']})
        out['sentence_sheet'] = sheet
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    case = core.load_case(args.case)
    if not case.get('ok'):
        result = rules.review_case(case)
        out = Path(args.out)
        _write(out / 'result.json', json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'case_id': result['case_id'], 'status': 'incomplete', 'error': case.get('error')},
                         ensure_ascii=False))
        return 2
    result = rules.review_case(case)
    report = rules.verify_result(case, result)
    out = Path(args.out)
    _write(out / 'result.json', json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    _write(out / 'report.md', rules.report_md(result))
    _write(out / 'audit.json', json.dumps({'verify': report, 'input': {'case_id': case['case_id'], 'chars': len(case['text'])},
                                           'status': result['status']}, ensure_ascii=False, indent=2) + '\n')
    s = result['summary']
    print('case_id=%s status=%s findings=%d critical=%d major=%d minor=%d needs_review=%d verify=%s' % (
        result['case_id'], result['status'], s['findings_total'], s['by_severity']['critical'],
        s['by_severity']['major'], s['by_severity']['minor'], s['by_severity']['needs_review'], report['ok']))
    print('wrote %s' % (out / 'result.json'))
    return 0 if report['ok'] else 1


def cmd_verify(args):
    case = core.load_case(args.case)
    if not case.get('ok'):
        print(json.dumps({'ok': False, 'error': case.get('error')}, ensure_ascii=False))
        return 2
    p = Path(args.result)
    try:
        result = json.loads(p.read_text('utf8'))
    except OSError as e:
        print(json.dumps({'ok': False, 'error': 'cannot read result: %s' % e}, ensure_ascii=False))
        return 2
    except json.JSONDecodeError as e:
        print(json.dumps({'ok': False, 'error': 'result is not valid JSON at line %d column %d: %s' % (e.lineno, e.colno, e.msg)},
                         ensure_ascii=False))
        return 2
    report = rules.verify_result(case, result)
    if args.report:
        _write(args.report, json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ok'] else 1


def cmd_add(args):
    case = core.load_case(args.case)
    existing = None
    rp = Path(args.result)
    if rp.is_file():
        try:
            existing = json.loads(rp.read_text('utf8'))
        except OSError:
            print(json.dumps({'ok': False, 'error': 'cannot read existing result.json'}, ensure_ascii=False))
            return 2
        except json.JSONDecodeError as e:
            print(json.dumps({'ok': False, 'error': 'result is not valid JSON at line %d column %d: %s' % (e.lineno, e.colno, e.msg)}, ensure_ascii=False))
            return 2
    try:
        raw = json.loads(Path(args.added).read_text('utf8'))
    except OSError:
        print(json.dumps({'ok': False, 'error': 'cannot read added findings file'}, ensure_ascii=False))
        return 2
    except json.JSONDecodeError as e:
        print(json.dumps({'ok': False, 'error': 'added findings is not valid JSON at line %d column %d: %s' % (e.lineno, e.colno, e.msg)}, ensure_ascii=False))
        return 2
    added = raw.get('findings', []) if isinstance(raw, dict) else raw
    if not isinstance(added, list):
        print(json.dumps({'ok': False, 'error': 'added findings must be a list or {"findings": [...]}'}, ensure_ascii=False))
        return 2
    extra_unc = raw.get('uncertainties', []) if isinstance(raw, dict) else []
    if not isinstance(extra_unc, list):
        print(json.dumps({'ok': False, 'error': 'uncertainties must be a list of {item, reason}'}, ensure_ascii=False))
        return 2
    extra_fields = None
    if isinstance(raw, dict):
        extra_fields = raw.get('extra_fields', raw.get('contract_fields'))
    if extra_fields is not None and not isinstance(extra_fields, dict):
        print(json.dumps({'ok': False, 'error': 'extra_fields must be an object mapping field names to values'}, ensure_ascii=False))
        return 2
    merged, errors = rules.add_findings(case, existing, added, extra_unc, extra_fields)
    if errors:
        print(json.dumps({'ok': False, 'errors': errors}, ensure_ascii=False, indent=2))
        return 2
    report = rules.verify_result(case, merged)
    audit = json.dumps({'verify': report, 'input': {'case_id': case.get('case_id'), 'chars': len(case.get('text') or '')},
                        'status': merged['status']}, ensure_ascii=False, indent=2) + '\n'
    result_text = json.dumps(merged, ensure_ascii=False, indent=2) + '\n'
    report_text = rules.report_md(merged)
    if args.out:
        out = Path(args.out)
        _write(out / 'result.json', result_text)
        _write(out / 'report.md', report_text)
        _write(out / 'audit.json', audit)
    else:
        rp = Path(args.result)
        _write(rp, result_text)
        _write(rp.parent / 'report.md', report_text)
        _write(rp.parent / 'audit.json', audit)
    print(json.dumps({'ok': report['ok'], 'case_id': merged['case_id'], 'status': merged['status'],
                      'findings': len(merged['findings']),
                      'agent_findings': merged['verification'].get('agent_findings', 0),
                      'agent_reviewed': merged['verification'].get('agent_reviewed', True),
                      'verify_ok': report['ok']}, ensure_ascii=False))
    return 0 if report['ok'] else 1


def cmd_demo(args):
    assets = Path(args.assets) if args.assets else HERE.parent / 'assets'
    lines, comparison = rules.demo(args.outdir, assets)
    for line in lines:
        print(line)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog='review_arguments.py', description='Review paper arguments and cross-section consistency.')
    sub = p.add_subparsers(dest='cmd')
    a = sub.add_parser('inspect', help='summarize input case structure')
    a.add_argument('case')
    a.add_argument('--sentences', action='store_true',
                   help='also list every sentence with section, char offsets, guard/claim tag and strength')
    a.set_defaults(func=cmd_inspect)
    b = sub.add_parser('run', help='run review and write result.json/report.md/audit.json')
    b.add_argument('case')
    b.add_argument('--out', required=True)
    b.set_defaults(func=cmd_run)
    c = sub.add_parser('verify', help='verify a result.json against the input case')
    c.add_argument('case')
    c.add_argument('result')
    c.add_argument('--report', default=None)
    c.set_defaults(func=cmd_verify)
    e = sub.add_parser('add', help='merge agent-authored findings (verbatim or whitespace-normalized quotes); a missing result falls back to the recomputed baseline')
    e.add_argument('case')
    e.add_argument('result')
    e.add_argument('added')
    e.add_argument('--out', default=None)
    e.set_defaults(func=cmd_add)
    d = sub.add_parser('demo', help='run fictional synthetic samples with baseline comparison')
    d.add_argument('outdir')
    d.add_argument('--assets', default=None)
    d.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
