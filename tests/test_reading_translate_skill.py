'''Regression tests for the reading-translate skill (synthetic data only).'''
import copy
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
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




def make_test_pdf(pages):
    objs = {}
    objs[1] = b'<< /Type /Catalog /Pages 2 0 R >>'
    kids = ' '.join('%d 0 R' % (3 + 2 * i) for i in range(len(pages)))
    objs[2] = ('<< /Type /Pages /Kids [%s] /Count %d >>' % (kids, len(pages))).encode('ascii')
    for i, content in enumerate(pages):
        page_num = 3 + 2 * i
        content_num = page_num + 1
        objs[page_num] = ('<< /Type /Page /Parent 2 0 R /Contents %d 0 R >>' % content_num).encode('ascii')
        comp = zlib.compress(content)
        objs[content_num] = ('<< /Length %d /Filter /FlateDecode >>stream\n' % len(comp)).encode('ascii') + comp + b'\nendstream'
    out = b'%PDF-1.4\n'
    for num in sorted(objs):
        out += ('%d 0 obj\n' % num).encode('ascii') + objs[num] + b'\nendobj\n'
    out += b'trailer\n<< /Root 1 0 R >>\n%%EOF\n'
    return out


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


class GlossaryAliasAndRefTests(unittest.TestCase):
    def test_glossary_key_aliases_and_mapping_forms(self):
        entries, errors = R.parse_glossary({'terms': [{'term': 'sensor', 'translation': '传感器', 'variants': 'sensors'}]})
        self.assertEqual(errors, [])
        self.assertEqual(entries[0]['target'], '传感器')
        self.assertEqual(entries[0]['aliases'], ['sensors'])
        by_map, err2 = R.parse_glossary({'membrane sensor': '膜传感器', 'probe': '探针'})
        self.assertEqual(err2, [])
        self.assertEqual({e['source']: e['target'] for e in by_map}, {'membrane sensor': '膜传感器', 'probe': '探针'})
        nested, err3 = R.parse_glossary({'glossary': {'sensor': {'target': '传感器', 'aliases': ['sensors']}}})
        self.assertEqual(err3, [])
        self.assertEqual(nested[0]['source'], 'sensor')
        pair, err4 = R.parse_glossary([['sensor', '传感器']])
        self.assertEqual(err4, [])
        self.assertEqual(pair[0]['target'], '传感器')

    def test_chinese_reference_false_positives_blocked(self):
        sp = R.extract_spans('该方法代表 3 种主要方式 2 的结果，如图 2 和表 1 与式 (3) 及第 2 节所示 [1]。')
        self.assertEqual(dict(sp['refs']), {'fig:2': 1, 'table:1': 1, 'eq:3': 1, 'sec:2': 1})
        self.assertEqual(dict(sp['citations']), {'cite:1': 1})
        sp2 = R.extract_spans('公式 4 与方程 5 和附录 6 分别给出。')
        self.assertEqual(dict(sp2['refs']), {'eq:4': 1, 'eq:5': 1, 'app:6': 1})


class RepeatedHeadingTests(unittest.TestCase):
    def test_repeated_heading_line_kept_once(self):
        text = '=== PAGE 1 ===\n# Paper Title\nIntro paragraph with 5 mg/L [1].\n\n=== PAGE 2 ===\n2. Methods\nBody methods text here.\n\n=== PAGE 3 ===\n2. Methods\nMore body text continues.\n'
        doc = R.segment(text)
        texts = [p['text'] for p in doc['paragraphs']]
        self.assertEqual(texts.count('2. Methods'), 1)
        self.assertEqual(doc['boilerplate_removed'], ['2. Methods'])


class ExtractTests(unittest.TestCase):
    def test_pdf_extraction_pages_text_and_scanned_error(self):
        p1 = b'BT /F1 12 Tf 72 720 Td (Lead detection in drinking water reaches 0.42 ug/L with a linear response [1].) Tj ET'
        p2 = b'BT /F1 12 Tf 72 700 Td [(As shown in Fig. 2) -20 ( the calibration curve) -300 (remains linear from 0.05 to 5 mg/L.)] TJ ET'
        from rt_extract import extract_material
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            pdf = d / 'paper.pdf'
            pdf.write_bytes(make_test_pdf([p1, p2]))
            info = extract_material(pdf)
            self.assertEqual(info['format'], 'pdf')
            self.assertEqual(info['pages'], 2)
            self.assertIn('=== PAGE 1 ===', info['text'])
            self.assertIn('=== PAGE 2 ===', info['text'])
            self.assertIn('Lead detection in drinking water', info['text'])
            self.assertIn('Fig. 2', info['text'])
            self.assertIn('5 mg/L', info['text'])
            doc = R.segment(info['text'])
            self.assertEqual(len(doc['paragraphs']), 2)
            scanned = d / 'scan.pdf'
            scanned.write_bytes(make_test_pdf([b'q 100 0 0 100 0 0 cm /Im1 Do Q']))
            with self.assertRaises(R.RTError) as ctx:
                extract_material(scanned)
            self.assertIn('text layer', str(ctx.exception))

    def test_docx_extraction_and_cli_commands(self):
        from rt_extract import extract_material
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            docx = d / 'paper.docx'
            with zipfile.ZipFile(docx, 'w') as zf:
                zf.writestr('[Content_Types].xml', '<Types/>')
                zf.writestr('word/document.xml', '<w:document><w:body><w:p><w:r><w:t>Lead sensors in water</w:t></w:r></w:p><w:p><w:r><w:t>Value 5 mg/L &amp; Fig. 2 works.</w:t></w:r></w:p></w:body></w:document>')
            info = extract_material(docx)
            self.assertEqual(info['format'], 'docx')
            self.assertIn('Value 5 mg/L & Fig. 2 works.', info['text'])
            self.assertEqual(len(R.segment(info['text'])['paragraphs']), 2)
            out = d / 'src.txt'
            r = run_cli('extract', docx, out)
            self.assertEqual(r.returncode, 0, r.stdout[-400:])
            self.assertEqual(json.loads(r.stdout)['source_format'], 'docx')
            self.assertIn('Lead sensors in water', out.read_text('utf8'))
            bad = d / 'x.docx'
            with zipfile.ZipFile(bad, 'w') as zf:
                zf.writestr('other.txt', 'x')
            r2 = run_cli('extract', bad, d / 'o.txt')
            self.assertEqual(r2.returncode, 2)
            self.assertIn('document.xml', json.loads(r2.stdout)['error'])
            r3 = run_cli('extract', d / 'missing.pdf', d / 'o.txt')
            self.assertEqual(r3.returncode, 2)
            self.assertIn('cannot read', json.loads(r3.stdout)['error'])


class SelfcheckAndContractTests(unittest.TestCase):
    def test_selfcheck_flags_dishonest_status_and_missing_fields(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        res = R.build_result(case, rep)
        ok = R.selfcheck_result(res, case)
        self.assertTrue(ok['ok'], ok)
        self.assertEqual(ok['summary']['empty_targets'], 1)
        bad = copy.deepcopy(res)
        bad['status'] = 'ok'
        sc = R.selfcheck_result(bad, case)
        self.assertFalse(sc['ok'])
        self.assertTrue(any('status is ok' in c for c in sc['checks']))
        bad2 = copy.deepcopy(res)
        bad2['evidence'] = {}
        del bad2['issues']
        sc2 = R.selfcheck_result(bad2, case)
        self.assertFalse(sc2['ok'])
        bad3 = copy.deepcopy(res)
        bad3['case_id'] = 'wrong-id'
        self.assertFalse(R.selfcheck_result(bad3, case)['ok'])

    def test_build_result_dynamic_notes_and_field_variants(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        res = R.build_result(case, rep)
        self.assertTrue(any('P007' in n for n in res['uncertainty']['notes']))
        stubbed = copy.deepcopy(case)
        stubbed['output_contract'] = {'fields': ['case_id', 'status', 'bilingual', 'glossary_terms', 'metrics']}
        res2 = R.build_result(stubbed, rep)
        self.assertEqual(res2['contract_check']['missing'], [])
        self.assertEqual(set(res2['contract_check']['aliased']), {'bilingual', 'glossary_terms', 'metrics'})
        self.assertTrue(R.selfcheck_result(res2, stubbed)['ok'])
        case_id = {'caseId': 'id-77'}
        res3 = R.build_result(case_id, R.audit('# T\n\nBody 5 mg/L [1].\n', '[P001] 标题\n\n[P002] 正文 5 mg/L [1]。\n', []))
        self.assertEqual(res3['case_id'], 'id-77')
        empty = R.build_result({}, R.audit(src, '', []))
        self.assertEqual(empty['status'], 'untranslated')
        self.assertTrue(any('glossary has no usable entries' in n for n in empty['uncertainty']['notes']))

    def test_cli_selfcheck_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src, draft, gl, case, _ = sample_bundle()
            rep = R.audit(src, draft, gl, case['case_id'])
            res = R.build_result(case, rep)
            path = d / 'result.json'
            path.write_text(json.dumps(res, ensure_ascii=False), encoding='utf8')
            r = run_cli('selfcheck', path, '--case', ASSETS / 'sample_case.json')
            self.assertEqual(r.returncode, 0, r.stdout[-400:])
            res['status'] = 'ok'
            path.write_text(json.dumps(res, ensure_ascii=False), encoding='utf8')
            r2 = run_cli('selfcheck', path)
            self.assertEqual(r2.returncode, 3)
            self.assertFalse(json.loads(r2.stdout)['ok'])


class ExtractFontEncodingTests(unittest.TestCase):
    def test_pdf_differences_ligatures_and_punctuation(self):
        from rt_extract import extract_material
        content = (b'BT /F1 12 Tf 72 720 Td (Lead detection in drinking water is e) Tj <0b> Tj '
                   b'(icient and signi) Tj <0c> Tj (cant across 0.05 ) Tj <1b> Tj ( 5 mg/L, and it) Tj <1c> Tj '
                   b'(s reliable for routine screening [1].) Tj ET')
        objs = {}
        objs[1] = b'<< /Type /Catalog /Pages 2 0 R >>'
        objs[2] = b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>'
        objs[3] = b'<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>'
        comp = zlib.compress(content)
        objs[4] = ('<< /Length %d /Filter /FlateDecode >>stream\n' % len(comp)).encode('ascii') + comp + b'\nendstream'
        objs[5] = b'<< /Type /Font /Subtype /Type1 /BaseFont /FICTIONAL+CMR10 /Encoding << /Type /Encoding /Differences [ 11 /ff /fi /fl /ffi /ffl 27 /endash 28 /quoteright ] >> >>'
        out = b'%PDF-1.4\n'
        for num in sorted(objs):
            out += ('%d 0 obj\n' % num).encode('ascii') + objs[num] + b'\nendobj\n'
        out += b'trailer\n<< /Root 1 0 R >>\n%%EOF\n'
        with tempfile.TemporaryDirectory() as td:
            pdf = Path(td) / 'lig.pdf'
            pdf.write_bytes(out)
            info = extract_material(pdf)
            text = info['text']
            self.assertIn('efficient', text)
            self.assertIn('significant', text)
            self.assertIn('0.05 \u2013 5 mg/L', text)
            self.assertIn('it\u2019s reliable', text)
            self.assertNotIn('\x0b', text)
            self.assertNotIn('\x0c', text)

    def test_pdf_object_stream_page_and_font(self):
        from rt_extract import extract_material
        content = (b'BT /F1 12 Tf 72 720 Td (Lead detection in drinking water is signi) Tj <0c> Tj '
                   b'(cant and e) Tj <0b> Tj (icient across 0.05 to 5 mg/L [1].) Tj ET')
        inner_page = b'<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>'
        inner_font = b'<< /Type /Font /Subtype /Type1 /Encoding << /Type /Encoding /Differences [ 11 /ff /fi ] >> >>'
        header = ('3 0 5 %d ' % (len(inner_page) + 1)).encode('ascii')
        body = header + inner_page + b' ' + inner_font
        objs = {}
        objs[1] = b'<< /Type /Catalog /Pages 2 0 R >>'
        objs[2] = b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>'
        comp4 = zlib.compress(content)
        objs[4] = ('<< /Length %d /Filter /FlateDecode >>stream\n' % len(comp4)).encode('ascii') + comp4 + b'\nendstream'
        comp6 = zlib.compress(body)
        objs[6] = ('<< /Type /ObjStm /N 2 /First %d /Length %d /Filter /FlateDecode >>stream\n' % (len(header), len(comp6))).encode('ascii') + comp6 + b'\nendstream'
        out = b'%PDF-1.5\n'
        for num in sorted(objs):
            out += ('%d 0 obj\n' % num).encode('ascii') + objs[num] + b'\nendobj\n'
        out += b'trailer\n<< /Root 1 0 R >>\n%%EOF\n'
        with tempfile.TemporaryDirectory() as td:
            pdf = Path(td) / 'objstm.pdf'
            pdf.write_bytes(out)
            info = extract_material(pdf)
            self.assertEqual(info['pages'], 1)
            self.assertIn('=== PAGE 1 ===', info['text'])
            self.assertIn('significant', info['text'])
            self.assertIn('efficient', info['text'])
            self.assertIn('5 mg/L', info['text'])


class RefAndBasisTests(unittest.TestCase):
    def test_chinese_ref_compounds_and_diagram_exception(self):
        sp = R.extract_spans('\u793a\u610f\u56fe 2 \u4e0e\u610f\u56fe 3 \u7684\u8868\u8fbe\u5f0f 4 \u53ca\u65f6\u95f4\u8868 5 \u8bf4\u660e\u95ee\u9898\uff0c\u89c1\u56fe 6\u3001\u5f0f (7) \u548c\u516c\u5f0f 8\u3002')
        self.assertEqual(dict(sp['refs']), {'fig:2': 1, 'eq:4': 1, 'fig:6': 1, 'eq:7': 1, 'eq:8': 1})
        sp2 = R.extract_spans('\u8bd5\u56fe 9 \u4e0e\u5730\u56fe 10 \u5747\u975e\u6307\u4ee3\u3002')
        self.assertEqual(dict(sp2['refs']), {})

    def test_paragraph_basis_and_glossary_metadata(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        self.assertEqual(rep, R.audit(src, draft, gl, case['case_id']))
        for p in rep['paragraphs']:
            self.assertIsInstance(p.get('basis'), str)
            self.assertTrue(p['basis'])
        untr = [p for p in rep['paragraphs'] if not p['draft_id']]
        self.assertTrue(untr)
        self.assertIn('no aligned draft block', untr[0]['basis'])
        aligned = [p for p in rep['paragraphs'] if p['draft_id']]
        self.assertTrue(any('locked terms' in p['basis'] for p in aligned))
        self.assertTrue(any('alignment with' in p['basis'] for p in aligned))
        self.assertTrue(any('protected spans' in p['basis'] for p in aligned))
        res = R.build_result(case, rep)
        for p in res['translation']['paragraphs']:
            self.assertTrue(p.get('basis'))
        terms = res['translation']['glossary']
        self.assertTrue(terms)
        for t in terms:
            self.assertIn('aliases', t)
            self.assertIn('forbidden', t)
            self.assertIn('note', t)
        self.assertTrue(R.verify(rep, src, draft, gl)['ok'])
        self.assertTrue(R.selfcheck_result(res, case)['ok'])
        md = C.render_bilingual(rep)
        self.assertIn('- Basis: ', md)
        tsv = C.render_bilingual_tsv(rep)
        self.assertEqual(len(tsv.splitlines()[0].split('\t')), 10)


class ParagraphGapAndSpanTests(unittest.TestCase):
    def _pdf_text(self, content):
        from rt_extract import extract_material
        with tempfile.TemporaryDirectory() as td:
            pdf = Path(td) / 'gap.pdf'
            pdf.write_bytes(make_test_pdf([content]))
            return extract_material(pdf)['text']

    def test_pdf_tm_and_td_line_gaps_form_paragraphs(self):
        tm = self._pdf_text(
            b'BT /F1 12 Tf 1 0 0 1 72 720 Tm (1. Introduction) Tj ET '
            b'BT /F1 12 Tf 1 0 0 1 72 700 Tm (Layered membrane sensors detect lead ions in water at low levels.) Tj ET '
            b'BT /F1 12 Tf 1 0 0 1 72 688 Tm (They show a linear response from 0.05 to 5 mg/L in tests.) Tj ET '
            b'BT /F1 12 Tf 1 0 0 1 72 666 Tm (The second paragraph begins here with more details about the sensor.) Tj ET '
            b'BT /F1 12 Tf 1 0 0 1 72 654 Tm (It also covers calibration steps and field validation results.) Tj ET')
        self.assertIn('\n\n', tm)
        doc = R.segment(tm)
        self.assertEqual(len(doc['paragraphs']), 3)
        self.assertEqual(doc['paragraphs'][0]['kind'], 'heading')
        self.assertTrue(doc['paragraphs'][2]['text'].startswith('The second paragraph begins here'))
        td = self._pdf_text(
            b'BT /F1 12 Tf 72 720 Td (First line of text here.) Tj ET '
            b'BT /F1 12 Tf 72 706 Td (Second line of text here.) Tj ET '
            b'BT /F1 12 Tf 72 692 Td (Third line of text here.) Tj ET '
            b'BT /F1 12 Tf 72 670 Td (Fourth line is a new paragraph.) Tj ET '
            b'BT /F1 12 Tf 72 656 Td (Fifth line finishes the paragraph.) Tj ET')
        self.assertIn('\n\n', td)
        doc2 = R.segment(td)
        self.assertEqual(len(doc2['paragraphs']), 2)
        self.assertTrue(doc2['paragraphs'][1]['text'].startswith('Fourth line is a new paragraph.'))

    def test_pdf_tl_leading_paragraph_break(self):
        tl = self._pdf_text(
            b'BT /F1 12 Tf 14 TL 72 720 Td (Line one of the first paragraph.) Tj T* '
            b'(Line two of the first paragraph.) Tj T* (Line three of the first paragraph.) Tj '
            b'0 -24 Td (Line one of the second paragraph.) Tj T* (Line two of the second paragraph.) Tj ET')
        self.assertIn('\n\n', tl)
        doc = R.segment(tl)
        self.assertEqual(len(doc['paragraphs']), 2)
        self.assertTrue(doc['paragraphs'][1]['text'].startswith('Line one of the second paragraph.'))

    def test_no_blank_wrapped_block_splits_at_short_sentence_line(self):
        src = ('1. Introduction\n'
               'Layered membrane sensors detect lead ions in water at very low levels and they respond linearly across the tested range of 0.05 to 5 mg/L [1].\n'
               'They show a stable baseline in all experiments and the calibration curve remains nearly flat between measurements.\n'
               'These results are briefly summarised here.\n'
               'The next paragraph explains how the calibration curve was obtained in the laboratory using standard solutions.\n'
               'It also describes the validation steps and the measured error bounds observed for each tested concentration.\n'
               'Finally we compare the sensor with a commercial reference device under identical conditions.\n')
        doc = R.segment(src)
        self.assertEqual(len(doc['paragraphs']), 3)
        self.assertTrue(doc['paragraphs'][1]['text'].endswith('These results are briefly summarised here.'))
        self.assertTrue(doc['paragraphs'][2]['text'].startswith('The next paragraph explains'))
        self.assertTrue(doc['paragraphs'][2]['text'].endswith('under identical conditions.'))
        short = R.segment('Alpha one.\nBeta two.\nGamma three.\nDelta four.\n')
        self.assertEqual(len(short['paragraphs']), 1)

    def test_fullwidth_refs_and_letter_labels(self):
        sp = R.extract_spans('\u5982\u5f0f\uff081\uff09\u4e0e\u8868 S1 \u53ca\u9644\u5f55 A \u6240\u793a\uff0c\u89c1 Appendix B \u4e0e Fig. S2\u3002')
        self.assertEqual(dict(sp['refs']), {'eq:1': 1, 'table:s1': 1, 'app:a': 1, 'app:b': 1, 'fig:s2': 1})

    def test_fullwidth_and_grouped_numbers(self):
        sp = R.extract_spans('\u6570\u503c\u4e3a \uff11\uff0c\uff10\uff10\uff10 \u4e0e \uff10\uff0e\uff15\uff0c\u53e6\u89c1 \uff15\uff10\uff05 \u548c \uff0d\uff14\u3002')
        self.assertEqual(dict(sp['numbers']), {'1000': 1, '0.5': 1, '50%': 1, '-4': 1})

    def test_suggest_terms_skips_page_markers_and_weights_phrases(self):
        src, _, _, _, _ = sample_bundle()
        payload = R.suggest_terms(src, min_count=2, max_terms=60)
        keys = [t['source'].lower() for t in payload['terms']]
        self.assertNotIn('page', keys)
        self.assertIn('layered membrane sensor', keys)
        scores = [round(t['occurrences'] * (1.0 + 0.4 * (len(t['source'].split(' ')) - 1)), 6) for t in payload['terms']]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertLess(keys.index('layered membrane sensor'), keys.index('detection'))

    def test_contract_required_dict_and_extra_aliases(self):
        src, draft, gl, case, _ = sample_bundle()
        rep = R.audit(src, draft, gl, case['case_id'])
        self.assertEqual(R.contract_required({'output_contract': ['case_id', ' answer ']}), ['case_id', 'answer'])
        self.assertEqual(R.contract_required({'required_fields': ['a', {'bad': 1}, ' b ']}), ['a', 'b'])
        self.assertIsNone(R.contract_required({'output_contract': {'fields': 'x'}}))
        self.assertIsNone(R.contract_required([]))
        stubbed = copy.deepcopy(case)
        stubbed['output_contract'] = {'required_fields': {'case_id': 'case id', 'bilingual_pairs': 'pairs', 'answer_notes': 'answers'}}
        res = R.build_result(stubbed, rep)
        cc = res['contract_check']
        self.assertEqual(cc['required_fields'], ['case_id', 'bilingual_pairs', 'answer_notes'])
        self.assertEqual(cc['aliased'], ['bilingual_pairs'])
        self.assertEqual(cc['missing'], ['answer_notes'])
        sc = R.selfcheck_result(res, stubbed)
        self.assertFalse(sc['ok'])
        self.assertTrue(any('answer_notes' in c for c in sc['checks']))
        res2 = R.build_result(stubbed, rep, {'answer_notes': [{'question': 'What is the limit of detection?', 'answer': 'P003 reports 0.42 ug/L.', 'evidence': ['P003']}]})
        self.assertEqual(res2['contract_check']['missing'], [])
        self.assertEqual(res2['contract_check']['aliased'], ['bilingual_pairs'])
        self.assertEqual(res2['answer_notes'][0]['evidence'], ['P003'])
        self.assertTrue(R.selfcheck_result(res2, stubbed)['ok'])


if __name__ == '__main__':
    unittest.main()
