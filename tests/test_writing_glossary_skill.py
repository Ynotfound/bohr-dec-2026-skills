'''Regression tests for the writing-glossary skill (synthetic data only).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_writing_glossary_skill.py -v
'''
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / 'skills' / 'writing-glossary'
SCRIPTS = SKILL / 'scripts'
ASSET = SKILL / 'assets' / 'synthetic_case.json'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import tg_ops as OPS
import tg_terms as TERMS
import tg_util as UTIL


def run_cli(*args):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'tg_cli.py')] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', cwd=str(REPO))


def load(path):
    with open(str(path), encoding='utf-8') as fh:
        return json.load(fh)


def dump(path, obj):
    with open(str(path), 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write('\n')


def walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            for x in walk_keys(v):
                yield x
    elif isinstance(obj, list):
        for v in obj:
            for x in walk_keys(v):
                yield x


class DemoPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix='tg-test-')
        cls.tmp = Path(cls._tmp.name)
        cls.out = cls.tmp / 'out'
        cls.proc = run_cli('demo', '--case', ASSET, '--out', cls.out)
        cls.result = load(cls.out / 'result.json')

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _copy_out(self, name):
        dst = self.tmp / name
        shutil.copytree(str(self.out), str(dst))
        return dst

    def test_demo_cli_payload_and_files(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)
        self.assertEqual(self.proc.stderr, '')
        payload = json.loads(self.proc.stdout)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['case_id'], 'synthetic-demo-maintain')
        self.assertEqual(payload['verification'], {'ok': True, 'checks_run': 15, 'passed': 15, 'failed': 0, 'errors': []})
        expected = ['changes.json', 'evidence.json', 'pending.json', 'result.json', 'run-log.json',
                    'sources.json', 'summary.md', 'terms.json']
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), expected)
        self.assertEqual(payload['counts'], self.result['run_log']['counts'])

    def test_contract_preserves_original_fields(self):
        raw = load(ASSET)
        r = self.result
        for key in ('title', 'fictional', 'note', 'brief', 'existing_library', 'existing_evidence', 'change_requests'):
            self.assertEqual(r[key], raw[key], key)
        self.assertEqual(r['case_id'], raw['case_id'])
        self.assertEqual(r['contract_preserved']['sources'], raw['sources'])
        self.assertEqual((r['skill']['name'], r['skill']['version'], r['skill']['language']), ('writing-glossary', '1.0.0', 'zh-en'))
        self.assertEqual(r['mode'], 'maintain')
        self.assertEqual(r['status'], 'ok')
        self.assertEqual(r['domain'], raw['brief']['domain'])
        self.assertEqual(r['uncertainty']['target_count'], 6)
        self.assertTrue(r['scope'])

    def test_terms_grounded_and_stable_ids(self):
        r = self.result
        terms = {t['id']: t for t in r['terms']}
        self.assertEqual(sorted(terms), ['T-001', 'T-003', 'T-004', 'T-005', 'T-007', 'T-008', 'T-009'])
        expect = {
            'T-001': ('多硫化物', 'polysulfide', 'existing'),
            'T-003': ('库仑效率', 'Coulombic efficiency', 'existing'),
            'T-004': ('穿梭效应', 'shuttle effect', 'existing'),
            'T-005': ('放电平台', 'discharge plateau', 'existing'),
            'T-007': ('循环伏安法', 'cyclic voltammetry', 'existing'),
            'T-008': ('恒流充放电', 'galvanostatic charge–discharge', 'new'),
            'T-009': ('放电比容量', 'specific discharge capacity', 'new'),
        }
        for tid, want in expect.items():
            got = (terms[tid]['zh'], terms[tid]['en'], terms[tid]['origin'])
            self.assertEqual(got, want, tid)
            self.assertEqual(terms[tid]['status'], 'collected')
        self.assertIn('discharge capacity', terms['T-005']['aliases'])
        self.assertEqual(terms['T-007']['aliases'], ['CV'])
        self.assertEqual(terms['T-007']['acronyms'], ['CV'])
        self.assertEqual(terms['T-004']['definition_evidence_id'], 'EXEV-12')
        self.assertEqual(terms['T-004']['boundary_source'], 'quote')
        ev = {e['id']: e for e in r['evidence']}
        for t in r['terms']:
            self.assertTrue(t['definition'], t['id'])
            self.assertTrue(t['boundary'], t['id'])
            self.assertIn(t['definition_evidence_id'], t['evidence_ids'], t['id'])
            for eid in t['evidence_ids']:
                self.assertIn(eid, ev, eid)
                e = ev[eid]
                self.assertEqual(e['quote_status'], 'verified', eid)
                self.assertEqual(e['read_scope'], 'full_text', eid)
                self.assertTrue(e['academic'], eid)

    def test_pending_reasons_and_original_ids(self):
        pend = self.result['pending']
        self.assertEqual([p['id'] for p in pend], ['PEND-001', 'PEND-002', 'PEND-003'])
        self.assertEqual((pend[0]['zh'], pend[0]['en'], pend[0]['reason']), ('容量保持率', 'capacity retention', 'abstract_only'))
        self.assertEqual((pend[0]['original_id'], pend[0]['evidence_ids']), ('', ['EXEV-18']))
        self.assertEqual((pend[1]['zh'], pend[1]['en'], pend[1]['reason']), ('自放电', 'self-discharge', 'no_academic_source'))
        self.assertEqual((pend[1]['original_id'], pend[1]['evidence_ids']), ('T-006', ['EXEV-06']))
        self.assertEqual((pend[2]['zh'], pend[2]['en'], pend[2]['reason']), ('锚定基团', 'anchoring group', 'access_failed'))
        self.assertEqual(pend[2]['evidence_ids'], [])
        self.assertEqual(pend[2]['source_refs'], [{'id': 'S6', 'access': 'access_failed'}])
        for p in pend:
            self.assertEqual(p['status'], 'pending')
            self.assertIn(p['reason'], TERMS.PENDING_REASONS)
            self.assertTrue(p['reason_detail'])

    def test_terms_and_pending_disjoint(self):
        r = self.result
        tz = {UTIL.norm_zh(t['zh']) for t in r['terms']}
        te = {UTIL.norm_en(t['en']) for t in r['terms']}
        pz = {UTIL.norm_zh(p['zh']) for p in r['pending']}
        pe = {UTIL.norm_en(p['en']) for p in r['pending']}
        self.assertFalse(tz & pz)
        self.assertFalse(te & pe)

    def test_sources_deduped_and_routes(self):
        r = self.result
        srcs = {s['id']: s for s in r['sources']}
        self.assertEqual(sorted(srcs), ['N1', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6'])
        self.assertEqual(sorted(srcs['S1']['raw_ids']), ['S1', 'S7'])
        self.assertEqual([x['id'] for x in srcs['S1']['routes']], ['S7'])
        self.assertEqual(srcs['S1']['access'], 'full_text')
        self.assertTrue(srcs['S1']['academic'])
        self.assertEqual(srcs['S3']['access'], 'abstract_only')
        self.assertEqual(srcs['S6']['access'], 'access_failed')
        self.assertFalse(srcs['N1']['academic'])
        self.assertEqual((srcs['S2']['language'], srcs['S4']['language']), ('zh', 'en'))
        self.assertNotIn('S7', {e['source_id'] for e in r['evidence']})
        self.assertNotIn('S7', {s['id'] for s in r['sources']})

    def test_evidence_quotes_verified_or_flagged(self):
        raw = load(ASSET)
        texts = {s['id']: (s.get('text') or s.get('abstract') or '') for s in raw['sources']}
        ev = self.result['evidence']
        self.assertEqual(len(ev), 19)
        self.assertEqual([e['id'] for e in ev if e['quote_status'] != 'verified'], ['EXEV-04'])
        for e in ev:
            self.assertTrue(e['locator'], e['id'])
            if e['quote_status'] == 'verified':
                self.assertTrue(OPS.quote_in_source(e['quote'], texts[e['source_id']]), e['id'])
            else:
                self.assertEqual(e['quote_status'], 'not_found')
                self.assertFalse(OPS.quote_in_source(e['quote'], texts[e['source_id']]))
        self.assertEqual([x for x in ev if x['id'] == 'EXEV-04'][0]['term_ids'], [])

    def test_changes_cover_requests_and_old_rows(self):
        ch = self.result['changes']
        self.assertEqual(len(ch), 10)
        self.assertEqual([c['id'] for c in ch], ['CH-%03d' % i for i in range(1, 11)])
        fixes = {c['action']: c for c in ch if not c['request_id']}
        self.assertEqual(set(fixes), {'correct_mapping', 'merge_duplicate', 'move_to_pending', 'replace_evidence'})
        self.assertEqual(fixes['correct_mapping']['target_id'], 'T-005')
        self.assertEqual(fixes['correct_mapping']['before'], {'zh': '放电平台', 'en': 'discharge capacity'})
        self.assertEqual(fixes['correct_mapping']['after'], {'zh': '放电平台', 'en': 'discharge plateau'})
        self.assertIn('T-002', fixes['merge_duplicate']['merged_ids'])
        self.assertEqual(fixes['merge_duplicate']['target_id'], 'T-001')
        self.assertEqual(fixes['move_to_pending']['target_id'], 'T-006')
        self.assertEqual(fixes['replace_evidence']['target_id'], 'T-004')
        self.assertEqual(fixes['replace_evidence']['issue_code'], 'quote_not_found')
        reqs = {c['request_id']: c for c in ch if c['request_id']}
        self.assertEqual(sorted(reqs), ['R1', 'R2', 'R3', 'R4', 'R5', 'R6'])
        got = {k: (v['action'], v['result']) for k, v in reqs.items()}
        self.assertEqual(got, {
            'R1': ('verify_mapping', 'confirmed'),
            'R2': ('merge_duplicate', 'already_merged'),
            'R3': ('dedupe_sources', 'merged'),
            'R4': ('check_boundary', 'confirmed'),
            'R5': ('add_term', 'pending_only'),
            'R6': ('access_impact', 'reported'),
        })
        self.assertEqual((reqs['R1']['target_id'], reqs['R5']['target_id']), ('T-003', 'PEND-001'))
        self.assertTrue(reqs['R6']['reason'])
        accounted = {t['id'] for t in self.result['terms']}
        accounted |= {p['original_id'] for p in self.result['pending'] if p['original_id']}
        for c in ch:
            accounted |= set(c.get('merged_ids') or [])
        old = {'T-001', 'T-002', 'T-003', 'T-004', 'T-005', 'T-006', 'T-007'}
        self.assertTrue(old <= accounted, accounted)

    def test_baseline_naive_vs_skill(self):
        b = self.result['baseline']
        self.assertEqual(b['naive'], {
            'collected': 10, 'grounded': 6, 'old_ids_retained': 4, 'sources_counted': 8,
            'pending': 0, 'verifiable_quotes_with_locator': 0, 'sentences_found': 9,
            'pending_items_wrongly_collected': 3,
        })
        self.assertEqual(b['skill'], {
            'collected': 7, 'grounded': 7, 'old_ids_retained': 7, 'sources_counted': 7,
            'pending': 3, 'verifiable_quotes_with_locator': 7,
            'pending_items_wrongly_collected': 0, 'changes_recorded': 10,
        })
        self.assertEqual((b['old_rows_total'], b['pending_total']), (7, 3))
        self.assertIn('naive baseline', b['note'])

    def test_audit_issues_reported(self):
        issues = self.result['audit_issues']
        self.assertEqual([(i['row_id'], i['code']) for i in issues],
                         [('T-005', 'concept_mismatch'), ('T-002', 'duplicate_word_form'), ('T-004', 'quote_not_found')])
        self.assertTrue(all(i['detail'] for i in issues))
        self.assertEqual(self.result['run_log']['counts']['audit_issues'], len(issues))

    def test_run_log_contract_and_counts(self):
        r = self.result
        log = r['run_log']
        self.assertEqual(log['skill'], 'writing-glossary')
        self.assertTrue(log['deterministic'])
        self.assertTrue(log['offline'])
        self.assertFalse(log['third_party'])
        self.assertEqual([s['step'] for s in log['steps']], list(range(1, 8)))
        self.assertTrue(log['tools_used'])
        counts = log['counts']
        for key, src in (('terms', 'terms'), ('pending', 'pending'), ('sources', 'sources'),
                         ('evidence', 'evidence'), ('changes', 'changes')):
            self.assertEqual(counts[key], len(r[src]), key)
        self.assertEqual(counts['gloss_pairs'], 16)
        self.assertEqual((counts['target_count'], counts['target_met']), (6, True))
        time_keys = {'timestamp', 'generated_at', 'created_at', 'updated_at', 'started_at', 'finished_at', 'date'}
        self.assertFalse(time_keys & set(walk_keys(log)))
        self.assertEqual(log['unfinished'], r['uncertainty']['unfinished'])

    def test_summary_sections_and_uncertainty(self):
        r = self.result
        sm = r['summary_md']
        for heading in ('## 术语表', '## 待补证表', '## 来源卡', '## 变更记录'):
            self.assertIn(heading, sm)
        self.assertIn('synthetic-demo-maintain', sm)
        for t in r['terms']:
            self.assertIn(t['id'], sm)
            self.assertIn(t['zh'], sm)
        for p in r['pending']:
            self.assertIn(p['id'], sm)
            self.assertIn(p['zh'], sm)
        unc = r['uncertainty']
        self.assertEqual(unc['target_count'], 6)
        self.assertEqual(unc['suspended_requests'], [])
        self.assertTrue(unc['human_review'])
        self.assertTrue(unc['notes'])
        self.assertTrue(any('S7' in d for d in unc['diagnostics']))

    def test_side_files_match_result(self):
        pairs = (('terms', 'terms.json'), ('pending', 'pending.json'), ('sources', 'sources.json'),
                 ('evidence', 'evidence.json'), ('changes', 'changes.json'), ('run_log', 'run-log.json'))
        for key, fn in pairs:
            self.assertEqual(load(self.out / fn), self.result[key], fn)
        self.assertEqual((self.out / 'summary.md').read_text(encoding='utf-8').rstrip('\n'),
                         self.result['summary_md'].rstrip('\n'))
        for p in self.out.iterdir():
            self.assertNotEqual(p.read_bytes()[:3], b'\xef\xbb\xbf', p.name)

    def test_determinism_repeat_build(self):
        d1, d2 = self.tmp / 'det1', self.tmp / 'det2'
        p1 = run_cli('build', '--case', ASSET, '--out', d1)
        p2 = run_cli('build', '--case', ASSET, '--out', d2)
        self.assertEqual((p1.returncode, p2.returncode), (0, 0), p1.stderr + p2.stderr)
        names = sorted(p.name for p in d1.iterdir())
        self.assertEqual(names, sorted(p.name for p in d2.iterdir()))
        for n in names:
            self.assertEqual((d1 / n).read_bytes(), (d2 / n).read_bytes(), n)
        self.assertEqual((d1 / 'result.json').read_bytes(), (self.out / 'result.json').read_bytes())
        self.assertEqual(json.loads(p1.stdout)['result_sha256'], json.loads(p2.stdout)['result_sha256'])

    def test_verify_clean_and_tampered_result(self):
        p = run_cli('verify', '--case', ASSET, '--out', self.out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rep = json.loads(p.stdout)
        self.assertEqual((rep['ok'], rep['checks_run'], rep['passed'], rep['failed']), (True, 15, 15, 0))
        t1 = self._copy_out('tamper1')
        r = load(t1 / 'result.json')
        r['terms'][0]['definition_evidence_id'] = 'EXEV-04'
        dump(t1 / 'result.json', r)
        p = run_cli('verify', '--case', ASSET, '--out', t1)
        self.assertEqual(p.returncode, 1)
        rep = json.loads(p.stdout)
        self.assertFalse(rep['ok'])
        self.assertIn('V05', {e['check'] for e in rep['errors']})
        t2 = self._copy_out('tamper2')
        r = load(t2 / 'result.json')
        r['pending'] = [x for x in r['pending'] if x['id'] != 'PEND-002']
        dump(t2 / 'result.json', r)
        pend = load(t2 / 'pending.json')
        self.assertIsInstance(pend, list)
        dump(t2 / 'pending.json', [x for x in pend if x['id'] != 'PEND-002'])
        p = run_cli('verify', '--case', ASSET, '--out', t2)
        self.assertEqual(p.returncode, 1)
        rep = json.loads(p.stdout)
        checks = {e['check'] for e in rep['errors']}
        self.assertTrue({'V06', 'V10'} <= checks, checks)
        self.assertIn('T-006', ' '.join(e['message'] for e in rep['errors']))

    def test_verify_side_mismatch_and_missing_output(self):
        t3 = self._copy_out('tamper3')
        terms = load(t3 / 'terms.json')
        terms[0]['zh'] = '篡改'
        dump(t3 / 'terms.json', terms)
        p = run_cli('verify', '--case', ASSET, '--out', t3)
        self.assertEqual(p.returncode, 1)
        rep = json.loads(p.stdout)
        self.assertIn('V15', {e['check'] for e in rep['errors']})
        empty = self.tmp / 'empty-dir'
        empty.mkdir()
        p = run_cli('verify', '--case', ASSET, '--out', empty)
        self.assertEqual(p.returncode, 2)
        self.assertIn('error[verify_input]', p.stderr)
        p = run_cli('verify', '--case', ASSET)
        self.assertEqual(p.returncode, 2)
        self.assertIn('error[usage]', p.stderr)


class EdgeCaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='tg-edge-')
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _build(self, name, case):
        case_path = self.tmp / (name + '.json')
        dump(case_path, case)
        out = self.tmp / (name + '-out')
        proc = run_cli('build', '--case', case_path, '--out', out)
        return proc, out

    @staticmethod
    def _mini(cid, concepts, sources, requests=None):
        case = {'case_id': cid, 'fictional': True,
                'brief': {'domain': '虚构领域', 'concepts': concepts}, 'sources': sources}
        if requests is not None:
            case['change_requests'] = requests
        return case

    @staticmethod
    def _src(sid, text, kind='journal', access='full_text', lang='zh'):
        return {'id': sid, 'title': '虚构文献', 'language': lang, 'kind': kind,
                'doi': '10.0000/' + sid, 'access': access, 'text': text}

    def test_audit_and_baseline_subcommands(self):
        p = run_cli('inspect', '--case', ASSET)
        self.assertEqual(p.returncode, 0, p.stderr)
        info = json.loads(p.stdout)
        self.assertEqual(info['case_id'], 'synthetic-demo-maintain')
        self.assertEqual((info['mode'], info['mode_source']), ('maintain', 'declared'))
        self.assertEqual(info['existing_library_rows'], 7)
        self.assertEqual(info['existing_evidence_records'], 7)
        self.assertEqual(info['change_requests'], 6)
        self.assertEqual((info['sources_raw'], info['sources_unique']), (8, 7))
        self.assertEqual(info['source_ids'], ['N1', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6'])
        self.assertTrue(any('S7' in d for d in info['diagnostics']))
        p = run_cli('baseline', '--case', ASSET)
        self.assertEqual(p.returncode, 0, p.stderr)
        b = json.loads(p.stdout)
        self.assertEqual(b['case_id'], 'synthetic-demo-maintain')
        self.assertEqual(b['baseline']['skill']['collected'], 7)
        self.assertEqual(b['baseline']['naive']['collected'], 10)

    def test_keyword_only_mention_becomes_pending(self):
        case = self._mini('mini-kw', ['库仑效率（Coulombic efficiency）'],
                          [self._src('S1', '实验前样品需静置，库仑效率在文献中常被提及。')])
        proc, out = self._build('kw', case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        self.assertEqual([(p['zh'], p['en'], p['reason']) for p in r['pending']],
                         [('库仑效率', 'Coulombic efficiency', 'keyword_only_no_definition')])
        self.assertEqual(r['status'], 'ok')

    def test_empty_materials_partial_no_fabrication(self):
        case = self._mini('mini-empty', ['多硫化物（polysulfides）'], [])
        proc, out = self._build('empty', case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        self.assertEqual(r['sources'], [])
        self.assertEqual([(p['zh'], p['reason']) for p in r['pending']], [('多硫化物', 'not_in_materials')])
        self.assertEqual(r['status'], 'partial')
        self.assertEqual(r['run_log']['counts']['terms'], 0)

    def test_acronym_alias_and_hyphenated_term(self):
        case = self._mini('mini-acr', ['电化学阻抗谱（electrochemical impedance spectroscopy，EIS）'],
                          [self._src('S1', '电化学阻抗谱（electrochemical impedance spectroscopy，EIS）'
                                           '是一种通过小幅交流扰动测量电极过程动力学的方法。')])
        proc, out = self._build('acr', case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(len(r['terms']), 1)
        t = r['terms'][0]
        self.assertEqual((t['zh'], t['en']), ('电化学阻抗谱', 'electrochemical impedance spectroscopy'))
        self.assertEqual(t['aliases'], ['EIS'])
        self.assertEqual(t['acronyms'], ['EIS'])
        self.assertEqual((t['origin'], t['status'], t['definition_basis']), ('new', 'collected', 'explicit_definition'))
        self.assertTrue(t['id'].startswith('TERM-'))
        hy = self._mini('mini-hy', ['自放电（self-discharge）'],
                        [self._src('S1', '实验前样品需静置，自放电现象在文献中常被提及。')])
        proc, out = self._build('hy', hy)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        self.assertEqual([(p['zh'], p['en'], p['reason']) for p in r['pending']],
                         [('自放电', 'self-discharge', 'keyword_only_no_definition')])

    def test_unknown_and_targetless_requests_recorded(self):
        case = self._mini('mini-rq', [], [], requests=[
            {'id': 'R1', 'text': '请帮忙看看这份材料是否合适。'},
            {'id': 'R2', 'text': '合并两条重复词形'},
        ])
        proc, out = self._build('rq', case)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual([(c['id'], c['request_id'], c['action'], c['result']) for c in r['changes']],
                         [('CH-001', 'R1', 'unrecorded_request', 'unresolved'),
                          ('CH-002', 'R2', 'merge_duplicate', 'unresolved')])
        diag = r['uncertainty']['diagnostics']
        self.assertEqual(len(diag), 2)
        self.assertTrue(any('R1' in d for d in diag))
        self.assertTrue(any('R2' in d for d in diag))

    def test_request_classifier_keywords_and_explicit_type(self):
        cases = {
            '合并两条重复词形': 'merge_duplicates',
            'S1 与 S2 是同一篇的不同入口': 'dedupe_sources',
            '核对 T-004 的使用边界': 'check_boundary',
            '补充术语：甲（alpha）': 'add_term',
            'S6 未取得全文有什么影响': 'access_impact',
            '核对中英对应': 'verify_mapping',
            '随便问一句': 'unknown',
        }
        for text, want in cases.items():
            self.assertEqual(OPS.classify_request(text), want, text)
        self.assertEqual(OPS.classify_request('随便问一句', 'add_term'), 'add_term')
        self.assertEqual(OPS.classify_request('S1 与 S2 是同一篇', 'verify_mapping'), 'verify_mapping')

    def test_bad_input_diagnostics(self):
        bad = self.tmp / 'bad.json'
        bad.write_text('{not json', encoding='utf-8')
        p = run_cli('build', '--case', bad, '--out', self.tmp / 'bad-out')
        self.assertEqual(p.returncode, 2)
        self.assertIn('error[case_json]', p.stderr)
        self.assertIn('bad.json', p.stderr)
        self.assertEqual(p.stdout, '')
        p = run_cli('build', '--case', self.tmp / 'nope.json', '--out', self.tmp / 'bad-out')
        self.assertEqual(p.returncode, 2)
        self.assertIn('error[case_missing]', p.stderr)
        self.assertIn('nope.json', p.stderr)
        p = run_cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn('usage', p.stderr)
        self.assertFalse((self.tmp / 'bad-out').exists())


if __name__ == '__main__':
    unittest.main()
