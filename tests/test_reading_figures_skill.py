"""Regression tests for the reading-figures skill (pure standard library).

Run from the repository root:
    python -B -m unittest discover -s tests -p test_reading_figures_skill.py -v
All files written by the tests go to temporary directories.
"""
import copy
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "reading-figures"
SCRIPTS = SKILL / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figaudit
import figcal
import figio
import figread
import figscan
import figure_skill
from figio import (
    FigError, canonical_unit, convert_delta, convert_unit, load_json,
    parse_number, round_with_sigma,
)


def run_cli(*args):
    cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "figure_skill.py"), *args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def _codes(items):
    return [item["code"] for item in items]


class FigIoTests(unittest.TestCase):
    def test_parse_number_variants(self):
        cases = [
            ("42", 42.0), (" -1.5 ", -1.5), ("\u22121.5", -1.5), ("1,200", 1200.0),
            ("1.2\u00d710\u2074", 12000.0), ("10\u207b\u00b3", 0.001), ("3.5e-2", 0.035), (7, 7.0),
        ]
        for raw, expected in cases:
            self.assertAlmostEqual(parse_number(raw), expected, msg=repr(raw))
        self.assertAlmostEqual(parse_number("1,5", decimal_comma=True), 1.5)
        self.assertAlmostEqual(parse_number("1.234,5", decimal_comma=True), 1234.5)
        for bad in ("", "   ", "abc", None, True, float("nan"), "1e999", "10^400", [1]):
            with self.assertRaises(FigError, msg=repr(bad)):
                parse_number(bad)

    def test_unit_conversion_and_errors(self):
        v, f = convert_unit("1.5", "V", "mV")
        self.assertAlmostEqual(v, 1500.0)
        self.assertAlmostEqual(f, 1000.0)
        v, f = convert_unit(25, "degC", "K")
        self.assertAlmostEqual(v, 298.15)
        self.assertAlmostEqual(f, 1.0)
        v, f = convert_unit(32, "\u00b0F", "\u00b0C")
        self.assertAlmostEqual(v, 0.0, places=9)
        v, f = convert_delta(1.8, "degF", "degC")
        self.assertAlmostEqual(v, 1.0)
        v, f = convert_delta(10, "degC", "degF")
        self.assertAlmostEqual(v, 18.0)
        self.assertEqual(canonical_unit("\u00b5m"), "um")
        self.assertEqual(canonical_unit("A.U."), "a.u.")
        for args in ((1, "V", "s"), (1, "a.u.", "%"), (1, "degC", "mV")):
            with self.assertRaises(FigError):
                convert_unit(*args)
        with self.assertRaises(FigError):
            convert_delta(1, "V", "s")
        for bad in ("banana", "", None):
            with self.assertRaises(FigError):
                canonical_unit(bad)

    def test_round_with_sigma(self):
        r = round_with_sigma(471.649, 1.6)
        self.assertEqual(r["value"], 471.6)
        self.assertEqual(r["sigma"], 1.6)
        self.assertEqual(r["decimals"], 1)
        r = round_with_sigma(8.53192, 0.68)
        self.assertEqual(r["value"], 8.53)
        self.assertEqual(r["sigma"], 0.68)
        self.assertEqual(r["decimals"], 2)
        r = round_with_sigma(471.649, 0.0)
        self.assertEqual(r["sigma"], 0.0)
        self.assertEqual(r["decimals"], 6)
        self.assertEqual(r["value"], 471.649)


class FigCalTests(unittest.TestCase):
    def test_linear_and_log_calibration(self):
        cal = figcal.calibrate_axis(
            {"label": "Time", "unit": "s", "scale": "linear",
             "ticks": [[100, 0], [200, 10], [300, 20], [400, 30]]}, what="x_axis")
        self.assertTrue(cal["calibrated"])
        self.assertEqual(cal["scale"], "linear")
        self.assertAlmostEqual(cal["a"], 0.1)
        self.assertAlmostEqual(cal["b"], -10.0)
        self.assertEqual(cal["residual_px_max"], 0.0)
        self.assertNotIn("scale_discriminated", _codes(cal["flags"]))
        self.assertAlmostEqual(figcal.px_to_value(cal, 400), 30.0)
        self.assertAlmostEqual(figcal.value_to_px(cal, 15.0), 250.0)
        info = figcal.value_with_sigma(cal, 250, 0.5)
        self.assertAlmostEqual(info["value"], 15.0)
        self.assertAlmostEqual(info["sigma"], 0.05)
        self.assertAlmostEqual(info["rounded_sigma"], 0.05)
        self.assertFalse(figcal.is_extrapolated(cal, 250))
        self.assertTrue(figcal.is_extrapolated(cal, 99))

        logcal = figcal.calibrate_axis(
            {"scale": "auto", "ticks": [[300, "0.1"], [200, "1"], [100, "10"]]}, what="y_axis")
        self.assertTrue(logcal["calibrated"])
        self.assertEqual(logcal["scale"], "log10")
        self.assertEqual(logcal["residual_px_max"], 0.0)
        self.assertIn("scale_discriminated", _codes(logcal["flags"]))
        self.assertAlmostEqual(figcal.px_to_value(logcal, 250), 10 ** -0.5, places=9)
        self.assertAlmostEqual(figcal.value_to_px(logcal, 10 ** -0.5), 250.0, places=6)
        li = figcal.value_with_sigma(logcal, 250, 0.5)
        expected = 0.01 * math.log(10.0) * (10 ** -0.5) * 0.5
        self.assertAlmostEqual(li["sigma"], expected, places=9)

        logcal2 = figcal.calibrate_axis(
            {"scale": "auto", "ticks": [[100, 0.1], [200, 1], [300, 10]]}, what="y_axis")
        self.assertEqual(logcal2["scale"], "log10")
        self.assertEqual(logcal2["direction"], "increasing")
        self.assertAlmostEqual(figcal.px_to_value(logcal2, 150), 10 ** -0.5, places=9)

    def test_scale_edge_cases(self):
        amb = figcal.calibrate_axis({"scale": "auto", "ticks": [[200, 1], [100, 100]]}, what="y_axis")
        self.assertFalse(amb["calibrated"])
        self.assertEqual(_codes(amb["flags"]), ["ambiguous_scale"])
        with self.assertRaises(FigError):
            figcal.px_to_value(amb, 150)

        one = figcal.calibrate_axis({"scale": "auto", "ticks": [[100, 5]]}, what="y_axis")
        self.assertFalse(one["calibrated"])
        self.assertIn("insufficient_anchors", _codes(one["flags"]))

        for bad in (
            {"scale": "auto", "ticks": [[100, 0], [200, 10], [300, 5]]},
            {"scale": "auto", "ticks": [[100, 0], [100, 10]]},
            {"scale": "sqrt", "ticks": [[100, 0], [200, 10]]},
            "not-a-dict",
        ):
            with self.assertRaises(FigError):
                figcal.calibrate_axis(bad, what="x_axis")

        conflict = figcal.calibrate_axis(
            {"scale": "linear", "ticks": [[300, 0.1], [200, 1], [100, 10]]}, what="y_axis")
        self.assertTrue(conflict["calibrated"])
        self.assertEqual(conflict["scale"], "linear")
        self.assertIn("scale_conflict", _codes(conflict["flags"]))
        self.assertIn("inconsistent_ticks", _codes(conflict["flags"]))
        self.assertTrue(conflict.get("suspect_ticks"))

        bad = figcal.calibrate_axis(
            {"scale": "auto", "ticks": [[100, 1], [200, 2], [300, 3], [400, 55]]}, what="y_axis")
        self.assertFalse(bad["calibrated"])
        self.assertIn("inconsistent_ticks", _codes(bad["flags"]))
        self.assertIn("400", json.dumps(bad.get("suspect_ticks")))

    def test_errorbar_linear_and_log(self):
        y = figcal.calibrate_axis(
            {"scale": "linear", "unit": "mV", "ticks": [[300, 0], [200, 20], [100, 40]]}, what="y_axis")
        e = figcal.convert_errorbar(y, 120, 105, 135)
        self.assertAlmostEqual(e["center_value"], 36.0)
        self.assertAlmostEqual(e["upper"], 3.0)
        self.assertAlmostEqual(e["lower"], 3.0)
        self.assertTrue(e["symmetric"])
        e2 = figcal.convert_errorbar(y, 120, 100, 135)
        self.assertAlmostEqual(e2["upper"], 4.0)
        self.assertAlmostEqual(e2["lower"], 3.0)
        self.assertFalse(e2["symmetric"])
        self.assertIn("asymmetric_error", _codes(e2["flags"]))

        yl = figcal.calibrate_axis(
            {"scale": "auto", "unit": "a.u.", "ticks": [[300, 0.1], [200, 1], [100, 10]]}, what="y_axis")
        el = figcal.convert_errorbar(yl, 200, 150, 250)
        self.assertAlmostEqual(el["center_value"], 1.0)
        self.assertAlmostEqual(el["upper"], 10 ** 0.5 - 1.0, places=9)
        self.assertAlmostEqual(el["lower"], 1.0 - 10 ** -0.5, places=9)
        self.assertFalse(el["symmetric"])
        self.assertIn("log_errorbar_asymmetric", _codes(el["flags"]))

    def test_scale_bar_and_measurement(self):
        bar = figcal.parse_scale_bar({"px": 100, "label": "2 \u00b5m"})
        self.assertEqual(bar["unit"], "um")
        self.assertAlmostEqual(bar["length"], 2.0)
        self.assertAlmostEqual(bar["units_per_px"], 0.02)
        self.assertAlmostEqual(bar["sigma"], 0.0001)
        m = figcal.measure_with_scale(bar, 84, item_label="feature")
        self.assertAlmostEqual(m["value"], 1.68)
        self.assertAlmostEqual(m["sigma"], 0.0084)
        self.assertAlmostEqual(m["rounded_value"], 1.68)
        self.assertAlmostEqual(m["rounded_sigma"], 0.0084)
        for bad in ({"px": 100, "label": "2 kg"}, {"px": 0, "label": "2 um"},
                    {"px": 100, "label": "abc"}, {"px": 100}):
            with self.assertRaises(FigError):
                figcal.parse_scale_bar(bad)
        with self.assertRaises(FigError):
            figcal.measure_with_scale(bar, -5)


class FigReadTests(unittest.TestCase):
    def test_peaks_and_trends(self):
        curve = [{"x": float(i), "y": float(y)} for i, y in enumerate([0, 0, 0, 1, 4, 9, 4, 1, 0, 0, 0])]
        peaks, info = figread.find_peaks(curve, 0.08, 3)
        self.assertEqual(len(peaks), 1)
        self.assertAlmostEqual(peaks[0]["x"], 5.0, places=6)
        self.assertAlmostEqual(peaks[0]["y"], 9.0, places=6)
        self.assertEqual(peaks[0]["evidence_class"], "inferred")
        self.assertIn("parabolic", peaks[0]["method"])
        self.assertEqual(info["method"], "moving_average+prominence")

        flat_peaks, flat_info = figread.find_peaks([{"x": float(i), "y": 3.0} for i in range(5)])
        self.assertEqual(flat_peaks, [])
        self.assertEqual(flat_info["method"], "flat")
        few_peaks, few_info = figread.find_peaks(curve[:2])
        self.assertEqual(few_peaks, [])
        self.assertEqual(few_info["method"], "none")

        def trend(ys):
            pts = [{"x": float(i), "y": float(y)} for i, y in enumerate(ys)]
            return figread.classify_trend(pts)["label"]

        self.assertEqual(trend([1, 2, 3, 4]), "monotonic_increasing")
        self.assertEqual(trend([4, 3, 2, 1]), "monotonic_decreasing")
        self.assertEqual(trend([5.0, 5.01, 5.0]), "flat")
        self.assertEqual(trend([0, 5, 10, 5, 0]), "peaked")
        self.assertEqual(trend([10, 5, 0, 5, 10]), "valley")
        self.assertEqual(trend([0, 1, 3, 1, 2, 4]), "non_monotonic")
        self.assertEqual(figread.classify_trend([{"x": 1.0, "y": 2.0}])["label"], "undetermined")

    def test_rdp_and_linear_fit(self):
        line = [{"x": float(i), "y": float(i)} for i in range(6)]
        keys = figread.rdp_key_points(line, 0.01)
        self.assertEqual([k["index"] for k in keys], [0, 5])
        self.assertTrue(all(k["evidence_class"] == "inferred" for k in keys))
        spike = [{"x": float(i), "y": 5.0 if i == 6 else 0.0} for i in range(11)]
        keys2 = figread.rdp_key_points(spike, 0.45)
        self.assertEqual([k["index"] for k in keys2], [0, 6, 10])
        self.assertEqual(keys2[1]["y"], 5.0)
        two = figread.rdp_key_points(line[:2], 0.01)
        self.assertEqual([p["x"] for p in two], [0.0, 1.0])
        self.assertEqual(two[1]["evidence_class"], "inferred")
        fit = figread.linear_fit([{"x": float(i), "y": 2.0 * i + 1.0} for i in range(5)])
        self.assertAlmostEqual(fit["slope"], 2.0)
        self.assertAlmostEqual(fit["intercept"], 1.0)
        self.assertAlmostEqual(fit["r2"], 1.0)
        self.assertIsNone(figread.linear_fit(line[:2]))
        self.assertIsNone(figread.linear_fit(
            [{"x": 1.0, "y": 2.0}, {"x": 1.0, "y": 3.0}, {"x": 1.0, "y": 5.0}]))

    def test_example_sheet_report(self):
        sheet = load_json(SKILL / "assets" / "example_reading.json", "sheet")
        report = figread.read_sheet(sheet)
        self.assertEqual(report["status"], "partial")
        counts = report["counts"]
        self.assertEqual((counts["panels"], counts["series"], counts["bars"], counts["measurements"]), (5, 5, 3, 1))
        self.assertEqual((counts["warnings"], counts["errors"]), (3, 1))
        panels = {p["id"]: p for p in report["panels"]}

        def codes(pid):
            return {f["code"] for f in panels[pid]["flags"]}

        self.assertIn("legend_missing", codes("A"))
        self.assertIn("baseline_nonzero", codes("B"))
        self.assertIn("scale_discriminated", codes("C"))
        self.assertIn("ambiguous_scale", codes("E"))
        self.assertIn("series_unusable", codes("E"))
        self.assertEqual(panels["E"]["status"], "unable")

        a_series = {s["name"]: s for s in panels["A"]["series"]}
        self.assertEqual(a_series["signal"]["summary"]["trend"]["label"], "monotonic_increasing")
        self.assertAlmostEqual(a_series["current"]["points"][-1]["y"], 1.0)
        self.assertEqual(panels["A"]["axes"]["y2_axis"]["scale"], "linear")

        c_panel = panels["C"]
        self.assertEqual(c_panel["axes"]["y_axis"]["scale"], "log10")
        c_series = next(s for s in c_panel["series"] if s["name"] == "Absorbance")
        pk = c_series["summary"]["peaks"][0]
        self.assertAlmostEqual(pk["x"], 471.65, delta=1.0)
        self.assertAlmostEqual(pk["y"], 8.53, delta=0.15)

        drug = next(b for b in panels["B"]["bars"] if b["name"] == "drug")
        self.assertAlmostEqual(drug["value"], 32.0)
        self.assertAlmostEqual(drug["baseline_value"], 4.0)
        self.assertAlmostEqual(drug["sigma"], math.hypot(0.1, 0.1), delta=1e-5)
        self.assertEqual(drug["error_bar"]["kind"], "sd")
        self.assertAlmostEqual(drug["error_bar"]["upper"], 3.0)
        self.assertAlmostEqual(drug["error_bar"]["lower"], 3.0)
        self.assertTrue(drug["error_bar"]["symmetric"])

        meas = panels["D"]["measurements"][0]
        self.assertAlmostEqual(meas["value"], 1.68)
        self.assertEqual(meas["unit"], "um")
        self.assertAlmostEqual(meas["converted"]["value"], 1680.0)
        self.assertAlmostEqual(meas["converted"]["sigma"], 8.4, delta=1e-6)
        self.assertEqual(meas["converted"]["unit"], "nm")

    def test_sheet_validation_errors(self):
        for bad in ([], {}, {"panels": []}, {"panels": [{"kind": "line"}]},
                    {"panels": [{"id": "A"}, {"id": "A"}]}, {"panels": ["A"]}):
            with self.assertRaises(FigError, msg=repr(bad)):
                figread.read_sheet(bad)

    def test_unsorted_and_extrapolated_flags(self):
        sheet = {"panels": [{
            "id": "P", "kind": "line",
            "x_axis": {"scale": "linear", "ticks": [[0, 0], [100, 10]]},
            "y_axis": {"scale": "linear", "unit": "mV", "ticks": [[100, 0], [0, 10]]},
            "series": [{"name": "s", "legend": "black solid line", "axis": "y",
                        "pixels": [[50, 80], [10, 110], [90, 20]]}],
        }]}
        rep = figread.read_sheet(sheet)
        flags = {f["code"] for f in rep["panels"][0]["flags"]}
        self.assertIn("unsorted_curve", flags)
        self.assertIn("extrapolated_points", flags)
        pts = rep["panels"][0]["series"][0]["points"]
        self.assertEqual([p["px"] for p in pts], [10, 50, 90])
        self.assertAlmostEqual(pts[0]["x"], 1.0)
        self.assertAlmostEqual(pts[0]["y"], -1.0)
        self.assertAlmostEqual(pts[2]["x"], 9.0)
        self.assertAlmostEqual(pts[2]["y"], 8.0)


class FigScanTests(unittest.TestCase):
    def test_synthetic_png_scan_beats_naive(self):
        gray, spec = figscan.render_synthetic_chart()
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "synth.png"
            figscan.write_gray_png(png, spec["width"], spec["height"], gray)
            img = figscan.read_png(png)
        self.assertEqual((img["width"], img["height"]), (640, 420))
        self.assertEqual(img["gray"], gray)
        x_labels = [str(v) for v in spec["x"]["ticks"]]
        y_labels = [str(v) for v in spec["y"]["ticks"]]
        scan = figscan.scan_chart(img, x_labels, y_labels)
        self.assertEqual(scan["frame"], {"left": 80, "right": 600, "top": 50, "bottom": 350})
        self.assertEqual(scan["x_axis"]["scale"], "linear")
        self.assertEqual(scan["y_axis"]["scale"], "log10")
        self.assertLess(scan["y_axis"]["residual_px_max"], 1.0)
        trace = scan["trace"]
        self.assertGreater(len(trace), 450)
        truth = [figscan.synthetic_y(p["x"], spec["peak"]) for p in trace]
        cal_rel = [abs(p["y"] - t) / t for p, t in zip(trace, truth)]
        rmse_cal = math.sqrt(sum(e * e for e in cal_rel) / len(cal_rel))
        self.assertLess(rmse_cal, 0.03)

        naive = figscan.naive_frame_calibration(scan["frame"], x_labels, y_labels)
        naive_y = [naive["y"]["a"] * p["py"] + naive["y"]["b"] for p in trace]
        naive_rel = [abs(v - t) / t for v, t in zip(naive_y, truth)]
        rmse_naive = math.sqrt(sum(e * e for e in naive_rel) / len(naive_rel))
        self.assertGreater(rmse_naive, 1.0)
        self.assertGreater(rmse_naive, 100.0 * rmse_cal)

        peaks, _ = figread.find_peaks(trace, 0.05, 7)
        self.assertTrue(peaks)
        self.assertAlmostEqual(peaks[0]["x"], spec["peak"]["center"], delta=2.0)
        peak_true = spec["peak"]["offset"] + spec["peak"]["amplitude"]
        self.assertAlmostEqual(peaks[0]["y"], peak_true, delta=2.0)
        self.assertGreater(abs(max(naive_y) - peak_true), 20.0)

    def test_png_and_json_errors(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = td / "bad.png"
            bad.write_bytes(b"not a png file")
            with self.assertRaises(FigError):
                figscan.read_png(bad)
            gray, spec = figscan.render_synthetic_chart()
            good = td / "good.png"
            figscan.write_gray_png(good, spec["width"], spec["height"], gray)
            raw = good.read_bytes()
            trunc = td / "trunc.png"
            trunc.write_bytes(raw[: len(raw) // 2])
            with self.assertRaises(FigError):
                figscan.read_png(trunc)
            corrupted = bytearray(raw)
            corrupted[40] ^= 0xFF
            crc = td / "crc.png"
            crc.write_bytes(bytes(corrupted))
            with self.assertRaises(FigError):
                figscan.read_png(crc)

            def chunk(tag, data):
                body = tag + data
                return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

            ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 3, 0, 0, 0)
            palette = td / "palette.png"
            palette.write_bytes(
                b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"PLTE", b"\x00\x00\x00")
                + chunk(b"IDAT", zlib.compress(b"\x00\x00")) + chunk(b"IEND", b""))
            with self.assertRaises(FigError):
                figscan.read_png(palette)
            with self.assertRaises(FigError):
                figscan.read_png(td / "missing.png")

            bad_json = td / "bad.json"
            bad_json.write_text("{not json", encoding="utf-8")
            with self.assertRaises(FigError):
                load_json(bad_json, "test input")
            with self.assertRaises(FigError):
                load_json(td / "absent.json", "test input")
            with self.assertRaises(FigError):
                load_json(td, "test input")


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = load_json(SKILL / "assets" / "example_case.json", "case")
        cls.sheet = load_json(SKILL / "assets" / "example_reading.json", "sheet")
        cls.report = figread.read_sheet(cls.sheet)
        cls.result = figure_skill.build_demo_result(cls.case, cls.report)

    def mutate(self, fn):
        res = copy.deepcopy(self.result)
        fn(res)
        return figaudit.audit_result(res, self.case, self.report)

    def assert_code(self, audit, code):
        codes = [i["code"] for i in audit["issues"]]
        self.assertIn(code, codes, msg=f"expected {code} in {codes}")
        self.assertFalse(audit["ok"], msg=f"{code} should be an error-level issue")

    @staticmethod
    def answers(res):
        return {a["id"]: a for a in res["results"]["answers"]}

    def test_clean_result_and_contract_checks(self):
        audit = figaudit.audit_result(self.result, self.case, self.report)
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["summary"]["errors"], 0)
        self.assertEqual(audit["summary"]["warnings"], 0)
        self.assertEqual(audit["counts"]["answers"], 9)
        self.assertEqual(audit["counts"]["with_evidence"], 9)
        self.assertEqual(audit["counts"]["recomputed"], 8)
        self.assertTrue(all(row["ok"] for row in audit["recomputed"]))

        no_report = figaudit.audit_result(self.result, self.case, None)
        self.assertTrue(no_report["ok"])
        self.assertIn("recompute_without_report", [i["code"] for i in no_report["issues"]])
        self.assertEqual(no_report["counts"]["recomputed"], 0)

        self.assert_code(self.mutate(lambda r: r.update(case_id="other-case")), "case_id_mismatch")
        self.assert_code(self.mutate(lambda r: r.pop("missing")), "missing_field")
        self.assert_code(self.mutate(lambda r: r.update(status="done")), "bad_status")
        self.assert_code(self.mutate(lambda r: r.pop("status_reason")), "missing_status_reason")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q7"].update(id="Q9")), "required_answer_missing")

    def test_evidence_and_honesty_checks(self):
        def drop_text(r):
            for ev in r["evidence"]:
                if ev["id"] == "E1":
                    ev.pop("text")
            self.answers(r)["Q1"]["evidence_class"] = "direct"

        self.assert_code(self.mutate(drop_text), "direct_without_text")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q2a"].update(evidence_class="guess")),
                         "bad_evidence_class")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q2a"].update(evidence=["E999"])),
                         "unknown_evidence_id")

        def no_evidence(r):
            a = self.answers(r)["Q2a"]
            a["evidence"] = []
            a.pop("locator", None)

        self.assert_code(self.mutate(no_evidence), "missing_evidence")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q6"].update(value=500.0)),
                         "fabricated_undetermined")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q6"].pop("reason")),
                         "undetermined_without_reason")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q2b"].pop("unit")), "missing_unit")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q2a"].update(unit="furlong")), "unknown_unit")

    def test_recompute_mutations(self):
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q2a"].update(value=476.65)), "recompute_mismatch")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q3a"].update(value=40.0)), "recompute_mismatch")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q1"].update(value="linear")), "recompute_mismatch")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q5"].update(value="flat")), "recompute_mismatch")
        self.assert_code(self.mutate(lambda r: self.answers(r)["Q2a"].update(unit="s")), "unit_incompatible")

        def wrong_panel(r):
            self.answers(r)["Q2a"]["recompute"]["panel"] = "E"

        au = self.mutate(wrong_panel)
        self.assert_code(au, "uncalibrated_source")
        self.assert_code(au, "recompute_failed")

        def equivalent_unit(r):
            a = self.answers(r)["Q4"]
            a["value"] = 1.68
            a["unit"] = "um"
            a["uncertainty"] = {"sigma": 0.0084, "unit": "um", "note": "same length expressed in um"}

        au2 = self.mutate(equivalent_unit)
        self.assertTrue(au2["ok"], msg=str(au2["issues"]))


class CliTests(unittest.TestCase):
    def test_cli_commands_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            r = run_cli("read", str(SKILL / "assets" / "example_reading.json"), "--out", str(td / "report.json"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("status=partial", r.stdout)
            self.assertTrue((td / "report.json").is_file())
            r = run_cli("read", str(SKILL / "assets" / "example_reading.json"), "--panel", "Z")
            self.assertEqual(r.returncode, 2)
            self.assertIn("error:", r.stdout)
            r = run_cli("frobnicate")
            self.assertEqual(r.returncode, 2)
            self.assertIn("unknown command", r.stdout)
            r = run_cli("read", str(td / "does-not-exist.json"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("error:", r.stdout)

            r = run_cli("synth", str(td / "synth"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            png = td / "synth" / "synthetic_spectrum.png"
            self.assertTrue(png.is_file())
            self.assertTrue((td / "synth" / "synthetic_spec.json").is_file())
            r = run_cli("scan", str(png), "--x-labels", "400,450,500,550,600,650,700",
                        "--y-labels", "0.1,1,10,100", "--out", str(td / "scan.json"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("y_scale=log10", r.stdout)
            scan = load_json(td / "scan.json")
            self.assertEqual(scan["frame"], {"left": 80, "right": 600, "top": 50, "bottom": 350})
            self.assertEqual(scan["y_axis"]["scale"], "log10")
            r = run_cli("scan", str(png), "--x-labels", "400,450", "--y-labels", "0.1,1,10,100")
            self.assertEqual(r.returncode, 2)
            self.assertIn("x ticks", r.stdout)

            r = run_cli("demo", str(td / "demo"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("audit: ok=True", r.stdout)
            r = run_cli("audit", str(td / "demo" / "result.json"),
                        "--case", str(SKILL / "assets" / "example_case.json"),
                        "--sheet", str(SKILL / "assets" / "example_reading.json"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("audit ok=True", r.stdout)


class DemoDeterminismTests(unittest.TestCase):
    def test_demo_twice_identical_and_contract(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / "a", Path(td) / "b"
            ra = run_cli("demo", str(a))
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
            rb = run_cli("demo", str(b))
            self.assertEqual(rb.returncode, 0, rb.stdout + rb.stderr)
            names = ("result.json", "report.json", "audit.json", "baseline.json", "scan.json",
                     "synthetic_spectrum.png", "synthetic_spec.json")
            for name in names:
                self.assertTrue((a / name).is_file(), name)
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)
            self.assertEqual(ra.stdout.splitlines()[1:], rb.stdout.splitlines()[1:])

            case = load_json(SKILL / "assets" / "example_case.json")
            result = load_json(a / "result.json")
            audit = load_json(a / "audit.json")
            self.assertTrue(audit["ok"])
            self.assertEqual(audit["summary"]["errors"], 0)
            self.assertEqual(audit["summary"]["warnings"], 0)
            self.assertEqual(audit["counts"]["answers"], 9)
            self.assertEqual(audit["counts"]["recomputed"], 8)
            self.assertEqual(result["case_id"], case["case_id"])
            for field in case["output_contract"]["required_fields"]:
                self.assertIn(field, result)
            answers = {x["id"]: x for x in result["results"]["answers"]}
            self.assertEqual(sorted(answers), sorted(case["output_contract"]["required_answers"]))
            self.assertEqual(result["status"], "partial")
            self.assertTrue(result["status_reason"].strip())
            self.assertIsNone(answers["Q6"]["value"])
            self.assertEqual(answers["Q6"]["evidence_class"], "undetermined")
            self.assertTrue(answers["Q6"]["reason"].strip())
            self.assertEqual(result["verification"]["issues"], 0)
            self.assertTrue(result["verification"]["ok"])

            baseline = load_json(a / "baseline.json")
            syn = baseline["synthetic"]
            self.assertEqual(syn["calibrated"]["y_scale"], "log10")
            self.assertLess(syn["calibrated"]["rmse_rel"], 0.05)
            self.assertGreater(syn["naive"]["rmse_rel"], 5.0)
            self.assertLess(syn["calibrated"]["peak_x_error"], 2.0)
            self.assertLess(syn["calibrated"]["peak_y_error"], 2.0)
            self.assertGreater(syn["naive"]["peak_y_error"], 20.0)
            self.assertGreater(baseline["summary"]["over_5pct"], 0)

            raw = (a / "result.json").read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertNotIn(b"\r\n", raw)


class PackagingTests(unittest.TestCase):
    def test_public_files(self):
        url = (SKILL / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(url, [
            "https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-figures",
            "SKILL.md",
        ])
        lic = (SKILL / "LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 Ynotfound", lic)
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: reading-figures\ndescription:"))
        sub = (SKILL / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(heading, sub)
        self.assertIn("自造样例，不代表官方评分", sub)


if __name__ == "__main__":
    unittest.main()
