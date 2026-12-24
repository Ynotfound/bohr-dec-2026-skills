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
import rpp_native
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
        self.assertEqual(summary['status'], 'partial')
        self.assertEqual(summary['parsed_status'], 'success')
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


class QaDiscoveryAndAutoAnswerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-qa-')
        cls.cfg = rpp_io.load_config(CONFIG)
        cls.two_pdf = os.path.join(cls.tmp, 'two_col.pdf')
        with open(cls.two_pdf, 'wb') as f:
            f.write(rpp_synth.build_two_col(compress=True))
        cls.hard_pdf = os.path.join(cls.tmp, 'hard.pdf')
        with open(cls.hard_pdf, 'wb') as f:
            f.write(rpp_synth.build_hard())
        cls.two = rpp_struct.build_document(
            rpp_backends.extract_document(cls.two_pdf, backend='native', ocr='off'), cls.cfg)
        cls.hard = rpp_struct.build_document(
            rpp_backends.extract_document(cls.hard_pdf, backend='native', ocr='off'), cls.cfg)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_question_discovery_shapes_and_required_filter(self):
        case = {'case_id': 'qa-1',
                'questions': [{'id': 'q1', 'question': 'How many pages?'}, 'What is the title?'],
                'required_answers': ['q1', 'answers', 'q9']}
        qs = rpp_compose.discover_questions(case)
        ids = [q['id'] for q in qs]
        self.assertEqual(ids[:2], ['q1', 'Q2'])
        self.assertIn('q9', ids)
        self.assertNotIn('answers', ids)
        by = {q['id']: q for q in qs}
        self.assertTrue(by['q1']['required'])
        self.assertTrue(by['q9']['required'])
        self.assertFalse(by['Q2']['required'])
        self.assertEqual(by['q1']['question'], 'How many pages?')
        self.assertIsNone(by['q9']['question'])
        self.assertEqual(by['q9']['source'], 'required_answers')
        lines = rpp_compose.discover_questions({'questions': 'First question here?\nSecond question here?'})
        self.assertEqual([q['question'] for q in lines], ['First question here?', 'Second question here?'])
        self.assertEqual([q['id'] for q in lines], ['Q1', 'Q2'])
        dm = rpp_compose.discover_questions({'questions': {'a1': 'Question A?', 'a2': 'Question B?'}})
        self.assertEqual([(q['id'], q['question']) for q in dm], [('a1', 'Question A?'), ('a2', 'Question B?')])
        dup = rpp_compose.discover_questions({'questions': [{'id': 'x', 'question': 'One?'}, {'id': 'x', 'question': 'Two?'}]})
        self.assertEqual([q['id'] for q in dup], ['x', 'x-2'])
        self.assertEqual(rpp_compose.discover_questions({'case_id': 'none'}), [])
        self.assertEqual(rpp_compose.discover_questions(None), [])

    def test_auto_answer_objects_and_guards(self):
        p = self.two
        truth = rpp_synth.truth_two_col()
        ids = {b['id'] for b in p['blocks']}

        def ask(q):
            return rpp_compose.auto_answer(q, p)

        a = ask('How many pages does the paper contain?')
        self.assertEqual((a['answer'], a['value'], a['method']), ('2', 2, 'rule:page_count'))
        self.assertEqual(a['evidence_class'], 'direct')
        self.assertTrue(a['evidence'] and a['evidence'][0]['block_id'] in ids)
        a = ask('List all section titles.')
        self.assertEqual(a['method'], 'rule:section_list')
        self.assertIn('Methods', a['answer'])
        self.assertEqual(len(a['evidence']), len(p['sections']))
        self.assertEqual(ask('How many sections are there?')['value'], len(p['sections']))
        self.assertEqual(ask('How many tables are in the document?')['value'], len(p['tables']))
        self.assertEqual(ask('How many tables are in the document?')['method'], 'rule:table_count')
        self.assertEqual(ask('How many figures are included?')['value'], len(p['figures']))
        self.assertEqual(ask('How many equations are present?')['value'], len(p['equations']))
        a = ask('How many references are listed?')
        self.assertEqual((a['value'], a['method']), (len(p['references']), 'rule:reference_count'))
        self.assertTrue(a['evidence'] and a['evidence'][0]['page'] in (1, 2))
        self.assertEqual(ask('List the references.')['method'], 'rule:reference_list')
        self.assertEqual(ask('What is the first author?')['answer'], truth['authors'][0])
        self.assertEqual(ask('How many authors are there?')['value'], len(truth['authors']))
        self.assertIn('Department of Fictional Materials', ask('What are the author affiliations?')['answer'])
        self.assertIn(truth['abstract_contains'], ask('What does the abstract say?')['answer'])
        self.assertEqual(ask('What are the keywords?')['value'], truth['keywords'])
        self.assertEqual(ask('What is the paper title?')['answer'], truth['title'])
        self.assertIsNone(ask('What is the year of the measurement campaign?'))
        self.assertIsNone(ask('What do the authors conclude about the electrode?'))
        self.assertIsNone(ask('Who is the corresponding author?'))
        self.assertIsNone(ask('What is the title of the table?'))
        self.assertIsNone(ask(''))
        self.assertIsNone(ask('Unrelated question about quantum gravity?'))

    def test_auto_answer_metadata_fields(self):
        p = self.hard
        m = p['metadata']
        self.assertEqual(m['doi'], '10.9999/fict.2026.0001')
        a = rpp_compose.auto_answer('What is the DOI of this paper?', p)
        self.assertEqual((a['answer'], a['method']), (m['doi'], 'rule:doi'))
        self.assertEqual(a['evidence'][0]['block_id'], m['doi_block'])
        a = rpp_compose.auto_answer('In which year was the article published?', p)
        self.assertEqual((a['answer'], a['method']), ('2026', 'rule:year'))
        self.assertEqual(a['evidence_class'], 'direct')
        self.assertIn('banner', a['reason'])
        a = rpp_compose.auto_answer('Which journal or venue published this work?', p)
        self.assertEqual((a['answer'], a['method']), ('Synthetic Preprints in Materials', 'rule:venue'))
        a = rpp_compose.auto_answer('What is the title of the paper?', p)
        self.assertEqual((a['answer'], a['method']), (rpp_synth.TITLE_H, 'rule:title'))
        # arXiv-only metadata: the year is inferred from the identifier, not quoted
        fake = _clone(p)
        fake['metadata'].update({'arxiv': 'arXiv:2501.00003', 'arxiv_block': None, 'year': 2025,
                                 'year_basis': 'arXiv identifier', 'year_block': None})
        a = rpp_compose.auto_answer('What is the arXiv identifier?', fake)
        self.assertEqual((a['answer'], a['method']), ('arXiv:2501.00003', 'rule:arxiv'))
        self.assertEqual(a['evidence'], [{'page': 1, 'locator': 'metadata.arxiv'}])
        a = rpp_compose.auto_answer('In which year was it published?', fake)
        self.assertEqual(a['evidence_class'], 'inferred')
        self.assertIn('arXiv', a['reason'])
        self.assertEqual(a['evidence'], [{'page': 1, 'locator': 'metadata.year'}])

    def test_finalize_auto_answers_grounded(self):
        case = {'case_id': 'auto-ok', 'questions': [
            {'id': 'q1', 'question': 'How many pages are there?'},
            {'id': 'q2', 'question': 'What is the DOI?'},
            {'id': 'q3', 'question': 'In which year was the article published?'},
            {'id': 'q4', 'question': 'Which journal published this paper?'},
            {'id': 'q5', 'question': 'How many references are listed?'},
            {'id': 'q6', 'question': 'What is the title of the paper?'}]}
        res = rpp_compose.finalize(self.hard, case=case)
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['open_questions'], [])
        self.assertEqual(res['result_verification']['summary'], {'total': 7, 'passed': 7, 'failed': 0})
        self.assertEqual([a['status'] for a in res['answers']], ['answered'] * 6)
        self.assertTrue(all(a['evidence_class'] == 'direct' and a['evidence'] for a in res['answers']))
        self.assertEqual([a['method'] for a in res['answers']],
                         ['rule:page_count', 'rule:doi', 'rule:year', 'rule:venue',
                          'rule:reference_count', 'rule:title'])
        self.assertNotIn('contract_gaps', res)
        self.assertEqual(res['handoff'], [])

    def test_finalize_open_questions_gaps_and_computed_fields(self):
        case = {'case_id': 'qa-open', 'questions': [
                    {'id': 'q1', 'question': 'How many pages are there?'},
                    {'id': 'q2', 'question': 'Explain the underlying physical mechanism.'}],
                'output_contract': {'fields': ['answers', 'title']}}
        res = rpp_compose.finalize(self.two, case=case)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['open_questions'], ['q2'])
        self.assertEqual([a['status'] for a in res['answers']], ['answered', 'open'])
        self.assertIsNone(res['answers'][1]['answer'])
        self.assertIsNone(res['answers'][1]['evidence_class'])
        self.assertEqual(res['answers'][1]['evidence'], [])
        self.assertNotIn('contract_gaps', res)
        self.assertEqual(res['contract_resolution']['answers'], 'answers')
        self.assertIn('open questions: q2', res['state_reason'])
        self.assertEqual([h['kind'] for h in res['handoff']], ['open_question'])
        self.assertEqual(res['handoff'][0]['action'], rpp_compose.HANDOFF_ACTIONS['open_question'])
        self.assertFalse(res['result_verification']['ok'])
        failed = [c['name'] for c in res['result_verification']['checks'] if not c['passed']]
        self.assertEqual(failed, ['answers'])
        self.assertIn(':open', res['result_verification']['checks'][-1]['detail'])
        res2 = rpp_compose.finalize(self.two, case={'case_id': 'qa-none', 'output_contract': ['answers', 'word_count', 'char_count']})
        self.assertEqual(res2['status'], 'partial')
        self.assertEqual(res2['answers'], [])
        self.assertEqual(res2['contract_gaps'], ['answers'])
        self.assertIsNone(res2['contract_resolution']['answers'])
        self.assertEqual(res2['word_count'], len(self.two['full_text'].split()))
        self.assertEqual(res2['char_count'], len(self.two['full_text']))
        self.assertEqual(res2['contract_resolution']['word_count'], 'len(full_text.split())')
        self.assertEqual(res2['contract_resolution']['char_count'], 'len(full_text)')

    def test_answers_alias_contract_key_refresh(self):
        case = {'case_id': 'qa-alias', 'output_contract': ['question_answers']}
        res = rpp_compose.finalize(self.two, case=case)
        self.assertEqual(res['contract_gaps'], ['question_answers'])
        self.assertEqual(res['status'], 'partial')
        blk = res['blocks'][0]['id']
        upd = rpp_compose.attach(res, {'answers': {'a1': {'answer': 'Fictional scalar answer.',
                                                        'evidence': [{'block_id': blk}]}}}, case=case)
        self.assertNotIn('contract_gaps', upd)
        self.assertEqual(upd['question_answers'], upd['answers'])
        self.assertEqual(upd['status'], 'success')
        self.assertEqual(upd['answers'][0]['id'], 'a1')
        self.assertEqual(upd['answers'][0]['evidence_class'], 'direct')
        self.assertEqual(upd['answers'][0]['method'], 'attached')
        self.assertEqual(upd['result_verification']['summary'], {'total': 7, 'passed': 7, 'failed': 0})
        self.assertEqual(upd['contract_resolution']['question_answers'], 'attached')


class QaVerifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = rpp_io.load_config(CONFIG)
        cls.tmp = tempfile.mkdtemp(prefix='rpp-qav-')
        pdf = os.path.join(cls.tmp, 'two_col.pdf')
        with open(pdf, 'wb') as f:
            f.write(rpp_synth.build_two_col(compress=False))
        cls.parsed = rpp_struct.build_document(
            rpp_backends.extract_document(pdf, backend='native', ocr='off'), cls.cfg)
        cls.case = {'case_id': 'qav-1', 'questions': [
            {'id': 'q1', 'question': 'How many pages does the document have?'},
            {'id': 'q2', 'question': 'Who is the corresponding author?'}],
            'required_answers': ['q2']}
        cls.res = rpp_compose.finalize(cls.parsed, case=cls.case)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _ans_detail(self, res, case=None, keys=None):
        rv = rpp_verify.verify_result(res, contract_keys=keys, case=case or self.case)
        chk = [c for c in rv['checks'] if c['name'] == 'answers']
        self.assertEqual(len(chk), 1)
        return chk[0]

    def _ok_result(self):
        ok = _clone(self.res)
        ok['answers'][1].update({'status': 'undetermined', 'answer': None, 'value': None,
                                 'evidence_class': 'undetermined', 'evidence': [],
                                 'reason': 'the fixture names no corresponding author'})
        ok['open_questions'] = []
        ok['status'] = 'success'
        return ok

    def test_answers_check_only_when_applicable(self):
        plain = rpp_compose.finalize(self.parsed, case={'case_id': 'plain'})
        self.assertEqual(len(plain['result_verification']['checks']), 6)
        self.assertTrue(plain['result_verification']['ok'])
        self.assertEqual(len(self.res['result_verification']['checks']), 7)
        self.assertEqual(self.res['open_questions'], ['q2'])
        chk = self._ans_detail(self.res)
        self.assertFalse(chk['passed'])
        self.assertIn('answers[1]:open', chk['detail'])
        self.assertTrue(self._ans_detail(self._ok_result())['passed'])

    def test_answers_tampering_detected(self):
        ok = self._ok_result()
        cases = []
        bad = _clone(ok)
        bad['answers'][0]['evidence'] = [{'page': 1, 'block_id': bad['answers'][0]['evidence'][0]['block_id'],
                                         'quote': 'invented words not in the text'}]
        cases.append((bad, 'quote_not_found'))
        bad = _clone(ok)
        bad['answers'][0]['evidence'] = [{'page': 1, 'block_id': 'p9-b999', 'quote': 'x'}]
        cases.append((bad, ':block_missing'))
        bad = _clone(ok)
        bad['answers'][0]['evidence'][0]['page'] = 99
        cases.append((bad, ':page'))
        bad = _clone(ok)
        e0 = bad['answers'][0]['evidence'][0]
        e0['page'] = 2 if e0['page'] == 1 else 1
        cases.append((bad, ':page_mismatch'))
        bad = _clone(ok)
        bad['answers'][0]['evidence'] = []
        cases.append((bad, ':evidence_missing'))
        bad = _clone(ok)
        bad['answers'][0]['evidence'] = [{'page': 1}]
        cases.append((bad, ':no_quote_or_locator'))
        bad = _clone(ok)
        bad['answers'][0]['evidence'] = [{'locator': 'metadata.year'}]
        cases.append((bad, ':no_quote_or_locator'))
        bad = _clone(ok)
        bad['answers'][1]['reason'] = None
        cases.append((bad, 'undetermined_reason_missing'))
        bad = _clone(ok)
        bad['answers'][1]['answer'] = 'Somebody Fictional'
        cases.append((bad, 'undetermined_with_answer'))
        bad = _clone(ok)
        bad['answers'][0]['evidence_class'] = None
        bad['answers'][0]['reason'] = None
        cases.append((bad, 'evidence_class_missing'))
        bad = _clone(ok)
        bad['answers'][0]['evidence_class'] = 'rumoured'
        cases.append((bad, ':evidence_class'))
        bad = _clone(ok)
        bad['answers'].append(_clone(bad['answers'][0]))
        cases.append((bad, ':duplicate_id:q1'))
        bad = _clone(ok)
        bad['answers'] = [bad['answers'][0]]
        cases.append((bad, 'missing_answers:q2'))
        bad = _clone(self.res)
        bad['status'] = 'success'
        cases.append((bad, 'status_success_with_open_questions'))
        cases.append((bad, 'open_questions_with_success'))
        for res, tag in cases:
            chk = self._ans_detail(res)
            self.assertFalse(chk['passed'], tag)
            self.assertIn(tag, chk['detail'])
        good = self._ok_result()
        good['answers'][0]['evidence'] = [{'page': 1, 'locator': 'pages 1..2'}]
        self.assertTrue(self._ans_detail(good)['passed'])
        good = self._ok_result()
        b0 = good['answers'][0]['evidence'][0]
        good['answers'][0]['evidence'] = [b0['quote']]
        self.assertTrue(self._ans_detail(good)['passed'])

    def test_contract_answers_empty_and_shape(self):
        res = _clone(self._ok_result())
        res['answers'] = []
        res['questions'] = []
        res['open_questions'] = []
        chk = self._ans_detail(res, case={'case_id': 'qav-1'}, keys=['answers'])
        self.assertFalse(chk['passed'])
        self.assertIn('contract_field_empty:answers', chk['detail'])
        bad = _clone(self._ok_result())
        bad['answers'] = ['not an object']
        chk = self._ans_detail(bad)
        self.assertFalse(chk['passed'])
        self.assertIn('list of objects', chk['detail'])
        bad = _clone(self._ok_result())
        bad['answers'][0]['id'] = ''
        self.assertIn(':id', self._ans_detail(bad)['detail'])


class QaCliFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-qacli-')
        cls.pdf = os.path.join(cls.tmp, 'two_col.pdf')
        with open(cls.pdf, 'wb') as f:
            f.write(rpp_synth.build_two_col(compress=False))
        cls.case = {'case_id': 'qacli-1',
                    'questions': [
                        {'id': 'q1', 'question': 'How many pages does the document have?'},
                        {'id': 'q2', 'question': 'What do we sweep in the fictional measurement protocol?'},
                        {'id': 'q3', 'question': 'Who is the corresponding author?'}],
                    'required_answers': ['q1', 'q2', 'q3'],
                    'output_contract': ['case_id', 'status', 'parsed_document', 'answers']}
        cls.case_path = os.path.join(cls.tmp, 'case.json')
        rpp_io.write_json(cls.case_path, cls.case)
        cls.run_dir = os.path.join(cls.tmp, 'run')
        rc, out, err = _run_cli('run', '--pdf', cls.pdf, '--case', cls.case_path,
                                '--out-dir', cls.run_dir, '--backend', 'native',
                                '--ocr', 'off', '--config', CONFIG)
        assert rc == 0, err or out
        cls.summary = _json_from_cli(out)
        cls.result_path = os.path.join(cls.run_dir, 'result.json')
        cls.quote2 = 'We sweep a control parameter and record the response of the fictional electrode.'

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _copy(self):
        p = os.path.join(self.tmp, 'work-%s.json' % self._testMethodName)
        shutil.copyfile(self.result_path, p)
        return p

    def test_run_summary_auto_answers_and_open_questions(self):
        s = self.summary
        self.assertEqual(s['status'], 'partial')
        self.assertEqual(s['parsed_status'], 'success')
        self.assertEqual(s['questions'], 3)
        self.assertEqual(s['answers_answered'], 1)
        self.assertEqual(s['open_questions'], ['q2', 'q3'])
        self.assertEqual(s['contract_gaps'], [])
        self.assertEqual(s['verification']['failed'], 0)
        self.assertEqual(s['result_verification']['total'], 7)
        self.assertEqual(s['result_verification']['failed'], 1)
        res = rpp_io.read_json(self.result_path)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual([a['id'] for a in res['answers']], ['q1', 'q2', 'q3'])
        self.assertEqual(res['answers'][0]['method'], 'rule:page_count')
        self.assertEqual(res['answers'][0]['status'], 'answered')
        self.assertEqual(res['answers'][1]['status'], 'open')
        self.assertEqual(res['answers'][2]['status'], 'open')
        self.assertIn('open questions: q2, q3', res['state_reason'])
        kinds = [h.get('kind') for h in res['handoff']]
        self.assertEqual(kinds.count('open_question'), 2)
        self.assertTrue(any('q2' in str(h.get('detail')) for h in res['handoff']))
        rv = rpp_verify.verify_result(res, contract_keys=self.case['output_contract'], case=self.case)
        self.assertFalse(rv['ok'])
        failed = [c for c in rv['checks'] if not c['passed']]
        self.assertEqual([c['name'] for c in failed], ['answers'])
        self.assertIn('answers[1]:open', failed[0]['detail'])
        self.assertIn('answers[2]:open', failed[0]['detail'])

    def test_locate_query_exact_and_errors(self):
        rc, out, err = _run_cli('locate', self.result_path, '--query',
                                'sweep control parameter fictional response', '--top', '3')
        self.assertEqual(rc, 0, err or out)
        loc = _json_from_cli(out)
        self.assertEqual(loc['mode'], 'query')
        self.assertGreaterEqual(loc['count'], 1)
        top = loc['matches'][0]
        self.assertEqual(top['block_id'], 'p1-b014')
        self.assertEqual(top['page'], 1)
        self.assertIn('control parameter', top['quote'])
        self.assertIn('control', top['matched_terms'])
        self.assertIn('sweep', loc['terms'])
        self.assertIn('sweep', top['matched_terms'])
        rc, out, err = _run_cli('locate', self.result_path, '--exact', self.quote2)
        self.assertEqual(rc, 0, err or out)
        ex = _json_from_cli(out)
        self.assertEqual(ex['mode'], 'exact')
        self.assertEqual(ex['count'], 1)
        self.assertEqual(ex['matches'][0]['block_id'], 'p1-b014')
        self.assertEqual(ex['matches'][0]['page'], 1)
        self.assertEqual(ex['matches'][0]['quote'], self.quote2)
        rc, out, err = _run_cli('locate', self.result_path, '--exact', 'a sentence absent from the fixture')
        self.assertEqual(rc, 0)
        self.assertEqual(_json_from_cli(out)['count'], 0)
        rc, out, err = _run_cli('locate', self.result_path, '--exact', 'control parameter', '--block', 'p2-b015')
        self.assertEqual(rc, 0)
        self.assertEqual(_json_from_cli(out)['count'], 0)
        rc, out, err = _run_cli('locate', self.result_path, '--exact', 'control parameter', '--block', 'p1-b014')
        self.assertEqual(rc, 0)
        ex = _json_from_cli(out)
        self.assertEqual(ex['count'], 1)
        self.assertEqual(ex['matches'][0]['block_id'], 'p1-b014')
        rc, out, err = _run_cli('locate', self.result_path)
        self.assertEqual(rc, 2)
        self.assertIn('--query', _json_from_cli(out)['error'])

    def test_answer_quote_then_undetermined_reaches_success(self):
        wp = self._copy()
        rc, out, err = _run_cli('answer', wp, '--id', 'q2', '--text',
                                'The protocol sweeps a control parameter and records the fictional response.',
                                '--quote', self.quote2, '--class', 'direct')
        self.assertEqual(rc, 0, err or out)
        o1 = _json_from_cli(out)
        self.assertEqual(o1['answered_id'], 'q2')
        self.assertEqual(o1['status'], 'partial')
        self.assertEqual(o1['open_questions'], ['q3'])
        self.assertEqual(o1['contract_gaps'], [])
        self.assertEqual(len(o1['result_failed_checks']), 1)
        self.assertIn('answers[2]:open', o1['result_failed_checks'][0]['detail'])
        res = rpp_io.read_json(wp)
        a2 = [a for a in res['answers'] if a['id'] == 'q2'][0]
        self.assertEqual(a2['status'], 'answered')
        self.assertEqual(a2['evidence_class'], 'direct')
        self.assertEqual(a2['evidence'][0]['block_id'], 'p1-b014')
        self.assertEqual(a2['evidence'][0]['page'], 1)
        self.assertEqual(a2['evidence'][0]['quote'], self.quote2)
        rc, out, err = _run_cli('answer', wp, '--id', 'q3', '--undetermined',
                                '--reason', 'The fictional fixture names no corresponding author.')
        self.assertEqual(rc, 0, err or out)
        o2 = _json_from_cli(out)
        self.assertEqual(o2['status'], 'success')
        self.assertEqual(o2['open_questions'], [])
        self.assertEqual(o2['contract_gaps'], [])
        self.assertEqual(o2['result_failed_checks'], [])
        self.assertEqual(o2['result_verification']['total'], 7)
        self.assertEqual(o2['result_verification']['failed'], 0)
        res = rpp_io.read_json(wp)
        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['handoff'], [])
        self.assertIn('no uncertainty', res['state_reason'])
        self.assertTrue(rpp_verify.verify_result(res, contract_keys=self.case['output_contract'],
                                                case=self.case)['ok'])

    def test_answer_refuses_ungrounded_input_and_keeps_file(self):
        wp = self._copy()
        with open(wp, 'rb') as f:
            before = f.read()
        bad = [
            (['--id', 'q9', '--text', 'x', '--quote', self.quote2], 'unknown question id'),
            (['--id', 'q2', '--text', 'x', '--quote', 'a sentence absent from the fixture'], 'quote not found'),
            (['--id', 'q2', '--text', 'x'], 'grounded evidence'),
            (['--id', 'q2', '--quote', self.quote2], '--text'),
            (['--id', 'q3', '--undetermined'], '--reason'),
            (['--id', 'q2', '--text', 'x', '--block', 'p9-b999', '--page', '1'], 'block_id not found'),
            (['--id', 'q2', '--text', 'x', '--block', 'p1-b014', '--page', '2'], 'not page 2'),
        ]
        for extra, needle in bad:
            rc, out, err = _run_cli('answer', wp, *extra)
            self.assertEqual(rc, 2, extra)
            self.assertIn(needle, _json_from_cli(out)['error'], extra)
            with open(wp, 'rb') as f:
                self.assertEqual(f.read(), before, extra)
        parsed_path = os.path.join(self.run_dir, 'parsed.json')
        rc, out, err = _run_cli('answer', parsed_path, '--id', 'q2', '--text', 'x', '--quote', self.quote2)
        self.assertEqual(rc, 2)
        self.assertIn('result.json', _json_from_cli(out)['error'])

    def test_answer_by_block_allow_new_alias_and_overview(self):
        case2 = _clone(self.case)
        case2['output_contract'] = ['case_id', 'status', 'parsed_document', 'answers', 'question_answers']
        case2_path = os.path.join(self.tmp, 'case-alias.json')
        rpp_io.write_json(case2_path, case2)
        d2 = os.path.join(self.tmp, 'run-alias')
        rc, out, err = _run_cli('run', '--pdf', self.pdf, '--case', case2_path, '--out-dir', d2,
                                '--backend', 'native', '--ocr', 'off', '--config', CONFIG)
        self.assertEqual(rc, 0, err or out)
        s2 = _json_from_cli(out)
        self.assertNotIn('question_answers', s2['contract_gaps'])
        wp = os.path.join(d2, 'result.json')
        s2r = rpp_io.read_json(wp)
        self.assertEqual(s2r['question_answers'], s2r['answers'])
        rc, out, err = _run_cli('answer', wp, '--id', 'q2', '--text',
                                'The protocol sweeps a control parameter and records the fictional response.',
                                '--block', 'p1-b014', '--page', '1', '--class', 'inferred', '--case', case2_path)
        self.assertEqual(rc, 0, err or out)
        o1 = _json_from_cli(out)
        self.assertEqual(o1['open_questions'], ['q3'])
        self.assertEqual(o1['contract_gaps'], [])
        res = rpp_io.read_json(wp)
        a2 = [a for a in res['answers'] if a['id'] == 'q2'][0]
        self.assertEqual(a2['evidence_class'], 'inferred')
        self.assertEqual(a2['evidence'][0]['block_id'], 'p1-b014')
        self.assertTrue(a2['evidence'][0]['quote'].startswith('We sweep a control parameter'))
        self.assertEqual(res['question_answers'], res['answers'])
        rc, out, err = _run_cli('answer', wp, '--id', 'q3', '--undetermined',
                                '--reason', 'The fictional fixture names no corresponding author.',
                                '--case', case2_path)
        self.assertEqual(rc, 0, err or out)
        self.assertEqual(_json_from_cli(out)['status'], 'success')
        rc, out, err = _run_cli('answer', wp, '--id', 'extra', '--text',
                                'The electrodes store charge in stacked sheets.',
                                '--quote', 'Layered oxide electrodes store charge in stacked sheets.',
                                '--class', 'direct', '--allow-new', '--case', case2_path)
        self.assertEqual(rc, 0, err or out)
        o3 = _json_from_cli(out)
        self.assertEqual(o3['status'], 'success')
        self.assertEqual(o3['result_failed_checks'], [])
        rc, out, err = _run_cli('answer', wp, '--id', 'another', '--text', 'x',
                                '--quote', 'Layered oxide electrodes store charge in stacked sheets.',
                                '--case', case2_path)
        self.assertEqual(rc, 2)
        self.assertIn('--allow-new', _json_from_cli(out)['error'])
        rc, out, err = _run_cli('overview', wp)
        self.assertEqual(rc, 0, err or out)
        ov = _json_from_cli(out)
        self.assertEqual(ov['counts']['questions'], 3)
        self.assertEqual(ov['counts']['answers'], 4)
        self.assertEqual(ov['counts']['open_questions'], 0)
        self.assertEqual([a['id'] for a in ov['answers']], ['q1', 'q2', 'q3', 'extra'])
        self.assertEqual(ov['answers'][1]['evidence_class'], 'inferred')
        self.assertEqual(ov['answers'][1]['evidence'][0]['block_id'], 'p1-b014')
        self.assertEqual(ov['answers'][2]['status'], 'undetermined')
        self.assertEqual(ov['title'], 'Layered Oxide Electrodes: A Synthetic Two-Column Study')
        self.assertEqual(ov['status'], 'success')


def _build_lines_pdf(lines, font_objs=None):
    st = rpp_synth.Stream()
    for x, y, text, size, font in lines:
        st.text(x, y, text, size, font=font)
    c = rpp_synth._stream_obj('', st.data(), compress=False)
    f1 = rpp_synth._shared_font_objs()[0]
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>', b'', c, f1]
    fmap = '/F1 5 0 R'
    for name in sorted(font_objs or {}):
        objs.append(font_objs[name])
        fmap += ' /%s %d 0 R' % (name, len(objs))
    res = '/Resources << /Font << ' + fmap + ' >> >>'
    page = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    objs[2] = page
    return rpp_synth.build_pdf(objs)


class LayoutAndRegexUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-lay-')
        cls.cfg = rpp_io.load_config(CONFIG)
        left = ['Left column line one synthetic text.',
                'Left column line two synthetic text.',
                'Left column line three synthetic text.',
                'Left column line four synthetic text.',
                'Left column line five synthetic text.']
        right = ['Right column line one synthetic text.',
                 'Right column line two synthetic text.',
                 'Right column line three synthetic text.',
                 'Right column line four synthetic text.',
                 'Right column line five synthetic text.']
        center_lines = [(210.0, 80.0, 'Centered Synthetic Title', 16.0, 'F1')]
        for i in range(5):
            center_lines.append((54.0, 130.0 + 14.0 * i, left[i], 10.0, 'F1'))
            center_lines.append((330.0, 130.0 + 14.0 * i, right[i], 10.0, 'F1'))
        cap_lines = [
            (72.0, 60.0, 'Synthetic Caption Merge Fixture', 16.0, 'F1'),
            (72.0, 100.0, 'Abstract', 12.0, 'F1'),
            (72.0, 116.0, 'This fictional abstract introduces the caption merge fixture.', 10.0, 'F1'),
            (72.0, 150.0, '1. Introduction', 12.0, 'F1'),
            (72.0, 166.0, 'We study a fictional sample in this synthetic note.', 10.0, 'F1'),
            (72.0, 220.0, 'Figure 2. Synthetic response curve of the', 10.0, 'F1'),
            (72.0, 234.0, 'fictional model with no measured data.', 10.0, 'F1'),
            (72.0, 262.0, 'The next paragraph starts here and continues.', 10.0, 'F1')]
        cls.centered_pdf = os.path.join(cls.tmp, 'centered.pdf')
        with open(cls.centered_pdf, 'wb') as f:
            f.write(_build_lines_pdf(center_lines))
        cls.caption_pdf = os.path.join(cls.tmp, 'caption.pdf')
        with open(cls.caption_pdf, 'wb') as f:
            f.write(_build_lines_pdf(cap_lines))
        cls.centered = _parse_native(cls.centered_pdf, cfg=cls.cfg)
        cls.caption = _parse_native(cls.caption_pdf, cfg=cls.cfg)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_centered_title_keeps_column_order(self):
        p = self.centered
        self.assertEqual(p['status'], 'success')
        self.assertEqual(p['uncertainties'], [])
        rob = p['reading_order_basis']
        self.assertEqual(rob[0]['method'], 'column_gutter_xy')
        self.assertEqual(rob[0]['columns'], 2)
        self.assertEqual(rob[0]['page'], 1)
        self.assertEqual(len(rob[0]['gutters']), 1)
        g = rob[0]['gutters'][0]
        self.assertLessEqual(g[0], 250.0)
        self.assertEqual(g[1], 330.0)
        self.assertEqual(p['metadata']['title'], 'Centered Synthetic Title')
        self.assertEqual(p['blocks'][0]['role'], 'title')
        self.assertEqual(p['blocks'][0]['text'], 'Centered Synthetic Title')
        self.assertEqual(len([b for b in p['blocks'] if 'Left column line' in b['text']]), 1)
        self.assertEqual(len([b for b in p['blocks'] if 'Right column line' in b['text']]), 1)
        text = p['full_text']
        self.assertEqual(text.count('Left column line'), 5)
        self.assertEqual(text.count('Right column line'), 5)
        lpos = [text.index('Left column line ' + w) for w in ('one', 'two', 'three', 'four', 'five')]
        rpos = [text.index('Right column line ' + w) for w in ('one', 'two', 'three', 'four', 'five')]
        self.assertEqual(lpos, sorted(lpos))
        self.assertEqual(rpos, sorted(rpos))
        self.assertLess(text.index('Centered Synthetic Title'), lpos[0])
        self.assertLess(lpos[-1], rpos[0])

    def test_caption_continuation_merge_and_link(self):
        p = self.caption
        self.assertEqual(p['status'], 'success')
        self.assertEqual(p['uncertainties'], [])
        cap_blocks = [b for b in p['blocks'] if b['role'] == 'caption']
        self.assertEqual(len(cap_blocks), 1)
        full = 'Figure 2. Synthetic response curve of the fictional model with no measured data.'
        self.assertEqual(cap_blocks[0]['text'], full)
        nxt = [b for b in p['blocks'] if b['text'].startswith('The next paragraph')][0]
        self.assertEqual(nxt['role'], 'body')
        self.assertNotEqual(nxt['id'], cap_blocks[0]['id'])
        self.assertEqual(len(p['captions']), 1)
        c = p['captions'][0]
        self.assertEqual((c['kind'], c['label'], c['page']), ('figure', 'Figure 2', 1))
        self.assertEqual(c['text'], full)
        self.assertEqual(c['target']['id'], 'fig-01')
        self.assertEqual(len(p['figures']), 1)
        fg = p['figures'][0]
        self.assertEqual((fg['label'], fg['source']), ('Figure 2', 'caption_only'))
        self.assertEqual(fg['caption'], full)
        self.assertIn(full, p['full_text'])

    def test_caption_equation_and_front_matter_units(self):
        ci = rpp_struct.caption_info
        c = ci('Figure 2. Synthetic response curve.')
        self.assertEqual((c['kind'], c['label'], c['number']), ('figure', 'Figure 2', '2'))
        self.assertEqual(c['rest'], 'Synthetic response curve.')
        c = ci('Extended Data Fig. 3 | Synthetic map')
        self.assertEqual((c['kind'], c['label'], c['number']), ('figure', 'Figure 3', '3'))
        c = ci('Extended Data Table 2: Synthetic values')
        self.assertEqual((c['kind'], c['label'], c['number']), ('table', 'Table 2', '2'))
        self.assertEqual(c['rest'], 'Synthetic values')
        c = ci('Supplementary Table S2. Synthetic values')
        self.assertEqual((c['kind'], c['label'], c['number']), ('table', 'Table S2', 'S2'))
        c = ci('表 1 合成参数汇总')
        self.assertEqual((c['kind'], c['label'], c['number']), ('table', 'Table 1', '1'))
        self.assertEqual(c['rest'], '合成参数汇总')
        c = ci('Fig. 4. Something synthetic.')
        self.assertEqual((c['kind'], c['label']), ('figure', 'Figure 4'))
        self.assertIsNone(ci('Table 1 shows the synthetic values.'))
        self.assertIsNone(ci('Figure 3 lists the fictional samples.'))
        self.assertIsNone(ci('This sentence is not a caption.'))
        eq = rpp_struct.equation_info
        e = eq('y = 2x + 1 (3)')
        self.assertEqual((e['number'], e['text']), ('3', 'y = 2x + 1'))
        e = eq('α = β + γ')
        self.assertEqual(e['number'], None)
        self.assertEqual(e['text'], 'α = β + γ')
        self.assertEqual(e['symbols'], ['α', 'β', 'γ'])
        self.assertIsNone(eq('the value equals two (4)'))
        am = rpp_struct.ABSTRACT_RE.match
        self.assertEqual(am('Abstract: We study a fictional model.').group(1), 'We study a fictional model.')
        self.assertEqual(am('摘要：本文研究虚构模型。').group(1), '本文研究虚构模型。')
        self.assertIsNone(am('Abstracts are not headings.'))
        km = rpp_struct.KEYWORDS_RE.match
        self.assertEqual(km('Keywords: alpha; beta; gamma').group(1), 'alpha; beta; gamma')
        self.assertEqual(km('Key words — alpha; beta').group(1), 'alpha; beta')
        self.assertEqual(km('关键词: 甲; 乙').group(1), '甲; 乙')
        self.assertEqual(km('Index Terms: alpha').group(1), 'alpha')
        self.assertIsNone(km('Keywords are listed below'))


class NativeGlyphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-glyph-')
        cls.cfg = rpp_io.load_config(CONFIG)
        f9 = (b'<< /Type /Font /Subtype /Type1 /BaseFont /FictionalGlyph /Encoding << '
              b'/Type /Encoding /BaseEncoding /WinAnsiEncoding '
              b'/Differences [65 /alpha /uni00E9 /eacute.sc /zqxunknown /eacute] >> >>')
        f10 = b'<< /Type /Font /Subtype /Type1 /BaseFont /FictSymbol /Encoding /WinAnsiEncoding >>'
        lines = [
            (72.0, 60.0, 'Synthetic Glyph Decoding Fixture', 16.0, 'F1'),
            (72.0, 100.0, 'This fictional page exercises encoded glyph names.', 11.0, 'F1'),
            (72.0, 200.0, 'ABCDE', 11.0, 'F9'),
            (72.0, 230.0, 'abg', 11.0, 'F10')]
        cls.pdf = os.path.join(cls.tmp, 'glyph.pdf')
        with open(cls.pdf, 'wb') as f:
            f.write(_build_lines_pdf(lines, {'F9': f9, 'F10': f10}))
        cls.doc = rpp_backends.extract_document(cls.pdf, backend='native', ocr='off')
        cls.parsed = rpp_struct.build_document(cls.doc, cls.cfg)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_glyph_unicode_and_symbol_map_units(self):
        u = rpp_native.glyph_unicode
        self.assertEqual(u('alpha'), chr(0x3b1))
        self.assertEqual(u('eacute.sc'), chr(0xe9))
        self.assertEqual(u('uni2264'), chr(0x2264))
        self.assertEqual(u('u1F600'), chr(0x1F600))
        self.assertEqual(u('x'), 'x')
        self.assertIsNone(u('zqxunknown'))
        self.assertIsNone(u('uniD800'))
        self.assertIsNone(u(''))
        self.assertIsNone(u(None))
        sm = rpp_native.SYMBOL_MAP
        self.assertEqual(sm[0x61], chr(0x3b1))
        self.assertEqual(sm[0x62], chr(0x3b2))
        self.assertEqual(sm[0x67], chr(0x3b3))
        self.assertEqual(sm[0x41], chr(0x391))
        self.assertEqual(sm[0x30], chr(0x2208))
        self.assertEqual(sm[0x2d], chr(0x2212))

    def test_native_differences_symbol_fallback_and_garbled_flag(self):
        doc = self.doc
        lines = doc['pages'][0]['lines']
        self.assertEqual(doc['stats']['garbled_chars'], 5)
        self.assertEqual([ln['text'] for ln in lines], [
            'Synthetic Glyph Decoding Fixture',
            'This fictional page exercises encoded glyph names.',
            'αéé' + chr(0xfffd) + 'é',
            'αβγ'])
        self.assertEqual(lines[2]['flags'], ['garbled'])
        self.assertEqual(lines[3]['flags'], [])
        self.assertEqual(lines[2]['font'], 'FictionalGlyph')
        self.assertEqual(lines[3]['font'], 'FictSymbol')
        p = self.parsed
        self.assertEqual(p['status'], 'partial')
        self.assertEqual([u['kind'] for u in p['uncertainties']], ['garbled_font'])
        self.assertEqual(p['diagnostics']['garbled_chars'], 5)
        self.assertEqual(p['metadata']['title'], 'Synthetic Glyph Decoding Fixture')
        self.assertIn('αéé' + chr(0xfffd) + 'é', p['full_text'])
        self.assertIn('αβγ', p['full_text'])
        self.assertEqual(p['full_text'].count(chr(0xfffd)), 1)


class MarkdownAndContractPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='rpp-md-')
        cls.cfg = rpp_io.load_config(CONFIG)
        cls.two_pdf = os.path.join(cls.tmp, 'two_col.pdf')
        with open(cls.two_pdf, 'wb') as f:
            f.write(rpp_synth.build_two_col(compress=True))
        cls.truth = rpp_synth.truth_two_col()
        cls.two = rpp_struct.build_document(
            rpp_backends.extract_document(cls.two_pdf, backend='native', ocr='off'), cls.cfg)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_markdown_structure_and_anchored_blocks(self):
        md = rpp_struct.render_markdown(self.two)
        self.assertTrue(md.startswith('# ' + self.truth['title']))
        self.assertIn('Authors: A. Rivera, B. Chen, C. Okafor', md)
        self.assertIn('Affiliations: Department of Fictional Materials', md)
        self.assertIn('## Abstract', md)
        self.assertIn('Keywords:', md)
        self.assertIn('## Page 1', md)
        self.assertIn('## Page 2', md)
        self.assertIn('## 1 Introduction', md)
        self.assertIn('### 2.1 Sample preparation', md)
        self.assertIn('[p1-b001 | title]', md)
        self.assertIn('[p1-b002 | authors]', md)
        self.assertIn('[p1-b005 | abstract]', md)
        self.assertIn('[p1-b008 | body]', md)
        self.assertIn('| Sample | Thickness (nm) | Coupling |', md)
        self.assertIn('equation (1)', md)
        self.assertNotIn('## Document outline', md)
        self.assertNotIn('<!-- page', md)
        self.assertNotIn(self.truth['header_text'], md)
        self.assertNotIn(chr(0xfeff), md)
        self.assertNotIn(chr(0xfffd), md)

    def test_markdown_failed_document_is_honest(self):
        bad = {'schema': rpp_io.SCHEMA_PARSE, 'status': 'failed', 'metadata': {}, 'blocks': [],
               'diagnostics': {}, 'full_text': '', 'uncertainties': [],
               'sections': [], 'tables': [], 'figures': [], 'equations': [], 'captions': [],
               'references': [], 'headers_footers': [], 'footnotes': [],
               'warnings': [{'kind': 'extract_failed', 'detail': 'synthetic failure'}]}
        parsed = _clone(bad)
        parsed['uncertainties'] = [{'kind': 'extract_failed', 'page': None, 'detail': 'synthetic failure'}]
        md = rpp_struct.render_markdown(parsed)
        self.assertIn('# Untitled document', md)
        self.assertIn('## Uncertainties', md)
        self.assertIn('[extract_failed] synthetic failure', md)
        res = rpp_compose.finalize(parsed, case={'case_id': 'failed-md'})
        self.assertEqual(res['status'], 'failed')
        self.assertIn('# Untitled document', res['reading_markdown'])

    def test_reading_markdown_contract_aliases_and_heuristics(self):
        case = {'case_id': 'md-contract-1', 'output_contract': {
            'fields': ['reading_markdown', 'paper_markdown', 'parsed_document', 'input_id', 'page_furniture']}}
        res = rpp_compose.finalize(self.two, case=case)
        self.assertEqual(res['status'], 'success')
        self.assertNotIn('contract_gaps', res)
        self.assertEqual(res['reading_markdown'], rpp_struct.render_markdown(self.two))
        self.assertEqual(res['paper_markdown'], res['reading_markdown'])
        self.assertEqual(res['parsed_document']['file'], self.two['file'])
        self.assertEqual(res['input_id'], 'md-contract-1')
        self.assertEqual(res['page_furniture'], res['headers_footers'])
        cr = res['contract_resolution']
        self.assertEqual(cr['reading_markdown'], 'reading_markdown')
        self.assertEqual(cr['paper_markdown'], 'reading_markdown')
        self.assertEqual(cr['parsed_document'], 'parsed_document')
        self.assertEqual(cr['input_id'], 'case_id')
        self.assertEqual(cr['page_furniture'], 'headers_footers')
        self.assertTrue(res['result_verification']['ok'])

    def test_case_specific_result_fields_stay_gaps_for_attach(self):
        case = {'case_id': 'md-contract-2', 'output_contract': {'fields': ['main_result', 'parse_result']}}
        res = rpp_compose.finalize(self.two, case=case)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['contract_gaps'], ['main_result', 'parse_result'])
        self.assertIsNone(res['main_result'])
        self.assertIsNone(res['parse_result'])
        self.assertTrue(res['result_verification']['ok'])

    def test_evidence_covers_front_matter_footnote_and_furniture(self):
        res = rpp_compose.finalize(self.two, case={'case_id': 'ev-1'})
        kinds = {e['kind'] for e in res['evidence']}
        for kind in ('title', 'authors', 'affiliation', 'abstract', 'keywords',
                     'section', 'table', 'equation', 'figure', 'caption',
                     'footnote', 'header_footer', 'references'):
            self.assertIn(kind, kinds)
        self.assertTrue(res['result_verification']['ok'])

    def test_author_year_references_verify_and_answer(self):
        ay = _clone(self.two)
        for r in ay['references']:
            r['label'] = None
        rep = rpp_verify.verify_parsed(ay)
        chk = [c for c in rep['checks'] if c['name'] == 'references'][0]
        self.assertTrue(chk['passed'], chk['detail'])
        self.assertIn('dup_index=False', chk['detail'])
        ans = rpp_compose.auto_answer('List the references in this paper.', ay)
        self.assertIsNotNone(ans)
        self.assertEqual(ans['method'], 'rule:reference_list')
        self.assertNotIn('[None]', ans['answer'])
        self.assertEqual(ans['value'], ['1.', '2.', '3.'])
        bad = _clone(self.two)
        bad['references'][1]['label'] = bad['references'][0]['label']
        chk2 = [c for c in rpp_verify.verify_parsed(bad)['checks'] if c['name'] == 'references'][0]
        self.assertFalse(chk2['passed'])
        self.assertIn('dup_labels', chk2['detail'])

    def test_discover_pdf_case_insensitive_and_nested(self):
        d = os.path.join(self.tmp, 'case upper')
        nested = os.path.join(d, 'docs', 'paper')
        os.makedirs(nested, exist_ok=True)
        target = os.path.join(nested, 'PAPER.PDF')
        shutil.copyfile(self.two_pdf, target)
        found, notes = rpp_compose.discover_pdf({}, case_path=os.path.join(d, 'case.json'))
        self.assertIsNotNone(found)
        self.assertEqual(os.path.normcase(os.path.abspath(found)), os.path.normcase(os.path.abspath(target)))
        self.assertTrue(notes)

    def test_run_defaults_to_output_directory_when_input_present(self):
        import contextlib
        import io as _io
        import pdfparse
        out = os.path.join(self.tmp, 'fake app output')
        inp = os.path.join(self.tmp, 'fake input')
        os.makedirs(inp, exist_ok=True)
        orig_out, orig_in = pdfparse.DEFAULT_OUTPUT_DIR, pdfparse.INPUT_DIR
        try:
            pdfparse.DEFAULT_OUTPUT_DIR = out
            pdfparse.INPUT_DIR = inp
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = pdfparse.main(['run', '--pdf', self.two_pdf])
            self.assertEqual(rc, 0)
            summary = json.loads(buf.getvalue())
            self.assertEqual(summary['status'], 'success')
            for fn in ('result.json', 'parsed.json', 'reading.md'):
                self.assertTrue(os.path.isfile(os.path.join(out, fn)), fn)
        finally:
            pdfparse.DEFAULT_OUTPUT_DIR, pdfparse.INPUT_DIR = orig_out, orig_in


if __name__ == '__main__':
    unittest.main()
