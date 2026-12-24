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
PROTOCOL = ASSETS / 'protocol_case.json'


def run_cli(*args, timeout=90, env=None):
    full = None
    if env:
        full = dict(os.environ)
        full.update(env)
    return subprocess.run([sys.executable, '-B', str(SYNTH), *[str(a) for a in args]],
                          capture_output=True, text=True, encoding='utf8', timeout=timeout, env=full)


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


class TestProtocolCase(Base):
    def _run_protocol(self):
        out = self.tmp / 'protocol_result.json'
        r = run_cli('run', PROTOCOL, out)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return load(out)

    def test_accounting_prisma_and_screening(self):
        res = self._run_protocol()
        self.assertEqual(res['case_id'], 'SYN-RS-PROTOCOL-001')
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        acc = res['evidence_matrix']['accounting']
        self.assertEqual(acc['total_records'], 10)
        self.assertEqual(acc['included'], 7)
        self.assertEqual(acc['excluded_by_criteria'], 1)
        self.assertEqual(acc['failed_sources'], 1)
        self.assertEqual(acc['duplicates_removed'], 1)
        self.assertEqual(acc['accounted_total'], 10)
        self.assertTrue(acc['balanced'])
        prisma = res['protocol']['prisma_counts']
        self.assertEqual(prisma['records_identified'], 10)
        self.assertEqual(prisma['records_included'], 7)
        self.assertEqual(prisma['records_excluded'], 1)
        self.assertEqual(prisma['reports_unavailable'], 1)
        self.assertEqual(prisma['duplicates_removed'], 1)
        self.assertEqual(prisma['records_screened'], 8)
        self.assertEqual(prisma['evidence_rows_extracted'], 10)
        self.assertTrue(prisma['balanced'])
        excluded = res['evidence_matrix']['excluded']
        self.assertEqual([x['source_id'] for x in excluded], ['S7'])
        self.assertEqual({r['rule_id'] for r in excluded[0]['reasons']}, {'INC1', 'EXC1'})
        failed = res['evidence_matrix']['failed']
        self.assertEqual([(f['source_id'], f['reason']) for f in failed], [('S8', 'pdf_text_layer_missing')])
        dups = res['evidence_matrix']['duplicates']
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]['source_id'], 'S9')
        self.assertEqual(dups[0]['duplicate_of'], 'S1')
        self.assertIn('doi', dups[0]['matched_by'])
        decisions = {m['source_id']: m['decision'] for m in res['evidence_matrix']['source_matrix']}
        self.assertEqual(decisions['S1'], 'included')
        self.assertEqual(decisions['S7'], 'excluded')
        self.assertEqual(decisions['S8'], 'failed')
        self.assertEqual(decisions['S9'], 'duplicate')
        self.assertEqual(decisions['S10'], 'included')

    def test_evidence_conflict_ci_side_by_side(self):
        res = self._run_protocol()
        evs = res['evidence_matrix']['evidence']
        self.assertEqual(len(evs), 10)
        self.assertTrue(all(e['span_verified'] for e in evs))
        first = evs[0]
        self.assertEqual(first['source_id'], 'S1')
        self.assertEqual(first['metric'], 'mean_diff')
        self.assertAlmostEqual(first['value'], 22.0)
        self.assertEqual(first['unit'], '%')
        self.assertEqual((first['ci_low'], first['ci_high']), (12.0, 32.0))
        self.assertEqual(first['sample_size'], 48)
        self.assertEqual(first['metric_family'], 'capacity')
        self.assertEqual(first['direction'], 'supports')
        self.assertIn('SQ3', first['sub_question_ids'])
        conflicts = res['conflicts']
        self.assertEqual(len(conflicts), 1)
        c = conflicts[0]
        self.assertEqual(c['metric_family'], 'capacity')
        self.assertIn('direction', c['kind'])
        self.assertIn('ci_non_overlap', c['kind'])
        self.assertEqual(c['handling'], 'both_presented_unresolved')
        self.assertEqual(set(c['supporting_sources']), {'S1', 'S3', 'S5'})
        self.assertEqual(set(c['contradicting_sources']), {'S2', 'S6', 'S10'})
        self.assertEqual(len(c['supporting_evidence_ids']), 3)
        self.assertEqual(len(c['contradicting_evidence_ids']), 3)
        self.assertEqual(len(c['evidence_ids']), 6)
        self.assertTrue(all(eid in [e['evidence_id'] for e in evs] for eid in c['evidence_ids']))
        self.assertTrue({'population', 'study_design', 'publication_year'}.issubset(set(c['scope_factors'])))
        self.assertIn('mean_diff', c['supporting_side'])
        self.assertIn('mean_diff', c['contradicting_side'])
        qc = c['quantitative_comparison']
        self.assertTrue(qc['any_ci_disjoint'])
        self.assertTrue(any(p['ci_disjoint'] for p in qc['ci_pairs']))
        self.assertIn('do not overlap', qc['assessment'])
        ev_by_id = {e['evidence_id']: e for e in evs}
        for eid in c['evidence_ids']:
            self.assertIn(c['conflict_id'], ev_by_id[eid]['conflict_ids'])

    def test_protocol_trend_and_structured_review(self):
        res = self._run_protocol()
        proto = res['protocol']
        self.assertTrue(proto['prospective'])
        self.assertEqual(len(proto['required_sections']), 8)
        self.assertEqual(proto['quality_appraisal']['summary']['sources_appraised'], 7)
        self.assertEqual(len(proto['screening_log']), 10)
        self.assertEqual(len(proto['deviations']), 2)
        self.assertTrue(any('duplicate' in d.lower() for d in proto['deviations']))
        self.assertTrue(any('unavailable' in d.lower() for d in proto['deviations']))
        trend = res['trend']
        self.assertTrue(trend['requested'])
        self.assertEqual(trend['time_window'], [2019, 2025])
        self.assertEqual(trend['years'], [2019, 2020, 2021, 2022, 2023, 2024, 2025])
        self.assertEqual(trend['missing_years'], [])
        self.assertEqual(trend['observed_years_with_sources'], trend['years'])
        self.assertEqual([x['included_sources'] for x in trend['series']], [1] * 7)
        self.assertIn(trend['trend_direction'], ['increasing_support_over_time', 'decreasing_support_over_time', 'stable_or_mixed', 'insufficient_evidence'])
        cap = next(x for x in trend['family_trends'] if x['metric_family'] == 'capacity')
        self.assertEqual((cap['rows'], cap['supporting_rows'], cap['contradicting_rows']), (6, 3, 3))
        review = res['review']
        self.assertEqual(len(review['themes']), 5)
        self.assertGreaterEqual(len(review['outcome_themes']), 1)
        self.assertEqual(len(review['method_comparison']), 7)
        self.assertTrue(all(m['source_id'] and m['study_design'] and m['risk_of_bias'] for m in review['method_comparison']))
        self.assertEqual(len(review['consensus_and_disagreement']['disagreement']), 1)
        self.assertEqual(len(review['research_agenda']), 4)
        self.assertTrue(review['narrative'])
        self.assertTrue(review['citation_policy'])
        gap_types = [g['type'] for g in res['gaps']]
        self.assertIn('no_quantitative_gap', gap_types)
        self.assertIn('source_unavailable_gap', gap_types)
        self.assertIn('candidate_data_gap', gap_types)
        self.assertNotIn('temporal_coverage_gap', gap_types)
        self.assertTrue(all(g['basis'] and g['counts'] and g['data_based'] for g in res['gaps']))
        for g in res['gaps']:
            if g['type'] == 'no_quantitative_gap':
                self.assertEqual(g['counts']['quantitative_rows'], 0)

    def test_bounded_proposal_constraints_and_placeholder(self):
        res = self._run_protocol()
        prop = res['bounded_proposal']
        self.assertTrue(prop['requested'])
        self.assertEqual([c['constraint_id'] for c in prop['constraints']], ['C1', 'C2', 'C3'])
        self.assertEqual([c['canonical_field'] for c in prop['constraints']], ['budget_usd', 'duration_months', 'safety'])
        self.assertTrue(all(c['evaluable'] for c in prop['constraints']))
        cands = {c['candidate_id']: c for c in prop['candidates']}
        self.assertEqual(set(cands), {'P1', 'P2', 'P3'})
        self.assertEqual(cands['P1']['feasibility'], 'within_constraints')
        self.assertTrue(cands['P1']['recommended'])
        self.assertEqual(cands['P2']['feasibility'], 'violates_constraints')
        self.assertEqual(set(cands['P2']['failed_constraint_ids']), {'C1', 'C2'})
        self.assertFalse(cands['P2']['recommended'])
        self.assertEqual(cands['P3']['feasibility'], 'needs_verification')
        self.assertEqual(cands['P3']['unknown_constraint_ids'], ['C3'])
        self.assertFalse(cands['P3']['recommended'])
        self.assertEqual(prop['recommended_id'], 'P1')
        self.assertEqual(prop['feasible_candidate_ids'], ['P1'])
        self.assertEqual(prop['summary']['within_constraints'], 1)
        self.assertEqual(prop['summary']['violates_constraints'], 1)
        self.assertEqual(prop['summary']['needs_verification'], 1)
        self.assertEqual(prop['summary']['constraint_checks'], 9)
        self.assertIn('P1', prop['bounded_statement'])
        self.assertIn('not a new experiment', prop['bounded_statement'])
        self.assertTrue(any('missing candidate data' in r for r in prop['rules']))
        self.assertTrue(any('Conflicting evidence on capacity' in x for x in prop['derived_implications']))
        unc_types = {x['type'] for x in res['uncertainty']['cannot_determine']}
        self.assertIn('unresolved_conflict', unc_types)
        self.assertIn('source_unavailable', unc_types)
        self.assertIn('no_quantitative_estimate', unc_types)
        self.assertIn('candidate_feasibility_unknown', unc_types)
        self.assertEqual(res['uncertainty']['missing_contract_fields'], ['pilot_recommendation_note'])
        self.assertIsNone(res['pilot_recommendation_note'])
        self.assertEqual(res['summary'], 'string')
        self.assertIn('10', res['synthesis']['summary'])
        self.assertEqual(res['run_meta']['input_records'], 10)
        self.assertEqual(res['run_meta']['included_sources'], 7)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])


class TestMoreV2Cases(Base):
    def test_generic_non_biomedical_conflict_fallback(self):
        case = self.write_json('coat.json', {
            'case_id': 'GEN-COAT-1',
            'question': 'Does plasma treatment improve coating adhesion compared with untreated surfaces?',
            'sources': [
                {'id': 'C1', 'year': 2021, 'study_design': 'experimental', 'population': 'steel coupons',
                 'title': 'Plasma coating trial A (fictional)',
                 'text': 'Plasma treatment improved coating adhesion compared with untreated surfaces (mean difference 0.8 N/mm, 95% CI 0.4 to 1.2; n = 30).'},
                {'id': 'C2', 'year': 2023, 'study_design': 'experimental', 'population': 'aluminium panels',
                 'title': 'Plasma coating trial B (fictional)',
                 'text': 'Plasma treatment improved coating adhesion compared with untreated surfaces, but the trial showed no significant difference (mean difference 0.05 N/mm, 95% CI -0.2 to 0.3; n = 28).'},
            ],
        })
        r, out = self.run_case_file(case)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        evs = res['evidence_matrix']['evidence']
        self.assertEqual({e['metric_family'] for e in evs}, {'coating_adhesion'})
        self.assertEqual({e['source_id']: e['direction'] for e in evs}, {'S1': 'supports', 'S2': 'contradicts'})
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(len(res['conflicts']), 1)
        c = res['conflicts'][0]
        self.assertEqual(c['metric_family'], 'coating_adhesion')
        self.assertIn('direction', c['kind'])
        self.assertIn('ci_non_overlap', c['kind'])
        self.assertTrue(c['quantitative_comparison']['any_ci_disjoint'])
        self.assertEqual(c['handling'], 'both_presented_unresolved')
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])

    def test_constraints_unknown_and_qualitative_candidate(self):
        case = self.write_json('constraints.json', {
            'case_id': 'CONS-1',
            'question': 'Does treatment X improve recovery?',
            'sources': [],
            'constraints': [
                {'id': 'C1', 'description': 'must be ready soon'},
                {'id': 'C2', 'field': 'safety', 'op': 'eq', 'value': 'acceptable'},
                {'id': 'C3', 'field': 'budget_usd', 'op': 'le', 'value': 100},
            ],
            'candidates': [
                {'id': 'P1', 'budget_usd': 90, 'safety': 'acceptable'},
                {'id': 'P2', 'budget_usd': 900, 'safety': 'acceptable'},
                {'id': 'P3', 'budget_usd': 50},
            ],
        })
        r, out = self.run_case_file(case)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertEqual(res['status'], 'insufficient')
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        prop = res['bounded_proposal']
        cons = {c['constraint_id']: c for c in prop['constraints']}
        self.assertFalse(cons['C1']['evaluable'])
        self.assertEqual(cons['C1']['canonical_field'], 'unparsed_constraint')
        self.assertTrue(cons['C2']['evaluable'])
        self.assertEqual(cons['C2']['canonical_field'], 'safety')
        self.assertTrue(cons['C3']['evaluable'])
        self.assertEqual(cons['C3']['canonical_field'], 'budget_usd')
        cands = {c['candidate_id']: c for c in prop['candidates']}
        self.assertEqual(cands['P1']['feasibility'], 'needs_verification')
        self.assertEqual(cands['P1']['unknown_constraint_ids'], ['C1'])
        self.assertEqual(cands['P2']['feasibility'], 'violates_constraints')
        self.assertEqual(cands['P2']['failed_constraint_ids'], ['C3'])
        self.assertEqual(sorted(cands['P2']['unknown_constraint_ids']), ['C1'])
        self.assertEqual(cands['P3']['feasibility'], 'needs_verification')
        self.assertEqual(sorted(cands['P3']['unknown_constraint_ids']), ['C1', 'C2'])
        self.assertIsNone(prop['recommended_id'])
        self.assertFalse(any(c['recommended'] for c in prop['candidates']))
        self.assertIn('No supplied candidate is recommended', prop['bounded_statement'])
        gap_types = {g['type'] for g in res['gaps']}
        self.assertIn('retrieval_gap', gap_types)
        self.assertIn('candidate_data_gap', gap_types)
        cgap = next(g for g in res['gaps'] if g['type'] == 'candidate_data_gap')
        self.assertEqual(cgap['counts']['unknown_checks'], 4)
        unc_types = {x['type'] for x in res['uncertainty']['cannot_determine']}
        self.assertIn('constraint_not_evaluable', unc_types)
        self.assertIn('candidate_feasibility_unknown', unc_types)
        self.assertTrue(all(c['status'] == 'insufficient_evidence' for c in res['synthesis']['claims']))

    def test_no_candidates_bounded_proposal(self):
        case = self.write_json('nocand.json', {
            'case_id': 'NOCAND-1',
            'question': 'Does drug Q reduce HbA1c? Propose one pilot within budget 300000 USD and 18 months.',
            'sources': [{'id': 'A1', 'year': 2021,
                         'text': 'Drug Q reduced HbA1c compared with placebo (mean difference -0.4%, 95% CI -0.7 to -0.1; n = 90).'}],
            'constraints': ['budget <= 300000 USD', 'duration <= 18 months'],
        })
        r, out = self.run_case_file(case)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        prop = res['bounded_proposal']
        self.assertTrue(prop['requested'])
        self.assertEqual(len(prop['constraints']), 2)
        self.assertEqual(prop['candidates'], [])
        self.assertIsNone(prop['recommended_id'])
        self.assertIsNone(prop['recommended'])
        self.assertIn('No bounded proposal is made', prop['bounded_statement'])
        self.assertIn('recommended or invented', prop['bounded_statement'])
        self.assertTrue(any('No candidate options were supplied' in x for x in prop['derived_implications']))
        self.assertEqual(prop['summary']['constraints_total'], 2)
        self.assertEqual(prop['summary']['candidates_total'], 0)
        self.assertEqual(prop['summary']['constraint_checks'], 0)

    def test_temporal_gap_and_distinct_input_outputs(self):
        case = self.write_json('trend.json', {
            'case_id': 'TREND-GAP-1',
            'question': 'Summarize the yearly trend of intermittent fasting effects on HbA1c from 2018 to 2024.',
            'time_range': [2018, 2024],
            'deliverables': ['trend_analysis'],
            'sources': [{'id': 'A1', 'year': 2021,
                         'text': 'Intermittent fasting reduced HbA1c compared with control (mean difference -0.3%, 95% CI -0.5 to -0.1; n = 80).'}],
        })
        r, out = self.run_case_file(case)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        t = load(out)
        self.assertTrue(t['verification']['ok'], t['verification']['errors'])
        self.assertTrue(t['trend']['requested'])
        self.assertEqual(t['trend']['years'], [2018, 2019, 2020, 2021, 2022, 2023, 2024])
        self.assertEqual(t['trend']['missing_years'], [2018, 2019, 2020, 2022, 2023, 2024])
        self.assertEqual(t['trend']['trend_direction'], 'insufficient_evidence')
        g = next(x for x in t['gaps'] if x['type'] == 'temporal_coverage_gap')
        self.assertEqual(g['counts']['missing_years'], 6)
        self.assertEqual(g['counts']['years_in_window'], 7)
        self.assertEqual(g['counts']['observed_years'], 1)
        r1, out1 = self.run_case_file(SYNTHETIC, 'dist_syn.json')
        r2, out2 = self.run_case_file(PROTOCOL, 'dist_proto.json')
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        syn, proto = load(out1), load(out2)
        self.assertNotEqual(syn['case_id'], proto['case_id'])
        self.assertEqual(syn['decomposition']['slots']['time_range'], [2018, 2024])
        self.assertEqual(proto['decomposition']['slots']['time_range'], [2019, 2025])
        self.assertEqual(syn['conflicts'][0]['metric_family'], 'hba1c')
        self.assertEqual(proto['conflicts'][0]['metric_family'], 'capacity')
        self.assertNotEqual(len(syn['evidence_matrix']['evidence']), len(proto['evidence_matrix']['evidence']))
        syn_text = ' '.join(s.get('text', '') for s in load(SYNTHETIC)['sources'])
        proto_text = ' '.join(s.get('text', '') for s in load(PROTOCOL)['sources'])
        self.assertTrue(all(e['quote'] in syn_text for e in syn['evidence_matrix']['evidence']))
        self.assertTrue(all(e['quote'] in proto_text for e in proto['evidence_matrix']['evidence']))
        self.assertNotIn('rate capability', ' '.join(e['quote'] for e in syn['evidence_matrix']['evidence']).lower())
        self.assertNotIn('hba1c', ' '.join(e['quote'] for e in proto['evidence_matrix']['evidence']).lower())
        self.assertNotEqual({g['type'] for g in syn['gaps']}, {g['type'] for g in proto['gaps']})
        self.assertEqual(len(syn['review']['themes']), 5)
        self.assertEqual(len(proto['review']['method_comparison']), 7)


class TestSchemaStructure(Base):
    def test_schema_review_and_claim_citations_structure(self):
        r, out = self.run_case_file(SYNTHETIC)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        case = load(SYNTHETIC)
        schema = res['schema']
        self.assertEqual(schema['schema_name'], 'research-synthesis-result')
        self.assertEqual(schema['version'], 'research-synthesis/2.0')
        self.assertTrue(schema['offline'])
        for key in schema['required_top_level']:
            self.assertIn(key, res)
        for key in ['status', 'claim_status', 'evidence_direction', 'strength_grade', 'gap_type', 'conflict_handling', 'feasibility', 'record_decision', 'claim_type']:
            self.assertIn(key, schema['enumerations'])
        rm = res['run_meta']
        self.assertTrue(rm['offline'])
        self.assertEqual(rm['network_calls'], 0)
        self.assertTrue(rm['deterministic'])
        self.assertTrue(rm['stdlib_only'])
        self.assertIs(rm['fabricated_sources'], False)
        proto = res['protocol']
        self.assertTrue(proto['prospective'])
        self.assertEqual(len(proto['required_sections']), 8)
        self.assertEqual(len(res['review']['method_comparison']), 4)
        self.assertEqual(len(res['review']['themes']), 5)
        self.assertGreaterEqual(len(res['review']['sections']), 8)
        self.assertTrue(all(s['present'] for s in res['review']['sections']))
        self.assertTrue(res['review']['required_sections_coverage'])
        self.assertTrue(all(res['review']['required_sections_coverage'].values()))
        self.assertEqual(len(res['review']['research_agenda']), 3)
        self.assertTrue(res['review']['narrative'])
        self.assertEqual(res['review']['consensus_and_disagreement']['handling'] if 'handling' in res['review']['consensus_and_disagreement'] else 'both_presented_unresolved', 'both_presented_unresolved')
        src_text = {}
        for s in case['sources']:
            if s.get('text'):
                src_text[s['id']] = s['text']
        ev_by_id = {e['evidence_id']: e for e in res['evidence_matrix']['evidence']}
        for cl in res['synthesis']['claims']:
            self.assertIn(cl['status'], schema['enumerations']['claim_status'])
            self.assertIn(cl['evidence_strength'], schema['enumerations']['strength_grade'])
            self.assertIn(cl['claim_type'], schema['enumerations']['claim_type'])
            self.assertTrue(cl['statement'] and cl['strength_basis'])
            self.assertEqual(len(cl['citations']), len(cl['evidence_ids']))
            for cit in cl['citations']:
                e = ev_by_id[cit['evidence_id']]
                self.assertTrue(cit['span_verified'])
                self.assertEqual(cit['quote'], e['quote'])
                self.assertEqual((cit['char_start'], cit['char_end']), (e['char_start'], e['char_end']))
                txt = src_text[cit['orig_id']]
                self.assertEqual(txt[cit['char_start']:cit['char_end']], cit['quote'])
                self.assertTrue(cit['locator'])
        ec = res['synthesis']['epistemic_breakdown']
        self.assertEqual(ec['material_fact'] + ec['inference'] + ec['insufficient'], len(res['synthesis']['claims']))
        self.assertIn('cannot_determine', res['uncertainty'])
        self.assertIn('source_unavailable', {x['type'] for x in res['uncertainty']['cannot_determine']})


class TestIngestAndTamper(Base):
    def test_ingest_cli_and_pipeline(self):
        ing = self.tmp / 'ing'
        ing.mkdir()
        base_case = {'case_id': 'ING-ORIG', 'question': 'Does intermittent fasting improve HbA1c compared with control?',
                     'output_contract': {'summary': 'string'}}
        (ing / 'case.json').write_text(json.dumps(base_case), encoding='utf8')
        (ing / 'a.txt').write_text('In a synthetic 2021 trial, intermittent fasting reduced HbA1c compared with control (mean difference -0.3%, 95% CI -0.5 to -0.1; n = 80).', encoding='utf8')
        (ing / 'b.jsonl').write_text(json.dumps({'id': 'L1', 'year': 2022, 'title': 'Synthetic negative trial (fictional)',
                                                  'text': 'Intermittent fasting showed no significant difference in HbA1c versus control (p = 0.50).'}) + '\n', encoding='utf8')
        (ing / 'c.pdf').write_bytes(b'%PDF-1.4\nfictional placeholder\n')
        (ing / 'empty.txt').write_text('   \n', encoding='utf8')
        (ing / 'notes.bin').write_bytes(b'\x00\x01')
        out_case = self.tmp / 'ingested_case.json'
        r = run_cli('ingest', ing, out_case, '--case-id', 'ING-OVR')
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn('pdf_placeholders=1', r.stdout)
        self.assertIn('records_added=3', r.stdout)
        self.assertIn('skipped=2', r.stdout)
        case = load(out_case)
        self.assertEqual(case['case_id'], 'ING-OVR')
        self.assertEqual([s['id'] for s in case['sources']], ['F1', 'L1', 'P1'])
        pdf_src = case['sources'][2]
        self.assertEqual(pdf_src['status'], 'error')
        self.assertEqual(pdf_src['error'], 'pdf_text_not_extracted')
        self.assertIn('PDF', pdf_src['note'])
        self.assertEqual(case['_ingest']['pdf_placeholders'], 1)
        self.assertEqual({s['file'] for s in case['_ingest']['skipped']}, {'empty.txt', 'notes.bin'})
        out_res = self.tmp / 'ingested_result.json'
        r2 = run_cli('run', out_case, out_res)
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        res = load(out_res)
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        self.assertEqual(res['run_meta']['ingest']['pdf_placeholders'], 1)
        failed = res['evidence_matrix']['failed']
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]['orig_id'], 'P1')
        self.assertEqual(failed[0]['reason'], 'pdf_text_not_extracted')
        self.assertGreaterEqual(len(res['evidence_matrix']['evidence']), 2)
        self.assertTrue(all(e['span_verified'] for e in res['evidence_matrix']['evidence']))
        self.assertTrue(any('ingested' in str(c.get('note', '')) for c in res['changes']))
        self.assertEqual(len(res['conflicts']), 1)
        self.assertEqual(res['conflicts'][0]['metric_family'], 'hba1c')
        self.assertEqual(res['conflicts'][0]['handling'], 'both_presented_unresolved')
        copy_out = self.tmp / 'copy_case.json'
        r3 = run_cli('ingest', ing / 'case.json', copy_out)
        self.assertEqual(r3.returncode, 0, r3.stderr + r3.stdout)
        self.assertIn('files=0', r3.stdout)
        self.assertEqual(load(copy_out), base_case)
        r4 = run_cli('ingest', self.tmp / 'missing_input', self.tmp / 'x.json')
        self.assertEqual(r4.returncode, 1)
        self.assertIn('ingest input not found', r4.stderr)

    def test_cwd_independent_cli(self):
        r = subprocess.run([sys.executable, '-B', str(SYNTH), 'inspect', str(SYNTHETIC)],
                           cwd=str(self.tmp), capture_output=True, text=True, encoding='utf8', timeout=90)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('case_id=SYN-RS-001', r.stdout)
        self.assertIn('failed_sources=1', r.stdout)
        out = self.tmp / 'cwd_run.json'
        r2 = subprocess.run([sys.executable, '-B', str(SYNTH), 'run', str(SYNTHETIC), str(out)],
                            cwd=str(self.tmp), capture_output=True, text=True, encoding='utf8', timeout=90)
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        self.assertIn('verify_ok=True', r2.stdout)
        self.assertTrue(load(out)['verification']['ok'])

    def test_verify_allow_empty_question_cli(self):
        case = self.write_json('noq_cli.json', {'case_id': 'NOQ-CLI', 'sources': []})
        out = self.tmp / 'noq_cli_out.json'
        r = run_cli('run', case, out)
        self.assertEqual(r.returncode, 1)
        self.assertIn('research question is missing', r.stderr)
        self.assertFalse(out.exists())
        r2 = run_cli('run', case, out, '--allow-empty-question')
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        r3 = run_cli('verify', out, '--case', case)
        self.assertEqual(r3.returncode, 1)
        self.assertIn('research question is missing', r3.stderr + r3.stdout)
        r4 = run_cli('verify', out, '--case', case, '--allow-empty-question')
        self.assertEqual(r4.returncode, 0, r4.stderr + r4.stdout)
        self.assertIn('verify_ok=True', r4.stdout)

    def test_v2_tamper_matrix(self):
        out = self.tmp / 'base_protocol.json'
        r = run_cli('run', PROTOCOL, out)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        base = load(out)

        def mut_ci(x):
            x['conflicts'][0]['quantitative_comparison']['any_ci_disjoint'] = False

        def mut_acc(x):
            x['evidence_matrix']['accounting']['included'] = 6

        def mut_prisma(x):
            x['protocol']['prisma_counts']['records_included'] = 8

        def mut_prop(x):
            x['bounded_proposal']['recommended_id'] = 'P2'

        def mut_theme(x):
            x['review']['themes'][0]['summary'] = 'tampered summary'

        def mut_schema(x):
            x['schema']['version'] = '0.0'

        def mut_stored(x):
            x['verification']['ok'] = False

        def mut_backlink(x):
            x['evidence_matrix']['evidence'][0]['used_in_claim_ids'] = []

        def mut_cite(x):
            x['synthesis']['claims'][0]['citations'][0]['quote'] = 'tampered quote'

        def mut_gap(x):
            x['gaps'][0]['counts']['evidence_rows'] = 99

        def mut_proto_flag(x):
            x['protocol']['prospective'] = False

        def mut_trend(x):
            x['trend']['series'][0]['included_sources'] = 3

        mutations = [
            ('ci', mut_ci, 'any_ci_disjoint'),
            ('accounting', mut_acc, 'accounting'),
            ('prisma', mut_prisma, 'prisma'),
            ('proposal', mut_prop, 'recommended_id'),
            ('theme', mut_theme, 'review: theme'),
            ('schema', mut_schema, 'schema: version mismatch'),
            ('stored', mut_stored, 'stored ok flag'),
            ('backlink', mut_backlink, 'backlink'),
            ('citation', mut_cite, 'quote does not match'),
            ('gap', mut_gap, 'counts mismatch'),
            ('prospective', mut_proto_flag, 'prospective flag'),
            ('trend', mut_trend, 'trend:'),
        ]
        for name, fn, expected in mutations:
            res = json.loads(json.dumps(base))
            fn(res)
            bad = self.write_json('tamper_' + name + '.json', res)
            rr = run_cli('verify', bad, '--case', PROTOCOL)
            self.assertEqual(rr.returncode, 1, name + ' was not rejected')
            self.assertIn(expected, rr.stdout + rr.stderr, name + ' missing expected error')


class TestV2Units(Base):
    def _core(self):
        spec = importlib.util.spec_from_file_location('rs_core_for_test_v2', SCRIPTS / 'synth_core.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_generic_family_and_constraint_units(self):
        core = self._core()
        m = core.extract_metrics('Plasma treatment improved coating adhesion compared with untreated surfaces (mean difference 0.8 N/mm, 95% CI 0.4 to 1.2; n = 30).')
        self.assertEqual(m['metric'], 'mean_diff')
        self.assertEqual(m['metric_family'], 'coating_adhesion')
        self.assertEqual(m['direction'], 'supports')
        self.assertEqual((m['ci_low'], m['ci_high'], m['sample_size']), (0.4, 1.2, 30))
        m2 = core.extract_metrics('Plasma treatment improved coating adhesion compared with untreated surfaces, but the trial showed no significant difference (mean difference 0.05 N/mm, 95% CI -0.2 to 0.3; n = 28).')
        self.assertEqual(m2['metric_family'], 'coating_adhesion')
        self.assertEqual(m2['direction'], 'contradicts')
        self.assertEqual((m2['ci_low'], m2['ci_high']), (-0.2, 0.3))
        cs = core.normalize_constraints([
            {'id': 'C1', 'description': 'must be ready soon'},
            {'id': 'C2', 'field': 'safety', 'op': 'eq', 'value': 'acceptable'},
            {'id': 'C3', 'field': 'budget_usd', 'op': 'le', 'value': 300000, 'unit': 'USD'},
        ])
        self.assertEqual([c['constraint_id'] for c in cs], ['C1', 'C2', 'C3'])
        self.assertEqual([c['evaluable'] for c in cs], [False, True, True])
        self.assertEqual(cs[0]['canonical_field'], 'unparsed_constraint')
        self.assertEqual(cs[1]['canonical_field'], 'safety')
        self.assertEqual(cs[2]['canonical_field'], 'budget_usd')
        self.assertEqual(cs[2]['op'], 'le')
        self.assertEqual(cs[2]['value'], 300000.0)
        shorthand = core.normalize_constraints({'max_budget_usd': 300000})
        self.assertEqual(len(shorthand), 1)
        self.assertEqual(shorthand[0]['canonical_field'], 'budget_usd')
        self.assertEqual(shorthand[0]['op'], 'le')
        self.assertTrue(shorthand[0]['evaluable'])
        self.assertEqual(shorthand[0]['value'], 300000.0)


class TestV6Guards(Base):
    def _core(self):
        spec = importlib.util.spec_from_file_location('rs_core_for_test_v6', SCRIPTS / 'synth_core.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def _big_case(self, nsrc=6, nsub=5):
        sources = []
        for i in range(1, nsrc + 1):
            sents = [f'Trial {i} enrolled adults with type 2 diabetes to compare drug X with placebo during year {2014 + (i % 7)}.']
            for j in range(1, nsub + 1):
                sents.append(f'In trial {i} subgroup {j}, drug X reduced HbA1c compared with placebo '
                             f'(mean difference -0.{j}%, 95% CI -0.{j}5 to -0.{j}1; n = {100 + i * 10 + j}).')
                sents.append(f'In trial {i} subgroup {j} the control arm showed no significant difference in HbA1c '
                             f'(p = 0.{j + 20}), limiting the safety and boundary evidence.')
                sents.append(f'Subgroup {j} of trial {i} reported limitations and future research needs for drug X '
                             f'mechanism, adherence and long-term safety.')
            sources.append({'id': f'R{i}', 'title': f'Synthetic trial {i} on drug X', 'year': 2014 + (i % 7),
                            'study_design': 'RCT', 'population': f'adult cohort {i}', 'text': ' '.join(sents)})
        return {'case_id': 'BIG-RS-1',
                'question': 'Does drug X reduce HbA1c compared with placebo in adults with type 2 diabetes? 2014-2020',
                'sources': sources, 'output_contract': {'summary': 'string'}}

    def test_assets_pretty_budget_untruncated(self):
        nl = chr(10)
        for name, case in (('synthetic', SYNTHETIC), ('variant', VARIANT), ('empty', EMPTY), ('protocol', PROTOCOL)):
            out = self.tmp / (name + '.json')
            r = run_cli('run', case, out)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            raw = out.read_bytes()
            text = raw.decode('utf8')
            res = json.loads(text)
            self.assertTrue(res['verification']['ok'], res['verification']['errors'])
            ob = res['output_budget']
            self.assertEqual(ob['limit_bytes'], 700000)
            self.assertFalse(ob['truncated'], name)
            self.assertEqual(ob['steps'], [], name)
            self.assertTrue(ob['limit_met'], name)
            self.assertEqual(ob['final_bytes'], len(raw), name)
            self.assertLess(len(raw), 700000, name)
            self.assertTrue(text.startswith('{' + nl + '  "case_id": '), name)
            self.assertTrue(text.endswith('}' + nl), name)
            ev = res['evidence_matrix']['evidence']
            by_id = {e['evidence_id']: e for e in ev}
            self.assertTrue(all(not e.get('quote_truncated') for e in ev), name)
            for e in ev:
                self.assertEqual(e.get('dimensions'), e.get('sub_question_ids'), name)
            self.assertEqual(res['review'].get('abstract'), res['review'].get('narrative'), name)
            self.assertIn('consensus', res['review'], name)
            self.assertIn('disagreement', res['review'], name)
            for cl in res['synthesis']['claims']:
                for cit in cl['citations']:
                    self.assertEqual(cit['quote'], by_id[cit['evidence_id']]['quote'], name)
                    self.assertTrue(cit.get('span_verified'), name)
            self.assertEqual(len(r.stdout.strip().splitlines()), 1, name)
            self.assertIn('verify_ok=True', r.stdout)
            self.assertIn('status=' + res['status'], r.stdout)

    def test_big_case_default_untruncated_and_tight_trim_keeps_quotes(self):
        case = self._big_case()
        case_path = self.write_json('big_case.json', case)
        out = self.tmp / 'big_out.json'
        r = run_cli('run', case_path, out, timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        raw = out.read_bytes()
        res = json.loads(raw.decode('utf8'))
        ob = res['output_budget']
        self.assertEqual(ob['limit_bytes'], 700000)
        self.assertFalse(ob['truncated'])
        self.assertEqual(ob['steps'], [])
        self.assertTrue(ob['limit_met'])
        self.assertEqual(ob['final_bytes'], len(raw))
        self.assertLessEqual(len(raw), 700000)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'][:3])
        ev = res['evidence_matrix']['evidence']
        self.assertGreaterEqual(len(ev), 60)
        eby = {e['evidence_id']: e for e in ev}
        for cl in res['synthesis']['claims']:
            for cit in cl['citations']:
                self.assertEqual(cit['quote'], eby[cit['evidence_id']]['quote'])
        tight_case = dict(case)
        tight_case['config'] = {'output_budget': 200000}
        tight = self.write_json('big_tight_case.json', tight_case)
        out2 = self.tmp / 'big_tight.json'
        r2 = run_cli('run', tight, out2, timeout=180)
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        raw2 = out2.read_bytes()
        res2 = json.loads(raw2.decode('utf8'))
        ob2 = res2['output_budget']
        self.assertTrue(ob2['truncated'])
        self.assertEqual(ob2['limit_bytes'], 200000)
        self.assertEqual(ob2['final_bytes'], len(raw2))
        self.assertFalse(ob2['limit_met'])
        step_names = [st['step'] for st in ob2['steps']]
        self.assertIn('shorten_free_text', step_names)
        self.assertTrue(any(n.startswith('slim_') for n in step_names))
        self.assertNotIn('quote_limit', step_names)
        self.assertNotIn('slim_citations_deep', step_names)
        self.assertLess(len(raw2), len(raw))
        ev2 = res2['evidence_matrix']['evidence']
        self.assertTrue(ev2)
        self.assertTrue(all(not e.get('quote_truncated') for e in ev2))
        eby2 = {e['evidence_id']: e for e in ev2}
        cits2 = [c for cl in res2['synthesis']['claims'] for c in cl['citations']]
        self.assertTrue(cits2)
        for cit in cits2:
            self.assertIn('quote', cit)
            self.assertEqual(cit['quote'], eby2[cit['evidence_id']]['quote'])
            self.assertTrue(cit['span_verified'])
        self.assertTrue(res2['verification']['ok'], res2['verification']['errors'][:3])
        rv = run_cli('verify', out2, '--case', tight, timeout=180)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertIn('verify_ok=True', rv.stdout)
        tam = json.loads(raw2.decode('utf8'))
        tam['evidence_matrix']['evidence'][0]['quote'] = 'tampered prefix'
        bad = self.write_json('big_tampered.json', tam)
        rt = run_cli('verify', bad, '--case', tight, timeout=180)
        self.assertEqual(rt.returncode, 1)
        self.assertIn('quote does not match', rt.stdout + rt.stderr)

    def test_budget_override_and_floor(self):
        case = load(SYNTHETIC)
        case['config'] = {'output_budget': 45000}
        p = self.write_json('tight.json', case)
        out = self.tmp / 'tight_out.json'
        r = run_cli('run', p, out)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        ob = res['output_budget']
        self.assertEqual(ob['limit_bytes'], 45000)
        self.assertTrue(ob['truncated'])
        self.assertFalse(ob['limit_met'])
        self.assertEqual(ob['final_bytes'], out.stat().st_size)
        self.assertGreater(ob['final_bytes'], 45000)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'][:3])
        eby = {e['evidence_id']: e for e in res['evidence_matrix']['evidence']}
        for cl in res['synthesis']['claims']:
            for cit in cl['citations']:
                self.assertEqual(cit.get('quote'), eby[cit['evidence_id']].get('quote'))
        rv = run_cli('verify', out, '--case', p)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        core = self._core()
        res2 = core.run_case({'case_id': 'B1', 'question': 'Does drug X reduce HbA1c?',
                              'config': {'output_budget': 5000}, 'sources': []})
        self.assertEqual(res2['output_budget']['limit_bytes'], 700000)
        self.assertFalse(res2['output_budget']['truncated'])
        self.assertTrue(res2['output_budget']['limit_met'])

    def test_output_budget_contract_name_not_clobbered(self):
        case = load(SYNTHETIC)
        case['output_contract']['output_budget'] = 'must stay as contract value'
        p = self.write_json('ob_contract.json', case)
        out = self.tmp / 'ob_contract_out.json'
        r = run_cli('run', p, out)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertEqual(res['output_budget'], 'must stay as contract value')
        self.assertEqual(res['output_contract']['output_budget'], 'must stay as contract value')
        guard = res['output_guard']
        self.assertEqual(guard['limit_bytes'], 700000)
        self.assertFalse(guard['truncated'])
        self.assertTrue(guard['limit_met'])
        self.assertEqual(guard['final_bytes'], out.stat().st_size)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'][:3])
        rv = run_cli('verify', out, '--case', p)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

    def test_run_default_paths_and_env_override(self):
        out_env = self.tmp / 'env_out.json'
        env = {'RS_CASE': str(SYNTHETIC), 'RS_OUT': str(out_env)}
        r = run_cli('run', env=env)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertTrue(out_env.is_file())
        res_env = load(out_env)
        self.assertTrue(res_env['verification']['ok'], res_env['verification']['errors'][:3])
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertIn('verify_ok=True', r.stdout)
        out_direct = self.tmp / 'direct.json'
        r1 = run_cli('run', SYNTHETIC, out_direct)
        self.assertEqual(r1.returncode, 0, r1.stderr + r1.stdout)
        self.assertEqual(load(out_direct), res_env)
        out_one = self.tmp / 'one_arg.json'
        r2 = run_cli('run', SYNTHETIC, env={'RS_OUT': str(out_one)})
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        self.assertEqual(load(out_one), res_env)
        r3 = run_cli('run', env={'RS_CASE': str(self.tmp / 'missing_case.json'), 'RS_OUT': str(self.tmp / 'x.json')})
        self.assertEqual(r3.returncode, 1)
        r4 = run_cli()
        self.assertEqual(r4.returncode, 2)
        self.assertIn('usage', r4.stdout.lower())

    def test_emergency_fallback_honest_and_path_free(self):
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        spec = importlib.util.spec_from_file_location('rs_synth_for_test', SCRIPTS / 'synth.py')
        synth = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(synth)
        core = synth.core
        orig = core.run_case
        home_path = chr(47) + 'home' + chr(47) + 'alice' + chr(47) + 'data'
        drv = 'E' + ':' + chr(92) + 'secret' + chr(92) + 'x.py'

        def boom(*a, **k):
            raise RuntimeError('boom at ' + drv + ' and ' + home_path)

        core.run_case = boom
        try:
            out = self.tmp / 'emg.json'
            rc = synth.main(['synth.py', 'run', str(SYNTHETIC), str(out)])
        finally:
            core.run_case = orig
        self.assertEqual(rc, 1)
        self.assertTrue(out.is_file())
        res = load(out)
        self.assertEqual(res['status'], 'insufficient')
        self.assertFalse(res['verification']['ok'])
        self.assertIn('boom', res['error']['message'])
        self.assertNotIn('secret', res['error']['message'])
        self.assertNotIn(home_path, res['error']['message'])
        self.assertIn('<path>', res['error']['message'])
        self.assertEqual(res['output_contract'], load(SYNTHETIC)['output_contract'])
        self.assertEqual(res['executive_summary'], res['output_contract']['executive_summary'])
        self.assertIn('无法作答', res['synthesis']['summary'])
        text = out.read_text('utf8')
        self.assertNotIn(home_path, text)
        self.assertNotIn('secret', text)
        self.assertNotIn(chr(92) + 'secret', text)
        self.assertIn('<path>', text)
        self.assertEqual(res['output_budget']['steps'], [{'step': 'emergency_fallback'}])

    def test_compare_drops_embedded_results(self):
        out = self.tmp / 'cmp.json'
        r = run_cli('compare', SYNTHETIC, out)
        self.assertEqual(r.returncode, 0, r.stderr)
        cmp_ = load(out)
        self.assertNotIn('full_result', cmp_)
        self.assertNotIn('naive_result', cmp_)
        self.assertIn('full', cmp_)
        self.assertIn('naive', cmp_)
        self.assertLess(out.stat().st_size, 20000)

    def test_error_messages_truncated_and_safe_text(self):
        import contextlib
        import io
        core = self._core()
        home_path = chr(47) + 'home' + chr(47) + 'alice' + chr(47) + 'data'
        drv = 'E' + ':' + chr(92) + 'secret' + chr(92) + 'x.py'
        msg = core.safe_error_text(RuntimeError('boom at ' + drv + ' and ' + home_path + ' end'))
        self.assertIn('RuntimeError', msg)
        self.assertIn('<path>', msg)
        self.assertNotIn('secret', msg)
        self.assertNotIn(home_path, msg)
        self.assertIn('end', msg)
        long_msg = core.safe_error_text(ValueError('x' * 1000))
        self.assertLessEqual(len(long_msg), 320)
        self.assertTrue(long_msg.endswith(core.TRUNC_MARK))
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        spec = importlib.util.spec_from_file_location('rs_synth_for_test_err', SCRIPTS / 'synth.py')
        synth = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(synth)
        rc = synth.main(['synth.py', 'verify', str(self.tmp / 'nope.json'), '--case', str(SYNTHETIC)])
        self.assertEqual(rc, 1)
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc2 = synth._fail('y' * 900)
        self.assertEqual(rc2, 1)
        err = buf.getvalue()
        self.assertLess(len(err), 700)
        self.assertIn('[truncated]', err)



class TestDeliverableQuality(Base):
    def _core(self):
        spec = importlib.util.spec_from_file_location('rs_core_for_test_quality', SCRIPTS / 'synth_core.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_direct_answer_order_and_review_binding(self):
        r, out = self.run_case_file(SYNTHETIC)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        keys = list(res.keys())
        self.assertEqual(keys[0], 'case_id')
        self.assertLess(keys.index('synthesis'), keys.index('evidence_matrix'))
        self.assertLess(keys.index('synthesis'), keys.index('decomposition'))
        self.assertLess(keys.index('review'), keys.index('evidence_matrix'))
        self.assertLess(keys.index('conflicts'), keys.index('evidence_matrix'))
        da = res['synthesis']['direct_answer']
        self.assertIn('HbA1c', da['short_answer'])
        self.assertIn('CF-001', da['short_answer'])
        self.assertEqual(len(da['key_findings']), len(res['synthesis']['claims']))
        for kf, cl in zip(da['key_findings'], res['synthesis']['claims']):
            self.assertEqual(kf['claim_id'], cl['claim_id'])
            self.assertEqual(kf['evidence_ids'], cl['evidence_ids'])
            self.assertTrue(kf['finding'])
        cs = da['conflict_summary'][0]
        self.assertTrue(cs['supporting_sources'])
        self.assertTrue(cs['contradicting_sources'])
        self.assertEqual(cs['handling'], 'both_presented_unresolved')
        self.assertEqual(len(da['gap_summary']), len(res['gaps']))
        self.assertEqual(res['review']['executive_summary'], da['short_answer'])
        self.assertEqual(res['review']['abstract'], res['review']['narrative'])
        self.assertTrue(res['review']['narrative'].startswith(da['short_answer']))
        lines = r.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn('brief=', lines[0])
        self.assertIn('HbA1c', lines[0])

    def test_question_focus_and_entities(self):
        core = self._core()
        nc = core.normalize_case(load(PROTOCOL))
        feats = core.parse_features(nc)
        self.assertEqual(feats['outcomes'][:1], ['capacity'])
        self.assertEqual(feats['entities']['intervention'].lower(), 'manganese doping')
        self.assertEqual(feats['entities']['comparator'].lower(), 'undoped lifepo4')
        dec = core.decompose(nc, feats)
        self.assertEqual(dec['slots']['primary_outcome'], 'capacity')
        self.assertIn('manganese doping', dec['sub_questions'][0]['question'].lower())
        plan = core.plan_searches(nc, dec)
        joined = ' '.join(q['query'] for q in plan['queries']).lower()
        self.assertIn('manganese doping', joined)
        self.assertIn('undoped lifepo4', joined)
        sf = core.parse_features(core.normalize_case(load(SYNTHETIC)))
        self.assertEqual(sf['entities']['intervention'], '间歇性禁食')
        self.assertEqual(sf['entities']['comparator'], '持续热量限制')
        self.assertEqual(sf['entities']['population'], '成人2型糖尿病')
        sdec = core.decompose(core.normalize_case(load(SYNTHETIC)), sf)
        self.assertIn('间歇性禁食与持续热量限制', sdec['sub_questions'][0]['question'])
        var = core.run_case(load(VARIANT))
        self.assertIn('drug Q', var['search_plan']['queries'][0]['query'])

    def test_conflicting_claims_dimension_specific(self):
        core = self._core()
        res = core.run_case(load(SYNTHETIC))
        claims = {cl['claim_id']: cl for cl in res['synthesis']['claims']}
        c1, c3, c4 = claims['CL-001'], claims['CL-003'], claims['CL-004']
        self.assertEqual((c1['dimension'], c3['dimension'], c4['dimension']), ('scope', 'effect', 'conflict'))
        stmts = [c1['statement'], c3['statement'], c4['statement']]
        self.assertEqual(len(set(stmts)), 3)
        for text in stmts:
            self.assertIn('支持', text)
            self.assertIn('反对方', text)
        self.assertIn('CF-001', c4['statement'])
        self.assertIn('S1', c4['statement'])
        self.assertIn('S2', c4['statement'])
        var = core.run_case(load(VARIANT))
        v4 = [cl for cl in var['synthesis']['claims'] if cl['dimension'] == 'conflict'][0]['statement']
        self.assertIn('Supporting side', v4)
        self.assertNotIn('Supporting side: none', v4)
        self.assertIn('EV-001', v4)
        self.assertIn('CF-001', v4)

    def test_noeffect_patterns_and_budget_keeps_direct_answer(self):
        core = self._core()
        for phrase in ['no statistically significant', 'did not differ', '无明显差异', 'unchanged']:
            self.assertIn('noeffect', core.concepts_in(core.norm_text('Groups showed ' + phrase + ' in HbA1c.')))
        case = load(SYNTHETIC)
        case['config'] = {'output_budget': 45000}
        res = core.run_case(case)
        self.assertEqual(res['case_id'], 'SYN-RS-001')
        da = res['synthesis']['direct_answer']
        self.assertIn('HbA1c', da['short_answer'])
        self.assertEqual(len(da['key_findings']), 5)
        self.assertTrue(da['conflict_summary'][0]['supporting_sources'])
        self.assertTrue(da['conflict_summary'][0]['contradicting_sources'])
        self.assertEqual(res['executive_summary'], res['output_contract']['executive_summary'])
        self.assertTrue(res['verification']['ok'], res['verification']['errors'][:3])
        self.assertTrue(res['output_budget']['truncated'])

    def test_source_file_references_cli(self):
        tmp = self.tmp
        (tmp / 'a.txt').write_text('Intermittent fasting reduced HbA1c by -0.42% (95% CI -0.71 to -0.13) in adults with type 2 diabetes.\n\nAdherence declined over 6 months and limited long-term effect.', encoding='utf8')
        (tmp / 'b.html').write_text('<html><body><p>Continuous energy restriction showed mean difference 0.05 (95% CI -0.20 to 0.30) in HbA1c.</p><script>var x=1;</script></body></html>', encoding='utf8')
        (tmp / 'rows.jsonl').write_text('\n'.join([
            json.dumps({'id': 'l1', 'text': 'Intermittent fasting achieved HbA1c mean difference -0.40% (95% CI -0.60 to -0.20).'}),
            json.dumps({'id': 'l2', 'sentence': 'Adherence declined over 6 months in the fasting arm.'})]), encoding='utf8')
        (tmp / 'c.pdf').write_bytes(b'%PDF-1.4 minimal')
        abs_ref = chr(67) + ':' + chr(92) + 'secret' + chr(92) + 'x.txt'
        case = {'case_id': 'REF-1',
                'question': 'Does intermittent fasting reduce HbA1c compared with continuous energy restriction in adults with type 2 diabetes?',
                'sources': [{'id': 'A', 'title': 'Txt file', 'year': 2021, 'file': 'a.txt'},
                            {'id': 'B', 'title': 'Html file', 'year': 2022, 'path': 'b.html'},
                            {'id': 'J', 'title': 'Jsonl file', 'year': 2022, 'file': 'rows.jsonl'},
                            {'id': 'C', 'title': 'Pdf file', 'year': 2023, 'file': 'c.pdf'},
                            {'id': 'D', 'title': 'Missing', 'year': 2020, 'file': 'missing.txt'},
                            {'id': 'E', 'title': 'Abs', 'year': 2020, 'file': abs_ref},
                            {'id': 'F', 'title': 'Escape', 'year': 2020, 'file': '../' + 'outside.txt'}]}
        cp = self.write_json('ref_case.json', case)
        out = tmp / 'ref_out.json'
        r = run_cli('run', cp, out)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        res = load(out)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'][:3])
        ev = res['evidence_matrix']['evidence']
        self.assertGreaterEqual(len(ev), 4)
        files = {(e.get('locator') or {}).get('file') for e in ev}
        self.assertIn('a.txt', files)
        self.assertIn('b.html', files)
        self.assertIn('rows.jsonl', files)
        self.assertNotIn('<script>', json.dumps(ev, ensure_ascii=False))
        failed = {f['source_id']: f['reason'] for f in res['evidence_matrix']['failed']}
        self.assertEqual(failed.get('S4'), 'pdf_text_not_extracted')
        self.assertEqual(failed.get('S5'), 'referenced_file_not_found')
        self.assertEqual(failed.get('S6'), 'unsupported_file_reference')
        self.assertEqual(failed.get('S7'), 'unsupported_file_reference')
        text = out.read_text('utf8')
        self.assertNotIn(str(tmp), text)
        self.assertNotIn(str(tmp).replace('\\', '/'), text)
        self.assertNotIn('secret' + chr(92), text)
        rv = run_cli('verify', out, '--case', cp)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        core = self._core()
        res2 = core.run_case(case)
        self.assertEqual(res2['evidence_matrix']['failed'][0]['reason'], 'referenced_file_unresolved')

    def test_python38_syntax_and_docs_updated(self):
        import ast
        for name in ('synth.py', 'synth_core.py'):
            src = (SCRIPTS / name).read_text('utf8')
            ast.parse(src, feature_version=(3, 8))
        self.assertIn('from __future__ import annotations', (SCRIPTS / 'synth_core.py').read_text('utf8'))
        skill = (SKILL / 'SKILL.md').read_text('utf8')
        sub = (SKILL / 'SUBMISSION.md').read_text('utf8')
        self.assertIn('Python 3.8+', skill)
        self.assertIn('Python 3.8+', sub)
        self.assertNotIn('Python 3.10+', skill)
        self.assertNotIn('Python 3.10+', sub)
        self.assertIn('direct_answer', skill)
        self.assertIn('short_answer', skill)
        self.assertIn('direct_answer', sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        contract = (SKILL / 'references' / 'contract.md').read_text('utf8')
        self.assertIn('direct_answer', contract)
        rules = (SKILL / 'references' / 'rules.md').read_text('utf8')
        self.assertIn('file', rules.lower())
