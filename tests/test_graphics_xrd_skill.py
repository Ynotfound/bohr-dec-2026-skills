#!/usr/bin/env python3
"""Unit tests for the graphics-xrd skill (offline, synthetic data only).

Run from the repository root:
    python -B -m unittest discover -s tests -p "test_graphics_xrd_skill.py" -v
"""
from __future__ import annotations

import json
import re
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mpl_fixture  # noqa: E402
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


def _run_fix(pkg, out, cwd=None):
    shutil.rmtree(out, ignore_errors=True)
    cp = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(FIX), str(pkg), str(out)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
        cwd=str(cwd) if cwd else None)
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


def _el(root, eid):
    return next(el for el in root.iter() if el.get("id") == eid)


def _set_text(root, eid, val):
    t = _text_el_of(root, eid)
    for c in list(t):
        t.remove(c)
    t.text = val


def _style_prop(el, prop, val):
    parts = []
    found = False
    for part in (el.get("style") or "").split(";"):
        if ":" not in part:
            continue
        k, _ = part.split(":", 1)
        if k.strip() == prop:
            parts.append(f"{prop}: {val}")
            found = True
        else:
            parts.append(part.strip())
    if not found:
        parts.append(f"{prop}: {val}")
    el.set("style", "; ".join(parts))


def _style_get(svg_path, eid, prop):
    el = _ids(svg_path)[eid]
    for d in el.iter():
        if _tag(d) in ("text", "path", "line", "polyline", "polygon"):
            m = re.search(r"(?:^|;)\s*" + re.escape(prop) + r":\s*([^;]+)", d.get("style") or "")
            if m:
                return m.group(1).strip().lower()
    return None


def _styled(svg_path, eid, prop):
    el = _ids(svg_path)[eid]
    vals = []
    for d in el.iter():
        if _tag(d) in ("text", "path", "line", "polyline", "polygon"):
            m = re.search(r"(?:^|;)\s*" + re.escape(prop) + r":\s*([^;]+)", d.get("style") or "")
            if m:
                vals.append(m.group(1).strip().lower())
    return vals


def _shape_points(svg_path, eid):
    pts = []
    for d in _ids(svg_path)[eid].iter():
        if _tag(d) == "path":
            pts += [(float(a), float(b)) for a, b in
                    re.findall(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)", d.get("d") or "")]
    return pts


def _curve_ds(svg_path):
    root = ET.parse(svg_path).getroot()
    return {el.get("id"): [p.get("d") for p in el.iter() if _tag(p) == "path"]
            for el in root.iter() if (el.get("id") or "").startswith("curve-")}


def _canvas(svg_path):
    root = ET.parse(svg_path).getroot()
    return (root.get("width"), root.get("height"), root.get("viewBox"))


def _text_count(svg_path):
    return sum(1 for el in ET.parse(svg_path).getroot().iter() if _tag(el) == "text")


def _move_stick(root, eid, idx, dx=0.0, dy=0.0):
    grp = _el(root, eid)
    p = [d for d in grp.iter() if _tag(d) == "path"][idx]
    nums = re.findall(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)", p.get("d") or "")
    x1, y1 = map(float, nums[0])
    x2, y2 = map(float, nums[1])
    p.set("d", f"M {x1 + dx:.6f} {y1:.6f} \nL {x2 + dx:.6f} {y2 + dy:.6f} \n")



# ---------- representation-variant helpers (v1.4.0 self-made fixtures) ----------

def _mpl_tspan_positions(svg_text, gids):
    """Move <text x y> onto a wrapping <tspan x y> for the selected element ids."""
    for gid in gids:
        m = re.search(r'(<g id="' + re.escape(gid) + r'">)(.*?)(</g>)', svg_text, flags=re.S)
        if not m:
            continue
        inner = m.group(2)
        tm = re.search(r'<text ([^>]*)>', inner)
        if not tm:
            continue
        attrs = tm.group(1)
        xm = re.search(r'\bx="([^"]*)"', attrs)
        ym = re.search(r'\by="([^"]*)"', attrs)
        if not xm or not ym:
            continue
        attrs2 = re.sub(r'\s*\bx="[^"]*"', '', attrs)
        attrs2 = re.sub(r'\s*\by="[^"]*"', '', attrs2)
        body = inner[tm.end():].replace('</text>', '</tspan></text>')
        inner2 = (inner[:tm.start()] + '<text ' + attrs2 + '><tspan x="' + xm.group(1)
                  + '" y="' + ym.group(1) + '">' + body)
        svg_text = svg_text[:m.start()] + m.group(1) + inner2 + m.group(3) + svg_text[m.end():]
    return svg_text


def _mpl_css_styled(svg_text):
    """Replace per-element inline fill/font declarations with descendant CSS + font shorthand."""
    rules = []
    for m in re.finditer(r'<g id="([^"]+)"><text style="([^"]*)"', svg_text):
        gid, style = m.group(1), m.group(2)
        decls = [d.strip() for d in style.split(";") if d.strip()]
        keep, moved, fs, fam = [], [], None, None
        for d in decls:
            k, _, v = d.partition(":")
            k, v = k.strip(), v.strip()
            if k == "font-size":
                fs = v
            elif k == "font-family":
                fam = v
            elif k in ("fill", "text-anchor"):
                moved.append(d)
            else:
                keep.append(d)
        if fs is None:
            continue
        rules.append("#%s text { font: %s %s; %s }" % (gid, fs, fam or "sans-serif", "; ".join(moved)))
        svg_text = svg_text.replace('<g id="%s"><text style="%s"' % (gid, style),
                                    '<g id="%s"><text style="%s"' % (gid, "; ".join(keep)))
    style_el = "<style>\n" + "\n".join(rules) + "\n</style>\n"
    return svg_text.replace("</defs>\n", "</defs>\n " + style_el, 1)


def _mpl_rect_sticks(svg_text):
    def repl(m):
        gid, inner = m.group(1), m.group(2)
        parts = re.split(r'(<path [^>]*/>\n)', inner)
        out = []
        for part in parts:
            pm = re.search(r'<path d="M ([-\d.]+) ([-\d.]+) \nL ([-\d.]+) ([-\d.]+) \n"[^>]*style="([^"]*)"', part)
            if not pm:
                out.append(part)
                continue
            x, y0, y1, style = pm.group(1), float(pm.group(2)), float(pm.group(4)), pm.group(5)
            color = re.search(r'stroke:\s*([^;]+)', style).group(1).strip()
            out.append('<rect x="%s" y="%s" width="0.8" height="%.3f" style="fill: %s; stroke: none"/>\n'
                       % (str(float(x) - 0.4), str(y1), y0 - y1, color))
        return '<g id="' + gid + '">' + "".join(out) + '</g>'
    return re.sub(r'<g id="(sticks-\d+)">(.*?)</g>', repl, svg_text, flags=re.S)


def _mpl_start_ticks(svg_text):
    return re.sub(r'(<g id="xtick-[ab]\d+"><text style="[^"]*?)text-anchor: middle([^"]*?")',
                  r'\1text-anchor: start\2', svg_text)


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

    def _mpl_case(self, scen, tag, mutate=None):
        key = ("mpl", scen, tag)
        if key not in self.cache:
            pkg = self.tmp / f"mpl_{scen}_{tag}"
            out = self.tmp / f"mplout_{scen}_{tag}"
            shutil.rmtree(pkg, ignore_errors=True)
            shutil.rmtree(out, ignore_errors=True)
            mpl_fixture.build_package(pkg, scen)
            if mutate is not None:
                mutate(pkg)
            rc, summ, issues, err = _run_fix(pkg, out, cwd=self.tmp)
            pkg2 = self.tmp / f"mpl_{scen}_{tag}_rerun"
            out2 = self.tmp / f"mplout_{scen}_{tag}_rerun"
            rc2, issues2, err2 = None, None, ""
            if rc == 0 and issues is not None:
                shutil.rmtree(pkg2, ignore_errors=True)
                shutil.copytree(pkg, pkg2)
                shutil.copy2(out / "figure.svg", pkg2 / "figure.svg")
                shutil.copy2(out / "figure.png", pkg2 / "figure.png")
                rc2, _summ2, issues2, err2 = _run_fix(pkg2, out2, cwd=self.tmp)
            self.cache[key] = {"pkg": pkg, "out": out, "rc": rc, "summ": summ,
                               "issues": issues, "err": err, "rc2": rc2,
                               "issues2": issues2, "err2": err2}
        return self.cache[key]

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


    # ---------- matplotlib-style synthetic fixtures (fictional data) ----------

    def test_34_mpl_style_clean_controls_zero_issues(self):
        for scen, wcm in (("single", 8.3), ("double", 17.1)):
            c = self._mpl_case(scen, "clean")
            self.assertEqual(c["rc"], 0, c["err"][-400:])
            self.assertEqual(c["issues"], [])
            self.assertEqual(c["summ"]["notes"], [])
            self.assertEqual(c["summ"]["issue_elements"], [])
            self.assertEqual(c["summ"]["png_method"], "input-png-copy")
            self.assertEqual((c["out"] / "figure.svg").read_bytes(),
                             (c["pkg"] / "figure.svg").read_bytes(), scen)
            self.assertAlmostEqual(c["summ"]["width_cm"], wcm, delta=1e-6)
            png = c["summ"]["png"]
            self.assertGreaterEqual(png["dpi"], 299.5)
            self.assertAlmostEqual(png["width"] / png["dpi"] * 2.54, wcm, delta=0.06)
            self.assertEqual(c["rc2"], 0, c["err2"][-400:])
            self.assertEqual(c["issues2"], [])

    def test_35_mpl_inline_style_content_and_font_faults(self):
        def mutate(pkg):
            def edit(root):
                _set_text(root, "name-2", "Co9S8")
                _set_text(root, "card-1", "CoO PDF#00-0000")
                _style_prop(_text_el_of(root, "legend-3"), "font-size", "5px")
                _set_text(root, "xlabel-b", "2θ (rad)")
                _set_text(root, "plabel-1-2", "99.9")
                _set_text(root, "panel-b", "(x)")
                _set_text(root, "xtick-b2", "45")
                _set_text(root, "ylabel-a", "Counts (a.u.)")
            _edit_svg(pkg / "figure.svg", edit)
        c = self._mpl_case("single", "content_fonts", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(sorted(i["element"] for i in c["issues"]),
                         ["card-1", "legend-3", "name-2", "panel-b", "plabel-1-2",
                          "xlabel-b", "xtick-b2", "ylabel-a"])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])
        out = c["out"] / "figure.svg"
        self.assertEqual(_text_info(out, "name-2")["txt"], "Co₉S₈")
        self.assertEqual(_text_info(out, "card-1")["txt"], "In₂O₃ PDF#71-2194")
        self.assertEqual(_style_get(out, "legend-3", "font-size"), "7px")
        self.assertEqual(_text_info(out, "xlabel-b")["txt"], "2θ (deg)")
        self.assertEqual(_text_info(out, "plabel-1-2")["txt"], "35.5")
        self.assertEqual(_text_info(out, "panel-b")["txt"], "(b)")
        self.assertEqual(_text_info(out, "xtick-b2")["txt"], "30")
        self.assertEqual(_text_info(out, "ylabel-a")["txt"], "Intensity (a.u.)")
        self.assertEqual(_curve_ds(out), _curve_ds(c["pkg"] / "figure.svg"))
        self.assertEqual(_canvas(out), _canvas(c["pkg"] / "figure.svg"))
        self.assertEqual(_text_count(out), _text_count(c["pkg"] / "figure.svg"))
        self.assertEqual(set(_ids(out)), set(_ids(c["pkg"] / "figure.svg")))

    def test_36_mpl_colors_shared_groups_and_path_sticks(self):
        def mutate(pkg):
            p = pkg / "figure.svg"
            l1 = _style_get(p, "legend-1", "fill")
            l2 = _style_get(p, "legend-2", "fill")

            def edit(root):
                _style_prop(_text_el_of(root, "legend-1"), "fill", l2)
                _style_prop(_text_el_of(root, "legend-2"), "fill", l1)
                _style_prop(_text_el_of(root, "name-1"), "fill", "#ff00ff")
                for d in _el(root, "curve-b2").iter():
                    if _tag(d) == "path":
                        _style_prop(d, "stroke", "#9467bd")
                for d in _el(root, "leghandle-1").iter():
                    if _tag(d) == "path":
                        _style_prop(d, "stroke", "#ff7f0e")
                _move_stick(root, "sticks-3", 1, dx=4.0)
                _move_stick(root, "sticks-1", 1, dy=-4.0)
            _edit_svg(p, edit)
        c = self._mpl_case("single", "colors_sticks", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(sorted(i["element"] for i in c["issues"]),
                         ["curve-b2", "legend-1", "legend-2", "leghandle-1",
                          "name-1", "sticks-1", "sticks-3"])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])
        out = c["out"] / "figure.svg"
        self.assertEqual(_style_get(out, "legend-1", "fill"), "#1f77b4")
        self.assertEqual(_style_get(out, "legend-2", "fill"), "#d62728")
        self.assertEqual(_style_get(out, "name-1", "fill"), "#1f77b4")
        self.assertEqual(_style_get(out, "curve-b2", "stroke"), "#d62728")
        self.assertEqual(_style_get(out, "leghandle-1", "stroke"), "#1f77b4")
        self.assertEqual(set(_styled(out, "sticks-1", "stroke")), {"#1f77b4"})
        self.assertEqual(set(_styled(out, "sticks-3", "stroke")), {"#2ca02c"})
        clean = self._mpl_case("single", "clean")["out"] / "figure.svg"
        for eid in ("sticks-1", "sticks-3"):
            got = _shape_points(out, eid)
            ref = _shape_points(clean, eid)
            self.assertEqual(len(got), len(ref), eid)
            for (gx, gy), (rx, ry) in zip(got, ref):
                self.assertAlmostEqual(gx, rx, delta=0.02)
                self.assertAlmostEqual(gy, ry, delta=0.02)
        self.assertEqual(_curve_ds(out), _curve_ds(c["pkg"] / "figure.svg"))


    def test_37_mpl_geometry_stacked_cards_and_overlaps(self):
        def move_card(pkg):
            def edit(root):
                t = _text_el_of(root, "card-4")
                t.set("y", str(float(t.get("y")) - 40.0))
            _edit_svg(pkg / "figure.svg", edit)
        c = self._mpl_case("double", "card_move_stacked", move_card)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual([i["element"] for i in c["issues"]], ["card-4"])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])
        self.assertEqual(_curve_ds(c["out"] / "figure.svg"),
                         _curve_ds(c["pkg"] / "figure.svg"))

        def overlap_and_offcanvas(pkg):
            def edit(root):
                t1 = _text_el_of(root, "legend-1")
                t2 = _text_el_of(root, "legend-2")
                t2.set("x", t1.get("x"))
                t2.set("y", t1.get("y"))
                t3 = _text_el_of(root, "name-3")
                t3.set("x", str(float(t3.get("x")) + 90.0))
            _edit_svg(pkg / "figure.svg", edit)
        c2 = self._mpl_case("single", "overlap_offcanvas", overlap_and_offcanvas)
        self.assertEqual(c2["rc"], 0, c2["err"][-400:])
        self.assertEqual(sorted(i["element"] for i in c2["issues"]),
                         ["legend-2", "name-3"])
        self.assertEqual(c2["rc2"], 0, c2["err2"][-400:])
        self.assertEqual(c2["issues2"], [])
        out2 = c2["out"] / "figure.svg"
        width = float(_canvas(out2)[0].rstrip("pt"))
        self.assertLessEqual(float(_text_info(out2, "name-3")["x"]), width)

    def test_38_mpl_png_lowres_unclipped_and_tspan_clean(self):
        def lowres(pkg):
            mpl_fixture._blank_png(pkg / "figure.png", 8.3, 205.0 / 235.275591, dpi=96)
        c = self._mpl_case("single", "png_lowres", lowres)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual([i["element"] for i in c["issues"]], ["figure.png"])
        self.assertEqual((c["out"] / "figure.svg").read_bytes(),
                         (c["pkg"] / "figure.svg").read_bytes())
        png = c["summ"]["png"]
        self.assertGreaterEqual(png["dpi"], 299.5)
        self.assertAlmostEqual(png["width"] / png["dpi"] * 2.54, 8.3, delta=0.06)
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

        def unclipped(pkg):
            def edit(root):
                el = _el(root, "curve-a1")
                for d in el.iter():
                    if _tag(d) == "path":
                        d.attrib.pop("clip-path", None)
                        pts = re.findall(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)", d.get("d") or "")
                        x, y = map(float, pts[-1])
                        d.set("d", (d.get("d") or "") + f"L {x + 40.0:.6f} {y:.6f} \n")
            _edit_svg(pkg / "figure.svg", edit)
        c2 = self._mpl_case("single", "unclipped_curve", unclipped)
        self.assertEqual(c2["rc"], 0, c2["err"][-400:])
        self.assertEqual(c2["issues"], [])
        self.assertEqual(c2["summ"]["notes"], [])
        self.assertEqual((c2["out"] / "figure.svg").read_bytes(),
                         (c2["pkg"] / "figure.svg").read_bytes())
        self.assertEqual(c2["issues2"], [])

        def tspan(pkg):
            p = pkg / "figure.svg"
            s = p.read_text(encoding="utf-8")
            old = ">Co₉S₈<"
            new = ('>Co<tspan baseline-shift="sub" font-size="5">9</tspan>'
                   'S<tspan baseline-shift="sub" font-size="5">8</tspan><')
            self.assertIn(old, s)
            p.write_text(s.replace(old, new, 1), encoding="utf-8", newline="\n")
        c3 = self._mpl_case("single", "tspan_clean", tspan)
        self.assertEqual(c3["rc"], 0, c3["err"][-400:])
        self.assertEqual(c3["issues"], [])
        self.assertEqual((c3["out"] / "figure.svg").read_bytes(),
                         (c3["pkg"] / "figure.svg").read_bytes())

    def test_39_mpl_mixed_faults_and_artifact_preservation(self):
        def mutate(pkg):
            p = pkg / "figure.svg"

            def edit(root):
                _set_text(root, "plabel-1-1", "99.9")
                _set_text(root, "name-1", "WRONG")
                _style_prop(_text_el_of(root, "legend-2"), "fill", "#1f77b4")
                _style_prop(_text_el_of(root, "name-2"), "font-size", "10px")
                _set_text(root, "xtick-a3", "45")
                _move_stick(root, "sticks-2", 1, dx=5.0)
            _edit_svg(p, edit)
            mpl_fixture._blank_png(pkg / "figure.png", 8.3, 205.0 / 235.275591, dpi=96)
        c = self._mpl_case("single", "mixed", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        expected = ["figure.png", "legend-2", "name-1", "name-2",
                    "plabel-1-1", "sticks-2", "xtick-a3"]
        self.assertEqual(sorted(i["element"] for i in c["issues"]), expected)
        self.assertEqual(sorted(c["summ"]["issue_elements"]), expected)
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])
        out = c["out"] / "figure.svg"
        clean = self._mpl_case("single", "clean")["out"] / "figure.svg"
        self.assertEqual(_text_info(out, "plabel-1-1")["txt"], "30.5")
        self.assertEqual(_text_info(out, "name-1")["txt"], "Vac")
        self.assertEqual(_style_get(out, "legend-2", "fill"), "#d62728")
        self.assertEqual(_style_get(out, "name-2", "font-size"), "7px")
        self.assertEqual(_text_info(out, "xtick-a3")["txt"], "40")
        got = _shape_points(out, "sticks-2")
        ref = _shape_points(clean, "sticks-2")
        self.assertEqual(len(got), len(ref))
        for (gx, gy), (rx, ry) in zip(got, ref):
            self.assertAlmostEqual(gx, rx, delta=0.02)
            self.assertAlmostEqual(gy, ry, delta=0.02)
        self.assertEqual(_canvas(out), _canvas(c["pkg"] / "figure.svg"))
        self.assertEqual(_curve_ds(out), _curve_ds(c["pkg"] / "figure.svg"))
        self.assertEqual(_text_count(out), _text_count(c["pkg"] / "figure.svg"))
        self.assertEqual(set(_ids(out)), set(_ids(c["pkg"] / "figure.svg")))
        png = c["summ"]["png"]
        self.assertGreaterEqual(png["dpi"], 299.5)
        self.assertAlmostEqual(png["width"] / png["dpi"] * 2.54, 8.3, delta=0.06)
        for name in ("figure.svg", "figure.png", "issues.json"):
            self.assertTrue((c["out"] / name).is_file(), name)


    # ---------- regression: neutral colours, sample-count changes, home restore ----------

    def test_40_mpl_neutral_black_texts_and_sticks_clean(self):
        def mutate(pkg):
            def edit(root):
                for eid in ("name-1", "name-2", "name-3", "legend-1", "legend-2",
                            "legend-3", "card-1", "card-2", "card-3"):
                    _style_prop(_text_el_of(root, eid), "fill", "#000000")
                for eid in ("sticks-1", "sticks-2", "sticks-3"):
                    for d in _el(root, eid).iter():
                        if _tag(d) == "path":
                            _style_prop(d, "stroke", "#000000")
            _edit_svg(pkg / "figure.svg", edit)
        c = self._mpl_case("single", "neutral_black", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertEqual((c["out"] / "figure.svg").read_bytes(),
                         (c["pkg"] / "figure.svg").read_bytes())
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

    def _two_sample_mutate(self, recolour):
        def mutate(pkg):
            dp = pkg / "data.json"
            data = json.loads(dp.read_text(encoding="utf-8"))
            data["samples"] = data["samples"][:2]
            dp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")

            def edit(root):
                drop = {"curve-a3", "sticks-3", "card-3", "name-3", "plabel-3-1",
                        "plabel-3-2", "curve-b3", "leghandle-3", "legend-3"}
                for parent in list(root.iter()):
                    for ch in list(parent):
                        if ch.get("id") in drop:
                            parent.remove(ch)
                if recolour:
                    for d in _el(root, "sticks-1").iter():
                        if _tag(d) == "path":
                            _style_prop(d, "stroke", "#d62728")
            _edit_svg(pkg / "figure.svg", edit)
        return mutate

    def test_41_mpl_two_sample_sticks_recoloured_to_other_sample(self):
        c = self._mpl_case("single", "two_sample_sticks_bad", self._two_sample_mutate(True))
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual([i["element"] for i in c["issues"]], ["sticks-1"])
        out = c["out"] / "figure.svg"
        self.assertEqual(set(_styled(out, "sticks-1", "stroke")), {"#1f77b4"})
        self.assertEqual(_curve_ds(out), _curve_ds(c["pkg"] / "figure.svg"))
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

    def test_42_mpl_two_sample_variant_clean_unchanged(self):
        c = self._mpl_case("single", "two_sample_clean", self._two_sample_mutate(False))
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertEqual((c["out"] / "figure.svg").read_bytes(),
                         (c["pkg"] / "figure.svg").read_bytes())
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

    def test_43_mpl_card_crossing_sticks_band_restored(self):
        def mutate(pkg):
            def edit(root):
                t = _text_el_of(root, "card-1")
                t.set("y", str(float(t.get("y")) + 14.0))
                t.set("x", str(float(t.get("x")) + 6.0))
            _edit_svg(pkg / "figure.svg", edit)
        c = self._mpl_case("double", "card_cross_band", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual([i["element"] for i in c["issues"]], ["card-1"])
        clean = self._mpl_case("double", "clean")["out"] / "figure.svg"
        got = _text_info(c["out"] / "figure.svg", "card-1")
        ref = _text_info(clean, "card-1")
        self.assertAlmostEqual(float(got["x"]), float(ref["x"]), delta=0.3)
        self.assertAlmostEqual(float(got["y"]), float(ref["y"]), delta=0.3)
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

    def test_44_mpl_legend_onto_curve_restored_to_handle_home(self):
        def mutate(pkg):
            def edit(root):
                t = _text_el_of(root, "legend-2")
                t.set("x", "118")
                t.set("y", "160")
            _edit_svg(pkg / "figure.svg", edit)
        c = self._mpl_case("single", "legend_curve_home", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual([i["element"] for i in c["issues"]], ["legend-2"])
        self.assertIn("图例", c["issues"][0]["fix"])
        clean = self._mpl_case("single", "clean")["out"] / "figure.svg"
        got = _text_info(c["out"] / "figure.svg", "legend-2")
        ref = _text_info(clean, "legend-2")
        self.assertAlmostEqual(float(got["x"]), float(ref["x"]), delta=0.6)
        self.assertAlmostEqual(float(got["y"]), float(ref["y"]), delta=0.6)
        self.assertEqual(_curve_ds(c["out"] / "figure.svg"),
                         _curve_ds(c["pkg"] / "figure.svg"))
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

    def test_45_mpl_legend_on_legend_culprit_restored(self):
        def mutate(pkg):
            def edit(root):
                t1 = _text_el_of(root, "legend-1")
                t2 = _text_el_of(root, "legend-2")
                t1.set("x", t2.get("x"))
                t1.set("y", t2.get("y"))
            _edit_svg(pkg / "figure.svg", edit)
        c = self._mpl_case("single", "legend_on_legend_home", mutate)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual([i["element"] for i in c["issues"]], ["legend-1"])
        clean = self._mpl_case("single", "clean")["out"] / "figure.svg"
        got = _text_info(c["out"] / "figure.svg", "legend-1")
        ref = _text_info(clean, "legend-1")
        self.assertAlmostEqual(float(got["x"]), float(ref["x"]), delta=0.6)
        self.assertAlmostEqual(float(got["y"]), float(ref["y"]), delta=0.6)
        ref2 = _text_info(clean, "legend-2")
        got2 = _text_info(c["out"] / "figure.svg", "legend-2")
        self.assertAlmostEqual(float(got2["y"]), float(ref2["y"]), delta=0.3)
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

    def test_46_demo_row_stacked_card_moves_restored(self):
        clean_svg = self.refs["double4"]

        def run_case(tag, move):
            pkg = self.tmp / f"demo_{tag}_pkg"
            out = self.tmp / f"demo_{tag}_out"
            demo_pack.build_package(pkg, "double4", [])
            _edit_svg(pkg / "figure.svg", move)
            rc, summ, issues, err = _run_fix(pkg, out)
            self.assertEqual(rc, 0, err[-400:])
            return issues, out / "figure.svg"

        def up(root):
            t = _text_el_of(root, "card-2")
            t.set("y", str(float(t.get("y")) - 55.0))

        issues, out = run_case("card2up", up)
        self.assertEqual([i["element"] for i in issues], ["card-2"])
        ref = _text_info(clean_svg, "card-2")
        got = _text_info(out, "card-2")
        self.assertAlmostEqual(float(got["x"]), float(ref["x"]), delta=0.3)
        self.assertAlmostEqual(float(got["y"]), float(ref["y"]), delta=0.3)

        def onto(root):
            a = _text_el_of(root, "card-3")
            b = _text_el_of(root, "card-1")
            b.set("x", a.get("x"))
            b.set("y", a.get("y"))

        issues, out = run_case("card1on3", onto)
        self.assertEqual([i["element"] for i in issues], ["card-1"])
        ref = _text_info(clean_svg, "card-1")
        got = _text_info(out, "card-1")
        self.assertAlmostEqual(float(got["x"]), float(ref["x"]), delta=0.3)
        self.assertAlmostEqual(float(got["y"]), float(ref["y"]), delta=0.3)


    # ---------- v1.4.0 representation variants ----------

    def test_47_mpl_tspan_positioned_text_clean_and_faults(self):
        def tspan_clean(pkg):
            p = pkg / "figure.svg"
            p.write_text(_mpl_tspan_positions(
                p.read_text(encoding="utf-8"),
                ["name-1", "card-2", "plabel-1-1", "legend-1", "panel-a", "xtick-a3"]),
                encoding="utf-8")

        c = self._mpl_case("single", "tspan_clean", mutate=tspan_clean)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

        def tspan_card(pkg):
            p = pkg / "figure.svg"
            s = _mpl_tspan_positions(p.read_text(encoding="utf-8"),
                                     ["name-1", "card-2", "plabel-1-1"])
            s = re.sub(r'(<g id="card-2">.*?<tspan) x="[^"]*" y="[^"]*"',
                       lambda m: m.group(1) + ' x="180" y="70"', s, count=1, flags=re.S)
            p.write_text(s, encoding="utf-8")

        c2 = self._mpl_case("single", "tspan_card_move", mutate=tspan_card)
        self.assertEqual(c2["rc"], 0, c2["err"][-400:])
        self.assertEqual([i["element"] for i in c2["issues"]], ["card-2"])
        lay = mpl_fixture.LAYOUT["single"]
        info = _text_info(c2["out"] / "figure.svg", "card-2")
        self.assertAlmostEqual(float(info["x"]), lay["a"][2], delta=1.2)
        self.assertAlmostEqual(float(info["y"]), lay["card_y0"] - lay["card_step"], delta=1.2)
        self.assertEqual(info["txt"], "Co₉S₈ PDF#65-6801")
        self.assertEqual(c2["rc2"], 0, c2["err2"][-400:])
        self.assertEqual(c2["issues2"], [])

        def tspan_name(pkg):
            p = pkg / "figure.svg"
            s = _mpl_tspan_positions(p.read_text(encoding="utf-8"), ["name-1"])
            s = s.replace(">Vac<", ">VacX<", 1)
            p.write_text(s, encoding="utf-8")

        c3 = self._mpl_case("single", "tspan_name_text", mutate=tspan_name)
        self.assertEqual(c3["rc"], 0, c3["err"][-400:])
        self.assertEqual([i["element"] for i in c3["issues"]], ["name-1"])
        lay = mpl_fixture.LAYOUT["single"]
        info3 = _text_info(c3["out"] / "figure.svg", "name-1")
        self.assertEqual(info3["txt"], "Vac")
        prof = mpl_fixture._profile(70.0, mpl_fixture.PEAKS["single"][0])
        exp_y = lay["base_a"][0] - lay["amp_a"] * prof - 2.05
        self.assertAlmostEqual(float(info3["x"]), lay["a"][2], delta=1.0)
        self.assertAlmostEqual(float(info3["y"]), exp_y, delta=1.0)
        self.assertEqual(c3["rc2"], 0, c3["err2"][-400:])
        self.assertEqual(c3["issues2"], [])

    def test_48_mpl_css_descendant_and_font_shorthand(self):
        def css_clean(pkg):
            p = pkg / "figure.svg"
            p.write_text(_mpl_css_styled(p.read_text(encoding="utf-8")), encoding="utf-8")

        c = self._mpl_case("double", "css_styled", mutate=css_clean)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

        def css_legend(pkg):
            p = pkg / "figure.svg"
            s = _mpl_css_styled(p.read_text(encoding="utf-8"))
            s = re.sub(r'(#legend-1 text \{[^}]*fill: )#[0-9a-fA-F]{6}', r'\1#2ca02c', s, count=1)
            p.write_text(s, encoding="utf-8")

        c2 = self._mpl_case("double", "css_legend_color", mutate=css_legend)
        self.assertEqual(c2["rc"], 0, c2["err"][-400:])
        self.assertEqual([i["element"] for i in c2["issues"]], ["legend-1"])
        self.assertEqual(_paint(c2["out"] / "figure.svg", "legend-1"), "#1f77b4")
        self.assertEqual(c2["rc2"], 0, c2["err2"][-400:])
        self.assertEqual(c2["issues2"], [])

        def css_font(pkg):
            p = pkg / "figure.svg"
            s = _mpl_css_styled(p.read_text(encoding="utf-8"))
            s = s.replace("#card-1 text { font: 7px", "#card-1 text { font: 9px", 1)
            p.write_text(s, encoding="utf-8")

        c3 = self._mpl_case("single", "css_font_shorthand", mutate=css_font)
        self.assertEqual(c3["rc"], 0, c3["err"][-400:])
        self.assertEqual([i["element"] for i in c3["issues"]], ["card-1"])
        t = _text_el_of(ET.parse(c3["out"] / "figure.svg").getroot(), "card-1")
        self.assertIn("7px", (t.get("style") or "") + (t.get("font-size") or ""))
        self.assertEqual(c3["rc2"], 0, c3["err2"][-400:])
        self.assertEqual(c3["issues2"], [])

    def test_49_mpl_rect_sticks_clean_position_and_color(self):
        def rect_clean(pkg):
            p = pkg / "figure.svg"
            p.write_text(_mpl_rect_sticks(p.read_text(encoding="utf-8")), encoding="utf-8")

        c = self._mpl_case("double", "rect_sticks_clean", mutate=rect_clean)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

        def rect_move(pkg):
            p = pkg / "figure.svg"
            s = _mpl_rect_sticks(p.read_text(encoding="utf-8"))
            blocks = re.split(r'(<g id="sticks-\d+">.*?</g>)', s, flags=re.S)
            for k, b in enumerate(blocks):
                if b.startswith('<g id="sticks-1">'):
                    rs = list(re.finditer(r'<rect x="([^"]+)"', b))
                    r = rs[1]
                    blocks[k] = b[:r.start(1)] + str(float(r.group(1)) + 18.0) + b[r.end(1):]
            p.write_text("".join(blocks), encoding="utf-8")

        c2 = self._mpl_case("double", "rect_sticks_move", mutate=rect_move)
        self.assertEqual(c2["rc"], 0, c2["err"][-400:])
        self.assertEqual([i["element"] for i in c2["issues"]], ["sticks-1"])
        root = ET.parse(c2["out"] / "figure.svg").getroot()
        byid = {el.get("id"): el for el in root.iter() if el.get("id")}
        xs = sorted(float(r.get("x")) for r in byid["sticks-1"] if _tag(r) == "rect")
        ref = ET.parse(c["pkg"] / "figure.svg").getroot()
        refby = {el.get("id"): el for el in ref.iter() if el.get("id")}
        ref_xs = sorted(float(r.get("x")) for r in refby["sticks-1"] if _tag(r) == "rect")
        for got, want in zip(xs, ref_xs):
            self.assertAlmostEqual(got, want, delta=0.2)
        self.assertEqual(c2["rc2"], 0, c2["err2"][-400:])
        self.assertEqual(c2["issues2"], [])

        def rect_color(pkg):
            p = pkg / "figure.svg"
            s = _mpl_rect_sticks(p.read_text(encoding="utf-8"))
            m = re.search(r'(<g id="sticks-2">)(.*?)(</g>)', s, flags=re.S)
            inner = m.group(2).replace("fill: #d62728", "fill: #2ca02c")
            p.write_text(s[:m.start()] + m.group(1) + inner + m.group(3) + s[m.end():],
                         encoding="utf-8")

        c3 = self._mpl_case("double", "rect_sticks_color", mutate=rect_color)
        self.assertEqual(c3["rc"], 0, c3["err"][-400:])
        self.assertEqual([i["element"] for i in c3["issues"]], ["sticks-2"])
        out_text = (c3["out"] / "figure.svg").read_text(encoding="utf-8")
        m = re.search(r'<g id="sticks-2">.*?</g>', out_text, flags=re.S)
        self.assertNotIn("#2ca02c", m.group(0))
        self.assertIn("#d62728", m.group(0))
        self.assertEqual(c3["rc2"], 0, c3["err2"][-400:])
        self.assertEqual(c3["issues2"], [])

    def test_50_mpl_start_anchored_ticks_clean_and_fault(self):
        def tick_clean(pkg):
            p = pkg / "figure.svg"
            p.write_text(_mpl_start_ticks(p.read_text(encoding="utf-8")), encoding="utf-8")

        c = self._mpl_case("double", "start_ticks_clean", mutate=tick_clean)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(c["issues"], [])
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])

        def tick_move(pkg):
            p = pkg / "figure.svg"
            s = _mpl_start_ticks(p.read_text(encoding="utf-8"))
            s = re.sub(r'(<g id="xtick-b2"><text[^>]*\bx=")([^"]+)(")',
                       lambda m: m.group(1) + str(float(m.group(2)) + 25.0) + m.group(3),
                       s, count=1)
            p.write_text(s, encoding="utf-8")

        c2 = self._mpl_case("double", "start_ticks_move", mutate=tick_move)
        self.assertEqual(c2["rc"], 0, c2["err"][-400:])
        self.assertEqual([i["element"] for i in c2["issues"]], ["xtick-b2"])
        got = _text_info(c2["out"] / "figure.svg", "xtick-b2")
        ref = _text_info(c["pkg"] / "figure.svg", "xtick-b2")
        tel = _text_el_of(ET.parse(c2["out"] / "figure.svg").getroot(), "xtick-b2")
        anchor = tel.get("text-anchor") or ""
        if not anchor:
            m_ta = re.search(r"text-anchor:\s*([a-z]+)", tel.get("style") or "")
            anchor = m_ta.group(1) if m_ta else ""
        self.assertEqual(anchor, "start")
        self.assertAlmostEqual(float(got["x"]), float(ref["x"]), delta=0.4)
        self.assertEqual(c2["rc2"], 0, c2["err2"][-400:])
        self.assertEqual(c2["issues2"], [])

    def test_51_mpl_png_fallback_exact_dpi_without_tool(self):
        def rename(pkg):
            p = pkg / "figure.svg"
            p.write_text(p.read_text(encoding="utf-8").replace("Vac", "VacX"), encoding="utf-8")

        c = self._mpl_case("single", "png_fallback_dpi", mutate=rename)
        self.assertEqual(c["rc"], 0, c["err"][-400:])
        self.assertEqual(sorted(i["element"] for i in c["issues"]), ["legend-1", "name-1"])
        self.assertIn(c["summ"]["png_method"], ("pymupdf-fallback", "stdlib-fallback"))
        self.assertGreaterEqual(c["summ"]["png"]["dpi"], 300.0)
        self.assertAlmostEqual(c["summ"]["png"]["width"] / c["summ"]["png"]["dpi"] * 2.54,
                               8.3, delta=0.02)
        self.assertEqual(c["rc2"], 0, c["err2"][-400:])
        self.assertEqual(c["issues2"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
