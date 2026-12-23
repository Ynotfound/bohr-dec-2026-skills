'''Tests for the slides-template skill (stdlib only, deterministic).

All data used here are fictional samples generated in temporary directories.
Run: python -B -m unittest discover -s tests -p 'test_slides_template_skill.py' -v
'''
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'slides-template'
SCRIPTS = SKILL / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import st_build as B  # noqa: E402
import st_check as K  # noqa: E402
import st_core as C  # noqa: E402
import st_demo as D  # noqa: E402
import st_fit as F  # noqa: E402
import slides_template as S  # noqa: E402

_TEMP_DIRS = []
_CACHE = {}


def _newtmp(prefix):
    d = Path(tempfile.mkdtemp(prefix=prefix))
    _TEMP_DIRS.append(d)
    return d


def demo_run():
    if 'demo' not in _CACHE:
        base = _newtmp('stdemo-')
        _CACHE['demo'] = (base, D.run_demo(base))
    return _CACHE['demo']


def run_case(case_id, case, files=None):
    base = _newtmp('stcase-')
    for name, data in (files or {}).items():
        p = base / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            p.write_bytes(data)
        elif isinstance(data, (dict, list)):
            C.save_json(p, data)
        else:
            p.write_text(data, encoding='utf8', newline=chr(10))
    payload = dict(case)
    payload.setdefault('case_id', case_id)
    payload.setdefault('output_contract', {'required_fields': ['case_id', 'status', 'deliverables', 'metrics', 'uncertainty']})
    C.save_json(base / 'case.json', payload)
    out = base / 'out'
    return base, out, S.execute(base / 'case.json', out)


def tearDownModule():
    for d in _TEMP_DIRS:
        shutil.rmtree(str(d), ignore_errors=True)
    del _TEMP_DIRS[:]
    _CACHE.clear()


class FitToolsTest(unittest.TestCase):
    def test_char_em_wrap_and_truncate(self):
        self.assertEqual(F.char_em('中'), 1.0)
        self.assertEqual(F.char_em('A'), 0.64)
        self.assertEqual(F.char_em('5'), 0.56)
        self.assertEqual(F.char_em(' '), 0.28)
        self.assertGreater(F.char_em('m'), F.char_em('a'))
        self.assertAlmostEqual(F.text_width_em('AB'), 1.28)
        line = 'Devices kept 92% of initial efficiency after 1000 h at 85 C.'
        counts = [F.wrap_lines(line, w, 18) for w in (10.0, 5.0, 2.5, 1.0)]
        self.assertEqual(counts, sorted(counts))
        self.assertLess(counts[0], counts[-1])
        self.assertGreater(F.text_height_in(3, 18), F.text_height_in(2, 18))
        short = F.truncate_text(line, 20)
        self.assertTrue(short.endswith('…'))
        self.assertIn('92%', short)
        self.assertLess(len(short), len(line))

    def test_fit_text_shortening_and_overflow(self):
        full = 'Moisture-Stable Layered Perovskite Solar Cells with an Extremely Long Title for Testing'
        ladder = [40, 36, 32, 30, 28, 26, 24]
        r = F.fit_text(full, 5.0, 0.9, ladder, 24)
        self.assertTrue(r['fits'])
        self.assertTrue(r['shortened'])
        self.assertIn('…', r['text'])
        self.assertEqual(r['full'], full)
        self.assertIn(r['pt'], ladder)
        self.assertGreaterEqual(r['pt'], 24)
        self.assertLess(len(r['text']), len(full))
        low = F.fit_text('Moisture stable layered perovskite solar cells reach record efficiency and stability across many devices', 2.0, 0.3, [24, 22, 20], 24)
        self.assertFalse(low['fits'])
        self.assertTrue(low.get('overflow'))
        self.assertEqual(low['pt'], 24)

    def test_fit_block_moves_overflow_to_notes(self):
        items = ['A short intro.',
                 'A very long bullet with tons of numbers 123 456 789 and words that definitely cannot fit in a tiny box no matter what size ladder you try to use here']
        r = F.fit_block(items, 2.2, 0.35, [16, 14, 12], 12)
        self.assertEqual(r['pt'], 12)
        self.assertTrue(r['fits'])
        self.assertTrue(r['shortened'])
        self.assertEqual(r['items'], ['A short intro.'])
        self.assertEqual(r['moved_to_notes'], ['A very long bullet with…'])
        self.assertFalse(r['below_floor'])
        easy = F.fit_block(['Short line.'], 6.0, 2.0, [18, 16, 14, 12], 12)
        self.assertFalse(easy['shortened'])
        self.assertEqual(easy['moved_to_notes'], [])
        self.assertEqual(easy['pt'], 18)

    def test_grid_cells_and_picture_contain(self):
        box = {'x': 0.55, 'y': 1.48, 'w': 12.23, 'h': 5.05}
        g = F.grid_cells(2, box)
        self.assertEqual((g['cols'], g['rows']), (2, 1))
        c0, c1 = g['cells']
        self.assertAlmostEqual(c0['x'] + c0['w'] + 0.15, c1['x'], places=3)
        self.assertAlmostEqual(c0['w'], c1['w'], places=3)
        self.assertAlmostEqual(c1['x'] + c1['w'], box['x'] + box['w'], places=3)
        g3 = F.grid_cells(3, box, cols=2)
        self.assertEqual((g3['cols'], g3['rows']), (2, 2))
        self.assertEqual(len(g3['cells']), 3)
        self.assertGreater(g3['cells'][2]['y'], g3['cells'][0]['y'])
        g1 = F.grid_cells(1, box)
        self.assertAlmostEqual(g1['cells'][0]['w'], box['w'], places=4)
        p = F.fit_picture(960, 540, {'x': 0.5, 'y': 1.0, 'w': 6.0, 'h': 4.0})
        self.assertEqual(p['mode'], 'contain')
        self.assertAlmostEqual(p['aspect_error'], 0.0, places=4)
        self.assertAlmostEqual(p['w'], 6.0, places=3)
        self.assertAlmostEqual(p['h'], 3.375, places=3)
        self.assertAlmostEqual(p['y'], 1.3125, places=3)
        self.assertAlmostEqual(p['ppi'], 160.0, places=1)
        self.assertAlmostEqual(p['letterbox']['h'], 0.625, places=3)

    def test_picture_stretch_and_contrast(self):
        s = F.fit_picture(960, 540, {'x': 0.5, 'y': 1.0, 'w': 6.0, 'h': 4.0}, mode='stretch')
        self.assertEqual(s['mode'], 'stretch')
        self.assertGreater(s['aspect_error'], 0.02)
        self.assertAlmostEqual(s['w'], 6.0, places=3)
        self.assertAlmostEqual(s['h'], 4.0, places=3)
        self.assertGreater(s['aspect_error'], 0.15)
        self.assertAlmostEqual(F.contrast_ratio('000000', 'FFFFFF'), 21.0, places=3)
        grey = F.contrast_ratio('777777', 'FFFFFF')
        self.assertGreater(grey, 3.0)
        self.assertLess(grey, 4.5)
        self.assertEqual(F.normalize_hex('#aabbcc'), 'AABBCC')
        self.assertEqual(F.normalize_hex('bad', default='112233'), '112233')

    def test_png_and_template_package_deterministic(self):
        p1 = B.make_png(160, 90, 'bars', 5)
        p2 = B.make_png(160, 90, 'bars', 5)
        p3 = B.make_png(160, 90, 'bars', 6)
        self.assertEqual(p1, p2)
        self.assertNotEqual(p1, p3)
        self.assertEqual(p1[:8], bytes([137, 80, 78, 71, 13, 10, 26, 10]))
        self.assertEqual(C.image_dims(p1), (160, 90))
        out = _newtmp('stpkg-')
        tpl = C.attach_ladder(C.normalize_template(D.SAMPLE_TEMPLATE), D.SAMPLE_TEMPLATE)
        B.build_template_pptx(tpl, out / 'a.pptx')
        B.build_template_pptx(tpl, out / 'b.pptx')
        self.assertEqual((out / 'a.pptx').read_bytes(), (out / 'b.pptx').read_bytes())
        parsed = C.parse_pptx_template(str(out / 'a.pptx'))
        self.assertEqual([l['name'] for l in parsed['layouts']], [l['name'] for l in tpl['layouts']])
        self.assertEqual(parsed['theme']['major_font'], 'Lora')
        self.assertEqual(parsed['theme']['minor_font'], 'Inter')
        for lay in parsed['layouts']:
            for ph in lay['placeholders']:
                self.assertIn('geo', ph)
                self.assertIn('type', ph)


class TemplateLayoutTest(unittest.TestCase):
    def test_normalize_template_contract(self):
        tpl = C.attach_ladder(C.normalize_template(D.SAMPLE_TEMPLATE), D.SAMPLE_TEMPLATE)
        self.assertEqual(tpl['kind'], 'json')
        self.assertEqual(tpl['size'], {'w': 13.333, 'h': 7.5})
        self.assertEqual(len(tpl['layouts']), 6)
        self.assertEqual(tpl['theme']['colors']['accent1'], '0F5C8C')
        self.assertEqual(tpl['ladder']['min_body'], 12)
        self.assertEqual(tpl['ladder']['min_title'], 24)
        default = C.normalize_template({'name': 'X'})
        self.assertEqual([l['type'] for l in default['layouts']], ['title', 'section', 'content', 'two-col', 'figure', 'closing'])
        self.assertEqual(default['size'], {'w': 13.333, 'h': 7.5})

    def test_builtin_and_layout_choice(self):
        tpl = C.attach_ladder(C.normalize_template(D.SAMPLE_TEMPLATE), D.SAMPLE_TEMPLATE)
        expected = {'title': 'Title Slide', 'content': 'Title and Content', 'two-col': 'Two Content',
                    'figure': 'Title and Picture', 'closing': 'Closing', 'section': 'Section Header', 'table': 'Title and Content'}
        for role, name in expected.items():
            lay, score, fb = C.choose_layout(tpl, role)
            self.assertEqual(lay['name'], name)
            self.assertFalse(fb)
        lay, score, fb = C.choose_layout(tpl, 'unknown-role')
        self.assertTrue(fb)
        self.assertEqual(score, 0.0)
        builtin = C.attach_ladder(C.normalize_template({'name': 'Builtin'}, 'builtin'))
        self.assertEqual(C.choose_layout(builtin, 'figure')[0]['name'], 'Title and Picture')
        content = [l for l in tpl['layouts'] if l['type'] == 'content'][0]
        ph = C.layout_ph(content, ('title', 'body'))
        self.assertEqual(ph['type'], 'title')
        self.assertIsNone(C.layout_ph(content, ('pic',)))
        self.assertEqual(C.guess_role('figure', True, False), 'figure')
        self.assertEqual(C.guess_role('content', False, True), 'table')

    def test_load_template_json_and_pptx(self):
        base, _ = demo_run()
        assets = base / 'assets'
        lj = C.load_template(str(assets / 'sample_template.json'))
        self.assertEqual(lj['name'], D.SAMPLE_TEMPLATE['name'])
        self.assertEqual(lj['kind'], 'json')
        lp = C.load_template(str(assets / 'sample_template.pptx'))
        self.assertEqual(lp['kind'], 'pptx')
        self.assertEqual(len(lp['layouts']), 6)
        self.assertEqual(lp['theme']['major_font'], 'Lora')
        self.assertEqual(lp['theme']['minor_font'], 'Inter')

    def test_pptx_deck_roundtrip_claims_tables_captions(self):
        base, _ = demo_run()
        deck = C.parse_pptx_deck(str(base / 'run' / 'deck.pptx'))
        self.assertEqual(len(deck['slides']), 7)
        self.assertEqual(len(deck['media']), 2)
        s3 = deck['slides'][2]
        self.assertIn('fluorinated spacer', s3.get('claim') or '')
        self.assertEqual(len(s3['bullets']), 3)
        fig_slide = deck['slides'][4]
        self.assertEqual(fig_slide['bullets'], [])
        figs = fig_slide['figures']
        self.assertEqual([f['label'] for f in figs], ['Fig. 1', 'Fig. 2'])
        self.assertEqual(figs[0]['caption'], 'Efficiency across fictional device batches')
        self.assertEqual(figs[0]['source'], 'paper.md#sec-6')
        self.assertEqual((figs[0]['px_w'], figs[0]['px_h']), (960, 540))
        self.assertEqual((figs[1]['px_w'], figs[1]['px_h']), (520, 300))
        self.assertIn('Impedance spectra', fig_slide['notes'])
        tab_slide = deck['slides'][5]
        self.assertEqual(tab_slide['table']['headers'], ['Metric', 'Champion device', 'Control device', 'Fictional source'])
        self.assertEqual(len(tab_slide['table']['rows']), 3)
        self.assertEqual(tab_slide['table']['rows'][0][0], 'Efficiency')
        self.assertTrue(tab_slide['table']['rows'][1][0].endswith('…'))
        self.assertEqual(deck['slides'][6]['role'], 'content')


class DemoPipelineTest(unittest.TestCase):
    def test_demo_status_and_verification(self):
        base, summary = demo_run()
        run = base / 'run'
        res = C.load_json(run / 'result.json')
        self.assertEqual(res['case_id'], 'fictional-demo-slides-template-001')
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['task'], S.TASK_TITLE)
        self.assertEqual(res['version'], S.VERSION)
        self.assertEqual(summary['status'], 'complete')
        self.assertEqual(summary['verification']['passed'], 16)
        self.assertEqual(summary['verification']['failed'], 0)
        self.assertTrue(summary['verification']['all_pass'])
        self.assertEqual(len(res['verification']['checks']), 16)
        self.assertTrue(all(c['pass'] for c in res['verification']['checks']))
        self.assertEqual(res['slide_count'], 7)
        self.assertEqual(res['metrics']['slides'], 7)
        self.assertEqual(res['figures'], 2)
        self.assertEqual(res['deck']['sha256'], summary['deck_sha256'])
        self.assertEqual(C.sha_file(run / 'deck.pptx'), res['deck']['sha256'])
        for field in ('case_id', 'status', 'deliverables', 'metrics', 'uncertainty', 'slide_count', 'deck', 'figures'):
            self.assertIn(field, res)
        self.assertEqual([u['kind'] for u in res['uncertainty']], ['render_non_office'])

    def test_demo_metrics_and_naive_comparison(self):
        base, summary = demo_run()
        run = base / 'run'
        res = C.load_json(run / 'result.json')
        m = res['metrics']
        expect = {'slides': 7, 'inherited_placeholders': 22, 'overflow_boxes': 0, 'below_floor': 0,
                  'distorted_images': 0, 'low_ppi_images': 1, 'small_images': 0, 'images': 2,
                  'footer_missing': 0, 'slidenum_missing': 0, 'notes_missing': 0, 'font_mismatch': 0,
                  'shortened_texts': 1, 'moved_to_notes': 2, 'figures': 2, 'tables': 1, 'placeholder_fallbacks': 0}
        for key, value in expect.items():
            self.assertEqual(m[key], value, key)
        self.assertEqual(m['numbers'], {'total': 17, 'traced': 17, 'untraced': []})
        self.assertEqual(summary['adapted']['inherited_placeholders'], 22)
        self.assertEqual(summary['naive']['inherited_placeholders'], 0)
        self.assertEqual(summary['naive']['overflow_boxes'], 2)
        self.assertEqual(summary['naive']['distorted_images'], 2)
        self.assertEqual(summary['naive']['footer_missing'], 4)
        self.assertEqual(summary['naive']['notes_missing'], 7)
        self.assertEqual(summary['naive']['font_mismatch'], 40)
        cmp = C.load_json(run / 'naive_comparison.json')
        self.assertEqual(cmp['naive']['deck_sha256'], C.sha_file(run / 'naive_deck.pptx'))
        self.assertEqual(cmp['adapted']['deck_sha256'], C.sha_file(run / 'deck.pptx'))
        self.assertEqual(cmp['deltas']['overflow_boxes'], -2)
        self.assertEqual(cmp['deltas']['distorted_images'], -2)
        self.assertEqual(cmp['deltas']['footer_missing'], -4)
        self.assertEqual(cmp['deltas']['font_mismatch'], -40)
        for key in ('inherited_placeholders', 'overflow_boxes', 'distorted_images', 'footer_missing', 'below_floor', 'slides'):
            self.assertIn(key, cmp['naive']['metrics'])
        self.assertEqual(cmp['naive']['metrics']['slides'], 7)

    def test_demo_evidence_numbers_and_reports(self):
        base, _ = demo_run()
        run = base / 'run'
        mat = (run / 'material.txt').read_text(encoding='utf8')
        self.assertIn('21.4%', mat)
        ev = C.load_json(run / 'evidence_map.json')
        self.assertEqual(len(ev['slides']), 7)
        self.assertEqual(ev['material']['sha256'], C.sha_file(run / 'material.txt'))
        s3 = ev['slides'][2]
        self.assertTrue(s3['evidence'])
        ev0 = s3['evidence'][0]
        self.assertTrue(ev0['quote_verified'])
        self.assertIn(ev0['quote'], mat)
        fr = C.load_json(run / 'figure_report.json')
        self.assertEqual(len(fr['figures']), 2)
        self.assertEqual(len(fr['tables']), 1)
        self.assertEqual(fr['missing'], [])
        self.assertEqual(fr['dangling_refs'], [])
        flags = [(f['label'], f['low_ppi'], f['small']) for f in fr['figures']]
        self.assertEqual(flags, [('Fig. 1', False, False), ('Fig. 2', True, False)])
        self.assertAlmostEqual(fr['figures'][0]['aspect_error'], 0.0, places=4)
        self.assertAlmostEqual(fr['figures'][0]['ppi'], 159.3, places=1)
        self.assertAlmostEqual(fr['figures'][1]['ppi'], 86.3, places=1)
        lr = C.load_json(run / 'layout_report.json')
        self.assertEqual(lr['placeholder_gaps'], [])
        self.assertEqual(len(lr['shortened_texts']), 1)
        self.assertEqual(lr['shortened_texts'][0]['field'], 'table_cell')
        self.assertEqual(len(lr['moved_to_notes']), 2)
        self.assertEqual(lr['dropped_slides'], [])
        tr = C.load_json(run / 'template_report.json')
        self.assertTrue(tr['inheritance']['byte_identical'])
        self.assertEqual(tr['inheritance']['changed_parts'], [])
        self.assertEqual(tr['layout_count'], 6)

    def test_demo_outputs_render_honesty_and_privacy(self):
        base, _ = demo_run()
        run = base / 'run'
        names = sorted(p.name for p in run.iterdir())
        expected = ['deck.pptx', 'evidence_map.json', 'figure_report.json', 'layout_report.json',
                    'material.txt', 'media', 'naive_comparison.json', 'naive_deck.pptx', 'outline.json',
                    'preview.html', 'render_record.json', 'result.json', 'template_report.json']
        self.assertEqual(names, expected)
        rr = C.load_json(run / 'render_record.json')
        self.assertEqual(rr['mode'], 'html_fallback')
        self.assertFalse(rr['is_office_render'])
        self.assertEqual(rr['pptx_sha256'], C.sha_file(run / 'deck.pptx'))
        self.assertIn('HTML fallback', (run / 'preview.html').read_text(encoding='utf8'))
        self.assertIn('not a pixel-accurate', rr['note'])
        media = sorted(p.name for p in (run / 'media').iterdir())
        self.assertEqual(media, ['fig1.png', 'fig2.png'])
        for p in sorted(run.iterdir()):
            if p.is_file() and p.suffix in ('.json', '.html', '.txt'):
                self.assertEqual(C.privacy_hits(p.read_text(encoding='utf8')), [], p.name)

    def test_demo_deterministic_rerun(self):
        base, summary = demo_run()
        out2 = _newtmp('strerun-') / 'run'
        res2 = S.execute(base / 'assets' / 'sample_case.json', out2)
        self.assertEqual(res2['deck']['sha256'], summary['deck_sha256'])
        self.assertEqual(C.sha_file(out2 / 'deck.pptx'), summary['deck_sha256'])
        self.assertEqual(C.sha_file(out2 / 'naive_deck.pptx'), C.sha_file(base / 'run' / 'naive_deck.pptx'))
        self.assertEqual(res2['metrics'], C.load_json(base / 'run' / 'result.json')['metrics'])
        self.assertEqual(res2['verification']['passed'], 16)

    def test_demo_verify_detects_tampering(self):
        base, _ = demo_run()
        run = base / 'run'
        work = _newtmp('sttamper-')
        miss = work / 'miss'
        shutil.copytree(str(run), str(miss))
        (miss / 'figure_report.json').unlink()
        v0 = K.verify(miss)
        self.assertFalse(v0['all_pass'])
        self.assertEqual(v0['checks'][0]['id'], 'V00')
        self.assertIn('figure_report.json', v0['checks'][0]['detail'])
        bad = work / 'bad'
        shutil.copytree(str(run), str(bad))
        res = C.load_json(bad / 'result.json')
        res['metrics']['overflow_boxes'] = 9
        C.save_json(bad / 'result.json', res)
        v1 = K.verify(bad)
        self.assertFalse(v1['all_pass'])
        self.assertIn('V15', [c['id'] for c in v1['checks'] if not c['pass']])
        bad2 = work / 'bad2'
        shutil.copytree(str(run), str(bad2))
        res = C.load_json(bad2 / 'result.json')
        res['status'] = 'bogus'
        C.save_json(bad2 / 'result.json', res)
        v2 = K.verify(bad2)
        self.assertFalse(v2['all_pass'])
        self.assertIn('V14', [c['id'] for c in v2['checks'] if not c['pass']])


class ScenarioTest(unittest.TestCase):
    def test_minimal_inline_deck(self):
        case = {'slides': [
            {'role': 'title', 'title': 'A Very Short Fictional Deck', 'subtitle': 'Minimal inline case'},
            {'role': 'content', 'title': 'Key Point', 'claim': 'A short fictional claim with 42% value.',
             'bullets': ['First bullet with 12.5% efficiency.', 'Second bullet for the minimal case.']}]}
        base, out, res = run_case('min-001', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['verification']['failed'], 0)
        self.assertEqual(res['metrics']['slides'], 2)
        self.assertEqual(res['metrics']['inherited_placeholders'], 6)
        self.assertEqual(res['metrics']['numbers'], {'total': 1, 'traced': None, 'untraced': []})
        self.assertFalse((out / 'material.txt').exists())
        self.assertTrue((out / 'deck.pptx').is_file())
        self.assertEqual([u['kind'] for u in res['uncertainty']], ['render_non_office'])
        self.assertEqual(res['template']['name'], 'Builtin Default 16:9')

    def test_paper_only_autodeck(self):
        case = {'paper': 'paper.md', 'constraints': {'slide_count': 5}, 'footer_text': 'Fictional paper deck'}
        base, out, res = run_case('paper-001', case, {'paper.md': D.SAMPLE_PAPER})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['metrics']['slides'], 5)
        self.assertEqual(res['metrics']['inherited_placeholders'], 12)
        self.assertEqual(res['metrics']['numbers'], {'total': 8, 'traced': 8, 'untraced': []})
        self.assertTrue((out / 'material.txt').is_file())
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertEqual(kinds.count('slide_dropped_by_budget'), 2)
        self.assertIn('render_non_office', kinds)
        lr = C.load_json(out / 'layout_report.json')
        self.assertEqual(len(lr['dropped_slides']), 2)
        self.assertEqual(res['render']['mode'], 'html_fallback')

    def test_pptx_template_and_pptx_source_migration(self):
        base, _ = demo_run()
        files = {'sample_template.pptx': (base / 'assets' / 'sample_template.pptx').read_bytes(),
                 'deck_copy.pptx': (base / 'run' / 'deck.pptx').read_bytes(),
                 'paper.md': D.SAMPLE_PAPER}
        case = {'template': 'sample_template.pptx', 'source_deck': 'deck_copy.pptx', 'paper': 'paper.md',
                'footer_text': 'Fictional migration case', 'constraints': {'slide_count': 8}}
        base2, out, res = run_case('mig-001', case, files)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['metrics']['slides'], 7)
        self.assertEqual(res['metrics']['inherited_placeholders'], 22)
        self.assertEqual(res['metrics']['numbers'], {'total': 17, 'traced': 17, 'untraced': []})
        self.assertEqual(res['template']['kind'], 'pptx')
        self.assertEqual(res['source']['kind'], 'pptx')
        tr = C.load_json(out / 'template_report.json')
        self.assertTrue(tr['inheritance']['byte_identical'])
        self.assertEqual(len(tr['layouts']), 6)

    def test_missing_figure_and_unverified_quote_partial(self):
        base, _ = demo_run()
        deck = D._deck()
        deck['slides'][4]['figures'][0]['path'] = 'figs/missing.png'
        deck['slides'][2]['evidence'].append({'locator': 'paper.md#sec-9',
            'quote': 'This sentence does not appear anywhere in the fictional material.'})
        files = {'paper.md': D.SAMPLE_PAPER, 'deck.json': deck,
                 'figs/fig2_curve.png': (base / 'assets' / 'figs' / 'fig2_curve.png').read_bytes()}
        case = {'template': D.SAMPLE_TEMPLATE, 'source_deck': 'deck.json', 'paper': 'paper.md',
                'footer_text': 'Fictional edge case', 'constraints': {'slide_count': 5}}
        base2, out, res = run_case('edge-001', case, files)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['verification']['failed'], 0)
        self.assertEqual(res['metrics']['slides'], 5)
        self.assertEqual(res['metrics']['inherited_placeholders'], 15)
        self.assertEqual(res['metrics']['numbers'], {'total': 10, 'traced': 10, 'untraced': []})
        self.assertEqual(res['metrics']['figures'], 1)
        self.assertEqual(res['metrics']['tables'], 1)
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertEqual(kinds.count('missing_figure'), 1)
        self.assertEqual(kinds.count('unverified_quote'), 1)
        self.assertEqual(kinds.count('slide_dropped_by_budget'), 2)
        self.assertIn('render_non_office', kinds)
        self.assertNotIn('verification_failed', kinds)
        fr = C.load_json(out / 'figure_report.json')
        self.assertEqual(len(fr['missing']), 1)
        self.assertEqual(fr['missing'][0]['label'], 'Fig. 1')
        self.assertEqual(fr['missing'][0]['reason'], 'figure_source_missing')
        self.assertEqual(len(fr['figures']), 1)


class PackageTest(unittest.TestCase):
    def test_skill_docs_metadata(self):
        skill_md = (SKILL / 'SKILL.md').read_text(encoding='utf8')
        self.assertEqual(skill_md.splitlines()[0], '---')
        self.assertIn('name: slides-template', skill_md)
        self.assertIn('description:', skill_md)
        for section in ('触发条件', '工作流', '调用示例', '限制'):
            self.assertIn(section, skill_md)
        lines = (SKILL / 'GITHUB_URL.txt').read_text(encoding='utf8').splitlines()
        self.assertEqual(lines[0], 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/slides-template')
        self.assertEqual(lines[1], 'SKILL.md')
        lic = (SKILL / 'LICENSE.txt').read_text(encoding='utf8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        yaml = (SKILL / 'agents' / 'openai.yaml').read_text(encoding='utf8')
        self.assertIn('display_name', yaml)
        sub = (SKILL / 'SUBMISSION.md').read_text(encoding='utf8')
        for heading in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(heading, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        for ref in ('rules.md', 'contract.md'):
            self.assertTrue((SKILL / 'references' / ref).is_file())

    def test_skill_self_audit_limits_and_privacy(self):
        files = sorted(p for p in SKILL.rglob('*') if p.is_file())
        self.assertGreaterEqual(len(files), 12)
        self.assertLessEqual(len(files), 50)
        self.assertEqual([p for p in SKILL.rglob('__pycache__')], [])
        self.assertEqual(len(list((SKILL / 'scripts').glob('*.py'))), 7)
        forbidden = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf', '.docx', '.pptx', '.xlsx'}
        total = 0
        for p in files:
            self.assertNotIn('__pycache__', p.parts)
            self.assertNotIn(p.suffix.lower(), forbidden, p.name)
            data = p.read_bytes()
            total += len(data)
            self.assertLessEqual(len(data), 500 * 1024, p.name)
            text = data.decode('utf8')
            self.assertEqual(C.privacy_hits(text), [], p.name)
            if p.suffix == '.py':
                compile(text, p.name, 'exec')
        self.assertLessEqual(total, 2 * 1024 * 1024)
