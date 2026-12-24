"""Turn a figure reading sheet into calibrated, auditable results.

The reading sheet records what was observed on the figure (pixel coordinates of
ticks, curves, bars, error-bar caps and scale bars). This module calibrates
the axes, converts pixels to data values with uncertainty, classifies trends
and peaks, and keeps an explicit evidence class for every number.
"""
from __future__ import annotations

import math

from figio import FigError, canonical_unit, convert_unit, parse_number
from figcal import (
    DEFAULT_PX_SIGMA, calibrate_axis, convert_errorbar, is_extrapolated,
    measure_with_scale, parse_scale_bar, px_to_value, value_to_px, value_with_sigma,
)
import figextra

DEFAULT_OPTIONS = {
    "px_sigma": DEFAULT_PX_SIGMA,
    "smooth_window": 5,
    "min_prominence_rel": 0.08,
    "rdp_tol": 0.01,
}
HEATMAP_KINDS = ("heatmap", "matrix", "heat_map")
SCATTER_KINDS = ("scatter", "scatter_plot")
DIAGRAM_KINDS = ("diagram", "schematic", "flowchart", "illustration", "photo")


def _flag(flags, code, severity, message, **extra):
    item = {"code": code, "severity": severity, "message": message}
    item.update(extra)
    flags.append(item)


def _sig(x, digits=6):
    if x is None:
        return None
    if x == 0 or not math.isfinite(x):
        return float(x)
    return float(f"{x:.{digits}g}")


def validate_sheet(sheet):
    if not isinstance(sheet, dict):
        raise FigError("reading sheet: top-level JSON must be an object")
    panels = sheet.get("panels")
    if not isinstance(panels, list) or not panels:
        raise FigError("reading sheet: 'panels' must be a non-empty list")
    seen = set()
    for i, p in enumerate(panels):
        if not isinstance(p, dict):
            raise FigError(f"reading sheet: panel #{i + 1} must be an object")
        pid = p.get("id")
        if not isinstance(pid, str) or not pid.strip():
            raise FigError(f"reading sheet: panel #{i + 1} needs a non-empty string 'id'")
        if pid in seen:
            raise FigError(f"reading sheet: duplicate panel id {pid!r}")
        seen.add(pid)
    return sheet


def calibrate_panel(panel, px_sigma=DEFAULT_PX_SIGMA):
    pid = panel["id"]
    cals, flags = {}, []
    kind = str(panel.get("kind", "line")).lower()
    for key in ("x_axis", "y_axis", "y2_axis"):
        axis = panel.get(key)
        if axis is None:
            if key == "y2_axis":
                continue
            cals[key] = None
            if key == "x_axis" and kind in ("image", "micrograph"):
                continue
            if kind == "scalebar" and key in ("x_axis", "y_axis"):
                continue
            if kind in HEATMAP_KINDS and key in ("x_axis", "y_axis"):
                continue
            if kind in DIAGRAM_KINDS and key in ("x_axis", "y_axis"):
                continue
            _flag(flags, "axis_missing", "warning", f"panel {pid}: {key} not provided")
            continue
        try:
            cal = calibrate_axis(axis, what=f"panel {pid} {key}", px_sigma=px_sigma)
        except FigError as exc:
            raise FigError(f"panel {pid}: {exc}")
        cals[key] = cal
        for fl in cal.get("flags", []):
            f2 = dict(fl)
            f2["panel"] = pid
            f2["axis"] = key
            f2["message"] = f"panel {pid} {key}: {fl['message']}"
            flags.append(f2)
    return cals, flags


def smooth(values, window):
    n = len(values)
    if window is None or window <= 1 or n < 3:
        return list(values)
    w = min(int(window), n)
    if w % 2 == 0:
        w -= 1
    if w < 3:
        return list(values)
    half = w // 2
    out = []
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out


def find_peaks(points, min_prominence_rel=0.08, smooth_window=5):
    """Find interior peaks of a sorted curve with prominence and parabolic refinement."""
    n = len(points)
    if n < 3:
        return [], {"method": "none", "reason": "fewer than 3 points"}
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    sm = smooth(ys, smooth_window)
    lo, hi = min(sm), max(sm)
    rng = hi - lo
    if rng <= 0:
        return [], {"method": "flat", "note": "no variation in y"}
    thresh = min_prominence_rel * rng
    peaks = []
    for i in range(1, n - 1):
        if not (sm[i] > sm[i - 1] and sm[i] >= sm[i + 1]):
            continue
        j = i - 1
        lbase = sm[i]
        while j >= 0 and sm[j] <= sm[i]:
            lbase = min(lbase, sm[j])
            j -= 1
        if j >= 0:
            lbase = sm[j]
        j = i + 1
        rbase = sm[i]
        while j < n and sm[j] <= sm[i]:
            rbase = min(rbase, sm[j])
            j += 1
        if j < n:
            rbase = sm[j]
        prom = sm[i] - max(lbase, rbase)
        if prom < thresh:
            continue
        peak = {
            "index": i, "x": xs[i], "y": ys[i], "x_grid": xs[i], "y_grid": ys[i],
            "prominence": prom, "smoothed_y": sm[i],
            "evidence_class": "inferred", "method": "smoothed_local_max",
        }
        if xs[i - 1] < xs[i] < xs[i + 1]:
            x0, x1, x2 = xs[i - 1], xs[i], xs[i + 1]
            y0, y1, y2 = ys[i - 1], ys[i], ys[i + 1]
            d = (x0 - x1) * (x0 - x2) * (x1 - x2)
            if d != 0:
                a = (x2 * (y1 - y0) + x1 * (y0 - y2) + x0 * (y2 - y1)) / d
                b = (x2 * x2 * (y0 - y1) + x1 * x1 * (y2 - y0) + x0 * x0 * (y1 - y2)) / d
                if a < 0:
                    xv = -b / (2 * a)
                    if x0 <= xv <= x2:
                        yv = a * xv * xv + b * xv + (y1 - a * x1 * x1 - b * x1)
                        peak.update({"x": xv, "y": yv, "method": "smoothed_local_max+parabolic"})
        peaks.append(peak)
    peaks.sort(key=lambda d: -d["prominence"])
    return peaks, {"method": "moving_average+prominence", "smooth_window": smooth_window,
                   "threshold": thresh, "y_range": [lo, hi]}


def classify_trend(points, flat_rel=0.02):
    n = len(points)
    if n < 2:
        return {"label": "undetermined", "reason": "fewer than 2 points", "evidence_class": "undetermined"}
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    diffs = [ys[i + 1] - ys[i] for i in range(n - 1)]
    lo, hi = min(ys), max(ys)
    rng = hi - lo
    mean_abs = abs(sum(ys) / n)
    base = {"n": n, "x": [xs[0], xs[-1]], "y_min": lo, "y_max": hi, "y_start": ys[0], "y_end": ys[-1],
            "i_max": ys.index(hi), "i_min": ys.index(lo), "evidence_class": "inferred"}
    if rng <= flat_rel * max(mean_abs, rng, 1e-12):
        base.update({"label": "flat", "note": "range is within the flat tolerance of the mean level"})
        return base
    if all(d > 0 for d in diffs):
        base.update({"label": "monotonic_increasing", "direction_changes": 0})
        return base
    if all(d < 0 for d in diffs):
        base.update({"label": "monotonic_decreasing", "direction_changes": 0})
        return base
    imax = base["i_max"]
    imin = base["i_min"]
    if 0 < imax < n - 1 and (hi - ys[0]) >= 0.1 * rng and (hi - ys[-1]) >= 0.1 * rng:
        base.update({"label": "peaked", "note": "interior maximum with rise before and fall after"})
        return base
    if 0 < imin < n - 1 and (ys[0] - lo) >= 0.1 * rng and (ys[-1] - lo) >= 0.1 * rng:
        base.update({"label": "valley", "note": "interior minimum with fall before and rise after"})
        return base
    changes = sum(1 for i in range(1, len(diffs)) if diffs[i] != 0 and diffs[i - 1] != 0
                  and (diffs[i] > 0) != (diffs[i - 1] > 0))
    base.update({"label": "non_monotonic", "direction_changes": changes})
    return base


def linear_fit(points):
    n = len(points)
    if n < 3:
        return None
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx
    intercept = my - slope * mx
    r2 = (sxy * sxy) / (sxx * syy) if syy > 0 else 1.0
    return {"slope": _sig(slope), "intercept": _sig(intercept), "r2": _sig(r2, 4), "n": n,
            "evidence_class": "inferred", "note": "ordinary least squares on calibrated points"}


def _point_line_distance(px, py, x0, y0, x1, y1):
    dx, dy = x1 - x0, y1 - y0
    if dx == 0 and dy == 0:
        return math.hypot(px - x0, py - y0)
    return abs(dy * px - dx * py + x1 * y0 - y1 * x0) / math.hypot(dx, dy)


def _rdp_indices(xs, ys, tol):
    keep = {0, len(xs) - 1}
    stack = [(0, len(xs) - 1)]
    while stack:
        i0, i1 = stack.pop()
        if i1 - i0 < 2:
            continue
        maxd, idx = -1.0, -1
        for i in range(i0 + 1, i1):
            d = _point_line_distance(xs[i], ys[i], xs[i0], ys[i0], xs[i1], ys[i1])
            if d > maxd:
                maxd, idx = d, i
        if maxd > tol:
            keep.add(idx)
            stack.append((i0, idx))
            stack.append((idx, i1))
    return sorted(keep)


def rdp_key_points(points, tol=0.01):
    n = len(points)
    if n <= 2:
        return [dict(p, evidence_class="inferred") for p in points]
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    xr, yr = x1 - x0, y1 - y0
    nx = [(x - x0) / xr if xr > 0 else 0.0 for x in xs]
    ny = [(y - y0) / yr if yr > 0 else 0.0 for y in ys]
    idx = _rdp_indices(nx, ny, tol)
    return [{"index": i, "x": _sig(points[i]["x"]), "y": _sig(points[i]["y"]),
             "px": points[i].get("px"), "py": points[i].get("py"), "evidence_class": "inferred"} for i in idx]


def _parse_point(item, what):
    if isinstance(item, dict):
        px = item.get("px", item.get("x_px"))
        py = item.get("py", item.get("y_px"))
        if px is None or py is None:
            raise FigError(f"{what}: point needs px and py")
        return parse_number(px, f"{what} px"), parse_number(py, f"{what} py")
    if isinstance(item, (list, tuple)) and len(item) == 2:
        return parse_number(item[0], f"{what} px"), parse_number(item[1], f"{what} py")
    raise FigError(f"{what}: point must be [px, py] or an object with px and py")


def _public_segments(cal):
    """Compact per-segment calibration records for broken axes."""
    segs = cal.get("segments")
    if not segs:
        return None
    keys = ("scale", "a", "b", "anchors", "residual_px_max", "residual_px_rms", "span_px", "span_value", "px_sigma", "direction")
    return [{k: s.get(k) for k in keys} for s in segs]


def read_panel(panel, px_sigma=DEFAULT_PX_SIGMA, smooth_window=5, min_prominence_rel=0.08, rdp_tol=0.01):
    pid = panel["id"]
    kind = str(panel.get("kind", "line")).lower()
    cals, flags = calibrate_panel(panel, px_sigma)
    out = {"id": pid, "kind": kind, "caption_locator": panel.get("caption_locator"),
           "axes": {}, "series": [], "bars": [], "boxes": [], "heatmap": None,
           "annotations": [], "scale_bar": None, "measurements": [], "quality": None,
           "flags": flags, "status": "success"}
    for opt_key in ("source", "bbox_px"):
        if panel.get(opt_key) is not None:
            out[opt_key] = panel.get(opt_key)
    for key in ("x_axis", "y_axis", "y2_axis"):
        cal = cals.get(key)
        if cal is None:
            continue
        out["axes"][key] = {
            "label": cal.get("label"), "unit": cal.get("unit"), "scale": cal.get("scale"),
            "calibrated": bool(cal.get("calibrated")), "anchors": cal.get("anchors"),
            "residual_px_max": _sig(cal.get("residual_px_max")), "residual_px_rms": _sig(cal.get("residual_px_rms")),
            "span_value": cal.get("span_value"), "span_px": cal.get("span_px"), "direction": cal.get("direction"),
            "a": _sig(cal.get("a"), 8), "b": _sig(cal.get("b"), 8), "px_sigma": cal.get("px_sigma"),
            "categories": cal.get("categories") or None,
            "segments": _public_segments(cal),
            "break_px": cal.get("break_px"),
            "flags": [f["code"] for f in cal.get("flags", [])],
        }
    for key in ("x_axis", "y_axis", "y2_axis"):
        cal = cals.get(key)
        if cal and cal.get("calibrated") and cal.get("scale") not in (None, "categorical", "index"):
            if not str(cal.get("unit") or "").strip():
                _flag(flags, "axis_unit_missing", "warning", f"panel {pid} {key}: numeric axis has no unit recorded; do not invent one in answers")
    seen_legends = {}
    for si, s in enumerate(panel.get("series") or []):
        if not isinstance(s, dict):
            raise FigError(f"panel {pid}: series #{si + 1} must be an object")
        name = s.get("name")
        if name is None or not str(name).strip():
            name = f"series-{si + 1}"
            _flag(flags, "series_name_missing", "warning", f"panel {pid}: series #{si + 1} has no name/legend entry; labelled {name!r}")
        wants_right = str(s.get("axis", "y")).lower() in ("y2", "right", "y2_axis")
        axis_key = "y2_axis" if wants_right else "y_axis"
        y_cal = cals.get("y2_axis") if wants_right else cals.get("y_axis")
        x_cal = cals.get("x_axis")
        rec = {"name": str(name), "axis": axis_key, "legend": s.get("legend"), "evidence_class": "inferred",
               "n_points": 0, "points": [], "summary": None, "status": "success"}
        legend_raw = s.get("legend")
        legend_key = str(legend_raw).strip().lower() if legend_raw is not None else ""
        if legend_raw is None or not legend_key:
            _flag(flags, "legend_missing", "warning", f"panel {pid} series {name}: no legend/colour marker recorded; series-to-legend match is unverified")
        elif legend_key in seen_legends:
            _flag(flags, "legend_ambiguous", "warning", f"panel {pid} series {name}: legend marker {legend_raw!r} is shared with series {seen_legends[legend_key]!r}; series-to-legend attribution is ambiguous")
            rec["legend_conflict"] = seen_legends[legend_key]
        else:
            seen_legends[legend_key] = str(name)
        if wants_right and not cals.get("y2_axis"):
            _flag(flags, "series_unusable", "error", f"panel {pid} series {name}: assigned to the right-hand axis but the panel has no y2_axis calibration; values withheld")
            rec["status"] = "undetermined"
            out["series"].append(rec)
            continue
        raw_points = s.get("pixels") or []
        if not isinstance(raw_points, list) or not raw_points:
            _flag(flags, "empty_series", "warning", f"panel {pid} series {name}: no pixel readings; nothing to extract")
            rec["status"] = "undetermined"
            out["series"].append(rec)
            continue
        if y_cal is None or not y_cal.get("calibrated"):
            _flag(flags, "series_unusable", "error", f"panel {pid} series {name}: y axis is not calibrated; numeric curve values are withheld")
            rec["status"] = "undetermined"
            out["series"].append(rec)
            continue
        pts, extrapolated, x_missing = [], 0, False
        for pi, item in enumerate(raw_points):
            px, py = _parse_point(item, f"panel {pid} series {name} point #{pi + 1}")
            yinfo = value_with_sigma(y_cal, py, px_sigma)
            if is_extrapolated(y_cal, py):
                extrapolated += 1
            xv, x_sigma = None, None
            if x_cal is None:
                x_missing = True
            elif x_cal.get("scale") == "index":
                xv, x_sigma = float(pi), 0.0
            elif x_cal.get("calibrated"):
                xinfo = value_with_sigma(x_cal, px, px_sigma)
                xv, x_sigma = xinfo["value"], xinfo["sigma"]
            else:
                x_missing = True
            pts.append({"px": px, "py": py, "x": _sig(xv), "y": _sig(yinfo["value"]),
                        "x_sigma": _sig(x_sigma), "y_sigma": _sig(yinfo["sigma"])})
        if extrapolated:
            _flag(flags, "extrapolated_points", "warning", f"panel {pid} series {name}: {extrapolated} point(s) lie outside the tick-anchor pixel span; values are extrapolated")
        if x_missing:
            _flag(flags, "x_uncalibrated", "error", f"panel {pid} series {name}: x axis is not calibrated; x values are withheld")
            rec.update({"n_points": len(pts), "points": pts, "status": "partial"})
            out["series"].append(rec)
            continue
        is_scatter = kind in SCATTER_KINDS
        if not is_scatter:
            order = sorted(range(len(pts)), key=lambda i: (pts[i]["x"], i))
            if order != list(range(len(pts))):
                _flag(flags, "unsorted_curve", "info", f"panel {pid} series {name}: points were not ordered by x; sorted ascending for analysis")
                pts = [pts[i] for i in order]
        rec["n_points"] = len(pts)
        rec["points"] = pts
        if len(pts) >= 2 and is_scatter:
            xs_s = [p["x"] for p in pts]
            ys_s = [p["y"] for p in pts]
            rec["summary"] = {
                "x_range": [min(xs_s), max(xs_s)],
                "y_range": [min(ys_s), max(ys_s)],
                "trend": {"label": "undetermined", "reason": "scatter panel: point order is not a curve", "evidence_class": "undetermined"},
                "peaks": [],
                "peak_detection": {"method": "skipped", "reason": "scatter panel: peak detection is not meaningful"},
                "linear_fit": linear_fit(pts),
                "correlation": figextra.correlation(pts),
                "key_points": [],
                "evidence_class": "inferred",
            }
        elif len(pts) >= 2:
            peaks, peak_info = find_peaks(pts, min_prominence_rel, smooth_window)
            rec["summary"] = {
                "x_range": [pts[0]["x"], pts[-1]["x"]],
                "y_range": [min(p["y"] for p in pts), max(p["y"] for p in pts)],
                "trend": classify_trend(pts),
                "peaks": [{"rank": i + 1, "x": _sig(pk["x"]), "y": _sig(pk["y"]),
                           "x_grid": _sig(pk["x_grid"]), "y_grid": _sig(pk["y_grid"]),
                           "prominence": _sig(pk["prominence"]), "index": pk["index"],
                           "method": pk["method"], "evidence_class": "inferred"} for i, pk in enumerate(peaks)],
                "peak_detection": {k: (_sig(v) if isinstance(v, float) else v) for k, v in peak_info.items()},
                "linear_fit": linear_fit(pts),
                "key_points": rdp_key_points(pts, rdp_tol),
                "evidence_class": "inferred",
            }
        else:
            rec["summary"] = {"trend": classify_trend(pts), "peaks": [], "evidence_class": "undetermined"}
        out["series"].append(rec)
    for bi, bar in enumerate(panel.get("bars") or []):
        if not isinstance(bar, dict):
            raise FigError(f"panel {pid}: bar #{bi + 1} must be an object")
        name = bar.get("name") or f"bar-{bi + 1}"
        y_cal = cals.get("y_axis")
        rec = {"name": str(name), "value": None, "unit": y_cal.get("unit") if y_cal else None,
               "evidence_class": "inferred", "status": "success", "flags": []}
        cat_cal = cals.get("x_axis")
        if cat_cal and cat_cal.get("scale") == "categorical" and cat_cal.get("categories") and str(name) not in cat_cal["categories"]:
            _flag(flags, "bar_category_mismatch", "warning", f"panel {pid} bar {name}: not listed in categorical x categories {cat_cal['categories']}")
        if y_cal is None or not y_cal.get("calibrated"):
            _flag(flags, "bar_uncalibrated", "error", f"panel {pid} bar {name}: y axis is not calibrated; bar height is withheld")
            rec["status"] = "undetermined"
            out["bars"].append(rec)
            continue
        top_px = parse_number(bar.get("top_px"), f"panel {pid} bar {name} top_px")
        base_px = bar.get("baseline_px")
        baseline_source = "explicit"
        if base_px is None:
            if y_cal["scale"] == "linear":
                base_px = value_to_px(y_cal, 0.0)
                baseline_source = "axis_zero"
            else:
                _flag(flags, "baseline_missing", "error", f"panel {pid} bar {name}: no baseline_px on a log axis; bar height is undefined")
                rec["status"] = "undetermined"
                out["bars"].append(rec)
                continue
        base_px = parse_number(base_px, f"panel {pid} bar {name} baseline_px")
        if y_cal["scale"] != "linear":
            _flag(flags, "bar_on_log_axis", "warning", f"panel {pid} bar {name}: bar length on a log axis is not proportional to the data value; verify the chart type")
        t = value_with_sigma(y_cal, top_px, px_sigma)
        b = value_with_sigma(y_cal, base_px, px_sigma)
        height = t["value"] - b["value"]
        hsig = math.hypot(t["sigma"], b["sigma"])
        if abs(b["value"]) > 1e-12:
            _flag(flags, "baseline_nonzero", "info", f"panel {pid} bar {name}: baseline reads {_sig(b['value'], 4)} {y_cal.get('unit') or ''}; height is top minus baseline")
        rec.update({"top_px": top_px, "baseline_px": base_px, "baseline_source": baseline_source,
                    "top_value": _sig(t["value"]), "baseline_value": _sig(b["value"]),
                    "value": _sig(height), "sigma": _sig(hsig), "unit": y_cal.get("unit")})
        eb = bar.get("error_px")
        raw_kind = bar.get("err_kind")
        parsed_kind = figextra.normalize_err_kind(raw_kind)
        kind_unknown = parsed_kind is None
        if kind_unknown:
            _flag(flags, "err_kind_unknown", "warning", f"panel {pid} bar {name}: error-bar type {raw_kind!r} is not SD/SE/CI/unspecified; treated as unspecified")
            kind = "unspecified"
        else:
            kind = parsed_kind
        if isinstance(eb, dict):
            if eb.get("top") is None or eb.get("bottom") is None:
                _flag(flags, "errorbar_incomplete", "warning", f"panel {pid} bar {name}: both error-cap pixels (top and bottom) are required; pixel error bar withheld")
                if bar.get("err") is not None:
                    ev = parse_number(bar["err"], f"panel {pid} bar {name} err")
                    if kind == "unspecified" and not kind_unknown:
                        _flag(flags, "err_kind_unspecified", "warning", f"panel {pid} bar {name}: error-bar type (SD/SE/CI) not stated; reported as unspecified")
                    rec["error_bar"] = {"kind": kind, "upper": _sig(abs(ev)), "lower": _sig(abs(ev)), "symmetric": True,
                                        "unit": y_cal.get("unit"), "source": "printed_value", "evidence_class": "direct"}
                    _flag(flags, "errorbar_printed_fallback", "info", f"panel {pid} bar {name}: error caps are incomplete; the printed error {abs(ev):g} is recorded as direct evidence instead")
            else:
                if bar.get("error_symmetric_assumed"):
                    _flag(flags, "errorbar_symmetric_assumed", "info", f"panel {pid} bar {name}: only one error cap was visible; the opposite cap was mirrored symmetrically about the bar top and is inferred")
                e = convert_errorbar(y_cal, top_px, eb.get("top"), eb.get("bottom"), what=f"panel {pid} bar {name} error bar")
                if kind == "unspecified" and not kind_unknown:
                    _flag(flags, "err_kind_unspecified", "warning", f"panel {pid} bar {name}: error-bar type (SD/SE/CI) not stated; reported as unspecified")
                rec["error_bar"] = {"kind": kind, "upper": _sig(e["upper"]), "lower": _sig(e["lower"]),
                                    "symmetric": e.get("symmetric", False), "unit": y_cal.get("unit"),
                                    "evidence_class": "inferred"}
                if bar.get("err") is not None:
                    pv = abs(parse_number(bar["err"], f"panel {pid} bar {name} err"))
                    psig = t["sigma"]
                    tol = max(2.5 * psig, 0.005 * abs(pv), 1e-9)
                    diff = abs(pv - e["upper"])
                    agrees = diff <= tol
                    rec["error_bar"].update({"printed": _sig(pv), "printed_agrees": agrees})
                    if not agrees:
                        _flag(flags, "errorbar_printed_mismatch", "warning", f"panel {pid} bar {name}: printed error {pv:g} differs from pixel-derived upper error {e['upper']:.6g} by {diff:.4g} (tolerance {tol:.4g})")
                for fl in e.get("flags", []):
                    f2 = dict(fl)
                    f2["panel"] = pid
                    f2["message"] = f"panel {pid} bar {name}: {fl['message']}"
                    flags.append(f2)
        elif bar.get("err") is not None:
            ev = parse_number(bar["err"], f"panel {pid} bar {name} err")
            if kind == "unspecified" and not kind_unknown:
                _flag(flags, "err_kind_unspecified", "warning", f"panel {pid} bar {name}: error-bar type (SD/SE/CI) not stated; reported as unspecified")
            rec["error_bar"] = {"kind": kind, "upper": _sig(abs(ev)), "lower": _sig(abs(ev)), "symmetric": True,
                                "unit": y_cal.get("unit"), "source": "printed_value", "evidence_class": "direct"}
        out["bars"].append(rec)
    out["boxes"] = figextra.build_boxes(panel, cals, flags, px_sigma, pid)
    hm = figextra.build_heatmap(panel, pid, px_sigma, flags)
    if hm is not None:
        out["heatmap"] = hm["record"]
        if hm.get("colorbar_axis"):
            out["axes"]["colorbar"] = hm["colorbar_axis"]
    known_targets = ({str(b["name"]) for b in out["bars"]}
                     | {str(bx["name"]) for bx in out["boxes"]}
                     | {str(s["name"]) for s in out["series"]})
    for ann in panel.get("annotations") or []:
        if not isinstance(ann, dict):
            continue
        rec = {"type": ann.get("type", "annotation"), "text": ann.get("text"), "locator": ann.get("locator"),
               "evidence_class": "direct"}
        if not str(ann.get("locator") or "").strip():
            _flag(flags, "annotation_locator_missing", "warning", f"panel {pid}: annotation {rec['type']!r} has no locator")
        if ann.get("type") == "significance":
            rec["symbol"] = ann.get("symbol")
            rec["pair"] = ann.get("pair")
            pair = ann.get("pair")
            if isinstance(pair, list):
                unknown = [str(x) for x in pair if str(x) not in known_targets]
                if unknown:
                    _flag(flags, "annotation_target_missing", "warning", f"panel {pid}: significance mark {rec['symbol']!r} refers to unknown group(s) {unknown}")
            if ann.get("p_definition"):
                rec["p_definition"] = ann.get("p_definition")
                rec["p_definition_locator"] = ann.get("p_definition_locator")
            else:
                _flag(flags, "p_definition_missing", "warning", f"panel {pid}: significance mark {rec['symbol']!r} has no caption definition; do not assign a numeric threshold")
        out["annotations"].append(rec)
    sb = panel.get("scale_bar")
    if sb is not None:
        try:
            bar = parse_scale_bar(sb, what=f"panel {pid} scale_bar", px_sigma=px_sigma)
        except FigError as exc:
            raise FigError(f"panel {pid}: {exc}")
        out["scale_bar"] = {"label": bar["label"], "px": bar["px"], "length": bar["length"], "unit": bar["unit"],
                            "units_per_px": _sig(bar["units_per_px"]), "sigma_units_per_px": _sig(bar["sigma"]),
                            "evidence_class": "inferred"}
        for mi, meas in enumerate(panel.get("measurements") or []):
            label = str(meas.get("label") or f"object-{mi + 1}") if isinstance(meas, dict) else f"object-{mi + 1}"
            if not isinstance(meas, dict):
                _flag(flags, "measurement_invalid", "error", f"panel {pid}: measurement #{mi + 1} must be an object with px")
                continue
            try:
                m = measure_with_scale(bar, meas.get("px"), item_label=label)
            except FigError as exc:
                _flag(flags, "measurement_invalid", "error", f"panel {pid}: {exc}")
                continue
            rec = {"item": label, "px": m["px"], "value": _sig(m["value"]), "sigma": _sig(m["sigma"]),
                   "unit": m["unit"], "rounded_value": m["rounded_value"], "rounded_sigma": m["rounded_sigma"],
                   "locator": meas.get("locator"), "evidence_class": "inferred"}
            if meas.get("to_unit"):
                try:
                    val2, fac = convert_unit(m["value"], m["unit"], meas["to_unit"], what=f"panel {pid} measurement {label}")
                    rec["converted"] = {"value": _sig(val2), "sigma": _sig(m["sigma"] * abs(fac)), "unit": canonical_unit(meas["to_unit"])}
                except FigError as exc:
                    _flag(flags, "unit_not_convertible", "warning", f"panel {pid}: {exc}")
            out["measurements"].append(rec)
    elif panel.get("measurements"):
        _flag(flags, "scale_bar_missing", "error", f"panel {pid}: {len(panel['measurements'])} measurement(s) recorded but no scale_bar; physical sizes are withheld")
    texts_out, elements_out = [], []
    for ti, tx in enumerate(panel.get("texts") or []):
        raw_text = tx.get("text") if isinstance(tx, dict) else None
        if raw_text is None and isinstance(tx, dict):
            raw_text = tx.get("quote")
        if not isinstance(tx, dict) or not str(raw_text or "").strip():
            _flag(flags, "text_invalid", "warning", f"panel {pid}: text #{ti + 1} must be an object with a non-empty 'text'")
            continue
        tloc = tx.get("locator")
        if tloc is None or not str(tloc).strip():
            tloc = panel.get("caption_locator")
        if tloc is None or not str(tloc).strip():
            _flag(flags, "text_locator_missing", "warning", f"panel {pid}: text #{ti + 1} has no locator and the panel has no caption_locator; the quote is unverifiable")
        tbbox = tx.get("bbox_px", tx.get("bbox"))
        if isinstance(tbbox, (list, tuple)) and len(tbbox) == 4:
            try:
                tbbox = [parse_number(v, f"panel {pid} text #{ti + 1} bbox_px") for v in tbbox]
            except FigError:
                _flag(flags, "text_invalid", "warning", f"panel {pid}: text #{ti + 1} bbox_px is not numeric")
                tbbox = None
        else:
            tbbox = None
        texts_out.append({"text": str(raw_text).strip(), "kind": str(tx.get("kind") or "text"),
                          "bbox_px": tbbox, "locator": tloc, "evidence_class": "direct"})
    for ei, el in enumerate(panel.get("elements") or []):
        el_name = el.get("name") or el.get("label") or el.get("text") if isinstance(el, dict) else None
        if not isinstance(el, dict) or not str(el_name or "").strip():
            _flag(flags, "element_invalid", "warning", f"panel {pid}: element #{ei + 1} must be an object with a non-empty 'name'")
            continue
        erec = dict(el)
        ek = str(erec.get("evidence_class") or "inferred")
        if ek not in ("direct", "inferred", "undetermined"):
            _flag(flags, "element_invalid", "warning", f"panel {pid}: element #{ei + 1} evidence_class {ek!r} is not direct/inferred/undetermined; kept as inferred")
            ek = "inferred"
        erec["evidence_class"] = ek
        if erec.get("locator") in (None, ""):
            erec["locator"] = panel.get("caption_locator")
        elements_out.append(erec)
    if texts_out:
        out["texts"] = texts_out
    if elements_out:
        out["elements"] = elements_out
    figextra.check_quality(panel, pid, flags, out)
    sev = [f["severity"] for f in flags]
    usable = (any(s["points"] for s in out["series"])
              or any(b.get("value") is not None for b in out["bars"])
              or any(bx.get("median") is not None for bx in out["boxes"])
              or bool(out["heatmap"] and any(c.get("value") is not None for c in out["heatmap"].get("cells", [])))
              or bool(out["measurements"])
              or bool(texts_out or elements_out)
              or any(a.get("calibrated") and a.get("scale") not in ("categorical", "index", None) for a in out["axes"].values()))
    if "error" in sev and not usable:
        out["status"] = "unable"
    elif "error" in sev or "warning" in sev:
        out["status"] = "partial"
    return out


def read_sheet(sheet, options=None):
    validate_sheet(sheet)
    opts = dict(DEFAULT_OPTIONS)
    if isinstance(sheet.get("options"), dict):
        for k in DEFAULT_OPTIONS:
            if k in sheet["options"]:
                opts[k] = sheet["options"][k]
    if options:
        for k in DEFAULT_OPTIONS:
            if k in options and options[k] is not None:
                opts[k] = options[k]
    try:
        opts["px_sigma"] = float(opts["px_sigma"])
        opts["smooth_window"] = int(opts["smooth_window"])
        opts["min_prominence_rel"] = float(opts["min_prominence_rel"])
        opts["rdp_tol"] = float(opts["rdp_tol"])
    except (TypeError, ValueError):
        raise FigError(f"reading sheet: invalid analysis options {opts!r}")
    if (not math.isfinite(opts["px_sigma"]) or opts["px_sigma"] <= 0 or not math.isfinite(opts["rdp_tol"])
            or opts["rdp_tol"] <= 0 or not math.isfinite(opts["min_prominence_rel"])
            or not (0 <= opts["min_prominence_rel"] < 1)):
        raise FigError(f"reading sheet: options out of range {opts!r}")
    panels = [read_panel(p, **opts) for p in sheet["panels"]]
    sheet_flags, cap_list, cap_map = figextra.check_captions(sheet, panels)
    flags = sheet_flags + [f for p in panels for f in p["flags"]]
    errors = [f for f in flags if f["severity"] == "error"]
    warnings = [f for f in flags if f["severity"] == "warning"]
    usable = [p["id"] for p in panels if p["status"] != "unable"]
    if not usable:
        status, reason = "unable", "no panel produced a calibrated numeric result"
    elif errors or warnings:
        status = "partial"
        reason = f"{len(warnings)} warning(s) and {len(errors)} error(s); see flags"
    else:
        status, reason = "success", "all panels calibrated without warnings"
    counts = {"panels": len(panels), "usable_panels": len(usable), "warnings": len(warnings),
              "errors": len(errors), "series": sum(len(p["series"]) for p in panels),
              "bars": sum(len(p["bars"]) for p in panels),
              "boxes": sum(len(p["boxes"]) for p in panels),
              "heatmap_cells": sum(len((p.get("heatmap") or {}).get("cells", [])) for p in panels),
              "measurements": sum(len(p["measurements"]) for p in panels),
              "captions": len(cap_list)}
    n_texts = sum(len(p.get("texts") or []) for p in panels)
    n_elements = sum(len(p.get("elements") or []) for p in panels)
    if n_texts:
        counts["texts"] = n_texts
    if n_elements:
        counts["elements"] = n_elements
    return {
        "figure_id": sheet.get("figure_id"), "case_id": sheet.get("case_id"), "options": opts,
        "status": status, "status_reason": reason, "panels": panels, "flags": flags,
        "captions": cap_list, "caption_panel_map": {k: len(v) for k, v in sorted(cap_map.items())},
        "counts": counts,
    }
