"""Regression tests for the writing-draft skill (offline, standard library only)."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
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
import pd_materials  # noqa: E402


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
        self.assertIn(("3.1", "sd", "stat"), vals)
        self.assertIn(("112", "mg/kg", "number"), vals)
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
            expected_ids = set(re.findall(r"\b(E\d{3,4})\b", draft))
            used_ids = set()
            for entry in res["evidence_map"]:
                used_ids.update(entry.get("evidence") or [])
            self.assertEqual(used_ids, expected_ids)
            with_numbers = [e for e in res["evidence_map"] if e.get("numbers")]
            self.assertGreaterEqual(len(with_numbers), 10)
            self.assertTrue(any(n["cards"] for e in with_numbers for n in e["numbers"]))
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


def _pdf_bytes(objects):
    out = bytearray(b"%PDF-1.4\n")
    for num, body in objects:
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    out += b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
    return bytes(out)


def _stream_obj(content, compress=True):
    if compress:
        data = zlib.compress(content, 9)
        head = b"<< /Length %d /Filter /FlateDecode >>" % len(data)
    else:
        data = content
        head = b"<< /Length %d >>" % len(data)
    return head + b"\nstream\n" + data + b"\nendstream"


def make_text_pdf(path, text, compress=True):
    esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = b"BT /F1 12 Tf 72 720 Td (" + esc.encode("latin-1") + b") Tj ET"
    objects = [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"),
        (4, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"),
        (5, _stream_obj(content, compress)),
    ]
    Path(path).write_bytes(_pdf_bytes(objects))


def make_tounicode_pdf(path, text):
    mapping, chars = {}, []
    for ch in text:
        if ch not in mapping:
            mapping[ch] = len(mapping) + 1
            chars.append(ch)
    lines = "\n".join("<%04X> <%s>" % (mapping[ch], ch.encode("utf-16-be").hex().upper())
                      for ch in chars)
    cmap = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
            "%d beginbfchar\n%s\nendbfchar\nendcmap\nend\nend\n" % (len(chars), lines)).encode("latin-1")
    hex_text = "".join("%04X" % mapping[ch] for ch in text).encode("ascii")
    content = b"BT /F1 12 Tf 72 720 Td <" + hex_text + b"> Tj ET"
    objects = [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"),
        (4, b"<< /Type /Font /Subtype /Type0 /BaseFont /Synthetic /Encoding /Identity-H "
            b"/ToUnicode 6 0 R >>"),
        (5, _stream_obj(content, True)),
        (6, _stream_obj(cmap, True)),
    ]
    Path(path).write_bytes(_pdf_bytes(objects))


def _zip_write(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in entries.items():
            zf.writestr(name, text)


def make_docx(path):
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           '<w:p><w:r><w:t>Yield reached 71.5% after 48 h in the reactor.</w:t></w:r></w:p>'
           '<w:tbl><w:tr>'
           '<w:tc><w:p><w:r><w:t>run</w:t></w:r></w:p></w:tc>'
           '<w:tc><w:p><w:r><w:t>yield_percent</w:t></w:r></w:p></w:tc>'
           '</w:tr><w:tr>'
           '<w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>'
           '<w:tc><w:p><w:r><w:t>73.1</w:t></w:r></w:p></w:tc>'
           '</w:tr></w:tbl>'
           '<w:p><w:r><w:t>Second paragraph mentions 125 runs.</w:t></w:r></w:p>'
           '</w:body></w:document>')
    _zip_write(path, {"word/document.xml": xml})


def make_xlsx(path):
    shared = ('<sst><si><t>treatment</t></si><si><t>yield_percent</t></si>'
              '<si><t>A</t></si><si><t>B</t></si></sst>')
    workbook = ('<workbook><sheets><sheet name="Runs" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
    sheet = ('<worksheet><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
             '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>70.2</v></c></row>'
             '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>73.1</v></c></row>'
             '</sheetData></worksheet>')
    _zip_write(path, {"xl/sharedStrings.xml": shared, "xl/workbook.xml": workbook,
                      "xl/_rels/workbook.xml.rels": rels, "xl/worksheets/sheet1.xml": sheet})


def make_pptx(path):
    slide = ('<p:sld xmlns:p="p" xmlns:a="a"><p:cSld><p:spTree><p:sp><p:txBody>'
             '<a:p><a:r><a:t>Yield was 41.8% after 14 d.</a:t></a:r></a:p>'
             '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
    _zip_write(path, {"ppt/slides/slide1.xml": slide})


class TestTraps(unittest.TestCase):
    def test_number_traps(self):
        text = ("Dose 1.2 x 10^3 mg/L, retention 10-20%, load 10 mg kg-1, "
                "yield 15％, euro 41,8%, mass 1,250 mg, nitrate 46.2 mg/L (SD 4.7).")
        vals = [(t["value"], t["unit"], t["kind"]) for t in pd_extract.extract_numbers(text)]
        for want in [("1200", "mg/L", "number"), ("10", "%", "number"), ("20", "%", "number"),
                     ("10", "mg kg-1", "number"), ("15", "%", "number"), ("41.8", "%", "number"),
                     ("1250", "mg", "number"), ("46.2", "mg/L", "number"), ("4.7", "sd", "stat")]:
            self.assertIn(want, vals)
        vals = [(t["value"], t["unit"]) for t in pd_extract.extract_numbers("Biomass 4.2 × 10⁴ CFU/mL.")]
        self.assertIn(("42000", "CFU/mL"), vals)
        vals = [(t["value"], t["unit"]) for t in pd_extract.extract_numbers("Concentration 2.5e-3 mol/L.")]
        self.assertIn(("0.0025", "mol/L"), vals)
        vals = [(t["value"], t["unit"]) for t in pd_extract.extract_numbers("The dose was 5 to 10 mg/kg.")]
        self.assertIn(("5", "mg/kg"), vals)
        self.assertIn(("10", "mg/kg"), vals)
        self.assertEqual(pd_extract.norm_unit("mg kg-1"), "mg/kg")
        self.assertEqual(pd_extract.norm_unit("mg/kg"), "mg/kg")

    def test_sentence_splitting(self):
        text = "Smith et al. reported 40% retention. Fig. 1 shows the trend."
        spans = pd_extract.split_sentences(text)
        self.assertEqual(len(spans), 2)
        self.assertTrue(text[spans[1][0]:spans[1][1]].startswith("Fig. 1"))
        spans = pd_extract.split_sentences("Retention was 41.8% (n = 3). The next value was 55.6%.")
        self.assertEqual(len(spans), 2)

    def test_contract_wrappers(self):
        fields = pd_io.parse_contract({"fields": {"draft": "markdown draft", "notes": "optional notes"}})
        self.assertEqual([f["field"] for f in fields], ["draft", "notes"])
        self.assertTrue(fields[0]["required"])
        self.assertFalse(fields[1]["required"])
        fields = pd_io.parse_contract({"fields": {"draft": "d"}, "notes": "metadata hint"})
        self.assertEqual([f["field"] for f in fields], ["draft"])
        self.assertEqual(pd_io.find_case_id({"meta": {"task_id": "t-9"}}), "t-9")

    def test_reference_variants_and_authors(self):
        ref = pd_extract.parse_ref_string(
            "Smith, J., and Lee, K. (2018). Biochar for nitrate retention. Nature Soil, 10(2), 1-10. "
            "https://doi.org/10.1234/ns.2018.001")
        self.assertEqual(ref["year"], "2018")
        self.assertEqual(ref["journal"], "Nature Soil")
        self.assertEqual(ref["volume"], "10")
        self.assertEqual(ref["issue"], "2")
        self.assertEqual(ref["pages"], "1-10")
        self.assertEqual(ref["doi"], "10.1234/ns.2018.001")
        case = {"case_id": "refs-1",
                "references": {
                    "k1": {"author": "Smith, J. and Lee, K.", "date": "2018",
                           "title": "Biochar retention", "venue": "Nature Soil",
                           "vol": "10", "issue": "2", "pages": "1-10",
                           "doi": "10.1234/ns.2018.001"}},
                "extra": {"references": [
                    {"key": "R1", "authors": "Garcia, P.", "year": 2023, "title": "A", "journal": "J"},
                    {"key": "R1", "authors": "Ibrahim, S.; Novak, T.", "title": "B", "journal": "K"}]}}
        cards_obj = pd_extract.build_cards(case, input_dir=None)
        refs = {c["ref_key"]: c for c in cards_obj["cards"] if c["kind"] == "reference"}
        self.assertIn("k1", refs)
        self.assertEqual(refs["k1"]["fields"]["journal"], "Nature Soil")
        self.assertEqual(refs["k1"]["fields"]["year"], "2018")
        self.assertIn("R1", refs)
        self.assertIn("R1_2", refs)
        self.assertIn("year", refs["R1_2"]["missing_fields"])
        self.assertEqual(pd_build.author_label({"authors": "Smith, J. and Lee, K.", "year": "2018"}),
                         "Smith & Lee, 2018")
        self.assertEqual(pd_build.author_label({"authors": "Okafor, A. & Lind, M.", "year": "2019"}),
                         "Okafor & Lind, 2019")
        self.assertEqual(pd_build.author_label({"authors": "Okafor, A.; Lind, M.; Sato, K.", "year": 2019}),
                         "Okafor et al., 2019")
        self.assertEqual(pd_build.author_label({"authors": "Garcia, P.", "year": 2023}), "Garcia, 2023")
        self.assertEqual(pd_build.author_label({"authors": "Ibrahim, S.; Novak, T."}), "Ibrahim & Novak, n.d.")
        formatted = pd_build.format_reference({"fields": {
            "authors": "Garcia, P.", "title": "Does biochar retain nitrate?", "journal": "Nature Soil.",
            "volume": "10", "issue": "2", "pages": "1-10", "doi": "10.1234/x.1"}})
        self.assertIn("(n.d.).", formatted)
        self.assertIn("nitrate? Nature Soil, 10(2), 1-10.", formatted)
        self.assertNotIn("..", formatted)
        self.assertNotIn("?.", formatted)

    def test_document_extraction_pdf_docx_xlsx_pptx_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pdf1 = tmp / "paper one.pdf"
            make_text_pdf(pdf1, "Nitrate retention was 41.8% after 14 d.")
            blocks, warnings = pd_materials.extract_pdf(pdf1)
            self.assertEqual(warnings, [])
            self.assertIn("41.8%", blocks[0][2])
            self.assertEqual(blocks[0][0], "page[1]:para[0]")
            pdf2 = tmp / "identity.pdf"
            make_tounicode_pdf(pdf2, "Nitrate 55.6%")
            blocks, warnings = pd_materials.extract_pdf(pdf2)
            self.assertEqual(warnings, [])
            self.assertIn("55.6%", blocks[0][2])
            bad = tmp / "bad.pdf"
            bad.write_bytes(b"this is not a pdf")
            blocks, warnings = pd_materials.extract_pdf(bad)
            self.assertEqual(blocks, [])
            self.assertTrue(any("no extractable text" in w for w in warnings))
            docx = tmp / "table data.docx"
            make_docx(docx)
            blocks, warnings = pd_materials.extract_blocks(docx)
            self.assertEqual(warnings, [])
            texts = [b[2] for b in blocks]
            self.assertIn("Yield reached 71.5% after 48 h in the reactor.", texts)
            self.assertIn("Second paragraph mentions 125 runs.", texts)
            row_blocks = [b for b in blocks if b[1] == "row"]
            self.assertEqual(len(row_blocks), 2)
            self.assertIn("73.1", row_blocks[1][2])
            self.assertFalse(any("Yield reached" in t and "|" in t for t in texts))
            xlsx = tmp / "workbook.xlsx"
            make_xlsx(xlsx)
            blocks, warnings = pd_materials.extract_blocks(xlsx)
            self.assertEqual(warnings, [])
            self.assertEqual(blocks[0][0], "sheet[Runs]:row[1]")
            self.assertIn("yield_percent=70.2", blocks[0][2])
            self.assertEqual(blocks[0][3]["treatment"], "A")
            pptx = tmp / "slides.pptx"
            make_pptx(pptx)
            blocks, warnings = pd_materials.extract_blocks(pptx)
            self.assertEqual(blocks[0][0], "slide[1]:para[0]")
            self.assertIn("41.8%", blocks[0][2])
            html = tmp / "notes.html"
            html.write_text("<html><body><p>Yield was 41.8% after 14 d.</p>"
                            "<script>var hidden = 99.9;</script></body></html>", encoding="utf8")
            blocks, warnings = pd_materials.extract_blocks(html)
            self.assertTrue(any("41.8%" in b[2] for b in blocks))
            self.assertFalse(any("99.9" in b[2] for b in blocks))


class TestRobustness(Base):
    def test_binary_materials_cli_and_determinism(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = tmp / "my input dir"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "files-bin-1",
                                                       "task": "Write Results and Methods."}),
                                           encoding="utf8")
            make_text_pdf(inp / "paper one.pdf", "Nitrate retention was 41.8% after 14 d.")
            make_docx(inp / "table data.docx")
            make_xlsx(inp / "workbook.xlsx")
            make_pptx(inp / "slides.pptx")
            (inp / "notes.html").write_text("<html><body><p>Yield was 41.8% after 14 d.</p>"
                                            "<script>var hidden = 99.9;</script></body></html>",
                                            encoding="utf8")
            (inp / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 10)
            (inp / "legacy.doc").write_bytes(b"legacy binary")
            (inp / "bad.pdf").write_bytes(b"garbage")
            before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in inp.iterdir() if p.is_file()}
            cp = run_cli("cards", inp / "case.json", "--out", tmp / "cards.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            cards_obj = json.loads((tmp / "cards.json").read_text("utf8"))
            summary = cards_obj["summary"]
            warns = " ".join(summary["warnings"])
            self.assertIn("figure.png", warns)
            self.assertIn("legacy.doc", warns)
            self.assertIn("bad.pdf", warns)
            sources = " ".join(c["source"] for c in cards_obj["cards"])
            self.assertIn("file:paper one.pdf:page[1]:para[0]", sources)
            self.assertIn("file:table data.docx:para[0]", sources)
            self.assertIn("file:table data.docx:row[1]", sources)
            self.assertIn("file:workbook.xlsx:sheet[Runs]:row[1]", sources)
            self.assertIn("file:slides.pptx:slide[1]:para[0]", sources)
            self.assertIn("file:notes.html:para[0]", sources)
            values = {c["value"] for c in cards_obj["cards"] if c.get("value")}
            for want in ("41.8", "71.5", "70.2", "73.1", "125", "48"):
                self.assertIn(want, values)
            self.assertNotIn("99.9", values)
            cp2 = run_cli("cards", inp / "case.json", "--out", tmp / "cards2.json")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            self.assertEqual((tmp / "cards.json").read_bytes(), (tmp / "cards2.json").read_bytes())
            after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in inp.iterdir() if p.is_file()}
            self.assertEqual(before, after)
            cp3 = run_cli("inspect", inp / "case.json")
            self.assertEqual(cp3.returncode, 0, cp3.stderr)
            info = json.loads(cp3.stdout)
            self.assertTrue(info["materials"]["warnings"])

    def test_gap_variants_and_evidence_shorthand(self):
        draft = ("# T\n\n## Results\nRetention was 41.8% [E9] [[GAP no stats]].\n\n"
                 "## Discussion\nUnresolved point [[GAP]].\n")
        notes = {"sections_required": ["results", "discussion"], "status": "complete"}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["status"], "partial")
            self.assertTrue(any("downgraded" in str(c.get("action", "")) for c in res["changes"]))
            ms = (Path(tmp) / "out" / "manuscript.md").read_text("utf8")
            self.assertIn("[GAP: no stats]", ms)
            self.assertIn("[GAP: to be confirmed]", ms)
            self.assertNotIn("[[", ms)
            self.assertNotIn("[E9]", ms)
            mapped = [e for e in res["evidence_map"] if "41.8%" in e["claim"]]
            self.assertEqual(mapped[0]["evidence"], ["E009"])
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)

    def test_status_notes_and_missing_optional_field(self):
        draft = "# T\n\n## Results\nRetention was 41.8% [E009].\n"
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, {"sections_required": ["results"],
                                                      "status": "failed"})
            res = self.read_result(tmp)
            self.assertEqual(res["status"], "partial")
            self.assertTrue(any("failed" in str(c.get("action", "")) for c in res["changes"]))
        case = {"case_id": "big-1", "task": "撰写 Results 部分。",
                "output_contract": {"manuscript_md": "Markdown manuscript",
                                    "note": "optional extra note"},
                "materials": {"notes": ["Yield was 71.5% after 48 h in run A."]}}
        draft = "# T\n\n## Results\n" + "\n".join(
            "Yield was 71.5% after 48 h [E001]." for _ in range(120)) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, _ = self.build(tmp, draft, None, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["status"], "complete")
            self.assertEqual(res["contract_fill"]["manuscript_md"]["source"], "auto:manuscript")
            self.assertEqual(res["contract_fill"]["note"]["source"], "missing")
            self.assertFalse(res["contract_fill"]["note"]["required"])
            self.assertIn("note", res)
            self.assertIsNone(res["note"])
            self.assertFalse(any("'note'" in u for u in res["uncertainty"]))
            self.assertGreaterEqual(len(res["evidence_map"]), 120)
            self.assertEqual(res["checks"]["summary"]["traceability"]["ratio"], 1.0)
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                          "--result", Path(tmp) / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout[-1500:])
            data = json.loads(cp2.stdout)
            self.assertEqual(data["severity"].get("high", 0), 0)

    def test_contract_sections_notes_and_tokens(self):
        case = {"case_id": "schema-1",
                "task": "Write a paper with Abstract, Methods, Results, Discussion, "
                        "Data Availability and Funding statements.",
                "output_contract": {
                    "type": "object",
                    "required": ["manuscript_text", "abstract_text", "data_availability",
                                 "word_count", "revision_log", "covered_sections"],
                    "properties": {
                        "manuscript_text": {"type": "string"},
                        "abstract_text": {"type": "string"},
                        "data_availability": {"type": "string"},
                        "word_count": {"type": "integer"},
                        "revision_log": {"type": "array"},
                        "covered_sections": {"type": "array"},
                        "funding_statement": {"type": "string",
                                              "description": "optional funding statement"}}},
                "materials": {"notes": ["Retention was 41.8% under 2% biochar.",
                                        "The trial used four pots per treatment."]}}
        draft = ("# Synthetic draft\n\n## Abstract\nRetention was 41.8% under 2% biochar [E001].\n\n"
                 "## Methods\nThe trial used four pots per treatment [E002].\n\n"
                 "## Results\nRetention was 41.8% under 2% biochar [E001].\n\n"
                 "## Discussion\nRetention was 41.8% under 2% biochar in this synthetic trial [E001].\n\n"
                 "## Data Availability\nRaw records are held in the fictional lab notebook [E001].\n\n"
                 "## Funding\nNo external funding [[GAP: funding statement not confirmed by the authors]].\n")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, None, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["contract_fill"]["manuscript_text"]["source"], "auto:manuscript")
            self.assertEqual(res["contract_fill"]["abstract_text"]["source"], "auto:abstract")
            self.assertEqual(res["contract_fill"]["data_availability"]["source"],
                             "auto:section:data_availability")
            self.assertEqual(res["contract_fill"]["word_count"]["source"], "auto:word_count")
            self.assertEqual(res["contract_fill"]["revision_log"]["source"], "auto:changes")
            self.assertEqual(res["contract_fill"]["funding_statement"]["source"], "auto:section:funding")
            self.assertTrue(res["abstract_text"].startswith("Retention was 41.8%"))
            self.assertIn("fictional lab notebook", res["data_availability"])
            self.assertIsInstance(res["word_count"], int)
            self.assertGreater(res["word_count"], 30)
            self.assertIsInstance(res["revision_log"], list)
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
        notes = {"translation": {"abstract": "合成摘要：保留率为 41.8%。"},
                 "sections_required": ["abstract", "methods", "results", "discussion",
                                       "data_availability", "funding"],
                 "contract_values": {"translation": "@translation", "custom_tag": "demo-tag",
                                     "gaps_text": "@gaps_text", "results_section": "@section:results"}}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["custom_tag"], "demo-tag")
            self.assertEqual(res["translation"]["abstract"], "合成摘要：保留率为 41.8%。")
            self.assertIsInstance(res["gaps_text"], list)
            self.assertTrue(any("funding" in g for g in res["gaps_text"]))
            self.assertIn("41.8%", res["results_section"])
            self.assertEqual(res["contract_fill"]["custom_tag"]["source"], "notes")

    def test_brief_and_notes_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp)
            brief_path = tmp / "brief.md"
            cp = run_cli("brief", inp / "case.json", "--out", brief_path)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            brief = brief_path.read_text("utf8")
            for needle in ("# Writing brief (synthetic-writing-case-01)", "Contract fields",
                           "`manuscript_md`", "Required sections", "abstract", "Numbers",
                           "41.8", "[@R1]", "Material conflicts", "42.3", "Never invent"):
                self.assertIn(needle, brief)
            notes_path = tmp / "notes.json"
            cp = run_cli("notes-init", inp / "case.json", "--out", notes_path)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            notes = json.loads(notes_path.read_text("utf8"))
            self.assertEqual(notes["contract_values"]["manuscript_md"], "@manuscript")
            self.assertEqual(notes["contract_values"]["status"], "@status")
            self.assertEqual(notes["contract_values"]["fact_source_map"], "@evidence_map")
            self.assertEqual(notes["contract_values"]["open_questions"], "@gaps")
            for key in ("abstract", "introduction", "methods", "results", "discussion",
                        "limitations", "references"):
                self.assertIn(key, notes["sections_required"])
            draft = (ASSETS / "sample_draft.md").read_text("utf8")
            cp, out_tmp, _, _, _ = self.build(tmp / "run", draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(out_tmp)
            self.assertEqual(res["status"], "partial")
            self.assertEqual(res["contract_fill"]["manuscript_md"]["source"], "notes")
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)


if __name__ == "__main__":
    unittest.main()
