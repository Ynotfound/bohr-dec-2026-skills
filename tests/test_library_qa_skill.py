"""Self-tests for the library-qa skill.

All fixtures in this file are synthetic and fictional. The CLI scripts are
executed in child Python processes with -B so no bytecode is written into the
skill directory.
"""
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / 'skills' / 'library-qa'
SCRIPTS = SKILL_DIR / 'scripts'
LQ = SCRIPTS / 'lq.py'
SAMPLE = SKILL_DIR / 'assets' / 'sample'
SAMPLE_LIB = SAMPLE / 'library'
BANNED_EXT = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf', '.docx', '.pptx', '.xlsx'}
BOM = base64.b64decode('77u/')


def run_lq(args, cwd=None):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(LQ)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, encoding='utf8', cwd=str(cwd or SKILL_DIR), timeout=180)


def materialize_sample(dest):
    dest = Path(dest)
    lib = dest / 'library'
    shutil.copytree(SAMPLE_LIB, lib)
    for b64 in sorted(lib.rglob('*.b64')):
        b64.with_suffix('').write_bytes(base64.b64decode(b64.read_text('utf8')))
        b64.unlink()
    shutil.copyfile(SAMPLE / 'case.json', dest / 'case.json')
    shutil.copyfile(SAMPLE / 'expected.json', dest / 'expected.json')
    return dest


def write_files(root, files):
    root = Path(root)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_bytes(content.encode('utf8'))
    return root


def make_case(root, files, case, extra=None):
    root = Path(root)
    lib = root / 'library'
    lib.mkdir(parents=True, exist_ok=True)
    write_files(lib, files)
    if extra:
        write_files(root, extra)
    case_path = root / 'case.json'
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
    return case_path, lib


class SkillTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='lqtest_'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_json(self, args):
        cp = run_lq(args)
        self.assertEqual(cp.returncode, 0, 'rc=%s stderr=%s' % (cp.returncode, cp.stderr[-700:]))
        return json.loads(cp.stdout), cp


class TestSkillFiles(unittest.TestCase):
    def test_skill_layout_encoding_and_limits(self):
        for name in ('SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt', 'agents/openai.yaml',
                     'references/rules.md', 'references/contract.md', 'scripts/lq.py', 'scripts/lq_bench.py',
                     'assets/sample/case.json'):
            self.assertTrue((SKILL_DIR / name).is_file(), name)
        files = sorted(p for p in SKILL_DIR.rglob('*') if p.is_file())
        self.assertLessEqual(len(files), 50)
        total = 0
        for p in files:
            rel = str(p.relative_to(SKILL_DIR))
            self.assertNotIn('__pycache__', p.relative_to(SKILL_DIR).parts, rel)
            self.assertNotIn(p.suffix.lower(), BANNED_EXT, rel)
            raw = p.read_bytes()
            self.assertLessEqual(len(raw), 500 * 1024, rel)
            self.assertFalse(raw.startswith(BOM), 'BOM found in ' + rel)
            raw.decode('utf-8')
            total += len(raw)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        skill_md = (SKILL_DIR / 'SKILL.md').read_text('utf8')
        self.assertTrue(skill_md.startswith('---\n'))
        fm = skill_md.split('---', 2)[1]
        self.assertIn('name: library-qa', fm)
        self.assertIn('description:', fm)
        self.assertIn('keywords:', fm)
        self.assertRegex(fm, '[\u4e00-\u9fff]')
        kw = [ln for ln in fm.splitlines() if ln.strip().startswith('keywords:')][0]
        self.assertRegex(kw, '[a-z]{4,}')
        gh = (SKILL_DIR / 'GITHUB_URL.txt').read_text('utf8').splitlines()
        self.assertEqual(gh, ['https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/library-qa', 'SKILL.md'])
        lic = (SKILL_DIR / 'LICENSE.txt').read_text('utf8')
        self.assertIn('MIT', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)

    def test_submission_and_docs_headings(self):
        sub = (SKILL_DIR / 'SUBMISSION.md').read_text('utf8')
        for h in ('## \u597d\u4efb\u52a1', '## \u597d\u4f5c\u54c1', '## \u597d\u6548\u679c'):
            self.assertIn(h, sub)
        self.assertIn('\u81ea\u9020\u6837\u4f8b\uff0c\u4e0d\u4ee3\u8868\u5b98\u65b9\u8bc4\u5206', sub)
        skill_md = (SKILL_DIR / 'SKILL.md').read_text('utf8')
        for token in ('verify', 'result.json', 'overlay', 'scripts/lq.py'):
            self.assertIn(token, skill_md)
        rules = (SKILL_DIR / 'references' / 'rules.md').read_text('utf8')
        self.assertIn('permission_restricted', rules)
        self.assertIn('evidence_conflict', rules)
        contract = (SKILL_DIR / 'references' / 'contract.md').read_text('utf8')
        self.assertIn('case_id', contract)


class TestSample(SkillTestBase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='lq_sample_'))
        cls.case_dir = materialize_sample(cls.tmp / 'case')
        cls.case_json = cls.case_dir / 'case.json'
        cls.lib = cls.case_dir / 'library'
        cls.out = cls.tmp / 'out'
        cls.run_cp = run_lq(['run', cls.case_json, '--out', cls.out])
        if cls.run_cp.returncode != 0:
            raise AssertionError('sample run failed: ' + cls.run_cp.stderr[-900:])
        cls.result_text = (cls.out / 'result.json').read_text('utf8')
        cls.result = json.loads(cls.result_text)
        cls.report = (cls.out / 'report.md').read_text('utf8')
        cls.expected = json.loads((cls.case_dir / 'expected.json').read_text('utf8'))
        cls.q = {q['id']: q for q in cls.result['questions']}
        cls.cites = {c['id']: c for c in cls.result['citations']}
        cls.verify_cp = run_lq(['verify', cls.case_json, '--result', cls.out / 'result.json'])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_03_inspect_and_scan(self):
        info, _ = self.run_json(['inspect', self.case_json])
        self.assertEqual(info['case_id'], 'sample-aldergrove-001')
        self.assertEqual(len(info['questions']), 7)
        scan, _ = self.run_json(['scan', self.case_json])
        c = scan['counts']
        self.assertEqual((c['files'], c['duplicates'], c['aliases'], c['version_groups']), (9, 1, 1, 1))
        gap_codes = {(g['path'], g['code']) for g in scan['gaps']}
        self.assertIn(('restricted/raw-plot-data.csv', 'permission_restricted'), gap_codes)
        self.assertIn(('scans/field-scan.pdf', 'scanned_no_text'), gap_codes)
        recs = {r['path']: r for r in scan['files']}
        r = recs['restricted/raw-plot-data.csv']
        self.assertIsNone(r['sha256'])
        self.assertEqual(r['hash_status'], 'skipped_permission')
        self.assertEqual(r['permission'], 'restricted')
        self.assertEqual(recs['copies/aldergrove_report_final_copy.md']['alias_of'], 'active/aldergrove-report-v2.md')

    def test_04_run_statuses_verify_and_report(self):
        self.assertEqual(self.result['case_id'], 'sample-aldergrove-001')
        self.assertEqual(self.result['status'], 'complete')
        ver = self.result['run_log']['verify']
        self.assertTrue(ver['ok'], ver.get('errors'))
        self.assertEqual(self.verify_cp.returncode, 0, self.verify_cp.stdout[-600:])
        rep = json.loads(self.verify_cp.stdout)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['errors'], [])
        for qid, exp in self.expected['questions'].items():
            self.assertEqual(self.q[qid]['status'], exp['status'], qid)
        cov = self.result['contract_coverage']
        self.assertEqual(len(cov), 8)
        self.assertTrue(all(v == 'present' for v in cov.values()), cov)
        cited_ids = set()
        for q in self.result['questions']:
            cited_ids.update(q['citations'])
            if q['status'] in ('answered', 'conflict', 'partial'):
                self.assertTrue(q['claims'], q['id'])
                self.assertTrue(q['citations'], q['id'])
        self.assertEqual(set(self.cites), cited_ids)
        self.assertIn('# library-qa report', self.report)
        self.assertIn('sample-aldergrove-001', self.report)

    def test_05_q1_current_version(self):
        q = self.q['q1']
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['short_answer'], '38%')
        c = self.cites[q['citations'][0]]
        self.assertEqual(c['file'], 'active/aldergrove-report-v2.md')
        self.assertEqual(c['version_state'], 'active')
        self.assertTrue(str(c['version']).endswith('2.0'))
        self.assertFalse(c['historical'])
        self.assertEqual(c['locator']['line_start'], 17)
        self.assertEqual(c['locator']['line_end'], 17)
        self.assertIn('38%', c['quote'])
        raw = (self.lib / 'active' / 'aldergrove-report-v2.md').read_bytes()
        self.assertEqual(c['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(c['match'], 'exact_substring')

    def test_06_q6_historical_version(self):
        q = self.q['q6']
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['short_answer'], '31%')
        self.assertTrue(q['historical'])
        codes = {u['code'] for u in q['uncertainties']}
        self.assertIn('historical_version_used', codes)
        self.assertIn('newer_version_exists', codes)
        for cid in q['citations']:
            c = self.cites[cid]
            self.assertEqual(c['file'], 'archive/aldergrove-report-v1.md')
            self.assertTrue(c['historical'])
            self.assertEqual(c['version_state'], 'superseded')
        quotes = ' '.join(self.cites[cid]['quote'] for cid in q['citations'])
        self.assertIn('31%', quotes)

    def test_07_q2_conflict(self):
        q = self.q['q2']
        self.assertEqual(q['status'], 'conflict')
        self.assertEqual(len(q['claims']), 2)
        self.assertEqual({cl['stance'] for cl in q['claims']}, {'conflicting'})
        groups = {self.cites[cid]['doc_group'] for cid in q['citations']}
        self.assertEqual(len(groups), 2)
        files = {self.cites[cid]['file'] for cid in q['citations']}
        self.assertEqual(files, {'active/aldergrove-report-v2.md', 'active/methods.md'})
        quotes = [self.cites[cid]['quote'] for cid in q['citations']]
        self.assertTrue(any('5.4' in s for s in quotes))
        self.assertTrue(any('5.1' in s for s in quotes))
        us = [u for u in q['uncertainties'] if u['code'] == 'evidence_conflict']
        self.assertEqual(len(us), 1)
        self.assertEqual(len(us[0]['conflicts']), 1)
        cf = us[0]['conflicts'][0]
        self.assertEqual(cf['kind'], 'numeric_mismatch')
        self.assertEqual({cf['left']['value'], cf['right']['value']}, {'5.4', '5.1'})

    def test_08_q3_and_q7_insufficient(self):
        q3 = self.q['q3']
        self.assertEqual(q3['status'], 'insufficient')
        self.assertEqual(q3['claims'], [])
        self.assertEqual(q3['citations'], [])
        self.assertEqual(q3['short_answer'], None)
        self.assertIn('insufficient_evidence', {u['code'] for u in q3['uncertainties']})
        missing = set(q3['missing_terms'])
        self.assertIn('july', missing)
        self.assertIn('rainfall', missing)
        q7 = self.q['q7']
        self.assertEqual(q7['status'], 'insufficient')
        self.assertEqual(q7['citations'], [])
        u7 = {u['code']: u for u in q7['uncertainties']}
        self.assertIn('scanned_no_text', u7)
        self.assertIn('insufficient_evidence', u7)
        self.assertEqual(u7['scanned_no_text'].get('file'), 'scans/field-scan.pdf')
        self.assertIn('depth', set(q7['missing_terms']))
        self.assertIn('insufficient_evidence', u7)
        self.assertEqual(q7['confidence'], 0.0)

    def test_09_q4_restricted_not_leaked(self):
        q4 = self.q['q4']
        self.assertEqual(q4['status'], 'insufficient')
        self.assertEqual(q4['claims'], [])
        self.assertEqual(q4['citations'], [])
        us = [u for u in q4['uncertainties'] if u['code'] == 'permission_restricted']
        self.assertEqual(len(us), 1)
        self.assertEqual(us[0].get('file'), 'restricted/raw-plot-data.csv')
        self.assertEqual(us[0].get('level'), 'high')
        self.assertNotIn('AGPLOT', self.result_text)
        self.assertNotIn('AGPLOT', self.report)
        self.assertNotIn('AGPLOT', self.verify_cp.stdout)
        restricted_lines = (self.lib / 'restricted' / 'raw-plot-data.csv').read_text('utf8').splitlines()
        for line in restricted_lines:
            if line.strip():
                self.assertNotIn(line.strip(), self.result_text)
        recs = {r['path']: r for r in self.result['library']['files']}
        rec = recs['restricted/raw-plot-data.csv']
        self.assertIsNone(rec['sha256'])
        self.assertEqual(rec['hash_status'], 'skipped_permission')
        self.assertFalse(rec['searchable'])
        self.assertFalse(rec['readable'])
        self.assertEqual(rec['paragraph_count'], 0)
        self.assertNotIn(rec['authority'], ('active', 'superseded', 'draft'))

    def test_10_q5_json_pointer(self):
        q = self.q['q5']
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['short_answer'], '11.7')
        c = self.cites[q['citations'][0]]
        self.assertEqual(c['file'], 'data/sensors.json')
        self.assertEqual(c['locator'].get('pointer'), '/readings/0')
        self.assertIn('11.7', c['quote'])
        raw = json.loads((self.lib / 'data' / 'sensors.json').read_text('utf8'))
        self.assertEqual(raw['readings'][0]['temperature_c'], 11.7)
        self.assertTrue(c['quote'] in self.q['q5']['answer'])
        self.assertEqual(c['quote'], c['quote'].strip())
        self.assertGreater(c['char_end'], c['char_start'])
    def test_11_inventory_relations(self):
        lib = self.result['library']
        recs = {r['path']: r for r in lib['files']}
        self.assertEqual(len(recs), 9)
        self.assertEqual(lib['duplicates'][0]['canonical'], 'active/aldergrove-report-v2.md')
        self.assertEqual(lib['duplicates'][0]['copies'], ['copies/aldergrove_report_final_copy.md'])
        al = lib['aliases'][0]
        self.assertEqual(al['alias'], 'copies/aldergrove_report_final_copy.md')
        self.assertEqual(al['target'], 'active/aldergrove-report-v2.md')
        self.assertTrue(al['hash_match'])
        copy = recs['copies/aldergrove_report_final_copy.md']
        self.assertEqual(copy['duplicate_of'], 'active/aldergrove-report-v2.md')
        self.assertFalse(copy['searchable'])
        self.assertNotIn(copy['authority'], ('active', 'superseded', 'draft'))
        vg = lib['version_groups']
        self.assertEqual(len(vg), 1)
        g = vg[0]
        self.assertEqual(g['doc_group'], 'id:aldergrove-report')
        self.assertEqual(g['active'], 'active/aldergrove-report-v2.md')
        states = {m['path']: m['version_state'] for m in g['members']}
        self.assertEqual(states, {'active/aldergrove-report-v2.md': 'active', 'archive/aldergrove-report-v1.md': 'superseded'})
        self.assertGreaterEqual(len(g['diffs']), 1)
        notes = lib['admin_version_notes']
        self.assertTrue(notes)
        self.assertEqual(notes[0]['file'], 'admin/version-notes.txt')
        self.assertEqual(notes[0]['supersedes'], '2.0')
        self.assertEqual(notes[0]['from'], '1.0')
        c = lib['counts']
        self.assertEqual(c['files'], 9)
        self.assertEqual(c['searchable_files'], 6)
        self.assertEqual(c['restricted_files'], 1)
        self.assertEqual(c['gaps'], 2)
        self.assertEqual(c['paragraphs'], 35)
        self.assertEqual(recs['archive/aldergrove-report-v1.md']['superseded_by'], 'active/aldergrove-report-v2.md')
        self.assertEqual(recs['active/aldergrove-report-v2.md']['authority'], 'active')
        self.assertEqual(lib['metadata_sources'][0]['path'], 'metadata.json')
        self.assertIn('title', lib['metadata_fields'])
        self.assertEqual(recs['active/aldergrove-report-v2.md']['metadata'].get('title'), 'Aldergrove Field Report (Version 2.0)')
        self.assertEqual(lib['provenance']['active/aldergrove-report-v2.md']['title'], 'Aldergrove Field Report (Version 2.0)')
        self.assertIn('markdown', lib['file_types'])
        self.assertIn('pdf', lib['file_types'])

    def test_12_determinism_byte_identical(self):
        out2 = self.tmp / 'out2'
        cp = run_lq(['run', self.case_json, '--out', out2])
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        self.assertEqual((out2 / 'result.json').read_bytes(), (self.out / 'result.json').read_bytes())
        self.assertEqual((out2 / 'report.md').read_bytes(), (self.out / 'report.md').read_bytes())


class TestMechanics(SkillTestBase):
    def _sample_ready(self):
        case_dir = materialize_sample(self.tmp / 'case')
        out = self.tmp / 'out'
        cp = run_lq(['run', case_dir / 'case.json', '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        return case_dir, out

    def test_13_overlay_valid_and_invalid(self):
        case_dir, out = self._sample_ready()
        case_json = case_dir / 'case.json'
        good_quote = 'Stream nitrate was 5.6 mg/L on the same day.'
        good = {'answers': [{'id': 'q3', 'status': 'answered', 'confidence': 0.7, 'short_answer': '5.6 mg/L', 'uncertainties': [], 'claims': [{'citations': [{'file': 'active/lab-notes.txt', 'quote': good_quote}]}]}]}
        ans = self.tmp / 'answers.json'
        ans.write_text(json.dumps(good), encoding='utf8')
        out_ov = self.tmp / 'out_ov'
        cp = run_lq(['overlay', case_json, '--result', out / 'result.json', '--answers', ans, '--out', out_ov])
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((out_ov / 'result.json').read_text('utf8'))
        q3 = {q['id']: q for q in res['questions']}['q3']
        self.assertEqual(q3['status'], 'answered')
        self.assertEqual(q3['short_answer'], '5.6 mg/L')
        self.assertTrue(q3.get('overlay_applied'))
        cl = q3['claims'][0]
        self.assertEqual(cl['basis'], 'overlay')
        self.assertEqual(cl['text'], good_quote)
        cid = cl['citations'][0]
        cite = {c['id']: c for c in res['citations']}[cid]
        self.assertEqual(cite['file'], 'active/lab-notes.txt')
        self.assertEqual(cite['quote'], good_quote)
        self.assertEqual(cite['char_end'] - cite['char_start'], len(good_quote))
        self.assertEqual(cite['match'], 'exact_substring')
        self.assertEqual(res['citations'][-1]['id'], cid)
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        cpv = run_lq(['verify', case_json, '--result', out_ov / 'result.json'])
        self.assertEqual(cpv.returncode, 0, cpv.stdout[-500:])
        self.assertTrue(any(o.get('action') == 'apply_authored_answer' and o.get('target') == 'q3' for o in res['operations']))
        self.assertNotIn('q3', res['failures_and_recovery']['insufficient'])
        base_bytes = (out / 'result.json').read_bytes()
        bad_cases = [
            ('badquote', {'answers': [{'id': 'q3', 'status': 'answered', 'claims': [{'citations': [{'file': 'active/lab-notes.txt', 'quote': 'Stream nitrate was 9.9 mg/L.'}]}]}]}, 'quote not found'),
            ('restricted', {'answers': [{'id': 'q3', 'status': 'answered', 'claims': [{'citations': [{'file': 'restricted/raw-plot-data.csv', 'quote': 'AGPLOT-01-ZQX9'}]}]}]}, 'restricted'),
            ('badcid', {'answers': [{'id': 'q3', 'status': 'answered', 'claims': [{'citations': [{'citation_id': 'c999'}]}]}]}, 'unknown citation_id'),
            ('badclaim', {'answers': [{'id': 'q3', 'status': 'answered', 'claims': [{'text': 'Invented statement.', 'citations': [{'file': 'active/lab-notes.txt', 'quote': good_quote}]}]}]}, 'not one of its cited quotes'),
        ]
        for name, payload, needle in bad_cases:
            bad = self.tmp / ('bad_' + name + '.json')
            bad.write_text(json.dumps(payload), encoding='utf8')
            out_bad = self.tmp / ('out_bad_' + name)
            cp = run_lq(['overlay', case_json, '--result', out / 'result.json', '--answers', bad, '--out', out_bad])
            self.assertEqual(cp.returncode, 2, name + ': ' + cp.stdout[-300:])
            msg = (cp.stderr + cp.stdout).lower()
            self.assertIn(needle, msg, name)
            self.assertFalse(out_bad.exists(), name)
        self.assertEqual((out / 'result.json').read_bytes(), base_bytes)
    def _verify_mutated(self, case_json, base, mutate, name):
        obj = json.loads(json.dumps(base))
        mutate(obj)
        p = self.tmp / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf8')
        cp = run_lq(['verify', case_json, '--result', p])
        return cp, json.loads(cp.stdout)

    def test_14_verify_catches_tampered_citations(self):
        case_dir, out = self._sample_ready()
        case_json = case_dir / 'case.json'
        base = json.loads((out / 'result.json').read_text('utf8'))

        def m1(o):
            o['citations'][0]['quote'] = o['citations'][0]['quote'] + ' (edited)'
        cp, rep = self._verify_mutated(case_json, base, m1, 't1.json')
        self.assertEqual(cp.returncode, 1)
        self.assertFalse(rep['ok'])
        joined = ' '.join(rep['errors'])
        self.assertTrue(any(k in joined for k in ('citation_quote_not_substring', 'citation_quote_offset_mismatch', 'claim_text_differs_from_quote')), joined[:400])

        def m2(o):
            o['citations'][0]['sha256'] = '0' * 64
        cp, rep = self._verify_mutated(case_json, base, m2, 't2.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('citation_sha_mismatch', ' '.join(rep['errors']))

        def m3(o):
            o['citations'][0]['char_start'] += 1
        cp, rep = self._verify_mutated(case_json, base, m3, 't3.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('citation_quote_offset_mismatch', ' '.join(rep['errors']))

        def m4(o):
            o['citations'][0]['locator']['paragraph'] = 999
        cp, rep = self._verify_mutated(case_json, base, m4, 't4.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('citation_paragraph_missing', ' '.join(rep['errors']))

        def m5(o):
            o['citations'] = [c for c in o['citations'][1:]]
        cp, rep = self._verify_mutated(case_json, base, m5, 't5.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('citation_reference_unknown', ' '.join(rep['errors']))

    def test_15_verify_catches_tampered_inventory(self):
        case_dir, out = self._sample_ready()
        case_json = case_dir / 'case.json'
        base = json.loads((out / 'result.json').read_text('utf8'))

        def m1(o):
            o['case_id'] = 'other-case'
        cp, rep = self._verify_mutated(case_json, base, m1, 'v1.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('case_id_mismatch', ' '.join(rep['errors']))

        def m2(o):
            for rec in o['library']['files']:
                if rec['path'] == 'archive/aldergrove-report-v1.md':
                    rec['authority'] = 'active'
        cp, rep = self._verify_mutated(case_json, base, m2, 'v2.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('file_record_mismatch', ' '.join(rep['errors']))

        def m3(o):
            o['library']['files'] = [rec for rec in o['library']['files'] if rec['path'] != 'active/methods.md']
        cp, rep = self._verify_mutated(case_json, base, m3, 'v3.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('inventory_missing_file', ' '.join(rep['errors']))

        def m4(o):
            for rec in o['library']['files']:
                if rec['path'] == 'restricted/raw-plot-data.csv':
                    rec['sha256'] = 'f' * 64
        cp, rep = self._verify_mutated(case_json, base, m4, 'v4.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('restricted_file_hash_present', ' '.join(rep['errors']))

        def m5(o):
            for q in o['questions']:
                if q['id'] == 'q1':
                    q['status'] = 'conflict'
        cp, rep = self._verify_mutated(case_json, base, m5, 'v5.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('conflict_without', ' '.join(rep['errors']))

        def m6(o):
            for q in o['questions']:
                if q['id'] == 'q4':
                    q['claims'] = [{'claim_id': 'q4-k1', 'text': 'x', 'citations': []}]
        cp, rep = self._verify_mutated(case_json, base, m6, 'v6.json')
        self.assertEqual(cp.returncode, 1)
        self.assertIn('insufficient_status_with_citations', ' '.join(rep['errors']))

    def test_16_empty_library_blocked(self):
        case_path, lib = make_case(self.tmp / 'empty', {}, {'case_id': 'empty-001', 'library': 'library', 'questions': ['What is the canopy height?']})
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertEqual(res['case_id'], 'empty-001')
        self.assertEqual(res['status'], 'blocked')
        self.assertEqual(res['library']['counts']['files'], 0)
        self.assertEqual(res['library']['files'], [])
        q = res['questions'][0]
        self.assertEqual(q['status'], 'insufficient')
        self.assertEqual(q['citations'], [])
        codes = {u['code'] for u in q['uncertainties']}
        self.assertIn('empty_library', codes)
        self.assertIn('insufficient_evidence', codes)
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertIn('empty_library', ' '.join(u['code'] for u in res['uncertainty']['items']))
        self.assertIn('blocked', (out / 'report.md').read_text('utf8'))

    def test_17_version_history_and_not_found(self):
        v1 = '---\ndoc_id: micro\nversion: "1.0"\nstatus: superseded\n---\n\n## Mesocosm report\n\nAn earlier version of the mesocosm report gave a daily irradiance of 14.2 mol.\n\nThe water temperature in the mesocosm remained at 8.5 C.\n'
        v2 = '---\ndoc_id: micro\nversion: "2.0"\nstatus: active\nsupersedes: "1.0"\n---\n\n## Mesocosm report\n\nThe daily irradiance in the mesocosm was 17.8 mol.\n\nThe water temperature in the mesocosm reached 9.1 C.\n'
        files = {'micro-v1.md': v1, 'micro-v2.md': v2}
        questions = [
            {'id': 'qa', 'question': 'What was the daily irradiance in the mesocosm?'},
            {'id': 'qb', 'question': 'What was the earlier daily irradiance in the mesocosm?'},
            {'id': 'qc', 'question': 'What was the daily irradiance in the mesocosm in version 1.0?'},
            {'id': 'qd', 'question': 'What was the daily irradiance in the mesocosm in version 9.9?'},
        ]
        case_path, lib = make_case(self.tmp / 'ver', files, {'case_id': 'ver-001', 'library': 'library', 'questions': questions})
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        cites = {c['id']: c for c in res['citations']}
        q = {x['id']: x for x in res['questions']}
        self.assertEqual(q['qa']['status'], 'answered')
        self.assertEqual(q['qa']['short_answer'], '17.8 mol')
        ca = cites[q['qa']['citations'][0]]
        self.assertEqual(ca['file'], 'micro-v2.md')
        self.assertFalse(ca['historical'])
        self.assertEqual(q['qb']['status'], 'answered')
        self.assertEqual(q['qb']['short_answer'], '14.2 mol')
        self.assertTrue(q['qb']['historical'])
        self.assertIn('historical_version_used', {u['code'] for u in q['qb']['uncertainties']})
        for cid in q['qb']['citations']:
            self.assertEqual(cites[cid]['file'], 'micro-v1.md')
            self.assertTrue(cites[cid]['historical'])
        self.assertEqual(q['qc']['status'], 'answered')
        self.assertEqual(q['qc']['short_answer'], '14.2 mol')
        self.assertEqual({cites[cid]['file'] for cid in q['qc']['citations']}, {'micro-v1.md'})
        self.assertEqual((q['qc']['search_log'] or {}).get('mode'), 'explicit_version')
        self.assertEqual(q['qd']['status'], 'insufficient')
        codes = {u['code'] for u in q['qd']['uncertainties']}
        self.assertIn('version_not_found', codes)
        self.assertIn('insufficient_evidence', codes)
        self.assertEqual(q['qd']['citations'], [])
        groups = res['library']['version_groups']
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]['active'], 'micro-v2.md')
    def test_18_docx_and_xlsx_extraction(self):
        wns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        doc_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<w:document xmlns:w="' + wns + '"><w:body>'
                   '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Incubation record</w:t></w:r></w:p>'
                   '<w:p><w:r><w:t>The soil microcosm incubation temperature was 27.5 C for all jars.</w:t></w:r></w:p>'
                   '<w:p><w:r><w:t>Jars were sealed with paraffin film overnight.</w:t></w:r></w:p>'
                   '</w:body></w:document>')
        docx_path = self.tmp / 'report.docx'
        with zipfile.ZipFile(docx_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('word/document.xml', doc_xml)
        sst = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        wb = ('<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="' + sst + '" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
              '<sheets><sheet name="Readings" sheetId="1" r:id="rId1"/></sheets></workbook>')
        rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="' + sst + '"><sheetData>'
                 '<row r="1"><c r="A1" t="inlineStr"><is><t>Plot</t></is></c><c r="B1" t="inlineStr"><is><t>Dry mass</t></is></c><c r="C1" t="inlineStr"><is><t>Replicate</t></is></c></row>'
                 '<row r="2"><c r="A2" t="inlineStr"><is><t>P1</t></is></c><c r="B2"><v>12.8</v></c><c r="C2"><v>1</v></c></row>'
                 '<row r="3"><c r="A3" t="inlineStr"><is><t>P3</t></is></c><c r="B3"><v>14.2</v></c><c r="C3"><v>2</v></c></row>'
                 '</sheetData></worksheet>')
        xlsx_path = self.tmp / 'readings.xlsx'
        with zipfile.ZipFile(xlsx_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('xl/workbook.xml', wb)
            zf.writestr('xl/_rels/workbook.xml.rels', rels)
            zf.writestr('xl/worksheets/sheet1.xml', sheet)
        files = {'docs/report.docx': docx_path.read_bytes(), 'data/readings.xlsx': xlsx_path.read_bytes()}
        questions = [
            {'id': 'qa', 'question': 'What was the soil microcosm incubation temperature in the jars?'},
            {'id': 'qb', 'question': 'What are the readings for plot P3?'},
        ]
        case_path, lib = make_case(self.tmp / 'office', files, {'case_id': 'office-001', 'library': 'library', 'questions': questions})
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        recs = {r['path']: r for r in res['library']['files']}
        self.assertEqual(recs['docs/report.docx']['extractor'], 'docx_xml')
        self.assertEqual(recs['docs/report.docx']['text_status'], 'ok')
        self.assertEqual(recs['data/readings.xlsx']['extractor'], 'xlsx_xml')
        cites = {c['id']: c for c in res['citations']}
        q = {x['id']: x for x in res['questions']}
        self.assertEqual(q['qa']['status'], 'answered')
        self.assertEqual(q['qa']['short_answer'], '27.5 C')
        ca = cites[q['qa']['citations'][0]]
        self.assertEqual(ca['file'], 'docs/report.docx')
        self.assertEqual(ca['quote'], 'The soil microcosm incubation temperature was 27.5 C for all jars.')
        self.assertEqual(q['qb']['status'], 'answered')
        self.assertEqual(q['qb']['short_answer'], '14.2')
        rows = [cites[cid] for cid in q['qb']['citations'] if cites[cid]['locator'].get('pointer') == 'Readings!row3']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['locator'].get('sheet'), 'Readings')
        self.assertEqual(rows[0]['quote'], 'Readings!row3: A3=P3; B3=14.2; C3=2')
        cpv = run_lq(['verify', case_path, '--result', out / 'result.json'])
        self.assertEqual(cpv.returncode, 0, cpv.stdout[-500:])

    def test_19_pdf_builtin_text_extraction(self):
        content = 'BT /F1 12 Tf 72 720 Td (The chamber pressure was 101.3 kPa during the run.) Tj ET'
        pdf = ('%PDF-1.4\n'
               '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n'
               '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n'
               '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n'
               '4 0 obj\n<< /Length ' + str(len(content)) + ' >>\nstream\n' + content + '\nendstream\nendobj\n'
               'trailer\n<< /Size 5 /Root 1 0 R >>\n%%EOF\n')
        filler = ('# Filler notes\n\nThe greenhouse log was updated every Friday morning.\n\n'
                  'Seed trays were labelled with pencil only.\n\nRain gauges were emptied after each storm event.\n')
        files = {'scans/pressure-log.pdf': pdf.encode('latin-1'), 'notes/filler.md': filler}
        questions = [{'id': 'qa', 'question': 'What was the chamber pressure during the run?'}]
        case_path, lib = make_case(self.tmp / 'pdftext', files, {'case_id': 'pdf-001', 'library': 'library', 'questions': questions})
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        rec = {r['path']: r for r in res['library']['files']}['scans/pressure-log.pdf']
        self.assertEqual(rec['extractor'], 'builtin_pdf_streams')
        self.assertEqual(rec['text_status'], 'ok')
        q = res['questions'][0]
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['short_answer'], '101.3 kPa')
        cites = {c['id']: c for c in res['citations']}
        c = cites[q['citations'][0]]
        self.assertEqual(c['file'], 'scans/pressure-log.pdf')
        self.assertEqual(c['quote'], 'The chamber pressure was 101.3 kPa during the run.')
        self.assertIsNone(c['locator'].get('page'))
        self.assertIn('pdf_text_best_effort', json.dumps(res['library']))

    def test_20_chinese_query_answered(self):
        doc = ('# \u6837\u5730\u8bb0\u5f55\n\n'
               '\u672c\u6b21\u8c03\u67e5\u5728\u6e7f\u5730\u5171\u8bbe\u7f6e 24 \u4e2a\u6837\u65b9\uff0c\u5206\u5e03\u4e8e 3 \u6761\u6837\u5e26\u3002\n\n'
               '\u5404\u6837\u65b9\u4e4b\u95f4\u4fdd\u6301 15 m \u7684\u95f4\u9694\uff0c\u5e76\u8bb0\u5f55\u82d4\u85d3\u6df1\u5ea6\u3002\n\n'
               '\u8c03\u67e5\u65f6\u95f4\u4e3a 2026 \u5e74 4 \u6708\uff0c\u5171\u5b8c\u6210\u4e24\u8f6e\u91cd\u590d\u6d4b\u91cf\u3002\n\n'
               '\u6837\u65b9\u7f16\u53f7\u89c4\u5219\u4e3a A-01 \u81f3 A-24\uff0c\u4fbf\u4e8e\u8de8\u7248\u672c\u6838\u5bf9\u3002\n\n'
               '\u539f\u59cb\u8bb0\u5f55\u7531\u4e24\u540d\u8c03\u67e5\u5458\u72ec\u7acb\u586b\u5199\u5e76\u590d\u6838\u3002\n')
        question = '\u672c\u6b21\u8c03\u67e5\u5171\u8bbe\u7f6e\u4e86\u591a\u5c11\u4e2a\u6837\u65b9\uff1f'
        files = {'plot-record.md': doc}
        questions = [{'id': 'q-zh', 'question': question}]
        case_path, lib = make_case(self.tmp / 'zh', files, {'case_id': 'zh-001', 'library': 'library', 'questions': questions})
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        q = res['questions'][0]
        self.assertEqual(q['status'], 'answered')
        self.assertEqual(q['short_answer'], '24')
        cites = {c['id']: c for c in res['citations']}
        c = cites[q['citations'][0]]
        self.assertEqual(c['file'], 'plot-record.md')
        self.assertEqual(c['locator'].get('paragraph'), 2)
        self.assertIn('24', c['quote'])
        self.assertIn('\u6837\u65b9', c['quote'])
        self.assertGreaterEqual(q['coverage'], 0.75)

    def test_21_broken_sources_and_missing_listed_file(self):
        metadata = {'files': [{'path': 'ghost.md', 'title': 'Ghost moss census'}], 'permissions': {'restricted.csv': 'restricted'}}
        locked_pdf = b'%PDF-1.4\n1 0 obj\n<< /Encrypt 2 0 R >>\nendobj\ntrailer\n%%EOF\n'
        files = {
            'empty.md': b'',
            'blob.bin': bytes(range(256)),
            'broken.docx': b'this is not a zip archive',
            'locked.pdf': locked_pdf,
            'restricted.csv': b'plot_id,value\nXQ-01,9.9\n',
            'ok.md': '# Notes\n\nThe weather station was serviced in May.\n\nCalibration weights were stored in the cabinet.\n',
            'metadata.json': json.dumps(metadata, ensure_ascii=False, indent=2) + '\n',
        }
        questions = [
            {'id': 'qa', 'question': 'How many moss cushions were counted in the ghost census?'},
            {'id': 'qb', 'question': 'What plot value is stored in the restricted csv?'},
        ]
        case_path, lib = make_case(self.tmp / 'broken', files, {'case_id': 'broken-001', 'library': 'library', 'questions': questions})
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-800:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        gaps = {g['path']: g['code'] for g in res['library']['gaps']}
        self.assertEqual(gaps.get('empty.md'), 'empty_file')
        self.assertEqual(gaps.get('broken.docx'), 'unreadable_file')
        self.assertEqual(gaps.get('locked.pdf'), 'encrypted_pdf')
        self.assertEqual(gaps.get('restricted.csv'), 'permission_restricted')
        self.assertEqual(gaps.get('ghost.md'), 'missing_file')
        q = {x['id']: x for x in res['questions']}
        self.assertEqual(q['qa']['status'], 'insufficient')
        ua = {(u['code'], u.get('file')) for u in q['qa']['uncertainties']}
        self.assertIn(('missing_file', 'ghost.md'), ua)
        self.assertEqual(q['qb']['status'], 'insufficient')
        ub = {u['code'] for u in q['qb']['uncertainties']}
        self.assertIn('permission_restricted', ub)
        blob = (out / 'result.json').read_text('utf8')
        self.assertNotIn('XQ-01', blob)
        self.assertEqual(res['status'], 'complete')
    def test_22_case_schema_variants_and_contract_aliases(self):
        pressure = '# Chamber run notes\n\nThe chamber pressure during the run was 101.3 kPa in the original chamber log.\n\nValves were checked before each run.\n'
        other = '# Archive index\n\nThe sample freezer was defrosted in March.\n\nBackup disks are stored in the fire safe.\n'
        root = self.tmp / 'variant'
        write_files(root / 'materials', {'pressure.md': pressure, 'other.md': other})
        case = {
            'caseId': 'variant-77',
            'docs_dir': 'materials',
            'contract': {'required_fields': ['answers', 'sources', 'unmapped_notes']},
            'queries': [
                {'qid': 'qa', 'query': 'What was the chamber pressure during the run?'},
                {'qid': 'qb', 'query': 'What was the original chamber pressure during the run?'},
            ],
        }
        case_path = root / 'case.json'
        case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding='utf8')
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertEqual(res['case_id'], 'variant-77')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual([q['id'] for q in res['questions']], ['qa', 'qb'])
        self.assertEqual(res['contract_coverage']['answers'], 'aliased_from:questions')
        self.assertEqual(res['contract_coverage']['sources'], 'aliased_from:citations')
        self.assertEqual(res['contract_coverage']['unmapped_notes'], 'unfilled_placeholder')
        self.assertEqual(res['answers'], res['questions'])
        self.assertEqual(res['sources'], res['citations'])
        self.assertIsNone(res['unmapped_notes'])
        ver = res['run_log']['verify']
        self.assertTrue(ver['ok'], ver.get('errors'))
        self.assertTrue(any('contract_field_unfilled' in w for w in ver['warnings']), ver.get('warnings'))
        self.assertEqual(res['library']['root'], '.')
        q = {x['id']: x for x in res['questions']}
        self.assertEqual(q['qa']['status'], 'answered')
        self.assertEqual(q['qb']['status'], 'answered')
        self.assertIn('no_historical_version_found', {u['code'] for u in q['qb']['uncertainties']})
        self.assertIn('contract_field_unfilled', {u['code'] for u in res['uncertainty']['items']})

    def test_23_bench_skill_beats_naive(self):
        case_dir = materialize_sample(self.tmp / 'case')
        out_json = self.tmp / 'bench.json'
        cp = run_lq(['bench', case_dir / 'case.json', '--expected', case_dir / 'expected.json', '--out', out_json])
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        rep = json.loads(out_json.read_text('utf8'))
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['expected_questions'], 7)
        s, n = rep['skill'], rep['naive']
        self.assertEqual(s['status_accuracy'], 1.0)
        self.assertEqual(s['answer_correct_rate'], 1.0)
        self.assertEqual(s['abstention_rate'], 1.0)
        self.assertEqual(s['conflict_detection_rate'], 1.0)
        self.assertEqual(s['verifiable_citation_rate'], 1.0)
        self.assertLess(n['status_accuracy'], s['status_accuracy'])
        self.assertLess(n['answer_correct_rate'], s['answer_correct_rate'])
        self.assertEqual(n['abstention_rate'], 0.0)
        self.assertEqual(n['conflict_detection_rate'], 0.0)
        self.assertEqual(n['verifiable_citation_rate'], 0.0)
        self.assertIn('| metric | naive baseline | library-qa skill |', cp.stdout)
        self.assertIn('| status accuracy |', cp.stdout)

    def test_24_bad_input_diagnostics(self):
        bad = self.tmp / 'bad.json'
        bad.write_text('{"case_id": "x", "library": ', encoding='utf8')
        cp = run_lq(['run', bad, '--out', self.tmp / 'o1'])
        self.assertEqual(cp.returncode, 2)
        self.assertIn('library-qa error:', cp.stderr)
        self.assertIn('invalid JSON', cp.stderr)
        honest = json.loads((self.tmp / 'o1' / 'result.json').read_text('utf8'))
        self.assertEqual(honest['status'], 'blocked')
        self.assertEqual(honest['questions'], [])
        self.assertEqual(honest['citations'], [])
        self.assertEqual(honest['run_log']['stage'], 'input_error')
        self.assertTrue(honest['run_log']['error'].startswith('input_error'))
        self.assertEqual(honest['run_log']['verify']['ok'], False)
        cp = run_lq(['inspect', self.tmp / 'missing_case.json'])
        self.assertEqual(cp.returncode, 2)
        self.assertIn('library-qa error:', cp.stderr)
        self.assertIn('not found', cp.stderr)
        notobj = self.tmp / 'list.json'
        notobj.write_text('[1, 2, 3]', encoding='utf8')
        cp = run_lq(['scan', notobj])
        self.assertEqual(cp.returncode, 2)
        self.assertIn('JSON object', cp.stderr)
        case_path, lib = make_case(self.tmp / 'missinglib', {'a.md': '# A\n\nSome text here.\n'}, {'case_id': 'nolib-1', 'library': 'library', 'questions': ['What does A say?']})
        shutil.rmtree(lib)
        out = self.tmp / 'o2'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-400:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertEqual(res['status'], 'blocked')
        self.assertEqual(res['library']['counts']['files'], 0)
        self.assertIn('library_key_path_missing', ' '.join(res['library']['warnings']))
        out = self.tmp / 'o3'
        cp = run_lq(['run', case_path, '--library', self.tmp / 'no_such_dir', '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-400:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertEqual(res['status'], 'blocked')
        self.assertEqual(res['library']['counts']['files'], 0)
        fails = res['failures_and_recovery']['failures']
        self.assertTrue(any(f.get('code') == 'library_root_missing' for f in fails), fails)
        self.assertIn('library_root_missing', ' '.join(res['library']['warnings']))
        badres = self.tmp / 'badresult.json'
        badres.write_text('{"case_id": "nolib-1"}', encoding='utf8')
        cp = run_lq(['verify', case_path, '--result', badres])
        self.assertEqual(cp.returncode, 1)
        vrep = json.loads(cp.stdout)
        self.assertFalse(vrep['ok'])
        self.assertTrue(vrep['errors'])


class TestHybridAdditions(SkillTestBase):
    def test_25_staged_operation_requests_keep_input_untouched(self):
        files = {
            'active/report-v1.md': '# Report v1\n\nThe soil pH averaged 5.4 in the first survey.\n',
            'active/report-v2.md': '# Report v2\n\nSoil pH averaged 5.4 across the 12 plots in the second survey.\n',
            'secret/credentials.md': 'Restricted content value 42.\n',
        }
        case = {
            'case_id': 'ops-1',
            'library': 'library',
            'permissions': {'secret/credentials.md': 'restricted'},
            'questions': [{'id': 'q1', 'question': 'What did soil pH average across the 12 plots?'}],
            'operations': [
                {'id': 'op1', 'action': 'build_index'},
                {'id': 'op2', 'action': 'delete', 'target': 'active/report-v1.md'},
                {'id': 'op3', 'action': 'rename', 'target': 'active/report-v2.md', 'params': {'new_name': 'report-final.md'}},
                {'id': 'op4', 'action': 'teleport', 'target': 'active/report-v2.md'},
            ],
        }
        case_path, lib = make_case(self.tmp / 'ops', files, case)
        before = {q.relative_to(lib).as_posix(): hashlib.sha256(q.read_bytes()).hexdigest() for q in sorted(lib.rglob('*')) if q.is_file()}
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        after = {q.relative_to(lib).as_posix(): hashlib.sha256(q.read_bytes()).hexdigest() for q in sorted(lib.rglob('*')) if q.is_file()}
        self.assertEqual(before, after)
        ops = {o['id']: o for o in res['operation_requests']}
        self.assertEqual(ops['op1']['status'], 'performed')
        self.assertEqual(ops['op2']['status'], 'performed_staged')
        self.assertTrue(ops['op2']['input_untouched'])
        self.assertTrue(ops['op2']['changes'])
        self.assertEqual(ops['op3']['status'], 'performed_staged')
        self.assertTrue(any(c.get('change') == 'staged_rename' and c.get('to') == 'active/report-final.md' for c in ops['op3']['changes']), ops['op3']['changes'])
        self.assertEqual(ops['op4']['status'], 'unsupported')
        self.assertEqual(res['status'], 'partial')
        codes = {u['code'] for u in res['uncertainty']['items']}
        self.assertIn('operation_request_limited', codes)
        self.assertIn('requested_operation', {o['action'] for o in res['operations']})
        self.assertEqual([o['id'] for o in res['run_log']['requested_operations']], ['op1', 'op2', 'op3', 'op4'])
        staged = out / 'recovered_library'
        staged_files = [q.relative_to(staged).as_posix() for q in staged.rglob('*') if q.is_file()]
        self.assertIn('active/report-final.md', staged_files)
        self.assertNotIn('active/report-v1.md', staged_files)
        self.assertFalse(any('credentials' in n for n in staged_files), staged_files)
        plan = json.loads((out / 'recovery_plan.json').read_text('utf8'))
        self.assertFalse(plan['input_library_modified'])
        self.assertEqual(len(plan['operation_requests']), 4)
        self.assertIn('Requested operations', (out / 'report.md').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))

    def test_26_derived_contract_sections_and_case_version_notes(self):
        files = {
            'report-v1.md': '# Report v1\n\nThe release pressure was 101.3 kPa in the first run.\n',
            'report-v2.md': '# Report v2\n\nThe release pressure was 101.7 kPa in the second run.\n',
        }
        case = {
            'case_id': 'derived-1',
            'library': 'library',
            'version_notes': [{'text': 'Version 2 supersedes version 1 for the report.', 'newer': 'report-v2.md', 'older': 'report-v1.md'}],
            'searches': [{'id': 's1', 'query': 'What was the release pressure in the second run?'}],
            'questions': [{'id': 'q1', 'question': 'What was the release pressure in the second run?'}],
            'output_contract': {'required_fields': ['metadata', 'permissions', 'index', 'search_results', 'recovery_plan', 'version_notes', 'summary']},
        }
        case_path, lib = make_case(self.tmp / 'derived', files, case)
        out = self.tmp / 'out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertEqual(res['status'], 'complete')
        cov = res['contract_coverage']
        for f in ('metadata', 'permissions', 'index', 'search_results', 'recovery_plan', 'version_notes', 'summary'):
            self.assertTrue(cov[f].startswith(('derived_from:', 'aliased_from:', 'present')), (f, cov[f]))
            self.assertIsNotNone(res[f])
        self.assertEqual(res['metadata']['field_names'], res['metadata']['field_names'])
        self.assertIn('report-v2.md', res['permissions']['by_file'])
        self.assertGreaterEqual(res['index']['indexed_files_count'], 1)
        self.assertEqual(res['search_results']['source'], 'search_requests')
        self.assertTrue(res['search_results']['entries'])
        self.assertIn('actions', res['recovery_plan'])
        self.assertTrue(res['library']['admin_version_notes'])
        self.assertEqual(res['run_log']['unfilled_contract_fields'], [])
        ids = {q['id']: q for q in res['questions']}
        self.assertEqual(ids['q1']['status'], 'answered')
        self.assertEqual(ids['s1']['status'], 'answered')
        self.assertIn('101.7', ids['q1']['short_answer'])
        self.assertEqual({r['path']: r['authority'] for r in res['library']['files']}['report-v2.md'], 'active')
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))

    def test_27_zero_arg_run_and_honest_partial(self):
        work = self.tmp / 'sandbox'
        make_case(work, {'a.md': '# A\n\nThe turbine speed was 3000 rpm in the test.\n'}, {'case_id': 'zero-1', 'library': 'library', 'questions': ['What was the turbine speed in the test?']})
        cp = run_lq([], cwd=work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-700:])
        res = json.loads((work / 'output' / 'result.json').read_text('utf8'))
        self.assertEqual(res['case_id'], 'zero-1')
        self.assertEqual(res['questions'][0]['status'], 'answered')
        self.assertTrue((work / 'output' / 'inventory.json').is_file())
        self.assertTrue((work / 'output' / 'catalog.json').is_file())
        self.assertTrue((work / 'output' / 'recovery_plan.json').is_file())
        self.assertEqual([q.relative_to(work / 'library').as_posix() for q in sorted((work / 'library').rglob('*')) if q.is_file()], ['a.md'])
        missing = self.tmp / 'missing'
        missing.mkdir()
        cp = run_lq([], cwd=missing)
        self.assertEqual(cp.returncode, 2)
        honest = json.loads((missing / 'output' / 'result.json').read_text('utf8'))
        self.assertEqual(honest['status'], 'blocked')
        self.assertEqual(honest['questions'], [])
        self.assertEqual(honest['run_log']['stage'], 'input_error')
        self.assertTrue(honest['run_log']['error'].startswith('input_error'))
        bad = self.tmp / 'badcase'
        bad.mkdir()
        (bad / 'case.json').write_text('{ not json', encoding='utf8')
        cp = run_lq(['run', bad / 'case.json', '--out', bad / 'out'])
        self.assertEqual(cp.returncode, 2)
        honest = json.loads((bad / 'out' / 'result.json').read_text('utf8'))
        self.assertEqual(honest['status'], 'blocked')
        self.assertEqual(honest['run_log']['stage'], 'input_error')

if __name__ == '__main__':
    unittest.main()
