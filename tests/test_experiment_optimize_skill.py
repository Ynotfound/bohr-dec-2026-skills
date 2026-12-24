"""Unit tests for the experiment-optimize skill (stdlib only, deterministic)."""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'experiment-optimize'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import opt_expr
import opt_io
import opt_model
import opt_normalize
import opt_report
import opt_solver


def load_asset(name):
    return json.loads((ASSETS / name).read_text('utf-8'))


def solve_asset(name):
    raw = load_asset(name)
    res, model = opt_solver.solve_case(raw, source_name=name)
    return raw, res, model


class ExpressionTests(unittest.TestCase):
    def test_decimal_arithmetic_and_functions(self):
        def ev(src, env=None):
            return opt_expr.SafeExpr(src).evaluate(env or {})

        self.assertTrue(ev('0.1 + 0.2 == 0.3'))
        self.assertEqual(ev('0.1 + 0.2'), Decimal('0.3'))
        self.assertEqual(ev('2 * (3 + 4) - 1'), 13)
        self.assertEqual(ev('round(sqrt(16) + 0.4)'), 4)
        self.assertEqual(ev('min(3, 1, 2) + max(1, 5)'), 6)
        self.assertEqual(ev('abs(-2.5) * 2'), 5)
        self.assertEqual(ev('10 / 4'), Decimal('2.5'))
        self.assertEqual(ev('7 % 4'), 3)
        self.assertAlmostEqual(float(ev('exp(0) + log(1) + log10(100)')), 3.0)

    def _check_strings_conditionals_and_logic(self):
        env = {'solvent': 'acetone', 'temperature_c': Decimal('60')}

        def ev(src):
            return opt_expr.SafeExpr(src).evaluate(env)

        self.assertTrue(ev("solvent == 'acetone'"))
        self.assertTrue(ev("solvent != 'ethanol' and temperature_c <= 60"))
        self.assertTrue(ev("solvent in ['acetone', 'toluene']"))
        self.assertFalse(ev("solvent not in ['acetone', 'toluene']"))
        self.assertTrue(ev("'acet' in solvent and temperature_c < 70"))
        self.assertEqual(ev("8 if solvent == 'acetone' else 3"), 8)
        self.assertTrue(ev("not (solvent == 'acetone' and temperature_c > 60)"))
        self.assertFalse(ev("solvent == 'acetone' and temperature_c > 60"))

    def _check_placeholders(self):
        expr = opt_expr.SafeExpr('[flow rate] * 2', {'flow rate': 'flow_rate'})
        self.assertEqual(expr.evaluate({'flow_rate': 3}), 6)

    def test_unsafe_constructs_rejected(self):
        for bad in ["__import__('os')", "open('x')", '(1).real', 'lambda: 1', '[x for x in [1]]', 'x := 1']:
            with self.assertRaises(opt_expr.EvalError, msg=bad):
                opt_expr.SafeExpr(bad)
        with self.assertRaises(opt_expr.EvalError):
            opt_expr.SafeExpr('9 ** 9 ** 9').evaluate({})
        with self.assertRaises(opt_expr.EvalError):
            opt_expr.SafeExpr('missing_name + 1').evaluate({})
        with self.assertRaises(opt_expr.EvalError):
            opt_expr.SafeExpr("solvent < 'acetone'").evaluate({'solvent': 'ethanol'})
        with self.assertRaises(opt_expr.EvalError):
            opt_expr.SafeExpr('1 / 0').evaluate({})


class IoAndUnitTests(unittest.TestCase):
    def _check_decimal_parsing_and_formatting(self):
        self.assertEqual(opt_io.D('1.50'), Decimal('1.50'))
        self.assertEqual(opt_io.D('1,234.5'), Decimal('1234.5'))
        self.assertEqual(opt_io.D('1,5'), Decimal('1.5'))
        self.assertEqual(str(opt_io.money(opt_io.D('198.9'))), '198.90')
        self.assertEqual(opt_io.fmt_num(opt_io.D('67.0')), 67)
        self.assertEqual(opt_io.fmt_num(opt_io.D('85.5')), 85.5)
        self.assertEqual(opt_io.num_text(opt_io.D('67.0')), '67')
        self.assertEqual(opt_io.num_text(opt_io.D('85.269799'), 2), '85.27')
        self.assertEqual(opt_io.num_text(opt_io.D('0.125')), '0.125')
        with self.assertRaises(opt_io.InputError):
            opt_io.D('abc')
        with self.assertRaises(opt_io.InputError):
            opt_io.D(None)
        with self.assertRaises(opt_io.InputError):
            opt_io.D('1,23,4')

    def test_unit_conversion(self):
        self.assertEqual(float(opt_io.convert_unit(1, 'h', 'min')), 60.0)
        self.assertEqual(float(opt_io.convert_unit(30, 'min', 'h')), 0.5)
        self.assertEqual(opt_io.normalize_unit('degC'), opt_io.normalize_unit('°C'))
        self.assertEqual(opt_io.normalize_unit('mol%'), 'mol%')
        self.assertIsNone(opt_io.convert_unit(1, 'kg', 'L'))

    def test_contract_field_mapping(self):
        self.assertEqual(opt_io.map_contract_field('case_id'), 'case_id')
        self.assertEqual(opt_io.map_contract_field('Recommendation'), 'recommended_plan')
        self.assertEqual(opt_io.map_contract_field('推荐方案'), 'recommended_plan')
        self.assertEqual(opt_io.map_contract_field('top_pick', 'recommended plan'), 'recommended_plan')
        self.assertEqual(opt_io.map_contract_field('best_plan', 'the recommended plan for the laboratory'), 'recommended_plan')
        self.assertIsNone(opt_io.map_contract_field('lab_contact_note', 'free text note'))
        cf = opt_io.extract_contract_value({'format': 'json', 'fields': {'case_id': 'id', 'risks': {'description': 'risk list'}}})
        self.assertEqual(cf, [{'name': 'case_id', 'description': 'id'}, {'name': 'risks', 'description': 'risk list'}])
        self.assertEqual(opt_io.extract_contract_value(['a', 'b']), [{'name': 'a', 'description': ''}, {'name': 'b', 'description': ''}])
        self.assertEqual(opt_io.extract_contract_value(None), [])


class NormalizeTests(unittest.TestCase):
    def test_normalize_demo_case(self):
        raw = load_asset('demo_case.json')
        spec = opt_solver.build_spec(raw, source_name='demo_case.json')
        self.assertEqual(spec['case_id'], 'demo-ec02b694-fictional-001')
        self.assertEqual([p['name'] for p in spec['parameters']], ['solvent', 'temperature_c', 'time_min', 'catalyst_pct'])
        self.assertEqual(spec['parameters'][0]['type'], 'categorical')
        self.assertEqual(spec['response']['direction'], 'maximize')
        self.assertEqual(spec['response']['unit'], '%')
        self.assertEqual(Decimal(str(spec['response']['tolerance'])), Decimal('2.0'))
        self.assertEqual(len(spec['resource']['terms']), 7)
        self.assertEqual(Decimal(str(spec['resource']['budget'])), Decimal('200'))
        self.assertEqual(Decimal(str(spec['resource']['time_budget_hours'])), Decimal('1.5'))
        self.assertEqual([c['kind'] for c in spec['constraints']], ['expr', 'implies', 'not_both', 'expr'])
        self.assertEqual([c['id'] for c in spec['constraints']], ['K1', 'K2', 'K3', 'K4'])
        self.assertEqual([c['severity'] for c in spec['constraints']], ['hard', 'hard', 'hard', 'soft'])
        self.assertEqual([p['id'] for p in spec['candidate_plans']], ['plan-a', 'plan-b', 'plan-c'])
        self.assertIn('fictional', spec['objective_text'].lower())

    def _check_normalize_fit_and_conflict_cases(self):
        raw = load_asset('fit_case.json')
        spec = opt_solver.build_spec(raw)
        self.assertIsNone(spec['response'].get('expression'))
        self.assertEqual(len(spec['history']), 19)
        kinds = [(p['name'], p.get('type'), p.get('values')) for p in spec['parameters']]
        self.assertEqual(kinds[0], ('flow_rate_ml_min', None, None))
        self.assertEqual(kinds[2], ('catalyst_type', 'categorical', ['type_a', 'type_b']))
        self.assertEqual([p['id'] for p in spec['candidate_plans']], ['plan-x', 'plan-y', 'plan-z'])
        raw2 = load_asset('conflict_case.json')
        spec2 = opt_solver.build_spec(raw2)
        self.assertEqual([(c['kind'], c['param'], c.get('min'), c.get('max')) for c in spec2['constraints']],
                         [('bound', 'temperature_c', None, 60), ('bound', 'catalyst_pct', 2.0, None)])

    def test_validation_rejects_bad_inputs(self):
        raw = load_asset('demo_case.json')
        bad = copy.deepcopy(raw)
        bad['response']['tolerance'] = 0
        with self.assertRaises(opt_io.InputError):
            opt_solver.build_spec(bad)
        bad = copy.deepcopy(raw)
        bad['response']['expression'] = 'temperature_c <='
        with self.assertRaises(opt_io.InputError):
            opt_solver.build_spec(bad)
        bad = copy.deepcopy(raw)
        bad['resource']['budget'] = -5
        with self.assertRaises(opt_io.InputError):
            opt_solver.build_spec(bad)
        spec_bad = opt_solver.build_spec(raw)
        spec_bad['constraints'] = list(spec_bad['constraints']) + [{'id': 'KX', 'kind': 'bogus', 'severity': 'hard'}]
        errs = opt_normalize.validate_spec(spec_bad)
        self.assertTrue(any('KX' in e for e in errs))

    def test_spec_override_merge(self):
        raw = load_asset('demo_case.json')
        over = load_asset('spec_template.json')
        spec = opt_solver.build_spec(raw, over)
        self.assertEqual([c['id'] for c in spec['constraints']], ['K1', 'K2', 'K3', 'K4', 'K5', 'K6'])
        k6 = spec['constraints'][5]
        self.assertEqual(k6['kind'], 'not_both')
        self.assertEqual(k6['severity'], 'soft')
        self.assertEqual(Decimal(str(spec['response']['tolerance'])), Decimal('2.5'))
        self.assertEqual(spec['search']['run_budget'], 6)
        self.assertTrue(spec['controls'])
        self.assertTrue(spec['assumptions'])
        self.assertIn('Example assumption', json.dumps(spec['assumptions'], ensure_ascii=False))

    def test_unsupported_constraint_recorded(self):
        raw = copy.deepcopy(load_asset('conflict_case.json'))
        raw['constraints'] = list(raw['constraints']) + [{'id': 'K9', 'type': 'compatibility_matrix', 'description': 'unclear rule'}]
        spec = opt_solver.build_spec(raw)
        self.assertEqual(spec['unsupported_constraints'], ['K9'])
        self.assertTrue(any('unsupported' in str(n.get('note', '')).lower() for n in spec['notes']))
        res, _ = opt_solver.solve_case(raw)
        self.assertEqual(res['diagnostics']['unsupported_constraints'], ['K9'])
        self.assertEqual(res['status'], 'no_feasible')


class ModelTests(unittest.TestCase):
    def _check_expand_domain_rules(self):
        notes = []
        vals, kind = opt_model.expand_domain({'name': 'a', 'min': 40, 'max': 85, 'step': 10}, notes)
        self.assertEqual(kind, 'numeric')
        self.assertEqual([float(v) for v in vals], [40.0, 50.0, 60.0, 70.0, 80.0])
        self.assertTrue(any('not on the step grid' in n['note'] for n in notes))
        notes = []
        vals, kind = opt_model.expand_domain({'name': 'b', 'min': 0, 'max': 1}, notes)
        self.assertEqual(len(vals), 5)
        self.assertTrue(any('without step' in n['note'] for n in notes))
        self.assertEqual(opt_model.expand_domain({'name': 'c', 'values': ['b', 'a', 'b']}, []), (['a', 'b'], 'categorical'))
        self.assertEqual(opt_model.expand_domain({'name': 'd', 'fixed': 7}, []), ([Decimal('7')], 'numeric'))
        with self.assertRaises(opt_io.InputError):
            opt_model.expand_domain({'name': 'e', 'min': 5, 'max': 1}, [])

    def test_demo_point_evaluation_cost_and_constraints(self):
        raw, res, model = solve_asset('demo_case.json')
        ev = model.evaluate_point({'solvent': 'acetone', 'temperature_c': 60, 'time_min': 30, 'catalyst_pct': 2})
        self.assertTrue(ev['feasible'])
        self.assertTrue(ev['feasible_hard'])
        self.assertEqual(ev['violations'], [])
        self.assertEqual(ev['soft_violations'], [])
        self.assertEqual(ev['response'], Decimal('67.0'))
        self.assertEqual(str(opt_io.money(ev['cost'])), '198.90')
        self.assertEqual(ev['time_total'], Decimal('0.5'))
        by_id = {t['id']: t for t in ev['cost_breakdown']}
        self.assertEqual(sorted(by_id), ['T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7'])
        self.assertEqual(by_id['T4']['cost'], Decimal('144.0'))
        self.assertEqual(by_id['T3']['cost'], Decimal('13.20'))
        self.assertEqual(by_id['T1']['cost'], Decimal('0'))

    def test_constraint_semantics_implies_not_both_and_soft(self):
        raw, res, model = solve_asset('demo_case.json')

        def viol(**kw):
            return sorted(v['id'] for v in model.evaluate_point(kw)['violations'])

        self.assertEqual(viol(solvent='acetone', temperature_c=70, time_min=45, catalyst_pct=1.5), ['K1'])
        self.assertEqual(viol(solvent='acetone', temperature_c=60, time_min=60, catalyst_pct=1.5), ['K2'])
        self.assertEqual(viol(solvent='toluene', temperature_c=75, time_min=30, catalyst_pct=2.0), ['K3'])
        self.assertEqual(viol(solvent='toluene', temperature_c=70, time_min=30, catalyst_pct=1.5), [])
        ev = model.evaluate_point({'solvent': 'ethanol', 'temperature_c': 75, 'time_min': 30, 'catalyst_pct': 1.5})
        self.assertTrue(ev['feasible_hard'])
        self.assertFalse(ev['feasible'])
        self.assertEqual([v['id'] for v in ev['soft_violations']], ['K4'])


class SolverTests(unittest.TestCase):
    def test_demo_solve_recommended_and_region(self):
        raw, res, model = solve_asset('demo_case.json')
        self.assertEqual(res['status'], 'optimal')
        st = res['diagnostics']['statistics']
        self.assertEqual(st['grid_points'], 180)
        self.assertEqual(st['hard_feasible'], 122)
        self.assertEqual(st['fully_feasible'], 106)
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'solvent': 'acetone', 'temperature_c': 60, 'time_min': 30, 'catalyst_pct': 2})
        self.assertEqual(rp['response'], 67)
        self.assertEqual(rp['cost'], 198.9)
        self.assertEqual(rp['time_hours'], 0.5)
        self.assertEqual(sorted(rp['binding_constraints']), ['K1', 'R_budget'])
        self.assertEqual(rp['violations'], [])
        self.assertFalse(rp['extrapolation'])
        alts = res['top_alternatives']
        self.assertEqual(len(alts), 3)
        self.assertEqual([a['response'] for a in alts], sorted([a['response'] for a in alts], reverse=True))
        near = res['feasible_region']['near_optimal']
        self.assertEqual(near['count'], 3)
        self.assertEqual(float(near['band']), 2.0)
        self.assertAlmostEqual(near['share_of_feasible'], 0.0283, places=4)
        front = res['tradeoff']['cost_response_frontier']
        self.assertEqual(len(front), 13)
        self.assertEqual(front[0]['cost_cap'], 106.45)
        self.assertEqual(front[-1]['response'], 67)
        resp = [r['response'] for r in front]
        self.assertEqual(resp, sorted(resp))

    def test_candidate_audit_and_repair(self):
        raw, res, model = solve_asset('demo_case.json')
        cands = {c['id']: c for c in res['candidate_plans']}
        self.assertEqual(sorted(cands), ['plan-a', 'plan-b', 'plan-c'])
        self.assertEqual(cands['plan-a']['status'], 'feasible')
        self.assertFalse(cands['plan-a']['equals_recommended'])
        self.assertIsNone(cands['plan-a']['repair'])
        self.assertEqual(cands['plan-a']['evaluation']['response'], 62.75)
        self.assertEqual(cands['plan-a']['evaluation']['cost'], 170.15)
        self.assertEqual(cands['plan-b']['status'], 'repaired')
        self.assertTrue(cands['plan-b']['equals_recommended'])
        self.assertEqual(sorted(v['id'] for v in cands['plan-b']['violations']), ['K1', 'R_budget'])
        rep = cands['plan-b']['repair']
        self.assertEqual(rep['distance_steps'], 2.0)
        self.assertEqual(rep['n_params_changed'], 2)
        self.assertEqual(rep['changed']['temperature_c'], {'from': 70, 'to': 60})
        self.assertEqual(rep['changed']['time_min'], {'from': 45, 'to': 30})
        self.assertTrue(rep['target_is_fully_feasible'])
        self.assertEqual(rep['plan']['params'], res['recommended_plan']['params'])
        self.assertEqual(cands['plan-c']['status'], 'repaired')
        self.assertEqual(cands['plan-c']['repair']['distance_steps'], 0.5)
        self.assertEqual(cands['plan-c']['repair']['changed'], {'temperature_c': {'from': 55, 'to': 60}})


    def test_fit_surrogate_model(self):
        raw, res, model = solve_asset('fit_case.json')
        self.assertEqual(res['status'], 'optimal')
        self.assertEqual(res['diagnostics']['statistics']['grid_points'], 40)
        m = res['response_metrics']['model']
        self.assertEqual(m['type'], 'quadratic_ols')
        self.assertEqual(m['n_usable'], 16)
        self.assertEqual(m['n_excluded'], 3)
        self.assertEqual(m['n_history'], 19)
        self.assertEqual([x['id'] for x in m['excluded']], ['H17', 'H18', 'H19'])
        self.assertGreater(m['r2'], 0.99)
        self.assertLess(m['rmse'], 0.5)
        self.assertEqual(m['residual_df'], 9)
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'flow_rate_ml_min': 6, 'bath_temp_c': 50, 'catalyst_type': 'type_b'})
        self.assertAlmostEqual(rp['response'], 85.27, places=1)
        self.assertEqual(rp['uncertainty_kind'], 'surrogate_prediction_se')
        self.assertGreater(rp['uncertainty'], 0)
        self.assertFalse(rp['extrapolation'])
        unc = res['uncertainty']
        self.assertEqual(unc['uncertainty_kind'], 'surrogate_prediction_se')
        self.assertAlmostEqual(unc['prediction_uncertainty'], rp['uncertainty'], places=6)
        cands = {c['id']: c for c in res['candidate_plans']}
        self.assertEqual(cands['plan-x']['status'], 'feasible')
        self.assertEqual(cands['plan-y']['status'], 'feasible')
        self.assertEqual(cands['plan-z']['status'], 'repaired')
        self.assertEqual(cands['plan-z']['repair']['plan']['params'],
                         {'flow_rate_ml_min': 10, 'bath_temp_c': 50, 'catalyst_type': 'type_a'})

    def test_conflict_infeasibility_analysis(self):
        raw, res, model = solve_asset('conflict_case.json')
        self.assertEqual(res['status'], 'no_feasible')
        self.assertIsNone(res['recommended_plan'])
        self.assertEqual(res['top_alternatives'], [])
        inf = res['infeasibility']
        self.assertEqual(inf['minimal_conflict_ids'], ['K2', 'R_budget'])
        self.assertEqual(inf['drop_one_restores_feasibility'], ['K2', 'R_budget'])
        self.assertEqual([c['id'] for c in inf['minimal_conflict']], ['K2', 'R_budget'])
        self.assertEqual(len(inf['relaxations']), 2)
        rel = {r['constraint']: r for r in inf['relaxations']}
        self.assertEqual(rel['K2']['needed_change'],
                         'relax the bound of catalyst_pct so that catalyst_pct=1.5 is allowed (excess 0.5 in parameter units)')
        self.assertTrue(rel['K2']['drop_alone_restores_feasibility'])
        self.assertIn('130', rel['R_budget']['needed_change'])
        self.assertIn('164', rel['R_budget']['needed_change'])
        self.assertEqual(rel['R_budget']['minimal_violation_point']['params'], {'temperature_c': 60, 'catalyst_pct': 2})
        self.assertTrue(inf['escalate_to_human'])
        self.assertTrue(inf['recommended_action'])
        cand = res['candidate_plans'][0]
        self.assertEqual(cand['id'], 'plan-q')
        self.assertEqual(cand['status'], 'infeasible')
        self.assertIsNone(cand['repair'])
        self.assertFalse(res['search_strategy']['runnable'])
        self.assertIn('no feasible plan', res['search_strategy']['reason'])

    def test_demo_with_spec_override_solve(self):
        raw = load_asset('demo_case.json')
        over = load_asset('spec_template.json')
        res, model = opt_solver.solve_case(raw, over)
        self.assertEqual(res['status'], 'optimal')
        st = res['diagnostics']['statistics']
        self.assertEqual(st['grid_points'], 180)
        self.assertEqual(st['fully_feasible'], 96)
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'solvent': 'acetone', 'temperature_c': 60, 'time_min': 30, 'catalyst_pct': 2})
        self.assertEqual(rp['response'], 67)
        self.assertEqual(sorted(rp['binding_constraints']), ['K1', 'K5', 'K6', 'R_budget'])
        self.assertAlmostEqual(res['response_metrics']['tolerance'], 2.5, places=6)
        self.assertTrue(any('Example assumption' in a for a in res['assumptions']))


    def test_search_plan_and_stop_criteria(self):
        raw, res, model = solve_asset('demo_case.json')
        ss = res['search_strategy']
        self.assertTrue(ss['runnable'])
        b = ss['budget']
        self.assertEqual(b['total_budget'], 2000)
        self.assertEqual(b['max_runs'], 8)
        self.assertEqual(b['batch_size'], 3)
        self.assertEqual(b['max_rounds'], 3)
        self.assertEqual(b['round1_new_cost'], 567.35)
        self.assertEqual(b['worst_case_cost'], 1702.05)
        self.assertTrue(b['within_budget'])
        self.assertTrue(b['within_run_budget'])
        self.assertEqual(b['planned_new_runs_worst_case'], 8)
        r1 = ss['rounds'][0]
        self.assertEqual(r1['round'], 1)
        self.assertEqual(r1['round_cost'], 567.35)
        self.assertEqual(r1['cumulative_cost'], 567.35)
        self.assertEqual(len(r1['runs']), 3)
        self.assertEqual(r1['runs'][0]['role'], 'confirm_recommended')
        self.assertFalse(r1['runs'][0]['already_measured'])
        self.assertIn('budget_reserve', ss['rounds'][1])
        names = [s['name'] for s in ss['stop_criteria']]
        self.assertEqual(names[:4], ['accept_optimum', 'contradiction', 'no_improvement', 'rounds'])
        self.assertTrue(ss['adaptation'])

    def _check_sensitivity_and_experiment_plan(self):
        raw, res, model = solve_asset('demo_case.json')
        sens = res['sensitivity']
        self.assertEqual(sens['key_parameters'], ['solvent', 'temperature_c', 'catalyst_pct'])
        items = {i['param']: i for i in sens['items']}
        self.assertEqual(sorted(items), ['catalyst_pct', 'solvent', 'temperature_c', 'time_min'])
        self.assertAlmostEqual(items['temperature_c']['impact_ratio'], 0.2791, places=4)
        self.assertTrue(items['solvent']['key_parameter'])
        self.assertFalse(items['time_min']['key_parameter'])
        ep = res['experiment_plan']
        for key in ('objective', 'variables', 'controls', 'procedure', 'readout', 'completion_criteria', 'missing_information'):
            self.assertIn(key, ep)
        self.assertTrue(ep['procedure'])
        self.assertIn('fictional', res['objective']['text'].lower())

    def test_compare_baselines(self):
        raw, res, model = solve_asset('demo_case.json')
        base = opt_solver.compare_baselines(model, res)
        rec = base['skill_recommended']
        self.assertEqual(rec['predicted_response'], 67)
        self.assertEqual(rec['predicted_cost'], 198.9)
        self.assertEqual(rec['n_hard_violations'], 0)
        bl = {b['name']: b for b in base['baselines']}
        self.assertEqual(sorted(bl), ['ignore_budget_contract', 'naive_unconstrained_grid_opt'])
        naive = bl['naive_unconstrained_grid_opt']
        self.assertEqual(naive['params'], {'solvent': 'acetone', 'temperature_c': 70, 'time_min': 60, 'catalyst_pct': 2})
        self.assertEqual(naive['predicted_response'], 71.2)
        self.assertEqual(naive['predicted_cost'], 223)
        self.assertFalse(naive['feasible_in_original'])
        self.assertEqual(naive['response_delta_vs_recommended'], 4.2)
        self.assertEqual(naive['cost_delta_vs_recommended'], 24.1)
        self.assertGreaterEqual(len(naive['violations_in_original']), 2)
        ign = bl['ignore_budget_contract']
        self.assertEqual(ign['params'], {'solvent': 'acetone', 'temperature_c': 60, 'time_min': 45, 'catalyst_pct': 2})
        self.assertEqual(ign['predicted_response'], 67.75)
        self.assertEqual(ign['predicted_cost'], 209.75)
        self.assertEqual(ign['response_delta_vs_recommended'], 0.75)
        self.assertEqual(ign['cost_delta_vs_recommended'], 10.85)
        self.assertFalse(ign['feasible_in_original'])
        self.assertEqual(len(ign['violations_in_original']), 1)
        given = {g['id']: g for g in base['given_candidate_plans']}
        self.assertEqual(given['plan-a']['status'], 'feasible')
        self.assertEqual(given['plan-a']['given_response'], 62.75)
        self.assertEqual(given['plan-a']['given_cost'], 170.15)
        self.assertEqual(given['plan-b']['status'], 'repaired')
        self.assertTrue(given['plan-b']['repaired_to_recommended'])
        self.assertEqual(given['plan-b']['n_hard_violations'], 2)
        self.assertEqual(given['plan-b']['given_response'], 70.75)
        self.assertEqual(given['plan-b']['given_cost'], 211.55)

    def test_determinism_and_json_safety(self):
        raw = load_asset('demo_case.json')
        r1, _ = opt_solver.solve_case(raw)
        r2, _ = opt_solver.solve_case(raw)
        t1 = opt_io.dump_json(r1, pretty=True)
        t2 = opt_io.dump_json(r2, pretty=True)
        self.assertEqual(t1, t2)
        self.assertNotIn('NaN', t1)
        self.assertNotIn('Infinity', t1)
        self.assertIsNone(r1['provenance']['generated_at'])
        self.assertEqual(len(r1['provenance']['spec_sha256']), 64)
        self.assertIn('no timestamps', r1['provenance']['determinism_note'])
        ver = r1['provenance']['verification']
        self.assertTrue(ver['passed'])
        self.assertEqual([c['name'] for c in ver['checks']], ['response', 'cost', 'time_hours', 'violations'])


    def test_compose_and_verify_contract(self):
        raw = load_asset('demo_case.json')
        raw['output_contract'] = {
            'format': 'json',
            'fields': {
                'case_id': 'identifier of the case',
                'recommended_plan': 'recommended plan',
                'best_plan': 'the recommended plan for the laboratory',
                'lab_contact_note': 'free text note on lab responsibility',
            },
        }
        spec = opt_solver.build_spec(raw)
        self.assertEqual([f['name'] for f in spec['contract_fields']],
                         ['case_id', 'recommended_plan', 'best_plan', 'lab_contact_note'])
        res, model = opt_solver.solve_case(raw)
        bare = opt_solver.compose_result(spec, res, None)
        self.assertEqual(bare['contract_gaps'], ['lab_contact_note'])
        status = {m['field']: (m['status'], m['mapped_from']) for m in bare['contract_fields']}
        self.assertEqual(status['case_id'], ('mapped', 'case_id'))
        self.assertEqual(status['best_plan'], ('mapped', 'recommended_plan'))
        self.assertEqual(status['lab_contact_note'], ('missing', None))
        self.assertIsNone(bare['lab_contact_note'])
        raw_ver = opt_solver.verify_result(spec, res)
        self.assertFalse(raw_ver['passed'])
        self.assertTrue(any('contract field' in e and 'lab_contact_note' in e for e in raw_ver['errors']))
        full = opt_solver.compose_result(spec, res, {'lab_contact_note': 'To be confirmed by the lab owner.', 'reviewer_note': 'extra top-level note'})
        self.assertEqual(full['contract_gaps'], [])
        self.assertEqual(full['lab_contact_note'], 'To be confirmed by the lab owner.')
        self.assertEqual(full['reviewer_note'], 'extra top-level note')
        self.assertEqual(full['best_plan'], res['recommended_plan'])
        self.assertTrue(opt_solver.verify_result(spec, full)['passed'])
        self.assertTrue(any('compose:' in r for r in full['provenance']['change_records']))
        tampered = copy.deepcopy(full)
        tampered['recommended_plan']['response'] = 99
        tampered['recommended_plan']['params']['temperature_c'] = 55
        bad = opt_solver.verify_result(spec, tampered)
        self.assertFalse(bad['passed'])
        self.assertTrue(any(e.startswith('recommended_plan.params') for e in bad['errors']))
        self.assertTrue(any(e.startswith('recommended_plan.response') for e in bad['errors']))


class ReportCliTests(unittest.TestCase):
    def _check_report_markdown_sections(self):
        raw, res, model = solve_asset('demo_case.json')
        base = opt_solver.compare_baselines(model, res)
        md = opt_report.render_markdown(res, baselines=base, title='Fictional demo report')
        self.assertTrue(md.startswith('# Fictional demo report'))
        self.assertTrue(md.endswith(chr(10)))
        for head in ('## Summary', '## Recommended plan', '## Top alternatives', '## Feasible region and near-optimal band',
                     '## Sensitivity', '## Cost-response frontier', '## Candidate plan audit', '## Infeasibility analysis',
                     '## Staged search plan', '## Experiment plan', '## Uncertainty', '## Risks',
                     '## Exception handling', '## Pending confirmations', '## Assumptions', '## Comparison with baselines',
                     '## Provenance'):
            self.assertIn(head, md)
        self.assertIn('naive_unconstrained_grid_opt', md)
        self.assertIn('ignore_budget_contract', md)
        self.assertNotIn('| None |', md)
        raw2 = load_asset('conflict_case.json')
        res2, _ = opt_solver.solve_case(raw2)
        md2 = opt_report.render_markdown(res2)
        self.assertIn('## Infeasibility analysis', md2)
        self.assertIn('K2', md2)
        self.assertIn('no_feasible', md2)
        self.assertTrue(md2.endswith(chr(10)))

    def test_cli_inspect_solve_verify_demo(self):
        tool = str(SCRIPTS / 'optplan.py')

        def run(args):
            return subprocess.run([sys.executable, '-B', '-X', 'utf8', tool] + args,
                                  capture_output=True, text=True, encoding='utf-8', timeout=150)

        p = run(['inspect', '--case', str(ASSETS / 'demo_case.json')])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('demo-ec02b694-fictional-001', p.stdout)
        self.assertIn('validation: ok', p.stdout)
        with tempfile.TemporaryDirectory() as td:
            out_json = str(Path(td) / 'fit_result.json')
            out_md = str(Path(td) / 'fit_report.md')
            p = run(['solve', '--case', str(ASSETS / 'fit_case.json'), '--out', out_json, '--report', out_md])
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn('status: optimal', p.stdout)
            self.assertTrue(Path(out_json).is_file())
            self.assertTrue(Path(out_md).is_file())
            p = run(['verify', '--case', str(ASSETS / 'fit_case.json'), '--result', out_json])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn('verification: passed', p.stdout)
            demo_md = str(Path(td) / 'demo.md')
            p = run(['demo', '--quiet', '--out', demo_md])
            self.assertEqual(p.returncode, 0, p.stderr)
            text = Path(demo_md).read_text('utf-8')
            self.assertIn('Fictional demo report', text)
            self.assertIn('## Comparison with baselines', text)
            p = run(['--version'])
            self.assertEqual(p.returncode, 0)
            self.assertIn('optplan.py 1.0.0', p.stdout)
            p = run([])
            self.assertEqual(p.returncode, 2)


    def test_cli_compose_gap_and_fill(self):
        tool = str(SCRIPTS / 'optplan.py')

        def run(args):
            return subprocess.run([sys.executable, '-B', '-X', 'utf8', tool] + args,
                                  capture_output=True, text=True, encoding='utf-8', timeout=150)

        raw = load_asset('demo_case.json')
        raw['output_contract'] = {'format': 'json', 'fields': {'case_id': 'id', 'recommended_plan': 'recommended plan', 'lab_contact_note': 'free text note'}}
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            case = d / 'contract_case.json'
            case.write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
            rp = d / 'result.json'
            p = run(['solve', '--case', str(case), '--out', str(rp)])
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn('contract fields: 3 | gaps: lab_contact_note', p.stdout)
            auto = json.loads(rp.read_text('utf-8'))
            self.assertEqual(auto['contract_gaps'], ['lab_contact_note'])
            self.assertEqual(auto['case_id'], 'demo-ec02b694-fictional-001')
            self.assertIsNone(auto['lab_contact_note'])
            self.assertEqual(len(auto['contract_fields']), 3)
            p = run(['verify', '--case', str(case), '--result', str(rp)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn('PASS contract_fields', p.stdout)
            raw_rp = d / 'raw_result.json'
            p = run(['solve', '--case', str(case), '--out', str(raw_rp), '--no-contract'])
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertNotIn('contract fields:', p.stdout)
            self.assertNotIn('contract_fields', json.loads(raw_rp.read_text('utf-8')))
            p = run(['verify', '--case', str(case), '--result', str(raw_rp)])
            self.assertEqual(p.returncode, 1)
            self.assertIn('FAIL contract_fields', p.stdout)
            comp1 = d / 'composed_bare.json'
            p = run(['compose', '--case', str(case), '--result', str(raw_rp), '--out', str(comp1)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn('gaps: lab_contact_note', p.stdout)
            self.assertEqual(json.loads(comp1.read_text('utf-8'))['contract_gaps'], ['lab_contact_note'])
            fills = d / 'fills.json'
            fills.write_text(json.dumps({'lab_contact_note': 'TBD by lab owner'}), encoding='utf-8')
            comp2 = d / 'composed_full.json'
            p = run(['compose', '--case', str(case), '--result', str(raw_rp), '--fills', str(fills), '--out', str(comp2)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn('gaps: none', p.stdout)
            self.assertIn('verification: passed', p.stdout)
            out = json.loads(comp2.read_text('utf-8'))
            self.assertEqual(out['contract_gaps'], [])
            self.assertEqual(out['lab_contact_note'], 'TBD by lab owner')
            p = run(['verify', '--case', str(case), '--result', str(comp2)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class Round4Tests(unittest.TestCase):
    def test_r4_expr_limits_booking_and_unsupported_isolation(self):
        case = {
            'case_id': 'fictional-r4-synthetic',
            'fictional': True,
            'title': 'Fictional synthetic r4 case',
            'parameters': [{'name': 'temp_c', 'values': [10, 20, 30], 'unit': 'degC'},
                           {'name': 'mode', 'values': ['a', 'b']}],
            'response': {'name': 'yield_pct',
                         'expression': 'yield_pct = 10 + 0.5*temp_c + 0.01*math.exp(0.01*temp_c) + ln(temp_c)',
                         'min': 20, 'max': 25, 'measurement': 'fictional assay', 'tolerance': 1.0},
            'constraints': [
                {'id': 'H1', 'constraint': 'yield_pct >= 22'},
                {'id': 'C_eq', 'expression': 'temp_c = 30 or temp_c = 20'},
                {'id': 'C_cond', 'if': "mode = 'b'", 'then': 'temp_c <= 10'},
                {'id': 'X1', 'kind': 'bound', 'param': 'ghost', 'max': 5},
                {'id': 'X2', 'if': {'expr': 'ghost >= 1'}, 'then': 'temp_c <= 10'},
            ],
            'resource': {'currency': 'USD', 'budget': {'per_run': 10}, 'total_budget': 50,
                         'terms': [{'id': 'T1', 'item': 'Catalyst', 'price': '2 USD/mL', 'quantity': '3 runs'}],
                         'booking_contract': {'max_runs': 4, 'total_hours': 1.0}},
            'candidate_plans': [{'id': 'p1', 'params': {'temp_c': 20, 'mode': 'a'}}],
        }
        spec = opt_solver.build_spec(case, source_name='r4.json')
        self.assertEqual(opt_normalize.validate_spec(spec), [])
        self.assertEqual(spec['response']['expression'], '10 + 0.5*temp_c + 0.01*exp(0.01*temp_c) + log(temp_c)')
        self.assertEqual([(x['op'], float(x['value'])) for x in spec['response']['limits']], [('<=', 25.0), ('>=', 20.0)])
        cs = {c['id']: c for c in spec['constraints']}
        self.assertEqual((cs['H1']['kind'], cs['H1']['expr']), ('expr', 'yield_pct >= 22'))
        self.assertEqual(cs['C_eq']['expr'], 'temp_c == 30 or temp_c == 20')
        self.assertEqual(cs['C_cond']['if']['expr'], "mode == 'b'")
        self.assertEqual(cs['C_cond']['then']['expr'], 'temp_c <= 10')
        self.assertEqual(cs['X1']['kind'], 'unsupported')
        self.assertEqual(cs['X2']['kind'], 'unsupported')
        self.assertEqual(spec['unsupported_constraints'], ['X1', 'X2'])
        self.assertTrue(any('X1' in str(n) for n in spec['notes']))
        res0 = spec['resource']
        self.assertEqual(float(res0['budget']), 10.0)
        self.assertEqual(float(res0['total_budget']), 50.0)
        self.assertEqual(float(res0['booking']['available_hours']), 1.0)
        self.assertEqual(res0['booking']['max_runs'], 4)
        self.assertEqual(float(res0['terms'][0]['unit_price']), 2.0)
        self.assertEqual(float(res0['terms'][0]['quantity']), 3.0)
        res, model = opt_solver.solve_case(case, source_name='r4.json')
        self.assertEqual(res['status'], 'optimal')
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'temp_c': 20, 'mode': 'a'})
        self.assertAlmostEqual(float(rp['response']), 23.007946301135593, places=6)
        self.assertEqual(float(rp['cost']), 6.0)
        self.assertIsNone(rp['time_hours'])
        self.assertEqual(rp['violations'], [])
        cst = {c['id']: c for c in res['constraints']}
        self.assertEqual(cst['R_response_limit']['expr'], 'yield_pct <= 25')
        self.assertEqual(cst['R_response_limit_2']['expr'], 'yield_pct >= 20')
        for cid in ('H1', 'C_eq', 'C_cond', 'R_budget', 'R_response_limit', 'R_response_limit_2'):
            self.assertEqual(cst[cid]['status_on_recommended'], 'satisfied', cid)
        self.assertEqual(float(model.time_budget), 1.0)
        self.assertTrue(any('no time model' in w for w in res['diagnostics']['warnings']))
        self.assertEqual([(c['id'], c['status']) for c in res['candidate_plans']], [('p1', 'feasible')])

    def test_r4_organizer_asset_contract_and_baselines(self):
        raw = load_asset('organizer_case.json')
        self.assertIs(raw.get('fictional'), True)
        self.assertIn('fictional', json.dumps(raw).lower())
        spec = opt_solver.build_spec(raw, source_name='organizer_case.json')
        self.assertEqual(opt_normalize.validate_spec(spec), [])
        self.assertIn('Fictional hypothesis', spec['hypothesis_text'])
        cs = {c['id']: c for c in spec['constraints']}
        self.assertEqual((cs['H1']['kind'], cs['H1']['expr']), ('expr', 'yield_pct >= 65'))
        self.assertEqual((cs['H2']['kind'], cs['H2']['param']), ('bound', 'temp_c'))
        self.assertEqual(cs['H3']['expr'], 'flow == 3 or temp_c <= 60')
        self.assertEqual(cs['H4']['if']['expr'], "mode == 'continuous'")
        self.assertEqual(cs['H4']['then']['expr'], 'temp_c <= 60')
        self.assertEqual(cs['S1']['severity'], 'soft')
        self.assertEqual([(x['op'], float(x['value'])) for x in spec['response']['limits']], [('<=', 95.0), ('>=', 60.0)])
        self.assertEqual(float(spec['resource']['budget']), 60.0)
        self.assertEqual(float(spec['resource']['total_budget']), 400.0)
        self.assertEqual(spec['resource']['booking']['max_runs'], 6)
        self.assertEqual(float(spec['resource']['booking']['available_hours']), 2.0)
        self.assertEqual([t['id'] for t in spec['resource']['terms']], ['P1', 'P2', 'P3'])
        self.assertEqual([float(t['unit_price']) for t in spec['resource']['terms']], [0.5, 2.5, 12.0])
        self.assertIn('Fictional catalyst study 2025: Yield rises up to 60 degC', spec['evidence'][0]['item'])
        self.assertEqual(spec['evidence'][0]['source'], 'Table 2')
        self.assertEqual(len(spec['candidate_plans']), 3)
        self.assertEqual([v.get('id') for v in spec['validation_requirements']], ['V1', 'V2', 'V3'])
        res, model = opt_solver.solve_case(raw, source_name='organizer_case.json', compose=True)
        self.assertEqual(res['status'], 'optimal')
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'temp_c': 60, 'flow': 3, 'mode': 'batch'})
        self.assertEqual(float(rp['response']), 81.0)
        self.assertEqual(float(rp['cost']), 38.85)
        self.assertEqual(float(rp['time_hours']), 1.8)
        self.assertEqual(rp['violations'], [])
        cst = {c['id']: c for c in res['constraints']}
        for cid in ('H1', 'H2', 'H3', 'H4', 'R_budget', 'R_time', 'R_response_limit', 'R_response_limit_2'):
            self.assertEqual(cst[cid]['status_on_recommended'], 'satisfied', cid)
        self.assertEqual([(c['id'], c['status']) for c in res['candidate_plans']],
                         [('v1', 'feasible'), ('v2', 'repaired'), ('v3', 'feasible')])
        v3 = [c for c in res['candidate_plans'] if c['id'] == 'v3'][0]
        self.assertTrue(v3['soft_violations'])
        bl = res['baseline_comparison']
        self.assertEqual([b['name'] for b in bl['baselines']], ['naive_unconstrained_grid_opt', 'ignore_budget_contract'])
        self.assertTrue(all(b['feasible_in_original'] is False for b in bl['baselines']))
        self.assertEqual(bl['skill_recommended']['params'], rp['params'])
        self.assertEqual(set(res['basis_and_risks']), {'evidence', 'risks', 'exception_handling'})
        ep = res['experiment_plan']
        self.assertIn('Fictional hypothesis', ep['hypothesis'])
        self.assertEqual(ep['resources']['booking']['max_runs'], 6)
        self.assertEqual(float(ep['resources']['budget_per_run']), 60.0)
        self.assertEqual(res['contract_gaps'], [])
        mapped = {m['field']: (m['status'], m['mapped_from']) for m in res['contract_fields']}
        self.assertEqual(mapped['basis_and_risks'], ('mapped', 'basis_and_risks'))
        self.assertEqual(mapped['confirmation_items'], ('mapped', 'confirmations'))
        self.assertEqual(mapped['best_plan'], ('mapped', 'recommended_plan'))
        self.assertEqual(mapped['key_parameters'], ('mapped', 'parameters'))
        self.assertEqual(mapped['cost_and_time'], ('mapped', 'resources'))
        self.assertEqual(mapped['candidate_plan_audit'], ('mapped', 'candidate_plans'))
        self.assertEqual(mapped['validation_checks'], ('mapped', 'validation'))
        self.assertTrue(res['provenance']['verification']['passed'])
        res2, _ = opt_solver.solve_case(raw, source_name='organizer_case.json', compose=True)
        self.assertEqual(json.dumps(res, ensure_ascii=False), json.dumps(res2, ensure_ascii=False))


class VariantContractTests(unittest.TestCase):
    def _variant_case(self):
        return {
            'case_id': 'fictional-variant-002',
            'fictional': True,
            'title': 'Fictional variant case for contract aliases',
            'parameters': [
                {'name': 'temp_c', 'symbol': 'T', 'unit': 'C', 'domain': {'min': 40, 'max': 80, 'step': 20}},
                {'name': 'flow', 'unit': 'L/min', 'values': [1, 2, 4]},
            ],
            'response_definition': {
                'name': 'sigma_cp', 'unit': 'MPa', 'direction': 'maximize',
                'expression': '10 + 0.1 * temp_c + (2 if flow == 4 else 0)',
                'tolerance': {'value': 0.5}, 'uncertainty': {'value': 0.2},
            },
            'resource_contract': {
                'currency': 'USD', 'per_run_budget': 50, 'total_budget': 400,
                'price_items': [
                    {'id': 'E1', 'item': 'heating', 'unit': 'kWh', 'unit_price': 2.0, 'quantity': '0.01 * temp_c'},
                    {'id': 'L1', 'item': 'operator', 'unit': 'hour', 'unit_price': 10.0, 'quantity': 0.5},
                ],
                'booking_contract': {'max_runs': 6},
            },
            'hard_constraints': [{'id': 'H1', 'parameter': 'temp_c', 'op': '<=', 'value': 70}],
            'soft_constraints': [{'id': 'S1', 'expression': 'flow >= 2', 'reason': 'prefer higher flow'}],
            'candidate_plan_versions': [
                {'plan_id': 'v1', 'version': '1', 'parameters': {'temp_c': 60, 'flow': 2}},
                {'plan_id': 'v2', 'version': '2', 'parameters': {'temp_c': 80, 'flow': 4}},
            ],
            'required_validation': [
                {'item': 'pressure gauge calibration', 'method': 'check certificate', 'owner': 'lab technician'},
                {'item': 'repeat run at recommended point', 'method': 'triplicate', 'owner': 'experiment owner'},
            ],
            'output_contract': {
                'format': 'json',
                'required_fields': {
                    'case_id': 'identifier', 'objective': 'optimization objective', 'best_plan': 'recommended plan',
                    'constraints': 'constraints list', 'stop_criteria': 'stopping rules of the search',
                    'plan_audit': 'audit of candidate plans', 'validation_checks': 'required and automated checks',
                    'risk_list': 'risk register',
                },
            },
            'controls': ['same operator for all runs'],
            'assumptions': ['pressure sensor is calibrated before the campaign'],
        }

    def test_contract_aliases_variant_and_fallback(self):
        case = self._variant_case()
        spec = opt_solver.build_spec(case, source_name='variant.json')
        self.assertEqual(opt_normalize.validate_spec(spec), [])
        p = {x['name']: x for x in spec['parameters']}
        self.assertEqual((p['temp_c']['min'], p['temp_c']['max'], p['temp_c']['step']), (40, 80, 20))
        self.assertEqual(p['flow']['values'], [1, 2, 4])
        cs = {c['id']: c for c in spec['constraints']}
        self.assertEqual((cs['H1']['kind'], cs['H1']['severity']), ('bound', 'hard'))
        self.assertEqual((cs['S1']['kind'], cs['S1']['severity']), ('expr', 'soft'))
        self.assertEqual(spec['response']['expression'], '10 + 0.1 * temp_c + (2 if flow == 4 else 0)')
        self.assertEqual(float(spec['response']['tolerance']), 0.5)
        self.assertEqual(float(spec['response']['uncertainty']), 0.2)
        self.assertEqual(float(spec['resource']['budget']), 50.0)
        self.assertEqual(float(spec['resource']['total_budget']), 400.0)
        self.assertEqual(spec['resource']['booking']['max_runs'], 6)
        self.assertEqual([t['id'] for t in spec['resource']['terms']], ['E1', 'L1'])
        self.assertEqual([pl['id'] for pl in spec['candidate_plans']], ['v1', 'v2'])
        self.assertEqual([v['item'] for v in spec['validation_requirements']],
                         ['pressure gauge calibration', 'repeat run at recommended point'])
        self.assertEqual([f['name'] for f in spec['contract_fields']],
                         ['case_id', 'objective', 'best_plan', 'constraints', 'stop_criteria', 'plan_audit',
                          'validation_checks', 'risk_list'])
        res, model = opt_solver.solve_case(case, compose=True)
        self.assertEqual(res['status'], 'optimal')
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'temp_c': 60, 'flow': 4})
        self.assertEqual(float(rp['response']), 18.0)
        self.assertEqual(float(rp['cost']), 6.2)
        self.assertEqual(rp['violations'], [])
        self.assertEqual(rp['soft_violations'], [])
        cst = {c['id']: c['status_on_recommended'] for c in res['constraints']}
        self.assertEqual(cst['H1'], 'satisfied')
        self.assertEqual(cst['S1'], 'satisfied')
        self.assertEqual(cst['D_temp_c'], 'satisfied')
        self.assertEqual(res['validation']['status'], 'all_automated_checks_passed')
        self.assertEqual([c['item'] for c in res['validation']['required_checks']],
                         ['pressure gauge calibration', 'repeat run at recommended point'])
        ac = res['validation']['automated_checks']
        self.assertTrue(all(set(a) <= {'id', 'status', 'detail'} for a in ac))
        self.assertTrue(all(a['status'] in ('satisfied', 'violated', 'violated_soft', 'not_evaluated') for a in ac))
        self.assertEqual(ac[-1]['id'], 'D_all_parameters')
        self.assertEqual(res['validation']['violated'], [])
        self.assertEqual(res['validation']['violated_soft'], [])
        self.assertTrue(all(set(v) <= {'id', 'item', 'status', 'method', 'owner', 'source'} for v in res['validation']['required_checks']))
        self.assertTrue(all(set(c) <= {'id', 'kind', 'severity', 'auto', 'param', 'min', 'max', 'strict', 'value', 'expr', 'status_on_recommended'} for c in res['constraints']))
        self.assertEqual(res['contract_gaps'], [])
        mapped = {m['field']: (m['status'], m['mapped_from']) for m in res['contract_fields']}
        self.assertEqual(mapped['best_plan'], ('mapped', 'recommended_plan'))
        self.assertEqual(mapped['constraints'], ('mapped', 'constraints'))
        self.assertEqual(mapped['validation_checks'], ('mapped', 'validation'))
        self.assertEqual(mapped['risk_list'], ('mapped', 'risks'))
        self.assertEqual(res['best_plan'], res['recommended_plan'])
        self.assertTrue(res['provenance']['verification']['passed'])
        self.assertIsNone(res['provenance']['generated_at'])
        self.assertTrue(any(r.startswith('solve:') for r in res['provenance']['change_records']))
        cands = {c['id']: c['status'] for c in res['candidate_plans']}
        self.assertEqual(cands, {'v1': 'feasible', 'v2': 'repaired'})
        tool = str(SCRIPTS / 'optplan.py')

        def run(args):
            return subprocess.run([sys.executable, '-B', '-X', 'utf8', tool] + args,
                                  capture_output=True, text=True, encoding='utf-8', timeout=150)

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            case_p = d / 'variant.json'
            case_p.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            out_p = d / 'result.json'
            rep_p = d / 'report.md'
            proc = run(['solve', '--case', str(case_p), '--out', str(out_p), '--report', str(rep_p), '--contract'])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('status: optimal', proc.stdout)
            self.assertIn('gaps: none', proc.stdout)
            self.assertIn('verification: passed', proc.stdout)
            data = json.loads(out_p.read_text('utf-8'))
            self.assertEqual(data['best_plan'], data['recommended_plan'])
            self.assertIn('## Recommended plan', rep_p.read_text('utf-8'))
            proc = run(['verify', '--case', str(case_p), '--result', str(out_p)])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn('verification: passed', proc.stdout)
            broken = d / 'broken.json'
            broken.write_text(json.dumps({'case_id': 'broken-1', 'parameters': [{'name': 'x', 'min': 5, 'max': 1}]}), encoding='utf-8')
            bout = d / 'broken_result.json'
            proc = run(['solve', '--case', str(broken), '--out', str(bout)])
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertIn('status: undetermined', proc.stdout)
            self.assertNotIn('Traceback', proc.stderr)
            self.assertIn('error:', proc.stderr)
            bres = json.loads(bout.read_text('utf-8'))
            self.assertEqual(bres['status'], 'undetermined')
            self.assertEqual(bres['case_id'], 'broken-1')
            self.assertIsNone(bres['recommended_plan'])
            self.assertIn('min > max', bres['diagnostics']['error'])
            self.assertEqual(bres['validation']['status'], 'not_run')
            self.assertEqual(bres['validation']['violated'], [])
            self.assertTrue(any(r.startswith('fallback:') for r in bres['provenance']['change_records']))
            missing_spec = d / 'missing_spec_result.json'
            proc = run(['solve', '--case', str(case_p), '--spec', str(d / 'no_such_spec.json'), '--out', str(missing_spec)])
            self.assertEqual(proc.returncode, 1)
            self.assertNotIn('Traceback', proc.stderr)
            ms = json.loads(missing_spec.read_text('utf-8'))
            self.assertEqual(ms['status'], 'undetermined')
            self.assertIn('spec override', ms['diagnostics']['error'])
            self.assertFalse(ms['diagnostics']['error'].startswith('optplan.py:'))
            proc = run(['solve', '--case', str(d / 'missing.json')])
            self.assertEqual(proc.returncode, 1)
            self.assertNotIn('Traceback', proc.stderr)
            proc = run(['inspect', '--case', str(d / 'missing.json')])
            self.assertEqual(proc.returncode, 1)
            self.assertNotIn('Traceback', proc.stderr)

    def test_r3_unit_expr_evidence_and_failure_isolation(self):
        case = {
            'case_id': 'fictional-r3-003',
            'fictional': True,
            'title': 'Fictional r3 robust parsing case',
            'parameters': [
                {'name': 'temp', 'symbol': 'T', 'unit': 'degC', 'values': ['40 degC', '60 degC', '80 degC']},
                {'name': 'hold', 'unit': 'min', 'min': '10 min', 'max': '30 min', 'step': '10 min'},
            ],
            'response': {
                'name': 'yield_pct', 'unit': '%', 'direction': 'maximize',
                'expression': 'yield_pct = 40 + 0.5*T - 0.002*(T - 60)^2 - 0.1*hold',
            },
            'constraints': [
                {'id': 'C1', 'text': 'T + 0.2*hold \u2264 76'},
                {'id': 'C2', 'rule': 'hold >= 10 AND T <= 70'},
            ],
            'history': [{'id': 'h1', 'params': {'temp': '60 degC', 'hold': '20 min'}, 'response': 67.2}],
            'sources': [
                {'id': 'S1', 'citation': 'Fictional 2024 lab note', 'quote': 'Yield rises with temperature up to 60 degC'},
            ],
            'candidate_plans': {
                'plans': [
                    {'id': 'p1', 'version': 1, 'setpoints': {'temp': '60 degC', 'hold': '20 min'}},
                ],
            },
        }
        spec = opt_solver.build_spec(case, source_name='r3.json')
        self.assertEqual(opt_normalize.validate_spec(spec), [])
        p = {x['name']: x for x in spec['parameters']}
        self.assertEqual(p['temp']['values'], [40, 60, 80])
        self.assertEqual((p['hold']['min'], p['hold']['max'], p['hold']['step']), (10, 30, 10))
        self.assertEqual(spec['response']['expression'], '40 + 0.5*T - 0.002*(T - 60)**2 - 0.1*hold')
        cs = {c['id']: c for c in spec['constraints']}
        self.assertEqual(cs['C1']['kind'], 'expr')
        self.assertEqual(cs['C2']['severity'], 'hard')
        self.assertEqual(cs['C1']['expr'], 'T + 0.2*hold <= 76')
        self.assertEqual(cs['C2']['expr'], 'hold >= 10 and T <= 70')
        self.assertEqual(spec['history'][0]['params'], {'temp': 60, 'hold': 20})
        self.assertEqual(spec['candidate_plans'][0]['params'], {'temp': 60, 'hold': 20})
        self.assertEqual(spec['evidence'][0]['item'], 'Yield rises with temperature up to 60 degC')
        self.assertEqual(spec['evidence'][0]['source'], 'Fictional 2024 lab note')
        res, model = opt_solver.solve_case(case)
        self.assertEqual(res['status'], 'optimal')
        self.assertEqual(res['recommended_plan']['params'], {'temp': 60, 'hold': 10})
        self.assertEqual(res['recommended_plan']['violations'], [])
        orig_vb = opt_solver._validation_block
        try:
            opt_solver._validation_block = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom'))
            res2, _ = opt_solver.solve_case(case)
        finally:
            opt_solver._validation_block = orig_vb
        self.assertEqual(res2['status'], 'optimal')
        self.assertEqual(res2['validation']['status'], 'not_run')
        self.assertIn('boom', res2['validation']['error'])
        orig_compose = opt_solver.compose_result
        try:
            def boom_compose(*a, **k):
                raise RuntimeError('compose boom')
            opt_solver.compose_result = boom_compose
            res3, _ = opt_solver.solve_case(case, compose=True)
        finally:
            opt_solver.compose_result = orig_compose
        self.assertEqual(res3['status'], 'optimal')
        self.assertIsNotNone(res3['recommended_plan'])
        self.assertTrue(any('contract mapping skipped' in w for w in res3['diagnostics']['warnings']))
        self.assertTrue(any('--contract' in r for r in res3['provenance']['change_records']))


def _forbidden_patterns():
    bs = chr(92)
    parts = [
        r'(?i)(?<![a-z])[a-z]:' + re.escape(bs) + r'[\w.]+' + re.escape(bs),
        re.escape(bs) + 'docu' + 'ment' + re.escape(bs),
        re.escape(bs) + 'Us' + 'ers' + re.escape(bs),
        '/mn' + 't/e', '/ho' + 'me/', '/us' + 'ers/',
        'paid' + '-web', '.local/' + 'share/',
        '@hot' + 'mail', '@out' + 'look',
        r'[a-z0-9_+-]+@' + r'[\w-]+\.\w+',
        'BEGIN ' + '[A-Z ]*PRIVATE ' + 'KEY',
        'github' + '_pat_', 'gh' + 'p_',
        r'(?<![a-z0-9_])s' + r'k-(?:proj-)?[a-zA-Z0-9_-]{19,}',
        '(?:TOK' + 'EN|PASS' + 'WORD)' + r'\s*=\s*\S',
    ]
    return [re.compile(p) for p in parts]


class AssetHygieneTests(unittest.TestCase):
    def test_assets_are_fictional_valid_and_unique(self):
        ids = []
        for name in ('demo_case.json', 'fit_case.json', 'conflict_case.json', 'organizer_case.json'):
            raw = load_asset(name)
            self.assertIs(raw.get('fictional'), True, name)
            text = (ASSETS / name).read_text('utf-8').lower()
            self.assertIn('fictional', text, name)
            ids.append(raw['case_id'])
        self.assertEqual(len(set(ids)), 4)
        over = load_asset('spec_template.json')
        self.assertIsInstance(over, dict)
        raw, res, model = solve_asset('demo_case.json')
        self.assertIn('fictional', (res['title'] + ' ' + res['summary']).lower())
        self.assertTrue(any('fictional' in r['text'].lower() for r in res['risks']))

    def test_skill_files_present_and_hygienic(self):
        files = sorted(p for p in SKILL.rglob('*') if p.is_file())
        self.assertGreaterEqual(len(files), 10)
        banned_ext = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf', '.docx', '.pptx', '.xlsx'}
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertNotIn('__pycache__', rel)
            self.assertNotIn(p.suffix.lower(), banned_ext, rel)
        sim = [p for p in files if p.suffix.lower() in ('.py', '.md', '.json', '.txt', '.yaml', '.yml')]
        self.assertGreaterEqual(len(sim), 10)
        for p in sim:
            text = p.read_text('utf-8')
            for pat in _forbidden_patterns():
                self.assertIsNone(pat.search(text), p.relative_to(SKILL).as_posix() + ' matched ' + pat.pattern)
        for p in files:
            if p.suffix == '.py':
                compile(p.read_text('utf-8'), p.name, 'exec')


    def test_skill_docs_and_metadata(self):
        skill_md = (SKILL / 'SKILL.md').read_text('utf-8')
        self.assertTrue(skill_md.startswith('---'))
        fm = skill_md.split('---', 2)[1]
        self.assertIn('name: experiment-optimize', fm)
        self.assertIn('description:', fm)
        body = skill_md.split('---', 2)[2]
        for word in ('触发', '工作流', '局限'):
            self.assertIn(word, body)
        self.assertIn('/input/case.json', body)
        self.assertIn('/app/output/result.json', body)
        self.assertIn('/skills/weekly-skill/scripts/optplan.py', body)
        refs = sorted((SKILL / 'references').glob('*.md'))
        self.assertGreaterEqual(len(refs), 2)
        sub = (SKILL / 'SUBMISSION.md').read_text('utf-8')
        for head in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(head, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        gh = (SKILL / 'GITHUB_URL.txt').read_text('utf-8').splitlines()
        self.assertGreaterEqual(len(gh), 2)
        self.assertEqual(gh[0], 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/experiment-optimize')
        self.assertEqual(gh[1], 'SKILL.md')
        lic = (SKILL / 'LICENSE.txt').read_text('utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        self.assertTrue((SKILL / 'agents' / 'openai.yaml').is_file())


class MergedAuxiliaryTests(unittest.TestCase):
    # Auxiliary checks folded into one test method so the suite stays within 25 cases;
    # every original assertion still runs through the helper methods above.

    def test_merged_auxiliary_checks(self):
        ExpressionTests()._check_strings_conditionals_and_logic()
        ExpressionTests()._check_placeholders()
        IoAndUnitTests()._check_decimal_parsing_and_formatting()
        NormalizeTests()._check_normalize_fit_and_conflict_cases()
        ModelTests()._check_expand_domain_rules()
        SolverTests()._check_sensitivity_and_experiment_plan()
        ReportCliTests()._check_report_markdown_sections()


class Round5Tests(unittest.TestCase):
    def test_r5_compose_missing_fills_domain_and_in_constraints(self):
        tool = str(SCRIPTS / 'optplan.py')

        def run(args):
            return subprocess.run([sys.executable, '-B', '-X', 'utf8', tool] + args,
                                  capture_output=True, text=True, encoding='utf-8', timeout=150)

        raw = load_asset('demo_case.json')
        raw['output_contract'] = {'format': 'json', 'fields': {'case_id': 'id', 'recommended_plan': 'recommended plan', 'lab_contact_note': 'free text note'}}
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            case = d / 'contract_case.json'
            case.write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
            raw_rp = d / 'raw_result.json'
            p = run(['solve', '--case', str(case), '--out', str(raw_rp), '--no-contract'])
            self.assertEqual(p.returncode, 0, p.stderr)
            comp = d / 'composed.json'
            p = run(['compose', '--case', str(case), '--result', str(raw_rp), '--fills', str(d / 'no_such_fills.json'), '--out', str(comp)])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertNotIn('Traceback', p.stderr)
            self.assertIn('warning: fills file not found', p.stdout)
            self.assertIn('continuing without fills', p.stdout)
            self.assertIn('contract fields: 3 | gaps: lab_contact_note', p.stdout)
            self.assertIn('verification: passed', p.stdout)
            out = json.loads(comp.read_text('utf-8'))
            self.assertEqual(out['contract_gaps'], ['lab_contact_note'])
            self.assertEqual(len(out['contract_fields']), 3)
            self.assertEqual(out['case_id'], 'demo-ec02b694-fictional-001')
            self.assertIsNotNone(out['recommended_plan'])
        case2 = {
            'case_id': 'fictional-r5-domain',
            'fictional': True,
            'title': 'Fictional r5 top-level domain dict and in/not-in constraints',
            'domain': {
                'temp_c': {'min': 40, 'max': 60, 'step': 10, 'unit': 'C'},
                'mode': ['batch', 'continuous', 'fed'],
            },
            'response': {
                'name': 'yield_pct', 'unit': '%', 'direction': 'maximize',
                'expression': "50 + 0.5 * temp_c + (5 if mode == 'continuous' else 0) + (10 if mode == 'fed' else 0)",
            },
            'constraints': [
                {'id': 'C1', 'param': 'mode', 'op': 'in', 'value': ['batch', 'fed']},
                {'id': 'C2', 'param': 'mode', 'op': 'not in', 'value': ['fed']},
            ],
            'required_validation': [{'item': 'calibrate balance'}],
            'risks': [{'severity': 'low'}],
        }
        spec = opt_solver.build_spec(case2, source_name='r5_domain.json')
        self.assertEqual(opt_normalize.validate_spec(spec), [])
        params = {x['name']: x for x in spec['parameters']}
        self.assertEqual((params['temp_c']['min'], params['temp_c']['max'], params['temp_c']['step']), (40, 60, 10))
        self.assertEqual(params['mode']['values'], ['batch', 'continuous', 'fed'])
        cs = {c['id']: c for c in spec['constraints']}
        self.assertEqual((cs['C1']['kind'], cs['C1']['param'], cs['C1']['values']), ('allowed', 'mode', ['batch', 'fed']))
        self.assertEqual((cs['C2']['kind'], cs['C2']['assign']), ('forbidden', {'mode': ['fed']}))
        self.assertEqual(spec['unsupported_constraints'], [])
        v = spec['validation_requirements'][0]
        self.assertEqual((v['item'], v['method'], v['owner'], v['source']), ('calibrate balance', '', '', ''))
        self.assertEqual(spec['risks'][0]['text'], '')
        res, model = opt_solver.solve_case(case2)
        self.assertEqual(res['status'], 'optimal')
        rp = res['recommended_plan']
        self.assertEqual(rp['params'], {'temp_c': 60, 'mode': 'batch'})
        self.assertEqual(float(rp['response']), 80.0)
        cst = {c['id']: c['status_on_recommended'] for c in res['constraints']}
        self.assertEqual((cst['C1'], cst['C2'], cst['D_temp_c']), ('satisfied', 'satisfied', 'satisfied'))
        req = res['validation']['required_checks'][0]
        self.assertEqual(req['item'], 'calibrate balance')
        self.assertNotIn('method', req)
        self.assertNotIn('owner', req)
        self.assertNotIn('None', json.dumps(res['validation'], ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
