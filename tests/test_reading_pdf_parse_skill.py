'''Self-tests for the reading-pdf-parse skill.

All fixtures are synthetic PDFs generated at runtime by scripts/rpp_synth.py;
every name, value and reference inside them is fictional.
Run from the repository root:
    python -B -m unittest discover -s tests -p test_reading_pdf_parse_skill.py -v
'''
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, 'skills', 'reading-pdf-parse')
SCRIPTS = os.path.join(SKILL, 'scripts')
CLI = os.path.join(SCRIPTS, 'pdfparse.py')
CONFIG = os.path.join(SKILL, 'assets', 'config.json')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import rpp_backends
import rpp_compose
import rpp_io
import rpp_struct
import rpp_synth
import rpp_verify


def _run_cli(*args, timeout=240):
    cp = subprocess.run([sys.executable, '-B', CLI] + list(args), capture_output=True, timeout=timeout)
    return cp.returncode, cp.stdout.decode('utf-8', 'replace'), cp.stderr.decode('utf-8', 'replace')


def _json_from_cli(out):
    start = out.find('{')
    if start < 0:
        raise AssertionError('no JSON object in CLI output: %r' % out[:200])
    return json.loads(out[start:])


def _clone(obj):
    return json.loads(json.dumps(obj))


CONTRACT_KEYS = ['title', 'abstract', 'sections', 'tables', 'equations', 'references',
                 'figures', 'full_text', 'evidence', 'uncertainty', 'status']


class ReadingPdfParseSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-test-')
        cls.cfg = rpp_io.load_config(CONFIG)
        cls.truth = rpp_synth.truth_two_col()
        cls.paths = {}
        blobs = {'two_col.pdf': rpp_synth.build_two_col(compress=True),
                 'two_col_plain.pdf': rpp_synth.build_two_col(compress=False),
                 'scanned.pdf': rpp_synth.build_scanned(),
                 'encrypted.pdf': rpp_synth.build_encrypted(),
                 'bad.pdf': b'This is not a PDF.'}
        for name in sorted(blobs):
            path = os.path.join(cls.tmp, name)
            with open(path, 'wb') as f:
                f.write(blobs[name])
            cls.paths[name] = path
        cls.doc = rpp_backends.extract_document(cls.paths['two_col.pdf'], backend='native', ocr='off')
        cls.parsed = rpp_struct.build_document(cls.doc, cls.cfg)
        cls.naive = rpp_synth.naive_stream_text(cls.paths['two_col.pdf'])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_backends_probe_and_ocr_honesty(self):
        info = rpp_backends.available_backends()
        self.assertEqual(info.get('native'), 'builtin')
        for key in ('fitz', 'pdfplumber', 'pypdf', 'pdftotext', 'pdftoppm', 'tesseract'):
            self.assertIn(key, info)
        self.assertIn(rpp_backends.ocr_engine(), (None, 'pytesseract', 'tesseract-cli'))
        pr = rpp_backends.probe(self.paths['two_col.pdf'], backend='native', ocr='off')
        self.assertEqual(pr['file'], 'two_col.pdf')
        self.assertEqual(pr['backend'], 'native')
        self.assertEqual(len(pr['pages']), 2)
        self.assertEqual(pr['pages'][0]['width'], 612.0)
        self.assertEqual(pr['pages'][0]['height'], 792.0)
        self.assertFalse(pr['pages'][0]['no_text_layer'])
        self.assertGreater(pr['pages'][0]['chars'], 500)
        self.assertEqual(len(pr['sha256']), 64)
        rpp_io.dumps_stable(pr)

    def test_native_extract_normalized_lines(self):
        pages = self.doc['pages']
        self.assertEqual(self.doc['backend'], 'native')
        self.assertEqual(len(pages), 2)
        self.assertEqual(self.doc['stats']['garbled_chars'], 0)
        self.assertGreater(len(pages[0]['lines']), 30)
        texts = [ln['text'] for ln in pages[0]['lines']]
        self.assertIn('3. Results', texts)
        self.assertIn('2.1 Sample preparation', texts)
        for ln in pages[0]['lines']:
            self.assertEqual(len(ln['bbox']), 4)
            self.assertLessEqual(ln['bbox'][0], ln['bbox'][2])
            self.assertLessEqual(ln['bbox'][1], ln['bbox'][3])
            self.assertEqual(ln['text'], rpp_io.norm_ws(ln['text']))
        self.assertNotIn(chr(0xfffd), self.parsed['full_text'])

    def test_metadata_front_matter(self):
        m = self.parsed['metadata']
        self.assertEqual(m['title'], self.truth['title'])
        self.assertEqual(m['authors'], self.truth['authors'])
        self.assertEqual(m['affiliations'], self.truth['affiliations'])
        self.assertIn(self.truth['abstract_contains'], m['abstract'])
        self.assertEqual(m['keywords'], self.truth['keywords'])
        self.assertEqual(m['page_count'], 2)
        self.assertEqual(m['body_font_size'], 10.0)
        self.assertTrue(m['title_block'])
        self.assertTrue(m['author_blocks'])
        self.assertTrue(m['abstract_blocks'])

    def test_section_hierarchy_and_parents(self):
        secs = self.parsed['sections']
        rows = [(s['number'], s['title'], s['level']) for s in secs]
        want = [(h['number'], h['title'], h['level']) for h in self.truth['headings']]
        self.assertEqual(rows, want)
        by_num = {s['number']: s for s in secs if s['number']}
        self.assertIsNone(by_num['1']['parent'])
        self.assertIsNone(by_num['2']['parent'])
        self.assertEqual(by_num['2.1']['parent'], by_num['2']['id'])
        self.assertEqual(by_num['2.2']['parent'], by_num['2']['id'])
        self.assertIn(by_num['2.1']['id'], by_num['2']['children'])
        self.assertIsNone(by_num['3']['parent'])
        self.assertEqual(by_num['1']['kind'], 'introduction')
        refs_sec = [s for s in secs if s['title'] == 'References']
        self.assertEqual(len(refs_sec), 1)
        self.assertIsNone(refs_sec[0]['number'])
        for s in secs:
            self.assertTrue(s['heading_block'])
            self.assertEqual(len(s['bbox']), 4)
        self.assertEqual(self.parsed['equations'][0]['section_id'], by_num['3']['id'])

    def test_reading_order_quality_vs_naive(self):
        tt = rpp_io.tokens(' '.join(self.truth['reading_order_lines']))
        st = rpp_io.tokens(self.parsed['full_text'])
        nt = rpp_io.tokens(self.naive)
        lcs_skill = rpp_io.lcs_ratio(tt, st)
        lcs_naive = rpp_io.lcs_ratio(tt, nt)
        self.assertGreaterEqual(lcs_skill, 0.97)
        self.assertLessEqual(lcs_naive, 0.90)
        self.assertGreater(lcs_skill - lcs_naive, 0.10)
        self.assertEqual(self.parsed['reading_order_basis'][0]['method'], 'column_gutter_xy')
        text = self.parsed['full_text']
        self.assertLess(text.index('1. Introduction'), text.index('2. Methods'))
        self.assertLess(text.index('2.1 Sample preparation'), text.index('2.2 Measurement protocol'))
        self.assertLess(text.index('2.2 Measurement protocol'), text.index('3. Results'))
        self.assertLess(text.index('3. Results'), text.index('4. Discussion'))
        self.assertLess(text.index('4. Discussion'), text.index('5. Conclusion'))
        self.assertLess(text.index('5. Conclusion'), text.index('References'))

    def test_headers_and_footers_excluded(self):
        hf = self.parsed['headers_footers']
        self.assertEqual(len(hf), 4)
        self.assertEqual(sorted(h['role'] for h in hf), ['footer', 'footer', 'header', 'header'])
        block_texts = [b['text'] for b in self.parsed['blocks']]
        for rec in hf:
            if len(rec['text']) >= 4:
                self.assertNotIn(rec['text'], self.parsed['full_text'])
            self.assertNotIn(rec['text'], block_texts)
        self.assertEqual(rpp_io.norm_ws(self.parsed['full_text']).count(self.truth['header_text']), 0)
        self.assertGreaterEqual(rpp_io.norm_ws(self.naive).count(self.truth['header_text']), 1)
        for b in self.parsed['blocks']:
            bb = b.get('bbox')
            if bb:
                self.assertGreater(bb[1], 792 * 0.085 - 1.0)
                self.assertLess(bb[3], 792 * (1 - 0.085) + 1.0)
        self.assertEqual(self.parsed['diagnostics']['headers_footers'], 4)

    def test_footnote_captured_separately(self):
        fns = self.parsed['footnotes']
        self.assertEqual(len(fns), 1)
        self.assertTrue(fns[0]['text'].startswith(self.truth['footnote_startswith']))
        self.assertEqual(fns[0]['page'], 1)
        fn_blocks = [b for b in self.parsed['blocks'] if b.get('role') == 'footnote']
        self.assertEqual(len(fn_blocks), 1)
        self.assertEqual(fn_blocks[0]['text'], fns[0]['text'])
        p1 = [b for b in self.parsed['blocks'] if b['page'] == 1]
        self.assertEqual(p1[-1]['role'], 'footnote')
        self.assertNotIn('Fictional footnote', p1[0]['text'])

    def test_table_recovery_and_caption_link(self):
        tabs = self.parsed['tables']
        self.assertEqual(len(tabs), 1)
        t = tabs[0]
        self.assertEqual(t['rows'], self.truth['table']['rows'])
        self.assertEqual((t['n_rows'], t['n_cols']), (4, 3))
        self.assertEqual(t['page'], 2)
        self.assertEqual(t['method'], 'text_grid_runs')
        self.assertEqual(t['caption'], self.truth['table']['caption'])
        self.assertEqual(t['caption_block'], 'p2-b001')
        self.assertEqual(t['confidence'], 'medium')
        md = self.parsed['full_text']
        self.assertIn('| Sample | Thickness (nm) | Coupling |', md)
        self.assertIn('| --- | --- | --- |', md)
        self.assertIn('| S3 | 25 | 0.70 |', md)
        caps = {c['kind']: c for c in self.parsed['captions']}
        self.assertEqual(caps['table']['label'], 'Table 1')
        self.assertEqual(caps['table']['target']['id'], t['id'])
        self.assertEqual(sum(1 for b in self.parsed['blocks'] if b['role'] == 'table'), 1)

    def test_equation_number_and_symbols(self):
        eqs = self.parsed['equations']
        self.assertEqual(len(eqs), 1)
        eq = eqs[0]
        self.assertEqual(eq['number'], self.truth['equation']['number'])
        self.assertEqual(eq['text'], self.truth['equation']['text'])
        self.assertEqual(eq['raw'], 'E = α h + β (1)')
        self.assertEqual(eq['symbols'], self.truth['equation']['symbols'])
        self.assertEqual(eq['page'], 1)
        self.assertGreater(eq['bbox'][0], 300.0)
        self.assertEqual(eq['raw'].count('(1)'), 1)

    def test_figure_and_captions(self):
        figs = self.parsed['figures']
        self.assertEqual(len(figs), 1)
        self.assertEqual(figs[0]['label'], 'Figure 1')
        self.assertEqual(figs[0]['page'], 2)
        self.assertTrue(figs[0]['caption_block'])
        self.assertTrue(figs[0]['caption'].startswith('Figure 1. Fictional response curve of'))
        labels = sorted((c['kind'], c['label']) for c in self.parsed['captions'])
        self.assertEqual(labels, [('figure', 'Figure 1'), ('table', 'Table 1')])
        cap_fig = [c for c in self.parsed['captions'] if c['kind'] == 'figure'][0]
        self.assertEqual(cap_fig['target']['id'], figs[0]['id'])
        self.assertEqual(cap_fig['target']['kind'], 'figure')

    def test_references_labels_and_years(self):
        refs = self.parsed['references']
        self.assertEqual([r['label'] for r in refs], [x['label'] for x in self.truth['references']])
        self.assertEqual([r['year'] for r in refs], [x['year'] for x in self.truth['references']])
        self.assertTrue(all(r['page'] == 2 for r in refs))
        self.assertTrue(refs[0]['text'].startswith('Rivera, A.'))
        self.assertTrue(all(r['doi'] is None for r in refs))
        self.assertEqual([r['index'] for r in refs], [1, 2, 3])

    def test_text_normalization_helpers(self):
        self.assertEqual(rpp_io.clean_text('ﬁle ﬂow ﬀ x'), 'file flow ff x')
        self.assertEqual(rpp_io.clean_text('a' + chr(0xa0) + 'b' + chr(0xad) + 'c'), 'a bc')
        self.assertEqual(rpp_io.norm_ws('  a \n b  '), 'a b')
        text, flags = rpp_io.join_lines(['layered ox-', 'ide electrodes'])
        self.assertEqual(text, 'layered oxide electrodes')
        self.assertIn('dehyphenated', flags)
        text, flags = rpp_io.join_lines(['第一段文字', '继续'])
        self.assertEqual(text, '第一段文字继续')
        self.assertIn('tight', flags)
        text, flags = rpp_io.join_lines(['end.', 'New para'])
        self.assertEqual(text, 'end. New para')
        self.assertEqual(flags, [])
        self.assertEqual(rpp_io.tokens('ab 中文 c1 α'), ['ab', '中', '文', 'c1'])
        self.assertTrue(rpp_io.has_math('E = α h + β'))
        self.assertFalse(rpp_io.has_math('plain english text'))
        self.assertTrue(rpp_io.has_cjk('中文 abc'))
        self.assertFalse(rpp_io.has_cjk('abc only'))
        self.assertTrue(rpp_io.is_cjk('中'))
        self.assertFalse(rpp_io.is_cjk('a'))
        self.assertEqual(rpp_io.lcs_ratio(['a', 'b', 'c'], ['a', 'c']), 0.8)
        self.assertEqual(rpp_io.lcs_ratio([], ['a']), 0.0)

    def test_flate_and_plain_pdfs_parse_identically(self):
        with open(self.paths['two_col.pdf'], 'rb') as f:
            b1 = f.read()
        with open(self.paths['two_col_plain.pdf'], 'rb') as f:
            b2 = f.read()
        self.assertNotEqual(b1, b2)
        doc2 = rpp_backends.extract_document(self.paths['two_col_plain.pdf'], backend='native', ocr='off')
        parsed2 = rpp_struct.build_document(doc2, self.cfg)
        for key in ('full_text', 'sections', 'tables', 'equations', 'captions', 'figures', 'references',
                    'headers_footers', 'footnotes', 'status'):
            self.assertEqual(parsed2[key], self.parsed[key], key)

    def test_scanned_pdf_fails_honestly_without_text_layer(self):
        doc = rpp_backends.extract_document(self.paths['scanned.pdf'], backend='native', ocr='off')
        parsed = rpp_struct.build_document(doc, self.cfg)
        self.assertEqual(parsed['status'], 'failed')
        self.assertEqual(parsed['blocks'], [])
        self.assertEqual(parsed['full_text'], '')
        self.assertEqual(parsed['sections'], [])
        self.assertIn('no_text_layer', [u['kind'] for u in parsed['uncertainties']])
        self.assertEqual(parsed['diagnostics']['garbled_chars'], 0)

    def test_encrypted_pdf_requires_password(self):
        for backend in ('native', 'auto'):
            with self.assertRaises(rpp_io.RppError) as ctx:
                rpp_backends.extract_document(self.paths['encrypted.pdf'], backend=backend, ocr='off')
            self.assertIn('encrypted PDF', str(ctx.exception))
            self.assertIn('password', str(ctx.exception))

    def test_bad_and_missing_inputs_report_errors(self):
        for backend in ('native', 'auto'):
            with self.assertRaises(rpp_io.RppError) as ctx:
                rpp_backends.extract_document(self.paths['bad.pdf'], backend=backend, ocr='off')
            self.assertIn('not a PDF', str(ctx.exception))
        with self.assertRaises(rpp_io.RppError) as ctx:
            rpp_backends.extract_document(os.path.join(self.tmp, 'missing.pdf'), backend='native', ocr='off')
        self.assertIn('PDF not found', str(ctx.exception))
        empty = os.path.join(self.tmp, 'empty.pdf')
        with open(empty, 'wb'):
            pass
        with self.assertRaises(rpp_io.RppError) as ctx:
            rpp_backends.extract_document(empty, backend='native', ocr='off')
        self.assertIn('empty', str(ctx.exception))

    def test_verify_parsed_detects_tampering(self):
        rep = rpp_verify.verify_parsed(self.parsed)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['summary']['total'], 17)
        self.assertEqual(rep['summary']['failed'], 0)
        cases = []
        bad = _clone(self.parsed)
        bad['blocks'][0]['page'] = 99
        cases.append((bad, 'page_references'))
        bad = _clone(self.parsed)
        bad['blocks'][1]['id'] = bad['blocks'][0]['id']
        cases.append((bad, 'unique_block_ids'))
        bad = _clone(self.parsed)
        bad['tables'][0]['n_rows'] = 5
        cases.append((bad, 'tables'))
        bad = _clone(self.parsed)
        bad['captions'][0]['target']['id'] = 'tbl-missing'
        cases.append((bad, 'captions_figures'))
        bad = _clone(self.parsed)
        bad['status'] = 'partial'
        cases.append((bad, 'status_consistency'))
        bad = _clone(self.parsed)
        bad['blocks'][0]['order'], bad['blocks'][1]['order'] = bad['blocks'][1]['order'], bad['blocks'][0]['order']
        cases.append((bad, 'reading_order'))
        for bad, expected in cases:
            rep = rpp_verify.verify_parsed(bad)
            self.assertFalse(rep['ok'], expected)
            failed = {c['name'] for c in rep['checks'] if not c['passed']}
            self.assertIn(expected, failed)
        self.assertFalse(rpp_verify.verify_parsed({'schema': 'wrong'})['ok'])

    def test_finalize_result_contract_and_gaps(self):
        case = {'case_id': 'case-contract-1', 'output_contract': {'fields': CONTRACT_KEYS + ['bogus_field']}}
        res = rpp_compose.finalize(self.parsed, case=case)
        self.assertEqual(res['schema'], rpp_io.SCHEMA_RESULT)
        self.assertEqual(res['case_id'], 'case-contract-1')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['contract_gaps'], ['bogus_field'])
        for key in CONTRACT_KEYS:
            self.assertIn(key, res)
        self.assertIn('bogus_field', res)
        self.assertIsNone(res['bogus_field'])
        self.assertTrue(any('[contract_gap]' in str(x) for x in res['limits']))
        self.assertEqual(res['title'], self.truth['title'])
        self.assertEqual(res['verification']['summary']['failed'], 0)
        self.assertTrue(res['result_verification']['ok'])
        self.assertEqual(res['result_verification']['summary']['total'], 6)
        kinds = {e['kind'] for e in res['evidence']}
        for kind in ('title', 'section', 'table', 'equation', 'figure', 'caption', 'references'):
            self.assertIn(kind, kinds)
        self.assertEqual(res['parsed_document']['full_text'], self.parsed['full_text'])
        self.assertIn(self.truth['title'], res['reading_markdown'])
        self.assertIn('| Sample | Thickness (nm) | Coupling |', res['reading_markdown'])
        res2 = rpp_compose.finalize(self.parsed, case={'case_id': 'case-contract-2', 'output_contract': CONTRACT_KEYS})
        self.assertEqual(res2['status'], 'success')
        self.assertNotIn('contract_gaps', res2)
        self.assertTrue(res2['result_verification']['ok'])
        res3 = rpp_compose.finalize(self.parsed, case={'case_id': 'a', 'output_contract': CONTRACT_KEYS}, case_id='b')
        self.assertEqual(res3['case_id'], 'b')
        rep = rpp_verify.verify_result(res3, contract_keys=CONTRACT_KEYS, case={'case_id': 'a'})
        self.assertFalse(rep['ok'])
        self.assertIn('case_id', {c['name'] for c in rep['checks'] if not c['passed']})
        trimmed = _clone(res2)
        del trimmed['abstract']
        rep2 = rpp_verify.verify_result(trimmed, contract_keys=CONTRACT_KEYS, case={'case_id': 'case-contract-2'})
        self.assertFalse(rep2['ok'])
        self.assertIn('contract_fields', {c['name'] for c in rep2['checks'] if not c['passed']})
        res4 = rpp_compose.finalize(self.parsed)
        self.assertEqual(res4['case_id'], 'two_col.pdf')
        self.assertTrue(res4['result_verification']['ok'])

    def test_cli_run_and_verify_end_to_end(self):
        work = os.path.join(self.tmp, 'cli-ok')
        os.makedirs(work, exist_ok=True)
        case = {'case_id': 'cli-case-77', 'pdf': 'two_col.pdf', 'output_contract': {'fields': CONTRACT_KEYS}}
        case_path = os.path.join(self.tmp, 'case.json')
        rpp_io.write_json(case_path, case)
        rc, out, err = _run_cli('run', '--case', case_path, '--out-dir', work)
        self.assertEqual(rc, 0, err[-400:])
        summary = _json_from_cli(out)
        self.assertEqual(summary['status'], 'success')
        self.assertEqual(summary['contract_gaps'], [])
        self.assertEqual(summary['verification']['failed'], 0)
        for fn in ('result.json', 'parsed.json', 'reading.md'):
            self.assertTrue(os.path.isfile(os.path.join(work, fn)), fn)
        res = rpp_io.read_json(os.path.join(work, 'result.json'))
        self.assertEqual(res['case_id'], 'cli-case-77')
        self.assertEqual(res['title'], self.truth['title'])
        self.assertEqual(len(res['sections']), 8)
        self.assertEqual(res['tables'][0]['rows'], self.truth['table']['rows'])
        self.assertEqual(res['equations'][0]['number'], '1')
        self.assertTrue(res['result_verification']['ok'])
        rc, out, err = _run_cli('verify', os.path.join(work, 'result.json'))
        self.assertEqual(rc, 0, err[-400:])
        rep = _json_from_cli(out)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['summary']['failed'], 0)
        self.assertGreaterEqual(rep['summary']['passed'], 23)

    def test_cli_edge_cases(self):
        work = os.path.join(self.tmp, 'cli-missing')
        rc, out, err = _run_cli('run', '--pdf', os.path.join(self.tmp, 'missing.pdf'), '--out-dir', work)
        self.assertEqual(rc, 0, err[-400:])
        res = rpp_io.read_json(os.path.join(work, 'result.json'))
        self.assertEqual(res['status'], 'failed')
        self.assertIn('PDF not found', str(res.get('error')))
        self.assertEqual([u['kind'] for u in res['uncertainty']], ['extract_failed'])
        self.assertIsInstance(res['case_id'], str)
        work2 = os.path.join(self.tmp, 'cli-missing-id')
        rc, out, err = _run_cli('run', '--pdf', os.path.join(self.tmp, 'missing.pdf'), '--case-id', 'fallback-id', '--out-dir', work2)
        res2 = rpp_io.read_json(os.path.join(work2, 'result.json'))
        self.assertEqual(res2['case_id'], 'fallback-id')
        bad = _clone(self.parsed)
        bad['status'] = 'partial'
        bad_path = os.path.join(self.tmp, 'bad_parsed.json')
        rpp_io.write_json(bad_path, bad)
        rc, out, err = _run_cli('verify', bad_path)
        self.assertEqual(rc, 1)
        rep = _json_from_cli(out)
        self.assertFalse(rep['ok'])
        work3 = os.path.join(self.tmp, 'cli-bad')
        rc, out, err = _run_cli('run', '--pdf', self.paths['bad.pdf'], '--backend', 'native', '--out-dir', work3)
        self.assertEqual(rc, 0, err[-400:])
        res3 = rpp_io.read_json(os.path.join(work3, 'result.json'))
        self.assertEqual(res3['status'], 'failed')
        self.assertIn('not a PDF', str(res3.get('error')))

    def test_determinism_and_reading_md_hygiene(self):
        outs = []
        for name in ('det-a', 'det-b'):
            work = os.path.join(self.tmp, name)
            rc, out, err = _run_cli('run', '--pdf', self.paths['two_col.pdf'], '--out-dir', work)
            self.assertEqual(rc, 0, err[-400:])
            outs.append(work)
        for fn in ('result.json', 'parsed.json', 'reading.md'):
            with open(os.path.join(outs[0], fn), 'rb') as f:
                a = f.read()
            with open(os.path.join(outs[1], fn), 'rb') as f:
                b = f.read()
            self.assertEqual(a, b, fn)
            self.assertFalse(a.startswith(b'\xef\xbb\xbf'), fn)
            self.assertNotIn(chr(0xfffd), a.decode('utf-8'))
        with open(os.path.join(outs[0], 'reading.md'), encoding='utf-8') as f:
            md = f.read()
        self.assertGreater(len(md), 500)
        self.assertIn(self.truth['title'], md)
        self.assertIn('| Sample | Thickness (nm) | Coupling |', md)
        self.assertIn('E = α h + β', md)
        self.assertNotIn(self.truth['header_text'], rpp_io.norm_ws(md))

    def test_naive_baseline_metrics(self):
        ev = rpp_synth._evaluate_two_col(self.parsed, self.truth, self.naive)
        self.assertGreaterEqual(ev['order_lcs_skill'], 0.97)
        self.assertLessEqual(ev['order_lcs_naive'], 0.90)
        skill = ev['skill']
        for key in ('title_ok', 'authors_ok', 'affiliations_ok', 'abstract_ok', 'keywords_ok',
                    'sections_match_truth', 'table_ok', 'equation_ok', 'references_ok', 'figure_ok', 'captions_ok'):
            self.assertTrue(skill[key], key)
        self.assertEqual(skill['sections_found'], 8)
        self.assertEqual(skill['tables_found'], 1)
        self.assertEqual(skill['equations_found'], 1)
        self.assertEqual(skill['references_found'], 3)
        self.assertEqual(skill['header_footer_leaks'], 0)
        self.assertEqual(skill['headers_footers_removed'], 4)
        naive = ev['naive_baseline']
        self.assertEqual(naive['sections_found'], 0)
        self.assertEqual(naive['headers_footers_removed'], 0)
        self.assertGreaterEqual(naive['header_footer_leaks'], 1)
        self.assertEqual(naive['tokens'], ev['tokens_naive'])

    def test_optional_backends_agree_with_native(self):
        avail = rpp_backends.available_backends()
        checked = []
        for backend in ('fitz', 'pdfplumber'):
            if not avail.get(backend):
                continue
            checked.append(backend)
            doc = rpp_backends.extract_document(self.paths['two_col.pdf'], backend=backend, ocr='off')
            parsed = rpp_struct.build_document(doc, self.cfg)
            self.assertEqual(parsed['status'], 'success', backend)
            self.assertEqual([(s['number'], s['title'], s['level']) for s in parsed['sections']],
                             [(s['number'], s['title'], s['level']) for s in self.parsed['sections']], backend)
            self.assertEqual(parsed['tables'][0]['rows'], self.truth['table']['rows'], backend)
            self.assertEqual(parsed['equations'][0]['number'], '1', backend)
            self.assertEqual(parsed['equations'][0]['text'], self.truth['equation']['text'], backend)
            self.assertEqual(rpp_io.tokens(parsed['full_text']), rpp_io.tokens(self.parsed['full_text']), backend)
            self.assertTrue(rpp_verify.verify_parsed(parsed)['ok'], backend)
        if not checked:
            self.assertEqual(avail.get('native'), 'builtin')




def _parse_native(pdf_path, max_pages=None, cfg=None):
    doc = rpp_backends.extract_document(pdf_path, backend='native', ocr='off', max_pages=max_pages)
    return rpp_struct.build_document(doc, cfg or rpp_io.load_config(CONFIG))


def _build_sparse_pdf():
    st = rpp_synth.Stream()
    st.text(72.0, 300.0, 'Sparse page note', 10.0)
    st.image(100.0, 400.0, 300.0, 200.0)
    c = rpp_synth._stream_obj('', st.data(), compress=True)
    f1 = rpp_synth._shared_font_objs()[0]
    res = '/Resources << /Font << /F1 5 0 R >> /XObject << /Im1 6 0 R >> >>'
    page = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            page, c, f1, rpp_synth._image_obj()]
    return rpp_synth.build_pdf(objs)


class ColumnAndDegradationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-col-')
        cls.cfg = rpp_io.load_config(CONFIG)
        blobs = {'aligned_cols.pdf': rpp_synth.build_aligned_two_col(),
                 'three_col.pdf': rpp_synth.build_three_col(),
                 'hard_features.pdf': rpp_synth.build_hard(),
                 'sparse.pdf': _build_sparse_pdf()}
        cls.paths = {}
        for name in sorted(blobs):
            path = os.path.join(cls.tmp, name)
            with open(path, 'wb') as f:
                f.write(blobs[name])
            cls.paths[name] = path
        cls.aligned = _parse_native(cls.paths['aligned_cols.pdf'], cfg=cls.cfg)
        cls.three = _parse_native(cls.paths['three_col.pdf'], cfg=cls.cfg)
        cls.trunc = _parse_native(cls.paths['hard_features.pdf'], max_pages=1, cfg=cls.cfg)
        cls.aligned_ev = rpp_synth._evaluate_columns(
            cls.aligned, rpp_synth.truth_aligned_two_col(), rpp_synth.naive_stream_text(cls.paths['aligned_cols.pdf']))
        cls.three_ev = rpp_synth._evaluate_columns(
            cls.three, rpp_synth.truth_three_col(), rpp_synth.naive_stream_text(cls.paths['three_col.pdf']))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_aligned_rows_are_not_read_as_rows(self):
        parsed = self.aligned
        ev = self.aligned_ev
        s = ev['skill']
        self.assertEqual(parsed['status'], 'success')
        self.assertEqual(parsed['uncertainties'], [])
        self.assertEqual(s['columns_page1'], 2)
        self.assertEqual(s['method_page1'], 'column_gutter_xy')
        self.assertEqual(s['gutters_page1'], [[269.0, 318.0]])
        self.assertTrue(s['sections_match_truth'] and s['front_matter_ok'])
        self.assertTrue(s['title_ok'] and s['authors_ok'] and s['affiliations_ok'])
        self.assertEqual((s['tables_found'], s['equations_found']), (0, 0))
        self.assertEqual(parsed['metadata']['front_matter'], [rpp_synth.BANNER_A])
        self.assertGreaterEqual(ev['order_lcs_skill'], 0.97)
        self.assertLessEqual(ev['order_lcs_naive'], 0.70)
        self.assertGreater(ev['order_lcs_skill'] - ev['order_lcs_naive'], 0.15)
        text = parsed['full_text']
        self.assertLess(text.index('1. Introduction'), text.index('2. Methods'))
        self.assertLess(text.index('2. Methods'), text.index('3. Results'))
        self.assertLess(text.index('3. Results'), text.index('4. Conclusion'))
        self.assertTrue(rpp_verify.verify_parsed(parsed)['ok'])

    def test_three_column_order_and_repeated_header(self):
        parsed = self.three
        ev = self.three_ev
        s = ev['skill']
        self.assertEqual(parsed['status'], 'success')
        self.assertEqual(parsed['uncertainties'], [])
        self.assertEqual(s['columns_page1'], 3)
        self.assertEqual(s['method_page1'], 'multi_column_gutter_xy')
        self.assertEqual(s['gutters_page1'], [[198.0, 222.0], [372.0, 404.0]])
        self.assertEqual(s['basis_pages'], 2)
        for b in parsed['reading_order_basis']:
            self.assertEqual((b['columns'], b['method']), (3, 'multi_column_gutter_xy'))
            self.assertEqual(len(b['gutters']), 2)
        self.assertTrue(s['sections_match_truth'])
        self.assertEqual(s['sections_found'], 9)
        self.assertTrue(s['front_matter_ok'])
        self.assertEqual(parsed['metadata']['front_matter'], [])
        self.assertEqual(len(parsed['metadata']['authors']), 6)
        hf = parsed['headers_footers']
        self.assertEqual([(h['page'], h['role']) for h in hf],
                         [(1, 'header'), (1, 'footer'), (2, 'header'), (2, 'footer')])
        for rec in hf:
            if rec['role'] == 'header':
                self.assertEqual(rec['text'], rpp_io.norm_ws(rpp_synth.RUNHEAD_3))
        self.assertNotIn(rpp_io.norm_ws(rpp_synth.RUNHEAD_3), rpp_io.norm_ws(parsed['full_text']))
        self.assertEqual((s['tables_found'], s['equations_found']), (0, 0))
        self.assertGreaterEqual(ev['order_lcs_skill'], 0.97)
        self.assertLessEqual(ev['order_lcs_naive'], 0.60)
        self.assertGreater(ev['order_lcs_skill'] - ev['order_lcs_naive'], 0.20)
        self.assertGreaterEqual(ev['naive_baseline']['header_leaks'], 2)
        text = parsed['full_text']
        self.assertLess(text.index('5. Conclusion'), text.index('Appendix'))
        self.assertLess(text.index('Appendix'), text.index('6. Robustness'))
        self.assertLess(text.index('8. Outlook'), text.index('The last column has no title.'))
        self.assertTrue(rpp_verify.verify_parsed(parsed)['ok'])

    def test_zero_page_sparse_and_truncated_degradation(self):
        cfg = self.cfg
        empty_doc = {'file': 'empty.pdf', 'backend': 'native', 'pages': [], 'stats': {'garbled_chars': 0},
                     'warnings': [], 'truncated': False, 'total_pages': 0}
        p0 = rpp_struct.build_document(empty_doc, cfg)
        self.assertEqual(p0['status'], 'failed')
        self.assertEqual(p0['blocks'], [])
        self.assertIn('no_pages', [u['kind'] for u in p0['uncertainties']])
        self.assertTrue(rpp_verify.verify_parsed(p0)['ok'])
        sparse = _parse_native(self.paths['sparse.pdf'], cfg=cfg)
        kinds = [u['kind'] for u in sparse['uncertainties']]
        self.assertEqual(sparse['status'], 'partial')
        self.assertIn('sparse_text_layer', kinds)
        self.assertTrue(sparse['blocks'])
        self.assertTrue(rpp_verify.verify_parsed(sparse)['ok'])
        doc = rpp_backends.extract_document(self.paths['hard_features.pdf'], backend='native', ocr='off', max_pages=1)
        self.assertTrue(doc['truncated'])
        self.assertEqual(doc['total_pages'], 2)
        self.assertEqual(len(doc['pages']), 1)
        self.assertTrue(any('max_pages' in str(w) for w in doc['warnings']))
        trunc = self.trunc
        self.assertTrue(trunc['diagnostics']['truncated'])
        self.assertIn('truncated', [u['kind'] for u in trunc['uncertainties']])
        self.assertEqual(trunc['status'], 'partial')
        self.assertEqual([(s['number'], s['title']) for s in trunc['sections']],
                         [('1', 'Introduction'), ('2', 'Methods')])
        self.assertEqual(len(trunc['equations']), 1)
        self.assertEqual(trunc['metadata']['title'], rpp_synth.TITLE_H)
        self.assertTrue(rpp_verify.verify_parsed(trunc)['ok'])
        res = rpp_compose.finalize(trunc, case={'case_id': 'trunc-1'})
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['result_verification']['ok'])
        self.assertIn('truncated', [h['kind'] for h in res['handoff']])
        act = [h['action'] for h in res['handoff'] if h['kind'] == 'truncated'][0]
        self.assertIn('max_pages', act)
        self.assertTrue(any('[truncated]' in x for x in res['limits']))




class HardFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-hard-')
        cls.cfg = rpp_io.load_config(CONFIG)
        cls.truth = rpp_synth.truth_hard()
        blobs = {'hard_features.pdf': rpp_synth.build_hard(),
                 'form_xobject.pdf': rpp_synth.build_form_xobject(),
                 'ucs2_font.pdf': rpp_synth.build_ucs2_font()}
        cls.paths = {}
        for name in sorted(blobs):
            path = os.path.join(cls.tmp, name)
            with open(path, 'wb') as f:
                f.write(blobs[name])
            cls.paths[name] = path
        cls.parsed = _parse_native(cls.paths['hard_features.pdf'], cfg=cls.cfg)
        cls.ev = rpp_synth._evaluate_hard(cls.parsed, cls.truth,
                                          rpp_synth.naive_stream_text(cls.paths['hard_features.pdf']))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_hard_fixture_scripts_tables_refs_and_links(self):
        parsed = self.parsed
        truth = self.truth
        s = self.ev['skill']
        meta = parsed['metadata']
        self.assertEqual(parsed['status'], 'success')
        self.assertEqual(parsed['uncertainties'], [])
        self.assertEqual(meta['title'], truth['title'])
        self.assertEqual(meta['authors'], truth['authors'])
        self.assertEqual(meta['affiliations'], truth['affiliations'])
        self.assertEqual(meta['keywords'], truth['keywords'])
        self.assertIn(truth['abstract_contains'], meta['abstract'])
        self.assertEqual(meta['front_matter'], truth['front_matter'])
        self.assertIn('1.60x', meta['title_basis'])
        self.assertEqual([(x['number'], x['title']) for x in parsed['sections']],
                         [(h['number'], h['title']) for h in truth['headings']])
        self.assertEqual(len(parsed['equations']), 1)
        eq = parsed['equations'][0]
        self.assertEqual((eq['number'], eq['text'], eq['symbols']), ('2', 'P = α x + γ', ['α', 'γ']))
        self.assertEqual(len(parsed['tables']), 1)
        t = parsed['tables'][0]
        self.assertEqual(t['rows'], truth['table']['rows'])
        self.assertEqual((t['n_rows'], t['n_cols'], t['numeric_cols']), (4, 4, [1, 2]))
        self.assertEqual(t['caption'], truth['table']['caption'])
        self.assertEqual(t['page'], 2)
        got_refs = [{k: r.get(k) for k in ('label', 'year', 'authors', 'title', 'venue', 'doi', 'url', 'arxiv')}
                    for r in parsed['references']]
        self.assertEqual(got_refs, truth['references'])
        blocks = {b['id']: b for b in parsed['blocks']}
        sc_blocks = [b for b in parsed['blocks'] if b.get('scripts')]
        self.assertEqual(len(sc_blocks), 1)
        sup = [x for x in sc_blocks[0]['scripts'] if x['kind'] == 'sup']
        self.assertEqual([x['text'] for x in sup], truth['sup_scripts'])
        bb = sc_blocks[0]['bbox']
        for x in sup:
            sb = x['bbox']
            self.assertTrue(bb[0] - 2 <= sb[0] and bb[1] - 2 <= sb[1] and sb[2] <= bb[2] + 2 and sb[3] <= bb[3] + 2)
            self.assertIn(x['text'], sc_blocks[0]['text'])
        self.assertIn('electrochemical', parsed['full_text'])
        self.assertIn('first-order', parsed['full_text'])
        self.assertEqual(parsed['diagnostics']['garbled_chars'], 0)
        links = [b for b in parsed['blocks'] if b.get('continued_to') or b.get('continued_from')]
        self.assertEqual(len(links), 2)
        a = [b for b in links if b.get('continued_to')][0]
        c = blocks[a['continued_to']]
        self.assertEqual(c['page'], a['page'] + 1)
        self.assertEqual(c.get('continued_from'), a['id'])
        self.assertTrue(a['text'].endswith('electrochemical response'))
        self.assertTrue(c['text'].startswith(truth['continuation_pair'][1]))
        self.assertEqual([h['role'] for h in parsed['headers_footers']], ['footer', 'footer'])
        self.assertFalse([b for b in parsed['blocks'] if b['role'] == 'page_number'])
        for key in ('sup_scripts_ok', 'dehyphenated_ok', 'ligature_ok', 'cross_page_link_ok', 'table_ok',
                    'equation_ok', 'references_ok', 'sections_match_truth', 'front_matter_ok'):
            self.assertTrue(s[key], key)
        rep = rpp_verify.verify_parsed(parsed)
        self.assertTrue(rep['ok'])
        names = [x['name'] for x in rep['checks']]
        self.assertIn('cross_page_links', names)
        self.assertIn('scripts_traceable', names)
        self.assertEqual(rep['summary']['total'], 17)

    def test_reference_styles_and_field_parser(self):
        lines = list(rpp_synth.REF_H)
        block = {'id': 'refs-1', 'page': 2, 'bbox': [54.0, 300.0, 540.0, 340.0],
                 'text': ' '.join(lines),
                 'lines': [{'text': t, 'bbox': [54.0, 300.0 + 12.0 * i, 540.0, 310.0 + 12.0 * i]}
                           for i, t in enumerate(lines)]}
        entries = rpp_struct.parse_references([block])
        got = [{k: e.get(k) for k in ('label', 'year', 'authors', 'title', 'venue', 'doi', 'url', 'arxiv', 'page', 'block_id')}
               for e in entries]
        want = []
        for r in self.truth['references']:
            row = dict(r)
            row.update({'page': 2, 'block_id': 'refs-1'})
            want.append(row)
        self.assertEqual(got, want)
        self.assertEqual([e['index'] for e in entries], [1, 2, 3])
        self.assertEqual([e['text'] for e in entries], [t[3:] for t in lines])
        inline = ('[1] Rivera, A. (2024). Fictional layered oxide models. J. Synth. Mat. 12, 1-9. '
                  '[2] Okafor, C. (2025). Synthetic electrodes: a parser fixture. Imaginary Reviews 3, 45-52.')
        b2 = {'id': 'refs-2', 'page': 2, 'bbox': [54.0, 350.0, 540.0, 362.0], 'text': inline,
              'lines': [{'text': inline, 'bbox': [54.0, 350.0, 540.0, 362.0]}]}
        e2 = rpp_struct.parse_references([b2])
        self.assertEqual([e['label'] for e in e2], ['[1]', '[2]'])
        self.assertEqual([e['year'] for e in e2], ['2024', '2025'])
        self.assertEqual(e2[0]['authors'], 'Rivera, A.')
        self.assertEqual(e2[0]['title'], 'Fictional layered oxide models')
        self.assertEqual(e2[0]['venue'], 'J. Synth. Mat. 12, 1-9')
        self.assertEqual(e2[1]['authors'], 'Okafor, C.')
        self.assertEqual(e2[1]['title'], 'Synthetic electrodes: a parser fixture')
        plain = 'Rivera, A., and Chen, B. 2023. Layered oxide models without markers. Fictional Journal 5, 10-20.'
        self.assertEqual(rpp_struct.split_reference_block({'text': plain, 'lines': [{'text': plain}]}), [(None, plain)])
        f = rpp_struct._ref_fields(plain)
        self.assertEqual((f['authors'], f['title'], f['venue']),
                         ('Rivera, A., and Chen, B.', 'Layered oxide models without markers', 'Fictional Journal 5, 10-20'))
        b4 = {'id': 'refs-3', 'page': 2, 'bbox': [54.0, 370.0, 540.0, 420.0], 'text': 'continued references',
              'lines': [{'text': '4. Rivera, A. (2024). Layered electrodes without markers. J. Synth. Mat.', 'bbox': [54.0, 370.0, 540.0, 381.0]},
                        {'text': '12, 1-9.', 'bbox': [54.0, 383.0, 540.0, 394.0]},
                        {'text': '5. Okafor, C. (2025). Synthetic response curves that wrap.', 'bbox': [54.0, 396.0, 540.0, 407.0]},
                        {'text': 'Imaginary Reviews 3, 45-52.', 'bbox': [54.0, 409.0, 540.0, 420.0]}]}
        e4 = rpp_struct.parse_references([b4])
        self.assertEqual([e['label'] for e in e4], ['4.', '5.'])
        self.assertEqual(e4[0]['authors'], 'Rivera, A.')
        self.assertEqual(e4[0]['title'], 'Layered electrodes without markers')
        self.assertEqual(e4[0]['venue'], 'J. Synth. Mat. 12, 1-9')
        self.assertEqual(e4[1]['title'], 'Synthetic response curves that wrap')
        self.assertEqual(e4[1]['venue'], 'Imaginary Reviews 3, 45-52')

    def test_native_form_xobject_and_ucs2_font_support(self):
        cases = (('form_xobject.pdf', rpp_synth.FORM_TITLE, rpp_synth.FORM_BODY),
                 ('ucs2_font.pdf', rpp_synth.UCS2_TITLE, rpp_synth.UCS2_BODY))
        for name, title, body in cases:
            doc = rpp_backends.extract_document(self.paths[name], backend='native', ocr='off')
            parsed = rpp_struct.build_document(doc, self.cfg)
            self.assertEqual(len(doc['pages']), 1, name)
            self.assertEqual(parsed['status'], 'success', name)
            self.assertEqual(parsed['uncertainties'], [], name)
            self.assertEqual(parsed['metadata']['title'], title, name)
            self.assertIn('1.50x', parsed['metadata']['title_basis'], name)
            self.assertIn(body, parsed['full_text'], name)
            self.assertEqual(parsed['diagnostics']['garbled_chars'], 0, name)
            self.assertTrue(rpp_verify.verify_parsed(parsed)['ok'], name)
        doc = rpp_backends.extract_document(self.paths['form_xobject.pdf'], backend='native', ocr='off')
        texts = [ln['text'] for pg in doc['pages'] for ln in pg['lines']]
        self.assertIn(rpp_synth.FORM_BODY, texts)

    def test_new_checks_detect_tampering(self):
        parsed = self.parsed
        bad = _clone(parsed)
        src = [b for b in bad['blocks'] if b.get('continued_to')][0]
        tgt = [b for b in bad['blocks'] if b['id'] == src['continued_to']][0]
        tgt['continued_from'] = None
        rep = rpp_verify.verify_parsed(bad)
        self.assertFalse(rep['ok'])
        self.assertIn('cross_page_links', {x['name'] for x in rep['checks'] if not x['passed']})
        bad = _clone(parsed)
        sb = [b for b in bad['blocks'] if b.get('scripts')][0]
        sb['scripts'][0]['text'] = 'Z'
        rep = rpp_verify.verify_parsed(bad)
        self.assertFalse(rep['ok'])
        self.assertIn('scripts_traceable', {x['name'] for x in rep['checks'] if not x['passed']})
        bad = _clone(parsed)
        sb = [b for b in bad['blocks'] if b.get('scripts')][0]
        sb['scripts'][0]['bbox'] = [0.0, 0.0, 5.0, 5.0]
        rep = rpp_verify.verify_parsed(bad)
        self.assertIn('scripts_traceable', {x['name'] for x in rep['checks'] if not x['passed']})
        res = rpp_compose.finalize(parsed, case={'case_id': 'tamper-ev'})
        self.assertTrue(res['result_verification']['ok'])
        self.assertEqual(res['result_verification']['summary']['total'], 6)
        res['evidence'][0]['block_id'] = 'p9-b999'
        rep = rpp_verify.verify_result(res, case={'case_id': 'tamper-ev'})
        self.assertFalse(rep['ok'])
        self.assertIn('evidence_links', {x['name'] for x in rep['checks'] if not x['passed']})




class ComposeContractCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-comp-')
        cls.cfg = rpp_io.load_config(CONFIG)
        cls.pdf = os.path.join(cls.tmp, 'hard_features.pdf')
        with open(cls.pdf, 'wb') as f:
            f.write(rpp_synth.build_hard())
        cls.parsed = _parse_native(cls.pdf, cfg=cls.cfg)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_contract_heuristics_resolve_nested_field_names(self):
        fields = ['paper_title', 'bibliography', 'full_text_content', 'evidence_locations',
                  'uncertainty_notes', 'page_count', 'section_outline', 'equations_list',
                  'table_data', 'mystery_score']
        case = {'case_id': 'heur-1', 'task': {'contract': {'required_fields': fields}}}
        self.assertEqual(rpp_compose.contract_keys(case), fields)
        res = rpp_compose.finalize(self.parsed, case=case)
        self.assertEqual(res['contract_gaps'], ['mystery_score'])
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['title'], rpp_synth.TITLE_H)
        self.assertEqual(res['page_count'], 2)
        self.assertEqual(len(res['bibliography']), 3)
        self.assertEqual(res['full_text_content'], res['full_text'])
        self.assertIn('Traceable Parsing of Scripts', res['full_text_content'])
        self.assertEqual([e['kind'] for e in res['evidence_locations']],
                         [e['kind'] for e in res['evidence']])
        self.assertTrue(res['evidence_locations'])
        self.assertEqual(res['uncertainty_notes'], res['uncertainty'])
        self.assertEqual([(s['number'], s['title']) for s in res['section_outline']],
                         [(h['number'], h['title']) for h in rpp_synth.truth_hard()['headings']])
        self.assertEqual(len(res['equations_list']), 1)
        self.assertEqual(res['table_data'][0]['rows'], rpp_synth.TABLE_ROWS_H)
        self.assertEqual(res['contract_resolution']['paper_title'], 'title')
        self.assertEqual(res['contract_resolution']['bibliography'], 'references')
        self.assertEqual(res['contract_resolution']['page_count'], 'len(pages)')
        self.assertIsNone(res['contract_resolution']['mystery_score'])
        self.assertEqual([h['kind'] for h in res['handoff']], ['contract_gap'])
        self.assertIn('mystery_score', res['state_reason'])
        self.assertEqual(res['headers_footers'][0]['role'], 'footer')
        self.assertEqual(res['footnotes'], [])
        self.assertTrue(res['result_verification']['ok'])

    def test_attach_fills_gaps_and_protects_fields(self):
        case = {'case_id': 'heur-2', 'output_contract': {'fields': ['title', 'mystery_score']}}
        res = rpp_compose.finalize(self.parsed, case=case)
        self.assertEqual(res['contract_gaps'], ['mystery_score'])
        self.assertEqual(res['status'], 'partial')
        val = {'value': 42, 'evidence': 'fictional'}
        upd = rpp_compose.attach(res, {'mystery_score': val}, case=case)
        self.assertNotIn('contract_gaps', upd)
        self.assertEqual(upd['status'], 'success')
        self.assertEqual(upd['mystery_score'], val)
        self.assertEqual(upd['contract_resolution']['mystery_score'], 'attached')
        self.assertEqual(upd['handoff'], [])
        self.assertIn('no uncertainty', upd['state_reason'])
        self.assertTrue(upd['result_verification']['ok'])
        for patch in ({'mystery_score': {'value': 7}}, {'title': 'Replaced title'}, {'parsed_document': {}}):
            with self.assertRaises(rpp_io.RppError):
                rpp_compose.attach(res, patch, case=case)
        r2 = _clone(res)
        rpp_compose.attach(r2, {'title': 'Replaced title'}, case=case, force=True)
        self.assertEqual(r2['title'], 'Replaced title')
        r3 = _clone(res)
        rpp_compose.attach(r3, {'extra_note': 'kept'}, case=None, require=['extra_note', 'missing_note'])
        self.assertEqual(r3['extra_note'], 'kept')
        self.assertEqual(r3['contract_gaps'], ['missing_note'])
        self.assertEqual(r3['status'], 'partial')
        self.assertIn('missing_note', r3['state_reason'])
        with self.assertRaises(rpp_io.RppError):
            rpp_compose.attach({'schema': 'wrong'}, {'a': 1})
        with self.assertRaises(rpp_io.RppError):
            rpp_compose.attach(res, ['not', 'a', 'dict'])

    def test_overview_and_cli_discovery_attach_flow(self):
        case_dir = os.path.join(self.tmp, 'case dir with spaces')
        nested = os.path.join(case_dir, 'docs')
        os.makedirs(nested, exist_ok=True)
        pdf_path = os.path.join(nested, 'hard features.pdf')
        shutil.copyfile(self.pdf, pdf_path)
        case = {'case_id': 'cli-dir-1', 'document': {'path': 'docs/hard features.pdf'},
                'output_contract': {'fields': ['title', 'references', 'custom_note']}}
        rpp_io.write_json(os.path.join(case_dir, 'case.json'), case)
        work = os.path.join(self.tmp, 'cli out dir')
        rc, out, err = _run_cli('run', '--case', case_dir, '--out-dir', work)
        self.assertEqual(rc, 0, err[-400:])
        summary = _json_from_cli(out)
        self.assertEqual(summary['status'], 'success')
        self.assertEqual(summary['contract_gaps'], ['custom_note'])
        res0 = rpp_io.read_json(os.path.join(work, 'result.json'))
        self.assertEqual(res0['status'], 'partial')
        self.assertEqual(res0['contract_gaps'], ['custom_note'])
        self.assertEqual(summary['title'], rpp_synth.TITLE_H)
        self.assertEqual(summary['sections'], 5)
        self.assertEqual(summary['verification']['failed'], 0)
        res_path = os.path.join(work, 'result.json')
        rc, out, err = _run_cli('overview', res_path)
        self.assertEqual(rc, 0, err[-400:])
        ov = _json_from_cli(out)
        self.assertEqual(ov['case_id'], 'cli-dir-1')
        self.assertEqual(ov['counts']['pages'], 2)
        self.assertEqual(ov['counts']['sections'], 5)
        self.assertEqual(ov['counts']['tables'], 1)
        self.assertEqual(ov['counts']['references'], 3)
        self.assertEqual(ov['contract_gaps'], ['custom_note'])
        self.assertEqual(ov['handoff'][0]['kind'], 'contract_gap')
        self.assertEqual(ov['verification'], {'total': 17, 'passed': 17, 'failed': 0})
        self.assertEqual(ov['result_verification'], {'total': 6, 'passed': 6, 'failed': 0})
        patch1 = os.path.join(self.tmp, 'patch1.json')
        patch2 = os.path.join(self.tmp, 'patch2.json')
        rpp_io.write_json(patch1, {'custom_note': 'fictional note'})
        rpp_io.write_json(patch2, {'custom_note': 'different fictional note'})
        rc, out, err = _run_cli('attach', res_path, '--patch', patch1, '--case', case_dir)
        self.assertEqual(rc, 0, err[-400:])
        att = _json_from_cli(out)
        self.assertEqual(att['status'], 'success')
        self.assertEqual(att['contract_gaps'], [])
        self.assertEqual(att['result_verification'], {'total': 6, 'passed': 6, 'failed': 0})
        res = rpp_io.read_json(res_path)
        self.assertEqual(res['custom_note'], 'fictional note')
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['contract_resolution']['custom_note'], 'attached')
        self.assertTrue(res['result_verification']['ok'])
        rc, out, err = _run_cli('attach', res_path, '--patch', patch2, '--case', case_dir)
        self.assertEqual(rc, 2)
        self.assertIn('refusing to overwrite', out)
        self.assertEqual(rpp_io.read_json(res_path)['custom_note'], 'fictional note')
        rc, out, err = _run_cli('attach', res_path, '--patch', patch2, '--case', case_dir, '--force')
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(rpp_io.read_json(res_path)['custom_note'], 'different fictional note')
        owned = os.path.join(self.tmp, 'patch_owned.json')
        rpp_io.write_json(owned, {'schema': 'hijack'})
        rc, out, err = _run_cli('attach', res_path, '--patch', owned)
        self.assertEqual(rc, 2)
        self.assertIn('owned by the pipeline', out)
        glob_dir = os.path.join(self.tmp, 'glob case')
        os.makedirs(glob_dir, exist_ok=True)
        shutil.copyfile(self.pdf, os.path.join(glob_dir, 'paper.pdf'))
        rpp_io.write_json(os.path.join(glob_dir, 'case.json'), {'case_id': 'glob-1'})
        work2 = os.path.join(self.tmp, 'cli glob out')
        rc, out, err = _run_cli('run', '--case', glob_dir, '--out-dir', work2)
        self.assertEqual(rc, 0, err[-400:])
        summary2 = _json_from_cli(out)
        self.assertEqual(summary2['status'], 'success')
        self.assertEqual(summary2['title'], rpp_synth.TITLE_H)
        res2 = rpp_io.read_json(os.path.join(work2, 'result.json'))
        self.assertEqual(res2['case_id'], 'glob-1')
        self.assertTrue(res2['result_verification']['ok'])


if __name__ == '__main__':
    unittest.main()
