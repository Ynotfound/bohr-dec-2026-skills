"""Synthetic multi-panel figures with pixel-exact ground truth (stdlib only).

Used by demo3 and the test-suite to verify the whole pipeline
(image -> digitize_panel -> sheet -> read_sheet -> audit_result) against known
values. The figures imitate journal layouts: coloured line chart, bars with
error caps, a marker scatter and a heatmap with a gradient colorbar.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from figdecode import write_rgb_png
from figio import FigError, write_json

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
BLUE = (20, 40, 200)
RED = (200, 40, 40)
GREEN = (20, 150, 60)
BAR_FILL = (60, 90, 160)


class Canvas:
    """Minimal RGB raster canvas with integer-pixel drawing primitives."""

    def __init__(self, w, h, bg=WHITE):
        self.w, self.h = w, h
        self.bg = tuple(bg)
        self.rows = [bytearray(bytes(self.bg) * w) for _ in range(h)]

    def put(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.rows[y][3 * x:3 * x + 3] = bytes(rgb)

    def rgb_at(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h:
            r = self.rows[y]
            return (r[3 * x], r[3 * x + 1], r[3 * x + 2])
        return self.bg

    def hline(self, x0, x1, y, rgb, t=1):
        for yy in range(y, y + t):
            for x in range(min(x0, x1), max(x0, x1) + 1):
                self.put(x, yy, rgb)

    def vline(self, x, y0, y1, rgb, t=1):
        for xx in range(x, x + t):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                self.put(xx, y, rgb)

    def box(self, left, right, top, bottom, rgb, t=1):
        self.hline(left, right, top, rgb, t)
        self.hline(left, right, bottom - t + 1, rgb, t)
        self.vline(left, top, bottom, rgb, t)
        self.vline(right - t + 1, top, bottom, rgb, t)

    def fill(self, x0, y0, x1, y1, rgb):
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for x in range(min(x0, x1), max(x0, x1) + 1):
                self.put(x, y, rgb)

    def polyline(self, pts, rgb, thick=2):
        """Connect float (x, y) points with horizontal runs at each integer column."""
        by_col = {}
        for (x, y) in pts:
            by_col.setdefault(int(round(x)), []).append(y)
        prev = None
        for x in sorted(by_col):
            y = sum(by_col[x]) / len(by_col[x])
            if prev is not None and x - prev[0] <= 2:
                ya, yb = sorted((prev[1], y))
                steps = max(1, int(round(yb - ya)))
                for k in range(steps + 1):
                    col_x = prev[0] + int(round((x - prev[0]) * (k / float(steps) if steps else 0)))
                    yy = ya + (yb - ya) * (k / float(steps) if steps else 0)
                    for dx in range(thick):
                        self.put(col_x + dx, int(round(yy)), rgb)
            for dx in range(thick):
                self.put(x + dx, int(round(y)), rgb)
            prev = (x, y)

    def img(self, source="synthetic", fmt="rgb"):
        return {"width": self.w, "height": self.h, "rows": [bytes(r) for r in self.rows],
                "source": source, "format": fmt}


def _panel_frame(c, left, right, top, bottom):
    c.box(left, right, top, bottom, BLACK, 1)


def _ticks_x(c, px_list, y_spine, length=6, rgb=BLACK):
    for px in px_list:
        c.vline(px, y_spine, y_spine + length, rgb)


def _ticks_y(c, py_list, x_spine, length=6, rgb=BLACK):
    for py in py_list:
        c.hline(x_spine - length, x_spine, py, rgb)


def _pearson(pts):
    n = len(pts)
    sx = sum(p[0] for p in pts)
    sy = sum(p[1] for p in pts)
    sxx = sum(p[0] * p[0] for p in pts)
    syy = sum(p[1] * p[1] for p in pts)
    sxy = sum(p[0] * p[1] for p in pts)
    den = ((n * sxx - sx * sx) * (n * syy - sy * sy)) ** 0.5
    if den == 0:
        return None
    num = n * sxy - sx * sy
    r = num / den
    slope = num / (n * sxx - sx * sx) if (n * sxx - sx * sx) != 0 else None
    intercept = (sy - slope * sx) / n if slope is not None else None
    return r, slope, intercept


LINE_RECT = {"left": 60, "right": 290, "top": 40, "bottom": 200}
BAR_RECT = {"left": 350, "right": 590, "top": 40, "bottom": 200}
SCAT_RECT = {"left": 60, "right": 290, "top": 260, "bottom": 420}
HEAT_RECT = {"left": 360, "right": 480, "top": 270, "bottom": 390}
CB_RECT = {"left": 500, "right": 520, "top": 270, "bottom": 390}

LINE_XT = {"px": [70, 120, 170, 220, 270], "labels": ["0", "1", "2", "3", "4"]}
LINE_YT = {"px": [200, 160, 120, 80, 40], "labels": ["0", "10", "20", "30", "40"]}
BAR_XT = {"px": [390, 470, 550], "labels": ["ctrl", "drugA", "drugB"]}
BAR_YT = {"px": [200, 160, 120, 80, 40], "labels": ["0", "10", "20", "30", "40"]}
SCAT_XT = {"px": [70, 120, 170, 220, 270], "labels": ["0", "0.5", "1", "1.5", "2"]}
SCAT_YT = {"px": [420, 380, 340, 300, 260], "labels": ["0", "5", "10", "15", "20"]}
CB_TICKS = {"px": [390, 330, 270], "labels": ["0", "5", "10"]}

LINE_A = {"name": "A", "color": "#1428c8", "slope": 6.0, "intercept": 5.0}
LINE_B = {"name": "B", "color": "#c82828", "slope": -5.0, "intercept": 32.0}
BAR_VALUES = [{"name": "ctrl", "value": 12.0, "err": 2.0},
              {"name": "drugA", "value": 24.0, "err": 3.0},
              {"name": "drugB", "value": 18.0, "err": 1.5}]
SCATTER_POINTS = [(0.2, 3.0), (0.45, 6.0), (0.7, 7.5), (0.9, 10.5),
                  (1.1, 11.0), (1.35, 14.0), (1.6, 15.5), (1.85, 18.0)]
HEAT_VALUES = [[2.5, 7.5, 5.0], [9.0, 1.0, 6.0]]
HEAT_ROWS = ["R1", "R2"]
HEAT_COLS = ["C1", "C2", "C3"]


def heat_rgb(value):
    """Blue (0) -> red (10) gradient shared by heatmap cells and the colorbar."""
    t = max(0.0, min(1.0, value / 10.0))
    return (int(round(255 * t)), 40, int(round(255 * (1 - t))))


def build_multipanel():
    """Draw the 640x480 four-panel figure; returns (image_dict, truth_dict)."""
    c = Canvas(640, 480)
    # panel 1: two coloured lines
    lr = LINE_RECT
    _panel_frame(c, lr["left"], lr["right"], lr["top"], lr["bottom"])
    _ticks_x(c, LINE_XT["px"], lr["bottom"])
    _ticks_y(c, LINE_YT["px"], lr["left"])
    for spec in (LINE_A, LINE_B):
        pts = []
        for px in range(75, 271):
            xv = (px - 70) / 50.0
            v = spec["intercept"] + spec["slope"] * xv
            pts.append((px, 200 - 4.0 * v))
        c.polyline(pts, BLUE if spec["name"] == "A" else RED, thick=2)
    # panel 2: bars with symmetric error caps
    br = BAR_RECT
    _panel_frame(c, br["left"], br["right"], br["top"], br["bottom"])
    _ticks_x(c, BAR_XT["px"], br["bottom"])
    _ticks_y(c, BAR_YT["px"], br["left"])
    for spec, cx in zip(BAR_VALUES, BAR_XT["px"]):
        top_y = 200 - int(round(4.0 * spec["value"]))
        c.fill(cx - 15, top_y, cx + 14, 199, BAR_FILL)
        e_px = int(round(4.0 * spec["err"]))
        c.vline(cx - 1, top_y - e_px, top_y + e_px, BLACK, t=3)
        c.hline(cx - 7, cx + 7, top_y - e_px, BLACK, 1)
        c.hline(cx - 7, cx + 7, top_y + e_px, BLACK, 1)
    # panel 3: scatter markers
    sr = SCAT_RECT
    _panel_frame(c, sr["left"], sr["right"], sr["top"], sr["bottom"])
    _ticks_x(c, SCAT_XT["px"], sr["bottom"])
    _ticks_y(c, SCAT_YT["px"], sr["left"])
    for (xv, yv) in SCATTER_POINTS:
        px = int(round(70 + 100.0 * xv))
        py = int(round(420 - 8.0 * yv))
        c.fill(px - 2, py - 2, px + 2, py + 2, GREEN)
    # panel 4: 2x3 heatmap with a gradient colorbar
    hr = HEAT_RECT
    _panel_frame(c, hr["left"], hr["right"], hr["top"], hr["bottom"])
    x_edges = [361, 401, 441, 480]
    y_edges = [271, 330, 390]
    for i in range(2):
        for j in range(3):
            rgb = heat_rgb(HEAT_VALUES[i][j])
            c.fill(x_edges[j], y_edges[i], x_edges[j + 1] - 1, y_edges[i + 1] - 1, rgb)
    cb = CB_RECT
    for y in range(cb["top"], cb["bottom"] + 1):
        t = (cb["bottom"] - y) / float(cb["bottom"] - cb["top"])
        c.hline(cb["left"], cb["right"], y, heat_rgb(10.0 * t), 1)
    for y in CB_TICKS["px"]:
        c.hline(cb["right"] + 1, cb["right"] + 6, y, BLACK, 1)
    r, slope, intercept = _pearson(SCATTER_POINTS)
    truth = {
        "size": [640, 480],
        "panels": {
            "1": {"kind": "line", "rect": lr, "xticks": LINE_XT, "yticks": LINE_YT,
                  "xunit": "s", "yunit": "mV", "xlabel": "time", "ylabel": "signal",
                  "series": {"A": {"color": LINE_A["color"], "slope": LINE_A["slope"], "intercept": LINE_A["intercept"]},
                             "B": {"color": LINE_B["color"], "slope": LINE_B["slope"], "intercept": LINE_B["intercept"]}}},
            "2": {"kind": "bar", "rect": br, "xticks": BAR_XT, "yticks": BAR_YT,
                  "xunit": "1", "yunit": "mV", "xlabel": "group", "ylabel": "signal",
                  "bars": BAR_VALUES},
            "3": {"kind": "scatter", "rect": sr, "xticks": SCAT_XT, "yticks": SCAT_YT,
                  "xunit": "mM", "yunit": "uM", "xlabel": "dose", "ylabel": "uptake",
                  "points": SCATTER_POINTS, "pearson_r": r, "slope": slope, "intercept": intercept},
            "4": {"kind": "heatmap", "rect": hr, "colorbar": cb, "nrows": 2, "ncols": 3,
                  "row_labels": HEAT_ROWS, "col_labels": HEAT_COLS, "values": HEAT_VALUES,
                  "ticks": CB_TICKS, "cbunit": "a.u.", "cblabel": "score"},
        },
    }
    return c.img(source="figsynth:multipanel"), truth
SCALE_SIZE = [240, 140]
SCALE_BG = (40, 40, 40)
SCALE_BAR = {"left": 40, "top": 95, "right": 119, "bottom": 100, "color": (245, 245, 245),
             "label": "10 um", "value": 10.0, "unit": "um"}
SCALE_OBJ = {"left": 150, "top": 40, "right": 189, "bottom": 79, "color": (125, 125, 125),
             "px": 40, "item": "cell"}
TABLE_ROWS = [["group", "mean_sd", "n"],
              ["ctrl", "12.0 \u00b1 2.0 mV", "5"],
              ["drugA", "24.0 \u00b1 3.0 mV", "5"],
              ["drugB", "18.0 \u00b1 1.5 mV", "5"]]


def build_scalebar():
    """Dark-field micrograph stand-in with one white scale bar and one object."""
    c = Canvas(SCALE_SIZE[0], SCALE_SIZE[1], bg=SCALE_BG)
    o = SCALE_OBJ
    c.fill(o["left"], o["top"], o["right"], o["bottom"], o["color"])
    b = SCALE_BAR
    c.fill(b["left"], b["top"], b["right"], b["bottom"], b["color"])
    bar_px = b["right"] - b["left"] + 1
    unit_per_px = b["value"] / float(bar_px)
    truth = {
        "size": list(SCALE_SIZE),
        "scale_bar": {"rect": {"left": b["left"], "right": b["right"], "top": b["top"], "bottom": b["bottom"]},
                      "px": bar_px, "value": b["value"], "unit": b["unit"], "label": b["label"]},
        "measurement": {"item": o["item"], "px": o["px"], "value": round(o["px"] * unit_per_px, 6),
                        "unit": b["unit"], "unit_per_px": unit_per_px},
    }
    return c.img(source="figsynth:scalebar"), truth


def write_demo_figure(outdir):
    """Write demo_figure.png, scale_panel.png, table_demo.csv and truth.json."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    multi, truth_multi = build_multipanel()
    scale, truth_scale = build_scalebar()
    fig_path = out / "demo_figure.png"
    scale_path = out / "scale_panel.png"
    write_rgb_png(str(fig_path), multi["width"], multi["height"], multi["rows"])
    write_rgb_png(str(scale_path), scale["width"], scale["height"], scale["rows"])
    table_path = out / "table_demo.csv"
    table_path.write_text("\n".join(",".join(r) for r in TABLE_ROWS) + "\n", encoding="utf-8")
    truth = {"multipanel": truth_multi, "scale": truth_scale,
             "table": {"name": "table_demo", "rows": TABLE_ROWS}}
    truth_path = out / "truth.json"
    write_json(str(truth_path), truth)
    return {"figure": str(fig_path), "scale_panel": str(scale_path),
            "table": str(table_path), "truth": str(truth_path)}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: figsynth.py <outdir>")
        return 2
    try:
        paths = write_demo_figure(argv[0])
    except (FigError, OSError) as exc:
        print("error: %s" % exc)
        return 2
    for key in ("figure", "scale_panel", "table", "truth"):
        print("%s: %s" % (key, paths[key]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
