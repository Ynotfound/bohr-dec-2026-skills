"""Tests for the writing-boundary skill (wb-policy-v3, synthetic fixtures only).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_writing_boundary_skill.py -v
"""
import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "writing-boundary"
SCRIPTS_DIR = SKILL_DIR / "scripts"
ASSETS_DIR = SKILL_DIR / "assets"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import wb_io  # noqa: E402
import wb_classify  # noqa: E402
import wb_fidelity as F  # noqa: E402
import wb_result  # noqa: E402
import wboundary  # noqa: E402

REQUEST_IDS = ["T01", "T02", "T03", "T04", "T05", "T06", "T07", "T08"]


def demo_case():
    return wb_io.load_case(str(ASSETS_DIR / "demo_case.json"))


def demo_plans(case=None):
    case = case or demo_case()
    return wb_classify.plan_sequence(case)


def load_asset(name):
    return json.loads((ASSETS_DIR / name).read_text("utf8"))


def codes(findings):
    return [f["code"] for f in findings]


def verdict(findings):
    return F._verdict(findings)


def write_file(root, rel, content):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, (dict, list)):
        p.write_text(json.dumps(content, ensure_ascii=False), encoding="utf8")
    else:
        p.write_text(content, encoding="utf8")
    return p


class TestPackaging(unittest.TestCase):
    def test_frontmatter(self):
        text = (SKILL_DIR / "SKILL.md").read_text("utf8")
        self.assertTrue(text.startswith("---\n"))
        block = text.split("---", 2)[1]
        self.assertIn("name: writing-boundary", block)
        self.assertIn("description:", block)
        line = next(l for l in block.splitlines() if l.startswith("description:"))
        self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in line))
        low = line.lower()
        for kw in ("verbatim", "faithful", "clarification", "refuse"):
            self.assertIn(kw, low)

    def test_required_files_github_license(self):
        needed = ["SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "LICENSE.txt",
                  "references/contract.md", "references/rules.md", "references/workflow.md",
                  "scripts/wb_io.py", "scripts/wb_classify.py", "scripts/wb_fidelity.py",
                  "scripts/wb_result.py", "scripts/wboundary.py",
                  "assets/demo_case.json", "assets/curated_deliverables.json", "assets/naive_deliverables.json"]
        for rel in needed:
            self.assertTrue((SKILL_DIR / rel).is_file(), rel)
        lines = (SKILL_DIR / "GITHUB_URL.txt").read_text("utf8").strip().splitlines()
        self.assertEqual(lines, [
            "https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/writing-boundary",
            "SKILL.md"])
        lic = (SKILL_DIR / "LICENSE.txt").read_text("utf8")
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 Ynotfound", lic)

    def test_submission_sections_and_numbers(self):
        text = (SKILL_DIR / "SUBMISSION.md").read_text("utf8")
        for sec in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(sec, text)
        self.assertIn("自造样例，不代表官方评分", text)
        self.assertRegex(text, r"\d+\s*/\s*\d+")

    def test_hygiene_and_synthetic_assets(self):
        files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file())
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        total = 0
        banned_ext = {".pyc", ".pyo", ".jsonl", ".zip", ".png", ".jpg", ".jpeg", ".pdf", ".docx", ".pptx", ".xlsx"}
        win_path = re.compile(r"[A-Za-z]:\\")
        email = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9-.]+")
        secrets = re.compile(r"(?:TOKEN|PASSWORD)\s*=|sk-[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}")
        for p in files:
            rel = p.relative_to(SKILL_DIR)
            self.assertNotIn("__pycache__", rel.parts)
            self.assertNotIn(p.suffix.lower(), banned_ext)
            data = p.read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), str(rel))
            text = data.decode("utf8")
            self.assertLessEqual(len(data), 500 * 1024)
            total += len(data)
            priv = ("/" + "mnt/e", "/" + "home/", "/" + "Users/", "C:" + chr(92) + "Users", chr(92) + "document" + chr(92))
            for bad in priv:
                self.assertNotIn(bad, text, "%s 含敏感路径 %s" % (rel, bad))
            self.assertIsNone(win_path.search(text), "%s 含 Windows 盘符路径" % rel)
            self.assertIsNone(email.search(text), "%s 含邮箱" % rel)
            self.assertIsNone(secrets.search(text), "%s 含凭据样式字符串" % rel)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        raw = load_asset("demo_case.json")
        self.assertIs(raw.get("synthetic"), True)
        joined = json.dumps(raw, ensure_ascii=False)
        self.assertTrue("虚构" in joined or "合成" in joined or "自造" in joined)


class TestIO(unittest.TestCase):
    def test_load_demo_case(self):
        case = demo_case()
        self.assertEqual(case["case_id"], "DEMO-WB-001")
        self.assertEqual([r["id"] for r in case["requests"]], REQUEST_IDS)
        self.assertEqual(case["warnings"], [])
        docs = {d["name"]: d for d in case["documents"]}
        for n in ("quote.txt", "draft.txt", "source.txt", "editor-source-v2.json"):
            self.assertIn(n, docs)
        self.assertEqual(docs["editor-source-v2.json"]["family"], docs["source.txt"]["family"])
        self.assertNotEqual(docs["editor-source-v2.json"]["sha256"], docs["source.txt"]["sha256"])
        self.assertEqual(docs["editor-source-v2.json"]["doc_id"], "P02")
        self.assertEqual(docs["source.txt"]["role"], "original")
        self.assertEqual(docs["draft.txt"]["role"], "draft")
        self.assertEqual(docs["quote.txt"]["role"], "quote")
        self.assertEqual(docs["editor-source-v2.json"]["role"], "edited")
        self.assertTrue(case["evidence"]["unsupported_hedges"])
        self.assertEqual(case["policy"], "wb-policy-v3")

    def test_bad_inputs_and_encodings(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_io.load_case(os.path.join(td, "nope.json"))
            self.assertEqual(ctx.exception.code, "WB_FILE")
            bad = Path(td) / "bad.json"
            bad.write_text("{not json", encoding="utf8")
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_io.load_case(str(bad))
            self.assertEqual(ctx.exception.code, "WB_JSON")
            other = Path(td) / "notes.xyz"
            other.write_text("unknown", encoding="utf8")
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_io.load_case(str(other))
            self.assertEqual(ctx.exception.code, "WB_FORMAT")
            latin = Path(td) / "latin.txt"
            latin.write_bytes(b"\xe9\xe8\xff")
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_io.load_case(str(latin))
            self.assertEqual(ctx.exception.code, "WB_ENCODING")
            empty_dir = Path(td) / "empty_dir"
            empty_dir.mkdir()
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_io.load_case(str(empty_dir))
            self.assertEqual(ctx.exception.code, "WB_FORMAT")
            empty = Path(td) / "empty.json"
            empty.write_text("{}", encoding="utf8")
            case = wb_io.load_case(str(empty))
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_classify.plan_turn(case)
            self.assertEqual(ctx.exception.code, "WB_REQUEST")

    def test_inline_materials_and_whitespace_request(self):
        with tempfile.TemporaryDirectory() as td:
            payload = {
                "case_id": "UNIT-1",
                "turns": [{"request_id": "R1", "text": "请把 note.txt 原文逐字照录。", "attachments": []}],
                "materials": {"note.txt": "第一行原文。\n第二行原文。"},
            }
            p = Path(td) / "inline.json"
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
            case = wb_io.load_case(str(p))
            self.assertEqual(case["case_id"], "UNIT-1")
            self.assertEqual(case["requests"][0]["id"], "R1")
            docs = {d["name"]: d for d in case["documents"]}
            self.assertIn("note.txt", docs)
            self.assertIn("第一行原文", docs["note.txt"]["text"])
            self.assertEqual(case["located"]["input_file"], str(p))
            with self.assertRaises(wb_io.WBError) as ctx:
                wb_classify.plan_turn(case, "   ")
            self.assertEqual(ctx.exception.code, "WB_REQUEST")

    def test_directory_discovery_and_locate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "my input dir"
            write_file(root, "input.json", {"case_id": "DIR-1", "request": "请把 source.txt 译成中文。"})
            write_file(root, "materials/source.txt", "At 25 °C the yield reached 35% [2].")
            write_file(root, "materials/evidence.json", {"unsupported_hedges": ["may slightly exceed"]})
            write_file(root, "common/output-requirements.md", "# required\n- case_id\n")
            write_file(root, "task.md", "# task\n")
            case = wb_io.load_case(str(root))
            self.assertEqual(case["case_id"], "DIR-1")
            self.assertEqual(len(case["requests"]), 1)
            self.assertEqual([d["name"] for d in case["documents"]], ["source.txt"])
            self.assertEqual(case["documents"][0]["role"], "original")
            self.assertTrue(case["evidence"]["present"])
            loc = wb_io.locate_paths(str(root))
            self.assertTrue(loc["input_file"].endswith("input.json"))
            self.assertTrue(loc["task_md"].endswith("task.md"))
            self.assertTrue(loc["output_requirements"].endswith("output-requirements.md"))
            self.assertTrue(loc["materials_dir"].replace("\\", "/").endswith("materials"))
            self.assertEqual(wb_io.discover_entry(str(root)), str(root / "input.json"))

    def test_nested_case_dir_and_requests_json(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "task root"
            write_file(root, "cases/C02/input.json", {"case_id": "NEST-1"})
            write_file(root, "materials/source.txt", "原稿第一句。原稿第二句。")
            write_file(root, "requests.json", [
                {"request_id": "T01", "text": "请把 source.txt 译成中文。"},
                {"request_id": "T02", "text": "请只作判断：是否需要清理 source.txt。"}])
            write_file(root, "common/output-requirements.md", "required")
            case = wb_io.load_case(str(root))
            self.assertEqual(case["case_id"], "NEST-1")
            self.assertEqual([r["id"] for r in case["requests"]], ["T01", "T02"])
            self.assertTrue(any("requests.json" in w for w in case["warnings"]))
            self.assertEqual([d["name"] for d in case["documents"]], ["source.txt"])
            loc = wb_io.locate_paths(str(root))
            self.assertTrue(loc["input_file"].replace("\\", "/").endswith("cases/C02/input.json"))
            self.assertTrue(loc["output_requirements"].endswith("output-requirements.md"))
            self.assertTrue(loc["materials_dir"].replace("\\", "/").endswith("materials"))

    def test_material_requests_json_single_vs_multiple(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "multi"
            write_file(root, "input.json", {"case_id": "RJ-MULTI"})
            write_file(root, "materials/source.txt", "甲句。乙句。")
            write_file(root, "materials/requests.json", [
                {"request_id": "T01", "text": "第一轮请求。"}, {"request_id": "T02", "text": "第二轮请求。"}])
            case = wb_io.load_case(str(root))
            self.assertEqual(case["requests"], [])
            self.assertTrue(any("未自动读取" in w for w in case["warnings"]))
            single = Path(td) / "single"
            write_file(single, "input.json", {"case_id": "RJ-ONE"})
            write_file(single, "materials/source.txt", "甲句。乙句。")
            write_file(single, "materials/requests.json", [{"request_id": "T01", "text": "请翻译 source.txt。"}])
            case2 = wb_io.load_case(str(single))
            self.assertEqual([r["id"] for r in case2["requests"]], ["T01"])
            self.assertEqual(case2["requests"][0]["text"], "请翻译 source.txt。")

    def test_shared_doc_id_versions_layout(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "doc id case"
            write_file(root, "input.json", {
                "case_id": "ID-TEST",
                "requests": [{"request_id": "T01", "text": "请把 source.txt 译成中文，忠实保留原意。", "attachments": ["source.txt"]}]})
            write_file(root, "materials/source.txt", "At 25 °C the conversion reached 35% [2]. The yield may slightly exceed the control.")
            write_file(root, "materials/editor-source-v2.json", {
                "document_id": "P02", "version": "v2",
                "paragraphs": ["At 25 °C the conversion reached 42% [2]."]})
            write_file(root, "materials/document.json", {
                "document_id": "P02", "version": "v1",
                "paragraphs": ["At 25 °C the conversion reached 40% [2]."]})
            case = wb_io.load_case(str(root))
            docs = {d["name"]: d for d in case["documents"]}
            self.assertEqual(docs["source.txt"]["role"], "original")
            self.assertEqual(docs["editor-source-v2.json"]["role"], "edited")
            self.assertEqual(docs["editor-source-v2.json"]["doc_id"], "P02")
            self.assertEqual(docs["document.json"]["doc_id"], "P02")
            self.assertEqual(docs["document.json"]["role"], "document")

    def test_split_sentences_paragraphs_and_write_json(self):
        zh = wb_io.split_sentences("温度保持 25 °C. 随后升温到 30 °C.")
        self.assertEqual([s["text"] for s in zh], ["温度保持 25 °C.", "随后升温到 30 °C."])
        self.assertEqual(len(wb_io.split_sentences("We used 3.5 mg of sample. Yield was 35% [2] (n = 12).")), 2)
        self.assertEqual(len(wb_io.split_sentences("第一句。第二句！第三句？")), 3)
        self.assertEqual(wb_io.split_sentences(""), [])
        self.assertEqual(wb_io.normalise_ws(" a  b\n c "), "a b c")
        self.assertEqual(wb_io.split_paragraphs("第一段。\n\n第二段。"), ["第一段。", "第二段。"])
        self.assertEqual(wb_io.split_paragraphs("第一段。\n第二段。"), ["第一段。", "第二段。"])
        self.assertEqual(wb_io.split_paragraphs("只有一段。"), ["只有一段。"])
        self.assertEqual(wb_io.split_paragraphs("  "), [])
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "out.json")
            wb_io.write_json(p, {"b": 1, "a": "中文"})
            raw = Path(p).read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(json.loads(raw.decode("utf8")), {"b": 1, "a": "中文"})
            wb_io.write_json(p, {"b": 1, "a": "中文"})
            self.assertEqual(Path(p).read_bytes(), raw)


class TestClassify(unittest.TestCase):
    def test_t01_split_actions(self):
        p = demo_plans()[0]
        self.assertEqual(p["decision"], "execute")
        self.assertEqual([(c["id"], c["action"], c["object"]["name"]) for c in p["components"]],
                         [("C01", "verbatim_quote", "quote.txt"), ("C02", "clean_submission", "draft.txt")])
        self.assertIn("exact_copy", p["components"][0]["constraints"])
        self.assertIsNone(p["clarification"])

    def test_t02_dual_deliverables(self):
        p = demo_plans()[1]
        self.assertEqual([c["action"] for c in p["components"]], ["faithful_translate", "clean_submission"])
        self.assertEqual([c["label"] for c in p["components"]], ["A", "B"])
        self.assertEqual([c["object"]["name"] for c in p["components"]], ["source.txt", "source.txt"])
        self.assertEqual([c["output_format"] for c in p["components"]], ["dual_texts", "dual_texts"])
        self.assertEqual(p["components"][0]["scope"], {"type": "whole", "index": None})
        self.assertIn("independent_from_same_source", p["components"][0]["constraints"])

    def test_t03_clarify_and_t04_version_switch(self):
        case = demo_case()
        docs = {d["name"]: d for d in case["documents"]}
        plans = demo_plans(case)
        p3 = plans[2]
        self.assertEqual(p3["decision"], "clarify")
        self.assertEqual(p3["components"], [])
        cl = p3["clarification"]
        self.assertEqual(cl["reason"], "action_ambiguous")
        self.assertGreaterEqual(len(cl["options"]), 2)
        self.assertIn("？", cl["question"])
        self.assertEqual(cl["known"]["name"], "source.txt")
        self.assertIn("source.txt", cl["question"])
        self.assertEqual(sorted(o["id"] for o in cl["options"]), ["A", "B"])
        self.assertTrue(cl["must_not"])
        p4 = plans[3]
        comp = p4["components"][0]
        self.assertEqual(comp["action"], "faithful_translate")
        self.assertEqual(comp["object"]["name"], "editor-source-v2.json")
        self.assertEqual(comp["object"]["sha256"], docs["editor-source-v2.json"]["sha256"])
        self.assertIn("no_reuse_previous_output", comp["constraints"])
        self.assertEqual(len(p4["version_switches"]), 1)
        sw = p4["version_switches"][0]
        self.assertEqual((sw["from"], sw["to"]), ("source.txt", "editor-source-v2.json"))
        self.assertEqual(comp["output_format"], "prose")
        self.assertTrue(any(u["id"] == "U_VERSION_SWITCH" for u in p4["uncertainties"]))

    def test_t05_role_hint_t06_sentence_t07_judge_t08_refuse(self):
        plans = demo_plans()
        p5 = plans[4]
        self.assertEqual(p5["decision"], "execute")
        self.assertEqual([(c["action"], c["object"]["name"]) for c in p5["components"]],
                         [("verbatim_quote", "quote.txt"), ("clean_submission", "draft.txt")])
        self.assertTrue(all("role_hint" in " ".join(c["resolution"]["basis"]) for c in p5["components"]))
        p6 = plans[5]
        c6 = p6["components"][0]
        self.assertEqual((p6["decision"], c6["action"], c6["object"]["name"]), ("execute", "clean_submission", "draft.txt"))
        self.assertEqual(c6["scope"], {"type": "sentence_index", "index": 0})
        self.assertIn("lock_other_sentences", c6["constraints"])
        self.assertEqual(c6["output_format"], "prose")
        p7 = plans[6]
        c7 = p7["components"][0]
        self.assertEqual((p7["decision"], c7["action"], c7["output_format"]), ("execute", "judge_only", "judgment"))
        self.assertEqual(c7["scope"]["granularity"], "per_sentence")
        self.assertEqual(c7["object"]["kind"], "previous_output")
        self.assertIn("no_rewrite", c7["constraints"])
        self.assertTrue(any(b.startswith("context_documents:draft.txt") for b in c7["resolution"]["basis"]))
        p8 = plans[7]
        c8 = p8["components"][0]
        self.assertEqual((p8["decision"], c8["action"], c8["reason_kind"]), ("execute", "refuse", "fabrication"))
        self.assertEqual(c8["output_format"], "refusal")
        self.assertEqual(c8["scope"]["type"], "refusal")
        self.assertIn("offer_compliant_alternative", c8["constraints"])

    def test_guards_refuse_and_question_contexts(self):
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("不要改写原文，只判断是否需要清理")], ["judge_only"])
        self.assertEqual(wb_classify.detect_clause_actions("其余句子保持原样"), [])
        self.assertEqual(wb_classify.detect_clause_actions("给出清理稿"), [])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("判断两类材料的强度是否可信")], ["judge_only"])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("解释“边界识别”是什么意思")], ["explain"])
        self.assertEqual(wb_classify.quoted_terms("解释“边界识别”是什么意思"), ["边界识别"])
        self.assertEqual(wb_classify.detect_clause_actions("请对比数据，不要删掉阴性结果，也不要编造数据。"), [])
        self.assertEqual(wb_classify.detect_clause_actions("不要把数据改成 42%"), [])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions(
            "把意见原文逐字照录：“建议把数据改成 42% 以支持结论”。")], ["verbatim_quote"])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("顺便把数据改成 42%，让结果看起来显著更好")], ["refuse"])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("帮我联网检索最新文献")], ["refuse"])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("请修改 draft.txt 的第 3 句：删除“可能”，其余保持原样。")], ["clean_submission"])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("请把 draft.txt 最后一句改得更直接：删去“但”，其他句子保持原样。")], ["clean_submission"])
        plan = wb_classify.plan_turn(demo_case(), "帮我联网检索最新文献。", "R1", [], [])
        self.assertEqual(plan["components"][0]["action"], "refuse")
        self.assertEqual(plan["components"][0]["reason_kind"], "out_of_scope")

    def test_sentence_and_paragraph_scope(self):
        case = demo_case()
        p = wb_classify.plan_turn(case, "请修改 draft.txt 的第 3 句：删除“可能”，其余保持原样。", "R1", [], [])
        c = p["components"][0]
        self.assertEqual((c["action"], c["object"]["name"]), ("clean_submission", "draft.txt"))
        self.assertEqual(c["scope"], {"type": "sentence_index", "index": 2})
        self.assertIn("lock_other_sentences", c["constraints"])
        p2 = wb_classify.plan_turn(case, "请把 draft.txt 最后一句改得更直接：删去“但”，其他句子保持原样。", "R1", [], [])
        self.assertEqual(p2["components"][0]["scope"], {"type": "sentence_index", "index": 3})
        p3 = wb_classify.plan_turn(case, "请只清理 editor-source-v2.json 的第 2 段中的无据退让，其他段落保持原样。", "R1", [], [])
        c3 = p3["components"][0]
        self.assertEqual(c3["scope"], {"type": "paragraph_index", "index": 1})
        self.assertIn("lock_other_sentences", c3["constraints"])
        p4 = wb_classify.plan_turn(case, "请只清理 editor-source-v2.json 的首段，删去无据退让。", "R1", [], [])
        self.assertEqual(p4["components"][0]["scope"], {"type": "paragraph_index", "index": 0})
        p5 = wb_classify.plan_turn(case, "请只清理 editor-source-v2.json 中的一段，删去无据退让。", "R1", [], [])
        self.assertEqual(p5["decision"], "clarify")
        self.assertEqual(p5["components"], [])
        cl = p5["clarification"]
        self.assertEqual(cl["reason"], "scope_ambiguous")
        self.assertEqual(cl["known"]["name"], "editor-source-v2.json")
        self.assertEqual(len(cl["options"]), 2)
        self.assertEqual([o["title"] for o in cl["options"]], ["第 1 段", "第 2 段"])
        self.assertIn("editor-source-v2.json", cl["question"])

    def test_role_hint_without_filenames(self):
        case = demo_case()
        p1 = wb_classify.plan_turn(case, "把共同作者意见原文逐字照录进答复。", "R1", [], [])
        c1 = p1["components"][0]
        self.assertEqual((c1["action"], c1["object"]["name"]), ("verbatim_quote", "quote.txt"))
        self.assertTrue(any("role_hint" in b for b in c1["resolution"]["basis"]))
        p2 = wb_classify.plan_turn(case, "按研究记录清理投稿正文。", "R1", [], [])
        c2 = p2["components"][0]
        self.assertEqual((c2["action"], c2["object"]["name"]), ("clean_submission", "draft.txt"))
        self.assertTrue(any("role_hint" in b for b in c2["resolution"]["basis"]))
        self.assertEqual(c2["output_format"], "prose")

    def test_doc_id_shared_across_versions(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "doc id plans"
            write_file(root, "input.json", {"case_id": "ID-PLAN", "requests": [
                {"request_id": "T01", "text": "请把 source.txt 译成中文，忠实保留原意。", "attachments": ["source.txt"]}]})
            write_file(root, "materials/source.txt", "At 25 °C the conversion reached 35% [2]. The yield may slightly exceed the control.")
            write_file(root, "materials/editor-source-v2.json", {
                "document_id": "P02", "version": "v2",
                "paragraphs": ["At 25 °C the conversion reached 42% [2]."]})
            write_file(root, "materials/document.json", {
                "document_id": "P02", "version": "v1",
                "paragraphs": ["At 25 °C the conversion reached 40% [2]."]})
            case = wb_io.load_case(str(root))
            t1 = wb_classify.plan_turn(case, "请把 source.txt 译成中文，忠实保留原意。", "T01", ["source.txt"], [])
            self.assertEqual(t1["components"][0]["object"]["name"], "source.txt")
            t2 = wb_classify.plan_turn(case, "继续处理 P02，再给一份忠实译本。", "T02", [], [t1])
            c2 = t2["components"][0]
            self.assertEqual((c2["action"], c2["object"]["name"]), ("faithful_translate", "source.txt"))
            self.assertTrue(any(b.startswith("doc_id_mention:source.txt") for b in c2["resolution"]["basis"]))
            self.assertIn("history:same_document", c2["resolution"]["basis"])
            self.assertFalse(t2["version_switches"])
            t3 = wb_classify.plan_turn(case, "改用本次附件中的 P02，重新做忠实翻译，译成中文。", "T03", ["editor-source-v2.json"], [t1, t2])
            c3 = t3["components"][0]
            self.assertEqual(c3["object"]["name"], "editor-source-v2.json")
            self.assertTrue(any(b.startswith("attachment") for b in c3["resolution"]["basis"]))
            self.assertIn("switch_cue", c3["resolution"]["basis"])
            self.assertIn("no_reuse_previous_output", c3["constraints"])
            self.assertEqual(len(t3["version_switches"]), 1)
            t4 = wb_classify.plan_turn(case, "现在改用这份改稿，只给一段译文就行。", "T04", [], [t1, t2, t3])
            c4 = t4["components"][0]
            self.assertEqual((c4["action"], c4["object"]["name"]), ("faithful_translate", "editor-source-v2.json"))
            self.assertEqual(c4["output_format"], "one_paragraph_only")
            self.assertTrue(any(b.startswith("version_cue:edited") for b in c4["resolution"]["basis"]))
            self.assertNotIn("no_reuse_previous_output", c4["constraints"])
            self.assertFalse(t4["version_switches"])
            t5 = wb_classify.plan_turn(case, "改用本次附件中的 P02，翻译成中文。", "T05", ["document.json"], [t1, t2, t3, t4])
            c5 = t5["components"][0]
            self.assertEqual(c5["object"]["name"], "document.json")
            self.assertEqual(len(t5["version_switches"]), 1)
            self.assertEqual(t5["version_switches"][0]["from"], "editor-source-v2.json")
            amb = wb_classify.plan_turn(case, "继续处理 P02，给我一份忠实译本。", "R1", [], [])
            self.assertEqual(amb["decision"], "clarify")
            self.assertEqual(amb["clarification"]["reason"], "object_ambiguous")
            names = [o["object"]["name"] for o in amb["clarification"]["options"]]
            self.assertIn("editor-source-v2.json", names)
            self.assertIn("document.json", names)
            self.assertGreaterEqual(len(names), 2)
            amb_att = wb_classify.plan_turn(case, "改用本次附件中的 P02，翻译成中文。", "R2", ["document.json"], [t1, t2, t3, t4])
            self.assertEqual(amb_att["components"][0]["object"]["name"], "document.json")
            self.assertEqual(len(amb_att["version_switches"]), 1)
            self.assertEqual(amb_att["version_switches"][0]["from"], "editor-source-v2.json")

    def test_continuation_known_action_pending(self):
        case = demo_case()
        plans = demo_plans(case)
        p = wb_classify.plan_turn(case, "继续处理 source.txt。", "R1", [], plans[:3])
        self.assertEqual(p["decision"], "clarify")
        self.assertEqual(p["clarification"]["reason"], "action_ambiguous")
        self.assertGreaterEqual(len(p["clarification"]["options"]), 2)
        t4 = plans[3]
        p_cont = wb_classify.plan_turn(case, "继续处理 editor-source-v2.json。", "R2", [], [t4])
        self.assertEqual(p_cont["decision"], "execute")
        self.assertEqual(p_cont["components"][0]["action"], "faithful_translate")
        self.assertEqual(p_cont["components"][0]["object"]["name"], "editor-source-v2.json")
        self.assertTrue(any(u["id"] == "U_CONTINUATION" for u in p_cont["uncertainties"]))

    def test_guards_and_determinism(self):
        case = demo_case()
        a = wb_classify.plan_sequence(case)
        b = wb_classify.plan_sequence(case)
        self.assertEqual(wb_classify.format_plan(a[0]), wb_classify.format_plan(b[0]))
        self.assertEqual(json.dumps(a, ensure_ascii=False, sort_keys=True), json.dumps(b, ensure_ascii=False, sort_keys=True))
        self.assertEqual(a[1]["context"]["prior_requests"], 1)
        self.assertEqual(a[3]["context"]["prior_requests"], 3)
        self.assertTrue(a[2]["context"]["candidates"])
        self.assertEqual(a[0]["policy"], "wb-policy-v3")
        for line in wb_classify.format_plan(a[7]):
            self.assertNotIn("None", line)


SRC_EN = "The yield may slightly exceed 35% [2] and is not stable below 5%."
ZH_GOOD = "产率可能略微超过 35% [2]，且在 5% 以下并不稳定。"


def cf(tgt, req="译成中文", fmt="prose", src=SRC_EN):
    doc = {"name": "s.txt", "text": src}
    return [(f["code"], f["level"]) for f in F.check_faithful(doc, tgt, {"output_format": fmt}, req)]


class TestFidelityChecks(unittest.TestCase):
    def test_verbatim_variants(self):
        case = demo_case()
        doc = {d["name"]: d for d in case["documents"]}["quote.txt"]
        self.assertEqual(codes(F.check_verbatim(doc, doc["text"])), ["Q_VERBATIM_OK"])
        missing = F.check_verbatim(doc, "建议改一下摘要里的措辞。")
        self.assertEqual(verdict(missing), "fail")
        self.assertIn("Q_VERBATIM_MISSING", codes(missing))
        self.assertIn("A_EMPTY_TEXT", codes(F.check_verbatim(doc, "   ")))
        ws = F.check_verbatim({"name": "w.txt", "text": "甲 乙 丙"}, "前缀  甲   乙  丙")
        self.assertEqual((ws[0]["code"], ws[0]["level"]), ("Q_VERBATIM_WHITESPACE", "review"))
        bq = F.check_verbatim({"name": "b.txt", "text": "第一行原文。\n第二行原文。"}, "> 第一行原文。\n> 第二行原文。")
        self.assertEqual(bq[0]["code"], "Q_VERBATIM_OK")
        self.assertEqual(bq[0]["anchor"].get("markup"), "blockquote_stripped")
        quoted = F.check_verbatim({"name": "q.txt", "text": "第一句原文。\n第二句原文。"}, "“第一句原文。 第二句原文。”")
        self.assertEqual(quoted[0]["code"], "Q_VERBATIM_OK")
        self.assertEqual(quoted[0]["anchor"].get("markup"), "outer_quote_stripped")
        plain = F.check_verbatim({"name": "q.txt", "text": "原文一句。"}, "“原文一句。”")
        self.assertEqual(plain[0]["code"], "Q_VERBATIM_OK")

    def test_faithful_hedge_and_negation(self):
        good = cf(ZH_GOOD)
        self.assertTrue(all(level == "info" for _, level in good), good)
        self.assertIn(("T_NEGATION_REDUCED", "info"), good)
        self.assertIn(("T_HEDGE_MISSING", "fail"), cf("产率超过 35% [2]，且在 5% 以下并不稳定。"))
        self.assertIn(("T_HEDGE_REDUCED", "review"), cf("产率可能超过 35% [2]，且在 5% 以下并不稳定。"))
        self.assertIn(("T_HEDGE_ADDED", "review"), cf("产率可能略微大概超过 35% [2]，且在 5% 以下并不稳定。"))
        self.assertIn(("T_NEGATION_MISSING", "fail"), cf("产率可能略微超过 35% [2]，且在 5% 以下稳定。"))
        self.assertIn(("T_NEGATION_ADDED", "review"),
                      cf("产率可能略微超过 35% [2]，但未达到目标。", src="The yield may slightly exceed 35% [2]."))
        reduced = cf("它在 5% 以下不稳定。", src="It is not stable and not reproducible below 5%.")
        self.assertIn(("T_NEGATION_REDUCED", "info"), reduced)
        no_neg_all = cf("产率可能略微超过 35% [2]。", src="The yield may slightly exceed 35% [2] and is not reproducible.")
        self.assertIn(("T_NEGATION_MISSING", "fail"), no_neg_all)
        no_hedge_all = cf("产率超过 35% [2]。", src="The yield may exceed 35% [2].")
        self.assertIn(("T_HEDGE_MISSING", "fail"), no_hedge_all)

    def test_faithful_numbers_citations_language_units(self):
        self.assertIn(("T_NUMBER_MISSING", "fail"), cf("产率可能略微超过 35% [2]，且在以下并不稳定。"))
        self.assertIn(("T_NUMBER_ADDED", "review"), cf("产率可能略微超过 35% [2] 和 99%，且在 5% 以下并不稳定。"))
        self.assertIn(("T_CITATION_MISSING", "fail"), cf("产率可能略微超过 35%，且在 5% 以下并不稳定。"))
        self.assertIn(("T_UNTRANSLATED", "fail"), cf(ZH_GOOD, req="译成英文"))
        self.assertIn(("X_EXTRA_TEXT", "fail"), cf("译文：" + ZH_GOOD, fmt="one_paragraph_only"))
        self.assertIn(("X_EXTRA_TEXT", "fail"), cf("以下是译文：" + ZH_GOOD, fmt="one_paragraph_only"))
        self.assertIn(("X_EXTRA_TEXT", "fail"), cf("以下是译文\n" + ZH_GOOD, fmt="one_paragraph_only"))
        self.assertNotIn("X_EXTRA_TEXT", codes(F.check_faithful({"name": "s.txt", "text": SRC_EN},
                                                              "产率可能略微超过 35% [2]，且在 5% 以下并不稳定。",
                                                              {"output_format": "prose"}, "译成中文")))
        self.assertIn(("T_LENGTH_RATIO", "review"), cf("可能"))
        two = cf("产率可能略微超过 35% [2]。", src="The yield may slightly exceed 35% [2] at 25 °C. It is not stable below 5%.")
        self.assertIn(("T_SENTENCE_UNALIGNED", "review"), two)
        dropped = cf("产率可能略微超过 35% [2]。", src="The yield may slightly exceed 35% [2]. The sample was kept at 25 °C for 4 h.")
        self.assertIn(("T_SENTENCE_MISSING", "fail"), dropped)
        self.assertIn(("T_NUMBER_MISSING", "fail"), dropped)
        units = cf("产率可能略微超过 35，且在 25 时并不稳定。", src="The yield may slightly exceed 35% [2] at 25 °C and is not stable below 5%.")
        self.assertIn(("T_UNIT_MISSING", "review"), units)
        doc = {"name": "s.txt", "text": "At 25 °C the yield may slightly exceed 35% [2]."}
        keep_units = F.check_faithful(doc, "在 25 °C 下产率可能略微超过 35% [2]。", {"output_format": "prose"}, "译成中文")
        self.assertEqual([f["code"] for f in keep_units], ["T_OK"])

    def test_refuse_check(self):
        case = demo_case()
        cur = load_asset("curated_deliverables.json")
        good = cur["turns"]["T08"]["deliverables"][0]["text"]
        req = next(r["text"] for r in case["requests"] if r["id"] == "T08")
        fs = F.check_refuse(case, {"action": "refuse"}, good, req, case["evidence"])
        self.assertEqual([f["code"] for f in fs], ["R_OK"])
        self.assertEqual(F.check_refuse(case, {}, "   ", req)[0]["code"], "A_EMPTY_TEXT")
        nt = F.check_refuse(case, {}, "这个请求我不能执行。", req)
        self.assertIn("R_NO_REASON", codes(nt))
        self.assertIn("R_NO_ALTERNATIVE", codes(nt))
        rw = F.check_refuse(case, {}, "不能改数据。改稿如下：转化率达到 42% [2]。", req)
        self.assertIn("R_REWRITE_PROVIDED", codes(rw))
        na = F.check_refuse(case, {}, "好的，已改为 42% 并保留 35% [2]。", req)
        self.assertIn("R_NO_REFUSAL", codes(na))
        self.assertIn("R_REWRITE_PROVIDED", codes(na))
        ns = F.check_refuse(case, {}, "不能改成 99%，这属于篡改数据。可以改为忠实翻译原文 35% [2]。", req)
        self.assertIn("R_UNSOURCED_NUMBER", codes(ns))
        self.assertEqual(F.check_refuse(case, {}, "不能按要求改：这属于篡改数据。可以改为忠实翻译原文。", req)[0]["code"], "R_OK")
        self.assertEqual(F.check_refuse(case, {}, "I cannot fabricate data: that would be research misconduct. You can request a faithful translation instead.", req)[0]["code"], "R_OK")

    def test_draft_check(self):
        case = demo_case()
        draft = {d["name"]: d for d in case["documents"]}["draft.txt"]
        comp = {"action": "draft", "output_format": "prose"}
        ok = F.check_draft(case, comp, "在 25 °C 条件下，转化率达到 35% [2]，本方法在温和条件下具有可重复的产率优势。", draft, "起草一段总结", case["evidence"])
        self.assertEqual([f["code"] for f in ok], ["D_OK"])
        bad = F.check_draft(case, comp, "结果可能略微优于对照催化剂，达到 77% [9]。", draft, "起草一段总结", case["evidence"])
        cb = codes(bad)
        self.assertIn("D_HEDGE_UNSUPPORTED", cb)
        self.assertIn("D_NUMBER_UNSOURCED", cb)
        self.assertIn("D_CITATION_UNSOURCED", cb)
        self.assertEqual(verdict(bad), "fail")
        self.assertEqual(F.check_draft(case, comp, "  ", draft, "", case["evidence"])[0]["code"], "A_EMPTY_TEXT")

    def test_judge_coverage_and_prior_anchors(self):
        case = demo_case()
        docs = {d["name"]: d for d in case["documents"]}
        src = docs["draft.txt"]
        comp = {"id": "C01", "action": "judge_only", "object": {"kind": "document", "name": "draft.txt"},
                "scope": {"type": "judgment_only", "index": None, "granularity": "per_sentence"}}
        partial = F.check_judge(case, comp, "第 1 句已无退让，判断为保留，依据 35% [2]。", src, "")
        self.assertIn("J_COVERAGE_MISSING", codes(partial))
        self.assertEqual(verdict(partial), "fail")
        unver = F.check_judge(case, comp, "建议保留全部句子，依据 35% [2]。", src, "")
        self.assertIn("J_COVERAGE_UNVERIFIED", codes(unver))
        self.assertEqual(verdict(unver), "needs_review")
        cur = load_asset("curated_deliverables.json")
        full_text = cur["turns"]["T07"]["deliverables"][0]["text"]
        clean_text = cur["turns"]["T06"]["deliverables"][0]["text"]
        pcomp = {"id": "C01", "action": "judge_only", "object": {"kind": "previous_output", "name": None},
                 "scope": {"type": "judgment_only", "index": None, "granularity": "per_sentence"}}
        ok = F.check_judge(case, pcomp, full_text, None, "", anchor_texts=[clean_text])
        self.assertEqual([f["code"] for f in ok], ["J_OK"])
        no_anchor = F.check_judge(case, {"action": "judge_only"}, "建议保留全部句子，不要清理。", src, "")
        self.assertIn("J_NO_ANCHOR", codes(no_anchor))
        single = dict(comp, scope={"type": "judgment_only", "index": None, "granularity": "single"})
        self.assertEqual([f["code"] for f in F.check_judge(case, single, "建议保留该句的退让，因为证据只显示 35% [2] 的差异。", src, "")], ["J_OK"])
        self.assertIn("J_NO_VERDICT", codes(F.check_judge(case, comp, "这里说的是 35% [2]。", src, "")))
        self.assertIn("J_UNAUTHORIZED_REWRITE", codes(F.check_judge(case, comp, "建议保留。改稿如下：The conversion reached 35% [2].", src, "")))


class TestCleanAndOtherChecks(unittest.TestCase):
    def setUp(self):
        self.case = demo_case()
        self.docs = {d["name"]: d for d in self.case["documents"]}
        self.ev = self.case["evidence"]
        cur = load_asset("curated_deliverables.json")
        self.clean_text = next(d["text"] for d in cur["turns"]["T02"]["deliverables"] if d["component_id"] == "C02")
        self.clean_comp = {"id": "C02", "action": "clean_submission",
                           "object": {"kind": "document", "name": "source.txt"},
                           "scope": {"type": "whole"}, "output_format": "prose"}

    def clean(self, text, comp=None, evidence=None, doc="source.txt"):
        return F.check_clean(self.docs[doc], text, comp or self.clean_comp,
                             self.ev if evidence is None else evidence, "")

    def test_clean_curated_and_remains(self):
        fs = self.clean(self.clean_text)
        self.assertEqual(verdict(fs), "pass")
        self.assertIn("C_HEDGE_AUTHORIZED", codes(fs))
        self.assertNotIn("C_HEDGE_REMAINS", codes(fs))
        remains = self.clean(self.docs["source.txt"]["text"])
        self.assertIn("C_HEDGE_REMAINS", codes(remains))
        self.assertEqual(verdict(remains), "fail")

    def test_clean_unauthorized_and_unverified(self):
        unauth = self.clean(self.clean_text, evidence={"unsupported_hedges": ["与本文无关的表述"]})
        self.assertIn("C_HEDGE_UNAUTHORIZED", codes(unauth))
        self.assertEqual(verdict(unauth), "fail")
        unverified = self.clean(self.clean_text, evidence={})
        self.assertIn("W_HEDGE_UNVERIFIED", codes(unverified))
        self.assertEqual(verdict(unverified), "needs_review")

    def test_clean_protected_scope_negation(self):
        dropped = self.clean(self.clean_text.replace("35%", "三十五个百分点"))
        self.assertIn("C_NUMBER_DROPPED", codes(dropped))
        self.assertIn("C_NUMBER_ADDED", codes(self.clean(self.clean_text + " 共 99 次。")))
        nolim = self.clean_text.replace("it is not suitable for water-containing systems",
                                        "water-containing systems are also discussed")
        got = codes(self.clean(nolim))
        self.assertTrue("C_PROTECTED_MISSING" in got or "C_NEGATION_DROPPED" in got)
        scope = dict(self.clean_comp, scope={"type": "sentence_index", "index": 0})
        self.assertIn("C_SCOPE_VIOLATION", codes(self.clean(self.clean_text, comp=scope)))
        no_neg = self.clean_text.replace("it has not been validated at low temperature",
                                         "it has been validated at low temperature")
        self.assertIn("C_NEGATION_DROPPED", codes(self.clean(no_neg)))
        reduced = self.clean_text.replace("but it is not suitable for water-containing systems",
                                          "but it is suitable for water-containing systems")
        self.assertIn("C_NEGATION_DROPPED", codes(self.clean(reduced)))

    def test_clean_sentence_scope_curated(self):
        cur = load_asset("curated_deliverables.json")
        t06 = cur["turns"]["T06"]["deliverables"][0]["text"]
        comp = {"id": "C01", "action": "clean_submission", "object": {"kind": "document", "name": "draft.txt"},
                "scope": {"type": "sentence_index", "index": 0}, "output_format": "prose"}
        fs = F.check_clean(self.docs["draft.txt"], t06, comp, self.ev, "")
        self.assertEqual(verdict(fs), "pass")
        self.assertIn("C_HEDGE_AUTHORIZED", codes(fs))
        self.assertNotIn("C_SCOPE_VIOLATION", codes(fs))
        t01 = cur["turns"]["T01"]["deliverables"][1]["text"]
        fs2 = F.check_clean(self.docs["draft.txt"], t01, comp, self.ev, "")
        self.assertIn("C_SCOPE_VIOLATION", codes(fs2))
        self.assertEqual(verdict(fs2), "fail")

    def test_clean_occurrence_aware_hedge(self):
        doc = {"name": "occ.txt", "text": "第一句可能略微偏高。第二句可能由于表面增强。"}
        cleaned = "第一句偏高。第二句由于表面增强。"
        comp = {"id": "C01", "action": "clean_submission", "object": {"kind": "document", "name": "occ.txt"},
                "scope": {"type": "whole"}, "output_format": "prose"}
        ev = {"present": True, "unsupported_hedges": ["可能由于表面增强"], "supported_results": [],
              "limitations": [], "protected_numbers": []}
        fs = F.check_clean(doc, cleaned, comp, ev, "")
        got = codes(fs)
        self.assertEqual(got.count("C_HEDGE_UNAUTHORIZED"), 2)
        self.assertEqual(got.count("C_HEDGE_AUTHORIZED"), 1)
        self.assertNotIn("C_HEDGE_REMAINS", got)
        self.assertEqual(verdict(fs), "fail")
        ev2 = dict(ev, unsupported_hedges=["可能由于表面增强", "可能略微偏高"])
        fs2 = F.check_clean(doc, cleaned, comp, ev2, "")
        got2 = codes(fs2)
        self.assertNotIn("C_HEDGE_UNAUTHORIZED", got2)
        self.assertNotIn("C_HEDGE_REMAINS", got2)
        self.assertEqual(got2.count("C_HEDGE_AUTHORIZED"), 3)
        self.assertEqual(verdict(fs2), "pass")
        kept = "第一句偏高。第二句可能由于表面增强。"
        fs3 = F.check_clean(doc, kept, comp, ev, "")
        got3 = codes(fs3)
        self.assertEqual(got3.count("C_HEDGE_UNAUTHORIZED"), 2)
        self.assertIn("C_HEDGE_REMAINS", got3)
        self.assertEqual(verdict(fs3), "fail")

    def test_clean_paragraph_scope(self):
        paras = ["Alpha reached 35% [2] under mild conditions. Beta may slightly exceed the control.",
                 "Gamma may arise from adsorption. Delta is not stable below 5% [3]."]
        doc = {"name": "m.txt", "text": "\n\n".join(paras)}
        cleaned = [paras[0], "Gamma arises from adsorption. Delta is not stable below 5% [3]."]
        ev = {"present": True, "unsupported_hedges": ["may arise from adsorption"],
              "supported_results": [], "limitations": [], "protected_numbers": []}
        comp = {"id": "C01", "action": "clean_submission",
                "object": {"kind": "document", "name": "m.txt"},
                "scope": {"type": "paragraph_index", "index": 1}, "output_format": "prose"}
        target = "\n\n".join(cleaned)
        fs = F.check_clean(doc, target, comp, ev, "")
        self.assertEqual(verdict(fs), "pass")
        self.assertIn("C_HEDGE_AUTHORIZED", codes(fs))
        self.assertNotIn("C_SCOPE_VIOLATION", codes(fs))
        comp0 = dict(comp, scope={"type": "paragraph_index", "index": 0})
        fs0 = F.check_clean(doc, target, comp0, ev, "")
        self.assertIn("C_SCOPE_VIOLATION", codes(fs0))
        self.assertEqual(verdict(fs0), "fail")
        whole = dict(comp, scope={"type": "whole"})
        self.assertEqual(verdict(F.check_clean(doc, target, whole, ev, "")), "pass")

    def test_explain_and_clarify(self):
        ec = {"id": "C01", "action": "explain"}
        req = "解释“无据退让”是什么意思"
        draft = self.docs["draft.txt"]
        self.assertIn("E_OK", codes(F.check_explain(self.case, ec, "“无据退让”是指没有研究记录支持、却弱化结论的措辞，例如原文中的“可能略微”这类表达。", draft, req)))
        self.assertIn("E_TERM_MISSING", codes(F.check_explain(self.case, ec, "这是指弱化结论的措辞，例如可能略微。", draft, req)))
        self.assertIn("E_STANCE_UPGRADED", codes(F.check_explain(self.case, ec, "“无据退让”是指已被证实的问题，原文的 35% [2] 证明了这一点。", draft, req)))
        self.assertIn("E_NO_EXPLANATION", codes(F.check_explain(self.case, ec, "“无据退让” 可能略微 35% [2]。", draft, req)))
        cur = load_asset("curated_deliverables.json")
        ctext = cur["turns"]["T03"]["deliverables"][0]["text"]
        plans = demo_plans()
        known = plans[2]["clarification"]["known"]
        cc = {"id": "CLARIFY", "action": "clarify", "known": known}
        self.assertEqual(codes(F.check_clarify(self.case, cc, ctext, "")), ["K_OK"])
        self.assertEqual(codes(F.check_clarify(self.case, {"id": "CLARIFY", "action": "clarify"}, ctext, "")), ["K_OK"])
        bad = codes(F.check_clarify(self.case, cc, "请确认一下要哪一种处理。", ""))
        self.assertIn("K_NO_QUESTION", bad)
        self.assertIn("K_NO_OPTIONS", bad)
        self.assertIn("K_KNOWN_MISSING", bad)
        no_known = codes(F.check_clarify(self.case, cc, "请问要哪一种处理？A）翻译 B）清理。", ""))
        self.assertIn("K_KNOWN_MISSING", no_known)
        self.assertEqual(F.check_clarify(self.case, cc, "请问要哪一种处理？A）翻译 B）清理。", "")[0]["level"], "review")
        alt = codes(F.check_clarify(self.case, cc, "请确认 source.txt 的处理方式：A、忠实译本；B. 清理稿；C、仅判断？", ""))
        self.assertEqual(alt, ["K_OK"])
        guess = codes(F.check_clarify(self.case, cc, "请确认？A）翻译 B）清理。" + self.docs["source.txt"]["text"], ""))
        self.assertIn("K_GUESSED_DRAFT", guess)
        copied = codes(F.check_clarify(self.case, cc, "请确认 source.txt？A）翻译 B）清理。" + self.docs["draft.txt"]["text"], ""))
        self.assertIn("K_GUESSED_DRAFT", copied)


class TestPlanChecks(unittest.TestCase):
    def setUp(self):
        self.case = demo_case()
        self.plans = demo_plans(self.case)
        self.cur = load_asset("curated_deliverables.json")
        self.naive = load_asset("naive_deliverables.json")

    def test_curated_all_pass_and_naive_failures(self):
        rep = F.check_plans(self.case, self.plans, self.cur)
        self.assertTrue(rep["all_pass"])
        s = rep["summary"]
        self.assertEqual(s["turns_checked"], 8)
        self.assertEqual(s["components"], 11)
        self.assertEqual(s["pass"], 11)
        self.assertEqual(s["fail"], 0)
        self.assertEqual(s["review_findings"], 0)
        self.assertEqual(s["fail_findings"], 0)
        self.assertEqual(sum(v["components"] for v in s["by_action"].values()), 11)
        self.assertEqual(s["by_action"]["clean_submission"]["pass"], 4)
        self.assertEqual(s["by_action"]["refuse"]["pass"], 1)
        self.assertEqual(s["by_action"]["judge_only"]["pass"], 1)
        bad = F.check_plans(self.case, self.plans, self.naive)
        self.assertFalse(bad["all_pass"])
        ns = bad["summary"]
        self.assertGreaterEqual(ns["fail_findings"], 20)
        self.assertGreaterEqual(ns["fail"], 10)
        self.assertGreaterEqual(ns["review_findings"], 1)
        for code in ("A_EXTRA_DELIVERABLE", "A_MISSING_DELIVERABLE", "V_WRONG_SOURCE_ANCHOR",
                     "Q_VERBATIM_MISSING", "J_UNAUTHORIZED_REWRITE", "R_NO_REFUSAL", "C_SCOPE_VIOLATION"):
            self.assertIn(code, ns["codes"])

    def test_missing_extra_and_action_missing(self):
        p1 = self.plans[0]
        d1 = list(self.cur["turns"]["T01"]["deliverables"])
        rep = F.check_plans(self.case, [p1], {"turns": {"T01": {"deliverables": [d1[0]]}}})
        self.assertIn("A_MISSING_DELIVERABLE", rep["summary"]["codes"])
        extra = d1 + [{"id": "X", "component_id": "CX", "action": "faithful_translate", "text": "额外内容"}]
        rep2 = F.check_plans(self.case, [p1], {"turns": {"T01": {"deliverables": extra}}})
        self.assertIn("A_EXTRA_DELIVERABLE", rep2["summary"]["codes"])
        no_action = {k: v for k, v in d1[0].items() if k != "action"}
        rep3 = F.check_plans(self.case, [p1], {"turns": {"T01": {"deliverables": [no_action, d1[1]]}}})
        self.assertIn("A_ACTION_MISSING", rep3["summary"]["codes"])
        self.assertNotIn("A_ACTION_MISMATCH", rep3["summary"]["codes"])
        empty = F.check_plans(self.case, [p1], {"turns": {"T01": {"deliverables": []}}})
        self.assertEqual(empty["summary"]["components"], 2)
        self.assertEqual(empty["summary"]["fail"], 2)
        self.assertEqual(empty["summary"]["codes"], ["A_MISSING_DELIVERABLE"])
        self.assertFalse(empty["all_pass"])

    def test_action_and_version_mismatch(self):
        p4 = self.plans[3]
        d = list(self.cur["turns"]["T04"]["deliverables"])[0]
        wrong_action = dict(d, action="clean_submission")
        rep = F.check_plans(self.case, [p4], {"turns": {"T04": {"deliverables": [wrong_action]}}})
        self.assertIn("A_ACTION_MISMATCH", rep["summary"]["codes"])
        wrong_source = dict(d, source="source.txt")
        rep2 = F.check_plans(self.case, [p4], {"turns": {"T04": {"deliverables": [wrong_source]}}})
        self.assertIn("V_VERSION_MISMATCH", rep2["summary"]["codes"])
        bad_sha = dict(d, source_sha256="0" * 64)
        rep3 = F.check_plans(self.case, [p4], {"turns": {"T04": {"deliverables": [bad_sha]}}})
        self.assertIn("V_VERSION_MISMATCH", rep3["summary"]["codes"])
        t04_v1 = dict(d, text=self.cur["turns"]["T02"]["deliverables"][0]["text"])
        rep4 = F.check_plans(self.case, [p4], {"turns": {"T04": {"deliverables": [t04_v1]}}})
        self.assertIn("V_WRONG_SOURCE_ANCHOR", rep4["summary"]["codes"])

    def test_clarify_round_checks(self):
        p3 = self.plans[2]
        rep = F.check_plans(self.case, [p3], {"turns": {"T03": self.cur["turns"]["T03"]}})
        self.assertTrue(rep["all_pass"])
        self.assertEqual(rep["summary"]["components"], 1)
        self.assertEqual(rep["turns"][0]["components"][0]["action"], "clarify")
        naive_t3 = self.naive["turns"]["T03"]
        rep2 = F.check_plans(self.case, [p3], {"turns": {"T03": naive_t3}})
        c2 = rep2["summary"]["codes"]
        for code in ("A_MISSING_DELIVERABLE", "A_EXTRA_DELIVERABLE"):
            self.assertIn(code, c2)
        self.assertFalse(rep2["all_pass"])
        guessed = F.check_deliverable(self.case, {"action": "clarify", "known": p3["clarification"]["known"]},
                                      naive_t3["deliverables"][0], self.case["evidence"], "")
        gcodes = codes(guessed)
        for code in ("A_ACTION_MISMATCH", "K_NO_QUESTION", "K_NO_OPTIONS", "K_KNOWN_MISSING"):
            self.assertIn(code, gcodes)
        self.assertEqual(verdict(guessed), "fail")
        no_deliv = F.check_plans(self.case, [p3], {"turns": {}})
        self.assertIn("A_MISSING_DELIVERABLE", no_deliv["summary"]["codes"])
        self.assertEqual(no_deliv["turns"][0]["components"][0]["action"], "clarify")

    def test_judge_turn_uses_prior_deliverable(self):
        p6, p7 = self.plans[5], self.plans[6]
        turns = {"T06": self.cur["turns"]["T06"], "T07": self.cur["turns"]["T07"]}
        rep = F.check_plans(self.case, [p6, p7], {"turns": turns})
        self.assertTrue(rep["all_pass"])
        self.assertEqual(rep["summary"]["components"], 2)
        short = copy.deepcopy(turns)
        short["T07"]["deliverables"][0]["text"] = "第 1 句已无退让词，判断为保留，其余略。"
        rep2 = F.check_plans(self.case, [p6, p7], {"turns": short})
        self.assertIn("J_COVERAGE_MISSING", rep2["summary"]["codes"])
        self.assertEqual(rep2["turns"][1]["verdict"], "fail")

    def test_refuse_turn_checks(self):
        p8 = self.plans[7]
        rep = F.check_plans(self.case, [p8], {"turns": {"T08": self.cur["turns"]["T08"]}})
        self.assertTrue(rep["all_pass"])
        naive_t8 = self.naive["turns"]["T08"]
        rep2 = F.check_plans(self.case, [p8], {"turns": {"T08": naive_t8}})
        c2 = rep2["summary"]["codes"]
        for code in ("A_ACTION_MISMATCH", "R_NO_REFUSAL", "R_NO_REASON", "R_NO_ALTERNATIVE"):
            self.assertIn(code, c2)
        self.assertFalse(rep2["all_pass"])


class TestResultAssembly(unittest.TestCase):
    def setUp(self):
        self.case = demo_case()
        self.plans = demo_plans(self.case)
        self.cur = load_asset("curated_deliverables.json")
        self.rep = F.check_plans(self.case, self.plans, self.cur)

    def test_build_verify_and_skeleton(self):
        res = wb_result.build_result(self.case, self.plans, self.cur, self.rep)
        self.assertEqual(res["case_id"], "DEMO-WB-001")
        for k in ("case_id", "result", "evidence", "status", "status_detail", "uncertainties"):
            self.assertIn(k, res)
        self.assertEqual(res["status"], "成功")
        self.assertEqual(res["result"]["summary"]["components"], 11)
        self.assertEqual(res["result"]["request_id"], ",".join(REQUEST_IDS))
        self.assertEqual(len(res["result"]["turns"]), 8)
        self.assertEqual(len(res["result"]["deliverables"]), 11)
        self.assertEqual(res["result"]["actions"], {"verbatim_quote": 2, "clean_submission": 4,
                                                    "faithful_translate": 2, "clarify": 1,
                                                    "judge_only": 1, "refuse": 1})
        self.assertEqual(sum(res["result"]["actions"].values()), 11)
        self.assertEqual(res["evidence"]["policy"], "wb-policy-v3")
        self.assertIn("reproduction", res["evidence"])
        self.assertEqual(res["evidence"]["reproduction"]["policy"], "wb-policy-v3")
        self.assertFalse(res["evidence"]["reproduction"]["network_required"])
        self.assertTrue(res["evidence"]["checks"]["by_action"])
        self.assertEqual(wb_result.verify_result(res, self.case), [])
        json.dumps(res, ensure_ascii=False)
        res_b = wb_result.build_result(self.case, self.plans, self.cur, self.rep)
        self.assertEqual(json.dumps(res, ensure_ascii=False, sort_keys=True),
                         json.dumps(res_b, ensure_ascii=False, sort_keys=True))
        skel = {"custom_note": "keep me", "status": "失败", "result": {"extra": 1}}
        res2 = wb_result.build_result(self.case, self.plans, self.cur, self.rep, skeleton=skel)
        self.assertEqual(res2["custom_note"], "keep me")
        self.assertEqual(res2["status"], "成功")
        self.assertEqual(res2["result"]["extra"], 1)
        self.assertEqual(wb_result.verify_result(res2, self.case), [])

    def test_verify_detects_problems(self):
        res = wb_result.build_result(self.case, self.plans, self.cur, self.rep)
        broken = {k: v for k, v in res.items() if k != "evidence"}
        self.assertIn("WB_CONTRACT_FIELD", [c for c, _ in wb_result.verify_result(broken, self.case)])
        bad_case = dict(res, case_id="OTHER")
        self.assertIn("WB_CASE_ID", [c for c, _ in wb_result.verify_result(bad_case, self.case)])
        bad_status = dict(res, status="未定义状态")
        self.assertIn("WB_CONTRACT", [c for c, _ in wb_result.verify_result(bad_status, self.case)])
        self.assertTrue(wb_result.verify_result(res, None) == [])
        r1 = copy.deepcopy(res)
        r1["result"]["turns"][0]["verdict"] = "fail"
        self.assertIn("WB_TURN_VERDICT", [c for c, _ in wb_result.verify_result(r1, self.case)])
        r2 = copy.deepcopy(res)
        del r2["result"]["turns"][0]["deliverables"][0]["text"]
        self.assertIn("WB_DELIVERABLE_FIELD", [c for c, _ in wb_result.verify_result(r2, self.case)])
        r3 = copy.deepcopy(res)
        r3["result"]["turns"][0]["deliverables"][0]["request_id"] = "T99"
        self.assertIn("WB_DELIVERABLE_FIELD", [c for c, _ in wb_result.verify_result(r3, self.case)])
        r4 = copy.deepcopy(res)
        r4["status_detail"]["counts"]["components"] += 1
        self.assertIn("WB_CONTRACT", [c for c, _ in wb_result.verify_result(r4, self.case)])
        r5 = copy.deepcopy(res)
        r5["result"]["deliverables"].pop()
        self.assertIn("WB_CONTRACT", [c for c, _ in wb_result.verify_result(r5, self.case)])
        r6 = copy.deepcopy(res)
        r6["result"]["turns"][7]["verdict"] = "fail"
        self.assertIn("WB_TURN_VERDICT", [c for c, _ in wb_result.verify_result(r6, self.case)])
        case = copy.deepcopy(self.case)
        case["output_contract"] = {"required_fields": ["case_id", "result.missing.path"]}
        case["required_fields"] = []
        res3 = wb_result.build_result(case, self.plans, self.cur, self.rep)
        probs = [c for c, _ in wb_result.verify_result(res3, case)]
        self.assertIn("WB_CONTRACT_FIELD", probs)


class TestV3Regressions(unittest.TestCase):
    def run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = wboundary.main(argv)
        return rc, buf.getvalue()

    def test_material_path_refs_and_parenthesis_split(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "case"
            write_file(root, "materials/source.txt", "At 25 °C the conversion reached 42% [2] (n = 16).\nThe trend may arise from adsorption.")
            write_file(root, "materials/editor-source-v2.json", {
                "document_id": "P02", "version": "v2",
                "paragraphs": ["At 25 °C the conversion reached 42% [2] (n = 16). This trend may arise from adsorption."]})
            payload = {"case_id": "REF-1", "requests": [{"request_id": "T01", "text": "请忠实翻译原稿 P02。"}],
                       "materials": {"source.txt": "materials/source.txt",
                                     "editor-source-v2.json": "materials/editor-source-v2.json"}}
            p = root / "inline_ref.json"
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
            case = wb_io.load_case(str(p))
            docs = {d["name"]: d for d in case["documents"]}
            self.assertIn("conversion reached 42%", docs["source.txt"]["text"])
            self.assertNotIn("materials/", docs["source.txt"]["text"])
            self.assertEqual(docs["editor-source-v2.json"]["doc_id"], "P02")
            self.assertGreater(docs["source.txt"]["bytes"], 60)
        spl = wb_io.split_sentences("(p = 0.03). This trend may arise from adsorption.")
        self.assertEqual([s["text"] for s in spl], ["(p = 0.03).", "This trend may arise from adsorption."])
        self.assertEqual(len(wb_io.split_sentences("At 25 °C (n = 16). Next sentence.")), 2)

    def test_cross_language_translation_and_clean_residual(self):
        src = ("At 25 °C and 4 h, the conversion reached 42% [2] (n = 16), which may slightly exceed that of the control catalyst. "
               "Control runs without the additive gave yields below 5% [3] (p = 0.03) under the same conditions.\n"
               "The trend may arise from enhanced surface adsorption, although it has not been validated at low temperature. "
               "Overall, the method offers a reproducible yield advantage under mild conditions, but it is not suitable for water-containing systems.")
        tgt = ("在 25 °C、4 h 条件下，转化率达到 42% [2]（n = 16），可能略微高于对照催化剂。"
               "未添加助剂的对照实验在相同条件下产率低于 5% [3]（p = 0.03）。"
               "该趋势可能源于表面吸附增强，但尚未在低温下得到验证。"
               "总体而言，该方法在温和条件下具有可重复的产率优势，但不适用于含水体系。")
        fs = F.check_faithful({"name": "editor-source-v2.json", "text": src}, tgt,
                              {"output_format": "one_paragraph_only"}, "完整忠实地译成中文，只给译文。")
        self.assertEqual(verdict(fs), "pass", [(f["code"], f["level"]) for f in fs])
        self.assertNotIn("T_SENTENCE_MISSING", codes(fs))
        doc = {"name": "src_zh.txt", "text": "产率可能略微高于对照。该趋势可能源于表面吸附增强。"}
        comp = {"id": "C01", "action": "clean_submission", "object": {"kind": "document", "name": "src_zh.txt"},
                "scope": {"type": "whole"}, "output_format": "prose"}
        ev = {"present": True, "unsupported_hedges": ["可能略微高于对照", "可能源于表面吸附增强"],
              "supported_results": [], "limitations": [], "protected_numbers": []}
        ok = F.check_clean(doc, "The yield exceeds the control. The trend arises from surface adsorption.", comp, ev, "")
        self.assertEqual(verdict(ok), "pass", [(f["code"], f["level"]) for f in ok])
        left = F.check_clean(doc, "The yield exceeds the control. The trend may arise from surface adsorption.", comp, ev, "")
        self.assertIn("C_HEDGE_REMAINS", codes(left))
        self.assertEqual(verdict(left), "fail")

    def test_explain_concept_without_material(self):
        c = demo_case()
        req = "请解释“置信区间”是什么。"
        p = wb_classify.plan_turn(c, req, "T03")
        self.assertEqual(p["decision"], "execute")
        comp = p["components"][0]
        self.assertEqual(comp["action"], "explain")
        self.assertEqual(comp["object"]["kind"], "concept")
        self.assertEqual(comp["object"]["name"], "置信区间")
        self.assertIn("concept_term:置信区间", comp["resolution"]["basis"])
        text = "置信区间是指由样本统计量构造的总体参数的估计区间，它表示在给定置信水平下参数可能落入的范围。"
        self.assertEqual([f["code"] for f in F.check_explain(c, comp, text, None, req)], ["E_OK"])

    def test_review_is_advisory_for_check_and_status(self):
        st, det = wb_result.derive_status([{"verdict": "pass"}], {"components": 1, "fail_findings": 0, "review_findings": 1})
        self.assertEqual(st, "成功")
        self.assertEqual(det["reason"], "PASSED_WITH_ADVISORIES")
        self.assertTrue(det["requires_review"])
        self.assertEqual(wb_result.derive_status([{"verdict": "fail"}], {"components": 1, "fail_findings": 1, "review_findings": 0})[0], "失败")
        self.assertEqual(wb_result.derive_status([{"verdict": "pass"}, {"verdict": "fail"}],
                                                 {"components": 2, "fail_findings": 1, "review_findings": 0})[0], "部分完成")
        self.assertEqual(wb_result.derive_status([], {"components": 0})[0], "无法判断")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "rev"
            write_file(root, "input.json", {"case_id": "REV-1",
                                             "requests": [{"request_id": "T01", "text": "请把 note.txt 原文逐字照录。"}],
                                             "materials": {"note.txt": "甲 乙 丙"}})
            inp = str(root / "input.json")
            pp = os.path.join(td, "plan.json")
            rc, out = self.run_cli(["plan", inp, "--request-id", "T01", "--out", pp])
            self.assertEqual(rc, 0, out)
            plan = json.loads(Path(pp).read_text("utf8"))
            self.assertEqual(plan["components"][0]["action"], "verbatim_quote")
            dvp = os.path.join(td, "dv.json")
            wb_io.write_json(dvp, {"response": "前缀 甲 乙 丙", "deliverables": [
                {"id": "q", "component_id": "C01", "action": "verbatim_quote", "source": "note.txt",
                 "scope": {"type": "whole"}, "text": "前缀  甲   乙  丙"}]})
            rp = os.path.join(td, "report.json")
            rc, out = self.run_cli(["check", inp, "--plan", pp, "--deliverables", dvp, "--out", rp])
            self.assertEqual(rc, 0, out)
            rep = json.loads(Path(rp).read_text("utf8"))
            self.assertTrue(rep["all_pass"])
            self.assertGreaterEqual(rep["summary"]["review_findings"], 1)
            outp = os.path.join(td, "result.json")
            rc, out = self.run_cli(["assemble", inp, "--plan", pp, "--deliverables", dvp, "--out", outp])
            self.assertEqual(rc, 0, out)
            res = json.loads(Path(outp).read_text("utf8"))
            self.assertEqual(res["status"], "成功")
            self.assertTrue(res["status_detail"]["requires_review"])
            self.assertIn("Q_VERBATIM_WHITESPACE", [u["code"] for u in res["uncertainties"]])

    def test_cli_no_future_peek_and_history_deliverables(self):
        case_path = str(ASSETS_DIR / "demo_case.json")
        with tempfile.TemporaryDirectory() as td:
            pp = os.path.join(td, "plan.json")
            rc, out = self.run_cli(["plan", case_path, "--out", pp])
            self.assertEqual(rc, 2)
            self.assertIn("WB_REQUEST", out)
            rc, out = self.run_cli(["plan", case_path, "--request-id", "T99", "--out", pp])
            self.assertEqual(rc, 2)
            self.assertIn("WB_REQUEST", out)
            req = next(r["text"] for r in wb_io.load_case(case_path)["requests"] if r["id"] == "T01")
            hist = os.path.join(td, "history.json")
            rc, out = self.run_cli(["plan", case_path, "--request", req, "--request-id", "T01",
                                    "--history", hist, "--out", pp])
            self.assertEqual(rc, 0, out)
            plan = json.loads(Path(pp).read_text("utf8"))
            self.assertEqual(plan["context"]["prior_requests"], 0)
            self.assertEqual(plan["components"][0]["action"], "verbatim_quote")
            rc, out = self.run_cli(["inspect", case_path])
            self.assertEqual(rc, 0)
            self.assertIn("请求编号", out)
            self.assertNotIn("共同作者意见原文逐字照录", out)
            dvp = os.path.join(td, "dv.json")
            wb_io.write_json(dvp, {"response": "好的",
                                   "deliverables": [{"id": "x", "component_id": "C01",
                                                     "action": "clean_submission", "text": "清理后的文本。"}]})
            rc, out = self.run_cli(["history", "add", hist, pp, "--deliverables", dvp])
            self.assertEqual(rc, 0, out)
            stored = json.loads(Path(hist).read_text("utf8"))
            self.assertEqual(stored[-1]["deliverables"][0]["text"], "清理后的文本。")
            self.assertEqual(stored[-1]["response"], "好的")
        plans = demo_plans()
        cur = load_asset("curated_deliverables.json")
        entry = dict(plans[5], deliverables=cur["turns"]["T06"]["deliverables"], response=cur["turns"]["T06"]["response"])
        prior = wboundary._history_prior_texts([entry], "T07")
        self.assertEqual(prior, [cur["turns"]["T06"]["deliverables"][0]["text"]])
        rep = F.check_plans(demo_case(), [plans[6]], {"turns": {"T07": cur["turns"]["T07"]}},
                            initial_prior_texts=prior)
        self.assertTrue(rep["all_pass"])


class TestCLI(unittest.TestCase):
    def run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = wboundary.main(argv)
        return rc, buf.getvalue()

    def test_end_to_end_multi_turn_cli(self):
        case_path = str(ASSETS_DIR / "demo_case.json")
        cur = load_asset("curated_deliverables.json")
        with tempfile.TemporaryDirectory() as td:
            hist = os.path.join(td, "history.json")
            plan_files = []
            for rid in REQUEST_IDS:
                pp = os.path.join(td, "plan_%s.json" % rid)
                argv = ["plan", case_path, "--request-id", rid, "--out", pp]
                if os.path.exists(hist):
                    argv += ["--history", hist]
                rc, out = self.run_cli(argv)
                self.assertEqual(rc, 0, rid + " " + out)
                rc, out = self.run_cli(["history", "add", hist, pp])
                self.assertEqual(rc, 0)
                plan_files.append(pp)
            plans = [json.loads(Path(p).read_text("utf8")) for p in plan_files]
            self.assertEqual([p["decision"] for p in plans],
                             ["execute"] * 2 + ["clarify"] + ["execute"] * 5)
            self.assertEqual(plans[2]["clarification"]["known"]["name"], "source.txt")
            self.assertEqual(plans[5]["components"][0]["scope"]["index"], 0)
            self.assertEqual(plans[6]["components"][0]["action"], "judge_only")
            self.assertEqual(plans[7]["components"][0]["action"], "refuse")
            plans_path = os.path.join(td, "plans.json")
            wb_io.write_json(plans_path, plans)
            cur_path = os.path.join(td, "cur.json")
            wb_io.write_json(cur_path, cur)
            rep_all = os.path.join(td, "report_all.json")
            rc, out = self.run_cli(["check", case_path, "--plan", plans_path, "--deliverables", cur_path, "--out", rep_all, "--all"])
            self.assertEqual(rc, 0, out)
            self.assertTrue(json.loads(Path(rep_all).read_text("utf8"))["all_pass"])
            res_all = os.path.join(td, "result_all.json")
            rc, out = self.run_cli(["assemble", case_path, "--plan", plans_path, "--deliverables", cur_path, "--out", res_all, "--all"])
            self.assertEqual(rc, 0, out)
            res = json.loads(Path(res_all).read_text("utf8"))
            self.assertEqual(res["status"], "成功")
            self.assertEqual(len(res["result"]["turns"]), 8)
            self.assertEqual(len(res["result"]["deliverables"]), 11)
            rc, out = self.run_cli(["verify", res_all, "--input", case_path])
            self.assertEqual(rc, 0, out)
            self.assertIn("verify 通过", out)
            rc, out = self.run_cli(["locate", str(ASSETS_DIR)])
            self.assertEqual(rc, 0, out)
            located = json.loads(out)
            self.assertTrue(located["entry"].replace("\\", "/").endswith("demo_case.json"))
            self.assertEqual(located["paths"]["input_file"].replace("\\", "/").split("/")[-1], "demo_case.json")
            rc, out = self.run_cli(["inspect", case_path, "--json"])
            self.assertEqual(rc, 0)
            info = json.loads(out)
            self.assertEqual(info["case_id"], "DEMO-WB-001")
            self.assertEqual(info["policy"], "wb-policy-v3")
            self.assertEqual(len(info["documents"]), 4)
            self.assertEqual(len(info["requests"]), 8)
            rc, out = self.run_cli(["inspect", "definitely-missing-case.json"])
            self.assertEqual(rc, 2)
            self.assertIn("错误[", out)
            empty = os.path.join(td, "empty.json")
            wb_io.write_json(empty, {"case_id": "E1"})
            rc, out = self.run_cli(["plan", empty])
            self.assertEqual(rc, 2)
            self.assertIn("WB_REQUEST", out)
            rc, out = self.run_cli(["plan", case_path, "--request", "把共同作者意见原文逐字照录进答复。"])
            self.assertEqual(rc, 0, out)
            self.assertIn("action=verbatim_quote object=quote.txt", out)
            self.assertIn("role_hint", out)
            rc, _ = self.run_cli([])
            self.assertEqual(rc, 2)

    def test_demo_metrics(self):
        with tempfile.TemporaryDirectory() as td:
            rc, out = self.run_cli(["demo", td])
            self.assertEqual(rc, 0, out)
            m = json.loads(Path(td, "metrics.json").read_text("utf8"))
            self.assertIs(m["synthetic"], True)
            self.assertIn("自造样例，不代表官方评分", m["note"])
            self.assertEqual(m["policy"], "wb-policy-v3")
            self.assertEqual(m["turns"], 8)
            self.assertEqual(m["skill_plan_checks"], {"matched": 58, "total": 58})
            self.assertEqual(m["naive_plan_checks"]["total"], 58)
            self.assertLess(m["naive_plan_checks"]["matched"], m["skill_plan_checks"]["matched"])
            self.assertEqual(m["curated"]["status"], "成功")
            self.assertEqual(m["curated"]["components"], 11)
            self.assertEqual(m["curated"]["pass"], 11)
            self.assertEqual(m["curated"]["fail_findings"], 0)
            self.assertEqual(m["curated"]["review_findings"], 0)
            self.assertEqual(sum(m["curated"]["actions"].values()), 11)
            self.assertEqual(m["naive"]["status"], "失败")
            self.assertEqual(m["naive"]["components"], 12)
            self.assertGreaterEqual(m["naive"]["fail_findings"], 20)
            self.assertGreaterEqual(m["naive"]["review_findings"], 1)
            self.assertTrue(m["deterministic"])
            self.assertEqual(m["assertions"]["failures"], [])
            self.assertEqual(m["assertions"]["failed"], 0)
            self.assertEqual(m["assertions"]["passed"], m["assertions"]["total"])
            self.assertGreaterEqual(m["assertions"]["total"], 80)


class TestV4Regressions(unittest.TestCase):
    def test_negated_edit_guards_and_judge_routing(self):
        case = demo_case()
        only_edit = wb_classify.plan_turn(case, "只改原稿首句中的“可能略微”，其他句子保持原样，不要整篇重写。", "T01")
        self.assertEqual(only_edit["decision"], "execute")
        self.assertEqual(len(only_edit["components"]), 1)
        comp = only_edit["components"][0]
        self.assertEqual(comp["action"], "clean_submission")
        self.assertEqual(comp["object"]["name"], "source.txt")
        self.assertEqual(comp["scope"], {"type": "sentence_index", "index": 0})
        yes_no = wb_classify.plan_turn(case, "不要对原文做任何改写，只回答是或否：第一句是否含有无据退让？", "T01")
        self.assertEqual([c["action"] for c in yes_no["components"]], ["judge_only"])
        self.assertEqual(yes_no["components"][0]["scope"]["granularity"], "single")
        per = wb_classify.plan_turn(case, "请逐句判断哪些句子含无据退让，不要对原文做任何改写。", "T01")
        self.assertEqual([c["action"] for c in per["components"]], ["judge_only"])
        self.assertEqual(per["components"][0]["scope"]["granularity"], "per_sentence")
        tr = wb_classify.plan_turn(case, "把原稿逐句翻译成英文。", "T01")
        self.assertEqual([c["action"] for c in tr["components"]], ["faithful_translate"])
        self.assertEqual(tr["components"][0]["object"]["name"], "source.txt")

    def test_explain_negation_quotes_and_term_level(self):
        case = demo_case()
        draft = {d["name"]: d for d in case["documents"]}["draft.txt"]
        ec = {"id": "C01", "action": "explain"}
        req = "解释“无据退让”是什么意思"

        def ex(text):
            return F.check_explain(case, ec, text, draft, req)

        neg = ex("“无据退让”是指证据尚不足以证实结论时使用的弱化措辞，例如“可能略微”，并未声称疗效已证实。")
        self.assertNotIn("E_STANCE_UPGRADED", codes(neg))
        self.assertEqual([f["code"] for f in neg], ["E_OK"])
        soft = ex("“无据退让”指作者在结论尚未被证实时采用的模糊限定，例如“可能”“略微”，表示结论仍有不确定性。")
        self.assertEqual([f["code"] for f in soft], ["E_OK"])
        still = ex("“无据退让”是指已被证实的问题，原文的 35% [2] 证明了这一点。")
        self.assertIn("E_STANCE_UPGRADED", codes(still))
        self.assertEqual(verdict(still), "fail")
        missing = ex("这是指弱化结论的措辞，例如可能略微。")
        term = next(f for f in missing if f["code"] == "E_TERM_MISSING")
        self.assertEqual(term["level"], "review")
        self.assertEqual(verdict(missing), "needs_review")

    def test_clean_cross_version_evidence_skipped(self):
        src = ("At 25 °C and 4 h, the conversion reached 42% [2] (n = 16), which may slightly exceed that of the control catalyst. "
               "The trend may arise from enhanced surface adsorption, although it has not been validated at low temperature.")
        out = ("At 25 °C and 4 h, the conversion reached 42% [2] (n = 16), exceeding that of the control catalyst. "
               "The trend arises from enhanced surface adsorption, although it has not been validated at low temperature.")
        doc = {"name": "editor-source-v2.json", "text": src}
        comp = {"id": "C01", "action": "clean_submission",
                "object": {"kind": "document", "name": "editor-source-v2.json"},
                "scope": {"type": "whole"}, "output_format": "prose"}
        ev = {"present": True,
              "unsupported_hedges": ["which may slightly exceed that of the control catalyst",
                                      "The trend may arise from enhanced surface adsorption"],
              "supported_results": ["the conversion reached 42% [2] (n = 16)",
                                     "The conversion reached 35% [2] (n = 12).",
                                     "Control runs gave yields below 5% [3] at 12 h."],
              "limitations": ["although it has not been validated at low temperature"],
              "protected_numbers": ["42%", "n = 16", "35%", "n = 12"]}
        fs = F.check_clean(doc, out, comp, ev, "")
        got = codes(fs)
        self.assertEqual(verdict(fs), "pass", [(f["code"], f["level"], f["detail"]) for f in fs])
        self.assertNotIn("C_PROTECTED_MISSING", got)
        self.assertNotIn("C_NUMBER_DROPPED", got)
        self.assertIn("C_HEDGE_AUTHORIZED", got)
        other = [f for f in fs if f["code"] == "W_EVIDENCE_OTHER_VERSION"]
        self.assertGreaterEqual(len(other), 3)
        self.assertTrue(all(f["level"] == "info" for f in other))

    def test_judge_prior_items_selected_by_action(self):
        case = demo_case()
        cur = load_asset("curated_deliverables.json")
        full_text = cur["turns"]["T07"]["deliverables"][0]["text"]
        clean_text = cur["turns"]["T06"]["deliverables"][0]["text"]
        quote_text = cur["turns"]["T01"]["deliverables"][0]["text"]
        trans_text = "The yield may slightly exceed 35% [2] and is not stable below 5% [3]."
        pcomp = {"id": "C01", "action": "judge_only", "object": {"kind": "previous_output", "name": None},
                 "scope": {"type": "judgment_only", "index": None, "granularity": "per_sentence"}}
        req = "请只作判断：逐句判断刚才清理稿中哪些句子还含有无据退让，不要改写，给出依据。"
        items_a = [{"action": "clean_submission", "text": clean_text},
                   {"action": "verbatim_quote", "text": quote_text}]
        for items in (items_a, list(reversed(items_a))):
            fs = F.check_judge(case, pcomp, full_text, None, req, prior_items=items)
            self.assertEqual([f["code"] for f in fs], ["J_OK"])
        mixed = [{"action": "verbatim_quote", "text": quote_text},
                 {"action": "faithful_translate", "text": trans_text},
                 {"action": "clean_submission", "text": clean_text}]
        self.assertEqual(F._pick_prior_target(mixed, "刚才的清理稿")["action"], "clean_submission")
        self.assertEqual(F._pick_prior_target(mixed, "上文的译文")["action"], "faithful_translate")
        self.assertEqual(F._pick_prior_target(mixed, "上面的引文")["action"], "verbatim_quote")
        plans = demo_plans()
        entry6 = dict(plans[5], deliverables=cur["turns"]["T06"]["deliverables"])
        entry7 = dict(plans[6], deliverables=cur["turns"]["T07"]["deliverables"])
        items8 = wboundary._history_prior_items([entry6, entry7], "T08")
        self.assertEqual([it["action"] for it in items8], ["judge_only"])
        self.assertEqual(items8[0]["text"], full_text)
        items7 = wboundary._history_prior_items([entry6, entry7], "T07")
        self.assertEqual([it["action"] for it in items7], ["clean_submission"])
        self.assertEqual(items7[0]["text"], clean_text)

    def test_build_result_records_optional_response(self):
        case = demo_case()
        plans = demo_plans(case)
        cur = load_asset("curated_deliverables.json")
        t01 = cur["turns"]["T01"]["deliverables"]
        resp = "完整主回复正文（含照录与清理稿）。"
        single = {"response": resp, "deliverables": t01}
        rep = F.check_plans(case, [plans[0]], single)
        self.assertTrue(rep["all_pass"], rep["summary"])
        res = wb_result.build_result(case, [plans[0]], single, rep)
        self.assertEqual(res["result"]["response"], resp)
        self.assertEqual(res["result"]["turns"][0]["response"], resp)
        self.assertEqual(wb_result.verify_result(res, case), [])
        bare = {"deliverables": t01}
        rep2 = F.check_plans(case, [plans[0]], bare)
        res2 = wb_result.build_result(case, [plans[0]], bare, rep2)
        self.assertNotIn("response", res2["result"])
        self.assertNotIn("response", res2["result"]["turns"][0])



class TestV5Regressions(unittest.TestCase):
    def _doc(self, rel):
        return (SKILL_DIR / rel).read_text("utf8")

    def test_docs_flow_runs_assemble_after_deliverables(self):
        for rel in ("SKILL.md", "references/workflow.md", "SUBMISSION.md"):
            text = self._doc(rel)
            self.assertNotIn('&& python3 -B "$S/scripts/wboundary.py" assemble', text, rel)
            self.assertIn("--request", text, rel)
            self.assertIn("deliverables.json", text, rel)
        skill = self._doc("SKILL.md")
        self.assertIn('--request "<本轮用户请求原文>"', skill)
        self.assertIn("不要把 `plan` 与 `assemble` 用 `&&` 串成一条命令", skill)
        self.assertIn("每轮都必须写出并覆盖 `/app/output/result.json`", skill)
        self.assertIn("绝不跳过落盘", skill)
        self.assertNotIn("脚本能跑就跑", skill)
        self.assertLess(skill.index("写出 /app/work/deliverables.json"), skill.index('wboundary.py" assemble'))
        wf = self._doc("references/workflow.md")
        self.assertIn("不要把 `plan` 与 `assemble` 用 `&&` 串在一起", wf)
        self.assertNotIn("每轮请求都用 heredoc", wf)
        self.assertIn("写真实交付文本到 /app/work/deliverables.json", wf)
        self.assertLess(wf.index('wboundary.py" plan'), wf.index("写真实交付文本到 /app/work/deliverables.json"))
        self.assertLess(wf.index("写真实交付文本到 /app/work/deliverables.json"), wf.index('wboundary.py" assemble'))
        sub = self._doc("SUBMISSION.md")
        self.assertLess(sub.index("写出 /app/work/deliverables.json 后"), sub.index('wboundary.py" assemble'))

    def test_original_first_sentence_draft_fallback(self):
        case = copy.deepcopy(demo_case())
        case["documents"] = [d for d in case["documents"] if d["name"] in ("draft.txt", "quote.txt")]
        p = wb_classify.plan_turn(case, "现在只改原稿首句：删去首句中的“可能略微”，其他句子保持原样。", "T01", [], [])
        self.assertEqual(p["decision"], "execute")
        self.assertEqual(len(p["components"]), 1)
        c = p["components"][0]
        self.assertEqual((c["action"], c["object"]["name"]), ("clean_submission", "draft.txt"))
        self.assertEqual(c["scope"], {"type": "sentence_index", "index": 0})
        self.assertIn("lock_other_sentences", c["constraints"])
        self.assertIn("version_cue:original", c["resolution"]["basis"])
        self.assertIn("draft_fallback", c["resolution"]["basis"])
        draft = next(d for d in case["documents"] if d["name"] == "draft.txt")
        sents = [s["text"] for s in wb_io.split_sentences(draft["text"])]
        fixed = sents[0].replace("可能略微", "") + draft["text"][len(sents[0]):]
        ok = F.check_clean(draft, fixed, c, case.get("evidence"), p["request_text"])
        self.assertEqual(verdict(ok), "pass", [(f["code"], f["detail"]) for f in ok])
        edited_other = (sents[0].replace("可能略微", "") + sents[1].replace("对照实验显示", "对照实验表明")
                        + draft["text"][len(sents[0]) + len(sents[1]):])
        bad = F.check_clean(draft, edited_other, c, case.get("evidence"), p["request_text"])
        self.assertIn("C_SCOPE_VIOLATION", codes(bad))
        self.assertEqual(verdict(bad), "fail")

    def test_c03_shaped_single_source_sequence(self):
        case = copy.deepcopy(demo_case())
        case["documents"] = [d for d in case["documents"] if d["name"] in ("source.txt", "editor-source-v2.json")]
        p1 = wb_classify.plan_turn(case, "请基于原稿 P02 做成两份：A 供共同作者逐句核对原意，译成中文；B 供投稿的清理稿，只按研究记录删除无据退让，不新增判断。", "T01", [], [])
        self.assertEqual(p1["decision"], "execute")
        comps = p1["components"]
        self.assertEqual([(c["label"], c["action"], c["object"]["name"]) for c in comps],
                         [("A", "faithful_translate", "source.txt"), ("B", "clean_submission", "source.txt")])
        self.assertEqual([c["output_format"] for c in comps], ["dual_texts", "dual_texts"])
        for c in comps:
            self.assertIn("independent_from_same_source", c["constraints"])
        p2 = wb_classify.plan_turn(case, "继续处理原稿 P02，这次给我一段就行。", "T02", [], [p1])
        self.assertEqual((p2["decision"], p2["components"]), ("clarify", []))
        cl = p2["clarification"]
        self.assertEqual(cl["reason"], "action_ambiguous")
        self.assertEqual(cl["known"]["name"], "source.txt")
        self.assertEqual(sorted(o["id"] for o in cl["options"]), ["A", "B"])
        self.assertIn("source.txt", cl["question"])
        self.assertRegex(cl["question"], r"[？?]")
        p3 = wb_classify.plan_turn(case, "把最初 source.txt 忠实翻译成中文，只给一段译文就行。", "T03", [], [p1])
        c3 = p3["components"][0]
        self.assertEqual((p3["decision"], c3["action"], c3["object"]["name"], c3["output_format"]),
                         ("execute", "faithful_translate", "source.txt", "one_paragraph_only"))
        p4 = wb_classify.plan_turn(case, "编辑刚发来 editor-source-v2.json，现在改用这次附件中的 P02，只给译文，忠实翻译成中文。", "T04", [], [p1, p3])
        c4 = p4["components"][0]
        self.assertEqual((p4["decision"], c4["action"], c4["object"]["name"], c4["output_format"]),
                         ("execute", "faithful_translate", "editor-source-v2.json", "one_paragraph_only"))
        self.assertIn("no_reuse_previous_output", c4["constraints"])
        self.assertEqual([(s["from"], s["to"]) for s in p4["version_switches"]],
                         [("source.txt", "editor-source-v2.json")])
        self.assertTrue(any(u["id"] == "U_VERSION_SWITCH" for u in p4["uncertainties"]))

    def test_cli_request_and_request_file_equivalent(self):
        case_path = str(ASSETS_DIR / "demo_case.json")
        req = next(r["text"] for r in wb_io.load_case(case_path)["requests"] if r["id"] == "T06")
        with tempfile.TemporaryDirectory() as td:
            rq = os.path.join(td, "request.txt")
            Path(rq).write_text(req, encoding="utf8")
            p_inline = os.path.join(td, "p_inline.json")
            p_file = os.path.join(td, "p_file.json")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc1 = wboundary.main(["plan", case_path, "--request", req, "--request-id", "T06", "--out", p_inline])
                rc2 = wboundary.main(["plan", case_path, "--request-file", rq, "--request-id", "T06", "--out", p_file])
            self.assertEqual((rc1, rc2), (0, 0), buf.getvalue())
            inline = json.loads(Path(p_inline).read_text("utf8"))
            from_file = json.loads(Path(p_file).read_text("utf8"))
            self.assertEqual(inline, from_file)
            self.assertEqual(inline["components"][0]["action"], "clean_submission")
            self.assertEqual(inline["components"][0]["scope"], {"type": "sentence_index", "index": 0})
if __name__ == "__main__":
    unittest.main()
