'''Regression tests for the research-synthesis skill (stdlib unittest only).'''
import ast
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
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, '-B', str(SYNTH), *[str(a) for a in args]],
                          capture_output=True, text=True, encoding='utf8', timeout=timeout, env=e)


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
                    'scripts/synth_core.py', 'agents/openai.yaml', 'assets/synthetic_case.json', 'assets/variant_case.json',
                    'assets/empty_case.json', 'assets/protocol_case.json', 'references/rules.md', 'references/contract.md']:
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

    def test_python38_syntax_and_public_hygiene(self):
        for rel in ['scripts/synth.py', 'scripts/synth_core.py']:
            src = (SKILL / rel).read_text('utf8')
            ast.parse(src, feature_version=(3, 8))
            self.assertNotIn('removeprefix(', src)
            self.assertNotIn('removesuffix(', src)
        bslash = chr(92)
        banned = ['/mnt/' + 'e/', 'paid' + '-web', '/' + 'home/', '/' + 'users/', '.' + 'local/' + 'share/',
                  '@hot' + 'mail', '@out' + 'look', 'private' + ' key']
        pat = re.compile(r'(?i)' + '|'.join([re.escape(b) for b in banned] + [
            r'(?<![a-z])[a-z]:' + re.escape(bslash),
            re.escape(bslash) + 'Users' + re.escape(bslash),
            re.escape(bslash) + 'document' + re.escape(bslash),
            r'[a-z0-9_+-]+' + '@' + r'[\w-]+\.[a-z]{2,}',
            r'(?:TOKEN|PASSWORD)' + r'\s*=\s*\S',
        ]))
        for f in SKILL.rglob('*'):
            if f.is_file():
                txt = f.read_text('utf8')
                self.assertIsNone(pat.search(txt), str(f.relative_to(SKILL)))

    def test_docs_consistency(self):
        skill_md = (SKILL / 'SKILL.md').read_text('utf8')
        for token in ['Python 3.8+', '/input/case.json', '/app/output/result.json', 'RS_CASE', 'RS_OUT',
                      '去重', 'fallback', 'verify']:
            self.assertIn(token, skill_md, token)
        sub = (SKILL / 'SUBMISSION.md').read_text('utf8')
        for token in ['自造样例，不代表官方评分', 'Python 3.8+', 'duplicate_records', 'fallback']:
            self.assertIn(token, sub, token)
        contract = (SKILL / 'references' / 'contract.md').read_text('utf8')
        for token in ['duplicate_records', 'DUP', 'source.dedup', 'fallback']:
            self.assertIn(token, contract, token)
        rules = (SKILL / 'references' / 'rules.md').read_text('utf8')
        for token in ['去重', 'metric_family', '置信区间']:
            self.assertIn(token, rules, token)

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
        self.assertEqual(res['uncertainty']['duplicate_records'], [])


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
        self.assertIn('duplicate_records=0', r.stdout)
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
        self.assertNotIn('error', res)
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        self.assertEqual(res['uncertainty']['duplicate_records'], [])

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
        self.assertEqual(plan['budget']['max_candidates'], 120)
        self.assertIn('120', sqs[0]['stop_condition'])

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


class TestDuplicatesAndGenericFamilies(Base):
    def _run_protocol(self):
        r, out = self.run_case_file(PROTOCOL)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return load(out), out

    def test_duplicate_record_is_deduplicated_everywhere(self):
        res, out = self._run_protocol()
        dups = res['uncertainty']['duplicate_records']
        self.assertEqual(len(dups), 1)
        d = dups[0]
        self.assertEqual((d['source_id'], d['orig_id'], d['duplicate_of'], d['duplicate_of_orig_id']),
                         ('S9', 'R9', 'S1', 'R1'))
        self.assertEqual(d['matched_on'], 'doi')
        excluded = {x['source_id']: x for x in res['evidence_matrix']['excluded']}
        self.assertIn('S9', excluded)
        self.assertEqual([r['rule_id'] for r in excluded['S9']['reasons']], ['DUP'])
        self.assertIn('S1', excluded['S9']['reasons'][0]['reason'])
        self.assertIn('S7', excluded)
        self.assertIn('EXC1', [r['rule_id'] for r in excluded['S7']['reasons']])
        evs = res['evidence_matrix']['evidence']
        self.assertFalse(any(e['source_id'] == 'S9' for e in evs))
        self.assertFalse(any(str(e['segment_id']).startswith('S9') for e in evs))
        steps = res['tool_ledger']['steps']
        dedup_steps = [s for s in steps if s['tool'] == 'source.dedup']
        self.assertEqual(len(dedup_steps), 1)
        self.assertEqual(dedup_steps[0]['inputs']['source_id'], 'S9')
        self.assertEqual(dedup_steps[0]['outputs']['duplicate_of'], 'S1')
        screen_steps = [s for s in steps if s['tool'] == 'source.screen']
        self.assertEqual([s['inputs']['source_id'] for s in screen_steps], ['S7'])
        load_step = steps[0]
        self.assertEqual(load_step['outputs']['sources_total'], 10)
        self.assertEqual(load_step['outputs']['usable_sources'], 8)
        self.assertEqual(load_step['outputs']['failed_sources'], 1)
        self.assertEqual(load_step['outputs']['duplicate_records'], 1)
        self.assertTrue(any('duplicate of S1' in c['note'] for c in res['changes']))
        self.assertTrue(any(l['type'] == 'duplicate_records_removed' for l in res['uncertainty']['limitations']))
        self.assertIn('1 条重复记录已去重', res['synthesis']['summary'])
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        r = run_cli('verify', out, '--case', PROTOCOL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_inspect_reports_duplicates(self):
        r = run_cli('inspect', PROTOCOL)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('usable_sources=8', r.stdout)
        self.assertIn('failed_sources=1', r.stdout)
        self.assertIn('duplicate_records=1', r.stdout)
        self.assertIn('S9 DUPLICATE of S1 matched_on=doi', r.stdout)
        self.assertIn('S8 FAILED', r.stdout)

    def test_generic_metric_family_and_conflict(self):
        res, _ = self._run_protocol()
        evs = res['evidence_matrix']['evidence']
        caps = [e for e in evs if e['metric_family'] == 'capability']
        self.assertGreaterEqual(len(caps), 6)
        self.assertEqual({e['direction'] for e in caps}, {'supports', 'contradicts'})
        conflicts = res['conflicts']
        self.assertEqual(len(conflicts), 1)
        c = conflicts[0]
        self.assertEqual(c['metric_family'], 'capability')
        self.assertIn('both_presented_unresolved', c['handling'])
        sup_srcs = {e['source_id'] for e in evs if e['evidence_id'] in c['supporting']}
        con_srcs = {e['source_id'] for e in evs if e['evidence_id'] in c['contradicting']}
        self.assertEqual(sup_srcs, {'S1', 'S3', 'S5'})
        self.assertEqual(con_srcs, {'S2', 'S6', 'S10'})
        by_sq = {cl['sub_question_id']: cl for cl in res['synthesis']['claims']}
        self.assertEqual(by_sq['SQ1']['status'], 'conflicting')
        self.assertEqual(by_sq['SQ1']['conflict_ids'], [c['conflict_id']])
        self.assertEqual(by_sq['SQ3']['status'], 'insufficient_evidence')
        self.assertIn('retrieval_gap', {g['type'] for g in res['gaps']})
        failed = res['uncertainty']['failed_sources']
        self.assertEqual([f['source_id'] for f in failed], ['S8'])
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['pilot_recommendation_note'], None)
        self.assertEqual(res['uncertainty']['missing_contract_fields'], ['pilot_recommendation_note'])

    def test_duplicate_and_excluded_citation_tamper_is_detected(self):
        res, out = self._run_protocol()
        base = next(e for e in res['evidence_matrix']['evidence'] if e['source_id'] == 'S1')
        fake = dict(base)
        fake.update({'evidence_id': 'EV-900', 'source_id': 'S9', 'orig_id': 'R9', 'segment_id': 'S9P1'})
        res['evidence_matrix']['evidence'].append(fake)
        bad = self.write_json('dup_cite.json', res)
        r = run_cli('verify', bad, '--case', PROTOCOL)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('cites duplicate record S9 of S1', r.stdout)
        r0, out2 = self.run_case_file(SYNTHETIC)
        self.assertEqual(r0.returncode, 0, r0.stderr)
        syn = load(out2)
        case = load(SYNTHETIC)
        s4 = next(s for s in case['sources'] if s['id'] == 'S4')
        ev = next(e for e in syn['evidence_matrix']['evidence'] if e['source_id'] == 'S1')
        row = dict(ev)
        quote = s4['text'][:80]
        row.update({'evidence_id': 'EV-900', 'source_id': 'S4', 'orig_id': 'S4', 'segment_id': 'S4P1',
                    'quote': quote, 'char_start': 0, 'char_end': len(quote),
                    'locator': dict(ev['locator'], char_start=0, char_end=len(quote))})
        syn['evidence_matrix']['evidence'].append(row)
        bad2 = self.write_json('excl_cite.json', syn)
        r2 = run_cli('verify', bad2, '--case', SYNTHETIC)
        self.assertEqual(r2.returncode, 1, r2.stdout)
        self.assertIn('evidence cites excluded source S4', r2.stdout)

    def test_dedup_unit_matches_doi_title_text(self):
        core = self._core()
        base = {'source_id': 'S1', 'orig_id': 'A', 'title': 'Manganese doping in LiFePO4 cells', 'year': 2020,
                'meta': {'doi': 'https://doi.org/10.5555/ABC.1'}, 'segments': [{'segment_id': 'S1P1', 'text': 'x' * 200}]}
        by_doi = dict(base, source_id='S2', orig_id='B', title='Other title here', meta={'doi': '10.5555/abc.1'},
                      segments=[{'segment_id': 'S2P1', 'text': 'y' * 200}])
        by_title = dict(base, source_id='S3', orig_id='C', meta={}, title='Manganese doping in LiFePO4 cells!', year='2020',
                        segments=[{'segment_id': 'S3P1', 'text': 'z' * 200}])
        by_text = dict(base, source_id='S4', orig_id='D', title='Different title for same text', year=2021, meta={},
                       segments=[{'segment_id': 'S4P1', 'text': chr(10) + ' ' + 'X' * 200 + ' ' + chr(10)}])
        unique = dict(base, source_id='S5', orig_id='E', title='Another study of cathodes', year=2022, meta={'pmid': '998'},
                      segments=[{'segment_id': 'S5P1', 'text': 'w' * 200}])
        kept, dups = core.deduplicate_sources([base, by_doi, by_title, by_text, unique])
        self.assertEqual([s['source_id'] for s in kept], ['S1', 'S5'])
        self.assertEqual([(d['source_id'], d['duplicate_of'], d['matched_on']) for d in dups],
                         [('S2', 'S1', 'doi'), ('S3', 'S1', 'title'), ('S4', 'S1', 'text')])
        self.assertEqual(dups[2]['segment_ids'], ['S4P1'])

    def _core(self):
        spec = importlib.util.spec_from_file_location('rs_core_for_test', SCRIPTS / 'synth_core.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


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

    def test_fallback_result_is_flagged_by_verify(self):
        case = self.write_json('noq.json', {'case_id': 'NOQ', 'question': '', 'sources': []})
        out = self.tmp / 'noq-out.json'
        r = run_cli('run', case, out)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = load(out)
        self.assertEqual(res['status'], 'insufficient')
        self.assertFalse(res['verification']['ok'])
        r2 = run_cli('verify', out, '--case', case)
        self.assertEqual(r2.returncode, 1, r2.stdout)
        self.assertIn('records a run error', r2.stdout)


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

    def test_missing_question_writes_honest_fallback(self):
        contract = {'summary': 'string', 'required_fields': ['summary', 'note']}
        case = self.write_json('noq.json', {'case_id': 'NOQ', 'output_contract': contract, 'sources': [
            {'id': 'a', 'text': 'Drug Q improved remission (risk ratio 1.8, 95% CI 1.2 to 2.7; n = 200).'}]})
        out = self.tmp / 'noq-out.json'
        r = run_cli('run', case, out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('research question is missing', r.stderr)
        self.assertIn('fallback=True', r.stdout)
        res = load(out)
        self.assertEqual(res['case_id'], 'NOQ')
        self.assertEqual(res['status'], 'insufficient')
        self.assertEqual(res['error']['type'], 'SynthError')
        self.assertIn('research question is missing', res['error']['message'])
        self.assertEqual(res['output_contract'], contract)
        self.assertEqual(res['summary'], 'string')
        self.assertIsNone(res['note'])
        self.assertEqual(res['uncertainty']['missing_contract_fields'], ['note'])
        self.assertEqual(res['evidence_matrix']['evidence'], [])
        self.assertEqual(res['synthesis']['claims'], [])
        self.assertFalse(res['verification']['ok'])
        self.assertEqual(res['tool_ledger']['steps'][0]['status'], 'failed')
        self.assertEqual(res['uncertainty']['cannot_determine'][0]['type'], 'processing_error')
        rv = run_cli('verify', out, '--case', case)
        self.assertEqual(rv.returncode, 1, rv.stdout)
        self.assertIn('records a run error', rv.stdout)
        out2 = self.tmp / 'noq-full.json'
        r2 = run_cli('run', case, out2, '--allow-empty-question')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        res2 = load(out2)
        self.assertNotIn('error', res2)
        self.assertTrue(any('placeholder' in a for a in res2['uncertainty']['assumptions']))
        self.assertTrue(res2['verification']['ok'], res2['verification']['errors'])

    def test_bad_inputs_write_fallback_and_usage_errors(self):
        bad = self.tmp / 'bad.json'
        bad.write_text('{not: json', encoding='utf8')
        out = self.tmp / 'x.json'
        r = run_cli('run', bad, out)
        self.assertEqual(r.returncode, 0)
        self.assertIn('not valid JSON', r.stderr)
        self.assertIn('fallback=True', r.stdout)
        res = load(out)
        self.assertEqual(res['case_id'], 'bad')
        self.assertEqual(res['status'], 'insufficient')
        self.assertEqual(res['error']['type'], 'SynthError')
        self.assertIn('not valid JSON', res['error']['message'])
        self.assertEqual(res['output_contract'], {})
        for k in ['decomposition', 'search_plan', 'tool_ledger', 'evidence_matrix', 'conflicts', 'synthesis',
                  'gaps', 'uncertainty', 'verification', 'changes', 'research_question']:
            self.assertIn(k, res)
        self.assertEqual(res['research_question']['text'], '')
        out_m = self.tmp / 'm.json'
        r = run_cli('run', self.tmp / 'missing.json', out_m)
        self.assertEqual(r.returncode, 0)
        self.assertIn('not found', r.stderr)
        resm = load(out_m)
        self.assertEqual(resm['case_id'], 'missing')
        self.assertIn('not found', resm['error']['message'])
        binf = self.tmp / 'bin.json'
        binf.write_bytes(b'\xff\xfe\x00bad')
        out_b = self.tmp / 'b.json'
        r = run_cli('run', binf, out_b)
        self.assertEqual(r.returncode, 0)
        self.assertIn('not valid UTF-8', r.stderr)
        self.assertIn('not valid UTF-8', load(out_b)['error']['message'])
        arr = self.write_json('arr.json', [1, 2, 3])
        out_a = self.tmp / 'a.json'
        r = run_cli('run', arr, out_a)
        self.assertEqual(r.returncode, 0)
        self.assertIn('must be a JSON object', r.stderr)
        self.assertEqual(load(out_a)['case_id'], 'arr')
        self.assertIn('must be a JSON object', load(out_a)['error']['message'])
        r = run_cli('verify', SYNTHETIC)
        self.assertEqual(r.returncode, 2)
        self.assertIn('--case', r.stderr)
        r = run_cli('frobnicate')
        self.assertEqual(r.returncode, 2)
        self.assertIn('unknown command', r.stderr)
        r = run_cli()
        self.assertEqual(r.returncode, 2)
        self.assertIn('usage:', r.stdout)
        r = run_cli('run', bad, out, 'extra.json')
        self.assertEqual(r.returncode, 2)
        r = run_cli('run', '--bogus', bad, out)
        self.assertEqual(r.returncode, 2)
        r = run_cli('inspect', bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn('not valid JSON', r.stderr)
        r = run_cli('inspect', self.tmp / 'missing.json')
        self.assertEqual(r.returncode, 1)
        self.assertIn('not found', r.stderr)

    def test_fallback_override_and_determinism(self):
        bad = self.tmp / 'bad.json'
        bad.write_text('{"case_id": 7, "question": ', encoding='utf8')
        o1 = self.tmp / 'f1.json'
        o2 = self.tmp / 'f2.json'
        r1 = run_cli('run', bad, o1, '--case-id', 'OVR-1')
        r2 = run_cli('run', bad, o2, '--case-id', 'OVR-1')
        self.assertEqual((r1.returncode, r2.returncode), (0, 0))
        self.assertEqual(o1.read_bytes(), o2.read_bytes())
        res = load(o1)
        self.assertEqual(res['case_id'], 'OVR-1')
        self.assertTrue(any('overridden' in c['note'] for c in res['changes']))

    def test_run_defaults_and_env_overrides(self):
        out = self.tmp / 'default-out.json'
        r = run_cli('run', env={'RS_CASE': str(SYNTHETIC), 'RS_OUT': str(out)})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = load(out)
        self.assertEqual(res['case_id'], 'SYN-RS-001')
        self.assertTrue(res['verification']['ok'], res['verification']['errors'])
        self.assertNotIn('error', res)
        self.assertNotIn('fallback=True', r.stdout)
        out2 = self.tmp / 'one-arg.json'
        r2 = run_cli('run', SYNTHETIC, env={'RS_OUT': str(out2)})
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        self.assertEqual(load(out2)['case_id'], 'SYN-RS-001')
        out3 = self.tmp / 'env-case.json'
        r3 = run_cli('run', self.tmp / 'does-not-exist.json', env={'RS_OUT': str(out3)})
        self.assertEqual(r3.returncode, 0, r3.stderr + r3.stdout)
        self.assertEqual(load(out3)['error']['type'], 'SynthError')
        rh = run_cli('--help')
        self.assertEqual(rh.returncode, 0)
        self.assertIn('/input/case.json', rh.stdout)
        self.assertIn('/app/output/result.json', rh.stdout)
        self.assertIn('RS_CASE', rh.stdout)
        self.assertIn('RS_OUT', rh.stdout)
        self.assertIn('fallback skeleton', rh.stdout)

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

    def test_extract_metrics_known_families_unit(self):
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
        m4 = core.extract_metrics('Intermittent fasting reduced HbA1c (mean difference -0.10%, 95% CI -0.30 to 0.10; n = 60).')
        self.assertEqual(m4['metric_family'], 'hba1c')
        self.assertEqual(m4['direction'], 'contradicts')
        m5 = core.extract_metrics('HbA1c declined over 12 weeks of intermittent fasting.')
        self.assertEqual(m5['direction'], 'supports')
        m6 = core.extract_metrics('Treatment T was associated with mortality (risk ratio 0.62, 95% CI 0.45 to 0.85).')
        self.assertEqual((m6['metric_family'], m6['metric'], m6['direction']), ('mortality', 'ratio', 'supports'))
        self.assertEqual(core.split_sentences('A value 0.42 is fine. Next one!')[0][2], 'A value 0.42 is fine.')

    def test_extract_metrics_generic_families_unit(self):
        core = self._core()
        q = 'Between 2015 and 2025, does biochar amendment improve maize yield compared with no amendment?'
        g1 = core.extract_metrics('Biochar amendment improved maize yield compared with no amendment (mean difference 12.4%, 95% CI 4.1 to 20.7; n = 120).', q)
        self.assertEqual((g1['metric_family'], g1['metric'], g1['direction']), ('yield', 'mean_diff', 'supports'))
        g2 = core.extract_metrics('At farm scale, biochar amendment reduced yield in dry years (mean difference -6.1%, 95% CI -11.3 to -0.9; n = 36).', q)
        self.assertEqual((g2['metric_family'], g2['direction']), ('yield', 'contradicts'))
        g3 = core.extract_metrics('Biochar amendment showed no significant difference in maize yield compared with no amendment (mean difference 1.2%, 95% CI -3.0 to 5.4; n = 64).', q)
        self.assertEqual((g3['metric_family'], g3['direction']), ('yield', 'contradicts'))
        g4 = core.extract_metrics('In a randomized trial (n = 300), biochar increased maize yield compared with control (risk ratio 1.18, 95% CI 1.05 to 1.32; p = 0.01).', q)
        self.assertEqual((g4['metric_family'], g4['metric'], g4['direction']), ('yield', 'ratio', 'supports'))
        g5 = core.extract_metrics('Biochar did not improve maize yield significantly (mean difference 0.4%, 95% CI -2.2 to 3.0; p = 0.74; n = 48).', q)
        self.assertEqual((g5['metric_family'], g5['direction']), ('yield', 'contradicts'))
        g6 = core.extract_metrics('Yields were similar across treatments, and the authors noted limitations in rainfall control.', q)
        self.assertEqual((g6['metric_family'], g6['direction']), ('yield', 'contradicts'))
        g7 = core.extract_metrics('Mechanisms include improved nutrient retention and microbial activity via porous structure.', q)
        self.assertEqual((g7['metric_family'], g7['direction']), ('retention', 'supports'))
        low_q = 'Does cooling reduce error rate in machining?'
        g8 = core.extract_metrics('Cooling reduced error rate compared with dry machining (mean difference -3.2, 95% CI -5.0 to -1.4; n = 40).', low_q)
        self.assertEqual((g8['metric_family'], g8['direction']), ('error', 'supports'))
        null_q = 'Does drug Z improve hearing threshold?'
        g9 = core.extract_metrics('Drug Z improved hearing threshold (mean difference 0.4, 95% CI -2.2 to 3.0).', null_q)
        self.assertEqual((g9['metric_family'], g9['direction']), ('threshold', 'contradicts'))
        p_q = 'Does supplement S improve fatigue score?'
        g10 = core.extract_metrics('Supplement S improved fatigue score (p = 0.22).', p_q)
        self.assertEqual((g10['metric_family'], g10['metric'], g10['direction']), ('fatigue', 'p_value', 'contradicts'))
        self.assertEqual(core.question_polarity('Does X reduce cost of storage?', 'cost'), 'lower')
        self.assertEqual(core.question_polarity('Does X improve yield?', 'yield'), 'higher')
        self.assertIsNone(core.question_polarity('Does X improve yield?', 'cost'))
        self.assertEqual(core.generic_family('no significant difference in grain yield between groups'), 'yield')

    def test_safe_error_text_unit(self):
        core = self._core()
        win = 'open failed at C:' + chr(92) + 'Users' + chr(92) + 'demo' + chr(92) + 'case.json now'
        msg = core.safe_error_text(OSError(win))
        self.assertTrue(msg.startswith('OSError: '))
        self.assertIn('<path>', msg)
        self.assertNotIn('demo', msg)
        self.assertEqual(core.safe_error_text(core.SynthError('input file not found: case.json')), 'input file not found: case.json')
        long_msg = core.safe_error_text(RuntimeError('x' * 500))
        self.assertLessEqual(len(long_msg), 280)
        self.assertTrue(long_msg.endswith('…'))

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
        self.assertEqual(f['duplicate_records_excluded'], 0)
        self.assertEqual(n['out_of_scope_sources_excluded'], 0)
        self.assertEqual(f['failed_sources_logged'], 1)
        self.assertEqual(n['failed_sources_logged'], 0)
        self.assertGreaterEqual(cmp_['naive_contradicting_rows_ignored'], 1)

    def test_compare_counts_duplicates_separately(self):
        r = run_cli('compare', PROTOCOL, self.tmp / 'cmp_protocol.json')
        self.assertEqual(r.returncode, 0, r.stderr)
        cmp_ = load(self.tmp / 'cmp_protocol.json')
        f = cmp_['full']
        self.assertEqual(f['out_of_scope_sources_excluded'], 1)
        self.assertEqual(f['duplicate_records_excluded'], 1)
        self.assertEqual(f['conflicts_reported_with_both_sides'], 1)
        self.assertEqual(f['verified_evidence_spans'], f['evidence_rows'])


if __name__ == '__main__':
    unittest.main()
