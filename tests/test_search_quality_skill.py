"""Regression tests for the search-quality skill (stdlib unittest, offline, synthetic data only)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / 'skills' / 'search-quality'
SCRIPTS = SKILL / 'scripts'
ASSET = SKILL / 'assets' / 'case_demo.json'
sys.path.insert(0, str(SCRIPTS))

import sq_io  # noqa: E402
import sq_rules  # noqa: E402
import sq_locate  # noqa: E402
import sq_search  # noqa: E402
import sq_eval  # noqa: E402
import sq_verify  # noqa: E402

CLI = str(SCRIPTS / 'sq_cli.py')
NL = chr(10)


def run_cli(*args):
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return subprocess.run([sys.executable, '-B', '-X', 'utf8', CLI] + list(args),
                          capture_output=True, text=True, encoding='utf8', env=env)


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False), encoding='utf8')
    return str(path)


def demo_case():
    return sq_io.normalize_case(sq_io.read_json(ASSET), str(Path(ASSET).parent))


class TestIoAndText(unittest.TestCase):
    def test_read_json_error_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'nope.json'
            with self.assertRaises(ValueError) as cm:
                sq_io.read_json(missing)
            self.assertIn('cannot read file', str(cm.exception))
            bad = Path(tmp) / 'bad.json'
            bad.write_text('{"case_id": ', encoding='utf8')
            with self.assertRaises(ValueError) as cm:
                sq_io.read_json(bad)
            self.assertIn('invalid JSON', str(cm.exception))
            self.assertIn('bad.json', str(cm.exception))
            binary = Path(tmp) / 'bin.json'
            binary.write_bytes(bytes([255, 254, 123, 125]))
            with self.assertRaises(ValueError) as cm:
                sq_io.read_json(binary)
            self.assertIn('not valid UTF-8', str(cm.exception))
            empty = Path(tmp) / 'empty.json'
            empty.write_text('   ', encoding='utf8')
            with self.assertRaises(ValueError) as cm:
                sq_io.read_json(empty)
            self.assertIn('empty JSON', str(cm.exception))

    def test_bom_and_crlf_and_inline_page_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'doc.txt'
            body = '## Methods' + chr(13) + chr(10) + 'First sentence here [p.4]. Second sentence follows.' + chr(13) + chr(10)
            p.write_bytes(bytes([239, 187, 191]) + body.encode('utf8'))
            text = sq_io.read_text(p)
            self.assertFalse(text.startswith(chr(65279)))
            blocks = sq_io.parse_blocks(text, 'd1')
            self.assertEqual(blocks[0]['section'], 'Methods')
            self.assertEqual(blocks[-1]['page'], 4)
            self.assertIn('Second sentence follows.', blocks[-1]['text'])
            self.assertNotIn('[p.4]', blocks[-1]['text'])

    def test_parse_blocks_pages_sections_paragraphs(self):
        text = NL.join(['Abstract text one.', '## Methods', '[[page 2]]', 'Methods paragraph.', '', 'Second paragraph.',
                        '--- Page 3 ---', '## Results', 'Result sentence.'])
        blocks = sq_io.parse_blocks(text, 'doc')
        self.assertEqual([b['block_id'] for b in blocks], ['doc-b000', 'doc-b001', 'doc-b002', 'doc-b003'])
        self.assertEqual(blocks[0]['section'], 'body')
        self.assertEqual((blocks[1]['section'], blocks[1]['page']), ('Methods', 2))
        self.assertEqual(blocks[2]['paragraph'], 2)
        self.assertEqual((blocks[3]['section'], blocks[3]['page']), ('Results', 3))

    def test_split_sentences_keeps_decimals_and_merges_short(self):
        sents = sq_io.split_sentences('The mean difference was 0.05 mmHg. Next sentence is longer here. Dr. X wrote it.')
        self.assertGreaterEqual(len(sents), 2)
        self.assertTrue(sents[0][2].endswith('mmHg.'))
        self.assertIn('0.05', sents[0][2])
        joined = ' '.join(s[2] for s in sents)
        self.assertIn('Next sentence is longer here.', joined)
        cn = sq_io.split_sentences('本试验共纳入240例高血压患者并完成随访。主要结局在12个月时测量收缩压。')
        self.assertEqual(len(cn), 2)

    def test_normalize_case_variants(self):
        obj = {'caseId': 'c-9', 'question': 'Does telemonitoring work?',
               'records': [{'id': 'r1', 'title': 'A trial', 'abstract': 'We randomized 100 patients.', 'year': '2021-05',
                            'journal': 'J Test', 'authors': 'A B; C D', 'doi': 'https://doi.org/10.1/XYZ', 'kind_extra': 1},
                           {'title': 'No id record', 'year': None}],
               'criteria': {'year_min': '2000', 'exclude': 'animal study; case report'},
               'output_contract': ['case_id', 'candidates', 'evaluations']}
        case = sq_io.normalize_case(obj)
        self.assertEqual(case['case_id'], 'c-9')
        self.assertEqual(case['query'], 'Does telemonitoring work?')
        self.assertEqual(len(case['candidates']), 2)
        c0, c1 = case['candidates']
        self.assertEqual((c0['doc_id'], c0['year'], c0['doi']), ('r1', 2021, 'https://doi.org/10.1/XYZ'))
        self.assertEqual(c0['authors'], ['A B', 'C D'])
        self.assertEqual(c0['availability'], 'abstract_only')
        self.assertEqual(c1['doc_id'], 'rec-02')
        self.assertIn('year', c1['missing_fields'])
        self.assertEqual(case['criteria']['year_min'], 2000)
        self.assertEqual(case['criteria']['exclude'], ['animal study', 'case report'])
        self.assertEqual(case['contract_fields'], ['case_id', 'candidates', 'evaluations'])
        self.assertIn('candidate_source:records', case['notes'])

    def test_directory_scan_and_file_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'task.md').write_text('ignore me', encoding='utf8')
            Path(tmp, 'paper-one.txt').write_text('## Methods' + NL + '[[page 2]]' + NL + 'We randomized 50 patients to usual care.', encoding='utf8')
            Path(tmp, 'paper-two.md').write_text('# Abstract' + NL + 'Short note about blood pressure.', encoding='utf8')
            Path(tmp, 'figure.png').write_bytes(bytes([137, 80, 78, 71]))
            notes = []
            raw = sq_io._scan_input_files(Path(tmp), notes)
            self.assertEqual([r['id'] for r in raw], ['paper-one', 'paper-two'])
            self.assertTrue(any('skipped_non_text_file:figure.png' in n for n in notes))
            case = sq_io.normalize_case({'case_id': 'scan'}, tmp)
            self.assertEqual(len(case['candidates']), 2)
            self.assertEqual(case['candidates'][0]['availability'], 'full_text')
            self.assertEqual(case['candidates'][1]['availability'], 'abstract_only')
            self.assertIn('Short note about blood pressure.', case['candidates'][1]['abstract'])
            self.assertEqual(case['candidates'][0]['blocks'][0]['page'], 2)
            obj = {'case_id': 'f1', 'candidates': [{'id': 'x', 'title': 'File record', 'file': 'paper-one.txt'},
                                                   {'id': 'y', 'title': 'Missing file', 'file': 'gone.txt'}]}
            c2 = sq_io.normalize_case(obj, tmp)
            self.assertEqual(c2['candidates'][0]['availability'], 'full_text')
            self.assertTrue(any('source_file_missing' in n for n in c2['candidates'][1]['notes']))
            binary_ref = sq_io.normalize_case({'case_id': 'b1', 'candidates': [{'id': 'z', 'title': 'Img', 'file': 'figure.png', 'abstract': 'Only abstract.'}]}, tmp)
            self.assertIn('unsupported_binary_source:figure.png', ' '.join(binary_ref['candidates'][0]['notes']))
            self.assertEqual(binary_ref['candidates'][0]['availability'], 'abstract_only')


class TestRubricAndEvidence(unittest.TestCase):
    def test_detect_type_and_preprint(self):
        self.assertEqual(sq_rules.detect_doc_type({'title': 'x', 'study_type_declared': 'RCT'}), ('rct', 'declared'))
        self.assertEqual(sq_rules.detect_doc_type({'title': 'A randomized controlled trial of X'})[0], 'rct')
        self.assertEqual(sq_rules.detect_doc_type({'title': 'Prospective cohort study of Y'})[0], 'cohort')
        self.assertEqual(sq_rules.detect_doc_type({'title': 'A systematic review and meta-analysis'})[0], 'systematic_review')
        self.assertEqual(sq_rules.detect_doc_type({'title': 'Notes on a topic'}), ('unclear', 'rule_none'))
        self.assertTrue(sq_rules.detect_preprint({'title': 'x', 'venue': 'medRxiv'}))
        self.assertFalse(sq_rules.detect_preprint({'title': 'x', 'venue': 'Journal'}))
        self.assertIn('R1', [c['id'] for c in sq_rules.applicable_checkpoints('rct')])
        self.assertNotIn('R1', [c['id'] for c in sq_rules.applicable_checkpoints('cohort')])
        self.assertNotIn('M3', [c['id'] for c in sq_rules.applicable_checkpoints('cross_sectional')])

    def test_find_and_verify_evidence(self):
        blocks = sq_io.parse_blocks('## Methods' + NL + '[[page 2]]' + NL + 'The trial was open-label. We used a validated device.', 'd1')
        cand = {'doc_id': 'd1', 'blocks': blocks}
        ev = sq_locate.find_evidence(cand, ['validated'], 'positive')
        self.assertEqual(len(ev), 1)
        e = ev[0]
        self.assertEqual(e['quote'], 'We used a validated device.')
        self.assertEqual((e['page'], e['section']), (2, 'Methods'))
        self.assertEqual(e['quote_sha256'], sq_io.sha(e['quote'].strip(), 16))
        self.assertEqual(sq_locate.verify_evidence(cand, e), [])
        bad = dict(e, quote='A fabricated quote.')
        issues = sq_locate.verify_evidence(cand, bad)
        self.assertTrue(any('quote_not_in_block' in i for i in issues))
        bad2 = dict(e, page=7)
        self.assertTrue(any('page_mismatch' in i for i in sq_locate.verify_evidence(cand, bad2)))
        bad3 = dict(e, quote_sha256='deadbeefdeadbeef')
        self.assertTrue(any('quote_sha_mismatch' in i for i in sq_locate.verify_evidence(cand, bad3)))
        bad4 = dict(e, char_start=0)
        self.assertTrue(any('span_mismatch' in i for i in sq_locate.verify_evidence(cand, bad4)))

    def test_abstention_when_only_abstract(self):
        cands = [{'id': 'abs1', 'title': 'Randomized controlled trial of telemonitoring', 'year': 2021,
                  'abstract': 'We conducted a randomized controlled trial with 200 patients. Allocation concealment and blinding were described.'}]
        case = sq_io.normalize_case({'case_id': 'a1', 'research_question': 'telemonitoring', 'candidates': cands})
        self.assertEqual(case['candidates'][0]['availability'], 'abstract_only')
        ev = sq_eval.evaluate_case(case)['evaluations'][0]
        self.assertEqual(ev['overall']['grade'], 'insufficient_evidence')
        self.assertTrue(ev['overall']['abstained'])
        for cp in ev['checkpoints']:
            self.assertEqual(cp['status'], 'insufficient_evidence')
            self.assertEqual(cp['grade'], 'insufficient')
            self.assertEqual(cp['evidence'], [])
            self.assertEqual(cp['risk_evidence'], [])
        self.assertEqual(ev['evidence'], [])

# ---PART2---

class TestEvaluation(unittest.TestCase):
    def test_demo_expected_levels_and_determinism(self):
        case = demo_case()
        ev1 = sq_eval.evaluate_case(case)
        ev2 = sq_eval.evaluate_case(case)
        self.assertEqual(json.dumps(ev1, sort_keys=True), json.dumps(ev2, sort_keys=True))
        by_id = {e['doc_id']: e for e in ev1['evaluations']}
        alpha = by_id['trial-alpha']
        self.assertEqual((alpha['study_type'], alpha['availability']), ('rct', 'full_text'))
        self.assertEqual(alpha['overall']['grade'], 'some_concerns')
        cps = {c['id']: c for c in alpha['checkpoints']}
        self.assertEqual(cps['D3']['grade'], 'some_concern')
        self.assertEqual(cps['R2']['grade'], 'some_concern')
        self.assertEqual(cps['D1']['status'], 'reported')
        self.assertTrue(cps['D1']['evidence'])
        self.assertTrue(cps['D3']['risk_evidence'])
        self.assertEqual(alpha['bias_domains']['performance_detection']['label'], '可能存在')
        high = by_id['trial-high']
        self.assertEqual(high['overall']['grade'], 'high')
        self.assertEqual({c['id']: c for c in high['checkpoints']}['D2']['grade'], 'high_concern')
        self.assertEqual(by_id['review-gamma']['study_type'], 'systematic_review')
        self.assertEqual(by_id['review-gamma']['overall']['grade'], 'some_concerns')
        self.assertEqual(by_id['case-delta']['overall']['grade'], 'low')
        self.assertEqual(by_id['preprint-zeta']['overall']['grade'], 'insufficient_evidence')
        self.assertTrue(by_id['preprint-zeta']['preprint'])
        self.assertEqual(by_id['meta-iota']['availability'], 'metadata_only')
        abstained = sorted(d for d, e in by_id.items() if e['overall']['abstained'])
        self.assertEqual(len(abstained), 6)
        self.assertEqual(ev1['counts']['documents'], 10)
        self.assertGreater(ev1['counts']['evidence_items'], 40)
        for e in ev1['evaluations']:
            if e['availability'] != 'full_text':
                self.assertEqual(e['overall']['grade'], 'insufficient_evidence')
                self.assertEqual(e['evidence'], [])

    def test_aggregate_overall_thresholds(self):
        def cps(**kw):
            out = []
            for k, v in kw.items():
                out.append({'id': k, 'status': 'reported', 'grade': v})
            return out
        low = sq_rules.aggregate_overall(cps(a='low_concern', b='low_concern'), 'full_text')
        self.assertEqual((low['grade'], low['abstained']), ('low', False))
        some = sq_rules.aggregate_overall(cps(a='low_concern', b='some_concern'), 'full_text')
        self.assertEqual(some['grade'], 'some_concerns')
        high = sq_rules.aggregate_overall(cps(a='low_concern', b='high_concern'), 'full_text')
        self.assertEqual(high['grade'], 'high')
        nr = [{'id': 'x%d' % i, 'status': 'not_reported', 'grade': 'unclear'} for i in range(4)]
        nr += [{'id': 'y%d' % i, 'status': 'reported', 'grade': 'low_concern'} for i in range(6)]
        self.assertEqual(sq_rules.aggregate_overall(nr, 'full_text')['grade'], 'some_concerns')
        ins = [{'id': 'i%d' % i, 'status': 'insufficient_evidence', 'grade': 'insufficient'} for i in range(6)]
        ins += [{'id': 'l%d' % i, 'status': 'reported', 'grade': 'low_concern'} for i in range(4)]
        self.assertEqual(sq_rules.aggregate_overall(ins, 'full_text')['grade'], 'insufficient_evidence')
        self.assertEqual(sq_rules.aggregate_overall(cps(a='low_concern'), 'abstract_only')['grade'], 'insufficient_evidence')
        self.assertEqual(sq_rules.aggregate_overall([], 'full_text')['grade'], 'insufficient_evidence')
        self.assertTrue(high['rule_trace'])

    def test_not_reported_is_reported_gap_not_absence_proof(self):
        cands = [{'id': 'full1', 'title': 'Randomized controlled trial of blood pressure telemonitoring', 'year': 2022,
                  'abstract': 'A randomized controlled trial.',
                  'full_text': '## Methods' + NL + 'We conducted a randomized controlled trial of telemonitoring compared with usual care in 120 patients.' + NL + 'The primary outcome was systolic blood pressure and analysis used a mixed model.'}]
        case = sq_io.normalize_case({'case_id': 'nr1', 'research_question': 'telemonitoring', 'candidates': cands})
        ev = sq_eval.evaluate_case(case)['evaluations'][0]
        self.assertEqual(ev['availability'], 'full_text')
        cps = {c['id']: c for c in ev['checkpoints']}
        self.assertEqual(cps['S2']['status'], 'not_reported')
        self.assertEqual(cps['S2']['grade'], 'unclear')
        self.assertEqual(cps['S2']['evidence'], [])
        self.assertIn(ev['overall']['grade'], ('low', 'some_concerns', 'insufficient_evidence'))
        self.assertTrue(any('not_reported' in u for u in ev['uncertainty']))


class TestScreening(unittest.TestCase):
    def _case_obj(self):
        cands = [
            {'id': 'good', 'title': 'Telemonitoring blood pressure randomized trial',
             'abstract': 'We randomized 100 patients to telemonitoring for hypertension blood pressure.',
             'year': 2021, 'doi': '10.1/good', 'authors': ['G'], 'venue': 'J', 'url': ['https://example.invalid/g'],
             'availability': 'full_text',
             'full_text': '## Methods' + NL + '[[page 1]]' + NL + 'We randomized 100 patients with hypertension to telemonitoring.'},
            {'id': 'dup', 'title': 'Telemonitoring blood pressure duplicate title',
             'abstract': 'Duplicate record of telemonitoring blood pressure.', 'year': 2021, 'doi': '10.1/good'},
            {'id': 'old', 'title': 'Telemonitoring blood pressure old study',
             'abstract': 'Telemonitoring and blood pressure.', 'year': 1990, 'doi': '10.1/old'},
            {'id': 'animal', 'title': 'Animal study of telemonitoring and blood pressure',
             'abstract': 'Animal study of telemonitoring in rats with blood pressure.', 'year': 2020, 'doi': '10.1/animal'},
            {'id': 'irrelevant', 'title': 'Quantum chemistry of crystals',
             'abstract': 'Lattice energy calculations.', 'year': 2020, 'doi': '10.1/q'},
        ]
        return {'case_id': 's1', 'research_question': 'telemonitoring blood pressure hypertension',
                'criteria': {'year_min': 2000, 'exclude': ['animal study']}, 'candidates': cands}

    def test_screen_dedup_year_exclusion_and_conflicts(self):
        case = sq_io.normalize_case(self._case_obj())
        sc = sq_search.screen_case(case)
        by = {s['doc_id']: s for s in sc['screened']}
        self.assertEqual(by['good']['decision'], 'include')
        self.assertEqual(by['dup']['decision'], 'exclude')
        self.assertEqual(by['dup']['duplicate_of'], 'good')
        self.assertIn('duplicate_record', by['dup']['reason_codes'])
        self.assertEqual(by['old']['decision'], 'exclude')
        self.assertIn('year_out_of_range', by['old']['reason_codes'])
        self.assertEqual(by['animal']['decision'], 'exclude')
        self.assertIn('exclusion_criterion', by['animal']['reason_codes'])
        self.assertEqual(by['irrelevant']['decision'], 'exclude')
        self.assertIn('no_query_overlap', by['irrelevant']['reason_codes'])
        codes = set(o['reason_code'] for o in sc['omissions'])
        for c in ('duplicate_record', 'year_out_of_range', 'exclusion_criterion', 'no_query_overlap', 'missing_metadata'):
            self.assertIn(c, codes)
        self.assertTrue(any(c['type'] == 'same_doi_different_metadata' and 'dup' in c['doc_ids'] for c in sc['conflicts']))
        ranks = [s['rank'] for s in sc['screened']]
        self.assertEqual(ranks, list(range(1, len(ranks) + 1)))
        self.assertEqual(by['good']['matched_terms']['telemonitoring'], 'title')
        self.assertEqual(json.dumps(sc, sort_keys=True), json.dumps(sq_search.screen_case(case), sort_keys=True))

    def test_empty_case_and_missing_query(self):
        import sq_cli
        case = sq_io.normalize_case({'case_id': 'empty-1', 'candidates': []})
        sc = sq_search.screen_case(case)
        self.assertEqual(sc['counts'], {'total': 0, 'include': 0, 'borderline_review': 0, 'exclude': 0})
        ev = sq_eval.evaluate_case(case)
        self.assertEqual(ev['counts']['documents'], 0)
        res = sq_cli.build_result(case, sc, ev)
        sq_cli.fill_contract(res, case)
        self.assertEqual(res['status'], 'empty_no_candidates')
        self.assertEqual(res['case_id'], 'empty-1')
        rep = sq_verify.verify_result(case, res)
        self.assertTrue(rep['ok'], rep['issues'])
        case2 = sq_io.normalize_case({'case_id': 'noq', 'candidates': [
            {'id': 'a', 'title': 'Blood pressure telemonitoring study', 'abstract': 'Telemonitoring for blood pressure.'}]})
        s = sq_search.screen_case(case2)['screened'][0]
        self.assertEqual(s['decision'], 'borderline_review')
        self.assertIn('query_missing', s['reason_codes'])


class TestCliAndVerification(unittest.TestCase):
    def _prepare_case(self, tmp, case_id='demo-cli-1'):
        obj = sq_io.read_json(ASSET)
        obj['case_id'] = case_id
        p = Path(tmp) / 'case.json'
        write_json(p, obj)
        return str(p)

    def test_run_cli_end_to_end_verify_and_idempotence(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp = self._prepare_case(tmp)
            out1 = str(Path(tmp) / 'out1')
            out2 = str(Path(tmp) / 'out2')
            r = run_cli('run', cp, out1, '--input-dir', tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            d = json.loads(r.stdout)
            self.assertTrue(d['ok'])
            res = json.loads(Path(out1, 'result.json').read_text(encoding='utf8'))
            self.assertEqual(res['case_id'], 'demo-cli-1')
            for f in ('case_id', 'query', 'candidates', 'screening_rationale', 'evaluations', 'evidence_records',
                      'omissions', 'conflicts', 'status', 'uncertainty', 'limitations', 'reviewer_notes'):
                self.assertIn(f, res)
            self.assertEqual(res['contract_fill']['reviewer_notes']['status'], 'placeholder')
            self.assertEqual(res['contract_fill']['evaluations']['status'], 'mapped')
            self.assertEqual(res['contract_fill']['evidence_records']['source'], 'evidence_index')
            self.assertEqual(res['status'], 'partial')
            self.assertTrue(res['run_meta']['self_check']['ok'])
            self.assertEqual(len(res['evidence_index']), res['eval_counts']['evidence_items'])
            v = run_cli('verify', cp, str(Path(out1, 'result.json')))
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertTrue(json.loads(v.stdout)['ok'])
            self.assertEqual(run_cli('run', cp, out2, '--input-dir', tmp).returncode, 0)
            self.assertEqual(Path(out1, 'result.json').read_bytes(), Path(out2, 'result.json').read_bytes())
            d1 = str(Path(tmp) / 'demo1')
            d2 = str(Path(tmp) / 'demo2')
            self.assertEqual(run_cli('demo', d1).returncode, 0)
            self.assertEqual(run_cli('demo', d2).returncode, 0)
            self.assertEqual(Path(d1, 'result.json').read_bytes(), Path(d2, 'result.json').read_bytes())
            self.assertEqual(Path(d1, 'comparison.json').read_bytes(), Path(d2, 'comparison.json').read_bytes())

    def test_comparison_full_vs_naive(self):
        obj = sq_io.read_json(ASSET)
        case = sq_io.normalize_case(obj, str(Path(ASSET).parent))
        sc = sq_search.screen_case(case)
        ev = sq_eval.evaluate_case(case)
        ns = sq_search.naive_screen(case)
        ne = sq_eval.naive_evaluate_case(case)
        comp = sq_eval.compare_methods(case, sc, ev, ns, ne, obj['_demo_gold'])
        self.assertEqual(comp['screening']['full']['precision'], 1.0)
        self.assertEqual(comp['screening']['naive']['precision'], 0.7)
        self.assertEqual(comp['screening']['full']['recall'], 1.0)
        self.assertEqual(comp['screening']['naive']['recall'], 1.0)
        self.assertEqual(comp['evaluation']['full']['checkpoints_with_evidence'],
                         comp['evaluation']['full']['checkpoints_judged'])
        self.assertEqual(comp['evaluation']['naive']['checkpoints_with_evidence'], 0)
        self.assertEqual(comp['evaluation']['full']['abstained_documents'], 6)
        self.assertEqual(comp['evaluation']['naive']['abstained_documents'], 0)
        self.assertEqual(comp['evaluation']['full']['dimensions_covered_avg'], 4.0)
        self.assertEqual(comp['evaluation']['naive']['dimensions_covered_avg'], 0.0)
        g = comp['evaluation']['gold_overall']
        self.assertEqual((g['total'], g['full_agree'], g['naive_agree']), (7, 7, 0))

    def test_verify_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp = self._prepare_case(tmp)
            out = str(Path(tmp) / 'out')
            self.assertEqual(run_cli('run', cp, out, '--input-dir', tmp).returncode, 0)
            res = json.loads(Path(out, 'result.json').read_text(encoding='utf8'))
            res['case_id'] = 'wrong-id'
            del res['omissions']
            for ev in res['evaluations']:
                if ev['doc_id'] == 'trial-high':
                    ev['overall']['grade'] = 'low'
                for ck in ev['checkpoints']:
                    if ck['evidence']:
                        ck['evidence'][0]['quote'] = 'A fabricated quote not in the source.'
                        break
            res['evidence_index'][0]['quote'] = 'Another fabricated quote.'
            bad = write_json(Path(tmp) / 'tampered.json', res)
            v = run_cli('verify', cp, bad)
            self.assertEqual(v.returncode, 1)
            rep = json.loads(v.stdout)
            self.assertFalse(rep['ok'])
            failed = {c['name'] for c in rep['checks'] if not c['ok']}
            for name in ('case_id_preserved', 'contract_fields_present', 'evidence_quotes_verified',
                         'evidence_index_quotes_verified', 'overall_grades_recomputed'):
                self.assertIn(name, failed)

    def test_cli_error_diagnostics_and_inspect(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'bad.json'
            bad.write_text('{not json', encoding='utf8')
            r = run_cli('run', str(bad), str(Path(tmp) / 'o'))
            self.assertEqual(r.returncode, 2)
            d = json.loads(r.stdout)
            self.assertEqual(d['error'], 'ValueError')
            self.assertIn('invalid JSON', d['message'])
            self.assertEqual(run_cli('verify', str(bad), str(Path(tmp) / 'missing.json')).returncode, 2)
            self.assertEqual(run_cli('nonsense').returncode, 2)
            self.assertEqual(run_cli().returncode, 2)
            good = write_json(Path(tmp) / 'case.json', {'case_id': 'x', 'candidates': []})
            self.assertEqual(run_cli('verify', good, str(Path(tmp) / 'no-result.json')).returncode, 2)
            self.assertEqual(run_cli('run', good).returncode, 2)
            ins = run_cli('inspect', ASSET)
            self.assertEqual(ins.returncode, 0)
            summary = json.loads(ins.stdout)
            self.assertEqual(summary['case_id'], 'demo-sq-001')
            self.assertEqual(summary['candidate_count'], 10)
            rub = run_cli('rubric')
            self.assertEqual(rub.returncode, 0)
            self.assertEqual(json.loads(rub.stdout)['version'], 'sq-rubric/1.0')


if __name__ == '__main__':
    unittest.main()
