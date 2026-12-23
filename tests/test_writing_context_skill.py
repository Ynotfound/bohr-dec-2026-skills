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


class TestPackaging(unittest.TestCase):
    def test_frontmatter_and_required_files(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        head = text.split("---", 2)[1]
        self.assertIn("name: writing-context", head)
        self.assertIn("description:", head)
        self.assertIn("keywords:", head)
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
                                   "lens": 11, "decisions": 12})
            wrong = {m["method"]: m["wrong_ids"] for m in doc["methods"]}
            self.assertEqual(wrong["lens"], ["S01-9"])
            self.assertEqual(wrong["paragraph_protect"], ["S01-2", "S01-9"])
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
            for name in ("worksheet.json", "result.json", "checks.json", "evaluation.json",
                         "demo_digest.txt", "build_report.json"):
                self.assertTrue((td / name).is_file(), name)
            self.assertIn("all_revise", text)
            self.assertIn("decisions", text)
