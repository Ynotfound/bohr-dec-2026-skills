'''Tests for the slides-template skill (stdlib only, deterministic).

All data used here are fictional samples generated in temporary directories.
Run: python -B -m unittest discover -s tests -p 'test_slides_template_skill.py' -v
'''
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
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
        for field in ('case_id', 'status', 'deliverables', 'metrics', 'uncertainty', 'slide_count', 'deck', 'figures',
                      'material', 'render', 'font_plan', 'color_plan', 'output_contract'):
            self.assertIn(field, res)
        self.assertEqual([u['kind'] for u in res['uncertainty']], ['render_non_office'])
        self.assertEqual(res['render']['mode'], 'preview_pdf')
        self.assertEqual(res['render']['pdf'], 'preview.pdf')
        self.assertFalse(res['render']['pdf_office_render'])
        self.assertEqual(res['material']['format'], 'text')
        self.assertEqual(res['material']['sections'], 8)
        self.assertFalse(res['material']['synthetic_sections'])
        self.assertEqual(res['font_plan']['major_ea'], 'Microsoft YaHei')
        self.assertEqual(res['color_plan']['accent'], '0F5C8C')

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
        self.assertEqual(tr['theme']['major_ea'], '')
        self.assertEqual(tr['font_plan']['major_ea'], 'Microsoft YaHei')
        self.assertTrue(tr['font_plan']['ea_fallback_used'])
        self.assertEqual(tr['color_plan']['accent'], '0F5C8C')
        self.assertEqual(tr['color_plan']['adjusted'], {'text': False, 'muted': False, 'accent': False})
        self.assertEqual(ev['material']['format'], 'text')
        self.assertEqual(ev['material']['sections'], 8)
        self.assertFalse(ev['material']['synthetic_sections'])
        self.assertIn('locator_scheme', ev['material'])
        els = ev['slides'][2]['elements']
        self.assertEqual([e['role'] for e in els][:2], ['title', 'claim'])
        self.assertGreaterEqual(len(els), 4)
        self.assertTrue(all(e['locator'] for e in els))
        for e in els:
            if e['quote']:
                self.assertIn(e['quote'], mat)
        self.assertTrue(any(e['role'] == 'bullet' and e['quote'] for e in els))
        all_roles = [e['role'] for s in ev['slides'] for e in s['elements']]
        self.assertIn('figure', all_roles)
        self.assertIn('table', all_roles)
        self.assertTrue(all('elements' in s for s in ev['slides']))
        self.assertTrue(all(isinstance(s['inherited_placeholders'], int) and s['inherited_refs'] for s in lr['slides']))
        self.assertEqual(sum(s['inherited_placeholders'] for s in lr['slides']), 22)
        self.assertEqual(lr['split_slides'], [])
        self.assertTrue(lr['slides'][1]['title_inherited'])
        self.assertEqual(lr['slides'][1]['body_mode'], 'ph')

    def test_demo_outputs_render_honesty_and_privacy(self):
        base, _ = demo_run()
        run = base / 'run'
        names = sorted(p.name for p in run.iterdir())
        expected = ['deck.pptx', 'evidence_map.json', 'figure_report.json', 'layout_report.json',
                    'material.txt', 'media', 'naive_comparison.json', 'naive_deck.pptx', 'outline.json',
                    'preview.html', 'preview.pdf', 'render_record.json', 'result.json', 'source_coverage.json',
                    'template_report.json']
        self.assertEqual(names, expected)
        rr = C.load_json(run / 'render_record.json')
        self.assertEqual(rr['mode'], 'preview_pdf')
        self.assertFalse(rr['is_office_render'])
        self.assertEqual(rr['pptx_sha256'], C.sha_file(run / 'deck.pptx'))
        self.assertIn('HTML fallback', (run / 'preview.html').read_text(encoding='utf8'))
        self.assertIn('not a pixel-accurate', rr['note'])
        pdf = rr['pdf']
        self.assertEqual(pdf['file'], 'preview.pdf')
        self.assertEqual(pdf['kind'], 'deterministic_vector_preview')
        self.assertEqual(pdf['marker'], 'non-Office preview')
        self.assertFalse(pdf['office_render'])
        self.assertEqual(pdf['pages'], 7)
        self.assertEqual(pdf['bytes'], (run / 'preview.pdf').stat().st_size)
        self.assertEqual(pdf['sha256'], C.sha_file(run / 'preview.pdf'))
        raw = (run / 'preview.pdf').read_bytes()
        self.assertTrue(raw.startswith(b'%PDF-1.4'))
        self.assertIn(b'non-Office preview', raw)
        self.assertEqual(len(re.findall(rb'/Type\s*/Page\b', raw)), 7)
        self.assertIn(b'D:20260101000000Z', raw)
        res = C.load_json(run / 'result.json')
        self.assertEqual(res['render']['mode'], 'preview_pdf')
        self.assertEqual(res['render']['pdf'], 'preview.pdf')
        self.assertEqual(res['deliverables']['preview.pdf']['sha256'], pdf['sha256'])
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
        self.assertEqual(C.sha_file(out2 / 'preview.pdf'), C.sha_file(base / 'run' / 'preview.pdf'))
        self.assertEqual(C.sha_file(out2 / 'preview.html'), C.sha_file(base / 'run' / 'preview.html'))
        self.assertEqual(res2['render']['pdf'], 'preview.pdf')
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
        bad3 = work / 'bad3'
        shutil.copytree(str(run), str(bad3))
        (bad3 / 'preview.pdf').unlink()
        v3 = K.verify(bad3)
        self.assertFalse(v3['all_pass'])
        self.assertIn('V13', [c['id'] for c in v3['checks'] if not c['pass']])
        bad4 = work / 'bad4'
        shutil.copytree(str(run), str(bad4))
        raw = (bad4 / 'preview.pdf').read_bytes()
        self.assertIn(b'non-Office preview', raw)
        (bad4 / 'preview.pdf').write_bytes(raw.replace(b'non-Office preview', b'office-like render', 1))
        v4 = K.verify(bad4)
        self.assertFalse(v4['all_pass'])
        self.assertIn('V13', [c['id'] for c in v4['checks'] if not c['pass']])
        bad5 = work / 'bad5'
        shutil.copytree(str(run), str(bad5))
        cov = C.load_json(bad5 / 'source_coverage.json')
        cov['summary']['covered'] = 99
        C.save_json(bad5 / 'source_coverage.json', cov)
        v5 = K.verify(bad5)
        self.assertFalse(v5['all_pass'])
        self.assertIn('V09', [c['id'] for c in v5['checks'] if not c['pass']])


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
        self.assertIsNone(res['material'])
        self.assertEqual(res['render']['mode'], 'preview_pdf')
        self.assertTrue((out / 'preview.pdf').is_file())
        self.assertEqual(res['output_contract']['required_fields'],
                         ['case_id', 'status', 'deliverables', 'metrics', 'uncertainty'])

    def test_paper_only_autodeck(self):
        case = {'paper': 'paper.md', 'constraints': {'slide_count': 5}, 'footer_text': 'Fictional paper deck'}
        base, out, res = run_case('paper-001', case, {'paper.md': D.SAMPLE_PAPER})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['metrics']['slides'], 5)
        self.assertEqual(res['metrics']['inherited_placeholders'], 12)
        self.assertEqual(res['metrics']['numbers'], {'total': 7, 'traced': 7, 'untraced': []})
        self.assertTrue((out / 'material.txt').is_file())
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertIn('source_uncovered', kinds)
        self.assertIn('render_non_office', kinds)
        self.assertNotIn('slide_dropped_by_budget', kinds)
        lr = C.load_json(out / 'layout_report.json')
        self.assertEqual(lr['dropped_slides'], [])
        cov = C.load_json(out / 'source_coverage.json')
        self.assertEqual(cov['unit_kind'], 'paper_section')
        self.assertGreaterEqual(cov['summary']['units_total'], 6)
        self.assertEqual(cov['summary']['uncovered'], len(cov['summary']['uncovered_units']))
        self.assertEqual(res['source_coverage']['summary'], cov['summary'])
        self.assertEqual([u['id'] for u in cov['units'] if u['status'] == 'excluded'], ['sec-4'])
        self.assertTrue(all(u['slides'] for u in cov['units'] if u['status'] == 'covered'))
        evm = C.load_json(out / 'evidence_map.json')
        self.assertTrue(all(loc.startswith('paper.md#sec-')
                            for s in evm['slides'] for loc in [e['locator'] for e in s['evidence']]))
        self.assertEqual(res['render']['mode'], 'preview_pdf')
        self.assertEqual(res['render']['pdf'], 'preview.pdf')
        self.assertEqual(res['material']['format'], 'text')
        self.assertGreaterEqual(res['material']['sections'], 2)
        self.assertFalse(res['material']['synthetic_sections'])
        self.assertEqual(lr['split_slides'], [])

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

    def test_autodiscovery_and_task_constraints(self):
        base, _ = demo_run()
        files = {'assets/template_master.pptx': (base / 'assets' / 'sample_template.pptx').read_bytes(),
                 'assets/starting_deck.pptx': (base / 'run' / 'deck.pptx').read_bytes(),
                 'assets/sample_paper.md': D.SAMPLE_PAPER,
                 'task.md': 'Deliver exactly 4 slides. Audience: fictional lab seminar.\nFooter: Fictional autodiscovery footer\n'}
        _, out, res = run_case('auto-001', {}, files)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['source']['kind'], 'pptx')
        self.assertEqual(res['template']['kind'], 'pptx')
        self.assertEqual(res['metrics']['slides'], 4)
        self.assertEqual(res['auto_discovered'], {'template': 'template_master.pptx',
                                                  'deck': 'starting_deck.pptx', 'paper': 'sample_paper.md'})
        self.assertEqual(res['parsed_task_constraints']['slide_count'], 4)
        self.assertEqual(res['parsed_task_constraints']['audience'], 'fictional lab seminar')
        self.assertEqual(res['parsed_task_constraints']['footer_text'], 'Fictional autodiscovery footer')
        self.assertGreaterEqual(res['material']['sections'], 2)
        self.assertEqual(res['source_coverage']['unit_kind'], 'source_slide')
        tr = C.load_json(out / 'template_report.json')
        self.assertTrue(tr['inheritance']['byte_identical'])
        self.assertEqual(len(tr['layouts']), 6)
        with zipfile.ZipFile(str(out / 'deck.pptx')) as z:
            self.assertIn('Fictional autodiscovery footer', z.read('ppt/slides/slide2.xml').decode('utf8'))
        self.assertEqual(res['metrics']['footer_missing'], 0)
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertIn('source_uncovered', kinds)
        self.assertEqual(kinds.count('slide_dropped_by_budget'), 3)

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


SIMPLE_LAYOUTS = [
    {'name': 'Title', 'type': 'title', 'placeholders': [
        {'type': 'ctrTitle', 'x': 0.6, 'y': 2.0, 'w': 12.0, 'h': 1.4},
        {'type': 'subTitle', 'x': 0.6, 'y': 3.6, 'w': 12.0, 'h': 0.9}]},
    {'name': 'Body', 'type': 'obj', 'placeholders': [
        {'type': 'title', 'x': 0.6, 'y': 0.3, 'w': 12.0, 'h': 1.0},
        {'type': 'body', 'x': 0.6, 'y': 1.5, 'w': 12.0, 'h': 5.2}]}]


def _lit_pdf(lines):
    ops = 'BT /F1 12 Tf 72 720 Td 14 TL ' + ' '.join(
        '(%s) Tj T*' % ln.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') for ln in lines) + ' ET'
    objs = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
            '<< /Length %d >>\nstream\n%s\nendstream' % (len(ops), ops),
            '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    out = '%PDF-1.4\n'
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += '%d 0 obj\n%s\nendobj\n' % (i, o)
    x = len(out)
    out += 'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    for o in offs:
        out += '%010d 00000 n \n' % o
    out += 'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, x)
    return out.encode('latin-1')


def _figure_pdf(lines, img=(160, 100)):

    def esc(s):
        return s.replace(chr(92), chr(92) * 2).replace('(', chr(92) + '(').replace(')', chr(92) + ')')

    ops_lines = ['BT /F1 11 Tf 72 720 Td 14 TL ' + ' '.join('(%s) Tj T*' % esc(ln) for ln in lines) + ' ET',
                 'q 160 0 0 100 72 380 cm /Im1 Do Q']
    ops = chr(10).join(ops_lines)
    W, H = img
    raw = bytes(((x * 3 + y) % 256 for y in range(H) for x in range(W * 3)))
    comp = zlib.compress(raw, 6)
    objs = ['<< /Type /Catalog /Pages 2 0 R >>',
            '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> /XObject << /Im1 6 0 R >> >> >>',
            '<< /Length %d >>' % len(ops) + chr(10) + 'stream' + chr(10) + ops + chr(10) + 'endstream',
            '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
            '<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>' % (W, H, len(comp)) + chr(10) + 'stream' + chr(10) + comp.decode('latin-1') + chr(10) + 'endstream']
    out = '%PDF-1.4' + chr(10)
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += '%d 0 obj' % i + chr(10) + o + chr(10) + 'endobj' + chr(10)
    x = len(out)
    out += 'xref' + chr(10) + '0 %d' % (len(objs) + 1) + chr(10) + '0000000000 65535 f ' + chr(10)
    for o in offs:
        out += '%010d 00000 n ' % o + chr(10)
    out += 'trailer' + chr(10) + '<< /Size %d /Root 1 0 R >>' % (len(objs) + 1) + chr(10) + 'startxref' + chr(10) + '%d' % x + chr(10) + '%%EOF' + chr(10)
    return out.encode('latin-1')


def _min_docx(paragraphs):
    body = ''.join('<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % p for p in paragraphs)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + body + '</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr('word/document.xml', doc)
    return buf.getvalue()


class MaterialExtractionTest(unittest.TestCase):
    def test_pdf_paper_material_extraction(self):
        pdf = _lit_pdf(['This fictional report describes a solar cell study.',
                        'The champion device reached 21.4 percent efficiency under standard illumination.',
                        'Control devices degraded faster after one hundred hours of operation.',
                        'Outdoor testing confirmed stable output during the summer months.'])
        case = {'paper': 'paper.pdf', 'constraints': {'slide_count': 6}, 'footer_text': 'Fictional PDF paper'}
        base, out, res = run_case('pdf-paper', case, {'paper.pdf': pdf})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['material']['format'], 'pdf')
        self.assertEqual(res['material']['method'], 'stream_text_decode')
        self.assertGreaterEqual(res['material']['sections'], 2)
        self.assertTrue(res['material']['synthetic_sections'])
        mat = (out / 'material.txt').read_text(encoding='utf8')
        self.assertIn('21.4 percent', mat)
        ev = C.load_json(out / 'evidence_map.json')
        self.assertEqual(ev['material']['file'], 'material.txt')
        self.assertEqual(ev['material']['format'], 'pdf')
        self.assertTrue(ev['material']['synthetic_sections'])
        self.assertTrue(ev['material']['locator_scheme'])
        locators = [e['locator'] for s in ev['slides'] for e in s['evidence']]
        self.assertTrue(locators)
        self.assertTrue(all(loc.startswith('paper.pdf#sec-') for loc in locators))
        self.assertIn('paper.pdf#<section-id>', ev['material']['locator_scheme'])


    def test_pdf_headings_figures_and_captions(self):
        pdf = _figure_pdf([
            'A Fictional Figure Paper on Damp Heat Stability',
            'Fictional Author Group, Example Institute',
            'Abstract',
            'We test a fictional layered absorber that keeps 91 percent of its initial efficiency after 500 hours.',
            'The sample series shows stable hysteresis behavior across all measured devices.',
            '1. Introduction',
            'Moisture ingress remains a key degradation route in fictional perovskite solar cells.',
            'Spacer engineering is a promising route to improve the moisture stability of these devices.',
            'Results',
            'The champion device reached 22.8 percent efficiency after damp heat aging.',
            'Figure 1 shows the fictional efficiency curves under damp heat.',
            'Figure 1: Fictional efficiency curves under damp heat for the treated and control devices.',
            'Conclusion',
            'The fictional spacer design combines high efficiency with stable damp heat operation.',
            'Future work will test larger fictional modules.'])
        case = {'paper': 'paper.pdf', 'constraints': {'slide_count': 6}, 'footer_text': 'Fictional figure paper'}
        base, out, res = run_case('pdf-fig', case, {'paper.pdf': pdf})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['metrics']['slides'], 6)
        self.assertEqual(res['metrics']['figures'], 1)
        self.assertEqual(res['material']['format'], 'pdf')
        self.assertFalse(res['material']['synthetic_sections'])
        self.assertTrue(res['material']['headings_detected'])
        self.assertEqual(res['material']['figures'], 1)
        self.assertEqual(res['material']['images_total'], 1)
        self.assertEqual(res['material']['title'], 'A Fictional Figure Paper on Damp Heat Stability')
        ol = C.load_json(out / 'outline.json')
        self.assertEqual(ol['slides'][0]['title'], 'A Fictional Figure Paper on Damp Heat Stability')
        fig_slides = [s for s in ol['slides'] if s['role'] == 'figure']
        self.assertEqual(len(fig_slides), 1)
        self.assertEqual(fig_slides[0]['title'], 'Results')
        self.assertEqual(fig_slides[0]['figures'][0]['label'], 'Fig. 1')
        self.assertIn('Fictional efficiency curves', fig_slides[0]['figures'][0]['caption'])
        fr = C.load_json(out / 'figure_report.json')
        self.assertEqual(len(fr['figures']), 1)
        self.assertEqual((fr['figures'][0]['px_w'], fr['figures'][0]['px_h']), (160, 100))
        self.assertTrue((out / 'media' / fr['figures'][0]['out_name']).is_file())
        self.assertEqual(fr['dangling_refs'], [])
        evm = C.load_json(out / 'evidence_map.json')
        locators = [e['locator'] for s in evm['slides'] for e in s['evidence']]
        self.assertTrue(locators)
        self.assertTrue(all(loc.startswith('paper.pdf#sec-') for loc in locators))
        cov = C.load_json(out / 'source_coverage.json')
        self.assertEqual(cov['unit_kind'], 'paper_section')
        self.assertEqual(cov['summary']['units_total'], 4)
        self.assertEqual(cov['summary']['uncovered_units'], ['sec-2'])
        self.assertEqual(cov['summary']['covered'], 2)
        self.assertEqual(res['source_coverage']['file'], 'source_coverage.json')
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertIn('source_uncovered', kinds)
        self.assertIn('render_non_office', kinds)
        cov_slide = [u for u in cov['units'] if u['id'] == 'sec-3'][0]
        self.assertEqual(cov_slide['status'], 'partial')
        self.assertEqual(cov_slide['slides'], [4])

    def test_extracted_text_cleaning_and_heading_detection(self):
        raw = ('A Fictional Paper Title\nAuthor One\nAbstract\nde\ufb01ned bene\ufb01ts\n'
               'of a layered absorber are shown here.\n12\n1. Introduction\n'
               'Moisture ingress is a key degrada-\ntion route in these fictional cells.\n'
               'RESULTS AND DISCUSSION\nThe champion device reached 22.8 percent efficiency.\n')
        cleaned = C.clean_extracted_text(raw)
        self.assertIn('defined benefits', cleaned)
        self.assertNotIn('\ufb01', cleaned)
        self.assertNotIn(chr(10) + '12' + chr(10), cleaned)
        self.assertEqual(C.detect_heading('Abstract'), ('Abstract', 2))
        self.assertEqual(C.detect_heading('1. Introduction'), ('Introduction', 2))
        self.assertEqual(C.detect_heading('2.1 Sample preparation'), ('Sample preparation', 3))
        self.assertEqual(C.detect_heading('RESULTS AND DISCUSSION')[0], 'RESULTS AND DISCUSSION')
        self.assertIsNone(C.detect_heading('The champion device reached 22.8 percent efficiency.'))
        pp = C.parse_paper_text(raw, 'note.txt')
        self.assertTrue(pp['headings_detected'])
        self.assertEqual(pp['title'], 'A Fictional Paper Title')
        self.assertEqual(pp['subtitle'], 'Author One')
        self.assertEqual([x['title'] for x in pp['sections']], ['Abstract', 'Introduction', 'RESULTS AND DISCUSSION'])
        self.assertIn('degradation route', pp['sections'][1]['text'])
        self.assertNotIn('synthetic', pp)

    def test_docx_paper_material_extraction(self):
        docx = _min_docx(['Fictional polymer membrane report.',
                          'The membrane retained 88.5 percent of its selectivity after cycling.',
                          'Water flux increased steadily with temperature in all trials.',
                          'Long term stability tests are still running in the laboratory.'])
        case = {'paper': 'paper.docx', 'constraints': {'slide_count': 6}}
        base, out, res = run_case('docx-paper', case, {'paper.docx': docx})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['material']['format'], 'docx')
        self.assertEqual(res['material']['method'], 'ooxml_document_text')
        mat = (out / 'material.txt').read_text(encoding='utf8')
        self.assertIn('88.5 percent', mat)
        self.assertTrue(res['material']['synthetic_sections'])

    def test_unparsed_material_and_contract_list_aliases(self):
        case = {'paper': 'broken.pdf', 'slides': [{'role': 'title', 'title': 'Garbage Paper Deck'}],
                'output_contract': ['outline', 'material', 'font_plan', 'evidence_map', 'preview']}
        base, out, res = run_case('garbage-001', case, {'broken.pdf': b'not a real pdf at all \x00\x01\x02' * 5})
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['verification']['passed'], 16)
        kinds = [u['kind'] for u in res['uncertainty']]
        self.assertIn('material_unparsed', kinds)
        self.assertFalse((out / 'material.txt').exists())
        self.assertEqual(res['material']['error'], 'material_unparsed')
        ev = C.load_json(out / 'evidence_map.json')
        self.assertEqual(ev['material']['error'], 'material_unparsed')
        self.assertIsNone(ev['material']['file'])
        self.assertEqual(res['output_contract']['required_fields'],
                         ['outline', 'material', 'font_plan', 'evidence_map', 'preview'])
        self.assertEqual(res['outline']['slides'][0]['role'], 'title')
        self.assertIsInstance(res['font_plan'], dict)
        self.assertEqual(res['evidence_map']['case_id'], 'garbage-001')
        self.assertEqual(res['preview'], 'preview.pdf')
        self.assertEqual(C.extract_paper_bytes(b'\x00\x01\x02 binary', 'x.pdf')['chars'], 0)

    def test_missing_template_falls_back_with_uncertainty(self):
        case = {'template': 'nope.pptx', 'slides': [{'role': 'title', 'title': 'Missing Template Deck'},
                {'role': 'content', 'title': 'Key Point', 'bullets': ['First fictional bullet.', 'Second fictional bullet.']}]}
        base, out, res = run_case('missing-tpl', case)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['template']['name'], 'Builtin Default 16:9')
        imp = [u for u in res['uncertainty'] if u['kind'] == 'input_missing']
        self.assertEqual(len(imp), 1)
        self.assertEqual(imp[0]['field'], 'template')
        self.assertIn('nope.pptx', imp[0]['detail'])
        self.assertTrue((out / 'preview.pdf').is_file())

    def test_blank_layout_template_uses_explicit_fallback(self):
        tpl = {'name': 'Blank Test', 'slide_size': {'w': 13.333, 'h': 7.5},
               'layouts': [{'name': 'Blank', 'type': 'blank', 'placeholders': []}]}
        case = {'template': tpl, 'constraints': {'slide_count': 3}, 'footer_text': 'Blank layout footer',
                'slides': [{'role': 'title', 'title': 'Blank Layout Deck'},
                           {'role': 'content', 'title': 'Point A', 'bullets': ['Alpha fictional item.', 'Beta fictional item.']},
                           {'role': 'content', 'title': 'Point B', 'bullets': ['Gamma fictional item.']}]}
        base, out, res = run_case('blank-layout', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertIn('layout_fallback', [u['kind'] for u in res['uncertainty']])
        lr = C.load_json(out / 'layout_report.json')
        self.assertTrue(all(s['inherited_placeholders'] == 0 for s in lr['slides']))
        self.assertTrue(all(not s['title_inherited'] for s in lr['slides']))
        self.assertTrue(all(s['body_mode'] == 'box' for s in lr['slides'][1:]))
        kinds = [g['kind'] for g in lr['placeholder_gaps']]
        self.assertIn('title_placeholder_missing', kinds)
        self.assertIn('body_placeholder_missing', kinds)
        self.assertTrue(all(g['fallback'] for g in lr['placeholder_gaps']))
        v03 = [c for c in res['verification']['checks'] if c['id'] == 'V03'][0]
        self.assertEqual(v03['detail']['template_placeholders'], 0)
        self.assertEqual(v03['detail']['expected_per_slide'], [0, 0, 0])


class ThemeAndSplitTest(unittest.TestCase):
    def test_pale_theme_colors_are_contrast_adjusted(self):
        tpl = {'name': 'Pale Theme', 'slide_size': '16:9',
               'theme': {'colors': {'dk1': 'DDDDDD', 'lt1': 'FFFFFF', 'accent1': 'FFF2A8', 'dk2': 'C8C8C8', 'lt2': 'FFFFFF'}},
               'layouts': SIMPLE_LAYOUTS}
        case = {'template': tpl, 'constraints': {'slide_count': 3}, 'footer_text': 'Pale theme footer',
                'slides': [{'role': 'title', 'title': 'Pale Theme Deck'},
                           {'role': 'content', 'title': 'Results', 'claim': 'A short fictional claim.',
                            'bullets': ['First fictional finding.', 'Second fictional finding.']}]}
        base, out, res = run_case('pale-tpl', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        cp = res['color_plan']
        self.assertEqual(cp['bg'], 'FFFFFF')
        self.assertEqual(cp['declared']['accent'], 'FFF2A8')
        self.assertEqual(cp['declared']['muted'], 'C8C8C8')
        self.assertEqual(cp['adjusted'], {'text': True, 'muted': True, 'accent': True})
        self.assertNotEqual(cp['accent'], 'FFF2A8')
        self.assertGreaterEqual(cp['text_contrast'], 4.5)
        self.assertGreaterEqual(cp['accent_contrast'], 3.0)
        tr = C.load_json(out / 'template_report.json')
        self.assertEqual(tr['color_plan']['accent'], cp['accent'])
        self.assertEqual(tr['theme']['major_ea'], '')
        self.assertTrue(res['font_plan']['ea_fallback_used'])

    def test_ea_font_runs_and_font_plan(self):
        tpl = {'name': 'EA Font Theme', 'slide_size': '16:9',
               'theme': {'major_font': 'Georgia', 'minor_font': 'Verdana', 'major_ea': 'SimSun', 'minor_ea': 'SimHei',
                         'colors': {'dk1': '1F2933', 'lt1': 'FFFFFF', 'accent1': '0F5C8C'}},
               'layouts': SIMPLE_LAYOUTS}
        case = {'template': tpl, 'constraints': {'slide_count': 3}, 'footer_text': 'EA font footer',
                'slides': [{'role': 'title', 'title': 'Unicode \u6807\u9898 Test', 'subtitle': '\u526f\u6807\u9898 subtitle'},
                           {'role': 'content', 'title': '\u4e2d\u6587\u6807\u9898 Key',
                            'bullets': ['\u7b2c\u4e00\u70b9 fictional bullet.', '\u7b2c\u4e8c\u70b9 fictional bullet.']}]}
        base, out, res = run_case('ea-font', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        fp = res['font_plan']
        self.assertEqual(fp['major_font'], 'Georgia')
        self.assertEqual(fp['major_ea'], 'SimSun')
        self.assertEqual(fp['minor_ea'], 'SimHei')
        self.assertFalse(fp['ea_fallback_used'])
        self.assertTrue(fp['major_safe'])
        with zipfile.ZipFile(str(out / 'deck.pptx')) as z:
            slide1 = z.read('ppt/slides/slide1.xml').decode('utf8')
            slide2 = z.read('ppt/slides/slide2.xml').decode('utf8')
            theme = z.read('ppt/theme/theme1.xml').decode('utf8')
        self.assertIn('<a:ea typeface="SimSun"', slide1)
        self.assertIn('<a:ea typeface="SimHei"', slide2)
        self.assertIn('SimSun', theme)
        self.assertIn('SimHei', theme)
        self.assertIn('Georgia', theme)
        self.assertIn('Verdana', theme)

    def test_slide_split_for_fit_respects_budget(self):
        tpl = {'name': 'Split Template', 'slide_size': '16:9', 'layouts': SIMPLE_LAYOUTS}
        bullet = ('Fictional batch measurements show a consistent improvement of about 4 percent in conversion efficiency '
                  'across all tested devices under standard laboratory illumination. '
                  'Repeated runs on three separate days confirmed the same ordering between the two fictional device batches. '
                  'The recorded numbers are invented for this sample case and do not describe any real experiment. ')
        bullets = [('Point %d: ' % (i + 1)) + bullet for i in range(10)]
        case = {'template': tpl, 'constraints': {'max_slides': 4, 'slide_count': 4}, 'footer_text': 'Split footer',
                'slides': [{'role': 'title', 'title': 'Overflow Split Deck'},
                           {'role': 'content', 'title': 'Long Findings', 'bullets': bullets},
                           {'role': 'closing', 'title': 'Thank You'}]}
        base, out, res = run_case('split-001', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['slide_count'], 4)
        self.assertEqual(res['metrics']['slides'], 4)
        ol = C.load_json(out / 'outline.json')
        self.assertEqual([s['title'] for s in ol['slides']],
                         ['Overflow Split Deck', 'Long Findings', 'Long Findings (cont.)', 'Thank You'])
        split = ol['slides'][1]['bullets']
        cont = ol['slides'][2]['bullets']
        self.assertEqual(len(split), 5)
        self.assertEqual(len(cont), 5)
        self.assertEqual(split + cont, [b.strip() for b in bullets])
        self.assertEqual(ol['slides'][2]['claim'], '')
        lr = C.load_json(out / 'layout_report.json')
        self.assertEqual(lr['split_slides'], [{'source_slide': 2, 'title': 'Long Findings',
                                               'part1_bullets': 5, 'part2_bullets': 5}])
        self.assertEqual(lr['moved_to_notes'], [])
        self.assertEqual(lr['shortened_texts'], [])
        changes = [c for c in res['changes'] if c['kind'] == 'slide_split_for_fit']
        self.assertEqual(len(changes), 2)
        self.assertIn('(cont.)', ol['slides'][2]['title'])


class CliAndInspectTest(unittest.TestCase):
    def test_cli_missing_case_writes_needs_input(self):
        base = _newtmp('stcli-')
        out = base / 'out'
        proc = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'slides_template.py'), 'run',
                               '--case', str(base / 'absent_case.json'), '--out', str(out)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        self.assertEqual(proc.returncode, 1)
        res = C.load_json(out / 'result.json')
        self.assertEqual(res['status'], 'needs_input')
        self.assertIn('FileNotFoundError', res['error'])
        self.assertIn('absent_case.json', res['error'])
        self.assertNotIn('Traceback', proc.stderr.decode('utf8', 'replace'))
        payload = json.loads(proc.stdout.decode('utf8', 'replace').strip().splitlines()[-1])
        self.assertEqual(payload, {'ok': False, 'error': res['error']})

    def test_inspect_case_uses_relative_paths(self):
        tpl = {'name': 'Inspect Template', 'slide_size': '16:9', 'layouts': SIMPLE_LAYOUTS}
        case = {'case_id': 'inspect-001', 'template': 'tmpl.json', 'paper': 'missing.pdf',
                'slides': [{'role': 'title', 'title': 'Inspect Deck'}]}
        base = _newtmp('stinspect-')
        C.save_json(base / 'tmpl.json', tpl)
        C.save_json(base / 'case.json', case)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = S.main(['inspect', '--case', str(base / 'case.json')])
        self.assertEqual(rc, 0)
        txt = buf.getvalue()
        self.assertEqual(C.privacy_hits(txt), [])
        data = json.loads(txt)
        self.assertEqual(data['case']['template'], 'tmpl.json')
        self.assertEqual(data['case']['deck'], 'inline')
        self.assertEqual(data['case']['missing_inputs'], [{'field': 'paper', 'value': 'missing.pdf'}])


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
        self.assertEqual(len(list((SKILL / 'scripts').glob('*.py'))), 8)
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


class RobustnessCoreTest(unittest.TestCase):
    def test_theme_sysclr_and_master_geometry_fallback(self):
        ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        ns_p = 'http://schemas.openxmlformats.org/presentationml/2006/main'
        ns_r = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
        rel = 'http://schemas.openxmlformats.org/package/2006/relationships'
        theme = ('<a:theme xmlns:a="%s"><a:themeElements><a:clrScheme name="f">'
                 '<a:dk1><a:sysClr val="windowText" lastClr="112233"/></a:dk1>'
                 '<a:lt1><a:sysClr val="window" lastClr="F0F1F2"/></a:lt1>'
                 '<a:accent1><a:srgbClr val="3366CC"/></a:accent1>'
                 '</a:clrScheme></a:themeElements></a:theme>' % ns_a)
        master_shapes = (
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="457200" y="274320"/><a:ext cx="8229600" cy="685800"/></a:xfrm></p:spPr></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="457200" y="1143000"/><a:ext cx="8229600" cy="4572000"/></a:xfrm></p:spPr></p:sp>')
        layout_shapes = (
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>')
        pres = ('<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:sldMasterIdLst>'
                '<p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst></p:presentation>' % (ns_a, ns_r, ns_p))
        master = ('<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>%s</p:spTree></p:cSld>'
                  '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>'
                  % (ns_a, ns_r, ns_p, master_shapes))
        layout = ('<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="obj"><p:cSld name="Fictional Layout">'
                  '<p:spTree>%s</p:spTree></p:cSld></p:sldLayout>' % (ns_a, ns_r, ns_p, layout_shapes))
        entries = {
            '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                   '<Default Extension="png" ContentType="image/png"/></Types>',
            'ppt/theme/theme1.xml': theme,
            'ppt/presentation.xml': pres,
            'ppt/_rels/presentation.xml.rels': '<Relationships xmlns="%s"><Relationship Id="rId1" '
                'Type="%s/slideMaster" Target="slideMasters/slideMaster1.xml"/></Relationships>' % (rel, ns_r),
            'ppt/slideMasters/slideMaster1.xml': master,
            'ppt/slideMasters/_rels/slideMaster1.xml.rels': '<Relationships xmlns="%s"><Relationship Id="rId1" '
                'Type="%s/slideLayout" Target="../slideLayouts/slideLayout1.xml"/></Relationships>' % (rel, ns_r),
            'ppt/slideLayouts/slideLayout1.xml': layout,
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, d in entries.items():
                z.writestr(n, d)
        p = _newtmp('stthm-') / 'theme_master.pptx'
        p.write_bytes(buf.getvalue())
        parsed = C.parse_pptx_template(str(p))
        cols = parsed['theme']['colors']
        self.assertEqual(cols['lt1'], 'F0F1F2')
        self.assertEqual(cols['dk1'], '112233')
        self.assertEqual(cols['accent1'], '3366CC')
        self.assertEqual(cols['bg1'], 'F0F1F2')
        self.assertEqual(cols['tx1'], '112233')
        self.assertEqual(parsed['ct_defaults'].get('png'), 'image/png')
        phs = {q['type']: q for q in parsed['layouts'][0]['placeholders']}
        self.assertTrue(phs['title'].get('geo_from_master'))
        self.assertAlmostEqual(phs['title']['geo']['y'], 0.3, places=3)
        self.assertTrue(phs['body'].get('geo_from_master'))
        self.assertAlmostEqual(phs['body']['geo']['w'], 9.0, places=3)
        self.assertAlmostEqual(phs['body']['geo']['h'], 5.0, places=3)

    def test_pdf_ascii85_filter_chain_and_image_figure(self):
        import base64
        W, H = 160, 100
        raw = bytes((x * 5 + y * 3) % 256 for y in range(H) for x in range(W * 3))
        img = zlib.compress(raw, 6)
        ops = (b'BT /F1 12 Tf 72 720 Td (Fictional detector calibration showed 14.5% gain.) Tj 0 -16 Td '
               b'(Figure 1: Fictional calibration curve of the detector.) Tj ET')
        enc = base64.a85encode(zlib.compress(ops, 6), adobe=True)
        pdf = (b'%%PDF-1.4\n1 0 obj\n<< /Length %d /Filter [ /ASCII85Decode /FlateDecode ] >>\nstream\n' % len(enc)
               + enc + b'\nendstream\nendobj\n'
               + b'2 0 obj\n<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB '
                 b'/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n' % (W, H, len(img))
               + img + b'\nendstream\nendobj\n%%EOF\n')
        res = C.extract_pdf_text(pdf)
        self.assertEqual(res['method'], 'stream_text_decode')
        self.assertIn('Fictional detector calibration showed 14.5% gain.', res['text'])
        self.assertEqual(res['images_total'], 1)
        self.assertEqual(len(res['figures']), 1)
        fig = res['figures'][0]
        self.assertEqual(fig['label'], 'Fig. 1')
        self.assertIn('Fictional calibration curve', fig['caption'])
        self.assertEqual((fig['px_w'], fig['px_h'], fig['ext']), (160, 100, 'png'))
        self.assertEqual(fig['bytes'][:8], bytes([137, 80, 78, 71, 13, 10, 26, 10]))

    def test_pdf_binary_stream_guard_and_stray_tokens(self):
        blob = (bytes([0, 1, 2, 3, 4, 5, 6, 7]) * 30
                + b' BT /F1 12 Tf (hidden ghost text) Tj ET ' + bytes(range(24)) * 30)
        pdf = (b'%%PDF-1.4\n1 0 obj\n<< /Length %d >>\nstream\n' % len(blob)
               + blob + b'\nendstream\nendobj\n%%EOF\n')
        res = C.extract_pdf_text(pdf)
        self.assertEqual(res['text'], '')
        self.assertEqual(res['chars'], 0)
        self.assertEqual(list(C._pdf_tokens(b') } > abc')), [('op', 'abc')])

    def test_xml_control_char_sanitization(self):
        self.assertEqual(B.esc('x\x01\x00"\ud800&<'), 'x&quot;&amp;&lt;')
        self.assertEqual(C.clean_extracted_text('A\x01B\x0bC\ufeffD\x00E'), 'ABCDE')

    def test_content_types_custom_media_and_template_defaults(self):
        ct = B.content_types(['ppt/media/a.emf', 'ppt/media/b.wmf', 'ppt/media/c.webp', 'ppt/media/d.bin'], None)
        for ext, mime in (('emf', 'image/x-emf'), ('wmf', 'image/x-wmf'), ('webp', 'image/webp'),
                          ('bin', 'application/octet-stream')):
            self.assertIn('Extension="%s"' % ext, ct)
            self.assertIn(mime, ct)
        base, _ = demo_run()
        src = (base / 'assets' / 'sample_template.pptx').read_bytes()
        out = _newtmp('stct-')
        tpl_path = out / 'custom_ct.pptx'
        with zipfile.ZipFile(io.BytesIO(src)) as zin, zipfile.ZipFile(tpl_path, 'w', zipfile.ZIP_DEFLATED) as zout:
            for n in zin.namelist():
                data = zin.read(n)
                if n == '[Content_Types].xml':
                    data = data.replace(b'</Types>', b'<Default Extension="dat" ContentType="application/x-fictional"/></Types>')
                zout.writestr(n, data)
            zout.writestr('ppt/media/vector1.dat', b'fictional-vector-data')
        tpl = C.parse_pptx_template(str(tpl_path))
        self.assertEqual(tpl['ct_defaults'].get('dat'), 'application/x-fictional')
        pkg = B.template_package(tpl, str(tpl_path))
        self.assertEqual(pkg['parts'].get('ppt/media/vector1.dat'), b'fictional-vector-data')
        ct2 = B.content_types(sorted(pkg['parts']), pkg.get('ct_defaults'))
        self.assertIn('Extension="dat"', ct2)
        self.assertIn('application/x-fictional', ct2)
        self.assertIn('Extension="xml"', ct2)


class RobustnessPipelineTest(unittest.TestCase):
    def test_contract_normalization_and_documented_aliases(self):
        self.assertEqual(S._norm_contract(['case_id', 'status, metrics', {'field': 'uncertainty'}])['required_fields'],
                         ['case_id', 'status', 'metrics', 'uncertainty'])
        self.assertEqual(S._norm_contract('case_id, status deliverable metrics')['required_fields'],
                         ['case_id', 'status', 'deliverable', 'metrics'])
        self.assertEqual(S._norm_contract({'fields': {'alpha': 'x', 'beta': 'y'}})['required_fields'], ['alpha', 'beta'])
        self.assertEqual(S._norm_contract({'required_fields': 'case_id status', 'note': 'ignored'})['required_fields'],
                         ['case_id', 'status'])
        self.assertEqual(S._norm_contract([{'name': 'one'}, {'key': 'two'}])['required_fields'], ['one', 'two'])
        self.assertIsNone(S._fuzzy_field('unmatched_key', {}, {}))
        self.assertEqual(S._fuzzy_field('report_summary', {}, {'outline': 'OUT'}), 'OUT')
        self.assertEqual(S._fuzzy_field('citation_list', {}, {'evidence_map': 'EV'}), 'EV')
        self.assertEqual(S._fuzzy_field('speaker_script', {}, {'speaker_notes': 'NOTES'}), 'NOTES')
        base, out, res = run_case('alias-001', {
            'output_contract': {'description': 'Fictional description style contract', 'schema_version': '1',
                                'case_id': 'selected output', 'primary_result': 'outline view',
                                'citations': 'evidence view', 'status': 'result status',
                                'uncertainties': 'uncertainty list'},
            'slides': [{'role': 'title', 'title': 'Fictional Alias Deck', 'subtitle': 'Contract variants'},
                       {'role': 'content', 'title': 'Alias Slide', 'claim': 'A fictional claim with 42% value.',
                        'bullets': ['First fictional bullet with 12.5% efficiency.']}]})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['failed'], 0)
        self.assertEqual(res['output_contract']['required_fields'],
                         ['case_id', 'primary_result', 'citations', 'status', 'uncertainties'])
        self.assertEqual(res['primary_result']['slides'][0]['title'], 'Fictional Alias Deck')
        self.assertEqual(res['citations']['slides'][0]['slide_index'], 1)
        self.assertEqual(res['uncertainties'], res['uncertainty'])
        tmp = _newtmp('stload-')
        C.save_json(tmp / 'case.json', {
            'case_id': 'load-001', 'research_paper': 'paper.md', 'output_fields': ['case_id', 'main_result', 'preview_pdf'],
            'slides': {'slides': [{'role': 'title', 'title': 'Fictional Load Deck'}]}})
        (tmp / 'paper.md').write_text('# Fictional Title\n\n## Section\n\nFictional sentence here.', encoding='utf8')
        info = S.load_case(tmp / 'case.json')
        self.assertEqual(info['output_contract']['required_fields'], ['case_id', 'main_result', 'preview_pdf'])
        self.assertEqual(info['deck_inline']['slides'][0]['title'], 'Fictional Load Deck')
        self.assertEqual(info['paper_path'], tmp / 'paper.md')

    def test_task_constraints_variants(self):
        tc = S._task_constraints('Fictional 10-minute lab talk. Deliver exactly 5 slides. '
                                 'Audience: fictional reviewers.\nFooter: Conf 2026\nLanguage: zh')
        self.assertEqual(tc.get('slide_count'), 5)
        self.assertEqual(tc.get('minutes'), 10)
        self.assertEqual(tc.get('audience'), 'fictional reviewers')
        self.assertEqual(tc.get('footer_text'), 'Conf 2026')
        self.assertEqual(tc.get('language'), 'zh')
        self.assertEqual(S._task_constraints('Create no more than 6 content slides.').get('max_slides'), 6)
        self.assertEqual(S._task_constraints('Create at most 4 slides.').get('max_slides'), 4)
        self.assertEqual(S._task_constraints('A deck of 7 slides').get('slide_count'), 7)
        zh = S._task_constraints('\u4e0d\u8d85\u8fc7 8 \u9875\uff0c10 \u5206\u949f')
        self.assertEqual(zh.get('max_slides'), 8)
        self.assertEqual(zh.get('minutes'), 10)
        self.assertEqual(S._task_constraints('\u6070\u597d 5 \u9875').get('slide_count'), 5)
        self.assertNotIn('footer_text', S._task_constraints('Footer: none'))
        self.assertEqual(S._task_constraints('Audience is computational biologists.').get('audience'),
                         'computational biologists')
        self.assertEqual(S._task_constraints('Audience will be lab visitors.').get('audience'), 'lab visitors')

    def test_potx_template_and_placeholder_types_roundtrip(self):
        base, _ = demo_run()
        potx = _newtmp('stpotx-') / 'fictional_theme.potx'
        potx.write_bytes((base / 'assets' / 'sample_template.pptx').read_bytes())
        tpl = C.load_template(str(potx))
        self.assertEqual(tpl['kind'], 'pptx')
        self.assertEqual(len(tpl['layouts']), 6)
        layouts = [
            {'name': 'Title', 'type': 'title', 'placeholders': [
                {'type': 'ctrTitle', 'idx': '0', 'x': 0.6, 'y': 1.8, 'w': 12.0, 'h': 1.4},
                {'type': 'subTitle', 'idx': '1', 'x': 0.6, 'y': 3.4, 'w': 12.0, 'h': 0.9}]},
            {'name': 'Body', 'type': 'obj', 'placeholders': [
                {'type': 'title', 'idx': '0', 'x': 0.6, 'y': 0.3, 'w': 12.0, 'h': 1.0},
                {'type': 'obj', 'idx': '2', 'x': 0.6, 'y': 1.5, 'w': 12.0, 'h': 5.2}]}]
        case = {'template': {'name': 'Ph Type Template', 'slide_size': '16:9', 'layouts': layouts},
                'slides': [
                    {'role': 'title', 'title': 'Fictional Ph Type Deck', 'subtitle': 'Fictional subtitle line'},
                    {'role': 'content', 'title': 'Body Placeholder Slide',
                     'bullets': ['Fictional bullet one with 42% value.']}]}
        base2, out, res = run_case('phtype-001', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        with zipfile.ZipFile(str(out / 'deck.pptx')) as z:
            s1 = z.read('ppt/slides/slide1.xml').decode('utf8')
            s2 = z.read('ppt/slides/slide2.xml').decode('utf8')
        self.assertIn('<p:ph type="ctrTitle"/>', s1)
        self.assertIn('<p:ph type="subTitle" idx="1"/>', s1)
        self.assertIn('<p:ph type="obj" idx="2"/>', s2)
        rt = C.parse_pptx_deck(str(out / 'deck.pptx'))
        self.assertEqual(rt['slides'][0]['subtitle'], 'Fictional subtitle line')
        self.assertEqual(rt['slides'][1]['bullets'], ['Fictional bullet one with 42% value.'])

    def test_figure_region_prefers_picture_placeholder(self):
        layouts = [
            {'name': 'Title', 'type': 'title', 'placeholders': [
                {'type': 'ctrTitle', 'x': 0.6, 'y': 1.8, 'w': 12.0, 'h': 1.4},
                {'type': 'subTitle', 'x': 0.6, 'y': 3.4, 'w': 12.0, 'h': 0.9}]},
            {'name': 'Figure Layout', 'type': 'figure', 'placeholders': [
                {'type': 'title', 'x': 0.5, 'y': 0.3, 'w': 12.3, 'h': 0.9},
                {'type': 'body', 'x': 0.5, 'y': 1.4, 'w': 12.3, 'h': 4.9},
                {'type': 'pic', 'x': 0.8, 'y': 1.7, 'w': 5.2, 'h': 3.2}]}]
        png = B.make_png(600, 400, 'bars', 5)
        case = {'template': {'name': 'Figure Region Template', 'slide_size': '16:9', 'layouts': layouts},
                'slides': [
                    {'role': 'title', 'title': 'Fictional Figure Region Deck', 'subtitle': 'Picture placeholder priority'},
                    {'role': 'figure', 'title': 'Calibration Figure',
                     'figures': [{'path': 'figs/fig1.png', 'label': 'Fig. 1',
                                  'caption': 'Fictional calibration curve'}]}]}
        base, out, res = run_case('figreg-001', case, {'figs/fig1.png': png})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        fr = C.load_json(out / 'figure_report.json')
        self.assertEqual(len(fr['figures']), 1)
        render = fr['figures'][0]['render']
        self.assertGreaterEqual(render['x'], 0.79)
        self.assertGreaterEqual(render['y'], 1.69)
        self.assertLessEqual(render['x'] + render['w'], 0.8 + 5.2 + 0.01)
        self.assertLessEqual(render['y'] + render['h'], 1.7 + 3.2 + 0.01)
        lr = C.load_json(out / 'layout_report.json')
        self.assertEqual(lr['slides'][1]['layout_name'], 'Figure Layout')

    def test_pptx_deck_skips_footer_ph_and_pairs_captions(self):
        base, _ = demo_run()
        demo = C.parse_pptx_deck(str(base / 'run' / 'deck.pptx'))
        for s in demo['slides']:
            blob = ' '.join([s.get('title') or '', s.get('subtitle') or ''] + list(s.get('bullets') or []))
            self.assertNotIn('Fictional demo - slides-template', blob)

        def sp_multi(pid, name, ph, texts):
            ps = ''.join('<a:p><a:r><a:t>%s</a:t></a:r></a:p>' % t for t in texts)
            return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr/><p:nvPr>%s</p:nvPr></p:nvSpPr>'
                    '<p:spPr/><p:txBody><a:bodyPr/>%s</p:txBody></p:sp>' % (pid, name, ph, ps))

        def pic(pid, rid):
            return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="Pic%d"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                    '<p:blipFill><a:blip r:embed="%s"/></p:blipFill><p:spPr/></p:pic>' % (pid, pid, rid))

        def make_deck(shape_xml, images):
            ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                  'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                  'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
            p_rel = 'http://schemas.openxmlformats.org/package/2006/relationships'
            r_base = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
            slide = '<p:sld %s><p:cSld><p:spTree>%s</p:spTree></p:cSld></p:sld>' % (ns, shape_xml)
            prels = ('<Relationships xmlns="%s"><Relationship Id="rId1" Type="%s/slide" '
                     'Target="slides/slide1.xml"/></Relationships>' % (p_rel, r_base))
            srels = ['<Relationship Id="rId1" Type="%s/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>' % r_base]
            for i in range(len(images)):
                srels.append('<Relationship Id="rId%d" Type="%s/image" Target="../media/image%d.png"/>'
                             % (i + 2, r_base, i + 1))
            entries = {
                'ppt/presentation.xml': '<p:presentation %s><p:sldIdLst><p:sldId id="256" r:id="rId1"/>'
                                        '</p:sldIdLst></p:presentation>' % ns,
                'ppt/_rels/presentation.xml.rels': prels,
                'ppt/slides/slide1.xml': slide,
                'ppt/slides/_rels/slide1.xml.rels': '<Relationships xmlns="%s">%s</Relationships>'
                                                    % (p_rel, ''.join(srels)),
                'ppt/slideLayouts/slideLayout1.xml': '<p:sldLayout %s type="obj"><p:cSld><p:spTree/></p:cSld>'
                                                     '</p:sldLayout>' % ns,
            }
            for i, data in enumerate(images):
                entries['ppt/media/image%d.png' % (i + 1)] = data
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
                for n, d in entries.items():
                    z.writestr(n, d)
            return buf.getvalue()

        img1 = B.make_png(160, 90, 'bars', 5)
        img2 = B.make_png(160, 90, 'bars', 6)
        shapes1 = (sp_multi(2, 'Title', '<p:ph type="title"/>', ['Fictional Caption Deck'])
                   + sp_multi(3, 'Footer Placeholder', '<p:ph type="ftr"/>', ['Fictional slide footer'])
                   + sp_multi(4, 'Number Placeholder', '<p:ph type="sldNum"/>', ['7'])
                   + sp_multi(5, 'Date Placeholder', '<p:ph type="dt"/>', ['2026-01-01'])
                   + sp_multi(6, 'Body', '<p:ph type="body"/>',
                              ['Body bullet survives.', 'Fig. 7: Fictional paragraph caption that is removed.'])
                   + sp_multi(7, 'Figure Caption', '', ['Fig. 1 ' + chr(183) + ' Fictional first curve (paper.pdf#sec-2)'])
                   + sp_multi(8, 'Figure Caption', '', ['Fig. 2 ' + chr(183) + ' Fictional second curve'])
                   + pic(9, 'rId2') + pic(10, 'rId3'))
        tmp = _newtmp('stdeck-')
        p1 = tmp / 'cap_deck.pptx'
        p1.write_bytes(make_deck(shapes1, [img1, img2]))
        deck1 = C.parse_pptx_deck(str(p1))
        self.assertEqual(len(deck1['slides']), 1)
        s1 = deck1['slides'][0]
        self.assertEqual(s1['title'], 'Fictional Caption Deck')
        self.assertEqual(s1['bullets'], ['Body bullet survives.'])
        joined = ' '.join([s1['title'], s1['subtitle']] + s1['bullets'])
        self.assertNotIn('Fictional slide footer', joined)
        self.assertNotIn('2026-01-01', joined)
        self.assertEqual([f['label'] for f in s1['figures']], ['Fig. 1', 'Fig. 2'])
        self.assertEqual(s1['figures'][0]['caption'], 'Fictional first curve')
        self.assertEqual(s1['figures'][0]['source'], 'paper.pdf#sec-2')
        self.assertEqual(s1['figures'][1]['caption'], 'Fictional second curve')
        self.assertEqual(len(deck1['media']), 2)
        shapes2 = (sp_multi(2, 'Title', '<p:ph type="title"/>', ['Paragraph Caption Deck'])
                   + sp_multi(3, 'Body', '<p:ph type="body"/>',
                              ['Only bullet stays.', 'Figure 5: Fictional paragraph caption paired with the image.'])
                   + pic(4, 'rId2'))
        p2 = tmp / 'para_deck.pptx'
        p2.write_bytes(make_deck(shapes2, [img1]))
        s2 = C.parse_pptx_deck(str(p2))['slides'][0]
        self.assertEqual(s2['bullets'], ['Only bullet stays.'])
        self.assertEqual(len(s2['figures']), 1)
        self.assertEqual(s2['figures'][0]['label'], 'Fig. 5')
        self.assertEqual(s2['figures'][0]['caption'], 'Fictional paragraph caption paired with the image.')



class RoundFiveRegressionTest(unittest.TestCase):
    def test_task_constraints_ignore_incidental_slide_counts(self):
        ignored = [
            'Adapt the 7 old slides into the new template. Each of the 3 slides with figures must keep captions.',
            'The source material includes a 3-page excerpt and 2 tables.',
            'The starting deck has 6 slides.',
            'The starting deck contains 5 slides; preserve every figure. Do not add more than 2 slides.',
            'The starting deck of 6 slides should be adapted.',
            'The existing 6-slide deck must be adapted.',
            'The template contains at most 3 slide layouts and 2 slide masters.',
            'Create a deck with 6 slide layouts.',
            'You may add up to 3 slides.',
            'You can remove at most 2 slides.',
        ]
        for text in ignored:
            self.assertEqual(S._task_constraints(text), {}, text)
        self.assertEqual(S._task_constraints('The starting deck has 6 slides. Keep the deck at 8 slides.'),
                         {'slide_count': 8})
        self.assertEqual(S._task_constraints('Trim the 7 old slides to 5 slides.'), {'slide_count': 5})
        self.assertEqual(S._task_constraints('Create a 10-slide deck for the seminar.'), {'slide_count': 10})
        self.assertEqual(S._task_constraints('Slide count: 9'), {'slide_count': 9})
        self.assertEqual(S._task_constraints('Audience = fictional workshop attendees.'),
                         {'audience': 'fictional workshop attendees'})

    def test_task_md_incidental_mentions_do_not_truncate_source_deck(self):
        base, _ = demo_run()
        files = {'layout_template.pptx': (base / 'assets' / 'sample_template.pptx').read_bytes(),
                 'starting_deck.pptx': (base / 'run' / 'deck.pptx').read_bytes(),
                 'paper.md': D.SAMPLE_PAPER,
                 'task.md': ('The source material includes a 3-page excerpt and 2 tables.\n'
                             'The starting deck has 7 slides; each of the 3 slides with figures must keep captions.\n'
                             'Audience: fictional lab seminar.\nFooter: Fictional round five footer\n')}
        _, out, res = run_case('task-incidental', {}, files)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(sorted(res['parsed_task_constraints']), ['audience', 'footer_text'])
        self.assertEqual(res['parsed_task_constraints']['audience'], 'fictional lab seminar')
        self.assertEqual(res['metrics']['slides'], 7)
        lr = C.load_json(out / 'layout_report.json')
        self.assertEqual(lr['dropped_slides'], [])
        with zipfile.ZipFile(str(out / 'deck.pptx')) as z:
            self.assertIn('Fictional round five footer', z.read('ppt/slides/slide2.xml').decode('utf8'))

    def test_bold_sixteen_point_claim_uses_large_text_contrast(self):
        self.assertGreaterEqual(F.contrast_ratio('3B82F6', 'FFFFFF'), 3.0)
        self.assertLess(F.contrast_ratio('3B82F6', 'FFFFFF'), 4.5)
        tpl = {'name': 'Accent Contrast', 'slide_size': '16:9',
               'theme': {'colors': {'dk1': '1F2933', 'lt1': 'FFFFFF', 'accent1': '3B82F6'}},
               'layouts': SIMPLE_LAYOUTS}
        claim = ('Fictional measurements confirm that the treated batch keeps a stable output while the control '
                 'batch loses most of its initial efficiency during the long damp heat test.') * 2
        case = {'template': tpl, 'constraints': {'slide_count': 3}, 'footer_text': 'Accent contrast footer',
                'slides': [{'role': 'title', 'title': 'Accent Contrast Deck'},
                           {'role': 'content', 'title': 'Results', 'claim': claim,
                            'bullets': ['First fictional finding.', 'Second fictional finding.']}]}
        base, out, res = run_case('accent-bold', case)
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['color_plan']['accent'], '3B82F6')
        self.assertEqual(res['metrics']['contrast_violations'], 0)
        lr = C.load_json(out / 'layout_report.json')
        self.assertEqual(lr['slides'][1]['claim_pt'], 16)

    def test_paper_table_references_are_filtered_or_sanitized(self):
        paper = ('# Fictional Table Reference Paper\n\n## Abstract\n'
                 'We report a fictional coating that keeps 90 percent of its initial output after 800 hours of damp heat.\n'
                 'Table 1 summarizes the fictional stability metrics for the treated and control batches.\n\n'
                 '## Results\nThe treated fictional batches kept 90 percent output while control batches dropped below 40 percent.\n'
                 'Figure 1 shows the fictional retention curves for both batches.\n\n'
                 '## Methods\nAll fictional films were annealed at 95 degrees Celsius for 12 minutes in a dry glovebox.\n\n'
                 '## Conclusion\nThe fictional coating combines slow degradation with simple processing.\n')
        case = {'paper': 'paper.md', 'constraints': {'slide_count': 8}, 'footer_text': 'Fictional table refs'}
        base, out, res = run_case('table-ref', case, {'paper.md': paper})
        self.assertEqual(res['status'], 'complete')
        self.assertEqual(res['verification']['passed'], 16)
        self.assertEqual(res['metrics']['slides'], 8)
        fr = C.load_json(out / 'figure_report.json')
        self.assertEqual(fr['dangling_refs'], [])
        ol = C.load_json(out / 'outline.json')
        text = ' '.join((s.get('title') or '') + ' ' + ' '.join(s.get('bullets') or []) for s in ol['slides'])
        self.assertNotIn('Table 1', text)
        self.assertIn('The study summarizes', text)

    def test_content_types_cover_media_and_unknown_extensions(self):
        xml = B.content_types({'ppt/slides/slide1.xml': b'', 'ppt/media/clip.mp3': b'',
                               'ppt/media/odd.xyz': b'', 'ppt/media/frame.bin': b''})
        self.assertIn('<Default Extension="mp3" ContentType="audio/mpeg"/>', xml)
        self.assertIn('<Default Extension="bin" ContentType="application/octet-stream"/>', xml)
        self.assertIn('<Default Extension="xyz" ContentType="application/octet-stream"/>', xml)
