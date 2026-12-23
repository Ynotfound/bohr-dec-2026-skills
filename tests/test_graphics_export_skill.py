"""Unit tests for the graphics-export skill package (S06).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_graphics_export_skill.py -v

The tests run the real export_artwork.py on the fictional demo assets in a
temporary directory and re-measure the written files with the package's own
measurement functions and with Pillow / PyMuPDF directly.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / 'skills' / 'graphics-export'
TOOL = SKILL / 'export_artwork.py'
FIG_MIXED = SKILL / 'assets' / 'figures' / 'demo_mixed.py'
FIG_VECTOR = SKILL / 'assets' / 'figures' / 'demo_vector.py'
REQS = SKILL / 'assets' / 'requirements'

EXPORT_CASES = [
    ('pdf_embed', FIG_MIXED, REQS / 'pdf_embed.json'),
    ('pdf_outline', FIG_MIXED, REQS / 'pdf_outline.json'),
    ('eps_embed', FIG_MIXED, REQS / 'eps_embed.json'),
    ('eps_outline', FIG_MIXED, REQS / 'eps_outline.json'),
    ('tiff_lzw_rgb', FIG_MIXED, REQS / 'tiff_lzw_rgb.json'),
    ('tiff_cmyk', FIG_MIXED, REQS / 'tiff_cmyk.json'),
    ('tiff_gray_lzw', FIG_MIXED, REQS / 'tiff_gray_lzw.json'),
]


def _run(cmd, timeout=150):
    return subprocess.run(cmd, capture_output=True, encoding='utf8', errors='replace', timeout=timeout)


def _load_skill_module():
    if str(SKILL) not in sys.path:
        sys.path.insert(0, str(SKILL))
    import export_artwork
    return export_artwork


class GraphicsExportSkillTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='gxtest-'))
        cls.runs = {}
        for name, fig, req_path in EXPORT_CASES:
            cls._export(name, fig, req_path)
        # vector-only PDF with a height cap below the natural height (~58 mm)
        req = json.loads((REQS / 'pdf_embed.json').read_text('utf8'))
        req.update({'file_name': 'Vec.pdf', 'width_mm': 89, 'max_height_mm': 45})
        req_path = cls.tmp / 'vec_height_cap.json'
        req_path.write_text(json.dumps(req), encoding='utf8')
        cls._export('vec_height_cap', FIG_VECTOR, req_path)
        # naive baseline (plain fig.savefig) for the contrast test
        cls.baseline_out = cls.tmp / 'naive_pdf_embed'
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(SKILL / 'scripts' / 'gx_demo.py'),
                   'baseline', str(FIG_MIXED), str(REQS / 'pdf_embed.json'), str(cls.baseline_out)])
        cls.baseline_rc = cp.returncode
        cls.baseline_err = cp.stderr

    @classmethod
    def _export(cls, name, fig, req_path):
        out_dir = cls.tmp / name
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(TOOL), str(req_path), str(fig), str(out_dir)])
        req = json.loads(Path(req_path).read_text('utf8'))
        pf = out_dir / 'preflight.json'
        pre = json.loads(pf.read_text('utf8')) if pf.exists() else None
        cls.runs[name] = {'rc': cp.returncode, 'stdout': cp.stdout, 'stderr': cp.stderr,
                          'out': out_dir, 'req': req, 'pre': pre,
                          'file': out_dir / req['file_name']}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- helpers -------------------------------------------------------

    def preflight(self, name):
        run = self.runs[name]
        self.assertEqual(run['rc'], 0, run['stderr'][-800:])
        self.assertIsNotNone(run['pre'], 'preflight.json missing for ' + name)
        self.assertTrue(run['file'].is_file(), 'exported file missing for ' + name)
        return run['pre']

    def assertAllPass(self, name):
        pre = self.preflight(name)
        failed = {k: v for k, v in pre['checks'].items() if not v['pass']}
        self.assertTrue(pre['all_pass'], json.dumps(failed))
        self.assertEqual(pre['all_pass'], all(c['pass'] for c in pre['checks'].values()))
        for key, c in pre['checks'].items():
            self.assertEqual(set(c), {'required', 'measured', 'pass'}, key)
            self.assertIsInstance(c['pass'], bool, key)
        return pre

    # ---- package / documentation --------------------------------------

    def test_package_layout(self):
        required = ['SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt',
                    'export_artwork.py', 'agents/openai.yaml', 'references/contract.md',
                    'references/rules.md', 'references/measurement.md',
                    'scripts/gx_audit.py', 'scripts/gx_demo.py', 'assets/sample_case.json',
                    'assets/figures/demo_mixed.py', 'assets/figures/demo_vector.py']
        for rel in required:
            self.assertTrue((SKILL / rel).is_file(), rel)
        self.assertEqual(len(list((SKILL / 'assets' / 'requirements').glob('*.json'))), 7)
        files = [p for p in SKILL.rglob('*') if p.is_file()]
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        forbidden = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf',
                     '.docx', '.pptx', '.xlsx'}
        total = 0
        for p in files:
            rel = p.relative_to(SKILL)
            self.assertNotIn('__pycache__', rel.parts, str(rel))
            self.assertNotIn(p.suffix.lower(), forbidden, str(rel))
            b = p.read_bytes()
            self.assertLessEqual(len(b), 500 * 1024, str(rel))
            self.assertFalse(b.startswith(b'\xef\xbb\xbf'), 'BOM in ' + str(rel))
            b.decode('utf8')
            total += len(b)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        src = TOOL.read_text('utf8')
        compile(src, str(TOOL), 'exec')
        self.assertIn("if __name__ == '__main__':", src)

    def test_skill_frontmatter(self):
        text = (SKILL / 'SKILL.md').read_text('utf8')
        self.assertTrue(text.startswith('---\n'))
        fm = text.split('---', 2)[1]
        keys = {}
        for line in fm.splitlines():
            if line.strip():
                k, _, v = line.partition(':')
                keys[k.strip()] = v.strip()
        self.assertEqual(sorted(keys), ['description', 'name'])
        self.assertEqual(keys['name'], 'graphics-export')
        self.assertGreater(len(keys['description']), 40)
        self.assertIn('preflight', keys['description'])
        for word in ('何时使用', '工作流程', 'export_artwork.py', 'preflight.json', 'result.json',
                     'references/contract.md', 'references/rules.md', 'references/measurement.md'):
            self.assertIn(word, text)

    def test_docs_contract(self):
        sub = (SKILL / 'SUBMISSION.md').read_text('utf8')
        for heading in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(heading, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        url = (SKILL / 'GITHUB_URL.txt').read_text('utf8').splitlines()
        self.assertEqual(len(url), 2)
        self.assertEqual(url[0], 'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-export')
        self.assertEqual(url[1], 'SKILL.md')
        lic = (SKILL / 'LICENSE.txt').read_text('utf8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        yaml = (SKILL / 'agents' / 'openai.yaml').read_text('utf8')
        for key in ('display_name:', 'short_description:', 'default_prompt:'):
            self.assertIn(key, yaml)
        for doc in ('references/contract.md', 'references/rules.md', 'references/measurement.md'):
            self.assertGreater(len((SKILL / doc).read_text('utf8')), 1500, doc)

    def test_requirements_contract(self):
        keys = {'journal', 'file_name', 'format', 'width_mm', 'max_height_mm', 'dpi',
                'color_mode', 'compression', 'transparency_allowed', 'fonts',
                'min_line_width_pt', 'max_file_size_mb'}
        ext = {'TIFF': '.tif', 'PDF': '.pdf', 'EPS': '.eps'}
        for p in sorted(REQS.glob('*.json')):
            req = json.loads(p.read_text('utf8'))
            self.assertEqual(set(req), keys, p.name)
            self.assertIn(req['format'], ('TIFF', 'PDF', 'EPS'), p.name)
            self.assertTrue(req['file_name'].lower().endswith(ext[req['format']]), p.name)
            self.assertTrue(300 <= req['dpi'] <= 1200, p.name)
            self.assertIsInstance(req['transparency_allowed'], bool, p.name)
            if req['format'] == 'TIFF':
                self.assertIn(req['color_mode'], ('RGB', 'CMYK', 'Grayscale'), p.name)
                self.assertIn(req['compression'], ('LZW', None), p.name)
                self.assertIsNone(req['fonts'], p.name)
                self.assertIsNone(req['min_line_width_pt'], p.name)
            else:
                self.assertIn(req['fonts'], ('embed', 'outline'), p.name)
                self.assertGreater(req['min_line_width_pt'], 0, p.name)
                self.assertIsNone(req['color_mode'], p.name)
                self.assertIsNone(req['compression'], p.name)
        case = json.loads((SKILL / 'assets' / 'sample_case.json').read_text('utf8'))
        self.assertIn('case_id', case)

    # ---- CLI errors ----------------------------------------------------

    def test_usage_errors(self):
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(TOOL)])
        self.assertEqual(cp.returncode, 2)
        self.assertIn('usage:', cp.stderr)
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(TOOL), 'only-one'])
        self.assertEqual(cp.returncode, 2)

    def test_requirement_validation_errors(self):
        good = json.loads((REQS / 'pdf_embed.json').read_text('utf8'))
        cases = []
        bad = dict(good)
        bad.pop('width_mm')
        cases.append((bad, 'missing field'))
        bad = dict(good)
        bad['format'] = 'SVG'
        cases.append((bad, 'unsupported format'))
        bad = dict(good)
        bad['fonts'] = None
        cases.append((bad, 'needs fonts'))
        bad = dict(good)
        bad['format'] = 'TIFF'
        bad['color_mode'] = None
        cases.append((bad, 'needs color_mode'))
        for i, (req, needle) in enumerate(cases):
            rp = self.tmp / ('bad_req_%d.json' % i)
            rp.write_text(json.dumps(req), encoding='utf8')
            out = self.tmp / ('bad_out_%d' % i)
            cp = _run([sys.executable, '-B', '-X', 'utf8', str(TOOL), str(rp), str(FIG_MIXED), str(out)])
            self.assertEqual(cp.returncode, 2, needle)
            self.assertIn('export_artwork: ERROR:', cp.stderr)
            self.assertIn(needle, cp.stderr)
            self.assertFalse((out / 'preflight.json').exists())

    def test_bad_figure_script_error(self):
        no_fn = self.tmp / 'no_make_figure.py'
        no_fn.write_text('import matplotlib.pyplot as plt\n\n\ndef other():\n    return plt.figure()\n', encoding='utf8')
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(TOOL), str(REQS / 'pdf_embed.json'),
                   str(no_fn), str(self.tmp / 'out_no_fn')])
        self.assertEqual(cp.returncode, 2)
        self.assertIn('export_artwork: ERROR:', cp.stderr)
        self.assertIn('make_figure', cp.stderr)
        boom = self.tmp / 'boom_figure.py'
        boom.write_text('def make_figure():\n    raise RuntimeError("boom-synthetic")\n', encoding='utf8')
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(TOOL), str(REQS / 'pdf_embed.json'),
                   str(boom), str(self.tmp / 'out_boom')])
        self.assertEqual(cp.returncode, 2)
        self.assertIn('boom-synthetic', cp.stderr)

    # ---- PDF -----------------------------------------------------------

    def test_pdf_embed(self):
        run = self.runs['pdf_embed']
        pre = self.assertAllPass('pdf_embed')
        self.assertEqual(pre['file'], 'Fig2.pdf')
        self.assertEqual(sorted(pre['checks']), sorted(['format', 'width_mm', 'height_mm',
                         'fonts', 'min_line_width_pt', 'dpi', 'transparency', 'file_size_mb']))
        c = pre['checks']
        self.assertEqual(c['format']['measured'], 'PDF')
        self.assertLessEqual(abs(c['width_mm']['measured'] - 89.0), 0.5)
        self.assertLessEqual(c['height_mm']['measured'], 240.0)
        self.assertIn('Type0', c['fonts']['measured'])
        self.assertGreaterEqual(c['min_line_width_pt']['measured'], 0.5)
        self.assertGreaterEqual(c['dpi']['measured'], 600.0)
        self.assertEqual(c['transparency']['measured'], 'none')
        self.assertLessEqual(c['file_size_mb']['measured'], 5.0)
        self.assertTrue(run['file'].read_bytes().startswith(b'%PDF-'))
        ea = _load_skill_module()
        m = ea.measure_pdf(run['file'])
        self.assertEqual(m['pages'], 1)
        self.assertEqual(m['transparency'], 'none')
        self.assertTrue(m['has_text'])
        self.assertGreaterEqual(m['text_len'], 5)
        self.assertTrue(m['fonts'])
        self.assertTrue(all(f['embedded'] for f in m['fonts']))
        self.assertTrue(all(f['type'] != 'Type3' for f in m['fonts']))
        self.assertGreaterEqual(m['min_line_width_pt'], 0.5 - 1e-6)
        self.assertTrue(m['has_images'])
        self.assertGreaterEqual(m['min_image_dpi'], 600.0 - 1e-6)
        self.assertAlmostEqual(m['width_mm'], c['width_mm']['measured'], places=1)

    def test_pdf_embed_text_and_vector(self):
        import fitz
        doc = fitz.open(str(self.runs['pdf_embed']['file']))
        try:
            page = doc[0]
            text = page.get_text()
            for token in ('time (s)', 'amplitude (mV)', 'Synthetic demo', 'peak 3.1'):
                self.assertIn(token, text)
            drawings = page.get_drawings()
            self.assertGreater(len(drawings), 10, 'expected vector drawings')
            strokes = [d for d in drawings if 's' in str(d.get('type'))]
            self.assertTrue(strokes)
            self.assertGreaterEqual(min(float(d['width']) for d in strokes if float(d.get('width') or 0) > 0), 0.5 - 1e-6)
        finally:
            doc.close()

    def test_pdf_outline(self):
        run = self.runs['pdf_outline']
        pre = self.assertAllPass('pdf_outline')
        self.assertEqual(sorted(pre['checks']), sorted(['format', 'width_mm', 'height_mm',
                         'fonts', 'min_line_width_pt', 'dpi', 'transparency', 'file_size_mb']))
        c = pre['checks']
        self.assertEqual(c['fonts']['measured'], 'outline')
        self.assertEqual(c['transparency']['measured'], 'none')
        self.assertGreaterEqual(c['dpi']['measured'], 600.0)
        self.assertGreaterEqual(c['min_line_width_pt']['measured'], 0.5)
        ea = _load_skill_module()
        m = ea.measure_pdf(run['file'])
        self.assertEqual(m['pages'], 1)
        self.assertEqual(m['fonts'], [])
        self.assertFalse(m['has_text'])
        self.assertEqual(m['text_len'], 0)
        self.assertEqual(m['transparency'], 'none')
        self.assertGreaterEqual(m['min_image_dpi'], 600.0 - 1e-6)
        self.assertGreaterEqual(m['min_line_width_pt'], 0.5 - 1e-6)
        import fitz
        doc = fitz.open(str(run['file']))
        try:
            self.assertGreater(len(doc[0].get_drawings()), 10)
        finally:
            doc.close()

    def test_pdf_outline_render_matches_embed(self):
        import fitz

        def raster(path):
            doc = fitz.open(str(path))
            try:
                pix = doc[0].get_pixmap(dpi=100, colorspace=fitz.csRGB, alpha=False)
                return pix.width, pix.height, pix.samples
            finally:
                doc.close()

        wa, ha, sa = raster(self.runs['pdf_embed']['file'])
        wb, hb, sb = raster(self.runs['pdf_outline']['file'])
        self.assertEqual((wa, ha), (wb, hb))
        idx = list(range(0, len(sa), 11))
        cnt = float(len(idx))
        nonwhite = sum(1 for i in idx if sa[i] < 245) / cnt
        mismatch = sum(1 for i in idx if abs(sa[i] - sb[i]) > 40) / cnt
        self.assertGreater(nonwhite, 0.03, 'page should not be blank')
        self.assertLess(mismatch, 0.03, 'outline render differs from embedded-font render')

    # ---- EPS -----------------------------------------------------------

    def test_eps_embed(self):
        run = self.runs['eps_embed']
        pre = self.assertAllPass('eps_embed')
        self.assertEqual(sorted(pre['checks']), sorted(['format', 'width_mm', 'height_mm',
                         'fonts', 'min_line_width_pt', 'dpi', 'transparency', 'file_size_mb']))
        c = pre['checks']
        self.assertEqual(c['format']['measured'], 'EPS')
        self.assertLessEqual(abs(c['width_mm']['measured'] - 120.0), 0.5)
        self.assertLessEqual(c['height_mm']['measured'], 90.0)
        self.assertEqual(c['fonts']['measured'], 'TrueType')
        self.assertGreaterEqual(c['min_line_width_pt']['measured'], 0.75)
        self.assertGreaterEqual(c['dpi']['measured'], 300.0)
        self.assertEqual(c['transparency']['measured'], 'none')
        raw = run['file'].read_bytes()
        self.assertTrue(raw.startswith(b'%!PS-Adobe-3.0 EPSF-3.0'))
        self.assertIn(b'%%HiResBoundingBox:', raw)
        self.assertIn(b'/FontType 42', raw)
        ea = _load_skill_module()
        m = ea.measure_eps(run['file'])
        self.assertEqual(m['pages'], 1)
        self.assertTrue(m['fonts'])
        self.assertTrue(all(f['embedded'] for f in m['fonts']))
        self.assertTrue(m['has_text'])
        self.assertGreaterEqual(m['min_line_width_pt'], 0.75 - 1e-6)
        self.assertTrue(m['has_images'])
        self.assertGreaterEqual(m['min_image_dpi'], 300.0 - 1e-6)

    def test_eps_outline(self):
        run = self.runs['eps_outline']
        pre = self.assertAllPass('eps_outline')
        c = pre['checks']
        self.assertEqual(c['fonts']['measured'], 'outline')
        self.assertGreaterEqual(c['dpi']['measured'], 300.0)
        self.assertGreaterEqual(c['min_line_width_pt']['measured'], 0.75)
        self.assertLessEqual(c['height_mm']['measured'], 90.0)
        raw = run['file'].read_bytes()
        self.assertTrue(raw.startswith(b'%!PS-Adobe-3.0 EPSF-3.0'))
        self.assertIn(b'%%HiResBoundingBox:', raw)
        self.assertNotIn(b'/FontType', raw)
        self.assertIn(b'colorimage', raw)
        ea = _load_skill_module()
        m = ea.measure_eps(run['file'])
        self.assertEqual(m['pages'], 1)
        self.assertEqual(m['fonts'], [])
        self.assertFalse(m['has_text'])
        self.assertTrue(m['has_images'])
        self.assertGreaterEqual(m['min_image_dpi'], 300.0 - 1e-6)
        self.assertGreaterEqual(m['min_line_width_pt'], 0.75 - 1e-6)
        self.assertAlmostEqual(m['height_mm'], c['height_mm']['measured'], places=1)

    # ---- TIFF ----------------------------------------------------------

    def test_tiff_lzw_rgb(self):
        from PIL import Image
        run = self.runs['tiff_lzw_rgb']
        pre = self.assertAllPass('tiff_lzw_rgb')
        self.assertEqual(sorted(pre['checks']), sorted(['format', 'width_mm', 'height_mm', 'dpi',
                         'color_mode', 'compression', 'transparency', 'file_size_mb']))
        c = pre['checks']
        self.assertEqual(c['format']['measured'], 'TIFF')
        self.assertEqual(c['color_mode']['measured'], 'RGB')
        self.assertEqual(c['compression']['measured'], 'LZW')
        self.assertLessEqual(abs(c['dpi']['measured'] - 300.0), 0.5)
        self.assertEqual(c['transparency']['measured'], 'none')
        self.assertLessEqual(abs(c['width_mm']['measured'] - 89.0), 0.5)
        self.assertLessEqual(c['height_mm']['measured'], 240.0)
        im = Image.open(str(run['file']))
        try:
            self.assertEqual(im.format, 'TIFF')
            self.assertEqual(im.mode, 'RGB')
            self.assertEqual(getattr(im, 'n_frames', 1), 1)
            self.assertEqual(im.info.get('compression'), 'tiff_lzw')
            dpi = im.info.get('dpi')
            self.assertAlmostEqual(float(dpi[0]), 300.0, places=1)
            self.assertAlmostEqual(float(dpi[1]), 300.0, places=1)
            px_w, px_h = im.size
            self.assertAlmostEqual(px_w / 300.0 * 25.4, 89.0, delta=0.5)
            self.assertAlmostEqual(px_h / 300.0 * 25.4, c['height_mm']['measured'], delta=0.1)
            # white background from white compositing; no alpha anywhere
            self.assertEqual(im.getpixel((1, 1)), (255, 255, 255))
            self.assertEqual(im.getpixel((px_w - 2, 1)), (255, 255, 255))
        finally:
            im.close()

    def test_tiff_cmyk_uncompressed_allowed_transparency(self):
        from PIL import Image
        run = self.runs['tiff_cmyk']
        pre = self.assertAllPass('tiff_cmyk')
        self.assertEqual(sorted(pre['checks']), sorted(['format', 'width_mm', 'height_mm', 'dpi',
                         'color_mode', 'file_size_mb']))
        c = pre['checks']
        self.assertEqual(c['color_mode']['measured'], 'CMYK')
        self.assertNotIn('transparency', c)   # transparency_allowed == true
        self.assertNotIn('compression', c)    # compression == null
        im = Image.open(str(run['file']))
        try:
            self.assertEqual(im.mode, 'CMYK')
            self.assertEqual(getattr(im, 'n_frames', 1), 1)
            self.assertEqual(im.info.get('compression'), 'raw')
            self.assertAlmostEqual(float(im.info['dpi'][0]), 300.0, places=1)
        finally:
            im.close()

    def test_tiff_gray_lzw(self):
        from PIL import Image
        run = self.runs['tiff_gray_lzw']
        pre = self.assertAllPass('tiff_gray_lzw')
        c = pre['checks']
        self.assertEqual(c['color_mode']['measured'], 'Grayscale')
        self.assertEqual(c['compression']['measured'], 'LZW')
        self.assertAlmostEqual(c['dpi']['measured'], 450.0, delta=0.5)
        self.assertLessEqual(abs(c['width_mm']['measured'] - 60.0), 0.5)
        self.assertLessEqual(c['height_mm']['measured'], 80.0)
        im = Image.open(str(run['file']))
        try:
            self.assertEqual(im.mode, 'L')
            self.assertEqual(im.info.get('compression'), 'tiff_lzw')
            self.assertAlmostEqual(float(im.info['dpi'][0]), 450.0, places=1)
        finally:
            im.close()

    # ---- geometry / transparency units --------------------------------

    def test_vector_height_cap(self):
        pre = self.assertAllPass('vec_height_cap')
        c = pre['checks']
        self.assertEqual(sorted(c), sorted(['format', 'width_mm', 'height_mm', 'fonts',
                         'min_line_width_pt', 'transparency', 'file_size_mb']))
        self.assertLessEqual(c['height_mm']['measured'], 45.0)
        self.assertGreater(c['height_mm']['measured'], 20.0)
        self.assertLessEqual(abs(c['width_mm']['measured'] - 89.0), 0.5)
        self.assertIn('Type0', c['fonts']['measured'])
        self.assertNotIn('dpi', c)   # vector-only page has no embedded bitmap
        self.assertGreaterEqual(c['min_line_width_pt']['measured'], 0.5)

    def test_flatten_alpha_white_composite(self):
        ea = _load_skill_module()
        import matplotlib
        matplotlib.use('Agg', force=True)
        import numpy as np
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(3.6, 2.0), dpi=100)
        # semi-transparent artists sit on disjoint regions, so the flattened
        # figure must render pixel-identically over the white page
        pc = ax.fill_between([0.0, 0.4], [0, 0], [1, 1], color=(0.2, 0.4, 0.6), alpha=0.5, linewidth=0)
        bar = ax.bar([0.75], [0.4], width=0.3, color=(0.2, 0.4, 0.6, 0.4), alpha=0.5, edgecolor='none')[0]
        line, = ax.plot([1.0, 1.2], [0.0, 0.5], color=(1.0, 0.0, 0.0), lw=1.5, alpha=0.5)
        hidden, = ax.plot([1.0, 1.2], [0.5, 0.0], color=(0.0, 0.0, 1.0), lw=1.5, alpha=0.0)
        title = ax.set_title('t', color=(0.0, 0.0, 0.0), alpha=0.25)
        ax.scatter([1.4, 1.6], [0.3, 0.8], s=40, color=(0.1, 0.5, 0.2), alpha=0.4, edgecolors='none')
        ax.imshow(np.linspace(0, 1, 16).reshape(4, 4), extent=(1.9, 2.3, 1.5, 1.9), alpha=0.5)
        fig.canvas.draw()
        before = np.asarray(fig.canvas.buffer_rgba()).astype(np.int16)
        ea.flatten_alpha(fig)
        # attribute-level expectations: alpha overrides colour alpha (matplotlib rule)
        fc = pc.get_facecolors()[0]
        self.assertAlmostEqual(fc[0], 0.2 * 0.5 + 0.5, places=6)
        self.assertAlmostEqual(fc[1], 0.4 * 0.5 + 0.5, places=6)
        self.assertAlmostEqual(fc[2], 0.6 * 0.5 + 0.5, places=6)
        self.assertEqual(fc[3], 1.0)
        self.assertIsNone(pc.get_alpha())
        bc = bar.get_facecolor()
        self.assertAlmostEqual(bc[0], 0.2 * 0.5 + 0.5, places=6)
        self.assertEqual(bc[3], 1.0)
        self.assertEqual(bar.get_edgecolor()[3], 0.0)   # 'none' edge stays unpainted
        self.assertIsNone(bar.get_alpha())
        lc = line.get_color()
        self.assertAlmostEqual(lc[0], 1.0 * 0.5 + 0.5, places=6)
        self.assertAlmostEqual(lc[1], 0.5, places=6)
        self.assertEqual(lc[3], 1.0)
        self.assertIsNone(line.get_alpha())
        self.assertEqual(hidden.get_color()[3], 0.0)
        self.assertAlmostEqual(title.get_color()[0], 0.75, places=6)
        # the flattened figure must render like the original over a white page
        fig.canvas.draw()
        after = np.asarray(fig.canvas.buffer_rgba()).astype(np.int16)
        self.assertEqual(before.shape, after.shape)
        self.assertEqual(int(after[..., 3].min()), 255)
        self.assertLessEqual(int(np.abs(before - after).max()), 3)
        plt.close(fig)
        # Semi-transparent stroke over a semi-transparent face is the one place
        # where opaque flattening differs from matplotlib's double compositing:
        # the difference must stay on the polygon boundary.
        fig2, ax2 = plt.subplots(figsize=(3.0, 2.0), dpi=100)
        ax2.fill_between([0, 1, 2], [0, 0, 0], [1, 1, 1], color=(0.2, 0.4, 0.6), alpha=0.5)
        fig2.canvas.draw()
        b2 = np.asarray(fig2.canvas.buffer_rgba()).astype(np.int16)
        ea.flatten_alpha(fig2)
        fig2.canvas.draw()
        a2 = np.asarray(fig2.canvas.buffer_rgba()).astype(np.int16)
        d2 = np.abs(b2 - a2).max(axis=2)
        self.assertLess(float((d2 > 3).mean()), 0.05)
        self.assertLessEqual(int(d2.max()), 45)
        plt.close(fig2)

    # ---- audit tools / baseline ---------------------------------------

    def test_audit_verify_tamper_assemble_inspect(self):
        audit = SKILL / 'scripts' / 'gx_audit.py'
        out = self.runs['pdf_embed']['out']
        file = self.runs['pdf_embed']['file']
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(audit), 'inspect', str(file)])
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        info = json.loads(cp.stdout)
        self.assertEqual(info['kind'], 'PDF')
        self.assertEqual(info['pages'], 1)
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(audit), 'verify',
                   str(out / 'preflight.json'), str(file)])
        self.assertEqual(cp.returncode, 0, cp.stdout[-800:] + cp.stderr[-300:])
        rep = json.loads(cp.stdout)
        self.assertTrue(rep['ok'], rep['problems'])
        tampered = json.loads((out / 'preflight.json').read_text('utf8'))
        tampered['checks']['width_mm']['measured'] = 91.5
        tampered['checks']['fonts']['measured'] = 'TrueType'
        tp = self.tmp / 'tampered_preflight.json'
        tp.write_text(json.dumps(tampered), encoding='utf8')
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(audit), 'verify', str(tp), str(file)])
        self.assertEqual(cp.returncode, 1)
        rep = json.loads(cp.stdout)
        self.assertFalse(rep['ok'])
        joined = ' '.join(rep['problems'])
        self.assertIn('width_mm', joined)
        self.assertIn('fonts', joined)
        flipped = json.loads((out / 'preflight.json').read_text('utf8'))
        flipped['checks']['transparency']['pass'] = False
        fp = self.tmp / 'flipped_preflight.json'
        fp.write_text(json.dumps(flipped), encoding='utf8')
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(audit), 'verify', str(fp), str(file)])
        self.assertEqual(cp.returncode, 1)
        res_dir = self.tmp / 'res'
        cp = _run([sys.executable, '-B', '-X', 'utf8', str(audit), 'assemble',
                   str(SKILL / 'assets' / 'sample_case.json'), str(out / 'preflight.json'), str(res_dir)])
        self.assertEqual(cp.returncode, 0, cp.stderr[-400:])
        res = json.loads((res_dir / 'result.json').read_text('utf8'))
        case = json.loads((SKILL / 'assets' / 'sample_case.json').read_text('utf8'))
        for k, v in case.items():
            self.assertEqual(res[k], v, k)
        self.assertEqual(res['case_id'], 'demo-pdf-embed')
        self.assertEqual(res['status'], 'pass')
        self.assertTrue(res['all_pass'])
        self.assertIsInstance(res['uncertainty'], list)
        self.assertTrue(res['uncertainty'])
        self.assertTrue(any('no external software' in u for u in res['uncertainty']))

    def test_demo_baseline_naive(self):
        self.assertEqual(self.baseline_rc, 0, self.baseline_err[-500:])
        pre = json.loads((self.baseline_out / 'naive_preflight.json').read_text('utf8'))
        self.assertFalse(pre['all_pass'])
        c = pre['checks']
        self.assertFalse(c['width_mm']['pass'])
        self.assertFalse(c['fonts']['pass'])
        self.assertIn('Type3', c['fonts']['measured'])
        self.assertFalse(c['min_line_width_pt']['pass'])
        self.assertFalse(c['transparency']['pass'])
        self.assertFalse(c['dpi']['pass'])
        self.assertTrue((self.baseline_out / 'Fig2.pdf').is_file())


if __name__ == '__main__':
    unittest.main()
