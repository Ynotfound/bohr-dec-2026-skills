#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for the graphics-battery skill (synthetic data only).

Run from the repository root:
  python -B -X utf8 -m unittest discover -s tests -p "test_graphics_battery_skill.py" -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / 'skills' / 'graphics-battery'
SCRIPTS_DIR = SKILL_DIR / 'scripts'
for _p in (str(SKILL_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import demo_bench  # noqa: E402
import make_samples  # noqa: E402
import plot_cycles  # noqa: E402
import verify_figure  # noqa: E402

HAS_MPL = importlib.util.find_spec('matplotlib') is not None
TEXT_EXTS = {'.md', '.txt', '.py', '.yaml', '.csv', '.json', '.svg'}
FORBIDDEN_EXTS = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg',
                  '.pdf', '.docx', '.pptx', '.xlsx'}
SENSITIVE_PATTERNS = [
    re.compile(r'(?<![A-Za-z0-9])[A-Za-z]:[\\/]'),
    re.compile(r'/mnt/[a-z]/', re.IGNORECASE),
    re.compile('/' + 'home/', re.IGNORECASE),
    re.compile('/' + 'users/', re.IGNORECASE),
    re.compile(r'(?i)\bTOKEN\s*='),
    re.compile(r'(?i)\bPASSWORD\s*='),
    re.compile(r'(?i)\bSECRET\s*='),
    re.compile(r'\bsk-[A-Za-z0-9_-]{16,}'),
    re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
]


def _skill_text_files():
    files = []
    for path in sorted(SKILL_DIR.rglob('*')):
        if path.is_file():
            files.append(path)
    return files


def _renderer_env_impl(renderer):
    old = os.environ.get('PLOT_CYCLES_RENDERER')
    if renderer is None:
        os.environ.pop('PLOT_CYCLES_RENDERER', None)
    else:
        os.environ['PLOT_CYCLES_RENDERER'] = renderer
    try:
        yield
    finally:
        if old is None:
            os.environ.pop('PLOT_CYCLES_RENDERER', None)
        else:
            os.environ['PLOT_CYCLES_RENDERER'] = old


def _renderer_env(renderer):
    return contextlib.contextmanager(_renderer_env_impl)(renderer)


def _run_scenario(base_dir, name, renderer='stdlib', sub='out'):
    data = make_samples.scenario(name)
    base = Path(base_dir)
    base.mkdir(parents=True, exist_ok=True)
    csv_path = base / (name + '.csv')
    req_path = base / (name + '_request.json')
    out_dir = base / sub
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path.write_text(data['csv'], encoding='utf-8', newline='\n')
    req_path.write_text(json.dumps(data['request'], ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8', newline='\n')
    with _renderer_env(renderer):
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = plot_cycles.main([str(csv_path), str(req_path), str(out_dir)])
    metrics = None
    mp = out_dir / 'metrics.json'
    if mp.is_file():
        metrics = json.loads(mp.read_text(encoding='utf-8'))
    return code, out_dir, metrics, data


def _svg_ids(svg_path):
    root = ET.parse(str(svg_path)).getroot()
    return [el.get('id') for el in root.iter() if el.get('id')]


class GraphicsBatterySkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._mpl_cfg = None
        if HAS_MPL and not os.environ.get('MPLCONFIGDIR'):
            cls._mpl_cfg = tempfile.mkdtemp(prefix='gb-mplcfg-')
            os.environ['MPLCONFIGDIR'] = cls._mpl_cfg

    @classmethod
    def tearDownClass(cls):
        if cls._mpl_cfg:
            shutil.rmtree(cls._mpl_cfg, ignore_errors=True)

    # ------------------------------------------------------------------
    # packaging and hygiene
    # ------------------------------------------------------------------
    def test_required_files_and_layout(self):
        required = [
            'SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt',
            'plot_cycles.py',
            'references/rules.md', 'references/contract.md',
            'scripts/make_samples.py', 'scripts/verify_figure.py', 'scripts/demo_bench.py',
            'assets/NOTE.md', 'assets/example.csv', 'assets/example_request.json',
            'assets/example_dual.csv', 'assets/example_dual_request.json',
            'agents/openai.yaml', '示例出图/figure.svg', '示例出图/metrics.json',
        ]
        for rel in required:
            self.assertTrue((SKILL_DIR / rel).is_file(), 'missing file: %s' % rel)

    def test_github_url_and_license_and_submission_sections(self):
        lines = (SKILL_DIR / 'GITHUB_URL.txt').read_text(encoding='utf-8').splitlines()
        self.assertEqual(lines[0],
                         'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-battery')
        self.assertEqual(lines[1], 'SKILL.md')
        lic = (SKILL_DIR / 'LICENSE.txt').read_text(encoding='utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        sub = (SKILL_DIR / 'SUBMISSION.md').read_text(encoding='utf-8')
        for section in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(section, sub)
        self.assertIn('自造样例，不代表官方评分', sub)

    def test_skill_frontmatter_and_triggers(self):
        text = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('---\n'))
        fm = text.split('---', 2)[1]
        self.assertRegex(fm, r'(?m)^name:\s*graphics-battery\s*$')
        self.assertRegex(fm, r'(?m)^description:')
        self.assertRegex(text, r'[\u4e00-\u9fff]')
        for token in ('matplotlib', 'plot_cycles.py', 'figure.svg', '充放电',
                      '循环', '不插值', 'mAh g⁻¹'):
            self.assertIn(token, text, 'SKILL.md missing key guidance token: %s' % token)

    def test_no_sensitive_or_forbidden_strings(self):
        for path in _skill_text_files():
            if path.suffix.lower() not in TEXT_EXTS:
                continue
            text = path.read_text(encoding='utf-8')
            for pat in SENSITIVE_PATTERNS:
                m = pat.search(text)
                self.assertIsNone(m, 'sensitive pattern %r in %s: %r'
                                  % (pat.pattern, path.relative_to(SKILL_DIR).as_posix(),
                                     m.group(0) if m else ''))

    def test_file_hygiene_limits(self):
        files = _skill_text_files()
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        total = 0
        for path in files:
            rel = path.relative_to(SKILL_DIR).as_posix()
            self.assertNotIn('__pycache__', path.parts, 'cache dir shipped: %s' % rel)
            self.assertNotIn(path.suffix.lower(), FORBIDDEN_EXTS,
                             'forbidden file type shipped: %s' % rel)
            size = path.stat().st_size
            self.assertLessEqual(size, 500 * 1024, 'file exceeds 500KB: %s' % rel)
            total += size
            path.read_text(encoding='utf-8')
        self.assertLessEqual(total, 2 * 1024 * 1024, 'skill dir exceeds 2MB')

    def test_assets_match_generator(self):
        expected = make_samples.asset_files()
        self.assertEqual(sorted(expected.keys()),
                         ['example.csv', 'example_dual.csv', 'example_dual_request.json',
                          'example_request.json'])
        for name, text in expected.items():
            shipped = (SKILL_DIR / 'assets' / name).read_text(encoding='utf-8')
            self.assertEqual(shipped, text, 'asset out of sync: %s' % name)

    # ------------------------------------------------------------------
    # sample generator
    # ------------------------------------------------------------------
    def test_all_scenarios_generate_expected(self):
        self.assertEqual(make_samples.SCENARIO_NAMES,
                         ['example', 'dual_chinese_wide', 'no_step_current_sign',
                          'negative_discharge_mV', 'partial_missing',
                          'charge_base_retention'])
        for name in make_samples.SCENARIO_NAMES:
            data = make_samples.scenario(name)
            lines = [ln for ln in data['csv'].splitlines() if ln.strip()]
            self.assertGreater(len(lines), 10, name)
            exp = data['expected']
            req = data['request']
            self.assertEqual(exp['name'], name)
            caps = {row[0]: row for row in exp['caps']}
            self.assertEqual(sorted(caps.keys()), sorted(exp['cycles_present']))
            base = req['retention_base_cycle']
            ret = dict(exp['retention_points'])
            self.assertIn(base, ret, name)
            self.assertAlmostEqual(ret[base], 100.0, places=6)
            for cyc, val in exp['ce_points']:
                self.assertGreater(val, 0.0)
                self.assertLess(val, 150.0)
            requested = list(req['cycles'])
            skipped = [row[0] for row in exp['skipped_cycles']]
            self.assertEqual(sorted(set(exp['plotted_cycles']) | set(skipped)),
                             sorted(set(requested)))
            self.assertFalse(set(exp['plotted_cycles']) & set(skipped))

    # ------------------------------------------------------------------
    # rendering: matplotlib and stdlib
    # ------------------------------------------------------------------
    def test_example_stdlib_output_verifies(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'example', 'stdlib')
            self.assertEqual(code, 0)
            self.assertEqual(metrics['renderer'], 'stdlib')
            self.assertIsNone(metrics['outputs']['png'])
            self.assertFalse((out / 'figure.png').exists())
            report = verify_figure.verify_figure(out, data['expected'])
            self.assertTrue(report['ok'], report['failures'])
            self.assertGreater(report['checks'], 200)

    @unittest.skipUnless(HAS_MPL, 'matplotlib not installed')
    def test_example_matplotlib_output_verifies(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'example', None)
            self.assertEqual(code, 0)
            self.assertEqual(metrics['renderer'], 'matplotlib')
            self.assertEqual(metrics['outputs']['png'], 'figure.png')
            self.assertTrue((out / 'figure.png').is_file())
            report = verify_figure.verify_figure(out, data['expected'])
            self.assertTrue(report['ok'], report['failures'])
            self.assertEqual(report['failures'], [])

    def test_all_scenarios_both_renderers_verify(self):
        modes = ['stdlib'] + ([None] if HAS_MPL else [])
        for renderer in modes:
            for name in make_samples.SCENARIO_NAMES:
                with self.subTest(renderer=renderer or 'matplotlib', scenario=name):
                    with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
                        code, out, metrics, data = _run_scenario(td, name, renderer)
                        self.assertEqual(code, 0)
                        if renderer == 'stdlib':
                            self.assertEqual(metrics['renderer'], 'stdlib')
                        report = verify_figure.verify_figure(out, data['expected'])
                        self.assertTrue(report['ok'], report['failures'])
                        for key in ('charge_capacity_mAh_g', 'discharge_capacity_mAh_g'):
                            got = {r['cycle']: r[key] for r in metrics['cycle_metrics']}
                            exp = {row[0]: (row[1] if key.startswith('charge') else row[2])
                                   for row in data['expected']['caps']}
                            self.assertEqual(sorted(got), sorted(exp))
                            for cyc, ev in exp.items():
                                if ev is None:
                                    self.assertIsNone(got[cyc])
                                else:
                                    self.assertAlmostEqual(got[cyc], ev, delta=0.002)

    def test_width_cm_stacked_and_wide(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            _, out_n, _, _ = _run_scenario(td, 'example', 'stdlib', 'narrow')
            _, out_w, _, _ = _run_scenario(td, 'dual_chinese_wide', 'stdlib', 'wide')

            def size(out):
                root = ET.parse(str(out / 'figure.svg')).getroot()
                return (float(root.get('width').replace('pt', '')),
                        float(root.get('height').replace('pt', '')))
            wn, hn = size(out_n)
            ww, hw = size(out_w)
            self.assertAlmostEqual(wn, 8.3 * 72.0 / 2.54, delta=0.16)
            self.assertAlmostEqual(ww, 17.1 * 72.0 / 2.54, delta=0.16)
            self.assertAlmostEqual(ww / wn, 17.1 / 8.3, delta=0.01)
            self.assertGreater(hn, hw)

    def test_curve_gids_and_point_counts_partial(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'partial_missing', 'stdlib')
            self.assertEqual(code, 0)
            ids = set(_svg_ids(out / 'figure.svg'))
            curves = {k: v['points'] for k, v in metrics['curves'].items()}
            self.assertEqual(sorted(curves.keys()),
                             ['chg-1', 'chg-2', 'chg-3', 'dchg-1', 'dchg-2', 'dchg-5'])
            self.assertEqual(curves['chg-1'], 9)
            self.assertEqual(curves['dchg-1'], 6)
            self.assertEqual(curves['chg-2'], 7)
            self.assertEqual(curves['dchg-2'], 5)
            self.assertEqual(curves['chg-3'], 9)
            self.assertEqual(curves['dchg-5'], 6)
            for gid in curves:
                self.assertIn(gid, ids)
            self.assertNotIn('chg-5', ids)
            self.assertNotIn('dchg-3', ids)
            labels = sorted(g for g in ids if g.startswith('cyclabel-'))
            self.assertEqual(labels, ['cyclabel-1', 'cyclabel-2', 'cyclabel-3', 'cyclabel-5'])
            # cycle 5 has a single charge row -> no charge capacity, discharge kept
            caps = {r['cycle']: r for r in metrics['cycle_metrics']}
            self.assertIsNone(caps[5]['charge_capacity_mAh_g'])
            self.assertAlmostEqual(caps[5]['discharge_capacity_mAh_g'], 300.0, delta=0.002)
            # cycle 3 discharge curve invalid but capacity still reported
            self.assertAlmostEqual(caps[3]['discharge_capacity_mAh_g'], 305.0, delta=0.002)
            self.assertEqual([p['cycle'] for p in metrics['retention']['points']], [1, 2, 3, 5])
            self.assertEqual([p['cycle'] for p in metrics['coulombic_efficiency']['points']],
                             [1, 2, 3])

    def test_missing_requested_cycle_no_residue(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'example', 'stdlib')
            self.assertEqual(code, 0)
            ids = set(_svg_ids(out / 'figure.svg'))
            self.assertNotIn('cyclabel-9', ids)
            self.assertNotIn('chg-9', ids)
            self.assertNotIn('dchg-9', ids)
            self.assertEqual(metrics['skipped_cycles'],
                             [{'cycle': 9, 'reason': 'absent_in_data'}])
            self.assertEqual(metrics['plotted']['cycles'], [1, 2, 5])
            self.assertTrue(any('9' in w for w in metrics['warnings']))
            code, out2, metrics2, _ = _run_scenario(td, 'dual_chinese_wide', 'stdlib', 'wide')
            self.assertEqual(code, 0)
            ids2 = set(_svg_ids(out2 / 'figure.svg'))
            self.assertEqual(metrics2['plotted']['cycles'], [1, 2, 5])
            self.assertNotIn('cyclabel-7', ids2)
            self.assertNotIn('cyclabel-4', ids2)
            self.assertNotIn('chg-4', ids2)
            self.assertNotIn('dchg-4', ids2)
            # cycle 4 misses charge: both CE and charge-based retention omit it
            self.assertNotIn(4, [p['cycle'] for p in metrics2['coulombic_efficiency']['points']])
            self.assertNotIn(4, [p['cycle'] for p in metrics2['retention']['points']])
            self.assertEqual([p['cycle'] for p in metrics2['retention']['points']], [1, 2, 3, 5])

    def test_retention_charge_definition_and_base(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'charge_base_retention', 'stdlib')
            self.assertEqual(code, 0)
            self.assertEqual(metrics['config']['retention_of'], 'charge')
            self.assertEqual(metrics['config']['retention_base_cycle'], 2)
            self.assertEqual(metrics['retention']['of'], 'charge')
            self.assertEqual(metrics['retention']['base_cycle'], 2)
            expected_charge = {row[0]: row[1] for row in data['expected']['caps']}
            self.assertAlmostEqual(metrics['retention']['base_capacity_mAh_g'],
                                   expected_charge[2], delta=0.002)
            got = {p['cycle']: p['value'] for p in metrics['retention']['points']}
            exp = dict(data['expected']['retention_points'])
            self.assertEqual(sorted(got), sorted(exp))
            for cyc, val in exp.items():
                self.assertAlmostEqual(got[cyc], val, delta=0.003)
            self.assertAlmostEqual(got[2], 100.0, delta=1e-6)
            self.assertGreater(got[1], 100.0)
            self.assertLess(got[5], 100.0)

    def test_coulombic_efficiency_charge_over_discharge(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'dual_chinese_wide', 'stdlib')
            self.assertEqual(code, 0)
            self.assertEqual(metrics['config']['coulombic_efficiency'], 'charge/discharge')
            ce = {p['cycle']: p['value'] for p in metrics['coulombic_efficiency']['points']}
            exp = dict(data['expected']['ce_points'])
            caps = {row[0]: row for row in data['expected']['caps']}
            self.assertEqual(sorted(ce), sorted(exp))
            for cyc, val in exp.items():
                self.assertAlmostEqual(ce[cyc], val, delta=0.003)
                inverse = caps[cyc][2] / caps[cyc][1] * 100.0
                self.assertGreater(abs(ce[cyc] - inverse), 1.0)
            self.assertNotIn(4, ce)

    def test_missing_base_cycle_warns_and_skips(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            data = make_samples.scenario('example')
            req = dict(data['request'])
            req['retention_base_cycle'] = 42
            base = Path(td)
            csv_path = base / 'example.csv'
            req_path = base / 'req.json'
            out_dir = base / 'out'
            csv_path.write_text(data['csv'], encoding='utf-8', newline='\n')
            req_path.write_text(json.dumps(req, ensure_ascii=False), encoding='utf-8')
            with _renderer_env('stdlib'):
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    code = plot_cycles.main([str(csv_path), str(req_path), str(out_dir)])
            self.assertEqual(code, 0)
            metrics = json.loads((out_dir / 'metrics.json').read_text(encoding='utf-8'))
            self.assertEqual(metrics['retention']['points'], [])
            self.assertEqual(metrics['status'], 'partial')
            self.assertTrue(any('42' in w and '容量保持率' in w for w in metrics['warnings']))
            report = verify_figure.verify_figure(out_dir)
            self.assertTrue(report['ok'], report['failures'])
            root = ET.parse(str(out_dir / 'figure.svg')).getroot()
            texts = [''.join(t.itertext()).strip() for t in root.iter()
                     if t.tag.rsplit('}', 1)[-1] == 'text']
            self.assertIn('No valid retention data', texts)

    def test_rest_excluded_and_cc_cv_concatenated(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'example', 'stdlib')
            self.assertEqual(code, 0)
            c1 = metrics['curves']['chg-1']
            d1 = metrics['curves']['dchg-1']
            self.assertEqual(c1['points'], 9)   # 5 CC rows + 4 CV rows, rest excluded
            self.assertEqual(d1['points'], 6)   # 6 discharge rows, rest excluded
            self.assertEqual(c1['start'][0], 0.0)
            self.assertEqual(c1['start'][1], 3.0)
            self.assertEqual(c1['end'][1], 3.8)
            self.assertEqual(d1['start'][0], 0.0)
            self.assertEqual(d1['end'][1], 2.8)
            exp_q1 = 1.03 + 0.05     # CC + CV capacity of cycle 1 (mAh)
            self.assertAlmostEqual(c1['end'][0], exp_q1 / 3.27e-3, delta=0.01)
            self.assertAlmostEqual(d1['end'][0], 1.07 / 3.27e-3, delta=0.01)
            self.assertEqual(metrics['missing']['rest_rows'], 33)
            root = ET.parse(str(out / 'figure.svg')).getroot()
            g = [el for el in root.iter() if el.get('id') == 'chg-1'][0]
            d = [c.get('d') for c in g if c.tag.rsplit('}', 1)[-1] == 'path'][0]
            moves = [cmd for cmd in re.findall(r'[ML]', d)]
            self.assertEqual(moves.count('M'), 1)
            self.assertEqual(moves.count('L'), 8)

    def test_unit_conversion_ah_mv_mg(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'negative_discharge_mV', 'stdlib')
            self.assertEqual(code, 0)
            mass_g = 1.8e-3
            caps = {r['cycle']: r for r in metrics['cycle_metrics']}
            self.assertAlmostEqual(caps[1]['charge_capacity_mAh_g'], (0.92 + 0.04) / mass_g,
                                   delta=0.01)
            self.assertAlmostEqual(caps[1]['discharge_capacity_mAh_g'], 0.95 / mass_g,
                                   delta=0.01)
            self.assertEqual(metrics['columns']['voltage']['unit'], 'mV')
            self.assertEqual(metrics['columns']['capacities'][0]['unit'], 'Ah')
            c1 = metrics['curves']['chg-1']
            d1 = metrics['curves']['dchg-1']
            self.assertAlmostEqual(c1['end'][1], 3.8, delta=0.01)
            self.assertAlmostEqual(d1['end'][1], 2.8, delta=0.01)
            self.assertTrue(all(r['discharge_capacity_mAh_g'] > 0
                                for r in metrics['cycle_metrics']))

    def test_determinism_stdlib_and_matplotlib(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code1, out1, _, _ = _run_scenario(td, 'example', 'stdlib', 's1')
            code2, out2, _, _ = _run_scenario(td, 'example', 'stdlib', 's2')
            self.assertEqual((code1, code2), (0, 0))
            self.assertEqual((out1 / 'figure.svg').read_bytes(),
                             (out2 / 'figure.svg').read_bytes())
            self.assertEqual((out1 / 'metrics.json').read_bytes(),
                             (out2 / 'metrics.json').read_bytes())
            if HAS_MPL:
                code3, out3, _, _ = _run_scenario(td, 'example', None, 'm1')
                code4, out4, _, _ = _run_scenario(td, 'example', None, 'm2')
                self.assertEqual((code3, code4), (0, 0))
                self.assertEqual((out3 / 'figure.svg').read_bytes(),
                                 (out4 / 'figure.svg').read_bytes())
                self.assertEqual((out3 / 'metrics.json').read_bytes(),
                                 (out4 / 'metrics.json').read_bytes())

    def test_verify_detects_tampering(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, _, _ = _run_scenario(td, 'example', 'stdlib')
            self.assertEqual(code, 0)
            base_svg = (out / 'figure.svg').read_text(encoding='utf-8')
            base_metrics = (out / 'metrics.json').read_text(encoding='utf-8')

            def tampered(tag, svg_text):
                d = Path(td) / ('t_' + tag)
                d.mkdir()
                (d / 'figure.svg').write_text(svg_text, encoding='utf-8', newline='\n')
                (d / 'metrics.json').write_text(base_metrics, encoding='utf-8', newline='\n')
                return verify_figure.verify_figure(d)

            # clean copy passes without expected report too
            self.assertTrue(tampered('clean', base_svg)['ok'])

            stale = base_svg.replace(
                '</svg>',
                '<g id="cyclabel-9"><text x="50" y="20" style="font-size: 5px; '
                "font-family: 'Arial', sans-serif; text-anchor: start\">9</text></g></svg>")
            r = tampered('stale', stale)
            self.assertFalse(r['ok'])
            self.assertTrue(any('cyclabel' in f for f in r['failures']), r['failures'])

            big = base_svg.replace('font-size: 6px', 'font-size: 9px', 1)
            r = tampered('big', big)
            self.assertFalse(r['ok'])
            self.assertTrue(any('font-size' in f for f in r['failures']), r['failures'])

            tick = base_svg.replace('>100</text>', '>250</text>', 1)
            self.assertNotEqual(tick, base_svg)
            r = tampered('tick', tick)
            self.assertFalse(r['ok'])

            renamed = base_svg.replace('id="retention"', 'id="retention_off"', 1)
            r = tampered('ret', renamed)
            self.assertFalse(r['ok'])
            self.assertTrue(any('retention' in f for f in r['failures']), r['failures'])

    # ------------------------------------------------------------------
    # benchmark helpers and error handling
    # ------------------------------------------------------------------
    def test_naive_baseline_scores_lower_than_ours(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            code, out, metrics, data = _run_scenario(td, 'example', 'stdlib')
            self.assertEqual(code, 0)
            items = demo_bench.build_items(data['expected'], data['request'])
            ours_pass, total, _ = demo_bench.score_predictions(
                demo_bench.ours_predict(metrics, data['request']), items)
            naive_pass, _, cats = demo_bench.score_predictions(
                demo_bench.naive_predict(data['csv'], data['request']), items)
            self.assertEqual(ours_pass, total)
            self.assertLess(naive_pass, ours_pass)
            self.assertLess(cats['capacity'][1], cats['capacity'][0])

    def test_error_handling_missing_column_and_bad_request(self):
        with tempfile.TemporaryDirectory(prefix='gb-test-') as td:
            base = Path(td)
            data = make_samples.scenario('example')
            bad_csv = base / 'bad.csv'
            bad_csv.write_text('Cycle ID,Step Type,Capacity (mAh)\n1,CC_Chg,1.0\n',
                               encoding='utf-8')
            req_path = base / 'req.json'
            req_path.write_text(json.dumps(data['request'], ensure_ascii=False),
                                encoding='utf-8')
            out1 = base / 'out1'
            with _renderer_env('stdlib'):
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    code = plot_cycles.main([str(bad_csv), str(req_path), str(out1)])
            self.assertEqual(code, 2)
            err1 = json.loads((out1 / 'metrics.json').read_text(encoding='utf-8'))
            self.assertEqual(err1['status'], 'error')
            self.assertIn('电压', err1['error'])

            good_csv = base / 'good.csv'
            good_csv.write_text(data['csv'], encoding='utf-8', newline='\n')
            bad_req = base / 'bad_req.json'
            bad_req.write_text('{not json', encoding='utf-8')
            out2 = base / 'out2'
            with _renderer_env('stdlib'):
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    code = plot_cycles.main([str(good_csv), str(bad_req), str(out2)])
            self.assertEqual(code, 2)
            err2 = json.loads((out2 / 'metrics.json').read_text(encoding='utf-8'))
            self.assertEqual(err2['status'], 'error')

    def test_shipped_example_figure_verifies(self):
        example_dir = SKILL_DIR / '示例出图'
        data = make_samples.scenario('example')
        # the shipped preview dir keeps text files only (no PNG in the package)
        report = verify_figure.verify_figure(example_dir, data['expected'],
                                             allow_missing_png=True)
        self.assertTrue(report['ok'], report['failures'])
        metrics = json.loads((example_dir / 'metrics.json').read_text(encoding='utf-8'))
        self.assertIn(metrics['renderer'], ('matplotlib', 'stdlib'))
        self.assertEqual(metrics['config']['width_cm'], 8.3)
        self.assertEqual(metrics['plotted']['cycles'], [1, 2, 5])


if __name__ == '__main__':
    unittest.main()
