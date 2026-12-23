'''Regression tests for the reading-numerics skill (stdlib only, offline).'''
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parents[1] / 'skills' / 'reading-numerics'
SCRIPT = SKILL_DIR / 'scripts' / 'numrepro.py'
DEMO_CASE = SKILL_DIR / 'assets' / 'demo_case.json'
sys.path.insert(0, str(SKILL_DIR / 'scripts'))

import np_compare as C
import np_params as P
import np_util as U

INLINE_SCALE = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    payload = json.load(fh)\n'
    'metrics = {"y": 2.0 * float(payload["params"].get("scale", 1.0)), "other": 7.0}\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
)

INLINE_FAIL = 'import sys\nsys.exit(3)\n'

INLINE_NAN = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    json.load(fh)\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": {"y": float("nan"), "other": 7.0}}, fh)\n'
)

INLINE_SLEEP = 'import time\ntime.sleep(5)\n'


def make_claim(raw, method_ids=('M',)):
    claims, diags = C.normalize_claims([raw], list(method_ids))
    return claims[0]


def lookup_fixed(value):
    return lambda mid, metric: {'present': value is not None, 'value': value}


class NumReproTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='nr-test-'))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, '-B', str(SCRIPT)] + [str(a) for a in args],
            capture_output=True, text=True, encoding='utf-8', cwd=str(self.tmp),
        )

    def write_case(self, obj, name='case.json', bom=False, crlf=False):
        path = self.tmp / name
        text = json.dumps(obj, ensure_ascii=False, indent=2)
        if crlf:
            text = text.replace('\n', '\r\n')
        data = text.encode('utf-8')
        if bom:
            data = b'\xef\xbb\xbf' + data
        path.write_bytes(data)
        return path

    def base_case(self, **overrides):
        case = {
            'case_id': 'T-1',
            'methods': [{'id': 'M', 'code': INLINE_SCALE, 'params': ['scale'], 'timeout': 20}],
            'parameters': [{'name': 'scale', 'value': 2, 'source': 'paper_body', 'locator': 'Table 1'}],
            'required_params': ['scale'],
            'claims': [{'id': 'K1', 'method': 'M', 'metric': 'y', 'value': 4.0, 'value_text': '4.0', 'tolerance': {'abs': 1e-9}, 'locator': 'Table 2'}],
        }
        case.update(overrides)
        return case


class DemoAndCliTests(NumReproTestBase):
    def test_demo_end_to_end_and_contract(self):
        out = self.tmp / 'demo-out'
        cp = self.run_cli('demo', out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        for name in ('report.json', 'result.json', 'report.md'):
            self.assertTrue((out / name).is_file(), name)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['verdict']['label'], 'partially_reproduced')
        self.assertEqual(report['confidence'], 'medium')
        counts = report['summary']
        self.assertEqual((counts['claims_total'], counts['required_total']), (6, 6))
        self.assertEqual((counts['match'], counts['mismatch']), (3, 1))
        self.assertEqual(counts['indeterminate_within_paper_rounding'], 1)
        self.assertEqual(counts['missing_measurement'], 1)
        statuses = {c['claim_id']: (c['status'], c['cause']) for c in report['claims']}
        self.assertEqual(statuses['C1'], ('mismatch', 'parameter_conflict_sensitive'))
        self.assertEqual(statuses['C2'], ('match', None))
        self.assertEqual(statuses['C4'], ('match', None))
        self.assertEqual(statuses['C5'], ('indeterminate_within_paper_rounding', 'paper_rounding'))
        self.assertEqual(statuses['C6'], ('missing_measurement', 'missing_implementation_output'))
        self.assertEqual(len(report['sensitivity']), 6)
        self.assertTrue(report['sources'])
        original = json.loads(DEMO_CASE.read_text('utf-8'))
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['case_id'], 'SYN-QUAD-001')
        for key, value in original.items():
            self.assertIn(key, result)
            self.assertEqual(result[key], value, key)
        self.assertEqual(result['status'], 'partially_reproduced')
        self.assertEqual(result['reproduction'], report)
        md = (out / 'report.md').read_text('utf-8')
        self.assertIn('SYN-QUAD-001', md)
        self.assertIn('partially_reproduced', md)
        self.assertIn('Attributions and next actions', md)

    def test_demo_deterministic_and_verify_ok(self):
        out1 = self.tmp / 'det1'
        out2 = self.tmp / 'det2'
        self.assertEqual(self.run_cli('demo', out1).returncode, 0)
        self.assertEqual(self.run_cli('demo', out2).returncode, 0)
        for name in ('report.json', 'result.json', 'report.md'):
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)
        cp = self.run_cli('verify', DEMO_CASE, out1)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        payload = json.loads(cp.stdout)
        self.assertTrue(payload['ok'])
        self.assertIn('deterministic_rerun', payload['checks'])
        self.assertIn('input_fields_preserved', payload['checks'])

    def test_verify_detects_tampered_report(self):
        out = self.tmp / 'tamper-src'
        self.assertEqual(self.run_cli('demo', out).returncode, 0)
        bad = self.tmp / 'tamper-dst'
        shutil.copytree(str(out), str(bad))
        report_path = bad / 'report.json'
        report = json.loads(report_path.read_text('utf-8'))
        report['claims'][0]['measured'] = report['claims'][0]['measured'] + 0.5
        report_path.write_text(U.canonical_json(report, pretty=True) + '\n', encoding='utf-8')
        cp = self.run_cli('verify', DEMO_CASE, bad)
        self.assertEqual(cp.returncode, 3, cp.stdout + cp.stderr)
        payload = json.loads(cp.stdout)
        self.assertFalse(payload['ok'])
        self.assertTrue(any('different report' in m for m in payload['failure_messages']), payload['failure_messages'])

    def test_demo_baseline_comparison(self):
        cp = self.run_cli('baseline', DEMO_CASE)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        data = json.loads(cp.stdout)
        self.assertEqual(data['expected_overall'], 'partially_reproduced')
        naive = data['naive']
        rigorous = data['rigorous']
        self.assertEqual(naive['overall'], 'not_reproduced')
        self.assertFalse(naive['overall_matches_expected'])
        self.assertEqual(naive['status_correct'], 4)
        self.assertEqual(naive['cause_correct'], 2)
        self.assertEqual(naive['overclaim_claims'], ['C5'])
        self.assertEqual(rigorous['overall'], 'partially_reproduced')
        self.assertTrue(rigorous['overall_matches_expected'])
        self.assertEqual(rigorous['status_correct'], 6)
        self.assertEqual(rigorous['cause_correct'], 6)
        self.assertEqual(rigorous['overclaim_claims'], [])
        self.assertEqual(len(data['rows']), 6)

    def test_inspect_demo_text_and_json(self):
        cp = self.run_cli('inspect', DEMO_CASE)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn('case_id: SYN-QUAD-001', cp.stdout)
        self.assertIn('claims: 6', cp.stdout)
        cp2 = self.run_cli('inspect', DEMO_CASE, '--json')
        data = json.loads(cp2.stdout)
        self.assertEqual(data['methods'], 2)
        self.assertEqual(data['claims'], 6)
        self.assertEqual(data['parameter_entries'], 9)
        self.assertEqual(data['missing_materials'], ['author_repo', 'raw_dataset'])
        self.assertIn('paper', data['unknown_top_level_keys'])

    def test_bad_case_inputs_are_readable(self):
        bad = self.tmp / 'bad.json'
        bad.write_text('{broken json', encoding='utf-8')
        cp = self.run_cli('inspect', bad)
        self.assertEqual(cp.returncode, 2)
        payload = json.loads(cp.stdout)
        self.assertEqual(payload['diagnostics'][0]['code'], 'json_error')
        self.assertNotIn('Traceback', cp.stderr)
        cp = self.run_cli('inspect', self.tmp / 'nope.json')
        self.assertEqual(cp.returncode, 2)
        payload = json.loads(cp.stdout)
        self.assertEqual(payload['diagnostics'][0]['code'], 'io_error')

    def test_invalid_section_shapes_rejected(self):
        case = self.base_case(parameters={'scale': 2})
        path = self.write_case(case)
        cp = self.run_cli('inspect', path)
        self.assertEqual(cp.returncode, 2)
        payload = json.loads(cp.stdout)
        self.assertEqual(payload['diagnostics'][0]['code'], 'parameters_shape')
        case = self.base_case(claims='none')
        path2 = self.write_case(case, name='case2.json')
        cp = self.run_cli('run', path2, self.tmp / 'out-bad')
        self.assertEqual(cp.returncode, 2)
        payload = json.loads(cp.stdout)
        self.assertEqual(payload['diagnostics'][0]['code'], 'claims_invalid')

    def test_output_directory_must_be_empty(self):
        out = self.tmp / 'nonempty'
        out.mkdir()
        (out / 'old.txt').write_text('x', encoding='utf-8')
        cp = self.run_cli('demo', out)
        self.assertEqual(cp.returncode, 2)
        payload = json.loads(cp.stdout)
        self.assertEqual(payload['diagnostics'][0]['code'], 'outdir_not_empty')

    def test_version_flag(self):
        cp = self.run_cli('--version')
        self.assertEqual(cp.returncode, 0)
        self.assertEqual(cp.stdout.strip(), 'numrepro 1.0.0')


class ParameterTests(NumReproTestBase):
    def test_units_and_aliases_merge_without_conflict(self):
        entries = [
            {'name': 'timeout_s', 'value': 90, 'unit': 's', 'source': 'paper_body', 'locator': 'p.2'},
            {'name': 'timeout', 'value': 1.5, 'unit': 'min', 'source': 'appendix', 'locator': 'p.9'},
            {'name': 'timeout_s', 'value': 90000, 'unit': 'ms', 'source': 'repo_config', 'locator': 'cfg'},
        ]
        aliases = {'timeout_s': 'timeout_s', 'timeout': 'timeout_s'}
        report, contexts, diags = P.reconcile(entries, [], [], aliases, {})
        rec = contexts['global']['timeout_s']
        self.assertEqual(rec['status'], 'resolved')
        self.assertFalse(rec['conflict'])
        self.assertEqual(rec['value'], 90)
        self.assertEqual(rec['unit'], 's')
        self.assertEqual(rec['classification'], 'explicit_reported')
        self.assertEqual(report['conflicts'], [])
        entries = [
            {'name': 'weird', 'value': 3, 'unit': 'widgets', 'source': 'mystery'},
            {'name': 'seed', 'value': 0},
        ]
        report, contexts, diags = P.reconcile(entries, [], [], {}, {})
        codes = [d['code'] for d in diags]
        self.assertIn('param_source_unknown', codes)
        self.assertIn('param_unit_unknown', codes)
        self.assertIn('param_source_missing', codes)
        self.assertEqual(contexts['global']['weird']['classification'], 'self_assigned')

    def test_conflict_resolution_and_alternatives(self):
        entries = [
            {'name': 'n_panels', 'value': 64, 'unit': 'panels', 'source': 'paper_body', 'locator': 'Sec. 3'},
            {'name': 'n_panels', 'value': 128, 'unit': 'panels', 'source': 'appendix', 'locator': 'Table A1'},
            {'name': 'n_panels', 'value': 32, 'unit': 'panels', 'source': 'code_default', 'locator': 'code'},
        ]
        report, contexts, diags = P.reconcile(entries, [], ['n_panels'], {}, {})
        rec = contexts['global']['n_panels']
        self.assertTrue(rec['conflict'])
        self.assertEqual(rec['status'], 'resolved')
        self.assertEqual(rec['value'], 64)
        self.assertEqual(rec['source'], 'paper_body')
        self.assertEqual(rec['classification'], 'explicit_reported')
        self.assertEqual(report['conflicts'][0]['resolution'], 'resolved')
        alts = P.numeric_alternatives(rec)
        self.assertEqual([a['value'] for a in alts], [128, 32])
        self.assertEqual(alts[0]['source'], 'appendix')
        self.assertEqual(alts[1]['source'], 'code_default')
        entries = [
            {'name': 'timeout_s', 'value': 90, 'unit': 's', 'source': 'paper_body'},
            {'name': 'timeout_s', 'value': 60000, 'unit': 'ms', 'source': 'code_default'},
        ]
        report, contexts, diags = P.reconcile(entries, [], [], {}, {})
        rec = contexts['global']['timeout_s']
        self.assertTrue(rec['conflict'])
        alts = P.numeric_alternatives(rec)
        self.assertEqual(len(alts), 1)
        self.assertEqual(P.alternate_value(rec, alts[0]), 60)

    def test_unresolved_conflict_at_same_priority(self):
        entries = [
            {'name': 'n_panels', 'value': 64, 'source': 'paper_body', 'locator': 'p.5'},
            {'name': 'n_panels', 'value': 128, 'source': 'paper_text', 'locator': 'p.6'},
        ]
        report, contexts, diags = P.reconcile(entries, [], [], {}, {})
        rec = contexts['global']['n_panels']
        self.assertEqual(rec['status'], 'unresolved_conflict')
        self.assertEqual(rec['classification'], 'unresolved_conflict')
        self.assertIsNone(rec['value'])
        self.assertEqual(report['conflicts'][0]['resolution'], 'unresolved')

    def test_missing_required_blocks_method_and_claim(self):
        case = self.base_case(required_params=['scale', 'missing_param'])
        path = self.write_case(case)
        out = self.tmp / 'out-missing-param'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        run = report['method_runs'][0]
        self.assertEqual(run['status'], 'blocked')
        self.assertTrue(any('missing_required_parameter:missing_param' in b for b in run['blockers']))
        claim = report['claims'][0]
        self.assertEqual(claim['status'], 'missing_measurement')
        self.assertEqual(claim['cause'], 'missing_required_parameter')
        self.assertEqual(report['verdict']['label'], 'cannot_determine')
        self.assertEqual(report['confidence'], 'low')


class MethodRunTests(NumReproTestBase):
    def test_inline_method_match_and_missing_metric(self):
        case = self.base_case(claims=[
            {'id': 'K1', 'method': 'M', 'metric': 'y', 'value': 4.0, 'value_text': '4.0', 'tolerance': {'abs': 1e-9}, 'locator': 'Table 2'},
            {'id': 'K2', 'method': 'M', 'metric': 'absent_metric', 'value': 7.0, 'value_text': '7.0', 'tolerance': {'abs': 1e-9}, 'locator': 'Table 2'},
        ])
        path = self.write_case(case)
        out = self.tmp / 'out-inline'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        run = report['method_runs'][0]
        self.assertEqual(run['status'], 'ok')
        self.assertEqual(run['metrics']['y'], 4.0)
        self.assertEqual(run['metrics']['other'], 7.0)
        statuses = {c['claim_id']: (c['status'], c['cause']) for c in report['claims']}
        self.assertEqual(statuses['K1'], ('match', None))
        self.assertEqual(statuses['K2'], ('missing_measurement', 'missing_implementation_output'))
        self.assertEqual(report['verdict']['label'], 'partially_reproduced')
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_error_nonfinite_and_timeout_methods(self):
        case = {
            'case_id': 'T-ERR',
            'methods': [
                {'id': 'E', 'code': INLINE_FAIL, 'timeout': 20},
                {'id': 'N', 'code': INLINE_NAN, 'timeout': 20},
                {'id': 'S', 'code': INLINE_SLEEP, 'timeout': 1},
            ],
            'parameters': [],
            'claims': [
                {'id': 'E1', 'method': 'E', 'metric': 'y', 'value': 1.0, 'value_text': '1.0', 'tolerance': {'abs': 1e-6}},
                {'id': 'N1', 'method': 'N', 'metric': 'y', 'value': 7.0, 'value_text': '7.0', 'tolerance': {'abs': 1e-6}},
                {'id': 'S1', 'method': 'S', 'metric': 'y', 'value': 7.0, 'value_text': '7.0', 'tolerance': {'abs': 1e-6}},
            ],
        }
        path = self.write_case(case)
        out = self.tmp / 'out-err'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        runs = {r['method_id']: r for r in report['method_runs']}
        self.assertEqual(runs['E']['status'], 'error')
        self.assertEqual(runs['E']['exit_code'], 3)
        self.assertEqual(runs['N']['status'], 'ok')
        self.assertIn('metric_not_numeric:y', runs['N']['metric_issues'])
        self.assertNotIn('y', runs['N']['metrics'])
        self.assertEqual(runs['S']['status'], 'timeout')
        claims = {c['claim_id']: (c['status'], c['cause']) for c in report['claims']}
        self.assertEqual(claims['E1'], ('missing_measurement', 'method_run_failed'))
        self.assertEqual(claims['S1'], ('missing_measurement', 'method_run_failed'))
        self.assertEqual(claims['N1'], ('missing_measurement', 'missing_implementation_output'))
        self.assertEqual(report['verdict']['label'], 'cannot_determine')

    def test_missing_script_is_reported_not_crashed(self):
        case = {
            'case_id': 'T-NOSCRIPT',
            'methods': [{'id': 'M', 'path': 'does_not_exist.py'}],
            'parameters': [],
            'claims': [{'id': 'K1', 'method': 'M', 'metric': 'y', 'value': 1.0, 'value_text': '1.0', 'tolerance': {'abs': 1e-6}}],
        }
        path = self.write_case(case)
        out = self.tmp / 'out-noscript'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['method_runs'][0]['status'], 'missing_script')
        self.assertEqual(report['claims'][0]['status'], 'missing_measurement')
        self.assertEqual(report['claims'][0]['cause'], 'method_run_failed')
        self.assertEqual(report['verdict']['label'], 'cannot_determine')

    def test_no_exec_static_mode_and_verify(self):
        case = self.base_case()
        path = self.write_case(case)
        out = self.tmp / 'out-noexec'
        cp = self.run_cli('run', path, out, '--no-exec')
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertFalse(report['executed'])
        self.assertEqual(report['method_runs'][0]['status'], 'blocked')
        self.assertEqual(report['claims'][0]['status'], 'missing_measurement')
        self.assertEqual(report['claims'][0]['cause'], 'execution_disabled')
        self.assertEqual(report['verdict']['label'], 'cannot_determine')
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_bom_crlf_and_unknown_fields_preserved(self):
        case = self.base_case()
        case.pop('case_id')
        case['id'] = 'LEGACY-9'
        case['output_contract'] = {'answer': 'list', 'tables': ['metrics']}
        case['custom_note'] = 'keep me'
        path = self.write_case(case, name='legacy.json', bom=True, crlf=True)
        cp = self.run_cli('inspect', path)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertIn('case_id: LEGACY-9', cp.stdout)
        out = self.tmp / 'out-legacy'
        cp2 = self.run_cli('run', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['case_id'], 'LEGACY-9')
        self.assertEqual(result['output_contract'], {'answer': 'list', 'tables': ['metrics']})
        self.assertEqual(result['custom_note'], 'keep me')
        self.assertEqual(result['verdict']['label'], 'reproduced')
        cp3 = self.run_cli('verify', path, out)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)

    def test_draft_result_augmented_without_losing_contract_fields(self):
        case = self.base_case()
        path = self.write_case(case)
        draft = copy.deepcopy(case)
        draft['answer'] = {'summary': 'draft from paper reading'}
        draft['tables'] = [{'metric': 'y', 'paper': 4.0}]
        draft_path = self.write_case(draft, name='draft.json')
        out = self.tmp / 'out-draft'
        cp = self.run_cli('run', path, out, '--result', draft_path)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['answer'], draft['answer'])
        self.assertEqual(result['tables'], draft['tables'])
        self.assertEqual(result['reproduction']['verdict']['label'], 'reproduced')
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_default_tolerance_policy_and_duplicate_claim_ids(self):
        case = self.base_case(
            tolerance_policy={'default': {'abs': 1e-9, 'rel': 0, 'mode': 'sum'}},
            claims=[
                {'id': 'D', 'method': 'M', 'metric': 'y', 'value': 4.0, 'value_text': '4.0', 'locator': 'Table 2'},
                {'id': 'D', 'method': 'M', 'metric': 'other', 'value': 7.0, 'value_text': '7.0', 'locator': 'Table 2'},
                {'id': 'BAD', 'method': 'M', 'metric': 'y', 'value': 'not-a-number', 'locator': 'Table 3'},
            ],
        )
        path = self.write_case(case)
        out = self.tmp / 'out-policy'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        claims = {c['claim_id']: c for c in report['claims']}
        self.assertIn('D', claims)
        self.assertIn('D#2', claims)
        self.assertEqual(claims['D']['status'], 'match')
        self.assertEqual(claims['D']['tolerance_source'], 'policy')
        self.assertEqual(claims['D#2']['status'], 'match')
        self.assertEqual(claims['BAD']['status'], 'invalid_claim')
        self.assertEqual(claims['BAD']['cause'], 'paper_value_not_numeric')
        self.assertEqual(report['verdict']['label'], 'partially_reproduced')


class DirectRuleTests(unittest.TestCase):
    def test_tolerance_modes_and_exact_boundaries(self):
        raw = {'id': 'T', 'method': 'M', 'metric': 'y', 'value': 1.0, 'value_text': '1.000000000000', 'tolerance': {'abs': 0.1}}
        claim = make_claim(raw)
        self.assertEqual(C.evaluate_claim(claim, lookup_fixed(1.1), None)['status'], 'match')
        self.assertEqual(C.evaluate_claim(claim, lookup_fixed(1.1000001), None)['status'], 'mismatch')
        raw_max = {'id': 'T2', 'method': 'M', 'metric': 'y', 'value': 100.0, 'value_text': '100.0', 'tolerance': {'abs': 1, 'rel': 0.05, 'mode': 'max'}}
        rec = C.evaluate_claim(make_claim(raw_max), lookup_fixed(104.9), None)
        self.assertEqual(rec['status'], 'match')
        self.assertAlmostEqual(rec['allowed'], 5.0)
        self.assertEqual(C.evaluate_claim(make_claim(raw_max), lookup_fixed(105.1), None)['status'], 'mismatch')
        raw_sum = dict(raw_max)
        raw_sum['tolerance'] = {'abs': 1, 'rel': 0.05, 'mode': 'sum'}
        rec = C.evaluate_claim(make_claim(raw_sum), lookup_fixed(105.5), None)
        self.assertEqual(rec['status'], 'match')
        self.assertAlmostEqual(rec['allowed'], 6.0)
        self.assertEqual(C.evaluate_claim(make_claim(raw_sum), lookup_fixed(106.1), None)['status'], 'mismatch')
        upper = {'id': 'U', 'method': 'M', 'metric': 'y', 'value': 1e-12, 'value_text': '1e-12', 'tolerance': {'abs': 0, 'rel': 0, 'direction': 'upper_bound'}}
        rec = C.evaluate_claim(make_claim(upper), lookup_fixed(1e-15), None)
        self.assertEqual(rec['status'], 'match')
        self.assertEqual(rec['direction'], 'upper_bound')
        self.assertEqual(C.evaluate_claim(make_claim(upper), lookup_fixed(2e-12), None)['status'], 'mismatch')
        lower = {'id': 'L', 'method': 'M', 'metric': 'y', 'value': 10.0, 'value_text': '10.00', 'tolerance': {'abs': 0.5, 'rel': 0, 'direction': 'lower_bound'}}
        self.assertEqual(C.evaluate_claim(make_claim(lower), lookup_fixed(9.6), None)['status'], 'match')
        self.assertEqual(C.evaluate_claim(make_claim(lower), lookup_fixed(9.4), None)['status'], 'mismatch')

    def test_rounding_indeterminate_and_floating_noise(self):
        raw = {'id': 'R', 'method': 'M', 'metric': 'y', 'value': 0.63212055883, 'value_text': '0.63212055883', 'tolerance': {'abs': 1e-12}}
        rec = C.evaluate_claim(make_claim(raw), lookup_fixed(0.6321205588285578), None)
        self.assertEqual(rec['status'], 'indeterminate_within_paper_rounding')
        self.assertEqual(rec['cause'], 'paper_rounding')
        self.assertAlmostEqual(rec['half_ulp'], 5e-12)
        noise = {'id': 'N', 'method': 'M', 'metric': 'y', 'value': 1.0, 'value_text': '1.0000000000000000', 'tolerance': {'abs': 0}}
        rec = C.evaluate_claim(make_claim(noise), lookup_fixed(1.0000000000000002), None)
        self.assertEqual(rec['status'], 'mismatch')
        self.assertEqual(rec['cause'], 'floating_point_noise')
        rec = C.evaluate_claim(make_claim(noise), lookup_fixed(float('nan')), None)
        self.assertEqual(rec['status'], 'invalid_measurement')
        self.assertEqual(rec['cause'], 'non_finite_metric')

    def test_missing_and_invalid_tolerance(self):
        raw = {'id': 'T', 'method': 'M', 'metric': 'y', 'value': 1.0, 'value_text': '1.0'}
        rec = C.evaluate_claim(make_claim(raw), lookup_fixed(1.0), None)
        self.assertEqual(rec['status'], 'tolerance_missing')
        self.assertEqual(rec['cause'], 'tolerance_not_preregistered')
        verdict = C.compute_verdict([rec], [], {'conflicts': [], 'missing_required': []}, [])
        self.assertEqual(verdict['label'], 'cannot_determine')
        bad = dict(raw)
        bad['tolerance'] = {'abs': -1}
        rec = C.evaluate_claim(make_claim(bad), lookup_fixed(1.0), None)
        self.assertEqual(rec['status'], 'tolerance_invalid')
        self.assertEqual(rec['cause'], 'invalid_tolerance')
        bad_dir = dict(raw)
        bad_dir['tolerance'] = {'abs': 1e-6, 'direction': 'sideways'}
        self.assertEqual(C.evaluate_claim(make_claim(bad_dir), lookup_fixed(1.0), None)['status'], 'tolerance_invalid')

    def test_environment_spec_comparison(self):
        self.assertEqual(C.compare_spec('3.11.9', '>=3.10,<3.12'), 'match')
        self.assertEqual(C.compare_spec('3.12.0', '>=3.10,<3.12'), 'mismatch')
        self.assertEqual(C.compare_spec('2.1.0', '==1.26.4'), 'mismatch')
        self.assertEqual(C.compare_spec('3.11.9', '==3.11.*'), 'match')
        self.assertEqual(C.compare_spec('1.26.9', '~=1.26.3'), 'match')
        self.assertEqual(C.compare_spec('1.27.0', '~=1.26.3'), 'mismatch')
        self.assertEqual(C.compare_spec(None, '2024'), 'unknown')
        self.assertEqual(C.compare_spec('2024', '2024'), 'match')
        self.assertEqual(C.compare_spec('3.11.9', '>=abc'), 'invalid_spec')
        findings, diags = C.evaluate_environment({
            'required': {'python': '>=3.10', 'packages.numpy': {'spec': '==1.26.4'}, 'seed': {'spec': '2024', 'severity': 'medium'}},
            'observed': {'python': '3.11.9', 'packages': {'numpy': '2.1.0'}, 'seed': None},
        })
        by_key = {f['key']: f for f in findings}
        self.assertEqual(by_key['python']['status'], 'match')
        self.assertEqual(by_key['packages.numpy']['status'], 'mismatch')
        self.assertEqual(by_key['packages.numpy']['severity'], 'high')
        self.assertEqual(by_key['seed']['status'], 'unknown')
        self.assertEqual(by_key['seed']['severity'], 'medium')

    def test_verdict_rules_with_conditions(self):
        match_rec = {'claim_id': 'K', 'required': True, 'status': 'match', 'attribution': {'cause': None, 'confidence': 'confirmed'}}
        clean = {'conflicts': [], 'missing_required': []}
        self.assertEqual(C.compute_verdict([match_rec], [], clean, [])['label'], 'reproduced')
        env = [{'key': 'packages.numpy', 'status': 'mismatch', 'severity': 'high', 'affects': []}]
        verdict = C.compute_verdict([match_rec], env, clean, [])
        self.assertEqual(verdict['label'], 'partially_reproduced')
        self.assertTrue(any('environment_mismatch' in c for c in verdict['conditions']))
        params = {'conflicts': [{'name': 'n', 'resolution': 'resolved'}], 'missing_required': []}
        verdict = C.compute_verdict([match_rec], [], params, [])
        self.assertEqual(verdict['label'], 'reproduced')
        self.assertTrue(any('resolved_parameter_conflicts:n' in c for c in verdict['conditions']))
        params = {'conflicts': [{'name': 'n', 'resolution': 'unresolved'}], 'missing_required': []}
        self.assertEqual(C.compute_verdict([match_rec], [], params, [])['label'], 'partially_reproduced')
        missing = [{'id': 'repo', 'status': 'missing', 'blocking': True}]
        self.assertEqual(C.compute_verdict([match_rec], [], clean, missing)['label'], 'partially_reproduced')
        mismatch_rec = {'claim_id': 'K', 'required': True, 'status': 'mismatch', 'attribution': {'cause': 'unexplained', 'confidence': 'open'}}
        self.assertEqual(C.compute_verdict([mismatch_rec], [], clean, [])['label'], 'not_reproduced')
        self.assertEqual(C.compute_verdict([], [], clean, [])['label'], 'cannot_determine')


if __name__ == '__main__':
    unittest.main()
