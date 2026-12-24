"""Tests for the graphics-series skill package (deterministic, offline, stdlib plus optional Pillow)."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'skills' / 'graphics-series'
SCRIPTS = ROOT / 'scripts'
ASSETS = ROOT / 'assets'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import gs_case
import gs_icons
import gs_png
import gs_result
import gs_scene
import gs_style
import gs_verify
import series

PNG_SIG = b'\x89PNG\r\n\x1a\n'


def demo_case():
    return json.loads((ASSETS / 'case_demo.json').read_text(encoding='utf-8'))


def demo_parts():
    case = demo_case()
    style = series.build_style_from_case(case)
    scene = gs_case.adopt_case(case)
    mapping = gs_case.match_assets(scene, style)
    return case, style, scene, mapping


def svg_objects(root):
    return [e for e in root.iter() if 'gs-object' in (e.get('class') or '')]


def joined_texts(root, cls):
    return [''.join(e.itertext()) for e in root.iter() if cls in (e.get('class') or '')]


class GraphicsSeriesSkillTests(unittest.TestCase):

    def test_01_package_layout_and_docs(self):
        files = [p for p in ROOT.rglob('*') if p.is_file()]
        self.assertLessEqual(len(files), 50)
        total = 0
        allowed = {'.md', '.py', '.json', '.txt', '.yaml', '.yml'}
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            self.assertNotIn('__pycache__', p.parts, rel)
            self.assertIn(p.suffix.lower(), allowed, rel)
            size = p.stat().st_size
            self.assertLessEqual(size, 500 * 1024, rel)
            total += size
            p.read_text(encoding='utf-8')
        self.assertLessEqual(total, 2 * 1024 * 1024)
        for req in ('SKILL.md', 'SUBMISSION.md', 'GITHUB_URL.txt', 'LICENSE.txt', 'assets/case_demo.json'):
            self.assertTrue((ROOT / req).is_file(), req)
        skill_md = (ROOT / 'SKILL.md').read_text(encoding='utf-8')
        self.assertTrue(skill_md.startswith('---'))
        front = skill_md.split('---', 2)[1]
        self.assertIn('name: graphics-series', front)
        self.assertIn('description:', front)
        sub = (ROOT / 'SUBMISSION.md').read_text(encoding='utf-8')
        for heading in ('## 好任务', '## 好作品', '## 好效果'):
            self.assertIn(heading, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        lines = [x.strip() for x in (ROOT / 'GITHUB_URL.txt').read_text(encoding='utf-8').splitlines() if x.strip()]
        self.assertEqual(lines, ['https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-series', 'SKILL.md'])
        lic = (ROOT / 'LICENSE.txt').read_text(encoding='utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        stdlib = {'argparse', 'fnmatch', 'hashlib', 'json', 'math', 'os', 're', 'shutil', 'struct', 'subprocess', 'sys',
                  'tempfile', 'zlib', 'xml', 'PIL', 'gs_style', 'gs_icons', 'gs_case', 'gs_scene', 'gs_png',
                  'gs_verify', 'gs_result'}
        for py in sorted(SCRIPTS.glob('*.py')):
            text = py.read_text(encoding='utf-8')
            for m in re.finditer(r'^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)', text, re.M):
                self.assertIn(m.group(1), stdlib, py.name + ': ' + m.group(1))

    def test_02_style_defaults_contrast_and_validation(self):
        style = gs_style.build_style({}, case_id='t-default')
        self.assertEqual(style['schema'], gs_style.SCHEMA)
        self.assertTrue(set(gs_style.ROLES) <= set(style['palette'].keys()))
        self.assertEqual(gs_style.validate_style(style), [])
        pal = style['palette']
        self.assertGreaterEqual(gs_style.contrast(pal['text'], pal['background']), 4.5)
        self.assertGreaterEqual(gs_style.contrast(pal['muted'], pal['background']), 4.5)
        self.assertGreaterEqual(gs_style.contrast(pal['primary'], pal['background']), 3.0)
        self.assertGreaterEqual(gs_style.contrast(pal['accent'], pal['background']), 3.0)
        self.assertIn('Noto Sans SC', style['font']['stack'])
        self.assertEqual(style['canvas']['width'], 960)
        self.assertEqual(style['canvas']['height'], 540)
        self.assertEqual(style['icon']['mode'], 'flat-tint')
        self.assertEqual(style['rules']['direction'], 'lr')
        self.assertEqual(style['case_id'], 't-default')

    def test_03_style_colors_math(self):
        self.assertEqual(gs_style.hex_to_rgb('#2F6DB3'), (47, 109, 179))
        self.assertEqual(gs_style.rgb_to_hex((47, 109, 179)), '#2F6DB3')
        self.assertEqual(gs_style.normalize_color('#2F6DB3'), '#2F6DB3')
        short = gs_style.normalize_color('#abc')
        self.assertTrue(short.startswith('#') and len(short) == 7)
        low = gs_style.normalize_color('#2f6db3')
        self.assertEqual(low.upper(), '#2F6DB3')
        self.assertAlmostEqual(gs_style.contrast('#000000', '#FFFFFF'), 21.0, delta=0.5)
        self.assertEqual(gs_style.mix('#000000', '#FFFFFF', 0.0), '#000000')
        self.assertEqual(gs_style.mix('#000000', '#FFFFFF', 1.0), '#FFFFFF')
        self.assertGreater(gs_style.luminance('#FFFFFF'), gs_style.luminance('#808080'))
        self.assertGreater(gs_style.luminance('#808080'), gs_style.luminance('#000000'))

    def test_04_style_overrides_and_override_errors(self):
        case = demo_case()
        ov = series._parse_overrides(['palette.primary=#B03A2E', 'stroke.corner_radius=10', 'font.size_title=26',
                                      'palette_slots=primary,accent', 'rules.direction=tb', 'canvas.width=800'])
        style = series.build_style_from_case(case, overrides=ov)
        self.assertEqual(style['palette']['primary'], '#B03A2E')
        self.assertEqual(style['stroke']['corner_radius'], 10)
        self.assertEqual(style['font']['size_title'], 26)
        self.assertEqual(style['palette_slots'], ['primary', 'accent'])
        self.assertEqual(style['rules']['direction'], 'tb')
        self.assertEqual(style['canvas']['width'], 800)
        self.assertEqual(gs_style.validate_style(style), [])
        with self.assertRaises(series.CliError):
            series._parse_overrides(['badpair'])
        with self.assertRaises(series.CliError):
            series.build_style_from_case(case, overrides={'unknown.key': '1'})
        with self.assertRaises(series.CliError):
            series.build_style_from_case(case, overrides={'palette.primary': 'not-a-color'})

    def test_05_style_contrast_adjustment_recorded(self):
        raw = {'palette': {'primary': '#2F6DB3', 'background': '#FFFFFF', 'text': '#DDDDDD'}}
        style = gs_style.build_style(raw, case_id='contrast')
        pal = style['palette']
        self.assertEqual(pal['text'], '#DDDDDD')
        self.assertFalse(any(a.get('token') == 'palette.text' for a in style.get('adjustments') or []))
        self.assertTrue(any(c.get('token') == 'palette.text' for c in style.get('contrast_warnings') or []))
        self.assertEqual(gs_style.validate_style(style), [])
        raw2 = {'palette': {'primary': '#FFE066', 'background': '#FFFFFF'}}
        st2 = gs_style.build_style(raw2, case_id='derived')
        self.assertEqual(st2['palette']['primary'], '#FFE066')
        self.assertTrue(st2.get('adjustments'))
        self.assertEqual(gs_style.validate_style(st2), [])
        raw_re = {k: style[k] for k in ('palette', 'palette_slots', 'font', 'stroke', 'icon', 'canvas', 'rules')}
        st3 = gs_style.build_style(raw_re, case_id='contrast-re')
        for k in ('palette', 'font', 'stroke', 'icon', 'canvas', 'rules'):
            self.assertEqual(st3[k], style[k], k)

    def test_06_icon_library_match_and_fingerprint(self):
        self.assertGreaterEqual(len(gs_icons.ICONS), 20)
        self.assertEqual(gs_icons.match_icon('反应器'), 'reactor')
        self.assertEqual(gs_icons.match_icon('水泵'), 'pump')
        self.assertEqual(gs_icons.match_icon('传感器'), 'detector')
        self.assertEqual(gs_icons.match_icon('光源'), 'laser')
        self.assertEqual(gs_icons.resolve_icon_key(str(gs_icons.match_icon('qqzzxx') or 'generic')), 'generic')
        self.assertEqual(gs_icons.resolve_icon_key('no-such-icon-zzz'), 'generic')
        fp0 = gs_icons.icon_fingerprint('reactor')
        fp1 = gs_icons.icon_fingerprint('reactor', 'v1')
        self.assertNotEqual(fp0, fp1)
        self.assertEqual(fp0, gs_icons.icon_fingerprint('reactor', ''))
        self.assertEqual(len(fp0), 12)
        for key in gs_icons.ICONS:
            icon = gs_icons.get_icon(key)
            self.assertTrue(icon['prims'], key)
            self.assertIsNotNone(gs_icons.icon_extent(key), key)
    def test_07_adopt_demo_case(self):
        case, style, scene, mapping = demo_parts()
        self.assertEqual(scene['schema'], 'graphics-series.scene/1')
        self.assertEqual(scene['case_id'], 'demo-series-01')
        self.assertEqual(scene['direction'], 'lr')
        self.assertEqual(len(scene['figures']), 3)
        self.assertEqual(len(scene['assets']), 8)
        f1, f2, f3 = scene['figures']
        self.assertEqual([o['id'] for o in f1['objects']], ['lamp', 'reactor', 'pump', 'sensor'])
        self.assertEqual(f1['edges'][0], ['lamp', 'reactor', '照射'])
        self.assertEqual(len(f1['edges']), 3)
        counts = {o['id']: o['count'] for o in f2['objects']}
        self.assertEqual(counts['cell'], 2)
        self.assertEqual(counts['electrode'], 2)
        self.assertEqual(f2['cols'], 3)
        self.assertEqual(f3['layout'], 'row')
        self.assertEqual(f3['direction'], 'tb')
        self.assertTrue(scene['adopt_report'].get('heuristic'))

    def test_08_adopt_chinese_keys(self):
        zh_case = {
            'case_id': 'zh-01',
            '素材': [{'编号': 'mat-a', '名称': '反应器', '数量': 2}, {'编号': 'mat-b', '名称': '循环水泵'}],
            '图列表': [{
                '图号': 'tu-1', '标题': '图一', '图注': '中文键示例说明',
                '对象': [{'编号': 'a', '名称': '反应器', '素材': 'mat-a', '数量': 2},
                         {'编号': 'b', '名称': '循环水泵', '素材': 'mat-b'}],
                '连线': [['a', 'b', '连接']],
            }],
            '样式要求': {'配色': {'primary': '#2F6DB3'}, '字体': {'family': 'Noto Sans SC'}},
        }
        style = series.build_style_from_case(zh_case)
        self.assertEqual(style['palette']['primary'], '#2F6DB3')
        scene = gs_case.adopt_case(zh_case)
        self.assertEqual(scene['case_id'], 'zh-01')
        self.assertEqual(len(scene['figures']), 1)
        fig = scene['figures'][0]
        self.assertEqual(fig['id'], 'tu-1')
        self.assertEqual(fig['title'], '图一')
        self.assertEqual(fig['caption'], '中文键示例说明')
        self.assertEqual(fig['edges'], [['a', 'b', '连接']])
        objs = {o['id']: o for o in fig['objects']}
        self.assertEqual(objs['a']['count'], 2)
        self.assertEqual(objs['a']['asset'], 'mat-a')
        ids = [a['id'] for a in scene['assets']]
        self.assertEqual(ids, ['mat-a', 'mat-b'])
        self.assertTrue(scene['adopt_report'].get('heuristic'))
        mapping = gs_case.match_assets(scene, style)
        self.assertEqual(mapping['summary']['unresolved'], 0)
        rec = {m['object']: m for m in mapping['mappings']}
        self.assertEqual(rec['a']['asset'], 'mat-a')
        self.assertEqual(rec['a']['icon'], 'reactor')
        self.assertEqual(rec['b']['asset'], 'mat-b')
        self.assertEqual(rec['b']['icon'], 'pump')

    def test_09_adopt_empty_case_safe(self):
        scene = gs_case.adopt_case({})
        self.assertEqual(scene['figures'], [])
        self.assertEqual(scene['assets'], [])
        self.assertIn('adopt_report', scene)
        style = gs_style.build_style({}, case_id=None)
        self.assertEqual(gs_style.validate_style(style), [])
        mapping = gs_case.match_assets(scene, style)
        self.assertEqual(mapping['mappings'], [])
        self.assertEqual(mapping['unresolved'], [])
        self.assertEqual(mapping['summary']['objects'], 0)
        with self.assertRaises(ValueError):
            gs_case.adopt_case('not a dict')

    def test_10_map_demo_assets(self):
        case, style, scene, mapping = demo_parts()
        self.assertEqual(mapping['schema'], 'graphics-series.assets/1')
        summary = mapping['summary']
        self.assertEqual(summary['objects'], 11)
        self.assertEqual(summary['mapped'], 11)
        self.assertEqual(summary['unresolved'], 0)
        self.assertEqual(summary['assets_total'], 8)
        self.assertEqual(summary['assets_used'], 7)
        self.assertEqual(summary['assets_unused'], 1)
        led = {a['id']: a for a in mapping['assets']}
        self.assertTrue(led['asset-vial-unused']['unused'])
        self.assertEqual(led['asset-vial-unused']['used_total'], 0)
        self.assertEqual(led['asset-reactor']['used_total'], 4)
        self.assertEqual(sorted(led['asset-reactor']['used_by_figures']), ['fig1-flow', 'fig2-electrode', 'fig3-steps'])
        for rec in mapping['mappings']:
            self.assertEqual(rec['method'], 'explicit')
            self.assertIn(rec['icon'], gs_icons.ICONS)
            self.assertIn(rec['palette_slot'], style['palette_slots'])
        slots_by_asset = {}
        for rec in mapping['mappings']:
            slots_by_asset.setdefault(rec['asset'], set()).add((rec['icon'], rec['palette_slot']))
        for asset_id, pairs in slots_by_asset.items():
            self.assertEqual(len(pairs), 1, asset_id)

    def test_11_map_unresolved_and_quantity_warning(self):
        case = {
            'case_id': 'q-1',
            'assets': [{'id': 'asset-a', 'name': '反应器', 'count': 1}],
            'figures': [{'id': 'f1', 'title': 'T', 'objects': [
                {'id': 'o1', 'label': '反应器', 'asset': 'asset-a', 'count': 2},
                {'id': 'o2', 'label': 'zzqx-unknown-thing'},
            ], 'edges': []}],
        }
        style = gs_style.build_style(case)
        scene = gs_case.adopt_case(case)
        mapping = gs_case.match_assets(scene, style)
        self.assertEqual(len(mapping['unresolved']), 1)
        self.assertEqual(mapping['unresolved'][0]['object'], 'o2')
        self.assertEqual(mapping['summary']['mapped'], 1)
        self.assertEqual(mapping['summary']['unresolved'], 1)
        self.assertTrue(any('asset-a' in w and 'available' in w for w in mapping['warnings']))
        led = mapping['assets'][0]
        self.assertEqual(led['used_total'], 2)
        self.assertEqual(led['available'], 1)
    def test_12_render_deterministic_svg_and_png(self):
        case, style, scene, mapping = demo_parts()
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            m1 = gs_scene.render_dir(scene, style, mapping, t1, png='native')
            m2 = gs_scene.render_dir(scene, style, mapping, t2, png='native')
            self.assertEqual(m1['mode'], 'unified')
            self.assertEqual(len(m1['figures']), 3)
            self.assertTrue(os.path.isfile(os.path.join(t1, 'render_manifest.json')))
            for a, b in zip(m1['figures'], m2['figures']):
                self.assertEqual(a['svg_sha256'], b['svg_sha256'])
                self.assertEqual(a['png_sha256'], b['png_sha256'])
                data = Path(t1, a['svg']).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), a['svg_sha256'])
                text = data.decode('utf-8')
                self.assertNotIn('<script', text.lower())
                self.assertNotIn('<image', text.lower())
                root = ET.fromstring(text)
                self.assertTrue(root.tag.endswith('svg'))
                self.assertEqual(root.get('data-figure'), a['figure_id'])
                self.assertEqual(root.get('data-case'), 'demo-series-01')
                self.assertTrue(svg_objects(root))
                png = Path(t1, a['png']).read_bytes()
                self.assertTrue(png.startswith(PNG_SIG))
                self.assertEqual(a['png_backend'], 'native')
            fig1 = ET.fromstring(Path(t1, 'figures/fig1-flow.svg').read_text(encoding='utf-8'))
            self.assertEqual(joined_texts(fig1, 'gs-label'), ['光源', '反应器', '循环泵', '传感器'])
            self.assertEqual(joined_texts(fig1, 'gs-title'), ['图 1 光催化反应流程图'])
            icons = [e for e in fig1.iter() if 'gs-icon' in (e.get('class') or '')]
            self.assertEqual(len(icons), 4)
            self.assertTrue(all(e.get('data-glyph') for e in icons))

    def test_13_render_preserves_long_labels_and_clamps_count(self):
        long_label = '多行换行测试 Long Label With Several Words'
        long_caption = '这是一段用于检查自动换行是否逐字保留的虚构图注，包含中文、English words、数字 123 与标点，确保合并后的文本与原文完全一致。'
        case = {'case_id': 'wrap-1', 'figures': [{
            'id': 'f1', 'title': '换行测试', 'caption': long_caption, 'layout': 'grid', 'cols': 2,
            'objects': [{'id': 'a', 'label': long_label, 'asset': 'asset-a', 'count': 20}, {'id': 'b', 'label': '短标签'}],
        }], 'assets': [{'id': 'asset-a', 'name': '反应器'}]}
        style = gs_style.build_style(case)
        scene = gs_case.adopt_case(case)
        mapping = gs_case.match_assets(scene, style)
        self.assertTrue(any('clamped' in w for w in scene['adopt_report']['warnings']))
        with tempfile.TemporaryDirectory() as t:
            m = gs_scene.render_dir(scene, style, mapping, t, png='none')
            entry = m['figures'][0]
            self.assertIsNone(entry['png'])
            self.assertFalse(os.path.exists(os.path.join(t, 'figures', 'f1.png')))
            root = ET.fromstring(Path(t, entry['svg']).read_text(encoding='utf-8'))
            objs = svg_objects(root)
            inst = [o for o in objs if o.get('data-object') == 'a']
            self.assertEqual(len(inst), 12)
            self.assertEqual([o.get('data-instance') for o in inst], [str(i) for i in range(1, 13)])
            for o in inst:
                self.assertEqual(joined_texts(o, 'gs-label'), [long_label])
            self.assertEqual(joined_texts(root, 'gs-caption'), [long_caption])
            self.assertEqual(entry['object_count'], 13)

    def test_14_render_edge_skips_and_free_layout(self):
        case = {'case_id': 'free-1', 'figures': [
            {'id': 'f1', 'title': '自由布局', 'layout': 'free', 'objects': [
                {'id': 'a', 'label': '节点甲', 'x': 0.1, 'y': 0.2},
                {'id': 'b', 'label': '节点乙', 'x': 0.9, 'y': 0.8}],
             'edges': [['a', 'b', '连接'], ['a', 'ghost'], ['a', 'a']]},
            {'id': 'f2', 'title': '空图', 'layout': 'flow', 'objects': [], 'edges': [['x', 'y']]},
        ]}
        style = gs_style.build_style(case)
        scene = gs_case.adopt_case(case)
        mapping = gs_case.match_assets(scene, style)
        with tempfile.TemporaryDirectory() as t:
            m = gs_scene.render_dir(scene, style, mapping, t, png='none')
            e1, e2 = m['figures']
            self.assertEqual(e1['edges'], 1)
            self.assertEqual(len(e1['edge_skips']), 2)
            reasons = ' '.join(sk['reason'] for sk in e1['edge_skips'])
            self.assertIn('unknown', reasons)
            self.assertIn('zero', reasons)
            self.assertEqual(e2['edges'], 0)
            self.assertEqual(e2['edge_skips'], [])
            self.assertEqual(e2['object_count'], 0)
            self.assertEqual(len(m['figures']), 2)
            self.assertTrue(os.path.isfile(os.path.join(t, 'figures', 'f1.svg')))
            self.assertTrue(os.path.isfile(os.path.join(t, 'figures', 'f2.svg')))

    def test_15_png_native_backend_and_none(self):
        case, style, scene, mapping = demo_parts()
        doc = gs_scene.build_figure(scene, style, mapping, scene['figures'][0])
        b1, notes = gs_png.native_render_bytes(doc)
        b2, _ = gs_png.native_render_bytes(doc)
        self.assertEqual(b1, b2)
        self.assertTrue(b1.startswith(PNG_SIG))
        self.assertTrue(any('native' in n for n in notes))
        self.assertTrue(any('non-ASCII glyphs' in n for n in notes))
        with tempfile.TemporaryDirectory() as t:
            used, auto_notes = gs_png.render_png(doc, os.path.join(t, 'x.png'), backend='auto')
            self.assertIn(used, ('pillow', 'external', 'native'))
            self.assertTrue(os.path.isfile(os.path.join(t, 'x.png')))
            self.assertTrue(Path(t, 'x.png').read_bytes().startswith(PNG_SIG))
            with self.assertRaises(ValueError):
                gs_png.render_png(doc, os.path.join(t, 'y.png'), backend='bogus')
            with self.assertRaises(ValueError):
                gs_png.render_png(doc, os.path.join(t, 'z.png'), backend='none')
            native_path = os.path.join(t, 'n.png')
            used2, _ = gs_png.render_png(doc, native_path, backend='native')
            self.assertEqual(used2, 'native')
            self.assertEqual(Path(native_path).read_bytes(), b1)
    def test_16_verify_demo_output_passes(self):
        case, style, scene, mapping = demo_parts()
        with tempfile.TemporaryDirectory() as t:
            gs_scene.render_dir(scene, style, mapping, t, png='native')
            ver = gs_verify.verify_output(t, scene, style, mapping)
            self.assertEqual(ver['schema'], 'graphics-series.verify/1')
            self.assertEqual(ver['mode'], 'unified')
            self.assertEqual(ver['status'], 'passed')
            self.assertEqual(ver['failed'], [])
            m = ver['metrics']
            for k in ('palette_adherence_pct', 'font_adherence_pct', 'stroke_adherence_pct', 'radius_adherence_pct',
                      'glyph_consistency_pct', 'label_preservation_pct', 'count_preservation_pct', 'consistency_index'):
                self.assertEqual(m[k], 100.0, k)
            self.assertEqual(ver['counts']['expected_instances'], 13)
            self.assertEqual(ver['counts']['matched_instances'], 13)
            self.assertEqual(ver['counts']['expected_labels'], 13)
            self.assertEqual(ver['counts']['matched_labels'], 13)
            self.assertEqual(ver['counts']['extra_instances'], 0)
            self.assertEqual(ver['unresolved'], [])
            ids = [c['id'] for c in ver['checks']]
            for cid in ('manifest_present', 'figures_rendered', 'svg_xml_valid', 'svg_hashes', 'svg_hygiene',
                        'titles_present', 'png_previews', 'palette_locked', 'fonts_locked', 'strokes_locked',
                        'radii_locked', 'icons_consistent', 'counts_preserved', 'labels_preserved', 'assets_resolved'):
                self.assertIn(cid, ids)
            self.assertTrue(all(c['ok'] for c in ver['checks']))
            ver2 = gs_verify.verify_output(t, scene, style, mapping, require_png=False)
            self.assertEqual(ver2['status'], 'passed')

    def test_17_verify_detects_tampering(self):
        case, style, scene, mapping = demo_parts()
        with tempfile.TemporaryDirectory() as t:
            gs_scene.render_dir(scene, style, mapping, t, png='native')
            svg1 = Path(t, 'figures', 'fig1-flow.svg')
            text = svg1.read_text(encoding='utf-8')
            injected = ('<rect class="x" x="1" y="1" width="2" height="2" fill="#FF00FF" stroke="none"/>'
                        '<script>alert(1)</script>')
            text2 = text.replace('光源', '灯泡').replace('</svg>', injected + '</svg>')
            svg1.write_text(text2, encoding='utf-8', newline='\n')
            os.remove(os.path.join(t, 'figures', 'fig2-electrode.png'))
            ver = gs_verify.verify_output(t, scene, style, mapping)
            self.assertEqual(ver['status'], 'failed')
            for cid in ('svg_hashes', 'svg_hygiene', 'palette_locked', 'labels_preserved', 'png_previews'):
                self.assertIn(cid, ver['failed'], cid)
            self.assertLess(ver['metrics']['palette_adherence_pct'], 100.0)
            self.assertLess(ver['metrics']['label_preservation_pct'], 100.0)
            self.assertEqual(ver['counts']['count_preservation_pct'] if 'count_preservation_pct' in ver['counts'] else ver['metrics']['count_preservation_pct'], 100.0)
            svg2 = Path(t, 'figures', 'fig3-steps.svg')
            t2 = svg2.read_text(encoding='utf-8')
            t2 = t2.replace('<svg ', '<svg broken="1" ', 1).replace('</svg>', '</svg', 1)
            svg2.write_text(t2, encoding='utf-8', newline='\n')
            ver_b = gs_verify.verify_output(t, scene, style, mapping)
            self.assertIn('svg_xml_valid', ver_b['failed'])
            self.assertIn('figures_rendered', ver_b['failed'])

    def test_18_naive_baseline_metrics_lower(self):
        case, style, scene, mapping = demo_parts()
        with tempfile.TemporaryDirectory() as t:
            gs_scene.render_dir(scene, style, mapping, t, png='native', naive=True)
            self.assertTrue(os.path.isfile(os.path.join(t, 'naive_manifest.json')))
            ver = gs_verify.verify_output(t, scene, style, mapping, manifest_name='naive_manifest.json')
            self.assertEqual(ver['mode'], 'naive-drift')
            self.assertEqual(ver['status'], 'failed')
            nm = ver['metrics']
            self.assertLess(nm['palette_adherence_pct'], 100.0)
            self.assertLess(nm['font_adherence_pct'], 100.0)
            self.assertLess(nm['stroke_adherence_pct'], 100.0)
            self.assertLess(nm['radius_adherence_pct'], 100.0)
            self.assertLess(nm['glyph_consistency_pct'], 100.0)
            self.assertLess(nm['consistency_index'], 50.0)
            self.assertEqual(nm['label_preservation_pct'], 100.0)
            self.assertEqual(nm['count_preservation_pct'], 100.0)
            for cid in ('palette_locked', 'fonts_locked', 'strokes_locked', 'radii_locked', 'icons_consistent'):
                self.assertIn(cid, ver['failed'], cid)
            for cid in ('counts_preserved', 'labels_preserved'):
                self.assertNotIn(cid, ver['failed'], cid)

    def test_19_contract_parse_and_result_assembly(self):
        case, style, scene, mapping = demo_parts()
        parsed = gs_case.parse_contract(case)
        self.assertTrue(parsed['found'])
        self.assertIn('case_id', parsed['required'])
        self.assertIn('verification', parsed['required'])
        cc = gs_case.check_contract(parsed, {'case_id': 'demo-series-01'})
        self.assertIn('figures', cc['missing'])
        self.assertEqual(cc['required'], len(parsed['required']))
        self.assertNotIn('case_id', cc['missing'])
        with tempfile.TemporaryDirectory() as t:
            manifest = gs_scene.render_dir(scene, style, mapping, t, png='native')
            ver = gs_verify.verify_output(t, scene, style, mapping)
            result = gs_result.build_result(scene, style, mapping, ver, manifest, contract=parsed)
            self.assertEqual(result['status'], 'completed')
            for name in ('case_id', 'figures', 'figure_files', 'preview_files', 'style_config', 'asset_mapping', 'verification', 'status'):
                self.assertIn(name, result)
                self.assertIsNotNone(result[name])
            self.assertEqual(result['case_id'], 'demo-series-01')
            self.assertEqual(len(result['figures']), 3)
            self.assertEqual(len(result['figure_files']), 3)
            self.assertEqual(len(result['preview_files']), 3)
            self.assertTrue(all(p.startswith('figures/') for p in result['figure_files']))
            self.assertTrue(all(p.endswith('.png') for p in result['preview_files']))
            self.assertTrue(result['contract']['ok'])
            self.assertEqual(result['contract']['missing'], [])
            self.assertTrue(result['reuse']['apply_rules'])
            self.assertEqual(result['reuse']['unused_assets'], ['asset-vial-unused'])
            self.assertTrue(result['limits'])
            self.assertTrue(result['notes'])
            self.assertEqual(result['summary']['verification_status'], 'passed')
            self.assertEqual(result['summary']['png_backends'], ['native'])
            path, _ = gs_result.write_result(t, result, style=style, mapping=mapping)
            for name in ('result.json', 'style_config.json', 'asset_mapping.json'):
                self.assertTrue(os.path.isfile(os.path.join(t, name)), name)
            saved = json.loads(Path(path).read_text(encoding='utf-8'))
            self.assertEqual(saved['style_config']['palette']['primary'], style['palette']['primary'])
            self.assertEqual(saved['asset_mapping']['summary']['unresolved'], 0)
            figs = {f['id']: f for f in result['figures']}
            self.assertEqual([o['id'] for o in figs['fig2-electrode']['objects']], ['cell', 'electrode', 'heater', 'valve'])
            self.assertEqual(figs['fig2-electrode']['objects'][0]['count'], 2)
            self.assertEqual(figs['fig1-flow']['assets_used']['asset-lamp']['occurrences'], 1)
    def test_20_result_partial_and_alias(self):
        case, style, scene, mapping = demo_parts()
        with tempfile.TemporaryDirectory() as t:
            manifest = gs_scene.render_dir(scene, style, mapping, t, png='native')
            ver = gs_verify.verify_output(t, scene, style, mapping)
            contract = {'found': True, 'path': 'output_contract',
                        'required': ['case_id', 'style', 'mystery_field_zz'], 'raw': {}, 'warnings': [],
                        'case_scalars': {'case_id': 'demo-series-01'}}
            result = gs_result.build_result(scene, style, mapping, ver, manifest, contract=contract)
            self.assertEqual(result['status'], 'completed')
            self.assertIn('style', result)
            self.assertEqual(result['style'], result['style_config'])
            self.assertEqual(result['contract']['missing'], [])
            self.assertEqual(result['contract']['unfilled'], ['mystery_field_zz'])
            self.assertIn('mystery_field_zz', result)
            self.assertIsNone(result['mystery_field_zz'])
            self.assertTrue(any(u['item'] == 'output contract' and 'mystery_field_zz' in u['detail']
                                for u in result['uncertainties']))
            contract2 = {'found': True, 'path': 'output_contract', 'required': ['case_id', 'signature', 'title'],
                         'raw': {}, 'warnings': [], 'case_scalars': {'case_id': 'demo-series-01', 'title': 'Demo Title'}}
            result2 = gs_result.build_result(scene, style, mapping, ver, manifest, contract=contract2)
            self.assertEqual(result2['title'], 'Demo Title')
            self.assertIsNone(result2['signature'])
            self.assertEqual(result2['contract']['unfilled'], ['signature'])
            contract3 = {'found': True, 'path': 'output_contract', 'required': ['case_id'],
                         'files': ['figures/nope.svg'], 'raw': {}, 'warnings': []}
            result3 = gs_result.build_result(scene, style, mapping, ver, manifest, contract=contract3, outdir=t)
            self.assertEqual(result3['contract']['files_missing'], ['figures/nope.svg'])
            self.assertIn('contract_files', result3['verification']['failed'])
            self.assertEqual(result3['status'], 'partial')

    def test_21_svgscan_and_wrap_helpers(self):
        clean = '<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="10" height="10" fill="#FFFFFF"/></svg>'
        self.assertEqual(gs_verify.scan_svg_text(clean), [])
        bad = ('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script>'
               '<image href="https://example.org/a.png"/><a href="file:///tmp/x">x</a></svg>')
        probs = gs_verify.scan_svg_text(bad)
        self.assertTrue(any('script' in p for p in probs))
        self.assertTrue(any('raster' in p for p in probs))
        self.assertTrue(any('external reference' in p for p in probs))
        self.assertTrue(any('file scheme' in p for p in probs))
        for s in ['短文本', '多行换行测试 Long Label With Several Words', '一句话，带标点；还有 English words 和 123 数字。', 'onelongsinglewordwithoutspaces']:
            lines = gs_scene.wrap_text(s, 8.0)
            self.assertGreaterEqual(len(lines), 1)
            self.assertEqual(''.join(lines), s)
        self.assertEqual(gs_scene.wrap_text('', 8.0), [''])
        stem = gs_scene.sanitize_stem('图 1/a:b')
        self.assertNotIn(' ', stem)
        self.assertNotIn('/', stem)
        stems = gs_scene.figure_stems([{'id': 'fig a'}, {'id': 'fig_a'}, {'id': 'fig?a'}])
        self.assertEqual(len(stems), 3)
        self.assertEqual(len(set(stems.values())), 3)

    def test_22_cli_commands_and_error_codes(self):
        script = SCRIPTS / 'series.py'
        case_path = str(ASSETS / 'case_demo.json')
        with tempfile.TemporaryDirectory() as t:
            def run(*extra):
                return subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script)] + list(extra),
                                      cwd=t, capture_output=True, text=True, encoding='utf-8', timeout=180)

            r = run('version')
            self.assertEqual(r.returncode, 0)
            self.assertIn('graphics-series.style/1', r.stdout)
            r = run('inspect', '--case', case_path, '--out', 'summary.json')
            self.assertEqual(r.returncode, 0)
            summary = json.loads(Path(t, 'summary.json').read_text(encoding='utf-8'))
            self.assertEqual(summary['case_id'], 'demo-series-01')
            self.assertEqual(summary['figures'], 3)
            self.assertEqual(summary['assets'], 8)
            r = run('style', '--case', case_path, '--set', 'stroke.corner_radius=10', '--out', 'style.json')
            self.assertEqual(r.returncode, 0)
            style = json.loads(Path(t, 'style.json').read_text(encoding='utf-8'))
            self.assertEqual(style['stroke']['corner_radius'], 10)
            r = run('adopt', '--case', case_path, '--out', 'scene.json')
            self.assertEqual(r.returncode, 0)
            r = run('map', '--scene', 'scene.json', '--style', 'style.json', '--out', 'mapping.json')
            self.assertEqual(r.returncode, 0)
            mapping = json.loads(Path(t, 'mapping.json').read_text(encoding='utf-8'))
            self.assertEqual(mapping['summary']['unresolved'], 0)
            r = run('render', '--scene', 'scene.json', '--style', 'style.json', '--mapping', 'mapping.json',
                    '--out', 'out', '--png', 'native')
            self.assertEqual(r.returncode, 0)
            self.assertTrue(os.path.isfile(os.path.join(t, 'out', 'style_config.json')))
            self.assertTrue(os.path.isfile(os.path.join(t, 'out', 'asset_mapping.json')))
            r = run('verify', '--out', 'out', '--scene', 'scene.json', '--style', 'style.json', '--mapping', 'mapping.json')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = run('result', '--out', 'out', '--scene', 'scene.json', '--style', 'style.json', '--mapping', 'mapping.json',
                    '--case', case_path)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            result = json.loads(Path(t, 'out', 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['status'], 'completed')
            r = run('contract', '--case', case_path, '--result', os.path.join(t, 'out', 'result.json'))
            self.assertEqual(r.returncode, 0)
            fig1 = os.path.join(t, 'out', 'figures', 'fig1-flow.svg')
            r = run('svgscan', '--svg', fig1)
            self.assertEqual(r.returncode, 0)
            r = run('audit', '--style', 'style.json', '--scene', 'scene.json', '--mapping', 'mapping.json',
                    '--svg', fig1, '--out', 'audit.json')
            self.assertEqual(r.returncode, 0)
            audit = json.loads(Path(t, 'audit.json').read_text(encoding='utf-8'))
            self.assertEqual(audit['metrics']['consistency_index'], 100.0)
            r = run('inspect', '--case', 'no-such-file.json')
            self.assertEqual(r.returncode, 2)
            self.assertIn('error:', r.stderr)
            r = run('style', '--case', case_path, '--set', 'badkey=1')
            self.assertEqual(r.returncode, 2)
            r = run('style', '--case', case_path, '--set', 'badpair')
            self.assertEqual(r.returncode, 2)
            Path(t, 'out', 'figures', 'fig1-flow.svg').write_text('<svg></svg>', encoding='utf-8')
            r = run('verify', '--out', 'out', '--scene', 'scene.json', '--style', 'style.json', '--mapping', 'mapping.json')
            self.assertEqual(r.returncode, 1)
            r = run('verify', '--out', 'out', '--scene', 'scene.json', '--style', 'style.json', '--mapping', 'mapping.json',
                    '--allow-fail', '--out-json', 'ver.json')
            self.assertEqual(r.returncode, 0)

    def test_23_cli_demo_end_to_end(self):
        script = SCRIPTS / 'series.py'
        with tempfile.TemporaryDirectory() as t:
            out = os.path.join(t, 'demo-out')
            r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), 'demo', '--out', out, '--png', 'native'],
                               cwd=t, capture_output=True, text=True, encoding='utf-8', timeout=240)
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            report = json.loads(Path(out, 'demo_report.json').read_text(encoding='utf-8'))
            self.assertTrue(report['synthetic_sample'])
            self.assertEqual(report['unified']['status'], 'passed')
            self.assertEqual(report['naive_baseline']['status'], 'failed')
            self.assertEqual(report['unified']['metrics']['consistency_index'], 100.0)
            self.assertLess(report['naive_baseline']['metrics']['consistency_index'], 50.0)
            self.assertGreater(report['comparison']['consistency_index']['delta'], 50.0)
            self.assertEqual(report['comparison']['label_preservation_pct']['unified'], 100.0)
            for name in ('result.json', 'style_config.json', 'asset_mapping.json', 'render_manifest.json', 'scene.json'):
                self.assertTrue(os.path.isfile(os.path.join(out, name)), name)
            self.assertTrue(os.path.isfile(os.path.join(out, 'naive-baseline', 'naive_manifest.json')))
            res = json.loads(Path(out, 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(res['status'], 'completed')
            self.assertEqual(res['verification']['status'], 'passed')
            self.assertEqual(res['summary']['png_backends'], ['native'])
            self.assertTrue(res['contract']['ok'])
            self.assertEqual(len(res['figure_files']), 3)


    def test_24_style_base_reuse_and_overlay(self):
        case = demo_case()
        base = series.build_style_from_case(case)
        raw_re = {k: base[k] for k in ('palette', 'palette_slots', 'font', 'stroke', 'icon', 'canvas', 'rules')}
        again = gs_style.build_style(raw_re, case_id='re-ingest')
        for k in ('palette', 'font', 'stroke', 'icon', 'canvas', 'rules'):
            self.assertEqual(again[k], base[k], k)
        self.assertEqual(gs_style.validate_style(again), [])
        case2 = {'case_id': 'case-new', 'style_requirements': {'palette': {'accent': '#AA3355'}, 'font': {'size_label': 20}},
                 'assets': [], 'figures': [{'id': 'fig1', 'title': 'T', 'objects': [{'id': 'a', 'label': '反应池'}]}]}
        st2 = series.build_style_from_case(case2, base_style=base)
        self.assertEqual(st2['palette']['accent'], '#AA3355')
        self.assertEqual(st2['palette']['secondary'], base['palette']['secondary'])
        self.assertEqual(st2['font']['size_label'], 20)
        self.assertEqual(st2['font']['size_title'], base['font']['size_title'])
        self.assertEqual(st2['font']['family'], base['font']['family'])
        self.assertEqual(st2['stroke'], base['stroke'])
        self.assertEqual(st2['canvas'], base['canvas'])
        self.assertEqual(st2['case_id'], 'case-new')

    def test_25_svg_only_positions_and_matching_fallbacks(self):
        base = series.build_style_from_case(demo_case())
        svg = ('<svg xmlns="http://www.w3.org/2000/svg"><title>Root</title>'
               '<defs><style>.x{fill:#000}</style></defs>'
               '<g class="gs-object"><title>dup</title><text class="gs-label">入口阀</text></g>'
               '<g><text>出口泵</text></g><g class="gs-edge"><text>忽略</text></g>'
               '<g class="gs-caption"><text>说明</text></g></svg>')
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'old.svg').write_text(svg, encoding='utf-8')
            case = {'case_id': 'restyle', 'figures': [
                {'id': 'f1', 'title': 'Restyle', 'file': 'old.svg'},
                {'id': 'f2', 'title': 'Pos', 'layout': 'free', 'direction': 'lr',
                 'objects': [{'id': 'o1', 'label': 'A', 'position': [100, 50], 'asset': 'a1'},
                             {'id': 'o2', 'label': 'B', 'position': '400, 250', 'asset': 'a2'}]}],
                'assets': [{'id': 'a1', 'name': '阀'}, {'id': 'a2', 'name': '泵'}, {'id': 'a3', 'name': '无关'}]}
            scene = gs_case.adopt_case(case, base_dir=t)
            labels = [o['label'] for o in scene['figures'][0]['objects']]
            self.assertEqual(labels, ['入口阀', '出口泵'])
            self.assertTrue(any('source SVG' in w for w in (scene.get('adopt_report') or {}).get('warnings') or []))
            o2 = scene['figures'][1]['objects']
            self.assertEqual((o2[0].get('x'), o2[0].get('y')), (100.0, 50.0))
            self.assertEqual((o2[1].get('x'), o2[1].get('y')), (400.0, 250.0))
            mapping = gs_case.match_assets(scene, base)
            self.assertEqual(mapping['summary']['unresolved'], 0)
            recs = {(r['figure'], r['object']): r for r in mapping['mappings']}
            self.assertEqual((recs[('f1', 'o1')]['asset'], recs[('f1', 'o1')]['method']), ('a1', 'contain'))
            self.assertEqual(recs[('f1', 'o2')]['asset'], 'a2')
            out = os.path.join(t, 'out')
            manifest = gs_scene.render_dir(scene, base, mapping, out, png='none')
            stem2 = manifest['figures'][1]['stem']
            root = ET.parse(os.path.join(out, 'figures', stem2 + '.svg')).getroot()
            tiles = {}
            for g in svg_objects(root):
                for e in g.iter():
                    if 'gs-tile' in (e.get('class') or ''):
                        tiles[g.get('data-object')] = (float(e.get('x')), float(e.get('y')))
            self.assertEqual(set(tiles), {'o1', 'o2'})
            self.assertLess(tiles['o1'][0], tiles['o2'][0])
            self.assertLess(tiles['o1'][1], tiles['o2'][1])
            scene2 = {'case_id': 'p2', 'figures': [{'id': 'f1', 'objects': [{'id': 'o1', 'label': '奇怪名称'},
                                                                             {'id': 'o2', 'label': '电极片'}]}],
                      'assets': [{'id': 'x1', 'name': '电极'}, {'id': 'y1', 'name': '电解液'}]}
            prior = {'assets': [{'id': 'x1', 'palette_slot': 'accent', 'icon': 'electrode'}],
                     'mappings': [{'figure': 'f1', 'object': 'o1', 'asset': 'y1'}]}
            m2 = gs_case.match_assets(gs_case.adopt_case(scene2), base, prior=prior)
            r2 = {(r['figure'], r['object']): r for r in m2['mappings']}
            self.assertEqual((r2[('f1', 'o1')]['asset'], r2[('f1', 'o1')]['method']), ('y1', 'reuse'))
            self.assertEqual(r2[('f1', 'o2')]['asset'], 'x1')
            led = {a['id']: a for a in m2['assets']}
            self.assertEqual(led['x1']['palette_slot'], 'accent')
            self.assertEqual(led['x1']['icon'], 'electrode')
            scene3 = {'case_id': 'p3', 'figures': [{'id': 'f1', 'objects': [{'id': 'o1', 'label': '水泵'}]}],
                      'assets': [{'id': 'dev-1', 'name': '流体装置', 'icon': 'pump'}]}
            m3 = gs_case.match_assets(gs_case.adopt_case(scene3), base)
            self.assertEqual(m3['mappings'][0]['asset'], 'dev-1')
            self.assertEqual(m3['mappings'][0]['method'], 'icon')
            scene4 = {'case_id': 'p4', 'figures': [{'id': 'f1', 'objects': [{'id': 'o1', 'label': '反应池'},
                                                                             {'id': 'o2', 'label': '泵'}]}],
                      'assets': []}
            m4 = gs_case.match_assets(gs_case.adopt_case(scene4), base)
            self.assertEqual(m4['summary']['unresolved'], 0)
            self.assertEqual([a['name'] for a in m4['assets']], ['反应池', '泵'])
            self.assertTrue(all(a['id'].startswith('auto-') for a in m4['assets']))
            self.assertTrue(any('synthesized' in w for w in m4['warnings']))

    def test_26_contract_files_and_inspect(self):
        case = {'case_id': 'c-files', 'title': 'Series Files',
                'output_contract': {'required_fields': ['case_id', 'figures', 'title'],
                                    'required_files': ['figures/fig1.svg', 'result.json'],
                                    'deliverables': ['previews/fig1.png']}}
        parsed = gs_case.parse_contract(case)
        self.assertEqual(parsed['required'], ['case_id', 'figures', 'title'])
        self.assertIn('figures/fig1.svg', parsed['files'])
        self.assertIn('previews/fig1.png', parsed['files'])
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, 'figures'))
            Path(t, 'figures', 'fig1.svg').write_text('<svg/>', encoding='utf-8')
            result = {'case_id': 'c-files', 'title': 'Series Files', 'figures': [],
                      'figure_files': ['figures/fig1.svg'], 'output_files': ['result.json'],
                      'style_config': {}, 'verification': {}}
            cc = gs_case.check_contract(parsed, result, outdir=t)
            self.assertEqual(cc['missing'], [])
            self.assertEqual(cc['files_missing'], ['previews/fig1.png'])
            cc2 = gs_case.check_contract({'found': True, 'required': [], 'files': ['/app/output/figures/fig1.svg']},
                                         result, outdir=t)
            self.assertEqual(cc2['files_missing'], [])
            case_path = os.path.join(t, 'case.json')
            Path(case_path).write_text(json.dumps(case), encoding='utf-8')
            r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'series.py'), 'inspect',
                                '--case', case_path], capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            summary = json.loads(r.stdout)
            self.assertEqual(summary['contract_files'], ['figures/fig1.svg', 'result.json', 'previews/fig1.png'])
            self.assertTrue(any(f['name'] == 'case.json' for f in summary['input_files']))
            self.assertIsNone(summary['prior_style'])

    def test_27_cli_run_success_and_failure_result(self):
        script = SCRIPTS / 'series.py'
        case = demo_case()
        case['output_contract'] = {'required_fields': ['case_id', 'figures', 'figure_files', 'preview_files',
                                                        'style_config', 'asset_mapping', 'verification', 'status',
                                                        'mystery_field_zz'],
                                    'required_files': ['result.json', 'figures/fig1-flow.svg']}
        with tempfile.TemporaryDirectory() as t:
            case_path = os.path.join(t, 'case.json')
            Path(case_path).write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            out = os.path.join(t, 'out')
            work = os.path.join(t, 'work')
            r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), 'run', '--case', case_path,
                                '--out', out, '--work', work, '--png', 'none'],
                               capture_output=True, text=True, encoding='utf-8', timeout=180)
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            res = json.loads(Path(out, 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(res['status'], 'completed')
            self.assertIn('mystery_field_zz', res)
            self.assertIsNone(res['mystery_field_zz'])
            self.assertEqual(res['contract']['unfilled'], ['mystery_field_zz'])
            self.assertTrue(res['contract']['ok'])
            self.assertIn('contract_files', [c['id'] for c in res['checks']])
            self.assertTrue(os.path.isfile(os.path.join(out, 'figures', 'fig1-flow.svg')))
            for name in ('scene.json', 'style_config.json', 'asset_mapping.json'):
                self.assertTrue(os.path.isfile(os.path.join(work, name)), name)
            out2 = os.path.join(t, 'out2')
            r2 = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), 'run', '--case', case_path,
                                 '--out', out2, '--work', os.path.join(t, 'work2'), '--png', 'none',
                                 '--set', 'palette.primary=not-a-color'],
                                capture_output=True, text=True, encoding='utf-8', timeout=180)
            self.assertEqual(r2.returncode, 1)
            fail = json.loads(Path(out2, 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(fail['status'], 'failed')
            self.assertEqual(fail['case_id'], 'demo-series-01')
            for key in ('figures', 'figure_files', 'preview_files', 'style_config', 'asset_mapping',
                        'verification', 'status', 'mystery_field_zz'):
                self.assertIn(key, fail)
            self.assertTrue(any(u['item'] == 'run failure' for u in fail['uncertainties']))


    def test_28_split_containers_and_stems(self):
        base = series.build_style_from_case(demo_case())
        case = {'case_id': 'split-01', 'title': 'Split Containers',
                'assets': [{'id': 'a1', 'name': '光源', 'palette_slot': 'accent'}],
                'additional_assets': {'a2': {'name': '传感器'}},
                'existing_figures': [{'id': 'f1', 'title': 'One'}],
                'new_figure': {'id': 'f2', 'title': 'Two', 'stem': 'custom_f2', 'direction': 'tb',
                               'objects': [{'id': 'n1', 'label': '传感器', 'asset': '传感器'},
                                           {'id': 'n2', 'label': '光源', 'asset': 'a1', 'instances': 2,
                                            'left': 0.2}]}}
        scene = gs_case.adopt_case(case)
        self.assertEqual([a['id'] for a in scene['assets']], ['a1', 'a2'])
        self.assertEqual([f['id'] for f in scene['figures']], ['f1', 'f2'])
        f2 = scene['figures'][1]
        self.assertEqual(f2['stem'], 'custom_f2')
        self.assertEqual(f2['direction'], 'tb')
        o2 = [o for o in f2['objects'] if o['id'] == 'n2'][0]
        self.assertEqual(o2['count'], 2)
        self.assertAlmostEqual(o2['x'], 0.2, delta=0.01)
        self.assertEqual(gs_scene.figure_stems(scene['figures']), {'f1': 'f1', 'f2': 'custom_f2'})
        mapping = gs_case.match_assets(scene, base)
        recs = {(r['figure'], r['object']): r for r in mapping['mappings']}
        self.assertEqual(recs[('f2', 'n1')]['asset'], 'a2')
        self.assertEqual(recs[('f2', 'n1')]['method'], 'explicit_name')
        self.assertEqual(recs[('f2', 'n2')]['asset'], 'a1')
        self.assertEqual(recs[('f2', 'n2')]['instances'], 2)

    def test_29_style_text_and_reference_inference(self):
        case = {'case_id': 'prose-01', 'title': 'Prose Style',
                'style_requirements': [
                    '统一风格：主色 #1F77B4，辅助色 #FF7F0E，强调色 #2CA02C，背景 #FFFFFF，文字色 #222222',
                    '字体：Source Han Sans SC；标题字号 24，标签字号 16，图注字号 12',
                    '线宽 2.5px，圆角 12px，图标尺寸 64，画布 1200x640，方向：从上到下',
                    '色位：primary, secondary, accent'],
                'assets': [], 'figures': []}
        st = series.build_style_from_case(case)
        pal = st['palette']
        self.assertEqual(pal['primary'], '#1F77B4')
        self.assertEqual(pal['secondary'], '#FF7F0E')
        self.assertEqual(pal['accent'], '#2CA02C')
        self.assertEqual(pal['background'], '#FFFFFF')
        self.assertEqual(pal['text'], '#222222')
        self.assertEqual(st['font']['family'], 'Source Han Sans SC')
        self.assertEqual((st['font']['size_title'], st['font']['size_label'], st['font']['size_note']),
                         (24, 16, 12))
        self.assertEqual(st['stroke']['width'], 2.5)
        self.assertEqual(st['stroke']['corner_radius'], 12)
        self.assertEqual(st['icon']['size'], 64)
        self.assertEqual((st['canvas']['width'], st['canvas']['height']), (1200, 640))
        self.assertEqual(st['rules']['direction'], 'tb')
        self.assertEqual(st['palette_slots'], ['primary', 'secondary', 'accent'])
        self.assertIn('style_requirements[0]', st['sources']['palette.primary'])
        ref_svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="600" viewBox="0 0 1000 600">'
                   '<rect x="0" y="0" width="1000" height="600" fill="#FAFAFA"/>'
                   '<rect x="40" y="40" width="920" height="520" rx="16" fill="#FFFFFF" stroke="#D0D7DE" stroke-width="3"/>'
                   '<text x="80" y="110" font-size="22" font-family="DejaVu Sans, sans-serif" fill="#1A1A1A">Series Title</text>'
                   '<text x="80" y="170" font-size="22" font-family="DejaVu Sans, sans-serif" fill="#1A1A1A">Second Title</text>'
                   '<text x="80" y="260" font-size="14" font-family="DejaVu Sans, sans-serif" fill="#333333">label text</text>'
                   '<rect x="80" y="300" width="180" height="90" fill="#2A6FBB"/>'
                   '<rect x="320" y="300" width="180" height="90" fill="#D9822B"/>'
                   '<line x1="260" y1="345" x2="320" y2="345" stroke="#2A6FBB" stroke-width="3"/>'
                   '</svg>')
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'reference_style.svg').write_text(ref_svg, encoding='utf-8')
            case2 = {'case_id': 'ref-01', 'title': 'Reference Style',
                     'style_requirements': '主色 #123456'}
            ref = series.load_reference_style(case2, t)
            self.assertEqual(ref['source'], 'reference_style.svg')
            rp = {k: v['value'] for k, v in ref['tokens']['palette'].items()}
            self.assertEqual(rp['background'], '#FAFAFA')
            self.assertEqual(rp['surface'], '#FFFFFF')
            self.assertEqual(rp['text'], '#1A1A1A')
            self.assertEqual(rp['border'], '#D0D7DE')
            self.assertEqual(rp['primary'], '#2A6FBB')
            self.assertEqual(rp['secondary'], '#D9822B')
            self.assertEqual(ref['tokens']['family']['value'], 'DejaVu Sans')
            self.assertEqual(ref['tokens']['stroke_width']['value'], 3)
            self.assertEqual(ref['tokens']['corner_radius']['value'], 16)
            self.assertEqual(ref['warnings'], [])
            st2 = series.build_style_from_case(case2, base_dir=t)
            self.assertEqual(st2['palette']['primary'], '#123456')
            self.assertEqual(st2['palette']['background'], '#FAFAFA')
            self.assertEqual(st2['palette']['surface'], '#FFFFFF')
            self.assertEqual(st2['palette']['border'], '#D0D7DE')
            self.assertEqual(st2['font']['family'], 'DejaVu Sans')
            self.assertEqual((st2['font']['size_title'], st2['font']['size_label'], st2['font']['size_note']),
                             (22, 14, 14))
            self.assertEqual(st2['stroke']['width'], 3)
            self.assertEqual(st2['stroke']['corner_radius'], 16)
            self.assertEqual((st2['canvas']['width'], st2['canvas']['height']), (1000, 600))
            self.assertEqual(st2['reference']['source'], 'reference_style.svg')
            self.assertTrue(st2['sources']['palette.background'].startswith('reference:reference_style.svg'))

    def test_30_svg_only_positions_preserved(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" viewBox="0 0 800 600">'
               '<text x="400" y="80" font-size="20">上样</text>'
               '<text x="400" y="300" font-size="20">反应</text>'
               '<text x="400" y="520" font-size="20">检测</text>'
               '</svg>')
        base = series.build_style_from_case(demo_case())
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'old_series.svg').write_text(svg, encoding='utf-8')
            case = {'case_id': 'svg-pos-01', 'figures': [{'id': 'f1', 'source': 'old_series.svg'}]}
            scene = gs_case.adopt_case(case, base_dir=t)
            fig = scene['figures'][0]
            self.assertEqual([o['label'] for o in fig['objects']], ['上样', '反应', '检测'])
            self.assertEqual(fig['direction'], 'tb')
            self.assertEqual(scene['direction'], 'tb')
            o1, o2, o3 = fig['objects']
            self.assertAlmostEqual(o1['x'], 0.5, delta=0.01)
            self.assertLess(o1['y'], o2['y'])
            self.assertLess(o2['y'], o3['y'])
            self.assertTrue(any('3 text labels' in w and 'with positions' in w for w in scene['adopt_report']['warnings']))
            mapping = gs_case.match_assets(scene, base)
            out = os.path.join(t, 'out')
            manifest = gs_scene.render_dir(scene, base, mapping, out, png='none')
            stem = manifest['figures'][0]['stem']
            root = ET.parse(os.path.join(out, 'figures', stem + '.svg')).getroot()
            tiles = {}
            for g in svg_objects(root):
                for e in g.iter():
                    if 'gs-tile' in (e.get('class') or ''):
                        tiles[g.get('data-object')] = float(e.get('y'))
            self.assertEqual(set(tiles), {'o1', 'o2', 'o3'})
            self.assertLess(tiles['o1'], tiles['o2'])
            self.assertLess(tiles['o2'], tiles['o3'])


    def test_31_contract_nested_glob_copies(self):
        script = SCRIPTS / 'series.py'
        case = demo_case()
        case['output_contract'] = {
            'required_fields': ['case_id', 'figures', 'style_config.palette.primary', 'figures[0].id',
                                'reusable_style', 'output_manifest', 'series_overview', 'figure_count'],
            'required_files': ['figures/*.svg', 'previews/{figure_id}.png', 'previews/fig1-flow.svg',
                               'result.json', 'export/style_config.json']}
        with tempfile.TemporaryDirectory() as t:
            case_path = os.path.join(t, 'case.json')
            Path(case_path).write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            out = os.path.join(t, 'out')
            work = os.path.join(t, 'work')
            r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), 'run', '--case', case_path,
                                '--out', out, '--work', work],
                               capture_output=True, text=True, encoding='utf-8', timeout=240)
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            res = json.loads(Path(out, 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(res['status'], 'completed')
            self.assertEqual(res['contract']['missing'], [])
            self.assertEqual(res['contract']['unfilled'], [])
            self.assertTrue(res['contract']['ok'])
            self.assertEqual(res['reusable_style'], res['style_config'])
            self.assertEqual(res['output_manifest'], res['output_files'])
            self.assertEqual(res['series_overview'], res['summary'])
            self.assertEqual(res['figure_count'], 3)
            self.assertIn('contract_files', [c['id'] for c in res['checks']])
            for rel in ('previews/fig1-flow.svg', 'previews/fig1-flow.png',
                        'previews/fig2-electrode.png', 'export/style_config.json'):
                self.assertTrue(os.path.isfile(os.path.join(out, rel)), rel)
            manifest = json.loads(Path(out, 'render_manifest.json').read_text(encoding='utf-8'))
            targets = sorted(c['target'] for c in manifest.get('contract_copies') or [])
            self.assertIn('previews/fig1-flow.png', targets)
            self.assertIn('export/style_config.json', targets)
            self.assertIn('previews/fig1-flow.svg', targets)

    def test_32_run_with_scene_and_style_file(self):
        script = SCRIPTS / 'series.py'
        base = series.build_style_from_case(demo_case())
        case = demo_case()
        case['output_contract'] = {'required_fields': ['case_id', 'status'], 'required_files': ['result.json']}
        scene = {'schema': 'graphics-series.scene/1', 'case_id': 'demo-series-01', 'direction': 'lr',
                 'assets': [{'id': 'a1', 'name': '光源', 'icon_hint': 'laser', 'count': 2,
                             'palette_slot_hint': 'accent'}],
                 'figures': [{'id': 'only', 'title': 'Only One', 'objects': [{'id': 'o1', 'label': '光源'}],
                              'edges': []}]}
        with tempfile.TemporaryDirectory() as t:
            cp = os.path.join(t, 'case.json')
            Path(cp).write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            sp = os.path.join(t, 'my_style.json')
            Path(sp).write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8')
            scp = os.path.join(t, 'scene.json')
            Path(scp).write_text(json.dumps(scene, ensure_ascii=False), encoding='utf-8')
            out = os.path.join(t, 'out')
            work = os.path.join(t, 'work')
            r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), 'run', '--case', cp,
                                '--out', out, '--work', work, '--scene', scp, '--style-file', sp,
                                '--no-reuse', '--png', 'none'],
                               capture_output=True, text=True, encoding='utf-8', timeout=120)
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
            res = json.loads(Path(out, 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(res['status'], 'completed')
            self.assertEqual([f['id'] for f in res['figures']], ['only'])
            self.assertEqual(res['style_config']['palette'], base['palette'])
            self.assertEqual(res['asset_mapping']['mappings'][0]['asset'], 'a1')
            self.assertTrue(any('scene loaded from' in n for n in res['notes']))
            self.assertTrue(any('style loaded from my_style.json' in n for n in res['notes']))
            work_scene = json.loads(Path(work, 'scene.json').read_text(encoding='utf-8'))
            self.assertEqual([f['id'] for f in work_scene['figures']], ['only'])

    def test_33_prior_files_autodiscovery_and_new_icons(self):
        self.assertEqual(gs_icons.match_icon('烧杯'), 'beaker')
        self.assertEqual(gs_icons.match_icon('gear equipment'), 'gear')
        self.assertEqual(gs_icons.match_icon('96孔板'), 'plate')
        self.assertEqual(gs_icons.match_icon('细胞培养'), 'cell')
        self.assertEqual(gs_icons.match_icon('晶圆衬底'), 'wafer')
        self.assertEqual(gs_icons.match_icon('云平台'), 'cloud')
        self.assertEqual(gs_icons.match_icon('用户'), 'user')
        self.assertEqual(gs_icons.match_icon('柱状图'), 'chart')
        base = series.build_style_from_case(demo_case())
        case = {'case_id': 'auto-01', 'title': 'Reuse Discovery',
                'assets': [{'id': 'a1', 'name': '光源'}],
                'figures': [{'id': 'f1', 'title': 'F1', 'objects': [{'id': 'o1', 'label': '光源'}], 'edges': []}]}
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'style_config.json').write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8')
            prior_map = {'schema': 'graphics-series.assets/1', 'case_id': 'auto-01',
                         'assets': [{'id': 'a1', 'name': '光源', 'palette_slot': 'accent', 'icon': 'laser'}],
                         'mappings': [{'figure': 'f1', 'object': 'o1', 'asset': 'a1'}]}
            Path(t, 'asset_mapping.json').write_text(json.dumps(prior_map, ensure_ascii=False), encoding='utf-8')
            ps = series.load_prior_style(case, t)
            self.assertEqual(ps['source'], 'style_config.json')
            pm = series.find_prior_mapping(case, t)
            self.assertEqual(pm['source'], 'asset_mapping.json')
            st = series.build_style_from_case(case, base_dir=t, base_style=ps['style'])
            self.assertEqual(st['palette']['primary'], base['palette']['primary'])
            scene = gs_case.adopt_case(case, base_dir=t)
            m = gs_case.match_assets(scene, st, prior=pm['mapping'])
            self.assertEqual(m['mappings'][0]['asset'], 'a1')
            self.assertEqual(m['mappings'][0]['method'], 'reuse')
            self.assertEqual(m['mappings'][0]['palette_slot'], 'accent')


    def test_34_contract_parsing_variants_and_nested_fill(self):
        p1 = gs_case.parse_contract({'output_contract': {
            'required_fields': {'case_id': 'unique case identifier', 'figures': 'figure list',
                                'summary.total_figures': 'number of figures'},
            'required_files': 'result.json, figures/*.svg'}})
        self.assertEqual(p1['required'], ['case_id', 'figures', 'summary.total_figures'])
        self.assertEqual(p1['files'], ['result.json', 'figures/*.svg'])
        p2 = gs_case.parse_contract({'deliverables': {
            'must_include': ['case_id', 'summary.total_figures'],
            'requirements': 'Write case_id, style_config and asset_mapping; figures should be listed.',
            'outputs': ['result.json']}})
        for name in ('case_id', 'summary.total_figures', 'style_config', 'asset_mapping', 'figures'):
            self.assertIn(name, p2['required'])
        self.assertIn('result.json', p2['files'])
        p3 = gs_case.parse_contract({'output_contract': 'Deliver case_id, style_config, asset_mapping, figures, and warnings.'})
        for name in ('case_id', 'figures', 'style_config', 'asset_mapping', 'uncertainties'):
            self.assertIn(name, p3['required'])
        self.assertTrue(any('plain text' in w for w in p3['warnings']))
        p4 = gs_case.parse_contract({'output_contract': {
            'required_fields': ['case_id', 'figures[*].id', 'figures[0].id', 'figures[*].objects[*].id'],
            'required_files': ['result.json', 'figures/<figure_id>.svg']}})
        self.assertEqual(p4['required'], ['case_id', 'figures[*].id', 'figures[0].id', 'figures[*].objects[*].id'])
        self.assertEqual(p4['files'], ['result.json', 'figures/<figure_id>.svg'])
        p5 = gs_case.parse_contract({'output_contract': {
            'required_fields': [
                {'name': 'case_id', 'type': 'string', 'description': 'unique case identifier'},
                {'field': 'figures', 'required': True},
                {'key': 'summary.total_figures', 'type': 'integer'},
                {'字段': 'custom_report', '说明': 'extra report'},
                {'name': 'style_config', 'type': 'object',
                 'items': {'name': 'nested_item', 'type': 'string'}}],
            'required_files': [{'name': 'result.json', 'description': 'main result'},
                               {'name': 'figures/*.svg', 'description': 'figures'}]}})
        self.assertEqual(p5['required'],
                         ['case_id', 'figures', 'summary.total_figures', 'custom_report', 'style_config'])
        self.assertEqual(p5['files'], ['result.json', 'figures/*.svg'])
        p6 = gs_case.parse_contract({'output_contract': [
            {'name': 'case_id', 'type': 'string', 'description': 'unique id'},
            {'name': 'figures', 'type': 'array', 'description': 'per figure entries'}]})
        self.assertEqual(p6['required'], ['case_id', 'figures'])
        p7 = gs_case.parse_contract({'output_contract': {
            'result.json': 'main result', 'figures/*.svg': 'figure svgs', 'custom_field': 'string'}})
        self.assertEqual(p7['required'], ['custom_field'])
        self.assertEqual(p7['files'], ['result.json', 'figures/*.svg'])
        p8 = gs_case.parse_contract({'output_contract': {'required_fields': {
            'name': 'string', 'type': 'string', 'custom_total': 'count of custom entries'}}})
        self.assertEqual(p8['required'], ['name', 'type', 'custom_total'])
        p9 = gs_case.parse_contract({'output_contract': {
            'name': 'Output Contract', 'description': 'deliverables', 'required_fields': ['case_id', 'figures']}})
        self.assertEqual(p9['required'], ['case_id', 'figures'])
        p9b = gs_case.parse_contract({'output_contract': {'name': 'contract', 'description': 'deliverables'}})
        self.assertEqual(p9b['required'], [])
        case, style, scene, mapping = demo_parts()
        with tempfile.TemporaryDirectory() as t:
            manifest = gs_scene.render_dir(scene, style, mapping, t, png='none')
            ver = gs_verify.verify_output(t, scene, style, mapping, require_png=False)
            ct = {'found': True, 'path': 'output_contract',
                  'required': ['case_id', 'figures[0].id', 'figures[*].objects[*].id', 'figures[*].note',
                               'figures[*].objects[*].note', 'style_config.palette.primary',
                               'verification.passed', 'title'],
                  'raw': {}, 'warnings': [], 'case_scalars': {'title': 'Nested Title'}}
            res = gs_result.build_result(scene, style, mapping, ver, manifest, contract=ct)
            self.assertEqual(res['title'], 'Nested Title')
            self.assertTrue(all('note' in f and f['note'] is None for f in res['figures']))
            self.assertTrue(all('note' in o and o['note'] is None for f in res['figures'] for o in f['objects']))
            self.assertNotIn('figures[0].id', res)
            self.assertNotIn('verification.passed', res)
            self.assertIsNone(res['verification']['passed'])
            self.assertEqual(res['status'], 'completed')
            self.assertEqual(sorted(res['contract']['unfilled']),
                             ['figures[*].note', 'figures[*].objects[*].note', 'verification.passed'])
            self.assertTrue(all('available' in a for a in res['reuse']['assets']))
            json.dumps(res, ensure_ascii=False)
            ct2 = {'found': True, 'path': 'output_contract', 'raw': {}, 'warnings': [], 'case_scalars': {},
                   'required': ['case_id', 'figures[9].id', 'status.code']}
            res2 = gs_result.build_result(scene, style, mapping, ver, manifest, contract=ct2)
            self.assertIn('figures[9].id', res2['contract']['missing'])
            self.assertIn('status.code', res2['contract']['missing'])
            self.assertIn('figures[9].id', res2['contract']['unfilled'])
            self.assertEqual(res2['status'], 'partial')
            self.assertIsInstance(res2['status'], str)
            json.dumps(res2, ensure_ascii=False)
        p10 = gs_case.parse_contract({'output_contract': {'required_fields': [
            {'name': 'case_id', 'type': 'string', 'description': 'unique case identifier'},
            {'name': 'style_config', 'type': 'object', 'description': 'reusable style config'},
            {'name': 'custom_palette_report', 'type': 'object', 'description': 'extra report'}]}})
        self.assertEqual(p10['required'], ['case_id', 'style_config', 'custom_palette_report'])
        with tempfile.TemporaryDirectory() as t:
            manifest2 = gs_scene.render_dir(scene, style, mapping, t, png='none')
            ver2 = gs_verify.verify_output(t, scene, style, mapping, require_png=False)
            res3 = gs_result.build_result(scene, style, mapping, ver2, manifest2, contract=p10)
            self.assertIn('custom_palette_report', res3)
            self.assertIsInstance(res3['custom_palette_report'], dict)
            self.assertIn('palette', res3['custom_palette_report'])
            for bogus in ('name', 'type', 'description'):
                self.assertNotIn(bogus, res3)
            self.assertEqual(res3['contract']['required'], ['case_id', 'style_config', 'custom_palette_report'])
            self.assertEqual(res3['contract']['missing'], [])
            self.assertEqual(res3['contract']['unfilled'], [])
            self.assertEqual(res3['status'], 'completed')
            json.dumps(res3, ensure_ascii=False)

    def test_35_text_sanitization_and_grid_fit(self):
        case = demo_case()
        case['case_id'] = 'clean-grid-01'
        case['assets'] = [{'id': 'a1', 'name': '光源', 'icon_hint': 'laser', 'count': 12}]
        case['figures'] = [
            {'id': 'text-fig', 'title': 'Line1\nLine2\tTab\x01Ctrl',
             'objects': [{'id': 'o1', 'label': 'A\nB\x02C', 'asset': 'a1', 'asset_name': '光源'}], 'edges': []},
            {'id': 'grid-fig', 'title': 'Grid Fit', 'layout': {'type': 'grid', 'cols': 8, 'direction': 'tb'},
             'objects': [{'id': 'g%d' % i, 'label': 'Node %d' % i, 'asset': 'a1'} for i in range(8)]},
        ]
        style = series.build_style_from_case(case)
        scene = gs_case.adopt_case(case)
        gfig = [f for f in scene['figures'] if f['id'] == 'grid-fig'][0]
        self.assertEqual(gfig['layout'], 'grid')
        self.assertEqual(gfig['cols'], 8)
        self.assertEqual(gfig['direction'], 'tb')
        mapping = gs_case.match_assets(scene, style)
        with tempfile.TemporaryDirectory() as t:
            manifest = gs_scene.render_dir(scene, style, mapping, t, png='none')
            ver = gs_verify.verify_output(t, scene, style, mapping, require_png=False)
            self.assertEqual(ver['status'], 'passed', ver.get('failed'))
            self.assertEqual(ver['metrics']['label_preservation_pct'], 100.0)
            troot = ET.parse(os.path.join(t, 'figures', 'text-fig.svg')).getroot()
            self.assertEqual(joined_texts(troot, 'gs-title'), ['Line1 Line2 Tab Ctrl'])
            self.assertEqual(joined_texts(troot, 'gs-label'), ['A B C'])
            grot = ET.parse(os.path.join(t, 'figures', 'grid-fig.svg')).getroot()
            tiles = [e for e in grot.iter() if 'gs-tile' in (e.get('class') or '')]
            self.assertEqual(len(tiles), 8)
            for e in tiles:
                x, y, w, h = float(e.get('x')), float(e.get('y')), float(e.get('width')), float(e.get('height'))
                self.assertGreaterEqual(x, 0.0)
                self.assertGreaterEqual(y, 0.0)
                self.assertLessEqual(x + w, 960.0 + 0.01)
                self.assertLessEqual(y + h, 540.0 + 0.01)
            gmeta = [f for f in manifest['figures'] if f['figure_id'] == 'grid-fig'][0]
            self.assertTrue(any(('tightened' in w or 'clamped' in w or 'shrunk' in w)
                                for w in gmeta.get('warnings') or []))
        vcase = demo_case()
        vcase['case_id'] = 'vertical-5'
        vcase['assets'] = [{'id': 'a1', 'name': '光源', 'icon_hint': 'laser', 'count': 12}]
        vcase['figures'] = [{'id': 'vert-fig', 'title': 'Vertical Five', 'caption': 'vertical flow',
                             'layout': {'type': 'row', 'direction': 'tb'},
                             'objects': [{'id': 'v%d' % i, 'label': 'Step %d' % i, 'asset': 'a1'} for i in range(5)]}]
        vstyle = series.build_style_from_case(vcase)
        vscene = gs_case.adopt_case(vcase)
        vmap = gs_case.match_assets(vscene, vstyle)
        with tempfile.TemporaryDirectory() as tv:
            vmanifest = gs_scene.render_dir(vscene, vstyle, vmap, tv, png='none')
            vmeta = [f for f in vmanifest['figures'] if f['figure_id'] == 'vert-fig'][0]
            vwarn = vmeta.get('warnings') or []
            self.assertFalse(any('clamped' in w for w in vwarn), vwarn)
            self.assertTrue(any('tightened' in w for w in vwarn), vwarn)
            vroot = ET.parse(os.path.join(tv, 'figures', 'vert-fig.svg')).getroot()
            vtiles = [e for e in vroot.iter() if 'gs-tile' in (e.get('class') or '')]
            self.assertEqual(len(vtiles), 5)
            vy = []
            for e in vtiles:
                x, y, w, h = float(e.get('x')), float(e.get('y')), float(e.get('width')), float(e.get('height'))
                self.assertGreaterEqual(x, 0.0)
                self.assertGreaterEqual(y, 0.0)
                self.assertLessEqual(y + h, 540.0 + 0.01)
                self.assertAlmostEqual(x, float(vtiles[0].get('x')), places=3)
                self.assertAlmostEqual(w, float(vtiles[0].get('width')), places=3)
                vy.append(y)
            self.assertEqual(vy, sorted(vy))
            self.assertEqual(len(set(round(y, 3) for y in vy)), 5)


    def test_36_prose_style_merge_warnings_and_icons(self):
        text = ('字体统一使用 Arial，标题 24px，标签 16，注释 12px，stroke 2.5px，radius 12px，'
                '图标 64px，palette slots primary,secondary,accent')
        tok = gs_style.parse_style_text(text)
        self.assertEqual(tok['family']['value'], 'Arial')
        self.assertEqual({k: v['value'] for k, v in tok['sizes'].items()},
                         {'title': 24, 'label': 16, 'note': 12})
        self.assertEqual(tok['stroke_width']['value'], 2.5)
        self.assertEqual(tok['corner_radius']['value'], 12)
        self.assertEqual(tok['icon_size']['value'], 64)
        self.assertEqual(tok['slots']['value'], ['primary', 'secondary', 'accent'])
        tok2 = gs_style.parse_style_text('无衬线字体 Arial/Helvetica；标题字号 28；label 18；note 13')
        self.assertEqual(tok2['family']['value'], 'Arial')
        self.assertEqual({k: v['value'] for k, v in tok2['sizes'].items()},
                         {'title': 28, 'label': 18, 'note': 13})
        tok3 = gs_style.parse_style_text('配色统一，字体也不一致。最多 50 个 UTF-8 文本文件，'
                                         '单文件不超过 500 KB，64 次模型请求、900 秒。')
        self.assertIsNone(tok3['family'])
        self.assertEqual(tok3['sizes'], {})
        self.assertIsNone(tok3['stroke_width'])
        self.assertIsNone(tok3['corner_radius'])
        self.assertIsNone(tok3['icon_size'])
        self.assertIsNone(tok3['slots'])
        case = {'case_id': 'merge-01', 'style_requirements': {'font': {'family': 'Noto Sans SC'}},
                'style_notes': text,
                'assets': [{'id': 'a1', 'name': '光源'}],
                'figures': [{'id': 'f1', 'title': 'F1',
                             'objects': [{'id': 'o1', 'label': '光源', 'asset': 'a1'}]}]}
        self.assertIn('style_notes', series.style_raw_from_case(case))
        st = series.build_style_from_case(case, use_reference=False)
        self.assertEqual(st['font']['family'], 'Noto Sans SC')
        self.assertEqual(st['font']['size_title'], 24)
        self.assertEqual(st['font']['size_label'], 16)
        self.assertEqual(st['font']['size_note'], 12)
        self.assertEqual(st['stroke']['width'], 2.5)
        self.assertEqual(st['stroke']['corner_radius'], 12)
        self.assertEqual(st['icon']['size'], 64)
        self.assertEqual(st['palette_slots'], ['primary', 'secondary', 'accent'])
        self.assertEqual(st['sources'].get('font.size_title'), 'style_notes.font.size_title')
        self.assertEqual(st['sources'].get('palette_slots'), 'style_notes.palette_slots')
        case2 = {'case_id': 'merge-02', 'style_requirements': {'font': {'family': 'Noto Sans SC'}},
                 'style_reference_figures': [{'name': 'ref1', 'palette': {'primary': '#111111'}}],
                 'style_text_list': ['字体 Arial', '标题 26px'], 'style_notes': '标签 18px'}
        raw2 = series.style_raw_from_case(case2)
        self.assertNotIn('style_reference_figures', raw2)
        self.assertEqual(raw2.get('style_text_list'), ['字体 Arial', '标题 26px'])
        st2 = series.build_style_from_case(case2, use_reference=False)
        self.assertNotEqual(st2['palette']['primary'], '#111111')
        self.assertEqual(st2['font']['family'], 'Noto Sans SC')
        self.assertEqual(st2['font']['size_title'], 26)
        self.assertEqual(st2['font']['size_label'], 18)
        self.assertEqual(st2['sources'].get('font.size_title'), 'style_text_list[1].font.size_title')
        self.assertEqual(st2['sources'].get('font.size_label'), 'style_notes.font.size_label')
        w = gs_case.adopt_case({'case_id': 'warn-01', 'assets': [{'id': 'a1', 'name': '光源'}],
                                'figures': [{'id': 'raster-empty', 'title': 'R', 'source': 'diagram.png'},
                                            {'id': 'plain-empty', 'title': 'E'},
                                            {'id': 'svg-src', 'title': 'S', 'source': 'missing_on_disk.svg'}]})
        warns = w['adopt_report']['warnings']
        self.assertTrue(any('diagram.png is raster' in x for x in warns))
        self.assertTrue(any('plain-empty has no objects after adoption' in x for x in warns))
        self.assertTrue(any('missing_on_disk.svg' in x for x in warns))
        alias_expect = {'阳极': 'electrode', '阴极': 'electrode', '真空泵': 'pump', '高压釜': 'reactor',
                        '手套箱': 'reactor', '紫外灯': 'laser', '光电探测器': 'detector', '工作站': 'computer',
                        '离心管': 'vial', '拉曼': 'microscope', '烘箱': 'heat', '阳离子': 'charge',
                        '电磁波': 'wave', '磁控溅射': 'coating', '离子交换膜': 'membrane', '多孔板': 'plate',
                        '循环泵': 'pump'}
        for name, key in alias_expect.items():
            self.assertEqual(gs_icons.match_icon(name), key, name)
        self.assertEqual(gs_icons.match_icon('阀门'), 'valve')
        self.assertEqual(gs_icons.match_icon('电极'), 'electrode')

if __name__ == '__main__':
    unittest.main()
