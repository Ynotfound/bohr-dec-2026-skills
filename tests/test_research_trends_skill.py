'''Unit tests for the research-trends skill (synthetic fictional demo corpus only).'''
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / 'skills' / 'research-trends'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
SCRIPT = SCRIPTS / 'research_trends.py'
CASE = ASSETS / 'case.json'
DEMO_CONFIG = ASSETS / 'demo-config.json'
GITHUB_URL = 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/research-trends'
REQUIRED_FILES = ['SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt',
                  'references/methods.md', 'references/contract.md',
                  'scripts/research_trends.py', 'scripts/rt_io.py', 'scripts/rt_topics.py',
                  'scripts/rt_trend.py', 'scripts/rt_evid.py', 'scripts/rt_result.py',
                  'scripts/rt_review.py',
                  'assets/case.json', 'assets/config.json', 'assets/demo-config.json']
FORBIDDEN_SUFFIXES = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf',
                      '.docx', '.pptx', '.xlsx'}


def make_pdf(lines):
    '''Build a tiny valid single-page PDF with a FlateDecode content stream (test fixture).'''
    nl = chr(10)
    bs = chr(92)

    def esc(s):
        return s.replace(bs, bs + bs).replace('(', bs + '(').replace(')', bs + ')')

    ops = ['BT', '/F1 11 Tf', '50 760 Td']
    for i, line in enumerate(lines):
        if i:
            ops.append('0 -16 Td')
        ops.append('(' + esc(line) + ') Tj')
    ops.append('ET')
    stream = zlib.compress(nl.join(ops).encode('latin-1'))
    bodies = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
        b'<< /Length ' + str(len(stream)).encode('ascii') + b' /Filter /FlateDecode >>' + bytes([10]) + b'stream' + bytes([10]) + stream + bytes([10]) + b'endstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    out = bytearray(bytes.fromhex('255044462d312e340a25e2e3cfd30a'))
    offsets = []
    for idx, body in enumerate(bodies, start=1):
        offsets.append(len(out))
        out += ('%d 0 obj' % idx).encode('ascii') + bytes([10]) + body + bytes([10]) + b'endobj' + bytes([10])
    xref = len(out)
    out += ('xref' + nl + '0 %d' % (len(bodies) + 1) + nl + '0000000000 65535 f ' + nl).encode('ascii')
    for off in offsets:
        out += (('%010d 00000 n ' % off) + nl).encode('ascii')
    out += ('trailer' + nl + '<< /Size %d /Root 1 0 R >>' % (len(bodies) + 1) + nl + 'startxref' + nl + str(xref) + nl + '%%%%EOF' + nl).encode('ascii')
    return bytes(out)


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
        self.assertEqual(s.get('status'), 'complete')
        self.assertEqual(s.get('n_raw'), 30)
        self.assertEqual(s.get('n_included'), 29)
        self.assertEqual(s.get('turning_points'), [2020])
        self.assertEqual(s.get('fluctuations'), [2017])
        self.assertEqual(s.get('n_stages'), 3)
        self.assertEqual(s.get('n_gaps'), 3)
        self.assertEqual(s.get('n_single_source'), 5)
        self.assertEqual(s.get('n_claims'), 17)
        self.assertEqual(s.get('frontier_topics'), ['machine learning'])
        self.assertEqual(s.get('n_conflicts'), 1)
        self.assertEqual(s.get('proposal_status'), 'proposed')
        self.assertEqual(s.get('n_verification_checks'), 42)
        self.assertTrue(s.get('verification_passed'))
        self.assertGreaterEqual(s.get('n_review_sections'), 10)
        self.assertEqual(s.get('bias_level'), 'medium')
        self.assertEqual(s.get('protocol_source'), 'case')
        self.assertGreaterEqual(s.get('n_facts'), 5)
        self.assertGreaterEqual(s.get('n_unknowns'), 1)
        self.assertGreaterEqual(s.get('n_recommendations'), 1)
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
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['issues'], ['records_missing_year:1'])
        comp = res['completion']
        self.assertTrue(comp['deliverables_complete'])
        self.assertEqual(comp['missing_core_sections'], [])
        self.assertEqual(comp['data_limitations'], ['records_missing_year:1'])
        self.assertEqual(comp['unresolved_contract_fields'], [])
        self.assertEqual(res['requirements_trace']['counts'].get('unresolved', 0), 0)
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
        self.assertEqual(len(claims), 17)
        ev_ids = {r['id'] for r in res['evidence_matrix']}
        kinds = {c['kind'] for c in claims}
        self.assertEqual(kinds, {'trend_turning_point', 'trend_fluctuation', 'year_basis_sensitivity',
                                 'topic_evolution', 'terminology_drift', 'representative_works',
                                 'research_gap', 'research_frontier', 'conflict_evidence',
                                 'bounded_proposal'})
        self.assertEqual([c['claim_id'] for c in claims], ['C%02d' % i for i in range(1, 18)])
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
        by_kind = {c['kind']: c for c in claims}
        self.assertEqual(by_kind['research_frontier']['numbers']['candidate_topics'], ['machine learning'])
        self.assertEqual(by_kind['research_frontier']['confidence'], 'medium')
        cf = by_kind['conflict_evidence']
        self.assertEqual(cf['supports'], ['S011', 'S018'])
        self.assertEqual(cf['numbers']['status'], 'reported_conflict')
        self.assertEqual(cf['numbers']['conflict_id'], 'CF01')
        pr = by_kind['bounded_proposal']
        self.assertEqual(pr['numbers']['status'], 'proposed')
        self.assertIs(pr['numbers']['bounded'], True)
        self.assertIs(pr['numbers']['executed'], False)
        self.assertEqual(pr['numbers']['basis_frontier_topics'], ['machine learning'])
        self.assertEqual(pr['numbers']['basis_gap_ids'], ['G01', 'G02', 'G03'])
        self.assertEqual(res['research_proposal']['basis_conflict_ids'], ['CF01'])
        self.assertEqual(res['research_proposal']['constraints_supplied'], False)
        self.assertTrue(res['research_proposal']['default_bounds'])

    def test_13_verify_subcommand_and_embedded(self):
        res = self.require_demo()
        v = res['verification']
        self.assertTrue(v['checked'])
        self.assertTrue(v['passed'])
        self.assertEqual((v['n_checks'], v['n_failed'], v['failed']), (42, 0, []))
        self.assertTrue(self.verify['passed'])
        self.assertEqual((self.verify['n_checks'], self.verify['n_failed'], self.verify['failed']), (42, 0, []))
        cp = run_cli(['verify', CASE, self.demo / 'result.json', '--config', DEMO_CONFIG])
        self.assertEqual(cp.returncode, 0, cp.stdout[-300:])
        out = parse_stdout(cp)
        self.assertTrue(out.get('ok'))
        self.assertTrue(out.get('passed'))
        self.assertEqual(out.get('n_checks'), 42)

    def test_14_tamper_detection(self):
        res = self.require_demo()
        d = self.new_dir('tamper')
        bad = json.loads(json.dumps(res))
        bad['time_trends']['turning_points'][0]['boundary_year'] = 2021
        p1 = d / 'tampered_turn.json'
        dump_text(p1, json.dumps(bad, ensure_ascii=False))
        cp = run_cli(['verify', CASE, p1, '--config', DEMO_CONFIG])
        self.assertEqual(cp.returncode, 1)
        out = parse_stdout(cp)
        self.assertFalse(out.get('passed'))
        self.assertIn('turning_points_match', out.get('failed', []))
        bad2 = json.loads(json.dumps(res))
        bad2['case_id'] = 'other-case'
        bad2['research_gaps']['n_gaps'] = 9
        p2 = d / 'tampered_case.json'
        dump_text(p2, json.dumps(bad2, ensure_ascii=False))
        cp2 = run_cli(['verify', CASE, p2, '--config', DEMO_CONFIG])
        self.assertEqual(cp2.returncode, 1)
        out2 = parse_stdout(cp2)
        self.assertIn('case_id_matches', out2.get('failed', []))
        self.assertGreaterEqual(out2.get('n_failed', 0), 1)
        bad3 = json.loads(json.dumps(res))
        bad3['research_proposal']['executed'] = True
        bad3['research_frontier']['items'][0]['topic'] = 'tampered topic'
        p3 = d / 'tampered_proposal.json'
        dump_text(p3, json.dumps(bad3, ensure_ascii=False))
        cp3 = run_cli(['verify', CASE, p3, '--config', DEMO_CONFIG])
        self.assertEqual(cp3.returncode, 1)
        out3 = parse_stdout(cp3)
        self.assertIn('frontier_match', out3.get('failed', []))
        self.assertIn('proposal_bounded_unexecuted', out3.get('failed', []))
        self.assertNotIn('Traceback', cp.stdout + cp.stderr + cp2.stdout + cp2.stderr + cp3.stdout + cp3.stderr)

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
                     '## 研究空白与单源线索', '## 研究前沿', '## 冲突证据', '## 限定研究方案（proposal）',
                     '## 结论回链（claims）', '## 不确定性', '## 朴素基线对照'):
            self.assertIn(head, rep)
        self.assertIn('| 2016-2018 | 2016–2018 | 7 | 是 | — |', rep)
        self.assertIn('| 2019-2021 | 2019–2021 | 13 | 是 | 0.8571 |', rep)
        self.assertIn('拐点 2020 年（rise）：2.00 → 5.50 篇/年', rep)
        self.assertIn('单年波动 2017 年：4 篇', rep)
        self.assertIn('G01 [gap/method_failure_boundary]', rep)
        self.assertIn('G08 [single_source_lead/open_question]', rep)
        self.assertIn('S026', rep)
        self.assertIn('machine learning', rep)
        self.assertIn('CF01（对应 G03，reported_conflict', rep)
        self.assertIn('P01：status=proposed，bounded=True，executed=False', rep)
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
                  'claims_total': (5, 17), 'claims_with_ge2_supports': (0, 17)}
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
        self.assertTrue(any(t.startswith('single-atom') for t in rows['Y1']['topics']))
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
        self.assertEqual(res['status'], 'complete')
        self.assertIn('records_missing_year:1', res['issues'])
        self.assertEqual(res['completion']['data_limitations'], res['issues'])
        self.assertTrue(res['completion']['deliverables_complete'])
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
        cfg = load_json(DEMO_CONFIG)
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

    def test_25_multi_format_materials_md_pdf_json(self):
        nl = chr(10)
        d = self.new_dir('multi_src')
        md_lines = [
            '# Synthetic catalytic membranes for CO2 reduction',
            'Year: 2019',
            'Citations: 12',
            'Keywords: catalytic membrane; CO2 reduction; machine learning',
            '',
            'Abstract: We propose a synthetic catalytic membrane for CO2 reduction.',
            'Limitations: Long-term stability of synthetic membranes remains unclear and insufficient data exist.',
            '',
            '# Data-driven design of catalytic membranes',
            'Year: 2021',
            'Citations: 8',
            'Keywords: machine learning; catalytic membranes',
            '',
            'Abstract: We design a synthetic data-driven workflow for catalytic membranes.',
            '',
            '# Stability limits of catalytic membranes',
            'Year: 2022',
            'Citations: 15',
            'Keywords: catalytic membrane; CO2 reduction',
            '',
            'Abstract: We report stability limits of synthetic catalytic membranes.',
            'Limitations: Long-term stability of synthetic membranes remains unclear and insufficient data exist.',
        ]
        dump_text(d / 'notes.md', nl.join(md_lines) + nl)
        pdf_lines = [
            'Title: Synthetic perovskite catalysts for CO2 reduction',
            'Year: 2020',
            'Keywords: photocatalysis; CO2 reduction',
            'Abstract: We demonstrate a synthetic perovskite catalyst for CO2 reduction.',
            'Limitations: Long-term stability of synthetic membranes remains unclear and insufficient data exist.',
        ]
        (d / 'paper.pdf').write_bytes(make_pdf(pdf_lines))
        extra = {'papers': [
            {'doc_id': 'J1', 'title': 'Neural models for synthetic catalyst discovery',
             'published_year': 2022, 'times_cited': 9,
             'tldr': 'A synthetic paper using machine learning for catalyst discovery.',
             'keywords': 'machine learning; single-atom catalysts',
             'caveats': ['Long-term stability of synthetic membranes remains unclear and insufficient data exist.']},
        ]}
        dump_text(d / 'extra.json', json.dumps(extra, ensure_ascii=False))
        snippet = nl.join([
            'Title: Synthetic note on catalytic membranes',
            'Year: 2020',
            'Keywords: catalytic membrane; machine learning',
            'Abstract: We design a synthetic catalytic membrane with machine learning.',
            'Limitations: Long-term stability of synthetic membranes remains unclear and insufficient data exist.',
        ])
        dump_text(d / 'snippet.txt', snippet + nl)
        case = {'case_id': 'multi-01', 'research_question': 'synthetic multi-source ingestion test',
                'materials': ['notes.md', 'paper.pdf', 'extra.json'],
                'records': [{'id': 'R1', 'path': 'snippet.txt'}]}
        case_path = d / 'case_multi.json'
        dump_text(case_path, json.dumps(case, ensure_ascii=False))
        out = d / 'result.json'
        cp = run_cli(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        res = load_json(out)
        rows = {r['id']: r for r in res['evidence_matrix']}
        self.assertEqual(sorted(rows), ['J1', 'R1', 'notes-doc01', 'notes-doc02', 'notes-doc03', 'paper-doc01'])
        self.assertEqual((rows['J1']['year'], rows['J1']['citations']), (2022, 9))
        self.assertIn('machine learning', rows['J1']['topics'])
        self.assertTrue(rows['J1']['limitations'])
        self.assertEqual((rows['R1']['year'], rows['R1']['title']), (2020, 'Synthetic note on catalytic membranes'))
        self.assertEqual(rows['R1']['year_basis'], 'stated')
        self.assertEqual(rows['R1']['source']['source_file'], 'snippet.txt')
        self.assertEqual((rows['notes-doc01']['year'], rows['notes-doc01']['citations']), (2019, 12))
        self.assertEqual(rows['paper-doc01']['year'], 2020)
        self.assertIn('photocatalysis', rows['paper-doc01']['topics'])
        self.assertIn('co2 reduction', rows['paper-doc01']['topics'])
        self.assertTrue(any('remains unclear' in lim.lower() for lim in rows['paper-doc01']['limitations']))
        names = [s['name'] for s in res['scope']['corpus_sources']]
        for expected_name in ('notes.md', 'paper.pdf', 'extra.json'):
            self.assertIn(expected_name, names)
        gaps = res['research_gaps']
        self.assertGreaterEqual(gaps['n_candidates'], 5)
        big = [g for g in gaps['items'] if g['status'] == 'gap' and g['distinct_records'] >= 3]
        self.assertTrue(big, gaps['items'])
        self.assertTrue({'notes-doc01', 'paper-doc01'} <= set(big[0]['support_ids']))
        d2 = self.new_dir('discover_src')
        md2 = ['# Synthetic auto discovered membrane paper', 'Year: 2020', 'Keywords: catalytic membrane',
               'Abstract: A synthetic paper discovered without explicit materials.', '',
               '# Synthetic auto discovered catalyst paper', 'Year: 2021', 'Keywords: co2 reduction',
               'Abstract: Another synthetic paper discovered from the same folder.']
        dump_text(d2 / 'papers.md', nl.join(md2) + nl)
        case2 = d2 / 'empty_case.json'
        dump_text(case2, json.dumps({'case_id': 'disc-01', 'research_question': 'auto discover test'}, ensure_ascii=False))
        out2 = d2 / 'result.json'
        cp2 = run_cli(['run', case2, '--out', out2])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-400:] + cp2.stderr[-400:])
        res2 = load_json(out2)
        self.assertGreaterEqual(res2['scope']['n_included'], 2)
        self.assertIn('papers.md', ' '.join(s['name'] for s in res2['scope']['corpus_sources']))
        self.assertTrue(res2['verification']['passed'])
        self.assertTrue(res['verification']['passed'])

    def test_26_auto_topics_for_records_without_keywords(self):
        recs = [
            {'id': 'T1', 'title': 'Graph neural networks for catalyst screening', 'year': 2018, 'citations': 5,
             'abstract': 'We study graph neural networks for synthetic catalyst screening with graph features.'},
            {'id': 'T2', 'title': 'Graph neural networks for molecular property prediction', 'year': 2019, 'citations': 4,
             'abstract': 'Graph neural networks predict synthetic molecular properties.'},
            {'id': 'T3', 'title': 'Flow synthesis of synthetic catalysts', 'year': 2020, 'citations': 2,
             'abstract': 'A flow synthesis route for synthetic catalysts.'},
            {'id': 'T4', 'title': 'Graph kernels for synthetic molecules', 'year': 2021, 'citations': 3,
             'abstract': 'Graph kernels classify synthetic molecules with graph features.'},
            {'id': 'T5', 'title': 'Quantum dots for synthetic imaging', 'year': 2022, 'citations': 1,
             'abstract': 'Quantum dots enable synthetic imaging.'},
        ]
        cp, res, p, out = self.run_case({'case_id': 'auto-01', 'research_question': 'auto topic test', 'records': recs})
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        rows = {r['id']: r for r in res['evidence_matrix']}
        self.assertEqual(sorted(rows), ['T1', 'T2', 'T3', 'T4', 'T5'])
        for rid, row in rows.items():
            self.assertTrue(row['topics'], rid)
            self.assertIn('topics_auto_derived', row['flags'], rid)
            self.assertEqual(row['status'], 'included')
        self.assertTrue(set(rows['T1']['topics']) & {'graph', 'neural', 'networks'})
        self.assertEqual(rows['T3']['topics'], ['synthetic'])
        auto = res['topic_evolution']['canonicalization']['auto_topics']
        self.assertTrue(auto['vocabulary'])
        self.assertTrue(all(v['df'] >= 2 for v in auto['vocabulary']))
        self.assertEqual(res['topic_evolution']['unclassified_ids'], [])
        self.assertEqual(auto['n_auto_records'], 5)
        self.assertEqual(auto['auto_ids'], ['T1', 'T2', 'T3', 'T4', 'T5'])
        self.assertEqual(auto['method'], 'auto_keyphrase_df')
        unc_kinds = [i['kind'] for i in res['uncertainty']['items']]
        self.assertIn('auto_derived_topics', unc_kinds)
        self.assertIn(res['research_frontier']['status'], ('identified', 'no_emerging_signal'))
        self.assertIn(res['research_proposal']['status'], ('proposed', 'not_proposed'))
        self.assertTrue(res['verification']['passed'])
        cp2 = run_cli(['verify', p, out])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-300:])

    def test_27_chinese_contract_fields_and_supplied_constraints(self):
        recs = [
            {'id': 'Z1', 'title': 'Synthetic photocatalysis study one', 'year': 2019, 'citations': 5,
             'keywords': ['photocatalysis'],
             'abstract': 'A synthetic study on photocatalysis. Large-scale stability remains unclear and insufficient data exist.'},
            {'id': 'Z2', 'title': 'Synthetic photocatalysis study two', 'year': 2020, 'citations': 8,
             'keywords': ['photocatalysis'],
             'abstract': 'We propose a novel photocatalysis framework. Large-scale stability remains unclear and insufficient data exist.'},
            {'id': 'Z3', 'title': 'Synthetic machine learning study', 'year': 2021, 'citations': 12,
             'keywords': ['machine learning'], 'abstract': 'We propose a machine learning model for synthetic catalysts.'},
            {'id': 'Z4', 'title': 'Synthetic machine learning study two', 'year': 2022, 'citations': 15,
             'keywords': ['machine learning'], 'abstract': 'We design a machine learning model for synthetic catalysts.'},
        ]
        case = {'case_id': 'zh-01', 'research_question': '中文契约字段测试',
                'constraints': ['仅使用所给语料，样本量上限为 10 条（虚构约束）'],
                'output_contract': {'required_fields': ['研究前沿', '冲突证据', '研究方案', '年度产出',
                                                       '证据矩阵', '摘要', '不确定性', '自定义指标']},
                'records': recs}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        res_map = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(res_map['研究前沿'], 'alias_zh:research_frontier')
        self.assertEqual(res_map['冲突证据'], 'alias_zh:conflict_evidence')
        self.assertEqual(res_map['研究方案'], 'alias_zh:research_proposal')
        self.assertEqual(res_map['年度产出'], 'alias_zh:time_trends')
        self.assertEqual(res_map['证据矩阵'], 'alias_zh:evidence_matrix')
        self.assertEqual(res_map['摘要'], 'alias_zh:summary')
        self.assertEqual(res_map['不确定性'], 'alias_zh:uncertainty')
        self.assertEqual(res_map['自定义指标'], 'not_computed')
        self.assertEqual(res['研究前沿'], res['research_frontier'])
        self.assertEqual(res['研究方案'], res['research_proposal'])
        self.assertEqual(res['年度产出'], res['time_trends'])
        self.assertEqual(res['自定义指标']['status'], 'not_computed')
        pr = res['research_proposal']
        self.assertEqual(pr['status'], 'proposed')
        self.assertIs(pr['constraints_supplied'], True)
        self.assertTrue(any('样本量上限' in c for c in pr['constraints']))
        self.assertTrue(pr['default_bounds'])
        self.assertTrue(any('不声明全球新颖性' in s for s in pr['not_claimed']))
        self.assertTrue({'Z1', 'Z2'} <= set(pr['basis_ids']))
        self.assertIn('G01', pr['basis_gap_ids'])
        self.assertTrue(res['constraints']['supplied'])
        self.assertTrue(any('样本量上限' in c for c in res['screening']['criteria']))
        claim_kinds = {c['kind']: c for c in res['claims']}
        self.assertEqual(claim_kinds['bounded_proposal']['numbers']['constraints_supplied'], True)
        self.assertTrue(res['verification']['passed'])
        cp2 = run_cli(['verify', p, out])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-300:])


    def test_30_frontier_proxy_evidence_quotes_and_checks(self):
        recs = [
            {'id': 'F1', 'title': 'Synthetic stable catalyst paper one', 'year': 2019, 'citations': 5,
             'keywords': ['catalysis'], 'abstract': 'We report a synthetic stable catalyst baseline.'},
            {'id': 'F2', 'title': 'Synthetic stable catalyst paper two', 'year': 2020, 'citations': 4,
             'keywords': ['catalysis'], 'abstract': 'We extend the synthetic stable catalyst baseline.'},
            {'id': 'F3', 'title': 'Synthetic stable catalyst paper three', 'year': 2021, 'citations': 3,
             'keywords': ['catalysis'], 'abstract': 'We study synthetic catalyst stability at scale.'},
            {'id': 'F4', 'title': 'Synthetic stable catalyst paper four', 'year': 2022, 'citations': 2,
             'keywords': ['catalysis'], 'abstract': 'We compare synthetic catalyst batches again.'},
        ]
        cp, res, p, out = self.run_case({'case_id': 'proxy-01', 'research_question': 'frontier proxy test',
                                         'records': recs})
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        fr = res['research_frontier']
        self.assertEqual(fr['status'], 'no_emerging_signal')
        self.assertEqual(fr['signal'], 'recent_activity_proxy')
        self.assertEqual(fr['items'][0]['state'], 'recent_activity_proxy')
        self.assertEqual(fr['items'][0]['confidence'], 'low')
        self.assertIn('recent_activity_proxy', fr['rule'])
        self.assertEqual(res['research_proposal']['confidence'], 'low')
        self.assertTrue(any('代理' in s or 'proxy' in s for s in res['research_proposal']['limits']))
        claims = res['claims']
        by_kind = {c['kind']: c for c in claims}
        self.assertIn('research_frontier', by_kind)
        self.assertIs(by_kind['research_frontier']['numbers'].get('proxy_only'), True)
        self.assertEqual(by_kind['research_frontier']['confidence'], 'low')
        ev_ids = {r['id'] for r in res['evidence_matrix']}
        for row in res['evidence_matrix']:
            self.assertTrue(row.get('locator'))
            self.assertTrue(row.get('source_file'))
            self.assertTrue(row.get('quote'))
        for claim in claims:
            quotes = claim.get('evidence_quotes')
            self.assertTrue(quotes, claim['claim_id'])
            for q in quotes:
                self.assertIn(q['id'], ev_ids)
                self.assertTrue(q['field'])
                self.assertTrue(q['quote'])
                self.assertTrue(q['locator'])
                self.assertTrue(q['source_file'])
        self.assertEqual(res['verification']['n_checks'], 42)
        self.assertTrue(res['verification']['passed'])
        cp2 = run_cli(['verify', p, out])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-300:])

    def test_31_text_year_cues_malformed_tolerance_and_fallback(self):
        recs = [
            {'id': 'N1', 'title': 'Synthetic ambiguous timeline note', 'citations': 1,
             'keywords': ['catalysis'],
             'abstract': 'We study catalysts in 2019 and compare with 2020 experiments.'},
            {'id': 'N2', 'title': 'Synthetic preprint converted paper', 'citations': 2,
             'keywords': ['catalysis'],
             'text': 'This preprint was published online: 2021. Data from 2018 are reused.'},
            {'id': 'N3', 'title': 'Synthetic reprint notice paper', 'citations': 3,
             'keywords': ['catalysis'],
             'text': '© 2020 The Authors. Content reviewed in 2019 and 2022.'},
            {'id': 'N4', 'title': 'Synthetic single note paper', 'citations': 4,
             'keywords': ['catalysis'],
             'text': 'Unrelated note mentioning 2018 once.'},
        ]
        cp, res, p, out = self.run_case({'case_id': 'years-01', 'research_question': 'year cue strictness test',
                                         'records': recs})
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        rows = {r['id']: r for r in res['evidence_matrix']}
        self.assertIsNone(rows['N1']['year'])
        self.assertNotIn('year_from_text', rows['N1']['flags'])
        self.assertIn('missing_year', rows['N1']['flags'])
        self.assertEqual(rows['N2']['year'], 2021)
        self.assertEqual(rows['N2']['year_basis'], 'text')
        self.assertIn('year_from_text', rows['N2']['flags'])
        self.assertEqual(rows['N3']['year'], 2020)
        self.assertEqual(rows['N3']['year_basis'], 'text')
        self.assertEqual(rows['N4']['year'], 2018)
        self.assertIn('N2', res['uncertainty']['text_year_ids'])
        self.assertIn('year_from_text', [i['kind'] for i in res['uncertainty']['items']])
        self.assertTrue(res['verification']['passed'])
        weird = {'case_id': 'weird-01', 'research_question': 123,
                 'records': [None, 42, 'text',
                             {'id': 'W1', 'title': {'nested': 'x'}, 'year': [2020],
                              'keywords': {'a': 1}, 'citations': 'n/a', 'limitations': [None, {'x': 1}]},
                             {'id': 'W2', 'title': 'Synthetic malformed tolerance paper', 'year': 2021,
                              'keywords': ['catalysis']}],
                 'output_contract': {'required_fields': ['summary', 'status', 'caseId', 'mystery']}}
        cp2, res2, p2, out2 = self.run_case(weird)
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-400:] + cp2.stderr[-400:])
        self.assertIsNotNone(res2)
        self.assertEqual(res2['case_id'], 'weird-01')
        self.assertGreaterEqual(len(res2['screening']['rejected_non_objects']), 1)
        self.assertIn('W2', {r['id'] for r in res2['evidence_matrix']})
        self.assertIn('caseId', res2)
        self.assertEqual(res2['mystery']['status'], 'not_computed')
        self.assertTrue(res2['verification']['passed'])
        self.assertNotIn('Traceback', cp2.stdout + cp2.stderr)
        scripts = str(SCRIPTS).replace('\\', '/')
        code = ('import json,sys; sys.path.insert(0, r"' + scripts + '"); import rt_result; '
                'r=rt_result.error_result("fallback-01","boom",["case_id","summary","custom_f"],'
                '{"case_id":"fallback-01","research_question":"q","output_contract":{"required_fields":["summary"]}}); '
                'print(json.dumps({"status": r["status"], "case_id": r["case_id"], '
                '"summary": bool(r["summary"]), "has_custom": "custom_f" in r, '
                '"has_contract": "output_contract" in r, '
                '"cf": [c["field"] for c in r["contract_fields"]]}))')
        cp3 = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True,
                             encoding='utf-8', errors='replace', timeout=60)
        self.assertEqual(cp3.returncode, 0, cp3.stderr[-300:])
        fb = json.loads(cp3.stdout)
        self.assertEqual(fb['status'], 'insufficient_input')
        self.assertEqual(fb['case_id'], 'fallback-01')
        self.assertTrue(fb['summary'])
        self.assertTrue(fb['has_custom'])
        self.assertTrue(fb['has_contract'])
        self.assertEqual(fb['cf'], ['case_id', 'summary', 'custom_f'])


    def test_28_resources_yaml_html_docx_ingestion(self):
        nl = chr(10)
        d = self.new_dir('res_yaml')
        mats = d / 'materials'
        mats.mkdir(parents=True, exist_ok=True)
        extra = d / 'extra'
        extra.mkdir(parents=True, exist_ok=True)
        env = d / 'environment'
        env.mkdir(parents=True, exist_ok=True)
        html_doc = nl.join([
            '<html><head><title>Synthetic HTML catalyst study</title></head><body>',
            '<p>Year: 2021</p>',
            '<p>Citations: 5</p>',
            '<p>Keywords: catalysis; machine learning</p>',
            '<p>Abstract: We present a synthetic HTML catalyst study.</p>',
            '<p>Limitations: Long-term stability of synthetic membranes remains unclear and insufficient data exist.</p>',
            '</body></html>',
        ])
        dump_text(mats / 'html_paper.html', html_doc + nl)
        docx_lines = [
            '# Synthetic DOCX catalyst study',
            'Year: 2022',
            'Citations: 7',
            'Keywords: catalysis; single-atom catalysts',
            'Abstract: We present a synthetic DOCX catalyst study.',
            'Limitations: Long-term stability of synthetic membranes remains unclear and insufficient data exist.',
        ]
        xml = ''.join('<w:p><w:r><w:t>' + line.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;') +
                      '</w:t></w:r></w:p>' for line in docx_lines)
        xml = '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + xml + '</w:body></w:document>'
        with zipfile.ZipFile(str(mats / 'paper.docx'), 'w') as zf:
            zf.writestr('word/document.xml', xml)
        csv_lines = [
            'id,title,year,citations,keywords,abstract',
            'E1,Synthetic manifest CSV paper,2020,4,catalysis,A synthetic CSV paper about catalysis.',
        ]
        dump_text(extra / 'E1.csv', nl.join(csv_lines) + nl)
        yaml_text = nl.join([
            'materials:',
            '  - materials/html_paper.html',
            '  - materials/paper.docx',
            '  - ../extra/E1.csv',
            '  - materials/missing.pdf',
        ])
        dump_text(env / 'resources.yaml', yaml_text + nl)
        case = {'case_id': 'res-yaml-01', 'research_question': 'synthetic resources manifest ingestion test'}
        case_path = d / 'case_res.yaml'
        dump_text(case_path, json.dumps(case, ensure_ascii=False))
        out = d / 'result.json'
        cp = run_cli(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        res = load_json(out)
        rows = {r['id']: r for r in res['evidence_matrix']}
        self.assertIn('html_paper-doc01', rows)
        self.assertIn('paper-doc01', rows)
        self.assertIn('E1', rows)
        self.assertEqual(rows['html_paper-doc01']['year'], 2021)
        self.assertEqual(rows['html_paper-doc01']['source_file'], 'html_paper.html')
        self.assertIn('HTML catalyst', rows['html_paper-doc01']['title'])
        self.assertEqual(rows['paper-doc01']['year'], 2022)
        self.assertEqual(rows['paper-doc01']['source_file'], 'paper.docx')
        self.assertIn('DOCX catalyst', rows['paper-doc01']['title'])
        self.assertEqual((rows['E1']['year'], rows['E1']['source_file']), (2020, 'E1.csv'))
        skipped = res['scope']['skipped_materials']
        self.assertTrue(any(s.get('name') == 'missing.pdf' and s.get('reason') == 'resources_yaml_missing'
                            for s in skipped), skipped)
        manifests = res['scope']['resources']
        self.assertTrue(manifests, res['scope'])
        self.assertEqual(manifests[0]['n_resolved'], 3)
        self.assertIn('html_paper.html', manifests[0]['resolved'])
        self.assertIn('paper.docx', manifests[0]['resolved'])
        self.assertIn('missing.pdf', manifests[0]['missing'])
        self.assertTrue(any('resource manifest' in line for line in res['change_log']))
        self.assertEqual(res['verification']['n_checks'], 42)
        self.assertTrue(res['verification']['passed'])

    def test_29_contract_passthrough_parenthetical_and_aliases(self):
        recs = [
            {'id': 'P1', 'title': 'Synthetic contract paper one', 'year': 2020, 'citations': 3,
             'keywords': ['catalysis'], 'abstract': 'A synthetic paper about contract handling.'},
            {'id': 'P2', 'title': 'Synthetic contract paper two', 'year': 2021, 'citations': 4,
             'keywords': ['catalysis'], 'abstract': 'Another synthetic paper about contract handling.'},
        ]
        contract = {'required_fields': ['年度产出 (annual_counts)', 'caseId', 'protocol',
                                        '研究前沿（frontier）', 'custom_x']}
        case = {'case_id': 'contract-01', 'research_question': 'parenthetical contract alias test',
                'output_contract': contract, 'records': recs}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        self.assertEqual(res['output_contract'], contract)
        self.assertEqual(res['contract_preserved'],
                         {'output_contract_copied': True, 'n_required_fields': 5})
        res_map = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(res_map['年度产出 (annual_counts)'], 'alias:time_trends')
        self.assertEqual(res_map['caseId'], 'alias:case_id')
        self.assertEqual(res_map['protocol'], 'alias:scope')
        self.assertEqual(res_map['研究前沿（frontier）'], 'alias:research_frontier')
        self.assertEqual(res_map['custom_x'], 'not_computed')
        self.assertEqual(res['年度产出 (annual_counts)'], res['time_trends'])
        self.assertEqual(res['caseId'], 'contract-01')
        self.assertEqual(res['protocol'], res['scope'])
        self.assertEqual(res['研究前沿（frontier）'], res['research_frontier'])
        self.assertEqual(res['custom_x']['status'], 'not_computed')
        self.assertTrue(res['verification']['passed'])


    def test_32_multi_source_synthesis_boundaries_protocol(self):
        recs = [
            {'id': 'D1', 'title': 'Synthetic photocatalysis benchmark study', 'year': 2016, 'citations': 12,
             'venue': 'Synthetic Journal A', 'type': 'article', 'dataset': 'synth-bench',
             'keywords': ['photocatalysis', 'catalyst design'],
             'abstract': 'We benchmark a synthetic photocatalyst under visible light.',
             'limitations': ['Long-term stability of the synthetic catalyst remains unclear and needs further study.']},
            {'id': 'D2', 'title': 'Synthetic catalyst design replication', 'year': 2018, 'citations': 20,
             'venue': 'Synthetic Journal B', 'type': 'article', 'dataset': 'synth-rep',
             'keywords': ['photocatalysis', 'catalyst design'],
             'abstract': 'A replication of synthetic catalyst design under visible light.',
             'limitations': ['Long-term stability of the synthetic catalyst remains unclear and needs further study.']},
            {'id': 'D3', 'title': 'Synthetic visible light reactor trial', 'year': 2019, 'citations': 4,
             'venue': 'Synthetic Journal A', 'type': 'article',
             'keywords': ['photocatalysis', 'reactor engineering'],
             'abstract': 'We test a synthetic reactor for visible light photocatalysis.',
             'limitations': ['Reactor scale-up data are limited to a single synthetic laboratory setup.']},
            {'id': 'D4', 'title': 'Synthetic machine learning screening of photocatalysts', 'year': 2021,
             'citations': 6, 'venue': 'Synthetic Conference C', 'type': 'article',
             'keywords': ['photocatalysis', 'machine learning'],
             'abstract': 'Machine learning screening proposes synthetic photocatalyst candidates.',
             'limitations': ['Predictions lack experimental confirmation on synthetic photocatalysts.']},
            {'id': 'D5', 'title': 'Synthetic machine learning benchmark for photocatalysts', 'year': 2022,
             'citations': 2, 'venue': 'Synthetic Conference C', 'type': 'article',
             'keywords': ['photocatalysis', 'machine learning'],
             'abstract': 'A second machine learning benchmark for synthetic photocatalysis.',
             'limitations': ['Predictions lack experimental confirmation on synthetic photocatalysts.']},
            {'id': 'D6', 'title': 'Synthetic undated perspective on photocatalysis', 'citations': 1,
             'keywords': ['photocatalysis'],
             'abstract': 'An undated synthetic perspective on photocatalysis.',
             'limitations': ['Reactor scale-up data are limited to a single synthetic laboratory setup.']},
            {'id': 'Z9', 'title': '', 'abstract': ''},
        ]
        contract = [
            {'name': 'synthesis_report', 'description': 'narrative literature review synthesising evidence'},
            {'name': 'retrieval_plan', 'description': 'prospective search protocol with queries and databases'},
            {'name': 'risk_of_bias', 'description': 'bias assessment over the evidence base'},
            {'name': 'scope_limits', 'description': 'boundaries and applicability conditions'},
        ]
        case = {
            'case_id': 'synth-multi-01',
            'research_question': 'Synthetic photocatalysis: research front, agreements and boundaries',
            'records': recs,
            'search_protocol': {'databases': ['Synthetic DB'], 'query': '"synthetic photocatalysis"',
                                'time_range': [2015, 2023]},
            'inclusion_criteria': ['records must concern synthetic photocatalysis'],
            'exclusion_criteria': ['exclude non-peer-reviewed notes'],
            'constraints': ['do not run new experiments', 'use only the supplied corpus'],
            'in_scope': ['synthetic photocatalysis studies 2016-2022'],
            'out_of_scope': ['industrial scale-up'],
            'assumptions': ['venue metadata in the corpus is accurate'],
            'requirements': ['Include a literature review that synthesises agreements and disagreements',
                             'Provide a search protocol and screening criteria',
                             'State boundaries and out-of-scope items',
                             'Separate facts, inferences and unknowns'],
            'output_contract': contract,
        }
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        self.assertEqual(res['status'], 'complete')
        self.assertIn('records_missing_year:1', res['issues'])
        ids = {r['id'] for r in res['evidence_matrix']}
        self.assertEqual(ids, {'D1', 'D2', 'D3', 'D4', 'D5', 'D6'})
        res_map = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(res_map['synthesis_report'], 'semantic:literature_review')
        self.assertEqual(res_map['retrieval_plan'], 'semantic:search_protocol')
        self.assertEqual(res_map['risk_of_bias'], 'semantic:bias_assessment')
        self.assertEqual(res_map['scope_limits'], 'semantic:boundaries')
        self.assertEqual(res['synthesis_report'], res['literature_review'])
        self.assertEqual(res['retrieval_plan'], res['search_protocol'])
        comp = res['completion']
        self.assertTrue(comp['deliverables_complete'])
        self.assertEqual(comp['unresolved_contract_fields'], [])
        self.assertEqual(comp['n_unresolved_contract_fields'], 0)
        rev = res['literature_review']
        self.assertEqual(rev['status'], 'composed')
        self.assertIn('Synthetic photocatalysis', rev['title'])
        kinds = [s['kind'] for s in rev['sections']]
        for k in ('scope', 'theme', 'time_trends', 'agreements', 'disagreements',
                  'research_gaps', 'frontier_proposal', 'boundaries'):
            self.assertIn(k, kinds)
        for sec in rev['sections']:
            self.assertTrue(set(sec['supports']) <= ids, sec['heading'])
        self.assertEqual(sorted(r['id'] for r in rev['references']), sorted(ids))
        self.assertTrue(all(r['locator'] for r in rev['references']))
        self.assertTrue(any(a.get('type') == 'shared_limitation' for a in rev['agreements']))
        self.assertTrue(any('Long-term stability' in (a.get('statement') or '') for a in rev['agreements']))
        bias = res['bias_assessment']
        b_types = {b['type']: b['level'] for b in bias['items']}
        self.assertEqual(b_types.get('small_sample'), 'high')
        self.assertIn('missing_year_metadata', b_types)
        self.assertIn(bias['level'], ('low', 'medium', 'high'))
        fi = res['fact_inference_unknown']
        self.assertGreaterEqual(fi['counts']['n_facts'], 3)
        self.assertGreaterEqual(fi['counts']['n_inferences'], 1)
        for f in fi['facts']:
            self.assertTrue(set(f['supports']) <= ids)
        self.assertIn('missing_year', {u['reason'] for u in fi['unknowns']})
        self.assertEqual(res['timeline']['n_years'], 5)
        self.assertEqual([e['year'] for e in res['timeline']['events']], [2016, 2018, 2019, 2021, 2022])
        cmp_block = res['comparison_fields']
        self.assertEqual(cmp_block['extra_field_keys'], ['dataset'])
        self.assertEqual(sorted(cmp_block['by_id']), sorted(ids))
        self.assertEqual(cmp_block['by_id']['D1'].get('dataset'), 'synth-bench')
        for row in res['evidence_matrix']:
            cf = row['comparison_fields']
            for k in ('citations', 'topics', 'has_abstract', 'n_limitations'):
                self.assertIn(k, cf)
            if row['year'] is not None:
                self.assertIn('year', cf)
                self.assertIn('citations_per_year', cf)
            else:
                self.assertNotIn('year', cf)
            self.assertTrue(row['excerpt'])
            self.assertTrue(row['inclusion_reason'])
            self.assertEqual(len(row['quote_span']), 2)
        rat = {r['id']: r for r in res['screening']['rationale']}
        self.assertEqual(rat['Z9']['decision'], 'exclude')
        self.assertEqual(rat['Z9']['reason'], 'empty_record')
        for rid in ids:
            self.assertEqual(rat[rid]['decision'], 'include')
        sp = res['search_protocol']
        self.assertEqual(sp['source'], 'case')
        self.assertTrue(sp['search_protocol_supplied'])
        pp = sp['prospective_protocol']
        self.assertEqual(pp['status'], 'proposed_not_executed')
        self.assertIs(pp['executed'], False)
        self.assertEqual(pp['source'], 'case_supplied')
        self.assertEqual(pp['databases'], ['Synthetic DB'])
        self.assertEqual(pp['time_window'], [2015, 2023])
        self.assertTrue(pp['suggested_queries'])
        self.assertTrue(any('synthetic photocatalysis' in c for c in sp['screening_criteria_applied']))
        self.assertTrue(sp['declared_criteria'])
        bd = res['boundaries']
        self.assertIn('synthetic photocatalysis studies 2016-2022', bd['in_scope'])
        self.assertIn('industrial scale-up', bd['out_of_scope'])
        self.assertIn('venue metadata in the corpus is accurate', bd['assumptions'])
        self.assertTrue(bd['constraints_supplied'])
        self.assertTrue(any('不声明全球完整性' in s for s in bd['not_claimed']))
        self.assertTrue(bd['boundary_statements'])
        self.assertEqual(res['scope']['case_bounds']['in_scope'], ['synthetic photocatalysis studies 2016-2022'])
        pr = res['research_proposal']
        self.assertTrue(pr['constraints_supplied'])
        self.assertIn(pr['status'], ('proposed', 'not_proposed'))
        self.assertIs(pr['bounded'], True)
        self.assertIs(pr['executed'], False)
        self.assertTrue(any('do not run new experiments' in s for s in pr['constraints']))
        recs_out = res['recommendations']
        self.assertGreaterEqual(recs_out['n_items'], 1)
        self.assertTrue(all(r['status'] == 'proposed' and r['executed'] is False for r in recs_out['items']))
        self.assertTrue(recs_out['constraints_supplied'])
        trace = res['requirements_trace']
        rows = [r for r in trace['items'] if r['kind'] == 'case_requirement']
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r['status'] == 'covered_by_mapping' for r in rows))
        self.assertEqual(trace['counts'].get('unresolved', 0), 0)
        self.assertEqual(trace['counts'].get('manual_check_needed', 0), 0)
        self.assertTrue(res['verification']['passed'])
        self.assertEqual(res['verification']['n_checks'], 42)



    def test_33_semantic_contract_from_descriptions(self):
        recs = [
            {'id': 'T1', 'title': 'Synthetic description routed paper one', 'year': 2020, 'citations': 4,
             'keywords': ['catalysis'], 'abstract': 'First synthetic paper about description routing.',
             'limitations': ['Synthetic scale-up data are missing for this description test.']},
            {'id': 'T2', 'title': 'Synthetic description routed paper two', 'year': 2021, 'citations': 5,
             'keywords': ['catalysis'], 'abstract': 'Second synthetic paper about description routing.',
             'limitations': ['Synthetic scale-up data are missing for this description test.']},
            {'id': 'T3', 'title': 'Synthetic description routed paper three', 'year': 2022, 'citations': 6,
             'keywords': ['catalysis'], 'abstract': 'Third synthetic paper about description routing.'},
        ]
        contract = {'required_fields': [
            {'name': 'alpha_output', 'description': 'a synthesis narrative literature review of the evidence'},
            {'name': 'beta_output', 'description': 'risk of bias assessment discussion'},
            {'name': 'gamma_output', 'description': 'a timeline of yearly milestones'},
            {'name': 'delta_output', 'description': 'a list of literature references with locators'},
            {'name': 'omega_output', 'description': 'an unsupported custom scoring scale'},
        ]}
        case = {'case_id': 'desc-route-01', 'research_question': 'description routing contract test',
                'records': recs, 'output_contract': contract}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        res_map = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(res_map['alpha_output'], 'semantic:literature_review')
        self.assertEqual(res_map['beta_output'], 'semantic:bias_assessment')
        self.assertEqual(res_map['gamma_output'], 'semantic:timeline')
        self.assertEqual(res_map['delta_output'], 'semantic:references')
        self.assertEqual(res_map['omega_output'], 'not_computed')
        self.assertEqual(res['alpha_output'], res['literature_review'])
        self.assertEqual(res['beta_output'], res['bias_assessment'])
        self.assertEqual(res['gamma_output'], res['timeline'])
        self.assertEqual(res['delta_output'], res['references'])
        self.assertEqual(res['omega_output']['status'], 'not_computed')
        self.assertEqual(res['status'], 'partial')
        comp = res['completion']
        self.assertEqual(comp['unresolved_contract_fields'], ['omega_output'])
        self.assertEqual(comp['missing_core_sections'], [])
        self.assertTrue(comp['deliverables_complete'])
        self.assertEqual(res['output_contract'], contract)
        trace = res['requirements_trace']
        by_req = {r['requirement']: r for r in trace['items'] if r['kind'] == 'contract_field'}
        self.assertEqual(by_req['output_contract:alpha_output']['status'], 'covered')
        self.assertEqual(by_req['output_contract:alpha_output']['mapping'], 'semantic:literature_review')
        self.assertEqual(by_req['output_contract:omega_output']['status'], 'unresolved')
        self.assertEqual(trace['counts'].get('unresolved'), 1)
        self.assertTrue(res['verification']['passed'])
        self.assertEqual(res['verification']['n_checks'], 42)

    def test_34_text_list_corpus_and_string_guards(self):
        t1 = ('Synthetic text source one on catalysis.\n'
              'This synthetic paragraph discusses catalyst stability and machine learning for catalysis '
              'in a fictional corpus used only for tests.')
        t2 = ('Synthetic text source two on catalysis.\n'
              'Another synthetic paragraph about catalyst stability and reactor design for catalysis, '
              'written for an offline unit test corpus.')
        t3 = ('Synthetic text source three on catalysis.\n'
              'A third synthetic paragraph mentioning catalysis, machine learning and catalyst stability '
              'with no explicit date given.')
        case = {'case_id': 'texts-01', 'research_question': 'synthetic text corpus synthesis',
                'records': [t1, t2, t3, 'ok']}
        cp, res, p, out = self.run_case(case)
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        self.assertEqual(res['screening']['n_included'], 3)
        rows = res['evidence_matrix']
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r['source_file'] == 'case.json' for r in rows))
        self.assertTrue(all(r['title'].startswith('Synthetic text source') for r in rows))
        self.assertTrue(all(r['quote'] for r in rows))
        self.assertEqual(res['literature_review']['status'], 'composed')
        self.assertEqual(len(res['references']), 3)
        self.assertEqual(res['status'], 'partial')
        self.assertIn('no_parseable_years', res['issues'])
        self.assertEqual(res['completion']['data_limitations'], res['issues'])
        self.assertTrue(res['completion']['deliverables_complete'])
        self.assertEqual(res['completion']['unresolved_contract_fields'], [])
        self.assertTrue(res['verification']['passed'])
        self.assertEqual(res['verification']['n_checks'], 42)


class TestWorkInputs(SkillBase):
    def _case(self):
        return {
            'case_id': 'work-01',
            'research_question': 'synthetic question on catalyst stability and screening',
            'output_contract': {'required_fields': ['evidence_matrix', 'time_trends',
                                                    'literature_synthesis', 'omega_output']},
            'records': [
                {'id': 'S1', 'title': 'Catalyst stability study one', 'year': 2019, 'citations': 5,
                 'abstract': 'We study catalyst stability in synthetic reactors. Long-term stability remains limited.',
                 'keywords': ['catalyst stability']},
                {'id': 'S2', 'title': 'Machine learning for catalyst screening', 'year': 2021, 'citations': 7,
                 'abstract': 'Machine learning screening of catalysts; long-term stability data are scarce.',
                 'keywords': ['ML screening', 'catalyst stability']},
                {'id': 'S3', 'title': 'Operando study of catalysts', 'year': 2022, 'citations': 9,
                 'abstract': 'Operando spectroscopy reveals active site dynamics in synthetic runs.',
                 'keywords': ['operando']},
            ],
            'constraints': ['bounded to provided corpus'],
        }

    def _work(self, name, digest=None, overrides=None, answer=None, config=None):
        d = self.new_dir(name)
        for fname, value in (('config.json', config), ('corpus_digest.json', digest),
                             ('contract_overrides.json', overrides)):
            if value is not None:
                dump_text(d / fname, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
        if answer is not None:
            dump_text(d / 'answer.md', answer)
        return d

    def _run(self, case_path, work, tag):
        out = self.new_dir(tag)
        cp = run_cli(['run', case_path, '--out', out / 'result.json', '--report', out / 'report.md', '--workdir', work])
        res = load_json(out / 'result.json') if (out / 'result.json').is_file() else None
        return cp, res, out

    def test_35_work_inputs_digest_config_overrides_answer(self):
        case_path = self.write_case(self._case())
        digest = {
            'schema': 'research-trends-digest/1',
            'records': [{'id': 'S3', 'title': 'Operando study of catalysts',
                         'limitations': ['Operando evidence remains limited in synthetic tests.'],
                         'notes': 'Verbatim synthetic quote about operando evidence limits in this offline test.'}],
            'config': {'gap_themes': [{'id': 'operando_limits', 'type': 'data_scarcity',
                                        'title': 'operando evidence limits', 'terms': ['operando'],
                                        'statement_zh': 'Synthetic gap theme on operando evidence limits.'}]},
            'contract_fields': {'omega_output': 'digest authored value'},
        }
        work = self._work('work35', digest=digest, overrides={'omega_output': 'override authored value'},
                          answer='# Synthetic synthesis\n\nS1 and S2 report stability limits; S3 adds operando evidence.\n',
                          config={'aliases': {'ml screening': ['ML screening', 'machine learning']},
                                  'lexicon': {'ml screening': ['machine learning', 'ml screening']}})
        cp, res, out = self._run(case_path, work, 'out35')
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        s = parse_stdout(cp)
        self.assertEqual(s['config_source'], 'work_config+digest_config')
        self.assertEqual(s['n_digest_records'], 1)
        self.assertEqual(s['override_fields_applied'], 1)
        self.assertTrue(s['answer_loaded'])
        self.assertEqual(s['n_unresolved_contract_fields'], 0)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['omega_output'], 'override authored value')
        cmap = {c['field']: c['resolution'] for c in res['contract_fields']}
        self.assertEqual(cmap['omega_output'], 'override:agent')
        self.assertEqual(cmap['literature_synthesis'], 'semantic:literature_review')
        self.assertEqual(cmap['evidence_matrix'], 'native')
        self.assertEqual(res['scope']['n_included'], 3)
        self.assertIn('corpus_digest.json', [src['name'] for src in res['scope']['corpus_sources']])
        ev = {row['id']: row for row in res['evidence_matrix']}
        self.assertEqual(sorted(ev), ['S1', 'S2', 'S3'])
        self.assertTrue(any('Operando evidence remains limited' in x for x in ev['S3']['limitations']))
        self.assertIn('ml screening', res['topic_evolution']['topics'])
        self.assertNotIn('machine learning', res['topic_evolution']['topics'])
        self.assertTrue(any(g.get('type') == 'data_scarcity' for g in res['research_gaps']['items']))
        ai = res['agent_inputs']
        self.assertTrue(ai['work_config_loaded'])
        self.assertTrue(ai['digest_loaded'])
        self.assertEqual(ai['override_fields_applied'], ['omega_output'])
        self.assertEqual(ai['override_fields_supplied'], ['omega_output'])
        self.assertEqual(ai['warnings'], [])
        ans = res['answer_synthesis']
        self.assertEqual(ans['status'], 'agent_authored')
        self.assertEqual(ans['source_file'], 'answer.md')
        self.assertIn('S3 adds operando evidence', ans['text'])
        self.assertEqual(ans['n_chars'], len(ans['text']))
        self.assertTrue(res['verification']['passed'])
        self.assertEqual(res['verification']['n_checks'], 42)
        report = (out / 'report.md').read_text(encoding='utf-8')
        self.assertIn('研究者综述', report)
        self.assertIn('S3 adds operando evidence', report)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['answer.md', 'report.md', 'result.json'])
        self.assertEqual((out / 'answer.md').read_text(encoding='utf-8').strip(), ans['text'])
        vp = run_cli(['verify', case_path, out / 'result.json', '--workdir', work])
        self.assertEqual(vp.returncode, 0, vp.stdout[-400:])
        vp2 = run_cli(['verify', case_path, out / 'result.json', '--workdir', self.new_dir('empty35')])
        self.assertNotEqual(vp2.returncode, 0)
        cp2, res2, out2 = self._run(case_path, work, 'out35b')
        self.assertEqual(cp2.returncode, 0)
        self.assertEqual((out / 'result.json').read_bytes(), (out2 / 'result.json').read_bytes())
        self.assertEqual((out / 'report.md').read_bytes(), (out2 / 'report.md').read_bytes())

    def test_36_bad_work_files_tolerated_and_explicit_config_wins(self):
        case_path = self.write_case(self._case())
        work_bad = self.new_dir('work36bad')
        dump_text(work_bad / 'corpus_digest.json', '{not valid json')
        dump_text(work_bad / 'contract_overrides.json', '[1, 2, 3]')
        dump_text(work_bad / 'config.json', '{"aliases": {"stability theme": ["catalyst stability"]}}')
        cp, res, out = self._run(case_path, work_bad, 'out36bad')
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['completion']['unresolved_contract_fields'], ['omega_output'])
        self.assertEqual(res['agent_inputs']['warnings'], ['digest_invalid_json', 'overrides_not_object'])
        self.assertIn('stability theme', res['topic_evolution']['topics'])
        self.assertTrue(res['verification']['passed'])
        ip = run_cli(['inspect', case_path, '--workdir', work_bad])
        insp = parse_stdout(ip)
        self.assertEqual(insp['work_inputs']['warnings'], ['digest_invalid_json', 'overrides_not_object'])
        self.assertEqual(insp['work_inputs']['n_digest_records'], 0)
        self.assertTrue(insp['work_inputs']['config_found'])
        work_cfg = self._work('work36cfg', config={'aliases': {'stability theme': ['catalyst stability']}})
        out2 = self.new_dir('out36cfg')
        cp2 = run_cli(['run', case_path, '--out', out2 / 'result.json', '--config', ASSETS / 'config.json',
                       '--workdir', work_cfg])
        self.assertEqual(cp2.returncode, 0, cp2.stdout[-400:] + cp2.stderr[-400:])
        self.assertEqual(parse_stdout(cp2)['config_source'], 'explicit')
        res2 = load_json(out2 / 'result.json')
        self.assertNotIn('stability theme', res2['topic_evolution']['topics'])
        self.assertNotIn('agent_inputs', res2)

    def test_37_digest_list_root_and_new_record(self):
        case_path = self.write_case(self._case())
        work_list = self.new_dir('work37list')
        dump_text(work_list / 'corpus_digest.json', json.dumps([
            {'id': 'S4', 'title': 'Synthetic catalyst stability follow-up', 'year': 2023, 'citations': 3,
             'abstract': 'Catalyst stability follow-up in a synthetic reactor. Long-term stability remains unclear.',
             'keywords': ['catalyst stability']}], ensure_ascii=False))
        cp, res, out = self._run(case_path, work_list, 'out37')
        self.assertEqual(cp.returncode, 0, cp.stdout[-400:] + cp.stderr[-400:])
        s = parse_stdout(cp)
        self.assertEqual(s['n_digest_records'], 1)
        self.assertEqual(s['status'], 'partial')
        self.assertEqual(res['scope']['n_included'], 4)
        self.assertIn('S4', [row['id'] for row in res['evidence_matrix']])
        self.assertTrue(res['verification']['passed'])
        self.assertEqual(res['agent_inputs']['override_fields_applied'], [])
        self.assertFalse(res['agent_inputs']['answer_loaded'])
        self.assertNotIn('answer_synthesis', res)


if __name__ == '__main__':
    unittest.main()
