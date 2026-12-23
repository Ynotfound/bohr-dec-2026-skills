"""Verify a result.json against the case contract and the reading sheet.

Checks preserve case_id, status vocabulary, required fields and answers,
evidence provenance for every numeric claim, honest undetermined entries, and
optionally re-computes claimed numbers from raw pixel readings.
"""
from __future__ import annotations

import math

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


def _answers_of(result):
    res = result.get("results")
    if isinstance(res, dict) and isinstance(res.get("answers"), list):
        return res["answers"], "results.answers"
    if isinstance(result.get("answers"), list):
        return result["answers"], "answers"
    return None, None


def _panel(report, pid):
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
    fit_px = float(info.get("residual_px_rms") or 0.0) if int(info.get("anchors") or 2) > 2 else 0.0
    total_px = math.sqrt(px_sigma * px_sigma + fit_px * fit_px)
    if info["scale"] == "linear":
        slope = abs(info["a"])
    else:
        base = {"log10": 10.0, "log2": 2.0, "ln": math.e}[info["scale"]]
        slope = abs(info["a"]) * math.log(base) * abs(value)
    return slope * total_px


def recompute_claim(report, req):
    """Recompute one claimed value from the calibrated figure report."""
    if not isinstance(req, dict):
        raise FigError("recompute spec must be an object with panel and kind")
    pid = req.get("panel")
    kind = str(req.get("kind") or "").strip()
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
                "source": f"panels[{pid}].series[{sname}].points[{idx}].{field}"}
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
    return row


def audit_result(result, case=None, report=None):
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
            if not str(ev.get("locator") or "").strip():
                _issue(issues, "evidence_locator_missing", path, f"evidence {eid!r} needs a locator (figure/panel/axis/caption position)")
            if not str(ev.get("figure") or ev.get("panel") or "").strip():
                _issue(issues, "evidence_figure_missing", path, f"evidence {eid!r} should name the figure or panel", "warning")
    elif isinstance(evidence_list, dict):
        for k, ev in evidence_list.items():
            if isinstance(ev, dict):
                evidence_index[k] = ev
    elif evidence_list is not None:
        _issue(issues, "bad_evidence", "evidence", "evidence must be a list or object of entries")
    answers, apath = _answers_of(result)
    required_answers = contract.get("required_answers") or []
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
            cls = ans.get("evidence_class")
            if cls not in EVIDENCE_CLASSES:
                _issue(issues, "bad_evidence_class", path, f"evidence_class {cls!r} must be one of {list(EVIDENCE_CLASSES)}")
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
            locator = str(ans.get("locator") or "").strip()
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
                if report is None:
                    _issue(issues, "recompute_without_report", path, "answer requests recompute but no figure report was supplied", "warning")
                else:
                    pid = req.get("panel") if isinstance(req, dict) else None
                    if pid in panel_error and panel_error[pid] and cls != "undetermined":
                        _issue(issues, "uncalibrated_source", path,
                               f"answer relies on panel {pid} which has unresolved error flag(s) {panel_error[pid]}; classify as undetermined or justify a workaround")
                    try:
                        got = recompute_claim(report, req)
                    except FigError as exc:
                        counts["recompute_failed"] += 1
                        _issue(issues, "recompute_failed", path, f"cannot recompute claim: {exc}")
                        got = None
                    if got is not None:
                        counts["recomputed"] += 1
                        rows.append(_compare_claim(ans, got, path, issues))
    for aid in required_answers:
        if aid not in seen_answers:
            _issue(issues, "required_answer_missing", "results.answers", f"required answer {aid!r} is missing")
    return _finish(issues, counts, rows)
