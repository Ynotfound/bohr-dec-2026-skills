'''Self-tests for the writing-hedging-prevent skill (stdlib unittest only).'''
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SKILL_DIR = REPO / 'skills' / 'writing-hedging-prevent'
SCRIPTS = SKILL_DIR / 'scripts'
ASSETS = SKILL_DIR / 'assets'
CLI = SCRIPTS / 'hedging.py'
ASSET_CASE = ASSETS / 'synthetic_case.json'
ASSET_NAIVE = ASSETS / 'naive_draft.md'
ASSET_CURATED = ASSETS / 'curated_draft.md'

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import hp_analyze
import hp_build
import hp_demo
import hp_io
import hp_lexicon
import hp_plan


def asset_env():
    loaded = hp_io.load_case(str(ASSET_CASE))
    ledger = hp_analyze.build_ledger(loaded)
    plan = hp_plan.default_plan(ledger, loaded)
    return loaded, ledger, plan


def code_set(report):
    return set(f['code'] for f in report['findings'])


def run_cli(*args):
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run(
        [sys.executable, '-B', str(CLI)] + [str(a) for a in args],
        capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)


class PackagingTests(unittest.TestCase):
    def test_skill_layout_and_frontmatter(self):
        md = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
        lines = md.splitlines()
        self.assertEqual(lines[0], '---')
        self.assertIn('---', lines[1:])
        fm = md.split('---', 2)[1]
        self.assertIn('name: writing-hedging-prevent', fm)
        self.assertIn('description:', fm)
        self.assertTrue(any('\u4e00' <= ch <= '\u9fff' for ch in fm))
        self.assertIn('keywords:', fm)
        head = fm.split('keywords:', 1)[1]
        self.assertTrue(any(('a' <= ch <= 'z') or ('A' <= ch <= 'Z') for ch in head))
        for rel in ['references/rules.md', 'references/workflow.md', 'SUBMISSION.md',
                    'GITHUB_URL.txt', 'LICENSE.txt', 'assets/synthetic_case.json',
                    'assets/naive_draft.md', 'assets/curated_draft.md']:
            self.assertTrue((SKILL_DIR / rel).is_file(), rel)
        urls = (SKILL_DIR / 'GITHUB_URL.txt').read_text(encoding='utf-8').strip().splitlines()
        self.assertEqual(urls, [
            'https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/writing-hedging-prevent',
            'SKILL.md'])
        lic = (SKILL_DIR / 'LICENSE.txt').read_text(encoding='utf-8')
        self.assertIn('MIT License', lic)
        self.assertIn('Copyright (c) 2026 Ynotfound', lic)
        sub = (SKILL_DIR / 'SUBMISSION.md').read_text(encoding='utf-8')
        for h in ['## 好任务', '## 好作品', '## 好效果']:
            self.assertIn(h, sub)
        self.assertIn('自造样例，不代表官方评分', sub)
        self.assertIn('scripts/hedging.py', md)

    def test_skill_files_hygiene(self):
        forbidden = {'.pyc', '.pyo', '.jsonl', '.zip', '.png', '.jpg', '.jpeg', '.pdf',
                     '.docx', '.pptx', '.xlsx'}
        files = sorted(p for p in SKILL_DIR.rglob('*') if p.is_file())
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        total = 0
        for p in files:
            rel = p.relative_to(SKILL_DIR).as_posix()
            self.assertNotIn('__pycache__', rel)
            self.assertNotIn(p.suffix.lower(), forbidden, rel)
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, rel)
            self.assertFalse(data.startswith(b'\xef\xbb\xbf'), rel)
            data.decode('utf-8')
            total += len(data)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        self.assertTrue((SKILL_DIR / 'scripts' / 'hedging.py').is_file())
        self.assertIn('scripts/hedging.py', (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8'))


class CaseParsingTests(unittest.TestCase):
    def test_contract_spec_shapes(self):
        list_spec = [
            {'name': 'discussion', 'type': 'string', 'required': True, 'description': 'body'},
            {'name': 'word_count', 'type': 'integer', 'required': False},
        ]
        fields = hp_io.parse_contract_spec(list_spec)
        self.assertEqual([f['field'] for f in fields], ['discussion', 'word_count'])
        self.assertEqual(fields[0]['type'], 'string')
        self.assertTrue(fields[0]['required'])
        self.assertFalse(fields[1]['required'])
        dict_spec = {
            'discussion': {'type': 'string'},
            'status': {'type': 'string', 'required': True},
        }
        by = {f['field']: f for f in hp_io.parse_contract_spec(dict_spec)}
        self.assertEqual(sorted(by), ['discussion', 'status'])
        self.assertEqual(by['discussion']['type'], 'string')
        schema_spec = {
            'type': 'object',
            'properties': {
                'discussion': {'type': 'string', 'description': 'body'},
                'status': {'type': 'string'},
            },
            'required': ['discussion', 'status'],
        }
        fields = hp_io.parse_contract_spec(schema_spec)
        self.assertEqual([f['field'] for f in fields], ['discussion', 'status'])
        self.assertTrue(all(f['required'] for f in fields))

    def test_word_range_variants(self):
        r = hp_io.parse_word_range('全文控制在 250–400 字')
        self.assertEqual((r['lo'], r['hi']), (250, 400))
        r = hp_io.parse_word_range('不少于 300 字')
        self.assertEqual(r['lo'], 300)
        self.assertIsNone(r['hi'])
        r = hp_io.parse_word_range('不超过 500 字')
        self.assertIsNone(r['lo'])
        self.assertEqual(r['hi'], 500)
        r = hp_io.parse_word_range('between 300 and 500 words')
        self.assertEqual((r['lo'], r['hi']), (300, 500))
        r = hp_io.parse_word_range('约 400 字')
        self.assertLessEqual(r['lo'], 400)
        self.assertGreaterEqual(r['hi'], 400)
        r = hp_io.parse_word_range('at least 800 words')
        self.assertEqual(r['lo'], 800)

    def test_extra_word_range_and_input_discovery(self):
        r = hp_io.parse_word_range('字数：300-500')
        self.assertEqual((r['lo'], r['hi']), (300, 500))
        r = hp_io.parse_word_range('正文 300 字以上')
        self.assertEqual(r['lo'], 300)
        r = hp_io.parse_word_range('不超过 600 字')
        self.assertEqual(r['hi'], 600)
        r = hp_io.parse_word_range('约 300 字左右')
        self.assertLessEqual(r['lo'], 300)
        self.assertGreaterEqual(r['hi'], 300)
        self.assertEqual(hp_lexicon.classify_status('x', {'来源状态': '待核实问题'})[0], 'unverified')
        self.assertEqual(hp_lexicon.classify_status('x', {'状态': '设计局限'})[0], 'boundary')
        self.assertEqual(hp_io.auto_contract_value('review_status', {'needs_human_review': True, 'status': 'complete'}), True)
        self.assertEqual(hp_io.auto_contract_value('status', {'needs_human_review': True, 'status': 'complete'}), 'complete')
        nested = hp_io.extract_outline_items({'sections': [
            {'title': '发现', 'items': [{'id': 'S1', 'text': '甲发现。', 'source_status': '已核实'}]},
            {'title': '边界', 'items': [{'id': 'S2', 'text': '仅纳入单一中心。', 'source_status': '设计边界'}]}]})
        self.assertEqual([it['id'] for it in nested], ['S1', 'S2'])
        self.assertEqual(nested[0]['meta'].get('section'), '发现')
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / 'input'
            cdir = root / 'cases' / 'C09'
            cdir.mkdir(parents=True)
            (cdir / 'records.md').write_text('横断面问卷调查，共纳入 120 人，未测量吸烟。', encoding='utf-8')
            (cdir / 'brief.txt').write_text('请用中文撰写讨论，全文 200–300 字，不使用小标题。', encoding='utf-8')
            (root / 'common').mkdir(parents=True)
            (root / 'common' / 'output-requirements.md').write_text('统一输出说明：结果写入 /app/output/result.json，正文不超过 500 字。', encoding='utf-8')
            case = {'case_id': 'dir-case-01', 'research_records': 'records.md',
                    'style_requirements': 'brief.txt',
                    'outline': [{'id': 'O01', 'text': '共纳入 120 人。', 'source_status': '已核实'}],
                    'output_contract': [{'name': 'discussion', 'type': 'string', 'required': True}]}
            (cdir / 'input.json').write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            loaded_dir = hp_io.load_case(str(cdir))
            loaded_root = hp_io.load_case(str(root))
            self.assertEqual(loaded_dir['case_id'], 'dir-case-01')
            self.assertEqual(loaded_root['case_id'], 'dir-case-01')
            self.assertIn('未测量吸烟', loaded_dir['records_text'])
            self.assertEqual((loaded_dir['word_range']['lo'], loaded_dir['word_range']['hi']), (200, 300))
            self.assertEqual([f['field'] for f in loaded_dir['fields']], ['discussion'])
            self.assertIn('统一输出说明', loaded_dir['requirements_text'])
            other = root / 'cases' / 'C10'
            other.mkdir()
            (other / 'input.json').write_text(json.dumps({'case_id': 'dir-case-02'}, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ValueError):
                hp_io.load_case(str(root))

    def test_count_units_and_language(self):
        self.assertEqual(hp_io.count_units(''), 0)
        self.assertEqual(hp_io.count_units('这是一段中文'), 6)
        self.assertEqual(hp_io.count_units('412 2.5 abc'), 3)
        self.assertEqual(hp_io.count_units('，。；！？（）'), 0)
        self.assertEqual(hp_io.detect_language('请用中文撰写讨论，约 300 字。'), 'zh')
        self.assertEqual(hp_io.detect_language('Write the discussion in English.', ''), 'en')
        self.assertEqual(hp_io.detect_language('', 'This discussion is written in English only.'), 'en')

    def test_outline_extraction_and_classification(self):
        raw = [
            {'id': 'A1', 'text': '样本仅来自单一中心。', 'source_status': '设计边界'},
            {'id': 'A2', 'text': '是否会受季节影响？', 'source_status': '待核实'},
        ]
        items = hp_io.extract_outline_items(raw)
        self.assertEqual(len(items), 2)
        self.assertEqual([it.get('id') for it in items], ['A1', 'A2'])
        self.assertEqual(len(hp_io.extract_outline_items(['甲句', '乙句', '丙句'])), 3)
        cs = hp_lexicon.classify_status
        self.assertEqual(cs('x', {'source_status': '已核实'})[0], 'fact')
        self.assertEqual(cs('x', {'source_status': '待核实'})[0], 'unverified')
        self.assertEqual(cs('x', {'type': '未报告'})[0], 'unreported')
        self.assertEqual(cs('未报告吸烟数据')[0], 'unreported')
        self.assertEqual(cs('两组无显著差异')[0], 'negative')
        self.assertEqual(cs('未来可开展纵向研究')[0], 'future')
        self.assertEqual(cs('仅纳入某市居民存在局限')[0], 'boundary')
        self.assertEqual(cs('是否受季节影响？')[0], 'unverified')
        self.assertEqual(cs('（待核实）是否存在混杂？')[0], 'unverified')
        self.assertEqual(cs('不同季节的差异也值得关注')[0], 'ambiguous')

    def test_topics_and_design_signals(self):
        topics = hp_lexicon.detect_topics('横断面设计仅纳入单一城市小样本，存在混杂，自报测量误差，不能确立因果')
        for t in ['confounding', 'design_causal', 'measurement', 'scope']:
            self.assertIn(t, topics)
        self.assertEqual(hp_lexicon.detect_topics('未来可用客观测量验证'), ['measurement'])
        d = hp_analyze.detect_design('随机对照试验，干预组 100 人')
        self.assertTrue(d['causal_allowed'])
        d = hp_analyze.detect_design('横断面问卷调查，未进行随机分组或干预')
        self.assertFalse(d['causal_allowed'])
        self.assertTrue(d['observational'])
        d = hp_analyze.detect_design('观察性队列研究')
        self.assertFalse(d['causal_allowed'])


class LedgerAndPlanTests(unittest.TestCase):
    def test_asset_ledger_and_plan(self):
        loaded, ledger, plan = asset_env()
        self.assertEqual(loaded['case_id'], 'synthetic-hedging-case-01')
        self.assertEqual(ledger['counts'], {'fact': 2, 'unverified': 1, 'negative': 1,
                                            'boundary': 1, 'future': 1, 'unreported': 1,
                                            'ambiguous': 1})
        self.assertEqual([r['id'] for r in ledger['record_limits']], ['RL01', 'RL02'])
        self.assertFalse(ledger['design']['causal_allowed'])
        self.assertEqual(ledger['licensed_topics'], ['design_causal', 'measurement', 'scope'])
        self.assertNotIn('generalizability', ledger['licensed_topics'])
        items = {it['id']: it for it in plan['items']}
        self.assertTrue(items['O01']['must_include'])
        self.assertEqual(items['O01']['role'], 'finding')
        self.assertEqual(items['O02']['role'], 'finding')
        self.assertEqual(items['O03']['role'], 'open_question')
        self.assertFalse(items['O03']['omit'])
        self.assertFalse(items['O03']['must_include'])
        self.assertEqual(items['O04']['role'], 'negative')
        self.assertEqual(items['O05']['role'], 'boundary')
        self.assertTrue(items['O05']['must_include'])
        self.assertEqual(items['O06']['role'], 'future')
        self.assertTrue(items['O07']['omit'])
        self.assertTrue(items['O08']['omit'])
        self.assertIn('RL01', items)
        self.assertFalse(items['RL01']['must_include'])
        self.assertEqual([it['id'] for it in plan['items'] if it['must_include'] and not it['omit']],
                         ['O01', 'O02', 'O04', 'O05'])

    def test_plan_validation_codes(self):
        loaded, ledger, plan = asset_env()
        self.assertEqual(hp_analyze.validate_plan(plan, ledger), [])
        o = {it['id']: it for it in plan['items']}
        bad = {'items': [dict(o['O01']), dict(o['O01']),
                         {'id': 'O03', 'role': 'finding', 'omit': False},
                         {'id': 'ZZ99', 'role': 'finding'},
                         {'id': 'O05', 'role': 'boundary', 'omit': True, 'must_include': True}]}
        issues = hp_analyze.validate_plan(bad, ledger)
        codes = set(i['code'] for i in issues)
        self.assertEqual(codes, {'PLAN_DUPLICATE_ITEM', 'ROLE_STATUS_MISMATCH',
                                 'PLAN_UNKNOWN_ITEM', 'PLAN_OMIT_REQUIRED'})
        sev = {i['code']: i['severity'] for i in issues}
        self.assertEqual(sev['ROLE_STATUS_MISMATCH'], 'high')
        self.assertEqual(sev['PLAN_UNKNOWN_ITEM'], 'high')
        self.assertEqual(sev['PLAN_DUPLICATE_ITEM'], 'medium')
        self.assertEqual(sev['PLAN_OMIT_REQUIRED'], 'medium')


class LintRuleTests(unittest.TestCase):
    def setUp(self):
        self.loaded, self.ledger, self.plan = asset_env()
        self.naive = ASSET_NAIVE.read_text(encoding='utf-8')
        self.curated = ASSET_CURATED.read_text(encoding='utf-8')

    def lint(self, text, plan=None):
        return hp_analyze.lint_draft(text, self.ledger, plan or self.plan, self.loaded)

    def test_curated_draft_is_clean(self):
        rep = self.lint(self.curated)
        self.assertEqual(rep['counts'], {'high': 0, 'medium': 0, 'low': 0})
        self.assertEqual(rep['status_suggestion'], 'complete')
        self.assertEqual(rep['mode'], 'tagged')
        self.assertEqual(rep['coverage']['required'], ['O01', 'O02', 'O04', 'O05'])
        self.assertEqual(rep['coverage']['covered'], ['O01', 'O02', 'O04', 'O05'])
        self.assertEqual(rep['coverage']['missing'], [])
        self.assertTrue(rep['words_ok'])
        clean = hp_plan.compile_clean(self.curated)
        self.assertEqual(rep['word_count'], hp_io.count_units(clean))
        self.assertTrue(250 <= rep['word_count'] <= 400)
        m = rep['metrics']
        self.assertEqual(m['hedge_occurrences'], 1)
        self.assertEqual(m['licensed_hedges'], 1)
        self.assertEqual(m['unlicensed_hedges'], 0)
        self.assertEqual(m['unverified_defect_promotions'], 0)
        self.assertEqual(m['fabricated_numbers'], 0)
        self.assertEqual(m['causal_overclaims'], 0)
        self.assertEqual(m['unlicensed_defects'], 0)

    def test_naive_draft_flags_defensive_patterns(self):
        rep = self.lint(self.naive)
        self.assertEqual(rep['mode'], 'plain')
        self.assertEqual(rep['status_suggestion'], 'needs_review')
        self.assertEqual(rep['counts'], {'high': 3, 'medium': 10, 'low': 0})
        codes = code_set(rep)
        for c in ['UNVERIFIED_AS_DEFECT', 'HEDGE_ON_FINDING', 'CAUSAL_OVERCLAIM',
                  'FABRICATED_NUMBER', 'UNLICENSED_BOILERPLATE', 'UNLICENSED_TOPIC',
                  'REQUIRED_ITEM_MISSING']:
            self.assertIn(c, codes)
        self.assertNotIn('UNTAGGED_SENTENCE', codes)
        self.assertEqual(rep['coverage']['missing'], ['O05'])
        m = rep['metrics']
        self.assertEqual(m['unverified_defect_promotions'], 1)
        self.assertEqual(m['fabricated_numbers'], 1)
        self.assertEqual(m['causal_overclaims'], 1)
        self.assertEqual(m['hedge_occurrences'], 9)
        self.assertEqual(m['boilerplate_hedges'], 8)
        self.assertEqual(m['epistemic_hedges'], 1)
        self.assertEqual(m['licensed_hedges'], 0)
        self.assertEqual(m['unlicensed_hedges'], 9)
        self.assertTrue(rep['words_ok'])
        self.assertGreater(rep['word_count'], self.lint(self.curated)['word_count'])

    def test_hedge_on_finding_and_causal_overclaim(self):
        rep = self.lint('[O01:F] 绿地暴露可能改善了睡眠时长。')
        codes = code_set(rep)
        self.assertIn('HEDGE_ON_FINDING', codes)
        self.assertIn('CAUSAL_OVERCLAIM', codes)
        sevs = {f['code']: f['severity'] for f in rep['findings']}
        self.assertEqual(sevs['HEDGE_ON_FINDING'], 'high')
        self.assertEqual(sevs['CAUSAL_OVERCLAIM'], 'high')
        rep = self.lint('[O01:F] 绿地暴露与睡眠时长呈正相关。')
        self.assertNotIn('CAUSAL_OVERCLAIM', code_set(rep))
        self.assertNotIn('HEDGE_ON_FINDING', code_set(rep))
        rep = self.lint('[O01:F] 绿地暴露改善了睡眠时长。')
        self.assertIn('CAUSAL_OVERCLAIM', code_set(rep))

    def test_unverified_as_defect_rules(self):
        rep = self.lint('[O03:F] 本研究未测量工作压力等因素，这是一项局限。')
        codes = code_set(rep)
        self.assertIn('ROLE_STATUS_MISMATCH', codes)
        sevs = {f['code']: f['severity'] for f in rep['findings']}
        self.assertEqual(sevs['ROLE_STATUS_MISMATCH'], 'high')
        rep = self.lint('记录未报告夜间光照与噪声数据，这是本研究的一项局限。')
        codes = code_set(rep)
        self.assertIn('UNVERIFIED_AS_DEFECT', codes)
        sevs = {f['code']: f['severity'] for f in rep['findings']}
        self.assertEqual(sevs['UNVERIFIED_AS_DEFECT'], 'high')

    def test_open_question_framing_is_not_a_defect(self):
        rep = self.lint('[O03:Q] 工作压力等其他因素是否会混杂这一关联，现有记录尚无法回答。')
        codes = code_set(rep)
        self.assertNotIn('UNVERIFIED_AS_DEFECT', codes)
        self.assertNotIn('UNLICENSED_TOPIC', codes)
        self.assertNotIn('ROLE_STATUS_MISMATCH', codes)
        rep = self.lint('[O03:Q] 本研究未测量工作压力，这是本研究的重要局限。')
        codes = code_set(rep)
        self.assertIn('UNVERIFIED_AS_DEFECT', codes)
        sevs = {f['code']: f['severity'] for f in rep['findings']}
        self.assertEqual(sevs['UNVERIFIED_AS_DEFECT'], 'high')

    def test_boilerplate_and_topic_licensing(self):
        rep = self.lint('[O05:B] 横断面设计只能反映同一时点关联，存在一定的局限性。')
        codes = code_set(rep)
        self.assertIn('UNLICENSED_BOILERPLATE', codes)
        self.assertNotIn('HEDGE_ON_FINDING', codes)
        plan2 = json.loads(json.dumps(self.plan))
        plan2['allow_caution_generic'] = True
        rep = self.lint('[O05:B] 横断面设计只能反映同一时点关联，存在一定的局限性。', plan2)
        self.assertNotIn('UNLICENSED_BOILERPLATE', code_set(rep))
        rep = self.lint('[O05:B] 横断面设计只能反映同一时点关联，推广到其他城市和人群时仍需保持谨慎。')
        codes = code_set(rep)
        self.assertIn('UNLICENSED_TOPIC', codes)
        self.assertNotIn('UNLICENSED_BOILERPLATE', codes)
        rep = self.lint('[O05:B] 横断面设计只能反映同一时点关联，不能确立时间顺序。')
        codes = code_set(rep)
        for c in ['HEDGE_ON_FINDING', 'UNLICENSED_TOPIC', 'UNLICENSED_BOILERPLATE', 'UNLICENSED_DEFECT']:
            self.assertNotIn(c, codes)

    def test_fabricated_number_and_missing_required(self):
        rep = self.lint('[O01:F] 绿地暴露最高三分位组平均睡眠时长为 7.1 小时，约 30% 的人受益。')
        codes = code_set(rep)
        self.assertIn('FABRICATED_NUMBER', codes)
        sevs = {f['code']: f['severity'] for f in rep['findings']}
        self.assertEqual(sevs['FABRICATED_NUMBER'], 'high')
        rep = self.lint('[O04:N] 未观察到绿地暴露与入睡困难之间的显著关联（OR 1.04，95% CI 0.86–1.26）。')
        self.assertIn('REQUIRED_ITEM_MISSING', code_set(rep))

    def test_style_language_and_tag_findings(self):
        rep = self.lint('# 标题\n绿地暴露最高三分位组平均睡眠时长为 7.1 小时。')
        self.assertIn('STYLE_HEADING_NOT_ALLOWED', code_set(rep))
        rep = self.lint('| 来源 | 说明 |\n| --- | --- |\n| a | b |\n绿地暴露最高三分位组平均睡眠时长为 7.1 小时。')
        self.assertIn('BODY_CONTAINS_SOURCE_TABLE', code_set(rep))
        rep = self.lint('[O01:F] Green space exposure was associated with sleep duration.')
        self.assertIn('LANGUAGE_MISMATCH', code_set(rep))
        rep = self.lint('[X:Z] 绿地暴露最高三分位组平均睡眠时长为 7.1 小时。')
        codes = code_set(rep)
        self.assertIn('TAG_UNKNOWN', codes)
        self.assertEqual({f['code']: f['severity'] for f in rep['findings']}['TAG_UNKNOWN'], 'high')
        rep = self.lint('这是一句没有标记而且与提纲无关的过渡说明文字。\n[O01:F] 绿地暴露最高三分位组平均睡眠时长为 7.1 小时。')
        codes = code_set(rep)
        self.assertIn('UNTAGGED_SENTENCE', codes)
        self.assertEqual({f['code']: f['severity'] for f in rep['findings']}['UNTAGGED_SENTENCE'], 'low')

    def test_compile_clean_strips_markers_and_keeps_punctuation(self):
        text = '[O01:F] 甲，乙（丙）。\n[C] 丁。\n'
        clean = hp_plan.compile_clean(text)
        self.assertNotIn('[', clean)
        self.assertNotIn(']', clean)
        self.assertIn('甲，乙（丙）。', clean)
        self.assertIn('丁。', clean)
        self.assertEqual(clean, hp_plan.compile_clean(text))
        self.assertEqual(hp_plan.compile_clean('[C]   \n').strip(), '')


class BuildAndVerifyTests(unittest.TestCase):
    def setUp(self):
        self.loaded, self.ledger, self.plan = asset_env()
        self.curated = ASSET_CURATED.read_text(encoding='utf-8')

    def test_build_result_contract_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out = tmp / 'out'
            work = tmp / 'work'
            res = hp_build.build_all(str(ASSET_CASE), self.ledger, self.plan, self.curated,
                                     str(out), report_dir=str(work))
            for name in ['result.json', 'discussion.md']:
                self.assertTrue((out / name).is_file(), name)
            for name in ['lint_report.json', 'plan_used.json', 'ledger_used.json']:
                self.assertTrue((work / name).is_file(), name)
            raw = (out / 'result.json').read_bytes()
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'))
            result = json.loads(raw.decode('utf-8'))
            self.assertEqual(list(result.keys()),
                             ['case_id', 'discussion', 'word_count', 'status',
                              'uncertainty', 'needs_human_review'])
            self.assertEqual(result['case_id'], 'synthetic-hedging-case-01')
            self.assertEqual(result['status'], 'complete')
            self.assertTrue(result['needs_human_review'])
            self.assertIsInstance(result['uncertainty'], list)
            self.assertTrue(result['uncertainty'])
            self.assertEqual(result['discussion'], res['clean'])
            self.assertEqual(result['word_count'], hp_io.count_units(result['discussion']))
            self.assertEqual(result['word_count'], res['report']['word_count'])
            self.assertNotIn('[', result['discussion'])
            self.assertIn('（95% CI 0.2–0.8）', result['discussion'])
            self.assertEqual((out / 'discussion.md').read_text(encoding='utf-8'),
                             result['discussion'])
            self.assertEqual(res['result'], result)

    def test_unmapped_contract_field_and_override(self):
        case = {
            'case_id': 'tiny-hedging-case',
            'outline': [
                {'id': 'O01', 'text': '样本量较小，仅纳入单一中心。', 'source_status': '设计边界'},
            ],
            'research_records': {'results': '共纳入 120 人，未观察到显著差异。'},
            'style_requirements': {'language': 'zh', 'word_range': '不少于 5 字'},
            'output_contract': [
                {'name': 'discussion', 'type': 'string', 'required': True},
                {'name': 'extra_field', 'type': 'string', 'required': True},
                {'name': 'status', 'type': 'string', 'required': True},
            ],
        }
        draft = '[O01:B] 样本量较小，仅纳入单一中心。'
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            case_path = tmp / 'case.json'
            case_path.write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            loaded = hp_io.load_case(str(case_path))
            ledger = hp_analyze.build_ledger(loaded)
            plan = hp_plan.default_plan(ledger, loaded)
            res = hp_build.build_all(str(case_path), ledger, plan, draft, str(tmp / 'out1'),
                                     report_dir=str(tmp / 'work1'))
            result = res['result']
            self.assertEqual(list(result.keys())[0], 'case_id')
            self.assertEqual(result['case_id'], 'tiny-hedging-case')
            self.assertIsNone(result['extra_field'])
            self.assertTrue(any('extra_field' in str(u) for u in result['uncertainty']))
            self.assertEqual(result['status'], 'complete')
            plan2 = hp_plan.default_plan(ledger, loaded)
            plan2['contract_values'] = {'extra_field': '人工备注'}
            res2 = hp_build.build_all(str(case_path), ledger, plan2, draft, str(tmp / 'out2'),
                                      report_dir=str(tmp / 'work2'))
            self.assertEqual(res2['result']['extra_field'], '人工备注')

    def test_verify_build_determinism_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out1 = tmp / 'out1'
            out2 = tmp / 'out2'
            hp_build.build_all(str(ASSET_CASE), self.ledger, self.plan, self.curated,
                               str(out1), report_dir=str(tmp / 'w1'))
            hp_build.build_all(str(ASSET_CASE), self.ledger, self.plan, self.curated,
                               str(out2), report_dir=str(tmp / 'w2'))
            self.assertEqual((out1 / 'result.json').read_bytes(), (out2 / 'result.json').read_bytes())
            self.assertEqual((out1 / 'discussion.md').read_bytes(), (out2 / 'discussion.md').read_bytes())
            v = hp_build.verify_build(str(ASSET_CASE), self.ledger, self.plan, self.curated, str(out1))
            self.assertTrue(v['match'])
            self.assertEqual(v['status'], 'complete')
            self.assertEqual(v['counts'], {'high': 0, 'medium': 0, 'low': 0})
            for name in ['result.json', 'discussion.md']:
                info = v['files'][name]
                self.assertTrue(info['same'])
                self.assertEqual(info['sha256_existing'], info['sha256_rebuilt'])
            (out1 / 'discussion.md').write_text('被篡改的正文。', encoding='utf-8')
            v2 = hp_build.verify_build(str(ASSET_CASE), self.ledger, self.plan, self.curated, str(out1))
            self.assertFalse(v2['match'])
            self.assertFalse(v2['files']['discussion.md']['same'])
            self.assertTrue(v2['files']['result.json']['same'])


class DemoAndCliTests(unittest.TestCase):
    def test_evaluate_and_demo(self):
        naive = ASSET_NAIVE.read_text(encoding='utf-8')
        curated = ASSET_CURATED.read_text(encoding='utf-8')
        ev = hp_build.evaluate_texts(str(ASSET_CASE), naive, curated)
        self.assertEqual(ev['case_id'], 'synthetic-hedging-case-01')
        self.assertEqual(ev['required'], ['O01', 'O02', 'O04', 'O05'])
        rows = ev['rows']
        self.assertIn('naive', rows)
        self.assertEqual(len(rows), 2)
        other = [k for k in rows if k != 'naive'][0]
        self.assertEqual(rows['naive']['status_suggestion'], 'needs_review')
        self.assertEqual(rows['naive']['high'], 3)
        self.assertEqual(rows['naive']['medium'], 10)
        self.assertEqual(rows['naive']['unverified_defect_promotions'], 1)
        self.assertEqual(rows['naive']['fabricated_numbers'], 1)
        self.assertEqual(rows['naive']['causal_overclaims'], 1)
        self.assertEqual(rows[other]['status_suggestion'], 'complete')
        self.assertEqual(rows[other]['high'], 0)
        self.assertEqual(rows[other]['medium'], 0)
        self.assertEqual(rows[other]['unverified_defect_promotions'], 0)
        with tempfile.TemporaryDirectory() as tmp:
            summary = hp_demo.run_demo(str(Path(tmp) / 'demo'))
            self.assertEqual(summary['case_id'], 'synthetic-hedging-case-01')
            self.assertEqual(summary['pipeline']['status'], 'complete')
            self.assertEqual(summary['pipeline']['counts'], {'high': 0, 'medium': 0, 'low': 0})
            self.assertTrue(summary['verify']['match'])
            self.assertEqual(summary['comparison']['naive']['high'], 3)
            self.assertEqual(summary['comparison']['naive']['medium'], 10)
            self.assertEqual(summary['ledger_counts']['ambiguous'], 1)
            self.assertTrue((Path(tmp) / 'demo' / 'work' / 'demo_summary.json').is_file())
            self.assertTrue((Path(tmp) / 'demo' / 'output' / 'result.json').is_file())

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            r = run_cli('inspect', ASSET_CASE)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('synthetic-hedging-case-01', r.stdout)
            ledger = tmp / 'ledger.json'
            plan = tmp / 'plan.json'
            self.assertEqual(run_cli('ledger', ASSET_CASE, '--out', ledger).returncode, 0)
            self.assertEqual(run_cli('plan', ASSET_CASE, '--ledger', ledger, '--out', plan).returncode, 0)
            self.assertIn('items', json.loads(ledger.read_text(encoding='utf-8')))
            self.assertIn('items', json.loads(plan.read_text(encoding='utf-8')))
            lint_ok = run_cli('lint', ASSET_CASE, '--ledger', ledger, '--plan', plan,
                              '--draft', ASSET_CURATED, '--out', tmp / 'lint.json')
            self.assertEqual(lint_ok.returncode, 0, lint_ok.stderr)
            self.assertEqual(json.loads((tmp / 'lint.json').read_text(encoding='utf-8'))['counts']['high'], 0)
            lint_bad = run_cli('lint', ASSET_CASE, '--ledger', ledger, '--plan', plan,
                               '--draft', ASSET_NAIVE, '--out', tmp / 'lint_bad.json')
            self.assertEqual(lint_bad.returncode, 1)
            self.assertGreater(json.loads((tmp / 'lint_bad.json').read_text(encoding='utf-8'))['counts']['high'], 0)
            out = tmp / 'out'
            build = run_cli('build', ASSET_CASE, '--ledger', ledger, '--plan', plan,
                            '--draft', ASSET_CURATED, '--out', out, '--report-dir', tmp / 'work')
            self.assertEqual(build.returncode, 0, build.stderr)
            result = json.loads((out / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['case_id'], 'synthetic-hedging-case-01')
            self.assertEqual(result['status'], 'complete')
            self.assertEqual(list(result.keys())[0], 'case_id')
            verify = run_cli('verify', ASSET_CASE, '--ledger', ledger, '--plan', plan,
                             '--draft', ASSET_CURATED, '--out', out)
            self.assertEqual(verify.returncode, 0, verify.stderr)
            self.assertTrue(verify.stdout.strip())
            demo = run_cli('demo', tmp / 'demo')
            self.assertEqual(demo.returncode, 0, demo.stderr + demo.stdout)

    def test_cli_error_handling(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            r = run_cli('inspect', tmp / 'no-such-case.json')
            self.assertEqual(r.returncode, 2)
            self.assertIn('error', r.stderr.lower())
            bad = tmp / 'bad.json'
            bad.write_text('{not valid json', encoding='utf-8')
            r = run_cli('inspect', bad)
            self.assertEqual(r.returncode, 2)
            self.assertIn('error', r.stderr.lower())
            empty = tmp / 'empty.json'
            empty.write_text('{}', encoding='utf-8')
            r = run_cli('inspect', empty)
            self.assertEqual(r.returncode, 0)
            self.assertTrue(r.stdout.strip())
            arr = tmp / 'arr.json'
            arr.write_text('[]', encoding='utf-8')
            r = run_cli('inspect', arr)
            self.assertEqual(r.returncode, 2)
            self.assertIn('error', r.stderr.lower())
            self.assertEqual(run_cli('ledger', ASSET_CASE, '--out', tmp / 'l.json').returncode, 0)
            r2 = run_cli('lint', ASSET_CASE, '--ledger', tmp / 'l.json', '--plan', tmp / 'missing-plan.json',
                         '--draft', ASSET_CURATED)
            self.assertEqual(r2.returncode, 2)
            self.assertIn('error', r2.stderr.lower())


class ContractFallbackTests(unittest.TestCase):
    def test_word_range_bounds_and_caution_negation(self):
        r = hp_io.parse_word_range('不少于 400 字，不超过 600 字')
        self.assertEqual((r['lo'], r['hi']), (400, 600))
        r = hp_io.parse_word_range('不超过 600 字')
        self.assertEqual((r['lo'], r['hi']), (None, 600))
        self.assertEqual(hp_io.parse_contract_spec('please output something readable'), [])
        self.assertEqual([f['field'] for f in hp_io.parse_contract_spec('discussion')], ['discussion'])
        loaded, ledger, plan = asset_env()
        rep = hp_analyze.lint_draft('[O05:B] 横断面设计只能反映同一时点关联，结果应谨慎解读。', ledger, plan, loaded)
        self.assertIn('UNLICENSED_BOILERPLATE', code_set(rep))
        rep = hp_analyze.lint_draft('[O05:B] 横断面设计只能反映同一时点关联，无需谨慎解读。', ledger, plan, loaded)
        self.assertNotIn('UNLICENSED_BOILERPLATE', code_set(rep))

    def test_contract_from_text_table_and_json(self):
        doc = ('| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n'
               '| `case_id` | string | 原样带回 |\n'
               '| `result` | object | 含 `discussion` 与 `word_count` |\n'
               '| `evidence` | array | 核对记录 |\n'
               '| `status` | string | 成功/部分完成/无法判断/失败 |\n'
               '| `uncertainties` | array | 不确定说明 |\n')
        fs = hp_io.contract_from_text(doc)
        self.assertEqual([f['field'] for f in fs],
                         ['case_id', 'result', 'evidence', 'status', 'uncertainties'])
        self.assertEqual(fs[1]['children'], ['discussion', 'word_count'])
        self.assertEqual(hp_io.detect_status_vocab(doc), 'zh')
        sample = '```json\n{"case_id": "C01", "result": {"discussion": "x", "word_count": 3}, "status": "ok", "uncertainties": []}\n```'
        fs2 = hp_io.contract_from_text(sample)
        self.assertEqual([f['field'] for f in fs2], ['case_id', 'result', 'status', 'uncertainties'])
        self.assertEqual(fs2[1]['children'], ['discussion', 'word_count'])
        self.assertEqual(hp_io.detect_status_vocab('统一输出说明：写入 result.json'), 'en')

    def test_env_layout_contract_fallback_and_localized_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'input'
            cdir = root / 'environment' / 'cases' / 'C01'
            cdir.mkdir(parents=True)
            common = root / 'environment' / 'common'
            common.mkdir(parents=True)
            (common / 'output-requirements.md').write_text(
                '## 输出要求\n结果写入 /app/output/result.json，字段如下：\n\n'
                '| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n'
                '| `case_id` | string | 原样带回 |\n'
                '| `result` | object | 含 `discussion` 与 `word_count` |\n'
                '| `evidence` | array | 核对记录 |\n'
                '| `status` | string | 成功/部分完成/无法判断/失败 |\n'
                '| `uncertainties` | array | 不确定说明 |\n', encoding='utf-8')
            mat = root / 'environment' / 'materials'
            mat.mkdir(parents=True)
            (mat / 'notes.md').write_text('外部材料：原始记录共纳入 412 人。', encoding='utf-8')
            case = {
                'case_id': 'env-case-01',
                'style_requirements': '请用中文撰写讨论，不少于 10 字，不要使用小标题。',
                'research_records': '单臂观察，共纳入 412 人。',
                'outline': [{'id': 'O01', 'text': '仅纳入单一中心，样本量较小。', 'source_status': '设计边界'}],
            }
            (cdir / 'input.json').write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            loaded = hp_io.load_case(str(cdir))
            self.assertEqual(loaded['contract_source'], 'requirements_doc')
            self.assertEqual(loaded['status_vocab'], 'zh')
            self.assertEqual([f['field'] for f in loaded['fields']],
                             ['case_id', 'result', 'evidence', 'status', 'uncertainties'])
            self.assertIn('412', loaded['materials_text'])
            self.assertEqual(loaded['material_files'], ['notes.md'])
            ledger = hp_analyze.build_ledger(loaded)
            plan = hp_plan.default_plan(ledger, loaded)
            self.assertTrue(plan['no_headings'])
            res = hp_build.build_all(str(cdir), ledger, plan, '[O01:B] 本研究仅纳入单一中心，样本量较小。',
                                     str(Path(tmp) / 'out'), report_dir=str(Path(tmp) / 'work'))
            result = res['result']
            self.assertEqual(result['case_id'], 'env-case-01')
            self.assertEqual(result['status'], '成功')
            self.assertEqual(result['result']['discussion'], res['clean'])
            self.assertEqual(result['result']['word_count'], res['report']['metrics']['word_count'])
            self.assertIsInstance(result['evidence'], list)
            self.assertEqual(result['evidence'][0]['check'], 'lint')
            self.assertIn('uncertainties', result)
            self.assertNotIn('uncertainty', result)
            self.assertEqual(res['report']['status'], 'complete')


class RoundFourRegressionTests(unittest.TestCase):
    def test_status_alias_negation_and_exact_match(self):
        ns = hp_lexicon.normalize_status
        cs = hp_lexicon.classify_status
        for v in ['unverified', 'unconfirmed', 'not_verified', 'not confirmed', 'unestablished',
                  '未核实', '未确认', '未证实']:
            self.assertEqual(ns(v), 'unverified', v)
        for v in ['verified', 'confirmed', 'confirmed_fact', '已核实', '已证实']:
            self.assertEqual(ns(v), 'fact', v)
        self.assertEqual(cs('x', {'source_status': 'unverified'})[0], 'unverified')
        self.assertEqual(cs('x', {'status': 'unconfirmed'})[0], 'unverified')
        self.assertEqual(cs('x', {'verification': 'not verified'})[0], 'unverified')
        self.assertEqual(cs('x', {'evidence_status': 'verified'})[0], 'fact')
        self.assertEqual(ns('设计边界'), 'boundary')
        self.assertEqual(ns('未报告'), 'unreported')
        self.assertEqual(ns('阴性结果'), 'negative')
        self.assertIsNone(ns('something-else'))

    def test_interrogative_open_question_not_flagged(self):
        loaded, ledger, plan = asset_env()
        for text in ['[O03:Q] 是否存在混杂因素尚不清楚。',
                     '[O03:Q] 其他因素是否会构成混杂，现有记录尚无法回答。',
                     '[O03:Q] 工作压力等其他因素是否会混杂这一关联，现有记录尚无法回答。']:
            rep = hp_analyze.lint_draft(text, ledger, plan, loaded)
            codes = code_set(rep)
            self.assertNotIn('UNVERIFIED_AS_DEFECT', codes, text)
            self.assertNotIn('UNLICENSED_TOPIC', codes, text)
            self.assertNotIn('ROLE_STATUS_MISMATCH', codes, text)
        rep = hp_analyze.lint_draft('[O03:Q] 本研究存在明显局限，这是本研究的一项局限。', ledger, plan, loaded)
        self.assertIn('UNVERIFIED_AS_DEFECT', code_set(rep))
        rep = hp_analyze.lint_draft('[O03:Q] 这是否是一项研究局限，本研究存在明显局限？', ledger, plan, loaded)
        self.assertIn('UNVERIFIED_AS_DEFECT', code_set(rep))

    def test_marker_after_sentence_punctuation_merges(self):
        loaded, ledger, plan = asset_env()
        text = ('绿地暴露最高三分位组平均睡眠时长为 7.1 小时。[O01:F]。\n\n'
                '调整年龄与体质指数后差值仍为 0.5 小时（95% CI 0.2–0.8）。[O02:F]\n\n'
                '未观察到绿地暴露与入睡困难之间的显著关联（OR 1.04，95% CI 0.86–1.26）[O04:N]。\n\n'
                '横断面设计只能反映同一时点关联，不能确立时间顺序；样本来自单一城市两个社区，年龄范围限 18–65 岁。[O05:B]。')
        clean = hp_plan.compile_clean(text)
        self.assertNotIn('。。', clean)
        self.assertNotIn('[', clean)
        self.assertEqual(hp_analyze.check_clean(clean), '')
        self.assertIn('为 7.1 小时。', clean)
        self.assertIn('（95% CI 0.2–0.8）。', clean)
        rep = hp_analyze.lint_draft(text, ledger, plan, loaded)
        self.assertEqual(rep['coverage']['missing'], [])
        self.assertEqual(rep['counts']['high'], 0)
        codes = code_set(rep)
        for c in ['UNTAGGED_SENTENCE', 'REQUIRED_ITEM_MISSING', 'TAG_UNKNOWN', 'RESIDUAL_MARKER']:
            self.assertNotIn(c, codes)

    def test_run_summary_is_deterministic_with_hashes(self):
        loaded, ledger, plan = asset_env()
        curated = ASSET_CURATED.read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            hp_build.build_all(str(ASSET_CASE), ledger, plan, curated, str(tmp / 'o1'), report_dir=str(tmp / 'w1'))
            hp_build.build_all(str(ASSET_CASE), ledger, plan, curated, str(tmp / 'o2'), report_dir=str(tmp / 'w2'))
            b1 = (tmp / 'w1' / 'run_summary.json').read_bytes()
            b2 = (tmp / 'w2' / 'run_summary.json').read_bytes()
            self.assertEqual(b1, b2)
            summary = json.loads(b1.decode('utf-8'))
            self.assertEqual(summary['rule_version'], 'whp-rules-v1')
            self.assertEqual(summary['case_id'], 'synthetic-hedging-case-01')
            self.assertEqual(summary['status'], 'complete')
            self.assertEqual(summary['counts'], {'high': 0, 'medium': 0, 'low': 0})
            self.assertEqual(summary['coverage_missing'], [])
            self.assertEqual(summary['result_sha256'],
                             hashlib.sha256((tmp / 'o1' / 'result.json').read_bytes()).hexdigest())
            self.assertEqual(summary['discussion_sha256'],
                             hashlib.sha256((tmp / 'o1' / 'discussion.md').read_bytes()).hexdigest())
            text = b1.decode('utf-8')
            self.assertNotIn('\\', text)
            self.assertNotIn(':/', text)
            ver = hp_build.verify_build(str(ASSET_CASE), ledger, plan, curated, str(tmp / 'o1'))
            self.assertTrue(ver['match'])

    def test_contract_dotted_fields_and_dict_outline(self):
        doc = ('| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n'
               '| `case_id` | string | 原样带回 |\n'
               '| `result.discussion` | string | 正文 |\n'
               '| `result.word_count` | integer | 字数 |\n'
               '| `status` | string | 状态 |\n')
        fs = hp_io.contract_from_text(doc)
        self.assertEqual([f['field'] for f in fs], ['case_id', 'result', 'status'])
        self.assertEqual(fs[1]['children'], ['discussion', 'word_count'])
        self.assertEqual(fs[1]['type'], 'object')
        doc2 = ('| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n'
                '| `result` | object | 含 `discussion` |\n'
                '| `result.discussion` | string | 正文 |\n'
                '| `result.word_count` | integer | 字数 |\n')
        fs2 = hp_io.contract_from_text(doc2)
        self.assertEqual([f['field'] for f in fs2], ['result'])
        self.assertEqual(fs2[0]['children'], ['discussion', 'word_count'])
        items = hp_io.extract_outline_items({'发现': ['甲句。', '乙句。'],
                                             '边界': [{'id': 'B1', 'text': '仅限单中心。'}]})
        self.assertEqual([it['id'] for it in items], ['O01', 'O02', 'B1'])
        self.assertEqual([it['meta'].get('section') for it in items], ['发现', '发现', '边界'])


class RoundFiveFixTests(unittest.TestCase):
    def test_file_names_do_not_become_dotted_contract_fields(self):
        doc = ('## 输出要求\n'
               '| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n'
               '| `case_id` | string | 原样带回 |\n'
               '| `discussion` | string | 讨论正文 |\n'
               '| `word_count` | integer | 字数 |\n\n'
               '## 输出文件\n'
               '| 文件 | 说明 |\n| --- | --- |\n'
               '| `result.json` | 结果 |\n'
               '| `discussion.md` | 正文 |\n'
               '| `notes.txt` | 备注 |\n')
        fs = hp_io.contract_from_text(doc)
        self.assertEqual([f['field'] for f in fs], ['case_id', 'discussion', 'word_count'])
        self.assertEqual(fs[1]['type'], 'string')
        self.assertNotIn('children', fs[1])
        doc2 = '必须包含字段 `case_id`、`discussion`，并将正文写入 `discussion.md`、结果写入 `result.json`。'
        fs2 = hp_io.contract_from_text(doc2)
        self.assertEqual([f['field'] for f in fs2], ['case_id', 'discussion'])
        self.assertNotIn('children', fs2[1])

    def test_dotted_child_ignored_for_string_parent(self):
        doc = ('| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n'
               '| `discussion` | string | 正文 |\n'
               '| `discussion.meta` | string | 额外 |\n')
        fs = hp_io.contract_from_text(doc)
        self.assertEqual([f['field'] for f in fs], ['discussion'])
        self.assertEqual(fs[0]['type'], 'string')
        self.assertNotIn('children', fs[0])

    def test_requirements_mentioning_discussion_md_builds_string_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'input'
            cdir = root / 'environment' / 'cases' / 'C01'
            cdir.mkdir(parents=True)
            common = root / 'environment' / 'common'
            common.mkdir(parents=True)
            (common / 'output-requirements.md').write_text(
                '输出要求：结果写入 /app/output/result.json，字段必须包含 `case_id`、`discussion`、`word_count`；'
                '正文另存为 `discussion.md`，素材说明见 `notes.txt`。\n', encoding='utf-8')
            case = {
                'case_id': 'md-mention-01',
                'style_requirements': '请用中文撰写讨论，不少于 10 字，不要使用小标题。',
                'research_records': '单臂观察，共纳入 412 人，均为成年人。',
                'outline': [{'id': 'O01', 'text': '共纳入 412 人且均为成年人。', 'source_status': '已核实'}],
            }
            (cdir / 'input.json').write_text(json.dumps(case, ensure_ascii=False), encoding='utf-8')
            loaded = hp_io.load_case(str(cdir))
            self.assertEqual(loaded['contract_source'], 'requirements_doc')
            self.assertEqual([f['field'] for f in loaded['fields']], ['case_id', 'discussion', 'word_count'])
            ledger = hp_analyze.build_ledger(loaded)
            plan = hp_plan.default_plan(ledger, loaded)
            res = hp_build.build_all(str(cdir), ledger, plan, '[O01:F] 本研究共纳入 412 人，均为成年人。',
                                     str(Path(tmp) / 'out'), report_dir=str(Path(tmp) / 'work'))
            result = res['result']
            self.assertIsInstance(result['discussion'], str)
            self.assertEqual(result['discussion'], res['clean'])
            self.assertNotIn('md', result)
            self.assertEqual(result['word_count'], res['report']['metrics']['word_count'])
            self.assertEqual(res['report']['status'], 'complete')

    def test_status_alias_per_match_negation_and_section_fallback(self):
        ns = hp_lexicon.normalize_status
        self.assertEqual(ns('已核实（无改动）'), 'fact')
        self.assertEqual(ns('已核实事实（非局限）'), 'fact')
        self.assertEqual(ns('unverified_fact'), 'unverified')
        self.assertEqual(ns('unconfirmed finding'), 'unverified')
        self.assertEqual(ns('not reported'), 'unreported')
        self.assertEqual(ns('未核实'), 'unverified')
        cs = hp_lexicon.classify_status
        items = hp_io.extract_outline_items({'已核实事实': ['共纳入 412 人。'],
                                             '待核实问题': ['工作压力可能影响结果。'],
                                             '研究局限': ['仅纳入单一中心。']})
        by = {it['id']: it for it in items}
        self.assertEqual(cs(by['O01']['text'], by['O01']['meta']), ('fact', 'meta:section'))
        self.assertEqual(cs(by['O02']['text'], by['O02']['meta']), ('unverified', 'meta:section'))
        self.assertEqual(cs(by['O03']['text'], by['O03']['meta'])[0], 'boundary')
        self.assertEqual(cs('x', {'source_status': '已核实', 'section': '待核实问题'})[0], 'fact')
        self.assertEqual(cs('任意句子。', {'section': '背景'})[0], 'ambiguous')


if __name__ == '__main__':
    unittest.main()
