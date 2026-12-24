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

from rs_io import load_all, parse_contract_field_names, extract_task_md_contract
from rs_synth import (run_pipeline, resolve_columns, parse_contract_fields, build_update_lineage,
                      build_spotcheck, SKILL_NAME, SKILL_VERSION)
from rs_verify import verify_result, verify_paths

SKILL_DIR = HERE.parent
ASSETS_DIR = SKILL_DIR / 'assets'
DEMO_WO = ASSETS_DIR / 'demo' / 'workorder.json'
DEFAULT_INPUT = Path('/input')
DEFAULT_OUTPUT = Path('/app/output')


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


def _short(v, limit=100):
    t = str(v if v is not None else '').replace('\n', ' ')
    return (t[:limit - 1] + '...') if len(t) > limit else t


def _verify_cells(res):
    """Compact list of the high-risk cells per document so the caller can eyeball-check them quickly."""
    rows = ((res.get('comparison_matrix') or {}).get('rows')) or []
    risk = ('material', 'target', 'value', 'condition_ph', 'condition_time', 'direction', 'baseline', 'dataset')
    out = []
    for r in rows:
        picks, seen = [], set()
        for col, cell in (r.get('cells') or {}).items():
            if not isinstance(cell, dict):
                continue
            cf = cell.get('canonical_field') or col
            if cf not in risk or cf in seen or cell.get('status') != 'reported':
                continue
            seen.add(cf)
            if cf == 'value':
                txt = f"{cell.get('value')} {cell.get('unit') or ''} [{cell.get('metric') or ''}]"
                if cell.get('normalized_value') is not None and cell.get('normalized_unit') != cell.get('unit'):
                    txt += f" -> {cell.get('normalized_value')} {cell.get('normalized_unit')}"
            else:
                txt = cell.get('value')
                if isinstance(txt, str) and cell.get('canonical') and cf in ('material', 'target', 'baseline'):
                    txt = f"{txt} ({cell.get('canonical')})"
            picks.append({'column': col, 'value': _short(txt, 90), 'paragraph_id': cell.get('paragraph_id'),
                          'page': cell.get('page'), 'quote': _short(cell.get('quote'), 100),
                          'evidence_id': cell.get('evidence_id')})
        out.append({'source_document_id': r.get('source_document_id'), 'cells': picks})
    return out


def _curation_hints(res):
    """Tell the caller which cells to double-check and how to feed curated annotations back."""
    rows = ((res.get('comparison_matrix') or {}).get('rows')) or []
    core_cols = ('question', 'task', 'material', 'target', 'metric', 'value', 'unit', 'conditions')
    need_core, need_other = [], []
    for r in rows:
        cells = r.get('cells') or {}
        missing = [c for c, cell in cells.items() if (cell or {}).get('status') != 'reported']
        if not missing:
            continue
        if any(c in core_cols for c in missing):
            need_core.append({'source_document_id': r.get('source_document_id'), 'unreported_columns': missing})
        else:
            need_other.append(r.get('source_document_id'))
    return {
        'rule_layer_note': ('Rule extraction is the first pass. It can miss paraphrased, table-only or non-English '
                            'values AND it can pick the wrong primary cell (background material/pollutant from the '
                            'introduction, a comparator value, a heading instead of the conclusion). Every miss stays '
                            'unreported (never imputed). Check top_cells_to_verify against the source paragraphs, then '
                            'override wrong or missing important cells with curated annotations.'),
        'what_to_check_first': [
            'material and target: the catalyst/pollutant actually studied in this paper, not background mentions '
            'from the introduction (examples: "such as TiO2, ZnO ...", "compared with commercial TiO2 P25")',
            'value + unit: the main efficiency/removal/degradation value for this paper\'s own material, not a '
            'comparator/baseline value in the same sentence',
            'conditions (pH, temperature, concentration, dosage, time, light source) and dataset/medium',
            'direction and findings: the real conclusion sentence, not a section heading or a background sentence',
        ],
        'top_cells_to_verify': _verify_cells(res),
        'documents_missing_core_cells': need_core,
        'documents_with_only_optional_gaps': need_other,
        'annotations_file_hint': '/app/work/annotations.json',
        'rerun_command_hint': 'python -B -X utf8 /skills/weekly-skill/scripts/synth.py auto',
        'annotation_schema': {
            'container': 'JSON list, or {"cells": [...]} / {"annotations": [...]}',
            'item_fields': ['source_document_id', 'paragraph_id', 'field', 'value', 'unit', 'quote'],
            'rules': ['quote must be a verbatim substring of that paragraph (copy it exactly)',
                      'field is a canonical field name from references/fields.md (question, task, material, target, '
                      'metric, value, unit, conditions, dataset, method, baseline, direction, findings, limitations, '
                      'budget, condition_ph, condition_temperature, condition_concentration, condition_dosage, '
                      'condition_time, condition_energy)',
                      'curated cells override rule cells; rejected items are listed in annotations_rejected with reasons'],
            'example': {'source_document_id': 'doc-a', 'paragraph_id': 'p003', 'field': 'value', 'value': 92.5,
                        'unit': '%', 'quote': 'achieved 92.5% degradation of methylene blue within 60 min'},
        },
    }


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
        'consensus_topics': [c.get('topic') for c in (res.get('cross_document_summary') or {}).get('consensus') or []],
        'disagreement_ids': [d.get('conflict_id') for d in (res.get('cross_document_summary') or {}).get('disagreements') or []],
        'gaps_count': len((res.get('cross_document_summary') or {}).get('gaps') or []),
        'open_questions': [{k: q.get(k) for k in ('question', 'why_open', 'status', 'is_uncertain')}
                           for q in (res.get('cross_document_summary') or {}).get('open_questions') or []],
        'confidence': ((res.get('cross_document_summary') or {}).get('confidence') or {}).get('level'),
        'update_lineage': ({k: (res.get('update_lineage') or {}).get(k)
                            for k in ('summary', 'added_documents', 'removed_documents', 'changed_documents',
                                      'unchanged_documents')} if res.get('update_lineage') else None),
        'annotations_applied': len(((res.get('inputs') or {}).get('annotations_applied') or [])),
        'annotations_rejected': len(((res.get('inputs') or {}).get('annotations_rejected') or [])),
        'curation': _curation_hints(res),
    }


def failure_result(workorder_path, err, task_text=None, case_id=None):
    stem = Path(workorder_path).stem if workorder_path else 'unknown'
    fields = extract_task_md_contract(task_text or '').get('fields') or []
    cid = case_id
    if not cid and task_text:
        cid = extract_task_md_contract(task_text).get('case_id')
    if not cid:
        cid = stem
    res = {
        'skill': {'name': SKILL_NAME, 'version': SKILL_VERSION},
        'generated_by': 'reading-synthesis scripts/synth.py (offline, deterministic, Python standard library only)',
        'case_id': cid, 'status': 'failed', 'status_reason': f'pipeline could not run: {err}',
        'task_summary': (task_text or '').strip()[:4000], 'error': str(err),
        'inputs': {'workorder': Path(workorder_path).name if workorder_path else None,
                   'documents': [], 'requested_fields': [], 'matrix_columns': [], 'exchange_rates': {},
                   'tolerances': {}, 'corpus_warnings': [], 'missing_documents': [],
                   'annotations_applied': [], 'annotations_rejected': [],
                   'task_md': ({'file': 'task.md', 'excerpt': (task_text or '')[:1500],
                                'contract_fields_found': fields} if task_text else None)},
        'field_definitions': {},
        'comparison_matrix': {'columns': [], 'column_specs': [], 'rows': [],
                              'summary': {'n_documents': 0, 'n_columns': 0, 'n_cells': 0, 'n_reported': 0,
                                          'n_unreported': 0, 'invariant_ok': True}},
        'comparability': {'tolerances': {}, 'pairs': [], 'groups': [], 'excluded': [], 'not_pooled': [],
                          'comparable_clusters': [], 'summary': {'n_documents': 0, 'n_poolable_groups': 0,
                                                                  'n_pooled_metrics': 0, 'pair_status_counts': {}}},
        'conclusion_alignment': {'topics': [], 'version_checks': [], 'conflicts': []},
        'conflicts': [],
        'synthesis': {'claims_from_papers': [], 'cross_document_inferences': [],
                      'quantitative_synthesis': {'performed': False, 'pooled': [], 'not_pooled': [], 'rule': ''},
                      'not_supported': []},
        'evidence': [], 'unreported': [],
        'uncertainty': [{'kind': 'pipeline_error', 'detail': str(err)}],
        'human_review': [{'id': 'HR01', 'priority': 'high', 'item': 'Pipeline failed', 'reason': str(err),
                          'where': {}, 'suggested_action': 'check workorder/corpus paths and JSON syntax, then rerun'}],
        'change_records': [{'step': 'run', 'detail': f'failed: {err}'}],
        'annotations_rejected': [], 'update_lineage': None,
        'coverage': {'note': 'not available for a failed run', 'overall': {}, 'documents': {}, 'field_groups': {},
                     'per_document': {}, 'topics': {}, 'missing': {}},
        'divergences': {'note': 'not available for a failed run', 'items': [], 'summary': {'n_items': 0}},
        'cross_document_summary': {
            'note': 'not available for a failed run',
            'consensus': [], 'disagreements': [],
            'gaps': [{'kind': 'pipeline_error', 'detail': str(err), 'documents': [], 'evidence_refs': []}],
            'open_questions': [],
            'confidence': {'level': 'low', 'basis': {'status': 'failed'}, 'note': 'failed run: no synthesis was possible'}},
        'multi_document_comparison': {'performed': False, 'document_count': 0,
                                      'note': 'pipeline failed before comparison'},
        'verification': {'embedded_checks': [], 'note': 'not available for a failed run'}}
    gap_list = []
    for f in fields:
        res[f] = None
        gap_list.append({'contract_field': f,
                         'reason': 'pipeline failed before this output_contract field could be produced; value left null'})
    res['contract_gaps'] = gap_list
    res['contract_mapping'] = {'mapped': [], 'gaps': gap_list, 'contract_fields': fields}
    for f in ('case_id', 'status'):
        res.setdefault(f, None)
    return res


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


def render_report_md(res):
    cds = res.get('cross_document_summary') or {}
    cov = res.get('coverage') or {}
    ov = cov.get('overall') or {}
    m = res.get('comparison_matrix') or {}
    lines = ['# Multi-document synthesis report', '',
             f"- Case: `{res.get('case_id')}`",
             f"- Status: `{res.get('status')}` - {res.get('status_reason')}",
             f"- Document overview: {ov.get('n_documents', 0)} document(s); cells reported {ov.get('n_reported_cells', 0)}/{ov.get('n_cells', 0)} "
             f"(ratio {ov.get('reported_cell_ratio', 0)}); topics {ov.get('n_topics', 0)}; field groups covered "
             f"{ov.get('n_groups_covered', 0)}/{ov.get('n_groups_total', 0)}",
             '', '## 1. Scope and task', '',
             (res.get('task_summary') or '').strip()[:1500] or '_no task text was supplied_', '',
             '## 2. Documents compared', '']
    if not m.get('rows'):
        lines.append('- no documents were loaded')
    for r in m.get('rows') or []:
        cells = r.get('cells') or {}
        role = r.get('role') or 'primary'
        lines.append(f"- `{r.get('source_document_id')}` ({role}): material={_cell_md(cells.get('material'), 40)}; "
                     f"target={_cell_md(cells.get('target'), 30)}; value={_cell_md(cells.get('value'), 70)}; "
                     f"direction={_cell_md(cells.get('direction'), 30)}")
    lines += ['', '## 3. Cross-document consensus', '']
    if not cds.get('consensus'):
        lines.append('- no topic has the same conclusion direction in two or more independent studies')
    for it in cds.get('consensus') or []:
        docs_txt = ', '.join(it.get('documents') or [])
        lines.append(f"- Topic `{it.get('topic')}` [{it.get('relation')}] across {docs_txt}: {it.get('statement')}")
        lines.append(f"  - qualifier: {it.get('qualifier')}")
        for q in it.get('evidence') or []:
            pg = f" p.{q.get('page')}" if q.get('page') is not None else ''
            lines.append(f"  - [{q.get('source_document_id')} {q.get('paragraph_id')}{pg}] ({q.get('polarity')}/{q.get('strength')}) "
                         f"\"{_md(q.get('quote'), 200)}\" [{q.get('evidence_id')}]")
    lines += ['', '## 4. Disagreements and conflict attribution', '']
    if not cds.get('disagreements'):
        lines.append('- no conflicting conclusions or versions were detected')
    for it in cds.get('disagreements') or []:
        lines.append(f"- {it.get('conflict_id')} ({it.get('type')}) topic `{it.get('topic')}` attributed={it.get('attributed')} "
                     f"dimensions={', '.join(it.get('attribution_dimensions') or []) or 'none'}: {it.get('statement')}")
        for q in it.get('juxtaposed_evidence') or []:
            pg = f" p.{q.get('page')}" if q.get('page') is not None else ''
            side = f"{q.get('polarity')}/{q.get('strength')}" if q.get('polarity') else 'evidence'
            lines.append(f"  - {side} [{q.get('source_document_id')} {q.get('paragraph_id')}{pg}]: "
                         f"\"{_md(q.get('quote'), 200)}\" [{q.get('evidence_id')}]")
        for a in it.get('attributions') or []:
            lines.append(f"  - attribution `{a.get('dimension')}`: {_md(a.get('detail'), 240)}")
    lines += ['', '## 5. Gaps, uncertainty and human review', '']
    for g in cds.get('gaps') or []:
        docs_txt = f" ({', '.join(g.get('documents') or [])})" if g.get('documents') else ''
        lines.append(f"- gap [{g.get('kind')}]: {_md(g.get('detail'), 240)}{docs_txt}")
    if not cds.get('gaps'):
        lines.append('- no coverage or comparability gaps were recorded')
    lines += ['', '### Open questions (explicitly uncertain)', '']
    if not cds.get('open_questions'):
        lines.append('- none')
    for q in cds.get('open_questions') or []:
        lines.append(f"- [{q.get('status') or 'insufficient_evidence'}, is_uncertain=true] {q.get('question')} - {_md(q.get('why_open'), 200)}")
    conf = cds.get('confidence') or {}
    lines += ['', f"Synthesis confidence (heuristic): `{conf.get('level')}` - {conf.get('note', '')}",
              '', '### Human review checklist', '']
    for h in res.get('human_review') or []:
        lines.append(f"- [{h.get('priority')}] {h.get('id')} {h.get('item')} ({h.get('reason')})")
    ver = res.get('verification') or {}
    if ver:
        lines += ['', '### Verification', '',
                  f"- embedded checks: {', '.join(ver.get('embedded_checks') or [])}",
                  f"- independent report: {ver.get('report', 'verification.json')}"]
    return '\n'.join(lines) + '\n'


def _write_outputs(outdir, res):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    _write_json(outdir / 'result.json', res)
    (outdir / 'comparison_matrix.md').write_text(render_matrix_md(res), encoding='utf-8', newline='\n')
    (outdir / 'evidence_cards.md').write_text(render_evidence_md(res), encoding='utf-8', newline='\n')
    (outdir / 'report.md').write_text(render_report_md(res), encoding='utf-8', newline='\n')


WORKORDER_NAMES = ('comparison-workorder.json', 'comparison_workorder.json', 'case.json',
                   'workorder.json', 'input.json', 'task.json')
SKIP_DERIVE_STEMS = ('case', 'workorder', 'comparison-workorder', 'comparison_workorder', 'task',
                     'gold', 'readme', 'annotations')


def _discover_workorder(input_dir):
    d = Path(input_dir)
    if not d.is_dir():
        return None
    for name in WORKORDER_NAMES:
        cand = d / name
        if cand.is_file():
            return cand
    for pat in ('*workorder*.json', '*case*.json'):
        hits = sorted(p for p in d.glob(pat) if p.is_file())
        if hits:
            return hits[0]
    return None


def _read_task_text(input_dir):
    d = Path(input_dir)
    if not d.is_dir():
        return None, None
    for name in ('task.md', 'TASK.md', 'task.txt'):
        p = d / name
        if p.is_file():
            try:
                return p.name, p.read_text('utf-8-sig', errors='replace')
            except Exception:  # noqa: BLE001
                return p.name, ''
    return None, None


def _derive_workorder(input_dir, outdir):
    """Build a workorder from the input directory when no workorder/case file exists."""
    d = Path(input_dir)
    if not d.is_dir():
        return None
    _tname, task_text = _read_task_text(d)
    corpus_files = []
    for f in sorted(x for x in d.rglob('*') if x.is_file()):
        if f.suffix.lower() not in ('.json', '.jsonl', '.txt', '.md', '.markdown', '.tex', '.pdf'):
            continue
        if f.stem.lower() in SKIP_DERIVE_STEMS:
            continue
        parts = f.relative_to(d).parts[:-1]
        if any(part.startswith('.') or part.lower() in ('__pycache__', 'output', 'work', 'tmp') for part in parts):
            continue
        corpus_files.append(f)
    if not task_text and not corpus_files:
        return None
    info = extract_task_md_contract(task_text or '')
    cid = info.get('case_id')
    if not cid:
        cid = 'derived-' + d.name if d.name and d.name.lower() not in ('input', 'tmp') else 'derived-case'
    wo = {'case_id': cid,
          'task': (task_text or '').strip()[:4000] or 'Compare the supplied documents.',
          'corpus_dir': str(d.resolve()),
          'note': 'workorder derived automatically from task.md and the input directory because no workorder file was found'}
    if info.get('fields'):
        wo['output_contract'] = {f: 'required by task.md' for f in info['fields']}
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / 'workorder.derived.json'
    _write_json(path, wo)
    return path


def cmd_auto(args):
    outdir = Path(args.output or DEFAULT_OUTPUT)
    outdir.mkdir(parents=True, exist_ok=True)
    indir = Path(args.input or DEFAULT_INPUT)
    annotations = getattr(args, 'annotations', None)
    if annotations is None:
        for cand in (Path('/app/work/annotations.json'), indir / 'annotations.json', outdir / 'annotations.json'):
            if cand.is_file():
                annotations = str(cand)
                break
    explicit_input = getattr(args, 'input', None) is not None
    explicit_wo = getattr(args, 'workorder', None)
    wo_path = Path(explicit_wo) if explicit_wo else None
    corpus = getattr(args, 'corpus', None)
    extra = getattr(args, 'extra_dir', None)
    _tname, task_text = _read_task_text(indir)
    error = None
    if wo_path is None:
        wo_path = _discover_workorder(indir)
        if wo_path is None and not explicit_input:
            for alt_in in (Path('/app/work'), Path('/app/work/input')):
                if alt_in.is_dir() and _discover_workorder(alt_in) is not None:
                    indir = alt_in
                    wo_path = _discover_workorder(alt_in)
                    break
        if wo_path is None:
            _tname, task_text = _read_task_text(indir)
            wo_path = _derive_workorder(indir, outdir)
            if wo_path is None:
                error = f'no workorder ({"/".join(WORKORDER_NAMES[:3])}) and no task/corpus files found in {indir}'
                wo_path = Path(indir) / 'case.json'
    if error is None and not Path(wo_path).is_file():
        error = 'workorder not found: ' + Path(wo_path).name
    res = None
    if error is None:
        try:
            res = run_pipeline(str(wo_path), corpus_dir=corpus, annotations_path=annotations, extra_dir=extra)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            if not explicit_wo:
                alt = _derive_workorder(indir, outdir)
                if alt is not None and alt.resolve() != Path(wo_path).resolve():
                    try:
                        wo_path = alt
                        res = run_pipeline(str(wo_path), corpus_dir=corpus, annotations_path=annotations, extra_dir=extra)
                        error = None
                    except Exception as exc2:  # noqa: BLE001
                        error = str(exc2)
    if res is None:
        res = failure_result(str(wo_path), error or 'unknown error', task_text=task_text)
        _write_outputs(outdir, res)
        _write_json(outdir / 'verification.json', {'ok': False, 'error': error, 'checks': [],
                                                   'n_checks': 0, 'n_failed': 0})
        out = summarize_result(res)
        out['files'] = {'result': 'result.json', 'matrix_md': 'comparison_matrix.md',
                        'evidence_md': 'evidence_cards.md', 'report_md': 'report.md',
                        'verification': 'verification.json'}
        out['workorder_used'] = Path(wo_path).name
        out['verification_ok'] = False
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    rep, sp = None, None
    try:
        wo, docs, _meta = load_all(str(wo_path), corpus_dir=corpus, extra_dir=extra)
        rep = verify_result(res, wo, docs, annotations_path=annotations)
        sp = build_spotcheck(res, docs, n=getattr(args, 'spot_n', 5), seed=getattr(args, 'seed', 0))
        res['verification'] = {'ok': rep['ok'], 'n_checks': rep['n_checks'], 'n_failed': rep['n_failed'],
                               'failed': rep['failed'], 'report': 'verification.json',
                               'spotcheck': {'ok': sp['ok'], 'n_sampled': sp['n_sampled'],
                                             'seed': sp['seed'], 'report': 'spotcheck.json'}}
    except Exception as exc:  # noqa: BLE001
        res.setdefault('verification', {})
        res['verification']['ok'] = False
        res['verification']['note'] = f'verification could not run: {exc}'
    _write_outputs(outdir, res)
    _write_json(outdir / 'verification.json', rep if rep is not None else (res.get('verification') or {'ok': False}))
    if sp is not None:
        _write_json(outdir / 'spotcheck.json', sp)
    out = summarize_result(res)
    out['files'] = {'result': 'result.json', 'matrix_md': 'comparison_matrix.md',
                    'evidence_md': 'evidence_cards.md', 'report_md': 'report.md',
                    'verification': 'verification.json'}
    if sp is not None:
        out['files']['spotcheck'] = 'spotcheck.json'
    out['workorder_used'] = Path(wo_path).name
    out['verification_ok'] = bool(rep and rep.get('ok'))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _inspect_wo_path(args):
    if getattr(args, 'workorder', None):
        return args.workorder
    indir = Path(getattr(args, 'input', None) or DEFAULT_INPUT)
    wo_path = _discover_workorder(indir)
    if wo_path is None:
        derived_dir = Path(tempfile.gettempdir()) / 'reading-synthesis-inspect'
        wo_path = _derive_workorder(indir, derived_dir)
    return str(wo_path) if wo_path is not None else None


def cmd_inspect(args):
    wo_arg = _inspect_wo_path(args)
    if not wo_arg:
        print(json.dumps({'error': 'no workorder found and no task/corpus files to derive one from',
                          'input': str(getattr(args, 'input', None) or DEFAULT_INPUT)}, ensure_ascii=False))
        return 1
    wo, docs, meta = load_all(wo_arg, corpus_dir=args.corpus, extra_dir=args.extra_dir)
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
    outdir = Path(args.outdir or DEFAULT_OUTPUT)
    if not getattr(args, 'workorder', None):
        auto_args = argparse.Namespace(input=getattr(args, 'input', None) or str(DEFAULT_INPUT),
                                       output=str(outdir), workorder=None, corpus=args.corpus,
                                       annotations=args.annotations, extra_dir=args.extra_dir,
                                       spot_n=5, seed=0)
        return cmd_auto(auto_args)
    try:
        res = run_pipeline(args.workorder, corpus_dir=args.corpus, annotations_path=args.annotations,
                           extra_dir=args.extra_dir)
    except Exception as exc:  # noqa: BLE001
        res = failure_result(args.workorder, exc)
    _write_outputs(outdir, res)
    out = summarize_result(res)
    out['files'] = {'result': 'result.json', 'matrix_md': 'comparison_matrix.md',
                    'evidence_md': 'evidence_cards.md', 'report_md': 'report.md'}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    wo_arg = getattr(args, 'workorder', None) or _discover_workorder(Path(DEFAULT_INPUT))
    if not wo_arg:
        print(json.dumps({'ok': False, 'error': 'no workorder given and none found in the default input directory'},
                         ensure_ascii=False, indent=2))
        return 1
    res_arg = getattr(args, 'result', None) or str(DEFAULT_OUTPUT / 'result.json')
    rep = verify_paths(str(wo_arg), str(res_arg), corpus_dir=args.corpus, annotations_path=args.annotations)
    out_path = Path(args.out) if args.out else Path(res_arg).resolve().parent / 'verification.json'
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
    out['files'] = {'result': 'result.json', 'matrix_md': 'comparison_matrix.md',
                    'evidence_md': 'evidence_cards.md', 'report_md': 'report.md'}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_spotcheck(args):
    wo_arg = getattr(args, 'workorder', None) or _discover_workorder(Path(DEFAULT_INPUT))
    if not wo_arg:
        print(json.dumps({'ok': False, 'error': 'no workorder given and none found in the default input directory'},
                         ensure_ascii=False, indent=2))
        return 1
    res_arg = getattr(args, 'result', None) or str(DEFAULT_OUTPUT / 'result.json')
    wo, docs, _meta = load_all(str(wo_arg), corpus_dir=args.corpus)
    try:
        res = json.loads(Path(res_arg).read_text(encoding='utf-8-sig'))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({'ok': False, 'error': f'cannot read result: {exc}'}, ensure_ascii=False))
        return 1
    rep = build_spotcheck(res, docs, n=args.n, seed=args.seed)
    out_path = Path(args.out) if args.out else Path(res_arg).resolve().parent / 'spotcheck.json'
    _write_json(out_path, rep)
    print(json.dumps({'ok': rep['ok'], 'n_sampled': rep['n_sampled'], 'n_candidates': rep['n_candidates'],
                      'seed': rep['seed'], 'report': out_path.name}, ensure_ascii=False, indent=2))
    return 0 if rep['ok'] else 1


def build_digest(res):
    """Render a compact grounded digest of a result.json: per-document cells with locators and quotes,
    comparability, topics, disagreements, gaps and review items. Useful both for a quick read and as the
    evidence base for the final answer."""
    m = res.get('comparison_matrix') or {}
    rows = m.get('rows') or []
    cols = m.get('columns') or []
    summ = m.get('summary') or {}
    lines = [f"# Digest: {res.get('case_id')}", '',
             f"- status: {res.get('status')} ({res.get('status_reason')})",
             f"- cells reported: {summ.get('n_reported')}/{summ.get('n_cells')} "
             f"({summ.get('n_documents')} documents x {summ.get('n_columns')} columns)"]
    ver = res.get('verification') or {}
    if ver:
        lines.append(f"- embedded verification: ok={ver.get('ok', True)} ({ver.get('n_checks', '?')} checks)")
    for r in rows:
        lines += ['', f"## {r.get('source_document_id')} | {_short(r.get('title') or '', 110)}", '']
        cells = r.get('cells') or {}
        unreported = []
        for col in cols:
            c = cells.get(col)
            if not isinstance(c, dict) or c.get('status') != 'reported':
                unreported.append(col)
                continue
            loc = []
            if c.get('paragraph_id'):
                loc.append(str(c.get('paragraph_id')))
            if c.get('page') is not None:
                loc.append('p.' + str(c.get('page')))
            if c.get('evidence_id'):
                loc.append(str(c.get('evidence_id')))
            val = _cell_md(c, 110)
            if c.get('canonical') and c.get('canonical_field') in ('material', 'target', 'baseline'):
                val += f" (canon {c.get('canonical')})"
            lines.append(f"- {col}: {val} [{', '.join(loc)}] \"{_md(c.get('quote'), 120)}\"")
        if unreported:
            lines.append(f"- unreported ({len(unreported)}): {', '.join(unreported)}")
    comp = res.get('comparability') or {}
    lines += ['', '## Comparability', '']
    pooled_any = False
    for g in comp.get('groups') or []:
        for p in g.get('pooled') or []:
            pooled_any = True
            lines.append(f"- pooled {p.get('pooled_id')} ({', '.join(g.get('members') or [])}): {p.get('metric')} mean "
                         f"{p.get('mean')} {p.get('unit')} (n={p.get('n')}, range {p.get('min')}-{p.get('max')})")
    if not pooled_any:
        lines.append('- no quantitative pooling (see pair reasons below)')
    for n in comp.get('not_pooled') or []:
        for rs in n.get('reasons') or []:
            lines.append(f"- not pooled {n.get('source_document_id')} vs {rs.get('with')}: {rs.get('status')} "
                         f"blocking={rs.get('blocking') or []} soft={rs.get('soft_divergent') or []}")
    for d in comp.get('excluded') or []:
        lines.append(f"- duplicate study {d.get('duplicate')} -> {d.get('canonical')} ({d.get('relation')})")
    ca = res.get('conclusion_alignment') or {}
    if ca.get('topics'):
        lines += ['', '## Topics', '']
        for t in ca['topics']:
            per = '; '.join(f"{p.get('source_document_id')}: {p.get('polarity')}/{p.get('strength')} "
                            f"[{p.get('evidence_id')} {p.get('paragraph_id')}]" for p in t.get('per_paper') or [])
            lines.append(f"- {t.get('topic')} ({t.get('relation')}): {per}")
    cds = res.get('cross_document_summary') or {}
    lines += ['', '## Synthesis', '']
    for it in cds.get('consensus') or []:
        lines.append(f"- consensus [{it.get('topic')}]: {_short(it.get('statement'), 220)} (qualifier: {_short(it.get('qualifier'), 120)})")
    for it in cds.get('disagreements') or []:
        lines.append(f"- disagreement {it.get('conflict_id')} ({it.get('type')}, attributed={it.get('attributed')}): "
                     f"{_short(it.get('statement'), 220)}")
    if not cds.get('consensus') and not cds.get('disagreements'):
        lines.append('- none')
    dvs = (res.get('divergences') or {}).get('items') or []
    for it in dvs:
        lines.append(f"- divergence {it.get('divergence_id')} {it.get('dimension')} [{it.get('severity')}, {it.get('status')}] "
                     f"{', '.join(it.get('docs') or [])}: {_short(it.get('detail'), 200)}")
    for g in cds.get('gaps') or []:
        lines.append(f"- gap [{g.get('kind')}]: {_short(g.get('detail'), 200)}")
    for q in cds.get('open_questions') or []:
        lines.append(f"- open question [{q.get('status') or 'insufficient_evidence'}]: {_short(q.get('question'), 200)}")
    hr = res.get('human_review') or []
    if hr:
        lines += ['', '## Human review', '']
        for h in hr:
            lines.append(f"- [{h.get('priority')}] {h.get('id')}: {_short(h.get('item'), 200)}")
    return '\n'.join(lines) + '\n'


def cmd_digest(args):
    res_path = getattr(args, 'result', None)
    res = None
    if res_path is None and not getattr(args, 'workorder', None):
        indir = Path(getattr(args, 'input', None) or DEFAULT_INPUT)
        wo = _discover_workorder(indir)
        if wo is None and (DEFAULT_OUTPUT / 'result.json').is_file():
            res_path = str(DEFAULT_OUTPUT / 'result.json')
        elif wo is not None:
            try:
                res = run_pipeline(str(wo), corpus_dir=args.corpus, annotations_path=getattr(args, 'annotations', None))
            except Exception as exc:  # noqa: BLE001
                print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False))
                return 1
    if res is None:
        if res_path is None:
            res_path = str(DEFAULT_OUTPUT / 'result.json')
        try:
            res = json.loads(Path(res_path).read_text(encoding='utf-8-sig'))
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({'ok': False, 'error': f'cannot read result: {exc}'}, ensure_ascii=False))
            return 1
    text = build_digest(res)
    if getattr(args, 'out', None):
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding='utf-8', newline='\n')
    sys.stdout.write(text if text.endswith('\n') else text + '\n')
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog='synth.py',
                                description='reading-synthesis: traceable multi-paper comparison and synthesis (offline stdlib)')
    p.add_argument('--version', action='version', version=f'{SKILL_NAME} {SKILL_VERSION}')
    sub = p.add_subparsers(dest='cmd')
    s = sub.add_parser('auto', help='default flow: read the input directory (workorder/case.json, task.md, corpus) '
                                    'and write result.json, markdown deliverables, verification.json and spotcheck.json')
    s.add_argument('--input', default=None)
    s.add_argument('--output', default=None)
    s.add_argument('--workorder', default=None)
    s.add_argument('--corpus')
    s.add_argument('--annotations')
    s.add_argument('--extra-dir')
    s.add_argument('--spot-n', type=int, default=5)
    s.add_argument('--seed', type=int, default=0)
    s = sub.add_parser('inspect', help='inspect a workorder and corpus without writing results')
    s.add_argument('workorder', nargs='?')
    s.add_argument('--input', default=None)
    s.add_argument('--corpus')
    s.add_argument('--extra-dir')
    s = sub.add_parser('run', help='run the full pipeline and write result.json + markdown deliverables')
    s.add_argument('workorder', nargs='?')
    s.add_argument('outdir', nargs='?')
    s.add_argument('--input', default=None)
    s.add_argument('--corpus')
    s.add_argument('--annotations')
    s.add_argument('--extra-dir')
    s = sub.add_parser('verify', help='independently verify a result.json against the workorder/corpus')
    s.add_argument('workorder', nargs='?')
    s.add_argument('result', nargs='?')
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
    s.add_argument('workorder', nargs='?')
    s.add_argument('result', nargs='?')
    s.add_argument('--corpus')
    s.add_argument('-n', type=int, default=5)
    s.add_argument('--seed', type=int, default=0)
    s.add_argument('--out')
    s = sub.add_parser('digest', help='compact grounded digest of a result.json (cells + locators + quotes, '
                                      'comparability, topics, disagreements, gaps); runs the pipeline if no result exists')
    s.add_argument('result', nargs='?')
    s.add_argument('--input', default=None)
    s.add_argument('--workorder', default=None)
    s.add_argument('--corpus')
    s.add_argument('--annotations')
    s.add_argument('--out')
    s = sub.add_parser('demo', help='run the bundled synthetic demo and verify it')
    s.add_argument('outdir', nargs='?')
    s = sub.add_parser('compare', help='naive baseline vs skill on the synthetic demo')
    s.add_argument('--out')
    return p


def main(argv=None):
    parser = build_parser()
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if not argv_list:
        argv_list = ['auto']
    args = parser.parse_args(argv_list)
    try:
        if args.cmd == 'auto':
            return cmd_auto(args)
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
        if args.cmd == 'digest':
            return cmd_digest(args)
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
