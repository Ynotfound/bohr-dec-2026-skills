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


class TestSearchAndDocsChecks(unittest.TestCase):
    def test_constraints_and_count_words(self):
        cons = pd_io.detect_constraints(
            "Write in English with numbered citations [1]. Abstract must be 250 words or fewer. "
            "The manuscript should be 2000-3000 words.")
        self.assertEqual(cons, {"abstract_word_limit": 250, "min_words": 2000, "max_words": 3000,
                                "cite_style": "numeric", "language": "en"})
        zh = pd_io.detect_constraints("摘要不超过300字，全文不少于3000字，采用作者-年份引用格式。")
        self.assertEqual(zh.get("abstract_word_limit"), 300)
        self.assertEqual(zh.get("min_words"), 3000)
        self.assertNotIn("max_words", zh)
        self.assertEqual(zh.get("cite_style"), "author-year")
        none = pd_io.detect_constraints("This helper improves the method for writing papers.")
        self.assertEqual(none, {})
        self.assertEqual(pd_io.count_words("Draft text [GAP: pending] with 12 numbers."), 5)
        self.assertEqual(pd_io.count_words("草稿文本 with two words"), 7)

    def test_nested_contract_and_task_md_contract(self):
        nf = pd_io.parse_contract({"output_contract": {"type": "object",
            "properties": {"result": {"type": "object", "properties": {
                "manuscript": {"type": "string"}, "notes": {"type": "array"}}},
                "case_id": {"type": "string"}}, "required": ["result", "case_id"]}})
        self.assertEqual(sorted(f["field"] for f in nf),
                         ["case_id", "result", "result.manuscript", "result.notes"])
        table = ("Output fields:\n\n| Field | Description |\n| --- | --- |\n"
                 "| manuscript | full draft |\n| citations | list of refs |\n")
        self.assertEqual(sorted(f["field"] for f in pd_io.parse_contract_from_text(table)),
                         ["citations", "manuscript"])
        fenced = ('```json\n{"output_contract": {"properties": {"draft": {"type": "string"}, '
                  '"checks": {"type": "array"}}, "required": ["draft"]}}\n```\n')
        self.assertEqual([f["field"] for f in pd_io.parse_contract_from_text(fenced)],
                         ["draft", "checks"])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "case.json").write_text(json.dumps({
                "case_id": "t-1", "task": "Draft a paper.",
                "materials": {"notes": ["Abstract wording in materials must not be treated as instruction."]},
            }), encoding="utf8")
            (tmp / "task.md").write_text("Task instructions.\n\n" + table, encoding="utf8")
            case = pd_io.load_json(tmp / "case.json")
            text = pd_io.gather_task_text(case, tmp / "case.json")
            self.assertNotIn("Abstract wording in materials", text)
            self.assertIn("Output fields", text)
            fields, source = pd_io.resolve_contract(case, text)
            self.assertEqual(source, "task_text")
            self.assertEqual(sorted(f["field"] for f in fields), ["citations", "manuscript"])
            (tmp / "task.md").write_text(fenced, encoding="utf8")
            fields2, source2 = pd_io.resolve_contract(case, pd_io.gather_task_text(case, tmp / "case.json"))
            self.assertEqual(source2, "task_text")
            self.assertEqual([f["field"] for f in fields2], ["draft", "checks"])

    def test_cjk_field_token_mapping(self):
        expect = {"稿件全文": "@manuscript", "摘要": "@abstract", "覆盖章节": "@sections",
                  "引用文献": "@references", "证据映射": "@evidence_map",
                  "待人工确认事项": "@needs_human_review", "不确定说明": "@uncertainty",
                  "完成状态": "@status", "修改记录": "@changes"}
        for name, tok in expect.items():
            self.assertEqual(pd_build.token_for_field(name), tok, name)
        self.assertEqual(pd_build.token_for_field("revision_log"), "@changes")
        self.assertEqual(pd_build.token_for_field("final_text"), "@manuscript")


class TestNewQualityChecks(unittest.TestCase):
    def test_caption_checks(self):
        caps = pd_check.check_captions([
            {"heading": "Results", "canonical": ["results"],
             "text": "Figure 1. Caption one.\nFigure 2. Caption two.\nSee Figure 1 and Figure 3."}])
        codes = sorted(set(f["code"] for f in caps))
        self.assertIn("CAPTION_UNCITED", codes)
        self.assertIn("CAPTION_UNDEFINED", codes)
        self.assertNotIn("CAPTION_SEQUENCE_GAP", codes)
        seq = pd_check.check_captions([
            {"heading": "Results", "canonical": ["results"],
             "text": "Figure 1. Caption one.\nFigure 3. Caption three.\nSee Figure 1 and Figure 3."}])
        self.assertIn("CAPTION_SEQUENCE_GAP", [f["code"] for f in seq])
        dup = pd_check.check_captions([
            {"heading": "Results", "canonical": ["results"],
             "text": "Table 1. First caption.\nTable 1. Second caption.\nTable 1 shows it."}])
        self.assertIn("CAPTION_DUPLICATE", [f["code"] for f in dup])

    def test_heading_word_limit_and_terminology(self):
        hs = pd_check.check_heading_structure([
            {"heading": "Results", "canonical": ["results"], "text": "Text."},
            {"heading": "Methods", "canonical": ["methods"], "text": ""},
            {"heading": "Results", "canonical": ["results"], "text": "More."}])
        codes = set(f["code"] for f in hs)
        self.assertTrue({"EMPTY_SECTION", "DUPLICATE_SECTION", "SECTION_ORDER"} <= codes, codes)
        wl = pd_check.check_word_limits([
            {"heading": "Abstract", "canonical": ["abstract"], "text": " ".join(["word"] * 30)},
            {"heading": "Body", "canonical": ["methods"], "text": " ".join(["word"] * 60)}],
            {"abstract_word_limit": 20, "max_words": 70})
        self.assertIn("WORD_LIMIT_EXCEEDED", [f["code"] for f in wl])
        wl2 = pd_check.check_word_limits([
            {"heading": "Abstract", "canonical": ["abstract"], "text": "too short"}],
            {"abstract_word_min": 5})
        self.assertIn("WORD_LIMIT_BELOW", [f["code"] for f in wl2])
        ok = pd_check.check_terminology([
            {"heading": "Body", "canonical": ["results"], "text": "Nitrate loss fell. nitrate loss stayed low."}],
            {"nitrate loss": ["nitrate loss"]})
        self.assertEqual(ok, [])
        bad = pd_check.check_terminology([
            {"heading": "Body", "canonical": ["results"], "text": "Nitrate loss fell. N-loss stayed low."}],
            {"nitrate loss": ["N-loss"]})
        self.assertEqual(bad[0]["code"], "TERM_INCONSISTENT")
        self.assertEqual(bad[0]["severity"], "low")

    def test_duplicate_reference_abbr_order_and_citation_support(self):
        idx = pd_check.index_cards({"cards": [
            {"id": "E001", "kind": "reference", "ref_key": "R1", "raw": "ref one",
             "fields": {"title": "A sufficiently distinctive wetland study title", "year": "2020",
                        "doi": "10.1000/dup"}},
            {"id": "E002", "kind": "reference", "ref_key": "R2", "raw": "ref two",
             "fields": {"title": "Another sufficiently distinctive wetland study", "year": "2021",
                        "doi": "10.1000/dup"}},
            {"id": "E003", "kind": "reference", "ref_key": "R3", "raw": "ref three",
             "fields": {"title": "Biochar surface chemistry and anion retention", "year": "2022",
                        "doi": "10.1000/other"}},
        ]})
        dup = pd_check.check_duplicate_references(idx)
        self.assertEqual([f["code"] for f in dup], ["DUPLICATE_REFERENCE"])
        self.assertEqual(dup[0]["severity"], "medium")
        ab = pd_check.check_abbreviations([
            {"heading": "Body", "canonical": ["results"],
             "text": "The DOC value rose. Dissolved organic carbon (DOC) increased."}])
        codes = [f["code"] for f in ab]
        self.assertIn("ABBR_USED_BEFORE_DEFINITION", codes)
        weak = pd_check.check_citation_support([
            {"section": "Intro", "claim": "Weather patterns shifted over the decade.", "citations": ["R3"]}], idx)
        self.assertEqual(weak[0]["code"], "CITATION_WEAK_MATCH")
        report_ok = pd_check.run_all({"cards": [
            {"id": "E001", "kind": "reference", "ref_key": "R3", "raw": "ref three",
             "fields": {"title": "Biochar surface chemistry and anion retention", "year": "2022"}}]},
            [{"heading": "Intro", "canonical": ["introduction"],
              "text": "Weather patterns shifted over the decade [1]."}],
            [{"section": "Intro", "claim": "Weather patterns shifted over the decade.",
              "evidence": [], "citations": ["R3"]}], [], flags={"ignore_citation_support": True})
        self.assertNotIn("CITATION_WEAK_MATCH", report_ok["summary"]["counts_by_code"])
        report_bad = pd_check.run_all({"cards": [
            {"id": "E001", "kind": "reference", "ref_key": "R3", "raw": "ref three",
             "fields": {"title": "Biochar surface chemistry and anion retention", "year": "2022"}}]},
            [{"heading": "Intro", "canonical": ["introduction"],
              "text": "Weather patterns shifted over the decade [1]."}],
            [{"section": "Intro", "claim": "Weather patterns shifted over the decade.",
              "evidence": [], "citations": ["R3"]}], [])
        self.assertIn("CITATION_WEAK_MATCH", report_bad["summary"]["counts_by_code"])


class TestAutoDraftAndRevision(Base):
    def test_compose_auto_draft_is_deterministic_and_compiles(self):
        case = load_sample()
        cards = pd_extract.build_cards(case, input_dir=None)
        notes = json.loads((ASSETS / "sample_notes.json").read_text("utf8"))
        d1 = pd_build.compose_auto_draft(case, cards, notes)
        d2 = pd_build.compose_auto_draft(case, cards, notes)
        self.assertEqual(d1, d2)
        for needle in ("## Abstract", "## Materials and Methods", "## Results", "[E", "[@",
                       "Figure 1.", "[[GAP:"):
            self.assertIn(needle, d1)
        self.assertNotIn("## References", d1)  # build adds References from cited keys
        out = pd_build.compile_draft(case, cards, d1, notes, draft_name="draft.md")
        res = out["result"]
        self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
        self.assertEqual(res["checks"]["summary"]["traceability"]["ratio"], 1.0)
        self.assertEqual(res["checks"]["missing_sections"], [])
        self.assertTrue(any(c["label"] == "Figure 1" for c in res["captions"]))
        out2 = pd_build.compile_draft(case, cards, d1, notes, draft_name="draft.md")
        self.assertEqual(out["manuscript_text"], out2["manuscript_text"])
        self.assertIn("References", out["manuscript_text"])

    def test_revision_tracking_and_refs_fallback(self):
        case = load_sample()
        cards = pd_extract.build_cards(case, input_dir=None)
        notes = json.loads((ASSETS / "sample_notes.json").read_text("utf8"))
        auto = pd_build.compose_auto_draft(case, cards, notes)
        gap_match = re.search(r"\[\[GAP: [^\]]*\]\]", auto)
        self.assertIsNotNone(gap_match, "scaffold should flag at least one genuine gap")
        gap = gap_match.group(0)
        ev = next(c["id"] for c in cards["cards"]
                  if c["kind"] == "note" and "41.8%" in (c.get("raw") or ""))
        revised = auto.replace(gap, f"Nitrate retention at 14 d was 41.8% under 2% biochar [{ev}].", 1)
        out = pd_build.compile_draft(case, cards, revised, notes, draft_name="draft.md",
                                     task_text=pd_io.gather_task_text(case, None),
                                     base_text=auto, base_name="autodraft.md")
        res = out["result"]
        self.assertIn("revision", res)
        self.assertEqual(res["revision"]["base_draft"], "autodraft.md")
        s = res["revision"]["summary"]
        self.assertGreaterEqual(s["changed"] + s["added"] + s["removed"], 1)
        self.assertTrue(any("revision_summary" in c for c in res["changes"]))
        self.assertIn("diff against base draft", " ".join(c.get("action", "") for c in res["changes"]))
        self.assertEqual(pd_build.diff_texts("A one. B two.\n", "A one. C three.\nD four.\n")["summary"],
                         {"added": 1, "removed": 0, "changed": 1, "unchanged": 1})

        def nid(needle):
            return next(c["id"] for c in cards["cards"]
                        if c["kind"] == "note" and needle in (c.get("raw") or ""))

        draft = (
            "# T\n\n## Abstract\nNitrate retention at 14 d was 41.8%% under 2%% biochar [%s].\n\n"
            "## Methods\nSynthetic sandy loam soil was amended with walnut-shell biochar at 0%%, 2%%, "
            "and 5%% (w/w) [%s].\n\n## Results\nNitrate retention at 14 d was 41.8%% under 2%% biochar "
            "[%s].\n\n## Discussion\nReplicate counts for the 2%% treatment were not recorded [%s].\n\n"
            "## Limitations\nMicrobial biomass carbon increased from 112 to 168 mg/kg [%s].\n"
            % (nid("41.8%"), nid("Synthetic sandy loam"), nid("41.8%"),
               nid("Replicate counts"), nid("Microbial biomass")))
        notes2 = {"sections_required": ["abstract", "methods", "results", "discussion",
                                         "limitations", "references"],
                  "cite_style": "numeric"}
        out2 = pd_build.compile_draft(case, cards, draft, notes2, draft_name="draft.md",
                                      task_text=pd_io.gather_task_text(case, None))
        res2 = out2["result"]
        self.assertIn("References", [s["heading"] for s in res2["sections"]])
        self.assertIn("Zhang, L.", out2["manuscript_text"])
        self.assertIn("Ibrahim, S.", out2["manuscript_text"])
        self.assertTrue(any(c.get("listed_references") == ["R1", "R2", "R3", "R4"]
                            for c in res2["changes"] if isinstance(c, dict)))
        self.assertTrue(any("no citations were placed" in u for u in res2["uncertainty"]))
        self.assertEqual(res2["checks"]["summary"]["counts_by_code"].get("REFERENCE_UNCITED"), 4)
        self.assertEqual(res2["checks"]["summary"]["counts_by_severity"]["high"], 0)
        self.assertEqual(res2["word_count"], pd_io.count_words(out2["manuscript_text"]))


def _battery_case():
    case = {
        "meta": {"case_id": "synth-battery-02", "note": "fictional synthetic case"},
        "task": "根据材料撰写一篇中文研究简报初稿，包含摘要、方法、结果、讨论与参考文献；"
                "引用采用作者-年份格式；摘要不超过80字。",
        "materials": {
            "notes": [
                "Fictional lab record: 钠离子电池硬碳负极在 0.5 C 倍率下首圈库仑效率为 82.4%，"
                "循环 200 圈后容量保持率为 91.3%。",
                "Fictional lab record: 对照样首圈库伦效率为 74.1%，循环 200 圈后容量保持率为 78.6%。",
                "Fictional lab record: 电解液添加量为 2.0 wt%，测试温度为 25 °C；"
                "首圈库仑效率在 3.0 wt% 条件下为 85.1%。",
            ],
            "figures": [{"label": "图 1", "caption": "不同添加剂含量下首圈库仑效率的变化（虚构示意）。"}],
            "references": [
                {"key": "C1", "authors": "陈明, 李华", "year": "2022",
                 "title": "硬碳负极首圈库仑效率的测试方法", "journal": "虚构电池学报",
                 "doi": "10.0000/fbj.2022.01"},
                {"key": "C2", "authors": "Wang, Q.; Ito, R.", "year": "2021",
                 "title": "Sodium-ion hard carbon electrolytes and initial Coulombic efficiency",
                 "journal": "Fictional Energy Letters"},
            ],
        },
        "output_contract": {"properties": {
            "稿件全文": {"type": "string"}, "摘要": {"type": "string"},
            "覆盖章节": {"type": "array", "items": {"type": "string"}},
            "引用文献": {"type": "array"}, "证据映射": {"type": "array"},
            "待人工确认事项": {"type": "array"}, "不确定说明": {"type": "array"},
            "完成状态": {"type": "string"}},
            "required": ["稿件全文", "摘要", "覆盖章节", "引用文献", "证据映射",
                         "待人工确认事项", "不确定说明", "完成状态"]},
    }
    return case


def _battery_draft(cards):
    def nid(needle):
        return next(c["id"] for c in cards["cards"]
                    if c["kind"] == "note" and needle in (c.get("raw") or ""))
    n1, n2, n3 = nid("82.4"), nid("74.1"), nid("2.0 wt%")
    return (
        "# 硬碳负极添加剂对首圈库仑效率的影响（虚构样例）\n\n"
        "## 摘要\n在 0.5 C 倍率下，含 2.0 wt% 添加剂的硬碳负极首圈库仑效率为 82.4%，"
        f"循环 200 圈后容量保持率为 91.3% [{n1},{n3}] [@C1]。\n\n"
        f"## 方法\n电解液添加量为 2.0 wt%，测试温度为 25 °C [{n3}]。\n\n"
        f"## 结果\n对照样首圈库伦效率为 74.1%，循环 200 圈后容量保持率为 78.6% [{n2}]。\n"
        f"在 3.0 wt% 条件下首圈库仑效率为 85.1% [{n3}]。\n"
        f"在 0.5 C 倍率下，2.0 wt% 添加剂样品循环 200 圈后容量保持率为 91.3% [{n1},{n3}]。\n\n"
        f"## 讨论\n添加剂使首圈库仑效率从 74.1% 提高到 82.4%，与已有报道一致 [{n1},{n2}] [@C2]。\n\n"
        "## 参考文献\n")


def _wetland_case():
    return {
        "case_id": "synth-wetland-03",
        "instructions": "Draft a short research note in English with sections Abstract, Introduction, "
                        "Methods, Results, Discussion. Use numeric citations. Include a Table 1 caption "
                        "and cite it in the text. Abstract must be 40 words or fewer. Keep the manuscript "
                        "within 100-600 words.",
        "materials": {
            "field_notes": [
                "Fictional wetland record: nitrous oxide flux from restored plots was 3.4 mg m-2 d-1 "
                "in 2023, compared with 5.8 mg m-2 d-1 in drained plots.",
                "Fictional wetland record: water table depth averaged 12 cm in restored plots and 38 cm "
                "in drained plots during the 2023 survey.",
                "Fictional wetland record: the 2024 resampling covered only two restored plots, and no "
                "error estimate was recorded.",
            ],
            "tables": {"flux_summary": [{"plot": "restored", "flux": 3.4, "wt_cm": 12},
                                        {"plot": "drained", "flux": 5.8, "wt_cm": 38}]},
            "figures": [{"label": "Table 1",
                         "caption": "Nitrous oxide flux and water table depth by plot type (fictional)."}],
            "references": [
                {"key": "W1", "authors": "Lopez, M.; Chen, Y.", "year": "2020",
                 "title": "Water table depth controls nitrous oxide flux in restored wetlands",
                 "journal": "Fictional Wetlands", "doi": "10.0000/fw.2020.03"},
                {"key": "W2", "authors": "Ahmed, S.", "year": "2019",
                 "title": "Nitrous oxide emissions after wetland restoration",
                 "journal": "Fictional Biogeochemistry", "doi": "10.0000/fb.2019.11"},
            ],
        },
        "output_contract": {"properties": {
            "final_text": {"type": "string"}, "abstract": {"type": "string"},
            "sections": {"type": "array"}, "references": {"type": "array"},
            "checks_note": {"type": "object"}, "revision_log": {"type": "array"},
            "status": {"type": "string"}},
            "required": ["final_text", "abstract", "sections", "references", "status"]},
    }


def _wetland_draft(cards):
    def cid(kind, needle):
        return next(c["id"] for c in cards["cards"]
                    if c["kind"] == kind and needle in (c.get("raw") or ""))
    n1, n2, n3 = cid("note", "3.4 mg"), cid("note", "12 cm"), cid("note", "2024")
    cap = next(c["id"] for c in cards["cards"] if c["kind"] == "caption")
    return (
        "# Wetland restoration and nitrous oxide flux (fictional note)\n\n"
        f"## Abstract\nRestored plots showed lower nitrous oxide flux (3.4 mg m-2 d-1) than drained "
        f"plots (5.8 mg m-2 d-1) in 2023 [{n1}] [@W1].\n\n"
        "## Introduction\nWetland restoration may reduce nitrous oxide emissions [@W2]. Water table "
        "depth is a candidate control on nitrous oxide flux [@W1].\n\n"
        f"## Methods\nWe surveyed restored and drained plots in 2023, when water table depth averaged "
        f"12 cm and 38 cm respectively [{n2}].\n\n"
        f"## Results\nTable 1. Nitrous oxide flux and water table depth by plot type (fictional) [{cap}].\n"
        "Table 1 reports nitrous oxide flux and water table depth by plot type.\n"
        f"Nitrous oxide flux from restored plots was 3.4 mg m-2 d-1, compared with 5.8 mg m-2 d-1 in "
        f"drained plots [{n1}].\nThe 2024 resampling covered only two restored plots and no error estimate "
        f"was recorded [{n3}].\n\n"
        "## Discussion\nLower nitrous oxide flux in restored plots is consistent with water table depth "
        "as a control [@W1].\n")


class TestSyntheticCases(Base):
    def test_two_distinct_fictional_cases_drive_their_own_outputs(self):
        b_case = _battery_case()
        c_case = _wetland_case()
        results = {}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for tag, case in (("battery", b_case), ("wetland", c_case)):
                base = tmp / tag
                inp = self.make_input(base, case=case)
                cp = run_cli("run", "--case", inp / "case.json", "--work", base / "work",
                             "--out", base / "out")
                self.assertEqual(cp.returncode, 0, cp.stderr)
                info = json.loads(cp.stdout)
                self.assertEqual(info["case_id"], case.get("case_id") or case["meta"]["case_id"])
                self.assertEqual(info["draft_source"], "auto_generated")
                res = json.loads((base / "out" / "result.json").read_text("utf8"))
                results[tag] = (info, res, (base / "out" / "manuscript.md").read_text("utf8"))
            b_info, b_res, b_ms = results["battery"]
            c_info, c_res, c_ms = results["wetland"]
            self.assertEqual(b_res["case_id"], "synth-battery-02")
            self.assertEqual(c_res["case_id"], "synth-wetland-03")
            self.assertIn("82.4%", b_ms)
            self.assertIn("91.3%", b_ms)
            self.assertNotIn("3.4 mg", b_ms)
            self.assertNotIn("field_notes", json.dumps(b_res, ensure_ascii=False))
            self.assertIn("3.4 mg", c_ms)
            self.assertIn("Table 1. Nitrous oxide flux", c_ms)
            self.assertNotIn("82.4%", c_ms)
            self.assertNotIn("硬碳", c_ms)
            for name in ("稿件全文", "摘要", "覆盖章节", "引用文献", "证据映射",
                         "待人工确认事项", "不确定说明", "完成状态"):
                self.assertIn(name, b_res)
                self.assertTrue(str(b_res[name]).strip() not in ("", "None"), name)
            for name in ("final_text", "abstract", "sections", "references",
                         "checks_note", "revision_log", "status"):
                self.assertIn(name, c_res)
                self.assertTrue(str(c_res[name]).strip() not in ("", "None"), name)
            self.assertEqual(b_res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertEqual(c_res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertEqual(b_res["constraints"].get("abstract_word_limit"), 80)
            self.assertEqual(b_res["constraints"].get("cite_style"), "author-year")
            self.assertEqual(c_res["constraints"],
                             {"abstract_word_limit": 40, "min_words": 100, "max_words": 600,
                              "cite_style": "numeric", "language": "en"})
            b_map = json.dumps(b_res["evidence_map"], ensure_ascii=False)
            c_map = json.dumps(c_res["evidence_map"], ensure_ascii=False)
            self.assertIn("$.materials.notes", b_map)
            self.assertNotIn("field_notes", b_map)
            self.assertIn("$.materials.field_notes", c_map)
            self.assertNotIn("study_notes", c_map)
            self.assertIn("稿件全文", b_res)
            self.assertNotIn("final_text", b_res)
            self.assertIn("final_text", c_res)
            self.assertNotIn("稿件全文", c_res)
            self.assertEqual(b_info["out_dir"], str(tmp / "battery" / "out"))

    def test_chinese_case_build_math_without_notes(self):
        case = _battery_case()
        cards = pd_extract.build_cards(case, None)
        draft = _battery_draft(cards)
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, _, _ = self.build(tmp, draft, case=case, cards_obj=cards)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["case_id"], "synth-battery-02")
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertNotIn("CLAIM_EVIDENCE_MISMATCH", res["checks"]["summary"]["counts_by_code"])
            self.assertNotIn("EMPTY_SECTION", res["checks"]["summary"]["counts_by_code"])
            for name in ("稿件全文", "摘要", "覆盖章节", "引用文献", "证据映射",
                         "待人工确认事项", "不确定说明", "完成状态"):
                self.assertTrue(res["contract_fill"][name]["source"].startswith("auto:"), name)
            self.assertIn("(陈明 & 李华, 2022)", res["稿件全文"])
            self.assertIn("(Wang & Ito, 2021)", res["稿件全文"])
            ms = (tmp / "out" / "manuscript.md").read_text("utf8")
            self.assertIn("## 参考文献", ms)
            self.assertIn("陈明, 李华. (2022)", ms)
            self.assertIn("Wang, Q.; Ito, R. (2021)", ms)
            self.assertTrue(any("filled an empty References section" in c.get("action", "")
                                for c in res["changes"]))
            self.assertEqual(res["完成状态"], res["status"])

    def test_english_case_build_with_caption_terms_and_revision(self):
        case = _wetland_case()
        cards = pd_extract.build_cards(case, None)
        draft = _wetland_draft(cards)
        base = draft.replace("Water table depth is a candidate control on nitrous oxide flux [@W1].",
                             "Water table depth may influence nitrous oxide flux [@W1].")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, case=case)
            cards_path = tmp / "cards.json"
            cards_path.write_text(json.dumps(cards, ensure_ascii=False), encoding="utf8")
            draft_path = tmp / "draft.md"
            draft_path.write_text(draft, encoding="utf8")
            base_path = tmp / "base.md"
            base_path.write_text(base, encoding="utf8")
            notes = {"terms": {"nitrous oxide": ["N2O"]}, "cite_style": "numeric"}
            notes_path = tmp / "notes.json"
            notes_path.write_text(json.dumps(notes), encoding="utf8")
            cp = run_cli("build", "--case", inp / "case.json", "--cards", cards_path,
                         "--draft", draft_path, "--base-draft", base_path, "--notes", notes_path,
                         "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["checks"]["required_sections"],
                             ["abstract", "introduction", "methods", "results", "discussion"])
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertNotIn("TERM_INCONSISTENT", res["checks"]["summary"]["counts_by_code"])
            self.assertNotIn("CAPTION_UNDEFINED", res["checks"]["summary"]["counts_by_code"])
            self.assertNotIn("CAPTION_UNCITED", res["checks"]["summary"]["counts_by_code"])
            self.assertEqual(res["constraints"].get("abstract_word_limit"), 40)
            self.assertEqual(res["sections"], ["Abstract", "Introduction", "Methods", "Results",
                                               "Discussion", "References"])
            self.assertEqual(res["final_text"], (tmp / "out" / "manuscript.md").read_text("utf8"))
            self.assertIn("Table 1. Nitrous oxide flux and water table depth",
                          res["final_text"])
            self.assertEqual(res["revision"]["base_draft"], "base.md")
            self.assertGreaterEqual(res["revision"]["summary"]["changed"], 1)
            self.assertTrue(any("diff against base draft" in c.get("action", "")
                                for c in res["revision_log"]))
            self.assertEqual(res["contract_fill"]["revision_log"]["source"], "auto:changes")
            self.assertEqual(res["contract_fill"]["checks_note"]["source"], "auto:checks")
            self.assertEqual(len(res["sections"]), 6)
            # a terminology variant is flagged low once notes supply the preference pair
            draft_bad = draft.replace("Lower nitrous oxide flux in restored plots",
                                      "Lower N2O flux in restored plots")
            draft_path.write_text(draft_bad, encoding="utf8")
            cp2 = run_cli("build", "--case", inp / "case.json", "--cards", cards_path,
                          "--draft", draft_path, "--notes", notes_path, "--out", tmp / "out2")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            res2 = json.loads((tmp / "out2" / "result.json").read_text("utf8"))
            self.assertIn("TERM_INCONSISTENT", res2["checks"]["summary"]["counts_by_code"])
            self.assertEqual(res2["checks"]["summary"]["counts_by_severity"]["high"], 0)

    def test_task_md_contract_fallback_end_to_end(self):
        case = {"case_id": "taskmd-1", "task": "根据材料撰写中文摘要与结果章节初稿。",
                "materials": {"notes": ["Fictional record: 保留率为 41.8%。"],
                              "references": [{"key": "P1", "authors": "李明", "year": "2020",
                                              "title": "虚构测试研究", "journal": "虚构期刊"}]}}
        task_md = ("# 任务\n请输出以下字段：\n\n| 字段 | 说明 |\n| --- | --- |\n"
                   "| 稿件全文 | 完整初稿 |\n| 摘要 | 摘要段落 |\n| 引用文献 | 引用列表 |\n"
                   "| 数据来源映射 | 证据映射 |\n| 完成状态 | 状态 |\n\n"
                   "引用采用作者-年份格式；摘要不超过 60 字。\n")
        cards = pd_extract.build_cards(case, None)
        ev = next(c["id"] for c in cards["cards"]
                  if c["kind"] == "note" and "41.8%" in (c.get("raw") or ""))
        draft = ("# 虚构测试初稿\n\n## 摘要\n保留率为 41.8%% [%s] [@P1]。\n\n"
                 "## 结果\n保留率为 41.8%% [%s]。\n" % (ev, ev))
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, case=case, extra_files={"task.md": task_md})
            cp = run_cli("inspect", inp / "case.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertEqual(info["contract_source"], "task_text")
            self.assertIn("稿件全文", [f["field"] for f in info["contract_fields"]])
            self.assertEqual(info["detected_constraints"].get("abstract_word_limit"), 60)
            self.assertEqual(info["detected_constraints"].get("cite_style"), "author-year")
            notes_path = tmp / "notes.json"
            cp = run_cli("notes-init", inp / "case.json", "--out", notes_path)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            notes = json.loads(notes_path.read_text("utf8"))
            self.assertEqual(notes["contract_values"]["稿件全文"], "@manuscript")
            self.assertEqual(notes["contract_values"]["数据来源映射"], "@evidence_map")
            self.assertEqual(notes["contract_values"]["完成状态"], "@status")
            self.assertEqual(notes["cite_style"], "author-year")
            self.assertEqual(notes.get("constraints", {}).get("abstract_word_limit"), 60)
            cards_path = tmp / "cards.json"
            cards_path.write_text(json.dumps(cards, ensure_ascii=False), encoding="utf8")
            draft_path = tmp / "draft.md"
            draft_path.write_text(draft, encoding="utf8")
            cp = run_cli("build", "--case", inp / "case.json", "--cards", cards_path,
                         "--draft", draft_path, "--notes", notes_path, "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = json.loads((tmp / "out" / "result.json").read_text("utf8"))
            self.assertIn("(李明, 2020)", res["稿件全文"])
            self.assertEqual(res["摘要"], "保留率为 41.8% (李明, 2020)。")
            self.assertEqual(res["完成状态"], res["status"])
            self.assertEqual(res["contract_fill"]["数据来源映射"]["source"], "notes")
            cp = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                         "--result", tmp / "out" / "result.json")
            self.assertEqual(cp.returncode, 0, cp.stdout[-800:])
            data = json.loads(cp.stdout)
            self.assertEqual(data["contract_source"], "task_text")
            self.assertEqual(data["contract_fields"]["non_empty"], 5)


class TestRunCommand(Base):
    def test_run_scaffold_then_revision_verify_and_helpers(self):
        task_md = ("Write an English research article with sections Abstract, Introduction, Methods, "
                   "Results, Discussion, Limitations, References. Use numeric citations [1]. "
                   "Abstract must be 60 words or fewer. The manuscript should be 80-4000 words.\n")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, extra_files={"task.md": task_md})
            work = tmp / "work"
            out = tmp / "out"
            cp = run_cli("run", "--case", inp / "case.json", "--work", work, "--out", out)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertEqual(info["case_id"], "synthetic-writing-case-01")
            self.assertEqual(info["draft_source"], "auto_generated")
            self.assertEqual(info["contract_fields"], 7)
            self.assertEqual(info["constraints"], {"abstract_word_limit": 60, "min_words": 80,
                                                   "max_words": 4000, "cite_style": "numeric",
                                                   "language": "en"})
            for name in ("cards.json", "brief.md", "notes.json", "autodraft.md", "draft.md"):
                self.assertTrue((work / name).is_file(), name)
            for name in ("manuscript.md", "evidence_map.json", "check_report.json", "result.json"):
                self.assertTrue((out / name).is_file(), name)
            res = json.loads((out / "result.json").read_text("utf8"))
            self.assertEqual(res["status"], "partial")
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertEqual(res["constraints"]["abstract_word_limit"], 60)
            brief = (work / "brief.md").read_text("utf8")
            self.assertIn("Constraints detected from task wording", brief)
            self.assertIn("abstract_word_limit: 60", brief)
            cards = json.loads((work / "cards.json").read_text("utf8"))
            ev = next(c["id"] for c in cards["cards"]
                      if c["kind"] == "note" and "41.8%" in (c.get("raw") or ""))
            draft = (work / "draft.md").read_text("utf8")
            self.assertIn("## Abstract", draft)
            self.assertIn("## Materials and Methods", draft)
            self.assertIn("Figure 1.", draft)
            self.assertIn("Table 1.", draft)
            gaps_found = re.findall(r"\[\[GAP: [^\]]*\]\]", draft)
            self.assertTrue(gaps_found)
            gap = gaps_found[0]
            edited = draft.replace(gap, f"Nitrate retention at 14 d was 41.8% under 2% biochar [{ev}].", 1)
            (work / "draft.md").write_text(edited, encoding="utf8")
            cp2 = run_cli("run", "--case", inp / "case.json", "--work", work, "--out", out)
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            info2 = json.loads(cp2.stdout)
            self.assertEqual(info2["draft_source"], "existing")
            self.assertIn("revision_summary", info2)
            self.assertGreaterEqual(info2["revision_summary"]["changed"]
                                    + info2["revision_summary"]["added"], 1)
            res2 = json.loads((out / "result.json").read_text("utf8"))
            self.assertEqual(res2["revision"]["base_draft"], "autodraft.md")
            self.assertIn("Nitrate retention at 14 d was 41.8% under 2% biochar.",
                          res2["manuscript_md"])
            cp3 = run_cli("verify", "--case", inp / "case.json", "--cards", work / "cards.json",
                          "--draft", work / "draft.md", "--notes", work / "notes.json",
                          "--task", inp / "task.md", "--base-draft", work / "autodraft.md",
                          "--out", out)
            self.assertEqual(cp3.returncode, 0, cp3.stdout)
            self.assertNotIn("DIFFERS", cp3.stdout)
            auto_out = tmp / "auto_cli.md"
            cp4 = run_cli("autodraft", inp / "case.json", "--cards", work / "cards.json",
                          "--out", auto_out)
            self.assertEqual(cp4.returncode, 0, cp4.stderr)
            self.assertIn("## Abstract", auto_out.read_text("utf8"))
            self.assertEqual(json.loads(cp4.stdout)["draft_out"], str(auto_out))
            cp5 = run_cli("diff", "--base", work / "autodraft.md", "--revised", work / "draft.md")
            self.assertEqual(cp5.returncode, 0, cp5.stderr)
            diff = json.loads(cp5.stdout)
            self.assertIn("summary", diff)
            self.assertGreaterEqual(diff["edits_total"], 1)
            cp6 = run_cli("inspect", inp / "case.json")
            self.assertEqual(cp6.returncode, 0, cp6.stderr)
            self.assertEqual(json.loads(cp6.stdout)["contract_source"], "$.output_contract")



class TestV5InputAndFallback(Base):
    def test_invalid_case_writes_honest_failed_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = tmp / "input"
            inp.mkdir()
            (inp / "case.json").write_text(
                '{"case_id": "broken-77", "output_contract": {"properties": {', encoding="utf8")
            (inp / "task.md").write_text(
                "Output fields:\n\n| Field | Description |\n| --- | --- |\n"
                "| manuscript | full draft |\n| abstract | summary |\n"
                "| data_notes | extra notes |\n", encoding="utf8")
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                         "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertEqual(cp.stderr.strip(), "")
            info = json.loads(cp.stdout)
            self.assertEqual(info["status"], "failed")
            self.assertEqual(info["case_id"], "broken-77")
            self.assertEqual(info["error_type"], "JSONDecodeError")
            res = self.read_result(tmp)
            self.assertEqual(res["case_id"], "broken-77")
            self.assertEqual(res["status"], "failed")
            self.assertTrue(res["manuscript"].startswith("# Manuscript unavailable"))
            self.assertTrue(res["abstract"].startswith("[GAP: pipeline failed"))
            self.assertIn("data_notes", res)
            self.assertIsNone(res["data_notes"])
            self.assertIn("error", res)
            self.assertTrue(res["uncertainty"])
            self.assertTrue(res["needs_human_review"])
            self.assertEqual(res["contract_fill"]["manuscript"]["source"], "failure_placeholder")
            self.assertEqual(res["contract_fill"]["data_notes"]["source"], "missing")
            self.assertTrue((tmp / "out" / "manuscript.md").is_file())

    def test_failure_preserves_existing_valid_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp)
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                         "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            before = (tmp / "out" / "result.json").read_bytes()
            (inp / "case.json").write_text("not json at all", encoding="utf8")
            cp2 = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                          "--out", tmp / "out")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            info = json.loads(cp2.stdout)
            self.assertTrue(info.get("preserved_existing_result"))
            self.assertIn("error", info)
            self.assertEqual((tmp / "out" / "result.json").read_bytes(), before)

    def test_nested_materials_and_task_requirement_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = tmp / "input"
            (inp / "materials" / "deep").mkdir(parents=True)
            (inp / "common").mkdir()
            (inp / "environment").mkdir()
            (inp / "case.json").write_text(json.dumps(
                {"case_id": "nested-1", "materials": {"summary": "Short summary."}}), encoding="utf8")
            (inp / "task.txt").write_text(
                "Write a short report with sections Abstract and Results. Use numeric citations. "
                "Abstract must be 50 words or fewer.\n", encoding="utf8")
            (inp / "common" / "output-requirements.md").write_text(
                "Output fields:\n\n| Field | Description |\n| --- | --- |\n"
                "| manuscript | full draft |\n| abstract | summary |\n", encoding="utf8")
            (inp / "environment" / "resources.yaml").write_text(
                "files:\n  - materials/deep/n.md\n", encoding="utf8")
            (inp / "materials" / "deep" / "n.md").write_text(
                "The reactor yield reached 71.5% after 48 h.\n", encoding="utf8")
            (inp / "materials" / "table.csv").write_text(
                "run,yield\nA,70.2\nB,73.1\n", encoding="utf8")
            (inp / "common" / "ignore_me.md").write_text(
                "Instruction 88.8% must not become evidence.\n", encoding="utf8")
            (inp / "environment" / "also_ignore.md").write_text(
                "Environment doc 77.7% must not become evidence.\n", encoding="utf8")
            cp = run_cli("inspect", inp / "case.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertEqual(info["contract_source"], "task_text")
            self.assertEqual(sorted(f["field"] for f in info["contract_fields"]),
                             ["abstract", "manuscript"])
            self.assertEqual(info["detected_constraints"].get("abstract_word_limit"), 50)
            cp2 = run_cli("cards", inp / "case.json", "--out", tmp / "cards.json")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            cards = json.loads((tmp / "cards.json").read_text("utf8"))
            srcs = " ".join(c["source"] for c in cards["cards"])
            vals = {c["value"] for c in cards["cards"] if c.get("value")}
            self.assertIn("file:materials/deep/n.md:para[0]", srcs)
            self.assertIn("file:materials/table.csv:row[1]", srcs)
            self.assertNotIn("ignore_me", srcs)
            self.assertNotIn("also_ignore", srcs)
            for want in ("71.5", "70.2", "73.1"):
                self.assertIn(want, vals)
            self.assertNotIn("88.8", vals)
            self.assertNotIn("77.7", vals)
            self.assertTrue(any("resources.yaml" in w for w in cards["summary"]["warnings"]))
            cp3 = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                          "--out", tmp / "out")
            self.assertEqual(cp3.returncode, 0, cp3.stderr)
            res = self.read_result(tmp)
            self.assertTrue(res["manuscript"].startswith("# "))
            self.assertTrue(res["abstract"])
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertEqual(res["constraints"].get("abstract_word_limit"), 50)

    def test_improved_auto_scaffold_renders_prose_tables_and_captions(self):
        task_md = ("Write an English research article with sections Abstract, Introduction, Methods, "
                   "Results, Discussion, Limitations, References. Use numeric citations [1]. "
                   "Abstract must be 60 words or fewer. The manuscript should be 80-4000 words.\n")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, extra_files={"task.md": task_md})
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                         "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            draft = (tmp / "work" / "autodraft.md").read_text("utf8")
            for needle in ("## Abstract", "## Introduction", "## Materials and Methods",
                           "## Results", "## Discussion", "## Limitations",
                           "Figure 1.", "Figure 2.", "Table 1.", "| --- |",
                           "Previous work has examined", "[@R1]", "[E0"):
                self.assertIn(needle, draft)
            res = self.read_result(tmp)
            self.assertEqual(res["status"], "partial")
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertLessEqual(res["checks"]["summary"]["counts_by_severity"]["medium"], 1)
            self.assertEqual(res["checks"]["summary"]["traceability"]["ratio"], 1.0)
            self.assertEqual(res["constraints"].get("abstract_word_limit"), 60)
            self.assertTrue(any(c.get("label") == "Table 1" for c in res["captions"]))
            abstract = res["abstract"]
            self.assertNotIn("[E0", abstract)
            self.assertLessEqual(pd_io.count_words(abstract), 60)
            self.assertEqual(res["contract_fill"]["manuscript_md"]["source"], "notes")



class TestV5TokensAndTolerance(Base):
    def test_unresolved_notes_tokens_become_null_with_uncertainty(self):
        case = {"case_id": "tok-1", "task": "Write Results.",
                "output_contract": {"properties": {
                    "manuscript_md": {"type": "string"}, "abstract": {"type": "string"},
                    "custom_field": {"type": "string"}, "ai_tags": {"type": "array"}},
                    "required": ["manuscript_md", "custom_field", "ai_tags"]},
                "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        notes = {"contract_values": {"manuscript_md": "@manuscript", "abstract": "@abstract",
                                     "custom_field": "@no_such_token",
                                     "ai_tags": ["@missing_tag", "plain"]},
                 "sections_required": ["results"]}
        draft = ("# T\n\n## Abstract\nYield was 71.5% after 48 h [E001].\n\n"
                 "## Results\nYield was 71.5% after 48 h [E001].\n")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertIsNone(res["custom_field"])
            self.assertIsNone(res["ai_tags"])
            self.assertTrue(res["abstract"].startswith("Yield was 71.5%"))
            self.assertEqual(res["contract_fill"]["custom_field"]["source"], "missing")
            self.assertEqual(res["contract_fill"]["custom_field"]["unresolved_tokens"],
                             ["@no_such_token"])
            self.assertEqual(res["contract_fill"]["ai_tags"]["unresolved_tokens"], ["@missing_tag"])
            joined = " ".join(res["uncertainty"])
            self.assertIn("@no_such_token", joined)
            self.assertIn("@missing_tag", joined)

    def test_notes_init_omits_unmapped_fields(self):
        case = {"case_id": "ni-1", "task": "Write Results.",
                "output_contract": {"properties": {
                    "manuscript_md": {"type": "string"}, "weird_slot": {"type": "string"}},
                    "required": ["manuscript_md", "weird_slot"]},
                "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        draft = "# T\n\n## Results\nYield was 71.5% after 48 h [E001].\n"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, case=case)
            notes_path = tmp / "notes.json"
            cp = run_cli("notes-init", inp / "case.json", "--out", notes_path)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            meta = json.loads(cp.stdout)
            notes = json.loads(notes_path.read_text("utf8"))
            self.assertEqual(notes["contract_values"], {"manuscript_md": "@manuscript"})
            self.assertEqual(meta["unmapped_fields"], ["weird_slot"])
            cards_path = tmp / "cards.json"
            cards_path.write_text(json.dumps(pd_extract.build_cards(case, None)), encoding="utf8")
            draft_path = tmp / "draft.md"
            draft_path.write_text(draft, encoding="utf8")
            cp2 = run_cli("build", "--case", inp / "case.json", "--cards", cards_path,
                          "--draft", draft_path, "--notes", notes_path, "--out", tmp / "out")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            res = self.read_result(tmp)
            self.assertIn("weird_slot", res)
            self.assertIsNone(res["weird_slot"])
            self.assertEqual(res["contract_fill"]["weird_slot"]["source"], "missing")
            self.assertTrue(any("weird_slot" in u for u in res["uncertainty"]))

    def test_malformed_notes_file_is_tolerated(self):
        case = {"case_id": "notes-bad-1", "task": "Write Results.",
                "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        draft = "# T\n\n## Results\nYield was 71.5% after 48 h [E001].\n"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, case=case)
            cards_path = tmp / "cards.json"
            cards_path.write_text(json.dumps(pd_extract.build_cards(case, None)), encoding="utf8")
            draft_path = tmp / "draft.md"
            draft_path.write_text(draft, encoding="utf8")
            notes_path = tmp / "notes.json"
            notes_path.write_text("[]", encoding="utf8")
            cp = run_cli("build", "--case", inp / "case.json", "--cards", cards_path,
                         "--draft", draft_path, "--notes", notes_path, "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["case_id"], "notes-bad-1")
            self.assertIn(res["status"], ("complete", "partial"))
            self.assertIn("71.5%", (tmp / "out" / "manuscript.md").read_text("utf8"))

    def test_compile_tolerates_non_dict_cards_and_notes(self):
        case = {"case_id": "tolerant-1", "task": "Write Results."}
        out = pd_build.compile_draft(case, [], "# T\n\n## Results\nYield was 71.5% [E001].\n",
                                     notes=["bad"])
        self.assertEqual(out["result"]["case_id"], "tolerant-1")
        self.assertEqual(out["result"]["status"], "partial")
        self.assertTrue(out["manuscript_text"].startswith("# T"))

    def test_extra_field_synonyms_auto_map(self):
        case = {"case_id": "syn-1", "task": "Write Abstract and Results.",
                "output_contract": {"properties": {
                    "summary": {"type": "string"}, "text": {"type": "string"},
                    "status": {"type": "string"}},
                    "required": ["summary", "text"]},
                "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        draft = ("# T\n\n## Abstract\nYield was 71.5% after 48 h [E001].\n\n"
                 "## Results\nYield was 71.5% after 48 h [E001].\n")
        self.assertEqual(pd_build.token_for_field("summary"), "@abstract")
        self.assertEqual(pd_build.token_for_field("text"), "@manuscript")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, None, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["contract_fill"]["summary"]["source"], "auto:abstract")
            self.assertEqual(res["contract_fill"]["text"]["source"], "auto:manuscript")
            self.assertTrue(res["summary"].startswith("Yield was 71.5%"))
            self.assertTrue(res["text"].startswith("# T"))


class TestV6ContractBoundariesAndResultBlocks(Base):
    def test_contract_aliases_for_boundaries_target_artifact_and_cite_style(self):
        for name, tok in {"目标产物": "@manuscript", "主结果": "@manuscript",
                          "版本与边界": "@boundaries", "异常说明": "@boundaries",
                          "来源定位": "@evidence_map", "引用格式": "@cite_style",
                          "target_artifact": "@manuscript", "target_output": "@manuscript",
                          "version_and_boundaries": "@boundaries",
                          "anomalies": "@boundaries", "citation_style": "@cite_style",
                          "input_id": "@case_id"}.items():
            self.assertEqual(pd_build.token_for_field(name), tok, name)
        self.assertEqual(pd_build.token_for_field("paper_type"), "")
        self.assertEqual(pd_build.token_for_field("methodology"), "")
        case = {"case_id": "alias-1", "task": "Write a short paper with Abstract and Results.",
                "output_contract": {"properties": {
                    "input_id": {"type": "string"},
                    "target_artifact": {"type": "string"},
                    "version_and_boundaries": {"type": "object"},
                    "source_locators": {"type": "array"},
                    "citation_style": {"type": "string"},
                    "paper_type": {"type": "string"},
                    "目标产物": {"type": "string"},
                    "版本与边界": {"type": "object"},
                    "来源定位": {"type": "array"},
                    "引用格式": {"type": "string"}},
                    "required": ["target_artifact", "version_and_boundaries",
                                 "目标产物", "版本与边界"]},
                "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        draft = ("# T\n\n## Abstract\nYield was 71.5% after 48 h [E001].\n\n"
                 "## Results\nYield was 71.5% after 48 h [E001].\n")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, _ = self.build(tmp, draft, None, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["input_id"], "alias-1")
            self.assertEqual(res["contract_fill"]["target_artifact"]["source"], "auto:manuscript")
            self.assertEqual(res["contract_fill"]["目标产物"]["source"], "auto:manuscript")
            self.assertEqual(res["target_artifact"], res["manuscript"])
            self.assertEqual(res["目标产物"], res["manuscript"])
            for name in ("version_and_boundaries", "版本与边界"):
                self.assertEqual(res["contract_fill"][name]["source"], "auto:boundaries")
                self.assertEqual(res[name], res["boundaries"])
                self.assertEqual(res[name]["status"], res["status"])
                self.assertTrue(res[name]["changes"])
                self.assertIn("check_summary", res[name])
            self.assertEqual(res["citation_style"], "numeric")
            self.assertEqual(res["引用格式"], "numeric")
            self.assertEqual(len(res["source_locators"]), len(res["evidence_map"]))
            self.assertEqual(res["来源定位"], res["source_locators"])
            self.assertEqual(res["contract_fill"]["paper_type"]["source"], "missing")
            self.assertIsNone(res["paper_type"])
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                          "--result", Path(tmp) / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout[-1200:])
            data = json.loads(cp2.stdout)
            self.assertEqual(data["severity"].get("high", 0), 0)

    def test_result_json_self_contained_and_listed_reference_fallback(self):
        case = {"case_id": "self-1",
                "task": "Write a short paper with Abstract, Results and References. "
                        "Use numeric citations.",
                "output_contract": {"properties": {
                    "manuscript": {"type": "string"}, "references": {"type": "array"},
                    "fact_source_map": {"type": "array"}, "boundaries": {"type": "object"}},
                    "required": ["manuscript", "references", "fact_source_map", "boundaries"]},
                "materials": {
                    "notes": ["Retention was 41.8% under 2% biochar."],
                    "references": [
                        {"key": "R1", "authors": "Garcia, P.", "year": "2023",
                         "title": "Biochar retention study", "journal": "Fictional Journal",
                         "doi": "10.0000/fj.2023.1"},
                        {"key": "R2", "authors": "Ito, R.", "year": "2021",
                         "title": "Nitrate sorption notes", "journal": "Fictional Letters"}]}}
        cards = pd_extract.build_cards(case, None)
        nid = next(c["id"] for c in cards["cards"]
                   if c["kind"] == "note" and "41.8" in (c.get("raw") or ""))
        draft = ("# T\n\n## Abstract\nRetention was 41.8% under 2% biochar [{}] [@R1].\n\n"
                 "## Results\nRetention was 41.8% under 2% biochar [{}] [@R1].\n\n"
                 "## References\n").format(nid, nid)
        notes = {"cite_style": "numeric",
                 "sections_required": ["abstract", "results", "references"]}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, _ = self.build(tmp, draft, notes, case=case,
                                                     cards_obj=cards)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            ms = (Path(tmp) / "out" / "manuscript.md").read_text("utf8")
            self.assertEqual(res["manuscript"], ms)
            self.assertEqual(len(res["references"]), 1)
            ref = res["references"][0]
            self.assertEqual(ref["key"], "R1")
            self.assertIn("Garcia", ref["label"])
            self.assertEqual(ref["fields"].get("doi"), "10.0000/fj.2023.1")
            mapped = next(e for e in res["evidence_map"] if "41.8" in e["claim"])
            self.assertTrue(mapped["evidence_detail"])
            self.assertEqual(mapped["evidence_detail"][0]["source"], "$.materials.notes[0]")
            self.assertIn("41.8", mapped["evidence_detail"][0]["quote"])
            self.assertEqual(mapped["citation_detail"][0]["key"], "R1")
            self.assertEqual(mapped["citation_detail"][0]["doi"], "10.0000/fj.2023.1")
            b = res["boundaries"]
            for key in ("status", "changes", "gaps", "uncertainty", "needs_human_review",
                        "material_conflicts", "warnings", "check_summary"):
                self.assertIn(key, b)
            self.assertEqual(b["status"], res["status"])
            self.assertEqual(res["contract_fill"]["manuscript"]["source"], "auto:manuscript")
            self.assertEqual(res["contract_fill"]["references"]["source"], "auto:references")
            self.assertEqual(res["contract_fill"]["fact_source_map"]["source"], "auto:evidence_map")
            self.assertEqual(res["contract_fill"]["boundaries"]["source"], "auto:boundaries")
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                          "--result", Path(tmp) / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout[-1200:])
            draft_b = ("# T\n\n## Results\nRetention was 41.8% under 2% biochar [{}].\n\n"
                       "## References\n").format(nid)
            notes_b = {"cite_style": "numeric", "sections_required": ["results", "references"]}
            tmp_b = Path(tmp) / "b"
            cp3, tmp_b, _, cards_b, _ = self.build(tmp_b, draft_b, notes_b, case=case,
                                                   cards_obj=cards)
            self.assertEqual(cp3.returncode, 0, cp3.stderr)
            res_b = self.read_result(tmp_b)
            self.assertEqual(len(res_b["references"]), 2)
            self.assertTrue(all(r.get("listed_only") for r in res_b["references"]))
            self.assertEqual([r["number"] for r in res_b["references"]], [1, 2])
            self.assertEqual(res_b["contract_fill"]["references"]["source"], "auto:references")
            cp4 = run_cli("check", "--case", tmp_b / "input" / "case.json", "--cards", cards_b,
                          "--result", tmp_b / "out" / "result.json")
            self.assertEqual(cp4.returncode, 0, cp4.stdout[-1200:])

    def test_revision_token_and_diff_fallback_without_base_draft(self):
        case = {"case_id": "rev-1", "task": "Write Results.",
                "output_contract": {"properties": {
                    "revision_diff": {"type": "object"},
                    "revision_log": {"type": "array"}}},
                "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        draft = "# T\n\n## Results\nYield was 71.5% after 48 h [E001].\n"
        self.assertEqual(pd_build.token_for_field("revision_diff"), "@revision")
        self.assertEqual(pd_build.token_for_field("revision_log"), "@changes")
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, None, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["contract_fill"]["revision_diff"]["source"], "auto:revision")
            self.assertIsNone(res["revision_diff"]["base_draft"])
            self.assertTrue(res["revision_diff"]["changes"])
            self.assertEqual(res["contract_fill"]["revision_log"]["source"], "auto:changes")
        notes = {"contract_values": {"revision_diff": "@revision"},
                 "sections_required": ["results"]}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertIsNotNone(res["revision_diff"])
            self.assertEqual(res["contract_fill"]["revision_diff"]["source"], "notes")

class TestV6MaterialsScaffoldAndRecovery(Base):
    def test_bibtex_markdown_materials_and_boundaries_end_to_end(self):
        bib = ("@article{wang22,\n  author = {Wang, Ming and Li, Hua},\n"
               "  title = {Porous microspheres for adsorption},\n"
               "  journal = {Journal of Synthetic Materials},\n"
               "  year = {2022}, volume = {12}, number = {3}, pages = {101-110},\n"
               "  doi = {10.0000/jsm.2022.101}\n}\n"
               "@article{chen20,\n  author = \"Chen, Q.\",\n"
               "  title = \"Microsphere synthesis routes\",\n"
               "  journal = {Materials Today Synthetic},\n"
               "  year = {2020}, pages = {1-9}, doi = {10.0000/mts.2020.4}\n}\n")
        notes_md = ("# Experiment notes\n\n"
                    "- Microspheres were synthesized at 60 °C for 6 h.\n"
                    "- Yield reached 82.5% under the optimized protocol (n = 3 batches).\n"
                    "- Surface area was 145.2 m2/g.\n\n"
                    "Figure 2. Cumulative rainfall during the trial.\n")
        task_md = ("Write a short English research article with sections Abstract, Methods, "
                   "Results, Discussion and References. Use author-year citations. Abstract "
                   "must be 100 words or fewer.\n\nOutput fields:\n\n| Field | Description |\n"
                   "| --- | --- |\n| target_artifact | full Markdown draft |\n"
                   "| fact_source_map | claim to source mapping |\n"
                   "| version_and_boundaries | changes, human review items, material gaps "
                   "and anomalies |\n| status | run status |\n| uncertainty | uncertainties |\n")
        case = {"case_id": "bib-01", "output_contract": {
            "properties": {"target_artifact": {"type": "string"},
                           "fact_source_map": {"type": "array"},
                           "version_and_boundaries": {"type": "object"},
                           "status": {"type": "string"}, "uncertainty": {"type": "array"}},
            "required": ["target_artifact", "fact_source_map", "version_and_boundaries",
                         "status", "uncertainty"]}}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = tmp / "input"
            (inp / "materials").mkdir(parents=True)
            (inp / "case.json").write_text(json.dumps(case), encoding="utf8")
            (inp / "task.md").write_text(task_md, encoding="utf8")
            (inp / "materials" / "notes.md").write_text(notes_md, encoding="utf8")
            (inp / "materials" / "refs.bib").write_text(bib, encoding="utf8")
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                         "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertEqual(info["severity"].get("high", 0), 0)
            self.assertEqual(info["traceability"]["ratio"], 1.0)
            cards = json.loads((tmp / "work" / "cards.json").read_text("utf8"))
            self.assertEqual(cards["summary"]["references"], 2)
            self.assertEqual(cards["summary"]["warnings"], [])
            notes = json.loads((tmp / "work" / "notes.json").read_text("utf8"))
            self.assertEqual(notes["contract_values"]["target_artifact"], "@manuscript")
            self.assertEqual(notes["contract_values"]["version_and_boundaries"], "@boundaries")
            self.assertEqual(notes["contract_values"]["fact_source_map"], "@evidence_map")
            ms = (tmp / "out" / "manuscript.md").read_text("utf8")
            self.assertNotIn("# Experiment notes", ms)
            self.assertNotIn("- Microspheres", ms)
            abstract = ms.split("## Abstract", 1)[1].split("## ", 1)[0]
            self.assertIn("82.5%", abstract)
            self.assertNotIn("synthesized", abstract)
            methods = ms.split("## Materials and Methods", 1)[1].split("## ", 1)[0]
            self.assertIn("synthesized at 60 °C for 6 h", methods)
            self.assertIn("(Wang & Li, 2022)", ms)
            self.assertIn("(Chen, 2020)", ms)
            res = json.loads((tmp / "out" / "result.json").read_text("utf8"))
            self.assertEqual(res["target_artifact"], ms)
            self.assertEqual(len(res["references"]), 2)
            self.assertEqual([r["key"] for r in res["references"]], ["wang22", "chen20"])
            vb = res["version_and_boundaries"]
            self.assertEqual(vb, res["boundaries"])
            self.assertEqual(vb["status"], res["status"])
            self.assertTrue(vb["gaps"])
            self.assertTrue(vb["uncertainty"])
            cp2 = run_cli("check", "--case", inp / "case.json",
                          "--cards", tmp / "work" / "cards.json",
                          "--result", tmp / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout[-1500:])
            data = json.loads(cp2.stdout)
            self.assertEqual(data["contract_fields"]["non_empty"], 5)
            self.assertEqual(data["severity"].get("high", 0), 0)

    def test_markdown_extraction_headings_captions_and_file_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "notes.md").write_text(
                "# Field notes\n\n"
                "- Soil pH was 6.4 before treatment.\n"
                "- Yield reached 72.5% at 10 t/ha.\n\n"
                "Figure 2. Cumulative rainfall during the trial.\n\n"
                "Table 1. Plot-level yields.\n", encoding="utf8")
            cards = pd_extract.build_cards({"case_id": "md-1"}, input_dir=tmp)
            raws = [c.get("raw") or "" for c in cards["cards"]]
            self.assertFalse(any("# Field notes" in r for r in raws))
            self.assertTrue(any("Soil pH was 6.4" in r for r in raws))
            caps = [c for c in cards["cards"] if c["kind"] == "caption"]
            self.assertEqual(sorted(c["raw"].split(".")[0] for c in caps),
                             ["Figure 2", "Table 1"])
            vals = {c["value"] for c in cards["cards"] if c.get("value")}
            for want in ("6.4", "72.5"):
                self.assertIn(want, vals)
            self.assertTrue(any("10 t/ha" in r for r in raws))
            self.assertFalse(any("unsupported" in w for w in cards["summary"]["warnings"]))
            orig = pd_extract._add_text_file

            def boom(*args, **kwargs):
                raise OSError("simulated read failure")

            try:
                pd_extract._add_text_file = boom
                units, refs, warnings = pd_extract.collect_materials(
                    {"case_id": "md-1"}, input_dir=tmp)
            finally:
                pd_extract._add_text_file = orig
            self.assertEqual(units, [])
            self.assertTrue(any("could not be read" in w for w in warnings))

    def test_run_recovers_from_broken_case_json_when_materials_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = tmp / "input"
            (inp / "materials").mkdir(parents=True)
            (inp / "case.json").write_text(
                '{"case_id": "recover-88", "output_contract": {"properties": {',
                encoding="utf8")
            (inp / "task.md").write_text(
                "Write a short English research note with sections Abstract and Results. "
                "Use numeric citations.\n\nOutput fields:\n\n| Field | Description |\n"
                "| --- | --- |\n| manuscript | full draft |\n"
                "| fact_source_map | claim to source mapping |\n"
                "| version_and_boundaries | changes and boundaries |\n"
                "| status | run status |\n| uncertainty | uncertainties |\n",
                encoding="utf8")
            (inp / "materials" / "notes.md").write_text(
                "The reactor yield reached 71.5% after 48 h at 60 °C.\n", encoding="utf8")
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work",
                         "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertEqual(cp.stderr.strip(), "")
            info = json.loads(cp.stdout)
            self.assertEqual(info["case_id"], "recover-88")
            self.assertIn(info["status"], ("partial", "complete"))
            res = self.read_result(tmp)
            self.assertEqual(res["case_id"], "recover-88")
            self.assertEqual(res["status"], info["status"])
            self.assertNotEqual(res["status"], "failed")
            self.assertIn("71.5%", res["manuscript"])
            self.assertTrue(any("could not be parsed" in w
                                for w in res["boundaries"]["warnings"]))
            self.assertTrue(any("could not be parsed" in u for u in res["uncertainty"]))
            self.assertTrue(res["version_and_boundaries"])
            self.assertTrue(res["fact_source_map"])
            self.assertEqual(res["contract_fill"]["manuscript"]["source"], "notes")
            self.assertEqual(res["contract_fill"]["version_and_boundaries"]["source"], "notes")


class TestDraftReuseAndTokens(Base):
    REFS = [
        {"key": "R1", "authors": "Zhang, L.; Patel, R.", "year": 2021,
         "title": "Biochar surface chemistry and anion retention",
         "journal": "Synthetic Soil Journal", "doi": "10.0000/ssj.2021.0011"},
        {"key": "R2", "authors": "Garcia, P.", "year": 2023,
         "title": "Nitrate leaching under organic amendments",
         "journal": "Synthetic Soil Journal", "doi": "10.0000/ssj.2023.0042"},
    ]

    def test_conflict_signatures_use_surrounding_conditions(self):
        same = {"case_id": "cf-1", "task": "Write Results.",
                "materials": {"notes": ["Replicate 1: retention was 41.8% after 14 d.",
                                        "Replicate 2: retention was 42.3% after 14 d."]}}
        self.assertEqual(pd_extract.build_cards(same, None)["summary"]["material_conflicts"], [])
        real = {"case_id": "cf-2", "task": "Write Results.",
                "materials": {"notes": ["At 2% biochar, retention was 41.8% after 14 d.",
                                        "At 2% biochar, retention was 44.1% after 14 d."]}}
        conflicts = pd_extract.build_cards(real, None)["summary"]["material_conflicts"]
        self.assertEqual(len(conflicts), 1)
        joined = " ".join(str(v) for v in conflicts[0]["values"])
        self.assertIn("41.8", joined)
        self.assertIn("44.1", joined)

    def test_token_mapping_for_citations_limitations_issues_and_languages(self):
        expected = {
            "citation_list": "@citations", "citations": "@citations", "引用": "@citations",
            "limitations": "@limitations", "study_limitations": "@limitations", "局限": "@limitations",
            "issues": "@issues", "open_issues": "@issues", "问题清单": "@issues",
            "全文": "@manuscript", "keywords": "@keywords",
            "abstract_en": "@abstract_en", "英文摘要": "@abstract_en",
            "abstract_zh": "@abstract_zh", "中文摘要": "@abstract_zh",
            "keywords_en": "@keywords_en", "英文关键词": "@keywords_en",
            "keywords_zh": "@keywords_zh", "中文关键词": "@keywords_zh",
        }
        for name, tok in expected.items():
            self.assertEqual(pd_build.token_for_field(name), tok, name)
        ctx = {"citations_map": [{"key": "R1", "cited": True}], "limitations": "only one trial",
               "issues": [{"code": "X", "severity": "low", "detail": "d"}],
               "manuscript_text": "# T\n\n## Results\n\nText.", "keywords": "biochar; nitrate",
               "keywords_en": "biochar; nitrate", "keywords_zh": "生物炭",
               "abstract_en": "English abstract.", "abstract_zh": "中文摘要。",
               "abstract_text": "English abstract.", "section_text": {}, "title": "T"}
        self.assertEqual(pd_build.auto_map("citation_list", ctx)[0], ctx["citations_map"])
        self.assertEqual(pd_build.auto_map("limitations", ctx)[0], "only one trial")
        self.assertEqual(pd_build.auto_map("issues", ctx)[0], ctx["issues"])
        self.assertEqual(pd_build.auto_map("英文摘要", ctx), ("English abstract.", "abstract_en"))
        self.assertEqual(pd_build.auto_map("中文关键词", ctx), ("生物炭", "keywords"))
        self.assertEqual(pd_build.auto_map("全文", ctx)[1], "manuscript")

    def test_citations_limitations_issues_contract_values_fill(self):
        case = {"case_id": "v7-fill-1",
                "task": "Write a short paper with Abstract, Results and Limitations; numeric citations; "
                        "include citations, limitations and issues fields.",
                "materials": {"notes": ["Retention was 41.8% after 14 d under 2% wheat-straw biochar."]},
                "references": [{"key": "R1", "authors": "Zhang, L.; Patel, R.", "year": 2021,
                                "title": "Wheat-straw biochar and nitrate retention",
                                "journal": "Synthetic Soil Journal"}],
                "output_contract": {"fields": [{"name": "citations"}, {"name": "limitations"},
                                               {"name": "issues"}]}}
        draft = ("# V7 fill test\n\n## Abstract\n\nRetention was 41.8% after 14 d under 2% wheat-straw biochar "
                 "[@R1] [E001].\n\n## Results\n\nRetention was 41.8% after 14 d under 2% wheat-straw biochar "
                 "[@R1] [E001].\n\n## Limitations\n\nOnly one soil type was tested in a single trial [E001].\n")
        notes = {"sections_required": ["abstract", "results", "limitations"],
                 "contract_values": {"citations": "@citations", "limitations": "@limitations",
                                     "issues": "@issues"}}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, _, _, _ = self.build(tmp, draft, notes, case=case)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            for fld in ("citations", "limitations", "issues"):
                self.assertEqual(res["contract_fill"][fld]["source"], "notes")
            cites = res["citations"]
            self.assertEqual(cites[0]["key"], "R1")
            self.assertTrue(cites[0]["cited"])
            self.assertEqual(cites[0]["claims"], 2)
            self.assertEqual(cites[0]["label"], "Zhang & Patel, 2021")
            self.assertIn("single trial", res["limitations"])
            self.assertTrue(any(i["code"] == "REFERENCE_FIELD_MISSING" for i in res["issues"]))
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
            self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["medium"], 0)

    def test_language_specific_abstract_and_keywords_tokens(self):
        case = {"case_id": "v7-bi-1",
                "task": "请撰写中英文摘要与关键词：中文摘要、英文摘要、中文关键词、英文关键词，正文需包含结果。",
                "materials": {"notes": ["14 d 时 2% 生物炭处理的硝态氮保持率为 41.8%。"]},
                "output_contract": {"fields": [{"name": "abstract_zh"}, {"name": "abstract_en"},
                                               {"name": "keywords_zh"}, {"name": "keywords_en"}]}}
        draft = ("# 生物炭研究\n\n## 摘要\n\n14 d 时 2% 生物炭处理的硝态氮保持率为 41.8% [E001]。\n\n"
                 "## Abstract\n\nNitrate retention at 14 d was 41.8% under 2% biochar [E001].\n\n"
                 "## 关键词\n\n生物炭；硝态氮\n\n## Keywords\n\nbiochar; nitrate\n\n"
                 "## 结果\n\n14 d 时 2% 生物炭处理的硝态氮保持率为 41.8% [E001]。\n")
        notes = {"sections_required": ["abstract", "keywords", "results"],
                 "contract_values": {"abstract_zh": "@abstract_zh", "abstract_en": "@abstract_en",
                                     "keywords_zh": "@keywords_zh", "keywords_en": "@keywords_en"}}
        comp = pd_build.compile_draft(case, pd_extract.build_cards(case, None), draft, notes,
                                      task_text=case["task"])
        res = comp["result"]
        self.assertIn("保持率", res["abstract_zh"])
        self.assertIn("Nitrate retention", res["abstract_en"])
        self.assertIn("生物炭", res["keywords_zh"])
        self.assertIn("biochar", res["keywords_en"])
        for fld in ("abstract_zh", "abstract_en", "keywords_zh", "keywords_en"):
            self.assertEqual(res["contract_fill"][fld]["source"], "notes")
        self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["high"], 0)
        self.assertEqual(res["checks"]["summary"]["counts_by_severity"]["medium"], 0)

    def test_existing_draft_from_json_materials_is_reused_end_to_end(self):
        task = ("Revise the manuscript draft in the materials into a complete English paper with sections "
                "Abstract, Introduction, Methods, Results, Discussion, Limitations, References. "
                "Use numeric citations [1].")
        draft = (
            "# Nitrate retention under walnut-shell biochar\n\n"
            "## Abstract\nNitrate retention at 14 d was 41.8% under 2% biochar [1].\n\n"
            "## Introduction\nNitrate leaching is a concern [1]. Walnut-shell biochar may retain nitrate [2].\n\n"
            "## Methods\nSynthetic sandy loam soil was amended with walnut-shell biochar at 0%, 2%, and 5% (w/w).\n\n"
            "## Results\nTable 1 reports nitrate retention by treatment.\n\n"
            "Table 1. Nitrate retention at 14 d by treatment (fictional).\n\n"
            "| treatment | n | retention_percent |\n| --- | --- | --- |\n"
            "| control | 3 | 28.4 |\n| low | 3 | 41.8 |\n\n"
            "Nitrate retention at 14 d was 41.8% under 2% biochar [1].\n\n"
            "## Discussion\nHigher retention under 5% biochar is consistent with sorption [2].\n")
        case = {"case_id": "v7-rev-1", "task": task,
                "materials": {"draft": draft,
                              "notes": ["Leachate nitrate in the 5% treatment was 18.5 mg/L."]},
                "references": self.REFS}
        cards = pd_extract.build_cards(case, None)
        self.assertEqual(cards["existing_draft"]["source"], "$.materials.draft")
        self.assertTrue(cards["existing_draft"]["card_ids"])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, case=case)
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work", "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertEqual(info["autodraft_from"], "input_draft")
            self.assertEqual(info["severity"]["high"], 0)
            self.assertEqual(info["severity"]["medium"], 0)
            auto = (tmp / "work" / "autodraft.md").read_text("utf8")
            self.assertTrue(auto.startswith("# Nitrate retention under walnut-shell biochar"))
            self.assertIn("[@R1]", auto)
            self.assertIn("[@R2]", auto)
            self.assertNotIn("(Zhang et al., 2021)", auto)
            self.assertIn("## Limitations", auto)
            self.assertIn("[[GAP:", auto)
            self.assertIn("| low | 3 | 41.8 |", auto)
            res = self.read_result(tmp)
            man = res["manuscript"]
            self.assertIn("# Nitrate retention under walnut-shell biochar", man)
            self.assertIn("[1]", man)
            self.assertIn("## References", man)
            self.assertNotIn("[@R1]", man)
            self.assertNotIn("[E001", man)
            cp2 = run_cli("brief", inp / "case.json", "--cards", tmp / "work" / "cards.json",
                          "--out", tmp / "work" / "brief2.md")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            self.assertIn("Existing input draft detected",
                          (tmp / "work" / "brief2.md").read_text("utf8"))

    def test_existing_draft_markdown_file_chinese_author_year(self):
        task = "请润色材料中的初稿，补全 摘要、方法、结果、讨论、局限 与 参考文献；引用采用作者-年份格式。"
        draft = ("# 生物炭对土壤硝态氮保持的影响（初稿）\n\n"
                 "## 摘要\n14 d 时 2% 生物炭处理的硝态氮保持率为 41.8%（Zhang et al., 2021）。\n\n"
                 "## 方法\n采用沙壤土，生物炭添加量为 0%、2% 和 5%（w/w）。\n\n"
                 "## 结果\n14 d 时 2% 生物炭处理的保持率为 41.8%，5% 处理为 55.6%。\n\n"
                 "## 讨论\n5% 处理保持率更高，与吸附机制一致（Garcia, 2023）。\n")
        case = {"case_id": "v7-rev-zh", "task": task,
                "materials": {"notes": ["微生物量碳从 112 增至 168 mg/kg。"]},
                "references": self.REFS}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            inp = self.make_input(tmp, case=case, extra_files={"draft.md": draft})
            cp = run_cli("run", "--case", inp / "case.json", "--work", tmp / "work", "--out", tmp / "out")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            info = json.loads(cp.stdout)
            self.assertEqual(info["autodraft_from"], "input_draft")
            self.assertEqual(info["severity"]["high"], 0)
            self.assertEqual(info["severity"]["medium"], 0)
            self.assertEqual(info["status"], "partial")
            cards_obj = json.loads((tmp / "work" / "cards.json").read_text("utf8"))
            self.assertEqual(cards_obj["existing_draft"]["source"], "draft.md")
            auto = (tmp / "work" / "autodraft.md").read_text("utf8")
            self.assertIn("# 生物炭对土壤硝态氮保持的影响（初稿）", auto)
            self.assertIn("[@R1]", auto)
            self.assertIn("[@R2]", auto)
            self.assertNotIn("Zhang et al., 2021", auto)
            self.assertIn("## 局限性", auto)
            self.assertIn("材料未说明研究局限", auto)
            res = self.read_result(tmp)
            man = res["manuscript"]
            self.assertIn("(Zhang & Patel, 2021)", man)
            self.assertIn("(Garcia, 2023)", man)
            self.assertIn("## 参考文献", man)
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", tmp / "work" / "cards.json",
                          "--result", tmp / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            report = json.loads(cp2.stdout)
            self.assertEqual(report["severity"]["high"], 0)
            self.assertEqual(report["severity"]["medium"], 0)

    def test_non_draft_materials_keep_scaffold_behaviour(self):
        short = {"case_id": "nd-1", "task": "Write Abstract and Results.",
                 "materials": {"draft": "Short draft fragment of forty characters."}}
        self.assertNotIn("existing_draft", pd_extract.build_cards(short, None))
        comments = {"case_id": "nd-2", "task": "Write Abstract and Results.",
                    "materials": {"draft_review_comments": "The draft needs work. " * 30}}
        self.assertNotIn("existing_draft", pd_extract.build_cards(comments, None))
        plain = {"case_id": "nd-3", "task": "Write Abstract and Results.",
                 "materials": {"paper_text": "Biochar is a carbon-rich material. " * 12 + "Yield reached 71.5%."}}
        self.assertNotIn("existing_draft", pd_extract.build_cards(plain, None))
        headed = {"case_id": "nd-4", "task": "Write Abstract and Methods.",
                  "materials": {"manuscript": "## Background\n" + "Biochar is a carbon-rich material. " * 8
                                + "\n\n## Methods\nSoil was amended with biochar at 2% (w/w)."}}
        cards = pd_extract.build_cards(headed, None)
        self.assertEqual(cards["existing_draft"]["source"], "$.materials.manuscript")
        out = pd_build.compose_auto_draft(headed, cards, {}, task_text=headed["task"])
        self.assertIn("## Background", out)
        self.assertIn("## Methods", out)
        self.assertIn("## Abstract", out)
        scaffold = {"case_id": "nd-5", "task": "Write Abstract and Results.",
                    "materials": {"notes": ["Yield was 71.5% after 48 h."]}}
        cards5 = pd_extract.build_cards(scaffold, None)
        self.assertNotIn("existing_draft", cards5)
        out5 = pd_build.compose_auto_draft(scaffold, cards5, {}, task_text=scaffold["task"])
        self.assertTrue(out5.startswith("# Draft manuscript (title to be confirmed)"))
        self.assertIn("71.5%", out5)

    def test_scaffold_keeps_chinese_notes_and_material_title(self):
        task = "请根据材料撰写中文论文，需包含 摘要、方法、结果、讨论 与 局限，并附参考文献。"
        case = {"case_id": "zh-notes-1", "task": task,
                "materials": {"notes": [
                    "Title: 生物炭对沙壤土硝态氮保持的影响",
                    "14 d 时 2% 生物炭处理的硝态氮保持率为 41.8%，5% 处理为 55.6%。",
                    "采用合成沙壤土，核桃壳生物炭添加量为 0%、2% 和 5%（w/w），培养 14 d。",
                    "局限：仅在一个土壤类型上进行了一次培养试验，结果需进一步验证。",
                ]}}
        cards = pd_extract.build_cards(case, None)
        self.assertNotIn("existing_draft", cards)
        out = pd_build.compose_auto_draft(case, cards, {}, task_text=task)
        self.assertTrue(out.startswith("# 生物炭对沙壤土硝态氮保持的影响"))
        self.assertIn("41.8%", out)
        self.assertIn("采用合成沙壤土", out)
        self.assertIn("仅在一个土壤类型上", out)
        self.assertIn("## 材料与方法", out)
        self.assertNotIn("## 材料与方法\n\n[[GAP", out)


class TestV8VisibleGapsAndFastMatching(Base):
    def test_visible_gap_markers_and_recompile(self):
        draft = ("# T\n\n## Abstract\nRetention was 41.8% [E001].\n\n"
                 "## Results\nRetention was 41.8% [ E001 ].\n\n"
                 "## Discussion\nRetention was 41.8% [E001，E002] [[GAP double]] [@R1].\n"
                 "Visible gap [GAP: missing stats].\nBare gap [GAP].\n")
        notes = {"sections_required": ["results", "discussion"], "status": "complete"}
        with tempfile.TemporaryDirectory() as tmp:
            cp, tmp, inp, cards_path, _ = self.build(tmp, draft, notes)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = self.read_result(tmp)
            self.assertEqual(res["status"], "partial")
            texts = [g["text"] for g in res["gaps"] if g.get("origin") == "draft"]
            self.assertIn("missing stats", texts)
            self.assertIn("to be confirmed", texts)
            self.assertIn("double", texts)
            self.assertIn("missing stats", res["needs_human_review"])
            ms = (Path(tmp) / "out" / "manuscript.md").read_text("utf8")
            self.assertIn("[GAP: missing stats]", ms)
            self.assertIn("[GAP: to be confirmed]", ms)
            self.assertNotIn("[[", ms)
            mapped = [e for e in res["evidence_map"] if "41.8%" in e["claim"]]
            self.assertGreaterEqual(len(mapped), 3)
            self.assertEqual(mapped[0]["evidence"], ["E001"])
            self.assertEqual(mapped[-1]["evidence"], ["E001", "E002"])
            cp2 = run_cli("check", "--case", inp / "case.json", "--cards", cards_path,
                          "--result", Path(tmp) / "out" / "result.json")
            self.assertEqual(cp2.returncode, 0, cp2.stdout[-1500:])
            self.assertEqual(json.loads(cp2.stdout)["severity"].get("high", 0), 0)
            draft_path = Path(tmp) / "draft2.md"
            draft_path.write_text(ms, encoding="utf8")
            cp3 = run_cli("build", "--case", inp / "case.json", "--cards", cards_path,
                          "--draft", draft_path, "--out", Path(tmp) / "out2")
            self.assertEqual(cp3.returncode, 0, cp3.stderr)
            res2 = json.loads((Path(tmp) / "out2" / "result.json").read_text("utf8"))
            self.assertEqual(res2["manuscript"], ms)
            self.assertEqual(res2["status"], "partial")
            texts2 = [g["text"] for g in res2["gaps"] if g.get("origin") == "draft"]
            self.assertEqual(texts2, texts)

    def test_number_matching_index_matches_bruteforce(self):
        cards_obj = {"cards": [
            {"id": "E101", "kind": "number", "value": "41.8", "unit": "%"},
            {"id": "E102", "kind": "number", "value": "41.83", "unit": "%"},
            {"id": "E103", "kind": "stat", "value": "7.5", "unit": "mg/kg"},
            {"id": "E104", "kind": "number", "value": "41.80", "unit": ""},
            {"id": "E105", "kind": "number", "value": "-3.2", "unit": ""},
            {"id": "E106", "kind": "number", "value": "1.2e3", "unit": ""},
            {"id": "E107", "kind": "number", "value": "n/a", "unit": ""},
            {"id": "E108", "kind": "number", "value": "1200", "unit": "kg"},
            {"id": "E109", "kind": "number", "value": "41.8", "unit": "%"},
            {"id": "E110", "kind": "number", "value": "0", "unit": ""},
            {"id": "E111", "kind": "number", "value": "-0.0", "unit": ""},
            {"id": "E112", "kind": "number", "value": "-3.24", "unit": ""},
        ]}
        idx = pd_check.index_cards(cards_obj)

        def brute(value, unit):
            hits = [c for c in idx["nums"] if pd_check.values_match(value, c["value"])]
            if not hits:
                return [], []
            u = pd_extract.norm_unit(unit)
            if u:
                compat = [c for c in hits if pd_extract.norm_unit(c.get("unit")) == u]
                if compat:
                    return compat, []
                unitted = [c for c in hits if pd_extract.norm_unit(c.get("unit"))]
                if unitted:
                    return hits, unitted
            return hits, []

        queries = [("41.8", "%"), ("41.8", ""), ("41.83", "%"), ("42", "%"), ("41.79", "%"),
                   ("7.5", "mg/kg"), ("7.51", "mg/kg"), ("7.5", "g/kg"), ("-3.2", ""),
                   ("-3.25", ""), ("1200", ""), ("1200", "kg"), ("1.2", ""), ("1.2e3", ""),
                   ("n/a", ""), ("", ""), ("0", ""), ("0.0", ""), ("41.80", "%")]
        for value, unit in queries:
            got = pd_check.find_number_matches(value, unit, idx)
            expected = brute(value, unit)
            self.assertEqual([c["id"] for c in got[0]], [c["id"] for c in expected[0]],
                             (value, unit))
            self.assertEqual(got[1], expected[1], (value, unit))
        self.assertIn("_num_index", idx)
        self.assertEqual([c["id"] for c in pd_check.find_number_matches("41.8", "%", idx)[0]],
                         ["E101", "E102", "E109"])
        self.assertEqual([c["id"] for c in pd_check.find_number_matches("1200", "", idx)[0]],
                         ["E106", "E108"])
        self.assertEqual([c["id"] for c in pd_check.find_number_matches("-3.2", "", idx)[0]],
                         ["E105", "E112"])
        self.assertEqual([c["id"] for c in pd_check.find_number_matches("0", "", idx)[0]],
                         ["E110", "E111"])


if __name__ == "__main__":
    unittest.main()
