"""Verify a result.json against the case contract and the reading sheet.

Checks preserve case_id, status vocabulary, required fields and answers,
evidence provenance for every numeric claim, honest undetermined entries, and
optionally re-computes claimed numbers from raw pixel readings.
"""
from __future__ import annotations

import math
import re

from figio import FigError, canonical_unit, convert_delta, convert_unit, parse_number
from figcal import value_with_sigma

EVIDENCE_CLASSES = ("direct", "inferred", "undetermined")
STATUS_VALUES = ("success", "partial", "unable", "refused")
DEFAULT_REQUIRED_FIELDS = ("case_id", "status", "status_reason", "results", "evidence", "uncertainty", "missing")


def _issue(issues, code, path, message, severity="error"):
    issues.append({"code": code, "path": path, "message": message, "severity": severity})


def _finish(issues, counts, rows):
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    return {"ok": not errors, "issues": issues, "counts": counts, "recomputed": rows,
            "summary": {"errors": len(errors), "warnings": len(warnings)}}


_ANSWER_CLASS_SYNONYMS = {
    "direct": "direct", "printed": "direct", "read_directly": "direct", "direct_read": "direct",
    "stated": "direct", "explicit": "direct", "text": "direct",
    "inferred": "inferred", "estimated": "inferred", "derived": "inferred", "indirect": "inferred",
    "calibrated": "inferred", "inferred_from_pixels": "inferred", "measured": "inferred",
    "undetermined": "undetermined", "unknown": "undetermined", "uncertain": "undetermined",
    "unable": "undetermined", "not_determined": "undetermined", "indeterminate": "undetermined",
}


def _norm_cls(value):
    if not isinstance(value, str):
        return None
    return _ANSWER_CLASS_SYNONYMS.get(value.strip().lower().replace("-", "_").replace(" ", "_"))


def _answer_locator(ans):
    for key in ("locator", "location", "source", "where", "evidence_locator"):
        v = ans.get(key)
        if v not in (None, "") and str(v).strip():
            return str(v).strip()
    return ""


def _norm_answers(obj, path):
    if isinstance(obj, list):
        return obj, path
    if isinstance(obj, dict):
        out = []
        for k, v in obj.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("id", k)
                out.append(d)
        return out, path
    return None, None


def _answers_of(result):
    res = result.get("results")
    if isinstance(res, dict) and res.get("answers") is not None:
        lst, p = _norm_answers(res["answers"], "results.answers")
        if lst is not None:
            return lst, p
    if result.get("answers") is not None:
        lst, p = _norm_answers(result["answers"], "answers")
        if lst is not None:
            return lst, p
    return None, None


def _panel(report, pid):
    if not isinstance(report, dict):
        raise FigError("no figure report was supplied; only table_cell claims can be recomputed without one")
    for p in report.get("panels", []):
        if p.get("id") == pid:
            return p
    raise FigError(f"panel {pid!r} not found in the figure report")


def _find(rows, name, what, panel_id):
    for row in rows or []:
        if row.get("name") == name or row.get("item") == name:
            return row
    raise FigError(f"panel {panel_id}: {what} {name!r} not found")


def _sigma_for(info, value):
    if not info or not info.get("calibrated") or info.get("scale") in (None, "categorical", "index"):
        return 0.0
    px_sigma = float(info.get("px_sigma") or 0.5)
    if info.get("scale") == "broken":
        seg = None
        for s in info.get("segments") or []:
            lo, hi = s.get("span_value") or [None, None]
            if lo is not None and lo <= value <= hi:
                seg = s
                break
        if seg is None:
            return 0.0
        info = {"calibrated": True, "scale": seg.get("scale"), "a": seg.get("a"),
                "px_sigma": seg.get("px_sigma") or px_sigma,
                "residual_px_rms": seg.get("residual_px_rms"), "anchors": seg.get("anchors", 3)}
    fit_px = float(info.get("residual_px_rms") or 0.0) if int(info.get("anchors") or 2) > 2 else 0.0
    total_px = math.sqrt(px_sigma * px_sigma + fit_px * fit_px)
    if info["scale"] == "linear":
        slope = abs(info["a"])
    else:
        base = {"log10": 10.0, "log2": 2.0, "ln": math.e}[info["scale"]]
        slope = abs(info["a"]) * math.log(base) * abs(value)
    return slope * total_px


def _recompute_table_cell(req, tables):
    if tables is None:
        raise FigError("table_cell recompute needs the case tables (pass tables=... to audit_result or --tables on the CLI)")
    from figtable import as_table, find_cell
    tname = req.get("table")
    pool = tables
    table = None
    if isinstance(pool, dict):
        if tname is not None and str(tname) in pool:
            table = as_table(pool[str(tname)], name=str(tname))
        elif tname is None and len(pool) == 1:
            k = next(iter(pool))
            table = as_table(pool[k], name=str(k))
        elif tname is not None:
            raise FigError(f"table {tname!r} not found in tables {sorted(map(str, pool))}")
        else:
            raise FigError(f"recompute spec needs 'table'; available: {sorted(map(str, pool))}")
    elif isinstance(pool, (list, tuple)):
        if tname is None:
            if len(pool) != 1:
                raise FigError("recompute spec needs 'table' when several tables are supplied")
            table = as_table(pool[0])
        else:
            try:
                idx = int(tname)
            except (TypeError, ValueError):
                idx = None
            if idx is not None and 0 <= idx < len(pool):
                table = as_table(pool[idx], name=str(tname))
            else:
                hits = [t for t in pool if isinstance(t, dict) and str(t.get("name")) == str(tname)]
                if len(hits) == 1:
                    table = as_table(hits[0], name=str(tname))
                else:
                    raise FigError(f"table {tname!r} not found among {len(pool)} tables")
    else:
        table = as_table(pool, name=str(tname) if tname is not None else None)
    if tname is not None and isinstance(table, dict):
        table["name"] = str(tname)
    hit = find_cell(table, req.get("row"), req.get("col"))
    parsed = hit["parsed"]
    field = str(req.get("field", "value")).strip().lower()
    if parsed.get("missing"):
        raise FigError(f"{hit['locator']}: cell is a missing-data marker ({hit['raw']!r})")
    unit = parsed.get("unit_canonical") or parsed.get("unit")
    if field == "value":
        if parsed.get("interval") is not None:
            lo, hi = parsed["interval"]
            return {"kind": "number", "value": (lo + hi) / 2.0, "sigma": abs(hi - lo) / 2.0,
                    "unit": unit, "source": hit["locator"] + " (interval midpoint)"}
        if parsed.get("value") is None:
            raise FigError(f"{hit['locator']}: cell {hit['raw']!r} has no numeric value")
        return {"kind": "number", "value": parsed["value"], "sigma": parsed.get("sigma") or 0.0,
                "unit": unit, "span_value": parsed.get("interval"), "source": hit["locator"]}
    if field == "sigma":
        if parsed.get("sigma") is None:
            raise FigError(f"{hit['locator']}: cell {hit['raw']!r} carries no sigma")
        return {"kind": "number", "value": parsed["sigma"], "sigma": 0.0, "unit": unit,
                "source": hit["locator"] + " (sigma)"}
    if field in ("lo", "low", "lower", "hi", "high", "upper"):
        if parsed.get("interval") is None:
            raise FigError(f"{hit['locator']}: cell {hit['raw']!r} carries no interval")
        lo, hi = parsed["interval"]
        v = lo if field in ("lo", "low", "lower") else hi
        return {"kind": "number", "value": v, "sigma": 0.0, "unit": unit,
                "source": hit["locator"] + f" (interval {field})"}
    raise FigError("table_cell field must be value, sigma, lo or hi")


def recompute_claim(report, req, tables=None):
    """Recompute one claimed value from the calibrated figure report or case tables."""
    if not isinstance(req, dict):
        raise FigError("recompute spec must be an object with panel and kind")
    pid = req.get("panel")
    kind = str(req.get("kind") or "").strip()
    if kind == "table_cell":
        return _recompute_table_cell(req, tables)
    panel = _panel(report, pid)
    if kind == "axis_scale":
        axis = req.get("axis", "y_axis")
        info = panel["axes"].get(axis)
        if not info:
            raise FigError(f"panel {pid} has no {axis}")
        if info.get("scale") is None:
            raise FigError(f"panel {pid} {axis} scale could not be determined")
        return {"kind": "label", "value": info["scale"], "unit": None, "sigma": 0.0,
                "source": f"panels[{pid}].axes.{axis}.scale"}
    if kind == "axis_value":
        axis = req.get("axis", "y_axis")
        info = panel["axes"].get(axis)
        if not info or not info.get("calibrated"):
            raise FigError(f"panel {pid} {axis} is not calibrated")
        px = parse_number(req.get("px"), "pixel coordinate")
        v = value_with_sigma(info, px)
        return {"kind": "number", "value": v["value"], "sigma": v["sigma"], "unit": info.get("unit"),
                "span_value": info.get("span_value"),
                "source": f"panels[{pid}].axes.{axis} at px={px}"}
    if kind == "bar":
        bar = _find(panel["bars"], req.get("name"), "bar", pid)
        if bar.get("value") is None:
            raise FigError(f"panel {pid} bar {req.get('name')!r} has no calibrated value")
        return {"kind": "number", "value": bar["value"], "sigma": bar.get("sigma") or 0.0, "unit": bar.get("unit"),
                "source": f"panels[{pid}].bars[{req.get('name')}].value"}
    if kind == "bar_error":
        bound = req.get("bound", "upper")
        bar = _find(panel["bars"], req.get("name"), "bar", pid)
        eb = bar.get("error_bar")
        if not eb or eb.get(bound) is None:
            raise FigError(f"panel {pid} bar {req.get('name')!r} has no error bar {bound}")
        return {"kind": "number", "value": eb[bound], "sigma": 0.0, "unit": eb.get("unit") or bar.get("unit"),
                "source": f"panels[{pid}].bars[{req.get('name')}].error_bar.{bound}"}
    if kind == "scale_measure":
        meas = _find(panel["measurements"], req.get("item"), "measurement", pid)
        if meas.get("value") is None:
            raise FigError(f"panel {pid} measurement {req.get('item')!r} has no value")
        return {"kind": "number", "value": meas["value"], "sigma": meas.get("sigma") or 0.0, "unit": meas.get("unit"),
                "source": f"panels[{pid}].measurements[{req.get('item')}]"}
    if kind in ("peak", "trend", "point"):
        sname = req.get("series")
        series = _find(panel["series"], sname, "series", pid)
        if kind == "trend":
            trend = (series.get("summary") or {}).get("trend") or {}
            if trend.get("label") in (None, "undetermined"):
                raise FigError(f"panel {pid} series {sname!r} trend is undetermined")
            return {"kind": "label", "value": trend["label"], "unit": None, "sigma": 0.0,
                    "source": f"panels[{pid}].series[{sname}].summary.trend.label"}
        if kind == "peak":
            peaks = (series.get("summary") or {}).get("peaks") or []
            rank = int(req.get("rank", 1))
            if rank < 1 or rank > len(peaks):
                raise FigError(f"panel {pid} series {sname!r} has {len(peaks)} peak(s); rank {rank} not available")
            pk = peaks[rank - 1]
            field = req.get("field", "x")
            if field not in ("x", "y"):
                raise FigError("peak field must be 'x' or 'y'")
            axis_key = "x_axis" if field == "x" else ("y2_axis" if series.get("axis") == "y2_axis" else "y_axis")
            info = panel["axes"].get(axis_key)
            return {"kind": "number", "value": pk[field], "sigma": _sigma_for(info, pk[field]),
                    "unit": info.get("unit") if info else None,
                    "span_value": info.get("span_value") if info else None,
                    "source": f"panels[{pid}].series[{sname}].summary.peaks[{rank - 1}].{field}"}
        pts = series.get("points") or []
        if not pts:
            raise FigError(f"panel {pid} series {sname!r} has no extracted points")
        try:
            idx = int(req.get("index", -1))
        except (TypeError, ValueError):
            raise FigError(f"panel {pid} series {sname!r}: point index must be an integer")
        if idx < 0:
            idx += len(pts)
        if idx < 0 or idx >= len(pts):
            raise FigError(f"panel {pid} series {sname!r}: point index out of range (0..{len(pts) - 1})")
        field = req.get("field", "y")
        if field not in ("x", "y"):
            raise FigError("point field must be 'x' or 'y'")
        pt = pts[idx]
        axis_key = "x_axis" if field == "x" else ("y2_axis" if series.get("axis") == "y2_axis" else "y_axis")
        info = panel["axes"].get(axis_key)
        return {"kind": "number", "value": pt[field], "sigma": pt.get(f"{field}_sigma") or 0.0,
                "unit": info.get("unit") if info else None,
                "span_value": info.get("span_value") if info else None,
                "source": f"panels[{pid}].series[{sname}].points[{idx}].{field}"}
    if kind in ("correlation", "fit"):
        sname = req.get("series")
        series = _find(panel["series"], sname, "series", pid)
        summary = series.get("summary") or {}
        if kind == "correlation":
            corr = summary.get("correlation") or {}
            field = req.get("field", "pearson_r")
            if field not in ("pearson_r", "r", "n"):
                raise FigError("correlation field must be 'pearson_r', 'r' or 'n'")
            if corr.get(field) is None:
                raise FigError(f"panel {pid} series {sname!r} correlation is undetermined")
            return {"kind": "number", "value": corr[field], "sigma": 0.0,
                    "unit": "1" if field != "n" else None,
                    "source": f"panels[{pid}].series[{sname}].summary.correlation.{field}"}
        fit = summary.get("linear_fit")
        if not fit:
            raise FigError(f"panel {pid} series {sname!r} has no linear fit (need at least 3 points with x variance)")
        field = req.get("field", "slope")
        if field not in ("slope", "intercept", "r2"):
            raise FigError("fit field must be 'slope', 'intercept' or 'r2'")
        return {"kind": "number", "value": fit[field], "sigma": 0.0, "unit": None,
                "source": f"panels[{pid}].series[{sname}].summary.linear_fit.{field}"}
    if kind == "box":
        box = _find(panel.get("boxes") or [], req.get("name"), "box", pid)
        field = req.get("field", "median")
        if field not in ("median", "q1", "q3", "iqr", "whisker_low", "whisker_high"):
            raise FigError("box field must be median, q1, q3, iqr, whisker_low or whisker_high")
        if box.get(field) is None:
            raise FigError(f"panel {pid} box {req.get('name')!r} has no {field}")
        sig = box.get(f"{field}_sigma")
        return {"kind": "number", "value": box[field], "sigma": sig if sig is not None else 0.0,
                "unit": box.get("unit"),
                "source": f"panels[{pid}].boxes[{req.get('name')}].{field}"}
    if kind in ("heatmap_cell", "heatmap_stat"):
        hm = panel.get("heatmap")
        if not hm:
            raise FigError(f"panel {pid} has no heatmap")
        if kind == "heatmap_cell":
            row, col = str(req.get("row")), str(req.get("col"))
            cell = next((c for c in hm.get("cells") or [] if str(c.get("row")) == row and str(c.get("col")) == col), None)
            if cell is None:
                raise FigError(f"panel {pid} heatmap cell ({row}, {col}) was not recorded")
            if cell.get("value") is None:
                raise FigError(f"panel {pid} heatmap cell ({row}, {col}) has no calibrated value")
            return {"kind": "number", "value": cell["value"], "sigma": cell.get("sigma") or 0.0,
                    "unit": cell.get("unit"),
                    "source": f"panels[{pid}].heatmap.cells[{row},{col}].value"}
        summary = hm.get("summary")
        if not summary:
            raise FigError(f"panel {pid} heatmap has no summary")
        field = req.get("field", "max")
        if field not in ("min", "max", "mean"):
            raise FigError("heatmap_stat field must be 'min', 'max' or 'mean'")
        val = summary.get(field)
        if val is None:
            raise FigError(f"panel {pid} heatmap summary has no {field}")
        if isinstance(val, dict):
            return {"kind": "number", "value": val["value"], "sigma": val.get("sigma") or 0.0,
                    "unit": hm.get("unit"),
                    "source": f"panels[{pid}].heatmap.summary.{field}.value"}
        return {"kind": "number", "value": val, "sigma": 0.0, "unit": hm.get("unit"),
                "source": f"panels[{pid}].heatmap.summary.{field}"}
    raise FigError(f"unknown recompute kind {kind!r}")


def _claimed_number(ans):
    v = ans.get("value")
    if isinstance(v, bool) or v is None:
        raise FigError("claimed value is not numeric")
    return parse_number(v, "claimed value")


def _compare_claim(ans, got, path, issues):
    row = {"path": path, "id": ans.get("id"), "source": got["source"], "recomputed": got["value"],
           "recomputed_sigma": got.get("sigma"), "unit": got.get("unit"), "ok": True}
    if got["kind"] == "label":
        claimed = str(ans.get("value"))
        row["claimed"] = claimed
        if claimed != str(got["value"]):
            row["ok"] = False
            _issue(issues, "recompute_mismatch", path, f"claimed label {claimed!r} differs from recomputed {got['value']!r}")
        return row
    try:
        claimed = _claimed_number(ans)
    except FigError as exc:
        row["ok"] = False
        _issue(issues, "non_numeric_claim", path, f"cannot compare claim with a recomputed number: {exc}")
        return row
    unit_ans = ans.get("unit")
    unit_got = got.get("unit")
    unc = ans.get("uncertainty") if isinstance(ans.get("uncertainty"), dict) else {}
    sigma_ans = unc.get("sigma", ans.get("sigma"))
    claimed_c, sig_c = claimed, (float(sigma_ans) if isinstance(sigma_ans, (int, float)) and not isinstance(sigma_ans, bool) else 0.0)
    if unit_ans not in (None, "") and unit_got not in (None, ""):
        try:
            if canonical_unit(unit_ans) != canonical_unit(unit_got):
                claimed_c, _ = convert_unit(claimed_c, unit_ans, unit_got, what="claimed value")
                if sig_c:
                    sig_c, _ = convert_delta(sig_c, unit_ans, unit_got, what="claimed uncertainty")
        except FigError as exc:
            row["ok"] = False
            row["claimed"] = claimed
            _issue(issues, "unit_incompatible", path, f"claim in {unit_ans!r} cannot be compared with recomputed value in {unit_got!r}: {exc}")
            return row
    expected = float(got["value"])
    exp_sigma = float(got.get("sigma") or 0.0)
    tol = max(2.5 * max(exp_sigma, sig_c), 0.005 * abs(expected), 1e-9)
    diff = abs(claimed_c - expected)
    row.update({"claimed": claimed, "claimed_in_source_unit": claimed_c, "tolerance": tol, "diff": diff, "ok": diff <= tol})
    if diff > tol:
        _issue(issues, "recompute_mismatch", path,
               f"claimed {claimed:g} {unit_ans or ''} differs from recomputed {expected:.6g} {unit_got or ''} by {diff:.4g} (tolerance {tol:.4g})")
    span = got.get("span_value")
    if isinstance(span, (list, tuple)) and len(span) == 2 and all(isinstance(s, (int, float)) for s in span):
        lo, hi = min(span), max(span)
        if claimed_c < lo - exp_sigma or claimed_c > hi + exp_sigma:
            _issue(issues, "extrapolated_claim", path,
                   f"claimed {claimed:g} lies outside the tick-anchor span [{lo:.6g}, {hi:.6g}] of {got['source']}; value is extrapolated", "warning")
    return row


def audit_result(result, case=None, report=None, tables=None):
    """Audit one result.json. Returns a deterministic audit report dict."""
    issues = []
    counts = {"answers": 0, "with_evidence": 0, "direct": 0, "inferred": 0, "undetermined": 0,
              "recomputed": 0, "recompute_failed": 0}
    rows = []
    if not isinstance(result, dict):
        _issue(issues, "bad_result", "$", "result.json must be a JSON object")
        return _finish(issues, counts, rows)
    contract = {}
    if isinstance(case, dict):
        if isinstance(case.get("output_contract"), dict):
            contract = case["output_contract"]
        case_id = case.get("case_id")
        if case_id is not None and result.get("case_id") != case_id:
            _issue(issues, "case_id_mismatch", "case_id",
                   f"result case_id {result.get('case_id')!r} does not match case case_id {case_id!r}")
    if not str(result.get("case_id") or "").strip():
        _issue(issues, "missing_case_id", "case_id", "case_id is required to preserve the input identity")
    required = contract.get("required_fields") or list(DEFAULT_REQUIRED_FIELDS)
    for field in required:
        if field not in result:
            _issue(issues, "missing_field", field, f"required top-level field {field!r} is missing")
    allowed_status = tuple(contract.get("status_values") or STATUS_VALUES)
    status = result.get("status")
    if status not in allowed_status:
        _issue(issues, "bad_status", "status", f"status {status!r} is not one of {list(allowed_status)}")
    elif status != "success" and not str(result.get("status_reason") or "").strip():
        _issue(issues, "missing_status_reason", "status_reason", f"status {status!r} needs a non-empty status_reason")
    evidence_index = {}
    evidence_list = result.get("evidence")
    if isinstance(evidence_list, list):
        for i, ev in enumerate(evidence_list):
            path = f"evidence[{i}]"
            if not isinstance(ev, dict):
                _issue(issues, "bad_evidence", path, "evidence entry must be an object")
                continue
            eid = ev.get("id")
            if not str(eid or "").strip():
                _issue(issues, "evidence_id_missing", path, "evidence entry needs an id")
                continue
            if eid in evidence_index:
                _issue(issues, "evidence_id_duplicate", path, f"duplicate evidence id {eid!r}")
            evidence_index[eid] = ev
            ev_loc = ev.get("locator") or ev.get("location") or ev.get("source") or ev.get("where") or ""
            if not str(ev_loc).strip():
                _issue(issues, "evidence_locator_missing", path, f"evidence {eid!r} needs a locator (figure/panel/axis/caption position)")
            if not str(ev.get("figure") or ev.get("figure_id") or ev.get("panel") or ev.get("source") or "").strip():
                _issue(issues, "evidence_figure_missing", path, f"evidence {eid!r} should name the figure or panel", "warning")
    elif isinstance(evidence_list, dict):
        for k, ev in evidence_list.items():
            if isinstance(ev, dict):
                evidence_index[k] = ev
    elif evidence_list is not None:
        _issue(issues, "bad_evidence", "evidence", "evidence must be a list or object of entries")
    answers, apath = _answers_of(result)
    required_answers = contract.get("required_answers") or []
    if not required_answers and isinstance(case, dict) and isinstance(case.get("questions"), list):
        required_answers = [q.get("id") for q in case["questions"]
                            if isinstance(q, dict) and str(q.get("id") or "").strip()]
    required_set = {str(x) for x in required_answers}
    seen_answers = set()
    panel_error = {}
    if report is not None:
        for p in report.get("panels", []):
            panel_error[p["id"]] = [f["code"] for f in p.get("flags", []) if f["severity"] == "error"]
    if answers is None:
        if required_answers:
            _issue(issues, "answers_missing", "results.answers", "case requires answers but no answers list was found (results.answers or answers)")
    else:
        for i, ans in enumerate(answers):
            path = f"{apath}[{i}]"
            if not isinstance(ans, dict):
                _issue(issues, "bad_answer", path, "answer must be an object")
                continue
            counts["answers"] += 1
            aid = ans.get("id")
            if not str(aid or "").strip():
                _issue(issues, "answer_id_missing", path, "answer needs an id")
            else:
                if aid in seen_answers:
                    _issue(issues, "answer_id_duplicate", path, f"duplicate answer id {aid!r}")
                seen_answers.add(aid)
                path = f"{apath}[{aid}]"
                if required_set and str(aid) not in required_set:
                    _issue(issues, "unexpected_answer_id", path, f"answer id {aid!r} is not listed in required_answers", "warning")
            if "uncertainty" in ans and not isinstance(ans.get("uncertainty"), dict):
                _issue(issues, "bad_answer_uncertainty", path, "answer uncertainty must be an object (e.g. {sigma, unit, note})", "warning")
            cls_raw = ans.get("evidence_class")
            cls = _norm_cls(cls_raw)
            if cls not in EVIDENCE_CLASSES:
                _issue(issues, "bad_evidence_class", path, f"evidence_class {cls_raw!r} must be one of {list(EVIDENCE_CLASSES)} (synonyms such as printed/estimated/unknown are accepted)")
            elif cls == "undetermined":
                counts["undetermined"] += 1
            elif cls == "direct":
                counts["direct"] += 1
            else:
                counts["inferred"] += 1
            ev_ids = ans.get("evidence")
            if isinstance(ev_ids, str):
                ev_ids = [ev_ids]
            ev_ids = [e for e in (ev_ids or []) if isinstance(e, str)]
            locator = _answer_locator(ans)
            if ev_ids or locator:
                counts["with_evidence"] += 1
            else:
                _issue(issues, "missing_evidence", path, "answer needs at least one evidence id or a locator")
            for eid in ev_ids:
                if eid not in evidence_index:
                    _issue(issues, "unknown_evidence_id", path, f"evidence id {eid!r} is not defined in the evidence list")
                elif cls == "direct":
                    ev = evidence_index[eid]
                    if not str(ev.get("text") or ev.get("quote") or "").strip():
                        _issue(issues, "direct_without_text", path, f"direct-read answer cites evidence {eid!r} that has no printed text/quote")
            if cls == "undetermined":
                if ans.get("value") not in (None, ""):
                    _issue(issues, "fabricated_undetermined", path, "undetermined answers must leave value empty/null, not state a number")
                if not str(ans.get("reason") or "").strip():
                    _issue(issues, "undetermined_without_reason", path, "undetermined answers need a reason")
            else:
                if "value" not in ans:
                    _issue(issues, "missing_value", path, "non-undetermined answer needs a value")
                else:
                    v = ans.get("value")
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        if ans.get("unit") in (None, ""):
                            _issue(issues, "missing_unit", path, "numeric answer needs an explicit unit ('1' or 'a.u.' when dimensionless)")
                if ans.get("unit") not in (None, ""):
                    try:
                        canonical_unit(ans.get("unit"))
                    except FigError as exc:
                        _issue(issues, "unknown_unit", path, str(exc))
            req = ans.get("recompute")
            if req is not None:
                kind_req = str(req.get("kind") or "").strip() if isinstance(req, dict) else ""
                if report is None and not (kind_req == "table_cell" and tables is not None):
                    _issue(issues, "recompute_without_report", path, "answer requests recompute but no figure report was supplied", "warning")
                else:
                    pid = req.get("panel") if isinstance(req, dict) else None
                    if pid in panel_error and panel_error[pid] and cls != "undetermined":
                        _issue(issues, "uncalibrated_source", path,
                               f"answer relies on panel {pid} which has unresolved error flag(s) {panel_error[pid]}; classify as undetermined or justify a workaround")
                    loc_txt = _answer_locator(ans)
                    if pid and loc_txt:
                        mentioned = re.findall(r"panel\s+([A-Za-z0-9_-]+)", loc_txt, flags=re.IGNORECASE)
                        if mentioned and str(pid).lower() not in [m.lower() for m in mentioned]:
                            _issue(issues, "locator_panel_mismatch", path,
                                   f"locator mentions panel(s) {mentioned} but recompute uses panel {pid!r}", "warning")
                    try:
                        got = recompute_claim(report, req, tables=tables)
                    except FigError as exc:
                        counts["recompute_failed"] += 1
                        _issue(issues, "recompute_failed", path, f"cannot recompute claim: {exc}")
                        got = None
                    if got is not None:
                        counts["recomputed"] += 1
                        rows.append(_compare_claim(ans, got, path, issues))
    answer_list = answers if isinstance(answers, list) else []
    numeric_claims = [a for a in answer_list if isinstance(a, dict)
                      and a.get("evidence_class") != "undetermined"
                      and isinstance(a.get("value"), (int, float)) and not isinstance(a.get("value"), bool)]
    uncertainty = result.get("uncertainty")
    if uncertainty is None or uncertainty == [] or uncertainty == {}:
        if numeric_claims:
            _issue(issues, "uncertainty_missing", "uncertainty", "result has numeric claims but no uncertainty section", "warning")
    elif isinstance(uncertainty, list):
        for i, u in enumerate(uncertainty):
            if not isinstance(u, dict):
                _issue(issues, "bad_uncertainty", f"uncertainty[{i}]", "uncertainty entry must be an object")
    elif not isinstance(uncertainty, dict):
        _issue(issues, "bad_uncertainty", "uncertainty", "uncertainty must be a list of objects or an object")
    changes = result.get("changes")
    if changes is None:
        _issue(issues, "changes_missing", "changes", "result should record a changes/version list", "warning")
    elif not isinstance(changes, list) or not changes or any(not isinstance(c, dict) for c in changes):
        _issue(issues, "bad_changes", "changes", "changes must be a non-empty list of objects")
    missing = result.get("missing")
    if missing is not None:
        if not isinstance(missing, list) and not isinstance(missing, dict):
            _issue(issues, "bad_missing", "missing", "missing must be a list of entries or an object")
        elif isinstance(missing, list):
            for i, m in enumerate(missing):
                if not isinstance(m, dict):
                    _issue(issues, "bad_missing", f"missing[{i}]", "missing entry must be an object")
                elif not str(m.get("what") or "").strip():
                    _issue(issues, "missing_entry_incomplete", f"missing[{i}]", "missing entry should state what is missing", "warning")
    verification = result.get("verification")
    pre_issue_count = len(issues)
    if verification is None:
        _issue(issues, "verification_missing", "verification", "result should record a verification block", "warning")
    elif not isinstance(verification, dict):
        _issue(issues, "bad_verification", "verification", "verification must be an object")
    elif verification.get("ok") is True:
        pre_errors = [i for i in issues if i["severity"] == "error"]
        if pre_errors:
            _issue(issues, "verification_inconsistent", "verification", f"verification claims ok=true but {len(pre_errors)} error-level issue(s) were found")
        vc = verification.get("checked")
        if isinstance(vc, (int, float)) and not isinstance(vc, bool) and vc != counts["answers"]:
            _issue(issues, "verification_count_mismatch", "verification", f"verification.checked={vc} does not equal answered count {counts['answers']}", "warning")
        vr = verification.get("recomputed")
        if isinstance(vr, (int, float)) and not isinstance(vr, bool) and vr != counts["recomputed"]:
            _issue(issues, "verification_recomputed_mismatch", "verification", f"verification.recomputed={vr} does not equal recomputed count {counts['recomputed']}", "warning")
        vi = verification.get("issues")
        if isinstance(vi, (int, float)) and not isinstance(vi, bool) and vi != pre_issue_count:
            _issue(issues, "verification_issues_mismatch", "verification", f"verification.issues={vi} does not equal the {pre_issue_count} issue(s) found before verification", "warning")
    for aid in required_answers:
        if aid not in seen_answers:
            _issue(issues, "required_answer_missing", "results.answers", f"required answer {aid!r} is missing")
    return _finish(issues, counts, rows)
