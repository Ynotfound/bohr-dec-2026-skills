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
        for name in ['result.json', 'index.json', 'manifest.json', 'checksums.sha256']:
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        rep = verify_result(res, self.case)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        self.assertTrue(verify_artifacts(self.out)['ok'])

    def test_demo_rerun_is_byte_identical(self):
        out2 = os.path.join(self.tmp, 'out2')
        res2, rep2 = la.run_case(self.case, ASSETS_DIR, out2)
        self.assertEqual(res2['case_id'], self.result['case_id'])
        self.assertTrue(rep2['ok'])
        for name in ['result.json', 'index.json', 'manifest.json', 'checksums.sha256']:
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

    def test_contract_chinese_aliases_and_manifest_forms(self):
        case = {
            'case_id': 'mini-cn-contract-1',
            'documents': [{'id': 'D1', 'path': 'notes/a.md', 'content': 'Alpha beta gamma result 42.'}],
            'annotations': [{'id': 'A1', 'doc': 'D1', 'type': 'highlight', 'color': 'yellow', 'quote': 'Alpha beta'}],
            'output_contract': {'sections': ['文档清单', '批注', '检索结果', 'custom_ledger', '文档清单']},
        }
        out = os.path.join(self.tmp, 'cn_contract_out')
        res, rep = la.run_case(case, self.tmp, out)
        self.assertTrue(rep['ok'], [c for c in rep['checks'] if not c['ok']])
        self.assertEqual(res['contract']['fields'], ['文档清单', '批注', '检索结果', 'custom_ledger'])
        self.assertEqual(res['文档清单'], res['documents'])
        self.assertEqual(res['批注'], res['annotations'])
        self.assertEqual(res['检索结果'], res['query_results'])
        self.assertIsNone(res['custom_ledger'])
        self.assertEqual(res['contract']['unmapped'], ['custom_ledger'])
        from la_extract import parse_contract
        self.assertEqual(parse_contract({'output_contract': {'fields': {'documents': 'x', 'notes': 'y'}}})['fields'], ['documents', 'notes'])
        self.assertEqual(parse_contract({'output_contract': 'notes'})['fields'], ['notes'])
        self.assertEqual(parse_contract({'contract': {'must_include': ['documents', {'name': 'notes'}, 'documents']}})['fields'], ['documents', 'notes'])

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

    def test_error_runs_write_honest_fallback_result(self):
        bad = os.path.join(self.tmp, 'broken.json')
        with open(bad, 'w', encoding='utf-8') as f:
            f.write('{not valid json')
        out = os.path.join(self.tmp, 'fallback_out')
        r = run_cli(['run', bad, '--out', out])
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, '')
        with open(os.path.join(out, 'result.json'), encoding='utf-8') as f:
            fb = json.load(f)
        self.assertEqual(fb['status'], 'failed')
        self.assertEqual(fb['case_id'], 'unknown-case')
        self.assertIn('case_load_error', [u['code'] for u in fb['uncertainty']])
        self.assertTrue(fb['self_check']['fallback'])
        out2 = os.path.join(self.tmp, 'fallback_out2')
        res = la._fallback_result(out2, {'case_id': 'c9', 'output_contract': {'fields': ['documents', 'custom_ledger']}}, 'internal_error_fallback', 'simulated failure')
        self.assertEqual(res['status'], 'failed')
        self.assertEqual(res['case_id'], 'c9')
        self.assertIn('documents', res)
        self.assertIsNone(res['custom_ledger'])
        codes = {u['code'] for u in res['uncertainty']}
        self.assertIn('internal_error_fallback', codes)
        self.assertIn('unmapped_contract_field', codes)
        self.assertTrue(res['self_check']['fallback'])
        self.assertTrue(res['self_check']['ok'])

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


if __name__ == '__main__':
    unittest.main()
