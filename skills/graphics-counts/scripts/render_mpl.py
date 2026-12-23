"""Matplotlib renderer for figure.svg and figure.png (called by make_plot.py).

Requires matplotlib (and numpy, installed with matplotlib). All statistical
values arrive precomputed from plot_core.compute(); this module only places
artists deterministically and attaches the required gid prefixes:
pts (one per biological unit), mean (one per non-empty group), err (one per
group with n >= 2) and pair (one per unit when paired=true).
"""
from __future__ import annotations

import math
from pathlib import Path

HEIGHT_CM = 6.0
MIN_FONT = 6.0
MAX_FONT = 8.0
PALETTE = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#937860", "#DA8BC3", "#64B5CD"]


def _fmt_tick(value, _pos=None):
    if value == 0:
        return "0"
    return "%.4g" % value


def render(stats, outdir):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MplPath
    from matplotlib.ticker import FuncFormatter, NullFormatter

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    d = stats["design"]
    groups = stats["groups"]
    n_groups = len(groups)
    width_cm = float(d["width_cm"])
    height_cm = HEIGHT_CM
    log_mode = d["scale"] == "log"

    labels = [g["group"] for g in groups]
    max_len = max(len(s) for s in labels) if labels else 1
    xtick_fs = 6.0 if (max_len > 11 or n_groups > 4) else 7.0
    xtick_fs = min(MAX_FONT, max(MIN_FONT, xtick_fs))
    base_fs = 7.0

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
    with plt.rc_context(rc):
        fig, ax = plt.subplots(figsize=(width_cm / 2.54, height_cm / 2.54))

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
            ax.set_yscale("log")
            ax.set_ylim(10.0 ** (llo - 0.08 * lspan), 10.0 ** (lhi + 0.24 * lspan))
        else:
            span = hi - lo
            if span <= 0:
                span = max(abs(hi) * 0.2, 1.0)
            ax.set_ylim(lo - 0.08 * span, hi + 0.24 * span)

        width_pt = width_cm / 2.54 * 72.0
        ytick_len = max(len(_fmt_tick(v)) for v in (lo, hi, 0.5 * (lo + hi)))
        left_pt = 16.0 + ytick_len * 0.60 * base_fs + 4.0
        left = min(0.45, max(0.22, left_pt / width_pt))
        bottom = 0.24 if xtick_fs <= 6.0 else 0.22
        right, top = 0.975, 0.96
        fig.subplots_adjust(left=left, right=right, bottom=bottom, top=top)

        axis_w_cm = max(0.5, width_cm * (right - left))
        span0 = max(n_groups - 1, 0) + 1.1
        units_per_cm = span0 / axis_w_cm
        char_pt = 0.70 * xtick_fs

        def half_label_units(text):
            return (len(text) * char_pt / 2.0) / 72.0 * 2.54 * units_per_cm * 1.2 + 0.05

        if n_groups >= 1:
            a = max(0.55, half_label_units(labels[0]))
            b = max(0.55, half_label_units(labels[-1]))
            ax.set_xlim(-a, (n_groups - 1) + b)

        ax.set_xticks(list(range(n_groups)))
        ax.set_xticklabels(labels, fontsize=xtick_fs)
        ax.set_xlabel("")
        ax.set_ylabel(d["y_label"], fontsize=base_fs, labelpad=3.0)
        ax.yaxis.set_major_formatter(FuncFormatter(_fmt_tick))
        if log_mode:
            ax.yaxis.set_minor_formatter(NullFormatter())
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)

        jitter = {}
        if d["paired"]:
            all_units = list(groups[0]["units"]) if groups else []
            total = len(all_units)
            spread = min(0.32, 0.10 * max(total - 1, 1))
            for rank, unit in enumerate(all_units):
                frac = 0.0 if total <= 1 else (rank / (total - 1) - 0.5)
                jitter[unit] = frac * spread
        else:
            for g in groups:
                total = g["n"]
                spread = min(0.32, 0.10 * max(total - 1, 1))
                for rank, unit in enumerate(g["units"]):
                    frac = 0.0 if total <= 1 else (rank / (total - 1) - 0.5)
                    jitter[(g["group"], unit)] = frac * spread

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
            for p in g["points"]:
                if d["paired"]:
                    off = jitter.get(p["unit"], 0.0)
                else:
                    off = jitter.get((g["group"], p["unit"]), 0.0)
                ax.plot([gidx + off], [p["value"]], linestyle="none", marker="o", markersize=3.2,
                        markerfacecolor=color, markeredgecolor=color, markeredgewidth=0.4,
                        zorder=3, gid="pts-%d-%d" % (gidx + 1, p["rank"] + 1))
            if g["mean"] is not None:
                ax.plot([gidx], [g["mean"]], linestyle="none", marker="D", markersize=4.0,
                        markerfacecolor="#111111", markeredgecolor="#111111", markeredgewidth=0.3,
                        zorder=4, gid="mean-%d" % (gidx + 1))
            ax.text(gidx, 0.965, "n = %d" % g["n"], transform=ax.get_xaxis_transform(),
                    ha="center", va="top", fontsize=base_fs, color="#111111", zorder=5)

        svg_path = out / "figure.svg"
        png_path = out / "figure.png"
        fig.savefig(str(svg_path), format="svg", metadata={"Date": None})
        fig.savefig(str(png_path), format="png", dpi=600)
        plt.close(fig)
    return {"svg": str(svg_path), "png": str(png_path)}
