"""Tests for the writing-rewrite skill (synthetic samples only, offline deterministic)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills" / "writing-rewrite"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
CLI = SCRIPTS / "rewrite.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import rewrite as rw_cli  # noqa: E402
import rw_io  # noqa: E402
import rw_tells  # noqa: E402
import rw_protect  # noqa: E402
import rw_rewrite  # noqa: E402
import rw_verify  # noqa: E402
import rw_result  # noqa: E402
import rw_diff  # noqa: E402


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def run_cli(*args, cwd=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(CLI), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", env=env, cwd=cwd,
    )


def codes(items):
    return [x["code"] for x in items]


def make_docx(path, paragraphs, shade_fill=None):
    """paragraphs: list of list of (text, marked_bool); shade_fill marks runs with w:shd instead of w:highlight."""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    def esc(text):
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    body = []
    for runs in paragraphs:
        parts = []
        for text, hl in runs:
            if hl and shade_fill:
                rpr = '<w:rPr><w:shd w:val="clear" w:color="auto" w:fill="%s"/></w:rPr>' % shade_fill
            elif hl:
                rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>'
            else:
                rpr = ""
            parts.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, esc(text)))
        body.append("<w:p>%s</w:p>" % "".join(parts))
    doc = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (ns, "".join(body))
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>',
        )
        zf.writestr("word/document.xml", doc)


class BaseCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = rw_io.load_policy(ASSETS / "policy.json")
        cls.case_zh = rw_io.load_case(ASSETS / "demo_case_zh.json")
        cls.case_en = rw_io.load_case(ASSETS / "demo_case_en.json")
        cls.drafts_zh = rw_io.load_drafts(ASSETS / "demo_drafts.json", cls.case_zh["case_id"])
        cls.drafts_en = rw_io.load_drafts(ASSETS / "demo_drafts.json", cls.case_en["case_id"])
        cls.flawed_zh = rw_io.load_drafts(ASSETS / "demo_drafts_flawed.json", cls.case_zh["case_id"])
        cls.zh = {t["id"]: t["paragraph"] for t in cls.case_zh["targets"]}
        cls.en = {t["id"]: t["paragraph"] for t in cls.case_en["targets"]}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="rwtest_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def vzh(self, original, rewrite, note="", locked=None, target_id="E01", lang="zh", highlights=None):
        return rw_verify.verify_target(
            original, rewrite, note=note, policy=self.policy, lang=lang,
            locked=locked, target_id=target_id, highlights=highlights,
        )

    def ven(self, original, rewrite, note="", locked=None, target_id="E01", highlights=None):
        return rw_verify.verify_target(
            original, rewrite, note=note, policy=self.policy, lang="en",
            locked=locked, target_id=target_id, highlights=highlights,
        )


class TestLoading(BaseCase):
    def test_json_aliases_are_normalised(self):
        src = self.tmp / "alias.json"
        write_json(src, {
            "id": "CASE-ALIAS",
            "title": "alias sample",
            "items": [{
                "target_id": "E01",
                "text": "值得注意的是，本方法显著提高了回收率。",
                "highlight": ["值得注意的是"],
                "edit_note": "remove boilerplate",
            }],
            "readonly": [{"ref": "L01", "text": "本试验于 2025 年开展。"}],
        })
        case = rw_io.load_case(src)
        self.assertEqual(case["case_id"], "CASE-ALIAS")
        self.assertEqual(len(case["targets"]), 1)
        t = case["targets"][0]
        self.assertEqual(t["id"], "E01")
        self.assertIn("回收率", t["paragraph"])
        self.assertEqual(t["highlights"], ["值得注意的是"])
        self.assertEqual(t["note"], "remove boilerplate")
        self.assertEqual(len(case["locked_paragraphs"]), 1)
        self.assertIn("2025", case["locked_paragraphs"][0]["text"])

    def test_json_error_codes(self):
        with self.assertRaises(rw_io.CaseError) as cm:
            rw_io.load_case(self.tmp / "nope.json")
        self.assertEqual(cm.exception.code, "E_FILE")

        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        with self.assertRaises(rw_io.CaseError) as cm:
            rw_io.load_case(bad)
        self.assertEqual(cm.exception.code, "E_JSON")

        cases = [
            ({"targets": [{"id": "E01", "paragraph": "x"}]}, "E_INPUT"),
            ({"case_id": "C1", "targets": []}, "E_INPUT"),
            ({"case_id": "C1", "targets": [{"id": "X1", "paragraph": "x"}]}, "E_TARGET"),
            ({"case_id": "C1", "targets": [{"id": "E01"}]}, "E_TARGET"),
            ({"case_id": "C1", "targets": [
                {"id": "E01", "paragraph": "a"}, {"id": "E01", "paragraph": "b"}]}, "E_DUPLICATE"),
        ]
        for idx, (payload, code) in enumerate(cases):
            path = self.tmp / ("case_%d.json" % idx)
            write_json(path, payload)
            with self.assertRaises(rw_io.CaseError) as cm:
                rw_io.load_case(path)
            self.assertEqual(cm.exception.code, code, msg=str(payload)[:80])

        odd = self.tmp / "case.xyz"
        odd.write_text("x", encoding="utf-8")
        with self.assertRaises(rw_io.CaseError) as cm:
            rw_io.load_case(odd)
        self.assertEqual(cm.exception.code, "E_FORMAT")

    def test_id_gap_produces_warning_not_error(self):
        path = self.tmp / "gap.json"
        write_json(path, {"case_id": "GAP-1", "targets": [
            {"id": "E01", "paragraph": "第一段内容。"},
            {"id": "E03", "paragraph": "第三段内容。"},
        ]})
        case = rw_io.load_case(path)
        self.assertEqual([t["id"] for t in case["targets"]], ["E01", "E03"])
        self.assertTrue(case["warnings"], "expected a numbering warning")

    def test_text_markers_and_locked_blocks(self):
        path = self.tmp / "notes.md"
        path.write_text(
            "case_id: TXT-01\n\n"
            "[E01] 值得注意的是，本方法<mark>显著提高</mark>了回收率。\n\n"
            "==一般来说==，未编号的背景段落应视为锁定上下文。\n",
            encoding="utf-8",
        )
        case = rw_io.load_case(path)
        self.assertEqual(case["case_id"], "TXT-01")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01"])
        t = case["targets"][0]
        self.assertIn("显著提高", t["highlights"])
        self.assertNotIn("<mark>", t["paragraph"])
        self.assertTrue(case["locked_paragraphs"])
        self.assertIn("锁定上下文", case["locked_paragraphs"][0]["text"])

    def test_docx_yellow_highlight_and_locked_paragraph(self):
        path = self.tmp / "sample.docx"
        make_docx(path, [
            [("E01 ", False), ("值得注意的是", True), ("，出水总磷由 0.45 mg/L 降至 0.18 mg/L。", False)],
            [("本试验于 2025 年开展，为未编号的锁定背景。", False)],
        ])
        case = rw_io.load_case(path)
        self.assertEqual(len(case["targets"]), 1)
        t = case["targets"][0]
        self.assertEqual(t["id"], "E01")
        self.assertIn("值得注意的是", t["highlights"])
        self.assertIn("0.45 mg/L", t["paragraph"])
        self.assertEqual(len(case["locked_paragraphs"]), 1)
        self.assertIn("锁定背景", case["locked_paragraphs"][0]["text"])

        broken = self.tmp / "broken.docx"
        with zipfile.ZipFile(broken, "w") as zf:
            zf.writestr("hello.txt", "not a docx")
        with self.assertRaises(rw_io.CaseError) as cm:
            rw_io.load_case(broken)
        self.assertEqual(cm.exception.code, "E_DOCX")


class TestTells(BaseCase):
    def test_zh_tell_catalog_and_score(self):
        text = "值得注意的是，随着人工湿地除磷研究的快速发展，本方法具有重要的现实意义。"
        a = rw_tells.analyze(text, "zh")
        self.assertEqual(a["hit_count"], len(a["hits"]))
        self.assertGreater(a["score"], 0.0)
        self.assertLessEqual(a["score"], 100.0)
        rules = {h["rule"] for h in a["hits"]}
        self.assertIn("zh_worth_noting", rules)
        self.assertTrue(rules & {"zh_background", "zh_significance"}, rules)
        for h in a["hits"]:
            for key in ("rule", "category", "weight", "deletable", "start", "end"):
                self.assertIn(key, h)
        self.assertEqual(a, rw_tells.analyze(text, "zh"))
        clean = rw_tells.analyze("出水总磷浓度由 0.45 mg/L 降至 0.18 mg/L。", "zh")
        self.assertEqual(clean["score"], 0.0)
        self.assertEqual(clean["hits"], [])

    def test_en_tell_catalog(self):
        r1 = {h["rule"] for h in rw_tells.analyze("It is worth noting that the sample is small.", "en")["hits"]}
        self.assertIn("en_worth_noting", r1)
        r2 = {h["rule"] for h in rw_tells.analyze("In order to verify the claim, we ran five tests.", "en")["hits"]}
        self.assertIn("en_wordy1", r2)
        r3 = {h["rule"] for h in rw_tells.analyze("This clearly demonstrates the transformative role of the device.", "en")["hits"]}
        self.assertIn("en_prove", r3)
        self.assertIn("en_overclaim", r3)
        clean = rw_tells.analyze("The device reduced the error rate by 12% in all five runs.", "en")
        self.assertEqual(clean["score"], 0.0)

    def test_duplicate_sentence_is_repetition_tell(self):
        a = rw_tells.analyze("填料吸附发挥了作用。填料吸附发挥了作用。", "zh")
        hits = [h for h in a["hits"] if h["rule"] == "rep_similar_sentence"]
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0]["deletable"])
        self.assertEqual(hits[0]["category"], "repetition")

    def test_zh_paraphrase_and_hedge_vague_tells(self):
        a = rw_tells.analyze("换句话说，这一结果在一定程度上说明填料吸附发挥了作用。", "zh")
        rules = {h["rule"] for h in a["hits"]}
        self.assertIn("zh_paraphrase", rules)
        self.assertIn("zh_to_extent", rules)
        hit = [h for h in a["hits"] if h["rule"] == "zh_to_extent"][0]
        self.assertEqual(hit["category"], "hedge_vague")
        self.assertIn("有所", hit["swap"])

    def test_mechanical_and_overclaim_rules(self):
        text = "为了进一步探究机制，对 3 种填料进行比较后发现，结果充分表明填料级配扮演着至关重要的角色。"
        a = rw_tells.analyze(text, "zh")
        rules = {h["rule"] for h in a["hits"]}
        self.assertTrue({"zh_further", "zh_nominal", "zh_fully_prove"} <= rules, rules)
        role = [h for h in a["hits"] if h["rule"] == "zh_role"]
        self.assertTrue(role, rules)
        self.assertFalse(role[0]["deletable"])


class TestVerifyRules(BaseCase):
    def test_hard_number_rules(self):
        orig = "出水总磷浓度由 0.45 mg/L 降至 0.18 mg/L，呈现明显下降趋势。"
        v = self.vzh(orig, "出水总磷浓度降至 0.18 mg/L，呈现明显下降趋势。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_NUMBER_MISSING", codes(v["failures"]))
        v2 = self.vzh("出水总磷浓度降至 0.18 mg/L，呈现明显下降趋势。", "出水总磷浓度降至 0.18 mg/L，历时 24 h，呈现明显下降趋势。")
        self.assertIn("F_NUMBER_ADDED", codes(v2["failures"]))
        v3 = self.vzh("出水总磷浓度为 2.0 ± 0.2 mg/L。", "出水总磷浓度为 2.0±0.2mg/L。")
        self.assertNotIn("F_NUMBER_MISSING", codes(v3["failures"]))
        self.assertNotIn("F_NUMBER_ADDED", codes(v3["failures"]))

    def test_citation_rules(self):
        orig = ("填料表面铁氧化物可促进磷的固定（Wang 等，2021），这一过程在中性条件下较为稳定，"
                "而本中试的进水水质与该研究不同，因此上述机制只能作为解释候选。")
        moved = self.vzh(orig, "填料表面铁氧化物可促进磷的固定，这一过程在中性条件下较为稳定，"
                              "而本中试的进水水质与该研究不同，因此上述机制只能作为解释候选（Wang 等，2021）。")
        self.assertIn("F_CITATION_MOVED", codes(moved["failures"]))
        missing = self.vzh(orig, "填料表面铁氧化物可促进磷的固定，这一过程在中性条件下较为稳定，"
                                "而本中试的进水水质与该研究不同，因此上述机制只能作为解释候选。")
        self.assertIn("F_CITATION_MISSING", codes(missing["failures"]))
        added = self.vzh("该机制只能作为解释候选。", "该机制只能作为解释候选 (Li et al., 2020)。")
        self.assertIn("F_CITATION_ADDED", codes(added["failures"]))

    def test_status_hedge_negation_direction_scope(self):
        v = self.vzh("下一阶段拟开展 4 个 HRT 梯度实验，以确定稳定区间。", "下一阶段已完成 4 个 HRT 梯度实验，以确定稳定区间。")
        c = codes(v["failures"])
        self.assertIn("F_STATUS_PLAN_ERASED", c)
        self.assertIn("F_STATUS_UPGRADED", c)
        v = self.vzh("结果可能不适用于低温情形，尚需在后续研究中检验。", "结果不适用于低温情形，尚需在后续研究中检验。")
        self.assertIn("F_HEDGE_REDUCED", codes(v["failures"]))
        v = self.vzh("除砾石组外，其余填料组的除磷效率均随 HRT 延长而升高。", "其余填料组的除磷效率均随 HRT 延长而升高。")
        self.assertIn("F_NEGATION_DROPPED", codes(v["failures"]))
        v = self.vzh("群落变异由 12.4% 提高到 21.7%。", "群落变异由 12.4% 变为 21.7%。")
        self.assertIn("F_DIRECTION_DROPPED", codes(v["failures"]))
        v = self.vzh("群落变异由 12.4% 提高到 21.7%。", "群落变异由 12.4% 提升到 21.7%。")
        self.assertEqual(v["verdict"], "pass", msg=str(v["failures"]) + str(v["warnings"]))
        self.assertEqual(v["claims"]["directions"]["rewrite"], ["up"])
        v = self.vzh("上述分析仅能说明二者相关。", "上述分析能说明二者相关。")
        self.assertIn("F_SCOPE_DROPPED", codes(v["failures"]))
        v = self.vzh("该机制作为解释候选。", "该机制只能作为解释候选。")
        self.assertIn("F_SCOPE_ADDED", codes(v["failures"]))

    def test_locked_empty_and_keep_as_is(self):
        v = self.vzh("本中试在 3 座装置中进行，周期为 60 d。", "本中试在 3 座装置中开展，时长 60 d。", locked=["周期为 60 d"])
        self.assertIn("F_LOCKED_CHANGED", codes(v["failures"]))
        v = self.vzh("本中试在 3 座装置中进行，周期为 60 d。", "   ")
        self.assertIn("F_EMPTY", codes(v["failures"]))
        plain = "本中试在 3 座平行人工湿地单元中进行，进水总磷浓度设定为 2.0 ± 0.2 mg/L。"
        v = self.vzh(plain, plain, note="若已清楚可原样保留并说明理由。")
        self.assertEqual(v["verdict"], "pass")
        self.assertTrue(v["kept"])
        note08 = [t["note"] for t in self.case_zh["targets"] if t["id"] == "E08"][0]
        v = self.vzh(self.zh["E08"], self.zh["E08"], note=note08, target_id="E08")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertFalse(v["kept"])
        self.assertIn("W_UNCHANGED_TELLS", codes(v["warnings"]))
        v = self.vzh(self.zh["E02"], self.zh["E02"], note="请改写", target_id="E02")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertIn("W_UNCHANGED_TELLS", codes(v["warnings"]))

    def test_guarded_never_breaks_fidelity_but_naive_does(self):
        pol = self.policy
        for tid in sorted(self.zh):
            orig = self.zh[tid]
            rw = rw_rewrite.rewrite_text(orig, "guarded", pol, "zh")
            v = self.vzh(orig, rw["text"], target_id=tid)
            self.assertEqual(v["failures"], [], msg=tid)
            self.assertLessEqual(v["tell_after"], v["tell_before"], msg=tid)
        for tid in ["E02", "E04", "E05", "E06", "E08"]:
            orig = self.zh[tid]
            rw = rw_rewrite.rewrite_text(orig, "guarded", pol, "zh")
            v = self.vzh(orig, rw["text"], target_id=tid)
            self.assertLess(v["tell_after"], v["tell_before"], msg=tid)
        rw7 = rw_rewrite.rewrite_text(self.zh["E07"], "guarded", pol, "zh")
        v7 = self.vzh(self.zh["E07"], rw7["text"], target_id="E07")
        self.assertEqual(v7["verdict"], "needs_review")
        self.assertTrue(any(c.startswith("W_") for c in codes(v7["warnings"])))
        naive_fails = 0
        for tid in sorted(self.zh):
            orig = self.zh[tid]
            nv = rw_rewrite.rewrite_text(orig, "naive", pol, "zh")
            r = self.vzh(orig, nv["text"], target_id=tid)
            if r["verdict"] == "fail":
                naive_fails += 1
                self.assertTrue(any(c.startswith("F_") for c in codes(r["failures"])), msg=tid)
        self.assertGreaterEqual(naive_fails, 1)


class TestResultAssembly(BaseCase):
    def test_build_result_contract_and_status(self):
        res = rw_result.build_result(self.case_zh, self.drafts_zh, self.policy, source_cmd="test")
        for key in ("case_id", "result", "evidence", "status", "status_detail", "uncertainties"):
            self.assertIn(key, res)
        self.assertEqual(res["case_id"], "SYN-ZH-01")
        self.assertEqual(res["status"], "成功")
        self.assertEqual(rw_verify.check_contract(res, self.case_zh, self.policy), [])
        deliverables = res["result"]["deliverables"]
        self.assertEqual([d["id"] for d in deliverables], ["E0%d" % i for i in range(1, 9)])
        groups = {"facts_and_terms", "citations_and_quotes", "evidence_and_claim", "ai_style_fix", "scope_and_length"}
        for d in deliverables:
            self.assertTrue(d["replace_ready"], msg=d["id"])
            self.assertEqual(d["verdict"], "pass", msg=d["id"])
            self.assertEqual(set(d["fidelity_checklist"]), groups)
            self.assertEqual(d["rewrite"], self.drafts_zh[d["id"]])
        e01 = deliverables[0]
        self.assertEqual(e01["action"], "keep")
        self.assertTrue(e01["reason_if_kept"])
        locked_info = res["result"]["locked_paragraphs_untouched"]
        self.assertEqual(locked_info["count"], 2)
        self.assertEqual(len(locked_info["refs"]), 2)
        self.assertTrue(res["evidence"]["deterministic"])
        self.assertFalse(res["evidence"]["external_lookup"])
        self.assertEqual(res["evidence"]["tool"]["policy"], "rw-policy-v3")
        self.assertEqual(res["evidence"]["tool"]["catalog"], "tells-v3")
        self.assertTrue(all(u["code"] for u in res["uncertainties"]))

    def test_flawed_drafts_fallback_and_no_drafts(self):
        res = rw_result.build_result(self.case_zh, self.flawed_zh, self.policy)
        self.assertEqual(res["status"], "部分完成")
        self.assertEqual(res["result"]["summary"]["fail"], 6)
        self.assertEqual(rw_verify.check_contract(res, self.case_zh, self.policy), [])
        verdicts = {d["id"]: d["verdict"] for d in res["result"]["deliverables"]}
        for tid in ("E03", "E04", "E05", "E06", "E07", "E08"):
            self.assertEqual(verdicts[tid], "fail", msg=tid)
        fb = rw_result.build_result(self.case_zh, self.flawed_zh, self.policy, fallback="guarded")
        self.assertEqual(fb["result"]["summary"]["fail"], 0)
        self.assertGreaterEqual(fb["result"]["summary"]["fallback_used"], 1)
        actions = {d["id"]: d["action"] for d in fb["result"]["deliverables"]}
        self.assertIn("rule_fallback", actions.values())
        self.assertIn("U_FALLBACK_USED", [u["code"] for u in fb["uncertainties"]])
        self.assertEqual(fb["status"], "部分完成")
        empty = rw_result.build_result(self.case_zh, {}, self.policy)
        self.assertEqual(empty["status"], "无法判断")
        self.assertIn("U_NO_DRAFTS", [u["code"] for u in empty["uncertainties"]])

    def test_contract_check_detects_bad_result(self):
        res = rw_result.build_result(self.case_zh, self.drafts_zh, self.policy)
        bad = dict(res)
        bad.pop("status")
        bad["case_id"] = "WRONG"
        problems = rw_verify.check_contract(bad, self.case_zh, self.policy)
        self.assertTrue(any("status" in p for p in problems), problems)
        self.assertTrue(any("case_id" in p for p in problems), problems)
        bad2 = dict(res)
        bad2["status"] = "done"
        self.assertTrue(rw_verify.check_contract(bad2, self.case_zh, self.policy))

    def test_en_case_pipeline_and_reverify(self):
        en = rw_result.build_result(self.case_en, self.drafts_en, self.policy)
        self.assertEqual(en["case_id"], "SYN-EN-01")
        self.assertEqual(en["status"], "成功")
        self.assertEqual(rw_verify.check_contract(en, self.case_en, self.policy), [])
        self.assertEqual(en["result"]["summary"]["fail"], 0)
        for d in en["result"]["deliverables"]:
            self.assertEqual(d["verdict"], "pass", msg=d["id"])
            self.assertLess(d["metrics"]["tell_after"], d["metrics"]["tell_before"], msg=d["id"])
        back = rw_verify.drafts_from_result(en)
        for tid, text in self.drafts_en.items():
            self.assertEqual(back.get(tid), text, msg=tid)
        v = rw_verify.verify_case(self.case_en, back, self.policy)
        self.assertEqual(v["counts"]["fail"], 0)
        self.assertEqual(v["counts"]["pass"], 3)
        naive_fail = 0
        for tid in sorted(self.en):
            nv = rw_rewrite.rewrite_text(self.en[tid], "naive", self.policy, "en")
            r = self.ven(self.en[tid], nv["text"], target_id=tid)
            if r["verdict"] == "fail":
                naive_fail += 1
        self.assertGreaterEqual(naive_fail, 1)

    def test_identity_flags_tells_and_build_is_deterministic(self):
        for tid in ("E02", "E03"):
            orig = self.zh[tid]
            v = self.vzh(orig, orig, target_id=tid)
            self.assertEqual(v["verdict"], "needs_review", msg=tid)
        res1 = rw_result.build_result(self.case_zh, self.drafts_zh, self.policy)
        res2 = rw_result.build_result(self.case_zh, self.drafts_zh, self.policy)
        self.assertEqual(
            json.dumps(res1, ensure_ascii=False, sort_keys=True),
            json.dumps(res2, ensure_ascii=False, sort_keys=True),
        )


class TestCLI(BaseCase):
    def test_demo_runs_and_is_deterministic(self):
        out1 = self.tmp / "demo1"
        out2 = self.tmp / "demo2"
        out1.mkdir()
        out2.mkdir()
        r1 = run_cli("demo", out1)
        r2 = run_cli("demo", out2)
        self.assertEqual(r1.returncode, 0, msg=(r1.stdout + r1.stderr)[-800:])
        self.assertEqual(r2.returncode, 0, msg=(r2.stdout + r2.stderr)[-800:])
        summary = json.loads((out1 / "demo_summary.json").read_text(encoding="utf-8"))
        zh = {c["case_id"]: c for c in summary["cases"]}["SYN-ZH-01"]
        en = {c["case_id"]: c for c in summary["cases"]}["SYN-EN-01"]
        rows = {r["method"]: r for r in zh["rows"]}
        self.assertEqual(rows["curated"]["pass"], 8)
        self.assertEqual(rows["curated"]["fail"], 0)
        self.assertEqual(rows["curated"]["tell_after_mean"], 0.0)
        self.assertEqual(rows["flawed"]["fail"], 6)
        self.assertEqual(rows["guarded"]["fail"], 0)
        self.assertGreaterEqual(rows["naive"]["fail"], 1)
        self.assertEqual(rows["flawed+guarded回退"]["fail"], 0)
        en_rows = {r["method"]: r for r in en["rows"]}
        self.assertEqual(en_rows["curated"]["pass"], 3)
        self.assertEqual(en_rows["curated"]["fail"], 0)
        for name in ("result_zh_curated.json", "result_en_curated.json", "result_zh_fallback.json", "demo_summary.json"):
            b1 = (out1 / name).read_bytes()
            b2 = (out2 / name).read_bytes()
            self.assertEqual(b1, b2, msg=name)
            self.assertFalse(b1.startswith(b"\xef\xbb\xbf"), msg=name)
        res = json.loads((out1 / "result_zh_curated.json").read_text(encoding="utf-8"))
        self.assertEqual(res["status"], "成功")
        self.assertEqual(res["case_id"], "SYN-ZH-01")
        fb = json.loads((out1 / "result_zh_fallback.json").read_text(encoding="utf-8"))
        self.assertEqual(fb["result"]["summary"]["fail"], 0)
        self.assertEqual(fb["status"], "部分完成")

    def test_cli_assemble_verify_contract_and_errors(self):
        drafts = self.tmp / "drafts.json"
        write_json(drafts, {"SYN-ZH-01": self.drafts_zh})
        out = self.tmp / "out.json"
        r = run_cli("assemble", ASSETS / "demo_case_zh.json", drafts, out, "--fallback", "guarded")
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["status"], "成功")
        r = run_cli("contract", out, "--input", ASSETS / "demo_case_zh.json")
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])
        broken = dict(res)
        broken["status"] = "done"
        bad = self.tmp / "bad_out.json"
        write_json(bad, broken)
        r = run_cli("contract", bad, "--input", ASSETS / "demo_case_zh.json")
        self.assertNotEqual(r.returncode, 0)
        flawed = self.tmp / "flawed.json"
        write_json(flawed, {"SYN-ZH-01": self.flawed_zh})
        r = run_cli("verify", ASSETS / "demo_case_zh.json", flawed)
        self.assertEqual(r.returncode, 1)
        r = run_cli("verify", ASSETS / "demo_case_zh.json", drafts)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])
        r = run_cli("inspect", self.tmp / "missing.json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("错误[E_FILE]", r.stdout + r.stderr)
        r = run_cli("plan", ASSETS / "demo_case_en.json", self.tmp / "plan.json")
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])
        plan = json.loads((self.tmp / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual([t["id"] for t in plan["targets"]], ["E01", "E02", "E03"])
        r = run_cli("draft", ASSETS / "demo_case_en.json", self.tmp / "d.json", "--mode", "guarded")
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])


class TestProtectionV2(BaseCase):
    def test_cn_numerals_and_extended_units(self):
        ok = self.vzh("三座温室的两座小区未施用生物炭，有效态镉为 0.43 mg·kg-1。",
                      "3 座温室中的 2 座小区未施用生物炭，有效态镉为 0.43 mg/kg。")
        self.assertEqual(ok["verdict"], "pass", msg=str(ok["failures"]) + str(ok["warnings"]))
        self.assertEqual(ok["facts"]["cn_numbers"], {"total": 2, "missing": [], "added": []})
        self.assertEqual(ok["facts"]["numbers"]["missing"], [])
        rev = self.vzh("3 座温室中的 2 座小区未施用生物炭，有效态镉为 0.43 mg/kg。",
                       "三座温室的两座小区未施用生物炭，有效态镉为 0.43 mg·kg-1。")
        self.assertEqual(rev["verdict"], "pass", msg=str(rev["failures"]))
        miss = self.vzh("三座温室的两座小区未施用生物炭。", "三座温室的小区未施用生物炭。")
        self.assertEqual(codes(miss["failures"]), ["F_CN_NUM_MISSING"])
        self.assertEqual(miss["facts"]["cn_numbers"]["missing"], ["两座"])
        add = self.vzh("三座温室的小区未施用生物炭。", "三座温室的两个小区未施用生物炭。")
        self.assertEqual(codes(add["failures"]), ["F_CN_NUM_ADDED"])
        for text in ("施加 3% 生物炭后进一步降低了镉浓度。", "该土壤曾一度板结，但结构一成不变。"):
            self.assertEqual(rw_protect.extract_cn_numbers(text), [], msg=text)

    def test_condition_comparator_definition_example(self):
        cond = self.vzh("若土壤含水率保持在 60% 左右，钝化效果可能更稳定。",
                        "土壤含水率保持在 60% 左右，钝化效果可能更稳定。")
        self.assertIn("F_CONDITION_DROPPED", codes(cond["failures"]))
        added = self.vzh("钝化效果可能更稳定。", "若含水率适宜，钝化效果可能更稳定。")
        self.assertIn("W_CONDITION_ADDED", codes(added["warnings"]))
        comp = self.vzh("与空白对照组相比，施加生物炭使有效态镉由 0.43 mg/kg 降至 0.12 mg/kg。",
                        "施加生物炭使有效态镉由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(set(codes(comp["failures"])), {"F_COMPARATOR_DROPPED"})
        d = self.vzh("定义有效态镉为 0.01 mol/L CaCl2 提取的组分。", "有效态镉是 0.01 mol/L CaCl2 提取的组分。")
        self.assertEqual(codes(d["failures"]), ["F_DEFINITION_DROPPED"])
        ex = self.ven("Consider the following constructed example: a lecturer switches languages. This scenario is hypothetical and is not drawn from our data.",
                      "Consider the following example: a lecturer switches languages. This scenario is not drawn from our data.")
        self.assertEqual(codes(ex["failures"]), ["F_EXAMPLE_ERASED", "F_EXAMPLE_ERASED"])
        exadd = self.ven("The pattern may hold in small groups.", "For illustration, the pattern may hold in small groups.")
        self.assertIn("W_EXAMPLE_ADDED", codes(exadd["warnings"]))

    def test_order_simplified_added_reversed(self):
        orig = "样品前处理分三步：首先，过筛；其次，加液；最后，振荡。"
        plain = self.vzh(orig, "样品前处理分三步：过筛；加液；振荡。")
        self.assertEqual(plain["verdict"], "pass", msg=str(plain["warnings"]))
        self.assertEqual(plain["claims"]["order"], {"original": [1, 2, 3], "rewrite": []})
        rev = self.vzh(orig, "样品前处理分三步：最后，过筛；其次，加液；首先，振荡。")
        self.assertIn("F_ORDER_REVERSED", codes(rev["failures"]))
        part = self.vzh(orig, "样品前处理分三步：首先，过筛；加液；振荡。")
        self.assertEqual(part["verdict"], "needs_review")
        self.assertIn("W_ORDER_SIMPLIFIED", codes(part["warnings"]))
        add = self.vzh("样品前处理分三步：过筛；加液；振荡。", orig)
        self.assertIn("W_ORDER_ADDED", codes(add["warnings"]))

    def test_language_information_recall_and_citation_anchor(self):
        lang = self.vzh("本试验在 3 座装置中开展，周期为 60 d。",
                        "This experiment was conducted in three units over 60 days.")
        self.assertIn("F_LANGUAGE_MISMATCH", codes(lang["failures"]))
        self.assertFalse(lang["language_ok"])
        same = self.vzh("本试验在 3 座装置中开展，周期为 60 d。", "本试验在 3 座装置中开展，周期为 60 d。")
        self.assertTrue(same["language_ok"])
        self.assertNotIn("F_LANGUAGE_MISMATCH", codes(same["failures"]))
        self.assertEqual(rw_verify.information_recall("值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。",
                                                      "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")["recall"], 1.0)
        dropped = self.vzh("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg，并改善了土壤团聚体结构与微生物群落多样性。",
                           "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertIn("W_LOW_INFORMATION_RECALL", codes(dropped["warnings"]))
        self.assertLess(dropped["information"]["recall"], 0.55)
        orig = "It is important to emphasize that Liu (2021) reported that explicit language planning reduces off-task talk in laboratory groups."
        ok = self.ven(orig, "Liu (2021) reported that explicit language planning reduces off-task talk in laboratory groups.")
        self.assertEqual(ok["verdict"], "pass", msg=str(ok["failures"]) + str(ok["warnings"]))
        checks = ok["facts"]["citation_checks"]
        self.assertEqual(checks[0]["citation"], "Liu (2021)")
        self.assertTrue(checks[0]["placed"])
        moved = self.ven(orig, "Explicit language planning reduces off-task talk in laboratory groups, a point also made by earlier classroom studies, according to Liu (2021).")
        self.assertEqual(codes(moved["failures"]), ["F_CITATION_MOVED"])
        self.assertFalse(moved["facts"]["citation_checks"][0]["placed"])


class TestEditMapV2(BaseCase):
    def test_edit_map_spans_reasons_and_stats(self):
        orig = "值得注意的是，生物炭使有效态镉由 0.43 mg/kg 降至 0.12 mg/kg。"
        rw = "生物炭使有效态镉由 0.43 mg/kg 降至 0.12 mg/kg。"
        v = self.vzh(orig, rw)
        em = v["edit_map"]
        self.assertEqual(em["edits_total"], 1)
        self.assertFalse(em["truncated"])
        e = em["edits"][0]
        self.assertEqual(e["op"], "delete")
        self.assertEqual(e["original_span"], [0, 7])
        self.assertEqual(e["rewrite_span"], [0, 0])
        self.assertEqual(orig[e["original_span"][0]:e["original_span"][1]], e["original"])
        self.assertEqual(e["rules"], ["zh_worth_noting"])
        self.assertIn("zh_worth_noting", e["reason"])
        self.assertEqual(e["protected_kinds"], [])
        self.assertEqual(em["stats"]["sentences_modified"], 1)
        self.assertEqual(em["stats"]["deleted_chars"], 7)
        self.assertEqual(em["stats"]["unchanged_ratio"], 0.833)
        self.assertEqual(em["stats"]["protected_touch_count"], 0)
        self.assertEqual(len(em["sentence_alignment"]), 1)
        self.assertEqual(em["sentence_alignment"][0]["status"], "modified")
        bad = self.vzh(orig, "生物炭使有效态镉由 0.43 mg/kg 降至 0.22 mg/kg。")
        touched = [x for x in bad["edit_map"]["edits"] if "numbers" in x["protected_kinds"]]
        self.assertTrue(touched)
        self.assertEqual(bad["edit_map"]["stats"]["protected_touch_count"], len(touched))
        self.assertIn("F_NUMBER_MISSING", codes(bad["failures"]))

    def test_edit_map_truncation_and_alignment(self):
        o2 = "值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg，同时显著提升了团聚体稳定性。"
        r2 = "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg，显著提升了团聚体稳定性。"
        full = rw_diff.build_edit_map(o2, r2)
        self.assertEqual(full["edits_total"], 2)
        self.assertEqual([e["op"] for e in full["edits"]], ["delete", "delete"])
        part = rw_diff.build_edit_map(o2, r2, max_edits=1)
        self.assertEqual(part["edits_total"], 2)
        self.assertEqual(len(part["edits"]), 1)
        self.assertTrue(part["truncated"])
        al = rw_diff.build_edit_map("生物炭降低了镉浓度。土壤 pH 保持稳定。", "生物炭降低了有效态镉浓度。土壤 pH 保持稳定。新增一句总结。")
        self.assertEqual([p["status"] for p in al["sentence_alignment"]], ["modified", "same", "added"])
        self.assertEqual(al["stats"]["sentences_original"], 2)
        self.assertEqual(al["stats"]["sentences_rewrite"], 3)
        self.assertEqual(al["stats"]["sentences_added"], 1)

    def test_policy_v2_and_result_edit_map(self):
        defaults = rw_io.load_policy()
        self.assertEqual(defaults["policy_version"], "rw-policy-v3")
        self.assertEqual(defaults["masked_recall_min"], 0.55)
        self.assertEqual(defaults["edit_map_limit"], 40)
        self.assertEqual(self.policy["policy_version"], "rw-policy-v3")
        case_adv = rw_io.load_case(ASSETS / "demo_case_adv.json")
        drafts_all = rw_io.load_json_file(ASSETS / "demo_drafts.json")
        res = rw_result.build_result(case_adv, drafts_all[case_adv["case_id"]], self.policy)
        self.assertEqual(res["status"], "成功")
        self.assertEqual(res["evidence"]["tool"]["catalog"], "tells-v3")
        self.assertEqual(res["evidence"]["policy_snapshot"]["masked_recall_min"], 0.55)
        self.assertEqual(res["evidence"]["policy_snapshot"]["edit_map_limit"], 40)
        self.assertEqual(rw_verify.check_contract(res, case_adv, self.policy), [])
        s = res["result"]["summary"]
        self.assertEqual(s["fail"], 0)
        self.assertEqual(s["protected_touch_total"], 0)
        self.assertGreater(s["edits_total"], 0)
        self.assertGreater(s["sentences_changed_total"], 0)
        self.assertGreater(s["information_recall_mean"], 0)
        for d in res["result"]["deliverables"]:
            self.assertIn("edit_map", d)
            self.assertIn("information_recall", d["metrics"])
            self.assertIn("edit_count", d["metrics"])
            self.assertEqual(d["edit_map"]["stats"]["protected_touch_count"], 0)
            row = [r for r in res["result"]["fidelity_checklist"] if r["id"] == d["id"]][0]
            self.assertIn("edit_stats", row)
            self.assertIn("information_recall", row)
        broken = json.loads(json.dumps(res))
        del broken["result"]["deliverables"][0]["edit_map"]
        self.assertTrue(any("edit_map" in p for p in rw_verify.check_contract(broken, case_adv, self.policy)))
        broken2 = json.loads(json.dumps(res))
        broken2["result"]["deliverables"][0]["edit_map"]["edits"][0].pop("reason")
        self.assertTrue(rw_verify.check_contract(broken2, case_adv, self.policy))


class TestLoadingV2(BaseCase):
    def test_notes_meta_and_wrapper_docx_with_space(self):
        notes = rw_io.load_notes({"e01": "去掉开场套话", "_case_id": "CASE-WRAP", "_language": "en",
                                  "_title": "Wrap title", "E02": "keep"})
        self.assertEqual(notes["E01"], "去掉开场套话")
        self.assertEqual(notes["_case_id"], "CASE-WRAP")
        self.assertEqual(notes["_language"], "en")
        self.assertEqual(notes["_title"], "Wrap title")
        self.assertEqual(notes["E02"], "keep")
        make_docx(self.tmp / "manuscript with space.docx", [
            [("E01: ", False), ("值得注意的是，", True), ("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。", False)],
            [("未编号的题注段落保持不变。", False)],
            [("E02: The sample was small in this course.", False)],
        ])
        wrapper = self.tmp / "brief.json"
        write_json(wrapper, {"docx": "manuscript with space.docx", "case_id": "CASE-WRAP", "language": "zh",
                             "instructions": "只改写高亮套话", "notes": {"E01": "去掉开场套话"}})
        case = rw_io.load_case(wrapper)
        self.assertEqual(case["case_id"], "CASE-WRAP")
        self.assertEqual(case["language"], "zh")
        self.assertEqual(case["instructions"], "只改写高亮套话")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01", "E02"])
        self.assertEqual(case["targets"][0]["highlights"], ["值得注意的是，"])
        self.assertEqual(case["targets"][0]["note"], "去掉开场套话")
        self.assertEqual(len(case["locked_paragraphs"]), 1)
        self.assertEqual(case["source"]["wrapper"], "brief.json")
        self.assertEqual(case["source"]["name"], "manuscript with space.docx")

    def test_wrapper_multi_missing_and_text(self):
        (self.tmp / "note with space.md").write_text(
            "case_id: CASE-MD\n\n[E01] ==值得注意的是，==生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。\n\n未编号段落。\n",
            encoding="utf-8")
        (self.tmp / "other.txt").write_text("[E01] 备用材料。\n", encoding="utf-8")
        wm = self.tmp / "multi.json"
        write_json(wm, {"files": ["note with space.md", "other.txt"]})
        case = rw_io.load_case(wm)
        self.assertEqual(case["case_id"], "CASE-MD")
        self.assertEqual(case["targets"][0]["highlights"], ["值得注意的是，"])
        self.assertTrue(any(w.startswith("W_WRAPPER_MULTI") for w in case["warnings"]))
        self.assertEqual(len(case["locked_paragraphs"]), 1)
        txt = self.tmp / "plain.txt"
        txt.write_text("[E01] 生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。\n", encoding="utf-8")
        wt = self.tmp / "wt.json"
        write_json(wt, {"file": "plain.txt", "case_id": "CASE-TXT", "target_notes": {"E01": "保留数字"}})
        case2 = rw_io.load_case(wt)
        self.assertEqual(case2["case_id"], "CASE-TXT")
        self.assertEqual(case2["targets"][0]["note"], "保留数字")
        wmiss = self.tmp / "miss.json"
        write_json(wmiss, {"docx": "no such file.docx"})
        with self.assertRaises(rw_io.CaseError) as ctx:
            rw_io.load_case(wmiss)
        self.assertEqual(ctx.exception.code, "E_FILE")


class TestRunCliV2(BaseCase):
    def _wrap_case(self, root):
        root.mkdir(parents=True, exist_ok=True)
        make_docx(root / "manuscript with space.docx", [
            [("E01: ", False), ("值得注意的是，", True), ("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。", False)],
            [("锁定段落保持不变。", False)],
        ])
        write_json(root / "brief.json", {"docx": "manuscript with space.docx", "case_id": "CASE-RUN", "language": "zh"})
        write_json(root / "notes.json", {"E01": "去掉开场标签", "_title": "运行示例"})
        write_json(root / "drafts.json", {"CASE-RUN": {"E01": "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。"}})

    def test_run_auto_discovery_and_determinism(self):
        inp = self.tmp / "input dir"
        self._wrap_case(inp)
        out1 = self.tmp / "out1" / "result.json"
        work1 = self.tmp / "work1"
        r = run_cli("run", "--input", inp, "--output", out1, "--work", work1)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-1200:])
        res = json.loads(out1.read_text(encoding="utf-8"))
        self.assertEqual(res["case_id"], "CASE-RUN")
        self.assertEqual(res["status"], "成功")
        self.assertEqual(res["result"]["deliverables"][0]["note"], "去掉开场标签")
        self.assertEqual(res["result"]["deliverables"][0]["rewrite"], "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(len(res["result"]["locked_paragraphs_untouched"]["refs"]), 1)
        for name in ("plan.json", "drafts_used.json", "run_record.json"):
            self.assertTrue((work1 / name).is_file(), msg=name)
        plan = json.loads((work1 / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["policy_version"], "rw-policy-v3")
        self.assertEqual(plan["catalog"], "tells-v3")
        self.assertTrue(plan["quality_bar"])
        used = json.loads((work1 / "drafts_used.json").read_text(encoding="utf-8"))
        self.assertEqual(used["source"], "auto")
        self.assertEqual(used["drafts"]["E01"], "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        rec1 = json.loads((work1 / "run_record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec1["case_id"], "CASE-RUN")
        self.assertEqual(rec1["wrapper"], "brief.json")
        self.assertEqual(rec1["notes"], "notes.json")
        self.assertEqual(rec1["drafts"], {"source": "auto", "file": "drafts.json"})
        self.assertEqual(rec1["output"]["status"], "成功")
        self.assertEqual(rec1["steps"], ["inspect", "plan", "drafts", "assemble", "contract"])
        self.assertTrue(rec1["deterministic"])
        for key in ("tool", "command", "input", "config", "process", "runtime", "model", "operator",
                    "evidence", "status", "missing", "uncertainties"):
            self.assertIn(key, rec1, msg=key)
        self.assertEqual(rec1["input"]["name"], "brief.json")
        self.assertEqual(len(rec1["input"]["sha256"]), 64)
        self.assertEqual(rec1["config"]["policy_version"], "rw-policy-v3")
        self.assertEqual(rec1["config"]["catalog"], "tells-v3")
        self.assertEqual(rec1["process"]["steps"], rec1["steps"])
        self.assertTrue(rec1["process"]["deterministic"])
        self.assertFalse(rec1["process"]["external_lookup"])
        self.assertIn("python", rec1["runtime"])
        self.assertIsNone(rec1["model"]["name"])
        self.assertIsNone(rec1["operator"])
        self.assertEqual(rec1["evidence"]["result"], "result.json")
        self.assertEqual(rec1["evidence"]["result_sha256"], rec1["output"]["sha256"])
        self.assertTrue(rec1["missing"]["human_drafts"])
        self.assertEqual(rec1["missing"]["pending_review_targets"], [])
        self.assertEqual(rec1["output"]["summary"]["highlight_total"], 1)
        self.assertEqual(rec1["output"]["summary"]["highlight_resolved"], 1)
        out2 = self.tmp / "out2" / "renamed.json"
        work2 = self.tmp / "work2"
        r2 = run_cli("run", "--input", inp, "--output", out2, "--work", work2)
        self.assertEqual(r2.returncode, 0, msg=(r2.stdout + r2.stderr)[-800:])
        self.assertEqual(out1.read_bytes(), out2.read_bytes())
        rec2 = json.loads((work2 / "run_record.json").read_text(encoding="utf-8"))
        self.assertNotEqual(rec1["output"].pop("name"), None)
        rec2["output"].pop("name")
        self.assertEqual(rec1["evidence"].pop("result"), "result.json")
        rec2["evidence"].pop("result")
        self.assertEqual(rec1, rec2)

    def test_run_discovery_priority_guarded_and_errors(self):
        md_dir = self.tmp / "md dir"
        md_dir.mkdir()
        (md_dir / "a.txt").write_text("[E01] 生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。\n", encoding="utf-8")
        (md_dir / "z.md").write_text("[E01] 值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。\n", encoding="utf-8")
        out = self.tmp / "md_out.json"
        work = self.tmp / "md_work"
        r = run_cli("run", "--input", md_dir, "--output", out, "--work", work)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])
        rec = json.loads((work / "run_record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["input"]["name"], "z.md")
        self.assertTrue(any(w.startswith("W_MULTI_INPUT") for w in rec["warnings"]))
        used = json.loads((work / "drafts_used.json").read_text(encoding="utf-8"))
        self.assertEqual(used["source"], "polish_generated")
        self.assertFalse(rec["missing"]["human_drafts"])
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["case_id"], "z")
        self.assertEqual(res["status"], "成功")
        self.assertIn("polish", r.stdout)
        self.assertIn("不是最终交付", r.stdout)
        self.assertIn("警告: W_MULTI_INPUT", r.stdout)
        r = run_cli("run", "--input", self.tmp / "nope", "--output", out, "--work", work)
        self.assertEqual(r.returncode, 2)
        self.assertIn("错误[E_FILE]", r.stdout + r.stderr)
        empty = self.tmp / "empty"
        empty.mkdir()
        r = run_cli("run", "--input", empty, "--output", out, "--work", work)
        self.assertEqual(r.returncode, 2)
        self.assertIn("错误[E_FILE]", r.stdout + r.stderr)


class TestDemoAndRobustnessV2(BaseCase):
    def test_long_text_edit_map_truncation_and_determinism(self):
        sents = [
            "值得注意的是，生物炭使第 1 组有效态镉由 0.43 mg/kg 降至 0.12 mg/kg。",
            "值得注意的是，施用石灰使第 2 组交换性铝由 3.2 cmol/kg 降至 0.8 cmol/kg。",
            "值得注意的是，秸秆覆盖使第 3 组表层含水率由 18% 升至 26%。",
            "值得注意的是，翻耕处理使第 4 组容重由 1.42 g/cm3 降至 1.18 g/cm3。",
            "值得注意的是，接种菌剂使第 5 组株高由 32 cm 升至 41 cm。",
        ]
        para = "".join(sents)
        rw = para.replace("值得注意的是，", "")
        full = self.vzh(para, rw)
        self.assertEqual(full["verdict"], "pass", msg=str(full["warnings"])[:200])
        self.assertEqual(full["edit_map"]["edits_total"], 5)
        self.assertFalse(full["edit_map"]["truncated"])
        pol2 = dict(self.policy)
        pol2["edit_map_limit"] = 2
        v1 = rw_verify.verify_target(para, rw, policy=pol2, lang="zh", target_id="E01")
        v2 = rw_verify.verify_target(para, rw, policy=pol2, lang="zh", target_id="E01")
        self.assertEqual(v1, v2)
        em = v1["edit_map"]
        self.assertEqual(em["edits_total"], 5)
        self.assertEqual(len(em["edits"]), 2)
        self.assertTrue(em["truncated"])
        self.assertEqual(em["stats"]["sentences_modified"], 5)
        self.assertNotIn("F_NUMBER_MISSING", codes(v1["failures"]))
        empty = self.vzh(sents[0], "   ")
        self.assertEqual(empty["verdict"], "fail")
        self.assertIn("F_EMPTY", codes(empty["failures"]))
        self.assertEqual(empty["edit_map"]["edits_total"], 1)

    def test_demo_four_cases_and_docx_roundtrip(self):
        out = self.tmp / "demo"
        r = run_cli("demo", out)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-1500:])
        summary = json.loads((out / "demo_summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["catalog"], "tells-v3")
        self.assertEqual(summary["policy_version"], "rw-policy-v3")
        self.assertEqual([c["case_id"] for c in summary["cases"]],
                         ["SYN-ZH-01", "SYN-EN-01", "SYN-ADV-01", "SYN-STRESS-01"])
        cases = {c["case_id"]: {r["method"]: r for r in c["rows"]} for c in summary["cases"]}
        zh = cases["SYN-ZH-01"]["curated"]
        self.assertEqual((zh["pass"], zh["needs_review"], zh["fail"], zh["kept"]), (8, 0, 0, 1))
        self.assertEqual(zh["tell_before_mean"], 30.5)
        self.assertEqual(zh["tell_after_mean"], 0.0)
        self.assertEqual(zh["hits_after"], 0)
        self.assertEqual(zh["information_recall_mean"], 0.874)
        self.assertEqual(zh["protected_total"], 51)
        self.assertEqual((zh["highlight_resolved"], zh["highlight_total"]), (13, 13))
        self.assertEqual(zh["edits_mean"], 2.6)
        en = cases["SYN-EN-01"]["curated"]
        self.assertEqual((en["pass"], en["fail"], en["kept"]), (3, 0, 0))
        self.assertEqual(en["tell_before_mean"], 76.0)
        self.assertEqual(en["tell_after_mean"], 0.0)
        self.assertEqual(en["information_recall_mean"], 0.81)
        self.assertEqual(en["protected_total"], 19)
        self.assertEqual((en["highlight_resolved"], en["highlight_total"]), (7, 7))
        adv = cases["SYN-ADV-01"]["curated"]
        self.assertEqual((adv["pass"], adv["needs_review"], adv["fail"], adv["kept"]), (8, 0, 0, 1))
        self.assertEqual(adv["tell_before_mean"], 43.2)
        self.assertEqual(adv["tell_after_mean"], 0.0)
        self.assertEqual(adv["hits_after"], 0)
        self.assertEqual(adv["information_recall_mean"], 0.979)
        self.assertEqual(adv["max_protected_touch"], 0)
        self.assertEqual((adv["highlight_resolved"], adv["highlight_total"]), (13, 13))
        self.assertEqual(adv["warn_items"], 0)
        st = cases["SYN-STRESS-01"]["curated"]
        self.assertEqual((st["pass"], st["needs_review"], st["fail"], st["kept"]), (7, 0, 0, 1))
        self.assertEqual(st["tell_before_mean"], 24.8)
        self.assertEqual(st["tell_after_mean"], 0.0)
        self.assertEqual(st["information_recall_mean"], 0.951)
        self.assertEqual(st["protected_total"], 69)
        self.assertEqual((st["highlight_resolved"], st["highlight_total"]), (12, 12))
        self.assertEqual(st["warn_items"], 0)
        for cid in ("SYN-ZH-01", "SYN-EN-01", "SYN-ADV-01", "SYN-STRESS-01"):
            self.assertIn("polish", cases[cid])
            self.assertEqual(cases[cid]["polish"]["fail"], 0, msg=cid)
            self.assertEqual(cases[cid]["polish"]["max_protected_touch"], 0, msg=cid)
        for cid, want_fail in (("SYN-ADV-01", 7), ("SYN-STRESS-01", 6)):
            fl = cases[cid]["flawed"]
            self.assertEqual(fl["fail"], want_fail)
            self.assertGreater(fl["fail_items"], 0)
        self.assertEqual(cases["SYN-ADV-01"]["naive"]["pass"], 7)
        self.assertEqual(cases["SYN-STRESS-01"]["flawed+guarded回退"]["fail"], 0)
        self.assertEqual(cases["SYN-ZH-01"]["flawed"]["fail"], 6)
        checks = summary["checks"]
        entries = {e["case_id"]: e for e in checks["flawed_expected_fail_codes"]}
        self.assertEqual(set(entries), {"SYN-ZH-01", "SYN-ADV-01", "SYN-STRESS-01"})
        for cid, e in entries.items():
            self.assertEqual(e["missing"], [], msg=cid)
            self.assertTrue(set(e["expected"]).issubset(set(e["observed"])), msg=cid)
        self.assertIn("F_EXAMPLE_ERASED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_ORDER_REVERSED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_CITATION_MOVED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_NEGATION_CLASS_DROPPED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_CN_NUM_MISSING", entries["SYN-STRESS-01"]["observed"])
        self.assertIn("F_CN_NUM_ADDED", entries["SYN-STRESS-01"]["observed"])
        self.assertIn("F_QUOTE_CHANGED", entries["SYN-STRESS-01"]["observed"])
        self.assertIn("F_DEFINITION_DROPPED", entries["SYN-STRESS-01"]["observed"])
        self.assertIn("F_BOUNDARY_DROPPED", entries["SYN-ZH-01"]["observed"])
        self.assertIn("F_STATUS_PLAN_ERASED", entries["SYN-ZH-01"]["observed"])
        rt = checks["docx_roundtrip"]
        self.assertTrue(rt)
        self.assertTrue(all(rt.values()), msg=str(rt))
        for tag in ("adv", "stress"):
            res = json.loads((out / f"result_{tag}_curated.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "成功")
            self.assertEqual(rw_verify.check_contract(res), [])
            self.assertEqual(res["result"]["summary"]["protected_touch_total"], 0)
            self.assertGreater(res["result"]["summary"]["edits_total"], 0)
            self.assertGreater(res["result"]["summary"]["information_recall_mean"], 0.9)
        fb = json.loads((out / "result_stress_fallback.json").read_text(encoding="utf-8"))
        self.assertEqual(fb["result"]["summary"]["fail"], 0)
        self.assertIn("U_FALLBACK_USED", [u["code"] for u in fb["uncertainties"]])


class TestTellsV2(BaseCase):
    def test_new_zh_and_en_rules(self):
        zh = {
            "zh_transition": "与此同时，生物炭降低了有效态镉浓度。",
            "zh_in_depth": "本文系统分析了钝化机制。",
            "zh_notonly": "该方法不仅降低了成本，而且提高了效率。",
            "zh_promise": "本试验以期为工程应用提供参考。",
            "zh_generalize": "该结论可推广到所有酸性土壤。",
        }
        for rule, text in zh.items():
            rules = {h["rule"] for h in rw_tells.analyze(text, "zh")["hits"]}
            self.assertIn(rule, rules, msg=text)
        en = {
            "en_hedge_frame": "It is generally believed that the pattern holds.",
            "en_in_depth": "We systematically analysed the transcripts.",
            "en_generalize": "The finding can be applied to all university settings.",
            "en_sequence": "Firstly, we coded the data.",
        }
        for rule, text in en.items():
            rules = {h["rule"] for h in rw_tells.analyze(text, "en")["hits"]}
            self.assertIn(rule, rules, msg=text)
        seq = [h for h in rw_tells.analyze("Firstly, we coded the data.", "en")["hits"] if h["rule"] == "en_sequence"][0]
        self.assertTrue(seq["deletable"])
        self.assertIn("F_ORDER_REVERSED", seq["directive"])
        self.assertEqual(rw_tells.CATALOG_VERSION, "tells-v3")

    def test_overclaim_downgrade_is_allowed(self):
        orig = "该结论可推广到所有酸性土壤，并显著提高作物产量。"
        rw = "该结论可推广到供试的酸性土壤，并提高了作物产量。"
        v = self.vzh(orig, rw)
        self.assertEqual(v["verdict"], "pass", msg=str(v["failures"]) + str(v["warnings"]))
        self.assertEqual([h["rule"] for h in v["hits_before"]], ["zh_generalize"])
        self.assertEqual(v["hits_after"], [])


class TestTellsV3(BaseCase):
    def test_v3_zh_and_en_rules(self):
        zh = {
            "zh_attention": "该结果受到了广泛关注。",
            "zh_both_sides": "任务一方面提升了效率，另一方面增加了成本。",
            "zh_insight_plain": "该结果为后续研究提供了参考。",
            "zh_summary": "总体来看，该方法有效。",
            "zh_further": "进一步地，我们扩大了样本。",
        }
        for rule, text in zh.items():
            rules = {h["rule"] for h in rw_tells.analyze(text, "zh")["hits"]}
            self.assertIn(rule, rules, msg=text)
        both = [h for h in rw_tells.analyze("任务一方面提升了效率，另一方面增加了成本。", "zh")["hits"] if h["rule"] == "zh_both_sides"][0]
        self.assertFalse(both["deletable"])
        further = [h for h in rw_tells.analyze("进一步地，我们扩大了样本。", "zh")["hits"] if h["rule"] == "zh_further"][0]
        self.assertTrue(further["deletable"])
        en = {
            "en_attention": "This has attracted widespread attention.",
            "en_obvious": "The tool is easy to use and it is clear that it works.",
            "en_worth_noting": "It is important to note that the sample was small.",
        }
        for rule, text in en.items():
            rules = {h["rule"] for h in rw_tells.analyze(text, "en")["hits"]}
            self.assertIn(rule, rules, msg=text)
        ana = rw_tells.analyze("总体来看，该结果受到了广泛关注。", "zh")
        self.assertGreater(ana["score"], 0)
        self.assertTrue({"zh_summary", "zh_attention"} <= {h["rule"] for h in ana["hits"]})

    def test_rhythm_profile_and_plan_v3_fields(self):
        long_text = "一。" + "这是一个非常长的句子" * 12 + "。短句。短句。"
        rp = rw_tells.rhythm_profile(long_text, "zh")
        self.assertEqual((rp["lang"], rp["sentences"]), ("zh", 4))
        self.assertEqual(len(rp["long_sentences"]), 1)
        self.assertEqual(rp["long_sentences"][0]["index"], 2)
        self.assertEqual(rp["long_sentences"][0]["length"], 120)
        self.assertIn("短句。", rp["repeated_openers"])
        self.assertEqual(rp["passive_markers"], 0)
        en = rw_tells.rhythm_profile("We coded the transcripts. We coded the notes. We coded the logs.", "en")
        self.assertEqual(en["sentences"], 3)
        self.assertIn("we coded", en["repeated_openers"])
        self.assertEqual(rw_tells.rhythm_profile("The data were analyzed carefully.", "en")["passive_markers"], 1)
        plan = rw_cli.build_plan(self.case_zh, self.policy)
        self.assertEqual(plan["catalog"], "tells-v3")
        self.assertEqual(plan["policy_version"], "rw-policy-v3")
        self.assertEqual(len(plan["quality_bar"]), 5)
        self.assertTrue(any("highlights" in q for q in plan["quality_bar"]))
        self.assertIn("不是交付答案", plan["note"])
        by_id = {t["id"]: t for t in plan["targets"]}
        e02 = by_id["E02"]
        goals = {g["text"]: g for g in e02["highlight_goals"]}
        self.assertTrue(goals)
        self.assertTrue(all(g["matched"] for g in e02["highlight_goals"]))
        self.assertIn("zh_worth_noting", goals["值得注意的是"]["rules"])
        self.assertTrue({"lang", "sentences", "mean_length", "long_sentences", "repeated_openers", "passive_markers"} <= set(e02["rhythm"]))
        joined = "\n".join(e02["rewrite_steps"])
        for word in ("highlights", "polish", "verify", "公式", "边界"):
            self.assertIn(word, joined, msg=word)
        self.assertTrue(e02["highlight_goals"])
        self.assertTrue(e02["protections"])


class TestProtectionV3(BaseCase):
    def test_formula_code_url_extraction(self):
        hard = rw_protect.extract_hard("衍射角为 2θ = 26.6°；模型拟合度 R^2 = 0.86。")
        self.assertEqual([x["token"] for x in hard["formulas"]], ["2θ = 26.6°", "R^2 = 0.86"])
        self.assertEqual([x["token"] for x in rw_protect.extract_hard("运行 `make all` 进行构建。")["code"]], ["`make all`"])
        urls = rw_protect.extract_hard("数据见 https://example.org/data/soil.csv。文献 DOI 为 10.1234/abcd.5678。")["urls"]
        self.assertEqual([x["token"] for x in urls], ["https://example.org/data/soil.csv", "10.1234/abcd.5678"])
        self.assertEqual(rw_protect.extract_hard("没有特殊记号。")["formulas"], [])

    def test_formula_code_url_changes_fail(self):
        orig = "衍射角为 2θ = 26.6°；模型拟合度 R^2 = 0.86。"
        v = self.vzh(orig, "衍射角为 2θ = 26.6°；模型拟合度 R2 = 0.86。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_FORMULA_CHANGED", codes(v["failures"]))
        v = self.vzh(orig, "测得衍射角 2θ = 26.6°，模型拟合度 R^2 = 0.86。")
        self.assertEqual(v["verdict"], "pass", msg=str(v["failures"]) + str(v["warnings"]))
        v = self.vzh(orig, orig)
        self.assertEqual(v["verdict"], "pass")
        self.assertTrue(v["kept"])
        v = self.vzh("运行 `make all` 进行构建。", "运行 make all 进行构建。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_FORMULA_CHANGED", codes(v["failures"]))
        v = self.vzh("数据见 https://example.org/data/soil.csv。", "数据见公开站点。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_URL_CHANGED", codes(v["failures"]))
        v = self.vzh("文献 DOI 为 10.1234/abcd.5678。", "文献 DOI 为 10.1234/abcd.9999。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_URL_CHANGED", codes(v["failures"]))

    def test_negation_classes(self):
        v = self.vzh("除砾石组外，其余填料组的除磷效率均随 HRT 延长而升高。", "其余填料组的除磷效率均随 HRT 延长而升高。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_NEGATION_CLASS_DROPPED", codes(v["failures"]))
        self.assertEqual(v["claims"]["negation_classes"], {"original": ["except"], "rewrite": []})
        v = self.vzh("样本中未发现显著差异。", "样本中有显著差异。")
        self.assertIn("F_NEGATION_CLASS_DROPPED", codes(v["failures"]))
        self.assertEqual(set(v["claims"]["negation_classes"]["original"]), {"absence", "ns"})
        v = self.vzh("该处理不能提高产量。", "该处理无法提高产量。")
        self.assertEqual(v["verdict"], "pass", msg=str(v["failures"]) + str(v["warnings"]))
        self.assertEqual(v["claims"]["negation_classes"], {"original": ["cannot"], "rewrite": ["cannot"]})
        v = self.ven("All groups rose except the control.", "All groups rose.")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_NEGATION_CLASS_DROPPED", codes(v["failures"]))
        self.assertEqual(v["claims"]["negation_classes"]["original"], ["except"])

    def test_causal_consequence_contrast_boundary(self):
        v = self.vzh("施用生物炭导致有效态镉下降。", "施用生物炭后有效态镉下降。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_CAUSAL_DROPPED", codes(v["failures"]))
        self.assertEqual(v["claims"]["causal"], {"original": ["导致"], "rewrite": []})
        v = self.vzh("施用生物炭后有效态镉下降。", "施用生物炭导致有效态镉下降。")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertIn("W_CAUSAL_ADDED", codes(v["warnings"]))
        self.assertEqual(v["claims"]["causal"]["rewrite"], ["导致"])
        v = self.ven("Biochar reduced Cd because it raised pH.", "Biochar reduced Cd and raised pH.")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_CAUSAL_DROPPED", codes(v["failures"]))
        v = self.ven("Biochar reduced Cd and raised pH.", "Biochar reduced Cd because it raised pH.")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertIn("W_CAUSAL_ADDED", codes(v["warnings"]))
        v = self.vzh("因此，该处理更优。", "该处理更优。")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertIn("W_CONSEQ_DROPPED", codes(v["warnings"]))
        self.assertEqual(v["claims"]["consequence"], {"original": ["因此"], "rewrite": []})
        v = self.vzh("该处理更优。", "因此，该处理更优。")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertIn("W_CONSEQ_ADDED", codes(v["warnings"]))
        v = self.ven("The sample was small; therefore the estimates are uncertain.", "The sample was small; the estimates are uncertain.")
        self.assertIn("W_CONSEQ_DROPPED", codes(v["warnings"]))
        v = self.vzh("该处理成本较低。", "该处理成本较低，但效率较高。")
        self.assertEqual(v["verdict"], "needs_review")
        self.assertIn("W_CONTRAST_ADDED", codes(v["warnings"]))
        self.assertEqual(v["claims"]["contrast"], {"original": [], "rewrite": ["但"]})
        v = self.vzh("该处理成本较低，但效率较高。", "该处理成本较低，效率较高。")
        self.assertEqual(v["verdict"], "pass", msg=str(v["failures"]) + str(v["warnings"]))
        self.assertEqual(v["claims"]["contrast"], {"original": ["但"], "rewrite": []})
        v = self.vzh("结论仅适用于本试验条件。", "结论适用于本试验条件。")
        self.assertEqual(v["verdict"], "fail")
        self.assertIn("F_BOUNDARY_DROPPED", codes(v["failures"]))
        self.assertEqual(v["claims"]["boundary"], {"original": ["only_scope"], "rewrite": []})
        v = self.vzh("该结果可解释本试验现象。", "该结果可解释本试验现象，其外推能力有限。")
        self.assertNotEqual(v["verdict"], "fail", msg=str(v["failures"]))
        self.assertEqual(v["claims"]["boundary"], {"original": [], "rewrite": ["generalization"]})

    def test_direction_lexicon_and_reversal(self):
        v = self.vzh("群落变异由 12.4% 提高到 21.7%。", "群落变异由 12.4% 提升到 21.7%。")
        self.assertEqual(v["verdict"], "pass")
        self.assertEqual(v["claims"]["directions"], {"original": ["up"], "rewrite": ["up"]})
        v = self.vzh("有效态镉由 0.43 mg/kg 降至 0.12 mg/kg。", "有效态镉由 0.43 mg/kg 升至 0.12 mg/kg。")
        c = codes(v["failures"])
        self.assertIn("F_DIRECTION_DROPPED", c)
        self.assertIn("F_DIRECTION_ADDED", c)
        self.assertEqual(v["claims"]["directions"], {"original": ["down"], "rewrite": ["up"]})
        v = self.ven("Yield increased by 12%.", "Yield decreased by 12%.")
        c = codes(v["failures"])
        self.assertIn("F_DIRECTION_DROPPED", c)
        self.assertIn("F_DIRECTION_ADDED", c)
        self.assertEqual(v["claims"]["directions"], {"original": ["up"], "rewrite": ["down"]})


class TestPolishAndHighlightsV3(BaseCase):
    def test_polish_mode_rules_and_guards(self):
        zh_orig = "值得注意的是，由于样本量较小的原因，截至目前为止我们已完成全部试验。"
        zh = rw_rewrite.rewrite_text(zh_orig, "polish", self.policy, "zh")
        self.assertEqual(zh["text"], "由于样本量较小，目前我们已完成全部试验。")
        labels = [o["label"] for o in zh["operations"] if o["rule"] == "polish_wordy"]
        self.assertIn("由于X的原因 -> 由于X", labels)
        self.assertIn("截至目前为止 -> 目前", labels)
        v = self.vzh(zh_orig, zh["text"])
        self.assertEqual(v["failures"], [])
        self.assertLess(v["tell_after"], v["tell_before"])
        en = rw_rewrite.rewrite_text("In order to test the effect, we conducted an analysis of the data prior to the survey.", "polish", self.policy, "en")
        self.assertEqual(en["text"], "To test the effect, we analyzed the data before the survey.")
        rules = {o["rule"] for o in en["operations"]}
        self.assertTrue({"polish_wordy", "en_wordy1", "en_wordy10"} <= rules)
        ops = {(o["span"], o["replacement"]) for o in en["operations"] if o["rule"] == "polish_wordy"}
        self.assertIn(("conducted an analysis of", "analyzed"), ops)
        en2 = rw_rewrite.rewrite_text("She made a contribution to the field and performed an analysis of the results.", "polish", self.policy, "en")
        self.assertEqual(en2["text"], "She contributed to the field and analyzed the results.")
        ops2 = {(o["span"], o["replacement"]) for o in en2["operations"] if o["rule"] == "polish_wordy"}
        self.assertEqual(ops2, {("made a contribution to", "contributed to"), ("performed an analysis of", "analyzed")})
        en3 = rw_rewrite.rewrite_text("The method has the ability to reduce error. A considerable number of samples were unusable. We utilized the data at the present time.", "polish", self.policy, "en")
        self.assertEqual(en3["text"], "The method can reduce error. Many samples were unusable. We used the data currently.")
        prot = rw_rewrite.rewrite_text("Keep the phrase `in order to` unchanged in the list.", "polish", self.policy, "en")
        self.assertEqual(prot["text"], "Keep the phrase `in order to` unchanged in the list.")
        self.assertTrue(any(s["action"] == "skip_protected" for s in prot["skipped"]))
        self.assertTrue(rw_rewrite._cue_ok("由于成本较低的原因", "由于成本较低"))
        self.assertFalse(rw_rewrite._cue_ok("用于分析", "用于因此分析"))
        self.assertFalse(rw_rewrite._cue_ok("仅用于分析", "用于分析"))
        self.assertFalse(rw_rewrite._cue_ok("不能用于分析", "能用于分析"))
        for case in (self.case_zh, self.case_en):
            pol = rw_rewrite.rewrite_case(case, "polish", self.policy)["drafts"]
            for t in case["targets"]:
                v = rw_verify.verify_target(t["paragraph"], pol[t["id"]], note=t["note"], policy=self.policy,
                                            lang=case["language"], locked=t["locked"], target_id=t["id"],
                                            highlights=t["highlights"])
                self.assertEqual(v["failures"], [], msg=f"{case['case_id']}:{t['id']}")
                self.assertLessEqual(v["tell_after"], v["tell_before"], msg=f"{case['case_id']}:{t['id']}")

    def test_highlight_resolution_and_exemptions(self):
        orig = "值得注意的是，该结果具有重要意义。"
        v = self.vzh(orig, "该结果具有重要意义。", highlights=["值得注意的是", "具有重要意义"])
        self.assertEqual((v["highlights"]["total"], v["highlights"]["resolved"]), (2, 1))
        self.assertEqual(v["highlights"]["unresolved"], ["具有重要意义"])
        self.assertIn("W_HIGHLIGHT_UNCHANGED", codes(v["warnings"]))
        v = self.vzh(orig, "该结果具有实际意义。", highlights=["值得注意的是", "具有重要意义"])
        self.assertEqual((v["highlights"]["total"], v["highlights"]["resolved"]), (2, 2))
        self.assertEqual(v["highlights"]["unresolved"], [])
        self.assertNotIn("W_HIGHLIGHT_UNCHANGED", codes(v["warnings"]))
        v = self.vzh(orig, orig, highlights=["具有重要意义"])
        self.assertIn("W_HIGHLIGHT_UNCHANGED", codes(v["warnings"]))
        self.assertIn("W_UNCHANGED_TELLS", codes(v["warnings"]))
        v = self.vzh("本中试在 3 座装置中进行。", "本中试在 3 座装置中进行。", note="可原样保留并说明理由", highlights=["本中试"])
        self.assertEqual(v["verdict"], "pass")
        self.assertTrue(v["kept"])
        self.assertEqual(v["highlights"]["unresolved"], ["本中试"])
        self.assertNotIn("W_HIGHLIGHT_UNCHANGED", codes(v["warnings"]))
        case = {"case_id": "CASE-HL", "language": "zh", "title": "", "instructions": "",
                "source": {"kind": "json", "name": "x.json", "sha256": "0" * 64},
                "targets": [{"id": "E01", "paragraph": orig, "highlights": ["值得注意的是"], "locked": [], "note": ""}],
                "locked_paragraphs": [], "warnings": []}
        res = rw_result.build_result(case, {"E01": "该结果具有重要意义。"}, self.policy)
        s = res["result"]["summary"]
        self.assertEqual((s["highlight_total"], s["highlight_resolved"], s["highlight_unresolved"]), (1, 1, 0))
        self.assertIn("高亮表达处理 1/1", res["result"]["deliverables"][0]["fidelity_checklist"]["ai_style_fix"]["summary"])

    def test_keep_hint_is_narrow(self):
        orig = self.zh["E08"]
        for note in ("保留全部实验条件", "请保留数字与术语"):
            v = self.vzh(orig, orig, note=note, target_id="E08")
            self.assertEqual(v["verdict"], "needs_review", msg=note)
            self.assertFalse(v["kept"], msg=note)
            self.assertIn("W_UNCHANGED_TELLS", codes(v["warnings"]), msg=note)
        for note in ("可原样保留并说明理由", "keep as is"):
            v = self.vzh(orig, orig, note=note, target_id="E08")
            self.assertEqual(v["verdict"], "pass", msg=note)
            self.assertTrue(v["kept"], msg=note)
            self.assertTrue(v["kept_reason"])


class TestContractV3(BaseCase):
    def test_result_v3_fields_and_checklist_items(self):
        res = rw_result.build_result(self.case_zh, self.drafts_zh, self.policy)
        self.assertEqual(rw_verify.check_contract(res, self.case_zh, self.policy), [])
        result = res["result"]
        ids = ["E0%d" % i for i in range(1, 9)]
        self.assertEqual(list(result["replacements"]), ids)
        for d in result["deliverables"]:
            self.assertEqual(result["replacements"][d["id"]], d["rewrite"])
        locked = result["locked_paragraphs"]
        self.assertEqual([lp["text"] for lp in locked], [lp["text"] for lp in self.case_zh["locked_paragraphs"]])
        self.assertTrue(all(lp["changed"] is False for lp in locked))
        self.assertEqual(len(result["locked_paragraphs_untouched"]["items"]), 2)
        self.assertEqual(result["pending_review"], [])
        e02 = [d for d in result["deliverables"] if d["id"] == "E02"][0]
        fc = e02["fidelity_checklist"]
        for g, row in fc.items():
            self.assertIsInstance(row["items"], list, msg=g)
            self.assertTrue(row["items"], msg=g)
        self.assertIn("公式/代码/链接", fc["facts_and_terms"]["summary"])
        self.assertIn("因果", fc["evidence_and_claim"]["summary"])
        self.assertIn("边界", fc["evidence_and_claim"]["summary"])
        self.assertIn("高亮表达处理", fc["ai_style_fix"]["summary"])
        self.assertIn("内容单元保持率", fc["scope_and_length"]["summary"])
        row = [r for r in result["fidelity_checklist"] if r["id"] == "E02"][0]
        self.assertEqual(row["highlight_unresolved"], 0)
        self.assertEqual(e02["metrics"]["highlight_unresolved"], 0)
        self.assertGreater(e02["metrics"]["highlight_total"], 0)
        self.assertGreater(e02["metrics"]["highlight_resolved"], 0)

    def test_contract_detects_replacements_and_locked_problems(self):
        res = rw_result.build_result(self.case_zh, self.drafts_zh, self.policy)

        def broken(fn):
            obj = json.loads(json.dumps(res))
            fn(obj)
            return rw_verify.check_contract(obj, self.case_zh, self.policy)

        p = broken(lambda o: o["result"]["replacements"].__setitem__("E02", "被篡改"))
        self.assertTrue(any("replacements[E02]" in x for x in p), p)
        p = broken(lambda o: o["result"]["replacements"].__setitem__("E99", "多出"))
        self.assertTrue(any("未知编号" in x for x in p), p)
        p = broken(lambda o: o["result"]["locked_paragraphs"][0].__setitem__("changed", True))
        self.assertTrue(any("locked_paragraphs.changed" in x for x in p), p)
        p = broken(lambda o: o["result"].__setitem__("locked_paragraphs", o["result"]["locked_paragraphs"][:1]))
        self.assertTrue(any("锁定段落不一致" in x for x in p), p)
        p = broken(lambda o: o["result"].__setitem__("pending_review", "none"))
        self.assertTrue(any("pending_review" in x for x in p), p)
        case = {"case_id": "CASE-P", "language": "zh", "title": "", "instructions": "",
                "source": {"kind": "json", "name": "x.json", "sha256": "0" * 64},
                "targets": [{"id": "E01", "paragraph": "施用生物炭导致有效态镉下降。", "highlights": [], "locked": [], "note": ""}],
                "locked_paragraphs": [], "warnings": []}
        r2 = rw_result.build_result(case, {"E01": "施用生物炭后有效态镉下降。"}, self.policy)
        self.assertEqual(r2["result"]["replacements"], {})
        self.assertTrue(r2["result"]["pending_review"])
        self.assertIn("E01", r2["result"]["pending_review"][0])
        self.assertEqual(r2["status"], "失败")
        self.assertEqual(rw_verify.check_contract(r2, case, self.policy), [])


class TestLoadingV3(BaseCase):
    def test_nested_targets_markup_and_derived_notes(self):
        raw = {
            "task": {
                "meta": {"case_id": "CASE-NEST", "language": "zh", "title": "嵌套样例"},
                "payload": {
                    "readonly": [{"ref": "L01", "text": "锁定段落保持不变。"}],
                    "paragraphs": {
                        "e01": {"body": "值得注意的是，<mark>生物炭</mark>使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。",
                                "note_zh": "去掉开场标签"},
                        "e02": "本试验在 3 座装置中进行，周期为 60 d。",
                    },
                },
            },
            "instructions": "只改写 E01；E02 可原样保留并说明理由。",
        }
        p = self.tmp / "nested.json"
        write_json(p, raw)
        case = rw_io.load_case(p)
        self.assertEqual(case["case_id"], "CASE-NEST")
        self.assertEqual(case["language"], "zh")
        self.assertEqual(case["title"], "嵌套样例")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01", "E02"])
        e01, e02 = case["targets"]
        self.assertEqual(e01["paragraph"], "值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(e01["highlights"], ["生物炭"])
        self.assertEqual(e01["note"], "去掉开场标签")
        self.assertEqual(e02["paragraph"], "本试验在 3 座装置中进行，周期为 60 d。")
        self.assertIn("可原样保留", e02["note"])
        self.assertEqual([lp["text"] for lp in case["locked_paragraphs"]], ["锁定段落保持不变。"])
        self.assertEqual(case["warnings"], [])

    def test_text_markup_and_instruction_notes(self):
        md = self.tmp / "notes.md"
        md.write_text(
            "case_id: CASE-MDV3\n\n[E01] The method has the ability to reduce error.\n\n"
            "未编号的说明段落保持不变。\n\n"
            "[E02] 值得注意的是，==生物炭==使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。\n",
            encoding="utf-8")
        case = rw_io.load_case(md, notes={"E02": "去掉开场标签", "_instructions": "E01 可原样保留并说明理由。"})
        self.assertEqual(case["case_id"], "CASE-MDV3")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01", "E02"])
        e01, e02 = case["targets"]
        self.assertEqual(e01["note"], "E01 可原样保留并说明理由")
        self.assertEqual(e02["highlights"], ["生物炭"])
        self.assertEqual(e02["paragraph"], "值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(e02["note"], "去掉开场标签")
        self.assertEqual([lp["text"] for lp in case["locked_paragraphs"]], ["未编号的说明段落保持不变。"])

    def test_wrapper_rglob_shade_and_nested_refs(self):
        self.assertGreaterEqual(len(rw_io.SHADE_VALUES), 12)
        self.assertIn("fff59d", rw_io.SHADE_VALUES)
        deep = self.tmp / "nested" / "deep"
        deep.mkdir(parents=True)
        make_docx(deep / "manuscript with space.docx", [
            [("E01: ", False), ("值得注意的是，", True), ("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。", False)],
            [("锁定段落。", False)],
        ], shade_fill="FFF59D")
        wrapper = self.tmp / "wr.json"
        write_json(wrapper, {"task": {"meta": {"case_id": "CASE-RGL", "language": "zh"},
                                      "input": {"docx": "moved/manuscript with space.docx"}}})
        case = rw_io.load_case(wrapper)
        self.assertEqual(case["case_id"], "CASE-RGL")
        self.assertEqual(case["source"]["kind"], "docx")
        self.assertEqual(case["source"]["name"], "manuscript with space.docx")
        self.assertEqual(case["source"]["wrapper"], "wr.json")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01"])
        self.assertEqual(case["targets"][0]["highlights"], ["值得注意的是，"])
        self.assertEqual([lp["text"] for lp in case["locked_paragraphs"]], ["锁定段落。"])


class TestP01DevCaseV3(BaseCase):
    def test_p01_assets_and_run_record(self):
        case = rw_io.load_case(ASSETS / "p01_dev_case.json")
        self.assertEqual(case["case_id"], "P01-SYN-EDU-01")
        self.assertEqual(case["language"], "zh")
        self.assertEqual([t["id"] for t in case["targets"]], ["E0%d" % i for i in range(1, 10)])
        self.assertEqual([lp["ref"] for lp in case["locked_paragraphs"]], ["L01", "L02"])
        self.assertIn("自造虚构", case["title"])
        self.assertIn("自造虚构", case["instructions"])
        self.assertEqual(case["warnings"], [])
        drafts = rw_io.load_drafts(ASSETS / "p01_dev_drafts.json", case["case_id"])
        self.assertEqual(sorted(drafts), ["E0%d" % i for i in range(1, 10)])
        self.assertEqual(drafts["E01"], case["targets"][0]["paragraph"])
        v = rw_verify.verify_case(case, drafts, self.policy)
        self.assertEqual(v["counts"], {"targets": 9, "pass": 9, "needs_review": 0, "fail": 0, "kept": 1})
        self.assertEqual(sum(len(r["warnings"]) for r in v["results"]), 0)
        self.assertEqual([r["target_id"] for r in v["results"] if r["kept"]], ["E01"])
        self.assertEqual(sum(r["highlights"]["total"] for r in v["results"]), 18)
        self.assertEqual(sum(r["highlights"]["resolved"] for r in v["results"]), 18)
        res = rw_result.build_result(case, drafts, self.policy, source_cmd="rewrite.py run")
        self.assertEqual(res["status"], "成功")
        self.assertEqual(rw_verify.check_contract(res, case, self.policy), [])
        rw_io.write_json(res, self.tmp / "result.json")
        out_sha = rw_io.sha256_bytes((self.tmp / "result.json").read_bytes())
        rec = rw_io.load_json_file(ASSETS / "p01_dev_run_record.json")
        self.assertEqual(rec["output"]["sha256"], out_sha)
        self.assertEqual(rec["evidence"]["result_sha256"], out_sha)
        self.assertEqual(rec["tool"], "writing-rewrite")
        self.assertEqual(rec["command"], "rewrite.py run")
        self.assertEqual(rec["case_id"], "P01-SYN-EDU-01")
        self.assertEqual(rec["input"]["name"], "p01_dev_case.json")
        self.assertEqual(rec["input"]["sha256"], rw_io.sha256_bytes((ASSETS / "p01_dev_case.json").read_bytes()))
        self.assertEqual(rec["config"], {"policy_version": "rw-policy-v3", "catalog": "tells-v3", "fallback": None,
                                         "input": "p01_dev_case.json", "notes": None})
        self.assertEqual(rec["process"]["steps"], ["inspect", "plan", "drafts", "assemble", "contract"])
        self.assertEqual(rec["process"]["command"], "rewrite.py run")
        self.assertTrue(rec["process"]["deterministic"])
        self.assertFalse(rec["process"]["external_lookup"])
        self.assertIn("python", rec["runtime"])
        self.assertIsNone(rec["model"]["name"])
        self.assertIsNone(rec["operator"])
        self.assertEqual(rec["output"]["name"], "result.json")
        self.assertEqual(rec["output"]["status"], "成功")
        self.assertEqual(rec["output"]["counts"], {"targets": 9, "pass": 9, "needs_review": 0, "fail": 0, "kept": 1, "fallback_used": 0})
        self.assertEqual(rec["output"]["summary"]["highlight_total"], 18)
        self.assertEqual(rec["output"]["summary"]["highlight_resolved"], 18)
        self.assertEqual(rec["output"]["summary"]["highlight_unresolved"], 0)
        self.assertEqual(rec["output"]["summary"]["tell_after_mean"], 0.0)
        self.assertEqual(rec["output"]["summary"]["edits_total"], 28)
        self.assertEqual(rec["output"]["summary"]["protected_touch_total"], 0)
        self.assertEqual(rec["evidence"]["plan"], "plan.json")
        self.assertEqual(rec["evidence"]["drafts_used"], "drafts_used.json")
        self.assertEqual(rec["evidence"]["result"], "result.json")
        self.assertEqual(rec["evidence"]["run_record"], "run_record.json")
        self.assertEqual(rec["status"], "成功")
        self.assertEqual(rec["steps"], rec["process"]["steps"])
        self.assertEqual(rec["warnings"], [])
        self.assertEqual(rec["missing"]["pending_review_targets"], [])
        self.assertTrue(rec["missing"]["human_drafts"])
        self.assertTrue(rec["missing"]["note"])
        self.assertTrue(rec["deterministic"])
        self.assertFalse(rec["external_lookup"])
        result = res["result"]
        self.assertEqual([lp["text"] for lp in result["locked_paragraphs"]], [lp["text"] for lp in case["locked_paragraphs"]])
        self.assertEqual(list(result["replacements"]), ["E0%d" % i for i in range(1, 10)])
        self.assertEqual(result["pending_review"], [])
        doc = (SKILL / "references" / "p01_dev_run.md").read_text(encoding="utf-8")
        self.assertIn("自造样例", doc)
        self.assertIn("p01_dev_case.json", doc)
        self.assertIn("p01_dev_run_record.json", doc)
        self.assertIn(rec["output"]["sha256"][:12], doc)


class TestPackageHygieneV3(BaseCase):
    ALLOWED_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex", ".py", ".sh", ".js", ".html", ".css", ".svg"}
    FORBIDDEN_EXT = {".pyc", ".pyo", ".jsonl", ".zip", ".png", ".jpg", ".jpeg", ".pdf", ".docx", ".pptx", ".xlsx"}
    BANNED = [
        r"(?<![A-Za-z])[A-Za-z]:[\\/]", r"/mnt/e", r"/home/", r"/users/", r"\\Users\\", r"\\document\\",
        r"\.local/share/", r"@hotmail", r"@outlook", r"TOKEN=", r"PASSWORD=", r"sk-[A-Za-z0-9]{16,}",
        r"PRIVATE KEY", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    ]

    def test_skill_package_limits_and_hygiene(self):
        files = sorted(p for p in SKILL.rglob("*") if p.is_file())
        self.assertLessEqual(len(files), 50)
        self.assertGreaterEqual(len(files), 2)
        total = 0
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertNotIn("__pycache__", rel)
            self.assertNotIn(p.suffix.lower(), self.FORBIDDEN_EXT, msg=rel)
            self.assertIn(p.suffix.lower(), self.ALLOWED_EXT, msg=rel)
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, msg=rel)
            total += len(data)
            text = data.decode("utf-8")
            for pat in self.BANNED:
                self.assertIsNone(re.search(pat, text), msg=f"{rel}: {pat}")
        self.assertLessEqual(total, 2 * 1024 * 1024)
        names = {p.relative_to(SKILL).as_posix() for p in files}
        for name in ("SKILL.md", "SUBMISSION.md", "LICENSE.txt", "GITHUB_URL.txt", "agents/openai.yaml",
                     "assets/policy.json", "assets/p01_dev_case.json", "assets/p01_dev_drafts.json",
                     "assets/p01_dev_run_record.json", "references/p01_dev_run.md", "scripts/rewrite.py"):
            self.assertIn(name, names, msg=name)

    def test_skill_frontmatter_and_submission_sections(self):
        skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        front = skill_md.split("---", 2)[1]
        self.assertRegex(front, r"(?m)^name:\s*writing-rewrite\s*$")
        lines = front.splitlines()
        desc_idx = [i for i, line in enumerate(lines) if line.startswith("description:")]
        self.assertEqual(len(desc_idx), 1)
        first = lines[desc_idx[0]].split(":", 1)[1].strip()
        desc_parts = [] if first in {"", ">", ">-", "|", "|-"} else [first]
        for line in lines[desc_idx[0] + 1:]:
            if line.startswith((" ", "\t")):
                desc_parts.append(line.strip())
            else:
                break
        desc_text = " ".join(desc_parts)
        self.assertTrue(re.search(r"[\u4e00-\u9fff]", desc_text), msg=desc_text[:80])
        self.assertGreater(len(desc_text), 40)
        for word in ("tells-v3", "rw-policy-v3", "W_HIGHLIGHT_UNCHANGED", "F_BOUNDARY_DROPPED", "polish", "自造样例"):
            self.assertIn(word, skill_md, msg=word)
        for word in ("drafts.json", "polish_generated", "不得直接交付", "交付前自检"):
            self.assertIn(word, skill_md, msg=word)
        self.assertNotIn("可选加分", skill_md)
        sub = (SKILL / "SUBMISSION.md").read_text(encoding="utf-8")
        for head in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(head, sub)
        self.assertIn("自造样例，不代表官方评分", sub)
        for word in ("tells-v3", "rw-policy-v3", "P01", "verify"):
            self.assertIn(word, sub, msg=word)

    def test_scripts_run_from_other_cwd(self):
        r = run_cli("inspect", ASSETS / "demo_case_zh.json", cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-600:])
        self.assertIn("SYN-ZH-01", r.stdout)
        out = self.tmp / "polish.json"
        r = run_cli("draft", ASSETS / "demo_case_zh.json", out, cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-600:])
        self.assertIn("polish", r.stdout)
        self.assertTrue(out.is_file())


class TestRobustInputsV4(BaseCase):
    STRICT_NS = "http://purl.oclc.org/ooxml/wordprocessingml/main"

    def _strict_docx(self, path):
        def run(text, hl=False):
            rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ""
            return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, text)
        p1 = '<w:p>%s%s%s</w:p>' % (run("e01："), run("值得注意的是，", True), run("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。"))
        p2 = '<w:p>%s</w:p>' % run("E-02")
        p3 = ('<w:p><w:pPr><w:rPr><w:highlight w:val="yellow"/></w:rPr></w:pPr>%s%s</w:p>'
              % (run("综上所述，"), run("施用石灰使交换性铝由 3.2 cmol/kg 降至 0.8 cmol/kg。")))
        cell = '<w:tc><w:p>%s%s</w:p></w:tc>' % (run("E03："), run("秸秆覆盖使表层含水率由 18% 升至 26%。"))
        tbl = '<w:tbl><w:tr>%s</w:tr></w:tbl>' % cell
        lock = '<w:p>%s</w:p>' % run("锁定段落原文保持不变。")
        xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<w:document xmlns:w="%s"><w:body>%s%s%s%s%s</w:body></w:document>'
               % (self.STRICT_NS, p1, p2, p3, tbl, lock))
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("word/document.xml", xml.encode("utf-8"))

    def _make_docx_with_highlight(self, path):
        make_docx(path, [
            [("E01：", False), ("值得注意的是，", True), ("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。", False)],
            [("锁定段落保持不变。", False)],
        ])

    def test_docx_strict_namespace_table_id_only_and_mark(self):
        path = self.tmp / "strict_sample.docx"
        self._strict_docx(path)
        case = rw_io.load_case(path)
        self.assertEqual(case["case_id"], "strict_sample")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01", "E02", "E03"])
        e1, e2, e3 = case["targets"]
        self.assertEqual(e1["paragraph"], "值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(e1["highlights"], ["值得注意的是，"])
        self.assertEqual(e2["paragraph"], "综上所述，施用石灰使交换性铝由 3.2 cmol/kg 降至 0.8 cmol/kg。")
        self.assertEqual(e2["highlights"], [e2["paragraph"]])
        self.assertEqual(e3["paragraph"], "秸秆覆盖使表层含水率由 18% 升至 26%。")
        self.assertTrue(any(w.startswith("W_NO_HIGHLIGHT") and "E03" in w for w in case["warnings"]))
        self.assertEqual([lp["text"] for lp in case["locked_paragraphs"]], ["锁定段落原文保持不变。"])
        self.assertEqual(case["language"], "zh")
        pdoc = self.tmp / "mark_prefix.docx"
        def _run(text, hl=False):
            rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ""
            return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, text)
        body = '<w:p><w:pPr><w:rPr><w:highlight w:val="yellow"/></w:rPr></w:pPr>%s%s</w:p>' % (
            _run("E01："), _run("值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。"))
        xml2 = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (self.STRICT_NS, body))
        with zipfile.ZipFile(pdoc, "w") as zf:
            zf.writestr("word/document.xml", xml2.encode("utf-8"))
        c2 = rw_io.load_case(pdoc)
        self.assertEqual(c2["targets"][0]["paragraph"], "值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(c2["targets"][0]["highlights"], [c2["targets"][0]["paragraph"]])

    def test_wrapper_base64_skip_and_fallback(self):
        import base64
        src = self.tmp / "real.docx"
        self._make_docx_with_highlight(src)
        raw_bytes = src.read_bytes()
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        wdir = self.tmp / "b64"
        wdir.mkdir()
        w1 = wdir / "input.json"
        write_json(w1, {"case_id": "CASE-B64", "lang": "zh", "docx_base64": b64})
        case = rw_io.load_case(w1)
        self.assertEqual(case["case_id"], "CASE-B64")
        self.assertEqual(case["source"]["kind"], "docx")
        self.assertEqual([t["id"] for t in case["targets"]], ["E01"])
        self.assertEqual(case["targets"][0]["highlights"], ["值得注意的是，"])
        self.assertEqual(case["source"]["wrapper"], "input.json")

        sdir = self.tmp / "skip"
        (sdir / "materials").mkdir(parents=True)
        (sdir / "materials" / "actual.docx").write_bytes(raw_bytes)
        w2 = sdir / "case_skip.json"
        write_json(w2, {"case_id": "CASE-SKIP", "files": ["missing.docx", "actual.docx"]})
        case2 = rw_io.load_case(w2, search_root=sdir)
        self.assertEqual(case2["case_id"], "CASE-SKIP")
        self.assertEqual(case2["source"]["name"], "actual.docx")
        self.assertTrue(any(w.startswith("W_WRAPPER_USED") for w in case2["warnings"]))
        self.assertTrue(any(w.startswith("W_WRAPPER_MULTI") for w in case2["warnings"]))

        fdir = self.tmp / "fallback"
        fdir.mkdir()
        (fdir / "only_material.docx").write_bytes(raw_bytes)
        w3 = fdir / "input.json"
        write_json(w3, {"case_id": "CASE-FB", "docx": "gone.docx"})
        case3 = rw_io.load_case(w3, search_root=fdir)
        self.assertEqual(case3["source"]["name"], "only_material.docx")
        self.assertTrue(any(w.startswith("W_WRAPPER_FALLBACK") for w in case3["warnings"]))

    def test_output_contract_backfill_and_validation(self):
        cdir = self.tmp / "con"
        cdir.mkdir()
        self._make_docx_with_highlight(cdir / "material.docx")
        contract = {"properties": {
            "case_id": {"type": "string"},
            "summary_note": {"type": "string"},
            "rewrite_diff": {"type": "array"},
            "meta": {"type": "object", "properties": {"count": {"type": "integer"}, "label": {"type": "string"}}},
            "language": {"type": "string"},
            "status_label": {"type": "string"},
        }}
        w = cdir / "input.json"
        write_json(w, {"case_id": "CASE-CONTRACT", "language": "zh", "docx": "material.docx", "output_contract": contract})
        case = rw_io.load_case(w)
        self.assertIn("output_contract", case)
        self.assertEqual([f["name"] for f in case["output_contract"]["fields"]],
                         ["case_id", "summary_note", "rewrite_diff", "meta", "language", "status_label"])
        drafts = rw_rewrite.rewrite_case(case, "polish", self.policy)["drafts"]
        res = rw_result.build_result(case, drafts, self.policy, source_cmd="rewrite.py run")
        self.assertEqual(rw_verify.check_contract(res, case, self.policy), [])
        self.assertEqual(res["summary_note"], "")
        self.assertEqual(res["status_label"], "")
        self.assertIsInstance(res["rewrite_diff"], list)
        self.assertEqual(res["rewrite_diff"][0]["id"], "E01")
        self.assertEqual(res["meta"], {"count": 0, "label": ""})
        self.assertEqual(res["language"], "zh")
        oc = res["evidence"]["output_contract"]
        self.assertTrue(oc["found"])
        self.assertIn("summary_note", oc["defaulted"])
        self.assertIn("rewrite_diff", oc["filled"])
        self.assertIn("meta.count", oc["defaulted"])
        self.assertIn("case_id", oc["mapped"])
        self.assertIn("U_CONTRACT_DEFAULT", codes(res["uncertainties"]))
        self.assertIn("U_CONTRACT_FILL", codes(res["uncertainties"]))
        res2 = json.loads(json.dumps(res, ensure_ascii=False))
        del res2["summary_note"]
        res2["rewrite_diff"] = "oops"
        res2["meta"]["count"] = "many"
        joined = "；".join(rw_verify.check_contract(res2, case, self.policy))
        self.assertIn("输出契约要求顶层字段 summary_note 缺失", joined)
        self.assertIn("输出契约字段 rewrite_diff 类型应为 array", joined)
        self.assertIn("输出契约字段 meta.count 类型应为 number", joined)


class TestRobustInputsV4b(BaseCase):
    def _make_hl_docx(self, path):
        make_docx(path, [
            [("E01：", False), ("值得注意的是，", True), ("生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。", False)],
            [("锁定段落保持不变。", False)],
        ])

    def test_requirements_doc_contract_and_run_contract_output(self):
        proj = self.tmp / "proj"
        (proj / "common").mkdir(parents=True)
        cdir = proj / "cases" / "C07"
        cdir.mkdir(parents=True)
        (proj / "common" / "output-requirements.md").write_text(
            "输出必须包含 case_id、result、evidence、status、status_detail、uncertainties 字段。\n", encoding="utf-8")
        (cdir / "material.md").write_text("[E01] 值得注意的是，生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。\n", encoding="utf-8")
        w = cdir / "input.json"
        write_json(w, {"case_id": "CASE-REQ-07", "language": "zh", "file": "material.md"})
        case = rw_io.load_case(w)
        self.assertEqual(case["output_contract"]["source"], "requirements:output-requirements.md")
        self.assertEqual([f["name"] for f in case["output_contract"]["fields"]],
                         ["case_id", "result", "evidence", "status", "status_detail", "uncertainties"])
        out = self.tmp / "req_out" / "result.json"
        work = self.tmp / "req_work"
        r = run_cli("run", "--input", cdir, "--output", out, "--work", work)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-800:])
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["case_id"], "CASE-REQ-07")
        oc = res["evidence"]["output_contract"]
        self.assertTrue(oc["found"])
        self.assertEqual(len(oc["mapped"]), 6)
        self.assertEqual(oc["unmatched"] if "unmatched" in oc else [], [])
        self.assertIn("输出契约", r.stdout)
        self.assertEqual(rw_verify.check_contract(res, case, self.policy), [])

    def test_run_nested_discovery_locate_and_honest_fallback(self):
        inp = self.tmp / "input"
        cdir = inp / "environment" / "cases" / "C01"
        cdir.mkdir(parents=True)
        self._make_hl_docx(cdir / "material.docx")
        write_json(cdir / "input.json", {
            "case_id": "C01", "language": "zh", "docx": "material.docx",
            "output_contract": {"properties": {"case_id": {"type": "string"}, "notes": {"type": "string"},
                                                "rewrite_diff": {"type": "array"}}},
        })
        (inp / "task.md").write_text("# task", encoding="utf-8")
        r = run_cli("locate", inp)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-600:])
        self.assertIn("candidates=1", r.stdout)
        self.assertIn("environment/cases/C01/input.json", r.stdout)
        self.assertIn("contract=case_id,notes,rewrite_diff", r.stdout)
        self.assertIn("materials=material.docx", r.stdout)
        self.assertIn("辅助材料", r.stdout)
        self.assertIn("推荐: environment/cases/C01/input.json", r.stdout)
        out = self.tmp / "n_out" / "result.json"
        work = self.tmp / "n_work"
        r = run_cli("run", str(inp), "--output", out, "--work", work)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-1200:])
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["case_id"], "C01")
        self.assertEqual(res["status"], "成功")
        self.assertIn("notes", res)
        self.assertIn("成功", res["notes"])
        self.assertIsInstance(res["rewrite_diff"], list)
        self.assertEqual(res["rewrite_diff"][0]["id"], "E01")
        self.assertTrue(res["evidence"]["output_contract"]["found"])
        self.assertIn("输出契约", r.stdout)

        out2 = self.tmp / "fb_out" / "result.json"
        work2 = self.tmp / "fb_work"
        r = run_cli("run", "--input", self.tmp / "nope", "--output", out2, "--work", work2)
        self.assertEqual(r.returncode, 2)
        self.assertIn("错误[E_FILE]", r.stdout + r.stderr)
        self.assertIn("已写出诚实兜底结果", r.stdout)
        self.assertTrue(out2.is_file())
        res2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(res2["status"], "无法判断")
        self.assertEqual(res2["result"]["deliverables"], [])
        self.assertEqual(res2["result"]["error"]["code"], "E_FILE")
        self.assertIn("E_FILE", res2["result"]["summary"]["fail_codes"])
        uc = codes(res2["uncertainties"])
        self.assertIn("U_INPUT_E_FILE", uc)
        self.assertIn("U_NO_DELIVERABLES", uc)
        rec2 = json.loads((work2 / "run_record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec2["status"], "无法判断")
        self.assertEqual(rec2["error"]["code"], "E_FILE")
        self.assertEqual(rec2["config"], {"policy_version": "rw-policy-v3", "catalog": "tells-v3", "fallback": None,
                                          "input": "nope", "notes": None})

        bad = self.tmp / "badcase" / "C02"
        bad.mkdir(parents=True)
        (bad / "broken.docx").write_bytes(b"not a zip")
        write_json(bad / "input.json", {"case_id": "C02", "docx": "broken.docx"})
        out3 = self.tmp / "bad_out" / "result.json"
        r = run_cli("run", "--input", bad, "--output", out3, "--work", self.tmp / "bad_work")
        self.assertEqual(r.returncode, 2)
        res3 = json.loads(out3.read_text(encoding="utf-8"))
        self.assertEqual(res3["case_id"], "C02")
        self.assertEqual(res3["status"], "失败")
        self.assertEqual(res3["result"]["error"]["code"], "E_DOCX")
        self.assertEqual(len(res3["result"]["deliverables"]), 0)

    def test_zero_arg_defaults_and_positional_path(self):
        captured = {}
        orig = rw_cli.cmd_run

        def fake(args):
            captured["input"] = args.input
            captured["output"] = args.output
            captured["work"] = args.work
            captured["path"] = getattr(args, "path", None)
            return 0

        rw_cli.cmd_run = fake
        try:
            self.assertEqual(rw_cli.main([]), 0)
            self.assertEqual(captured, {"input": "/input", "output": "/app/output/result.json",
                                        "work": "/app/work", "path": None})
            self.assertEqual(rw_cli.main(["some/dir"]), 0)
            self.assertEqual(captured["path"], "some/dir")
            self.assertEqual(rw_cli.main(["run", "--output", str(self.tmp / "x.json")]), 0)
            self.assertEqual(captured["output"], str(self.tmp / "x.json"))
            self.assertIsNone(captured["path"])
        finally:
            rw_cli.cmd_run = orig


class TestRobustInputsV4c(BaseCase):
    def test_run_policy_language_override_and_author_requirements(self):
        inp = self.tmp / "policy_case"
        inp.mkdir()
        (inp / "material.md").write_text(
            "[E01] It is worth noting that biochar lowered Cd from 0.43 mg/kg to 0.12 mg/kg.\n", encoding="utf-8")
        write_json(inp / "input.json", {"case_id": "CASE-LANG", "language": "zh", "file": "material.md"})
        pol1 = self.tmp / "policy_lang.json"
        write_json(pol1, {"language": "en"})
        pol = rw_io.load_policy(pol1)
        self.assertEqual(pol["language"], "en")
        self.assertEqual(pol["policy_version"], "rw-policy-v3")
        out = self.tmp / "p1_out" / "result.json"
        work = self.tmp / "p1_work"
        r = run_cli("run", "--input", inp, "--output", out, "--work", work, "--policy", pol1)
        self.assertEqual(r.returncode, 0, msg=(r.stdout + r.stderr)[-1200:])
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["result"]["language"], "en")
        rec = json.loads((work / "run_record.json").read_text(encoding="utf-8"))
        self.assertTrue(any(w.startswith("W_POLICY_LANGUAGE") for w in rec["warnings"]))
        self.assertEqual(rec["config"]["policy_version"], "rw-policy-v3")

        d2 = self.tmp / "policy_case2"
        d2.mkdir()
        make_docx(d2 / "m.docx", [
            [("E01：", False), ("生物炭使镉浓度", False), ("由 0.43 mg/kg 降至 0.12 mg/kg", True), ("。", False)],
        ])
        write_json(d2 / "input.json", {"case_id": "CASE-REQ", "language": "zh", "docx": "m.docx"})
        pol2 = self.tmp / "policy_req.json"
        req = "E01 可原样保留：这是作者明确要求，保持原样即可"
        write_json(pol2, {"author_requirements": req})
        out2 = self.tmp / "p2_out" / "result.json"
        work2 = self.tmp / "p2_work"
        r2 = run_cli("run", "--input", d2, "--output", out2, "--work", work2, "--policy", pol2)
        self.assertEqual(r2.returncode, 0, msg=(r2.stdout + r2.stderr)[-1200:])
        rec2 = json.loads((work2 / "run_record.json").read_text(encoding="utf-8"))
        self.assertTrue(any(w.startswith("W_POLICY_REQUIREMENTS") for w in rec2["warnings"]))
        res2 = json.loads(out2.read_text(encoding="utf-8"))
        d = res2["result"]["deliverables"][0]
        self.assertEqual(d["note"], req)
        self.assertEqual(d["action"], "keep")
        self.assertEqual(d["rewrite"], "生物炭使镉浓度由 0.43 mg/kg 降至 0.12 mg/kg。")
        self.assertEqual(d["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
