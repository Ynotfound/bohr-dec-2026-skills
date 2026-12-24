import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / 'skills' / 'search-federated'
SCRIPTS = SKILL_DIR / 'scripts'
CLI = SCRIPTS / 'fedsearch.py'
DEMO_CASE = SKILL_DIR / 'assets' / 'demo_case.json'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import fs_core


def run_cli(args, cwd):
    return subprocess.run([sys.executable, '-B', str(CLI)] + list(args), cwd=str(cwd), capture_output=True, text=True, encoding='utf-8')


def crossref_rec(doi='10.1000/demo.1', title='Graph Neural Networks for Molecular Property Prediction', year=2022, authors=None, journal='Journal of Cheminformatics', abstract='Graph neural networks are benchmarked for molecular property prediction.', retracted=None):
    r = {'title': [title], 'author': authors if authors is not None else [{'given': 'Maria', 'family': 'Lopez'}, {'given': 'Wei', 'family': 'Zhang'}], 'issued': {'date-parts': [[year]]}, 'container-title': [journal], 'type': 'journal-article', 'abstract': abstract}
    if doi:
        r['DOI'] = doi
    if retracted is not None:
        r['is_retracted'] = retracted
    return r


def pubmed_rec(pmid='11111111', doi='10.1000/demo.1', title='Graph neural networks for molecular property prediction', year='2022', authors='Lopez M, Zhang W', journal='J Cheminform', abstract='Graph neural networks are benchmarked for molecular property prediction across datasets.', retracted=None, **extra):
    r = {'pmid': pmid, 'title': title, 'authorString': authors, 'pubYear': year, 'journalTitle': journal, 'abstractText': abstract, 'pubtype': 'Journal Article'}
    if doi:
        r['doi'] = doi
    if retracted is not None:
        r['is_retracted'] = retracted
    r.update(extra)
    return r


class SkillTestBase(unittest.TestCase):
    def setUp(self):
        base = os.environ.get('PUBLIC_TMP') or None
        self.tmp = Path(tempfile.mkdtemp(prefix='fedskill-', dir=base))

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def write_case(self, obj, name='case.json', sub=None):
        d = self.tmp / sub if sub else self.tmp
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
        return p

    def write_text(self, rel, text):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
        return p


class NormalizationTests(SkillTestBase):
    def test_identifier_and_text_helpers(self):
        self.assertEqual(fs_core.norm_doi('https://doi.org/10.1000/ABC.101'), '10.1000/abc.101')
        self.assertEqual(fs_core.norm_doi('doi: 10.1000/demo.2'), '10.1000/demo.2')
        self.assertEqual(fs_core.norm_doi('not a doi'), '')
        self.assertEqual(fs_core.norm_pmid('PMID: 12345'), '12345')
        self.assertEqual(fs_core.norm_pmcid('pmcid: pmc123'), 'PMC123')
        self.assertEqual(fs_core.norm_arxiv('arXiv:2101.00001v2'), '2101.00001')
        self.assertEqual(fs_core.fold('Schrodinger Equation'), 'schrodinger equation')
        self.assertEqual(fs_core.clean_text(None), '')
        self.assertEqual(fs_core.clean_text(['a', 'b']), 'a; b')
        self.assertIn('graph', fs_core.tokenize('Graph neural networks for molecules'))
        self.assertNotIn('for', fs_core.tokenize('Graph neural networks for molecules'))

    def test_year_and_missing_vs_unknown_states(self):
        self.assertEqual(fs_core.parse_year('2021'), (2021, 'ok'))
        self.assertEqual(fs_core.parse_year({'date-parts': [[2020, 5, 1]]}), (2020, 'ok'))
        self.assertEqual(fs_core.parse_year(None), (None, 'missing'))
        self.assertEqual(fs_core.parse_year('n.d.'), (None, 'unknown'))
        self.assertEqual(fs_core.parse_year(99), (99, 'unknown'))
        rec, why = fs_core.normalize_raw({'title': '', 'author': [], 'issued': {'date-parts': [['n.d.']]}}, 'crossref', 0, 'S1')
        self.assertIsNone(rec)
        self.assertEqual(why, 'no_title_or_identifier')
        rec2, why2 = fs_core.normalize_raw({'title': ['A Study of Things'], 'issued': {'date-parts': [['n.d.']]}}, 'crossref', 0, 'S1')
        self.assertFalse(why2)
        self.assertEqual(rec2['raw_id'], 'S1-R001')
        self.assertEqual(rec2['states']['doi'], 'missing')
        self.assertEqual(rec2['states']['year'], 'unknown')
        self.assertIsNone(rec2['retracted'])

    def test_author_parsing_variants(self):
        a = fs_core.parse_authors('Lopez M, Zhang W')
        self.assertEqual([x['family'] for x in a], ['Lopez', 'Zhang'])
        b = fs_core.parse_authors([{'family': 'Lopez', 'given': 'Maria'}])
        self.assertEqual(b[0]['name'], 'Maria Lopez')
        c = fs_core.parse_authors([{'author': {'display_name': 'Kenji Sato'}}])
        self.assertEqual(c[0]['family'], 'Sato')
        d = fs_core.parse_authors('Novak A; Silva P')
        self.assertEqual([x['family'] for x in d], ['Novak', 'Silva'])

    def test_mojibake_repair(self):
        fixed, flag = fs_core.fix_mojibake('SchrÃ¶dinger Equation')
        self.assertTrue(flag)
        self.assertEqual(fixed, 'Schrödinger Equation')
        same, flag2 = fs_core.fix_mojibake('plain text')
        self.assertFalse(flag2)
        self.assertEqual(same, 'plain text')


class DedupeTests(SkillTestBase):
    def test_exact_doi_merge_across_sources(self):
        case = {'research_question': 'graph neural networks molecular property prediction', 'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/DEMO.1')]}, 'pubmed': {'records': [pubmed_rec(doi='https://doi.org/10.1000/demo.1')]}}}
        res = fs_core.run_case(case, None, None, False)
        s = res['summary']
        self.assertEqual((s['total_raw_records'], s['total_parsed'], s['total_merged'], s['duplicate_records_removed']), (2, 2, 1, 1))
        self.assertEqual(res['status'], 'completed')
        rec = res['records'][0]
        self.assertEqual(rec['merge']['confidence'], 'exact')
        self.assertEqual(rec['merge']['sources'], ['crossref', 'pubmed'])
        self.assertEqual(rec['merge']['member_raw_ids'], ['S1-R001', 'S2-R001'])
        self.assertEqual(rec['decision'], 'include')

    def test_distinct_dois_never_merged(self):
        cfg = fs_core.load_config()
        a = fs_core.normalize_record(crossref_rec(doi='10.1000/demo.1'), 'crossref', 0, 'S1')
        b = fs_core.normalize_record(crossref_rec(doi='10.1000/demo.2'), 'crossref', 0, 'S1')
        ps = fs_core.pair_score(a, b, cfg)
        self.assertEqual(ps['score'], 0.0)
        self.assertIn('distinct', ps['class'])
        clusters, pairs, arb = fs_core.cluster_records([a, b], cfg)
        self.assertEqual(len(clusters), 2)

    def test_fuzzy_merge_without_identifiers(self):
        a_raw = {'title': ['Quantum Chemistry Benchmarks for Transition Metal Catalysts'], 'author': [{'given': 'Ivan', 'family': 'Petrov'}, {'given': 'Sara', 'family': 'Ahmed'}], 'issued': {'date-parts': [[2019]]}, 'container-title': ['Chemical Science'], 'abstract': 'Benchmark dataset of transition metal catalysts.'}
        b_raw = {'id': 'https://openalex.org/W1004', 'title': 'Quantum chemistry benchmarks for transition-metal catalysts', 'publication_year': 2019, 'authorships': [{'author': {'display_name': 'Ivan Petrov'}}], 'primary_location': {'source': {'display_name': 'Chemical Science'}}, 'abstract': 'Benchmarks for transition-metal catalysts.'}
        res = fs_core.run_case({'research_question': 'quantum chemistry catalysts', 'sources': {'crossref': {'items': [a_raw]}, 'openalex': {'results': [b_raw]}}}, None, None, False)
        self.assertEqual(res['summary']['total_merged'], 1)
        rec = res['records'][0]
        self.assertEqual(rec['merge']['confidence'], 'fuzzy')
        self.assertIn('fuzzy_merge', rec['flags'])
        self.assertEqual(rec['fields']['title'], 'Quantum Chemistry Benchmarks for Transition Metal Catalysts')
        self.assertIn('authors', [c['field'] for c in rec['conflicts']])

    def test_arbitration_band_kept_separate(self):
        p5 = {'pmid': '55555555', 'title': 'Machine learning potentials for simulating water: a review', 'authorString': 'Sato K', 'pubYear': '2023', 'journalTitle': 'Journal of Chemical Physics', 'abstractText': 'Review of machine learning potentials for water simulations.'}
        o5 = {'id': 'https://openalex.org/W9001', 'doi': 'https://doi.org/10.1000/demo.106', 'title': 'Machine Learning Potentials for Water Simulations', 'publication_year': 2022, 'authorships': [{'author': {'display_name': 'Kenji Sato'}}], 'primary_location': {'source': {'display_name': 'Journal of Chemical Physics'}}, 'abstract': 'Machine learning potentials for water simulations.'}
        res = fs_core.run_case({'research_question': 'machine learning potentials water', 'sources': {'pubmed': {'records': [p5]}, 'openalex': {'results': [o5]}}}, None, None, False)
        self.assertEqual(res['summary']['total_merged'], 2)
        self.assertEqual(res['summary']['arbitration_pairs'], 1)
        arb = res['evidence']['arbitration_queue']
        self.assertTrue(0.62 <= arb[0]['score'] < 0.86)
        self.assertEqual(res['status'], 'partial')
        self.assertIn('arbitration_pending', [g.get('type') for g in res['gaps']])


class MergeAndConflictTests(SkillTestBase):
    def test_priority_merge_conflicts_and_retraction(self):
        c = crossref_rec(doi='10.1000/demo.102', title='Retracted: Deep Learning for Protein Folding Kinetics', year=2021, authors=[{'given': 'Anna', 'family': 'Novak'}], journal='Bioinformatics', abstract='Deep learning models predict protein folding kinetics.', retracted=True)
        p = pubmed_rec(pmid='22222222', doi='10.1000/demo.102', title='Deep Learning for Protein Folding Kinetics', year='2020', authors='Novak A', journal='Bioinformatics', abstract='Deep learning models predict protein folding kinetics.', retracted=False)
        res = fs_core.run_case({'research_question': 'deep learning protein folding kinetics', 'sources': {'crossref': {'items': [c]}, 'pubmed': {'records': [p]}}}, None, None, False)
        rec = res['records'][0]
        self.assertEqual(rec['fields']['year'], 2021)
        self.assertTrue(rec['fields']['title'].startswith('Retracted:'))
        self.assertEqual(rec['provenance']['year']['source'], 'crossref')
        fields = {x['field']: x for x in rec['conflicts']}
        self.assertIn('year', fields)
        self.assertIn('retracted', fields)
        self.assertEqual(fields['retracted']['resolution'], 'safety_any_true')
        self.assertEqual(fields['year']['resolution'], 'priority_order')
        self.assertTrue(rec['merge']['retracted'])
        self.assertIn('crossref', rec['merge']['retraction_signal'])
        self.assertEqual(rec['decision'], 'exclude_retracted')
        self.assertEqual(res['retracted_records'], [rec['merged_id']])

    def test_mojibake_repaired_flag_in_merge(self):
        c = crossref_rec(doi='10.1000/demo.107', title='Schrödinger Equation Solvers for Quantum Chemistry', year=2016, authors=[{'given': 'Elena', 'family': 'Muller'}], journal='Journal of Chemical Physics', abstract='Numerical solvers.')
        p = pubmed_rec(pmid='66666666', doi='10.1000/demo.107', title='SchrÃ¶dinger Equation Solvers for Quantum Chemistry', year='2016', authors='Muller E', journal='Journal of Chemical Physics', abstract='Numerical solvers.')
        res = fs_core.run_case({'research_question': 'Schrodinger equation solvers', 'sources': {'crossref': {'items': [c]}, 'pubmed': {'records': [p]}}}, None, None, False)
        self.assertEqual(res['summary']['total_merged'], 1)
        rec = res['records'][0]
        self.assertEqual(rec['fields']['title'], 'Schrödinger Equation Solvers for Quantum Chemistry')
        self.assertIn('mojibake_repaired', rec['flags'])
        self.assertIn('mojibake_repaired', rec['merge']['anomalies'])
        self.assertNotIn('title', [x['field'] for x in rec['conflicts']])

    def test_failed_partial_empty_and_missing_sources(self):
        case = {'research_question': 'graph neural networks', 'databases': ['crossref', 'pubmed', 'openalex', 'scopus', 'arxiv'], 'sources': {
            'crossref': {'status': 'ok', 'items': [crossref_rec(doi='10.1000/demo.201', title='Graph neural networks for molecular property prediction')]},
            'pubmed': {'status': 'rate_limited', 'error': 'HTTP 429 rate limit exceeded', 'records': []},
            'openalex': {'status': 'ok', 'results': []},
            'scopus': {'status': 'failed', 'error': 'connection reset after page 1', 'records': [crossref_rec(doi='10.1000/demo.202', title='Federated learning in clinical imaging')]},
        }}
        res = fs_core.run_case(case, None, None, False)
        s = res['summary']
        self.assertEqual(s['sources_total'], 4)
        self.assertEqual(s['sources_ok'], 1)
        self.assertEqual(s['sources_partial'], 1)
        self.assertEqual(s['sources_empty'], 1)
        self.assertEqual(s['sources_failed'], 1)
        self.assertEqual(res['status'], 'partial')
        gaps = {(g.get('type'), g.get('source')) for g in res['gaps'] if g.get('source')}
        self.assertIn(('source_failed', 'pubmed'), gaps)
        self.assertIn(('source_partial', 'scopus'), gaps)
        self.assertIn(('source_empty', 'openalex'), gaps)
        self.assertIn(('source_not_provided', 'arxiv'), gaps)


class RankingTests(SkillTestBase):
    def test_ranking_relevance_formula_and_decisions(self):
        case = {'research_question': 'graph neural networks molecular property prediction', 'sources': {
            'crossref': {'items': [crossref_rec(doi='10.1000/demo.301')]},
            'pubmed': {'records': [pubmed_rec(pmid='33333333', doi='10.1000/demo.301', title='Graph neural networks for molecular property prediction', abstract='Graph neural networks for molecular property prediction.'), pubmed_rec(pmid='44444444', doi='10.1000/demo.302', title='CRISPR Screening in Primary T Cells', year='2018', authors='Garcia R', journal='Nature Methods', abstract='Methods review of CRISPR screening in primary T cells.')]},
        }}
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual(len(res['records']), 2)
        top, other = res['records'][0], res['records'][1]
        self.assertEqual((top['rank'], other['rank']), (1, 2))
        self.assertEqual(top['decision'], 'include')
        self.assertEqual(other['decision'], 'exclude_low_relevance')
        self.assertGreater(top['rank_score'], other['rank_score'])
        self.assertIn('0.55*relevance', top['rank_components']['formula'])
        self.assertEqual(top['relevance']['score'], 1.0)
        self.assertEqual(top['merge']['sources'], ['crossref', 'pubmed'])
        self.assertEqual(other['merge']['confidence'], 'single')
        self.assertIn('single_source', other['flags'])

    def test_config_switches_include_retracted_and_min_relevance(self):
        case = {'research_question': 'deep learning protein folding kinetics', 'sources': {
            'crossref': {'items': [crossref_rec(doi='10.1000/demo.102', title='Retracted: Deep Learning for Protein Folding Kinetics', year=2021, authors=[{'given': 'Anna', 'family': 'Novak'}], journal='Bioinformatics', abstract='Deep learning models predict protein folding kinetics.', retracted=True)]},
            'pubmed': {'records': [pubmed_rec(pmid='22222222', doi='10.1000/demo.102', title='Deep Learning for Protein Folding Kinetics', year='2020', authors='Novak A', journal='Bioinformatics', abstract='Deep learning models predict protein folding kinetics.')]},
        }}
        r_def = fs_core.run_case(case, None, None, False)
        self.assertEqual(r_def['records'][0]['decision'], 'exclude_retracted')
        r_inc = fs_core.run_case(case, None, {'ranking': {'include_retracted': True}}, False)
        self.assertEqual(r_inc['records'][0]['decision'], 'include')
        r_strict = fs_core.run_case(case, None, {'ranking': {'min_relevance': 1.5, 'include_retracted': True}}, False)
        self.assertEqual(r_strict['records'][0]['decision'], 'exclude_low_relevance')


class ContractAndVerifyTests(SkillTestBase):
    def test_output_contract_mapping_and_unknown_field_flag(self):
        case = {'case_id': 'contract-1', 'research_question': 'graph neural networks', 'output_contract': {'required_fields': ['case_id', 'status', 'candidates', 'query_plan', 'retrieval_strategy', 'final_report']}, 'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/demo.401')]}}}
        p = self.write_case(case, sub='c1')
        out = self.tmp / 'o1'
        r = run_cli(['run', str(p), '--out', str(out), '--no-scan'], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(res['case_id'], 'contract-1')
        self.assertIn('query_plan', res)
        self.assertEqual(res['query_plan']['queries'], res['queries'])
        self.assertIn('retrieval_strategy', res)
        self.assertEqual(res['final_report']['status'], 'not_directly_mapped')
        cc = res['contract_check']
        self.assertIn('final_report', cc['unmapped_fields'])
        mapped_names = [m['contract_field'] for m in cc['mapped_fields']]
        self.assertIn('query_plan', mapped_names)
        self.assertIn('retrieval_strategy', mapped_names)
        v = run_cli(['verify', str(p), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 0, v.stdout[-800:])
        rep = json.loads(v.stdout)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['mode'], 'full')

    def test_verify_full_internal_and_tamper_detection(self):
        case = json.loads(DEMO_CASE.read_text(encoding='utf-8'))
        res = fs_core.run_case(case, DEMO_CASE, None, True)
        rp = self.tmp / 'result.json'
        rp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding='utf-8')
        rep = fs_core.verify(str(DEMO_CASE), str(rp), skip_recompute=False)
        self.assertTrue(rep['ok'], rep['errors'][:3])
        self.assertEqual(rep['mode'], 'full')
        rep2 = fs_core.verify(str(DEMO_CASE), str(rp), skip_recompute=True)
        self.assertTrue(rep2['ok'])
        self.assertEqual(rep2['mode'], 'internal')
        tampered = json.loads(rp.read_text(encoding='utf-8'))
        tampered['records'][0]['fields']['title'] = 'Tampered Title'
        rp2 = self.tmp / 'tampered.json'
        rp2.write_text(json.dumps(tampered, ensure_ascii=False), encoding='utf-8')
        rep3 = fs_core.verify(str(DEMO_CASE), str(rp2), skip_recompute=False)
        self.assertFalse(rep3['ok'])
        tampered2 = json.loads(rp.read_text(encoding='utf-8'))
        tampered2['summary']['total_merged'] = 99
        rp3 = self.tmp / 'tampered2.json'
        rp3.write_text(json.dumps(tampered2, ensure_ascii=False), encoding='utf-8')
        rep4 = fs_core.verify(str(DEMO_CASE), str(rp3), skip_recompute=True)
        self.assertFalse(rep4['ok'])
        self.assertTrue(any('total_merged' in e for e in rep4['errors']))


class CliAndInputTests(SkillTestBase):
    def test_malformed_and_missing_case_failed_result(self):
        p = self.write_text('bad/case.json', '{not valid json')
        out = self.tmp / 'badout'
        r = run_cli(['run', str(p), '--out', str(out)], self.tmp)
        self.assertEqual(r.returncode, 2)
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(res['status'], 'failed')
        self.assertEqual(res['case_id'], 'case')
        self.assertEqual(res['records'], [])
        self.assertEqual(res['gaps'][0]['type'], 'input_failed')
        r2 = run_cli(['run', str(self.tmp / 'missing.json'), '--out', str(self.tmp / 'badout2')], self.tmp)
        self.assertEqual(r2.returncode, 2)
        res2 = json.loads((self.tmp / 'badout2' / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(res2['status'], 'failed')
        v = run_cli(['verify', str(p), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 1)
        self.assertFalse(json.loads(v.stdout)['ok'])

    def test_empty_case_and_skipped_only_records(self):
        res = fs_core.run_case({}, None, None, False)
        self.assertEqual(res['status'], 'empty')
        self.assertEqual(res['case_id'], 'unknown')
        self.assertEqual(res['summary']['total_merged'], 0)
        self.assertEqual(res['records'], [])
        case = {'case_id': 'skip-1', 'research_question': 'graph neural networks', 'sources': {'crossref': {'status': 'ok', 'items': [crossref_rec(doi='10.1000/demo.601'), {'title': '', 'author': [], 'issued': {'date-parts': [['n.d.']]}, 'type': 'journal-article'}]}}}
        res2 = fs_core.run_case(case, None, None, False)
        self.assertEqual(res2['status'], 'partial')
        self.assertEqual(res2['summary']['total_raw_records'], 2)
        self.assertEqual(res2['summary']['total_parsed'], 1)
        self.assertEqual(res2['summary']['total_skipped'], 1)
        self.assertEqual(res2['summary']['total_merged'], 1)
        self.assertIn('records_skipped', [g.get('type') for g in res2['gaps']])
        self.assertEqual(res2['sources'][0]['skipped_count'], 1)

    def test_attachment_scan_csv_and_json(self):
        case = {'case_id': 'scan-1', 'research_question': 'graph neural networks molecular property prediction', 'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/demo.1')]}}}
        d = self.tmp / 'attached'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'case.json').write_text(json.dumps(case), encoding='utf-8')
        csv_text = 'pmid,doi,title,authorString,pubYear,journalTitle,abstractText\n11111111,10.1000/demo.1,Graph neural networks for molecular property prediction,Lopez M; Zhang W,2022,J Cheminform,Graph neural networks for molecular property prediction.\n22222222,10.1000/demo.2,Federated learning in clinical imaging,Li C,2020,Medical Image Analysis,Review of federated learning.\n'
        (d / 'pubmed_export.csv').write_text(csv_text, encoding='utf-8')
        (d / 'openalex_extra.json').write_text(json.dumps({'results': [{'id': 'https://openalex.org/W1', 'doi': 'https://doi.org/10.1000/demo.3', 'title': 'CRISPR screening in primary T cells', 'publication_year': 2018, 'authorships': [{'author': {'display_name': 'Rosa Garcia'}}], 'primary_location': {'source': {'display_name': 'Nature Methods'}}}]}), encoding='utf-8')
        out = self.tmp / 'scanout'
        r = run_cli(['run', str(d / 'case.json'), '--out', str(out)], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        names = {s['name']: s for s in res['sources']}
        self.assertEqual(sorted(names), ['crossref', 'openalex', 'pubmed'])
        self.assertEqual(names['pubmed']['raw_count'], 2)
        self.assertEqual(names['openalex']['raw_count'], 1)
        s = res['summary']
        self.assertEqual((s['total_raw_records'], s['total_parsed'], s['total_merged'], s['duplicate_records_removed']), (4, 4, 3, 1))
        att = res['input_scan']['attached_files']
        parsed_files = sorted(a['file'] for a in att if a.get('parsed'))
        self.assertEqual(parsed_files, ['openalex_extra.json', 'pubmed_export.csv'])
        v = run_cli(['verify', str(d / 'case.json'), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 0, v.stdout[-800:])
        self.assertTrue(json.loads(v.stdout)['ok'])

    def test_inspect_and_compare_cli(self):
        p = self.write_case({'case_id': 'ins-1', 'research_question': 'graph neural networks', 'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/demo.501')]}}}, sub='ins')
        r = run_cli(['inspect', str(p)], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        info = json.loads(r.stdout)
        self.assertEqual(info['case_id'], 'ins-1')
        self.assertEqual(info['summary']['total_merged'], 1)
        self.assertEqual([s['name'] for s in info['sources']], ['crossref'])
        self.assertIn('sources', info['top_level_sections'])
        c = run_cli(['compare', str(p)], self.tmp)
        self.assertEqual(c.returncode, 0, c.stderr[-400:])
        cmp = json.loads(c.stdout)
        self.assertIn('not an official score', cmp['disclaimer'])
        self.assertEqual(cmp['naive_concatenation']['records_after_concat'], 1)
        self.assertEqual(cmp['skill_pipeline']['merged_records'], 1)


class DeterminismAndDemoTests(SkillTestBase):
    def test_determinism_and_input_order_independence(self):
        case = json.loads(DEMO_CASE.read_text(encoding='utf-8'))
        r1 = fs_core.run_case(case, DEMO_CASE, None, True)
        r2 = fs_core.run_case(json.loads(json.dumps(case)), DEMO_CASE, None, True)
        self.assertEqual(json.dumps(r1, sort_keys=True, ensure_ascii=False), json.dumps(r2, sort_keys=True, ensure_ascii=False))
        case2 = json.loads(json.dumps(case))
        case2['sources']['openalex']['results'] = list(reversed(case2['sources']['openalex']['results']))
        r3 = fs_core.run_case(case2, DEMO_CASE, None, True)
        key = lambda r: sorted((x['fields']['title'], x['decision'], x['merge']['n_sources'], len(x['merge']['member_raw_ids'])) for x in r['records'])
        self.assertEqual(key(r1), key(r3))
        for k in ('total_raw_records', 'total_parsed', 'total_skipped', 'total_merged', 'duplicate_records_removed', 'conflicts', 'arbitration_pairs', 'single_source_records', 'retracted_records'):
            self.assertEqual(r1['summary'][k], r3['summary'][k])

    def test_demo_cli_end_to_end(self):
        out = self.tmp / 'demo'
        r = run_cli(['demo', str(out)], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        for name in ('result.json', 'compare.json', 'verify.json'):
            self.assertTrue((out / name).is_file())
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        s = res['summary']
        self.assertEqual(s['total_raw_records'], 10)
        self.assertEqual(s['total_parsed'], 9)
        self.assertEqual(s['total_skipped'], 1)
        self.assertEqual(s['total_merged'], 5)
        self.assertEqual(s['duplicate_records_removed'], 4)
        self.assertEqual(s['conflicts'], 3)
        self.assertEqual(s['arbitration_pairs'], 1)
        self.assertEqual(s['retracted_records'], 1)
        self.assertEqual(s['fuzzy_merged_records'], 1)
        self.assertEqual(s['single_source_records'], 2)
        self.assertEqual(s['sources_failed'], 1)
        self.assertEqual((s['included_candidates'], s['excluded_candidates']), (4, 1))
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['records'][-1]['decision'], 'exclude_retracted')
        rec0 = res['records'][0]
        self.assertEqual(rec0['merged_id'], 'M001')
        self.assertEqual(rec0['merge']['confidence'], 'exact')
        self.assertEqual(rec0['merge']['sources'], ['crossref', 'openalex', 'pubmed'])
        self.assertEqual(res['retracted_records'], ['M005'])
        cmp = json.loads((out / 'compare.json').read_text(encoding='utf-8'))
        self.assertEqual(cmp['naive_concatenation']['records_after_concat'], 9)
        self.assertEqual(cmp['naive_concatenation']['distinct_after_exact_id_or_title_dedupe'], 5)
        sp = cmp['skill_pipeline']
        self.assertEqual(sp['merged_records'], 5)
        self.assertEqual(sp['duplicates_removed'], 4)
        self.assertEqual(sp['conflicts_explained'], 3)
        self.assertEqual(sp['arbitration_pairs_kept_separate'], 1)
        self.assertEqual(sp['records_with_field_provenance'], 5)
        self.assertEqual(sp['single_source_records_identified'], 2)
        self.assertEqual(sp['failed_or_empty_sources_reported'], 1)
        self.assertEqual(sp['gaps_reported'], 6)
        self.assertEqual(sp['uncertainty_items'], 7)
        rep = json.loads((out / 'verify.json').read_text(encoding='utf-8'))
        self.assertTrue(rep['ok'], rep['errors'][:3])
        self.assertEqual(rep['mode'], 'full')
        demo = json.loads(DEMO_CASE.read_text(encoding='utf-8'))
        self.assertIn('fictional', demo['title'].lower())


class OutputBudgetAndScopeTests(SkillTestBase):
    def _bulk_case(self, n, contract=None, config=None):
        recs = []
        for i in range(n):
            recs.append(crossref_rec(doi=f'10.1000/bulk.{i}', title=f'Graph neural networks for molecular property prediction study {i}', year=2020 + i % 5, abstract=('Graph neural networks are benchmarked for molecular property prediction. ' * 40)))
        pubs = [pubmed_rec(pmid=str(2000 + i), doi=f'10.1000/bulk.{i}', title=f'Graph neural networks for molecular property prediction study {i}', year=str(2020 + i % 5), abstract=('Graph neural networks are benchmarked for molecular property prediction. ' * 40)) for i in range(n)]
        case = {'case_id': f'bulk-{n}', 'research_question': 'graph neural networks molecular property prediction', 'sources': {'crossref': {'items': recs}, 'pubmed': {'records': pubs}}}
        if contract:
            case['output_contract'] = {'required_fields': contract}
        if config:
            case['config'] = config
        return case

    def test_output_budget_compaction_and_verify(self):
        case = self._bulk_case(30, ['case_id', 'status', 'records', 'candidates', 'evidence', 'gaps', 'final_report'])
        res = fs_core.run_case(case, None, None, False)
        text = fs_core.dumps_out(res)
        self.assertLessEqual(len(text.encode('utf-8')), res['output_budget']['limit_bytes'])
        self.assertEqual(json.loads(text)['case_id'], 'bulk-30')
        self.assertEqual(len(res['records']), len(res['candidates']))
        self.assertEqual(res['summary']['total_merged'], len(res['records']) + res['output_budget']['omitted_records'])
        self.assertEqual(res['summary']['total_merged'], 30)
        for rec in res['records']:
            self.assertLessEqual(len(rec['fields']['abstract']), 620)
            self.assertNotIn('method', rec['provenance'].get('title', {}))
            self.assertIsInstance(rec['field_states'], dict)
        p = self.write_case(case, name='bulk.json', sub='budget')
        out = self.tmp / 'budgetout'
        r = run_cli(['run', str(p), '--out', str(out), '--no-scan'], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        self.assertLess(len(r.stdout.encode('utf-8')), 2048)
        self.assertLessEqual((out / 'result.json').stat().st_size, 120000)
        v = run_cli(['verify', str(p), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 0, v.stdout[-400:])
        self.assertTrue(json.loads(v.stdout)['ok'])

    def test_small_budget_truncates_records_honestly(self):
        case = self._bulk_case(24, config={'output_budget': 40000})
        res = fs_core.run_case(case, None, None, False)
        ob = res['output_budget']
        self.assertTrue(ob['truncated'])
        self.assertGreater(ob['omitted_records'], 0)
        self.assertIn('drop_tail_records', ob['steps'])
        self.assertLessEqual(len(fs_core.dumps_out(res).encode('utf-8')), ob['limit_bytes'])
        self.assertEqual(res['summary']['total_merged'], len(res['records']) + ob['omitted_records'])
        self.assertEqual([r['rank'] for r in res['records']], list(range(1, len(res['records']) + 1)))
        self.assertEqual([c['merged_id'] for c in res['candidates']], [r['merged_id'] for r in res['records']])
        self.assertTrue(any(u.get('type') == 'output_size_budget' for u in res['uncertainty']))
        p = self.write_case(case, name='small.json', sub='smallbudget')
        out = self.tmp / 'smallout'
        r = run_cli(['run', str(p), '--out', str(out), '--no-scan'], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        v = run_cli(['verify', str(p), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 0, v.stdout[-400:])
        self.assertTrue(json.loads(v.stdout)['ok'])

    def test_nested_reference_lists_not_counted_as_records(self):
        refs = [{'key': f'r{j}', 'article-title': f'Cited catalysts paper {j}', 'DOI': f'10.1000/ref.{j}', 'year': 2010 + j, 'journal-title': 'J Catal'} for j in range(25)]
        c = crossref_rec(doi='10.1000/main.1', title='Graph neural networks for catalysts')
        c['reference'] = refs
        c['reference-count'] = len(refs)
        res = fs_core.run_case({'case_id': 'refs-1', 'research_question': 'graph neural networks catalysts', 'sources': {'crossref': {'items': [c]}}}, None, None, False)
        self.assertEqual(res['summary']['total_raw_records'], 1)
        self.assertEqual(res['summary']['total_merged'], 1)
        self.assertEqual(len(res['records']), 1)
        self.assertLess(len(fs_core.dumps_out(res).encode('utf-8')), 12000)

    def test_compact_serializer_round_trip_and_stdout_cap(self):
        case = self._bulk_case(6)
        res = fs_core.run_case(case, None, None, False)
        text = fs_core.dumps_out(res)
        self.assertEqual(json.loads(text), json.loads(json.dumps(res, ensure_ascii=False)))
        self.assertLess(len(text.encode('utf-8')), len(json.dumps(res, ensure_ascii=False, indent=2).encode('utf-8')))
        p = self.write_case(case, name='compact.json', sub='compact')
        i = run_cli(['inspect', str(p)], self.tmp)
        self.assertEqual(i.returncode, 0, i.stderr[-300:])
        self.assertLess(len(i.stdout.encode('utf-8')), 2048)
        r = run_cli(['run', str(p), '--out', str(self.tmp / 'cout'), '--no-scan'], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertLess(len(r.stdout.encode('utf-8')), 2048)


class RealWorldShapeTests(SkillTestBase):
    def _wrapped_case(self):
        cr1 = crossref_rec(doi='10.1000/cr.1', title='Graph neural networks for catalysts', abstract='<jats:p>We study &amp; model GNNs&#160;for catalysis.</jats:p>')
        cr1['reference'] = [{'DOI': '10.1000/cr.2', 'article-title': 'Cited work'}]
        cr2 = crossref_rec(doi='10.1000/cr.2', title='Graph neural networks for water potentials')
        return {
            'case_id': 'wrapped-1',
            'research_question': 'graph neural networks catalysts',
            'queries': [{'database': 'crossref', 'query': 'graph neural networks catalysts', 'filters': {'year': '2022-2025'}, 'page': 1}],
            'iteration_log': [{'iteration': 2, 'database': 'crossref', 'query': 'graph neural networks catalysts', 'returned_count': 2}],
            'import_state': {'mode': 'incremental', 'scope': 'organizer_local'},
            'sources': {
                'crossref': {'request': 'https://api.crossref.org/works?query=graph+neural+networks+catalysts&rows=2&offset=0',
                             'response': {'message': {'total-results': 40, 'items': [cr1, cr2]}}},
                'publisher': {'request': 'https://publisher.example.org/api/search?q=graph+neural+networks&page=1',
                              'response': {'items': [{'title': 'Graph neural networks for catalyst discovery', 'doi': '10.1000/pub.1', 'year': 2024, 'journal': 'Catalysis Today', 'authors': ['Kim, S.'], 'abstract': 'Publisher abstract'}],
                                           'reference_graph': {'edges': [{'from': '10.1000/pub.1', 'to': '10.1000/cr.1'}]}}},
                'reference_chasing': {'request': 'https://api.example.org/citations?doi=10.1000/pub.1&direction=forward',
                                      'response': {'candidates': [{'doi': '10.1000/pub.2', 'title': 'Follow-up graph work', 'year': 2025, 'journal': 'Chem Sci'}]}},
                'scopus': {'request': 'https://api.elsevier.com/content/search/scopus?query=graph+neural+networks',
                           'response': {'status': 429, 'error': 'Rate limit exceeded'}},
            },
        }

    def test_wrapped_sources_reference_graph_and_import_scope(self):
        case = self._wrapped_case()
        res = fs_core.run_case(case, None, None, False)
        s = res['summary']
        self.assertEqual((s['total_raw_records'], s['total_parsed'], s['total_merged'], s['total_skipped']), (4, 4, 4, 0))
        self.assertEqual(s['sources_total'], 4)
        self.assertEqual((s['sources_ok'], s['sources_failed']), (3, 1))
        by = {x['name']: x for x in res['sources']}
        self.assertEqual(by['scopus']['status'], 'failed')
        self.assertIn('Rate limit', by['scopus']['error'])
        self.assertEqual(by['reference_chasing']['status'], 'ok')
        self.assertEqual(by['reference_chasing']['raw_count'], 1)
        self.assertEqual(by['crossref']['input_paths'], ['sources/crossref/response/message/items'])
        self.assertEqual(by['crossref']['meta']['reported_total'], 40)
        self.assertEqual(by['crossref']['meta']['import'], {'mode': 'incremental', 'scope': 'organizer_local'})
        self.assertIn('rows', by['crossref']['meta']['request'])
        self.assertIn('offset', by['crossref']['meta']['request'])
        self.assertEqual(by['crossref']['meta'].get('query'), 'graph neural networks catalysts')
        self.assertIn('doi', by['crossref']['fields_seen'])
        self.assertEqual(by['scopus']['fields_seen'], [])
        gtypes = [g['type'] for g in res['gaps']]
        self.assertIn('source_response_truncated', gtypes)
        self.assertIn('source_failed', gtypes)
        self.assertEqual(res['coverage']['import_scope'], 'organizer_local_incremental')
        self.assertIn('global_import', res['coverage'])
        utypes = [u['type'] for u in res['uncertainty']]
        for t in ('reference_graph_retained', 'partial_source_coverage', 'organizer_local_import_scope', 'markup_cleaned'):
            self.assertIn(t, utypes)
        rg = res['reference_graph']
        self.assertTrue(rg['detected'])
        self.assertEqual(rg['origin'], 'explicit_graph_sections')
        self.assertEqual(rg['edges_total'], 1)
        self.assertEqual(rg['resolved_edges'], 1)
        self.assertEqual(len(rg['resolved_merged_ids']), 2)
        linked = [r for r in res['records'] if 'reference_graph_linked' in r['flags']]
        self.assertEqual(len(linked), 2)
        for r in linked:
            self.assertIn('reference_graph_linked', r['flags'])
        q = res['queries']
        origins = {x['origin'] for x in q}
        self.assertIn('case_query_log', origins)
        self.assertIn('iteration_log', origins)
        it = [x for x in q if x['origin'] == 'iteration_log'][0]
        self.assertEqual(it['iteration'], 2)
        self.assertEqual(it['returned_count'], 2)
        cq = [x for x in q if x['origin'] == 'case_query_log'][0]
        self.assertEqual(cq['page'], 1)
        self.assertIn('2022-2025', str(cq['filters']))
        self.assertIn('trace_chain', res['method'])
        self.assertIn('references/field-mapping.md', res['method']['docs'])
        self.assertIn('references/databases.md', res['method']['docs'])
        rec_pub = [r for r in res['records'] if r['fields'].get('doi') == '10.1000/pub.1'][0]
        self.assertIn('reference_graph_linked', rec_pub['flags'])
        rec_cr1 = [r for r in res['records'] if r['fields'].get('doi') == '10.1000/cr.1'][0]
        self.assertNotIn('<', rec_cr1['fields']['abstract'])
        self.assertIn('&', rec_cr1['fields']['abstract'])
        self.assertIn('markup_stripped', rec_cr1['flags'])
        self.assertLessEqual(len(fs_core.dumps_out(res).encode('utf-8')), 120000)

    def test_pubmed_esummary_keyed_result_and_markup(self):
        item = {'uid': '33200001', 'title': 'Graph neural networks for catalysts screening',
                'authors': [{'name': 'van der Berg J'}, {'name': 'Chen L'}], 'source': 'Nat Catal', 'pubdate': '2023 May',
                'articleids': [{'idtype': 'pubmed', 'value': '33200001'}, {'idtype': 'doi', 'value': '10.1000/cr.1'}, {'idtype': 'pmc', 'value': 'PMC900001'}],
                'abstract': '<jats:p>Abstract &amp; text</jats:p>', 'pubtype': ['Journal Article']}
        case = {'case_id': 'pubmed-1', 'research_question': 'graph neural networks catalysts',
                'sources': {'pubmed': {'request': 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id=33200001',
                                       'response': {'result': {'33200001': item}}}}}
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual(res['summary']['total_raw_records'], 1)
        self.assertEqual(res['summary']['total_merged'], 1)
        rec = res['records'][0]
        f = rec['fields']
        self.assertEqual(f['pmid'], '33200001')
        self.assertEqual(f['doi'], '10.1000/cr.1')
        self.assertEqual(f['pmcid'], 'PMC900001')
        self.assertEqual(f['year'], 2023)
        self.assertEqual(f['journal'], 'Nat Catal')
        self.assertEqual(f['title'], 'Graph neural networks for catalysts screening')
        self.assertNotIn('<', f['abstract'])
        self.assertIn('Abstract & text', f['abstract'])
        self.assertIn('van der Berg J', f['authors'])
        self.assertIn('Chen L', f['authors'])
        self.assertIn('markup_stripped', rec['flags'])
        self.assertIn('markup_cleaned', [u['type'] for u in res['uncertainty']])
        by = res['sources'][0]
        self.assertEqual(by['name'], 'pubmed')
        self.assertEqual(by['input_paths'], ['sources/pubmed/response/result'])
        self.assertIn('eutils', by['meta']['request'])
        self.assertEqual(by['meta'].get('query'), None)
        self.assertIn('pmid', by['fields_seen'])

    def test_openalex_inverted_abstract_and_pmcid_exact_merge(self):
        ep = {'id': 'PMC900123', 'title': 'Graph networks for catalysts', 'authorString': 'Kim S, Park J', 'journalTitle': 'Catal Sci',
              'pubYear': '2023', 'abstractText': 'EuropePMC abstract'}
        pm = {'uid': '33200002', 'title': 'Graph networks for catalysts', 'authors': [{'name': 'Kim S'}], 'source': 'Catal Sci',
              'pubdate': '2023', 'articleids': [{'idtype': 'pubmed', 'value': '33200002'}, {'idtype': 'pmc', 'value': 'PMC900123'}],
              'abstract': 'PubMed abstract'}
        oa = {'id': 'https://openalex.org/W1', 'title': 'Graph neural networks for water potentials', 'publication_year': 2024,
              'authorships': [{'author': {'display_name': 'Li Chen'}}], 'primary_location': {'source': {'display_name': 'J Chem Phys'}},
              'abstract_inverted_index': {'Graph': [0], 'networks': [1], 'for': [2], 'potentials': [3, 7], 'water': [4], 'study': [5], 'GNNs': [6]},
              'type': 'article'}
        case = {'case_id': 'pmcid-1', 'research_question': 'graph neural networks catalysts',
                'sources': {'europepmc': {'resultList': {'result': [ep]}}, 'pubmed': {'result': {'33200002': pm}}, 'openalex': {'results': [oa]}}}
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual(res['summary']['total_raw_records'], 3)
        self.assertEqual(res['summary']['total_merged'], 2)
        self.assertEqual(res['summary']['duplicate_records_removed'], 1)
        merged = [r for r in res['records'] if r['merge']['n_sources'] == 2]
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertEqual(m['merge']['confidence'], 'exact')
        self.assertEqual(sorted(m['merge']['sources']), ['europepmc', 'pubmed'])
        self.assertEqual(m['fields']['pmcid'], 'PMC900123')
        self.assertEqual(m['fields']['pmid'], '33200002')
        vias = [l['via'] for l in m['merge']['links']]
        self.assertIn('pmcid_exact', vias)
        orec = [r for r in res['records'] if r['merge']['n_sources'] == 1][0]
        self.assertEqual(orec['fields']['abstract'], 'Graph networks for potentials water study GNNs potentials')
        self.assertEqual(orec['fields']['type'], 'article')
        self.assertEqual(orec['fields']['journal'], 'J Chem Phys')
        self.assertEqual(res['summary']['arbitration_pairs'], 0)

    def test_source_meta_request_page_and_import_from_block(self):
        r1 = crossref_rec(doi='10.1000/p.1', title='Graph neural networks for catalysts page two')
        r2 = crossref_rec(doi='10.1000/p.2', title='Graph neural networks for catalysts page three')
        case = {'case_id': 'inc-1', 'research_question': 'graph neural networks catalysts',
                'research_question_note': 'ignore',
                'sources': {'crossref': {'request': {'url': 'https://api.crossref.org/works', 'query': 'graph neural networks catalysts', 'page': 2, 'page_size': 2},
                                         'import_state': {'mode': 'incremental', 'scope': 'organizer_local'},
                                         'response': {'message': {'total-results': 50, 'items': [r1, r2]}}}}}
        res = fs_core.run_case(case, None, None, False)
        by = res['sources'][0]
        self.assertEqual(by['meta']['reported_total'], 50)
        self.assertEqual(by['meta']['import'], {'mode': 'incremental', 'scope': 'organizer_local'})
        self.assertIn('page', by['meta']['request'])
        self.assertEqual(by['meta'].get('query'), 'graph neural networks catalysts')
        self.assertEqual(res['coverage']['import_scope'], 'organizer_local_incremental')
        g = [x for x in res['gaps'] if x['type'] == 'source_response_truncated']
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]['reported_total'], 50)
        self.assertEqual(g[0]['provided'], 2)
        utypes = [u['type'] for u in res['uncertainty']]
        self.assertIn('partial_source_coverage', utypes)
        self.assertIn('organizer_local_import_scope', utypes)
        self.assertLessEqual(len(fs_core.dumps_out(res).encode('utf-8')), 120000)

    def test_sources_fields_seen_and_doi_exact_link_traceability(self):
        cr = crossref_rec(doi='10.1000/tr.1', title='Graph neural networks for catalysts traceability')
        pub = pubmed_rec(pmid='33200003', doi='10.1000/tr.1', title='Graph neural networks for catalysts traceability')
        case = {'case_id': 'trace-1', 'research_question': 'graph neural networks catalysts',
                'sources': {'crossref': {'items': [cr]}, 'pubmed': {'records': [pub]}}}
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual(res['summary']['total_merged'], 1)
        rec = res['records'][0]
        self.assertEqual(rec['merge']['confidence'], 'exact')
        links = rec['merge']['links']
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]['via'], 'doi_exact')
        self.assertEqual(links[0]['score'], 1.0)
        self.assertIn(links[0]['from'], rec['merge']['member_raw_ids'])
        self.assertIn(links[0]['to'], rec['merge']['member_raw_ids'])
        by = {x['name']: x for x in res['sources']}
        self.assertEqual(sorted(by['crossref']['fields_seen']), sorted(['title', 'authors', 'year', 'journal', 'doi', 'abstract', 'type']))
        self.assertIn('pmid', by['pubmed']['fields_seen'])
        self.assertEqual(by['crossref']['fields_missing_core'], [])
        self.assertNotIn('pmid', by['crossref']['fields_seen'])
        self.assertEqual(by['crossref']['merged_contribution'], 1)
        self.assertEqual(by['pubmed']['merged_contribution'], 1)
        cov = res['coverage']
        self.assertEqual(cov['field_fill']['title']['present'], 1)
        self.assertEqual(cov['field_fill']['title']['total'], 1)
        self.assertIn('unknown', cov['field_fill']['abstract'])
        self.assertIn('invalid', cov['field_fill']['abstract'])
        self.assertEqual(cov['single_source_by_source'], {})
        self.assertEqual(res['evidence']['dedupe_links_total'], 1)
        mt = res['method']
        self.assertEqual(mt['dedupe_policy']['review_band'][0], 0.62)
        self.assertEqual(mt['dedupe_policy']['auto_merge'], 0.86)
        self.assertIn('doi', mt['identity_fields'])
        self.assertIn('source_priority', mt)
        self.assertEqual(res['evidence']['arbitration_queue_total'], 0)


def _state_case_obj():
    return {
        'case_id': 'state-1',
        'research_question': 'critical care readmission prediction',
        'workflows': {
            'query_workflow': {'queries': [{'database': 'crossref', 'query': 'critical care readmission prediction', 'returned_count': 1}]},
            'iteration_workflow': {'iterations': [{'iteration': 1, 'database': 'crossref', 'query': 'critical care readmission', 'returned_count': 1}, {'iteration': 2, 'database': 'pubmed', 'query': 'readmission prediction models', 'returned_count': 1}]},
            'reference_workflow': {'screening': 'title then abstract', 'reviewers': 2},
            'quality_workflow': {'checks': ['prisma', 'dedupe']},
        },
        'sources': {
            'crossref': {'items': [crossref_rec(doi='10.1000/st.1', title='Critical care readmission prediction models', authors=[{'given': 'Ana', 'family': 'Silva'}], journal='Critical Care')]},
            'pubmed': {'records': [pubmed_rec(pmid='33990002', doi='10.1000/st.2', title='Critical care readmission risk scores', authors='Kim H', journal='Crit Care Res')]},
        },
    }


def _write_state_bundle(d):
    d.mkdir(parents=True, exist_ok=True)
    p = d / 'case.json'
    p.write_text(json.dumps(_state_case_obj(), ensure_ascii=False), encoding='utf-8')
    (d / 'reference_graph.json').write_text(json.dumps({'edges': [{'from': '10.1000/st.1', 'to': '10.1000/st.2'}]}), encoding='utf-8')
    (d / 'import_state.json').write_text(json.dumps({'mode': 'incremental', 'scope': 'organizer_local', 'batch': 2}), encoding='utf-8')
    return p


class StateFilesAndQualityTests(SkillTestBase):
    def test_attached_state_files_consumed(self):
        cp = _write_state_bundle(self.tmp / 'state1')
        res = fs_core.run_case(json.loads(cp.read_text(encoding='utf-8')), str(cp), None, True)
        s = res['summary']
        self.assertEqual((s['total_raw_records'], s['total_parsed'], s['total_merged']), (2, 2, 2))
        self.assertEqual([x['name'] for x in res['sources']], ['crossref', 'pubmed'])
        att = {a['file']: a for a in res['input_scan']['attached_files']}
        for fn in ('reference_graph.json', 'import_state.json'):
            self.assertTrue(att[fn].get('state_file'))
            self.assertEqual(att[fn].get('role'), 'state_or_index_file')
            self.assertEqual(att[fn].get('records_detected'), 0)
        rg = res['reference_graph']
        self.assertTrue(rg['detected'])
        self.assertEqual(rg['origin'], 'explicit_graph_sections')
        self.assertEqual(rg['attached_graph_files'], ['reference_graph.json'])
        self.assertEqual(rg['resolved_edges'], 1)
        self.assertEqual(len(rg['resolved_merged_ids']), 2)
        for rec in res['records']:
            self.assertIn('reference_graph_linked', rec['flags'])
        utypes = [u['type'] for u in res['uncertainty']]
        self.assertIn('organizer_local_import_scope', utypes)
        self.assertIn('reference_graph_retained', utypes)
        self.assertEqual(res['coverage']['import_scope'], 'organizer_local_incremental')
        self.assertIsInstance(res['coverage']['global_import'], dict)
        imp = res['import_state']
        self.assertEqual(imp['scope'], 'organizer_local_incremental')
        self.assertTrue(imp['organizer_local'])
        self.assertEqual(imp['attached_state_files'], ['import_state.json'])
        wf = res['workflows']
        self.assertTrue(wf['detected'])
        self.assertFalse(wf['executed'])
        self.assertEqual(wf['iteration_rounds'], 2)
        names = [i['name'] for i in wf['items']]
        for n in ('workflows.query_workflow', 'workflows.iteration_workflow', 'workflows.reference_workflow', 'workflows.quality_workflow'):
            self.assertIn(n, names)
        self.assertEqual(sorted(wf['attached_state_files']), ['import_state.json', 'reference_graph.json'])
        its = res['iterations']
        self.assertEqual([i['iteration'] for i in its], [1, 2])
        self.assertEqual([i['origin'] for i in its], ['case_iteration_log', 'case_iteration_log'])
        self.assertEqual([i['databases'] for i in its], [['crossref'], ['pubmed']])
        self.assertEqual([i['returned_total'] for i in its], [1, 1])
        q = res['queries']
        origins = {x['origin'] for x in q}
        self.assertIn('workflow_log', origins)
        self.assertIn('iteration_log', origins)
        self.assertNotIn('derived_template_not_executed', origins)
        it = [x for x in q if x['origin'] == 'iteration_log'][0]
        self.assertEqual(it['iteration'], 1)
        self.assertEqual(it['returned_count'], 1)
        self.assertEqual(res['method']['state_files_consumed'], ['import_state.json', 'reference_graph.json'])
        qc = res['quality_checks']
        self.assertTrue(qc['all_passed'], [c['id'] for c in qc['checks'] if not c['ok']])
        self.assertEqual(qc['total'], len(qc['checks']))
        self.assertEqual(qc['failed'], 0)
        rp = self.tmp / 'state_result.json'
        rp.write_text(fs_core.dumps_out(res), encoding='utf-8')
        rep = fs_core.verify(str(cp), str(rp), skip_recompute=False)
        self.assertTrue(rep['ok'], rep['errors'][:3])
        self.assertEqual(rep['mode'], 'full')
        self.assertGreaterEqual(rep['checks'], 38)

    def test_wrapped_metadata_and_identifier_conflict(self):
        cr = crossref_rec(doi='10.1000/w.1', title='Critical care readmission prediction models', authors=[{'given': 'Ana', 'family': 'Silva'}], journal='Critical Care')
        cr['pmid'] = '33990001'
        wrapped = {'metadata': pubmed_rec(pmid='33990001', doi='10.1000/w.2', title='Critical care readmission prediction models', authors='Silva A', journal='Critical Care')}
        case = {'case_id': 'wrapped-2', 'research_question': 'critical care readmission prediction models', 'sources': {'crossref': {'items': [cr]}, 'pubmed': {'records': [wrapped]}}}
        res = fs_core.run_case(case, None, None, False)
        s = res['summary']
        self.assertEqual((s['total_raw_records'], s['total_parsed'], s['total_merged'], s['duplicate_records_removed']), (2, 2, 1, 1))
        rec = res['records'][0]
        self.assertEqual(rec['fields']['doi'], '10.1000/w.1')
        self.assertEqual(rec['fields']['pmid'], '33990001')
        self.assertEqual(rec['merge']['confidence'], 'exact')
        self.assertEqual(sorted(rec['merge']['sources']), ['crossref', 'pubmed'])
        link = [l for l in rec['merge']['links'] if l.get('via') == 'pmid_exact'][0]
        self.assertEqual(link['reasons'], ['pmid_exact', 'doi_conflict'])
        conf = [c for c in rec['conflicts'] if c['field'] == 'doi'][0]
        self.assertEqual(conf['chosen_source'], 'crossref')
        self.assertEqual(sorted(v['value'] for v in conf['values']), ['10.1000/w.1', '10.1000/w.2'])
        self.assertEqual(rec['provenance']['doi']['source'], 'crossref')

    def test_contract_aliases_remap_after_enrichment(self):
        case = _state_case_obj()
        case['case_id'] = 'alias-1'
        case['output_contract'] = {'required_fields': ['case_id', 'status', 'ranked_literature', 'references', 'quality_appraisals', 'workflows', 'iterations', 'import_state', 'evidence_records', 'tracking', 'final_report']}
        cp = _write_state_bundle(self.tmp / 'alias1')
        cp.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
        res = fs_core.run_case(case, str(cp), None, True)
        self.assertEqual(res['ranked_literature'], res['candidates'])
        self.assertEqual(res['references'], res['reference_graph'])
        self.assertEqual(res['quality_appraisals']['source'], 'computed_by_skill')
        self.assertEqual(res['quality_appraisals']['scope'], 'per_record_metadata_appraisal')
        self.assertEqual(res['quality_appraisals']['total_records'], 2)
        self.assertEqual(res['quality_appraisals']['appraised_records'], 2)
        self.assertEqual(len(res['quality_appraisals']['records']), 2)
        self.assertTrue(res['quality_checks']['all_passed'])
        self.assertEqual(res['evidence_records'], res['evidence'])
        self.assertEqual(res['tracking']['workflows'], res['workflows'])
        self.assertEqual(res['tracking']['iterations'], res['iterations'])
        self.assertEqual(res['tracking']['import_scope'], 'organizer_local_incremental')
        self.assertFalse(res['tracking']['workflow_executed'])
        self.assertEqual(res['final_report']['status'], 'not_directly_mapped')
        cc = res['contract_check']
        self.assertIn('final_report', cc['unmapped_fields'])
        self.assertEqual([m['contract_field'] for m in cc['mapped_fields']], ['ranked_literature', 'references', 'evidence_records', 'tracking'])
        self.assertTrue({'quality_appraisals', 'workflows', 'iterations', 'import_state'}.issubset(set(cc['already_present'])))
        for f in case['output_contract']['required_fields']:
            self.assertIn(f, res)
        rp = self.tmp / 'alias_result.json'
        rp.write_text(fs_core.dumps_out(res), encoding='utf-8')
        rep = fs_core.verify(str(cp), str(rp), skip_recompute=False)
        self.assertTrue(rep['ok'], rep['errors'][:3])

class VerifyAndFailureShapeTests(SkillTestBase):
    def test_quality_checks_and_verify_extension_on_demo(self):
        case = json.loads(DEMO_CASE.read_text(encoding='utf-8'))
        res = fs_core.run_case(case, DEMO_CASE, None, True)
        qc = res['quality_checks']
        self.assertTrue(qc['all_passed'], [c['id'] for c in qc['checks'] if not c['ok']])
        self.assertEqual(qc['total'], len(qc['checks']))
        self.assertGreaterEqual(qc['total'], 18)
        self.assertEqual(qc['failed'], 0)
        rp = self.tmp / 'demo_result.json'
        rp.write_text(fs_core.dumps_out(res), encoding='utf-8')
        rep = fs_core.verify(str(DEMO_CASE), str(rp), skip_recompute=False)
        self.assertTrue(rep['ok'], rep['errors'][:3])
        self.assertEqual(rep['mode'], 'full')
        self.assertGreaterEqual(rep['checks'], 38)
        rep2 = fs_core.verify(str(DEMO_CASE), str(rp), skip_recompute=True)
        self.assertTrue(rep2['ok'], rep2['errors'][:3])
        self.assertEqual(rep2['mode'], 'internal')
        tampered = json.loads(rp.read_text(encoding='utf-8'))
        tampered['quality_checks']['all_passed'] = False
        rp2 = self.tmp / 'demo_tampered.json'
        rp2.write_text(fs_core.dumps_out(tampered), encoding='utf-8')
        rep3 = fs_core.verify(str(DEMO_CASE), str(rp2), skip_recompute=True)
        self.assertFalse(rep3['ok'])
        self.assertTrue(any('quality_checks' in e for e in rep3['errors']))

    def test_failed_result_has_honest_state_sections(self):
        p = self.write_text('badstate/case.json', '{not valid json')
        out = self.tmp / 'badstateout'
        r = run_cli(['run', str(p), '--out', str(out)], self.tmp)
        self.assertEqual(r.returncode, 2)
        res = json.loads((out / 'result.json').read_text(encoding='utf-8'))
        self.assertEqual(res['status'], 'failed')
        self.assertFalse(res['workflows']['detected'])
        self.assertFalse(res['workflows']['executed'])
        self.assertEqual(res['iterations'], [])
        self.assertEqual(res['import_state']['scope'], 'not_available')
        qc = res['quality_checks']
        self.assertFalse(qc['all_passed'])
        self.assertEqual(qc['failed'], 1)
        self.assertEqual(qc['checks'][0]['id'], 'input_readable')
        v = run_cli(['verify', str(p), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 1)
        self.assertFalse(json.loads(v.stdout)['ok'])

    def test_state_case_determinism_and_cli(self):
        cp = _write_state_bundle(self.tmp / 'det')
        case = json.loads(cp.read_text(encoding='utf-8'))
        r1 = fs_core.run_case(case, str(cp), None, True)
        r2 = fs_core.run_case(json.loads(json.dumps(case)), str(cp), None, True)
        self.assertEqual(json.dumps(r1, sort_keys=True, ensure_ascii=False), json.dumps(r2, sort_keys=True, ensure_ascii=False))
        out = self.tmp / 'stateout'
        r = run_cli(['run', str(cp), '--out', str(out)], self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        self.assertLessEqual((out / 'result.json').stat().st_size, 120000)
        v = run_cli(['verify', str(cp), str(out / 'result.json')], self.tmp)
        self.assertEqual(v.returncode, 0, v.stdout[-600:])
        rep = json.loads(v.stdout)
        self.assertTrue(rep['ok'], rep['errors'][:3])
        self.assertEqual(rep['mode'], 'full')
        i = run_cli(['inspect', str(cp)], self.tmp)
        self.assertEqual(i.returncode, 0, i.stderr[-300:])
        info = json.loads(i.stdout)
        self.assertIn('workflows', info['top_level_sections'])

class V13RobustnessTests(SkillTestBase):
    def test_in_case_nested_state_sections_isolated_and_echoed(self):
        case = {
            'case_id': 'iso-1',
            'research_question': 'catalysts graph neural networks',
            'state_bundle': {
                'quality_review': {'score': 9, 'notes': ['manual review']},
                'reference_graph': {'edges': [{'from': '10.1000/iso.a', 'to': '10.1000/iso.b'}]},
                'workflow_state': {'step': 'done'},
                'import_state': {'scope': 'organizer_local', 'batch': 2},
                'iteration_log': [{'iteration': 1, 'database': 'crossref', 'query': 'catalysts graph neural networks', 'returned_count': 1}],
                'query_log': [{'database': 'crossref', 'query': 'catalysts graph neural networks', 'returned_count': 1}],
            },
            'workflows': {'search_workflow': {'query_workflow': {'queries': [{'database': 'crossref', 'query': 'catalysts graph neural networks'}]}}},
            'sources': {'crossref': {'items': [
                crossref_rec(doi='10.1000/iso.a', title='Catalysts graph neural networks'),
                crossref_rec(doi='10.1000/iso.b', title='Catalysts graph neural networks two'),
            ]}},
        }
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual((res['summary']['total_raw_records'], res['summary']['total_merged'], len(res['records'])), (2, 2, 2))
        wf = res['workflows']
        self.assertTrue(wf['detected'])
        self.assertFalse(wf['executed'])
        names = [it['name'] for it in wf['items'] if isinstance(it, dict)]
        self.assertTrue(any(n.endswith('quality_review') for n in names))
        self.assertTrue(any('search_workflow' in n for n in names))
        self.assertEqual(res['iterations'][0]['iteration'], 1)
        self.assertEqual(res['iterations'][0]['origin'], 'case_iteration_log')
        origins = [q.get('origin') for q in res['queries']]
        self.assertIn('case_query_log', origins)
        self.assertIn('workflow_log', origins)
        imp = res['import_state']
        self.assertEqual(imp['scope'], 'organizer_local_incremental')
        self.assertTrue(imp['organizer_local'])
        self.assertIn('state_bundle.import_state', [x['section'] for x in imp['by_section']])
        self.assertEqual(res['coverage']['import_scope'], 'organizer_local_incremental')
        ut = [u.get('type') for u in res['uncertainty']]
        self.assertIn('organizer_local_import_scope', ut)
        self.assertIn('reference_graph_retained', ut)
        self.assertIn('quality_review', res['input_scan']['state_section_keys'])
        self.assertEqual(res['reference_graph']['edges_total'], 1)
        self.assertIn('quality_appraisals_consistency', [c['id'] for c in res['quality_checks']['checks']])
        self.assertTrue(res['quality_checks']['all_passed'])
        r2 = fs_core.run_case(json.loads(json.dumps(case)), None, None, False)
        self.assertEqual(fs_core.dumps_out(res), fs_core.dumps_out(r2))

    def test_document_map_ids_and_reference_graph_shapes(self):
        case = {
            'case_id': 'map-1',
            'research_question': 'catalysts gnn',
            'sources': {'crossref': {'items': {
                'doc-a': {'DOI': '10.1000/map.a', 'title': 'Catalysts GNN map A', 'type': 'journal-article', 'author': [{'family': 'A', 'given': 'B'}], 'issued': {'date-parts': [[2024]]}},
                'doc-b': {'DOI': '10.1000/map.b', 'title': 'Catalysts GNN map B', 'type': 'journal-article', 'author': [{'family': 'C', 'given': 'D'}], 'issued': {'date-parts': [[2024]]}},
            }}},
        }
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual((res['summary']['total_raw_records'], res['summary']['total_merged']), (2, 2))
        self.assertEqual(sorted(r['fields']['title'] for r in res['records']), ['Catalysts GNN map A', 'Catalysts GNN map B'])
        rgcase = {
            'case_id': 'rg-1',
            'research_question': 'catalysts gnn',
            'retained_reference_graph': {
                'nodes': [
                    {'id': '10.1000/rg.a', 'references': ['10.1000/rg.b', '10.1000/rg.c']},
                    {'id': '10.1000/rg.b', 'cited_by': ['10.1000/rg.a']},
                ],
                'edges': [{'source': '10.1000/rg.a', 'target': '10.1000/rg.c'}],
            },
            'sources': {'crossref': {'items': [
                crossref_rec(doi='10.1000/rg.a', title='Catalysts gnn A'),
                crossref_rec(doi='10.1000/rg.b', title='Catalysts gnn B'),
                crossref_rec(doi='10.1000/rg.c', title='Catalysts gnn C'),
            ]}},
        }
        r2 = fs_core.run_case(rgcase, None, None, False)
        rg = r2['reference_graph']
        self.assertTrue(rg['detected'])
        self.assertEqual(rg['origin'], 'explicit_graph_sections')
        self.assertEqual(rg['edges_total'], 4)
        self.assertEqual(rg['resolved_edges'], 4)
        self.assertEqual(len(rg['links']), 3)
        self.assertEqual(len(rg['resolved_merged_ids']), 3)
        self.assertTrue(all(str(l['from']).startswith('M') and str(l['to']).startswith('M') for l in rg['links']))
        self.assertTrue(any('reference_graph_linked' in r['flags'] for r in r2['records']))

    def test_publisher_aliases_id_extraction_and_source_failure_flag(self):
        raw = {
            'prism:doi': 'https://doi.org/10.1000/xyz.9',
            'prism:pmid': 'PMID: 12345678',
            'dc:title': 'Publisher Alias Paper',
            'prism:coverDate': '2024-05-01',
            'prism:publicationName': 'J Test',
            'dc:creator': 'Doe, J',
            'prism:volume': '12',
            'prism:issue': '3',
            'prism:pageRange': '1-9',
        }
        case = {
            'case_id': 'pub-1',
            'research_question': 'publisher alias paper',
            'sources': {'elsevier': {'items': [raw]}, 'pubmed': {'ok': False, 'error': 'timeout', 'items': []}},
        }
        res = fs_core.run_case(case, None, None, False)
        self.assertEqual(res['summary']['total_merged'], 1)
        f = res['records'][0]['fields']
        self.assertEqual(f['doi'], '10.1000/xyz.9')
        self.assertEqual(f['pmid'], '12345678')
        self.assertEqual(f['title'], 'Publisher Alias Paper')
        self.assertEqual(f['year'], 2024)
        self.assertEqual(f['journal'], 'J Test')
        self.assertEqual(f['authors'], ['J Doe'])
        self.assertEqual(f['volume'], '12')
        self.assertEqual(f['issue'], '3')
        self.assertEqual(f['pages'], '1-9')
        by = {s['name']: s for s in res['sources']}
        self.assertEqual(by['pubmed']['status'], 'failed')
        self.assertEqual(by['pubmed']['error'], 'timeout')
        self.assertEqual(res['summary']['sources_failed'], 1)
        self.assertTrue(res['quality_checks']['all_passed'])

    def test_contract_wrapper_forms_metadata_and_tracking(self):
        case = {
            'case_id': 'ct-2',
            'research_question': 'catalysts graph neural networks',
            'task': {'output_contract': {'result.json': {'required_fields': ['ranked_literature', 'references', 'quality_appraisals', 'tracking', 'final_report']}, 'note': 'ignored metadata'}},
            'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/ct.a', title='Catalysts graph neural networks')]}},
        }
        res = fs_core.run_case(case, None, None, False)
        cc = res['contract_check']
        self.assertEqual(cc['required_fields'], ['ranked_literature', 'references', 'quality_appraisals', 'tracking', 'final_report'])
        self.assertEqual([m['contract_field'] for m in cc['mapped_fields']], ['ranked_literature', 'references', 'tracking'])
        self.assertEqual(cc['unmapped_fields'], ['final_report'])
        self.assertIn('quality_appraisals', cc['already_present'])
        self.assertNotIn('note', res)
        self.assertEqual(res['ranked_literature'], res['candidates'])
        self.assertEqual(res['references'], res['reference_graph'])
        self.assertEqual(res['quality_appraisals']['source'], 'computed_by_skill')
        tr = res['tracking']
        self.assertEqual(tr['workflows'], res['workflows'])
        self.assertEqual(tr['iterations'], res['iterations'])
        self.assertEqual(tr['reference_graph'], res['reference_graph'])
        self.assertFalse(tr['workflow_executed'])
        self.assertEqual(tr['import_scope'], 'provided_exports_only')
        self.assertEqual(res['final_report']['status'], 'not_directly_mapped')

    def test_companion_contract_and_quality_appraisal_verify_tamper(self):
        d = self.tmp / 'comp1'
        d.mkdir(parents=True, exist_ok=True)
        case = {'case_id': 'comp-1', 'research_question': 'catalysts graph neural networks', 'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/comp.a', title='Catalysts graph neural networks')]}}}
        cp = d / 'case.json'
        cp.write_text(json.dumps(case), encoding='utf-8')
        (d / 'output_contract.json').write_text(json.dumps({'required_fields': ['ranked_literature', 'quality_appraisals', 'tracking', 'final_report'], 'schema_version': '1'}), encoding='utf-8')
        res = fs_core.run_case(case, str(cp), None, True)
        self.assertEqual(res['summary']['total_raw_records'], 1)
        cc = res['contract_check']
        self.assertIn('output_contract.json', cc['companion_contract_files'])
        self.assertIn('ranked_literature', cc['required_fields'])
        self.assertEqual(cc['unmapped_fields'], ['final_report'])
        qa = res['quality_appraisals']
        self.assertEqual(qa['source'], 'computed_by_skill')
        self.assertEqual(qa['total_records'], 1)
        self.assertEqual(qa['appraised_records'], 1)
        rec = qa['records'][0]
        for k in ('merged_id', 'rank', 'score', 'label', 'missing'):
            self.assertIn(k, rec)
        self.assertTrue(0 <= rec['score'] <= 1)
        self.assertIn(rec['label'], ('high', 'medium', 'low'))
        self.assertEqual(sum(qa['label_counts'].values()), 1)
        rp = d / 'result.json'
        rp.write_text(fs_core.dumps_out(res), encoding='utf-8')
        rep = fs_core.verify(str(cp), str(rp), False)
        self.assertTrue(rep['ok'], rep['errors'][:3])
        tam = json.loads(rp.read_text(encoding='utf-8'))
        tam['quality_appraisals']['records'][0]['score'] = 2
        tp = d / 'tampered.json'
        tp.write_text(fs_core.dumps_out(tam), encoding='utf-8')
        rep2 = fs_core.verify(str(cp), str(tp), skip_recompute=True)
        self.assertFalse(rep2['ok'])
        self.assertTrue(any('quality_appraisals' in e for e in rep2['errors']))
        tam2 = json.loads(rp.read_text(encoding='utf-8'))
        tam2['quality_appraisals']['label_counts'] = {'high': 0, 'medium': 0, 'low': 0}
        tp2 = d / 'tampered2.json'
        tp2.write_text(fs_core.dumps_out(tam2), encoding='utf-8')
        rep3 = fs_core.verify(str(cp), str(tp2), skip_recompute=True)
        self.assertFalse(rep3['ok'])
        self.assertTrue(any('quality_appraisals' in e for e in rep3['errors']))

    def test_quality_workflow_echo_and_input_quality_keys(self):
        case = {
            'case_id': 'qw-1',
            'research_question': 'catalysts graph neural networks',
            'quality_workflow': {'checks': ['prisma', 'dedupe']},
            'sources': {'crossref': {'items': [crossref_rec(doi='10.1000/qw.a', title='Catalysts graph neural networks')]}},
        }
        res = fs_core.run_case(case, None, None, False)
        wf = res['workflows']
        self.assertTrue(wf['detected'])
        self.assertFalse(wf['executed'])
        self.assertEqual([it['name'] for it in wf['items']], ['quality_workflow'])
        self.assertEqual(res['quality_appraisals']['input_quality_keys'], ['quality_workflow'])
        self.assertTrue(res['quality_checks']['all_passed'])
        self.assertEqual(res['quality_checks']['total'], 19)

    def test_quality_appraisal_capped_at_sixty_records(self):
        items = [{'DOI': '10.1000/cap.%d' % i, 'title': 'Catalysts graph neural networks study %d' % i} for i in range(65)]
        case = {'case_id': 'cap-1', 'research_question': 'catalysts graph neural networks', 'sources': {'crossref': {'items': items}}}
        res = fs_core.run_case(case, None, None, False)
        qa = res['quality_appraisals']
        self.assertEqual(qa['total_records'], 65)
        self.assertEqual(qa['appraised_records'], 60)
        self.assertEqual(len(qa['records']), 60)
        self.assertEqual(sum(qa['label_counts'].values()), 60)
        self.assertFalse(qa.get('records_compacted'))
        self.assertTrue(res['quality_checks']['all_passed'])
        d = self.tmp / 'cap1'
        d.mkdir(parents=True, exist_ok=True)
        cp = d / 'case.json'
        cp.write_text(json.dumps(case), encoding='utf-8')
        compact = json.loads(fs_core.dumps_out(res))
        compact['quality_appraisals']['records'] = []
        compact['quality_appraisals']['records_compacted'] = True
        rp = d / 'compacted.json'
        rp.write_text(fs_core.dumps_out(compact), encoding='utf-8')
        rep = fs_core.verify(str(cp), str(rp), skip_recompute=True)
        self.assertTrue(rep['ok'], rep['errors'][:3])


if __name__ == '__main__':
    unittest.main()
