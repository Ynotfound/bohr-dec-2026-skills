"""Regression tests for the analysis-stats skill (Python stdlib unittest only).

Run from the repository root:
    python -B -m unittest discover -s tests -p test_analysis_stats_skill.py -v

The tests never write inside the skill directory; every temporary file goes to
a TemporaryDirectory (which honours the platform TMP/TEMP/PUBLIC_TMP).
"""
import hashlib
import json
import math
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "analysis-stats" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import analyze as A  # noqa: E402
import baseline_naive as BN  # noqa: E402
import charts as CH  # noqa: E402
import contract_fill as CF  # noqa: E402
import dataclean as DC  # noqa: E402
import statlib as S  # noqa: E402
import verify_result as V  # noqa: E402

PY = [sys.executable, "-B", "-X", "utf8"]


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def run_case(tmp, case_obj, files=None, task_text=None, boot=120, name="r1", alpha=0.05):
    """Write case.json (+ optional data files / task.md) under tmp/in_<name> and run the pipeline."""
    root = Path(tmp) / ("in_" + name)
    root.mkdir(parents=True, exist_ok=True)
    for fn, content in (files or {}).items():
        write_text(root / fn, content)
    cpath = write_text(root / "case.json", json.dumps(case_obj, ensure_ascii=False, indent=1))
    tpath = None
    if task_text is not None:
        tpath = write_text(root / "task.md", task_text)
    work = Path(tmp) / ("work_" + name)
    out = Path(tmp) / ("out_" + name) / "result.json"
    res, out_json, ctx, tables, loaded = A.run_pipeline(str(cpath), str(tpath) if tpath else None, None, str(work), str(out), alpha, boot)
    return res, out_json, cpath, tpath


def two_group_csv(sep=",", dup=True, missing=True):
    rows = ["sid,group,value,site"]
    a = [10.1, 9.8, 10.3, 10.0, 9.9, 10.2, 10.4, 9.7]
    b = [12.1, 11.8, 12.4, 12.0, 11.9, 12.2, 12.5, 11.7]
    i = 1
    for v in a:
        rows.append("%d,control,%.1f,lab1" % (i, v))
        i += 1
    if missing:
        rows.append("%d,control,NA,lab1" % i)
        i += 1
    for v in b:
        rows.append("%d,treated,%.1f,lab1" % (i, v))
        i += 1
    if dup:
        rows.append("%d,treated,%.1f,lab1" % (i - 1, b[-1]))
    return "\n".join(rows) + "\n"


class TestStatlib(unittest.TestCase):
    def test_describe_and_quantiles(self):
        xs = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]
        d = S.describe(xs)
        self.assertEqual(d["n"], 8)
        self.assertAlmostEqual(d["mean"], 5.0)
        self.assertAlmostEqual(d["sd"], math.sqrt(32.0 / 7.0), places=9)
        self.assertAlmostEqual(d["median"], 4.5)
        self.assertAlmostEqual(d["q1"], 4.0)
        self.assertAlmostEqual(d["q3"], 5.5)
        self.assertAlmostEqual(d["iqr"], 1.5)
        self.assertEqual((d["min"], d["max"]), (2.0, 9.0))
        lo, hi = d["ci_95_mean"]
        self.assertLess(lo, 5.0)
        self.assertGreater(hi, 5.0)
        self.assertEqual(S.quantile([1.0, 2.0, 3.0, 4.0], 0.5), 2.5)
        self.assertIsNone(S.describe([]))

    def test_normality_and_levene(self):
        grid = [float(i) for i in range(1, 21)]
        sw = S.shapiro_wilk(grid)
        self.assertGreater(sw["W"], 0.90)
        self.assertGreater(sw["p_value"], 0.05)
        self.assertEqual(S.normality_test(grid)["test"], "shapiro_wilk")
        self.assertEqual(S.normality_test([1.0, 2.0])["test"], "none")
        skewed = [1.0, 1.0, 1.0, 1.0, 1.0, 2.0, 1.0, 1.0, 1.0, 50.0]
        self.assertLess(S.shapiro_wilk(skewed)["p_value"], 0.01)
        dn = S.dagostino_k2([float(i) for i in range(1, 60)])
        self.assertIn("K2", dn)
        self.assertIn("p_value", dn)
        eq = S.levene([grid, [v + 1.0 for v in grid]])
        self.assertGreater(eq["p_value"], 0.5)
        neq = S.levene([[1.0, 2.0, 3.0, 4.0, 5.0, 6.0], [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]])
        self.assertLess(neq["p_value"], 0.05)
        self.assertEqual(neq["center"], "median")

    def test_t_distribution_and_two_group_methods(self):
        self.assertAlmostEqual(S.t_ppf(0.975, 8), 2.306004135, places=6)
        self.assertAlmostEqual(S.t_two_sided(S.t_ppf(0.975, 8), 8), 0.05, places=6)
        self.assertAlmostEqual(S.t_two_sided(-5.0, 8), 0.0010528257933665394, places=12)
        xs = [10.0, 11.0, 12.0, 13.0, 14.0]
        ys = [15.0, 16.0, 17.0, 18.0, 19.0]
        st = A._run_method("student_t", [xs, ys])
        self.assertEqual(st["statistic"]["df"], 8)
        self.assertAlmostEqual(st["statistic"]["t"], -5.0, places=9)
        self.assertAlmostEqual(st["p_value"], 0.0010528257933665394, places=12)
        wt = A._run_method("welch_t", [xs, ys])
        self.assertAlmostEqual(wt["statistic"]["t"], -5.0, places=9)
        mw = S.mann_whitney(xs, ys)
        self.assertEqual(mw["U1"], 0.0)
        self.assertEqual(mw["method"], "exact")
        self.assertAlmostEqual(mw["p_value"], 2.0 / 252.0, places=12)
        self.assertAlmostEqual(mw["auc"], 0.0)
        self.assertAlmostEqual(mw["rank_biserial_r"], -1.0)

    def test_anova_welch_kruskal(self):
        gs = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]]
        an = S.anova_oneway(gs)
        self.assertAlmostEqual(an["F"], 27.0, places=9)
        self.assertEqual((an["df1"], an["df2"]), (2, 6))
        self.assertAlmostEqual(an["p_value"], 0.001, places=9)
        self.assertAlmostEqual(an["eta_squared"], 0.9, places=9)
        self.assertGreater(an["omega_squared"], 0.8)
        self.assertLess(an["omega_squared"], 0.9)
        wa = S.welch_anova(gs)
        self.assertAlmostEqual(wa["F"], 23.142857142857142, places=6)
        self.assertEqual(wa["df1"], 2)
        kw = S.kruskal(gs)
        self.assertAlmostEqual(kw["H"], 7.2, places=9)
        self.assertEqual(kw["df"], 2)
        self.assertAlmostEqual(kw["epsilon_squared"], 0.9, places=9)
        self.assertLess(kw["p_value"], 0.05)

    def test_correlation_and_ols(self):
        x = [1.0, 2.0, 3.0, 4.0, 5.0]
        y = [2.0, 4.0, 5.0, 4.0, 5.0]
        pr = S.pearson(x, y)
        self.assertAlmostEqual(pr["r"], 0.7745966692414834, places=9)
        self.assertAlmostEqual(pr["p_value"], 0.12402706265755457, places=6)
        self.assertEqual(pr["ci_method"], "fisher_z")
        self.assertLess(pr["ci_95"][0], pr["r"])
        self.assertGreater(pr["ci_95"][1], pr["r"])
        sp = S.spearman(x, y)
        self.assertAlmostEqual(sp["rho"], 0.7378647873726218, places=9)
        kt = S.kendall_tau_b(x, y)
        self.assertAlmostEqual(kt["tau"], 0.6708203932499369, places=9)
        fit = S.ols(y, [x], ["x"])
        self.assertEqual(fit["names"], ["intercept", "x"])
        self.assertAlmostEqual(fit["coefficients"][0], 2.2, places=9)
        self.assertAlmostEqual(fit["coefficients"][1], 0.6, places=9)
        self.assertAlmostEqual(fit["r_squared"], 0.6, places=9)
        self.assertAlmostEqual(fit["residual_sd"], math.sqrt(0.8), places=9)
        self.assertAlmostEqual(fit["df_resid"], 3)
        self.assertEqual(len(fit["ci_95"]), 2)
        bad = S.ols([1.0, 2.0, 3.0], [[1.0, 2.0, 3.0], [2.0, 4.0, 6.0]], ["a", "b"])
        self.assertIn("error", bad)

    def test_contingency_fisher_binomial_intervals(self):
        chi = S.chi2_contingency([[10, 20], [30, 40]])
        self.assertAlmostEqual(chi["chi2"], 0.7936507936507936, places=9)
        self.assertAlmostEqual(chi["p_value"], 0.3729984836134872, places=9)
        self.assertEqual(chi["df"], 1)
        self.assertEqual(chi["n"], 100)
        self.assertEqual(chi["min_expected"], 12.0)
        self.assertAlmostEqual(chi["cramers_v"], 0.0890870806374748, places=9)
        ya = S.chi2_contingency([[10, 20], [30, 40]], yates=True)
        self.assertAlmostEqual(ya["chi2"], 0.4464285714285714, places=9)
        self.assertEqual(ya["method"], "chi_square_yates")
        fi = S.fisher_exact_2x2(1, 9, 11, 3)
        self.assertAlmostEqual(fi["p_value"], 0.002759456185220083, places=9)
        self.assertAlmostEqual(fi["odds_ratio"], 3.0 / 99.0, places=9)
        self.assertGreater(fi["odds_ratio_haldane"], fi["odds_ratio"])
        self.assertLess(fi["odds_ratio_haldane"], 1.0)
        self.assertLess(fi["odds_ratio_ci_95"][0], fi["odds_ratio_haldane"])
        self.assertGreater(fi["odds_ratio_ci_95"][1], fi["odds_ratio_haldane"])
        self.assertAlmostEqual(S.binom_test_two_sided(8, 10, 0.5), 0.109375, places=9)
        self.assertAlmostEqual(S.binom_test_two_sided(5, 10, 0.5), 1.0, places=9)
        w = S.wilson_interval(5, 10)
        self.assertAlmostEqual(w[0], 0.236593090512564, places=9)
        self.assertAlmostEqual(w[1], 0.7634069094874361, places=9)
        w0 = S.wilson_interval(0, 10)
        self.assertEqual(w0[0], 0.0)
        self.assertGreater(w0[1], 0.2)
        self.assertLess(w0[1], 0.35)
        cp = S.clopper_pearson(5, 10)
        self.assertAlmostEqual(cp[0], 0.18708602844739985, places=6)
        self.assertAlmostEqual(cp[1], 0.8129139715526001, places=6)
        self.assertEqual(S.clopper_pearson(0, 10)[0], 0.0)

    def test_effect_sizes_bootstrap_and_adjust(self):
        cd = S.cohens_d([10.0, 11.0, 12.0], [15.0, 16.0, 17.0])
        self.assertAlmostEqual(cd["d"], -5.0, places=9)
        self.assertAlmostEqual(cd["g"], -4.0, places=9)
        self.assertAlmostEqual(cd["j_correction"], 0.8, places=9)
        self.assertAlmostEqual(cd["sd_pooled"], 1.0, places=9)
        self.assertEqual(cd["ci_method"], "noncentral_t")
        self.assertLess(cd["ci_95_g"][0], cd["g"])
        self.assertGreater(cd["ci_95_g"][1], cd["g"])
        pe = S.paired_effect([1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertAlmostEqual(pe["mean_diff"], 3.0, places=9)
        self.assertAlmostEqual(pe["d_z"], 1.8973665961010275, places=9)
        self.assertLess(pe["ci_95_dz"][0], pe["d_z"])
        self.assertGreater(pe["ci_95_dz"][1], pe["d_z"])
        boot = S.bootstrap_ci(lambda a: S.mean(a), [[1.0, 2.0, 3.0, 4.0, 5.0]], n_boot=200, seed=1)
        self.assertEqual(len(boot), 2)
        self.assertLess(boot[0], boot[1])
        self.assertEqual(S.bootstrap_ci(lambda a: S.mean(a), [[1.0, 2.0, 3.0, 4.0, 5.0]], n_boot=200, seed=1), boot)
        ws = S.wilcoxon_signed_rank([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])
        self.assertEqual(ws["W_plus"], 28.0)
        self.assertEqual(ws["method"], "exact")
        self.assertAlmostEqual(ws["p_value"], 0.015625, places=9)
        adj = A.adjust_p([0.01, 0.04, 0.03, 0.2])
        self.assertEqual([round(v, 6) for v in adj["holm"]], [0.04, 0.09, 0.09, 0.2])
        self.assertAlmostEqual(adj["bh"][0], 0.04, places=9)
        self.assertAlmostEqual(adj["bh"][1], 0.053333333333333344, places=9)
        self.assertAlmostEqual(adj["bh"][2], 0.053333333333333344, places=9)
        self.assertAlmostEqual(adj["bh"][3], 0.2, places=9)
        self.assertEqual(S.magnitude_d(-1.1), "large")
        self.assertEqual(S.magnitude_d(0.3), "small")
        self.assertEqual(S.magnitude_r(0.4), "medium")
        self.assertEqual(S.magnitude_eta2(0.02), "small")
        self.assertEqual(S.magnitude_v(0.2, 1), "small")

    def test_wilcoxon_exact_handles_ties(self):
        r = S.wilcoxon_signed_rank([1.0, 2.0, 2.0, 3.0, 5.0, -1.0, 4.0, 2.0])
        self.assertEqual(r["method"], "exact")
        # exact conditional distribution over tied mid-ranks: 2 * 3 / 2^8
        self.assertAlmostEqual(r["p_value"], 0.0234375, places=12)
        r2 = S.wilcoxon_signed_rank([2.0, 1.0, 2.0, -2.0, 1.0, -2.0, 3.0, -2.0])
        self.assertEqual(r2["method"], "exact")
        self.assertAlmostEqual(r2["p_value"], 0.7265625, places=12)
        r0 = S.wilcoxon_signed_rank([0.0, 0.0, 1.0, 2.0])
        self.assertEqual((r0["n_nonzero"], r0["method"]), (2, "exact"))
        self.assertAlmostEqual(r0["p_value"], 0.5, places=12)


class TestDataClean(unittest.TestCase):
    def test_unit_tokens_and_identifier_names(self):
        self.assertEqual(DC.parse_number("350 kg/m3"), (350.0, "kg/m3", "ok"))
        self.assertEqual(DC.parse_number("12 mg/m^3"), (12.0, "mg/m^3", "ok"))
        self.assertEqual(DC.parse_number("2024-01-05")[2], "text")
        self.assertEqual(DC.parse_number("12:30")[2], "text")
        self.assertEqual(DC.parse_number("10^3")[2], "text")
        for nm in ("subject_id", "sample_id", "SampleID", "sid", "id", "编号", "rowid"):
            self.assertTrue(DC.looks_like_identifier_name(nm), nm)
        for nm in ("malic_acid", "residual_sugar", "chlorides", "score", "mid", "validity"):
            self.assertFalse(DC.looks_like_identifier_name(nm), nm)
        self.assertEqual(A.effective_role({"role": "numeric", "name": "malic_acid", "base_name": "malic_acid"}), "numeric")
        self.assertEqual(A.effective_role({"role": "numeric", "name": "subject_id", "base_name": "subject_id"}), "identifier")

    def test_csv_missing_duplicates_units_outliers(self):
        csv = ("sid,grp,val,conc\n"
               "1,A,10.5,1.2 mg/L\n"
               "2,A,11.0,0.0013 g/L\n"
               "3,A,NA,2.0 mg/L\n"
               "4,B,20.1,1.5 mg/L\n"
               "5,B,19.5,unknown\n"
               "6,B,21.0,1.7 mg/L\n"
               "6,B,21.0,1.7 mg/L\n"
               "7,B,250.0,1.9 mg/L\n")
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            p = write_text(Path(td) / "mini.csv", csv)
            raw = DC.discover_tables(p)
            self.assertEqual(len(raw), 1)
            tc = DC.analyze_table(raw[0])
        acc = tc["accounting"]
        self.assertEqual(acc["n_rows_input"], 8)
        self.assertEqual(acc["n_exact_duplicates_removed"], 1)
        self.assertEqual((acc["n_rows_after_dedup"], acc["n_rows_analyzed"]), (7, 7))
        self.assertEqual(acc["formula"], "n_rows_analyzed = n_rows_input - n_exact_duplicates_removed")
        dup = tc["cleaning"]["duplicates"]
        self.assertEqual(dup["removed"], [{"row": 8, "duplicate_of": 7}])
        cols = {c["name"]: c for c in tc["columns"]}
        self.assertEqual(cols["grp"]["role"], "categorical")
        self.assertEqual(cols["val"]["role"], "numeric")
        self.assertEqual(cols["val"]["n_missing"], 1)
        self.assertEqual(cols["conc"]["n_missing"], 1)
        self.assertEqual(cols["conc"]["unit"], "mg/L")
        led = cols["conc"]["unit_ledger"]
        self.assertEqual(led["status"], "converted")
        self.assertEqual(led["units_seen"], {"mg/L": 5, "g/L": 1})
        self.assertEqual(led["n_values_converted"], 1)
        self.assertEqual(tc["cleaning"]["missing"]["val"]["tokens"], {"NA": 1})
        self.assertEqual(tc["cleaning"]["missing"]["conc"]["tokens"], {"unknown": 1})
        recs = tc["records"]
        self.assertEqual([r["_row"] for r in recs], [2, 3, 4, 5, 6, 7, 9])
        self.assertIsNone(recs[2]["val"])
        self.assertIsNone(recs[4]["conc"])
        self.assertAlmostEqual(recs[1]["conc"], 1.3, places=9)
        self.assertAlmostEqual(recs[0]["val"], 10.5)
        self.assertAlmostEqual(recs[6]["val"], 250.0)
        ot = tc["cleaning"]["outliers"]["val"]
        self.assertEqual(ot["rows_iqr_15"], [9])
        self.assertEqual(ot["rows_extreme_3iqr"], [9])
        self.assertEqual(ot["n_iqr_15"], 1)
        self.assertEqual(ot["n_extreme_3iqr"], 1)

    def test_sentinel_constant_identifier(self):
        csv = ("sample_id,site,grp,reading\n"
               "S001,lab1,A,10.2\nS002,lab1,A,999\nS003,lab1,B,12.4\n"
               "S004,lab1,B,11.8\nS005,lab1,B,12.1\nS006,lab1,A,10.9\n"
               "S007,lab1,A,11.1\nS008,lab1,B,12.0\nS009,lab1,A,10.7\n")
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            p = write_text(Path(td) / "sent.csv", csv)
            tc = DC.analyze_table(DC.discover_tables(p)[0])
        cols = {c["name"]: c for c in tc["columns"]}
        self.assertEqual(cols["sample_id"]["role"], "identifier")
        self.assertEqual(cols["site"]["role"], "constant")
        self.assertEqual(cols["grp"]["role"], "categorical")
        self.assertIn("site", tc["cleaning"]["constant_columns"])
        self.assertIn("sample_id", tc["cleaning"]["identifier_columns"])
        sent = tc["cleaning"]["sentinels"]["reading"]
        self.assertEqual(sent[0]["value"], 999.0)
        self.assertEqual(sent[0]["count"], 1)
        self.assertEqual(len(tc["records"]), 9)

    def test_sqlite_field_ledger_and_dedup(self):
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            db = Path(td) / "mini.db"
            con = sqlite3.connect(str(db))
            con.execute("CREATE TABLE m (id INTEGER, grp TEXT, conc, act TEXT, qty NUMERIC, note TEXT)")
            con.executemany("INSERT INTO m VALUES (?,?,?,?,?,?)", [
                (1, "A", 1.5, "10.5", 2, "ok"),
                (1, "A", 1.5, "10.5", 2, "ok"),
                (2, "A", "2.5 mg/L", "11.0", "bad", "x"),
                (3, "B", None, None, None, None),
            ])
            con.commit()
            con.close()
            raw = DC.discover_tables(db)
            self.assertEqual(len(raw), 1)
            self.assertEqual(raw[0]["kind"], "sqlite")
            self.assertEqual(raw[0]["row_ids"], [1, 2, 3, 4])
            tc = DC.analyze_table(raw[0])
        self.assertEqual(tc["accounting"]["n_exact_duplicates_removed"], 1)
        self.assertEqual(tc["accounting"]["n_rows_analyzed"], 3)
        self.assertEqual([r["_row"] for r in tc["records"]], [1, 3, 4])
        self.assertEqual(tc["cleaning"]["duplicates"]["removed"], [{"row": 2, "duplicate_of": 1}])
        dbf = tc["cleaning"]["db_fields"]
        self.assertEqual(dbf["table"], "m")
        self.assertTrue(dbf["rowid_available"])
        self.assertIn("CREATE TABLE", dbf["sql"])
        cols = dbf["columns"]
        self.assertEqual(cols["conc"]["status"], "mixed_storage_classes")
        self.assertEqual(cols["conc"]["typeof_counts"].get("real"), 2)
        self.assertEqual(cols["conc"]["typeof_counts"].get("text"), 1)
        self.assertEqual(cols["conc"]["numeric_parsed_from_text"], 2)
        self.assertEqual(cols["act"]["declared_type"], "TEXT")
        self.assertEqual(cols["act"]["status"], "declared_text_parsed_numeric")
        self.assertEqual(cols["act"]["numeric_parsed_from_text"], 2)
        self.assertEqual(cols["qty"]["status"], "declared_numeric_parsed_text")
        self.assertEqual(cols["qty"]["numeric_parsed_from_text"], 0)
        self.assertEqual(cols["note"]["status"], "consistent")
        self.assertEqual(dbf["numeric_as_text_total"], 4)
        self.assertEqual(cols["grp"]["status"], "consistent")

    def test_csv_delimiter_encoding_and_bad_rows(self):
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            p = Path(td) / "semi.csv"
            p.write_bytes("id;group;val\n1;A;1,5\n2;A;2.5\n\n3;B;x\n".encode("utf-8-sig"))
            raw = DC.discover_tables(p)
            self.assertEqual(raw[0]["meta"]["encoding"], "utf-8-sig")
            self.assertEqual(raw[0]["meta"]["delimiter"], ";")
            tc = DC.analyze_table(raw[0])
        self.assertEqual(tc["accounting"]["n_rows_input"], 3)
        cols = {c["name"]: c for c in tc["columns"]}
        self.assertEqual(cols["val"]["role"], "categorical")
        self.assertFalse(cols["val"]["numeric_ok"])
        self.assertEqual(cols["val"]["values_preview"], ["1,5", "2.5", "x"])
        self.assertEqual(cols["group"]["role"], "categorical")
        self.assertEqual([(r["_row"], r["val"]) for r in tc["records"]], [(2, "1,5"), (3, "2.5"), (5, "x")])
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            p = write_text(Path(td) / "hdr.csv", "a,b\n")
            tc2 = DC.analyze_table(DC.discover_tables(p)[0])
        self.assertEqual(tc2["n_rows"], 0)
        self.assertEqual(tc2["accounting"]["n_rows_input"], 0)


class TestChartsAndContract(unittest.TestCase):
    def test_svg_charts_and_selection(self):
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            d = Path(td)
            paths = [
                CH.boxplot([("A", [1.0, 2.0, 3.0, 4.0]), ("B", [2.0, 3.0, 4.0, 9.0])], "box <t>", d / "box.svg", "val"),
                CH.bar_ci(["A", "B"], [2.5, 4.5], [1.0, 2.0], [4.0, 7.0], "bar", d / "bar.svg", "mean"),
                CH.histogram([1.0, 2.0, 2.0, 3.0, 4.0, 5.0, 5.0, 6.0], "hist", d / "hist.svg", "x"),
                CH.qq_plot([1.0, 2.0, 2.5, 3.0, 4.0, 5.5, 8.0], "qq", d / "qq.svg"),
                CH.scatter_ols([1.0, 2.0, 3.0, 4.0], [2.0, 4.1, 5.9, 8.2], 2.0, 0.1, "scatter", d / "sc.svg", "x", "y"),
                CH.missing_bar(["a", "b", "c"], [0.0, 12.5, 40.0], "missing", d / "miss.svg"),
            ]
            for p in paths:
                self.assertIsNotNone(p)
                fp = Path(p)
                self.assertTrue(fp.is_file())
                txt = fp.read_text("utf-8")
                self.assertTrue(txt.lstrip().startswith("<svg"))
                self.assertTrue(txt.rstrip().endswith("</svg>"))
                self.assertIn("http://www.w3.org/2000/svg", txt)
            self.assertIn("&lt;t&gt;", Path(paths[0]).read_text("utf-8"))
        expected = {"group_compare": "boxplot", "group_mean_ci": "bar_ci", "distribution": "histogram+qq",
                    "correlation": "scatter_ols", "missing": "missing_bar", "categorical": "bar_ci",
                    "regression_residual": "residual_vs_fitted"}
        self.assertEqual(set(CH.CHART_RULES.keys()), set(expected.keys()))
        for kind, ctype in expected.items():
            sel = CH.select_chart(kind, ["alt_a", "alt_b"])
            self.assertEqual(sel["purpose"], kind)
            self.assertEqual(sel["chart_type"], ctype)
            self.assertTrue(sel["reason"])
            self.assertEqual(sel["alternatives"], ["alt_a", "alt_b"])
        fallback = CH.select_chart("no_such_kind")
        self.assertEqual(fallback["chart_type"], "none")
        self.assertEqual(fallback["alternatives"], [])
        self.assertIsNone(CH.boxplot([("A", [])], "empty", "unused.svg"))

    def test_contract_fill_mapping_and_unmapped(self):
        case = {"output_contract": ["cleaned_table", "cleaning_log", "descriptive_statistics", "mystery_metric",
                                    "confidence_intervals", "interpretation", "db_fields"]}
        result = {"case_id": "x", "status": "ok", "cleaned_data": [{"a": 1}], "cleaning": {"b": 2},
                  "descriptive_stats": {"c": 3}, "confidence_intervals": [{"d": 4}],
                  "interpretation_zh": {"summary": "s"}, "database_fields": {"tables": {}}}
        out = CF.apply_contract(result, case)
        self.assertEqual(out["cleaned_table"], [{"a": 1}])
        self.assertEqual(out["cleaning_log"], {"b": 2})
        self.assertEqual(out["descriptive_statistics"], {"c": 3})
        self.assertEqual(out["interpretation"], {"summary": "s"})
        self.assertEqual(out["db_fields"], {"tables": {}})
        self.assertEqual(out["mystery_metric"]["status"], "not_auto_mapped")
        self.assertEqual(out["mystery_metric"]["contract_field"], "mystery_metric")
        oc = out["output_contract"]
        self.assertEqual(oc["fields_required"], case["output_contract"])
        self.assertEqual(oc["unmapped"], ["mystery_metric"])
        self.assertFalse(oc["all_mapped"])
        self.assertEqual(oc["mapped"]["cleaned_table"]["source"], "cleaned_data")
        self.assertEqual(out["status"], "partial")
        nested = {"output_schema": {"fields": [{"name": "cleaned_data"}, {"name": "custom_thing"}], "version": "1"}}
        self.assertEqual(CF.extract_contract_fields(nested), ["cleaned_data", "custom_thing"])
        plain = CF.apply_contract({"case_id": "y", "status": "ok"}, {})
        self.assertEqual(plain["output_contract"]["fields_required"], [])
        self.assertTrue(plain["output_contract"]["all_mapped"])
        self.assertEqual(plain["status"], "ok")
        self.assertEqual(CF.normalize("Cleaned Data / Final"), "cleaned_data_final")
        # nested container keys are traversed (not mistaken for field names); optional lists are ignored
        box = {"output_contract": {"required_fields": ["cleaned_data", "data_quality_report", "analysis_summary"],
                                   "optional": ["charts"], "description": "d"}}
        self.assertEqual(CF.extract_contract_fields(box), ["cleaned_data", "data_quality_report", "analysis_summary"])
        out2 = CF.apply_contract({"case_id": "z", "status": "ok", "cleaned_data": [], "data_quality": {"q": 1},
                                  "interpretation_zh": {"summary": "s"}, "charts": []}, box)
        self.assertEqual(out2["data_quality_report"], {"q": 1})
        self.assertEqual(out2["analysis_summary"], {"summary": "s"})
        self.assertEqual(out2["output_contract"]["mapped"]["data_quality_report"]["method"], "rule")
        self.assertEqual(out2["output_contract"]["unmapped"], [])
        self.assertEqual(out2["status"], "ok")


def multi_csv():
    """Synthetic 24-row table with a 3-level group, sex, pre/post scores, a value and a binary responder."""
    rng = random.Random(7)
    rows = ["id,group,sex,pre_score,post_score,value,responder"]
    i = 0
    for gi, g in enumerate(["A", "B", "C"]):
        n_male = 6 - 2 * gi
        for k in range(8):
            i += 1
            sex = "M" if k < n_male else "F"
            pre = round(10.0 + 2.0 * gi + rng.gauss(0.0, 1.2), 2)
            delta = (2.0 if g == "A" else 0.5 if g == "B" else -0.4) + rng.gauss(0.0, 0.8)
            post = round(pre + delta, 2)
            val = round(0.5 * pre + rng.gauss(0.0, 1.0), 2)
            resp = 1 if (k + 2 * gi) % 3 != 0 else 0
            rows.append("%d,%s,%s,%.2f,%.2f,%.2f,%d" % (i, g, sex, pre, post, val, resp))
    return "\n".join(rows) + "\n"


def skewed_two_group_csv():
    """Small two-group sample where the second group is strongly right-skewed (normality rejected)."""
    rows = ["sid,grp,score"]
    ctl = [1.02, 1.10, 0.98, 1.08, 1.04, 1.12, 1.00, 1.06]
    trt = [1.20, 1.35, 1.28, 1.50, 1.42, 1.31, 1.38, 9.50]
    i = 1
    for v in ctl:
        rows.append("%d,ctl,%.2f" % (i, v))
        i += 1
    for v in trt:
        rows.append("%d,trt,%.2f" % (i, v))
        i += 1
    return "\n".join(rows) + "\n"


class TestPipeline(unittest.TestCase):
    CONTRACT_11 = ["cleaned_data", "descriptive_statistics", "assumption_checks", "hypothesis_tests", "effect_sizes",
                   "confidence_intervals", "charts", "chart_selection", "interpretation", "code", "data_quality"]

    def test_two_group_pipeline_contract_verify_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            case = {"case_id": "syn-two", "data_files": ["data.csv"], "question": "q", "output_contract": self.CONTRACT_11}
            task = "比较两组 value 的差异，报告效应量与 95% 置信区间，并画图说明。"
            res, out_json, cpath, tpath = run_case(td, case, files={"data.csv": two_group_csv()}, task_text=task, boot=120, name="two")
            self.assertEqual(res["schema"], "statreport/1.0")
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["case_id"], "syn-two")
            self.assertEqual([t["name"] for t in res["data"]["tables"]], ["data"])
            tc = res["cleaning"]["tables"]["data"]
            self.assertEqual(tc["duplicates"]["removed"], [{"row": 19, "duplicate_of": 18}])
            self.assertEqual(tc["duplicates"]["n_exact_duplicate_rows"], 1)
            self.assertEqual(tc["missing"]["value"]["n_missing"], 1)
            self.assertEqual(res["accounting"]["totals"], {"n_rows_input": 18, "n_exact_duplicates_removed": 1, "n_rows_analyzed": 17})
            self.assertEqual(len(res["analyses"]), 1)
            a = res["analyses"][0]
            self.assertEqual(a["id"], "A01")
            self.assertEqual(a["type"], "group_comparison")
            self.assertEqual((a["factor"], a["outcome"]), ("group", "value"))
            self.assertEqual((a["n_used"], a["n_excluded_missing"]), (16, 1))
            self.assertEqual(a["primary"]["method"], "student_t")
            self.assertAlmostEqual(a["primary"]["p_value"], 3.75999e-10, delta=1e-15)
            self.assertTrue(a["primary"]["significant"])
            self.assertEqual([s["method"] for s in a["secondary"]], ["welch_t", "mann_whitney"])
            self.assertGreater(a["secondary"][0]["p_value"], 0)
            gs = {g["group"]: g for g in a["group_summary"]}
            self.assertEqual((gs["control"]["n"], gs["treated"]["n"]), (8, 8))
            self.assertAlmostEqual(gs["control"]["mean"], 10.05, places=9)
            self.assertAlmostEqual(gs["treated"]["mean"], 12.075, places=9)
            es = a["effect_size"]
            self.assertEqual(es["primary"], "hedges_g")
            self.assertAlmostEqual(es["hedges_g"], -7.254833, places=5)
            self.assertEqual(es["magnitude"], "large")
            self.assertLessEqual(es["ci_95_g"][0], es["hedges_g"])
            self.assertGreaterEqual(es["ci_95_g"][1], es["hedges_g"])
            self.assertEqual(a["ci"]["mean_diff_direction"], "control - treated")
            self.assertAlmostEqual(a["ci"]["mean_diff"], -2.025, places=9)
            self.assertEqual(a["multiple_comparison"]["family"], "group_outcome_tests")
            self.assertEqual(a["multiple_comparison"]["p_raw"], a["primary"]["p_value"])
            self.assertEqual(a["multiple_comparison"]["p_holm"], a["primary"]["p_adjusted_holm"])
            self.assertEqual(res["multiple_comparisons"]["families"]["group_outcome_tests"]["k"], 1)
            # contract: every requested field maps to a real top-level section and nothing is unmapped
            oc = res["output_contract"]
            self.assertEqual(oc["fields_required"], self.CONTRACT_11)
            self.assertEqual(oc["unmapped"], [])
            self.assertTrue(oc["all_mapped"])
            expected_sources = {"cleaned_data": "cleaned_data", "descriptive_statistics": "descriptive_stats",
                                "assumption_checks": "assumptions", "hypothesis_tests": "hypothesis_tests",
                                "effect_sizes": "effect_sizes", "confidence_intervals": "confidence_intervals",
                                "charts": "charts", "chart_selection": "chart_selection",
                                "interpretation": "interpretation_zh", "code": "code", "data_quality": "data_quality"}
            for f in self.CONTRACT_11:
                self.assertIn(f, res)
                self.assertEqual(oc["mapped"][f]["source"], expected_sources[f])
                self.assertEqual(oc["mapped"][f]["pointer"], "/" + expected_sources[f])
                self.assertEqual(res[f], res[expected_sources[f]])
            self.assertEqual(res["hypothesis_tests"][0]["id"], "A01")
            self.assertEqual(res["effect_sizes"][0]["effect_size"]["primary"], "hedges_g")
            self.assertAlmostEqual(res["confidence_intervals"][0]["ci"]["mean_diff"], -2.025, places=9)
            self.assertIn("levene", res["assumptions"]["A01"]["assumptions"])
            self.assertIn("analysis_id", res["charts"][0])
            # charts are real SVG files with selection metadata
            self.assertEqual([c["chart_type"] for c in res["charts"]], ["boxplot", "bar_ci", "missing_bar"])
            for c in res["charts"]:
                fp = out_json.parent / c["file"]
                self.assertTrue(fp.is_file(), c["file"])
                txt = fp.read_text("utf-8")
                self.assertTrue(txt.lstrip().startswith("<svg"))
                self.assertTrue(txt.rstrip().endswith("</svg>"))
                self.assertIn("xmlns", txt)
                self.assertTrue(c["reason"])
                self.assertTrue(c["alternatives"])
            self.assertTrue(all(p.get("generated") for p in res["chart_plan"]))
            self.assertEqual(len(res["chart_plan"]), len(res["charts"]))
            interp = res["interpretation_zh"]
            self.assertGreaterEqual(len(interp["summary"]), 20)
            self.assertTrue(any("A01" in s for s in interp["findings"]))
            self.assertIn("95%", interp["ci_meaning"])
            self.assertEqual(res["code"]["seed"], 20261224)
            self.assertTrue(res["code"]["scripts"])

            # full verification: structure + crosscheck recomputation + rerun comparison
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True, do_rerun=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])
            self.assertEqual(rc["n_failed"], 0)
            self.assertEqual(rc["crosschecked_analyses"], 1)
            self.assertGreaterEqual(rc["passed"], 100)

            # determinism: same inputs -> byte-identical result.json and charts
            out2 = Path(td) / "out_two_b" / "result.json"
            A.run_pipeline(str(cpath), str(tpath), None, str(Path(td) / "work_two_b"), str(out2), 0.05, 120)
            self.assertEqual(out_json.read_bytes(), out2.read_bytes())
            c1 = sorted((out_json.parent / "charts").glob("*.svg"))
            c2 = sorted((out2.parent / "charts").glob("*.svg"))
            self.assertEqual([p.name for p in c1], [p.name for p in c2])
            for p in c1:
                self.assertEqual(p.read_bytes(), (out2.parent / "charts" / p.name).read_bytes())

            # tampered copy of the result must fail verification (crosscheck recomputes from cleaned_data)
            tamper_dir = Path(td) / "tampered"
            tamper_dir.mkdir()
            shutil.copytree(out_json.parent / "charts", tamper_dir / "charts")
            tr = json.loads(out_json.read_text("utf-8"))
            tr["analyses"][0]["group_summary"][0]["mean"] += 1.0
            (tamper_dir / "result.json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
            rt = V.verify(str(tamper_dir / "result.json"), str(cpath), do_crosscheck=True)
            self.assertFalse(rt["ok"])
            self.assertGreaterEqual(rt["n_failed"], 1)
            self.assertTrue(any("crosscheck" in f["check"] for f in rt["failed"]))

    def test_method_switch_to_mann_whitney(self):
        with tempfile.TemporaryDirectory() as td:
            res, out_json, cpath, _ = run_case(td, {"case_id": "syn-skew", "data_files": ["s.csv"]},
                                               files={"s.csv": skewed_two_group_csv()},
                                               task_text="比较 grp 两组 score 的差异", boot=120, name="skew")
            self.assertEqual(res["status"], "ok")
            self.assertEqual(len(res["analyses"]), 1)
            a = res["analyses"][0]
            self.assertEqual(a["type"], "group_comparison")
            # second group is right-skewed and n<30 -> normality rejected -> rank test becomes primary
            self.assertEqual(a["primary"]["method"], "mann_whitney")
            self.assertAlmostEqual(a["primary"]["p_value"], 0.000155, places=8)
            self.assertTrue(a["primary"]["significant"])
            self.assertEqual(a["assumptions"]["normality"]["trt"]["p_value"] < 0.05, True)
            self.assertGreater(a["assumptions"]["normality"]["ctl"]["p_value"], 0.05)
            self.assertEqual([s["method"] for s in a["secondary"]], ["student_t", "welch_t"])
            for s in a["secondary"]:
                self.assertGreater(s["p_value"], 0.05)  # parametric tests miss the separation
            es = a["effect_size"]
            self.assertEqual(es["primary"], "rank_biserial_r")
            self.assertAlmostEqual(es["rank_biserial_r"], -1.0, places=9)
            self.assertEqual(es["magnitude"], "large")
            self.assertNotIn("hedges_g", es)
            self.assertIsNotNone(a["ci"]["rank_biserial_r_ci_95_bootstrap"])
            self.assertIsNotNone(a["ci"]["hodges_lehmann_shift"])
            self.assertAlmostEqual(a["ci"]["hodges_lehmann_shift"], -0.315, places=9)
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])
            self.assertEqual(rc["crosschecked_analyses"], 1)

    def test_multi_analysis_families_and_partial_contract(self):
        with tempfile.TemporaryDirectory() as td:
            task = ("比较 group 三组在 post_score 上的差异并报告效应量与置信区间；分析 post_score 与 value 的相关；"
                    "用回归分析 value 对 post_score 的影响；比较配对前后变化；分析 group 与 sex 的关联，并估计 responder 比例。")
            case = {"case_id": "syn-multi", "data_files": ["m.csv"], "output_contract": ["effect_sizes", "mystery_metric"]}
            res, out_json, cpath, _ = run_case(td, case, files={"m.csv": multi_csv()}, task_text=task, boot=120, name="multi")
            self.assertEqual(res["case_id"], "syn-multi")
            self.assertEqual(res["status"], "partial")  # downgraded because one contract field is unmapped
            oc = res["output_contract"]
            self.assertEqual(oc["unmapped"], ["mystery_metric"])
            self.assertFalse(oc["all_mapped"])
            self.assertEqual(oc["mapped"]["effect_sizes"]["source"], "effect_sizes")
            self.assertEqual(res["mystery_metric"]["status"], "not_auto_mapped")
            self.assertTrue(res.get("effect_sizes"))
            self.assertEqual(res["anomalies"]["failed_queries_or_steps"], [])
            types = [a["type"] for a in res["analyses"]]
            self.assertEqual(len(types), 10)
            self.assertEqual(types.count("group_comparison"), 3)
            self.assertEqual(types.count("correlation"), 3)
            for t in ("group_comparison", "correlation", "regression", "paired_comparison", "categorical_association", "proportion_test"):
                self.assertIn(t, types)
            by_type = {}
            for a in res["analyses"]:
                by_type.setdefault(a["type"], []).append(a)
            # 3x one-way ANOVA with 3 post-hoc pairs each, Holm/BH adjusted
            self.assertEqual(sorted(a["outcome"] for a in by_type["group_comparison"]), ["post_score", "pre_score", "value"])
            for a in by_type["group_comparison"]:
                self.assertEqual(a["factor"], "group")
                self.assertEqual(a["primary"]["method"], "oneway_anova")
                self.assertEqual(a["effect_size"]["primary"], "eta_squared")
                self.assertEqual(a["posthoc"]["n_pairs"], 3)
                self.assertEqual(len(a["posthoc"]["pairs"]), 3)
                for pair in a["posthoc"]["pairs"]:
                    self.assertGreaterEqual(pair["p_holm"], pair["p_raw"] - 1e-9)
                    self.assertLessEqual(pair["p_bh"], pair["p_holm"] + 1e-9)
            # correlations: all 3 pairs among the numeric outcomes
            pairs = sorted(tuple(a["variables"]) for a in by_type["correlation"])
            self.assertEqual(pairs, [("post_score", "value"), ("pre_score", "post_score"), ("pre_score", "value")])
            for a in by_type["correlation"]:
                self.assertEqual(a["primary"]["method"], "pearson")
                self.assertIn("spearman", [s["method"] for s in a["secondary"]])
            # regression: target chosen from the mentioned column, predictors mentioned first
            reg = by_type["regression"][0]
            self.assertEqual(reg["outcome"], "post_score")
            self.assertEqual(reg["predictors"], ["value", "pre_score"])
            self.assertEqual(reg["model"]["method"], "ols")
            self.assertEqual(reg["model"]["formula"], "post_score ~ value + pre_score")
            self.assertAlmostEqual(reg["model"]["r_squared"], 0.64833, places=4)
            self.assertEqual([c["term"] for c in reg["coefficients"]], ["intercept", "value", "pre_score"])
            self.assertIn("residual_normality", reg["assumptions"])
            self.assertGreaterEqual(len(reg["interpretation_zh"]), 20)
            # paired pre/post
            pd_ = by_type["paired_comparison"][0]
            self.assertEqual(pd_["variables"], ["pre_score", "post_score"])
            self.assertIn(pd_["primary"]["method"], ("paired_t", "wilcoxon"))
            self.assertIn("cohens_dz_ci_95", pd_["ci"])
            self.assertIn("normality_of_differences", pd_["assumptions"])
            # categorical association group x sex
            cat = by_type["categorical_association"][0]
            self.assertEqual(cat["variables"], ["group", "sex"])
            self.assertEqual(cat["primary"]["method"], "chi_square")
            self.assertEqual(cat["contingency_table"]["col_levels"], ["F", "M"])
            self.assertEqual(cat["contingency_table"]["counts"], [[2, 6], [4, 4], [6, 2]])
            self.assertAlmostEqual(cat["primary"]["p_value"], 0.135335, places=5)
            self.assertAlmostEqual(cat["effect_size"]["cramers_v"], 0.408248, places=5)
            # single proportion with exact binomial test + Wilson / Clopper-Pearson intervals
            prop = by_type["proportion_test"][0]
            self.assertEqual((prop["variable"], prop["events"], prop["n_used"]), ("responder", 16, 24))
            self.assertEqual(prop["primary"]["method"], "binomial_test")
            self.assertAlmostEqual(prop["primary"]["statistic"]["p0"], 0.5)
            self.assertAlmostEqual(prop["primary"]["p_value"], 0.15159, places=4)
            lo, hi = prop["ci"]["wilson_95"]
            self.assertLess(lo, 16.0 / 24.0)
            self.assertGreater(hi, 16.0 / 24.0)
            self.assertIn("clopper_pearson_95", prop["ci"])
            # multiplicity families
            fams = res["multiple_comparisons"]["families"]
            for fam in ("group_outcome_tests", "correlations", "paired_tests", "categorical_associations", "proportion_tests"):
                self.assertIn(fam, fams)
            self.assertEqual(fams["correlations"]["k"], 3)
            # chart types cover every analysis kind
            ctypes = [c["chart_type"] for c in res["charts"]]
            for ct in ("boxplot", "bar_ci", "scatter_ols", "histogram", "qq_plot"):
                self.assertIn(ct, ctypes)
            for c in res["charts"]:
                self.assertTrue((out_json.parent / c["file"]).is_file(), c["file"])
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])
            self.assertEqual(rc["n_failed"], 0)
            self.assertEqual(rc["crosschecked_analyses"], 10)

    def test_identifier_tokens_do_not_drop_measurement_columns(self):
        with tempfile.TemporaryDirectory() as td:
            rows = ["sample_id,group,malic_acid,residual_sugar,subject_id"]
            rng = random.Random(3)
            for i in range(1, 31):
                g = "A" if i <= 15 else "B"
                rows.append("S%02d,%s,%.2f,%.2f,%d" % (i, g, 1.0 + 0.05 * i + rng.gauss(0.0, 0.2),
                                                     2.0 + rng.gauss(0.0, 0.3), i))
            res, out_json, cpath, _ = run_case(td, {"case_id": "ids", "data_files": ["w.csv"]},
                                               files={"w.csv": "\n".join(rows) + "\n"},
                                               task_text="比较 group 两组 malic_acid 与 residual_sugar 的差异",
                                               boot=60, name="ids")
            dic = res["dictionary"]["w"]
            self.assertEqual(dic["malic_acid"]["effective_role"], "numeric")
            self.assertEqual(dic["residual_sugar"]["effective_role"], "numeric")
            self.assertEqual(dic["sample_id"]["effective_role"], "identifier")
            self.assertEqual(dic["subject_id"]["effective_role"], "identifier")
            gcs = [a for a in res["analyses"] if a["type"] == "group_comparison"]
            self.assertEqual(sorted(a["outcome"] for a in gcs), ["malic_acid", "residual_sugar"])
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])

    def test_edge_cases_do_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            # tiny groups made of full-row duplicates: after dedup only 1 observation per group remains
            tiny = "grp,val\nA,5\nA,5\nB,6\nB,6\n"
            res, out_json, cpath, _ = run_case(td, {"case_id": "edge-tiny", "data_files": ["e.csv"]},
                                               files={"e.csv": tiny}, task_text="比较 grp 的 val 差异", boot=60, name="tiny")
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["anomalies"]["failed_queries_or_steps"], [])
            self.assertEqual(res["accounting"]["totals"]["n_rows_input"], 4)
            self.assertEqual(res["accounting"]["totals"]["n_rows_analyzed"], 2)
            self.assertEqual(len(res["analyses"]), 1)
            a = res["analyses"][0]
            self.assertEqual(a["primary"]["method"], "mann_whitney")
            self.assertEqual(a["n_used"], 2)
            self.assertIsInstance(a["interpretation_zh"], str)
            self.assertEqual(res["output_contract"]["fields_required"], [])
            self.assertTrue(res["output_contract"]["all_mapped"])
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])
            # header-only CSV: table with zero rows, no analyses, no crash
            res_e, out_e, _, _ = run_case(td, {"case_id": "edge-empty", "data_files": ["h.csv"]},
                                          files={"h.csv": "a,b\n"}, task_text="分析数据", boot=60, name="empty")
            self.assertEqual(res_e["status"], "ok")
            self.assertEqual(res_e["analyses"], [])
            self.assertEqual(res_e["data"]["tables"][0]["n_rows_input"], 0)
            self.assertEqual(res_e["data"]["tables"][0]["n_rows_analyzed"], 0)
            self.assertTrue(out_e.is_file())
            rc_e = V.verify(str(out_e), str(Path(td) / "in_empty" / "case.json"))
            self.assertTrue(rc_e["ok"], rc_e["failed"][:3])
            # case that references a data file which is not present: still emits a result
            res_m, out_m, cpath_m, _ = run_case(td, {"case_id": "edge-miss", "data_files": ["missing.csv"]},
                                          files={}, task_text="分析数据", boot=60, name="miss")
            self.assertEqual(res_m["status"], "partial")  # zero tables loaded is reported honestly, never "ok"
            self.assertEqual(res_m["case_id"], "edge-miss")
            self.assertEqual(res_m["analyses"], [])
            self.assertEqual(len(res_m["inputs"]["files"]), 1)
            self.assertTrue(res_m["inputs"]["files"][0]["missing"])
            self.assertTrue(res_m["anomalies"]["failed_queries_or_steps"])
            self.assertTrue(res_m["manual_review"])
            self.assertTrue(out_m.is_file())
            rc_m = V.verify(str(out_m), str(cpath_m))
            self.assertTrue(rc_m["ok"], rc_m["failed"][:3])


class TestCli(unittest.TestCase):
    def test_inspect_plan_run_and_verify_cli(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            write_text(d / "d.csv", two_group_csv())
            write_text(d / "case.json", json.dumps({"case_id": "cli-demo", "data_files": ["d.csv"], "question": "q"}, ensure_ascii=False))
            write_text(d / "task.md", "比较 group 的差异")
            script = str(SCRIPTS / "analyze.py")
            r = subprocess.run(PY + [script, "inspect", "--case", "case.json", "--task", "task.md"],
                               cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, "inspect rc")
            self.assertIn("case_id: cli-demo", r.stdout)
            self.assertIn("table d [csv]", r.stdout)
            self.assertIn("role=categorical", r.stdout)
            r = subprocess.run(PY + [script, "plan", "--case", "case.json", "--task", "task.md"],
                               cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, "plan rc")
            self.assertIn("case_id: cli-demo", r.stdout)
            self.assertIn("planned group comparisons: 1 outcomes (value ...) ~ group", r.stdout)
            r = subprocess.run(PY + [script, "run", "--case", "case.json", "--task", "task.md",
                                     "--work", "w", "--out", "o/result.json", "--boot", "60"],
                               cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, "run rc")
            self.assertIn("case=cli-demo status=ok", r.stdout)
            self.assertIn("[run] contract: mapped=0 unmapped=0", r.stdout)
            res_path = d / "o" / "result.json"
            self.assertTrue(res_path.is_file())
            res = json.loads(res_path.read_text("utf-8"))
            self.assertEqual(res["case_id"], "cli-demo")
            self.assertEqual(len(res["analyses"]), 1)
            for c in res["charts"]:
                self.assertTrue((d / "o" / c["file"]).is_file(), c["file"])
            v = subprocess.run(PY + [str(SCRIPTS / "verify_result.py"), "--result", "o/result.json", "--case", "case.json",
                                     "--crosscheck", "--json"],
                               cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(v.returncode, 0, "verify rc")
            vj = json.loads(v.stdout)
            self.assertTrue(vj["ok"])
            self.assertEqual(vj["n_failed"], 0)
            self.assertEqual(vj["crosschecked_analyses"], 1)
            h = subprocess.run(PY + [script, "--help"], cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(h.returncode, 0)
            for word in ("inspect", "plan", "run", "demo"):
                self.assertIn(word, h.stdout)
            hv = subprocess.run(PY + [str(SCRIPTS / "verify_result.py"), "--help"], cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(hv.returncode, 0)
            self.assertIn("--crosscheck", hv.stdout)


class TestBaselineContrast(unittest.TestCase):
    def test_naive_enzyme_shortcuts_vs_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            rows = ["group,activity_U_mL"]
            a = [10.1, 9.8, 10.3, 10.0, 9.9, 10.2, 10.4]
            b = [12.1, 11.8, 12.4, 12.0, 11.9, 12.2, 12.5, 11.7]
            for v in a:
                rows.append("control,%.1f" % v)
            rows.append("control,NA")
            for v in b:
                rows.append("treated,%.1f" % v)
            rows.append("treated,%.1f" % b[-1])  # exact duplicate row
            ez = "\n".join(rows) + "\n"
            write_text(d / "ez.csv", ez)
            nv = BN.naive_case_enzyme(str(d / "ez.csv"))
            # naive baseline: keeps duplicate, zero-fills missing, no assumptions/effect/CI/multiplicity
            self.assertEqual(nv["n_rows_used"], 17)
            self.assertEqual(nv["duplicates_removed"], 0)
            self.assertEqual(nv["missing_reported"], 0)
            self.assertEqual(nv["assumption_tests"], 0)
            self.assertEqual(nv["effect_sizes"], 0)
            self.assertEqual(nv["confidence_intervals"], 0)
            self.assertEqual(nv["charts"], 0)
            self.assertFalse(nv["multiplicity_adjusted"])
            self.assertAlmostEqual(nv["group_means"]["control"], 8.8375, places=9)  # NA counted as 0
            self.assertIn("control_vs_treated", nv["pairwise_student_p"])
            res, out_json, cpath, _ = run_case(td, {"case_id": "ez", "data_files": ["ez.csv"]}, files={"ez.csv": ez},
                                               task_text="比较 group 两组 activity_U_mL 的差异", boot=120, name="ez")
            self.assertEqual(res["status"], "ok")
            tc = res["cleaning"]["tables"]["ez"]
            self.assertEqual(tc["duplicates"]["n_exact_duplicate_rows"], 1)
            self.assertEqual(tc["missing"]["activity_U_mL"]["n_missing"], 1)
            a_ = res["analyses"][0]
            self.assertEqual(a_["n_used"], 15)
            self.assertEqual(a_["n_excluded_missing"], 1)
            self.assertEqual(a_["primary"]["method"], "student_t")
            self.assertLess(a_["primary"]["p_value"], nv["pairwise_student_p"]["control_vs_treated"])
            self.assertGreater(a_["primary"]["p_value"], 0)
            self.assertNotAlmostEqual(a_["primary"]["p_value"], nv["pairwise_student_p"]["control_vs_treated"], places=4)
            self.assertIn("hedges_g", a_["effect_size"])
            self.assertIsNotNone(a_["ci"]["hedges_g_ci_95"])
            self.assertEqual(len(res["multiple_comparisons"]["families"]["group_outcome_tests"]["items"]), 1)

    def test_naive_assay_and_paired_shortcuts(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            db = d / "naive.db"
            con = sqlite3.connect(str(db))
            try:
                con.execute("CREATE TABLE m (id INTEGER, conc TEXT)")
                con.executemany("INSERT INTO m VALUES (?, ?)", [(1, "1.2"), (2, "3 g/L"), (3, None)])
                con.commit()
            finally:
                con.close()
            na = BN.naive_case_assay(str(db), table="m", col="conc")
            self.assertEqual(na["n_raw_rows"], 3)
            self.assertEqual(na["n_used"], 2)
            self.assertEqual(na["unparseable_dropped_silently"], 1)
            self.assertEqual(na["db_type_warnings"], 0)
            self.assertAlmostEqual(na["mean_ignoring_units"], 0.6, places=9)  # "3 g/L" dropped, NULL counted as 0
            pcsv = "arm,biomarker,score_pre,score_post,responder\nA,1.0,10,12,1\nA,2.0,10,13,0\nB,3.0,10,11,1\nB,4.0,10,10,0\n"
            write_text(d / "p.csv", pcsv)
            np_ = BN.naive_case_paired(str(d / "p.csv"))
            self.assertEqual(np_["n_pairs"], 4)
            self.assertEqual(np_["normality_checked"], 0)
            self.assertEqual(np_["effect_size"], 0)
            self.assertEqual(np_["ci"], 0)
            self.assertEqual(np_["levene_checked"], 0)
            self.assertEqual(np_["responder_ci"], 0)
            self.assertAlmostEqual(np_["responder_rate"], 0.5, places=9)


class TestDemo(unittest.TestCase):
    def test_synthetic_demo_cli_and_rerun_verify(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "demo"
            r = subprocess.run(PY + [str(SCRIPTS / "analyze.py"), "demo", "--work", str(work), "--boot", "120"],
                               cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, "demo rc")
            self.assertIn("[demo] case1:", r.stdout)
            self.assertIn("[demo] case2:", r.stdout)
            self.assertIn("[demo] case3:", r.stdout)
            self.assertIn("naive vs skill", r.stdout)
            summary = json.loads((work / "demo_summary.json").read_text("utf-8"))
            self.assertIn("虚构示例", summary["note"])
            self.assertIn("不代表官方", summary["note"])
            self.assertEqual(sorted(summary["outputs"].keys()), ["case1", "case2", "case3"])
            dirs = {"case1": "case1_enzyme", "case2": "case2_assay", "case3": "case3_paired"}
            for key, sub in dirs.items():
                rj = work / "demo_output" / key / "output" / "result.json"
                cj = work / "demo_input" / sub / "case.json"
                self.assertTrue(rj.is_file(), key)
                self.assertTrue(cj.is_file(), key)
                res = json.loads(rj.read_text("utf-8"))
                self.assertEqual(res["status"], "ok")
                self.assertGreater(len(res["analyses"]), 0)
                self.assertGreater(len(res["charts"]), 0)
                for c in res["charts"]:
                    self.assertTrue((rj.parent / c["file"]).is_file(), c["file"])
                self.assertEqual(res["output_contract"]["unmapped"], [])
                self.assertGreater(len(summary["comparison"][key]["rows"]), 0)
            rc = V.verify(str(work / "demo_output" / "case1" / "output" / "result.json"),
                          str(work / "demo_input" / "case1_enzyme" / "case.json"),
                          do_crosscheck=True, do_rerun=True,
                          task_path=str(work / "demo_input" / "case1_enzyme" / "task.md"))
            self.assertTrue(rc["ok"], rc["failed"][:3])
            self.assertEqual(rc["n_failed"], 0)
            self.assertEqual(rc["crosschecked_analyses"], 7)


class TestV3Math(unittest.TestCase):
    def test_kendall_fenwick_matches_bruteforce_with_ties(self):
        def brute(x, y):
            n = len(x)
            c = d = tx = ty = 0
            for i in range(n):
                for j in range(i + 1, n):
                    dx = x[i] - x[j]
                    dy = y[i] - y[j]
                    if dx == 0 and dy == 0:
                        continue
                    if dx == 0:
                        tx += 1
                    elif dy == 0:
                        ty += 1
                    elif dx * dy > 0:
                        c += 1
                    else:
                        d += 1
            den = math.sqrt((c + d + tx) * (c + d + ty))
            return (c - d) / den if den > 0 else None
        rng = random.Random(5)
        for n in (9, 30, 60, 90, 120):
            x = [rng.randint(0, 6) for _ in range(n)]
            y = [rng.randint(0, 6) for _ in range(n)]
            r = S.kendall_tau_b(x, y)
            self.assertAlmostEqual(r["tau"], brute(x, y), places=12)
            self.assertEqual(r["n"], n)
            self.assertEqual(r["method"], "kendall_tau_b_asymptotic_tie_corrected")
            self.assertGreater(r["p_value"], 0.0)
            self.assertLessEqual(r["p_value"], 1.0)
        # n=1030 with heavy ties: Fenwick O(n log n) agrees with the O(n^2) definition
        x = [rng.randint(1, 900) for _ in range(1030)]
        y = [rng.randint(1, 900) for _ in range(1030)]
        r = S.kendall_tau_b(x, y)
        self.assertAlmostEqual(r["tau"], brute(x, y), places=12)
        self.assertEqual(r["n"], 1030)
        self.assertAlmostEqual(S.kendall_tau_b([1, 2, 3, 4], [2, 4, 6, 8])["tau"], 1.0, places=12)
        self.assertAlmostEqual(S.kendall_tau_b([1, 2, 3, 4], [8, 6, 4, 2])["tau"], -1.0, places=12)
        self.assertIsNone(S.kendall_tau_b([1, 1, 1, 1], [2, 2, 2, 2]))
        self.assertIsNone(S.kendall_tau_b([1, 2], [1, 2]))

    def test_noncentral_t_cdf_reference_and_cohens_d(self):
        def ref_cdf(t, df, nc):
            if t < 0:
                return 1.0 - ref_cdf(-t, df, -nc)
            if t == 0:
                return S.norm_cdf(-nc)
            y = t * t / (t * t + df)
            lam = 0.5 * nc * nc
            half = df / 2.0
            ll = math.log(lam) if lam > 0 else 0.0
            tot = S.norm_cdf(-nc)
            for j in range(0, 500):
                if lam > 0:
                    pj = math.exp(j * ll - lam - math.lgamma(j + 1.0))
                    qj = (nc / math.sqrt(2.0)) * math.exp(j * ll - lam - math.lgamma(j + 1.5))
                else:
                    pj = 1.0 if j == 0 else 0.0
                    qj = (nc / math.sqrt(2.0)) / math.gamma(1.5) if j == 0 else 0.0
                if pj == 0.0 and qj == 0.0 and j > abs(nc) + 20:
                    break
                tot += 0.5 * pj * S.betainc(j + 0.5, half, y) + 0.5 * qj * S.betainc(j + 1.0, half, y)
            return min(1.0, max(0.0, tot))
        for t, df, nc in [(2.5, 10, 0.0), (2.5, 10, 3.0), (-1.8, 24, -2.5), (0.4, 5, 1.2),
                          (3.2, 40, 8.0), (6.0, 8, -12.0), (0.0, 10, 1.5), (1.0, 2, 2.0)]:
            self.assertAlmostEqual(S.noncentral_t_cdf(t, df, nc), ref_cdf(t, df, nc), places=9)
        # nc=0 reduces to the central t distribution; CDF decreases in nc for t > 0
        self.assertAlmostEqual(2.0 * S.noncentral_t_cdf(-2.5, 10, 0.0), S.t_two_sided(2.5, 10), places=10)
        cdfs = [S.noncentral_t_cdf(2.0, 12, nc) for nc in (-4.0, -1.0, 0.0, 1.0, 4.0)]
        self.assertTrue(all(cdfs[i] > cdfs[i + 1] for i in range(len(cdfs) - 1)))
        for target in (0.975, 0.025):
            nc = S._solve_nc(target, 2.5, 10)
            self.assertAlmostEqual(S.noncentral_t_cdf(2.5, 10, nc), target, places=6)
        x = [10.1, 9.8, 10.3, 10.0, 9.9, 10.2, 10.4, 9.7]
        y = [12.1, 11.8, 12.4, 12.0, 11.9, 12.2, 12.5, 11.7]
        pt = S.cohens_d_point(x, y)
        full = S.cohens_d(x, y)
        self.assertEqual(pt["d"], full["d"])
        self.assertEqual(pt["g"], full["g"])
        self.assertAlmostEqual(pt["d"], full["mean_diff"] / full["sd_pooled"], places=12)
        self.assertIsNone(pt["ci_95"])
        self.assertIsNone(pt["ci_95_g"])
        self.assertEqual(pt["ci_method"], "not_computed")
        self.assertEqual(full["ci_method"], "noncentral_t")
        lo, hi = full["ci_95"]
        self.assertLess(lo, full["d"])
        self.assertGreater(hi, full["d"])
        j = full["j_correction"]
        self.assertAlmostEqual(j, 1.0 - 3.0 / (4.0 * 16 - 9.0), places=12)
        self.assertAlmostEqual(full["ci_95_g"][0], lo * j, places=12)
        self.assertAlmostEqual(full["ci_95_g"][1], hi * j, places=12)
        self.assertLess(hi - lo, 8.0)


class TestContractV3(unittest.TestCase):
    def test_v3_alias_table_and_priority(self):
        sections = {k: {} for k in ["artifacts", "self_check", "cleaning", "dictionary", "hypothesis_tests",
                                    "effect_sizes", "confidence_intervals", "interpretation_zh", "chart_selection",
                                    "chart_plan", "code", "database_fields", "multiple_comparisons", "data_quality",
                                    "manual_review", "anomalies", "inputs", "sources", "missing_report",
                                    "assumptions", "outliers_report", "status", "case_id"]}
        pairs = [("artifacts", "artifacts"), ("产物", "artifacts"), ("output_files", "artifacts"),
                 ("result_json", "artifacts"), ("self_check", "self_check"), ("verification_checks", "self_check"),
                 ("自检", "self_check"), ("cleaning_summary", "cleaning"), ("cleaning_actions", "cleaning"),
                 ("data_dictionary", "dictionary"), ("variable_definitions", "dictionary"),
                 ("inferential_results", "hypothesis_tests"), ("tests_performed", "hypothesis_tests"),
                 ("effect_size_estimates", "effect_sizes"), ("ci_estimates", "confidence_intervals"),
                 ("key_findings", "interpretation_zh"), ("chart_rationale", "chart_selection"),
                 ("figure_specs", "chart_plan"), ("code_evidence", "code"), ("db_schema_check", "database_fields"),
                 ("multiple_testing_correction", "multiple_comparisons"), ("quality_assurance", "data_quality"),
                 ("review_items", "manual_review"), ("failure_notes", "anomalies"), ("input_files", "inputs"),
                 ("missing_summary", "missing_report"), ("assumption_check", "assumptions"),
                 ("outlier_check", "outliers_report")]
        for field, target in pairs:
            self.assertEqual(CF.resolve_field(field, sections), (target, "alias"), field)
        # "inputs" must point at the result's own inputs section, not sources
        self.assertEqual(CF.resolve_field("inputs", {"inputs": 1, "sources": 2}), ("inputs", "alias"))
        self.assertEqual(CF.resolve_field("data_quality_report", sections), ("data_quality", "rule"))
        self.assertEqual(CF.resolve_field("mystery_metric", sections), (None, None))

    def test_v3_contract_extraction_shapes(self):
        self.assertEqual(CF.extract_contract_fields({"output_contract": "case_id, status, cleaning_log, artifacts, self_check"}),
                         ["case_id", "status", "cleaning_log", "artifacts", "self_check"])
        self.assertEqual(CF.extract_contract_fields({"output_contract": "artifacts"}), ["artifacts"])
        self.assertEqual(CF.extract_contract_fields({"output_contract": "all fields are required per case.json."}), [])
        fk = {"output_contract": {"result.json": {"required_fields": ["case_id", "artifacts"]}, "report.md": ["charts"]}}
        self.assertEqual(CF.extract_contract_fields(fk), ["case_id", "artifacts", "charts"])
        nested = {"meta": {"spec": {"output_contract": {"fields": ["data_dictionary", "self_check"]}}}}
        self.assertEqual(CF.extract_contract_fields(nested), ["data_dictionary", "self_check"])
        self.assertEqual(CF.extract_contract_fields({"data": {"files": [{"output_contract": ["bogus_field"]}]}}), [])
        self.assertEqual(CF.extract_contract_fields({"contract": ["case_id", "status"]}), ["case_id", "status"])
        named = {"output_contract": [{"name": "cleaned_data"}, {"field": "artifacts"}]}
        self.assertEqual(CF.extract_contract_fields(named), ["cleaned_data", "artifacts"])
        out = CF.apply_contract({"case_id": "z", "status": "ok", "artifacts": {"n_files": 1},
                                 "self_check": {"all_passed": True}},
                                {"output_contract": ["artifacts", "self_check", "weird_field"]})
        self.assertEqual(out["artifacts"], {"n_files": 1})
        self.assertEqual(out["self_check"], {"all_passed": True})
        self.assertEqual(out["output_contract"]["mapped"]["self_check"],
                         {"source": "self_check", "pointer": "/self_check", "method": "alias"})
        self.assertEqual(out["output_contract"]["unmapped"], ["weird_field"])
        self.assertEqual(out["weird_field"]["status"], "not_auto_mapped")
        self.assertEqual(out["status"], "partial")


class TestPipelineV3(unittest.TestCase):
    def test_coded_factor_promotion_and_artifacts_selfcheck(self):
        rng = random.Random(11)
        rows = ["id,segment,score"]
        i = 0
        for c in (0, 1, 2):
            for _ in range(7):
                i += 1
                rows.append("%d,%d,%.2f" % (i, c, round(1.5 * c + rng.gauss(0, 0.7), 2)))
        seg_csv = "\n".join(rows) + "\n"
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            case = {"case_id": "coded", "data_files": ["coded.csv"],
                    "output_contract": {"required_fields": ["case_id", "status", "artifacts", "self_check",
                                                           "mystery_metric"]}}
            res, out_json, cpath, tpath = run_case(td, case, files={"coded.csv": seg_csv},
                                                   task_text="比较不同 segment 组间 score 的差异。",
                                                   boot=120, name="coded")
            self.assertEqual(res["status"], "partial")  # honest downgrade because of mystery_metric
            self.assertEqual(res["output_contract"]["unmapped"], ["mystery_metric"])
            self.assertEqual(res["mystery_metric"]["status"], "not_auto_mapped")
            self.assertEqual(res["output_contract"]["mapped"]["artifacts"], {"source": "artifacts", "pointer": "/artifacts", "method": "alias"})
            self.assertEqual(res["output_contract"]["mapped"]["self_check"]["source"], "self_check")
            a = res["analyses"][0]
            self.assertEqual(a["type"], "group_comparison")
            self.assertEqual((a["factor"], a["outcome"]), ("segment", "score"))
            self.assertEqual(sorted(g["group"] for g in a["group_summary"]), ["0", "1", "2"])
            self.assertEqual(a["n_used"], 21)
            sc = res["self_check"]
            self.assertEqual(sc["n_checks"], len(sc["checks"]))
            self.assertEqual(sc["n_checks"], 9)
            self.assertEqual(sc["n_passed"], sum(1 for c in sc["checks"] if c["pass"]))
            self.assertTrue(sc["all_passed"])
            art = res["artifacts"]
            self.assertEqual(art["n_files"], 1 + len(art["charts"]) + len(art["scripts"]))
            self.assertEqual([c["file"] for c in art["charts"]],
                             ["charts/" + Path(c["file"]).name for c in res["charts"]])
            for c in art["charts"]:
                blob = (out_json.parent / c["file"]).read_bytes()
                self.assertEqual(len(blob), c["bytes"])
                self.assertEqual(hashlib.sha256(blob).hexdigest(), c["sha256"])
            self.assertIn("analyze.py", art["scripts"])
            self.assertIn("contrast.py", art["scripts"])
            self.assertNotIn(str(d), out_json.read_text("utf-8"))
            v = V.verify(str(out_json), str(cpath), do_crosscheck=True, do_rerun=True, task_path=str(tpath))
            self.assertTrue(v["ok"], v["failed"][:3])
            self.assertEqual(v["n_failed"], 0)
            self.assertGreaterEqual(v["crosschecked_analyses"], 1)

    def test_data_suffix_and_numeric_category_labels(self):
        with tempfile.TemporaryDirectory() as td:
            res, out_json, cpath, _ = run_case(td, {"case_id": "dotdata", "data_files": ["metrics.data"]},
                                               files={"metrics.data": two_group_csv()},
                                               task_text="比较 group 两组 value 的差异", boot=120, name="dd")
            self.assertEqual(res["status"], "ok")
            self.assertIn("metrics", res["accounting"]["tables"])
            self.assertEqual(res["analyses"][0]["type"], "group_comparison")
            self.assertEqual(res["analyses"][0]["primary"]["method"], "student_t")
            self.assertTrue(V.verify(str(out_json), str(cpath), do_crosscheck=True)["ok"])
        with tempfile.TemporaryDirectory() as td:
            rows = ["id,class,score"]
            data = [(1, 2.1), (1, 2.3), (1, 1.9), (1, 2.0), (1, 2.2), (2, 3.1), (2, 3.3), (2, 2.9),
                    (2, 3.0), (2, 3.2), (3, 4.1), (3, 4.3), (3, 3.9), (3, 4.0), (3, 4.2)]
            for i, (c, v) in enumerate(data, 1):
                rows.append("%d,%d,%.1f" % (i, c, v))
            res, out_json, cpath, _ = run_case(td, {"case_id": "cls", "data_files": ["cls.csv"]},
                                               files={"cls.csv": "\n".join(rows) + "\n"},
                                               task_text="比较 class 各组 score 的差异", boot=120, name="cls")
            self.assertEqual(res["status"], "ok")
            rec0 = res["cleaned_data"][0]["records"][0]
            self.assertEqual(rec0["class"], "1")  # integer-coded category normalised to a label string
            a = res["analyses"][0]
            self.assertEqual((a["factor"], a["outcome"]), ("class", "score"))
            self.assertEqual([g["group"] for g in a["group_summary"]], ["1", "2", "3"])
            self.assertTrue(V.verify(str(out_json), str(cpath), do_crosscheck=True)["ok"])


class TestContrastScript(unittest.TestCase):
    def test_contrast_script_on_same_data(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            write_text(d / "data" / "m.csv",
                       "g,y,x\nA,1.0,2.0\nA,2.0,2.5\nA,,\nB,3.0,4.0\nB,4.0,4.5\nB,4.0,4.5\nC,5.0,6.0\nC,6.0,7.0\nC,6.5,7.5\n")
            case = {"case_id": "t-contrast", "data_files": ["data/m.csv"],
                    "output_contract": {"required_fields": ["case_id", "status", "artifacts", "self_check",
                                                           "cleaning_summary", "data_dictionary"]}}
            write_text(d / "case.json", json.dumps(case, ensure_ascii=False))
            write_text(d / "task.md", "比较 g 组间 y 的差异，分析 x 与 y 的相关性。")
            outp = d / "out" / "baseline_contrast.json"
            r = subprocess.run(PY + [str(SCRIPTS / "contrast.py"), "--case", str(d / "case.json"),
                                     "--work", str(d / "work"), "--out", str(outp), "--boot", "120"],
                               cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr[-400:])
            self.assertIn("[contrast]", r.stdout)
            payload = json.loads(outp.read_text("utf-8"))
            self.assertIn("并非官方基础 Agent", payload["note"])
            self.assertIn("同一份输入数据", payload["note"])
            self.assertTrue(payload["generated_by"].startswith("scripts/contrast.py"))
            self.assertEqual(payload["errors"], [])
            self.assertEqual(payload["skill_status"], "ok")
            comp = payload["comparison"]
            self.assertEqual(len(comp), 12)
            self.assertEqual([c["dimension"] for c in comp][0], "样本量与重复记录")
            self.assertEqual([c["dimension"] for c in comp][-1], "可核验性与交付物")
            naive, skill = payload["summary"]["naive"], payload["summary"]["skill"]
            self.assertEqual(naive["n_rows_used"], 9)  # duplicate row kept on the naive side
            self.assertEqual(naive["duplicates_removed"], 0)
            self.assertEqual(naive["missing_zero_filled"], 2)
            self.assertEqual(skill["n_missing_cells"], 2)
            self.assertEqual(naive["assumption_tests"], 0)
            self.assertEqual(naive["effect_sizes"], 0)
            self.assertEqual(naive["confidence_intervals"], 0)
            self.assertFalse(naive["multiplicity_adjusted"])
            self.assertEqual(naive["charts"], 0)
            self.assertEqual(naive["self_check"], "none")
            self.assertGreaterEqual(skill["assumption_checks"], 1)
            self.assertGreaterEqual(skill["n_effect_sizes"], 3)
            self.assertEqual(skill["n_confidence_intervals"], 3)
            self.assertGreaterEqual(skill["n_charts"], 1)
            self.assertEqual(skill["contract_mapped"], 6)
            self.assertEqual(skill["contract_unmapped"], 0)
            self.assertTrue(skill["self_check"].endswith("/9"))
            self.assertGreaterEqual(len(payload["analysis_pairs"]), 3)
            gc = [p for p in payload["analysis_pairs"] if p["type"] == "group_comparison"]
            self.assertEqual(len(gc), 2)
            self.assertTrue(gc[0]["naive_method"].startswith("min pairwise Student t (k=3"))
            self.assertEqual(gc[0]["naive_n_used"], 9)
            self.assertEqual(gc[0]["naive_zero_filled"], 1)
            self.assertEqual(gc[0]["skill_n_used"], 7)
            self.assertEqual(gc[0]["skill_posthoc_pairs"], 3)
            self.assertEqual(gc[0]["skill_method"], "kruskal_wallis")
            self.assertNotEqual(gc[0]["naive_p"], gc[0]["skill_p"])
            corr = [p for p in payload["analysis_pairs"] if p["type"] == "correlation"][0]
            self.assertEqual(corr["naive_method"], "pearson (zero-filled, no normality check)")
            self.assertEqual((corr["naive_n_used"], corr["skill_n_used"]), (9, 7))
            self.assertNotEqual(corr["naive_r"], corr["skill_r"])
            self.assertNotIn(str(d), outp.read_text("utf-8"))
            outp2 = d / "out2" / "baseline_contrast.json"
            r2 = subprocess.run(PY + [str(SCRIPTS / "contrast.py"), "--case", str(d / "case.json"),
                                      "--work", str(d / "work2"), "--out", str(outp2), "--boot", "120"],
                                cwd=td, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r2.returncode, 0)
            self.assertEqual(outp.read_bytes(), outp2.read_bytes())


class TestV4(unittest.TestCase):
    def test_v4_contract_shapes_and_aliases(self):
        dl = {"output_contract": {"deliverables": ["cleaned_data", "charts",
                                                   {"name": "method_selection", "required": True}]}}
        self.assertEqual(CF.extract_contract_fields(dl), ["cleaned_data", "charts", "method_selection"])
        zh = {"output_contract": "case_id，status；cleaning_log、artifacts"}
        self.assertEqual(CF.extract_contract_fields(zh), ["case_id", "status", "cleaning_log", "artifacts"])
        mixed = {"output_contract": {"required_fields": ["result.json", "charts/*.svg", "cleaned_data", "report.md"]}}
        self.assertEqual(CF.extract_contract_fields(mixed), ["cleaned_data"])
        fl = {"output_contract": {"deliverables": [
            {"file": "result.json", "required_fields": ["case_id", "method_selection"]},
            {"file": "charts/01.svg", "required_fields": ["charts"]}]}}
        self.assertEqual(CF.extract_contract_fields(fl), ["case_id", "method_selection", "charts"])
        sections = {k: {} for k in ["method_selection", "multiple_comparisons", "environment", "descriptive_stats",
                                    "cleaning", "assumptions", "dictionary", "accounting", "self_check", "artifacts",
                                    "code", "data_quality", "missing_report", "interpretation_zh", "charts"]}
        pairs = [("method_selection", "method_selection"), ("方法选择", "method_selection"),
                 ("posthoc_tests", "multiple_comparisons"), ("random_seed", "environment"),
                 ("missing_handling", "cleaning"), ("data_summary", "descriptive_stats"),
                 ("样本量", "accounting"), ("统计假设", "assumptions"), ("复现说明", "code"),
                 ("deliverables", "artifacts"), ("数据质量", "data_quality")]
        for field, target in pairs:
            self.assertEqual(CF.resolve_field(field, sections), (target, "alias"), field)
        self.assertEqual(CF.resolve_field("method_rationale_note", sections), ("method_selection", "rule"))
        self.assertEqual(CF.resolve_field("missing_value_report", sections), ("missing_report", "alias"))
        out = CF.apply_contract({"case_id": "v4", "status": "ok", "cleaned_data": [{"a": 1}],
                                 "method_selection": {"by_analysis": {}}, "charts": ["c.svg"]},
                                {"output_contract": {"deliverables": ["cleaned_data", "method_selection", "charts"]}})
        self.assertEqual(out["method_selection"], {"by_analysis": {}})
        self.assertEqual(out["output_contract"]["unmapped"], [])
        self.assertEqual(out["status"], "ok")

    def test_v4_sentinel_gating_and_unit_labels(self):
        self.assertEqual(DC.split_header_unit("Cement (component 1)(kg in a m^3 mixture)"),
                         ("Cement (component 1)", "kg/m^3"))
        self.assertEqual(DC.split_header_unit("Concrete compressive strength(MPa, megapascals)"),
                         ("Concrete compressive strength", "MPa"))
        self.assertEqual(DC.split_header_unit("conc (mg/L)"), ("conc", "mg/L"))
        self.assertEqual(DC.split_header_unit("age (day)"), ("age", "day"))
        in_range = "id,site,grp,proline\n" + "\n".join(
            "S%03d,lab1,%s,%s" % (i + 1, "A" if i % 2 else "B", v)
            for i, v in enumerate([500, 700, 800, 900, 999, 1100, 1200, 1300, 1400, 1600])) + "\n"
        with tempfile.TemporaryDirectory(prefix="as-test-") as td:
            p = write_text(Path(td) / "inrange.csv", in_range)
            tc = DC.analyze_table(DC.discover_tables(p)[0])
            self.assertEqual(tc["cleaning"]["sentinels"]["proline"], [])
            self.assertIn("sentinel_policy", tc["cleaning"])
            out_range = ("sample_id,site,grp,reading\n"
                         "S001,lab1,A,10.2\nS002,lab1,A,999\nS003,lab1,B,12.4\nS004,lab1,B,11.8\n"
                         "S005,lab1,B,12.1\nS006,lab1,A,10.9\nS007,lab1,A,11.1\nS008,lab1,B,12.0\nS009,lab1,A,10.7\n")
            p2 = write_text(Path(td) / "outrange.csv", out_range)
            tc2 = DC.analyze_table(DC.discover_tables(p2)[0])
            sent = tc2["cleaning"]["sentinels"]["reading"]
            self.assertEqual(sent[0]["value"], 999.0)
            self.assertEqual(sent[0]["rule"], "exact_sentinel_code_and_extreme_vs_rest")
            mixed = ('"Cement (component 1)(kg in a m^3 mixture)","Concrete compressive strength(MPa, megapascals)",age (day)\n'
                     "540,79.99,7\n332,61.89,14\n265,56.84,28\n310,53.75,56\n")
            p3 = write_text(Path(td) / "uci.csv", mixed)
            tc3 = DC.analyze_table(DC.discover_tables(p3)[0])
            cols = {c["name"]: c for c in tc3["columns"]}
            cem = cols["Cement (component 1)(kg in a m^3 mixture)"]
            self.assertEqual((cem["base_name"], cem["header_unit"], cem["unit"]),
                             ("Cement (component 1)", "kg/m^3", "kg/m^3"))
            ccs = cols["Concrete compressive strength(MPa, megapascals)"]
            self.assertEqual((ccs["base_name"], ccs["header_unit"], ccs["unit"]),
                             ("Concrete compressive strength", "MPa", "MPa"))
            age = cols["age (day)"]
            self.assertEqual((age["base_name"], age["unit"]), ("age", "day"))

    def test_v4_pipeline_cis_chart_and_method_summary(self):
        task = ("比较 group 三组在 post_score 上的差异并报告效应量与置信区间；分析 post_score 与 value 的相关；"
                "用回归分析 value 对 post_score 的影响；比较配对前后变化；分析 group 与 sex 的关联，并估计 responder 比例。")
        with tempfile.TemporaryDirectory() as td:
            case = {"case_id": "syn-v4", "data_files": ["m.csv"],
                    "output_contract": {"required_fields": ["method_selection", "artifacts", "self_check"]}}
            res, out_json, cpath, _ = run_case(td, case, files={"m.csv": multi_csv()}, task_text=task, boot=120, name="v4")
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["output_contract"]["mapped"]["method_selection"]["source"], "method_selection")
            ms = res["method_selection"]
            self.assertEqual(set(ms["by_analysis"].keys()), {a["id"] for a in res["analyses"]})
            self.assertTrue(ms["rule"])
            gcs = [a for a in res["analyses"] if a["type"] == "group_comparison"]
            self.assertEqual(len(gcs), 3)
            for a in gcs:
                cm = ms["by_analysis"][a["id"]]
                self.assertEqual(cm["primary_method"], a["primary"]["method"])
                self.assertEqual(cm["type"], "group_comparison")
                self.assertTrue(cm["method_selection"]["reason_zh"])
                es = a["effect_size"]
                self.assertEqual(es["ci_for"], es["primary"])
                self.assertEqual(es["ci_for"], "eta_squared")
                self.assertEqual(es["ci_method"], "percentile_bootstrap")
                self.assertLessEqual(es["bootstrap_reps"], 400)
                ci = es["ci_95"]
                self.assertIsNotNone(ci)
                self.assertLessEqual(ci[0], ci[1])
                self.assertIn("Bootstrap CI", a["interpretation_zh"])
                for e in a["posthoc"]["pairs"]:
                    self.assertEqual(e["effect_ci_method"], "noncentral_t")
                    gci = e["hedges_g_ci_95"]
                    self.assertIsNotNone(gci)
                    self.assertLessEqual(gci[0], e["hedges_g"])
                    self.assertLessEqual(e["hedges_g"], gci[1])
                    self.assertIn(e["hedges_g_magnitude"], ("negligible", "small", "medium", "large"))
                if any(e["significant_holm"] for e in a["posthoc"]["pairs"]):
                    self.assertIn("95% CI", a["interpretation_zh"])
            self.assertIn("Bootstrap CI", res["interpretation_zh"]["summary"])
            rc_charts = [c for c in res["charts"] if c["chart_type"] == "residual_vs_fitted"]
            self.assertTrue(rc_charts)
            self.assertEqual(rc_charts[0]["purpose"], "regression_residual")
            svg = (out_json.parent / rc_charts[0]["file"]).read_text("utf-8")
            self.assertTrue(svg.lstrip().startswith("<svg") and svg.rstrip().endswith("</svg>"))
            art_files = [c["file"] for c in res["artifacts"]["charts"]]
            self.assertIn(rc_charts[0]["file"], art_files)
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])
            self.assertEqual(rc["n_failed"], 0)
            self.assertEqual(rc["crosschecked_analyses"], 10)

    def test_v4_numeric_rounding_stabilizes_ties(self):
        # values carry binary noise from upstream arithmetic; after cleaning they must equal the
        # serialized precision so rank-based statistics see the same ties on recomputation
        xs = ["4.3999999999999995", "4.4", "4.4000000000000004", "4.5", "4.5", "4.6",
              "4.6", "4.7", "4.8", "4.9", "5.0", "5.1"]
        ys = ["0.1", "0.15", "0.15000000000000002", "0.2", "0.2", "0.3",
              "0.3", "0.35", "1.2", "2.5", "4.8", "9.6"]
        rows = ["id,g,x,y"]
        for i, (a, b) in enumerate(zip(xs, ys)):
            rows.append("%d,%s,%s,%s" % (i + 1, "A" if i % 2 else "B", a, b))
        csv = "\n".join(rows) + "\n"
        with tempfile.TemporaryDirectory() as td:
            case = {"case_id": "round", "data_files": ["r.csv"],
                    "output_contract": {"required_fields": ["cleaned_data", "artifacts"]}}
            res, out_json, cpath, _ = run_case(td, case, files={"r.csv": csv},
                                               task_text="分析 x 与 y 的相关性，比较 g 组间 x 的差异。",
                                               boot=120, name="round")
            recs = res["cleaned_data"][0]["records"]
            vals = [r["x"] for r in recs]
            self.assertEqual(sorted(set(repr(v) for v in vals)), ["4.4", "4.5", "4.6", "4.7", "4.8", "4.9", "5.0", "5.1"])
            cors = [a for a in res["analyses"] if a["type"] == "correlation"]
            self.assertEqual(len(cors), 1)
            self.assertEqual(cors[0]["primary"]["method"], "spearman")
            rc = V.verify(str(out_json), str(cpath), do_crosscheck=True)
            self.assertTrue(rc["ok"], rc["failed"][:3])
            self.assertEqual(rc["n_failed"], 0)


class TestV5(unittest.TestCase):
    def test_v5_contract_free_text_cleanup(self):
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "必须包含：case_id、status、cleaning_log、数据字典、图表选择"}),
            ["case_id", "status", "cleaning_log", "数据字典", "图表选择"])
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "case_id: unique identifier; status: ok/partial; cleaned_data: list"}),
            ["case_id", "status", "cleaned_data"])
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "case_id（案例ID）、cleaning_log（清洗记录）、charts（图表）"}),
            ["case_id", "cleaning_log", "charts"])
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "Output JSON with fields: case_id, status, cleaning_log"}),
            ["case_id", "status", "cleaning_log"])
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "必须包含以下字段：case_id、status、图表选择"}),
            ["case_id", "status", "图表选择"])
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "note: do not zero-fill missing values"}), [])
        self.assertEqual(CF.extract_contract_fields(
            {"output_contract": "case_id、cleaning_log、charts"}), ["case_id", "cleaning_log", "charts"])
        result = {"case_id": "v5", "status": "ok", "cleaning": {"rows": 10}, "charts": ["01.svg"],
                  "dictionary": {"x": "numeric"}}
        out = CF.apply_contract(result, {"output_contract": "case_id: id; cleaning_log: ledger; "
                                                         "charts: list; data_dictionary: columns"})
        oc = out["output_contract"]
        self.assertEqual(oc["fields_required"], ["case_id", "cleaning_log", "charts", "data_dictionary"])
        self.assertEqual(oc["unmapped"], [])
        self.assertEqual(out["cleaning_log"], {"rows": 10})
        self.assertEqual(out["data_dictionary"], {"x": "numeric"})
        self.assertEqual(out["status"], "ok")

    def test_v5_contract_list_items_and_file_tokens(self):
        grouped = {"output_contract": {"required": [
            {"name": "cleaning", "fields": ["missing", "duplicates"]},
            {"name": "analysis", "fields": ["tests"]}]}}
        self.assertEqual(CF.extract_contract_fields(grouped),
                         ["cleaning", "missing", "duplicates", "analysis", "tests"])
        files = {"output_contract": ["report.pdf", "chart.png", "log.jsonl", "notes.docx", "cleaning_log"]}
        self.assertEqual(CF.extract_contract_fields(files), ["cleaning_log"])
        mixed = {"output_contract": [
            {"name": "result.json", "required_fields": ["cleaning_log", "charts"]},
            {"id": "A1", "name": "Group comparison", "required_fields": ["charts"]}]}
        self.assertEqual(CF.extract_contract_fields(mixed), ["cleaning_log", "charts"])
        single = {"output_contract": {"required_fields": ["cleaning_log", "charts"],
                                      "deliverables": [{"name": "output.json", "fields": ["charts"]}]}}
        self.assertEqual(CF.extract_contract_fields(single), ["cleaning_log", "charts"])
        size = {"output_contract": ["effect size (Hedges g)", "confidence_intervals"]}
        self.assertEqual(CF.extract_contract_fields(size), ["effect size", "confidence_intervals"])


if __name__ == "__main__":
    unittest.main()
