"""Independent verification for reading-synthesis results (stdlib only)."""
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from rs_io import load_all, read_json
from rs_align import normalize_value, NUMERIC_FIELDS

VALID_PAIR = {'poolable', 'comparable_with_conditions', 'noncomparable', 'duplicate', 'insufficient_data'}
VALID_TOPIC = {'consistent', 'partial', 'conflict', 'incomparable', 'single_study',
               'partial_same_direction_context_differs'}
VALID_STATUS = {'success', 'partial', 'insufficient_corpus', 'failed'}


def _norm_ws(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def _para_text(doc, pid):
    if pid == '__title__':
        return (doc.get('title') or '').strip()
    for p in doc.get('paragraphs', []):
        if p.get('paragraph_id') == pid:
            return p.get('text', '')
    return None


def verify_result(result, wo, docs, annotations_path=None):
    checks = []

    def chk(name, ok, detail=''):
        checks.append({'check': name, 'ok': bool(ok), 'detail': str(detail)[:400]})
        return bool(ok)

    docs_by_id = {d['source_document_id']: d for d in docs}
    ex = wo.get('exchange_rates') or {}

    # 1. identity and contract coverage
    chk('case_id_matches_workorder', result.get('case_id') == wo.get('case_id'),
        f"result={result.get('case_id')!r} workorder={wo.get('case_id')!r}")
    chk('status_valid', result.get('status') in VALID_STATUS, result.get('status'))
    oc = wo.get('output_contract')
    cf_list = []
    if isinstance(oc, dict):
        cf_list = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        for it in oc:
            if isinstance(it, str):
                cf_list.append(it)
            elif isinstance(it, dict) and (it.get('name') or it.get('field')):
                cf_list.append(str(it.get('name') or it.get('field')))
    missing_cf = [k for k in cf_list if k not in result]
    chk('output_contract_fields_present', not missing_cf, 'missing: ' + ', '.join(missing_cf))
    sections = ('comparison_matrix', 'comparability', 'conclusion_alignment', 'synthesis', 'evidence',
                'uncertainty', 'human_review', 'change_records', 'field_definitions')
    missing_sec = [s for s in sections if s not in result]
    chk('canonical_sections_present', not missing_sec, 'missing: ' + ', '.join(missing_sec))
    gaps = result.get('contract_gaps') or []
    chk('contract_gaps_are_null', all(g.get('contract_field') in result and result[g.get('contract_field')] is None
                                      for g in gaps), f'{len(gaps)} gap(s)')

    # 2. evidence integrity
    ev_list = result.get('evidence') or []
    ev_by_id = {}
    dup_eids = []
    for e in ev_list:
        eid = e.get('evidence_id')
        if eid in ev_by_id:
            dup_eids.append(eid)
        ev_by_id[eid] = e
    chk('evidence_ids_unique', not dup_eids, 'duplicates: ' + ', '.join(dup_eids[:5]))
    bad_quote = []
    for e in ev_list:
        did, pid = e.get('source_document_id'), e.get('paragraph_id')
        doc = docs_by_id.get(did)
        if not doc:
            bad_quote.append(f"{e.get('evidence_id')}: unknown doc {did}")
            continue
        text = _para_text(doc, pid)
        if text is None:
            bad_quote.append(f"{e.get('evidence_id')}: unknown paragraph {pid}")
            continue
        cs, ce, q = e.get('char_start'), e.get('char_end'), e.get('quote') or ''
        if not isinstance(cs, int) or not isinstance(ce, int) or cs < 0 or ce > len(text) or ce <= cs:
            bad_quote.append(f"{e.get('evidence_id')}: bad offsets {cs},{ce}")
            continue
        if text[cs:ce] != q:
            bad_quote.append(f"{e.get('evidence_id')}: quote != text[char_start:char_end]")
    chk('evidence_quotes_verbatim', not bad_quote, '; '.join(bad_quote[:5]))

    # 3. curated annotations re-validated against corpus text
    applied = (result.get('inputs') or {}).get('annotations_applied') or []
    bad_ann = []
    for a in applied:
        doc = docs_by_id.get(a.get('source_document_id'))
        text = _para_text(doc, a.get('paragraph_id')) if doc else None
        if text is None or _norm_ws(a.get('quote')) not in _norm_ws(text):
            bad_ann.append(f"{a.get('source_document_id')}#{a.get('paragraph_id')}")
    chk('annotations_match_corpus', not bad_ann, 'mismatches: ' + ', '.join(bad_ann[:5]))
    if annotations_path:
        try:
            raw = read_json(annotations_path)
            items = raw if isinstance(raw, list) else (raw.get('cells') or raw.get('annotations') or []) if isinstance(raw, dict) else []
            chk('annotations_count_matches', len(items) == len(applied) + len(result.get('annotations_rejected') or []),
                f'file={len(items)} applied={len(applied)} rejected={len(result.get("annotations_rejected") or [])}')
        except Exception as exc:  # noqa: BLE001
            chk('annotations_count_matches', False, f'cannot read annotations: {exc}')

    # 4. comparison matrix consistency + cell evidence
    matrix = result.get('comparison_matrix') or {}
    cols = matrix.get('columns') or []
    rows = matrix.get('rows') or []
    n_rep = n_unrep = 0
    cell_errors = []
    for row in rows:
        rid = row.get('source_document_id')
        cells = row.get('cells') or {}
        if list(cells.keys()) != list(cols):
            cell_errors.append(f'{rid}: columns mismatch')
        for col, c in cells.items():
            st = c.get('status')
            if st == 'reported':
                n_rep += 1
                eid = c.get('evidence_id')
                if c.get('canonical_field') == 'conditions' and eid is None:
                    for ref in c.get('evidence_refs') or []:
                        if ref.get('evidence_id') not in ev_by_id:
                            cell_errors.append(f'{rid}.{col}: unknown evidence_ref {ref.get("evidence_id")}')
                        elif ev_by_id[ref.get('evidence_id')].get('source_document_id') != rid:
                            cell_errors.append(f'{rid}.{col}: evidence_ref doc mismatch')
                    continue
                if eid not in ev_by_id:
                    cell_errors.append(f'{rid}.{col}: unknown evidence {eid}')
                else:
                    ev = ev_by_id[eid]
                    if ev.get('source_document_id') != rid:
                        cell_errors.append(f'{rid}.{col}: evidence doc mismatch')
                    if ev.get('paragraph_id') != c.get('paragraph_id'):
                        cell_errors.append(f'{rid}.{col}: paragraph mismatch with evidence')
                    if ev.get('quote') != c.get('quote'):
                        cell_errors.append(f'{rid}.{col}: quote mismatch with evidence')
                    if ev.get('char_start') != c.get('char_start') or ev.get('char_end') != c.get('char_end'):
                        cell_errors.append(f'{rid}.{col}: offsets mismatch with evidence')
            elif st == 'unreported':
                n_unrep += 1
                if c.get('value') is not None:
                    cell_errors.append(f'{rid}.{col}: unreported cell carries a value')
            else:
                cell_errors.append(f'{rid}.{col}: invalid status {st!r}')
        if 'source_document_id' not in row:
            cell_errors.append('row without source_document_id')
    total = len(rows) * len(cols)
    summ = matrix.get('summary') or {}
    chk('matrix_cells_valid', not cell_errors, '; '.join(cell_errors[:6]))
    chk('matrix_counts_consistent',
        n_rep + n_unrep == total and summ.get('n_reported') == n_rep and summ.get('n_unreported') == n_unrep
        and summ.get('n_cells') == total,
        f'reported={n_rep} unreported={n_unrep} total={total} summary={summ}')
    unreported = result.get('unreported') or []
    chk('unreported_list_matches', len(unreported) == n_unrep, f'list={len(unreported)} cells={n_unrep}')
    cell_ids = {r.get('source_document_id') for r in rows}
    listed_ids = {u.get('source_document_id') for u in unreported}
    chk('matrix_covers_all_documents', cell_ids == set(docs_by_id.keys()),
        f'matrix={sorted(cell_ids)} corpus={sorted(docs_by_id.keys())}')

    # 5. normalization recomputation
    norm_errors = []
    n_checked = 0
    for row in rows:
        for col, c in (row.get('cells') or {}).items():
            if c.get('status') != 'reported':
                continue
            field = c.get('canonical_field')
            if field in NUMERIC_FIELDS and isinstance(c.get('value'), (int, float)) and not isinstance(c.get('value'), bool):
                n2 = normalize_value(c['value'], c.get('unit', ''), field, ex)
                n_checked += 1
                if n2.get('normalized_value') != c.get('normalized_value') or n2.get('normalized_unit') != c.get('normalized_unit'):
                    norm_errors.append(f"{row.get('source_document_id')}.{col}: recomputed {n2.get('normalized_value')} {n2.get('normalized_unit')} != stored {c.get('normalized_value')} {c.get('normalized_unit')}")
                nd = c.get('normalization')
                if isinstance(nd, dict) and nd.get('numeric'):
                    try:
                        f = Decimal(str(nd.get('factor', '1')))
                        off = Decimal(str(nd.get('offset', '0')))
                        val = Decimal(str(c['value'])) * f + off
                        if abs(val - Decimal(str(c.get('normalized_value')))) > Decimal('0.000001'):
                            norm_errors.append(f"{row.get('source_document_id')}.{col}: stored factor/offset do not reproduce normalized_value")
                    except (InvalidOperation, ValueError):
                        norm_errors.append(f"{row.get('source_document_id')}.{col}: unparseable factor/offset")
                elif nd is None:
                    norm_errors.append(f"{row.get('source_document_id')}.{col}: numeric cell without normalization record")
    chk('normalization_recomputes', not norm_errors, '; '.join(norm_errors[:6]) + f' (checked {n_checked} numeric cells)')

    # 6. comparability + pooling invariants
    comp = result.get('comparability') or {}
    pairs = comp.get('pairs') or []
    n_docs = len(rows)
    pair_map = {}
    pair_errors = []
    for p in pairs:
        ds = p.get('docs') or []
        if len(ds) != 2:
            pair_errors.append('pair without two docs')
            continue
        pair_map[frozenset(ds)] = p
        st = p.get('status')
        if st not in VALID_PAIR:
            pair_errors.append(f'{p.get("pair")}: invalid status')
        if st == 'noncomparable' and not p.get('blocking'):
            pair_errors.append(f'{p.get("pair")}: noncomparable without blocking dim')
        if st == 'poolable' and (p.get('blocking') or p.get('soft_divergent')):
            pair_errors.append(f'{p.get("pair")}: poolable with divergences')
        if st == 'comparable_with_conditions' and (p.get('blocking') or not p.get('soft_divergent')):
            pair_errors.append(f'{p.get("pair")}: comparable_with_conditions inconsistent with dims')
    chk('pairs_complete', len(pairs) == n_docs * (n_docs - 1) // 2, f'{len(pairs)} pairs for {n_docs} docs')
    chk('pair_statuses_consistent', not pair_errors, '; '.join(pair_errors[:6]))

    dup_docs = {d.get('duplicate') for d in comp.get('excluded') or []}
    groups = comp.get('groups') or []
    pool_errors = []
    pooled_ids = set()
    for g in groups:
        members = g.get('members') or []
        if len(members) < 2:
            pool_errors.append(f"{g.get('group_id')}: fewer than two members")
        if len(set(members)) != len(members):
            pool_errors.append(f"{g.get('group_id')}: repeated member")
        for m in members:
            if m in dup_docs:
                pool_errors.append(f"{g.get('group_id')}: duplicate document {m} used in pooling")
            if m not in cell_ids:
                pool_errors.append(f"{g.get('group_id')}: unknown member {m}")
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                pr = pair_map.get(frozenset((members[i], members[j])))
                if not pr or pr.get('status') != 'poolable':
                    pool_errors.append(f"{g.get('group_id')}: members {members[i]},{members[j]} not poolable")
        for pe in g.get('pooled') or []:
            pooled_ids.add(pe.get('pooled_id'))
            mem = pe.get('members') or []
            if pe.get('n') != len(mem):
                pool_errors.append(f"{pe.get('pooled_id')}: n != len(members)")
            units = {m.get('normalized_unit') for m in mem}
            if len(units) != 1:
                pool_errors.append(f"{pe.get('pooled_id')}: mixed units {sorted(units)}")
            vals = []
            for m in mem:
                if m.get('evidence_id') not in ev_by_id:
                    pool_errors.append(f"{pe.get('pooled_id')}: unknown member evidence {m.get('evidence_id')}")
                try:
                    vals.append(Decimal(str(m.get('normalized_value'))))
                except (InvalidOperation, ValueError):
                    pool_errors.append(f"{pe.get('pooled_id')}: bad member value")
            if vals:
                mean = sum(vals) / Decimal(len(vals))
                try:
                    if abs(mean - Decimal(str(pe.get('mean')))) > Decimal('0.000001'):
                        pool_errors.append(f"{pe.get('pooled_id')}: mean does not recompute")
                    if abs(min(vals) - Decimal(str(pe.get('min')))) > Decimal('0.000001') or \
                            abs(max(vals) - Decimal(str(pe.get('max')))) > Decimal('0.000001'):
                        pool_errors.append(f"{pe.get('pooled_id')}: min/max do not recompute")
                except (InvalidOperation, ValueError):
                    pool_errors.append(f"{pe.get('pooled_id')}: bad pooled statistic")
    chk('pooling_invariants', not pool_errors, '; '.join(pool_errors[:6]))

    # 7. synthesis: claims vs inference flags and evidence references
    syn = result.get('synthesis') or {}
    claims = syn.get('claims_from_papers') or []
    infs = syn.get('cross_document_inferences') or []
    syn_errors = []
    if any(c.get('is_inference') is not False for c in claims):
        syn_errors.append('a paper claim is not marked is_inference=false')
    if any(i.get('is_inference') is not True for i in infs):
        syn_errors.append('a cross-document inference is not marked is_inference=true')
    for i in infs:
        for eid in i.get('based_on') or []:
            if eid not in ev_by_id:
                syn_errors.append(f"{i.get('inference_id')}: unknown evidence {eid}")
    for pe in syn.get('quantitative_synthesis', {}).get('pooled') or []:
        if pe.get('is_inference') is not True:
            syn_errors.append(f"{pe.get('pooled_id')}: pooled statistic not flagged as inference")
        if pe.get('pooled_id') not in pooled_ids:
            syn_errors.append(f"{pe.get('pooled_id')}: pooled statistic not present in comparability.groups")
    performed = bool(syn.get('quantitative_synthesis', {}).get('performed'))
    if performed and not pooled_ids:
        syn_errors.append('quantitative synthesis marked performed but no pooled statistics exist')
    if not performed and pooled_ids:
        syn_errors.append('pooled statistics exist but quantitative synthesis marked not performed')
    chk('synthesis_flags_and_refs', not syn_errors, '; '.join(syn_errors[:6]))

    # 8. conclusion alignment consistency
    ca = result.get('conclusion_alignment') or {}
    topics = ca.get('topics') or []
    conflicts = result.get('conflicts') or []
    ca_errors = []
    conflict_ids = {c.get('conflict_id') for c in conflicts}
    for t in topics:
        rel = t.get('relation')
        if rel not in VALID_TOPIC:
            ca_errors.append(f"{t.get('topic')}: invalid relation {rel!r}")
        if rel == 'single_study' and len(t.get('members') or []) != 1:
            ca_errors.append(f"{t.get('topic')}: single_study with {len(t.get('members') or [])} members")
        if rel == 'conflict':
            if t.get('conflict_id') not in conflict_ids:
                ca_errors.append(f"{t.get('topic')}: conflict_id not in conflicts")
            if not t.get('attributed') and t.get('attributions'):
                ca_errors.append(f"{t.get('topic')}: unattributed but has attributions")
            if t.get('attributed') and not t.get('attributions'):
                ca_errors.append(f"{t.get('topic')}: attributed without attributions")
        for eid in t.get('evidence_refs') or []:
            if eid not in ev_by_id:
                ca_errors.append(f"{t.get('topic')}: unknown evidence {eid}")
    for c in conflicts:
        if c.get('type') == 'conclusion_conflict':
            for at in c.get('attributions') or []:
                for eid in at.get('evidence_refs') or []:
                    if eid not in ev_by_id:
                        ca_errors.append(f"{c.get('conflict_id')}: unknown attribution evidence {eid}")
            for pr in c.get('pairs') or []:
                p = pair_map.get(frozenset((pr.get('a'), pr.get('b'))))
                if p is None:
                    ca_errors.append(f"{c.get('conflict_id')}: pair entries reference unknown docs")
                elif not p.get('blocking') and not p.get('soft_divergent'):
                    # aligned pair with opposite polarities is allowed only if dataset/metric term etc. differ
                    pass
    chk('conclusion_alignment_consistent', not ca_errors, '; '.join(ca_errors[:6]))

    failed = [c for c in checks if not c['ok']]
    return {'ok': not failed, 'n_checks': len(checks), 'n_failed': len(failed),
            'failed': [c['check'] for c in failed], 'checks': checks}


def verify_paths(workorder_path, result_path, corpus_dir=None, annotations_path=None):
    wo, docs, meta = load_all(workorder_path, corpus_dir=corpus_dir)
    result = read_json(result_path)
    rep = verify_result(result, wo, docs, annotations_path=annotations_path)
    rep['workorder'] = Path(workorder_path).name
    rep['result'] = Path(result_path).name
    return rep
