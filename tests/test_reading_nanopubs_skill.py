"""Regression tests for the reading-nanopubs skill (synthetic data only)."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "reading-nanopubs"
SCRIPTS = SKILL / "scripts"
CLI = SCRIPTS / "nanopubs.py"
SAMPLE = SKILL / "assets" / "sample-case.json"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import nano_io  # noqa: E402
import nano_core  # noqa: E402


def run_cli(*args):
    return subprocess.run([sys.executable, "-B", str(CLI), *args], capture_output=True, text=True, encoding="utf8")


def load_sample():
    return json.loads(SAMPLE.read_text("utf8"))


def make_case(texts, **extra):
    case = {
        "case_id": "unit-001",
        "paper": {"title": "Unit test paper", "authors": ["A. Tester"], "year": 2026, "doi": "10.0000/unit.001", "venue": "Unit Test Journal", "version": "v1"},
        "paragraphs": [{"id": "p%d" % (i + 1), "page": i + 1, "section": "Results", "text": t} for i, t in enumerate(texts)],
    }
    case.update(extra)
    return case


def build(case):
    wo = nano_io.build_workorder(case)
    return wo, nano_core.build_result(wo, raw=case)


class SplitAndFieldTests(unittest.TestCase):
    def test_sentence_split_handles_abbrev_and_decimals(self):
        text = "Smith et al. reported 3.5 mg/L at Fig. 2. The yield rose. Next step?"
        spans = nano_core.split_sentences(text)
        self.assertEqual([text[a:b] for a, b in spans],
                         ["Smith et al. reported 3.5 mg/L at Fig. 2.", "The yield rose.", "Next step?"])

    def test_semicolon_and_contrast_splits(self):
        wo, res = build(make_case([
            "The yield increased by 12%; the purity decreased to 91% (n = 3).",
            "The removal efficiency increased with dosage, whereas it decreased when the pH exceeded 9.",
        ]))
        self.assertEqual([c["split_kind"] for c in res["claims"]], ["root", "semicolon", "root", "contrast"])
        self.assertEqual([c["relation"] for c in res["claims"]], ["increases", "decreases", "increases", "decreases"])
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(res["paragraphs"][0 if c["evidence"]["paragraph_id"] == "p1" else 1]["text"][ev["char_start"]:ev["char_end"]], ev["snippet"])

    def test_coord_split_inherits_subject(self):
        wo, res = build(make_case(["The catalyst remained stable after 5 cycles, and showed no significant loss in activity."]))
        self.assertEqual(len(res["claims"]), 2)
        second = res["claims"][1]
        self.assertEqual(second["split_kind"], "coord")
        self.assertTrue(second["subject_inherited"])
        self.assertEqual(second["text"], "The catalyst " + second["evidence"]["snippet"])
        self.assertIsNotNone(second["context_span"])
        self.assertEqual(second["relation"], "no_effect")
        codes = [ck["code"] for ck in second["checks"]]
        self.assertIn("SUBJECT_INHERITED", codes)
        self.assertIn("composed_subject_inheritance", second["confidence"]["basis"])

    def test_inference_split_marks_indirect(self):
        wo, res = build(make_case(["Scavenging tests showed that radicals dominated, suggesting that charge separation drives the reaction."]))
        self.assertEqual(len(res["claims"]), 2)
        c1, c2 = res["claims"]
        self.assertEqual(c1["relation"], "shows")
        self.assertEqual(c1["evidence_type"], "direct")
        self.assertEqual(c2["split_kind"], "inference")
        self.assertEqual(c2["relation"], "suggests")
        self.assertEqual(c2["evidence_type"], "indirect")
        self.assertIn(c2["confidence"]["level"], ("medium", "low"))
        self.assertIn("INFERENCE_INDIRECT", [ck["code"] for ck in c2["checks"]])

    def test_hedge_gap_and_negation(self):
        wo, res = build(make_case([
            "These results suggest that the material may be suitable for scaling, although stability remains uncertain.",
            "The long-term stability in real water was not reported.",
        ]))
        c1, c2 = res["claims"]
        self.assertEqual(c1["evidence_type"], "indirect")
        self.assertIn("may", c1["hedges"])
        codes1 = [ck["code"] for ck in c1["checks"]]
        self.assertIn("HEDGE_PRESENT", codes1)
        self.assertIn("REPORTED_GAP", codes1)
        self.assertTrue(c2["negation"])
        self.assertEqual(c2["relation"], "states")
        codes2 = [ck["code"] for ck in c2["checks"]]
        self.assertIn("RELATION_GENERIC", codes2)
        self.assertIn("REPORTED_GAP", codes2)
        unc = [u["code"] for u in res["uncertainties"]]
        self.assertIn("REPORTED_UNCERTAINTY", unc)
        self.assertIn("NOT_REPORTED", unc)

    def test_relation_vocabulary_mapping(self):
        cases = [
            ("The treatment inhibited bacterial growth.", "inhibits"),
            ("The composite outperformed the reference catalyst.", "outperforms"),
            ("The results are correlated with light intensity.", "associated_with"),
            ("The film contains 2 wt% silver.", "contains"),
            ("The sample reached a value of 148.6 m2/g.", "has_value"),
        ]
        for text, rel in cases:
            wo, res = build(make_case([text]))
            self.assertEqual(res["claims"][0]["relation"], rel, text)
            self.assertIn(rel, nano_io.RELATION_VOCAB)

    def test_qualifier_extraction_types(self):
        text = "The catalyst removed 90% of dye at 25 °C after 60 min under UV light (n = 3)."
        wo, res = build(make_case([text]))
        c = res["claims"][0]
        types = {q["type"] for q in c["qualifiers"]}
        self.assertTrue({"temperature", "duration", "sample_size"} <= types, types)
        self.assertEqual(len(c["qualifiers"]), 4)
        for q in c["qualifiers"]:
            self.assertIn(q["text"], text)
            self.assertTrue(text[q["char_start"]:q["char_end"]].endswith(q["text"]))
        text2 = "The catalyst was tested in real wastewater."
        wo2, res2 = build(make_case([text2]))
        q2 = res2["claims"][0]["qualifiers"]
        self.assertEqual([q["type"] for q in q2], ["condition"])
        self.assertEqual([q["text"] for q in q2], ["real wastewater"])

    def test_evidence_roundtrip_for_every_claim(self):
        wo, res = build(load_sample())
        pts = {p["id"]: p["text"] for p in res["paragraphs"]}
        self.assertTrue(res["claims"])
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(pts[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
            self.assertTrue(ev["snippet"])
            self.assertIn(c["relation"], nano_io.RELATION_VOCAB)

    def test_duplicate_claim_is_deduplicated(self):
        text = "The composite remained stable after five reuse cycles (n = 5)."
        wo, res = build(make_case([text, "Other text without cues is here. " + text]))
        self.assertEqual(sum(1 for c in res["claims"] if c["text"] == text.rstrip(".")), 1)
        self.assertEqual(res["summary"]["duplicates_removed"], 1)
        self.assertEqual(len(res["duplicate_groups"]), 1)
        self.assertTrue(any(u["code"] == "DUPLICATE_CLAIM" for u in res["uncertainties"]))

    def test_numeric_conflict_is_flagged_not_adjudicated(self):
        wo, res = build(make_case([
            "The removal efficiency increased to 80% after the first run.",
            "The removal efficiency increased to 92% after the second run.",
        ]))
        self.assertEqual(len(res["claims"]), 2)
        for c in res["claims"]:
            self.assertIn("NUMERIC_CONFLICT", [ck["code"] for ck in c["checks"]])
        self.assertTrue(any(u["code"] == "POSSIBLE_NUMERIC_CONFLICT" for u in res["uncertainties"]))
        self.assertEqual(res["status"], "success")

    def test_missing_source_fields_mark_partial(self):
        case = make_case(["The yield increased by 12%."], output_contract={"claims": "x", "mystery_field": "y"})
        case["paper"] = {"title": "Untitled draft"}
        wo, res = build(case)
        self.assertEqual(res["status"], "partial")
        self.assertIn("year", res["paper"]["missing_fields"])
        self.assertIn("SOURCE_FIELD_MISSING", [u["code"] for u in res["uncertainties"]])
        self.assertIsNone(res["sources"][0]["doi"])
        self.assertTrue(res["output_contract_fields"]["claims"]["present"])
        self.assertFalse(res["output_contract_fields"]["mystery_field"]["present"])
        self.assertEqual(res["output_contract"]["mystery_field"], "y")

    def test_empty_material_is_cannot_determine(self):
        case = {"case_id": "empty-1", "paper": {"title": "x", "authors": ["a"], "year": 2020, "doi": "10.0/x"}, "paragraphs": []}
        wo, res = build(case)
        self.assertEqual(res["status"], "cannot_determine")
        self.assertEqual(res["claims"], [])
        self.assertIn("NO_TEXT_MATERIAL", [u["code"] for u in res["uncertainties"]])

    def test_input_variants_prepare(self):
        case = {
            "case_id": "variant-1",
            "paper": {"title": "T", "authors": "A One; B Two", "year": "2024"},
            "full_text": "[page 1]\nThe yield increased by 5%.\n\nAnother paragraph states no change.\n--- page 2 ---\nThe film contains silver.",
        }
        wo = nano_io.build_workorder(case)
        self.assertEqual(len(wo["paragraphs"]), 3)
        self.assertEqual([p["page"] for p in wo["paragraphs"]], [1, 1, 2])
        self.assertEqual(wo["paper"]["authors"], ["A One", "B Two"])
        res = nano_core.build_result(wo, raw=case)
        self.assertEqual(res["case_id"], "variant-1")
        self.assertEqual(res["status"], "partial")
        self.assertEqual(len(res["claims"]), 3)

    def test_pdf_material_skipped_with_uncertainty(self):
        case = {"case_id": "pdf-1", "paper": {"title": "T", "authors": ["A"], "year": 2024, "doi": "10.0/x"}, "files": ["paper.pdf"]}
        wo = nano_io.build_workorder(case)
        res = nano_core.build_result(wo, raw=case)
        self.assertEqual(res["claims"], [])
        self.assertEqual(res["status"], "cannot_determine")
        self.assertIn("NEEDS_TEXT_EXTRACTION", [u["code"] for u in res["uncertainties"]])

    def test_controlled_vocabulary_complete(self):
        self.assertEqual(len(nano_io.RELATION_VOCAB), 17)
        self.assertEqual(len(set(nano_io.RELATION_VOCAB)), 17)
        covered = set()
        for group in nano_io.RELATION_GROUPS.values():
            covered.update(group)
        self.assertEqual(covered, set(nano_io.RELATION_VOCAB))
        self.assertEqual({rel for rel, _ in nano_core.RELATION_RULES} | {"has_value", "states"}, set(nano_io.RELATION_VOCAB))


import codecs


class CliTests(unittest.TestCase):
    def test_cli_run_outputs_contract_fields(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            out = Path(tmp) / "result.json"
            r = run_cli("run", str(SAMPLE), "-o", str(out))
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads(out.read_text("utf8"))
            self.assertEqual(res["case_id"], "demo-nanopub-001")
            self.assertEqual(res["status"], "success")
            self.assertIs(res["fictional"], True)
            fields = res["output_contract_fields"]
            self.assertIn("claims", fields)
            self.assertGreaterEqual(len(fields), 4)
            self.assertTrue(all(v["present"] for v in fields.values()), fields)
            self.assertEqual(len(res["claims"]), 12)
            self.assertEqual(len(res["nanopublications"]), 12)
            self.assertEqual(res["summary"]["claims"], 12)
            self.assertEqual(res["summary"]["duplicates_removed"], 1)
            np0 = res["nanopublications"][0]
            for key in ("id", "assertion", "provenance", "publication_info", "confidence", "checks"):
                self.assertIn(key, np0)
            self.assertEqual(np0["id"], res["claims"][0]["nanopub_id"])
            self.assertEqual(np0["provenance"]["source"]["doi"], "10.0000/demo.nanopub.001")
            self.assertEqual(np0["provenance"]["extraction"]["skill"], "reading-nanopubs")
            self.assertTrue(all(e["verbatim"] for e in res["evidence_index"]))
            self.assertEqual(len(res["evidence_index"]), 12)

    def test_cli_run_is_deterministic(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
            self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(a)).returncode, 0)
            self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(b)).returncode, 0)
            data = a.read_bytes()
            self.assertEqual(data, b.read_bytes())
            self.assertFalse(data.startswith(codecs.BOM_UTF8))
            self.assertNotIn(bytes([13]), data)
            res = json.loads(data.decode("utf8"))
            self.assertTrue(res["run"]["deterministic"])
            self.assertIsNone(res["nanopublications"][0]["publication_info"]["created"])

    def test_cli_verify_ok_and_detects_tampering(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            out = Path(tmp) / "result.json"
            self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(out)).returncode, 0)
            ok = run_cli("verify", str(SAMPLE), str(out))
            self.assertEqual(ok.returncode, 0, (ok.stdout + ok.stderr)[-600:])
            self.assertTrue(json.loads(ok.stdout)["ok"])
            res = json.loads(out.read_text("utf8"))
            res["claims"][0]["evidence"]["char_start"] += 1
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
            v = run_cli("verify", str(SAMPLE), str(bad))
            self.assertEqual(v.returncode, 1)
            report = json.loads(v.stdout)
            self.assertFalse(report["ok"])
            codes = {p["code"] for p in report["problems"]}
            self.assertIn("EVIDENCE_ROUNDTRIP_FAILED", codes)
            self.assertIn("RECOMPUTE_DRIFT", codes)

    def test_verify_flags_paraphrased_and_unsupported_numbers(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            out = Path(tmp) / "result.json"
            self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(out)).returncode, 0)
            res = json.loads(out.read_text("utf8"))
            orig = res["claims"][0]
            para_text = {p["id"]: p["text"] for p in res["paragraphs"]}[orig["evidence"]["paragraph_id"]]
            c = copy.deepcopy(orig)
            c["text"] = "ZBC-3 removed nearly all dye very fast"
            codes = [x["code"] for x in nano_core.check_claim(c, para_text)]
            self.assertIn("CLAIM_NOT_VERBATIM", codes)
            nums = nano_core.numbers_in(orig["text"])
            self.assertTrue(nums)
            old = nums[0]
            new = old + ("9" if "." in old else "7")
            c["text"] = orig["text"].replace(old, new, 1)
            codes2 = [x["code"] for x in nano_core.check_claim(c, para_text)]
            self.assertIn("NUMBER_UNSUPPORTED", codes2)
            res["claims"][0]["text"] = "a paraphrased claim that differs from the source sentence"
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
            v = run_cli("verify", str(SAMPLE), str(bad))
            self.assertEqual(v.returncode, 1)
            self.assertIn("RECOMPUTE_DRIFT", {p["code"] for p in json.loads(v.stdout)["problems"]})

    def test_cli_reports_readable_errors(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf8")
            r = run_cli("run", str(bad), "-o", str(Path(tmp) / "out.json"))
            msg = (r.stdout + r.stderr).lower()
            self.assertEqual(r.returncode, 2)
            self.assertIn("error:", msg)
            self.assertIn("invalid json", msg)
            self.assertNotIn("traceback", msg)
            missing = run_cli("inspect", str(Path(tmp) / "nope.json"))
            self.assertEqual(missing.returncode, 2)
            self.assertIn("error:", (missing.stdout + missing.stderr).lower())
            binary = Path(tmp) / "bin.json"
            binary.write_bytes(bytes([255, 254, 0, 129]))
            r3 = run_cli("inspect", str(binary))
            self.assertEqual(r3.returncode, 2)
            msg3 = (r3.stdout + r3.stderr).lower()
            self.assertIn("utf-8", msg3)
            self.assertNotIn("traceback", msg3)

    def test_cli_prepare_and_inspect(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            ins = run_cli("inspect", str(SAMPLE))
            self.assertEqual(ins.returncode, 0, ins.stderr)
            info = json.loads(ins.stdout)
            self.assertEqual(info["paragraphs"], 4)
            self.assertEqual(info["pages"], [1, 2, 3, 4])
            self.assertEqual(info["recognized_as"], "case")
            wo_path = Path(tmp) / "workorder.json"
            r = run_cli("prepare", str(SAMPLE), "-o", str(wo_path))
            self.assertEqual(r.returncode, 0, r.stderr)
            wo = json.loads(wo_path.read_text("utf8"))
            self.assertEqual(len(wo["paragraphs"]), 4)
            self.assertIs(wo["preserved"]["fictional"], True)
            out = Path(tmp) / "result.json"
            r2 = run_cli("run", str(wo_path), "-o", str(out))
            self.assertEqual(r2.returncode, 0, r2.stderr)
            res = json.loads(out.read_text("utf8"))
            self.assertEqual(res["case_id"], "demo-nanopub-001")
            self.assertIs(res["fictional"], True)
            self.assertEqual(len(res["claims"]), 12)

    def test_demo_matches_gold_and_baseline_comparison(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            d = Path(tmp) / "demo"
            r = run_cli("demo", str(d))
            self.assertEqual(r.returncode, 0, r.stderr)
            info = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual(info["case_id"], "demo-nanopub-001")
            self.assertEqual(info["status"], "success")
            self.assertTrue(info["verify_ok"])
            self.assertTrue(info["gold_match"])
            self.assertEqual(info["claims"], 12)
            self.assertEqual(info["naive_claims"], 4)
            for name in ("result.json", "claims.csv", "naive.json", "comparison.json", "report.md", "verify.json"):
                self.assertTrue((d / name).is_file(), name)
            comp = json.loads((d / "comparison.json").read_text("utf8"))
            naive = comp["methods"]["naive"]["metrics"]
            skill = comp["methods"]["skill"]["metrics"]
            self.assertEqual(naive["claims_total"], 4)
            self.assertEqual(naive["atomic_ratio"], 0.0)
            self.assertEqual(naive["median_evidence_ratio"], 1.0)
            self.assertEqual(skill["claims_total"], 12)
            self.assertGreater(skill["atomic_ratio"], 0.8)
            self.assertLess(skill["median_evidence_ratio"], 0.5)
            self.assertEqual(skill["evidence_verbatim_ratio"], 1.0)
            self.assertEqual(skill["source_completeness_ratio"], 1.0)
            self.assertGreater(skill["qualifier_bearing_ratio"], naive["qualifier_bearing_ratio"])
            self.assertGreater(comp["deltas"]["atomic_claims"], 0)
            self.assertLess(comp["deltas"]["median_evidence_ratio"], 0)
            gold = json.loads((SKILL / "assets" / "sample-expected.json").read_text("utf8"))
            self.assertEqual(gold["claims_count"], 12)
            self.assertTrue(gold["fictional"])
            r2 = run_cli("demo", str(d))
            self.assertEqual(r2.returncode, 2)
            self.assertIn("error:", (r2.stdout + r2.stderr).lower())

    def test_compare_cli_matches_demo_metrics(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            out = Path(tmp) / "result.json"
            cmp_out = Path(tmp) / "comparison.json"
            self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(out)).returncode, 0)
            r = run_cli("compare", str(SAMPLE), str(out), "-o", str(cmp_out))
            self.assertEqual(r.returncode, 0, r.stderr)
            rep = json.loads(cmp_out.read_text("utf8"))
            self.assertEqual(rep["case_id"], "demo-nanopub-001")
            self.assertEqual(rep["methods"]["naive"]["metrics"]["claims_total"], 4)
            self.assertEqual(rep["methods"]["skill"]["metrics"]["claims_total"], 12)
            self.assertGreater(rep["methods"]["skill"]["metrics"]["atomic_ratio"], 0.8)
            self.assertEqual(json.loads(r.stdout), {"case_id": rep["case_id"], "naive": rep["methods"]["naive"]["metrics"],
                                                     "skill": rep["methods"]["skill"]["metrics"], "deltas": rep["deltas"]})

    def test_cjk_and_unicode_text_safe(self):
        case = make_case(["复合材料在可见光下对亚甲基蓝的去除率为 92.4%。该催化剂在五次循环后保持稳定。"])
        case["paper"]["authors"] = ["张三", "李四"]
        wo, res = build(case)
        self.assertEqual(len(res["claims"]), 2)
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["paper"]["authors"], ["张三", "李四"])
        self.assertEqual(res["claims"][0]["relation"], "has_value")
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(res["paragraphs"][0]["text"][ev["char_start"]:ev["char_end"]], ev["snippet"])

    def test_manual_supplement_breaks_verify(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            out = Path(tmp) / "result.json"
            self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(out)).returncode, 0)
            res = json.loads(out.read_text("utf8"))
            extra = copy.deepcopy(res["claims"][0])
            extra["claim_id"] = "C999"
            extra["nanopub_id"] = "urn:nanopub:claim:manual-unsupported"
            extra["text"] = "A manually added claim without source span"
            extra["evidence"]["char_start"] = 0
            extra["evidence"]["char_end"] = 5
            res["claims"].append(extra)
            bad = Path(tmp) / "edited.json"
            bad.write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
            v = run_cli("verify", str(SAMPLE), str(bad))
            self.assertEqual(v.returncode, 1)
            codes = {p["code"] for p in json.loads(v.stdout)["problems"]}
            self.assertIn("EVIDENCE_ROUNDTRIP_FAILED", codes)
            self.assertTrue({"RECOMPUTE_DRIFT", "SUMMARY_MISMATCH", "COUNT_MISMATCH"} & codes)


if __name__ == "__main__":
    unittest.main()
