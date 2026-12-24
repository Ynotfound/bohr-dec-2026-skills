"""Command line entry point for the reading-figures skill.

Commands:
  read <sheet.json> [--out report.json] [--panel ID] [--window N] [--prominence F] [--rdp F] [--px-sigma F]
  synth <outdir>
  scan <image.png> --x-labels a,b,c --y-labels lo,...,hi [--x-scale auto] [--y-scale auto] [--out scan.json]
  baseline <sheet.json> [--out baseline.json]
  audit <result.json> --case case.json [--sheet sheet.json] [--tables NAME=FILE] [--out audit.json]
  probe <image.png> [--out probe.json]
  frames <image.png> [--out frames.json]
  ticks <image.png> --side bottom|top|left|right [--panel N | --rect x0,y0,x1,y1] [--out ticks.json]
  crop <image.png> --box x0,y0,x1,y1 --out crop.png [--scale 2]
  ascii <image.png> [--cols 100] [--box x0,y0,x1,y1] [--ink-only 1]
  digitize <image.png> --kind line|scatter|bar|box|heatmap|scalebar [--panel N] [--sheet sheet.json --panel-id ID]
  tables <table-file> [--format auto] [--out tables.json]
  tablecell <table-file> --row ROW [--col COL] [--out cell.json]
  case [--input DIR] [--work DIR] [--case FILE]
  extract <file.pdf|image> --out DIR [--limit 20]
  export <report.json> --out readings.csv [--panel ID]
  demo <outdir>
  demo2 <outdir>
  demo3 <outdir>

Exit codes: 0 ok, 2 readable input error, 3 audit or demo self-check found error-level issues.
"""
from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from figio import FigError, load_json, parse_number, round_with_sigma, write_json
from figscan import (
    naive_frame_calibration, read_png, render_synthetic_chart, scan_chart,
    synthetic_y, write_gray_png,
)
from figread import find_peaks, read_sheet
from figaudit import _sigma_for, audit_result
import figextra
import figcmds


def parse_args(argv):
    positional, opts = [], {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            key = a[2:]
            if "=" in key:
                k, v = key.split("=", 1)
                opts[k] = v
            else:
                if i + 1 >= len(argv):
                    raise FigError(f"option --{key} needs a value")
                opts[key] = argv[i + 1]
                i += 1
        else:
            positional.append(a)
        i += 1
    return positional, opts


ALLOWED_OPTS = {
    "read": {"out", "panel", "px-sigma", "window", "prominence", "rdp"},
    "synth": set(),
    "scan": {"x-labels", "y-labels", "x-scale", "y-scale", "px-sigma", "out"},
    "audit": {"case", "sheet", "tables", "out"},
    "baseline": {"out"},
    "demo": set(),
    "demo2": set(),
    "export": {"out", "panel"},
}
for _c, _a in figcmds.ALLOWED_OPTS.items():
    ALLOWED_OPTS.setdefault(_c, set()).update(_a)


def _validate_opts(cmd, opts):
    allowed = ALLOWED_OPTS.get(cmd, set())
    extra = sorted(k for k in opts if k not in allowed)
    if extra:
        bad = ", ".join("--" + k for k in extra)
        ok_list = ", ".join("--" + k for k in sorted(allowed)) or "none"
        raise FigError(f"{cmd}: unknown option(s) {bad}; allowed: {ok_list}")


def cmd_read(args):
    pos, opts = parse_args(args)
    _validate_opts("read", opts)
    if not pos:
        raise FigError("usage: read <sheet.json> [--out report.json]")
    sheet = load_json(pos[0], "reading sheet")
    options = {}
    for key, opt in (("px_sigma", "px-sigma"), ("smooth_window", "window"),
                     ("min_prominence_rel", "prominence"), ("rdp_tol", "rdp")):
        if opt in opts:
            options[key] = opts[opt]
    report = read_sheet(sheet, options)
    if opts.get("panel"):
        keep = opts["panel"]
        panel = next((p for p in report["panels"] if p["id"] == keep), None)
        if panel is None:
            raise FigError(f"panel {keep!r} not found; available: {[p['id'] for p in report['panels']]}")
        report["panels"] = [panel]
    if opts.get("out"):
        write_json(opts["out"], report)
    print(f"status={report['status']} panels={report['counts']['panels']} warnings={report['counts']['warnings']} errors={report['counts']['errors']}")
    for p in report["panels"]:
        codes = sorted({f["code"] for f in p["flags"]})
        print(f"  panel {p['id']} [{p['kind']}] status={p['status']} flags={','.join(codes) or '-'}")
    return 0


def cmd_synth(args):
    pos, opts = parse_args(args)
    _validate_opts("synth", opts)
    if not pos:
        raise FigError("usage: synth <outdir>")
    out = Path(pos[0])
    out.mkdir(parents=True, exist_ok=True)
    gray, spec = render_synthetic_chart()
    png = out / "synthetic_spectrum.png"
    write_gray_png(png, spec["width"], spec["height"], gray)
    write_json(out / "synthetic_spec.json", spec)
    print(f"wrote {png.name} ({spec['width']}x{spec['height']}) and synthetic_spec.json (fictional synthetic chart)")
    return 0


def cmd_scan(args):
    pos, opts = parse_args(args)
    _validate_opts("scan", opts)
    if not pos:
        raise FigError("usage: scan <image.png> --x-labels 400,450 --y-labels 0.1,1,10 [--out scan.json]")
    for need in ("x-labels", "y-labels"):
        if need not in opts:
            raise FigError(f"scan: --{need} is required (visible tick labels in reading order)")
    x_labels = [s.strip() for s in opts["x-labels"].split(",") if s.strip()]
    y_labels = [s.strip() for s in opts["y-labels"].split(",") if s.strip()]
    try:
        px_sigma = float(opts.get("px-sigma", 0.5))
    except (TypeError, ValueError):
        raise FigError("scan: --px-sigma must be a number")
    if not math.isfinite(px_sigma) or px_sigma <= 0:
        raise FigError("scan: --px-sigma must be finite and > 0")
    img = read_png(pos[0])
    result = scan_chart(img, x_labels, y_labels, x_scale=opts.get("x-scale", "auto"),
                        y_scale=opts.get("y-scale", "auto"), px_sigma=px_sigma)
    if opts.get("out"):
        write_json(opts["out"], result)
    print(f"image={img.get('source')} frame={result['frame']} x_scale={result['x_axis']['scale']} "
          f"y_scale={result['y_axis']['scale']} trace_points={len(result['trace'])}")
    return 0


def cmd_audit(args):
    pos, opts = parse_args(args)
    _validate_opts("audit", opts)
    if not pos:
        raise FigError("usage: audit <result.json> --case case.json [--sheet sheet.json] [--tables NAME=FILE] [--out audit.json]")
    if "case" not in opts:
        raise FigError("audit: --case is required")
    result = load_json(pos[0], "result.json")
    case = load_json(opts["case"], "case.json")
    report = None
    if opts.get("sheet"):
        report = read_sheet(load_json(opts["sheet"], "reading sheet"))
    tables = None
    if opts.get("tables"):
        tables = {}
        for part in str(opts["tables"]).split(","):
            part = part.strip()
            if not part:
                continue
            if "=" in part:
                tname, tpath = part.split("=", 1)
                tables[tname.strip()] = tpath.strip()
            else:
                tables[Path(part).stem] = part
    audit = audit_result(result, case, report, tables=tables)
    if opts.get("out"):
        write_json(opts["out"], audit)
    print(f"audit ok={audit['ok']} answers={audit['counts']['answers']} "
          f"with_evidence={audit['counts']['with_evidence']} recomputed={audit['counts']['recomputed']} "
          f"errors={audit['summary']['errors']} warnings={audit['summary']['warnings']}")
    for issue in audit["issues"]:
        print(f"  [{issue['severity']}] {issue['code']} at {issue['path']}: {issue['message']}")
    return 0 if audit["ok"] else 3


def sheet_baseline(sheet, report):
    """Compare naive reading shortcuts with the calibrated pipeline on one sheet."""
    rows = []
    panels = {p["id"]: p for p in report["panels"]}
    for p in sheet["panels"]:
        pid = p["id"]
        rp = panels[pid]
        y_axis = p.get("y_axis")
        naive_y = None
        ticks = []
        if isinstance(y_axis, dict) and isinstance(y_axis.get("ticks"), list) and len(y_axis["ticks"]) >= 2:
            try:
                ticks = sorted(((parse_number(t[0]), parse_number(t[1])) for t in y_axis["ticks"]), key=lambda z: z[0])
            except (FigError, TypeError, IndexError):
                ticks = []
        if len(ticks) >= 2 and ticks[-1][0] != ticks[0][0]:
            a = (ticks[-1][1] - ticks[0][1]) / (ticks[-1][0] - ticks[0][0])
            naive_y = {"a": a, "b": ticks[0][1] - a * ticks[0][0]}
        y_info = rp["axes"].get("y_axis")
        if naive_y and y_info and y_info.get("scale") == "log10" and ticks:
            worst, sample = 0.0, None
            for px, v in ticks:
                nv = naive_y["a"] * px + naive_y["b"]
                rel = abs(nv - v) / abs(v)
                if rel > worst:
                    worst, sample = rel, (px, v, nv)
            rows.append({"panel": pid, "item": "axis_model", "scale": y_info["scale"],
                         "naive": "linear fit on first/last tick anchors",
                         "max_relative_error_on_ticks": round(worst, 4),
                         "example_tick_px": sample[0], "example_tick_value": sample[1],
                         "naive_value": round(sample[2], 4)})
            for s in rp["series"]:
                peaks = (s.get("summary") or {}).get("peaks") or []
                if not peaks or not s.get("points"):
                    continue
                naive_pts = [{"x": pt["x"], "y": naive_y["a"] * pt["py"] + naive_y["b"]} for pt in s["points"]]
                nbest = max(naive_pts, key=lambda q: q["y"])
                cal_y = peaks[0]["y"]
                if cal_y:
                    rows.append({"panel": pid, "series": s["name"], "item": "peak_height",
                                 "calibrated": round(cal_y, 4), "naive_linear": round(nbest["y"], 4),
                                 "relative_error": round(abs(nbest["y"] - cal_y) / abs(cal_y), 4)})
        for bar in rp["bars"]:
            if bar.get("value") is None or bar.get("top_value") is None or not bar["value"]:
                continue
            top = bar["top_value"]
            cal = bar["value"]
            if abs(top - cal) / abs(cal) > 0.02:
                rows.append({"panel": pid, "bar": bar["name"], "item": "bar_by_top_value",
                             "naive": round(top, 4), "calibrated_height": round(cal, 4),
                             "relative_error": round(abs(top - cal) / abs(cal), 4)})
        if naive_y:
            raw_bars = p.get("bars") or []
            for b_in, bar in zip(raw_bars, rp["bars"]):
                eb_px = b_in.get("error_px") if isinstance(b_in, dict) else None
                eb = bar.get("error_bar")
                if not (isinstance(eb_px, dict) and eb and eb.get("upper")):
                    continue
                top_px, base_px = eb_px.get("top"), eb_px.get("bottom")
                if top_px is None or base_px is None:
                    continue
                naive_err = abs((naive_y["a"] * float(top_px) + naive_y["b"]) - (naive_y["a"] * float(base_px) + naive_y["b"]))
                rel = abs(naive_err - eb["upper"]) / abs(eb["upper"])
                rows.append({"panel": pid, "bar": bar["name"], "item": "error_bar_full_span",
                             "naive": round(naive_err, 4), "calibrated_upper": round(eb["upper"], 4),
                             "relative_error": round(rel, 4)})
    big = [r for r in rows if max(r.get("max_relative_error_on_ticks", 0.0), r.get("relative_error", 0.0)) > 0.05]
    return {"note": "naive shortcuts compared with the calibrated pipeline on the bundled fictional sheet only",
            "rows": rows, "summary": {"comparisons": len(rows), "over_5pct": len(big)}}


def cmd_baseline(args):
    pos, opts = parse_args(args)
    _validate_opts("baseline", opts)
    if not pos:
        raise FigError("usage: baseline <sheet.json> [--out baseline.json]")
    sheet = load_json(pos[0], "reading sheet")
    baseline = sheet_baseline(sheet, read_sheet(sheet))
    if opts.get("out"):
        write_json(opts["out"], baseline)
    print(f"baseline comparisons={baseline['summary']['comparisons']} over_5pct={baseline['summary']['over_5pct']}")
    for row in baseline["rows"]:
        err = row.get("relative_error", row.get("max_relative_error_on_ticks"))
        print(f"  panel {row['panel']} {row['item']}: naive-vs-calibrated relative error {err}")
    return 0


def _rounded(value, sigma):
    r = round_with_sigma(value, sigma)
    return r["value"], r["sigma"]


def build_demo_result(case, report):
    panels = {p["id"]: p for p in report["panels"]}
    c, b, d, a = panels["C"], panels["B"], panels["D"], panels["A"]
    abs_series = next(s for s in c["series"] if s["name"] == "Absorbance")
    peak = abs_series["summary"]["peaks"][0]
    sig_px = _sigma_for(c["axes"]["x_axis"], peak["x"])
    sig_py = _sigma_for(c["axes"]["y_axis"], peak["y"])
    q2a_v, q2a_s = _rounded(peak["x"], sig_px)
    q2b_v, q2b_s = _rounded(peak["y"], sig_py)
    drug = next(x for x in b["bars"] if x["name"] == "drug")
    q3a_v, q3a_s = _rounded(drug["value"], drug["sigma"])
    meas = d["measurements"][0]
    nm_v, nm_s = _rounded(meas["converted"]["value"], meas["converted"]["sigma"])
    signal = next(s for s in a["series"] if s["name"] == "signal")
    cur = next(s for s in a["series"] if s["name"] == "current")
    last = cur["points"][-1]
    q7_v, q7_s = _rounded(last["y"], last["y_sigma"])
    evidence = [
        {"id": "E1", "figure": "Fig. S1", "panel": "C", "kind": "axis_ticks",
         "locator": "Fig. S1 panel C, y-axis ticks 0.1, 1, 10 at pixel rows 300, 200, 100",
         "text": "tick labels 0.1, 1 and 10 are equally spaced in pixels; log10 fits with max residual 0.00 px"},
        {"id": "E2", "figure": "Fig. S1", "panel": "C", "kind": "curve_pixels",
         "locator": "Fig. S1 panel C, absorbance curve, 16 pixel readings every 20 px; maximum near px 224 (x about 472 nm)",
         "text": "curve maximum row about 107 px; calibrated peak height about 8.6 a.u."},
        {"id": "E3", "figure": "Fig. S1", "panel": "B", "kind": "bar_and_error_caps",
         "locator": "Fig. S1 panel B, middle bar 'drug': top px 120, baseline px 280; error caps px 105 and 135; caption states +/- SD (n=5)",
         "text": "caption panel B: error bars are +/- SD (n=5); * p<0.05 (two-sided t-test)"},
        {"id": "E4", "figure": "Fig. S1", "panel": "D", "kind": "scale_bar",
         "locator": "Fig. S1 panel D, scale bar 2 um = 100 px; dashed feature 84 px",
         "text": "caption panel D: scale bar 2 um"},
        {"id": "E5", "figure": "Fig. S1", "panel": "A", "kind": "curve_pixels",
         "locator": "Fig. S1 panel A, 'signal' series, 8 pixel readings from px 100 to px 460",
         "text": "caption panel A: black solid line traces potential on the left axis"},
        {"id": "E6", "figure": "Fig. S1", "panel": "E", "kind": "axis_ticks",
         "locator": "Fig. S1 panel E, visible y-axis tick labels 1 and 100 only; caption notes the right frame is cropped",
         "text": "only two y tick labels are visible; linear and log10 models both fit two anchors exactly"},
        {"id": "E7", "figure": "Fig. S1", "panel": "A", "kind": "dual_axis",
         "locator": "Fig. S1 panel A, right-hand axis 'Current (uA)' and last point of the 'current' series at px (460, 160)",
         "text": "caption panel A: grey dashed line traces current on the right axis"},
    ]
    answers = [
        {"id": "Q1", "value": c["axes"]["y_axis"]["scale"], "evidence_class": "inferred", "evidence": ["E1"],
         "locator": "Fig. S1 panel C, y-axis tick geometry",
         "uncertainty": {"note": "decided from tick labels and pixel spacing"},
         "recompute": {"panel": "C", "kind": "axis_scale", "axis": "y_axis"}},
        {"id": "Q2a", "value": q2a_v, "unit": "nm", "evidence_class": "inferred", "evidence": ["E2"],
         "locator": "Fig. S1 panel C, curve maximum",
         "uncertainty": {"sigma": q2a_s, "unit": "nm", "note": "parabolic vertex on neighbouring calibrated points"},
         "recompute": {"panel": "C", "kind": "peak", "series": "Absorbance", "field": "x", "rank": 1}},
        {"id": "Q2b", "value": q2b_v, "unit": "a.u.", "evidence_class": "inferred", "evidence": ["E2"],
         "locator": "Fig. S1 panel C, curve maximum",
         "uncertainty": {"sigma": q2b_s, "unit": "a.u.", "note": "log-axis calibration propagated through the peak pixel"},
         "recompute": {"panel": "C", "kind": "peak", "series": "Absorbance", "field": "y", "rank": 1}},
        {"id": "Q3a", "value": q3a_v, "unit": "mV", "evidence_class": "inferred", "evidence": ["E3"],
         "locator": "Fig. S1 panel B, 'drug' bar top and baseline",
         "uncertainty": {"sigma": q3a_s, "unit": "mV", "note": "baseline subtracted; both ends carry 0.5 px uncertainty"},
         "recompute": {"panel": "B", "kind": "bar", "name": "drug"}},
        {"id": "Q3b", "value": drug["error_bar"]["upper"], "unit": "mV", "evidence_class": "inferred", "evidence": ["E3"],
         "locator": "Fig. S1 panel B, 'drug' upper error cap",
         "uncertainty": {"note": "caption defines the bar as +/- SD (n=5)"},
         "recompute": {"panel": "B", "kind": "bar_error", "name": "drug", "bound": "upper"}},
        {"id": "Q4", "value": nm_v, "unit": "nm", "evidence_class": "inferred", "evidence": ["E4"],
         "locator": "Fig. S1 panel D, dashed outline and scale bar",
         "uncertainty": {"sigma": nm_s, "unit": "nm", "note": "scale-bar length uncertainty 0.5 px over 100 px"},
         "recompute": {"panel": "D", "kind": "scale_measure", "item": "feature length"}},
        {"id": "Q5", "value": signal["summary"]["trend"]["label"], "evidence_class": "inferred", "evidence": ["E5"],
         "locator": "Fig. S1 panel A, 'signal' series",
         "uncertainty": {"note": "classified from 8 calibrated points; y rises from -80 to 180 mV"},
         "recompute": {"panel": "A", "kind": "trend", "series": "signal"}},
        {"id": "Q6", "value": None, "evidence_class": "undetermined", "evidence": ["E6"],
         "locator": "Fig. S1 panel E, y-axis ticks and caption",
         "reason": "Panel E shows only two y tick labels (1 and 100) on a cropped panel; linear and log10 models both fit the two anchors exactly, so the axis type and peak position cannot be determined."},
        {"id": "Q7", "value": q7_v, "unit": "uA", "evidence_class": "inferred", "evidence": ["E7"],
         "locator": "Fig. S1 panel A, right-hand axis, last point of 'current'",
         "uncertainty": {"sigma": q7_s, "unit": "uA", "note": "read against the y2 axis, not the left axis"},
         "recompute": {"panel": "A", "kind": "point", "series": "current", "index": -1, "field": "y"}},
    ]
    return {
        "case_id": case["case_id"],
        "status": report["status"],
        "status_reason": "Panel A has a series without a recorded legend entry (legend_missing) and panel E has only two tick anchors (ambiguous_scale, series_unusable), so Q6 is left undetermined; remaining answers come from calibrated pixel readings.",
        "figure_id": case.get("figure_id"),
        "results": {
            "answers": answers,
            "figure": {"panels": report["panels"], "counts": report["counts"],
                       "flags": [{"code": f["code"], "severity": f["severity"], "panel": f.get("panel"), "message": f["message"]} for f in report["flags"]]},
        },
        "evidence": evidence,
        "uncertainty": [
            {"id": "U1", "scope": "pixel reading", "note": "each axis value carries 0.5 px reading uncertainty plus calibration residual RMS"},
            {"id": "U2", "scope": "Q2a/Q2b", "note": "peak position and height are interpolated estimates (inferred), not printed values"},
            {"id": "U3", "scope": "Q6", "note": "axis scale ambiguous from two tick anchors; no numeric value is claimed"},
        ],
        "missing": [
            {"id": "M1", "what": "legend entry for the third series in panel A ('brace trace')", "handling": "kept as an unnamed series and flagged legend_missing; not used in any answer"},
            {"id": "M2", "what": "axis calibration for panel E", "handling": "Q6 left undetermined with a reason instead of guessing a scale"},
        ],
        "verification": {"checked": 0, "issues": 0, "note": "pending audit"},
        "changes": [
            {"rev": 1, "note": "initial calibrated extraction from assets/example_reading.json"},
            {"rev": 2, "note": "verification block filled after scripts/figaudit.py recomputed each claim"},
        ],
        "notes": ["Fictional synthetic example bundled with the skill; not official case results and not real research data."],
    }


def cmd_demo(args):
    pos, opts = parse_args(args)
    _validate_opts("demo", opts)
    if not pos:
        raise FigError("usage: demo <outdir>")
    out = Path(pos[0])
    out.mkdir(parents=True, exist_ok=True)
    case = load_json(SKILL_ROOT / "assets" / "example_case.json", "assets/example_case.json")
    sheet = load_json(SKILL_ROOT / "assets" / "example_reading.json", "assets/example_reading.json")
    gray, spec = render_synthetic_chart()
    png = out / "synthetic_spectrum.png"
    write_gray_png(png, spec["width"], spec["height"], gray)
    write_json(out / "synthetic_spec.json", spec)
    img = read_png(png)
    x_labels = [str(v) for v in spec["x"]["ticks"]]
    y_labels = [str(v) for v in spec["y"]["ticks"]]
    scan = scan_chart(img, x_labels, y_labels, "auto", "auto")
    write_json(out / "scan.json", {"image": scan["image"], "frame": scan["frame"], "x_axis": scan["x_axis"],
                                    "y_axis": scan["y_axis"], "ticks_px": scan["ticks"],
                                    "n_trace_points": len(scan["trace"]), "trace_head": scan["trace"][:5]})
    peaks, _ = find_peaks(scan["trace"], 0.05, 7)
    truth_xy = [synthetic_y(p["x"], spec["peak"]) for p in scan["trace"]]
    cal_rel = [abs(p["y"] - ty) / ty for p, ty in zip(scan["trace"], truth_xy)]
    rmse_cal = math.sqrt(sum(e * e for e in cal_rel) / len(cal_rel))
    naive = naive_frame_calibration(scan["frame"], x_labels, y_labels)
    naive_pts = [{"x": naive["x"]["a"] * p["px"] + naive["x"]["b"],
                  "y": naive["y"]["a"] * p["py"] + naive["y"]["b"]} for p in scan["trace"]]
    naive_rel = [abs(q["y"] - ty) / ty for q, ty in zip(naive_pts, truth_xy)]
    rmse_naive = math.sqrt(sum(e * e for e in naive_rel) / len(naive_rel))
    truth_peak = (spec["peak"]["center"], spec["peak"]["offset"] + spec["peak"]["amplitude"])
    cal_peak = (peaks[0]["x"], peaks[0]["y"]) if peaks else (float("nan"), float("nan"))
    nbest = max(naive_pts, key=lambda q: q["y"])
    synth_summary = {
        "note": "fictional synthetic spectrum drawn by figscan.py; truth is the generating function",
        "truth_peak": {"x": truth_peak[0], "y": truth_peak[1]},
        "calibrated": {
            "x_scale": scan["x_axis"]["scale"], "y_scale": scan["y_axis"]["scale"],
            "x_tick_px": [round(v, 2) for v in scan["ticks"]["x_px"]],
            "y_tick_px": [round(v, 2) for v in scan["ticks"]["y_px"]],
            "y_residual_px_max": round(scan["y_axis"]["residual_px_max"], 4),
            "n_points": len(scan["trace"]), "rmse_rel": round(rmse_cal, 5),
            "peak_x": round(cal_peak[0], 3), "peak_y": round(cal_peak[1], 3),
            "peak_x_error": round(abs(cal_peak[0] - truth_peak[0]), 3),
            "peak_y_error": round(abs(cal_peak[1] - truth_peak[1]), 3),
        },
        "naive": {
            "assumption": naive["note"], "rmse_rel": round(rmse_naive, 4),
            "peak_x": round(nbest["x"], 3), "peak_y": round(nbest["y"], 3),
            "peak_x_error": round(abs(nbest["x"] - truth_peak[0]), 3),
            "peak_y_error": round(abs(nbest["y"] - truth_peak[1]), 3),
        },
    }
    report = read_sheet(sheet)
    write_json(out / "report.json", report)
    baseline = sheet_baseline(sheet, report)
    baseline["synthetic"] = synth_summary
    write_json(out / "baseline.json", baseline)
    result = build_demo_result(case, report)
    write_json(out / "result.json", result)
    audit1 = audit_result(result, case, report)
    if audit1["ok"]:
        result["verification"] = {"checked": audit1["counts"]["answers"], "issues": len(audit1["issues"]),
                                  "recomputed": audit1["counts"]["recomputed"], "ok": True,
                                  "method": "scripts/figaudit.py recomputed every claim from assets/example_reading.json"}
        write_json(out / "result.json", result)
    audit2 = audit_result(result, case, report)
    write_json(out / "audit.json", audit2)
    cal, nai = synth_summary["calibrated"], synth_summary["naive"]
    print(f"demo outdir={out}")
    print(f"  sheet report: status={report['status']} panels={report['counts']['panels']} series={report['counts']['series']} "
          f"bars={report['counts']['bars']} measurements={report['counts']['measurements']} warnings={report['counts']['warnings']} errors={report['counts']['errors']}")
    print(f"  synthetic scan: x_scale={scan['x_axis']['scale']} y_scale={scan['y_axis']['scale']} points={len(scan['trace'])} "
          f"y_ticks_px={cal['y_tick_px']}")
    print(f"  calibrated: rmse_rel={cal['rmse_rel']} peak_x={cal['peak_x']} (err {cal['peak_x_error']}) "
          f"peak_y={cal['peak_y']} (err {cal['peak_y_error']})")
    print(f"  naive: rmse_rel={nai['rmse_rel']} peak_x={nai['peak_x']} peak_y={nai['peak_y']} (err {nai['peak_y_error']})")
    print(f"  sheet baseline: rows={baseline['summary']['comparisons']} over_5pct={baseline['summary']['over_5pct']}")
    for row in baseline["rows"]:
        err = row.get("relative_error", row.get("max_relative_error_on_ticks"))
        print(f"    {row['panel']} {row['item']} err={err}")
    print(f"  audit: ok={audit2['ok']} answers={audit2['counts']['answers']} with_evidence={audit2['counts']['with_evidence']} "
          f"recomputed={audit2['counts']['recomputed']} errors={audit2['summary']['errors']} warnings={audit2['summary']['warnings']}")
    for row in audit2["recomputed"]:
        print(f"    {row['id']}: claimed={row.get('claimed')} recomputed={row.get('recomputed')} ok={row['ok']}")
    for issue in audit2["issues"]:
        print(f"    [{issue['severity']}] {issue['code']} {issue['path']}: {issue['message']}")
    return 0 if audit2["ok"] else 3


def cmd_demo2(args):
    pos, opts = parse_args(args)
    _validate_opts("demo2", opts)
    if not pos:
        raise FigError("usage: demo2 <outdir>")
    out = Path(pos[0])
    out.mkdir(parents=True, exist_ok=True)
    case = load_json(SKILL_ROOT / "assets" / "example_case_b.json", "assets/example_case_b.json")
    sheet = load_json(SKILL_ROOT / "assets" / "example_reading_b.json", "assets/example_reading_b.json")
    report = read_sheet(sheet)
    write_json(out / "report_b.json", report)
    baseline = sheet_baseline(sheet, report)
    write_json(out / "baseline_b.json", baseline)
    result = figextra.build_case2_result(case, report)
    write_json(out / "result_b.json", result)
    audit1 = audit_result(result, case, report)
    if audit1["ok"]:
        result["verification"] = {"checked": audit1["counts"]["answers"], "issues": len(audit1["issues"]),
                                  "recomputed": audit1["counts"]["recomputed"], "ok": True,
                                  "method": "scripts/figaudit.py recomputed every claim from assets/example_reading_b.json"}
        write_json(out / "result_b.json", result)
    audit2 = audit_result(result, case, report)
    write_json(out / "audit_b.json", audit2)
    print(f"demo2 outdir={out}")
    print(f"  sheet report: status={report['status']} panels={report['counts']['panels']} series={report['counts']['series']} "
          f"bars={report['counts']['bars']} boxes={report['counts']['boxes']} heatmap_cells={report['counts']['heatmap_cells']} "
          f"measurements={report['counts']['measurements']} captions={report['counts']['captions']} "
          f"warnings={report['counts']['warnings']} errors={report['counts']['errors']}")
    print(f"  sheet baseline: rows={baseline['summary']['comparisons']} over_5pct={baseline['summary']['over_5pct']}")
    for row in baseline["rows"]:
        err = row.get("relative_error", row.get("max_relative_error_on_ticks"))
        print(f"    {row['panel']} {row['item']} err={err}")
    print(f"  audit: ok={audit2['ok']} answers={audit2['counts']['answers']} with_evidence={audit2['counts']['with_evidence']} "
          f"recomputed={audit2['counts']['recomputed']} errors={audit2['summary']['errors']} warnings={audit2['summary']['warnings']}")
    for row in audit2["recomputed"]:
        print(f"    {row['id']}: claimed={row.get('claimed')} recomputed={row.get('recomputed')} ok={row['ok']}")
    for issue in audit2["issues"]:
        print(f"    [{issue['severity']}] {issue['code']} {issue['path']}: {issue['message']}")
    return 0 if audit2["ok"] else 3


EXPORT_COLUMNS = ['panel', 'record', 'name', 'index', 'x', 'y', 'x_unit', 'y_unit', 'x_sigma', 'y_sigma',
                  'px', 'py', 'source', 'bbox_px', 'locator', 'note', 'evidence_class']


def _cell_val(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (list, tuple)):
        return ';'.join(_cell_val(x) for x in v)
    return str(v)


def export_rows(report):
    rows = []
    cur = {'source': ''}

    def add(panel, record, name='', index='', x=None, y=None, x_unit='', y_unit='', x_sigma=None,
            y_sigma=None, px=None, py=None, bbox_px=None, locator='', note='', evidence_class=''):
        rows.append({'panel': _cell_val(panel), 'record': _cell_val(record), 'name': _cell_val(name),
                     'index': _cell_val(index), 'x': _cell_val(x), 'y': _cell_val(y),
                     'x_unit': _cell_val(x_unit), 'y_unit': _cell_val(y_unit),
                     'x_sigma': _cell_val(x_sigma), 'y_sigma': _cell_val(y_sigma),
                     'px': _cell_val(px), 'py': _cell_val(py), 'source': _cell_val(cur['source']),
                     'bbox_px': _cell_val(bbox_px), 'locator': _cell_val(locator), 'note': _cell_val(note),
                     'evidence_class': _cell_val(evidence_class)})

    for p in report.get('panels', []):
        pid = p.get('id')
        cur['source'] = p.get('source')
        axes = p.get('axes') or {}
        x_unit = (axes.get('x_axis') or {}).get('unit')
        y_unit = (axes.get('y_axis') or {}).get('unit')
        loc = p.get('caption_locator')
        bbox = p.get('bbox_px')
        for s in p.get('series') or []:
            su = (axes.get(s.get('axis') or 'y_axis') or {}).get('unit') or y_unit
            for i, pt in enumerate(s.get('points') or []):
                add(pid, 'series_point', s.get('name'), i, pt.get('x'), pt.get('y'), x_unit, su,
                    pt.get('x_sigma'), pt.get('y_sigma'), pt.get('px'), pt.get('py'), bbox, loc, '', 'inferred')
            summ = s.get('summary') or {}
            for pk in summ.get('peaks') or []:
                add(pid, 'peak', s.get('name'), pk.get('rank'), pk.get('x'), pk.get('y'), x_unit, su,
                    None, None, None, None, bbox, loc,
                    f"prominence={pk.get('prominence')} method={pk.get('method')}", 'inferred')
            fit = summ.get('linear_fit')
            if isinstance(fit, dict):
                add(pid, 'fit', s.get('name'), '', x_unit=x_unit, y_unit=su, bbox_px=bbox, locator=loc,
                    note=f"slope={fit.get('slope')} intercept={fit.get('intercept')} r2={fit.get('r2')} n={fit.get('n')}",
                    evidence_class='inferred')
            corr = summ.get('correlation')
            if isinstance(corr, dict) and corr.get('pearson_r') is not None:
                add(pid, 'correlation', s.get('name'), '', x_unit=x_unit, y_unit=su, bbox_px=bbox, locator=loc,
                    note=f"pearson_r={corr.get('pearson_r')} n={corr.get('n')}", evidence_class='inferred')
        for b in p.get('bars') or []:
            add(pid, 'bar', b.get('name'), '', y=b.get('value'), y_unit=b.get('unit'), y_sigma=b.get('sigma'),
                bbox_px=bbox, locator=loc,
                note=f"top={b.get('top_value')} baseline={b.get('baseline_value')}", evidence_class='inferred')
            eb = b.get('error_bar')
            if isinstance(eb, dict):
                add(pid, 'bar_error', b.get('name'), '', y=eb.get('upper'), y_unit=eb.get('unit'), bbox_px=bbox,
                    locator=loc,
                    note=f"kind={eb.get('kind')} lower={eb.get('lower')} source={eb.get('source', 'pixel')}",
                    evidence_class=eb.get('evidence_class') or 'inferred')
        for bx in p.get('boxes') or []:
            bu = bx.get('unit') or (axes.get(bx.get('axis') or 'y_axis') or {}).get('unit') or y_unit
            bl = bx.get('locator') or loc
            for field in ('median', 'q1', 'q3', 'iqr', 'whisker_low', 'whisker_high'):
                if bx.get(field) is not None:
                    add(pid, 'box_' + field, bx.get('name'), '', y=bx.get(field), y_unit=bu,
                        y_sigma=bx.get(field + '_sigma'), px=bx.get(field + '_px'), bbox_px=bbox,
                        locator=bl, note='', evidence_class='inferred')
            for oi, o in enumerate(bx.get('outliers') or []):
                add(pid, 'box_outlier', bx.get('name'), oi + 1, y=o.get('value'), y_unit=bu,
                    y_sigma=o.get('sigma'), px=o.get('px'), bbox_px=bbox, locator=bl, note='',
                    evidence_class='inferred')
        hm = p.get('heatmap')
        if isinstance(hm, dict):
            hu = hm.get('unit') or ((axes.get('colorbar') or {}).get('unit'))
            for c in hm.get('cells') or []:
                note = (f"row={_cell_val(c.get('row'))} col={_cell_val(c.get('col'))} "
                        f"printed={_cell_val(c.get('printed'))} printed_agrees={_cell_val(c.get('printed_agrees'))}")
                add(pid, 'heatmap_cell', '', '', y=c.get('value'), y_unit=c.get('unit') or hu, y_sigma=c.get('sigma'),
                    px=c.get('bar_px', c.get('px')), bbox_px=bbox, locator=c.get('locator') or loc, note=note,
                    evidence_class=c.get('evidence_class') or 'inferred')
        for mi, m in enumerate(p.get('measurements') or []):
            add(pid, 'measurement', m.get('item'), mi + 1, y=m.get('value'), y_unit=m.get('unit'),
                y_sigma=m.get('sigma'), px=m.get('px'), bbox_px=bbox, locator=m.get('locator') or loc,
                note=f"rounded={m.get('rounded_value')}+-{m.get('rounded_sigma')}",
                evidence_class=m.get('evidence_class') or 'inferred')
        for ti, tx in enumerate(p.get('texts') or []):
            add(pid, 'text', tx.get('kind') or 'text', ti + 1, bbox_px=tx.get('bbox_px') or bbox,
                locator=tx.get('locator') or loc, note=tx.get('text') or '',
                evidence_class=tx.get('evidence_class') or 'direct')
        for ei, el in enumerate(p.get('elements') or []):
            note = el.get('role') or el.get('description') or ''
            if el.get('text'):
                note = (str(note) + ' text=' + str(el.get('text'))).strip()
            add(pid, 'element', el.get('name') or el.get('label') or el.get('text'), ei + 1,
                bbox_px=el.get('bbox_px') or bbox, locator=el.get('locator') or loc, note=note,
                evidence_class=el.get('evidence_class') or 'inferred')
    return rows


def cmd_export(args):
    pos, opts = parse_args(args)
    _validate_opts('export', opts)
    if not pos:
        raise FigError('usage: export <report.json> --out readings.csv [--panel ID]')
    report = load_json(pos[0], Path(pos[0]).name)
    rows = export_rows(report)
    if opts.get('panel') not in (None, ''):
        wanted = {s.strip() for s in str(opts['panel']).split(',') if s.strip()}
        rows = [r for r in rows if r['panel'] in wanted]
    if not opts.get('out'):
        raise FigError('export: --out <file.csv> is required')
    out = Path(opts['out'])
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', encoding='utf8', newline='') as fh:
        writer = csv.writer(fh, lineterminator='\n')
        writer.writerow(EXPORT_COLUMNS)
        for r in rows:
            writer.writerow([r[c] for c in EXPORT_COLUMNS])
    print(f"export rows={len(rows)} panels={len(report.get('panels') or [])} out={out.name}")
    return 0


COMMANDS = {"read": cmd_read, "synth": cmd_synth, "scan": cmd_scan, "audit": cmd_audit,
            "baseline": cmd_baseline, "demo": cmd_demo, "demo2": cmd_demo2,
            "probe": figcmds.cmd_probe, "frames": figcmds.cmd_frames, "ticks": figcmds.cmd_ticks,
            "crop": figcmds.cmd_crop, "ascii": figcmds.cmd_ascii, "digitize": figcmds.cmd_digitize,
            "tables": figcmds.cmd_tables, "tablecell": figcmds.cmd_tablecell, "demo3": figcmds.cmd_demo3,
            "case": figcmds.cmd_case, "extract": figcmds.cmd_extract, "export": cmd_export}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    name, rest = argv[0], argv[1:]
    handler = COMMANDS.get(name)
    if handler is None:
        print(f"error: unknown command {name!r}; choose one of {', '.join(sorted(COMMANDS))}")
        return 2
    try:
        return handler(rest)
    except FigError as exc:
        print(f"error: {exc}")
        return 2
    except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
        print(f"error: invalid input ({type(exc).__name__}: {exc})")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
