"""Regression tests for the search-quality skill (stdlib unittest, offline, synthetic data only)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zlib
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


def _tiny_pdf(text):
    stream = ('BT /F1 12 Tf 72 720 Td (' + text + ') Tj ET').encode('latin-1')
    comp = zlib.compress(stream)
    nl = bytes([10])
    return (b'%PDF-1.4' + nl + b'1 0 obj' + nl + b'<< /Length ' + str(len(comp)).encode() +
            b' /Filter /FlateDecode >>' + nl + b'stream' + nl + comp + nl + b'endstream' + nl +
            b'endobj' + nl + b'%%EOF' + nl)


class TestRobustInputFormats(unittest.TestCase):
    def _nested_case_obj(self):
        crossref = {'DOI': '10.1/a', 'title': ['Telemonitoring trial'], 'abstract': '<jats:p>We randomized 100 patients.</jats:p>',
                    'author': [{'given': 'Ann', 'family': 'Lee'}], 'issued': {'date-parts': [[2021, 5]]},
                    'container-title': ['J Test'], 'reference': [{'DOI': '10.1/b', 'article-title': 'Background', 'year': '2018'}]}
        epmc = {'id': '29999999', 'pmcid': 'PMC1234567', 'title': 'Telemonitoring follow-up study',
                'abstractText': '<h4>Methods</h4>We enrolled 80 patients with hypertension.', 'pubYear': '2022',
                'journalTitle': 'BMJ Test', 'authorString': 'Wang X, Li Y.', 'doi': '10.1/epmc1',
                'isOpenAccess': 'Y',
                'fullTextUrlList': {'fullTextUrl': [{'url': 'https://example.invalid/x', 'availability': 'Open access'}]}}
        return {'case_id': 'x1', 'question': 'telemonitoring',
                'sources': {'crossref': {'message': {'items': [crossref, {'DOI': '10.1/b', 'title': ['Background cohort']}]}},
                            'epmc': {'resultList': {'result': [epmc]}}}}

    def test_crossref_europepmc_markup_and_nested_records(self):
        case = sq_io.normalize_case(self._nested_case_obj())
        self.assertEqual(len(case['candidates']), 3)
        self.assertIn('candidate_source:nested_record_scan', case['notes'])
        a, b, e = case['candidates']
        self.assertEqual((a['doc_id'], a['title'], a['year'], a['venue']), ('10.1/a', 'Telemonitoring trial', 2021, 'J Test'))
        self.assertEqual(a['authors'], ['Ann Lee'])
        self.assertEqual(a['abstract'], 'We randomized 100 patients.')
        self.assertEqual(a['availability'], 'abstract_only')
        self.assertEqual((a['references'][0]['doi'], a['references'][0]['year']), ('10.1/b', 2018))
        self.assertEqual((b['doc_id'], b['year'], b['availability']), ('10.1/b', None, 'metadata_only'))
        self.assertEqual((e['doc_id'], e['year'], e['venue']), ('29999999', 2022, 'BMJ Test'))
        self.assertEqual(e['authors'][0], 'Wang X')
        self.assertEqual(e['urls'], ['https://example.invalid/x'])
        self.assertIn('## Methods', e['abstract'])
        self.assertIn('We enrolled 80 patients with hypertension.', e['abstract'])
        self.assertEqual(e['availability'], 'abstract_only')
        self.assertEqual(e['extra'].get('pmcid'), 'PMC1234567')
        self.assertNotIn('identifier_url', a['missing_fields'])
        self.assertNotIn('identifier_url', e['missing_fields'])
        self.assertEqual(b['missing_fields'], ['abstract', 'year', 'venue', 'authors'])
        flat = sq_io.normalize_case({'case_id': 't', 'works': [{'DOI': '10.1/z', 'title': ['Single top-level work']}]})
        self.assertEqual(flat['candidates'][0]['doc_id'], '10.1/z')
        self.assertEqual(sq_io._clean_markup('rate p<0.05 and q>0.3'), 'rate p<0.05 and q>0.3')

    def test_pdf_extraction_and_directory_json_scan(self):
        body = 'We randomized 240 adults with hypertension to telemonitoring versus usual care. ' * 4
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / 'paper.pdf').write_bytes(_tiny_pdf(body))
            self.assertIn('We randomized 240 adults', sq_io.extract_pdf_text(t / 'paper.pdf') or '')
            (t / 'garbage.pdf').write_bytes(b'%PDF-1.4 not really a pdf')
            (t / 'crossref_works.json').write_text(json.dumps({'message': {'items': [
                {'DOI': '10.1/a', 'title': ['Scan record'], 'issued': {'date-parts': [[2020]]}}]}}), encoding='utf8')
            (t / 'reference_graph.json').write_text('{"edges": []}', encoding='utf8')
            (t / 'import_state.json').write_text('{"batch": 2}', encoding='utf8')
            notes = []
            sq_io._scan_input_files(t, notes)
            joined = ' '.join(notes)
            self.assertIn('pdf_text_extracted:paper.pdf', joined)
            self.assertIn('skipped_unparseable_pdf:garbage.pdf', joined)
            self.assertIn('json_records_loaded:crossref_works.json:1', joined)
            self.assertIn('skipped_state_or_index_json:reference_graph.json', joined)
            self.assertIn('skipped_state_or_index_json:import_state.json', joined)
            case = sq_io.normalize_case({'case_id': 'scan-pdf'}, tmp)
            by = {c['doc_id']: c for c in case['candidates']}
            self.assertIn('paper', by)
            self.assertIn('10.1/a', by)
            self.assertEqual(by['paper']['availability'], 'full_text')
            self.assertEqual(by['10.1/a']['year'], 2020)
            self.assertTrue(any('pdf_text_extracted:paper.pdf' in n for n in by['paper']['notes']))
            self.assertEqual(by['paper']['blocks'][0]['block_id'], 'paper-b000')
            self.assertNotIn('garbage', by)


class TestInputRubricGraphAndFailure(unittest.TestCase):
    def _full_text(self):
        return NL.join([
            '## Methods',
            'We randomized 120 adults with hypertension to telemonitoring versus usual care.',
            'Allocation concealment used a central web system and outcome assessors were blinded.',
            'The primary outcome was systolic blood pressure at 12 months measured with a validated device.',
            'Sample size was calculated assuming a 5 mmHg difference and 10% loss to follow-up.',
        ])

    def _wf_case_obj(self):
        return {
            'case_id': 'wf-1', 'research_question': 'telemonitoring hypertension blood pressure',
            'queries': ['telemonitoring hypertension', 'home blood pressure telemonitoring'],
            'import_state': {'batch': 2, 'last_imported': '2024-05-01'},
            'rubric': [
                {'id': 'Q1', 'question': 'Was allocation concealment adequate?', 'keywords': ['allocation concealment', 'central web']},
                {'id': 'Q2', 'question': 'Were outcome assessors blinded?', 'keywords': ['blinded', 'outcome assessors']},
                {'id': 'Q3', 'question': 'Was the sample size justified?', 'keywords': ['sample size', 'power calculation']},
                {'id': 'Q4', 'question': 'Did the report describe the intervention content?'},
            ],
            'output_contract': ['case_id', 'ranked_literature', 'references', 'import_state', 'evidence_records', 'quality_appraisals'],
            'candidates': [
                {'id': 't1', 'title': 'Randomized controlled trial of telemonitoring for hypertension', 'year': 2021,
                 'doi': '10.1/t1', 'venue': 'J Test', 'abstract': 'A randomized trial of telemonitoring in hypertension.',
                 'full_text': self._full_text(),
                 'reference': [{'DOI': '10.1/t2', 'title': 'Usual care comparison study', 'year': 2019},
                               {'DOI': '10.9/ext', 'title': 'External background paper', 'year': 2010}]},
                {'id': 't2', 'title': 'Usual care comparison study of hypertension', 'year': 2019, 'doi': '10.1/t2',
                 'venue': 'J Test', 'abstract': 'Usual care cohort in hypertension telemonitoring.'},
            ],
        }

    def test_input_rubric_flags_derived_cues(self):
        case = sq_io.normalize_case(self._wf_case_obj())
        rub = case['input_rubric']
        self.assertEqual([r['id'] for r in rub], ['Q1', 'Q2', 'Q3', 'Q4'])
        self.assertEqual([r['cue_source'] for r in rub], ['explicit', 'explicit', 'explicit', 'derived'])
        self.assertTrue(rub[3]['cues'])
        ev = sq_eval.evaluate_case(case)
        self.assertEqual(ev['rubric_version'], 'input-rubric/1.0')
        self.assertEqual(ev['counts']['rubric_source'], 'input')
        by = {e['doc_id']: e for e in ev['evaluations']}
        t1 = by['t1']
        cps = {c['id']: c for c in t1['checkpoints']}
        self.assertEqual((cps['Q1']['status'], cps['Q1']['grade'], cps['Q1']['dimension']), ('reported', 'low_concern', 'design'))
        self.assertTrue(cps['Q1']['evidence'])
        self.assertEqual(cps['Q1']['cue_source'], 'explicit')
        self.assertEqual(cps['Q4']['status'], 'not_reported')
        self.assertEqual(cps['Q4']['cue_source'], 'derived')
        self.assertIn('derived', cps['Q4']['rationale'])
        t2 = by['t2']
        self.assertEqual(t2['overall']['grade'], 'insufficient_evidence')
        self.assertTrue(all(c['status'] == 'insufficient_evidence' for c in t2['checkpoints']))

    def test_reference_graph_workflow_echo_and_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp = write_json(Path(tmp) / 'case.json', self._wf_case_obj())
            out = str(Path(tmp) / 'out')
            r = run_cli('run', cp, out, '--input-dir', tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            d = json.loads(r.stdout)
            self.assertTrue(d['ok'], d['verify_issues'])
            res = json.loads(Path(out, 'result.json').read_text(encoding='utf8'))
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(len(res['references']), 2)
            stats = res['tracking']['reference_graph']['stats']
            self.assertEqual((stats['references_total'], stats['resolved_in_corpus'], stats['unresolved_external_or_missing'], stats['edges']), (2, 1, 1, 1))
            edge = res['tracking']['reference_graph']['edges'][0]
            self.assertEqual((edge['from'], edge['to'], edge['via']), ('t1', 't2', 'doi'))
            self.assertEqual([x['rank'] for x in res['ranking']], [1, 2])
            self.assertEqual([x['doc_id'] for x in res['ranking']], [c['doc_id'] for c in res['candidates']])
            self.assertEqual(res['tracking']['input_workflow_present'], ['import_state', 'queries'])
            self.assertEqual(res['tracking']['input_workflow_echo']['import_state']['batch'], 2)
            self.assertEqual(res['query_log']['queries'], ['telemonitoring hypertension', 'home blood pressure telemonitoring'])
            self.assertEqual(res['query_log']['queries_source'], 'input_workflow')
            self.assertEqual(res['run_meta']['rubric_source'], 'input')
            self.assertIn('not_reported_ratio_some_concerns', res['run_meta']['rubric_thresholds'])
            self.assertEqual(res['run_meta']['screening_thresholds']['include'], 2.0)
            self.assertEqual(res['contract_fill']['ranked_literature']['source'], 'ranking')
            self.assertEqual(res['contract_fill']['references']['status'], 'mapped')
            self.assertEqual(res['contract_fill']['import_state']['source'], 'tracking')
            self.assertEqual(res['contract_fill']['evidence_records']['source'], 'evidence_index')
            self.assertEqual(res['contract_fill']['quality_appraisals']['source'], 'evaluations')
            self.assertTrue(any('checkpoint_rubric_from_input:4 items' in u for u in res['uncertainty']))
            self.assertTrue(any('input_workflow_fields_echoed_not_executed' in u for u in res['uncertainty']))
            v = run_cli('verify', cp, str(Path(out, 'result.json')))
            self.assertEqual(v.returncode, 0, v.stdout)

    def test_failed_input_writes_honest_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'bad.json'
            bad.write_text('{"case_id": "broken-case", "candidates": [', encoding='utf8')
            out = Path(tmp) / 'out'
            r = run_cli('run', str(bad), str(out))
            self.assertEqual(r.returncode, 2)
            d = json.loads(r.stdout)
            self.assertTrue(d['failed'])
            self.assertEqual(d['error'], 'ValueError')
            self.assertTrue((out / 'result.json').is_file())
            self.assertTrue((out / 'verify.json').is_file())
            res = json.loads((out / 'result.json').read_text(encoding='utf8'))
            self.assertEqual((res['status'], res['case_id']), ('failed_input', 'broken-case'))
            for k in ('candidates', 'ranking', 'evaluations', 'evidence_index', 'references', 'omissions', 'conflicts'):
                self.assertEqual(res[k], [], k)
            for k in ('query_log', 'tracking', 'search_summary', 'eval_counts', 'run_meta', 'contract_fill'):
                self.assertIsInstance(res[k], dict, k)
            self.assertFalse(res['run_meta']['self_check']['ok'])
            self.assertTrue(any(u.startswith('input_failed:') for u in res['uncertainty']))
            self.assertEqual(json.loads((out / 'verify.json').read_text(encoding='utf8'))['ok'], False)
            missing = run_cli('run', str(Path(tmp) / 'absent.json'), str(Path(tmp) / 'out2'))
            self.assertEqual(missing.returncode, 2)
            res2 = json.loads((Path(tmp) / 'out2' / 'result.json').read_text(encoding='utf8'))
            self.assertEqual((res2['status'], res2['case_id']), ('failed_input', 'unknown-case'))


class TestV3RobustnessAndTraceability(unittest.TestCase):
    def _full_text(self):
        return (('## Methods' + NL + 'Randomized trial of telemonitoring blood pressure. '
                 'Allocation concealment used concealed web randomization. Outcome assessors were blinded. '
                 'Sample size was justified by a power calculation. ') * 3)

    def test_companion_state_rubric_workflow_contract_and_input_graph(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            case = {'case_id': 'comp-1', 'candidates': [
                {'id': 'd1', 'title': 'Telemonitoring blood pressure randomized trial',
                 'abstract': 'Randomized trial of telemonitoring blood pressure.',
                 'year': 2021, 'doi': '10.1/d1', 'venue': 'J Test', 'authors': ['A'],
                 'availability': 'full_text', 'full_text': self._full_text()},
                {'id': 'd2', 'title': 'Usual care cohort telemonitoring blood pressure',
                 'abstract': 'Telemonitoring blood pressure usual care cohort.',
                 'year': 2020, 'doi': '10.1/d2'},
            ]}
            write_json(t / 'case.json', case)
            write_json(t / 'quality_workflow.json', {
                'queries': ['telemonitoring blood pressure', 'hypertension home monitoring'],
                'iteration_rounds': [{'round': 1, 'note': 'organizer local'}],
            })
            write_json(t / 'own16rubric.json', {'own16rubric': [
                {'id': 'Q1', 'question': 'Was allocation concealment adequate?',
                 'keywords': ['allocation concealment', 'concealed']},
                {'id': 'Q2', 'question': 'Were outcome assessors blinded?', 'keywords': ['blinded']},
                {'id': 'Q3', 'question': 'Was the sample size justified?', 'keywords': ['sample size']},
            ]})
            write_json(t / 'output_contract.json', {
                'version': '1.0', 'notes': 'meta must be ignored',
                'required_fields': ['case_id', 'evaluations', 'quality_appraisals',
                                    'reference_graph', 'scope_limits', 'review_queue']})
            write_json(t / 'reference_graph.json', {
                'nodes': [{'id': 'd1'}, {'id': 'd2'}, {'id': 'ext', 'doi': '10.9/ext'}],
                'edges': [{'source': 'd1', 'target': 'd2'},
                          {'from': 'd1', 'to': 'ext', 'relation': 'cites'}]})
            write_json(t / 'import_state.json', {'batch': 2, 'last_imported': '2024-05-01'})
            out = t / 'out'
            r = run_cli('run', str(t / 'case.json'), str(out), '--input-dir', tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            d = json.loads(r.stdout)
            self.assertTrue(d['ok'], d['verify_issues'])
            res = json.loads((out / 'result.json').read_text(encoding='utf8'))
            self.assertEqual(res['query_log']['queries_source'], 'input_workflow')
            self.assertEqual(res['query_log']['queries'],
                             ['telemonitoring blood pressure', 'hypertension home monitoring'])
            self.assertEqual(res['run_meta']['rubric_source'], 'input')
            self.assertEqual((res['rubric']['source'], res['rubric']['checkpoint_count']), ('input', 3))
            ev = {e['doc_id']: e for e in res['evaluations']}
            self.assertEqual([c['id'] for c in ev['d1']['checkpoints']], ['Q1', 'Q2', 'Q3'])
            self.assertEqual(len(ev['d1']['appraisal_dimensions']), 4)
            tr = res['tracking']
            for k in ('import_state', 'quality_workflow', 'reference_graph'):
                self.assertIn(k, tr['input_workflow_present'])
            self.assertEqual(tr['import_scope'], 'organizer_local_incremental')
            self.assertFalse(tr['import_state_applied'])
            self.assertFalse(tr['workflow_executed'])
            self.assertFalse(tr['reference_graph_applied'])
            stats = tr['reference_graph']['stats']
            self.assertTrue(stats['input_graph_present'])
            self.assertEqual((stats['references_total'], stats['resolved_in_corpus'],
                              stats['unresolved_external_or_missing'], stats['edges']), (2, 1, 1, 1))
            ig = stats['input_graph']
            self.assertEqual((ig['edges_total'], ig['edges_resolved_in_corpus'],
                              ig['edges_external_or_unresolved']), (2, 1, 1))
            self.assertFalse(ig['applied'])
            self.assertTrue(any(r2.get('origin') == 'input_reference_graph' and r2.get('resolved_doc_id') == 'd2'
                                for r2 in res['references']))
            self.assertFalse(res['scope_limits']['live_remote_coverage'])
            self.assertFalse(res['scope_limits']['global_novelty_or_latest_publication_claim'])
            cf = res['contract_fill']
            self.assertEqual(cf['quality_appraisals']['source'], 'evaluations')
            self.assertEqual(cf['reference_graph']['source'], 'references')
            self.assertEqual(cf['scope_limits']['source'], 'native')
            self.assertEqual(cf['review_queue']['source'], 'native')
            self.assertIsInstance(res['review_queue'], list)
            self.assertIn('d2', [it['doc_id'] for it in res['review_queue']])
            self.assertTrue(any('organizer_local_incremental_import_state_echoed_not_applied' in u for u in res['uncertainty']))
            self.assertTrue(any('scope_limits_declared' in u for u in res['uncertainty']))
            out2 = t / 'out2'
            self.assertEqual(run_cli('run', str(t / 'case.json'), str(out2), '--input-dir', tmp).returncode, 0)
            self.assertEqual((out / 'result.json').read_bytes(), (out2 / 'result.json').read_bytes())

    def test_nested_input_container_contract_wrapper_and_dedup_enrichment(self):
        obj = {'case_id': 'nested-2', 'input': {
            'research_question': 'telemonitoring blood pressure',
            'queries': [{'query': 'telemonitoring blood pressure'}],
            'own16rubric': [{'id': 'Q1', 'question': 'Was allocation concealed?', 'keywords': ['concealed']}],
            'output_contract': {'version': '2.0', 'note': 'ignore me',
                                'must_include': ['case_id', 'ranking', 'quality_appraisals']},
            'records': [
                {'id': 'keep', 'title': 'Telemonitoring blood pressure randomized trial',
                 'abstract': 'Randomized trial of telemonitoring blood pressure.', 'year': 2021,
                 'doi': '10.1/same', 'availability': 'full_text',
                 'full_text': '## Methods' + NL + 'We randomized 100 adults to telemonitoring blood pressure care. ' * 2},
                {'id': 'donor', 'title': 'Telemonitoring blood pressure duplicate export', 'year': 2021,
                 'doi': '10.1/same', 'abstract': 'telemonitoring blood pressure duplicate',
                 'venue': 'J Filled', 'authors': ['D'], 'keywords': ['telemonitoring']},
            ]}}
        case = sq_io.normalize_case(obj)
        self.assertEqual(case['query'], 'telemonitoring blood pressure')
        self.assertEqual(case['contract_fields'], ['case_id', 'ranking', 'quality_appraisals'])
        self.assertEqual([r['id'] for r in case['input_rubric']], ['Q1'])
        sc = sq_search.screen_case(case)
        by = {s2['doc_id']: s2 for s2 in sc['screened']}
        self.assertEqual(by['donor']['duplicate_of'], 'keep')
        self.assertEqual(by['keep']['venue'], 'J Filled')
        self.assertEqual(by['keep']['authors'], ['D'])
        self.assertNotIn('venue', by['keep']['missing_fields'])
        self.assertNotIn('authors', by['keep']['missing_fields'])
        self.assertTrue(any('metadata_enriched_from_duplicate_record' in n for n in by['keep']['source']['notes']))
        self.assertTrue(any(c['type'] == 'same_doi_different_metadata' for c in sc['conflicts']))

    def test_bias_domain_evidence_dimension_counts_and_workflow_queries(self):
        case = sq_io.normalize_case(sq_io.read_json(ASSET), str(Path(ASSET).parent))
        ev = sq_eval.evaluate_case(case)
        for e in ev['evaluations']:
            self.assertIn('dimension_counts', e['overall'])
            ids = [x['id'] for x in e['appraisal_dimensions']]
            self.assertEqual(ids, ['research_design', 'measurement_and_analysis', 'bias_risk', 'evidence_sufficiency'])
            for dom, info in e['bias_domains'].items():
                self.assertIn('worst_checkpoint_id', info)
                self.assertTrue(info['finding'])
                self.assertIn('checkpoint_details', info)
                for det in info['checkpoint_details']:
                    self.assertIn('evidence_quotes', det)
        ql, src = sq_io.workflow_queries({'quality_workflow': {'queries': ['a b']}})
        self.assertEqual((ql, src), (['a b'], 'input_workflow'))

class TestV3PdfAndContractVariants(unittest.TestCase):
    def _cmap_pdf(self):
        cmap = (b'/CIDInit /ProcSet findresource begin begincmap /CMapName /Test def '
                b'1 begincodespacerange <0000> <FFFF> endcodespacerange '
                b'1 beginbfchar <0000> <0020> endbfchar '
                b'1 beginbfrange <0001> <001A> <0061> endbfrange endcmap end end')
        base = ('telemonitoring blood pressure randomized trial hypertension sample size '
                'concealed blinded allocation concealment outcome assessors ')
        text = (base * 4).strip()
        codes = []
        for ch in text:
            if ch == ' ':
                codes.append('0000')
            else:
                codes.append('%04X' % (ord(ch) - ord('a') + 1))
        content = ('BT /F1 12 Tf 72 720 Td <' + ''.join(codes) + '> Tj ET').encode('ascii')
        ccomp = zlib.compress(content)
        mcomp = zlib.compress(cmap)
        nl = bytes([10])
        parts = [b'%PDF-1.4' + nl,
                 b'1 0 obj' + nl + b'<< /Type /Catalog /Pages 2 0 R >>' + nl + b'endobj' + nl,
                 b'2 0 obj' + nl + b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>' + nl + b'endobj' + nl,
                 b'3 0 obj' + nl + b'<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>' + nl + b'endobj' + nl,
                 b'4 0 obj' + nl + b'<< /Length ' + str(len(ccomp)).encode() + b' /Filter /FlateDecode >>' + nl + b'stream' + nl + ccomp + nl + b'endstream' + nl + b'endobj' + nl,
                 b'5 0 obj' + nl + b'<< /Type /Font /Subtype /Type0 /BaseFont /TestFont /ToUnicode 6 0 R >>' + nl + b'endobj' + nl,
                 b'6 0 obj' + nl + b'<< /Length ' + str(len(mcomp)).encode() + b' /Filter /FlateDecode >>' + nl + b'stream' + nl + mcomp + nl + b'endstream' + nl + b'endobj' + nl,
                 b'%%EOF' + nl]
        return b''.join(parts)

    def _garble_pdf(self):
        raw = bytes([0, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31]) * 20
        content = b'BT /F1 12 Tf 72 720 Td (' + raw + b') Tj ET'
        comp = zlib.compress(content)
        nl = bytes([10])
        return (b'%PDF-1.4' + nl + b'1 0 obj' + nl + b'<< /Length ' + str(len(comp)).encode() +
                b' /Filter /FlateDecode >>' + nl + b'stream' + nl + comp + nl + b'endstream' + nl +
                b'endobj' + nl + b'%%EOF' + nl)

    def test_pdf_tounicode_cmap_and_garble_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            good = t / 'cmap.pdf'
            good.write_bytes(self._cmap_pdf())
            text = sq_io.extract_pdf_text(good)
            self.assertIsNotNone(text)
            self.assertIn('telemonitoring blood pressure', text)
            self.assertIn('randomized trial', text)
            self.assertGreaterEqual(len(text), 200)
            bad = t / 'garble.pdf'
            bad.write_bytes(self._garble_pdf())
            self.assertIsNone(sq_io.extract_pdf_text(bad))

    def test_contract_keyword_variants_and_fixture_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = {'case_id': 'variants-1', 'research_question': 'telemonitoring blood pressure',
                   'queries': ['telemonitoring blood pressure'],
                   'output_contract': ['literature_items', 'quality_judgments', 'checklist_items',
                                       'claim_boundaries', 'manual_review_queue', 'reference_workflow',
                                       'appraisal_rubric'],
                   'candidates': [
                       {'id': 'f1', 'title': 'Telemonitoring blood pressure randomized trial',
                        'abstract': 'Randomized trial of telemonitoring blood pressure.', 'year': 2021,
                        'doi': '10.1/f1', 'availability': 'full_text',
                        'full_text': ('## Methods' + NL + 'We randomized 100 adults to telemonitoring blood pressure. ' * 3),
                        'is_fixture': True, 'synthetic': 'duplicate_export_fixture', 'fixture_note': 'input fixture only'},
                       {'id': 'f2', 'title': 'Telemonitoring blood pressure usual care cohort study',
                        'abstract': 'Telemonitoring blood pressure usual care cohort.', 'year': 2020,
                        'doi': '10.1/f2', 'is_fixture': True},
                   ]}
            cp = write_json(Path(tmp) / 'case.json', obj)
            out = Path(tmp) / 'out'
            r = run_cli('run', cp, str(out), '--input-dir', tmp)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(json.loads(r.stdout)['ok'])
            res = json.loads((out / 'result.json').read_text(encoding='utf8'))
            by = {c['doc_id']: c for c in res['candidates']}
            self.assertEqual(by['f1']['identifiers']['is_fixture'], True)
            self.assertEqual(by['f1']['identifiers']['synthetic'], 'duplicate_export_fixture')
            self.assertEqual(by['f1']['identifiers']['fixture_note'], 'input fixture only')
            cf = res['contract_fill']
            self.assertEqual(cf['literature_items']['source'], 'candidates')
            self.assertEqual(cf['quality_judgments']['source'], 'evaluations')
            self.assertEqual(cf['appraisal_rubric']['source'], 'evaluations')
            self.assertEqual(cf['checklist_items']['source'], 'rubric')
            self.assertEqual(cf['claim_boundaries']['source'], 'uncertainty')
            self.assertEqual(cf['manual_review_queue']['source'], 'review_queue')
            self.assertEqual(cf['reference_workflow']['source'], 'tracking')
            self.assertEqual(res['scope_limits']['fabricated_full_text_or_citation_or_status_claim'], False)

class TestV4NegationRubricAndInputVariants(unittest.TestCase):
    def test_negation_context_blocks_false_positive_cues(self):
        cand = sq_io.normalize_candidate({
            'id': 'neg1', 'title': 'Single-arm pilot of telemonitoring', 'year': 2022,
            'full_text': ('## Methods' + NL + 'We conducted an uncontrolled single-arm study. '
                          'The study was not randomized and participants were not blinded. '
                          'There was no control group. Funding was not reported and the trial was not registered. '
                          'Blinding was not used in this study.')}, 0)
        self.assertEqual(cand['availability'], 'full_text')
        self.assertEqual(sq_locate.find_evidence(cand, ['blind'], 'positive'), [])
        self.assertEqual(sq_locate.find_evidence(cand, ['randomized'], 'positive'), [])
        self.assertEqual(sq_locate.find_evidence(cand, ['funding'], 'positive'), [])
        d2 = sq_locate.find_evidence(cand, ['high:no control group'], 'risk')
        self.assertTrue(d2 and d2[0]['severe'])
        ev = sq_eval.evaluate_candidate(cand, sq_io._normalize_rubric({'items': [
            {'id': 'RND', 'question': 'Was allocation randomized?', 'keywords': ['randomized']},
            {'id': 'FUND', 'question': 'Was funding reported?', 'keywords': ['funding']},
            {'id': 'COI', 'question': 'Was conflict of interest disclosed?', 'keywords': ['conflict of interest']},
        ]}))
        cps = {c['id']: c for c in ev['checkpoints']}
        self.assertEqual((cps['RND']['status'], cps['RND']['grade']), ('not_reported', 'unclear'))
        self.assertEqual(cps['RND']['evidence'], [])
        self.assertEqual((cps['FUND']['status'], cps['FUND']['evidence']), ('not_reported', []))
        disclosed = sq_io.normalize_candidate({
            'id': 'coi1', 'title': 'Funded cohort', 'year': 2021,
            'full_text': '## Methods' + NL + 'The study was funded by a national grant. The authors declare no conflict of interest.'}, 0)
        found = sq_locate.find_evidence(disclosed, ['conflict of interest'], 'positive')
        self.assertTrue(found and 'no conflict of interest' in found[0]['quote'])
        ev2 = sq_eval.evaluate_candidate(disclosed, sq_io._normalize_rubric({'items': [
            {'id': 'COI', 'question': 'Was conflict of interest disclosed?', 'keywords': ['conflict of interest']}]}))
        self.assertEqual({c['id']: c for c in ev2['checkpoints']}['COI']['status'], 'reported')
        cn = sq_io.normalize_candidate({'id': 'cn1', 'title': '单臂研究', 'year': 2021,
            'full_text': '方法\n本研究无对照组，共纳入120例患者。'}, 0)
        self.assertEqual(sq_locate.find_evidence(cn, ['对照组'], 'positive'), [])
        risk = sq_locate.find_evidence(cn, ['high:无对照组'], 'risk')
        self.assertTrue(risk and risk[0]['severe'])

    def test_bias_domain_prefers_checkpoint_domain(self):
        items = sq_io._normalize_rubric({'items': [
            {'id': 'D2', 'dimension': 'design', 'question': 'Is funding disclosed?',
             'keywords': ['funding'], 'bias_domain': 'funding'}]})
        cand = sq_io.normalize_candidate({'id': 'bd1', 'title': 'Cohort study', 'year': 2021,
            'full_text': '## Methods' + NL + 'The study was funded by a grant.'}, 0)
        ev = sq_eval.evaluate_candidate(cand, items)
        self.assertEqual(list(ev['bias_domains'].keys()), ['funding'])
        self.assertIn('D2', ev['bias_domains']['funding']['checkpoint_ids'])

    def test_rubric_dict_of_lists_and_question_aliases(self):
        raw = {'dimensions': {
            'design': ['Is the design described?', {'id': 'd2', 'prompt': 'Was allocation concealed?', 'keywords': ['allocation conceal']}],
            'sample': [{'statement': 'Was sample size reported?'}]}}
        items = sq_io._normalize_rubric(raw)
        self.assertEqual(len(items), 3)
        by = {i['id']: i for i in items}
        self.assertEqual((by['design-01']['dimension'], by['design-01']['question']), ('design', 'Is the design described?'))
        self.assertEqual((by['d2']['dimension'], by['d2']['question'], by['d2']['cue_source']),
                         ('design', 'Was allocation concealed?', 'explicit'))
        self.assertEqual((by['sample-01']['dimension'], by['sample-01']['question'], by['sample-01']['cue_source']),
                         ('sample', 'Was sample size reported?', 'derived'))
        flat = sq_io._normalize_rubric({'design': ['Is design clear?'], 'sample': ['Is sampling clear?']})
        self.assertEqual([(i['dimension'], i['question']) for i in flat],
                         [('design', 'Is design clear?'), ('sample', 'Is sampling clear?')])

    def test_pages_aliases_contract_wrapper_and_scan_limits(self):
        cand = sq_io.normalize_candidate({'document_id': 'doc-9', 'title': 'Paged paper',
            'pages': [{'page': 1, 'section': 'Abstract', 'text': 'Summary only.'},
                      {'page': 2, 'section': 'Methods', 'text': 'We randomized 90 adults with hypertension to telemonitoring.'}]}, 0)
        self.assertEqual(cand['doc_id'], 'doc-9')
        self.assertEqual(cand['source_kind'], 'pages')
        self.assertEqual([b['page'] for b in cand['blocks']], [1, 2])
        self.assertEqual(cand['availability'], 'full_text')
        self.assertTrue(any(b['section'] == 'Methods' and 'randomized' in b['text'] for b in cand['blocks']))
        alias = sq_io.normalize_candidate({'id': 'ex1', 'title': 'Alias paper',
            'extracted_text': '## Methods' + NL + 'We randomized 60 adults to telemonitoring or usual care.'}, 0)
        self.assertEqual((alias['source_kind'], alias['availability']), ('full_text', 'full_text'))
        self.assertEqual(sq_io._contract_names({'result.json': ['case_id', 'ranking', 'risk_of_bias']}),
                         ['case_id', 'ranking', 'risk_of_bias'])
        self.assertEqual(sq_io._contract_names({'result': {'ranking': 'list', 'outcome_table': 'table'}}),
                         ['ranking', 'outcome_table'])
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / 'big.pdf').write_bytes(b'%PDF-1.4' + bytes([10]) + b' ' * (420 * 1024))
            (t / 'notes.txt').write_text('x' * (420 * 1024), encoding='utf8')
            notes = []
            recs = sq_io._scan_input_files(t, notes)
            joined = ';'.join(notes)
            self.assertIn('skipped_unparseable_pdf:big.pdf', joined)
            self.assertNotIn('skipped_large_file:big.pdf', joined)
            self.assertIn('skipped_large_file:notes.txt', joined)
            self.assertFalse(any(r.get('file') == 'big.pdf' for r in recs))

    def test_split_sentences_handles_newline_boundaries(self):
        sents = sq_io.split_sentences('First sentence ends here.' + NL + 'Second sentence starts here and has more words.')
        self.assertEqual(len(sents), 2)
        self.assertEqual(sents[0][2], 'First sentence ends here.')
        cand = sq_io.normalize_candidate({'id': 'nl1', 'title': 'T', 'full_text': '## Methods' + NL +
            'The trial was open-label and participants were not blinded.' + NL +
            'The primary outcome was change in systolic blood pressure at 12 months.'}, 0)
        ev = sq_locate.find_evidence(cand, ['open-label'], 'risk')
        self.assertTrue(ev and ev[0]['quote'] == 'The trial was open-label and participants were not blinded.')

    def test_cjk_query_glossary_and_low_overlap_fallback(self):
        terms = sq_search.query_terms('远程监测对高血压患者血压控制的效果')
        self.assertIn('telemonitoring', terms)
        self.assertIn('hypertension', terms)
        self.assertNotIn('hypertension', sq_search.query_terms('telemonitoring blood pressure'))
        case = sq_io.normalize_case({'case_id': 'cjk1', 'research_question': '远程监测对高血压患者血压控制的效果',
            'candidates': [
                {'id': 'en1', 'title': 'Telemonitoring for hypertension blood pressure control', 'year': 2022,
                 'abstract': 'Randomized trial of telemonitoring among patients with hypertension.'},
                {'id': 'far1', 'title': 'Quantum chemistry of crystal lattices', 'year': 2022,
                 'abstract': 'Lattice energy calculations.'}]})
        sc = sq_search.screen_case(case)
        by = {s['doc_id']: s for s in sc['screened']}
        self.assertEqual(by['en1']['decision'], 'include')
        self.assertIn('telemonitoring', by['en1']['matched_terms'])
        self.assertEqual(by['far1']['decision'], 'borderline_review')
        self.assertIn('cross_language_low_overlap', by['far1']['reason_codes'])
        self.assertTrue(any('cjk_query' in n for n in sc['notes']))

class TestV5PdfPagesBilingualCuesAndSchema(unittest.TestCase):
    def _page_pdf(self, pages):
        def content(lines):
            return ('BT /F1 12 Tf 72 720 Td ' + ' T* '.join('(' + t + ') Tj' for t in lines) + ' ET').encode('latin-1')
        nl = bytes([10])
        n = len(pages)
        page_ids = list(range(3, 3 + n))
        cont_ids = list(range(3 + n, 3 + 2 * n))
        font_id = 3 + 2 * n
        parts = [b'%PDF-1.4' + nl,
                 b'1 0 obj' + nl + b'<< /Type /Catalog /Pages 2 0 R >>' + nl + b'endobj' + nl,
                 ('2 0 obj' + chr(10) + '<< /Type /Pages /Kids [' + ' '.join('%d 0 R' % x for x in page_ids) + '] /Count ' + str(n) + ' >>' + chr(10) + 'endobj' + chr(10)).encode('ascii')]
        for i in range(n):
            comp = zlib.compress(content(pages[i]))
            parts.append(('%d 0 obj' % page_ids[i] + chr(10) + '<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>' % (font_id, cont_ids[i]) + chr(10) + 'endobj' + chr(10)).encode('ascii'))
            parts.append(('%d 0 obj' % cont_ids[i] + chr(10) + '<< /Length ' + str(len(comp)) + ' /Filter /FlateDecode >>' + chr(10) + 'stream' + chr(10)).encode('ascii') + comp + b'\nendstream\nendobj\n')
        parts.append(('%d 0 obj' % font_id + chr(10) + '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>' + chr(10) + 'endobj' + chr(10)).encode('ascii'))
        parts.append(b'%%EOF\n')
        return b''.join(parts)

    def test_pdf_multipage_order_page_markers_and_sections(self):
        pages = [
            ['Abstract', 'We randomized 240 adults with hypertension to telemonitoring versus usual care in two clinics. The primary outcome was systolic blood pressure at twelve months. This sentence keeps the extraction above the minimum quality threshold.', 'Methods', 'Allocation concealment used a central web system and outcome assessors were blinded. Sample size was justified by a power calculation.'],
            ['Results', '#H #A LM MNLI-m MRPC SST-2', 'The intervention group showed lower systolic blood pressure than usual care at twelve months. Adverse events were similar between groups and reported in the text.'],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'multi.pdf'
            p.write_bytes(self._page_pdf(pages))
            txt = sq_io.extract_pdf_text(p)
            self.assertTrue(txt)
            self.assertLess(txt.index('[[page 1]]'), txt.index('[[page 2]]'))
            self.assertIn('# Abstract', txt)
            self.assertIn('# Methods', txt)
            self.assertIn('# Results', txt)
            blocks = sq_io.parse_blocks(txt, 'mp')
            self.assertEqual([b['page'] for b in blocks], [1, 1, 2])
            self.assertEqual([b['section'] for b in blocks], ['Abstract', 'Methods', 'Results'])
            self.assertIn('#H #A LM', blocks[-1]['text'])
            self.assertEqual(blocks[-1]['section'], 'Results')

    def test_pdf_sibling_text_fallback_and_nested_directory_scan(self):
        body = 'We randomized 240 adults with hypertension to telemonitoring versus usual care in two clinics. ' * 3
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / 'paper.pdf').write_bytes(_tiny_pdf(body))
            (t / 'paper.txt').write_text('sibling text should not duplicate a parseable pdf', encoding='utf8')
            (t / 'broken.pdf').write_bytes(b'%PDF-1.4 not really a pdf')
            (t / 'broken.txt').write_text('## Methods' + NL + 'We randomized 120 adults with hypertension to telemonitoring and usual care.' + NL, encoding='utf8')
            deep = t / 'part1' / 'part2'
            deep.mkdir(parents=True)
            (deep / 'deep.txt').write_text('## Methods' + NL + 'Deep nested full text about telemonitoring and hypertension.', encoding='utf8')
            notes = []
            recs = sq_io._scan_input_files(t, notes)
            joined = ' '.join(notes)
            self.assertIn('pdf_text_extracted_from_sibling:broken.pdf:broken.txt', joined)
            self.assertIn('skipped_text_sibling_of_pdf:paper.txt', joined)
            by = {r['id']: r for r in recs}
            self.assertIn('paper', by)
            self.assertIn('broken', by)
            self.assertIn('part1-part2-deep', by)
            self.assertNotIn('paper.txt', [r.get('file') for r in recs])
            case = sq_io.normalize_case({'case_id': 'sib'}, tmp)
            docs = {c['doc_id']: c for c in case['candidates']}
            self.assertEqual(docs['paper']['availability'], 'full_text')
            self.assertIn('We randomized 240 adults', docs['paper']['blocks'][0]['text'])
            self.assertIn('pdf_text_extracted_from_sibling:broken.pdf:broken.txt', docs['broken']['notes'])
            self.assertEqual(docs['part1-part2-deep']['availability'], 'full_text')
            direct = sq_io.normalize_candidate({'id': 'direct', 'title': 'Direct', 'pdf_path': 'broken.pdf'}, 0, tmp)
            self.assertEqual((direct['availability'], direct['source_kind']), ('full_text', 'full_text'))
            self.assertTrue(any('pdf_text_extracted_from_sibling:broken.pdf:broken.txt' in n for n in direct['notes']))

    def test_bilingual_derived_cues_and_explicit_cjk_expansion(self):
        rub = sq_io._normalize_rubric({'items': [
            {'id': 'CN1', 'question': '研究是否采用随机分配和分配隐藏？'},
            {'id': 'CN2', 'question': '测量工具的信度和效度是否报告？'},
            {'id': 'EN1', 'question': 'Was the trial randomized and were participants blinded?'},
            {'id': 'KW1', 'question': '随机化?', 'keywords': ['随机分配']},
        ]})
        by = {r['id']: r for r in rub}
        self.assertEqual(by['CN1']['cue_source'], 'derived')
        self.assertTrue(any('randomi' in c for c in by['CN1']['cues']))
        self.assertTrue(any(c in by['CN1']['cues'] for c in ('allocation conceal', 'concealed allocation')))
        self.assertTrue(any('random' in c for c in by['EN1']['cues']))
        self.assertIn('blind', by['EN1']['cues'])
        self.assertTrue(any(not sq_io.RUBRIC_CJK_RX.search(c) for c in by['CN2']['cues']))
        self.assertEqual(by['KW1']['cue_source'], 'explicit')
        self.assertIn('randomi', by['KW1']['cues'])
        full = NL.join([
            '## Methods',
            'We randomized 120 adults with hypertension to telemonitoring versus usual care.',
            'Allocation concealment used a central web system and outcome assessors were blinded.',
            'The primary outcome was systolic blood pressure measured with a validated device.',
            'Reliability was assessed with Cronbach alpha and validity was established in a pilot study.'])
        cand = sq_io.normalize_candidate({'id': 'bi1', 'title': 'Bilingual trial', 'year': 2021, 'full_text': full}, 0)
        ev = sq_eval.evaluate_candidate(cand, rub)
        cps = {c['id']: c for c in ev['checkpoints']}
        self.assertEqual(cps['CN1']['status'], 'reported')
        self.assertEqual(cps['CN2']['status'], 'reported')
        self.assertEqual(cps['EN1']['status'], 'reported')
        self.assertEqual(cps['KW1']['status'], 'reported')
        self.assertTrue(all(c['evidence'] for c in cps.values()))

    def test_json_schema_contract_properties_and_hash_table_lines(self):
        self.assertEqual(
            sq_io._contract_names({'type': 'object', 'title': 'output',
                                   'properties': {'case_id': {'type': 'string'},
                                                  'quality_appraisals': {'type': 'array'},
                                                  'status': {'type': 'string'}}}),
            ['case_id', 'quality_appraisals', 'status'])
        case = sq_io.normalize_case({'case_id': 'schema1', 'output_contract': {
            'type': 'object', 'properties': {'case_id': {'type': 'string'}, 'ranking': {'type': 'array'}}}})
        self.assertEqual(case['contract_fields'], ['case_id', 'ranking'])
        blocks = sq_io.parse_blocks(NL.join(['# Abstract', 'Summary text here.', '', '#H #A LM MNLI-m MRPC SST-2', 'Body text stays in the same section.']), 'h1')
        self.assertEqual(blocks[0]['section'], 'Abstract')
        self.assertEqual({b['section'] for b in blocks}, {'Abstract'})
        self.assertTrue(any('#H #A LM' in b['text'] for b in blocks))


if __name__ == '__main__':
    unittest.main()
