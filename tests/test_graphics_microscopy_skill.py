#!/usr/bin/env python3
"""test_graphics_microscopy_skill.py - unit tests for skills/graphics-microscopy.

Run from the repository root:
    python -B -m unittest discover -s tests -p test_graphics_microscopy_skill.py -v
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import math
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / 'skills' / 'graphics-microscopy'
for _p in (str(SKILL_DIR), str(SKILL_DIR / 'scripts')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import make_figure as mf  # noqa: E402
import audit_figure as af  # noqa: E402
import make_demo_case as mdc  # noqa: E402

XLINK_HREF = '{http://www.w3.org/1999/xlink}href'
LABEL_RE = re.compile(r'^[0-9]+(?:\.[0-9]+)? (?:µm|nm)$')
_CACHE = {}


def tearDownModule():
    for _key, item in list(_CACHE.items()):
        tmp = item[0]
        shutil.rmtree(str(tmp), ignore_errors=True)
    _CACHE.clear()


def _mkroot(tag):
    return Path(tempfile.mkdtemp(prefix='gm_test_%s_' % tag))


def write_tiff(path, arrays, desc=None):
    pages = [Image.fromarray(np.asarray(a)) for a in arrays]
    kw = {}
    if desc is not None:
        kw['tiffinfo'] = {270: desc}
    if len(pages) > 1:
        pages[0].save(str(path), save_all=True, append_images=pages[1:], **kw)
    else:
        pages[0].save(str(path), **kw)


def make_ome_xml(width, height, channels, px, unit='µm', bits=12, mapping=None):
    attrs = ['DimensionOrder="XYCZT"', 'SizeX="%d"' % width, 'SizeY="%d"' % height,
             'SizeC="%d"' % len(channels), 'SizeZ="1"', 'SizeT="1"',
             'PhysicalSizeX="%s"' % px]
    if unit is not None:
        attrs.append('PhysicalSizeXUnit="%s"' % unit)
    if bits is not None:
        attrs.append('SignificantBits="%s"' % bits)
    ch_xml = []
    for i, ch in enumerate(channels):
        ca = ['ID="%s"' % ch.get('id', 'Channel:0:%d' % i)]
        if ch.get('name') is not None:
            ca.append('Name="%s"' % ch['name'])
        if ch.get('emission') is not None:
            ca.append('EmissionWavelength="%s"' % ch['emission'])
        if ch.get('excitation') is not None:
            ca.append('ExcitationWavelength="%s"' % ch['excitation'])
        ch_xml.append('<Channel %s/>' % ' '.join(ca))
    td = ''
    if mapping is not None:
        td = ''.join('<TiffData IFD="%d" FirstC="%d" PlaneCount="%d"/>' % (p, c, n)
                     for (p, c, n) in mapping)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
            '<Image ID="Image:0"><Pixels ID="Pixels:0" ' + ' '.join(attrs) + '>'
            + ''.join(ch_xml) + td + '</Pixels></Image></OME>')


def blob_image(rs, h, w, base=300.0, amp=1500.0, noise=80.0, bits=12):
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.full((h, w), float(base), dtype=np.float32)
    for _ in range(4):
        cy = rs.uniform(0.15 * h, 0.85 * h)
        cx = rs.uniform(0.15 * w, 0.85 * w)
        sy = rs.uniform(0.08 * h, 0.2 * h)
        sx = rs.uniform(0.08 * w, 0.2 * w)
        img += amp * np.exp(-(((yy - cy) / sy) ** 2 + ((xx - cx) / sx) ** 2))
    img += rs.normal(0.0, noise, (h, w))
    hi = (1 << bits) - 1
    return np.clip(np.rint(img), 0, hi).astype(np.uint16)


def write_figure_json(inp, width_cm, samples, case_id=None):
    cfg = {'width_cm': width_cm, 'samples': [{'name': n, 'file': f} for n, f in samples]}
    if case_id is not None:
        cfg['case_id'] = case_id
    (inp / 'figure.json').write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')


def two_sample_fixture():
    if 'two' not in _CACHE:
        tmp = _mkroot('two')
        inp = tmp / 'input'
        inp.mkdir(parents=True)
        rs = np.random.RandomState(11)
        px_a = {'Cy3': blob_image(rs, 64, 96, amp=2000.0),
                'DAPI': blob_image(rs, 64, 96, amp=2600.0),
                'GFP': blob_image(rs, 64, 96, amp=1700.0)}
        xml = make_ome_xml(96, 64, [
            {'name': 'Cy3', 'emission': 570},
            {'name': 'DAPI', 'emission': 450},
            {'name': 'GFP', 'emission': 525}], 108, unit='nm', bits=12,
            mapping=[(0, 0, 1), (1, 1, 1), (2, 2, 1)])
        write_tiff(inp / 'ctrl.ome.tif', [px_a['Cy3'], px_a['DAPI'], px_a['GFP']], desc=xml)
        rs = np.random.RandomState(23)
        px_b = {'GFP': blob_image(rs, 48, 64, bits=16, amp=9000.0),
                'Cy3': blob_image(rs, 48, 64, bits=16, amp=11000.0),
                'DAPI': blob_image(rs, 48, 64, bits=16, amp=15000.0)}
        write_tiff(inp / 'treat.tif', [px_b['GFP'], px_b['Cy3'], px_b['DAPI']])
        (inp / 'treat.json').write_text(json.dumps({
            'physicalsizex': 0.16, 'physicalsizexunit': 'µm', 'significantbits': 16,
            'channels': [
                {'name': 'GFP', 'emissionwavelength': 525},
                {'name': 'Cy3', 'emissionwavelength': '570'},
                {'name': 'DAPI', 'emissionwavelength': 450},
            ]}), encoding='utf-8')
        write_figure_json(inp, 17.1, [('Control', 'ctrl.ome.tif'), ('Treated', 'treat.tif')],
                          case_id='unit-test-two-sample')
        out = tmp / 'output'
        result = mf.build_figure(str(inp), str(out))
        _CACHE['two'] = (tmp, inp, out, px_a, px_b, result)
    return _CACHE['two'][1:]


def small_fixture():
    if 'small' not in _CACHE:
        tmp = _mkroot('small')
        inp = tmp / 'input'
        inp.mkdir(parents=True)
        rs = np.random.RandomState(5)
        dapi = blob_image(rs, 48, 64, bits=12, amp=1800.0)
        gfp = blob_image(rs, 48, 64, bits=12, amp=1200.0)
        write_tiff(inp / 's1.tif', [dapi, gfp])
        (inp / 's1.json').write_text(json.dumps({
            'PhysicalSizeX': 0.13, 'PhysicalSizeXUnit': 'µm', 'SignificantBits': 12,
            'Channels': [
                {'Name': 'DAPI', 'EmissionWavelength': 450},
                {'Name': 'GFP', 'EmissionWavelength': 525},
            ]}), encoding='utf-8')
        write_figure_json(inp, 8.3, [('S1', 's1.tif')])
        out = tmp / 'output'
        result = mf.build_figure(str(inp), str(out))
        _CACHE['small'] = (tmp, inp, out, {'DAPI': dapi, 'GFP': gfp}, result)
    return _CACHE['small'][1:]


def parse_svg(out):
    root = ET.parse(str(Path(out) / 'figure.svg')).getroot()
    ids = {}
    for el in root.iter():
        eid = el.attrib.get('id')
        if eid:
            ids[eid] = el
    return root, ids


def local_tag(tag):
    return tag.rsplit('}', 1)[-1]


def svg_text(el):
    parts = []
    for sub in el.iter():
        if local_tag(sub.tag) == 'text':
            txt = ''.join(sub.itertext()).strip()
            if txt:
                parts.append(txt)
    return ' '.join(parts)


def decode_embedded(el):
    href = el.attrib.get(XLINK_HREF) or el.attrib.get('href') or ''
    if not href.startswith('data:image/png;base64,'):
        raise AssertionError('embedded image is not base64 png: %r' % href[:40])
    raw = base64.b64decode(href.split(',', 1)[1])
    with Image.open(io.BytesIO(raw)) as im:
        return np.asarray(im.convert('RGB'))


class TestMetadataRules(unittest.TestCase):

    def test_unit_to_um_variants(self):
        for unit, factor in [('nm', 0.001), ('NM', 0.001), ('µm', 1.0), ('μm', 1.0),
                             ('um', 1.0), ('UM', 1.0), ('micron', 1.0), ('micrometers', 1.0),
                             ('mm', 1000.0), (None, 1.0), ('', 1.0)]:
            got, canonical, warn = mf.unit_to_um(unit)
            self.assertAlmostEqual(got, factor, places=12, msg=repr(unit))
            self.assertIsNone(warn, msg=repr(unit))
            self.assertIn(canonical, ('nm', 'µm', 'mm'))
        got, _c, warn = mf.unit_to_um('inch')
        self.assertEqual(got, 1.0)
        self.assertIsNotNone(warn)
        self.assertIn('inch', warn)

    def test_parse_float_and_ci_get(self):
        self.assertEqual(mf.parse_float('0.108'), 0.108)
        self.assertEqual(mf.parse_float('108 nm'), 108.0)
        self.assertAlmostEqual(mf.parse_float('1.5e-1'), 0.15, places=12)
        self.assertEqual(mf.parse_float(3), 3.0)
        self.assertIsNone(mf.parse_float(None))
        self.assertIsNone(mf.parse_float(True))
        self.assertIsNone(mf.parse_float('abc'))
        self.assertIsNone(mf.parse_float(float('nan')))
        self.assertIsNone(mf.parse_float(float('inf')))
        self.assertEqual(mf._ci_get({'physicalsizex': 0.1}, 'PhysicalSizeX'), 0.1)
        self.assertEqual(mf._ci_get({'a': 1, 'A': 2}, 'A'), 2)
        self.assertIsNone(mf._ci_get({'x': 1}, 'missing'))
        self.assertIsNone(mf._ci_get([1, 2], 'A'))

    def test_ome_xml_basic_defaults(self):
        xml = make_ome_xml(80, 60, [
            {'name': 'DAPI', 'emission': 450},
            {'name': 'GFP', 'emission': 510}], 0.2, unit='&#181;m', bits=None)
        warnings = []
        meta = mf.parse_ome_xml(xml, 2, warnings)
        self.assertAlmostEqual(meta['pixel_size_um'], 0.2, places=12)
        self.assertEqual(meta['bit_depth'], 16)
        self.assertEqual([c['name'] for c in meta['channels']], ['DAPI', 'GFP'])
        self.assertEqual([c['wavelength'] for c in meta['channels']], [450.0, 510.0])
        self.assertEqual([c['page'] for c in meta['channels']], [0, 1])
        self.assertEqual(warnings, [])
        # Greek mu character reference and no TiffData: pages stay in order
        xml2 = make_ome_xml(40, 30, [{'name': 'A', 'emission': 500}], 0.15,
                            unit='&#x3BC;m', bits=12)
        meta2 = mf.parse_ome_xml(xml2, 1, [])
        self.assertAlmostEqual(meta2['pixel_size_um'], 0.15, places=12)
        self.assertEqual(meta2['bit_depth'], 12)
        self.assertEqual(meta2['channels'][0]['page'], 0)

    def test_ome_xml_tiffdata_permutes_pages(self):
        xml = make_ome_xml(32, 24, [
            {'name': 'DAPI', 'emission': 450},
            {'name': 'GFP', 'emission': 510}], 0.1, unit='µm', bits=12,
            mapping=[(0, 1, 1), (1, 0, 1)])
        meta = mf.parse_ome_xml(xml, 2, [])
        pages = {c['name']: c['page'] for c in meta['channels']}
        self.assertEqual(pages, {'DAPI': 1, 'GFP': 0})

    def test_ome_xml_unit_bits_fallbacks(self):
        xml = make_ome_xml(32, 24, [
            {'id': 'Channel:0:0', 'name': None, 'excitation': 488},
            {'name': 'GFP', 'emission': 510}], 108, unit='nm', bits=12,
            mapping=[(0, 0, 2)])
        warnings = []
        meta = mf.parse_ome_xml(xml, 2, warnings)
        self.assertAlmostEqual(meta['pixel_size_um'], 0.108, places=12)
        self.assertEqual(meta['bit_depth'], 12)
        self.assertEqual(meta['channels'][0]['name'], 'Channel:0:0')
        self.assertEqual(meta['channels'][0]['wavelength'], 488.0)
        self.assertEqual(meta['channels'][1]['wavelength'], 510.0)
        self.assertEqual([c['page'] for c in meta['channels']], [0, 1])
        self.assertTrue(any('Name' in w for w in warnings))
        self.assertTrue(any('EmissionWavelength' in w for w in warnings))

    def test_ome_xml_single_tiffdata_omitted_planecount(self):
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">'
               '<Image ID="Image:0"><Pixels ID="Pixels:0" SizeX="16" SizeY="12" SizeC="2" '
               'PhysicalSizeX="0.2" PhysicalSizeXUnit="um" SignificantBits="16">'
               '<Channel ID="Channel:0:0" Name="A" EmissionWavelength="450"/>'
               '<Channel ID="Channel:0:1" Name="B" EmissionWavelength="520"/>'
               '<TiffData/></Pixels></Image></OME>')
        meta = mf.parse_ome_xml(xml, 2, [])
        self.assertEqual([c['page'] for c in meta['channels']], [0, 1])
        self.assertAlmostEqual(meta['pixel_size_um'], 0.2, places=12)

    def test_sidecar_json_case_insensitive(self):
        warnings = []
        obj = {'physicalsizex': 0.16, 'PhysicalSizeXUnit': 'µm', 'significantbits': 16,
               'channels': [
                   {'name': 'GFP', 'emissionwavelength': '525'},
                   {'name': 'Cy5', 'emissionwavelength': 670}]}
        meta = mf.parse_sidecar_json(obj, 2, warnings)
        self.assertAlmostEqual(meta['pixel_size_um'], 0.16, places=12)
        self.assertEqual(meta['bit_depth'], 16)
        chs = meta['channels']
        self.assertEqual([(c['name'], c['wavelength'], c['page']) for c in chs],
                         [('GFP', 525.0, 0), ('Cy5', 670.0, 1)])
        self.assertEqual(warnings, [])

    def test_sidecar_json_strings_errors_and_overflow(self):
        warnings = []
        meta = mf.parse_sidecar_json({
            'PhysicalSizeX': 0.1, 'PhysicalSizeXUnit': 'nm', 'SignificantBits': 'abc',
            'Channels': ['Alpha', 'Beta', 'Gamma']}, 2, warnings)
        self.assertAlmostEqual(meta['pixel_size_um'], 0.0001, places=12)
        self.assertEqual(meta['bit_depth'], 16)
        self.assertEqual([c['name'] for c in meta['channels']], ['Alpha', 'Beta', 'Gamma'])
        self.assertEqual([c['wavelength'] for c in meta['channels']], [None, None, None])
        self.assertEqual([c['page'] for c in meta['channels']], [0, 1, None])
        self.assertTrue(any('SignificantBits' in w for w in warnings))
        warnings2 = []
        meta2 = mf.parse_sidecar_json({'PhysicalSizeX': 0.1, 'Channels': ['A', 'B']}, 3, warnings2)
        self.assertEqual([c['page'] for c in meta2['channels']], [0, 1])
        self.assertTrue(any('少于 TIFF 页数' in w for w in warnings2))
        with self.assertRaises(mf.InputError):
            mf.parse_sidecar_json({'PhysicalSizeXUnit': 'µm', 'Channels': ['A']}, 1, [])
        with self.assertRaises(mf.InputError):
            mf.parse_sidecar_json({'PhysicalSizeX': 0.1, 'Channels': []}, 1, [])
        with self.assertRaises(mf.InputError):
            mf.parse_sidecar_json({'PhysicalSizeX': -0.1, 'Channels': ['A']}, 1, [])
        with self.assertRaises(mf.InputError):
            mf.parse_sidecar_json(['not', 'an', 'object'], 1, [])

    def test_sidecar_and_path_resolution(self):
        tmp = _mkroot('paths')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        for fn in ('ctrl.ome.tif', 'ctrl.json', 'img.ome.tiff', 'img.json',
                   'plain.tif', 'plain.tif.json', 'Sample.OME.TIF'):
            (tmp / fn).write_text('x', encoding='utf-8')
        idx = mf.dir_index(tmp)
        self.assertEqual(idx['ctrl.ome.tif'].name, 'ctrl.ome.tif')
        side, _c = mf.find_sidecar_json(idx, tmp / 'ctrl.ome.tif')
        self.assertEqual(side.name, 'ctrl.json')
        side, _c = mf.find_sidecar_json(idx, tmp / 'img.ome.tiff')
        self.assertEqual(side.name, 'img.json')
        side, _c = mf.find_sidecar_json(idx, tmp / 'plain.tif')
        self.assertEqual(side.name, 'plain.tif.json')
        # dir_index only records files; resolution must be case-insensitive
        got = mf.resolve_sample_path(tmp, idx, 'sample.ome.tif')
        self.assertEqual(got.name.lower(), 'sample.ome.tif')
        self.assertTrue(got.is_file())
        got = mf.resolve_sample_path(tmp, idx, 'sample')
        self.assertEqual(got.name, 'Sample.OME.TIF')
        with self.assertRaises(mf.InputError):
            mf.resolve_sample_path(tmp, idx, 'nope.tif')

    def test_build_columns_sorted_missing_last(self):
        samples = [
            {'channels': [
                {'name': 'Cy5', 'wavelength': 670.0}, {'name': 'DAPI', 'wavelength': 450.0},
                {'name': 'Empty', 'wavelength': None}, {'name': 'A1', 'wavelength': 500.0},
                {'name': 'B1', 'wavelength': 500.0}]},
            {'channels': [
                {'name': 'Late', 'wavelength': None}, {'name': 'GFP', 'wavelength': 528.0},
                {'name': 'DAPI', 'wavelength': 450.0}, {'name': 'Empty', 'wavelength': None},
                {'name': 'B1', 'wavelength': 500.0}, {'name': 'A1', 'wavelength': 500.0},
                {'name': 'Cy5', 'wavelength': 670.0}]},
            {'channels': [{'name': 'Late', 'wavelength': 480.0}, {'name': 'GFP', 'wavelength': 525.0}]},
        ]
        warnings = []
        cols = mf.build_columns(samples, warnings)
        self.assertEqual([c['name'] for c in cols],
                         ['DAPI', 'Late', 'A1', 'B1', 'GFP', 'Cy5', 'Empty'])
        for c in cols:
            self.assertEqual(set(c.keys()), {'name', 'wavelength'})
        self.assertEqual({c['name']: c['wavelength'] for c in cols}['GFP'], 528.0)
        self.assertTrue(any('Empty' in w and '缺少' in w for w in warnings))
        self.assertFalse(any('Late' in w and '缺少' in w for w in warnings))
        self.assertTrue(any('GFP' in w and '不一致' in w for w in warnings))


class TestStatisticsAndColor(unittest.TestCase):

    def test_hist_percentile_matches_numpy(self):
        rs = np.random.RandomState(7)
        arr = np.clip(rs.normal(900.0, 300.0, (37, 53)), 0, 4095).astype(np.uint16)
        h = mf.hist_add(mf.new_hist(), arr)
        for q in (0.0, 1.0, 25.0, 50.0, 75.0, 99.0, 99.5, 100.0):
            expected = float(np.percentile(arr.astype(np.float64), q))
            self.assertAlmostEqual(mf.hist_percentile(h, q), expected, places=6,
                                   msg='q=%r' % q)
        arr2 = rs.randint(0, 65536, 500).astype(np.uint16)
        h2 = mf.hist_add(mf.new_hist(), arr2)
        self.assertAlmostEqual(mf.hist_percentile(h2, 99.5),
                               float(np.percentile(arr2.astype(np.float64), 99.5)), places=6)
        # summed histograms equal percentile over the concatenation
        h3 = mf.hist_add(mf.hist_add(mf.new_hist(), arr), arr2)
        both = np.concatenate([arr.ravel(), arr2.ravel()]).astype(np.float64)
        self.assertAlmostEqual(mf.hist_percentile(h3, 50.0), float(np.percentile(both, 50.0)), places=6)

    def test_compute_lut_constraints_and_edges(self):
        rs = np.random.RandomState(42)
        arr = np.clip(rs.normal(700.0, 260.0, (60, 80)), 0, 4095).astype(np.uint16)
        h = mf.hist_add(mf.new_hist(), arr)
        dmin, dmax, stats = mf.compute_lut(h, 12)
        p1, p50, p99, p995 = [float(x) for x in np.percentile(arr.astype(np.float64), [1, 50, 99, 99.5])]
        obs_max = int(arr.max())
        upper = max(4095, obs_max)
        self.assertEqual(dmin, max(0, int(math.floor(p1))))
        self.assertEqual(dmax, min(upper, int(math.ceil(p995)) + 1))
        self.assertTrue(dmin <= p50)
        self.assertTrue(dmax >= p99)
        self.assertTrue(dmin < dmax <= upper)
        self.assertAlmostEqual(stats['median'], p50, places=3)
        self.assertAlmostEqual(stats['p99'], p99, places=3)
        self.assertEqual(stats['observed_max'], obs_max)
        # all-zero image collapses to a valid non-degenerate range
        h0 = mf.hist_add(mf.new_hist(), np.zeros((8, 8), dtype=np.uint16))
        self.assertEqual(mf.compute_lut(h0, 16)[:2], (0, 1))
        # constant image
        hc = mf.hist_add(mf.new_hist(), np.full((8, 8), 1000, dtype=np.uint16))
        dm, dx, _st = mf.compute_lut(hc, 12)
        self.assertEqual((dm, dx), (1000, 1001))
        # upper bound follows max(2^bits-1, observed_max) when bits is small
        ha = mf.hist_add(mf.new_hist(), np.arange(300, dtype=np.uint16).reshape(15, 20))
        dm2, dx2, _st2 = mf.compute_lut(ha, 8)
        self.assertEqual(dm2, 2)
        self.assertEqual(dx2, 299)
        self.assertLessEqual(dm2, dx2)
        self.assertGreaterEqual(dx2, float(np.percentile(np.arange(300), 99)))
        # empty histogram
        self.assertEqual(mf.compute_lut(mf.new_hist(), 16)[:2], (0, 1))

    def test_wave_color_thresholds(self):
        cases = [(450.0, (0.0, 0.0, 1.0)), (489.9, (0.0, 0.0, 1.0)),
                 (490.0, (0.0, 1.0, 0.0)), (559.9, (0.0, 1.0, 0.0)),
                 (560.0, (1.0, 0.0, 1.0)), (639.9, (1.0, 0.0, 1.0)),
                 (640.0, (1.0, 1.0, 1.0)), (700.0, (1.0, 1.0, 1.0)),
                 (None, (1.0, 1.0, 1.0))]
        for wl, expected in cases:
            self.assertEqual(tuple(mf.wave_color(wl)), expected, msg=repr(wl))
        # never red/green-only stacking: red is only allowed as part of magenta/white
        for wl in (450.0, 520.0, 600.0, 680.0, None):
            r, g, b = mf.wave_color(wl)
            self.assertNotEqual((r, g, b), (1.0, 0.0, 0.0))

    def test_choose_scalebar_properties(self):
        for px in (0.065, 0.108, 0.16, 0.25, 0.5):
            for w in (48, 96, 144, 192, 320, 640):
                sb = mf.choose_scalebar(px, w)
                phys = px * w
                frac = sb['fraction']
                length = sb['length_um']
                self.assertGreaterEqual(frac, 0.08 - 1e-9, msg=(px, w))
                self.assertLessEqual(frac, 0.40 + 1e-9, msg=(px, w))
                self.assertAlmostEqual(frac * phys, length, places=9)
                exp = int(math.floor(math.log10(length) + 1e-12))
                mant = length / (10.0 ** exp)
                if mant >= 10.0 - 1e-9:
                    mant /= 10.0
                self.assertLess(min(abs(mant - t) for t in (1.0, 2.0, 5.0)), 1e-6,
                                msg='length=%r mant=%r' % (length, mant))
                self.assertIn(sb['unit'], ('µm', 'nm'))
                self.assertNotIn('um', sb['label'])
                self.assertRegex(sb['label'], LABEL_RE)
                if length >= 1.0 - 1e-9:
                    self.assertEqual(sb['unit'], 'µm')
                    self.assertAlmostEqual(sb['value'], length, places=9)
                else:
                    self.assertEqual(sb['unit'], 'nm')
                    self.assertAlmostEqual(sb['value'], length * 1000.0, places=6)
                rel = abs(sb['length_px'] * px - length) / length
                self.assertLess(rel, 1e-9)

    def test_choose_scalebar_nm_and_um_labels(self):
        sb = mf.choose_scalebar(0.065, 48)  # 3.12 um wide -> 0.5 um bar
        self.assertEqual(sb['label'], '500 nm')
        self.assertEqual(sb['unit'], 'nm')
        self.assertAlmostEqual(sb['value'], 500.0, places=6)
        self.assertEqual(mf.choose_scalebar(0.5, 96)['label'], '10 µm')
        self.assertEqual(mf.choose_scalebar(0.108, 192)['label'], '5 µm')
        self.assertEqual(mf.choose_scalebar(0.16, 192)['label'], '5 µm')
        self.assertAlmostEqual(mf.choose_scalebar(0.108, 192)['fraction'], 0.241127, places=5)
        self.assertAlmostEqual(mf.choose_scalebar(0.16, 192)['fraction'], 0.162761, places=5)
        self.assertEqual(mf.choose_scalebar(0.1, 128)['label'], '2 µm')
        with self.assertRaises(mf.InputError):
            mf.choose_scalebar(0.0, 10)
        with self.assertRaises(mf.InputError):
            mf.choose_scalebar(0.1, 0)


class TestEndToEnd(unittest.TestCase):

    def test_two_sample_permuted_end_to_end(self):
        inp, out, px_a, px_b, built = two_sample_fixture()
        for fn in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json', 'result.json'):
            p = out / fn
            self.assertTrue(p.is_file() and p.stat().st_size > 0, msg=fn)
        info = json.loads((out / 'figure_info.json').read_text('utf-8'))
        self.assertEqual(set(info.keys()), {'samples'})
        self.assertEqual([s['name'] for s in info['samples']], ['Control', 'Treated'])
        cols = ['DAPI', 'GFP', 'Cy3']
        luts = {}
        for si, px, bits in zip(info['samples'], (0.108, 0.16), (12, 16)):
            self.assertEqual(set(si.keys()), {'name', 'pixel_size_um', 'bit_depth', 'channels'})
            self.assertAlmostEqual(si['pixel_size_um'], px, places=9)
            self.assertEqual(si['bit_depth'], bits)
            self.assertEqual([c['name'] for c in si['channels']], cols)
            for c in si['channels']:
                self.assertEqual(set(c.keys()), {'name', 'display_min', 'display_max'})
                self.assertIsInstance(c['display_min'], int)
                self.assertIsInstance(c['display_max'], int)
                luts.setdefault(c['name'], set()).add((c['display_min'], c['display_max']))
        for nm in cols:
            self.assertEqual(len(luts[nm]), 1, msg='shared LUT broken for %s' % nm)
            dmin, dmax = next(iter(luts[nm]))
            merged = np.concatenate([px_a[nm].ravel(), px_b[nm].ravel()]).astype(np.float64)
            p1, p50, p99, p995 = [float(x) for x in np.percentile(merged, [1, 50, 99, 99.5])]
            upper = max(65535, int(merged.max()))
            self.assertEqual(dmin, max(0, int(math.floor(p1))), msg=nm)
            self.assertEqual(dmax, min(upper, int(math.ceil(p995)) + 1), msg=nm)
            self.assertTrue(dmin <= p50 and dmax >= p99 and dmin < dmax, msg=nm)
        res = json.loads((out / 'result.json').read_text('utf-8'))
        self.assertEqual(res, built)
        self.assertEqual(res['case_id'], 'unit-test-two-sample')
        self.assertEqual(res['status'], 'ok')
        self.assertEqual(res['warnings'], [])
        self.assertEqual(res['channel_order'], cols)
        self.assertEqual(res['figure_info'], info)
        self.assertEqual(sorted(res['outputs'].keys()),
                         ['figure_info', 'figure_pdf', 'figure_png', 'figure_svg'])
        self.assertEqual([c['page_index'] for c in res['samples'][0]['channels']], [1, 2, 0])
        self.assertEqual([c['page_index'] for c in res['samples'][1]['channels']], [2, 0, 1])
        self.assertEqual(res['samples'][0]['metadata_source'], 'ome-xml')
        self.assertEqual(res['samples'][1]['metadata_source'], 'json-sidecar')
        self.assertEqual([c['palette_rgb'] for c in res['samples'][0]['channels']],
                         [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 1.0]])
        root, ids = parse_svg(out)
        img_ids = {k for k in ids if re.fullmatch(r'img-\d+-\d+', k)}
        merge_ids = {k for k in ids if re.fullmatch(r'merge-\d+', k)}
        self.assertEqual(img_ids, {'img-1-1', 'img-1-2', 'img-1-3', 'img-2-1', 'img-2-2', 'img-2-3'})
        self.assertEqual(merge_ids, {'merge-1', 'merge-2'})
        for k, nm in enumerate(cols, start=1):
            self.assertEqual(svg_text(ids['chlabel-%d' % k]), nm)
        self.assertEqual(svg_text(ids['chlabel-merge']), 'Merge')
        self.assertEqual(svg_text(ids['name-1']), 'Control')
        self.assertEqual(svg_text(ids['name-2']), 'Treated')
        for i in (1, 2):
            self.assertIn('scalebar-%d' % i, ids)
            self.assertRegex(svg_text(ids['scalelabel-%d' % i]), LABEL_RE)
        texts = [el for el in root.iter() if local_tag(el.tag) == 'text']
        self.assertEqual(len(texts), 2 * 2 + 3 + 1)
        for t in texts:
            m = re.search(r'font-size:\s*([0-9.]+)px', t.attrib.get('style', ''))
            self.assertIsNotNone(m)
            self.assertTrue(6.0 <= float(m.group(1)) <= 8.0)
        for gid in sorted(img_ids | merge_ids):
            el = ids[gid]
            self.assertEqual(local_tag(el.tag), 'image')
            mat = re.search(r'matrix\(([^)]+)\)', el.attrib.get('transform', ''))
            self.assertIsNotNone(mat, msg=gid)
            vals = [float(v) for v in re.split(r'[ ,]+', mat.group(1).strip()) if v]
            self.assertEqual(len(vals), 6)
            self.assertGreater(vals[0], 0)
            self.assertEqual(vals[1], 0.0)
            self.assertEqual(vals[2], 0.0)
            self.assertAlmostEqual(vals[0], vals[3], places=9)
            href = el.attrib.get(XLINK_HREF) or el.attrib.get('href') or ''
            self.assertTrue(href.startswith('data:image/png;base64,'), msg=gid)
        with Image.open(out / 'figure.png') as im:
            pw, _ph = im.size
            dpi = im.info.get('dpi')
        self.assertLessEqual(abs(pw - 17.1 / 2.54 * 300.0), 2.5)
        self.assertAlmostEqual(dpi[0], 300.0, delta=1.0)
        self.assertEqual((out / 'figure.pdf').read_bytes()[:5], b'%PDF-')
        rep = af.audit(str(inp), str(out))
        self.assertEqual(rep.issues, [])
        self.assertTrue(rep.ok)
        self.assertGreater(len(rep.checks), 120)
        self.assertLess(rep.metrics['scalebar_max_rel_error'], 1e-3)
        self.assertEqual([d['label'] for d in rep.metrics['scalebars']], ['2 µm', '2 µm'])

    def test_single_channel_no_merge_width_83(self):
        tmp = _mkroot('single')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        inp = tmp / 'input'
        inp.mkdir()
        rs = np.random.RandomState(3)
        arr = blob_image(rs, 60, 80, bits=12, amp=1500.0)
        xml = make_ome_xml(80, 60, [{'name': 'mCherry', 'emission': 610}], 0.25,
                           unit='um', bits=12)
        write_tiff(inp / 'single.tif', [arr], desc=xml)
        write_figure_json(inp, 8.3, [('Only', 'single.tif')])
        out = tmp / 'output'
        mf.build_figure(str(inp), str(out))
        info = json.loads((out / 'figure_info.json').read_text('utf-8'))
        self.assertEqual(len(info['samples']), 1)
        s0 = info['samples'][0]
        self.assertEqual(s0['name'], 'Only')
        self.assertAlmostEqual(s0['pixel_size_um'], 0.25, places=9)
        self.assertEqual(s0['bit_depth'], 12)
        self.assertEqual([c['name'] for c in s0['channels']], ['mCherry'])
        dmin, dmax = s0['channels'][0]['display_min'], s0['channels'][0]['display_max']
        p1, p99 = [float(x) for x in np.percentile(arr.astype(np.float64), [1, 99])]
        self.assertEqual(dmin, max(0, int(math.floor(p1))))
        self.assertGreaterEqual(dmax, p99)
        root, ids = parse_svg(out)
        self.assertEqual([k for k in ids if k.startswith('merge-')], [])
        self.assertNotIn('chlabel-merge', ids)
        self.assertEqual(svg_text(ids['chlabel-1']), 'mCherry')
        self.assertEqual(svg_text(ids['name-1']), 'Only')
        texts = [el for el in root.iter() if local_tag(el.tag) == 'text']
        self.assertEqual(len(texts), 2 * 1 + 1)
        self.assertEqual(svg_text(ids['scalelabel-1']), '5 µm')
        rep = af.audit(str(inp), str(out))
        self.assertEqual(rep.issues, [])
        self.assertTrue(rep.ok)
        with Image.open(out / 'figure.png') as im:
            pw = im.size[0]
        self.assertLessEqual(abs(pw - 8.3 / 2.54 * 300.0), 2.5)

    def test_four_samples_width_83(self):
        tmp = _mkroot('four')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        inp = tmp / 'input'
        inp.mkdir()
        specs = [('A', 'a.tif', 48, 64, 0.065, 11), ('B', 'b.tif', 96, 96, 0.5, 12),
                 ('C', 'c.tif', 80, 80, 0.25, 13), ('D', 'd.tif', 100, 60, 0.16, 14)]
        for nm, fn, w, h, px, seed in specs:
            rs = np.random.RandomState(seed)
            write_tiff(inp / fn, [blob_image(rs, h, w, base=200.0, amp=1400.0, bits=12),
                                  blob_image(rs, h, w, base=300.0, amp=900.0, bits=12)])
            (inp / (fn[:-4] + '.json')).write_text(json.dumps({
                'PhysicalSizeX': px, 'PhysicalSizeXUnit': 'µm', 'SignificantBits': 12,
                'Channels': [{'Name': 'DAPI', 'EmissionWavelength': 450},
                             {'Name': 'GFP', 'EmissionWavelength': 520}]}), encoding='utf-8')
        write_figure_json(inp, 8.3, [(nm, fn) for nm, fn, *_ in specs])
        out = tmp / 'output'
        mf.build_figure(str(inp), str(out))
        info = json.loads((out / 'figure_info.json').read_text('utf-8'))
        self.assertEqual([s['name'] for s in info['samples']], ['A', 'B', 'C', 'D'])
        self.assertEqual([s['pixel_size_um'] for s in info['samples']],
                         [0.065, 0.5, 0.25, 0.16])
        shared = {}
        for s in info['samples']:
            self.assertEqual([c['name'] for c in s['channels']], ['DAPI', 'GFP'])
            for c in s['channels']:
                shared.setdefault(c['name'], set()).add((c['display_min'], c['display_max']))
        for nm in ('DAPI', 'GFP'):
            self.assertEqual(len(shared[nm]), 1, msg=nm)
        root, ids = parse_svg(out)
        self.assertEqual({k for k in ids if re.fullmatch(r'merge-\d+', k)},
                         {'merge-1', 'merge-2', 'merge-3', 'merge-4'})
        self.assertEqual(len([k for k in ids if re.fullmatch(r'img-\d+-\d+', k)]), 8)
        texts = [el for el in root.iter() if local_tag(el.tag) == 'text']
        self.assertEqual(len(texts), 2 * 4 + 2 + 1)
        rep = af.audit(str(inp), str(out))
        self.assertEqual(rep.issues, [])
        self.assertTrue(rep.ok)
        labels = {d['sample']: d['label'] for d in rep.metrics['scalebars']}
        self.assertEqual(labels, {'A': '500 nm', 'B': '10 µm', 'C': '5 µm', 'D': '5 µm'})
        for d in rep.metrics['scalebars']:
            self.assertGreaterEqual(d['ratio'], 0.08 - 1e-9)
            self.assertLessEqual(d['ratio'], 0.40 + 1e-9)
            self.assertLess(d['rel_error'], 1e-3)
        with Image.open(out / 'figure.png') as im:
            pw = im.size[0]
        self.assertLessEqual(abs(pw - 8.3 / 2.54 * 300.0), 2.5)

    def test_determinism_all_outputs(self):
        inp, out, _px, _res = small_fixture()
        tmp = _mkroot('det')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        out2 = tmp / 'out2'
        mf.build_figure(str(inp), str(out2))
        for fn in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json', 'result.json'):
            a = (out / fn).read_bytes()
            b = (out2 / fn).read_bytes()
            self.assertEqual(a, b, msg='non-deterministic output: ' + fn)

    def test_embedded_png_matches_linear_lut(self):
        inp, out, px, res = small_fixture()
        root, ids = parse_svg(out)
        info = json.loads((out / 'figure_info.json').read_text('utf-8'))
        luts = {c['name']: (c['display_min'], c['display_max'])
                for c in info['samples'][0]['channels']}
        norms = {}
        for k, nm in enumerate(['DAPI', 'GFP'], start=1):
            got = decode_embedded(ids['img-1-%d' % k]).astype(np.float32)
            raw = px[nm].astype(np.float32)
            self.assertEqual(got.shape, (48, 64, 3))
            self.assertLessEqual(float(np.abs(got[..., 0] - got[..., 1]).max()), 1.0)
            self.assertLessEqual(float(np.abs(got[..., 1] - got[..., 2]).max()), 1.0)
            dmin, dmax = luts[nm]
            norm = np.clip((raw - dmin) / float(dmax - dmin), 0.0, 1.0)
            norms[nm] = norm
            diff = float(np.abs(got[..., 0] - norm * 255.0).max())
            self.assertLessEqual(diff, 2.5, '%s diff=%.3f' % (nm, diff))
            mae_ok = float(np.abs(got[..., 0] - norm * 255.0).mean())
            mae_flip = float(np.abs(got[..., 0] - norm[::-1, :] * 255.0).mean())
            self.assertLess(mae_ok, 1.5)
            self.assertGreater(mae_flip, mae_ok + 1.0)
        mgot = decode_embedded(ids['merge-1']).astype(np.float32)
        self.assertEqual(mgot.shape, (48, 64, 3))
        rgb = np.zeros((48, 64, 3), dtype=np.float32)
        for nm, color in (('DAPI', (0.0, 0.0, 1.0)), ('GFP', (0.0, 1.0, 0.0))):
            for ci in range(3):
                if color[ci]:
                    rgb[..., ci] += norms[nm] * color[ci]
        np.clip(rgb, 0.0, 1.0, out=rgb)
        mdiff = float(np.abs(mgot - rgb * 255.0).max())
        self.assertLessEqual(mdiff, 2.5, 'merge diff=%.3f' % mdiff)
        self.assertLess(float(mgot[..., 0].max()), 2.0)

    def test_fictional_demo_report(self):
        tmp = _mkroot('demo')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        summary = mdc.run_report(str(tmp))
        self.assertTrue(summary['fictional_demo'])
        self.assertTrue(summary['audit_ok'], summary['audit_issues'][:3])
        self.assertEqual(summary['audit_failed'], 0)
        self.assertGreaterEqual(summary['audit_checks'], 120)
        self.assertEqual(summary['warnings'], [])
        mc = summary['mapping_check']
        self.assertEqual(mc['gray_panels_checked'], 8)
        self.assertEqual(mc['merge_panels_checked'], 2)
        self.assertLessEqual(mc['gray_max_abs_diff_8bit'], 2.5)
        self.assertLessEqual(mc['merge_max_abs_diff_8bit'], 2.5)
        nv = summary['naive_vs_skill']
        self.assertEqual(nv['naive_mapping_wrong_cells'], 4)
        self.assertEqual(nv['mapping_total_cells'], 8)
        self.assertEqual(nv['mapping_detail'], {'Control': '0/4', 'siRNA': '4/4'})
        self.assertEqual(nv['naive_lut_differing_channels'], 4)
        self.assertGreater(nv['naive_lut_max_span_rel_diff'], 0.2)
        for side in ('Control', 'siRNA'):
            self.assertGreater(nv['naive_clip_fraction_0_255'][side], 0.5)
        for v in nv['skill_clip_fraction_shared_lut'].values():
            self.assertLess(v, 0.05)
        self.assertLess(nv['skill_scalebar_max_rel_err'], 1e-3)
        for side in ('Control', 'siRNA'):
            self.assertGreater(nv['naive_scalebar'][side]['naive_fixed20um_at_25pct_rel_err'], 1.0)
            self.assertGreater(nv['naive_scalebar'][side]['naive_10px_as_10um_rel_err'], 1.0)
        am = summary['audit_metrics']
        self.assertEqual([d['label'] for d in am['scalebars']], ['5 µm', '5 µm'])
        self.assertLessEqual(abs(am['png_size'][0] - 17.1 / 2.54 * 300.0), 2.5)
        self.assertEqual(am['svg_text_elements'], 9)
        self.assertEqual(set(summary['files_bytes'].keys()),
                         {'figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json', 'result.json'})
        for fn in ('figure.svg', 'figure.pdf', 'figure.png'):
            self.assertGreater(summary['files_bytes'][fn], 10000)


class TestErrorsAndTamper(unittest.TestCase):

    @staticmethod
    def _run(argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = mf.main(argv)
        return rc, err.getvalue()

    def test_input_error_exit_codes(self):
        tmp = _mkroot('err')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        rc, err = self._run([])
        self.assertEqual(rc, 2)
        self.assertIn('usage', err)
        d = tmp / 'empty'
        d.mkdir()
        out = tmp / 'out_empty'
        rc, err = self._run([str(d), str(out)])
        self.assertEqual(rc, 2)
        self.assertIn('input error', err)
        self.assertIn('figure.json', err)
        self.assertFalse((out / 'figure.svg').exists())
        d = tmp / 'badjson'
        d.mkdir()
        (d / 'figure.json').write_text('{bad', encoding='utf-8')
        rc, err = self._run([str(d), str(tmp / 'out_badjson')])
        self.assertEqual(rc, 2)
        self.assertIn('figure.json', err)
        d = tmp / 'notif'
        d.mkdir()
        write_figure_json(d, 17.1, [('A', 'nope.tif')])
        rc, err = self._run([str(d), str(tmp / 'out_notif')])
        self.assertEqual(rc, 2)
        self.assertIn('nope.tif', err)
        d = tmp / 'nometa'
        d.mkdir()
        write_tiff(d / 'a.tif', [np.zeros((8, 8), dtype=np.uint16)])
        write_figure_json(d, 17.1, [('A', 'a.tif')])
        rc, err = self._run([str(d), str(tmp / 'out_nometa')])
        self.assertEqual(rc, 2)
        self.assertIn('OME-XML', err)
        self.assertIn('JSON', err)
        d = tmp / 'badside'
        d.mkdir()
        write_tiff(d / 'b.tif', [np.zeros((8, 8), dtype=np.uint16)])
        (d / 'b.json').write_text(json.dumps({'Channels': [{'Name': 'D'}]}), encoding='utf-8')
        write_figure_json(d, 17.1, [('B', 'b.tif')])
        rc, err = self._run([str(d), str(tmp / 'out_badside')])
        self.assertEqual(rc, 2)
        self.assertIn('PhysicalSizeX', err)
        d = tmp / 'ok'
        d.mkdir()
        rs = np.random.RandomState(1)
        write_tiff(d / 'ok.tif', [blob_image(rs, 32, 40, bits=12, amp=900.0)])
        (d / 'ok.json').write_text(json.dumps({
            'PhysicalSizeX': 0.2, 'PhysicalSizeXUnit': 'µm', 'SignificantBits': 12,
            'Channels': [{'Name': 'DAPI', 'EmissionWavelength': 450}]}), encoding='utf-8')
        write_figure_json(d, 8.3, [('OK', 'ok.tif')])
        out_ok = tmp / 'out_ok'
        rc, err = self._run([str(d), str(out_ok)])
        self.assertEqual(rc, 0, err)
        self.assertEqual(err, '')
        for fn in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json', 'result.json'):
            self.assertTrue((out_ok / fn).is_file(), msg=fn)

    def test_audit_detects_tampered_figure_info(self):
        inp, out, _px, _res = small_fixture()
        tmp = _mkroot('tamper_info')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        d1 = tmp / 't1'
        shutil.copytree(str(out), str(d1))
        p = d1 / 'figure_info.json'
        info = json.loads(p.read_text('utf-8'))
        ch = info['samples'][0]['channels'][0]
        dmin, dmax = ch['display_min'], ch['display_max']
        ch['display_max'] = dmin + 1 if dmax != dmin + 1 else dmin + 2
        p.write_text(json.dumps(info), encoding='utf-8')
        rep = af.audit(str(inp), str(d1))
        self.assertFalse(rep.ok)
        self.assertTrue(any('lut matches pipeline' in i for i in rep.issues), rep.issues[:5])
        self.assertTrue(any('lut max>=p99' in i for i in rep.issues), rep.issues[:5])
        d2 = tmp / 't2'
        shutil.copytree(str(out), str(d2))
        info = json.loads((d2 / 'figure_info.json').read_text('utf-8'))
        info['samples'][0]['pixel_size'] = info['samples'][0].pop('pixel_size_um')
        (d2 / 'figure_info.json').write_text(json.dumps(info), encoding='utf-8')
        rep2 = af.audit(str(inp), str(d2))
        self.assertFalse(rep2.ok)
        self.assertTrue(any('keys' in i for i in rep2.issues), rep2.issues[:5])

    def test_audit_detects_tampered_svg(self):
        inp, out, _px, _res = small_fixture()
        res = json.loads((out / 'result.json').read_text('utf-8'))
        label = res['samples'][0]['scalebar']['label']
        tmp = _mkroot('tamper_svg')
        self.addCleanup(shutil.rmtree, str(tmp), True)
        d1 = tmp / 's1'
        shutil.copytree(str(out), str(d1))
        svg = (d1 / 'figure.svg').read_text('utf-8')
        self.assertIn('>DAPI</text>', svg)
        (d1 / 'figure.svg').write_text(svg.replace('>DAPI</text>', '>CD99</text>'), encoding='utf-8')
        rep = af.audit(str(inp), str(d1))
        self.assertFalse(rep.ok)
        self.assertTrue(any('chlabel-1' in i for i in rep.issues), rep.issues[:5])
        d2 = tmp / 's2'
        shutil.copytree(str(out), str(d2))
        svg = (d2 / 'figure.svg').read_text('utf-8')
        needle = '>%s</text>' % label
        self.assertIn(needle, svg)
        alt = '3 µm' if label != '3 µm' else '7 µm'
        (d2 / 'figure.svg').write_text(svg.replace(needle, '>%s</text>' % alt), encoding='utf-8')
        rep2 = af.audit(str(inp), str(d2))
        self.assertFalse(rep2.ok)
        self.assertTrue(any(('scale length error' in i) or ('scale label' in i) for i in rep2.issues),
                        rep2.issues[:5])


if __name__ == '__main__':
    unittest.main()
