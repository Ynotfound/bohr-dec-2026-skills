#!/usr/bin/env python3
'''Command line entry for the reading-translate skill. Python 3.10+, standard library only.'''
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rt_lib as R
import rt_extract as X

ASSETS = Path(__file__).resolve().parent.parent / 'assets'


def _load_glossary(path):
    if path is None or str(path).strip().lower() in ('none', '-', 'empty'):
        return []
    return R.load_json(path, 'glossary')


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
    rep = R.audit(source, draft, _load_glossary(args.glossary), args.case_id)
    summary = {'code': 0, 'status': rep['status'], 'status_reason': rep['status_reason'], 'summary': rep['summary'], 'issue_codes': sorted({it['code'] for it in rep['issues']}), 'out': args.out}
    return _write_and_print(args.out, rep, summary)


def cmd_verify(args):
    stored = R.load_json(args.report, 'report')
    result = R.verify(stored, R.read_text(args.source), R.read_text(args.draft), _load_glossary(args.glossary))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 3


def cmd_build_result(args):
    case = R.load_json(args.case, 'case')
    report = R.load_json(args.report, 'report')
    extra = R.load_json(args.extra, 'extra') if args.extra else None
    result = R.build_result(case, report, extra)
    summary = {'code': 0, 'case_id': result['case_id'], 'status': result['status'], 'keys': sorted(result.keys()), 'out': args.out}
    return _write_and_print(args.out, result, summary)


def cmd_suggest_glossary(args):
    payload = R.suggest_terms(R.read_text(args.source), min_count=args.min_count, max_terms=args.max_terms)
    if args.existing:
        existing, _ = R.parse_glossary(_load_glossary(args.existing))
        known = {e['source'].lower() for e in existing}
        for e in existing:
            known.update(a.lower() for a in e['aliases'])
        payload['terms'] = [t for t in payload['terms'] if t['source'].lower() not in known]
        payload['candidate_count'] = len(payload['terms'])
    kinds = {}
    for t in payload['terms']:
        kinds[t['kind']] = kinds.get(t['kind'], 0) + 1
    summary = {'code': 0, 'candidates': payload['candidate_count'], 'kinds': kinds, 'out': args.out}
    return _write_and_print(args.out, payload, summary)


def cmd_worksheet(args):
    doc = R.segment(R.read_text(args.source))
    entries, gerrs = R.parse_glossary(_load_glossary(args.glossary))
    R.write_text(args.out, R.render_worksheet(doc, entries, args.case_id))
    if args.skeleton:
        R.write_text(args.skeleton, R.render_draft_skeleton(doc))
    summary = {'code': 0, 'paragraphs': len(doc['paragraphs']), 'glossary_entries': len(entries), 'glossary_errors': len(gerrs), 'out': args.out, 'skeleton': args.skeleton}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_bilingual(args):
    report = R.load_json(args.report, 'report')
    if not isinstance(report, dict) or not isinstance(report.get('paragraphs'), list):
        raise R.RTError('report must be a JSON object with a paragraphs list written by the check command')
    out_path = Path(args.out)
    fmt = 'tsv' if out_path.suffix.lower() == '.tsv' else 'markdown'
    text = render_bilingual_tsv(report) if fmt == 'tsv' else render_bilingual(report)
    R.write_text(out_path, text)
    summary = {'code': 0, 'format': fmt, 'paragraphs': len(report['paragraphs']), 'out': args.out}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_extract(args):
    info = X.extract_material(args.input)
    R.write_text(args.out, info['text'])
    summary = {
        'code': 0,
        'source_format': info['format'],
        'pages': info['pages'],
        'characters': len(info['text']),
        'unreadable_pages': info['unreadable_pages'],
        'letter_ratio': info.get('letter_ratio'),
        'warnings': info['warnings'],
        'out': args.out,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_selfcheck(args):
    result = R.load_json(args.result, 'result')
    case = R.load_json(args.case, 'case') if args.case else None
    payload = R.selfcheck_result(result, case)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload['ok'] else 3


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
    gl = _load_glossary(args.glossary)
    truth = R.load_json(args.truth, 'truth')
    if isinstance(truth, dict):
        truth = truth.get('issues', [])
    report = R.audit(source, draft, gl, args.case_id)
    payload = baseline_table(source, draft, gl, truth, report)
    print(json.dumps(payload['table'], ensure_ascii=False, indent=2))
    R.write_json(args.out, payload)
    return 0


def render_bilingual(report, notice=''):
    lines = ['# Bilingual audit preview', '', 'Status: **%s** - %s' % (report['status'], report['status_reason']), '']
    if notice:
        lines.extend([notice, ''])
    for p in report['paragraphs']:
        lines.append('## %s (%s, page %s)' % (p['id'], p['kind'], p['page']))
        lines.append('')
        lines.append('- Source: %s' % p['source'])
        lines.append('- Target: %s' % (p['target'] or '(untranslated)'))
        if p['draft_id']:
            lines.append('- Alignment: %s, shared anchors %s, confidence %s' % (p['alignment'], p['shared_anchors'], p['confidence']))
        if p.get('basis'):
            lines.append('- Basis: %s' % p['basis'])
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


def render_bilingual_tsv(report):
    def clean(value):
        return str(value if value is not None else '').replace('\t', ' ').replace('\n', ' ')

    rows = ['id\tkind\tsection\tpage\tdraft_id\talignment\tconfidence\tsource\ttarget\tissue_codes']
    for p in report['paragraphs']:
        rows.append('\t'.join([clean(p.get('id')), clean(p.get('kind')), clean(p.get('section')), clean(p.get('page')), clean(p.get('draft_id')), clean(p.get('alignment')), clean(p.get('confidence')), clean(p.get('source')), clean(p.get('target')), clean(', '.join(p.get('issues', []))) ]))
    return '\n'.join(rows) + '\n'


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
    (out / 'bilingual.md').write_bytes(render_bilingual(report, 'All rows come from a fictional synthetic sample, not an official case result.').encode('utf-8'))
    (out / 'bilingual.tsv').write_bytes(render_bilingual_tsv(report).encode('utf-8'))
    entries, _ = R.parse_glossary(gl)
    (out / 'worksheet.md').write_bytes(R.render_worksheet(R.segment(source), entries, case.get('case_id')).encode('utf-8'))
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
    p = sub.add_parser('suggest-glossary', help='extract candidate glossary terms (empty targets) from a source text')
    p.add_argument('source')
    p.add_argument('out')
    p.add_argument('--min-count', type=int, default=2)
    p.add_argument('--max-terms', type=int, default=60)
    p.add_argument('--existing', default=None)
    p.set_defaults(func=cmd_suggest_glossary)
    p = sub.add_parser('worksheet', help='render a per-paragraph translation worksheet and optional draft skeleton')
    p.add_argument('source')
    p.add_argument('glossary')
    p.add_argument('out')
    p.add_argument('--skeleton', default=None)
    p.add_argument('--case-id', default=None)
    p.set_defaults(func=cmd_worksheet)
    p = sub.add_parser('bilingual', help='render a bilingual markdown or TSV preview from a check report')
    p.add_argument('report')
    p.add_argument('out')
    p.set_defaults(func=cmd_bilingual)
    p = sub.add_parser('extract', help='extract UTF-8 text with page markers from a PDF or DOCX material')
    p.add_argument('input')
    p.add_argument('out')
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser('selfcheck', help='check a built result.json for contract fields and honest status')
    p.add_argument('result')
    p.add_argument('--case', default=None)
    p.set_defaults(func=cmd_selfcheck)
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
    except Exception as exc:  # defensive: never leak a traceback to the caller
        print(json.dumps({'code': 2, 'error': 'unexpected %s: %s' % (type(exc).__name__, str(exc)[:200])}, ensure_ascii=False, indent=2))
        return 2


if __name__ == '__main__':
    sys.exit(main())
