"""Regression tests for the review-citations skill (stdlib only, offline, deterministic).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_review_citations_skill.py -v

All temporary files go to a private temp directory (PUBLIC_TMP when set); the
skill directory is never written to, and every CLI call runs with -B so no
bytecode caches are created.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / 'skills' / 'review-citations'
CLI = SKILL / 'scripts' / 'review_citations.py'
ASSETS = SKILL / 'assets'
DEMO_CASE = ASSETS / 'demo_case.json'
DEMO_LABELS = ASSETS / 'demo_labels.json'
DEMO_EXTRA = ASSETS / 'demo_extra_example.json'


def run_cli(*args, cwd=None):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(CLI)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf8', cwd=cwd)


def load_json(path):
    return json.loads(Path(path).read_text('utf8'))


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
    return path


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def skill_snapshot():
    return {p.relative_to(SKILL).as_posix(): sha256_file(p)
            for p in sorted(SKILL.rglob('*')) if p.is_file()}


def has_cache(root):
    for p in Path(root).rglob('*'):
        if '__pycache__' in p.parts or p.suffix in ('.pyc', '.pyo'):
            return True
    return False


class ReviewCitationsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = os.environ.get('PUBLIC_TMP') or None
        cls._tmp = tempfile.mkdtemp(prefix='rc-test-', dir=base)
        cls.tmp = Path(cls._tmp)
        cls.skill_before = skill_snapshot()
        cls.demo_dir = cls.tmp / 'demo'
        cls.demo_proc = run_cli('demo', cls.demo_dir)
        if cls.demo_proc.returncode != 0:
            raise RuntimeError('demo failed: ' + cls.demo_proc.stdout[-600:] + cls.demo_proc.stderr[-600:])
        cls.result = load_json(cls.demo_dir / 'result.json')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def make_case(self, name, obj):
        d = self.tmp / 'cases' / name
        d.mkdir(parents=True, exist_ok=True)
        return write_json(d / 'case.json', obj)

    # -- demo / verify ---------------------------------------------------
    def test_01_demo_end_to_end(self):
        p = self.demo_proc
        self.assertEqual(p.returncode, 0, p.stdout[-500:] + p.stderr[-500:])
        self.assertIn('verification: OK', p.stdout)
        for name in ('result.json', 'report.md', 'report.html', 'verification.json', 'audit.json',
                     'compare.json', 'compare.md'):
            self.assertTrue((self.demo_dir / name).is_file(), name)
        r = self.result
        self.assertEqual(r['case_id'], 'demo-synthetic-001')
        self.assertEqual(r['status'], 'issues_found')
        self.assertEqual(r['summary']['total_findings'], len(r['findings']))
        self.assertEqual(r['summary']['total_findings'], 52)
        self.assertEqual(sum(r['summary']['by_severity'].values()), 52)
        self.assertEqual(r['summary']['claims_total'], len(r['claims']))
        self.assertEqual(r['summary']['citation_links_total'], len(r['citation_links']))
        self.assertGreaterEqual(len(r['findings']), 1)
        ver = load_json(self.demo_dir / 'verification.json')
        self.assertTrue(ver['ok'])
        self.assertEqual(ver['errors'], [])
        self.assertGreater(ver['checks']['verified_evidence_items'], 0)
        audit = load_json(self.demo_dir / 'audit.json')
        self.assertTrue(audit['verification_ok'])
        self.assertEqual(audit['case_id'], 'demo-synthetic-001')

    def test_02_demo_deterministic_bytes(self):
        out = self.tmp / 'demo_repeat'
        r = run_cli('demo', out)
        self.assertEqual(r.returncode, 0)
        for name in ('result.json', 'report.md', 'compare.json'):
            self.assertEqual(sha256_file(out / name), sha256_file(self.demo_dir / name), name)
        run_a = self.tmp / 'run_a'
        run_b = self.tmp / 'run_b'
        ra = run_cli('run', DEMO_CASE, '--out', run_a, '--fresh')
        rb = run_cli('run', DEMO_CASE, '--out', run_b, '--fresh')
        self.assertEqual(ra.returncode, 0, ra.stdout[-400:])
        self.assertEqual(rb.returncode, 0, rb.stdout[-400:])
        self.assertEqual(sha256_file(run_a / 'result.json'), sha256_file(run_b / 'result.json'))
        self.assertEqual(sha256_file(run_a / 'result.json'), sha256_file(self.demo_dir / 'result.json'))

    def test_03_verify_accepts_demo_result(self):
        r = run_cli('verify', self.demo_dir / 'result.json', DEMO_CASE)
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        self.assertIn('verification: OK', r.stdout)
        self.assertIn('0 errors', r.stdout)
        self.assertIn('checks:', r.stdout)

    def test_04_verify_detects_tampered_evidence(self):
        tam = json.loads(json.dumps(self.result))
        hit = False
        for f in tam['findings']:
            for ev in f.get('evidence') or []:
                if ev.get('verified') is True and ev.get('quote'):
                    ev['quote'] = ev['quote'] + ' TAMPERED SUFFIX'
                    hit = True
                    break
            if hit:
                break
        self.assertTrue(hit, 'demo result should contain verified evidence')
        path = self.tmp / 'tampered_evidence.json'
        write_json(path, tam)
        r = run_cli('verify', path, DEMO_CASE)
        self.assertEqual(r.returncode, 1)
        self.assertIn('verification: FAILED', r.stdout)
        self.assertIn('quote_sha256 does not match quote', r.stdout)

        tam2 = json.loads(json.dumps(self.result))
        f0 = next(f for f in tam2['findings'] if f.get('quote'))
        f0['quote'] = f0['quote'] + ' TAMPERED'
        path2 = self.tmp / 'tampered_quote.json'
        write_json(path2, tam2)
        r2 = run_cli('verify', path2, DEMO_CASE)
        self.assertEqual(r2.returncode, 1)
        self.assertIn('quote_sha256 does not match quote', r2.stdout)

    def test_05_verify_detects_case_id_summary_and_field_errors(self):
        cases = []
        tam = json.loads(json.dumps(self.result))
        tam['case_id'] = 'wrong-case-id'
        cases.append(('case_id', tam, 'case_id mismatch'))
        tam = json.loads(json.dumps(self.result))
        tam['summary']['total_findings'] = 999
        cases.append(('summary', tam, 'total_findings'))
        tam = json.loads(json.dumps(self.result))
        tam['status'] = 'not-a-status'
        cases.append(('status', tam, 'not in'))
        tam = json.loads(json.dumps(self.result))
        del tam['uncertainties']
        cases.append(('missing', tam, 'required default field missing: uncertainties'))
        tam = json.loads(json.dumps(self.result))
        tam['status'] = None
        cases.append(('null', tam, 'contract field is null'))
        for name, obj, needle in cases:
            with self.subTest(name=name):
                path = self.tmp / ('bad_' + name + '.json')
                write_json(path, obj)
                r = run_cli('verify', path, DEMO_CASE)
                self.assertEqual(r.returncode, 1, r.stdout[:300])
                self.assertIn('verification: FAILED', r.stdout)
                self.assertIn(needle, r.stdout)

    def test_06_verify_rejects_non_json_result(self):
        path = self.tmp / 'not_json_result.json'
        path.write_text('this is not json', encoding='utf8')
        r = run_cli('verify', path, DEMO_CASE)
        self.assertEqual(r.returncode, 2)
        self.assertIn('not valid JSON', r.stderr)

    # -- inspect ---------------------------------------------------------
    def test_07_inspect_text_json_and_directory(self):
        r = run_cli('inspect', DEMO_CASE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('case_id: demo-synthetic-001', r.stdout)
        self.assertIn('documents (1):', r.stdout)
        self.assertIn('sources: 9 (8 with text)', r.stdout)
        rj = run_cli('inspect', DEMO_CASE, '--json')
        self.assertEqual(rj.returncode, 0, rj.stderr)
        info = json.loads(rj.stdout)
        self.assertEqual(info['case_id'], 'demo-synthetic-001')
        self.assertEqual(len(info['documents']), 1)
        self.assertEqual(info['documents'][0]['name'], 'synthetic_paper.md')
        self.assertEqual(info['sources'], 9)
        self.assertEqual(info['sources_with_text'], 8)
        self.assertIn('issues', info['contract_fields'])
        self.assertEqual(info['input_files'][0]['role'], 'case')

        pkg = self.tmp / 'pkg'
        pkg.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEMO_CASE, pkg / 'case.json')
        (pkg / 'task.md').write_text('case_id: pkg-task-77\n# Task\nCheck the manuscript.\n', encoding='utf8')
        (pkg / 'notes.txt').write_text('Appendix notes attached next to the case file.\n', encoding='utf8')
        rd = run_cli('inspect', pkg, '--json')
        self.assertEqual(rd.returncode, 0, rd.stderr)
        dinfo = json.loads(rd.stdout)
        self.assertEqual(dinfo['case_id'], 'demo-synthetic-001')
        self.assertGreaterEqual(len(dinfo['input_files']), 3)

    # -- boundary inputs -------------------------------------------------
    def test_08_empty_case_is_partial_and_verified(self):
        case = self.make_case('empty', {})
        out = self.tmp / 'empty_out'
        r = run_cli('run', case, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-400:])
        self.assertIn('status: partial', r.stdout)
        res = load_json(out / 'result.json')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['findings'], [])
        self.assertGreater(len(res['not_checked']), 0)
        v = run_cli('verify', out / 'result.json', case)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

    def test_09_minimal_case_without_sources_does_not_crash(self):
        case = self.make_case('mini', {
            'case_id': 'mini-01',
            'manuscript': {'filename': 'mini.md',
                           'text': 'Abstract\n\nWe treated 10 patients with drug X [1] and all improved [2].\n'},
        })
        out = self.tmp / 'mini_out'
        r = run_cli('run', case, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-400:])
        res = load_json(out / 'result.json')
        self.assertEqual(res['case_id'], 'mini-01')
        self.assertIn(res['status'], ('issues_found', 'needs_review', 'partial', 'pass'))
        self.assertGreater(len(res['not_checked']), 0)
        v = run_cli('verify', out / 'result.json', case)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

    # -- contract --------------------------------------------------------
    def test_10_contract_fields_aliases_and_case_id(self):
        r = self.result
        for alias, canonical in (('issues', 'findings'), ('verdicts', 'support_table'),
                                 ('citation_verification', 'citation_links'),
                                 ('norms', 'norm_checks'), ('methodology', 'method')):
            self.assertEqual(r[alias], r[canonical], alias)
        mapping = {m['contract_field']: m for m in r['contract_mapping']}
        self.assertEqual(mapping['issues']['action'], 'aliased')
        self.assertEqual(mapping['issues']['source_field'], 'findings')
        self.assertEqual(mapping['verdicts']['source_field'], 'support_table')
        self.assertTrue(all(m.get('contract_field') for m in r['contract_mapping']))

        custom = load_json(DEMO_CASE)
        custom['case_id'] = 'custom-contract-01'
        custom['output_contract'] = {
            'required_fields': ['case_id', 'status', 'summary', 'issues', 'verdicts', 'custom_note']}
        case = self.make_case('custom', custom)
        out1 = self.tmp / 'custom_out1'
        r1 = run_cli('run', case, '--out', out1, '--fresh')
        self.assertEqual(r1.returncode, 1, r1.stdout[-400:])
        self.assertIn('contract field is null: custom_note', r1.stdout)
        res1 = load_json(out1 / 'result.json')
        self.assertEqual(res1['case_id'], 'custom-contract-01')
        self.assertEqual(res1['issues'], res1['findings'])
        self.assertIn('verdicts', res1)
        self.assertIsNone(res1.get('custom_note'))
        v1 = run_cli('verify', out1 / 'result.json', case)
        self.assertEqual(v1.returncode, 1)

        extra = write_json(self.tmp / 'custom_extra.json', {'set_fields': {'custom_note': 'manual note'}})
        out2 = self.tmp / 'custom_out2'
        r2 = run_cli('run', case, '--extra', extra, '--out', out2, '--fresh')
        self.assertEqual(r2.returncode, 0, r2.stdout[-400:] + r2.stderr[-300:])
        res2 = load_json(out2 / 'result.json')
        self.assertEqual(res2['case_id'], 'custom-contract-01')
        self.assertEqual(res2['custom_note'], 'manual note')
        v2 = run_cli('verify', out2 / 'result.json', case)
        self.assertEqual(v2.returncode, 0, v2.stdout[-300:])
        self.assertIn('verification: OK', v2.stdout)

    # -- extra / suppress / draft ---------------------------------------
    def test_11_extra_example_add_exclude_set_fields(self):
        out = self.tmp / 'extra_out'
        r = run_cli('run', DEMO_CASE, '--extra', DEMO_EXTRA, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        res = load_json(out / 'result.json')
        self.assertEqual(res['summary']['total_findings'], 51)
        self.assertEqual(len(res['findings']), 51)
        self.assertTrue(res.get('reviewer_note'))
        rec = res['change_records'][-1]
        self.assertEqual(rec['extra_added'], 1)
        self.assertEqual(rec['extra_excluded'], 2)
        manual = [f for f in res['findings'] if f['rule_id'] == 'MANUAL']
        self.assertEqual(len(manual), 1)
        self.assertFalse(any(f['rule_id'] == 'N02' and 'Code availability' in f['title'] for f in res['findings']))
        v = run_cli('verify', out / 'result.json', DEMO_CASE)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

    def test_12_extra_rejects_fabricated_quote(self):
        bad = write_json(self.tmp / 'bad_extra.json', {'add': [{
            'rule_id': 'MANUAL', 'facet': 'argument_chain', 'problem_type': 'insufficient_evidence',
            'severity': 'minor', 'title': 'fabricated', 'reason': 'r', 'suggestion': 's',
            'quote': 'this sentence is fabricated and absent from every document'}]})
        out = self.tmp / 'bad_out'
        r = run_cli('run', DEMO_CASE, '--extra', bad, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 2)
        self.assertIn('not found verbatim', r.stderr)
        self.assertFalse((out / 'result.json').exists())

    def test_13_suppress_rules_removed_and_verified(self):
        out = self.tmp / 'suppress_out'
        r = run_cli('run', DEMO_CASE, '--suppress', 'C01,N02', '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:])
        res = load_json(out / 'result.json')
        self.assertEqual(res['change_records'][-1]['suppressed_rules'], ['C01', 'N02'])
        self.assertFalse(any(f['rule_id'] in ('C01', 'N02') for f in res['findings']))
        self.assertEqual(res['summary']['total_findings'], len(res['findings']))
        self.assertLess(res['summary']['total_findings'], self.result['summary']['total_findings'])
        v = run_cli('verify', out / 'result.json', DEMO_CASE)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

    def test_14_draft_then_full_and_idempotent_rerun(self):
        out = self.tmp / 'draft_out'
        r1 = run_cli('run', DEMO_CASE, '--out', out, '--draft', '--fresh')
        self.assertEqual(r1.returncode, 0, r1.stdout[-300:])
        res1 = load_json(out / 'result.json')
        self.assertEqual(res1['status'], 'partial')
        self.assertEqual(res1['change_records'][-1]['revision'], 1)
        r2 = run_cli('run', DEMO_CASE, '--out', out)
        self.assertEqual(r2.returncode, 0, r2.stdout[-300:])
        res2 = load_json(out / 'result.json')
        self.assertEqual(res2['status'], 'issues_found')
        self.assertEqual([c['revision'] for c in res2['change_records']], [1, 2])
        before = (out / 'result.json').read_bytes()
        r3 = run_cli('run', DEMO_CASE, '--out', out)
        self.assertEqual(r3.returncode, 0, r3.stdout[-300:])
        self.assertEqual((out / 'result.json').read_bytes(), before)
        self.assertEqual([c['revision'] for c in load_json(out / 'result.json')['change_records']], [1, 2])

    # -- compare ---------------------------------------------------------
    def test_15_compare_levels_and_scores(self):
        out = self.tmp / 'compare_out'
        r = run_cli('compare', DEMO_CASE, '--labels', DEMO_LABELS, '--out', out)
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        self.assertIn('Level: naive_numbering', r.stdout)
        self.assertIn('Level: full', r.stdout)
        self.assertIn('compare written to:', r.stdout)
        self.assertTrue((out / 'compare.json').is_file())
        self.assertTrue((out / 'compare.md').is_file())
        cmp_ = load_json(out / 'compare.json')
        self.assertEqual(cmp_['case_id'], 'demo-synthetic-001')
        self.assertEqual(cmp_['level_order'], ['naive_numbering', 'numeric_only', 'full'])
        levels = cmp_['levels']
        self.assertEqual(set(levels) >= {'naive_numbering', 'numeric_only', 'full'}, True)
        self.assertEqual(levels['full']['recall'], 1.0)
        self.assertEqual(levels['full']['verdict_accuracy'], 1.0)
        self.assertLess(levels['naive_numbering']['recall'], levels['numeric_only']['recall'])
        self.assertLess(levels['numeric_only']['recall'], levels['full']['recall'])

    # -- CLI exit codes --------------------------------------------------
    def test_16_cli_exit_codes(self):
        r1 = run_cli('run', self.tmp / 'does_not_exist.json', '--out', self.tmp / 'x1')
        self.assertEqual(r1.returncode, 2)
        bad = self.tmp / 'bad_case.json'
        bad.write_text('{not valid json', encoding='utf8')
        r2 = run_cli('run', bad, '--out', self.tmp / 'x2')
        self.assertEqual(r2.returncode, 2)
        self.assertIn('error:', r2.stderr)
        r3 = run_cli('frobnicate', 'x')
        self.assertEqual(r3.returncode, 2)
        self.assertIn('usage', r3.stderr.lower())
        r4 = run_cli('run', DEMO_CASE)
        self.assertEqual(r4.returncode, 2)
        r5 = run_cli('verify', self.tmp / 'missing_result.json', DEMO_CASE)
        self.assertEqual(r5.returncode, 2)
        self.assertIn('result file not found', r5.stderr)

    # -- hygiene / portability ------------------------------------------
    def test_17_skill_directory_untouched_and_no_caches(self):
        after = skill_snapshot()
        self.assertEqual(after, self.skill_before)
        self.assertFalse(has_cache(SKILL))
        self.assertFalse(has_cache(self.demo_dir))
        self.assertTrue((SKILL / 'SKILL.md').is_file())
        self.assertTrue((SKILL / 'SUBMISSION.md').is_file())
        self.assertTrue((SKILL / 'scripts' / 'review_citations.py').is_file())
        self.assertGreaterEqual(len(after), 12)

    def test_18_relocated_copy_runs_without_cache(self):
        copy_root = self.tmp / 'skill_copy'
        shutil.copytree(SKILL, copy_root)
        cli = copy_root / 'scripts' / 'review_citations.py'
        out = self.tmp / 'relocated_demo'
        cmd = [sys.executable, '-B', '-X', 'utf8', str(cli), 'demo', str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf8', cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-300:])
        self.assertIn('verification: OK', r.stdout)
        self.assertEqual(sha256_file(out / 'result.json'), sha256_file(self.demo_dir / 'result.json'))
        self.assertFalse(has_cache(copy_root))


if __name__ == '__main__':
    unittest.main()
