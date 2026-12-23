"""Regression tests for the writing-draft skill (offline, standard library only)."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills" / "writing-draft"
SCRIPT = SKILL / "scripts" / "paperdraft.py"
ASSETS = SKILL / "assets"
sys.path.insert(0, str(SKILL / "scripts"))
import pd_io      # noqa: E402
import pd_extract  # noqa: E402
import pd_check   # noqa: E402
import pd_build   # noqa: E402


def load_sample():
    return json.loads((ASSETS / "sample_case.json").read_text("utf8"))


def run_cli(*args, cwd=None):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPT)] + [str(a) for a in args],
                          cwd=str(cwd) if cwd else None, capture_output=True,
                          text=True, encoding="utf-8")


class Base(unittest.TestCase):
    def make_input(self, tmp, case=None, extra_files=None):
        tmp = Path(tmp)
        inp = tmp / "input"
        inp.mkdir(parents=True, exist_ok=True)
        (inp / "case.json").write_text(json.dumps(case if case is not None else load_sample(),
                                                  ensure_ascii=False), encoding="utf8")
        for name, text in (extra_files or {}).items():
            (inp / name).write_text(text, encoding="utf8")
        return inp

    def build(self, tmp, draft_text, notes=None, case=None, cards_obj=None, extra_files=None):
        tmp = Path(tmp)
        inp = self.make_input(tmp, case=case, extra_files=extra_files)
        case_obj = case if case is not None else load_sample()
        cards_obj = cards_obj if cards_obj is not None else pd_extract.build_cards(case_obj, input_dir=None)
        cards_path = tmp / "cards.json"
        cards_path.write_text(json.dumps(cards_obj, ensure_ascii=False), encoding="utf8")
        draft_path = tmp / "draft.md"
        draft_path.write_text(draft_text, encoding="utf8")
        args = ["build", "--case", inp / "case.json", "--cards", cards_path,
                "--draft", draft_path, "--out", tmp / "out"]
        if notes is not None:
            notes_path = tmp / "notes.json"
            notes_path.write_text(json.dumps(notes, ensure_ascii=False), encoding="utf8")
            args += ["--notes", notes_path]
        cp = run_cli(*args)
        return cp, tmp, inp, cards_path, draft_path

    def read_result(self, tmp):
        return json.loads((Path(tmp) / "out" / "result.json").read_text("utf8"))


class TestPackaging(unittest.TestCase):
    def test_skill_files_and_frontmatter(self):
        text = (SKILL / "SKILL.md").read_text("utf8")
        self.assertTrue(text.startswith("---\n"))
        front = text.split("---", 2)[1]
        self.assertIn("name: writing-draft", front)
        self.assertIn("description:", front)
        for rel in ["SUBMISSION.md", "GITHUB_URL.txt", "LICENSE.txt",
                    "references/workflow.md", "references/checks.md",
                    "scripts/paperdraft.py", "assets/sample_case.json",
                    "assets/sample_draft.md", "assets/sample_notes.json"]:
            self.assertTrue((SKILL / rel).is_file(), rel)
        files = [p for p in SKILL.rglob("*") if p.is_file()]
        self.assertTrue(2 <= len(files) <= 50)
        total = 0
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertNotIn("__pycache__", rel)
            self.assertNotIn(p.suffix, {".pyc", ".pyo", ".jsonl", ".zip", ".png", ".pdf", ".docx"})
            raw = p.read_bytes()
            self.assertLessEqual(len(raw), 500 * 1024, rel)
            raw.decode("utf8")
            total += len(raw)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        url = (SKILL / "GITHUB_URL.txt").read_text("utf8").strip().splitlines()
        self.assertEqual(url[1], "SKILL.md")
        self.assertIn("/skills/writing-draft", url[0])


class TestExtraction(unittest.TestCase):
    def test_contract_shapes(self):
        schema = {"type": "object", "properties": {"draft": {"type": "string", "description": "manuscript"},
                                                   "notes": {"type": "string"}}, "required": ["draft"]}
        fields = pd_io.parse_contract(schema)
        self.assertEqual([f["field"] for f in fields], ["draft", "notes"])
        self.assertTrue(fields[0]["required"])
        self.assertFalse(fields[1]["required"])
        fields = pd_io.parse_contract({"a": "desc a", "b": {"description": "optional field", "required": False}})
        self.assertEqual([f["field"] for f in fields], ["a", "b"])
        self.assertFalse(fields[1]["required"])
        fields = pd_io.parse_contract([{"name": "x", "description": "dx"}, "y"])
        self.assertEqual([f["field"] for f in fields], ["x", "y"])

    def test_find_case_id_and_contract(self):
        case = {"meta": {"case_id": "c-77"}, "extra": {"output_contract": ["a", "b"]}}
        self.assertEqual(pd_io.find_case_id(case), "c-77")
        self.assertEqual([f["field"] for f in pd_io.contract_fields(case)], ["a", "b"])

    def test_number_extraction_rules(self):
        text = "Retention was 41.8% at 14 d under p = 0.032 with n = 3 pots and 18.5 mg/L (SD 3.1). Values rose from 112 to 168 mg/kg; a 3 pots note and 12-fold gain [12] 1. Intro."
        nums = pd_extract.extract_numbers(text)
        vals = [(n["value"], n["unit"], n["kind"]) for n in nums]
        self.assertIn(("41.8", "%", "number"), vals)
        self.assertIn(("14", "d", "number"), vals)
        self.assertIn(("0.032", "p", "stat"), vals)
        self.assertIn(("3", "n", "stat"), vals)
        self.assertIn(("18.5", "mg/L", "number"), vals)
        self.assertIn(("3.1", "", "number"), vals)
        self.assertIn(("112", "", "number"), vals)
        self.assertIn(("168", "mg/kg", "number"), vals)
        self.assertIn(("12", "fold", "stat"), vals)
        self.assertNotIn(("1", "", "number"), vals)

    def test_cards_and_conflicts(self):
        case = load_sample()
        cards_obj = pd_extract.build_cards(case, input_dir=None)
        summary = cards_obj["summary"]
        self.assertEqual(summary["references"], 4)
        self.assertGreaterEqual(summary["numbers"], 35)
        by_value = {(c["value"], c["unit"]) for c in cards_obj["cards"] if c["value"] is not None}
        self.assertIn(("41.8", "%"), by_value)
        self.assertIn(("0.032", "p"), by_value)
        conflicts = summary["material_conflicts"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(sorted(conflicts[0]["values"]), ["41.8", "42.3"])
        refs = {c["ref_key"]: c for c in cards_obj["cards"] if c["kind"] == "reference"}
        self.assertIn("doi", refs["R2"]["missing_fields"])
        self.assertIn("year", refs["R4"]["missing_fields"])
        note = next(c for c in cards_obj["cards"] if c["kind"] == "note")
        self.assertIn("$.materials.study_notes[0].note", note["source"])
        self.assertIn("json_path", note["locator"])

    def test_file_materials_csv_and_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            case = {"case_id": "files-1", "materials": {"summary": "Short summary only."},
                    "output_contract": {"draft": "markdown draft"}}
            inp = tmp / "input"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps(case), encoding="utf8")
            (inp / "notes.md").write_text("The yield was 71.5% at 48 h in three runs.\n", encoding="utf8")
            (inp / "table.csv").write_text("treatment,n,yield_percent\nA,4,70.2\nB,4,73.1\n", encoding="utf8")
            (inp / "task.md").write_text("Task text mentions 99.9% but is not evidence.\n", encoding="utf8")
            cp = run_cli("cards", inp / "case.json", "--out", tmp / "cards.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            cards_obj = json.loads((tmp / "cards.json").read_text("utf8"))
            sources = " ".join(c["source"] for c in cards_obj["cards"])
            self.assertIn("file:notes.md:para[0]", sources)
            self.assertIn("file:table.csv:row[1]", sources)
            self.assertNotIn("task.md", sources)
            values = {c["value"] for c in cards_obj["cards"] if c["value"]}
            self.assertIn("71.5", values)
            self.assertIn("73.1", values)
            self.assertNotIn("99.9", values)

    def test_empty_case_is_graceful(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = tmp / "input"
            inp.mkdir()
            (inp / "case.json").write_text("{}", encoding="utf8")
            cp = run_cli("inspect", inp / "case.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertIsNone(info["case_id"])
            self.assertEqual(info["contract_fields"], [])
            cp = run_cli("cards", inp / "case.json", "--out", tmp / "cards.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            cards_obj = json.loads((tmp / "cards.json").read_text("utf8"))
            self.assertEqual(cards_obj["cards"], [])


class TestMatching(unittest.TestCase):
    def test_values_match(self):
        self.assertTrue(pd_check.values_match("41.8", "41.80"))
        self.assertTrue(pd_check.values_match("41.80", "41.8"))
        self.assertTrue(pd_check.values_match("0.03", "0.032"))
        self.assertFalse(pd_check.values_match("42", "41.8"))
        self.assertFalse(pd_check.values_match("41.9", "41.8"))
        self.assertFalse(pd_check.values_match("text", "41.8"))

    def test_unit_normalisation(self):
        self.assertEqual(pd_extract.norm_unit("mL"), pd_extract.norm_unit("ml"))
        self.assertEqual(pd_extract.norm_unit("℃"), pd_extract.norm_unit("°C"))
        self.assertEqual(pd_extract.norm_unit("µM"), pd_extract.norm_unit("μM"))

    def test_sections_detection_bilingual(self):
        req = pd_io.detect_required_sections("请撰写 Abstract、Methods、Results 与 讨论，并附参考文献")
        for key in ("abstract", "methods", "results", "discussion", "references"):
            self.assertIn(key, req)
        canon = pd_io.canonical_sections("Results and Discussion")
        self.assertIn("results", canon)
        self.assertIn("discussion", canon)


class TestBuildPipeline(Base):
    def test_sample_build_and_contract(self):
        draft = (ASSETS / "sample_draft.md").read_text("utf8")
        notes = json.loads((ASSETS / "sample_notes.json").read_text("utf8"))
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["case_id"], "synthetic-writing-case-01")
            self.assertEqual(res["status"], "partial")
            for key in ("manuscript_md", "abstract", "covered_sections", "cited_references",
                        "fact_source_map", "open_questions", "status"):
                self.assertIn(key, res)
                self.assertTrue(res[key])
            self.assertEqual(len(res["covered_sections"]), 7)
            self.assertTrue(any(g.get("origin") == "material_conflict" for g in res["gaps"]))
            expected_ids = set(re.findall(r"\[(E\d{3,4})\]", draft))
            used_ids = set()
            for entry in res["evidence_map"]:
                used_ids.update(entry.get("evidence") or [])
            self.assertEqual(used_ids, expected_ids)
            self.assertGreaterEqual(len(res["evidence_map"]), 17)
            self.assertGreaterEqual(len(res["gaps"]), 7)
            ms = (Path(tmp) / "out" / "manuscript.md").read_text("utf8")
            self.assertNotIn("[E0", ms)
            self.assertNotIn("[@", ms)
            self.assertIn("[GAP:", ms)
            self.assertIn("[1] Garcia, P. (2023)", ms)
            self.assertIn("(n.d.)", ms)
            self.assertNotIn("DOI: None", ms)
            self.assertNotIn("  [GAP", ms)
            high = res["checks"]["summary"]["counts_by_severity"]["high"]
            self.assertEqual(high, 0)
            codes = res["checks"]["summary"]["counts_by_code"]
            self.assertEqual(codes.get("MATERIAL_CONFLICT"), 1)
            self.assertEqual(codes.get("REFERENCE_FIELD_MISSING"), 2)
            self.assertTrue(res["contract_fill"]["manuscript_md"]["source"] == "notes")

    def test_build_is_deterministic_and_verify(self):
        draft = (ASSETS / "sample_draft.md").read_text("utf8")
        notes = json.loads((ASSETS / "sample_notes.json").read_text("utf8"))
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, draft_path = self.build(tmp, draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            out1 = Path(tmp) / "out"
            out2 = Path(tmp) / "out2"
            args = ["build", "--case", inp / "case.json", "--cards", cards_path,
                    "--draft", draft_path, "--notes", Path(tmp) / "notes.json", "--out", out2]
            cp2 = run_cli(*args)
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            for name in ("manuscript.md", "result.json", "evidence_map.json", "check_report.json"):
                self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)
            cpv = run_cli("verify", "--case", inp / "case.json", "--cards", cards_path,
                          "--draft", draft_path, "--notes", Path(tmp) / "notes.json", "--out", out1)
            self.assertEqual(cpv.returncode, 0, cpv.stdout + cpv.stderr)
            self.assertIn("identical", cpv.stdout)
            (out1 / "manuscript.md").write_text("tampered\n", encoding="utf8")
            cpv = run_cli("verify", "--case", inp / "case.json", "--cards", cards_path,
                          "--draft", draft_path, "--notes", Path(tmp) / "notes.json", "--out", out1)
            self.assertEqual(cpv.returncode, 1)
            self.assertIn("DIFFERS", cpv.stdout)

    def test_auto_contract_mapping_without_notes(self):
        draft = (ASSETS / "sample_draft.md").read_text("utf8")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, _ = self.build(tmp, draft, None)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            sources = {k: v["source"] for k, v in res["contract_fill"].items()}
            self.assertTrue(sources["manuscript_md"].startswith("auto:"))
            self.assertTrue(sources["abstract"].startswith("auto:"))
            self.assertTrue(sources["fact_source_map"].startswith("auto:"))
            self.assertEqual(sources["status"], "auto:status")
            self.assertTrue(res["manuscript_md"].startswith("# "))
            self.assertIsInstance(res["fact_source_map"], list)
            self.assertIsInstance(res["covered_sections"], list)
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                          "--result", Path(tmp) / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout[-1500:])

    def test_unresolved_markers_and_citations(self):
        draft = ("# T\n\n## Abstract\nValue was 41.8% [E999].\n\n## References\n"
                 "As shown before [@R9], retention was 55.6% [E011].\n")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, {"sections_required": ["abstract", "references"]})
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            codes = res["checks"]["summary"]["counts_by_code"]
            self.assertIn("EVIDENCE_UNRESOLVED", codes)
            self.assertIn("CITATION_UNRESOLVED", codes)
            ms = (Path(tmp) / "out" / "manuscript.md").read_text("utf8")
            self.assertIn("[?R9]", ms)
            self.assertEqual(res["status"], "partial")

    def test_unsourced_abstract_and_sample_size(self):
        draft = (
            "# T\n\n## Abstract\nRetention was 99.9% with n = 12 pots, unlike 42.3% before.\n\n"
            "## Methods\nThe trial used n = 3 pots.\n\n## Results\nRetention was 28.4% [E013].\n")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, {"sections_required": ["abstract", "methods", "results"]})
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            codes = res["checks"]["summary"]["counts_by_code"]
            self.assertGreaterEqual(codes.get("UNSOURCED_NUMBER", 0), 2)
            self.assertIn("ABSTRACT_NUMBER_UNSUPPORTED", codes)
            self.assertIn("SAMPLE_SIZE_VARIANTS", codes)
            self.assertEqual(res["status"], "partial")

    def test_unit_mismatch_detected(self):
        draft = "# T\n\n## Results\nRetention was 41.8 mg/L in the low treatment.\n"
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, {"sections_required": ["results"]})
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            codes = res["checks"]["summary"]["counts_by_code"]
            self.assertEqual(codes.get("UNIT_MISMATCH"), 1)
            self.assertNotIn("UNSOURCED_NUMBER", codes)

    def test_author_year_style(self):
        draft = ("# T\n\n## Introduction\nBiochar retains anions [@R1], as noted earlier [@R3].\n\n"
                 "## Discussion\nThree replicates limit inference [@R4].\n")
        notes = {"cite_style": "author-year", "sections_required": ["introduction", "discussion"]}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            ms = (Path(tmp) / "out" / "manuscript.md").read_text("utf8")
            self.assertIn("(Zhang & Patel, 2021)", ms)
            self.assertIn("(Garcia, 2023)", ms)
            self.assertIn("(Ibrahim & Novak, n.d.)", ms)
            self.assertIn("## References", ms)
            res = self.read_result(tmp)
            self.assertEqual(res["cited_references"][0]["number"], None)

    def test_chinese_draft_sections(self):
        case = {"case_id": "zh-1",
                "task": "根据材料撰写中文论文初稿，需包含 摘要、方法、结果、讨论 与 参考文献。",
                "output_contract": {"稿件": "中文 Markdown 稿件", "证据映射": "逐句来源"},
                "materials": {"记录": ["实验在 40 °C 下持续 6 h，产率为 82.5%。重复三次。"]},
                "references": [{"key": "L1", "authors": "王明; 李华", "year": 2022,
                                "title": "合成材料产率研究", "journal": "虚构学报", "doi": "10.0000/x.2022.1"}]}
        draft = ("# 合成材料产率研究\n\n## 摘要\n产率为 82.5% [E002]，反应条件为 40 °C 与 6 h。\n\n"
                 "## 方法\n反应在 40 °C 下进行 6 h [E001]。\n\n## 结果\n产率达到 82.5% [E002]。\n\n"
                 "## 讨论\n结果与已有报道一致 [@L1]。\n")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, None, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["case_id"], "zh-1")
            codes = res["checks"]["summary"]["counts_by_code"]
            self.assertNotIn("SECTION_MISSING", codes)
            self.assertNotIn("UNSOURCED_NUMBER", codes)
            self.assertIn("参考文献", (Path(tmp) / "out" / "manuscript.md").read_text("utf8"))

    def test_custom_required_section_and_missing(self):
        draft = "# T\n\n## Abstract\nText only.\n"
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, {"sections_required": ["abstract", "Highlights"]})
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["checks"]["missing_sections"], ["highlights"])
            draft2 = "# T\n\n## Abstract\nText only.\n\n## Highlights\nShort list.\n"
            cp, tmp, _, _, _ = self.build(tmp, draft2, {"sections_required": ["abstract", "Highlights"]})
            res2 = self.read_result(tmp)
            self.assertEqual(res2["checks"]["missing_sections"], [])


class TestCheckCommand(Base):
    def test_check_pipeline_ok_and_naive_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            cp = run_cli("demo", tmp / "demo")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            report = json.loads((tmp / "demo" / "demo_report.json").read_text("utf8"))
            pipe = report["evidence_mapped_pipeline"]
            naive = report["naive_template_fill"]
            self.assertEqual(pipe["unsourced_numbers"], 0)
            self.assertEqual(pipe["missing_required_sections"], 0)
            self.assertEqual(pipe["traceability_ratio"], 1.0)
            self.assertEqual(pipe["material_conflicts_surfaced_in_gaps"], 1)
            self.assertGreaterEqual(pipe["gap_markers_in_manuscript"], 3)
            self.assertGreaterEqual(naive["unsourced_numbers"], 3)
            self.assertGreaterEqual(naive["abstract_numbers_unsupported"], 2)
            self.assertGreaterEqual(naive["missing_required_sections"], 1)
            self.assertGreaterEqual(naive["unresolved_or_unmatched_citations"], 1)
            self.assertEqual(naive["material_conflicts_surfaced_in_gaps"], 0)
            self.assertEqual(naive["traceability_ratio"], 0.0)
            self.assertEqual(naive["contract_fields_present"], "7/7")
            self.assertNotEqual(naive["contract_fields_non_empty"], "7/7")
            case_path = tmp / "demo" / "cards.json"
            self.assertTrue(case_path.is_file())
            cards_obj = json.loads(case_path.read_text("utf8"))
            cards_path = tmp / "cards.json"
            cards_path.write_text(json.dumps(cards_obj, ensure_ascii=False), encoding="utf8")
            inp = self.make_input(tmp)
            cp_ok = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                            "--result", tmp / "demo" / "pipeline" / "result.json")
            self.assertEqual(cp_ok.returncode, 0, cp_ok.stdout[-1200:])
            data = json.loads(cp_ok.stdout)
            self.assertEqual(data["severity"]["high"], 0)
            cp_bad = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                             "--result", tmp / "demo" / "naive" / "result.json")
            self.assertEqual(cp_bad.returncode, 1)
            bad = json.loads(cp_bad.stdout)
            self.assertGreaterEqual(bad["checks_summary"].get("UNSOURCED_NUMBER", 0), 3)
            self.assertIn("CONTRACT_FIELD_EMPTY", bad["checks_summary"])

    def test_contract_validation_errors(self):
        draft = (ASSETS / "sample_draft.md").read_text("utf8")
        notes = json.loads((ASSETS / "sample_notes.json").read_text("utf8"))
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, _ = self.build(tmp, draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res_path = Path(tmp) / "out" / "result.json"
            res = self.read_result(tmp)
            res.pop("abstract")
            res["case_id"] = "wrong-id"
            res["status"] = "done"
            res["manuscript_md"] = res["manuscript_md"] + "\nResidual [E001] marker.\n"
            res_path.write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", cards_path, "--result", res_path)
            self.assertEqual(cp2.returncode, 1)
            codes = json.loads(cp2.stdout)["checks_summary"]
            self.assertIn("CONTRACT_FIELD_MISSING", codes)
            self.assertIn("CASE_ID_MISMATCH", codes)
            self.assertIn("STATUS_INVALID", codes)
            self.assertIn("MARKER_RESIDUAL", codes)

    def test_check_missing_manuscript(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp)
            cards_obj = pd_extract.build_cards(load_sample(), input_dir=None)
            cards_path = tmp / "cards.json"
            cards_path.write_text(json.dumps(cards_obj, ensure_ascii=False), encoding="utf8")
            res = {"case_id": "synthetic-writing-case-01", "status": "partial"}
            res_path = tmp / "result.json"
            res_path.write_text(json.dumps(res, ensure_ascii=False), encoding="utf8")
            cp = run_cli("check", "--case", inp / "case.json", "--cards", cards_path, "--result", res_path)
            self.assertEqual(cp.returncode, 1)
            codes = json.loads(cp.stdout)["checks_summary"]
            self.assertIn("MANUSCRIPT_UNAVAILABLE", codes)
            self.assertIn("CONTRACT_FIELD_MISSING", codes)


if __name__ == "__main__":
    unittest.main()
