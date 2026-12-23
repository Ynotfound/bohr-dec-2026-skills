"""Independent verification for reading-synthesis results (stdlib only)."""
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from rs_io import load_all, read_json, parse_contract_field_names
from rs_align import normalize_value, NUMERIC_FIELDS
from rs_synth import compute_coverage, DIVERGENCE_DIMS, build_cross_document_summary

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
    cf_list = parse_contract_field_names(oc)
    missing_cf = [k for k in cf_list if k not in result]
    chk('output_contract_fields_present', not missing_cf, 'missing: ' + ', '.join(missing_cf))
    sections = ('comparison_matrix', 'comparability', 'conclusion_alignment', 'conflicts', 'synthesis', 'evidence',
                'unreported', 'uncertainty', 'human_review', 'change_records', 'field_definitions', 'inputs',
                'coverage', 'divergences', 'contract_mapping', 'cross_document_summary')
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
            continue
        expected_page = None
        if pid != '__title__':
            for p in doc.get('paragraphs', []):
                if p.get('paragraph_id') == pid:
                    expected_page = p.get('page')
                    break
        if e.get('page') != expected_page:
            bad_quote.append(f"{e.get('evidence_id')}: page {e.get('page')!r} != paragraph page {expected_page!r}")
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
                    if c.get('page') != ev.get('page'):
                        cell_errors.append(f'{rid}.{col}: page mismatch with evidence')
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
    for c in claims:
        eid = c.get('evidence_id')
        if eid not in ev_by_id:
            syn_errors.append(f"{c.get('claim_id')}: unknown evidence {eid}")
            continue
        ev = ev_by_id[eid]
        if (ev.get('quote') != c.get('quote') or ev.get('source_document_id') != c.get('source_document_id')
                or ev.get('paragraph_id') != c.get('paragraph_id') or ev.get('page') != c.get('page')):
            syn_errors.append(f"{c.get('claim_id')}: claim locator differs from evidence record")
    for i in infs:
        based = i.get('based_on') or []
        if not based:
            syn_errors.append(f"{i.get('inference_id')}: inference has no evidence reference")
        for eid in based:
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
        for eid in c.get('evidence_refs') or []:
            if eid not in ev_by_id:
                ca_errors.append(f"{c.get('conflict_id')}: unknown conflict evidence {eid}")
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
                for key in ('a_evidence', 'b_evidence'):
                    if pr.get(key) is not None and pr.get(key) not in ev_by_id:
                        ca_errors.append(f"{c.get('conflict_id')}: unknown pair evidence {pr.get(key)}")
    chk('conclusion_alignment_consistent', not ca_errors, '; '.join(ca_errors[:6]))

    # 9. coverage statistics recomputed from matrix/topics/inputs
    cov_errors = []
    try:
        expected_cov = compute_coverage(result)
        if result.get('coverage') != expected_cov:
            cov_errors.append('coverage section differs from recomputation')
    except Exception as exc:  # noqa: BLE001
        cov_errors.append(f'coverage recompute failed: {exc}')
    chk('coverage_matches_result', not cov_errors, '; '.join(cov_errors[:3]))

    # 10. divergence summary consistent with comparability pairs
    div = result.get('divergences') or {}
    div_items = div.get('items') or []
    div_errors = []
    expected = set()
    for p in pairs:
        dims = p.get('dims') or {}
        for dim in DIVERGENCE_DIMS:
            dd = dims.get(dim)
            if dd and dd.get('status') in ('divergent', 'conditional'):
                expected.add((frozenset(p.get('docs') or []), dim))
    got = set()
    seen_div_ids = set()
    for it in div_items:
        did = it.get('divergence_id')
        if did in seen_div_ids:
            div_errors.append(f'duplicate divergence id {did}')
        seen_div_ids.add(did)
        dim = it.get('dimension')
        if dim not in DIVERGENCE_DIMS:
            div_errors.append(f'{did}: unknown dimension {dim!r}')
        key = (frozenset(it.get('docs') or []), dim)
        got.add(key)
        pr = pair_map.get(key[0])
        if pr is None:
            div_errors.append(f'{did}: unknown pair')
        else:
            if pr.get('pair') != it.get('pair') or pr.get('status') != it.get('pair_status'):
                div_errors.append(f'{did}: pair/status mismatch')
            exp_sev = 'hard_blocking' if dim in ('task', 'target', 'metric_family', 'unit', 'dataset') else 'contextual'
            if it.get('severity') != exp_sev:
                div_errors.append(f'{did}: severity mismatch')
        for eid in it.get('evidence_refs') or []:
            if eid not in ev_by_id:
                div_errors.append(f'{did}: unknown evidence {eid}')
    if got != expected:
        div_errors.append(f'divergence set mismatch: missing={len(expected - got)} extra={len(got - expected)}')
    div_sum = div.get('summary') or {}
    if div_sum.get('n_items') != len(div_items):
        div_errors.append('summary n_items mismatch')
    if div_sum.get('n_hard_blocking') != sum(1 for it in div_items if it.get('severity') == 'hard_blocking'):
        div_errors.append('summary n_hard_blocking mismatch')
    if div_sum.get('n_contextual') != sum(1 for it in div_items if it.get('severity') == 'contextual'):
        div_errors.append('summary n_contextual mismatch')
    if div_sum.get('n_pairs_with_divergence') != len({it.get('pair') for it in div_items}):
        div_errors.append('summary n_pairs_with_divergence mismatch')
    chk('divergences_consistent', not div_errors, '; '.join(div_errors[:6]))

    # 11. optional update lineage partition
    lin_errors = []
    lin = result.get('update_lineage')
    if lin is not None:
        if not isinstance(lin, dict):
            lin_errors.append('update_lineage is not an object')
        else:
            added = lin.get('added_documents')
            removed = lin.get('removed_documents')
            unchanged = lin.get('unchanged_documents')
            changed = lin.get('changed_documents')
            lists_ok = True
            for key, val in (('added_documents', added), ('removed_documents', removed),
                             ('unchanged_documents', unchanged), ('changed_documents', changed)):
                if not isinstance(val, list):
                    lin_errors.append(f'{key} must be a list')
                    lists_ok = False
            if lists_ok:
                bad_changed = [c for c in changed if not isinstance(c, dict) or not c.get('source_document_id')]
                if bad_changed:
                    lin_errors.append('changed_documents entries need source_document_id')
                    changed_ids = []
                else:
                    changed_ids = [c.get('source_document_id') for c in changed]
                new_ids = set(docs_by_id.keys())
                if set(added) | set(unchanged) | set(changed_ids) != new_ids:
                    lin_errors.append('added+unchanged+changed do not equal current documents')
                for name, group in (('added', added), ('unchanged', unchanged), ('removed', removed)):
                    if len(set(group)) != len(group):
                        lin_errors.append(f'{name}_documents contains duplicates')
                for pid in list(added) + list(unchanged) + list(changed_ids):
                    if pid in set(removed):
                        lin_errors.append(f'{pid}: listed as removed and kept')
                for c in changed:
                    if isinstance(c, dict) and c.get('source_document_id'):
                        if c.get('previous_sha1') == c.get('new_sha1'):
                            lin_errors.append(f"{c.get('source_document_id')}: changed entry with identical sha1")
                if lin.get('new_document_count') != len(new_ids):
                    lin_errors.append('new_document_count mismatch')
                prev_total = lin.get('previous_document_count')
                if isinstance(prev_total, int) and prev_total != len(set(unchanged) | set(removed) | set(changed_ids)):
                    lin_errors.append('previous_document_count mismatch')
    chk('update_lineage_consistent', not lin_errors,
        '; '.join(lin_errors[:6]) if lin_errors else ('no update lineage section' if lin is None else 'ok'))

    # 12. cross-document summary consistent with topics/conflicts/evidence and recomputation
    cds = result.get('cross_document_summary')
    cds_errors = []
    if not isinstance(cds, dict):
        cds_errors.append('cross_document_summary missing or not an object')
    else:
        for key in ('consensus', 'disagreements', 'gaps', 'open_questions', 'confidence'):
            if key not in cds:
                cds_errors.append(f'missing {key}')
        topics_by = {t.get('topic'): t for t in topics}
        for item in cds.get('consensus') or []:
            t = topics_by.get(item.get('topic'))
            if t is None:
                cds_errors.append(f"consensus topic {item.get('topic')!r} not in conclusion_alignment.topics")
            elif item.get('relation') != t.get('relation') or sorted(item.get('documents') or []) != sorted(t.get('members') or []):
                cds_errors.append(f"consensus item {item.get('topic')!r} disagrees with topic relation/members")
            if not item.get('evidence'):
                cds_errors.append(f"consensus item {item.get('topic')!r} has no verbatim evidence")
            for q in item.get('evidence') or []:
                ev = ev_by_id.get(q.get('evidence_id'))
                if ev is None or ev.get('quote') != q.get('quote') or ev.get('source_document_id') != q.get('source_document_id'):
                    cds_errors.append(f"consensus evidence mismatch for {item.get('topic')!r}")
            for eid in item.get('evidence_refs') or []:
                if eid not in ev_by_id:
                    cds_errors.append(f"consensus item unknown evidence {eid}")
        for item in cds.get('disagreements') or []:
            cid = item.get('conflict_id')
            if cid not in conflict_ids:
                cds_errors.append(f'disagreement {cid} not in result.conflicts')
            if not item.get('juxtaposed_evidence'):
                cds_errors.append(f'disagreement {cid} lacks juxtaposed evidence')
            for q in item.get('juxtaposed_evidence') or []:
                ev = ev_by_id.get(q.get('evidence_id'))
                if ev is None or ev.get('quote') != q.get('quote') or ev.get('source_document_id') != q.get('source_document_id'):
                    cds_errors.append(f'disagreement {cid} evidence mismatch')
            for eid in item.get('evidence_refs') or []:
                if eid not in ev_by_id:
                    cds_errors.append(f'disagreement {cid} unknown evidence {eid}')
        for q in cds.get('open_questions') or []:
            if q.get('is_uncertain') is not True or q.get('status') != 'insufficient_evidence':
                cds_errors.append('open question not marked uncertain/insufficient_evidence')
            if not q.get('question'):
                cds_errors.append('open question without text')
            for eid in q.get('evidence_refs') or []:
                if eid not in ev_by_id:
                    cds_errors.append(f'open question unknown evidence {eid}')
        for g in cds.get('gaps') or []:
            if not g.get('kind') or not g.get('detail'):
                cds_errors.append('gap without kind/detail')
        try:
            if build_cross_document_summary(result) != cds:
                cds_errors.append('cross_document_summary differs from recomputation')
        except Exception as exc:  # noqa: BLE001
            cds_errors.append(f'summary recompute failed: {exc}')
    chk('cross_document_summary_consistent', not cds_errors, '; '.join(cds_errors[:6]))

    # 13. status honesty against document usability, contract gaps and rejected annotations
    honest_errors = []
    st = result.get('status')
    flagged_docs = []
    for d in docs:
        if d.get('needs_text') or d.get('garbled') or not d.get('paragraphs'):
            flagged_docs.append(d.get('source_document_id'))
    if st == 'success' and flagged_docs:
        honest_errors.append('status success despite documents needing text / empty / garbled: ' + ', '.join(map(str, flagged_docs)))
    if st == 'success' and (result.get('contract_gaps') or result.get('annotations_rejected')):
        honest_errors.append('status success despite contract gaps or rejected annotations')
    if st == 'success' and len(rows) < 2:
        honest_errors.append('status success with fewer than two documents')
    if st == 'failed' and any(d.get('paragraphs') for d in docs):
        honest_errors.append('status failed although documents with paragraphs were loaded')
    if not isinstance(result.get('status_reason'), str) or not result.get('status_reason').strip():
        honest_errors.append('missing status_reason')
    multi = result.get('multi_document_comparison') or {}
    if multi.get('performed') and st in ('failed', 'insufficient_corpus'):
        honest_errors.append('multi_document_comparison.performed=true with status ' + str(st))
    chk('honest_status_consistent', not honest_errors, '; '.join(honest_errors[:6]))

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
