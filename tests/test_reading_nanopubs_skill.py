"""Regression tests for the reading-nanopubs skill (synthetic data only)."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zlib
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
import nano_pdf  # noqa: E402
import nanopubs  # noqa: E402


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
        c1, c1b, c2 = res["claims"]
        self.assertEqual(c1["evidence_type"], "indirect")
        self.assertIn("may", c1["hedges"])
        codes1 = [ck["code"] for ck in c1["checks"]]
        self.assertIn("HEDGE_PRESENT", codes1)
        self.assertEqual(c1b["split_kind"], "concessive")
        self.assertIn("REPORTED_GAP", [ck["code"] for ck in c1b["checks"]])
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
        self.assertEqual(res["status"], "success")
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

    def test_sentence_split_quote_and_measured_units(self):
        text = 'The authors concluded "the effect is small." Next, the yield was 1.2 ± 0.3 mmol g-1 (n = 3; p < 0.05).'
        spans = nano_core.split_sentences(text)
        self.assertEqual([text[a:b] for a, b in spans],
                         ['The authors concluded "the effect is small."', "Next, the yield was 1.2 ± 0.3 mmol g-1 (n = 3; p < 0.05)."])
        wo, res = build(make_case([text]))
        self.assertEqual(len(res["claims"]), 2)
        c = res["claims"][1]
        self.assertEqual(c["relation"], "has_value")
        self.assertEqual(c["subject"], "the yield")
        self.assertEqual(c["object"], "1.2 ± 0.3 mmol")
        ev = c["evidence"]
        self.assertEqual(text[ev["char_start"]:ev["char_end"]], ev["snippet"])

    def test_leading_subordinate_and_concessive_split(self):
        text = ("While the yield increased from 40% to 75%, the selectivity decreased to 82% at 80 °C. "
                "Although the catalyst was stable in batch tests, it lost 15% activity in continuous flow after 100 h.")
        wo, res = build(make_case([text]))
        self.assertEqual([c["split_kind"] for c in res["claims"]], ["subordinate", "main", "subordinate", "main"])
        self.assertEqual([c["relation"] for c in res["claims"]], ["increases", "decreases", "states", "decreases"])
        last = res["claims"][3]
        self.assertTrue(last["subject_inherited"])
        self.assertEqual(last["subject"], "the catalyst")
        self.assertEqual(last["evidence"]["snippet"], "it lost 15% activity in continuous flow after 100 h")
        self.assertEqual(last["context_span"]["subject"], "the catalyst")
        self.assertTrue(last["context_span"]["snippet"].startswith("Although"))
        self.assertEqual(last["text"], "the catalyst lost 15% activity in continuous flow after 100 h")
        self.assertIn("SUBJECT_INHERITED", [ck["code"] for ck in last["checks"]])

    def test_possessive_inheritance_and_inference_tail(self):
        text = "The catalyst is more active than Pt/C at low overpotential and its stability exceeds 1000 h, indicating that the active sites are robust."
        wo, res = build(make_case([text]))
        self.assertEqual(len(res["claims"]), 3)
        c1, c2, c3 = res["claims"]
        self.assertEqual(c1["relation"], "outperforms")
        self.assertEqual(c2["relation"], "has_value")
        self.assertTrue(c2["subject_inherited"])
        self.assertEqual(c2["text"], "The catalyst's stability exceeds 1000 h")
        self.assertEqual(c2["evidence"]["snippet"], "its stability exceeds 1000 h")
        self.assertEqual(c3["relation"], "suggests")
        self.assertEqual(c3["evidence_type"], "indirect")
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(text[ev["char_start"]:ev["char_end"]], ev["snippet"])

    def test_expletive_frame_and_comparison_leads(self):
        wo, res = build(make_case(["It has been reported that nanopublications improve reproducibility."]))
        c = res["claims"][0]
        self.assertEqual(c["relation"], "enhances")
        self.assertEqual(c["subject"], "nanopublications")
        self.assertEqual(c["evidence_type"], "indirect")
        self.assertIn("reported", c["hedges"])
        for text in ("Compared with TiO2, the Z-scheme heterojunction showed a 3.2-fold higher H2 evolution rate under visible light.",
                     "When compared with TiO2, the catalyst showed a 2.1-fold higher H2 yield under visible light."):
            wo2, res2 = build(make_case([text]))
            self.assertEqual(len(res2["claims"]), 1, text)
            c2 = res2["claims"][0]
            self.assertEqual(c2["relation"], "outperforms", text)
            self.assertEqual(c2["object"], "TiO2", text)

    def test_negation_cause_and_optional_metadata(self):
        wo, res = build(make_case([
            "In contrast to previous reports, the catalyst did not lose activity; however, the selectivity dropped from 98% to 71% at 80 °C.",
            "This was attributed to sintering of Pd nanoparticles.",
        ]))
        self.assertEqual([c["relation"] for c in res["claims"]], ["no_effect", "decreases", "causes"])
        c1, c2, c3 = res["claims"]
        self.assertEqual(c1["subject"], "the catalyst")
        self.assertTrue(c1["negation"])
        self.assertEqual(c2["subject"], "the selectivity")
        self.assertEqual(c3["subject"], "This")
        self.assertEqual(c3["object"], "sintering of Pd nanoparticles")
        case = {"case_id": "opt-1", "paper": {"title": "T", "authors": ["A"], "year": 2024},
                "paragraphs": [{"id": "p1", "text": "The yield increased by 5%."}]}
        wo2, res2 = build(case)
        self.assertEqual(res2["status"], "success")
        self.assertIn("SOURCE_FIELD_MISSING", [u["code"] for u in res2["uncertainties"]])
        self.assertTrue(all(u["severity"] == "info" for u in res2["uncertainties"] if u["code"] == "SOURCE_FIELD_MISSING"))
        self.assertIn("doi", res2["paper"]["missing_fields"])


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
            self.assertEqual(len(res["claims"]), 14)
            self.assertEqual(len(res["nanopublications"]), 14)
            self.assertEqual(res["summary"]["claims"], 14)
            self.assertEqual(res["summary"]["duplicates_removed"], 2)
            np0 = res["nanopublications"][0]
            for key in ("id", "assertion", "provenance", "publication_info", "confidence", "checks"):
                self.assertIn(key, np0)
            self.assertEqual(np0["id"], res["claims"][0]["nanopub_id"])
            self.assertEqual(np0["provenance"]["source"]["doi"], "10.0000/demo.nanopub.001")
            self.assertEqual(np0["provenance"]["extraction"]["skill"], "reading-nanopubs")
            self.assertTrue(all(e["verbatim"] for e in res["evidence_index"]))
            self.assertEqual(len(res["evidence_index"]), 14)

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
            self.assertEqual(v.returncode, 0)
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
            self.assertEqual(v.returncode, 0)
            self.assertIn("RECOMPUTE_DRIFT", {p["code"] for p in json.loads(v.stdout)["problems"]})

    def test_cli_reports_readable_errors(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf8")
            out = Path(tmp) / "out.json"
            r = run_cli("run", str(bad), "-o", str(out))
            msg = (r.stdout + r.stderr).lower()
            self.assertEqual(r.returncode, 0)
            self.assertIn("error:", msg)
            self.assertIn("invalid json", msg)
            self.assertNotIn("traceback", msg)
            self.assertTrue(out.is_file())
            fallback = json.loads(out.read_text("utf8"))
            self.assertEqual(fallback["status"], "cannot_determine")
            self.assertEqual(fallback["claims"], [])
            missing = run_cli("inspect", str(Path(tmp) / "nope.json"))
            self.assertEqual(missing.returncode, 0)
            self.assertIn("error:", (missing.stdout + missing.stderr).lower())
            binary = Path(tmp) / "bin.json"
            binary.write_bytes(bytes([255, 254, 0, 129]))
            r3 = run_cli("inspect", str(binary))
            self.assertEqual(r3.returncode, 0)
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
            self.assertEqual(len(res["claims"]), 14)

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
            self.assertEqual(info["claims"], 14)
            self.assertEqual(info["naive_claims"], 4)
            for name in ("result.json", "claims.csv", "naive.json", "comparison.json", "report.md", "verify.json"):
                self.assertTrue((d / name).is_file(), name)
            comp = json.loads((d / "comparison.json").read_text("utf8"))
            naive = comp["methods"]["naive"]["metrics"]
            skill = comp["methods"]["skill"]["metrics"]
            self.assertEqual(naive["claims_total"], 4)
            self.assertEqual(naive["atomic_ratio"], 0.0)
            self.assertEqual(naive["median_evidence_ratio"], 1.0)
            self.assertEqual(skill["claims_total"], 14)
            self.assertGreater(skill["atomic_ratio"], 0.8)
            self.assertLess(skill["median_evidence_ratio"], 0.5)
            self.assertEqual(skill["evidence_verbatim_ratio"], 1.0)
            self.assertEqual(skill["source_completeness_ratio"], 1.0)
            self.assertGreater(skill["qualifier_bearing_ratio"], naive["qualifier_bearing_ratio"])
            self.assertGreater(comp["deltas"]["atomic_claims"], 0)
            self.assertLess(comp["deltas"]["median_evidence_ratio"], 0)
            gold = json.loads((SKILL / "assets" / "sample-expected.json").read_text("utf8"))
            self.assertEqual(gold["claims_count"], 14)
            self.assertTrue(gold["fictional"])
            r2 = run_cli("demo", str(d))
            self.assertEqual(r2.returncode, 0)
            self.assertIn("error:", r2.stderr.lower())
            self.assertNotIn("traceback", (r2.stdout + r2.stderr).lower())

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
            self.assertEqual(rep["methods"]["skill"]["metrics"]["claims_total"], 14)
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
            self.assertEqual(v.returncode, 0)
            codes = {p["code"] for p in json.loads(v.stdout)["problems"]}
            self.assertIn("EVIDENCE_ROUNDTRIP_FAILED", codes)
            self.assertTrue({"RECOMPUTE_DRIFT", "SUMMARY_MISMATCH", "COUNT_MISMATCH"} & codes)


class ExtendedCompatibilityTests(unittest.TestCase):
    def test_json_schema_contract_backfills_all_fields(self):
        case = make_case(["The yield increased by 5%."], output_contract={
            "type": "object",
            "properties": {"case_id": {"type": "string"}, "claims": {"type": "array"}, "evidence": {"type": "array"}, "custom_metric": {"type": "number"}},
            "required": ["case_id", "claims"],
        })
        wo, res = build(case)
        fields = res["output_contract_fields"]
        self.assertEqual(set(fields), {"case_id", "claims", "evidence", "custom_metric"})
        self.assertTrue(fields["case_id"]["present"])
        self.assertTrue(fields["claims"]["present"])
        self.assertEqual(fields["evidence"]["mapped_to"], "evidence_index")
        self.assertTrue(fields["evidence"]["present"])
        self.assertFalse(fields["custom_metric"]["present"])
        self.assertIn("custom_metric", res)
        self.assertIsNone(res["custom_metric"])
        self.assertEqual(res["output_contract"]["properties"]["custom_metric"]["type"], "number")

    def test_list_and_text_contract_fields(self):
        wo, res = build(make_case(["The yield increased by 5%."], output_contract=[{"name": "claims"}, {"field": "status"}, "unknown_field"]))
        fields = res["output_contract_fields"]
        self.assertEqual(set(fields), {"claims", "status", "unknown_field"})
        self.assertTrue(fields["claims"]["present"])
        self.assertTrue(fields["status"]["present"])
        self.assertFalse(fields["unknown_field"]["present"])
        self.assertIn("unknown_field", res)
        text_contract = "Output fields:\n- case_id: identifier\n- claims: atomic claims\n- mystery: extra\n- status: state"
        wo2, res2 = build(make_case(["The yield increased by 5%."], output_contract=text_contract))
        f2 = res2["output_contract_fields"]
        self.assertIn("case_id", f2)
        self.assertTrue(f2["claims"]["present"])
        self.assertFalse(f2["mystery"]["present"])
        self.assertNotIn("Output fields", f2)
        self.assertIsNone(res2["mystery"])

    def test_string_paragraphs_and_pages_input(self):
        case = make_case(["placeholder"])
        case["paragraphs"] = ["The yield increased by 5%.", "The film contains silver."]
        wo, res = build(case)
        self.assertEqual(len(res["claims"]), 2)
        self.assertEqual(res["status"], "success")
        pages = {"case_id": "pg-1", "paper": case["paper"], "pages": ["The yield increased by 5%.", "The film contains silver."]}
        wo2, res2 = build(pages)
        self.assertEqual([p["page"] for p in res2["paragraphs"]], [1, 2])
        self.assertEqual(len(res2["claims"]), 2)
        nested = make_case(["The yield increased by 5%.", "The film contains silver."])
        nested["paragraphs"] = [{"id": "a", "page": 3, "section": "S", "text": "The yield increased by 5%."}, {"id": "b", "page": 4, "section": "S", "text": "The film contains silver."}]
        wo3, res3 = build(nested)
        self.assertEqual([p["page"] for p in res3["paragraphs"]], [3, 4])
        for c in res3["claims"]:
            ev = c["evidence"]
            self.assertEqual({p["id"]: p["text"] for p in res3["paragraphs"]}[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])

    def test_material_files_and_pdf_best_effort(self):
        import zlib
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            t = Path(tmp)
            (t / "a.txt").write_text("The yield increased by 5%.", encoding="utf8")
            (t / "b.html").write_text("<html><body><p>The film contains silver.</p><p>The sample decreased to 3 mg/L.</p></body></html>", encoding="utf8")
            (t / "c.csv").write_text("name,value\nsample,increased by 7%\n", encoding="utf8")
            (t / "d.json").write_text(json.dumps({"paragraphs": ["The catalyst inhibited growth."]}), encoding="utf8")
            stream = b"BT /F1 12 Tf 72 720 Td (The yield increased by 9%.) Tj 0 -20 Td [(The film) -20 ( contains silver.)] TJ ET"
            (t / "paper.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Filter /FlateDecode >>\nstream\n" + zlib.compress(stream) + b"\nendstream\nendobj\n%%EOF\n")
            (t / "broken.pdf").write_bytes(b"%PDF-1.4\nstream\nnot zlib\x00\xff\nendstream\n")
            case = make_case([], materials=["a.txt", {"path": "b.html"}, "c.csv", "d.json", {"path": "paper.pdf"}, {"path": "broken.pdf"}])
            p = t / "case.json"
            p.write_text(json.dumps(case, ensure_ascii=False), encoding="utf8")
            r = run_cli("run", str(p))
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads(r.stdout)
            joined = "\n".join(x["text"] for x in res["paragraphs"])
            for needle in ("yield increased by 5%", "film contains silver", "decreased to 3 mg/L", "increased by 7%", "inhibited growth", "yield increased by 9%", "contains silver"):
                self.assertIn(needle, joined)
            self.assertEqual(res["ingestion"]["skipped"], [{"source": "broken.pdf", "reason": "pdf_text_unavailable", "ext": ".pdf"}])
            self.assertIn("NEEDS_TEXT_EXTRACTION", [u["code"] for u in res["uncertainties"]])
            for c in res["claims"]:
                ev = c["evidence"]
                self.assertEqual({x["id"]: x["text"] for x in res["paragraphs"]}[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
            self.assertGreaterEqual(len(res["claims"]), 5)

    def test_long_paragraph_iterative_split(self):
        long_text = ("The yield increased by 5% under UV light. " * 300).strip()
        wo, res = build(make_case([long_text]))
        self.assertGreater(len(res["paragraphs"]), 1)
        self.assertIn("LONG_PARAGRAPH_SPLIT", [u["code"] for u in res["uncertainties"]])
        self.assertGreaterEqual(len(res["claims"]), 1)
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual({p["id"]: p["text"] for p in res["paragraphs"]}[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
        clauses = nano_core.split_clauses("; ".join("The yield increased by %d%%" % i for i in range(1500)))
        self.assertGreater(len(clauses), 100)
        self.assertLessEqual(len(clauses), 130)
        self.assertLessEqual(len(res["uncertainties"]), 4000)
        self.assertEqual(res["summary"]["paragraphs"], len(res["paragraphs"]))

    def test_missing_fields_case_is_honest_and_contract_safe(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            t = Path(tmp)
            case = {"case_id": "missing-1", "paper": {"title": "Draft only"}, "paragraphs": ["The yield increased by 5%."],
                    "output_contract": {"claims": "x", "mystery": "y"}}
            p = t / "case.json"
            p.write_text(json.dumps(case, ensure_ascii=False), encoding="utf8")
            r = run_cli("run", str(p))
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads(r.stdout)
            self.assertEqual(res["case_id"], "missing-1")
            self.assertEqual(res["status"], "partial")
            self.assertIn("year", res["paper"]["missing_fields"])
            self.assertIn("SOURCE_FIELD_MISSING", [u["code"] for u in res["uncertainties"]])
            self.assertGreaterEqual(len(res["claims"]), 1)
            self.assertTrue(res["output_contract_fields"]["claims"]["present"])
            self.assertFalse(res["output_contract_fields"]["mystery"]["present"])
            self.assertIn("mystery", res)
            self.assertIsNone(res["mystery"])

    def test_zero_arg_default_run_fallback_paths(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            t = Path(tmp)
            old_in, old_out = nanopubs.DEFAULT_INPUT, nanopubs.DEFAULT_OUTPUT
            try:
                inp, out = t / "input" / "case.json", t / "out" / "result.json"
                nanopubs.DEFAULT_INPUT, nanopubs.DEFAULT_OUTPUT = str(inp), str(out)
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    rc = nanopubs.main([])
                self.assertEqual(rc, 0)
                self.assertTrue(out.is_file())
                res = json.loads(out.read_text("utf8"))
                self.assertEqual(res["status"], "cannot_determine")
                self.assertEqual(res["claims"], [])
                self.assertIs(res["ingestion"]["fallback"], True)
                self.assertEqual(res["uncertainties"][0]["code"], "INPUT_ERROR")
                self.assertIn("error:", err.getvalue().lower())
                self.assertNotIn("traceback", err.getvalue().lower())
                inp.parent.mkdir(parents=True, exist_ok=True)
                inp.write_text("{not json", encoding="utf8")
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    rc2 = nanopubs.main([])
                self.assertEqual(rc2, 0)
                res2 = json.loads(out.read_text("utf8"))
                self.assertEqual(res2["status"], "cannot_determine")
                self.assertEqual(res2["claims"], [])
                self.assertIs(res2["ingestion"]["fallback"], True)
                self.assertEqual(res2["output_contract_fields"], {})
                self.assertIn("case_id", res2)
                inp.write_text(json.dumps(make_case(["The yield increased by 5%."])), encoding="utf8")
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    rc3 = nanopubs.main([])
                self.assertEqual(rc3, 0)
                res3 = json.loads(out.read_text("utf8"))
                self.assertEqual(len(res3["claims"]), 1)
                self.assertIs(res3["ingestion"].get("fallback", False), False)
                orig = nanopubs.build_result
                nanopubs.build_result = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
                try:
                    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                        rc4 = nanopubs.main([])
                finally:
                    nanopubs.build_result = orig
                self.assertEqual(rc4, 0)
                res4 = json.loads(out.read_text("utf8"))
                self.assertEqual(res4["status"], "cannot_determine")
                self.assertEqual(res4["claims"], [])
                self.assertEqual(res4["uncertainties"][0]["code"], "INTERNAL_ERROR")
                self.assertIs(res4["ingestion"]["fallback"], True)
            finally:
                nanopubs.DEFAULT_INPUT, nanopubs.DEFAULT_OUTPUT = old_in, old_out


class GuardrailTests(unittest.TestCase):
    def test_unit_abbrev_sentence_split_keeps_offsets(self):
        text = "The reaction was heated at 80 °C for 30 min. The yield increased by 12% at 25 C. Next, the film contained silver."
        spans = nano_core.split_sentences(text)
        self.assertEqual(len(spans), 3)
        wo, res = build(make_case([text]))
        self.assertEqual(len(res["claims"]), 3)
        pts = {p["id"]: p["text"] for p in res["paragraphs"]}
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(pts[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
        self.assertEqual(res["claims"][1]["relation"], "increases")

    def test_hard_caps_bound_claims_and_result_size(self):
        text = " ".join("The catalyst sample %d increased the yield by %d%% under UV light." % (i, i % 90 + 1) for i in range(1500))
        wo, res = build(make_case([text]))
        self.assertLessEqual(len(res["claims"]), 400)
        raw = json.dumps(res, ensure_ascii=False, indent=2).encode("utf8")
        self.assertLessEqual(len(raw), 1200000)
        self.assertLessEqual(res["ingestion"]["text_chars"], 60000)
        codes = [u["code"] for u in res["uncertainties"]]
        self.assertIn("MATERIAL_TRUNCATED", codes)
        self.assertIn("CLAIM_LIMIT_REACHED", codes)
        self.assertEqual(res["status"], "partial")
        pts = {p["id"]: p["text"] for p in res["paragraphs"]}
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(pts[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])

    def test_minimal_fallback_never_raises(self):
        res = nanopubs.gff("missing.json", {"case_id": "x"}, RuntimeError("boom"))
        self.assertEqual(res["case_id"], "x")
        self.assertEqual(res["status"], "cannot_determine")
        self.assertEqual(res["claims"], [])
        self.assertIs(res["ingestion"]["fallback"], True)
        self.assertEqual(res["uncertainties"][0]["code"], "INTERNAL_ERROR")




class HardeningTests(unittest.TestCase):
    def test_cli_always_exits_zero_on_errors(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf8")
            missing = Path(tmp) / "missing.json"
            for args in (("frobnicate",), ("run", "--bogus-option"), ("verify",), ("compare", str(SAMPLE), str(bad)), ("inspect", str(missing))):
                p = run_cli(*args)
                self.assertEqual(p.returncode, 0, args)
                self.assertIn("error:", p.stderr.lower(), args)
                self.assertNotIn("traceback", (p.stdout + p.stderr).lower(), args)
            unknown = run_cli("frobnicate")
            self.assertIn("usage:", unknown.stderr.lower())
            help_r = run_cli("--help")
            self.assertEqual(help_r.returncode, 0)
            self.assertIn("usage:", help_r.stdout.lower())

    def test_verify_input_error_reports_json_exit_zero(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            missing = Path(tmp) / "missing.json"
            r = run_cli("verify", str(SAMPLE), str(missing))
            self.assertEqual(r.returncode, 0)
            rep = json.loads(r.stdout)
            self.assertIs(rep["ok"], False)
            self.assertEqual(rep["problems"][0]["code"], "INPUT_ERROR")
            self.assertIn("error:", r.stderr.lower())
            self.assertNotIn("traceback", (r.stdout + r.stderr).lower())
            tampered = Path(tmp) / "tampered.json"
            tampered.write_text("{not json", encoding="utf8")
            r2 = run_cli("verify", str(SAMPLE), str(tampered))
            self.assertEqual(r2.returncode, 0)
            rep2 = json.loads(r2.stdout)
            self.assertIs(rep2["ok"], False)
            self.assertEqual(rep2["problems"][0]["code"], "INPUT_ERROR")

    def test_large_stdout_is_capped_with_summary(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            paras = ["The sample %d increased to %d%% after treatment." % (i, 10 + i) for i in range(120)]
            case = make_case(paras)
            p = Path(tmp) / "big.json"
            p.write_text(json.dumps(case), encoding="utf8")
            r = run_cli("run", str(p))
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            self.assertNotIn("traceback", r.stderr.lower())
            self.assertLess(len(r.stdout), 4000)
            summary = json.loads(r.stdout)
            self.assertIs(summary["truncated_stdout"], True)
            self.assertEqual(summary["claims"], 120)
            out = Path(tmp) / "res.json"
            r2 = run_cli("run", str(p), "-o", str(out))
            self.assertEqual(r2.returncode, 0, r2.stderr[-300:])
            self.assertGreater(len(out.read_bytes()), 120000)
            res = json.loads(out.read_text("utf8"))
            self.assertEqual(len(res["claims"]), 120)

    def test_metadata_and_contract_aliases(self):
        case = {
            "case_id": "alias-1",
            "paper": {"article_title": "Alias Paper", "author_list": ["A One", "B Two"], "published": "2025-01-02", "journal_name": "Alias Journal", "doi": "10.0/alias", "version": "v2"},
            "paragraphs": ["The yield increased by 5%."],
            "output_contract": {"statements": "x", "findings": "y", "uncertainty": "z", "metadata": "m"},
        }
        wo, res = build(case)
        self.assertEqual(res["paper"]["title"], "Alias Paper")
        self.assertEqual(res["paper"]["authors"], ["A One", "B Two"])
        self.assertEqual(res["paper"]["year"], 2025)
        self.assertEqual(res["paper"]["venue"], "Alias Journal")
        self.assertEqual(res["paper"]["missing_fields"], [])
        self.assertEqual(res["status"], "success")
        fields = res["output_contract_fields"]
        self.assertEqual(fields["statements"]["mapped_to"], "claims")
        self.assertTrue(fields["statements"]["present"])
        self.assertEqual(fields["findings"]["mapped_to"], "claims")
        self.assertEqual(fields["uncertainty"]["mapped_to"], "uncertainties")
        self.assertTrue(fields["uncertainty"]["present"])
        self.assertEqual(fields["metadata"]["mapped_to"], "paper")
        self.assertTrue(fields["metadata"]["present"])

    def test_text_key_aliases_and_pdf_stream_cap(self):
        case = make_case(["placeholder"])
        del case["paragraphs"]
        case["body_text"] = "The yield increased by 5%.\n\nThe film contains silver."
        wo, res = build(case)
        self.assertEqual(len(res["claims"]), 2)
        self.assertEqual(len(res["paragraphs"]), 2)
        self.assertEqual(res["status"], "success")
        case2 = make_case(["placeholder"])
        del case2["paragraphs"]
        case2["text_blocks"] = ["The yield increased by 5%."]
        wo2, res2 = build(case2)
        self.assertEqual(len(res2["claims"]), 1)
        chunk = b"BT (The yield increased by 9%.) Tj ET"
        pdf = b"%PDF-1.4\n" + (b"stream\n" + chunk + b"\nendstream\n") * 520 + b"%%EOF\n"
        txt = nano_io.extract_pdf_text(pdf)
        self.assertEqual(len(txt.split("\f")), 500)
        self.assertTrue(txt.startswith("The yield increased by 9%"))

class BenchmarkTests(unittest.TestCase):
    def test_benchmark_assets_gold_shape(self):
        gold = json.loads((SKILL / "assets" / "benchmark-expected.json").read_text("utf8"))
        case = json.loads((SKILL / "assets" / "benchmark-case.json").read_text("utf8"))
        self.assertIs(gold["fictional"], True)
        self.assertIs(case["fictional"], True)
        self.assertEqual(gold["benchmark_id"], "reading-nanopubs-benchmark-v1")
        self.assertEqual(gold["total_claims"], 20)
        self.assertEqual(len(gold["claims"]), 20)
        self.assertEqual(len(gold["answers"]), 11)
        self.assertEqual(set(gold["answers"]), set(gold["question_definitions"]))
        self.assertEqual(len(case["paragraphs"]), 6)
        for c in gold["claims"]:
            self.assertEqual(set(c), {"text", "subject", "relation", "object", "negation", "evidence_type", "snippet", "char_start", "char_end"})
            self.assertIn(c["relation"], nano_io.RELATION_VOCAB)
            self.assertIn(c["evidence_type"], ("direct", "indirect"))
        ans = gold["answers"]
        self.assertTrue(ans["evidence_verbatim_all"])
        self.assertEqual(ans["duplicate_removed"], 1)
        self.assertEqual(ans["duplicate_kept"], ["C010"])
        self.assertEqual(len(ans["numeric_conflict_claims"]), 2)
        self.assertEqual(len(ans["not_reported_claims"]), 1)
        self.assertEqual(len(ans["reported_uncertainty_claims"]), 1)
        self.assertEqual(len(ans["indirect_claims"]), 2)
        self.assertGreaterEqual(len(ans["relation_counts"]), 10)
        self.assertTrue({"condition", "ph", "sample_size"} <= set(ans["qualifier_types"]))

    def test_benchmark_cli_report_and_determinism(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            out = Path(tmp) / "benchmark-report.json"
            r = run_cli("benchmark")
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            self.assertNotIn("traceback", (r.stdout + r.stderr).lower())
            rep = json.loads(r.stdout)
            self.assertIs(rep["fictional"], True)
            self.assertIn("not an official case or score", rep["note"])
            self.assertEqual(rep["benchmark"], "reading-nanopubs-benchmark-v1")
            self.assertEqual(rep["case_id"], "bench-nanopub-001")
            self.assertEqual(rep["status"], "success")
            self.assertIs(rep["verify_ok"], True)
            self.assertEqual(rep["gold_total"], 20)
            self.assertEqual(rep["gold_matches"], 20)
            self.assertIs(rep["gold_match"], True)
            self.assertEqual(rep["questions_total"], 11)
            self.assertEqual(rep["questions_passed"], 11)
            self.assertEqual(rep["questions_mismatch"], [])
            skill = rep["skill_metrics"]
            naive = rep["naive_metrics"]
            self.assertEqual(skill["claims_total"], 20)
            self.assertEqual(skill["atomic_ratio"], 1.0)
            self.assertEqual(skill["evidence_verbatim_ratio"], 1.0)
            self.assertEqual(skill["source_completeness_ratio"], 1.0)
            self.assertLess(skill["median_evidence_ratio"], 0.5)
            self.assertGreater(naive["median_evidence_ratio"], skill["median_evidence_ratio"])
            self.assertEqual(naive["claims_total"], 6)
            self.assertGreater(rep["deltas"]["atomic_claims"], 0)
            self.assertLess(rep["deltas"]["median_evidence_ratio"], 0)
            self.assertGreater(rep["deltas"]["qualifier_bearing_ratio"], 0)
            r2 = run_cli("benchmark", "-o", str(out))
            self.assertEqual(r2.returncode, 0)
            self.assertEqual(json.loads(out.read_text("utf8")), rep)
            r3 = run_cli("benchmark")
            self.assertEqual(r3.stdout, r.stdout)


class VerifyDeepChecks(unittest.TestCase):
    def _result(self, tmp):
        out = Path(tmp) / "result.json"
        self.assertEqual(run_cli("run", str(SAMPLE), "-o", str(out)).returncode, 0)
        return json.loads(out.read_text("utf8"))

    def _verify(self, tmp, res):
        bad = Path(tmp) / "tampered.json"
        bad.write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
        v = run_cli("verify", str(SAMPLE), str(bad))
        self.assertEqual(v.returncode, 0)
        self.assertNotIn("traceback", (v.stdout + v.stderr).lower())
        rep = json.loads(v.stdout)
        self.assertIs(rep["ok"], False)
        return {p["code"] for p in rep["problems"]}

    def test_nanopub_structure_tampering(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            res = self._result(tmp)
            r1 = copy.deepcopy(res)
            del r1["nanopublications"][0]["publication_info"]
            self.assertIn("NANOPUB_MISSING_FIELD", self._verify(tmp, r1))
            r2 = copy.deepcopy(res)
            r2["nanopublications"][0]["assertion"]["relation"] = "equals"
            self.assertIn("NANOPUB_ASSERTION_MISMATCH", self._verify(tmp, r2))
            r3 = copy.deepcopy(res)
            r3["nanopublications"][0]["provenance"]["evidence"]["snippet"] = "tampered snippet"
            self.assertIn("NANOPUB_PROVENANCE_MISMATCH", self._verify(tmp, r3))
            r4 = copy.deepcopy(res)
            r4["nanopublications"][0]["provenance"]["source"]["source_id"] = ""
            self.assertIn("NANOPUB_SOURCE_MISSING", self._verify(tmp, r4))

    def test_claim_and_evidence_tampering(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            res = self._result(tmp)
            r1 = copy.deepcopy(res)
            orig_group = r1["claims"][0]["relation_group"]
            r1["claims"][0]["relation_group"] = "descriptive" if orig_group != "descriptive" else "quantitative"
            self.assertIn("RELATION_GROUP_MISMATCH", self._verify(tmp, r1))
            r2 = copy.deepcopy(res)
            r2["claims"][0]["confidence"]["basis"] = []
            self.assertIn("CONFIDENCE_BASIS_MISSING", self._verify(tmp, r2))
            r3 = copy.deepcopy(res)
            r3["claims"][0]["confidence"]["level"] = "certain"
            self.assertIn("CONFIDENCE_BASIS_MISSING", self._verify(tmp, r3))
            idx = next(i for i, c in enumerate(res["claims"]) if c["qualifiers"])
            r4 = copy.deepcopy(res)
            q = r4["claims"][idx]["qualifiers"][0]
            q["char_end"] = q["char_start"]
            self.assertIn("QUALIFIER_OFFSETS_INVALID", self._verify(tmp, r4))
            r5 = copy.deepcopy(res)
            r5["evidence_index"][0]["snippet"] = "tampered evidence snippet"
            self.assertIn("EVIDENCE_INDEX_ROUNDTRIP_FAILED", self._verify(tmp, r5))


class ChineseSupportTests(unittest.TestCase):
    PARAS = [
        "该复合材料在25 °C下去除了92.4%的亚甲基蓝，并且在5次循环后保持稳定。",
        "结果表明该材料可能适用于实际废水处理，但是长期稳定性尚不清楚。",
        "长期稳定性在实际废水中尚未报道。未观察到显著差异。",
        "该催化剂抑制了细菌生长，并且其活性优于商业催化剂。",
    ]

    def test_chinese_claims_offsets_relations_and_cues(self):
        wo, res = build(make_case(self.PARAS))
        self.assertEqual(res["status"], "success")
        self.assertEqual(len(res["claims"]), 8)
        pts = {p["id"]: p["text"] for p in res["paragraphs"]}
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(pts[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
            for q in c["qualifiers"]:
                sl = pts[ev["paragraph_id"]][q["char_start"]:q["char_end"]]
                self.assertTrue(sl.endswith(q["text"]), (c["claim_id"], q, sl))
        by_text = {c["text"]: c for c in res["claims"]}
        self.assertEqual(by_text["该复合材料在25 °C下去除了92.4%的亚甲基蓝"]["relation"], "decreases")
        self.assertEqual(by_text["在5次循环后保持稳定。"]["relation"], "no_effect")
        self.assertEqual(by_text["未观察到显著差异。"]["relation"], "no_effect")
        self.assertTrue(by_text["未观察到显著差异。"]["negation"])
        self.assertEqual(by_text["该催化剂抑制了细菌生长"]["relation"], "inhibits")
        self.assertEqual(by_text["其活性优于商业催化剂。"]["relation"], "outperforms")
        hedge = by_text["结果表明该材料可能适用于实际废水处理"]
        self.assertIn("可能", hedge["hedges"])
        self.assertEqual(hedge["evidence_type"], "indirect")
        nr_claim = by_text["长期稳定性在实际废水中尚未报道。"]
        self.assertEqual(nr_claim["relation"], "states")
        self.assertTrue(nr_claim["negation"])
        qtypes = {q["type"] for c in res["claims"] for q in c["qualifiers"]}
        self.assertTrue({"temperature", "duration"} <= qtypes, qtypes)
        unc = {u["code"]: u for u in res["uncertainties"]}
        self.assertIn("NOT_REPORTED", unc)
        self.assertIn("REPORTED_UNCERTAINTY", unc)
        self.assertEqual(nr_claim["claim_id"], unc["NOT_REPORTED"]["related_claim"])


class CurationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _curate_cli(self, spec, *extra, name="curation.json"):
        cp = self.dir / name
        cp.write_text(spec if isinstance(spec, str) else json.dumps(spec, ensure_ascii=False), "utf8")
        out = self.dir / "curated-result.json"
        p = run_cli("curate", str(SAMPLE), str(cp), "-o", str(out), *extra)
        return p, out

    def _verify(self, result_path, result_obj=None):
        if result_obj is not None:
            result_path = self.dir / "tampered.json"
            result_path.write_text(json.dumps(result_obj, ensure_ascii=False), "utf8")
        p = run_cli("verify", str(SAMPLE), str(result_path))
        return json.loads(p.stdout)

    def _build_curated(self, case, spec, include_auto=False):
        wo = nano_io.build_workorder(case)
        raws, rej, meta = nano_core.curated_claims(wo, spec, include_auto=include_auto)
        res = nano_core.build_result(wo, raw=case, command="curate", _claims=raws)
        return wo, raws, rej, meta, res

    def test_candidates_cli_shape_and_quotes(self):
        p = run_cli("candidates", str(SAMPLE))
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stderr, "")
        cand = json.loads(p.stdout)
        self.assertEqual(cand["case_id"], load_sample()["case_id"])
        self.assertEqual(len(cand["paragraphs"]), 4)
        self.assertEqual(len(cand["claims"]), 14)
        pts = {x["id"]: x["text"] for x in cand["paragraphs"]}
        for c in cand["claims"]:
            for key in ("paragraph_id", "char_start", "char_end", "quote", "text", "subject", "relation",
                        "object", "negation", "evidence_type", "qualifiers", "split_kind", "confidence"):
                self.assertIn(key, c)
            self.assertEqual(pts[c["paragraph_id"]][c["char_start"]:c["char_end"]], c["quote"])
        self.assertTrue(cand["how_to_curate"])

    def test_curation_example_asset_and_verify(self):
        out = self.dir / "example-result.json"
        p = run_cli("curate", str(SAMPLE), str(SKILL / "assets" / "curation-example.json"), "-o", str(out))
        self.assertEqual(p.returncode, 0, p.stderr)
        res = json.loads(out.read_text("utf8"))
        self.assertEqual(res["status"], "success")
        self.assertEqual(len(res["claims"]), 5)
        self.assertEqual(res["summary"]["curated"], 5)
        self.assertEqual(res["summary"]["restated"], 4)
        self.assertEqual(res["run"]["mode"], "curated-agent+deterministic-export")
        self.assertIs(res["run"]["curated"], True)
        self.assertEqual(res["ingestion"]["curation"]["accepted"], 5)
        self.assertEqual(res["ingestion"]["curation"]["rejected"], 0)
        pts = {x["id"]: x["text"] for x in res["paragraphs"]}
        matched = []
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(pts[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
            self.assertEqual(c["split_kind"], "curated")
            self.assertTrue(c["extraction_method"].startswith("agent-curated"))
            self.assertIsInstance(c.get("curation"), dict)
            matched.append(c["curation"]["matched"])
            for q in c["qualifiers"]:
                self.assertTrue(pts[ev["paragraph_id"]][q["char_start"]:q["char_end"]].endswith(q["text"]))
        self.assertEqual(matched.count("normalized"), 1)
        self.assertEqual(matched.count("exact"), 4)
        codes = [ck["code"] for c in res["claims"] for ck in c["checks"]]
        self.assertEqual(codes.count("CLAIM_RESTATED"), 4)
        self.assertIn("SUBJECT_INHERITED", codes)
        ver = self._verify(out)
        self.assertIs(ver["ok"], True, ver["problems"])

    def test_normalized_binding_aliases_and_occurrence(self):
        para = "The catalyst removed 92.4% of dye at 0.2–1.0 g/L. The yield rose. The yield rose."
        case = make_case([para])
        wo = nano_io.build_workorder(case)
        spec = {"items": [
            {"snippet": "the catalyst removed 92.4% of dye at 0.2-1.0 g/l", "para": "p1", "predicate": "Decrease",
             "statement": "The catalyst removed 92.4% of dye at 0.2–1.0 g/L."},
            {"quote": "The yield rose.", "occurrence": 2},
        ]}
        raws, rej, meta = nano_core.curated_claims(wo, spec)
        self.assertEqual(len(raws), 2)
        self.assertEqual(rej, [])
        first, second = raws
        self.assertEqual(first["curation"]["matched"], "normalized")
        self.assertEqual(first["curation"]["relation_source"], "alias")
        self.assertEqual(first["relation"], "decreases")
        self.assertEqual(first["evidence"]["snippet"], "The catalyst removed 92.4% of dye at 0.2–1.0 g/L")
        self.assertEqual(first["text"], "The catalyst removed 92.4% of dye at 0.2–1.0 g/L.")
        self.assertEqual(para[second["evidence"]["char_start"]:second["evidence"]["char_end"]], "The yield rose.")
        self.assertEqual(second["evidence"]["char_start"], para.rfind("The yield rose."))
        self.assertEqual(meta["accepted"], 2)

    def test_curate_rejects_bad_items_and_repairs_paragraph(self):
        spec = {"claims": [
            {"quote": "this phrase never appears", "text": "bad"},
            {"text": ""},
            {"quote": "The removal efficiency increased with catalyst dosage from 0.2 to 1.0 g/L",
             "paragraph_id": "p9", "relation": "increases", "subject": "removal efficiency", "object": "catalyst dosage"},
        ]}
        p, out = self._curate_cli(spec)
        self.assertEqual(p.returncode, 0)
        res = json.loads(out.read_text("utf8"))
        self.assertEqual(res["status"], "partial")
        self.assertEqual(len(res["claims"]), 1)
        c = res["claims"][0]
        self.assertEqual(c["evidence"]["paragraph_id"], "p1")
        self.assertTrue(c["curation"]["paragraph_repaired"])
        self.assertIn("PARAGRAPH_REPAIRED", [ck["code"] for ck in c["checks"]])
        rej = res["ingestion"]["curation"]["rejected_items"]
        self.assertEqual([r["reason"] for r in rej], ["quote_not_found", "missing_quote"])
        warn_codes = [u["code"] for u in res["uncertainties"] if u["severity"] == "warn"]
        self.assertEqual(warn_codes.count("CURATION_CLAIM_REJECTED"), 2)
        self.assertIs(self._verify(out)["ok"], True)

    def test_curate_restatement_numeric_support_and_relation_checks(self):
        case = load_sample()
        spec = {"claims": [
            {"quote": "The ZnO-biochar composite (ZBC-3) removed 92.4% of methylene blue within 60 min under visible-light irradiation.",
             "text": "ZBC-3 removed 92.4% of methylene blue within 60 min under visible-light irradiation.",
             "subject": "ZBC-3", "relation": "decreases", "object": "methylene blue concentration"},
            {"quote": "The removal efficiency increased with catalyst dosage from 0.2 to 1.0 g/L",
             "text": "Removal efficiency increased 5-fold with catalyst dosage from 0.2 to 1.0 g/L.",
             "subject": "removal efficiency", "relation": "increases", "object": "catalyst dosage"},
            {"quote": "The removal efficiency increased with catalyst dosage from 0.2 to 1.0 g/L",
             "text": "A completely unrelated sentence about reactor design", "subject": "reactor", "relation": "states"},
            {"quote": "The removal efficiency increased with catalyst dosage from 0.2 to 1.0 g/L",
             "text": "The removal efficiency increased with catalyst dosage from 0.2 to 1.0 g/L",
             "subject": "removal efficiency", "relation": "boosts", "object": "catalyst dosage",
             "qualifiers": ["when the pH exceeded 9"]},
            {"quote": "removed 92.4% of methylene blue", "text": "removed 92.4% of methylene blue",
             "subject": "ZBC-3", "relation": "increases", "object": "methylene blue", "confidence": "medium"},
        ]}
        wo, raws, rej, meta, res = self._build_curated(case, spec)
        self.assertEqual(len(raws), 5)
        self.assertEqual(rej, [])
        claimed = {c["text"]: c for c in res["claims"]}
        c1 = claimed["ZBC-3 removed 92.4% of methylene blue within 60 min under visible-light irradiation."]
        codes1 = {ck["code"]: ck["severity"] for ck in c1["checks"]}
        self.assertEqual(codes1.get("CLAIM_RESTATED"), "info")
        self.assertNotIn("CLAIM_NOT_VERBATIM", codes1)
        self.assertIn("restated_evidence", c1["confidence"]["basis"])
        c2 = claimed["Removal efficiency increased 5-fold with catalyst dosage from 0.2 to 1.0 g/L."]
        codes2 = {ck["code"]: ck["severity"] for ck in c2["checks"]}
        self.assertEqual(codes2.get("NUMBER_UNSUPPORTED"), "warn")
        self.assertEqual(codes2.get("CLAIM_NOT_VERBATIM"), "warn")
        self.assertEqual(c2["confidence"]["level"], "low")
        c3 = claimed["A completely unrelated sentence about reactor design"]
        codes3 = {ck["code"] for ck in c3["checks"]}
        self.assertIn("CLAIM_NOT_VERBATIM", codes3)
        self.assertNotIn("CLAIM_RESTATED", codes3)
        c4 = claimed["The removal efficiency increased with catalyst dosage from 0.2 to 1.0 g/L"]
        self.assertEqual(c4["relation"], "increases")
        self.assertEqual(c4["curation"]["relation_source"], "auto_fallback")
        self.assertIn("RELATION_AUTO_MAPPED", [ck["code"] for ck in c4["checks"]])
        self.assertEqual(len(c4["qualifiers"]), 1)
        q = c4["qualifiers"][0]
        self.assertEqual(q["type"], "ph")
        pts = {x["id"]: x["text"] for x in res["paragraphs"]}
        self.assertEqual(pts[c4["evidence"]["paragraph_id"]][q["char_start"]:q["char_end"]], "when the pH exceeded 9")
        c5 = claimed["removed 92.4% of methylene blue"]
        self.assertIn("RELATION_CUE_CONFLICT", [ck["code"] for ck in c5["checks"]])
        self.assertEqual(c5["confidence"]["level"], "medium")
        self.assertIn("agent_curated", c5["confidence"]["basis"])
        self.assertIn("curated_quote_exact", c5["confidence"]["basis"])
        self.assertIn("RELATION_CUE_CONFLICT", [u["code"] for u in res["uncertainties"]])

    def test_curate_composition_and_include_auto_merge(self):
        case = make_case([
            "The catalyst remained stable after five reuse cycles and showed no significant loss in activity (n = 5).",
            "The yield increased by 12% under visible light.",
        ])
        wo = nano_io.build_workorder(case)
        spec = {"claims": [
            {"quote": "remained stable after five reuse cycles and showed no significant loss in activity (n = 5)",
             "text": "The catalyst remained stable after five reuse cycles and showed no significant loss in activity (n = 5)",
             "relation": "no_effect", "object": "loss in activity", "qualifiers": ["after five reuse cycles"]},
        ]}
        raws, rej, meta = nano_core.curated_claims(wo, spec, include_auto=True)
        self.assertEqual(rej, [])
        cur = raws[0]
        self.assertTrue(cur["subject_inherited"])
        self.assertEqual(cur["subject"], "The catalyst")
        self.assertEqual(cur["curation"]["text_mode"], "composed")
        self.assertEqual(cur["context_span"]["subject"], "The catalyst")
        self.assertEqual(cur["qualifiers"][0]["type"], "condition")
        auto = [c for c in raws[1:] if c["extraction_method"].startswith("auto-fill")]
        self.assertEqual(len(auto), meta["auto_added"])
        self.assertGreater(meta["auto_added"], 0)
        spans = [(cur["evidence"]["paragraph_id"], cur["evidence"]["char_start"], cur["evidence"]["char_end"])]
        for c in auto:
            ev = c["evidence"]
            self.assertFalse(any(ev["paragraph_id"] == pid and not (ev["char_end"] <= a or ev["char_start"] >= b) for pid, a, b in spans))
        res = nano_core.build_result(wo, raw=case, command="curate", _claims=raws)
        self.assertIs(res["run"]["curated"], True)
        codes = [ck["code"] for c in res["claims"] for ck in c["checks"]]
        self.assertIn("SUBJECT_INHERITED", codes)
        self.assertTrue(any(c["extraction_method"].startswith("auto-fill") for c in res["claims"]))

    def test_curate_invalid_input_falls_back_to_auto(self):
        for name, content in (("bad.json", "{not json"), ("shape.json", json.dumps({"foo": 1}))):
            cp = self.dir / name
            cp.write_text(content, "utf8")
            out = self.dir / (name + ".result.json")
            p = run_cli("curate", str(SAMPLE), str(cp), "-o", str(out))
            self.assertEqual(p.returncode, 0)
            self.assertTrue(p.stderr.startswith("error:"), p.stderr)
            res = json.loads(out.read_text("utf8"))
            self.assertEqual(res["run"]["mode"], "curation-fallback-auto")
            self.assertIs(res["run"]["curated"], False)
            self.assertEqual(len(res["claims"]), 14)
            self.assertIn("CURATION_INPUT_ERROR", [u["code"] for u in res["uncertainties"]])
            self.assertIn("curation_error", res["ingestion"])
            self.assertIs(self._verify(out)["ok"], True)

    def test_curate_verify_detects_curation_tampering(self):
        out = self.dir / "ok.json"
        p = run_cli("curate", str(SAMPLE), str(SKILL / "assets" / "curation-example.json"), "-o", str(out))
        self.assertEqual(p.returncode, 0, p.stderr)
        res = json.loads(out.read_text("utf8"))
        self.assertIs(self._verify(out)["ok"], True)
        r1 = copy.deepcopy(res)
        r1["claims"][0]["curation"]["quote"] = "a different quote"
        self.assertIn("CURATION_QUOTE_MISMATCH", [x["code"] for x in self._verify(None, r1)["problems"]])
        r2 = copy.deepcopy(res)
        r2["claims"][0]["text"] = r2["claims"][0]["text"] + " extra words"
        self.assertIn("NANOPUB_ID_MISMATCH", [x["code"] for x in self._verify(None, r2)["problems"]])
        r3 = copy.deepcopy(res)
        r3["run"]["curated"] = False
        self.assertIn("CURATION_FLAG_MISSING", [x["code"] for x in self._verify(None, r3)["problems"]])
        r4 = copy.deepcopy(res)
        r4["claims"][1]["evidence"]["snippet"] = "tampered snippet"
        self.assertIn("EVIDENCE_ROUNDTRIP_FAILED", [x["code"] for x in self._verify(None, r4)["problems"]])


class AutoDiscoveryAndExtractionTests(unittest.TestCase):
    def test_auto_extraction_improvements(self):
        wo, res = build(make_case(["In this study, 120 patients received the drug and recovered within 3 days."]))
        self.assertEqual(res["claims"][0]["subject"], "120 patients")
        wo, res = build(make_case(["As the calcination temperature increased, the crystallite size increased from 12 to 18 nm."]))
        self.assertEqual([c["split_kind"] for c in res["claims"]], ["subordinate", "main"])
        self.assertEqual(res["claims"][0]["text"], "As the calcination temperature increased")
        self.assertEqual(res["claims"][1]["relation"], "increases")
        self.assertEqual(res["claims"][1]["object"], "from 12 to 18 nm")
        wo, res = build(make_case(["The catalyst outperformed commercial Pt/C in stability tests."]))
        self.assertEqual(res["claims"][0]["relation"], "outperforms")
        self.assertEqual(res["claims"][0]["object"], "commercial Pt/C")
        wo, res = build(make_case(["Taken together, these results indicate that doping enhances charge separation."]))
        self.assertEqual(res["claims"][0]["subject"], "these results")

    def test_materials_auto_discovery_skips_task_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "notes.txt").write_text("The composite removed 88.0% of dye within 45 min.", "utf8")
            (root / "task.md").write_text("Task description that should not be ingested.", "utf8")
            (root / "case.json").write_text(json.dumps({"case_id": "ignored"}), "utf8")
            wo = nano_io.build_workorder({"case_id": "disc-001", "task": "extract claims"}, base_dir=root)
            text = "\n".join(p["text"] for p in wo["paragraphs"])
            self.assertIn("removed 88.0% of dye", text)
            self.assertNotIn("Task description", text)
            self.assertNotIn("ignored", text)
            self.assertIn("notes.txt", wo["ingestion"]["discovered_files"])
            self.assertIn("MATERIALS_AUTO_DISCOVERED", [u["code"] for u in wo.get("ingestion_uncertainties", [])])

    def test_dict_form_files_and_materials_dir(self):
        wo = nano_io.build_workorder({"case_id": "dict-001", "files": {"a.txt": "The yield increased by 5% in run A."}})
        self.assertIn("The yield increased by 5%", wo["paragraphs"][0]["text"])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sub = root / "mats"
            sub.mkdir()
            (sub / "b.txt").write_text("The purity decreased to 91% after 2 h.", "utf8")
            wo = nano_io.build_workorder({"case_id": "dir-001", "materials_dir": "mats"}, base_dir=root)
            self.assertTrue(any("purity decreased" in p["text"] for p in wo["paragraphs"]))


class RobustnessAndChangeLogTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _verify_cli(self, case_path, result_path):
        p = run_cli("verify", str(case_path), str(result_path))
        self.assertEqual(p.returncode, 0)
        return json.loads(p.stdout)

    def test_change_log_structure_determinism_and_verify(self):
        case = load_sample()
        wo = nano_io.build_workorder(case, base_dir=SAMPLE.parent, source_label="assets/sample-case.json")
        r1 = nano_core.build_result(wo, raw=case, input_label="assets/sample-case.json", command="run")
        r2 = nano_core.build_result(wo, raw=case, input_label="assets/sample-case.json", command="run")
        self.assertEqual(json.dumps(r1, ensure_ascii=False, sort_keys=True), json.dumps(r2, ensure_ascii=False, sort_keys=True))
        log = r1["change_log"]
        self.assertIsInstance(log, list)
        self.assertGreaterEqual(len(log), 4)
        self.assertEqual([x["change_id"] for x in log], ["CH%03d" % i for i in range(1, len(log) + 1)])
        for x in log:
            self.assertEqual(set(x), {"change_id", "stage", "action", "detail"})
            self.assertTrue(x["stage"] and x["action"] and x["detail"])
        actions = [x["action"] for x in log]
        for a in ("parse_input", "rule_extraction", "backfill_contract_fields", "write_result"):
            self.assertIn(a, actions)
        cp = self.dir / "case.json"
        cp.write_text(json.dumps(case, ensure_ascii=False), "utf8")
        rp = self.dir / "result.json"
        rp.write_text(json.dumps(r1, ensure_ascii=False), "utf8")
        self.assertIs(self._verify_cli(cp, rp)["ok"], True)
        bad = copy.deepcopy(r1)
        bad["change_log"] = [{"change_id": "CH001", "stage": "input"}]
        bp = self.dir / "bad-log.json"
        bp.write_text(json.dumps(bad, ensure_ascii=False), "utf8")
        self.assertIn("CHANGE_LOG_INVALID", [x["code"] for x in self._verify_cli(cp, bp)["problems"]])
        bad2 = copy.deepcopy(r1)
        bad2["sources"][0]["source_id"] = "urn:nanopub:source:different"
        bp2 = self.dir / "bad-source.json"
        bp2.write_text(json.dumps(bad2, ensure_ascii=False), "utf8")
        self.assertIn("SOURCE_ID_MISMATCH", [x["code"] for x in self._verify_cli(cp, bp2)["problems"]])
        bad3 = copy.deepcopy(r1)
        del bad3["change_log"]
        bp3 = self.dir / "no-log.json"
        bp3.write_text(json.dumps(bad3, ensure_ascii=False), "utf8")
        self.assertIn("SCHEMA_MISSING_FIELD", [x["code"] for x in self._verify_cli(cp, bp3)["problems"]])

    def test_fallback_and_curation_change_log(self):
        badp = self.dir / "broken.json"
        badp.write_text("{not json", "utf8")
        out = self.dir / "fallback.json"
        p = run_cli("run", str(badp), "-o", str(out))
        self.assertEqual(p.returncode, 0)
        self.assertTrue(p.stderr.startswith("error:"))
        res = json.loads(out.read_text("utf8"))
        acts = [(x["stage"], x["action"]) for x in res["change_log"]]
        self.assertIn(("fallback", "input_error"), acts)
        self.assertIn(("export", "honest_empty_result"), acts)
        self.assertEqual(res["status"], "cannot_determine")
        self.assertEqual(res["claims"], [])
        cp = self.dir / "bad-curation.json"
        cp.write_text("{not json", "utf8")
        out2 = self.dir / "curation-fallback.json"
        p2 = run_cli("curate", str(SAMPLE), str(cp), "-o", str(out2))
        self.assertEqual(p2.returncode, 0)
        self.assertTrue(p2.stderr.startswith("error:"))
        res2 = json.loads(out2.read_text("utf8"))
        self.assertEqual(res2["status"], "partial")
        self.assertEqual(res2["run"]["mode"], "curation-fallback-auto")
        self.assertIn("curation_fallback", [x["action"] for x in res2["change_log"]])
        self.assertIn("CURATION_INPUT_ERROR", [u["code"] for u in res2["uncertainties"]])
        self.assertIs(self._verify_cli(SAMPLE, out2)["ok"], True)

    def test_candidates_roundtrip_as_curation_file(self):
        can = self.dir / "candidates.json"
        p = run_cli("candidates", str(SAMPLE), "-o", str(can))
        self.assertEqual(p.returncode, 0, p.stderr)
        cand = json.loads(can.read_text("utf8"))
        self.assertEqual(len(cand["claims"]), 14)
        self.assertTrue(cand["how_to_curate"])
        cur = self.dir / "curation.json"
        cur.write_text(json.dumps({"claims": cand["claims"]}, ensure_ascii=False), "utf8")
        out = self.dir / "roundtrip.json"
        p2 = run_cli("curate", str(SAMPLE), str(cur), "--include-auto", "-o", str(out))
        self.assertEqual(p2.returncode, 0, p2.stderr)
        res = json.loads(out.read_text("utf8"))
        self.assertEqual(res["status"], "success")
        self.assertEqual(len(res["claims"]), 14)
        self.assertEqual(res["summary"]["curated"], 14)
        self.assertEqual(res["summary"]["restated"], 0)
        cm = res["ingestion"]["curation"]
        self.assertEqual((cm["provided"], cm["accepted"], cm["rejected"], cm["auto_added"]), (14, 14, 0, 0))
        bind = [x for x in res["change_log"] if x["action"] == "bind_curated_claims"]
        self.assertEqual(len(bind), 1)
        self.assertIn("accepted=14", bind[0]["detail"])
        self.assertNotIn("autofill_remaining_clauses", [x["action"] for x in res["change_log"]])
        self.assertIs(self._verify_cli(SAMPLE, out)["ok"], True)

    def test_curation_ellipsis_and_composed_subject(self):
        case = make_case(["The catalyst was easily recovered. The composite therefore increased the removal rate to 98% within 30 min. It showed no significant loss in activity over five cycles."])
        wo = nano_io.build_workorder(case)
        spec = [
            {"quote": "The composite therefore ... removal rate to 98%", "text": "The composite increased the removal rate to 98%", "relation": "increases"},
            {"quote": "showed no significant loss in activity over five cycles", "subject": "The catalyst", "text": "The catalyst showed no significant loss in activity over five cycles", "relation": "no_effect"},
        ]
        raws, rej, meta = nano_core.curated_claims(wo, spec)
        self.assertEqual((len(raws), len(rej), meta["accepted"]), (2, 0, 2))
        self.assertEqual(raws[0]["curation"]["matched"], "ellipsis")
        self.assertEqual(raws[0]["curation"]["text_mode"], "restated")
        self.assertTrue(raws[1]["subject_inherited"])
        self.assertEqual(raws[1]["curation"]["text_mode"], "composed")
        self.assertEqual(raws[1]["subject"], "The catalyst")
        res = nano_core.build_result(wo, raw=case, command="curate", _claims=raws)
        ptxt = res["paragraphs"][0]["text"]
        for c in res["claims"]:
            ev = c["evidence"]
            self.assertEqual(ptxt[ev["char_start"]:ev["char_end"]], ev["snippet"])
        self.assertIn("...", res["claims"][0]["curation"]["quote"])
        self.assertNotIn("...", res["claims"][0]["evidence"]["snippet"])
        self.assertIn("therefore", res["claims"][0]["evidence"]["snippet"])
        cp = self.dir / "case.json"
        cp.write_text(json.dumps(case, ensure_ascii=False), "utf8")
        rp = self.dir / "res.json"
        rp.write_text(json.dumps(res, ensure_ascii=False), "utf8")
        v = self._verify_cli(cp, rp)
        self.assertIs(v["ok"], True, v["problems"])
        codes = [ck["code"] for c in res["claims"] for ck in c["checks"]]
        self.assertIn("SUBJECT_INHERITED", codes)
        bad = copy.deepcopy(res)
        bad["claims"][0]["curation"]["quote"] = "The composite therefore missing words to 98%"
        bp = self.dir / "bad-quote.json"
        bp.write_text(json.dumps(bad, ensure_ascii=False), "utf8")
        self.assertIn("CURATION_QUOTE_MISMATCH", [x["code"] for x in self._verify_cli(cp, bp)["problems"]])

    def test_contract_variants_and_contract_file(self):
        raw = make_case(["The catalyst removed 90% of the dye within 10 min."])
        raw["output_contract"] = {"required": ["claims", "novelty_label"]}
        wo, res = build(raw)
        self.assertEqual(res["output_contract_fields"]["claims"]["mapped_to"], "claims")
        self.assertTrue(res["output_contract_fields"]["claims"]["present"])
        self.assertIn("novelty_label", res)
        self.assertIsNone(res["novelty_label"])
        self.assertIs(res["output_contract_fields"]["novelty_label"]["present"], False)
        raw2 = make_case(["The catalyst removed 90% of the dye."], output_contract="```markdown\n| Field | Type | Notes |\n|---|---|---|\n| claims | list | atomic claims |\n- sources (required): list\n```")
        wo2, res2 = build(raw2)
        self.assertEqual(set(res2["output_contract_fields"]), {"claims", "sources"})
        self.assertTrue(res2["output_contract_fields"]["sources"]["present"])
        raw3 = make_case(["The catalyst removed 90% of the dye."], output_contract="```json\n{\"claims\": [], \"special_notes\": \"text\"}\n```")
        wo3, res3 = build(raw3)
        self.assertEqual(set(res3["output_contract_fields"]), {"claims", "special_notes"})
        raw4 = make_case(["The catalyst removed 90% of the dye."], output_contract={"fields": [{"name": "claims", "description": "x"}, {"field_name": "risk_level"}]})
        wo4, res4 = build(raw4)
        self.assertEqual(set(res4["output_contract_fields"]), {"claims", "risk_level"})
        (self.dir / "environment").mkdir()
        (self.dir / "environment" / "contract.json").write_text(json.dumps({"required": ["claims", "verdict"]}), "utf8")
        raw5 = make_case(["The catalyst removed 90% of the dye."], output_contract="contract.json")
        wo5 = nano_io.build_workorder(raw5, base_dir=self.dir)
        res5 = nano_core.build_result(wo5, raw=raw5)
        self.assertEqual(set(res5["output_contract_fields"]), {"claims", "verdict"})
        self.assertTrue(res5["output_contract_fields"]["claims"]["present"])
        raw6 = make_case(["The catalyst removed 90% of the dye."])
        raw6["output_spec"] = {"type": "object", "required": ["claims", "confidence_note"]}
        wo6, res6 = build(raw6)
        self.assertEqual(set(res6["output_contract_fields"]), {"claims", "confidence_note"})

    def test_nested_wrappers_deep_fields_and_author_aliases(self):
        raw = {"payload": {"caseId": "deep-777", "task_text": "Read and extract", "metadata": {"paper": {"document_title": "Deep Paper", "byline": [{"full_name": "Ada Lovelace"}, {"given": "Alan", "family": "Turing"}], "issued": "2024-05-01", "journal_title": "Deep Journal", "identifiers": {"doi": "10.0000/deep.777", "arxiv_id": "2401.00001"}}, "output_contract": {"required": ["claims", "extra_metric"]}}, "content_blocks": ["The catalyst degraded 95% of tetracycline within 30 min."]}}
        wo = nano_io.build_workorder(raw)
        res = nano_core.build_result(wo, raw=raw)
        self.assertEqual(res["case_id"], "deep-777")
        self.assertEqual(res["task"], "Read and extract")
        self.assertEqual(res["paper"]["title"], "Deep Paper")
        self.assertEqual(res["paper"]["authors"], ["Ada Lovelace", "Alan Turing"])
        self.assertEqual(res["paper"]["year"], 2024)
        self.assertEqual(res["paper"]["venue"], "Deep Journal")
        self.assertEqual(res["paper"]["doi"], "10.0000/deep.777")
        self.assertEqual(res["paper"]["identifier"], "2401.00001")
        self.assertEqual(len(res["claims"]), 1)
        self.assertEqual(res["claims"][0]["relation"], "decreases")
        self.assertIn("extra_metric", res["output_contract_fields"])
        self.assertIsNone(res["extra_metric"])
        top_str = nano_io.build_workorder("The catalyst removed 90% of the dye within 10 min.")
        self.assertEqual(len(top_str["paragraphs"]), 1)
        self.assertEqual(top_str["paragraphs"][0]["text"], "The catalyst removed 90% of the dye within 10 min.")

    def test_environment_autodiscovery_and_resources_yaml(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "environment").mkdir()
            (root / "attachments").mkdir()
            (root / "attachments" / "sub").mkdir()
            (root / "environment" / "resources.yaml").write_text("resources:\n  - path: paper.txt\n", "utf8")
            (root / "environment" / "paper.txt").write_text("The material adsorbed 45 mg/g of Cr(VI) within 30 min.", "utf8")
            (root / "attachments" / "sub" / "extra.md").write_text("The catalyst remained stable after five cycles.", "utf8")
            (root / "case.json").write_text(json.dumps({"case_id": "env-001", "task": "t"}), "utf8")
            raw = json.loads((root / "case.json").read_text("utf8"))
            wo = nano_io.build_workorder(raw, base_dir=root, source_label="case.json")
            disc = wo["ingestion"]["discovered_files"]
            self.assertIn("environment/paper.txt", disc)
            self.assertIn("attachments/sub/extra.md", disc)
            self.assertNotIn("case.json", disc)
            text = "\n".join(p["text"] for p in wo["paragraphs"])
            self.assertIn("adsorbed 45 mg/g", text)
            self.assertIn("remained stable after five cycles", text)
            self.assertIn("MATERIALS_AUTO_DISCOVERED", [u["code"] for u in wo.get("ingestion_uncertainties", [])])
            res = nano_core.build_result(wo, raw=raw, input_label="case.json")
            rels = [c["relation"] for c in res["claims"]]
            self.assertIn("decreases", rels)

    def test_default_input_alternates_and_explicit_override(self):
        tmp_case = self.dir / "alt-case.json"
        tmp_case.write_text(json.dumps(make_case(["The catalyst removed 90% of the dye."])), "utf8")
        old_alts = nanopubs.DEFAULT_INPUT_ALTERNATES
        old_resolver = nanopubs.resolve_default_input
        try:
            nanopubs.DEFAULT_INPUT_ALTERNATES = [str(tmp_case)]
            if not Path("/input/case.json").is_file():
                self.assertEqual(nanopubs.resolve_default_input(), str(tmp_case))
            self.assertEqual(nanopubs.gm(type("A", (), {"input": "explicit.json", "input_opt": None})()), "explicit.json")
            nanopubs.resolve_default_input = lambda: str(tmp_case)
            out = self.dir / "alt-out.json"
            argv = type("A", (), {"input": None, "input_opt": None, "output": str(out)})()
            self.assertEqual(nanopubs.gt(argv), 0)
            res = json.loads(out.read_text("utf8"))
            self.assertEqual(len(res["claims"]), 1)
            self.assertIn("change_log", res)
        finally:
            nanopubs.DEFAULT_INPUT_ALTERNATES = old_alts
            nanopubs.resolve_default_input = old_resolver

    def test_extraction_rule_improvements_v36(self):
        def rel_obj(s):
            r = nano_core.analyze(s, "root")
            return r[0], r[2], r[1]
        subj, rel, obj = rel_obj("The addition of persulfate led to a decrease in the removal efficiency.")
        self.assertEqual((subj, rel), ("The addition of persulfate", "leads_to"))
        self.assertTrue(obj.startswith("a decrease"))
        subj, rel, obj = rel_obj("The catalytic activity was significantly enhanced by nitrogen doping.")
        self.assertEqual((subj, rel), ("The catalytic activity", "enhances"))
        self.assertEqual(obj, "nitrogen doping.")
        subj, rel, obj = rel_obj("The composite effectively activated peroxymonosulfate to degrade pollutants.")
        self.assertEqual((subj, rel, obj), ("The composite", "activates", "peroxymonosulfate"))
        subj, rel, obj = rel_obj("This treatment degraded 95% of tetracycline within 30 min.")
        self.assertEqual((rel, obj), ("decreases", "95% of tetracycline"))
        subj, rel, obj = rel_obj("The material adsorbed 45 mg/g of Cr(VI).")
        self.assertEqual(rel, "decreases")
        subj, rel, obj = rel_obj("The catalyst showed no significant loss in activity (n = 5).")
        self.assertEqual(rel, "no_effect")
        subj, rel, obj = rel_obj("The biochar was able to remove 80% of the dye.")
        self.assertEqual((subj, rel, obj), ("The biochar", "decreases", "80% of the dye."))
        subj, rel, obj = rel_obj("The spent catalyst could be recycled five times.")
        self.assertEqual(subj, "The spent catalyst")
        self.assertEqual(rel_obj("Oxidized biochar was less effective.")[1], "states")
        self.assertEqual(rel_obj("The degradation of pollutants was observed after 10 min.")[1], "has_value")
        self.assertEqual(rel_obj("The removal efficiency decreased from 90% to 60% at high pH.")[1], "decreases")
        self.assertEqual(rel_obj("The removal rate increased from 10% to 95% after doping.")[1], "increases")

    def test_relation_aliases_expanded_in_curation(self):
        case = make_case(["The composite degraded 95% of tetracycline within 30 min."])
        for rel_in, rel_out in (("degrades", "decreases"), ("eliminates", "decreases"), ("promotes", "enhances"), ("suppresses", "inhibits"), ("leads", "leads_to"), ("implies", "suggests")):
            wo = nano_io.build_workorder(case)
            spec = [{"quote": "The composite degraded 95% of tetracycline within 30 min", "relation": rel_in}]
            raws, rej, meta = nano_core.curated_claims(wo, spec)
            self.assertEqual(len(raws), 1, (rel_in, rej))
            self.assertEqual(raws[0]["relation"], rel_out, rel_in)
            self.assertEqual(raws[0]["curation"]["relation_source"], "alias", rel_in)
            res = nano_core.build_result(wo, raw=case, command="curate", _claims=raws)
            self.assertIn("RELATION_AUTO_MAPPED", [ck["code"] for c in res["claims"] for ck in c["checks"]])

    def test_docs_mention_version_and_change_log(self):
        skill_md = (SKILL / "SKILL.md").read_text("utf8")
        self.assertIn("v3.8.0", skill_md)
        self.assertIn("task_md", skill_md)
        self.assertIn("TASK_MD_FALLBACK", skill_md)
        self.assertIn("change_log", skill_md)
        self.assertIn("ellipsis", skill_md)
        self.assertIn("answer_min_coverage", skill_md)
        schema = (SKILL / "references" / "schema.md").read_text("utf8")
        self.assertIn("CHANGE_LOG_INVALID", schema)
        self.assertIn("SOURCE_ID_MISMATCH", schema)
        self.assertIn("ANSWER_EVIDENCE_ROUNDTRIP_FAILED", schema)
        self.assertEqual(nano_io.VERSION, "3.8.0")
        self.assertEqual(nano_core.VERSION, "3.8.0")
        self.assertEqual(nanopubs.VERSION, "3.8.0")


class PdfHelperAndDocsTests(unittest.TestCase):
    def test_pdf_text_clean_and_external_fallback(self):
        self.assertTrue(nano_io.pdf_text_clean("The composite removed 92.4% of arsenate within 45 min under neutral pH."))
        self.assertTrue(nano_io.pdf_text_clean("该复合材料在25 °C下去除了92.4%的亚甲基蓝，并且在5次循环后保持稳定。"))
        self.assertFalse(nano_io.pdf_text_clean(""))
        self.assertFalse(nano_io.pdf_text_clean("too short"))
        self.assertFalse(nano_io.pdf_text_clean("\x00\x01\x02\x03" * 60))
        missing = Path(tempfile.gettempdir()) / "reading-nanopubs-missing-file-for-test.pdf"
        self.assertEqual(nano_io.pdf_text_external(missing), "")

    def test_docs_assets_and_bundle_limits(self):
        self.assertEqual(nanopubs.DEFAULT_INPUT, "/input/case.json")
        self.assertEqual(nanopubs.DEFAULT_OUTPUT, "/app/output/result.json")
        for rel in ("SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "agents/openai.yaml", "config.json",
                    "references/contract.md", "references/rules.md", "references/schema.md",
                    "references/limits.md", "references/benchmark.md", "references/example.md",
                    "assets/sample-case.json", "assets/sample-expected.json",
                    "assets/benchmark-case.json", "assets/benchmark-expected.json",
                    "assets/curation-example.json",
                    "scripts/nano_core.py", "scripts/nano_io.py", "scripts/nano_pdf.py", "scripts/nanopubs.py"):
            p = SKILL / rel
            self.assertTrue(p.is_file(), rel)
            self.assertGreater(p.stat().st_size, 0, rel)
        url = (SKILL / "GITHUB_URL.txt").read_text("utf8").strip()
        self.assertTrue(url.startswith("https://github.com/"))
        self.assertIn("skills/reading-nanopubs", url)
        skill_md = (SKILL / "SKILL.md").read_text("utf8")
        for token in ("/input/case.json", "/app/output/result.json", "benchmark", "verify",
                      "candidates", "curate", "curation-example.json", "references/example.md"):
            self.assertIn(token, skill_md)
        for rel in ("SKILL.md", "SUBMISSION.md", "references/contract.md", "references/rules.md",
                    "references/schema.md", "references/limits.md", "references/benchmark.md",
                    "references/example.md"):
            text = (SKILL / rel).read_text("utf8")
            for bad in ("E:" + chr(92), "C:" + chr(92), "/mnt" + "/", "/home" + "/", "@" + "hotmail", "@" + "outlook"):
                self.assertNotIn(bad, text, (rel, bad))
        files = [p for p in SKILL.rglob("*") if p.is_file()]
        self.assertLessEqual(len(files), 50)
        self.assertLessEqual(sum(p.stat().st_size for p in files), 2 * 1024 * 1024)
        for p in files:
            self.assertNotIn("__pycache__", p.parts)
            self.assertNotIn(p.suffix.lower(), {".pyc", ".pyo", ".exe", ".dll", ".so", ".zip", ".png", ".jpg", ".pdf"})
            self.assertLessEqual(p.stat().st_size, 500 * 1024, p.name)


def _pdf_escape_text(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_stream(data, extra="", compress=True):
    body = zlib.compress(data) if compress else data
    filt = "/Filter /FlateDecode " if compress else ""
    return ("<< " + filt + extra + "/Length %d >>\nstream\n" % len(body)).encode("latin-1") + body + b"\nendstream"


def _pdf_doc(objs):
    out = [b"%PDF-1.4\n"]
    for num in sorted(objs):
        out.append(b"%d 0 obj\n" % num + objs[num] + b"\nendobj\n")
    out.append(b"%%EOF\n")
    return b"".join(out)


def _pdf_font(extra=""):
    widths = " ".join(["500"] * 256)
    return ("<< /Type /Font /Subtype /Type1 /BaseFont /UnitTest /FirstChar 0 /LastChar 255 /Widths [" + widths + "] " + extra + ">>").encode("latin-1")


def _pdf_page_lines(lines):
    ops = []
    for x, y, size, text in lines:
        ops.append("BT /F1 %s Tf 1 0 0 1 %s %s Tm (%s) Tj ET" % (size, x, y, _pdf_escape_text(text)))
    return "\n".join(ops).encode("latin-1")


def _simple_pdf(page_lines, compress=True, objstm=False):
    objs = {}
    kids, nxt = [], 4
    objs[3] = _pdf_font()
    for lines in page_lines:
        pnum, cnum = nxt, nxt + 1
        nxt += 2
        kids.append(pnum)
        objs[cnum] = _pdf_stream(_pdf_page_lines(lines), compress=compress)
        objs[pnum] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R >>" % cnum).encode("latin-1")
    catalog = b"<< /Type /Catalog /Pages 2 0 R >>"
    pages = ("<< /Type /Pages /Kids [%s] /Count %d /Resources << /Font << /F1 3 0 R >> >> >>" % (" ".join("%d 0 R" % k for k in kids), len(kids))).encode("latin-1")
    if objstm:
        inner = {1: catalog, 2: pages}
        hdr, body = [], b""
        for num in sorted(inner):
            hdr.append(b"%d %d " % (num, len(body)))
            body += inner[num] + b"\n"
        hdata = b"".join(hdr)
        objs[20] = _pdf_stream(hdata + body, extra="/Type /ObjStm /N %d /First %d " % (len(inner), len(hdata)), compress=True)
    else:
        objs[1] = catalog
        objs[2] = pages
    return _pdf_doc(objs)


class V37PdfTests(unittest.TestCase):
    def test_pdf_three_pages_flate_dehyphenation_and_header_removal(self):
        hdr, ftr = "Synthetic Journal of Unit Tests", "For unit tests only - synthetic data"
        p1 = [(72, 720, 12, "The catalyst removed 92.4% of arsenate within 30 min. The nanopar-"),
              (72, 706, 12, "ticles were recovered by filtration."),
              (90, 670, 12, "A second paragraph describes reusability over five cycles.")]
        p2 = [(72, 720, 12, "The material retained 95% of its activity after the fifth cycle."),
              (72, 706, 12, "No significant change was observed in the diffraction pattern.")]
        p3 = [(72, 720, 12, "The used sorbent was regenerated with dilute acid and reused."),
              (72, 706, 12, "The recovered solution contained 12 mg/L of nickel ions.")]
        pages = [[(72, 780, 10, hdr)] + body + [(72, 45, 10, ftr)] for body in (p1, p2, p3)]
        pdf = _simple_pdf(pages, compress=True)
        out = nano_pdf.extract_pages_text(pdf)
        parts = out.split("\f")
        self.assertEqual(len(parts), 3)
        self.assertNotIn(hdr, out)
        self.assertNotIn(ftr, out)
        self.assertIn("The catalyst removed 92.4% of arsenate within 30 min. The nanoparticles were recovered by filtration.", parts[0])
        self.assertIn("\n\nA second paragraph describes reusability over five cycles.", parts[0])
        self.assertIn("12 mg/L of nickel ions.", parts[2])
        self.assertEqual(nano_io.extract_pdf_text(pdf), out)
        plain = nano_pdf.extract_pages_text(_simple_pdf(pages, compress=False))
        self.assertEqual(plain, out)
        self.assertNotIn("\ufb01", out)

    def test_pdf_tounicode_differences_and_tj_spacing(self):
        cmap = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /UnitTest def
/CMapType 2 def
1 begincodespacerange
<00> <FF>
endcodespacerange
3 beginbfchar
<01> <FB01>
<02> <0066006C>
<03> <0041>
endbfchar
1 beginbfrange
<04> <05> <00620063>
endbfrange
endcmap
CMapName currentdict /CMap defineresource pop
end
end"""
        content = b"\n".join([
            b"BT /F2 12 Tf 1 0 0 1 72 700 Tm <010203> Tj ET",
            b"BT /F1 12 Tf 1 0 0 1 72 680 Tm <0102030405> Tj ET",
            b"BT /F2 12 Tf 1 0 0 1 72 620 Tm [(Hello) -300 (world)] TJ ET",
            b"BT /F2 12 Tf 1 0 0 1 72 602 Tm <0102> Tj ET",
        ])
        objs = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [4 0 R] /Count 1 /Resources << /Font << /F1 3 0 R /F2 11 0 R >> >> >>",
            3: _pdf_font(extra="/ToUnicode 10 0 R "),
            11: _pdf_font(extra="/Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [1 /fi /fl /A] >> "),
            4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R >>",
            5: _pdf_stream(content),
            10: _pdf_stream(cmap),
        }
        pdf = _pdf_doc(objs)
        out = nano_pdf.extract_pages_text(pdf)
        self.assertIn("fiflA fiflAbc", out)
        self.assertIn("Hello world fifl", out)
        self.assertNotIn("\ufb01", out)

    def test_pdf_objstm_form_xobject_and_page_scan_fallback(self):
        packed = _simple_pdf([[(72, 720, 12, "The zeolite adsorbed 45 mg/g of Cr(VI) within 30 min.")]], objstm=True)
        self.assertIn("The zeolite adsorbed 45 mg/g of Cr(VI) within 30 min.", nano_pdf.extract_pages_text(packed))
        objs = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [4 0 R] /Count 1 /Resources << /Font << /F1 3 0 R >> /XObject << /Fm1 5 0 R >> >> >>",
            3: _pdf_font(),
            4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R >>",
            5: _pdf_stream(b"BT /F1 12 Tf 1 0 0 1 72 640 Tm (Form XObject text) Tj ET",
                           extra="/Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "),
            6: _pdf_stream(b"BT /F1 12 Tf 1 0 0 1 72 700 Tm (Page main text) Tj ET\n/Fm1 Do"),
        }
        out = nano_pdf.extract_pages_text(_pdf_doc(objs))
        self.assertIn("Page main text", out)
        self.assertIn("Form XObject text", out)
        no_cat = {
            3: _pdf_font(),
            4: b"<< /Type /Page /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>",
            5: _pdf_stream(b"BT /F1 12 Tf 1 0 0 1 72 720 Tm (Page without catalog is still readable by the scanner.) Tj ET"),
        }
        self.assertIn("Page without catalog", nano_pdf.extract_pages_text(_pdf_doc(no_cat)))

    def test_pdf_legacy_fallback_and_single_page_material(self):
        self.assertEqual(nano_pdf.extract_pages_text(b"not a pdf at all"), "")
        self.assertEqual(nano_io.extract_pdf_text(b"not a pdf at all"), "")
        fake = (b"%PDF-1.4\n1 0 obj\n<< /Filter /FlateDecode >>\nstream\n"
                + zlib.compress(b"BT /F1 12 Tf 72 720 Td (Legacy fallback text from a flat stream.) Tj ET")
                + b"\nendstream\nendobj\n%%EOF\n")
        self.assertIn("Legacy fallback text from a flat stream.", nano_io.extract_pdf_text(fake))
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as tmp:
            t = Path(tmp)
            pdf = _simple_pdf([[(72, 720, 12, "The composite removed 92.4% of arsenate within 45 min."),
                                (72, 706, 12, "The spent material was regenerated with dilute acid.")]])
            (t / "paper.pdf").write_bytes(pdf)
            wo = nano_io.build_workorder({"case_id": "pdf-mat", "paper": {"title": "PDF Paper", "authors": ["P. Writer"], "year": 2025},
                                          "materials": ["paper.pdf"]}, base_dir=t)
            joined = "\n".join(p["text"] for p in wo["paragraphs"])
            self.assertIn("92.4% of arsenate", joined)
            self.assertIn("dilute acid", joined)


class V37QaTests(unittest.TestCase):
    PARAS = [
        "The composite removed 92.4% of arsenate within 45 min at pH 7.",
        "The catalyst deactivated due to leaching of iron ions into solution.",
        "The material was reusable for five cycles.",
        "Compared with the benchmark sorbent, the new sorbent removed more dye within 30 min.",
    ]
    QS = ["How much arsenate was removed?", "Why did the catalyst deactivate?", "How many cycles was the material reusable?",
          "Compare the new sorbent with the benchmark sorbent.", "What is the boiling point of mercury?"]

    def _qa(self):
        case = make_case(self.PARAS, questions=self.QS)
        wo, res = build(case)
        return case, wo, res

    def test_questions_extraction_explicit_and_task_lines(self):
        case = make_case(["The composite removed 92.4% of arsenate within 45 min."],
                         questions=["How much arsenate was removed?", {"question": "Why did the catalyst deactivate?", "id": "q2"},
                                    "how much arsenate was removed?"])
        qs = nano_io.build_workorder(case)["questions"]
        self.assertEqual([q["question"] for q in qs], ["How much arsenate was removed?", "Why did the catalyst deactivate?"])
        self.assertEqual([q["question_id"] for q in qs], ["Q001", "Q002"])
        self.assertTrue(all(q["source"] == "explicit" for q in qs))
        task_case = make_case(["The catalyst removed 90% of the dye."],
                              task="Answer the questions:\n1. How much dye was removed?\n2. 该材料在多少温度下稳定？\n3. Read the paper carefully.")
        qs2 = nano_io.build_workorder(task_case)["questions"]
        self.assertEqual([q["question"] for q in qs2], ["How much dye was removed?", "该材料在多少温度下稳定？"])
        self.assertTrue(all(q["source"] == "task_lines" for q in qs2))

    def test_answers_extractive_offsets_linking_and_summary(self):
        case, wo, res = self._qa()
        ans = res["answers"]
        self.assertEqual([a["answer_id"] for a in ans], ["A001", "A002", "A003", "A004", "A005"])
        self.assertEqual([a["question_id"] for a in ans], ["Q001", "Q002", "Q003", "Q004", "Q005"])
        self.assertEqual([a["status"] for a in ans], ["answered", "answered", "answered", "answered", "not_reported"])
        self.assertEqual([a["answer_type"] for a in ans[:4]], ["number", "cause", "number", "comparison"])
        ptxt = {p["id"]: p["text"] for p in res["paragraphs"]}
        claim_ids = [c["claim_id"] for c in res["claims"]]
        for a in ans[:4]:
            self.assertEqual(a["answer"], self.PARAS[ans.index(a)])
            self.assertEqual(a["matched_terms"], sorted(a["matched_terms"]))
            self.assertEqual(a["term_coverage"], 1.0)
            self.assertEqual(len(a["evidence"]), 1)
            ev = a["evidence"][0]
            self.assertEqual(ptxt[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]], ev["snippet"])
            self.assertEqual(ev["snippet"], a["answer"])
            self.assertEqual(ev["claim_id"], ev["linked_claim_ids"][0] if ev["linked_claim_ids"] else None)
            self.assertTrue(set(ev["linked_claim_ids"]) <= set(claim_ids))
            self.assertIn("verbatim_sentence", a["confidence"]["basis"])
            self.assertIn("term_coverage:100%", a["confidence"]["basis"])
            self.assertIn(a["confidence"]["level"], ("high", "medium"))
        nr = ans[4]
        self.assertIsNone(nr["answer"])
        self.assertIsNone(nr["answer_type"])
        self.assertEqual(nr["evidence"], [])
        self.assertEqual(nr["confidence"]["level"], "low")
        self.assertIn("QUESTION_NOT_REPORTED", [u["code"] for u in res["uncertainties"]])
        self.assertEqual(res["summary"]["questions"], 5)
        self.assertEqual(res["summary"]["answered"], 4)
        self.assertEqual(res["summary"]["not_reported_questions"], 1)
        cs = res["confidence_summary"]
        self.assertEqual(cs["claims"]["high"] + cs["claims"]["medium"] + cs["claims"]["low"], len(res["claims"]))
        self.assertEqual(cs["answers"]["high"] + cs["answers"]["medium"] + cs["answers"]["low"], 5)
        self.assertEqual(cs["method_version"], nano_core.VERSION)
        self.assertEqual(cs["claims"]["high"], sum(1 for c in res["claims"] if c["confidence"]["level"] == "high"))
        ids = res["identifiers"]
        self.assertEqual(ids["claim_ids"], claim_ids)
        self.assertEqual(ids["nanopub_ids"], [c["nanopub_id"] for c in res["claims"]])
        self.assertEqual(ids["answer_ids"], ["A001", "A002", "A003", "A004", "A005"])
        self.assertEqual(ids["title"], "Unit test paper")
        self.assertEqual(ids["doi"], "10.0000/unit.001")
        self.assertIn(("answer", "answer_questions"), [(c["stage"], c["action"]) for c in res["change_log"]])
        rep = nanopubs.gx(case, res)
        self.assertTrue(rep["ok"], rep["problems"])

    def test_verify_detects_answer_summary_and_identifier_tampering(self):
        case, wo, res = self._qa()

        def codes(r):
            return {p["code"] for p in nanopubs.gx(case, r)["problems"]}
        r1 = copy.deepcopy(res); del r1["answers"]
        self.assertIn("ANSWERS_MISSING", codes(r1))
        r2 = copy.deepcopy(res); r2["answers"] = {}
        self.assertIn("ANSWERS_INVALID", codes(r2))
        r3 = copy.deepcopy(res); r3["answers"][0]["evidence"] = []
        self.assertIn("ANSWER_EVIDENCE_MISSING", codes(r3))
        r4 = copy.deepcopy(res); r4["answers"][0]["evidence"][0]["char_end"] += 1
        self.assertIn("ANSWER_EVIDENCE_ROUNDTRIP_FAILED", codes(r4))
        r5 = copy.deepcopy(res); r5["answers"][0]["answer"] = "Completely unsupported statement."
        self.assertIn("ANSWER_TEXT_UNSUPPORTED", codes(r5))
        r6 = copy.deepcopy(res); r6["answers"][1]["answer_id"] = "A001"
        self.assertIn("ANSWERS_INVALID", codes(r6))
        r7 = copy.deepcopy(res); r7["answers"][0]["status"] = "guess"
        self.assertIn("ANSWERS_INVALID", codes(r7))
        r8 = copy.deepcopy(res); r8["questions"] = "Q1"
        self.assertIn("QUESTIONS_INVALID", codes(r8))
        r9 = copy.deepcopy(res); del r9["confidence_summary"]
        self.assertIn("CONFIDENCE_SUMMARY_MISSING", codes(r9))
        r10 = copy.deepcopy(res); r10["confidence_summary"] = []
        self.assertIn("CONFIDENCE_SUMMARY_INVALID", codes(r10))
        r11 = copy.deepcopy(res); r11["confidence_summary"]["claims"]["high"] += 1
        self.assertIn("CONFIDENCE_SUMMARY_MISMATCH", codes(r11))
        r12 = copy.deepcopy(res); del r12["identifiers"]
        self.assertIn("IDENTIFIERS_MISSING", codes(r12))
        r13 = copy.deepcopy(res); r13["identifiers"] = []
        self.assertIn("IDENTIFIERS_INVALID", codes(r13))
        r14 = copy.deepcopy(res); r14["identifiers"]["claim_ids"] = r14["identifiers"]["claim_ids"][:-1]
        self.assertIn("IDENTIFIERS_MISMATCH", codes(r14))
        r15 = copy.deepcopy(res); r15["identifiers"]["answer_ids"] = r15["identifiers"]["answer_ids"][:-1]
        self.assertIn("IDENTIFIERS_MISMATCH", codes(r15))

    def test_contract_aliases_for_qa_fields_and_suffix_guards(self):
        case = make_case(["The material removed 90% of dye."],
                         output_contract={"required": ["answers", "questions", "confidence_summary", "identifiers",
                                                       "confidence_note", "novelty_label", "special_notes", "answer_ids", "question_count"]})
        wo, res = build(case)
        ocf = res["output_contract_fields"]
        for k in ("answers", "questions", "confidence_summary", "identifiers"):
            self.assertEqual(ocf[k]["mapped_to"], k)
            self.assertTrue(ocf[k]["present"], k)
        for k in ("confidence_note", "novelty_label", "special_notes", "answer_ids", "question_count"):
            self.assertIsNone(ocf[k]["mapped_to"], k)
            self.assertIs(ocf[k]["present"], False, k)
            self.assertIn(k, res)
        self.assertIsInstance(res["answers"], list)
        self.assertIsInstance(res["questions"], list)
        self.assertIsInstance(res["confidence_summary"], dict)
        self.assertIsInstance(res["identifiers"], dict)
        self.assertTrue(nanopubs.gx(case, res)["ok"])

    def test_config_defaults_and_answer_limits(self):
        cfg = json.loads((SKILL / "config.json").read_text("utf8"))
        self.assertEqual(cfg["defaults"], nano_io.gCFG_DEFAULT)
        self.assertEqual(nano_io.load_config()["max_questions"], 40)
        self.assertEqual(nano_io.load_config()["answer_min_coverage"], 0.5)
        case = make_case(["The composite removed 92.4% of arsenate within 45 min."],
                         questions=["How much arsenate was removed from seawater?", "Why did the catalyst deactivate?", "What is the color?"])
        wo = nano_io.build_workorder(case)
        orig = nano_core.load_config
        try:
            nano_core.load_config = lambda: {"max_questions": 2, "answer_min_coverage": 0.9}
            r_hi = nano_core.build_result(copy.deepcopy(wo), raw=case, command="run")
            self.assertEqual(len(r_hi["answers"]), 2)
            self.assertTrue(all(a["status"] == "not_reported" for a in r_hi["answers"]))
            nano_core.load_config = lambda: {"max_questions": 40, "answer_min_coverage": 0.5}
            r_lo = nano_core.build_result(copy.deepcopy(wo), raw=case, command="run")
            self.assertEqual(r_lo["answers"][0]["status"], "answered")
            self.assertEqual(r_lo["answers"][1]["status"], "not_reported")
        finally:
            nano_core.load_config = orig

    def test_deep_text_fallback_and_empty_qa_fields(self):
        case = {"case_id": "deep-qa", "paper": {"title": "Deep Paper", "authors": ["D. Writer"], "year": 2024},
                "payload": {"section_data": {"intro": "The new sorbent captured 88% of lead ions from wastewater within 20 min. It was regenerated with dilute acid."}}}
        wo, res = build(case)
        self.assertGreaterEqual(len(res["claims"]), 1)
        self.assertEqual(wo["ingestion"]["deep_text_fields"], ["section_data.intro"])
        self.assertIn("DEEP_TEXT_FALLBACK", [u["code"] for u in wo["ingestion_uncertainties"]])
        self.assertIn("DEEP_TEXT_FALLBACK", [u["code"] for u in res["uncertainties"]])
        normal = nano_io.build_workorder(make_case(["The catalyst removed 90% of the dye."]))
        self.assertEqual(normal["ingestion"]["deep_text_fields"], [])
        empty_case = {"case_id": "empty-qa", "paper": {"title": "Empty", "authors": ["E"], "year": 2024}}
        wo2, res2 = build(empty_case)
        self.assertEqual(res2["status"], "cannot_determine")
        self.assertEqual(res2["questions"], [])
        self.assertEqual(res2["answers"], [])
        self.assertEqual(res2["confidence_summary"]["claims"], {"high": 0, "medium": 0, "low": 0})
        self.assertEqual(res2["identifiers"]["claim_ids"], [])
        self.assertEqual(res2["identifiers"]["answer_ids"], [])
        self.assertTrue(nanopubs.gx(empty_case, res2)["ok"])

    def test_v37_extraction_heuristics(self):
        def rel_obj(s):
            r = nano_core.analyze(s, "root")
            return r[0], r[2], r[1]
        self.assertEqual(rel_obj("The composite captured 88% of lead ions from wastewater within 20 min."),
                         ("The composite", "decreases", "88% of lead ions"))
        self.assertEqual(rel_obj("The membrane, which was coated with silver, inhibited bacterial growth."),
                         ("The membrane", "inhibits", "bacterial growth."))
        self.assertEqual(rel_obj("The composite fabricated a porous membrane."),
                         ("The composite", "states", "a porous membrane."))
        self.assertEqual(rel_obj("We infer that the active sites are oxygen vacancies."),
                         ("We", "suggests", "the active sites are oxygen vacancies."))
        self.assertEqual(rel_obj("The high activity was mainly due to the oxygen vacancies."),
                         ("the oxygen vacancies", "causes", "the high activity"))
        subj, rel, obj = rel_obj("The removal efficiency is high.")
        self.assertEqual((subj, rel, obj), ("The removal efficiency", "states", "high."))


class V38TaskAndDirectionTests(unittest.TestCase):
    PARAS = [
        "The composite removed 92.4% of arsenate within 45 min at pH 7. The catalyst deactivated due to leaching of iron ions into solution.",
        "该材料在 25 °C 下保持稳定。",
    ]
    TASK_MD = (
        "# Case Task\n\n"
        "Read the paper and answer the questions below.\n\n"
        "## Rubric (do not treat as questions)\n"
        "| item | check | whether ok? |\n"
        "| --- | --- | --- |\n"
        "| completeness | does it cover 是否完整？ | yes |\n\n"
        "See https://example.org/paper?x=1 for details.\n\n"
        "**Q1.** How much arsenate was removed?\n"
        "- Why did the catalyst deactivate?\n"
        "2. 该材料在多少温度下稳定？\n"
        "Q3: Read the paper carefully.\n"
    )

    def test_sibling_task_md_fallback_sources_and_guards(self):
        case = make_case(self.PARAS)
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as td:
            Path(td, "task.md").write_text(self.TASK_MD, encoding="utf8")
            wo = nano_io.build_workorder(case, base_dir=td, source_label="case.json")
            self.assertTrue(wo["task"].startswith("# Case Task"))
            self.assertEqual(wo["ingestion"]["task_source"], "task.md")
            self.assertIn("TASK_MD_FALLBACK", [u["code"] for u in wo["ingestion_uncertainties"]])
            qs = wo["questions"]
            self.assertEqual([q["question"] for q in qs],
                             ["How much arsenate was removed?", "Why did the catalyst deactivate?", "该材料在多少温度下稳定？"])
            self.assertTrue(all(q["source"] == "task_md" for q in qs))
            res = nano_core.build_result(wo, raw=case, input_label="case.json")
            self.assertEqual([a["status"] for a in res["answers"]], ["answered", "answered", "answered"])
            self.assertTrue(nanopubs.gx(case, res, td, "case.json")["ok"])
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as td:
            Path(td, "task.txt").write_text("1. How much arsenate was removed?\n", encoding="utf8")
            wo2 = nano_io.build_workorder(case, base_dir=td, source_label="case.json")
            self.assertEqual(wo2["ingestion"]["task_source"], "task.md")
            self.assertEqual([(q["question"], q["source"]) for q in wo2["questions"]],
                             [("How much arsenate was removed?", "task_md")])
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as td:
            wo3 = nano_io.build_workorder(case, base_dir=td, source_label="case.json")
            self.assertIn(wo3["task"], (None, ""))
            self.assertIsNone(wo3["ingestion"]["task_source"])
            self.assertNotIn("TASK_MD_FALLBACK", [u["code"] for u in wo3["ingestion_uncertainties"]])
            self.assertEqual(wo3["questions"], [])

    def test_deep_explicit_questions_and_clean_normalization(self):
        deep_case = {
            "case_id": "deep-q",
            "paper": {"title": "Deep Q", "authors": ["D. Q"], "year": 2026},
            "output_contract": {"questions": "answers to the questions"},
            "rubric": {"questions": ["Is the rubric row a question? Yes or no?"]},
            "payload": {"evaluation": {"questions": [
                {"question": "**Q1.** How much arsenate was removed?", "id": "q1"},
                {"question": "- Why did the catalyst deactivate?"}]}},
            "paragraphs": self.PARAS,
        }
        wo = nano_io.build_workorder(deep_case)
        self.assertEqual([q["question"] for q in wo["questions"]],
                         ["How much arsenate was removed?", "Why did the catalyst deactivate?"])
        self.assertTrue(all(q["source"] == "explicit" for q in wo["questions"]))
        self.assertIsNone(wo["ingestion"]["task_source"])
        norm_case = make_case(["The yield increased by 5%."],
                              questions=["**Q1.** How much did the yield increase?", "- What is the color?"])
        qs = nano_io.build_workorder(norm_case)["questions"]
        self.assertEqual([q["question"] for q in qs], ["How much did the yield increase?", "What is the color?"])
        task_case = make_case(["The composite removed 92.4% of arsenate within 45 min."],
                              task="# Task\n| col | Is it a question? |\n| --- | --- |\n> Why is quoted?\n"
                                   "See https://example.org/q for details.\n**Q1.** How much arsenate was removed?\n"
                                   "2. 该材料在多少温度下稳定？\nAnswer in 3 steps.")
        qs2 = nano_io.build_workorder(task_case)["questions"]
        self.assertEqual([q["question"] for q in qs2], ["How much arsenate was removed?", "该材料在多少温度下稳定？"])
        self.assertTrue(all(q["source"] == "task_lines" for q in qs2))

    def test_questions_precedence_case_task_over_task_md(self):
        base = make_case(self.PARAS)
        with tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP")) as td:
            Path(td, "task.md").write_text(self.TASK_MD, encoding="utf8")
            case_task = dict(base, task="Answer:\n1. How much arsenate was removed?")
            wo1 = nano_io.build_workorder(case_task, base_dir=td, source_label="case.json")
            self.assertEqual(wo1["task"], "Answer:\n1. How much arsenate was removed?")
            self.assertEqual(wo1["ingestion"]["task_source"], "case")
            self.assertNotIn("TASK_MD_FALLBACK", [u["code"] for u in wo1["ingestion_uncertainties"]])
            self.assertEqual([(q["question"], q["source"]) for q in wo1["questions"]],
                             [("How much arsenate was removed?", "task_lines")])
            case_exp = dict(base, questions=["Why did the catalyst deactivate?"])
            wo2 = nano_io.build_workorder(case_exp, base_dir=td, source_label="case.json")
            self.assertTrue(wo2["task"].startswith("# Case Task"))
            self.assertEqual(wo2["ingestion"]["task_source"], "task.md")
            self.assertEqual([(q["question"], q["source"]) for q in wo2["questions"]],
                             [("Why did the catalyst deactivate?", "explicit")])
            case_plain = dict(base, task="Read the paper and produce a summary.")
            wo3 = nano_io.build_workorder(case_plain, base_dir=td, source_label="case.json")
            self.assertEqual(wo3["task"], "Read the paper and produce a summary.")
            self.assertEqual(wo3["ingestion"]["task_source"], "case")
            self.assertEqual([q["source"] for q in wo3["questions"]], ["task_md", "task_md", "task_md"])

    def test_passive_causal_direction_reversal(self):
        def rel_obj(s):
            r = nano_core.analyze(s, "root")
            return r[0], r[2], r[1]
        self.assertEqual(rel_obj("The high activity was mainly due to the oxygen vacancies."),
                         ("the oxygen vacancies", "causes", "the high activity"))
        self.assertEqual(rel_obj("The improved capacity was attributed to sintering of Fe nanoparticles."),
                         ("sintering of Fe nanoparticles", "causes", "the improved capacity"))
        self.assertEqual(rel_obj("The deactivation was caused by leaching of iron ions into solution."),
                         ("leaching of iron ions into solution", "causes", "the deactivation"))
        self.assertEqual(rel_obj("The high activity is partly due to the oxygen vacancies."),
                         ("the oxygen vacancies", "causes", "the high activity"))
        self.assertEqual(rel_obj("The improved capacity was mainly attributed to the oxygen vacancies and the high surface area."),
                         ("the oxygen vacancies and the high surface area", "causes", "the improved capacity"))
        self.assertEqual(rel_obj("The oxygen vacancies caused the high activity."),
                         ("The oxygen vacancies", "causes", "the high activity."))
        self.assertEqual(rel_obj("The catalyst deactivated due to leaching of iron ions into solution."),
                         ("The catalyst", "causes", "leaching of iron ions into solution."))
        self.assertEqual(rel_obj("This was attributed to leaching of iron ions."),
                         ("This", "causes", "leaching of iron ions."))
        wo, res = build(make_case(["The improved capacity was attributed to sintering of Fe nanoparticles."]))
        self.assertEqual(len(res["claims"]), 1)
        c = res["claims"][0]
        self.assertEqual((c["subject"], c["relation"], c["object"]),
                         ("sintering of Fe nanoparticles", "causes", "the improved capacity"))
        self.assertTrue(nanopubs.gx(make_case(["The improved capacity was attributed to sintering of Fe nanoparticles."]), res)["ok"])


if __name__ == "__main__":
    unittest.main()
