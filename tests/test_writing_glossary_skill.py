'''Regression tests for the writing-glossary skill (synthetic data only).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_writing_glossary_skill.py -v
'''
import contextlib
import io
import json
import os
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
import tg_cli as CLI
import tg_engine as ENGINE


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
            '合并同一论文的两个入口': 'dedupe_sources',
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


    def test_nested_layout_md_cards_and_chinese_fields(self):
        cdir = self.tmp / 'layout'
        (cdir / 'cards').mkdir(parents=True)
        old_quote = '多硫化物（polysulfide）是指含多个硫原子的阴离子。'
        case = {'caseId': 'layout-1', 'taskType': 'c02', 'inputs': {
            'brief': {'path': 'brief.json'},
            'existing-library': 'existing-library.json',
            'existing_evidence': {'file': 'existing-evidence.json'},
            'change-requests': {'path': 'requests.json'},
            'sources': {'items': [{'source_id': 'S1', 'card': 'cards/S1.md'},
                                   {'sourceId': 'S2', 'card': 'cards/S2.md'}]}}}
        dump(cdir / 'case.json', case)
        dump(cdir / 'brief.json', {'domain': '材料化学', 'subfield': '电池', 'concepts': ['多硫化物（polysulfide）']})
        dump(cdir / 'existing-library.json', {'terms': [
            {'termId': 'T-001', '中文': '多硫化物', '英文': 'polysulfide', '简要定义': '含多个硫原子的阴离子',
             '使用边界': '本库仅指锂硫电池中的多硫阴离子', 'status': '已收录', 'evidence_ids': ['EV-OLD-1']}]})
        dump(cdir / 'existing-evidence.json', [
            {'evidenceId': 'EV-OLD-1', 'sourceId': 'S1', 'quote': old_quote,
             'locator': '多硫化物研究#s1', 'read_scope': '全文'}])
        dump(cdir / 'requests.json', {'requests': [
            {'requestId': 'R1', 'requestType': 'verify_mapping', 'requestText': '核对 T-001 的中英对应'}]})
        (cdir / 'cards' / 'S1.md').write_text(
            '---\nid: S1\ntitle: 多硫化物研究\nkind: journal\nauthors: 张三\nyear: 2021\naccess: 全文\n---\n'
            '# 多硫化物研究\n\n' + old_quote + '本文中多硫化物仅指锂硫电池电解液中的多硫阴离子。\n', encoding='utf-8')
        (cdir / 'cards' / 'S2.md').write_text(
            '---\nid: S2\ntitle: 摘要来源\nkind: journal\nabstract: 多硫化物（polysulfide）在充放电过程中形成可溶性中间体。\n---\n',
            encoding='utf-8')
        out = self.tmp / 'layout-out'
        p = run_cli('build', '--case', cdir / 'case.json', '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(json.loads(p.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual((r['case_id'], r['mode'], r['run_log']['mode_source']), ('layout-1', 'build', 'declared'))
        src = {s['id']: s for s in r['sources']}
        self.assertEqual((src['S1']['access'], src['S1']['access_inferred'], src['S1']['title']),
                         ('full_text', False, '多硫化物研究'))
        self.assertEqual((src['S2']['access'], src['S2']['access_inferred']), ('abstract_only', True))
        self.assertEqual([(t['id'], t['zh'], t['en']) for t in r['terms']], [('T-001', '多硫化物', 'polysulfide')])
        self.assertEqual([(c['request_id'], c['action'], c['result']) for c in r['changes']],
                         [('R1', 'verify_mapping', 'confirmed')])
        ev = {e['id']: e for e in r['evidence']}
        for eid in r['terms'][0]['evidence_ids']:
            self.assertEqual((ev[eid]['quote_status'], ev[eid]['read_scope'], ev[eid]['academic']),
                             ('verified', 'full_text', True), eid)

    def test_abstract_only_inference_and_term_evidence_eligibility(self):
        case = self._mini('mini-ev', ['注意力机制'], [
            self._src('S1', '注意力机制（attention mechanism）是指让模型关注输入关键部分的方法。'),
            {'id': 'N1', 'title': '笔记', 'kind': 'note', 'access': 'full_text',
             'text': '注意力机制（attention mechanism）的通俗解释：注意力机制就是加权平均。'},
            {'id': 'S2', 'title': '摘要文献', 'kind': 'journal',
             'abstract': '注意力机制（attention mechanism）用于序列建模。'},
        ])
        proc, out = self._build('ev', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        src = {s['id']: s for s in r['sources']}
        self.assertEqual((src['S2']['access'], src['S2']['access_inferred']), ('abstract_only', True))
        self.assertEqual(src['N1']['academic'], False)
        self.assertEqual([(t['zh'], t['en']) for t in r['terms']], [('注意力机制', 'attention mechanism')])
        ev = {e['id']: e for e in r['evidence']}
        for eid in r['terms'][0]['evidence_ids']:
            e = ev[eid]
            self.assertEqual((e['source_id'], e['read_scope'], e['academic'], e['quote_status']),
                             ('S1', 'full_text', True, 'verified'), eid)

    def test_boundary_not_taken_from_abstract_or_note(self):
        case = self._mini('mini-bd', ['库仑效率（Coulombic efficiency）'], [
            self._src('S1', '库仑效率（Coulombic efficiency）是指放电容量与充电容量之比。'),
            {'id': 'S2', 'title': '摘要文献', 'kind': 'journal', 'access': 'abstract_only',
             'abstract': '库仑效率仅指本征效率，不包括极化损失。'},
            {'id': 'N1', 'title': '笔记', 'kind': 'note', 'access': 'full_text',
             'text': '库仑效率（Coulombic efficiency）仅指可逆容量比例。'},
        ])
        proc, out = self._build('bd', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(len(r['terms']), 1)
        t = r['terms'][0]
        self.assertEqual((t['boundary_source'], t['boundary_unspecified'], t['boundary_evidence_id']),
                         ('none', True, ''))
        self.assertNotIn('仅指', t['boundary'])
        ev = {e['id']: e for e in r['evidence']}
        self.assertEqual({ev[eid]['source_id'] for eid in t['evidence_ids']}, {'S1'})

    def test_request_type_synonyms_and_structured_pairs(self):
        cases = {'verify-mapping': 'verify_mapping', 'deduplicate_sources': 'dedupe_sources',
                 'boundary-check': 'check_boundary', 'add_missing': 'add_term',
                 'access_review': 'access_impact', 'merge_terms': 'merge_duplicates',
                 'mapping': 'verify_mapping', 'glossary-mapping': 'verify_mapping',
                 '核对边界': 'check_boundary', '未取得全文': 'access_impact'}
        for explicit, want in cases.items():
            self.assertEqual(OPS.classify_request('', explicit), want, explicit)
        rq = OPS.normalize_request({'requestId': 'RQ9', 'requestType': 'add_term', 'requestText': '补充',
                                    'term': {'zh': '界面', 'en': 'interface'}}, 0, None)
        self.assertEqual((rq['id'], rq['type'], rq['pairs']), ('RQ9', 'add_term', [('界面', 'interface')]))
        rq2 = OPS.normalize_request({'id': 'RQ10', 'type': 'add-term',
                                     'pairs': [{'zh': '固态电解质', 'en': 'solid electrolyte'}]}, 1, None)
        self.assertEqual((rq2['id'], rq2['type'], rq2['pairs']),
                         ('RQ10', 'add_term', [('固态电解质', 'solid electrolyte')]))

    def test_cards_directory_fallback_and_dict_index(self):
        d = self.tmp / 'cardsdir'
        (d / 'source-cards').mkdir(parents=True)
        dump(d / 'case.json', {'case_id': 'cards-1', 'brief': {'domain': '虚构领域', 'concepts': ['多硫化物（polysulfide）']}})
        (d / 'source-cards' / 'S1.md').write_text(
            '---\ntitle: 多硫化物来源\nkind: journal\naccess: full_text\n---\n'
            '# 多硫化物来源\n\n多硫化物（polysulfide）是指含多个硫原子的阴离子。\n', encoding='utf-8')
        dump(d / 'source-cards' / 'S2.json', {'id': 'S2', 'title': '摘要卡片', 'kind': 'journal',
                                              'abstract': '多硫化物（polysulfide）常见于锂硫电池。'})
        out = self.tmp / 'cardsdir-out'
        p = run_cli('build', '--case', d / 'case.json', '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(json.loads(p.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual([(s['id'], s['access']) for s in r['sources']],
                         [('S1', 'full_text'), ('S2', 'abstract_only')])
        self.assertEqual([(t['zh'], t['en']) for t in r['terms']], [('多硫化物', 'polysulfide')])
        d2 = self.tmp / 'dictindex'
        d2.mkdir()
        dump(d2 / 'case.json', {'case_id': 'dict-1',
                                'brief': {'domain': '虚构领域', 'concepts': ['库仑效率（Coulombic efficiency）']},
                                'sources': {'A1': {'title': '来源一', 'kind': 'journal', 'access': '全文',
                                                   'text': '库仑效率（Coulombic efficiency）是指放电容量与充电容量之比。'}}})
        out2 = self.tmp / 'dictindex-out'
        p2 = run_cli('build', '--case', d2 / 'case.json', '--out', out2)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        r2 = load(out2 / 'result.json')
        self.assertEqual([(s['id'], s['access'], s['access_inferred']) for s in r2['sources']],
                         [('A1', 'full_text', False)])
        self.assertEqual([t['zh'] for t in r2['terms']], ['库仑效率'])


    def test_internal_error_writes_honest_partial_result(self):
        case = self._mini('mini-fb', ['多硫化物（polysulfide）'], [
            self._src('S1', '多硫化物（polysulfide）是指含多个硫原子的阴离子。')])
        case_path = self.tmp / 'fb.json'
        dump(case_path, case)
        out = self.tmp / 'fb-out'
        orig = ENGINE.run_case

        def boom(*args, **kwargs):
            raise RuntimeError('synthetic internal failure')

        ENGINE.run_case = boom
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CLI.main(['build', '--case', str(case_path), '--out', str(out)])
        finally:
            ENGINE.run_case = orig
        payload = json.loads(buf.getvalue())
        self.assertEqual(rc, 1)
        self.assertFalse(payload['ok'])
        self.assertEqual(payload['status'], 'partial')
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ['changes.json', 'evidence.json', 'pending.json', 'result.json', 'run-log.json',
                          'sources.json', 'summary.md', 'terms.json'])
        r = load(out / 'result.json')
        self.assertEqual((r['case_id'], r['status'], r['mode']), ('mini-fb', 'partial', 'build'))
        self.assertEqual((r['terms'], r['pending'], r['sources'], r['evidence'], r['changes']),
                         ([], [], [], [], []))
        self.assertFalse(r['verification']['ok'])
        self.assertTrue(any('synthetic internal failure' in x for x in r['uncertainty']['unfinished']))
        self.assertIn('## 待补证表', r['summary_md'])

    def test_run_subcommand_and_examples_match_build(self):
        out = self.tmp / 'run-out'
        p = run_cli('run', '--case', ASSET, '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        payload = json.loads(p.stdout)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['counts']['terms'], 7)
        self.assertEqual(payload['verification']['checks_run'], 15)
        out2 = self.tmp / 'auto-out'
        p2 = run_cli('--case', ASSET, '--out', out2)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        self.assertTrue(json.loads(p2.stdout)['ok'])
        ex = SKILL / 'examples' / 'synthetic-demo'
        for name in ('result.json', 'terms.json', 'pending.json', 'sources.json', 'evidence.json',
                     'changes.json', 'run-log.json', 'summary.md'):
            self.assertEqual((ex / name).read_bytes(), (out / name).read_bytes(), name)
        self.assertTrue((SKILL / 'examples' / 'README.md').is_file())
        readme = (ex / 'README.md').read_text(encoding='utf-8')
        self.assertIn('synthetic-demo-maintain', readme)

    def test_blocked_access_maps_to_distinct_pending_reasons(self):
        case = {
            'case_id': 'probe-block', 'mode': 'audit', 'brief': {'domain': '虚构领域'},
            'sources': [
                {'id': 'S1', 'title': '缺失来源', 'language': 'zh', 'kind': 'journal', 'access': 'missing'},
                {'id': 'S2', 'title': '未读来源', 'language': 'zh', 'kind': 'journal', 'access': 'unread'},
                {'id': 'S3', 'title': '元数据来源', 'language': 'zh', 'kind': 'journal', 'access': 'metadata_only'},
                self._src('S4', '这里是一段无关的全文文本。'),
            ],
            'existing_library': {'terms': [
                {'id': 'T-001', 'zh': '甲概念', 'en': 'alpha concept', 'evidence_ids': ['EV-1'], 'status': 'collected'},
                {'id': 'T-002', 'zh': '乙概念', 'en': 'beta concept', 'evidence_ids': ['EV-2'], 'status': 'collected'},
                {'id': 'T-003', 'zh': '丙概念', 'en': 'gamma concept', 'evidence_ids': ['EV-3'], 'status': 'collected'}]},
            'existing_evidence': [
                {'id': 'EV-1', 'source_id': 'S1', 'quote': '甲概念（alpha concept）是指一种虚构概念。',
                 'locator': 'S1#s1', 'read_scope': 'full_text'},
                {'id': 'EV-2', 'source_id': 'S2', 'quote': '乙概念（beta concept）是指另一种虚构概念。',
                 'locator': 'S2#s1', 'read_scope': 'full_text'},
                {'id': 'EV-3', 'source_id': 'S3', 'quote': '丙概念（gamma concept）是指第三种虚构概念。',
                 'locator': 'S3#s1', 'read_scope': 'full_text'}]}
        proc, out = self._build('blocked', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        got = {(p['zh'], p['original_id'], p['reason'], tuple(x['id'] for x in p['source_refs'])) for p in r['pending']}
        self.assertEqual(got, {
            ('甲概念', 'T-001', 'missing_source', ('S1',)),
            ('乙概念', 'T-002', 'unread_source', ('S2',)),
            ('丙概念', 'T-003', 'metadata_only', ('S3',)),
        })
        moved = {(c['target_id'], c['result'], c['issue_code']) for c in r['changes'] if c['action'] == 'move_to_pending'}
        self.assertEqual(moved, {('T-001', 'pending', 'missing_source'), ('T-002', 'pending', 'unread_source'),
                                 ('T-003', 'pending', 'metadata_only')})

    def test_title_blocked_source_yields_access_failed_pending(self):
        case = self._mini('mini-title', ['孔径分布（pore size distribution）'], [
            self._src('S1', '这里是一段无关的全文文本。'),
            {'id': 'S6', 'title': 'Pore size distribution of hard carbon anodes (fictional example)',
             'language': 'en', 'kind': 'journal', 'doi': '10.0000/s6', 'access': 'access_failed'}])
        proc, out = self._build('titleblock', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        self.assertEqual([(p['zh'], p['reason'], p['source_refs']) for p in r['pending']],
                         [('孔径分布', 'access_failed', [{'id': 'S6', 'access': 'access_failed'}])])
        self.assertIn('S6=access_failed', r['pending'][0]['reason_detail'])

    def test_add_term_bare_chinese_request_is_resolved_honestly(self):
        case = self._mini('mini-bare1', [], [self._src('S1', '这里是一段无关的全文文本。')],
                          requests=[{'id': 'R1', 'text': '尝试新增回滞环'}])
        proc, out = self._build('bare1', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        self.assertEqual([(p['zh'], p['reason']) for p in r['pending']], [('回滞环', 'unpaired_concept')])
        self.assertEqual([(c['request_id'], c['action'], c['result'], c['issue_code']) for c in r['changes']],
                         [('R1', 'add_term', 'pending_only', 'unpaired_concept')])
        case2 = self._mini('mini-bare2', [], [self._src('S1', '回滞环（hysteresis loop）在样品中表现为闭合曲线。')],
                           requests=[{'id': 'R1', 'text': '尝试新增回滞环'}])
        proc, out = self._build('bare2', case2)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        self.assertEqual([(p['zh'], p['en'], p['reason']) for p in r['pending']],
                         [('回滞环', 'hysteresis loop', 'gloss_without_definition')])
        self.assertEqual([(c['action'], c['result'], c['target_id'], c['issue_code']) for c in r['changes']],
                         [('add_term', 'pending_only', r['pending'][0]['id'], 'gloss_without_definition')])

    def test_directory_case_discovery_and_multi_case_output(self):
        root = self.tmp / 'env'
        for name, cid in (('C01', 'multi-1'), ('C02', 'multi-2')):
            sub = root / 'cases' / name
            sub.mkdir(parents=True)
            dump(sub / 'input.json', self._mini(cid, ['多硫化物（polysulfide）'], [
                self._src('S1', '多硫化物（polysulfide）是指含多个硫原子的阴离子。')]))
        out = self.tmp / 'multi-out'
        p = run_cli('build', '--case', root, '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        payload = json.loads(p.stdout)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['case_id'], 'multi-1')
        self.assertEqual(payload['case_file'], 'input.json')
        self.assertEqual(len(payload['extra_cases']), 1)
        extra = payload['extra_cases'][0]
        self.assertEqual((extra['label'], extra['case_id'], extra['out_subdir'], extra['ok']),
                         ('C02', 'multi-2', 'cases/C02', True))
        self.assertTrue((out / 'cases' / 'C02' / 'result.json').is_file())
        self.assertEqual(load(out / 'cases' / 'C02' / 'result.json')['case_id'], 'multi-2')
        self.assertEqual(load(out / 'result.json')['run_log']['inputs']['case_file'], 'input.json')
        p2 = run_cli('verify', '--case', root, '--out', out)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        self.assertTrue(json.loads(p2.stdout)['ok'])
        p3 = run_cli('inspect', '--case', root)
        self.assertEqual(p3.returncode, 0, p3.stderr)
        self.assertEqual(json.loads(p3.stdout)['case_id'], 'multi-1')
        empty = self.tmp / 'empty-dir'
        empty.mkdir()
        p4 = run_cli('build', '--case', empty, '--out', self.tmp / 'empty-out')
        self.assertEqual(p4.returncode, 2)
        self.assertIn('error[case_missing]', p4.stderr)

    def test_library_provenance_and_library_info(self):
        d = self.tmp / 'prov'
        d.mkdir()
        quote = '多硫化物（polysulfide）是指含多个硫原子的阴离子。'
        dump(d / 'case.json', {
            'case_id': 'prov-1', 'mode': 'audit', 'brief': {'domain': '虚构领域'},
            'provenance': 'provenance.json',
            'existing_library': {'version': 'v2.0（虚构）', 'source': '内部整理（虚构）', 'usage': '仅作审计输入',
                                 'terms': [{'id': 'T-001', 'zh': '多硫化物', 'en': 'polysulfide', 'subfield': '电化学',
                                            'definition': '旧定义', 'boundary': '', 'evidence_ids': ['EV-1'],
                                            'status': 'collected'}]},
            'existing_evidence': [{'id': 'EV-1', 'source_id': 'S1', 'quote': quote,
                                   'locator': 'S1#s1', 'read_scope': 'full_text'}],
            'sources': [{'id': 'S1', 'title': '多硫化物研究', 'language': 'zh', 'kind': 'journal',
                         'doi': '10.0000/prov1', 'access': 'full_text', 'text': quote}]})
        dump(d / 'provenance.json', {
            'library': {'version': 'v2.0（虚构）', 'source': '内部整理（虚构）', 'usage': '仅作审计输入'},
            'rows': [{'id': 'T-001', 'origin': '第一版整理', 'note': '待核'}]})
        out = self.tmp / 'prov-out'
        p = run_cli('build', '--case', d / 'case.json', '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(json.loads(p.stdout)['ok'])
        r = load(out / 'result.json')
        li = r['library_info']
        self.assertTrue(li['present'])
        self.assertEqual((li['version'], li['source'], li['usage'], li['provenance_file'],
                          li['row_provenance_records']), ('v2.0（虚构）', '内部整理（虚构）', '仅作审计输入',
                                                           'provenance.json', 1))
        self.assertEqual((li['rows_total'], li['kept_existing_terms'], li['new_terms'], li['pending_new']),
                         (1, 1, 0, 0))
        self.assertTrue(li['rows_digest'].startswith('sha256:'))
        self.assertEqual([row['id'] for row in li['original_rows']], ['T-001'])
        self.assertEqual(li['original_rows'][0]['definition'], '旧定义')
        self.assertIn('第一版整理', r['terms'][0]['source_note'])
        self.assertEqual((r['run_log']['inputs']['case_file'], r['run_log']['inputs']['provenance']),
                         ('case.json', 'provenance.json'))
        self.assertIn('## 既有词库资源说明', r['summary_md'])
        self.assertIn('v2.0（虚构）', r['summary_md'])
        info = ENGINE.inspect_case(d / 'case.json')
        self.assertEqual(info['library_info']['version'], 'v2.0（虚构）')
        self.assertEqual(info['provenance_file'], 'provenance.json')

    def test_public_build_example_matches_build_and_verifies(self):
        base = SKILL / 'examples' / 'public-build'
        case_path = base / 'input.json'
        raw = load(case_path)
        self.assertEqual(raw['sources'], {'path': 'sources.json'})
        self.assertEqual(raw['brief'], {'path': 'brief.json'})
        out = self.tmp / 'public-out'
        p = run_cli('build', '--case', case_path, '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        payload = json.loads(p.stdout)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['verification']['checks_run'], 15)
        self.assertEqual((payload['counts']['terms'], payload['counts']['pending'], payload['counts']['sources'],
                          payload['counts']['evidence']), (4, 4, 5, 10))
        ex = base / 'output'
        for name in ('result.json', 'terms.json', 'pending.json', 'sources.json', 'evidence.json',
                     'changes.json', 'run-log.json', 'summary.md'):
            self.assertEqual((ex / name).read_bytes(), (out / name).read_bytes(), name)
        r = load(out / 'result.json')
        self.assertEqual([(t['zh'], t['en']) for t in r['terms']],
                         [('储钠容量', 'sodium storage capacity'), ('平台区', 'plateau region'),
                          ('斜坡区', 'sloping region'), ('首次库仑效率', 'initial Coulombic efficiency')])
        self.assertEqual([(x['zh'], x['reason']) for x in r['pending']],
                         [('孔径分布', 'access_failed'), ('比表面积', 'no_academic_source'),
                          ('钠离子扩散系数', 'abstract_only'), ('闭孔', 'gloss_without_definition')])
        src = {s['id']: s for s in r['sources']}
        self.assertEqual((src['S2']['access'], src['S2']['raw_ids']), ('full_text', ['S2', 'S5']))
        self.assertEqual(r['pending'][0]['source_refs'], [{'id': 'S6', 'access': 'access_failed'}])
        pv = run_cli('verify', '--case', case_path, '--out', out)
        self.assertEqual(pv.returncode, 0, pv.stdout + pv.stderr)
        self.assertTrue(json.loads(pv.stdout)['ok'])
        self.assertTrue((base / 'README.md').is_file())
        self.assertIn('自造样例，不代表官方评分', (base / 'README.md').read_text(encoding='utf-8'))

    def test_run_explicit_multi_case_directory(self):
        root = self.tmp / 'env2'
        c1 = root / 'cases' / 'C01'
        c2 = root / 'cases' / 'C02'
        c1.mkdir(parents=True)
        c2.mkdir(parents=True)
        dump(c1 / 'input.json', self._mini('run-multi-1', ['多肽（polypeptide）'], [
            self._src('S1', '多肽（polypeptide）是指由多个氨基酸缩合而成的链。')]))
        dump(c2 / 'input.json', self._mini('run-multi-2', ['多硫化物（polysulfide）'], [
            self._src('S1', '多硫化物（polysulfide）是指含多个硫原子的阴离子。')]))
        out = self.tmp / 'run-multi-out'
        p = run_cli('run', '--case', root, '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        payload = json.loads(p.stdout)
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['case_id'], 'run-multi-1')
        self.assertEqual([(x['label'], x['case_id'], x['out_subdir'], x['ok']) for x in payload['extra_cases']],
                         [('C02', 'run-multi-2', 'cases/C02', True)])
        self.assertEqual(load(out / 'result.json')['case_id'], 'run-multi-1')
        self.assertEqual(load(out / 'cases' / 'C02' / 'result.json')['case_id'], 'run-multi-2')

    def test_sources_descriptor_index_and_card_list(self):
        d = self.tmp / 'desc'
        (d / 'source-cards').mkdir(parents=True)
        dump(d / 'sources.json', [{'id': 'S1', 'title': '虚构文献', 'language': 'zh', 'kind': 'journal',
                                   'doi': '10.0000/d1', 'access': 'full_text',
                                   'text': '多肽（polypeptide）是指由多个氨基酸缩合而成的链。'}])
        dump(d / 'input.json', {'case_id': 'desc-1', 'brief': {'domain': '虚构领域', 'concepts': ['多肽（polypeptide）']},
                                'sources': {'index': 'sources.json', 'cards_dir': 'source-cards'}})
        out = self.tmp / 'desc-out'
        p = run_cli('build', '--case', d / 'input.json', '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        r = load(out / 'result.json')
        self.assertEqual([(t['zh'], t['en']) for t in r['terms']], [('多肽', 'polypeptide')])
        self.assertEqual([s['id'] for s in r['sources']], ['S1'])
        d2 = self.tmp / 'cards-ref'
        (d2 / 'cards').mkdir(parents=True)
        lines = {'A': '多肽（polypeptide）是指由多个氨基酸缩合而成的链。', 'B': '另一些说明文字与术语无关。'}
        for sid, sent in sorted(lines.items()):
            card = '---\nid: %s\ntitle: 虚构文献%s\nlanguage: zh\nkind: journal\naccess: full_text\n---\n%s\n' % (sid, sid, sent)
            (d2 / 'cards' / (sid + '.md')).write_text(card, encoding='utf-8', newline='\n')
        dump(d2 / 'input.json', {'case_id': 'cards-1', 'brief': {'domain': '虚构领域', 'concepts': ['多肽（polypeptide）']},
                                 'sources': {'cards': ['cards/A.md', 'cards/B.md']}})
        out2 = self.tmp / 'cards-out'
        p2 = run_cli('build', '--case', d2 / 'input.json', '--out', out2)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        r2 = load(out2 / 'result.json')
        self.assertEqual([s['id'] for s in r2['sources']], ['A', 'B'])
        self.assertEqual([(t['zh'], t['en']) for t in r2['terms']], [('多肽', 'polypeptide')])
        d3 = self.tmp / 'desc-missing'
        d3.mkdir()
        dump(d3 / 'input.json', {'case_id': 'desc-miss', 'brief': {'domain': '虚构领域', 'concepts': []},
                                 'sources': {'index': 'missing-sources.json'}})
        p3 = run_cli('build', '--case', d3 / 'input.json', '--out', self.tmp / 'desc-missing-out')
        self.assertEqual(p3.returncode, 0, p3.stderr)
        r3 = load(self.tmp / 'desc-missing-out' / 'result.json')
        self.assertEqual(r3['sources'], [])
        self.assertTrue(any('wrapper descriptor' in d for d in r3['uncertainty']['diagnostics']))

    def test_demo_default_case_and_verify_without_case(self):
        out = self.tmp / 'demo-default'
        p = run_cli('demo', '--out', out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        payload = json.loads(p.stdout)
        self.assertEqual((payload['ok'], payload['case_id'], payload['verification']['checks_run']),
                         (True, 'synthetic-demo-maintain', 15))
        self.assertTrue((out / 'result.json').is_file())
        old_roots, old_cwd = UTIL.AUTO_CASE_ROOTS, os.getcwd()
        UTIL.AUTO_CASE_ROOTS = []
        os.chdir(str(self.tmp))
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = CLI.main(['verify', '--out', str(out)])
        finally:
            UTIL.AUTO_CASE_ROOTS = old_roots
            os.chdir(old_cwd)
        rep = json.loads(buf.getvalue())
        self.assertEqual((rc, rep['ok'], rep['checks_run'], rep['failed']), (0, True, 15, 0))
        p2 = run_cli('verify', '--case', self.tmp / 'nope.json', '--out', out)
        self.assertEqual(p2.returncode, 2)
        self.assertIn('error[case_missing]', p2.stderr)

    def test_bridging_old_row_mapping_corrected_merged_and_generic_request(self):
        quote = '孔容（pore volume）是指单位质量样品内部孔道的总体积，常用液氮吸附测定。'
        case = self._mini('mini-bridge', ['孔径分布（pore size distribution）', '孔容（pore volume）'], [
            self._src('S1', '孔径分布（pore size distribution）是指孔容随孔径的变化关系，可由吸附等温线计算。' + quote),
        ], requests=[{'id': 'R1', 'text': '合并重复词形'}])
        case['existing_library'] = {'terms': [
            {'id': 'T-001', 'zh': '孔容', 'en': 'pore size distribution', 'subfield': '孔结构',
             'definition': '旧表桥接映射', 'boundary': '', 'evidence_ids': ['OLD-1'], 'status': 'collected',
             'provenance': '旧表 v1'},
            {'id': 'T-002', 'zh': '孔容', 'en': 'pore volume', 'subfield': '孔结构',
             'definition': '单位质量样品内部孔道总体积', 'boundary': '', 'evidence_ids': ['OLD-2'], 'status': 'collected',
             'provenance': '旧表 v1'},
        ]}
        case['existing_evidence'] = [
            {'id': 'OLD-1', 'source_id': 'S1', 'locator': 'para1#s2', 'quote': quote, 'read_scope': 'full_text'},
            {'id': 'OLD-2', 'source_id': 'S1', 'locator': 'para1#s2', 'quote': quote, 'read_scope': 'full_text'},
        ]
        proc, out = self._build('bridge', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual((payload['ok'], payload['verification']['failed']), (True, 0))
        r = load(out / 'result.json')
        terms = {t['id']: t for t in r['terms']}
        self.assertEqual(sorted(terms), ['T-002', 'T-003'])
        self.assertEqual((terms['T-002']['zh'], terms['T-002']['en']), ('孔容', 'pore volume'))
        self.assertNotIn('pore size distribution', terms['T-002']['aliases'])
        self.assertEqual(r['pending'], [])
        rows = [(c['id'], c['request_id'], c['action'], c['target_id'], c.get('merged_ids', []), c['result'])
                for c in r['changes']]
        self.assertEqual(rows, [
            ('CH-001', '', 'correct_mapping', 'T-001', [], 'corrected'),
            ('CH-002', '', 'merge_duplicate', 'T-002', ['T-001'], 'merged'),
            ('CH-003', 'R1', 'merge_duplicate', 'T-002', ['T-001'], 'already_merged'),
        ])
        self.assertEqual(r['changes'][0]['before'], {'zh': '孔容', 'en': 'pore size distribution'})
        self.assertEqual(r['changes'][0]['after'], {'zh': '孔容', 'en': 'pore volume'})
        self.assertEqual(r['changes'][2]['before']['requested_ids'], [])
        self.assertEqual(r['changes'][2]['after']['audit_merges'], [{'target_id': 'T-002', 'merged_ids': ['T-001']}])
        cm = [i for i in r['audit_issues'] if i.get('row_id') == 'T-001' and i.get('code') == 'concept_mismatch']
        self.assertEqual(len(cm), 1)
        self.assertEqual((cm[0]['resolved'], cm[0]['merged_into']), (True, 'T-002'))
        self.assertTrue(any('existing row seed' in d and 'resolved by row audit' in d
                            for d in r['uncertainty']['diagnostics']))

    def test_missing_source_legacy_evidence_tolerated_and_recorded(self):
        src = self._src('S1', '', access='abstract_only')
        src.pop('text', None)
        src['abstract'] = '本文讨论多孔材料的吸附行为。'
        case = self._mini('mini-missing-src', ['微孔（micropore）'], [src])
        case['existing_library'] = {'terms': [
            {'id': 'T-006', 'zh': '微孔', 'en': 'micropore', 'subfield': '孔结构',
             'definition': '孔径小于2 nm的孔（旧笔记）', 'boundary': '', 'evidence_ids': ['OLD-6'],
             'status': 'collected', 'provenance': '旧笔记（非学术来源）'},
        ]}
        case['existing_evidence'] = [
            {'id': 'OLD-6', 'source_id': 'N1', 'locator': '旧笔记', 'quote': '微孔是小于2纳米的孔。', 'read_scope': 'note'},
        ]
        proc, out = self._build('missing-src', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual((payload['ok'], payload['verification']['failed']), (True, 0))
        r = load(out / 'result.json')
        self.assertEqual(r['terms'], [])
        pend = r['pending']
        self.assertEqual([(p['id'], p['original_id'], p['zh'], p['en'], p['reason']) for p in pend],
                         [('PEND-001', 'T-006', '微孔', 'micropore', 'missing_source')])
        self.assertEqual(pend[0]['source_refs'], [{'id': 'N1', 'access': 'missing'}])
        old = [e for e in r['evidence'] if e['id'] == 'OLD-6']
        self.assertEqual(len(old), 1)
        self.assertEqual((old[0]['source_id'], old[0]['quote_status']), ('N1', 'source_missing'))
        iss = [i for i in r['audit_issues'] if i.get('row_id') == 'T-006' and i.get('code') == 'source_missing']
        self.assertEqual(len(iss), 1)
        self.assertEqual([(c['action'], c['result']) for c in r['changes']],
                         [('replace_evidence', 'dropped'), ('move_to_pending', 'pending')])

    def test_task_sources_file_aliases_and_concept_object_keys(self):
        dump(self.tmp / 'sources.json', {'items': [
            self._src('S1', '微孔（micropore）是指孔径小于2 nm的孔。')]})
        case = {'case_id': 'alias-keys', 'fictional': True,
                'task': {'domain': '虚构多孔材料', 'subfield': '孔结构', 'target_count': 1,
                         'concepts': [{'name_zh': '微孔', 'name_en': 'micropore'}]},
                'sources_file': 'sources.json'}
        proc, out = self._build('alias-keys', case)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual((payload['ok'], payload['verification']['failed']), (True, 0))
        r = load(out / 'result.json')
        self.assertEqual(r['domain'], '虚构多孔材料')
        self.assertEqual(r['uncertainty']['target_count'], 1)
        self.assertEqual([(t['zh'], t['en'], t['origin']) for t in r['terms']],
                         [('微孔', 'micropore', 'new')])


if __name__ == '__main__':
    unittest.main()
