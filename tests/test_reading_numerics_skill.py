'''Regression tests for the reading-numerics skill (stdlib only, offline).'''
import copy
from contextlib import redirect_stdout
from fractions import Fraction
import io
import json
import os
from pathlib import Path
import platform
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
import np_converge as V
import np_params as P
import np_util as U
import numrepro as NR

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

INLINE_STEP = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    payload = json.load(fh)\n'
    'h = float(payload["params"].get("h", 0.5))\n'
    'metrics = {"y": 1.0 + h * h}\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
)

INLINE_FLAT = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    payload = json.load(fh)\n'
    'h = float(payload["params"].get("h", 0.5))\n'
    'metrics = {"y": 1.0}\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
)

INLINE_NONMONO = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    payload = json.load(fh)\n'
    'h = float(payload["params"].get("h", 0.5))\n'
    'metrics = {"y": 1.0 + (h * h if h >= 0.15 else 0.5 * h)}\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
)

INLINE_FRAGILE = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    payload = json.load(fh)\n'
    'h = float(payload["params"].get("h", 0.5))\n'
    'if h < 0.2:\n'
    '    raise ZeroDivisionError("singular matrix at h=%r" % h)\n'
    'metrics = {"y": 1.0 + h * h}\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
)

INLINE_CN_STEP = (
    'import json, sys\n'
    'with open(sys.argv[1], encoding="utf-8") as fh:\n'
    '    payload = json.load(fh)\n'
    'params = payload.get("params") or {}\n'
    'h = float(params.get("步长", 1.0))\n'
    'if h == 0:\n'
    '    raise ZeroDivisionError("singular matrix (zero step)")\n'
    'metrics = {"积分值": h * h}\n'
    'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
    '    json.dump({"status": "ok", "metrics": metrics}, fh, ensure_ascii=False)\n'
)

INTAKE_STEP = (
    'import json\n'
    'import sys\n'
    'def main(argv):\n'
    '    with open(argv[1], encoding="utf-8") as fh:\n'
    '        payload = json.load(fh)\n'
    '    params = payload.get("params") or {}\n'
    '    h = float(params.get("h", 0.5))\n'
    '    metrics = {"y": 1.0 + h * h}\n'
    '    with open(argv[2], "w", encoding="utf-8") as fh:\n'
    '        json.dump({"status": "ok", "metrics": metrics}, fh)\n'
    '    return 0\n'
    'if __name__ == "__main__":\n'
    '    raise SystemExit(main(sys.argv))\n'
)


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
        env = dict(os.environ)
        env['PYTHONUTF8'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'
        return subprocess.run(
            [sys.executable, '-B', str(SCRIPT)] + [str(a) for a in args],
            capture_output=True, text=True, encoding='utf-8', cwd=str(self.tmp), env=env,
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

    def test_demo_convergence_studies_and_csv(self):
        out = self.tmp / 'demo-conv'
        cp = self.run_cli('demo', out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertTrue((out / 'convergence.csv').is_file())
        report = json.loads((out / 'report.json').read_text('utf-8'))
        studies = {rec['study_id']: rec for rec in report['convergence']}
        self.assertEqual(len(studies), 4)
        self.assertEqual((studies['S1']['status'], studies['S1']['cause']), ('match', None))
        self.assertEqual((studies['S2']['status'], studies['S2']['cause']), ('match', None))
        self.assertEqual((studies['S3']['status'], studies['S3']['cause']), ('indeterminate_roundoff_limited', 'floating_point_noise'))
        self.assertEqual((studies['S4']['status'], studies['S4']['cause']), ('mismatch', 'order_outside_tolerance'))
        self.assertAlmostEqual(studies['S1']['observed_order'], 4.0, delta=0.01)
        self.assertAlmostEqual(studies['S2']['observed_order'], 6.0, delta=0.05)
        self.assertAlmostEqual(studies['S4']['observed_order'], 6.0587, delta=0.01)
        self.assertGreater(studies['S4']['order_gap'], 2.0)
        self.assertTrue(studies['S3']['levels'][-1]['roundoff_limited'])
        counts = report['summary']
        self.assertEqual((counts['convergence_total'], counts['convergence_match'], counts['convergence_mismatch'], counts['convergence_indeterminate'], counts['convergence_missing']), (4, 2, 1, 1, 0))
        self.assertIn('convergence_match:S1,S2', report['verdict']['conditions'])
        self.assertIn('convergence_mismatch:S4', report['verdict']['conditions'])
        self.assertEqual(report['verdict']['label'], 'partially_reproduced')
        self.assertEqual(report['confidence'], 'medium')
        conv_unc = [u for u in report['uncertainty'] if u['kind'] == 'convergence']
        self.assertEqual(sorted(u['ref'] for u in conv_unc), ['S3', 'S4'])
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['convergence'], report['convergence'])
        md = (out / 'report.md').read_text('utf-8')
        self.assertIn('## Convergence studies', md)
        self.assertIn('Order summary:', md)
        csv_lines = (out / 'convergence.csv').read_text('utf-8').strip().split('\n')
        self.assertEqual(len(csv_lines), 1 + 4 + 3 + 2 + 3)
        self.assertTrue(csv_lines[0].startswith('study_id,method,parameter,metric,level'))
        self.assertTrue(csv_lines[1].startswith('S1,A,n_panels,integral_exp,1,8,ok,'))
        cp2 = self.run_cli('verify', DEMO_CASE, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        checks = json.loads(cp2.stdout)['checks']
        self.assertIn('convergence_counts', checks)
        self.assertIn('convergence_table', checks)

    def test_demo_baseline_convergence_overclaim(self):
        cp = self.run_cli('baseline', DEMO_CASE)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        data = json.loads(cp.stdout)['convergence']
        self.assertEqual(data['naive']['status_correct'], 2)
        self.assertEqual(data['naive']['cause_correct'], 2)
        self.assertEqual(data['naive']['overclaim_studies'], ['S3', 'S4'])
        self.assertEqual(data['rigorous']['status_correct'], 4)
        self.assertEqual(data['rigorous']['cause_correct'], 4)
        self.assertEqual(data['rigorous']['overclaim_studies'], [])
        self.assertEqual(len(data['rows']), 4)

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
        case = self.base_case(parameters='oops')
        path = self.write_case(case)
        cp = self.run_cli('inspect', path)
        self.assertEqual(cp.returncode, 2)
        payload = json.loads(cp.stdout)
        self.assertEqual(payload['diagnostics'][0]['code'], 'parameters_invalid')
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
        self.assertEqual(cp.stdout.strip(), 'numrepro 1.1.0')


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




class ConvergenceStudyTests(NumReproTestBase):
    def study_case(self, studies, methods=None, params=None, claims=None, **overrides):
        case = {
            'case_id': 'CONV-1',
            'methods': methods or [{'id': 'M', 'code': INLINE_STEP, 'params': ['h'], 'timeout': 20}],
            'parameters': params if params is not None else [],
            'claims': claims if claims is not None else [],
            'studies': studies,
        }
        case.update(overrides)
        return case

    def test_step_study_statuses_and_csv(self):
        studies = [
            {'id': 'S_MATCH', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2, 0.1, 0.05], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.05, 'required': True, 'locator': '虚构 表1'},
            {'id': 'S_MISMATCH', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2, 0.1], 'reference': 1.0, 'claimed_order': 3, 'order_tolerance': 0.1, 'required': True, 'locator': '虚构 表1'},
            {'id': 'S_TOLMISS', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2], 'reference': 1.0, 'claimed_order': 2, 'locator': '虚构 表1'},
            {'id': 'S_BADTOL', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': -0.5, 'locator': '虚构 表1'},
            {'id': 'S_INVALID', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1, 'locator': '虚构 表1'},
            {'id': 'S_INFO', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2, 0.1], 'reference': 1.0, 'locator': '虚构 表1'},
        ]
        path = self.write_case(self.study_case(studies))
        out = self.tmp / 'out-conv'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        recs = {rec['study_id']: rec for rec in report['convergence']}
        self.assertEqual((recs['S_MATCH']['status'], recs['S_MATCH']['cause']), ('match', None))
        self.assertAlmostEqual(recs['S_MATCH']['observed_order'], 2.0, places=9)
        self.assertAlmostEqual(recs['S_MATCH']['fit_order'], 2.0, places=9)
        self.assertEqual((recs['S_MISMATCH']['status'], recs['S_MISMATCH']['cause']), ('mismatch', 'order_outside_tolerance'))
        self.assertAlmostEqual(recs['S_MISMATCH']['order_gap'], -1.0, places=9)
        self.assertEqual((recs['S_TOLMISS']['status'], recs['S_TOLMISS']['cause']), ('tolerance_missing', 'tolerance_not_preregistered'))
        self.assertEqual((recs['S_BADTOL']['status'], recs['S_BADTOL']['cause']), ('tolerance_invalid', 'invalid_tolerance'))
        self.assertEqual((recs['S_INVALID']['status'], recs['S_INVALID']['cause']), ('invalid_study', 'invalid_study_spec'))
        self.assertIn('need_two_distinct_positive_levels', recs['S_INVALID']['levels'][0]['detail'])
        self.assertEqual(recs['S_INFO']['status'], 'informational')
        counts = report['summary']
        self.assertEqual((counts['convergence_total'], counts['convergence_match'], counts['convergence_mismatch'], counts['convergence_indeterminate'], counts['convergence_missing']), (6, 1, 1, 0, 0))
        self.assertIn('convergence_match:S_MATCH', report['verdict']['conditions'])
        self.assertIn('convergence_mismatch:S_MISMATCH', report['verdict']['conditions'])
        conv_unc = sorted(u['ref'] for u in report['uncertainty'] if u['kind'] == 'convergence')
        self.assertEqual(conv_unc, ['S_BADTOL', 'S_INVALID', 'S_MISMATCH', 'S_TOLMISS'])
        csv_text = (out / 'convergence.csv').read_text('utf-8')
        csv_lines = csv_text.strip().split('\n')
        self.assertEqual(len(csv_lines), 1 + 4 + 3 + 2 + 2 + 1 + 3)
        self.assertIn('tolerance_missing', csv_text)
        self.assertIn('invalid_spec', csv_text)
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(len(result['convergence']), 6)
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        checks = json.loads(cp2.stdout)['checks']
        self.assertIn('convergence_counts', checks)
        self.assertIn('convergence_table', checks)

    def test_roundoff_limited_and_non_monotonic(self):
        methods = [
            {'id': 'FLAT', 'code': INLINE_FLAT, 'params': ['h'], 'timeout': 20},
            {'id': 'NONMONO', 'code': INLINE_NONMONO, 'params': ['h'], 'timeout': 20},
        ]
        studies = [
            {'id': 'S_NOISE', 'method': 'FLAT', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1, 'required': True},
            {'id': 'S_NONMONO', 'method': 'NONMONO', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2, 0.1], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1},
        ]
        path = self.write_case(self.study_case(studies, methods=methods))
        out = self.tmp / 'out-noise'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        recs = {rec['study_id']: rec for rec in report['convergence']}
        self.assertEqual((recs['S_NOISE']['status'], recs['S_NOISE']['cause']), ('indeterminate_roundoff_limited', 'floating_point_noise'))
        self.assertTrue(all(row['roundoff_limited'] for row in recs['S_NOISE']['levels']))
        self.assertIn('roundoff_limited_fine_level', recs['S_NOISE']['stability']['flags'])
        self.assertEqual(V.naive_study_result(recs['S_NOISE']), {'status': 'mismatch', 'cause': None})
        self.assertEqual((recs['S_NONMONO']['status'], recs['S_NONMONO']['cause']), ('mismatch', 'non_monotonic_error'))
        self.assertIn('non_monotonic_error', recs['S_NONMONO']['stability']['flags'])
        self.assertFalse(recs['S_NONMONO']['stability']['monotone'])
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_failed_absent_blocked_levels_and_truncation(self):
        methods = [
            {'id': 'FRAGILE', 'code': INLINE_FRAGILE, 'params': ['h'], 'timeout': 20},
            {'id': 'FLAT', 'code': INLINE_FLAT, 'params': ['h'], 'timeout': 20},
        ]
        studies = [
            {'id': 'S_FAIL', 'method': 'FRAGILE', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.1], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1},
            {'id': 'S_NOMETHOD', 'method': 'NOPE', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1},
            {'id': 'S_NOMETRIC', 'method': 'FLAT', 'parameter': 'h', 'metric': 'absent', 'values': [0.4, 0.2], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1},
            {'id': 'S_TRUNC', 'method': 'FLAT', 'parameter': 'h', 'metric': 'y', 'values': [1, 2, 3, 4, 5, 6, 7, 8], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.1},
        ]
        path = self.write_case(self.study_case(studies, methods=methods))
        out = self.tmp / 'out-fail'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        recs = {rec['study_id']: rec for rec in report['convergence']}
        self.assertEqual((recs['S_FAIL']['status'], recs['S_FAIL']['cause']), ('missing_measurement', 'method_run_failed'))
        self.assertEqual(recs['S_FAIL']['levels'][1]['run_status'], 'run_failed')
        failing_runs = [r for r in report['method_runs'] if r['run_tag'] and r['run_tag'].startswith('conv_s_fail')]
        self.assertEqual(len(failing_runs), 2)
        self.assertEqual(failing_runs[1]['status'], 'error')
        self.assertIn('ZeroDivisionError', failing_runs[1]['stderr_tail'])
        self.assertEqual((recs['S_NOMETHOD']['status'], recs['S_NOMETHOD']['cause']), ('missing_measurement', 'method_not_found'))
        self.assertEqual((recs['S_NOMETRIC']['status'], recs['S_NOMETRIC']['cause']), ('missing_measurement', 'missing_implementation_output'))
        self.assertEqual(len(recs['S_TRUNC']['levels']), 6)
        self.assertEqual(recs['S_TRUNC']['values_in_order'], [3, 4, 5, 6, 7, 8])
        self.assertTrue(any(d['code'] == 'convergence_levels_truncated' for d in report['diagnostics']))
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        out2 = self.tmp / 'out-noexec'
        cp3 = self.run_cli('run', path, out2, '--no-exec')
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        report2 = json.loads((out2 / 'report.json').read_text('utf-8'))
        recs2 = {rec['study_id']: rec for rec in report2['convergence']}
        self.assertEqual((recs2['S_FAIL']['status'], recs2['S_FAIL']['cause']), ('missing_measurement', 'execution_disabled'))
        self.assertEqual(recs2['S_TRUNC']['status'], 'missing_measurement')
        cp4 = self.run_cli('verify', path, out2)
        self.assertEqual(cp4.returncode, 0, cp4.stdout + cp4.stderr)



class IntakeWorkflowTests(NumReproTestBase):
    def test_intake_package_with_spaces_and_discovery(self):
        pkg = self.tmp / 'pkg dir'
        (pkg / 'methods').mkdir(parents=True)
        (pkg / 'methods' / 'step.py').write_text(INTAKE_STEP, encoding='utf-8')
        (pkg / 'paper.md').write_text('# Fictional paper\nComposite rule note.\n', encoding='utf-8')
        (pkg / 'data.csv').write_text('x,y\n1,2\n', encoding='utf-8')
        raw_case = {
            'id': 'INT-1',
            'reported_results': [
                {'id': 'K1', 'method': 'step', 'metric': 'y', 'value': 1.25, 'value_text': '1.25', 'tolerance': {'abs': 1e-9}, 'locator': 'synthetic Table 1'},
            ],
            'environment': {'required': {'python': {'spec': '>=3.10', 'severity': 'high'}}},
            'contract': {'required_fields': ['verdict', 'summary', 'convergence', 'sources', 'answer']},
        }
        (pkg / 'case.json').write_text(json.dumps(raw_case, ensure_ascii=False, indent=2), encoding='utf-8')
        out = self.tmp / 'intake out'
        cp = self.run_cli('intake', pkg, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        summary = json.loads(cp.stdout)
        self.assertEqual(summary['case_id'], 'INT-1')
        self.assertEqual(summary['methods'], 1)
        self.assertEqual(summary['discovered_candidate_scripts'], ['methods/step.py'])
        self.assertEqual(summary['claims'], 1)
        self.assertEqual(summary['materials_added'], 3)
        self.assertTrue(summary['output_contract_present'])
        self.assertEqual(summary['aliases_applied'], {'claims': 'reported_results', 'output_contract': 'contract'})
        self.assertEqual(summary['observed_env_filled'], ['python', 'implementation', 'platform', 'float_mode'])
        draft_path = out / 'case.draft.json'
        self.assertTrue(draft_path.is_file())
        draft = json.loads(draft_path.read_text('utf-8'))
        self.assertEqual(draft['case_id'], 'INT-1')
        self.assertEqual(draft['methods'][0]['id'], 'step')
        self.assertEqual(draft['methods'][0]['path'], '../pkg dir/methods/step.py')
        self.assertEqual(draft['methods'][0]['params'], ['h'])
        self.assertEqual(draft['claims'], raw_case['reported_results'])
        self.assertEqual(len(draft['materials']), 3)
        for item in draft['materials']:
            self.assertEqual(item['status'], 'provided')
            self.assertEqual(len(item['sha256']), 64)
            self.assertGreater(item['bytes'], 0)
        self.assertTrue(draft['environment']['observed']['python'])
        self.assertEqual(draft['_intake']['aliases_applied'], {'claims': 'reported_results', 'output_contract': 'contract'})
        self.assertEqual(draft['_intake']['source_case'], 'case.json')
        run_out = self.tmp / 'intake run'
        cp2 = self.run_cli('run', draft_path, run_out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        report = json.loads((run_out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['verdict']['label'], 'reproduced')
        self.assertEqual(report['claims'][0]['status'], 'match')
        self.assertEqual(report['contract']['mapped'], ['verdict', 'summary', 'convergence', 'sources'])
        self.assertEqual(report['contract']['unmapped'], ['answer'])
        result = json.loads((run_out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['summary'], report['summary'])
        self.assertEqual(result['convergence'], [])
        self.assertEqual(result['answer']['status'], 'not_produced')
        cp3 = self.run_cli('verify', draft_path, run_out)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        checks = json.loads(cp3.stdout)['checks']
        self.assertIn('output_contract_fields', checks)
        self.assertIn('convergence_counts', checks)

    def test_intake_errors_and_force_flag(self):
        cp = self.run_cli('intake', self.tmp / 'missing-dir', self.tmp / 'out-missing')
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(json.loads(cp.stdout)['diagnostics'][0]['code'], 'input_missing')
        list_file = self.tmp / 'list.json'
        list_file.write_text('[1, 2]', encoding='utf-8')
        cp = self.run_cli('intake', list_file, self.tmp / 'out-list')
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(json.loads(cp.stdout)['diagnostics'][0]['code'], 'case_not_object')
        empty_dir = self.tmp / 'empty-dir'
        empty_dir.mkdir()
        cp = self.run_cli('intake', empty_dir, self.tmp / 'out-empty')
        self.assertEqual(cp.returncode, 2)
        self.assertEqual(json.loads(cp.stdout)['diagnostics'][0]['code'], 'case_json_missing')
        pkg = self.tmp / 'pkg 2'
        pkg.mkdir()
        (pkg / 'case.json').write_text(json.dumps({'id': 'X2', 'reported_results': [], 'methods': []}), encoding='utf-8')
        out = self.tmp / 'out-intake'
        cp = self.run_cli('intake', pkg, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertEqual(json.loads(cp.stdout)['case_id'], 'X2')
        cp2 = self.run_cli('intake', pkg, out)
        self.assertEqual(cp2.returncode, 2)
        self.assertEqual(json.loads(cp2.stdout)['diagnostics'][0]['code'], 'intake_out_exists')
        cp3 = self.run_cli('intake', pkg, out, '--force')
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        file_out = self.tmp / 'plain-file.txt'
        file_out.write_text('x', encoding='utf-8')
        cp4 = self.run_cli('intake', pkg, file_out)
        self.assertEqual(cp4.returncode, 2)
        self.assertEqual(json.loads(cp4.stdout)['diagnostics'][0]['code'], 'intake_out_invalid')




class RobustnessTests(NumReproTestBase):
    def test_output_contract_fields_filled_from_report(self):
        case = self.base_case(output_contract={'required_fields': ['verdict', 'summary', 'method_runs', 'convergence', 'sources', 'uncertainty', 'answer']})
        path = self.write_case(case)
        cp = self.run_cli('inspect', path, '--json')
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertEqual(json.loads(cp.stdout)['output_contract_fields'], ['verdict', 'summary', 'method_runs', 'convergence', 'sources', 'uncertainty', 'answer'])
        out = self.tmp / 'out-contract'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(report['contract']['mapped'], ['verdict', 'summary', 'method_runs', 'convergence', 'sources', 'uncertainty'])
        self.assertEqual(report['contract']['unmapped'], ['answer'])
        self.assertEqual(result['summary'], report['summary'])
        self.assertEqual(result['verdict'], report['verdict'])
        self.assertEqual(result['method_runs'], report['method_runs'])
        self.assertEqual(result['convergence'], [])
        self.assertEqual(result['answer']['status'], 'not_produced')
        self.assertEqual(result['output_contract'], case['output_contract'])
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        self.assertIn('output_contract_fields', json.loads(cp2.stdout)['checks'])
        case2 = self.base_case(output_contract='verdict, summary, note_field')
        path2 = self.write_case(case2, name='case-string-contract.json')
        cp_in = self.run_cli('inspect', path2, '--json')
        self.assertEqual(cp_in.returncode, 0, cp_in.stdout + cp_in.stderr)
        self.assertEqual(json.loads(cp_in.stdout)['output_contract_fields'], ['verdict', 'summary', 'note_field'])

    def test_chinese_identifiers_spaces_and_singular_failure(self):
        pkg = self.tmp / '案例 目录'
        pkg.mkdir()
        (pkg / '方法 脚本.py').write_text(INLINE_CN_STEP, encoding='utf-8')
        good = {
            'case_id': '中文-1',
            'methods': [{'id': 'M', 'path': '方法 脚本.py', 'params': ['步长'], 'timeout': 20}],
            'parameters': [{'name': '步长', 'value': 0.5, 'source': 'paper_body', 'locator': '虚构 表1'}],
            'claims': [{'id': 'K1', 'method': 'M', 'metric': '积分值', 'value': 0.25, 'value_text': '0.25', 'tolerance': {'abs': 1e-12}, 'locator': '虚构 表2'}],
            'studies': [{'id': 'S_CN', 'method': 'M', 'parameter': '步长', 'metric': '积分值', 'values': [0.4, 0.2], 'reference': 0, 'claimed_order': 2, 'order_tolerance': 0.001, 'required': True, 'locator': '虚构 表2'}],
        }
        case_path = pkg / '用例 文件.json'
        case_path.write_text(json.dumps(good, ensure_ascii=False, indent=2), encoding='utf-8')
        out = self.tmp / '输出 目录' / 'run out'
        cp = self.run_cli('run', case_path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual((report['claims'][0]['status'], report['claims'][0]['cause']), ('match', None))
        study = report['convergence'][0]
        self.assertEqual((study['status'], study['cause']), ('match', None))
        self.assertAlmostEqual(study['observed_order'], 2.0, places=9)
        csv_text = (out / 'convergence.csv').read_text('utf-8')
        self.assertIn('步长', csv_text)
        self.assertIn('积分值', csv_text)
        md_text = (out / 'report.md').read_text('utf-8')
        self.assertIn('中文-1', md_text)
        cp2 = self.run_cli('verify', case_path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        bad = copy.deepcopy(good)
        bad['case_id'] = '中文-2'
        bad['parameters'] = [{'name': '步长', 'value': 0, 'source': 'paper_body', 'locator': '虚构 表1'}]
        bad.pop('studies')
        bad_path = pkg / '坏 用例.json'
        bad_path.write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding='utf-8')
        out2 = self.tmp / '输出 目录' / 'bad out'
        cp3 = self.run_cli('run', bad_path, out2)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        self.assertNotIn('Traceback', cp3.stderr)
        self.assertNotIn('Traceback', cp3.stdout)
        report2 = json.loads((out2 / 'report.json').read_text('utf-8'))
        run2 = report2['method_runs'][0]
        self.assertEqual(run2['status'], 'error')
        self.assertIn('ZeroDivisionError', run2['stderr_tail'])
        self.assertEqual((report2['claims'][0]['status'], report2['claims'][0]['cause']), ('missing_measurement', 'method_run_failed'))
        cp4 = self.run_cli('verify', bad_path, out2)
        self.assertEqual(cp4.returncode, 0, cp4.stdout + cp4.stderr)

    def test_empty_case_is_handled_gracefully(self):
        path = self.tmp / 'empty.json'
        path.write_text('{}', encoding='utf-8')
        cp = self.run_cli('inspect', path, '--json')
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        info = json.loads(cp.stdout)
        self.assertEqual(info['case_id'], 'unknown')
        self.assertEqual((info['methods'], info['claims'], info['parameter_entries'], info['convergence_studies']), (0, 0, 0, 0))
        self.assertEqual(info['output_contract_fields'], [])
        self.assertIn('case_id_missing', [d['code'] for d in info['diagnostics']])
        out = self.tmp / 'out-empty-case'
        cp2 = self.run_cli('run', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['verdict']['label'], 'cannot_determine')
        self.assertEqual(report['convergence'], [])
        self.assertEqual(report['summary']['claims_total'], 0)
        self.assertFalse((out / 'convergence.csv').exists())
        cp3 = self.run_cli('verify', path, out)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        payload = json.loads(cp3.stdout)
        self.assertTrue(payload['ok'], payload)
        self.assertNotIn('convergence_table', payload['checks'])
        self.assertIn('convergence_counts', payload['checks'])


class ConvergenceDirectRuleTests(unittest.TestCase):
    def test_decreasing_direction_fit_and_verdict_conditions(self):
        raw = {'id': 'DEC', 'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.4, 0.2, 0.1], 'reference': 1.0, 'claimed_order': 2, 'order_tolerance': 0.01}
        studies, diags = V.normalize_studies([raw], ['M'])
        self.assertEqual(diags, [])
        study = studies[0]
        self.assertEqual(study['refine'], 'decrease')
        levels = [
            {'parameter_value': 0.4, 'run_status': 'ok', 'metric_value': 1.16},
            {'parameter_value': 0.2, 'run_status': 'ok', 'metric_value': 1.04},
            {'parameter_value': 0.1, 'run_status': 'ok', 'metric_value': 1.01},
        ]
        rec = V.evaluate_study(study, levels)
        self.assertEqual((rec['status'], rec['cause']), ('match', None))
        self.assertAlmostEqual(rec['observed_order'], 2.0, places=9)
        self.assertAlmostEqual(rec['fit_order'], 2.0, places=9)
        self.assertEqual(rec['reference_source'], 'declared')
        mismatch = {'study_id': 'S9', 'required': True, 'status': 'mismatch'}
        verdict = {'label': 'reproduced', 'basis': [], 'conditions': []}
        verdict = V.apply_verdict_conditions(verdict, [mismatch])
        self.assertEqual(verdict['label'], 'partially_reproduced')
        self.assertIn('convergence_mismatch:S9', verdict['conditions'])
        self.assertEqual(V.downgrade_confidence('high', [mismatch]), 'medium')
        self.assertEqual(V.downgrade_confidence('medium', [mismatch]), 'medium')
        matched = {'study_id': 'S1', 'required': True, 'status': 'match'}
        verdict2 = {'label': 'reproduced', 'basis': [], 'conditions': []}
        verdict2 = V.apply_verdict_conditions(verdict2, [matched])
        self.assertEqual(verdict2['label'], 'reproduced')
        self.assertIn('convergence_match:S1', verdict2['conditions'])
        self.assertEqual(V.downgrade_confidence('high', [matched]), 'high')
        optional = {'study_id': 'S2', 'required': False, 'status': 'mismatch'}
        verdict3 = {'label': 'reproduced', 'basis': [], 'conditions': []}
        self.assertEqual(V.apply_verdict_conditions(verdict3, [optional])['label'], 'reproduced')
        self.assertEqual(V.downgrade_confidence('high', [optional]), 'high')


class InputAdaptationTests(NumReproTestBase):
    def test_mapping_inputs_scalar_tolerance_and_quote(self):
        case = {
            'case_id': 'MAP-1',
            'methods': [{'id': 'M', 'code': INLINE_SCALE, 'params': ['scale'], 'timeout': 20}],
            'parameters': {'scale': {'paper_body': 3, 'code_default': 2}},
            'claims': {'K1': {'method': 'M', 'metric': 'y', 'value': '6.0', 'value_text': '6.0',
                              'tolerance': 1e-9, 'locator': 'Table 1', 'quote': 'measured y = 6.0',
                              'pre_registered': True}},
        }
        path = self.write_case(case)
        out = self.tmp / 'out-map'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['verdict']['label'], 'reproduced')
        self.assertEqual(report['claims'][0]['status'], 'match')
        self.assertEqual(report['claims'][0]['quote'], 'measured y = 6.0')
        self.assertEqual(report['claims'][0]['tolerance_source'], 'claim')
        rec = report['parameters']['resolved_global'][0]
        self.assertEqual((rec['value'], rec['source'], len(rec['alternatives'])), (3, 'paper_body', 1))
        codes = [d['code'] for d in report['diagnostics']]
        self.assertIn('claims_coerced', codes)
        self.assertIn('parameters_coerced', codes)
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_tolerance_scalar_and_direction_aliases(self):
        tol, diags = C.parse_tolerance(1e-9)
        self.assertEqual(diags, [])
        self.assertEqual((tol['abs'], tol['direction'], tol['mode']), (1e-9, 'two_sided', 'sum'))
        tol2, diags2 = C.parse_tolerance({'atol': 1e-6, 'direction': 'upper', 'mode': 'either'})
        self.assertEqual(diags2, [])
        self.assertEqual((tol2['abs'], tol2['direction'], tol2['mode']), (1e-6, 'upper_bound', 'max'))
        bad, bad_diags = C.parse_tolerance(-1)
        self.assertIsNone(bad)
        self.assertEqual(bad_diags[0]['code'], 'tolerance_invalid')
        claims, _ = C.normalize_claims([{'id': 'U', 'method': 'M', 'metric': 'y', 'value': 1e-12, 'value_text': '1e-12',
                                         'abs': 0, 'direction': 'upper'}], ['M'])
        rec = C.evaluate_claim(claims[0], lookup_fixed(1e-15), None)
        self.assertEqual((rec['status'], rec['direction']), ('match', 'upper_bound'))

    def test_publish_into_existing_output_directory(self):
        out = self.tmp / 'pub-src'
        cp = self.run_cli('demo', out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        target = self.tmp / 'final-out'
        target.mkdir()
        (target / 'keep.txt').write_text('draft', encoding='utf-8')
        cp2 = self.run_cli('publish', out, target)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        self.assertEqual((target / 'keep.txt').read_text('utf-8'), 'draft')
        for name in ('result.json', 'report.json', 'report.md', 'convergence.csv'):
            self.assertTrue((target / name).is_file(), name)
        cp3 = self.run_cli('verify', DEMO_CASE, target)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        cp4 = self.run_cli('publish', self.tmp / 'no-such-run', self.tmp / 'dest2')
        self.assertEqual(cp4.returncode, 2)
        self.assertEqual(json.loads(cp4.stdout)['diagnostics'][0]['code'], 'publish_source_missing')
        case = self.base_case()
        path = self.write_case(case)
        run_out = self.tmp / 'pub-run'
        pub = self.tmp / 'pub-dest'
        cp5 = self.run_cli('run', path, run_out, '--publish', pub)
        self.assertEqual(cp5.returncode, 0, cp5.stdout + cp5.stderr)
        self.assertEqual(json.loads((pub / 'result.json').read_text('utf-8'))['verdict']['label'], 'reproduced')

    def test_directory_case_recovery_and_cli_flag_interface(self):
        pkg = self.tmp / 'pkg flags'
        (pkg / 'methods').mkdir(parents=True)
        source = (
            'import argparse, json\n'
            'def main():\n'
            '    ap = argparse.ArgumentParser()\n'
            '    ap.add_argument("--params", required=True)\n'
            '    ap.add_argument("--out", required=True)\n'
            '    args = ap.parse_args()\n'
            '    with open(args.params, encoding="utf-8") as fh:\n'
            '        payload = json.load(fh)\n'
            '    scale = float((payload.get("params") or {}).get("scale", 1.0))\n'
            '    with open(args.out, "w", encoding="utf-8") as fh:\n'
            '        json.dump({"status": "ok", "metrics": {"y": 3.0 * scale}}, fh)\n'
            'if __name__ == "__main__":\n'
            '    main()\n'
        )
        (pkg / 'methods' / 'argm.py').write_text(source, encoding='utf-8')
        raw = {'case_id': 'REC-1',
               'parameters': [{'name': 'scale', 'value': 2, 'source': 'paper_body', 'locator': 'p1'}],
               'claims': [{'id': 'K1', 'method': 'argm', 'metric': 'y', 'value': 6.0, 'value_text': '6.0',
                           'tolerance': {'abs': 1e-9}, 'locator': 'p2'}]}
        (pkg / 'case.json').write_text(json.dumps(raw), encoding='utf-8')
        out = self.tmp / 'out-rec'
        cp = self.run_cli('run', pkg, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['claims'][0]['status'], 'match')
        self.assertEqual(report['verdict']['label'], 'reproduced')
        self.assertIn('--params', report['method_runs'][0]['command'])
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertIn('_recovery', result)
        cp2 = self.run_cli('verify', pkg, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        intake_out = self.tmp / 'intake-rec'
        cp3 = self.run_cli('intake', pkg, intake_out)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)
        draft = json.loads((intake_out / 'case.draft.json').read_text('utf-8'))
        self.assertEqual(draft['methods'][0]['interface'], 'cli-flags')
        self.assertIn('--out', draft['methods'][0]['command'])
        self.assertEqual(draft['claims'][0]['method'], 'argm')

    def test_conflicting_input_fields_preserved(self):
        case = self.base_case(status='released', sources=[{'ref': 'paper'}], verdict='placeholder')
        path = self.write_case(case)
        out = self.tmp / 'out-preserve'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['status'], 'reproduced')
        self.assertEqual(result['run_status'], 'reproduced')
        self.assertEqual(result['input_preserved']['status'], 'released')
        self.assertEqual(result['input_preserved']['sources'], [{'ref': 'paper'}])
        self.assertEqual(result['input_preserved']['verdict'], 'placeholder')
        self.assertTrue(result['sources'])
        self.assertIn('confidence', result)
        self.assertIn('summary', result)
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        self.assertIn('input_fields_preserved', json.loads(cp2.stdout)['checks'])


    def test_declared_method_interface_and_flat_params(self):
        pkg = self.tmp / 'pkg-interface'
        (pkg / 'methods').mkdir(parents=True)
        source = (
            'import argparse, json\n'
            'def main():\n'
            '    ap = argparse.ArgumentParser()\n'
            '    ap.add_argument("--params", required=True)\n'
            '    ap.add_argument("--out", required=True)\n'
            '    args = ap.parse_args()\n'
            '    with open(args.params, encoding="utf-8") as fh:\n'
            '        payload = json.load(fh)\n'
            '    params = payload.get("params") or {}\n'
            '    scale = float(payload.get("scale", params.get("scale", 1.0)))\n'
            '    with open(args.out, "w", encoding="utf-8") as fh:\n'
            '        json.dump({"status": "ok", "metrics": {"y": 3.0 * scale}}, fh)\n'
            'if __name__ == "__main__":\n'
            '    main()\n'
        )
        (pkg / 'methods' / 'argm.py').write_text(source, encoding='utf-8')
        raw = {'case_id': 'IF-1',
               'methods': [{'id': 'argm', 'path': 'methods/argm.py', 'timeout': 20}],
               'parameters': [{'name': 'scale', 'value': 2, 'source': 'paper_body', 'locator': 'Table 1'}],
               'required_params': ['scale'],
               'claims': [{'id': 'K1', 'method': 'argm', 'metric': 'y', 'value': 6.0, 'value_text': '6.0',
                           'tolerance': {'abs': 1e-9}, 'locator': 'Table 2'}]}
        (pkg / 'case.json').write_text(json.dumps(raw), encoding='utf-8')
        out = self.tmp / 'out-if'
        cp = self.run_cli('run', pkg, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['claims'][0]['status'], 'match')
        run = report['method_runs'][0]
        self.assertIn('--params', run['command'])
        self.assertIn('--out', run['command'])
        self.assertEqual(run['params'], {'scale': 2})
        self.assertEqual(len(run['script_sha256']), 64)
        self.assertEqual(run['implicit_defaults'], {})
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(result['_recovery']['interfaces'][0]['interface'], 'cli-flags')
        cp2 = self.run_cli('verify', pkg, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_method_param_defaults_and_missing_declared_names(self):
        source = (
            'import json, sys\n'
            'with open(sys.argv[1], encoding="utf-8") as fh:\n'
            '    payload = json.load(fh)\n'
            'params = payload.get("params") or {}\n'
            'scale = float(params.get("scale", 1.0))\n'
            'extra = float(params.get("extra", 5))\n'
            'metrics = {"y": 2.0 * scale + 0.0 * extra}\n'
            'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
            '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
        )
        case = self.base_case(methods=[{'id': 'M', 'code': source, 'params': ['scale', 'extra'], 'timeout': 20}])
        path = self.write_case(case)
        out = self.tmp / 'out-defaults'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['claims'][0]['status'], 'match')
        self.assertIn('extra', report['parameters']['names'])
        extra = [rec for rec in report['parameters']['resolved_global'] if rec['name'] == 'extra'][0]
        self.assertEqual(extra['status'], 'missing_optional')
        run = report['method_runs'][0]
        self.assertEqual(run['implicit_defaults'], {'extra': 5})
        self.assertEqual(run['missing_params'], [])
        codes = [d['code'] for d in report['diagnostics']]
        self.assertIn('method_default_used', codes)
        self.assertTrue(any('Implicit script defaults' in item for item in report['limitations']))
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_runtime_probe_records_observed_source(self):
        lookup = lambda name: {'numpy': '1.26.4'}.get(name)
        env = {'required': {'python': '>=3.0', 'float_mode': 'ieee754-binary64',
                            'packages.numpy': '==1.26.4', 'packages.scipy': '>=1.0'},
               'observed': {'python': platform.python_version()}}
        probed, sources = C.with_runtime_probe(env, version_lookup=lookup)
        self.assertEqual(sources, {'float_mode': 'runtime_probe', 'packages.numpy': 'runtime_probe'})
        self.assertEqual(probed['observed']['float_mode'], 'ieee754-binary64')
        self.assertEqual(probed['observed']['packages'], {'numpy': '1.26.4'})
        self.assertNotIn('scipy', probed['observed']['packages'])
        self.assertNotIn('float_mode', env['observed'])
        findings, _ = C.evaluate_environment(probed, sources)
        by_key = {f['key']: f for f in findings}
        self.assertEqual(by_key['float_mode']['observed_source'], 'runtime_probe')
        self.assertEqual(by_key['python']['observed_source'], 'case')
        self.assertIsNone(by_key['packages.scipy']['observed_source'])
        case = self.base_case(environment={'required': {'python': '>=3.0', 'float_mode': 'ieee754-binary64', 'packages.absent_pkg_xyz': '==1.0'}})
        path = self.write_case(case)
        out = self.tmp / 'out-env'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        fmap = {f['key']: f for f in report['environment']['findings']}
        self.assertEqual(fmap['python']['status'], 'match')
        self.assertEqual(fmap['python']['observed_source'], 'runtime_probe')
        self.assertEqual(fmap['float_mode']['observed_source'], 'runtime_probe')
        self.assertEqual(fmap['packages.absent_pkg_xyz']['status'], 'unknown')
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_contract_list_objects_override_and_derived_fields(self):
        case = self.base_case(output_contract=[{'name': 'conclusion'}, {'field': 'claims'}, {'key': 'attribution'}, {'column': 'answer'}])
        path = self.write_case(case)
        cp_in = self.run_cli('inspect', path, '--json')
        self.assertEqual(cp_in.returncode, 0, cp_in.stdout + cp_in.stderr)
        self.assertEqual(json.loads(cp_in.stdout)['output_contract_fields'], ['conclusion', 'claims', 'attribution', 'answer'])
        out = self.tmp / 'out-contract2'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        result = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(report['contract']['mapped'], ['conclusion', 'claims', 'attribution'])
        self.assertEqual(result['conclusion'], 'reproduced')
        self.assertEqual(result['claims'], report['claims'])
        self.assertEqual(result['input_preserved']['claims'], case['claims'])
        self.assertEqual(result['attribution'], [])
        self.assertEqual(result['answer']['status'], 'not_produced')
        self.assertEqual(result['claim_results'], report['claims'])
        self.assertEqual(result['reproduce']['case_sha256'], report['case']['sha256'])
        self.assertEqual(result['reproduce']['candidates'][0]['method_id'], 'M')
        self.assertTrue(result['reproduce']['run_command'])
        self.assertIn('## Reproduce', (out / 'report.md').read_text('utf-8'))
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        checks = json.loads(cp2.stdout)['checks']
        self.assertIn('input_fields_preserved', checks)
        self.assertIn('output_contract_fields', checks)

    def test_run_force_non_empty_and_stale_csv_cleanup(self):
        path = self.write_case(self.base_case())
        out = self.tmp / 'out-force'
        out.mkdir()
        (out / 'keep.txt').write_text('keep me', encoding='utf-8')
        (out / 'convergence.csv').write_text('stale\n', encoding='utf-8')
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
        self.assertIn('outdir_not_empty', cp.stdout)
        cp = self.run_cli('run', path, out, '--force')
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        self.assertEqual((out / 'keep.txt').read_text('utf-8'), 'keep me')
        self.assertFalse((out / 'convergence.csv').exists())
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['verdict']['label'], 'reproduced')
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_intake_rewrites_declared_method_and_interface(self):
        pkg = self.tmp / 'pkg-decl'
        (pkg / 'methods').mkdir(parents=True)
        source = (
            'import argparse, json\n'
            'def main():\n'
            '    ap = argparse.ArgumentParser()\n'
            '    ap.add_argument("--params", required=True)\n'
            '    ap.add_argument("--out", required=True)\n'
            '    args = ap.parse_args()\n'
            '    with open(args.params, encoding="utf-8") as fh:\n'
            '        payload = json.load(fh)\n'
            '    params = payload.get("params") or {}\n'
            '    scale = float(params.get("scale", 1.0))\n'
            '    with open(args.out, "w", encoding="utf-8") as fh:\n'
            '        json.dump({"status": "ok", "metrics": {"y": 3.0 * scale}}, fh)\n'
            'if __name__ == "__main__":\n'
            '    main()\n'
        )
        (pkg / 'methods' / 'decl.py').write_text(source, encoding='utf-8')
        raw = {'case_id': 'DECL-1',
               'methods': [{'id': 'decl', 'path': 'methods/decl.py'}],
               'parameters': [{'name': 'scale', 'value': 2, 'source': 'paper_body', 'locator': 'p1'}],
               'claims': [{'id': 'K1', 'method': 'decl', 'metric': 'y', 'value': 6.0, 'value_text': '6.0',
                           'tolerance': {'abs': 1e-9}, 'locator': 'p2'}]}
        (pkg / 'case.json').write_text(json.dumps(raw), encoding='utf-8')
        draft_dir = self.tmp / 'decl-draft'
        cp = self.run_cli('intake', pkg, draft_dir)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        draft_path = draft_dir / 'case.draft.json'
        draft = json.loads(draft_path.read_text('utf-8'))
        method = draft['methods'][0]
        self.assertEqual(method['interface'], 'cli-flags')
        self.assertEqual(method['params'], ['scale'])
        self.assertEqual(method['package_path'], 'methods/decl.py')
        self.assertEqual((draft_dir / method['path']).resolve(), (pkg / 'methods' / 'decl.py').resolve())
        self.assertTrue(any('inferred cli-flags interface' in note for note in draft['_intake']['notes']))
        out = self.tmp / 'decl-out'
        cp2 = self.run_cli('run', draft_path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['claims'][0]['status'], 'match')
        cp3 = self.run_cli('verify', draft_path, out)
        self.assertEqual(cp3.returncode, 0, cp3.stdout + cp3.stderr)


class FinalRobustnessTests(NumReproTestBase):
    def test_finite_float_guards_overflow_and_underflow(self):
        self.assertIsNone(U.finite_float(Fraction(10 ** 400)))
        self.assertIsNone(U.finite_float(Fraction(1, 10 ** 400)))
        self.assertIsNone(U.as_float(10 ** 400))
        self.assertIsNone(U.as_float('1e400'))
        self.assertIsNone(U.as_float(float('nan')))
        self.assertIsNone(U.finite_float(True))
        self.assertEqual(U.as_float('4.0'), 4.0)
        self.assertEqual(U.as_float(Fraction(3, 2)), 1.5)
        self.assertEqual(U.finite_float(Fraction(0)), 0.0)

    def test_out_of_range_claim_value_is_invalid_without_crashing(self):
        claim = {'id': 'K1', 'method': 'M', 'metric': 'y', 'value': '1e400', 'value_text': '1e400',
                 'tolerance': {'abs': 1e-6}, 'locator': 'Table 2'}
        path = self.write_case(self.base_case(claims=[claim]))
        out = self.tmp / 'out-big-claim'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        rec = report['claims'][0]
        self.assertEqual((rec['status'], rec['cause']), ('invalid_claim', 'paper_value_out_of_range'))
        self.assertIsNone(rec['paper_value'])
        self.assertEqual(rec['paper_value_text'], '1e400')
        self.assertEqual(rec['attribution']['confidence'], 'open')
        self.assertEqual(report['verdict']['label'], 'cannot_determine')
        self.assertEqual(report['confidence'], 'low')
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_out_of_range_tolerance_is_invalid_without_crashing(self):
        for label, tol in (('abs', {'abs': '1e400'}), ('rel', {'rel': '1e400'}), ('scalar', '1e400')):
            claim = {'id': 'K1', 'method': 'M', 'metric': 'y', 'value': 4.0, 'value_text': '4.0',
                     'tolerance': tol, 'locator': 'Table 2'}
            path = self.write_case(self.base_case(claims=[claim]), name='case-tol-%s.json' % label)
            out = self.tmp / ('out-tol-' + label)
            cp = self.run_cli('run', path, out)
            self.assertEqual(cp.returncode, 0, label + ': ' + cp.stdout + cp.stderr)
            report = json.loads((out / 'report.json').read_text('utf-8'))
            rec = report['claims'][0]
            self.assertEqual((rec['status'], rec['cause']), ('tolerance_invalid', 'invalid_tolerance'), label)
            self.assertEqual(rec['measured'], 4.0)
            self.assertIsNone(rec['allowed'])
            self.assertEqual(report['verdict']['label'], 'cannot_determine')
            cp2 = self.run_cli('verify', path, out)
            self.assertEqual(cp2.returncode, 0, label + ': ' + cp2.stdout + cp2.stderr)

    def test_numeric_string_metric_is_accepted(self):
        source = (
            'import json, sys\n'
            'with open(sys.argv[1], encoding="utf-8") as fh:\n'
            '    json.load(fh)\n'
            'metrics = {"y": "4.0"}\n'
            'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
            '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
        )
        path = self.write_case(self.base_case(methods=[{'id': 'M', 'code': source, 'params': ['scale'], 'timeout': 20}]))
        out = self.tmp / 'out-strmetric'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual((report['claims'][0]['status'], report['claims'][0]['measured']), ('match', 4.0))
        run = report['method_runs'][0]
        self.assertEqual(run['metrics'], {'y': 4.0})
        self.assertEqual(run['metric_issues'], [])
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_huge_integer_metric_is_rejected_not_crashing(self):
        source = (
            'import json, sys\n'
            'with open(sys.argv[1], encoding="utf-8") as fh:\n'
            '    json.load(fh)\n'
            'metrics = {"y": 10 ** 400, "other": 7.0}\n'
            'with open(sys.argv[2], "w", encoding="utf-8") as fh:\n'
            '    json.dump({"status": "ok", "metrics": metrics}, fh)\n'
        )
        path = self.write_case(self.base_case(methods=[{'id': 'M', 'code': source, 'params': ['scale'], 'timeout': 20}]))
        out = self.tmp / 'out-bigmetric'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        rec = report['claims'][0]
        self.assertEqual((rec['status'], rec['cause']), ('missing_measurement', 'missing_implementation_output'))
        run = report['method_runs'][0]
        self.assertIn('metric_not_numeric:y', run['metric_issues'])
        self.assertEqual(run['metrics'], {'other': 7.0})


    def test_method_params_mapping_declares_names(self):
        case = self.base_case(methods=[{'id': 'M', 'code': INLINE_SCALE, 'params': {'scale': {'note': 'declared via mapping'}}, 'timeout': 20}])
        path = self.write_case(case)
        cp_in = self.run_cli('inspect', path, '--json')
        self.assertEqual(cp_in.returncode, 0, cp_in.stdout + cp_in.stderr)
        self.assertEqual(json.loads(cp_in.stdout)['method_list'][0]['params'], ['scale'])
        out = self.tmp / 'out-pdict'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(report['claims'][0]['status'], 'match')
        self.assertEqual(report['method_runs'][0]['params'], {'scale': 2})
        cp2 = self.run_cli('verify', path, out)
        self.assertEqual(cp2.returncode, 0, cp2.stdout + cp2.stderr)

    def test_convergence_out_of_range_values_do_not_crash(self):
        studies, _ = V.normalize_studies([{'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': ['1e-400', '2e-400'], 'claimed_order': 2, 'order_tolerance': 0.5}], ['M'])
        self.assertEqual(studies[0]['spec_problems'], ['level_value_out_of_range', 'need_two_distinct_positive_levels'])
        studies, _ = V.normalize_studies([{'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.5, 0.25], 'reference': '1e400', 'claimed_order': '1e400', 'order_tolerance': '1e400'}], ['M'])
        self.assertEqual(studies[0]['spec_problems'], ['claimed_order_out_of_range', 'reference_out_of_range'])
        self.assertTrue(studies[0]['order_tolerance_invalid'])
        self.assertIsNone(studies[0]['order_tolerance'])
        self.assertIsNone(studies[0]['claimed_order'])
        self.assertIsNone(studies[0]['reference'])
        rec = V.evaluate_study(studies[0], [{'parameter_value': 0.5, 'run_status': 'ok', 'metric_value': 1.25}, {'parameter_value': 0.25, 'run_status': 'ok', 'metric_value': 1.0625}])
        self.assertEqual((rec['status'], rec['cause']), ('invalid_study', 'invalid_study_spec'))
        case = self.base_case(methods=[{'id': 'M', 'code': INLINE_STEP, 'params': [], 'timeout': 20}], claims=[], required_params=[],
                              convergence=[{'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.5, 0.25], 'claimed_order': '1e400', 'order_tolerance': 0.5},
                                           {'method': 'M', 'parameter': 'h', 'metric': 'y', 'values': [0.5, 0.25], 'claimed_order': 2, 'order_tolerance': '1e400'}])
        path = self.write_case(case, name='case-big-conv.json')
        out = self.tmp / 'out-big-conv'
        cp = self.run_cli('run', path, out)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        report = json.loads((out / 'report.json').read_text('utf-8'))
        statuses = {rec['study_id']: (rec['status'], rec['cause']) for rec in report['convergence']}
        self.assertEqual(statuses['study_1'], ('invalid_study', 'invalid_study_spec'))
        self.assertEqual(statuses['study_2'], ('tolerance_invalid', 'invalid_tolerance'))

    def test_internal_error_writes_degraded_result(self):
        case = self.base_case()
        path = self.write_case(case)
        out = self.tmp / 'out-boom'
        original = NR.execute_pipeline

        def boom(*args, **kwargs):
            raise RuntimeError('simulated internal failure')

        NR.execute_pipeline = boom
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc = NR.main(['run', str(path), str(out)])
        finally:
            NR.execute_pipeline = original
        self.assertEqual(rc, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload['error'], 'internal error')
        self.assertIn('fallback', payload)
        result = json.loads((out / 'result.json').read_text('utf-8'))
        report = json.loads((out / 'report.json').read_text('utf-8'))
        self.assertEqual(result['case_id'], 'T-1')
        self.assertEqual(result['status'], 'cannot_determine')
        self.assertEqual(result['run_status'], 'cannot_determine')
        self.assertEqual(result['verdict']['label'], 'cannot_determine')
        self.assertEqual(result['error'], {'stage': 'pipeline', 'type': 'RuntimeError', 'message': 'RuntimeError: simulated internal failure'})
        self.assertEqual(result['claims'], case['claims'])
        self.assertEqual(result['claim_results'], [])
        self.assertEqual(result['attributions'], [])
        self.assertEqual(result['reproduction'], report)
        self.assertEqual(report['verdict']['label'], 'cannot_determine')
        self.assertEqual(report['confidence'], 'low')
        self.assertEqual(report['claims'], [])
        self.assertEqual(report['method_runs'], [])
        self.assertEqual([d['code'] for d in report['diagnostics']], ['internal_error'])
        self.assertEqual(report['error']['type'], 'RuntimeError')
        self.assertEqual(report['summary']['match'], 0)
        self.assertEqual(report['summary']['convergence_total'], 0)
        self.assertEqual(report['uncertainty'][0]['cause'], 'internal_error')
        self.assertIn('cannot_determine', (out / 'report.md').read_text('utf-8'))
        verify = self.run_cli('verify', path, out)
        self.assertEqual(verify.returncode, 3, verify.stdout + verify.stderr)
        vdata = json.loads(verify.stdout)
        self.assertFalse(vdata['ok'])
        self.assertTrue(any('different report' in m for m in vdata['failure_messages']))


if __name__ == '__main__':
    unittest.main()
