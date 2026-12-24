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


class PrecisionAndRecallTests(unittest.TestCase):
    def test_between_group_change_and_one_sided_and_truncated(self):
        text = ('## Methods\nThis single-arm pre-post study had 60 participants and written informed consent. '
                'The primary outcome was the score. Changes from baseline were compared between groups with independent t-tests.\n'
                '## Results\nResponse occurred in 1 of 7 (14.2%). The one-sided test gave t(298) = 1.90, p = 0.029.\n'
                'The one-sided test for the score gave t(298) = 0.50, p = 0.020.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertNotIn('F12', rs)
            self.assertNotIn('F08', rs)
            f03 = [f for f in res['findings'] if f['rule'] == 'F03']
            self.assertEqual(len(f03), 1)
            self.assertIn('t(298) = 0.50', f03[0]['evidence'])

    def test_proportion_ci_and_nearest_ci_pairing(self):
        text = ('## Results\nResponse occurred in 5 of 30 (16.7%, 95% CI 5.6 to 34.7), p = 0.30. '
                'Mean systolic blood pressure was 145.2 mm Hg (95% CI 142.1 to 148.3), p = 0.30. '
                'The mean difference was 2.0 (95% CI 0.5 to 3.5), p = 0.30, and the risk difference was '
                '5.0% (95% CI -1.0 to 11.0), p = 0.10.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            f07 = [f for f in res['findings'] if f['rule'] == 'F07']
            self.assertEqual(len(f07), 1)
            self.assertIn('0.5 to 3.5', f07[0]['evidence'])
            self.assertNotIn('F06', rules_of(res))

    def test_baseline_comparability_and_causal_method_wording(self):
        text = ('## Abstract\nWe examined a prospective cohort of 300 adults with ethics approval and informed consent. '
                'The primary outcome was the score.\n'
                '## Results\nBaseline characteristics were not significantly different between groups, confirming that '
                'randomization was successful and the groups were comparable. Twelve participants had missing exposure data, '
                'which led to a final analytic sample of 288 participants.\n'
                '## Discussion\nWe estimated the causal effect of the exposure on the score using target trial emulation '
                'with inverse probability weighting.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertNotIn('F16', rs)
            self.assertNotIn('F19', rs)
            bad = ('## Results\nThere was no significant difference between groups, which proves that the two treatments '
                   'are equivalent. The difference was not significantly different between groups, which proves that the '
                   'treatments are equivalent.\n')
            res2, _, _ = run_case(td, bad)
            self.assertIn('F19', rules_of(res2))
            good = '## Discussion\nThere was no significant difference, which does not prove equivalence.\n'
            res3, _, _ = run_case(td, good)
            self.assertNotIn('F19', rules_of(res3))

    def test_abstract_per_arm_numbers_and_narrative_citations(self):
        text = ('## Abstract\nWe randomly assigned 120 participants to the intervention group and 120 participants to the '
                'control group.\n'
                '## Methods\nA total of 240 participants were randomized to the intervention or control group. The primary '
                'outcome was the score. The ethics committee approved the study.\n'
                '## Results\nThe score improved (p = 0.03).\n'
                '## Discussion\nSmith et al. (2020) reported similar findings.\n'
                '## References\n[1] Smith J. Fictional study. J Test. 2020;1:1-9.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertNotIn('F11', rs)
            self.assertNotIn('F28', rs)
            mismatch = text.replace('120 participants to the intervention group and 120 participants to the control group',
                                    '150 participants to the two study groups')
            res2, _, _ = run_case(td, mismatch)
            self.assertIn('F11', rules_of(res2))

    def test_meansd_only_checked_against_following_t(self):
        before = ('## Results\nDepression differed between groups (t(78) = 4.90, p < 0.001). '
                  'Anxiety scores were 12.4 ± 3.1 (n = 40) vs 10.1 ± 2.8 (n = 40).\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, before)
            self.assertNotIn('F10', rules_of(res))
            after = ('## Results\nAnxiety scores were 12.4 ± 3.1 (n = 40) vs 10.1 ± 2.8 (n = 40); '
                     'the t-test gave t(78) = 2.31, p = 0.024. Depression differed strongly '
                     '(t(78) = 4.90, p < 0.001).\n')
            res2, _, _ = run_case(td, after)
            self.assertIn('F10', rules_of(res2))

    def test_chisquare_without_parens_and_impossible_p(self):
        text = ('## Results\nThe event comparison gave chi-square = 3.84, df = 1, p = 0.20. '
                'The scale gave t(20) = 2.50, p = 1.5.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertIn('F03', rs)
            self.assertIn('F02', rs)
            f03 = [f for f in res['findings'] if f['rule'] == 'F03']
            self.assertEqual(len(f03), 1)
            self.assertIn('chi-square', f03[0]['evidence'])

    def test_review_article_skips_primary_study_rules(self):
        text = ('## Abstract\nThis systematic review examined 20 randomized trials.\n'
                '## Methods\nWe pooled hazard ratios with random-effects models. The primary outcome was mortality.\n'
                '## Results\nThe pooled hazard ratio was 0.80 (95% CI 0.70 to 0.92), p = 0.002.\n'
                '## Discussion\nThe association may be causal.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            for rule in ('F12', 'F14', 'F17', 'F18', 'F21', 'F27', 'F31'):
                self.assertNotIn(rule, rs)
            primary = ('## Introduction\nA recent systematic review reported benefit of the exposure.\n'
                       '## Methods\nWe enrolled 80 adults with ethics approval and informed consent. '
                       'The primary outcome was the score.\n'
                       '## Results\nThe score improved (t(78) = 2.10, p = 0.039).\n')
            res2, _, _ = run_case(td, primary)
            self.assertIn('F14', rules_of(res2))


    def test_fallback_result_is_honest_partial(self):
        sys.path.insert(0, str(SKILL / 'scripts'))
        import msaudit
        res = msaudit._fallback_result('case.json', {'case_id': 'f-1'}, {}, RuntimeError('boom'))
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['findings'], [])
        self.assertEqual({c['facet'] for c in res['checklist']}, FACETS)
        self.assertTrue(all(c['status'] == 'not_checked' for c in res['checklist']))
        self.assertTrue(any(u['kind'] == 'tool_error' for u in res['uncertainties']))
        self.assertIn('f-1', msaudit.render_review_md(res))
        self.assertEqual(json.loads(json.dumps(res, ensure_ascii=False))['case_id'], 'f-1')


class Round4RobustnessTests(unittest.TestCase):
    def test_stat_p_across_wrapped_line(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nThe t-test gave t(20) = 2.50,\np = 0.20.\n')
            fs = [f for f in res['findings'] if f['rule'] == 'F03']
            self.assertTrue(fs)
            self.assertEqual(fs[0]['severity'], 'critical')
            res2, _, _ = run_case(td, '## Results\nThe t-test gave t(20) = 2.50.\np = 0.20.\n')
            self.assertNotIn('F03', rules_of(res2))

    def test_comma_decimal_p_value(self):
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, '## Results\nThe scale gave t(20) = 2.50, p = 0,20.\n')
            fs = [f for f in res['findings'] if f['rule'] == 'F03']
            self.assertTrue(fs)
            self.assertIn('0,20', fs[0]['evidence'])

    def test_paired_df_prefers_explicit_pairs(self):
        with tempfile.TemporaryDirectory() as td:
            ok = ('## Results\n40 participants were matched into 20 pairs, and the paired t-test '
                  'gave t(19) = 2.10, p = 0.049.\n')
            res, _, _ = run_case(td, ok)
            self.assertNotIn('F05', rules_of(res))
            bad = '## Results\nIn 20 pairs, the paired t-test gave t(30) = 2.10, p = 0.049.\n'
            res2, _, _ = run_case(td, bad)
            self.assertIn('F05', rules_of(res2))
            amb = '## Results\nIn 40 participants of matched pairs, the paired t-test gave t(19) = 2.10, p = 0.049.\n'
            res3, _, _ = run_case(td, amb)
            self.assertNotIn('F05', rules_of(res3))

    def test_flow_uses_latest_enrollment_before_analysis(self):
        with tempfile.TemporaryDirectory() as td:
            ok = ('## Results\nOf 180 assessed for eligibility, 150 were randomized, 20 were excluded '
                  'after randomization, and 130 were included in the final analysis.\n')
            res, _, _ = run_case(td, ok)
            self.assertNotIn('F09', rules_of(res))
            bad = '## Results\nAmong 150 randomized participants, 130 were analyzed and 10 were excluded.\n'
            res2, _, _ = run_case(td, bad)
            self.assertIn('F09', rules_of(res2))

    def test_references_excluded_from_design_keywords(self):
        text = ('## Abstract\nIn this prospective cohort study of 200 adults, the exposure was associated with the score. '
                'The primary outcome was the score at 12 months.\n'
                '## Methods\nWe enrolled 200 adults and recorded written informed consent; the ethics committee approved '
                'the study. The primary outcome was the score at 12 months. Group means were compared with an independent '
                't-test; missing data were minimal and handled by multiple imputation.\n'
                '## Results\nThe score was higher in the exposed group (mean difference 2.0, 95% CI 0.5 to 3.5), p = 0.02.\n'
                '## Discussion\nThe exposure caused higher scores. Previous work (Smith et al., 2020) supports this.\n'
                '## References\n[1] Randomized controlled trial of paired comparisons using a median split cutoff and '
                'statistical power. J Test. 2020;1:1-2.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            rs = rules_of(res)
            self.assertIn('F16', rs)
            self.assertIn('F14', rs)
            for rule in ('F12', 'F17', 'F18', 'F22', 'F21', 'F15', 'F27', 'F28', 'F30', 'F31'):
                self.assertNotIn(rule, rs)

    def test_bibliography_heading_is_references(self):
        text = ('## Methods\nWe enrolled 80 adults; the ethics committee approved the study and all gave written informed '
                'consent. The primary outcome was the score; missing data were minimal; the study had 80% power.\n'
                '## Results\nScores improved (Smith, 2020).\n'
                '## Bibliography\n[1] Smith J. Fictional study. J Test. 2020;1:1-9.\n')
        with tempfile.TemporaryDirectory() as td:
            res, _, _ = run_case(td, text)
            self.assertNotIn('F28', rules_of(res))
            cite = [c for c in res['checklist'] if c['facet'] == 'citation_support'][0]
            self.assertEqual(cite['status'], 'pass')

    def test_string_contract_extracts_field_names(self):
        contract = ('Return JSON with fields: case_id, status, review_summary, findings, checklist, '
                    'custom_note and uncertainties (string or list).')
        with tempfile.TemporaryDirectory() as td:
            res, case, out = run_case(td, '## Results\nThe test gave t(20) = 2.50, p = 0.20.\n',
                                      output_contract=contract)
            self.assertEqual(res['review_summary'], res['summary'])
            self.assertIn('findings', res)
            self.assertIsNone(res['custom_note'])
            for junk in ('Return', 'fields', 'string', 'list', 'JSON'):
                self.assertNotIn(junk, res)
            mapped = {x['field']: x['mapped_to'] for x in res['contract_fields']}
            self.assertEqual(mapped['review_summary'], 'summary')
            self.assertEqual(mapped['custom_note'], 'null_placeholder')
            r = cli('verify', out / 'result.json', case)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_missing_case_file_message(self):
        with tempfile.TemporaryDirectory() as td:
            r = cli('run', Path(td) / 'nope.json', Path(td) / 'out')
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('case file not found', r.stdout + r.stderr)
            self.assertNotIn('Traceback', r.stderr)


class Round5HeadingTests(unittest.TestCase):
    def test_methods_heading_variants_keep_keywords_in_scope(self):
        en = ('Title\n\n## Introduction\nRandomized trials of similar drugs were reported.\n\n'
              '## Patients and Methods\nThis randomized controlled trial enrolled 120 participants. '
              'The primary outcome was the score at 12 weeks. The sample size calculation gave 80% power. '
              'Written informed consent was obtained and the ethics committee approved the study. '
              'Missing data were minimal.\n\n'
              '## Results\nThe intervention group improved compared with the control group '
              '(t(118) = 2.10, p = 0.038).\n')
        zh = ('某药物疗效研究\n\n## 引言\n既往随机对照试验已有报道。\n\n'
              '1 资料与方法\n本研究为随机对照试验，共纳入 120 例患者。主要结局为 12 周评分。'
              '样本量计算把握度为 80%。所有患者签署知情同意，研究经伦理委员会批准。缺失数据较少。\n\n'
              '## 结果\n干预组较对照组改善（t(118) = 2.10, p = 0.038）。\n')
        with tempfile.TemporaryDirectory() as td:
            for text in (en, zh):
                res, _, _ = run_case(td, text)
                rs = rules_of(res)
                for rule in ('F14', 'F21', 'F27', 'F31', 'F17'):
                    self.assertNotIn(rule, rs)
            bare = '## Patients and Methods\nWe randomized 120 adults and measured the score (p = 0.04).\n'
            res2, _, _ = run_case(td, bare)
            self.assertIn('F17', rules_of(res2))

    def test_back_matter_ethics_and_capitalized_string_contract(self):
        text = ('## Methods\nWe enrolled 200 adults. The primary outcome was the score. Power was 80%. '
                'Missing data were minimal.\n\n## Results\nThe score improved (t(198) = 2.10, p = 0.036).\n\n'
                '## Conclusions\nThe drug improved the score.\n\n## Declarations\n'
                '### Ethics approval and consent to participate\n'
                'This study was approved by the ethics committee and all participants gave written consent.\n')
        contract = 'Output fields: Status, Summary, Findings, Checklist, Uncertainties and Sources.'
        with tempfile.TemporaryDirectory() as td:
            res, case, out = run_case(td, text, output_contract=contract)
            self.assertNotIn('F31', rules_of(res))
            for name in ('Findings', 'Status', 'Checklist', 'Uncertainties', 'Sources', 'Summary'):
                self.assertIn(name, res)
            mapped = {x['field']: x['mapped_to'] for x in res['contract_fields']}
            self.assertEqual(mapped['Findings'], 'findings')
            self.assertEqual(mapped['Status'], 'status')
            v = cli('verify', out / 'result.json', case)
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)


if __name__ == '__main__':
    unittest.main()
