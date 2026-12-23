"""reading-synthesis: pipeline, comparability, conflict attribution and result composition."""
import re
from decimal import Decimal

from rs_io import load_all, read_json
from rs_align import (normalize_cell, canon_material, canon_target, canon_metric, canon_dataset,
                      canon_baseline, compare_conditions, same_study, close_enough, _dec)
from rs_extract import (FIELDS, FIELD_KEYS, FIELD_GROUPS, FIELD_LABELS, extract_doc,
                        extract_dynamic_field, QUANT_PRIO)

SKILL_NAME = 'reading-synthesis'
SKILL_VERSION = '1.0.0'
DEFAULT_TOL = {'relative': 0.10, 'ph': 0.3, 'temperature': 2.0}
CORE_DIMS = ('task', 'target', 'metric_family', 'unit')
BLOCKING_DIMS = ('task', 'target', 'metric_family', 'unit', 'dataset')
SOFT_DIMS = ('material', 'conditions', 'method', 'baseline', 'budget')

FIELD_ALIASES = {
    'pollutant': 'target', 'dye': 'target', 'contaminant': 'target', 'analyte': 'target', 'target_object': 'target',
    'catalyst': 'material', 'photocatalyst': 'material', 'adsorbent': 'material', 'study_object': 'material',
    'material_or_catalyst': 'material', 'material_catalyst': 'material',
    'data_source': 'dataset', 'dataset_version': 'dataset', 'medium': 'dataset', 'sample_source': 'dataset',
    'sample': 'sample_size', 'samples': 'sample_size', 'n': 'sample_size', 'sample_count': 'sample_size',
    'methods': 'method', 'synthesis_method': 'method', 'approach': 'method', 'model': 'method',
    'ph': 'condition_ph', 'temperature': 'condition_temperature', 'temp': 'condition_temperature',
    'concentration': 'condition_concentration', 'initial_concentration': 'condition_concentration',
    'dosage': 'condition_dosage', 'dose': 'condition_dosage', 'loading': 'condition_dosage',
    'catalyst_dosage': 'condition_dosage', 'catalyst_loading': 'condition_dosage',
    'time': 'condition_time', 'reaction_time': 'condition_time', 'irradiation_time': 'condition_time',
    'duration': 'condition_time', 'energy': 'condition_energy', 'light': 'condition_energy',
    'light_source': 'condition_energy', 'irradiation': 'condition_energy',
    'metrics': 'metric', 'indicator': 'metric', 'metric_definition': 'metric', 'outcome': 'metric',
    'result': 'value', 'result_value': 'value', 'effect_value': 'value', 'efficiency': 'value',
    'primary_value': 'value', 'outcome_value': 'value', 'numeric_result': 'value',
    'units': 'unit', 'unit_normalized': 'unit',
    'control': 'baseline', 'comparator': 'baseline', 'reference_baseline': 'baseline', 'control_group': 'baseline',
    'cost': 'budget', 'costs': 'budget', 'price': 'budget', 'economic': 'budget', 'cost_budget': 'budget',
    'conclusion_direction': 'direction', 'polarity': 'direction', 'effect_direction': 'direction',
    'finding': 'findings', 'conclusion': 'findings', 'conclusions': 'findings', 'claim': 'findings',
    'main_conclusion': 'findings', 'key_findings': 'findings', 'main_findings': 'findings',
    'limitation': 'limitations', 'limitation_notes': 'limitations', 'weaknesses': 'limitations',
    'conditions': 'conditions', 'experimental_conditions': 'conditions', 'reaction_conditions': 'conditions',
    'research_question': 'question', 'objective': 'question', 'aim': 'question', 'purpose': 'question',
    'title': 'question', 'study': 'question', 'paper': 'question', 'citation': 'question',
    'task_type': 'task', 'action': 'task',
}


def norm_key(name):
    return re.sub(r'[\s\-]+', '_', str(name).strip().lower())


def map_field(name):
    k = norm_key(name)
    if k in FIELD_KEYS:
        return k
    return FIELD_ALIASES.get(k)


def resolve_columns(wo):
    specs, seen = [], set()
    contract_cols = []
    oc = wo.get('output_contract')
    if isinstance(oc, dict):
        for k in ('comparison_matrix', 'matrix', 'comparison_table', 'comparison'):
            v = oc.get(k)
            if isinstance(v, dict):
                for ck in ('columns', 'required_columns', 'fields'):
                    if isinstance(v.get(ck), list):
                        contract_cols.extend(x for x in v[ck] if isinstance(x, str))

    def add(name, canon, kind):
        if name in seen:
            return
        seen.add(name)
        specs.append({'name': name, 'canonical_field': canon, 'kind': kind})

    requested = list(wo.get('requested_fields') or [])
    for c in contract_cols:
        if c not in requested:
            requested.append(c)
    for name in requested:
        if name in FIELD_KEYS:
            add(name, name, 'canonical')
            continue
        k = norm_key(name)
        if k in FIELD_KEYS:
            add(name, k, 'canonical')
            continue
        target = FIELD_ALIASES.get(k)
        if target == 'unit':
            add(name, 'unit', 'derived')
        elif target == 'conditions':
            add(name, 'conditions', 'derived')
        elif target in FIELD_KEYS:
            add(name, target, 'canonical')
        else:
            add(name, None, 'dynamic')
    for f in FIELD_KEYS:
        if f == 'unit':
            if not any(s['canonical_field'] == 'unit' for s in specs):
                add('unit', 'unit', 'derived')
            continue
        if f == 'conditions':
            if not any(s['canonical_field'] == 'conditions' for s in specs):
                add('conditions', 'conditions', 'derived')
            continue
        if not any(s['canonical_field'] == f for s in specs):
            add(f, f, 'canonical')
    if not any(s['canonical_field'] == 'unit' for s in specs):
        add('unit', 'unit', 'derived')
    return specs


def find_quote_span(text, quote):
    q = (quote or '').strip()
    if not q:
        return None
    idx = text.find(q)
    if idx >= 0:
        return idx, idx + len(q)
    norm_chars, idx_map, prev_space = [], [], False
    for i, ch in enumerate(text):
        if ch.isspace():
            if prev_space:
                continue
            norm_chars.append(' ')
            idx_map.append(i)
            prev_space = True
        else:
            norm_chars.append(ch)
            idx_map.append(i)
            prev_space = False
    norm = ''.join(norm_chars)
    nq = re.sub(r'\s+', ' ', q)
    j = norm.find(nq)
    if j < 0:
        return None
    return idx_map[j], idx_map[j + len(nq) - 1] + 1


def _num_or_text(v):
    if isinstance(v, str):
        s = v.strip()
        try:
            f = float(s)
            return int(f) if f == int(f) else f
        except ValueError:
            return v
    return v


def normalize_annotation(ann, docs_by_id):
    if not isinstance(ann, dict):
        return None, ['annotation must be an object']
    errs = []
    did = ann.get('source_document_id') or ann.get('doc_id')
    pid = ann.get('paragraph_id') or ann.get('pid')
    field = ann.get('field')
    quote = ann.get('quote')
    for k, v in (('source_document_id', did), ('paragraph_id', pid), ('field', field), ('quote', quote)):
        if not isinstance(v, str) or not v.strip():
            errs.append(f'missing {k}')
    if errs:
        return None, errs
    doc = docs_by_id.get(did)
    if not doc:
        return None, [f'unknown source_document_id {did}']
    text, span = None, None
    if pid == '__title__':
        text = (doc.get('title') or '').strip()
        if text and quote.strip() == text:
            span = (0, len(text))
    else:
        for p in doc.get('paragraphs', []):
            if p['paragraph_id'] == pid:
                text = p['text']
                break
        if text is not None:
            span = find_quote_span(text, quote)
    if text is None:
        return None, [f'paragraph_id {pid!r} not found in {did}']
    if span is None:
        return None, [f'quote not found verbatim in {did}/{pid}']
    canon_field = map_field(field) or field
    cell = {'source_document_id': did, 'field': canon_field, 'paragraph_id': pid,
            'quote': text[span[0]:span[1]], 'char_start': span[0], 'char_end': span[1],
            'extraction_method': 'curated', 'rule_id': 'annotation'}
    if field != canon_field:
        cell['requested_field'] = field
    cell['value'] = _num_or_text(ann['value']) if 'value' in ann else cell['quote'][:300]
    for k in ('unit', 'qualifier', 'raw_literal', 'canonical', 'energy', 'metric', 'metric_family',
              'metric_term', 'polarity', 'strength'):
        if k in ann and ann[k] is not None:
            cell[k] = ann[k]
    cf = canon_field
    if cf == 'material':
        cell.setdefault('canonical', canon_material(cell['value']))
    elif cf == 'target':
        cell.setdefault('canonical', canon_target(cell['value']))
    elif cf == 'task':
        cell.setdefault('canonical', str(cell['value']).lower())
    elif cf == 'baseline':
        cell.setdefault('canonical', canon_baseline(cell['value']))
    elif cf == 'dataset' and not isinstance(cell.get('canonical'), dict):
        cell['canonical'] = canon_dataset(cell.get('value') if isinstance(cell.get('value'), str) else cell['quote'])
    elif cf == 'metric' and not isinstance(cell.get('canonical'), dict):
        cell['canonical'] = canon_metric(cell['value'])
    elif cf == 'direction':
        if 'polarity' not in cell or 'strength' not in cell:
            m = re.match(r'^\s*(positive|negative|neutral|mixed|unstated)\s*[:/]?\s*(strong|moderate|weak)?',
                         str(cell.get('value', '')), re.I)
            pol = cell.get('polarity') or (m.group(1).lower() if m else 'unstated')
            st = cell.get('strength') or (m.group(2).lower() if m and m.group(2) else 'moderate')
            cell['polarity'], cell['strength'] = pol, st
            if not isinstance(cell.get('canonical'), str):
                cell['canonical'] = pol
    elif cf == 'value':
        if not cell.get('metric_family'):
            if cell.get('metric'):
                cell.update(canon_metric(cell['metric']))
            else:
                cell.update({'metric': 'reported value', 'metric_family': 'reported_value', 'metric_term': 'reported'})
    return cell, []


def apply_annotations(ann_list, docs_by_id):
    applied, rejected = [], []
    for i, ann in enumerate(ann_list):
        cell, errs = normalize_annotation(ann, docs_by_id)
        if errs:
            rejected.append({'index': i, 'annotation': ann if isinstance(ann, dict) else str(ann), 'errors': errs})
        else:
            applied.append(cell)
    return applied, rejected


def load_annotations(path):
    data = read_json(path)
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get('cells') or data.get('annotations') or []
    else:
        items = []
    return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []


def run_extraction(docs, specs, applied_annotations, exchange_rates):
    docs_by_id = {d['source_document_id']: d for d in docs}
    dyn_names = [s['name'] for s in specs if s['kind'] == 'dynamic']
    cur_by_doc = {}
    for c in applied_annotations:
        cur_by_doc.setdefault(c['source_document_id'], []).append(c)
    analyses = []
    for doc in docs:
        sid = doc['source_document_id']
        ex = extract_doc(doc)
        cdict = {k: list(v) for k, v in ex['cells'].items()}
        paras = [(p['paragraph_id'], p['text']) for p in doc.get('paragraphs', [])]
        for dn in dyn_names:
            if paras:
                dc = extract_dynamic_field(paras, doc, dn)
                if dc:
                    cdict.setdefault(dn, []).append(dc)
        for c in cur_by_doc.get(sid, []):
            f = c['field']
            if f in FIELD_KEYS:
                cdict[f] = [c]
            else:
                cdict.setdefault(f, []).append(c)
        for f, cells in cdict.items():
            for c in cells:
                normalize_cell(c, exchange_rates)
        t = cdict.get('condition_time') or []
        if len(t) > 1:
            order = {id(c): i for i, c in enumerate(t)}

            def tkey(c):
                nv = c.get('normalized_value')
                return (-(nv if isinstance(nv, (int, float)) else -1), order[id(c)])
            cdict['condition_time'] = sorted(t, key=tkey)
        vcells = cdict.get('value') or []
        if len(vcells) > 1:
            order = {pid: i for i, (pid, _) in enumerate(paras)}
            cdict['value'] = sorted(vcells, key=lambda c: (
                QUANT_PRIO.get(c.get('metric_family'), 9), order.get(c['paragraph_id'], 99), c['char_start']))
        primary = {f: cells[0] for f, cells in cdict.items() if cells}
        analyses.append({'doc': doc, 'doc_id': sid, 'cells': cdict, 'primary': primary, 'canon': {}, 'notes': ex['notes']})
    return analyses, docs_by_id


def attach_evidence(analyses):
    evidence, loc_map, by_id = [], {}, {}

    def ev_for(cell):
        key = (cell['source_document_id'], cell['paragraph_id'], cell.get('char_start'), cell.get('char_end'), cell['quote'])
        if key in loc_map:
            eid = loc_map[key]
            rec = by_id[eid]
            if cell['field'] not in rec['fields']:
                rec['fields'].append(cell['field'])
            return eid
        eid = f'E{len(evidence) + 1:03d}'
        rec = {'evidence_id': eid, 'kind': 'cell', 'source_document_id': cell['source_document_id'],
               'paragraph_id': cell['paragraph_id'], 'char_start': cell['char_start'],
               'char_end': cell['char_end'], 'quote': cell['quote'], 'fields': [cell['field']],
               'extraction_method': cell.get('extraction_method', 'rule'),
               'value_summary': str(cell.get('value'))[:80]}
        evidence.append(rec)
        loc_map[key] = eid
        by_id[eid] = rec
        return eid

    for an in analyses:
        for f, cells in an['cells'].items():
            for c in cells:
                c['evidence_id'] = ev_for(c)
        an['evidence'] = {f: [c['evidence_id'] for c in cells] for f, cells in an['cells'].items()}
    return evidence


def compute_canon(an):
    p = an['primary']
    doc = an['doc']
    canon = {}
    task_cell = p.get('task')
    canon['task'] = str(task_cell.get('canonical') or task_cell.get('value')).lower() if task_cell else None
    mat = p.get('material')
    canon['material'] = (mat.get('canonical') or canon_material(mat['value'])) if mat else None
    tgt = p.get('target')
    canon['target'] = (tgt.get('canonical') or canon_target(tgt['value'])) if tgt else None
    m = p.get('metric')
    if m and isinstance(m.get('canonical'), dict):
        canon['metric'] = m['canonical']
    else:
        v = p.get('value')
        canon['metric'] = ({'metric': v.get('metric'), 'metric_family': v.get('metric_family'),
                            'metric_term': v.get('metric_term')} if v and v.get('metric_family') else None)
    v = p.get('value')
    canon['unit'] = v.get('normalized_unit') if v else None
    ds = p.get('dataset')
    canon['dataset'] = (ds['canonical'] if isinstance(ds.get('canonical'), dict) else canon_dataset(ds['value'])) if ds else None
    bl = p.get('baseline')
    canon['baseline'] = (bl.get('canonical') or canon_baseline(bl['value'])) if bl else None
    canon['methods'] = sorted({str(c.get('canonical') or c['value']).lower() for c in an['cells'].get('method', [])
                               if str(c.get('canonical') or c['value']).lower() not in ('batch experiments', 'continuous flow')})
    b = p.get('budget')
    if b:
        if isinstance(b.get('value'), (int, float)):
            canon['budget'] = {'kind': 'numeric', 'value': b.get('normalized_value'), 'unit': b.get('normalized_unit'),
                               'raw_value': b['value'], 'raw_unit': b.get('unit')}
        else:
            canon['budget'] = {'kind': 'qualitative', 'text': str(b['value'])[:120]}
    else:
        canon['budget'] = None
    dcell = p.get('direction')
    if dcell:
        canon['direction'] = {'polarity': dcell.get('polarity') or dcell.get('canonical') or 'unstated',
                              'strength': dcell.get('strength') or 'moderate', 'value': dcell.get('value')}
    else:
        canon['direction'] = None
    sk = doc.get('study_id') or doc.get('title') or an['doc_id']
    canon['study_key'] = re.sub(r'\s+', ' ', str(sk)).strip().lower()
    canon['version'] = str(doc.get('version') or '').strip()
    an['canon'] = canon
    for f in ('task', 'target', 'material', 'baseline', 'dataset', 'metric', 'direction', 'unit'):
        pass
    an['primary'] = {f: cells[0] for f, cells in an['cells'].items() if cells}
    return an


def _dim(va, vb, note=''):
    if va is None or vb is None:
        return {'status': 'unreported', 'a': va, 'b': vb, 'note': note}
    if isinstance(va, (list, dict)) or isinstance(vb, (list, dict)):
        eq = va == vb
    else:
        eq = va == vb
    return {'status': 'aligned' if eq else 'divergent', 'a': va, 'b': vb, 'note': note if not eq else ''}


def build_pair(an_a, an_b, tol):
    ca, cb = an_a['canon'], an_b['canon']
    dims = {}
    dims['task'] = _dim(ca['task'], cb['task'])
    dims['material'] = _dim(ca['material'], cb['material'])
    dims['target'] = _dim(ca['target'], cb['target'])
    ma, mb = ca['metric'], cb['metric']
    if ma is None or mb is None:
        dims['metric_family'] = {'status': 'unreported', 'a': ma, 'b': mb, 'note': ''}
        dims['metric_term'] = {'status': 'unreported', 'a': ma['metric_term'] if ma else None,
                               'b': mb['metric_term'] if mb else None, 'note': ''}
    elif ma['metric_family'] != mb['metric_family']:
        dims['metric_family'] = {'status': 'divergent', 'a': ma, 'b': mb, 'note': 'metric family differs'}
        dims['metric_term'] = {'status': 'divergent', 'a': ma['metric_term'], 'b': mb['metric_term'],
                               'note': 'metric family differs'}
    else:
        dims['metric_family'] = {'status': 'aligned', 'a': ma, 'b': mb, 'note': ''}
        if ma['metric_term'] == mb['metric_term']:
            dims['metric_term'] = {'status': 'aligned', 'a': ma['metric_term'], 'b': mb['metric_term'], 'note': ''}
        else:
            dims['metric_term'] = {'status': 'conditional', 'a': ma['metric_term'], 'b': mb['metric_term'],
                                   'note': f'related but not identical metric terms: {ma["metric_term"]} vs {mb["metric_term"]}'}
    dims['unit'] = _dim(ca['unit'], cb['unit'])
    da, db = ca['dataset'], cb['dataset']
    if da is None and db is None:
        dims['dataset'] = {'status': 'unreported', 'a': da, 'b': db, 'note': 'dataset/medium unreported by both documents'}
    elif da is None or db is None:
        dims['dataset'] = {'status': 'conditional', 'a': da, 'b': db, 'note': 'dataset/medium reported by one side only'}
    elif da['dataset_family'] != db['dataset_family']:
        dims['dataset'] = {'status': 'divergent', 'a': da, 'b': db, 'note': 'dataset/medium family differs'}
    elif (da.get('dataset_version') or '') != (db.get('dataset_version') or ''):
        both = bool(da.get('dataset_version')) and bool(db.get('dataset_version'))
        dims['dataset'] = {'status': 'divergent' if both else 'conditional', 'a': da, 'b': db,
                           'note': 'dataset version differs' if both else 'dataset version reported by one side only'}
    else:
        dims['dataset'] = {'status': 'aligned', 'a': da, 'b': db, 'note': ''}
    cond = compare_conditions(an_a, an_b, tol)
    dims['conditions'] = {'status': cond['status'], 'details': cond['details'],
                          'critical_divergent': cond['critical_divergent'], 'note': ''}
    ma_, mb_ = ca.get('methods') or [], cb.get('methods') or []
    if not ma_ or not mb_:
        dims['method'] = {'status': 'unreported', 'a': ma_, 'b': mb_, 'note': ''}
    elif set(ma_) == set(mb_):
        dims['method'] = {'status': 'aligned', 'a': ma_, 'b': mb_, 'note': ''}
    else:
        dims['method'] = {'status': 'divergent', 'a': ma_, 'b': mb_, 'note': 'method settings differ'}
    dims['baseline'] = _dim(ca['baseline'], cb['baseline'])
    ba, bb = ca.get('budget'), cb.get('budget')
    if ba is None or bb is None:
        dims['budget'] = {'status': 'unreported', 'a': ba, 'b': bb, 'note': ''}
    elif ba['kind'] == 'numeric' and bb['kind'] == 'numeric':
        if ba.get('unit') != bb.get('unit'):
            dims['budget'] = {'status': 'divergent', 'a': ba, 'b': bb,
                              'note': f'currency differs ({ba.get("unit")} vs {bb.get("unit")}) and no exchange rate supplied'}
        else:
            ok = close_enough(ba.get('value'), bb.get('value'), 0, tol.get('relative', 0.10))
            dims['budget'] = {'status': 'aligned' if ok else 'divergent', 'a': ba, 'b': bb,
                              'note': '' if ok else 'budget differs beyond tolerance'}
    elif ba['kind'] == bb['kind']:
        ok = ba == bb
        dims['budget'] = {'status': 'aligned' if ok else 'conditional', 'a': ba, 'b': bb,
                          'note': '' if ok else 'qualitative cost statements differ'}
    else:
        dims['budget'] = {'status': 'conditional', 'a': ba, 'b': bb, 'note': 'one side numeric, other qualitative'}
    dup = same_study(an_a, an_b)
    blocking = [d for d in ('task', 'target', 'metric_family', 'unit') if dims[d]['status'] == 'divergent']
    if dims['dataset']['status'] == 'divergent':
        blocking.append('dataset')
    soft = [d for d in ('material', 'conditions', 'method', 'baseline', 'budget')
            if dims[d]['status'] in ('divergent', 'conditional')]
    if dims['metric_term']['status'] == 'conditional':
        soft.append('metric_term')
    if dims['dataset']['status'] == 'conditional':
        soft.append('dataset')
    if dims['material']['status'] == 'unreported':
        soft.append('material')
    if dup:
        blocking.append('duplicate_study')
    core_unreported = [d for d in CORE_DIMS if dims[d]['status'] == 'unreported']
    if dup:
        status = 'duplicate'
    elif blocking:
        status = 'noncomparable'
    elif core_unreported:
        status = 'insufficient_data'
    elif soft:
        status = 'comparable_with_conditions'
    else:
        status = 'poolable'
    unreported = [d for d, v in dims.items() if v['status'] == 'unreported']
    return {'docs': [an_a['doc_id'], an_b['doc_id']], 'status': status, 'blocking': blocking,
            'soft_divergent': soft, 'core_unreported': core_unreported, 'unreported': unreported,
            'dims': dims}


def build_pairs(analyses, tol):
    pairs, pmap = [], {}
    for i in range(len(analyses)):
        for j in range(i + 1, len(analyses)):
            a, b = analyses[i], analyses[j]
            pr = build_pair(a, b, tol)
            pr['pair'] = a['doc_id'] + '|' + b['doc_id']
            pairs.append(pr)
            pmap[(a['doc_id'], b['doc_id'])] = pr
            pmap[(b['doc_id'], a['doc_id'])] = pr
    return pairs, pmap
import json
from decimal import Decimal

from rs_align import _dec, _num


def _version_num(v):
    m = re.search(r'(\d+(?:\.\d+)?)', str(v or ''))
    return float(m.group(1)) if m else 0.0


def _cond_summary(an):
    out = {}
    for f in ('condition_ph', 'condition_temperature', 'condition_concentration',
              'condition_dosage', 'condition_time', 'condition_energy'):
        c = an['primary'].get(f)
        if not c:
            continue
        if f == 'condition_energy':
            out[f] = c.get('value')
        else:
            out[f] = {'value': c.get('normalized_value', c.get('value')),
                      'unit': c.get('normalized_unit') or c.get('unit'),
                      'raw': c.get('value'), 'raw_unit': c.get('unit')}
    return out or None


def _same_number(a, b):
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return False
    return _dec(a) == _dec(b)


def build_groups(analyses, pmap, tol):
    by_study = {}
    for an in analyses:
        by_study.setdefault(an['canon']['study_key'], []).append(an)
    duplicates, dup_ids = [], set()
    for key, members in by_study.items():
        if len(members) < 2:
            continue
        best = max(range(len(members)), key=lambda i: (_version_num(members[i]['canon']['version']), -i))
        cand = members[best]
        for i, m in enumerate(members):
            if i == best:
                continue
            dup_ids.add(m['doc_id'])
            vc, vm = cand['canon']['version'], m['canon']['version']
            vc_n, vm_n = _version_num(vc), _version_num(vm)
            relation = 'older_version' if vm_n < vc_n else ('newer_version' if vm_n > vc_n else 'same_version_copy')
            pa, pb = cand['primary'].get('value'), m['primary'].get('value')
            na = pa.get('normalized_value') if pa else None
            nb = pb.get('normalized_value') if pb else None
            ua = pa.get('normalized_unit') if pa else None
            ub = pb.get('normalized_unit') if pb else None
            if isinstance(na, (int, float)) and isinstance(nb, (int, float)):
                value_differs = (ua != ub) or not _same_number(na, nb)
            else:
                value_differs = (pa is not None) != (pb is not None)
            da = (cand['canon'].get('direction') or {}).get('polarity')
            db = (m['canon'].get('direction') or {}).get('polarity')
            direction_differs = bool(da and db and da != db)
            discrepancy = value_differs or direction_differs
            duplicates.append({
                'canonical': cand['doc_id'], 'duplicate': m['doc_id'], 'study_key': key,
                'versions': [vc, vm], 'relation': relation,
                'value_check': {'canonical_value': na, 'duplicate_value': nb,
                                'canonical_unit': ua, 'duplicate_unit': ub,
                                'polarity': [da, db], 'value_differs': value_differs,
                                'direction_differs': direction_differs},
                'discrepancy': discrepancy,
                'handling': 'canonical version kept for synthesis; both documents remain in the comparison matrix'})

    active = [an for an in analyses if an['doc_id'] not in dup_ids]
    raw_groups = []
    for an in active:
        placed = False
        for g in raw_groups:
            if all(pmap[(m['doc_id'], an['doc_id'])]['status'] == 'poolable' for m in g['_members']):
                g['_members'].append(an)
                placed = True
                break
        if not placed:
            raw_groups.append({'group_id': f'G{len(raw_groups) + 1}', '_members': [an]})

    poolable_groups = []
    pooled_counter = 0
    for g in raw_groups:
        members = g['_members']
        if len(members) < 2:
            continue
        gid = f'G{len(poolable_groups) + 1}'
        first = members[0]
        group = {
            'group_id': gid, 'kind': 'poolable', 'members': [m['doc_id'] for m in members],
            'shared': {'task': first['canon'].get('task'), 'material': first['canon'].get('material'),
                       'target': first['canon'].get('target'), 'metric': first['canon'].get('metric'),
                       'unit': first['canon'].get('unit'), 'dataset': first['canon'].get('dataset')},
            'caveats': _group_caveats(members), 'pooled': []}
        buckets = {}
        for an in members:
            seen = set()
            for c in an['cells'].get('value', []):
                fam = c.get('metric_family') or 'reported_value'
                unit = c.get('normalized_unit') or c.get('unit')
                nv = c.get('normalized_value')
                if (fam, unit) in seen or not isinstance(nv, (int, float)):
                    continue
                seen.add((fam, unit))
                buckets.setdefault((fam, unit), []).append(c)
        for (fam, unit), items in buckets.items():
            if len(items) < 2:
                continue
            pooled_counter += 1
            decs = [_dec(c['normalized_value']) for c in items]
            pid = f'P{pooled_counter}'
            entry = {
                'pooled_id': pid, 'group_id': gid, 'metric_family': fam,
                'metric': items[0].get('metric'), 'unit': unit, 'n': len(items),
                'mean': _num(sum(decs) / Decimal(len(decs))), 'min': _num(min(decs)), 'max': _num(max(decs)),
                'members': [{'source_document_id': c['source_document_id'],
                             'raw_value': c.get('raw_value', c.get('value')),
                             'raw_unit': c.get('raw_unit'),
                             'normalized_value': c.get('normalized_value'),
                             'normalized_unit': c.get('normalized_unit'),
                             'evidence_id': c.get('evidence_id'),
                             'paragraph_id': c.get('paragraph_id')} for c in items],
                'is_inference': True,
                'formula': 'arithmetic mean of aligned primary values in the group (decimal arithmetic on normalized values)',
                'caveats': list(group['caveats'])}
            group['pooled'].append(entry)
        poolable_groups.append(group)

    pooled_ids = {m for g in poolable_groups for m in g['members']}
    not_pooled = []
    for an in active:
        if an['doc_id'] in pooled_ids:
            continue
        reasons = []
        for other in active:
            if other['doc_id'] == an['doc_id']:
                continue
            pr = pmap[(an['doc_id'], other['doc_id'])]
            if pr['status'] in ('poolable', 'duplicate'):
                continue
            reasons.append({'with': other['doc_id'], 'status': pr['status'],
                            'blocking': pr['blocking'], 'soft_divergent': pr['soft_divergent'],
                            'core_unreported': pr['core_unreported']})
        vcell = an['primary'].get('value')
        not_pooled.append({'source_document_id': an['doc_id'], 'reasons': reasons,
                           'evidence_refs': [vcell['evidence_id']] if vcell else [],
                           'note': 'retained in matrix and conclusion alignment; excluded from quantitative pooling',
                           'is_retained_in_matrix': True})

    clusters, cbuckets = [], {}
    for an in active:
        met = an['canon'].get('metric') or {}
        key = (an['canon'].get('task'), an['canon'].get('target'), met.get('metric_family'))
        if None in key:
            continue
        cbuckets.setdefault(key, []).append(an)
    for key, members in cbuckets.items():
        if len(members) < 2:
            continue
        statuses = [pmap[(members[i]['doc_id'], members[j]['doc_id'])]['status']
                    for i in range(len(members)) for j in range(i + 1, len(members))]
        if not any(s in ('poolable', 'comparable_with_conditions') for s in statuses):
            continue
        divs = []
        for dim in ('material', 'conditions', 'method', 'baseline', 'budget', 'dataset'):
            vals = {}
            for m in members:
                if dim == 'conditions':
                    vals[m['doc_id']] = _cond_summary(m)
                elif dim == 'method':
                    vals[m['doc_id']] = m['canon'].get('methods')
                elif dim == 'budget':
                    vals[m['doc_id']] = m['canon'].get('budget')
                elif dim == 'dataset':
                    vals[m['doc_id']] = m['canon'].get('dataset')
                else:
                    vals[m['doc_id']] = m['canon'].get(dim)
            distinct = {json.dumps(v, sort_keys=True, ensure_ascii=False) for v in vals.values() if v is not None}
            if len(distinct) > 1:
                divs.append({'dimension': dim, 'values': vals})
        clusters.append({'key': {'task': key[0], 'target': key[1], 'metric_family': key[2]},
                         'members': [m['doc_id'] for m in members],
                         'pair_statuses': statuses, 'divergences': divs,
                         'note': 'same task/target/metric family but context differs; qualitative comparison only, no pooling'})
    return poolable_groups, duplicates, not_pooled, clusters, active


def _group_caveats(members):
    cav = []
    for dim in ('baseline', 'budget', 'dataset'):
        missing = [a['doc_id'] for a in members if a['canon'].get(dim) is None]
        if missing:
            cav.append(f'{dim} unreported for: ' + ', '.join(missing))
    for f, label in (('condition_ph', 'pH'), ('condition_temperature', 'temperature'),
                     ('condition_concentration', 'concentration'), ('condition_dosage', 'dosage'),
                     ('condition_time', 'time'), ('condition_energy', 'light source')):
        missing = [a['doc_id'] for a in members if f not in a['primary']]
        if missing:
            cav.append(f'{label} unreported for: ' + ', '.join(missing))
    missing_m = [a['doc_id'] for a in members if not a['canon'].get('methods')]
    if missing_m:
        cav.append('method unreported for: ' + ', '.join(missing_m))
    return cav
DIM_LABEL = {
    'material': 'material/catalyst', 'conditions': 'reaction conditions', 'method': 'method',
    'baseline': 'baseline', 'budget': 'budget', 'dataset': 'dataset/medium',
    'metric_term': 'metric definition', 'task': 'task', 'metric_family': 'metric family',
    'target': 'pollutant/target', 'unit': 'unit', 'duplicate_study': 'duplicate study',
}


def _direction_info(an):
    dcell = an['primary'].get('direction')
    if not dcell:
        return None
    fcell = an['primary'].get('findings')
    src = fcell or dcell
    return {'source_document_id': an['doc_id'],
            'polarity': dcell.get('polarity') or dcell.get('canonical') or 'unstated',
            'strength': dcell.get('strength') or 'moderate',
            'quote': src['quote'], 'paragraph_id': src['paragraph_id'], 'evidence_id': src['evidence_id']}


def _attr_evidence(an, dim):
    ev = an['evidence']
    if dim == 'material':
        return ev.get('material', [])
    if dim == 'method':
        return ev.get('method', [])
    if dim == 'baseline':
        return ev.get('baseline', [])
    if dim == 'budget':
        return ev.get('budget', [])
    if dim == 'dataset':
        return ev.get('dataset', [])
    if dim == 'metric_term':
        return ev.get('value', []) + ev.get('metric', [])
    return []


def _fmt_cond_val(v):
    if v is None:
        return 'unreported'
    if isinstance(v, dict):
        if 'value' in v:
            val = v.get('value')
            if val is None:
                return 'unreported'
            if isinstance(val, (int, float)) and float(val) == int(val):
                val = int(val)
            return f"{val} {v.get('unit') or ''}".strip()
        if set(v.keys()) <= {'lamp', 'power_w', 'cutoff_nm'}:
            parts = [v.get('lamp'),
                     (str(v['power_w']) + ' W') if v.get('power_w') is not None else None,
                     (str(v['cutoff_nm']) + ' nm') if v.get('cutoff_nm') is not None else None]
            return ' '.join(p for p in parts if p) or 'unspecified'
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return str(v)


def _simple_fmt(dim, v):
    if v is None:
        return 'unreported'
    if isinstance(v, dict):
        if 'metric_term' in v:
            return str(v.get('metric_term'))
        if 'metric_family' in v:
            return str(v.get('metric_family'))
        if 'dataset_family' in v:
            return f"{v.get('dataset_family')} ({v.get('dataset_version') or 'version n/a'})"
        if 'kind' in v:
            if v['kind'] == 'numeric':
                return f"{v.get('value')} {v.get('unit')}".strip()
            return str(v.get('text'))
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    if isinstance(v, list):
        return ', '.join(map(str, v)) or 'none'
    return str(v)


def _attributions(an_a, an_b, pr):
    out = []
    dims = pr['dims']
    for dim in ('material', 'conditions', 'method', 'baseline', 'budget', 'dataset', 'metric_term'):
        d = dims.get(dim)
        if not d or d['status'] not in ('divergent', 'conditional'):
            continue
        entry = {'dimension': dim, 'label': DIM_LABEL.get(dim, dim), 'status': d['status'],
                 'values': {an_a['doc_id']: d.get('a'), an_b['doc_id']: d.get('b')},
                 'note': d.get('note', '')}
        if dim == 'conditions':
            subs, evs, texts = [], [], []
            for k in ('ph', 'temperature', 'concentration', 'dosage', 'time', 'energy'):
                dd = (d.get('details') or {}).get(k) or {}
                if dd.get('status') not in ('divergent', 'conditional'):
                    continue
                ta, tb = dd.get('a'), dd.get('b')
                ea = ta.get('ev') if isinstance(ta, dict) else None
                eb = tb.get('ev') if isinstance(tb, dict) else None
                if k == 'energy':
                    ea = ea or (an_a['evidence'].get('condition_energy') or [None])[0]
                    eb = eb or (an_b['evidence'].get('condition_energy') or [None])[0]
                subs.append({'condition': k, 'status': dd['status'],
                             'a': _fmt_cond_val(ta), 'b': _fmt_cond_val(tb),
                             'note': dd.get('note', ''),
                             'evidence': [e for e in (ea, eb) if e]})
                evs.extend(e for e in (ea, eb) if e)
                texts.append(f"{k}: {_fmt_cond_val(ta)} vs {_fmt_cond_val(tb)} ({dd['status']})")
            entry['subdimensions'] = subs
            entry['detail'] = '; '.join(texts)
            entry['evidence_refs'] = sorted(set(evs))
        else:
            entry['detail'] = (f"{DIM_LABEL.get(dim, dim)}: {_simple_fmt(dim, d.get('a'))} vs "
                               f"{_simple_fmt(dim, d.get('b'))} ({d['status']})"
                               + (f" [{d.get('note')}]" if d.get('note') else ''))
            entry['evidence_refs'] = sorted(set(_attr_evidence(an_a, dim) + _attr_evidence(an_b, dim)))
        out.append(entry)
    return out


def build_version_checks(duplicates, analyses_by_id, pmap):
    out = []
    for d in duplicates:
        ca, cb = analyses_by_id[d['canonical']], analyses_by_id[d['duplicate']]
        info = {'canonical': d['canonical'], 'duplicate': d['duplicate'], 'study_key': d['study_key'],
                'versions': d['versions'], 'relation': d['relation'], 'discrepancy': d['discrepancy'],
                'value_check': d['value_check'], 'handling': d['handling']}
        if d['discrepancy']:
            vc = d['value_check']
            diffs = []
            if vc.get('value_differs'):
                diffs.append(f"primary value differs: {vc['canonical_value']} {vc.get('canonical_unit') or ''} vs "
                             f"{vc['duplicate_value']} {vc.get('duplicate_unit') or ''}")
            if vc.get('direction_differs'):
                diffs.append(f"conclusion polarity differs: {vc['polarity'][0]} vs {vc['polarity'][1]}")
            info['detail'] = '; '.join(diffs)
            evs = []
            for an in (ca, cb):
                if an['primary'].get('value'):
                    evs.append(an['primary']['value']['evidence_id'])
                elif an['primary'].get('findings'):
                    evs.append(an['primary']['findings']['evidence_id'])
            info['evidence_refs'] = evs
        out.append(info)
    return out


def build_conclusion_alignment(active, pairs_map, version_checks):
    topics_map = {}
    for an in active:
        info = _direction_info(an)
        if not info:
            continue
        tgt = an['canon'].get('target') or 'unspecified'
        topics_map.setdefault(tgt, []).append((an, info))
    topics, conflicts = [], []
    for tgt, entries in topics_map.items():
        per_paper = [dict(info, study_key=an['canon']['study_key'], version=an['canon']['version'],
                          strength=info['strength']) for an, info in entries]
        if len(entries) == 1:
            an, info = entries[0]
            expl = (f"Only one independent study reports a conclusion for target '{tgt}' ({an['doc_id']}, "
                    f"{info['polarity']}/{info['strength']}). No second independent study exists for this target, so no "
                    "cross-document consistency check is possible; conclusions from other targets are not combined with this topic.")
            topics.append({'topic': tgt, 'relation': 'single_study', 'members': [an['doc_id']], 'per_paper': per_paper,
                           'attributions': [], 'attributed': None, 'is_inference': True,
                           'evidence_refs': [info['evidence_id']], 'explanation': expl})
            continue
        member_ids = [an['doc_id'] for an, _ in entries]
        pos = [an['doc_id'] for an, i in entries if i['polarity'] == 'positive']
        neg = [an['doc_id'] for an, i in entries if i['polarity'] == 'negative']
        other = [(an['doc_id'], i['polarity']) for an, i in entries if i['polarity'] not in ('positive', 'negative')]
        conflict_pairs = []
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                if {entries[i][1]['polarity'], entries[j][1]['polarity']} == {'positive', 'negative'}:
                    conflict_pairs.append((entries[i], entries[j]))
        if conflict_pairs:
            pair_entries, attr_union, attr_index = [], [], {}
            for (an_a, ia), (an_b, ib) in conflict_pairs:
                pr = pairs_map[(an_a['doc_id'], an_b['doc_id'])]
                attrs = _attributions(an_a, an_b, pr)
                pk = an_a['doc_id'] + '|' + an_b['doc_id']
                for at in attrs:
                    k = (at['dimension'], at['detail'])
                    if k in attr_index:
                        t = attr_index[k]
                        if pk not in t['pairs']:
                            t['pairs'].append(pk)
                        t['evidence_refs'] = sorted(set(t['evidence_refs']) | set(at['evidence_refs']))
                    else:
                        at2 = dict(at)
                        at2['pairs'] = [pk]
                        attr_index[k] = at2
                        attr_union.append(at2)
                pair_entries.append({
                    'a': an_a['doc_id'], 'a_polarity': ia['polarity'], 'a_strength': ia['strength'],
                    'a_evidence': ia['evidence_id'], 'b': an_b['doc_id'], 'b_polarity': ib['polarity'],
                    'b_strength': ib['strength'], 'b_evidence': ib['evidence_id'],
                    'pair_status': pr['status'],
                    'attributions': [{'dimension': x['dimension'], 'detail': x['detail']} for x in attrs]})
            attributed = bool(attr_union)
            if attributed:
                attr_text = '; '.join(f"{a['label']} [{a['detail']}]" for a in attr_union)
                expl = (f"Conflicting conclusions for target '{tgt}': positive {pos} vs negative {neg}. Candidate explanations "
                        f"found in reported fields: {attr_text}. These differences may account for the opposite direction, but "
                        "the supplied texts cannot adjudicate which factor dominates; treat the conflict as explained-by-context, "
                        "not as a contradiction to average away.")
            else:
                expl = (f"Conflicting conclusions for target '{tgt}': positive {pos} vs negative {neg}. No divergent field could "
                        "be identified from the extracted cells; the conflict is unattributed and requires manual reading of the full texts.")
            cid = f"C{len(conflicts) + 1:02d}"
            conflict = {'conflict_id': cid, 'type': 'conclusion_conflict', 'topic': tgt,
                        'docs': member_ids, 'positive': pos, 'negative': neg, 'pairs': pair_entries,
                        'attributions': attr_union, 'attributed': attributed, 'is_inference': True,
                        'explanation': expl,
                        'evidence_refs': sorted({i['evidence_id'] for _, i in entries} |
                                                {e for a in attr_union for e in a['evidence_refs']})}
            conflicts.append(conflict)
            topics.append({'topic': tgt, 'relation': 'conflict', 'members': member_ids, 'per_paper': per_paper,
                           'attributions': attr_union, 'attributed': attributed, 'conflict_id': cid,
                           'strength_differs': len({i['strength'] for _, i in entries}) > 1,
                           'evidence_refs': conflict['evidence_refs'], 'explanation': expl, 'is_inference': True})
            continue
        pair_statuses = []
        for i in range(len(member_ids)):
            for j in range(i + 1, len(member_ids)):
                pair_statuses.append((member_ids[i], member_ids[j], pairs_map[(member_ids[i], member_ids[j])]['status']))
        strength_diff = len({i['strength'] for _, i in entries}) > 1
        if not other and (pos or neg):
            sign_word = 'positive' if pos else 'negative'
            if all(s in ('poolable', 'comparable_with_conditions') for _, _, s in pair_statuses):
                relation = 'consistent'
                expl = (f"All {len(entries)} independent studies for target '{tgt}' report the same ({sign_word}) direction. "
                        + ("They form an aligned comparison group (see comparability groups)."
                           if all(s == 'poolable' for _, _, s in pair_statuses)
                           else "Context differences are recorded in comparability checks; direction agrees but values are only conditionally comparable.")
                        + (" Conclusion strength differs across studies and is preserved per paper." if strength_diff else ""))
            else:
                relation = 'partial_same_direction_context_differs'
                why = [f"{a} vs {b} noncomparable due to {', '.join(pairs_map[(a, b)]['blocking'])}"
                       for a, b, s in pair_statuses if s == 'noncomparable']
                if not why:
                    why = [f"{a} vs {b}: {s}" for a, b, s in pair_statuses if s not in ('poolable', 'comparable_with_conditions')]
                expl = (f"Studies for target '{tgt}' share the same conclusion direction ({sign_word}), but they are not directly "
                        f"comparable: {'; '.join(why)}. Agreement is recorded as partial and the studies are not pooled.")
        else:
            relation = 'partial'
            expl = (f"Studies for target '{tgt}' do not show opposite directions, but at least one conclusion is neutral/mixed/unstated "
                    f"({', '.join(d + ':' + p for d, p in other) or 'n/a'}), so only a partial consistency statement is possible.")
        topics.append({'topic': tgt, 'relation': relation, 'members': member_ids, 'per_paper': per_paper,
                       'attributions': [], 'attributed': None, 'strength_differs': strength_diff,
                       'evidence_refs': [i['evidence_id'] for _, i in entries], 'explanation': expl, 'is_inference': True})
    for vc in version_checks:
        if not vc['discrepancy']:
            continue
        cid = f"C{len(conflicts) + 1:02d}"
        c = {'conflict_id': cid, 'type': 'version_conflict', 'topic': 'document_version',
             'docs': [vc['canonical'], vc['duplicate']],
             'attributions': [{'dimension': 'document_version', 'label': 'version of the same study',
                               'detail': vc['detail'], 'evidence_refs': vc.get('evidence_refs', []),
                               'pairs': [vc['canonical'] + '|' + vc['duplicate']]}],
             'attributed': True, 'is_inference': True,
             'explanation': (f"Two documents report the same study with different versions/values ({vc['canonical']} kept as "
                              f"canonical, {vc['duplicate']} treated as {vc['relation']}). {vc['detail']}. The duplicate is excluded "
                              "from synthesis and must not be counted as an independent study."),
             'evidence_refs': vc.get('evidence_refs', [])}
        conflicts.append(c)
        vc['conflict_id'] = cid
    return topics, conflicts


def build_synthesis(analyses, active_ids, groups, topics, conflicts, not_pooled):
    claims = []
    for an in analyses:
        p = an['primary']
        role = 'primary' if an['doc_id'] in active_ids else 'version_duplicate'
        for kind, field in (('primary_value', 'value'), ('conclusion', 'findings'), ('limitation', 'limitations')):
            c = p.get(field)
            if not c:
                continue
            claims.append({'claim_id': f"CL{len(claims) + 1:02d}", 'kind': kind,
                           'source_document_id': an['doc_id'], 'paragraph_id': c['paragraph_id'],
                           'quote': c['quote'], 'value': c.get('value'),
                           'unit': c.get('normalized_unit') or c.get('unit'),
                           'evidence_id': c['evidence_id'], 'is_inference': False, 'source_role': role})
    inferences, pooled_all = [], []
    for g in groups:
        for p in g['pooled']:
            pooled_all.append(p)
            inferences.append({
                'inference_id': f"I{len(inferences) + 1:02d}", 'kind': 'pooled_statistic',
                'statement': (f"Within aligned group {g['group_id']} ({', '.join(g['members'])}), the pooled {p['metric']} is "
                              f"{p['mean']} {p['unit']} (n={p['n']}, range {p['min']} to {p['max']}). This is a synthesis "
                              "inference, not an original claim; it applies only to the shared conditions recorded in the group."),
                'based_on': [m['evidence_id'] for m in p['members'] if m.get('evidence_id')],
                'pooled_id': p['pooled_id'], 'group_id': g['group_id'], 'is_inference': True,
                'caveats': list(g['caveats'])})
    for tp in topics:
        if tp['relation'] == 'single_study':
            continue
        inferences.append({
            'inference_id': f"I{len(inferences) + 1:02d}", 'kind': 'conclusion_relation_cross_check',
            'statement': f"Target '{tp['topic']}': relation={tp['relation']}. {tp['explanation']}",
            'based_on': tp['evidence_refs'], 'topic': tp['topic'], 'is_inference': True})
        if tp['relation'] == 'conflict':
            for at in tp.get('attributions', []):
                inferences.append({
                    'inference_id': f"I{len(inferences) + 1:02d}", 'kind': 'conflict_attribution',
                    'statement': (f"For target '{tp['topic']}', divergent field '{at['label']}' ({at['detail']}) is a candidate "
                                  f"explanation for the conflicting conclusions ({', '.join(at['pairs'])})."),
                    'based_on': at.get('evidence_refs', []), 'dimension': at['dimension'], 'is_inference': True})
    for np_ in not_pooled:
        blocking = sorted({b for r in np_['reasons'] for b in r['blocking']})
        sts = sorted({r['status'] for r in np_['reasons']})
        stmt = (f"{np_['source_document_id']} was not pooled with any other document "
                + (f"(pair statuses: {', '.join(sts)}; blocking dimensions: {', '.join(blocking) or 'none'})."
                   if np_['reasons'] else "(no other document to compare).")
                + " Its reported values are retained as single-study evidence only.")
        inferences.append({'inference_id': f"I{len(inferences) + 1:02d}", 'kind': 'context_separation',
                           'statement': stmt, 'based_on': list(np_.get('evidence_refs') or []),
                           'source_document_id': np_['source_document_id'],
                           'is_inference': True})
    single_topics = [t['topic'] for t in topics if t['relation'] == 'single_study']
    multi_topics = [t['topic'] for t in topics if t['relation'] in ('consistent', 'conflict', 'partial', 'partial_same_direction_context_differs')]
    if single_topics and multi_topics:
        inferences.append({
            'inference_id': f"I{len(inferences) + 1:02d}", 'kind': 'topic_separation',
            'statement': ("Target(s) " + ', '.join(single_topics) + " have a single study each and are not combined with the "
                          "multi-study topic(s) " + ', '.join(multi_topics) + "; cross-target quantitative synthesis is not supported."),
            'based_on': [e for t in topics if t['relation'] == 'single_study' for e in t['evidence_refs']],
            'is_inference': True})
    not_supported = [
        {'statement': 'Pooling values across documents with different target pollutant, material, metric family, unit or dataset',
         'why': 'comparability checks block pooling (see comparability.pairs and comparability.groups)'},
        {'statement': 'Treating a version duplicate as an independent replication',
         'why': 'documents sharing study_key are grouped; only the canonical version enters synthesis'},
        {'statement': 'Reporting a pooled mean when no group is poolable',
         'why': 'quantitative synthesis is skipped and single-study values are reported with caveats'},
        {'statement': 'Combining conclusions about different target pollutants into one global ranking',
         'why': 'topic alignment is computed per target; different targets are reported side by side, not merged'}]
    return {'claims_from_papers': claims, 'cross_document_inferences': inferences,
            'quantitative_synthesis': {
                'performed': bool(pooled_all), 'pooled': pooled_all,
                'not_pooled': [np_['source_document_id'] for np_ in not_pooled],
                'rule': ('pooling only inside groups whose task, material, target, metric (family+term), unit and dataset align '
                         'and whose reported conditions agree within tolerances')},
            'not_supported': not_supported,
            'inference_vs_claim_rule': ('claims_from_papers quote a single paper (is_inference=false); cross_document_inferences '
                                         'and pooled statistics are computed by this skill (is_inference=true) and cite evidence ids')}
def _cell_view(c, doc_id=None):
    v = {'status': 'reported', 'value': c.get('value'), 'unit': c.get('unit'),
         'normalized_value': c.get('normalized_value'), 'normalized_unit': c.get('normalized_unit'),
         'canonical_field': c.get('field'), 'paragraph_id': c.get('paragraph_id'),
         'quote': c.get('quote'), 'char_start': c.get('char_start'), 'char_end': c.get('char_end'),
         'extraction_method': c.get('extraction_method'), 'rule_id': c.get('rule_id'),
         'evidence_id': c.get('evidence_id')}
    if c.get('normalization') is not None:
        v['normalization'] = c.get('normalization')
    if c.get('canonical') is not None:
        v['canonical'] = c.get('canonical')
    for k in ('metric', 'metric_family', 'metric_term', 'polarity', 'strength', 'energy', 'qualifier'):
        if c.get(k) is not None:
            v[k] = c.get(k)
    if c.get('normalization_note'):
        v['normalization_note'] = c['normalization_note']
    if doc_id is not None:
        v['source_document_id'] = doc_id
    return v


def _unreported_cell(canon, reason, doc_id=None):
    cell = {'status': 'unreported', 'value': None, 'canonical_field': canon, 'reason': reason}
    if doc_id is not None:
        cell['source_document_id'] = doc_id
    return cell


def build_matrix(analyses, specs, active_ids):
    col_names = [s['name'] for s in specs]
    rows, unreported = [], []
    n_rep = n_unrep = 0

    def add_unrep(an, canon, name, reason):
        nonlocal n_unrep
        n_unrep += 1
        unreported.append({'source_document_id': an['doc_id'], 'field': canon, 'column': name, 'reason': reason})

    for an in analyses:
        cells = {}
        for s in specs:
            name, kind, canon = s['name'], s['kind'], s['canonical_field']
            if kind == 'canonical':
                cl = an['cells'].get(canon) or []
                if cl:
                    cells[name] = _cell_view(cl[0], an['doc_id'])
                    n_rep += 1
                else:
                    reason = 'not reported in the supplied document text'
                    cells[name] = _unreported_cell(canon, reason, an['doc_id'])
                    add_unrep(an, canon, name, reason)
            elif canon == 'unit':
                v = an['primary'].get('value')
                if v and v.get('normalized_unit'):
                    cells[name] = {'status': 'reported', 'value': v.get('normalized_unit'), 'raw_unit': v.get('raw_unit'),
                                   'source_document_id': an['doc_id'],
                                   'canonical_field': 'unit', 'paragraph_id': v['paragraph_id'], 'quote': v['quote'],
                                   'char_start': v['char_start'], 'char_end': v['char_end'],
                                   'evidence_id': v['evidence_id'], 'extraction_method': v.get('extraction_method')}
                    n_rep += 1
                else:
                    reason = 'no primary numeric value with a unit'
                    cells[name] = _unreported_cell('unit', reason, an['doc_id'])
                    add_unrep(an, 'unit', name, reason)
            elif canon == 'conditions':
                parts, refs, evs = [], [], []
                for f, label in (('condition_ph', 'pH'), ('condition_temperature', 'temperature'),
                                 ('condition_concentration', 'concentration'), ('condition_dosage', 'dosage'),
                                 ('condition_time', 'time'), ('condition_energy', 'energy')):
                    c = an['primary'].get(f)
                    if not c:
                        continue
                    if c.get('normalized_value') is not None:
                        parts.append(f"{label}={c['normalized_value']} {c.get('normalized_unit') or ''}".strip())
                    else:
                        parts.append(f"{label}={c.get('value')}")
                    refs.append({'field': f, 'paragraph_id': c['paragraph_id'], 'quote': c['quote'],
                                 'evidence_id': c['evidence_id']})
                    evs.append(c['evidence_id'])
                if parts:
                    cells[name] = {'status': 'reported', 'value': '; '.join(parts), 'canonical_field': 'conditions',
                                   'source_document_id': an['doc_id'],
                                   'evidence_refs': refs, 'evidence_id': evs[0] if len(evs) == 1 else None,
                                   'extraction_method': 'derived'}
                    n_rep += 1
                else:
                    reason = 'no reaction condition reported'
                    cells[name] = _unreported_cell('conditions', reason, an['doc_id'])
                    add_unrep(an, 'conditions', name, reason)
            else:
                cl = an['cells'].get(name) or []
                if cl:
                    cells[name] = _cell_view(cl[0], an['doc_id'])
                    n_rep += 1
                else:
                    reason = 'requested field not found in this document'
                    cells[name] = _unreported_cell(name, reason, an['doc_id'])
                    add_unrep(an, name, name, reason)
        rows.append({'source_document_id': an['doc_id'], 'title': an['doc'].get('title'),
                     'version': an['canon'].get('version') or None, 'study_key': an['canon'].get('study_key'),
                     'role': 'primary' if an['doc_id'] in active_ids else 'version_duplicate', 'cells': cells})
    total = len(rows) * len(col_names)
    matrix = {
        'columns': col_names, 'column_specs': specs, 'rows': rows,
        'summary': {'n_documents': len(rows), 'n_columns': len(col_names), 'n_cells': total,
                    'n_reported': n_rep, 'n_unreported': n_unrep,
                    'invariant_ok': (n_rep + n_unrep) == total},
        'empty_cell_policy': 'unreported cells stay null with status=unreported and are listed in result.unreported; no value is ever imputed',
        'conventions': {
            'reported_cell': 'every cell carries source_document_id; value is the raw extracted value; normalized_value/normalized_unit come from the recorded normalization; paragraph_id + quote + char offsets locate the evidence',
            'canonical_field': 'field dictionary key this column maps to (see result.field_definitions)',
            'derived_columns': 'unit and conditions are derived from the primary numeric and condition cells; their evidence ids point back to the source cells'}}
    return matrix, unreported, {'n_reported': n_rep, 'n_unreported': n_unrep}


CONTRACT_ALIASES = {
    'comparison_matrix': 'comparison_matrix', 'comparison_table': 'comparison_matrix', 'matrix': 'comparison_matrix',
    'summary_table': 'comparison_matrix', 'comparison': 'comparison_matrix', 'common_field_matrix': 'comparison_matrix',
    'comparability': 'comparability', 'comparability_checks': 'comparability', 'comparability_analysis': 'comparability',
    'alignment': 'comparability', 'comparison_dimensions': 'comparability',
    'conclusion_alignment': 'conclusion_alignment', 'conclusions': 'conclusion_alignment', 'conclusion': 'conclusion_alignment',
    'consistency': 'conclusion_alignment', 'agreement': 'conclusion_alignment', 'findings': 'conclusion_alignment',
    'conflicts': 'conflicts', 'conflict': 'conflicts', 'conflict_notes': 'conflicts', 'conflict_attribution': 'conflicts',
    'conflict_flags': 'conflicts', 'flagged_conflicts': 'conflicts',
    'synthesis': 'synthesis', 'integration': 'synthesis', 'integrated_report': 'synthesis', 'report': 'synthesis',
    'summary': 'synthesis', 'synthesis_conclusions': 'synthesis', 'paper_summaries': 'synthesis',
    'evidence': 'evidence', 'sources': 'evidence', 'citations': 'evidence', 'locators': 'evidence',
    'evidence_locations': 'evidence', 'references': 'evidence', 'source_locations': 'evidence', 'evidence_cards': 'evidence',
    'uncertainty': 'uncertainty', 'uncertainties': 'uncertainty',
    'human_review': 'human_review', 'review': 'human_review', 'review_checklist': 'human_review',
    'manual_review': 'human_review', 'human_review_checklist': 'human_review', 'human_in_the_loop': 'human_review',
    'status': 'status', 'run_status': 'status', 'case_id': 'case_id', 'status_reason': 'status_reason',
    'status_details': 'status_reason',
    'papers': 'inputs', 'documents': 'inputs', 'inputs': 'inputs', 'sources_used': 'inputs', 'corpus': 'inputs',
    'field_definitions': 'field_definitions', 'fields': 'field_definitions', 'field_dictionary': 'field_definitions',
    'schema': 'field_definitions', 'definitions': 'field_definitions',
    'change_records': 'change_records', 'changes': 'change_records', 'audit': 'change_records', 'change_log': 'change_records',
    'unreported': 'unreported', 'missing': 'unreported', 'not_reported': 'unreported', 'missing_fields': 'unreported',
    'verification': 'verification', 'checks': 'verification', 'self_check': 'verification',
    'task_summary': 'task_summary', 'task': 'task_summary', 'research_task': 'task_summary',
    'multi_document_comparison': 'multi_document_comparison', 'annotations_rejected': 'annotations_rejected',
}


def parse_contract_fields(oc):
    fields = []
    if isinstance(oc, dict):
        fields = [str(k) for k in oc.keys()]
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                nm = item.get('name') or item.get('field') or item.get('key')
                if nm:
                    fields.append(str(nm))
    return fields


_FUZZY_CONTRACT = (
    ('comparab', 'comparability'), ('align', 'comparability'),
    ('conflict', 'conflicts'), ('disagree', 'conflicts'),
    ('conclusion', 'conclusion_alignment'), ('consisten', 'conclusion_alignment'), ('agreement', 'conclusion_alignment'),
    ('synth', 'synthesis'), ('integrat', 'synthesis'), ('summary', 'synthesis'),
    ('unreport', 'unreported'), ('missing', 'unreported'), ('not_reported', 'unreported'), ('gap', 'unreported'),
    ('uncertain', 'uncertainty'), ('confidence', 'uncertainty'), ('caveat', 'uncertainty'),
    ('human', 'human_review'), ('manual', 'human_review'), ('review', 'human_review'), ('checklist', 'human_review'),
    ('evidence', 'evidence'), ('locator', 'evidence'), ('citation', 'evidence'), ('provenance', 'evidence'), ('trace', 'evidence'),
    ('change', 'change_records'), ('audit', 'change_records'), ('revision', 'change_records'),
    ('field_def', 'field_definitions'), ('field_dict', 'field_definitions'), ('schema', 'field_definitions'), ('column_def', 'field_definitions'),
    ('verif', 'verification'), ('self_check', 'verification'),
    ('task', 'task_summary'), ('question', 'task_summary'), ('objective', 'task_summary'),
    ('multi_document', 'multi_document_comparison'),
    ('annotation', 'annotations_rejected'),
    ('comparison', 'comparison_matrix'), ('matrix', 'comparison_matrix'), ('table', 'comparison_matrix'),
    ('status_reason', 'status_reason'), ('status', 'status'),
    ('input', 'inputs'), ('document', 'inputs'), ('paper', 'inputs'), ('corpus', 'inputs'),
    ('case', 'case_id'),
)


def _fuzzy_contract(k):
    for pat, canon in _FUZZY_CONTRACT:
        if pat in k:
            return canon
    return None


def adapt_contract(result, oc):
    fields = parse_contract_fields(oc)
    mapped, gaps = [], []
    for cf in fields:
        if cf in result:
            mapped.append({'contract_field': cf, 'canonical': cf, 'match': 'exact'})
            continue
        k = norm_key(cf)
        if k in result:
            result[cf] = result[k]
            mapped.append({'contract_field': cf, 'canonical': k, 'match': 'exact'})
            continue
        canon = CONTRACT_ALIASES.get(k)
        how = 'alias'
        if not canon:
            canon = _fuzzy_contract(k)
            how = 'fuzzy'
        if canon and canon in result:
            result[cf] = result[canon]
            mapped.append({'contract_field': cf, 'canonical': canon, 'match': how})
        else:
            result[cf] = None
            gaps.append({'contract_field': cf,
                         'reason': 'no canonical section maps to this contract field; value left null rather than fabricated'})
    for req in ('case_id', 'status'):
        result.setdefault(req, None)
    return mapped, gaps


def determine_status(docs, analyses, usable_count, distinct_studies, rejected, contract_gaps, extra_issues):
    issues = list(extra_issues)
    if not docs:
        return 'failed', 'no corpus documents were loaded from workorder/corpus'
    if usable_count == 0:
        return 'failed', 'no document paragraphs could be loaded (supply UTF-8 text or JSON corpus files; PDF text must be extracted first)'
    if usable_count < 2:
        return 'insufficient_corpus', f'only {usable_count} usable document loaded; multi-document comparison requires at least two independent documents'
    if distinct_studies < 2:
        return 'insufficient_corpus', 'all usable documents belong to the same study/version; no independent multi-document comparison is possible'
    if rejected:
        issues.append(f'{len(rejected)} annotation cell(s) rejected by quote validation')
    if contract_gaps:
        issues.append(f'{len(contract_gaps)} output_contract field(s) have no canonical mapping and were left null')
    for d in docs:
        if d.get('needs_text'):
            issues.append(f"document {d['source_document_id']} needs text extraction (PDF not supported offline)")
        elif not d.get('paragraphs'):
            issues.append(f"document {d['source_document_id']} has no paragraphs")
    if not any(a['primary'].get('value') for a in analyses):
        issues.append('no quantitative value extracted; synthesis is qualitative only')
    if issues:
        return 'partial', '; '.join(issues)
    return 'success', (f'{usable_count} usable documents from {distinct_studies} independent studies processed; '
                       'matrix, comparability, conflict checks and synthesis completed')


def run_pipeline(workorder_path, corpus_dir=None, annotations_path=None, extra_dir=None):
    wo, docs, meta = load_all(workorder_path, corpus_dir=corpus_dir, extra_dir=extra_dir)
    specs = resolve_columns(wo)
    exchange_rates = wo.get('exchange_rates') or {}
    tol = dict(DEFAULT_TOL)
    for k, v in (wo.get('tolerances') or {}).items():
        if isinstance(v, (int, float)):
            tol[k] = v
    docs_by_id = {d['source_document_id']: d for d in docs}
    ann_raw, ann_rejected = [], []
    if annotations_path:
        ann_raw, ann_rejected = apply_annotations(load_annotations(annotations_path), docs_by_id)
    analyses, _ = run_extraction(docs, specs, ann_raw, exchange_rates)
    evidence = attach_evidence(analyses)
    for an in analyses:
        compute_canon(an)
    pairs, pmap = build_pairs(analyses, tol)
    groups, duplicates, not_pooled, clusters, active = build_groups(analyses, pmap, tol)
    active_ids = {a['doc_id'] for a in active}
    analyses_by_id = {a['doc_id']: a for a in analyses}
    version_checks = build_version_checks(duplicates, analyses_by_id, pmap)
    topics, conflicts = build_conclusion_alignment(active, pmap, version_checks)
    synthesis = build_synthesis(analyses, active_ids, groups, topics, conflicts, not_pooled)
    matrix, unreported_list, _stats = build_matrix(analyses, specs, active_ids)
    usable = [d for d in docs if d.get('paragraphs')]
    usable_ids = {d['source_document_id'] for d in usable}
    usable_analyses = [a for a in analyses if a['doc_id'] in usable_ids]
    distinct_studies = len({a['canon']['study_key'] for a in usable_analyses})

    # ---------- uncertainty ----------
    uncertainty = []
    for d in docs:
        if d.get('needs_text'):
            uncertainty.append({'kind': 'pdf_not_extracted', 'source_document_id': d['source_document_id'],
                                'detail': 'document path ends with .pdf; this offline stdlib tool does not extract PDF text',
                                'suggested_action': 'extract text to a UTF-8 .txt/.json file and rerun with --extra-dir'})
        elif not d.get('paragraphs'):
            uncertainty.append({'kind': 'empty_document', 'source_document_id': d['source_document_id'],
                                'detail': 'no paragraphs loaded for this document'})
    for an in analyses:
        if not an['doc'].get('paragraphs'):
            continue
        missing_fields = [f for f in FIELD_KEYS if not an['primary'].get(f)]
        if missing_fields:
            uncertainty.append({'kind': 'unreported_fields', 'source_document_id': an['doc_id'],
                                'fields': missing_fields,
                                'detail': 'fields not found in the supplied text; reported as unreported, never imputed'})
        for f, cells in an['cells'].items():
            for c in cells:
                n = c.get('normalization') or {}
                if c.get('normalized_value') is not None and n.get('note') and re.search(
                        r'kept|approximate|no exchange|needs|not converted|not recognize', n['note']):
                    uncertainty.append({'kind': 'unit_note', 'source_document_id': an['doc_id'], 'field': f,
                                        'note': n['note'], 'raw_value': c.get('value'), 'raw_unit': c.get('unit'),
                                        'normalized_value': c.get('normalized_value'),
                                        'normalized_unit': c.get('normalized_unit'),
                                        'evidence_id': c.get('evidence_id')})
    for dup in duplicates:
        uncertainty.append({'kind': 'duplicate_document', 'canonical': dup['canonical'], 'duplicate': dup['duplicate'],
                            'study_key': dup['study_key'], 'versions': dup['versions'], 'relation': dup['relation'],
                            'discrepancy': dup['discrepancy'],
                            'detail': 'same study_key detected; duplicate excluded from pooling/counting as an independent study'})
    for tp in topics:
        if tp['relation'] == 'single_study':
            uncertainty.append({'kind': 'single_study_topic', 'topic': tp['topic'], 'source_document_id': tp['members'][0],
                                'detail': 'conclusion direction for this target rests on one study only; no cross-document corroboration'})
    for cf in conflicts:
        if not cf.get('attributed'):
            uncertainty.append({'kind': 'unattributed_conflict', 'conflict_id': cf['conflict_id'], 'topic': cf.get('topic'),
                                'detail': 'conflicting conclusions without an identified divergent field; requires manual reading'})
    uncertainty.append({'kind': 'rule_based_extraction',
                        'detail': 'cells were extracted by deterministic surface rules; missing a field means the rule did not find it in the supplied text (see unreported), not that the paper omits it. Supply curated annotations with verbatim quotes to override key cells.'})
    uncertainty.append({'kind': 'scope_limit',
                        'detail': 'synthesis covers only the supplied document text; no external literature, figures, tables or supplementary files were consulted'})

    # ---------- human review ----------
    hr = []

    def add_hr(priority, item, reason, where=None, action=''):
        hr.append({'id': f'HR{len(hr) + 1:02d}', 'priority': priority, 'item': item, 'reason': reason,
                   'where': where or {}, 'suggested_action': action})

    for d in docs:
        if d.get('needs_text') or not d.get('paragraphs'):
            add_hr('high', f"Document {d['source_document_id']} has no extractable text",
                   'no paragraphs loaded; the document cannot be compared',
                   {'source_document_id': d['source_document_id']},
                   'extract PDF/HTML text into UTF-8 .txt or .json and rerun with --extra-dir')
    if ann_rejected:
        for r in ann_rejected:
            add_hr('high', f"Rejected curated annotation at index {r['index']}", '; '.join(r['errors']),
                   {'annotation': r['annotation']}, 'fix the quote so it is a verbatim substring of the cited paragraph')
    for dup in duplicates:
        if dup['discrepancy']:
            add_hr('high', f"Version discrepancy between {dup['canonical']} and {dup['duplicate']}",
                   f"same study_key '{dup['study_key']}' but versions {dup['versions']} disagree", {
                       'canonical': dup['canonical'], 'duplicate': dup['duplicate'],
                       'value_check': dup['value_check']},
                   'confirm which version is authoritative and whether the older/other version is a preprint or erratum')
        else:
            add_hr('low', f"Duplicate study versions present: {dup['canonical']} / {dup['duplicate']}",
                   f"same study_key '{dup['study_key']}' versions {dup['versions']} agree on primary value",
                   {'canonical': dup['canonical'], 'duplicate': dup['duplicate']},
                   'confirm the two documents are not independent datasets before citing as replication')
    for cf in conflicts:
        if cf['type'] == 'conclusion_conflict' and not cf.get('attributed'):
            add_hr('high', f"Unattributed conclusion conflict on target '{cf['topic']}'",
                   'conclusions disagree but no divergent reported field was found',
                   {'conflict_id': cf['conflict_id'], 'docs': cf['docs'], 'evidence_refs': cf['evidence_refs']},
                   'read both papers in full and identify the methodological or reporting difference; do not average or pick a winner')
        elif cf['type'] == 'conclusion_conflict':
            add_hr('medium', f"Verify conflict attribution on target '{cf['topic']}'",
                   'conflicting directions with candidate explanatory fields: ' + ', '.join(a['label'] for a in cf.get('attributions', [])),
                   {'conflict_id': cf['conflict_id'], 'docs': cf['docs'], 'evidence_refs': cf['evidence_refs']},
                   'check the cited quotes for each divergent field and confirm they plausibly explain the opposite conclusions')
    for an in analyses:
        if not an['doc'].get('paragraphs'):
            continue
        missing = []
        for s in specs:
            kind, canon, name = s['kind'], s['canonical_field'], s['name']
            if kind == 'canonical' and not an['cells'].get(canon):
                missing.append(canon)
            elif kind == 'dynamic' and not an['cells'].get(name):
                missing.append(name)
            elif kind == 'derived' and canon == 'unit':
                v = an['primary'].get('value')
                if not (v and v.get('normalized_unit')):
                    missing.append('unit')
            elif kind == 'derived' and canon == 'conditions' and not any(
                    an['primary'].get(f) for f in ('condition_ph', 'condition_temperature', 'condition_concentration',
                                                   'condition_dosage', 'condition_time', 'condition_energy')):
                missing.append('conditions')
        if missing:
            core_missing = [m for m in missing if m in CORE_DIMS]
            add_hr('high' if core_missing else 'medium', f"Unreported matrix fields for {an['doc_id']}",
                   'not found in supplied text: ' + ', '.join(missing),
                   {'source_document_id': an['doc_id'], 'fields': missing},
                   'verify absence in the full text, tables and figures; keep unreported rather than copying values from other papers')
        for f, cells in an['cells'].items():
            for c in cells:
                n = c.get('normalization') or {}
                if c.get('normalized_value') is not None and n.get('note') and re.search(
                        r'kept|approximate|no exchange|needs|not converted', n['note']):
                    add_hr('low', f"Confirm unit/basis for {an['doc_id']} field {f}",
                           n['note'], {'source_document_id': an['doc_id'], 'field': f,
                                       'evidence_id': c.get('evidence_id')},
                           'confirm the raw unit and whether conversion is justified')
    for s in specs:
        if s['kind'] == 'dynamic':
            written = sum(1 for r in matrix['rows'] if r['cells'].get(s['name'], {}).get('status') == 'reported')
            if written == 0:
                add_hr('low', f"Requested field '{s['name']}' not found in any document",
                       'dynamic field resolved to no sentence in the corpus', {'field': s['name']},
                       'check whether an annotation or alias mapping is needed')
    add_hr('low', 'Spot-check rule-extracted cells',
           'rule-based extraction may miss paraphrased or table-only values',
           {'documents': [d['source_document_id'] for d in docs]},
           'compare key cells against the quotes in evidence/comparison_matrix; supply curated annotations when paraphrased')

    usable_count = len(usable)
    status, status_reason = determine_status(docs, analyses, usable_count, distinct_studies, ann_rejected, [], [])
    pair_counts = {}
    for p in pairs:
        pair_counts[p['status']] = pair_counts.get(p['status'], 0) + 1
    field_defs = {f[0]: {'label': f[1], 'group': f[2], 'definition': f[3], 'value_rule': f[4]} for f in FIELDS}
    field_defs['unit'] = {'label': '归一化单位', 'group': 'C', 'definition': 'normalized unit of the primary numeric value',
                          'value_rule': 'derived from the primary value cell normalization'}
    field_defs['conditions'] = {'label': '条件摘要', 'group': 'C',
                                'definition': 'composite view of reported reaction conditions (derived, not extracted directly)',
                                'value_rule': 'join of pH, temperature, concentration, dosage, time and light cells'}
    result = {
        'skill': {'name': SKILL_NAME, 'version': SKILL_VERSION},
        'generated_by': 'reading-synthesis scripts/synth.py (offline, deterministic, Python standard library only)',
        'case_id': wo.get('case_id'),
        'status': status,
        'status_reason': status_reason,
        'task_summary': wo.get('task_text') or '',
        'inputs': {
            'workorder': wo.get('file'),
            'documents': [{'source_document_id': d['source_document_id'], 'file': d.get('file'),
                           'title': d.get('title'), 'study_id': d.get('study_id'), 'version': d.get('version'),
                           'paragraph_count': len(d.get('paragraphs') or []),
                           'content_sha1': d.get('content_sha1'), 'needs_text': bool(d.get('needs_text')),
                           'notes': d.get('notes', [])} for d in docs],
            'requested_fields': wo.get('requested_fields') or [],
            'matrix_columns': [s['name'] for s in specs],
            'exchange_rates': exchange_rates,
            'tolerances': tol,
            'corpus_warnings': meta.get('warnings', []),
            'missing_documents': meta.get('missing', []),
            'annotations_applied': [{'source_document_id': c['source_document_id'], 'paragraph_id': c['paragraph_id'],
                                     'field': c['field'], 'value': c.get('value'), 'unit': c.get('unit'),
                                     'quote': c['quote']} for c in ann_raw],
            'annotations_rejected': ann_rejected},
        'field_definitions': field_defs,
        'comparison_matrix': matrix,
        'comparability': {
            'tolerances': tol,
            'dimension_rules': {
                'hard_blockers': list(BLOCKING_DIMS),
                'soft_dimensions': list(SOFT_DIMS) + ['metric_term'],
                'pooling_rule': ('status=poolable requires aligned task, material, target, metric family+term, unit, dataset/medium, '
                                 'conditions and method with no blocking or soft divergence; then values may be pooled'),
                'statuses': {
                    'poolable': 'all hard and soft dimensions aligned (or unreported soft dimensions with caveats)',
                    'comparable_with_conditions': 'hard dimensions aligned but at least one soft dimension differs/conditional',
                    'noncomparable': 'at least one hard dimension (task/target/metric family/unit/dataset) differs or same-study duplicate',
                    'duplicate': 'same study_key as another document (version/copy)',
                    'insufficient_data': 'core field unreported so comparability cannot be established'}},
            'pairs': pairs, 'groups': groups, 'excluded': duplicates, 'not_pooled': not_pooled,
            'comparable_clusters': clusters,
            'summary': {'n_documents': len(docs), 'n_usable': usable_count, 'n_active': len(active),
                        'n_poolable_groups': len(groups),
                        'n_pooled_metrics': sum(len(g['pooled']) for g in groups),
                        'n_noncomparable_pairs': pair_counts.get('noncomparable', 0),
                        'n_duplicate_docs': len(duplicates), 'pair_status_counts': pair_counts}},
        'conclusion_alignment': {'topics': topics, 'version_checks': version_checks, 'conflicts': conflicts},
        'conflicts': conflicts,
        'synthesis': synthesis,
        'evidence': evidence,
        'unreported': unreported_list,
        'uncertainty': uncertainty,
        'human_review': hr,
        'change_records': [],
        'annotations_rejected': ann_rejected,
        'multi_document_comparison': {
            'performed': len(active) >= 2, 'document_count': len(docs), 'usable_documents': usable_count,
            'distinct_studies': distinct_studies, 'poolable_groups': len(groups),
            'note': ('multi-document comparison performed' if len(active) >= 2
                     else 'multi-document comparison NOT performed: fewer than two independent usable documents')},
        'verification': {'embedded_checks': ['evidence_quotes', 'normalization_recompute', 'pooling_rule',
                                             'matrix_counts', 'contract_fields'],
                         'note': 'run scripts/synth.py verify <workorder> <result.json> for independent recomputation checks'},
    }
    mapped, contract_gaps = adapt_contract(result, wo.get('output_contract'))
    result['contract_mapping'] = {'mapped': mapped, 'gaps': contract_gaps,
                                  'contract_fields': parse_contract_fields(wo.get('output_contract'))}
    result['contract_gaps'] = contract_gaps
    for g in contract_gaps:
        hr.append({'id': f'HR{len(hr) + 1:02d}', 'priority': 'medium',
                   'item': f"Contract field '{g['contract_field']}' left null", 'reason': g['reason'],
                   'where': {'contract_field': g['contract_field']},
                   'suggested_action': 'map the field manually using the canonical sections listed in field_definitions and contract_mapping'})
    if contract_gaps or ann_rejected:
        status, status_reason = determine_status(docs, analyses, usable_count, distinct_studies, ann_rejected, contract_gaps, [])
        result['status'], result['status_reason'] = status, status_reason
    n_cells = sum(len(v) for a in analyses for v in a['cells'].values())
    result['change_records'] = [
        {'step': 'load_corpus', 'detail': f"{len(docs)} document(s) loaded; warnings: {len(meta.get('warnings', []))}; missing: {len(meta.get('missing', []))}"},
        {'step': 'extract_cells', 'detail': f"{n_cells} cells extracted from {len(analyses)} document(s) by deterministic rules across {len(specs)} requested/matrix fields"},
        {'step': 'apply_annotations', 'detail': f"{len(ann_raw)} curated annotation(s) applied, {len(ann_rejected)} rejected by quote validation"},
        {'step': 'normalize', 'detail': f"{sum(1 for a in analyses for v in a['cells'].values() for c in v if c.get('normalized_value') is not None)} numeric cells normalized with recorded factor/offset/formula"},
        {'step': 'assign_evidence', 'detail': f"{len(evidence)} unique evidence locator(s) assigned with source_document_id, paragraph_id, char offsets and verbatim quote"},
        {'step': 'compare', 'detail': f"{len(pairs)} pairwise comparability checks: " + ', '.join(f'{k}={v}' for k, v in sorted(pair_counts.items()))},
        {'step': 'synthesize', 'detail': f"{len(groups)} poolable group(s), {sum(len(g['pooled']) for g in groups)} pooled statistic(s), {len(topics)} conclusion topic(s), {len(conflicts)} conflict(s)"},
        {'step': 'contract', 'detail': f"{len(mapped)} output_contract field(s) mapped; {len(contract_gaps)} gap(s)"},
        {'step': 'verify', 'detail': 'run scripts/synth.py verify <workorder> <result.json> for independent recomputation'},
    ]
    return result
