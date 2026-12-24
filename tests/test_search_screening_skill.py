"""Regression tests for the search-screening skill (stdlib only, offline).

Run from the repository root:
    python -B -m unittest discover -s tests -p test_search_screening_skill.py -v
"""
from __future__ import annotations

import copy
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "search-screening"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
sys.path.insert(0, str(SCRIPTS))

import ss_core as core  # noqa: E402
import ss_verify as verify_mod  # noqa: E402
import screen as screen_mod  # noqa: E402


def run_cli(*args, timeout=120):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / "screen.py")] + [str(a) for a in args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=timeout,
    )


def write_json(directory, name, obj):
    p = Path(directory) / name
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


Q = "Does digital cognitive behavioral therapy improve sleep outcomes in adults with chronic insomnia?"
INC = ["adults with chronic insomnia", "digital cognitive behavioral therapy", "randomized controlled trials"]
EXC = ["animal studies"]

ABS_GOOD = (
    "Chronic insomnia affects many adults. In this randomized controlled trial, 240 adults with chronic insomnia "
    "were assigned to digital cognitive behavioral therapy or usual care. Digital cognitive behavioral therapy "
    "significantly improved sleep outcomes (insomnia severity index -7.2 points, p<0.001) at 8 weeks compared with usual care. "
    "Adults in the intervention arm also reported better sleep efficiency and quality of life."
)
ABS_POP = (
    "Adolescents with sleeplessness were randomized in this trial of digital cognitive behavioral therapy versus usual care. "
    "Digital cognitive behavioral therapy improved sleep outcomes in the adolescent sample, with sleeplessness severity improving by 6.1 points."
)
ABS_DESIGN = (
    "We conducted an observational cohort study of digital cognitive behavioral therapy for chronic insomnia in adults. "
    "Participants completed sleep diaries over 12 weeks; sleep outcomes improved in those using digital cognitive behavioral therapy."
)
ABS_REVIEW = (
    "This systematic review and meta-analysis examined digital cognitive behavioral therapy for chronic insomnia in adults. "
    "Pooled results from randomized controlled trials show improvements in sleep outcomes; heterogeneity was moderate."
)
ABS_ANIMAL = (
    "In a mouse model of chronic insomnia, an animal model of sleep disturbance, digital cognitive behavioral therapy was simulated. "
    "This randomized controlled trial in animals assessed sleep outcomes after digital cognitive behavioral therapy."
)
ABS_OLD = (
    "This randomized controlled trial enrolled 200 adults with chronic insomnia and tested digital cognitive behavioral therapy. "
    "Digital cognitive behavioral therapy improved sleep outcomes compared with usual care in adults."
)
ABS_OFF = (
    "Hypertension is common in older adults. We tested a digital reminder system for blood pressure control in a randomized controlled trial. "
    "Systolic blood pressure improved with the reminder system; sleep and insomnia were not assessed."
)

REC_A = {
    "id": "A",
    "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial",
    "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/a",
    "authors": ["Alice Smith"], "type": "journal article",
}


def crit_case():
    """Structured criteria case covering core / P4 / P5 / R3 / EX1 / EX2 / EX3."""
    candidates = [
        dict(REC_A),
        {"id": "B", "title": "Digital cognitive behavioral therapy for sleeplessness in adolescents: a randomized controlled trial",
         "abstract": ABS_POP, "year": 2021, "venue": "Adolescent Health", "doi": "10.1000/b",
         "authors": ["Bob Lee"], "type": "journal article"},
        {"id": "C", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: an observational cohort study",
         "abstract": ABS_DESIGN, "year": 2022, "venue": "Behavioral Sleep", "doi": "10.1000/c",
         "authors": ["Carol Ng"], "type": "journal article"},
        {"id": "D", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a systematic review and meta-analysis",
         "abstract": ABS_REVIEW, "year": 2023, "venue": "Sleep Reviews", "doi": "10.1000/d",
         "authors": ["Dan Wu"], "type": "review"},
        {"id": "E", "title": "Digital cognitive behavioral therapy for chronic insomnia: an animal model randomized controlled trial",
         "abstract": ABS_ANIMAL, "year": 2021, "venue": "Animal Sleep", "doi": "10.1000/e",
         "authors": ["Eve Tan"], "type": "journal article"},
        {"id": "F", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial conducted in 2012",
         "abstract": ABS_OLD, "year": 2012, "venue": "Sleep", "doi": "10.1000/f",
         "authors": ["Frank Ho"], "type": "journal article"},
        {"id": "G", "title": "Digital reminders for hypertension control in older adults: a randomized controlled trial",
         "abstract": ABS_OFF, "year": 2020, "venue": "Cardiology", "doi": "10.1000/g",
         "authors": ["Grace Li"], "type": "journal article"},
    ]
    return {
        "case_id": "crit-struct", "research_question": Q,
        "criteria": {"include": INC, "exclude": EXC},
        "time_range": {"start": 2015, "end": 2025},
        "candidates": candidates,
    }


def annotation_case():
    candidates = [
        dict(REC_A),
        {"id": "B", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial with smartphone reminders and nurse support",
         "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/b2",
         "authors": ["Bob Lee"], "type": "journal article"},
        {"id": "C", "title": "Digital cognitive behavioral therapy for chronic insomnia in mice: an animal model experiment",
         "abstract": ABS_ANIMAL, "year": 2021, "venue": "Animal Sleep", "doi": "10.1000/e",
         "authors": ["Eve Tan"], "type": "journal article"},
        {"id": "D", "title": "Digital cognitive behavioral therapy for chronic insomnia in working adults: a randomized controlled trial of sleep outcomes",
         "abstract": ABS_GOOD, "year": 2022, "venue": "Sleep", "doi": "10.1000/d2",
         "authors": ["Dan Wu"], "type": "journal article"},
        {"id": "E", "title": "Digital cognitive behavioral therapy for chronic insomnia in older adults: a randomized controlled trial evaluating sleep and mood",
         "abstract": ABS_GOOD, "year": 2022, "venue": "Sleep", "doi": "10.1000/e2",
         "authors": ["Eve Tan"], "type": "journal article"},
    ]
    return {
        "case_id": "annotations", "research_question": Q,
        "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
        "candidates": candidates,
        "screening_annotations": [
            {"record_id": "A", "reviewer": "alice", "decision": "include"},
            {"record_id": "A", "reviewer": "bob", "decision": "include"},
            {"record_id": "B", "reviewer": "alice", "decision": "include"},
            {"record_id": "B", "reviewer": "bob", "decision": "exclude", "note": "population mismatch"},
            {"record_id": "C", "reviewer": "alice", "decision": "include"},
            {"record_id": "D", "reviewer": "alice", "decision": "exclude"},
            {"record_id": "E", "reviewer": "alice", "decision": "maybe"},
            {"record_id": "GHOST", "reviewer": "alice", "decision": "include"},
        ],
    }


def duplicate_case():
    pre = {"id": "X-pre", "title": "Digital CBT for insomnia in adults: randomized trial", "abstract": ABS_GOOD,
           "year": 2022, "venue": "medRxiv", "doi": "10.1101/2022.01.01.001",
           "authors": ["Alice Smith"], "type": "preprint"}
    pub = {"id": "A-pub", "title": "Digital CBT for insomnia in adults: randomized trial",
           "year": 2023, "venue": "Journal of Sleep", "doi": "10.1000/xyz",
           "authors": ["Alice Smith"], "type": "journal article"}
    dup = {"id": "X-dup", "title": "Same sleep trial exported twice from database B",
           "year": 2023, "doi": "https://doi.org/10.1000/XYZ.", "authors": ["Alice Smith"]}
    return {
        "case_id": "duplicates", "research_question": Q,
        "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
        "candidates": [pre, pub, dup],
    }


def cjk_case():
    return {
        "case_id": "cjk", "research_question": "数字化认知行为疗法能否改善成人慢性失眠的睡眠结局？",
        "纳入标准": ["成人慢性失眠患者", "数字化认知行为疗法", "随机对照试验"],
        "排除标准": ["动物实验"], "time_range": "2015-2025",
        "candidates": [
            {"id": "z1", "title": "数字化认知行为疗法治疗成人慢性失眠：随机对照试验",
             "abstract": "本研究为随机对照试验，纳入成人慢性失眠患者，评估数字化认知行为疗法对睡眠结局的改善作用。",
             "year": 2021, "venue": "睡眠医学"},
            {"id": "z2", "title": "慢性失眠的动物实验：数字化认知行为疗法模型研究",
             "abstract": "本研究为动物实验，评估数字化认知行为疗法对慢性失眠动物模型睡眠结局的影响。",
             "year": 2020, "venue": "实验睡眠"},
            {"id": "z3", "title": "降压药治疗高血压的随机对照试验",
             "abstract": "本研究评估降压药对高血压患者的疗效，与失眠无关。",
             "year": 2021, "venue": "心血管"},
        ],
    }


def title_only_case():
    return {
        "caseId": "title-only",
        "researchQuestion": "Does digital cognitive behavioral therapy improve sleep outcomes in adults with chronic insomnia?",
        "inclusionCriteria": INC, "exclusionCriteria": EXC, "publicationYearRange": "2015-2025",
        "records": [
            {"recordId": "t1", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial", "publicationYear": 2021, "venue": "Sleep"},
            {"recordId": "t2", "title": "Digital cognitive behavioral therapy for insomnia in mice", "publicationYear": 2021, "venue": "Lab"},
            {"recordId": "t3", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a qualitative interview study", "publicationYear": 2022},
            {"recordId": "t4", "title": "Hypertension management in older adults", "publicationYear": 2020},
        ],
    }


class SearchScreeningSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.tmp = Path(cls._tmp.name)
        cls.demo_dir = cls.tmp / "demo"
        cls.demo_proc = run_cli("demo", cls.demo_dir)
        cls.result_path = cls.demo_dir / "result.json"
        cls.result = json.loads(cls.result_path.read_text(encoding="utf-8"))
        cls.verification = json.loads((cls.demo_dir / "verification.json").read_text(encoding="utf-8"))
        cls.comparison = json.loads((cls.demo_dir / "comparison.json").read_text(encoding="utf-8"))
        cls.naive = json.loads((cls.demo_dir / "naive_result.json").read_text(encoding="utf-8"))
        cls.demo_case = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        cls.gold = json.loads((ASSETS / "demo_gold.json").read_text(encoding="utf-8"))
        cls.by_id = {r["id"]: r for r in cls.result["screened_records"]}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # ---- layout & documentation ----

    def test_skill_layout_limits_and_metadata(self):
        expected = [
            "SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt", "LICENSE.txt", "agents/openai.yaml",
            "references/rules.md", "references/contract.md",
            "scripts/ss_core.py", "scripts/ss_verify.py", "scripts/screen.py",
            "assets/demo_case.json", "assets/demo_gold.json",
            "assets/minimal_case.json", "assets/minimal_result_example.json",
            "assets/review_template.csv",
            "references/annotation_guide.md", "references/changelog.md",
        ]
        for rel in expected:
            self.assertTrue((SKILL / rel).is_file(), rel)
        files = [p for p in SKILL.rglob("*") if p.is_file()]
        self.assertGreaterEqual(len(files), 2)
        self.assertLessEqual(len(files), 50)
        forbidden = {".pyc", ".pyo", ".jsonl", ".zip", ".png", ".jpg", ".jpeg", ".pdf", ".docx", ".pptx", ".xlsx"}
        total = 0
        for p in files:
            self.assertFalse(p.is_symlink(), str(p))
            self.assertNotIn("__pycache__", p.parts)
            self.assertNotIn(p.suffix.lower(), forbidden)
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, str(p))
            data.decode("utf-8")
            total += len(data)
        self.assertLessEqual(total, 2 * 1024 * 1024)

        skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        head = skill_md.split("---\n", 2)[1]
        self.assertIn("name: search-screening", head)
        self.assertRegex(head, r"description:\s*\"[^\"]{20,}\"")

        url_lines = (SKILL / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(url_lines, [
            "https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-screening",
            "SKILL.md",
        ])
        license_text = (SKILL / "LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("Copyright (c) 2026 Ynotfound", license_text)
        sub = (SKILL / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(heading, sub)
        self.assertIn("自造样例，不代表官方评分", sub)
        openai_yaml = (SKILL / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn("display_name:", openai_yaml)
        self.assertIn("default_prompt:", openai_yaml)
        self.assertIn("search-screening", openai_yaml)
        self.assertIn("自造样例，不代表官方评分", skill_md)

    # ---- demo end-to-end ----

    def test_demo_runs_and_verifies_all_checks(self):
        self.assertEqual(self.demo_proc.returncode, 0, self.demo_proc.stderr)
        self.assertTrue(self.verification["ok"], self.verification.get("errors"))
        self.assertEqual(len(self.verification["checks"]), 19)
        self.assertTrue(all(c["ok"] for c in self.verification["checks"]))
        for name in ("result.json", "verification.json", "comparison.json", "naive_result.json"):
            self.assertTrue((self.demo_dir / name).is_file(), name)
        self.assertTrue(self.result["pipeline_completed"])
        self.assertEqual(self.result["status"], "partial")
        self.assertEqual(self.result["summary"], {
            "input_records": 26, "unique_records": 23, "merged_duplicates": 3,
            "kept": 12, "core": 8, "method": 2, "background": 2,
            "pending": 4, "excluded": 7, "version_groups": 2, "conflicts": 1,
            "missing_abstract": 2, "missing_year": 2, "preprint_records": 1,
            "linked_report_groups": 1,
        })
        self.assertEqual(self.result["input"]["filename"], "demo_case.json")
        self.assertIsNone(self.result["input"]["path"])
        self.assertEqual(len(self.result["input"]["sha256"]), 64)

    def test_demo_labels_match_synthetic_gold_and_metrics(self):
        gold = self.gold["labels"]
        self.assertEqual(set(self.by_id), set(gold))
        for rid, label in gold.items():
            self.assertEqual(self.by_id[rid]["label"], label, rid)
            self.assertEqual(self.by_id[rid]["decision"], core.LABEL_DECISION[label], rid)
        metrics = core.evaluate(self.result, self.gold)
        for key in ("decision_accuracy", "label_accuracy", "label_accuracy_screened",
                    "top_k_precision", "duplicates_resolved"):
            self.assertEqual(metrics[key], 1.0, key)
        self.assertEqual(metrics["top_k_precision"], 1.0)
        self.assertAlmostEqual(metrics["top_k_recall"], 0.75, places=4)
        self.assertAlmostEqual(metrics["pending_rate"], 0.1739, places=4)

    def test_demo_ranking_top_k_tiers_and_ties(self):
        expected = [
            (1, "P01", "core", "G01"), (2, "D1-PUB", "core", "G02"), (3, "R2", "core", "G03"),
            (4, "R1", "core", "G04"), (5, "P04", "core", "G05"), (6, "P02", "core", "G06"),
            (7, "P03", "core", "G07"), (8, "D2-A", "core", "G08"), (9, "P06", "method", "G09"),
            (10, "P05", "method", "G10"), (11, "P07", "background", "G11"), (12, "P08", "background", "G12"),
        ]
        got = [(r["rank"], r["id"], r["label"], r["tie_group"]) for r in self.result["ranking"]]
        self.assertEqual(got, expected)
        self.assertEqual(self.result["top_k"], 6)
        self.assertEqual(self.result["top_k_source"], "case.top_k")
        self.assertEqual(self.result["top_k_ids"], ["P01", "D1-PUB", "R2", "R1", "P04", "P02"])
        self.assertEqual([e["id"] for e in self.result["top_k_entries"]], self.result["top_k_ids"])
        scores = [r["score"] for r in self.result["ranking"]]
        self.assertEqual(scores[:6], [89.46, 88.11, 87.55, 85.55, 84.89, 84.85])
        # tier is primary: within each tier scores are non-increasing
        tiers = {"core": 0, "method": 1, "background": 2}
        labels = [r["label"] for r in self.result["ranking"]]
        self.assertEqual(labels, sorted(labels, key=lambda x: tiers[x]))
        for tier in ("core", "method", "background"):
            tier_scores = [r["score"] for r in self.result["ranking"] if r["label"] == tier]
            self.assertEqual(tier_scores, sorted(tier_scores, reverse=True), tier)
        self.assertGreater(self.by_id["P07"]["score"], self.by_id["P06"]["score"])
        self.assertEqual(self.result["handoff"]["k"], 6)
        for r in self.result["ranking"]:
            self.assertIn(r["label"], ("core", "method", "background"))
            self.assertEqual(r["decision"], "keep")
            self.assertTrue(r["reasons"])
            self.assertTrue(r["evidence"])

    def test_demo_duplicates_conflicts_and_linked_reports(self):
        self.assertEqual(self.by_id["D1-PRE"]["merged_into"], "D1-PUB")
        self.assertEqual(self.by_id["D1-X"]["merged_into"], "D1-PUB")
        self.assertEqual(self.by_id["D2-B"]["merged_into"], "D2-A")
        for rid in ("D1-PRE", "D1-X", "D2-B"):
            self.assertEqual(self.by_id[rid]["decision"], "merged")
            self.assertEqual(self.by_id[rid]["label"], "duplicate")
            self.assertEqual([r["rule"] for r in self.by_id[rid]["reasons"]], ["M1"])
            self.assertIsNone(self.by_id[rid]["score"])
        self.assertEqual(self.by_id["D1-PRE"]["duplicate_relation"], "preprint_of_published")
        self.assertEqual(self.by_id["D1-X"]["duplicate_relation"], "duplicate_record_same_doi")
        groups = {g["representative"]: g for g in self.result["duplicates"]["groups"]}
        self.assertEqual(set(groups), {"D1-PUB", "D2-A"})
        self.assertEqual({m["id"] for m in groups["D1-PUB"]["members"]}, {"D1-PRE", "D1-X"})
        self.assertEqual({m["id"] for m in groups["D2-A"]["members"]}, {"D2-B"})
        self.assertIn("annotation_agrees", self.by_id["D1-PUB"]["flags"])
        self.assertIn("R5", [r["rule"] for r in self.by_id["D1-PUB"]["reasons"]])

        self.assertEqual(self.by_id["P16"]["decision"], "pending")
        self.assertIn("annotation_conflict", self.by_id["P16"]["flags"])
        self.assertIn("P6", [r["rule"] for r in self.by_id["P16"]["reasons"]])
        conflict_items = self.result["conflicts"]["items"]
        self.assertEqual([c["record_id"] for c in conflict_items], ["P16"])
        self.assertEqual(conflict_items[0]["action"], "escalated_to_pending")
        self.assertEqual(len(self.result["conflicts"]["items"]), self.result["summary"]["conflicts"])

        self.assertEqual(len(self.result["linked_reports"]), 1)
        self.assertEqual(self.result["linked_reports"][0]["trial_id"], "NCT04123456")
        self.assertEqual(self.result["linked_reports"][0]["record_ids"], ["R1", "R2"])
        # R1 and R2 are linked, not merged
        self.assertEqual(self.by_id["R1"]["decision"], "keep")
        self.assertEqual(self.by_id["R2"]["decision"], "keep")

    def test_demo_missing_metadata_pending_and_exclusions(self):
        self.assertEqual([r["rule"] for r in self.by_id["P13"]["reasons"]], ["P1"])
        self.assertIn("missing_abstract", self.by_id["P13"]["flags"])
        self.assertEqual(self.by_id["P14"]["label"], "pending")
        self.assertIn("P2", [r["rule"] for r in self.by_id["P14"]["reasons"]])
        self.assertIn("missing_year", self.by_id["P14"]["flags"])
        self.assertEqual(self.by_id["P15"]["label"], "pending")
        self.assertIn("P1", [r["rule"] for r in self.by_id["P15"]["reasons"]])
        self.assertEqual([p["id"] for p in self.result["pending"]], ["P16", "P14", "P13", "P15"])
        self.assertEqual([p["review_priority"] for p in self.result["pending"]], [1, 2, 3, 4])
        self.assertEqual(self.result["handoff"]["human_review_ids"], ["P16", "P14", "P13", "P15"])
        self.assertEqual([x["id"] for x in self.result["handoff"]["review_queue"]],
                         ["P16", "P14", "P13", "P15"])

        for rid in ("P09", "P10", "P17", "P18", "P19"):
            self.assertEqual(self.by_id[rid]["label"], "excluded", rid)
            self.assertIn("EX1", [r["rule"] for r in self.by_id[rid]["reasons"]], rid)
            self.assertTrue(self.by_id[rid]["exclusion_hits"], rid)
        self.assertGreaterEqual(len(self.by_id["P10"]["exclusion_hits"]), 2)
        self.assertEqual(self.by_id["P11"]["label"], "excluded")
        self.assertEqual([r["rule"] for r in self.by_id["P11"]["reasons"]], ["EX2"])
        self.assertIn("out_of_time_range", self.by_id["P11"]["flags"])
        self.assertEqual(self.by_id["P12"]["label"], "excluded")
        self.assertEqual([r["rule"] for r in self.by_id["P12"]["reasons"]], ["EX3"])
        for rid in ("P09", "P10", "P11", "P12", "P17", "P18", "P19"):
            self.assertEqual(self.by_id[rid]["decision"], "exclude")

    def test_demo_evidence_quotes_are_exact_slices(self):
        records, _meta = core.normalize_candidates(self.demo_case)
        raw_by_id = {r["id"]: r for r in records}
        total = 0
        for row in self.result["screened_records"]:
            for ev in row.get("evidence", []):
                total += 1
                src = raw_by_id[ev["record_id"]]
                field_value = src.get(ev["field"]) or ""
                if isinstance(field_value, (list, tuple)):
                    field_value = "; ".join(str(x) for x in field_value)
                s, e = ev["start"], ev["end"]
                self.assertIsInstance(s, int)
                self.assertIsInstance(e, int)
                self.assertEqual(field_value[s:e], ev["quote"], (row["id"], ev))
                self.assertTrue(ev["quote"].strip())
                self.assertLessEqual(len(ev["quote"]), 220)
        self.assertGreater(total, 30)
        steps = [s["action"] for s in self.result["evidence_log"]["steps"]]
        self.assertEqual(steps, ["read_input", "interpret_criteria", "collect_fixture_opinions",
                                 "deduplicate", "screen_and_score", "rank_and_handoff"])
        self.assertTrue(self.result["evidence_log"]["deterministic"])
        self.assertEqual(self.result["evidence_log"]["query"], self.demo_case["research_question"])

    def test_demo_comparison_beats_naive_baseline(self):
        comp = self.comparison
        self.assertTrue(comp["synthetic"])
        self.assertIn("SYNTHETIC", comp["note"])
        skill = comp["skill_metrics"]
        naive = comp["naive_title_keyword_metrics"]
        self.assertEqual(skill, core.evaluate(self.result, self.gold))
        self.assertEqual(naive, core.evaluate(self.naive, self.gold))
        self.assertEqual(skill["decision_accuracy"], 1.0)
        self.assertAlmostEqual(naive["decision_accuracy"], 0.4615, places=4)
        self.assertAlmostEqual(naive["label_accuracy"], 0.3077, places=4)
        self.assertAlmostEqual(naive["top_k_recall"], 0.25, places=4)
        self.assertAlmostEqual(naive["top_k_precision"], 0.3333, places=4)
        self.assertEqual(naive["duplicates_resolved"], 0.0)
        self.assertEqual(naive["conflicts_escalated"], 0.0)
        for key in ("decision_accuracy", "label_accuracy", "label_accuracy_screened",
                    "top_k_recall", "top_k_precision", "duplicates_resolved", "conflicts_escalated"):
            self.assertGreater(skill[key], naive[key], key)
        self.assertEqual(comp["verification_ok"], True)

    # ---- output contract ----

    def test_output_contract_aliases_missing_field_and_verify(self):
        case = {
            "case_id": "contract", "query": Q,
            "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
            "candidates": [dict(REC_A)],
            "output_contract": {
                "case_id": "string", "query": "string", "custom_metric": "number",
                "candidates": "list",
                "ranking": {"fields": ["rank", "id", "score", "label", "reasons", "evidence"]},
            },
        }
        result = core.run_pipeline(case)
        check = result["output_contract_check"]
        self.assertEqual(check["required_fields"], ["case_id", "query", "custom_metric", "candidates"])
        self.assertEqual(check["missing_from_result"], ["custom_metric"])
        self.assertEqual(check["nested_checks"]["ranking"], {"checked": True, "missing": []})
        self.assertEqual([a["field"] for a in check["aliased_fields"]], ["query", "candidates"])
        self.assertEqual(result["query"], result["research_question"])
        self.assertIs(result["candidates"], result["screened_records"])
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("custom_metric" in w for w in result["warnings"]))
        self.assertFalse(verify_mod.verify_result(case, result)["ok"])
        report = verify_mod.verify_result(case, result)
        self.assertTrue(any("output_contract_fields_present" in e for e in report["errors"]))
        # agent fills the required field using existing data, keeping all original fields
        filled = copy.deepcopy(result)
        filled["custom_metric"] = len(filled["ranking"])
        filled["status"] = "complete"
        self.assertTrue(verify_mod.verify_result(case, filled)["ok"])

    # ---- deterministic & tamper ----

    def test_determinism_and_filename_only_input(self):
        raw = (ASSETS / "demo_case.json").read_bytes()
        case = json.loads(raw.decode("utf-8"))
        text = raw.decode("utf-8")
        r1 = core.run_pipeline(copy.deepcopy(case), case_path="demo_case.json", input_bytes=text)
        r2 = core.run_pipeline(copy.deepcopy(case), case_path="demo_case.json", input_bytes=text)
        d1 = json.dumps(r1, ensure_ascii=False, sort_keys=True)
        d2 = json.dumps(r2, ensure_ascii=False, sort_keys=True)
        self.assertEqual(d1, d2)
        out_a = self.tmp / "det_a.json"
        out_b = self.tmp / "det_b.json"
        p1 = run_cli("run", ASSETS / "demo_case.json", out_a)
        p2 = run_cli("run", ASSETS / "demo_case.json", out_b)
        self.assertEqual(p1.returncode, 0, p1.stderr)
        self.assertEqual(p2.returncode, 0, p2.stderr)
        self.assertEqual(out_a.read_bytes(), out_b.read_bytes())

        other = self.tmp / "other-name.json"
        shutil.copyfile(ASSETS / "demo_case.json", other)
        out_c = self.tmp / "det_c.json"
        p3 = run_cli("run", other, out_c)
        self.assertEqual(p3.returncode, 0, p3.stderr)
        rc = json.loads(out_c.read_text(encoding="utf-8"))
        ra = json.loads(out_a.read_text(encoding="utf-8"))
        self.assertEqual(rc["input"]["filename"], "other-name.json")
        self.assertEqual(rc["input"]["sha256"], ra["input"]["sha256"])
        self.assertEqual(rc["ranking"], ra["ranking"])
        self.assertEqual(rc["screened_records"], ra["screened_records"])
        self.assertNotIn("\\", json.dumps(rc["input"], ensure_ascii=False))
        self.assertNotIn("/", json.dumps(rc["input"], ensure_ascii=False))

    def test_verify_detects_tampering(self):
        tampered = copy.deepcopy(self.result)
        tampered["ranking"][0]["label"] = "method"
        tampered["ranking"][0]["score"] = 1.0
        report = verify_mod.verify_result(self.demo_case, tampered)
        self.assertFalse(report["ok"])
        names = {c["name"] for c in report["checks"] if not c["ok"]}
        self.assertIn("ranking_entries_consistent_with_screened_records", names)
        self.assertIn("ranking_tier_and_score_non_increasing", names)
        bad_path = write_json(self.tmp, "tampered.json", tampered)
        proc = run_cli("verify", ASSETS / "demo_case.json", bad_path)
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["errors"])

        ev_tampered = copy.deepcopy(self.result)
        for row in ev_tampered["screened_records"]:
            if row.get("evidence"):
                row["evidence"][0]["quote"] = "NOT IN SOURCE"
                break
        report2 = verify_mod.verify_result(self.demo_case, ev_tampered)
        self.assertFalse(report2["ok"])
        self.assertTrue(any("evidence_quotes_exact_slices" in e for e in report2["errors"]))

        label_tampered = copy.deepcopy(self.result)
        label_tampered["screened_records"][0]["label"] = "excluded"
        report3 = verify_mod.verify_result(self.demo_case, label_tampered)
        self.assertFalse(report3["ok"])
        names3 = {c["name"] for c in report3["checks"] if not c["ok"]}
        self.assertIn("per_record_labels_scores_reasons_match_recompute", names3)
        self.assertIn("labels_and_decisions_valid", names3)

    # ---- edge cases & synthetic scenarios ----

    def test_empty_candidates_is_honest_and_verifiable(self):
        case = {"case_id": "empty-case", "research_question": Q, "include_criteria": INC,
                "exclude_criteria": EXC, "time_range": "2015-2025", "candidates": []}
        result = core.run_pipeline(case)
        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["summary"]["input_records"], 0)
        self.assertEqual(result["ranking"], [])
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["excluded"], [])
        self.assertEqual(result["top_k_ids"], [])
        self.assertEqual(result["uncertainty"]["level"], "unknown")
        self.assertEqual(result["handoff"]["human_review_ids"], [])
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])
        missing = self.tmp / "does-not-exist.json"
        proc = run_cli("run", missing, self.tmp / "out.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not found", proc.stdout)

    def test_structured_criteria_population_design_review_and_hard_exclusions(self):
        case = crit_case()
        result = core.run_pipeline(case)
        rows = {r["id"]: r for r in result["screened_records"]}
        self.assertEqual([r["rule"] for r in rows["A"]["reasons"]], ["R1"])
        self.assertEqual(rows["A"]["label"], "core")
        self.assertEqual([r["rule"] for r in rows["B"]["reasons"]], ["P4"])
        self.assertEqual(rows["B"]["label"], "pending")
        self.assertEqual([r["rule"] for r in rows["C"]["reasons"]], ["P5"])
        self.assertEqual(rows["C"]["label"], "method")
        self.assertEqual([r["rule"] for r in rows["D"]["reasons"]], ["R3"])
        self.assertEqual(rows["D"]["label"], "background")
        self.assertIn("EX1", [r["rule"] for r in rows["E"]["reasons"]])
        self.assertEqual(rows["E"]["label"], "excluded")
        self.assertEqual([r["rule"] for r in rows["F"]["reasons"]], ["EX2"])
        self.assertIn("out_of_time_range", rows["F"]["flags"])
        self.assertEqual([r["rule"] for r in rows["G"]["reasons"]], ["EX3"])
        self.assertEqual(rows["G"]["label"], "excluded")
        # method ranks before background even when background score is higher
        self.assertEqual([(r["rank"], r["id"], r["label"]) for r in result["ranking"]],
                         [(1, "A", "core"), (2, "C", "method"), (3, "D", "background")])
        self.assertGreater(rows["D"]["score"], rows["C"]["score"])
        interp = result["criteria_interpretation"]
        self.assertEqual(interp["time_range"]["start"], 2015)
        self.assertEqual(interp["time_range"]["end"], 2025)
        self.assertTrue(all(interp["groups_present"].values()))
        self.assertEqual(interp["research_question"], Q)
        self.assertEqual(result["status"], "partial")
        self.assertIn("B", result["handoff"]["human_review_ids"])
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_conflicting_annotations_escalate_and_agreement_bonus(self):
        case = annotation_case()
        result = core.run_pipeline(case)
        rows = {r["id"]: r for r in result["screened_records"]}
        self.assertEqual(rows["A"]["label"], "core")
        self.assertIn("annotation_agrees", rows["A"]["flags"])
        self.assertIn("R5", [r["rule"] for r in rows["A"]["reasons"]])
        self.assertEqual(rows["B"]["label"], "pending")
        self.assertIn("annotation_conflict", rows["B"]["flags"])
        self.assertIn("P6", [r["rule"] for r in rows["B"]["reasons"]])
        self.assertEqual(rows["C"]["label"], "excluded")
        self.assertIn("annotation_disagrees", rows["C"]["flags"])
        self.assertIn("P7", [r["rule"] for r in rows["C"]["reasons"]])
        self.assertEqual(rows["D"]["label"], "pending")
        self.assertIn("annotation_disagrees", rows["D"]["flags"])
        self.assertIn("P7", [r["rule"] for r in rows["D"]["reasons"]])
        self.assertEqual(rows["E"]["label"], "pending")
        self.assertIn("annotation_uncertain", rows["E"]["flags"])
        self.assertIn("P8", [r["rule"] for r in rows["E"]["reasons"]])
        self.assertEqual([r["id"] for r in result["ranking"]], ["A"])
        self.assertEqual([p["id"] for p in result["pending"]], ["B", "D", "E"])
        conflict_by_id = {c["record_id"]: c for c in result["conflicts"]["items"]}
        self.assertEqual(conflict_by_id["B"]["action"], "escalated_to_pending")
        self.assertEqual(conflict_by_id["C"]["issue"], "fixture_keep_vs_hard_exclusion")
        self.assertEqual(len(result["unmatched_annotations"]), 1)
        self.assertEqual(result["unmatched_annotations"][0]["record_id"], "GHOST")
        self.assertTrue(any("unknown record ids" in w for w in result["warnings"]))
        self.assertEqual(result["uncertainty"]["level"], "high")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_duplicate_versions_representative_enrichment_and_order_independence(self):
        case = duplicate_case()
        result = core.run_pipeline(case)
        rows = {r["id"]: r for r in result["screened_records"]}
        # published record is representative even though it lacks an abstract
        self.assertEqual(rows["A-pub"]["decision"], "keep")
        self.assertEqual(rows["A-pub"]["label"], "core")
        self.assertEqual(rows["X-pre"]["merged_into"], "A-pub")
        self.assertEqual(rows["X-pre"]["duplicate_relation"], "preprint_of_published")
        self.assertEqual(rows["X-dup"]["merged_into"], "A-pub")
        self.assertEqual(rows["X-dup"]["duplicate_relation"], "duplicate_record_same_doi")
        self.assertEqual(rows["A-pub"]["evidence_origin"].get("abstract"), "X-pre")
        self.assertEqual(rows["A-pub"]["version_note"], "published_version_selected_preprint_merged")
        self.assertEqual(rows["A-pub"]["merged_record_ids"], ["X-pre", "X-dup"] and rows["A-pub"]["merged_record_ids"])
        self.assertEqual(set(rows["A-pub"]["merged_record_ids"]), {"X-pre", "X-dup"})
        self.assertEqual([r["id"] for r in result["ranking"]], ["A-pub"])
        group = result["duplicates"]["groups"][0]
        self.assertEqual(group["representative"], "A-pub")
        self.assertEqual({m["id"] for m in group["members"]}, {"X-pre", "X-dup"})
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

        reversed_case = copy.deepcopy(case)
        reversed_case["candidates"] = list(reversed(reversed_case["candidates"]))
        result2 = core.run_pipeline(reversed_case)
        rows2 = {r["id"]: r for r in result2["screened_records"]}
        self.assertEqual([(r["rank"], r["id"], r["score"]) for r in result2["ranking"]],
                         [(r["rank"], r["id"], r["score"]) for r in result["ranking"]])
        for rid in ("A-pub", "X-pre", "X-dup"):
            self.assertEqual(rows2[rid]["decision"], rows[rid]["decision"], rid)
            self.assertEqual(rows2[rid]["label"], rows[rid]["label"], rid)
            self.assertEqual(rows2[rid]["merged_into"], rows[rid]["merged_into"], rid)
        self.assertTrue(verify_mod.verify_result(reversed_case, result2)["ok"])

    def test_equal_score_records_share_tie_group_with_stable_order(self):
        case = {
            "case_id": "ties", "research_question": Q,
            "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
            "candidates": [
                {"id": "R2-tie", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial of sleep outcomes",
                 "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/t2",
                 "authors": ["Bob Lee"], "type": "journal article"},
                {"id": "R1-tie", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial",
                 "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/t1",
                 "authors": ["Alice Smith"], "type": "journal article"},
            ],
        }
        result = core.run_pipeline(case)
        ranking = result["ranking"]
        self.assertEqual([(r["rank"], r["id"], r["score"], r["tie_group"]) for r in ranking],
                         [(1, "R1-tie", 93.65, "G01"), (2, "R2-tie", 93.65, "G01")])
        self.assertEqual(result["duplicates"]["groups"], [])
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_top_k_default_and_cli_override(self):
        case = crit_case()
        result = core.run_pipeline(case)
        self.assertEqual(result["top_k"], 10)
        self.assertEqual(result["top_k_source"], "default")
        self.assertEqual(result["top_k_ids"], ["A", "C", "D"])
        case_path = write_json(self.tmp, "crit.json", case)
        out_path = self.tmp / "crit_top1.json"
        proc = run_cli("run", case_path, out_path, "--top-k", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(res["top_k"], 1)
        self.assertEqual(res["top_k_source"], "cli_override")
        self.assertEqual(res["top_k_ids"], ["A"])
        vproc = run_cli("verify", case_path, out_path)
        self.assertEqual(vproc.returncode, 0, vproc.stdout)
        self.assertTrue(json.loads(vproc.stdout)["ok"])

    def test_missing_abstract_year_and_malformed_records(self):
        case = {
            "case_id": "malformed", "research_question": Q,
            "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
            "candidates": [
                None, "junk",
                {"title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial",
                 "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/x"},
                {"id": "x", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: randomized controlled trial",
                 "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/x1"},
                {"id": "x", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: randomized controlled trial",
                 "abstract": ABS_GOOD, "year": 2021, "venue": "Sleep", "doi": "10.1000/x2"},
            ],
        }
        result = core.run_pipeline(case)
        rows = result["screened_records"]
        self.assertEqual(len(rows), 5)
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[:2], ["rec-001", "rec-002"])
        self.assertIn("x", ids)
        self.assertIn("x__dup2", ids)
        by_id = {r["id"]: r for r in rows}
        for rid in ("rec-001", "rec-002"):
            self.assertEqual(by_id[rid]["label"], "pending")
            self.assertIn("malformed_record", by_id[rid]["flags"])
            self.assertIn("P1", [r["rule"] for r in by_id[rid]["reasons"]])
        self.assertIn("duplicate_input_id", by_id["x__dup2"]["flags"])
        self.assertTrue(any("not an object" in w for w in result["warnings"]))
        self.assertEqual(result["status"], "partial")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

        missing = {
            "case_id": "missing-meta", "research_question": Q,
            "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
            "candidates": [
                {"id": "noabs", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial", "year": 2021},
                {"id": "noyear", "title": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial of sleep and mood outcomes", "abstract": ABS_GOOD},
            ],
        }
        r2 = core.run_pipeline(missing)
        m = {r["id"]: r for r in r2["screened_records"]}
        self.assertEqual(m["noabs"]["label"], "pending")
        self.assertIn("P1", [r["rule"] for r in m["noabs"]["reasons"]])
        self.assertEqual(m["noyear"]["label"], "pending")
        self.assertIn("P2", [r["rule"] for r in m["noyear"]["reasons"]])
        self.assertEqual(m["noyear"]["missing_fields"], ["authors", "doi", "venue", "year"])
        self.assertEqual(r2["summary"]["missing_abstract"], 1)
        self.assertEqual(r2["summary"]["missing_year"], 1)
        self.assertTrue(verify_mod.verify_result(missing, r2)["ok"])

    def test_cjk_input_screens_with_chinese_keys(self):
        case = cjk_case()
        result = core.run_pipeline(case)
        rows = {r["id"]: r for r in result["screened_records"]}
        self.assertEqual(rows["z1"]["label"], "core")
        self.assertEqual([r["rule"] for r in rows["z1"]["reasons"]], ["R1"])
        self.assertEqual(rows["z2"]["label"], "excluded")
        self.assertIn("EX1", [r["rule"] for r in rows["z2"]["reasons"]])
        self.assertEqual(rows["z3"]["label"], "excluded")
        self.assertEqual([r["rule"] for r in rows["z3"]["reasons"]], ["EX3"])
        self.assertEqual([r["id"] for r in result["ranking"]], ["z1"])
        self.assertEqual(result["research_question"], case["research_question"])
        self.assertEqual(result["top_k"], 10)
        self.assertTrue(result["criteria_interpretation"]["time_range"]["start"] == 2015)
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_title_only_corpus_uses_relaxed_mode_with_capped_confidence(self):
        case = title_only_case()
        result = core.run_pipeline(case)
        rows = {r["id"]: r for r in result["screened_records"]}
        self.assertEqual(rows["t1"]["label"], "core")
        self.assertEqual(rows["t2"]["label"], "method")
        self.assertEqual(rows["t3"]["label"], "method")
        self.assertEqual(rows["t4"]["label"], "excluded")
        self.assertIn("title_only_evidence", rows["t1"]["flags"])
        for r in rows.values():
            self.assertLessEqual(r["confidence"], 0.55, r["id"])
            self.assertFalse(r["opinions"])
        self.assertTrue(any("title_only_mode" in w for w in result["warnings"]))
        self.assertTrue(any(i["issue"] == "title_only_corpus" for i in result["uncertainty"]["items"]))
        self.assertEqual(result["status"], "partial")
        self.assertEqual([r["id"] for r in result["ranking"]], ["t1", "t3", "t2"])
        self.assertEqual(result["top_k"], 10)
        self.assertEqual(result["top_k_source"], "default")
        self.assertEqual(result["input"]["candidate_container"], "records")
        self.assertEqual(result["criteria_interpretation"]["time_range"]["start"], 2015)
        self.assertEqual(result["criteria_interpretation"]["time_range"]["end"], 2025)
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    # ---- CLI behaviour ----

    def test_cli_inspect_verify_and_error_exit_codes(self):
        proc = run_cli("inspect", ASSETS / "demo_case.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["case_id"], "search-demo-synth-01")
        self.assertEqual(info["candidate_container"], "candidates")
        self.assertEqual(info["candidate_count"], 26)
        self.assertEqual(info["top_k"], {"k": 6, "source": "case.top_k"})
        self.assertEqual(info["output_contract"]["required_fields"],
                         ["case_id", "research_question", "ranking", "candidates", "summary",
                          "status", "uncertainty", "evidence_log"])
        self.assertEqual(info["annotations"]["unmatched"], 0)
        self.assertEqual(info["field_coverage"]["abstract"], 24)

        bad = self.tmp / "broken.json"
        bad.write_text("{not valid json", encoding="utf-8")
        p_bad = run_cli("inspect", bad)
        self.assertEqual(p_bad.returncode, 2)
        err = json.loads(p_bad.stdout)
        self.assertFalse(err["ok"])
        self.assertIn("not valid JSON", err["error"])

        p_missing_case = run_cli("run", self.tmp / "nope.json", self.tmp / "o.json")
        self.assertEqual(p_missing_case.returncode, 2)
        self.assertIn("not found", p_missing_case.stdout)

        p_missing_result = run_cli("verify", ASSETS / "demo_case.json", self.tmp / "nope-result.json")
        self.assertEqual(p_missing_result.returncode, 2)
        self.assertIn("not found", p_missing_result.stdout)

        p_ok = run_cli("verify", ASSETS / "demo_case.json", self.result_path)
        self.assertEqual(p_ok.returncode, 0, p_ok.stdout)
        payload = json.loads(p_ok.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["errors"], [])
        self.assertEqual(payload["recomputed_summary"], self.result["summary"])

    def test_openalex_like_fields_queries_and_contract_aliases(self):
        tokens = re.findall(r"[A-Za-z0-9]+", ABS_GOOD.lower())
        inv = {}
        for pos, word in enumerate(tokens):
            inv.setdefault(word, []).append(pos)
        oa = {
            "id": "oa-1",
            "display_name": "Digital cognitive behavioral therapy for chronic insomnia in adults: a randomized controlled trial",
            "abstract_inverted_index": inv,
            "publication_year": 2021,
            "doi": "https://doi.org/10.1000/OA.1",
            "authorships": [{"author": {"display_name": "Alice Smith"}}],
            "primary_location": {"source": {"display_name": "Sleep Journal"}},
            "type": "article",
            "keywords": [{"display_name": "insomnia"}, {"display_name": "cbt"}],
            "landing_page_url": "https://example.org/oa-1",
        }
        case = {
            "case_id": "openalex", "research_question": Q,
            "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
            "queries": [{"query": "digital cognitive behavioral therapy insomnia adults",
                         "candidates": [{"id": "oa-1"}]}],
            "candidates": [oa],
            "output_contract": {"required_fields": [
                "queries", "limitations", "data_access", "ranked_papers",
                "manual_review", "evidence", "stats", "permissions"]},
        }
        records, _meta = core.normalize_candidates(case)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["abstract"], " ".join(tokens))
        self.assertEqual(records[0]["keywords"], "insomnia; cbt")
        result = core.run_pipeline(case)
        self.assertEqual(result["status"], "complete")
        row = result["screened_records"][0]
        self.assertEqual((row["id"], row["label"]), ("oa-1", "core"))
        self.assertEqual(row["title"], oa["display_name"])
        self.assertEqual(row["year"], 2021)
        self.assertEqual(row["doi"], "10.1000/oa.1")
        self.assertEqual(row["venue"], "Sleep Journal")
        self.assertEqual(row["authors"], ["Alice Smith"])
        self.assertEqual(row["type"], "article")
        self.assertEqual(row["url"], "https://example.org/oa-1")
        self.assertEqual(row["missing_fields"], [])
        self.assertEqual(row["query"], "digital cognitive behavioral therapy insomnia adults")
        self.assertEqual(result["summary"]["input_records"], 1)
        self.assertEqual(result["summary"]["pending"], 0)
        self.assertEqual(result["queries"], [{
            "query": "digital cognitive behavioral therapy insomnia adults",
            "sources": ["case.queries", "record_context"], "record_refs": 1}])
        check = result["output_contract_check"]
        self.assertEqual(check["missing_from_result"], [])
        self.assertEqual({a["field"] for a in check["aliased_fields"]},
                         {"ranked_papers", "manual_review", "evidence", "stats", "permissions"})
        self.assertIs(result["ranked_papers"], result["ranking"])
        self.assertIs(result["manual_review"], result["pending"])
        self.assertIs(result["permissions"], result["data_access"])
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_no_criteria_keeps_records_pending_without_guessing(self):
        case = {"case_id": "no-criteria", "candidates": [
            dict(REC_A),
            {"id": "Z", "title": "Cooking recipes of the region",
             "abstract": "Local cooking recipes and ingredients are described in detail. " * 5, "year": 2020},
        ]}
        result = core.run_pipeline(case)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["ranking"], [])
        self.assertEqual(result["top_k_ids"], [])
        self.assertEqual(result["summary"]["pending"], 2)
        self.assertEqual(result["summary"]["excluded"], 0)
        for row in result["screened_records"]:
            self.assertEqual(row["label"], "pending")
            self.assertEqual(row["decision"], "pending")
            self.assertIn("P0", [r["rule"] for r in row["reasons"]])
            self.assertIn("criteria_missing", row["flags"])
            self.assertLessEqual(row["confidence"], 0.32)
        self.assertTrue(result["criteria_interpretation"]["criteria_missing"])
        self.assertTrue(any(i["issue"] == "criteria_missing" for i in result["uncertainty"]["items"]))
        self.assertTrue(any("criteria" in w for w in result["warnings"]))
        self.assertTrue(any("研究问题" in x for x in result["limitations"]))
        self.assertIn("无保留项", result["status_detail"])
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

        case2 = {"case_id": "no-keep", "research_question": Q, "include_criteria": INC,
                 "exclude_criteria": EXC, "candidates": [
                     {"id": "OFF", "title": "Digital reminders for hypertension control in older adults: a randomized controlled trial",
                      "abstract": ABS_OFF, "year": 2020, "authors": ["Grace Li"], "venue": "Cardiology",
                      "doi": "10.1000/g", "type": "journal article"}]}
        r2 = core.run_pipeline(case2)
        self.assertEqual(r2["ranking"], [])
        self.assertEqual(r2["excluded"][0]["id"], "OFF")
        self.assertTrue(any("empty" in w for w in r2["warnings"]))
        self.assertIn("无保留项", r2["status_detail"])
        self.assertTrue(verify_mod.verify_result(case2, r2)["ok"])

    def test_acronym_phrase_matching_and_expansion_alias(self):
        case = {
            "case_id": "acronym", "research_question": Q,
            "include_criteria": INC, "exclude_criteria": EXC, "time_range": "2015-2025",
            "candidates": [{
                "id": "acr",
                "title": "dCBT for chronic insomnia in adults: a randomized controlled trial",
                "abstract": "In this randomized controlled trial, 200 adults with chronic insomnia received dCBT or usual care. "
                            "dCBT improved sleep outcomes and sleep efficiency significantly at 8 weeks compared with usual care.",
                "year": 2021, "authors": ["Alice Smith"], "venue": "Sleep",
                "doi": "10.1000/acr", "type": "journal article"}],
        }
        result = core.run_pipeline(case)
        row = result["screened_records"][0]
        hits = [m for m in row["matched_terms"] if m["term"] == "digital cognitive behavioral therapy"]
        self.assertTrue(hits, row["matched_terms"])
        self.assertIn("dCBT", hits[0]["quote"])
        terms = core.build_terms({
            "research_question": "Does dCBT improve sleep outcomes in adults with chronic insomnia?",
            "include_criteria": INC, "exclude_criteria": EXC, "candidates": [],
        })
        words = [t for t in terms["terms"]["topic"] if t["kind"] == "word" and tuple(t["stems"]) == ("dcbt",)]
        self.assertEqual(len(words), 1)
        self.assertIn(("digital", "cognitiv", "behavioral", "therapy"), words[0]["aliases"])
        rec = core.normalize_candidates({"candidates": [dict(REC_A)]})[0][0]
        views = core.build_views(rec)
        self.assertIsNotNone(core.match_term_in_field(words[0], views["abstract"]))
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_abstract_near_duplicate_merges_for_same_author_and_year(self):
        abs_a = ("This randomized controlled trial enrolled 240 adults with chronic insomnia and assigned them to "
                 "digital cognitive behavioral therapy or usual care. Digital cognitive behavioral therapy significantly "
                 "improved sleep outcomes and insomnia severity at eight weeks compared with usual care in adults.")
        case = {"case_id": "abs-dup", "research_question": Q, "include_criteria": INC,
                "exclude_criteria": EXC, "time_range": "2015-2025", "candidates": [
                    {"id": "dup1", "title": "Sleep trial report alpha", "abstract": abs_a, "year": 2021,
                     "authors": ["Alice Smith"], "venue": "Sleep", "doi": "10.1000/d1", "type": "journal article"},
                    {"id": "dup2", "title": "Sleep trial report beta", "abstract": abs_a + " (n=240)", "year": 2022,
                     "authors": ["Alice Smith"], "venue": "Sleep", "doi": "10.1000/d2", "type": "journal article"},
                ]}
        result = core.run_pipeline(case)
        self.assertEqual(result["summary"]["merged_duplicates"], 1)
        self.assertEqual(len(result["duplicates"]["groups"]), 1)
        group = result["duplicates"]["groups"][0]
        self.assertEqual(group["representative"], "dup1")
        self.assertEqual([m["id"] for m in group["members"]], ["dup2"])
        self.assertEqual(group["members"][0]["relationship"], "near_duplicate_same_study")
        self.assertEqual(result["merged_duplicates"][0]["merged_into"], "dup1")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_task_markdown_question_criteria_and_task_md_option(self):
        folder = self.tmp / "with-task"
        folder.mkdir()
        case_path = write_json(folder, "case.json", {"case_id": "task-md-case", "candidates": [dict(REC_A)]})
        (folder / "task.md").write_text(
            "# Screening task\n\nResearch question: " + Q + "\n\n"
            "Include: " + INC[0] + "\nInclude: " + INC[1] + "\nInclude: " + INC[2] + "\n"
            "Exclude: " + EXC[0] + "\n\nReturn the top 2 papers.\n", encoding="utf-8")
        out_path = self.tmp / "task-md-out.json"
        proc = run_cli("run", case_path, out_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(res["research_question"], Q)
        self.assertEqual(res["criteria_interpretation"]["research_question_source"], "task.md")
        self.assertEqual(res["top_k"], 2)
        self.assertEqual(res["top_k_source"], "text_hint")
        self.assertFalse(res["criteria_interpretation"]["criteria_missing"])
        self.assertTrue(res["criteria_interpretation"]["groups_present"]["design"])
        self.assertEqual([(r["id"], r["label"]) for r in res["screened_records"]], [("A", "core")])
        vproc = run_cli("verify", case_path, out_path)
        self.assertEqual(vproc.returncode, 0, vproc.stdout)
        self.assertTrue(json.loads(vproc.stdout)["ok"])

        other = self.tmp / "explicit-task.md"
        other.write_text("Research question: " + Q + "\nInclude: " + "\nInclude: ".join(INC) +
                         "\nExclude: " + EXC[0] + "\nReturn the top 2 papers.\n", encoding="utf-8")
        plain_dir = self.tmp / "no-task"
        plain_dir.mkdir()
        plain = write_json(plain_dir, "case.json", {"case_id": "explicit-task-md", "candidates": [dict(REC_A)]})
        iproc = run_cli("inspect", plain, "--task-md", other)
        self.assertEqual(iproc.returncode, 0, iproc.stderr)
        info = json.loads(iproc.stdout)
        self.assertEqual(info["research_question"], Q)
        self.assertFalse(info["criteria"]["criteria_missing"])
        self.assertEqual(info["top_k"], {"k": 2, "source": "text_hint"})
        self.assertEqual(info["query_inputs"]["count"], 0)
        exp_out = self.tmp / "explicit-out.json"
        rproc = run_cli("run", plain, exp_out, "--task-md", other)
        self.assertEqual(rproc.returncode, 0, rproc.stderr)
        exp_res = json.loads(exp_out.read_text(encoding="utf-8"))
        self.assertEqual(exp_res["research_question"], Q)
        self.assertEqual([(r["id"], r["label"]) for r in exp_res["screened_records"]], [("A", "core")])
        v2 = run_cli("verify", plain, exp_out, "--task-md", other)
        self.assertEqual(v2.returncode, 0, v2.stdout)
        missing = run_cli("inspect", plain, "--task-md", self.tmp / "nope.md")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("not found", missing.stdout)

    def test_invalid_input_run_writes_honest_error_result(self):
        bad = self.tmp / "broken-run.json"
        bad.write_text("{not valid json", encoding="utf-8")
        out_path = self.tmp / "broken-out.json"
        proc = run_cli("run", bad, out_path)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not valid JSON", proc.stdout)
        err = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(err["status"], "error")
        self.assertFalse(err["pipeline_completed"])
        self.assertEqual(err["ranking"], [])
        self.assertEqual(err["screened_records"], [])
        self.assertEqual(err["summary"]["input_records"], 0)
        self.assertEqual(err["uncertainty"]["level"], "unknown")
        self.assertEqual(err["data_access"]["mode"], "offline_snapshot")
        self.assertFalse(err["data_access"]["network_used"])
        self.assertTrue(err["limitations"])
        self.assertTrue(err["warnings"])
        self.assertIn("not valid JSON", err["error"])
        not_obj = self.tmp / "not-object.json"
        not_obj.write_text('"hello"', encoding="utf-8")
        out2 = self.tmp / "not-object-out.json"
        proc2 = run_cli("run", not_obj, out2)
        self.assertEqual(proc2.returncode, 2)
        err2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(err2["status"], "error")
        self.assertIn("object", err2["error"])

    def test_verify_reports_aux_fields_and_url_consistency(self):
        self.assertIn("queries_limitations_data_access_present",
                      [c["name"] for c in self.verification["checks"]])
        mutated = copy.deepcopy(self.result)
        mutated["queries"] = "not-a-list"
        del mutated["limitations"]
        mutated["data_access"] = {}
        mutated["ranking"][0]["url"] = "https://example.org/tampered"
        report = verify_mod.verify_result(self.demo_case, mutated)
        self.assertFalse(report["ok"])
        checks = {c["name"]: c for c in report["checks"]}
        self.assertFalse(checks["queries_limitations_data_access_present"]["ok"])
        self.assertFalse(checks["ranking_entries_consistent_with_screened_records"]["ok"])

    def test_skill_files_contain_no_private_markers(self):
        # assembled from pieces so this test file stays free of the literal markers
        banned = [
            "C" + ":" + "\\",
            "/" + "mnt" + "/",
            "/" + "home" + "/",
            "/" + "users" + "/",
            "." + "local" + "/" + "share/",
            "hot" + "mail",
            "@" + "out" + "look.com",
            "TOK" + "EN=",
            "PASS" + "WORD=",
            "PRIVATE " + "KEY",
            "github_" + "pat_",
            "gh" + "p_",
        ]
        drive_path = re.compile(r"(?i)(?<![a-z])[a-z]" + r":\\[\w.]+\\")
        email_re = re.compile(r"(?i)\b[A-Z0-9._%+-]+@" + r"[A-Z0-9.-]+\.[A-Z]{2,}\b")
        for p in SKILL.rglob("*"):
            if not p.is_file():
                continue
            text = p.read_text(encoding="utf-8")
            for marker in banned:
                self.assertNotIn(marker, text, "%s contains a banned marker" % p.name)
            self.assertIsNone(drive_path.search(text), p.name)
            self.assertIsNone(email_re.search(text), p.name)


    # ---- round3 hardening regressions ----

    def test_query_id_references_become_hints_not_junk_records(self):
        case = {
            "case_id": "refs", "research_question": Q, "include_criteria": INC,
            "exclude_criteria": EXC, "time_range": "2015-2025",
            "query_inputs": [
                {"query": "digital cognitive behavioral therapy insomnia", "candidates": ["A", "GHOST"]},
                {"query": "insomnia adults trial", "results": [{"id": "A", "rank": 1}]},
            ],
            "candidates": [dict(REC_A)],
        }
        records, _meta = core.normalize_candidates(case)
        self.assertEqual([r["id"] for r in records], ["A"])
        result = core.run_pipeline(case)
        self.assertEqual(result["summary"]["input_records"], 1)
        self.assertEqual(len(result["screened_records"]), 1)
        row = result["screened_records"][0]
        self.assertEqual(row["label"], "core")
        self.assertEqual(row["query"], "digital cognitive behavioral therapy insomnia")
        self.assertTrue(any("query references" in w for w in result["warnings"]))
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

        only_refs = {"case_id": "refs-only", "research_question": Q, "include_criteria": INC,
                     "exclude_criteria": EXC,
                     "query_inputs": [{"query": "insomnia trial", "candidates": ["P1", "P2"]}]}
        r2 = core.run_pipeline(only_refs)
        self.assertEqual(r2["screened_records"], [])
        self.assertEqual(r2["status"], "empty")
        self.assertTrue(any("query references" in w for w in r2["warnings"]))
        self.assertTrue(verify_mod.verify_result(only_refs, r2)["ok"])

    def test_criteria_structured_dict_string_and_chinese_lines(self):
        case = {"case_id": "crit-dict", "research_question": Q,
                "criteria": {"population": "adults with chronic insomnia",
                             "design": "randomized controlled trials",
                             "exclude": "animal studies", "time_range": "2015-2025"},
                "candidates": [dict(REC_A)]}
        terms = core.build_terms(case)
        self.assertFalse(terms["no_criteria"])
        self.assertTrue(terms["terms"]["population"])
        self.assertTrue(terms["terms"]["design"])
        self.assertEqual(len(terms["exclude_clauses"]), 1)
        self.assertEqual(terms["time_range"], (2015, 2025))
        res = core.run_pipeline(case)
        self.assertEqual(res["screened_records"][0]["label"], "core")
        self.assertTrue(verify_mod.verify_result(case, res)["ok"])

        case2 = {"case_id": "crit-str", "research_question": Q,
                 "criteria": "Include: adults with chronic insomnia\nExclude: animal studies",
                 "time_range": "2015-2025", "candidates": [dict(REC_A)]}
        crit2 = core.extract_criteria(case2)
        self.assertTrue(any("chronic insomnia" in c["text"] for c in crit2["include"]))
        self.assertTrue(any("animal" in c["text"] for c in crit2["exclude"]))
        terms2 = core.build_terms(case2)
        self.assertFalse(terms2["no_criteria"])
        self.assertTrue(terms2["terms"]["population"])
        res2 = core.run_pipeline(case2)
        self.assertEqual(res2["screened_records"][0]["label"], "core")
        self.assertTrue(verify_mod.verify_result(case2, res2)["ok"])

        crit3 = core.extract_criteria({"_external_task_text": "纳入标准：adults with chronic insomnia\n排除标准：animal studies\n"})
        self.assertTrue(any("chronic insomnia" in c["text"] for c in crit3["include"]))
        self.assertTrue(any("animal" in c["text"] for c in crit3["exclude"]))

        crit4 = core.extract_criteria({"criteria": "Include: digital cognitive behavioral therapy\nExclude: animal studies"})
        self.assertTrue(any("digital" in c["text"] for c in crit4["include"]))
        self.assertTrue(any("animal" in c["text"] for c in crit4["exclude"]))

    def test_sources_change_records_and_verify(self):
        result = self.result
        self.assertEqual(len(result["sources"]), result["summary"]["input_records"])
        src = {s["record_id"]: s for s in result["sources"]}
        self.assertEqual(len(src), len(result["sources"]))
        self.assertTrue(src["P01"]["locator"].startswith("candidates["))
        self.assertEqual(src["P01"]["input_file"], "demo_case.json")
        changes = result["change_records"]
        self.assertEqual([c["seq"] for c in changes], list(range(1, len(changes) + 1)))
        types = [c["type"] for c in changes]
        for needed in ("merge_duplicate", "input_read", "criteria_interpretation",
                       "pending_review", "screen_and_rank", "editorial_note", "contract_alias"):
            self.assertIn(needed, types)
        for row in result["ranking"]:
            for ev in row["evidence"]:
                self.assertEqual(ev["locator"], "%s#%s[%s:%s]" % (
                    ev["record_id"], ev["field"], ev["start"], ev["end"]))
        self.assertIn("sources_and_change_records_present",
                      [c["name"] for c in self.verification["checks"]])
        mutated = copy.deepcopy(self.result)
        mutated["change_records"] = mutated["change_records"][:-1]
        del mutated["sources"]
        report = verify_mod.verify_result(self.demo_case, mutated)
        self.assertFalse(report["ok"])
        checks = {c["name"]: c for c in report["checks"]}
        self.assertFalse(checks["sources_and_change_records_present"]["ok"])

        enc_case = {"case_id": "enrich", "research_question": Q, "include_criteria": INC,
                    "exclude_criteria": EXC, "time_range": "2015-2025",
                    "candidates": [dict(REC_A),
                                   {"id": "A2", "title": REC_A["title"], "doi": "10.1000/a",
                                    "year": 2021, "authors": ["Alice Smith"], "type": "journal article",
                                    "url": "https://example.org/a2"}]}
        enc = core.run_pipeline(enc_case)
        enr = [c for c in enc["change_records"] if c["type"] == "metadata_enrichment"]
        self.assertTrue(enr, enc["change_records"])
        self.assertEqual(enr[0]["target"], "A")
        self.assertIn("url", enr[0]["detail"])
        self.assertIn("A2", enr[0]["detail"])
        self.assertTrue(verify_mod.verify_result(enc_case, enc)["ok"])


    def test_exclusion_only_criteria_stays_pending_p0(self):
        case = {"case_id": "exc-only", "exclude_criteria": EXC,
                "candidates": [dict(REC_A),
                               {"id": "ANIMAL", "title": "Animal study of sleep compounds",
                                "abstract": "Mice received compound X in this animal study of sleep.",
                                "year": 2020, "authors": ["Zed"], "venue": "Lab",
                                "doi": "10.1000/an", "type": "journal article"}]}
        result = core.run_pipeline(case)
        self.assertTrue(result["criteria_interpretation"]["criteria_missing"])
        by_id = {r["id"]: r for r in result["screened_records"]}
        self.assertEqual(by_id["A"]["decision"], "pending")
        self.assertIn("P0", [r["rule"] for r in by_id["A"]["reasons"]])
        self.assertIn("criteria_missing", by_id["A"]["flags"])
        self.assertEqual(by_id["ANIMAL"]["decision"], "exclude")
        self.assertEqual(by_id["ANIMAL"]["reasons"][0]["rule"], "EX1")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_exclusion_clauses_do_not_use_synonym_expansion(self):
        online = dict(REC_A, id="ONLINE", doi="10.1000/oe1", authors=["Alice Smith"],
                      title="Digital cognitive behavioral therapy for insomnia in adults: randomized trial of online delivery",
                      abstract=ABS_GOOD + " Sessions were delivered online during follow-up.")
        tele = dict(REC_A, id="TELE", doi="10.1000/oe2", authors=["Bob Lee"],
                    title="Digital cognitive behavioral therapy for insomnia in adults: randomized trial of telehealth delivery",
                    abstract=ABS_GOOD + " Telehealth delivery was used for all sessions.")
        case = {"case_id": "excl-equiv", "research_question": Q, "include_criteria": INC,
                "exclude_criteria": ["telehealth"], "candidates": [online, tele]}
        result = core.run_pipeline(case)
        by_id = {r["id"]: r for r in result["screened_records"]}
        self.assertEqual(by_id["ONLINE"]["decision"], "keep")
        self.assertEqual(by_id["TELE"]["decision"], "exclude")
        self.assertEqual(by_id["TELE"]["reasons"][0]["rule"], "EX1")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_trial_registered_reports_are_linked_not_merged(self):
        abs_common = (
            "Adults with chronic insomnia were randomized to digital cognitive behavioral therapy or usual care "
            "in this randomized controlled trial; sleep outcomes improved at 8 weeks. Trial registration: NCT01234567."
        )
        case = {"case_id": "trial-reports", "research_question": Q, "include_criteria": INC,
                "exclude_criteria": EXC, "time_range": "2015-2025",
                "candidates": [
                    {"id": "R-1", "title": "Digital cognitive behavioral therapy for insomnia: primary outcome report",
                     "abstract": abs_common, "year": 2021, "authors": ["Alice Smith"], "venue": "Sleep",
                     "doi": "10.1000/tr1", "type": "journal article"},
                    {"id": "R-2", "title": "Digital cognitive behavioral therapy for insomnia: sleep efficiency outcomes at 12 months",
                     "abstract": abs_common, "year": 2021, "authors": ["Alice Smith"], "venue": "Sleep",
                     "doi": "10.1000/tr2", "type": "journal article"},
                ]}
        result = core.run_pipeline(case)
        self.assertEqual(result["summary"]["input_records"], 2)
        self.assertEqual(result["summary"]["merged_duplicates"], 0)
        self.assertEqual(result["summary"]["linked_report_groups"], 1)
        self.assertEqual(result["linked_reports"][0]["trial_id"], "NCT01234567")
        self.assertEqual(sorted(result["linked_reports"][0]["record_ids"]), ["R-1", "R-2"])
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

    def test_inline_annotations_narrow_keys(self):
        rec = dict(REC_A)
        rec["screening_status"] = "included"
        rec["reviewer_note"] = "keep"
        case = {"case_id": "inline-guard", "research_question": Q, "include_criteria": INC,
                "exclude_criteria": EXC, "time_range": "2015-2025", "candidates": [rec]}
        result = core.run_pipeline(case)
        row = result["screened_records"][0]
        self.assertEqual(row["opinions"], [])
        self.assertEqual(row["label"], "core")
        self.assertNotIn("annotation_agrees", row["flags"])
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

        rec2 = dict(REC_A)
        rec2["reviewer_1"] = "include"
        case2 = dict(case, case_id="inline-ok", candidates=[rec2])
        row2 = core.run_pipeline(case2)["screened_records"][0]
        self.assertEqual(len(row2["opinions"]), 1)
        self.assertEqual(row2["opinions"][0]["reviewer"], "reviewer_1")
        self.assertIn("annotation_agrees", row2["flags"])

    def test_minimal_example_assets_match_pipeline_and_verify(self):
        case = json.loads((ASSETS / "minimal_case.json").read_text(encoding="utf-8"))
        example = json.loads((ASSETS / "minimal_result_example.json").read_text(encoding="utf-8"))
        self.assertTrue(example.get("example_only"))
        self.assertIn("示例", example.get("example_notice", ""))
        fresh = core.run_pipeline(case)
        stripped = {k: v for k, v in example.items() if k not in ("example_only", "example_notice")}
        self.assertEqual(stripped, fresh)
        report = verify_mod.verify_result(case, example)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(example["top_k_ids"], ["M1"])
        self.assertEqual(example["summary"]["merged_duplicates"], 1)


    # ---- round4: bullet criteria, criteria conflict, nested contract, worksheet, ablation ----

    def test_task_markdown_bullet_lists_and_prose_criteria(self):
        folder = self.tmp / "task-bullets"
        folder.mkdir()
        animal = {"id": "B", "title": "Digital cognitive behavioral therapy for chronic insomnia in mice: an animal model experiment",
                  "abstract": ABS_ANIMAL, "year": 2021, "venue": "Animal Sleep", "doi": "10.1000/b",
                  "authors": ["Eve Tan"], "type": "journal article"}
        off = {"id": "G", "title": "Digital reminders for hypertension control in older adults: a randomized controlled trial",
               "abstract": ABS_OFF, "year": 2020, "venue": "Cardiology", "doi": "10.1000/g",
               "authors": ["Grace Li"], "type": "journal article"}
        case_path = write_json(folder, "case.json", {"case_id": "task-bullets", "candidates": [dict(REC_A), animal, off]})
        (folder / "task.md").write_text(
            "# Screening task\n\nResearch question: " + Q + "\n\n"
            "## Inclusion criteria\n- adults with chronic insomnia\n- digital cognitive behavioral therapy\n"
            "- randomized controlled trials\n\n"
            "## Exclusion criteria\n- animal studies\n- study protocols without results\n\n"
            "Return the top 1 papers.\n", encoding="utf-8")
        out_path = self.tmp / "task-bullets-out.json"
        proc = run_cli("run", case_path, out_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(out_path.read_text(encoding="utf-8"))
        ci = res["criteria_interpretation"]
        self.assertFalse(ci["criteria_missing"])
        self.assertEqual(ci["groups_present"], {"topic": True, "population": True, "design": True})
        self.assertEqual([c["text"] for c in ci["exclusion_clauses"]],
                         ["animal studies", "study protocols without results"])
        self.assertEqual((res["top_k"], res["top_k_source"], res["top_k_ids"]), (1, "text_hint", ["A"]))
        got = {r["id"]: (r["label"], r["decision"]) for r in res["screened_records"]}
        self.assertEqual(got, {"A": ("core", "keep"), "B": ("excluded", "exclude"), "G": ("excluded", "exclude")})
        vproc = run_cli("verify", case_path, out_path)
        self.assertEqual(vproc.returncode, 0, vproc.stdout)
        self.assertTrue(json.loads(vproc.stdout)["ok"])

        prose_md = ("Research question: " + Q + "\n"
                    "Adults were eligible if they had chronic insomnia and received digital cognitive behavioral therapy "
                    "in randomized controlled trials.\n"
                    "Records were excluded if they were animal studies.\n")
        prose_case = {"case_id": "task-prose", "candidates": [dict(REC_A), animal], "_external_task_text": prose_md}
        prose = core.run_pipeline(prose_case)
        self.assertFalse(prose["criteria_interpretation"]["criteria_missing"])
        self.assertTrue(any("animal studies" in c["text"] for c in prose["criteria_interpretation"]["exclusion_clauses"]))
        self.assertEqual({r["id"]: r["label"] for r in prose["screened_records"]}, {"A": "core", "B": "excluded"})
        self.assertTrue(verify_mod.verify_result(prose_case, prose)["ok"])

    def test_criteria_conflict_flags_and_hard_exclusion_precedence(self):
        case = {
            "case_id": "criteria-conflict", "research_question": Q,
            "include_criteria": ["digital cognitive behavioral therapy for chronic insomnia in adults"],
            "exclude_criteria": ["digital cognitive behavioral therapy"],
            "time_range": "2015-2025", "candidates": [dict(REC_A)],
        }
        res = core.run_pipeline(case)
        ci = res["criteria_interpretation"]
        self.assertIn("digital", [c["term"] for c in ci["criteria_conflicts"]])
        self.assertFalse(ci["criteria_missing"])
        self.assertTrue(any("exclude clauses" in w for w in res["warnings"]))
        self.assertTrue(any(u.get("issue") == "criteria_conflict" for u in res["uncertainty"]["items"]))
        self.assertTrue(any("共享词项" in x for x in res["limitations"]))
        self.assertEqual(res["uncertainty"]["level"], "medium")
        self.assertEqual(res["status"], "partial")
        row = res["screened_records"][0]
        self.assertEqual((row["label"], row["decision"]), ("excluded", "exclude"))
        self.assertEqual([x["rule"] for x in row["reasons"]], ["EX1"])
        self.assertTrue(verify_mod.verify_result(case, res)["ok"])
        clean = core.run_pipeline({"case_id": "no-conflict", "research_question": Q, "include_criteria": INC,
                                   "exclude_criteria": EXC, "time_range": "2015-2025", "candidates": [dict(REC_A)]})
        self.assertEqual(clean["criteria_interpretation"]["criteria_conflicts"], [])
        self.assertEqual(clean["status"], "complete")

    def test_entry_record_id_rationale_and_top_level_time_fields(self):
        res = self.result
        self.assertEqual(res["time_range"]["start"], 2015)
        self.assertEqual(res["time_range"]["end"], 2025)
        self.assertTrue(res["time_range"]["sources"])
        self.assertEqual(res["human_review_ids"], [r["id"] for r in res["pending"]])
        self.assertEqual(res["human_review_ids"], res["handoff"]["human_review_ids"])
        for key in ("top_k_entries", "ranking", "pending", "excluded"):
            self.assertTrue(res[key], key)
            for entry in res[key]:
                self.assertEqual(entry["record_id"], entry["id"], key)
                self.assertIsInstance(entry.get("rationale"), str, key)
                self.assertTrue(entry["rationale"].strip(), key)
        self.assertIn("P6", self.by_id["P16"]["rationale"])
        self.assertIn("[R1]", res["top_k_entries"][0]["rationale"])

    def test_nested_contract_field_aliases_and_missing_report(self):
        case = {
            "case_id": "nested-alias", "query": Q, "include_criteria": INC,
            "exclude_criteria": EXC, "time_range": "2015-2025",
            "candidates": [dict(REC_A)],
            "output_contract": {
                "ranking": {"fields": ["rank", "id", "rationale", "relevance_score", "tier"]},
                "candidates": {"fields": ["record_id", "rationale", "reason_codes", "why"]},
            },
        }
        result = core.run_pipeline(case)
        check = result["output_contract_check"]
        self.assertEqual(check["missing_from_result"], [])
        self.assertEqual(check["nested_checks"]["ranking"], {"checked": True, "missing": []})
        self.assertEqual(check["nested_checks"]["candidates"], {"checked": True, "missing": []})
        top = result["ranking"][0]
        self.assertEqual(top["relevance_score"], top["score"])
        self.assertEqual(top["tier"], top["label"])
        self.assertIn("[R1]", top["rationale"])
        row = result["screened_records"][0]
        self.assertEqual(row["record_id"], "A")
        self.assertEqual(row["reason_codes"], ["R1"])
        self.assertEqual(row["why"], row["rationale"])
        added = {(a["field"], a["source"]) for a in check["aliased_fields"]}
        self.assertIn(("ranking[].relevance_score", "ranking[].score"), added)
        self.assertIn(("ranking[].tier", "ranking[].label"), added)
        self.assertIn(("candidates[].reason_codes", "candidates[].reasons"), added)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(verify_mod.verify_result(case, result)["ok"])

        bad = copy.deepcopy(case)
        bad["case_id"] = "nested-missing"
        bad["output_contract"] = {"ranking": {"fields": ["rank", "id", "nonexistent_metric"]}}
        res2 = core.run_pipeline(bad)
        chk2 = res2["output_contract_check"]
        self.assertEqual(chk2["nested_checks"]["ranking"], {"checked": True, "missing": ["nonexistent_metric"]})
        self.assertEqual(chk2["missing_from_result"], ["ranking[].nonexistent_metric"])
        self.assertEqual(res2["status"], "partial")
        rep2 = verify_mod.verify_result(bad, res2)
        self.assertFalse(rep2["ok"])
        self.assertTrue(any("output_contract_fields_present" in e and "nonexistent_metric" in e for e in rep2["errors"]))
        filled = copy.deepcopy(res2)
        for entry in filled["ranking"]:
            entry["nonexistent_metric"] = 0
        filled["status"] = "complete"
        self.assertTrue(verify_mod.verify_result(bad, filled)["ok"])

    def test_cli_default_paths_and_worksheet_export(self):
        self.assertEqual(screen_mod.DEFAULT_CASE, "/input/case.json")
        self.assertEqual(screen_mod.DEFAULT_RESULT, "/app/output/result.json")
        self.assertEqual(screen_mod.DEFAULT_DEMO_OUT, "/app/work/ss-demo")
        self.assertEqual(screen_mod.DEFAULT_WORKSHEET, "/app/work/review_worksheet.csv")
        p = screen_mod.build_parser()
        ns = p.parse_args(["run"])
        self.assertEqual((ns.cmd, ns.case, ns.out, ns.top_k, ns.task_md),
                         ("run", "/input/case.json", "/app/output/result.json", None, None))
        self.assertEqual(p.parse_args(["inspect"]).case, "/input/case.json")
        ns_v = p.parse_args(["verify"])
        self.assertEqual((ns_v.case, ns_v.result), ("/input/case.json", "/app/output/result.json"))
        ns_w = p.parse_args(["worksheet"])
        self.assertEqual((ns_w.result, ns_w.out), ("/app/output/result.json", "/app/work/review_worksheet.csv"))
        self.assertEqual(p.parse_args(["demo"]).out, "/app/work/ss-demo")

        ws_path = self.tmp / "worksheet.csv"
        proc = run_cli("worksheet", self.result_path, ws_path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertTrue(info["ok"])
        self.assertEqual(info["columns"], screen_mod.WORKSHEET_COLUMNS)
        self.assertEqual(info["rows"], 23)
        self.assertEqual(info["queues"], {"suggested_keep": 12, "human_review": 4, "suggested_exclude": 7})
        with ws_path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(reader.fieldnames, screen_mod.WORKSHEET_COLUMNS)
            rows = list(reader)
        self.assertEqual(len(rows), 23)
        by_id = {r["record_id"]: r for r in rows}
        self.assertEqual(by_id["P01"]["queue"], "suggested_keep")
        self.assertEqual(by_id["P01"]["priority"], "1")
        self.assertIn("R1", by_id["P01"]["reason_codes"])
        self.assertTrue(by_id["P01"]["rationale"])
        self.assertTrue(by_id["P01"]["evidence_locators"])
        self.assertEqual(by_id["P16"]["queue"], "human_review")
        self.assertIn("P6", by_id["P16"]["reason_codes"])
        self.assertEqual(by_id["P16"]["human_decision"], "")
        self.assertEqual(by_id["P16"]["human_notes"], "")
        self.assertEqual(by_id["P11"]["queue"], "suggested_exclude")
        self.assertIn("EX2", by_id["P11"]["reason_codes"])
        with (ASSETS / "review_template.csv").open(encoding="utf-8", newline="") as fh:
            self.assertEqual(next(csv.reader(fh)), screen_mod.WORKSHEET_COLUMNS)
        missing = run_cli("worksheet", self.tmp / "absent.json", self.tmp / "x.csv")
        self.assertEqual(missing.returncode, 2)
        self.assertFalse(json.loads(missing.stdout)["ok"])
        bad_json = self.tmp / "bad-result.json"
        bad_json.write_text("{not json", encoding="utf-8")
        broken = run_cli("worksheet", bad_json, self.tmp / "y.csv")
        self.assertEqual(broken.returncode, 2)
        self.assertFalse(json.loads(broken.stdout)["ok"])

    def test_demo_ablation_variants_and_json(self):
        ablation_path = self.demo_dir / "ablation.json"
        self.assertTrue(ablation_path.is_file())
        ablation = json.loads(ablation_path.read_text(encoding="utf-8"))
        self.assertTrue(ablation["synthetic"])
        self.assertIn("SYNTHETIC", ablation["note"])
        self.assertEqual(ablation["k"], self.gold["k"])
        self.assertEqual(len(ablation["metrics_tracked"]), 12)
        full = ablation["full_skill"]
        self.assertEqual(full["decision_accuracy"], self.comparison["skill_metrics"]["decision_accuracy"])
        self.assertEqual(full["duplicates_resolved"], 1.0)
        self.assertEqual(full["conflicts_escalated"], 1.0)
        names = [v["name"] for v in ablation["variants"]]
        self.assertEqual(names, ["no_fixture_opinions", "no_deduplication", "no_exclusion_clauses",
                                 "no_time_range", "title_only_stress"])
        variants = {v["name"]: v for v in ablation["variants"]}
        for v in variants.values():
            self.assertTrue(set(ablation["metrics_tracked"]).issubset(v["metrics"].keys()), v["name"])
            self.assertTrue(v["change"] and v["feature"], v["name"])
        no_fix = variants["no_fixture_opinions"]
        self.assertEqual(no_fix["metrics"]["conflicts_escalated"], 0.0)
        self.assertEqual(no_fix["delta_full_minus_variant"]["conflicts_escalated"], 1.0)
        self.assertLess(no_fix["metrics"]["decision_accuracy"], 1.0)
        no_dedup = variants["no_deduplication"]
        self.assertEqual(no_dedup["summary"]["merged_duplicates"], 0)
        self.assertEqual(no_dedup["metrics"]["duplicates_resolved"], 0.0)
        self.assertEqual(no_dedup["delta_full_minus_variant"]["duplicates_resolved"], 1.0)
        no_exc = variants["no_exclusion_clauses"]
        self.assertLess(no_exc["summary"]["excluded"], self.result["summary"]["excluded"])
        self.assertLess(no_exc["metrics"]["decision_accuracy"], 1.0)
        no_time = variants["no_time_range"]
        self.assertLess(no_time["summary"]["excluded"], self.result["summary"]["excluded"])
        self.assertLess(no_time["metrics"]["decision_accuracy"], 1.0)
        title_only = variants["title_only_stress"]
        self.assertGreater(title_only["summary"]["missing_abstract"], self.result["summary"]["missing_abstract"])
        self.assertLess(title_only["metrics"]["decision_accuracy"], 1.0)

    def test_round4_docs_and_resources_linked(self):
        for rel in ("references/annotation_guide.md", "references/changelog.md", "assets/review_template.csv"):
            self.assertTrue((SKILL / rel).is_file(), rel)
        skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("worksheet", "ablation.json", "annotation_guide.md", "changelog.md", "review_template.csv"):
            self.assertIn(needle, skill_md)
        sub = (SKILL / "SUBMISSION.md").read_text(encoding="utf-8")
        for needle in ("worksheet", "ablation.json", "annotation_guide.md", "review_template.csv"):
            self.assertIn(needle, sub)
        contract = (SKILL / "references" / "contract.md").read_text(encoding="utf-8")
        for needle in ("worksheet", "rationale", "relevance_score", "human_review_ids"):
            self.assertIn(needle, contract)
        rules = (SKILL / "references" / "rules.md").read_text(encoding="utf-8")
        for needle in ("criteria_conflict", "criteria_section", "rationale"):
            self.assertIn(needle, rules)


    def test_explicit_criteria_and_time_take_precedence_over_task_md_noise(self):
        task_md = ("# Task\n\nResearch question: " + Q + "\n\n"
                   "Include:\n- adults with chronic insomnia\n- digital cognitive behavioral therapy\n"
                   "- randomized controlled trials\n\n"
                   "Exclude:\n- animal studies\n\n"
                   "Output must include: case_id, ranking, top_k_ids.\n"
                   "The snapshot window 2024-2025 is fixed; return the top 1 paper.\n")
        case = {"case_id": "explicit-priority", "research_question": Q,
                "include_criteria": INC, "exclude_criteria": EXC,
                "time_range": "2015-2025", "_external_task_text": task_md,
                "candidates": [dict(REC_A)]}
        crit = core.extract_criteria(case)
        self.assertEqual([c["text"] for c in crit["include"]], INC)
        self.assertEqual(crit["time_range"], (2015, 2025))
        self.assertEqual(crit["time_sources"], ["case.time_range"])
        terms = core.build_terms(case)
        self.assertEqual(terms["criteria_conflicts"], [])
        res = core.run_pipeline(case)
        self.assertEqual(res["screened_records"][0]["label"], "core")
        self.assertEqual((res["top_k"], res["top_k_source"]), (1, "text_hint"))
        self.assertEqual(res["status"], "complete")
        self.assertEqual(res["time_range"]["sources"], ["case.time_range"])
        self.assertTrue(verify_mod.verify_result(case, res)["ok"])

        # without explicit criteria/time the task.md fallback still applies, cue-gated
        fallback = {"case_id": "task-fallback",
                    "_external_task_text": (
                        "Research question: " + Q + "\n\n"
                        "Studies published between 2018 and 2022 were eligible.\n\n"
                        "## Inclusion criteria\n- adults with chronic insomnia\n"
                        "- digital cognitive behavioral therapy\n- randomized controlled trials\n\n"
                        "## Exclusion criteria\n- animal studies\n"
                        "Snapshot 2024-2025 for internal numbering only.\n"),
                    "candidates": [dict(REC_A)]}
        fterms = core.build_terms(fallback)
        self.assertEqual(fterms["time_range"], (2018, 2022))
        self.assertEqual(fterms["time_sources"], ["task_text"])
        self.assertFalse(fterms["no_criteria"])
        self.assertEqual([c["text"] for c in fterms["exclude_clauses_raw"]], ["animal studies"])
        fres = core.run_pipeline(fallback)
        self.assertEqual(fres["screened_records"][0]["label"], "core")
        self.assertEqual(fres["time_range"]["sources"], ["task_text"])
        self.assertEqual(fres["status"], "complete")
        self.assertTrue(verify_mod.verify_result(fallback, fres)["ok"])

    def test_round5_year_prose_question_priority_and_conflict_scope(self):
        self.assertEqual(core._parse_year("2020年"), 2020)
        self.assertEqual(core.parse_year_range({"start": "2018年", "end": "2025年"}), (2018, 2025))
        self.assertEqual(core.parse_criteria_range_from_text("published between 2015 and 2025"), (2015, 2025))
        case = {"case_id": "cjk-year", "research_question": Q, "include_criteria": INC,
                "exclude_criteria": EXC, "time_range": {"start": "2015年", "end": "2025年"},
                "candidates": [dict(REC_A, year="2021年")]}
        res = core.run_pipeline(case)
        self.assertEqual(res["screened_records"][0]["year"], 2021)
        self.assertEqual(res["screened_records"][0]["label"], "core")
        self.assertEqual(res["summary"]["excluded"], 0)
        self.assertEqual(res["status"], "complete")

        titled = {"case_id": "titled", "title": "search09 snapshot",
                  "input": {"research_question": Q}, "include_criteria": INC,
                  "exclude_criteria": EXC, "candidates": [dict(REC_A)]}
        self.assertEqual(core.extract_research_question(titled), (Q, "input.research_question"))
        tres = core.run_pipeline(titled)
        self.assertEqual(tres["screened_records"][0]["label"], "core")

        qshare = {"case_id": "qshare",
                  "research_question": "Do randomized controlled trials of digital CBT improve insomnia?",
                  "include_criteria": ["digital cognitive behavioral therapy for insomnia"],
                  "exclude_criteria": ["non-randomized studies"], "candidates": [dict(REC_A)]}
        self.assertEqual(core.build_terms(qshare)["criteria_conflicts"], [])
        self.assertEqual(core.run_pipeline(qshare)["status"], "complete")
        overlap = dict(qshare, include_criteria=["randomized controlled trials of digital CBT"])
        self.assertEqual([c["term"] for c in core.build_terms(overlap)["criteria_conflicts"]], ["randomized"])


if __name__ == "__main__":
    unittest.main()
