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
import figcase
import figcmds
import figdecode
import figextra
import figimage
import figio
import figread
import figscan
import figsynth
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


class I18nAndScaleTests(unittest.TestCase):
    def test_fullwidth_digits_and_chinese_units(self):
        self.assertAlmostEqual(parse_number('１２．５０'), 12.5)
        self.assertAlmostEqual(parse_number('１，２００'), 1200.0)
        self.assertAlmostEqual(parse_number('－３．５'), -3.5)
        self.assertAlmostEqual(parse_number('１．２×１０⁴'), 12000.0)
        for alias, canon in (('毫伏', 'mV'), ('微米', 'um'), ('纳米', 'nm'), ('摄氏度', 'degC'),
                             ('任意单位', 'a.u.'), ('毫摩尔每升', 'mM'), ('百分比', '%')):
            self.assertEqual(canonical_unit(alias), canon, alias)
        v, f = convert_unit(2, '厘米', '毫米')
        self.assertAlmostEqual(v, 20.0)
        self.assertAlmostEqual(f, 10.0)
        v, f = convert_unit(25, '摄氏度', '开尔文')
        self.assertAlmostEqual(v, 298.15)
        with self.assertRaises(FigError):
            canonical_unit('不存在的单位')

    def test_declared_log2_and_ln_calibration(self):
        a2 = {'label': 'Fold', 'unit': 'a.u.', 'scale': 'log2',
              'ticks': [[300, '0.125'], [200, '1'], [100, '8']]}
        cal2 = figcal.calibrate_axis(a2, what='test log2')
        self.assertTrue(cal2['calibrated'])
        self.assertEqual(cal2['scale'], 'log2')
        self.assertAlmostEqual(figcal.px_to_value(cal2, 200), 1.0, places=9)
        self.assertAlmostEqual(figcal.px_to_value(cal2, 150), 2 ** 1.5, places=4)
        self.assertAlmostEqual(figcal.px_to_value(cal2, 300), 0.125, places=9)
        a_ln = {'label': 'Exp', 'unit': 'a.u.', 'scale': 'ln',
                'ticks': [[300, '0.367879'], [200, '1'], [100, '2.718282']]}
        cal_ln = figcal.calibrate_axis(a_ln, what='test ln')
        self.assertTrue(cal_ln['calibrated'])
        self.assertEqual(cal_ln['scale'], 'ln')
        self.assertAlmostEqual(figcal.px_to_value(cal_ln, 200), 1.0, places=3)
        self.assertAlmostEqual(figcal.px_to_value(cal_ln, 150), math.exp(0.5), places=3)

    def test_invalid_scale_and_constant_options(self):
        with self.assertRaises(FigError):
            figcal.calibrate_axis({'scale': 'sqrt', 'ticks': [[0, '1'], [10, '2']]}, what='bad')
        sheet = {'panels': [{'id': 'A', 'caption_locator': 'cap',
                             'x_axis': {'label': 'x', 'unit': 's', 'scale': 'linear', 'ticks': [[0, '0'], [10, '1']]},
                             'y_axis': {'label': 'y', 'unit': 'V', 'scale': 'linear', 'ticks': [[10, '0'], [0, '1']]}}]}
        for bad in ({'px_sigma': float('nan')}, {'px_sigma': -1}, {'rdp_tol': 0}, {'min_prominence_rel': 1.5}):
            with self.assertRaises(FigError):
                figread.read_sheet(sheet, bad)


class SeriesAndBarEdgeTests(unittest.TestCase):
    def _sheet(self, panel):
        base = {'id': 'A', 'caption_locator': 'test caption'}
        base.update(panel)
        return {'panels': [base]}

    def test_missing_y2_axis_withholds_right_series(self):
        sheet = self._sheet({
            'kind': 'line',
            'x_axis': {'label': 'x', 'unit': 's', 'scale': 'linear', 'ticks': [[0, '0'], [100, '1']]},
            'y_axis': {'label': 'y', 'unit': 'V', 'scale': 'linear', 'ticks': [[100, '0'], [0, '1']]},
            'series': [{'name': 'right', 'legend': 'dashed', 'axis': 'y2', 'pixels': [[10, 50], [50, 40], [90, 30]]}],
        })
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('series_unusable', codes)
        self.assertEqual(p['series'][0]['status'], 'undetermined')
        self.assertEqual(p['series'][0]['points'], [])
        self.assertEqual(rep['status'], 'partial')

    def test_duplicate_legend_and_axis_unit_missing(self):
        sheet = self._sheet({
            'kind': 'line',
            'x_axis': {'label': 'x', 'unit': 's', 'scale': 'linear', 'ticks': [[0, '0'], [100, '10']]},
            'y_axis': {'label': 'y', 'scale': 'linear', 'ticks': [[100, '0'], [0, '1']]},
            'series': [
                {'name': 's1', 'legend': 'solid', 'pixels': [[10, 80], [50, 50], [90, 20]]},
                {'name': 's2', 'legend': 'Solid ', 'pixels': [[10, 70], [50, 55], [90, 30]]},
            ],
        })
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('legend_ambiguous', codes)
        self.assertIn('axis_unit_missing', codes)
        self.assertEqual(p['series'][1].get('legend_conflict'), 's1')
        self.assertEqual(rep['status'], 'partial')

    def test_bar_error_kinds_and_printed_cross_check(self):
        y_axis = {'label': 'y', 'unit': 'mV', 'scale': 'linear', 'ticks': [[300, '0'], [200, '10'], [100, '20']]}
        x_axis = {'label': 'g', 'scale': 'categorical', 'categories': ['a', 'b', 'c']}
        sheet = self._sheet({
            'kind': 'bar', 'x_axis': x_axis, 'y_axis': y_axis,
            'bars': [
                {'name': 'a', 'top_px': 200, 'baseline_px': 300, 'err_kind': 'SEM', 'err': '2.0'},
                {'name': 'b', 'top_px': 200, 'baseline_px': 300, 'err_kind': 'weird', 'err': '1.5'},
                {'name': 'c', 'top_px': 200, 'baseline_px': 300, 'err_kind': 'SD',
                 'error_px': {'top': 180, 'bottom': 220}, 'err': '5.0'},
                {'name': 'd', 'top_px': 200, 'baseline_px': 300, 'err_kind': 'SD',
                 'error_px': {'top': 180, 'bottom': 220}, 'err': '2.0'},
            ],
        })
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('bar_category_mismatch', codes)
        self.assertIn('err_kind_unknown', codes)
        self.assertNotIn('err_kind_unspecified', codes)
        self.assertIn('errorbar_printed_mismatch', codes)
        bars = {b['name']: b for b in p['bars']}
        self.assertEqual(bars['a']['error_bar']['kind'], 'se')
        self.assertEqual(bars['a']['error_bar']['upper'], 2.0)
        self.assertEqual(bars['b']['error_bar']['kind'], 'unspecified')
        self.assertTrue(bars['d']['error_bar']['printed_agrees'])
        self.assertFalse(bars['c']['error_bar']['printed_agrees'])
        self.assertEqual(bars['c']['error_bar']['upper'], 2.0)
        self.assertEqual(bars['a']['value'], 10.0)

    def test_incomplete_errorbar_annotation_and_scale_bar_gaps(self):
        y_axis = {'label': 'y', 'unit': 'mV', 'scale': 'linear', 'ticks': [[300, '0'], [200, '10'], [100, '20']]}
        x_axis = {'label': 'g', 'scale': 'categorical', 'categories': ['a']}
        sheet = self._sheet({
            'kind': 'bar', 'y_axis': y_axis, 'x_axis': x_axis,
            'bars': [{'name': 'a', 'top_px': 200, 'baseline_px': 300,
                      'error_px': {'top': 180}, 'err_kind': 'SD'}],
            'annotations': [{'type': 'significance', 'symbol': '*', 'pair': ['a', 'ghost'],
                             'p_definition': 'p<0.05'}],
        })
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('errorbar_incomplete', codes)
        self.assertIn('annotation_locator_missing', codes)
        self.assertIn('annotation_target_missing', codes)
        self.assertNotIn('error_bar', p['bars'][0])
        self.assertEqual(p['annotations'][0]['p_definition'], 'p<0.05')
        sheet2 = {'panels': [{'id': 'E', 'kind': 'micrograph', 'caption_locator': 'cap',
                              'measurements': [{'label': 'obj', 'px': 40, 'locator': 'panel e'}]}]}
        rep2 = figread.read_sheet(sheet2)
        p2 = rep2['panels'][0]
        self.assertIn('scale_bar_missing', _codes(p2['flags']))
        self.assertEqual(p2['measurements'], [])
        self.assertEqual(p2['status'], 'unable')

    def test_printed_error_fallback_when_caps_incomplete(self):
        y_axis = {'label': 'y', 'unit': 'mV', 'scale': 'linear', 'ticks': [[300, '0'], [200, '10'], [100, '20']]}
        x_axis = {'label': 'g', 'scale': 'categorical', 'categories': ['a']}
        sheet = self._sheet({
            'kind': 'bar', 'y_axis': y_axis, 'x_axis': x_axis,
            'bars': [{'name': 'a', 'top_px': 200, 'baseline_px': 300, 'err_kind': 'SD',
                      'error_px': {'top': 180}, 'err': '2.5'}]})
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('errorbar_incomplete', codes)
        self.assertIn('errorbar_printed_fallback', codes)
        self.assertEqual(p['bars'][0]['error_bar']['upper'], 2.5)
        self.assertEqual(p['bars'][0]['error_bar']['source'], 'printed_value')
        self.assertEqual(p['bars'][0]['error_bar']['evidence_class'], 'direct')


class BoxHeatmapTests(unittest.TestCase):
    def test_box_statistics_iqr_outliers(self):
        sheet = {'panels': [{
            'id': 'B', 'kind': 'box', 'caption_locator': 'cap',
            'x_axis': {'label': 'Group', 'scale': 'categorical', 'categories': ['ctrl', 'low']},
            'y_axis': {'label': 'Pot', 'unit': 'mV', 'scale': 'linear',
                       'ticks': [[300, '-50'], [200, '0'], [100, '50'], [0, '100']]},
            'boxes': [{'name': 'low', 'median_px': 120, 'q1_px': 140, 'q3_px': 100,
                       'whisker_low_px': 180, 'whisker_high_px': 70, 'outliers_px': [50],
                       'locator': 'panel b'}],
        }]}
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        box = p['boxes'][0]
        self.assertEqual(box['median'], 40.0)
        self.assertEqual(box['q1'], 30.0)
        self.assertEqual(box['q3'], 50.0)
        self.assertEqual(box['iqr'], 20.0)
        self.assertEqual(box['whisker_low'], 10.0)
        self.assertEqual(box['whisker_high'], 65.0)
        self.assertEqual(box['n_outliers'], 1)
        self.assertEqual(box['outliers'][0]['value'], 75.0)
        self.assertAlmostEqual(box['median_sigma'], 0.25, places=6)
        self.assertAlmostEqual(box['iqr_sigma'], math.hypot(0.25, 0.25), places=6)
        flags = p['flags']
        self.assertIn('outliers_present', _codes(flags))
        self.assertEqual(rep['counts']['boxes'], 1)
        self.assertEqual(rep['status'], 'success')

    def test_box_incomplete_order_and_uncalibrated(self):
        sheet = {'panels': [{
            'id': 'B', 'kind': 'box', 'caption_locator': 'cap',
            'x_axis': {'label': 'Group', 'scale': 'categorical', 'categories': ['a', 'b', 'c']},
            'y_axis': {'label': 'Pot', 'unit': 'mV', 'scale': 'linear',
                       'ticks': [[300, '-50'], [200, '0'], [100, '50'], [0, '100']]},
            'boxes': [
                {'name': 'a', 'median_px': 150, 'q1_px': 180},
                {'name': 'b', 'median_px': 100, 'q1_px': 80, 'q3_px': 120},
                {'name': 'c', 'q1_px': 180, 'q3_px': 100},
            ],
        }]}
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('box_incomplete', codes)
        self.assertIn('box_order_inconsistent', codes)
        boxes = {b['name']: b for b in p['boxes']}
        self.assertIsNone(boxes['a']['q3'])
        self.assertIsNone(boxes['a']['iqr'])
        self.assertEqual(boxes['a']['median'], 25.0)
        self.assertEqual(boxes['b']['iqr'], -20.0)
        self.assertEqual(boxes['b']['q3'], 40.0)
        self.assertEqual(boxes['b']['q1'], 60.0)
        self.assertIsNone(boxes['c']['median'])
        self.assertEqual(boxes['c']['status'], 'undetermined')
        sheet2 = {'panels': [{'id': 'U', 'kind': 'box', 'caption_locator': 'cap',
                              'x_axis': {'label': 'g', 'scale': 'categorical', 'categories': ['a']},
                              'boxes': [{'name': 'a', 'median_px': 100}]}]}
        rep2 = figread.read_sheet(sheet2)
        p2 = rep2['panels'][0]
        codes2 = _codes(p2['flags'])
        self.assertIn('box_uncalibrated', codes2)
        self.assertIn('axis_missing', codes2)
        self.assertEqual(p2['status'], 'unable')

    def test_heatmap_calibration_cells_and_missing(self):
        sheet = {'panels': [{
            'id': 'C', 'kind': 'heatmap', 'caption_locator': 'cap',
            'heatmap': {
                'row_labels': ['r1', 'r2'], 'col_labels': ['c1', 'c2'],
                'colorbar': {'label': 'Expr', 'unit': 'a.u.', 'scale': 'auto',
                             'ticks': [[300, '0.1'], [200, '1'], [100, '10']]},
                'cells': [
                    {'row': 'r1', 'col': 'c1', 'bar_px': 200, 'printed': '1.00', 'locator': 'c'},
                    {'row': 'r1', 'col': 'c2', 'bar_px': 150, 'locator': 'c'},
                    {'row': 'r2', 'col': 'c1', 'bar_px': 250, 'locator': 'c'},
                ],
            },
        }]}
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        self.assertEqual(p['axes']['colorbar']['scale'], 'log10')
        self.assertTrue(p['axes']['colorbar']['calibrated'])
        hm = p['heatmap']
        cells = {(c['row'], c['col']): c for c in hm['cells']}
        self.assertEqual(cells[('r1', 'c1')]['value'], 1.0)
        self.assertEqual(cells[('r1', 'c1')]['evidence_class'], 'direct')
        self.assertTrue(cells[('r1', 'c1')]['printed_agrees'])
        self.assertAlmostEqual(cells[('r1', 'c2')]['value'], 10 ** 0.5, places=4)
        self.assertEqual(cells[('r1', 'c2')]['evidence_class'], 'inferred')
        self.assertAlmostEqual(cells[('r2', 'c1')]['value'], 10 ** -0.5, places=5)
        summ = hm['summary']
        self.assertEqual(summ['n_cells'], 3)
        self.assertEqual(summ['n_expected'], 4)
        self.assertAlmostEqual(summ['max']['value'], 10 ** 0.5, places=4)
        self.assertEqual((summ['max']['row'], summ['max']['col']), ('r1', 'c2'))
        self.assertAlmostEqual(summ['min']['value'], 10 ** -0.5, places=5)
        self.assertEqual(summ['missing_cells'], [{'row': 'r2', 'col': 'c2'}])
        self.assertIn('heatmap_missing_cells', _codes(p['flags']))
        self.assertEqual(rep['counts']['heatmap_cells'], 3)
        self.assertEqual(rep['status'], 'partial')

    def test_heatmap_mismatch_duplicate_and_unusable_colorbar(self):
        sheet = {'panels': [{
            'id': 'C', 'kind': 'heatmap', 'caption_locator': 'cap',
            'heatmap': {
                'row_labels': ['r'], 'col_labels': ['c'],
                'colorbar': {'label': 'Expr', 'unit': 'a.u.', 'scale': 'linear',
                             'ticks': [[100, '0'], [200, '10']]},
                'cells': [
                    {'row': 'r', 'col': 'c', 'bar_px': 200, 'printed': '5.0'},
                    {'row': 'r', 'col': 'c', 'bar_px': 150, 'printed': '2.0'},
                ],
            },
        }]}
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        self.assertIn('printed_pixel_mismatch', codes)
        self.assertIn('heatmap_duplicate_cell', codes)
        self.assertEqual(len(p['heatmap']['cells']), 1)
        cell = p['heatmap']['cells'][0]
        self.assertEqual(cell['value'], 5.0)
        self.assertEqual(cell['pixel_value'], 10.0)
        self.assertFalse(cell['printed_agrees'])
        self.assertEqual(cell['evidence_class'], 'direct')
        sheet2 = {'panels': [{'id': 'D', 'kind': 'heatmap', 'caption_locator': 'cap',
                              'heatmap': {'cells': [{'row': 'r', 'col': 'c', 'bar_px': 100}]}}]}
        rep2 = figread.read_sheet(sheet2)
        p2 = rep2['panels'][0]
        self.assertIn('colorbar_missing', _codes(p2['flags']))
        self.assertEqual(p2['heatmap']['cells'], [])
        self.assertEqual(p2['status'], 'unable')
        sheet3 = {'panels': [{'id': 'E', 'kind': 'heatmap', 'caption_locator': 'cap',
                              'heatmap': {'colorbar': {'unit': 'a.u.', 'scale': 'linear', 'ticks': [[200, '1']]},
                                          'cells': [{'row': 'r', 'col': 'c', 'bar_px': 100}]}}]}
        rep3 = figread.read_sheet(sheet3)
        p3 = rep3['panels'][0]
        codes3 = _codes(p3['flags'])
        self.assertIn('heatmap_uncalibrated', codes3)
        self.assertIn('insufficient_anchors', codes3)
        self.assertEqual(p3['status'], 'unable')


class CaptionQualityScatterTests(unittest.TestCase):
    def test_caption_validation_and_missing_caption(self):
        sheet = {
            'captions': [
                {'panel': 'A', 'locator': 'caption sentence 1', 'quote': 'line trace', 'kind': 'panel_description'},
                {'panel': 'A', 'locator': '', 'quote': '', 'kind': 'panel_description'},
                {'panel': 'Z', 'locator': 'sentence 9', 'quote': 'ghost panel', 'kind': 'panel_description'},
            ],
            'panels': [
                {'id': 'A', 'kind': 'line', 'caption_locator': 'cap 1',
                 'x_axis': {'label': 'x', 'unit': 's', 'scale': 'linear', 'ticks': [[0, '0'], [100, '1']]},
                 'y_axis': {'label': 'y', 'unit': 'V', 'scale': 'linear', 'ticks': [[100, '0'], [0, '1']]},
                 'series': [{'name': 's', 'legend': 'solid', 'pixels': [[10, 80], [50, 50], [90, 20]]}]},
                {'id': 'B', 'kind': 'line'},
            ],
        }
        rep = figread.read_sheet(sheet)
        codes = _codes(rep['flags'])
        self.assertIn('caption_panel_unknown', codes)
        self.assertIn('caption_locator_missing', codes)
        self.assertIn('caption_quote_missing', codes)
        panels = {p['id']: p for p in rep['panels']}
        self.assertIn('caption_missing', _codes(panels['B']['flags']))
        self.assertEqual(panels['A']['status'], 'success')
        self.assertEqual(panels['B']['status'], 'partial')
        self.assertEqual(rep['counts']['captions'], 3)
        self.assertEqual(rep['caption_panel_map'], {'A': 2})
        self.assertEqual(rep['status'], 'partial')

    def test_quality_flags_and_measurement_locator(self):
        sheet = {'panels': [{'id': 'E', 'kind': 'micrograph', 'caption_locator': 'cap',
                             'quality': {'resolution_px': [200, 150], 'blurry': False, 'overexposed': True,
                                         'clipped': 'left', 'note': 'preview'},
                             'scale_bar': {'px': 50, 'label': '1 毫米', 'locator': 'panel e'},
                             'measurements': [{'label': 'obj', 'px': 10}]}]}
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        codes = _codes(p['flags'])
        for code in ('low_resolution', 'overexposed', 'panel_clipped', 'measurement_locator_missing'):
            self.assertIn(code, codes)
        self.assertEqual(p['quality']['clipped'], ['left'])
        self.assertEqual(p['quality']['resolution_px'], [200, 150])
        self.assertTrue(p['quality']['overexposed'])
        self.assertEqual(len(p['measurements']), 1)
        self.assertEqual(p['measurements'][0]['value'], 0.2)
        self.assertEqual(p['measurements'][0]['unit'], 'mm')
        self.assertEqual(p['status'], 'partial')
        self.assertNotIn('caption_missing', codes)

    def test_scatter_summary_and_correlation(self):
        sheet = {'panels': [{
            'id': 'A', 'kind': 'scatter', 'caption_locator': 'cap',
            'x_axis': {'label': 'x', 'unit': 's', 'scale': 'linear', 'ticks': [[0, '0'], [100, '10']]},
            'y_axis': {'label': 'y', 'unit': 'a.u.', 'scale': 'linear', 'ticks': [[100, '0'], [0, '10']]},
            'series': [{'name': 'dots', 'legend': 'black dots',
                        'pixels': [[70, 20], [50, 40], [30, 60], [10, 80]]}],
        }]}
        rep = figread.read_sheet(sheet)
        p = rep['panels'][0]
        self.assertEqual(p['quality'], None)
        s = p['series'][0]
        summ = s['summary']
        self.assertAlmostEqual(summ['correlation']['pearson_r'], 1.0, places=6)
        self.assertEqual(summ['correlation']['n'], 4)
        self.assertAlmostEqual(summ['linear_fit']['slope'], 1.0, places=6)
        self.assertAlmostEqual(summ['linear_fit']['intercept'], 1.0, places=6)
        self.assertAlmostEqual(summ['linear_fit']['r2'], 1.0, places=6)
        self.assertEqual(summ['trend']['label'], 'undetermined')
        self.assertEqual(summ['peaks'], [])
        self.assertEqual(summ['peak_detection']['method'], 'skipped')
        self.assertEqual(summ['key_points'], [])
        self.assertEqual(summ['x_range'], [1.0, 7.0])
        self.assertEqual(summ['y_range'], [2.0, 8.0])
        self.assertNotIn('unsorted_curve', _codes(p['flags']))
        self.assertEqual(rep['status'], 'success')


class AuditExtraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = load_json(SKILL / 'assets' / 'example_case_b.json')
        cls.sheet = load_json(SKILL / 'assets' / 'example_reading_b.json')
        cls.report = figread.read_sheet(cls.sheet)
        cls.result = figextra.build_case2_result(cls.case, cls.report)

    def mutate(self, fn):
        res = copy.deepcopy(self.result)
        fn(res)
        return figaudit.audit_result(res, self.case, self.report)

    @staticmethod
    def answers(res):
        return {a['id']: a for a in res['results']['answers']}

    def test_clean_case_b_placeholder_audit(self):
        audit = figaudit.audit_result(self.result, self.case, self.report)
        self.assertTrue(audit['ok'])
        self.assertEqual(audit['summary'], {'errors': 0, 'warnings': 0})
        self.assertEqual(audit['counts']['answers'], 11)
        self.assertEqual(audit['counts']['with_evidence'], 11)
        self.assertEqual(audit['counts']['recomputed'], 9)
        self.assertEqual(audit['counts']['direct'], 2)
        self.assertEqual(audit['counts']['inferred'], 8)
        self.assertEqual(audit['counts']['undetermined'], 1)

    def test_recompute_new_kinds_and_heatmap(self):
        original = self.answers(self.result)
        for aid, bad in (('R1', 'linear'), ('R2', 0.5), ('R3', 41.0), ('R4', 25.0),
                         ('R5', 2.0), ('R7', 4.0), ('R8', 30.0), ('R9', 5.0), ('R11', 1000.0)):
            def fn(r, aid=aid, bad=bad):
                self.answers(r)[aid]['value'] = bad
            au = self.mutate(fn)
            self.assertIn('recompute_mismatch', _codes(au['issues']), aid)
            self.assertFalse(au['ok'], aid)
        au = self.mutate(lambda r: self.answers(r)['R6'].update(value=3.0))
        self.assertIn('fabricated_undetermined', _codes(au['issues']))
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r['results']['answers'].remove(self.answers(r)['R11']))
        self.assertIn('required_answer_missing', _codes(au['issues']))
        self.assertFalse(au['ok'])

        def drop_quote(r):
            for ev in r['evidence']:
                if ev['id'] == 'E7':
                    ev.pop('text')

        au = self.mutate(drop_quote)
        self.assertIn('direct_without_text', _codes(au['issues']))
        self.assertIs(original['R1']['value'], 'log10')

    def test_verification_block_consistency(self):
        def fill(ok=True, checked=11, recomputed=9, issues=0):
            def fn(r):
                r['verification'] = {'checked': checked, 'recomputed': recomputed,
                                     'issues': issues, 'ok': ok}
            return fn

        good = self.mutate(fill())
        self.assertTrue(good['ok'])
        self.assertEqual(good['summary'], {'errors': 0, 'warnings': 0})
        bad_checked = self.mutate(fill(checked=10))
        self.assertIn('verification_count_mismatch', _codes(bad_checked['issues']))
        self.assertTrue(bad_checked['ok'])
        bad_recomp = self.mutate(fill(recomputed=8))
        self.assertIn('verification_recomputed_mismatch', _codes(bad_recomp['issues']))
        bad_issues = self.mutate(fill(issues=3))
        self.assertIn('verification_issues_mismatch', _codes(bad_issues['issues']))

        def inconsistent(r):
            r['verification'] = {'ok': True, 'checked': 11, 'recomputed': 9, 'issues': 0}
            self.answers(r)['R2']['value'] = 0.5

        au = self.mutate(inconsistent)
        codes = _codes(au['issues'])
        self.assertIn('recompute_mismatch', codes)
        self.assertIn('verification_inconsistent', codes)
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r.update(verification='done'))
        self.assertIn('bad_verification', _codes(au['issues']))
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r.update(verification=None))
        self.assertIn('verification_missing', _codes(au['issues']))
        self.assertTrue(au['ok'])

    def test_structural_sections_and_locators(self):
        au = self.mutate(lambda r: r.update(changes=None))
        self.assertIn('changes_missing', _codes(au['issues']))
        self.assertTrue(au['ok'])
        au = self.mutate(lambda r: r.update(changes={}))
        self.assertIn('bad_changes', _codes(au['issues']))
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r.update(uncertainty=[]))
        self.assertIn('uncertainty_missing', _codes(au['issues']))
        self.assertTrue(au['ok'])
        au = self.mutate(lambda r: r.update(uncertainty='n/a'))
        self.assertIn('bad_uncertainty', _codes(au['issues']))
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r['uncertainty'].append('free text'))
        self.assertIn('bad_uncertainty', _codes(au['issues']))
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r.update(missing='none'))
        self.assertIn('bad_missing', _codes(au['issues']))
        self.assertFalse(au['ok'])
        au = self.mutate(lambda r: r.update(missing=[{'handling': 'x'}]))
        self.assertIn('missing_entry_incomplete', _codes(au['issues']))
        au = self.mutate(lambda r: self.answers(r)['R2'].update(locator='Fig. 2 panel z, scatter'))
        self.assertIn('locator_panel_mismatch', _codes(au['issues']))
        self.assertTrue(au['ok'])
        au = self.mutate(lambda r: self.answers(r)['R3'].update(uncertainty='0.25 mV'))
        self.assertIn('bad_answer_uncertainty', _codes(au['issues']))

        def add_extra(r):
            r['results']['answers'].append({'id': 'RX', 'value': 'extra',
                                            'evidence_class': 'inferred', 'evidence': ['E1']})

        au = self.mutate(add_extra)
        self.assertIn('unexpected_answer_id', _codes(au['issues']))

    def test_required_answers_fallback_and_extrapolation(self):
        res = copy.deepcopy(self.result)
        res['results']['answers'] = [a for a in res['results']['answers'] if a['id'] != 'R11']
        case2 = copy.deepcopy(self.case)
        case2['output_contract'].pop('required_answers')
        au = figaudit.audit_result(res, case2, self.report)
        codes = _codes(au['issues'])
        self.assertIn('required_answer_missing', codes)
        self.assertFalse(au['ok'])

        case1 = load_json(SKILL / 'assets' / 'example_case.json')
        rep1 = figread.read_sheet(load_json(SKILL / 'assets' / 'example_reading.json'))
        r1 = figure_skill.build_demo_result(case1, rep1)
        ans = {a['id']: a for a in r1['results']['answers']}
        ans['Q2a']['value'] = 900.0
        au1 = figaudit.audit_result(r1, case1, rep1)
        codes1 = _codes(au1['issues'])
        self.assertIn('recompute_mismatch', codes1)
        self.assertIn('extrapolated_claim', codes1)
        self.assertFalse(au1['ok'])


class Demo2DeterminismTests(unittest.TestCase):
    def test_demo2_twice_identical_and_contract(self):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / '案例 输出 a', Path(td) / '案例 输出 b'
            ra = run_cli('demo2', str(a))
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
            self.assertIn('audit: ok=True', ra.stdout)
            self.assertIn('status=partial', ra.stdout)
            rb = run_cli('demo2', str(b))
            self.assertEqual(rb.returncode, 0, rb.stdout + rb.stderr)
            for name in ('result_b.json', 'report_b.json', 'audit_b.json', 'baseline_b.json'):
                self.assertTrue((a / name).is_file(), name)
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)
            self.assertEqual(ra.stdout.splitlines()[1:], rb.stdout.splitlines()[1:])

            case = load_json(SKILL / 'assets' / 'example_case_b.json')
            report = load_json(a / 'report_b.json')
            result = load_json(a / 'result_b.json')
            audit = load_json(a / 'audit_b.json')
            baseline = load_json(a / 'baseline_b.json')
            self.assertTrue(audit['ok'])
            self.assertEqual(audit['summary'], {'errors': 0, 'warnings': 0})
            self.assertEqual(audit['counts']['answers'], 11)
            self.assertEqual(audit['counts']['with_evidence'], 11)
            self.assertEqual(audit['counts']['recomputed'], 9)
            self.assertEqual(audit['counts']['direct'], 2)
            self.assertEqual(audit['counts']['inferred'], 8)
            self.assertEqual(audit['counts']['undetermined'], 1)

            self.assertEqual(report['status'], 'partial')
            counts = report['counts']
            for key, val in {'panels': 5, 'usable_panels': 5, 'series': 2, 'bars': 3, 'boxes': 3,
                             'heatmap_cells': 3, 'measurements': 1, 'captions': 4,
                             'warnings': 5, 'errors': 0}.items():
                self.assertEqual(counts[key], val, key)
            codes = set(f['code'] for f in report['flags'])
            for code in ('heatmap_missing_cells', 'caption_missing', 'low_resolution',
                         'panel_clipped', 'axis_missing'):
                self.assertIn(code, codes)
            panels = {p['id']: p for p in report['panels']}
            self.assertEqual(panels['a']['axes']['y_axis']['scale'], 'log10')
            self.assertAlmostEqual(panels['a']['series'][0]['summary']['correlation']['pearson_r'],
                                   0.90846, places=5)
            box = next(x for x in panels['b']['boxes'] if x['name'] == '低剂量')
            self.assertEqual(box['median'], 40.0)
            self.assertEqual(box['iqr'], 20.0)
            self.assertEqual(box['n_outliers'], 1)
            self.assertEqual(box['outliers'][0]['value'], 75.0)
            hm = panels['c']['heatmap']
            self.assertEqual(hm['summary']['n_cells'], 3)
            self.assertEqual(hm['summary']['missing_cells'], [{'row': '基因B', 'col': '处理'}])
            self.assertAlmostEqual(hm['summary']['max']['value'], 3.16228, places=4)
            self.assertEqual(panels['e']['quality']['clipped'], ['right'])
            self.assertTrue(panels['e']['quality']['blurry'])

            self.assertEqual(result['case_id'], 'syn-figures-002')
            for field in case['output_contract']['required_fields']:
                self.assertIn(field, result)
            answers = {x['id']: x for x in result['results']['answers']}
            self.assertEqual(sorted(answers), sorted(case['output_contract']['required_answers']))
            self.assertEqual(result['status'], 'partial')
            self.assertTrue(result['status_reason'].strip())
            self.assertIsNone(answers['R6']['value'])
            self.assertEqual(answers['R6']['evidence_class'], 'undetermined')
            self.assertTrue(answers['R6']['reason'].strip())
            self.assertEqual(answers['R1']['value'], 'log10')
            self.assertEqual(answers['R2']['unit'], '1')
            self.assertAlmostEqual(answers['R2']['value'], 0.90846, places=5)
            self.assertEqual(answers['R3']['value'], 40.0)
            self.assertAlmostEqual(answers['R3']['uncertainty']['sigma'], 0.25, places=4)
            self.assertEqual(answers['R4']['value'], 20.0)
            self.assertAlmostEqual(answers['R4']['uncertainty']['sigma'], 0.35, places=4)
            self.assertEqual(answers['R5']['value'], 1.0)
            self.assertEqual(answers['R5']['evidence_class'], 'direct')
            self.assertAlmostEqual(answers['R5']['uncertainty']['sigma'], 0.0115129, places=6)
            self.assertEqual(answers['R7']['value'], 3.162)
            self.assertAlmostEqual(answers['R7']['uncertainty']['sigma'], 0.036, places=4)
            self.assertEqual(answers['R8']['value'], 36.0)
            self.assertAlmostEqual(answers['R8']['uncertainty']['sigma'], 0.14, places=4)
            self.assertEqual(answers['R9']['value'], 4.0)
            self.assertEqual(answers['R9']['unit'], 'mV')
            self.assertEqual(answers['R10']['evidence_class'], 'direct')
            self.assertIn('p<0.05', answers['R10']['value'])
            self.assertIn('双侧 t 检验', answers['R10']['value'])
            self.assertEqual(answers['R11']['value'], 2250.0)
            self.assertEqual(answers['R11']['unit'], 'nm')
            self.assertAlmostEqual(answers['R11']['uncertainty']['sigma'], 14.0, places=4)
            self.assertTrue(result['verification']['ok'])
            self.assertEqual(result['verification']['checked'], 11)
            self.assertEqual(result['verification']['recomputed'], 9)
            self.assertEqual(result['verification']['issues'], 0)
            self.assertEqual(len(result['missing']), 3)
            self.assertTrue(all(str(m.get('what', '')).strip() for m in result['missing']))
            self.assertEqual(len(result['changes']), 2)
            self.assertEqual(len(result['evidence']), 8)
            self.assertEqual(len(result['uncertainty']), 4)

            self.assertEqual(baseline['summary'], {'comparisons': 6, 'over_5pct': 6})
            items = [r['item'] for r in baseline['rows']]
            self.assertEqual(items.count('axis_model'), 1)
            self.assertEqual(items.count('bar_by_top_value'), 3)
            self.assertEqual(items.count('error_bar_full_span'), 2)
            errs = sorted(round(r.get('relative_error', r.get('max_relative_error_on_ticks')), 4)
                          for r in baseline['rows'])
            self.assertEqual(errs, [0.1111, 0.2222, 0.25, 0.5, 1.0, 32.4])


class CliRobustnessTests(unittest.TestCase):
    def test_unknown_options_and_bad_numbers(self):
        example = str(SKILL / 'assets' / 'example_reading.json')
        r = run_cli('read', example, '--bogus', '1')
        self.assertEqual(r.returncode, 2)
        self.assertIn('unknown option', r.stdout)
        r = run_cli('demo', '--bogus', '1')
        self.assertEqual(r.returncode, 2)
        self.assertIn('unknown option', r.stdout)
        r = run_cli('read', example, '--px-sigma', 'nan')
        self.assertEqual(r.returncode, 2)
        self.assertIn('error:', r.stdout)
        r = run_cli('read', example, '--px-sigma', '-2')
        self.assertEqual(r.returncode, 2)
        with tempfile.TemporaryDirectory() as td:
            r = run_cli('synth', str(Path(td) / '图表 out'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            png = Path(td) / '图表 out' / 'synthetic_spectrum.png'
            self.assertTrue(png.is_file())
            r = run_cli('scan', str(png), '--x-labels', '400,450,500,550,600,650,700',
                        '--y-labels', '0.1,1,10,100', '--px-sigma', '0')
            self.assertEqual(r.returncode, 2)
            self.assertIn('px-sigma', r.stdout)
            r = run_cli('scan', str(png), '--x-labels', '400,450,500,550,600,650,700',
                        '--y-labels', '0.1,1,10,100', '--px-sigma', 'inf')
            self.assertEqual(r.returncode, 2)

    def test_paths_with_spaces_and_chinese(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / '读图 测试 space'
            root.mkdir()
            case = SKILL / 'assets' / 'example_case_b.json'
            sheet = SKILL / 'assets' / 'example_reading_b.json'
            r = run_cli('read', str(sheet), '--out', str(root / 'report b.json'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = run_cli('baseline', str(sheet), '--out', str(root / 'baseline b.json'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('over_5pct=6', r.stdout)
            r = run_cli('demo2', str(root / '输出 目录'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('audit: ok=True', r.stdout)
            r = run_cli('audit', str(root / '输出 目录' / 'result_b.json'), '--case', str(case),
                        '--sheet', str(sheet), '--out', str(root / 'audit output.json'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('audit ok=True', r.stdout)
            au = load_json(root / 'audit output.json')
            self.assertTrue(au['ok'])
            self.assertEqual(au['summary']['warnings'], 0)


class PackagingExtraTests(unittest.TestCase):
    def test_skill_tree_limits_and_encoding(self):
        files = sorted(p for p in SKILL.rglob('*') if p.is_file())
        self.assertLessEqual(len(files), 50)
        banned = {'.pyc', '.pyo', '.jsonl', '.png', '.jpg', '.jpeg', '.zip', '.pdf',
                  '.docx', '.pptx', '.xlsx'}
        total = 0
        for p in files:
            self.assertNotIn('__pycache__', p.parts)
            self.assertNotIn(p.suffix.lower(), banned, p.name)
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, p.name)
            total += len(data)
            data.decode('utf-8')
        self.assertLessEqual(total, 2 * 1024 * 1024)
        for name in ('assets/example_case_b.json', 'assets/example_reading_b.json', 'scripts/figextra.py'):
            self.assertTrue((SKILL / name).is_file(), name)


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




class RatioUnitTests(unittest.TestCase):
    def test_compound_ratio_units(self):
        self.assertEqual(canonical_unit('mV/s'), 'mV/s')
        self.assertEqual(canonical_unit('uM/mM'), 'uM/mM')
        self.assertEqual(figio.unit_dimension('mV/s'), ('ratio', 'voltage', 'time'))
        v, f = convert_unit(12.0, 'um/mM', 'nm/M')
        self.assertAlmostEqual(v, 1.2e7)
        self.assertAlmostEqual(f, 1e6)
        dv, dfac = convert_delta(1.0, 'mV/s', 'uV/s')
        self.assertAlmostEqual(dfac, 1000.0)
        self.assertAlmostEqual(dv, 1000.0)
        self.assertEqual(canonical_unit('mg/mL'), 'mg/mL')
        self.assertEqual(canonical_unit('mL/min'), 'mL/min')
        self.assertEqual(canonical_unit('um / ms'), 'um/ms')

    def test_compound_ratio_errors(self):
        self.assertEqual(canonical_unit('a.u./s'), 'a.u./s')
        with self.assertRaises(FigError):
            convert_unit(1.0, 'a.u./s', 'a.u./ms')
        with self.assertRaises(FigError):
            convert_delta(1.0, 'a.u./s', 'a.u./ms')
        with self.assertRaises(FigError):
            convert_unit(1.0, 'mV/s', 'mV')
        with self.assertRaises(FigError):
            canonical_unit('foo/bar')
        with self.assertRaises(FigError):
            canonical_unit('mV//s')


class ImageMaskAndPanelTests(unittest.TestCase):
    def test_build_masks_abs_channel_diff(self):
        img = {'width': 4, 'height': 1,
               'rows': [bytes([255, 245, 255, 255, 255, 255, 255, 200, 100, 20, 200, 255])],
               'source': 'unit', 'format': 'rgb'}
        masks = figimage.build_masks(img, bg=(255, 255, 255), ink_tol=6)
        self.assertTrue(masks['ink'][0][0])
        self.assertFalse(masks['strong'][0][0])
        self.assertFalse(masks['ink'][0][1])
        self.assertEqual(masks['bg_luma'], 255.0)
        self.assertTrue(masks['ink'][0][2])
        self.assertTrue(masks['strong'][0][2])
        self.assertTrue(masks['ink'][0][3])
        self.assertTrue(masks['strong'][0][3])
        self.assertTrue(masks['light_bg'])
        self.assertEqual(tuple(masks['bg']), (255, 255, 255))

    def test_thin_stroke_collinear_spines_and_heatmap_frame(self):
        img, truth = figsynth.build_multipanel()
        masks = figimage.build_masks(img)
        layout = figimage.find_panels(img, masks=masks)
        self.assertEqual(len(layout['panels']), 4)
        self.assertEqual([p['id'] for p in layout['panels']], ['1', '2', '3', '4'])
        by_id = {p['id']: p for p in layout['panels']}
        for pid in ('1', '2'):
            self.assertTrue(by_id[pid]['has_top'])
            self.assertTrue(by_id[pid]['has_right'])
            self.assertEqual(by_id[pid]['top'], 40.0)
            self.assertEqual(by_id[pid]['frame'], 'box')
        self.assertEqual(by_id['4']['left'], 360.0)
        self.assertEqual(by_id['4']['bottom'], 390.0)
        self.assertEqual([f['code'] for f in layout['flags']], [])
        # a solid 40x59 heatmap cell is too thick to be a vertical spine
        self.assertTrue(figimage._is_thin_stroke(img, 60, 100, 'v', (0, 0, 0)))
        self.assertFalse(figimage._is_thin_stroke(img, 380, 300, 'v', figsynth.heat_rgb(2.5)))


class SynthDigitizeTests(unittest.TestCase):
    def test_line_panel_digitize_and_read(self):
        img, truth = figsynth.build_multipanel()
        masks = figimage.build_masks(img)
        opts = {'kind': 'line', 'panel': '1', 'xticks': '0,1,2,3,4', 'yticks': '0,10,20,30,40',
                'xunit': 's', 'yunit': 'mV',
                'series': json.dumps([{'name': 'A', 'color': '#1428c8', 'legend': 'blue'},
                                      {'name': 'B', 'color': '#c82828', 'legend': 'red'}])}
        res = figimage.digitize_panel(img, opts=opts, masks=masks, panel_id='1')
        panel = res['panel']
        self.assertEqual([s['name'] for s in panel['series']], ['A', 'B'])
        self.assertGreaterEqual(len(panel['series'][0]['pixels']), 150)
        self.assertEqual(panel['x_axis']['ticks'][0], [70.0, 0.0])
        self.assertEqual(panel['y_axis']['ticks'][-1], [200.0, 0.0])
        rep = figread.read_panel(panel)
        self.assertEqual(rep['status'], 'success')
        self.assertEqual([f for f in rep['flags'] if f['severity'] in ('error', 'warning')], [])
        a = rep['series'][0]
        self.assertAlmostEqual(a['summary']['linear_fit']['slope'], 6.0, delta=0.18)
        self.assertAlmostEqual(a['summary']['linear_fit']['intercept'], 5.0, delta=0.25)
        b = rep['series'][1]
        self.assertAlmostEqual(b['summary']['linear_fit']['slope'], -5.0, delta=0.15)

    def test_bar_panel_dark_fill_error_caps(self):
        img, truth = figsynth.build_multipanel()
        masks = figimage.build_masks(img)
        opts = {'kind': 'bar', 'panel': '2', 'xticks': 'ctrl,drugA,drugB',
                'yticks': '0,10,20,30,40', 'yunit': 'mV', 'err_kind': 'SD'}
        res = figimage.digitize_panel(img, opts=opts, masks=masks, panel_id='2')
        panel = res['panel']
        self.assertEqual([b['name'] for b in panel['bars']], ['ctrl', 'drugA', 'drugB'])
        self.assertEqual([b['top_px'] for b in panel['bars']], [152.0, 104.0, 128.0])
        self.assertEqual([b['error_px']['top'] for b in panel['bars']], [144.0, 92.0, 122.0])
        self.assertEqual([b['error_px']['bottom'] for b in panel['bars']], [160.0, 116.0, 134.0])
        rep = figread.read_panel(panel)
        for got, want in zip([b['value'] for b in rep['bars']], [12.0, 24.0, 18.0]):
            self.assertAlmostEqual(got, want, delta=0.15)
        for got, want in zip([b['error_bar']['upper'] for b in rep['bars']], [2.0, 3.0, 1.5]):
            self.assertAlmostEqual(got, want, delta=0.15)
        self.assertEqual({b['error_bar']['kind'] for b in rep['bars']}, {'sd'})

    def test_scatter_and_heatmap_gradient_colorbar(self):
        img, truth = figsynth.build_multipanel()
        masks = figimage.build_masks(img)
        opts = {'kind': 'scatter', 'panel': '3', 'xticks': '0,0.5,1,1.5,2', 'yticks': '0,5,10,15,20',
                'xunit': 'mM', 'yunit': 'uM',
                'series': json.dumps([{'name': 'pts', 'color': '#14963c'}])}
        res = figimage.digitize_panel(img, opts=opts, masks=masks, panel_id='3')
        rep = figread.read_panel(res['panel'])
        s = rep['series'][0]
        self.assertEqual(s['n_points'], 8)
        self.assertAlmostEqual(s['summary']['correlation']['pearson_r'],
                               truth['panels']['3']['pearson_r'], delta=0.005)
        self.assertAlmostEqual(s['summary']['linear_fit']['slope'],
                               truth['panels']['3']['slope'], delta=0.25)
        hopts = {'kind': 'heatmap', 'panel': '4', 'nrows': '2', 'ncols': '3',
                 'row_labels': 'R1,R2', 'col_labels': 'C1,C2,C3', 'cbticks': '0,5,10', 'cbunit': 'a.u.'}
        hres = figimage.digitize_panel(img, opts=hopts, masks=masks, panel_id='4')
        hm = hres['info']['heatmap']
        self.assertEqual(hm['colorbar']['source'], 'gradient')
        self.assertEqual(hm['colorbar']['ticks'], 3)
        self.assertEqual(hm['colorbar']['rect'], [500.0, 270.0, 520.0, 390.0])
        self.assertEqual(hm['cells'], 6)
        self.assertEqual(hm['missing'], 0)
        hrep = figread.read_panel(hres['panel'])
        self.assertEqual(hrep['status'], 'success')
        cells = {(c['row'], c['col']): c for c in hrep['heatmap']['cells']}
        want = truth['panels']['4']['values']
        self.assertAlmostEqual(cells[('R1', 'C2')]['value'], want[0][1], delta=0.1)
        self.assertAlmostEqual(cells[('R2', 'C1')]['value'], want[1][0], delta=0.1)
        self.assertEqual(cells[('R1', 'C2')]['unit'], 'a.u.')
        self.assertEqual(hrep['heatmap']['unit'], 'a.u.')

    def test_scalebar_digitize_dark_field(self):
        img, truth = figsynth.build_scalebar()
        masks = figimage.build_masks(img)
        opts = {'kind': 'scalebar', 'panel': '1', 'full_image': '1', 'bar_label': '10 um',
                'measure_px': '40', 'measure_items': 'cell',
                'measure_locator': 'object cell pixel span in panel 5'}
        res = figimage.digitize_panel(img, opts=opts, masks=masks, panel_id='5')
        info = res['info']
        self.assertEqual(info['bar']['px'], 80)
        self.assertEqual(info['bar']['candidates'], 1)
        self.assertEqual(res['panel']['scale_bar'], {'px': 80, 'label': '10 um'})
        self.assertEqual(res['panel']['measurements'][0]['label'], 'cell')
        rep = figread.read_panel(res['panel'])
        self.assertEqual(rep['status'], 'success')
        self.assertEqual(rep['scale_bar']['length'], 10.0)
        self.assertEqual(rep['scale_bar']['unit'], 'um')
        m = rep['measurements'][0]
        self.assertEqual(m['item'], 'cell')
        self.assertEqual(m['unit'], 'um')
        self.assertAlmostEqual(m['value'], truth['measurement']['value'], delta=0.05)
        self.assertEqual(rep['flags'], [])

    def test_ascii_crop_and_sheet_append(self):
        img, truth = figsynth.build_scalebar()
        text = figimage.ascii_view(img, cols=40)
        lines = text.splitlines()
        self.assertGreaterEqual(len(lines), 5)
        self.assertEqual(len(lines[0]), 40)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'crop.png'
            res = figimage.crop_png(img, figimage.parse_rect('30,85,130,110'), str(out), scale=3)
            self.assertEqual(res['width'], 303)
            self.assertEqual(res['height'], 78)
            self.assertEqual(out.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
            sheet = str(Path(td) / 'sheet.json')
            panel = {'id': '1', 'kind': 'scalebar', 'scale_bar': {'px': 80, 'label': '10 um'},
                     'caption_locator': 'fictional caption'}
            r1 = figimage.append_sheet_panel(sheet, panel)
            self.assertEqual(r1['panels'], ['1'])
            with self.assertRaises(FigError):
                figimage.append_sheet_panel(sheet, panel)
            panel2 = dict(panel)
            panel2['caption_locator'] = 'updated caption'
            r2 = figimage.append_sheet_panel(sheet, panel2, replace=True)
            self.assertEqual(r2['panels'], ['1'])
            saved = load_json(sheet)
            self.assertEqual(saved['panels'][0]['caption_locator'], 'updated caption')



class Demo3Tests(unittest.TestCase):
    def test_demo3_passes_twice_identical(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / 'run a'
            b = Path(td) / 'run b'
            r1 = run_cli('demo3', str(a))
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertIn('truth_checks 32/32 passed', r1.stdout)
            self.assertIn('audit1 ok=True', r1.stdout)
            self.assertIn('audit2 ok=True', r1.stdout)
            self.assertIn('panels_detected=4', r1.stdout)
            r2 = run_cli('demo3', str(b))
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            for name in ('sheet.json', 'report.json', 'result.json', 'audit.json', 'case.json', 'truth.json'):
                self.assertEqual((a / name).read_text(encoding='utf-8'),
                                 (b / name).read_text(encoding='utf-8'), name)
            self.assertEqual((a / 'demo_figure.png').read_bytes(), (b / 'demo_figure.png').read_bytes())
            sheet = load_json(a / 'sheet.json')
            report = load_json(a / 'report.json')
            result = load_json(a / 'result.json')
            audit = load_json(a / 'audit.json')
            case = load_json(a / 'case.json')
            self.assertEqual(len(sheet['panels']), 5)
            self.assertEqual(report['status'], 'success')
            self.assertEqual(report['counts']['warnings'], 0)
            self.assertEqual(report['counts']['errors'], 0)
            self.assertTrue(audit['ok'])
            self.assertEqual(audit['issues'], [])
            self.assertEqual(audit['counts']['answers'], 8)
            self.assertEqual(audit['counts']['recomputed'], 8)
            self.assertEqual(audit['counts']['recompute_failed'], 0)
            self.assertEqual(result['verification']['checked'], 8)
            self.assertEqual(result['verification']['recomputed'], 8)
            self.assertIs(result['verification']['ok'], True)
            self.assertEqual(case['output_contract']['required_answers'],
                             ['Q1', 'Q2', 'Q3', 'Q4', 'Q5', 'Q6', 'Q7', 'Q8'])
            rows = {r['id']: r for r in audit['recomputed']}
            self.assertEqual(sorted(rows), ['Q1', 'Q2', 'Q3', 'Q4', 'Q5', 'Q6', 'Q7', 'Q8'])
            self.assertTrue(all(r['ok'] for r in rows.values()))
            self.assertAlmostEqual(rows['Q6']['claimed_in_source_unit'], 5.0, places=6)
            self.assertEqual(rows['Q6']['unit'], 'um')
            ans = {x['id']: x for x in result['results']['answers']}
            self.assertEqual(ans['Q1']['unit'], 'mV/s')
            self.assertEqual(ans['Q6']['unit'], 'nm')
            self.assertEqual(ans['Q7']['evidence_class'], 'direct')
            self.assertEqual(ans['Q8']['unit'], 'uM/mM')
            for qid, item in ans.items():
                self.assertTrue(item['locator'], qid)
                self.assertIn('recompute', item, qid)
            self.assertEqual(report['panels'][4]['scale_bar']['px'], 80)
            self.assertEqual(report['panels'][0]['axes']['y_axis']['unit'], 'mV')


class NewCommandTests(unittest.TestCase):
    def test_probe_frames_ticks_crop_ascii(self):
        with tempfile.TemporaryDirectory() as td:
            paths = figsynth.write_demo_figure(td)
            fig, scale = paths['figure'], paths['scale_panel']
            r = run_cli('probe', fig, '--out', str(Path(td) / 'probe.json'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('panels=4', r.stdout)
            self.assertIn('background=#ffffff', r.stdout)
            self.assertIn('light_background=True', r.stdout)
            pr = load_json(Path(td) / 'probe.json')
            self.assertEqual([p['id'] for p in pr['panels']], ['1', '2', '3', '4'])
            self.assertEqual(pr['panels'][0]['frame'], 'box')
            self.assertIn('colors', pr)
            r = run_cli('frames', scale, '--out', str(Path(td) / 'frames.json'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('panels=1', r.stdout)
            self.assertEqual(load_json(Path(td) / 'frames.json')['size'], [240, 140])
            r = run_cli('ticks', fig, '--side', 'bottom', '--panel', '1',
                        '--out', str(Path(td) / 'ticks.json'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('major=[70.0, 120.0, 170.0, 220.0, 270.0]', r.stdout)
            tk = load_json(Path(td) / 'ticks.json')
            self.assertEqual(tk['major'], [70.0, 120.0, 170.0, 220.0, 270.0])
            self.assertEqual(tk['minor_count'], 0)
            self.assertEqual(tk['direction'], 'out')
            r = run_cli('ticks', fig, '--side', 'left', '--rect', '350,40,590,200', '--min-len', '4')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('major=[40.0, 80.0, 120.0, 160.0, 200.0]', r.stdout)
            out_png = Path(td) / 'crop.png'
            r = run_cli('crop', fig, '--box', '340,30,600,210', '--out', str(out_png), '--scale', '2')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('522x362', r.stdout)
            self.assertEqual(out_png.read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
            r = run_cli('ascii', fig, '--cols', '50', '--box', '350,40,590,200', '--ink-only', '1')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertGreater(len(r.stdout.splitlines()), 5)
            r = run_cli('ticks', fig, '--side', 'middle')
            self.assertEqual(r.returncode, 2)
            r = run_cli('probe', fig, '--bogus', '1')
            self.assertEqual(r.returncode, 2)
            self.assertIn('unknown option', r.stdout)

    def test_digitize_cli_sheet_and_tables(self):
        with tempfile.TemporaryDirectory() as td:
            paths = figsynth.write_demo_figure(td)
            fig = paths['figure']
            sheet = str(Path(td) / 'my sheet.json')
            out = str(Path(td) / 'p2.json')
            r = run_cli('digitize', fig, '--kind', 'bar', '--panel', '2', '--xticks', 'ctrl,drugA,drugB',
                        '--yticks', '0,10,20,30,40', '--yunit', 'mV', '--err-kind', 'SD',
                        '--sheet', sheet, '--panel-id', '2', '--out', out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('bars=3', r.stdout)
            self.assertIn('panels=2', r.stdout)
            p = load_json(out)
            self.assertEqual(p['panel']['id'], '2')
            self.assertEqual([b['name'] for b in p['panel']['bars']], ['ctrl', 'drugA', 'drugB'])
            self.assertEqual([b['top_px'] for b in p['panel']['bars']], [152.0, 104.0, 128.0])
            r = run_cli('digitize', fig, '--kind', 'bar', '--panel', '2', '--sheet', sheet, '--panel-id', '2')
            self.assertEqual(r.returncode, 2)
            self.assertIn('already exists', r.stdout)
            r = run_cli('digitize', fig, '--kind', 'bar', '--panel', '2', '--sheet', sheet,
                        '--panel-id', '2', '--replace', '1')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = run_cli('digitize', fig, '--kind', 'pie', '--panel', '2')
            self.assertEqual(r.returncode, 2)
            self.assertIn('allowed line, scatter, bar, box, heatmap, scalebar', r.stdout)
            r = run_cli('tables', paths['table'])
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('header=group | mean_sd | n', r.stdout)
            self.assertIn('ctrl | 12.0 ± 2.0 mV | 5', r.stdout)
            cell_json = Path(td) / 'cell.json'
            r = run_cli('tablecell', paths['table'], '--row', 'drugB', '--col', 'mean_sd',
                        '--out', str(cell_json))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('value=18.0', r.stdout)
            self.assertIn('sigma=1.5', r.stdout)
            self.assertIn('canonical=mV', r.stdout)
            cell = load_json(cell_json)
            self.assertEqual(cell['parsed']['value'], 18.0)
            self.assertEqual(cell['parsed']['sigma'], 1.5)
            self.assertEqual(cell['parsed']['unit_canonical'], 'mV')
            self.assertIn('drugB', cell['locator'])
            r = run_cli('tablecell', paths['table'], '--row', 'nope', '--col', 'mean_sd')
            self.assertEqual(r.returncode, 2)
            self.assertIn('not found', r.stdout)
            r = run_cli('tablecell', paths['table'], '--row', 'ctrl', '--col', 'nope')
            self.assertEqual(r.returncode, 2)

    def test_audit_tables_cli(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'd3'
            r = run_cli('demo3', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            base = ['audit', str(out / 'result.json'), '--case', str(out / 'case.json'),
                    '--sheet', str(out / 'sheet.json')]
            r = run_cli(*base, '--tables', 'table_demo=' + str(out / 'table_demo.csv'))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('audit ok=True', r.stdout)
            self.assertIn('recomputed=8', r.stdout)
            self.assertIn('errors=0', r.stdout)
            r = run_cli(*base)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertIn('recompute_failed', r.stdout)
            self.assertIn('table_cell recompute needs the case tables', r.stdout)

    def test_command_registry_merged(self):
        for name in ('probe', 'frames', 'ticks', 'crop', 'ascii', 'digitize',
                     'tables', 'tablecell', 'demo3', 'case', 'extract', 'export'):
            self.assertIn(name, figure_skill.COMMANDS)
            self.assertIn(name, figure_skill.ALLOWED_OPTS)
        self.assertIn('tables', figure_skill.ALLOWED_OPTS['audit'])
        self.assertIs(figure_skill.COMMANDS['demo3'], figcmds.cmd_demo3)
        self.assertIs(figure_skill.COMMANDS['case'], figcmds.cmd_case)
        self.assertIs(figure_skill.COMMANDS['extract'], figcmds.cmd_extract)
        self.assertIn('work', figure_skill.ALLOWED_OPTS['case'])
        self.assertIn('limit', figure_skill.ALLOWED_OPTS['extract'])
        self.assertIn('full-image', figure_skill.ALLOWED_OPTS['digitize'])
        r = run_cli('digitize', 'x.png', '--kind', 'bar', '--bogus', '1')
        self.assertEqual(r.returncode, 2)
        self.assertIn('unknown option', r.stdout)


class CaseRunnerTests(unittest.TestCase):
    def _make_case_dir(self, td):
        inp = Path(td) / 'input'
        inp.mkdir()
        rows = []
        for y in range(30):
            line = bytearray([255] * 40 * 3)
            if y == 20:
                for x in range(5, 35):
                    line[x * 3:x * 3 + 3] = b'\x00\x00\x00'
            rows.append(bytes(line))
        figdecode.write_rgb_png(str(inp / 'fig one.png'), 40, 30, rows)
        (inp / 'broken.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 12)
        (inp / 'tab.csv').write_text('group,value\nA,1.5\nB,2.5\n', encoding='utf8')
        (inp / 'task.md').write_text('read the figure\n', encoding='utf8')
        case = {
            'task_id': 'case-abc-123',
            'title': 'T',
            'output_contract': {
                'required_fields': {'case_id': 'str', 'status': 'str', 'results': 'dict',
                                    'answers': 'list', 'artifacts': 'list'},
                'required_answers': ['Q1', 'Q2'],
            },
            'questions': [{'id': 'Q1', 'text': 'peak?', 'unit': 'um'}, {'qid': 'Q2', 'question': 'trend?'}],
        }
        (inp / 'case.json').write_text(json.dumps(case), encoding='utf8')
        return inp

    def test_case_inventory_and_skeleton_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            inp = self._make_case_dir(td)
            out, work = Path(td) / 'out', Path(td) / 'work'
            r = run_cli('case', '--input', str(inp), '--work', str(work))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('case_id=case-abc-123', r.stdout)
            self.assertIn('images=2 tables=1', r.stdout)
            self.assertIn('decoded=False', r.stdout)
            self.assertIn('fig one.png 40x30', r.stdout)
            self.assertIn('/app/output is untouched', r.stdout)
            self.assertIn('next_steps:', r.stdout)
            self.assertFalse(out.exists())
            probe = load_json(work / 'case_probe.json')
            self.assertEqual(probe['case_id'], 'case-abc-123')
            self.assertIsNone(probe['case_error'])
            imgs = {i['file']: i for i in probe['materials']['images']}
            self.assertTrue(imgs['fig one.png']['decoded'])
            self.assertEqual((imgs['fig one.png']['width'], imgs['fig one.png']['height']), (40, 30))
            self.assertTrue(imgs['fig one.png']['panels'])
            self.assertFalse(imgs['broken.png']['decoded'])
            self.assertTrue(imgs['broken.png']['error'])
            self.assertNotIn('\x00', imgs['broken.png']['error'])
            self.assertEqual(probe['materials']['tables'][0]['file'], 'tab.csv')
            self.assertEqual(probe['materials']['tables'][0]['n_rows'], 2)
            self.assertEqual(probe['contract']['required_answers'], ['Q1', 'Q2'])
            self.assertEqual([d['file'] for d in probe['materials']['documents']], ['task.md'])
            res = load_json(work / 'result_skeleton.json')
            self.assertEqual(res['case_id'], 'case-abc-123')
            self.assertEqual(res['status'], 'partial')
            self.assertEqual(res['output_contract']['required_answers'], ['Q1', 'Q2'])
            for field in ('case_id', 'status', 'results', 'answers', 'artifacts'):
                self.assertIn(field, res)
            self.assertEqual(res['artifacts'], [])
            answers = res['results']['answers']
            self.assertEqual([a['id'] for a in answers], ['Q1', 'Q2'])
            for a in answers:
                self.assertIsNone(a['value'])
                self.assertEqual(a['evidence_class'], 'undetermined')
                self.assertTrue(a['reason'].strip())
                self.assertTrue(a['locator'].strip())
            self.assertTrue(res['missing'])
            self.assertTrue(res['changes'])
            self.assertFalse(res['verification']['ok'])
            au = figaudit.audit_result(res, case=load_json(inp / 'case.json'))
            self.assertTrue(au['ok'], au['issues'])
            self.assertEqual(au['summary'], {'errors': 0, 'warnings': 0})
            first = (work / 'result_skeleton.json').read_bytes()
            first_probe = (work / 'case_probe.json').read_bytes()
            r2 = run_cli('case', '--input', str(inp), '--work', str(work))
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertEqual((work / 'case_probe.json').read_bytes(), first_probe)
            self.assertEqual((work / 'result_skeleton.json').read_bytes(), first)
            self.assertFalse(out.exists())
            r3 = run_cli('case', '--input', str(inp), '--work', str(work), '--out', str(out))
            self.assertEqual(r3.returncode, 2)
            self.assertIn('unknown option', r3.stdout)
            self.assertFalse(out.exists())

    def test_case_lenient_shapes_and_missing_dir(self):
        with tempfile.TemporaryDirectory() as td:
            inp = Path(td) / 'inp'
            inp.mkdir()
            (inp / 'case.json').write_text('{not json', encoding='utf8')
            work = Path(td) / 'w'
            r = run_cli('case', '--input', str(inp), '--work', str(work))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('case_error=case file is not valid JSON', r.stdout)
            probe = load_json(work / 'case_probe.json')
            self.assertTrue(probe['case_error'])
            res = load_json(work / 'result_skeleton.json')
            self.assertEqual(res['status'], 'unable')
            self.assertEqual(res['results']['answers'], [])
            self.assertTrue(res['status_reason'].strip())
            self.assertTrue(res['missing'])
            au = figaudit.audit_result(res)
            self.assertTrue(au['ok'], au['issues'])
            inp2 = Path(td) / 'inp2'
            inp2.mkdir()
            (inp2 / 'task_case_b.json').write_text(json.dumps({
                'id': 'no8', 'questions': ['first?', {'qid': 'X9', 'text': 'second?'}]}), encoding='utf8')
            work2 = Path(td) / 'w2'
            r2 = run_cli('case', '--input', str(inp2), '--work', str(work2))
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertIn('case_id=no8', r2.stdout)
            res2 = load_json(work2 / 'result_skeleton.json')
            self.assertEqual([a['id'] for a in res2['results']['answers']], ['X9'])
            au2 = figaudit.audit_result(res2, case=load_json(inp2 / 'task_case_b.json'))
            self.assertTrue(au2['ok'], au2['issues'])
            self.assertEqual(au2['summary'], {'errors': 0, 'warnings': 0})
            r3 = run_cli('case', '--input', str(Path(td) / 'nope'), '--work', str(work))
            self.assertEqual(r3.returncode, 2)
            self.assertIn('not found', r3.stdout)


class DiagramTextTests(unittest.TestCase):
    def test_diagram_panel_texts_elements(self):
        sheet = {'figure_id': 'diag-1', 'panels': [{
            'id': 'A', 'kind': 'diagram', 'caption_locator': 'Fig 1A caption',
            'source': 'schematic.png', 'bbox_px': [1, 2, 300, 200],
            'texts': [{'text': 'Laser 532 nm', 'bbox_px': [2, 2, 20, 8]},
                      {'quote': 'Detector', 'kind': 'label', 'bbox_px': [21, 10, 38, 16], 'locator': 'Fig 1A label'}],
            'elements': [{'name': 'laser', 'role': 'source', 'connects': ['detector']},
                         {'name': 'detector', 'role': 'sink', 'evidence_class': 'direct'}],
        }]}
        report = figread.read_sheet(sheet)
        self.assertEqual(report['status'], 'success', report['flags'])
        self.assertEqual(report['counts']['texts'], 2)
        self.assertEqual(report['counts']['elements'], 2)
        panel = report['panels'][0]
        self.assertEqual(panel['status'], 'success')
        self.assertEqual(panel['source'], 'schematic.png')
        self.assertEqual(panel['bbox_px'], [1, 2, 300, 200])
        self.assertEqual(_codes(panel['flags']), [])
        t0, t1 = panel['texts']
        self.assertEqual(t0['text'], 'Laser 532 nm')
        self.assertEqual(t0['evidence_class'], 'direct')
        self.assertEqual(t0['locator'], 'Fig 1A caption')
        self.assertEqual(t0['bbox_px'], [2.0, 2.0, 20.0, 8.0])
        self.assertEqual(t1['text'], 'Detector')
        self.assertEqual(t1['kind'], 'label')
        self.assertEqual(t1['locator'], 'Fig 1A label')
        e0, e1 = panel['elements']
        self.assertEqual(e0['name'], 'laser')
        self.assertEqual(e0['evidence_class'], 'inferred')
        self.assertEqual(e0['locator'], 'Fig 1A caption')
        self.assertEqual(e0['connects'], ['detector'])
        self.assertEqual(e1['evidence_class'], 'direct')
        plain = figread.read_sheet({'panels': [{
            'id': 'P', 'kind': 'line', 'caption_locator': 'cap',
            'x_axis': {'label': 'x', 'unit': 's', 'scale': 'linear', 'ticks': [[0, '0'], [10, '1']]},
            'y_axis': {'label': 'y', 'unit': 'V', 'scale': 'linear', 'ticks': [[10, '0'], [0, '1']]},
            'series': [{'name': 's', 'legend': 'solid', 'pixels': [[1, 5], [5, 5], [9, 5]]}]}]})
        pp = plain['panels'][0]
        for key in ('texts', 'elements', 'source', 'bbox_px'):
            self.assertNotIn(key, pp)
        self.assertNotIn('texts', plain['counts'])
        self.assertNotIn('elements', plain['counts'])

    def test_diagram_flags_bad_texts_and_elements(self):
        sheet2 = {'panels': [{'id': 'D', 'kind': 'schematic', 'caption_locator': 'cap D',
                              'texts': [{'kind': 'label'}, {'text': 'ok', 'bbox_px': ['x', 1, 2, 3], 'locator': 'L'}],
                              'elements': ['oops', {'name': 'pump', 'evidence_class': 'guess'}]}]}
        rep2 = figread.read_sheet(sheet2)
        p2 = rep2['panels'][0]
        codes = _codes(p2['flags'])
        self.assertEqual(codes.count('text_invalid'), 2)
        self.assertEqual(codes.count('element_invalid'), 2)
        self.assertEqual(len(p2['texts']), 1)
        self.assertEqual(p2['texts'][0]['text'], 'ok')
        self.assertIsNone(p2['texts'][0]['bbox_px'])
        self.assertEqual(p2['elements'][0]['name'], 'pump')
        self.assertEqual(p2['elements'][0]['evidence_class'], 'inferred')
        self.assertEqual(p2['status'], 'partial')
        sheet3 = {'panels': [{'id': 'F', 'kind': 'flowchart', 'texts': [{'text': 'Start'}],
                              'elements': [{'name': 'step1'}]}]}
        rep3 = figread.read_sheet(sheet3)
        p3 = rep3['panels'][0]
        self.assertIn('text_locator_missing', _codes(p3['flags']))
        self.assertNotIn('axis_missing', _codes(p3['flags']))
        self.assertEqual(p3['texts'][0]['locator'], None)
        self.assertEqual(report_micro_axis_warning(), ['axis_missing'])


def report_micro_axis_warning():
    sheet = {'panels': [{'id': 'M', 'kind': 'micrograph', 'caption_locator': 'cap',
                         'scale_bar': {'px': 50, 'label': '10 um'}}]}
    rep = figread.read_sheet(sheet)
    return [c for c in _codes(rep['panels'][0]['flags']) if c == 'axis_missing']


class PdfExtractTests(unittest.TestCase):
    @staticmethod
    def _pdf():
        rgb = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 10, 20, 30, 40, 50, 60, 70, 80, 90])
        gray = bytes([0, 128, 255, 64, 32, 16])
        comp = zlib.compress(rgb)
        comp_g = zlib.compress(gray)
        parts = [b'%PDF-1.4\n']
        parts.append(b'1 0 obj\n<< /Type /XObject /Subtype /Image /Width 3 /Height 2 /ColorSpace /DeviceRGB '
                     b'/BitsPerComponent 8 /Filter /FlateDecode /Length ' + str(len(comp)).encode() + b' >>\nstream\n'
                     + comp + b'\nendstream\nendobj\n')
        parts.append(b'2 0 obj\n<< /Type /XObject /Subtype /Image /Width 3 /Height 2 /ColorSpace /DeviceGray '
                     b'/BitsPerComponent 8 /Filter /FlateDecode /Length ' + str(len(comp_g)).encode() + b' >>\nstream\n'
                     + comp_g + b'\nendstream\nendobj\n')
        parts.append(b'3 0 obj\n<< /Length 4 >>\nstream\nabcd\nendstream\nendobj\n%%EOF\n')
        return b''.join(parts)

    def test_extract_pdf_images_and_cli(self):
        with tempfile.TemporaryDirectory() as td:
            pdf = Path(td) / 'paper.pdf'
            pdf.write_bytes(self._pdf())
            out = Path(td) / 'ex'
            r = run_cli('extract', str(pdf), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('pdf=paper.pdf extracted=2 skipped=0', r.stdout)
            png1 = out / 'paper_img1.png'
            png2 = out / 'paper_img2.png'
            self.assertTrue(png1.is_file() and png2.is_file())
            img = figdecode.decode_image(str(png1))
            self.assertEqual((img['width'], img['height']), (3, 2))
            self.assertEqual(bytes(img['rows'][0]), bytes([255, 0, 0, 0, 255, 0, 0, 0, 255]))
            img2 = figdecode.decode_image(str(png2))
            self.assertEqual(bytes(img2['rows'][0]), bytes([0, 0, 0, 128, 128, 128, 255, 255, 255]))
            res = figcase.extract_pdf_images(str(pdf), str(Path(td) / 'ex2'), limit=1)
            self.assertEqual(res['n_extracted'], 1)
            self.assertTrue(any('limit' in s['reason'] for s in res['skipped']))
            r2 = run_cli('extract', str(Path(td) / 'missing.pdf'), '--out', str(out))
            self.assertEqual(r2.returncode, 2)
            self.assertIn('not found', r2.stdout)

    def test_extract_converts_image_to_png(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / 'pic.ppm'
            src.write_bytes(b'P6\n2 2\n255\n' + bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 9, 9, 9]))
            out = Path(td) / 'conv'
            r = run_cli('extract', str(src), '--out', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('image=pic.ppm format=ppm', r.stdout)
            self.assertTrue((out / 'pic.png').is_file())
            img = figdecode.decode_image(str(out / 'pic.png'))
            self.assertEqual((img['width'], img['height']), (2, 2))


class ExportTests(unittest.TestCase):
    def test_export_csv_from_demo2_report(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'd2'
            r = run_cli('demo2', str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            csv_path = out / 'readings.csv'
            r1 = run_cli('export', str(out / 'report_b.json'), '--out', str(csv_path))
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertIn('export rows=42 panels=5 out=readings.csv', r1.stdout)
            data = csv_path.read_bytes()
            self.assertNotIn(b'\r', data)
            lines = data.decode('utf8').split('\n')
            self.assertEqual(lines[0], 'panel,record,name,index,x,y,x_unit,y_unit,x_sigma,y_sigma,px,py,source,bbox_px,locator,note,evidence_class')
            self.assertEqual(lines[-1], '')
            self.assertEqual(len(lines), 44)
            r2 = run_cli('export', str(out / 'report_b.json'), '--out', str(out / 'r2.csv'))
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertEqual((out / 'r2.csv').read_bytes(), data)
            text = data.decode('utf8')
            self.assertIn('a,series_point,trend,0,0.0,0.1,', text)
            self.assertIn('a,fit,trend,', text)
            self.assertIn('a,correlation,trend,', text)
            self.assertIn('b,box_median,低剂量,,,40.0,', text)
            self.assertIn('b,box_outlier,低剂量,1,,75.0,', text)
            self.assertIn('c,heatmap_cell,,,,3.16228,', text)
            self.assertIn('d,bar_error,给药,,,4.0,', text)
            self.assertIn('e,measurement,cell diameter,1,', text)
            r3 = run_cli('export', str(out / 'report_b.json'), '--out', str(out / 'p.csv'), '--panel', 'c')
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn('export rows=3 panels=5 out=p.csv', r3.stdout)
            self.assertEqual(len((out / 'p.csv').read_text(encoding='utf8').splitlines()), 4)
            r4 = run_cli('export', str(out / 'report_b.json'), '--out', str(out / 'bad.csv'), '--bogus', '1')
            self.assertEqual(r4.returncode, 2)
            self.assertIn('unknown option', r4.stdout)

if __name__ == "__main__":
    unittest.main()
