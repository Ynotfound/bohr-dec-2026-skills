"""Tests for the writing-boundary skill (synthetic fixtures only).

Run from the repository root:
    python -B -X utf8 -m unittest discover -s tests -p test_writing_boundary_skill.py -v
"""
import io
import json
import os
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
        for kw in ("verbatim", "faithful", "clarification"):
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

    def test_hygiene_and_synthetic_assets(self):
        files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file())
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        total = 0
        banned_ext = {".pyc", ".pyo", ".jsonl", ".zip", ".png", ".jpg", ".jpeg", ".pdf", ".docx", ".pptx", ".xlsx"}
        for p in files:
            rel = p.relative_to(SKILL_DIR)
            self.assertNotIn("__pycache__", rel.parts)
            self.assertNotIn(p.suffix.lower(), banned_ext)
            data = p.read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), str(rel))
            data.decode("utf8")
            self.assertLessEqual(len(data), 500 * 1024)
            total += len(data)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        raw = load_asset("demo_case.json")
        self.assertIs(raw.get("synthetic"), True)
        joined = json.dumps(raw, ensure_ascii=False)
        self.assertTrue("虚构" in joined or "合成" in joined or "自造" in joined)


class TestIO(unittest.TestCase):
    def test_load_demo_case(self):
        case = demo_case()
        self.assertEqual(case["case_id"], "DEMO-WB-001")
        self.assertEqual([r["id"] for r in case["requests"]], ["T01", "T02", "T03", "T04"])
        docs = {d["name"]: d for d in case["documents"]}
        for n in ("quote.txt", "draft.txt", "source.txt", "editor-source-v2.json"):
            self.assertIn(n, docs)
        self.assertEqual(docs["editor-source-v2.json"]["family"], docs["source.txt"]["family"])
        self.assertNotEqual(docs["editor-source-v2.json"]["sha256"], docs["source.txt"]["sha256"])
        self.assertEqual(docs["editor-source-v2.json"]["doc_id"], "P02")
        self.assertTrue(case["evidence"]["unsupported_hedges"])

    def test_bad_inputs_and_inline_materials(self):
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

    def test_split_sentences_and_write_json(self):
        zh = wb_io.split_sentences("温度保持 25 °C. 随后升温到 30 °C.")
        self.assertEqual([s["text"] for s in zh], ["温度保持 25 °C.", "随后升温到 30 °C."])
        self.assertEqual(len(wb_io.split_sentences("We used 3.5 mg of sample. Yield was 35% [2] (n = 12).")), 2)
        self.assertEqual(len(wb_io.split_sentences("第一句。第二句！第三句？")), 3)
        self.assertEqual(wb_io.split_sentences(""), [])
        self.assertEqual(wb_io.normalise_ws(" a  b\n c "), "a b c")
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "out.json")
            wb_io.write_json(p, {"b": 1, "a": "中文"})
            raw = Path(p).read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(json.loads(raw.decode("utf8")), {"b": 1, "a": "中文"})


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
        self.assertEqual([c["object"]["name"] for c in p["components"]], ["source.txt", "source.txt"])
        self.assertEqual([c["output_format"] for c in p["components"]], ["dual_texts", "dual_texts"])
        self.assertEqual(p["components"][0]["scope"], {"type": "whole", "index": None})

    def test_t03_clarify_and_t04_version_switch(self):
        case = demo_case()
        docs = {d["name"]: d for d in case["documents"]}
        plans = demo_plans(case)
        p3 = plans[2]
        self.assertEqual(p3["decision"], "clarify")
        self.assertEqual(p3["components"], [])
        cl = p3["clarification"]
        self.assertTrue(cl["reason"])
        self.assertGreaterEqual(len(cl["options"]), 2)
        self.assertIn("？", cl["question"])
        self.assertEqual(cl["known"]["name"], "source.txt")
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

    def test_guards_and_determinism(self):
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("不要改写原文，只判断是否需要清理")], ["judge_only"])
        self.assertEqual(wb_classify.detect_clause_actions("其余句子保持原样"), [])
        self.assertEqual(wb_classify.detect_clause_actions("给出清理稿"), [])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("判断两类材料的强度是否可信")], ["judge_only"])
        self.assertEqual([a[0] for a in wb_classify.detect_clause_actions("解释“边界识别”是什么意思")], ["explain"])
        self.assertEqual(wb_classify.quoted_terms("解释“边界识别”是什么意思"), ["边界识别"])
        case = demo_case()
        a = wb_classify.plan_sequence(case)
        b = wb_classify.plan_sequence(case)
        self.assertEqual(wb_classify.format_plan(a[0]), wb_classify.format_plan(b[0]))
        self.assertEqual(a[1]["context"]["prior_requests"], 1)
        self.assertEqual(a[3]["context"]["prior_requests"], 3)
        self.assertTrue(a[2]["context"]["candidates"])


SRC_EN = "The yield may slightly exceed 35% [2] and is not stable below 5%."
ZH_GOOD = "产率可能略微超过 35% [2]，且在 5% 以下并不稳定。"


def cf(tgt, req="译成中文", fmt="prose", src=SRC_EN):
    doc = {"name": "s.txt", "text": src}
    return [(f["code"], f["level"]) for f in F.check_faithful(doc, tgt, {"output_format": fmt}, req)]


class TestFidelityChecks(unittest.TestCase):
    def test_verbatim(self):
        case = demo_case()
        doc = {d["name"]: d for d in case["documents"]}["quote.txt"]
        self.assertEqual(codes(F.check_verbatim(doc, doc["text"])), ["Q_VERBATIM_OK"])
        missing = F.check_verbatim(doc, "建议改一下摘要里的措辞。")
        self.assertEqual(verdict(missing), "fail")
        self.assertIn("Q_VERBATIM_MISSING", codes(missing))
        self.assertIn("A_EMPTY_TEXT", codes(F.check_verbatim(doc, "   ")))
        ws = F.check_verbatim({"name": "w.txt", "text": "甲 乙 丙"}, "前缀  甲   乙  丙")
        self.assertEqual((ws[0]["code"], ws[0]["level"]), ("Q_VERBATIM_WHITESPACE", "review"))

    def test_faithful_hedge_and_negation(self):
        self.assertEqual(cf(ZH_GOOD), [("T_OK", "info")])
        self.assertIn(("T_HEDGE_MISSING", "fail"), cf("产率超过 35% [2]，且在 5% 以下并不稳定。"))
        self.assertIn(("T_HEDGE_REDUCED", "review"), cf("产率可能超过 35% [2]，且在 5% 以下并不稳定。"))
        self.assertIn(("T_HEDGE_ADDED", "review"), cf("产率可能略微大概超过 35% [2]，且在 5% 以下并不稳定。"))
        self.assertIn(("T_NEGATION_MISSING", "fail"), cf("产率可能略微超过 35% [2]，且在 5% 以下稳定。"))
        self.assertIn(("T_NEGATION_ADDED", "review"),
                      cf("产率可能略微超过 35% [2]，但未达到目标。", src="The yield may slightly exceed 35% [2]."))

    def test_faithful_numbers_citations_language(self):
        self.assertIn(("T_NUMBER_MISSING", "fail"), cf("产率可能略微超过 35% [2]，且在以下并不稳定。"))
        self.assertIn(("T_NUMBER_ADDED", "review"), cf("产率可能略微超过 35% [2] 和 99%，且在 5% 以下并不稳定。"))
        self.assertIn(("T_CITATION_MISSING", "fail"), cf("产率可能略微超过 35%，且在 5% 以下并不稳定。"))
        self.assertIn(("T_UNTRANSLATED", "fail"), cf(ZH_GOOD, req="译成英文"))
        self.assertIn(("X_EXTRA_TEXT", "fail"), cf("译文：" + ZH_GOOD, fmt="one_paragraph_only"))
        self.assertIn(("T_LENGTH_RATIO", "review"), cf("可能"))
        two = cf("产率可能略微超过 35% [2]。", src="The yield may slightly exceed 35% [2] at 25 °C. It is not stable below 5%.")
        self.assertIn(("T_SENTENCE_MISSING", "fail"), two)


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

    def clean(self, text, comp=None, evidence=None):
        return F.check_clean(self.docs["source.txt"], text, comp or self.clean_comp,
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

    def test_judge_only(self):
        comp = {"id": "C01", "action": "judge_only", "object": {"kind": "document", "name": "source.txt"}}
        src = self.docs["source.txt"]
        self.assertIn("J_OK", codes(F.check_judge(self.case, comp, "建议保留该句的退让，因为证据只显示 35% [2] 的差异。", src, "")))
        self.assertIn("J_NO_VERDICT", codes(F.check_judge(self.case, comp, "这里说的是 35% [2]。", src, "")))
        self.assertIn("J_NO_ANCHOR", codes(F.check_judge(self.case, comp, "建议不要清理这一句。", src, "")))
        self.assertIn("J_UNAUTHORIZED_REWRITE", codes(F.check_judge(
            self.case, comp, "建议保留。改稿如下：The conversion reached 35% [2].", src, "")))

    def test_explain_and_clarify(self):
        ec = {"id": "C01", "action": "explain"}
        req = "解释“无据退让”是什么意思"
        draft = self.docs["draft.txt"]
        self.assertIn("E_OK", codes(F.check_explain(self.case, ec, "“无据退让”是指没有研究记录支持、却弱化结论的措辞，例如原文中的“可能略微”这类表达。", draft, req)))
        self.assertIn("E_TERM_MISSING", codes(F.check_explain(self.case, ec, "这是指弱化结论的措辞，例如可能略微。", draft, req)))
        self.assertIn("E_STANCE_UPGRADED", codes(F.check_explain(self.case, ec, "“无据退让”是指已被证实的问题，原文的 35% [2] 证明了这一点。", draft, req)))
        self.assertIn("E_NO_EXPLANATION", codes(F.check_explain(self.case, ec, "“无据退让” 可能略微 35% [2]。", draft, req)))
        cc = {"id": "CLARIFY", "action": "clarify"}
        cur = load_asset("curated_deliverables.json")
        ctext = cur["turns"]["T03"]["deliverables"][0]["text"]
        self.assertEqual(codes(F.check_clarify(self.case, cc, ctext, "")), ["K_OK"])
        bad = codes(F.check_clarify(self.case, cc, "请确认一下要哪一种处理。", ""))
        self.assertIn("K_NO_QUESTION", bad)
        self.assertIn("K_NO_OPTIONS", bad)
        guess = codes(F.check_clarify(self.case, cc, "请确认？A）翻译 B）清理。" + self.docs["source.txt"]["text"], ""))
        self.assertIn("K_GUESSED_DRAFT", guess)


class TestPlanChecks(unittest.TestCase):
    def setUp(self):
        self.case = demo_case()
        self.plans = demo_plans(self.case)
        self.cur = load_asset("curated_deliverables.json")
        self.naive = load_asset("naive_deliverables.json")

    def test_curated_all_pass_and_naive_failures(self):
        rep = F.check_plans(self.case, self.plans, self.cur)
        self.assertTrue(rep["all_pass"])
        self.assertEqual(rep["summary"]["components"], 6)
        self.assertEqual(rep["summary"]["pass"], 6)
        self.assertEqual(rep["summary"]["fail"], 0)
        self.assertEqual(rep["summary"]["review_findings"], 0)
        bad = F.check_plans(self.case, self.plans, self.naive)
        self.assertFalse(bad["all_pass"])
        s = bad["summary"]
        self.assertGreaterEqual(s["fail_findings"], 3)
        self.assertGreaterEqual(s["fail"], 3)
        for code in ("A_EXTRA_DELIVERABLE", "A_MISSING_DELIVERABLE", "V_WRONG_SOURCE_ANCHOR"):
            self.assertIn(code, s["codes"])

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

    def test_action_and_version_mismatch(self):
        p4 = self.plans[3]
        d = list(self.cur["turns"]["T04"]["deliverables"])[0]
        wrong_action = dict(d, action="clean_submission")
        rep = F.check_plans(self.case, [p4], {"turns": {"T04": {"deliverables": [wrong_action]}}})
        self.assertIn("A_ACTION_MISMATCH", rep["summary"]["codes"])
        wrong_source = dict(d, source="source.txt")
        rep2 = F.check_plans(self.case, [p4], {"turns": {"T04": {"deliverables": [wrong_source]}}})
        self.assertIn("V_VERSION_MISMATCH", rep2["summary"]["codes"])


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
        self.assertEqual(res["result"]["summary"]["components"], 6)
        self.assertEqual(res["result"]["request_id"], "T01,T02,T03,T04")
        self.assertEqual(len(res["result"]["turns"]), 4)
        self.assertEqual(len(res["result"]["deliverables"]), 6)
        self.assertEqual(wb_result.verify_result(res, self.case), [])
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
        import copy
        case = copy.deepcopy(self.case)
        case["output_contract"] = {"required_fields": ["case_id", "result.missing.path"]}
        case["required_fields"] = []
        res3 = wb_result.build_result(case, self.plans, self.cur, self.rep)
        probs = [c for c, _ in wb_result.verify_result(res3, case)]
        self.assertIn("WB_CONTRACT_FIELD", probs)


class TestCLI(unittest.TestCase):
    def run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = wboundary.main(argv)
        return rc, buf.getvalue()

    def test_end_to_end_cli_and_errors(self):
        case_path = str(ASSETS_DIR / "demo_case.json")
        cur = load_asset("curated_deliverables.json")
        with tempfile.TemporaryDirectory() as td:
            plan_path = os.path.join(td, "plan_t04.json")
            rc, out = self.run_cli(["plan", case_path, "--out", plan_path])
            self.assertEqual(rc, 0)
            plan = json.loads(Path(plan_path).read_text("utf8"))
            self.assertEqual(plan["request_id"], "T04")
            self.assertEqual(plan["components"][0]["object"]["name"], "editor-source-v2.json")
            deliv_path = os.path.join(td, "deliv_t04.json")
            wb_io.write_json(deliv_path, {"deliverables": cur["turns"]["T04"]["deliverables"]})
            rep_path = os.path.join(td, "report_t04.json")
            rc, _ = self.run_cli(["check", case_path, "--plan", plan_path, "--deliverables", deliv_path, "--out", rep_path])
            self.assertEqual(rc, 0)
            res_path = os.path.join(td, "result_t04.json")
            rc, _ = self.run_cli(["assemble", case_path, "--plan", plan_path, "--deliverables", deliv_path, "--out", res_path])
            self.assertEqual(rc, 0)
            rc, out = self.run_cli(["verify", res_path, "--input", case_path])
            self.assertEqual(rc, 0)
            self.assertIn("verify 通过", out)
            self.assertEqual(json.loads(Path(res_path).read_text("utf8"))["status"], "成功")
            plans_path = os.path.join(td, "plans.json")
            wb_io.write_json(plans_path, demo_plans())
            cur_path = os.path.join(td, "cur.json")
            wb_io.write_json(cur_path, cur)
            rep_all = os.path.join(td, "report_all.json")
            rc, _ = self.run_cli(["check", case_path, "--plan", plans_path, "--deliverables", cur_path, "--out", rep_all, "--all"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(Path(rep_all).read_text("utf8"))["all_pass"])
            res_all = os.path.join(td, "result_all.json")
            rc, _ = self.run_cli(["assemble", case_path, "--plan", plans_path, "--deliverables", cur_path, "--out", res_all, "--all"])
            self.assertEqual(rc, 0)
            rc, out = self.run_cli(["inspect", case_path, "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out)["case_id"], "DEMO-WB-001")
            rc, out = self.run_cli(["inspect", "definitely-missing-case.json"])
            self.assertEqual(rc, 2)
            self.assertIn("错误[", out)
            empty = os.path.join(td, "empty.json")
            wb_io.write_json(empty, {"case_id": "E1"})
            rc, out = self.run_cli(["plan", empty])
            self.assertEqual(rc, 2)
            self.assertIn("WB_REQUEST", out)
            rc, _ = self.run_cli([])
            self.assertEqual(rc, 2)

    def test_demo_metrics(self):
        with tempfile.TemporaryDirectory() as td:
            rc, out = self.run_cli(["demo", td])
            self.assertEqual(rc, 0)
            m = json.loads(Path(td, "metrics.json").read_text("utf8"))
            self.assertIs(m["synthetic"], True)
            self.assertEqual(m["skill_plan_checks"], {"matched": 29, "total": 29})
            self.assertEqual(m["naive_plan_checks"]["total"], 29)
            self.assertLess(m["naive_plan_checks"]["matched"], m["skill_plan_checks"]["matched"])
            self.assertEqual(m["curated"]["status"], "成功")
            self.assertEqual(m["curated"]["fail_findings"], 0)
            self.assertEqual(m["naive"]["status"], "失败")
            self.assertGreaterEqual(m["naive"]["fail_findings"], 3)
            self.assertGreaterEqual(m["naive"]["review_findings"], 1)
            self.assertTrue(m["deterministic"])
            self.assertEqual(m["assertions"]["failures"], [])


if __name__ == "__main__":
    unittest.main()
