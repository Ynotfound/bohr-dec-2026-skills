"""Unit tests for the review-arguments skill (offline, deterministic).

Run from the repository root:
    python -B -m unittest discover -s tests -p "test_review_arguments_skill.py" -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'review-arguments'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import ra_core as core  # noqa: E402
import ra_rules as rules  # noqa: E402


def write_case(td, payload, name='case.json'):
    p = Path(td) / name
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf8')
    return p


def run_payload(payload):
    with tempfile.TemporaryDirectory() as td:
        p = write_case(td, payload)
        case = core.load_case(p)
        res = rules.review_case(case)
        ver = rules.verify_result(case, res)
        return case, res, ver


def run_cli(*args):
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return subprocess.run([sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'review_arguments.py'), *args],
                          capture_output=True, text=True, env=env)


def rules_of(res):
    return sorted(f['rule'] for f in res['findings'])


class SkillSurfaceTests(unittest.TestCase):
    def test_frontmatter_and_required_files(self):
        skill_md = (SKILL / 'SKILL.md').read_text('utf8')
        self.assertTrue(skill_md.startswith('---\n'))
        fm = skill_md.split('---', 2)[1]
        self.assertIn('name: review-arguments', fm)
        self.assertIn('description:', fm)
        self.assertIn('论文', fm)
        self.assertIn('Use for reviewing argumentation', fm)
        for rel in ('references/rules.md', 'references/contract.md', 'scripts/ra_core.py', 'scripts/ra_rules.py',
                    'scripts/review_arguments.py', 'assets/sample_case.json', 'assets/sample_edge.json',
                    'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt'):
            self.assertTrue((SKILL / rel).is_file(), rel)
        sub = (SKILL / 'SUBMISSION.md').read_text('utf8')
        for head in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(head, sub)
        url_lines = (SKILL / 'GITHUB_URL.txt').read_text('utf8').splitlines()
        self.assertEqual(url_lines[0], 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/review-arguments')
        self.assertEqual(url_lines[1], 'SKILL.md')
        lic = (SKILL / 'LICENSE.txt').read_text('utf8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)

    def test_no_binary_or_cache_files_in_skill(self):
        files = [p for p in SKILL.rglob('*') if p.is_file()]
        self.assertTrue(2 <= len(files) <= 50)
        for p in files:
            self.assertNotIn('__pycache__', p.parts)
            self.assertNotIn(p.suffix.lower(), {'.pyc', '.pyo', '.jsonl', '.png', '.pdf', '.zip'})
            self.assertLessEqual(p.stat().st_size, 500 * 1024)


class SampleCaseTests(unittest.TestCase):
    def setUp(self):
        self.case = core.load_case(ASSETS / 'sample_case.json')
        self.res = rules.review_case(self.case)
        self.ver = rules.verify_result(self.case, self.res)

    def test_sample_case_rules_and_severities(self):
        self.assertTrue(self.case['ok'], self.case.get('error'))
        self.assertEqual(self.res['status'], 'issues')
        self.assertEqual(len(self.res['findings']), 12)
        self.assertEqual(set(rules_of(self.res)), {'R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'R8', 'R9', 'R10'})
        self.assertEqual(self.res['summary']['by_severity'],
                         {'critical': 4, 'major': 3, 'minor': 3, 'needs_review': 2})
        self.assertTrue(self.ver['ok'], self.ver['errors'])

    def test_sample_case_labels_match_all(self):
        raw = json.loads((ASSETS / 'sample_case.json').read_text('utf8'))
        labels = raw['_labels']
        parsed = core.analyze_text(self.case['text'])
        naive = rules.baseline_findings(parsed)
        cmp = rules.compare_table(labels, self.res['findings'], naive)
        self.assertEqual(cmp['method']['recall'], 1.0)
        self.assertEqual(cmp['method']['precision'], 1.0)
        self.assertEqual(cmp['method']['location_exact'], 1.0)
        self.assertEqual(cmp['method']['actionable_suggestion'], 1.0)
        self.assertEqual(cmp['baseline']['location_exact'], 0.0)
        self.assertEqual(cmp['baseline']['actionable_suggestion'], 0.0)
        self.assertLess(cmp['baseline']['precision'], 1.0)

    def test_sample_case_quotes_offsets_and_report(self):
        text = self.case['text']
        for i, f in enumerate(self.res['findings'], 1):
            self.assertEqual(f['id'], 'F%02d' % i)
            self.assertEqual(text[f['location']['char_start']:f['location']['char_end']], f['quote'])
            self.assertEqual(text.find(f['quote']), f['location']['char_start'])
            self.assertGreater(len(f['suggestion']), 20)
        self.assertTrue(self.res['verification']['quotes_verified'])
        md = rules.report_md(self.res)
        for f in self.res['findings']:
            self.assertIn(f['id'], md)
        self.assertIn('## Needs review (2)', md)

    def test_sample_case_contract_fields_preserved(self):
        cf = self.res['contract_fields']
        for field in ('case_id', 'status', 'summary', 'findings', 'evidence', 'needs_review',
                      'unchecked', 'uncertainties', 'verification', 'report'):
            self.assertIn(field, cf)
            self.assertIsNotNone(cf[field], field)
        self.assertEqual(self.res['case_id'], 'sample-argument-review-001')
        self.assertIn('Review report for case sample-argument-review-001', cf['report'])

    def test_sample_case_guards_prevent_false_positives(self):
        guards = {g['guard'] for g in self.res['guards']}
        self.assertIn('hypothesis', guards)
        self.assertIn('cited_claim', guards)
        self.assertFalse(any('hypothesize' in f['quote'] for f in self.res['findings']))
        supported = [f for f in self.res['findings'] if 'Prior work has shown' in f['quote']]
        self.assertEqual(supported, [])
        unresolved = [f for f in self.res['findings'] if f['rule'] == 'R2' and f['severity'] == 'needs_review']
        self.assertEqual(len(unresolved), 1)
        self.assertIn('[4]', unresolved[0]['quote'])

    def test_edge_sample_clean_pass(self):
        case = core.load_case(ASSETS / 'sample_edge.json')
        res = rules.review_case(case)
        ver = rules.verify_result(case, res)
        self.assertEqual(res['findings'], [])
        self.assertEqual(res['status'], 'pass')
        self.assertTrue(ver['ok'], ver['errors'])
        self.assertGreaterEqual(len(res['guards']), 2)

    def test_verification_is_deterministic_across_runs(self):
        a = rules.review_case(core.load_case(ASSETS / 'sample_case.json'))
        b = rules.review_case(core.load_case(ASSETS / 'sample_case.json'))
        self.assertEqual(json.dumps(a, ensure_ascii=False, sort_keys=True),
                         json.dumps(b, ensure_ascii=False, sort_keys=True))


class VerifyTamperTests(unittest.TestCase):
    def _sample(self):
        case = core.load_case(ASSETS / 'sample_case.json')
        return case, json.loads(json.dumps(rules.review_case(case)))

    def test_tampered_quote_detected(self):
        case, res = self._sample()
        res['findings'][0]['quote'] = res['findings'][0]['quote'].replace('prove', 'suggest')
        rep = rules.verify_result(case, res)
        self.assertFalse(rep['ok'])
        self.assertTrue(any('quotes_locations_suggestions' in e for e in rep['errors']))

    def test_missing_case_id_and_contract_field_detected(self):
        case, res = self._sample()
        res['case_id'] = 'wrong-id'
        rep = rules.verify_result(case, res)
        self.assertFalse(rep['ok'])
        self.assertTrue(any(e.startswith('case_id') for e in rep['errors']))
        case, res = self._sample()
        res.pop('findings')
        res['contract_fields'].pop('findings')
        rep = rules.verify_result(case, res)
        self.assertFalse(rep['ok'])

    def test_bad_severity_and_generic_suggestion_detected(self):
        case, res = self._sample()
        res['findings'][0]['severity'] = 'medium'
        res['findings'][0]['suggestion'] = '建议补充论证'
        rep = rules.verify_result(case, res)
        self.assertFalse(rep['ok'])
        joined = ' | '.join(rep['errors'])
        self.assertIn('bad severity', joined)
        self.assertIn('generic', joined)

    def test_recompute_mismatch_detected(self):
        case, res = self._sample()
        res['findings'] = [f for f in res['findings'] if f['rule'] != 'R10']
        res['summary']['findings_total'] = len(res['findings'])
        res['summary']['by_severity']['needs_review'] -= 1
        rep = rules.verify_result(case, res)
        self.assertFalse(rep['ok'])
        self.assertIn('deterministic_recompute', [c['name'] for c in rep['checks'] if not c['ok']])


class InputHandlingTests(unittest.TestCase):
    def test_invalid_json_empty_binary_and_missing_manuscript(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'bad.json'
            p.write_text('{not json', encoding='utf8')
            case = core.load_case(p)
            self.assertFalse(case['ok'])
            self.assertIn('invalid JSON', case['error'])
            res = rules.review_case(case)
            self.assertEqual(res['status'], 'incomplete')
            self.assertTrue(rules.verify_result(case, res)['ok'])
            p2 = Path(td) / 'empty.json'
            p2.write_text('', encoding='utf8')
            self.assertIn('empty', core.load_case(p2)['error'])
            p3 = Path(td) / 'bin.json'
            p3.write_bytes(b'\xff\xfe\x00\x01')
            self.assertIn('UTF-8', core.load_case(p3)['error'])
            p4 = Path(td) / 'nomanu.json'
            p4.write_text(json.dumps({'case_id': 'x'}), encoding='utf8')
            self.assertIn('no manuscript text', core.load_case(p4)['error'])
            p5 = Path(td) / 'missing.json'
            self.assertIn('cannot read input file', core.load_case(p5)['error'])

    def test_missing_manuscript_keeps_contract_fields(self):
        with tempfile.TemporaryDirectory() as td:
            p = write_case(td, {'case_id': 'bad-1', 'output_contract': {'required_fields': ['case_id', 'findings', 'status']}})
            case = core.load_case(p)
            res = rules.review_case(case)
            self.assertEqual(res['status'], 'incomplete')
            self.assertEqual(res['case_id'], 'bad-1')
            self.assertEqual(res['contract_fields']['findings'], [])
            self.assertEqual(res['findings'], [])
            ver = rules.verify_result(case, res)
            self.assertTrue(ver['ok'], ver['errors'])

    def test_alias_fields_and_unknown_contract_field(self):
        payload = {
            'paper': {'title': 'T', 'sections': [
                {'heading': 'Abstract', 'text': 'We show that X increases Y.'},
                {'heading': 'Methods', 'text': 'This was a cross-sectional survey of 30 adults.'},
                {'heading': 'Results', 'text': 'Y increased by 5% (p = 0.02).'},
                {'heading': 'Discussion', 'text': 'X may be associated with Y.'}]},
            'contract': ['findings', 'status', 'novel_field'],
        }
        case, res, ver = run_payload(payload)
        self.assertTrue(case['ok'])
        self.assertEqual(res['case_id'], 'case')
        self.assertTrue(res['uncertainties'])
        self.assertIn('novel_field', res['contract_fields'])
        self.assertIsNone(res['contract_fields']['novel_field'])
        self.assertTrue(any(u['item'] == 'contract_field:novel_field' for u in res['uncertainties']))
        self.assertTrue(ver['ok'], ver['errors'])

    def test_materials_directory_loading(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'materials').mkdir()
            (root / 'materials' / 'paper.txt').write_text(
                '### Abstract\n\nPrior work has shown that X causes Y [1].\n\n### Methods\n\nA cross-sectional survey of 40 adults.\n',
                encoding='utf8')
            (root / 'materials' / 'refs.txt').write_text('X has no relationship with Y in a study of 12 mice.\n', encoding='utf8')
            p = root / 'case.json'
            p.write_text(json.dumps({'case_id': 'mat-1'}), encoding='utf8')
            case = core.load_case(p)
            res = rules.review_case(case)
            self.assertTrue(case['ok'])
            self.assertEqual(len(case['materials']), 2)
            self.assertEqual(res['case_id'], 'mat-1')
            self.assertTrue(any(f['rule'] == 'R2' for f in res['findings']))

    def test_chinese_manuscript_rules(self):
        text = ('### 摘要\n\n我们证明正念训练导致考试焦虑永久下降。\n\n### 引言\n\n本研究旨在研究睡眠时长对记忆巩固的影响。\n\n'
                '### 方法\n\n本研究采用横断面问卷调查，共调查 80 名参与者。\n\n### 结果\n\n睡眠时长与记忆巩固呈负相关（r = -0.35）。\n\n'
                '### 讨论\n\n咖啡因摄入导致记忆巩固改善。\n\n### 结论\n\n结果证实睡眠时长是记忆巩固的主要决定因素。\n')
        case, res, ver = run_payload({'case_id': 'zh-1', 'manuscript': text})
        self.assertTrue(case['ok'])
        rs = rules_of(res)
        self.assertIn('R1', rs)
        self.assertIn('R6', rs)
        self.assertIn('R9', rs)
        crit = [f for f in res['findings'] if f['rule'] == 'R1' and f['severity'] == 'critical']
        self.assertTrue(crit)
        self.assertTrue(ver['ok'], ver['errors'])

    def test_missing_methods_unchecked_and_unknown_design(self):
        case, res, ver = run_payload({'case_id': 'm-1', 'manuscript': '### Abstract\n\nWe prove that X causes Y.'})
        items = {u['item'] for u in res['unchecked']}
        self.assertIn('section:methods', items)
        self.assertIn('section:results', items)
        self.assertIn('references', items)
        self.assertEqual(res['verification']['design'], 'unknown')
        self.assertTrue(any(f['rule'] == 'R1' for f in res['findings']))
        self.assertTrue(ver['ok'], ver['errors'])

    def test_direction_mismatch_synthetic(self):
        text = ('### Abstract\n\nVitamin D increased bone density.\n\n### Methods\n\nA cross-sectional survey of 50 adults.\n\n'
                '### Results\n\nBone density decreased with vitamin D (r = -0.3).\n\n### Discussion\n\nVitamin D may be associated with bone density.\n\n'
                '### Conclusion\n\nThese findings suggest a role of vitamin D.\n')
        case, res, ver = run_payload({'case_id': 'dir-1', 'manuscript': text})
        r5 = [f for f in res['findings'] if f['rule'] == 'R5']
        self.assertEqual(len(r5), 1)
        self.assertEqual(r5[0]['severity'], 'critical')
        self.assertIn('increased bone density', r5[0]['quote'])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_guard_sentences_not_flagged(self):
        text = ('### Abstract\n\nWe hypothesize that X causes Y.\n\n### Methods\n\nA cross-sectional survey of 20 adults.\n\n'
                '### Results\n\nThe control group showed that X causes Y.\n\n### Discussion\n\nAssuming the model holds, X causes Y in our data.\n\n'
                '### Conclusion\n\nThese findings suggest an association between X and Y.\n')
        case, res, ver = run_payload({'case_id': 'g-1', 'manuscript': text})
        guards = {g['guard'] for g in res['guards']}
        self.assertIn('hypothesis', guards)
        self.assertIn('control', guards)
        self.assertFalse(any(f['rule'] in ('R1', 'R6') for f in res['findings']))
        self.assertEqual(res['status'], 'pass')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_cited_claim_without_references_is_needs_review(self):
        text = ('### Abstract\n\nWe show that X is associated with Y.\n\n### Methods\n\nA cross-sectional survey of 20 adults.\n\n'
                '### Results\n\nPrevious studies have shown that X causes Y [7].\n\n### Discussion\n\nX may be associated with Y.\n')
        case, res, ver = run_payload({'case_id': 'c-1', 'manuscript': text})
        r2 = [f for f in res['findings'] if f['rule'] == 'R2']
        self.assertEqual(len(r2), 1)
        self.assertEqual(r2[0]['severity'], 'needs_review')
        self.assertTrue(any(n.get('finding_id') == r2[0]['id'] for n in res['needs_review']))
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_baseline_is_naive(self):
        case = core.load_case(ASSETS / 'sample_case.json')
        naive = rules.baseline_findings(core.analyze_text(case['text']))
        self.assertEqual(len(naive), 13)
        self.assertTrue(all(f['severity'] == 'medium' for f in naive))
        self.assertTrue(all('sentence_index' not in f['location'] for f in naive))
        self.assertTrue(all('建议补充论证' in f['suggestion'] for f in naive))


class CliTests(unittest.TestCase):
    def test_cli_inspect_run_verify_and_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'out'
            r = run_cli('inspect', str(ASSETS / 'sample_case.json'))
            self.assertEqual(r.returncode, 0, r.stderr)
            info = json.loads(r.stdout)
            self.assertTrue(info['ok'])
            self.assertGreater(info['claims'], 0)
            r = run_cli('run', str(ASSETS / 'sample_case.json'), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            for name in ('result.json', 'report.md', 'audit.json'):
                self.assertTrue((out / name).is_file(), name)
            r = run_cli('verify', str(ASSETS / 'sample_case.json'), str(out / 'result.json'))
            self.assertEqual(r.returncode, 0, r.stdout[-500:])
            self.assertTrue(json.loads(r.stdout)['ok'])
            out2 = Path(td) / 'out2'
            run_cli('run', str(ASSETS / 'sample_case.json'), '--out', str(out2))
            self.assertEqual((out / 'result.json').read_bytes(), (out2 / 'result.json').read_bytes())
            self.assertEqual((out / 'report.md').read_bytes(), (out2 / 'report.md').read_bytes())

    def test_cli_error_codes_and_tampered_result(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / 'bad.json'
            bad.write_text('{oops', encoding='utf8')
            self.assertEqual(run_cli('inspect', str(bad)).returncode, 2)
            r = run_cli('run', str(bad), '--out', str(Path(td) / 'o'))
            self.assertEqual(r.returncode, 2)
            self.assertEqual(json.loads((Path(td) / 'o' / 'result.json').read_text('utf8'))['status'], 'incomplete')
            self.assertEqual(run_cli('verify', str(ASSETS / 'sample_case.json'), str(Path(td) / 'missing.json')).returncode, 2)
            out = Path(td) / 'o2'
            run_cli('run', str(ASSETS / 'sample_case.json'), '--out', str(out))
            res = json.loads((out / 'result.json').read_text('utf8'))
            res['findings'][0]['quote'] = 'fabricated quote not in paper'
            (out / 'tampered.json').write_text(json.dumps(res, ensure_ascii=False), encoding='utf8')
            self.assertEqual(run_cli('verify', str(ASSETS / 'sample_case.json'), str(out / 'tampered.json')).returncode, 1)

    def test_cli_demo_and_compare(self):
        with tempfile.TemporaryDirectory() as td:
            r = run_cli('demo', td, '--assets', str(ASSETS))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('verified=True', r.stdout)
            for name in ('sample_case.result.json', 'sample_edge.result.json', 'compare.json',
                         'demo.txt', 'naive.result.json', 'sample_case.report.md'):
                self.assertTrue((Path(td) / name).is_file(), name)
            cmp = json.loads((Path(td) / 'compare.json').read_text('utf8'))
            self.assertEqual(cmp['method']['recall'], 1.0)
            self.assertEqual(cmp['method']['precision'], 1.0)
            self.assertEqual(cmp['baseline']['location_exact'], 0.0)
            edge = json.loads((Path(td) / 'sample_edge.result.json').read_text('utf8'))
            self.assertEqual(edge['status'], 'pass')


class AgentLayerTests(unittest.TestCase):
    def _run_sample(self, td):
        out = Path(td) / 'out'
        r = run_cli('run', str(ASSETS / 'sample_case.json'), '--out', str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return out

    def test_checklist_covers_required_facets(self):
        case = core.load_case(ASSETS / 'sample_case.json')
        res = rules.review_case(case)
        facets = {c['facet']: c for c in res['checklist']}
        for name in ('claims', 'evidence_support', 'citation_support', 'reasoning_chain', 'cross_section',
                     'method_design', 'stats_reporting', 'academic_norms', 'fact_check', 'severity_revision',
                     'agent_review'):
            self.assertIn(name, facets)
        self.assertEqual(facets['citation_support']['status'], 'issues')
        self.assertEqual(facets['agent_review']['status'], 'not_checked')
        self.assertFalse(res['verification']['agent_reviewed'])
        self.assertIn('## Checklist', rules.report_md(res))
        self.assertTrue(rules.verify_result(case, res)['ok'])
        edge = core.load_case(ASSETS / 'sample_edge.json')
        eres = rules.review_case(edge)
        efacets = {c['facet']: c for c in eres['checklist']}
        self.assertEqual(efacets['citation_support']['status'], 'limited')
        self.assertEqual(eres['status'], 'pass')

    def test_add_merges_agent_finding_with_verbatim_quote(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._run_sample(td)
            r = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'),
                        str(ASSETS / 'sample_agent_added.json'), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertEqual(len(res['findings']), 13)
            self.assertEqual(res['verification']['agent_findings'], 1)
            self.assertEqual(res['summary']['by_severity'],
                             {'critical': 4, 'major': 4, 'minor': 3, 'needs_review': 2})
            manual = res['findings'][-1]
            self.assertEqual(manual['id'], 'F13')
            self.assertEqual(manual['rule'], 'A')
            self.assertEqual(res['case_id'], 'sample-argument-review-001')
            text = core.load_case(ASSETS / 'sample_case.json')['text']
            self.assertEqual(text[manual['location']['char_start']:manual['location']['char_end']], manual['quote'])
            self.assertEqual(manual['location']['section'], 'abstract')
            self.assertTrue(res['verification']['agent_reviewed'])
            self.assertIn('agent_review', res['verification']['checked_rules'])
            self.assertTrue(any(e.get('source') == 'agent_review' and e.get('finding_id') == 'F13' for e in res['evidence']))
            facets = {c['facet']: c for c in res['checklist']}
            self.assertIn('F13', facets['citation_support']['findings'])
            self.assertEqual(facets['agent_review']['status'], 'checked')
            self.assertEqual(len(res['checklist']), len(facets))
            self.assertIn('F13', (out / 'report.md').read_text('utf8'))
            self.assertTrue(json.loads((out / 'result.json').read_text('utf8'))['contract_fields']['report'])
            r2 = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'),
                         str(ASSETS / 'sample_agent_added.json'), '--out', str(out))
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertEqual(len(json.loads((out / 'result.json').read_text('utf8'))['findings']), 13)

    def test_add_rejects_fabricated_quote_and_bad_fields(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._run_sample(td)
            before = (out / 'result.json').read_bytes()
            bad = Path(td) / 'bad.json'
            bad.write_text(json.dumps({'findings': [
                {'severity': 'major', 'quote': 'This sentence does not exist in the manuscript.',
                 'basis': 'reasoning for a fabricated quote', 'suggestion': 'Rewrite the fabricated sentence properly.'}]}),
                encoding='utf8')
            r = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'), str(bad))
            self.assertEqual(r.returncode, 2)
            self.assertIn('verbatim', r.stdout)
            self.assertEqual(before, (out / 'result.json').read_bytes())
            bad.write_text(json.dumps({'findings': [
                {'rule': 'R1', 'severity': 'urgent', 'quote': 'The memory consolidation task took 20 minutes.',
                 'basis': 'reasoning text long enough', 'suggestion': '建议补充论证'}]}), encoding='utf8')
            r = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'), str(bad))
            self.assertEqual(r.returncode, 2)
            self.assertIn('reserved', r.stdout)
            self.assertIn('bad severity', r.stdout)
            self.assertIn('generic', r.stdout)

    def test_add_records_agent_uncertainties(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._run_sample(td)
            extra = Path(td) / 'extra.json'
            extra.write_text(json.dumps({'findings': [], 'uncertainties': [
                {'item': 'external_fact:reference [2] sample size',
                 'reason': 'full text of reference [2] is not provided',
                 'needs': 'verify against the cited pilot study'}]}), encoding='utf8')
            r = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'), str(extra), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertTrue(any(u['item'] == 'external_fact:reference [2] sample size' for u in res['uncertainties']))
            self.assertTrue(any(n.get('rule') == 'INPUT' and n.get('item') == 'external_fact:reference [2] sample size'
                                for n in res['needs_review']))
            self.assertTrue(rules.verify_result(core.load_case(ASSETS / 'sample_case.json'), res)['ok'])
            bad = Path(td) / 'bad_unc.json'
            bad.write_text(json.dumps({'uncertainties': [{'item': ''}]}), encoding='utf8')
            r2 = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'), str(bad), '--out', str(out))
            self.assertEqual(r2.returncode, 2)

    def test_verify_accepts_manual_finding_but_rejects_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._run_sample(td)
            r = run_cli('add', str(ASSETS / 'sample_case.json'), str(out / 'result.json'),
                        str(ASSETS / 'sample_agent_added.json'), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            case = core.load_case(ASSETS / 'sample_case.json')
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertTrue(rules.verify_result(case, res)['ok'])
            res['findings'][-1]['quote'] = 'fabricated manual quote'
            rep = rules.verify_result(case, res)
            self.assertFalse(rep['ok'])
            res = json.loads((out / 'result.json').read_text('utf8'))
            res.pop('checklist')
            rep = rules.verify_result(case, res)
            self.assertFalse(rep['ok'])
            self.assertIn('checklist_facets', [c['name'] for c in rep['checks'] if not c['ok']])


class FalsePositiveGuardTests(unittest.TestCase):
    def test_duplicate_sentence_offsets_verify_ok(self):
        text = ('### Abstract\n\nWe prove that X causes Y.\n\n### Methods\n\nA cross-sectional survey of 40 adults.\n\n'
                '### Results\n\nWe prove that X causes Y.\n\n### Discussion\n\nX may be associated with Y.\n\n'
                '### Conclusion\n\nThese findings suggest an association.\n')
        case, res, ver = run_payload({'case_id': 'dup-1', 'manuscript': text})
        r1 = [f for f in res['findings'] if f['rule'] == 'R1']
        self.assertEqual(len(r1), 2)
        self.assertNotEqual(r1[0]['location']['char_start'], r1[1]['location']['char_start'])
        self.assertTrue(res['verification']['quotes_verified'])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_subgroup_and_comma_sample_sizes_not_flagged(self):
        text = ('### Abstract\n\nIn a randomized trial of 120 participants, drug X reduced blood pressure.\n\n'
                '### Methods\n\nWe randomized 120 participants to treatment (n = 60) and control (n = 60).\n'
                'A subgroup analysis of 1,234 adults (n = 1,234) was also conducted.\n\n'
                '### Results\n\n60 participants in the treatment group and 60 participants in the control group completed the trial.\n\n'
                '### Conclusion\n\nDrug X reduced blood pressure in this trial.\n')
        case, res, ver = run_payload({'case_id': 'sub-1', 'manuscript': text})
        self.assertEqual([f for f in res['findings'] if f['rule'] == 'R4'], [])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_bare_higher_levels_not_comparative(self):
        text = ('### Abstract\n\nHigher levels of physical activity were associated with lower mortality.\n\n'
                '### Methods\n\nA cross-sectional survey of 50 adults measured activity and mortality.\n\n'
                '### Results\n\nPhysical activity was associated with mortality (r = -0.2).\n\n'
                '### Discussion\n\nHigher activity may be associated with lower mortality.\n\n'
                '### Conclusion\n\nThese findings suggest that activity is associated with mortality.\n')
        case, res, ver = run_payload({'case_id': 'hi-1', 'manuscript': text})
        self.assertEqual(res['findings'], [])
        self.assertEqual(res['status'], 'pass')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_hedged_causal_and_partial_overlap_are_not_overclaimed(self):
        text = ('### Abstract\n\nPrevious studies have shown that coffee reduces stress and anxiety in students [1].\n\n'
                '### Methods\n\nA cross-sectional survey of 20 adults.\n\n'
                '### Results\n\nStress scores were measured.\n\n'
                '### Discussion\n\nThese findings suggest that coffee causes lower stress.\n\n'
                '### Conclusion\n\nThese findings suggest an association between coffee and stress.\n')
        case, res, ver = run_payload({'case_id': 'ov-1', 'manuscript': text,
                                      'references': [{'id': '1', 'text': 'Coffee consumption was linked to lower cortisol in adults.'}]})
        r2 = [f for f in res['findings'] if f['rule'] == 'R2']
        self.assertEqual(len(r2), 1)
        self.assertEqual(r2[0]['severity'], 'needs_review')
        self.assertEqual([f for f in res['findings'] if f['rule'] in ('R1', 'R6')], [])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_partial_goal_coverage_is_needs_review(self):
        text = ('### Abstract\n\nWe show that alpha is related to beta.\n\n'
                '### Introduction\n\nThis study aims to quantify alpha beta gamma.\n\n'
                '### Methods\n\nA cross-sectional survey of 40 adults measured alpha and beta.\n\n'
                '### Results\n\nAlpha was associated with beta (r = 0.2).\n\n'
                '### Discussion\n\nAlpha may be associated with beta.\n\n'
                '### Conclusion\n\nThese findings suggest an association between alpha and beta.\n')
        case, res, ver = run_payload({'case_id': 'r3p-1', 'manuscript': text})
        r3 = [f for f in res['findings'] if f['rule'] == 'R3']
        self.assertEqual(len(r3), 1)
        self.assertEqual(r3[0]['severity'], 'needs_review')
        self.assertTrue(ver['ok'], ver['errors'])


class V3StructureAndRulesTests(unittest.TestCase):
    def test_heading_roles_backmatter_and_structured_abstract(self):
        text = (
            '### Abstract\n\nWe show that alpha reduces beta.\n\n'
            '### Methods\n\nWe conducted a randomized controlled trial. We randomized 40 adults to Drug X and placebo.\n\n'
            '### Results\n\nDrug X reduced beta (p = 0.01).\n\n'
            '### Discussion\n\nThese findings suggest that Drug X reduces beta.\n\n'
            '### Conclusion\n\nDrug X reduces beta in this trial.\n\n'
            '### Author Contributions\n\nA.B. and C.D. proved that alpha causes beta in all patients.\n\n'
            '### References\n\nSmith et al. proved that alpha causes beta [1].\n')
        case, res, ver = run_payload({'case_id': 'head-1', 'manuscript': text})
        roles = res['summary']['sections_roles']
        self.assertEqual(roles[-2:], ['backmatter', 'backmatter'])
        self.assertEqual(res['findings'], [])
        self.assertTrue(ver['ok'], ver['errors'])

        text2 = (
            '# Abstract\n## Background\nAlpha may affect beta.\n'
            '## Methods\nWe conducted a randomized controlled trial of 40 adults.\n'
            '## Results\nAlpha reduced beta (p = 0.01).\n'
            '## Conclusions\nAlpha may reduce beta.\n'
            '## Introduction\nAlpha is common.\n'
            '## Materials and Methods\n'
            '### Study design\nWe randomized 40 adults to alpha or placebo.\n'
            '### Statistical analysis\nWe used t tests.\n'
            '## Results\nAlpha reduced beta (p = 0.01).\n'
            '## Discussion\nThese findings suggest alpha may reduce beta.\n'
            '## Conclusion\nAlpha may reduce beta in this trial.\n')
        case, res, ver = run_payload({'case_id': 'head-2', 'manuscript': text2})
        roles = res['summary']['sections_roles']
        self.assertEqual(roles[:5], ['abstract'] * 5)
        self.assertEqual(roles[5], 'introduction')
        self.assertEqual(roles[6:9], ['methods', 'methods', 'methods'])
        self.assertEqual(roles[9], 'results')
        self.assertEqual(roles[10:], ['discussion', 'conclusion'])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_attribution_and_intro_claims_not_overflagged(self):
        text = (
            '### Abstract\n\nWe show that alpha is associated with beta.\n\n'
            '### Introduction\n\nPrevious studies have shown that alpha causes beta. '
            'It has been reported that alpha causes beta. An earlier study found that alpha causes beta. '
            'The results demonstrate that alpha causes beta.\n\n'
            '### Methods\n\nA cross-sectional survey of 40 adults.\n\n'
            '### Results\n\nAlpha was associated with beta (r = -0.2).\n\n'
            '### Discussion\n\nAlpha may be associated with beta.\n\n'
            '### Conclusion\n\nAlpha may be associated with beta.\n')
        case, res, ver = run_payload({'case_id': 'attr-1', 'manuscript': text})
        guards = [g['guard'] for g in res['guards']]
        self.assertGreaterEqual(guards.count('attributed'), 3)
        self.assertEqual([f for f in res['findings'] if f['rule'] in ('R1', 'R6')], [])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_correlational_association_vs_causal(self):
        clean = (
            '### Abstract\n\nCoffee consumption is associated with lower stress in this cross-sectional survey.\n\n'
            '### Methods\n\nA cross-sectional survey of 60 adults measured coffee intake and stress.\n\n'
            '### Results\n\nCoffee intake was associated with stress (r = -0.3).\n\n'
            '### Discussion\n\nCoffee consumption is associated with lower stress. '
            'Coffee may cause lower stress in students.\n\n'
            '### Conclusion\n\nThese findings suggest an association between coffee and stress.\n')
        case, res, ver = run_payload({'case_id': 'corr-1', 'manuscript': clean})
        self.assertEqual([f for f in res['findings'] if f['rule'] in ('R1', 'R6')], [])
        self.assertTrue(ver['ok'], ver['errors'])
        causal = (
            '### Abstract\n\nCoffee consumption leads to lower stress in adults.\n\n'
            '### Methods\n\nA cross-sectional survey of 60 adults measured coffee intake and stress.\n\n'
            '### Results\n\nCoffee intake was associated with stress (r = -0.3).\n\n'
            '### Discussion\n\nCoffee may be associated with stress.\n\n'
            '### Conclusion\n\nThese findings suggest an association between coffee and stress.\n')
        case, res, ver = run_payload({'case_id': 'corr-2', 'manuscript': causal})
        r1 = [f for f in res['findings'] if f['rule'] == 'R1']
        self.assertEqual(len(r1), 1)
        self.assertEqual(r1[0]['severity'], 'critical')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_cohort_only_r4_and_r5_containment(self):
        clean = (
            '### Abstract\n\nIn this study of 240 adults, alpha improved beta.\n\n'
            '### Methods\n\nWe randomized 240 adults to treatment (n = 120) and control (n = 120). '
            'A subgroup analysis of 18 patients was performed. In mice, 8 animals per group were analyzed.\n\n'
            '### Results\n\nAlpha improved beta in 240 participants (p = 0.01).\n\n'
            '### Discussion\n\nAlpha may improve beta.\n\n'
            '### Conclusion\n\nAlpha improved beta in this randomized trial.\n')
        case, res, ver = run_payload({'case_id': 'r4-1', 'manuscript': clean})
        self.assertEqual([f for f in res['findings'] if f['rule'] == 'R4'], [])
        self.assertTrue(ver['ok'], ver['errors'])
        mismatch = (
            '### Abstract\n\nIn this study of 120 adults, alpha improved beta.\n\n'
            '### Methods\n\nWe randomized 240 adults to treatment (n = 120) and control (n = 120).\n\n'
            '### Results\n\nAlpha improved beta in 240 participants (p = 0.01).\n\n'
            '### Discussion\n\nAlpha may improve beta.\n\n'
            '### Conclusion\n\nAlpha improved beta in this randomized trial.\n')
        case, res, ver = run_payload({'case_id': 'r4-2', 'manuscript': mismatch})
        r4 = [f for f in res['findings'] if f['rule'] == 'R4']
        self.assertEqual(len(r4), 1)
        self.assertEqual(r4[0]['severity'], 'critical')
        self.assertTrue(ver['ok'], ver['errors'])
        containment = (
            '### Abstract\n\nVitamin D increased bone density and muscle strength in older adults.\n\n'
            '### Methods\n\nA randomized controlled trial of 200 adults.\n\n'
            '### Results\n\nVitamin D supplementation decreased bone density but improved walking speed, '
            'balance, grip strength and mood in 200 participants (p = 0.01).\n\n'
            '### Discussion\n\nThese findings suggest vitamin D may affect bone density.\n\n'
            '### Conclusion\n\nVitamin D may affect bone density.\n')
        case, res, ver = run_payload({'case_id': 'r5-1', 'manuscript': containment})
        self.assertEqual([f for f in res['findings'] if f['rule'] == 'R5'], [])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_r2_bibliography_only_downgrade_vs_major(self):
        text = (
            '### Abstract\n\nWe show that alpha is associated with beta.\n\n'
            '### Methods\n\nA cross-sectional survey of 40 adults.\n\n'
            '### Results\n\nPrevious studies have shown that alpha causes beta [2].\n\n'
            '### Discussion\n\nAlpha may be associated with beta.\n\n'
            '### Conclusion\n\nThese findings suggest an association between alpha and beta.\n')
        biblio = [{'id': '2', 'text': 'Smith J, Doe A, et al. Molecular pathways in chronic disease. J Test. 2021;12(3):45-52.'}]
        case, res, ver = run_payload({'case_id': 'r2-1', 'manuscript': text, 'references': biblio})
        r2 = [f for f in res['findings'] if f['rule'] == 'R2']
        self.assertEqual(len(r2), 1)
        self.assertEqual(r2[0]['severity'], 'needs_review')
        self.assertTrue(ver['ok'], ver['errors'])
        long_unrelated = ' '.join(['unrelated cohort measurements of blood pressure and sleep quality were collected across clinics'] * 6)
        case, res, ver = run_payload({'case_id': 'r2-2', 'manuscript': text,
                                      'references': [{'id': '2', 'text': long_unrelated}]})
        r2 = [f for f in res['findings'] if f['rule'] == 'R2']
        self.assertEqual(len(r2), 1)
        self.assertEqual(r2[0]['severity'], 'major')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_r3_skipped_without_methods_or_results_and_r8_skips_figures(self):
        text = ('# Abstract\n\nWe aim to quantify alpha beta gamma in this study. '
                'We show that alpha was observed.\n\n# Discussion\n\nAlpha was measured. We conclude alpha matters.\n')
        case, res, ver = run_payload({'case_id': 'r3m-1', 'manuscript': text})
        self.assertEqual([f for f in res['findings'] if f['rule'] == 'R3'], [])
        items = {u['item'] for u in res['unchecked']}
        self.assertIn('section:methods', items)
        self.assertIn('section:results', items)
        self.assertTrue(ver['ok'], ver['errors'])
        fig = (
            '### Abstract\n\nWe report that alpha improved beta.\n\n'
            '### Methods\n\nA randomized controlled trial of 40 adults.\n\n'
            '### Results\n\nAlpha significantly improved beta compared with control (Figure 2).\n\n'
            '### Discussion\n\nThese findings suggest alpha improves beta.\n\n'
            '### Conclusion\n\nAlpha improves beta in this trial.\n')
        case, res, ver = run_payload({'case_id': 'r8-1', 'manuscript': fig})
        self.assertEqual([f for f in res['findings'] if f['rule'] == 'R8'], [])
        self.assertTrue(ver['ok'], ver['errors'])


class V3AddRobustnessTests(unittest.TestCase):
    def test_add_normalized_quote_with_missing_result_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            text = ('### Abstract\n\nThe \u201c\ufb01rst-line\u201d effect\nof alpha on beta was measured.\n\n'
                    '### Methods\n\nWe conducted a randomized controlled trial of 40 adults assigned to alpha or placebo.\n\n'
                    '### Results\n\nAlpha reduced beta (p = 0.01).\n\n'
                    '### Discussion\n\nThese findings suggest alpha may reduce beta.\n\n'
                    '### Conclusion\n\nAlpha reduces beta in this trial.\n')
            case_path = write_case(td, {'case_id': 'norm-1', 'manuscript': text})
            added = td / 'added.json'
            added.write_text(json.dumps({'findings': [{
                'severity': 'major',
                'quote': 'The "first-line" effect of alpha on beta was measured.',
                'basis': 'The abstract reports a measurement without stating the outcome.',
                'suggestion': 'State the measured outcome and sample size explicitly in the abstract.'}]}), encoding='utf8')
            out = td / 'out'
            r = run_cli('add', str(case_path), str(out / 'result.json'), str(added), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            payload = json.loads(r.stdout)
            self.assertTrue(payload['ok'])
            self.assertTrue(payload['agent_reviewed'])
            self.assertEqual(payload['agent_findings'], 1)
            res = json.loads((out / 'result.json').read_text('utf8'))
            manual = [f for f in res['findings'] if f['rule'] == 'A']
            self.assertEqual(len(manual), 1)
            q = manual[0]['quote']
            self.assertIn('\n', q)
            self.assertIn('\ufb01', q)
            loc = manual[0]['location']
            self.assertEqual(text[loc['char_start']:loc['char_end']], q)
            self.assertEqual(res['status'], 'issues')
            self.assertTrue(res['verification']['agent_reviewed'])
            facets = {c['facet']: c for c in res['checklist']}
            self.assertEqual(facets['agent_review']['status'], 'issues')
            self.assertTrue(rules.verify_result(core.load_case(case_path), res)['ok'])

    def test_add_extra_fields_on_clean_case(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            added = td / 'extra.json'
            added.write_text(json.dumps({'findings': [], 'extra_fields': {
                'custom_note': 'Agent confirmed note', 'unverifiable_field': None}}), encoding='utf8')
            out = td / 'out'
            r = run_cli('add', str(ASSETS / 'sample_edge.json'), str(out / 'result.json'), str(added), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res = json.loads((out / 'result.json').read_text('utf8'))
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(res['custom_note'], 'Agent confirmed note')
            self.assertEqual(res['contract_fields']['custom_note'], 'Agent confirmed note')
            self.assertIsNone(res['contract_fields']['unverifiable_field'])
            self.assertTrue(any(u['item'] == 'contract_field:unverifiable_field' for u in res['uncertainties']))
            self.assertTrue(any(n.get('rule') == 'CONTRACT' and n.get('item') == 'unverifiable_field'
                                for n in res['needs_review']))
            self.assertTrue(res['verification']['agent_reviewed'])
            facets = {c['facet']: c for c in res['checklist']}
            self.assertEqual(facets['agent_review']['status'], 'checked')
            self.assertTrue(rules.verify_result(core.load_case(ASSETS / 'sample_edge.json'), res)['ok'])
            before = (out / 'result.json').read_bytes()
            bad = td / 'bad_extra.json'
            bad.write_text(json.dumps({'extra_fields': []}), encoding='utf8')
            r2 = run_cli('add', str(ASSETS / 'sample_edge.json'), str(out / 'result.json'), str(bad), '--out', str(out))
            self.assertEqual(r2.returncode, 2)
            self.assertIn('extra_fields', r2.stdout)
            self.assertEqual(before, (out / 'result.json').read_bytes())


class V4PrecisionAndWorkflowTests(unittest.TestCase):
    def test_future_work_and_attributed_guards(self):
        for q in ('Future studies should examine whether sleep causes memory loss.',
                  'Further research is needed to confirm these findings.',
                  'These findings need to be confirmed in larger trials.',
                  'A randomized controlled trial is needed to confirm this.',
                  'It remains to be seen whether the effect is causal.',
                  '未来研究应进一步探讨这一机制。'):
            g = core.classify_guard(q, 'discussion')
            self.assertIsNotNone(g, q)
            self.assertEqual(g['guard'], 'future_work', q)
        self.assertEqual(core.classify_guard('It is well established that smoking causes lung cancer.', 'introduction')['guard'], 'attributed')
        self.assertEqual(core.classify_guard('The role of diet is widely recognized.', 'discussion')['guard'], 'attributed')
        self.assertIsNone(core.classify_guard('These results confirm that sleep duration is the primary determinant of memory consolidation.', 'discussion'))
        self.assertIsNone(core.classify_guard('Sleep duration causes memory decline in adults.', 'discussion'))
        self.assertIsNone(core.classify_guard('Sleep is required to consolidate memory.', 'discussion'))

    def test_non_assertion_masking_keeps_real_overclaims(self):
        expected = {
            'As demonstrated in Figure 2, treatment reduced symptoms.': 'none',
            'Our results in Table 2 show a strong effect.': 'none',
            'Smoking is the leading cause of death worldwide.': 'none',
            'This may prove useful for therapy.': 'none',
            'We examined whether stress causes burnout.': 'none',
            'There is no evidence that diet causes obesity.': 'none',
            'These findings do not establish causality.': 'none',
            'A causal relationship cannot be established from this study.': 'none',
            '本研究并不能说明二者存在因果关系。': 'none',
            'Sleep duration causes memory decline.': 'causal',
            'Figure 2 demonstrates that sleep duration causes memory decline.': 'causal',
            'Treatment did not cause remission, but stress causes relapse.': 'causal',
            'These results confirm that sleep duration is the primary determinant.': 'certain',
        }
        for q, want in expected.items():
            self.assertEqual(core.strength_of(q)[0], want, q)

    def test_design_detection_avoids_false_mixed(self):
        self.assertEqual(core.detect_design('We performed a retrospective cohort study using registry data.')[0], 'correlational')
        self.assertEqual(core.detect_design('Patients were treated with statins in this retrospective cohort.')[0], 'correlational')
        self.assertEqual(core.detect_design('Participants were randomly assigned to drug or placebo and completed a questionnaire.')[0], 'mixed')
        self.assertEqual(core.detect_design('We conducted a randomized controlled trial.')[0], 'experimental')
        text = ('### Abstract\n\nWe examined alpha and beta in adults.\n\n'
                '### Methods\n\nWe performed a retrospective cohort study of 240 adults using registry data.\n\n'
                '### Results\n\nAlpha was associated with beta (p = 0.01).\n\n'
                '### Discussion\n\nAlpha causes beta in older adults.\n\n'
                '### Conclusion\n\nAlpha is associated with beta.\n')
        case, res, ver = run_payload({'case_id': 'design-1', 'manuscript': text})
        r6 = [f for f in res['findings'] if f['rule'] == 'R6']
        self.assertEqual(len(r6), 1, [(f['rule'], f['quote']) for f in res['findings']])
        self.assertEqual(r6[0]['severity'], 'major')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_r4_flow_and_arm_counts_treated_as_subgroups(self):
        self.assertEqual(rules._cohort_vals_in('Participants were randomized to drug X (60 patients) or placebo (60 patients).'), [])
        self.assertEqual(rules._cohort_vals_in('Of 240 patients enrolled, 230 patients were included in the final analysis.'), [240])
        clean = ('### Abstract\n\nIn this randomized trial of 240 adults, alpha improved beta.\n\n'
                 '### Methods\n\nWe enrolled 240 patients and randomized them to drug X (60 patients) or placebo (60 patients) '
                 'and a third arm reviewed care. Of 240 patients enrolled, 230 patients were included in the final analysis.\n\n'
                 '### Results\n\nAlpha improved beta in 240 participants (p = 0.01).\n\n'
                 '### Discussion\n\nAlpha may improve beta.\n\n'
                 '### Conclusion\n\nAlpha improved beta in this randomized trial.\n')
        case, res, ver = run_payload({'case_id': 'r4v4-1', 'manuscript': clean})
        self.assertEqual([f for f in res['findings'] if f['rule'] == 'R4'], [])
        self.assertTrue(ver['ok'], ver['errors'])
        mismatch = ('### Abstract\n\nIn this randomized trial of 240 adults, alpha improved beta.\n\n'
                    '### Methods\n\nWe enrolled 240 patients and randomized them to drug X (60 patients) or placebo (60 patients) '
                    'and a third arm reviewed care. Of 240 patients enrolled, 230 patients were included in the final analysis.\n\n'
                    '### Results\n\nAlpha improved beta in 230 participants (p = 0.01).\n\n'
                    '### Discussion\n\nAlpha may improve beta.\n\n'
                    '### Conclusion\n\nAlpha improved beta in this randomized trial.\n')
        case, res, ver = run_payload({'case_id': 'r4v4-2', 'manuscript': mismatch})
        r4 = [f for f in res['findings'] if f['rule'] == 'R4']
        self.assertEqual(len(r4), 1)
        self.assertEqual(r4[0]['severity'], 'critical')
        self.assertTrue(ver['ok'], ver['errors'])

    def test_numbered_reference_strings_and_author_year_citations(self):
        refs = core._parse_ref_string('1. Smith J. Sleep and memory. Nature 2020;1:1-5.\n2. Lee K. Diet and mood. BMJ 2019;2:10-12.')
        self.assertEqual([r['id'] for r in refs], ['R1', 'R2'])
        inline = core._parse_ref_string('1. Smith J. Sleep and memory. Nature 2020. 2. Lee K. Diet and mood. BMJ 2019.')
        self.assertEqual([r['id'] for r in inline], ['R1', 'R2'])
        quote = 'Smith et al. (2020) reported that alpha reduced beta.'
        ids = rules._cite_ids(quote)
        self.assertIn('smith2020', ids)
        self.assertTrue(rules._ref_matches({'id': 'Smith2020', 'text': ''}, ids, quote))
        self.assertIn('smith2020', rules._cite_ids('Prior work (Smith et al., 2020) supports this.'))
        self.assertTrue(rules._ref_matches({'id': 'R2', 'number': 2, 'text': ''}, rules._cite_ids('Previous work [2].'), 'Previous work [2].'))
        self.assertFalse(rules._ref_matches({'id': 'R2', 'number': 2, 'text': ''}, {'1'}, '[1]'))
        text = ('### Abstract\n\nWe report that alpha is associated with beta.\n\n'
                '### Methods\n\nA cross-sectional survey of 240 adults measured alpha and beta.\n\n'
                '### Results\n\nAlpha was associated with beta (p = 0.03).\n\n'
                '### Discussion\n\nThese findings suggest alpha may be associated with beta.\n\n'
                '### Conclusion\n\nThese findings suggest an association between alpha and beta.\n')
        case, res, ver = run_payload({'case_id': 'ref-1', 'manuscript': text,
                                      'references': '1. Smith J. Sleep study. Nature 2020.\n2. Lee K. Diet study. BMJ 2019.'})
        self.assertEqual([r['id'] for r in case['references']], ['R1', 'R2'])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_markdown_emphasis_headings_and_sentence_like_lines(self):
        text = ('# **Abstract**\n\nWe show that alpha reduces beta.\n\n'
                '## **Methods**\n\nWe conducted a randomized controlled trial of 240 adults assigned to alpha or placebo.\n\n'
                '**Results**\n\nAlpha reduced beta (p = 0.01). Results were similar.\n\n'
                '**Discussion**\n\nThese findings suggest alpha may reduce beta.\n\n'
                '**Conclusion**\n\nAlpha may reduce beta.\n')
        parsed = core.analyze_text(text)
        self.assertEqual([s['role'] for s in parsed['sections']],
                         ['abstract', 'methods', 'results', 'discussion', 'conclusion'])
        self.assertTrue(any('Results were similar.' in s['quote'] for s in parsed['sentences']))

    def test_add_strips_wrapping_quotes_and_preserves_prior_extras(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / 'out'
            a1 = td / 'a1.json'
            a1.write_text(json.dumps({
                'findings': [{'severity': 'minor',
                              'quote': '"The intervention group showed lower stress than the control group after four weeks."',
                              'basis': 'The result sentence reports no effect size or variability for the group difference.',
                              'suggestion': 'Add the group means, standard deviations and test statistic to this result sentence.'}],
                'extra_fields': {'novelty_note': 'method appears incremental'},
                'uncertainties': [{'item': 'external_lit', 'reason': 'reference originals unavailable', 'needs': 'verify references'}]}),
                encoding='utf8')
            r = run_cli('add', str(ASSETS / 'sample_edge.json'), str(out / 'result.json'), str(a1), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res1 = json.loads((out / 'result.json').read_text('utf8'))
            manual = [f for f in res1['findings'] if f['rule'] == 'A']
            self.assertEqual(len(manual), 1)
            self.assertEqual(manual[0]['quote'],
                             'The intervention group showed lower stress than the control group after four weeks.')
            self.assertEqual(res1['contract_fields']['novelty_note'], 'method appears incremental')
            self.assertTrue(any(u['item'] == 'external_lit' for u in res1['uncertainties']))
            a2 = td / 'a2.json'
            a2.write_text(json.dumps({'findings': []}), encoding='utf8')
            r2 = run_cli('add', str(ASSETS / 'sample_edge.json'), str(out / 'result.json'), str(a2), '--out', str(out))
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            res2 = json.loads((out / 'result.json').read_text('utf8'))
            self.assertEqual(res2['contract_fields']['novelty_note'], 'method appears incremental')
            self.assertTrue(any(u['item'] == 'external_lit' for u in res2['uncertainties']))
            self.assertEqual(len([f for f in res2['findings'] if f['rule'] == 'A']), 1)
            self.assertEqual(len([n for n in res2['needs_review'] if n.get('rule') == 'INPUT']), 1)
            self.assertTrue(rules.verify_result(core.load_case(ASSETS / 'sample_edge.json'), res2)['ok'])

    def test_inspect_sentences_sheet(self):
        r = run_cli('inspect', str(ASSETS / 'sample_case.json'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('sentence_sheet', json.loads(r.stdout))
        r2 = run_cli('inspect', str(ASSETS / 'sample_case.json'), '--sentences')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        data = json.loads(r2.stdout)
        sheet = data['sentence_sheet']
        self.assertEqual(len(sheet), data['sentences'])
        for row in sheet:
            for key in ('n', 'section', 'section_title', 'sentence_index', 'chars', 'tag', 'strength', 'quote'):
                self.assertIn(key, row)
        tags = {row['tag'] for row in sheet}
        self.assertTrue(any(t.startswith('C') for t in tags))
        self.assertIn('hypothesis', tags)
        text = core.load_case(ASSETS / 'sample_case.json')['text']
        self.assertTrue(all(text[row['chars'][0]:row['chars'][1]] == row['quote'] for row in sheet))

    def test_pdf_inputs_give_extraction_guidance_instead_of_silent_failure(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / 'materials').mkdir()
            (td / 'materials' / 'paper.pdf').write_bytes(b'%PDF-1.4 fake')
            case_path = write_case(td, {'case_id': 'pdf-1'})
            case = core.load_case(case_path)
            self.assertFalse(case['ok'])
            self.assertIn('PDF', case['error'])
            self.assertIn('paper.pdf', case['error'])
            self.assertTrue(any(u['item'] == 'material:paper.pdf' for u in case['unchecked']))
            r = run_cli('run', str(case_path), '--out', str(td / 'out'))
            self.assertEqual(r.returncode, 2)
            res = json.loads((td / 'out' / 'result.json').read_text('utf8'))
            self.assertEqual(res['status'], 'incomplete')
            self.assertTrue(any('paper.pdf' in str(u) for u in res['unchecked']))
            self.assertTrue(rules.verify_result(case, res)['ok'])
            inline_path = write_case(td, {'case_id': 'pdf-2', 'materials': {'paper_pdf': 'paper.pdf'}}, name='inline.json')
            case2 = core.load_case(inline_path)
            self.assertFalse(case2['ok'])
            self.assertIn('paper.pdf', case2['error'])
            self.assertTrue(any(u['item'] == 'material:paper_pdf' for u in case2['unchecked']))

    def test_contract_field_aliases_for_required_outputs(self):
        edge = json.loads((ASSETS / 'sample_edge.json').read_text('utf8'))
        payload = {'case_id': 'cf-1', 'manuscript': edge['manuscript'],
                   'output_contract': {'required_outputs': ['status', 'findings']}}
        case, res, ver = run_payload(payload)
        self.assertEqual(case['contract_fields'], ['status', 'findings'])
        self.assertIn('status', res['contract_fields'])
        self.assertIn('findings', res['contract_fields'])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_future_work_guard_prevents_causal_false_positive(self):
        text = ('### Abstract\n\nWe examined whether alpha is associated with beta in adults.\n\n'
                '### Methods\n\nA cross-sectional survey of 240 adults measured alpha and beta.\n\n'
                '### Results\n\nAlpha was associated with beta (p = 0.03).\n\n'
                '### Discussion\n\nAlpha may be associated with beta. '
                'Future studies should examine whether alpha causes beta.\n\n'
                '### Conclusion\n\nAlpha is associated with beta.\n')
        case, res, ver = run_payload({'case_id': 'fw-1', 'manuscript': text})
        self.assertEqual([f for f in res['findings'] if f['rule'] in ('R1', 'R6')], [])
        self.assertIn('future_work', {g['guard'] for g in res['guards']})
        self.assertTrue(ver['ok'], ver['errors'])


class V5GuardBoundaryRegressionTests(unittest.TestCase):
    def test_consensus_and_future_work_yield_to_contrastive_author_results(self):
        self.assertIsNone(core.classify_guard(
            'Future studies are needed to confirm this, but our results demonstrate that alpha causes beta.', 'discussion'))
        self.assertIsNone(core.classify_guard(
            'It is well established that smoking causes lung cancer, but our results show that vaping causes cancer too.', 'discussion'))
        self.assertIsNone(core.classify_guard(
            'Although future studies are needed, our results show that alpha causes beta.', 'discussion'))
        self.assertEqual(core.classify_guard(
            'It is well established that smoking causes lung cancer.', 'introduction')['guard'], 'attributed')
        self.assertEqual(core.classify_guard(
            'It is well established that smoking causes lung cancer, but the mechanism remains unclear.', 'introduction')['guard'], 'attributed')
        self.assertEqual(core.classify_guard(
            'Future studies should examine whether sleep causes memory loss.', 'discussion')['guard'], 'future_work')

    def test_masking_stops_at_contrast_and_author_clauses(self):
        expected = {
            'It is well established that smoking causes lung cancer, but our data show that vaping causes cancer.': 'causal',
            'The role of diet is widely recognized, but our results confirm that sugar causes obesity.': 'certain',
            'Treatment did not cause remission but stress causes relapse.': 'causal',
            'These findings do not establish causality and our results show that alpha causes beta.': 'causal',
            'After adjusting for well-known confounders, alpha was significantly higher than beta.': 'comparative',
            'Future studies are needed to confirm this, but we found no effect.': 'none',
            '研究者不能说明因果关系，但我们的结果表明压力导致复发。': 'causal',
            'It is well established that alpha causes beta.': 'none',
        }
        for q, want in expected.items():
            self.assertEqual(core.strength_of(q)[0], want, q)

    def test_composite_guarded_sentence_still_reports_reasoning_jump(self):
        text = ('### Abstract\n\nWe examined alpha, beta, gamma and delta in adults.\n\n'
                '### Methods\n\nA cross-sectional survey of 240 adults measured alpha, beta, gamma and delta.\n\n'
                '### Results\n\nAlpha and beta were measured (p = 0.03).\n\n'
                '### Discussion\n\nIt is well established that alpha causes beta, but our data show that gamma causes delta. '
                'Future studies are needed to confirm this, but our results demonstrate that delta causes alpha.\n\n'
                '### Conclusion\n\nAlpha and gamma were measured in this survey.\n')
        case, res, ver = run_payload({'case_id': 'v5-guard-1', 'manuscript': text})
        r6 = [f for f in res['findings'] if f['rule'] == 'R6']
        self.assertEqual(len(r6), 2, [(f['rule'], f['quote']) for f in res['findings']])
        self.assertEqual([g for g in res['guards']
                          if 'It is well established' in g['quote'] or 'Future studies' in g['quote']], [])
        self.assertTrue(ver['ok'], ver['errors'])

    def test_r7_reports_comparison_with_table_reference(self):
        text = ('### Abstract\n\nWe examined alpha and beta in adults.\n\n'
                '### Methods\n\nA cross-sectional survey of 120 adults measured alpha.\n\n'
                '### Results\n\nAlpha scores were significantly higher in the exposed group (p = 0.02; Table 2).\n\n'
                '### Discussion\n\nAlpha may be associated with beta.\n\n'
                '### Conclusion\n\nAlpha may be associated with beta.\n')
        case, res, ver = run_payload({'case_id': 'v5-r7-1', 'manuscript': text})
        r7 = [f for f in res['findings'] if f['rule'] == 'R7']
        self.assertEqual(len(r7), 1, [(f['rule'], f['quote']) for f in res['findings']])
        self.assertIn('Table 2', r7[0]['quote'])
        self.assertEqual(r7[0]['severity'], 'minor')
        self.assertTrue(ver['ok'], ver['errors'])


if __name__ == '__main__':
    unittest.main()
