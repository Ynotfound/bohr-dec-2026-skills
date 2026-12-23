'''Regression tests for the research-synthesis skill (stdlib unittest only).'''
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'research-synthesis'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
SYNTH = SCRIPTS / 'synth.py'
SYNTHETIC = ASSETS / 'synthetic_case.json'
VARIANT = ASSETS / 'variant_case.json'
EMPTY = ASSETS / 'empty_case.json'


def run_cli(*args, timeout=90):
    return subprocess.run([sys.executable, '-B', str(SYNTH), *[str(a) for a in args]],
                          capture_output=True, text=True, encoding='utf8', timeout=timeout)


def load(path):
    return json.loads(Path(path).read_text('utf8'))


class Base(unittest.TestCase):
    def setUp(self):
        base = os.environ.get('PUBLIC_TMP') or None
        self.tmp = Path(tempfile.mkdtemp(prefix='rs-test-', dir=base))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def write_json(self, name, obj):
        p = self.tmp / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf8')
        return p

    def run_case_file(self, case_path, out_name='result.json'):
        out = self.tmp / out_name
        r = run_cli('run', case_path, out)
        return r, out


class TestSkillPackage(Base):
    def test_skill_files_and_frontmatter(self):
        for rel in ['SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt', 'scripts/synth.py',
                    'scripts/synth_core.py', 'assets/synthetic_case.json', 'references/rules.md', 'references/contract.md']:
            self.assertTrue((SKILL / rel).is_file(), rel)
        text = (SKILL / 'SKILL.md').read_text('utf8')
        self.assertFalse(text.startswith('\ufeff'))
        self.assertTrue(text.startswith('---\n'))
        fm = text.split('---', 2)[1]
        self.assertIn('name: research-synthesis', fm)
        m = re.search(r'^description:\s*"(.+)"\s*$', fm, re.M)
        self.assertIsNotNone(m)
        desc = m.group(1)
        self.assertTrue(re.search(r'[\u4e00-\u9fff]', desc))
        self.assertTrue(re.search(r'[A-Za-z]{4,}', desc))
        url = (SKILL / 'GITHUB_URL.txt').read_text('utf8').strip().split('\n')
        self.assertEqual(url, ['https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/research-synthesis', 'SKILL.md'])
        self.assertIn('Copyright (c) 2026 Ynotfound', (SKILL / 'LICENSE.txt').read_text('utf8'))
        sub = (SKILL / 'SUBMISSION.md').read_text('utf8')
        for h in ['## 好任务', '## 好作品', '## 好效果']:
            self.assertIn(h, sub)
        bad = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.pdf', '.docx', '.pptx'}
        for f in SKILL.rglob('*'):
            if f.is_file():
                self.assertNotIn('__pycache__', f.parts)
                self.assertNotIn(f.suffix, bad)
                f.read_bytes().decode('utf8')

    def test_demo_command(self):
        out = self.tmp / 'demo'
        r = run_cli('demo', out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('verify_ok=True', r.stdout)
        for name in ['result.json', 'naive.json', 'comparison.json']:
            self.assertTrue((out / name).is_file())
        res = load(out / 'result.json')
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['verification']['ok'])


class TestSyntheticCase(Base):
    def _run(self):
        r, out = self.run_case_file(SYNTHETIC)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return load(out), out

    def test_inspect(self):
        r = run_cli('inspect', SYNTHETIC)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('case_id=SYN-RS-001', r.stdout)
        self.assertIn('usable_sources=5', r.stdout)
        self.assertIn('failed_sources=1', r.stdout)
        self.assertIn('S6 FAILED', r.stdout)
        self.assertIn('contract_keys=', r.stdout)

    def test_run_contract_preserved(self):
        res, _ = self._run()
        case = load(SYNTHETIC)
        self.assertEqual(res['case_id'], 'SYN-RS-001')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['output_contract'], case['output_contract'])
        for k, v in case['output_contract'].items():
            self.assertIn(k, res)
            self.assertEqual(res[k], v)
        for k in ['decomposition', 'search_plan', 'tool_ledger', 'evidence_matrix', 'conflicts',
                  'synthesis', 'gaps', 'uncertainty', 'verification', 'changes']:
            self.assertIn(k, res)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])

    def test_decomposition_and_plan(self):
        res, _ = self._run()
        sqs = res['decomposition']['sub_questions']
        self.assertEqual([s['sub_question_id'] for s in sqs], ['SQ1', 'SQ2', 'SQ3', 'SQ4', 'SQ5'])
        self.assertEqual([s['dimension'] for s in sqs], ['scope', 'mechanism', 'effect', 'conflict', 'gap'])
        self.assertEqual(sqs[3]['depends_on'], ['SQ2', 'SQ3'])
        self.assertEqual(sqs[4]['depends_on'], ['SQ2', 'SQ3', 'SQ4'])
        plan = res['search_plan']
        self.assertEqual(len(plan['queries']), 5)
        self.assertEqual(plan['dependency_edges'], 7)
        self.assertEqual(len(plan['waves']), 4)
        self.assertTrue(plan['waves'][1]['parallel'])
        self.assertTrue(all(q['query'] for q in plan['queries']))
        self.assertEqual(res['decomposition']['slots']['time_range'], [2018, 2024])

    def test_evidence_spans_and_fields(self):
        res, _ = self._run()
        case = load(SYNTHETIC)
        seg_text = {}
        for s in case['sources']:
            if s.get('text'):
                seg_text[s['id']] = s['text']
        evs = res['evidence_matrix']['evidence']
        self.assertGreaterEqual(len(evs), 8)
        for e in evs:
            orig = next(s['id'] for s in case['sources'] if s['id'] == e['orig_id'])
            txt = seg_text[orig]
            self.assertEqual(txt[e['char_start']:e['char_end']], e['quote'])
            self.assertTrue(e['span_verified'])
            self.assertTrue(e['sub_question_ids'])
        first = evs[0]
        self.assertEqual(first['source_id'], 'S1')
        self.assertEqual(first['metric'], 'mean_diff')
        self.assertAlmostEqual(first['value'], -0.42)
        self.assertEqual(first['unit'], '%')
        self.assertEqual((first['ci_low'], first['ci_high']), (-0.71, -0.13))
        self.assertEqual(first['sample_size'], 120)
        self.assertEqual(first['direction'], 'supports')
        excluded = res['evidence_matrix']['excluded']
        self.assertEqual([x['source_id'] for x in excluded], ['S4'])
        self.assertIn('EXC1', [r['rule_id'] for r in excluded[0]['reasons']])
        self.assertFalse(any(e['source_id'] == 'S4' for e in evs))

    def test_conflict_and_claims(self):
        res, _ = self._run()
        conflicts = res['conflicts']
        self.assertEqual(len(conflicts), 1)
        c = conflicts[0]
        self.assertEqual(c['metric_family'], 'hba1c')
        self.assertIn('direction', c['kind'])
        self.assertEqual(c['handling'], 'both_presented_unresolved')
        self.assertIn('population', c['scope_factors'])
        ev_by_id = {e['evidence_id']: e for e in res['evidence_matrix']['evidence']}
        srcs = {ev_by_id[i]['source_id'] for i in c['evidence_ids']}
        self.assertIn('S1', srcs)
        self.assertIn('S2', srcs)
        self.assertTrue(any(ev_by_id[i]['direction'] == 'supports' for i in c['evidence_ids']))
        self.assertTrue(any(ev_by_id[i]['direction'] == 'contradicts' for i in c['evidence_ids']))
        claims = res['synthesis']['claims']
        self.assertEqual(len(claims), 5)
        by_sq = {cl['sub_question_id']: cl for cl in claims}
        self.assertEqual(by_sq['SQ1']['status'], 'conflicting')
        self.assertEqual(by_sq['SQ1']['conflict_ids'], [c['conflict_id']])
        self.assertIn('不', by_sq['SQ1']['statement'])
        self.assertEqual(by_sq['SQ2']['status'], 'supported')
        self.assertEqual(by_sq['SQ5']['status'], 'supported')
        self.assertEqual(res['synthesis']['epistemic_breakdown']['inference'],
                         sum(1 for x in claims if x['claim_type'] == 'inference'))

    def test_gaps_and_uncertainty(self):
        res, _ = self._run()
        gaps = res['gaps']
        self.assertGreaterEqual(len(gaps), 3)
        types = {g['type'] for g in gaps}
        self.assertIn('no_quantitative_gap', types)
        self.assertIn('source_unavailable_gap', types)
        for g in gaps:
            self.assertTrue(g['basis'])
            self.assertTrue(g['counts'])
            self.assertTrue(g['data_based'])
        failed = res['uncertainty']['failed_sources']
        self.assertEqual([f['source_id'] for f in failed], ['S6'])
        self.assertEqual(failed[0]['reason'], 'pdf_text_layer_missing')
        self.assertTrue(any(x['type'] == 'unresolved_conflict' for x in res['uncertainty']['cannot_determine']))
        steps = res['tool_ledger']['steps']
        failed_steps = [s for s in steps if s['status'] == 'failed']
        self.assertEqual(len(failed_steps), 1)
        self.assertEqual(failed_steps[0]['tool'], 'source.fetch')
        self.assertIn('no fabrication', failed_steps[0]['handling'])

    def test_verify_cli_ok(self):
        _, out = self._run()
        r = run_cli('verify', out, '--case', SYNTHETIC)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('verify_ok=True', r.stdout)

    def test_determinism_two_runs_identical(self):
        r1, out1 = self.run_case_file(SYNTHETIC, 'a.json')
        r2, out2 = self.run_case_file(SYNTHETIC, 'b.json')
        self.assertEqual(r1.returncode, 0)
        self.assertEqual(r2.returncode, 0)
        self.assertEqual(out1.read_bytes(), out2.read_bytes())


class TestVerifyAndTamper(Base):
    def _fresh(self):
        r, out = self.run_case_file(SYNTHETIC)
        self.assertEqual(r.returncode, 0, r.stderr)
        return load(out)

    def test_tampered_quote_is_detected(self):
        res = self._fresh()
        res['evidence_matrix']['evidence'][0]['char_start'] += 1
        bad = self.write_json('t1.json', res)
        r = run_cli('verify', bad, '--case', SYNTHETIC)
        self.assertEqual(r.returncode, 1)
        self.assertIn('quote does not match', r.stdout)

    def test_tampered_contract_is_detected(self):
        res = self._fresh()
        del res['limitations_note']
        bad = self.write_json('t2.json', res)
        r = run_cli('verify', bad, '--case', SYNTHETIC)
        self.assertEqual(r.returncode, 1)
        self.assertIn('limitations_note', r.stdout)
        res2 = self._fresh()
        res2['executive_summary'] = 'rewritten value'
        bad2 = self.write_json('t3.json', res2)
        r2 = run_cli('verify', bad2, '--case', SYNTHETIC)
        self.assertEqual(r2.returncode, 1)
        self.assertIn('contract field value changed', r2.stdout)

    def test_tampered_claim_evidence_is_detected(self):
        res = self._fresh()
        for c in res['synthesis']['claims']:
            if c['evidence_ids']:
                c['evidence_ids'].append('EV-999')
                break
        bad = self.write_json('t4.json', res)
        r = run_cli('verify', bad, '--case', SYNTHETIC)
        self.assertEqual(r.returncode, 1)
        self.assertIn('EV-999', r.stdout)

    def test_conflict_resolved_to_one_side_is_detected(self):
        res = self._fresh()
        res['conflicts'][0]['handling'] = 'first_wins'
        bad = self.write_json('t5.json', res)
        r = run_cli('verify', bad, '--case', SYNTHETIC)
        self.assertEqual(r.returncode, 1)
        self.assertIn('resolved to one side', r.stdout)


class TestVariantsAndErrors(Base):
    def test_variant_case_aliases_and_required_fields(self):
        r, out = self.run_case_file(VARIANT)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertEqual(res['case_id'], 'SYN-RS-VARIANT')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(len(res['conflicts']), 1)
        statuses = {c['sub_question_id']: c['status'] for c in res['synthesis']['claims']}
        self.assertEqual(statuses['SQ5'], 'insufficient_evidence')
        self.assertIn('retrieval_gap', {g['type'] for g in res['gaps']})
        self.assertEqual(res['summary'], 'string')
        self.assertIsInstance(res['conflicts'], list)
        self.assertEqual(res['uncertainty']['missing_contract_fields'], [])
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])

    def test_empty_corpus_is_insufficient(self):
        r, out = self.run_case_file(EMPTY)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertEqual(res['status'], 'insufficient')
        self.assertEqual(res['case_id'], 'SYN-RS-EMPTY')
        self.assertEqual(res['evidence_matrix']['evidence'], [])
        self.assertTrue(all(c['status'] == 'insufficient_evidence' for c in res['synthesis']['claims']))
        self.assertEqual(len(res['gaps']), 5)
        self.assertTrue(all(g['type'] == 'retrieval_gap' for g in res['gaps']))
        self.assertEqual(res['summary'], 'string')
        self.assertEqual(res['evidence'], 'array')
        self.assertIn('无法作答', res['synthesis']['summary'])
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])

    def test_missing_question_error_and_override(self):
        case = self.write_json('noq.json', {'case_id': 'NOQ', 'sources': [
            {'id': 'a', 'text': 'Drug Q improved remission (risk ratio 1.8, 95% CI 1.2 to 2.7; n = 200).'}]})
        out = self.tmp / 'noq-out.json'
        r = run_cli('run', case, out)
        self.assertEqual(r.returncode, 1)
        self.assertIn('research question is missing', r.stderr)
        self.assertFalse(out.exists())
        r2 = run_cli('run', case, out, '--allow-empty-question')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        res = load(out)
        self.assertTrue(any('placeholder' in a for a in res['uncertainty']['assumptions']))
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])

    def test_bad_inputs_and_usage(self):
        bad = self.tmp / 'bad.json'
        bad.write_text('{not: json', encoding='utf8')
        r = run_cli('run', bad, self.tmp / 'x.json')
        self.assertEqual(r.returncode, 1)
        self.assertIn('not valid JSON', r.stderr)
        r = run_cli('run', self.tmp / 'missing.json', self.tmp / 'x.json')
        self.assertEqual(r.returncode, 1)
        self.assertIn('not found', r.stderr)
        binf = self.tmp / 'bin.json'
        binf.write_bytes(b'\xff\xfe\x00bad')
        r = run_cli('run', binf, self.tmp / 'x.json')
        self.assertEqual(r.returncode, 1)
        self.assertIn('not valid UTF-8', r.stderr)
        r = run_cli('verify', SYNTHETIC)
        self.assertEqual(r.returncode, 2)
        self.assertIn('--case', r.stderr)
        r = run_cli('frobnicate')
        self.assertEqual(r.returncode, 2)
        self.assertIn('unknown command', r.stderr)
        r = run_cli()
        self.assertEqual(r.returncode, 2)
        self.assertIn('usage:', r.stdout)
        arr = self.write_json('arr.json', [1, 2, 3])
        r = run_cli('run', arr, self.tmp / 'x.json')
        self.assertEqual(r.returncode, 1)
        self.assertIn('must be a JSON object', r.stderr)

    def test_chinese_case_with_segments_and_locators(self):
        case = self.write_json('cn.json', {
            'case_id': 'CN-SEG-1',
            'question': '间歇性禁食相比热量限制能否改善成人2型糖尿病患者的糖化血红蛋白？',
            'sources': [
                {'id': 'Z1', 'year': 2021, 'segments': [
                    {'id': 'p1', 'page': 3, 'text': '间歇性禁食相比热量限制可改善2型糖尿病患者的糖化血红蛋白（p < 0.05）。'},
                    {'id': 'p2', 'page': 4, 'text': '该试验共纳入120人，未报告严重不良事件。'}]},
                {'id': 'Z2', 'year': 2022, 'segments': [
                    {'id': 'p1', 'page': 9, 'text': '在老年2型糖尿病患者中，间歇性禁食与持续热量限制对糖化血红蛋白无显著差异（p = 0.62）。'}]},
            ],
            'output_contract': {'summary': 'string'},
        })
        r, out = self.run_case_file(case)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        evs = res['evidence_matrix']['evidence']
        by_seg = {e['segment_id']: e for e in evs}
        self.assertEqual(set(by_seg), {'S1P1', 'S2P1'})
        self.assertEqual(by_seg['S1P1']['locator'].get('page'), 3)
        self.assertEqual(by_seg['S2P1']['locator'].get('page'), 9)
        self.assertEqual(by_seg['S1P1']['direction'], 'supports')
        self.assertEqual(by_seg['S2P1']['direction'], 'contradicts')
        self.assertEqual(by_seg['S1P1']['metric'], 'p_value')
        self.assertEqual(by_seg['S1P1']['p_value'], '<0.05')
        self.assertEqual(len(res['conflicts']), 1)
        self.assertIn('direction', res['conflicts'][0]['kind'])
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        self.assertIn('no time range', res['uncertainty']['assumptions'][0])

    def test_contract_required_placeholders(self):
        case = self.write_json('req.json', {
            'case_id': 'REQ-1', 'question': 'Does intermittent fasting affect HbA1c?',
            'output_contract': {'summary': 'string', 'required_fields': ['summary', 'novel_field']}, 'sources': []})
        r, out = self.run_case_file(case)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = load(out)
        self.assertIn('novel_field', res)
        self.assertIsNone(res['novel_field'])
        self.assertEqual(res['uncertainty']['missing_contract_fields'], ['novel_field'])
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])

    def test_case_id_override_and_tool_log(self):
        case = self.write_json('ovr.json', {
            'case_id': 'ORIG-1',
            'question': 'Compared with placebo, does drug Q reduce HbA1c in adults? 2019-2023',
            'tool_log': [{'tool': 'crossref.search', 'query': 'drug Q hba1c', 'status': 'rate_limited', 'http': 429}],
            'sources': [{'id': 'A1', 'year': 2021,
                         'text': 'Drug Q reduced HbA1c compared with placebo (mean difference -0.4%, 95% CI -0.7 to -0.1; n = 90).'}],
            'output_contract': {'summary': 'string'}})
        out = self.tmp / 'ovr-out.json'
        r = run_cli('run', case, out, '--case-id', 'OVR-9')
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertEqual(res['case_id'], 'OVR-9')
        self.assertEqual(res['research_question']['slots']['time_range'], [2019, 2023])
        self.assertEqual(res['output_contract'], {'summary': 'string'})
        self.assertEqual(res['summary'], 'string')
        log = res['tool_ledger']['ingested_log']
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]['index'], 1)
        self.assertEqual(log[0]['entry']['status'], 'rate_limited')
        self.assertTrue(any('overridden' in c['note'] for c in res['changes']))
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])


class TestCoreUnits(Base):
    def _core(self):
        spec = importlib.util.spec_from_file_location('rs_core_for_test', SCRIPTS / 'synth_core.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_query_dedup_unit(self):
        core = self._core()
        nc = {'config': {'max_candidates': 50}, 'rules': {'text_notes': ['adults only']}}
        sqs = [
            {'sub_question_id': 'SQ1', 'depends_on': [], 'terms': [{'kind': 'concept', 'term': 'hba1c'}, {'kind': 'concept', 'term': 'fasting'}]},
            {'sub_question_id': 'SQ2', 'depends_on': ['SQ1'], 'terms': [{'kind': 'concept', 'term': 'fasting'}]},
            {'sub_question_id': 'SQ3', 'depends_on': ['SQ1'], 'terms': [{'kind': 'concept', 'term': 'effect'}, {'kind': 'concept', 'term': 'hba1c'}]},
        ]
        plan = core.plan_searches(nc, {'sub_questions': sqs})
        qs = plan['queries']
        self.assertEqual(qs[1]['status'], 'deduplicated')
        self.assertEqual(qs[1]['dedup_of'], 'Q1')
        self.assertEqual(qs[2]['status'], 'planned')
        self.assertEqual(plan['deduplicated_queries'], 1)
        self.assertEqual(plan['budget']['planned_search_calls'], 2)
        self.assertEqual(plan['waves'][0]['queries'], ['Q1'])
        self.assertEqual(plan['waves'][1]['queries'], ['Q3'])
        self.assertEqual(plan['text_criteria_notes'], ['adults only'])

    def test_extract_metrics_unit(self):
        core = self._core()
        m = core.extract_metrics('Drug Q improved remission compared with placebo (risk ratio 1.8, 95% CI 1.2 to 2.7; n = 200).')
        self.assertEqual((m['metric'], m['value'], m['ci_low'], m['ci_high'], m['sample_size']), ('ratio', 1.8, 1.2, 2.7, 200))
        self.assertEqual(m['metric_family'], 'remission')
        self.assertEqual(m['direction'], 'supports')
        m2 = core.extract_metrics('Intermittent fasting showed no significant difference in HbA1c versus control (p = 0.42).')
        self.assertEqual(m2['metric'], 'p_value')
        self.assertEqual(m2['p_value'], '=0.42')
        self.assertEqual(m2['direction'], 'contradicts')
        self.assertEqual(m2['metric_family'], 'hba1c')
        m3 = core.extract_metrics('Effects were larger in trials shorter than 12 weeks.')
        self.assertEqual(m3['metric'], 'qualitative')
        self.assertIsNone(m3['value'])
        self.assertEqual(m3['direction'], 'supports')
        self.assertEqual(m3['metric_family'], 'general')
        self.assertEqual(core.split_sentences('A value 0.42 is fine. Next one!')[0][2], 'A value 0.42 is fine.')

    def test_baseline_and_compare_cli(self):
        r = run_cli('baseline', SYNTHETIC, self.tmp / 'naive.json')
        self.assertEqual(r.returncode, 0, r.stderr)
        naive = load(self.tmp / 'naive.json')
        self.assertEqual(naive['method'], 'naive_baseline')
        self.assertEqual(len(naive['sub_questions']), 1)
        self.assertEqual(naive['conflicts'], [])
        self.assertIn('S4', {e['source_id'] for e in naive['evidence']})
        self.assertTrue(all(e['char_end'] is None for e in naive['evidence']))
        r2 = run_cli('compare', SYNTHETIC, self.tmp / 'cmp.json')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        cmp_ = load(self.tmp / 'cmp.json')
        f, n = cmp_['full'], cmp_['naive']
        self.assertEqual(f['sub_questions'], 5)
        self.assertEqual(n['sub_questions'], 1)
        self.assertEqual(f['dependency_edges'], 7)
        self.assertEqual(n['dependency_edges'], 0)
        self.assertEqual(f['verified_evidence_spans'], f['evidence_rows'])
        self.assertEqual(n['verified_evidence_spans'], 0)
        self.assertEqual(f['conflicts_reported_with_both_sides'], 1)
        self.assertEqual(n['conflicts_reported_with_both_sides'], 0)
        self.assertGreaterEqual(f['gaps_with_counts'], 3)
        self.assertEqual(n['gaps_with_counts'], 0)
        self.assertEqual(f['facets_covered'], 6)
        self.assertLessEqual(n['facets_covered'], 2)
        self.assertEqual(f['out_of_scope_sources_excluded'], 1)
        self.assertEqual(n['out_of_scope_sources_excluded'], 0)
        self.assertEqual(f['failed_sources_logged'], 1)
        self.assertEqual(n['failed_sources_logged'], 0)
        self.assertGreaterEqual(cmp_['naive_contradicting_rows_ignored'], 1)
