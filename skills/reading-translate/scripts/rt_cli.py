#!/usr/bin/env python3
'''Command line entry for the reading-translate skill. Python 3.10+, standard library only.'''
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rt_lib as R

ASSETS = Path(__file__).resolve().parent.parent / 'assets'


def _write_and_print(out_path, payload, summary):
    R.write_json(out_path, payload)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_segment(args):
    doc = R.segment(R.read_text(args.source))
    summary = {'code': 0, 'paragraphs': len(doc['paragraphs']), 'pages': doc['pages'], 'boilerplate_removed': doc['boilerplate_removed'], 'dehyphenated': doc['dehyphenated'], 'out': args.out}
    return _write_and_print(args.out, doc, summary)


def cmd_check(args):
    source = R.read_text(args.source)
    draft = R.read_text(args.draft)
    rep = R.audit(source, draft, R.load_json(args.glossary, 'glossary'), args.case_id)
    summary = {'code': 0, 'status': rep['status'], 'status_reason': rep['status_reason'], 'summary': rep['summary'], 'issue_codes': sorted({it['code'] for it in rep['issues']}), 'out': args.out}
    return _write_and_print(args.out, rep, summary)


def cmd_verify(args):
    stored = R.load_json(args.report, 'report')
    result = R.verify(stored, R.read_text(args.source), R.read_text(args.draft), R.load_json(args.glossary, 'glossary'))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 3


def cmd_build_result(args):
    case = R.load_json(args.case, 'case')
    report = R.load_json(args.report, 'report')
    extra = R.load_json(args.extra, 'extra') if args.extra else None
    result = R.build_result(case, report, extra)
    summary = {'code': 0, 'case_id': result['case_id'], 'status': result['status'], 'keys': sorted(result.keys()), 'out': args.out}
    return _write_and_print(args.out, result, summary)


def baseline_table(source_text, draft_text, glossary_obj, truth, report=None):
    src_paras = R.segment(source_text)['paragraphs']
    entries, _ = R.parse_glossary(glossary_obj)
    blocks = R.parse_draft(draft_text)
    if report is None:
        report = R.audit(source_text, draft_text, glossary_obj, None)
    main_pred = [(it['paragraph'], it['code']) for it in report['issues']]
    naive = R.baseline_naive(src_paras, blocks)
    index = R.baseline_index(src_paras, blocks, entries)
    specs = (
        ('naive', 'block count equality and non-empty text only', naive),
        ('index', 'pair paragraphs by position, then run the same checks', index),
        ('skill', 'anchor DP alignment with context gap filling, then rule checks', main_pred),
    )
    rows = []
    for name, desc, pred in specs:
        ev = R.eval_issue_sets(pred, truth)
        row = {'method': name, 'description': desc}
        for k in ('truth', 'predicted', 'matched', 'precision', 'recall', 'false_positives', 'missed'):
            row[k] = ev[k]
        rows.append(row)
    return {
        'table': rows,
        'skill_alignment': {
            'anchor_pairs': report['summary']['anchor_pairs'],
            'context_pairs': report['summary']['context_pairs'],
            'untranslated': report['alignment']['untranslated'],
            'extra_draft': report['alignment']['extra_draft'],
            'term_consistency': report['summary']['term_consistency'],
            'protected_recall': report['summary']['protected_recall'],
        },
    }


def cmd_baseline(args):
    source = R.read_text(args.source)
    draft = R.read_text(args.draft)
    gl = R.load_json(args.glossary, 'glossary')
    truth = R.load_json(args.truth, 'truth')
    if isinstance(truth, dict):
        truth = truth.get('issues', [])
    report = R.audit(source, draft, gl, args.case_id)
    payload = baseline_table(source, draft, gl, truth, report)
    print(json.dumps(payload['table'], ensure_ascii=False, indent=2))
    R.write_json(args.out, payload)
    return 0


def render_bilingual(report):
    lines = ['# Bilingual audit preview', '', 'Status: **%s** - %s' % (report['status'], report['status_reason']), '', 'All rows come from a fictional synthetic sample, not an official case result.', '']
    for p in report['paragraphs']:
        lines.append('## %s (%s, page %s)' % (p['id'], p['kind'], p['page']))
        lines.append('')
        lines.append('- Source: %s' % p['source'])
        lines.append('- Target: %s' % (p['target'] or '(untranslated)'))
        if p['draft_id']:
            lines.append('- Alignment: %s, shared anchors %s, confidence %s' % (p['alignment'], p['shared_anchors'], p['confidence']))
        if p['issues']:
            lines.append('- Issue codes: %s' % ', '.join(p['issues']))
        lines.append('')
    lines.append('## Issues')
    lines.append('')
    lines.append('| id | paragraph | code | severity | detail |')
    lines.append('| --- | --- | --- | --- | --- |')
    for it in report['issues']:
        lines.append('| %s | %s | %s | %s | %s |' % (it['id'], it['paragraph'], it['code'], it['severity'], it['detail'].replace('|', '/')))
    lines.append('')
    lines.append('## Glossary')
    lines.append('')
    lines.append('| source | target | occurrences | rendered ok | missing |')
    lines.append('| --- | --- | --- | --- | --- |')
    for t in report['glossary']['terms']:
        lines.append('| %s | %s | %s | %s | %s |' % (t['source'], t['target'], t['occurrences_in_source'], ', '.join(t['rendered_ok']) or '-', ', '.join(t['missing']) or '-'))
    lines.append('')
    return '\n'.join(lines) + '\n'


def cmd_demo(args):
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    source = R.read_text(ASSETS / 'sample_source.txt')
    draft = R.read_text(ASSETS / 'sample_draft.txt')
    gl = R.load_json(ASSETS / 'sample_glossary.json', 'glossary')
    case = R.load_json(ASSETS / 'sample_case.json', 'case')
    truth = R.load_json(ASSETS / 'sample_truth.json', 'truth')['issues']
    report = R.audit(source, draft, gl, case.get('case_id'))
    R.write_json(out / 'report.json', report)
    result = R.build_result(case, report, None)
    R.write_json(out / 'result.json', result)
    table = baseline_table(source, draft, gl, truth, report)
    R.write_json(out / 'baseline.json', table)
    (out / 'bilingual.md').write_bytes(render_bilingual(report).encode('utf-8'))
    ver = R.verify(report, source, draft, gl)
    R.write_json(out / 'verify.json', ver)
    summary = {
        'code': 0,
        'status': report['status'],
        'status_reason': report['status_reason'],
        'summary': report['summary'],
        'issue_codes': [[it['paragraph'], it['code'], it['severity']] for it in report['issues']],
        'baseline_table': [{k: row[k] for k in ('method', 'predicted', 'matched', 'precision', 'recall')} for row in table['table']],
        'verify_ok': ver['ok'],
        'files': sorted(p.name for p in out.iterdir() if p.is_file()),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if ver['ok'] else 3


def build_parser():
    parser = argparse.ArgumentParser(prog='rt_cli.py', description='Audit bilingual research-paper translation drafts (fictional demo assets included).')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('segment', help='split a source text into stable paragraphs')
    p.add_argument('source')
    p.add_argument('out')
    p.set_defaults(func=cmd_segment)
    p = sub.add_parser('check', help='audit a translation draft against source and glossary')
    p.add_argument('source')
    p.add_argument('draft')
    p.add_argument('glossary')
    p.add_argument('out')
    p.add_argument('--case-id', default=None)
    p.set_defaults(func=cmd_check)
    p = sub.add_parser('verify', help='recompute a report and check stored JSON')
    p.add_argument('report')
    p.add_argument('source')
    p.add_argument('draft')
    p.add_argument('glossary')
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('build-result', help='merge an audit report into a case result.json')
    p.add_argument('case')
    p.add_argument('report')
    p.add_argument('out')
    p.add_argument('--extra', default=None)
    p.set_defaults(func=cmd_build_result)
    p = sub.add_parser('baseline', help='compare naive baselines with the skill checker against truth labels')
    p.add_argument('source')
    p.add_argument('draft')
    p.add_argument('glossary')
    p.add_argument('truth')
    p.add_argument('out')
    p.add_argument('--case-id', default=None)
    p.set_defaults(func=cmd_baseline)
    p = sub.add_parser('demo', help='run the bundled fictional sample end to end')
    p.add_argument('outdir')
    p.set_defaults(func=cmd_demo)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except R.RTError as exc:
        print(json.dumps({'code': 2, 'error': str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == '__main__':
    sys.exit(main())
