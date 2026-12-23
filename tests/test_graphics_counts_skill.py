"""Self-contained regression tests for the graphics-counts skill (synthetic data only)."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "graphics-counts"
SCRIPTS = SKILL / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import plot_core  # noqa: E402

TMP_ROOT = os.environ.get("PUBLIC_TMP") or None
_CFG_DIR = tempfile.mkdtemp(prefix="gc-mplcfg-", dir=TMP_ROOT)
_ENV = dict(os.environ)
_ENV["MPLCONFIGDIR"] = _CFG_DIR
_ENV["PYTHONDONTWRITEBYTECODE"] = "1"


def tearDownModule():
    shutil.rmtree(_CFG_DIR, ignore_errors=True)


def base_design(**overrides):
    design = {
        "columns": {"group": "treatment", "unit": "mouse", "technical": "well", "value": "y"},
        "groups": ["A", "B"],
        "paired": False,
        "error_bar": "SEM",
        "scale": "linear",
        "y_label": "Signal (a.u.)",
        "unit_name": "mice",
        "width_cm": 8.3,
    }
    design.update(overrides)
    return design


def write_case(tmp, raw_text, design):
    tmp = Path(tmp)
    raw = tmp / "raw.csv"
    spec = tmp / "design.json"
    raw.write_text(raw_text, encoding="utf-8", newline="\n")
    spec.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8", newline="\n")
    return raw, spec


def run_script(script, *args, timeout=120):
    cmd = [sys.executable, "-B", "-X", "utf8", str(script)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, env=_ENV, timeout=timeout)


class CaseMixin(unittest.TestCase):
    def make_dir(self, prefix="gc-case-"):
        path = tempfile.mkdtemp(prefix=prefix, dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, path, ignore_errors=True)
        return Path(path)


class PlotCoreTests(CaseMixin):
    def test_t_critical_known_values(self):
        expected = {1: 12.7062047364, 2: 4.3026527299, 3: 3.1824463053, 4: 2.7764451052,
                    5: 2.5705818356, 10: 2.2281388520, 20: 2.0859634473, 30: 2.0422724563,
                    120: 1.9799304050}
        for df, want in expected.items():
            got = plot_core.t_critical(df)
            self.assertAlmostEqual(got, want, places=8, msg="df=%d" % df)
        with self.assertRaises(plot_core.DesignError):
            plot_core.t_critical(0)

    def test_parse_value_variants(self):
        self.assertEqual(plot_core.parse_value(" 1.40e1 "), (14.0, "ok"))
        self.assertEqual(plot_core.parse_value("-3.5"), (-3.5, "ok"))
        for text in ("", "  ", "NA", "na", "nan", "NaN", "null", "None", ".", "-", " inf ", "-inf"):
            self.assertEqual(plot_core.parse_value(text)[1], "missing", repr(text))
        self.assertEqual(plot_core.parse_value("abc"), (None, "invalid"))
        self.assertEqual(plot_core.parse_value(None), (None, "missing"))

    def test_design_normalization_and_errors(self):
        d = plot_core.normalize_design(base_design(groups=["A", "B", "A"], error_bar="ci_95",
                                                   scale="log10", paired="true"))
        self.assertEqual(d["groups"], ["A", "B"])
        self.assertEqual(d["error_bar"], "CI95")
        self.assertEqual(d["scale"], "log")
        self.assertTrue(d["paired"])
        minimal = base_design()
        minimal.pop("width_cm")
        minimal["y_label"] = ""
        minimal["unit_name"] = ""
        d2 = plot_core.normalize_design(minimal)
        self.assertEqual(d2["width_cm"], 8.3)
        self.assertEqual(d2["y_label"], "y")
        self.assertEqual(d2["unit_name"], "samples")
        bad_designs = [
            base_design(groups=[]),
            base_design(error_bar="IQR"),
            base_design(scale="sqrt"),
            base_design(paired="maybe"),
            base_design(width_cm=-1),
            base_design(columns={"group": "x", "unit": "x", "technical": None, "value": "y"}),
            base_design(columns={"group": "x", "unit": "u"}),
        ]
        for bad in bad_designs:
            with self.assertRaises(plot_core.DesignError):
                plot_core.normalize_design(bad)
        with self.assertRaises(plot_core.DesignError):
            plot_core.normalize_design(["not", "a", "dict"])

    def test_linear_technical_aggregation_and_sem(self):
        tmp = self.make_dir()
        raw_text = ("treatment,mouse,well,y\n"
                    "A,m1,w1,10\nA,m1,w2,20\nA,m1,w3,30\n"
                    "A,m2,w1,40\nA,m2,w2,60\n")
        raw, spec = write_case(tmp, raw_text, base_design(groups=["A"]))
        stats = plot_core.compute(raw, spec)
        g = stats["groups"][0]
        self.assertEqual(g["n"], 2)
        self.assertEqual([p["value"] for p in g["points"]], [20.0, 50.0])
        self.assertAlmostEqual(g["mean"], 35.0)
        self.assertAlmostEqual(g["err"], 15.0)
        self.assertAlmostEqual(g["display_low"], 20.0)
        self.assertAlmostEqual(g["display_high"], 50.0)
        self.assertEqual(stats["counts"], {"kept_rows": 5, "aggregated_units": 2})

    def test_log_geometric_mean_and_backtransform(self):
        tmp = self.make_dir()
        raw_text = ("treatment,mouse,well,y\n"
                    "A,m1,w1,10\nA,m1,w2,100\nA,m1,w3,1000\n"
                    "A,m2,w1,1\nA,m2,w2,10\nA,m2,w3,10\n")
        raw, spec = write_case(tmp, raw_text, base_design(groups=["A"], scale="log", error_bar="SD"))
        g = plot_core.compute(raw, spec)["groups"][0]
        self.assertEqual(g["n"], 2)
        self.assertAlmostEqual(g["points"][0]["value"], 100.0)
        self.assertAlmostEqual(g["points"][1]["value"], 10.0 ** (2.0 / 3.0))
        self.assertAlmostEqual(g["mean"], 10.0 ** (4.0 / 3.0))
        sd_log = (2.0 / 3.0) * math.sqrt(2.0)
        self.assertAlmostEqual(g["err"], sd_log)
        self.assertAlmostEqual(g["display_low"], 10.0 ** (4.0 / 3.0 - sd_log))
        self.assertAlmostEqual(g["display_high"], 10.0 ** (4.0 / 3.0 + sd_log))

    def test_log_drops_nonpositive_values(self):
        tmp = self.make_dir()
        raw_text = ("treatment,mouse,well,y\n"
                    "A,m1,w1,10\nA,m1,w2,0\nA,m1,w3,-5\nA,m1,w4,100\n"
                    "A,m2,w1,1000\nA,m2,w2,100\n")
        raw, spec = write_case(tmp, raw_text, base_design(groups=["A"], scale="log", error_bar="SD"))
        stats = plot_core.compute(raw, spec)
        g = stats["groups"][0]
        self.assertEqual(stats["dropped"]["nonpositive_log"], 2)
        self.assertEqual(g["n"], 2)
        self.assertAlmostEqual(g["points"][0]["value"], 10.0 ** 1.5)
        self.assertAlmostEqual(g["points"][1]["value"], 10.0 ** 2.5)
        self.assertAlmostEqual(g["mean"], 10.0 ** 2.0)
        self.assertAlmostEqual(g["err"], 0.5 * math.sqrt(2.0))

    def test_group_filter_whitespace_bom_and_missing(self):
        tmp = self.make_dir()
        raw_text = (chr(0xFEFF) + "treatment,mouse,well,y\n"
                    " A ,m1,w1,1.0\nA,m1,w2,2.0\nA,m1,w3,3\n"
                    "B ,m2,w1,4\nB,m2,w2,NA\nB,m2,w3,nan\n"
                    "B,m3,w1,\nB,m3,w2,acme\nQC,q1,w1,99\n\n")
        raw, spec = write_case(tmp, raw_text, base_design(groups=["A", "B"]))
        stats = plot_core.compute(raw, spec)
        self.assertEqual([g["group"] for g in stats["groups"]], ["A", "B"])
        self.assertEqual([g["n"] for g in stats["groups"]], [1, 1])
        self.assertAlmostEqual(stats["groups"][0]["mean"], 2.0)
        self.assertAlmostEqual(stats["groups"][1]["mean"], 4.0)
        self.assertEqual(stats["dropped"], {"other_group_rows": 1, "missing_unit_rows": 0,
                                            "missing_values": 3, "invalid_values": 1,
                                            "nonpositive_log": 0})
        self.assertEqual(stats["counts"], {"kept_rows": 4, "aggregated_units": 2})

    def test_paired_excludes_incomplete_units(self):
        tmp = self.make_dir()
        raw_text = ("g,u,r,y\n"
                    "A,R1,1,10\nA,R1,2,12\nB,R1,1,20\nC,R1,1,30\n"
                    "A,R2,1,11\nB,R2,1,NA\nC,R2,1,31\n"
                    "A,R3,1,12\nB,R3,1,22\n"
                    "A,R4,1,\nB,R4,1,24\nC,R4,1,34\n")
        design = base_design(columns={"group": "g", "unit": "u", "technical": "r", "value": "y"},
                             groups=["A", "B", "C"], paired=True)
        raw, spec = write_case(tmp, raw_text, design)
        stats = plot_core.compute(raw, spec)
        self.assertEqual([g["n"] for g in stats["groups"]], [1, 1, 1])
        self.assertEqual(stats["excluded_units"], ["R2", "R3", "R4"])
        self.assertAlmostEqual(stats["groups"][0]["mean"], 11.0)
        self.assertAlmostEqual(stats["groups"][1]["mean"], 20.0)
        self.assertAlmostEqual(stats["groups"][2]["mean"], 30.0)
        self.assertEqual(stats["groups"][0]["points"][0]["unit"], "R1")
        design["paired"] = False
        raw, spec = write_case(tmp, raw_text, design)
        stats2 = plot_core.compute(raw, spec)
        self.assertEqual([g["n"] for g in stats2["groups"]], [3, 3, 3])
        self.assertEqual(stats2["excluded_units"], [])

    def test_nonpaired_unit_ids_scoped_per_group(self):
        tmp = self.make_dir()
        raw_text = "g,u,r,y\nA,m1,1,10\nB,m1,1,20\nA,m2,1,30\n"
        design = base_design(columns={"group": "g", "unit": "u", "technical": "r", "value": "y"})
        raw, spec = write_case(tmp, raw_text, design)
        stats = plot_core.compute(raw, spec)
        self.assertEqual([g["n"] for g in stats["groups"]], [2, 1])
        self.assertAlmostEqual(stats["groups"][0]["mean"], 20.0)
        self.assertAlmostEqual(stats["groups"][1]["mean"], 20.0)

    def test_ci95_values_and_degrees_of_freedom(self):
        tmp = self.make_dir()
        rows = ["g,u,y"] + ["A,u%d,%d" % (i, v) for i, v in enumerate([1, 2, 3, 4, 5], 1)]
        rows += ["B,b1,10", "B,b2,20"]
        design = base_design(columns={"group": "g", "unit": "u", "technical": None, "value": "y"},
                             error_bar="CI95")
        raw, spec = write_case(tmp, "\n".join(rows) + "\n", design)
        stats = plot_core.compute(raw, spec)
        g_a, g_b = stats["groups"]
        self.assertEqual([g_a["n"], g_b["n"]], [5, 2])
        sd_a = math.sqrt(2.5)
        sem_a = sd_a / math.sqrt(5)
        err_a = 2.7764451051977987 * sem_a
        self.assertAlmostEqual(g_a["err"], err_a, places=8)
        self.assertAlmostEqual(g_a["display_low"], 3.0 - err_a, places=8)
        self.assertAlmostEqual(g_b["err"], 12.7062047364 * 5.0, places=7)

    def test_duplicate_rows_without_technical_are_averaged(self):
        tmp = self.make_dir()
        raw_text = ("g,u,y\n"
                    "A,m1,10\nA,m1,20\nA,m1,30\n"
                    "A,m2,40\nA,m2,50\n")
        design = base_design(columns={"group": "g", "unit": "u", "technical": None, "value": "y"},
                             groups=["A"])
        raw, spec = write_case(tmp, raw_text, design)
        g = plot_core.compute(raw, spec)["groups"][0]
        self.assertEqual(g["n"], 2)
        self.assertEqual([p["value"] for p in g["points"]], [20.0, 45.0])
        self.assertAlmostEqual(g["mean"], 32.5)
        sd = math.sqrt(((20 - 32.5) ** 2 + (45 - 32.5) ** 2) / 1.0)
        self.assertAlmostEqual(g["err"], sd / math.sqrt(2.0))

    def test_single_and_empty_group_edges(self):
        tmp = self.make_dir()
        raw_text = ("g,u,y\n"
                    "A,a1,5\n"
                    "B,b1,NA\nB,b2,\n"
                    "C,c1,10\nC,c2,20\n")
        design = base_design(columns={"group": "g", "unit": "u", "technical": None, "value": "y"},
                             groups=["A", "B", "C"])
        raw, spec = write_case(tmp, raw_text, design)
        stats = plot_core.compute(raw, spec)
        g_a, g_b, g_c = stats["groups"]
        self.assertEqual([g_a["n"], g_b["n"], g_c["n"]], [1, 0, 2])
        self.assertIsNone(g_a["err"])
        self.assertIsNone(g_b["mean"])
        self.assertIsNotNone(g_c["err"])
        cap = plot_core.build_caption(stats)
        self.assertIn("Error bars are undefined for groups with n < 2", cap)
        self.assertIn("A, n = 1 mice", cap)
        self.assertIn("B, n = 0 mice", cap)
        self.assertIn("C, n = 2 mice", cap)

    def test_caption_linear_sem_contract(self):
        stats = plot_core.compute(SKILL / "assets/example/raw.csv", SKILL / "assets/example/design.json")
        cap = plot_core.build_caption(stats)
        low = cap.lower()
        self.assertIn("arithmetic mean", low)
        self.assertNotIn("geometric mean", low)
        self.assertRegex(cap, r"\bSEM\b")
        self.assertNotRegex(cap, r"\bSD\b")
        self.assertNotIn("95% CI", cap)
        self.assertIn("technical replicates", cap)
        self.assertIn("mice", cap)
        for g in stats["groups"]:
            self.assertIn(g["group"], cap)
            self.assertIn("n = %d" % g["n"], cap)

    def test_caption_log_paired_sd_contract(self):
        stats = plot_core.compute(SKILL / "assets/cases/log_paired/raw.csv",
                                  SKILL / "assets/cases/log_paired/design.json")
        cap = plot_core.build_caption(stats)
        low = cap.lower()
        self.assertIn("geometric mean", low)
        self.assertNotIn("arithmetic mean", low)
        self.assertRegex(cap, r"\bSD\b")
        self.assertNotRegex(cap, r"\bSEM\b")
        self.assertNotIn("95% CI", cap)
        self.assertIn("technical replicates", cap)
        self.assertIn("paired", low)
        self.assertIn("excluded", low)
        self.assertIn("donors", cap)
        self.assertEqual(stats["excluded_units"], ["D02", "D05"])

    def test_caption_linear_ci95_no_technical_contract(self):
        stats = plot_core.compute(SKILL / "assets/cases/ci95_plain/raw.csv",
                                  SKILL / "assets/cases/ci95_plain/design.json")
        cap = plot_core.build_caption(stats)
        self.assertIn("arithmetic mean", cap.lower())
        self.assertIn("95% CI", cap)
        self.assertNotRegex(cap, r"\bSD\b")
        self.assertNotRegex(cap, r"\bSEM\b")
        self.assertNotIn("technical replicates", cap)
        self.assertIn("patients", cap)
        self.assertIn("Placebo, n = 4 patients", cap)
        self.assertIn("Active, n = 5 patients", cap)


class EndToEndTests(CaseMixin):
    def test_make_plot_linear_example_and_audit(self):
        tmp = self.make_dir()
        out = tmp / "out"
        proc = run_script(SKILL / "make_plot.py", SKILL / "assets/example/raw.csv",
                          SKILL / "assets/example/design.json", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "ok")
        self.assertEqual([g["n"] for g in payload["summary"]["groups"]], [3, 4, 3])
        for name in ("figure.svg", "figure.png", "caption.txt"):
            self.assertTrue((out / name).is_file(), name)
        audit_proc = run_script(SKILL / "scripts/audit.py", SKILL / "assets/example/raw.csv",
                                SKILL / "assets/example/design.json", out)
        self.assertEqual(audit_proc.returncode, 0, audit_proc.stdout + audit_proc.stderr)
        report = json.loads(audit_proc.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["info"]["svg"]["gid_counts"], {"pts": 10, "mean": 3, "err": 3, "pair": 0})
        self.assertAlmostEqual(report["info"]["svg"]["svg_width_cm"], 8.3, delta=0.05)
        self.assertLessEqual(report["info"]["svg"]["svg_height_cm"], 8.0)
        self.assertTrue(all(6.0 <= s <= 8.0 for s in report["info"]["svg"]["font_sizes"]))
        self.assertAlmostEqual(report["info"]["png"]["png_dpi"], 600.0, delta=1.0)

    def test_make_plot_log_paired_and_audit(self):
        tmp = self.make_dir()
        out = tmp / "out"
        proc = run_script(SKILL / "make_plot.py", SKILL / "assets/cases/log_paired/raw.csv",
                          SKILL / "assets/cases/log_paired/design.json", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        audit_proc = run_script(SKILL / "scripts/audit.py", SKILL / "assets/cases/log_paired/raw.csv",
                                SKILL / "assets/cases/log_paired/design.json", out)
        self.assertEqual(audit_proc.returncode, 0, audit_proc.stdout + audit_proc.stderr)
        report = json.loads(audit_proc.stdout)
        self.assertEqual(report["info"]["svg"]["gid_counts"], {"pts": 9, "mean": 3, "err": 3, "pair": 3})
        self.assertAlmostEqual(report["info"]["svg"]["svg_width_cm"], 9.0, delta=0.05)
        svg = (out / "figure.svg").read_text(encoding="utf-8")
        caption = (out / "caption.txt").read_text(encoding="utf-8")
        self.assertIn("geometric mean", caption)
        self.assertIn("<text", svg)
        self.assertNotIn("Date:", svg)

    def test_make_plot_ci95_plain_and_audit(self):
        tmp = self.make_dir()
        out = tmp / "out"
        proc = run_script(SKILL / "make_plot.py", SKILL / "assets/cases/ci95_plain/raw.csv",
                          SKILL / "assets/cases/ci95_plain/design.json", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        audit_proc = run_script(SKILL / "scripts/audit.py", SKILL / "assets/cases/ci95_plain/raw.csv",
                                SKILL / "assets/cases/ci95_plain/design.json", out)
        self.assertEqual(audit_proc.returncode, 0, audit_proc.stdout + audit_proc.stderr)
        report = json.loads(audit_proc.stdout)
        self.assertEqual(report["info"]["svg"]["gid_counts"], {"pts": 9, "mean": 2, "err": 2, "pair": 0})
        self.assertAlmostEqual(report["info"]["svg"]["svg_width_cm"], 7.0, delta=0.05)

    def test_outputs_are_deterministic(self):
        tmp = self.make_dir()
        out1, out2 = tmp / "o1", tmp / "o2"
        for out in (out1, out2):
            proc = run_script(SKILL / "make_plot.py", SKILL / "assets/example/raw.csv",
                              SKILL / "assets/example/design.json", out)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        for name in ("figure.svg", "figure.png", "caption.txt"):
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)

    def test_audit_detects_broken_outputs(self):
        tmp = self.make_dir()
        out = tmp / "out"
        proc = run_script(SKILL / "make_plot.py", SKILL / "assets/example/raw.csv",
                          SKILL / "assets/example/design.json", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cap_path = out / "caption.txt"
        original = cap_path.read_text(encoding="utf-8")
        cap_path.write_text(original.replace("arithmetic mean", "center value"), encoding="utf-8", newline="\n")
        bad = run_script(SKILL / "scripts/audit.py", SKILL / "assets/example/raw.csv",
                         SKILL / "assets/example/design.json", out)
        self.assertEqual(bad.returncode, 1)
        report = json.loads(bad.stdout)
        self.assertFalse(report["ok"])
        self.assertTrue(any("arithmetic mean" in p for p in report["problems"]))
        cap_path.write_text(original, encoding="utf-8", newline="\n")
        (out / "figure.png").unlink()
        missing = run_script(SKILL / "scripts/audit.py", SKILL / "assets/example/raw.csv",
                             SKILL / "assets/example/design.json", out)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("missing output file: figure.png", json.loads(missing.stdout)["problems"])

    def test_invalid_design_and_usage_errors(self):
        tmp = self.make_dir()
        raw_text = "treatment,mouse,well,y\nA,m1,w1,1\n"
        design = base_design()
        design.pop("error_bar")
        raw, spec = write_case(tmp, raw_text, design)
        proc = run_script(SKILL / "make_plot.py", raw, spec, tmp / "out")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("design error", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        usage = run_script(SKILL / "make_plot.py", raw)
        self.assertEqual(usage.returncode, 2)
        self.assertIn("usage", usage.stderr)
        raw_bad, spec_bad = write_case(tmp, "treatment,mouse,y\nA,m1,1\n", base_design())
        proc_bad = run_script(SKILL / "make_plot.py", raw_bad, spec_bad, tmp / "out2")
        self.assertEqual(proc_bad.returncode, 2)
        self.assertIn("missing required columns", proc_bad.stderr)

    def test_chart_with_all_empty_groups(self):
        tmp = self.make_dir()
        raw_text = "g,u,y\nA,a1,NA\nB,b1,\n"
        design = base_design(columns={"group": "g", "unit": "u", "technical": None, "value": "y"},
                             groups=["A", "B"])
        raw, spec = write_case(tmp, raw_text, design)
        out = tmp / "out"
        proc = run_script(SKILL / "make_plot.py", raw, spec, out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        audit_proc = run_script(SKILL / "scripts/audit.py", raw, spec, out)
        self.assertEqual(audit_proc.returncode, 0, audit_proc.stdout + audit_proc.stderr)
        report = json.loads(audit_proc.stdout)
        self.assertEqual(report["info"]["svg"]["gid_counts"], {"pts": 0, "mean": 0, "err": 0, "pair": 0})
        cap = (out / "caption.txt").read_text(encoding="utf-8")
        self.assertIn("A, n = 0 mice", cap)
        self.assertIn("B, n = 0 mice", cap)

    def test_plot_core_cli_prints_summary(self):
        proc = run_script(SKILL / "scripts/plot_core.py", SKILL / "assets/cases/ci95_plain/raw.csv",
                          SKILL / "assets/cases/ci95_plain/design.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual([g["n"] for g in payload["summary"]["groups"]], [4, 5])
        self.assertIn("95% CI", payload["caption"])
        bad = run_script(SKILL / "scripts/plot_core.py", SKILL / "assets/example/raw.csv")
        self.assertEqual(bad.returncode, 2)

    def test_skill_frontmatter_and_fictional_assets(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        front = text.split("---", 2)[1]
        self.assertRegex(front, r"(?m)^name: graphics-counts$")
        self.assertRegex(front, r"(?m)^description: .+")
        self.assertIn("geometric mean", front)
        for rel in ("make_plot.py", "scripts/plot_core.py", "scripts/render_mpl.py", "scripts/audit.py",
                    "references/contract.md", "references/statistics.md", "SUBMISSION.md",
                    "GITHUB_URL.txt", "LICENSE.txt", "agents/openai.yaml"):
            self.assertTrue((SKILL / rel).is_file(), rel)
        self.assertEqual((SKILL / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines(),
                         ["https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-counts",
                          "SKILL.md"])
        self.assertIn("Copyright (c) 2026 Ynotfound", (SKILL / "LICENSE.txt").read_text(encoding="utf-8"))
        design_files = sorted((SKILL / "assets").rglob("design.json"))
        self.assertEqual(len(design_files), 3)
        for path in design_files:
            note = json.loads(path.read_text(encoding="utf-8")).get("note", "")
            self.assertIn("Fictional", note, str(path))


if __name__ == "__main__":
    unittest.main()
