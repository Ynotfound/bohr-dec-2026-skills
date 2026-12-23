"""Markdown report renderer for experiment-optimize results (stdlib only)."""
from __future__ import annotations

PIPE = chr(92) + '|'
NL = chr(10)


def _s(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'yes' if v else 'no'
    return str(v)


def _cell(v):
    return _s(v).replace('|', PIPE).replace(NL, ' ').strip()


def _table(headers, rows):
    out = ['| ' + ' | '.join(headers) + ' |', '|' + '|'.join(['---'] * len(headers)) + '|']
    for row in rows:
        out.append('| ' + ' | '.join(_cell(x) for x in row) + ' |')
    return out


def _params_text(plan):
    if not isinstance(plan, dict):
        return ''
    pd = plan.get('params_display')
    if isinstance(pd, dict) and pd:
        return ', '.join(k + '=' + _s(v) for k, v in pd.items())
    p = plan.get('params')
    if isinstance(p, dict) and p:
        return ', '.join(k + '=' + _s(v) for k, v in p.items())
    return ''


def _range_text(ar):
    if not isinstance(ar, dict) or not ar:
        return ''
    if ar.get('kind') == 'categorical':
        return ', '.join(str(x) for x in (ar.get('values') or []))
    if ar.get('display'):
        return _s(ar.get('display'))
    if ar.get('min') is not None or ar.get('max') is not None:
        return _s(ar.get('min')) + ' to ' + _s(ar.get('max'))
    return ''


def _plan_table(plans, with_loss=False):
    rows = []
    for i, p in enumerate(plans, 1):
        if not isinstance(p, dict):
            continue
        row = [i, _params_text(p), _s(p.get('response')) + ' ' + _s(p.get('response_unit')), _s(p.get('cost')) + ' ' + _s(p.get('currency'))]
        if with_loss:
            row.append(_s(p.get('loss_vs_optimum')))
        bc = p.get('binding_constraints')
        row.append(', '.join(bc) if bc else '-')
        rows.append(row)
    headers = ['#', 'Parameters', 'Predicted response', 'Cost']
    if with_loss:
        headers.append('Loss vs optimum')
    headers.append('Binding constraints')
    return _table(headers, rows)


def render_baselines(base):
    out = []
    if not isinstance(base, dict):
        return out
    rec = base.get('skill_recommended') or {}
    rows = [['skill_recommended', _s(rec.get('status')), _params_text(rec), _s(rec.get('predicted_response')), _s(rec.get('predicted_cost')), '-', '-']]
    for b in base.get('baselines') or []:
        feas = b.get('feasible_in_original')
        rows.append([b.get('name'), 'feasible' if feas else 'violates case constraints', _params_text(b),
                     _s(b.get('predicted_response')), _s(b.get('predicted_cost')),
                     _s(b.get('response_delta_vs_recommended')), _s(b.get('cost_delta_vs_recommended'))])
    out += _table(['Strategy', 'Feasible in the original case', 'Parameters', 'Predicted response', 'Predicted cost',
                   'Delta response vs recommended', 'Delta cost vs recommended'], rows)
    viol = []
    for b in base.get('baselines') or []:
        for v in b.get('violations_in_original') or []:
            viol.append('- ' + _s(b.get('name')) + ': ' + _s(v))
    if viol:
        out += [''] + viol
    given = base.get('given_candidate_plans') or []
    if given:
        out += ['', 'Given candidate plans:']
        rows = [[g.get('id'), g.get('status'), _s(g.get('n_hard_violations')), _s(g.get('given_response')),
                 _s(g.get('given_cost')), _s(g.get('repaired_to_recommended'))] for g in given]
        out += [''] + _table(['Plan', 'Status', 'Hard violations', 'Given response', 'Given cost', 'Repaired to recommended'], rows)
    return out


def render_markdown(result, baselines=None, title=None):
    r = result if isinstance(result, dict) else {}
    L = []
    L.append('# ' + _s(title or r.get('title') or 'Experiment optimization report'))
    L.append('')
    L.append('- Case: ' + _s(r.get('case_id')))
    L.append('- Status: ' + _s(r.get('status')))
    obj = r.get('objective')
    if isinstance(obj, dict):
        line = '- Objective: ' + _s(obj.get('direction')) + ' ' + _s(obj.get('response_name')) + ' (' + _s(obj.get('unit')) + ')'
        if obj.get('text'):
            line += ' - ' + _s(obj.get('text'))
        L.append(line)
    L.append('')
    if r.get('summary'):
        L += ['## Summary', '', _s(r.get('summary')), '']

    L += ['## Recommended plan', '']
    rp = r.get('recommended_plan')
    if isinstance(rp, dict):
        rows = []
        for p in r.get('parameters') or []:
            rows.append([p.get('name'), _s(p.get('recommended_display') or p.get('recommended')), _s(p.get('unit')),
                         _range_text(p.get('allowed_range')), 'yes' if p.get('is_key_parameter') else 'no'])
        if rows:
            L += _table(['Parameter', 'Recommended', 'Unit', 'Near-optimal range', 'Key parameter'], rows)
            L.append('')
        line = '- Predicted ' + _s(rp.get('response_name')) + ': ' + _s(rp.get('response')) + ' ' + _s(rp.get('response_unit'))
        if rp.get('uncertainty') is not None:
            line += ' (uncertainty ' + _s(rp.get('uncertainty')) + ', ' + _s(rp.get('uncertainty_kind')) + ')'
        L.append(line)
        line = '- Cost: ' + _s(rp.get('cost')) + ' ' + _s(rp.get('currency'))
        if rp.get('time_hours') is not None:
            line += '; time ' + _s(rp.get('time_hours')) + ' h'
        L.append(line)
        L.append('- Binding constraints: ' + (', '.join(rp.get('binding_constraints') or []) or 'none'))
        if rp.get('soft_violations'):
            L.append('- Soft violations: ' + ', '.join(rp.get('soft_violations')))
        L.append('- Extrapolation: ' + ('yes' if rp.get('extrapolation') else 'no'))
        cb = rp.get('cost_breakdown') or []
        if cb:
            L.append('')
            rows = [[c.get('id'), c.get('item'), c.get('unit'), c.get('unit_price'), c.get('quantity'), c.get('cost'), c.get('source')] for c in cb]
            L += _table(['Cost item', 'Unit', 'Unit price', 'Quantity', 'Cost', 'Source'], rows)
    else:
        L.append('No executable plan was produced (status ' + _s(r.get('status')) + ').')
    L.append('')

    alts = r.get('top_alternatives') or []
    if alts:
        L += ['## Top alternatives', ''] + _plan_table(alts) + ['']

    fr = r.get('feasible_region') or {}
    st = fr.get('statistics') or {}
    no = fr.get('near_optimal')
    L += ['## Feasible region and near-optimal band', '']
    if st:
        L.append('- Domain enumerated: ' + _s(st.get('grid_points')) + ' plans; hard-feasible: ' + _s(st.get('hard_feasible'))
                 + '; fully feasible: ' + _s(st.get('fully_feasible')) + '; undetermined: ' + _s(st.get('undetermined'))
                 + '; feasible fraction: ' + _s(st.get('feasible_fraction')) + '.')
    if isinstance(no, dict):
        L.append('- Near-optimal band: best ' + _s(no.get('reference_response')) + ' minus ' + _s(no.get('band')) + ' ('
                 + _s(no.get('band_source')) + '); ' + _s(no.get('count')) + ' plan(s), ' + _s(no.get('share_of_feasible'))
                 + ' of the feasible set; rule: ' + _s(no.get('rule')) + '.')
        pr = no.get('param_ranges') or {}
        rows = []
        for p in r.get('parameters') or []:
            k = p.get('name')
            if k in pr:
                rows.append([k, _range_text(pr[k]), _s(pr[k].get('n_levels'))])
        if rows:
            L.append('')
            L += _table(['Parameter', 'Near-optimal range', 'Levels in band'], rows)
        plans = [p for p in (no.get('plans') or []) if isinstance(p, dict)]
        if plans:
            L += ['', 'Plans inside the near-optimal band:', ''] + _plan_table(plans)
    L.append('')

    sens = r.get('sensitivity') or {}
    items = sens.get('items') or []
    if items:
        L += ['## Sensitivity', '']
        L.append('- Method: ' + _s(sens.get('method')) + '; key threshold: ' + _s(sens.get('key_threshold')) + '; rule: ' + _s(sens.get('key_rule')) + '.')
        L.append('- Key parameters: ' + (', '.join(sens.get('key_parameters') or []) or 'none') + '.')
        rows = [[it.get('param'), _s(it.get('impact')), _s(it.get('impact_ratio')), 'yes' if it.get('key_parameter') else 'no',
                 'yes' if it.get('restricts_feasibility') else 'no', _s(it.get('best_level'))] for it in items]
        L.append('')
        L += _table(['Parameter', 'Impact (response span)', 'Impact ratio', 'Key', 'Restricts feasibility', 'Best level'], rows)
        L.append('')

    tr = r.get('tradeoff') or {}
    front = tr.get('cost_response_frontier') or []
    if front:
        L += ['## Cost-response frontier', '']
        rows = []
        for f in front:
            rows.append([_s(f.get('cost_cap')) + ' ' + _s(f.get('currency')), _s(f.get('response')), _s(f.get('cost')),
                         _s(f.get('loss_vs_optimum')), _params_text(f)])
        L += _table(['Cost cap', 'Best response', 'Plan cost', 'Loss vs optimum', 'Parameters'], rows)
        L.append('')
    return _finish(r, L, baselines)


def _bullets(val):
    out = []
    if isinstance(val, list):
        for v in val:
            if isinstance(v, dict):
                out.append('- ' + '; '.join(_s(k) + ': ' + _s(x) for k, x in v.items()))
            else:
                out.append('- ' + _s(v))
    elif isinstance(val, dict):
        for k, v in val.items():
            out.append('- ' + _s(k) + ': ' + _s(v))
    elif val not in (None, ''):
        out.append('- ' + _s(val))
    return out


def _audit_and_infeasibility(r, L):
    cands = r.get('candidate_plans') or []
    if cands:
        L += ['## Candidate plan audit', '']
        rows = []
        for c in cands:
            ev = c.get('evaluation') or {}
            vids = ', '.join(_s(v.get('id')) for v in (c.get('violations') or [])) or '-'
            rows.append([c.get('id'), c.get('version'), c.get('status'), vids, _s(ev.get('response')), _s(ev.get('cost')), c.get('notes')])
        L += _table(['Plan', 'Version', 'Status', 'Violations', 'Given response', 'Given cost', 'Notes'], rows)
        notes = []
        for c in cands:
            st_c = c.get('status')
            if st_c == 'repaired' and isinstance(c.get('repair'), dict):
                rep = c['repair']
                moves = ', '.join(k + ': ' + _s(v.get('from')) + ' -> ' + _s(v.get('to')) for k, v in (rep.get('changed') or {}).items())
                notes.append('- ' + _s(c.get('id')) + ' repaired to ' + _params_text(rep.get('plan')) + ' (distance ' + _s(rep.get('distance_steps')) + ' level steps; changed ' + moves + '; fully feasible: ' + ('yes' if rep.get('target_is_fully_feasible') else 'no') + ').')
            if st_c == 'invalid':
                notes.append('- ' + _s(c.get('id')) + ' invalid: ' + _s(c.get('reason')))
            if st_c in ('repaired', 'infeasible'):
                for v in c.get('violations') or []:
                    notes.append('- ' + _s(c.get('id')) + ' violation ' + _s(v.get('id')) + ': ' + _s(v.get('detail')))
        if notes:
            L.append('')
            L += notes
        L.append('')
    inf = r.get('infeasibility')
    L += ['## Infeasibility analysis', '']
    if isinstance(inf, dict) and (inf.get('message') or inf.get('relaxations')):
        L.append('- ' + _s(inf.get('message')))
        if inf.get('minimal_conflict_ids'):
            L.append('- Minimal unsatisfiable subset: ' + ', '.join(inf.get('minimal_conflict_ids')))
        if inf.get('drop_one_restores_feasibility'):
            L.append('- Single constraint whose removal restores feasibility: ' + ', '.join(inf.get('drop_one_restores_feasibility')))
        L.append('- Recommended action: ' + _s(inf.get('recommended_action')))
        rel = inf.get('relaxations') or []
        if rel:
            L.append('')
            rows = []
            for x in rel:
                mv = x.get('minimal_violation_point') or {}
                rows.append([x.get('constraint'), x.get('kind'), 'yes' if x.get('drop_alone_restores_feasibility') else 'no', x.get('text'), x.get('needed_change'), _params_text(mv)])
            L += _table(['Constraint', 'Kind', 'Removal restores feasibility', 'Text', 'Needed change', 'Minimal violation point'], rows)
    elif r.get('recommended_plan'):
        L.append('- Not applicable: status is ' + _s(r.get('status')) + ' and a feasible plan exists.')
    else:
        L.append('- No infeasibility details available.')
    L.append('')
    return L


def _finish(r, L, baselines):
    L = _audit_and_infeasibility(r, L)
    ss = r.get('search_strategy') or {}
    L += ['## Staged search plan', '']
    if ss.get('runnable'):
        L.append('- Approach: ' + _s(ss.get('approach')))
        if ss.get('usable_history_rows') is not None:
            L.append('- History rows: ' + _s(ss.get('history_rows_available')) + ' available, ' + _s(ss.get('usable_history_rows')) + ' usable; already measured points: ' + _s(ss.get('already_measured_points')) + '.')
        b = ss.get('budget') or {}
        if b:
            L.append('- Budget: total ' + _s(b.get('total_budget')) + ' ' + _s(b.get('currency')) + '; max runs ' + _s(b.get('max_runs')) + '; batch size ' + _s(b.get('batch_size')) + '; max rounds ' + _s(b.get('max_rounds')) + '; round-1 new cost ' + _s(b.get('round1_new_cost')) + '; worst-case cost ' + _s(b.get('worst_case_cost')) + ' (within budget: ' + _s(b.get('within_budget')) + ', within run budget: ' + _s(b.get('within_run_budget')) + ').')
        rounds = ss.get('rounds') or []
        if rounds:
            r0 = rounds[0]
            rows = []
            for run in r0.get('runs') or []:
                rows.append([run.get('order'), run.get('role'), _params_text(run), _s(run.get('predicted_response')) + ' ' + _s(run.get('response_unit')), _s(run.get('predicted_cost')), 'yes' if run.get('new_run') else 'no', _s(run.get('cumulative_new_cost')), run.get('reason')])
            L.append('')
            L.append('Round ' + _s(r0.get('round')) + ': ' + _s(r0.get('purpose')))
            L.append('')
            L += _table(['Order', 'Role', 'Parameters', 'Predicted response', 'Predicted cost', 'New run', 'Cumulative new cost', 'Reason'], rows)
        if len(rounds) > 1:
            L += ['', 'Later rounds:']
            for rr in rounds[1:]:
                L.append('- Round ' + _s(rr.get('round')) + ': ' + _s(rr.get('purpose')) + ' (budget reserve ' + _s(rr.get('budget_reserve')) + ')')
        sc = ss.get('stop_criteria') or []
        if sc:
            L += ['', 'Stop criteria:', '']
            for c in sc:
                L.append('- ' + _s(c.get('name')) + ': ' + _s(c.get('rule')))
        ad = ss.get('adaptation') or []
        if ad:
            L += ['', 'Adaptation:', '']
            for a in ad:
                L.append('- ' + _s(a))
    else:
        L.append('- Not runnable: ' + _s(ss.get('reason')))
    L.append('')
    ep = r.get('experiment_plan') or {}
    if ep:
        L += ['## Experiment plan', '']
        if ep.get('objective'):
            L.append('- Objective: ' + _s(ep.get('objective')))
        for key, label in (('variables', 'Variables'), ('controls', 'Controls')):
            val = ep.get(key)
            if isinstance(val, list) and val:
                L += ['', label + ':'] + _bullets(val)
            elif isinstance(val, str) and val:
                L.append('- ' + label + ': ' + val)
        if ep.get('controls_note'):
            L.append('- Controls note: ' + _s(ep.get('controls_note')))
        proc = ep.get('procedure') or []
        if proc:
            L += ['', 'Procedure:']
            for i, stp in enumerate(proc, 1):
                L.append(str(i) + '. ' + _s(stp))
        for key, label in (('readout', 'Readout'), ('completion_criteria', 'Completion criteria'), ('missing_information', 'Missing information')):
            val = ep.get(key)
            if isinstance(val, list) and val:
                L += ['', label + ':'] + _bullets(val)
            elif val:
                L.append('- ' + label + ': ' + _s(val))
        L.append('')
    unc = r.get('uncertainty') or {}
    if unc:
        L += ['## Uncertainty', '']
        L.append('- Prediction uncertainty: ' + _s(unc.get('prediction_uncertainty')) + ' (kind: ' + _s(unc.get('uncertainty_kind')) + ')')
        rm = unc.get('response_model') or {}
        if isinstance(rm, dict) and rm:
            bits = [_s(rm.get(k)) for k in ('type', 'r2', 'rmse', 'residual_df', 'n_usable', 'n_excluded') if rm.get(k) is not None]
            if bits:
                L.append('- Response model: ' + '; '.join(bits))
        L.append('- Extrapolation at recommended: ' + _s(unc.get('extrapolation_at_recommended')))
        if unc.get('data_issues'):
            L += ['', 'Data issues:'] + _bullets(unc.get('data_issues'))
        if unc.get('notes'):
            L += ['', 'Notes:'] + _bullets(unc.get('notes'))
        L.append('')
    risks = r.get('risks') or []
    if risks:
        L += ['## Risks', '']
        for x in risks:
            line = '- [' + _s(x.get('id')) + '] ' + _s(x.get('text'))
            if x.get('severity'):
                line += ' (severity: ' + _s(x.get('severity')) + ')'
            if x.get('mitigation'):
                line += '; mitigation: ' + _s(x.get('mitigation'))
            L.append(line)
        L.append('')
    exc = [x for x in (r.get('exception_handling') or []) if isinstance(x, dict) and (x.get('condition') or x.get('action'))]
    if exc:
        L += ['## Exception handling', '']
        for x in exc:
            L.append('- If ' + _s(x.get('condition') or x.get('trigger')) + ': ' + _s(x.get('action')))
        L.append('')
    conf = r.get('confirmations') or []
    if conf:
        L += ['## Pending confirmations', '']
        for x in conf:
            L.append('- [' + _s(x.get('category')) + '] ' + _s(x.get('item')) + ' (status: ' + _s(x.get('status')) + ')')
        L.append('')
    assum = r.get('assumptions') or []
    if assum:
        L += ['## Assumptions', ''] + _bullets(assum) + ['']
    ev = r.get('evidence') or {}
    if isinstance(ev, dict) and (ev.get('items') or []):
        L += ['## Evidence', '']
        for x in ev.get('items') or []:
            L.append('- ' + _s(x.get('item')) + (' (source: ' + _s(x.get('source')) + ')' if x.get('source') else ''))
        L.append('')
    if baselines is not None:
        L += ['## Comparison with baselines', '']
        L += render_baselines(baselines)
        L.append('')
    prov = r.get('provenance') or {}
    if prov:
        tool = prov.get('tool') or {}
        L += ['## Provenance', '']
        L.append('- Tool: ' + _s(tool.get('name')) + ' ' + _s(tool.get('version')) + '; spec sha256: ' + _s(prov.get('spec_sha256')))
        ver = prov.get('verification')
        if isinstance(ver, dict):
            L.append('- Internal check: ' + ('passed' if ver.get('passed') else 'FAILED') + ' (' + str(len(ver.get('checks') or [])) + ' checks)')
        recs = prov.get('change_records') or []
        if recs:
            L += ['', 'Change records:'] + _bullets(recs)
        L.append('')
    return NL.join(L).rstrip() + NL
