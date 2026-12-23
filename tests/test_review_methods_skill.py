import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'review-methods'
SCRIPT = SKILL / 'scripts' / 'msaudit.py'
ASSETS = SKILL / 'assets'
FACETS = {'design', 'variables', 'statistics', 'sample_size', 'reporting',
          'fact_check', 'citation_support', 'argumentation', 'norms'}


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, '-B', str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, encoding='utf8', cwd=cwd)


def write_case(tmp, manuscript=None, name='case.json', **extra):
    obj = {'case_id': 'unit-001', 'title': 'unit test synthetic case'}
    if manuscript is not None:
        obj['manuscript'] = manuscript
    obj.update(extra)
    p = Path(tmp) / name
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf8')
    return p


def run_case(tmp, manuscript, **extra):
    case = write_case(tmp, manuscript, **extra)
    out = Path(tmp) / 'out'
    r = cli('run', case, out)
    if r.returncode != 0:
        raise AssertionError(r.stdout + r.stderr)
    res = json.loads((out / 'result.json').read_text('utf8'))
    return res, case, out


def rules_of(res):
    return {f['rule'] for f in res['findings']}


class DistributionAndCliTests(unittest.TestCase):
    def test_msstats_selfcheck(self):
        r = subprocess.run([sys.executable, '-B', str(SKILL / 'scripts' / 'msstats.py')],
                           capture_output=True, text=True, encoding='utf8')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('msstats selfcheck ok', r.stdout)

    def test_selftest_command(self):
        with tempfile.TemporaryDirectory() as td:
            r = cli('selftest', cwd=td)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            self.assertIn('selftest ok', r.stdout)

    def test_demo_matches_annotations_and_verifies(self):
        with tempfile.TemporaryDirectory() as td:
            r = cli('demo', td)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-1500:])
            rep = json.loads((Path(td) / 'compare.json').read_text('utf8'))
            rows = {x['case']: x for x in rep['rows']}
            demo, clean = rows['demo-case'], rows['clean-case']
            self.assertEqual(demo['status'], 'issues_found')
            self.assertEqual(set(demo['planted_rules']), set(demo['planted_matched_by_audit']))
            self.assertEqual(demo['extra_audit_rules'], [])
            self.assertEqual(demo['audit_located'], demo['audit_findings'])
            self.assertEqual(demo['numeric_matched_by_naive'], [])
            self.assertLessEqual(len(demo['planted_matched_by_naive']), 5)
            self.assertEqual(clean['status'], 'pass')
            self.assertEqual(clean['audit_findings'], 0)
            for stem in ('demo-case', 'clean-case'):
                res = json.loads((Path(td) / (stem + '.result.json')).read_text('utf8'))
                self.assertEqual({c['facet'] for c in res['checklist']}, FACETS)

    def test_inspect_lists_facts(self):
        r = cli('inspect', ASSETS / 'demo-case.json')
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data['case_id'], 'synthetic-demo-001')
        self.assertGreaterEqual(data['counts']['pvals'], 7)
        self.assertGreaterEqual(data['counts']['tests'], 4)
        self.assertGreaterEqual(data['counts']['cis'], 3)
        self.assertTrue(data['findings_preview'])

    def test_clean_case_has_no_findings(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'out'
            r = cli('run', ASSETS / 'clean-case.json', out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertEqual(res['status'], 'pass')
            self.assertEqual(res['findings'], [])
            v = cli('verify', out / 'result.json', ASSETS / 'clean-case.json')
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)


class RuleTests(unittest.TestCase):
    def test_stat_p_flip_is_critical(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nThe t-test gave t(20) = 2.50, p = 0.20.\n')
            fs = [f for f in res['findings'] if f['rule'] == 'F03']
            self.assertTrue(fs)
            self.assertEqual(fs[0]['severity'], 'critical')
            self.assertIn('recomputed p', fs[0]['evidence'])

    def test_inequality_bound_contradicted(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nA comparison gave t(20) = 1.10, p < 0.001.\n')
            self.assertIn('F04', rules_of(res))

    def test_ci_symmetry_and_ci_p_clash(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nThe mean difference was 2.4 (95% CI 0.5 to 3.1). '
                                     'Another contrast showed difference 0.3 (95% CI -0.2 to 0.8), p = 0.02.\n')
            rs = {f['rule']: f for f in res['findings']}
            self.assertIn('F06', rs)
            self.assertIn('F07', rs)
            self.assertEqual(rs['F07']['severity'], 'critical')

    def test_percentage_and_flow_arithmetic(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nResponse occurred in 40 of 120 (40.0%).\n\n'
                                     'Of the 132 randomized, 118 completed the study and 9 were excluded.\n')
            rs = rules_of(res)
            self.assertIn('F08', rs)
            self.assertIn('F09', rs)

    def test_meansd_recompute(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nScores were 12.4 ± 3.1 (n = 40) vs 10.1 ± 2.8 (n = 40); '
                                     'the t-test gave t(78) = 2.31, p = 0.024.\n')
            self.assertIn('F10', rules_of(res))

    def test_design_and_missing_reporting(self):
        text = ('## Methods\nWe used a paired design with 30 pairs. Analyses used an independent t-test. '
                'Participants were randomized to an intervention and followed for 4 weeks. '
                'The outcome improved (p = 0.04).\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            for rule in ('F12', 'F14', 'F15', 'F17', 'F18', 'F21', 'F27'):
                self.assertIn(rule, rs)
            kinds = {f['rule']: f['kind'] for f in res['findings']}
            self.assertEqual(kinds['F12'], 'fact_error')
            self.assertEqual(kinds['F14'], 'insufficient_evidence')

    def test_interpretation_rules(self):
        text = ('## Results\nThere was no significant difference between groups, which proves that the '
                'treatments are equivalent. We observed a trend toward significance (p = 0.08). '
                'Overall differences were summarized as p = 0.000.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertIn('F19', rs)
            self.assertIn('F30', rs)
            self.assertIn('F01', rs)

    def test_observational_causal_wording(self):
        text = ('## Abstract\nThis observational cohort study examined whether the exposure causes '
                'higher scores. The outcome was measured once.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            f = [x for x in res['findings'] if x['rule'] == 'F16']
            self.assertTrue(f)
            self.assertEqual(f[0]['kind'], 'insufficient_evidence')

    def test_citation_and_units_and_dichotomize(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Methods\nWe dichotomized age at the median. Weight was 70 kg '
                                     'and also 154 lb. Glucose was 5.6 mmol/L and 100 mg/dL.\n\n'
                                     '## References\n[1] Doe J. Fictional title. J Test. 2021;1:1-2.\n')
            rs = rules_of(res)
            self.assertIn('F22', rs)
            self.assertIn('F26', rs)
            self.assertIn('F28', rs)

    def test_chinese_manuscript(self):
        text = '## 方法\n研究对象共 120 例。\n\n## 结果\n两组无显著差异，说明两组没有差异。有效率为 30 of 60 (60.0%)。\n'
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertIn('F19', rs)
            self.assertIn('F08', rs)
            self.assertEqual(res['status'], 'issues_found')


class ContractAndVerifyTests(unittest.TestCase):
    def test_contract_aliases_and_unknown_fields(self):
        contract = {'case_id': 'string', 'review_summary': 'string', 'issues': 'list',
                    'status': 'string', 'custom_note': 'string'}
        with tempfile.TemporaryDirectory() as td:
            res, case, out = run_case(td, '## Results\nThe test gave t(20) = 2.50, p = 0.20.\n',
                                      output_contract=contract)
            self.assertEqual(res['review_summary'], res['summary'])
            self.assertEqual(res['issues'], res['findings'])
            self.assertIn('custom_note', res)
            self.assertIsNone(res['custom_note'])
            mapped = {x['field']: x['mapped_to'] for x in res['contract_fields']}
            self.assertEqual(mapped['custom_note'], 'null_placeholder')
            self.assertEqual(mapped['review_summary'], 'summary')
            self.assertTrue(any(u['kind'] == 'contract_field' for u in res['uncertainties']))
            r = cli('verify', out / 'result.json', case)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_text_override_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            case = write_case(td, None, files=['manuscript.txt'])
            txt = Path(td) / 'manuscript.txt'
            txt.write_text('## Results\nThe test gave t(20) = 2.50, p = 0.20.\n', encoding='utf8')
            out = Path(td) / 'out'
            r = cli('run', case, out, '--text', txt)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertIn('F03', rules_of(res))
            self.assertEqual(res['status'], 'issues_found')
            v = cli('verify', out / 'result.json', case, '--text', txt)
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)

    def test_empty_case_is_partial_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            res, case, out = run_case(td, None)
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(res['findings'], [])
            self.assertTrue(any(u['kind'] == 'no_text' for u in res['uncertainties']))
            v = cli('verify', out / 'result.json', case)
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)

    def test_missing_attachment_is_partial(self):
        with tempfile.TemporaryDirectory() as td:
            res, case, out = run_case(td, None, files=['missing-supplement.pdf'])
            self.assertEqual(res['status'], 'partial')
            self.assertTrue(any(u['kind'] == 'material_gap' for u in res['uncertainties']))
            v = cli('verify', out / 'result.json', case)
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)

    def test_bad_json_reports_clean_error(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / 'bad.json'
            bad.write_text('{not json', encoding='utf8')
            r = cli('run', bad, Path(td) / 'out')
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('cannot parse case JSON', r.stderr + r.stdout)
            self.assertNotIn('Traceback', r.stderr)

    def test_verify_catches_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            res, case, out = run_case(td, '## Results\nThe t-test gave t(20) = 2.50, p = 0.20.\n')
            self.assertTrue(res['findings'])
            res['findings'][0]['location']['quote'] = 'this sentence is not in the manuscript'
            res['findings'][0]['kind'] = 'made_up_kind'
            tampered = Path(td) / 'tampered.json'
            tampered.write_text(json.dumps(res, ensure_ascii=False), encoding='utf8')
            r = cli('verify', tampered, case)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('not found verbatim', r.stdout)
            self.assertIn('invalid kind', r.stdout)

    def test_deterministic_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            c1, c2 = Path(td) / 'a', Path(td) / 'b'
            self.assertEqual(cli('demo', c1).returncode, 0)
            self.assertEqual(cli('demo', c2).returncode, 0)
            for name in ('demo-case.result.json', 'clean-case.result.json', 'compare.json'):
                self.assertEqual((c1 / name).read_bytes(), (c2 / name).read_bytes(), name)


if __name__ == '__main__':
    unittest.main()
