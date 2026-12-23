'''Unit tests for the graphics-curve skill (Python standard library only).

Run from the repository root:
    python -B -m unittest discover -s tests -p test_graphics_curve_skill.py -v
'''
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(ROOT, 'skills', 'graphics-curve')
SCRIPTS = os.path.join(SKILL_DIR, 'scripts')
ASSETS = os.path.join(SKILL_DIR, 'assets')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import curvelib
import digitize
import imgio
import synthviz

PNG_SIG = bytes([137, 80, 78, 71, 13, 10, 26, 10])


def png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


def make_png(w, h, bit_depth, color_type, raw_rows, palette=None, trns=None):
    ihdr = struct.pack('>IIBBBBB', w, h, bit_depth, color_type, 0, 0, 0)
    out = PNG_SIG + png_chunk(b'IHDR', ihdr)
    if palette is not None:
        out += png_chunk(b'PLTE', palette)
    if trns is not None:
        out += png_chunk(b'tRNS', trns)
    raw = b''.join(bytes([0]) + r for r in raw_rows)
    out += png_chunk(b'IDAT', zlib.compress(raw))
    out += png_chunk(b'IEND', b'')
    return out


def tiny_gray_jpeg(level):
    '''Build a minimal baseline 8x8 grey JPEG holding a single DC-only block.'''
    dc = 8 * (int(level) - 128)
    if dc == 0:
        cat = 0
        val = ''
    else:
        cat = abs(dc).bit_length()
        v = dc if dc > 0 else dc + (1 << cat) - 1
        val = format(v, '0%db' % cat)
    bits = ('0' if cat == 0 else '1') + val + '0'
    while len(bits) % 8:
        bits += '1'
    data = bytearray()
    for i in range(0, len(bits), 8):
        by = int(bits[i:i + 8], 2)
        data.append(by)
        if by == 0xFF:
            data.append(0)

    def seg(marker, payload):
        return bytes([0xFF, marker]) + struct.pack('>H', len(payload) + 2) + payload

    out = bytearray([0xFF, 0xD8])
    out += seg(0xDB, bytes([0] + [1] * 64))
    out += seg(0xC0, struct.pack('>BHHB', 8, 8, 8, 1) + bytes([1, 0x11, 0]))
    out += seg(0xC4, bytes([0x00, 2] + [0] * 15 + [0x00, 10]))
    out += seg(0xC4, bytes([0x10, 1] + [0] * 15 + [0x00]))
    out += seg(0xDA, bytes([1, 1, 0x00, 0, 63, 0]))
    out += bytes(data)
    out += bytes([0xFF, 0xD9])
    return bytes(out)


class TestImageIO(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='gc-img-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_png_roundtrip_rgb(self):
        cv = synthviz.Canvas(16, 12, (10, 20, 30))
        cv.fill_rect(2, 2, 6, 6, (200, 30, 40))
        data = synthviz.encode_png(16, 12, cv.buf)
        w, h, rgb = imgio.decode_png(data)
        self.assertEqual((w, h), (16, 12))
        self.assertEqual(tuple(rgb[0:3]), (10, 20, 30))
        j = 3 * (3 * w + 3)
        self.assertEqual(tuple(rgb[j:j + 3]), (200, 30, 40))
        path = os.path.join(self.tmp, 'a.png')
        with open(path, 'wb') as fh:
            fh.write(data)
        w2, h2, rgb2 = imgio.load_image(path, prefer_pil=False)
        self.assertEqual((w2, h2), (16, 12))
        self.assertEqual(bytes(rgb2), bytes(rgb))

    def test_png_gray_palette_rgba_16bit(self):
        g = make_png(4, 2, 8, 0, [bytes([0, 128, 255, 77]), bytes([10, 20, 30, 40])])
        w, h, rgb = imgio.decode_png(g)
        self.assertEqual((w, h), (4, 2))
        self.assertEqual(tuple(rgb[0:3]), (0, 0, 0))
        self.assertEqual(tuple(rgb[3:6]), (128, 128, 128))
        self.assertEqual(tuple(rgb[6:9]), (255, 255, 255))
        self.assertEqual(tuple(rgb[15:18]), (20, 20, 20))
        pal = make_png(2, 1, 8, 3, [bytes([0, 1])], palette=bytes([255, 0, 0, 0, 255, 0]))
        w, h, rgb = imgio.decode_png(pal)
        self.assertEqual(tuple(rgb[0:3]), (255, 0, 0))
        self.assertEqual(tuple(rgb[3:6]), (0, 255, 0))
        rgba = make_png(1, 1, 8, 6, [bytes([255, 0, 0, 128])])
        w, h, rgb = imgio.decode_png(rgba)
        self.assertEqual(rgb[0], 255)
        self.assertTrue(126 <= rgb[1] <= 129)
        g16 = make_png(1, 1, 16, 0, [bytes([128, 0])])
        w, h, rgb = imgio.decode_png(g16)
        self.assertTrue(125 <= rgb[0] <= 130)
        self.assertEqual(rgb[0], rgb[1])
        self.assertEqual(rgb[1], rgb[2])

    def test_jpeg_baseline_dc_only(self):
        for level in (128, 200, 56):
            data = tiny_gray_jpeg(level)
            w, h, rgb = imgio.decode_jpeg(data)
            self.assertEqual((w, h), (8, 8))
            for j in range(0, 3 * w * h, 3):
                for c in range(3):
                    self.assertLessEqual(abs(rgb[j + c] - level), 1)

    def test_jpeg_progressive_and_garbage_rejected(self):
        prog = tiny_gray_jpeg(128).replace(bytes([0xFF, 0xC0]), bytes([0xFF, 0xC2]), 1)
        with self.assertRaises(imgio.ImageError) as ctx:
            imgio.decode_jpeg(prog)
        self.assertIn('progressive', str(ctx.exception).lower())
        with self.assertRaises(imgio.ImageError):
            imgio.decode_jpeg(b'not a jpeg at all')
        with self.assertRaises(imgio.ImageError):
            imgio.decode_jpeg(b'')
        with self.assertRaises(imgio.ImageError):
            imgio.decode_png(PNG_SIG + b'junk')

    def test_load_image_dispatch(self):
        jp = os.path.join(self.tmp, 'tiny.jpg')
        with open(jp, 'wb') as fh:
            fh.write(tiny_gray_jpeg(200))
        w, h, rgb = imgio.load_image(jp, prefer_pil=False)
        self.assertEqual((w, h), (8, 8))
        self.assertLessEqual(abs(rgb[0] - 200), 1)
        with self.assertRaises(imgio.ImageError):
            imgio.load_image(os.path.join(self.tmp, 'missing.png'), prefer_pil=False)
        junk = os.path.join(self.tmp, 'junk.bin')
        with open(junk, 'wb') as fh:
            fh.write(b'GIF89a-bogus')
        with self.assertRaises(imgio.ImageError):
            imgio.load_image(junk, prefer_pil=False)


class TestMetaParsing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = curvelib._load_json(os.path.join(ASSETS, 'demo_specs.json'))['cases']

    def test_parse_color_variants(self):
        pc = curvelib.parse_color
        self.assertEqual(pc('#1f77b4'), (31, 119, 180))
        self.assertEqual(pc('1F77B4'), (31, 119, 180))
        self.assertEqual(pc('#f00'), (255, 0, 0))
        self.assertEqual(pc('tab:blue'), (31, 119, 180))
        self.assertEqual(pc('c1'), (255, 127, 14))
        self.assertEqual(pc('rgb(10, 20, 30)'), (10, 20, 30))
        self.assertEqual(pc('rgba(255, 0, 0, 1)'), (255, 0, 0))
        self.assertEqual(pc([0.5, 0.0, 1.0]), (128, 0, 255))
        self.assertEqual(pc([10, 20, 30]), (10, 20, 30))
        self.assertEqual(pc({'r': 1, 'g': 2, 'b': 3}), (1, 2, 3))
        self.assertEqual(pc({'hex': '#010203'}), (1, 2, 3))
        self.assertEqual(pc('\u7ea2\u8272'), (255, 0, 0))
        self.assertEqual(pc('0x112233'), (17, 34, 51))
        self.assertIsNone(pc('definitely-not-a-color'))
        self.assertIsNone(pc(None))

    def test_parse_number_variants(self):
        pn = curvelib.parse_number
        self.assertAlmostEqual(pn('0.5'), 0.5)
        self.assertAlmostEqual(pn('1,200'), 1200.0)
        self.assertAlmostEqual(pn('\u22125'), -5.0)
        self.assertAlmostEqual(pn('50%'), 50.0)
        self.assertAlmostEqual(pn('10^2'), 100.0)
        self.assertAlmostEqual(pn('2*10^3'), 2000.0)
        self.assertAlmostEqual(pn('2\u00d710\u00b3'), 2000.0)
        self.assertAlmostEqual(pn('1.5e-5'), 1.5e-5)
        self.assertAlmostEqual(pn(7), 7.0)
        self.assertIsNone(pn(True))
        self.assertIsNone(pn('abc'))
        self.assertIsNone(pn(float('nan')))

    def test_classify_scale_tokens(self):
        cs = curvelib.classify_scale
        self.assertEqual(cs('log'), 'log')
        self.assertEqual(cs('\u5bf9\u6570'), 'log')
        self.assertEqual(cs('Logarithmic'), 'log')
        self.assertEqual(cs({'log': True}), 'log')
        self.assertEqual(cs(True), 'log')
        self.assertEqual(cs('linear'), 'linear')
        self.assertEqual(cs(None, '', fallback='linear'), 'linear')
        self.assertEqual(cs('\u9ad8\u5ea6\u6bd4\u4f8b', '', is_y=True), 'height_ratio')
        self.assertEqual(cs('height_ratio', '', is_y=True), 'height_ratio')
        self.assertEqual(cs('percent', '', is_y=True), 'height_ratio')
        self.assertEqual(cs(None, 'Recovery ratio of maximum', is_y=True), 'height_ratio')
        self.assertEqual(cs('\u9ad8\u5ea6\u6bd4\u4f8b', '', is_y=False), 'linear')

    def test_parse_meta_english(self):
        meta = synthviz.make_meta(self.specs[0])
        spec = curvelib.parse_meta(meta)
        self.assertEqual(spec['case_id'], 'demo-logline')
        self.assertEqual(spec['title'], 'SYNTHETIC DECAY')
        self.assertEqual(spec['x']['values'], [0.0, 2.0, 4.0, 6.0, 8.0, 10.0])
        self.assertEqual(spec['x']['scale'], 'linear')
        self.assertEqual(spec['y']['scale'], 'log')
        self.assertEqual(spec['y']['values'], [0.1, 1.0, 10.0, 100.0])
        self.assertEqual([s['name'] for s in spec['series']], ['Control', 'Catalyst'])
        self.assertEqual(spec['series'][0]['color'], (31, 119, 180))
        self.assertEqual(spec['series'][1]['color'], (214, 39, 40))
        self.assertEqual([s['kind'] for s in spec['series']], ['line', 'line'])

    def test_parse_meta_chinese(self):
        meta = synthviz.make_meta(self.specs[2])
        spec = curvelib.parse_meta(meta)
        self.assertEqual(spec['case_id'], 'demo-bars')
        self.assertEqual(spec['x']['values'], [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])
        self.assertEqual(spec['y']['scale'], 'height_ratio')
        self.assertTrue(spec['y']['percent'])
        self.assertEqual(spec['y']['factor'], 100.0)
        self.assertEqual(spec['y']['values'], [])
        self.assertEqual([s['name'] for s in spec['series']], ['Yield-A', 'Yield-B'])
        self.assertEqual([s['kind'] for s in spec['series']], ['bar', 'bar'])
        self.assertEqual(spec['series'][1]['color'], (148, 103, 189))

    def test_parse_meta_aliases_lenient(self):
        meta = {
            'title': 'Alias Test',
            'xAxis': {'label': 'X', 'type': 'linear',
                      'ticks': [{'value': 0, 'label': '0', 'px': 50}, {'value': 10, 'label': '10', 'px': 250}]},
            'yAxis': {'label': 'Y', 'type': '\u5bf9\u6570', 'ticks': [0.1, 1, 10]},
            'seriesInfo': [{'name': 'S1', 'colour': 'rgb(0, 128, 255)'}, ['S2', '#ff0000']],
        }
        spec = curvelib.parse_meta(meta)
        self.assertEqual(spec['x']['values'], [0.0, 10.0])
        self.assertEqual(spec['x']['tick_px'], [50.0, 250.0])
        self.assertEqual(spec['x']['labels'], ['0', '10'])
        self.assertEqual(spec['y']['scale'], 'log')
        self.assertEqual(spec['y']['values'], [0.1, 1.0, 10.0])
        self.assertEqual([s['name'] for s in spec['series']], ['S1', 'S2'])
        self.assertEqual(spec['series'][0]['color'], (0, 128, 255))
        self.assertEqual(spec['series'][1]['color'], (255, 0, 0))

    def test_parse_plot_box_forms_and_override(self):
        self.assertEqual(curvelib.parse_plot_box({'plot_box': [100, 50, 500, 350]}, 600, 400), [100, 50, 500, 350])
        frac = curvelib.parse_plot_box({'plot_box': [0.1, 0.1, 0.9, 0.9]}, 600, 400)
        for got, want in zip(frac, [60.0, 40.0, 540.0, 360.0]):
            self.assertAlmostEqual(got, want, places=6)
        area = curvelib.parse_plot_box({'plotArea': {'left': 80, 'top': 40, 'width': 400, 'height': 300}}, 600, 400)
        self.assertEqual(area, [80.0, 40.0, 480.0, 340.0])
        self.assertIsNone(curvelib.parse_plot_box({'plot_box': [0, 0, 2, 2]}, 600, 400))
        self.assertIsNone(curvelib.parse_plot_box({}, 600, 400))
        base = {'x_axis': {'ticks': [0, 1, 2], 'scale': 'linear'},
                'series': [{'name': 'A', 'color': '#ff0000', 'type': 'line'}]}
        over = curvelib.apply_override(base, {'x': {'ticks': [0, 5, 10], 'tick_labels': ['a', 'b', 'c']},
                                              'plot_box': [10, 20, 110, 120],
                                              'series': {'A': {'color': '#00ff00'}}})
        spec = curvelib.parse_meta(over)
        self.assertEqual(spec['x']['values'], [0.0, 5.0, 10.0])
        self.assertEqual(spec['x']['labels'], ['a', 'b', 'c'])
        self.assertEqual(spec['series'][0]['color'], (0, 255, 0))
        self.assertEqual(curvelib.parse_plot_box(over, 200, 200), [10, 20, 110, 120])

    def test_axes_list_string_ticks_and_pool(self):
        meta = {
            'case_id': 'variant-1', 'title': 'Variant', 'chart_type': 'bar',
            'axes': [
                {'name': 'x', 'scale': 'linear', 'ticks': '0, 1, 2, 3',
                 'tick_labels': ['A', 'B', 'C', 'D']},
                {'name': 'y', 'transform': 'log2', 'range': '0.25 to 16',
                 'ticks': {'values': [0.25, 1, 4, 16], 'labels': ['0.25', '1', '4', '16']}},
            ],
            'colors': ['#1f77b4', '#d62728'],
            'series': [{'name': 'S1'}, {'name': 'S2'}],
        }
        spec = curvelib.parse_meta(meta)
        self.assertEqual(spec['x']['values'], [0.0, 1.0, 2.0, 3.0])
        self.assertEqual(spec['x']['labels'], ['A', 'B', 'C', 'D'])
        self.assertEqual(spec['y']['scale'], 'log2')
        self.assertEqual(spec['y']['values'], [0.25, 1.0, 4.0, 16.0])
        self.assertEqual(spec['y']['vmin'], 0.25)
        self.assertEqual(spec['y']['vmax'], 16.0)
        self.assertEqual([s['color'] for s in spec['series']], [(31, 119, 180), (214, 39, 40)])
        self.assertEqual([s['kind'] for s in spec['series']], ['bar', 'bar'])

    def test_categorical_ordinal_and_scale_aliases(self):
        cs = curvelib.classify_scale
        self.assertEqual(cs('log2'), 'log2')
        self.assertEqual(cs('Log2'), 'log2')
        self.assertEqual(cs({'transform': 'log2'}), 'log2')
        self.assertEqual(cs('ln'), 'ln')
        self.assertEqual(cs('natural log'), 'ln')
        self.assertEqual(cs('自然对数'), 'ln')
        self.assertEqual(cs({'transform': 'ln'}, '', is_y=True), 'ln')
        self.assertEqual(cs(None, '以2为底的对数', is_y=True), 'log2')
        self.assertEqual(cs('normal'), 'linear')
        self.assertEqual(cs('normal', '', is_y=True), 'linear')
        meta = {'x_axis': {'ticks': ['Jan', 'Feb', 'Mar']},
                'y_axis': {'range': '0-10', 'scale': 'normal'},
                'series': [{'name': 'S', 'color': '#123456', 'type': 'line'}]}
        spec = curvelib.parse_meta(meta)
        self.assertEqual(spec['x']['values'], [0.0, 1.0, 2.0])
        self.assertEqual(spec['x']['labels'], ['Jan', 'Feb', 'Mar'])
        self.assertIn('categorical', spec['x']['note'])
        self.assertEqual(spec['y']['scale'], 'linear')
        self.assertEqual((spec['y']['vmin'], spec['y']['vmax']), (0.0, 10.0))
        self.assertEqual(spec['series'][0]['kind'], 'line')

    def test_axes_dict_palette_and_range_dict(self):
        meta = {
            'axes': {'x': {'scale': 'linear', 'ticks': [0, 10]},
                     'y': {'scale': 'height_ratio', 'percent': True,
                           'range': {'min': 0, 'max': 100}}},
            'palette': {'A': '#00ff00'},
            'series': [{'name': 'A'}, {'name': 'B', 'color': '#0000ff', 'type': 'bar'}],
        }
        spec = curvelib.parse_meta(meta)
        self.assertEqual(spec['x']['values'], [0.0, 10.0])
        self.assertEqual(spec['y']['scale'], 'height_ratio')
        self.assertEqual((spec['y']['vmin'], spec['y']['vmax']), (0.0, 100.0))
        self.assertTrue(spec['y']['percent'])
        self.assertEqual(spec['series'][0]['color'], (0, 255, 0))
        self.assertEqual(spec['series'][1]['color'], (0, 0, 255))
        self.assertEqual([s['kind'] for s in spec['series']], ['line', 'bar'])


class TestCalibration(unittest.TestCase):
    FRAME = {'top': 40.0, 'bottom': 340.0, 'left': 50.0, 'right': 450.0,
             'has_top': True, 'has_right': True, 'mode': 'box'}

    def _axis(self, scale='linear', values=None, labels=None, tick_px=None, vmin=None, vmax=None,
              percent=False, factor=1.0):
        return {'scale': scale, 'values': list(values or []), 'labels': labels, 'tick_px': tick_px,
                'vmin': vmin, 'vmax': vmax, 'percent': percent, 'factor': factor}

    def test_fit_detected_ticks_linear_and_subset(self):
        axis = self._axis(values=[0, 2, 4, 6, 8])
        warns = []
        det = [52.0, 152.0, 252.0, 352.0, 452.0]
        cal = curvelib.fit_calibration(axis, det, self.FRAME, False, warns, 'x')
        self.assertEqual(cal['method'], 'detected_ticks')
        self.assertEqual(cal['n_ticks'], 5)
        self.assertLess(cal['resid_px'], 1e-6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 52.0), 0.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 252.0), 4.0, places=6)
        self.assertAlmostEqual(curvelib.cal_val_to_px(cal, 6.0), 352.0, places=6)
        self.assertEqual(warns, [])
        det2 = [52.0, 102.0, 152.0, 202.0, 252.0, 302.0, 352.0, 402.0, 452.0]
        cal2 = curvelib.fit_calibration(axis, det2, self.FRAME, False, warns, 'x')
        self.assertEqual(cal2['method'], 'detected_ticks')
        self.assertEqual(cal2['n_ticks'], 5)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal2, 152.0), 2.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal2, 452.0), 8.0, places=6)

    def test_fit_log_and_meta_tick_px(self):
        axis = self._axis(scale='log', values=[0.1, 1, 10, 100])
        warns = []
        det = [400.0, 300.0, 200.0, 100.0]
        cal = curvelib.fit_calibration(axis, det, self.FRAME, True, warns, 'y')
        self.assertEqual(cal['method'], 'detected_ticks')
        self.assertEqual(cal['transform'], 'log')
        self.assertEqual(cal['n_ticks'], 4)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 250.0), 10.0 ** 0.5, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 100.0), 100.0, places=6)
        self.assertAlmostEqual(curvelib.cal_val_to_px(cal, 1.0), 300.0, places=6)
        axis2 = self._axis(scale='log', values=[0.1, 1, 10, 100], tick_px=[400.0, 300.0, 200.0, 100.0])
        cal2 = curvelib.fit_calibration(axis2, [], self.FRAME, True, [], 'y')
        self.assertEqual(cal2['method'], 'meta_tick_px')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal2, 250.0), 10.0 ** 0.5, places=6)

    def test_height_ratio_frame_range_and_fallback(self):
        warns = []
        axis = self._axis(scale='height_ratio', percent=True, factor=100.0)
        cal = curvelib.fit_calibration(axis, [], self.FRAME, True, warns, 'y')
        self.assertEqual(cal['method'], 'frame_height_ratio')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 340.0), 0.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 40.0), 100.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 190.0), 50.0, places=6)
        self.assertTrue(warns)
        warns3 = []
        cal3 = curvelib.fit_calibration(self._axis(vmin=10.0, vmax=30.0), [], self.FRAME, True, warns3, 'y')
        self.assertEqual(cal3['method'], 'frame_range')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal3, 340.0), 10.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal3, 40.0), 30.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal3, 190.0), 20.0, places=6)
        warns2 = []
        empty_frame = {'top': None, 'bottom': None, 'left': None, 'right': None}
        cal2 = curvelib.fit_calibration(self._axis(), [], empty_frame, True, warns2, 'y',
                                        low_px=340.0, high_px=40.0)
        self.assertEqual(cal2['method'], 'fallback_normalized')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal2, 340.0), 0.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal2, 40.0), 1.0, places=6)
        self.assertEqual(len(warns2), 1)

    def test_log2_ln_and_height_ratio_range(self):
        warns = []
        axis = self._axis(scale='log2', values=[1, 2, 4, 8])
        cal = curvelib.fit_calibration(axis, [400.0, 300.0, 200.0, 100.0], self.FRAME, True, warns, 'y')
        self.assertEqual(cal['transform'], 'log2')
        self.assertEqual(cal['method'], 'detected_ticks')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 250.0), 2.0 ** 1.5, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal, 100.0), 8.0, places=6)
        axis_ln = self._axis(scale='ln', values=[1.0, 2.718281828459045, 7.38905609893065])
        cal_ln = curvelib.fit_calibration(axis_ln, [300.0, 200.0, 100.0], self.FRAME, True, [], 'y')
        self.assertEqual(cal_ln['transform'], 'ln')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal_ln, 200.0), 2.718281828459045, places=5)
        warns2 = []
        hr_axis = self._axis(scale='height_ratio', percent=True, factor=100.0, vmin=0.0, vmax=100.0)
        cal_hr = curvelib.fit_calibration(hr_axis, [], self.FRAME, True, warns2, 'y')
        self.assertEqual(cal_hr['method'], 'frame_height_ratio')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal_hr, 340.0), 0.0, places=6)
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal_hr, 40.0), 100.0, places=6)
        marks = curvelib._axis_tick_marks(cal_hr, hr_axis, 340.0, 40.0)
        labels = [lab for _, lab in marks]
        self.assertTrue(any(lab.endswith('%') for lab in labels))
        self.assertIn('100%', labels)
        self.assertEqual(cal_hr.get('ticks_px'), [])
        warns3 = []
        hr_frac = self._axis(scale='height_ratio', percent=False, factor=1.0, vmin=0.0, vmax=1.0)
        cal_hr2 = curvelib.fit_calibration(hr_frac, [], self.FRAME, True, warns3, 'y')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal_hr2, 40.0), 1.0, places=6)
        warns4 = []
        hr_pct_one = self._axis(scale='height_ratio', percent=True, factor=100.0, vmin=0.0, vmax=1.0)
        cal_hr3 = curvelib.fit_calibration(hr_pct_one, [], self.FRAME, True, warns4, 'y')
        self.assertAlmostEqual(curvelib.cal_px_to_val(cal_hr3, 40.0), 100.0, places=6)


class TestDemoEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='gc-e2e-')
        specs = curvelib._load_json(os.path.join(ASSETS, 'demo_specs.json'))['cases']
        cls.cases = {}
        for spec in specs:
            name = spec['name']
            d = os.path.join(cls.tmp, name)
            os.makedirs(d)
            png = os.path.join(d, name + '.png')
            truth = synthviz.render_chart(spec, png)
            meta = synthviz.make_meta(spec)
            mp = os.path.join(d, 'meta.json')
            with open(mp, 'w', encoding='utf-8') as fh:
                json.dump(meta, fh, ensure_ascii=False)
            out = os.path.join(d, 'out')
            rc = curvelib.run_pipeline(png, mp, out, quiet=True)
            cls.cases[name] = {'dir': d, 'png': png, 'meta_path': mp, 'meta': meta, 'out': out,
                               'rc': rc, 'truth': truth, 'spec': spec}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _result(self, name):
        return curvelib._load_json(os.path.join(self.cases[name]['out'], 'result.json'))

    def _metrics(self, name):
        c = self.cases[name]
        rows = digitize._read_rows(os.path.join(c['out'], 'data.csv'))
        tx, ty = digitize._normalizers_from_truth(c['truth'])
        return digitize._case_metrics(c['truth'], rows, tx, ty), rows

    def test_logline_accuracy_and_svg(self):
        c = self.cases['logline']
        self.assertEqual(c['rc'], 0)
        res = self._result('logline')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['case_id'], 'demo-logline')
        self.assertEqual(res['axes']['y']['method'], 'detected_ticks')
        self.assertEqual(res['axes']['y']['transform'], 'log')
        self.assertTrue(res['verification']['ok'])
        self.assertLess(res['verification']['max_px_deviation'], 0.05)
        m, rows = self._metrics('logline')
        self.assertLess(m['max_err_pct'], 1.0)
        self.assertEqual(m['coverage_pct'], 100.0)
        self.assertEqual(m['outlier_pct'], 0.0)
        for s in c['truth']['series']:
            self.assertGreater(len(rows[s['name']]), 400)
        with open(os.path.join(c['out'], 'figure.svg'), encoding='utf-8') as fh:
            svg = fh.read()
        self.assertNotIn('<image', svg)
        self.assertNotIn('base64', svg.lower())
        self.assertIn('data-line', svg)
        self.assertIn('class="chart-title"', svg)
        self.assertIn('SYNTHETIC DECAY', svg)
        self.assertIn('Time (s)', svg)

    def test_linear2_legend_filter_and_alpha(self):
        c = self.cases['linear2']
        self.assertEqual(c['rc'], 0)
        res = self._result('linear2')
        self.assertEqual(res['status'], 'completed')
        self.assertTrue(res['verification']['ok'])
        m, rows = self._metrics('linear2')
        self.assertLess(m['max_err_pct'], 1.0)
        self.assertEqual(m['coverage_pct'], 100.0)
        self.assertEqual(m['outlier_pct'], 0.0)
        notes = ' '.join(res.get('notes') or [])
        self.assertIn('丢弃', notes)
        for s in c['truth']['series']:
            xs = [p[0] for p in rows[s['name']]]
            self.assertGreater(min(xs), -0.5)
            self.assertLess(max(xs), 12.5)

    def test_bars_height_ratio_and_snap(self):
        c = self.cases['bars']
        self.assertEqual(c['rc'], 0)
        res = self._result('bars')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['axes']['y']['method'], 'frame_height_ratio')
        self.assertTrue(res['verification']['ok'])
        m, rows = self._metrics('bars')
        self.assertLess(m['max_err_pct'], 0.6)
        self.assertEqual(m['outlier_pct'], 0.0)
        for name in ('Yield-A', 'Yield-B'):
            self.assertEqual(len(rows[name]), 6)
            self.assertEqual([round(p[0], 6) for p in rows[name]], [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        ys_true = [p[1] for p in c['truth']['series'][0]['points']]
        for got, want in zip([p[1] for p in rows['Yield-A']], ys_true):
            self.assertLess(abs(got - want), 1.0)
        with open(os.path.join(c['out'], 'figure.svg'), encoding='utf-8') as fh:
            svg = fh.read()
        self.assertEqual(svg.count('class="data-bar"'), 12)

    def test_determinism_bytes(self):
        c = self.cases['linear2']
        out2 = os.path.join(self.tmp, 'det2')
        rc = curvelib.run_pipeline(c['png'], c['meta_path'], out2, quiet=True)
        self.assertEqual(rc, 0)
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            with open(os.path.join(c['out'], fn), 'rb') as fh:
                a = fh.read()
            with open(os.path.join(out2, fn), 'rb') as fh:
                b = fh.read()
            self.assertEqual(a, b, fn)

    def test_verify_detects_tampering(self):
        src = self.cases['logline']['out']
        bad = os.path.join(self.tmp, 'tamper')
        shutil.copytree(src, bad)
        self.assertTrue(curvelib.verify_directory(bad)['ok'])
        csvp = os.path.join(bad, 'data.csv')
        with open(csvp, encoding='utf-8') as fh:
            lines = fh.read().splitlines()
        parts = lines[5].split(',')
        parts[2] = repr(float(parts[2]) * 1.5 + 1.0)
        lines[5] = ','.join(parts)
        with open(csvp, 'w', encoding='utf-8', newline='') as fh:
            fh.write('\n'.join(lines) + '\n')
        info2 = curvelib.verify_directory(bad)
        self.assertFalse(info2['ok'])
        self.assertTrue(any('deviates' in t for t in info2['issues']))
        svgp = os.path.join(bad, 'figure.svg')
        with open(svgp, encoding='utf-8') as fh:
            s = fh.read()
        s = s.replace('</svg>', '<image href="data:image/png;base64,AAAA" width="4" height="4"/></svg>')
        with open(svgp, 'w', encoding='utf-8', newline='') as fh:
            fh.write(s)
        info3 = curvelib.verify_directory(bad)
        self.assertFalse(info3['ok'])
        self.assertIn('image', ' '.join(info3['issues']))

    def test_contract_case_id_and_override(self):
        c = self.cases['linear2']
        case_path = os.path.join(self.tmp, 'case.json')
        with open(case_path, 'w', encoding='utf-8') as fh:
            json.dump({'case_id': 'demo-case-777',
                       'output_contract': {'required': ['case_id', 'status', 'summary', 'series',
                                                        'artifacts', 'verification']}}, fh)
        ov_path = os.path.join(self.tmp, 'override.json')
        with open(ov_path, 'w', encoding='utf-8') as fh:
            json.dump({'plot_box': [78, 48, 570, 362],
                       'x': {'ticks': [0, 4, 8, 12], 'tick_labels': ['0', '4', '8', '12']}}, fh)
        out = os.path.join(self.tmp, 'contract')
        rc = curvelib.run_pipeline(c['png'], c['meta_path'], out, case_path=case_path,
                                   override_path=ov_path, quiet=True)
        self.assertEqual(rc, 0)
        res = curvelib._load_json(os.path.join(out, 'result.json'))
        self.assertEqual(res['case_id'], 'demo-case-777')
        self.assertEqual(res['contract_required_fields'],
                         ['case_id', 'status', 'summary', 'series', 'artifacts', 'verification'])
        self.assertEqual(res['contract_missing_fields'], [])
        self.assertEqual(res['axes']['x']['tick_values'], [0.0, 4.0, 8.0, 12.0])
        self.assertEqual(res['axes']['y']['tick_values'], [100.0, 80.0, 60.0, 40.0, 20.0, 0.0])
        self.assertTrue(res['verification']['ok'])

    def test_blank_image_graceful(self):
        png = os.path.join(self.tmp, 'blank.png')
        cv = synthviz.Canvas(200, 150, (255, 255, 255))
        with open(png, 'wb') as fh:
            fh.write(synthviz.encode_png(200, 150, cv.buf))
        mp = os.path.join(self.tmp, 'blank_meta.json')
        with open(mp, 'w', encoding='utf-8') as fh:
            json.dump({'case_id': 'blank-case', 'title': 'Blank',
                       'x_axis': {'ticks': [0, 1, 2], 'scale': 'linear'},
                       'y_axis': {'ticks': [0, 10], 'scale': 'linear'},
                       'series': [{'name': 'S', 'color': '#1f77b4', 'type': 'line'}]}, fh)
        out = os.path.join(self.tmp, 'blank_out')
        rc = curvelib.run_pipeline(png, mp, out, quiet=True)
        self.assertEqual(rc, 0)
        res = curvelib._load_json(os.path.join(out, 'result.json'))
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['verification']['ok'])
        self.assertIn('坐标框', ' '.join(res['summary']['warnings']))
        with open(os.path.join(out, 'data.csv'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'series,x,y\n')

    def test_cli_subprocess_success_and_bad_meta(self):
        c = self.cases['logline']
        script = os.path.join(SCRIPTS, 'digitize.py')
        out_cli = os.path.join(self.tmp, 'cli_out')
        cp = subprocess.run([sys.executable, '-B', script, c['png'], c['meta_path'], out_cli],
                            capture_output=True, encoding='utf-8')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(out_cli, fn)), fn)
        res = curvelib._load_json(os.path.join(out_cli, 'result.json'))
        self.assertEqual(res['case_id'], 'demo-logline')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['artifacts']['data_csv'], 'data.csv')
        cp2 = subprocess.run([sys.executable, '-B', script, 'verify', out_cli],
                             capture_output=True, encoding='utf-8')
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertTrue(json.loads(cp2.stdout)['ok'])
        bad_meta = os.path.join(self.tmp, 'bad_meta.json')
        with open(bad_meta, 'w', encoding='utf-8') as fh:
            fh.write('{not valid json')
        out_bad = os.path.join(self.tmp, 'cli_bad')
        cp3 = subprocess.run([sys.executable, '-B', script, c['png'], bad_meta, out_bad],
                             capture_output=True, encoding='utf-8')
        self.assertEqual(cp3.returncode, 0, cp3.stderr)
        res3 = curvelib._load_json(os.path.join(out_bad, 'result.json'))
        self.assertEqual(res3['status'], 'error')
        self.assertTrue(res3['error'].startswith('input error'))
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(out_bad, fn)), fn)
        with open(os.path.join(out_bad, 'data.csv'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'series,x,y\n')


    def test_root_entry_and_auto_discovery(self):
        root_entry = os.path.join(SKILL_DIR, 'digitize.py')
        self.assertTrue(os.path.isfile(root_entry))
        work = os.path.join(self.tmp, 'rootwork')
        indir = os.path.join(work, 'in')
        os.makedirs(indir)
        img = os.path.join(indir, 'curve_any_name.png')
        meta_p = os.path.join(indir, 'chart_meta.json')
        shutil.copyfile(self.cases['logline']['png'], img)
        shutil.copyfile(self.cases['logline']['meta_path'], meta_p)
        with open(os.path.join(indir, 'readme.txt'), 'w', encoding='utf-8') as fh:
            fh.write('not an image')
        with open(os.path.join(indir, 'truth.json'), 'w', encoding='utf-8') as fh:
            json.dump({'note': 'decoy not meta'}, fh)
        with open(os.path.join(self.cases['logline']['out'], 'data.csv'), encoding='utf-8') as fh:
            ref_csv = fh.read()
        out1 = os.path.join(work, 'out_explicit')
        cp = subprocess.run([sys.executable, '-B', root_entry, img, meta_p, out1], cwd=work,
                            capture_output=True, encoding='utf-8')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(out1, fn)), fn)
        res1 = curvelib._load_json(os.path.join(out1, 'result.json'))
        self.assertEqual(res1['case_id'], 'demo-logline')
        self.assertEqual(res1['status'], 'completed')
        with open(os.path.join(out1, 'data.csv'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), ref_csv)
        cp2 = subprocess.run([sys.executable, '-B', root_entry, '--input-dir', 'in', '--out', 'out_auto'],
                             cwd=work, capture_output=True, encoding='utf-8')
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        res2 = curvelib._load_json(os.path.join(work, 'out_auto', 'result.json'))
        self.assertEqual(res2['case_id'], 'demo-logline')
        with open(os.path.join(work, 'out_auto', 'data.csv'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), ref_csv)
        cp3 = subprocess.run([sys.executable, '-B', root_entry, 'auto', 'in', 'out_pos'],
                             cwd=work, capture_output=True, encoding='utf-8')
        self.assertEqual(cp3.returncode, 0, cp3.stderr)
        res3 = curvelib._load_json(os.path.join(work, 'out_pos', 'result.json'))
        self.assertEqual(res3['case_id'], 'demo-logline')
        work2 = os.path.join(self.tmp, 'rootwork2')
        os.makedirs(work2)
        env = dict(os.environ)
        env['GC_INPUT_DIR'] = indir
        env['GC_OUTPUT_DIR'] = os.path.join(work2, 'envout')
        cp4 = subprocess.run([sys.executable, '-B', root_entry], cwd=work2, env=env,
                             capture_output=True, encoding='utf-8')
        self.assertEqual(cp4.returncode, 0, cp4.stderr)
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(work2, 'envout', fn)), fn)
        res4 = curvelib._load_json(os.path.join(work2, 'envout', 'result.json'))
        self.assertEqual(res4['case_id'], 'demo-logline')

    def test_three_distinct_synthetic_charts_differ_and_follow_truth(self):
        fresh_spec = {
            'name': 'fresh', 'case_id': 'fresh-solo', 'width': 520, 'height': 360, 'title': 'FRESH SYNTH',
            'legend': 'bottom-right',
            'x': {'label': 'X (s)', 'scale': 'linear', 'ticks': [0, 2, 4, 6, 8]},
            'y': {'label': 'Y (V)', 'scale': 'linear', 'ticks': [0, 10, 20, 30, 40]},
            'series': [{'name': 'Solo', 'color': '#8c564b', 'rgb': [140, 86, 75], 'kind': 'line',
                        'points': [[0.0, 5.0], [1.0, 9.0], [2.0, 15.0], [3.0, 22.0], [4.0, 24.0],
                                   [5.0, 30.0], [6.0, 28.0], [7.0, 35.0], [8.0, 39.0]]}],
        }
        d = os.path.join(self.tmp, 'fresh')
        os.makedirs(d)
        png = os.path.join(d, 'fresh.png')
        truth = synthviz.render_chart(fresh_spec, png)
        mp = os.path.join(d, 'meta.json')
        with open(mp, 'w', encoding='utf-8') as fh:
            json.dump(synthviz.make_meta(fresh_spec), fh, ensure_ascii=False)
        out = os.path.join(d, 'out')
        rc = curvelib.run_pipeline(png, mp, out, quiet=True)
        self.assertEqual(rc, 0)
        res = curvelib._load_json(os.path.join(out, 'result.json'))
        self.assertEqual(res['status'], 'completed')
        self.assertEqual([s['name'] for s in res['series']], ['Solo'])
        rows = digitize._read_rows(os.path.join(out, 'data.csv'))
        tx, ty = digitize._normalizers_from_truth(truth)
        m = digitize._case_metrics(truth, rows, tx, ty)
        self.assertLess(m['max_err_pct'], 1.5)
        self.assertGreater(m['coverage_pct'], 95.0)
        pts = rows['Solo']
        near = min(pts, key=lambda p: abs(p[0] - 4.0))
        self.assertAlmostEqual(near[0], 4.0, delta=0.1)
        self.assertAlmostEqual(near[1], 24.0, delta=0.6)
        texts = {}
        for name in ('logline', 'bars'):
            with open(os.path.join(self.cases[name]['out'], 'data.csv'), encoding='utf-8') as fh:
                texts[name] = fh.read()
        with open(os.path.join(out, 'data.csv'), encoding='utf-8') as fh:
            texts['fresh'] = fh.read()
        with open(os.path.join(self.cases['bars']['out'], 'figure.svg'), encoding='utf-8') as fh:
            svg_bars = fh.read()
        with open(os.path.join(self.cases['logline']['out'], 'figure.svg'), encoding='utf-8') as fh:
            svg_log = fh.read()
        with open(os.path.join(out, 'figure.svg'), encoding='utf-8') as fh:
            svg_fresh = fh.read()
        self.assertEqual(len(set(texts.values())), 3)
        self.assertEqual(len({svg_bars, svg_log, svg_fresh}), 3)
        self.assertIn('data-bar', svg_bars)
        self.assertIn('data-line', svg_fresh)
        self.assertIn('Solo', svg_fresh)
        self.assertNotIn('Solo', svg_bars)

    def test_error_paths_always_exit_zero(self):
        root_entry = os.path.join(SKILL_DIR, 'digitize.py')
        work = os.path.join(self.tmp, 'errwork')
        os.makedirs(work)
        missing_img = os.path.join(work, 'nope.png')
        out_err = os.path.join(work, 'out_err')
        cp = subprocess.run([sys.executable, '-B', root_entry, missing_img, self.cases['logline']['meta_path'], out_err],
                            cwd=work, capture_output=True, encoding='utf-8')
        self.assertEqual(cp.returncode, 0, cp.stderr)
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(out_err, fn)), fn)
        res = curvelib._load_json(os.path.join(out_err, 'result.json'))
        self.assertEqual(res['status'], 'error')
        self.assertIn('image decode failed', res['error'])
        with open(os.path.join(out_err, 'data.csv'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'series,x,y\n')
        with open(os.path.join(out_err, 'figure.svg'), encoding='utf-8') as fh:
            self.assertIn('error-message', fh.read())
        meta_missing = os.path.join(work, 'no_meta.json')
        out_m = os.path.join(work, 'out_m')
        cp2 = subprocess.run([sys.executable, '-B', root_entry, self.cases['logline']['png'], meta_missing, out_m],
                             cwd=work, capture_output=True, encoding='utf-8')
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        res2 = curvelib._load_json(os.path.join(out_m, 'result.json'))
        self.assertEqual(res2['status'], 'error')
        self.assertTrue(res2['error'].startswith('input error'))
        out_empty = os.path.join(work, 'out_empty')
        env = dict(os.environ)
        env['GC_INPUT_DIR'] = os.path.join(work, 'empty_in')
        env['GC_OUTPUT_DIR'] = out_empty
        cp3 = subprocess.run([sys.executable, '-B', root_entry], cwd=work, env=env,
                             capture_output=True, encoding='utf-8')
        self.assertEqual(cp3.returncode, 0, cp3.stderr)
        for fn in ('data.csv', 'figure.svg', 'result.json'):
            self.assertTrue(os.path.isfile(os.path.join(out_empty, fn)), fn)
        res3 = curvelib._load_json(os.path.join(out_empty, 'result.json'))
        self.assertEqual(res3['status'], 'error')

    def test_contract_autofill_and_color_rescue(self):
        case_path = os.path.join(self.tmp, 'case_contract.json')
        with open(case_path, 'w', encoding='utf-8') as fh:
            json.dump({'case_id': 'contract-1',
                       'result_contract': {'required': ['case_id', 'status', 'summary', 'series',
                                                        'artifacts', 'verification', 'custom_metric']},
                       'required_fields': ['extra_note']}, fh)
        out_c = os.path.join(self.tmp, 'contract2')
        rc = curvelib.run_pipeline(self.cases['bars']['png'], self.cases['bars']['meta_path'], out_c,
                                   case_path=case_path, quiet=True)
        self.assertEqual(rc, 0)
        res_c = curvelib._load_json(os.path.join(out_c, 'result.json'))
        self.assertEqual(res_c['case_id'], 'contract-1')
        self.assertEqual(res_c['contract_missing_fields'], ['custom_metric', 'extra_note'])
        self.assertIn('custom_metric', res_c)
        self.assertIsNone(res_c['custom_metric'])
        self.assertIsNone(res_c['extra_note'])
        self.assertEqual(res_c['output_files'], ['data.csv', 'figure.svg', 'result.json'])
        c = self.cases['linear2']
        with open(c['meta_path'], encoding='utf-8') as fh:
            meta = json.load(fh)
        meta['series'][0]['color'] = '#00ff00'
        d = os.path.join(self.tmp, 'rescue')
        os.makedirs(d)
        mp = os.path.join(d, 'meta.json')
        with open(mp, 'w', encoding='utf-8') as fh:
            json.dump(meta, fh, ensure_ascii=False)
        out = os.path.join(d, 'out')
        rc2 = curvelib.run_pipeline(c['png'], mp, out, quiet=True)
        self.assertEqual(rc2, 0)
        res = curvelib._load_json(os.path.join(out, 'result.json'))
        self.assertEqual([s['name'] for s in res['series']], ['Run-A', 'Run-B'])
        self.assertTrue(any('自动发现颜色' in w for w in res['summary']['warnings']))
        rows = digitize._read_rows(os.path.join(out, 'data.csv'))
        self.assertGreater(len(rows.get('Run-A', [])), 100)
        self.assertGreater(len(rows.get('Run-B', [])), 100)
        self.assertTrue(res['verification']['ok'])


if __name__ == '__main__':
    unittest.main()
