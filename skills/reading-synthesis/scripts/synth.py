#!/usr/bin/env python3
"""reading-synthesis command line toolkit (offline, deterministic, stdlib only)."""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from rs_io import load_all
from rs_synth import (run_pipeline, resolve_columns, parse_contract_fields, build_update_lineage,
                      build_spotcheck, SKILL_NAME, SKILL_VERSION)
from rs_verify import verify_result, verify_paths

SKILL_DIR = HERE.parent
ASSETS_DIR = SKILL_DIR / 'assets'
DEMO_WO = ASSETS_DIR / 'demo' / 'workorder.json'


def _write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def _md(s, limit=120):
    t = str(s if s is not None else '').replace('|', '\\|').replace('\n', ' ').strip()
    return (t[:limit - 1] + '...') if len(t) > limit else t


def _cell_md(c, limit=90):
    if not c or c.get('status') != 'reported':
        return '_unreported_'
    if c.get('canonical_field') == 'value' and c.get('normalized_value') is not None:
        txt = f"{c.get('value')} {c.get('unit') or ''}".strip()
        if c.get('normalized_unit') and c.get('normalized_unit') != c.get('unit'):
            txt += f" (norm {c.get('normalized_value')} {c.get('normalized_unit')})"
        return _md(txt, limit)
    if c.get('normalized_value') is not None:
        return _md(f"{c.get('normalized_value')} {c.get('normalized_unit') or ''}".strip(), limit)
    v = c.get('value')
    txt = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True)
    return _md(txt, limit)


def summarize_result(res):
    comp = res.get('comparability') or {}
    syn = res.get('synthesis') or {}
    groups = comp.get('groups') or []
    return {
        'case_id': res.get('case_id'), 'status': res.get('status'), 'status_reason': res.get('status_reason'),
        'documents': len((res.get('comparison_matrix') or {}).get('rows') or []),
        'matrix': (res.get('comparison_matrix') or {}).get('summary'),
        'poolable_groups': [{'group_id': g.get('group_id'), 'members': g.get('members'),
                             'pooled': [{'pooled_id': p.get('pooled_id'), 'metric': p.get('metric'),
                                         'mean': p.get('mean'), 'unit': p.get('unit'), 'n': p.get('n')}
                                        for p in g.get('pooled') or []]} for g in groups],
        'excluded_duplicates': [{'canonical': d.get('canonical'), 'duplicate': d.get('duplicate'),
                                 'discrepancy': d.get('discrepancy')} for d in comp.get('excluded') or []],
        'not_pooled': [n.get('source_document_id') for n in comp.get('not_pooled') or []],
        'topics': [{'topic': t.get('topic'), 'relation': t.get('relation'), 'members': t.get('members')}
                   for t in (res.get('conclusion_alignment') or {}).get('topics') or []],
        'conflicts': [{'conflict_id': c.get('conflict_id'), 'type': c.get('type'), 'topic': c.get('topic'),
                       'attributed': c.get('attributed'),
                       'attributions': [a.get('dimension') for a in c.get('attributions') or []]}
                      for c in res.get('conflicts') or []],
        'evidence_count': len(res.get('evidence') or []),
        'unreported_count': len(res.get('unreported') or []),
        'uncertainty_count': len(res.get('uncertainty') or []),
        'human_review_count': len(res.get('human_review') or []),
        'quantitative_synthesis_performed': (syn.get('quantitative_synthesis') or {}).get('performed'),
        'multi_document_comparison': res.get('multi_document_comparison'),
        'coverage': (res.get('coverage') or {}).get('overall'),
        'divergences': (res.get('divergences') or {}).get('summary'),
        'update_lineage': ({k: (res.get('update_lineage') or {}).get(k)
                            for k in ('summary', 'added_documents', 'removed_documents', 'changed_documents',
                                      'unchanged_documents')} if res.get('update_lineage') else None),
    }


def failure_result(workorder_path, err):
    stem = Path(workorder_path).stem if workorder_path else 'unknown'
    return {
        'skill': {'name': SKILL_NAME, 'version': SKILL_VERSION},
        'generated_by': 'reading-synthesis scripts/synth.py (offline, deterministic, Python standard library only)',
        'case_id': stem, 'status': 'failed', 'status_reason': f'pipeline could not run: {err}',
        'task_summary': '', 'error': str(err),
        'comparison_matrix': {'columns': [], 'column_specs': [], 'rows': [],
                              'summary': {'n_documents': 0, 'n_columns': 0, 'n_cells': 0, 'n_reported': 0,
                                          'n_unreported': 0, 'invariant_ok': True}},
        'comparability': {'tolerances': {}, 'pairs': [], 'groups': [], 'excluded': [], 'not_pooled': [],
                          'comparable_clusters': [], 'summary': {}},
        'conclusion_alignment': {'topics': [], 'version_checks': [], 'conflicts': []},
        'conflicts': [],
        'synthesis': {'claims_from_papers': [], 'cross_document_inferences': [],
                      'quantitative_synthesis': {'performed': False, 'pooled': [], 'not_pooled': [], 'rule': ''},
                      'not_supported': []},
        'evidence': [], 'unreported': [],
        'uncertainty': [{'kind': 'pipeline_error', 'detail': str(err)}],
        'human_review': [{'id': 'HR01', 'priority': 'high', 'item': 'Pipeline failed', 'reason': str(err),
                          'where': {}, 'suggested_action': 'check workorder/corpus paths and JSON syntax, then rerun'}],
        'change_records': [{'step': 'run', 'detail': f'failed: {err}'}], 'contract_gaps': [],
        'coverage': {'note': 'not available for a failed run', 'overall': {}, 'documents': {}, 'field_groups': {},
                     'per_document': {}, 'topics': {}, 'missing': {}},
        'divergences': {'note': 'not available for a failed run', 'items': [], 'summary': {'n_items': 0}},
        'multi_document_comparison': {'performed': False, 'document_count': 0,
                                      'note': 'pipeline failed before comparison'},
        'verification': {'embedded_checks': [], 'note': 'not available for a failed run'}}


def render_matrix_md(res):
    m = res.get('comparison_matrix') or {}
    comp = res.get('comparability') or {}
    summ = m.get('summary') or {}
    lines = ['# Comparison matrix and synthesis summary', '',
             f"- Case: `{res.get('case_id')}`",
             f"- Status: `{res.get('status')}` - {res.get('status_reason')}",
             f"- Matrix: {summ.get('n_documents')} documents x {summ.get('n_columns')} columns = {summ.get('n_cells')} cells "
             f"({summ.get('n_reported')} reported, {summ.get('n_unreported')} unreported; invariant_ok={summ.get('invariant_ok')})",
             '', '## Matrix', '']
    cols = m.get('columns') or []
    lines.append('| source_document_id | ' + ' | '.join(cols) + ' |')
    lines.append('|' + '---|' * (len(cols) + 1))
    for r in m.get('rows') or []:
        label = r.get('source_document_id') + (' (duplicate version)' if r.get('role') == 'version_duplicate' else '')
        cells = r.get('cells') or {}
        lines.append('| ' + _md(label, 44) + ' | ' + ' | '.join(_cell_md(cells.get(c)) for c in cols) + ' |')
    lines += ['', 'Unreported cells are shown as `_unreported_` and listed in `result.json` under `unreported`; no value is imputed.', '',
              '## Comparability and pooling', '']
    for g in comp.get('groups') or []:
        for p in g.get('pooled') or []:
            lines.append(f"- **{p['pooled_id']}** group {g['group_id']} ({', '.join(g['members'])}): {p['metric']} mean = "
                         f"{p['mean']} {p['unit']} (n={p['n']}, range {p['min']} to {p['max']})")
        if g.get('caveats'):
            lines.append(f"  - caveats: {'; '.join(g['caveats'])}")
    for n in comp.get('not_pooled') or []:
        sts = sorted({r['status'] for r in n.get('reasons') or []})
        blk = sorted({x for r in n.get('reasons') or [] for x in r.get('blocking') or []})
        lines.append(f"- Not pooled: {n['source_document_id']} (pair statuses: {', '.join(sts) or 'n/a'}; blocking: {', '.join(blk) or 'none'})")
    for d in comp.get('excluded') or []:
        lines.append(f"- Duplicate study: {d['duplicate']} -> canonical {d['canonical']} ({d['relation']}, discrepancy={d['discrepancy']})")
    lines += ['', '## Divergences (dimension-level)', '']
    dvs = (res.get('divergences') or {}).get('items') or []
    if not dvs:
        lines.append('- none recorded')
    for it in dvs:
        lines.append(f"- {it.get('divergence_id')} `{it.get('dimension')}` [{it.get('severity')}, {it.get('status')}] "
                     f"{', '.join(it.get('docs') or [])}: {it.get('detail')}")
    lines += ['', '## Conclusion alignment and conflicts', '']
    for t in (res.get('conclusion_alignment') or {}).get('topics') or []:
        lines.append(f"- Topic `{t['topic']}`: {t['relation']} ({', '.join(t.get('members') or [])})")
    for c in res.get('conflicts') or []:
        attrs = ', '.join(a.get('dimension') for a in c.get('attributions') or [])
        lines.append(f"- {c.get('conflict_id')} {c.get('type')} [{c.get('topic')}] attributed={c.get('attributed')} "
                     f"({attrs}): {c.get('explanation')}")
    cov = res.get('coverage') or {}
    ov = cov.get('overall') or {}
    if ov:
        lines += ['', '## Coverage', '',
                  f"- Documents: {ov.get('n_documents')} (usable {(cov.get('documents') or {}).get('usable')}, "
                  f"active {(cov.get('documents') or {}).get('active')})",
                  f"- Cells reported: {ov.get('n_reported_cells')}/{ov.get('n_cells')} (ratio {ov.get('reported_cell_ratio')})",
                  f"- Topics: {ov.get('n_topics')} (multi-study {ov.get('n_multi_study_topics')}, "
                  f"single-study {ov.get('n_single_study_topics')})",
                  f"- Field groups covered: {ov.get('n_groups_covered')}/{ov.get('n_groups_total')}; without any report: "
                  f"{', '.join(ov.get('groups_without_any_report') or []) or 'none'}"]
        for gid, g in (cov.get('field_groups') or {}).items():
            lines.append(f"  - {gid}: documents {g.get('n_documents_reporting')}/{ov.get('n_documents')}, "
                         f"cells {g.get('n_reported_cells')}/{g.get('n_total_cells')}")
    lines += ['', '## Human review checklist', '']
    for h in res.get('human_review') or []:
        lines.append(f"- [{h['priority']}] {h['id']} {h['item']}")
    return '\n'.join(lines) + '\n'


def render_evidence_md(res):
    lines = ['# Evidence cards', '',
             'Each quote is a verbatim substring of the cited paragraph; char_start/char_end index the paragraph text.', '']
    docs = (res.get('inputs') or {}).get('documents') or []
    by_doc = {}
    for e in res.get('evidence') or []:
        by_doc.setdefault(e.get('source_document_id'), []).append(e)
    for d in docs:
        lines += [f"## {d.get('source_document_id')}", '', f"- Title: {d.get('title')}",
                  f"- Study: {d.get('study_id')}, version: {d.get('version')}, paragraphs: {d.get('paragraph_count')}, "
                  f"page locators: {d.get('page_locator_count', 0)}", '',
                  '| evidence_id | paragraph_id | page | char span | fields | quote |', '|---|---|---|---|---|---|']
        for e in by_doc.get(d.get('source_document_id'), []):
            pg = e.get('page') if e.get('page') is not None else '-'
            lines.append(f"| {e.get('evidence_id')} | {e.get('paragraph_id')} | {pg} | {e.get('char_start')}-{e.get('char_end')} | "
                         f"{', '.join(e.get('fields') or [])} | {_md(e.get('quote'), 160)} |")
        lines.append('')
    return '\n'.join(lines) + '\n'


def _write_outputs(outdir, res):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    _write_json(outdir / 'result.json', res)
    (outdir / 'comparison_matrix.md').write_text(render_matrix_md(res), encoding='utf-8', newline='\n')
    (outdir / 'evidence_cards.md').write_text(render_evidence_md(res), encoding='utf-8', newline='\n')


def cmd_inspect(args):
    wo, docs, meta = load_all(args.workorder, corpus_dir=args.corpus, extra_dir=args.extra_dir)
    specs = resolve_columns(wo)
    out = {'case_id': wo.get('case_id'), 'task': wo.get('task_text'), 'requested_fields': wo.get('requested_fields'),
           'matrix_columns': [{'name': s['name'], 'canonical_field': s['canonical_field'], 'kind': s['kind']} for s in specs],
           'output_contract_fields': parse_contract_fields(wo.get('output_contract')),
           'exchange_rates': wo.get('exchange_rates'), 'tolerances': wo.get('tolerances'),
           'documents': [{'source_document_id': d['source_document_id'], 'title': d.get('title'),
                          'study_id': d.get('study_id'), 'version': d.get('version'),
                          'paragraph_count': len(d.get('paragraphs') or []), 'needs_text': bool(d.get('needs_text')),
                          'page_locator_count': sum(1 for p in (d.get('paragraphs') or []) if p.get('page') is not None),
                          'garbled': bool(d.get('garbled')),
                          'paragraph_ids': [p['paragraph_id'] for p in (d.get('paragraphs') or [])][:60],
                          'notes': d.get('notes', [])} for d in docs],
           'corpus_warnings': meta.get('warnings'), 'missing_documents': meta.get('missing')}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    outdir = Path(args.outdir)
    try:
        res = run_pipeline(args.workorder, corpus_dir=args.corpus, annotations_path=args.annotations,
                           extra_dir=args.extra_dir)
    except Exception as exc:  # noqa: BLE001
        res = failure_result(args.workorder, exc)
    _write_outputs(outdir, res)
    out = summarize_result(res)
    out['files'] = {'result': 'result.json', 'matrix_md': 'comparison_matrix.md', 'evidence_md': 'evidence_cards.md'}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    rep = verify_paths(args.workorder, args.result, corpus_dir=args.corpus, annotations_path=args.annotations)
    out_path = Path(args.out) if args.out else Path(args.result).resolve().parent / 'verification.json'
    _write_json(out_path, rep)
    print(json.dumps({'ok': rep['ok'], 'n_checks': rep['n_checks'], 'n_failed': rep['n_failed'],
                      'failed': rep['failed'], 'report': out_path.name}, ensure_ascii=False, indent=2))
    return 0 if rep['ok'] else 1


def cmd_demo(args):
    outdir = Path(args.outdir) if args.outdir else Path(tempfile.mkdtemp(prefix='rs-demo-'))
    res = run_pipeline(str(DEMO_WO))
    _write_outputs(outdir, res)
    wo, docs, _meta = load_all(str(DEMO_WO))
    rep = verify_result(res, wo, docs)
    _write_json(outdir / 'verification.json', rep)
    out = summarize_result(res)
    out['verification'] = {'ok': rep['ok'], 'n_checks': rep['n_checks'], 'failed': rep['failed']}
    out['outdir'] = str(outdir)
    out['note'] = 'Synthetic demo corpus bundled with the skill; not an official case.'
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if rep['ok'] else 1


def _naive_baseline(docs):
    rows = []
    for d in docs:
        text = ' '.join(p['text'] for p in d.get('paragraphs') or [])
        m = re.search(r'(\d+(?:\.\d+)?)\s*%', text)
        rows.append({'source_document_id': d['source_document_id'], 'value': float(m.group(1)) if m else None,
                     'has_locator': False, 'unit_checked': False})
    vals = [r['value'] for r in rows if r['value'] is not None]
    return {'documents_read': len(docs), 'values': rows,
            'pooled_docs': [r['source_document_id'] for r in rows if r['value'] is not None],
            'pooled_mean_percent': round(sum(vals) / len(vals), 4) if vals else None,
            'evidence_locators': 0, 'conflicts_flagged': 0, 'noncomparable_excluded': 0,
            'version_duplicates_excluded': 0, 'unreported_cells_listed': 0,
            'quantitative_synthesis_performed': bool(vals)}


def cmd_compare(args):
    wo, docs, _meta = load_all(str(DEMO_WO))
    res = run_pipeline(str(DEMO_WO))
    naive = _naive_baseline(docs)
    comp = res['comparability']
    pooled = [p for g in comp['groups'] for p in g['pooled']]
    perc = next((p for p in pooled if p['metric_family'] == 'removal_efficiency'), None)
    rate = next((p for p in pooled if p['metric_family'] == 'rate_constant'), None)
    first_members = [m['source_document_id'] for g in comp['groups'] if g['pooled'] for m in g['pooled'][0]['members']]
    skill = {'documents_read': len(docs), 'pooled_docs': first_members,
             'pooled_mean_percent': perc['mean'] if perc else None,
             'rate_constant_mean_min^-1': rate['mean'] if rate else None,
             'evidence_locators': len(res['evidence']),
             'conflicts_flagged': len(res['conflicts']),
             'noncomparable_excluded': len(comp['not_pooled']),
             'version_duplicates_excluded': len(comp['excluded']),
             'unreported_cells_listed': len(res['unreported']),
             'quantitative_synthesis_performed': res['synthesis']['quantitative_synthesis']['performed'],
             'status': res['status'], 'matrix_invariant_ok': res['comparison_matrix']['summary']['invariant_ok'],
             'pooling_rule': 'pooled only inside the aligned group where task, material, target, metric family+term, unit, dataset and reported conditions match'}
    out = {'note': ('Synthetic demo only: the naive baseline reads the first percentage in each document and pools all '
                    'documents; the skill run uses the full traceable pipeline.'),
           'naive': naive, 'skill': skill}
    if args.out:
        _write_json(args.out, out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_update(args):
    outdir = Path(args.outdir)
    try:
        prev = json.loads(Path(args.previous).read_text(encoding='utf-8-sig'))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({'status': 'failed', 'error': f'cannot read previous result: {exc}'}, ensure_ascii=False))
        return 1
    try:
        res = run_pipeline(args.workorder, corpus_dir=args.corpus, annotations_path=args.annotations,
                           extra_dir=args.extra_dir)
    except Exception as exc:  # noqa: BLE001
        res = failure_result(args.workorder, exc)
    lineage = build_update_lineage(prev, res)
    res['update_lineage'] = lineage
    for m in (res.get('contract_mapping') or {}).get('mapped') or []:
        if m.get('canonical') == 'update_lineage':
            res[m['contract_field']] = lineage
    res['change_records'] = [{'step': 'update_from_previous', 'detail': lineage['summary']}] + list(
        res.get('change_records') or [])
    _write_outputs(outdir, res)
    out = summarize_result(res)
    out['files'] = {'result': 'result.json', 'matrix_md': 'comparison_matrix.md', 'evidence_md': 'evidence_cards.md'}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_spotcheck(args):
    wo, docs, _meta = load_all(args.workorder, corpus_dir=args.corpus)
    try:
        res = json.loads(Path(args.result).read_text(encoding='utf-8-sig'))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({'ok': False, 'error': f'cannot read result: {exc}'}, ensure_ascii=False))
        return 1
    rep = build_spotcheck(res, docs, n=args.n, seed=args.seed)
    out_path = Path(args.out) if args.out else Path(args.result).resolve().parent / 'spotcheck.json'
    _write_json(out_path, rep)
    print(json.dumps({'ok': rep['ok'], 'n_sampled': rep['n_sampled'], 'n_candidates': rep['n_candidates'],
                      'seed': rep['seed'], 'report': out_path.name}, ensure_ascii=False, indent=2))
    return 0 if rep['ok'] else 1


def build_parser():
    p = argparse.ArgumentParser(prog='synth.py',
                                description='reading-synthesis: traceable multi-paper comparison and synthesis (offline stdlib)')
    p.add_argument('--version', action='version', version=f'{SKILL_NAME} {SKILL_VERSION}')
    sub = p.add_subparsers(dest='cmd')
    s = sub.add_parser('inspect', help='inspect a workorder and corpus without writing results')
    s.add_argument('workorder')
    s.add_argument('--corpus')
    s.add_argument('--extra-dir')
    s = sub.add_parser('run', help='run the full pipeline and write result.json + markdown deliverables')
    s.add_argument('workorder')
    s.add_argument('outdir')
    s.add_argument('--corpus')
    s.add_argument('--annotations')
    s.add_argument('--extra-dir')
    s = sub.add_parser('verify', help='independently verify a result.json against the workorder/corpus')
    s.add_argument('workorder')
    s.add_argument('result')
    s.add_argument('--corpus')
    s.add_argument('--annotations')
    s.add_argument('--out')
    s = sub.add_parser('update', help='rerun after adding/changing documents and record the lineage against a previous result')
    s.add_argument('previous')
    s.add_argument('workorder')
    s.add_argument('outdir')
    s.add_argument('--corpus')
    s.add_argument('--annotations')
    s.add_argument('--extra-dir')
    s = sub.add_parser('spotcheck', help='deterministic trial sample of reported cells with paragraph text for manual checking')
    s.add_argument('workorder')
    s.add_argument('result')
    s.add_argument('--corpus')
    s.add_argument('-n', type=int, default=5)
    s.add_argument('--seed', type=int, default=0)
    s.add_argument('--out')
    s = sub.add_parser('demo', help='run the bundled synthetic demo and verify it')
    s.add_argument('outdir', nargs='?')
    s = sub.add_parser('compare', help='naive baseline vs skill on the synthetic demo')
    s.add_argument('--out')
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd == 'inspect':
            return cmd_inspect(args)
        if args.cmd == 'run':
            return cmd_run(args)
        if args.cmd == 'verify':
            return cmd_verify(args)
        if args.cmd == 'update':
            return cmd_update(args)
        if args.cmd == 'spotcheck':
            return cmd_spotcheck(args)
        if args.cmd == 'demo':
            return cmd_demo(args)
        if args.cmd == 'compare':
            return cmd_compare(args)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({'status': 'failed', 'error': str(exc)}, ensure_ascii=False))
        return 2
    parser.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
