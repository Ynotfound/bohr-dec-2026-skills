'''Unit tests for the research-trends skill (synthetic fictional demo corpus only).'''
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / 'skills' / 'research-trends'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
SCRIPT = SCRIPTS / 'research_trends.py'
CASE = ASSETS / 'case.json'
GITHUB_URL = 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/research-trends'
REQUIRED_FILES = ['SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt',
                  'references/methods.md', 'references/contract.md',
                  'scripts/research_trends.py', 'scripts/rt_io.py', 'scripts/rt_topics.py',
                  'scripts/rt_trend.py', 'scripts/rt_evid.py', 'scripts/rt_result.py',
                  'assets/case.json', 'assets/config.json']
FORBIDDEN_SUFFIXES = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf',
                      '.docx', '.pptx', '.xlsx'}


def run_cli(args, timeout=120):
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONUTF8'] = '1'
    cmd = [sys.executable, '-B', str(SCRIPT)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                          env=env, timeout=timeout)


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def dump_text(path, text):
    Path(path).write_text(text, encoding='utf-8', newline='\n')


def parse_stdout(cp):
    try:
        return json.loads(cp.stdout)
    except ValueError:
        return {}


class SkillBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp(prefix='rt-test-')
        cls.demo = Path(cls._tmp) / 'demo'
        cls.demo_cp = run_cli(['demo', cls.demo])
        cls.result = None
        cls.verify = {}
        cls.compare = {}
        cls.naive = {}
        cls.report = ''
        cls.summary = {}
        if cls.demo_cp.returncode == 0 and (cls.demo / 'result.json').is_file():
            cls.result = load_json(cls.demo / 'result.json')
            cls.verify = load_json(cls.demo / 'verify.json')
            cls.compare = load_json(cls.demo / 'compare.json')
            cls.naive = load_json(cls.demo / 'naive.json')
            cls.report = (cls.demo / 'report.md').read_text(encoding='utf-8')
            cls.summary = parse_stdout(cls.demo_cp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def require_demo(self):
        self.assertEqual(self.demo_cp.returncode, 0, 'demo failed: ' + (self.demo_cp.stderr or '')[-400:])
        self.assertIsNotNone(self.result, 'demo produced no result.json')
        return self.result

    def new_dir(self, name):
        d = Path(self._tmp) / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write_case(self, obj, name='case.json'):
        d = Path(tempfile.mkdtemp(prefix='rt-case-', dir=self._tmp))
        p = d / name
        text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
        dump_text(p, text)
        return p

    def run_case(self, obj, extra=None):
        p = self.write_case(obj)
        out = p.parent / 'result.json'
        cp = run_cli(['run', p, '--out', out] + (extra or []))
        res = load_json(out) if out.is_file() else None
        return cp, res, p, out


class TestMetadata(SkillBase):
    def test_01_frontmatter_and_metadata_files(self):
        for rel in REQUIRED_FILES + ['agents/openai.yaml']:
            self.assertTrue((SKILL / rel).is_file(), 'missing ' + rel)
        skill_md = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
        self.assertTrue(skill_md.startswith('---\n'), 'frontmatter must start with ---')
        parts = skill_md.split('---\n', 2)
        self.assertEqual(len(parts), 3, 'frontmatter not closed')
        fm = parts[1]
        lines = fm.splitlines()
        self.assertIn('name: research-trends', lines)
        self.assertTrue(any(0x4e00 <= ord(ch) <= 0x9fff for ch in fm), 'frontmatter needs Chinese description')
        self.assertRegex(fm, r'(?im)^keywords\s*:.*[A-Za-z]')
        self.assertTrue(any(ord(ch) > 127 for ch in parts[2]), 'body should contain the Chinese guide')
        self.assertIn('/skills/weekly-skill', skill_md)
        sub = (SKILL / 'SUBMISSION.md').read_text(encoding='utf-8')
        for head in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(head, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        gurl = (SKILL / 'GITHUB_URL.txt').read_text(encoding='utf-8')
        self.assertEqual(gurl.splitlines(), [GITHUB_URL, 'SKILL.md'])
        lic = (SKILL / 'LICENSE.txt').read_text(encoding='utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        yml = (SKILL / 'agents' / 'openai.yaml').read_text(encoding='utf-8')
        self.assertIn('display_name:', yml)
        self.assertIn('$research-trends', yml)

    def test_02_skill_tree_hygiene(self):
        files = sorted(p for p in SKILL.rglob('*') if p.is_file())
        dirs = [p for p in SKILL.rglob('*') if p.is_dir()]
        self.assertFalse([d.name for d in dirs if d.name == '__pycache__'], 'cache dirs are not allowed')
        total = 0
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertNotIn('__pycache__', rel)
            self.assertNotIn(p.suffix.lower(), FORBIDDEN_SUFFIXES, 'forbidden suffix: ' + rel)
            size = p.stat().st_size
            self.assertLessEqual(size, 500 * 1024, 'file too large: ' + rel)
            total += size
            data = p.read_bytes()
            self.assertNotEqual(data[:3], bytes([239, 187, 191]), 'BOM found: ' + rel)
            data.decode('utf-8')
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        self.assertLessEqual(total, 2 * 1024 * 1024)


class TestDemo(SkillBase):
    def test_03_demo_runs_and_summary(self):
        res = self.require_demo()
        self.assertEqual(self.demo_cp.returncode, 0)
        names = sorted(p.name for p in self.demo.iterdir())
        self.assertEqual(names, ['compare.json', 'naive.json', 'report.md', 'result.json', 'verify.json'])
        s = self.summary
        self.assertTrue(s.get('ok'))
        self.assertEqual(s.get('case_id'), 'rt-demo-001')
        self.assertEqual(s.get('status'), 'partial')
        self.assertEqual(s.get('n_raw'), 30)
        self.assertEqual(s.get('n_included'), 29)
        self.assertEqual(s.get('turning_points'), [2020])
        self.assertEqual(s.get('fluctuations'), [2017])
        self.assertEqual(s.get('n_stages'), 3)
        self.assertEqual(s.get('n_gaps'), 3)
        self.assertEqual(s.get('n_single_source'), 5)
        self.assertEqual(s.get('n_claims'), 14)
        self.assertTrue(s.get('verification_passed'))
        self.assertEqual(s.get('topic_states'), {
            'co2 reduction': 'stable', 'computational screening': 'sparse_evidence',
            'heterojunction': 'declining', 'interface': 'sparse_evidence',
            'machine learning': 'emerging', 'photocatalysis': 'declining',
            'single-atom catalyst': 'stable'})
        self.assertTrue(res['verification']['passed'])

    def test_04_contract_fields_preserved(self):
        res = self.require_demo()
        case = load_json(CASE)
        self.assertEqual(res['case_id'], 'rt-demo-001')
        self.assertEqual(res['schema_version'], 'research-trends/1.0')
        self.assertIn('单原子催化剂', res['research_question'])
        self.assertIn('（虚构示例）', res['research_question'])
        req = case['output_contract']['required_fields']
        self.assertEqual([c['field'] for c in res['contract_fields']], req)
        self.assertTrue(all(c['resolution'] == 'native' for c in res['contract_fields']))
        for name in req:
            self.assertIn(name, res)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['issues'], ['records_missing_year:1'])
        self.assertEqual(len(res['evidence_matrix']), 29)
        self.assertIn('search_protocol', res['scope'])
        self.assertEqual(res['scope']['research_question'], res['research_question'])

    def test_05_counts_and_dedupe(self):
        res = self.require_demo()
        self.assertEqual(res['screening']['n_included'], 29)
        self.assertEqual(res['screening']['n_excluded'], 0)
        rows = res['evidence_matrix']
        ids = [r['id'] for r in rows]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn('S030', ids)
        by_id = {r['id']: r for r in rows}
        self.assertIn('S030', by_id['S005'].get('aliases', []))
        self.assertEqual(by_id['S005']['citations'], 180)
        self.assertEqual(by_id['S005']['year'], 2017)
        self.assertIsNone(by_id['S029']['year'])
        self.assertEqual(by_id['S012']['year'], 2020)
        self.assertEqual(by_id['S012']['year_basis'], 'print')
        self.assertEqual(by_id['S020']['year'], 2022)
        self.assertEqual(by_id['S020']['year_basis'], 'print')
        self.assertTrue(all(r['status'] == 'included' for r in rows))
        self.assertTrue(all(r['source']['source_file'] == 'case.json' for r in rows))

    def test_06_trends_turning_points_and_windows(self):
        res = self.require_demo()
        tt = res['time_trends']
        annual = {r['year']: r['n'] for r in tt['annual']}
        self.assertEqual(annual, {2016: 1, 2017: 4, 2018: 2, 2019: 2, 2020: 6, 2021: 5, 2022: 6, 2023: 2})
        by_year = {r['year']: r['ids'] for r in tt['annual']}
        self.assertEqual(by_year[2020], ['S010', 'S011', 'S012', 'S013', 'S014', 'S015'])
        self.assertEqual(by_year[2021], ['S016', 'S017', 'S018', 'S019', 'S021'])
        self.assertEqual([(w['label'], w['n'], w['complete']) for w in tt['windows']],
                         [('2016-2018', 7, True), ('2019-2021', 13, True), ('2022-2023', 8, False)])
        self.assertIsNone(tt['windows'][0]['growth_vs_prev'])
        self.assertAlmostEqual(tt['windows'][1]['growth_vs_prev'], 0.8571, places=4)
        self.assertAlmostEqual(tt['windows'][2]['growth_vs_prev'], -0.3846, places=4)
        self.assertEqual(tt['turn_status'], 'ok')
        tps = tt['turning_points']
        self.assertEqual(len(tps), 1)
        tp = tps[0]
        self.assertEqual((tp['boundary_year'], tp['direction']), (2020, 'rise'))
        self.assertEqual((tp['before_mean'], tp['after_mean'], tp['ratio']), (2.0, 5.5, 2.75))
        self.assertTrue(tp['sustained'])
        self.assertEqual(tp['confidence'], 'high')
        self.assertEqual(tp['before_years'], {'2018': 2, '2019': 2})
        self.assertEqual(tp['after_years'], {'2020': 6, '2021': 5})
        self.assertEqual([(s['year'], s['n'], s['neighbors']) for s in tt['fluctuations']],
                         [(2017, 4, [1, 2])])
        self.assertEqual(len(tt['smoothed_series']), 8)
        self.assertEqual(tt['n_with_year'], 28)
        self.assertEqual(tt['n_missing_year'], 1)
        self.assertEqual(tt['year_range'], [2016, 2023])
        self.assertEqual(tt['overall']['cagr'], 0.1041)

    def test_07_basis_sensitivity(self):
        res = self.require_demo()
        bs = res['time_trends']['basis_sensitivity']
        per = bs['per_basis']
        self.assertEqual(per['stated']['n'], 26)
        self.assertEqual(per['stated']['span'], [2016, 2023])
        self.assertEqual(per['stated']['turning_points'], [{'boundary_year': 2020, 'direction': 'rise'}])
        self.assertEqual(per['stated']['status'], 'ok')
        self.assertEqual((per['print']['n'], per['print']['span'], per['print']['turning_points']),
                         (2, [2020, 2022], []))
        self.assertEqual((per['online']['n'], per['online']['span'], per['online']['turning_points']),
                         (2, [2019, 2021], []))
        self.assertEqual(per['print']['status'], 'insufficient_span')
        self.assertNotIn('preprint', per)
        self.assertEqual([s['id'] for s in bs['shifted_records']], ['S012', 'S020'])
        self.assertEqual(bs['shifted_records'][0]['years'], {'online': 2019, 'print': 2020})
        self.assertEqual(bs['max_year_delta'], 1)
        self.assertTrue(bs['turning_point_differs_across_bases'])

    def test_08_topic_states_and_drift(self):
        res = self.require_demo()
        te = res['topic_evolution']
        topics = te['topics']
        expected = {
            'co2 reduction': 'stable', 'computational screening': 'sparse_evidence',
            'heterojunction': 'declining', 'interface': 'sparse_evidence',
            'machine learning': 'emerging', 'photocatalysis': 'declining',
            'single-atom catalyst': 'stable'}
        self.assertEqual({k: v['state'] for k, v in topics.items()}, expected)
        self.assertEqual(topics['machine learning']['total'], 3)
        self.assertEqual(topics['machine learning']['ids'], ['S024', 'S026', 'S028'])
        ev = topics['machine learning']['evidence']
        self.assertEqual(ev['window_counts'], {'2016-2018': 0, '2019-2021': 0, '2022-2023': 3})
        self.assertEqual((ev['early_sum'], ev['late_sum'], ev['share_delta']), (0, 3, 0.375))
        self.assertEqual(topics['single-atom catalyst']['total'], 28)
        self.assertEqual(topics['co2 reduction']['total'], 27)
        self.assertEqual(topics['photocatalysis']['total'], 7)
        self.assertEqual(topics['heterojunction']['total'], 6)
        self.assertEqual(topics['interface']['ids'], ['S013'])
        self.assertEqual(topics['computational screening']['ids'], ['S019'])
        self.assertEqual(topics['photocatalysis']['evidence']['window_counts'],
                         {'2016-2018': 4, '2019-2021': 3, '2022-2023': 0})
        drift = {k: v['terminology_drift'] for k, v in topics.items()}
        self.assertTrue(drift['single-atom catalyst'])
        self.assertTrue(drift['co2 reduction'])
        self.assertFalse(drift['machine learning'])
        self.assertFalse(drift['heterojunction'])
        self.assertFalse(drift['photocatalysis'])
        self.assertIn('interface', te['canonicalization']['ambiguous_terms'])
        self.assertIn('single-atom catalyst', te['canonicalization']['variants'])
        self.assertEqual(te['unclassified_ids'], [])

    def test_09_stages(self):
        res = self.require_demo()
        stages = res['topic_evolution']['stages']
        self.assertEqual([(s['stage'], s['year_span'], s['n_records'], s['label']) for s in stages],
                         [('S1', [2016, 2018], 7, 'plateau'), ('S2', [2019, 2021], 13, 'plateau'),
                          ('S3', [2022, 2023], 8, 'plateau')])
        self.assertEqual(stages[0]['windows'], ['2016-2018'])
        self.assertEqual(stages[0]['triggers'], ['start_of_series'])
        self.assertEqual(stages[1]['windows'], ['2019-2021'])
        self.assertEqual(stages[1]['triggers'], ['output_turn:2020'])
        self.assertEqual(stages[1]['window_counts'], {'2019-2021': 13})
        self.assertEqual(stages[2]['windows'], ['2022-2023'])
        self.assertTrue(any(t.startswith('topic_turnover:jaccard=') for t in stages[2]['triggers']))
        self.assertIn('machine learning', stages[2]['new_topics'])

    def test_10_representative_scoring(self):
        res = self.require_demo()
        reps = res['representative_works']
        self.assertIn('per-stage', reps['criterion'])
        ev_ids = {r['id'] for r in res['evidence_matrix']}
        stages = {s['stage']: s for s in reps['stages']}
        self.assertEqual(sorted(stages), ['S1', 'S2', 'S3'])
        for name, st in stages.items():
            self.assertIn('method-first', st['criterion'])
            rows = st['selected']
            self.assertLessEqual(len(rows), 3)
            self.assertEqual(len({r['id'] for r in rows}), len(rows))
            for r in rows:
                self.assertIn(r['id'], ev_ids)
                c = r['components']
                expect = round(0.40 * c['impact_percentile'] + 0.20 * c['method_first']
                               + 0.20 * c['topic_introduction'] + 0.20 * c['stage_novelty'], 4)
                self.assertAlmostEqual(r['score'], expect, places=4)
                self.assertTrue(r['reasons'])
                tail = r['rank_by_citations'] > 3 or r['citations'] < st['median_citations']
                self.assertEqual(r['long_tail'], tail, r['id'])
                self.assertEqual(r['long_tail'], tail, r['id'])
            keys = [(-r['score'], -r['citations'], r['id']) for r in rows]
            self.assertEqual(keys, sorted(keys))
            cov = st['coverage']
            self.assertEqual(cov['uncovered'], sorted(set(cov['stage_topics']) - set(cov['covered'])))
        s1 = stages['S1']
        self.assertEqual([r['id'] for r in s1['selected']], ['S003', 'S005', 'S002'])
        row = [r for r in s1['selected'] if r['id'] == 'S002'][0]
        self.assertEqual(row['score'], 0.4)
        self.assertEqual(row['components'], {'impact_percentile': 0.0, 'method_first': 1.0,
                                             'topic_introduction': 0.0, 'stage_novelty': 1.0})
        self.assertTrue(row['long_tail'])
        self.assertEqual(row['rank_by_citations'], 7)
        self.assertEqual(row['citations'], 12)
        self.assertEqual(s1['coverage']['uncovered'], [])
        self.assertEqual(s1['coverage']['covered'],
                         ['co2 reduction', 'heterojunction', 'photocatalysis', 'single-atom catalyst'])
        s2 = stages['S2']
        self.assertEqual(sorted(r['id'] for r in s2['selected']), ['S014', 'S017', 'S019'])
        r14 = [r for r in s2['selected'] if r['id'] == 'S014'][0]
        self.assertEqual(r14['components']['method_first'], 1.0)
        self.assertTrue(r14['long_tail'])
        self.assertEqual(s2['coverage']['uncovered'], ['heterojunction', 'interface'])
        s3 = stages['S3']
        self.assertEqual([r['id'] for r in s3['selected']], ['S026', 'S024', 'S022'])
        r26 = s3['selected'][0]
        self.assertEqual(r26['components'], {'impact_percentile': 0.1429, 'method_first': 1.0,
                                             'topic_introduction': 1.0, 'stage_novelty': 1.0})
        self.assertEqual(r26['score'], 0.6572)
        self.assertEqual(s3['coverage']['uncovered'], [])

    def test_11_gaps_and_leads(self):
        res = self.require_demo()
        gaps = res['research_gaps']
        self.assertEqual((gaps['n_gaps'], gaps['n_single_source'], gaps['gap_min_records']), (3, 5, 2))
        self.assertEqual(gaps['n_candidates'], 15)
        self.assertIn('never', gaps['rule'])
        items = gaps['items']
        self.assertEqual([g['gap_id'] for g in items], ['G%02d' % i for i in range(1, 9)])
        self.assertEqual([g['status'] for g in items], ['gap', 'gap', 'gap'] + ['single_source_lead'] * 5)
        ev_ids = {r['id'] for r in res['evidence_matrix']}
        for g in items:
            self.assertTrue(g['statement'])
            self.assertTrue(g['evidence'])
            for q in g['evidence']:
                self.assertIn(q['id'], ev_ids)
                self.assertIn(q['field'], ('limitations', 'abstract', 'text'))
                self.assertTrue(q['quote'])
            self.assertEqual(g['distinct_records'], len(set(g['support_ids'])))
        by_id = {g['gap_id']: g for g in items}
        g1 = by_id['G01']
        self.assertEqual((g1['status'], g1['type'], g1['distinct_records'], g1['confidence']),
                         ('gap', 'method_failure_boundary', 5, 'high'))
        self.assertEqual(g1['support_ids'], ['S005', 'S010', 'S016', 'S022', 'S026'])
        self.assertEqual(g1['limitation_field_quotes'], 5)
        g2 = by_id['G02']
        self.assertEqual((g2['status'], g2['type'], g2['distinct_records'], g2['confidence']),
                         ('gap', 'data_scarcity', 3, 'high'))
        self.assertEqual(g2['support_ids'], ['S008', 'S017', 'S023'])
        g3 = by_id['G03']
        self.assertEqual((g3['status'], g3['type'], g3['distinct_records'], g3['confidence']),
                         ('gap', 'unresolved_conflict', 2, 'medium'))
        self.assertEqual(g3['support_ids'], ['S011', 'S018'])
        leads = [g for g in items if g['status'] == 'single_source_lead']
        self.assertTrue(all(g['confidence'] == 'low' and g['distinct_records'] == 1 for g in leads))
        self.assertEqual({tuple(g['support_ids']) for g in leads},
                         {('S024',), ('S003',), ('S019',), ('S025',), ('S014',)})

    def test_12_claims_and_traceability(self):
        res = self.require_demo()
        claims = res['claims']
        self.assertEqual(len(claims), 14)
        ev_ids = {r['id'] for r in res['evidence_matrix']}
        kinds = {c['kind'] for c in claims}
        self.assertEqual(kinds, {'trend_turning_point', 'trend_fluctuation', 'year_basis_sensitivity',
                                 'topic_evolution', 'terminology_drift', 'representative_works',
                                 'research_gap'})
        self.assertEqual([c['claim_id'] for c in claims], ['C%02d' % i for i in range(1, 15)])
        for c in claims:
            self.assertTrue(c['statement_zh'])
            self.assertIn(c['confidence'], ('high', 'medium', 'low'))
            self.assertTrue(c['numbers'])
            self.assertGreaterEqual(len(c['supports']), 2, c['claim_id'])
            self.assertTrue(set(c['supports']) <= ev_ids, c['claim_id'])
        gap_claims = [c for c in claims if c['kind'] == 'research_gap']
        self.assertEqual(len(gap_claims), 3)
        self.assertEqual(sorted(gap_claims[0]['supports']), ['S005', 'S010', 'S016', 'S022', 'S026'])
        tp_claims = [c for c in claims if c['kind'] == 'trend_turning_point']
        self.assertEqual(tp_claims[0]['numbers']['boundary_year'], 2020)
        self.assertEqual(tp_claims[0]['numbers']['ratio'], 2.75)
        self.assertIn('持续拐点：2020', res['summary'])
        self.assertEqual(res['uncertainty']['missing_year_ids'], ['S029'])
        self.assertEqual(res['uncertainty']['level'], 'medium')
        self.assertIn('interface', res['uncertainty']['ambiguous_topics'])
        self.assertEqual(res['uncertainty']['single_source_gap_leads'], ['G04', 'G05', 'G06', 'G07', 'G08'])

    def test_13_verify_subcommand_and_embedded(self):
        res = self.require_demo()
        v = res['verification']
        self.assertTrue(v['checked'])
        self.assertTrue(v['passed'])
        self.assertEqual((v['n_checks'], v['n_failed'], v['failed']), (21, 0, []))
        self.assertTrue(self.verify['passed'])
        self.assertEqual((self.verify['n_checks'], self.verify['n_failed'], self.verify['failed']), (21, 0, []))
        cp = run_cli(['verify', CASE, self.demo / 'result.json'])
        self.assertEqual(cp.returncode, 0, cp.stdout[-300:])
        out = parse_stdout(cp)
        self.assertTrue(out.get('ok'))
        self.assertTrue(out.get('passed'))
        self.assertEqual(out.get('n_checks'), 21)

    def test_14_tamper_detection(self):
        res = self.require_demo()
        d = self.new_dir('tamper')
        bad = json.loads(json.dumps(res))
        bad['time_trends']['turning_points'][0]['boundary_year'] = 2021
        p1 = d / 'tampered_turn.json'
        dump_text(p1, json.dumps(bad, ensure_ascii=False))
        cp = run_cli(['verify', CASE, p1])
        self.assertEqual(cp.returncode, 1)
        out = parse_stdout(cp)
        self.assertFalse(out.get('passed'))
        self.assertIn('turning_points_match', out.get('failed', []))
        bad2 = json.loads(json.dumps(res))
        bad2['case_id'] = 'other-case'
        bad2['research_gaps']['n_gaps'] = 9
        p2 = d / 'tampered_case.json'
        dump_text(p2, json.dumps(bad2, ensure_ascii=False))
        cp2 = run_cli(['verify', CASE, p2])
        self.assertEqual(cp2.returncode, 1)
        out2 = parse_stdout(cp2)
        self.assertIn('case_id_matches', out2.get('failed', []))
        self.assertGreaterEqual(out2.get('n_failed', 0), 1)
        self.assertNotIn('Traceback', cp.stdout + cp.stderr + cp2.stdout + cp2.stderr)

    def test_15_determinism_two_runs(self):
        self.require_demo()
        d2 = Path(self._tmp) / 'demo_again'
        cp = run_cli(['demo', d2])
        self.assertEqual(cp.returncode, 0, cp.stderr[-300:])
        for name in ('result.json', 'naive.json', 'compare.json', 'report.md'):
            a = (self.demo / name).read_bytes()
            b = (d2 / name).read_bytes()
            self.assertEqual(a, b, 'not byte identical: ' + name)
        self.assertEqual(load_json(self.demo / 'verify.json'), load_json(d2 / 'verify.json'))
        again = run_cli(['demo', d2])
        self.assertEqual(again.returncode, 2)
        self.assertFalse(parse_stdout(again).get('ok'))

    def test_16_report_markdown(self):
        self.require_demo()
        rep = self.report
        self.assertTrue(rep.startswith('# 研究前沿与趋势分析报告（rt-demo-001）'))
        self.assertTrue(rep.endswith('\n'))
        self.assertNotIn('None', rep)
        for head in ('## 摘要', '## 年度产出与拐点', '## 年份口径敏感性', '## 主题演化', '## 各阶段代表作',
                     '## 研究空白与单源线索', '## 结论回链（claims）', '## 不确定性', '## 朴素基线对照'):
            self.assertIn(head, rep)
        self.assertIn('| 2016-2018 | 2016–2018 | 7 | 是 | — |', rep)
        self.assertIn('| 2019-2021 | 2019–2021 | 13 | 是 | 0.8571 |', rep)
        self.assertIn('拐点 2020 年（rise）：2.00 → 5.50 篇/年', rep)
        self.assertIn('单年波动 2017 年：4 篇', rep)
        self.assertIn('G01 [gap/method_failure_boundary]', rep)
        self.assertIn('G08 [single_source_lead/open_question]', rep)
        self.assertIn('S026', rep)
        self.assertIn('machine learning', rep)
        self.assertGreaterEqual(rep.count('| --- |'), 4)
        self.assertNotEqual((self.demo / 'report.md').read_bytes()[:3], bytes([239, 187, 191]))

    def test_17_compare_and_baseline(self):
        self.require_demo()
        m = self.compare['metrics']
        self.assertEqual(sorted(m), ['claims_total', 'claims_with_ge2_supports', 'distinct_records',
                                     'duplicates_merged', 'gap_claims', 'gap_claims_with_ge2_support',
                                     'keyword_terms', 'method_first_representatives',
                                     'representative_topic_coverage', 'stages_with_representatives',
                                     'turning_points', 'year_coverage'])
        expect = {'distinct_records': (30, 29), 'duplicates_merged': (0, 1), 'turning_points': (0, 1),
                  'stages_with_representatives': (1, 3), 'method_first_representatives': (0, 3),
                  'gap_claims': (15, 3), 'gap_claims_with_ge2_support': (0, 3),
                  'claims_total': (5, 14), 'claims_with_ge2_supports': (0, 14)}
        for k, pair in expect.items():
            self.assertEqual((m[k]['naive'], m[k]['skill']), pair, k)
        self.assertEqual(m['year_coverage']['naive'], 0.9)
        self.assertAlmostEqual(m['year_coverage']['skill'], 0.9655, places=4)
        self.assertGreater(m['keyword_terms']['naive'], m['keyword_terms']['skill'])
        self.assertLess(m['representative_topic_coverage']['naive'], m['representative_topic_coverage']['skill'])
        self.assertIn('naive', self.compare['note'])
        self.assertEqual(self.naive['case_id'], 'rt-demo-001')
        self.assertEqual(self.naive['n_records'], 30)
        cp = run_cli(['baseline', CASE])
        self.assertEqual(cp.returncode, 0)
        out = parse_stdout(cp)
        self.assertTrue(out.get('ok'))
        self.assertEqual(out.get('n_records'), 30)
        self.assertEqual(out.get('year_coverage'), 0.9)
        cp2 = run_cli(['compare', self.demo / 'result.json', '--naive', self.demo / 'naive.json'])
        self.assertEqual(cp2.returncode, 0)
        out2 = parse_stdout(cp2)
        self.assertTrue(out2.get('ok'))
        self.assertEqual(out2.get('metrics'), m)

    def test_18_bad_inputs_readable_errors(self):
        d = self.new_dir('bad')
        cp = run_cli(['inspect', d / 'missing.json'])
        self.assertEqual(cp.returncode, 2)
        out = parse_stdout(cp)
        self.assertFalse(out.get('ok'))
        self.assertTrue(out.get('error'))
        bad_json = d / 'broken.json'
        dump_text(bad_json, '{not valid json')
        cp2 = run_cli(['inspect', bad_json])
        self.assertEqual(cp2.returncode, 2)
        out2 = parse_stdout(cp2)
        self.assertFalse(out2.get('ok'))
        self.assertIn('JSON', json.dumps(out2, ensure_ascii=False).upper())
        scalar = d / 'scalar.json'
        dump_text(scalar, '123')
        cp3 = run_cli(['inspect', scalar])
        self.assertEqual(cp3.returncode, 2)
        self.assertFalse(parse_stdout(cp3).get('ok'))
        cp4 = run_cli(['run', bad_json, '--out', d / 'out.json'])
        self.assertEqual(cp4.returncode, 2)
        self.assertFalse((d / 'out.json').exists())
        cp5 = run_cli(['verify', CASE, d / 'nope.json'])
        self.assertEqual(cp5.returncode, 2)
        self.assertFalse(parse_stdout(cp5).get('ok'))
        cp6 = run_cli(['run', CASE, '--out', d / 'x.json', '--config', d / 'noconfig.json'])
        self.assertEqual(cp6.returncode, 2)
        self.assertFalse(parse_stdout(cp6).get('ok'))
        combined = ''.join(x.stdout + x.stderr for x in (cp, cp2, cp3, cp4, cp5, cp6))
        self.assertNotIn('Traceback', combined)

    def test_19_empty_corpus_insufficient_input(self):
        case = {'case_id': 'empty-01', 'research_question': 'q', 'records': [],
                'output_contract': {'required_fields': ['case_id', 'status', 'summary', 'custom_metric']}}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-300:] + cp.stderr[-300:])
        self.assertIsNotNone(res)
        self.assertEqual(res['case_id'], 'empty-01')
        self.assertEqual(res['status'], 'insufficient_input')
        self.assertIn('no_usable_records', res['issues'])
        self.assertTrue(res['summary'])
        self.assertEqual(res['evidence_matrix'], [])
        self.assertEqual(res['research_gaps']['n_gaps'], 0)
        self.assertEqual(res['representative_works']['stages'], [])
        self.assertEqual(res['time_trends']['windows'], [])
        self.assertTrue(res['verification']['passed'])
        self.assertEqual(res['custom_metric']['status'], 'not_computed')
        self.assertIn('available_fields', res['custom_metric'])
        res_map = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(res_map, {'case_id': 'native', 'status': 'native', 'summary': 'native',
                                   'custom_metric': 'not_computed'})
        cp2 = run_cli(['verify', p, out])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-300:])

    def test_20_contract_aliases_and_case_copy(self):
        recs = [
            {'id': 'B1', 'title': 'Synthetic alias paper one', 'year': 2020, 'citations': 5,
             'keywords': ['testing'], 'abstract': 'A synthetic paper about testing.'},
            {'id': 'B2', 'title': 'Synthetic alias paper two', 'year': 2021, 'citations': 7,
             'keywords': ['testing'], 'abstract': 'Another synthetic paper about testing.'}]
        case = {'case_id': 'alias-001', 'research_question': 'alias test', 'extra_note': 'from case',
                'output_contract': {'required_fields': ['caseId', 'trends', 'gaps', 'representatives',
                                                       'novelty_score', 'extra_note']},
                'records': recs}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-300:] + cp.stderr[-300:])
        self.assertIsNotNone(res)
        res_map = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(res_map['caseId'], 'alias:case_id')
        self.assertEqual(res_map['trends'], 'alias:time_trends')
        self.assertEqual(res_map['gaps'], 'alias:research_gaps')
        self.assertEqual(res_map['representatives'], 'alias:representative_works')
        self.assertEqual(res_map['novelty_score'], 'not_computed')
        self.assertEqual(res_map['extra_note'], 'copied_from_case')
        self.assertEqual(res['caseId'], 'alias-001')
        self.assertEqual(res['trends'], res['time_trends'])
        self.assertEqual(res['gaps'], res['research_gaps'])
        self.assertEqual(res['representatives'], res['representative_works'])
        self.assertEqual(res['extra_note'], 'from case')
        self.assertEqual(res['novelty_score']['status'], 'not_computed')
        self.assertTrue(res['verification']['passed'])

    def test_21_title_dedupe_keywords_and_year_formats(self):
        case = {'case_id': 'norm-01', 'research_question': 'normalization test', 'records': [
            {'id': 'A1', 'title': 'Catalyst Design: A Synthetic Study.', 'year': '2020', 'citations': '25',
             'keywords': 'machine learning; CO2 reduction | photocatalysis',
             'abstract': 'We propose a synthetic catalyst for machine learning guided CO2 reduction.'},
            {'id': 'A2', 'title': 'catalyst design - a synthetic study', 'year': 2020, 'citations': 40,
             'keywords': ['SAC'], 'abstract': 'Duplicate record with a different id and citations.'},
            {'id': 'A3', 'title': 'Another synthetic paper on catalyst design',
             'year': {'date-parts': [[2021, 5, 1]]}, 'citations': 10, 'keywords': ['CO2 reduction']},
            {'id': 'A4', 'title': 'Online first synthetic photocatalysis paper', 'online_date': '2020-06-01',
             'print_date': '2021-02-01', 'citations': 5, 'keywords': ['photocatalysis'],
             'abstract': 'A synthetic paper first posted online then printed.'},
            {'id': 'A5', 'title': 'Preprint on synthetic catalyst screening', 'preprint_date': '2022-01-05',
             'citations': 3, 'keywords': ['single-atom catalysts']}]}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        self.assertIsNotNone(res)
        rows = {r['id']: r for r in res['evidence_matrix']}
        self.assertEqual(sorted(rows), ['A1', 'A3', 'A4', 'A5'])
        self.assertIn('A2', rows['A1']['aliases'])
        self.assertEqual(rows['A1']['citations'], 40)
        self.assertEqual(set(k.lower() for k in rows['A1']['keywords']),
                         {'machine learning', 'co2 reduction', 'photocatalysis', 'sac'})
        self.assertEqual(rows['A1']['year'], 2020)
        self.assertEqual(rows['A1']['year_basis'], 'stated')
        self.assertEqual(rows['A3']['year'], 2021)
        self.assertEqual(rows['A3']['year_basis'], 'stated')
        self.assertEqual(rows['A4']['year'], 2021)
        self.assertEqual(rows['A4']['year_basis'], 'print')
        self.assertEqual(rows['A5']['year'], 2022)
        self.assertEqual(rows['A5']['year_basis'], 'preprint')
        self.assertEqual(res['scope']['n_records_input'], 5)
        self.assertEqual(res['scope']['n_unique'], 4)
        self.assertEqual(res['screening']['n_included'], 4)
        self.assertTrue(res['verification']['passed'])

    def test_22_materials_jsonl_and_csv_discovery(self):
        d = self.new_dir('materials')
        lines = [
            json.dumps({'id': 'X1', 'title': 'Synthetic extra paper one', 'year': 2020, 'citations': 4,
                        'keywords': ['catalysis']}),
            json.dumps({'id': 'X2', 'title': 'Synthetic extra paper two', 'year': 2021, 'citations': 6,
                        'keywords': ['catalysis']})]
        dump_text(d / 'extra.jsonl', '\n'.join(lines) + '\n')
        csv_lines = ['id,title,year,citations,keywords',
                     'Y1,Synthetic csv paper one,2021,9,single-atom catalysts; CO2 reduction',
                     'Y2,Synthetic csv paper two,2022,2,CO2 reduction']
        dump_text(d / 'extra.csv', '\n'.join(csv_lines) + '\n')
        case = {'case_id': 'mat-01', 'research_question': 'materials discovery test',
                'materials': ['extra.jsonl', 'extra.csv'],
                'records': [
                    {'id': 'M1', 'title': 'Inline synthetic paper one', 'year': 2020, 'citations': 3,
                     'keywords': ['catalysis']},
                    {'id': 'M2', 'title': 'Inline synthetic paper two', 'year': 2022, 'citations': 5,
                     'keywords': ['catalysis']}]}
        case_path = d / 'case_mat.json'
        dump_text(case_path, json.dumps(case, ensure_ascii=False))
        out = d / 'result.json'
        cp = run_cli(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        res = load_json(out)
        rows = {r['id']: r for r in res['evidence_matrix']}
        self.assertEqual(sorted(rows), ['M1', 'M2', 'X1', 'X2', 'Y1', 'Y2'])
        self.assertEqual(rows['Y1']['year'], 2021)
        self.assertEqual(rows['Y1']['citations'], 9)
        self.assertIn('single-atom catalyst', rows['Y1']['topics'])
        self.assertIn('co2 reduction', rows['Y1']['topics'])
        names = ' '.join(s['name'] for s in res['scope']['corpus_sources'])
        self.assertIn('case_mat.json', names)
        self.assertIn('extra.jsonl', names)
        self.assertIn('extra.csv', names)
        self.assertTrue(res['verification']['passed'])

    def test_23_missing_year_partial_and_short_span(self):
        case = {'case_id': 'short-01', 'research_question': 'short span test', 'records': [
            {'id': 'P1', 'title': 'Paper one on catalysis', 'year': 2020, 'citations': 3,
             'keywords': ['catalysis']},
            {'id': 'P2', 'title': 'Paper two on catalysis', 'year': 2021, 'citations': 2,
             'keywords': ['catalysis']},
            {'id': 'P3', 'title': 'Paper three without any date', 'citations': 1,
             'keywords': ['catalysis']}]}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        self.assertEqual(res['case_id'], 'short-01')
        self.assertEqual(res['status'], 'partial')
        self.assertIn('records_missing_year:1', res['issues'])
        self.assertIn('span_under_4_years', res['issues'])
        self.assertTrue(any(i.startswith('no_sustained_turning_point') for i in res['issues']))
        tt = res['time_trends']
        self.assertEqual((tt['n_with_year'], tt['n_missing_year']), (2, 1))
        self.assertEqual(tt['turn_status'], 'insufficient_span')
        self.assertEqual(tt['turning_points'], [])
        self.assertEqual([(w['label'], w['n'], w['complete']) for w in tt['windows']],
                         [('2020-2021', 2, False)])
        topic = res['topic_evolution']['topics']['catalysis']
        self.assertEqual(topic['state'], 'undetermined_short_span')
        self.assertEqual(topic['total'], 3)
        stages = res['topic_evolution']['stages']
        self.assertEqual(len(stages), 1)
        self.assertEqual(stages[0]['label'], 'emergence')
        self.assertEqual(res['uncertainty']['missing_year_ids'], ['P3'])
        self.assertEqual(res['uncertainty']['level'], 'medium')
        self.assertTrue(res['verification']['passed'])
        cp2 = run_cli(['verify', p, out])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-300:])

    def test_24_config_override_changes_rule(self):
        self.require_demo()
        cfg = load_json(ASSETS / 'config.json')
        cfg['window_size'] = 2
        cfg['reps_per_stage'] = 1
        cfg['gap_min_records'] = 3
        turn = dict(cfg.get('turning') or {})
        turn.update({'turn_ratio': 2.0, 'turn_min_delta': 2.0, 'spike_factor': 3.0, 'spike_min_abs': 2})
        cfg['turning'] = turn
        d = self.new_dir('cfg')
        cfg_path = d / 'custom_config.json'
        dump_text(cfg_path, json.dumps(cfg, ensure_ascii=False))
        out = d / 'result.json'
        cp = run_cli(['run', CASE, '--out', out, '--config', cfg_path])
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        res = load_json(out)
        self.assertEqual(res['scope']['window_size'], 2)
        tt = res['time_trends']
        self.assertEqual([(w['label'], w['n']) for w in tt['windows']],
                         [('2016-2017', 5), ('2018-2019', 4), ('2020-2021', 11), ('2022-2023', 8)])
        self.assertEqual(tt['fluctuations'], [])
        self.assertEqual([tp['boundary_year'] for tp in tt['turning_points']], [2020])
        gaps = res['research_gaps']
        self.assertEqual(gaps['gap_min_records'], 3)
        self.assertEqual((gaps['n_gaps'], gaps['n_single_source']), (2, 6))
        for st in res['representative_works']['stages']:
            self.assertLessEqual(len(st['selected']), 1)
        self.assertTrue(res['verification']['passed'])


if __name__ == '__main__':
    unittest.main()
