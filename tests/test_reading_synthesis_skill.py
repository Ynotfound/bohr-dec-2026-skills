"""Regression tests for the reading-synthesis skill (stdlib only, offline, deterministic).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_reading_synthesis_skill.py -v
All temporary files go to a private temp directory; the skill directory is never written to.
"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _find_skill():
    repo_layout = HERE.parent / 'skills' / 'reading-synthesis'
    draft_layout = HERE.parent
    for cand in (repo_layout, draft_layout):
        if (cand / 'scripts' / 'synth.py').is_file() and (cand / 'assets' / 'demo' / 'workorder.json').is_file():
            return cand
    raise RuntimeError('reading-synthesis skill directory not found')


SKILL = _find_skill()
SYNTH = SKILL / 'scripts' / 'synth.py'
DEMO = SKILL / 'assets' / 'demo'
DEMO_WO = DEMO / 'workorder.json'
DEMO_CORPUS = DEMO / 'corpus'
GOLD = json.loads((DEMO / 'gold.json').read_text('utf8'))
STRESS = SKILL / 'assets' / 'stress'
STRESS_WO = STRESS / 'workorder.json'
STRESS_CORPUS = STRESS / 'corpus'
STRESS_GOLD = json.loads((STRESS / 'gold.json').read_text('utf8'))


def run_cli(*args):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(SYNTH)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf8')


def read_json(path):
    return json.loads(Path(path).read_text('utf8'))


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')


def cell_of(res, doc_id, column):
    row = next(r for r in res['comparison_matrix']['rows'] if r['source_document_id'] == doc_id)
    return row['cells'][column]


class ReadingSynthesisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='rs-test-'))
        cls.demo_dir = cls.tmp / 'demo'
        r = run_cli('demo', cls.demo_dir)
        if r.returncode != 0:
            raise RuntimeError('demo failed: ' + r.stdout[-800:] + r.stderr[-800:])
        cls.res = read_json(cls.demo_dir / 'result.json')
        cls.docs = {}
        for p in sorted(DEMO_CORPUS.glob('*.json')):
            d = read_json(p)
            cls.docs[d['source_document_id']] = d
        cls.pairs = {frozenset(p['docs']): p for p in cls.res['comparability']['pairs']}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ------------------------------------------------------------------ demo core
    def test_01_demo_matches_gold(self):
        res = self.res
        self.assertEqual(res['case_id'], GOLD['case_id'])
        self.assertEqual(res['status'], GOLD['status'])
        self.assertEqual([r['source_document_id'] for r in res['comparison_matrix']['rows']], GOLD['documents'])
        for k, v in GOLD['matrix'].items():
            self.assertEqual(res['comparison_matrix']['summary'][k], v, k)
        self.assertEqual(res['comparability']['summary']['pair_status_counts'], GOLD['pair_status_counts'])
        groups = res['comparability']['groups']
        self.assertEqual(len(groups), 1)
        exp_g = GOLD['poolable_groups'][0]
        self.assertEqual(groups[0]['group_id'], exp_g['group_id'])
        self.assertEqual(groups[0]['members'], exp_g['members'])
        self.assertEqual(len(groups[0]['pooled']), len(exp_g['pooled']))
        for got, exp in zip(groups[0]['pooled'], exp_g['pooled']):
            for k in ('pooled_id', 'metric_family', 'unit', 'n', 'mean', 'min', 'max'):
                self.assertEqual(got[k], exp[k], (exp['pooled_id'], k))
            self.assertTrue(got['is_inference'])
        excluded = res['comparability']['excluded']
        self.assertEqual(len(excluded), 1)
        for k in ('canonical', 'duplicate', 'study_key', 'relation', 'discrepancy'):
            self.assertEqual(excluded[0][k], GOLD['duplicate'][k], k)
        self.assertEqual(excluded[0]['value_check']['canonical_value'], GOLD['duplicate']['canonical_value'])
        self.assertEqual(excluded[0]['value_check']['duplicate_value'], GOLD['duplicate']['duplicate_value'])
        self.assertTrue(excluded[0]['value_check']['value_differs'])
        self.assertFalse(excluded[0]['value_check']['direction_differs'])
        self.assertEqual([n['source_document_id'] for n in res['comparability']['not_pooled']], GOLD['not_pooled'])
        self.assertEqual([[u['source_document_id'], u['field']] for u in res['unreported']], GOLD['unreported_cells'])
        counts = GOLD['counts']
        self.assertEqual(len(res['evidence']), counts['evidence'])
        self.assertEqual(len(res['synthesis']['claims_from_papers']), counts['claims_from_papers'])
        self.assertEqual(len(res['synthesis']['cross_document_inferences']), counts['cross_document_inferences'])
        self.assertEqual(len(res['conflicts']), counts['conflicts'])
        self.assertEqual(len(res['uncertainty']), counts['uncertainty'])
        self.assertEqual(len(res['human_review']), counts['human_review'])
        self.assertEqual(len(res['change_records']), counts['change_records'])

    def test_02_demo_verify_and_artifacts(self):
        out = self.demo_dir
        for name in ('result.json', 'comparison_matrix.md', 'evidence_cards.md', 'verification.json'):
            self.assertTrue((out / name).is_file(), name)
        md = (out / 'comparison_matrix.md').read_text('utf8')
        for doc_id in GOLD['documents']:
            self.assertIn(doc_id, md)
        self.assertIn('unreported', md.lower())
        cards = (out / 'evidence_cards.md').read_text('utf8')
        self.assertIn('E001', cards)
        self.assertIn('demo-2021-zno-mb', cards)
        ver = read_json(out / 'verification.json')
        self.assertTrue(ver['ok'])
        self.assertEqual(ver['n_checks'], GOLD['verification']['n_checks'])
        self.assertEqual(ver['n_failed'], 0)
        self.assertEqual(ver['failed'], [])
        rep_out = self.tmp / 'demo_verify_cli.json'
        r = run_cli('verify', DEMO_WO, out / 'result.json', '--out', rep_out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rep = read_json(rep_out)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['n_checks'], GOLD['verification']['n_checks'])
        self.assertEqual(len(rep['checks']), GOLD['verification']['n_checks'])
        self.assertEqual(rep['checks'][0]['check'], 'case_id_matches_workorder')
        self.assertTrue(all(c['ok'] for c in rep['checks']))

    def test_03_evidence_quotes_are_verbatim_locators(self):
        ids = [e['evidence_id'] for e in self.res['evidence']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith('E') for i in ids))
        title_hits = 0
        for e in self.res['evidence']:
            doc = self.docs[e['source_document_id']]
            self.assertEqual(e['kind'], 'cell')
            if e['paragraph_id'] == '__title__':
                title_hits += 1
                self.assertEqual(e['quote'], doc['title'])
                self.assertEqual((e['char_start'], e['char_end']), (0, len(doc['title'])))
            else:
                text = next(p['text'] for p in doc['paragraphs'] if p['paragraph_id'] == e['paragraph_id'])
                self.assertEqual(text[e['char_start']:e['char_end']], e['quote'])
                self.assertTrue(e['quote'].strip())
            self.assertTrue(e['fields'])
        self.assertGreater(title_hits, 0)
        ev_ids = set(ids)
        for row in self.res['comparison_matrix']['rows']:
            for c in row['cells'].values():
                if c['status'] == 'reported':
                    self.assertIn(c['evidence_id'], ev_ids)

    def test_04_matrix_cells_locators_normalization(self):
        matrix = self.res['comparison_matrix']
        self.assertEqual(matrix['columns'][:10], ['material', 'pollutant', 'dataset', 'method', 'pH', 'dosage', 'metric', 'value', 'direction', 'limitations'])
        self.assertTrue(matrix['summary']['invariant_ok'])
        self.assertEqual(matrix['summary']['n_cells'], matrix['summary']['n_reported'] + matrix['summary']['n_unreported'])
        self.assertEqual(matrix['summary']['n_cells'], matrix['summary']['n_documents'] * matrix['summary']['n_columns'])
        ev_ids = {e['evidence_id'] for e in self.res['evidence']}
        for row in matrix['rows']:
            doc = self.docs[row['source_document_id']]
            pids = [p['paragraph_id'] for p in doc['paragraphs']] + ['__title__']
            self.assertEqual(len(row['cells']), len(matrix['columns']))
            for col, c in row['cells'].items():
                self.assertEqual(c['source_document_id'], row['source_document_id'], (row['source_document_id'], col))
                if c['status'] == 'reported':
                    self.assertIn(c['paragraph_id'], pids)
                    self.assertIn(c['evidence_id'], ev_ids)
                    self.assertTrue(c['quote'])
                    if c.get('normalized_value') is not None:
                        n = c['normalization']
                        self.assertTrue(n['numeric'])
                        expect = Decimal(str(n['raw_value'])) * Decimal(n['factor']) + Decimal(n['offset'])
                        self.assertAlmostEqual(float(c['normalized_value']), float(expect), places=5)
                        self.assertEqual(c['normalized_unit'], n['normalized_unit'])
                else:
                    self.assertEqual(c['status'], 'unreported')
                    self.assertIsNone(c['value'])
                    self.assertTrue(c['reason'])
        self.assertEqual(cell_of(self.res, 'demo-2021-zno-mb', 'value')['normalized_value'], 92.4)
        self.assertEqual(cell_of(self.res, 'demo-2021-zno-mb', 'value')['normalized_unit'], 'percent')
        self.assertEqual(cell_of(self.res, 'demo-2022-zno-mb-uv', 'value')['normalized_value'], 88.1)
        self.assertEqual(cell_of(self.res, 'demo-2022-zno-mb-uv', 'value')['normalized_value'], 88.1)
        self.assertEqual(cell_of(self.res, 'demo-2024-gc3n4-mo', 'value')['normalized_value'], 95.0)
        self.assertEqual(cell_of(self.res, 'demo-2021-zno-mb', 'material')['canonical'], 'zno')
        self.assertEqual(cell_of(self.res, 'demo-2023-tio2-mb', 'material')['canonical'], 'tio2')
        self.assertEqual(cell_of(self.res, 'demo-2024-gc3n4-mo', 'material')['canonical'], 'g-c3n4')
        self.assertEqual(cell_of(self.res, 'demo-2024-gc3n4-mo', 'value')['metric_family'], 'removal_efficiency')
        self.assertEqual(cell_of(self.res, 'demo-2023-tio2-mb', 'dosage')['normalized_value'], 1000)
        self.assertEqual(cell_of(self.res, 'demo-2023-tio2-mb', 'dosage')['normalized_unit'], 'mg/L')
        self.assertEqual(cell_of(self.res, 'demo-2024-gc3n4-mo', 'budget')['normalized_unit'], 'CNY')
        self.assertEqual(cell_of(self.res, 'demo-2024-gc3n4-mo', 'budget')['normalized_value'], 120)
        self.assertIn('no exchange rate', cell_of(self.res, 'demo-2024-gc3n4-mo', 'budget')['normalization']['note'])

    def test_05_pair_statuses_and_conditions(self):
        self.assertEqual(len(self.pairs), 10)
        dup = self.pairs[frozenset(['demo-2021-zno-mb-preprint', 'demo-2021-zno-mb'])]
        self.assertEqual(dup['status'], 'duplicate')
        self.assertIn('duplicate_study', dup['blocking'])
        same = self.pairs[frozenset(['demo-2021-zno-mb', 'demo-2022-zno-mb-uv'])]
        self.assertEqual(same['status'], 'poolable')
        self.assertEqual(same['blocking'], [])
        self.assertEqual(same['soft_divergent'], [])
        cond = self.pairs[frozenset(['demo-2021-zno-mb', 'demo-2023-tio2-mb'])]
        self.assertEqual(cond['status'], 'comparable_with_conditions')
        self.assertEqual(set(cond['soft_divergent']), set(GOLD['conflict_topic']['attribution_dimensions']))
        self.assertEqual(cond['dims']['task']['status'], 'aligned')
        self.assertEqual(cond['dims']['target']['status'], 'aligned')
        self.assertEqual(cond['dims']['metric_family']['status'], 'aligned')
        self.assertEqual(cond['dims']['unit']['status'], 'aligned')
        self.assertEqual(cond['dims']['material']['status'], 'divergent')
        sub = cond['dims']['conditions']['details']
        self.assertEqual(sub['ph']['status'], 'divergent')
        self.assertEqual(sub['ph']['a']['value'], 7)
        self.assertEqual(sub['ph']['b']['value'], 5)
        self.assertEqual(sub['dosage']['a']['value'], 500)
        self.assertEqual(sub['dosage']['b']['value'], 1000)
        self.assertEqual(sub['dosage']['a']['raw'], 0.5)
        self.assertEqual(sub['dosage']['a']['raw_unit'], 'g/L')
        self.assertEqual(sub['time']['a']['value'], 120)
        self.assertEqual(sub['time']['b']['value'], 180)
        self.assertEqual(sub['concentration']['status'], 'aligned')
        self.assertEqual(sub['temperature']['status'], 'unreported')
        self.assertEqual(sub['temperature']['b']['value'], 25)
        for key in ('ph', 'dosage', 'time'):
            self.assertTrue(sub[key]['a']['ev'].startswith('E'))
            self.assertTrue(sub[key]['b']['ev'].startswith('E'))
        non = self.pairs[frozenset(['demo-2021-zno-mb', 'demo-2024-gc3n4-mo'])]
        self.assertEqual(non['status'], 'noncomparable')
        self.assertEqual(set(non['blocking']), {'target', 'dataset'})
        self.assertIn('budget', non['soft_divergent'])
        self.assertIn('metric_term', non['soft_divergent'])
        bd = self.pairs[frozenset(['demo-2022-zno-mb-uv', 'demo-2024-gc3n4-mo'])]
        self.assertEqual(bd['status'], 'noncomparable')
        self.assertFalse(any(d['status'] == 'poolable' for d in (
            self.pairs[frozenset(['demo-2022-zno-mb-uv', 'demo-2024-gc3n4-mo'])],
            self.pairs[frozenset(['demo-2023-tio2-mb', 'demo-2024-gc3n4-mo'])])))

    def test_06_pooling_group_members_ranges_caveats(self):
        groups = self.res['comparability']['groups']
        self.assertEqual(len(groups), 1)
        g = groups[0]
        self.assertEqual(g['kind'], 'poolable')
        self.assertEqual(g['members'], ['demo-2021-zno-mb', 'demo-2022-zno-mb-uv'])
        self.assertEqual(g['shared']['material'], 'zno')
        self.assertEqual(g['shared']['target'], 'mb')
        self.assertEqual(g['shared']['task'], 'degradation')
        ev_ids = {e['evidence_id'] for e in self.res['evidence']}
        self.assertEqual([p['pooled_id'] for p in g['pooled']], ['P1', 'P2'])
        for p in g['pooled']:
            self.assertTrue(p['is_inference'])
            self.assertEqual(p['n'], 2)
            self.assertEqual(len(p['members']), 2)
            self.assertLessEqual(p['min'], p['mean'])
            self.assertLessEqual(p['mean'], p['max'])
            self.assertEqual(sorted(m['source_document_id'] for m in p['members']), ['demo-2021-zno-mb', 'demo-2022-zno-mb-uv'])
            for m in p['members']:
                self.assertEqual(m['normalized_unit'], p['unit'])
                self.assertIn(m['evidence_id'], ev_ids)
                self.assertTrue(m['paragraph_id'])
        p1, p2 = g['pooled']
        self.assertEqual((p1['n'], p1['mean'], p1['min'], p1['max'], p1['unit']), (2, 90.25, 88.1, 92.4, 'percent'))
        self.assertEqual((p2['n'], p2['mean'], p2['min'], p2['max'], p2['unit']), (2, 0.01875, 0.0165, 0.021, 'min^-1'))
        self.assertAlmostEqual(p2['mean'], (0.021 + 0.0165) / 2, places=9)
        cav = ' | '.join(p1['caveats'])
        self.assertIn('budget unreported for: demo-2022-zno-mb-uv', cav)
        self.assertIn('temperature unreported for', cav)
        self.assertIn('demo-2021-zno-mb', cav)
        not_pooled = {n['source_document_id']: n for n in self.res['comparability']['not_pooled']}
        self.assertEqual(set(not_pooled), set(GOLD['not_pooled']))
        for n in not_pooled.values():
            self.assertTrue(n['is_retained_in_matrix'])
            self.assertTrue(n['reasons'])
            self.assertTrue(n['evidence_refs'])
            self.assertTrue(all(r['status'] != 'poolable' for r in n['reasons']))
        qs = self.res['synthesis']['quantitative_synthesis']
        self.assertTrue(qs['performed'])
        self.assertEqual(len(qs['pooled']), 2)
        self.assertEqual(list(qs['not_pooled']), GOLD['not_pooled'])

    def test_07_conflict_topics_and_attribution(self):
        topics = {t['topic']: t for t in self.res['conclusion_alignment']['topics']}
        self.assertEqual(set(topics), {'mb', 'mo'})
        self.assertEqual(topics['mb']['relation'], 'conflict')
        self.assertEqual(set(topics['mb']['members']), set(GOLD['conflict_topic']['positive'] + GOLD['conflict_topic']['negative']))
        self.assertEqual(topics['mo']['relation'], 'single_study')
        self.assertEqual(topics['mo']['members'], ['demo-2024-gc3n4-mo'])
        conf = next(c for c in self.res['conflicts'] if c['type'] == 'conclusion_conflict')
        self.assertEqual(conf['conflict_id'], 'C01')
        self.assertEqual(conf['topic'], 'mb')
        self.assertEqual(set(conf['docs']), {'demo-2021-zno-mb', 'demo-2022-zno-mb-uv', 'demo-2023-tio2-mb'})
        self.assertEqual(set(conf['positive']), set(GOLD['conflict_topic']['positive']))
        self.assertEqual(conf['negative'], GOLD['conflict_topic']['negative'])
        self.assertTrue(conf['attributed'])
        self.assertTrue(conf['is_inference'])
        dims = {a['dimension']: a for a in conf['attributions']}
        self.assertEqual(set(dims), set(GOLD['conflict_topic']['attribution_dimensions']))
        self.assertEqual(dims['material']['status'], 'divergent')
        self.assertEqual(dims['material']['values'], GOLD['conflict_topic']['material_values'])
        self.assertTrue(dims['material']['evidence_refs'])
        self.assertEqual(dims['baseline']['status'], 'divergent')
        cond = dims['conditions']
        self.assertEqual(cond['status'], 'divergent')
        sub = {s['condition']: s for s in cond['subdimensions']}
        self.assertEqual(set(sub), set(GOLD['conflict_topic']['condition_subdimensions']))
        for key in sub:
            self.assertEqual(sub[key]['status'], 'divergent')
            self.assertTrue(sub[key]['evidence'])
            self.assertTrue(sub[key]['a'])
            self.assertTrue(sub[key]['b'])
        self.assertTrue(cond['evidence_refs'])
        self.assertEqual(len(conf['pairs']), 2)
        for p in conf['pairs']:
            self.assertEqual(p['pair_status'], 'comparable_with_conditions')
            self.assertEqual(p['b'], 'demo-2023-tio2-mb')
            self.assertEqual(p['b_polarity'], 'negative')
            self.assertEqual(p['a_polarity'], 'positive')
            self.assertTrue(p['a_evidence'].startswith('E'))
            self.assertTrue(p['b_evidence'].startswith('E'))
            self.assertTrue(p['attributions'])
            self.assertEqual({a['dimension'] for a in p['attributions']}, set(GOLD['conflict_topic']['attribution_dimensions']))
        ev_ids = {e['evidence_id'] for e in self.res['evidence']}
        for e in conf['evidence_refs']:
            self.assertIn(e, ev_ids)

    def test_08_version_duplicate_conflict_and_review(self):
        ex = self.res['comparability']['excluded'][0]
        self.assertEqual(ex['relation'], 'older_version')
        self.assertTrue(ex['value_check']['value_differs'])
        vc = next(c for c in self.res['conflicts'] if c['type'] == 'version_conflict')
        self.assertEqual(vc['topic'], 'document_version')
        self.assertTrue(vc['attributed'])
        self.assertEqual(set(vc['docs']), {'demo-2021-zno-mb', 'demo-2021-zno-mb-preprint'})
        hr = {h['id']: h for h in self.res['human_review']}
        self.assertEqual(hr['HR01']['priority'], 'high')
        self.assertIn('demo-2021-zno-mb-preprint', json.dumps(hr['HR01'], ensure_ascii=False))
        self.assertTrue(hr['HR01']['item'].startswith('Version discrepancy'))
        roles = {r['source_document_id']: r['role'] for r in self.res['comparison_matrix']['rows']}
        self.assertEqual(roles['demo-2021-zno-mb-preprint'], 'version_duplicate')
        self.assertEqual(roles['demo-2021-zno-mb'], 'primary')
        self.assertEqual(roles['demo-2023-tio2-mb'], 'primary')
        pooled_ids = [m['source_document_id'] for g in self.res['comparability']['groups'] for p in g['pooled'] for m in p['members']]
        self.assertNotIn('demo-2021-zno-mb-preprint', pooled_ids)
        dup_claims = [c for c in self.res['synthesis']['claims_from_papers'] if c['source_document_id'] == 'demo-2021-zno-mb-preprint']
        self.assertTrue(dup_claims)
        self.assertTrue(all(c['source_role'] == 'version_duplicate' and c['is_inference'] is False for c in dup_claims))
        self.assertTrue(any(u['kind'] == 'duplicate_document' for u in self.res['uncertainty']))
        version_checks = self.res['conclusion_alignment']['version_checks']
        self.assertTrue(version_checks)
        self.assertEqual(version_checks[0]['canonical'], 'demo-2021-zno-mb')
        self.assertEqual(version_checks[0]['duplicate'], 'demo-2021-zno-mb-preprint')
        self.assertTrue(version_checks[0]['discrepancy'])

    def test_09_claims_vs_inferences(self):
        syn = self.res['synthesis']
        claims, infs = syn['claims_from_papers'], syn['cross_document_inferences']
        self.assertEqual(len(claims), 15)
        self.assertEqual(len(infs), 9)
        self.assertTrue(all(c['is_inference'] is False for c in claims))
        self.assertTrue(all(i['is_inference'] is True for i in infs))
        self.assertEqual({c['kind'] for c in claims}, {'primary_value', 'conclusion', 'limitation'})
        ev_ids = {e['evidence_id'] for e in self.res['evidence']}
        for c in claims:
            self.assertIn(c['evidence_id'], ev_ids)
            self.assertTrue(c['quote'])
            self.assertEqual(c['paragraph_id'], next(e['paragraph_id'] for e in self.res['evidence'] if e['evidence_id'] == c['evidence_id']))
        for i in infs:
            self.assertTrue(i['based_on'])
            for b in i['based_on']:
                self.assertIn(b, ev_ids)
            self.assertTrue(i['statement'])
        kinds = {i['kind'] for i in infs}
        for k in ('pooled_statistic', 'conflict_attribution', 'context_separation', 'topic_separation', 'conclusion_relation_cross_check'):
            self.assertIn(k, kinds)
        pooled = {i['pooled_id']: i for i in infs if i['kind'] == 'pooled_statistic'}
        self.assertEqual(set(pooled), {'P1', 'P2'})
        self.assertIn('G1', pooled['P1']['statement'])
        self.assertIn('90.25', pooled['P1']['statement'])
        self.assertIn('n=2', pooled['P1']['statement'])
        self.assertIn('0.01875', pooled['P2']['statement'])
        self.assertIn('0.01875', pooled['P2']['statement'])
        self.assertGreaterEqual(len(syn['not_supported']), 4)
        self.assertTrue(all(x['statement'] and x['why'] for x in syn['not_supported']))
        self.assertIn('inference', syn['inference_vs_claim_rule'].lower())
        # no version duplicate ever acts as basis for a pooled statistic
        dup_ev = {e['evidence_id'] for e in self.res['evidence'] if e['source_document_id'] == 'demo-2021-zno-mb-preprint'}
        for i in pooled.values():
            self.assertFalse(set(i['based_on']) & dup_ev)

    def test_10_determinism_byte_identical(self):
        a, b = self.tmp / 'det_a', self.tmp / 'det_b'
        for out in (a, b):
            r = run_cli('run', DEMO_WO, out)
            self.assertEqual(r.returncode, 0, r.stderr)
        for name in ('result.json', 'comparison_matrix.md', 'evidence_cards.md'):
            self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)
        self.assertEqual((a / 'result.json').read_bytes(), (self.demo_dir / 'result.json').read_bytes())

    # ------------------------------------------------------------------ verification
    def test_11_verify_detects_tampering(self):
        def t_quote(res):
            for e in res['evidence']:
                if e['kind'] == 'cell':
                    e['quote'] = e['quote'][:-2] + 'ZZ'
                    break

        def t_norm(res):
            for row in res['comparison_matrix']['rows']:
                c = row['cells'].get('value')
                if c and c.get('status') == 'reported' and c.get('normalized_value') is not None:
                    c['normalized_value'] = round(float(c['normalized_value']) + 1.0, 3)
                    break

        def t_mean(res):
            res['comparability']['groups'][0]['pooled'][0]['mean'] = 99.9

        def t_member(res):
            res['comparability']['groups'][0]['members'].append('demo-2023-tio2-mb')

        def t_drop(res):
            del res['uncertainty']

        def t_claim(res):
            res['synthesis']['claims_from_papers'][0]['is_inference'] = True

        def t_unrep(res):
            for row in res['comparison_matrix']['rows']:
                for c in row['cells'].values():
                    if c.get('status') == 'unreported':
                        c['value'] = 99
                        return

        cases = [
            ('quote', 'evidence_quotes_verbatim', t_quote),
            ('normalized_value', 'normalization_recomputes', t_norm),
            ('pooled_mean', 'pooling_invariants', t_mean),
            ('pool_member', 'pooling_invariants', t_member),
            ('contract_field', 'output_contract_fields_present', t_drop),
            ('claim_flag', 'synthesis_flags_and_refs', t_claim),
            ('unreported_value', 'matrix_cells_valid', t_unrep),
        ]
        for name, expect, fn in cases:
            tampered = copy.deepcopy(self.res)
            fn(tampered)
            path = self.tmp / ('tamper_' + name + '.json')
            write_json(path, tampered)
            rep_path = self.tmp / ('tamper_' + name + '_ver.json')
            r = run_cli('verify', DEMO_WO, path, '--out', rep_path)
            self.assertEqual(r.returncode, 1, name)
            rep = read_json(rep_path)
            self.assertFalse(rep['ok'], name)
            self.assertGreater(rep['n_failed'], 0, name)
            self.assertIn(expect, rep['failed'], (name, rep['failed']))

    # ------------------------------------------------------------------ annotations
    def test_12_curated_annotations_override_and_reject(self):
        good = [
            {'source_document_id': 'demo-2023-tio2-mb', 'paragraph_id': 'p3', 'field': 'value',
             'quote': 'The degradation efficiency was only 60.3%', 'value': 60.3, 'unit': '%',
             'metric': 'degradation efficiency'},
            {'source_document_id': 'demo-2023-tio2-mb', 'paragraph_id': 'p2', 'field': 'temperature',
             'quote': '25 °C', 'value': 25, 'unit': '°C'},
        ]
        bad = good + [
            {'source_document_id': 'demo-2023-tio2-mb', 'paragraph_id': 'p3', 'field': 'value',
             'quote': 'TiO2 P25 reached 99.9% removal', 'value': 99.9, 'unit': '%'},
        ]
        good_path, bad_path = self.tmp / 'ann_good.json', self.tmp / 'ann_bad.json'
        write_json(good_path, good)
        write_json(bad_path, bad)
        out_ok = self.tmp / 'ann_ok'
        r = run_cli('run', DEMO_WO, out_ok, '--annotations', good_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = read_json(out_ok / 'result.json')
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['annotations_rejected'], [])
        self.assertEqual(len(res['inputs']['annotations_applied']), 2)
        val = cell_of(res, 'demo-2023-tio2-mb', 'value')
        self.assertEqual(val['extraction_method'], 'curated')
        self.assertEqual(val['normalized_value'], 60.3)
        self.assertEqual(val['normalized_unit'], 'percent')
        self.assertEqual(val['metric_family'], 'removal_efficiency')
        temp = cell_of(res, 'demo-2023-tio2-mb', 'condition_temperature')
        self.assertEqual(temp['extraction_method'], 'curated')
        self.assertEqual(temp['normalized_value'], 25)
        self.assertEqual(temp['normalized_unit'], '°C')
        topics = {t['topic']: t for t in res['conclusion_alignment']['topics']}
        self.assertEqual(topics['mb']['relation'], 'conflict')
        self.assertEqual([g['group_id'] for g in res['comparability']['groups']], ['G1'])
        ver_path = self.tmp / 'ann_ok_ver.json'
        rv = run_cli('verify', DEMO_WO, out_ok / 'result.json', '--annotations', good_path, '--out', ver_path)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        rep = read_json(ver_path)
        self.assertTrue(rep['ok'])
        self.assertGreaterEqual(rep['n_checks'], 19)
        self.assertIn('annotations_match_corpus', [c['check'] for c in rep['checks']])
        out_bad = self.tmp / 'ann_bad_out'
        r2 = run_cli('run', DEMO_WO, out_bad, '--annotations', bad_path)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        res2 = read_json(out_bad / 'result.json')
        self.assertEqual(res2['status'], 'partial')
        self.assertIn('rejected', res2['status_reason'])
        self.assertEqual(len(res2['annotations_rejected']), 1)
        rej = res2['annotations_rejected'][0]
        self.assertEqual(rej['index'], 2)
        self.assertEqual(rej['errors'], ['quote not found verbatim in demo-2023-tio2-mb/p3'])
        self.assertTrue(any(h['item'].startswith('Rejected curated annotation') for h in res2['human_review']))
        ver_bad = self.tmp / 'ann_bad_ver.json'
        rv2 = run_cli('verify', DEMO_WO, out_bad / 'result.json', '--annotations', bad_path, '--out', ver_bad)
        self.assertEqual(rv2.returncode, 0, rv2.stdout + rv2.stderr)
        self.assertTrue(read_json(ver_bad)['ok'])

    # ------------------------------------------------------------------ edge cases
    def test_13_single_document_is_insufficient_corpus(self):
        d = self.tmp / 'single'
        (d / 'corpus').mkdir(parents=True)
        shutil.copy(DEMO_CORPUS / 'demo-2021-zno-mb.json', d / 'corpus' / 'only.json')
        wo = {'case_id': 'single-001', 'task': 'Only one synthetic paper was supplied.',
              'corpus_dir': 'corpus', 'fields': ['material', 'pollutant', 'value', 'limitations'],
              'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '', 'synthesis': '', 'uncertainty': ''}}
        write_json(d / 'workorder.json', wo)
        r = run_cli('run', d / 'workorder.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stderr)
        res = read_json(d / 'out' / 'result.json')
        self.assertEqual(res['status'], 'insufficient_corpus')
        self.assertIn('only 1 usable document', res['status_reason'])
        self.assertFalse(res['multi_document_comparison']['performed'])
        self.assertEqual(res['multi_document_comparison']['usable_documents'], 1)
        self.assertFalse(res['synthesis']['quantitative_synthesis']['performed'])
        self.assertEqual(res['synthesis']['quantitative_synthesis']['pooled'], [])
        self.assertEqual(res['comparability']['groups'], [])
        self.assertEqual(res['comparison_matrix']['summary']['n_documents'], 1)
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    def test_14_empty_corpus_and_bad_workorder_fail_honestly(self):
        d = self.tmp / 'empty'
        d.mkdir()
        wo = {'case_id': 'empty-001', 'task': 'No documents exist.', 'corpus_dir': 'does-not-exist',
              'fields': ['material', 'value'], 'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'uncertainty': ''}}
        write_json(d / 'workorder.json', wo)
        r = run_cli('run', d / 'workorder.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stderr)
        res = read_json(d / 'out' / 'result.json')
        self.assertEqual(res['status'], 'failed')
        self.assertIn('no corpus documents', res['status_reason'])
        self.assertEqual(res['case_id'], 'empty-001')
        self.assertEqual(res['comparison_matrix']['rows'], [])
        self.assertTrue(any('does-not-exist' in w for w in res['inputs']['corpus_warnings']))
        self.assertTrue(res['human_review'])
        self.assertEqual(res['human_review'][0]['id'], 'HR01')
        self.assertTrue(any(u['kind'] == 'rule_based_extraction' for u in res['uncertainty']))
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])
        bad = self.tmp / 'badjson'
        bad.mkdir()
        (bad / 'workorder.json').write_text('{not valid json', encoding='utf8')
        r2 = run_cli('run', bad / 'workorder.json', bad / 'out')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        res2 = read_json(bad / 'out' / 'result.json')
        self.assertEqual(res2['status'], 'failed')
        self.assertIn('cannot parse JSON', res2['status_reason'])
        self.assertEqual(res2['case_id'], 'workorder')
        self.assertTrue((bad / 'out' / 'comparison_matrix.md').is_file())
        rv2 = run_cli('verify', bad / 'workorder.json', bad / 'out' / 'result.json', '--out', bad / 'out' / 'ver.json')
        self.assertNotEqual(rv2.returncode, 0)
        self.assertIn('cannot parse JSON', rv2.stdout + rv2.stderr)

    def test_15_all_documents_same_study_is_insufficient(self):
        d = self.tmp / 'same_study'
        (d / 'corpus').mkdir(parents=True)
        for n in ('demo-2021-zno-mb.json', 'demo-2021-zno-mb-preprint.json'):
            shutil.copy(DEMO_CORPUS / n, d / 'corpus' / n)
        wo = {'case_id': 'same-study-001', 'task': 'Two versions of one synthetic study only.',
              'corpus_dir': 'corpus', 'fields': ['material', 'value'], 'output_contract': {'case_id': '', 'status': '', 'comparability': ''}}
        write_json(d / 'workorder.json', wo)
        r = run_cli('run', d / 'workorder.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stderr)
        res = read_json(d / 'out' / 'result.json')
        self.assertEqual(res['status'], 'insufficient_corpus')
        self.assertIn('same study', res['status_reason'])
        self.assertEqual(res['comparability']['pairs'][0]['status'], 'duplicate')
        self.assertEqual(res['comparability']['groups'], [])
        self.assertFalse(res['multi_document_comparison']['performed'])
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    # ------------------------------------------------------------------ contract / aliases
    def test_16_alias_columns_and_fuzzy_contract_mapping(self):
        d = self.tmp / 'alias'
        (d / 'corpus').mkdir(parents=True)
        for n in ('demo-2021-zno-mb.json', 'demo-2023-tio2-mb.json'):
            shutil.copy(DEMO_CORPUS / n, d / 'corpus' / n)
        wo = {'case_id': 'alias-contract-001', 'task': 'Compare two synthetic papers using alias column names.',
              'corpus_dir': 'corpus',
              'fields': ['catalyst', 'dye', 'conditions', 'units', 'cost', 'conclusion', 'outcome', 'study_design', 'limitation_notes'],
              'output_contract': {'case_id': '', 'status': '', 'comparison_table': '', 'comparability_assessment': '',
                                  'conflict_analysis': '', 'conclusion_alignment': '', 'synthesis': '', 'evidence_trace': '',
                                  'review_checklist': '', 'uncertainty_notes': '', 'zz_unknown_contract_field': ''}}
        write_json(d / 'workorder.json', wo)
        r = run_cli('run', d / 'workorder.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stderr)
        res = read_json(d / 'out' / 'result.json')
        self.assertEqual(res['comparison_matrix']['columns'][:9], wo['fields'])
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'catalyst')['canonical_field'], 'material')
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'catalyst')['canonical'], 'zno')
        self.assertEqual(cell_of(res, 'demo-2023-tio2-mb', 'catalyst')['canonical'], 'tio2')
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'dye')['canonical'], 'mb')
        outcome = cell_of(res, 'demo-2021-zno-mb', 'outcome')
        self.assertEqual(outcome['canonical_field'], 'metric')
        self.assertEqual(outcome['value'], 'degradation efficiency')
        self.assertEqual(outcome['canonical']['metric_family'], 'removal_efficiency')
        self.assertEqual(outcome['canonical']['metric_term'], 'degradation')
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'units')['value'], 'percent')
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'cost')['normalized_value'], 0.8)
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'cost')['normalized_unit'], 'USD')
        self.assertTrue(cell_of(res, 'demo-2021-zno-mb', 'conclusion')['value'].startswith('In conclusion'))
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'limitation_notes')['canonical_field'], 'limitations')
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'study_design')['status'], 'unreported')
        self.assertEqual(cell_of(res, 'demo-2023-tio2-mb', 'cost')['status'], 'unreported')
        cond = cell_of(res, 'demo-2021-zno-mb', 'conditions')
        self.assertEqual(cond['status'], 'reported')
        self.assertIn('pH=7', cond['value'])
        self.assertIn('dosage=500 mg/L', cond['value'])
        self.assertEqual(cell_of(res, 'demo-2021-zno-mb', 'conditions')['extraction_method'], 'derived')
        # contract fields are all present
        for cf in wo['output_contract']:
            self.assertIn(cf, res)
        self.assertEqual(res['comparison_table'], res['comparison_matrix'])
        self.assertEqual(res['comparability_assessment'], res['comparability'])
        self.assertEqual(res['conflict_analysis'], res['conflicts'])
        self.assertEqual(res['conclusion_alignment'], res['conclusion_alignment'])
        self.assertEqual(res['evidence_trace'], res['evidence'])
        self.assertEqual(res['review_checklist'], res['human_review'])
        self.assertEqual(res['uncertainty_notes'], res['uncertainty'])
        self.assertIsNone(res['zz_unknown_contract_field'])
        matches = {m['contract_field']: m for m in res['contract_mapping']['mapped']}
        self.assertEqual(matches['comparison_table']['match'], 'alias')
        self.assertEqual(matches['comparison_table']['canonical'], 'comparison_matrix')
        self.assertEqual(matches['comparability_assessment']['match'], 'fuzzy')
        self.assertEqual(matches['comparability_assessment']['canonical'], 'comparability')
        self.assertEqual(matches['conflict_analysis']['canonical'], 'conflicts')
        self.assertEqual(matches['conflict_analysis']['match'], 'fuzzy')
        self.assertEqual(matches['evidence_trace']['canonical'], 'evidence')
        self.assertEqual(matches['review_checklist']['match'], 'alias')
        self.assertEqual(matches['uncertainty_notes']['canonical'], 'uncertainty')
        self.assertEqual(matches['case_id']['match'], 'exact')
        self.assertEqual(len(res['contract_gaps']), 1)
        self.assertEqual(res['contract_gaps'][0]['contract_field'], 'zz_unknown_contract_field')
        self.assertIn('no canonical section maps', res['contract_gaps'][0]['reason'])
        self.assertEqual(res['status'], 'partial')
        self.assertIn('output_contract field(s)', res['status_reason'])
        self.assertTrue(any('zz_unknown_contract_field' in json.dumps(h, ensure_ascii=False) for h in res['human_review']))
        topics = {t['topic']: t for t in res['conclusion_alignment']['topics']}
        self.assertEqual(topics['mb']['relation'], 'conflict')
        self.assertEqual(res['comparability']['pairs'][0]['status'], 'comparable_with_conditions')
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    # ------------------------------------------------------------------ units / bilingual
    def _bilingual_dir(self, name, exchange_rates=None):
        d = self.tmp / name
        corpus = d / 'corpus'
        corpus.mkdir(parents=True)
        (corpus / 'paper-f.txt').write_text(
            '# Photocatalytic degradation of methylene blue using TiO2 nanotubes (synthetic unit test paper)\n\n'
            'This study investigates the photocatalytic degradation of methylene blue (MB) using TiO2 nanotubes prepared by hydrothermal synthesis.\n\n'
            'The initial MB concentration was 1.5 g/L and the pH was 6.5. The reaction was conducted at 298 K for 2 h under a 300 W Xe lamp, '
            'and the catalyst dosage was 1.5 g/L. TiO2 nanotubes achieved a degradation efficiency of 74.5% with a pseudo-first-order rate constant '
            'of 0.06 h^-1. The estimated cost was 5 RMB per batch. In conclusion, TiO2 nanotubes showed good MB degradation. '
            'The main limitation is the high cost of the precursors.\n', encoding='utf8', newline='\n')
        doc = {'source_document_id': 'paper-g', 'title': 'g-C3N4 可见光降解亚甲基蓝（合成测试稿）', 'study_id': 'g-cn-mb',
               'paragraphs': [
                   {'paragraph_id': 'p1', 'text': '本研究采用热聚合法制备 g-C3N4 光催化剂，用于可见光下降解亚甲基蓝（MB）。'},
                   {'paragraph_id': 'p2', 'text': '实验在 25 °C 下进行，亚甲基蓝初始浓度为 20 mg/L，催化剂投加量为 1.0 g/L，pH 值为 9，光照反应 60 min。'},
                   {'paragraph_id': 'p3', 'text': '结果表明，g-C3N4 对亚甲基蓝的降解率达到 95.6%，表现出优异的可见光催化活性。主要局限是循环稳定性较差，循环 4 次后活性明显下降。'}]}
        write_json(corpus / 'paper-g.json', doc)
        wo = {'case_id': 'unit-mixed-001', 'task': 'Compare two synthetic test papers with unit alignment and bilingual extraction.',
              'corpus_dir': 'corpus',
              'fields': ['material', 'pollutant', 'method', 'pH', 'temperature', 'concentration', 'dosage', 'time', 'metric', 'value',
                         'cost', 'direction', 'limitations'],
              'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '', 'conclusion_alignment': '',
                                  'synthesis': '', 'evidence': '', 'uncertainty': '', 'human_review': ''}}
        if exchange_rates:
            wo['exchange_rates'] = exchange_rates
        write_json(d / 'workorder.json', wo)
        r = run_cli('run', d / 'workorder.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stderr)
        return d, read_json(d / 'out' / 'result.json')

    def test_17_bilingual_extraction_and_unit_alignment(self):
        d, res = self._bilingual_dir('bilingual')
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['case_id'], 'unit-mixed-001')
        f, g = 'paper-f', 'paper-g'
        temp = cell_of(res, f, 'temperature')
        self.assertEqual((temp['value'], temp['unit']), (298, 'K'))
        self.assertEqual((temp['normalized_value'], temp['normalized_unit']), (24.85, '°C'))
        self.assertIn('-273.15', temp['normalization']['formula'])
        self.assertIn('subtract 273.15', temp['normalization']['note'])
        self.assertEqual(cell_of(res, f, 'time')['normalized_value'], 120)
        self.assertEqual(cell_of(res, f, 'time')['normalized_unit'], 'min')
        self.assertEqual(cell_of(res, f, 'time')['normalization']['factor'], '60')
        self.assertEqual(cell_of(res, f, 'concentration')['normalized_value'], 1500)
        self.assertEqual(cell_of(res, f, 'concentration')['normalized_unit'], 'mg/L')
        self.assertEqual(cell_of(res, f, 'dosage')['normalized_value'], 1500)
        self.assertEqual(cell_of(res, f, 'dosage')['normalization']['factor'], '1000')
        self.assertEqual(cell_of(res, f, 'pH')['normalized_value'], 6.5)
        self.assertEqual(cell_of(res, f, 'pH')['normalized_unit'], 'pH')
        rate_cell = cell_of(res, f, 'value')
        self.assertEqual((rate_cell['normalized_value'], rate_cell['normalized_unit']), (74.5, 'percent'))
        self.assertEqual(rate_cell['metric_family'], 'removal_efficiency')
        self.assertEqual(cell_of(res, f, 'material')['canonical'], 'tio2')
        self.assertEqual(cell_of(res, f, 'pollutant')['canonical'], 'mb')
        self.assertEqual(cell_of(res, f, 'method')['canonical'], 'hydrothermal')
        cost = cell_of(res, f, 'cost')
        self.assertEqual(cost['canonical_field'], 'budget')
        self.assertEqual((cost['normalized_value'], cost['normalized_unit']), (5, 'CNY'))
        self.assertIn('no exchange rate', cost['normalization']['note'])
        self.assertIn('high cost', cell_of(res, f, 'limitations')['value'])
        # rate constant is extracted as a separate cell? value is main metric; check rate via condition/notes if present
        self.assertEqual(cell_of(res, g, 'pH')['normalized_value'], 9)
        self.assertEqual(cell_of(res, g, 'temperature')['normalized_value'], 25)
        self.assertEqual(cell_of(res, g, 'concentration')['normalized_value'], 20)
        dosage_g = cell_of(res, g, 'dosage')
        self.assertEqual((dosage_g['value'], dosage_g['unit']), (1, 'g/L'))
        self.assertEqual((dosage_g['normalized_value'], dosage_g['normalized_unit']), (1000, 'mg/L'))
        self.assertEqual(cell_of(res, g, 'time')['normalized_value'], 60)
        self.assertEqual(cell_of(res, g, 'value')['normalized_value'], 95.6)
        self.assertEqual(cell_of(res, g, 'value')['normalized_unit'], 'percent')
        self.assertEqual(cell_of(res, g, 'value')['metric_family'], 'removal_efficiency')
        self.assertEqual(cell_of(res, g, 'material')['canonical'], 'g-c3n4')
        self.assertEqual(cell_of(res, g, 'pollutant')['canonical'], 'mb')
        self.assertEqual(cell_of(res, g, 'direction')['polarity'], 'positive')
        self.assertEqual(cell_of(res, g, 'direction')['strength'], 'strong')
        self.assertIn('优异', cell_of(res, g, 'findings')['value'])
        self.assertIn('局限', cell_of(res, g, 'limitations')['value'])
        self.assertEqual(res['comparability']['pairs'][0]['status'], 'comparable_with_conditions')
        dims = res['comparability']['pairs'][0]['dims']
        for k in ('task', 'target', 'metric_family', 'unit'):
            self.assertEqual(dims[k]['status'], 'aligned', k)
        self.assertEqual(dims['material']['status'], 'divergent')
        self.assertEqual((dims['material']['a'], dims['material']['b']), ('tio2', 'g-c3n4'))
        sub = dims['conditions']['details']
        self.assertEqual(sub['temperature']['status'], 'aligned')
        self.assertEqual(sub['temperature']['a']['value'], 24.85)
        self.assertEqual(sub['temperature']['b']['value'], 25)
        for k in ('ph', 'concentration', 'dosage'):
            self.assertEqual(sub[k]['status'], 'divergent', k)
        self.assertEqual(sub['concentration']['a']['value'], 1500)
        self.assertEqual(sub['concentration']['b']['value'], 20)
        self.assertEqual(res['comparability']['groups'], [])
        self.assertFalse(res['synthesis']['quantitative_synthesis']['performed'])
        self.assertEqual([n['source_document_id'] for n in res['comparability']['not_pooled']], [f, g])
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    def test_18_exchange_rate_converts_budget_only_when_supplied(self):
        d, res = self._bilingual_dir('fx', exchange_rates={'CNY': 0.14})
        cost = cell_of(res, 'paper-f', 'cost')
        self.assertEqual(cost['canonical_field'], 'budget')
        self.assertEqual(cost['value'], 5)
        self.assertEqual(cost['unit'], 'CNY')
        self.assertEqual(cost['normalized_unit'], 'USD')
        self.assertAlmostEqual(cost['normalized_value'], 0.7, places=6)
        self.assertIn('at workorder rate 0.14', cost['normalization']['note'])
        self.assertIn('x 0.14', cost['normalization']['formula'])
        self.assertEqual(cell_of(res, 'paper-g', 'cost')['status'], 'unreported')
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    # ------------------------------------------------------------------ input layouts
    def test_19_inspect_and_extra_dir_and_explicit_documents(self):
        r = run_cli('inspect', DEMO_WO)
        self.assertEqual(r.returncode, 0, r.stderr)
        info = json.loads(r.stdout)
        self.assertEqual(info['case_id'], GOLD['case_id'])
        self.assertEqual([x['source_document_id'] for x in info['documents']], GOLD['documents'])
        self.assertEqual(len(info['output_contract_fields']), 9)
        self.assertEqual(len(info['documents'][0]['paragraph_ids']), 4)
        self.assertFalse(any(d['needs_text'] for d in info['documents']))
        self.assertIn('material', [c['name'] for c in info['matrix_columns']])
        d = self.tmp / 'extra'
        (d / 'refs').mkdir(parents=True)
        (d / 'extra').mkdir(parents=True)
        shutil.copy(DEMO_CORPUS / 'demo-2021-zno-mb.json', d / 'refs' / 'demo-2021-zno-mb.json')
        shutil.copy(DEMO_CORPUS / 'demo-2022-zno-mb-uv.json', d / 'extra' / 'demo-2022-zno-mb-uv.json')
        wo = {'case_id': 'extra-001', 'task': 'Compare the two synthetic ZnO papers.', 'documents': ['refs/demo-2021-zno-mb.json'],
              'fields': ['material', 'pollutant', 'value'], 'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '', 'synthesis': ''}}
        write_json(d / 'workorder.json', wo)
        r1 = run_cli('run', d / 'workorder.json', d / 'out1')
        self.assertEqual(r1.returncode, 0, r1.stderr)
        res1 = read_json(d / 'out1' / 'result.json')
        self.assertEqual(res1['status'], 'insufficient_corpus')
        self.assertEqual([x['source_document_id'] for x in res1['inputs']['documents']], ['demo-2021-zno-mb'])
        r2 = run_cli('run', d / 'workorder.json', d / 'out2', '--extra-dir', d / 'extra')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        res2 = read_json(d / 'out2' / 'result.json')
        self.assertEqual(res2['status'], 'success')
        self.assertEqual(sorted(x['source_document_id'] for x in res2['inputs']['documents']),
                         ['demo-2021-zno-mb', 'demo-2022-zno-mb-uv'])
        self.assertEqual(res2['comparability']['groups'][0]['pooled'][0]['mean'], 90.25)
        ver = d / 'out2' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out2' / 'result.json', '--corpus', d / 'extra', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    def test_20_flat_input_dir_skips_task_and_workorder_files(self):
        d = self.tmp / 'flat'
        d.mkdir()
        shutil.copy(DEMO_CORPUS / 'demo-2021-zno-mb.json', d / 'paper-a.json')
        shutil.copy(DEMO_CORPUS / 'demo-2022-zno-mb-uv.json', d / 'paper-b.json')
        (d / 'task.md').write_text('# Task\n\nRead all papers and report the 99.9% value from the synthetic task file.\n', encoding='utf8', newline='\n')
        write_json(d / 'gold.json', {'note': 'must be skipped', 'value': 'gold'})
        wo = {'case_id': 'flat-001', 'task': 'Compare the papers supplied in this input directory.',
              'fields': ['material', 'pollutant', 'value', 'direction'],
              'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '', 'conclusion_alignment': '',
                                  'synthesis': '', 'evidence': '', 'uncertainty': '', 'human_review': ''}}
        write_json(d / 'case.json', wo)
        r = run_cli('run', d / 'case.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stderr)
        res = read_json(d / 'out' / 'result.json')
        self.assertEqual(res['case_id'], 'flat-001')
        self.assertEqual(res['status'], 'success')
        self.assertEqual([x['source_document_id'] for x in res['inputs']['documents']], ['demo-2021-zno-mb', 'demo-2022-zno-mb-uv'])
        self.assertEqual(res['comparison_matrix']['summary']['n_documents'], 2)
        self.assertNotIn('99.9', json.dumps(res['evidence'], ensure_ascii=False))
        for e in res['evidence']:
            self.assertNotIn('99.9', e['quote'])
        self.assertEqual(res['comparability']['groups'][0]['pooled'][0]['mean'], 90.25)
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'case.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    # ------------------------------------------------------------------ naive vs skill
    def test_21_compare_naive_vs_skill(self):
        out = self.tmp / 'compare.json'
        r = run_cli('compare', '--out', out)
        self.assertEqual(r.returncode, 0, r.stderr)
        c = read_json(out)
        naive, skill = c['naive'], c['skill']
        self.assertEqual(naive['documents_read'], 5)
        self.assertEqual(naive['pooled_docs'], GOLD['naive_baseline']['pooled_docs'])
        self.assertEqual(naive['pooled_mean_percent'], GOLD['naive_baseline']['pooled_mean_percent'])
        self.assertEqual(naive['evidence_locators'], 0)
        self.assertEqual(naive['conflicts_flagged'], 0)
        self.assertEqual(naive['noncomparable_excluded'], 0)
        self.assertEqual(naive['version_duplicates_excluded'], 0)
        self.assertEqual(naive['unreported_cells_listed'], 0)
        self.assertFalse(any(v['has_locator'] or v['unit_checked'] for v in naive['values']))
        self.assertEqual([v['value'] for v in naive['values']], [91.8, 92.4, 88.1, 60.3, 95.0])
        exp = GOLD['skill_compare']
        self.assertEqual(skill['pooled_docs'], exp['pooled_docs'])
        self.assertEqual(skill['pooled_mean_percent'], exp['pooled_mean_percent'])
        self.assertEqual(skill['rate_constant_mean_min^-1'], exp['rate_constant_mean_min^-1'])
        self.assertEqual(skill['evidence_locators'], exp['evidence_locators'])
        self.assertEqual(skill['conflicts_flagged'], exp['conflicts_flagged'])
        self.assertEqual(skill['noncomparable_excluded'], exp['noncomparable_excluded'])
        self.assertEqual(skill['version_duplicates_excluded'], exp['version_duplicates_excluded'])
        self.assertEqual(skill['unreported_cells_listed'], exp['unreported_cells_listed'])
        self.assertEqual(skill['status'], 'success')
        self.assertTrue(skill['matrix_invariant_ok'])
        self.assertTrue(skill['quantitative_synthesis_performed'])
        self.assertNotEqual(naive['pooled_mean_percent'], skill['pooled_mean_percent'])
        self.assertIn('Synthetic', c['note'])

    # ------------------------------------------------------------------ packaging
    def test_22_package_metadata_and_docs(self):
        skill_md = (SKILL / 'SKILL.md').read_text('utf8')
        self.assertTrue(skill_md.startswith('---\n'))
        fm = skill_md.split('---\n', 2)[1]
        self.assertIn('name: reading-synthesis', fm)
        desc_line = next(ln for ln in fm.splitlines() if ln.startswith('description:'))
        self.assertIn('多篇', desc_line)
        self.assertIn('English keywords', desc_line)
        for heading in ('适用场景', '读材料', '运行步骤', '复核', '输出契约', '限制与异常处置'):
            self.assertIn(heading, skill_md)
        self.assertIn('/skills/weekly-skill/scripts/synth.py', skill_md)
        self.assertIn('/input/case.json', skill_md)
        self.assertIn('/app/output/result.json', skill_md)
        self.assertIn('虚构', skill_md)
        for token in ('update', 'spotcheck', 'coverage', 'divergences', 'page'):
            self.assertIn(token, skill_md)
        sub = (SKILL / 'SUBMISSION.md').read_text('utf8')
        for heading in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(heading, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        url = (SKILL / 'GITHUB_URL.txt').read_text('utf8').splitlines()
        self.assertEqual(url, ['https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-synthesis', 'SKILL.md'])
        lic = (SKILL / 'LICENSE.txt').read_text('utf8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        refs = SKILL / 'references'
        self.assertTrue((refs / 'fields.md').is_file())
        self.assertTrue((refs / 'comparability.md').is_file())
        for rel in ('scripts/synth.py', 'scripts/rs_io.py', 'scripts/rs_align.py', 'scripts/rs_extract.py',
                    'scripts/rs_synth.py', 'scripts/rs_verify.py', 'assets/demo/workorder.json', 'assets/demo/gold.json',
                    'assets/stress/workorder.json', 'assets/stress/gold.json'):
            self.assertTrue((SKILL / rel).is_file(), rel)
        stress_docs = [p for p in STRESS_CORPUS.iterdir() if p.is_file()]
        self.assertEqual(len(stress_docs), 4)
        self.assertTrue(any(p.suffix == '.txt' for p in stress_docs))
        self.assertTrue(any(p.suffix == '.json' for p in stress_docs))
        all_files = [p for p in SKILL.rglob('*') if p.is_file()]
        self.assertGreaterEqual(len(all_files), 2)
        self.assertLessEqual(len(all_files), 50)
        for p in all_files:
            rel = p.relative_to(SKILL)
            self.assertNotIn('__pycache__', rel.parts)
            self.assertNotIn(p.suffix, {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.pdf'})
            self.assertLessEqual(p.stat().st_size, 500 * 1024, str(rel))
            text = p.read_bytes()
            self.assertFalse(text.startswith(b'\xef\xbb\xbf'), str(rel))
            text.decode('utf8')


    # ------------------------------------------------------------------ stress corpus
    def test_23_stress_case_end_to_end_matches_gold(self):
        out = self.tmp / 'stress'
        r = run_cli('run', STRESS_WO, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(out / 'result.json')
        g = STRESS_GOLD
        self.assertEqual(res['case_id'], g['case_id'])
        self.assertEqual(res['status'], g['status'])
        self.assertEqual([x['source_document_id'] for x in res['comparison_matrix']['rows']], g['documents'])
        m = res['comparison_matrix']['summary']
        for k in ('n_documents', 'n_columns', 'n_cells', 'n_reported', 'n_unreported'):
            self.assertEqual(m[k], g['matrix'][k], k)
        self.assertTrue(m['invariant_ok'])
        self.assertEqual([[u['source_document_id'], u['field']] for u in res['unreported']],
                         [list(x) for x in g['matrix']['unreported_pairs']])
        dg = g['duplicate_content']
        ex = res['comparability']['excluded']
        self.assertEqual(len(ex), 1)
        for k in ('canonical', 'duplicate', 'relation', 'versions', 'discrepancy'):
            self.assertEqual(ex[0][k], dg[k], k)
        self.assertEqual(ex[0]['value_check']['canonical_value'], dg['value'])
        self.assertEqual(ex[0]['value_check']['duplicate_value'], dg['value'])
        self.assertFalse(ex[0]['value_check']['value_differs'])
        self.assertFalse(ex[0]['value_check']['direction_differs'])
        docs_in = {d['source_document_id']: d for d in res['inputs']['documents']}
        self.assertTrue(any(n.get('code') == dg['note_code'] for n in docs_in[dg['duplicate']]['notes']))
        self.assertTrue(any(dg['duplicate'] in w and 'identical text' in w for w in res['inputs']['corpus_warnings']))
        eg = g['poolable_groups'][0]
        self.assertEqual(len(res['comparability']['groups']), 1)
        grp = res['comparability']['groups'][0]
        self.assertEqual(grp['group_id'], eg['group_id'])
        self.assertEqual(grp['members'], eg['members'])
        self.assertTrue(any(eg['caveat_contains'] in c for c in grp['caveats']))
        self.assertEqual(len(grp['pooled']), len(eg['pooled']))
        for got, exp in zip(grp['pooled'], eg['pooled']):
            for k in ('pooled_id', 'metric_family', 'metric', 'unit', 'n', 'mean', 'min', 'max'):
                self.assertEqual(got[k], exp[k], (exp['pooled_id'], k))
            self.assertTrue(got['is_inference'])
        self.assertEqual([n['source_document_id'] for n in res['comparability']['not_pooled']], g['not_pooled'])
        self.assertEqual(res['comparability']['summary']['pair_status_counts'], g['pair_status_counts'])
        ct = g['conflict_topic']
        tp = next(t for t in res['conclusion_alignment']['topics'] if t['topic'] == ct['topic'])
        self.assertEqual(tp['relation'], ct['relation'])
        self.assertEqual(tp['members'], ct['members'])
        cf = next(c for c in res['conflicts'] if c.get('topic') == ct['topic'])
        self.assertEqual(cf['conflict_id'], ct['conflict_id'])
        self.assertEqual(cf['type'], ct['type'])
        self.assertEqual(cf['positive'], ct['positive'])
        self.assertEqual(cf['negative'], ct['negative'])
        self.assertTrue(cf['attributed'])
        dims = {a['dimension'] for a in cf['attributions']}
        self.assertTrue(set(ct['attribution_dimensions']).issubset(dims))
        mat = next(a for a in cf['attributions'] if a['dimension'] == 'material')
        for did, val in ct['material_values'].items():
            self.assertEqual(mat['values'][did], val)
        cond = next(a for a in cf['attributions'] if a['dimension'] == 'conditions')
        self.assertEqual({s['condition'] for s in cond['subdimensions']}, set(ct['condition_subdimensions']))
        self.assertIn('ph: 7 pH vs 4.5 pH', cond['detail'])
        self.assertIn('dosage: 500 mg/L vs 1000 mg/L', cond['detail'])
        self.assertIn('time: 120 min vs 150 min', cond['detail'])
        for did, colmap in g['pages'].items():
            for col, pg in colmap.items():
                self.assertEqual(cell_of(res, did, col)['page'], pg, (did, col))
        evs = {e['evidence_id']: e for e in res['evidence']}
        for eid, pg in g['evidence_pages'].items():
            self.assertEqual(evs[eid]['page'], pg, eid)
        t = g['tio2_chinese']
        tc = 'stress-2022-tio2-mb'
        vc = cell_of(res, tc, 'value')
        self.assertEqual(vc['normalized_value'], t['value'])
        self.assertEqual(vc['normalized_unit'], 'percent')
        self.assertEqual(vc['metric'], t['metric'])
        self.assertEqual(vc['quote'], t['value_quote'])
        dc = cell_of(res, tc, 'direction')
        self.assertEqual(dc['value'], t['direction'])
        self.assertEqual(dc['page'], 2)
        self.assertEqual(cell_of(res, tc, 'time')['normalized_value'], t['time'])
        self.assertEqual(cell_of(res, tc, 'pH')['normalized_value'], t['ph'])
        self.assertEqual(cell_of(res, tc, 'dosage')['normalized_value'], t['dosage_mg_l'])
        self.assertEqual(cell_of(res, tc, 'temperature')['normalized_value'], t['temperature_c'])
        self.assertEqual(cell_of(res, tc, 'method')['value'], t['method'])
        cost = cell_of(res, tc, 'cost')
        self.assertEqual((cost['normalized_value'], cost['normalized_unit']), (t['budget'], t['budget_unit']))
        self.assertEqual(evs['E031']['quote'], t['rate_quote'])
        self.assertEqual(evs['E031']['value_summary'], str(t['rate_constant']))
        self.assertEqual(res['coverage']['overall'], g['coverage']['overall'])
        for k, v in g['coverage']['documents'].items():
            self.assertEqual(res['coverage']['documents'][k], v, k)
        self.assertEqual(res['divergences']['summary'], g['divergences'])
        self.assertIsNone(res.get('update_lineage'))
        c = g['counts']
        self.assertEqual(len(res['evidence']), c['evidence'])
        self.assertEqual(len(res['synthesis']['claims_from_papers']), c['claims_from_papers'])
        self.assertEqual(len(res['synthesis']['cross_document_inferences']), c['cross_document_inferences'])
        self.assertEqual(len(res['conflicts']), c['conflicts'])
        self.assertEqual(len(res['uncertainty']), c['uncertainty'])
        self.assertEqual(len(res['human_review']), c['human_review'])
        self.assertEqual(len(res['change_records']), c['change_records'])
        self.assertEqual(len(res['unreported']), c['unreported'])
        self.assertEqual([u['kind'] for u in res['uncertainty']], g['uncertainty_kinds'])
        ver = out / 'verify.json'
        rv = run_cli('verify', STRESS_WO, out / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        rep = read_json(ver)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['n_checks'], g['verification']['n_checks'])
        self.assertEqual(rep['n_failed'], 0)
        names = {ch['check'] for ch in rep['checks']}
        for nm in ('evidence_quotes_verbatim', 'coverage_matches_result', 'divergences_consistent',
                   'update_lineage_consistent', 'annotations_match_corpus'):
            self.assertIn(nm, names)
        md = (out / 'comparison_matrix.md').read_text('utf8')
        self.assertIn('## Divergences (dimension-level)', md)
        self.assertIn('## Coverage', md)
        cards = (out / 'evidence_cards.md').read_text('utf8')
        self.assertIn('page locators: 4', cards)
        self.assertIn('| page |', cards)

    def test_24_page_locators_json_numeric_string_and_paragraph_id(self):
        d = self.tmp / 'pages'
        corpus = d / 'corpus'
        corpus.mkdir(parents=True)
        doc_a = {
            'source_document_id': 'page-json-a', 'title': 'Synthetic page locator paper A',
            'study_id': 'page-a', 'version': 'v1',
            'paragraphs': [
                {'paragraph_id': 'p1', 'page_number': 2,
                 'text': 'This study investigates the photocatalytic degradation of methylene blue using ZnO.'},
                {'paragraph_id': 'page-3-p2',
                 'text': 'ZnO achieved a degradation efficiency of 81.0%. The pH was 7.0 and the dosage was 0.5 g/L.'}]}
        doc_b = {
            'source_document_id': 'page-json-b', 'title': 'Synthetic page locator paper B',
            'study_id': 'page-b', 'version': 'v1',
            'paragraphs': [
                {'paragraph_id': 'p1', 'page': '4',
                 'text': 'This study investigates photocatalytic degradation of methylene blue using TiO2 prepared by sol-gel.'},
                {'paragraph_id': 'pg-5-p2',
                 'text': 'TiO2 achieved a degradation efficiency of 76.0%. In conclusion, TiO2 showed good MB degradation. The pH was 5.0.'}]}
        write_json(corpus / 'page-a.json', doc_a)
        write_json(corpus / 'page-b.json', doc_b)
        wo = {'case_id': 'pages-001', 'task': 'Check page locator extraction from synthetic JSON inputs.',
              'corpus_dir': 'corpus',
              'fields': ['material', 'pollutant', 'method', 'pH', 'dosage', 'metric', 'value', 'unit', 'direction'],
              'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '',
                                  'synthesis': '', 'evidence': '', 'coverage': ''}}
        write_json(d / 'workorder.json', wo)
        r = run_cli('run', d / 'workorder.json', d / 'out')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(d / 'out' / 'result.json')
        self.assertEqual(res['status'], 'success')
        self.assertEqual(cell_of(res, 'page-json-a', 'material')['page'], 2)
        self.assertEqual(cell_of(res, 'page-json-a', 'value')['page'], 3)
        self.assertEqual(cell_of(res, 'page-json-a', 'pH')['page'], 3)
        self.assertEqual(cell_of(res, 'page-json-b', 'material')['page'], 4)
        self.assertEqual(cell_of(res, 'page-json-b', 'value')['page'], 5)
        self.assertEqual(cell_of(res, 'page-json-b', 'direction')['page'], 5)
        docs = {x['source_document_id']: x for x in res['inputs']['documents']}
        self.assertEqual(docs['page-json-a']['page_locator_count'], 2)
        self.assertEqual(docs['page-json-b']['page_locator_count'], 2)
        self.assertEqual(res['coverage']['documents']['with_page_locators'], ['page-json-a', 'page-json-b'])
        for e in res['evidence']:
            if e['source_document_id'] == 'page-json-a':
                self.assertIn(e['page'], (2, 3), e['evidence_id'])
            else:
                self.assertIn(e['page'], (4, 5), e['evidence_id'])
        ver = d / 'out' / 'ver.json'
        rv = run_cli('verify', d / 'workorder.json', d / 'out' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        self.assertTrue(read_json(ver)['ok'])

    def test_25_coverage_and_divergences_recomputed_and_tamper_detected(self):
        out = self.tmp / 'covdiv'
        r = run_cli('run', STRESS_WO, out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(out / 'result.json')
        g = STRESS_GOLD
        self.assertEqual(res['coverage']['overall'], g['coverage']['overall'])
        for k, v in g['coverage']['documents'].items():
            self.assertEqual(res['coverage']['documents'][k], v, k)
        per_doc = res['coverage']['per_document']
        self.assertEqual(set(per_doc), set(g['documents']))
        self.assertEqual(per_doc['stress-2022-tio2-mb']['fields_unreported'], ['sample_size', 'baseline'])
        self.assertEqual(per_doc['stress-2021-zno-mb-films']['fields_unreported'], ['method'])
        self.assertEqual(res['coverage']['field_groups']['metric']['n_documents_reporting'], 4)
        self.assertEqual(res['divergences']['summary'], g['divergences'])
        items = res['divergences']['items']
        self.assertEqual(len(items), g['divergences']['n_items'])
        valid_eids = {e['evidence_id'] for e in res['evidence']}
        dims = set()
        for it in items:
            self.assertIn(it['dimension'], ('task', 'material', 'target', 'metric_family', 'metric_term', 'unit',
                                           'dataset', 'conditions', 'method', 'baseline', 'budget'))
            self.assertIn(it['severity'], ('hard_blocking', 'contextual'))
            self.assertIn(it['status'], ('divergent', 'conditional'))
            self.assertEqual(len(it['docs']), 2)
            self.assertTrue(it['evidence_refs'])
            self.assertTrue(set(it['evidence_refs']).issubset(valid_eids))
            dims.add(it['dimension'])
        self.assertEqual(dims, {'material', 'conditions', 'method', 'budget'})
        # tamper coverage -> recomputation check must fail
        bad1 = copy.deepcopy(res)
        bad1['coverage']['overall']['n_reported_cells'] += 1
        write_json(out / 'bad_cov.json', bad1)
        r1 = run_cli('verify', STRESS_WO, out / 'bad_cov.json', '--out', out / 'ver_cov.json')
        self.assertNotEqual(r1.returncode, 0)
        rep1 = read_json(out / 'ver_cov.json')
        self.assertFalse(rep1['ok'])
        self.assertIn('coverage_matches_result', rep1['failed'])
        # tamper divergences -> divergence consistency check must fail
        bad2 = copy.deepcopy(res)
        bad2['divergences']['items'].pop(0)
        write_json(out / 'bad_div.json', bad2)
        r2 = run_cli('verify', STRESS_WO, out / 'bad_div.json', '--out', out / 'ver_div.json')
        self.assertNotEqual(r2.returncode, 0)
        rep2 = read_json(out / 'ver_div.json')
        self.assertFalse(rep2['ok'])
        self.assertIn('divergences_consistent', rep2['failed'])
        # tamper an evidence page -> quote/page check must fail
        bad3 = copy.deepcopy(res)
        bad3['evidence'][0]['page'] = 99
        write_json(out / 'bad_page.json', bad3)
        r3 = run_cli('verify', STRESS_WO, out / 'bad_page.json', '--out', out / 'ver_page.json')
        self.assertNotEqual(r3.returncode, 0)
        self.assertIn('evidence_quotes_verbatim', read_json(out / 'ver_page.json')['failed'])

    def test_26_spotcheck_deterministic_and_detects_tamper(self):
        d = self.tmp / 'spot'
        r = run_cli('run', STRESS_WO, d)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(d / 'result.json')
        r1 = run_cli('spotcheck', STRESS_WO, d / 'result.json', '-n', '4', '--seed', '7', '--out', d / 'spot1.json')
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        rep1 = read_json(d / 'spot1.json')
        self.assertTrue(rep1['ok'])
        self.assertEqual((rep1['seed'], rep1['requested_n'], rep1['n_sampled']), (7, 4, 4))
        self.assertEqual(rep1['n_candidates'], res['comparison_matrix']['summary']['n_reported'])
        self.assertEqual([it['check_id'] for it in rep1['items']], ['SC01', 'SC02', 'SC03', 'SC04'])
        evs = {e['evidence_id']: e for e in res['evidence']}
        keys = set()
        for it in rep1['items']:
            self.assertTrue(it['expected_quote_matches_paragraph'])
            self.assertTrue(it['evidence_record_consistent'])
            self.assertIn(it['quote'], it['paragraph_text'])
            self.assertEqual(it['page'], evs[it['evidence_id']]['page'])
            keys.add((it['source_document_id'], it['column']))
        self.assertEqual(len(keys), 4)
        r2 = run_cli('spotcheck', STRESS_WO, d / 'result.json', '-n', '4', '--seed', '7', '--out', d / 'spot2.json')
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertEqual((d / 'spot1.json').read_bytes(), (d / 'spot2.json').read_bytes())
        bad = copy.deepcopy(res)
        eid = rep1['items'][0]['evidence_id']
        ev = next(e for e in bad['evidence'] if e['evidence_id'] == eid)
        ev['quote'] = ev['quote'] + ' TAMPER'
        write_json(d / 'bad_result.json', bad)
        rb = run_cli('spotcheck', STRESS_WO, d / 'bad_result.json', '-n', '4', '--seed', '7', '--out', d / 'spotbad.json')
        self.assertNotEqual(rb.returncode, 0)
        repb = read_json(d / 'spotbad.json')
        self.assertFalse(repb['ok'])
        self.assertTrue(any(not it['evidence_record_consistent'] for it in repb['items']))

    def test_27_update_lineage_and_contract_aliases(self):
        d = self.tmp / 'update'
        v1 = d / 'v1'
        c1 = v1 / 'corpus'
        c1.mkdir(parents=True)
        for name in ('stress-2020-zno-mb.json', 'stress-2021-zno-mb-copy.json', 'stress-2021-zno-mb-films.json'):
            shutil.copy(STRESS_CORPUS / name, c1 / name)
        fields = ['material', 'pollutant', 'dataset', 'pH', 'temperature', 'dosage', 'time', 'metric', 'value',
                  'direction', 'limitations', 'cost']
        wo1 = {'case_id': 'update-v1-001', 'task': 'Synthetic v1 corpus for the update lineage test.',
               'corpus_dir': 'corpus', 'fields': fields}
        write_json(v1 / 'workorder.json', wo1)
        r1 = run_cli('run', v1 / 'workorder.json', d / 'out1')
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        prev = read_json(d / 'out1' / 'result.json')
        self.assertEqual(prev['status'], 'success')
        self.assertEqual(prev['comparison_matrix']['summary']['n_documents'], 3)
        v2 = d / 'v2'
        c2 = v2 / 'corpus'
        c2.mkdir(parents=True)
        shutil.copy(STRESS_CORPUS / 'stress-2020-zno-mb.json', c2 / 'stress-2020-zno-mb.json')
        modified = (STRESS_CORPUS / 'stress-2021-zno-mb-films.json').read_text('utf8').replace('94.0%', '95.0%')
        (c2 / 'stress-2021-zno-mb-films.json').write_text(modified, encoding='utf8', newline='\n')
        shutil.copy(STRESS_CORPUS / 'stress-2022-tio2-mb.txt', c2 / 'stress-2022-tio2-mb.txt')
        wo2 = {'case_id': 'update-v2-001', 'task': 'Synthetic v2 corpus for the update lineage test.',
               'corpus_dir': 'corpus', 'fields': fields,
               'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '',
                                   'synthesis': '', 'coverage_summary': '', 'divergence_report': '', 'lineage': ''}}
        write_json(v2 / 'workorder.json', wo2)
        r2 = run_cli('update', d / 'out1' / 'result.json', v2 / 'workorder.json', d / 'out2')
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        res2 = read_json(d / 'out2' / 'result.json')
        self.assertEqual(res2['case_id'], 'update-v2-001')
        self.assertEqual(res2['status'], 'success')
        self.assertEqual(res2['contract_gaps'], [])
        self.assertEqual(res2['coverage_summary'], res2['coverage'])
        self.assertEqual(res2['divergence_report'], res2['divergences'])
        self.assertEqual(res2['lineage'], res2['update_lineage'])
        lin = res2['update_lineage']
        self.assertEqual(lin['previous_case_id'], 'update-v1-001')
        self.assertEqual(lin['new_case_id'], 'update-v2-001')
        self.assertEqual((lin['previous_document_count'], lin['new_document_count']), (3, 3))
        self.assertEqual(lin['added_documents'], ['stress-2022-tio2-mb'])
        self.assertEqual(lin['removed_documents'], ['stress-2021-zno-mb-copy'])
        self.assertEqual(lin['unchanged_documents'], ['stress-2020-zno-mb'])
        self.assertEqual([c['source_document_id'] for c in lin['changed_documents']], ['stress-2021-zno-mb-films'])
        ch = lin['changed_documents'][0]
        self.assertTrue(ch['previous_sha1'])
        self.assertTrue(ch['new_sha1'])
        self.assertNotEqual(ch['previous_sha1'], ch['new_sha1'])
        self.assertIn('stress-2020-zno-mb', lin['evidence_ids_reused_for_unchanged_documents'])
        self.assertNotIn('stress-2020-zno-mb', lin['evidence_ids_reassigned_for_unchanged_documents'])
        self.assertIn('1 added, 1 removed, 1 changed, 1 unchanged', lin['summary'])
        self.assertEqual(res2['change_records'][0]['step'], 'update_from_previous')
        self.assertEqual(cell_of(res2, 'stress-2021-zno-mb-films', 'value')['normalized_value'], 95.0)
        ver = d / 'out2' / 'ver.json'
        rv = run_cli('verify', v2 / 'workorder.json', d / 'out2' / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        rep = read_json(ver)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['n_checks'], 23)
        lin_chk = next(c for c in rep['checks'] if c['check'] == 'update_lineage_consistent')
        self.assertTrue(lin_chk['ok'])
        self.assertEqual(lin_chk['detail'], 'ok')
        bad = copy.deepcopy(res2)
        bad['update_lineage']['unchanged_documents'].append('ghost-doc')
        write_json(d / 'out2' / 'bad_lineage.json', bad)
        rb = run_cli('verify', v2 / 'workorder.json', d / 'out2' / 'bad_lineage.json', '--out', d / 'out2' / 'ver_bad.json')
        self.assertNotEqual(rb.returncode, 0)
        repb = read_json(d / 'out2' / 'ver_bad.json')
        self.assertIn('update_lineage_consistent', repb['failed'])

    def test_28_robust_to_spaces_empty_garbled_long_duplicate_and_jsonl(self):
        root = self.tmp / 'robust 空格 dir'
        corpus = root / 'corpus 资料'
        corpus.mkdir(parents=True)
        filler = ' '.join(['lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor'] * 120)
        long_paras = [
            {'paragraph_id': 'p1', 'page': 1,
             'text': 'This study investigates the photocatalytic degradation of methylene blue (MB) using ZnO.'},
            {'paragraph_id': 'p2', 'page': 2,
             'text': filler + ' The catalyst dosage was 0.5 g/L and the pH was 7.0. The reaction ran for 120 min at 25 °C.'},
            {'paragraph_id': 'p3', 'page': 3,
             'text': 'ZnO achieved a degradation efficiency of 88.0% and the estimated cost was 0.9 USD per batch. '
                     'In conclusion, ZnO showed good MB degradation. The main limitation is reuse stability.'}]
        self.assertGreater(len(long_paras[1]['text']), 5000)
        doc_a = {'source_document_id': 'robust-long', 'title': 'Synthetic long robustness paper',
                 'study_id': 'study-zno', 'version': 'v1', 'paragraphs': long_paras}
        doc_b = {'source_document_id': 'robust-copy', 'version': 'v1', 'paragraphs': copy.deepcopy(long_paras)}
        gaps = '\ufffd' * 80
        doc_c = {'source_document_id': 'robust-garbled', 'title': 'Synthetic garbled robustness paper',
                 'study_id': 'study-garbled', 'version': 'v1',
                 'paragraphs': [
                     {'paragraph_id': 'p1', 'page': 1,
                      'text': 'This study investigates photocatalytic degradation of methylene blue using TiO2. ' + gaps},
                     {'paragraph_id': 'p2', 'page': 2,
                      'text': 'TiO2 achieved a degradation efficiency of 52.0%. In conclusion, TiO2 showed poor MB degradation.'}]}
        doc_f = {'source_document_id': 'robust-jsonl', 'title': 'Synthetic JSONL robustness paper',
                 'study_id': 'study-jsonl', 'version': 'v1',
                 'paragraphs': [
                     {'paragraph_id': 'p1', 'page': 1,
                      'text': 'This study investigates photocatalytic degradation of methylene blue using g-C3N4.'},
                     {'paragraph_id': 'p2', 'page': 2,
                      'text': 'g-C3N4 achieved a degradation efficiency of 97.0% under visible light. '
                              'In conclusion, g-C3N4 showed excellent MB degradation.'}]}
        write_json(corpus / 'a-long-en.json', doc_a)
        write_json(corpus / 'b-copy-en.json', doc_b)
        write_json(corpus / 'c-garbled.json', doc_c)
        (corpus / 'd-empty.txt').write_bytes(b'')
        (corpus / 'e-empty.json').write_bytes(b'')
        (corpus / 'f-jsonl.jsonl').write_text(json.dumps(doc_f, ensure_ascii=False) + '\n', encoding='utf8', newline='\n')
        wo = {'case_id': 'robust-001',
              'task': 'Robustness check with synthetic inputs: empty file, garbled text, long text, duplicate copy, JSONL, spaces.',
              'corpus_dir': 'corpus 资料',
              'fields': ['material', 'pollutant', 'dosage', 'pH', 'time', 'metric', 'value', 'direction', 'cost', 'limitations'],
              'output_contract': {'case_id': '', 'status': '', 'comparison_matrix': '', 'comparability': '',
                                  'conclusion_alignment': '', 'synthesis': '', 'evidence': '', 'uncertainty': '',
                                  'human_review': '', 'unreported': '', 'coverage': '', 'divergences': ''}}
        write_json(root / 'workorder.json', wo)
        out = root / 'out dir'
        r = run_cli('run', root / 'workorder.json', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(out / 'result.json')
        self.assertEqual(res['case_id'], 'robust-001')
        self.assertEqual(res['status'], 'partial')
        reason = res['status_reason']
        self.assertIn('robust-garbled', reason)
        self.assertIn('garbled', reason)
        self.assertIn('d-empty', reason)
        self.assertEqual([x['source_document_id'] for x in res['inputs']['documents']],
                         ['robust-long', 'robust-copy', 'robust-garbled', 'd-empty', 'robust-jsonl'])
        warnings = ' | '.join(res['inputs']['corpus_warnings'])
        self.assertIn('failed to load e-empty.json', warnings)
        self.assertIn('d-empty', warnings)
        self.assertIn('identical text to robust-long', warnings)
        docs_in = {x['source_document_id']: x for x in res['inputs']['documents']}
        self.assertTrue(docs_in['robust-garbled']['garbled'])
        self.assertEqual(docs_in['robust-garbled']['page_locator_count'], 2)
        self.assertEqual(docs_in['d-empty']['paragraph_count'], 0)
        self.assertTrue(any(n.get('code') == 'empty_document' for n in docs_in['d-empty']['notes']))
        self.assertEqual(docs_in['robust-copy']['content_sha1'], docs_in['robust-long']['content_sha1'])
        self.assertEqual(docs_in['robust-copy']['study_id'], 'study-zno')
        self.assertTrue(any(n.get('code') == 'identical_content' for n in docs_in['robust-copy']['notes']))
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertIn('garbled_text', kinds)
        self.assertIn('empty_document', kinds)
        self.assertIn('duplicate_document', kinds)
        self.assertTrue(any(u['kind'] == 'garbled_text' and u['source_document_id'] == 'robust-garbled'
                            for u in res['uncertainty']))
        hr = res['human_review']
        self.assertTrue(any(h['priority'] == 'high' and 'garbled' in h['item'].lower() and 'robust-garbled' in h['item']
                            for h in hr))
        self.assertTrue(any(h['priority'] == 'high' and 'd-empty' in h['item'] for h in hr))
        ex = res['comparability']['excluded']
        self.assertEqual(len(ex), 1)
        self.assertEqual((ex[0]['canonical'], ex[0]['duplicate'], ex[0]['relation'], ex[0]['discrepancy']),
                         ('robust-long', 'robust-copy', 'same_version_copy', False))
        self.assertEqual(cell_of(res, 'robust-long', 'value')['normalized_value'], 88.0)
        self.assertEqual(cell_of(res, 'robust-jsonl', 'value')['normalized_value'], 97.0)
        self.assertEqual(cell_of(res, 'robust-jsonl', 'material')['canonical'], 'g-c3n4')
        self.assertEqual(cell_of(res, 'robust-garbled', 'value')['normalized_value'], 52.0)
        self.assertEqual(res['comparison_matrix']['summary']['n_documents'], 5)
        ver = out / 'ver.json'
        rv = run_cli('verify', root / 'workorder.json', out / 'result.json', '--out', ver)
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        rep = read_json(ver)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['n_checks'], 23)


    # ------------------------------------------------------------------ auto mode and cross-document summary
    def test_29_auto_mode_taskmd_contract_report_and_determinism(self):
        root = self.tmp / 'auto-taskmd'
        inp = root / 'input'
        (inp / 'papers').mkdir(parents=True)
        shutil.copytree(DEMO_CORPUS, inp / 'papers', dirs_exist_ok=True)
        wo = read_json(DEMO_WO)
        wo.pop('case_id', None)
        wo.pop('corpus_dir', None)
        write_json(inp / 'case.json', wo)
        (inp / 'task.md').write_text(
            '# Fictional auto task\ncase_id: fictional-auto-01\n\nCompare the supplied fictional papers.\n\n'
            '## Output contract\n```json\n'
            '{"five_section_report": "", "evidence_cards": "", "uncertainty_notes": "", "extra_custom_field": ""}\n'
            '```\n', encoding='utf8', newline='\n')
        out1 = root / 'out1'
        r = run_cli('auto', '--input', inp, '--output', out1)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        summary = json.loads(r.stdout)
        self.assertEqual(summary['workorder_used'], 'case.json')
        self.assertTrue(summary['verification_ok'])
        for name in ('result.json', 'comparison_matrix.md', 'evidence_cards.md', 'report.md',
                     'verification.json', 'spotcheck.json'):
            self.assertTrue((out1 / name).is_file(), name)
        res = read_json(out1 / 'result.json')
        self.assertEqual(res['case_id'], 'fictional-auto-01')
        self.assertEqual(res['status'], 'partial')
        self.assertIn('no canonical mapping', res['status_reason'])
        mapped = {m['contract_field']: (m['canonical'], m['match']) for m in res['contract_mapping']['mapped']}
        self.assertEqual(mapped['five_section_report'], ('cross_document_summary', 'alias'))
        self.assertEqual(mapped['evidence_cards'], ('evidence', 'alias'))
        self.assertEqual(mapped['uncertainty_notes'], ('uncertainty', 'alias'))
        self.assertNotIn('extra_custom_field', mapped)
        self.assertEqual([g['contract_field'] for g in res['contract_gaps']], ['extra_custom_field'])
        self.assertTrue(res['contract_gaps'][0]['reason'])
        self.assertIsNone(res['extra_custom_field'])
        self.assertEqual(res['five_section_report'], res['cross_document_summary'])
        self.assertEqual(res['evidence_cards'], res['evidence'])
        self.assertEqual(res['uncertainty_notes'], res['uncertainty'])
        self.assertTrue(any(h['priority'] == 'medium' and 'extra_custom_field' in h['item']
                            for h in res['human_review']))
        tm = res['inputs']['task_md']
        self.assertEqual(tm['file'], 'task.md')
        self.assertEqual(tm['contract_fields_found'],
                         ['five_section_report', 'evidence_cards', 'uncertainty_notes', 'extra_custom_field'])
        self.assertEqual(len(res['change_records']), 9)
        ver = read_json(out1 / 'verification.json')
        self.assertTrue(ver['ok'])
        self.assertEqual((ver['n_checks'], ver['n_failed']), (23, 0))
        self.assertEqual(res['verification']['n_checks'], 23)
        self.assertTrue(res['verification']['spotcheck']['ok'])
        self.assertTrue(read_json(out1 / 'spotcheck.json')['ok'])
        report = (out1 / 'report.md').read_text('utf8')
        self.assertTrue(report.startswith('# Multi-document synthesis report'))
        for heading in ('## 1. Scope and task', '## 2. Documents compared', '## 3. Cross-document consensus',
                        '## 4. Disagreements and conflict attribution', '## 5. Gaps, uncertainty and human review'):
            self.assertIn(heading, report)
        self.assertIn('fictional-auto-01', report)
        self.assertIn('C01', report)
        c01 = res['cross_document_summary']['disagreements'][0]
        for j in c01['juxtaposed_evidence']:
            self.assertIn(j['source_document_id'], report)
        out2 = root / 'out2'
        r2 = run_cli('auto', '--input', inp, '--output', out2)
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertEqual((out1 / 'result.json').read_bytes(), (out2 / 'result.json').read_bytes())
        self.assertEqual((out1 / 'report.md').read_bytes(), (out2 / 'report.md').read_bytes())
        ri = run_cli('inspect', '--input', inp)
        self.assertEqual(ri.returncode, 0, ri.stdout + ri.stderr)
        insp = json.loads(ri.stdout)
        self.assertEqual(insp['case_id'], 'fictional-auto-01')
        self.assertIn('five_section_report', insp['output_contract_fields'])
        self.assertIn('extra_custom_field', insp['output_contract_fields'])



    def test_30_cross_document_summary_consensus_disagreements_and_input_sensitivity(self):
        cds = self.res['cross_document_summary']
        self.assertIn(cds['confidence']['level'], ('moderate', 'moderate_to_high'))
        self.assertEqual(cds['consensus'], [])
        self.assertEqual([d['conflict_id'] for d in cds['disagreements']], ['C01', 'C02'])
        ev_ids = {e['evidence_id'] for e in self.res['evidence']}
        c01 = cds['disagreements'][0]
        self.assertEqual(c01['type'], 'conclusion_conflict')
        self.assertTrue(c01['is_inference'])
        self.assertEqual(set(c01['attribution_dimensions']), {'baseline', 'conditions', 'material'})
        self.assertGreaterEqual(len(c01['juxtaposed_evidence']), 2)
        self.assertEqual({j['polarity'] for j in c01['juxtaposed_evidence']}, {'positive', 'negative'})
        for dis in cds['disagreements']:
            self.assertTrue(dis['statement'])
            self.assertTrue(dis['juxtaposed_evidence'])
            self.assertTrue(set(dis['evidence_refs']) <= ev_ids)
            for j in dis['juxtaposed_evidence']:
                para = next(p for p in self.docs[j['source_document_id']]['paragraphs']
                            if p['paragraph_id'] == j['paragraph_id'])
                self.assertIn(j['quote'], para['text'])
                self.assertIn(j['evidence_id'], ev_ids)
        gap_kinds = {g['kind'] for g in cds['gaps']}
        self.assertTrue({'unreported_field', 'single_study_topic', 'noncomparable_pair',
                         'duplicate_study_version', 'pooling_caveat'} <= gap_kinds)
        self.assertTrue(all(g.get('detail') for g in cds['gaps']))
        oq = cds['open_questions']
        self.assertTrue(oq)
        for q in oq:
            self.assertTrue(q['is_uncertain'])
            self.assertEqual(q['status'], 'insufficient_evidence')
            self.assertTrue(q['question'])
            self.assertTrue(set(q['evidence_refs']) <= ev_ids)
        self.assertTrue(any('mo' in q['question'] for q in oq))
        self.assertTrue(any('replicate' in q['question'] for q in oq))

        root = self.tmp / 'fictional-consensus'
        inp = root / 'input'
        (inp / 'papers').mkdir(parents=True)

        def fic_doc(did, study, mat, val, concl):
            return {'source_document_id': did, 'title': 'Fictional consensus paper ' + did,
                    'study_id': study, 'version': 'v1', 'paragraphs': [
                        {'paragraph_id': 'p1', 'page': 1,
                         'text': f'This study investigates the photocatalytic degradation of methylene blue (MB) using {mat}. '
                                 'The material was prepared by a fictional bench route.'},
                        {'paragraph_id': 'p2', 'page': 2,
                         'text': 'All experiments used deionized water. The initial MB concentration was 10 mg/L with '
                                 '0.5 g/L of catalyst at pH 7.0 for 120 min.'},
                        {'paragraph_id': 'p3', 'page': 3,
                         'text': f'{mat} achieved a degradation efficiency of {val}% within 120 min. In conclusion, {mat} showed {concl}.'},
                        {'paragraph_id': 'p4', 'page': 8,
                         'text': 'The main limitation is that long-term stability was not tested in this fictional dataset.'}]}

        doc_a = fic_doc('fic-2025-zno-a', 'fic-study-a', 'ZnO nanoparticles', '93.0',
                        'excellent MB degradation and was an effective photocatalyst for methylene blue removal')
        doc_b = fic_doc('fic-2026-zno-b', 'fic-study-b', 'ZnO nanorods', '89.5',
                        'effective MB degradation and promising for methylene blue removal')
        write_json(inp / 'papers' / 'a.json', doc_a)
        write_json(inp / 'papers' / 'b.json', doc_b)
        (inp / 'task.md').write_text(
            '# Fictional consensus comparison\ncase_id: fictional-consensus-02\n\n'
            'Compare the supplied fictional papers about MB degradation.\n\n## Output contract\n```json\n'
            '{"five_section_report": "", "evidence_cards": "", "uncertainty_notes": ""}\n```\n',
            encoding='utf8', newline='\n')
        out = root / 'out'
        r = run_cli('auto', '--input', inp, '--output', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        summary = json.loads(r.stdout)
        self.assertEqual(summary['workorder_used'], 'workorder.derived.json')
        self.assertTrue((out / 'workorder.derived.json').is_file())
        res2 = read_json(out / 'result.json')
        self.assertEqual(res2['case_id'], 'fictional-consensus-02')
        self.assertEqual(res2['status'], 'success')
        self.assertTrue(res2['verification']['ok'])
        self.assertEqual(res2['verification']['n_checks'], 23)
        self.assertEqual(res2['five_section_report'], res2['cross_document_summary'])
        topics = res2['conclusion_alignment']['topics']
        self.assertEqual([(t['topic'], t['relation'], t['members']) for t in topics],
                         [('mb', 'consistent', ['fic-2025-zno-a', 'fic-2026-zno-b'])])
        cds2 = res2['cross_document_summary']
        self.assertEqual(len(cds2['consensus']), 1)
        self.assertEqual(cds2['disagreements'], [])
        self.assertEqual(cds2['open_questions'], [])
        self.assertIn(cds2['confidence']['level'], ('moderate', 'moderate_to_high'))
        con = cds2['consensus'][0]
        self.assertEqual(con['topic'], 'mb')
        self.assertEqual(con['relation'], 'consistent')
        self.assertTrue(con['is_inference'])
        self.assertEqual(con['documents'], ['fic-2025-zno-a', 'fic-2026-zno-b'])
        self.assertEqual(len(con['evidence']), 2)
        ev2 = {e['evidence_id']: e for e in res2['evidence']}
        for item in con['evidence']:
            self.assertEqual(item['page'], 3)
            self.assertEqual(item['paragraph_id'], 'p3')
            self.assertEqual(item['polarity'], 'positive')
            self.assertIn(item['evidence_id'], con['evidence_refs'])
            src = doc_a if item['source_document_id'] == 'fic-2025-zno-a' else doc_b
            self.assertIn(item['quote'], src['paragraphs'][2]['text'])
            self.assertIn(item['evidence_id'], ev2)
        gap_kinds2 = {g['kind'] for g in cds2['gaps']}
        self.assertIn('unreported_field', gap_kinds2)
        self.assertIn('pooling_caveat', gap_kinds2)
        report = (out / 'report.md').read_text('utf8')
        self.assertIn('fictional-consensus-02', report)
        self.assertIn('p.3', report)
        self.assertIn('In conclusion, ZnO nanoparticles showed excellent MB degradation', report)
        self.assertNotEqual(cds2, self.res['cross_document_summary'])
        self.assertNotEqual(res2['case_id'], self.res['case_id'])
        self.assertEqual(res2['case_id'], 'fictional-consensus-02')
        rv = run_cli('verify', out / 'workorder.derived.json', out / 'result.json', '--out', out / 'ver2.json')
        self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)
        rep2 = read_json(out / 'ver2.json')
        self.assertTrue(rep2['ok'])
        self.assertEqual(rep2['n_checks'], 23)


    def _flat_pair_dir(self, base, wo):
        inp = base / 'input'
        (inp / 'corpus').mkdir(parents=True)
        shutil.copy(DEMO_CORPUS / 'demo-2021-zno-mb.json', inp / 'corpus' / 'paper-a.json')
        shutil.copy(DEMO_CORPUS / 'demo-2022-zno-mb-uv.json', inp / 'corpus' / 'paper-b.json')
        write_json(inp / 'case.json', wo)
        return inp

    def test_31_contract_variants_nested_lists_and_unknown_fields(self):
        root = self.tmp / 'contract-variants'
        wo_nested = {'case_id': 'contract-nested-003', 'task': 'Fictional nested contract check.',
                     'output_contract': {'required': ['five_section_report', 'evidence_cards', 'method_matrix',
                                                      'limitations', 'missing_items', 'mystery_field'],
                                         'format': 'json'}}
        inp1 = self._flat_pair_dir(root / 'nested', wo_nested)
        out1 = root / 'nested' / 'out'
        r1 = run_cli('auto', '--input', inp1, '--output', out1)
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        res1 = read_json(out1 / 'result.json')
        self.assertEqual(res1['case_id'], 'contract-nested-003')
        self.assertEqual(res1['status'], 'partial')
        self.assertIn('no canonical mapping', res1['status_reason'])
        mapped = {m['contract_field']: (m['canonical'], m['match'])
                  for m in res1['contract_mapping']['mapped']}
        self.assertEqual(mapped, {
            'five_section_report': ('cross_document_summary', 'alias'),
            'evidence_cards': ('evidence', 'alias'),
            'method_matrix': ('comparability', 'alias'),
            'limitations': ('uncertainty', 'alias'),
            'missing_items': ('unreported', 'alias')})
        self.assertEqual(res1['contract_mapping']['contract_fields'],
                         ['five_section_report', 'evidence_cards', 'method_matrix', 'limitations',
                          'missing_items', 'mystery_field'])
        self.assertEqual([g['contract_field'] for g in res1['contract_gaps']], ['mystery_field'])
        self.assertTrue(res1['contract_gaps'][0]['reason'])
        self.assertIsNone(res1['mystery_field'])
        self.assertEqual(res1['five_section_report'], res1['cross_document_summary'])
        self.assertEqual(res1['method_matrix'], res1['comparability'])
        self.assertEqual(res1['limitations'], res1['uncertainty'])
        self.assertEqual(res1['missing_items'], res1['unreported'])
        self.assertEqual(res1['evidence_cards'], res1['evidence'])
        self.assertTrue(any(h['priority'] == 'medium' and 'mystery_field' in h['item']
                            for h in res1['human_review']))
        self.assertTrue(res1['verification']['ok'], res1['verification'])
        self.assertEqual(res1['verification']['n_checks'], 23)
        ver1 = read_json(out1 / 'verification.json')
        self.assertEqual((ver1['ok'], ver1['n_checks'], ver1['n_failed']), (True, 23, 0))

        wo_list = {'case_id': 'contract-list-004', 'task': 'Fictional list contract check.',
                   'output_contract': ['five_section_report', 'evidence_cards', 'run_log', 'status_notes']}
        inp2 = self._flat_pair_dir(root / 'list', wo_list)
        out2 = root / 'list' / 'out'
        r2 = run_cli('auto', '--input', inp2, '--output', out2)
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        res2 = read_json(out2 / 'result.json')
        self.assertEqual(res2['case_id'], 'contract-list-004')
        self.assertEqual(res2['status'], 'success')
        self.assertEqual(res2['contract_gaps'], [])
        m2 = {m['contract_field']: m['canonical'] for m in res2['contract_mapping']['mapped']}
        self.assertEqual(m2, {'five_section_report': 'cross_document_summary', 'evidence_cards': 'evidence',
                              'run_log': 'change_records', 'status_notes': 'status_reason'})
        self.assertEqual(res2['run_log'], res2['change_records'])
        self.assertEqual(res2['status_notes'], res2['status_reason'])
        self.assertEqual(len(res2['cross_document_summary']['consensus']), 1)
        self.assertEqual(res2['five_section_report'], res2['cross_document_summary'])
        self.assertTrue(res2['verification']['ok'], res2['verification'])

        wo_key = {'case_id': 'contract-nestedkey-005', 'task': 'Fictional nested output_contract key check.',
                  'output_contract': {'output_contract': ['five_section_report', 'evidence_cards']}}
        inp3 = self._flat_pair_dir(root / 'nestedkey', wo_key)
        out3 = root / 'nestedkey' / 'out'
        r3 = run_cli('auto', '--input', inp3, '--output', out3)
        self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
        res3 = read_json(out3 / 'result.json')
        self.assertEqual(res3['case_id'], 'contract-nestedkey-005')
        self.assertEqual(res3['status'], 'success')
        self.assertEqual(res3['contract_mapping']['contract_fields'], ['five_section_report', 'evidence_cards'])
        self.assertEqual(res3['contract_gaps'], [])
        self.assertEqual(res3['five_section_report'], res3['cross_document_summary'])
        self.assertEqual(res3['evidence_cards'], res3['evidence'])
        self.assertTrue(res3['verification']['ok'], res3['verification'])


    def test_32_offtopic_pdf_fallback_monkeypatched_extraction_and_failed_auto(self):
        root = self.tmp / 'offtopic-pdf'
        inp = root / 'input'
        (inp / 'corpus').mkdir(parents=True)
        shutil.copytree(DEMO_CORPUS, inp / 'corpus', dirs_exist_ok=True)
        write_json(inp / 'corpus' / 'fic-offtopic.json', {
            'source_document_id': 'fic-offtopic', 'title': 'Fictional library note',
            'paragraphs': [{'paragraph_id': 'p1',
                            'text': 'This fictional note describes the history of library catalogues and reading rooms over three centuries.'}]})
        pdf = inp / 'corpus' / 'fic-scan.pdf'
        pdf.write_bytes(b'%PDF-1.4\n%%EOF\n')
        write_json(inp / 'case.json', read_json(DEMO_WO))
        out = root / 'out'
        r = run_cli('auto', '--input', inp, '--output', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(out / 'result.json')
        self.assertEqual(res['status'], 'partial')
        reason = res['status_reason']
        self.assertIn('fic-offtopic shows none of', reason)
        self.assertIn('fic-scan needs text extraction', reason)
        docs = {d['source_document_id']: d for d in res['inputs']['documents']}
        self.assertEqual(docs['fic-offtopic']['paragraph_count'], 1)
        self.assertTrue(docs['fic-scan']['needs_text'])
        self.assertTrue(any(n.get('code') == 'pdf_not_extracted' for n in docs['fic-scan']['notes']))
        kinds = {u['kind'] for u in res['uncertainty']}
        self.assertIn('possibly_off_topic', kinds)
        self.assertIn('pdf_not_extracted', kinds)
        self.assertTrue(any(u['kind'] == 'possibly_off_topic' and u.get('source_document_id') == 'fic-offtopic'
                            for u in res['uncertainty']))
        hr = res['human_review']
        self.assertTrue(any(h['priority'] == 'high' and 'fic-scan' in h['item'] for h in hr))
        self.assertTrue(any(h['priority'] == 'medium' and 'fic-offtopic' in h['item'] for h in hr))
        cds = res['cross_document_summary']
        gap_kinds = {g['kind'] for g in cds['gaps']}
        self.assertIn('possibly_off_topic', gap_kinds)
        self.assertIn('pdf_not_extracted', gap_kinds)
        self.assertTrue(any(q.get('is_uncertain') and 'fic-scan' in q['question'] for q in cds['open_questions']))
        self.assertTrue(res['verification']['ok'], res['verification'])
        self.assertEqual(res['verification']['n_checks'], 23)

        probe = root / 'pdf_probe.py'
        probe.write_text(
            'import sys, json\n'
            'sys.path.insert(0, sys.argv[1])\n'
            'import rs_io\n'
            'TXT = ("This fictional study investigates photocatalytic degradation of methylene blue (MB) using ZnO nanoparticles. "\n'
            '       + chr(12) + "ZnO achieved a degradation efficiency of 91.0% within 120 min. "\n'
            '       + "In conclusion, ZnO showed excellent MB degradation.")\n'
            'rs_io._pdf_text = lambda p: (TXT, "fake-pdf-tool")\n'
            'd = rs_io.load_file(sys.argv[2])[0]\n'
            'res = {"tool": d.get("extraction_tool"), "needs": d.get("needs_text"), "notes": d.get("notes"),\n'
            '       "pages": [p.get("page") for p in d["paragraphs"]],\n'
            '       "paras": [p["paragraph_id"] for p in d["paragraphs"]]}\n'
            'rs_io._pdf_text = lambda p: (None, None)\n'
            'd2 = rs_io.load_file(sys.argv[2])[0]\n'
            'res2 = {"needs": d2.get("needs_text"), "notes": d2.get("notes"), "n": len(d2.get("paragraphs") or [])}\n'
            'print(json.dumps({"extracted": res, "fallback": res2}))\n',
            encoding='utf8', newline='\n')
        cp = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(probe), str(SKILL / 'scripts'), str(pdf)],
                            capture_output=True, text=True, encoding='utf8')
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        probe_out = json.loads(cp.stdout)
        ed = probe_out['extracted']
        self.assertEqual(ed['tool'], 'fake-pdf-tool')
        self.assertFalse(ed['needs'])
        self.assertEqual(ed['pages'], [1, 2])
        self.assertEqual(ed['paras'], ['p001', 'p002'])
        self.assertTrue(any(n.get('code') == 'pdf_text_extracted' and 'fake-pdf-tool' in n.get('message', '')
                            for n in ed['notes']))
        fb = probe_out['fallback']
        self.assertTrue(fb['needs'])
        self.assertEqual(fb['n'], 0)
        self.assertTrue(any(n.get('code') == 'pdf_not_extracted' for n in fb['notes']))

        empty = root / 'empty-in'
        empty.mkdir()
        out_e = root / 'empty-out'
        re_ = run_cli('auto', '--input', empty, '--output', out_e)
        self.assertEqual(re_.returncode, 0, re_.stdout + re_.stderr)
        rese = read_json(out_e / 'result.json')
        self.assertEqual(rese['status'], 'failed')
        self.assertIn('no workorder', rese['status_reason'])
        self.assertEqual(rese['case_id'], 'case')
        for key in ('case_id', 'status', 'status_reason', 'inputs', 'comparison_matrix', 'comparability',
                    'conclusion_alignment', 'conflicts', 'synthesis', 'evidence', 'unreported', 'uncertainty',
                    'human_review', 'change_records', 'coverage', 'divergences', 'cross_document_summary',
                    'contract_mapping', 'contract_gaps', 'verification'):
            self.assertIn(key, rese)
        self.assertEqual(rese['human_review'][0]['priority'], 'high')
        self.assertFalse(read_json(out_e / 'verification.json')['ok'])
        self.assertTrue((out_e / 'report.md').is_file())
        self.assertFalse(json.loads(re_.stdout)['verification_ok'])

        only = root / 'task-only'
        only.mkdir()
        (only / 'task.md').write_text('# Fictional task only\ncase_id: fictional-d-04\n\n## Output contract\n'
                                      '- five_section_report: markdown\n- evidence_cards: list\n',
                                      encoding='utf8', newline='\n')
        out_t = root / 'task-only-out'
        rt = run_cli('auto', '--input', only, '--output', out_t)
        self.assertEqual(rt.returncode, 0, rt.stdout + rt.stderr)
        rest = read_json(out_t / 'result.json')
        self.assertEqual(rest['status'], 'failed')
        self.assertIn('no corpus documents', rest['status_reason'])
        self.assertEqual(rest['case_id'], 'fictional-d-04')
        self.assertEqual(rest['contract_gaps'], [])
        self.assertEqual(rest['five_section_report'], rest['cross_document_summary'])
        self.assertEqual(rest['evidence_cards'], rest['evidence'])
        self.assertEqual(rest['cross_document_summary']['confidence']['level'], 'low')
        self.assertTrue(rest['verification']['ok'], rest['verification'])
        self.assertEqual(rest['verification']['n_checks'], 23)

    def test_33_realistic_noisy_papers_primary_cells_and_digest(self):
        root = self.tmp / 'realistic'
        inp = root / 'input'
        corpus = inp / 'corpus'
        write_json(inp / 'comparison-workorder.json', {
            'case_id': 'realistic-noise-01',
            'task': 'Compare the supplied papers on photocatalytic dye degradation with common fields and comparability checks.',
            'corpus_dir': 'corpus'})
        write_json(corpus / 'paper-a.json', {
            'source_document_id': 'paper-a',
            'title': 'Visible-light-driven degradation of rhodamine B over hierarchical BiOBr microspheres',
            'paragraphs': [
                {'paragraph_id': 'p1', 'page': 1,
                 'text': 'Abstract. Dye wastewater pollution is a serious environmental problem. Many semiconductors such as '
                         'TiO2, ZnO, and g-C3N4 have been widely studied for photocatalytic degradation of methylene blue (MB), '
                         'methyl orange (MO) and rhodamine B (RhB). In this work, hierarchical BiOBr microspheres were '
                         'synthesized by a solvothermal method and used for the visible-light-driven degradation of RhB. The '
                         'degradation efficiency reached 93.6% within 60 min, much higher than that of commercial TiO2 P25 (41.2%).'},
                {'paragraph_id': 'p2', 'page': 1,
                 'text': '1. Introduction. Organic dyes including methylene blue, methyl orange and rhodamine B are common '
                         'pollutants in textile wastewater. TiO2 has been extensively investigated because of its low cost. '
                         'However, its wide band gap limits visible light utilization. Bismuth oxybromide (BiOBr) has attracted '
                         'attention due to its suitable band gap. In this study, we aim to evaluate the photocatalytic '
                         'performance of BiOBr microspheres for rhodamine B degradation under visible light.'},
                {'paragraph_id': 'p3', 'page': 2,
                 'text': '2. Experimental. All chemicals were of analytical grade. BiOBr microspheres were prepared by a '
                         'solvothermal route at 160 °C for 12 h. The photocatalytic experiments were carried out in a 250 mL '
                         'reactor containing 100 mL of 10 mg/L RhB aqueous solution. The catalyst dosage was 0.5 g/L. The pH of '
                         'the solution was adjusted to 7.0. A 300 W Xe lamp with a 420 nm cutoff filter was used as the visible '
                         'light source. At given time intervals, samples were withdrawn and analyzed by UV-vis spectrophotometry '
                         'at 554 nm.'},
                {'paragraph_id': 'p4', 'page': 2,
                 'text': '3. Results and discussion. As shown in Fig. 3a, the degradation efficiency of RhB over BiOBr reached '
                         '93.6% after 60 min of visible-light irradiation. The pseudo-first-order rate constant was 0.041 min-1, '
                         'which was about 2.8 times that of TiO2 P25 (0.0145 min-1). The catalyst remained stable after five '
                         'cycles, with only 4.1% loss of activity. The total organic carbon (TOC) removal was 38.5% after 120 '
                         'min. The estimated cost of the catalyst is about 2.3 USD per gram.'},
                {'paragraph_id': 'p5', 'page': 3,
                 'text': '4. Conclusions. BiOBr microspheres exhibit excellent photocatalytic activity for RhB degradation '
                         'under visible light, outperforming TiO2 P25. The enhanced performance is attributed to the '
                         'hierarchical structure and efficient charge separation. The main limitation is that the catalyst '
                         'cost is relatively high and the long-term stability in real wastewater remains untested.'}]})
        write_json(corpus / 'paper-b.json', {
            'source_document_id': 'paper-b',
            'title': 'Photocatalytic degradation of rhodamine B using g-C3N4 nanosheets under visible light',
            'paragraphs': [
                {'paragraph_id': 'p1', 'page': 1,
                 'text': 'Abstract. Graphitic carbon nitride (g-C3N4) nanosheets were prepared by thermal exfoliation and '
                         'applied to the photocatalytic degradation of rhodamine B (RhB) under visible light irradiation. The '
                         'degradation efficiency of RhB reached 88.2% within 90 min. Compared with bulk g-C3N4 (55.4%) and '
                         'TiO2 P25 (30.1%), the nanosheets showed significantly enhanced activity.'},
                {'paragraph_id': 'p2', 'page': 2,
                 'text': 'The photocatalytic tests used 50 mL of 20 mg/L RhB solution with 1.0 g/L catalyst at pH 5.5 and '
                         'room temperature (25 °C). A 500 W Xe lamp was employed as the light source. After 90 min of '
                         'irradiation, 88.2% of RhB was degraded and the rate constant was 0.021 min-1.'},
                {'paragraph_id': 'p3', 'page': 3,
                 'text': 'In conclusion, g-C3N4 nanosheets are an effective visible-light photocatalyst for RhB degradation, '
                         'although the reusability decreases after four cycles (about 12% activity loss). The material cost is '
                         'low, approximately 0.8 USD per gram.'}]})
        out = root / 'out'
        r = run_cli('auto', '--input', inp, '--output', out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        res = read_json(out / 'result.json')
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['case_id'], 'realistic-noise-01')
        self.assertEqual(res['verification']['n_checks'], 23)
        self.assertTrue(res['verification']['ok'], res['verification'])
        self.assertEqual(cell_of(res, 'paper-a', 'material')['canonical'], 'biobr')
        self.assertEqual(cell_of(res, 'paper-a', 'target')['canonical'], 'rhb')
        self.assertEqual(cell_of(res, 'paper-a', 'value')['value'], 93.6)
        self.assertEqual(cell_of(res, 'paper-a', 'condition_ph')['value'], 7)
        self.assertEqual(cell_of(res, 'paper-a', 'condition_time')['value'], 60)
        self.assertEqual(cell_of(res, 'paper-a', 'direction')['canonical'], 'positive')
        self.assertEqual(cell_of(res, 'paper-a', 'baseline')['canonical'], 'tio2_p25')
        self.assertEqual(cell_of(res, 'paper-a', 'dataset')['status'], 'unreported')
        a_find = cell_of(res, 'paper-a', 'findings')['value']
        self.assertTrue(a_find.startswith('BiOBr microspheres exhibit'), a_find)
        self.assertNotIn('Conclusions', a_find)
        self.assertEqual(cell_of(res, 'paper-b', 'material')['canonical'], 'g-c3n4')
        self.assertEqual(cell_of(res, 'paper-b', 'condition_ph')['value'], 5.5)
        self.assertEqual(cell_of(res, 'paper-b', 'condition_time')['value'], 90)
        self.assertEqual(cell_of(res, 'paper-b', 'direction')['canonical'], 'positive')
        self.assertEqual(cell_of(res, 'paper-b', 'baseline')['canonical'], 'bulk g-c3n4')
        b_lim = cell_of(res, 'paper-b', 'limitations')['value']
        self.assertIn('reusability decreases', b_lim)
        self.assertNotIn('material cost is low', b_lim)
        pair = next(p for p in res['comparability']['pairs'] if set(p['docs']) == {'paper-a', 'paper-b'})
        self.assertEqual(pair['status'], 'comparable_with_conditions')
        self.assertEqual(pair['blocking'], [])
        self.assertNotIn('target', pair['soft_divergent'])
        summ = res['comparison_matrix']['summary']
        self.assertEqual((summ['n_cells'], summ['n_reported'], summ['n_unreported']), (42, 36, 6))
        summary = json.loads(r.stdout)
        cur = summary['curation']
        self.assertTrue(cur['what_to_check_first'])
        tvc = {x['source_document_id']: [c['column'] for c in x['cells']] for x in cur['top_cells_to_verify']}
        for doc in ('paper-a', 'paper-b'):
            for col in ('material', 'target', 'value', 'condition_ph', 'condition_time', 'baseline', 'direction'):
                self.assertIn(col, tvc[doc])
        a_cells = next(x['cells'] for x in cur['top_cells_to_verify'] if x['source_document_id'] == 'paper-a')
        a_mat_cell = next(c for c in a_cells if c['column'] == 'material')
        self.assertIn('BiOBr', a_mat_cell['value'])
        self.assertEqual(a_mat_cell['paragraph_id'], 'p1')
        self.assertEqual(a_mat_cell['page'], 1)
        self.assertTrue(a_mat_cell['evidence_id'].startswith('E'))
        self.assertTrue(a_mat_cell['quote'])
        d = run_cli('digest', out / 'result.json')
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)
        self.assertIn('# Digest: realistic-noise-01', d.stdout)
        self.assertIn('## paper-a |', d.stdout)
        self.assertIn('material: BiOBr (canon biobr)', d.stdout)
        self.assertIn('status: success', d.stdout)
        self.assertIn('blocking=[]', d.stdout)
        self.assertIn('unreported (', d.stdout)
        self.assertIn('## Topics', d.stdout)
        digest_md = root / 'digest.md'
        d2 = run_cli('digest', out / 'result.json', '--out', digest_md)
        self.assertEqual(d2.returncode, 0, d2.stdout + d2.stderr)
        self.assertEqual(digest_md.read_text('utf8'), d.stdout)
        d3 = run_cli('digest', '--input', inp)
        self.assertEqual(d3.returncode, 0, d3.stdout + d3.stderr)
        self.assertIn('# Digest: realistic-noise-01', d3.stdout)

    def test_34_py38_syntax_stdlib_imports_stdlib_pdf_and_long_text_split(self):
        import zlib
        root = self.tmp / 'robust'
        root.mkdir(parents=True, exist_ok=True)
        pdf = root / 'fic-flate.pdf'
        content = (b'BT /F1 12 Tf 72 720 Td (In this work, hierarchical BiOBr microspheres were synthesized by a '
                   b'solvothermal method.) Tj 0 -16 Td (The degradation efficiency reached 93.6% within 60 min.) Tj ET')
        comp = zlib.compress(content)
        pdf.write_bytes(b'%PDF-1.4\n1 0 obj\n<< /Length ' + str(len(comp)).encode('ascii') +
                        b' /Filter /FlateDecode >>\nstream\n' + comp + b'\nendstream\nendobj\n%%EOF\n')
        probe = root / 'robust_probe.py'
        probe_src = r'''import ast, json, sys
from pathlib import Path
scripts = Path(sys.argv[1])
allowed = {"sys", "json", "re", "os", "argparse", "hashlib", "pathlib", "decimal", "zlib",
           "shutil", "subprocess", "tempfile"}
local = {"rs_align", "rs_extract", "rs_io", "rs_synth", "rs_verify"}
bad_imports, bad_syntax = [], []
for p in sorted(scripts.glob("*.py")):
    src = p.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src, filename=str(p), feature_version=(3, 8))
    except SyntaxError as exc:
        bad_syntax.append("%s: %s" % (p.name, exc))
        continue
    for node in tree.body:
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".")[0]]
        else:
            continue
        for nm in names:
            if nm not in allowed and nm not in local:
                bad_imports.append("%s: %s" % (p.name, nm))
sys.path.insert(0, str(scripts))
import rs_io
pdf_text = rs_io._pdf_text_stdlib(sys.argv[2])
d1 = rs_io._doc_from_obj({"source_document_id": "long", "title": "T",
    "text": "First paragraph has enough words to stay one block.\n\nSecond paragraph mentions 93.6% removal.\n\nThird paragraph is the conclusion."}, "x")
d2 = rs_io._doc_from_obj({"source_document_id": "paged",
    "text": "Page one first paragraph.\n\nPage one second paragraph.\fPage two first paragraph."}, "x")
d3 = rs_io._doc_from_obj({"document_id": "full",
    "full_text": "Single full text stored under a long-text key."}, "x")
out = {"bad_syntax": bad_syntax, "bad_imports": bad_imports, "pdf_text": pdf_text,
       "split": [p["paragraph_id"] for p in d1["paragraphs"]],
       "split_texts": [p["text"] for p in d1["paragraphs"]],
       "pages": [p.get("page") for p in d2["paragraphs"]],
       "fulltext": [p["text"] for p in d3["paragraphs"]]}
print(json.dumps(out))
'''
        probe.write_text(probe_src, encoding='utf8', newline='\n')
        cp = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(probe), str(SKILL / 'scripts'), str(pdf)],
                            capture_output=True, text=True, encoding='utf8')
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
        out = json.loads(cp.stdout)
        self.assertEqual(out['bad_syntax'], [])
        self.assertEqual(out['bad_imports'], [])
        self.assertIn('hierarchical BiOBr microspheres', out['pdf_text'])
        self.assertIn('93.6% within 60 min', out['pdf_text'])
        self.assertEqual(len(out['split']), 3)
        self.assertIn('93.6% removal', out['split_texts'][1])
        self.assertEqual(out['pages'], [1, 1, 2])
        self.assertEqual(out['fulltext'], ['Single full text stored under a long-text key.'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
