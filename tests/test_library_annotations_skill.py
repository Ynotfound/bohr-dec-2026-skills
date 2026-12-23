import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKILL_DIR = os.path.join(ROOT, 'skills', 'library-annotations')
SCRIPTS_DIR = os.path.join(SKILL_DIR, 'scripts')
ASSETS_DIR = os.path.join(SKILL_DIR, 'assets')
CLI = os.path.join(SCRIPTS_DIR, 'library_annotations.py')
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import library_annotations as la
from la_baseline import naive_pipeline, score_result
from la_extract import CaseError, load_case, norm_type
from la_search import answer_query, detect_intent_detail, filter_lists
from la_verify import verify_artifacts, verify_result


def ann_map(result):
    return {a['id']: a for a in result.get('annotations') or []}


def note_by_ann(result):
    out = {}
    for n in result.get('notes') or []:
        aid = n.get('annotation_id')
        if aid:
            out.setdefault(aid, []).append(n)
    return out


def note_map(result):
    return {n['id']: n for n in result.get('notes') or []}


def link_pairs(result):
    nm = note_map(result)
    acc = set()
    sup = {}
    for lk in result.get('links') or []:
        a = lk.get('source_annotation') or (nm.get(lk.get('source')) or {}).get('annotation_id') or lk.get('source')
        b = lk.get('target_annotation') or (nm.get(lk.get('target')) or {}).get('annotation_id') or lk.get('target')
        pair = tuple(sorted((str(a), str(b))))
        if lk.get('status') == 'accepted':
            acc.add(pair)
        else:
            sup[pair] = lk
    return acc, sup


def write_json(path, obj):
    with open(path, 'w', encoding='utf-8', newline=chr(10)) as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=1) + chr(10))


def run_cli(args, cwd=None):
    cmd = [sys.executable, '-B', '-X', 'utf8', CLI] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd or ROOT)


class DemoPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='la_test_')
        cls.out = os.path.join(cls.tmp, 'out')
        cls.case_path = os.path.join(ASSETS_DIR, 'demo_case.json')
        cls.case = load_case(cls.case_path)
        with open(os.path.join(ASSETS_DIR, 'demo_gold.json'), encoding='utf-8') as f:
            cls.gold = json.load(f)
        cls.result, cls.report = la.run_case(cls.case, ASSETS_DIR, cls.out)
        cls.anns = ann_map(cls.result)
        cls.nba = note_by_ann(cls.result)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_demo_contract_fields_and_self_check(self):
        res = self.result
        self.assertEqual(res['case_id'], 'demo-annot-2026')
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(self.report['ok'])
        self.assertTrue(res['self_check']['ok'])
        self.assertEqual(res['self_check']['failed_checks'], [])
        for f in self.case['output_contract']['fields']:
            self.assertIn(f, res)
            self.assertIsNotNone(res[f], f)
        self.assertEqual(res['contract']['unmapped'], [])
        for name in ['result.json', 'index.json', 'report.md', 'manifest.json', 'checksums.sha256']:
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        rep = verify_result(res, self.case)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        self.assertTrue(verify_artifacts(self.out)['ok'])
        art = res['artifacts']
        self.assertEqual(art['report_file'], 'report.md')
        self.assertEqual([f['path'] for f in art['files']], ['index.json', 'report.md'])
        self.assertEqual(res['archive']['files'], art['files'])
        self.assertEqual(res['summary']['artifact_count'], 2)
        self.assertEqual(res['self_check']['artifact_files'], ['index.json', 'report.md'])
        with open(os.path.join(self.out, 'report.md'), encoding='utf-8') as f:
            md = f.read()
        self.assertIn('# Library Annotations Report', md)
        self.assertIn('demo-annot-2026', md)
        self.assertIn('## Documents (', md)
        self.assertIn('| A01 |', md)
        self.assertIn('## Query Results (', md)
        self.assertEqual(os.path.getsize(os.path.join(self.out, 'report.md')), art['files'][1]['bytes'])
        with open(os.path.join(self.out, 'manifest.json'), encoding='utf-8') as f:
            man = json.load(f)
        self.assertEqual([(x['path'], x['kind']) for x in man['files']], [('index.json', 'retrieval_index'), ('report.md', 'summary_report')])
        with open(os.path.join(self.out, 'checksums.sha256'), encoding='utf-8') as f:
            ck = f.read()
        for nm in ['index.json', 'manifest.json', 'report.md']:
            self.assertIn('  ' + nm, ck)
        wl = [c for c in res['change_log'] if c.get('action') == 'write_artifacts']
        self.assertIn('report.md', wl[0]['detail'])

    def test_demo_rerun_is_byte_identical(self):
        out2 = os.path.join(self.tmp, 'out2')
        res2, rep2 = la.run_case(self.case, ASSETS_DIR, out2)
        self.assertEqual(res2['case_id'], self.result['case_id'])
        self.assertTrue(rep2['ok'])
        for name in ['result.json', 'index.json', 'report.md', 'manifest.json', 'checksums.sha256']:
            with open(os.path.join(self.out, name), 'rb') as f:
                b1 = f.read()
            with open(os.path.join(out2, name), 'rb') as f:
                b2 = f.read()
            self.assertEqual(b1, b2, name)

    def test_anchors_exact_ocr_page_fix_fuzzy_unanchored(self):
        a = self.anns
        self.assertEqual((a['A01']['page'], a['A01']['verified'], a['A01']['anchor']['match_mode']), (1, True, 'exact'))
        self.assertEqual((a['A05']['page'], a['A05']['verified'], a['A05']['anchor']['match_mode']), (3, True, 'exact'))
        self.assertNotIn('ambiguous_anchor', a['A05']['flags'])
        self.assertEqual(a['A10']['page'], 1)
        self.assertTrue(a['A10']['verified'])
        self.assertEqual(a['A10']['anchor']['match_mode'], 'ocr_corrected')
        self.assertIn('ocr_corrected', a['A10']['flags'])
        self.assertEqual(a['A10']['block'], 1)
        self.assertEqual(a['A10']['block_column'], 'left')
        self.assertEqual(a['A11']['page'], 1)
        self.assertEqual(a['A11']['page_claim'], 2)
        self.assertTrue(a['A11']['page_corrected'])
        self.assertEqual(a['A11']['anchor']['match_mode'], 'page_corrected')
        self.assertIn('page_corrected', a['A11']['flags'])
        self.assertEqual(a['A11']['block'], 2)
        self.assertEqual(a['A13']['page'], 1)
        self.assertTrue(a['A13']['verified'])
        self.assertEqual(a['A13']['anchor']['match_mode'], 'fuzzy')
        self.assertIn('fuzzy_anchor', a['A13']['flags'])
        self.assertIn('low_ocr_confidence', a['A13']['flags'])
        self.assertGreater(a['A13']['anchor']['similarity'], 0.9)
        self.assertIn('flux recovery', a['A13']['resolved_quote'])
        self.assertEqual(a['A13']['block'], 3)
        self.assertEqual(a['A13']['block_column'], 'right')
        self.assertFalse(a['A12']['verified'])
        self.assertIsNone(a['A12']['page'])
        self.assertEqual(a['A12']['anchor']['match_mode'], 'unanchored')
        self.assertIn('anchor_not_found', a['A12']['flags'])
        codes = {u['code'] for u in self.result['uncertainty']}
        for code in ['anchor_not_found', 'page_corrected', 'ocr_normalized_match', 'fuzzy_anchor']:
            self.assertIn(code, codes)

    def test_types_colors_and_unknown_values(self):
        a = self.anns
        self.assertEqual(a['A01']['annotation_type'], 'highlight')
        self.assertEqual(a['A02']['annotation_type'], 'underline')
        self.assertEqual(a['A03']['annotation_type'], 'margin_note')
        self.assertEqual(a['A04']['annotation_type'], 'handwritten')
        self.assertEqual(a['A14']['annotation_type'], 'web_clip')
        self.assertEqual(a['A16']['type_status'], 'mapped')
        self.assertEqual(a['A09']['color_name'], 'purple')
        self.assertEqual(a['A09']['color_meaning'], 'finding worth citing')
        self.assertEqual(a['A02']['color_meaning'], 'protocol parameter or condition')
        self.assertEqual(a['A17']['color_name'], '#123456')
        self.assertFalse(a['A17']['color_known'])
        self.assertIsNone(a['A17']['color_meaning'])
        self.assertIn('unknown_color', a['A17']['flags'])
        colors = self.result['colors']
        self.assertTrue(colors['legend_from_case'])
        self.assertEqual(colors['unknown_color_count'], 1)
        self.assertEqual(colors['unknown_colors'][0]['annotation_id'], 'A17')
        self.assertEqual(colors['unknown_colors'][0]['color_name'], '#123456')
        types = self.result['types']
        names = {t['annotation_type'] for t in types['taxonomy']}
        for nm in ['highlight', 'underline', 'margin_note', 'handwritten', 'web_clip']:
            self.assertIn(nm, names)
        self.assertEqual(types['unknown_count'], 0)

    def test_note_categories_and_entities(self):
        for aid, cat in self.gold['categories'].items():
            self.assertEqual(self.nba[aid][0]['category'], cat, aid)
        self.assertIn('flux recovery', self.nba['A09'][0]['entities'])
        self.assertIn('optical coherence tomography', self.nba['A08'][0]['entities'])
        self.assertIn('NaCl', self.nba['A16'][0]['entities'])
        self.assertIn('electrode passivation', self.nba['A14'][0]['entities'])
        self.assertIn('cross-flow velocity', self.nba['A02'][0]['entities'])
        self.assertEqual(self.nba['A01'][0]['annotation_ids'], ['A01', 'A06'])
        self.assertEqual(self.nba['A01'][0]['logical_id'], 'LA-01-001')
        self.assertEqual(self.nba['A01'][0]['evidence_status'], 'verified')
        self.assertEqual(self.nba['A12'][0]['evidence_status'], 'not_found')

    def test_version_merge_and_value_drift_conflict(self):
        merged = self.result['merged_annotations']
        self.assertEqual(len(merged), 1)
        m0 = merged[0]
        self.assertEqual(m0['logical_id'], 'LA-01-001')
        self.assertEqual(m0['annotation_ids'], ['A01', 'A06'])
        self.assertEqual(m0['canonical_annotation'], 'A06')
        self.assertEqual(m0['group_id'], 'VG-01')
        self.assertIsNone(m0['conflict'])
        conflicts = self.result['conflicts']
        vc = [c for c in conflicts if c['code'] == 'value_changed_across_versions']
        self.assertEqual(len(vc), 1)
        c0 = vc[0]
        self.assertEqual((c0['ann_old'], c0['ann_new']), ('A02', 'A07'))
        self.assertEqual((c0['doc_old'], c0['doc_new']), ('D1', 'D2'))
        self.assertEqual(c0['numbers_old'], ['0.12'])
        self.assertEqual(c0['numbers_new'], ['0.15'])
        self.assertGreater(c0['similarity'], 0.9)
        self.assertIn('only_in_version', self.anns['A02']['flags'])
        self.assertNotIn('only_in_version', self.anns['A07']['flags'])
        self.assertIsNone(self.nba['A02'][0]['logical_id'])
        self.assertEqual(self.nba['A02'][0]['annotation_ids'], ['A02'])
        self.assertEqual(self.nba['A07'][0]['annotation_ids'], ['A07'])
        self.assertEqual(self.nba['A06'][0]['logical_id'], 'LA-01-001')
        self.assertIn('only_in_version', self.nba['A02'][0]['flags'])
        self.assertNotIn('only_in_version', self.nba['A06'][0]['flags'])
        self.assertIsNone(self.nba['A07'][0]['logical_id'])

    def test_version_chain_duplicates_and_sections(self):
        v = self.result['versions']
        self.assertEqual(v['group_count'], 1)
        self.assertEqual(v['multi_version_group_count'], 1)
        self.assertEqual(v['duplicate_count'], 1)
        g = v['groups'][0]
        self.assertEqual(g['group_id'], 'VG-01')
        self.assertEqual(g['canonical_doc'], 'D2')
        self.assertEqual([x['doc_id'] for x in g['versions']], ['D1', 'D2'])
        self.assertEqual([x['role'] for x in g['versions']], ['older_version', 'canonical'])
        self.assertEqual(len(g['duplicates']), 1)
        d3 = g['duplicates'][0]
        self.assertEqual(d3['doc_id'], 'D3')
        self.assertEqual(d3['duplicate_of'], 'D1')
        self.assertTrue(d3['identical_content'])
        self.assertEqual(d3['role'], 'alias_copy')
        dups = self.result['duplicates']
        self.assertEqual(dups['duplicate_count'], 1)
        self.assertEqual(dups['items'][0]['doc_id'], 'D3')
        self.assertEqual(dups['items'][0]['canonical_doc'], 'D2')
        docs = {d['id']: d for d in self.result['documents']}
        self.assertEqual(docs['D1']['doc_group'], 'VG-01')
        self.assertEqual(docs['D2']['doc_group'], 'VG-01')
        self.assertEqual(docs['D3']['alias_of'], 'D1')
        self.assertEqual(docs['D1']['hash_status'], 'not_declared')
        self.assertEqual(docs['D1']['sha256'], docs['D3']['sha256'])
        self.assertEqual(sorted(v['standalone_documents']), ['D4', 'D5', 'D6', 'D7'])

    def test_provided_notes_and_conflicts(self):
        notes = self.result['notes']
        self.assertEqual(len(notes), 20)
        nm = note_map(self.result)
        n1 = nm['N1']
        self.assertEqual(n1['evidence_status'], 'verified')
        self.assertIn('provided_note', n1['flags'])
        self.assertEqual(n1['category'], 'finding')
        self.assertEqual(n1['logical_id'], 'LA-01-001')
        self.assertEqual(n1['annotation_ids'], ['A01', 'A06'])
        n2 = nm['N2']
        self.assertEqual(n2['evidence_status'], 'not_found')
        self.assertIn('provided_note', n2['flags'])
        self.assertIn('evidence_unverified', n2['flags'])
        n2c = [c for c in self.result['conflicts'] if c['code'] == 'note_evidence_not_found']
        self.assertEqual(len(n2c), 1)
        self.assertEqual(n2c[0]['note_id'], 'N2')
        unc = {u['code']: u for u in self.result['uncertainty']}
        self.assertIn('unverified_notes_present', unc)
        self.assertEqual(sorted(unc['unverified_notes_present']['note_ids']), ['N012', 'N2'])
        self.assertEqual(unc['unverified_notes_present']['severity'], 'warning')

    def test_links_rules_and_gold_consistency(self):
        acc, sup = link_pairs(self.result)
        gold_acc = {tuple(sorted(p)) for p in self.gold['links_accepted']}
        self.assertEqual(acc, gold_acc)
        for p in self.gold['links_suppressed']:
            pair = tuple(sorted(p))
            self.assertIn(pair, sup)
            self.assertNotIn(pair, acc)
        nm = note_map(self.result)
        lmap = {}
        for lk in self.result['links']:
            a = lk.get('source_annotation') or lk['source']
            b = lk.get('target_annotation') or lk['target']
            lmap[tuple(sorted((a, b)))] = lk
        exp = lmap[('A02', 'A17')]
        self.assertEqual(exp['type'], 'explicit_reference')
        self.assertAlmostEqual(exp['weight'], 1.0, places=6)
        self.assertEqual(exp['status'], 'accepted')
        self.assertIn('A02', exp['basis']['explicit_refs'])
        for pair, lk in sup.items():
            self.assertEqual(lk['status'], 'suppressed')
            self.assertEqual(lk['weight'], 0)
            self.assertTrue(lk['reason'])
            self.assertEqual(lk['type'], 'weak_candidate')
        self.assertEqual(sup[('A15', 'A17')]['reason'], 'low_lexical_overlap')
        self.assertEqual(sup[('A16', 'A17')]['reason'], 'low_lexical_overlap')
        self.assertEqual(sup[('A01', 'A03')]['reason'], 'single_shared_tag')
        self.assertEqual(sup[('A04', 'A11')]['reason'], 'low_lexical_overlap')
        for pair in sorted(acc):
            self.assertNotEqual(lmap[pair]['type'], 'weak_candidate')
            self.assertGreater(lmap[pair]['weight'], 0)
        summary = self.result['summary']
        self.assertEqual(summary['link_count'], len(self.result['links']))
        self.assertEqual(summary['accepted_link_count'], 6)
        self.assertEqual(summary['suppressed_link_count'], len(self.result['links']) - 6)

    def test_search_queries_semantics(self):
        qs = {q['query_id']: q for q in self.result['query_results']}
        self.assertEqual(len(qs), 8)
        q1 = qs['Q1']
        self.assertEqual((q1['intent'], q1['status']), ('search', 'answered'))
        self.assertEqual([h['annotation_ids'] for h in q1['hits'][:3]], [['A15'], ['A02'], ['A07']])
        scores = [h['score'] for h in q1['hits']]
        self.assertEqual(scores, sorted(scores, reverse=True))
        q2 = qs['Q2']
        self.assertEqual(q2['status'], 'answered')
        self.assertEqual(len(q2['hits']), 1)
        self.assertEqual(q2['hits'][0]['annotation_ids'], ['A01', 'A06'])
        self.assertEqual(q2['hits'][0]['logical_id'], 'LA-01-001')
        q3 = qs['Q3']
        self.assertEqual([h['annotation_ids'] for h in q3['hits'][:3]], [['A03'], ['A12'], ['A04']])
        for qid in ['Q5', 'Q6']:
            q = qs[qid]
            self.assertEqual(q['status'], 'not_found', qid)
            self.assertIsNone(q['answer'])
            self.assertEqual(q['hits'], [])
            self.assertIsInstance(q['suggestions']['did_you_mean'], list)
            self.assertEqual(q['suggestions']['relaxed_match_count'], 0)
        q7 = qs['Q7']
        self.assertEqual(q7['status'], 'answered')
        self.assertEqual(len(q7['hits']), 1)
        self.assertEqual(q7['hits'][0]['annotation_ids'], ['A16'])
        m = score_result(self.result, self.gold)
        self.assertEqual(m['query_passed'], m['query_total'])
        self.assertEqual(m['query_total'], 8)

    def test_structured_queries_versions_and_permissions(self):
        qs = {q['query_id']: q for q in self.result['query_results']}
        q4 = qs['Q4']
        self.assertEqual((q4['intent'], q4['status']), ('versions', 'answered'))
        self.assertTrue(q4['answer'])
        self.assertTrue(q4['items'])
        blob = json.dumps({'answer': q4['answer'], 'items': q4['items']}, ensure_ascii=False)
        for tok in ['VG-01', 'D1', 'D2', 'D3']:
            self.assertIn(tok, blob)
        q8 = qs['Q8']
        self.assertEqual((q8['intent'], q8['status']), ('permissions', 'answered'))
        self.assertTrue(q8['answer'])
        self.assertTrue(q8['items'])
        blob8 = json.dumps({'answer': q8['answer'], 'items': q8['items']}, ensure_ascii=False)
        self.assertIn('D7', blob8)
        rest = self.result['permissions']['restricted_documents']
        self.assertEqual([r['doc_id'] for r in rest], ['D7'])
        self.assertEqual(rest[0]['handling'], 'metadata_only_not_exposed')
        self.assertFalse(rest[0]['content_exposed'])

    def test_permissions_restricted_content_not_exposed(self):
        res = self.result
        perm = res['permissions']
        self.assertEqual(perm['restricted_count'], 1)
        self.assertNotIn('D7', perm['queryable_documents'])
        for a in res['annotations']:
            self.assertNotEqual(a['doc_id'], 'D7')
        for n in res['notes']:
            self.assertNotEqual(n.get('doc_id'), 'D7')
        self.assertTrue(any(s.get('code') == 'restricted_document_metadata_only' and s.get('doc_id') == 'D7' for s in res['skipped']))
        docs = {d['id']: d for d in res['documents']}
        self.assertTrue(docs['D7']['restricted'])
        self.assertEqual(docs['D7']['access'], 'confidential')
        self.assertFalse(docs['D6']['restricted'])
        for lk in res['links']:
            self.assertNotIn('D7', json.dumps(lk, ensure_ascii=False))
        rep = verify_result(res, self.case)
        chk = {c['name']: c['ok'] for c in rep['checks']}
        self.assertTrue(chk['restricted_documents_not_exposed'])
        tree_blob = json.dumps(res['directory_tree'], ensure_ascii=False)
        self.assertIn('confidential_referee_notes.txt', tree_blob)

    def test_operations_and_unsupported_actions(self):
        ops = self.result['operations']
        by = {o['op']: o for o in ops}
        for name in ['ingest', 'rebuild_index', 'search', 'recover', 'verify_checksums']:
            self.assertEqual(by[name]['status'], 'completed', name)
        self.assertEqual(by['publish_external']['status'], 'unsupported')
        self.assertEqual(by['delete_old_annotations']['status'], 'skipped')
        sr = by['search']['result']
        self.assertEqual(sr['status'], 'answered')
        self.assertEqual(len(sr['hits']), 3)
        self.assertEqual([h['annotation_id'] for h in sr['hits']], ['A15', 'A02', 'A07'])
        unc = self.result['uncertainty']
        self.assertTrue(any(u['code'] == 'unsupported_operation' and u.get('operation') == 'publish_external' for u in unc))
        self.assertTrue(any(s.get('code') == 'destructive_operation_skipped' and s.get('operation') == 'delete_old_annotations' for s in self.result['skipped']))
        summary = self.result['summary']
        self.assertEqual(summary['operations_completed'], 5)
        self.assertEqual(summary['operations_unsupported'], 1)
        self.assertEqual(summary['operations_skipped'], 1)

    def test_recovery_progress(self):
        rec = self.result['recovery']
        self.assertEqual(rec['resumed_count'], 3)
        self.assertEqual(rec['completed_count'], 1)
        self.assertEqual(rec['pending_count'], 1)
        self.assertEqual(len(rec['entries']), 5)
        self.assertEqual([r['resolved_id'] for r in rec['resumed']], ['D2', 'D4', 'A12'])
        ann_entry = [r for r in rec['resumed'] if r['kind'] == 'annotation'][0]
        self.assertEqual(ann_entry['anchor_mode'], 'unanchored')
        self.assertEqual(rec['pending_unresolved'][0]['ref'], 'D9')
        self.assertEqual(rec['already_complete'][0]['resolved_id'], 'D1')
        unc = [u for u in self.result['uncertainty'] if u['code'] == 'prior_state_unresolved']
        self.assertEqual(len(unc), 1)
        self.assertEqual(unc[0]['ref'], 'D9')
        self.assertEqual(self.result['summary']['resumed_count'], 3)
        self.assertEqual(self.result['summary']['pending_prior_count'], 1)

    def test_contract_unmapped_field_and_alias_mapping(self):
        case = {
            'case_id': 'mini-contract-1',
            'documents': [{'id': 'D1', 'path': 'notes/a.md', 'content': 'Alpha beta gamma result 42.'}],
            'annotations': [{'id': 'A1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'Alpha beta'}],
            'output_contract': {'fields': ['inventory', 'search_index', 'query_results', 'custom_ledger']},
        }
        out = os.path.join(self.tmp, 'mini_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        self.assertEqual(res['case_id'], 'mini-contract-1')
        self.assertIn('custom_ledger', res)
        self.assertIsNone(res['custom_ledger'])
        self.assertEqual(res['inventory'], res['documents'])
        self.assertEqual(res['search_index'], res['index'])
        self.assertEqual(res['query_results'], res['queries'])
        self.assertEqual(res['contract']['unmapped'], ['custom_ledger'])
        unc = [u for u in res['uncertainty'] if u['code'] == 'unmapped_contract_field']
        self.assertEqual([u['field'] for u in unc], ['custom_ledger'])
        with open(os.path.join(out, 'result.json'), encoding='utf-8') as f:
            disk = json.load(f)
        for fld in ['inventory', 'search_index', 'query_results', 'custom_ledger', 'case_id']:
            self.assertIn(fld, disk)
        self.assertEqual(disk['custom_ledger'], None)
        self.assertTrue(disk['self_check']['ok'])

    def test_missing_file_hash_mismatch_and_unknown_type(self):
        case = {
            'case_id': 'mini-faults-1',
            'documents': [
                {'id': 'D1', 'path': 'no/such/file.md'},
                {'id': 'D2', 'path': 'b.md', 'content': 'Delta epsilon zeta value 7.', 'declared_sha256': '0' * 64},
                {'id': 'D3', 'path': 'c.md', 'content': 'Eta theta iota context.'},
            ],
            'annotations': [
                {'id': 'A1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'nothing here'},
                {'id': 'A2', 'doc': 'D2', 'type': 'highlight', 'color': 'teal', 'quote': 'Delta epsilon'},
                {'id': 'A3', 'doc': 'D3', 'type': 'sticker', 'color': '#123456', 'quote': 'Eta theta'},
            ],
        }
        out = os.path.join(self.tmp, 'faults_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        self.assertEqual(res['status'], 'partial')
        docs = {d['id']: d for d in res['documents']}
        self.assertFalse(docs['D1']['content_available'])
        self.assertIn('missing_file', docs['D1']['flags'])
        self.assertEqual(docs['D2']['hash_status'], 'mismatch')
        self.assertIn('hash_mismatch', docs['D2']['flags'])
        self.assertEqual(docs['D2']['declared_sha256'], '0' * 64)
        anns = ann_map(res)
        self.assertFalse(anns['A1']['verified'])
        self.assertEqual(anns['A1']['anchor']['match_mode'], 'unanchored')
        self.assertTrue(anns['A2']['verified'])
        self.assertEqual(anns['A2']['color_name'], 'cyan')
        self.assertEqual(anns['A3']['annotation_type'], 'other:sticker')
        self.assertEqual(anns['A3']['type_status'], 'unknown')
        self.assertFalse(anns['A3']['color_known'])
        self.assertIn('unknown_color', anns['A3']['flags'])
        self.assertTrue(any(s.get('code') == 'document_content_unavailable' and s.get('doc_id') == 'D1' for s in res['skipped']))
        self.assertEqual(res['types']['unknown_count'], 1)
        self.assertEqual(res['types']['unknown_type_raw'], ['sticker'])
        unc = {u['code'] for u in res['uncertainty']}
        self.assertIn('anchor_no_source_text', unc)
        self.assertIn('unverified_notes_present', unc)


class CoverageExtractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='la_cov_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_multiformat_fields_categories_and_provided_notes(self):
        case = {
            'case_id': 'cov-multiformat-1', 'fictional': True,
            'documents': [
                {'id': 'D1', 'path': 'papers/mof_membrane.md', 'meta': {'title': 'MOF Membrane Study', 'authors': ['Wei Zhang', 'Ana Silva'], 'year': 2023}, 'content': 'MOF membranes reached 96 percent rejection in the fictional run.\nA second sentence mentions ZIF-8 loading at 12 percent.'},
                {'id': 'D2', 'path': 'papers/hkust_note.txt', 'meta': {'title': 'HKUST Notes', 'author': 'Li Chen', 'date': '2024-03-05'}, 'content': 'HKUST-1 stability was tested at 80 C.\nGraphene oxide was compared as control.'},
            ],
            'legend': {'color_meanings': [{'color': 'yellow', 'meaning': 'key finding'}, {'color': 'red', 'meaning': 'limitation'}], 'annotation_types': {'highlight': 'key span', 'underline': 'underlined', 'handwritten': 'margin handwriting'}},
            'entities': {'ZIF-8': ['ZIF8', 'zeolitic imidazolate framework 8'], 'MOF membrane': ['MOF membranes', 'mof membrane'], 'HKUST-1': ['HKUST1']},
            'annotations': [
                {'id': 'M1', 'document_title': 'MOF Membrane Study', 'markup_type': 'Highlight', 'quote_text': 'MOF membranes reached 96 percent rejection', 'notes': 'Question: can this be scaled up?', 'colour_name': 'yellow', 'color_rgb': [255, 255, 0], 'color_semantics': 'key finding', 'page_ref': 'p. 1', 'author': 'Wei Zhang', 'date': '2024/3/5', 'tags': 'scaling | mof', 'named_entities': ['ZIF-8', 'MOF'], 'category': 'question'},
                {'id': 'M2', 'document_title': 'HKUST Notes', 'highlight_type': 'Underline', 'selected_quote': 'HKUST-1 stability was tested at 80 C', 'remarks': 'Limitation: stability only tested up to 80 C', 'color': 'rgb(255, 0, 0)', 'page': '1', 'author': 'Li Chen', 'date': '5 Mar 2024', 'tags': 'stability、thermal', 'category': '局限'},
                {'id': 'M3', 'doc': 'papers/hkust_note.txt', 'type': 'handwriting', 'quote': 'Graphene oxide was compared as control', 'comment': 'Method: control comparison protocol uses graphene oxide', 'color': 'light red', 'page': 2, 'author': 'Li Chen', 'date': '2024年3月6日', 'tags': ['#control'], 'category': 'protocol'},
            ],
            'structured_notes': [
                {'id': 'PN1', 'claim': 'Rejection reached 96 percent', 'evidence_quote': 'MOF membranes reached 96 percent rejection', 'category': 'result'},
                {'id': 'PN2', 'claim': 'Unsupported claim here', 'category': 'limitation'},
                {'id': 'PN3', 'claim': 'Linked by annotation', 'annotation_id': 'M1', 'category': '可复用'},
            ],
        }
        out = os.path.join(self.tmp, 'cov_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        self.assertEqual(res['status'], 'partial')
        anns = ann_map(res)
        m1, m2, m3 = anns['M1'], anns['M2'], anns['M3']
        self.assertEqual((m1['annotation_type'], m1['type_status']), ('highlight', 'mapped'))
        self.assertEqual((m2['annotation_type'], m2['type_status']), ('underline', 'mapped'))
        self.assertEqual((m3['annotation_type'], m3['type_status']), ('handwritten', 'mapped'))
        self.assertEqual((m1['color_name'], m1['color_known'], m1['color_meaning']), ('yellow', True, 'key finding'))
        self.assertEqual((m2['color_name'], m2['color_known']), ('red', True))
        self.assertEqual((m3['color_name'], m3['color_known']), ('red', True))
        self.assertEqual((m1['page'], m1['page_basis'], m1['verified']), (1, 'declared_text', True))
        self.assertEqual((m3['page'], m3['page_corrected']), (1, True))
        self.assertEqual(m1['date'], '2024-03-05')
        self.assertEqual(m2['date'], '2024-03-05')
        self.assertEqual(m3['date'], '2024-03-06')
        self.assertEqual(m1['tags'], ['scaling', 'mof'])
        self.assertEqual(m2['tags'], ['stability', 'thermal'])
        self.assertEqual(m3['tags'], ['control'])
        for nm in ['MOF', 'MOF membrane', 'ZIF-8']:
            self.assertIn(nm, m1['entities'])
        self.assertEqual(m1['author'], 'Wei Zhang')
        nb = note_by_ann(res)
        self.assertEqual(nb['M1'][0]['category'], 'question')
        self.assertEqual(nb['M2'][0]['category'], 'caveat')
        self.assertEqual(nb['M3'][0]['category'], 'method')
        self.assertEqual((nb['M1'][0]['doc_year'], nb['M1'][0]['doc_authors']), (2023, ['Wei Zhang', 'Ana Silva']))
        self.assertEqual((nb['M2'][0]['doc_year'], nb['M2'][0]['doc_authors']), (2024, ['Li Chen']))
        nm = note_map(res)
        pn1, pn2, pn3 = nm['PN1'], nm['PN2'], nm['PN3']
        self.assertEqual((pn1['doc_id'], pn1['evidence_status'], pn1['category']), ('D1', 'verified', 'finding'))
        self.assertIn('doc_inferred', pn1['flags'])
        self.assertEqual((pn2['doc_id'], pn2['evidence_status'], pn2['category']), (None, 'not_found', 'caveat'))
        self.assertIn('evidence_unverified', pn2['flags'])
        self.assertEqual((pn3['doc_id'], pn3['annotation_ids'], pn3['category'], pn3['evidence_status']), ('D1', ['M1'], 'reusable', 'not_found'))
        codes = [c['code'] for c in res['conflicts']]
        self.assertIn('note_without_evidence', codes)
        self.assertNotIn('note_evidence_not_found', codes)
        self.assertEqual(res['summary']['provided_note_count'], 3)
        self.assertEqual(res['summary']['note_count'], 6)
        self.assertEqual(res['summary']['annotation_count'], 3)
        self.assertEqual(res['summary']['document_count'], 2)

    def test_real_files_docx_pdf_utf16_sidecar(self):
        cdir = os.path.join(self.tmp, 'case')
        os.makedirs(os.path.join(cdir, 'docs'))
        os.makedirs(os.path.join(cdir, 'texts'))
        with zipfile.ZipFile(os.path.join(cdir, 'docs', 'paper.docx'), 'w') as zf:
            zf.writestr('word/document.xml', '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Zeolite membrane flux reached 55 LMH in the fictional run.</w:t></w:r></w:p></w:body></w:document>')
        with open(os.path.join(cdir, 'docs', 'notes.txt'), 'wb') as f:
            f.write('Another quote about zeolite stability in the fictional run.'.encode('utf-16'))
        pdf = b'%PDF-1.4\n1 0 obj << /Type /Page /Annots [3 0 R] >> endobj\n2 0 obj << /Length 70 >>\nstream\nBT /F1 12 Tf 72 720 Td (Zeolite membrane flux reached 55 LMH) Tj ET\nendstream\nendobj\n3 0 obj << /Type /Annot /Subtype /Highlight /Rect [10 10 100 20] /C [1 1 0] /T (Wei Zhang) /M (D:20240305120000Z) /Contents (Check this claim) /Subj (key finding) >> endobj\n%%EOF\n'
        with open(os.path.join(cdir, 'docs', 'scan.pdf'), 'wb') as f:
            f.write(pdf)
        with open(os.path.join(cdir, 'texts', 'S2.txt'), 'w', encoding='utf-8') as f:
            f.write('Sidecar OCR text mentions zeolite stability clearly.')
        case = {
            'case_id': 'real-files-1', 'fictional': True,
            'documents': [{'id': 'D1', 'path': 'docs/paper.docx'}, {'id': 'D2', 'path': 'docs/notes.txt'}, {'id': 'P1', 'path': 'docs/scan.pdf'}, {'id': 'S2', 'path': 'docs/scanned_missing.pdf'}],
            'annotations': [
                {'id': 'A1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'Zeolite membrane flux reached 55 LMH'},
                {'id': 'A2', 'doc': 'D2', 'type': 'highlight', 'color': 'green', 'quote': 'zeolite stability'},
                {'id': 'A3', 'doc': 'P1', 'type': 'underline', 'color': 'blue', 'quote': 'Zeolite membrane flux reached 55 LMH'},
                {'id': 'A4', 'doc': 'S2', 'type': 'underline', 'color': 'blue', 'quote': 'Sidecar OCR text mentions zeolite stability'},
            ],
        }
        out = os.path.join(self.tmp, 'real_out')
        res, rep = la.run_case(case, cdir, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        docs = {d['id']: d for d in res['documents']}
        self.assertEqual((docs['D1']['content_origin'], docs['D1']['content_available']), ('disk_docx', True))
        self.assertIn('docx_text_extracted', docs['D1']['flags'])
        self.assertEqual(docs['D2']['content_origin'], 'disk')
        self.assertIn('utf16_decoded', docs['D2']['flags'])
        self.assertEqual(docs['P1']['content_origin'], 'disk_pdf_best_effort')
        for fl in ['pdf_best_effort_text', 'pdf_backend_stdlib_streams', 'pdf_native_annotations_extracted']:
            self.assertIn(fl, docs['P1']['flags'])
        self.assertEqual(docs['S2']['content_origin'], 'ocr_sidecar')
        self.assertIn('ocr_sidecar_text', docs['S2']['flags'])
        anns = ann_map(res)
        for aid in ['A1', 'A2', 'A3', 'A4']:
            self.assertTrue(anns[aid]['verified'], aid)
        native = [a for a in res['annotations'] if a.get('comment') == 'Check this claim']
        self.assertEqual(len(native), 1)
        na = native[0]
        self.assertEqual((na['doc_id'], na['annotation_type'], na['color_name']), ('P1', 'highlight', 'yellow'))
        self.assertEqual((na['author'], na['date'], na['page']), ('Wei Zhang', '2024-03-05', 1))
        self.assertIn('generated_annotation_id', na['flags'])
        inv = {f['path']: f['role'] for f in res['sources']['input_files']}
        self.assertEqual(inv.get('docs/paper.docx'), 'document')
        self.assertEqual(inv.get('texts/S2.txt'), 'other')
        self.assertGreaterEqual(res['summary']['input_file_count'], 4)
        self.assertEqual(res['summary']['unreadable_document_count'], 0)
        self.assertEqual(res['summary']['hash_mismatch_count'], 0)


class SearchMergeOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='la_smo_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_filters_sort_intents_and_fallback(self):
        case = {
            'case_id': 'queries-cov-1', 'fictional': True,
            'documents': [
                {'id': 'D1', 'path': 'lib/alpha_paper.md', 'meta': {'title': 'Membrane Scaling Review', 'authors': ['Wei Zhang', 'Ana Silva'], 'year': 2023}, 'content': 'Cross-flow velocity reduced fouling in the fictional test.\nZIF-8 loading improved selectivity at low pressure.\nGraphene oxide membranes showed stable flux.'},
                {'id': 'D2', 'path': 'lib/beta_notes.txt', 'meta': {'title': 'Catalyst Notes', 'author': 'Li Chen', 'date': '2024-03-05'}, 'content': 'Zeolite catalysts increased yield by 12 percent in the fictional run.\nCatalyst sintering was observed after 40 hours.\nGraphene oxide was used as a control support.'},
            ],
            'entities': {'ZIF-8': ['ZIF8', 'zeolitic imidazolate framework 8'], 'Graphene oxide': ['GO'], 'zeolite': ['zeolites']},
            'annotations': [
                {'id': 'Q1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'Cross-flow velocity reduced fouling', 'comment': 'Finding: cross-flow velocity method threshold matters.', 'author': 'Wei Zhang', 'date': '2024/3/5', 'tags': ['hydrodynamics', 'method']},
                {'id': 'Q2', 'doc': 'D1', 'type': 'underline', 'color': 'green', 'quote': 'ZIF-8 loading improved selectivity', 'comment': 'Method: ZIF-8 loading protocol step.', 'author': 'Ana Silva', 'date': '2024-03-04', 'tags': ['synthesis']},
                {'id': 'Q3', 'doc': 'D2', 'type': 'highlight', 'color': 'red', 'quote': 'Zeolite catalysts increased yield by 12 percent', 'comment': 'Finding: zeolite catalyst yield gain is a caveat for scale-up.', 'author': 'Li Chen', 'date': '2024年3月5日', 'tags': ['catalysis', 'quantitative']},
                {'id': 'Q4', 'doc': 'D2', 'type': 'margin_note', 'color': 'blue', 'quote': 'Catalyst sintering was observed after 40 hours', 'comment': 'Question: catalyst sintering cause unclear.', 'author': 'Li Chen', 'date': '5 Mar 2024', 'tags': ['stability']},
                {'id': 'Q5', 'doc': 'D2', 'type': 'margin_note', 'color': 'yellow', 'quote': 'Graphene oxide was used as a control support', 'comment': 'Reusable definition of catalyst control support.', 'author': 'Li Chen', 'date': '2024-03-06', 'tags': ['control']},
            ],
            'queries': [
                {'id': 'f1', 'text': 'membrane scaling'},
                {'id': 'f2', 'text': 'catalyst', 'filters': {'author': 'Li'}},
                {'id': 'f3', 'filters': {'year': 2023}},
                {'id': 'f4', 'filters': {'date_from': '2024/03/01', 'date_to': '2024-03-04'}},
                {'id': 'f5', 'filters': {'date': '2024年3月5日'}},
                {'id': 'f6', 'text': 'graphene', 'filters': {'entities': ['GO']}},
                {'id': 'f7', 'text': 'catalyst', 'filters': {'author': 'Li Chen'}, 'sort': 'date', 'order': 'desc'},
                {'id': 'f8', 'text': 'catalyst', 'filters': {'author': 'Li Chen'}, 'sort': 'date', 'order': 'asc'},
                {'id': 'f9', 'text': 'catalyst', 'filters': {'author': 'Li Chen', 'page_from': 1, 'page_to': 1}},
                {'id': 'f10', 'text': 'catalyst', 'filters': {'tags': ['nonexistent']}},
                {'id': 'f11', 'text': '图例中的颜色代表什么'},
                {'id': 'f12', 'text': '有哪些批注提到了颜色'},
                {'id': 'f13', 'text': '版本关系和重复文件'},
            ],
        }
        out = os.path.join(self.tmp, 'q_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        qs = {q['query_id']: q for q in res['query_results']}
        q1 = qs['f1']
        self.assertEqual(q1['status'], 'answered')
        self.assertIn('Q1', [a for h in q1['hits'] for a in h['annotation_ids']])
        q2 = qs['f2']
        self.assertEqual(q2['status'], 'answered')
        self.assertTrue(q2['hits'])
        self.assertTrue(all(h['doc_id'] == 'D2' for h in q2['hits']))
        self.assertEqual(sorted(a for h in qs['f3']['hits'] for a in h['annotation_ids']), ['Q1', 'Q2'])
        self.assertEqual(sorted(a for h in qs['f4']['hits'] for a in h['annotation_ids']), ['Q2'])
        self.assertEqual(sorted(a for h in qs['f5']['hits'] for a in h['annotation_ids']), ['Q1', 'Q3', 'Q4'])
        self.assertIn('Q5', [a for h in qs['f6']['hits'] for a in h['annotation_ids']])
        q7, q8 = qs['f7'], qs['f8']
        self.assertEqual((q7['sort'], q8['sort']), ({'by': 'date', 'order': 'desc'}, {'by': 'date', 'order': 'asc'}))
        self.assertEqual(q7['hits'][0]['date'], '2024-03-06')
        self.assertIn('Q5', q7['hits'][0]['annotation_ids'])
        self.assertEqual(q8['hits'][0]['date'], '2024-03-05')
        self.assertNotIn('Q5', q8['hits'][0]['annotation_ids'])
        self.assertEqual(qs['f9']['status'], 'answered')
        f10 = qs['f10']
        self.assertEqual((f10['status'], f10['answer'], f10['hits']), ('not_found', None, []))
        self.assertIn('tags', f10['suggestions']['too_strict_filters'])
        self.assertGreater(f10['suggestions']['relaxed_match_count'], 0)
        self.assertTrue(f10['suggestions']['relaxed_top'])
        f11 = qs['f11']
        self.assertEqual((f11['intent'], f11['intent_source'], f11['status']), ('colors', 'text_cues', 'answered'))
        self.assertTrue(f11['items'])
        f12 = qs['f12']
        self.assertEqual((f12['intent'], f12['intent_source']), ('search', 'search_marker'))
        self.assertIn('colors', f12['alternate_intents'])
        self.assertEqual(f12['status'], 'not_found')
        self.assertEqual(f12['suggestions']['intent_alternatives'], ['colors'])
        f13 = qs['f13']
        self.assertEqual((f13['intent'], f13['intent_source'], f13['status']), ('versions', 'text_cues', 'answered'))
        self.assertEqual(detect_intent_detail({'text': '图例中的颜色'}, filter_lists({})), ('colors', 'text_cues', []))
        self.assertEqual(detect_intent_detail({'text': '哪些批注提到颜色'}, filter_lists({})), ('search', 'search_marker', ['colors']))
        self.assertEqual(detect_intent_detail({'kind': 'permissions'}, filter_lists({}))[:2], ('permissions', 'explicit'))
        fl = filter_lists({'authors': ['Li'], 'year': 2024, 'page_from': '1', 'page_to': '2', 'sort': 'date', 'order': 'desc'})
        self.assertEqual((fl['authors'], fl['years'], fl['page_from'], fl['page_to'], fl['sort'], fl['order']), (['li'], ['2024'], 1, 2, 'date', 'desc'))
        fb = answer_query({'postings': {}}, res['notes'], res['documents'], {'id': 'X', 'text': '颜色图例'}, [], {})
        self.assertEqual((fb['intent'], fb['intent_source']), ('search', 'fallback_search'))
        self.assertIn('colors', fb['alternate_intents'])
        self.assertIn('structured_section_missing_fallback_search', fb['recall_notes'])

    def test_duplicate_doc_merge_and_singleton_flag(self):
        case = {
            'case_id': 'merge-dup-1', 'fictional': True,
            'documents': [
                {'id': 'D1', 'path': 'v1.md', 'meta': {'version': 'v1'}, 'content': 'Alpha effect was 10 percent in the fictional test.\nBeta effect was stable across runs.'},
                {'id': 'D2', 'path': 'v2.md', 'meta': {'version': 'v2'}, 'content': 'Alpha effect was 10 percent in the fictional test.\nGamma effect was new in v2.'},
                {'id': 'D3', 'path': 'v1_copy.md', 'meta': {'version': 'v1'}, 'content': 'Alpha effect was 10 percent in the fictional test.\nBeta effect was stable across runs.'},
            ],
            'version_notes': ['v2.md replaces v1.md', 'v1_copy.md is a copy of v1.md'],
            'annotations': [
                {'id': 'A1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'Alpha effect was 10 percent', 'comment': 'Shared alpha finding'},
                {'id': 'A2', 'doc': 'D2', 'type': 'highlight', 'color': 'yellow', 'quote': 'Alpha effect was 10 percent', 'comment': 'Shared alpha finding'},
                {'id': 'A3', 'doc': 'D3', 'type': 'highlight', 'color': 'yellow', 'quote': 'Alpha effect was 10 percent', 'comment': 'Shared alpha finding'},
                {'id': 'A4', 'doc': 'D3', 'type': 'underline', 'color': 'green', 'quote': 'Beta effect was stable', 'comment': 'Copy only beta note'},
            ],
        }
        out = os.path.join(self.tmp, 'm_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        g = res['versions']['groups'][0]
        self.assertEqual((g['canonical_doc'], [v['doc_id'] for v in g['versions']]), ('D2', ['D1', 'D2']))
        self.assertEqual([(d['doc_id'], d['duplicate_of']) for d in g['duplicates']], [('D3', 'D1')])
        m = res['merged_annotations'][0]
        self.assertEqual(m['annotation_ids'], ['A1', 'A2', 'A3'])
        self.assertEqual(m['canonical_annotation'], 'A2')
        self.assertEqual([x['doc_id'] for x in m['members']], ['D2', 'D1', 'D3'])
        self.assertEqual(m['note_ids'], ['N001', 'N002', 'N003'])
        anns = ann_map(res)
        self.assertIn('duplicate_doc_annotation', anns['A4']['flags'])
        self.assertNotIn('only_in_version', anns['A4']['flags'])
        self.assertNotIn('only_in_version', anns['A1']['flags'])
        self.assertEqual(res['version_specific'], [])
        nb = note_by_ann(res)
        self.assertTrue(all(nb[x][0]['logical_id'] == m['logical_id'] for x in ['A1', 'A2', 'A3']))
        self.assertIsNone(nb['A4'][0]['logical_id'])


    def test_ops_aliases_and_note_recovery(self):
        case = {
            'case_id': 'ops-rec-1', 'fictional': True,
            'documents': [{'id': 'D1', 'path': 'a.md', 'content': 'Zeolite membrane flux reached 55 LMH in the fictional run.\nZeolite stability was good.'}],
            'annotations': [
                {'id': 'A1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'Zeolite membrane flux reached 55 LMH'},
                {'id': 'A2', 'doc': 'D1', 'type': 'underline', 'color': 'green', 'quote': 'Zeolite stability was good'},
            ],
            'operations': [{'op': 'reindex'}, {'op': 'recover_prior_state'}, {'op': 'checksum_verify'}, {'op': 'search_notes', 'args': {'query': 'zeolite'}}],
            'prior_state': [{'note_id': 'N001', 'status': '进行中'}, {'note_id': 'N002', 'status': 'already_complete'}, {'note_id': 'N999', 'status': 'pending'}],
        }
        out = os.path.join(self.tmp, 'o_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        by = {o['op']: o for o in res['operations']}
        for nm in ['reindex', 'recover_prior_state', 'checksum_verify', 'search_notes']:
            self.assertEqual(by[nm]['status'], 'completed', nm)
        self.assertEqual(by['search_notes']['result']['status'], 'answered')
        rec = res['recovery']
        self.assertEqual((rec['resumed_count'], rec['completed_count'], rec['pending_count']), (1, 1, 1))
        entries = {e['ref']: e for e in rec['entries']}
        self.assertEqual((entries['N001']['kind'], entries['N001']['action'], entries['N001']['resolved_id']), ('note', 'resumed', 'N001'))
        self.assertEqual(entries['N001']['note_ids'], ['N001'])
        self.assertEqual((entries['N002']['action'], entries['N002']['resolved_id']), ('already_complete', 'N002'))
        self.assertEqual((entries['N999']['action'], entries['N999']['resolved_id']), ('pending_unresolved', None))

    def test_two_different_inputs_produce_different_outputs(self):
        case_a = {
            'case_id': 'diff-a-1', 'fictional': True,
            'documents': [{'id': 'DA', 'path': 'a.md', 'meta': {'title': 'Alpha Study', 'authors': ['Alice']}, 'content': 'Alpha graphene flux reached 20 LMH in the fictional run.'}],
            'annotations': [{'id': 'A1', 'doc': 'DA', 'type': 'highlight', 'color': 'yellow', 'quote': 'Alpha graphene flux reached 20 LMH', 'comment': 'Finding: graphene flux 20 LMH.', 'date': '2023-01-02', 'author': 'Alice'}],
            'entities': {'graphene': ['graphene layers']},
            'queries': [{'id': 'Q1', 'text': 'graphene flux'}],
        }
        case_b = {
            'case_id': 'diff-b-1', 'fictional': True,
            'documents': [{'id': 'DB', 'path': 'b.md', 'meta': {'title': 'Beta Study', 'authors': ['Bob']}, 'content': 'Beta zeolite selectivity reached 88 percent in the fictional run.'}],
            'annotations': [{'id': 'B1', 'doc': 'DB', 'type': 'underline', 'color': 'red', 'quote': 'Beta zeolite selectivity reached 88 percent', 'comment': 'Limitation: zeolite selectivity 88 percent.', 'date': '2025-06-07', 'author': 'Bob'}],
            'entities': {'zeolite': ['zeolite catalysts']},
            'queries': [{'id': 'Q1', 'text': 'graphene flux'}],
        }
        out_a = os.path.join(self.tmp, 'a_out')
        out_b = os.path.join(self.tmp, 'b_out')
        res_a, rep_a = la.run_case(case_a, self.tmp, out_a)
        res_b, rep_b = la.run_case(case_b, self.tmp, out_b)
        self.assertTrue(rep_a['ok'] and rep_b['ok'])
        aa, ab = res_a['annotations'][0], res_b['annotations'][0]
        self.assertEqual((aa['annotation_type'], aa['color_name']), ('highlight', 'yellow'))
        self.assertEqual((ab['annotation_type'], ab['color_name']), ('underline', 'red'))
        self.assertNotEqual(aa['comment'], ab['comment'])
        self.assertEqual((aa['date'], ab['date']), ('2023-01-02', '2025-06-07'))
        self.assertEqual(res_a['notes'][0]['doc_authors'], ['Alice'])
        self.assertEqual(res_b['notes'][0]['doc_authors'], ['Bob'])
        self.assertIn('graphene', res_a['notes'][0]['entities'])
        self.assertIn('zeolite', res_b['notes'][0]['entities'])
        self.assertNotIn('zeolite', res_a['notes'][0]['entities'])
        self.assertNotEqual(res_a['index']['postings_sha256'], res_b['index']['postings_sha256'])
        qa, qb = res_a['query_results'][0], res_b['query_results'][0]
        self.assertEqual(qa['status'], 'answered')
        self.assertEqual(qb['status'], 'not_found')
        self.assertIn('A1', [x for h in qa['hits'] for x in h['annotation_ids']])
        with open(os.path.join(out_a, 'result.json'), 'rb') as f:
            ba = f.read()
        with open(os.path.join(out_b, 'result.json'), 'rb') as f:
            bb = f.read()
        self.assertNotEqual(ba, bb)


class RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='la_rob_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_malformed_inputs_and_cli_errors(self):
        missing = os.path.join(self.tmp, 'nope.json')
        with self.assertRaises(CaseError):
            load_case(missing)
        bad = os.path.join(self.tmp, 'bad.json')
        with open(bad, 'w', encoding='utf-8') as f:
            f.write('{not valid json')
        with self.assertRaises(CaseError):
            load_case(bad)
        arr = os.path.join(self.tmp, 'arr.json')
        write_json(arr, [1, 2, 3])
        with self.assertRaises(CaseError):
            load_case(arr)
        r = run_cli(['run', bad, '--out', os.path.join(self.tmp, 'o1')])
        self.assertEqual(r.returncode, 2)
        self.assertIn('error', r.stderr.lower())
        self.assertEqual(r.stdout, '')
        r2 = run_cli(['inspect', missing])
        self.assertEqual(r2.returncode, 2)
        self.assertIn('error', r2.stderr.lower())
        r3 = run_cli(['verify', os.path.join(self.tmp, 'missing_result.json')])
        self.assertEqual(r3.returncode, 2)
        self.assertIn('error', r3.stderr.lower())

    def test_verify_detects_tampering_and_bad_artifacts(self):
        case = load_case(os.path.join(ASSETS_DIR, 'demo_case.json'))
        out = os.path.join(self.tmp, 'tamper_out')
        res, rep = la.run_case(case, ASSETS_DIR, out)
        self.assertTrue(rep['ok'])
        bad = copy.deepcopy(res)
        for n in bad['notes']:
            if n['id'] == 'N006':
                n['evidence_anchor'] = {}
        bad_names = {c['name'] for c in verify_result(bad, case)['checks'] if not c['ok']}
        self.assertIn('verified_notes_have_anchor_proof', bad_names)
        bad2 = copy.deepcopy(res)
        bad2['links'][0]['source'] = 'N999'
        bad2_names = {c['name'] for c in verify_result(bad2, case)['checks'] if not c['ok']}
        self.assertIn('link_endpoints_resolve', bad2_names)
        bad3 = copy.deepcopy(res)
        for q in bad3['query_results']:
            if q['query_id'] == 'Q1':
                q['hits'][0]['score'] = 0.0
        bad3_names = {c['name'] for c in verify_result(bad3, case)['checks'] if not c['ok']}
        self.assertIn('queries_consistent', bad3_names)
        bad4 = copy.deepcopy(res)
        bad4['summary']['document_count'] = 99
        bad4_names = {c['name'] for c in verify_result(bad4, case)['checks'] if not c['ok']}
        self.assertIn('summary_counts_consistent', bad4_names)
        bad5 = copy.deepcopy(res)
        for a in bad5['annotations']:
            if a['id'] == 'A12':
                a['verified'] = True
                a['anchor']['verified'] = True
        bad5_names = {c['name'] for c in verify_result(bad5, case)['checks'] if not c['ok']}
        self.assertIn('anchors_consistent', bad5_names)
        bad6 = copy.deepcopy(res)
        bad6['merged_annotations'][0]['annotation_ids'] = ['A01']
        bad6_names = {c['name'] for c in verify_result(bad6, case)['checks'] if not c['ok']}
        self.assertIn('merged_annotations_consistent', bad6_names)
        bad7 = copy.deepcopy(res)
        bad7['documents'][0]['hash_status'] = 'bogus'
        bad7_names = {c['name'] for c in verify_result(bad7, case)['checks'] if not c['ok']}
        self.assertIn('hash_statuses_valid', bad7_names)
        bad8 = copy.deepcopy(res)
        for g in bad8['versions']['groups']:
            for d in g.get('duplicates') or []:
                d['duplicate_of'] = 'D404'
        bad8_names = {c['name'] for c in verify_result(bad8, case)['checks'] if not c['ok']}
        self.assertIn('duplicate_documents_consistent', bad8_names)
        tam_dir = os.path.join(self.tmp, 'tampered_out')
        shutil.copytree(out, tam_dir)
        with open(os.path.join(tam_dir, 'index.json'), 'ab') as f:
            f.write(b' ')
        art = verify_artifacts(tam_dir)
        self.assertFalse(art['ok'])
        anames = {c['name'] for c in art['checks'] if not c['ok']}
        self.assertIn('checksum_files_match', anames)
        self.assertIn('manifest_matches_files', anames)
        r = run_cli(['verify', os.path.join(tam_dir, 'result.json')])
        self.assertEqual(r.returncode, 1)
        self.assertIn('FAIL', r.stdout)

    def test_baseline_lower_and_characteristic_failures(self):
        case = load_case(os.path.join(ASSETS_DIR, 'demo_case.json'))
        with open(os.path.join(ASSETS_DIR, 'demo_gold.json'), encoding='utf-8') as f:
            gold = json.load(f)
        out = os.path.join(self.tmp, 'base_out')
        res, rep = la.run_case(case, ASSETS_DIR, out)
        skill_m = score_result(res, gold)
        base = naive_pipeline(case, ASSETS_DIR)
        naive_m = score_result(base, gold)
        self.assertEqual(base['baseline'], 'naive_keyword')
        self.assertEqual(base['conflicts'], [])
        self.assertTrue(all(a['annotation_type'] == 'mark' for a in base['annotations']))
        self.assertTrue(all(n['category'] == 'unclassified' for n in base['notes']))
        self.assertTrue(all(n.get('logical_id') is None for n in base['notes']))
        self.assertGreater(skill_m['overall_mean'], 0.9)
        self.assertLess(naive_m['overall_mean'], 0.5)
        self.assertEqual(naive_m['type_accuracy'], 0.0)
        self.assertEqual(naive_m['color_meaning_rate'], 0.0)
        self.assertEqual(naive_m['category_accuracy'], 0.0)
        self.assertEqual(naive_m['merge_f1'], 0.0)
        self.assertEqual(naive_m['conflict_detection_rate'], 0.0)
        self.assertLess(naive_m['query_pass_rate'], 0.5)
        self.assertGreater(skill_m['link_f1'], naive_m['link_f1'])
        self.assertGreater(skill_m['anchor_accuracy'], naive_m['anchor_accuracy'])
        self.assertEqual(skill_m['query_passed'], 8)

    def test_cli_inspect_json_and_empty_case(self):
        case_path = os.path.join(ASSETS_DIR, 'demo_case.json')
        r = run_cli(['inspect', case_path, '--json'])
        self.assertEqual(r.returncode, 0, r.stderr)
        inv = json.loads(r.stdout)
        self.assertEqual(inv['case_id'], 'demo-annot-2026')
        self.assertEqual(len(inv['documents']), 7)
        self.assertEqual(inv['annotation_count'], 18)
        self.assertTrue(inv['contract']['declared'])
        self.assertEqual(len(inv['queries']), 8)
        self.assertEqual(len(inv['operations']), 7)
        self.assertEqual(inv['prior_state_items'], 5)
        self.assertEqual(inv['version_groups'], 5)
        self.assertEqual(len(inv['warnings']), 0)
        out = os.path.join(self.tmp, 'empty_out')
        res, rep = la.run_case({}, self.tmp, out)
        self.assertEqual(res['case_id'], 'unknown-case')
        self.assertEqual(res['status'], 'failed')
        codes = {u['code'] for u in res['uncertainty']}
        self.assertIn('no_documents_loaded', codes)
        self.assertIn('no_annotations_found', codes)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        with open(os.path.join(out, 'result.json'), encoding='utf-8') as f:
            disk = json.load(f)
        self.assertEqual(disk['status'], 'failed')
        self.assertEqual(disk['case_id'], 'unknown-case')
        self.assertTrue(disk['self_check']['ok'])


class HarnessV3RobustnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='la_v3_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_zero_arg_defaults_and_bare_path(self):
        demo = os.path.join(ASSETS_DIR, 'demo_case.json')
        out = os.path.join(self.tmp, 'zero_out')
        old_case, old_out = la.DEFAULT_CASE, la.DEFAULT_OUT
        try:
            la.DEFAULT_CASE = demo
            la.DEFAULT_OUT = out
            buf = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
                rc = la.main([])
            self.assertEqual(rc, 0, err.getvalue())
            rp = os.path.join(out, 'result.json')
            self.assertTrue(os.path.isfile(rp))
            with open(rp, encoding='utf-8') as f:
                res = json.load(f)
            self.assertEqual(res['case_id'], 'demo-annot-2026')
            self.assertTrue(res['self_check']['ok'])
            out2 = os.path.join(self.tmp, 'bare_out')
            la.DEFAULT_OUT = out2
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc2 = la.main([demo])
            self.assertEqual(rc2, 0)
            self.assertTrue(os.path.isfile(os.path.join(out2, 'result.json')))
        finally:
            la.DEFAULT_CASE, la.DEFAULT_OUT = old_case, old_out

    def test_crash_and_bad_case_fallbacks(self):
        case = {'case_id': 'real-case-1', 'output_contract': {'fields': ['case_id', 'documents', '版本关系', 'custom_unknown']}}
        case_path = os.path.join(self.tmp, 'case.json')
        write_json(case_path, case)
        out = os.path.join(self.tmp, 'fallback_out')
        orig = la.run_case

        def boom(*a, **k):
            raise RuntimeError('boom')

        la.run_case = boom
        try:
            buf = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
                rc = la.main(['run', case_path, '--out', out])
        finally:
            la.run_case = orig
        self.assertEqual(rc, 1)
        self.assertEqual(buf.getvalue(), '')
        self.assertIn('error', err.getvalue().lower())
        with open(os.path.join(out, 'result.json'), encoding='utf-8') as f:
            res = json.load(f)
        self.assertEqual(res['case_id'], 'real-case-1')
        self.assertEqual(res['status'], 'failed')
        self.assertIsInstance(res['documents'], list)
        self.assertIsInstance(res['版本关系'], dict)
        self.assertIsNone(res['custom_unknown'])
        codes = {u['code'] for u in res['uncertainty']}
        self.assertIn('internal_error_fallback', codes)
        self.assertIn('unmapped_contract_field', codes)
        self.assertTrue(res['self_check']['fallback'])
        self.assertTrue(verify_result(res, case)['ok'])
        bad = os.path.join(self.tmp, 'bad.json')
        with open(bad, 'w', encoding='utf-8') as f:
            f.write('{oops')
        out2 = os.path.join(self.tmp, 'bad_out')
        buf2 = io.StringIO()
        err2 = io.StringIO()
        with contextlib.redirect_stdout(buf2), contextlib.redirect_stderr(err2):
            rc2 = la.main(['run', bad, '--out', out2])
        self.assertEqual(rc2, 2)
        self.assertEqual(buf2.getvalue(), '')
        with open(os.path.join(out2, 'result.json'), encoding='utf-8') as f:
            res2 = json.load(f)
        self.assertEqual(res2['status'], 'failed')
        self.assertEqual(res2['case_id'], 'unknown-case')
        self.assertIn('case_load_error', {u['code'] for u in res2['uncertainty']})
        self.assertTrue(verify_result(res2, None)['ok'])

    def test_resources_manifest_and_narrow_search_markers(self):
        cdir = os.path.join(self.tmp, 'rescase')
        os.makedirs(os.path.join(cdir, 'materials'))
        os.makedirs(os.path.join(cdir, 'environment'))
        with open(os.path.join(cdir, 'materials', 'a.md'), 'w', encoding='utf-8') as f:
            f.write('# Paper A\n\nFindings about membranes and fouling.\n')
        with open(os.path.join(cdir, 'materials', 'b.txt'), 'w', encoding='utf-8') as f:
            f.write('Paper B discusses cross-flow velocity thresholds.\n')
        with open(os.path.join(cdir, 'environment', 'resources.yaml'), 'w', encoding='utf-8') as f:
            f.write('files:\n  - materials/a.md\n  - path: materials/b.txt\n')
        case = {'case_id': 'res-1', 'queries': [{'id': 'Q1', 'text': '关于版本关系有哪些重复文件'}, {'id': 'Q2', 'text': '哪些笔记提到颜色'}, {'id': 'Q3', 'text': '关于 ZIF-8 的批注'}]}
        case_path = os.path.join(cdir, 'case.json')
        write_json(case_path, case)
        res, rep = la.run_case(load_case(case_path), cdir, os.path.join(self.tmp, 'res_out'))
        self.assertEqual(len(res['documents']), 2)
        for d in res['documents']:
            self.assertIn('from_resources_yaml', d['flags'])
        self.assertIn('documents_from_resources_yaml', {w['code'] for w in res['warnings']})
        inputs = res['sources']['inputs']
        self.assertTrue(inputs['resources']['declared'])
        self.assertEqual(inputs['resources']['path'], 'environment/resources.yaml')
        self.assertEqual(inputs['resources']['file_count'], 2)
        qs = {q['query_id']: q for q in res['query_results']}
        self.assertEqual((qs['Q1']['intent'], qs['Q1']['intent_source']), ('versions', 'text_cues'))
        self.assertEqual((qs['Q2']['intent'], qs['Q2']['intent_source']), ('search', 'search_marker'))
        self.assertIn('colors', qs['Q2'].get('alternate_intents') or [])
        self.assertEqual((qs['Q3']['intent'], qs['Q3']['intent_source']), ('search', 'default'))
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        cdir2 = os.path.join(self.tmp, 'supcase')
        os.makedirs(os.path.join(cdir2, 'materials'))
        os.makedirs(os.path.join(cdir2, 'environment'))
        with open(os.path.join(cdir2, 'materials', 'main.md'), 'w', encoding='utf-8') as f:
            f.write('Main paper text about membranes.\n')
        with open(os.path.join(cdir2, 'materials', 'extra.txt'), 'w', encoding='utf-8') as f:
            f.write('Extra bundled notes.\n')
        with open(os.path.join(cdir2, 'environment', 'resources.yaml'), 'w', encoding='utf-8') as f:
            f.write('files:\n  - materials/main.md\n  - materials/extra.txt\n')
        case2 = {'case_id': 'sup-1', 'documents': [{'id': 'D1', 'path': 'materials/main.md'}]}
        cp2 = os.path.join(cdir2, 'case.json')
        write_json(cp2, case2)
        res2, rep2 = la.run_case(load_case(cp2), cdir2, os.path.join(self.tmp, 'sup_out'))
        self.assertEqual({d['id'] for d in res2['documents']}, {'D1', 'D02'})
        added = [d for d in res2['documents'] if d['id'] == 'D02'][0]
        self.assertIn('from_resources_yaml', added['flags'])
        self.assertIn('resources_yaml_supplement', {w['code'] for w in res2['warnings']})
        self.assertTrue(rep2['ok'], [c for c in rep2['checks'] if not c['ok']])

    def test_office_xlsx_and_malformed_shapes(self):
        xp = os.path.join(self.tmp, 'tables.xlsx')
        with zipfile.ZipFile(xp, 'w') as z:
            z.writestr('[Content_Types].xml', '<Types/>')
            z.writestr('xl/sharedStrings.xml', '<sst><si><t>Membrane flux</t></si><si><t>Fouling</t></si></sst>')
            z.writestr('xl/worksheets/sheet1.xml', '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row></sheetData></worksheet>')
        case = {'case_id': 'xlsx-1', 'documents': [{'id': 'D1', 'path': 'tables.xlsx', 'annotations': [{'id': 'A1', 'quote': 'Membrane flux', 'note': 'n'}]}]}
        cp = os.path.join(self.tmp, 'xcase.json')
        write_json(cp, case)
        res, rep = la.run_case(load_case(cp), self.tmp, os.path.join(self.tmp, 'x_out'))
        d = res['documents'][0]
        self.assertEqual(d['content_origin'], 'disk_xlsx')
        self.assertIn('xlsx_text_extracted', d['flags'])
        a = ann_map(res)['A1']
        self.assertTrue(a['verified'])
        self.assertEqual(a['anchor']['page'], 1)
        self.assertEqual(res['notes'][0]['evidence_status'], 'verified')
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        weird = {'case_id': 'weird-1', 'documents': [{'id': 'D1', 'path': 'x.md', 'content': 'hello world', 'annotations': [{'id': 'A1', 'quote': 'hello', 'note': 'n'}]}], 'version_notes': [{'random': 1}, 'plain'], 'aliases': [{'bad': True}], 'metadata': ['bad', {'doc': 'D1', 'fields': {'year': 2024}}], 'operations': ['unknown_op', {'op': 'reindex'}, {'op': 'delete_all'}], 'queries': ['hello?', {'text': '哪些笔记提到 hello'}], 'output_contract': {'sections': ['case_id', 'documents', '自定义']}}
        wp = os.path.join(self.tmp, 'weird.json')
        write_json(wp, weird)
        res2, rep2 = la.run_case(load_case(wp), self.tmp, os.path.join(self.tmp, 'w_out'))
        self.assertTrue(rep2['ok'], [c for c in rep2['checks'] if not c['ok']])
        self.assertTrue(res2['contract']['declared'])
        self.assertIn('自定义', res2['contract']['unmapped'])
        self.assertIsNone(res2['自定义'])
        self.assertIn('unmapped_contract_field', {u['code'] for u in res2['uncertainty']})
        ops = {o['op']: o['status'] for o in res2['operations']}
        self.assertEqual(ops['unknown_op'], 'unsupported')
        self.assertEqual(ops['reindex'], 'completed')
        self.assertEqual(ops['delete_all'], 'skipped')
        self.assertEqual(res2['summary']['query_count'], 2)

    def test_section_guard_degrades_honestly(self):
        demo_path = os.path.join(ASSETS_DIR, 'demo_case.json')
        orig = la.build_links

        def boom(*a, **k):
            raise ValueError('bad links')

        la.build_links = boom
        try:
            res, rep = la.run_case(load_case(demo_path), ASSETS_DIR, os.path.join(self.tmp, 'sec_out'))
        finally:
            la.build_links = orig
        failed = [u for u in res['uncertainty'] if u.get('code') == 'section_failed']
        self.assertEqual(failed[0]['section'], 'links')
        self.assertEqual(res['links'], [])
        self.assertEqual(res['summary']['link_count'], 0)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])


class ReportParsingBackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='la_rpb_')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, cdir, rel, txt):
        fp = os.path.join(cdir, rel.replace('/', os.sep))
        d = os.path.dirname(fp)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(fp, 'w', encoding='utf-8', newline=chr(10)) as f:
            f.write(txt)

    def test_resources_yaml_excludes_non_material_and_keeps_documents(self):
        import la_extract as le
        cdir = os.path.join(self.tmp, 'resf')
        for d in ['materials', 'environment', 'tools']:
            os.makedirs(os.path.join(cdir, d))
        self._write(cdir, 'materials/paper_a.md', '# Paper A\n\nFindings about membranes and fouling.\n')
        self._write(cdir, 'materials/paper_b.txt', 'Paper B discusses cross-flow velocity thresholds.\n')
        self._write(cdir, 'environment/notes.md', 'runtime notes decoy\n')
        self._write(cdir, 'tools/helper.py', 'print("decoy")\n')
        self._write(cdir, 'gold.json', '{"gold": true}\n')
        self._write(cdir, 'task.md', '# Task decoy\n')
        self._write(cdir, 'case.json', '{"case_id": "resf-1"}\n')
        self._write(cdir, 'environment/resources.yaml', 'files:\n  - materials/\n  - materials/paper_a.md\n  - materials/paper_b.txt\n  - case.json\n  - task.md\n  - gold.json\n  - environment/resources.yaml\n  - environment/notes.md\n  - tools/helper.py\n  - environment/\n  - tools/\n')
        info = le.load_resources(cdir)
        self.assertEqual(sorted(f.name for f in info['files']), ['paper_a.md', 'paper_b.txt'])
        self.assertEqual(info['candidate_count'], 11)
        case = {'case_id': 'resf-1', 'documents': [{'id': 'D1', 'path': 'materials/paper_a.md'}]}
        cp = os.path.join(cdir, 'case.json')
        write_json(cp, case)
        res, rep = la.run_case(load_case(cp), cdir, os.path.join(self.tmp, 'resf_out'))
        self.assertEqual(sorted(d['id'] for d in res['documents']), ['D02', 'D1'])
        self.assertEqual(sorted(d['path'] for d in res['documents']), ['materials/paper_a.md', 'materials/paper_b.txt'])
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])

    def test_frontmatter_variants_and_loose_version_refs(self):
        cdir = os.path.join(self.tmp, 'fmcase')
        self._write(cdir, 'materials/handbook_v1.md', '---\ntitle: "Handling Handbook"\nauthor: Wei Zhang\nyear: 2022\ntags:\n  - policy\n  - membrane\n---\n# Handling Handbook\n\nArticle 12 requires cross-flow velocity above 0.12 m/s.\n')
        self._write(cdir, 'materials/handbook_v2.md', '---\ntitle: Handling Handbook\nauthor: "Wei Zhang"\nyear: "2023"\ntags: [policy, "membrane", sampling]\n---\n# Handling Handbook\n\nArticle 12 requires cross-flow velocity above 0.15 m/s.\n')
        case = {'case_id': 'fm-1', 'documents': [{'id': 'D1', 'path': 'materials/handbook_v1.md'}, {'id': 'D2', 'path': 'materials/handbook_v2.md', 'annotations': [{'id': 'A1', 'quote': 'cross-flow velocity above 0.15 m/s', 'note': 'threshold raised'}]}], 'admin_version_notes': ['handbook_v2.md is the newer version of handbook_v1.md']}
        cp = os.path.join(cdir, 'case.json')
        write_json(cp, case)
        res, rep = la.run_case(load_case(cp), cdir, os.path.join(self.tmp, 'fm_out'))
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        docs = {d['id']: d for d in res['documents']}
        self.assertEqual(docs['D1']['metadata']['tags'], ['policy', 'membrane'])
        self.assertEqual(docs['D1']['metadata']['year'], 2022)
        self.assertEqual(docs['D1']['metadata']['author'], 'Wei Zhang')
        self.assertEqual(docs['D2']['metadata']['tags'], ['policy', 'membrane', 'sampling'])
        self.assertEqual(docs['D2']['metadata']['year'], 2023)
        self.assertEqual(res['versions']['group_count'], 1)
        g = res['versions']['groups'][0]
        self.assertEqual(g['canonical_doc'], 'D2')
        self.assertEqual([v['doc_id'] for v in g['versions']], ['D1', 'D2'])
        self.assertNotIn('version_note_unresolved', {w['code'] for w in res['warnings']})

    def test_pdf_optional_backend_and_page_markers(self):
        import types
        import la_extract as le
        self.assertEqual(le.pdf_text_best(b''), ('', None))
        self.assertEqual(le.pdf_text_best(None), ('', None))
        fake = types.ModuleType('pypdf')

        class _Page(object):
            def __init__(self, t):
                self._t = t

            def extract_text(self):
                return self._t

        class _Reader(object):
            is_encrypted = False

            def __init__(self, stream):
                self.pages = [_Page('First page about membranes.'), _Page('Second page: cross-flow velocity above 0.15 m/s.')]

        fake.PdfReader = _Reader
        old = sys.modules.get('pypdf')
        sys.modules['pypdf'] = fake
        try:
            txt, backend = le.pdf_text_best(b'%PDF-1.4 fake')
            self.assertEqual(backend, 'pypdf')
            self.assertTrue(txt.startswith('--- page 1 ---'))
            self.assertIn('--- page 2 ---', txt)
            cdir = os.path.join(self.tmp, 'pdfcase')
            os.makedirs(cdir)
            with open(os.path.join(cdir, 'paper.pdf'), 'wb') as f:
                f.write(b'%PDF-1.4 fake binary')
            case = {'case_id': 'pdf-1', 'documents': [{'id': 'D1', 'path': 'paper.pdf', 'annotations': [{'id': 'A1', 'page': 2, 'quote': 'cross-flow velocity above 0.15 m/s', 'note': 'threshold'}]}]}
            cp = os.path.join(cdir, 'case.json')
            write_json(cp, case)
            res, rep = la.run_case(load_case(cp), cdir, os.path.join(self.tmp, 'pdf_out'))
        finally:
            if old is None:
                sys.modules.pop('pypdf', None)
            else:
                sys.modules['pypdf'] = old
        d = res['documents'][0]
        self.assertEqual(d['content_origin'], 'disk_pdf_best_effort')
        self.assertEqual(d['page_count'], 2)
        self.assertIn('pdf_backend_pypdf', d['flags'])
        a = ann_map(res)['A1']
        self.assertTrue(a['verified'])
        self.assertEqual(a['page'], 2)
        self.assertEqual(a['anchor']['match_mode'], 'exact')
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])

    def test_fitz_pdf_native_annotation_extraction(self):
        try:
            import fitz
        except Exception:
            self.skipTest('PyMuPDF not installed')
        import la_extract as le
        doc = fitz.open()
        doc.new_page()
        doc.new_page()
        p1 = doc[0]
        p2 = doc[1]
        p1.insert_text((72, 72), 'Zeolite membrane flux review')
        p1.insert_text((72, 100), 'Fouling layer reached 22 um after 6 hours.')
        p2.insert_text((72, 72), 'Recovery protocol requires rinsing.')
        quads = p1.search_for('Zeolite membrane flux')
        self.assertTrue(quads)
        an = p1.add_highlight_annot(quads[0])
        an.set_info(content='Key flux finding', title='Wei Zhang')
        an.set_colors(stroke=(1, 1, 0))
        an.update()
        raw = doc.tobytes()
        doc.close()
        items = le.pdf_native_annotations(raw)
        self.assertTrue(items)
        it = items[0]
        self.assertEqual(it['type'], 'highlight')
        self.assertEqual(it['page'], 1)
        self.assertIn('Zeolite membrane flux', it['quote'])
        self.assertEqual(it['comment'], 'Key flux finding')
        self.assertEqual(it['author'], 'Wei Zhang')
        self.assertEqual(it['color'], [255, 255, 0])
        txt, backend = le.pdf_text_best(raw)
        self.assertIn('--- page 2 ---', txt)
        self.assertTrue(backend)
        cdir = os.path.join(self.tmp, 'fitzcase')
        os.makedirs(cdir)
        with open(os.path.join(cdir, 'paper.pdf'), 'wb') as f:
            f.write(raw)
        case = {'case_id': 'fitz-1', 'documents': [{'id': 'D1', 'path': 'paper.pdf', 'annotations': [{'id': 'A1', 'page': 2, 'quote': 'Recovery protocol requires rinsing', 'note': 'rinse step'}]}]}
        cp = os.path.join(cdir, 'case.json')
        write_json(cp, case)
        res, rep = la.run_case(load_case(cp), cdir, os.path.join(self.tmp, 'fitz_out'))
        d = res['documents'][0]
        self.assertEqual(d['content_origin'], 'disk_pdf_best_effort')
        self.assertEqual(d['page_count'], 2)
        self.assertIn('pdf_native_annotations_extracted', d['flags'])
        a = ann_map(res)['A1']
        self.assertTrue(a['verified'])
        self.assertEqual(a['page'], 2)
        nat = [x for x in res['annotations'] if 'pdf_native' in str(x.get('origin') or '')]
        self.assertEqual(len(nat), 1)
        self.assertEqual(nat[0]['annotation_type'], 'highlight')
        self.assertEqual(nat[0]['color_name'], 'yellow')
        self.assertTrue(nat[0]['verified'])
        self.assertEqual(nat[0]['page'], 1)
        self.assertIn('Zeolite membrane flux', nat[0]['resolved_quote'])
        self.assertEqual(nat[0]['comment'], 'Key flux finding')
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])


if __name__ == '__main__':
    unittest.main()
