"""Tests for the writing-rewrite skill (synthetic samples only, offline deterministic)."""
import json
import os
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

import rw_io  # noqa: E402
import rw_tells  # noqa: E402
import rw_protect  # noqa: E402
import rw_rewrite  # noqa: E402
import rw_verify  # noqa: E402
import rw_result  # noqa: E402
import rw_diff  # noqa: E402


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def run_cli(*args):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(CLI), *[str(a) for a in args]],
        capture_output=True, text=True, encoding="utf-8", env=env,
    )


def codes(items):
    return [x["code"] for x in items]


def make_docx(path, paragraphs):
    """paragraphs: list of list of (text, yellow_highlight_bool)."""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    def esc(text):
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    body = []
    for runs in paragraphs:
        parts = []
        for text, hl in runs:
            rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ""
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

    def vzh(self, original, rewrite, note="", locked=None, target_id="E01", lang="zh"):
        return rw_verify.verify_target(
            original, rewrite, note=note, policy=self.policy, lang=lang,
            locked=locked, target_id=target_id,
        )

    def ven(self, original, rewrite, note="", locked=None, target_id="E01"):
        return rw_verify.verify_target(
            original, rewrite, note=note, policy=self.policy, lang="en",
            locked=locked, target_id=target_id,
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
        v = self.vzh("群落变异由 12.4% 提高到 21.7%。", "群落变异由 12.4% 提升到 21.7%。")
        self.assertIn("F_DIRECTION_DROPPED", codes(v["failures"]))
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
        self.assertEqual(v["verdict"], "pass")
        self.assertTrue(v["kept"])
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
        self.assertEqual(res["evidence"]["tool"]["policy"], "rw-policy-v2")
        self.assertEqual(res["evidence"]["tool"]["catalog"], "tells-v2")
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
        self.assertEqual(defaults["policy_version"], "rw-policy-v2")
        self.assertEqual(defaults["masked_recall_min"], 0.55)
        self.assertEqual(defaults["edit_map_limit"], 40)
        self.assertEqual(self.policy["policy_version"], "rw-policy-v2")
        case_adv = rw_io.load_case(ASSETS / "demo_case_adv.json")
        drafts_all = rw_io.load_json_file(ASSETS / "demo_drafts.json")
        res = rw_result.build_result(case_adv, drafts_all[case_adv["case_id"]], self.policy)
        self.assertEqual(res["status"], "成功")
        self.assertEqual(res["evidence"]["tool"]["catalog"], "tells-v2")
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
        self.assertEqual(plan["policy_version"], "rw-policy-v2")
        self.assertEqual(plan["catalog"], "tells-v2")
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
        out2 = self.tmp / "out2" / "renamed.json"
        work2 = self.tmp / "work2"
        r2 = run_cli("run", "--input", inp, "--output", out2, "--work", work2)
        self.assertEqual(r2.returncode, 0, msg=(r2.stdout + r2.stderr)[-800:])
        self.assertEqual(out1.read_bytes(), out2.read_bytes())
        rec2 = json.loads((work2 / "run_record.json").read_text(encoding="utf-8"))
        self.assertNotEqual(rec1["output"].pop("name"), None)
        rec2["output"].pop("name")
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
        self.assertEqual(used["source"], "guarded_generated")
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["case_id"], "z")
        self.assertEqual(res["status"], "成功")
        self.assertIn("guarded", r.stdout)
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
        self.assertEqual(summary["catalog"], "tells-v2")
        self.assertEqual(summary["policy_version"], "rw-policy-v2")
        self.assertEqual([c["case_id"] for c in summary["cases"]],
                         ["SYN-ZH-01", "SYN-EN-01", "SYN-ADV-01", "SYN-STRESS-01"])
        cases = {c["case_id"]: {r["method"]: r for r in c["rows"]} for c in summary["cases"]}
        en = cases["SYN-EN-01"]["curated"]
        self.assertEqual((en["pass"], en["fail"]), (3, 0))
        adv = cases["SYN-ADV-01"]["curated"]
        self.assertEqual((adv["pass"], adv["needs_review"], adv["fail"]), (8, 0, 0))
        self.assertEqual(adv["tell_before_mean"], 43.2)
        self.assertEqual(adv["tell_after_mean"], 0.0)
        self.assertEqual(adv["hits_after"], 0)
        self.assertEqual(adv["information_recall_mean"], 0.979)
        self.assertEqual(adv["max_protected_touch"], 0)
        st = cases["SYN-STRESS-01"]["curated"]
        self.assertEqual((st["pass"], st["needs_review"], st["fail"]), (7, 0, 0))
        self.assertEqual(st["tell_before_mean"], 24.8)
        self.assertEqual(st["tell_after_mean"], 0.0)
        self.assertEqual(st["information_recall_mean"], 0.938)
        self.assertEqual(st["protected_total"], 57)
        for cid, want_fail in (("SYN-ADV-01", 7), ("SYN-STRESS-01", 6)):
            fl = cases[cid]["flawed"]
            self.assertEqual(fl["fail"], want_fail)
            self.assertGreater(fl["fail_items"], 0)
        self.assertEqual(cases["SYN-ADV-01"]["naive"]["pass"], 7)
        self.assertEqual(cases["SYN-STRESS-01"]["flawed+guarded回退"]["fail"], 0)
        checks = summary["checks"]
        entries = {e["case_id"]: e for e in checks["flawed_expected_fail_codes"]}
        self.assertEqual(set(entries), {"SYN-ZH-01", "SYN-ADV-01", "SYN-STRESS-01"})
        for cid, e in entries.items():
            self.assertEqual(e["missing"], [], msg=cid)
            self.assertTrue(set(e["expected"]).issubset(set(e["observed"])), msg=cid)
        self.assertIn("F_EXAMPLE_ERASED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_ORDER_REVERSED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_CITATION_MOVED", entries["SYN-ADV-01"]["observed"])
        self.assertIn("F_CN_NUM_MISSING", entries["SYN-STRESS-01"]["observed"])
        self.assertIn("F_QUOTE_CHANGED", entries["SYN-STRESS-01"]["observed"])
        self.assertIn("F_DEFINITION_DROPPED", entries["SYN-STRESS-01"]["observed"])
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
        self.assertEqual(rw_tells.CATALOG_VERSION, "tells-v2")

    def test_overclaim_downgrade_is_allowed(self):
        orig = "该结论可推广到所有酸性土壤，并显著提高作物产量。"
        rw = "该结论可推广到供试的酸性土壤，并提高了作物产量。"
        v = self.vzh(orig, rw)
        self.assertEqual(v["verdict"], "pass", msg=str(v["failures"]) + str(v["warnings"]))
        self.assertEqual([h["rule"] for h in v["hits_before"]], ["zh_generalize"])
        self.assertEqual(v["hits_after"], [])


if __name__ == "__main__":
    unittest.main()
