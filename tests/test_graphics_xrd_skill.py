#!/usr/bin/env python3
"""Unit tests for the graphics-xrd skill (offline, synthetic data only).

Run from the repository root:
    python -B -m unittest discover -s tests -p "test_graphics_xrd_skill.py" -v
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "graphics-xrd"
SCRIPTS = SKILL / "scripts"
FIX = SKILL / "fix_figure.py"
sys.path.insert(0, str(SCRIPTS))
import demo_pack  # noqa: E402
import verify_outputs  # noqa: E402

_NS = "{http://www.w3.org/2000/svg}"


def _wrap_stage(svg_text, dx=4.0, dy=3.0):
    """Wrap all root children in a translated <g> to emulate a shifted template."""
    i = svg_text.index(">", svg_text.index("<svg")) + 1
    j = svg_text.rindex("</svg>")
    nl = chr(10)
    return (svg_text[:i] + nl + f'  <g id="stage" transform="translate({dx:g} {dy:g})">'
            + svg_text[i:j] + nl + "  </g>" + nl + svg_text[j:])


def _tag(el):
    return el.tag.split("}")[-1] if isinstance(el.tag, str) else ""


def _text_el_of(root, eid):
    byid = {el.get("id"): el for el in root.iter() if el.get("id")}
    el = byid[eid]
    return el if _tag(el) == "text" else next(d for d in el.iter() if _tag(d) == "text")


def _edit_svg(svg_path, fn):
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.parse(svg_path).getroot()
    fn(root)
    ET.ElementTree(root).write(svg_path, encoding="utf-8", xml_declaration=True)


def _alt_cleanify_svg(svg_path):
    """Rewrite a clean single3 SVG into an alternate-but-valid template style."""
    def alter(root):
        byid = {el.get("id"): el for el in root.iter() if el.get("id")}
        for i in (1, 2, 3):
            te = _text_el_of(root, f"name-{i}")
            te.set("x", str(float(te.get("x")) - 3.0))
        for i in (1, 2, 3):
            if f"legend-{i}" in byid:
                _text_el_of(root, f"legend-{i}").set("fill", "#000000")
            if f"card-{i}" in byid:
                _text_el_of(root, f"card-{i}").set("fill", "#000000")
        for el in root.iter():
            eid = el.get("id") or ""
            if _tag(el) == "text" and eid.startswith("xtick-"):
                el.set("text-anchor", "start")
            if _tag(el) == "text" and eid.startswith("plabel-"):
                el.set("y", str(float(el.get("y")) + 1.5))
    _edit_svg(svg_path, alter)


def _ids(svg_path):
    root = ET.parse(svg_path).getroot()
    return {el.get("id"): el for el in root.iter() if el.get("id")}


def _text_info(svg_path, eid):
    ids = _ids(svg_path)
    el = ids[eid]
    t = el if _tag(el) == "text" else next(d for d in el.iter() if _tag(d) == "text")
    info = {k: t.get(k) for k in ("x", "y", "font-size", "fill", "text-anchor")}
    info["txt"] = "".join(t.itertext())
    return info


def _paint(svg_path, eid):
    el = _ids(svg_path)[eid]
    text = next((d for d in el.iter() if _tag(d) == "text"), None)
    if text is not None:
        return (text.get("fill") or "").lower()
    for d in el.iter():
        if _tag(d) in ("path", "line", "polyline", "polygon"):
            c = d.get("stroke") or d.get("fill")
            if c:
                return c.lower()
    return ((el.get("stroke") or el.get("fill")) or "").lower()


def _line_coords(svg_path, eid, k=0):
    lines = [d for d in _ids(svg_path)[eid].iter() if _tag(d) == "line"]
    ln = lines[k]
    return tuple(float(ln.get(a)) for a in ("x1", "y1", "x2", "y2"))


def _run_fix(pkg, out):
    shutil.rmtree(out, ignore_errors=True)
    cp = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(FIX), str(pkg), str(out)],
        capture_output=True, text=True, encoding="utf-8", timeout=120)
    summ = None
    if cp.returncode == 0:
        try:
            summ = json.loads(cp.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            summ = None
    issues = None
    if (out / "issues.json").is_file():
        issues = json.loads((out / "issues.json").read_text(encoding="utf-8"))
    return cp.returncode, summ, issues, cp.stderr


def _expected(faults):
    out = set()
    for f in faults:
        out.update(demo_pack.FAULT_SPECS.get(f, []))
    return set(out)


class GraphicsXrdSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="xrd_skill_test_"))
        cls.refs = {}
        cls.cache = {}
        for scen in ("single3", "double4"):
            pkg = cls.tmp / f"ref_{scen}"
            out = cls.tmp / f"refout_{scen}"
            demo_pack.build_package(pkg, scen, [])
            rc, summ, issues, err = _run_fix(pkg, out)
            assert rc == 0, err[-400:]
            cls.refs[scen] = out / "figure.svg"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def case(cls, scen, faults):
        key = (scen, tuple(faults))
        if key not in cls.cache:
            tag = f"c{len(cls.cache):02d}"
            pkg = cls.tmp / f"pkg_{tag}"
            out = cls.tmp / f"out_{tag}"
            demo_pack.build_package(pkg, scen, list(faults))
            rc, summ, issues, err = _run_fix(pkg, out)
            rep = None
            if rc == 0:
                rep = verify_outputs.verify(pkg, out, ref_svg=cls.refs[scen],
                                            expect_elements=_expected(faults))
            cls.cache[key] = {"pkg": pkg, "out": out, "rc": rc, "summ": summ,
                              "issues": issues, "err": err, "rep": rep}
        return cls.cache[key]

    # ---------- clean packages: no false positives ----------

    def test_01_clean_single_zero_issues(self):
        c = self.case("single3", [])
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertTrue(c["summ"]["status"] == "ok")
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])

    def test_02_clean_double_zero_issues(self):
        c = self.case("double4", [])
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(c["summ"]["width_cm"], 17.1)
        self.assertGreaterEqual(c["summ"]["png"]["dpi"], 299.5)
        self.assertAlmostEqual(c["summ"]["png"]["width"] / c["summ"]["png"]["dpi"] * 2.54, 17.1, delta=0.15)

    def test_03_exports_use_package_tool(self):
        c = self.case("single3", [])
        self.assertTrue(c["summ"]["png_method"].startswith("package-tool"), c["summ"]["png_method"])

    # ---------- contract invariants ----------

    def test_04_outputs_three_files_and_invariants(self):
        c = self.case("single3", demo_pack.MIXED_FAULTS)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        for name in ("figure.svg", "figure.png", "issues.json"):
            self.assertTrue((c["out"] / name).is_file(), name)
        in_ids = _ids(c["pkg"] / "figure.svg")
        out_ids = _ids(c["out"] / "figure.svg")
        self.assertEqual(set(in_ids), set(out_ids))
        ti = sum(1 for el in ET.parse(c["pkg"] / "figure.svg").getroot().iter() if _tag(el) == "text")
        to = sum(1 for el in ET.parse(c["out"] / "figure.svg").getroot().iter() if _tag(el) == "text")
        self.assertEqual(ti, to)
        for eid in in_ids:
            if eid.startswith("curve-"):
                di = [p.get("d") for p in in_ids[eid].iter() if _tag(p) == "path"]
                do = [p.get("d") for p in out_ids[eid].iter() if _tag(p) == "path"]
                self.assertEqual(di, do, eid)
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])

    def test_05_issue_schema(self):
        c = self.case("single3", ["plabel_value", "png_lowres"])
        self.assertEqual(c["rc"], 0)
        self.assertIsInstance(c["issues"], list)
        self.assertTrue(c["issues"])
        for it in c["issues"]:
            self.assertTrue(set(it) >= {"element", "problem", "fix"})
            for key in ("element", "problem", "fix"):
                self.assertIsInstance(it[key], str)
                self.assertTrue(it[key].strip())
        png_items = [it for it in c["issues"] if it["element"] == "figure.png"]
        self.assertEqual(len(png_items), 1)
        self.assertIn("dpi", png_items[0]["problem"].lower())

    # ---------- content / typography ----------

    def test_06_plabel_value_fixed(self):
        c = self.case("single3", ["plabel_value"])
        self.assertEqual([i["element"] for i in c["issues"]], ["plabel-1-1"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(_text_info(c["out"] / "figure.svg", "plabel-1-1")["txt"], "30.5")

    def test_07_name_swap_fixed(self):
        c = self.case("single3", ["name_text"])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["name-1", "name-2"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        t1 = _text_info(c["out"] / "figure.svg", "name-1")["txt"]
        t2 = _text_info(c["out"] / "figure.svg", "name-2")["txt"]
        self.assertEqual(t1, "Co\u2089S\u2088")
        self.assertEqual(t2, "Co\u2089S\u2088-Ar")

    def test_08_formula_subscripts_and_pdf_number(self):
        c = self.case("single3", ["formula_flat", "card_sub"])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["card-2", "name-1"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(_text_info(c["out"] / "figure.svg", "name-1")["txt"], "Co\u2089S\u2088")
        card2 = _text_info(c["out"] / "figure.svg", "card-2")["txt"]
        self.assertEqual(card2, "CoS\u2082 PDF#99-0102")
        self.assertNotIn("\u2089\u2089", card2)

    def test_09_card_and_legend_text(self):
        c = self.case("single3", ["card_text", "legend_text"])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["card-1", "legend-2"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(_text_info(c["out"] / "figure.svg", "card-1")["txt"], "Co\u2089S\u2088 PDF#99-0101")
        self.assertEqual(_text_info(c["out"] / "figure.svg", "legend-2")["txt"], "Co\u2089S\u2088-Ar")

    def test_10_panel_label(self):
        c = self.case("single3", ["panel_text"])
        self.assertEqual([i["element"] for i in c["issues"]], ["panel-b"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(_text_info(c["out"] / "figure.svg", "panel-b")["txt"], "(b)")

    # ---------- fonts / colours ----------

    def test_11_font_size_range(self):
        c = self.case("single3", ["font_big", "font_small"])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["card-1", "name-1"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(float(_text_info(c["out"] / "figure.svg", "card-1")["font-size"]), 7.0)
        self.assertEqual(float(_text_info(c["out"] / "figure.svg", "name-1")["font-size"]), 7.0)

    def test_12_colors_unified_per_sample(self):
        faults = ["name_color", "legend_color", "leghandle_color", "sticks_color", "curve_b_color"]
        c = self.case("single3", faults)
        self.assertEqual(sorted(i["element"] for i in c["issues"]),
                         ["curve-b2", "legend-1", "leghandle-1", "name-2", "sticks-1"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        svg = c["out"] / "figure.svg"
        self.assertEqual(_paint(svg, "name-2"), "#d62728")
        self.assertEqual(_paint(svg, "curve-b2"), "#d62728")
        self.assertEqual(_paint(svg, "legend-1"), "#1f77b4")
        self.assertEqual(_paint(svg, "leghandle-1"), "#1f77b4")
        for eid in ("curve-a1", "curve-b1", "name-1", "legend-1", "leghandle-1", "card-1", "sticks-1"):
            self.assertEqual(_paint(svg, eid), "#1f77b4", eid)

    # ---------- axes / geometry ----------

    def test_13_tick_text_and_position(self):
        c = self.case("single3", ["tick_text", "tick_pos"])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["xtick-a3", "xtick-b2"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertEqual(_text_info(c["out"] / "figure.svg", "xtick-a3")["txt"], "40")

    def test_14_plabel_and_name_positions(self):
        c = self.case("single3", ["plabel_pos", "name_pos"])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["name-2", "plabel-2-1"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])

    def test_15_sticks_position_rebuilt(self):
        c = self.case("single3", ["sticks_pos"])
        self.assertEqual([i["element"] for i in c["issues"]], ["sticks-2"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        clean = _line_coords(self.refs["single3"], "sticks-2", 0)
        fixed = _line_coords(c["out"] / "figure.svg", "sticks-2", 0)
        for a, b in zip(clean, fixed):
            self.assertAlmostEqual(a, b, delta=0.05)

    def test_16_overlap_restores_card_home(self):
        c = self.case("single3", ["overlap"])
        self.assertEqual([i["element"] for i in c["issues"]], ["card-2"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        clean = _text_info(self.refs["single3"], "card-2")
        fixed = _text_info(c["out"] / "figure.svg", "card-2")
        self.assertAlmostEqual(float(clean["x"]), float(fixed["x"]), delta=0.75)
        self.assertAlmostEqual(float(clean["y"]), float(fixed["y"]), delta=0.75)
        self.assertEqual(clean["txt"], fixed["txt"])

    def test_17_offcanvas_brought_back(self):
        c = self.case("single3", ["offcanvas"])
        self.assertEqual([i["element"] for i in c["issues"]], ["name-3"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        info = _text_info(c["out"] / "figure.svg", "name-3")
        root = ET.parse(c["out"] / "figure.svg").getroot()
        w = float(root.get("viewBox").split()[2])
        self.assertLess(float(info["x"]), w)
        self.assertEqual(info["text-anchor"], "end")

    # ---------- PNG / mixed / robustness ----------

    def test_18_png_lowres_and_missing_dpi(self):
        c = self.case("single3", ["png_lowres"])
        self.assertEqual([i["element"] for i in c["issues"]], ["figure.png"])
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        self.assertGreaterEqual(c["summ"]["png"]["dpi"], 299.5)
        self.assertAlmostEqual(c["summ"]["png"]["width"] / c["summ"]["png"]["dpi"] * 2.54, 8.3, delta=0.08)
        c2 = self.case("single3", ["png_meta"])
        self.assertEqual([i["element"] for i in c2["issues"]], ["figure.png"])
        self.assertTrue(c2["rep"]["ok"], c2["rep"]["errors"])
        self.assertGreaterEqual(c2["summ"]["png"]["dpi"], 299.5)

    def test_19_mixed_faults_double_column(self):
        c = self.case("double4", demo_pack.MIXED_FAULTS)
        self.assertEqual(set(i["element"] for i in c["issues"]), _expected(demo_pack.MIXED_FAULTS))
        self.assertTrue(c["rep"]["ok"], c["rep"]["errors"])
        ref = self.refs["double4"]
        for i in (1, 2, 3):
            got = _text_info(c["out"] / "figure.svg", f"card-{i}")
            want = _text_info(ref, f"card-{i}")
            self.assertAlmostEqual(float(got["x"]), float(want["x"]), delta=0.6)
            self.assertAlmostEqual(float(got["y"]), float(want["y"]), delta=0.6)

    def test_20_idempotent_and_deterministic(self):
        c = self.case("single3", ["name_color", "tick_text"])
        p2 = self.tmp / "idem_pkg"
        o2 = self.tmp / "idem_out"
        shutil.rmtree(p2, ignore_errors=True)
        shutil.copytree(c["pkg"], p2)
        shutil.copyfile(c["out"] / "figure.svg", p2 / "figure.svg")
        shutil.copyfile(c["out"] / "figure.png", p2 / "figure.png")
        rc2, summ2, issues2, err2 = _run_fix(p2, o2)
        self.assertEqual(rc2, 0, err2[-400:])
        self.assertEqual(issues2, [])
        # deterministic: second run on the same original package
        out_b = self.tmp / "det_out"
        rc3, _, _, _ = _run_fix(c["pkg"], out_b)
        self.assertEqual(rc3, 0)
        for name in ("figure.svg", "issues.json"):
            self.assertEqual((c["out"] / name).read_bytes(), (out_b / name).read_bytes(), name)

    def test_21_missing_or_bad_inputs_exit_2(self):
        pkg = self.tmp / "bad_missing"
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "data.json").write_text("{}", encoding="utf-8")
        out = self.tmp / "bad_missing_out"
        rc, _, _, err = _run_fix(pkg, out)
        self.assertEqual(rc, 2)
        self.assertTrue("figure.svg" in err or "missing" in err.lower())
        pkg2 = self.tmp / "bad_json"
        pkg2.mkdir(parents=True, exist_ok=True)
        (pkg2 / "data.json").write_text("{not json", encoding="utf-8")
        shutil.copyfile(self.case("single3", [])["pkg"] / "figure.svg", pkg2 / "figure.svg")
        rc2, _, _, err2 = _run_fix(pkg2, self.tmp / "bad_json_out")
        self.assertEqual(rc2, 2)
        self.assertTrue(err2.strip())

    def test_22_style_override_dpi(self):
        pkg = self.tmp / "style_pkg"
        shutil.rmtree(pkg, ignore_errors=True)
        shutil.copytree(self.case("single3", [])["pkg"], pkg)
        (pkg / "style.json").write_text(json.dumps({"dpi": 400}), encoding="utf-8")
        out = self.tmp / "style_out"
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        self.assertGreaterEqual(summ["png"]["dpi"], 395.0)
        self.assertLessEqual(summ["png"]["dpi"], 405.0)

    def test_23_stdlib_png_fallback_without_tool_or_fitz(self):
        pkg = self.tmp / "notool_pkg"
        shutil.rmtree(pkg, ignore_errors=True)
        demo_pack.build_package(pkg, "single3", ["font_big"])
        shutil.rmtree(pkg / "tools", ignore_errors=True)
        out = self.tmp / "notool_out"
        shutil.rmtree(out, ignore_errors=True)
        code = (
            "import json, sys\n"
            "sys.modules['fitz'] = None\n"
            "sys.modules['pymupdf'] = None\n"
            f"sys.path.insert(0, {str(SKILL)!r})\n"
            "import fix_figure\n"
            f"summary, issues = fix_figure.run({str(pkg)!r}, {str(out)!r})\n"
            f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
            "import verify_outputs\n"
            f"rep = verify_outputs.verify({str(pkg)!r}, {str(out)!r}, expect_elements={{'card-1'}})\n"
            "print(json.dumps({'method': summary['png_method'], 'ok': rep['ok'],"
            " 'errors': rep['errors'], 'issues': issues}))\n"
        )
        cp = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code],
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(cp.returncode, 0, cp.stderr[-500:])
        data = json.loads(cp.stdout.strip().splitlines()[-1])
        self.assertEqual(data["method"], "stdlib-fallback")
        self.assertEqual([i["element"] for i in data["issues"]], ["card-1"])
        self.assertTrue(data["ok"], data["errors"])

    def test_24_translated_stage_group_variant(self):
        base = self.tmp / "stage_base"
        shutil.rmtree(base, ignore_errors=True)
        shutil.copytree(self.case("single3", [])["pkg"], base)
        for name in ("figure.svg",):
            (base / name).write_text(_wrap_stage((base / name).read_text(encoding="utf-8")),
                                     encoding="utf-8")
        out = self.tmp / "stage_clean_out"
        rc, summ, issues, err = _run_fix(base, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        rep = verify_outputs.verify(base, out)
        self.assertTrue(rep["ok"], rep["errors"])
        fault_pkg = self.tmp / "stage_fault_pkg"
        shutil.rmtree(fault_pkg, ignore_errors=True)
        demo_pack.build_package(fault_pkg, "single3", ["name_color", "tick_pos", "plabel_pos"])
        (fault_pkg / "figure.svg").write_text(
            _wrap_stage((fault_pkg / "figure.svg").read_text(encoding="utf-8")),
            encoding="utf-8")
        fout = self.tmp / "stage_fault_out"
        rc2, summ2, issues2, err2 = _run_fix(fault_pkg, fout)
        self.assertEqual(rc2, 0, err2[-400:])
        self.assertEqual(sorted(i["element"] for i in issues2),
                         ["name-2", "plabel-2-1", "xtick-b2"])
        rep2 = verify_outputs.verify(fault_pkg, fout, ref_svg=out / "figure.svg",
                                     expect_elements={"name-2", "plabel-2-1", "xtick-b2"})
        self.assertTrue(rep2["ok"], rep2["errors"])

    def test_25_verifier_detects_tampering(self):
        c = self.case("single3", ["tick_text"])
        tam = self.tmp / "tamper"
        shutil.rmtree(tam, ignore_errors=True)
        shutil.copytree(c["out"], tam)
        root = ET.parse(tam / "figure.svg").getroot()
        for el in root.iter():
            if el.get("id") == "curve-a1":
                for d in el.iter():
                    if _tag(d) == "path":
                        d.set("d", d.get("d") + " L 999 999")
        ET.ElementTree(root).write(tam / "figure.svg", encoding="utf-8", xml_declaration=True)
        rep = verify_outputs.verify(c["pkg"], tam, ref_svg=self.refs["single3"],
                                    expect_elements={"xtick-a3"})
        self.assertFalse(rep["ok"])
        self.assertTrue(any("curve-a1" in e for e in rep["errors"]), rep["errors"])

    # ---------- alternate template conventions / adversarial inputs ----------

    def test_26_alternate_conventions_clean_no_false_positives(self):
        pkg = self.tmp / "alt_clean"
        out = self.tmp / "alt_clean_out"
        demo_pack.build_package(pkg, "single3", [])
        _alt_cleanify_svg(pkg / "figure.svg")
        before = (pkg / "figure.svg").read_bytes()
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        self.assertEqual((out / "figure.svg").read_bytes(), before)
        rep = verify_outputs.verify(pkg, out)
        self.assertTrue(rep["ok"], rep["errors"])

    def test_27_alternate_conventions_faults_detected(self):
        refp = self.tmp / "alt_ref_pkg"
        refo = self.tmp / "alt_ref_out"
        demo_pack.build_package(refp, "single3", [])
        _alt_cleanify_svg(refp / "figure.svg")
        rc, _, issues, err = _run_fix(refp, refo)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        pkg = self.tmp / "alt_fault_pkg"
        out = self.tmp / "alt_fault_out"
        faults = ["name_pos", "plabel_pos", "tick_pos", "tick_text", "sticks_pos", "font_big"]
        demo_pack.build_package(pkg, "single3", faults)
        _alt_cleanify_svg(pkg / "figure.svg")
        rc2, _, issues2, err2 = _run_fix(pkg, out)
        self.assertEqual(rc2, 0, err2[-400:])
        want = sorted(_expected(faults))
        self.assertEqual(sorted(i["element"] for i in issues2), want)
        rep = verify_outputs.verify(pkg, out, ref_svg=refo / "figure.svg",
                                    expect_elements=set(want))
        self.assertTrue(rep["ok"], rep["errors"])

    def test_28_heterogeneous_card_scale_not_flagged(self):
        pkg = self.tmp / "hscale_pkg"
        out = self.tmp / "hscale_out"
        demo_pack.build_package(pkg, "double4", [])
        dp = pkg / "data.json"
        data = json.loads(dp.read_text(encoding="utf-8"))
        data["samples"][1]["card"]["intensity"] = [v * 0.8 for v in data["samples"][1]["card"]["intensity"]]
        dp.write_text(json.dumps(data), encoding="utf-8")

        def rescale(root):
            grp = next(el for el in root.iter() if el.get("id") == "sticks-2")
            lines = [d for d in grp.iter() if _tag(d) == "line"]
            bots = [max(float(l.get("y1")), float(l.get("y2"))) for l in lines]
            base = sorted(bots)[len(bots) // 2]
            for l in lines:
                y1, y2 = float(l.get("y1")), float(l.get("y2"))
                top = min(y1, y2)
                nt = base - (base - top) * 0.8
                if y1 <= y2:
                    l.set("y1", f"{nt:.3f}")
                    l.set("y2", f"{base:.3f}")
                else:
                    l.set("y1", f"{base:.3f}")
                    l.set("y2", f"{nt:.3f}")
        _edit_svg(pkg / "figure.svg", rescale)
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])

    def test_29_missing_tool_and_png_fallback(self):
        pkg = self.tmp / "notool_clean_pkg"
        out = self.tmp / "notool_clean_out"
        shutil.rmtree(pkg, ignore_errors=True)
        shutil.copytree(self.case("single3", [])["pkg"], pkg)
        shutil.rmtree(pkg / "tools", ignore_errors=True)
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        self.assertEqual(summ["png_method"], "input-png-copy")
        self.assertEqual((out / "figure.png").read_bytes(), (pkg / "figure.png").read_bytes())
        (pkg / "figure.png").unlink()
        rc2, summ2, issues2, err2 = _run_fix(pkg, out)
        self.assertEqual(rc2, 0, err2[-400:])
        self.assertEqual(issues2, [])
        self.assertIn(summ2["png_method"], ("pymupdf-fallback", "stdlib-fallback"))
        self.assertTrue((out / "figure.png").is_file())
        rep = verify_outputs.verify(pkg, out)
        self.assertTrue(rep["ok"], rep["errors"])

    def test_30_abnormal_data_does_not_crash(self):
        pkg = self.tmp / "abnormal_pkg"
        out = self.tmp / "abnormal_out"
        demo_pack.build_package(pkg, "double4", [])
        dp = pkg / "data.json"
        data = json.loads(dp.read_text(encoding="utf-8"))
        data["samples"][0]["two_theta"][5] = float("nan")
        data["samples"][0]["intensity"][5] = float("nan")
        data["samples"][2]["peaks"] = []
        data["samples"].pop()
        dp.write_text(json.dumps(data), encoding="utf-8")
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        for name in ("figure.svg", "figure.png", "issues.json"):
            self.assertTrue((out / name).is_file(), name)

    def test_31_single_sample_scenario_clean(self):
        demo_pack.SCENARIOS["single1"] = dict(demo_pack.SCENARIOS["single3"])
        demo_pack.SCENARIOS["single1"]["samples"] = demo_pack.SCENARIOS["single3"]["samples"][:1]
        pkg = self.tmp / "single1_pkg"
        out = self.tmp / "single1_out"
        demo_pack.build_package(pkg, "single1", [])
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        rep = verify_outputs.verify(pkg, out)
        self.assertTrue(rep["ok"], rep["errors"])

    def test_32_card_moved_to_empty_area_restored(self):
        pkg = self.tmp / "far_card_pkg"
        out = self.tmp / "far_card_out"
        demo_pack.build_package(pkg, "single3", [])

        def move_card(root):
            te = _text_el_of(root, "card-2")
            te.set("y", str(float(te.get("y")) - 60))
        _edit_svg(pkg / "figure.svg", move_card)
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual([i["element"] for i in issues], ["card-2"])
        clean = _text_info(self.refs["single3"], "card-2")
        fixed = _text_info(out / "figure.svg", "card-2")
        self.assertAlmostEqual(float(clean["x"]), float(fixed["x"]), delta=0.75)
        self.assertAlmostEqual(float(clean["y"]), float(fixed["y"]), delta=0.75)

    def test_33_namespace_free_and_tspan_subscript_variants(self):
        pkg = self.tmp / "nsfree_pkg"
        out = self.tmp / "nsfree_out"
        demo_pack.build_package(pkg, "single3", [])
        p = pkg / "figure.svg"
        t = p.read_text(encoding="utf-8").replace(' xmlns="http://www.w3.org/2000/svg"', "", 1)
        p.write_text(t, encoding="utf-8")
        rc, summ, issues, err = _run_fix(pkg, out)
        self.assertEqual(rc, 0, err[-400:])
        self.assertEqual(issues, [])
        self.assertEqual((out / "figure.svg").read_bytes(), p.read_bytes())
        pkg2 = self.tmp / "tspan_pkg"
        out2 = self.tmp / "tspan_out"
        demo_pack.build_package(pkg2, "single3", [])
        p2 = pkg2 / "figure.svg"
        t2 = p2.read_text(encoding="utf-8")
        t2 = t2.replace("Co\u2089S\u2088",
                        'Co<tspan baseline-shift="sub" font-size="5">9</tspan>'
                        'S<tspan baseline-shift="sub" font-size="5">8</tspan>', 1)
        t2 = t2.replace("Co\u2089S\u2088",
                        'Co<tspan font-size="5" dy="2">9</tspan>'
                        'S<tspan font-size="5" dy="2">8</tspan>', 1)
        p2.write_text(t2, encoding="utf-8")
        rc2, summ2, issues2, err2 = _run_fix(pkg2, out2)
        self.assertEqual(rc2, 0, err2[-400:])
        self.assertEqual(issues2, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
