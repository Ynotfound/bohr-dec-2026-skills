"""Matplotlib renderer for figure.svg and figure.png (called by make_plot.py).

Requires matplotlib (and numpy, installed with matplotlib). All statistical
values arrive precomputed from plot_core.compute(); this module only places
artists deterministically and attaches the required gid prefixes:
pts (one per biological unit), mean (one per non-empty group), err (one per
group with n >= 2) and pair (one per unit when paired=true).

Rendering is self-checking: y ticks are explicit plain-number values (so even
a narrow log axis shows readable ticks), the left margin is derived from the
widest y tick label, and the real text bounding boxes produced by the Agg
renderer are measured. Long x tick labels are shrunk to 6 pt and then rotated
in fixed steps until no text overlaps or leaves the canvas; the figure height
grows up to 8 cm only when rotated labels need the room. Mean diamonds are
drawn below the individual points so an individual sitting on the group centre
can never be hidden. Every layout decision is deterministic (fixed candidates,
no randomness, fixed SVG hash salt, no timestamps).
"""
from __future__ import annotations

import math
from pathlib import Path

BASE_HEIGHT_CM = 6.0
MAX_HEIGHT_CM = 8.0
MIN_FONT = 6.0
MAX_FONT = 8.0
PALETTE = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#937860", "#DA8BC3", "#64B5CD"]
ROTATIONS = (0.0, 35.0, 55.0, 75.0, 90.0)


def _fmt_tick(value, _pos=None):
    if value == 0:
        return "0"
    return "%.6g" % value


def _escape_text(text):
    return str(text).replace("$", r"\$")


def _linear_ticks(ylo, yhi):
    """Deterministic plain-number ticks on a linear axis (pure standard library)."""
    lo, hi = float(ylo), float(yhi)
    if not (hi > lo):
        return [lo]
    span = hi - lo
    mag = 10.0 ** math.floor(math.log10(span / 5.0))
    fallback = None
    for mult in (1.0, 2.0, 2.5, 5.0, 10.0, 20.0):
        step = mult * mag
        value = math.ceil((lo - 1e-9 * span) / step) * step
        ticks = []
        while value <= hi + 1e-9 * span and len(ticks) < 12:
            ticks.append(value)
            value += step
        if 3 <= len(ticks) <= 6:
            return ticks
        if fallback is None or (len(fallback) < 2 and len(ticks) >= 2):
            fallback = ticks
    if fallback and len(fallback) >= 2:
        return fallback
    return [lo, hi]


def _log_ticks(ylo, yhi):
    """Deterministic plain-number ticks on a log axis covering [ylo, yhi]."""
    lo, hi = float(ylo), float(yhi)
    if not (lo > 0 and hi > lo):
        return [lo if lo > 0 else 1.0]
    llo, lhi = math.log10(lo), math.log10(hi)
    span = lhi - llo
    k0, k1 = int(math.floor(llo)) - 1, int(math.ceil(lhi)) + 1

    def inside(values):
        tol = 1e-9
        return sorted({v for v in values if lo * (1 - tol) <= v <= hi * (1 + tol)})

    if span >= 2.4:
        ticks = inside(10.0 ** k for k in range(k0, k1 + 1))
        if len(ticks) > 8:
            ticks = ticks[::int(math.ceil(len(ticks) / 8.0))]
    else:
        ticks = inside(m * 10.0 ** k for k in range(k0, k1 + 1) for m in (1.0, 2.0, 5.0))
        if len(ticks) > 7:
            preferred = inside(m * 10.0 ** k for k in range(k0, k1 + 1) for m in (1.0, 5.0))
            if len(preferred) >= 3:
                ticks = preferred
        if len(ticks) < 3:
            dense = inside(m * 10.0 ** k for k in range(k0, k1 + 1)
                           for m in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0))
            if len(dense) > 7:
                dense = dense[::int(math.ceil(len(dense) / 7.0))]
            if len(dense) > len(ticks):
                ticks = dense
    if len(ticks) < 2:
        ticks = sorted({lo * (hi / lo) ** (i / 3.0) for i in range(4)})
    return ticks


def _offsets(n):
    """Deterministic horizontal offsets in data units for n points in a group."""
    if n <= 1:
        return [0.0]
    spread = min(0.60, 0.10 * (n - 1))
    return [(-0.5 + k / (n - 1)) * spread for k in range(n)]


def _point_size(n):
    if n <= 7:
        return 3.4
    if n <= 10:
        return 2.7
    return 2.2


def _build(params, stats, width_cm):
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MplPath
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

    d = stats["design"]
    groups = stats["groups"]
    n_groups = len(groups)
    log_mode = d["scale"] == "log"
    base_fs = params["base_fs"]
    xtick_fs = params["xtick_fs"]
    rot = params["rotation"]
    height_cm = params["height_cm"]
    width_pt = width_cm / 2.54 * 72.0

    ys = []
    for g in groups:
        for p in g["points"]:
            ys.append(p["value"])
        if g["mean"] is not None:
            ys.append(g["mean"])
        if g["display_low"] is not None and g["display_high"] is not None:
            ys.append(g["display_low"])
            ys.append(g["display_high"])
    if not ys:
        ys = [1.0]
    lo, hi = min(ys), max(ys)

    if log_mode:
        positive = [v for v in ys if v > 0]
        llo = math.log10(min(positive)) if positive else 0.0
        lhi = math.log10(max(positive)) if positive else 1.0
        lspan = lhi - llo
        if lspan <= 0:
            lspan = 0.3
        ylo = 10.0 ** max(-300.0, llo - 0.08 * lspan)
        yhi = 10.0 ** min(300.0, lhi + 0.24 * lspan)
        ticks = _log_ticks(ylo, yhi)
    else:
        span = hi - lo
        if span <= 0:
            span = max(abs(hi) * 0.2, 1.0)
        ylo = lo - 0.08 * span
        yhi = hi + 0.24 * span
        ticks = _linear_ticks(ylo, yhi)

    tick_labels = [_fmt_tick(t) for t in ticks]
    ytick_len = max((len(s) for s in tick_labels), default=1)
    left_auto = (ytick_len * 0.62 * base_fs + base_fs + 12.0) / width_pt
    left = params["left"] if params["left"] is not None else left_auto
    left = min(0.52, max(0.22, left))
    right = 0.975
    top = params["top"]
    bottom = params["bottom"]

    fig, ax = plt.subplots(figsize=(width_cm / 2.54, height_cm / 2.54))
    fig.subplots_adjust(left=left, right=right, bottom=bottom, top=top)

    ax.set_yscale("log" if log_mode else "linear")
    ax.set_ylim(ylo, yhi)
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_major_formatter(FuncFormatter(_fmt_tick))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis="y", which="major", labelsize=base_fs)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_ylabel(_escape_text(d["y_label"]), fontsize=base_fs, labelpad=3.0)

    labels = [_escape_text(g["group"]) for g in groups]
    max_len = max((len(s) for s in labels), default=1)
    axis_w_cm = max(0.5, width_cm * (right - left))
    span0 = max(n_groups - 1, 0) + 1.1
    units_per_cm = span0 / axis_w_cm
    char_pt = 0.62 * xtick_fs
    if rot == 0.0:
        def half_units(text):
            return (len(text) * char_pt / 2.0) / 72.0 * 2.54 * units_per_cm * 1.12 + 0.04
        a = max(0.55, half_units(labels[0]))
        b = max(0.55, half_units(labels[-1]))
    else:
        rad = math.radians(rot)
        left_ext = len(labels[0]) * char_pt * abs(math.cos(rad)) + xtick_fs * abs(math.sin(rad))
        right_ext = xtick_fs * abs(math.sin(rad)) + 1.2
        a = max(0.45, left_ext / 72.0 * 2.54 * units_per_cm + 0.06)
        b = max(0.45, right_ext / 72.0 * 2.54 * units_per_cm + 0.06)
    a += params["extra_a"]
    b += params["extra_b"]
    if n_groups >= 1:
        ax.set_xlim(-a, (n_groups - 1) + b)
    ax.set_xticks(list(range(n_groups)))
    if rot == 0.0:
        ax.set_xticklabels(labels, fontsize=xtick_fs)
    else:
        ax.set_xticklabels(labels, fontsize=xtick_fs, rotation=rot, ha="right", rotation_mode="anchor")

    jitter = {}
    if d["paired"]:
        units0 = list(groups[0]["units"]) if groups else []
        for off, unit in zip(_offsets(len(units0)), units0):
            jitter[unit] = off
    else:
        for g in groups:
            for off, unit in zip(_offsets(g["n"]), g["units"]):
                jitter[(g["group"], unit)] = off

    if d["paired"] and n_groups >= 2 and groups:
        for rank, unit in enumerate(groups[0]["units"]):
            xs, line_ys = [], []
            for gidx, g in enumerate(groups):
                for p in g["points"]:
                    if p["unit"] == unit:
                        xs.append(gidx + jitter.get(unit, 0.0))
                        line_ys.append(p["value"])
                        break
            if len(xs) >= 2:
                ax.plot(xs, line_ys, color="#9AA4B1", linewidth=0.6, solid_capstyle="round",
                        zorder=1, gid="pair-%d" % (rank + 1))

    for gidx, g in enumerate(groups):
        color = PALETTE[gidx % len(PALETTE)]
        if g["err"] is not None and g["display_low"] is not None:
            x = float(gidx)
            lo_d, hi_d = g["display_low"], g["display_high"]
            cap = 0.07
            verts = [(x, lo_d), (x, hi_d), (x - cap, hi_d), (x + cap, hi_d),
                     (x - cap, lo_d), (x + cap, lo_d)]
            codes = [MplPath.MOVETO, MplPath.LINETO, MplPath.MOVETO, MplPath.LINETO,
                     MplPath.MOVETO, MplPath.LINETO]
            patch = PathPatch(MplPath(verts, codes), facecolor="none", edgecolor="#222222",
                              linewidth=0.8, zorder=2, capstyle="butt", gid="err-%d" % (gidx + 1))
            ax.add_patch(patch)
        if g["mean"] is not None:
            ax.plot([gidx], [g["mean"]], linestyle="none", marker="D", markersize=4.6,
                    markerfacecolor="#111111", markeredgecolor="#111111", markeredgewidth=0.3,
                    zorder=2.6, gid="mean-%d" % (gidx + 1))
        ms = _point_size(g["n"])
        for p in g["points"]:
            if d["paired"]:
                off = jitter.get(p["unit"], 0.0)
            else:
                off = jitter.get((g["group"], p["unit"]), 0.0)
            ax.plot([gidx + off], [p["value"]], linestyle="none", marker="o", markersize=ms,
                    markerfacecolor=color, markeredgecolor="white", markeredgewidth=0.35,
                    zorder=3, gid="pts-%d-%d" % (gidx + 1, p["rank"] + 1))
        ax.text(gidx, 0.965, "n = %d" % g["n"], transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=base_fs, color="#111111", zorder=5)

    meta = {
        "left_used": left,
        "units_per_cm": units_per_cm,
        "max_len": max_len,
        "n_groups": n_groups,
        "n_texts": list(ax.texts),
    }
    return fig, ax, meta


def _text_boxes(items, renderer, k):
    boxes = []
    for t in items:
        bb = t.get_window_extent(renderer)
        boxes.append((bb.x0 * k, bb.y0 * k, bb.x1 * k, bb.y1 * k))
    return boxes


def _measure(fig, ax, renderer, params, meta, width_cm):
    """Measure rendered text boxes and return the next layout adjustment, if any."""
    k = 72.0 / float(fig.dpi)
    width_pt = width_cm / 2.54 * 72.0
    height_pt = params["height_cm"] / 2.54 * 72.0
    change = {}

    xlabels = [t for t in ax.get_xticklabels() if t.get_text()]
    boxes = _text_boxes(xlabels, renderer, k)
    overlap = False
    for i in range(len(boxes) - 1):
        a, b = boxes[i], boxes[i + 1]
        if min(a[2], b[2]) - max(a[0], b[0]) > 0.4 and min(a[3], b[3]) - max(a[1], b[1]) > 0.4:
            overlap = True
    if overlap:
        if params["xtick_fs"] > MIN_FONT:
            change["xtick_fs"] = MIN_FONT
        else:
            idx = ROTATIONS.index(params["rotation"]) if params["rotation"] in ROTATIONS else len(ROTATIONS) - 1
            if idx + 1 < len(ROTATIONS):
                change["rotation"] = ROTATIONS[idx + 1]
                change["extra_a"] = 0.0
                change["extra_b"] = 0.0

    ybb = ax.yaxis.get_tightbbox(renderer)
    yx0 = ybb.x0 * k
    yy0 = ybb.y0 * k
    yy1 = ybb.y1 * k
    if yx0 < 0.6:
        change["left"] = min(0.52, meta["left_used"] + (1.2 - yx0) / width_pt + 0.005)
    if yy0 < 0.4 or yy1 > height_pt - 0.4:
        if params["base_fs"] > MIN_FONT:
            change["base_fs"] = MIN_FONT
            change["left"] = None

    if boxes:
        min_x = min(b[0] for b in boxes)
        max_x = max(b[2] for b in boxes)
        min_y = min(b[1] for b in boxes)
        max_y = max(b[3] for b in boxes)
        if min_y < 0.6:
            need_pt = 1.2 - min_y
            bottom_pt = params["bottom"] * height_pt + need_pt
            new_bottom = bottom_pt / height_pt + 0.004
            new_height = params["height_cm"]
            if new_bottom > 0.42 and new_height < MAX_HEIGHT_CM:
                new_height = min(MAX_HEIGHT_CM, new_height + 0.75)
                change["height_cm"] = new_height
                new_bottom = bottom_pt / (new_height / 2.54 * 72.0) + 0.004
            change["bottom"] = min(0.62, new_bottom)
        if max_y > height_pt - 0.6:
            change["top"] = max(0.70, params["top"] - (max_y - (height_pt - 1.2)) / height_pt - 0.005)
        if min_x < 0.6:
            delta = (1.2 - min_x) / 72.0 * 2.54 * meta["units_per_cm"] + 0.02
            change["extra_a"] = params["extra_a"] + delta
        if max_x > width_pt - 0.6:
            delta = (max_x - (width_pt - 1.2)) / 72.0 * 2.54 * meta["units_per_cm"] + 0.02
            change["extra_b"] = params["extra_b"] + delta

    for t in meta["n_texts"]:
        bb = t.get_window_extent(renderer)
        x0, y0, x1, y1 = bb.x0 * k, bb.y0 * k, bb.x1 * k, bb.y1 * k
        if x0 < 0.4 and "extra_a" not in change:
            change["extra_a"] = params["extra_a"] + (0.8 - x0) / 72.0 * 2.54 * meta["units_per_cm"] + 0.02
        if x1 > width_pt - 0.4 and "extra_b" not in change:
            change["extra_b"] = params["extra_b"] + (x1 - (width_pt - 0.8)) / 72.0 * 2.54 * meta["units_per_cm"] + 0.02
        if y1 > height_pt - 0.4:
            change["top"] = max(0.70, params["top"] - (y1 - (height_pt - 0.8)) / height_pt - 0.005)
    return change or None


def render(stats, outdir):
    """Render figure.svg and figure.png into outdir; returns their paths."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    width_cm = float(stats["design"]["width_cm"])
    labels = [str(g["group"]) for g in stats["groups"]]
    max_len = max((len(s) for s in labels), default=1)
    n_groups = len(labels)
    base_fs = 7.0
    xtick_fs = 6.0 if (max_len > 11 or n_groups > 4) else 7.0
    rc = {
        "svg.fonttype": "none",
        "svg.hashsalt": "graphics-counts",
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
        "font.size": base_fs,
        "axes.labelsize": base_fs,
        "xtick.labelsize": xtick_fs,
        "ytick.labelsize": base_fs,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "xtick.major.pad": 2.0,
        "ytick.major.pad": 2.0,
        "axes.unicode_minus": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
    params = {
        "base_fs": base_fs,
        "xtick_fs": xtick_fs,
        "rotation": 0.0,
        "height_cm": BASE_HEIGHT_CM,
        "left": None,
        "top": 0.955,
        "bottom": 0.22 if xtick_fs > MIN_FONT else 0.24,
        "extra_a": 0.0,
        "extra_b": 0.0,
    }
    svg_path = out / "figure.svg"
    png_path = out / "figure.png"
    with plt.rc_context(rc):
        for attempt in range(10):
            fig, ax, meta = _build(params, stats, width_cm)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            change = _measure(fig, ax, renderer, params, meta, width_cm)
            if change is None or attempt == 9:
                fig.savefig(str(svg_path), format="svg", metadata={"Date": None})
                fig.savefig(str(png_path), format="png", dpi=600)
                plt.close(fig)
                break
            plt.close(fig)
            params.update(change)
    return {"svg": str(svg_path), "png": str(png_path)}
