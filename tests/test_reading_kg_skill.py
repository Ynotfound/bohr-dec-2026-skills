"""Self-tests for the reading-kg skill (synthetic demo assets only; no official score implied)."""
import copy
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "reading-kg"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
CORPUS = ASSETS / "demo_corpus"
CLAIMS = ASSETS / "demo_claims.json"
GOLD = ASSETS / "demo_gold.json"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import kg
import kgbaseline
import kgbind
import kgbuild
import kgcorpus
import kgquery
import kgverify

_CACHE = {}


def demo_corpus():
    if "corpus" not in _CACHE:
        _CACHE["corpus"] = kgcorpus.load_corpus(str(CORPUS))
    return _CACHE["corpus"]


def demo_claims():
    return copy.deepcopy(kgcorpus.read_json(CLAIMS))


def demo_gold():
    return copy.deepcopy(kgcorpus.read_json(GOLD))


def demo_graph(corpus=None, claims=None, previous=None):
    return kgbuild.build_graph(corpus or demo_corpus(), claims if claims is not None else demo_claims(), previous=previous)


def write_valid(outdir, graph=None):
    graph = graph if graph is not None else demo_graph()
    files = kgbuild.write_outputs(graph, outdir)
    return graph, files


def rejected_map(graph):
    return {(r.get("claim"), r.get("id")): r.get("reason") for r in graph.get("rejected", [])}


def edge_by_claim(graph, claim_id):
    for e in graph["edges"]:
        if e.get("claim_id") == claim_id or claim_id in (e.get("claim_ids") or []):
            return e
    return None


class TestCorpusAndBinding(unittest.TestCase):
    def test_corpus_structure_hashes_and_acronyms(self):
        corpus = demo_corpus()
        again = kgcorpus.load_corpus(str(CORPUS))
        self.assertEqual(corpus["stats"]["digest"], again["stats"]["digest"])
        self.assertEqual(len(corpus["stats"]["digest"]), 64)
        self.assertEqual(corpus["warnings"], [])
        self.assertEqual(corpus["stats"]["sources"], 2)
        self.assertEqual(corpus["stats"]["paragraphs"], 13)
        self.assertEqual(corpus["stats"]["per_source"], {"S1": 7, "S2": 6})
        roles = {s["source_id"]: s["role"] for s in corpus["sources"]}
        self.assertEqual(roles, {"S1": "primary", "S2": "secondary"})
        self.assertTrue(all(s["hash_match"] is True for s in corpus["sources"]))
        self.assertEqual(len({s["doi"] for s in corpus["sources"]}), 2)
        defs = corpus["acronym_definitions"]
        self.assertEqual({d["acronym"] for d in defs}, {"VX", "SEP"})
        self.assertEqual({d["source_id"] for d in defs if d["acronym"] == "SEP"}, {"S1", "S2"})
        conflicts = corpus["acronym_conflicts"]
        self.assertEqual(len(conflicts), 1)
        c = conflicts[0]
        self.assertEqual(c["acronym"], "VX")
        self.assertEqual(c["sources"], ["S1", "S2"])
        self.assertEqual({e["expansion"] for e in c["expansions"]}, {"Vanadium xerogel", "Vinyl xanthene"})

    def test_hash_mismatch_warning_on_tampered_copy(self):
        with tempfile.TemporaryDirectory() as td:
            dst = Path(td) / "corp"
            shutil.copytree(CORPUS, dst)
            p = dst / "primary-material.json"
            p.write_text(p.read_text(encoding="utf8") + " ", encoding="utf8", newline="\n")
            corpus = kgcorpus.load_corpus(str(dst))
            by_id = {s["source_id"]: s for s in corpus["sources"]}
            self.assertIs(by_id["S1"]["hash_match"], False)
            self.assertIs(by_id["S2"]["hash_match"], True)
            self.assertTrue(any("hash mismatch" in w and "S1" in w for w in corpus["warnings"]))
            self.assertEqual(corpus["stats"]["paragraphs"], 13)

    def test_bind_exact_normalized_and_repair(self):
        view = kgbind.CorpusView(demo_corpus())
        quote = "Vanadium xerogel (VX) electrodes were tested for ammonia oxidation in alkaline electrolyte."
        loc = kgbind.locate_quote(view, "S1", "S1-p01", quote)
        self.assertEqual(loc["status"], "verified")
        self.assertEqual(loc["match"], "exact")
        self.assertEqual(loc["source_quote"], quote)
        self.assertEqual((loc["char_start"], loc["char_end"]), (0, len(quote)))
        lowered = "the vx film on nickel foam reached a tafel slope of 61 mV dec-1 at 25 degrees C in 1.0 M KOH."
        loc2 = kgbind.locate_quote(view, "S2", "S2-p04", lowered)
        self.assertEqual(loc2["status"], "verified")
        self.assertEqual(loc2["match"], "normalized")
        self.assertEqual(loc2["source_quote"], "The VX film on nickel foam reached a Tafel slope of 61 mV dec-1 at 25 degrees C in 1.0 M KOH.")
        self.assertEqual(kgbind.normalize_text("A \u2014 B\u00a0C"), "a - b c")
        wrong_para = "The VX-17 electrode showed a Tafel slope of 78 mV dec-1 at 60 degrees C in 0.5 M KOH."
        loc3 = kgbind.locate_quote(view, "S1", "S1-p03", wrong_para)
        self.assertEqual(loc3["status"], "repaired")
        self.assertEqual(loc3["repaired_from"], "S1-p03")
        self.assertEqual(loc3["paragraph_id"], "S1-p04")
        self.assertEqual(loc3["source_id"], "S1")
        self.assertEqual(loc3["match"], "exact")

    def test_bind_cross_source_is_suggested_not_repaired(self):
        view = kgbind.CorpusView(demo_corpus())
        quote = "Vinyl xanthene (VX) films were tested for ammonia oxidation"
        loc = kgbind.locate_quote(view, "S1", "S1-p01", quote)
        self.assertEqual(loc["status"], "unverified")
        self.assertNotIn("repaired_from", loc)
        self.assertEqual(loc["source_id"], "S1")
        self.assertEqual(loc["paragraph_id"], "S1-p01")
        self.assertEqual(loc["suggested_source"], "S2")
        self.assertEqual(loc["suggested_paragraph"], "S2-p01")
        self.assertIn("quote_in_different_source", loc["diagnostics"])
        bound, ok, _raw = kgbind.bind_evidence(view, {"source_id": "S1", "paragraph_id": "S1-p01", "quote": quote})
        self.assertFalse(ok)
        self.assertEqual(bound["status"], "unverified")
        self.assertEqual(bound["suggested_source"], "S2")

    def test_bind_unverified_diagnostics_and_name_grounding(self):
        view = kgbind.CorpusView(demo_corpus())
        claims = demo_claims()
        fake = next(n for n in claims["nodes"] if n["key"] == "n_fake")
        bound, ok, _raw = kgbind.bind_evidence(view, fake)
        self.assertFalse(ok)
        self.assertEqual(bound["status"], "unverified")
        self.assertTrue(any(d.startswith("quote_not_found") for d in bound["diagnostics"]))
        self.assertEqual(rejected_map(demo_graph())[("node", "n_fake")], "evidence_unverified")
        self.assertEqual(kgbind.name_grounding(view, "VX-17", "S1", "S1-p04", "The VX-17 electrode showed a Tafel slope"), "in_quote")
        self.assertEqual(kgbind.name_grounding(view, "vanadium xerogel", "S1", "S1-p01", ""), "in_paragraph")
        self.assertEqual(kgbind.name_grounding(view, "unobtainium", "S1", "S1-p01", ""), "missing")


class TestGraphBuild(unittest.TestCase):
    def test_demo_graph_structure_and_stats(self):
        graph = demo_graph()
        self.assertEqual(graph['schema'], 'reading-kg/1')
        self.assertEqual(graph['corpus_digest'], demo_corpus()['stats']['digest'])
        self.assertEqual([n['id'] for n in graph['nodes']], ['N%03d' % i for i in range(1, 10)])
        self.assertEqual([e['id'] for e in graph['edges']], ['E%03d' % i for i in range(1, 9)])
        stats = graph['stats']
        expected = {'sources': 2, 'paragraphs': 13, 'node_claims': 17, 'relation_claims': 11, 'nodes': 9, 'mentions': 16, 'edges': 8, 'merges_applied': 9, 'non_merges': 2, 'refused_merges': 2, 'pending_merges': 1, 'rejected_claims': 4, 'cross_paper_candidates': 3, 'queries': 5}
        for key, value in expected.items():
            self.assertEqual(stats[key], value, key)
        self.assertEqual(stats['queries_by_status'], {'ambiguous_ref': 1, 'answered': 4})
        self.assertEqual(sum(len(n['mentions']) for n in graph['nodes']), 16)

    def test_demo_nodes_edges_and_merge_records(self):
        graph = demo_graph()
        nodes = {n['id']: n for n in graph['nodes']}
        self.assertEqual(nodes['N002']['name'], 'vanadium xerogel')
        self.assertEqual(nodes['N002']['sources'], ['S1'])
        self.assertIn('VX', nodes['N002']['aliases'])
        self.assertEqual(nodes['N003']['name'], 'VX-17')
        self.assertEqual(nodes['N004']['name'], 'SEP')
        self.assertEqual(nodes['N004']['sources'], ['S1', 'S2'])
        self.assertEqual(len(nodes['N004']['mentions']), 2)
        self.assertEqual(nodes['N008']['name'], 'VX film')
        self.assertEqual(nodes['N008']['sources'], ['S2'])
        self.assertIn('VX', nodes['N008']['aliases'])
        edges = {e['id']: e for e in graph['edges']}
        node_sources = {nid: set(n['sources']) for nid, n in nodes.items()}
        for e in edges.values():
            self.assertIn(e['source_id'], ('S1', 'S2'))
            self.assertTrue(e['source_id'] in node_sources[e['subject']] or e['source_id'] in node_sources[e['object']])
            self.assertTrue(e['paragraph_id'].startswith(e['source_id'] + '-p'))
            self.assertIsInstance(e['char_start'], int)
            self.assertGreater(e['char_end'], e['char_start'])
            self.assertTrue(e['quote'])
            self.assertEqual(e['flags'], [])
        a = edges['E001']
        self.assertEqual((a['type'], a['subject'], a['object']), ('APPLIES_TO', 'N002', 'N001'))
        self.assertEqual((a['source_id'], a['paragraph_id'], a['match'], a['strength'], a['attribution']), ('S1', 'S1-p01', 'exact', 'direct', 'author'))
        self.assertTrue(a['direction_check'])
        b = edges['E003']
        self.assertEqual((b['type'], b['subject'], b['object']), ('HAS_METRIC', 'N003', 'N005'))
        self.assertIn('78 mV dec-1', b['condition'])
        self.assertEqual(b['condition_evidence']['source_id'], 'S1')
        self.assertEqual(b['condition_evidence']['status'], 'verified')
        c = edges['E005']
        self.assertEqual((c['type'], c['subject'], c['object'], c['attribution'], c['strength']), ('COMPARES_WITH', 'N008', 'N002', 'reported_other', 'reported'))
        d = edges['E006']
        self.assertEqual((d['type'], d['subject'], d['object'], d['match']), ('HAS_METRIC', 'N008', 'N009', 'normalized'))
        self.assertIn('61 mV dec-1', d['condition'])
        f = edges['E007']
        self.assertEqual((f['type'], f['subject'], f['object']), ('OUTPERFORMS', 'N008', 'N002'))
        self.assertIn('1.0 M KOH', f['condition'])
        self.assertEqual(f['condition_evidence']['paragraph_id'], 'S2-p04')
        g = edges['E008']
        self.assertEqual((g['type'], g['subject'], g['object']), ('PREPARED_BY', 'N008', 'N004'))
        self.assertIn('annealing', g['condition'])
        self.assertIn('room-temperature drying', g['condition_evidence']['quote'])
        self.assertEqual((edges['E002']['type'], edges['E002']['subject'], edges['E002']['object']), ('PREPARED_BY', 'N002', 'N004'))
        self.assertEqual((edges['E004']['type'], edges['E004']['subject'], edges['E004']['object']), ('APPLIES_TO', 'N008', 'N007'))
        merges = {m['id']: m for m in graph['merges']}
        for mid in ('M1', 'M2', 'M3', 'M4', 'M5', 'M6'):
            self.assertIn(mid, merges)
            self.assertEqual(merges[mid]['status'], 'applied')
        self.assertEqual(merges['M6']['node_ids'], ['N004'])
        self.assertTrue(any(mid.startswith('AUTO-N') for mid in merges))
        refused = {m['id']: m['reason'] for m in graph['refused_merges']}
        self.assertEqual(refused, {'M7': 'merge_basis_not_evidence', 'M8': 'type_mismatch'})
        pending = {m['id']: m for m in graph['pending_merges']}
        self.assertEqual(list(pending), ['M9'])
        self.assertEqual(pending['M9']['node_ids'], ['N001', 'N007'])
        non = {m['id']: m for m in graph['non_merges']}
        self.assertEqual(set(non), {'NR1', 'AUTO-ACR-VX'})
        self.assertEqual(non['NR1']['kind'], 'keep_separate')
        self.assertEqual(non['NR1']['node_ids'], ['N005', 'N009'])
        self.assertEqual(non['AUTO-ACR-VX']['kind'], 'acronym_conflict')
        self.assertEqual(non['AUTO-ACR-VX']['node_ids'], ['N002', 'N008'])

    def test_demo_rejections_undetermined_and_candidates(self):
        graph = demo_graph()
        self.assertEqual(rejected_map(graph), {
            ('node', 'n_fake'): 'evidence_unverified',
            ('relation', 'r_bad_attr'): 'unsupported_attribution',
            ('relation', 'r_self'): 'self_loop_after_merge',
            ('relation', 'r_dangling'): 'dangling_ref',
        })
        ne = {item['id']: item for item in graph['not_established']}
        self.assertEqual(set(ne), {'NE1', 'NE2'})
        self.assertEqual((ne['NE1']['a'], ne['NE1']['b'], ne['NE1']['evidence_status']), ('N006', 'N005', 'verified'))
        self.assertEqual((ne['NE2']['a'], ne['NE2']['b'], ne['NE2']['evidence_status']), ('N008', 'N002', 'verified'))
        cpc = {item['identity']: item for item in graph['cross_paper_candidates']}
        self.assertEqual(set(cpc), {'ammonia oxidation', 'tafel slope', 'vx'})
        self.assertEqual(cpc['vx']['name'], 'VX')
        self.assertEqual(cpc['vx']['node_ids'], ['N002', 'N008'])
        self.assertEqual(cpc['vx']['sources'], ['S1', 'S2'])
        self.assertEqual(cpc['vx']['status'], 'not_merged_by_default')
        self.assertEqual(cpc['tafel slope']['node_ids'], ['N005', 'N009'])
        self.assertEqual(cpc['ammonia oxidation']['node_ids'], ['N001', 'N007'])

    def test_merge_guard_evidence_mismatch(self):
        claims = demo_claims()
        claims['merges'].append({'id': 'M10', 'members': ['n_sep1', 'n_sep2'], 'decision': 'merge', 'basis_kind': 'cross_reference', 'basis': 'test basis', 'qualified': True, 'source_id': 'S1', 'paragraph_id': 'S1-p04', 'quote': 'The slope stayed near 80 mV dec-1 after 500 cycles.'})
        graph = demo_graph(claims=claims)
        refused = {m['id']: m['reason'] for m in graph['refused_merges']}
        self.assertEqual(refused.get('M10'), 'merge_evidence_mismatch')
        self.assertEqual(graph['stats']['merges_applied'], 9)
        self.assertEqual([m['id'] for m in graph['pending_merges']], ['M9'])

    def test_merge_guard_keep_separate_and_metadata_identifier(self):
        claims = demo_claims()
        claims['merges'].append({'id': 'M10', 'members': ['n_tafel1', 'n_tafel2'], 'decision': 'merge', 'basis_kind': 'cross_reference', 'basis': 'same metric across papers', 'qualified': True, 'source_id': 'S1', 'paragraph_id': 'S1-p04', 'quote': 'The VX-17 electrode showed a Tafel slope of 78 mV dec-1 at 60 degrees C in 0.5 M KOH.'})
        claims['merges'].append({'id': 'M11', 'members': ['n_nh3_1', 'n_nh3_2'], 'decision': 'merge', 'basis_kind': 'metadata_identifier', 'basis': 'assumed shared DOI', 'qualified': True})
        graph = demo_graph(claims=claims)
        refused = {m['id']: m['reason'] for m in graph['refused_merges']}
        self.assertEqual(refused.get('M10'), 'conflicts_with_keep_separate')
        self.assertEqual(refused.get('M11'), 'metadata_identifier_not_shared')
        self.assertEqual(graph['stats']['nodes'], 9)

    def test_merge_unqualified_pending_then_qualified_applied(self):
        claims = demo_claims()
        merge = {'id': 'M10', 'members': ['n_nh3_1', 'n_nh3_2'], 'decision': 'merge', 'basis_kind': 'cross_reference', 'basis': 'test shared task', 'qualified': False, 'source_id': 'S2', 'paragraph_id': 'S2-p01', 'quote': 'Vinyl xanthene (VX) films were tested for ammonia oxidation in alkaline electrolyte.'}
        claims['merges'].append(dict(merge))
        g1 = demo_graph(claims=claims)
        pending = {m['id']: m for m in g1['pending_merges']}
        self.assertEqual(set(pending), {'M9', 'M10'})
        self.assertEqual(pending['M10']['reason'], 'awaiting_qualification')
        self.assertEqual(g1['stats']['nodes'], 9)
        claims['merges'][-1]['qualified'] = True
        g2 = demo_graph(claims=claims)
        self.assertEqual([m['id'] for m in g2['pending_merges']], ['M9'])
        self.assertEqual(g2['stats']['nodes'], 8)
        nodes = {n['id']: n for n in g2['nodes']}
        self.assertEqual(sorted(nodes), ['N%03d' % i for i in range(1, 9)])
        self.assertEqual(nodes['N001']['sources'], ['S1', 'S2'])
        self.assertEqual(len(nodes['N001']['mentions']), 2)
        self.assertEqual(nodes['N001']['name'], 'ammonia oxidation')
        self.assertEqual(nodes['N007']['name'], 'VX film')
        self.assertEqual(nodes['N008']['name'], 'Tafel slope')
        m10 = next(m for m in g2['merges'] if m['id'] == 'M10')
        self.assertEqual(m10['node_ids'], ['N001'])
        edge4 = next(e for e in g2['edges'] if e['claim_id'] == 'r6')
        self.assertEqual((edge4['id'], edge4['subject'], edge4['object'], edge4['source_id']), ('E004', 'N007', 'N001', 'S2'))
        self.assertEqual(g2['stats']['edges'], 8)
        self.assertEqual({c['identity'] for c in g2['cross_paper_candidates']}, {'tafel slope', 'vx'})

    def test_relation_guards_cue_hedge_and_condition_flags(self):
        claims = demo_claims()
        claims['relations'].append({'id': 'r_cue', 'type': 'SUPPORTS', 'source': 'n_vxfilm', 'target': 'n_vxgel', 'source_id': 'S2', 'paragraph_id': 'S2-p05', 'quote': 'The lower Tafel slope may reflect the higher surface area of the film.', 'attribution': 'author'})
        claims['relations'].append({'id': 'r_cond', 'type': 'COMPARES_WITH', 'source': 'n_vxfilm', 'target': 'n_vxgel', 'source_id': 'S2', 'paragraph_id': 'S2-p04', 'quote': 'Under these conditions, the VX film outperformed the vanadium xerogel benchmark, which was measured at 60 degrees C.', 'attribution': 'author', 'condition': 'in 1.0 M KOH', 'condition_evidence': {'source_id': 'S2', 'paragraph_id': 'S2-p04', 'quote': 'this phrase is absent from S2-p04 text'}})
        claims['relations'].append({'id': 'r_bad_type', 'type': 'CAUSES', 'source': 'n_vxfilm', 'target': 'n_vxgel', 'source_id': 'S2', 'paragraph_id': 'S2-p05', 'quote': 'The lower Tafel slope may reflect the higher surface area of the film.'})
        graph = demo_graph(claims=claims)
        cue = edge_by_claim(graph, 'r_cue')
        self.assertIsNotNone(cue)
        self.assertEqual(cue['strength'], 'hedged')
        self.assertEqual(cue['attribution'], 'author')
        self.assertIn('cue_not_found', cue['flags'])
        cond = edge_by_claim(graph, 'r_cond')
        self.assertIsNotNone(cond)
        self.assertIn('condition_evidence_unverified', cond['flags'])
        self.assertNotIn('cue_not_found', cond['flags'])
        self.assertEqual(rejected_map(graph).get(('relation', 'r_bad_type')), 'unknown_relation_type')


class TestQueries(unittest.TestCase):
    def test_demo_queries_neighbors_and_cross_paper(self):
        graph = demo_graph()
        by_id = {q['id']: q for q in graph['queries']}
        self.assertEqual(list(by_id), ['Q1', 'Q2', 'Q3', 'Q4', 'Q5'])
        self.assertEqual([by_id[q]['status'] for q in by_id], ['answered', 'ambiguous_ref', 'answered', 'answered', 'answered'])
        q1 = by_id['Q1']
        self.assertEqual((q1['result']['node'], q1['result']['node_name']), ('N004', 'SEP'))
        rows = q1['result']['edges']
        self.assertEqual({r['edge'] for r in rows}, {'E002', 'E008'})
        self.assertEqual({r['neighbor'] for r in rows}, {'N002', 'N008'})
        self.assertEqual({r['type'] for r in rows}, {'PREPARED_BY'})
        self.assertEqual({r['direction'] for r in rows}, {'in'})
        self.assertEqual({r['source_id'] for r in rows}, {'S1', 'S2'})
        self.assertEqual(len(q1['evidence']), 2)
        q2 = by_id['Q2']
        self.assertEqual(q2['ask'], 'Does the abbreviation VX resolve to a single cross-paper entity?')
        cands = q2['result']['matched_nodes']
        self.assertEqual({c['node'] for c in cands}, {'N002', 'N008'})
        self.assertEqual({c['name'] for c in cands}, {'vanadium xerogel', 'VX film'})
        expect_src = {'N002': 'S1', 'N008': 'S2'}
        for c in cands:
            self.assertFalse(c['cross_paper'])
            self.assertEqual(len(c['sources']), 1)
            self.assertEqual(c['sources'][0]['source_id'], expect_src[c['node']])
            self.assertEqual(len(c['distinct_works']), 1)
            self.assertTrue(c['sources'][0]['doi'].startswith('10.5555/synth.rk.2026.'))
            self.assertTrue(c['sources'][0]['title'])
            self.assertTrue(c['sources'][0]['mentions'])
        self.assertTrue(any(u.get('kind') == 'ambiguous_name_across_nodes' for u in q2['undetermined']))

    def test_demo_queries_search_undetermined_and_evidence(self):
        graph = demo_graph()
        by_id = {q['id']: q for q in graph['queries']}
        q3 = by_id['Q3']
        self.assertEqual(q3['result']['nodes'], [])
        self.assertEqual({e['edge'] for e in q3['result']['edges']}, {'E003', 'E005', 'E006'})
        self.assertEqual({e['source_id'] for e in q3['result']['edges']}, {'S1', 'S2'})
        self.assertTrue(q3['evidence'])
        q4 = by_id['Q4']
        res = q4['result']
        self.assertEqual({x['id'] for x in res['not_established']}, {'NE1', 'NE2'})
        self.assertEqual({x['id'] for x in res['pending_merges']}, {'M9'})
        self.assertEqual({x['identity'] for x in res['cross_paper_candidates']}, {'ammonia oxidation', 'tafel slope', 'vx'})
        self.assertEqual(len(q4['evidence']), 2)
        q5 = by_id['Q5']
        self.assertEqual(q5['result']['kind'], 'edge')
        self.assertEqual(q5['result']['record']['id'], 'E007')
        self.assertEqual(q5['result']['record']['condition_evidence']['paragraph_id'], 'S2-p04')
        self.assertEqual(len(q5['evidence']), 2)
        for ev in q5['evidence']:
            self.assertEqual(ev['source_id'], 'S2')
            self.assertEqual(ev['paragraph_id'], 'S2-p04')
            self.assertTrue(ev.get('quote'))

    def test_query_runtime_ambiguous_no_result_and_error(self):
        graph = demo_graph()
        specs = [
            {'id': 'T1', 'ask': 'ambiguous name', 'type': 'neighbors', 'params': {'node': 'Tafel slope'}},
            {'id': 'T2', 'ask': 'no hits', 'type': 'search', 'params': {'text': 'zzzznotfound'}},
            {'id': 'T3', 'ask': 'bad type', 'type': 'bogus', 'params': {}},
            {'id': 'T4', 'ask': 'path', 'type': 'path', 'params': {'from': 'N002', 'to': 'N004'}},
            {'id': 'T5', 'ask': 'sources', 'type': 'sources', 'params': {}},
            {'id': 'T6', 'ask': 'conflicts', 'type': 'conflicts', 'params': {}},
        ]
        res = {r['id']: r for r in kgquery.run_queries(graph, specs)}
        t1 = res['T1']
        self.assertEqual(t1['status'], 'ambiguous_ref')
        self.assertEqual({c['node'] for c in t1['result']['candidates']}, {'N005', 'N009'})
        self.assertEqual(res['T2']['status'], 'no_result')
        t3 = res['T3']
        self.assertEqual(t3['status'], 'error')
        self.assertTrue(t3['notes'])
        t4 = res['T4']
        self.assertEqual(t4['status'], 'answered')
        self.assertIn('E002', json.dumps(t4['result']))
        t5 = res['T5']
        self.assertEqual(t5['status'], 'answered')
        self.assertEqual({s['source_id'] for s in t5['result']['sources']}, {'S1', 'S2'})
        t6 = res['T6']
        self.assertEqual(t6['status'], 'answered')
        self.assertEqual(set(t6['result']), {'non_merges', 'refused_merges', 'pending_merges', 'acronym_conflicts', 'source_conflicts'})


class TestOutputsAndVerify(unittest.TestCase):
    def test_write_outputs_utf8_and_verify_ok(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'out'
            graph, files = write_valid(out)
            self.assertEqual(set(files), {'graph.json', 'queries.json', 'nodes.csv', 'edges.csv', 'report.md'})
            for name in files:
                raw = (out / name).read_bytes()
                self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), name)
                text = raw.decode('utf8')
                self.assertTrue(text.endswith('\n'), name)
                self.assertNotIn('\r\n', text, name)
                self.assertEqual(files[name], len(raw))
            self.assertEqual(json.loads((out / 'graph.json').read_text(encoding='utf8')), graph)
            qdoc = json.loads((out / 'queries.json').read_text(encoding='utf8'))
            self.assertEqual(qdoc['schema'], 'reading-kg-queries/1')
            self.assertEqual(len(qdoc['queries']), 5)
            with open(out / 'nodes.csv', 'r', encoding='utf8', newline='') as fh:
                node_rows = list(csv.DictReader(fh))
            self.assertEqual([r['id'] for r in node_rows], ['N%03d' % i for i in range(1, 10)])
            self.assertIn('first_source', node_rows[0])
            with open(out / 'edges.csv', 'r', encoding='utf8', newline='') as fh:
                edge_rows = list(csv.DictReader(fh))
            self.assertEqual([r['id'] for r in edge_rows], ['E%03d' % i for i in range(1, 9)])
            self.assertEqual(edge_rows[0]['quote'], graph['edges'][0]['quote'])
            report = (out / 'report.md').read_text(encoding='utf8')
            for heading in ('## Sources', '## Nodes', '## Edges', '## Queries', '## Limitations'):
                self.assertIn(heading, report)
            self.assertIn('E007', report)
            ver = kgverify.verify_directory(out, corpus_dir=str(CORPUS), claims_path=str(CLAIMS))
            self.assertTrue(ver['ok'], ver['errors'])
            self.assertEqual(ver['errors'], [])
            self.assertEqual(ver['warnings'], [])
            self.assertTrue(ver['checks']['rebuild_identical'])
            self.assertEqual(ver['checks']['structure']['nodes'], 9)
            self.assertEqual(ver['checks']['structure']['edges'], 8)
            self.assertEqual(ver['checks']['rebind'], {'mentions': 16, 'edges': 8, 'repaired': 0})
            self.assertEqual(ver['summary']['executed_queries'], 5)

    def test_verify_detects_tampering_and_missing_files(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / 'base'
            write_valid(base)

            def fresh_copy(name):
                dst = Path(td) / name
                shutil.copytree(base, dst)
                return dst

            d1 = fresh_copy('t_quote')
            g = json.loads((d1 / 'graph.json').read_text(encoding='utf8'))
            g['edges'][0]['quote'] = 'this sentence does not occur anywhere in the corpus'
            (d1 / 'graph.json').write_text(kgbuild.dumps_json(g), encoding='utf8', newline='\n')
            v1 = kgverify.verify_directory(d1, corpus_dir=str(CORPUS), claims_path=str(CLAIMS))
            self.assertFalse(v1['ok'])
            self.assertTrue(any('edge_quote_unverified: E001' in e for e in v1['errors']), v1['errors'])
            self.assertTrue(any('rebuild_mismatch' in e for e in v1['errors']), v1['errors'])
            d2 = fresh_copy('t_csv')
            lines = (d2 / 'nodes.csv').read_text(encoding='utf8').splitlines()
            (d2 / 'nodes.csv').write_text('\n'.join(lines[:-1]) + '\n', encoding='utf8', newline='\n')
            v2 = kgverify.verify_directory(d2, corpus_dir=str(CORPUS))
            self.assertFalse(v2['ok'])
            self.assertTrue(any(e.startswith('nodes_csv_mismatch') for e in v2['errors']), v2['errors'])
            d3 = fresh_copy('t_missing')
            (d3 / 'report.md').unlink()
            v3 = kgverify.verify_directory(d3)
            self.assertFalse(v3['ok'])
            self.assertEqual(v3['errors'], ['missing_file: report.md'])

    def test_verify_flags_too_few_queries_and_queries_json_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            claims = demo_claims()
            claims['queries'] = claims['queries'][:2] + [{'id': 'Qx', 'ask': 'unknown type', 'type': 'bogus', 'params': {}}]
            g = demo_graph(claims=claims)
            self.assertEqual(g['stats']['queries_by_status'], {'ambiguous_ref': 1, 'answered': 1, 'error': 1})
            out1 = Path(td) / 'few'
            kgbuild.write_outputs(g, out1)
            v1 = kgverify.verify_directory(out1, corpus_dir=str(CORPUS))
            self.assertFalse(v1['ok'])
            self.assertTrue(any(e.startswith('queries_minimum') for e in v1['errors']), v1['errors'])
            out2 = Path(td) / 'mismatch'
            write_valid(out2)
            qdoc = json.loads((out2 / 'queries.json').read_text(encoding='utf8'))
            qdoc['queries'][0]['status'] = 'no_result'
            (out2 / 'queries.json').write_text(kgbuild.dumps_json(qdoc), encoding='utf8', newline='\n')
            v2 = kgverify.verify_directory(out2, corpus_dir=str(CORPUS))
            self.assertFalse(v2['ok'])
            self.assertEqual(v2['errors'], ['queries_json_mismatch: queries.json differs from graph.json queries'])

    def test_emit_result_contract_fields_and_unmapped(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'out'
            write_valid(out)
            case = {'id': 'case-abc-123', 'output_contract': ['nodes', 'edges', 'queries', 'evidence', 'custom_metric']}
            case_path = Path(td) / 'case.json'
            case_path.write_text(json.dumps(case), encoding='utf8', newline='\n')
            res = kgverify.emit_result(out, case_path, dest=out / 'result.json')
            self.assertEqual(res['case_id'], 'case-abc-123')
            self.assertEqual(res['status'], 'completed')
            self.assertEqual(res['unmapped'], ['custom_metric'])
            result = json.loads(Path(res['dest']).read_text(encoding='utf8'))
            for field in kgverify.CORE_FIELDS:
                self.assertIn(field, result)
            self.assertEqual(result['case_id'], 'case-abc-123')
            self.assertEqual(result['status'], 'completed')
            self.assertIsNone(result['custom_metric'])
            self.assertEqual(result['_contract']['unmapped'], ['custom_metric'])
            self.assertEqual(len(result['nodes']), 9)
            self.assertEqual(len(result['edges']), 8)
            self.assertEqual(len(result['queries']), 5)
            self.assertTrue(result['evidence'])
            self.assertTrue(all(item['id'].startswith('EV') for item in result['evidence']))
            self.assertEqual(result['stats']['nodes'], 9)
            case2 = {'slug': 'reading-kg-demo-synthetic', 'output_contract': {'summary': 'stats', 'topic': 'topic', 'weird_field': 'x'}}
            case2_path = Path(td) / 'case2.json'
            case2_path.write_text(json.dumps(case2), encoding='utf8', newline='\n')
            res2 = kgverify.emit_result(out, case2_path, dest=out / 'result2.json')
            self.assertEqual(res2['case_id'], 'reading-kg-demo-synthetic')
            self.assertEqual(res2['unmapped'], ['weird_field'])
            result2 = json.loads((out / 'result2.json').read_text(encoding='utf8'))
            self.assertIsNotNone(result2['summary'])
            self.assertIsNotNone(result2['topic'])
            self.assertIsNone(result2['weird_field'])


class TestBaselineAndCompare(unittest.TestCase):
    def test_naive_baseline_and_compare_metrics(self):
        corpus = demo_corpus()
        claims = demo_claims()
        gold = demo_gold()
        graph = demo_graph(corpus, claims)
        naive = kgbaseline.naive_build(corpus, claims)
        self.assertEqual(naive['schema'], 'reading-kg-naive/1')
        self.assertEqual(len(naive['nodes']), 10)
        self.assertEqual(len(naive['edges']), 69)
        self.assertEqual(naive['stats']['claim_edges'], 10)
        self.assertEqual(naive['stats']['cooccurrence_edges'], 59)
        self.assertIs(naive['stats']['naive'], True)
        hp = kgbaseline.score_graph(graph, gold, corpus)
        hn = kgbaseline.score_graph(naive, gold, corpus)
        self.assertEqual((hp['entity_precision'], hp['entity_recall'], hp['entity_f1']), (1.0, 1.0, 1.0))
        self.assertEqual((hp['duplicate_nodes'], hp['wrong_merges'], hp['spurious_nodes']), (0, 0, 0))
        self.assertEqual((hp['relation_precision'], hp['relation_recall'], hp['relation_f1']), (1.0, 1.0, 1.0))
        self.assertEqual((hp['spurious_edges'], hp['wrong_source_edges'], hp['full_paragraph_quotes']), (0, 0, 0))
        self.assertEqual((hp['mentions_total'], hp['mentions_grounded']), (16, 16))
        self.assertEqual((hp['query_status_matches'], hp['query_fact_precision'], hp['query_facts_recall']), (5, 1.0, 1.0))
        self.assertEqual((hn['entity_precision'], hn['entity_recall'], hn['entity_f1']), (0.9, 0.7778, 0.8344))
        self.assertEqual((hn['duplicate_nodes'], hn['wrong_merges'], hn['spurious_nodes']), (2, 3, 1))
        self.assertEqual((hn['relation_precision'], hn['relation_recall'], hn['relation_f1']), (0.087, 0.75, 0.1558))
        self.assertEqual((hn['spurious_edges'], hn['wrong_source_edges'], hn['full_paragraph_quotes']), (63, 0, 59))
        self.assertEqual((hn['mentions_total'], hn['mentions_grounded']), (17, 15))
        self.assertEqual((hn['query_status_matches'], hn['query_fact_precision'], hn['query_facts_recall']), (4, 0.5933, 0.6333))
        self.assertEqual(hp['queries']['Q2']['status'], 'ambiguous_ref')
        self.assertEqual(hn['queries']['Q2']['status'], 'answered')
        with tempfile.TemporaryDirectory() as td:
            doc = kgbaseline.compare(graph, naive, gold, corpus, outdir=td)
            self.assertEqual(doc['schema'], 'reading-kg-compare/1')
            self.assertEqual(doc['table']['entity_f1']['pipeline'], 1.0)
            self.assertEqual(doc['table']['entity_f1']['naive'], 0.8344)
            self.assertEqual(doc['table']['relation_f1']['naive'], 0.1558)
            self.assertTrue((Path(td) / 'compare.json').is_file())
            md = (Path(td) / 'compare.md').read_text(encoding='utf8')
            self.assertIn('naive', md.lower())
            self.assertIn('entity F1', md)


class TestCliAndErrors(unittest.TestCase):
    def test_cli_demo_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'demo'
            r = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'kg.py'), 'demo', '--out', str(out)], cwd=str(ROOT), capture_output=True, text=True, encoding='utf8', errors='replace')
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            data = json.loads(r.stdout)
            self.assertTrue(data['verify_ok'])
            self.assertEqual(data['verify_errors'], [])
            self.assertEqual(data['verify_warnings'], [])
            self.assertEqual(data['result']['case_id'], 'reading-kg-demo-synthetic')
            self.assertEqual(data['result']['unmapped'], [])
            self.assertEqual((data['stats']['nodes'], data['stats']['edges'], data['stats']['queries']), (9, 8, 5))
            expect = {'graph.json', 'queries.json', 'nodes.csv', 'edges.csv', 'report.md', 'result.json', 'compare.json', 'compare.md', 'case.json'}
            self.assertTrue(expect.issubset({p.name for p in out.iterdir()}))
            result = json.loads((out / 'result.json').read_text(encoding='utf8'))
            self.assertEqual(result['case_id'], 'reading-kg-demo-synthetic')
            self.assertEqual(result['status'], 'completed')
            self.assertFalse((SCRIPTS / '__pycache__').exists())

    def test_bad_inputs_readable_diagnostics(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with self.assertRaises(kgcorpus.CorpusError):
                kgcorpus.load_corpus(str(tmp / 'missing_dir'))
            bad = tmp / 'bad'
            bad.mkdir()
            (bad / 'corpus-manifest.json').write_text('{oops', encoding='utf8', newline='\n')
            with self.assertRaises(kgcorpus.CorpusError) as ctx:
                kgcorpus.load_corpus(str(bad))
            msg = str(ctx.exception)
            self.assertIn('corpus-manifest.json', msg)
            self.assertIn('invalid JSON', msg)
            empty = tmp / 'empty'
            empty.mkdir()
            with self.assertRaises(kgcorpus.CorpusError):
                kgcorpus.load_corpus(str(empty))
            with self.assertRaises(ValueError) as ctx2:
                kgbuild.build_graph(demo_corpus(), {'nodes': []})
            self.assertIn('claims.nodes', str(ctx2.exception))
            r = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'kg.py'), 'inspect', '--corpus', str(bad)], cwd=str(ROOT), capture_output=True, text=True, encoding='utf8', errors='replace')
            self.assertEqual(r.returncode, 2)
            self.assertIn('reading-kg error:', r.stderr)
            r2 = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'kg.py'), 'verify', '--out', str(tmp / 'no_such_out')], cwd=str(ROOT), capture_output=True, text=True, encoding='utf8', errors='replace')
            self.assertEqual(r2.returncode, 1)
            v = json.loads(r2.stdout)
            self.assertFalse(v['ok'])
            self.assertTrue(any(e.startswith('missing_file') for e in v['errors']))


class TestDeterminismAndIncremental(unittest.TestCase):
    def test_determinism_byte_identical(self):
        ga = demo_graph()
        gb = demo_graph()
        self.assertEqual(kgbuild.dumps_json(ga), kgbuild.dumps_json(gb))
        na = kgbaseline.naive_build(demo_corpus(), demo_claims())
        nb = kgbaseline.naive_build(demo_corpus(), demo_claims())
        self.assertEqual(kgbuild.dumps_json(na), kgbuild.dumps_json(nb))
        with tempfile.TemporaryDirectory() as td:
            oa = Path(td) / 'a'
            ob = Path(td) / 'b'
            fa = kgbuild.write_outputs(ga, oa)
            fb = kgbuild.write_outputs(gb, ob)
            self.assertEqual(fa, fb)
            for name in fa:
                self.assertEqual((oa / name).read_bytes(), (ob / name).read_bytes(), name)

    def test_incremental_update_preserves_ids(self):
        corpus = demo_corpus()
        prev = demo_graph(corpus)
        claims = demo_claims()
        claims['nodes'].append({'key': 'n_nickel', 'name': 'nickel wire', 'type': 'material', 'source_id': 'S1', 'paragraph_id': 'S1-p03', 'quote': 'The resulting VX-17 electrode was mounted on a nickel wire.'})
        g2 = demo_graph(corpus, claims, previous=prev)
        self.assertEqual([n['id'] for n in g2['nodes']], ['N%03d' % i for i in range(1, 11)])
        self.assertEqual([n['name'] for n in g2['nodes']][:9], [n['name'] for n in prev['nodes']])
        self.assertEqual(g2['nodes'][9]['name'], 'nickel wire')
        self.assertEqual([e['id'] for e in g2['edges']], ['E%03d' % i for i in range(1, 9)])
        self.assertEqual([(e['id'], e['claim_id']) for e in g2['edges']], [(e['id'], e['claim_id']) for e in prev['edges']])
        upd = g2['update']
        self.assertEqual((upd['previous_nodes'], upd['previous_edges']), (9, 8))
        self.assertEqual(upd['nodes_added'], ['N010'])
        self.assertEqual(upd['nodes_retired'], {})
        self.assertEqual(upd['nodes_dropped'], [])
        self.assertEqual(upd['edges_added'], [])
        self.assertEqual(upd['edges_dropped'], [])
        self.assertEqual((upd['nodes_kept'], upd['edges_kept']), (9, 8))
        self.assertEqual(g2['stats']['edges'], 8)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'out'
            kgbuild.write_outputs(g2, out)
            ver = kgverify.verify_directory(out, corpus_dir=str(CORPUS), claims_path=str(CLAIMS))
            self.assertTrue(ver['ok'], ver['errors'])
            self.assertNotIn('rebuild_identical', ver['checks'])
            self.assertEqual(ver['checks']['structure']['nodes'], 10)


class TestRobustnessAndHonesty(unittest.TestCase):
    @staticmethod
    def _xml(items):
        from xml.sax.saxutils import escape
        body = ''.join('<p id="%s">%s</p>' % (pid, escape(txt)) for pid, txt in items)
        return '<?xml version="1.0" encoding="utf-8"?><article><body><sec>' + body + '</sec></body></article>'

    def test_auxiliary_publisher_xml_cross_check_not_a_source(self):
        base = kgcorpus.load_corpus(str(CORPUS))
        s2 = [p for p in base["paragraphs"] if p["source_id"] == "S2"]
        with tempfile.TemporaryDirectory() as td:
            d1 = Path(td) / "novel"
            shutil.copytree(CORPUS, d1)
            (d1 / "secondary-publisher.xml").write_text(self._xml([
                ("pub-p1", "Publisher copy mentioning Vinyl xanthene (VX) and nothing else."),
                ("pub-p2", "Second publisher paragraph that is not in the index."),
            ]), encoding="utf8", newline="\n")
            c1 = kgcorpus.load_corpus(str(d1))
            self.assertEqual([s["source_id"] for s in c1["sources"]], ["S1", "S2"])
            self.assertEqual(c1["stats"]["paragraphs"], 13)
            self.assertEqual(c1["stats"]["per_source"], {"S1": 7, "S2": 6})
            aux = c1["files"]["auxiliary"]
            self.assertEqual(len(aux), 1)
            self.assertEqual((aux[0]["role"], aux[0]["source_id"]), ("auxiliary_xml", "S2"))
            self.assertEqual((aux[0]["matched_paragraphs"], aux[0]["paragraphs_in_file"]), (0, 2))
            self.assertTrue(any("auxiliary XML" in w for w in c1["warnings"]))

            d2 = Path(td) / "exact"
            shutil.copytree(CORPUS, d2)
            (d2 / "secondary-publisher.xml").write_text(self._xml([(p["paragraph_id"], p["text"]) for p in s2[:3]]), encoding="utf8", newline="\n")
            c2 = kgcorpus.load_corpus(str(d2))
            aux2 = c2["files"]["auxiliary"][0]
            self.assertEqual((aux2["matched_paragraphs"], aux2["paragraphs_in_file"], aux2["text_mismatch_count"]), (3, 3, 0))
            self.assertEqual(c2["warnings"], [])
            self.assertEqual(c2["stats"]["paragraphs"], 13)

            d3 = Path(td) / "edited"
            shutil.copytree(CORPUS, d3)
            (d3 / "secondary-publisher.xml").write_text(self._xml([(p["paragraph_id"], p["text"][:-4] + "DIFF") for p in s2[:2]]), encoding="utf8", newline="\n")
            c3 = kgcorpus.load_corpus(str(d3))
            aux3 = c3["files"]["auxiliary"][0]
            self.assertEqual((aux3["matched_paragraphs"], aux3["text_mismatch_count"]), (2, 2))
            self.assertTrue(any("text variant" in w for w in c3["warnings"]))
            self.assertEqual([p["text"] for p in c3["paragraphs"] if p["source_id"] == "S2"], [p["text"] for p in s2])

    def test_auxiliary_xml_adopted_only_when_no_other_text(self):
        base = kgcorpus.load_corpus(str(CORPUS))
        s2 = [p for p in base["paragraphs"] if p["source_id"] == "S2"]
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "stripped"
            shutil.copytree(CORPUS, d)
            (d / "secondary-material.json").write_text(json.dumps({"source_id": "S2", "paragraphs": []}), encoding="utf8", newline="\n")
            (d / "secondary-publisher.xml").write_text(self._xml([(p["paragraph_id"], p["text"]) for p in s2[:2]]), encoding="utf8", newline="\n")
            c = kgcorpus.load_corpus(str(d))
            self.assertEqual([s["source_id"] for s in c["sources"]], ["S1", "S2"])
            got = [(p["paragraph_id"], p["origin"]) for p in c["paragraphs"] if p["source_id"] == "S2"]
            self.assertEqual(got, [("S2-p01", "secondary-publisher.xml"), ("S2-p02", "secondary-publisher.xml")])
            self.assertTrue(any(f.get("role") == "adopted_xml" for f in c["files"]["papers"]))
            self.assertTrue(any("adopted as paragraph text" in w for w in c["warnings"]))

    def test_relaxed_manifest_material_and_paper_json_shapes(self):
        import hashlib
        base = kgcorpus.load_corpus(str(CORPUS))
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)

            def paras(sid):
                return [{"pid": p["paragraph_id"], "section": p["section"], "text": p["text"]} for p in base["paragraphs"] if p["source_id"] == sid]

            p1 = d / "paper_one.json"
            p2 = d / "paper_two.json"
            p1.write_text(json.dumps({"paper_id": "S1", "data": {"article": {"paragraphs": {x["pid"]: {"section": x["section"], "text": x["text"]} for x in paras("S1")}}}}), encoding="utf8", newline="\n")
            p2.write_text(json.dumps({"paper_id": "S2", "article": {"paragraphs": [{"id": x["pid"], "section": x["section"], "content": x["text"]} for x in paras("S2")]}}), encoding="utf8", newline="\n")
            h1 = hashlib.sha256(p1.read_bytes()).hexdigest()
            h2 = hashlib.sha256(p2.read_bytes()).hexdigest()
            manifest = {"documents": {
                "S1": {"role": "primary", "metadata": {"doi": "10.5555/shape.a", "title": "Paper One", "authors": ["A. One"], "license": "CC-BY"}, "files": [{"name": "paper_one.json", "sha256": h1}]},
                "S2": {"role": "secondary", "metadata": {"doi": "10.5555/shape.b", "title": "Paper Two", "authors": ["B. Two"], "license": "CC-BY"}, "files": [{"name": "paper_two.json", "sha256": h2}]},
            }}
            (d / "corpus-manifest.json").write_text(json.dumps(manifest), encoding="utf8", newline="\n")
            (d / "material.json").write_text(json.dumps({"paragraphs": {"S1": [x["pid"] for x in paras("S1")], "S2": [x["pid"] for x in paras("S2")]}}), encoding="utf8", newline="\n")
            c = kgcorpus.load_corpus(str(d))
            self.assertEqual([(s["source_id"], s["role"], s["doi"], s["title"], s["authors"], s["hash_match"]) for s in c["sources"]], [
                ("S1", "primary", "10.5555/shape.a", "Paper One", ["A. One"], True),
                ("S2", "secondary", "10.5555/shape.b", "Paper Two", ["B. Two"], True),
            ])
            self.assertEqual(c["warnings"], [])
            self.assertEqual(c["stats"]["paragraphs"], 13)
            self.assertEqual(c["stats"]["per_source"], {"S1": 7, "S2": 6})
            self.assertEqual(c["files"]["auxiliary"], [])
            self.assertEqual(len(c["acronym_conflicts"]), 1)
            self.assertEqual(c["paragraphs"][0]["text"], base["paragraphs"][0]["text"])

    def test_emit_partial_and_failed_statuses(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            write_valid(out)
            case = {"case_id": "honest-case", "title": "Honest status demo", "output_contract": ["status", "sources", "nodes", "edges", "conflicts", "aliases", "kg_summary", "custom_metric"]}
            case_path = Path(td) / "case.json"
            case_path.write_text(json.dumps(case), encoding="utf8", newline="\n")
            res = kgverify.emit_result(out, case_path, dest=out / "result.json")
            self.assertEqual(res["status"], "completed")
            result = json.loads((out / "result.json").read_text(encoding="utf8"))
            self.assertEqual((result["case_id"], result["status"]), ("honest-case", "completed"))
            self.assertEqual(result["_contract"]["unmapped"], ["custom_metric"])
            self.assertEqual(result["_contract"]["fuzzy"], {"kg_summary": "stats"})
            self.assertIsNotNone(result["kg_summary"])
            self.assertEqual(result["conflicts"][0]["kind"], "acronym_conflict")
            self.assertEqual(result["conflicts"][0]["decision"], "not_merged")
            self.assertTrue(result["aliases"])
            names = [a["name"] for a in result["artifacts"]]
            self.assertNotIn("result.json", names)
            self.assertIn("graph.json", names)
            self.assertIsInstance(result["uncertainty"], dict)
            self.assertEqual(result["uncertainty"]["count"], len(result["uncertainty"]["items"]))
            self.assertGreater(result["uncertainty"]["count"], 0)
            self.assertEqual(result["status_detail"]["state"], "completed")
            g = json.loads((out / "graph.json").read_text(encoding="utf8"))
            g["edges"][0]["quote"] = ""
            (out / "graph.json").write_text(kgbuild.dumps_json(g), encoding="utf8", newline="\n")
            res2 = kgverify.emit_result(out, case_path, dest=out / "result_p.json")
            self.assertEqual(res2["status"], "partial")
            result2 = json.loads((out / "result_p.json").read_text(encoding="utf8"))
            self.assertEqual(result2["status"], "partial")
            self.assertFalse(result2["status_detail"]["verification"]["ok"])
            self.assertTrue(result2["status_detail"]["verification"]["errors"])
            (out / "graph.json").unlink()
            res3 = kgverify.emit_result(out, case_path, dest=out / "result_f.json")
            self.assertEqual(res3["status"], "failed")
            result3 = json.loads((out / "result_f.json").read_text(encoding="utf8"))
            for field in case["output_contract"] + ["case_id", "status", "limitations"]:
                self.assertIn(field, result3)
            self.assertEqual((result3["case_id"], result3["status"]), ("honest-case", "failed"))
            self.assertIsNone(result3["graph"])
            self.assertEqual(result3["nodes"], [])
            self.assertIsNone(result3["custom_metric"])
            self.assertTrue(any("graph.json" in item for item in result3["uncertainty"]["items"]))
            self.assertIn("## Limitations", result3["report"])

    def test_emit_auto_detects_corpus_and_claims(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            corpus = tmp / "input"
            shutil.copytree(CORPUS, corpus)
            (tmp / "work").mkdir()
            shutil.copy(CLAIMS, tmp / "work" / "claims.json")
            case = {"case_id": "auto-case", "title": "Auto detect case", "output_contract": ["status", "sources", "nodes", "conflicts", "custom_metric"]}
            case_path = corpus / "case.json"
            case_path.write_text(json.dumps(case), encoding="utf8", newline="\n")
            out = tmp / "out"
            r = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "build", "--corpus", str(corpus), "--claims", str(tmp / "work" / "claims.json"), "--out", str(out), "--case", str(case_path)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            r2 = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "emit", "--out", str(out), "--case", str(case_path), "--dest", str(out / "result.json")], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r2.returncode, 0, r2.stderr[-400:])
            data = json.loads(r2.stdout)
            self.assertEqual(data["status"], "completed")
            self.assertEqual((data["verification"]["corpus_checked"], data["verification"]["claims_checked"]), (True, True))
            res = json.loads((out / "result.json").read_text(encoding="utf8"))
            self.assertEqual(res["status"], "completed")
            self.assertTrue(res["conflicts"])
            self.assertEqual(res["status_detail"]["verification"]["error_count"], 0)
            r3 = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "verify", "--out", str(out), "--corpus", str(corpus), "--claims", str(tmp / "work" / "claims.json"), "--case", str(case_path)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r3.returncode, 0, r3.stderr[-400:])
            v = json.loads(r3.stdout)
            self.assertTrue(v["ok"], v["errors"])
            self.assertEqual(v["checks"]["rebind"], {"mentions": 16, "edges": 8, "repaired": 0})
            self.assertEqual(v["checks"]["rebind_evidence"], {"condition_evidence": 4, "merge_evidence": 6, "non_merge_evidence": 1, "conflict_expansions": 2, "not_established_evidence": 2, "source_conflict_evidence": 0, "repaired": 0})

    def test_cli_bad_claims_and_emit_failed_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad = tmp / "bad_claims.json"
            bad.write_text('{"nodes": []}', encoding="utf8", newline="\n")
            out = tmp / "out"
            r = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "build", "--corpus", str(CORPUS), "--claims", str(bad), "--out", str(out)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r.returncode, 2)
            self.assertIn("reading-kg error:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            case = {"case_id": "fallback-case", "output_contract": ["status", "sources", "nodes", "evidence", "notes"]}
            case_path = tmp / "case.json"
            case_path.write_text(json.dumps(case), encoding="utf8", newline="\n")
            r2 = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "emit", "--out", str(out), "--case", str(case_path), "--dest", str(out / "result.json")], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r2.returncode, 0, r2.stderr[-400:])
            self.assertNotIn("Traceback", r2.stderr)
            data = json.loads(r2.stdout)
            self.assertEqual(data["status"], "failed")
            res = json.loads((out / "result.json").read_text(encoding="utf8"))
            self.assertEqual((res["case_id"], res["status"]), ("fallback-case", "failed"))
            for field in kgverify.CORE_FIELDS:
                self.assertIn(field, res)
            self.assertEqual(res["_contract"]["unmapped"], ["notes"])
            self.assertIsNone(res["notes"])

    def test_verify_flags_tampered_merge_expansion_and_absence_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            write_valid(out)
            g = json.loads((out / "graph.json").read_text(encoding="utf8"))
            g["merges"][0]["evidence"]["quote"] = "fabricated merge evidence"
            g["not_established"][0]["quote"] = "fabricated absence evidence"
            g["non_merges"][1]["expansions"][0]["quote"] = "fabricated expansion"
            (out / "graph.json").write_text(kgbuild.dumps_json(g), encoding="utf8", newline="\n")
            v = kgverify.verify_directory(out, corpus_dir=str(CORPUS))
            self.assertFalse(v["ok"])
            self.assertTrue(any(e.startswith("merge_evidence_quote_unverified") for e in v["errors"]), v["errors"])
            self.assertTrue(any(e.startswith("not_established_quote_unverified") for e in v["errors"]), v["errors"])
            self.assertTrue(any(e.startswith("conflict_expansion_quote_unverified") for e in v["errors"]), v["errors"])
            eb = v["checks"]["rebind_evidence"]
            self.assertEqual((eb["merge_evidence"], eb["non_merge_evidence"], eb["conflict_expansions"], eb["not_established_evidence"]), (6, 1, 2, 2))

    def test_unverified_not_established_quote_excluded_and_conflicts_query_evidence(self):
        claims = demo_claims()
        claims["not_established"].append({"id": "NE3", "a": "n_sep1", "b": "n_vxfilm", "source_id": "S1", "paragraph_id": "S1-p01", "quote": "this sentence is not in the paper at all", "reason": "test absence claim"})
        g = demo_graph(claims=claims)
        ne = {item["id"]: item for item in g["not_established"]}
        self.assertEqual(ne["NE3"]["evidence_status"], "unverified")
        self.assertIn("evidence_unverified", ne["NE3"]["flags"])
        self.assertEqual(ne["NE3"]["quote"], "")
        self.assertIsNone(ne["NE3"]["char_start"])
        self.assertEqual(ne["NE3"]["claimed_quote"], "this sentence is not in the paper at all")
        self.assertTrue(ne["NE3"]["diagnostics"])
        items = kgverify.evidence_index(g)
        self.assertFalse(any(x["kind"] == "not_established" and x["owner"] == "NE3" for x in items))
        self.assertTrue(all(" = " in x["detail"] and not x["detail"].startswith("None") for x in items if x["kind"] == "conflict_expansion"))
        res = kgquery.run_queries(g, [{"id": "TC", "ask": "conflicts", "type": "conflicts", "params": {}}])[0]
        self.assertEqual(res["status"], "answered")
        self.assertTrue(res["evidence"])
        self.assertTrue(all(e.get("quote") and e.get("paragraph_id") for e in res["evidence"]))
        self.assertIn("Vanadium xerogel (VX)", {e["quote"] for e in res["evidence"]})

    def test_unverified_keep_separate_and_condition_evidence_excluded(self):
        claims = demo_claims()
        claims["merges"].append({"id": "M10", "members": ["n_vxgel", "n_vxfilm"], "decision": "keep_separate", "basis": "different objects", "source_id": "S1", "paragraph_id": "S1-p01", "quote": "this keep-separate sentence is not in the paragraph"})
        claims["relations"].append({"id": "r_cond", "type": "COMPARES_WITH", "source": "n_vxfilm", "target": "n_vxgel", "source_id": "S2", "paragraph_id": "S2-p04", "quote": "Under these conditions, the VX film outperformed the vanadium xerogel benchmark, which was measured at 60 degrees C.", "attribution": "author", "condition": "in 1.0 M KOH", "condition_evidence": {"source_id": "S2", "paragraph_id": "S2-p04", "quote": "this phrase is absent from S2-p04 text"}})
        g = demo_graph(claims=claims)
        nm = {m["id"]: m for m in g["non_merges"]}
        ev = nm["M10"]["evidence"]
        self.assertEqual(nm["M10"]["evidence_status"], "unverified")
        self.assertEqual((ev["status"], ev["quote"], ev["char_start"], ev["claimed_quote"]), ("unverified", "", None, "this keep-separate sentence is not in the paragraph"))
        self.assertTrue(ev["diagnostics"])
        self.assertIn("fuzzy_suggestion", ev)
        cond = edge_by_claim(g, "r_cond")
        ce = cond["condition_evidence"]
        self.assertIn("condition_evidence_unverified", cond["flags"])
        self.assertEqual((ce["status"], ce["quote"], ce["char_start"], ce["claimed_quote"]), ("unverified", "", None, "this phrase is absent from S2-p04 text"))
        items = kgverify.evidence_index(g)
        self.assertFalse(any(x["owner"] == "M10" for x in items))
        self.assertFalse(any(x["owner"] == cond["id"] and x["kind"] == "condition_evidence" for x in items))
        q = kgquery.run_queries(g, [{"id": "QE", "ask": "condition evidence", "type": "evidence", "params": {"edge": "r_cond"}}])[0]
        self.assertEqual(len(q["evidence"]), 1)
        self.assertTrue(all(e.get("quote") for e in q["evidence"]))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            kgbuild.write_outputs(g, out)
            cp = Path(td) / "claims.json"
            cp.write_text(json.dumps(claims), encoding="utf8", newline="\n")
            res = kgverify.verify_directory(out, corpus_dir=str(CORPUS), claims_path=str(cp))
            self.assertTrue(res["ok"], res["errors"])
            self.assertEqual(res["checks"]["rebind_evidence"]["non_merge_evidence"], 1)
            self.assertEqual(res["checks"]["rebind_evidence"]["condition_evidence"], 4)

    def test_condition_evidence_indexed_and_rebound(self):
        g = demo_graph()
        items = kgverify.evidence_index(g)
        ce = [x for x in items if x["kind"] == "condition_evidence"]
        owners = {e["id"] for e in g["edges"] if (e.get("condition_evidence") or {}).get("quote")}
        self.assertEqual(len(ce), 4)
        self.assertEqual({x["owner"] for x in ce}, owners)
        self.assertTrue(all(x["quote"] and x["paragraph_id"] and x["doi"] for x in ce))
        self.assertTrue(all("condition evidence" in x["detail"] for x in ce))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            write_valid(out, graph=g)
            gg = json.loads((out / "graph.json").read_text(encoding="utf8"))
            for e in gg["edges"]:
                if e.get("condition_evidence"):
                    e["condition_evidence"]["quote"] = "fabricated condition evidence"
                    break
            (out / "graph.json").write_text(kgbuild.dumps_json(gg), encoding="utf8", newline="\n")
            v = kgverify.verify_directory(out, corpus_dir=str(CORPUS))
            self.assertFalse(v["ok"])
            self.assertTrue(any(e.startswith("condition_evidence_quote_unverified") for e in v["errors"]), v["errors"])
            self.assertEqual(v["checks"]["rebind_evidence"]["condition_evidence"], 4)


    def test_emit_auto_fallback_for_claims_drift_and_case_attachments(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            corpus_dir = tmp / "input"
            shutil.copytree(CORPUS, corpus_dir)
            work = tmp / "work"
            work.mkdir()
            wc = work / "claims.json"
            shutil.copy(CLAIMS, wc)
            out = tmp / "out"
            case_path = corpus_dir / "case.json"
            case_path.write_text(json.dumps({"case_id": "drift-case", "output_contract": ["status", "nodes", "entity_types", "relation_types", "input_id"]}), encoding="utf8", newline="\n")
            r = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "build", "--corpus", str(corpus_dir), "--claims", str(wc), "--out", str(out)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            edited = json.loads(wc.read_text(encoding="utf8"))
            edited["nodes"].append({"key": "n_extra", "name": "VX-17", "type": "material", "source_id": "S1", "paragraph_id": "S1-p01", "quote": "Vanadium xerogel (VX) electrodes were tested for ammonia oxidation in alkaline electrolyte."})
            wc.write_text(json.dumps(edited), encoding="utf8", newline="\n")
            res = kgverify.emit_result(out, case_path, dest=out / "result.json")
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["verification"]["basis"], "without_rebuild")
            self.assertEqual((res["verification"]["corpus_checked"], res["verification"]["claims_checked"]), (True, False))
            result = json.loads((out / "result.json").read_text(encoding="utf8"))
            sd = result["status_detail"]["verification"]
            self.assertEqual(sd["basis"], "without_rebuild")
            self.assertTrue(any("byte-identically" in n for n in sd["notes"]))
            self.assertEqual(result["_contract"]["mapping"]["entity_types"], "entity_types")
            self.assertEqual(result["_contract"]["mapping"]["relation_types"], "relation_types")
            self.assertEqual(result["_contract"]["mapping"]["input_id"], "case_id")
            self.assertIn("material", result["entity_types"])
            self.assertIn("HAS_METRIC", result["relation_types"])
            g = json.loads((out / "graph.json").read_text(encoding="utf8"))
            g["nodes"][0]["mentions"][0]["quote"] = "fabricated mention"
            (out / "graph.json").write_text(kgbuild.dumps_json(g), encoding="utf8", newline="\n")
            res_bad = kgverify.emit_result(out, case_path, dest=out / "result_bad.json")
            self.assertEqual(res_bad["status"], "partial")
            self.assertEqual(res_bad["verification"]["basis"], "failed")
            shutil.copy(CLAIMS, wc)
            out2 = tmp / "out2"
            r2 = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "build", "--corpus", str(corpus_dir), "--claims", str(wc), "--out", str(out2)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r2.returncode, 0, r2.stderr[-400:])
            shared = tmp / "shared"
            shared.mkdir()
            (shared / "appendix.json").write_text(json.dumps({"source_id": "S3", "paragraphs": [{"paragraph_id": "S3-p01", "text": "Extra appendix paragraph about a different catalyst."}]}), encoding="utf8", newline="\n")
            case_path.write_text(json.dumps({"case_id": "attach-case", "output_contract": ["status", "nodes"], "materials": ["../shared/appendix.json"]}), encoding="utf8", newline="\n")
            res2 = kgverify.emit_result(out2, case_path, dest=out2 / "result.json", corpus_dir=str(corpus_dir), claims_path=str(wc))
            self.assertEqual(res2["status"], "completed")
            self.assertEqual(res2["verification"]["basis"], "full")
            result2 = json.loads((out2 / "result.json").read_text(encoding="utf8"))
            self.assertEqual(result2["status_detail"]["verification"]["corpus_checked"], True)
            self.assertTrue(any("without extra case.json attachments" in n for n in result2["status_detail"]["verification"]["notes"]))

    def test_material_index_grouped_by_role_keys(self):
        base = kgcorpus.load_corpus(str(CORPUS))
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for sid, fname in (("S1", "paper_one.json"), ("S2", "paper_two.json")):
                rows = [{"pid": p["paragraph_id"], "section": p["section"], "text": p["text"]} for p in base["paragraphs"] if p["source_id"] == sid]
                (d / fname).write_text(json.dumps({"paper_id": sid, "paragraphs": rows}), encoding="utf8", newline="\n")
            manifest = {"papers": [
                {"source_id": "S1", "role": "primary", "doi": "10.5555/role.a", "title": "Paper One", "file": "paper_one.json"},
                {"source_id": "S2", "role": "secondary", "doi": "10.5555/role.b", "title": "Paper Two", "file": "paper_two.json"},
            ]}
            (d / "corpus-manifest.json").write_text(json.dumps(manifest), encoding="utf8", newline="\n")
            (d / "material.json").write_text(json.dumps({"paragraphs": {
                "primary": [p["paragraph_id"] for p in base["paragraphs"] if p["source_id"] == "S1"],
                "secondary": [p["paragraph_id"] for p in base["paragraphs"] if p["source_id"] == "S2"],
            }}), encoding="utf8", newline="\n")
            c = kgcorpus.load_corpus(str(d))
            self.assertEqual([s["source_id"] for s in c["sources"]], ["S1", "S2"])
            self.assertEqual(c["stats"]["per_source"], {"S1": 7, "S2": 6})
            self.assertEqual(c["stats"]["paragraphs"], 13)
            self.assertEqual(c["warnings"], [])
            self.assertEqual([p["paragraph_id"] for p in c["paragraphs"] if p["source_id"] == "S2"], [p["paragraph_id"] for p in base["paragraphs"] if p["source_id"] == "S2"])
            self.assertEqual(kgcorpus._build_resolver(c["sources"]).get("primary"), "S1")
            self.assertEqual(kgcorpus._build_resolver(c["sources"]).get("paper2"), "S2")


    def test_claim_field_aliases_and_declared_node_aliases(self):
        claims = demo_claims()
        claims["nodes"].append({"key": "n_foam", "entity": "nickel foam", "entity_type": "material", "src": "S2", "para_id": "S2-p01", "evidence_quote": "The VX film on nickel foam reached a Tafel slope of 61 mV dec-1 at 25 degrees C in 1.0 M KOH.", "aliases": "VX film on nickel foam; Ni foam support; fictitious alias"})
        claims["relations"].append({"id": "r_foam", "relation": "HAS_METRIC", "from": "n_foam", "to": "n_tafel2", "src": "S2", "para_id": "S2-p04", "evidence_quote": "The VX film on nickel foam reached a Tafel slope of 61 mV dec-1 at 25 degrees C in 1.0 M KOH.", "attribution": "author"})
        graph = demo_graph(claims=claims)
        rejected = rejected_map(graph)
        self.assertNotIn(("node", "n_foam"), rejected)
        self.assertNotIn(("relation", "r_foam"), rejected)
        foam = next(n for n in graph["nodes"] if n["name"] == "nickel foam")
        self.assertEqual(foam["type"], "material")
        self.assertIn("VX film on nickel foam", foam["aliases"])
        self.assertEqual(foam["dropped_aliases"], ["Ni foam support", "fictitious alias"])
        self.assertEqual(foam["sources"], ["S2"])
        edge = edge_by_claim(graph, "r_foam")
        self.assertIsNotNone(edge)
        tafel2 = next(n for n in graph["nodes"] if any(m["claim_key"] == "n_tafel2" for m in n["mentions"]))
        self.assertEqual((edge["type"], edge["subject"], edge["object"], edge["source_id"]), ("HAS_METRIC", foam["id"], tafel2["id"], "S2"))
        self.assertEqual((graph["stats"]["nodes"], graph["stats"]["source_conflicts"]), (10, 0))
        report = kgbuild.render_report(graph)
        self.assertIn("dropped alias(es) not found in their cited paper: Ni foam support, fictitious alias", report)

    def test_source_conflicts_build_query_evidence_index_and_verify(self):
        claims = demo_claims()
        claims["conflicts"] = [
            {"id": "CF1", "kind": "reported_result_conflict", "topic": "Tafel slope of vanadium xerogel", "a": "n_vxgel", "b": "n_vxfilm",
             "description": "S1 reports 78 mV dec-1 for VX-17 while S2 reports 78 mV dec-1 for a sintered vanadium xerogel electrode reported by Moreau and Sato",
             "statements": [
                 {"src": "S1", "para_id": "S1-p04", "evidence_quote": "The VX-17 electrode showed a Tafel slope of 78 mV dec-1 at 60 degrees C in 0.5 M KOH."},
                 {"src": "S2", "para_id": "S2-p02", "evidence_quote": "In contrast, a Tafel slope of 78 mV dec-1 was reported by Moreau and Sato for a vanadium xerogel electrode using a sintered route."},
             ]},
            {"id": "CF2", "kind": "source_internal_conflict", "topic": "temperature of VX-17 measurement", "a": "VX-17", "b": "Tafel slope",
             "statements": [
                 {"src": "S1", "para_id": "S1-p04", "evidence_quote": "The VX-17 electrode showed a Tafel slope of 78 mV dec-1 at 60 degrees C in 0.5 M KOH."},
                 {"src": "S1", "para_id": "S1-p04", "evidence_quote": "this conflicting sentence does not exist in S1-p04"},
             ]},
        ]
        graph = demo_graph(claims=claims)
        cfs = {c["id"]: c for c in graph["source_conflicts"]}
        self.assertEqual(list(cfs), ["CF1", "CF2"])
        cf1 = cfs["CF1"]
        self.assertEqual((cf1["decision"], cf1["scope"], cf1["sources"]), ("kept_unresolved", "cross_source", ["S1", "S2"]))
        self.assertEqual((cf1["a"], cf1["b"], cf1["a_name"], cf1["b_name"]), ("N002", "N008", "vanadium xerogel", "VX film"))
        self.assertTrue(cf1["reason"].startswith("S1 reports 78 mV dec-1 for VX-17"))
        self.assertEqual([st["status"] for st in cf1["statements"]], ["verified", "verified"])
        self.assertEqual(cf1["flags"], [])
        cf2 = cfs["CF2"]
        self.assertEqual((cf2["scope"], cf2["sources"], cf2["reason"]), ("same_source", ["S1"], "conflicting statements kept unreconciled"))
        self.assertEqual((cf2["a"], cf2["b"], cf2["b_name"]), ("N003", "Tafel slope", "Tafel slope"))
        self.assertEqual(cf2["flags"], ["statement_unverified", "object_ref_unresolved"])
        st2 = cf2["statements"][1]
        self.assertEqual((st2["status"], st2["quote"], st2["char_start"]), ("unverified", "", None))
        self.assertEqual(st2["claimed_quote"], "this conflicting sentence does not exist in S1-p04")
        self.assertIn("unverified claimed_quote", kgbuild.render_report(graph))
        self.assertEqual(graph["stats"]["source_conflicts"], 2)
        self.assertEqual(graph["uncertainty"]["source_conflicts"], ["CF1", "CF2"])
        self.assertIn("statement_unverified", graph["uncertainty"]["flags"])
        items = kgverify.evidence_index(graph)
        sc = [x for x in items if x["kind"] == "source_conflict"]
        self.assertEqual(len(sc), 3)
        self.assertTrue(all(x["quote"] and x["paragraph_id"] and x["doi"] for x in sc))
        self.assertEqual({x["detail"] for x in sc}, {"reported_result_conflict: Tafel slope of vanadium xerogel", "source_internal_conflict: temperature of VX-17 measurement"})
        q = kgquery.run_queries(graph, [{"id": "QC", "ask": "conflicts", "type": "conflicts", "params": {}}])[0]
        self.assertEqual(q["status"], "answered")
        self.assertEqual([c["id"] for c in q["result"]["source_conflicts"]], ["CF1", "CF2"])
        self.assertTrue(any(e["quote"] == "In contrast, a Tafel slope of 78 mV dec-1 was reported by Moreau and Sato for a vanadium xerogel electrode using a sintered route." for e in q["evidence"]))
        self.assertFalse(any("this conflicting sentence" in (e.get("quote") or "") for e in q["evidence"]))
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            out = tmp / "out"
            kgbuild.write_outputs(graph, out)
            cp = tmp / "claims.json"
            cp.write_text(json.dumps(claims), encoding="utf8", newline="\n")
            v = kgverify.verify_directory(out, corpus_dir=str(CORPUS), claims_path=str(cp))
            self.assertTrue(v["ok"], v["errors"])
            self.assertEqual(v["checks"]["rebind_evidence"]["source_conflict_evidence"], 3)
            case = {"case_id": "conflict-case", "output_contract": ["status", "conflicts", "source_conflicts", "nodes"]}
            (out / "case.json").write_text(json.dumps(case), encoding="utf8", newline="\n")
            em = kgverify.emit_result(out, None, dest=out / "result.json", corpus_dir=str(CORPUS), claims_path=str(cp))
            self.assertEqual((em["status"], em["unmapped"]), ("completed", []))
            result = json.loads((out / "result.json").read_text(encoding="utf8"))
            self.assertEqual([c["id"] for c in result["source_conflicts"]], ["CF1", "CF2"])
            cr = {c["id"]: c for c in result["conflicts"]}
            self.assertEqual((cr["CF1"]["decision"], cr["CF1"]["scope"], cr["CF1"]["kind"]), ("kept_unresolved", "cross_source", "reported_result_conflict"))
            self.assertEqual(cr["CF2"]["decision"], "kept_unresolved")
            self.assertTrue(any("conflicting statements kept unresolved: CF1, CF2" in item for item in result["uncertainty"]["items"]))
            out2 = tmp / "out2"
            kgbuild.write_outputs(graph, out2)
            g2 = json.loads((out2 / "graph.json").read_text(encoding="utf8"))
            g2["source_conflicts"][0]["statements"][0]["quote"] = "fabricated conflict statement"
            (out2 / "graph.json").write_text(kgbuild.dumps_json(g2), encoding="utf8", newline="\n")
            vt = kgverify.verify_directory(out2, corpus_dir=str(CORPUS))
            self.assertFalse(vt["ok"])
            self.assertTrue(any(e.startswith("source_conflict_quote_unverified") for e in vt["errors"]), vt["errors"])
            self.assertEqual(vt["checks"]["rebind_evidence"]["source_conflict_evidence"], 3)

    def test_emit_auto_case_discovery_cli_and_require_path(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            out = tmp / "out"
            write_valid(out)
            case = {"case_id": "auto-parent-case", "output_contract": ["status", "source_conflicts", "nodes", "note_extra"]}
            (tmp / "case.json").write_text(json.dumps(case), encoding="utf8", newline="\n")
            res = kgverify.emit_result(out, None, dest=out / "result.json", corpus_dir=str(CORPUS))
            self.assertEqual((res["status"], res["case_id"]), ("completed", "auto-parent-case"))
            result = json.loads((out / "result.json").read_text(encoding="utf8"))
            self.assertEqual(result["source_conflicts"], [])
            self.assertEqual(result["_contract"]["mapping"]["source_conflicts"], "source_conflicts")
            self.assertEqual(result["_contract"]["unmapped"], ["note_extra"])
            r = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "emit", "--out", str(out), "--dest", str(out / "result_cli.json")], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            data = json.loads(r.stdout)
            self.assertEqual((data["status"], data["case_id"]), ("completed", "auto-parent-case"))
            (out / "result.json").unlink()
            r2 = subprocess.run([sys.executable, "-B", str(SCRIPTS / "kg.py"), "emit", "--out", str(out)], cwd=str(ROOT), capture_output=True, text=True, encoding="utf8", errors="replace")
            self.assertEqual(r2.returncode, 0, r2.stderr[-400:])
            data2 = json.loads(r2.stdout)
            self.assertEqual((data2["status"], data2["case_id"]), ("completed", "auto-parent-case"))
            self.assertEqual(Path(data2["dest"]).resolve(), (out / "result.json").resolve())
            self.assertTrue((out / "result.json").is_file())
            (tmp / "case.json").unlink()
            if not Path("/input/case.json").is_file():
                with self.assertRaises(kgcorpus.CorpusError):
                    kgverify.emit_result(out, None, dest=tmp / "missing" / "result.json")
            self.assertEqual(kg._require_path(str(out), "/input", "--corpus"), str(out))
            self.assertEqual(kg._require_path(None, str(tmp), "--corpus"), str(tmp))
            with self.assertRaises(kgcorpus.CorpusError) as ctx:
                kg._require_path(None, str(tmp / "absent"), "--claims")
            self.assertIn("--claims", str(ctx.exception))


class TestMetadataAndContractShapes(unittest.TestCase):
    def test_root_metadata_attributed_to_primary_paper_only(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "corp"
            d.mkdir()
            (d / "p1.json").write_text(json.dumps({"source_id": "S1", "paragraphs": [{"paragraph_id": "S1-p01", "text": "Alpha beta gamma delta."}]}), encoding="utf8", newline="\n")
            (d / "p2.json").write_text(json.dumps({"source_id": "S2", "paragraphs": [{"paragraph_id": "S2-p01", "text": "Epsilon zeta eta theta."}]}), encoding="utf8", newline="\n")
            manifest = {
                "schema": "reading-kg-corpus-manifest/1",
                "doi": "10.5555/root.first",
                "title": "Root Title Of The First Paper",
                "authors": ["A. Root"],
                "papers": [
                    {"source_id": "S1", "role": "primary", "file": "p1.json"},
                    {"source_id": "S2", "role": "secondary", "file": "p2.json"},
                ],
            }
            (d / "corpus-manifest.json").write_text(json.dumps(manifest), encoding="utf8", newline="\n")
            c = kgcorpus.load_corpus(str(d))
            by_id = {s["source_id"]: s for s in c["sources"]}
            self.assertEqual((by_id["S1"]["doi"], by_id["S1"]["title"], by_id["S1"]["authors"]), ("10.5555/root.first", "Root Title Of The First Paper", ["A. Root"]))
            self.assertEqual((by_id["S2"]["doi"], by_id["S2"]["title"], by_id["S2"]["authors"]), ("", "", []))
            self.assertTrue(any("root-level metadata" in w and "S1" in w for w in c["warnings"]))
            (d / "case.json").write_text(json.dumps({"case_id": "meta-case", "title": "Case Title For Paper One", "doi": "10.5555/root.first"}), encoding="utf8", newline="\n")
            manifest2 = {
                "papers": [
                    {"source_id": "S1", "role": "primary", "doi": "10.5555/root.first", "authors": ["A. Root"], "file": "p1.json"},
                    {"source_id": "S2", "role": "secondary", "doi": "10.5555/paper.two", "authors": ["B. Second"], "file": "p2.json"},
                ]
            }
            (d / "corpus-manifest.json").write_text(json.dumps(manifest2), encoding="utf8", newline="\n")
            c2 = kgcorpus.load_corpus(str(d / "case.json"))
            by_id2 = {s["source_id"]: s for s in c2["sources"]}
            self.assertEqual((by_id2["S1"]["doi"], by_id2["S1"]["title"], by_id2["S1"]["authors"]), ("10.5555/root.first", "Case Title For Paper One", ["A. Root"]))
            self.assertEqual((by_id2["S2"]["doi"], by_id2["S2"]["title"], by_id2["S2"]["authors"]), ("10.5555/paper.two", "", ["B. Second"]))
            manifest3 = {
                "papers": [
                    {"source_id": "S1", "role": "primary", "file": "p1.json"},
                    {"source_id": "S2", "role": "secondary", "file": "p2.json"},
                ]
            }
            (d / "corpus-manifest.json").write_text(json.dumps(manifest3), encoding="utf8", newline="\n")
            (d / "p1.json").write_text(json.dumps({"source_id": "S1", "title": "Title From Paper File", "doi": "10.5555/from.paper", "paragraphs": [{"paragraph_id": "S1-p01", "text": "Alpha beta gamma delta."}]}), encoding="utf8", newline="\n")
            c3 = kgcorpus.load_corpus(str(d / "case.json"))
            by_id3 = {s["source_id"]: s for s in c3["sources"]}
            self.assertEqual((by_id3["S1"]["doi"], by_id3["S1"]["title"]), ("10.5555/from.paper", "Title From Paper File"))
            self.assertEqual((by_id3["S2"]["doi"], by_id3["S2"]["title"], by_id3["S2"]["authors"]), ("", "", []))

    def test_nested_output_contract_shapes_and_excerpt(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            write_valid(out)
            for contract, expected_mapped, expected_unmapped in (
                ({"fields": ["nodes", "edges", "source_conflicts", "custom_metric"]}, ["nodes", "edges", "source_conflicts"], ["custom_metric"]),
                ({"type": "object", "properties": {"case_id": {"type": "string"}, "nodes": {"type": "array"}, "mystery": {"type": "string"}}, "required": ["case_id", "nodes"]}, ["case_id", "nodes"], ["mystery"]),
                ({"result.json": {"required_fields": ["status", "queries"]}}, ["status", "queries"], []),
            ):
                case_path = Path(td) / "case.json"
                case_path.write_text(json.dumps({"case_id": "nested-case", "output_contract": contract}), encoding="utf8", newline="\n")
                res = kgverify.emit_result(out, case_path, dest=out / "result.json", corpus_dir=str(CORPUS), claims_path=str(CLAIMS))
                self.assertEqual(res["status"], "completed")
                self.assertEqual(res["mapped"], expected_mapped)
                self.assertEqual(res["unmapped"], expected_unmapped)
                result = json.loads((out / "result.json").read_text(encoding="utf8"))
                self.assertEqual(result["_contract"]["declared"], expected_mapped + expected_unmapped)
                self.assertEqual(result["case_id"], "nested-case")
        excerpt = json.loads((ASSETS / "demo_result_excerpt.json").read_text(encoding="utf8"))
        self.assertTrue(excerpt["example_only"])
        self.assertTrue(excerpt["synthetic"])
        self.assertEqual(excerpt["case_id"], "reading-kg-demo-synthetic")
        self.assertEqual(excerpt["status"], "completed")
        graph = demo_graph()
        self.assertEqual(excerpt["nodes"][0]["id"], graph["nodes"][0]["id"])
        self.assertEqual(excerpt["edges"][0]["id"], graph["edges"][0]["id"])
        self.assertEqual(len(excerpt["evidence"]), 2)
        self.assertIn("excerpt", excerpt["example_note"].lower())
        self.assertIn("not an official", excerpt["example_note"].lower())


if __name__ == '__main__':
    unittest.main()
