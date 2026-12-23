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
        self.assertEqual(rep['summary']['total'], 15)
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
        self.assertEqual(res['result_verification']['summary']['total'], 5)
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
        self.assertGreaterEqual(rep['summary']['passed'], 20)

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


if __name__ == '__main__':
    unittest.main()
