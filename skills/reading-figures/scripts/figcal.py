"""Axis calibration, linear/log discrimination, scale bars and error bars.

Every function takes plain dicts (JSON-compatible) so the same code runs from
the CLI, from the demo builder and from the test-suite.
"""
from __future__ import annotations

import math
import re

from figio import (
    FigError, UNIT_TABLE, canonical_unit, normalize_fullwidth, parse_number, round_with_sigma,
)

DEFAULT_PX_SIGMA = 0.5
AXIS_KINDS = {"auto", "linear", "log10", "log2", "ln", "categorical", "index", "broken"}
BASE = {"linear": 1.0, "log10": 10.0, "log2": 2.0, "ln": math.e}
TOL_PX = 1.5


def _ols(xs, ys):
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        raise FigError("ticks: all pixel positions are identical; cannot fit a calibration")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    a = sxy / sxx
    b = my - a * mx
    return a, b


def _model_fit(pxs, values, model):
    if model == "linear":
        return _ols(pxs, values)
    if model in ("log10", "log2", "ln"):
        if any(v <= 0 for v in values):
            raise FigError("log axis: tick labels must be positive")
        base = BASE[model]
        if model == "log10":
            return _ols(pxs, [math.log10(v) for v in values])
        if model == "log2":
            return _ols(pxs, [math.log2(v) for v in values])
        return _ols(pxs, [math.log(v) for v in values])
    raise FigError(f"axis scale: unknown model {model!r}")


def _fwd(model, a, b, px):
    z = a * px + b
    return z if model == "linear" else BASE[model] ** z


def _log_base(value, model):
    if value <= 0:
        raise FigError(f"log axis: value {value!r} is not positive; cannot invert to pixel")
    if model == "log10":
        return math.log10(value)
    if model == "log2":
        return math.log2(value)
    return math.log(value)


def _inv(model, a, b, value):
    if model == "linear":
        return (value - b) / a
    return (_log_base(value, model) - b) / a


def _residuals_px(model, a, b, pxs, values):
    """Signed mismatch between tick pixel and pixel predicted by its label."""
    out = []
    for px, v in zip(pxs, values):
        if model == "linear":
            out.append((v - (a * px + b)) / a)
        else:
            out.append((_log_base(v, model) - (a * px + b)) / a)
    return out


def _fit_stats(model, pxs, values):
    a, b = _model_fit(pxs, values, model)
    res = _residuals_px(model, a, b, pxs, values)
    return {
        "a": a, "b": b,
        "residual_px_max": max(abs(r) for r in res),
        "residual_px_rms": math.sqrt(sum(r * r for r in res) / len(res)),
        "residual_px": [round(r, 4) for r in res],
    }


def _suspects(spx, sval, model):
    """Leave-one-out residuals: the tick that breaks the fit is reported first."""
    n = len(spx)
    if n < 3:
        return []
    rows = []
    for i in range(n):
        xs = [spx[j] for j in range(n) if j != i]
        ys = [sval[j] for j in range(n) if j != i]
        try:
            a, b = _model_fit(xs, ys, model)
        except FigError:
            continue
        r = _residuals_px(model, a, b, [spx[i]], [sval[i]])[0]
        rows.append({"index": i, "px": spx[i], "value": sval[i], "residual_px": round(r, 3)})
    rows.sort(key=lambda d: -abs(d["residual_px"]))
    return [d for d in rows if abs(d["residual_px"]) > 0.75]


def _flag(flags, code, severity, message):
    flags.append({"code": code, "severity": severity, "message": message})


def _read_ticks(axis, what):
    raw = axis.get("ticks")
    if raw is None and "tick_px" in axis and "tick_values" in axis:
        pxs = axis.get("tick_px") or []
        vals = axis.get("tick_values") or []
        if not isinstance(pxs, list) or not isinstance(vals, list):
            raise FigError(f"{what}: tick_px and tick_values must be lists")
        raw = list(zip(pxs, vals))
    if not isinstance(raw, list) or not raw:
        raise FigError(f"{what}: no tick anchors found; provide axis.ticks as [[pixel, label], ...]")
    pxs, values = [], []
    for i, item in enumerate(raw):
        if isinstance(item, dict):
            p_raw = item.get("px", item.get("pixel"))
            v_raw = item.get("value", item.get("label"))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            p_raw, v_raw = item
        else:
            raise FigError(f"{what}: tick #{i + 1} must be [pixel, label] or an object with px and value")
        pxs.append(parse_number(p_raw, f"{what} tick #{i + 1} pixel"))
        values.append(parse_number(v_raw, f"{what} tick #{i + 1} label"))
    return pxs, values


def _calibrate_broken(axis, what, out, px_sigma, tol_px):
    """Fit a broken axis: two or more independently anchored tick segments."""
    segs_raw = axis.get("segments")
    if not isinstance(segs_raw, list) or len(segs_raw) < 2:
        raise FigError(f"{what}: broken axis needs axis.segments with at least two segment objects, each with ticks")
    flags = []
    seg_scale = str(axis.get("segment_scale", "linear")).strip().lower()
    if seg_scale not in ("linear", "log10", "log2", "ln"):
        raise FigError(f"{what}: segment_scale must be linear, log10, log2 or ln")
    segs = []
    for i, seg in enumerate(segs_raw):
        if not isinstance(seg, dict):
            raise FigError(f"{what}: broken axis segment #{i + 1} must be an object with ticks")
        sub = {"scale": seg.get("scale", seg_scale), "ticks": seg.get("ticks")}
        cal = calibrate_axis(sub, what=f"{what} segment {i + 1}", px_sigma=px_sigma, tol_px=tol_px)
        for fl in cal.get("flags", []):
            f2 = dict(fl)
            f2["message"] = f"segment {i + 1}: {fl['message']}"
            flags.append(f2)
        if not cal.get("calibrated") or cal.get("scale") not in ("linear", "log10", "log2", "ln"):
            out.update({"calibrated": False, "scale": None, "segments": segs, "flags": flags})
            return out
        segs.append(cal)
    order = sorted(range(len(segs)), key=lambda i: min(segs[i]["span_px"]))
    breaks = []
    jumps = []
    for k in range(len(order) - 1):
        a_cal = segs[order[k]]
        b_cal = segs[order[k + 1]]
        gap0 = max(a_cal["span_px"])
        gap1 = min(b_cal["span_px"])
        if gap1 <= gap0:
            _flag(flags, "broken_segments_overlap", "warning", f"{what}: pixel spans of adjacent segments overlap ({gap0:.1f} >= {gap1:.1f}); check segment tick pixels")
        breaks.append([gap0, gap1])
        v_left = _fwd(a_cal["scale"], a_cal["a"], a_cal["b"], gap0)
        v_right = _fwd(b_cal["scale"], b_cal["a"], b_cal["b"], gap1)
        jumps.append([v_left, v_right])
        if abs(v_right - v_left) <= 1e-9 * max(abs(v_left), abs(v_right), 1.0):
            _flag(flags, "break_without_jump", "info", f"{what}: break near px {gap0:.0f}-{gap1:.0f} omits no data range (values continue across the gap)")
    all_px = [p for s in segs for p in s["span_px"]]
    all_val = [v for s in segs for v in s["span_value"]]
    _flag(flags, "broken_axis_detected", "info", f"{what}: broken axis with {len(segs)} segments and {len(breaks)} break(s); pixels inside a break gap are extrapolated from the nearer segment and flagged")
    out.update({
        "calibrated": True, "scale": "broken", "segments": segs, "break_px": breaks, "break_values": jumps,
        "anchors": sum(s["anchors"] for s in segs), "px_sigma": px_sigma,
        "span_px": [min(all_px), max(all_px)], "span_value": [min(all_val), max(all_val)],
        "direction": segs[0].get("direction"), "flags": flags,
        "residual_px_max": max(s["residual_px_max"] for s in segs),
        "residual_px_rms": max(s["residual_px_rms"] for s in segs),
    })
    return out


def _broken_segment_for(cal, px, what="axis"):
    """Pick the segment owning a pixel; gap/outside pixels use the nearest segment."""
    segs = cal.get("segments") or []
    if not segs:
        raise FigError(f"{what}: broken axis has no fitted segments")
    for i, s in enumerate(segs):
        lo, hi = min(s["span_px"]), max(s["span_px"])
        if lo <= px <= hi:
            return i, s, False
    best = None
    for i, s in enumerate(segs):
        lo, hi = min(s["span_px"]), max(s["span_px"])
        d = lo - px if px < lo else (px - hi if px > hi else 0.0)
        if best is None or d < best[0] - 1e-12:
            best = (d, i, s)
    _, i, s = best
    return i, s, True


def _broken_value_to_px(cal, value):
    segs = cal.get("segments") or []
    for s in segs:
        lo, hi = s["span_value"]
        if lo - 1e-12 <= value <= hi + 1e-12:
            return _inv(s["scale"], s["a"], s["b"], value)
    for pair in cal.get("break_values") or []:
        lo, hi = min(pair), max(pair)
        if lo - 1e-12 <= value <= hi + 1e-12:
            raise FigError(f"{cal.get('what', 'axis')}: value {value!r} lies inside an axis break (omitted range {lo:.6g}..{hi:.6g}); no pixel position exists")
    best = None
    for s in segs:
        lo, hi = s["span_value"]
        d = lo - value if value < lo else (value - hi if value > hi else 0.0)
        if best is None or d < best[0]:
            best = (d, s)
    d, s = best
    return _inv(s["scale"], s["a"], s["b"], value)


def calibrate_axis(axis, what="axis", px_sigma=DEFAULT_PX_SIGMA, tol_px=TOL_PX):
    """Fit pixel -> data mapping from tick anchors and discriminate linear vs log."""
    if not isinstance(axis, dict):
        raise FigError(f"{what}: expected an object with scale/ticks, got {type(axis).__name__}")
    declared = str(axis.get("scale", "auto")).strip().lower()
    if declared not in AXIS_KINDS:
        raise FigError(f"{what}: unknown scale {declared!r}; allowed: {', '.join(sorted(AXIS_KINDS))}")
    out = {
        "what": what, "label": axis.get("label"), "unit": axis.get("unit"),
        "declared_scale": declared, "px_sigma": px_sigma,
    }
    if declared == "broken":
        return _calibrate_broken(axis, what, out, px_sigma, tol_px)
    if declared == "categorical":
        cats = axis.get("categories")
        if not isinstance(cats, list) or not cats:
            raise FigError(f"{what}: categorical axis needs a non-empty 'categories' list")
        out.update({"scale": "categorical", "calibrated": True, "categories": [str(c) for c in cats], "flags": []})
        return out
    if declared == "index":
        out.update({"scale": "index", "calibrated": True, "categories": [], "flags": []})
        return out
    pxs, values = _read_ticks(axis, what)
    order = sorted(range(len(pxs)), key=lambda i: pxs[i])
    spx = [pxs[i] for i in order]
    sval = [values[i] for i in order]
    if len(set(spx)) != len(spx):
        raise FigError(f"{what}: two ticks share the same pixel position; remove the duplicate anchor")
    inc = all(sval[i] < sval[i + 1] for i in range(len(sval) - 1))
    dec = all(sval[i] > sval[i + 1] for i in range(len(sval) - 1))
    if len(sval) > 1 and not (inc or dec):
        raise FigError(
            f"{what}: tick labels are not monotonic along the axis pixels "
            f"{spx} -> {sval}; check tick order, orientation or a misread label"
        )
    flags = []
    if len(spx) < 2:
        _flag(flags, "insufficient_anchors", "error",
              f"{what}: only one tick anchor; a second tick or explicit pixel scale is required")
        out.update({"calibrated": False, "scale": None, "flags": flags, "ticks_px": spx, "ticks_value": sval})
        return out
    fits, errors = {}, {}
    fit_models = ["linear", "log10"]
    if declared in ("log2", "ln"):
        fit_models.append(declared)
    for model in fit_models:
        try:
            fits[model] = _fit_stats(model, spx, sval)
        except FigError as exc:
            errors[model] = str(exc)
    model = None
    if declared == "auto":
        if len(fits) < 2:
            model = "linear"
        elif len(spx) < 3:
            _flag(flags, "ambiguous_scale", "warning",
                  f"{what}: two tick anchors fit both a linear and a log10 axis exactly; "
                  f"supply a third tick or an explicit scale")
            out.update({"calibrated": False, "scale": None, "flags": flags, "fits": fits,
                        "ticks_px": spx, "ticks_value": sval})
            return out
        else:
            ranked = sorted(fits, key=lambda m: (fits[m]["residual_px_max"], 0 if m == "linear" else 1))
            best = ranked[0]
            second = ranked[1] if len(ranked) > 1 else None
            best_r = fits[best]["residual_px_max"]
            if best_r > tol_px:
                _flag(flags, "inconsistent_ticks", "error",
                      f"{what}: neither linear nor log10 fits all ticks within {tol_px} px "
                      f"(best {best}: {best_r:.2f} px); re-check tick pixels and labels")
                out.update({"calibrated": False, "scale": None, "flags": flags, "fits": fits,
                            "ticks_px": spx, "ticks_value": sval, "suspect_ticks": _suspects(spx, sval, best)})
                return out
            if second is not None and fits[second]["residual_px_max"] <= tol_px and abs(best_r - fits[second]["residual_px_max"]) < 0.05:
                _flag(flags, "ambiguous_scale", "warning",
                      f"{what}: linear and log10 fits are equally good (both <= {tol_px} px); declare the axis type")
                out.update({"calibrated": False, "scale": None, "flags": flags, "fits": fits,
                            "ticks_px": spx, "ticks_value": sval})
                return out
            model = best
            if second is not None and fits[second]["residual_px_max"] > max(3.0 * tol_px, 3.0 * best_r):
                _flag(flags, "scale_discriminated", "info",
                      f"{what}: {best} fits the ticks (max residual {best_r:.2f} px) far better than "
                      f"{second} ({fits[second]['residual_px_max']:.2f} px)")
    else:
        model = declared
        if model not in fits:
            raise FigError(f"{what}: declared scale {declared!r} cannot be fitted: {errors.get(model, 'tick labels must be positive on a log axis')}")
        if fits[model]["residual_px_max"] > tol_px:
            _flag(flags, "inconsistent_ticks", "warning",
                  f"{what}: declared {model} fit leaves max residual {fits[model]['residual_px_max']:.2f} px; "
                  f"check tick positions or labels")
            out["suspect_ticks"] = _suspects(spx, sval, model)
        other = "linear" if model in ("log10", "log2", "ln") else "log10"
        if other and other in fits and fits[model]["residual_px_max"] > max(3.0 * tol_px, 3.0 * fits[other]["residual_px_max"]):
            _flag(flags, "scale_conflict", "warning",
                  f"{what}: declared {model} but tick geometry fits {other} much better "
                  f"({fits[other]['residual_px_max']:.2f} px vs {fits[model]['residual_px_max']:.2f} px); verify the axis type")
    fit = fits[model]
    out.update({
        "calibrated": True, "scale": model, "a": fit["a"], "b": fit["b"], "anchors": len(spx),
        "residual_px_max": fit["residual_px_max"], "residual_px_rms": fit["residual_px_rms"],
        "residual_px": fit["residual_px"], "ticks_px": spx, "ticks_value": sval, "flags": flags,
        "span_value": [min(sval), max(sval)], "span_px": [min(spx), max(spx)],
        "direction": "increasing" if inc else "decreasing",
        "alternatives": {m: {"residual_px_max": fits[m]["residual_px_max"]} for m in fits if m != model},
    })
    return out


def px_to_value(cal, px):
    if not cal.get("calibrated"):
        raise FigError(f"{cal.get('what', 'axis')}: axis is not calibrated; cannot convert pixels")
    if cal.get("scale") in ("categorical", "index"):
        raise FigError(f"{cal.get('what', 'axis')}: axis has no numeric pixel calibration")
    p = parse_number(px, "pixel coordinate")
    if cal["scale"] == "broken":
        _, seg, _ = _broken_segment_for(cal, p, cal.get("what", "axis"))
        return _fwd(seg["scale"], seg["a"], seg["b"], p)
    return _fwd(cal["scale"], cal["a"], cal["b"], p)


def value_to_px(cal, value):
    if not cal.get("calibrated"):
        raise FigError(f"{cal.get('what', 'axis')}: axis is not calibrated; cannot locate values")
    if cal.get("scale") in ("categorical", "index"):
        raise FigError(f"{cal.get('what', 'axis')}: axis has no numeric pixel calibration")
    v = parse_number(value, "value")
    if cal["scale"] == "broken":
        return _broken_value_to_px(cal, v)
    return _inv(cal["scale"], cal["a"], cal["b"], v)


def value_with_sigma(cal, px, px_sigma=None):
    """Convert one pixel reading and propagate pixel + fit uncertainty."""
    s_px = cal.get("px_sigma", DEFAULT_PX_SIGMA) if px_sigma is None else float(px_sigma)
    if cal.get("scale") == "broken":
        p = parse_number(px, "pixel coordinate")
        idx, seg, extrap = _broken_segment_for(cal, p, cal.get("what", "axis"))
        sub = dict(seg)
        sub.setdefault("px_sigma", cal.get("px_sigma", DEFAULT_PX_SIGMA))
        sub["unit"] = cal.get("unit")
        sub["what"] = cal.get("what", "axis")
        info = value_with_sigma(sub, p, s_px)
        info["scale"] = "broken"
        info["segment"] = idx + 1
        info["in_break_gap"] = extrap
        return info
    v = px_to_value(cal, px)
    fit_px = cal.get("residual_px_rms", 0.0) if cal.get("anchors", 2) > 2 else 0.0
    total_px = math.sqrt(s_px * s_px + fit_px * fit_px)
    if cal["scale"] == "linear":
        slope = abs(cal["a"])
    else:
        slope = abs(cal["a"]) * math.log(BASE[cal["scale"]]) * abs(v)
    sigma = slope * total_px
    r = round_with_sigma(v, sigma)
    return {
        "value": v, "sigma": sigma, "rounded_value": r["value"], "rounded_sigma": r["sigma"],
        "decimals": r["decimals"], "px_sigma": total_px, "scale": cal["scale"], "unit": cal.get("unit"),
    }


def is_extrapolated(cal, px):
    if cal.get("scale") == "broken":
        p = parse_number(px, "pixel coordinate")
        for gap in cal.get("break_px") or []:
            if min(gap) < p < max(gap):
                return True
    span = cal.get("span_px")
    if not span:
        return False
    return px < span[0] or px > span[1]


_BAR_RE = re.compile(r"^([+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+))[ ]*([^0-9 ].*?)$")


def parse_scale_bar(bar, what="scale_bar", px_sigma=DEFAULT_PX_SIGMA):
    """Turn a scale bar (pixel length + printed label) into physical units per pixel."""
    if not isinstance(bar, dict):
        raise FigError(f"{what}: expected an object with px and label")
    px = parse_number(bar.get("px", bar.get("length_px")), f"{what} length in pixels")
    if px <= 0:
        raise FigError(f"{what}: pixel length must be positive, got {px}")
    label = bar.get("label")
    if not isinstance(label, str) or not label.strip():
        raise FigError(f"{what}: scale-bar label (for example '10 um') is required")
    norm = normalize_fullwidth(label).replace("\u00b5", "u").replace("\u03bc", "u").strip()
    m = _BAR_RE.match(norm)
    if not m:
        raise FigError(f"{what}: cannot parse scale-bar label {label!r}")
    length = float(m.group(1))
    if length <= 0:
        raise FigError(f"{what}: scale-bar length must be positive in {label!r}")
    unit = canonical_unit(m.group(2).strip())
    dim = UNIT_TABLE[unit][0]
    if dim != "length":
        raise FigError(f"{what}: label {label!r} is not a length unit")
    units_per_px = length / px
    sigma = units_per_px * (px_sigma / px)
    return {"what": what, "px": px, "label": label, "length": length, "unit": unit,
            "units_per_px": units_per_px, "sigma": sigma, "px_sigma": px_sigma}


def measure_with_scale(bar, px_len, item_label="object", to_unit=None):
    n = parse_number(px_len, f"{item_label} pixel length")
    if n <= 0:
        raise FigError(f"{item_label}: pixel length must be positive, got {n}")
    value = n * bar["units_per_px"]
    sigma = n * bar["sigma"] if bar.get("sigma") else 0.0
    unit = bar["unit"]
    out = {"item": item_label, "px": n, "value": value, "sigma": sigma, "unit": unit}
    if sigma > 0:
        r = round_with_sigma(value, sigma)
        out.update({"rounded_value": r["value"], "rounded_sigma": r["sigma"], "decimals": r["decimals"]})
    else:
        out.update({"rounded_value": round(value, 6), "rounded_sigma": 0.0, "decimals": 6})
    return out


def convert_errorbar(y_cal, center_px, top_px, bottom_px=None, what="error_bar"):
    """Convert error-bar cap pixels into data-space upper and lower errors."""
    c = parse_number(center_px, f"{what} centre pixel")
    t = parse_number(top_px, f"{what} top pixel")
    b = parse_number(bottom_px, f"{what} bottom pixel") if bottom_px is not None else None
    cv = px_to_value(y_cal, c)
    res = {"what": what, "center_px": c, "center_value": cv, "scale": y_cal.get("scale"), "flags": []}
    if y_cal.get("scale") == "linear":
        upper = abs(px_to_value(y_cal, t) - cv)
        lower = abs(px_to_value(y_cal, b) - cv) if b is not None else upper
        symmetric = abs(upper - lower) <= 1e-9 * max(upper, lower, 1.0)
        res.update({"upper": upper, "lower": lower, "symmetric": symmetric,
                    "upper_px": abs(t - c), "lower_px": abs(b - c) if b is not None else abs(t - c)})
        if not symmetric:
            _flag(res["flags"], "asymmetric_error", "info", f"{what}: caps are not symmetric in data units")
        return res
    tv = px_to_value(y_cal, t)
    bv = px_to_value(y_cal, b) if b is not None else None
    upper = abs(tv - cv)
    lower = abs(cv - bv) if bv is not None else upper
    res.update({"upper": upper, "lower": lower, "symmetric": False, "upper_value": tv, "lower_value": bv})
    _flag(res["flags"], "log_errorbar_asymmetric", "info",
          f"{what}: error bars on a log axis are asymmetric in data units; upper and lower are reported separately")
    return res
