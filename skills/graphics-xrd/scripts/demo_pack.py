#!/usr/bin/env python3
"""Synthetic XRD figure-package generator (fictional data, self-test only).

Builds a package following the public template convention:
    <out>/data.json, <out>/figure.svg, <out>/figure.png, <out>/tools/svg2png.py

Usage:
    python -B scripts/demo_pack.py list
    python -B scripts/demo_pack.py build <out_dir> [--scenario single3|double4]
        [--faults name1,name2,...] [--png-dpi 300]

All sample names, peaks, PDF card numbers and colours are invented for testing.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path
import xml.etree.ElementTree as ET

PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#8c564b", "#17becf"]

SCENARIOS = {
    "single3": {
        "column": "single", "width_cm": 8.3, "height_cm": 7.2,
        "panels": {"a": {"x_range": [20, 70]}, "b": {"x_range": [28.5, 32.5]}},
        "samples": [
            {"name": "Co9S8", "card_name": "Co9S8 PDF#99-0101", "peaks": [30.52, 42.18],
             "gauss": [(30.52, 100, 0.18), (42.18, 64, 0.22), (35.2, 15, 0.24), (26.5, 9, 0.26)],
             "card_theta": [21.5, 30.58, 35.2, 41.9, 46.9, 51.0, 61.2],
             "card_int": [12, 100, 15, 55, 11, 18, 8]},
            {"name": "Co9S8-Ar", "card_name": "CoS2 PDF#99-0102", "peaks": [30.48, 42.05],
             "gauss": [(30.48, 100, 0.20), (42.05, 58, 0.22), (36.1, 9, 0.30), (44.5, 7, 0.35)],
             "card_theta": [27.8, 30.6, 36.0, 41.8, 47.5, 51.1, 58.3, 60.0],
             "card_int": [9, 100, 10, 50, 8, 55, 12, 7]},
            {"name": "CoO", "card_name": None, "peaks": [36.49, 42.40],
             "gauss": [(30.2, 12, 0.40), (36.49, 40, 0.30), (42.40, 52, 0.28), (46.5, 20, 0.30)],
             "card_theta": [], "card_int": []},
        ],
    },
    "double4": {
        "column": "double", "width_cm": 17.1, "height_cm": 9.0,
        "panels": {"a": {"x_range": [15, 75]}, "b": {"x_range": [28.0, 33.0]}},
        "samples": [
            {"name": "Co9S8", "card_name": "Co9S8 PDF#99-0101", "peaks": [30.52, 42.18],
             "gauss": [(30.52, 100, 0.18), (42.18, 64, 0.22), (35.2, 15, 0.24), (51.0, 12, 0.25)],
             "card_theta": [21.5, 30.58, 35.2, 41.9, 46.9, 51.0, 61.2],
             "card_int": [12, 100, 15, 55, 11, 18, 8]},
            {"name": "Co9S8-300", "card_name": "Co9S8 PDF#99-0101", "peaks": [30.48, 42.05],
             "gauss": [(30.48, 100, 0.20), (42.05, 58, 0.22), (36.1, 9, 0.30), (51.1, 10, 0.28)],
             "card_theta": [21.5, 30.58, 35.2, 41.9, 46.9, 51.0, 61.2],
             "card_int": [12, 100, 15, 55, 11, 18, 8]},
            {"name": "CoS2", "card_name": "CoS2 PDF#99-0102", "peaks": [30.60, 41.80],
             "gauss": [(30.60, 100, 0.19), (41.80, 50, 0.24), (36.0, 10, 0.30), (47.5, 8, 0.35)],
             "card_theta": [27.8, 30.6, 36.0, 41.8, 47.5, 51.1, 58.3, 60.0],
             "card_int": [9, 100, 10, 50, 8, 55, 12, 7]},
            {"name": "CoO", "card_name": None, "peaks": [36.49, 42.40],
             "gauss": [(30.2, 12, 0.40), (36.49, 40, 0.30), (42.40, 52, 0.28), (46.5, 20, 0.30)],
             "card_theta": [], "card_int": []},
        ],
    },
}

FAULT_SPECS = {
    "plabel_value": ["plabel-1-1"],
    "plabel_pos": ["plabel-2-1"],
    "name_text": ["name-1", "name-2"],
    "name_color": ["name-2"],
    "name_pos": ["name-2"],
    "card_text": ["card-1"],
    "card_sub": ["card-2"],
    "formula_flat": ["name-1"],
    "legend_text": ["legend-2"],
    "legend_color": ["legend-1"],
    "leghandle_color": ["leghandle-1"],
    "font_big": ["card-1"],
    "font_small": ["name-1"],
    "tick_text": ["xtick-a3"],
    "tick_pos": ["xtick-b2"],
    "panel_text": ["panel-b"],
    "overlap": ["card-2"],
    "offcanvas": ["name-3"],
    "sticks_color": ["sticks-1"],
    "sticks_pos": ["sticks-2"],
    "curve_b_color": ["curve-b2"],
    "png_lowres": ["figure.png"],
    "png_meta": ["figure.png"],
}
MIXED_FAULTS = ["plabel_value", "name_text", "legend_color", "font_big",
                "tick_text", "sticks_pos", "png_lowres"]


ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn
Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb
Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm
Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og""".split())
_ELEM_RE = re.compile(r"([A-Z][a-z]?)(\d*)")


def _is_formula_token(tok):
    if not tok or not tok[0].isalpha():
        return False
    pos, elems, counts = 0, 0, 0
    while pos < len(tok):
        m = _ELEM_RE.match(tok, pos)
        if not m or m.group(1) not in ELEMENTS:
            return False
        elems += 1
        if m.group(2):
            counts += 1
        pos = m.end()
    return elems >= 2 and counts >= 1


def formula_text(s):
    """Render stoichiometric digits as unicode subscripts (demo-side, independent)."""
    out = []
    for tok in re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9]+", s):
        if _is_formula_token(tok):
            tok = re.sub(r"(?<=[A-Za-z])(\d+)", lambda m: "".join(chr(0x2080 + int(c)) for c in m.group(1)), tok)
        out.append(tok)
    return "".join(out)


def fmt(v, d=3):
    s = f"{v:.{d}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def nice_ticks(lo, hi, max_ticks=6):
    span = hi - lo
    best = None
    for mag in range(-3, 5):
        for step in (1.0, 2.0, 2.5, 5.0):
            s = step * (10 ** mag)
            first = math.ceil(lo / s - 1e-9) * s
            vals = []
            v = first
            while v <= hi + 1e-9 and len(vals) < 50:
                vals.append(round(v, 6))
                v += s
            if not vals or len(vals) > max_ticks:
                continue
            score = abs(s - span / 5.0)
            if best is None or score < best[0] - 1e-12:
                best = (score, s, vals)
    if best is None:
        return [round(lo, 3), round(hi, 3)], 1
    s, vals = best[1], best[2]
    dec = 0
    while dec < 3 and abs(s * 10 ** dec - round(s * 10 ** dec)) > 1e-6:
        dec += 1
    return [round(v, dec) for v in vals], dec


def synth_curve(gauss, theta, phase):
    base = 0.035
    out = []
    for t in theta:
        v = base
        for c, h, w in gauss:
            v += h * math.exp(-0.5 * ((t - c) / w) ** 2)
        v += 1.2 * math.sin(0.7 * t + phase) + 0.6 * math.sin(1.9 * t + 2.0 * phase)
        out.append(round(v, 4))
    return out


def build_data(sc):
    theta = [round(20.0 + 0.05 * k, 2) for k in range(1001)]
    samples = []
    for idx, s in enumerate(sc["samples"]):
        inten = synth_curve(s["gauss"], theta, 0.4 + 1.3 * idx)
        sample = {"name": s["name"], "two_theta": theta, "intensity": inten,
                  "peaks": list(s["peaks"])}
        if s["card_name"]:
            sample["card"] = {"name": s["card_name"],
                              "two_theta": list(s["card_theta"]),
                              "intensity": list(s["card_int"])}
        samples.append(sample)
    data = {"column": sc["column"], "width_cm": sc["width_cm"],
            "panels": {p: {"x_range": list(v["x_range"])} for p, v in sc["panels"].items()},
            "samples": samples}
    return data


def _sub(parent, tag, attrib=None, text=None):
    el = ET.SubElement(parent, tag, attrib or {})
    if text is not None:
        el.text = text
    return el


def _path_d(pts):
    if not pts:
        return ""
    return "M " + " L ".join(f"{fmt(x, 2)} {fmt(y, 2)}" for x, y in pts)


def build_svg(data, sc):
    samples = data["samples"]
    n = len(samples)
    W = round(sc["width_cm"] / 2.54 * 72.0, 3)
    H = round(sc["height_cm"] / 2.54 * 72.0, 3)
    ml, mr, mt, mb = 40.0, 12.0, 22.0, 46.0
    plot_top, plot_bottom = mt, H - mb
    gap = 30.0 if sc["column"] == "single" else 46.0
    avail = W - ml - mr
    a_w = 0.5 * (avail - gap)
    b_w = avail - gap - a_w
    ax0, ax1 = ml, ml + a_w
    bx0, bx1 = ax1 + gap, ax1 + gap + b_w
    alo, ahi = sc["panels"]["a"]["x_range"]
    blo, bhi = sc["panels"]["b"]["x_range"]
    rh = (plot_bottom - plot_top) / n

    def px_a(t):
        return ax0 + (t - alo) / (ahi - alo) * a_w

    def px_b(t):
        return bx0 + (t - blo) / (bhi - blo) * b_w

    root = ET.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": f"{fmt(sc['width_cm'], 2)}cm", "height": f"{fmt(sc['height_cm'], 2)}cm",
        "viewBox": f"0 0 {fmt(W)} {fmt(H)}",
    })
    _sub(root, "rect", {"x": "0", "y": "0", "width": fmt(W), "height": fmt(H), "fill": "#ffffff"})
    frame = _sub(root, "g", {"class": "frame", "fill": "none", "stroke": "#000000",
                             "stroke-width": "0.6"})
    _sub(frame, "rect", {"x": fmt(ax0), "y": fmt(plot_top), "width": fmt(a_w), "height": fmt(plot_bottom - plot_top)})
    _sub(frame, "rect", {"x": fmt(bx0), "y": fmt(plot_top), "width": fmt(b_w), "height": fmt(plot_bottom - plot_top)})

    # ---- panel (a): stacked curves, sticks, cards, names, peak labels
    for idx, s in enumerate(samples):
        i = idx + 1
        color = PALETTE[idx % len(PALETTE)]
        row_bottom = plot_bottom - idx * rh
        row_top = row_bottom - rh
        yb = row_bottom - 19.0
        scale_h = rh - 31.0
        imax = max(s["intensity"])
        pts = []
        for t, v in zip(s["two_theta"], s["intensity"]):
            if alo - 1e-9 <= t <= ahi + 1e-9:
                pts.append((px_a(t), yb - (v / imax) * scale_h))
        g = _sub(root, "g", {"id": f"curve-a{i}"})
        _sub(g, "path", {"d": _path_d(pts), "fill": "none", "stroke": color, "stroke-width": "0.8"})
        right_x, right_y = pts[-1]
        # sticks + card
        if s.get("card"):
            card = s["card"]
            max_i = max(card["intensity"]) if card["intensity"] else 1.0
            gs = _sub(root, "g", {"id": f"sticks-{i}", "stroke": color, "stroke-width": "0.6"})
            for t, di in zip(card["two_theta"], card["intensity"]):
                if alo - 1e-9 <= t <= ahi + 1e-9:
                    x = px_a(t)
                    y_base = row_bottom - 6.0
                    y_top = y_base - (di / max_i) * 11.0
                    _sub(gs, "line", {"x1": fmt(x), "y1": fmt(y_base), "x2": fmt(x), "y2": fmt(y_top)})
            gc = _sub(root, "g", {"id": f"card-{i}"})
            _sub(gc, "text", {"x": fmt(ax1), "y": fmt(row_bottom - 1.0), "font-size": "7",
                              "font-family": "DejaVu Sans, Arial, sans-serif",
                              "text-anchor": "end", "fill": color},
                 text=formula_text(card["name"]))
        # sample name above the curve's right end
        gn = _sub(root, "g", {"id": f"name-{i}"})
        _sub(gn, "text", {"x": fmt(right_x), "y": fmt(right_y - 4.2), "font-size": "7",
                          "font-family": "DejaVu Sans, Arial, sans-serif",
                          "text-anchor": "end", "fill": color}, text=formula_text(s["name"]))
        # peak labels
        for j, pk in enumerate(s["peaks"], start=1):
            if not (alo - 1e-9 <= pk <= ahi + 1e-9):
                continue
            win = [(t, v) for t, v in zip(s["two_theta"], s["intensity"]) if abs(t - pk) <= 0.15]
            if win:
                vmax = max(v for _, v in win)
                y_peak = yb - (vmax / imax) * scale_h
            else:
                y_peak = yb - scale_h * 0.5
            gp = _sub(root, "g", {"id": f"plabel-{i}-{j}"})
            _sub(gp, "text", {"x": fmt(px_a(pk)), "y": fmt(y_peak - 4.2), "font-size": "7",
                              "font-family": "DejaVu Sans, Arial, sans-serif",
                              "text-anchor": "middle", "fill": "#000000"},
                 text=f"{math.floor(pk * 10 + 0.5) / 10:.1f}")

    # ---- panel (b): zoomed overlay curves + legend
    for idx, s in enumerate(samples):
        i = idx + 1
        color = PALETTE[idx % len(PALETTE)]
        imax = max(s["intensity"])
        pts = []
        for t, v in zip(s["two_theta"], s["intensity"]):
            if blo - 1e-9 <= t <= bhi + 1e-9:
                pts.append((px_b(t), plot_bottom - (v / imax) * 0.55 * (plot_bottom - plot_top)))
        g = _sub(root, "g", {"id": f"curve-b{i}"})
        _sub(g, "path", {"d": _path_d(pts), "fill": "none", "stroke": color, "stroke-width": "0.8"})
    for idx, s in enumerate(samples):
        i = idx + 1
        color = PALETTE[idx % len(PALETTE)]
        ly = plot_top + 12.0 + idx * 10.0
        gh = _sub(root, "g", {"id": f"leghandle-{i}"})
        _sub(gh, "line", {"x1": fmt(bx0 + 2.0), "y1": fmt(ly - 2.4),
                           "x2": fmt(bx0 + 12.0), "y2": fmt(ly - 2.4),
                           "stroke": color, "stroke-width": "0.8"})
        gl = _sub(root, "g", {"id": f"legend-{i}"})
        _sub(gl, "text", {"x": fmt(bx0 + 15.0), "y": fmt(ly), "font-size": "7",
                          "font-family": "DejaVu Sans, Arial, sans-serif",
                          "text-anchor": "start", "fill": color}, text=formula_text(s["name"]))

    # ---- ticks and axis labels
    for p, lo, hi, x0, wdt in (("a", alo, ahi, ax0, a_w), ("b", blo, bhi, bx0, b_w)):
        vals, dec = nice_ticks(lo, hi)
        for k, v in enumerate(vals, start=1):
            gt = _sub(root, "g", {"id": f"xtick-{p}{k}"})
            _sub(gt, "text", {"x": fmt(x0 + (v - lo) / (hi - lo) * wdt), "y": fmt(plot_bottom + 10.0),
                              "font-size": "7", "font-family": "DejaVu Sans, Arial, sans-serif",
                              "text-anchor": "middle", "fill": "#000000"},
                 text=f"{v:.{dec}f}")
        gl = _sub(root, "g", {"id": f"xlabel-{p}"})
        _sub(gl, "text", {"x": fmt(x0 + 0.5 * wdt), "y": fmt(plot_bottom + 24.0), "font-size": "7",
                          "font-family": "DejaVu Sans, Arial, sans-serif",
                          "text-anchor": "middle", "fill": "#000000"}, text="2θ (degree)")
    cy = 0.5 * (plot_top + plot_bottom)
    for p, cx in (("a", 12.0), ("b", ax1 + 0.5 * gap)):
        gy = _sub(root, "g", {"id": f"ylabel-{p}", "transform": f"rotate(-90 {fmt(cx)} {fmt(cy)})"})
        _sub(gy, "text", {"x": fmt(cx), "y": fmt(cy), "font-size": "7",
                          "font-family": "DejaVu Sans, Arial, sans-serif",
                          "text-anchor": "middle", "fill": "#000000"}, text="Intensity (a.u.)")
    for p, x in (("a", ax0), ("b", bx0)):
        gp = _sub(root, "g", {"id": f"panel-{p}"})
        _sub(gp, "text", {"x": fmt(x), "y": fmt(plot_top - 7.0), "font-size": "7",
                          "font-family": "DejaVu Sans, Arial, sans-serif",
                          "text-anchor": "start", "fill": "#000000"}, text=f"({p})")
    return root


def serialize_svg(root):
    ET.indent(root, space="  ")
    return "<?xml version='1.0' encoding='utf-8'?>\n" + ET.tostring(root, encoding="unicode") + "\n"


# --------------------------------------------------------------------------
# PNG export helper + faults
# --------------------------------------------------------------------------

SVG2PNG_TOOL = '''#!/usr/bin/env python3
"""Reference SVG -> PNG converter for the synthetic demo package."""
import sys
from pathlib import Path


def main(argv):
    if len(argv) < 2:
        print("usage: python tools/svg2png.py <in.svg> <out.png> [dpi]", file=sys.stderr)
        return 2
    svg, png = argv[0], argv[1]
    dpi = int(float(argv[2])) if len(argv) > 2 else 300
    try:
        import fitz
        doc = fitz.open(svg)
        pix = doc[0].get_pixmap(dpi=dpi)
        pix.save(png)
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"svg2png: pymupdf unavailable: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
'''


def _blank_png(path, width_cm, dpi):
    W = max(1, int(round(width_cm / 2.54 * dpi)))
    H = max(1, int(round(W * 0.75)))
    ppm = int(round(dpi / 0.0254))

    def chunk(typ, body):
        return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF)

    raw = (b"\x00" + b"\xff" * (W * 3)) * H
    data = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    Path(path).write_bytes(data)


def render_package_png(pkg_dir, dpi, width_cm, tool_path):
    svg = pkg_dir / "figure.svg"
    png = pkg_dir / "figure.png"
    try:
        cp = subprocess.run([sys.executable, "-B", str(tool_path), str(svg), str(png), str(dpi)],
                            capture_output=True, timeout=60)
        if cp.returncode == 0 and png.is_file():
            return "tool"
    except Exception:  # noqa: BLE001
        pass
    _blank_png(png, width_cm, dpi)
    return "blank"


def strip_png_dpi(path):
    data = Path(path).read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return
    pos = 8
    out = [b"\x89PNG\r\n\x1a\n"]
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        end = pos + 12 + ln
        if typ != b"pHYs":
            out.append(data[pos:end])
        pos = end
        if typ == b"IEND":
            break
    Path(path).write_bytes(b"".join(out))


def _find(root, eid):
    for el in root.iter():
        if el.get("id") == eid:
            return el
    return None


def _text_el(root, eid):
    g = _find(root, eid)
    if g is None:
        return None
    if g.tag == "text":
        return g
    for d in g.iter():
        if d.tag == "text":
            return d
    return None


def _set_text(root, eid, value):
    t = _text_el(root, eid)
    for c in list(t):
        t.remove(c)
    t.text = value


def _get_text(root, eid):
    t = _text_el(root, eid)
    return "".join(t.itertext())


def apply_faults(root, faults):
    faults = [f for f in faults if f and not f.startswith("png_")]
    for f in faults:
        if f == "plabel_value":
            _set_text(root, "plabel-1-1", "31.5")
        elif f == "plabel_pos":
            t = _text_el(root, "plabel-2-1")
            t.set("x", fmt(float(t.get("x")) + 4.0))
            t.set("y", fmt(float(t.get("y")) + 7.0))
        elif f == "name_text":
            a, b = _get_text(root, "name-1"), _get_text(root, "name-2")
            _set_text(root, "name-1", b)
            _set_text(root, "name-2", a)
        elif f == "name_color":
            _text_el(root, "name-2").set("fill", "#ff7f0e")
        elif f == "name_pos":
            t = _text_el(root, "name-2")
            t.set("x", fmt(float(t.get("x")) - 20.0))
            t.set("y", fmt(float(t.get("y")) - 12.0))
        elif f == "card_text":
            _set_text(root, "card-1", "Co9S8 PDF#99-0110")
        elif f == "card_sub":
            _set_text(root, "card-2", "Co₉S₈ PDF#₉₉-₀₁₀₂")
        elif f == "formula_flat":
            _set_text(root, "name-1", "Co9S8")
        elif f == "legend_text":
            _set_text(root, "legend-2", "Co9S8")
        elif f == "legend_color":
            _text_el(root, "legend-1").set("fill", "#ff7f0e")
        elif f == "leghandle_color":
            sh = _find(root, "leghandle-1").find("line")
            sh.set("stroke", "#ff7f0e")
        elif f == "font_big":
            _text_el(root, "card-1").set("font-size", "10")
        elif f == "font_small":
            _text_el(root, "name-1").set("font-size", "5")
        elif f == "tick_text":
            _set_text(root, "xtick-a3", "55")
        elif f == "tick_pos":
            t = _text_el(root, "xtick-b2")
            t.set("x", fmt(float(t.get("x")) + 4.5))
        elif f == "panel_text":
            _set_text(root, "panel-b", "(a)")
        elif f == "overlap":
            src = _text_el(root, "name-1")
            dst = _text_el(root, "card-2")
            dst.set("x", src.get("x"))
            dst.set("y", src.get("y"))
            dst.set("text-anchor", "end")
        elif f == "offcanvas":
            t = _text_el(root, "name-3")
            root_w = float(root.get("viewBox").split()[2])
            t.set("x", fmt(root_w + 6.0))
        elif f == "sticks_color":
            for ln in _find(root, "sticks-1").iter():
                if ln.tag == "line":
                    ln.set("stroke", "#ff7f0e")
            _find(root, "sticks-1").set("stroke", "#ff7f0e")
        elif f == "sticks_pos":
            ln = next(el for el in _find(root, "sticks-2").iter() if el.tag == "line")
            ln.set("x1", fmt(float(ln.get("x1")) + 3.0))
            ln.set("x2", fmt(float(ln.get("x2")) + 3.0))
        elif f == "curve_b_color":
            sh = _find(root, "curve-b2").find("path")
            sh.set("stroke", "#ff7f0e")
        else:
            raise ValueError(f"unknown fault: {f}")


def build_package(out_dir, scenario="single3", faults=(), png_dpi=300):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sc = SCENARIOS[scenario]
    data = build_data(sc)
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    root = build_svg(data, sc)
    apply_faults(root, list(faults))
    (out / "figure.svg").write_text(serialize_svg(root), encoding="utf-8", newline="\n")
    tool = out / "tools" / "svg2png.py"
    tool.parent.mkdir(parents=True, exist_ok=True)
    tool.write_text(SVG2PNG_TOOL, encoding="utf-8", newline="\n")
    dpi = 150 if "png_lowres" in faults else png_dpi
    render_package_png(out, dpi, sc["width_cm"], tool)
    if "png_meta" in faults:
        strip_png_dpi(out / "figure.png")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Synthetic XRD figure-package generator (fictional data).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    b = sub.add_parser("build")
    b.add_argument("out_dir")
    b.add_argument("--scenario", default="single3", choices=sorted(SCENARIOS))
    b.add_argument("--faults", default="")
    b.add_argument("--png-dpi", type=int, default=300)
    args = ap.parse_args(argv)
    if args.cmd == "list":
        print(json.dumps({"scenarios": sorted(SCENARIOS), "faults": sorted(FAULT_SPECS),
                          "mixed": MIXED_FAULTS}, ensure_ascii=False, indent=1))
        return 0
    faults = [f.strip() for f in args.faults.split(",") if f.strip()]
    if "mixed" in faults:
        faults = [f for f in faults if f != "mixed"] + list(MIXED_FAULTS)
    out = build_package(args.out_dir, args.scenario, faults, args.png_dpi)
    print(json.dumps({"package": str(out), "scenario": args.scenario, "faults": faults}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
