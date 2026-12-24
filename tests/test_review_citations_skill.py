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
        self.assertEqual(r['summary']['total_findings'], 60)
        self.assertEqual(sum(r['summary']['by_severity'].values()), 60)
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
        self.assertIn('sources: 10 (9 with text)', r.stdout)
        rj = run_cli('inspect', DEMO_CASE, '--json')
        self.assertEqual(rj.returncode, 0, rj.stderr)
        info = json.loads(rj.stdout)
        self.assertEqual(info['case_id'], 'demo-synthetic-001')
        self.assertEqual(len(info['documents']), 1)
        self.assertEqual(info['documents'][0]['name'], 'synthetic_paper.md')
        self.assertEqual(info['sources'], 10)
        self.assertEqual(info['sources_with_text'], 9)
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
        # unknown contract fields are derived from the completed result instead of staying null
        self.assertEqual(r1.returncode, 0, r1.stdout[-400:] + r1.stderr[-300:])
        self.assertIn('verification: OK', r1.stdout)
        res1 = load_json(out1 / 'result.json')
        self.assertEqual(res1['case_id'], 'custom-contract-01')
        self.assertEqual(res1['issues'], res1['findings'])
        self.assertIn('verdicts', res1)
        self.assertIsInstance(res1.get('custom_note'), dict)
        self.assertEqual(res1['custom_note']['case_id'], 'custom-contract-01')
        self.assertEqual(res1['custom_note']['status'], 'issues_found')
        self.assertEqual(res1['custom_note']['summary'], res1['summary'])
        m1 = {m['contract_field']: m for m in res1['contract_mapping']}
        self.assertEqual(m1['custom_note']['action'], 'derived:generic')
        self.assertTrue(any('Derived contract field(s)' in n and 'custom_note (generic)' in n
                            for n in res1['run_log']['notes']))
        v1 = run_cli('verify', out1 / 'result.json', case)
        self.assertEqual(v1.returncode, 0, v1.stdout[-300:])
        self.assertIn('verification: OK', v1.stdout)

        # explicit set_fields still wins over the derived placeholder
        extra = write_json(self.tmp / 'custom_extra.json', {'set_fields': {'custom_note': 'manual note'}})
        out2 = self.tmp / 'custom_out2'
        r2 = run_cli('run', case, '--extra', extra, '--out', out2, '--fresh')
        self.assertEqual(r2.returncode, 0, r2.stdout[-400:] + r2.stderr[-300:])
        res2 = load_json(out2 / 'result.json')
        self.assertEqual(res2['case_id'], 'custom-contract-01')
        self.assertEqual(res2['custom_note'], 'manual note')
        m2 = {m['contract_field']: m for m in res2['contract_mapping']}
        self.assertEqual(m2['custom_note']['action'], 'already_present')
        v2 = run_cli('verify', out2 / 'result.json', case)
        self.assertEqual(v2.returncode, 0, v2.stdout[-300:])
        self.assertIn('verification: OK', v2.stdout)

    # -- extra / suppress / draft ---------------------------------------
    def test_11_extra_example_add_exclude_set_fields(self):
        out = self.tmp / 'extra_out'
        r = run_cli('run', DEMO_CASE, '--extra', DEMO_EXTRA, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        res = load_json(out / 'result.json')
        self.assertEqual(res['summary']['total_findings'], 59)
        self.assertEqual(len(res['findings']), 59)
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
        self.assertEqual(cmp_['labels_total'], 60)
        self.assertEqual(cmp_['verdict_specs_total'], 17)
        self.assertEqual(levels['full']['recall'], 1.0)
        self.assertEqual(levels['full']['verdict_accuracy'], 1.0)
        self.assertEqual(levels['full']['emission_matched_ratio'], 1.0)
        self.assertEqual(levels['full']['verdict_correct'], 17)
        self.assertEqual(levels['naive_numbering']['verdict_correct'], 0)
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


    # -- reference metadata checks / D07-D11 -----------------------------
    def test_19_demo_reference_metadata_checks_and_rules(self):
        r = self.result
        rcs = r['reference_checks']
        self.assertEqual(r['summary']['reference_checks_total'], 39)
        self.assertEqual(len(rcs), 39)
        self.assertEqual(r['summary']['reference_checks_mismatched'], 4)
        mism = [x for x in rcs if x['status'] == 'mismatch']
        self.assertEqual(len(mism), 4)
        self.assertEqual(len([x for x in rcs if x['status'] == 'match']), 35)
        by = {(x['ref_id'], x['source_id'], x['field']): x for x in mism}
        for field, rv, sv in (('volume', '38', '39'), ('issue', '5', '4'), ('pages', '401-410', '405-414')):
            x = by[('12', 'S12', field)]
            self.assertEqual((x['reference_value'], x['source_value']), (rv, sv))
            self.assertIn('References', x['locator'])
        xt = by[('13', 'S4', 'title')]
        self.assertIn('Sleep hygiene', xt['reference_value'])
        self.assertIn('Cognitive therapy', xt['source_value'])
        self.assertIn('Jaccard', xt['note'])
        m16 = next(x for x in rcs if x['ref_id'] == '16' and x['field'] == 'title')
        self.assertEqual((m16['source_id'], m16['status']), ('S17', 'match'))

        def by_rule(rid):
            return [f for f in r['findings'] if f['rule_id'] == rid]

        d07 = by_rule('D07')
        self.assertEqual(len(d07), 1)
        f = d07[0]
        self.assertEqual(f['ref_id'], '12')
        self.assertEqual((f['facet'], f['severity'], f['status']), ('factual', 'minor', 'needs_review'))
        self.assertTrue(f['requires_review'])
        self.assertIn("S12 volume: reference '38' vs source '39'", f['reason'])
        self.assertEqual([e['kind'] for e in f['evidence']], ['reference', 'metadata'])
        self.assertTrue(f['evidence'][0]['verified'])
        self.assertFalse(f['evidence'][1]['verified'])
        self.assertIn('vol 39', f['evidence'][1]['quote'])
        self.assertIn('pp 405-414', f['evidence'][1]['quote'])

        d08 = by_rule('D08')
        self.assertEqual(len(d08), 1)
        f = d08[0]
        self.assertEqual(f['ref_id'], '13')
        self.assertEqual(f['severity'], 'major')
        self.assertIn('identifier points to a different work', f['title'])
        self.assertIn('source S4', f['reason'])

        d09 = by_rule('D09')
        self.assertEqual(len(d09), 1)
        self.assertEqual(d09[0]['ref_id'], '15')
        self.assertEqual(d09[0]['facet'], 'academic_norm')
        self.assertIn('Placeholder', d09[0]['reason'])

        d10 = by_rule('D10')
        self.assertEqual(len(d10), 1)
        self.assertEqual(d10[0]['ref_id'], '17')
        self.assertEqual(d10[0]['ref_ids'], ['17', '18'])
        self.assertIn('Twin & Study, 2022', d10[0]['quote'])
        self.assertEqual(d10[0]['status'], 'needs_review')

        d11 = by_rule('D11')
        self.assertEqual(len(d11), 1)
        self.assertEqual(d11[0]['ref_ids'], ['8', '14'])
        self.assertIn('near-identical titles', d11[0]['title'])
        self.assertIn('Jaccard 0.857', d11[0]['reason'])
        self.assertEqual([(e['kind'], e.get('ref_id'), e['verified']) for e in d11[0]['evidence']],
                         [('reference', '14', True)])

        self.assertTrue(any('reference/source metadata check' in u for u in r['uncertainties']))
        ver = load_json(self.demo_dir / 'verification.json')
        self.assertEqual(ver['checks']['reference_checks'], 39)

        tam = json.loads(json.dumps(r))
        tam['reference_checks'][0]['status'] = 'maybe'
        p1 = write_json(self.tmp / 'bad_refcheck_status.json', tam)
        r1 = run_cli('verify', p1, DEMO_CASE)
        self.assertEqual(r1.returncode, 1)
        self.assertIn('reference_checks[0]: invalid status', r1.stdout)
        tam = json.loads(json.dumps(r))
        tam['reference_checks'][0]['ref_id'] = '999'
        p2 = write_json(self.tmp / 'bad_refcheck_ref.json', tam)
        r2 = run_cli('verify', p2, DEMO_CASE)
        self.assertEqual(r2.returncode, 1)
        self.assertIn('reference_checks[0]: ref_id', r2.stdout)
        self.assertIn('not in references', r2.stdout)

    def test_20_citation_formats_diacritics_and_ambiguity(self):
        case = {
            'case_id': 'fmt-01',
            'manuscript': {'filename': 'fmt.md', 'text': (
                '## 1 Introduction\n\n'
                'As shown by M\u00fcller and \u00d6berg (2021), accent folding matters [1]. '
                'Smith et al. 2020 reported that accent folding matters [2]. '
                '\u738b\u4f1f\u7b49\uff082021\uff09\u62a5\u544a\u4e86\u540c\u6837\u7684\u7ed3\u679c [3]. '
                'Later work (Muller & Oberg, 2021; Lee & Park, 2019a) extended it [4]. '
                'Another paper (Lee & Park, 2019b) differs [5]. '
                'A further study (Lee & Park, 2020) followed [6]. '
                'These trials (Twin & Study, 2022) disagree [7].\n\n'
                '## References\n\n'
                '[1] J. M\u00fcller, K. \u00d6berg (2021). Accent folding in citation matching. Journal of Tests 5(2): 11-20. doi:10.5555/accent.2021.001\n'
                '[2] A. Smith, B. Brown, C. Green (2020). Multi-year author-year citation formats. Journal of Tests 6(1): 1-9. doi:10.5555/multi.2020.002\n'
                '[3] \u738b\u4f1f, \u674e\u5a1c (2021). \u4e2d\u6587\u4f5c\u8005\u5e74\u4efd\u5f15\u7528\u683c\u5f0f\u7814\u7a76. \u6d4b\u8bd5\u5b66\u62a5 12(3): 45-52. doi:10.5555/cjk.2021.003\n'
                '[4] B. Lee, C. Park (2019a). The first Lee and Park paper. Journal of Tests 7(1): 1-8. doi:10.5555/lee.2019.004\n'
                '[5] B. Lee, C. Park (2019b). The second Lee and Park paper. Journal of Tests 7(2): 9-16. doi:10.5555/lee.2019.005\n'
                '[6] B. Lee, C. Park (2020). A later Lee and Park paper. Journal of Tests 8(1): 17-24. doi:10.5555/lee.2020.006\n'
                '[7] A. Twin, B. Study (2022). First trial of compound W. Journal of Tests 9(1): 1-9. doi:10.5555/twin.2022.007\n'
                '[8] A. Twin, B. Study (2022). Second trial of compound W. Journal of Tests 9(2): 10-19. doi:10.5555/twin.2022.008\n'
                '[9] T. Placeholder (2020). Pending identifier entry. Journal of Tests 2(1): 1-5. doi:10.xxxx/pending.009\n'
                '[10] P. Alpha, Q. Beta (2018). A narrative review of microbiome-directed therapies. Fictional Reviews 2(1): 1-12. doi:10.5555/rev.2018.010\n'
                '[11] R. Gamma, S. Delta (2018). A narrative review of microbiome-directed gastrointestinal therapies. Fictional Reviews 2(2): 13-24. doi:10.5555/rev.2018.011\n'
            )},
            'sources': [{
                'source_id': 'S1', 'ref_hint': '1', 'title': 'Accent folding in citation matching',
                'authors': 'J. M\u00fcller, K. \u00d6berg', 'year': 2021, 'venue': 'Journal of Tests',
                'doi': '10.5555/accent.2021.001', 'volume': '5', 'issue': '2', 'pages': '11-20',
                'text': 'M\u00fcller and \u00d6berg showed that accent folding matters for author matching.',
            }],
        }
        case_path = self.make_case('fmt', case)
        out = self.tmp / 'fmt_out'
        r = run_cli('run', case_path, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        res = load_json(out / 'result.json')
        refs = {x['ref_id']: x for x in res['references']}
        self.assertEqual((refs['1']['volume'], refs['1']['issue'], refs['1']['pages']), ('5', '2', '11-20'))
        self.assertEqual(refs['1']['authors'], 'J. M\u00fcller, K. \u00d6berg')
        self.assertEqual((refs['3']['volume'], refs['3']['issue'], refs['3']['pages']), ('12', '3', '45-52'))
        self.assertEqual(refs['4']['year_suffix'], 'a')
        self.assertEqual(refs['5']['year_suffix'], 'b')
        self.assertEqual(refs['9']['identifier_issues'], ['placeholder_doi'])
        self.assertEqual(refs['9']['doi'], '')
        self.assertEqual(refs['9']['pages'], '1-5')

        def by_rule(rid):
            return [f for f in res['findings'] if f['rule_id'] == rid]

        # narrative / bare / CJK / suffixed author-year citations all resolve, no D06 or C01
        self.assertEqual(by_rule('D06'), [])
        self.assertEqual(by_rule('C01'), [])
        cited = {c['quote']: c['cited_ref_ids'] for c in res['claims']}

        def cited_for(sub):
            return next(v for k, v in cited.items() if sub in k)

        self.assertEqual(cited_for('As shown by M\u00fcller and \u00d6berg'), ['1'])
        self.assertEqual(cited_for('Smith et al. 2020'), ['2'])
        self.assertEqual(cited_for('\u738b\u4f1f\u7b49'), ['3'])
        self.assertEqual(cited_for('2019a'), ['1', '4'])
        self.assertEqual(cited_for('2019b'), ['5'])
        self.assertEqual(cited_for('(Lee & Park, 2020)'), ['6'])
        self.assertEqual(cited_for('Twin & Study'), ['7'])

        d10 = by_rule('D10')
        self.assertEqual(len(d10), 1)
        self.assertEqual(d10[0]['ref_ids'], ['7', '8'])
        self.assertIn('Twin & Study, 2022', d10[0]['quote'])
        d11 = by_rule('D11')
        self.assertEqual(len(d11), 1)
        self.assertEqual(d11[0]['ref_ids'], ['10', '11'])
        d09 = by_rule('D09')
        self.assertEqual([f['ref_id'] for f in d09], ['9'])
        d02 = {f['ref_id'] for f in by_rule('D02')}
        self.assertEqual(d02, {'9', '10', '11'})
        rc1 = [x for x in res['reference_checks'] if x['ref_id'] == '1']
        self.assertGreaterEqual(len(rc1), 6)
        self.assertTrue(all(x['status'] == 'match' for x in rc1))
        self.assertEqual(by_rule('D07'), [])
        self.assertEqual(by_rule('D08'), [])
        self.assertEqual(res['version_groups'], [])
        v = run_cli('verify', out / 'result.json', case_path)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

    def test_21_structured_references_and_source_conflicts(self):
        case = {
            'case_id': 'struct-01',
            'manuscript': {'filename': 'paper.md', 'text': (
                '## 1 Introduction\n\n'
                'Structured records are checked against provided metadata (Muller & Oberg, 2021) [1]. '
                'Another structured entry has a page mismatch [2].\n'
            )},
            'references': [
                {'number': 1, 'authors': 'J. M\u00fcller, K. \u00d6berg', 'year': 2021,
                 'title': 'Structured reference parsing', 'venue': 'Journal of Tests',
                 'volume': '4', 'issue': '1', 'pages': '7-15', 'doi': '10.5555/structured.2021.001'},
                {'number': 2, 'authors': 'A. Other, B. Writer', 'year': 2020,
                 'title': 'Metadata mismatch example', 'venue': 'Journal of Tests',
                 'volume': '3', 'issue': '2', 'pages': '10-20', 'doi': '10.5555/struct.2020.002'},
            ],
            'sources': [
                {'source_id': 'S1', 'ref_hint': '1', 'title': 'Structured reference parsing',
                 'authors': 'J. M\u00fcller, K. \u00d6berg', 'year': 2021, 'venue': 'Journal of Tests',
                 'doi': '10.5555/other.2021.099', 'volume': '4', 'issue': '1', 'pages': '7-15',
                 'text': 'Structured records are checked against provided metadata.'},
                {'source_id': 'S2', 'ref_hint': '2', 'title': 'Metadata mismatch example',
                 'authors': 'A. Other, B. Writer', 'year': 2020, 'venue': 'Journal of Tests',
                 'doi': '10.5555/struct.2020.002', 'volume': '3', 'issue': '2', 'pages': '11-21',
                 'text': 'Another structured entry has a page mismatch.'},
            ],
        }
        case_path = self.make_case('struct', case)
        out = self.tmp / 'struct_out'
        r = run_cli('run', case_path, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        res = load_json(out / 'result.json')
        refs = {x['ref_id']: x for x in res['references']}
        self.assertEqual((refs['1']['volume'], refs['1']['issue'], refs['1']['pages']), ('4', '1', '7-15'))
        self.assertEqual(refs['1']['doi'], '10.5555/structured.2021.001')
        self.assertEqual(refs['2']['pages'], '10-20')
        claim = next(c for c in res['claims'] if 'Structured records' in c['quote'])
        self.assertEqual(claim['cited_ref_ids'], ['1'])

        d07 = [f for f in res['findings'] if f['rule_id'] == 'D07']
        self.assertEqual(len(d07), 1)
        self.assertEqual(d07[0]['ref_id'], '2')
        self.assertIn("S2 pages: reference '10-20' vs source '11-21'", d07[0]['reason'])
        self.assertTrue(d07[0]['loc'].get('synthetic'))
        self.assertTrue(all(e['verified'] is False for e in d07[0]['evidence']))

        d08 = [f for f in res['findings'] if f['rule_id'] == 'D08']
        self.assertEqual(len(d08), 1)
        self.assertEqual(d08[0]['ref_id'], '1')
        self.assertEqual(d08[0]['title'], 'Reference identifier conflicts with the linked source record')
        self.assertIn('10.5555/other.2021.099', d08[0]['reason'])
        self.assertIn('10.5555/structured.2021.001', d08[0]['reason'])
        for f in d07 + d08:
            for ev in f.get('evidence') or []:
                self.assertFalse(ev.get('verified') is True and (ev.get('loc') or {}).get('synthetic'))

        rcs = res['reference_checks']
        self.assertEqual(res['summary']['reference_checks_total'], len(rcs))
        self.assertEqual(res['summary']['reference_checks_mismatched'], 1)
        mism = [x for x in rcs if x['status'] == 'mismatch']
        self.assertEqual(len(mism), 1)
        self.assertEqual((mism[0]['ref_id'], mism[0]['source_id'], mism[0]['field'],
                          mism[0]['reference_value'], mism[0]['source_value']),
                         ('2', 'S2', 'pages', '10-20', '11-21'))
        trow = next(x for x in rcs if x['ref_id'] == '2' and x['field'] == 'title')
        self.assertEqual(trow['status'], 'match')
        self.assertIn('Jaccard 1.00', trow['note'])
        v = run_cli('verify', out / 'result.json', case_path)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

    def test_22_edge_inputs_paths_spaces_garbled_long_and_empty_sections(self):
        # directory and file names with spaces, garbled characters, missing numbers
        d = self.tmp / 'dir with spaces' / 'case pkg'
        d.mkdir(parents=True, exist_ok=True)
        space_case = {
            'case_id': 'space-01',
            'manuscript': {'filename': 'paper one.md', 'text': (
                '## 1 Introduction\n\n'
                'We cite a missing source [99] and an existing entry [1]. \ufffd\ufffd\ufffd garbled block [2].\n\n'
                '## References\n\n'
                '[1] A. Author (2020). A short entry with no identifier or venue.\n'
            )},
        }
        write_json(d / 'case.json', space_case)
        (d / 'task.md').write_text('# Task\nReview citations.\n', encoding='utf8')
        out = self.tmp / 'space out' / 'nested dir'
        r = run_cli('run', d, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        res = load_json(out / 'result.json')
        self.assertEqual(res['case_id'], 'space-01')
        self.assertEqual(res['summary']['references_total'], 1)
        c01 = [f for f in res['findings'] if f['rule_id'] == 'C01']
        self.assertTrue(any('[99]' in f['reason'] for f in c01))
        self.assertTrue(any('[2]' in f['reason'] for f in c01))
        v = run_cli('verify', out / 'result.json', d)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

        # very long manuscript (~30k chars, 300 sentences)
        paras = ' '.join('In cohort %d, compound Y reduced marker Z by %d%% in adults with condition C [1].'
                         % (i + 1, 10 + i % 5) for i in range(300))
        long_case = {
            'case_id': 'long-01',
            'manuscript': {'filename': 'long paper.md', 'text': (
                '## 1 Introduction\n\n' + paras + '\n\n## References\n\n'
                '[1] A. Author (2020). A long synthetic study of compound Y. Journal of Tests 1(1): 1-9. doi:10.5555/long.2020.001\n'
            )},
        }
        long_path = self.make_case('long', long_case)
        long_out = self.tmp / 'long_out'
        rl = run_cli('run', long_path, '--out', long_out, '--fresh')
        self.assertEqual(rl.returncode, 0, rl.stdout[-400:] + rl.stderr[-300:])
        lres = load_json(long_out / 'result.json')
        self.assertEqual(lres['summary']['references_total'], 1)
        self.assertGreaterEqual(lres['summary']['claims_total'], 50)
        vl = run_cli('verify', long_out / 'result.json', long_path)
        self.assertEqual(vl.returncode, 0, vl.stdout[-300:])
        self.assertIn('verification: OK', vl.stdout)

        # empty references section does not crash and stays verifiable
        empty_case = {
            'case_id': 'emptyrefs-01',
            'manuscript': {'filename': 'empty_refs.md', 'text': '## 1 Introduction\n\nNo citations here.\n\n## References\n\n'},
        }
        empty_path = self.make_case('emptyrefs', empty_case)
        empty_out = self.tmp / 'emptyrefs_out'
        re_ = run_cli('run', empty_path, '--out', empty_out, '--fresh')
        self.assertEqual(re_.returncode, 0, re_.stdout[-400:] + re_.stderr[-300:])
        eres = load_json(empty_out / 'result.json')
        self.assertEqual(eres['summary']['references_total'], 0)
        self.assertEqual(eres['reference_checks'], [])
        ve = run_cli('verify', empty_out / 'result.json', empty_path)
        self.assertEqual(ve.returncode, 0, ve.stdout[-300:])
        self.assertIn('verification: OK', ve.stdout)


    def test_23_real_world_formats_style_guard_and_per_link_e02(self):
        def run_case(name, text):
            case = {'case_id': name, 'manuscript': {'filename': name + '.md', 'text': text}}
            path = self.make_case(name, case)
            out = self.tmp / (name + '_out')
            r = run_cli('run', path, '--out', out, '--fresh')
            self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
            v = run_cli('verify', out / 'result.json', path)
            self.assertEqual(v.returncode, 0, v.stdout[-300:])
            return load_json(out / 'result.json')

        def by_rule(res, rid):
            return [f for f in res['findings'] if f['rule_id'] == rid]

        # Vancouver "1. Author..." enumerators, prose dates and author-year resolution
        vanc = run_case('vanc', (
            '## Introduction\n\n'
            'In 2020, we began this review. Between March and June 2021, trial enrollment expanded. '
            'Previous work by Smith et al. (2020) reported a benefit [1]. '
            'A later trial by Lee and Park (2021) found a smaller effect [2].\n\n'
            '## References\n\n'
            '1. A. Smith, B. Brown (2020). First Vancouver style entry. Journal of Tests 5(1): 1-9. doi:10.5555/vanc.2020.001\n'
            '2. C. Lee, D. Park (2021). Second Vancouver style entry. Journal of Tests 6(2): 11-19. doi:10.5555/vanc.2021.002\n'
        ))
        refs = {x['ref_id']: x for x in vanc['references']}
        self.assertIn('A. Smith', refs['1']['authors'])
        self.assertEqual((refs['1']['year'], refs['2']['year']), (2020, 2021))
        self.assertTrue(refs['1']['title'].startswith('First Vancouver'))
        self.assertEqual(by_rule(vanc, 'D06'), [])
        cited = {c['quote']: c['cited_ref_ids'] for c in vanc['claims']}
        self.assertEqual(next(v for k, v in cited.items() if 'Smith et al. (2020)' in k), ['1'])
        self.assertEqual(next(v for k, v in cited.items() if 'Lee and Park (2021)' in k), ['2'])
        self.assertEqual(next(v for k, v in cited.items() if 'In 2020' in k), [])
        self.assertEqual(next(v for k, v in cited.items() if 'March and June 2021' in k), [])
        e02 = by_rule(vanc, 'E02')
        self.assertEqual(len(e02), len(vanc['citation_links']))
        self.assertEqual(sorted({f['ref_id'] for f in e02}), ['1', '2'])
        self.assertTrue(all(f['status'] == 'needs_review' and f['requires_review'] for f in e02))
        self.assertTrue(all('DOI 10.5555/vanc.' in f['reason'] for f in e02))
        self.assertEqual({l['verdict'] for l in vanc['citation_links']}, {'undetermined'})

        # numbered reference list without recognisable in-text markers: no D02 accusations
        style = run_case('style', (
            '## Introduction\n\n'
            'Prior trials established that the treatment lowers blood pressure in adults with hypertension. '
            'Earlier cohort work also reported fewer hospital admissions after treatment.\n\n'
            '## Methods\n\nWe reviewed twelve studies of the treatment in primary care.\n\n'
            '## Results\n\nThe treatment was associated with lower blood pressure across studies.\n\n'
            '## Discussion\n\nThese findings are consistent with prior trials of the treatment.\n\n'
            '## References\n\n'
            '1. A. Smith (2020). First trial of the treatment. Journal of Tests 1(1): 1-9. doi:10.5555/st.2020.001\n'
            '2. B. Lee (2021). Second trial of the treatment. Journal of Tests 2(1): 1-9. doi:10.5555/st.2021.002\n'
        ))
        self.assertEqual(by_rule(style, 'D02'), [])
        self.assertTrue(any(n.get('reason') == 'citation_style_not_detected' and n.get('facet') == 'citation_support'
                            for n in style['not_checked']))
        self.assertTrue(any('In-text citation markers could not be detected' in u for u in style['uncertainties']))

        # no source texts for three cited references: one E02 finding per citation link, links undetermined
        e02res = run_case('e02multi', (
            '## Introduction\n\n'
            'First claim cites one source [1]. Second claim cites another source [2]. Third claim cites a third source [3].\n\n'
            '## References\n\n'
            '[1] A. Smith (2020). First source record. Journal of Tests 1(1): 1-9. doi:10.5555/e.2020.001\n'
            '[2] B. Lee (2021). Second source record. Journal of Tests 2(1): 1-9. doi:10.5555/e.2021.002\n'
            '[3] C. Kim (2022). Third source record. Journal of Tests 3(1): 1-9. doi:10.5555/e.2022.003\n'
        ))
        e02 = by_rule(e02res, 'E02')
        self.assertEqual(len(e02), 3)
        self.assertEqual([f['ref_id'] for f in e02], ['1', '2', '3'])
        self.assertEqual([f['claim_id'] for f in e02], ['CL001', 'CL002', 'CL003'])
        self.assertTrue(all(f['status'] == 'needs_review' and f['requires_review'] and f['judgment'] == 'undetermined'
                            for f in e02))
        for f, doi in zip(e02, ('10.5555/e.2020.001', '10.5555/e.2021.002', '10.5555/e.2022.003')):
            self.assertIn('DOI ' + doi, f['reason'])
        self.assertEqual([l['link_id'] for l in e02res['citation_links']], ['L001', 'L002', 'L003'])
        self.assertEqual({l['verdict'] for l in e02res['citation_links']}, {'undetermined'})
        self.assertTrue(all('no_source_record' in l.get('notes', []) for l in e02res['citation_links']))

    def test_24_numeric_traceability_and_prose_declarations(self):
        def run_case(name, text):
            case = {'case_id': name, 'manuscript': {'filename': name + '.md', 'text': text}}
            path = self.make_case(name, case)
            out = self.tmp / (name + '_out')
            r = run_cli('run', path, '--out', out, '--fresh')
            self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
            v = run_cli('verify', out / 'result.json', path)
            self.assertEqual(v.returncode, 0, v.stdout[-300:])
            return load_json(out / 'result.json')

        def build(extra_p, data_stmt):
            return (
                '## Abstract\n\n'
                'We conducted a randomized controlled trial of a nurse-led intervention in 240 adults with hypertension. '
                'At 12 months, systolic blood pressure was lower in the intervention group than in the control group (p < 0.001). '
                'These findings support scaled implementation in primary care.\n\n'
                '## Introduction\n\n'
                'Hypertension remains a leading modifiable risk factor for cardiovascular disease in rural populations. '
                'Previous trials of nurse-led care have shown mixed effects on blood pressure control. '
                'We therefore evaluated a structured nurse-led programme in a rural primary care network with a pragmatic randomized design.\n\n'
                '## Methods\n\n'
                'We randomly assigned 240 adults with hypertension to a nurse-led intervention or usual care. '
                'The primary outcome was change in systolic blood pressure at 12 months. '
                'Sample size was calculated assuming a 5 mmHg difference and 10% loss to follow-up.\n\n'
                '## Results\n\n'
                'At 12 months, the mean systolic blood pressure was 128.4 mmHg in the intervention group and 134.2 mmHg in the control group (p = 0.012). '
                + ('In the prespecified mixed model, the between-group difference at 12 months remained significant (p < 0.001). ' if extra_p else '')
                + 'Adverse events occurred in 4% of participants and did not differ between groups.\n\n'
                '## Discussion\n\n'
                'In this randomized trial, nurse-led care lowered systolic blood pressure at 12 months. '
                + (data_stmt + ' ' if data_stmt else '')
                + 'The benefits were consistent across prespecified subgroups and the intervention was feasible in rural primary care.\n\n'
                '## Conclusion\n\n'
                'The nurse-led intervention improved blood pressure control and should be evaluated in larger implementation studies.\n'
            )

        def ids(res, rid):
            return [f for f in res['findings'] if f['rule_id'] == rid]

        prose = 'Data are available from the corresponding author on reasonable request.'
        traced_text = build(True, prose)
        self.assertGreaterEqual(len(traced_text), 1200)
        traced = run_case('traced', traced_text)
        self.assertEqual(ids(traced, 'T03'), [])
        self.assertEqual(ids(traced, 'T19'), [])
        self.assertEqual(ids(traced, 'N01'), [])

        notrace = run_case('notrace', build(False, prose))
        t03 = ids(notrace, 'T03')
        self.assertEqual(len(t03), 1)
        self.assertIn('p-value differs between sections', t03[0]['title'])
        self.assertEqual(ids(notrace, 'N01'), [])

        missing = run_case('missingdecl', build(True, ''))
        n01 = ids(missing, 'N01')
        self.assertEqual(len(n01), 1)
        self.assertEqual(ids(missing, 'T03'), [])

    def test_25_metadata_flag_fields_and_t19_traceability(self):
        def run_case(name, case):
            path = self.make_case(name, case)
            out = self.tmp / (name + '_out')
            r = run_cli('run', path, '--out', out, '--fresh')
            self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
            v = run_cli('verify', out / 'result.json', path)
            self.assertEqual(v.returncode, 0, v.stdout[-300:])
            self.assertIn('verification: OK', v.stdout)
            return load_json(out / 'result.json')

        def by_rule(res, rid):
            return [f for f in res['findings'] if f['rule_id'] == rid]

        # documented boolean metadata hints (corrected / preprint / retracted) on sources drive R01-R03
        flags = run_case('flags', {
            'case_id': 'flags-01',
            'manuscript': {'filename': 'flags.md', 'text': (
                '## Introduction\n\n'
                'The first trial reported that compound Z reduced marker X by 12% (Smith et al., 2020) [1]. '
                'A second trial reported a similar reduction with compound Z (Lee et al., 2021) [2]. '
                'A third trial reported a smaller reduction with compound Z (Kim et al., 2019) [3]. '
                'A fourth trial reported a neutral effect with compound Z (Diaz et al., 2018) [4].\n\n'
                '## References\n\n'
                '[1] A. Smith, B. Brown (2020). First corrected trial of compound Z. Journal of Tests 1(1): 1-9. doi:10.5555/f.2020.001\n'
                '[2] C. Lee, D. Park (2021). Second flagged trial of compound Z. Journal of Tests 2(1): 1-9. doi:10.5555/f.2021.002\n'
                '[3] E. Kim, F. Han (2019). Third retracted trial of compound Z. Journal of Tests 3(1): 1-9. doi:10.5555/f.2019.003\n'
                '[4] G. Diaz, H. Ruiz (2018). Fourth clean trial of compound Z. Journal of Tests 4(1): 1-9. doi:10.5555/f.2018.004\n'
            )},
            'sources': [
                {'source_id': 'S1', 'ref_hint': '1', 'title': 'First corrected trial of compound Z',
                 'authors': 'A. Smith, B. Brown', 'year': 2020, 'venue': 'Journal of Tests', 'doi': '10.5555/f.2020.001',
                 'corrected': True, 'correction': False,
                 'text': 'In the trial, compound Z reduced marker X by 12% compared with placebo.'},
                {'source_id': 'S2', 'ref_hint': '2', 'title': 'Second flagged trial of compound Z',
                 'authors': 'C. Lee, D. Park', 'year': 2021, 'venue': 'Journal of Tests', 'doi': '10.5555/f.2021.002',
                 'preprint': True,
                 'text': 'Compound Z reduced marker X by 11% versus control in the second trial.'},
                {'source_id': 'S3', 'ref_hint': '3', 'title': 'Third retracted trial of compound Z',
                 'authors': 'E. Kim, F. Han', 'year': 2019, 'venue': 'Journal of Tests', 'doi': '10.5555/f.2019.003',
                 'retracted': True,
                 'text': 'Compound Z reduced marker X by 8% in the third trial.'},
                {'source_id': 'S4', 'ref_hint': '4', 'title': 'Fourth clean trial of compound Z',
                 'authors': 'G. Diaz, H. Ruiz', 'year': 2018, 'venue': 'Journal of Tests', 'doi': '10.5555/f.2018.004',
                 'text': 'Compound Z had a neutral effect on marker X in the fourth trial.'},
            ],
        })
        refs = {x['ref_id']: x for x in flags['references']}
        self.assertTrue(refs['1']['corrected'])
        self.assertTrue(refs['3']['retracted'])
        self.assertEqual((refs['4']['corrected'], refs['4']['is_preprint'], refs['4']['retracted']), (False, False, False))
        src = {s['source_id']: s for s in flags['sources']}
        self.assertEqual((src['S1']['corrected'], src['S2']['retracted'], src['S3']['retracted']), (True, False, True))
        r02 = by_rule(flags, 'R02')
        self.assertEqual({f['ref_id'] for f in r02}, {'1'})
        self.assertTrue(r02 and all(f['status'] == 'needs_review' for f in r02))
        # R03 fires from the source-level 'preprint': true flag alone (reference text and venue are neutral)
        r03 = by_rule(flags, 'R03')
        self.assertEqual({f['ref_id'] for f in r03}, {'2'})
        self.assertTrue(r03 and all('(S2)' in f['reason'] for f in r03))
        r01 = by_rule(flags, 'R01')
        self.assertEqual({f['ref_id'] for f in r01}, {'3'})
        self.assertTrue(r01 and all(f['severity'] == 'critical' for f in r01))
        self.assertEqual([l['verdict'] for l in flags['citation_links'] if l['ref_id'] == '3'], ['unsupported', 'unsupported'])
        self.assertEqual({l['verdict'] for l in flags['citation_links'] if l['ref_id'] == '4'}, {'supported'})

        # structured reference records: boolean hints reach the same R rules even without a journal-venue hint
        struct_flags = run_case('flagsref', {
            'case_id': 'flags-ref-01',
            'manuscript': {'filename': 'flagsref.md', 'text': (
                '## Introduction\n\n'
                'Prior work described the first structured reference [1]. '
                'Prior work described the second structured reference [2]. '
                'Prior work described the third structured reference [3].\n'
            )},
            'references': [
                {'number': 1, 'authors': 'A. Smith', 'year': 2020, 'title': 'First structured reference',
                 'venue': 'Journal of Tests', 'doi': '10.5555/sr.2020.001', 'corrected': True},
                {'number': 2, 'authors': 'B. Lee', 'year': 2021, 'title': 'Second structured reference',
                 'venue': 'Journal of Tests', 'doi': '10.5555/sr.2021.002', 'preprint': True},
                {'number': 3, 'authors': 'C. Kim', 'year': 2019, 'title': 'Third structured reference',
                 'venue': 'Journal of Tests', 'doi': '10.5555/sr.2019.003', 'retracted': True},
            ],
        })
        srefs = {x['ref_id']: x for x in struct_flags['references']}
        self.assertTrue(srefs['1']['corrected'])
        self.assertTrue(srefs['2']['is_preprint'])
        self.assertTrue(srefs['3']['retracted'])
        self.assertEqual(sorted(f['rule_id'] for f in struct_flags['findings'] if f['rule_id'] in ('R01', 'R02', 'R03', 'E02')),
                         ['E02', 'E02', 'R01', 'R02', 'R03'])

        def build19(absline, results_lines):
            return (
                '## Abstract\n\n' + absline + '\n\n'
                '## Introduction\n\n'
                'Symptom burden remains a major problem in primary care, and existing treatments show modest benefit in adults.\n\n'
                '## Methods\n\n'
                'We randomly assigned 240 adults to compound Q or placebo and measured symptom score at 12 weeks.\n\n'
                '## Results\n\n' + ' '.join(results_lines) + '\n\n'
                '## Discussion\n\n'
                'In this randomized trial, compound Q changed symptom score at 12 weeks compared with placebo.\n'
            )

        pct_line = ('At 12 weeks, 62% of participants receiving compound Q reported symptom improvement '
                    'compared with 48% receiving placebo.')
        other_line = ('In a prespecified safety analysis, adverse event rates were 3% with active treatment '
                      'and 4% with vehicle (p = 0.03).')
        abs_p = 'In a randomized trial of 240 adults, compound Q reduced symptom score at 12 weeks (p < 0.001).'

        # another significant Results sentence on an unrelated outcome must not hide the untraceable abstract claim
        t19diff = run_case('t19diff', {'case_id': 't19diff', 'manuscript': {'filename': 't19diff.md',
                           'text': build19(abs_p, [pct_line, other_line])}})
        t19 = by_rule(t19diff, 'T19')
        self.assertEqual(len(t19), 1)
        self.assertEqual(t19[0]['status'], 'needs_review')
        self.assertTrue(t19[0]['requires_review'])

        # the same abstract p-value pair reported again in Results keeps T19 silent
        same_line = ('In the prespecified model, the between-group difference in symptom score remained '
                     'significant (p < 0.001).')
        t19same = run_case('t19same', {'case_id': 't19same', 'manuscript': {'filename': 't19same.md',
                           'text': build19(abs_p, [pct_line, same_line])}})
        self.assertEqual(by_rule(t19same, 'T19'), [])

        # abstract significance without a numeric p: a topically overlapping significant Results sentence is traceable
        abs_w = 'In a randomized trial of 240 adults, compound Q significantly reduced symptom score at 12 weeks.'
        topic_line = ('In the prespecified model, compound Q remained associated with lower symptom score (p = 0.02).')
        t19topic = run_case('t19topic', {'case_id': 't19topic', 'manuscript': {'filename': 't19topic.md',
                            'text': build19(abs_w, [pct_line, topic_line])}})
        self.assertEqual(by_rule(t19topic, 'T19'), [])

    def test_26_derived_contract_fields_and_overrides(self):
        case = load_json(DEMO_CASE)
        case['case_id'] = 'derived-contract-01'
        case['output_contract'] = {'required_fields': [
            'case_id', 'status', 'summary', 'issues', 'evidence', 'revision_requirements',
            'facet_coverage', 'typed_findings', 'severity_breakdown', 'claim_support_table',
            'review_summary', 'custom_note']}
        path = self.make_case('derived', case)
        out = self.tmp / 'derived_out'
        r = run_cli('run', path, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        self.assertIn('verification: OK', r.stdout)
        res = load_json(out / 'result.json')
        findings = res['findings']
        mapping = {m['contract_field']: m for m in res['contract_mapping']}
        expected_actions = {
            'issues': 'aliased', 'evidence': 'derived:evidence',
            'revision_requirements': 'derived:revisions', 'facet_coverage': 'derived:facets',
            'typed_findings': 'derived:typed_findings', 'severity_breakdown': 'derived:severity',
            'claim_support_table': 'derived:claims', 'review_summary': 'derived:summary',
            'custom_note': 'derived:generic'}
        for field, action in expected_actions.items():
            self.assertEqual(mapping[field]['action'], action, field)

        ev = res['evidence']
        self.assertGreater(len(ev), len(findings))
        self.assertTrue(all(e['quote_sha256'] == hashlib.sha256(e['quote'].encode('utf8')).hexdigest()
                            for e in ev))
        finding_rows = [e for e in ev if e['kind'] == 'finding']
        self.assertEqual(len(finding_rows), len(findings))
        self.assertTrue(any(row['verified'] is True for row in finding_rows))
        self.assertTrue(any(row['verified'] is False for row in finding_rows))
        self.assertTrue(all(row['verified'] is False for row in finding_rows if not row['quote'].strip()))
        detail_rows = [e for e in ev if e['kind'] != 'finding']
        self.assertTrue(detail_rows)
        self.assertEqual({e['kind'] for e in detail_rows} & {'manuscript', 'source', 'metadata', 'reference'},
                         {'manuscript', 'source', 'metadata', 'reference'})
        self.assertTrue(any(e.get('source_id') for e in detail_rows))
        self.assertTrue(any(e.get('ref_id') for e in detail_rows))

        rev = res['revision_requirements']
        self.assertEqual(len(rev), len(findings))
        self.assertEqual([x['finding_id'] for x in rev], [f['id'] for f in findings])
        self.assertTrue(all(x['suggestion'] == f['suggestion'] for x, f in zip(rev, findings)))
        self.assertEqual(set(rev[0]), {'finding_id', 'rule_id', 'facet', 'problem_type', 'severity',
                                       'status', 'locator', 'requires_review', 'suggestion'})

        fc = res['facet_coverage']
        self.assertEqual(fc['facets_checked'], list(fc['by_facet'].keys()))
        self.assertEqual(set(fc['facets_checked']),
                         {'factual', 'citation_support', 'method_design', 'statistical_report',
                          'argument_chain', 'academic_norm'})
        self.assertEqual(sum(len(v) for v in fc['facet_findings'].values()), len(findings))
        self.assertEqual(fc['facets_with_findings'],
                         [x for x in fc['facets_checked'] if fc['facet_findings'][x]])
        self.assertEqual(fc['by_facet'], res['summary']['by_facet'])
        typed = res['typed_findings']
        self.assertEqual(set(typed['findings_by_type']),
                         {'fact_error', 'insufficient_evidence', 'normative_issue', 'suggestion'})
        self.assertEqual(sum(len(v) for v in typed['findings_by_type'].values()), len(findings))
        self.assertTrue(all(typed['findings_by_type'].values()))
        self.assertEqual(typed['by_problem_type'], res['summary']['by_problem_type'])
        by_sev = res['severity_breakdown']
        self.assertEqual(sum(len(v) for v in by_sev['findings_by_severity'].values()), len(findings))
        self.assertEqual(by_sev['by_severity'], res['summary']['by_severity'])
        self.assertEqual(res['claim_support_table'], res['claims'])
        self.assertEqual(res['review_summary'], res['summary'])
        self.assertEqual(res['custom_note']['case_id'], 'derived-contract-01')
        self.assertTrue(any('Derived contract field(s)' in n and 'evidence (evidence)' in n
                            for n in res['run_log']['notes']))
        v = run_cli('verify', out / 'result.json', path)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])

        # set_fields overrides derived values (applied before fill_contract)
        extra = write_json(self.tmp / 'derived_extra.json', {'set_fields': {
            'custom_note': 'manual note', 'facet_coverage': {'note': 'custom facet summary'}}})
        out2 = self.tmp / 'derived_out2'
        r2 = run_cli('run', path, '--extra', extra, '--out', out2, '--fresh')
        self.assertEqual(r2.returncode, 0, r2.stdout[-400:] + r2.stderr[-300:])
        res2 = load_json(out2 / 'result.json')
        self.assertEqual(res2['custom_note'], 'manual note')
        self.assertEqual(res2['facet_coverage'], {'note': 'custom facet summary'})
        m2 = {m['contract_field']: m for m in res2['contract_mapping']}
        self.assertEqual((m2['custom_note']['action'], m2['facet_coverage']['action']),
                         ('already_present', 'already_present'))
        self.assertEqual(m2['typed_findings']['action'], 'derived:typed_findings')
        v2 = run_cli('verify', out2 / 'result.json', path)
        self.assertEqual(v2.returncode, 0, v2.stdout[-300:])

    def test_27_nature_and_apa_reference_styles(self):
        text = (
            '## Introduction\n\n'
            'Hypertension is a common condition in primary care. Previous work by Smith and Doe (2020) reported that '
            'compound Z lowers blood pressure in adults. A later trial reported a similar effect (Lee and Park, 2019).\n\n'
            '## Methods\n\n'
            'We reviewed the published trials of compound Z in adults with hypertension and extracted the reported '
            'blood pressure outcomes.\n\n'
            '## Results\n\n'
            'Both trials reported lower blood pressure with compound Z than with control.\n\n'
            '## Discussion\n\n'
            'These findings are consistent with the published trials of compound Z in adults.\n\n'
            '## References\n\n'
            'Smith, J. A. & Doe, B. C. Effects of compound Z on blood pressure in adults. Nature 555, 123\u2013456 (2020).\n\n'
            'Lee, J., & Park, S. (2019). Clinical trial of compound Z in primary care. Journal of Clinical Medicine, '
            '12(3), 345\u2013356. doi:10.1111/refstyles.2019.002\n'
        )
        case = {
            'case_id': 'refstyles-01',
            'manuscript': {'filename': 'refstyles.md', 'text': text},
            'sources': [
                {'source_id': 'S1', 'doi': '10.1038/refstyles.2020.001',
                 'title': 'Effects of compound Z on blood pressure in adults',
                 'authors': 'J. A. Smith, B. C. Doe', 'year': 2020, 'venue': 'Nature', 'volume': '555',
                 'pages': '123-456',
                 'text': 'In adults with hypertension, compound Z lowered blood pressure compared with control.'},
                {'source_id': 'S2', 'doi': '10.1111/refstyles.2019.002',
                 'title': 'Clinical trial of compound Z in primary care',
                 'authors': 'J. Lee, S. Park', 'year': 2019, 'venue': 'Journal of Clinical Medicine',
                 'volume': '12', 'issue': '3', 'pages': '345-356',
                 'text': 'In a later trial, compound Z lowered blood pressure in primary care patients compared '
                         'with control, a similar effect.'},
            ],
        }
        path = self.make_case('refstyles', case)
        out = self.tmp / 'refstyles_out'
        r = run_cli('run', path, '--out', out, '--fresh')
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-300:])
        self.assertIn('verification: OK', r.stdout)
        res = load_json(out / 'result.json')
        refs = {x['ref_id']: x for x in res['references']}
        self.assertEqual(sorted(refs), ['R1', 'R2'])
        r1, r2 = refs['R1'], refs['R2']
        self.assertEqual(r1['title'], 'Effects of compound Z on blood pressure in adults')
        self.assertEqual((r1['year'], r1['volume'], r1['issue'], r1['pages']), (2020, '555', '', '123-456'))
        self.assertEqual(r1['parse_quality'], [])
        self.assertTrue(r1['venue'].startswith('Nature 555'))
        self.assertEqual(r2['title'], 'Clinical trial of compound Z in primary care')
        self.assertEqual((r2['year'], r2['volume'], r2['issue'], r2['pages']), (2019, '12', '3', '345-356'))
        self.assertEqual(r2['parse_quality'], [])
        cited = {c['quote']: c['cited_ref_ids'] for c in res['claims']}
        self.assertEqual(next(v for k, v in cited.items() if 'Smith and Doe (2020)' in k), ['R1'])
        self.assertEqual(next(v for k, v in cited.items() if 'Lee and Park, 2019' in k), ['R2'])
        self.assertEqual([f for f in res['findings'] if f['rule_id'] in ('D03', 'D06', 'D07')], [])
        checks = {(c['ref_id'], c['field']): c for c in res['reference_checks']}
        for key, expected in ((('R1', 'year'), '2020'), (('R1', 'volume'), '555'), (('R1', 'pages'), '123-456'),
                              (('R2', 'year'), '2019'), (('R2', 'volume'), '12'), (('R2', 'issue'), '3'),
                              (('R2', 'pages'), '345-356'), (('R2', 'doi'), '10.1111/refstyles.2019.002')):
            self.assertEqual(checks[key]['status'], 'match', key)
            self.assertEqual(checks[key]['reference_value'], expected, key)
        self.assertEqual({l['verdict'] for l in res['citation_links']}, {'supported'})
        v = run_cli('verify', out / 'result.json', path)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])

    def test_28_pipeline_exception_fallback_result(self):
        case = {
            'case_id': 'fallback-01',
            'manuscript': {'filename': 'fallback.md', 'text': (
                '## Introduction\n\nPrevious work by Smith et al. (2020) reported that compound Z lowers '
                'blood pressure [1].\n\n## References\n\n'
                '[1] A. Smith (2020). First trial of compound Z. Journal of Tests 1(1): 1-9. '
                'doi:10.5555/fb.2020.001\n'
            )},
        }
        path = self.make_case('fallback', case)
        helper = self.tmp / 'boom_run.py'
        helper.write_text(
            'import json, sys\n'
            'sys.dont_write_bytecode = True\n'
            'sys.path.insert(0, sys.argv[1])\n'
            'import rc_audit\n'
            'def boom(**kwargs):\n'
            '    raise RuntimeError("simulated pipeline failure reading C:/secret/dir/file.txt")\n'
            'rc_audit.run_pipeline = boom\n'
            'run = rc_audit.run_audit(case_path=sys.argv[2], outdir=sys.argv[3], fresh=True)\n'
            'res = run["result"]\n'
            'print(json.dumps({"status": res["status"], "verify_ok": run["verification"]["ok"],\n'
            '                  "mode": res["method"]["mode"], "case_id": res["case_id"],\n'
            '                  "findings": len(res["findings"]),\n'
            '                  "not_checked_reasons": sorted({n["reason"] for n in res["not_checked"]}),\n'
            '                  "not_checked_facets": sorted({n["facet"] for n in res["not_checked"]}),\n'
            '                  "uncertainties": res["uncertainties"],\n'
            '                  "warnings": res["run_log"]["inputs"]["warnings"],\n'
            '                  "notes": res["run_log"]["notes"]}, ensure_ascii=False))\n',
            encoding='utf8', newline='\n')

        def boom_run(case_path, outdir):
            proc = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(helper), str(SKILL / 'scripts'),
                                   str(case_path), str(outdir)], capture_output=True, text=True, encoding='utf8')
            self.assertEqual(proc.returncode, 0, proc.stdout[-400:] + proc.stderr[-600:])
            return json.loads(proc.stdout.strip().splitlines()[-1])

        out = self.tmp / 'fallback_out'
        info = boom_run(path, out)
        self.assertEqual(info['status'], 'partial')
        self.assertTrue(info['verify_ok'])
        self.assertEqual(info['mode'], 'fallback_partial')
        self.assertEqual(info['case_id'], 'fallback-01')
        self.assertEqual(info['findings'], 0)
        self.assertEqual(info['not_checked_reasons'], ['pipeline_exception'])
        self.assertEqual(info['not_checked_facets'],
                         ['academic_norm', 'argument_chain', 'citation_support',
                          'factual', 'method_design', 'statistical_report'])
        self.assertTrue(info['uncertainties'])
        self.assertTrue(all('<path>' in u and 'secret' not in u for u in info['uncertainties']))
        self.assertTrue(any('pipeline_exception: RuntimeError' in w for w in info['warnings']))
        self.assertTrue(all('secret' not in w for w in info['warnings']))
        self.assertTrue(any('partial' in n.lower() for n in info['notes']))
        for name in ('result.json', 'report.md', 'report.html', 'verification.json', 'audit.json'):
            self.assertTrue((out / name).is_file(), name)
        res = load_json(out / 'result.json')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['summary']['total_findings'], 0)
        self.assertEqual(len(res['not_checked']), 6)
        self.assertTrue(all(n['reason'] == 'pipeline_exception' for n in res['not_checked']))
        self.assertFalse(any('secret' in json.dumps(res, ensure_ascii=False) for _ in (0,)))
        self.assertEqual(res['method']['mode'], 'fallback_partial')
        self.assertEqual(len(res['method']['rules']), 62)
        v = run_cli('verify', out / 'result.json', path)
        self.assertEqual(v.returncode, 0, v.stdout[-300:])
        self.assertIn('verification: OK', v.stdout)

        # unknown contract fields are still derived in the fallback result
        case2 = dict(case)
        case2['case_id'] = 'fallback-02'
        case2['output_contract'] = {'required_fields': ['case_id', 'status', 'reviewer_note']}
        path2 = self.make_case('fallback2', case2)
        out2 = self.tmp / 'fallback_out2'
        info2 = boom_run(path2, out2)
        self.assertEqual((info2['status'], info2['verify_ok'], info2['case_id']),
                         ('partial', True, 'fallback-02'))
        res2 = load_json(out2 / 'result.json')
        self.assertEqual(res2['reviewer_note']['case_id'], 'fallback-02')
        self.assertEqual(res2['reviewer_note']['status'], 'partial')
        v2 = run_cli('verify', out2 / 'result.json', path2)
        self.assertEqual(v2.returncode, 0, v2.stdout[-300:])


if __name__ == '__main__':
    unittest.main()
