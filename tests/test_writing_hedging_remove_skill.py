"""Unit tests for the writing-hedging-remove skill (offline, deterministic).

Run from the repository root:
    python -B -m unittest discover -s tests -p "test_writing_hedging_remove_skill.py" -v
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "writing-hedging-remove"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import hx_analyze  # noqa: E402
import hx_case  # noqa: E402
import hx_cli  # noqa: E402
import hx_text  # noqa: E402

DISC = "## Discussion\n\n"


def make_payload(draft, records=None, editorial=None, case_id="t-01", contract=None):
    payload = {"case_id": case_id, "draft": draft}
    if records is not None:
        payload["research_notes"] = records
    if editorial is not None:
        payload["editorial_requirements"] = editorial
    if contract is not None:
        payload["output_contract"] = contract
    return payload


def analyze(draft, records=None, editorial=None, case_id="t-01", contract=None):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "case.json"
        p.write_text(json.dumps(make_payload(draft, records, editorial, case_id, contract), ensure_ascii=False), encoding="utf8")
        case = hx_case.load_case(p)
    plan = hx_analyze.analyze_case(case)
    revised = hx_analyze.apply_plan_to_draft(case["draft"], plan)
    result = hx_analyze.build_result(case, plan, revised)
    return case, plan, revised, result


def item_with(plan, needle):
    hits = [it for it in plan["items"] if needle in it["text"]]
    if len(hits) != 1:
        raise AssertionError("expected exactly one item containing %r, got %d" % (needle, len(hits)))
    return hits[0]


def verify(case, result):
    return hx_cli.verify_result(case, result)


def error_names(report):
    return [e.split(":", 1)[0] for e in report["errors"]]


def run_cli(args):
    cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "hedge_scan.py")] + list(args)
    return subprocess.run(cmd, cwd=str(ROOT), encoding="utf8", capture_output=True)


def load_asset(name):
    return hx_case.load_case(ASSETS / name)


def engine_for(case):
    plan = hx_analyze.analyze_case(case)
    revised = hx_analyze.apply_plan_to_draft(case["draft"], plan)
    return plan, revised, hx_analyze.build_result(case, plan, revised)


class TextLayerTests(unittest.TestCase):
    def test_sentence_splitting_abbrev_and_decimals(self):
        sents = hx_text.split_sentences_with_offsets("We enrolled 60 adults (e.g. aged 18-60) at a 12.4% rate. Next sentence follows.")
        self.assertEqual(len(sents), 2)
        self.assertIn("12.4%", sents[0]["text"])
        self.assertTrue(sents[1]["text"].startswith("Next sentence"))
        zh = hx_text.split_sentences_with_offsets("第一句。第二句！")
        self.assertEqual(len(zh), 2)

    def test_numbers_and_citations_extraction(self):
        text = "Fatigue fell by 12.4% (p = 0.03) in 120 adults (Lee et al., 2021)."
        nums = set(hx_text.extract_numbers(text))
        for n in ("12.4%", "0.03", "120"):
            self.assertIn(n, nums)
        self.assertEqual(list(hx_text.extract_numbers("12.4%")), ["12.4%"])
        self.assertEqual(len(hx_text.extract_citations(text)), 1)


class DecisionEngineTests(unittest.TestCase):
    def test_filler_trim_preserves_fact(self):
        rec = "Fatigue fell by 12.4% in 120 adults (p = 0.03)."
        case, plan, revised, result = analyze(DISC + "It is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n", records={"primary_finding": rec})
        it = item_with(plan, "fatigue fell")
        self.assertEqual(it["action"], "trim")
        self.assertIn("F01", it["rules"])
        self.assertIn("Fatigue fell by 12.4% in 120 adults (p = 0.03).", revised)
        self.assertNotIn("It is important to note", revised)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_rather_than_is_not_trimmed(self):
        sentence = "The pilot used a non-randomized rather than randomized allocation in 40 adults."
        draft = DISC + sentence + "\n"
        case, plan, revised, result = analyze(draft, records={"limitations": sentence})
        it = item_with(plan, "rather than")
        self.assertIn(it["action"], ("keep_clean", "keep_protected", "keep_observe"))
        self.assertIn("rather than randomized", revised)
        self.assertEqual(revised, draft)

    def test_vague_boilerplate_deleted_with_absence_evidence(self):
        draft = DISC + "Adverse events occurred in 8.2% of treated participants and 7.5% of control participants (p = 0.41). The trial enrolled 120 adults across two clinics and followed them for eight weeks. Other unmeasured factors may also have influenced these results.\n"
        rec = {"adverse_events": "Adverse events occurred in 8.2% of treated participants and 7.5% of control participants (p = 0.41).", "participants": "The trial enrolled 120 adults across two clinics and followed them for eight weeks."}
        case, plan, revised, result = analyze(draft, records=rec)
        it = item_with(plan, "unmeasured factors")
        self.assertEqual(it["action"], "delete")
        self.assertTrue(set(it["rules"]) & {"V04", "V05"})
        self.assertNotIn("unmeasured factors", revised)
        self.assertEqual(len(result["result"]["changes"]), 1)
        ch = result["result"]["changes"][0]
        self.assertTrue(any(r.startswith("A") for r in ch["evidence"]))
        srcs = {e["source"] for e in result["evidence"]}
        self.assertIn("absence_check", srcs)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_negative_result_protected(self):
        sentence = "No significant difference in adverse events was observed between groups (8.2% vs 7.5%, p = 0.41)."
        case, plan, revised, result = analyze(DISC + sentence + "\n", records={"negative_result": sentence})
        it = item_with(plan, "adverse events")
        self.assertEqual(it["action"], "keep_protected")
        self.assertIn("negative_result", it["tags"])
        self.assertEqual(revised, DISC + sentence + "\n")
        self.assertEqual(result["result"]["changes"], [])
        self.assertTrue(verify(case, result)["ok"])

    def test_limitation_and_recommendation_protected(self):
        lim = "This was a non-randomized pilot study at a single center with a small sample size of 120 adults."
        rec = "The authors recommend a randomized multicenter trial with a longer follow-up."
        case, plan, revised, result = analyze(DISC + lim + " " + rec + "\n", records={"limitations": lim, "future_work": rec})
        a = item_with(plan, "pilot study")
        b = item_with(plan, "authors recommend")
        self.assertEqual(a["action"], "keep_protected")
        self.assertIn("limitation_design", a["tags"])
        self.assertEqual(b["action"], "keep_protected")
        self.assertIn("recommendation", b["tags"])
        self.assertEqual(revised, case["draft"])
        self.assertTrue(verify(case, result)["ok"])

    def test_record_hint_protects_defensive_sentence(self):
        sentence = "These results should be interpreted with caution."
        _, plan_no, revised_no, _ = analyze(DISC + sentence + "\n", records={"participants": "The pilot enrolled 40 adults."})
        self.assertEqual(item_with(plan_no, "interpreted with caution")["action"], "delete")
        self.assertNotIn(sentence, revised_no)
        case_yes, plan_yes, revised_yes, result_yes = analyze(DISC + sentence + "\n", records={"limitations": sentence})
        it = item_with(plan_yes, "interpreted with caution")
        self.assertIn(it["action"], ("keep_protected", "keep_locked"))
        self.assertIn("limitation_design", it["tags"])
        self.assertIn(sentence, revised_yes)
        self.assertTrue(verify(case_yes, result_yes)["ok"])

    def test_record_matched_fact_only_trimmed(self):
        rec = "At week 8, the mean fatigue score fell by 12.4% in the supplement group and 9.1% in the placebo group (p = 0.03)."
        draft = DISC + "It is important to note that the mean fatigue score fell by 12.4% in the supplement group and 9.1% in the placebo group (p = 0.03).\n"
        case, plan, revised, result = analyze(draft, records={"primary_finding": rec})
        it = item_with(plan, "mean fatigue score")
        self.assertEqual(it["action"], "trim")
        self.assertIn("record_fact", it["tags"])
        self.assertTrue(any(r.startswith("R") for r in it["evidence_refs"]))
        self.assertIn("The mean fatigue score fell by 12.4%", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_overclaim_rewrite_oc1(self):
        sentence = "These findings prove that the supplement is effective for all patients; however, this may not hold in all settings."
        case, plan, revised, result = analyze(DISC + sentence + "\n", records={"primary_finding": "At week 8, fatigue fell by 12.4% in the supplement group."})
        it = item_with(plan, "supplement is effective")
        self.assertEqual(it["action"], "rewrite")
        self.assertEqual(it["rules"], ["OC1"])
        self.assertIn("These findings indicate that the supplement is effective for the patients analyzed.", revised)
        self.assertNotIn("however", revised.lower())
        self.assertNotIn("prove", revised.lower())
        self.assertTrue(verify(case, result)["ok"])

    def test_absolute_proves_rewrite_oc2(self):
        case, plan, revised, result = analyze(DISC + "This proves that the intervention works.\n", records={"participants": "The pilot enrolled 40 adults."})
        it = item_with(plan, "intervention works")
        self.assertEqual(it["action"], "rewrite")
        self.assertEqual(it["rules"], ["OC2"])
        self.assertEqual(it["proposed_text"], "This indicates that the intervention works.")
        self.assertTrue(verify(case, result)["ok"])

    def test_overclaim_unresolved_goes_review(self):
        sentence = "These findings always prove that the supplement works for all patients; however, this may not hold in all settings."
        draft = DISC + sentence + "\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."})
        it = item_with(plan, "always prove")
        self.assertEqual(it["action"], "review")
        self.assertEqual(it["rules"], ["OC1"])
        self.assertTrue(it["uncertainty"])
        self.assertEqual(revised, draft)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("sentence" in u for u in result["uncertainties"]))
        self.assertTrue(verify(case, result)["ok"])

    def test_chinese_draft_trim_delete_and_protect(self):
        draft = "## 讨论\n\n值得注意的是，治疗组疲劳评分下降了12.4%（p = 0.03）。两组不良事件无显著差异（8.2% vs 7.5%，p = 0.41）。这些结果应谨慎解读。\n"
        case, plan, revised, result = analyze(draft, records={"participants": "该预试验入组了40名成人。"})
        trim_it = item_with(plan, "疲劳评分")
        self.assertEqual(trim_it["action"], "trim")
        self.assertIn("C01", trim_it["rules"])
        neg_it = item_with(plan, "不良事件")
        self.assertEqual(neg_it["action"], "keep_protected")
        self.assertIn("negative_result", neg_it["tags"])
        del_it = item_with(plan, "谨慎解读")
        self.assertEqual(del_it["action"], "delete")
        self.assertTrue(any(r.startswith("V") for r in del_it["rules"]))
        self.assertNotIn("值得注意的是", revised)
        self.assertNotIn("谨慎解读", revised)
        self.assertIn("治疗组疲劳评分下降了12.4%", revised)
        rep = verify(case, result)
        self.assertTrue(rep["ok"], rep["errors"])


class EditorialProtectionTests(unittest.TestCase):
    def test_locked_section_kept_verbatim(self):
        draft = (
            "## Discussion\n\n"
            "It is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n\n"
            "## Funding\n\n"
            "It is important to note that this work was supported by Grant Demo-2026-001.\n"
        )
        ed = ["Keep the Funding section verbatim."]
        rec = {"primary_finding": "Fatigue fell by 12.4% in 120 adults (p = 0.03)."}
        case, plan, revised, result = analyze(draft, records=rec, editorial=ed)
        self.assertEqual(item_with(plan, "fatigue fell")["action"], "trim")
        grant = item_with(plan, "Grant Demo-2026-001")
        self.assertEqual(grant["action"], "keep_locked")
        self.assertIn("It is important to note that this work was supported by Grant Demo-2026-001.", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_quote_lock_protects_quoted_sentence(self):
        sentence = "This was a non-randomized pilot study at a single center; the authors wrote \"generalizability is limited by the single-center design\"."
        draft = DISC + "Other unmeasured factors may also have influenced these results. " + sentence + "\n"
        ed = ["Do not alter the quotations in the Limitations paragraph."]
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."}, editorial=ed)
        q = item_with(plan, "generalizability is limited")
        self.assertEqual(q["action"], "keep_locked")
        self.assertIn("single-center design", revised)
        self.assertNotIn("unmeasured factors", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_authorized_scope_limits_edits(self):
        draft = (
            "## Results\n\n"
            "It is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n\n"
            "## Discussion\n\n"
            "It is worth noting that the mean fatigue score fell by 12.4% in 120 adults (p = 0.03).\n"
        )
        ed = ["Revise only the Discussion section; keep all other sections unchanged."]
        rec = {"primary_finding": "The mean fatigue score fell by 12.4% in 120 adults (p = 0.03)."}
        case, plan, revised, result = analyze(draft, records=rec, editorial=ed)
        self.assertEqual(item_with(plan, "fatigue fell")["action"], "keep_out_of_scope")
        self.assertEqual(item_with(plan, "mean fatigue score")["action"], "trim")
        self.assertIn("It is important to note that fatigue fell", revised)
        self.assertIn("The mean fatigue score fell", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_case_loader_aliases_and_materials_dir(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "materials").mkdir()
            (base / "materials" / "draft.md").write_text("## Discussion\n\nIt is important to note that fatigue fell by 12.4%.\n", encoding="utf8")
            (base / "materials" / "records.md").write_text("The pilot enrolled 40 adults.\n", encoding="utf8")
            (base / "materials" / "editorial_notes.md").write_text("Remove only empty framing.\n", encoding="utf8")
            (base / "case.json").write_text(json.dumps({"id": "m-77", "title": "alias test"}), encoding="utf8")
            case = hx_case.load_case(base)
            self.assertEqual(case["case_id"], "m-77")
            self.assertIn("It is important to note", case["draft"])
            self.assertTrue(case["records"])
            self.assertTrue(case["editorial"])
            plan = hx_analyze.analyze_case(case)
            self.assertEqual(item_with(plan, "fatigue fell")["action"], "trim")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "input.json"
            payload = {"caseId": "a-2", "manuscript": "We enrolled 40 adults in the pilot.", "records": [{"text": "We enrolled 40 adults in the pilot."}], "instructions": "Keep records intact."}
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
            case2 = hx_case.load_case(p)
            self.assertEqual(case2["case_id"], "a-2")
            self.assertIn("40 adults", case2["draft"])
            self.assertTrue(case2["records"])
            self.assertTrue(case2["editorial"])

    def test_bad_inputs_raise_case_error(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps({"case_id": "no-draft"}), encoding="utf8")
            with self.assertRaises(hx_case.CaseError):
                hx_case.load_case(p)
            bad = Path(td) / "bad.json"
            bad.write_text("{not json", encoding="utf8")
            with self.assertRaises(hx_case.CaseError) as ctx:
                hx_case.load_case(bad)
            self.assertIn("invalid JSON", str(ctx.exception))
            with self.assertRaises(hx_case.CaseError):
                hx_case.load_case(Path(td) / "missing.json")
            r = run_cli(["inspect", str(p)])
            self.assertEqual(r.returncode, 2)
            self.assertIn("error:", r.stderr)
            r2 = run_cli(["audit", str(bad), "--out", str(Path(td) / "out")])
            self.assertEqual(r2.returncode, 2)
            self.assertIn("invalid JSON", r2.stderr)

    def test_contract_fields_and_case_id_preserved(self):
        contract = {"required_fields": ["case_id", "result", "evidence", "status", "uncertainties", "revised_text", "quality_note"]}
        draft = DISC + "It is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03). No significant difference in adverse events was observed between groups (8.2% vs 7.5%, p = 0.41).\n"
        rec = {"participants": "The pilot enrolled 120 adults.", "negative_result": "No significant difference in adverse events was observed between groups (8.2% vs 7.5%, p = 0.41)."}
        case, plan, revised, result = analyze(draft, records=rec, case_id="contract-01", contract=contract)
        self.assertEqual(result["case_id"], "contract-01")
        for key in contract["required_fields"]:
            self.assertIn(key, result)
        self.assertEqual(result["revised_text"], result["result"]["text"])
        self.assertIsNone(result["quality_note"])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("quality_note" in u for u in result["uncertainties"]))
        rep = verify(case, result)
        self.assertTrue(rep["ok"], rep["errors"])
        names = {c["name"]: c["ok"] for c in rep["checks"]}
        self.assertTrue(names.get("contract_fields"))


class CliAndBaselineTests(unittest.TestCase):
    def test_cli_audit_verify_and_determinism(self):
        case_path = str(ASSETS / "demo_case.json")
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a"
            b = Path(td) / "b"
            r1 = run_cli(["audit", case_path, "--out", str(a)])
            r2 = run_cli(["audit", case_path, "--out", str(b)])
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            for name in ("plan.json", "plan.md", "draft_trimmed.txt", "result.draft.json"):
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)
            v = run_cli(["verify", case_path, str(a / "result.draft.json"), "--report", str(a / "verify.json")])
            self.assertEqual(v.returncode, 0, v.stderr)
            report = json.loads(v.stdout)
            self.assertTrue(report["ok"])
            self.assertEqual(report["errors"], [])
            summary = json.loads(r1.stdout)
            self.assertEqual(summary["case_id"], "demo-hedge-01")
            self.assertEqual(summary["changes"], 5)
            self.assertEqual(summary["status"], "complete")
            tampered = json.loads((a / "result.draft.json").read_text("utf8"))
            tampered["result"]["text"] += "\nExtra claim: response rate was 99.9%.\n"
            tp = Path(td) / "tampered.json"
            tp.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf8")
            v2 = run_cli(["verify", case_path, str(tp)])
            self.assertEqual(v2.returncode, 1)
            rep2 = json.loads(v2.stdout)
            self.assertFalse(rep2["ok"])
            self.assertIn("no_invented_numbers", error_names(rep2))

    def test_naive_baseline_contrast(self):
        case = load_asset("demo_case.json")
        plan, revised, result = engine_for(case)
        naive_text = hx_cli.naive_revise(case["draft"])
        base = hx_cli.baseline_report(case, naive_text)
        self.assertLess(base["protected_kept"], base["protected_total"])
        self.assertLess(base["numbers_kept"], base["numbers_total"])
        self.assertFalse(base["verify_ok"])
        self.assertGreater(base["verify_errors"], 0)
        self.assertTrue(verify(case, result)["ok"])
        kept_prot = sum(1 for it in plan["items"] if it["action"] in ("keep_protected", "trim") and any(t in hx_analyze.PROTECT_TAGS for t in it["tags"]))
        self.assertEqual(base["protected_total"], kept_prot)
        self.assertGreaterEqual(kept_prot, 2)
        self.assertIn("generalizability is limited", revised)
        self.assertNotIn("generalizability is limited", naive_text)

    def test_cli_demo_report_matches_engine(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "demo"
            r = run_cli(["demo", str(out)])
            self.assertEqual(r.returncode, 0, r.stderr)
            rep = json.loads((out / "demo_report.json").read_text("utf8"))
            m = rep["demo-hedge-01"]["method"]
            self.assertTrue(m["verify_ok"])
            self.assertEqual(m["changes"], 5)
            self.assertEqual(m["status"], "complete")
            self.assertEqual(m["stats"]["actionable_after"], 0)
            c = rep["demo-hedge-clean"]["method"]
            self.assertTrue(c["verify_ok"])
            self.assertEqual(c["changes"], 0)
            self.assertFalse(c["stats"]["text_changed"])
            self.assertFalse(rep["demo-hedge-01"]["naive"]["verify_ok"])
            self.assertFalse(rep["demo-hedge-clean"]["naive"]["verify_ok"])
            out2 = Path(td) / "demo2"
            r2 = run_cli(["demo", str(out2)])
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual((out / "demo_report.json").read_bytes(), (out2 / "demo_report.json").read_bytes())


class VerifyFailureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = load_asset("demo_case.json")
        _, _, cls.result = engine_for(cls.case)

    def clone(self):
        return json.loads(json.dumps(self.result))

    def test_verify_detects_facts_and_protected_loss(self):
        res = self.clone()
        neg = "No significant difference in adverse events was observed between groups (8.2% vs 7.5%, p = 0.41). "
        self.assertIn(neg, res["result"]["text"])
        res["result"]["text"] = res["result"]["text"].replace(neg, "") + "\nThe response rate was 99.9%.\n"
        rep = verify(self.case, res)
        self.assertFalse(rep["ok"])
        names = error_names(rep)
        for expected in ("facts_preserved", "no_invented_numbers", "protected_statements_preserved"):
            self.assertIn(expected, names)
        self.assertTrue(verify(self.case, self.clone())["ok"])

    def test_verify_detects_locked_change_and_bad_trace(self):
        res = self.clone()
        res["result"]["text"] = res["result"]["text"].replace("single-center design", "single-center setting")
        rep = verify(self.case, res)
        self.assertIn("locked_texts_preserved", error_names(rep))
        res = self.clone()
        res["result"]["changes"][0]["evidence"] = ["R999"]
        rep = verify(self.case, res)
        self.assertIn("changes_traceable", error_names(rep))
        res = self.clone()
        res["result"]["changes"] = []
        rep = verify(self.case, res)
        self.assertIn("changes_present", error_names(rep))
        res = self.clone()
        res["case_id"] = "other-case"
        rep = verify(self.case, res)
        self.assertIn("case_id", error_names(rep))
        res = self.clone()
        res["status"] = "partial"
        res["uncertainties"] = []
        rep = verify(self.case, res)
        self.assertIn("uncertainties_nonempty_for_partial", error_names(rep))

    def test_verify_flags_unnecessary_change_on_clean_draft(self):
        case = load_asset("demo_case_clean.json")
        _, _, result = engine_for(case)
        self.assertTrue(verify(case, result)["ok"])
        self.assertEqual(result["result"]["changes"], [])
        res = json.loads(json.dumps(result))
        res["result"]["text"] = res["result"]["text"].replace("## Discussion", "## Discussion notes")
        change = {"id": "C1", "action": "rewrite", "original": "## Discussion", "revised": "## Discussion notes", "reason": "Heading adjusted for style.", "evidence": ["RULE-F01"]}
        res["result"]["changes"] = [change]
        res["evidence"].append({"ref": "RULE-F01", "source": "rule", "quote": "Rule F01 (scripts/hx_lexicon.py).", "used_for": [0]})
        rep = verify(case, res)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertTrue(any(w.startswith("clean_draft_untouched:") for w in rep["warnings"]))


class RobustnessAndRunTests(unittest.TestCase):
    def test_new_vague_boilerplate_rules(self):
        draft = DISC + "The trial enrolled 120 adults across two clinics and followed them for eight weeks. At week 8, fatigue fell by 12.4% (p = 0.03). These findings should be viewed with caution. Residual confounding may have produced the observed association.\n"
        case, plan, revised, result = analyze(draft, records={"primary_finding": "At week 8, fatigue fell by 12.4% (p = 0.03).", "participants": "The trial enrolled 120 adults across two clinics and followed them for eight weeks."})
        self.assertEqual(item_with(plan, "viewed with caution")["action"], "delete")
        self.assertIn("V17", item_with(plan, "viewed with caution")["rules"])
        rc = item_with(plan, "Residual confounding")
        self.assertEqual(rc["action"], "delete")
        self.assertTrue(set(rc["rules"]) & {"V05", "V19"})
        self.assertNotIn("viewed with caution", revised)
        self.assertNotIn("Residual confounding", revised)
        self.assertIn("fatigue fell by 12.4%", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_retraction_statement_after_overclaim(self):
        draft = DISC + "These findings prove that the supplement works for all patients. However, these findings may not apply to all settings.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."})
        first = item_with(plan, "supplement works")
        self.assertEqual(first["action"], "rewrite")
        second = item_with(plan, "may not apply")
        self.assertEqual(second["action"], "delete")
        self.assertIn("OC3", second["rules"])
        self.assertIn("retraction_tail", second["tags"])
        self.assertIn("the patients analyzed", revised)
        self.assertNotIn("However", revised)
        self.assertTrue(verify(case, result)["ok"])
        self.assertEqual(result["status"], "complete")

    def test_retraction_statement_with_facts_goes_review(self):
        draft = DISC + "These findings prove that the supplement works for all patients. However, these findings may not hold for the 12.4% threshold in all clinics.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."})
        second = item_with(plan, "12.4% threshold")
        self.assertEqual(second["action"], "review")
        self.assertTrue(second["uncertainty"])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_outside_scope_phrasing(self):
        draft = (
            "## Results\n\nIt is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n\n"
            "## Discussion\n\nIt is worth noting that the mean fatigue score fell by 12.4% in 120 adults (p = 0.03).\n\n"
            "## Funding\n\nSupported by Grant Demo-2026-001.\n"
        )
        ed = ["Do not change anything outside the Discussion section."]
        rec = {"primary_finding": "The mean fatigue score fell by 12.4% in 120 adults (p = 0.03)."}
        case, plan, revised, result = analyze(draft, records=rec, editorial=ed)
        self.assertEqual(item_with(plan, "fatigue fell by 12.4% in 120 adults")["action"], "keep_out_of_scope")
        self.assertEqual(item_with(plan, "Funding" if False else "Grant Demo-2026-001")["action"], "keep_out_of_scope")
        self.assertEqual(item_with(plan, "mean fatigue score")["action"], "trim")
        self.assertIn("It is important to note that fatigue fell", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_scope_only_after_noun(self):
        draft = (
            "## Methods\n\nIt is important to note that 120 adults were enrolled.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% in 120 adults (p = 0.03).\n"
        )
        ed = ["Revise the Discussion only; leave the Methods section unchanged."]
        rec = {"primary_finding": "Fatigue fell by 12.4% in 120 adults (p = 0.03)."}
        case, plan, revised, result = analyze(draft, records=rec, editorial=ed)
        self.assertEqual(item_with(plan, "120 adults were enrolled")["action"], "keep_locked")
        self.assertEqual(item_with(plan, "It is worth noting")["action"], "trim")
        self.assertIn("It is important to note that 120 adults were enrolled", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_section_alias_cross_language(self):
        draft = "## 摘要\n\n值得注意的是，疲劳评分下降了12.4%。\n\n## 讨论\n\n值得注意的是，治疗组疲劳评分下降了12.4%（p = 0.03）。\n"
        ed = ["Keep the Abstract verbatim; only revise the Discussion."]
        case, plan, revised, result = analyze(draft, records={"participants": "该预试验入组了40名成人。"}, editorial=ed)
        self.assertEqual(item_with(plan, "疲劳评分下降了12.4%。")["action"], "keep_locked")
        self.assertEqual(item_with(plan, "治疗组疲劳评分")["action"], "trim")
        self.assertIn("值得注意的是，疲劳评分下降了12.4%。", revised)
        self.assertNotIn("值得注意的是，治疗组", revised)
        self.assertTrue(verify(case, result)["ok"])
        kept_locked = [k for k in result["result"]["kept"] if k["action"] == "keep_locked"]
        self.assertTrue(any("E1" in k["evidence"] for k in kept_locked))
        self.assertTrue(any(e["source"] == "editorial_requirement" for e in result["evidence"]))

    def test_outside_scope_chinese_editorial(self):
        draft = "## 方法\n\n值得注意的是，共入组120名成人。\n\n## 讨论\n\n值得注意的是，治疗组疲劳评分下降了12.4%（p = 0.03）。\n"
        ed = ["除讨论部分外，其余章节保持原样。"]
        case, plan, revised, result = analyze(draft, records={"participants": "共入组120名成人。"}, editorial=ed)
        self.assertEqual(item_with(plan, "共入组120名成人")["action"], "keep_out_of_scope")
        self.assertEqual(item_with(plan, "治疗组疲劳评分")["action"], "trim")
        self.assertTrue(verify(case, result)["ok"])

    def test_record_heading_hint_classifies_limitation(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "materials").mkdir()
            (base / "materials" / "原稿.md").write_text("## Discussion\n\nParticipants were recruited at one hospital, as noted in the record. These results should be viewed with caution.\n", encoding="utf8")
            (base / "materials" / "研究记录.md").write_text("# Study record\n\n## Limitations\n\nParticipants were recruited at one hospital.\n\n## Findings\n\nFatigue fell by 12.4% in 120 adults.\n", encoding="utf8")
            (base / "case.json").write_text(json.dumps({"id": "cn-materials"}), encoding="utf8")
            case = hx_case.load_case(base)
            self.assertEqual(case["case_id"], "cn-materials")
            self.assertIn("one hospital", case["draft"])
            self.assertTrue(case["records"])
            plan = hx_analyze.analyze_case(case)
            rec_tags = [v["tag"] for v in plan["records_index"].values()]
            self.assertIn("limitation", rec_tags)
            self.assertIn("fact", rec_tags)
        rec = "## Limitations\n\nParticipants were recruited at one hospital."
        case2, plan2, revised2, result2 = analyze(DISC + "Participants were recruited at one hospital.\n", records=rec)
        self.assertEqual(item_with(plan2, "one hospital")["action"], "keep_protected")
        self.assertIn("limitation_design", item_with(plan2, "one hospital")["tags"])

    def test_lone_material_file_used_as_draft(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "materials" / "sub").mkdir(parents=True)
            (base / "materials" / "sub" / "writeup.txt").write_text("## Discussion\n\nIt is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n\n## Funding\n\nSupported by Grant Demo-2026-001.\n", encoding="utf8")
            (base / "case.json").write_text(json.dumps({"case_id": "fallback-1"}), encoding="utf8")
            case = hx_case.load_case(base)
            self.assertIn("fatigue fell", case["draft"])
            self.assertFalse(case["records"])
            plan = hx_analyze.analyze_case(case)
            self.assertEqual(item_with(plan, "fatigue fell")["action"], "trim")

    def test_clean_draft_without_records_has_evidence(self):
        draft = DISC + "The sky is blue today and the weather was mild.\n"
        case, plan, revised, result = analyze(draft, records={"note": "Unrelated record text about funding only."})
        self.assertEqual(revised, draft)
        self.assertEqual(result["result"]["changes"], [])
        self.assertTrue(result["evidence"])
        rep = verify(case, result)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertTrue(any(e["source"] == "absence_check" for e in result["evidence"]))

    def test_contract_output_path_and_dotted_fields(self):
        contract = {"required_fields": ["case_id", "result", "result.text", "evidence", "status", "uncertainties"], "output_path": "ignored-not-absolute.json"}
        draft = DISC + "It is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n"
        case, plan, revised, result = analyze(draft, records={"primary_finding": "Fatigue fell by 12.4% in 120 adults (p = 0.03)."}, contract=contract)
        self.assertNotIn("result.text", result)
        self.assertEqual(result["status"], "complete")
        rep = verify(case, result)
        self.assertTrue(rep["ok"], rep["errors"])
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            contract2 = {"required_fields": ["case_id", "result", "evidence", "status", "uncertainties"], "output_path": str(Path(td) / "contract_result.json")}
            case_path = Path(td) / "case.json"
            case_path.write_text(json.dumps(make_payload(draft, records={"primary_finding": "Fatigue fell by 12.4% in 120 adults (p = 0.03)."}, contract=contract2)), encoding="utf8")
            r = run_cli(["run", str(case_path), "--out", str(out)])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((Path(td) / "contract_result.json").is_file())
            self.assertEqual(json.loads((out / "result.json").read_text("utf8")), json.loads((Path(td) / "contract_result.json").read_text("utf8")))

    def test_protected_sentence_with_absolute_claim_flagged(self):
        sentence = "No significant difference was found, although the treatment proved effective for all patients."
        case, plan, revised, result = analyze(DISC + sentence + "\n", records={"negative_result": sentence})
        it = item_with(plan, "No significant difference")
        self.assertEqual(it["action"], "keep_protected")
        self.assertIn("limitation" if False else "negative_result", it["tags"])
        self.assertTrue(it["uncertainty"])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("protected sentence also carries an absolute" in u for u in result["uncertainties"]))
        self.assertEqual(revised, DISC + sentence + "\n")
        self.assertTrue(verify(case, result)["ok"])

    def test_run_command_writes_contract_outputs(self):
        case_path = str(ASSETS / "demo_case.json")
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a"
            b = Path(td) / "b"
            r1 = run_cli(["run", case_path, "--out", str(a)])
            r2 = run_cli(["run", case_path, "--out", str(b)])
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            for name in ("result.json", "revised.txt", "verify.json", "plan.md"):
                self.assertTrue((a / name).is_file(), name)
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)
            res = json.loads((a / "result.json").read_text("utf8"))
            self.assertEqual(res["case_id"], "demo-hedge-01")
            self.assertEqual((a / "revised.txt").read_text("utf8"), res["result"]["text"])
            report = json.loads((a / "verify.json").read_text("utf8"))
            self.assertTrue(report["ok"])
            summary = json.loads(r1.stdout)
            self.assertTrue(summary["verify_ok"])
            self.assertEqual(summary["status"], "complete")
            self.assertEqual(summary["changes"], 5)
            self.assertEqual(sorted(summary["files"]), ["plan.md", "result.json", "revised.txt", "verify.json"])
            clean = Path(td) / "clean"
            rc = run_cli(["run", str(ASSETS / "demo_case_clean.json"), "--out", str(clean)])
            self.assertEqual(rc.returncode, 0, rc.stderr)
            cres = json.loads((clean / "result.json").read_text("utf8"))
            self.assertEqual(cres["result"]["changes"], [])
            self.assertEqual(cres["status"], "complete")

    def test_verify_accepts_alias_result_shape(self):
        case = load_asset("demo_case.json")
        _, _, result = engine_for(case)
        alias_shape = {
            "case_id": result["case_id"],
            "revised_text": result["result"]["text"],
            "major_changes": [
                {"id": c["id"], "before": c["original"], "after": c["revised"], "rationale": c["reason"], "basis": c["evidence"]}
                for c in result["result"]["changes"]
            ],
            "evidence": result["evidence"],
            "status": result["status"],
            "uncertainties": result["uncertainties"],
        }
        rep = verify(case, alias_shape)
        self.assertTrue(rep["ok"], rep["errors"])
        string_shape = dict(alias_shape)
        string_shape["result"] = result["result"]["text"]
        string_shape.pop("revised_text")
        rep2 = verify(case, string_shape)
        self.assertTrue(rep2["ok"], rep2["errors"])

    def test_kept_lists_every_untouched_sentence(self):
        case = load_asset("demo_case.json")
        plan, revised, result = engine_for(case)
        changed_sentences = {c["sentence"] for c in result["result"]["changes"]}
        kept_sentences = {k["sentence"] for k in result["result"]["kept"]}
        content = [it["index"] for it in plan["items"] if it["action"] != "keep_structural"]
        self.assertEqual(changed_sentences | kept_sentences, set(content))
        self.assertFalse(changed_sentences & kept_sentences)
        for change in result["result"]["changes"]:
            self.assertIn("rules", change)
            self.assertTrue(change["rules"])
            self.assertIn("section", change)
class RoundThreeTests(unittest.TestCase):
    def test_overclaim_with_numbers_rewritten_and_numbers_kept(self):
        sentence = "These findings prove that the supplement reduces fatigue by 12.4% in all patients; however, this may not hold in all settings."
        case, plan, revised, result = analyze(DISC + sentence + "\n", records={"participants": "The pilot enrolled 40 adults."})
        it = item_with(plan, "supplement reduces fatigue")
        self.assertEqual(it["action"], "rewrite")
        self.assertEqual(it["rules"], ["OC1"])
        self.assertIn("These findings indicate that the supplement reduces fatigue by 12.4% in the patients analyzed.", revised)
        self.assertNotIn("however", revised.lower())
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_weak_scope_phrase_factual_sentence_untouched(self):
        draft = DISC + "Weight was measured in all participants at baseline. Serum samples were collected from every participant on day one.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."})
        self.assertEqual(item_with(plan, "Weight was measured")["action"], "keep_clean")
        self.assertEqual(item_with(plan, "Serum samples")["action"], "keep_clean")
        self.assertEqual(revised, draft)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_weak_scope_claim_with_predicate_rewritten(self):
        sentence = "Treatment with the supplement was effective for all patients."
        case, plan, revised, result = analyze(DISC + sentence + "\n", records={"participants": "The pilot enrolled 40 adults."})
        it = item_with(plan, "Treatment with the supplement")
        self.assertEqual(it["action"], "rewrite")
        self.assertEqual(it["rules"], ["OC2"])
        self.assertIn("was effective for the patients analyzed.", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_stacked_modal_hedge_trimmed_to_single(self):
        draft = DISC + "The observed effect may potentially reflect seasonal variation.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."})
        it = item_with(plan, "seasonal variation")
        self.assertEqual(it["action"], "trim")
        self.assertIn("F25", it["rules"])
        self.assertEqual(it["proposed_text"], "The observed effect may reflect seasonal variation.")
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_new_filler_and_factual_protections(self):
        draft = DISC + "As mentioned above, the trial enrolled 120 adults across two clinics. It is worth pointing out that fatigue fell by 12.4% (p = 0.03). The difference was not significantly different between groups (p = 0.41). Participants were recruited at a single academic medical center.\n"
        rec = {"participants": "The trial enrolled 120 adults across two clinics.", "primary_finding": "Fatigue fell by 12.4% (p = 0.03)."}
        case, plan, revised, result = analyze(draft, records=rec)
        first = item_with(plan, "enrolled 120 adults")
        self.assertEqual(first["action"], "trim")
        self.assertIn("F24", first["rules"])
        second = item_with(plan, "fatigue fell")
        self.assertEqual(second["action"], "trim")
        self.assertIn("F22", second["rules"])
        neg = item_with(plan, "not significantly different")
        self.assertEqual(neg["action"], "keep_protected")
        self.assertIn("negative_result", neg["tags"])
        lim = item_with(plan, "single academic medical center")
        self.assertEqual(lim["action"], "keep_protected")
        self.assertIn("limitation_design", lim["tags"])
        self.assertTrue(verify(case, result)["ok"])

    def test_retraction_tail_chain_and_cross_paragraph(self):
        draft = DISC + "The trial enrolled 120 adults across two sites. The supplement was given once daily for eight weeks. These findings prove that the supplement works for all patients.\n\nHowever, these findings may not apply to all settings. However, these findings may not generalize to other populations.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The pilot enrolled 40 adults."})
        self.assertEqual(item_with(plan, "supplement works")["action"], "rewrite")
        tails = [it for it in plan["items"] if "may not" in it["text"]]
        self.assertEqual(len(tails), 2)
        self.assertEqual([t["action"] for t in tails], ["delete", "delete"])
        self.assertTrue(all("OC3" in t["rules"] for t in tails))
        self.assertNotIn("However", revised)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_comma_scope_and_chinese_scope(self):
        draft = (
            "## Results\n\nIt is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n\n"
            "## Discussion\n\nIt is worth noting that the mean fatigue score fell by 12.4% in 120 adults (p = 0.03).\n"
        )
        rec = {"primary_finding": "The mean fatigue score fell by 12.4% in 120 adults (p = 0.03)."}
        for ed in (["Revise only the Discussion, keep all other sections unchanged."],
                   ["Revise the Discussion only. Keep all other sections unchanged."],
                   ["只修改讨论部分，其余章节保持不变。"]):
            case, plan, revised, result = analyze(draft, records=rec, editorial=ed)
            self.assertEqual(item_with(plan, "fatigue fell")["action"], "keep_out_of_scope", ed)
            self.assertEqual(item_with(plan, "mean fatigue score")["action"], "trim", ed)
            self.assertTrue(verify(case, result)["ok"], ed)

    def test_unquoted_locked_text_after_colon(self):
        kept_text = "Fatigue improved in most participants after eight weeks."
        draft = DISC + "The translated summary reads: " + kept_text + " It is important to note that fatigue fell by 12.4% (p = 0.03).\n"
        ed = ["Keep the following translated text verbatim: " + kept_text]
        rec = {"primary_finding": "Fatigue fell by 12.4% (p = 0.03)."}
        case, plan, revised, result = analyze(draft, records=rec, editorial=ed)
        self.assertEqual(item_with(plan, "translated summary")["action"], "keep_locked")
        self.assertEqual(item_with(plan, "fatigue fell")["action"], "trim")
        self.assertIn(kept_text, revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_review_sentence_listed_in_kept(self):
        sentence = "These findings always prove that the supplement works for all patients; however, this may not hold in all settings."
        case, plan, revised, result = analyze(DISC + sentence + "\n", records={"participants": "The pilot enrolled 40 adults."})
        self.assertEqual(result["result"]["changes"], [])
        self.assertEqual(len(result["result"]["kept"]), 1)
        self.assertEqual(result["result"]["kept"][0]["action"], "keep_review")
        self.assertEqual(result["status"], "partial")
        self.assertTrue(verify(case, result)["ok"])

    def test_new_defensive_rule_deletions(self):
        draft = DISC + "The trial enrolled 120 adults across two clinics. The supplement was given once daily for eight weeks. Fatigue was recorded at baseline and at week eight. The observed association may be attributable to unmeasured confounding. Additional studies with larger samples are required.\n"
        rec = {"participants": "The trial enrolled 120 adults across two clinics."}
        case, plan, revised, result = analyze(draft, records=rec)
        v26 = item_with(plan, "attributable to unmeasured confounding")
        self.assertEqual(v26["action"], "delete")
        self.assertIn("V26", v26["rules"])
        v27 = item_with(plan, "Additional studies")
        self.assertEqual(v27["action"], "delete")
        self.assertIn("V27", v27["rules"])
        self.assertNotIn("unmeasured confounding", revised)
        self.assertNotIn("Additional studies", revised)
        self.assertTrue(verify(case, result)["ok"])


class RoundFourTests(unittest.TestCase):
    def test_multiline_wrapped_sentence_parsing_and_edit(self):
        draft = (
            DISC + "It is important to note\nthat fatigue fell by 12.4% (p = 0.03) in 120 adults.\n"
            "The observed association may be attributable to\nunmeasured confounding.\n"
        )
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        body = [it for it in plan["items"] if it["action"] != "keep_structural"]
        self.assertEqual(len(body), 2)
        self.assertEqual(body[0]["action"], "trim")
        self.assertIn("F01", body[0]["rules"])
        self.assertEqual(body[1]["action"], "delete")
        self.assertIn("V26", body[1]["rules"])
        self.assertIn("Fatigue fell by 12.4% (p = 0.03) in 120 adults.", revised)
        self.assertNotIn("unmeasured confounding", revised)
        self.assertNotIn("It is important to note", revised)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_f24_f16_leading_comma_spacing(self):
        draft = DISC + "The samples, as shown previously, were collected at baseline. The trial, to our knowledge, enrolled 120 adults.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        first = item_with(plan, "The samples")
        self.assertEqual(first["action"], "trim")
        self.assertIn("F24", first["rules"])
        self.assertIn("The samples were collected at baseline.", revised)
        self.assertNotIn("sampleswere", revised)
        second = item_with(plan, "enrolled 120 adults")
        self.assertEqual(second["action"], "trim")
        self.assertIn("F16", second["rules"])
        self.assertIn("The trial enrolled 120 adults.", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_weak_scope_factual_procedure_untouched(self):
        draft = DISC + (
            "All participants completed the 12-week follow-up and reported improved mobility. "
            "All patients received standard care and improved over time. "
            "In all patients, weight was measured and blood was drawn.\n"
        )
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        for needle in ("completed the 12-week", "received standard care", "weight was measured"):
            self.assertEqual(item_with(plan, needle)["action"], "keep_clean", needle)
        self.assertEqual(revised, draft)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_adverb_facts_not_flagged_as_overclaims(self):
        draft = DISC + "Data were fully anonymized before analysis. The manuscript was entirely written in English. All samples were completely processed before analysis.\n"
        case, plan, revised, result = analyze(draft, records={"methods": "Samples were processed before analysis."})
        for needle in ("fully anonymized", "entirely written", "completely processed"):
            self.assertEqual(item_with(plan, needle)["action"], "keep_clean", needle)
        self.assertEqual(revised, draft)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_materials_list_path_entries_loaded(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "inputs").mkdir()
            (base / "inputs" / "a.txt").write_text("It is important to note that fatigue fell by 12.4% (p = 0.03) in 120 adults.", encoding="utf8")
            (base / "inputs" / "b.txt").write_text("Primary finding: fatigue fell by 12.4% (p = 0.03) in 120 adults.", encoding="utf8")
            case_path = base / "case.json"
            payload = {"case_id": "m-01", "materials": [
                {"path": "inputs/a.txt", "name": "draft.md"},
                {"path": "inputs/b.txt", "name": "research_notes.md"},
            ]}
            case_path.write_text(json.dumps(payload), encoding="utf8")
            case = hx_case.load_case(case_path)
            self.assertIn("fatigue fell by 12.4%", case["draft"])
            self.assertTrue(case["records"])
            plan, revised, result = engine_for(case)
            self.assertEqual(item_with(plan, "fatigue fell")["action"], "trim")
            self.assertIn("Fatigue fell by 12.4% (p = 0.03) in 120 adults.", revised)
            self.assertTrue(verify(case, result)["ok"])
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "inputs").mkdir()
            (base / "inputs" / "draft.md").write_text("It is worth noting that fatigue fell by 12.4%.", encoding="utf8")
            case_path = base / "case.json"
            case_path.write_text(json.dumps({"case_id": "m-02", "materials": ["inputs/draft.md"]}), encoding="utf8")
            case2 = hx_case.load_case(case_path)
            self.assertIn("fatigue fell by 12.4%", case2["draft"])

    def test_editorial_limited_restricted_and_chinese_scope(self):
        draft = (
            "## Results\n\nIt is important to note that fatigue fell by 12.4% in 120 adults (p = 0.03).\n\n"
            "## Discussion\n\nIt is worth noting that the mean fatigue score fell by 12.4% in 120 adults (p = 0.03).\n"
        )
        rec = {"primary_finding": "The mean fatigue score fell by 12.4% in 120 adults (p = 0.03)."}
        for ed in ("Changes are limited to the Discussion section.",
                   "Edits are restricted to the Discussion section.",
                   "仅对讨论部分进行修改。",
                   "讨论部分以外的内容保持不变。"):
            case, plan, revised, result = analyze(draft, records=rec, editorial=[ed])
            self.assertEqual(item_with(plan, "fatigue fell")["action"], "keep_out_of_scope", ed)
            self.assertEqual(item_with(plan, "mean fatigue score")["action"], "trim", ed)
            self.assertTrue(verify(case, result)["ok"], ed)

    def test_contract_kept_alias_filled(self):
        case, plan, revised, result = analyze(
            DISC + "It is important to note that fatigue fell by 12.4% (p = 0.03) in 120 adults.\n",
            records={"primary_finding": "Fatigue fell by 12.4% (p = 0.03) in 120 adults."},
            contract={"required_fields": ["case_id", "result.text", "kept", "uncertainty", "edited_text"]},
        )
        self.assertEqual(result["kept"], result["result"]["kept"])
        self.assertEqual(result["edited_text"], result["result"]["text"])
        self.assertEqual(result["uncertainty"], result["uncertainties"])
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_weak_scope_claim_still_rewrites(self):
        case, plan, revised, result = analyze(
            DISC + "All patients improved over time.\n",
            records={"participants": "The trial enrolled 40 adults."},
        )
        it = item_with(plan, "All patients improved")
        self.assertEqual(it["action"], "rewrite")
        self.assertEqual(it["rules"], ["OC2"])
        self.assertIn("The patients analyzed improved over time.", revised)
        self.assertTrue(verify(case, result)["ok"])


class RoundFiveTests(unittest.TestCase):
    KEEP_EN = (
        "The trial enrolled 120 adults across two clinics. "
        "Participants were randomized to two groups and followed for 12 weeks. "
        "The primary outcome was self-reported fatigue measured at baseline and at week 12. "
        "The study was a single-center retrospective cohort of 120 adults treated between January and March 2024. "
        "The sample size was small and the follow-up period was short, which limits the generalizability of the findings. "
    )
    KEEP_ZH = (
        "本研究为单中心回顾性队列，共纳入120名成人，随访12周。"
        "主要结局为基线与第12周自我报告的疲劳评分。"
        "研究存在若干局限性，样本量较小且随访时间较短。"
        "观察性设计本身也限制了因果推断。"
    )

    def test_confounding_boilerplate_variants_removed(self):
        draft = (
            DISC + self.KEEP_EN
            + "The results may have been influenced by unmeasured confounding. "
            "Our findings may have been affected by residual confounding. "
            "These results could have been biased by unmeasured confounders.\n"
        )
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        for needle in ("influenced by unmeasured", "affected by residual", "biased by unmeasured"):
            it = item_with(plan, needle)
            self.assertEqual(it["action"], "delete", needle)
            self.assertIn("vague_retreat", it["tags"], needle)
        self.assertNotIn("confounding", revised.lower())
        self.assertIn("The sample size was small", revised)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify(case, result)["ok"])

    def test_confounding_boilerplate_driven_and_due_to_removed(self):
        draft = (
            DISC + self.KEEP_EN
            + "The observed association may have been driven by unmeasured confounding. "
            "The observed differences may have resulted from confounding. "
            "It is possible that the observed association is due to unmeasured confounding.\n"
        )
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        for needle in ("driven by unmeasured", "resulted from confounding", "is due to unmeasured"):
            it = item_with(plan, needle)
            self.assertEqual(it["action"], "delete", needle)
            self.assertIn("vague_retreat", it["tags"], needle)
        self.assertNotIn("confounding", revised.lower())
        self.assertTrue(verify(case, result)["ok"])

    def test_remains_to_be_forms_deleted_and_limitation_kept(self):
        draft = (
            DISC + self.KEEP_EN
            + "Whether the effect persists remains to be determined. "
            "The results must be interpreted with caution because of the observational design.\n"
        )
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        self.assertEqual(item_with(plan, "persists remains to be determined")["action"], "delete")
        self.assertIn("V10", item_with(plan, "persists remains to be determined")["rules"])
        prot = item_with(plan, "observational design")
        self.assertIn("limitation_design", prot["tags"])
        self.assertIn(prot["action"], ("keep_protected", "trim"))
        self.assertIn("The sample size was small", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_long_term_safety_unknown_removed(self):
        draft = DISC + self.KEEP_EN + "Long-term safety remains unknown.\n"
        case, plan, revised, result = analyze(draft, records={"participants": "The trial enrolled 120 adults."})
        it = item_with(plan, "Long-term safety remains unknown")
        self.assertEqual(it["action"], "delete")
        self.assertIn("V10", it["rules"])
        self.assertTrue(verify(case, result)["ok"])

    def test_chinese_vague_retreat_variants_deleted(self):
        draft = "## Discussion\n\n" + self.KEEP_ZH + "结果可能受到影响。结果可能受其他因素的影响。\n"
        case, plan, revised, result = analyze(draft, records={"participants": "共纳入120名成人。"})
        for needle in ("结果可能受到影响", "受其他因素的影响"):
            it = item_with(plan, needle)
            self.assertEqual(it["action"], "delete", needle)
            self.assertIn("vague_retreat", it["tags"], needle)
        self.assertIn("本研究为单中心回顾性队列", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_chinese_vague_retreat_interference_variants_deleted(self):
        draft = "## Discussion\n\n" + self.KEEP_ZH + "该结果可能已经对结论产生干扰。这些结果可能已经受到了其他因素的影响。\n"
        case, plan, revised, result = analyze(draft, records={"participants": "共纳入120名成人。"})
        for needle in ("已经对结论产生干扰", "受到了其他因素的影响"):
            it = item_with(plan, needle)
            self.assertEqual(it["action"], "delete", needle)
            self.assertIn("vague_retreat", it["tags"], needle)
        self.assertIn("观察性设计本身也限制了因果推断", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_overclaim_retraction_has_not_been_confirmed_rewritten(self):
        draft = DISC + "Our results demonstrate that the program works for every clinic; however, this has not been confirmed in randomized trials.\n"
        case, plan, revised, result = analyze(draft, records={"design": "The program was piloted at two clinics."})
        it = item_with(plan, "works for every clinic")
        self.assertEqual(it["action"], "rewrite")
        self.assertIn("overclaim_retreat", it["tags"])
        self.assertIn("Our results demonstrate that the program works for each clinic analyzed.", revised)
        self.assertNotIn("randomized trials", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_allowed_edit_and_lock_rest(self):
        draft = (
            "## Abstract\n\nIt is important to note that the trial enrolled 120 adults.\n\n"
            "## Methods\n\nIt is important to note that 120 adults were enrolled.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03).\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["You are allowed to edit the Discussion; everything else must stay as is."],
        )
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        self.assertEqual(item_with(plan, "trial enrolled 120 adults")["action"], "keep_out_of_scope")
        self.assertEqual(item_with(plan, "120 adults were enrolled")["action"], "keep_out_of_scope")
        self.assertIn("It is important to note that the trial enrolled 120 adults.", revised)
        self.assertIn("It is important to note that 120 adults were enrolled.", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_keep_results_and_only_edit_discussion(self):
        draft = (
            "## Results\n\nIt is important to note that fatigue fell by 12.4% (p = 0.03) at week 12.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03) by week 12.\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"outcomes": "Fatigue fell by 12.4% (p = 0.03) by week 12."},
            editorial=["Keep the Results section as written and only edit the Discussion."],
        )
        self.assertEqual(plan["permissions"]["locked_sections"], ["results"])
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        res_item = item_with(plan, "at week 12")
        self.assertEqual(res_item["action"], "keep_locked")
        self.assertIn("It is important to note that fatigue fell by 12.4% (p = 0.03) at week 12.", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_revise_discussion_keep_methods_results(self):
        draft = (
            "## Methods\n\nIt is important to note that 120 adults were enrolled.\n\n"
            "## Results\n\nIt is important to note that fatigue fell by 12.4% (p = 0.03).\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03) by week 12.\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["Revise the Discussion and keep the Methods and Results unchanged."],
        )
        self.assertEqual(plan["permissions"]["locked_sections"], ["methods", "results"])
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        self.assertEqual(item_with(plan, "120 adults were enrolled")["action"], "keep_locked")
        self.assertEqual(item_with(plan, "fatigue fell by 12.4% (p = 0.03).")["action"], "keep_locked")
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_update_only_while_leaving_rest_untouched(self):
        draft = (
            "## Methods\n\nIt is important to note that 120 adults were enrolled.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03).\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["Update the Discussion only while leaving everything else untouched."],
        )
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        self.assertEqual(item_with(plan, "120 adults were enrolled")["action"], "keep_out_of_scope")
        self.assertIn("It is important to note that 120 adults were enrolled.", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_preserve_text_exactly_locked(self):
        draft = DISC + "It is worth noting that fatigue fell by 12.4% (p = 0.03). The trial was observational.\n"
        case, plan, revised, result = analyze(
            draft,
            records={"design": "The trial was observational."},
            editorial=["Preserve the following text exactly: The trial was observational."],
        )
        self.assertIn("The trial was observational.", plan["permissions"]["locked_texts"])
        self.assertEqual(item_with(plan, "The trial was observational.")["action"], "keep_locked")
        self.assertNotIn("It is worth noting", revised)
        self.assertIn("The trial was observational.", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_chinese_and_conjunction_split(self):
        draft = (
            "## Methods\n\nIt is important to note that 120 adults were enrolled.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03).\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["修改讨论部分，并保持方法部分不变。"],
        )
        self.assertEqual(plan["permissions"]["locked_sections"], ["methods"])
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        self.assertIn("It is important to note that 120 adults were enrolled.", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_lock_rest_keeps_named_discussion_editable(self):
        draft = (
            "## Methods\n\nIt is important to note that 120 adults were enrolled.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03).\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["保持其余部分不变，修改讨论部分。"],
        )
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        self.assertIn("It is important to note that 120 adults were enrolled.", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_plain_edit_names_section(self):
        draft = (
            "## Abstract\n\nIt is important to note that the trial enrolled 120 adults.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03).\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["Please revise the Discussion to remove defensive wording."],
        )
        self.assertEqual(plan["permissions"]["authorized_sections"], ["discussion"])
        self.assertEqual(item_with(plan, "trial enrolled 120 adults")["action"], "keep_out_of_scope")
        self.assertIn("It is important to note that the trial enrolled 120 adults.", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])

    def test_editorial_global_edit_keeps_whole_draft_open(self):
        draft = (
            "## Abstract\n\nIt is important to note that the trial enrolled 120 adults.\n\n"
            "## Discussion\n\nIt is worth noting that fatigue fell by 12.4% (p = 0.03).\n"
        )
        case, plan, revised, result = analyze(
            draft,
            records={"participants": "The trial enrolled 120 adults."},
            editorial=["Edit the entire manuscript, including the Discussion, to remove hedging."],
        )
        self.assertEqual(plan["permissions"]["authorized_sections"], [])
        self.assertEqual(plan["permissions"]["locked_sections"], [])
        self.assertNotIn("It is important to note", revised)
        self.assertNotIn("It is worth noting", revised)
        self.assertTrue(verify(case, result)["ok"])


if __name__ == "__main__":
    unittest.main()
