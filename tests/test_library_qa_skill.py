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
        # v3: an honest fallback result is still written so a valid result.json always exists
        fb_path = self.tmp / 'o1' / 'result.json'
        self.assertTrue(fb_path.exists())
        fb = json.loads(fb_path.read_text('utf8'))
        self.assertEqual(fb['status'], 'blocked')
        self.assertEqual(fb['case_id'], 'bad')
        self.assertEqual(fb['uncertainty']['items'][0]['code'], 'input_error')
        self.assertEqual(fb['summary']['status'], 'blocked')
        self.assertEqual(fb['run_log']['stage'], 'input_error')
        self.assertTrue((self.tmp / 'o1' / 'report.md').exists())
        self.assertIn('wrote an honest partial result.json', cp.stderr)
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



class TestStructuredInputs(SkillTestBase):
    def test_25_structured_inputs_notes_searches_operations_contract(self):
        v1 = '# Cold storage protocol\n\nThe cold room temperature was set to -18 C in the first version.\n\nSamples were logged every Monday.\n'
        v2 = '# Cold storage protocol\n\nThe cold room temperature was set to -80 C in the current version.\n\nSamples were logged every day.\n'
        flog = '# Freezer log\n\nThe backup freezer was inspected in April.\n\nDoor seals were replaced in May.\n'
        metadata = {'files': [
            {'path': 'protocol_v1.md', 'title': 'Cold storage protocol', 'version': '1', 'doc_group': 'cold-storage', 'date': '2023-02-01'},
            {'path': 'protocol_v2.md', 'title': 'Cold storage protocol', 'version': '2', 'doc_group': 'cold-storage', 'date': '2024-03-15'},
            {'path': 'freezer_log.md', 'title': 'Freezer log', 'date': '2024-04-12'},
        ]}
        files = {'protocol_v1.md': v1, 'protocol_v2.md': v2, 'freezer_log.md': flog,
                 'metadata.json': json.dumps(metadata, ensure_ascii=False, indent=2) + '\n'}
        case = {
            'case_id': 'structured-25',
            'library': 'library',
            'version_notes': ['protocol_v2.md supersedes protocol_v1.md (effective 2024-03)',
                              '\u884c\u653f\u5907\u6ce8\uff1av1.0 \u88ab v2.0 \u53d6\u4ee3'],
            'searches': [
                {'id': 's1', 'query': 'cold room temperature', 'top_k': 2},
                {'id': 's2', 'query': 'CO2 scrubber maintenance schedule', 'top_k': 2},
            ],
            'operations': [
                {'id': 'op1', 'action': 'scan', 'target': 'library'},
                {'id': 'op2', 'action': 'reindex'},
                {'id': 'op3', 'action': 'delete_old_versions', 'target': 'protocol_v1.md'},
                {'id': 'op4', 'action': 'summarize_sentiment'},
            ],
            'contract': {'required_fields': ['version_notes', 'search_results', 'permissions', 'recovery_plan', 'summary_stats', 'mystery_blob']},
            'questions': [
                {'id': 'q1', 'question': 'What is the cold room temperature?'},
                {'id': 'q2', 'question': 'What was the cold room temperature in the first version?'},
                {'id': 'q3', 'question': 'When was the CO2 scrubber last serviced?'},
                {'id': 'q4', 'question': '   '},
            ],
        }
        case_path, lib = make_case(self.tmp / 'struct', files, case)
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(lib.iterdir()) if p.is_file()}
        out = self.tmp / 'struct_out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-900:])
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(lib.iterdir()) if p.is_file()}
        self.assertEqual(before, after)
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual(res['status'], 'partial')
        cov = res['contract_coverage']
        self.assertEqual(cov['version_notes'], 'derived_from:library.admin_version_notes')
        self.assertEqual(cov['search_results'], 'present')
        self.assertEqual(cov['permissions'], 'present')
        self.assertEqual(cov['recovery_plan'], 'derived_from:recovery')
        self.assertEqual(cov['summary_stats'], 'derived_from:summary')
        self.assertEqual(cov['mystery_blob'], 'unfilled_placeholder')
        self.assertIsNone(res['mystery_blob'])
        self.assertEqual(res['version_notes'], res['library']['admin_version_notes'])
        notes = res['library']['admin_version_notes']
        self.assertGreaterEqual(len(notes), 2)
        self.assertEqual(notes[0]['supersedes_file'], 'protocol_v2.md')
        self.assertEqual(notes[0]['from_file'], 'protocol_v1.md')
        self.assertEqual(notes[0]['source'], 'version_notes')
        groups = res['library']['version_groups']
        self.assertEqual(groups[0]['active'], 'protocol_v2.md')
        members = {m['path']: m for m in groups[0]['members']}
        self.assertEqual(members['protocol_v1.md']['superseded_by'], 'protocol_v2.md')
        self.assertEqual(members['protocol_v2.md']['version_state'], 'active')
        q = {x['id']: x for x in res['questions']}
        self.assertEqual(q['q1']['status'], 'answered')
        self.assertEqual(q['q2']['status'], 'answered')
        self.assertIn('-80 C', q['q1']['answer'])
        self.assertIn('[c0', q['q1']['answer'])
        self.assertIn('-18 C', q['q2']['answer'])
        self.assertTrue(q['q2']['historical'])
        self.assertIn('historical_version_used', {u['code'] for u in q['q2']['uncertainties']})
        self.assertEqual(q['q3']['status'], 'insufficient')
        self.assertEqual(q['q3']['citations'], [])
        me = q['q3']['missing_evidence']
        self.assertIsInstance(me, dict)
        for key in ('coverage', 'threshold', 'query_terms', 'missing_terms', 'related_gaps',
                    'suggested_documents', 'candidate_documents_below_threshold', 'searched_documents'):
            self.assertIn(key, me)
        self.assertIn('Missing query terms:', q['q3']['answer'])
        self.assertEqual(q['q4']['status'], 'insufficient')
        self.assertIn('empty_question', {u['code'] for u in q['q4']['uncertainties']})
        self.assertIn('empty', q['q4']['answer'].lower())
        self.assertEqual(q['q4']['search_log']['mode'], 'empty_question')
        self.assertIsNone(q['q4']['short_answer'])
        for qq in res['questions']:
            if qq['status'] == 'answered':
                self.assertTrue(qq['evidence_summary'])
                self.assertIsNone(qq['missing_evidence'])
                for cid in qq['citations']:
                    self.assertIn('[' + cid + ']', qq['answer'])
            else:
                self.assertEqual(qq['evidence_summary'], [])
        sr = res['search_results']
        self.assertEqual(sr['source'], 'search_requests')
        self.assertEqual(sr['counts'], {'requests': 2, 'with_hits': 1, 'no_match': 1, 'total_hits': 2})
        entries = {e['id']: e for e in sr['entries']}
        self.assertEqual(entries['s1']['status'], 'hits')
        self.assertEqual(entries['s1']['hit_count'], 2)
        self.assertTrue(all(h['file'] == 'protocol_v2.md' for h in entries['s1']['hits']))
        self.assertTrue(all(h['match'] == 'exact_substring' and h['quote'] for h in entries['s1']['hits']))
        self.assertEqual(entries['s2']['status'], 'no_match')
        self.assertIn('no_search_hits', {u['code'] for u in entries['s2']['uncertainties']})
        ops = {o['id']: o for o in res['operation_requests']}
        self.assertEqual(ops['op1']['status'], 'performed')
        self.assertEqual(ops['op1']['mapped_step'], 'scan_library')
        self.assertEqual(ops['op2']['mapped_step'], 'build_index')
        self.assertEqual(ops['op2']['artifact'], 'index.json')
        self.assertEqual(ops['op3']['status'], 'performed_staged')
        self.assertEqual(ops['op3']['mapped_step'], 'stage_delete')
        self.assertEqual(ops['op3']['staged_root'], 'recovered_library')
        self.assertTrue(ops['op3']['input_untouched'])
        self.assertEqual([c['path'] for c in ops['op3']['changes']], ['protocol_v1.md'])
        self.assertEqual(ops['op3']['changes'][0]['change'], 'staged_delete')
        self.assertEqual(ops['op4']['status'], 'unsupported')
        self.assertEqual(len(res['operations']), 4 + len(res['questions']) + len(res['operation_requests']))
        self.assertEqual([o['step'] for o in res['operations']], list(range(1, len(res['operations']) + 1)))
        self.assertTrue(any(o['action'] == 'requested_operation' and o['result'] == 'performed_staged' for o in res['operations']))
        staged = out / 'recovered_library'
        self.assertTrue((staged / 'protocol_v2.md').is_file())
        self.assertFalse((staged / 'protocol_v1.md').exists())
        for name in ('inventory.json', 'catalog.json', 'index.json', 'answers.json', 'recovery_plan.json'):
            self.assertTrue((out / name).is_file(), name)
        plan = json.loads((out / 'recovery_plan.json').read_text('utf8'))
        self.assertFalse(plan['input_library_modified'])
        self.assertEqual(plan['staged_copy']['root'], 'recovered_library')
        self.assertEqual(plan['staged_copy']['changes'][0]['change']['path'], 'protocol_v1.md')
        inv = json.loads((out / 'inventory.json').read_text('utf8'))
        self.assertEqual(inv['case_id'], 'structured-25')
        self.assertEqual(inv['library']['counts']['files'], 3)
        keys = list(res.keys())
        self.assertEqual(keys[:5], ['schema_version', 'skill', 'case_id', 'status', 'summary'])
        self.assertLess(keys.index('questions'), keys.index('library'))
        idx = res['index']
        self.assertEqual(idx['indexed_files_count'], 3)
        self.assertEqual(sorted(x['file'] for x in idx['indexed_files']), ['freezer_log.md', 'protocol_v1.md', 'protocol_v2.md'])
        self.assertEqual(idx['excluded_files'], [])
        self.assertEqual(res['summary']['status'], 'partial')
        self.assertEqual(res['summary']['question_statuses'], {'answered': 2, 'insufficient': 2})
        self.assertEqual(res['summary']['citations'], 2)
        self.assertEqual(res['summary']['exact_substring_citations'], 2)
        self.assertEqual(res['summary']['admin_version_notes'], len(notes))
        rec = res['recovery']
        self.assertEqual(rec['counts']['actions'], len(rec['actions']))
        self.assertEqual(rec['counts']['unresolved'], len(rec['unresolved']))
        self.assertTrue(any(u['kind'] == 'insufficient_evidence' and u.get('question') == 'q3' for u in rec['unresolved']))
        self.assertTrue(any(a['action'] == 'report_unfulfilled_request' for a in rec['actions']))
        unc_codes = {u['code'] for u in res['uncertainty']['items']}
        self.assertIn('operation_request_limited', unc_codes)
        self.assertIn('contract_field_unfilled', unc_codes)
        self.assertIn('contract_field_unfilled: mystery_blob', res['run_log']['verify']['warnings'])
        md = res['metadata']
        self.assertEqual(md['field_names'], sorted(md['field_names']))
        for key in ('title', 'date', 'version'):
            self.assertIn(key, md['field_names'])
        self.assertEqual(md['by_file']['protocol_v2.md']['title'], 'Cold storage protocol')
        perms = res['permissions']
        self.assertEqual(perms['policy'], 'restricted_sources_are_never_read')
        self.assertEqual(perms['counts']['restricted'], 0)
        self.assertEqual(perms['counts']['allowed'], 3)
        report = (out / 'report.md').read_text('utf8')
        self.assertIn('## Index, search and verification', report)




class TestRigorAndStructure(SkillTestBase):
    def test_26_abstention_explains_missing_and_empty_question(self):
        metadata = {'files': [{'path': 'ghost.md', 'title': 'Ghost plot census'}], 'permissions': {'sealed.csv': 'restricted'}}
        files = {
            'sensor_notes.md': '# Sensor notes\n\nThe bench thermometer was calibrated in June.\n\nSpare batteries are stored in drawer two.\n',
            'empty.md': b'',
            'sealed.csv': b'plot_id,nitrate\nZ-01,42\n',
            'metadata.json': json.dumps(metadata, ensure_ascii=False, indent=2) + '\n',
        }
        questions = [
            {'id': 'qa', 'question': 'What was the sealed.csv soil nitrate level for plot Z?'},
            {'id': 'qb', 'question': 'What is the soil nitrate level in plot Z?'},
            {'id': 'qe', 'question': '   '},
        ]
        case_path, lib = make_case(self.tmp / 'abstain', files, {'case_id': 'abstain-26', 'library': 'library', 'questions': questions})
        out = self.tmp / 'abstain_out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-800:])
        res_text = (out / 'result.json').read_text('utf8')
        res = json.loads(res_text)
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertNotIn('Z-01', res_text)
        q = {x['id']: x for x in res['questions']}
        qa = q['qa']
        self.assertEqual(qa['status'], 'insufficient')
        self.assertEqual(qa['claims'], [])
        self.assertEqual(qa['citations'], [])
        self.assertEqual(qa['confidence'], 0.0)
        me = qa['missing_evidence']
        self.assertIn('sealed.csv', {d['file'] for d in me['related_gaps']})
        self.assertTrue(any(d['code'] == 'permission_restricted' for d in me['related_gaps']))
        self.assertTrue(any(d['code'] == 'missing_file' for d in me['related_gaps']))
        self.assertIn('empty.md', {d['file'] for d in me['suggested_documents']})
        self.assertIn('still need checking', qa['answer'])
        self.assertIn('empty.md', qa['answer'])
        self.assertIn('Missing query terms:', qa['answer'])
        self.assertIn('sensor_notes.md', me['searched_documents'])
        qb = q['qb']
        self.assertEqual(qb['status'], 'insufficient')
        self.assertEqual(qb['citations'], [])
        self.assertTrue(qb['missing_terms'])
        self.assertIn('Missing query terms:', qb['answer'])
        self.assertIn('still need checking', qb['answer'])
        self.assertIn('sealed.csv', qb['answer'])
        self.assertIn('insufficient_evidence', {u['code'] for u in qb['uncertainties']})
        qe = q['qe']
        self.assertEqual(qe['status'], 'insufficient')
        self.assertEqual(qe['citations'], [])
        self.assertIn('empty_question', {u['code'] for u in qe['uncertainties']})
        self.assertIn('empty', qe['answer'].lower())
        self.assertEqual(qe['search_log']['mode'], 'empty_question')
        self.assertIsNone(qe['short_answer'])
        self.assertIsInstance(qe['missing_evidence'], dict)
        self.assertEqual(qe['missing_evidence']['coverage'], 0.0)
        self.assertTrue(qe['missing_evidence']['suggested_documents'])
        self.assertFalse(any('answer_missing_citation_marker' in w for w in res['run_log']['verify']['warnings']))



class TestDerivedAndTamper(SkillTestBase):
    def test_27_verify_detects_derived_section_tampering(self):
        metadata = {'files': [
            {'path': 'reactor_v1.md', 'title': 'Reactor log', 'version': '1', 'doc_group': 'reactor', 'date': '2023-01-10'},
            {'path': 'reactor_v2.md', 'title': 'Reactor log', 'version': '2', 'doc_group': 'reactor', 'date': '2024-05-02'},
        ], 'permissions': {'sealed.csv': 'restricted'}}
        files = {
            'reactor_v1.md': '# Reactor log\n\nThe reactor coolant pressure was 12 bar in the first version.\n\nInspections were weekly.\n',
            'reactor_v2.md': '# Reactor log\n\nThe reactor coolant pressure was 15 bar in the current version.\n\nInspections were daily.\n',
            'sealed.csv': b'run,reading\nR-1,77\n',
            'metadata.json': json.dumps(metadata, ensure_ascii=False, indent=2) + '\n',
        }
        case = {
            'case_id': 'tamper-27',
            'library': 'library',
            'contract': {'required_fields': ['evidence_pack', 'index_overview']},
            'searches': [{'id': 's1', 'query': 'reactor coolant pressure', 'top_k': 2}],
            'questions': [{'id': 'q1', 'question': 'What is the reactor coolant pressure?'}],
        }
        case_path, lib = make_case(self.tmp / 'tamper', files, case)
        out = self.tmp / 'tamper_out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-800:])
        base_text = (out / 'result.json').read_text('utf8')
        res = json.loads(base_text)
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual(res['contract_coverage']['evidence_pack'], 'derived_from:citations')
        self.assertEqual(res['evidence_pack'], res['citations'])
        self.assertEqual(res['contract_coverage']['index_overview'], 'derived_from:index')
        self.assertEqual(res['index_overview']['indexed_files_count'], 2)
        self.assertEqual(res['questions'][0]['status'], 'answered')
        self.assertEqual(res['permissions']['restricted_files'], ['sealed.csv'])
        self.assertEqual(res['permissions']['by_file']['sealed.csv']['content_read'], False)
        self.assertNotIn('R-1', base_text)
        self.assertEqual(res['search_results']['entries'][0]['status'], 'hits')

        def hit0(d):
            return d['search_results']['entries'][0]['hits'][0]

        mutations = [
            ('search_quote', lambda d: hit0(d).__setitem__('quote', hit0(d)['quote'] + ' extra'), 'search_hit_quote_not_substring'),
            ('search_offset', lambda d: hit0(d).__setitem__('char_end', hit0(d)['char_end'] + 1), 'search_hit_quote_offset_mismatch'),
            ('search_status', lambda d: d['search_results']['entries'][0].__setitem__('status', 'no_match'), 'search_entry_status_mismatch'),
            ('search_hitcount', lambda d: d['search_results']['entries'][0].__setitem__('hit_count', 5), 'search_entry_status_mismatch'),
            ('search_file', lambda d: hit0(d).update({'file': 'sealed.csv'}), 'search_hit_'),
            ('search_sha', lambda d: hit0(d).__setitem__('sha256', '0' * 64), 'search_hit_sha_mismatch'),
            ('summary', lambda d: d['summary'].__setitem__('question_count', 9), 'summary_mismatch'),
            ('permissions', lambda d: d['permissions'].__setitem__('restricted_files', []), 'permissions_section_mismatch'),
            ('index', lambda d: d['index'].__setitem__('indexed_files_count', 9), 'index_section_mismatch'),
            ('metadata', lambda d: d['metadata'].__setitem__('field_names', ['bogus']), 'metadata_section_mismatch'),
            ('recovery', lambda d: d['recovery']['counts'].__setitem__('actions', 99), 'recovery_section_mismatch'),
            ('coverage', lambda d: d.__setitem__('evidence_pack', None), 'contract_coverage_mismatch'),
            ('cite_version', lambda d: d['citations'][0].__setitem__('version_state', 'active' if d['citations'][0].get('version_state') != 'active' else 'superseded'), 'citation_version_metadata_mismatch'),
            ('cite_hist', lambda d: d['citations'][0].__setitem__('historical', not d['citations'][0].get('historical')), 'citation_historical_flag_mismatch'),
            ('claim_loc', lambda d: d['questions'][0]['claims'][0].__setitem__('paragraph', 99), 'claim_location_mismatch'),
        ]
        for name, mutate, prefix in mutations:
            data = json.loads(base_text)
            mutate(data)
            mp = self.tmp / ('mut_' + name + '.json')
            mp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
            cpv = run_lq(['verify', case_path, '--result', mp])
            self.assertEqual(cpv.returncode, 1, name + ': ' + cpv.stdout[-300:])
            rep = json.loads(cpv.stdout)
            self.assertFalse(rep['ok'], name)
            self.assertTrue(any(e.startswith(prefix) for e in rep['errors']), (name, prefix, rep['errors'][:8]))
        data = json.loads(base_text)
        q0 = data['questions'][0]
        q0['answer'] = q0['short_answer']
        mp = self.tmp / 'mut_marker.json'
        mp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
        cpv = run_lq(['verify', case_path, '--result', mp])
        self.assertEqual(cpv.returncode, 0, cpv.stdout[-300:])
        rep = json.loads(cpv.stdout)
        self.assertTrue(rep['ok'])
        self.assertTrue(any(w.startswith('answer_missing_citation_marker: q1') for w in rep['warnings']), rep['warnings'])



class TestInputDrivenOutputs(SkillTestBase):
    def test_28_outputs_follow_input_library(self):
        a_files = {
            'battery_notes.md': '# Formation cycle\n\nThe cell voltage plateau was 4.2 V during the formation cycle.\n\nCells were rested for two hours.\n',
            'packing_list.md': '# Packing list\n\nSpare gaskets are kept in bin seven.\n',
        }
        b_files = {
            'greenhouse.md': '# Germination trial\n\nThe nutrient reservoir temperature was held at 19 C during germination.\n\nTrays were rinsed every evening.\n',
            'calendar.md': '# Calendar\n\nSeed delivery arrives in February.\n',
        }
        pa, liba = make_case(self.tmp / 'lib_a', a_files, {'case_id': 'lib-a', 'library': 'library',
                              'questions': [{'id': 'q1', 'question': 'What was the cell voltage plateau during the formation cycle?'}]})
        pb, libb = make_case(self.tmp / 'lib_b', b_files, {'case_id': 'lib-b', 'library': 'library',
                              'questions': [{'id': 'q1', 'question': 'What was the nutrient reservoir temperature during germination?'}]})
        outa = self.tmp / 'outa'
        outb = self.tmp / 'outb'
        cpa = run_lq(['run', pa, '--out', outa])
        cpb = run_lq(['run', pb, '--out', outb])
        self.assertEqual(cpa.returncode, 0, cpa.stderr[-600:])
        self.assertEqual(cpb.returncode, 0, cpb.stderr[-600:])
        ta = (outa / 'result.json').read_text('utf8')
        tb = (outb / 'result.json').read_text('utf8')
        ra = json.loads(ta)
        rb = json.loads(tb)
        self.assertTrue(ra['run_log']['verify']['ok'], ra['run_log']['verify'].get('errors'))
        self.assertTrue(rb['run_log']['verify']['ok'], rb['run_log']['verify'].get('errors'))
        self.assertEqual(ra['case_id'], 'lib-a')
        self.assertEqual(rb['case_id'], 'lib-b')
        qa = ra['questions'][0]
        qb = rb['questions'][0]
        self.assertEqual(qa['status'], 'answered')
        self.assertEqual(qb['status'], 'answered')
        self.assertIn('4.2 V', qa['answer'])
        self.assertNotIn('19 C', qa['answer'])
        self.assertIn('19 C', qb['answer'])
        self.assertNotIn('4.2 V', qb['answer'])
        self.assertNotEqual(qa['answer'], qb['answer'])
        self.assertEqual([c['file'] for c in ra['citations']], ['battery_notes.md'])
        self.assertEqual([c['file'] for c in rb['citations']], ['greenhouse.md'])
        self.assertEqual(ra['index']['indexed_files_count'], 2)
        self.assertEqual(rb['index']['indexed_files_count'], 2)
        self.assertEqual(sorted(x['file'] for x in ra['index']['indexed_files']), ['battery_notes.md', 'packing_list.md'])
        self.assertEqual(sorted(x['file'] for x in rb['index']['indexed_files']), ['calendar.md', 'greenhouse.md'])
        self.assertEqual(ra['metadata']['field_names'], [])
        self.assertEqual(rb['metadata']['field_names'], [])
        self.assertNotEqual(ra['summary'], rb['summary'])
        self.assertEqual(ra['summary']['citations'], 1)
        self.assertEqual(rb['summary']['citations'], 1)
        ha = ra['search_results']['entries'][0]['hits'][0]
        hb = rb['search_results']['entries'][0]['hits'][0]
        self.assertIn('4.2 V', ha['quote'])
        self.assertIn('19 C', hb['quote'])
        self.assertNotIn('greenhouse', ta)
        self.assertNotIn('battery', tb)
        self.assertNotIn('nutrient', ta)
        self.assertNotIn('voltage', tb)
        rca = (outa / 'report.md').read_text('utf8')
        rcb = (outb / 'report.md').read_text('utf8')
        self.assertIn('lib-a', rca)
        self.assertNotIn('lib-b', rca)
        self.assertIn('lib-b', rcb)
        self.assertNotIn('lib-a', rcb)


class TestHarnessV3Behavior(SkillTestBase):
    def test_29_zero_arg_default_and_optional_args(self):
        work = self.tmp / 'work'
        materialize_sample(work / 'input')
        cp = run_lq([], cwd=work)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        out = work / 'output' / 'result.json'
        self.assertTrue(out.is_file())
        self.assertTrue((work / 'output' / 'report.md').is_file())
        first = json.loads(out.read_text('utf8'))
        self.assertEqual(first['case_id'], 'sample-aldergrove-001')
        self.assertEqual(first['status'], 'complete')
        self.assertTrue(first['run_log']['verify']['ok'], first['run_log']['verify'].get('errors'))
        self.assertEqual(len(first['citations']), 6)
        # explicit case without --out writes ./output relative to the working directory
        work2 = self.tmp / 'work2'
        work2.mkdir()
        cp2 = run_lq(['run', work / 'input' / 'case.json'], cwd=work2)
        self.assertEqual(cp2.returncode, 0, cp2.stderr[-600:])
        second_path = work2 / 'output' / 'result.json'
        self.assertTrue(second_path.is_file())
        self.assertEqual(second_path.read_text('utf8'), out.read_text('utf8'))

    def test_30_search_caps_and_compact_result(self):
        # derived per-question search entries are capped at 3 hits
        work = self.tmp / 'cap'
        materialize_sample(work / 'input')
        out = self.tmp / 'capout'
        cp = run_lq(['run', work / 'input' / 'case.json', '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        text = (out / 'result.json').read_text('utf8')
        res = json.loads(text)
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual(res['search_results']['source'], 'questions')
        derived = res['search_results']['entries']
        self.assertTrue(derived)
        for e in derived:
            self.assertLessEqual(len(e.get('hits') or []), 3)
        for rec in res['metadata']['by_file'].values():
            self.assertNotIn('keys', rec)
        self.assertLess(len(text.encode('utf8')), 120000)
        self.assertGreater(len(text.encode('utf8')), 20000)
        for q in res['questions']:
            cands = (q.get('search_log') or {}).get('top_candidates') or []
            self.assertLessEqual(len(cands), 3)
            for cand in cands:
                self.assertLessEqual(len(cand.get('matched_terms') or []), 8)
        # explicit search requests accept a larger top_k but are capped at 5 hits
        case = json.loads((work / 'input' / 'case.json').read_text('utf8'))
        case['searches'] = [{'id': 'sx', 'query': 'soil pH plots', 'top_k': 10}]
        (work / 'input' / 'case.json').write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
        out2 = self.tmp / 'capout2'
        cp2 = run_lq(['run', work / 'input' / 'case.json', '--out', out2])
        self.assertEqual(cp2.returncode, 0, cp2.stderr[-600:])
        res2 = json.loads((out2 / 'result.json').read_text('utf8'))
        self.assertTrue(res2['run_log']['verify']['ok'], res2['run_log']['verify'].get('errors'))
        entries = {e['id']: e for e in res2['search_results']['entries']}
        self.assertIn('sx', entries)
        self.assertLessEqual(len(entries['sx']['hits']), 5)
        self.assertGreaterEqual(len(entries['sx']['hits']), 1)


    def test_31_internal_error_writes_honest_partial(self):
        case_path, lib = make_case(self.tmp / 'boom', {'a.md': '# A\n\nThe pump pressure was 12 bar.\n'},
                                   {'case_id': 'boom-1', 'library': 'library', 'questions': ['What was the pump pressure?'],
                                    'output_contract': {'required_fields': ['case_id', 'status', 'questions', 'citations', 'extra_summary']}})
        out = self.tmp / 'boomout'
        code = ("import sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import lq, lq_answer\n"
                "def boom(*a, **k):\n"
                "    raise RuntimeError('boom')\n"
                "lq_answer.answer_questions = boom\n"
                "sys.exit(lq.main(['run', sys.argv[2], '--out', sys.argv[3]]))\n")
        cp = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', code, str(SCRIPTS), str(case_path), str(out)], capture_output=True, encoding='utf8', timeout=180)
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        self.assertIn('RuntimeError: boom', cp.stderr)
        self.assertIn('honest partial', cp.stderr)
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertEqual(res['case_id'], 'boom-1')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['summary']['status'], 'partial')
        codes = [i.get('code') for i in res['uncertainty']['items']]
        self.assertIn('skill_internal_error', codes)
        self.assertIn('extra_summary', res)
        self.assertIsNone(res['extra_summary'])
        self.assertEqual(res['contract_coverage']['extra_summary'], 'unfilled_placeholder')
        self.assertEqual(res['contract_coverage']['case_id'], 'present')
        self.assertEqual(res['run_log']['stage'], 'internal_error')
        self.assertFalse(res['run_log']['verify']['ok'])
        self.assertEqual(res['questions'], [])
        self.assertEqual(res['citations'], [])
        for key in ('library', 'permissions', 'index', 'metadata', 'recovery', 'search_results', 'summary', 'limitations'):
            self.assertIn(key, res)
        vp = run_lq(['verify', case_path, '--result', out / 'result.json'])
        self.assertEqual(vp.returncode, 1)
        self.assertNotIn('Traceback', vp.stderr)
        vrep = json.loads(vp.stdout)
        self.assertFalse(vrep['ok'])

    def test_32_root_priority_and_ancestor_guard(self):
        prio = self.tmp / 'prio'
        write_files(prio, {'workspace/decoy.md': '# Decoy\n\nThe dummy value was 1.\n',
                           'library/a.md': '# Reactor\n\nThe reactor coolant pressure was 155 bar during the test.\n'})
        case_path = prio / 'case.json'
        case_path.write_text(json.dumps({'case_id': 'prio-1', 'workspace': 'workspace', 'library': 'library',
                                         'questions': ['What was the reactor coolant pressure during the test?']}, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
        out = self.tmp / 'prio_out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual([f['path'] for f in res['library']['files']], ['a.md'])
        self.assertEqual(res['questions'][0]['status'], 'answered')
        self.assertIn('155 bar', res['questions'][0]['answer'])
        guard = self.tmp / 'ancestor'
        write_files(guard, {'library/b.md': '# Valve\n\nThe valve torque was 45 Nm.\n'})
        gcase = guard / 'case.json'
        gcase.write_text(json.dumps({'case_id': 'guard-1', 'root': '..', 'questions': ['What was the valve torque?']}, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
        gout = self.tmp / 'guard_out'
        cp2 = run_lq(['run', gcase, '--out', gout])
        self.assertEqual(cp2.returncode, 0, cp2.stderr[-600:])
        gres = json.loads((gout / 'result.json').read_text('utf8'))
        self.assertIn('library_key_skipped_not_library_root', ' '.join(gres['library']['warnings']))
        self.assertEqual(gres['library']['counts']['files'], 1)
        self.assertEqual(gres['questions'][0]['status'], 'answered')
        self.assertIn('45 Nm', gres['questions'][0]['answer'])

    def test_33_root_equals_case_dir_skips_harness_files(self):
        flat = self.tmp / 'flat'
        write_files(flat, {'a.md': '# Notes\n\nThe drying oven temperature was held at 105 C during the test.\n',
                           'task.md': '# Task\n\nAnswer the question.\n',
                           'expected.json': '{"status": "answered"}\n'})
        cpath = flat / 'my_input.json'
        cpath.write_text(json.dumps({'case_id': 'flat-1', 'library': '.', 'questions': ['What temperature was the drying oven held at during the test?']}, ensure_ascii=False, indent=2), encoding='utf8', newline='\n')
        out = self.tmp / 'flat_out'
        cp = run_lq(['run', cpath, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual([f['path'] for f in res['library']['files']], ['a.md'])
        self.assertEqual(res['questions'][0]['status'], 'answered')
        self.assertIn('105 C', res['questions'][0]['answer'])

    def test_34_verify_is_structured_when_result_is_malformed(self):
        case_path, lib = make_case(self.tmp / 'mal', {'a.md': '# A\n\nSample mass was 3 g.\n'}, {'case_id': 'mal-1', 'library': 'library', 'questions': ['What was the sample mass?']})
        weird = self.tmp / 'weird.json'
        weird.write_text('[1, 2, 3]', encoding='utf8')
        cp = run_lq(['verify', case_path, '--result', weird])
        self.assertEqual(cp.returncode, 1)
        self.assertNotIn('Traceback', cp.stderr)
        rep = json.loads(cp.stdout)
        self.assertFalse(rep['ok'])
        self.assertTrue(rep['errors'])
        bad2 = self.tmp / 'bad2.json'
        bad2.write_text(json.dumps({'case_id': 'mal-1', 'status': 'complete', 'questions': 'oops', 'library': 5, 'citations': {'x': 1}, 'run_log': [], 'uncertainty': 'x', 'summary': 3, 'permissions': [], 'index': 'x', 'metadata': 7, 'recovery': None, 'search_results': []}), encoding='utf8')
        cp2 = run_lq(['verify', case_path, '--result', bad2])
        self.assertEqual(cp2.returncode, 1)
        self.assertNotIn('Traceback', cp2.stderr)
        rep2 = json.loads(cp2.stdout)
        self.assertFalse(rep2['ok'])
        self.assertTrue(rep2['errors'])
        for key in ('ok', 'errors', 'warnings', 'checks'):
            self.assertIn(key, rep2)
        self.assertIsInstance(rep2['warnings'], list)
        self.assertIsInstance(rep2['checks'], list)

    def test_35_contract_template_container_coercion(self):
        case_path, lib = make_case(self.tmp / 'coerce', {'a.md': '# A\n\nThe oven was set to 70 C.\n'},
                                   {'case_id': 'coerce-1', 'library': 'library', 'questions': ['What temperature was the oven set to?'],
                                    'output_contract': {'fields': {'answers': {}, 'sources': []}}})
        out = self.tmp / 'coerce_out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-600:])
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual(res['status'], 'complete')
        self.assertIsInstance(res['answers'], dict)
        self.assertEqual(len(res['answers']['items']), 1)
        self.assertEqual(res['answers']['items'][0]['id'], 'q1')
        self.assertEqual(res['contract_coverage']['answers'], 'aliased_from:questions')
        self.assertIsInstance(res['sources'], list)
        self.assertEqual(res['contract_coverage']['sources'], 'aliased_from:citations')



class TestV4StagedOpsAndArtifacts(SkillTestBase):
    def _case(self):
        files = {
            'active/report.md': '# River gauging report\n\nThis field report gives a mean river discharge of 42 m3/s in March.\n\nStaff gauges were read twice daily.\n',
            'archive/report-v1.md': '# River gauging report\n\nThis field report gave a mean river discharge of 37 m3/s in March.\n',
            'copies/report-copy.md': '# River gauging report\n\nThis field report gives a mean river discharge of 42 m3/s in March.\n\nStaff gauges were read twice daily.\n',
            'notes/site.md': '# Site notes\n\nThe gauging station is downstream of the bridge.\n',
            'restricted/raw-plot.csv': 'day,flow\n01,41\n02,43\n',
            'scans/field-sheet.pdf': b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n',
        }
        meta = {'files': [
            {'path': 'active/report.md', 'title': 'River gauging report', 'version': '2', 'doc_group': 'river-report', 'status': 'active'},
            {'path': 'archive/report-v1.md', 'title': 'River gauging report', 'version': '1', 'doc_group': 'river-report', 'status': 'superseded'},
            {'path': 'copies/report-copy.md', 'title': 'River gauging report copy', 'alias_of': 'active/report.md'},
            {'path': 'notes/site.md', 'title': 'Site notes'},
            {'path': 'restricted/raw-plot.csv', 'title': 'Raw plot data (restricted)', 'tags': ['plot', 'raw']},
            {'path': 'scans/field-sheet.pdf', 'title': 'Scanned field sheet'},
        ], 'aliases': {'copies/report-copy.md': 'active/report.md'}, 'permissions': {'restricted/raw-plot.csv': 'restricted'}}
        files['metadata.json'] = json.dumps(meta, ensure_ascii=False, indent=2) + '\n'
        case = {
            'case_id': 'staged-36',
            'library': 'library',
            'operations': [
                {'id': 'op1', 'action': 'rename_file', 'target': 'notes/site.md', 'new_name': 'site-notes.md'},
                {'id': 'op2', 'action': 'move_file', 'target': 'archive/report-v1.md', 'destination': 'old'},
                {'id': 'op3', 'action': 'dedupe_duplicates', 'target': 'duplicates'},
                {'id': 'op4', 'action': 'merge_files', 'target': ['active/report.md', 'notes/site-notes.md']},
                {'id': 'op5', 'action': 'create_backup', 'target': 'active/report.md'},
                {'id': 'op6', 'action': 'update_metadata', 'target': 'catalog'},
                {'id': 'op7', 'action': 'annotate_report', 'target': 'active/report.md', 'note': 'add summary paragraph'},
            ],
            'questions': [
                {'id': 'q1', 'question': 'What was the mean river discharge in the field report for March?'},
                {'id': 'q2', 'question': 'What levels does the scanned staff gauge sheet list for the site?'},
            ],
        }
        return make_case(self.tmp / 'staged', files, case)

    def test_36_staged_mutations_never_touch_input(self):
        case_path, lib = self._case()
        before = {str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(lib.rglob('*')) if p.is_file()}
        out = self.tmp / 'staged_out'
        cp = run_lq(['run', case_path, '--out', out])
        self.assertEqual(cp.returncode, 0, cp.stderr[-900:])
        after = {str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(lib.rglob('*')) if p.is_file()}
        self.assertEqual(before, after)
        res = json.loads((out / 'result.json').read_text('utf8'))
        self.assertTrue(res['run_log']['verify']['ok'], res['run_log']['verify'].get('errors'))
        self.assertEqual(res['status'], 'complete')
        ops = {o['id']: o for o in res['operation_requests']}
        for oid in ('op1', 'op2', 'op3', 'op4', 'op5', 'op7'):
            self.assertEqual(ops[oid]['status'], 'performed_staged', oid)
            self.assertEqual(ops[oid]['staged_root'], 'recovered_library', oid)
            self.assertTrue(ops[oid]['input_untouched'], oid)
            self.assertTrue(ops[oid]['changes'], oid)
        self.assertEqual(ops['op6']['status'], 'performed')
        self.assertEqual(ops['op6']['artifact'], 'catalog.json')
        self.assertEqual([c['to'] for c in ops['op1']['changes']], ['notes/site-notes.md'])
        self.assertEqual([c['to'] for c in ops['op2']['changes']], ['old/report-v1.md'])
        kinds = [c['change'] for c in ops['op3']['changes']]
        self.assertIn('staged_remove_duplicate', kinds)
        self.assertIn('staged_write_mapping', kinds)
        self.assertIn('staged_merge', [c['change'] for c in ops['op4']['changes']])
        self.assertIn('staged_copy', [c['change'] for c in ops['op5']['changes']])
        self.assertIn('staged_queue_edit', [c['change'] for c in ops['op7']['changes']])
        for o in ops.values():
            for ch in o.get('changes') or []:
                if 'sha256' in ch:
                    self.assertEqual(len(ch['sha256']), 64)
        staged = out / 'recovered_library'
        self.assertTrue((staged / 'notes' / 'site-notes.md').is_file())
        self.assertFalse((staged / 'notes' / 'site.md').exists())
        self.assertTrue((staged / 'old' / 'report-v1.md').is_file())
        self.assertFalse((staged / 'archive' / 'report-v1.md').exists())
        self.assertFalse((staged / 'copies' / 'report-copy.md').exists())
        merged = (staged / 'active' / 'merged-report.md').read_text('utf8')
        self.assertIn('merged from active/report.md', merged)
        self.assertIn('Site notes', merged)
        self.assertTrue((staged / '_backup' / 'active' / 'report.md').is_file())
        self.assertTrue((staged / '_recovery' / 'alias_map.json').is_file())
        self.assertTrue((staged / '_recovery' / 'pending_edits.json').is_file())
        self.assertFalse((staged / 'restricted').exists())
        skipped = ops['op1']['staged_copy']['skipped']
        self.assertIn('restricted/raw-plot.csv', {s['path'] for s in skipped})
        self.assertEqual(res['recovery']['counts']['staged'], 6)
        plan = json.loads((out / 'recovery_plan.json').read_text('utf8'))
        self.assertFalse(plan['input_library_modified'])
        self.assertEqual(plan['staged_copy']['root'], 'recovered_library')
        self.assertTrue(any(c['change']['change'] == 'staged_merge' for c in plan['staged_copy']['changes']))
        report = (out / 'report.md').read_text('utf8')
        self.assertIn('## Requested operations', report)
        self.assertIn('recovered_library/', report)
        # answer precision: the weak shared word "field" must not attach a gap caveat to an answered question
        q = {x['id']: x for x in res['questions']}
        self.assertEqual(q['q1']['status'], 'answered')
        self.assertIn('42 m3/s', q['q1']['answer'])
        self.assertEqual({u['code'] for u in q['q1']['uncertainties']}, set())
        self.assertIn('scanned_no_text', {u['code'] for u in q['q2']['uncertainties']})
        sg = [u for u in q['q2']['uncertainties'] if u['code'] == 'scanned_no_text']
        self.assertEqual(sg[0].get('file'), 'scans/field-sheet.pdf')
        # determinism across runs: result, report, side artifacts and staged tree are byte-identical
        out2 = self.tmp / 'staged_out2'
        cp2 = run_lq(['run', case_path, '--out', out2])
        self.assertEqual(cp2.returncode, 0, cp2.stderr[-900:])
        for name in ('result.json', 'report.md', 'inventory.json', 'catalog.json', 'index.json', 'answers.json', 'recovery_plan.json'):
            self.assertEqual((out / name).read_bytes(), (out2 / name).read_bytes(), name)
        st1 = sorted(str(p.relative_to(out / 'recovered_library')).replace('\\', '/') for p in (out / 'recovered_library').rglob('*') if p.is_file())
        st2 = sorted(str(p.relative_to(out2 / 'recovered_library')).replace('\\', '/') for p in (out2 / 'recovered_library').rglob('*') if p.is_file())
        self.assertEqual(st1, st2)
        self.assertEqual(st1, sorted(st1))

    def test_37_planned_staged_without_output_dir(self):
        case_path, lib = make_case(self.tmp / 'plan', {'a.md': '# A\n\nThe flow rate was 5 L/min.\n'},
                                   {'case_id': 'plan-1', 'library': 'library', 'operations': [{'id': 'op1', 'action': 'rename_file', 'target': 'a.md', 'new_name': 'b.md'}],
                                    'questions': [{'id': 'q1', 'question': 'What was the flow rate?'}]})
        sys.path.insert(0, str(SCRIPTS))
        try:
            import lq
            import lq_answer
            import lq_io
            info = lq_io.detect_case(str(case_path))
            scan, _ = lq._scan(info)
            answers = lq_answer.answer_questions(scan, lq.normalize_questions(info['questions']))
            res = lq.compose_result(info, scan, answers, case_name='plan')
            self.assertEqual(res['operation_requests'][0]['status'], 'planned_staged')
            self.assertEqual(res['status'], 'partial')
            self.assertIn('operation_request_limited', {u['code'] for u in res['uncertainty']['items']})
            self.assertFalse((lib / 'b.md').exists())
            self.assertTrue((lib / 'a.md').is_file())
        finally:
            sys.path.remove(str(SCRIPTS))


if __name__ == '__main__':
    unittest.main()
