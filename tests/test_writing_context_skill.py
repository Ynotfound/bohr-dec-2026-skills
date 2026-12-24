"""Tests for the writing-context skill (synthetic data only, offline)."""
import base64
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

SKILL = Path(__file__).resolve().parents[1] / "skills" / "writing-context"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import wc_auto
import wc_build
import wc_check
import wc_context
import wc_demo
import wc_docx
import wc_features
import wc_io
import wc_io_candidates


def load_asset(name):
    return json.loads((ASSETS / name).read_text(encoding="utf-8"))


def run_cli(*args):
    cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "wctx.py")] + [str(a) for a in args]
    cp = subprocess.run(cmd, capture_output=True, encoding="utf-8")
    return cp.returncode, cp.stdout, cp.stderr


def codes_of(findings):
    return {f["code"] for f in findings}


def _parse_frontmatter_block(block):
    """Minimal YAML frontmatter parser used when PyYAML is unavailable."""
    data, key = {}, None
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = line.lstrip()[2:].strip() if line.lstrip().startswith("- ") else ""
        if item and key and data.get(key) == []:
            if len(item) >= 2 and item[0] in (chr(39), chr(34)) and item[-1] == item[0]:
                item = item[1:-1]
            data[key].append(item)
            continue
        if ":" not in line:
            raise ValueError("frontmatter line is not a mapping entry: " + line)
        k, v = line.split(":", 1)
        key = k.strip()
        v = v.strip()
        if v == "":
            data[key] = []
        elif len(v) >= 2 and v[0] in (chr(39), chr(34)) and v[-1] == v[0]:
            data[key] = v[1:-1]
        else:
            if ": " in v:
                raise ValueError("plain scalar contains invalid colon-space: " + line)
            data[key] = v
    return data


def load_frontmatter(text):
    head = text.split("---", 2)[1]
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml is not None:
        return yaml.safe_load(head)
    return _parse_frontmatter_block(head)


SMALL_PARAS = [
    {"text": "一、方法", "style": "Heading1"},
    {"text": "本步骤按以下顺序进行：首先清洗数据，其次拟合模型，最后验证残差。仅纳入完整观测，样本量均大于200。"},
    {"text": "需要强调的是，该结论并非最终定论，其适用范围可能有限。"},
    {"text": "利益冲突声明：作者声明无利益冲突，无需伦理审查。"},
]


def small_case(edit_scope=None):
    return {
        "case_id": "T01",
        "manuscript_paragraphs": SMALL_PARAS,
        "edit_scope": edit_scope or [{"start": 1, "end": 3}],
        "locked": [{"paragraphs": [4]}],
        "candidates": [
            {"id": "T01-1", "quote": "首先清洗数据，其次拟合模型，最后验证残差", "trigger": "序数编号结构"},
            {"id": "T01-2", "quote": "需要强调的是", "trigger": "强调提示语"},
            {"id": "T01-3", "quote": "仅纳入完整观测，样本量均大于200", "trigger": "绝对化程度词"},
            {"id": "T01-4", "quote": "无需伦理审查", "trigger": "否定词"},
        ],
        "output_contract": {"case_id": "str", "result": {"judgments": "list", "summary": "obj"},
                            "evidence": "list", "status": "str", "uncertainties": "list"},
    }


def sample_ws():
    case = load_asset("sample_case.json")
    return case, wc_context.build_worksheet(case)


def sample_result():
    case, ws = sample_ws()
    res, report = wc_build.build(case, load_asset("sample_decisions.json"), worksheet=ws)
    return case, ws, res, report


CASES = [("S01", "sample_case.json", "sample_labels.json"),
         ("S02", "sample_ecology_case.json", "sample_ecology_labels.json"),
         ("S03", "sample_sociology_case.json", "sample_sociology_labels.json"),
         ("S04", "sample_english_case.json", "sample_english_labels.json")]


def case_auto(cfile, lfile):
    case = load_asset(cfile)
    labels = load_asset(lfile)["labels"]
    ws = wc_context.build_worksheet(case, base_dir=ASSETS)
    auto = wc_auto.auto_decisions(ws)
    res, report = wc_build.build(case, auto, worksheet=ws, base_dir=ASSETS)
    return case, labels, ws, auto, res, report


class TestPackaging(unittest.TestCase):
    def test_frontmatter_and_required_files(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        head = text.split("---", 2)[1]
        meta = load_frontmatter(text)
        self.assertIsInstance(meta, dict)
        self.assertEqual(meta.get("name"), "writing-context")
        self.assertIsInstance(meta.get("description"), str)
        desc = meta["description"]
        self.assertTrue(any(0x4e00 <= ord(ch) <= 0x9fff for ch in desc))
        self.assertNotIn("keywords", desc)
        self.assertIsInstance(meta.get("keywords"), list)
        self.assertGreaterEqual(len(meta["keywords"]), 4)
        self.assertIn("writing-context", meta["keywords"])
        self.assertIn("wctx.py solve", text)
        self.assertIn("wc_auto.py", text)
        self.assertIn("candidate_source", text)
        self.assertRegex(head, "[\u4e00-\u9fff]")
        gh = (SKILL / "GITHUB_URL.txt").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(gh, ["https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/writing-context", "SKILL.md"])
        lic = (SKILL / "LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("MIT", lic)
        self.assertIn("Copyright (c) 2026 Ynotfound", lic)
        sub = (SKILL / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(heading, sub)
        self.assertIn("不代表官方评分", sub)
        self.assertTrue((SKILL / "references" / "rules.md").is_file())
        self.assertTrue((SKILL / "references" / "contract.md").is_file())

    def test_repo_hygiene_utf8_and_limits(self):
        files = sorted(p for p in SKILL.rglob("*") if p.is_file())
        self.assertGreaterEqual(len(files), 12)
        self.assertLessEqual(len(files), 50)
        self.assertFalse([p for p in SKILL.rglob("*") if "__pycache__" in p.parts])
        banned_suffix = (".pyc", ".pyo", ".jsonl", ".zip", ".png", ".jpg", ".jpeg", ".pdf", ".docx", ".pptx", ".xlsx")
        bad_literals = ["/mnt" + "/e", "token" + "=", "password" + "=", "@hot" + "mail",
                        "@out" + "look", "paid-" + "web", "/home" + "/"]
        total = 0
        bs = chr(92)
        for p in files:
            self.assertNotIn(p.suffix.lower(), banned_suffix, str(p))
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, str(p))
            total += len(data)
            text = data.decode("utf-8")
            self.assertFalse(text.startswith("\ufeff"), str(p))
            low = text.lower()
            for bad in bad_literals:
                self.assertNotIn(bad, low, str(p))
            self.assertNotIn("e:" + bs + "document", low, str(p))
            self.assertNotIn("users" + bs, low, str(p))
        self.assertLessEqual(total, 2 * 1024 * 1024)

    def test_assets_are_synthetic_and_consistent(self):
        case = load_asset("sample_case.json")
        labels = load_asset("sample_labels.json")
        dec = load_asset("sample_decisions.json")
        cfg = load_asset("config_template.json")
        ids = [c["id"] for c in case["candidates"]]
        self.assertEqual(ids, ["S01-%d" % i for i in range(1, 13)])
        self.assertIn("不代表官方评分", labels["note"])
        self.assertEqual(sorted(labels["labels"].keys()), sorted(ids))
        self.assertEqual(sorted(d["id"] for d in dec["decisions"]), sorted(ids))
        for v in (labels["labels"][k]["verdict"] for k in labels["labels"]):
            self.assertIn(v, ("应修改", "应保留"))
        self.assertIsInstance(cfg["extra_protected"], list)

    def test_new_synthetic_cases_and_labels(self):
        cases = [("S02", "sample_ecology_case.json", "sample_ecology_labels.json", 12, 4, True),
                 ("S03", "sample_sociology_case.json", "sample_sociology_labels.json", 12, 5, False),
                 ("S04", "sample_english_case.json", "sample_english_labels.json", 14, 6, True)]
        for cid, cf, lf, total, revise, has_contract in cases:
            case = load_asset(cf)
            labels = load_asset(lf)
            self.assertEqual(case["case_id"], cid)
            self.assertIn("虚构", json.dumps(case, ensure_ascii=False))
            self.assertIn("不代表官方评分", labels["note"])
            ids = [c["id"] for c in case["candidates"]]
            self.assertEqual(ids, ["%s-%d" % (cid, i) for i in range(1, total + 1)])
            self.assertEqual(sorted(labels["labels"].keys()), sorted(ids))
            verdicts = [labels["labels"][k]["verdict"] for k in ids]
            self.assertEqual(verdicts.count("应修改"), revise)
            self.assertEqual(verdicts.count("应保留"), total - revise)
            for k in ids:
                self.assertTrue(labels["labels"][k]["function"].strip())
            self.assertEqual("output_contract" in case, has_contract)
            self.assertTrue(case["locked"])
            for c in case["candidates"]:
                self.assertTrue(c["quote"].strip() and c["trigger"].strip())


class TestDocxAndIO(unittest.TestCase):
    def test_docx_roundtrip_with_highlights(self):
        paras = [
            {"text": "一、引言", "style": "Heading1"},
            {"text": "普通段落没有高亮。"},
            {"text": "前文与高亮片段以及后文。", "highlights": [[3, 7]]},
        ]
        data = wc_docx.build_docx_bytes(paras)
        out = wc_docx.parse_docx_bytes(data)
        self.assertEqual([p["index"] for p in out], [1, 2, 3])
        self.assertEqual([p["text"] for p in out], [p["text"] for p in paras])
        self.assertEqual(out[0]["style"], "Heading1")
        self.assertEqual(out[1]["highlights"], [])
        self.assertEqual(out[2]["highlights"], [[3, 7]])
        self.assertEqual(out[2]["text"][3:7], "高亮片段")
        with tempfile.TemporaryDirectory() as td:
            path = wc_docx.build_docx_file(Path(td) / "x.docx", paras)
            self.assertEqual(wc_docx.parse_docx_file(path), out)

    def test_docx_bad_input_has_readable_error(self):
        with self.assertRaises(ValueError) as ctx:
            wc_docx.parse_docx_bytes(b"not a zip archive")
        self.assertIn("docx", str(ctx.exception).lower())

    def test_manuscript_variants(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            paras = [{"text": "第一段测试文本。", "style": "Heading1"}, {"text": "第二段测试文本。"}]
            ms = wc_io.load_manuscript({"manuscript_paragraphs": paras})
            self.assertEqual(ms["format"], "paragraphs")
            self.assertEqual([p["text"] for p in ms["paragraphs"]], ["第一段测试文本。", "第二段测试文本。"])
            ms = wc_io.load_manuscript({"manuscript_text": "第一段。\n第二段。"})
            self.assertEqual(ms["format"], "text")
            self.assertEqual([p["text"] for p in ms["paragraphs"]], ["第一段。", "第二段。"])
            (td / "paper.txt").write_text("文本文件第一段。\n文本文件第二段。", encoding="utf-8")
            ms = wc_io.load_manuscript({"manuscript_path": "paper.txt"}, base_dir=td)
            self.assertEqual(ms["format"], "file:.txt")
            self.assertEqual(len(ms["paragraphs"]), 2)
            wc_docx.build_docx_file(td / "paper.docx", [{"text": "文档第一段。"}, {"text": "文档第二段，高亮内容。", "highlights": [[6, 10]]}])
            ms = wc_io.load_manuscript({"docx_path": "paper.docx"}, base_dir=td)
            self.assertEqual(ms["format"], "file:.docx")
            self.assertEqual(ms["paragraphs"][1]["highlights"], [[6, 10]])
            docx_bytes = wc_docx.build_docx_bytes([{"text": "第二段测试文本，含高亮片段。", "highlights": [[9, 13]]}])
            ms = wc_io.load_manuscript({"docx_base64": base64.b64encode(docx_bytes).decode("ascii")})
            self.assertEqual(ms["format"], "docx-base64")
            self.assertEqual(ms["paragraphs"][0]["highlights"], [[9, 13]])
            empty = td / "empty"
            empty.mkdir()
            ms = wc_io.load_manuscript({"case_id": "X"}, base_dir=empty)
            self.assertEqual(ms["paragraphs"], [])
            self.assertTrue(ms["warnings"])

    def test_candidates_scope_notes_and_contract(self):
        case = {
            "case_id": "C09",
            "text": "句子一。句子二。",
            "candidates": [
                "片段甲",
                {"id": "c1", "quote": "片段乙", "trigger": "规则A", "paragraph": 1},
                {"id": "c1", "text": "片段丙", "rule": "规则B"},
            ],
            "edit_scope": {"paragraphs": [1, 2]},
            "locked": ["锁定声明"],
            "terminology": {"倒U形": "先升后降"},
            "output_contract": {"case_id": "str", "result": {"judgments": "list", "summary": "obj"},
                                "evidence": "list", "status": "str", "uncertainties": "list"},
        }
        items, warns = wc_io_candidates.extract_candidates(case, None, "C09")
        self.assertEqual([it["id"] for it in items], ["C09-1", "c1", "c1#2"])
        self.assertEqual(items[0]["quote"], "片段甲")
        self.assertEqual(items[1]["quote"], "片段乙")
        self.assertEqual(items[1]["trigger"], "规则A")
        self.assertEqual(items[2]["quote"], "片段丙")
        self.assertEqual(items[2]["trigger"], "规则B")
        self.assertTrue(any("duplicate candidate id" in w for w in warns))
        scope = wc_io_candidates.extract_scope(case)
        self.assertEqual(scope["edit_scope"][0]["paragraphs"], [1, 2])
        self.assertEqual(scope["locked"][0]["text"], "锁定声明")
        notes = wc_io_candidates.extract_notes(case)
        self.assertTrue(any("倒U形" in (n["key"] + n["text"]) for n in notes))
        contract = wc_io_candidates.find_contract(case)
        self.assertEqual(wc_io_candidates.contract_top_fields(contract),
                         ["case_id", "result", "evidence", "status", "uncertainties"])


class TestContext(unittest.TestCase):
    def test_locate_methods(self):
        paras = wc_io.normalize_paragraphs([
            {"text": "第一段内容。含空格与全角符号：测试（示例）。"},
            {"text": "深度学习模型在图像识别中表现良好，速度快且稳定，值得进一步研究。"},
        ])
        ms = "\n".join(p["text"] for p in paras)
        self.assertEqual(wc_context.locate_in_text(ms, "含空格与全角符号")["method"], "exact")
        loc = wc_context.locate_in_text(ms, "含空格与全角符号:测试(示例)")
        self.assertTrue(loc["found"])
        self.assertEqual(loc["method"], "normalized")
        loc = wc_context.locate_in_text(ms, "深度学习模型在图像识别中表现良好，速度快且稳定，值得进一步探究")
        self.assertTrue(loc["found"])
        self.assertEqual(loc["method"], "fuzzy")
        self.assertGreater(loc["fuzzy_ratio"], 0.8)
        self.assertFalse(wc_context.locate_in_text(ms, "完全不存在的句子内容")["found"])
        hint = wc_context.locate_candidate(ms, paras, {"id": "x", "quote": "不存在的文字", "hints": {"start": 2}})
        self.assertEqual(hint["method"], "offset_hint")
        hl = wc_context.locate_candidate(ms, paras, {"id": "x", "quote": "不存在的文字", "hints": {}}, highlight=(1, 0, 5))
        self.assertEqual(hl["method"], "highlight")
        self.assertEqual(hl["paragraph_index"], 1)
        self.assertEqual(hl["matched_text"], "第一段内容")

    def test_feature_detection_and_trigger(self):
        keys = {h["key"] for h in wc_features.detect("因此，社区应当推广午睡管理方案，将老年人午睡时长控制在30分钟以内。")}
        self.assertIn("F7_causal", keys)
        self.assertIn("F8_claim", keys)
        self.assertNotIn("P3_condition_scope", keys)
        keys2 = {h["key"] for h in wc_features.detect("在调整年龄与教育年限后，长午睡组的认知评分显著低于短午睡组（P<0.05），差异有统计学意义。")}
        self.assertIn("P13_statistical_significance", keys2)
        self.assertIn("F1_degree", keys2)
        keys3 = {h["key"] for h in wc_features.detect("本研究为叙述性综述，仅提示午睡时长与认知功能之间存在关联，不能推断因果关系，结论的外推需谨慎。")}
        self.assertTrue({"P4_negation_contrast", "P5_evidence_limit", "P6_conclusion_limit"} <= keys3)
        self.assertIn("P3_condition_scope", {h["key"] for h in wc_features.detect("当温度升高时，反应加快。")})
        sentence = "值得注意的是，午睡并非越长越好。"
        self.assertTrue(wc_features.match_trigger("强调提示语", sentence, wc_features.detect(sentence))["reproduced"])
        miss = wc_features.match_trigger("绝对化程度词（脚本规则 R-EMPH-02）", "该段仅纳入观察性研究，样本量均大于500。", [])
        self.assertIs(miss["reproduced"], False)
        self.assertEqual(miss["families"], ["F1_degree"])

    def test_lens_rules_small_case(self):
        ws = wc_context.build_worksheet(small_case())
        by_id = {e["id"]: e for e in ws["candidates"]}
        s = ws["summary"]
        self.assertEqual((s["total"], s["located"], s["locked"], s["trigger_not_reproduced"]), (4, 4, 1, 1))
        self.assertEqual((s["lens_revise"], s["lens_keep"]), (1, 3))
        e1 = by_id["T01-1"]
        self.assertEqual((e1["lens"]["suggested"], e1["lens"]["confidence"]), ("keep", "high"))
        self.assertEqual(e1["scope"]["status"], "in_scope")
        self.assertIn("paragraph range 1-3", e1["scope"]["evidence"])
        self.assertTrue(any(p["key"] == "P2_method_order" and p["relation"] == "overlaps_span" for p in e1["protective_signals"]))
        e2 = by_id["T01-2"]
        self.assertEqual((e2["lens"]["suggested"], e2["lens"]["confidence"]), ("revise", "medium"))
        self.assertIn("packaging_outside_protected_statement", e2["lens"]["basis"])
        self.assertTrue(any(p["key"] == "P4_negation_contrast" and p["relation"] == "same_sentence" for p in e2["protective_signals"]))
        self.assertTrue(e2["questions"])
        e3 = by_id["T01-3"]
        self.assertEqual(e3["lens"]["suggested"], "keep")
        self.assertIs(e3["trigger_check"]["reproduced"], False)
        e4 = by_id["T01-4"]
        self.assertEqual(e4["scope"]["status"], "locked")
        self.assertEqual((e4["lens"]["suggested"], e4["lens"]["confidence"]), ("keep", "high"))

    def test_worksheet_sample_case(self):
        case, ws = sample_ws()
        s = ws["summary"]
        self.assertEqual((s["total"], s["located"], s["unlocated"]), (12, 12, 0))
        self.assertEqual((s["lens_revise"], s["lens_keep"]), (5, 7))
        self.assertEqual((s["locked"], s["trigger_not_reproduced"]), (1, 1))
        by_id = {e["id"]: e for e in ws["candidates"]}
        revise_ids = sorted(e["id"] for e in ws["candidates"] if e["lens"]["suggested"] == "revise")
        self.assertEqual(revise_ids, ["S01-1", "S01-10", "S01-11", "S01-2", "S01-9"])
        self.assertEqual(by_id["S01-12"]["scope"]["status"], "locked")
        self.assertIs(by_id["S01-4"]["trigger_check"]["reproduced"], False)
        self.assertEqual(by_id["S01-3"]["lens"]["confidence"], "high")
        self.assertEqual(by_id["S01-2"]["lens"]["confidence"], "medium")
        self.assertTrue(any("packaging_outside_protected_statement" in b for b in by_id["S01-2"]["lens"]["basis"]))
        self.assertEqual(ws["contract"]["top_fields"], ["case_id", "result", "evidence", "status", "uncertainties"])


class TestBuildCheck(unittest.TestCase):
    def test_build_sample_contract(self):
        case, ws, res, report = sample_result()
        labels = load_asset("sample_labels.json")["labels"]
        self.assertEqual(list(res.keys()), ["case_id", "result", "evidence", "status", "uncertainties"])
        self.assertEqual(res["case_id"], "S01")
        self.assertEqual(sorted(res["result"].keys()), ["judgments", "summary"])
        judgments = res["result"]["judgments"]
        self.assertEqual([j["id"] for j in judgments], [e["id"] for e in ws["candidates"]])
        self.assertEqual(len(judgments), 12)
        self.assertEqual((res["result"]["summary"]["revise"], res["result"]["summary"]["keep"]), (4, 8))
        self.assertTrue(res["status"].startswith("成功"))
        self.assertEqual(res["uncertainties"], [])
        for j in judgments:
            self.assertEqual(j["verdict"], labels[j["id"]]["verdict"])
            for key in ("features", "context_function", "evidence", "handling", "locator"):
                self.assertTrue(str(j[key]).strip(), (j["id"], key))
        self.assertEqual(len(res["evidence"]), 12)
        for e in res["evidence"]:
            self.assertTrue(e["candidate_id"] and e["quote"] and e["basis"] and e["locator"])
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(report["unknown_ids"], [])
        self.assertFalse(report["warnings"])

    def test_build_missing_and_downgrade(self):
        case, ws = sample_ws()
        dec = copy.deepcopy(load_asset("sample_decisions.json"))
        dec["decisions"] = [d for d in dec["decisions"] if d["id"] not in ("S01-2", "S01-7")]
        dec["status"] = "成功"
        res, report = wc_build.build(case, dec, worksheet=ws)
        self.assertEqual(report["missing_ids"], ["S01-2", "S01-7"])
        self.assertEqual(report["status_code"], "部分完成")
        self.assertTrue(res["status"].startswith("部分完成"))
        self.assertEqual(res["result"]["summary"]["judged"], 10)
        self.assertTrue(any("S01-2" in u for u in res["uncertainties"]))
        self.assertTrue(any("downgraded" in w for w in report["warnings"]))

    def test_build_invalid_unknown_incomplete(self):
        case, ws = sample_ws()
        dec = copy.deepcopy(load_asset("sample_decisions.json"))
        for d in dec["decisions"]:
            if d["id"] == "S01-1":
                d["verdict"] = "待定"
            if d["id"] == "S01-3":
                d["context_function"] = ""
        dec["decisions"].append({"id": "S99-1", "verdict": "应保留", "features": "x",
                                 "context_function": "x", "evidence": "x", "handling": "x"})
        dec["decisions"].append(dict(dec["decisions"][4]))
        res, report = wc_build.build(case, dec, worksheet=ws)
        self.assertEqual(report["invalid_verdict_ids"], ["S01-1"])
        self.assertEqual(report["unknown_ids"], ["S99-1"])
        self.assertEqual(report["incomplete_fields"], [{"id": "S01-3", "missing": ["context_function"]}])
        self.assertEqual(report["status_code"], "部分完成")
        self.assertTrue(any("S99-1" in u for u in res["uncertainties"]))
        self.assertTrue(any("S01-3" in u for u in res["uncertainties"]))
        self.assertTrue(any("duplicate decision" in w for w in report["warnings"]))
        self.assertNotIn("S99-1", [j["id"] for j in res["result"]["judgments"]])

    def test_check_clean_sample(self):
        case, ws, res, report = sample_result()
        findings, summary, stats = wc_check.check_result(case, res, worksheet=ws)
        self.assertEqual(summary["total"], 0, findings)
        self.assertEqual(summary["high"], 0)

    def test_check_flags_contract_and_rewrite(self):
        case, ws, res, report = sample_result()
        bad = copy.deepcopy(res)
        bad["result"]["rewritten_text"] = "这是改写稿"
        bad["case_id"] = "OTHER"
        bad["status"] = "unknown"
        bad["result"]["judgments"].append({"id": "S01-99", "verdict": "应修改", "features": "f",
                                            "context_function": "c", "evidence": "e", "handling": "h"})
        bad["result"]["judgments"] = [j for j in bad["result"]["judgments"] if j["id"] != "S01-5"]
        for j in bad["result"]["judgments"]:
            if j["id"] == "S01-1":
                j["verdict"] = "maybe"
            if j["id"] == "S01-4":
                j["features"] = ""
        bad["result"]["judgments"].append(dict(bad["result"]["judgments"][0]))
        findings, summary, stats = wc_check.check_result(case, bad, worksheet=ws)
        codes = codes_of(findings)
        for code in ("REWRITE_PRODUCED", "CASE_ID_MISMATCH", "STATUS_INVALID", "CANDIDATE_UNKNOWN",
                     "CANDIDATE_MISSING", "VERDICT_INVALID", "FIELD_EMPTY", "CANDIDATE_DUPLICATE"):
            self.assertIn(code, codes)
        self.assertGreaterEqual(summary["high"], 8)
        bad2 = copy.deepcopy(res)
        del bad2["status"]
        del bad2["result"]["judgments"][0]["id"]
        codes2 = codes_of(wc_check.check_result(case, bad2, worksheet=ws)[0])
        self.assertIn("OUTER_FIELD_MISSING", codes2)
        self.assertIn("JUDGMENT_ID_MISSING", codes2)

    def test_check_flags_protection_and_scope(self):
        case, ws, res, report = sample_result()
        bad = copy.deepcopy(res)
        for j in bad["result"]["judgments"]:
            if j["id"] == "S01-3":
                j["verdict"] = "应修改"
                j["handling"] = "重写整段后删除该句"
            if j["id"] == "S01-12":
                j["verdict"] = "应修改"
                j["handling"] = "删除该声明"
        findings, summary, stats = wc_check.check_result(case, bad, worksheet=ws)
        codes = codes_of(findings)
        self.assertIn("PROTECTED_REVISE_RISK", codes)
        self.assertIn("HANDLING_REWRITE_RISK", codes)
        self.assertIn("PRESERVE_UNDECLARED", codes)
        self.assertIn("LOCK_VIOLATION", codes)
        sev = {(f["code"], f["severity"]) for f in findings}
        self.assertIn(("PROTECTED_REVISE_RISK", "high"), sev)
        self.assertIn(("LOCK_VIOLATION", "high"), sev)
        small = small_case(edit_scope=[{"start": 1, "end": 2}])
        ws2 = wc_context.build_worksheet(small)
        dec2 = {"case_id": "T01", "status": "成功", "uncertainties": [], "decisions": [
            {"id": "T01-2", "verdict": "应修改", "features": "F3 强调", "context_function": "强调外壳",
             "evidence": "第3段「需要强调的是」为强调标记，必须保留同句「并非最终定论」。",
             "handling": "仅删除强调标记，保留同句否定"}]}
        res2, rep2 = wc_build.build(small, dec2, worksheet=ws2)
        codes3 = codes_of(wc_check.check_result(small, res2, worksheet=ws2)[0])
        self.assertIn("OUT_OF_SCOPE_REVISE", codes3)
        bad3 = copy.deepcopy(res)
        for j in bad3["result"]["judgments"]:
            if j["id"] == "S01-5":
                j["context_function"] = ""
                j["handling"] = "可以考虑"
        codes4 = codes_of(wc_check.check_result(case, bad3, worksheet=ws)[0])
        self.assertIn("KEEP_FUNCTION_EMPTY", codes4)
        self.assertIn("KEEP_HANDLING_UNCLEAR", codes4)

    def test_check_flags_evidence_and_status(self):
        case, ws, res, report = sample_result()
        bad = copy.deepcopy(res)
        for j in bad["result"]["judgments"]:
            if j["id"] == "S01-1":
                j["evidence"] = "第2段「这是完全不存在于稿件中的短语」是拔高措辞。"
            if j["id"] == "S01-2":
                j["evidence"] = "这一句只有说明没有引用原文。"
            if j["id"] == "S01-7":
                j["evidence"] = "第17段「午睡时长与认知功能的关联仍需更多纵向研究检验」可作依据。"
        findings, summary, stats = wc_check.check_result(case, bad, worksheet=ws)
        codes = codes_of(findings)
        self.assertIn("EVIDENCE_NOT_IN_SOURCE", codes)
        self.assertIn("EVIDENCE_NO_QUOTE", codes)
        self.assertIn("EVIDENCE_OUT_OF_CONTEXT", codes)
        bad2 = copy.deepcopy(res)
        bad2["status"] = "成功"
        bad2["result"]["judgments"] = [j for j in bad2["result"]["judgments"] if j["id"] != "S01-8"]
        codes2 = codes_of(wc_check.check_result(case, bad2, worksheet=ws)[0])
        self.assertIn("STATUS_OVERSTATED", codes2)

    def test_cli_build_check_verify_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "case.json").write_text(json.dumps(load_asset("sample_case.json"), ensure_ascii=False), encoding="utf-8")
            (td / "decisions.json").write_text(json.dumps(load_asset("sample_decisions.json"), ensure_ascii=False), encoding="utf-8")
            rc, out, err = run_cli("inspect", td / "case.json")
            self.assertEqual(rc, 0, err)
            self.assertIn("S01", out)
            self.assertIn("candidates: 12", out)
            rc, out, err = run_cli("context", td / "case.json", "--out", td / "ws.json", "--print", "none")
            self.assertEqual(rc, 0, err)
            self.assertTrue((td / "ws.json").is_file())
            out1 = td / "out1"
            rc, out, err = run_cli("build", td / "case.json", "--decisions", td / "decisions.json",
                                   "--worksheet", td / "ws.json", "--out", out1)
            self.assertEqual(rc, 0, err)
            data1 = (out1 / "result.json").read_bytes()
            self.assertFalse(data1.startswith(b"\xef\xbb\xbf"))
            rc, out, err = run_cli("build", td / "case.json", "--decisions", td / "decisions.json",
                                   "--worksheet", td / "ws.json", "--out", td / "out2")
            self.assertEqual(rc, 0, err)
            self.assertEqual((td / "out2" / "result.json").read_bytes(), data1)
            rc, out, err = run_cli("check", td / "case.json", "--result", out1 / "result.json", "--worksheet", td / "ws.json")
            self.assertEqual(rc, 0, out + err)
            self.assertIn("high=0", out)
            rc, out, err = run_cli("verify", td / "case.json", "--decisions", td / "decisions.json",
                                   "--worksheet", td / "ws.json", "--out", out1)
            self.assertEqual(rc, 0, out + err)
            self.assertIn("verify OK", out)
            saved = json.loads(data1.decode("utf-8"))
            saved["result"]["judgments"] = saved["result"]["judgments"][:-1]
            (out1 / "result.json").write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            rc, out, err = run_cli("verify", td / "case.json", "--decisions", td / "decisions.json",
                                   "--worksheet", td / "ws.json", "--out", out1)
            self.assertEqual(rc, 1, out + err)
            rc, out, err = run_cli("check", td / "case.json", "--result", out1 / "result.json", "--worksheet", td / "ws.json")
            self.assertEqual(rc, 1, out + err)

    def test_cli_bad_inputs_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc, out, err = run_cli("inspect", td / "nope.json")
            self.assertEqual(rc, 2)
            self.assertIn("ERROR", err)
            (td / "bad.json").write_text("{not json", encoding="utf-8")
            rc, out, err = run_cli("inspect", td / "bad.json")
            self.assertEqual(rc, 2)
            self.assertIn("JSON", err)
            rc, out, err = run_cli("context", td / "nope.json")
            self.assertEqual(rc, 2)
            (td / "case.json").write_text(json.dumps(load_asset("sample_case.json"), ensure_ascii=False), encoding="utf-8")
            rc, out, err = run_cli("build", td / "case.json", "--decisions", td / "missing_decisions.json", "--out", td / "out")
            self.assertEqual(rc, 2)
            self.assertIn("ERROR", err)

    def test_demo_baselines_and_docx(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            text, doc = wc_demo.run_demo(td, ASSETS)
            acc = {m["method"]: m["correct"] for m in doc["methods"]}
            self.assertEqual(acc, {"all_revise": 4, "all_keep": 8, "paragraph_protect": 10,
                                   "lens": 11, "auto": 12, "decisions": 12})
            wrong = {m["method"]: m["wrong_ids"] for m in doc["methods"]}
            self.assertEqual(wrong["lens"], ["S01-9"])
            self.assertEqual(wrong["paragraph_protect"], ["S01-2", "S01-9"])
            self.assertEqual(wrong["auto"], [])
            self.assertEqual(wrong["decisions"], [])
            self.assertEqual(doc["check_summary"]["high"], 0)
            self.assertEqual(doc["check_summary"]["total"], 0)
            self.assertIn("不代表官方评分", doc["note"])
            self.assertTrue(doc["result_status"].startswith("成功"))
            rt = doc["docx_roundtrip"]
            self.assertEqual((rt["quotes_matched"], rt["quotes_total"]), (12, 12))
            self.assertEqual((rt["docx_only_located"], rt["docx_only_total"]), (12, 12))
            self.assertEqual((rt["docx_only_lens_agree"], rt["docx_only_total"]), (12, 12))
            self.assertEqual(rt["highlights_built"], 12)
            for name in ("worksheet.json", "auto_decisions.json", "result.json", "checks.json",
                         "evaluation.json", "demo_digest.txt", "build_report.json"):
                self.assertTrue((td / name).is_file(), name)
            self.assertIn("all_revise", text)
            self.assertIn("decisions", text)


class TestAutoEngine(unittest.TestCase):
    def test_auto_matches_gold_all_cases(self):
        expected = {"S01": (12, 4), "S02": (12, 4), "S03": (12, 5), "S04": (14, 6)}
        for cid, cf, lf in CASES:
            case, labels, ws, auto, res, report = case_auto(cf, lf)
            total, revise = expected[cid]
            self.assertEqual(auto["engine"], "wc_auto/1")
            self.assertEqual(auto["status"], "成功")
            self.assertEqual(auto["uncertainties"], [])
            ds = auto["decisions"]
            self.assertEqual([d["id"] for d in ds], [c["id"] for c in ws["candidates"]])
            self.assertEqual(len(ds), total)
            for d in ds:
                self.assertEqual(d["verdict"], labels[d["id"]]["verdict"], d["id"])
                self.assertIn(d["verdict"], ("应修改", "应保留"))
                self.assertIn(d["certainty"], ("高", "中", "低"))
                for key in ("features", "context_function", "evidence", "handling", "rule"):
                    self.assertTrue(d[key].strip(), (d["id"], key))
                self.assertIn("「", d["evidence"])
                self.assertIn("」", d["evidence"])
            verdicts = [d["verdict"] for d in ds]
            self.assertEqual(verdicts.count("应修改"), revise)
            self.assertEqual(verdicts.count("应保留"), total - revise)
            fsum = wc_check.check_result(case, res, worksheet=ws, base_dir=ASSETS)[1]
            self.assertEqual(fsum["high"], 0)
            self.assertEqual(fsum["total"], 0)
            self.assertEqual(report["contract_found"], bool(case.get("output_contract")))
            self.assertTrue(res["status"].startswith("成功"))
            self.assertEqual(res["uncertainties"], [])
            ws2 = wc_context.build_worksheet(case, base_dir=ASSETS)
            self.assertEqual(wc_auto.auto_decisions(ws2), auto)

    def test_auto_rule_ids_on_traps(self):
        tail = ["future_research_agenda", "packaging_form", "practice_prescription_overreach", "scope_locked"]
        rules = {
            "S01": ["degree_inflation", "packaging_outside_protected"] + ["protected_overlap"] * 6 + tail,
            "S02": ["degree_inflation", "packaging_outside_protected"] + ["protected_overlap"] * 2
                   + ["enumeration_in_methods"] + ["protected_overlap"] * 3 + tail,
            "S03": ["packaging_outside_protected"] + ["protected_overlap"] * 4
                   + ["packaging_outside_protected", "decorative_enumeration", "protected_overlap"] + tail,
            "S04": ["packaging_outside_protected", "protected_overlap", "degree_inflation",
                    "decorative_enumeration"] + ["protected_overlap"] * 5
                   + ["future_research_agenda", "packaging_form", "practice_prescription_overreach",
                      "packaging_form", "scope_locked"],
        }
        for cid, cf, lf in CASES:
            auto = case_auto(cf, lf)[3]
            self.assertEqual([d["rule"] for d in auto["decisions"]], rules[cid], cid)

    def test_contract_variants_and_default_outer(self):
        expected = {"S01": (True, 12), "S02": (True, 12), "S03": (False, 12), "S04": (True, 14)}
        for cid, cf, lf in CASES:
            case, labels, ws, auto, res, report = case_auto(cf, lf)
            found, total = expected[cid]
            self.assertEqual(sorted(res.keys()),
                             ["case_id", "evidence", "result", "status", "uncertainties"])
            self.assertEqual(sorted(res["result"].keys()), ["judgments", "summary"])
            self.assertEqual(len(res["result"]["judgments"]), total)
            self.assertEqual(len(res["evidence"]), total)
            self.assertEqual(report["contract_found"], found, cid)
            s = res["result"]["summary"]
            self.assertEqual(s["total"], total)
            self.assertEqual(s["revise"], sum(1 for k in labels if labels[k]["verdict"] == "应修改"))
            self.assertEqual(s["missing"], 0)

    def test_merge_override(self):
        case, labels, ws, auto, _, _ = case_auto("sample_case.json", "sample_labels.json")
        ov = {"case_id": "S01", "decisions": [
            {"id": "S01-9", "verdict": "应修改", "features": "人工覆盖：包装",
             "context_function": "人工覆盖测试语境功能", "evidence": "第16段第1句「未来研究」：人工覆盖测试依据",
             "handling": "仅清理包装，保留原文事实。", "certainty": "中"},
            {"id": "S01-99", "verdict": "应修改", "features": "清单外", "context_function": "清单外",
             "evidence": "无", "handling": "仅清理。", "certainty": "低"}]}
        merged = wc_auto.merge_decisions(auto, ov)
        self.assertEqual(merged["engine"], "wc_auto/1+override")
        self.assertEqual(len(merged["decisions"]), 13)
        by_id = {d["id"]: d for d in merged["decisions"]}
        self.assertEqual(by_id["S01-9"]["rule"], "manual_override")
        self.assertEqual(by_id["S01-9"]["verdict"], "应修改")
        self.assertEqual(by_id["S01-99"]["rule"], "manual_extra")
        res, rep = wc_build.build(case, merged, worksheet=ws, base_dir=ASSETS)
        self.assertEqual(rep["unknown_ids"], ["S01-99"])
        self.assertEqual(len(res["result"]["judgments"]), 12)
        verdicts = {j["id"]: j["verdict"] for j in res["result"]["judgments"]}
        self.assertEqual(verdicts["S01-9"], "应修改")
        self.assertTrue(res["status"].startswith("部分完成"))
        self.assertTrue(any("S01-99" in u for u in res["uncertainties"]))


class TestDemoMetrics(unittest.TestCase):
    def test_demo_multi_case_aggregate_and_highlight_only(self):
        with tempfile.TemporaryDirectory() as td:
            text, doc = wc_demo.run_demo(Path(td), ASSETS)
        self.assertEqual(doc["note"], "自造样例，不代表官方评分")
        self.assertEqual(doc["labels_total"], 12)
        self.assertEqual([(c["case_id"], c["total"], c["gold_revise"], c["auto_review_flags"])
                          for c in doc["cases"]],
                         [("S01", 12, 4, 0), ("S02", 12, 4, 0), ("S03", 12, 5, 0), ("S04", 14, 6, 0)])
        agg = doc["aggregate"]
        auto = agg["auto"]
        self.assertEqual((auto["correct"], auto["total"]), (50, 50))
        self.assertEqual((auto["precision"], auto["recall"], auto["f1"]), (1.0, 1.0, 1.0))
        self.assertEqual((auto["protected_total"], auto["protected_false_revise"]), (26, 0))
        self.assertEqual(auto["wrong_ids"], [])
        ar = agg["all_revise"]
        self.assertEqual((ar["correct"], ar["total"]), (19, 50))
        self.assertEqual((ar["precision"], ar["recall"], ar["f1"]), (0.38, 1.0, 0.5507))
        self.assertEqual(ar["protected_false_revise"], 26)
        ak = agg["all_keep"]
        self.assertEqual((ak["correct"], ak["total"], ak["f1"]), (31, 50, 0.0))
        pp = agg["paragraph_protect"]
        self.assertEqual((pp["correct"], pp["total"]), (40, 50))
        self.assertEqual((pp["precision"], pp["recall"], pp["f1"]), (0.7368, 0.7368, 0.7368))
        self.assertEqual(pp["protected_false_revise"], 0)
        ln = agg["lens"]
        self.assertEqual((ln["correct"], ln["total"]), (45, 50))
        self.assertEqual((ln["precision"], ln["recall"], ln["f1"]), (0.7917, 1.0, 0.8837))
        self.assertEqual(ln["wrong_ids"], ["S01-9", "S02-5", "S02-9", "S03-9", "S04-10"])
        rt = doc["docx_roundtrip"]
        self.assertEqual((rt["docx_bytes"], rt["paragraphs"], rt["highlights_built"]), (2198, 18, 12))
        self.assertEqual((rt["quotes_matched"], rt["quotes_total"]), (12, 12))
        self.assertEqual((rt["docx_only_located"], rt["docx_only_total"]), (12, 12))
        self.assertEqual((rt["docx_only_lens_agree"], rt["docx_only_total"]), (12, 12))
        hl = doc["highlight_only"]
        self.assertEqual(hl["candidate_source"], "highlights")
        self.assertEqual((hl["candidates_from_highlights"], hl["located"]), (12, 12))
        self.assertEqual((hl["auto_correct"], hl["total"]), (12, 12))
        self.assertEqual(hl["check_high"], 0)
        self.assertEqual(hl["first_ids"], ["S01-hl-1", "S01-hl-2", "S01-hl-3"])
        self.assertEqual(doc["check_summary"], {"high": 0, "medium": 0, "low": 0, "total": 0})
        self.assertIn("multi-case aggregate (synthetic)", text)
        self.assertIn("highlight-only docx (no candidate list)", text)


class TestCliAutoSolve(unittest.TestCase):
    def test_solve_end_to_end_and_determinism(self):
        case_file = ASSETS / "sample_ecology_case.json"
        labels = load_asset("sample_ecology_labels.json")["labels"]
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc, out, err = run_cli("solve", case_file, "--out", td / "out1", "--work", td / "w1")
            self.assertEqual(rc, 0, err)
            self.assertIn("findings: high=0", out)
            for name in ("result.json", "build_report.json", "checks.json"):
                self.assertTrue((td / "out1" / name).is_file(), name)
            for name in ("worksheet.json", "auto_decisions.json"):
                self.assertTrue((td / "w1" / name).is_file(), name)
            res = json.loads((td / "out1" / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["status"].startswith("成功"))
            verdicts = {j["id"]: j["verdict"] for j in res["result"]["judgments"]}
            self.assertEqual(verdicts, {k: labels[k]["verdict"] for k in labels})
            chk = json.loads((td / "out1" / "checks.json").read_text(encoding="utf-8"))
            self.assertEqual(chk["summary"]["high"], 0)
            rc, out, err = run_cli("solve", case_file, "--out", td / "out2", "--work", td / "w2")
            self.assertEqual(rc, 0, err)
            self.assertEqual((td / "out1" / "result.json").read_bytes(),
                             (td / "out2" / "result.json").read_bytes())
            rc, out, err = run_cli("auto", case_file, "--out", td / "auto.json")
            self.assertEqual(rc, 0, err)
            self.assertIn("auto decisions: 12", out)
            rc, out, err = run_cli("build", case_file, "--decisions", td / "auto.json",
                                   "--worksheet", td / "w1" / "worksheet.json", "--out", td / "out3")
            self.assertEqual(rc, 0, err)
            self.assertEqual((td / "out3" / "result.json").read_bytes(),
                             (td / "out1" / "result.json").read_bytes())
            rc, out, err = run_cli("check", case_file, "--result", td / "out1" / "result.json",
                                   "--worksheet", td / "w1" / "worksheet.json")
            self.assertEqual(rc, 0, err)
            self.assertIn("high=0", out)
            rc, out, err = run_cli("verify", case_file, "--decisions", td / "w1" / "auto_decisions.json",
                                   "--worksheet", td / "w1" / "worksheet.json", "--out", td / "out1")
            self.assertEqual(rc, 0, err)
            self.assertIn("verify OK", out)

    def test_solve_with_override(self):
        case_file = ASSETS / "sample_ecology_case.json"
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            ov = {"case_id": "S02", "decisions": [
                {"id": "S02-10", "verdict": "应保留", "features": "人工覆盖：保留原句包装",
                 "context_function": "人工覆盖测试为保留",
                 "evidence": "第16段第1句「未来研究」：人工覆盖测试依据，保留原句。",
                 "handling": "保留原样，不作修改。", "certainty": "中"}]}
            ovp = td / "override.json"
            ovp.write_text(json.dumps(ov, ensure_ascii=False), encoding="utf-8")
            rc, out, err = run_cli("solve", case_file, "--out", td / "out", "--work", td / "w",
                                   "--decisions", ovp)
            self.assertEqual(rc, 0, err)
            res = json.loads((td / "out" / "result.json").read_text(encoding="utf-8"))
            verdicts = {j["id"]: j["verdict"] for j in res["result"]["judgments"]}
            self.assertEqual(verdicts["S02-10"], "应保留")
            self.assertIn("应修改 3，应保留 9", res["status"])
            chk = json.loads((td / "out" / "checks.json").read_text(encoding="utf-8"))
            self.assertEqual(chk["summary"]["high"], 0)

    def test_directory_highlight_only_and_requirements_doc(self):
        case = load_asset("sample_case.json")
        ws = wc_context.build_worksheet(case, base_dir=ASSETS)
        docx_bytes = wc_demo._docx_with_highlights(case, ws)
        hl_case = {"case_id": "S01-hl", "docx_base64": base64.b64encode(docx_bytes).decode("ascii"),
                   "notes": case.get("notes"), "edit_scope": case.get("edit_scope"),
                   "locked": case.get("locked"), "output_contract": case.get("output_contract")}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            hl_dir = td / "hl"
            hl_dir.mkdir()
            (hl_dir / "case.json").write_text(json.dumps(hl_case, ensure_ascii=False),
                                              encoding="utf-8")
            rc, out, err = run_cli("inspect", hl_dir)
            self.assertEqual(rc, 0, err)
            self.assertIn("case_id: S01-hl", out)
            self.assertIn("candidates fallback: 12 Word highlights", out)
            rc, out, err = run_cli("solve", hl_dir, "--out", td / "out", "--work", td / "w")
            self.assertEqual(rc, 0, err)
            ws2 = json.loads((td / "w" / "worksheet.json").read_text(encoding="utf-8"))
            self.assertEqual(ws2["candidate_source"], "highlights")
            self.assertEqual([c["id"] for c in ws2["candidates"]][:3],
                             ["S01-hl-1", "S01-hl-2", "S01-hl-3"])
            res = json.loads((td / "out" / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(len(res["result"]["judgments"]), 12)
            self.assertTrue(res["status"].startswith("成功"))
            chk = json.loads((td / "out" / "checks.json").read_text(encoding="utf-8"))
            self.assertEqual(chk["summary"]["high"], 0)
            req_dir = td / "req"
            (req_dir / "common").mkdir(parents=True)
            small = small_case()
            small.pop("output_contract")
            (req_dir / "case.json").write_text(json.dumps(small, ensure_ascii=False),
                                               encoding="utf-8")
            (req_dir / "common" / "output-requirements.md").write_text(
                "输出字段：case_id、result、evidence、status、uncertainties。每条 judgment 含 id、features、"
                "verdict、context_function、evidence、handling；summary 说明计数。只判断，不要改写稿。",
                encoding="utf-8")
            rc, out, err = run_cli("inspect", req_dir)
            self.assertEqual(rc, 0, err)
            self.assertIn("requirements_doc: output-requirements.md", out)
            self.assertIn("contract: found=True", out)
            rc, out, err = run_cli("solve", req_dir, "--out", td / "out4", "--work", td / "w4")
            self.assertEqual(rc, 0, err)
            res4 = json.loads((td / "out4" / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(res4.keys()),
                             ["case_id", "evidence", "result", "status", "uncertainties"])
            self.assertTrue(res4["status"].startswith("成功"))

    def test_bad_inputs_exit_two(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            empty = td / "empty"
            empty.mkdir()
            rc, out, err = run_cli("inspect", empty)
            self.assertEqual(rc, 2)
            self.assertIn("ERROR", err)
            rc, out, err = run_cli("solve", td / "nope.json", "--out", td / "o")
            self.assertEqual(rc, 2)
            self.assertIn("ERROR", err)


import wc_review


class TestReviewAndRobustnessA(unittest.TestCase):
    def test_nested_chinese_input_and_scope_text(self):
        nested = {
            "meta": {"case_id": "C77"},
            "case_input": {
                "正文段落": SMALL_PARAS,
                "候选列表": {"A1": "需要强调的是", "A2": "无需伦理审查"},
                "编辑范围": "第1段至第3段",
                "锁定范围": "仅锁定第4段，逐字保留",
                "说明": "逐案说明：只判断是否修改，不改写原稿。",
                "输出字段": {"case_id": "str", "result": "obj", "evidence": "list",
                              "status": "str", "uncertainties": "list"},
            },
        }
        ws = wc_context.build_worksheet(nested)
        self.assertEqual(ws["case_id"], "C77")
        self.assertEqual([c["id"] for c in ws["candidates"]], ["A1", "A2"])
        self.assertEqual([c["quote"] for c in ws["candidates"]], ["需要强调的是", "无需伦理审查"])
        self.assertEqual(ws["scope"]["edit_scope"], [{"start": 1, "end": 3}])
        self.assertEqual(ws["scope"]["locked"], [{"paragraphs": [4]}])
        self.assertTrue(any("只判断是否修改" in n["text"] for n in ws["notes"]))
        self.assertTrue(ws["contract"]["found"])
        self.assertIn("result", ws["contract"]["top_fields"])
        by_id = {c["id"]: c for c in ws["candidates"]}
        self.assertEqual(by_id["A1"]["scope"]["status"], "in_scope")
        self.assertEqual(by_id["A2"]["scope"]["status"], "locked")
        self.assertEqual(by_id["A1"]["locator"]["paragraph"], 3)
        auto = wc_auto.auto_decisions(ws)
        verdicts = {d["id"]: d["verdict"] for d in auto["decisions"]}
        self.assertEqual(verdicts["A2"], "应保留")

    def test_candidate_file_mapping(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "cands.json").write_text(json.dumps({"A1": "值得注意", "A2": "综上所述"}, ensure_ascii=False),
                                           encoding="utf-8")
            case = {"case_id": "T09", "manuscript_text": "值得注意，综上所述，结果一致。",
                    "candidates_path": "cands.json"}
            ws = wc_context.build_worksheet(case, base_dir=td)
            self.assertEqual([c["id"] for c in ws["candidates"]], ["A1", "A2"])
            self.assertEqual([c["quote"] for c in ws["candidates"]], ["值得注意", "综上所述"])

    def test_scope_string_and_alias_parsing(self):
        f = wc_io_candidates._scope_entries
        self.assertEqual(f("第2段至第5段"), [{"start": 2, "end": 5}])
        self.assertEqual(f("可修改 3-6 段"), [{"start": 3, "end": 6}])
        self.assertEqual(f("仅锁定第4段，逐字保留"), [{"paragraphs": [4]}])
        self.assertEqual(f("锁定第2段与第7段，不得修改"), [{"paragraphs": [2, 7]}])
        self.assertEqual(f([1, 3]), [{"paragraphs": [1, 3]}])
        self.assertEqual(f([{"start_paragraph": 4, "end_paragraph": 6}]), [{"start": 4, "end": 6}])
        self.assertEqual(f([{"begin": 2, "to": 3}]), [{"start": 2, "end": 3}])

    def test_review_packet_and_template_deterministic(self):
        case, labels, ws, auto, res, report = case_auto("sample_case.json", "sample_labels.json")
        p1, t1 = wc_review.build_review_packet(ws, auto)
        p2, t2 = wc_review.build_review_packet(ws, auto)
        self.assertEqual(p1, p2)
        self.assertEqual(t1, t2)
        self.assertIn("case_id: S01", p1)
        self.assertIn("五个复核问题", p1)
        self.assertIn("review_template.json", p1)
        ids = [c["id"] for c in ws["candidates"]]
        self.assertEqual([d["id"] for d in t1["decisions"]], ids)
        for d in t1["decisions"]:
            for key in ("verdict", "features", "context_function", "evidence", "handling", "certainty", "auto_rule"):
                self.assertIn(key, d)
            self.assertIn("### [%s]" % d["id"], p1)
            entry = next(c for c in ws["candidates"] if c["id"] == d["id"])
            self.assertEqual(d["paragraph"], entry["locator"]["paragraph"])
        rebuilt, rep = wc_build.build(case, t1, worksheet=ws, base_dir=ASSETS)
        self.assertEqual(rep["missing_ids"], [])
        self.assertEqual([j["id"] for j in rebuilt["result"]["judgments"]], ids)
        merged = wc_auto.merge_decisions(auto, t1)
        self.assertEqual([d["verdict"] for d in merged["decisions"]],
                         [d["verdict"] for d in auto["decisions"]])
        self.assertFalse(any("人工覆盖" in u for u in merged["uncertainties"]))

    def test_review_cli_and_solve_workdir_packet(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            case_path = ASSETS / "sample_case.json"
            rc, out, err = run_cli("review", case_path, "--out", td / "p.md", "--template", td / "t.json")
            self.assertEqual(rc, 0, err)
            self.assertIn("review packet: p.md", out)
            self.assertTrue((td / "p.md").is_file())
            tpl = json.loads((td / "t.json").read_text(encoding="utf-8"))
            self.assertEqual(tpl["case_id"], "S01")
            self.assertEqual(len(tpl["decisions"]), 12)
            rc2, out2, err2 = run_cli("review", case_path, "--out", td / "p2.md")
            self.assertEqual(rc2, 0, err2)
            self.assertTrue((td / "review_template.json").is_file())
            self.assertEqual((td / "p.md").read_bytes(), (td / "p2.md").read_bytes())
            rc3, out3, err3 = run_cli("review", case_path)
            self.assertEqual(rc3, 0, err3)
            self.assertIn("# Writing-Context 语境复核工作单", out3)
            rc4, out4, err4 = run_cli("solve", case_path, "--out", td / "out", "--work", td / "w")
            self.assertEqual(rc4, 0, err4)
            self.assertTrue((td / "w" / "review_packet.md").is_file())
            self.assertTrue((td / "w" / "review_template.json").is_file())
            self.assertIn("review packet: review_packet.md", out4)


class TestReviewAndRobustnessB(unittest.TestCase):
    def test_solve_bad_override_falls_back(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = td / "override_bad.json"
            bad.write_text("{not json", encoding="utf-8")
            rc, out, err = run_cli("solve", ASSETS / "sample_case.json", "--out", td / "out", "--decisions", bad)
            self.assertEqual(rc, 0, err)
            self.assertIn("warning: override 文件 override_bad.json 无法读取", out)
            res = json.loads((td / "out" / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["status"].startswith("成功"))
            self.assertTrue(any("override_bad.json" in u and "自动基线" in u for u in res["uncertainties"]))
            self.assertNotIn(str(td), " ".join(res["uncertainties"]))

    def test_partial_override_adds_uncertainty(self):
        case, labels, ws, auto, res, report = case_auto("sample_case.json", "sample_labels.json")
        first = auto["decisions"][0]
        second = auto["decisions"][1]
        other = "应修改" if first["verdict"] == "应保留" else "应保留"
        merged = wc_auto.merge_decisions(auto, {"case_id": "S01", "decisions": [
            {"id": first["id"], "verdict": other},
            {"id": second["id"], "verdict": second["verdict"], "features": "f",
             "context_function": "c", "evidence": "e", "handling": "h", "certainty": "中"},
        ]})
        by_id = {d["id"]: d for d in merged["decisions"]}
        self.assertEqual(by_id[first["id"]]["verdict"], other)
        self.assertEqual(by_id[first["id"]]["rule"], "manual_override")
        self.assertTrue(any(first["id"] in u and "人工覆盖了判定但未提供" in u
                            for u in merged["uncertainties"]))
        self.assertFalse(any(second["id"] in u and "人工覆盖" in u for u in merged["uncertainties"]))

    def test_protected_overlap_wording_is_contextual(self):
        case, labels, ws, auto, res, report = case_auto("sample_case.json", "sample_labels.json")
        po = [d for d in auto["decisions"] if d["rule"] == "protected_overlap"]
        self.assertTrue(po)
        for d in po:
            self.assertIn("在本句中", d["context_function"])
            self.assertIn("删改会", d["context_function"])

    def test_recursive_dir_resolution_skips_common(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            common = td / "environment" / "common"
            common.mkdir(parents=True)
            (common / "input.json").write_text(json.dumps({"case_id": "COMMON"}), encoding="utf-8")
            nest = td / "environment" / "cases" / "C07"
            nest.mkdir(parents=True)
            payload = small_case()
            payload["case_id"] = "C07"
            payload.pop("output_contract")
            (nest / "input.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            rc, out, err = run_cli("inspect", td / "environment")
            self.assertEqual(rc, 0, err)
            self.assertIn("case_id: C07", out)
            self.assertNotIn("COMMON", out)
            rc2, out2, err2 = run_cli("solve", nest, "--out", td / "out", "--work", td / "w")
            self.assertEqual(rc2, 0, err2)
            res = json.loads((td / "out" / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["status"].startswith("成功"))
            self.assertTrue((td / "w" / "review_packet.md").is_file())
            self.assertTrue((td / "w" / "review_template.json").is_file())


class TestRound4Improvements(unittest.TestCase):
    def test_paragraph_hint_disambiguates_repeated_quote(self):
        case = {"case_id": "H01",
                "manuscript_paragraphs": [
                    {"text": "一、引言", "style": "Heading1"},
                    {"text": "该结论值得注意。"},
                    {"text": "该结论值得注意，但其适用范围有限。"}],
                "candidates": [
                    {"id": "H01-1", "quote": "值得注意", "trigger": "强调提示语"},
                    {"id": "H01-2", "quote": "值得注意", "trigger": "强调提示语", "paragraph": 3},
                    {"id": "H01-3", "quote": "值得注意", "trigger": "强调提示语", "段落": "第2段"}]}
        ws = wc_context.build_worksheet(case)
        by_id = {c["id"]: c for c in ws["candidates"]}
        self.assertEqual(by_id["H01-1"]["locator"]["paragraph"], 2)
        self.assertEqual(by_id["H01-2"]["locator"]["paragraph"], 3)
        self.assertEqual(by_id["H01-3"]["locator"]["paragraph"], 2)
        self.assertEqual(by_id["H01-1"]["locator"]["occurrences"], 2)

    def test_highlight_hint_prefers_same_paragraph(self):
        paras = [
            {"text": "一、引言", "style": "Heading1"},
            {"text": "该结论值得注意。", "highlights": [[3, 7]]},
            {"text": "该结论值得注意，但有限。", "highlights": [[3, 7]]},
        ]
        data = wc_docx.build_docx_bytes(paras)
        case = {"case_id": "HL01", "docx_base64": base64.b64encode(data).decode("ascii"),
                "candidates": [
                    {"id": "HL01-1", "quote": "", "trigger": "强调", "paragraph": 3},
                    {"id": "HL01-2", "quote": "", "trigger": "强调"}]}
        ws = wc_context.build_worksheet(case)
        by_id = {c["id"]: c for c in ws["candidates"]}
        self.assertEqual(by_id["HL01-1"]["locator"]["paragraph"], 3)
        self.assertEqual(by_id["HL01-2"]["locator"]["paragraph"], 2)

    def test_config_genre_and_observational_flip_rule(self):
        case = load_asset("sample_case.json")
        ws = wc_context.build_worksheet(case, base_dir=ASSETS)
        base = {d["id"]: d for d in wc_auto.auto_decisions(ws)["decisions"]}
        self.assertEqual(base["S01-11"]["rule"], "practice_prescription_overreach")
        for cfg in ({"genre": "随机对照试验（干预研究）"}, {"observational": False}):
            dec = {d["id"]: d for d in wc_auto.auto_decisions(ws, cfg)["decisions"]}
            self.assertEqual(dec["S01-11"]["rule"], "claim_without_protection")
        dec2 = {d["id"]: d for d in wc_auto.auto_decisions(ws, {"genre": "定性访谈研究"})["decisions"]}
        self.assertEqual(dec2["S01-11"]["rule"], "practice_prescription_overreach")

    def test_config_embedded_scope_author_notes(self):
        payload = small_case()
        payload.pop("edit_scope")
        payload["config"] = {"author_scope": "第1段至第2段", "locked": "仅锁定第4段，逐字保留",
                             "focus_notes": "校内审稿：优先核对方法部分", "terminology": {"RCT": "随机对照试验"}}
        ws = wc_context.build_worksheet(payload)
        self.assertEqual(ws["scope"]["edit_scope"], [{"start": 1, "end": 2}])
        self.assertEqual(ws["scope"]["locked"], [{"paragraphs": [4]}])
        keys = [n["key"] for n in ws["notes"]]
        self.assertIn("config:focus_notes", keys)
        self.assertIn("config:terminology.RCT", keys)
        auto = {d["id"]: d for d in wc_auto.auto_decisions(ws)["decisions"]}
        self.assertEqual(auto["T01-2"]["rule"], "scope_out_of_scope")
        self.assertEqual(auto["T01-2"]["verdict"], "应保留")
        embedded = {"case_id": "K01", "config": {"edit_scope": [1, 2]},
                    "manuscript_paragraphs": [{"text": "一、引言", "style": "Heading1"},
                                              {"text": "第一段正文。"},
                                              {"text": "第三段值得注意。"}],
                    "candidates": [{"id": "K01-1", "quote": "值得注意", "trigger": "强调"}]}
        ws2 = wc_context.build_worksheet(embedded)
        self.assertEqual(wc_auto.auto_decisions(ws2)["decisions"][0]["rule"], "scope_out_of_scope")

    def test_apply_config_scope_and_notes(self):
        out, notes = wc_context.apply_config({"edit_scope": [], "locked": []},
                                             {"author_scope": "第2段至第3段", "genre": "随机对照试验",
                                              "context_notes": "只清理空泛包装", "terminology": {"PAL": "光周期"}})
        self.assertEqual(out["edit_scope"], [{"start": 2, "end": 3}])
        keys = [n["key"] for n in notes]
        for k in ("config:genre", "config:author_scope", "config:context_notes", "config:terminology.PAL"):
            self.assertIn(k, keys)
        out2, _ = wc_context.apply_config({"edit_scope": [], "locked": []},
                                          {"locked": "仅锁定第4段，逐字保留", "edit_scope": [1, 2]})
        self.assertEqual(out2["edit_scope"], [{"paragraphs": [1, 2]}])
        self.assertEqual(out2["locked"], [{"paragraphs": [4]}])
        cfg = load_asset("config_template.json")
        self.assertIn("observational", cfg)
        self.assertIn("author_scope", cfg)
        self.assertIn("context_notes", cfg)
        self.assertIsInstance(cfg["terminology"], dict)

    def test_broadened_protected_patterns_keep(self):
        case = {"case_id": "P01",
                "manuscript_paragraphs": [
                    {"text": "一、讨论", "style": "Heading1"},
                    {"text": "相关性不等于因果，因此不得将关联直接解读为干预效果。"},
                    {"text": "研究者的价值判断应保持透明，理论视角的选择需在方法部分说明。"}],
                "edit_scope": [{"start": 2, "end": 3}],
                "candidates": [
                    {"id": "P01-1", "quote": "相关性不等于因果", "trigger": "绝对化"},
                    {"id": "P01-2", "quote": "不得将关联直接解读", "trigger": "否定"},
                    {"id": "P01-3", "quote": "价值判断", "trigger": "价值词"},
                    {"id": "P01-4", "quote": "理论视角", "trigger": "理论词"}]}
        ws = wc_context.build_worksheet(case)
        auto = wc_auto.auto_decisions(ws)
        for d, lab in zip(auto["decisions"], ("证据/外推边界", "否定/对照范围",
                                              "伦理/价值边界", "理论/概念框架")):
            self.assertEqual(d["verdict"], "应保留")
            self.assertEqual(d["rule"], "protected_overlap")
            self.assertIn(lab, d["features"])

    def test_preserve_clause_on_revise_with_same_sentence_protection(self):
        case = {"case_id": "D01",
                "manuscript_paragraphs": [{"text": "一、讨论", "style": "Heading1"},
                                          {"text": "该领域日益受到关注，但现有证据尚不能证明其因果关系。"}],
                "edit_scope": [{"start": 2, "end": 2}],
                "candidates": [{"id": "D01-1", "quote": "日益受到关注", "trigger": "程度拔高"}]}
        d = wc_auto.auto_decisions(wc_context.build_worksheet(case))["decisions"][0]
        self.assertEqual(d["rule"], "degree_inflation")
        self.assertEqual(d["verdict"], "应修改")
        self.assertIn("必须原样保留同句的", d["handling"])
        case2 = {"case_id": "C01",
                 "manuscript_paragraphs": [{"text": "一、讨论", "style": "Heading1"},
                                           {"text": "应当重视该问题，但本研究仅提示相关性。"}],
                 "edit_scope": [{"start": 2, "end": 2}],
                 "candidates": [{"id": "C01-1", "quote": "应当重视", "trigger": "规范断言"}]}
        d2 = wc_auto.auto_decisions(wc_context.build_worksheet(case2))["decisions"][0]
        self.assertEqual(d2["rule"], "claim_without_protection")
        self.assertIn("必须原样保留同句的", d2["handling"])
        self.assertIn("「仅提示」", d2["handling"])
        helper = wc_auto._preserve_clause([{"key": "P5_evidence_limit", "label": "证据/外推边界",
                                            "match": "仅提示", "strength": "strong"}], [])
        self.assertEqual(helper, "必须原样保留同句的证据强度/外推边界（如「仅提示」）")

    def test_keep_rules_mention_same_sentence_protection(self):
        case = {"case_id": "F01",
                "manuscript_paragraphs": [{"text": "一、讨论", "style": "Heading1"},
                                          {"text": "风险因素包括年龄与遗传，且这些因素并非独立作用。"}],
                "edit_scope": [{"start": 2, "end": 2}],
                "candidates": [{"id": "F01-1", "quote": "风险因素", "trigger": "模板词"}]}
        d = wc_auto.auto_decisions(wc_context.build_worksheet(case))["decisions"][0]
        self.assertEqual(d["rule"], "no_ai_form")
        self.assertEqual(d["verdict"], "应保留")
        self.assertIn("候选所在的句子承担", d["context_function"])
        self.assertIn("并保护同句的", d["handling"])
        self.assertFalse(d["review"])

    def test_run_record_asset_matches_fresh_solve(self):
        import hashlib
        rec = load_asset("run_record.json")
        self.assertEqual(rec["schema"], "writing-context-run-record/1")
        self.assertIn("不代表官方评分", rec["note"])
        self.assertFalse(rec["p01_public_dev_case"]["available"])
        self.assertEqual([r["case_id"] for r in rec["runs"]], ["S01", "S02", "S03", "S04"])
        for r in rec["runs"]:
            for inp in r["inputs"]:
                blob = (SKILL / inp["file"]).read_bytes()
                self.assertEqual(len(blob), inp["bytes"])
                self.assertEqual(hashlib.sha256(blob).hexdigest(), inp["sha256"])
            self.assertEqual(r["exit_code"], 0)
            self.assertEqual(r["checks"]["total"], 0)
            self.assertEqual(r["evaluation_vs_synthetic_labels"]["wrong_ids"], [])
            self.assertEqual(len(r["outputs"]["result_sha256"]), 64)
            self.assertEqual(r["exceptions"], [])
        s01 = rec["runs"][0]
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc, out, err = run_cli("solve", ASSETS / "sample_case.json", "--out", td / "out", "--work", td / "w")
            self.assertEqual(rc, 0, err)
            fresh = hashlib.sha256((td / "out" / "result.json").read_bytes()).hexdigest()
            self.assertEqual(fresh, s01["outputs"]["result_sha256"])

    def test_docs_synced_for_round4_features(self):
        sub = (SKILL / "SUBMISSION.md").read_text(encoding="utf-8")
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        rules = (SKILL / "references" / "rules.md").read_text(encoding="utf-8")
        contract = (SKILL / "references" / "contract.md").read_text(encoding="utf-8")
        for token in ("运行记录（M02）", "assets/run_record.json", "available: false"):
            self.assertIn(token, sub)
        self.assertIn("run_record.json", skill)
        self.assertIn("run_record.json", sub)
        self.assertIn("config_template.json", skill)
        self.assertIn("observational", rules)
        self.assertIn("必须原样保留同句的", rules)
        self.assertIn("段落提示", contract)
        self.assertIn("observational", contract)


class TestRound5PatternRefinements(unittest.TestCase):
    def test_prescription_target_not_overprotected(self):
        case = {"case_id": "P02",
                "manuscript_paragraphs": [
                    {"text": "一、讨论", "style": "Heading1"},
                    {"text": "因此，必须针对老年人群加强筛查，以降低发病率。"},
                    {"text": "该结论仅针对老年人群且样本有限。"}],
                "edit_scope": [{"start": 2, "end": 3}],
                "candidates": [
                    {"id": "P02-1", "quote": "必须针对老年人群加强筛查", "trigger": "规范断言"},
                    {"id": "P02-2", "quote": "仅针对老年人群", "trigger": "范围词"}]}
        auto = wc_auto.auto_decisions(wc_context.build_worksheet(case))["decisions"]
        self.assertEqual(auto[0]["verdict"], "应修改")
        self.assertEqual(auto[0]["rule"], "claim_without_protection")
        self.assertEqual(auto[1]["verdict"], "应保留")
        self.assertEqual(auto[1]["rule"], "protected_overlap")
        self.assertIn("条件/适用边界", auto[1]["features"])
        hits = wc_features.detect("因此，必须针对老年人群加强筛查。")
        self.assertFalse([h for h in hits if h["key"] == "P3_condition_scope"])

    def test_bare_buying_not_protected_and_qualitative_notes(self):
        self.assertFalse([h for h in wc_features.detect("不应忽视小作坊问题")
                          if h["key"] == "P4_negation_contrast"])
        self.assertTrue([h for h in wc_features.detect("不应将关联视为因果")
                         if h["key"] == "P4_negation_contrast"])
        case = {"case_id": "P03",
                "manuscript_paragraphs": [
                    {"text": "一、讨论", "style": "Heading1"},
                    {"text": "应当重视食品安全，不应忽视小作坊问题。"}],
                "edit_scope": [{"start": 2, "end": 2}],
                "candidates": [{"id": "P03-1", "quote": "应当重视食品安全", "trigger": "规范断言"}]}
        d = wc_auto.auto_decisions(wc_context.build_worksheet(case))["decisions"][0]
        self.assertEqual(d["verdict"], "应修改")
        self.assertEqual(d["rule"], "claim_without_protection")
        self.assertNotIn("不应", d["handling"])
        case2 = {"case_id": "P04",
                 "notes": "研究设计：质性研究，采用深度访谈。",
                 "manuscript_paragraphs": [
                     {"text": "一、讨论", "style": "Heading1"},
                     {"text": "因此，有关部门必须尽快出台规定，要求平台降低抽成。"}],
                 "edit_scope": [{"start": 2, "end": 2}],
                 "candidates": [{"id": "P04-1", "quote": "必须尽快出台规定", "trigger": "规范断言"}]}
        d2 = wc_auto.auto_decisions(wc_context.build_worksheet(case2))["decisions"][0]
        self.assertEqual(d2["verdict"], "应修改")
        self.assertEqual(d2["rule"], "practice_prescription_overreach")
