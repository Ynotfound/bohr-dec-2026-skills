import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / 'skills' / 'graphics-bilingual'
SCRIPTS = SKILL / 'scripts'
ASSETS = SKILL / 'assets'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import gb_text as T
import gb_layout as L
import gb_plan as P

PY = [sys.executable, '-B', '-X', 'utf8']
GB = str(SCRIPTS / 'gb_plan.py')
CJK = re.compile(r'[\u4e00-\u9fff]')


def run_cli(*args):
    return subprocess.run(PY + [GB] + [str(a) for a in args], encoding='utf8', capture_output=True)


def make_spec(labels, canvas=None, language='bilingual', **extra):
    case = {'case_id': 't-1', 'language': language, 'canvas': canvas or {'width': 1000, 'height': 700}, 'labels': labels}
    case.update(extra)
    return P.normalize_case(case)


class Base(unittest.TestCase):
    def setUp(self):
        base = os.environ.get('PUBLIC_TMP') or None
        self.tmp = tempfile.mkdtemp(prefix='gbtest_', dir=base)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def tmp_path(self, *names):
        return os.path.join(self.tmp, *names)

    def write_json(self, name, obj):
        p = self.tmp_path(name)
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return p


class SkillPackageTest(Base):
    def test_skill_frontmatter_and_docs(self):
        text = (SKILL / 'SKILL.md').read_text('utf8')
        self.assertTrue(text.startswith('---\n'))
        fm = text.split('---', 2)[1]
        self.assertIn('name: graphics-bilingual', fm)
        self.assertIn('description:', fm)
        self.assertTrue(CJK.search(fm))
        self.assertIn('gb_plan.py', text)
        for word in ('inspect', 'plan', 'prompt', 'preview', 'verify', 'result', 'demo'):
            self.assertIn(word, text)
        for doc in ('references/rules.md', 'references/contract.md', 'references/prompts.md'):
            p = SKILL / doc
            self.assertTrue(p.is_file(), doc)
            self.assertGreater(p.stat().st_size, 500)
        self.assertTrue((SKILL / 'agents' / 'openai.yaml').is_file())

    def test_github_url_and_license(self):
        lines = (SKILL / 'GITHUB_URL.txt').read_text('utf8').strip().split('\n')
        self.assertEqual(lines, ['https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-bilingual', 'SKILL.md'])
        lic = (SKILL / 'LICENSE.txt').read_text('utf8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)

    def test_skill_hygiene_and_sizes(self):
        files = sorted(p for p in SKILL.rglob('*') if p.is_file())
        self.assertGreaterEqual(len(files), 8)
        self.assertLessEqual(len(files), 50)
        bad_ext = ('.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf', '.docx', '.pptx', '.xlsx')
        split_words = ['/mnt' + '/e', 'paid' + '-web', '/ho' + 'me/', '/us' + 'ers/', 'private' + ' ' + 'key']
        banned = re.compile(r'(?i)(?<![a-z])[a-z]:\\|' + '|'.join(re.escape(w) for w in split_words) + r'|[a-z0-9_+-]+@[\w-]+\.\w+|github_pat_|ghp_|sk-[a-zA-Z0-9_-]{19,}|(?:token|password)\s*=\s*\S')
        total = 0
        for p in files:
            self.assertNotIn('__pycache__', p.parts)
            self.assertNotIn(p.suffix.lower(), bad_ext, p.name)
            raw = p.read_bytes()
            self.assertLessEqual(len(raw), 500 * 1024, p.name)
            total += len(raw)
            txt = raw.decode('utf-8')
            self.assertIsNone(banned.search(txt), p.name)
        self.assertLessEqual(total, 2 * 1024 * 1024)

    def test_assets_are_marked_synthetic(self):
        names = sorted(p.name for p in ASSETS.glob('*.json'))
        self.assertEqual(names, ['case_demo.json', 'render_report_demo.json', 'render_report_fixed.json'])
        for n in names:
            raw = (ASSETS / n).read_text('utf8')
            self.assertIn('虚构', raw)
            self.assertIn('synthetic', raw.lower())
            json.loads(raw)


class TextAndLangTest(Base):
    def test_parse_lang_aliases(self):
        self.assertEqual(P.parse_lang('中文版')[0], 'zh')
        self.assertEqual(P.parse_lang('English')[0], 'en')
        self.assertEqual(P.parse_lang('中英双语'), ('bilingual', 'zh_first'))
        self.assertEqual(P.parse_lang('双语（英文在上）'), ('bilingual', 'en_first'))
        self.assertEqual(P.parse_lang('en-zh'), ('bilingual', 'en_first'))
        self.assertEqual(P.parse_lang({'target': 'zh', 'order': 'en_first'}), ('zh', 'en_first'))
        self.assertEqual(P.parse_lang(None), (None, 'zh_first'))

    def test_compare_and_loose_keys(self):
        self.assertEqual(T.loose_key('反 应 温 度'), T.loose_key('反应温度'))
        self.assertEqual(T.loose_key('H₂SO₄ 浓度（mg/L）'), T.loose_key('H₂SO₄浓度（mg/L）'))
        self.assertEqual(T.loose_key('Film\tthickness\n120 μm'), 'Film thickness 120 μm')
        self.assertNotEqual(T.compare_key('µm'), T.compare_key('μm'))
        self.assertEqual(T.compare_key('a\u00a0 b'), 'a b')

    def test_notation_issues(self):
        codes = lambda s: [i['code'] for i in T.notation_issues(s)]
        self.assertIn('celsius_ascii', codes('25 oC'))
        self.assertIn('plus_minus_ascii', codes('+/- 0.5'))
        self.assertIn('um_ascii', codes('120 um'))
        self.assertIn('unit_digit_exp', codes('12 m2/g'))
        self.assertIn('unit_hyphen_exp', codes('k = 1.2 x 10-3 s-1'))
        self.assertIn('mult_x', codes('2 x 3'))
        self.assertIn('fullwidth_ascii', codes('１２３'))
        self.assertNotIn('fullwidth_ascii', codes('反应温度（25 °C）'))
        self.assertEqual(codes('H₂SO₄ 浓度（mg/L）'), [])
        self.assertEqual(codes('衰变速率常数 k = 1.2 × 10⁻³ s⁻¹'), [])
        self.assertEqual(codes('薄膜厚度 120 μm'), [])

    def test_check_rendered_bilingual(self):
        req = {'zh': '比表面积 12 m²/g', 'en': 'Specific surface area 12 m²/g'}
        ok = T.check_rendered(req, '比表面积 12 m²/g\nSpecific surface area 12 m²/g', 'bilingual', 'zh_first')
        self.assertTrue(ok['ok'])
        rev = T.check_rendered(req, 'Specific surface area 12 m²/g\n比表面积 12 m²/g', 'bilingual', 'zh_first')
        self.assertFalse(rev['ok'])
        self.assertEqual([i['code'] for i in rev['issues']], ['order_violation'])
        en_first = T.check_rendered(req, 'Specific surface area 12 m²/g / 比表面积 12 m²/g', 'bilingual', 'en_first')
        self.assertTrue(en_first['ok'])
        extra = T.check_rendered(req, '比表面积 12 m²/g\nSpecific surface area 12 m²/g (draft)', 'bilingual', 'zh_first')
        self.assertEqual([i['code'] for i in extra['issues']], ['extra_text'])

    def test_check_rendered_defects(self):
        req = {'zh': '薄膜厚度 120 μm', 'en': 'Film thickness 120 μm'}
        missing_en = T.check_rendered(req, '薄膜厚度 120 μm', 'bilingual')
        self.assertEqual([i['code'] for i in missing_en['issues']], ['missing_en_text'])
        bad_sym = T.check_rendered(req, '薄膜厚度 120 μm\nFilm thickness 120 um', 'bilingual')
        self.assertEqual([i['code'] for i in bad_sym['issues']], ['en_text_differs_from_required'])
        zh_only = T.check_rendered(req, '薄膜厚度 120 um\nFilm thickness 120 μm', 'zh', 'zh_first')
        self.assertIn('text_mismatch', [i['code'] for i in zh_only['issues']])
        self.assertIn('partner_language_leak', [i['code'] for i in zh_only['issues']])
        en_bad = T.check_rendered({'en': 'Decay rate constant'}, '衰减速率常数', 'en')
        self.assertIn('chinese_characters_in_english_target', [i['code'] for i in en_bad['issues']])
        foreign = T.check_rendered({'zh': '薄膜厚度 120 μm'}, '薄膜厚度 120 μm (draft)', 'zh')
        self.assertIn('foreign_latin_words', [i['code'] for i in foreign['issues']])
        empty = T.check_rendered(req, '   ', 'bilingual')
        self.assertEqual([i['code'] for i in empty['issues']], ['empty_observed_text'])
        miss = T.check_rendered({'zh': '薄膜厚度'}, '薄膜厚度', 'bilingual')
        self.assertEqual([i['code'] for i in miss['issues']], ['missing_required_translation'])

    def test_qualifier_guard(self):
        self.assertEqual(T.qualifier_guard('反应温度 25 °C', '反应温度 25 °C'), [])
        self.assertEqual(T.qualifier_guard('比表面积 12 m2/g', '比表面积 12 m²/g'), [])
        self.assertEqual(T.qualifier_guard('decay rate k = 1.2 x 10-3 s-1', 'Decay rate k = 1.2 × 10⁻³ s⁻¹'), [])
        self.assertIn('number_not_carried:5', T.qualifier_guard('Total yield 5 mg', 'Yield 6 mg'))
        self.assertIn('number_not_carried:5', T.qualifier_guard('Total yield 5 mg', 'Yield mg'))
        self.assertIn('qualifier_not_carried:total', T.qualifier_guard('Total yield 5 mg', 'Yield 5 mg'))
        self.assertIn('qualifier_not_carried:未', T.qualifier_guard('未处理样品 5 mg', '处理样品 5 mg'))


class LayoutTest(Base):
    def test_tokenize_glues_units_and_punctuation(self):
        toks = [t['t'] for t in L.tokenize('反应温度 25 °C ± 0.5 °C（升温速率 5 °C/min）')]
        self.assertIn('25 °C', toks)
        self.assertIn('± 0.5 °C', toks)
        self.assertIn('5 °C/min）', toks)
        self.assertIn('（升', toks)
        self.assertFalse(any(t[0] in L.NO_LINE_START for t in toks))
        toks2 = [t['t'] for t in L.tokenize('Decay rate constant k = 1.2 × 10⁻³ s⁻¹')]
        self.assertIn('× 10⁻³', toks2)
        self.assertIn('= 1.2', toks2)
        toks3 = [t['t'] for t in L.tokenize('比表面积 12 m²/g')]
        self.assertIn('12 m²/g', toks3)

    def test_wrap_text_respects_width(self):
        txt = '反应温度 25 °C ± 0.5 °C（升温速率 5 °C/min）'
        w = L.wrap_text(txt, 20, 250)
        self.assertFalse(w['overflow'])
        self.assertGreaterEqual(w['n_lines'], 2)
        self.assertLessEqual(w['max_line_px'], 250.5)
        self.assertEqual(''.join(w['lines']).replace(' ', ''), txt.replace(' ', ''))
        long_tok = L.wrap_text('Supercalifragilisticexpialidocious', 20, 50)
        self.assertTrue(long_tok['overflow'])
        self.assertEqual(long_tok['n_lines'], 1)

    def test_plan_wraps_in_place(self):
        spec = make_spec([{'id': 'A', 'zh_text': '反应温度 25 °C ± 0.5 °C', 'en_text': 'Reaction temperature 25 °C ± 0.5 °C', 'box': [100, 100, 360, 130], 'font_size': 22, 'max_lines': 4}])
        lay = L.plan_layout(spec)
        a = lay['labels'][0]
        self.assertEqual(lay['violations'], [])
        self.assertEqual(a['font_size'], 22)
        self.assertEqual(a['size_ratio'], 1.0)
        self.assertIn('wrap', a['actions'])
        self.assertNotIn('expand', a['actions'])
        self.assertEqual(a['box'], a['original_box'])

    def test_plan_shrinks_within_min_ratio(self):
        spec = make_spec([{'id': 'B', 'zh_text': '薄膜厚度 120 μm', 'en_text': 'Film thickness 120 μm', 'box': [420, 120, 200, 44], 'font_size': 22, 'max_lines': 2}])
        lay = L.plan_layout(spec)
        b = lay['labels'][0]
        self.assertEqual(lay['violations'], [])
        self.assertLess(b['font_size'], b['base_font_size'])
        self.assertGreaterEqual(b['size_ratio'], 0.65)
        self.assertIn('shrink', b['actions'])
        self.assertEqual(b['box'], b['original_box'])

    def test_plan_expands_without_covering_anchor_or_obstacle(self):
        spec = make_spec([
            {'id': 'A', 'zh_text': 'H₂SO₄ 浓度（mg/L）', 'en_text': 'H₂SO₄ concentration (mg/L)', 'box': [60, 120, 300, 46], 'font_size': 26, 'max_lines': 3, 'anchor': [210, 185]},
        ], obstacles=[{'id': 'plot', 'box': [40, 485, 1120, 270]}])
        lay = L.plan_layout(spec)
        a = lay['labels'][0]
        self.assertEqual(lay['violations'], [])
        self.assertIn('expand', a['actions'])
        self.assertFalse(L.point_in_rect({'x': 210, 'y': 185}, a['box'], 0))
        self.assertFalse(L.rects_intersect(a['box'], {'x': 40, 'y': 485, 'w': 1120, 'h': 270}, 0))
        self.assertTrue(L.in_canvas(a['box'], spec['canvas']))
        self.assertGreater(a['box']['h'], a['original_box']['h'])
        self.assertGreaterEqual(a['size_ratio'], 0.65)

    def test_crowded_and_out_of_canvas_violations(self):
        spec = make_spec([{'id': 'C', 'zh_text': '这是一个非常长的中文标签用于测试极端拥挤场景下的溢出提示', 'en_text': 'This is an extremely long English label used to test overflow warnings', 'box': [10, 10, 30, 14], 'font_size': 24, 'max_lines': 2}], canvas={'width': 300, 'height': 200})
        lay = L.plan_layout(spec)
        c = lay['labels'][0]
        self.assertIn('crowded_text_overflow', c['warnings'])
        codes = set(v['code'] for v in lay['violations'])
        self.assertTrue({'size_ratio_low', 'text_overflow_width', 'text_overflow_height'} & codes)
        spec2 = make_spec([{'id': 'D', 'zh_text': '超长标签文字内容测试', 'en_text': 'Very long edge label text', 'box': [280, 10, 30, 14], 'font_size': 24, 'max_lines': 2}], canvas={'width': 300, 'height': 200})
        lay2 = L.plan_layout(spec2)
        self.assertIn('out_of_canvas', set(v['code'] for v in lay2['violations']))


class PlanTest(Base):
    def test_demo_naive_vs_skill_plan(self):
        case, spec = P.load_spec(str(ASSETS / 'case_demo.json'))
        plan = P.build_plan(case, spec)
        self.assertEqual(plan['schema'], 'gb-plan/1')
        self.assertEqual(plan['language'], 'bilingual')
        self.assertEqual(plan['order'], 'zh_first')
        self.assertEqual(plan['violations'], [])
        self.assertEqual(plan['text_warnings'], [])
        self.assertEqual(plan['warnings'], [])
        self.assertEqual(plan['summary']['violations'], 0)
        self.assertEqual(plan['summary']['below_min_ratio'], 0)
        self.assertEqual(plan['naive']['problem_labels'], 5)
        self.assertEqual(plan['naive']['clean_labels'], 0)
        self.assertEqual(plan['naive']['overflow_w'], 5)
        self.assertEqual(plan['naive']['overflow_h'], 4)
        self.assertEqual(plan['naive']['unreadable'], 3)
        self.assertGreater(plan['naive']['max_overflow_ratio'], 1.5)
        orig_issues = sum(len(T.notation_issues(l['original_text'])) for l in spec['labels'])
        req_issues = sum(len(T.notation_issues(v)) for l in spec['labels'] for v in l['required'].values())
        self.assertEqual(orig_issues, 8)
        self.assertEqual(req_issues, 0)
        for lab in plan['labels']:
            self.assertEqual([g['lang'] for g in lab['line_groups']], ['zh', 'en'])
            self.assertEqual(lab['required'], spec['labels'][int(lab['id'][1:]) - 1]['required'])
            self.assertTrue(T.check_rendered(lab['required'], lab['text'], 'bilingual', 'zh_first')['ok'], lab['id'])

    def test_normalize_case_aliases_and_glossary(self):
        case = {
            'id': 'demo-9',
            'target_language': '双语（英文在上）',
            'image_size': '800x600',
            'glossary': [{'zh': '催化剂用量 5 mg', 'en': 'catalyst loading 5 mg'}],
            'labels': {
                'A': {'text': '催化剂用量 5 mg', 'correct_text': '催化剂用量 5 mg', 'bbox': {'x': 0.1, 'y': 0.2, 'w': 0.25, 'h': 0.08}, 'pointer': [0.5, 0.6]},
                'B': {'原文': '厚度 20 um', '替换文字': {'中文文字': '厚度 20 μm', '英文文字': 'Thickness 20 μm'}, '区域': [400, 100, 200, 40], '字号': 20},
            },
        }
        spec = P.normalize_case(case)
        self.assertEqual(spec['case_id'], 'demo-9')
        self.assertEqual(spec['language'], 'bilingual')
        self.assertEqual(spec['order'], 'en_first')
        self.assertEqual(spec['canvas'], {'width': 800, 'height': 600, 'unit': 'px'})
        self.assertEqual(spec['glossary_pairs'], 1)
        a = spec['labels'][0]
        self.assertEqual(a['id'], 'A')
        self.assertEqual(a['required'], {'zh': '催化剂用量 5 mg', 'en': 'catalyst loading 5 mg'})
        self.assertIn('translation_from_glossary_exact:en', a['warnings'])
        for k, v in (('x', 80.0), ('y', 120.0), ('w', 200.0), ('h', 48.0)):
            self.assertAlmostEqual(a['box'][k], v, places=6)
        self.assertEqual(a['anchor'], {'x': 400.0, 'y': 360.0})
        b = spec['labels'][1]
        self.assertEqual(b['id'], 'B')
        self.assertEqual(b['required'], {'zh': '厚度 20 μm', 'en': 'Thickness 20 μm'})
        self.assertEqual(b['box'], {'x': 400.0, 'y': 100.0, 'w': 200.0, 'h': 40.0})
        self.assertEqual(b['base_font_size'], 20.0)
        plan = P.build_plan(case, spec)
        self.assertEqual([g['lang'] for g in plan['labels'][0]['line_groups']], ['en', 'zh'])
        self.assertTrue(T.check_rendered(plan['labels'][0]['required'], plan['labels'][0]['text'], 'bilingual', 'en_first')['ok'])

    def test_normalize_errors_and_defaults(self):
        with self.assertRaises(ValueError):
            P.normalize_case({'labels': [{'text': 'a'}]})
        with self.assertRaises(ValueError):
            P.normalize_case({'labels': []})
        with self.assertRaises(ValueError):
            P.normalize_case([])
        spec = P.normalize_case({'labels': [{'id': 'X', 'text': '只有中文', 'box': [10, 20, 100, 30]}, {'id': 'Y', 'text': '还有一个', 'box': [200, 300, 100, 30]}]})
        self.assertIn('language_not_specified_assumed_original', spec['warnings'])
        self.assertIn('canvas_inferred', spec['warnings'])
        self.assertEqual(spec['language'], 'zh')
        self.assertEqual(spec['canvas']['width'], 376)
        self.assertEqual(spec['canvas']['height'], 413)
        self.assertEqual(spec['labels'][0]['required'], {'zh': '只有中文'})
        self.assertIn('no_replacement_text_assumed_unchanged', spec['labels'][0]['warnings'])


class CliTest(Base):
    def test_cli_pipeline_with_contract_and_artifact(self):
        out = self.tmp_path('out')
        os.makedirs(out)
        r = run_cli('inspect', ASSETS / 'case_demo.json', '--out', self.tmp_path('inspect.json'))
        self.assertEqual(r.returncode, 0, r.stderr)
        insp = json.loads(r.stdout)
        self.assertEqual(insp['schema'], 'gb-inspect/1')
        self.assertEqual(len(insp['labels']), 5)
        self.assertEqual(insp['text_warnings'], [])
        self.assertEqual(insp['contract_fields'], ['case_id', 'output_images', 'labels_checked', 'verification', 'language_version', 'custom_notes'])
        spec_out = json.loads(Path(self.tmp_path('inspect.json')).read_text('utf8'))
        self.assertEqual(spec_out['contract_fields'], insp['contract_fields'])
        plan_p = self.tmp_path('plan.json')
        r = run_cli('plan', ASSETS / 'case_demo.json', '--out', plan_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        brief = json.loads(r.stdout)
        self.assertEqual(brief['summary']['violations'], 0)
        self.assertEqual(brief['naive']['problem_labels'], 5)
        prompt_p = self.tmp_path('prompt.md')
        r = run_cli('prompt', plan_p, '--out', prompt_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        prompt = Path(prompt_p).read_text('utf8')
        for piece in ('bilingual', 'zh_first', 'L5', '薄膜厚度 120 μm', 'Film thickness 120 μm', '× 10⁻³ s⁻¹', '引线端点', '需要精确渲染的特殊字形'):
            self.assertIn(piece, prompt)
        svg_p = os.path.join(out, 'figure_layout_preview.svg')
        r = run_cli('preview', plan_p, '--out', svg_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        svg = Path(svg_p).read_text('utf8')
        self.assertIn('<svg', svg)
        self.assertIn('薄膜厚度 120 μm', svg)
        v_demo_p = self.tmp_path('v_demo.json')
        r = run_cli('verify', plan_p, ASSETS / 'render_report_demo.json', '--out', v_demo_p)
        self.assertEqual(r.returncode, 2, r.stderr)
        vd = json.loads(Path(v_demo_p).read_text('utf8'))
        self.assertEqual(vd['schema'], 'gb-verify/1')
        self.assertFalse(vd['ok'])
        self.assertEqual(vd['checked'], 5)
        self.assertEqual(vd['passed'], 1)
        self.assertEqual(len(vd['failures']), 4)
        v_fix_p = self.tmp_path('v_fix.json')
        r = run_cli('verify', plan_p, ASSETS / 'render_report_fixed.json', '--out', v_fix_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        vf = json.loads(Path(v_fix_p).read_text('utf8'))
        self.assertTrue(vf['ok'])
        self.assertEqual(vf['passed'], 5)
        with open(os.path.join(out, 'figure_bilingual.png'), 'wb') as f:
            f.write(b'\x89PNG\r\n\x1a\n' + b'0' * 16)
        extra_p = self.write_json('extra.json', {'custom_notes': 'reviewed synthetic readback by hand', 'case_id': 'SHOULD-NOT-OVERRIDE'})
        res_p = self.tmp_path('result.json')
        r = run_cli('result', ASSETS / 'case_demo.json', '--plan', plan_p, '--verify', v_fix_p, '--output-dir', out, '--extra', extra_p, '--out', res_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(Path(res_p).read_text('utf8'))
        self.assertEqual(res['schema'], 'gb-result/1')
        self.assertEqual(res['case_id'], 'synth-g04-001')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['output_images'], res['artifacts'])
        kinds = [a['kind'] for a in res['artifacts']]
        self.assertIn('image', kinds)
        self.assertIn('layout_preview', kinds)
        self.assertEqual(len(res['labels_checked']), 5)
        self.assertEqual(res['verification'], res['label_checks'])
        self.assertTrue(res['verification']['ok'])
        self.assertEqual(res['language_version'], 'bilingual')
        self.assertEqual(res['custom_notes'], 'reviewed synthetic readback by hand')
        self.assertTrue(all(l['verified'] for l in res['labels']))
        self.assertEqual(res['checks'], {'text_accuracy': True, 'language_compliance': True, 'layout': True, 'graphics_preserved': 'not_automatically_checked_review_required'})
        self.assertEqual(res['uncertainties'], [])
        self.assertEqual(len(res['limitations']), 3)

    def test_cli_result_partial_unfilled_and_errors(self):
        out = self.tmp_path('out2')
        os.makedirs(out)
        plan_p = self.tmp_path('plan2.json')
        r = run_cli('plan', ASSETS / 'case_demo.json', '--out', plan_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        res_p = self.tmp_path('result_partial.json')
        r = run_cli('result', ASSETS / 'case_demo.json', '--plan', plan_p, '--output-dir', out, '--out', res_p)
        self.assertEqual(r.returncode, 0, r.stderr)
        brief = json.loads(r.stdout)
        self.assertEqual(brief['contract_fields_null'], ['verification', 'custom_notes'])
        res = json.loads(Path(res_p).read_text('utf8'))
        self.assertEqual(res['status'], 'partial')
        self.assertIn('verify_not_run', res['status_reason'])
        self.assertIn('no_artifact', res['status_reason'])
        self.assertIsNone(res['label_checks'])
        self.assertIsNone(res['verification'])
        self.assertIsNone(res['custom_notes'])
        self.assertEqual(res['output_images'], [])
        self.assertEqual(res['labels_checked'], res['labels'])
        self.assertIn('contract_field_unfilled:custom_notes', res['uncertainties'])
        self.assertEqual(res['checks']['layout'], True)
        self.assertIsNone(res['checks']['text_accuracy'])
        self.assertIsNone(res['checks']['language_compliance'])
        no_c = self.write_json('case_nocontract.json', {'case_id': 'nc-1', 'language': 'en', 'canvas': [400, 300], 'labels': [{'id': 'A', 'required': 'Hello world', 'box': [20, 20, 200, 40]}]})
        res2_p = self.tmp_path('res2.json')
        r = run_cli('result', no_c, '--out', res2_p, '--output-dir', out)
        self.assertEqual(r.returncode, 0, r.stderr)
        res2 = json.loads(Path(res2_p).read_text('utf8'))
        self.assertEqual(res2['status'], 'blocked')
        self.assertIsNone(res2['label_checks'])
        self.assertEqual(res2['uncertainties'], ['contract_fields_not_declared_used_superset', 'plan_missing'])
        r = run_cli('plan', self.tmp_path('missing.json'), '--out', plan_p)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr.startswith('error:'))
        bad = self.tmp_path('bad.json')
        Path(bad).write_text('{not json', encoding='utf8')
        r = run_cli('inspect', bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn('invalid JSON', r.stderr)
        nobox = self.write_json('nobox.json', {'case_id': 'x', 'labels': [{'id': 'A', 'required': 'Hello', 'box': None}]})
        r = run_cli('plan', nobox, '--out', plan_p)
        self.assertEqual(r.returncode, 1)
        self.assertIn('labels without a valid box', r.stderr)

    def test_demo_determinism_and_svg_escaping(self):
        d1 = self.tmp_path('d1')
        d2 = self.tmp_path('d2')
        r1 = run_cli('demo', d1)
        r2 = run_cli('demo', d2)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        summary = json.loads(r1.stdout)
        self.assertTrue(summary['synthetic'])
        self.assertIn('not an official', summary['note'])
        self.assertEqual(summary['naive']['problem_labels'], 5)
        self.assertEqual(summary['skill']['violations'], 0)
        self.assertEqual(summary['skill']['below_min_ratio'], 0)
        self.assertEqual(summary['text_contrast'], {'labels_with_original_notation_issues': 4, 'original_notation_issues': 8, 'required_notation_issues': 0, 'text_warnings': 0})
        self.assertEqual(summary['verify_demo']['ok'], False)
        self.assertEqual(summary['verify_demo']['passed'], 1)
        self.assertEqual(summary['verify_demo']['checked'], 5)
        self.assertEqual(sorted((f['id'], f['code']) for f in summary['verify_demo']['failures']), [('L1', 'order_violation'), ('L3', 'en_text_differs_from_required'), ('L4', 'en_text_differs_from_required'), ('L5', 'missing_en_text')])
        self.assertEqual(summary['verify_fixed'], {'ok': True, 'passed': 5, 'checked': 5, 'failures': []})
        self.assertEqual(summary['result_statuses'], {'draft': 'partial', 'unfixed': 'partial', 'fixed_preview_only': 'partial'})
        for name in ('plan.json', 'prompt.md', 'verify_demo.json', 'verify_fixed.json', 'figure_layout_preview.svg'):
            self.assertEqual(Path(d1, name).read_bytes(), Path(d2, name).read_bytes(), name)
        res = json.loads(Path(d1, 'result.json').read_text('utf8'))
        self.assertEqual(res['status'], 'partial')
        self.assertTrue(res['status_reason'].endswith('no_raster_image_artifact_only_preview_or_other'))
        self.assertEqual(res['checks']['text_accuracy'], True)
        self.assertEqual(res['checks']['language_compliance'], True)
        self.assertEqual(res['checks']['layout'], True)
        self.assertEqual(res['output_images'][0]['kind'], 'layout_preview')
        self.assertEqual(res['uncertainties'], ['contract_field_unfilled:custom_notes'])
        draft = json.loads(Path(d1, 'result_draft.json').read_text('utf8'))
        self.assertIn('verify_not_run', draft['status_reason'])
        self.assertIsNone(draft['label_checks'])
        unfixed = json.loads(Path(d1, 'result_unfixed.json').read_text('utf8'))
        self.assertIn('verify_failed:4', unfixed['status_reason'])
        self.assertEqual(unfixed['checks']['language_compliance'], False)
        self.assertEqual(unfixed['checks']['text_accuracy'], False)
        self.assertEqual(unfixed['uncertainties'], ['contract_field_unfilled:custom_notes', 'verify_failed_labels:L1,L3,L4,L5'])
        spec = make_spec([{'id': 'E', 'zh_text': '条件 a < b & c > d', 'en_text': 'a < b & c > d', 'box': [50, 50, 300, 80], 'font_size': 20, 'max_lines': 4}], canvas={'width': 500, 'height': 300})
        plan = P.build_plan(None, spec)
        svg_p = self.tmp_path('esc.svg')
        P.write_svg_preview(plan, svg_p)
        svg = Path(svg_p).read_text('utf8')
        self.assertIn('&lt;', svg)
        self.assertIn('&amp;', svg)
        self.assertNotIn('a < b', svg)

    def test_required_notation_warnings_and_prompt_content(self):
        case = {'case_id': 'w-1', 'language': 'zh', 'canvas': [600, 400],
                'labels': [{'id': 'A', 'original_text': '温度 25 oC', 'zh_text': '温度 25 oC', 'box': [50, 50, 240, 60], 'font_size': 22},
                           {'id': 'B', 'en_text': 'Thickness 20 μm', 'box': [50, 200, 240, 60], 'font_size': 22}]}
        spec = P.normalize_case(case)
        plan = P.build_plan(case, spec)
        codes = [(w['id'], w['code']) for w in plan['text_warnings']]
        self.assertIn(('A', 'required_notation:celsius_ascii'), codes)
        self.assertIn(('B', 'missing_required_translation'), codes)
        self.assertIn('missing_required_translation', plan['labels'][1]['warnings'])
        self.assertEqual(plan['labels'][1]['text'], '')
        self.assertIn('oC', plan['labels'][0]['text'])
        res = P.build_result(case, plan, None, [], None, [], None)
        self.assertIn('text_warning:A:required_notation:celsius_ascii', res['uncertainties'])
        self.assertIn('text_warning:B:missing_required_translation', res['uncertainties'])
        self.assertIn('contract_fields_not_declared_used_superset', res['uncertainties'])
        case2, spec2 = P.load_spec(str(ASSETS / 'case_demo.json'))
        prompt = P.build_prompt(P.build_plan(case2, spec2))
        self.assertIn('需要精确渲染的特殊字形', prompt)
        self.assertIn('μ', prompt)
        self.assertIn('₂', prompt)
        self.assertIn('引线端点: (210.0, 185.0)', prompt)
        self.assertIn('L1', prompt)
        self.assertIn('### 5) L5', prompt)


if __name__ == '__main__':
    unittest.main()
