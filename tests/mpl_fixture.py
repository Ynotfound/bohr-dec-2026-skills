#!/usr/bin/env python3
"""Synthetic matplotlib-style SVG fixture (fictional data, self-test only)."""
from __future__ import annotations
import json, math, struct, zlib
from pathlib import Path

SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd"]
NAMES = {
    "single": ["Vac", "Co9S8", "Co9S8-Ar"],
    "double": ["Vac", "Co9S8", "Co9S8-Ar", "CoO"],
}
CARDS = {
    "single": ["In2O3 PDF#71-2194", "Co9S8 PDF#65-6801", "CoS2 PDF#99-0102"],
    "double": ["In2O3 PDF#71-2194", "Co9S8 PDF#65-6801", "CoS2 PDF#99-0102", "CoO PDF#74-2392"],
}
PEAKS = {
    "single": [[30.52, 35.47, 50.12, 60.03], [30.52, 43.20, 51.06, 62.40], [28.90, 37.80, 47.30, 56.60]],
    "double": [[30.52, 35.47, 50.12, 60.03], [30.52, 43.20, 51.06, 62.40],
               [28.90, 37.80, 47.30, 56.60], [31.20, 36.50, 42.40, 61.52]],
}
CARD_PEAKS = {
    "single": [[21.50, 30.58, 35.47, 51.04, 60.68], [30.52, 43.18, 51.06, 62.36],
               [28.92, 37.78, 47.32, 56.62]],
    "double": [[21.50, 30.58, 35.47, 51.04, 60.68], [30.52, 43.18, 51.06, 62.36],
               [28.92, 37.78, 47.32, 56.62], [31.18, 36.48, 42.38, 61.50]],
}
CARD_INT = {
    "single": [[12, 100, 28, 42, 18], [25, 60, 100, 35], [15, 45, 100, 30]],
    "double": [[12, 100, 28, 42, 18], [25, 60, 100, 35], [15, 45, 100, 30], [18, 55, 100, 32]],
}
LAYOUT = {
    "single": {
        "W": 235.275591, "H": 205.0, "width_cm": 8.3, "column": "single",
        "a": (38.820472, 10.25, 224.688189, 90.2),
        "b": (38.820472, 114.8, 224.688189, 176.3),
        "panel_a": (2.823307, 9.15375), "panel_b": (2.823307, 101.40375),
        "base_a": [59.45, 43.12, 26.89], "base_b": [161.98, 154.42, 146.86],
        "amp_a": 8.5, "amp_b": 4.2,
        "card_y0": 83.683699, "card_step": 7.5188085, "legend_y0": 125.718906,
    },
    "double": {
        "W": 484.724409, "H": 260.0, "width_cm": 17.1, "column": "double",
        "a": (79.979528, 13.0, 462.911811, 114.4),
        "b": (79.979528, 145.6, 462.911811, 223.6),
        "panel_a": (5.816693, 9.97875), "panel_b": (5.816693, 126.97875),
        "base_a": [76.60, 60.80, 45.01, 29.19], "base_b": [208.38, 202.02, 195.64, 189.26],
        "amp_a": 8.5, "amp_b": 4.0,
        "card_y0": 108.070108, "card_step": 7.912365, "legend_y0": 156.518906,
    },
}


def sub_text(s):
    if " PDF#" in s:
        a, b = s.split(" ", 1)
        return a.translate(SUB) + " " + b
    return s.translate(SUB)


def _f(v):
    return f"{v:.6f}"


def _profile(theta, peaks, sigma=0.30):
    if not peaks:
        return 0.0
    return max(math.exp(-0.5 * ((theta - p) / sigma) ** 2) for p in peaks)


def _grid(peaks_all):
    vals = {round(20.0 + 0.25 * k, 4) for k in range(201)}
    vals.update(round(p, 4) for p in peaks_all)
    vals.update((28.5, 32.5))
    return sorted(vals)


def _map_x(lay, panel, theta, xr):
    x0, yt, x1, yb = lay[panel]
    A = (x1 - x0) / (xr[1] - xr[0])
    return A * theta + (x0 - A * xr[0])


def _path(points):
    chunks = [f"M {_f(points[0][0])} {_f(points[0][1])} \n"]
    for x, y in points[1:]:
        chunks.append(f"L {_f(x)} {_f(y)} \n")
    return "".join(chunks)


def _blank_png(path, width_cm, height_ratio, dpi=300, phys=True):
    W = max(1, int(round(width_cm / 2.54 * dpi)))
    H = max(1, int(round(W * height_ratio)))
    ppm = int(round(dpi / 0.0254))
    def chunk(typ, body):
        return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF)
    raw = (b"\x00" + b"\xff" * (W * 3)) * H
    parts = [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))]
    if phys:
        parts.append(chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)))
    parts += [chunk(b"IDAT", zlib.compress(raw, 6)), chunk(b"IEND", b"")]
    Path(path).write_bytes(b"".join(parts))


def build_data(scen, theta, lay):
    xr_a, xr_b = [20, 70], [28.5, 32.5]
    samples = []
    for i, name in enumerate(NAMES[scen]):
        prof = [_profile(t, PEAKS[scen][i]) for t in theta]
        samples.append({
            "name": name,
            "two_theta": theta,
            "intensity": [round(v, 5) for v in prof],
            "peaks": PEAKS[scen][i],
            "card": {"name": CARDS[scen][i], "two_theta": CARD_PEAKS[scen][i],
                     "intensity": [float(v) for v in CARD_INT[scen][i]]},
        })
    return {"column": lay["column"], "width_cm": lay["width_cm"],
            "panels": {"a": {"x_range": xr_a}, "b": {"x_range": xr_b}},
            "samples": samples}


def build_svg(scen, lay, theta):
    W, H = lay["W"], lay["H"]
    x0a, yta, x1a, yba = lay["a"]
    x0b, ytb, x1b, ybb = lay["b"]
    xr_a, xr_b = [20, 70], [28.5, 32.5]
    n = len(NAMES[scen])
    out = ['<?xml version="1.0" encoding="utf-8" standalone="no"?>\n',
           f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           f'width="{_f(W)}pt" height="{_f(H)}pt" viewBox="0 0 {_f(W)} {_f(H)}" version="1.1">\n',
           ' <defs>\n',
           f'  <clipPath id="clipA"><rect x="{_f(x0a)}" y="{_f(yta)}" width="{_f(x1a - x0a)}" height="{_f(yba - yta)}"/></clipPath>\n',
           f'  <clipPath id="clipB"><rect x="{_f(x0b)}" y="{_f(ytb)}" width="{_f(x1b - x0b)}" height="{_f(ybb - ytb)}"/></clipPath>\n',
           ' </defs>\n']
    def text_g(gid, txt, x, y, anchor, color=None, fs=7, extra=""):
        fill = f"fill: {color}" if color else ""
        style = f"font-size: {fs}px; font-family: 'DejaVu Sans'; text-anchor: {anchor}"
        if fill:
            style += f"; {fill}"
        angle = extra if extra else "-0 "
        out.append(f'<g id="{gid}"><text style="{style}" x="{_f(x)}" y="{_f(y)}" '
                   f'transform="rotate({angle}{_f(x)} {_f(y)})">{txt}</text></g>\n')
    # ticks and axis labels
    yta_tick = yba + 12.318906
    ytb_tick = ybb + 12.318906
    for val in [20, 30, 40, 50, 60, 70]:
        x = _map_x(lay, "a", val, xr_a)
        text_g(f"xtick-a{[20,30,40,50,60,70].index(val)+1}", f"{val}", x, yta_tick, "middle")
    for val in [29, 30, 31, 32]:
        x = _map_x(lay, "b", val, xr_b)
        text_g(f"xtick-b{val-28}", f"{val}", x, ytb_tick, "middle")
    cx = 0.5 * (x0a + x1a)
    text_g("xlabel-a", "2θ (deg)", cx, yba + 23.148281, "middle")
    text_g("xlabel-b", "2θ (deg)", cx, ybb + 23.148281, "middle")
    text_g("ylabel-a", "Intensity (a.u.)", x0a - 5.456, 0.5 * (yta + yba), "middle", extra="-90 ")
    text_g("ylabel-b", "Intensity (a.u.)", x0b - 5.456, 0.5 * (ytb + ybb), "middle", extra="-90 ")
    # curves, names, plabels, sticks, cards
    for i in range(n):
        color = PALETTE[i]
        peaks = PEAKS[scen][i]
        base_a = lay["base_a"][i]
        pts_a = [(_map_x(lay, "a", t, xr_a), base_a - lay["amp_a"] * _profile(t, peaks)) for t in theta]
        out.append(f'<g id="curve-a{i+1}"><path d="{_path(pts_a)}" clip-path="url(#clipA)" '
                   f'style="fill: none; stroke: {color}; stroke-linecap: square"/></g>\n')
        base_b = lay["base_b"][i]
        sub_b = [t for t in theta if 28.5 - 1e-9 <= t <= 32.5 + 1e-9]
        pts_b = [(_map_x(lay, "b", t, xr_b), base_b - lay["amp_b"] * _profile(t, peaks)) for t in sub_b]
        out.append(f'<g id="curve-b{i+1}"><path d="{_path(pts_b)}" clip-path="url(#clipB)" '
                   f'style="fill: none; stroke: {color}; stroke-linecap: square"/></g>\n')
        # sticks
        out.append(f'<g id="sticks-{i+1}">\n')
        base_y = yba - 1.0
        imax = max(CARD_INT[scen][i])
        for t, inten in zip(CARD_PEAKS[scen][i], CARD_INT[scen][i]):
            x = _map_x(lay, "a", t, xr_a)
            top = base_y - inten / imax * 2.8
            out.append(f'<path d="M {_f(x)} {_f(base_y)} \nL {_f(x)} {_f(top)} \n" clip-path="url(#clipA)" '
                       f'style="fill: none; stroke: {color}; stroke-width: 0.8"/>\n')
        out.append('</g>\n')
        # name
        end_y = base_a - lay["amp_a"] * _profile(70.0, peaks)
        text_g(f"name-{i+1}", sub_text(NAMES[scen][i]), x1a, end_y - 2.05, "end", color)
        # plabels
        for j, p in enumerate(peaks, 1):
            px = _map_x(lay, "a", p, xr_a)
            top = base_a - lay["amp_a"]
            text_g(f"plabel-{i+1}-{j}", f"{p:.1f}", px, top - 2.05, "middle", color)
        # card
        cy = lay["card_y0"] - i * lay["card_step"]
        text_g(f"card-{i+1}", sub_text(CARDS[scen][i]), x1a, cy, "end", color)
        # legend text + handle
        ly = lay["legend_y0"] + i * 8.524688
        lx = x1b - 34.862
        text_g(f"legend-{i+1}", sub_text(NAMES[scen][i]), lx, ly, "start", color)
        hy = ly - 2.45
        hx0, hx1, hx2 = x1b - 48.862, x1b - 43.612, x1b - 38.362
        out.append(f'<g id="leghandle-{i+1}"><path d="M {_f(hx0)} {_f(hy)} \nL {_f(hx1)} {_f(hy)} \n'
                   f'L {_f(hx2)} {_f(hy)} \n" style="fill: none; stroke: {color}; stroke-linecap: square"/></g>\n')
    text_g("panel-a", "(a)", lay["panel_a"][0], lay["panel_a"][1], "start", None, fs=8)
    text_g("panel-b", "(b)", lay["panel_b"][0], lay["panel_b"][1], "start", None, fs=8)
    out.append('</svg>\n')
    return "".join(out)


def build_package(pkg, scen="single"):
    pkg = Path(pkg)
    pkg.mkdir(parents=True, exist_ok=True)
    lay = LAYOUT[scen]
    peaks_all = [p for s in PEAKS[scen] for p in s]
    theta = _grid(peaks_all)
    data = build_data(scen, theta, lay)
    (pkg / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (pkg / "figure.svg").write_text(build_svg(scen, lay, theta), encoding="utf-8", newline="\n")
    _blank_png(pkg / "figure.png", lay["width_cm"], lay["H"] / lay["W"])
    return pkg


if __name__ == "__main__":
    import sys
    build_package(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "single")
