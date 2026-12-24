'''Constrained optimisation over a finite parameter grid: scan, audit, trade-offs and search planning.'''
from __future__ import annotations

import copy
import json
from decimal import Decimal

import opt_io
import opt_model
import opt_normalize
from opt_io import D, InputError, num_text, json_value

TOOL = 'optplan.py'
VERSION = '1.0.0'


def _jnum(x):
    if x is None:
        return None
    return json_value(x)


def _pdisp(dom, v):
    if dom['kind'] == 'numeric':
        unit = dom.get('unit') or ''
        return num_text(v) + (' ' + unit if unit else '')
    return str(v)


def _pv_tuple(model, pv):
    return tuple(pv[d['name']] for d in model.params)


def _obj_key(model, resp, cost):
    if resp is None:
        obj = (1, Decimal(0))
    else:
        obj = (0, -resp if model.direction == 'maximize' else resp)
    c = cost if cost is not None else Decimal('1e100')
    return (obj, c)


def _rank(model, r):
    return (_obj_key(model, r['response'], r['cost']), _pv_tuple(model, r['params']))


def _term_json(t):
    return {'id': t['id'], 'item': t['item'], 'unit': t['unit'], 'unit_price': json_value(t['unit_price']),
            'quantity': json_value(t['quantity']), 'cost': json_value(t['cost']), 'source': t.get('source', '')}


def constraint_json(c):
    out = {'id': c['id'], 'kind': c['kind'], 'severity': c['severity'], 'text': c.get('text', ''),
           'source': c.get('source', ''), 'auto': bool(c.get('auto'))}
    if c['kind'] == 'bound':
        out['param'] = c['param']
        out['min'] = _jnum(c.get('min'))
        out['max'] = _jnum(c.get('max'))
        if c.get('strict'):
            out['strict'] = True
    if c['kind'] in ('max_cost', 'max_time'):
        out['value'] = _jnum(c.get('value'))
    return out


def scan_grid(model):
    rows = []
    for pv in opt_model.grid_points(model):
        ev = model.evaluate_point(pv)
        viol = [v['id'] for v in ev['violations']]
        excess = {}
        for v in ev['violations']:
            if v.get('excess') is not None:
                excess[v['id']] = v['excess']
        rows.append({'params': pv, 'response': ev['response'], 'cost': ev['cost'], 'time': ev['time_total'],
                     'feasible_hard': ev['feasible_hard'], 'feasible': ev['feasible'],
                     'n_violations': len(viol), 'violation_ids': viol, 'excess': excess,
                     'soft_ids': [v['id'] for v in ev['soft_violations']], 'n_soft': len(ev['soft_violations']),
                     'undetermined': ev['undetermined'], 'extrapolation': ev['extrapolation'], 'errors': ev['errors']})
    return rows


def _neighbor_indices(d, v):
    vals = d['values']
    if d['kind'] == 'numeric':
        v = D(v)
        if v in d['index']:
            idx = d['index'][v]
            return [i for i in (idx - 1, idx + 1) if 0 <= i < len(vals)]
        k = 0
        while k < len(vals) and vals[k] < v:
            k += 1
        return [i for i in (k - 1, k) if 0 <= i < len(vals)]
    idx = d['index'].get(v)
    if idx is None:
        return []
    return [i for i in (idx - 1, idx + 1) if 0 <= i < len(vals)]


def binding_constraints(model, pv, center_bad):
    active = []
    for d in model.params:
        vals = d['values']
        for i in _neighbor_indices(d, pv[d['name']]):
            q = dict(pv)
            q[d['name']] = vals[i]
            qev = model.evaluate_point(q)
            for item in qev['violations'] + qev['soft_violations']:
                cid = item['id']
                if cid not in center_bad and cid not in active:
                    active.append(cid)
    order = [c['id'] for c in model.constraints]
    return [cid for cid in order if cid in active]


def _uncertainty_kind(model, ev):
    if ev['uncertainty'] is None:
        return 'none'
    if model.response['kind'] == 'expression':
        return 'declared'
    return 'surrogate_prediction_se'


def make_plan(model, pv, ev, pid=None, role=None, bind=False, extra_viol=None, extra_soft=None):
    viol = [v['id'] for v in ev['violations']]
    for x in (extra_viol or []):
        if x not in viol:
            viol.append(x)
    soft = [v['id'] for v in ev['soft_violations']]
    for x in (extra_soft or []):
        if x not in soft:
            soft.append(x)
    out = {'id': pid, 'role': role,
           'params': {n: json_value(v) for n, v in pv.items()},
           'params_display': {d['name']: _pdisp(d, pv[d['name']]) for d in model.params},
           'response': _jnum(ev['response']), 'response_name': model.response_name, 'response_unit': model.response_unit,
           'uncertainty': _jnum(ev['uncertainty']), 'uncertainty_kind': _uncertainty_kind(model, ev),
           'extrapolation': bool(ev['extrapolation']), 'cost': _jnum(ev['cost']), 'currency': model.currency,
           'cost_breakdown': [_term_json(t) for t in ev['cost_breakdown']], 'time_hours': _jnum(ev['time_total']),
           'extra_responses': {k: json_value(v) for k, v in ev['extra'].items()},
           'violations': viol, 'soft_violations': soft}
    if bind:
        out['binding_constraints'] = binding_constraints(model, pv, set(viol) | set(soft))
    return out


def near_optimal_analysis(model, pool, best):
    if not pool or best is None:
        return None
    maximize = model.direction == 'maximize'
    ref = best['response']
    if model.tolerance is not None:
        band = model.tolerance
        band_source = 'declared response tolerance'
    else:
        spread = max(r['response'] for r in pool) - min(r['response'] for r in pool)
        if ref != 0:
            band = abs(ref) * Decimal('0.02')
        else:
            band = spread * Decimal('0.05')
        band_source = 'default: 2% of |best response| (no tolerance declared)'
    if maximize:
        near_rows = [r for r in pool if r['response'] >= ref - band]
        rule = 'keep feasible plans with response >= best - band'
    else:
        near_rows = [r for r in pool if r['response'] <= ref + band]
        rule = 'keep feasible plans with response <= best + band'
    near_rows = sorted(near_rows, key=lambda r: _rank(model, r))
    pr = {}
    for d in model.params:
        name = d['name']
        vals = [r['params'][name] for r in near_rows]
        if d['kind'] == 'numeric':
            lo, hi = min(vals), max(vals)
            unit = (' ' + d['unit']) if d['unit'] else ''
            disp = num_text(lo) + unit + (' to ' + num_text(hi) + unit if hi != lo else '')
            entry = {'kind': 'numeric', 'min': json_value(lo), 'max': json_value(hi), 'n_levels': len(set(vals)), 'display': disp}
        else:
            lv = sorted(set(vals))
            entry = {'kind': 'categorical', 'values': lv, 'n_levels': len(lv)}
        entry['recommended'] = json_value(best['params'][name])
        pr[name] = entry
    return {'reference_response': json_value(ref), 'band': json_value(band), 'band_source': band_source, 'rule': rule,
            'count': len(near_rows), 'share_of_feasible': round(len(near_rows) / len(pool), 4) if pool else 0.0,
            'param_ranges': pr,
            'plans': [{'params': {n: json_value(v) for n, v in r['params'].items()},
                       'params_display': {d['name']: _pdisp(d, r['params'][d['name']]) for d in model.params},
                       'response': json_value(r['response']), 'cost': json_value(r['cost']), 'soft_violations': r['soft_ids']} for r in near_rows[:12]],
            'plans_truncated': len(near_rows) > 12}


def cost_tradeoff(model, pool, best_resp, limit=15):
    if not pool or best_resp is None:
        return []
    maximize = model.direction == 'maximize'
    srt = sorted(pool, key=lambda r: (r['cost'] if r['cost'] is not None else Decimal('1e100'),
                                      _obj_key(model, r['response'], r['cost'])[0][1], _pv_tuple(model, r['params'])))
    frontier = []
    best_so_far = None
    for r in srt:
        better = best_so_far is None or (r['response'] > best_so_far if maximize else r['response'] < best_so_far)
        if better:
            frontier.append(r)
            best_so_far = r['response']
    if len(frontier) > limit:
        idxs = sorted(set(int(round(i * (len(frontier) - 1) / float(limit - 1))) for i in range(limit)))
        frontier = [frontier[i] for i in idxs]
    out = []
    for r in frontier:
        loss = (best_resp - r['response']) if maximize else (r['response'] - best_resp)
        if loss < 0:
            loss = Decimal(0)
        out.append({'cost_cap': json_value(r['cost']), 'currency': model.currency,
                    'params': {n: json_value(v) for n, v in r['params'].items()},
                    'params_display': {d['name']: _pdisp(d, r['params'][d['name']]) for d in model.params},
                    'response': json_value(r['response']), 'cost': json_value(r['cost']), 'loss_vs_optimum': json_value(loss)})
    return out


def sensitivity_analysis(model, pool):
    out = {'method': 'one-at-a-time over feasible grid points: for each parameter level, the best feasible response at that level; impact = range of those best responses',
           'key_threshold': 0.2,
           'key_rule': 'key_parameter if impact >= 20% of the feasible response range, or if the parameter has levels with no feasible plan at all',
           'key_parameters': [], 'items': []}
    if not pool:
        return out
    maximize = model.direction == 'maximize'
    resps = [r['response'] for r in pool]
    spread = max(resps) - min(resps)
    items = []
    for d in model.params:
        name = d['name']
        by_level = {}
        for r in pool:
            by_level.setdefault(r['params'][name], []).append(r)
        levels = []
        best_by_level = []
        for lv in d['values']:
            rs = by_level.get(lv, [])
            if rs:
                b = sorted(rs, key=lambda r: _rank(model, r))[0]
                best_by_level.append(b['response'])
                levels.append({'value': json_value(lv), 'display': _pdisp(d, lv), 'feasible_points': len(rs),
                               'best_response': json_value(b['response']), 'min_cost': json_value(min(r['cost'] for r in rs))})
            else:
                levels.append({'value': json_value(lv), 'display': _pdisp(d, lv), 'feasible_points': 0, 'best_response': None, 'min_cost': None})
        if best_by_level:
            impact = max(best_by_level) - min(best_by_level)
            ratio = float(impact / spread) if spread > 0 else 0.0
            target = max(best_by_level) if maximize else min(best_by_level)
            best_lv = None
            for l in levels:
                if l['feasible_points'] > 0 and l['best_response'] == json_value(target):
                    best_lv = l['value']
                    break
        else:
            impact, ratio, best_lv = None, None, None
        restricts = any(l['feasible_points'] == 0 for l in levels) and any(l['feasible_points'] > 0 for l in levels)
        key = bool((ratio is not None and ratio >= 0.2) or restricts)
        items.append({'param': name, 'unit': d['unit'], 'kind': d['kind'],
                      'impact': json_value(impact) if impact is not None else None,
                      'impact_ratio': round(ratio, 4) if ratio is not None else None, 'key_parameter': key,
                      'restricts_feasibility': restricts, 'best_level': best_lv, 'levels': levels})
        if key:
            out['key_parameters'].append(name)
    items.sort(key=lambda x: (-(x['impact_ratio'] if x['impact_ratio'] is not None else -1.0), x['param']))
    out['items'] = items
    out['feasible_response_range'] = {'min': json_value(min(resps)), 'max': json_value(max(resps)), 'spread': json_value(spread)}
    return out


def _plan_domain_issues(model, pv):
    spec_params = {p['name']: p for p in model.spec.get('parameters') or []}
    issues = []
    for d in model.params:
        name = d['name']
        v = pv[name]
        sp = spec_params.get(name, {})
        enumerated = sp.get('values') is not None or sp.get('fixed') is not None
        if d['kind'] == 'categorical':
            if v not in d['index']:
                issues.append({'id': 'D_' + name + '_level', 'detail': f'{name}={v!r} is not one of the declared levels {d["values"]}'})
        elif enumerated:
            if v not in d['index']:
                issues.append({'id': 'D_' + name + '_level', 'detail': f'{name}={num_text(v)} is not one of the allowed levels listed in the case'})
        elif d['step'] is not None and d['min_bound'] is not None:
            lo, hi = d['min_bound'], d['max_bound']
            if v >= lo and (hi is None or v <= hi):
                k = (v - lo) / d['step']
                if k != k.to_integral_value():
                    issues.append({'id': 'D_' + name + '_level', 'detail': f'{name}={num_text(v)} is inside the range but not on the declared step grid (min {num_text(lo)}, step {num_text(d["step"])})'})
    return issues


def _eval_candidate(model, plan):
    pv = {}
    missing = []
    bad = []
    given = plan.get('params') or {}
    for d in model.params:
        name = d['name']
        raw = given.get(name)
        if raw is None:
            missing.append(name)
            continue
        if d['kind'] == 'numeric':
            if isinstance(raw, bool) or not opt_model._is_numeric(raw):
                bad.append(f'{name}={raw!r} is not numeric')
                continue
            pv[name] = D(raw)
        else:
            pv[name] = str(raw)
    if missing or bad:
        reasons = []
        if missing:
            reasons.append('missing parameter(s): ' + ', '.join(missing))
        reasons.extend(bad)
        return None, None, [], '; '.join(reasons)
    ev = model.evaluate_point(pv)
    issues = _plan_domain_issues(model, pv)
    return pv, ev, issues, None


def audit_candidates(model, rows, best):
    plans = model.spec.get('candidate_plans') or []
    repair_pool = [r for r in rows if r['feasible_hard']]
    best_key = _pv_tuple(model, best['params']) if best is not None else None
    out = []
    for plan in plans:
        pv, ev, issues, invalid = _eval_candidate(model, plan)
        base = {'id': plan.get('id'), 'version': plan.get('version', ''), 'notes': plan.get('notes', ''), 'source': plan.get('source', '')}
        if invalid is not None:
            base.update({'status': 'invalid', 'reason': invalid,
                         'given_params': {n: json_value(v) for n, v in (plan.get('params') or {}).items()},
                         'violations': [], 'repair': None, 'equals_recommended': False})
            out.append(base)
            continue
        viol_items = [{'id': v['id'], 'detail': v['detail']} for v in ev['violations']]
        for x in issues:
            viol_items.append({'id': x['id'], 'detail': x['detail']})
        soft_ids = [v['id'] for v in ev['soft_violations']]
        hard_ok = (not ev['undetermined']) and (not viol_items)
        base['given_params'] = {n: json_value(v) for n, v in pv.items()}
        base['given_params_display'] = {d['name']: _pdisp(d, pv[d['name']]) for d in model.params}
        base['evaluation'] = {'response': _jnum(ev['response']), 'cost': _jnum(ev['cost']), 'time_hours': _jnum(ev['time_total']),
                              'extrapolation': bool(ev['extrapolation']), 'response_error': ev['response_error'], 'errors': list(ev['errors'])}
        if hard_ok:
            base['status'] = 'feasible'
            base['violations'] = []
            base['soft_violations'] = soft_ids
            base['plan'] = make_plan(model, pv, ev, pid=plan.get('id'), role='candidate_feasible', bind=False)
            base['equals_recommended'] = bool(best_key is not None and _pv_tuple(model, pv) == best_key)
            base['repair'] = None
            out.append(base)
            continue
        base['violations'] = viol_items
        base['soft_violations'] = soft_ids
        if not repair_pool:
            base['status'] = 'infeasible'
            base['repair'] = None
            base['equals_recommended'] = False
            out.append(base)
            continue
        best_rep = None
        for r in repair_pool:
            dist = opt_model.plan_distance(model, pv, r['params'])
            key = (dist, 0 if r['feasible'] else 1, _rank(model, r))
            if best_rep is None or key < best_rep[0]:
                best_rep = (key, r)
        dist = best_rep[0][0]
        r = best_rep[1]
        rev = model.evaluate_point(r['params'])
        rplan = make_plan(model, r['params'], rev, pid=str(plan.get('id')) + '_repaired', role='repaired', bind=False)
        changed = {n: {'from': json_value(pv[n]), 'to': json_value(r['params'][n])} for n in pv if pv[n] != r['params'][n]}
        base['status'] = 'repaired'
        base['repair'] = {'distance_steps': round(float(dist), 3), 'n_params_changed': len(changed), 'changed': changed,
                          'target_is_fully_feasible': bool(r['feasible']), 'plan': rplan}
        base['equals_recommended'] = bool(best_key is not None and _pv_tuple(model, r['params']) == best_key)
        out.append(base)
    return out


def _describe_relaxation(model, c, ex, r):
    kind = c['kind']
    if kind == 'max_cost':
        return 'raise the cost limit from ' + num_text(c['value']) + ' to at least ' + num_text(c['value'] + ex) + ' (+' + num_text(ex) + ' ' + model.currency + ')'
    if kind == 'max_time':
        return 'raise the time limit from ' + num_text(c['value']) + ' h to at least ' + num_text(c['value'] + ex) + ' h (+' + num_text(ex) + ' h)'
    if kind == 'bound':
        p = c['param']
        v = r['params'][p]
        return 'relax the bound of ' + p + ' so that ' + p + '=' + num_text(v) + ' is allowed (excess ' + num_text(ex) + ' in parameter units)'
    return 'relax constraint ' + c['id'] + ' by at least ' + num_text(ex) + ' (excess over its limit)'


def infeasibility_analysis(model, rows):
    hard = [c for c in model.constraints if c['severity'] == 'hard']
    hard_ids = [c['id'] for c in hard]
    cmap = {c['id']: c for c in model.constraints}
    order = {cid: i for i, cid in enumerate(hard_ids)}

    def sat(ids):
        idset = set(ids)
        for r in rows:
            if r['undetermined']:
                continue
            if not (idset & set(r['violation_ids'])):
                return True
        return False

    core = list(hard_ids)
    if sat(core):
        core = []
    else:
        for cid in list(hard_ids):
            trial = [x for x in core if x != cid]
            if not sat(trial):
                core = trial
    drop_one = []
    for c in hard:
        cid = c['id']
        if sat([x for x in hard_ids if x != cid]):
            drop_one.append(cid)
    core_sorted = sorted(core, key=lambda x: order[x])
    relaxations = []
    for cid in core_sorted:
        c = cmap[cid]
        witnesses = [r for r in rows if (not r['undetermined']) and set(r['violation_ids']) <= {cid}]
        best_w = None
        for r in witnesses:
            ex = r['excess'].get(cid)
            key = ((0, ex) if ex is not None else (1, Decimal(0)), _rank(model, r))
            if best_w is None or key < best_w[0]:
                best_w = (key, r)
        entry = {'constraint': cid, 'kind': c['kind'], 'text': c.get('text', ''), 'auto': bool(c.get('auto')),
                 'source': c.get('source', ''), 'drop_alone_restores_feasibility': cid in drop_one}
        if best_w is not None:
            r = best_w[1]
            ex = r['excess'].get(cid)
            entry['minimal_violation_point'] = {
                'params': {n: json_value(v) for n, v in r['params'].items()},
                'params_display': {d['name']: _pdisp(d, r['params'][d['name']]) for d in model.params},
                'response': _jnum(r['response']), 'cost': _jnum(r['cost']),
                'excess': json_value(ex) if ex is not None else None}
            if ex is not None:
                entry['needed_change'] = _describe_relaxation(model, c, ex, r)
            else:
                entry['needed_change'] = 'drop or rewrite constraint ' + cid + ' (' + str(c.get('text', c['kind'])) + '); no numeric excess is defined for this constraint kind'
        else:
            entry['needed_change'] = 'drop or rewrite constraint ' + cid + '; no point in the domain violates only this constraint'
        relaxations.append(entry)
    message = ('No plan in the finite domain satisfies all ' + str(len(hard_ids)) + ' hard constraints. Minimal unsatisfiable subset of constraints: ' + str(core_sorted) + '.')
    if drop_one:
        message += ' Dropping any single constraint in ' + str(drop_one) + ' restores feasibility; see relaxations.'
    else:
        message += ' No single-constraint drop restores feasibility; relax the listed conflict jointly or widen the parameter domains.'
    if rows and all(r['undetermined'] for r in rows):
        message += ' Every grid point failed evaluation (see diagnostics); fix the response model or history data first.'
    return {'hard_constraints': len(hard_ids), 'minimal_conflict_ids': core_sorted,
            'minimal_conflict': [constraint_json(cmap[cid]) for cid in core_sorted],
            'drop_one_restores_feasibility': drop_one, 'relaxations': relaxations, 'message': message,
            'escalate_to_human': True,
            'recommended_action': 'Do not run any candidate plan. Ask the constraint owner to approve one of the relaxations (or widen the domains), encode the approved change in the spec override, and re-run the solver.'}


def measured_keys(model, rows_by_key):
    keys = set()
    for rec in model.spec.get('history') or []:
        rp = rec.get('params') or {}
        pv = {}
        ok = True
        for d in model.params:
            v = rp.get(d['name'])
            if v is None:
                ok = False
                break
            if d['kind'] == 'numeric':
                if not opt_model._is_numeric(v):
                    ok = False
                    break
                pv[d['name']] = D(v)
            else:
                pv[d['name']] = str(v)
        if ok:
            k = _pv_tuple(model, pv)
            if k in rows_by_key:
                keys.add(k)
    return keys


def build_search_plan(model, rows, best_row, pool):
    spec = model.spec
    s = spec.get('search') or {}
    if best_row is None:
        return {'runnable': False,
                'reason': 'no feasible plan exists in the domain; resolve the constraint conflict (see infeasibility) before scheduling runs',
                'budget': {'total_budget': _jnum(model.total_budget), 'currency': model.currency}}
    rows_by_key = {_pv_tuple(model, r['params']): r for r in rows}
    measured = measured_keys(model, rows_by_key)
    total_budget = D(s['total_budget']) if s.get('total_budget') is not None else model.total_budget
    max_runs = None
    if s.get('run_budget') is not None:
        max_runs = int(D(s['run_budget']))
    elif isinstance(model.booking, dict):
        for k in ('max_runs', 'run_budget', 'max_experiments', 'runs'):
            if model.booking.get(k) is not None:
                max_runs = int(D(model.booking.get(k)))
                break
    batch = int(D(s['batch_size'])) if s.get('batch_size') is not None else 2
    batch = max(1, batch)
    max_rounds = int(D(s['max_rounds'])) if s.get('max_rounds') is not None else 3
    max_rounds = max(1, max_rounds)
    if max_runs is None:
        max_runs = batch * max_rounds
    if max_runs < 1:
        max_runs = 1
    ordered = sorted(pool, key=lambda r: _rank(model, r))
    picked = [best_row]
    picked_keys = {_pv_tuple(model, best_row['params'])}
    while len(picked) < min(batch, max_runs):
        cand = None
        for r in ordered:
            if _pv_tuple(model, r['params']) in picked_keys:
                continue
            if all(opt_model.plan_distance(model, r['params'], p['params']) >= 2.0 for p in picked):
                cand = r
                break
        if cand is None:
            for r in ordered:
                if _pv_tuple(model, r['params']) in picked_keys:
                    continue
                cand = r
                break
        if cand is None:
            break
        picked.append(cand)
        picked_keys.add(_pv_tuple(model, cand['params']))
    runs = []
    cum = Decimal(0)
    for i, r in enumerate(picked):
        k = _pv_tuple(model, r['params'])
        already = k in measured
        ev = model.evaluate_point(r['params'])
        cost = r['cost'] if r['cost'] is not None else Decimal(0)
        if not already:
            cum += cost
        role = 'confirm_recommended' if i == 0 else 'diverse_alternative'
        reason = 'highest-predicted-response feasible plan' if i == 0 else 'feasible runner-up at least 2 level steps away from earlier picks, to probe model curvature'
        runs.append({'order': i + 1, 'role': role,
                     'params': {n: json_value(v) for n, v in r['params'].items()},
                     'params_display': {d['name']: _pdisp(d, r['params'][d['name']]) for d in model.params},
                     'predicted_response': _jnum(ev['response']), 'response_unit': model.response_unit,
                     'predicted_uncertainty': _jnum(ev['uncertainty']),
                     'predicted_cost': _jnum(r['cost']), 'already_measured': already, 'new_run': not already,
                     'cumulative_new_cost': json_value(cum), 'reason': reason})
    round1_new_cost = cum
    resp_name = model.response_name or 'response'
    R = best_row['response']
    if model.tolerance is not None:
        tol = model.tolerance
        tol_src = 'declared response tolerance'
    else:
        tol = abs(R) * Decimal('0.02') if R != 0 else Decimal(0)
        tol_src = 'default 2% of predicted optimum (no tolerance declared in the case)'
    if s.get('improvement_tolerance') is not None:
        imp_tol = D(s['improvement_tolerance'])
        imp_src = 'declared in search.improvement_tolerance'
    else:
        imp_tol = tol
        imp_src = 'same as the response tolerance'
    best_ev = model.evaluate_point(best_row['params'])
    u0 = best_ev['uncertainty']
    u0_src = 'prediction uncertainty of the recommended plan'
    if u0 is None:
        u0 = tol
        u0_src = 'no prediction uncertainty available; fell back to the response tolerance'
    contra = max(3 * u0, tol)
    if contra == 0:
        contra = (abs(R) * Decimal('0.05')) if R != 0 else Decimal(1)
        u0_src += '; tolerance and uncertainty are zero, so 5% of the predicted response was used instead'
    maximize = model.direction == 'maximize'
    if maximize:
        accept_rule = 'stop and accept when the measured ' + resp_name + ' of the recommended plan is >= ' + num_text(R - tol) + ' ' + model.response_unit + ' (predicted ' + num_text(R) + ' minus tolerance ' + num_text(tol) + ') and every hard constraint still holds'
    else:
        accept_rule = 'stop and accept when the measured ' + resp_name + ' of the recommended plan is <= ' + num_text(R + tol) + ' ' + model.response_unit + ' (predicted ' + num_text(R) + ' plus tolerance ' + num_text(tol) + ') and every hard constraint still holds'
    stop_criteria = [
        {'name': 'accept_optimum', 'rule': accept_rule.strip(), 'threshold': json_value(tol), 'threshold_source': tol_src},
        {'name': 'contradiction', 'rule': 'pause and do not accept if |measured - predicted| > ' + num_text(contra) + ' ' + model.response_unit + ' (3x the prediction uncertainty; source: ' + u0_src + ')', 'threshold': json_value(contra)},
        {'name': 'no_improvement', 'rule': 'stop if the best observed feasible ' + resp_name + ' improves by less than ' + num_text(imp_tol) + ' ' + model.response_unit + ' over the previous round', 'threshold': json_value(imp_tol), 'threshold_source': imp_src},
        {'name': 'rounds', 'rule': 'stop after at most ' + str(max_rounds) + ' round(s) of the staged search'},
        {'name': 'budget', 'rule': ('stop when planned new runs reach ' + str(max_runs) + ' or cumulative new cost would exceed the total budget ' + num_text(total_budget) + ' ' + model.currency) if total_budget is not None else ('stop when planned new runs reach ' + str(max_runs))},
        {'name': 'observed_infeasibility', 'rule': 'stop and re-check prices, bookings and constraints if a run violates a hard constraint in practice (e.g. measured cost or instrument time exceeds the contract)'}]
    round1_new_runs = len([x for x in runs if x['new_run']])
    planned_new_runs = min(round1_new_runs + (max_rounds - 1) * min(batch, max_runs), max_runs)
    worst_case_cost = round1_new_cost * max_rounds
    within_budget = None if total_budget is None else bool(worst_case_cost <= total_budget)
    budget = {'currency': model.currency, 'total_budget': _jnum(total_budget), 'max_runs': max_runs, 'batch_size': batch,
              'max_rounds': max_rounds, 'round1_new_cost': json_value(round1_new_cost),
              'worst_case_cost': json_value(worst_case_cost), 'planned_new_runs_worst_case': planned_new_runs,
              'within_budget': within_budget, 'within_run_budget': bool(planned_new_runs <= max_runs),
              'note': 'worst_case_cost assumes every planned round costs as much as round 1; costs use the contract prices in the case input'}
    rounds = [{'round': 1, 'purpose': 'confirm the recommended optimum and probe one diverse feasible alternative',
               'runs': runs, 'round_cost': json_value(round1_new_cost), 'cumulative_cost': json_value(round1_new_cost)}]
    for rr in range(2, max_rounds + 1):
        template = [{'role': 'confirm_refitted_optimum', 'description': 'recommended plan returned by re-running optplan.py solve with the updated history'}]
        if min(batch, max_runs) >= 2:
            template.append({'role': 'diverse_alternative', 'description': 'highest-ranked feasible alternative that differs from all already measured points'})
        rounds.append({'round': rr, 'purpose': 'after appending new records and re-solving, confirm the refitted optimum',
                       'runs': template, 'budget_reserve': json_value(round1_new_cost)})
    adaptation = [
        'After each round, append the measured records to the case history (parameter values, response, sd, unit) and re-run: python3 scripts/optplan.py solve --case <case.json> --spec <spec.json> --out <result.json>.',
        'If a surrogate model is in use it refits automatically; more rows shrink the prediction standard error.',
        'If a measured response contradicts the stated response expression by more than the contradiction threshold, switch to a surrogate by removing response.expression in the spec override and re-solving.',
        'If an actual price, booking limit or instrument capability differs from the case contract, update resource / constraints in the spec override and re-solve before spending more budget.']
    desc = model.response.get('description') if model.response['kind'] == 'surrogate' else None
    return {'runnable': True,
            'approach': 'staged confirmation: run the predicted optimum first, then refit and expand only if the accept criterion fails',
            'history_rows_available': len(model.spec.get('history') or []),
            'usable_history_rows': desc.get('n_usable') if desc else None,
            'already_measured_points': len(measured), 'budget': budget, 'rounds': rounds,
            'stop_criteria': stop_criteria, 'adaptation': adaptation}


def _jtxt(x):
    if x is None:
        return 'n/a'
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, (int, float)):
        return num_text(D(str(x)))
    return str(x)


def build_experiment_plan(model, spec, rec_plan, near, search, status):
    variables = []
    for d in model.params:
        entry = {'name': d['name'], 'unit': d['unit'], 'role': d['role'], 'domain_kind': d['kind'], 'n_levels': len(d['values']),
                 'source': d['source'],
                 'recommended': rec_plan['params'][d['name']] if rec_plan else None,
                 'recommended_display': rec_plan['params_display'].get(d['name']) if rec_plan else None}
        if d['kind'] == 'numeric':
            if len(d['values']) <= 15:
                entry['domain_values'] = [json_value(v) for v in d['values']]
            else:
                entry['domain_range'] = {'min': json_value(d['values'][0]), 'max': json_value(d['values'][-1])}
            if d['step'] is not None:
                entry['step'] = json_value(d['step'])
        else:
            entry['domain_values'] = list(d['values'])
        if near and d['name'] in near['param_ranges']:
            r = near['param_ranges'][d['name']]
            if r['kind'] == 'numeric':
                entry['allowed_range'] = {'min': r['min'], 'max': r['max'], 'n_levels': r['n_levels'], 'display': r['display']}
            else:
                entry['allowed_range'] = {'values': r['values'], 'n_levels': r['n_levels']}
        variables.append(entry)
    procedure = []
    if rec_plan is not None:
        procedure.append({'step': 1, 'action': 'set_parameters_and_measure', 'params': rec_plan['params'],
                          'params_display': rec_plan['params_display'],
                          'measure': {'response_name': model.response_name, 'unit': model.response_unit,
                                      'method': model.measurement or 'not specified in the case input'},
                          'expected_response': rec_plan['response'], 'expected_cost': rec_plan['cost'],
                          'expected_time_hours': rec_plan['time_hours']})
    if isinstance(search, dict) and search.get('runnable') and search.get('rounds'):
        for run in search['rounds'][0].get('runs', [])[1:]:
            procedure.append({'step': len(procedure) + 1, 'action': 'run_alternative', 'role': run['role'],
                              'params': run['params'], 'params_display': run['params_display'],
                              'expected_response': run['predicted_response'], 'expected_cost': run['predicted_cost']})
    procedure.append({'step': len(procedure) + 1, 'action': 'compare_with_prediction',
                      'rule': 'apply search_strategy.stop_criteria to the measured values; append records and re-solve if the accept criterion is not met'})
    controls = spec.get('controls') or []
    if isinstance(controls, str):
        controls = [controls]
    gaps = []
    if not spec.get('objective_text'):
        gaps.append('research objective / hypothesis text was not found in the case input; state it from task.md')
    if not controls:
        gaps.append('control arm(s) are not present in the normalized spec; add them from the case materials or a spec override')
    if not model.measurement:
        gaps.append('measurement method for the response is not specified in the case input')
    if model.tolerance is None:
        gaps.append('acceptable fluctuation (tolerance) is not declared; default 2% bands were used')
    if model.response['kind'] == 'surrogate':
        dd = model.response.description
        gaps.append('response is predicted by a ' + str(dd.get('type')) + ' surrogate fitted to ' + str(dd.get('n_usable')) + ' history rows; no analytic response model was given')
        if dd.get('n_excluded'):
            gaps.append(str(dd['n_excluded']) + ' history row(s) were excluded; see diagnostics.data_issues')
    if spec.get('unsupported_constraints'):
        gaps.append('constraints not enforced (could not be normalized): ' + ', '.join(spec['unsupported_constraints']))
    completion = []
    if rec_plan is not None:
        completion.append('Recommended parameter values, allowed fluctuation ranges and expected response, cost and time are reported; every value lies inside its declared domain.')
        completion.append('The predicted response and cost are traceable to the case definitions (see response_metrics and resources).')
    else:
        completion.append('No executable plan is claimed; the constraint conflict, relaxation options and escalation are reported.')
    completion.append('Every hard constraint has been checked against the recommended plan (recommended_plan.violations and soft_violations).')
    completion.append('Search strategy states the first runs, the adaptation rule and numeric stop criteria.')
    completion.append('Items in confirmations stay pending_confirmation until a responsible person approves them.')
    res_summary = {'currency': model.currency, 'budget_per_run': _jnum(model.budget), 'total_budget': _jnum(model.total_budget),
                   'time_budget_hours': _jnum(model.time_budget), 'booking': model.booking,
                   'terms': [{'id': t['id'], 'item': t['item'], 'unit': t['unit'], 'unit_price': json_value(t['unit_price'])}
                             for t in model.terms]}
    if not spec.get('hypothesis_text'):
        gaps.append('research hypothesis was not stated explicitly in the case input; confirm it from task.md')
    return {'objective': spec.get('objective_text') or '',
            'hypothesis': spec.get('hypothesis_text') or '',
            'variables': variables, 'controls': controls,
            'controls_note': '' if controls else 'No control arm was given in the case input; add controls from the case materials or mark them as missing.',
            'procedure': procedure,
            'resources': res_summary,
            'readout': {'response_name': model.response_name, 'unit': model.response_unit, 'direction': model.direction,
                        'measurement': model.measurement, 'tolerance': _jnum(model.tolerance),
                        'tolerance_source': 'declared in the case' if model.tolerance is not None else 'not declared; default bands used',
                        'uncertainty': rec_plan['uncertainty'] if rec_plan else None,
                        'uncertainty_kind': rec_plan['uncertainty_kind'] if rec_plan else None},
            'completion_criteria': completion, 'missing_information': gaps}


def _internal_check(model, result):
    rec = result.get('recommended_plan')
    if not isinstance(rec, dict):
        return {'passed': True, 'checks': [{'name': 'recommended_point_recheck', 'status': 'skipped', 'detail': 'no recommended plan (status ' + str(result.get('status')) + ')'}]}
    pv = {}
    for d in model.params:
        v = rec['params'].get(d['name'])
        pv[d['name']] = D(v) if d['kind'] == 'numeric' else str(v)
    ev = model.evaluate_point(pv)
    checks = []
    ok = True
    for label, got, want in (('response', ev['response'], rec['response']), ('cost', ev['cost'], rec['cost']), ('time_hours', ev['time_total'], rec['time_hours'])):
        if got is None and want is None:
            checks.append({'name': label, 'status': 'pass', 'detail': 'both none'})
            continue
        if got is None or want is None:
            ok = False
            checks.append({'name': label, 'status': 'fail', 'detail': 'missing value'})
            continue
        same = float(got) == float(want)
        if not same:
            ok = False
        checks.append({'name': label, 'status': 'pass' if same else 'fail', 'detail': num_text(got) + ' vs stored ' + _jtxt(want)})
    viol = [v['id'] for v in ev['violations']]
    same_v = viol == list(rec.get('violations') or [])
    if not same_v:
        ok = False
    checks.append({'name': 'violations', 'status': 'pass' if same_v else 'fail', 'detail': str(viol)})
    return {'passed': ok, 'checks': checks}


def build_spec(raw, spec_override=None, source_name=''):
    auto = opt_normalize.normalize_case(raw, source_name)
    spec = opt_normalize.merge_spec(auto, spec_override) if spec_override is not None else auto
    errs = opt_normalize.validate_spec(spec)
    if errs:
        raise InputError('invalid case specification: ' + '; '.join(errs))
    return spec


def solve_case(raw, spec_override=None, source_name='', compose=False):
    spec = build_spec(raw, spec_override, source_name)
    model = opt_model.Model(spec)
    result = solve_model(model)
    if compose:
        try:
            result = compose_result(spec, result, None)
            ver = verify_result(spec, result)
            prov = result.get('provenance')
            if isinstance(prov, dict):
                prov['verification'] = ver
                recs = prov.get('change_records')
                if isinstance(recs, list):
                    recs.append('solve: output_contract fields were mapped in the same run (--contract)')
        except Exception as exc:
            diag = result.get('diagnostics') if isinstance(result, dict) else None
            if isinstance(diag, dict):
                diag.setdefault('warnings', []).append('contract mapping skipped: ' + type(exc).__name__ + ': ' + str(exc)[:200])
            prov = result.get('provenance') if isinstance(result, dict) else None
            recs = prov.get('change_records') if isinstance(prov, dict) else None
            if isinstance(recs, list):
                recs.append('solve: --contract mapping/verification failed (' + type(exc).__name__ + '); the solved canonical result was kept')
    return result, model


def _short_text(s, limit=180):
    t = ' '.join(str(s or '').split())
    return t if len(t) <= limit else t[:limit - 3].rstrip() + '...'


def _validation_block(model, spec, rec_plan):
    rec_viol = set(rec_plan['violations']) if rec_plan else set()
    rec_soft = set(rec_plan['soft_violations']) if rec_plan else set()
    constraints_list = []
    for c in model.constraints:
        cid = c.get('id')
        cj = {'id': cid, 'kind': c.get('kind'), 'severity': c.get('severity')}
        if c.get('auto'):
            cj['auto'] = True
        if c.get('kind') == 'bound':
            cj['param'] = c.get('param')
            if c.get('min') is not None:
                cj['min'] = _jnum(c.get('min'))
            if c.get('max') is not None:
                cj['max'] = _jnum(c.get('max'))
            if c.get('strict'):
                cj['strict'] = True
        elif c.get('kind') in ('max_cost', 'max_time'):
            cj['value'] = _jnum(c.get('value'))
        elif c.get('kind') in ('expr', 'linear', 'implies', 'not_both', 'allowed', 'forbidden'):
            cj['expr'] = _short_text(c.get('text', ''), 160)
        if rec_plan is None:
            cj['status_on_recommended'] = 'not_evaluated'
        elif cid in rec_viol:
            cj['status_on_recommended'] = 'violated'
        elif cid in rec_soft:
            cj['status_on_recommended'] = 'violated_soft'
        else:
            cj['status_on_recommended'] = 'satisfied'
        constraints_list.append(cj)
    dom_issues = []
    if rec_plan is not None:
        pv_rec = {}
        for d in model.params:
            v = rec_plan['params'].get(d['name'])
            pv_rec[d['name']] = D(v) if d['kind'] == 'numeric' else str(v)
        dom_issues = _plan_domain_issues(model, pv_rec)
    auto_checks = [{'id': c['id'], 'status': c['status_on_recommended']} for c in constraints_list]
    auto_checks.append({'id': 'D_all_parameters', 'status': 'not_evaluated' if rec_plan is None else ('violated' if dom_issues else 'satisfied')})
    if dom_issues:
        for a in auto_checks:
            if a['id'] == 'D_all_parameters':
                a['detail'] = '; '.join(_short_text(x.get('detail'), 120) for x in dom_issues)
    violated = [a['id'] for a in auto_checks if a['status'] == 'violated']
    soft = [a['id'] for a in auto_checks if a['status'] == 'violated_soft']
    if rec_plan is None:
        val_status = 'no_plan_to_validate'
    elif violated:
        val_status = 'hard_violation_found'
    elif soft:
        val_status = 'soft_violations_only'
    else:
        val_status = 'all_automated_checks_passed'
    req = []
    for v in (spec.get('validation_requirements') or []):
        e = {'id': v.get('id'), 'item': _short_text(v.get('item', ''), 200), 'status': v.get('status') or 'required'}
        if v.get('method'):
            e['method'] = _short_text(v.get('method'), 120)
        if v.get('owner'):
            e['owner'] = _short_text(v.get('owner'), 80)
        if v.get('source'):
            e['source'] = _short_text(v.get('source'), 80)
        req.append(e)
    validation = {'status': val_status, 'required_checks': req, 'automated_checks': auto_checks,
                  'violated': violated, 'violated_soft': soft,
                  'note': 'automated_checks list every hard/soft constraint status on the recommended plan plus one parameter-domain check; required_checks come from the case input and stay with their owners'}
    return constraints_list, validation


def solve_model(model, with_baselines=True):
    spec = model.spec
    rows = scan_grid(model)
    grid_n = len(rows)
    hard_feas = [r for r in rows if r['feasible_hard']]
    all_feas = [r for r in rows if r['feasible']]
    undetermined = [r for r in rows if r['undetermined']]
    status = 'no_feasible'
    pool = []
    best = None
    if all_feas:
        status = 'optimal'
        pool = all_feas
        best = sorted(all_feas, key=lambda r: _rank(model, r))[0]
    elif hard_feas:
        status = 'feasible_with_soft_violations'
        pool = hard_feas
        best = sorted(hard_feas, key=lambda r: (r['n_soft'], _rank(model, r)))[0]
    elif grid_n > 0 and len(undetermined) == grid_n:
        status = 'undetermined'
    statistics = {'grid_points': grid_n, 'hard_feasible': len(hard_feas), 'fully_feasible': len(all_feas),
                  'undetermined': len(undetermined), 'hard_infeasible': grid_n - len(hard_feas) - len(undetermined),
                  'feasible_fraction': round(len(all_feas) / grid_n, 4) if grid_n else 0.0}
    rec_plan = None
    alternative_rows = []
    near = None
    tradeoff = []
    sensitivity = sensitivity_analysis(model, pool)
    infeas = None
    warnings = list(model.warnings)
    if best is not None:
        ev = model.evaluate_point(best['params'])
        rec_plan = make_plan(model, best['params'], ev, role='recommended', bind=True)
        best_key = _pv_tuple(model, best['params'])
        ordered = sorted(pool, key=lambda r: _rank(model, r))
        for r in ordered:
            if _pv_tuple(model, r['params']) == best_key:
                continue
            if len(alternative_rows) >= 3:
                break
            alternative_rows.append(r)
        near = near_optimal_analysis(model, pool, best)
        tradeoff = cost_tradeoff(model, pool, best['response'])
        if near is not None:
            rec_plan['allowed_range'] = near['param_ranges']
    else:
        infeas = infeasibility_analysis(model, rows)
        if status == 'undetermined':
            infeas['recommended_action'] = 'No plan could be evaluated. Provide a usable response expression or valid history rows (see diagnostics.data_issues and diagnostics.response_model), then re-run the solver.'
    alternatives = []
    for r in alternative_rows:
        aev = model.evaluate_point(r['params'])
        ap = make_plan(model, r['params'], aev, role='alternative', bind=False)
        if near is not None:
            ap['allowed_range'] = near['param_ranges']
        alternatives.append(ap)
    candidates = audit_candidates(model, rows, best)
    search = build_search_plan(model, rows, best, pool)
    if isinstance(search, dict) and search.get('runnable') and search.get('budget', {}).get('within_budget') is False:
        warnings.append('search budget: worst-case planned cost exceeds total_budget; reduce max_rounds/batch_size or raise total_budget in the spec override')
    exp_plan = build_experiment_plan(model, spec, rec_plan, near, search, status)
    data_issues = list(model.response.description.get('excluded') or []) if model.response['kind'] == 'surrogate' else []
    if model.response['kind'] == 'expression':
        response_model = {'type': 'expression', 'expression': spec['response'].get('expression'),
                          'uncertainty': _jnum(model.response.get('uncertainty')),
                          'uncertainty_kind': 'declared' if model.response.get('uncertainty') is not None else 'none'}
    else:
        response_model = model.response.description
    sources = []
    seen = set()

    def add_src(kind, ref, note=''):
        if not ref:
            return
        key = (kind, str(ref))
        if key in seen:
            return
        seen.add(key)
        sources.append({'kind': kind, 'reference': str(ref), 'note': note[:200]})

    for e in spec.get('evidence') or []:
        add_src('case_material', e.get('source', ''), str(e.get('item', '')))
    for d in model.params:
        add_src('parameter_definition', d.get('source', ''))
    for c in model.constraints:
        if not c.get('auto'):
            add_src('constraint_definition', c.get('source', ''))
    for t in model.terms:
        add_src('price_or_booking_term', t.get('source', ''))
    add_src('response_definition', (spec.get('response') or {}).get('source', ''))
    evidence = {'items': list(spec.get('evidence') or []), 'sources': sources,
                'note': 'sources are copied from the case input; verify locators against the provided materials before citing them'}
    risks = [dict(r) for r in (spec.get('risks') or [])]
    auto_risks = []

    def add_risk(text, severity, mitigation):
        auto_risks.append({'id': 'AR' + str(len(auto_risks) + 1), 'text': text, 'severity': severity, 'mitigation': mitigation, 'source': 'optplan.py generated'})

    if model.response['kind'] == 'expression':
        add_risk('Predicted responses come from the response expression stated in the case input; real measurements may deviate from this model.', 'medium', 'Confirm the recommended plan with one run and apply the contradiction stop criterion in search_strategy.stop_criteria.')
    else:
        add_risk('Predicted responses come from a fitted ' + str(response_model.get('type')) + ' surrogate model, not from first-principles knowledge.', 'medium', 'Only trust predictions inside the observed history ranges; follow the staged search plan and refit after each round.')
    if rec_plan is not None and rec_plan.get('extrapolation'):
        add_risk('The recommended plan lies outside the range covered by history data (extrapolation).', 'high', 'Treat the predicted response as unreliable; run the plan first as a confirmation experiment or add history rows.')
    if data_issues:
        add_risk(str(len(data_issues)) + ' history record(s) were excluded as unusable.', 'low', 'Review diagnostics.data_issues and correct or re-measure those records.')
    if spec.get('unsupported_constraints'):
        add_risk('Some constraints could not be normalized and are NOT enforced: ' + ', '.join(spec['unsupported_constraints']) + '.', 'high', 'Encode them manually in the spec override (see references/input-spec.md) and re-solve.')
    if status == 'feasible_with_soft_violations' and rec_plan is not None:
        add_risk('No plan satisfies all soft constraints; the recommendation violates: ' + ', '.join(rec_plan['soft_violations']) + '.', 'medium', 'Review the soft constraints with their owner or accept the violation explicitly.')
    if status in ('no_feasible', 'undetermined'):
        add_risk('No executable plan could be produced (status ' + status + ').', 'high', 'Do not run; follow exception_handling and escalate to the constraint owner.')
    add_risk('Costs and times are planning estimates from the contract prices and bookings stated in the case input, not vendor quotes.', 'low', 'Confirm prices and availability with the facility before committing budget.')
    risks.extend(auto_risks)
    confirmations = []
    for c in spec.get('confirmations') or []:
        cc = dict(c)
        cc.setdefault('source', 'case_input')
        confirmations.append(cc)

    def add_conf(cat, item, owner=''):
        confirmations.append({'category': cat, 'item': item, 'owner': owner, 'status': 'pending_confirmation', 'source': 'optplan.py default'})

    add_conf('safety', 'Review the recommended parameter values against safety data sheets, material limits and equipment safety envelopes before any run.', 'lab safety officer / PI')
    add_conf('equipment', 'Confirm the instrument can accept the recommended setpoints and that the required booking slot is available.', 'instrument manager')
    add_conf('expert', 'Confirm the unit prices, quantities and booking limits used for cost and time (the case contract is a planning scenario, not a binding quote).', 'lab manager / procurement')
    if model.response['kind'] == 'surrogate':
        add_conf('expert', 'Review the fitted surrogate model and its data exclusions before treating predicted responses as measured facts.', 'domain expert')
    if spec.get('unsupported_constraints'):
        add_conf('expert', 'Encode and confirm the constraints that the solver could not enforce: ' + ', '.join(spec['unsupported_constraints']) + '.', 'constraint owner')
    if status in ('no_feasible', 'undetermined'):
        add_conf('expert', 'Approve one relaxation of the conflicting constraints (see infeasibility.relaxations) or widen the parameter domains, then re-run the solver.', 'constraint owner')
    exceptions = []
    for x in spec.get('exceptions') or []:
        xx = dict(x)
        xx.setdefault('source', 'case_input')
        exceptions.append(xx)
    exceptions.append({'condition': 'no plan satisfies all hard constraints (status = no_feasible)', 'action': 'do not execute any candidate; present infeasibility.relaxations to the owner and re-solve only after an approved change is encoded in the spec override', 'trigger': 'solver status = no_feasible', 'source': 'optplan.py generated'})
    exceptions.append({'condition': 'a measured response contradicts the prediction', 'action': 'pause and do not accept the plan; append the measured record, re-solve (refit surrogate if used) and escalate if the conflict persists', 'trigger': 'see search_strategy.stop_criteria entry contradiction', 'source': 'optplan.py generated'})
    exceptions.append({'condition': 'history data is missing or inconsistent', 'action': 'check diagnostics.data_issues; invalid rows are excluded automatically and a surrogate cannot be fitted without enough usable rows', 'trigger': 'data_issues not empty or no usable history rows', 'source': 'optplan.py generated'})
    if spec.get('unsupported_constraints'):
        exceptions.append({'condition': 'a constraint could not be normalized', 'action': 'do not treat the result as complete; encode the constraint in the spec override and re-run', 'trigger': 'diagnostics.unsupported_constraints is not empty', 'source': 'optplan.py generated'})
    if status == 'feasible_with_soft_violations':
        exceptions.append({'condition': 'soft constraints cannot all be met together with the hard constraints', 'action': 'the recommendation minimises the number of violated soft constraints first, then the objective; confirm with the owner whether the violation is acceptable', 'trigger': 'solver status = feasible_with_soft_violations', 'source': 'optplan.py generated'})
    assumptions = [str(a) for a in (spec.get('assumptions') or []) if isinstance(a, str)]
    assumptions.append('Response values are model predictions from the case definitions (analytic expression or fitted surrogate), not measured results.')
    assumptions.append('The candidate set is the finite parameter domain built from the case; the reported optimum is exact over this enumerated domain.')
    assumptions.append('Costs and times are planning estimates computed from the stated prices, quantities and bookings, not vendor quotes or guarantees.')
    if model.tolerance is None:
        assumptions.append('No response tolerance was declared; near-optimal bands default to 2% of the best predicted response.')
    if model.response['kind'] == 'surrogate':
        assumptions.append('Surrogate predictions are supported only inside the observed history ranges; categorical levels without history data cannot be predicted.')
    uncertainty = {'prediction_uncertainty': rec_plan['uncertainty'] if rec_plan else None,
                   'uncertainty_kind': rec_plan['uncertainty_kind'] if rec_plan else None,
                   'response_model': response_model,
                   'extrapolation_at_recommended': rec_plan['extrapolation'] if rec_plan else None,
                   'data_issues': data_issues, 'notes': []}
    if model.response['kind'] == 'expression':
        uncertainty['notes'].append('Predictions equal the analytic response expression from the case input; no fitting error exists, but model error against reality is unquantified unless an uncertainty is declared.')
    else:
        uncertainty['notes'].append('Predictions come from the fitted surrogate; see response_model for r2, rmse, residual_df and the prediction standard error formula.')
    if model.tolerance is None:
        uncertainty['notes'].append('No response tolerance declared; near-optimal band defaulted to 2% of the best predicted response.')
    if spec.get('unsupported_constraints'):
        uncertainty['notes'].append('Unsupported constraints are not enforced: ' + ', '.join(spec['unsupported_constraints']))
    parameters = []
    for d in model.params:
        entry = {'name': d['name'], 'unit': d['unit'], 'role': d['role'], 'kind': d['kind'], 'n_levels': len(d['values']),
                 'recommended': rec_plan['params'][d['name']] if rec_plan else None,
                 'recommended_display': rec_plan['params_display'].get(d['name']) if rec_plan else None,
                 'is_key_parameter': d['name'] in (sensitivity.get('key_parameters') or []), 'source': d['source']}
        if d['kind'] == 'numeric':
            entry['domain'] = {'min': json_value(d['values'][0]), 'max': json_value(d['values'][-1]), 'n_levels': len(d['values'])}
            if d['step'] is not None:
                entry['domain']['step'] = json_value(d['step'])
            if len(d['values']) <= 15:
                entry['domain']['values'] = [json_value(v) for v in d['values']]
        else:
            entry['domain'] = {'values': list(d['values'])}
        if near is not None and d['name'] in near['param_ranges']:
            entry['allowed_range'] = near['param_ranges'][d['name']]
        parameters.append(entry)
    resources = {'currency': model.currency, 'budget_per_run': _jnum(model.budget), 'total_budget': _jnum(model.total_budget),
                 'time_budget_hours': _jnum(model.time_budget),
                 'terms': [{'id': t['id'], 'item': t['item'], 'unit': t['unit'], 'unit_price': json_value(t['unit_price']), 'source': t['source']} for t in model.terms],
                 'time_model': ('expression: ' + str(spec['resource'].get('time_expr'))) if isinstance(spec['resource'].get('time_expr'), str) else ('hour-priced terms' if model._has_time_model() else 'none'),
                 'recommended_cost': rec_plan['cost'] if rec_plan else None,
                 'recommended_cost_breakdown': rec_plan['cost_breakdown'] if rec_plan else [],
                 'recommended_time_hours': rec_plan['time_hours'] if rec_plan else None,
                 'budget_remaining_after_recommended': (json_value(model.budget - best['cost']) if (model.budget is not None and best is not None and best['cost'] is not None) else None),
                 'booking': model.booking}
    response_metrics = {'response_name': model.response_name, 'unit': model.response_unit, 'direction': model.direction,
                        'measurement': model.measurement, 'tolerance': _jnum(model.tolerance),
                        'tolerance_source': 'declared' if model.tolerance is not None else 'not declared',
                        'model': response_model,
                        'recommended_prediction': rec_plan['response'] if rec_plan else None,
                        'recommended_prediction_uncertainty': rec_plan['uncertainty'] if rec_plan else None,
                        'extra_responses': [{'name': er['name'], 'unit': er['unit']} for er in model.extra_responses]}
    if status in ('optimal', 'feasible_with_soft_violations') and rec_plan is not None:
        brief = ', '.join(k + '=' + v for k, v in rec_plan['params_display'].items())
        binding = rec_plan.get('binding_constraints') or []
        times = (_jtxt(rec_plan['time_hours']) + ' h') if rec_plan['time_hours'] is not None else 'n/a'
        if status == 'optimal':
            summary = ('Enumerated ' + str(grid_n) + ' plans in the finite domain; ' + str(len(all_feas)) + ' satisfy every hard and soft constraint. Recommended: ' + brief + ' -> ' + str(rec_plan['response_name']) + ' = ' + _jtxt(rec_plan['response']) + ' ' + rec_plan['response_unit'] + ' (predicted), cost ' + _jtxt(rec_plan['cost']) + ' ' + model.currency + ', time ' + times + '. Binding constraints: ' + (', '.join(binding) if binding else 'none') + '. Candidate plans audited: ' + str(len(candidates)) + '; see candidate_plans, tradeoff and search_strategy.')
        else:
            summary = ('No plan satisfies every soft constraint; ' + str(len(hard_feas)) + ' plans satisfy all hard constraints. Recommended the hard-feasible plan with the fewest soft violations: ' + brief + ' -> ' + str(rec_plan['response_name']) + ' = ' + _jtxt(rec_plan['response']) + ' ' + rec_plan['response_unit'] + ' (predicted), cost ' + _jtxt(rec_plan['cost']) + ' ' + model.currency + '; soft violations: ' + (', '.join(rec_plan['soft_violations']) or 'none') + '.')
    else:
        summary = (infeas['message'] + ' ' + infeas['recommended_action']) if infeas else 'No feasible plan found.'
    change_records = ['normalized the input case into a solver spec: ' + str(len(model.params)) + ' parameters, ' + str(len(model.constraints)) + ' constraints (' + str(sum(1 for c in model.constraints if c['auto'])) + ' auto-generated from domains and resource contract)']
    for c in spec.get('constraints') or []:
        if c.get('kind') == 'unsupported':
            change_records.append('constraint ' + str(c.get('id')) + ' could not be normalized and is not enforced: ' + json.dumps(c.get('raw'), ensure_ascii=False)[:300])
    for cand in candidates:
        if cand.get('status') == 'repaired':
            rep = cand['repair']
            moves = ', '.join(k + ': ' + str(v['from']) + ' -> ' + str(v['to']) for k, v in rep['changed'].items())
            change_records.append('candidate ' + str(cand['id']) + ' violated ' + str(len(cand['violations'])) + ' constraint(s) and was repaired to the nearest feasible plan (distance ' + str(rep['distance_steps']) + ' level steps): ' + moves)
        elif cand.get('status') == 'invalid':
            change_records.append('candidate ' + str(cand['id']) + ' is invalid: ' + str(cand.get('reason')))
        elif cand.get('status') == 'infeasible':
            change_records.append('candidate ' + str(cand['id']) + ' is hard-infeasible and no feasible plan exists for repair')
    if model.response['kind'] == 'surrogate':
        change_records.append('response model: ' + str(response_model.get('type')) + ' fitted to ' + str(response_model.get('n_usable')) + ' usable rows, ' + str(response_model.get('n_excluded')) + ' excluded')
    for it in data_issues[:10]:
        change_records.append('history record ' + str(it.get('id')) + ' excluded: ' + str(it.get('reason')))
    change_records.append('enumerated ' + str(grid_n) + ' grid points; ' + str(len(all_feas)) + ' fully feasible, ' + str(len(hard_feas)) + ' hard feasible; status=' + status)
    for w in warnings:
        change_records.append('warning: ' + w)
    prov = {'tool': {'name': TOOL, 'version': VERSION}, 'input_file': str(spec.get('source_file') or ''),
            'spec_sha256': opt_io.sha256_text(opt_io.dump_json(spec, pretty=False)), 'generated_at': None,
            'determinism_note': 'no timestamps, randomness or locale-dependent formatting are used; identical inputs produce identical output',
            'change_records': change_records}
    diagnostics = {'statistics': dict(statistics), 'spec_notes': list(spec.get('notes') or []), 'warnings': list(warnings),
                   'unsupported_constraints': list(spec.get('unsupported_constraints') or []),
                   'constraints_applied': [constraint_json(c) for c in model.constraints], 'data_issues': data_issues,
                   'parameter_domains': [{'name': d['name'], 'kind': d['kind'], 'n_levels': len(d['values']),
                                          'values': ([json_value(v) for v in d['values']][:25] if d['kind'] == 'numeric' else list(d['values'])),
                                          'source': d['source']} for d in model.params]}
    try:
        constraints_list, validation = _validation_block(model, spec, rec_plan)
    except Exception as exc:
        constraints_list = []
        validation = {'status': 'not_run', 'required_checks': [], 'automated_checks': [],
                      'error': type(exc).__name__ + ': ' + str(exc)[:200],
                      'note': 'automated validation summary could not be built; see diagnostics'}
    result = {'case_id': spec.get('case_id'), 'title': spec.get('title', ''), 'status': status, 'summary': summary.strip(),
              'objective': {'response_name': model.response_name, 'unit': model.response_unit, 'direction': model.direction, 'text': spec.get('objective_text') or ''},
              'recommended_plan': rec_plan, 'top_alternatives': alternatives, 'parameters': parameters,
              'feasible_region': {'statistics': dict(statistics), 'near_optimal': near,
                                  'allowed_range_note': 'allowed_range per parameter is built from feasible plans inside the near-optimal band'},
              'response_metrics': response_metrics, 'resources': resources,
              'tradeoff': {'cost_response_frontier': tradeoff,
                           'note': 'each row is the best predicted response reachable with cost <= cost_cap; loss_vs_optimum is the response sacrificed versus the recommended plan'},
              'candidate_plans': candidates, 'constraints': constraints_list, 'infeasibility': infeas,
              'validation': validation, 'search_strategy': search, 'experiment_plan': exp_plan,
              'sensitivity': sensitivity, 'evidence': evidence, 'risks': risks, 'exception_handling': exceptions,
              'basis_and_risks': {'evidence': evidence, 'risks': risks, 'exception_handling': exceptions},
              'confirmations': confirmations, 'assumptions': assumptions, 'uncertainty': uncertainty,
              'provenance': prov, 'diagnostics': diagnostics}
    if with_baselines:
        try:
            result['baseline_comparison'] = compare_baselines(model, result)
        except Exception as exc:
            result['baseline_comparison'] = {'error': type(exc).__name__ + ': ' + str(exc)[:200]}
    prov['verification'] = _internal_check(model, result)
    return result


def compose_result(spec, result, fills=None):
    '''Map canonical result fields onto the output_contract fields and apply manual fills.'''
    out = copy.deepcopy(result)
    if ('case_id' not in out or out.get('case_id') is None) and spec.get('case_id') is not None:
        out['case_id'] = spec['case_id']
    contract_fields = spec.get('contract_fields') or []
    contract_names = {f['name'] for f in contract_fields}
    n_direct = 0
    if isinstance(fills, dict):
        for k, v in fills.items():
            if k not in contract_names:
                out[k] = copy.deepcopy(v)
                n_direct += 1
    mapping = []
    gaps = []
    n_mapped = 0
    n_filled = 0
    for f in contract_fields:
        fname = f['name']
        canon = opt_io.map_contract_field(fname, f.get('description', ''))
        if isinstance(fills, dict) and fname in fills:
            out[fname] = copy.deepcopy(fills[fname])
            status = 'filled'
            n_filled += 1
        elif canon and canon in out:
            if fname != canon:
                out[fname] = copy.deepcopy(out[canon])
            status = 'mapped' if out[canon] is not None else 'present_null'
            n_mapped += 1
        elif fname in out and out.get(fname) is not None:
            status = 'present'
        elif fname in out:
            status = 'present_null'
        else:
            if fname not in out:
                out[fname] = None
            status = 'missing'
            gaps.append(fname)
        mapping.append({'field': fname, 'description': f.get('description', ''), 'mapped_from': canon, 'status': status})
    out['contract_fields'] = mapping
    out['contract_gaps'] = gaps
    prov = out.get('provenance')
    if not isinstance(prov, dict):
        prov = {}
        out['provenance'] = prov
    recs = prov.get('change_records')
    if not isinstance(recs, list):
        recs = []
        prov['change_records'] = recs
    recs.append('compose: ' + str(len(contract_fields)) + ' contract field(s) checked; ' + str(n_mapped) + ' mapped from canonical keys, ' + str(n_filled) + ' from fills, ' + str(len(gaps)) + ' still missing; ' + str(n_direct) + ' extra top-level field(s) replaced from fills')
    return out


def _close(a, b, rel=1e-6, abs_tol=1e-9):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return a == b
    return abs(fa - fb) <= max(abs_tol, rel * max(abs(fa), abs(fb)))


def verify_result(spec, result):
    checks = []

    def add(name, status, detail=''):
        checks.append({'name': name, 'status': status, 'detail': detail})

    def report():
        errors = [c['name'] + ': ' + c['detail'] for c in checks if c['status'] == 'fail']
        return {'passed': not errors, 'checks': checks, 'errors': errors}

    if not isinstance(result, dict):
        add('result_object', 'fail', 'result is not a JSON object')
        return report()
    want_id = spec.get('case_id')
    got_id = result.get('case_id')
    if want_id is None:
        add('case_id', 'pass' if got_id is not None else 'skipped', 'case input has no id; result case_id is ' + repr(got_id))
    elif got_id == want_id:
        add('case_id', 'pass', 'case_id=' + str(got_id))
    else:
        add('case_id', 'fail', 'expected ' + repr(want_id) + ', got ' + repr(got_id))
    missing = [f['name'] for f in (spec.get('contract_fields') or []) if f['name'] not in result]
    if missing:
        add('contract_fields', 'fail', 'missing contract field(s): ' + ', '.join(missing) + ' (run optplan.py compose first)')
    else:
        add('contract_fields', 'pass', str(len(spec.get('contract_fields') or [])) + ' contract field(s) present')
    try:
        fresh_model = opt_model.Model(spec)
        fresh = solve_model(fresh_model, with_baselines=False)
    except InputError as exc:
        add('recompute', 'fail', 're-solve failed: ' + str(exc))
        return report()
    add('recompute', 'pass', 're-solved deterministically over ' + str(fresh['diagnostics']['statistics']['grid_points']) + ' grid points')
    f_status, g_status = fresh.get('status'), result.get('status')
    add('status', 'pass' if f_status == g_status else 'fail', 'fresh=' + str(f_status) + ' result=' + str(g_status))
    frp = fresh.get('recommended_plan')
    rrp = result.get('recommended_plan')
    if frp is None or not isinstance(rrp, dict):
        if frp is None and rrp is None:
            add('recommended_plan', 'pass', 'no feasible plan in either the fresh solve or the result')
        elif rrp is None:
            add('recommended_plan', 'fail', 'fresh solve has a recommended plan but the result does not')
        else:
            add('recommended_plan', 'skipped', 'fresh solve has no recommended plan; result contains one (check status)')
    else:
        add('recommended_plan.params', 'pass' if frp['params'] == rrp.get('params') else 'fail', 'fresh=' + str(frp['params']) + ' result=' + str(rrp.get('params')))
        add('recommended_plan.response', 'pass' if _close(frp['response'], rrp.get('response')) else 'fail', 'fresh=' + str(frp['response']) + ' result=' + str(rrp.get('response')))
        add('recommended_plan.cost', 'pass' if _close(frp['cost'], rrp.get('cost')) else 'fail', 'fresh=' + str(frp['cost']) + ' result=' + str(rrp.get('cost')))
        add('recommended_plan.violations', 'pass' if list(frp['violations']) == list(rrp.get('violations') or []) else 'fail', 'fresh=' + str(frp['violations']) + ' result=' + str(rrp.get('violations')))
    fresh_c = fresh.get('candidate_plans') or []
    res_c = result.get('candidate_plans')
    if isinstance(res_c, list) and res_c and all(isinstance(c, dict) and 'id' in c and 'status' in c for c in res_c):
        fc = [(c.get('id'), c.get('status')) for c in fresh_c]
        rc = [(c.get('id'), c.get('status')) for c in res_c]
        add('candidate_plans', 'pass' if fc == rc else 'fail', 'fresh=' + str(fc) + ' result=' + str(rc))
    elif not fresh_c:
        add('candidate_plans', 'skipped', 'no candidate plans in the case input')
    else:
        add('candidate_plans', 'skipped', 'candidate_plans list not found or restructured in the submitted result')
    return report()


def _ablation_spec(spec, drop_explicit=True, drop_budget=True):
    s = copy.deepcopy(spec)
    if drop_explicit:
        s['constraints'] = [c for c in (s.get('constraints') or []) if c.get('kind') == 'unsupported']
    if drop_budget:
        r = s.get('resource') or {}
        r['budget'] = None
        r['time_budget_hours'] = None
        if isinstance(r.get('booking'), dict):
            r['booking'] = {k: v for k, v in r['booking'].items() if str(k).lower() not in ('available_hours', 'hours', 'time_budget_hours', 'booked_hours', 'total_hours', 'max_total_hours', 'max_hours', 'instrument_hours', 'time_budget')}
        s['resource'] = r
    return s


def ablation_best(model, drop_explicit=True, drop_budget=True):
    spec2 = _ablation_spec(model.spec, drop_explicit=drop_explicit, drop_budget=drop_budget)
    m2 = opt_model.Model(spec2)
    best = None
    for r in scan_grid(m2):
        if not r['feasible_hard']:
            continue
        if best is None or _rank(m2, r) < _rank(m2, best):
            best = r
    if best is None:
        return None
    pv = best['params']
    ev = model.evaluate_point(pv)
    extra = _plan_domain_issues(model, pv)
    return {'params': {n: json_value(v) for n, v in pv.items()},
            'params_display': {d['name']: _pdisp(d, pv[d['name']]) for d in model.params},
            'predicted_response': _jnum(ev['response']), 'predicted_cost': _jnum(ev['cost']),
            'feasible_in_original': bool(ev['feasible_hard'] and not extra),
            'violations_in_original': [v['detail'] for v in ev['violations']] + [x['detail'] for x in extra],
            'soft_violations_in_original': [v['detail'] for v in ev['soft_violations']]}


def compare_baselines(model, result):
    rec = result.get('recommended_plan') if isinstance(result, dict) else None
    out = {'skill_recommended': {'status': result.get('status') if isinstance(result, dict) else None,
                                 'params': rec['params'] if isinstance(rec, dict) else None,
                                 'params_display': rec['params_display'] if isinstance(rec, dict) else None,
                                 'predicted_response': rec['response'] if isinstance(rec, dict) else None,
                                 'predicted_cost': rec['cost'] if isinstance(rec, dict) else None,
                                 'n_hard_violations': len(rec['violations']) if isinstance(rec, dict) else None},
           'baselines': [], 'given_candidate_plans': []}
    for name, descr, drop_explicit, drop_budget in (
            ('naive_unconstrained_grid_opt', 'best predicted response over the parameter domain, ignoring every explicit constraint and the cost/time budget', True, True),
            ('ignore_budget_contract', 'best predicted response satisfying the domain and non-budget constraints, ignoring the cost/time budget contract', False, True)):
        ab = ablation_best(model, drop_explicit=drop_explicit, drop_budget=drop_budget)
        if ab is None:
            continue
        entry = {'name': name, 'description': descr}
        entry.update(ab)
        if isinstance(rec, dict) and rec.get('response') is not None and ab['predicted_response'] is not None:
            entry['response_delta_vs_recommended'] = round(float(ab['predicted_response']) - float(rec['response']), 6)
        if isinstance(rec, dict) and rec.get('cost') is not None and ab['predicted_cost'] is not None:
            entry['cost_delta_vs_recommended'] = round(float(ab['predicted_cost']) - float(rec['cost']), 6)
        out['baselines'].append(entry)
    for c in result.get('candidate_plans') or []:
        ev = c.get('evaluation') or {}
        out['given_candidate_plans'].append({'id': c.get('id'), 'status': c.get('status'),
                                             'n_hard_violations': len(c.get('violations') or []),
                                             'given_response': ev.get('response'), 'given_cost': ev.get('cost'),
                                             'repaired_to_recommended': bool(c.get('equals_recommended')) if c.get('status') == 'repaired' else None})
    return out
