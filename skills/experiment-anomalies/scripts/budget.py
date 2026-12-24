"""Deterministic output-budget slimming for analyze.py (stdlib only).

Keeps result.json / report.md / evidence.json small enough for downstream
judges and transcripts, while recording every omission explicitly under the
top-level ``output_budget`` key.  No timestamps, no randomness: identical
inputs give byte-identical outputs.
"""
from __future__ import annotations

import json

MAX_RESULT_BYTES = 120000
MAX_REPORT_BYTES = 70000
MAX_EVIDENCE_BYTES = 40000
_MARGIN = 1200
_TRUNC = '…'

_CANONICAL_KEYS = ('schema', 'skill', 'case_id', 'case_file', 'status', 'status_reasons', 'summary', 'data_inventory',
                   'column_mapping', 'unit_normalization', 'trends', 'anomalies', 'clusters', 'shared_timepoints',
                   'group_summaries', 'control_scopes', 'no_control_scopes', 'data_quality', 'cause_candidates',
                   'review_steps', 'next_experiments', 'annotation_links', 'factor_analysis', 'series_outliers', 'experiment_plan',
                   'basis_and_risks', 'confirmation_items', 'uncertainties', 'limitations', 'change_log',
                   'options_used', 'input_files_loaded', 'input_errors', 'task_context', 'materials_inventory',
                   'text_sources_summary', 'document_evidence', 'conversion_hints', 'runtime', 'evidence',
                   'evidence_summary', 'result_trends', 'result_anomalies', 'cause_narrative', 'five_sections',
                   'output_contract', 'output_budget', 'warnings')


def json_bytes(obj):
    return len(json.dumps(obj, ensure_ascii=False, indent=2).encode('utf-8'))


def _cut(s, n):
    s = str(s)
    if len(s) <= n:
        return s
    return s[:max(0, n - 1)] + _TRUNC


def _bound(v, max_str=240, max_list=8, max_keys=24, depth=0, max_depth=4):
    if isinstance(v, str):
        return _cut(v, max_str)
    if isinstance(v, dict):
        if depth >= max_depth:
            return {'_summary': '%d keys: %s' % (len(v), ', '.join(str(k) for k in list(v.keys())[:6]))}
        out = {}
        for i, (k, x) in enumerate(v.items()):
            if i >= max_keys:
                out['_more_keys'] = len(v) - max_keys
                break
            out[k] = _bound(x, max_str, max_list, max_keys, depth + 1, max_depth)
        return out
    if isinstance(v, list):
        out = [_bound(x, max_str, max_list, max_keys, depth + 1, max_depth) for x in v[:max_list]]
        if len(v) > max_list:
            out.append('... (+%d omitted)' % (len(v) - max_list))
        return out
    return v


def _bounded_copy(v, max_str=220, max_list=4, max_keys=10):
    return _bound(v, max_str=max_str, max_list=max_list, max_keys=max_keys, depth=0, max_depth=3)


def _counts(ev):
    out = {}
    for e in ev:
        if isinstance(e, dict):
            k = e.get('kind') or 'unknown'
            out[k] = out.get(k, 0) + 1
    return out


def _pre_slim(result, steps):
    """Cheap alias deduplication: canonical keys keep full data, copies become bounded projections."""
    ev = result.get('evidence')
    if isinstance(ev, list) and ev and isinstance(result.get('sources'), list) and result['sources'] == ev:
        idx = [{'id': e.get('id'), 'kind': e.get('kind'), 'source': e.get('source'), 'row': e.get('row'), 'metric': e.get('metric')}
               for e in ev[:40] if isinstance(e, dict)]
        if len(ev) > 40:
            idx.append({'note': '%d more evidence item(s); full list under evidence' % (len(ev) - 40)})
        result['sources'] = idx
        steps.append('sources->index')
    fa = result.get('factor_analysis')
    if isinstance(fa, dict):
        if isinstance(result.get('factor_comparison'), dict) and result['factor_comparison'] == fa:
            result['factor_comparison'] = {
                'alias_of': 'factor_analysis',
                'note': 'compact alias; full comparison records are under factor_analysis',
                'n_factors': fa.get('n_factors'), 'n_comparisons': fa.get('n_comparisons'), 'n_notable': fa.get('n_notable'),
                'verdict_counts': fa.get('verdict_counts') or {},
                'comparisons_notable': [_bound(r, max_str=160, max_list=2, max_keys=18) for r in (fa.get('comparisons_notable') or [])[:6] if isinstance(r, dict)],
                'levels': [{'dimension': l.get('dimension'), 'levels': [str(x.get('level')) for x in (l.get('levels') or [])][:6]}
                           for l in (fa.get('levels') or [])[:6] if isinstance(l, dict)],
            }
            steps.append('factor_comparison->projection')
        if isinstance(result.get('factor_comparisons'), list) and fa.get('comparisons') and result['factor_comparisons'] == (fa.get('comparisons') or []):
            comps = result['factor_comparisons']
            proj = [{k: r.get(k) for k in ('id', 'dimension', 'design', 'levels', 'metric', 'n_blocks', 'median_diff', 'sign_test_p', 'verdict') if k in r}
                    for r in comps[:12] if isinstance(r, dict)]
            if len(comps) > 12:
                proj.append({'note': '%d more comparison(s); full list under factor_analysis.comparisons' % (len(comps) - 12)})
            result['factor_comparisons'] = proj
            steps.append('factor_comparisons->projection')
    tc = result.get('task_context')
    if isinstance(tc, dict):
        if isinstance(tc.get('task_text'), str) and len(tc['task_text']) > 3000:
            tc['task_text'] = _cut(tc['task_text'], 3000)
            steps.append('task_context.task_text->3000 chars')
        if isinstance(tc.get('task_md_excerpt'), str) and len(tc['task_md_excerpt']) > 1200:
            tc['task_md_excerpt'] = _cut(tc['task_md_excerpt'], 1200)
            steps.append('task_context.task_md_excerpt->1200 chars')
    de = result.get('document_evidence')
    if isinstance(de, list):
        for d in de:
            if isinstance(d, dict) and isinstance(d.get('excerpt'), str) and len(d['excerpt']) > 240:
                d['excerpt'] = _cut(d['excerpt'], 240)
    sigs = {}
    for k in _CANONICAL_KEYS:
        v = result.get(k)
        if isinstance(v, (dict, list)):
            try:
                sigs.setdefault(json.dumps(v, ensure_ascii=False, sort_keys=True), k)
            except Exception:
                pass
    for k in list(result.keys()):
        if k in _CANONICAL_KEYS or k in ('possible_causes', 'follow_up_experiments', 'change_records'):
            continue
        v = result.get(k)
        if not isinstance(v, (dict, list)):
            continue
        try:
            sig = json.dumps(v, ensure_ascii=False, sort_keys=True)
        except Exception:
            continue
        if sig in sigs and len(sig) > 1200:
            src = sigs[sig]
            result[k] = {'alias_of': src, 'note': 'compact alias; full content kept once under %s' % src,
                         'content_preview': _bounded_copy(v, max_str=180, max_list=3, max_keys=8)}
            steps.append('%s->alias(%s)' % (k, src))
        elif len(sig) > 2500 and isinstance(v, dict) and ('summary' in v or 'five_sections' in v):
            result[k] = _bounded_copy(v, max_str=220, max_list=4, max_keys=12)
            steps.append('%s->bounded' % k)


def _ev_proj(e):
    out = {}
    for k in ('id', 'kind', 'source', 'sheet', 'row', 'metric', 'excerpt', 'anomaly_id', 'cause_id', 'factor_id',
              'verdict', 'evidence_strength', 'rule', 'dimension', 'levels', 'design', 'n_blocks', 'median_diff',
              'sign_test_p', 'direction', 'mk_p', 'slope_per_x', 'agent_authored', 'method', 'n_linked', 'fields_added'):
        if k in e:
            out[k] = e[k]
    if 'excerpt' in out:
        out['excerpt'] = _cut(out['excerpt'], 140)
    for k in ('levels', 'fields_added'):
        if isinstance(out.get(k), list):
            out[k] = [_cut(x, 40) for x in out[k][:4]]
    for k in ('dimension', 'metric', 'verdict', 'rule', 'direction', 'method', 'source', 'sheet', 'anomaly_id',
              'cause_id', 'factor_id', 'id', 'kind'):
        if isinstance(out.get(k), str):
            out[k] = _cut(out[k], 70)
    if isinstance(out.get('plateau'), list):
        out['plateau'] = out['plateau'][:1]
    return out


def _stage_evidence(result):
    ev = result.get('evidence')
    if not isinstance(ev, list) or not ev:
        return None
    orig = len(ev)
    prio = {'anomaly_row': 0, 'factor_comparison': 1, 'metadata_link': 2, 'cause': 3, 'agent_claim': 4, 'trend': 5}
    ranked = sorted(enumerate(ev), key=lambda t: (prio.get(t[1].get('kind') if isinstance(t[1], dict) else None, 6), t[0]))[:30]
    keep_idx = sorted(i for i, _e in ranked)
    out = [_ev_proj(ev[i]) for i in keep_idx if isinstance(ev[i], dict)]
    if out == ev:
        return None
    result['evidence'] = out
    result['evidence_summary'] = {'n_evidence': len(out), 'by_kind': _counts(out), 'original_n_evidence': orig,
                                  'note': 'evidence list capped; original_n_evidence is the full count'}
    return {} if len(out) == orig else {'evidence_omitted': orig - len(out)}


def _trend_proj(t):
    tr = t.get('trend') if isinstance(t.get('trend'), dict) else {}
    cp = t.get('change_point') if isinstance(t.get('change_point'), dict) else {}
    st = t.get('stats') if isinstance(t.get('stats'), dict) else {}
    return {
        'series_id': t.get('series_id'), 'source': _cut(t.get('source') or '', 70), 'sheet': _cut(t.get('sheet') or '', 70),
        'metric': _cut(t.get('metric') or '', 70),
        'dims': _bound(t.get('dims') or {}, max_str=50, max_list=6, max_keys=10),
        'quantity': t.get('quantity'), 'unit_original': t.get('unit_original'), 'unit_canonical': t.get('unit_canonical'),
        'x_column': _cut(t.get('x_column') or '', 50), 'x_kind': t.get('x_kind'), 'n_points': t.get('n_points'),
        'n_gaps': t.get('n_gaps'), 'x_range': _bound(t.get('x_range'), max_str=40, max_list=4, max_keys=4),
        'stats': {k: st.get(k) for k in ('n', 'n_saturated') if k in st},
        'trend': {k: tr.get(k) for k in ('direction', 'slope_per_x', 'total_change', 'mk_Z', 'mk_p', 'significant', 'method') if k in tr},
        'change_point': _bound(cp, max_str=110, max_list=4, max_keys=12) if cp else {},
        'plateau': [_bound(p, max_str=50, max_list=4, max_keys=8) for p in (t.get('plateau') or [])[:2]],
    }


def _stage_trends(result):
    trends = [t for t in (result.get('trends') or []) if isinstance(t, dict)]
    if not trends:
        return None
    orig = len(trends)

    def interesting(t):
        tr = t.get('trend') or {}
        cp = t.get('change_point') or {}
        return bool(tr.get('significant')) or bool(cp.get('significant')) or bool(t.get('plateau'))

    pool = [t for t in trends if interesting(t)]
    rest = [t for t in trends if not interesting(t)]
    detailed_ids = {id(t) for t in (pool[:8] + rest[:max(0, 8 - min(len(pool), 8))])[:8]}
    detailed = [_trend_proj(t) for t in trends if id(t) in detailed_ids]
    extra = [t for t in trends if id(t) not in detailed_ids]
    compact = []
    for t in extra[:24]:
        tr = t.get('trend') or {}
        cp = t.get('change_point') or {}
        compact.append({'series_id': t.get('series_id'), 'source': _cut(t.get('source') or '', 60),
                        'sheet': _cut(t.get('sheet') or '', 60), 'metric': _cut(t.get('metric') or '', 60),
                        'dims': _bound(t.get('dims') or {}, max_str=36, max_list=6, max_keys=10),
                        'n_points': t.get('n_points'), 'direction': tr.get('direction'), 'mk_p': tr.get('mk_p'),
                        'slope_per_x': tr.get('slope_per_x'), 'significant': bool(tr.get('significant')),
                        'change_point_x': cp.get('x') if cp.get('significant') else None,
                        'plateau': bool(t.get('plateau')), 'compact': True})
    omitted = extra[24:]
    agg = {}
    for t in omitted:
        tr = t.get('trend') or {}
        key = '%s|%s' % (t.get('source'), t.get('metric'))
        a = agg.setdefault(key, {'source': _cut(t.get('source') or '', 60), 'metric': _cut(t.get('metric') or '', 60),
                                 'n_series': 0, 'increasing': 0, 'decreasing': 0, 'flat_or_ns': 0,
                                 'with_plateau': 0, 'with_change_point': 0})
        a['n_series'] += 1
        d = tr.get('direction')
        if d == 'increasing':
            a['increasing'] += 1
        elif d == 'decreasing':
            a['decreasing'] += 1
        else:
            a['flat_or_ns'] += 1
        if t.get('plateau'):
            a['with_plateau'] += 1
        if (t.get('change_point') or {}).get('significant'):
            a['with_change_point'] += 1
    result['trends'] = detailed + compact
    if omitted:
        result['trends_group_summary'] = sorted(agg.values(), key=lambda x: (-x['n_series'], str(x['source']), str(x['metric'])))[:24]
    return {'trends_original': orig, 'trends_kept_detailed': len(detailed), 'trends_kept_compact': len(compact),
            'trends_omitted': len(omitted)}


def _cmp_proj(r, keep_blocks=0):
    out = {k: r.get(k) for k in ('id', 'dimension', 'design', 'source', 'sheet', 'metric', 'levels', 'x_column',
                                 'n_blocks', 'n_pairs', 'median_diff', 'mean_diff', 'diff_min', 'diff_max',
                                 'wins', 'sign_test_p', 'verdict') if k in r}
    if isinstance(out.get('metric'), str):
        out['metric'] = _cut(out['metric'], 110)
    if isinstance(out.get('source'), str):
        out['source'] = _cut(out['source'], 70)
    if isinstance(out.get('sheet'), str):
        out['sheet'] = _cut(out['sheet'], 70)
    obs = [b for b in (r.get('outlier_blocks') or [])[:2] if isinstance(b, dict)]
    if obs:
        out['outlier_blocks'] = [_bound(b, max_str=110, max_list=2, max_keys=10) for b in obs]
    if keep_blocks:
        bd = r.get('block_diffs') or []
        if isinstance(bd, list):
            out['block_diffs'] = [_bound(b, max_str=70, max_list=2, max_keys=6) for b in bd[:keep_blocks]]
    return out


def _stage_factor(result):
    changed = {}
    fa = result.get('factor_analysis')
    if isinstance(fa, dict):
        oc = len(fa.get('comparisons') or [])
        on = len(fa.get('comparisons_notable') or [])
        ol = len(fa.get('levels') or [])
        fa['comparisons_notable'] = [_cmp_proj(r) for r in (fa.get('comparisons_notable') or [])[:6] if isinstance(r, dict)]
        fa['comparisons'] = [_cmp_proj(r) for r in (fa.get('comparisons') or [])[:10] if isinstance(r, dict)]
        lvs = []
        for l in (fa.get('levels') or [])[:8]:
            if not isinstance(l, dict):
                continue
            lvs.append({'dimension': l.get('dimension'), 'design': l.get('design'),
                        'source': _cut(l.get('source') or '', 60), 'sheet': _cut(l.get('sheet') or '', 60),
                        'metric': _cut(l.get('metric') or '', 70),
                        'levels': [{k: x.get(k) for k in ('level', 'n_series', 'n_points', 'median') if k in x}
                                   for x in (l.get('levels') or [])[:6] if isinstance(x, dict)]})
        fa['levels'] = lvs
        fa['uncertainties'] = [_bound(u, max_str=180, max_list=4, max_keys=8) for u in (fa.get('uncertainties') or [])[:4]]
        if oc > 10 or on > 6 or ol > 8:
            fa['truncated'] = {'comparisons_original': oc, 'comparisons_kept': len(fa['comparisons']),
                               'comparisons_notable_original': on, 'comparisons_notable_kept': len(fa['comparisons_notable']),
                               'levels_original': ol, 'levels_kept': len(fa['levels']),
                               'note': 'n_comparisons/n_notable/verdict_counts still cover all comparisons'}
            changed.update({'factor_comparisons_omitted': max(0, oc - 10), 'factor_notable_omitted': max(0, on - 6)})
    ann = result.get('annotation_links')
    if isinstance(ann, dict):
        ol = len(ann.get('links') or [])
        om = len(ann.get('metadata_tables') or [])
        ann['links'] = [_bound(x, max_str=140, max_list=4, max_keys=14) for x in (ann.get('links') or [])[:6] if isinstance(x, dict)]
        ann['metadata_tables'] = [_bound(x, max_str=100, max_list=6, max_keys=10) for x in (ann.get('metadata_tables') or [])[:6]]
        ann['notes'] = [_cut(x, 140) for x in (ann.get('notes') or [])[:6]]
        if ol > 6 or om > 6:
            ann['truncated'] = {'links_original': ol, 'links_kept': len(ann['links']),
                                'metadata_tables_original': om, 'metadata_tables_kept': len(ann['metadata_tables'])}
            changed['annotation_links_omitted'] = max(0, ol - 6)
    return changed or None


def _stage_inventory(result):
    changed = {}
    cm = result.get('column_mapping')
    if isinstance(cm, list) and cm:
        out = []
        for c in cm[:8]:
            if not isinstance(c, dict):
                continue
            out.append({'source': _cut(c.get('source') or '', 70), 'sheet': _cut(c.get('sheet') or '', 70),
                        'header_line': c.get('header_line'), 'annotation': bool(c.get('annotation')),
                        'annotation_reason': _cut(c.get('annotation_reason') or '', 80) if c.get('annotation_reason') else None,
                        'roles': _bound(c.get('roles') or {}, max_str=50, max_list=4, max_keys=10),
                        'metrics': [{'column': _cut(m.get('column') or '', 60), 'unit': m.get('unit'),
                                     'canonical_unit': m.get('canonical_unit'), 'quantity': m.get('quantity'),
                                     'factor': m.get('factor'), 'offset': m.get('offset')}
                                    for m in (c.get('metrics') or [])[:6] if isinstance(m, dict)],
                        'other_columns': [_cut(x, 40) for x in (c.get('other_columns') or [])[:8]]})
        if len(cm) > 8:
            changed['column_mapping_omitted'] = len(cm) - 8
        result['column_mapping'] = out
    di = result.get('data_inventory')
    if isinstance(di, list) and di:
        out = []
        for d in di[:16]:
            if not isinstance(d, dict):
                continue
            out.append({'source': _cut(d.get('source') or '', 70), 'sheet': _cut(d.get('sheet') or '', 70),
                        'format': d.get('format'), 'n_rows': d.get('n_rows'), 'n_columns': d.get('n_columns'),
                        'header_line': d.get('header_line'), 'annotation': bool(d.get('annotation')) if d.get('annotation') else None,
                        'notes': [_cut(x, 100) for x in (d.get('notes') or [])[:2]]})
        if len(di) > 16:
            changed['data_inventory_omitted'] = len(di) - 16
        result['data_inventory'] = out
    mi = result.get('materials_inventory')
    if isinstance(mi, list) and mi:
        out = []
        for e in mi[:24]:
            if not isinstance(e, dict):
                continue
            item = {k: e.get(k) for k in ('file', 'kind', 'bytes', 'status', 'tables', 'rows', 'text_chars', 'text_method') if k in e}
            if isinstance(item.get('file'), str):
                item['file'] = _cut(item['file'], 90)
            if e.get('error'):
                item['error'] = _cut(e['error'], 90)
            item['notes'] = [_cut(x, 90) for x in (e.get('notes') or [])[:1]]
            out.append(item)
        if len(mi) > 24:
            changed['materials_inventory_omitted'] = len(mi) - 24
        result['materials_inventory'] = out
    for key, cap, bargs in (('text_sources_summary', 16, {'max_str': 100, 'max_list': 4, 'max_keys': 8}),
                            ('document_evidence', 10, {'max_str': 150, 'max_list': 4, 'max_keys': 10}),
                            ('group_summaries', 12, {'max_str': 80, 'max_list': 3, 'max_keys': 14}),
                            ('conversion_hints', 8, {'max_str': 140, 'max_list': 4, 'max_keys': 8}),
                            ('no_control_scopes', 6, {'max_str': 90, 'max_list': 4, 'max_keys': 10})):
        v = result.get(key)
        if isinstance(v, list) and v:
            if len(v) > cap:
                changed[key + '_omitted'] = len(v) - cap
            result[key] = [_bound(x, **bargs) for x in v[:cap]]
    un = result.get('unit_normalization')
    if isinstance(un, dict):
        conv = un.get('conversions')
        if isinstance(conv, list) and len(conv) > 16:
            un['conversions'] = conv[:16]
            changed['unit_conversions_omitted'] = len(conv) - 16
        un['notes'] = [_cut(x, 140) for x in (un.get('notes') or [])[:10]]
    return changed or None


def _stage_quality(result):
    changed = {}
    dq = result.get('data_quality')
    if isinstance(dq, dict):
        flags = list(dq.get('flags') or [])
        gaps = list(dq.get('gaps') or [])
        dq['flags'] = [_bound(f, max_str=100, max_list=3, max_keys=12) for f in flags[:16]]
        dq['gaps'] = [_bound(g, max_str=100, max_list=3, max_keys=10) for g in gaps[:12]]
        if len(flags) > 16:
            changed['quality_flags_omitted'] = len(flags) - 16
        if len(gaps) > 12:
            changed['quality_gaps_omitted'] = len(gaps) - 12
        if changed:
            dq['truncated'] = {'flags_original': len(flags), 'flags_kept': len(dq['flags']),
                               'gaps_original': len(gaps), 'gaps_kept': len(dq['gaps']),
                               'n_flags': dq.get('n_flags'), 'n_gaps': dq.get('n_gaps')}
    for key, cap in (('clusters', 6), ('shared_timepoints', 6), ('control_scopes', 6), ('series_outliers', 8)):
        v = result.get(key)
        if isinstance(v, list) and len(v) > cap:
            result[key] = [_bound(x, max_str=90, max_list=3, max_keys=12) for x in v[:cap]]
            changed[key + '_omitted'] = len(v) - cap
    return changed or None


def _cause_proj(c):
    out = {'id': c.get('id'), 'rule': c.get('rule'), 'evidence_strength': c.get('evidence_strength'),
           'statement': _cut(c.get('statement') or '', 180), 'status': c.get('status'),
           'confidence': c.get('confidence'),
           'requires_expert_confirmation': bool(c.get('requires_expert_confirmation', True)),
           'target_anomalies': [str(x) for x in (c.get('target_anomalies') or [])[:8]],
           'support': [{'claim': _cut(s.get('claim') if isinstance(s, dict) else s, 120)} for s in (c.get('support') or [])[:3]],
           'against': [_cut(a.get('claim') if isinstance(a, dict) else a, 120) for a in (c.get('against') or [])[:2]],
           'confound_risk': _cut(c.get('confound_risk') or 'see uncertainties', 140),
           'what_would_confirm': _bound(c.get('what_would_confirm'), max_str=110, max_list=3, max_keys=6)
           if c.get('what_would_confirm') not in (None, '') else ''}
    return out


def _step_proj(st):
    tg = st.get('targets') if isinstance(st.get('targets'), dict) else {}
    return {'id': st.get('id'), 'cause_id': st.get('cause_id'), 'action_type': st.get('action_type'),
            'rule': st.get('rule'),
            'targets': {'files': [_cut(x, 60) for x in (tg.get('files') or [])[:3]],
                        'rows': [_cut(str(x), 40) for x in (tg.get('rows') or [])[:5]],
                        'fields': [_cut(str(x), 40) for x in (tg.get('fields') or [])[:3]]},
            'instruction': _cut(st.get('instruction') or '', 160),
            'pass_criterion': _cut(st.get('pass_criterion') or '', 120),
            'fail_action': _cut(st.get('fail_action') or '', 120),
            'estimated_minutes': st.get('estimated_minutes'),
            'owner_hint': _cut(st.get('owner_hint') or '', 60)}


def _next_proj(n):
    le = n.get('linked_evidence')
    if not isinstance(le, str):
        le = _bound(le, max_str=80, max_list=3, max_keys=4)
    return {'id': n.get('id'), 'priority': n.get('priority'), 'change': _cut(n.get('change') or '', 160),
            'rationale': _cut(n.get('rationale') or '', 130),
            'linked_causes': [str(x) for x in (n.get('linked_causes') or [])[:6]],
            'linked_evidence': _cut(le, 100),
            'resource_note': _cut(n.get('resource_note') or '', 100),
            'confirmation_required': n.get('confirmation_required')}


def _stage_causes(result):
    changed = {}
    causes = result.get('cause_candidates')
    if isinstance(causes, list):
        orig = len(causes)
        causes = [_cause_proj(c) for c in causes[:8] if isinstance(c, dict)]
        if orig > 8:
            changed['cause_candidates_omitted'] = orig - 8
        result['cause_candidates'] = causes
    steps = result.get('review_steps')
    if isinstance(steps, list) and steps:
        orig = len(steps)
        cids = [c.get('id') for c in (result.get('cause_candidates') or []) if isinstance(c, dict)]
        cset = set(cids)
        first, others = {}, []
        for st in steps:
            if not isinstance(st, dict):
                continue
            cid = st.get('cause_id')
            if cid in cset and cid not in first:
                first[cid] = st
            else:
                others.append(st)
        sel = [first[c] for c in cids if c in first]
        for st in others:
            if len(sel) >= 12:
                break
            sel.append(st)
        sel = sel[:12]
        keep_ids = {id(x) for x in sel}
        ordered = [_step_proj(st) for st in steps if id(st) in keep_ids and isinstance(st, dict)]
        if len(ordered) < orig:
            changed['review_steps_omitted'] = orig - len(ordered)
        result['review_steps'] = ordered
    nxt = result.get('next_experiments')
    if isinstance(nxt, list) and nxt:
        orig = len(nxt)
        result['next_experiments'] = [_next_proj(x) for x in nxt[:6] if isinstance(x, dict)]
        if orig > 6:
            changed['next_experiments_omitted'] = orig - 6
    return changed or None


def _anom_proj(a):
    attr = a.get('attribution') if isinstance(a.get('attribution'), dict) else {}
    out = {k: a.get(k) for k in ('id', 'kind', 'severity', 'score', 'source', 'sheet', 'row', 'rows', 'metric', 'x',
                                 'y_raw', 'y_value', 'unit_original', 'unit_canonical', 'methods', 'modified_z',
                                 'residual', 'local_residual', 'local_ratio', 'series_id', 'data_index', 'is_control',
                                 'sample', 'batch', 'channel', 'group', 'replicate', 'base') if k in a}
    for k in ('source', 'sheet', 'metric', 'series_id', 'sample', 'batch', 'channel', 'group', 'replicate', 'base',
              'unit_original', 'unit_canonical'):
        if isinstance(out.get(k), str):
            out[k] = _cut(out[k], 60)
    res = _bound(out, max_str=90, max_list=3, max_keys=20)
    res.pop('_more_keys', None)
    res['attribution'] = {k: (attr.get(k) if not isinstance(attr.get(k), str) else _cut(attr.get(k), 70))
                          for k in ('label', 'dimension', 'value', 'cluster_size', 'share') if k in attr}
    return res


def _stage_anomalies(result):
    ans = result.get('anomalies')
    if not isinstance(ans, list):
        return None
    changed = {}
    orig = len(ans)
    kept = [_anom_proj(a) for a in ans[:12] if isinstance(a, dict)]
    if orig > 12:
        changed['anomalies_omitted'] = orig - 12
    if kept != ans:
        result['anomalies'] = kept
    return changed or None


def _stage_narratives(result):
    changed = {}
    fs = result.get('five_sections')
    if isinstance(fs, dict):
        for k in list(fs.keys()):
            v = fs[k]
            if isinstance(v, list):
                orig = len(v)
                fs[k] = [_cut(x, 360) if isinstance(x, str) else _bound(x, max_str=360, max_list=3, max_keys=8) for x in v[:8]]
                if orig > 8:
                    changed['five_sections_omitted'] = changed.get('five_sections_omitted', 0) + (orig - 8)
    for key, cap in (('result_trends', 8), ('result_anomalies', 8), ('cause_narrative', 6)):
        v = result.get(key)
        if isinstance(v, list):
            orig = len(v)
            result[key] = [_cut(x, 380) if isinstance(x, str) else _bound(x, max_str=380, max_list=3, max_keys=8) for x in v[:cap]]
            if orig > cap:
                changed[key + '_omitted'] = orig - cap
    for key, cap in (('limitations', 10), ('uncertainties', 10), ('confirmation_items', 10), ('change_log', 12)):
        v = result.get(key)
        if isinstance(v, list) and len(v) > cap:
            result[key] = [_cut(x, 220) if isinstance(x, str) else _bound(x, max_str=220, max_list=3, max_keys=8) for x in v[:cap]]
            changed[key + '_omitted'] = len(v) - cap
    return changed or None


def _stage_strings(result):
    before = json_bytes(result)

    def walk(o):
        if isinstance(o, str):
            return _cut(o, 320) if len(o) > 320 else o
        if isinstance(o, list):
            out = [walk(x) for x in o[:30]]
            if len(o) > 30:
                out.append('... (+%d omitted)' % (len(o) - 30))
            return out
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items()}
        return o

    protected = ('output_contract', 'summary', 'output_budget', 'status_reasons')
    for k in list(result.keys()):
        if k not in protected:
            result[k] = walk(result[k])
    return {} if json_bytes(result) < before else None


def _resync(result):
    s = result.get('summary')
    if isinstance(s, dict):
        for sk, lk in (('n_anomalies', 'anomalies'), ('n_clusters', 'clusters'), ('n_cause_candidates', 'cause_candidates'),
                       ('n_review_steps', 'review_steps'), ('n_next_experiments', 'next_experiments'),
                       ('n_series_outliers', 'series_outliers')):
            v = result.get(lk)
            if isinstance(v, list):
                s[sk] = len(v)
    ids = {a.get('id') for a in (result.get('anomalies') or []) if isinstance(a, dict)}
    if isinstance(result.get('anomalies'), list):
        for c in result.get('cause_candidates') or []:
            if isinstance(c, dict) and isinstance(c.get('target_anomalies'), list):
                c['target_anomalies'] = [x for x in c['target_anomalies'] if x in ids]
    causes = [c for c in (result.get('cause_candidates') or []) if isinstance(c, dict)]
    if causes:
        cids = {c.get('id') for c in causes}
        steps = [st for st in (result.get('review_steps') or []) if isinstance(st, dict)]
        for st in steps:
            if st.get('cause_id') is not None and st.get('cause_id') not in cids:
                st['cause_id'] = None
        covered = {st.get('cause_id') for st in steps}
        for c in causes:
            cid = c.get('id')
            if cid and cid not in covered:
                steps.append({'id': 'RS-AUTO-%s' % cid, 'cause_id': cid, 'action_type': 'review_and_rerun',
                              'targets': {'files': ['see evidence'], 'rows': [], 'fields': []},
                              'instruction': '复核原因 %s 的支持与反证证据，回读相关原始数据行并记录差异。' % cid,
                              'pass_criterion': '原始数据与统计结果一致，或记录差异并更新原因候选。',
                              'fail_action': '保留为未解释异常，补齐材料后重跑 analyze.py。'})
        result['review_steps'] = steps
        if isinstance(s, dict):
            s['n_review_steps'] = len(steps)
    for a, c in (('possible_causes', 'cause_candidates'), ('follow_up_experiments', 'next_experiments'), ('change_records', 'change_log')):
        if a in result and c in result:
            result[a] = result[c]


_NUCLEAR_LEVELS = (
    {'anomalies': 8, 'cause_candidates': 5, 'review_steps': 8, 'next_experiments': 5, 'trends': 4, 'evidence': 12,
     'clusters': 4, 'shared_timepoints': 4, 'trends_group_summary': 10, 'group_summaries': 6, 'data_inventory': 8,
     'materials_inventory': 10, 'column_mapping': 4, 'document_evidence': 4, 'conversion_hints': 4,
     'text_sources_summary': 8, 'no_control_scopes': 4, 'control_scopes': 4, 'fs': 6, 'fs_chars': 260,
     'str': 140, 'list': 3, 'keys': 36, 'plan_keys': 30},
    {'anomalies': 5, 'cause_candidates': 4, 'review_steps': 6, 'next_experiments': 3, 'trends': 2, 'evidence': 6,
     'clusters': 2, 'shared_timepoints': 2, 'trends_group_summary': 5, 'group_summaries': 4, 'data_inventory': 4,
     'materials_inventory': 6, 'column_mapping': 2, 'document_evidence': 2, 'conversion_hints': 2,
     'text_sources_summary': 4, 'no_control_scopes': 2, 'control_scopes': 2, 'fs': 4, 'fs_chars': 180,
     'str': 110, 'list': 2, 'keys': 24, 'plan_keys': 16},
    {'anomalies': 3, 'cause_candidates': 3, 'review_steps': 5, 'next_experiments': 2, 'trends': 1, 'evidence': 3,
     'clusters': 1, 'shared_timepoints': 1, 'trends_group_summary': 3, 'group_summaries': 2, 'data_inventory': 2,
     'materials_inventory': 3, 'column_mapping': 1, 'document_evidence': 1, 'conversion_hints': 1,
     'text_sources_summary': 2, 'no_control_scopes': 1, 'control_scopes': 1, 'fs': 3, 'fs_chars': 120,
     'str': 90, 'list': 2, 'keys': 18, 'plan_keys': 10},
    {'anomalies': 2, 'cause_candidates': 2, 'review_steps': 3, 'next_experiments': 1, 'trends': 1, 'evidence': 2,
     'clusters': 1, 'shared_timepoints': 1, 'trends_group_summary': 2, 'group_summaries': 1, 'data_inventory': 1,
     'materials_inventory': 2, 'column_mapping': 1, 'document_evidence': 1, 'conversion_hints': 1,
     'text_sources_summary': 1, 'no_control_scopes': 1, 'control_scopes': 1, 'fs': 2, 'fs_chars': 90,
     'str': 70, 'list': 1, 'keys': 14, 'plan_keys': 8},
)


def _nuc_anom(x, lv):
    src_attr = x.get('attribution') if isinstance(x.get('attribution'), dict) else {}
    b = _bound(x, max_str=lv['str'], max_list=lv['list'], max_keys=lv['keys'])
    for k in ('source', 'row', 'metric'):
        if b.get(k) in (None, '') and x.get(k) not in (None, ''):
            b[k] = _cut(x[k], 70) if isinstance(x[k], str) else x[k]
    attr = b.get('attribution') if isinstance(b.get('attribution'), dict) else {}
    if not attr.get('label') and src_attr.get('label'):
        attr = {'label': _cut(src_attr.get('label'), 80)}
        for k in ('dimension', 'value', 'cluster_size', 'share'):
            if k in src_attr:
                attr[k] = _bound(src_attr[k], max_str=60, max_list=2, max_keys=4)
    b['attribution'] = attr
    return b


def _stage_nuclear(result, info, target=None):
    try:
        src = json.loads(json.dumps(result, ensure_ascii=False))
    except Exception:
        src = dict(result)
    keep_keys = ('schema', 'skill', 'case_id', 'case_file', 'status', 'status_reasons', 'summary', 'output_contract',
                 'options_used', 'runtime', 'warnings')
    list_caps = ('anomalies', 'cause_candidates', 'review_steps', 'next_experiments', 'trends', 'evidence', 'clusters',
                 'shared_timepoints', 'trends_group_summary', 'group_summaries', 'data_inventory', 'materials_inventory',
                 'column_mapping', 'document_evidence', 'conversion_hints', 'text_sources_summary', 'no_control_scopes',
                 'control_scopes', 'result_trends', 'result_anomalies', 'cause_narrative', 'sources', 'factor_comparisons',
                 'series_outliers', 'input_files_loaded', 'input_errors')
    dict_keys = ('experiment_plan', 'basis_and_risks', 'factor_analysis', 'annotation_links', 'data_quality',
                 'unit_normalization', 'factor_comparison')

    def build(lv):
        core = {}
        for k in keep_keys:
            if k in src:
                core[k] = src[k]
        for k in ('limitations', 'uncertainties', 'confirmation_items', 'change_log'):
            if isinstance(src.get(k), list):
                core[k] = [_bound(x, max_str=lv['str'], max_list=lv['list'], max_keys=8) for x in src[k][:lv['fs']]]
        fs = src.get('five_sections')
        if isinstance(fs, dict):
            core['five_sections'] = {k: [_cut(x, lv['fs_chars']) if isinstance(x, str) else
                                         _bound(x, max_str=lv['fs_chars'], max_list=lv['list'], max_keys=8) for x in (v or [])[:lv['fs']]]
                                     for k, v in fs.items()}
        if 'evidence_summary' in src:
            core['evidence_summary'] = _bound(src['evidence_summary'], max_str=120, max_list=6, max_keys=10)
        if 'task_context' in src:
            core['task_context'] = _bound(src['task_context'], max_str=400, max_list=4, max_keys=12)
        for key in list_caps:
            v = src.get(key)
            if not isinstance(v, list):
                continue
            cap = lv.get(key, 6)
            if key == 'anomalies':
                core[key] = [_nuc_anom(x, lv) for x in v[:cap] if isinstance(x, dict)]
            elif key == 'cause_candidates':
                core[key] = [_bound(_cause_proj(x), max_str=lv['str'], max_list=lv['list'], max_keys=lv['keys'])
                             for x in v[:cap] if isinstance(x, dict)]
            elif key == 'review_steps':
                core[key] = [_bound(_step_proj(x), max_str=lv['str'], max_list=lv['list'], max_keys=lv['keys'])
                             for x in v[:cap] if isinstance(x, dict)]
            elif key == 'next_experiments':
                core[key] = [_bound(_next_proj(x), max_str=lv['str'], max_list=lv['list'], max_keys=lv['keys'])
                             for x in v[:cap] if isinstance(x, dict)]
            else:
                core[key] = [_bound(x, max_str=lv['str'], max_list=lv['list'], max_keys=lv['keys']) for x in v[:cap]]
        for key in dict_keys:
            if key in src:
                core[key] = _bound(src[key], max_str=lv['str'], max_list=lv['list'] + 1, max_keys=lv['plan_keys'])
        for k in list(src.keys()):
            if k not in core:
                core[k] = _bound(src[k], max_str=lv['str'], max_list=lv['list'], max_keys=min(14, lv['keys']))
        for c in core.get('cause_candidates') or []:
            if isinstance(c, dict):
                if not isinstance(c.get('support'), list) or not c['support']:
                    c['support'] = [{'claim': 'see evidence'}]
                c.setdefault('against', [])
                c['confound_risk'] = c.get('confound_risk') or 'see uncertainties'
                c['requires_expert_confirmation'] = True
                if not isinstance(c.get('evidence_strength'), (int, float)):
                    c['evidence_strength'] = 0.0
        plan = core.get('experiment_plan')
        if isinstance(plan, dict):
            for k in ('hypotheses', 'variables', 'controls', 'steps', 'parameters', 'decision_criteria'):
                if not plan.get(k):
                    plan[k] = [{'note': 'omitted for output budget; see summary'}]
        br = core.get('basis_and_risks')
        if isinstance(br, dict):
            for k in ('basis', 'risks', 'anomaly_handling'):
                if not br.get(k):
                    br[k] = [{'note': 'omitted for output budget'}]
        return core

    for li, lv in enumerate(_NUCLEAR_LEVELS, 1):
        try:
            core = build(lv)
        except Exception as exc:
            info.setdefault('errors', []).append('nuclear%d: %s' % (li, str(exc)[:100]))
            break
        result.clear()
        result.update(core)
        _resync(result)
        if target is None or json_bytes(result) <= target or li == len(_NUCLEAR_LEVELS):
            info['steps'].append('nuclear' if li == 1 else 'nuclear%d' % li)
            info['truncated'] = True
            return
    info['truncated'] = True


def apply_output_budget(result, max_bytes=None, max_report_bytes=None):
    max_bytes = int(max_bytes or MAX_RESULT_BYTES)
    target = max(20000, max_bytes - _MARGIN)
    info = {'result_budget_bytes': max_bytes, 'report_budget_bytes': int(max_report_bytes or MAX_REPORT_BYTES),
            'evidence_budget_bytes': MAX_EVIDENCE_BYTES, 'truncated': False, 'steps': [], 'omitted': {},
            'note': 'deterministic caps; summary counts describe emitted lists; original counts for capped lists are under omitted'}
    if not isinstance(result, dict):
        return result
    steps = []
    try:
        _pre_slim(result, steps)
    except Exception as exc:
        steps.append('pre_slim_error:' + str(exc)[:60])
    if steps:
        info['alias_compactions'] = steps
    if json_bytes(result) > target:
        stages = (('evidence', _stage_evidence), ('trends', _stage_trends), ('factor', _stage_factor),
                  ('inventory', _stage_inventory), ('quality', _stage_quality), ('causes', _stage_causes),
                  ('anomalies', _stage_anomalies), ('narratives', _stage_narratives), ('strings', _stage_strings))
        for name, fn in stages:
            _resync(result)
            if json_bytes(result) <= target:
                break
            try:
                omitted = fn(result)
            except Exception as exc:
                info['steps'].append(name + ':error')
                info.setdefault('errors', []).append('%s: %s' % (name, str(exc)[:100]))
                continue
            if omitted is not None:
                info['steps'].append(name)
                if omitted:
                    info['omitted'].update(omitted)
                info['truncated'] = True
        _resync(result)
        if json_bytes(result) > target:
            try:
                _stage_nuclear(result, info, target)
            except Exception as exc:
                info.setdefault('errors', []).append('nuclear: %s' % str(exc)[:100])
            _resync(result)
    if info['truncated']:
        lim = '输出按预算压缩（result.json 目标 ≤ %d 字节，阶段=%s）：部分明细列表被截断或压缩，截断项与原数量见 output_budget.omitted；summary 计数描述实际输出列表。' % (max_bytes, ','.join(info['steps']) or 'pre_slim')
        lims = list(result.get('limitations') or [])
        if lim not in lims:
            result['limitations'] = lims + [lim]
        unc = list(result.get('uncertainties') or [])
        if not any(isinstance(u, dict) and u.get('topic') == 'output_truncation' for u in unc):
            unc.append({'topic': 'output_truncation', 'level': 'low',
                        'detail': 'result.json was slimmed to stay within the output budget; omitted per-item detail is summarized by counts/aggregates only.'})
            result['uncertainties'] = unc
    result['output_budget'] = info
    info['result_bytes'] = json_bytes(result)
    return result


def finalize_budget(result):
    ob = result.get('output_budget')
    if isinstance(ob, dict):
        ob['result_bytes'] = json_bytes(result)
        return ob['result_bytes']
    return json_bytes(result)


def evidence_payload(result, max_bytes=None):
    max_bytes = int(max_bytes or MAX_EVIDENCE_BYTES)
    ev = result.get('evidence') or []
    out = {'case_id': result.get('case_id'), 'n_evidence': len(ev), 'evidence': ev}
    if json_bytes(out) > max_bytes:
        kept = []
        for e in ev:
            trial = {'case_id': out['case_id'], 'n_evidence': len(ev), 'evidence': kept + [e], 'truncated': True,
                     'note': 'evidence.json capped at %d bytes; full ids stay in result.json' % max_bytes}
            if json_bytes(trial) > max_bytes:
                break
            kept.append(e)
        if not kept and ev:
            kept = [_bound(ev[0], max_str=120, max_list=3, max_keys=12)]
        out['evidence'] = kept
        out['truncated'] = True
        out['note'] = 'evidence.json capped at %d bytes; %d of %d items kept; full ids stay in result.json' % (max_bytes, len(kept), len(ev))
    return out


def cap_report(text, max_bytes=None):
    max_bytes = int(max_bytes or MAX_REPORT_BYTES)
    data = text.encode('utf-8')
    if len(data) <= max_bytes:
        return text
    note = '\n\n> 报告超过输出预算（%d 字节），以下内容已截断；完整结构化结论见 result.json 与 evidence.json。\n' % max_bytes
    limit = max(1, max_bytes - len(note.encode('utf-8')))
    txt = data[:limit].decode('utf-8', errors='ignore')
    if '\n' in txt:
        txt = txt[:txt.rfind('\n')]
    return txt + note
