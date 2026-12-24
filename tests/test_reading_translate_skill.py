'''Regression tests for the reading-translate skill (synthetic data only).'''
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / 'skills' / 'reading-translate'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
sys.path.insert(0, str(SCRIPTS))
import rt_lib as R
import rt_cli as C


def sample_bundle():
    return (
        R.read_text(ASSETS / 'sample_source.txt'),
        R.read_text(ASSETS / 'sample_draft.txt'),
        R.load_json(ASSETS / 'sample_glossary.json'),
        R.load_json(ASSETS / 'sample_case.json'),
        R.load_json(ASSETS / 'sample_truth.json')['issues'],
    )


def run_cli(*args):
    cmd = [sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'rt_cli.py')] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf8')


class SegmentationTests(unittest.TestCase):
    def test_sample_segmentation(self):
        src, _, _, _, _ = sample_bundle()
        doc = R.segment(src)
        paras = doc['paragraphs']
        self.assertEqual(len(paras), 12)
        self.assertEqual(doc['pages'], 2)
        self.assertEqual(doc['boilerplate_removed'], ['Journal of Fictional Sensing 12 (2026) 101-109'])
        self.assertEqual(doc['dehyphenated'], 1)
        self.assertEqual([p['id'] for p in paras], ['P%03d' % i for i in range(1, 13)])
        self.assertEqual(paras[0]['kind'], 'heading')
        self.assertEqual(paras[1]['text'], 'Abstract')
        self.assertIn('Lead contamination in drinking water', paras[4]['text'])
        self.assertNotIn('contami-', paras[4]['text'])
        self.assertEqual(paras[9]['kind'], 'caption')
        self.assertEqual(paras[6]['section'], '2. Materials and Methods')
        self.assertEqual(paras[8]['page'], 2)

    def test_cross_page_paragraph_keeps_identity(self):
        text = 'First part of a sentence\n=== PAGE 2 ===\ncontinues on page two.\n'
        doc = R.segment(text)
        self.assertEqual(len(doc['paragraphs']), 1)
        p = doc['paragraphs'][0]
        self.assertEqual(p['pages'], [1, 2])
        self.assertTrue(p['text'].startswith('First part of a sentence continues'))

    def test_dehyphenation_keeps_word_hyphen(self):
        text = 'A membrane is shown here.\n\nThe membrane-\nbased probe works.\n'
        doc = R.segment(text)
        self.assertEqual(doc['dehyphenated'], 0)
        self.assertIn('membrane-based probe', doc['paragraphs'][1]['text'])

    def test_empty_source_raises_readable(self):
        with self.assertRaises(R.RTError) as ctx:
            R.segment('   \n\n ')
        self.assertIn('empty', str(ctx.exception))


class IoErrorTests(unittest.TestCase):
    def test_read_text_rejects_bad_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / 'bad.txt').write_bytes(b'abc\xff\xfe')
            with self.assertRaises(R.RTError) as ctx:
                R.read_text(d / 'bad.txt')
            self.assertIn('UTF-8', str(ctx.exception))
            (d / 'paper.pdf').write_bytes(b'%PDF-1.4 fake')
            with self.assertRaises(R.RTError) as ctx:
                R.read_text(d / 'paper.pdf')
            self.assertIn('PDF', str(ctx.exception))
            (d / 'bin.dat').write_bytes(b'\x00\x01\x02')
            with self.assertRaises(R.RTError) as ctx:
                R.read_text(d / 'bin.dat')
            self.assertIn('binary', str(ctx.exception))
            with self.assertRaises(R.RTError) as ctx:
                R.read_text(d / 'missing.txt')
            self.assertIn('cannot read', str(ctx.exception))

    def test_bad_json_reports_position(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'g.json'
            p.write_text('{"terms": [}', encoding='utf8')
            with self.assertRaises(R.RTError) as ctx:
                R.load_json(p, 'glossary')
            self.assertIn('not valid glossary', str(ctx.exception))

    def test_bom_and_crlf_are_normalised(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 's.txt'
            p.write_bytes('\ufeff# Title\r\n\r\nBody 5 mg/L.\r\n'.encode('utf8'))
            doc = R.segment(R.read_text(p))
            self.assertEqual(len(doc['paragraphs']), 2)
            self.assertEqual(doc['paragraphs'][0]['text'], 'Title')
            self.assertNotIn('\r', doc['paragraphs'][1]['text'])


class GlossaryTests(unittest.TestCase):
    def test_glossary_validation_and_ordering(self):
        entries, errors = R.parse_glossary({'terms': [
            {'source': 'short', 'target': '短'},
            {'source': 'a much longer term', 'target': '长术语'},
            {'source': 'short', 'target': '重复'},
            {'source': 'no-target'},
            'not-an-object',
        ]})
        self.assertEqual(len(entries), 2)
        self.assertEqual([e['source'] for e in entries], ['a much longer term', 'short'])
        self.assertEqual([e['index'] for e in entries], [1, 2])
        self.assertEqual(len(errors), 3)
        with self.assertRaises(R.RTError):
            R.parse_glossary({'nope': 1})

    def test_find_terms_longest_first_no_overlap(self):
        _, _, gl, _, _ = sample_bundle()
        entries, _ = R.parse_glossary(gl)
        by_src = {e['source']: e['index'] for e in entries}
        text = 'Layered membrane sensor and a membrane sensor and Membrane Sensor.'
        hits = R.find_terms(text, entries)
        self.assertEqual(len(hits[by_src['layered membrane sensor']]), 1)
        self.assertEqual(len(hits[by_src['membrane sensor']]), 2)

    def test_term_boundaries_and_case(self):
        entries, _ = R.parse_glossary([{'source': 'pH', 'target': 'pH 值', 'case_sensitive': True}])
        self.assertEqual(len(R.find_terms('the pH value', entries)), 1)
        self.assertEqual(len(R.find_terms('graph theory', entries)), 0)
        self.assertEqual(len(R.find_terms('the ph value', entries)), 0)


class SpanTests(unittest.TestCase):
    def test_extract_spans_mixed(self):
        sp = R.extract_spans('As shown in Fig. 2, $R^2 = 0.998$ with 0.42 µg/L [1, 2] and LMS-7 at -4 °C (50 %).')
        self.assertEqual(dict(sp['math']), {'$R^2=0.998$': 1})
        self.assertEqual(dict(sp['citations']), {'cite:1,2': 1})
        self.assertEqual(dict(sp['refs']), {'fig:2': 1})
        self.assertEqual(dict(sp['acronyms']), {'LMS-7': 1})
        self.assertEqual(set(sp['numbers']), {'0.42', '-4', '50%'})

    def test_number_normalisation(self):
        self.assertEqual(R.norm_number('１，０００'), '1000')
        self.assertEqual(R.norm_number('−4'), '-4')
        self.assertEqual(R.norm_number('50 %'), '50%')
        self.assertEqual(R.norm_number('０．５'), '0.5')
        self.assertEqual(R.norm_number('+3'), '3')
        self.assertEqual(R.norm_number('0.05'), '0.05')

    def test_chinese_refs_and_author_year_citations(self):
        sp = R.extract_spans('如图 2 和表 1 所示，采用式 (3)，见 Lee 等（2024）与 [1-3]。')
        self.assertEqual(dict(sp['refs']), {'fig:2': 1, 'table:1': 1, 'eq:3': 1})
        self.assertEqual(dict(sp['citations']), {'cite:1-3': 1, 'etal:lee:2024': 1})

    def test_roman_numerals_are_not_acronyms(self):
        sp = R.extract_spans('Section IV reports IV and DNA results.')
        self.assertEqual(dict(sp['acronyms']), {'DNA': 1})


class CheckPairTests(unittest.TestCase):
    def _pair(self, src_text, tgt_text, glossary=None):
        entries, _ = R.parse_glossary(glossary or [])
        by_index = {e['index']: e for e in entries}
        para = {'id': 'P001', 'text': src_text}
        return R.check_pair(para, tgt_text, entries, by_index)

    def test_missing_number_citation_math(self):
        issues, spans, _ = self._pair('The value is 5 mg/L [2] as in Eq. 3 with $a = b$.', '数值为 10 mg/L [2]，如式 3 所示。')
        codes = {it['code'] for it in issues}
        self.assertIn('NUM_MISSING', codes)
        self.assertIn('NUM_EXTRA', codes)
        self.assertIn('MATH_MISSING', codes)
        self.assertNotIn('CITE_MISSING', codes)
        self.assertNotIn('REF_MISSING', codes)
        self.assertEqual(spans['numbers']['source_total'], 1)
        self.assertEqual(spans['numbers']['preserved'], 0)

    def test_minus_sign_preserved(self):
        issues, _, _ = self._pair('Samples were stored at -4 °C.', '样品储存在 -4 °C。')
        self.assertEqual([it['code'] for it in issues if it['code'].startswith('NUM')], [])
        issues2, _, _ = self._pair('Samples were stored at -4 °C.', '样品储存在 4 °C。')
        codes = {it['code'] for it in issues2}
        self.assertIn('NUM_MISSING', codes)
        self.assertIn('NUM_EXTRA', codes)

    def test_glossary_missing_and_variant(self):
        _, _, gl, _, _ = sample_bundle()
        issues, _, rows = self._pair('A layered membrane sensor works.', '层叠膜传感器工作。', gl)
        codes = {it['code'] for it in issues}
        self.assertIn('TERM_MISSING', codes)
        self.assertIn('TERM_VARIANT', codes)
        self.assertFalse(rows[0]['ok'])
        clean, _, rows2 = self._pair('A layered membrane sensor works.', '层状膜传感器工作。', gl)
        self.assertEqual([it['code'] for it in clean if it['category'] == 'term'], [])
        self.assertTrue(rows2[0]['ok'])

    def test_negation_and_hedge_heuristics(self):
        issues, _, _ = self._pair('It does not work in water.', '它在水中工作。')
        self.assertIn('NEG_MISSING', {it['code'] for it in issues})
        issues2, _, _ = self._pair('This may improve stability.', '这提高了稳定性。')
        codes2 = {it['code'] for it in issues2}
        self.assertIn('HEDGE_MISSING', codes2)
        self.assertNotIn('NEG_MISSING', codes2)
        self.assertEqual(R.cue_counts('不仅快，而且非常稳定', 'zh'), (0, 0))
        self.assertEqual(R.cue_counts('这并未完全排除干扰', 'zh')[0], 1)

    def test_lang_suspect_for_english_draft(self):
        issues, _, _ = self._pair('A simple sentence about sensors and water.', 'A simple sentence about sensors and water.')
        self.assertIn('LANG_SUSPECT', {it['code'] for it in issues})


class AlignmentAuditTests(unittest.TestCase):
    def test_alignment_skips_missing_and_flags_duplicate(self):
        src_text = '# Title\n\nAlpha measures 5 mg/L [1].\n\nBeta measures 7 mg/L [2].\n\nGamma measures 9 mg/L [3].\n'
        draft_text = '[P001] 标题\n\n[P002] Alpha 测量 5 mg/L [1]。\n\n[P004] Gamma 测量 9 mg/L [3]。\n\nDelta 测量 11 mg/L [4]。\n'
        src_doc = R.segment(src_text)
        blocks = R.parse_draft(draft_text)
        entries, _ = R.parse_glossary([])
        recs = R.align_blocks(src_doc['paragraphs'], blocks, entries)
        pairs = [(r['src'], r['draft'], r['method']) for r in recs if r['src'] is not None and r['draft'] is not None]
        self.assertEqual(pairs, [(0, 0, 'context_order'), (1, 1, 'anchors'), (3, 2, 'anchors')])
        self.assertTrue(any(r['src'] == 2 and r['draft'] is None for r in recs))
        self.assertTrue(any(r['src'] is None and r['draft'] == 3 for r in recs))
        rep = R.audit(src_text, draft_text, [])
        codes = {(it['paragraph'], it['code']) for it in rep['issues']}
        self.assertIn(('P003', 'UNTRANSLATED'), codes)
        self.assertIn(('D004', 'EXTRA_DRAFT'), codes)

    def test_claim_mismatch_warning(self):
        rep = R.audit('Alpha measures 5 mg/L [1].\n\nBeta measures 7 mg/L [2].\n', '[P002] Alpha 测量 5 mg/L [1]。\n\n[P001] Beta 测量 7 mg/L [2]。\n', [])
        codes = {it['code'] for it in rep['issues']}
        self.assertIn('CLAIM_MISMATCH', codes)
        self.assertEqual(rep['alignment']['pairs'][0]['source'], 'P001')

    def test_sample_matches_truth_and_verify(self):
        src, draft, gl, case, truth = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        got = {(it['paragraph'], it['code']) for it in rep['issues']}
        want = {(t['paragraph'], t['code']) for t in truth}
        self.assertEqual(got, want)
        self.assertEqual(rep['status'], 'partial')
        self.assertEqual(rep['summary']['term_consistency'], 0.9231)
        self.assertEqual(rep['summary']['protected_recall'], 0.8462)
        self.assertEqual(rep['alignment']['untranslated'], ['P007'])
        self.assertEqual(rep['alignment']['extra_draft'], ['D012'])
        self.assertTrue(R.verify(rep, src, draft, gl)['ok'])
        tampered = copy.deepcopy(rep)
        tampered['summary']['errors'] += 1
        ver = R.verify(tampered, src, draft, gl)
        self.assertFalse(ver['ok'])
        self.assertTrue(ver['mismatches'] or ver['checks'])
        ver2 = R.verify(rep, src, draft + '\n额外段落。\n', gl)
        self.assertFalse(ver2['ok'])

    def test_empty_draft_and_empty_glossary(self):
        src, _, _, _, _ = sample_bundle()
        rep = R.audit(src, '', [])
        self.assertEqual(rep['status'], 'untranslated')
        self.assertEqual(rep['summary']['untranslated'], 12)
        codes = {it['code'] for it in rep['issues']}
        self.assertIn('GLOSSARY_EMPTY', codes)
        self.assertIn('UNTRANSLATED', codes)

    def test_clean_translation_is_ok(self):
        rep = R.audit('# Title\n\nA sensor measures 5 mg/L [1].\n', '[P001] 标题\n\n[P002] 该传感器测量 5 mg/L [1]。\n', [])
        self.assertEqual(rep['status'], 'ok')
        self.assertEqual([it['code'] for it in rep['issues']], ['GLOSSARY_EMPTY'])


class CliTests(unittest.TestCase):
    def test_cli_check_build_verify_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            out1, out2 = d / 'r1.json', d / 'r2.json'
            args = [ASSETS / 'sample_source.txt', ASSETS / 'sample_draft.txt', ASSETS / 'sample_glossary.json']
            r1 = run_cli('check', args[0], args[1], args[2], out1, '--case-id', 'demo-fiction-001')
            r2 = run_cli('check', args[0], args[1], args[2], out2, '--case-id', 'demo-fiction-001')
            self.assertEqual((r1.returncode, r2.returncode), (0, 0))
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
            rv = run_cli('verify', out1, args[0], args[1], args[2])
            self.assertEqual(rv.returncode, 0, rv.stdout[-500:])
            self.assertTrue(json.loads(rv.stdout)['ok'])
            extra = d / 'extra.json'
            extra.write_text(json.dumps({'translated_title': '一种轻量级膜传感器', 'term_table': []}, ensure_ascii=False), encoding='utf8')
            result_path = d / 'result.json'
            rb = run_cli('build-result', ASSETS / 'sample_case.json', out1, result_path, '--extra', extra)
            self.assertEqual(rb.returncode, 0, rb.stdout[-500:])
            res = json.loads(result_path.read_text('utf8'))
            self.assertEqual(res['case_id'], 'demo-fiction-001')
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(res['translated_title'], '一种轻量级膜传感器')
            self.assertEqual(res['output_contract']['required_fields'][0], 'case_id')
            self.assertEqual(len(res['translation']['paragraphs']), 12)
            self.assertIn('change_log', res)
            rep = json.loads(out1.read_text('utf8'))
            rep['summary']['issues_total'] += 1
            out1.write_text(json.dumps(rep, ensure_ascii=False), encoding='utf8')
            rbad = run_cli('verify', out1, args[0], args[1], args[2])
            self.assertEqual(rbad.returncode, 3)

    def test_cli_demo_and_baselines(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'demo'
            r = run_cli('demo', out)
            self.assertEqual(r.returncode, 0, r.stdout[-800:])
            s = json.loads(r.stdout)
            self.assertTrue(s['verify_ok'])
            rows = {row['method']: row for row in s['baseline_table']}
            self.assertEqual(rows['naive']['recall'], 0.0)
            self.assertEqual(rows['skill']['precision'], 1.0)
            self.assertEqual(rows['skill']['recall'], 1.0)
            self.assertEqual(rows['index']['predicted'], 32)
            for name in ('report.json', 'result.json', 'baseline.json', 'verify.json', 'bilingual.md', 'bilingual.tsv', 'worksheet.md'):
                self.assertTrue((out / name).is_file(), name)

    def test_cli_errors_are_readable_json(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            r = run_cli('segment', d / 'missing.txt', d / 'o.json')
            self.assertEqual(r.returncode, 2)
            payload = json.loads(r.stdout)
            self.assertEqual(payload['code'], 2)
            self.assertIn('cannot read', payload['error'])
            pdf = d / 'x.pdf'
            pdf.write_bytes(b'%PDF-1.4')
            r2 = run_cli('segment', pdf, d / 'o.json')
            self.assertEqual(r2.returncode, 2)
            self.assertIn('PDF', r2.stdout)

    def test_build_result_fallbacks(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, None)
        out = R.build_result({}, rep)
        self.assertEqual(out['case_id'], 'unknown-case')
        out2 = R.build_result({'case_id': 'case-9', 'keep': {'a': [1, 2]}}, rep, {'extra_key': 'v'})
        self.assertEqual(out2['case_id'], 'case-9')
        self.assertEqual(out2['keep'], {'a': [1, 2]})
        self.assertEqual(out2['extra_key'], 'v')
        self.assertEqual(len(out2['change_log']), 2)


class GlossaryRobustnessTests(unittest.TestCase):
    def test_string_aliases_nested_case_dict_and_bool_strings(self):
        entries, errors = R.parse_glossary({'glossary': {'terms': [
            {'source': 'sensor', 'target': '传感器', 'aliases': 'sensors'},
            {'source': 'probe', 'target': '探针', 'forbidden': '探头'},
            {'source': 'flag', 'target': '标记', 'case_sensitive': 'false'},
        ]}})
        self.assertEqual(errors, [])
        by = {e['source']: e for e in entries}
        self.assertEqual(by['sensor']['aliases'], ['sensors'])
        self.assertEqual(by['probe']['forbidden'], ['探头'])
        self.assertFalse(by['flag']['case_sensitive'])
        hits = R.find_terms('Two sensors and a sensor.', entries)
        self.assertEqual(len(hits[by['sensor']['index']]), 2)

    def test_empty_glossary_variants(self):
        self.assertEqual(R.parse_glossary([])[0], [])
        self.assertEqual(R.parse_glossary({'glossary': []})[0], [])
        with self.assertRaises(R.RTError):
            R.parse_glossary({'nope': 1})
        with self.assertRaises(R.RTError):
            R.parse_glossary({'glossary': {'terms': 'nope'}})


class SuggestAndWorksheetTests(unittest.TestCase):
    def test_suggest_terms_from_sample_is_deterministic(self):
        src, _, _, _, _ = sample_bundle()
        payload = R.suggest_terms(src, min_count=2, max_terms=60)
        terms = {t['source'].lower(): t for t in payload['terms']}
        self.assertIn('layered membrane sensor', terms)
        self.assertIn('limit of detection', terms)
        self.assertIn('response time', terms)
        self.assertIn('lms-7', terms)
        self.assertTrue(all(t['target'] == '' for t in payload['terms']))
        self.assertGreaterEqual(terms['layered membrane sensor']['occurrences'], 2)
        self.assertEqual(terms['layered membrane sensor']['paragraphs'], ['P003', 'P010', 'P012'])
        self.assertNotIn('time of s', terms)
        self.assertEqual(payload['candidate_count'], len(payload['terms']))
        again = R.suggest_terms(src, min_count=2, max_terms=60)
        self.assertEqual(json.dumps(payload, sort_keys=True), json.dumps(again, sort_keys=True))

    def test_suggest_terms_acronym_expansion_note(self):
        payload = R.suggest_terms('The limit of detection (LOD) was 1 nM.\n\nWe used LOD values and LOD ranges.\n', min_count=1)
        terms = {t['source'].lower(): t for t in payload['terms']}
        self.assertIn('lod', terms)
        self.assertEqual(terms['lod']['kind'], 'acronym')
        self.assertIn('limit of detection', terms['lod']['note'])
        self.assertEqual(terms['lod']['paragraphs'], ['P001', 'P002'])

    def test_worksheet_and_draft_skeleton(self):
        src, _, gl, case, _ = sample_bundle()
        doc = R.segment(src)
        entries, _ = R.parse_glossary(gl)
        md = R.render_worksheet(doc, entries, case['case_id'])
        for p in doc['paragraphs']:
            self.assertIn('## %s ' % p['id'], md)
        self.assertIn('layered membrane sensor -> 层状膜传感器', md)
        self.assertIn('Protected spans:', md)
        self.assertIn('Case: demo-fiction-001', md)
        skeleton = R.render_draft_skeleton(doc)
        self.assertEqual(skeleton.count('[P'), 12)
        self.assertEqual(R.parse_draft(skeleton), [])
        self.assertTrue(skeleton.startswith('[P001]\n\n[P002]'))


class ContractAndVerifyRobustnessTests(unittest.TestCase):
    def test_verify_malformed_reports_do_not_crash(self):
        src, draft, gl, _, _ = sample_bundle()
        bad_inputs = [
            [],
            {'summary': 'oops'},
            {'issues': 'oops'},
            {'paragraphs': [None, {'id': 'P001'}], 'summary': {'source_paragraphs': 'x'}, 'issues': [None, {'id': 'I001', 'paragraph': 'P999', 'code': 'X', 'severity': 'bad'}], 'alignment': {'extra_draft_blocks': [None, 'x']}},
        ]
        for bad in bad_inputs:
            ver = R.verify(bad, src, draft, gl)
            self.assertFalse(ver['ok'])
            self.assertTrue(ver['mismatches'] or ver['checks'])

    def test_build_result_contract_check_and_aliases(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        case2 = copy.deepcopy(case)
        case2['output_contract']['required_fields'] = ['case_id', 'status', 'bilingual_paragraphs', 'translation.glossary', 'custom_field']
        out = R.build_result(case2, rep)
        cc = out['contract_check']
        self.assertEqual(cc['missing'], ['custom_field'])
        self.assertEqual(cc['aliased'], ['bilingual_paragraphs'])
        self.assertIn('translation.glossary', cc['present'])
        self.assertEqual(len(out['bilingual_paragraphs']), 12)
        self.assertEqual(out['bilingual_paragraphs'][0]['id'], 'P001')
        self.assertNotIn('custom_field', out)
        self.assertTrue(any('custom_field' in n for n in out['uncertainty']['notes']))
        out2 = R.build_result(case2, rep, {'custom_field': 'filled'})
        self.assertEqual(out2['contract_check']['missing'], [])
        self.assertEqual(out2['contract_check']['aliased'], ['bilingual_paragraphs'])

    def test_build_result_rejects_malformed_report(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        with self.assertRaises(R.RTError):
            R.build_result(case, {'status': 'ok'})
        with self.assertRaises(R.RTError):
            R.build_result(case, [])
        broken = copy.deepcopy(rep)
        broken['glossary'] = []
        with self.assertRaises(R.RTError):
            R.build_result(case, broken)


class CliWorkflowExtraTests(unittest.TestCase):
    def test_cli_source_only_workflow_commands(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = ASSETS / 'sample_source.txt'
            gl = ASSETS / 'sample_glossary.json'
            rs = run_cli('suggest-glossary', src, d / 'cands.json', '--min-count', '2')
            self.assertEqual(rs.returncode, 0, rs.stdout[-500:])
            cands = json.loads((d / 'cands.json').read_text('utf8'))
            self.assertTrue(any(t['source'].lower() == 'limit of detection' for t in cands['terms']))
            rs2 = run_cli('suggest-glossary', src, d / 'cands2.json', '--existing', gl)
            self.assertEqual(rs2.returncode, 0, rs2.stdout[-500:])
            cands2 = {t['source'].lower() for t in json.loads((d / 'cands2.json').read_text('utf8'))['terms']}
            self.assertNotIn('limit of detection', cands2)
            rw = run_cli('worksheet', src, gl, d / 'worksheet.md', '--skeleton', d / 'skeleton.txt', '--case-id', 'demo-fiction-001')
            self.assertEqual(rw.returncode, 0, rw.stdout[-500:])
            self.assertIn('## P012 ', (d / 'worksheet.md').read_text('utf8'))
            self.assertEqual((d / 'skeleton.txt').read_text('utf8').count('[P'), 12)
            rnone = run_cli('check', src, ASSETS / 'sample_draft.txt', 'none', d / 'report.json', '--case-id', 'demo-fiction-001')
            self.assertEqual(rnone.returncode, 0, rnone.stdout[-500:])
            rep = json.loads((d / 'report.json').read_text('utf8'))
            self.assertEqual(rep['glossary']['entries'], 0)
            self.assertIn('GLOSSARY_EMPTY', {it['code'] for it in rep['issues']})
            rv = run_cli('verify', d / 'report.json', src, ASSETS / 'sample_draft.txt', 'none')
            self.assertEqual(rv.returncode, 0, rv.stdout[-500:])
            rb = run_cli('bilingual', d / 'report.json', d / 'bilingual.md')
            rt = run_cli('bilingual', d / 'report.json', d / 'bilingual.tsv')
            self.assertEqual((rb.returncode, rt.returncode), (0, 0))
            md = (d / 'bilingual.md').read_text('utf8')
            tsv = (d / 'bilingual.tsv').read_text('utf8').splitlines()
            self.assertIn('## P007', md)
            self.assertEqual(len(tsv), 13)
            self.assertEqual(tsv[0].split('\t')[0], 'id')
            self.assertNotIn('All rows come from a fictional synthetic sample', md)
            bad = run_cli('bilingual', d / 'missing.json', d / 'x.md')
            self.assertEqual(bad.returncode, 2)
            self.assertIn('cannot read', json.loads(bad.stdout)['error'])

    def test_cli_bad_report_and_unreadable_glossary_are_json_errors(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            bad = d / 'bad.json'
            bad.write_text('{"status": "ok"}', encoding='utf8')
            r = run_cli('build-result', ASSETS / 'sample_case.json', bad, d / 'result.json')
            self.assertEqual(r.returncode, 2)
            payload = json.loads(r.stdout)
            self.assertIn('missing required field', payload['error'])
            self.assertFalse((d / 'result.json').exists())
            broken = d / 'broken.json'
            broken.write_text('{"summary": "oops"}', encoding='utf8')
            rv = run_cli('verify', broken, ASSETS / 'sample_source.txt', ASSETS / 'sample_draft.txt', ASSETS / 'sample_glossary.json')
            self.assertEqual(rv.returncode, 3)
            self.assertFalse(json.loads(rv.stdout)['ok'])


if __name__ == '__main__':
    unittest.main()
