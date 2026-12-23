"""CLI handlers for real-image digitisation, table parsing and demo3."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from figio import FigError, load_json, parse_number, write_json
from figdecode import decode_image
from figaudit import audit_result
import figcase
import figimage
import figread
import figsynth
import figtable

DIGITIZE_OPTS = set("""
kind rect panel panel-id out sheet append replace figure-id caption-locator
xticks yticks xtick-px ytick-px xtick-side ytick-side xscale yscale xunit yunit xlabel ylabel
y2ticks y2tick-px y2scale y2unit y2label y2tick-side
series color series-name legend series-axis color-tol exclude mode jump-px min-stroke min-area max-area max-side
error-mode err-kind bar-names baseline-px slot-centers outlier-half
nrows ncols row-labels col-labels colorbar-rect cbticks cbtick-px cbtick-side cbscale cbunit cblabel cell-miss-tol
bar-label scale-label bar-index measure-px measure-items measure-locator min-len max-len min-thick min-aspect full-image
""".split())

ALLOWED_OPTS = {
    "probe": {"out"},
    "frames": {"out"},
    "ticks": {"side", "rect", "panel", "min-len", "max-len", "out"},
    "crop": {"box", "out", "scale"},
    "ascii": {"cols", "box", "ink-only"},
    "tables": {"format", "out"},
    "tablecell": {"row", "col", "format", "out"},
    "digitize": DIGITIZE_OPTS,
    "demo3": set(),
    "case": {"input", "out", "work", "case", "force"},
    "extract": {"out", "limit"},
}


def _parse_args(argv):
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


def _validate_opts(cmd, opts):
    allowed = ALLOWED_OPTS.get(cmd, set())
    extra = sorted(k for k in opts if k not in allowed)
    if extra:
        bad = ", ".join("--" + k for k in extra)
        ok_list = ", ".join("--" + k for k in sorted(allowed)) or "none"
        raise FigError(f"{cmd}: unknown option(s) {bad}; allowed: {ok_list}")


def _open(path):
    img = decode_image(path)
    return img, figimage.build_masks(img)


def _flag_codes(flags):
    return ",".join(sorted({f.get("code", "?") for f in flags})) or "-"


def cmd_probe(args):
    pos, opts = _parse_args(args)
    _validate_opts("probe", opts)
    if not pos:
        raise FigError("usage: probe <image> [--out probe.json]")
    img, masks = _open(pos[0])
    layout = figimage.find_panels(img, masks=masks)
    summ = figimage.image_summary(img, masks=masks, layout=layout)
    if opts.get("out"):
        write_json(opts["out"], summ)
    print(f"image={summ['width']}x{summ['height']} format={summ['format']} background={summ['background']} "
          f"light_background={summ['light_background']} panels={len(summ['panels'])} flags={_flag_codes(summ['flags'])}")
    for p in summ["panels"]:
        print(f"  panel {p['id']} frame={p['frame']} rect=({p['left']},{p['top']})-({p['right']},{p['bottom']}) "
              f"size={p['width']}x{p['height']}")
    cols = ", ".join(f"{c['hex']}:{c['pixels']}" for c in summ["colors"][:6])
    print(f"  colours: {cols}")
    return 0


def cmd_frames(args):
    pos, opts = _parse_args(args)
    _validate_opts("frames", opts)
    if not pos:
        raise FigError("usage: frames <image> [--out frames.json]")
    img, masks = _open(pos[0])
    layout = figimage.find_panels(img, masks=masks)
    out = {"size": [img["width"], img["height"]], "panels": layout["panels"], "flags": layout["flags"],
           "spines": layout.get("bands")}
    if opts.get("out"):
        write_json(opts["out"], out)
    print(f"frames panels={len(layout['panels'])} flags={_flag_codes(layout['flags'])}")
    for p in layout["panels"]:
        print(f"  panel {p['id']} frame={p['frame']} rect=({p['left']},{p['top']})-({p['right']},{p['bottom']})")
    return 0


def cmd_ticks(args):
    pos, opts = _parse_args(args)
    _validate_opts("ticks", opts)
    if not pos:
        raise FigError("usage: ticks <image> --side bottom|top|left|right [--rect x0,y0,x1,y1 | --panel N] [--out ticks.json]")
    img, masks = _open(pos[0])
    if opts.get("rect"):
        rect = figimage.parse_rect(opts["rect"])
    else:
        layout = figimage.find_panels(img, masks=masks)
        rect = figimage.pick_panel(layout, opts.get("panel", 1))
    side = opts.get("side", "bottom")
    if side not in ("bottom", "top", "left", "right"):
        raise FigError("ticks: --side must be bottom, top, left or right")
    kwargs = {}
    if opts.get("min-len") not in (None, ""):
        kwargs["min_len"] = int(parse_number(opts["min-len"], "min-len"))
    if opts.get("max-len") not in (None, ""):
        kwargs["max_len"] = int(parse_number(opts["max-len"], "max-len"))
    tk = figimage.find_ticks(masks, rect, side=side, **kwargs)
    out = {"rect": [rect["left"], rect["top"], rect["right"], rect["bottom"]], "side": side,
           "direction": tk["direction"], "major": tk["major"], "positions": tk["positions"],
           "minor_count": tk["minor_count"], "flags": tk["flags"]}
    if opts.get("out"):
        write_json(opts["out"], out)
    print(f"ticks side={side} rect=({rect['left']},{rect['top']})-({rect['right']},{rect['bottom']}) "
          f"direction={tk['direction']} major={[round(v, 1) for v in tk['major']]} minor={tk['minor_count']} "
          f"flags={_flag_codes(tk['flags'])}")
    return 0


def cmd_crop(args):
    pos, opts = _parse_args(args)
    _validate_opts("crop", opts)
    if not pos or not opts.get("box") or not opts.get("out"):
        raise FigError("usage: crop <image> --box x0,y0,x1,y1 --out crop.png [--scale 2]")
    img, _ = _open(pos[0])
    box = figimage.parse_rect(opts["box"])
    scale = int(parse_number(opts.get("scale", 2), "scale"))
    res = figimage.crop_png(img, box, opts["out"], scale=scale)
    print(f"crop wrote {res['path']} {res['width']}x{res['height']} scale={res['scale']} box={res['source_box']}")
    return 0


def cmd_ascii(args):
    pos, opts = _parse_args(args)
    _validate_opts("ascii", opts)
    if not pos:
        raise FigError("usage: ascii <image> [--cols 100] [--box x0,y0,x1,y1] [--ink-only 1]")
    img, _ = _open(pos[0])
    crop = figimage.parse_rect(opts["box"]) if opts.get("box") else None
    ink_only = str(opts.get("ink-only", "")).lower() in ("1", "true", "yes")
    cols = int(parse_number(opts.get("cols", 100), "cols"))
    print(figimage.ascii_view(img, cols=cols, crop=crop, ink_only=ink_only))
    return 0


def cmd_tables(args):
    pos, opts = _parse_args(args)
    _validate_opts("tables", opts)
    if not pos:
        raise FigError("usage: tables <table-file> [--format auto] [--out tables.json]")
    table = figtable.load_table(pos[0], fmt=opts.get("format"))
    if opts.get("out"):
        write_json(opts["out"], table)
    print(f"table source={table['source']} format={table['format']} rows={table['n_rows']} cols={table['n_cols']} "
          f"header={' | '.join(table['header'])}")
    for row in table["rows"][:12]:
        print("  " + " | ".join(str(c) for c in row))
    if table["n_rows"] > 12:
        print(f"  ... ({table['n_rows'] - 12} more rows; use --out for the full table)")
    return 0


def cmd_tablecell(args):
    pos, opts = _parse_args(args)
    _validate_opts("tablecell", opts)
    if not pos or not opts.get("row"):
        raise FigError("usage: tablecell <table-file> --row ROW [--col COL] [--format auto] [--out cell.json]")
    table = figtable.load_table(pos[0], fmt=opts.get("format"))
    hit = figtable.find_cell(table, opts["row"], opts.get("col"))
    if opts.get("out"):
        write_json(opts["out"], hit)
    p = hit["parsed"]
    print(f"cell locator={hit['locator']} raw={hit['raw']!r} value={p.get('value')} sigma={p.get('sigma')} "
          f"unit={p.get('unit')} canonical={p.get('unit_canonical')} qualifier={p.get('qualifier')} "
          f"missing={p.get('missing', False)}")
    return 0


def cmd_digitize(args):
    pos, opts = _parse_args(args)
    _validate_opts("digitize", opts)
    if not pos:
        raise FigError("usage: digitize <image> --kind line|scatter|bar|box|heatmap|scalebar [--panel N | --rect x0,y0,x1,y1] "
                       "[--sheet sheet.json --panel-id ID] [--out panel.json] [digitise options]")
    u = {k.replace("-", "_"): v for k, v in opts.items()}
    kind = u.get("kind")
    if not kind:
        raise FigError("digitize: --kind is required (line, scatter, bar, box, heatmap, scalebar)")
    img, masks = _open(pos[0])
    panel_id = str(u.get("panel_id") or "1")
    res = figimage.digitize_panel(img, opts=u, masks=masks, panel_id=panel_id)
    panel, info, flags = res["panel"], res["info"], res["flags"]
    if u.get("out"):
        write_json(u["out"], {"panel": panel, "info": info, "flags": flags})
    sheet_note = "-"
    if u.get("sheet"):
        rep = figimage.append_sheet_panel(u["sheet"], panel, figure_id=u.get("figure_id"),
                                          replace=str(u.get("replace", "")).lower() in ("1", "true", "yes"))
        sheet_note = f"{rep['sheet']} panels={','.join(rep['panels'])}"
    print(f"digitize kind={panel['kind']} panel_id={panel_id} rect={info.get('rect_px')} flags={_flag_codes(flags)}")
    if panel["kind"] in ("line", "scatter"):
        print(f"  series={[(s['name'], s['n']) for s in info.get('series', [])]}")
    elif panel["kind"] == "bar":
        print(f"  bars={info['bars']['n']} baseline_px={info['bars']['baseline_px']} source={info['bars']['baseline_source']}")
    elif panel["kind"] == "box":
        print(f"  boxes={info['boxes']['n']} slots={info['boxes']['slot_source']}")
    elif panel["kind"] == "heatmap":
        hm = info["heatmap"]
        print(f"  cells={hm['cells']} missing={hm['missing']} colorbar={hm['colorbar']}")
    elif panel["kind"] == "scalebar":
        print(f"  bar={info.get('bar')} measurements={panel.get('measurements')}")
    print(f"  sheet={sheet_note}")
    return 0

DEMO3_CASE_ID = "figsynth-demo3"
DEMO3_FIGURE_ID = "fig-d3"


def _panel_by_id(report, pid):
    for p in report.get("panels", []):
        if str(p.get("id")) == str(pid):
            return p
    raise FigError(f"demo3: panel {pid!r} is missing from the reading report")


def _series_named(panel, name):
    for s in panel.get("series") or []:
        if str(s.get("name")) == str(name):
            return s
    raise FigError(f"demo3: panel {panel.get('id')} has no series {name!r}")


def _bar_named(panel, name):
    for b in panel.get("bars") or []:
        if str(b.get("name")) == str(name):
            return b
    raise FigError(f"demo3: panel {panel.get('id')} has no bar {name!r}")


def _heat_cell(panel, row, col):
    hm = panel.get("heatmap") or {}
    for c in hm.get("cells") or []:
        if str(c.get("row")) == str(row) and str(c.get("col")) == str(col):
            if c.get("value") is None:
                raise FigError(f"demo3: heatmap cell ({row}, {col}) has no value")
            return c
    raise FigError(f"demo3: heatmap cell ({row}, {col}) is missing")


def _measurement_named(panel, item):
    for m in panel.get("measurements") or []:
        if str(m.get("item")) == str(item):
            return m
    raise FigError(f"demo3: panel {panel.get('id')} has no measurement {item!r}")


def _r(x, nd):
    return round(float(x), nd)


def _demo3_panel_opts():
    """Digitisation options for the five synthetic panels (labels read manually)."""
    return {
        "1": {"kind": "line", "panel": "1", "panel_id": "1",
              "xticks": "0,1,2,3,4", "yticks": "0,10,20,30,40",
              "xscale": "linear", "yscale": "linear",
              "xunit": "s", "yunit": "mV", "xlabel": "time", "ylabel": "signal",
              "series": json.dumps([
                  {"name": "A", "color": "#1428c8", "legend": "blue solid trace labelled A"},
                  {"name": "B", "color": "#c82828", "legend": "red solid trace labelled B"}]),
              "caption_locator": "Fig. D3 panel 1 (top-left): time (s) vs signal (mV), traces A and B"},
        "2": {"kind": "bar", "panel": "2", "panel_id": "2",
              "xticks": "ctrl,drugA,drugB", "yticks": "0,10,20,30,40",
              "xscale": "categorical", "yscale": "linear",
              "xunit": "1", "yunit": "mV", "xlabel": "group", "ylabel": "signal",
              "err_kind": "SD",
              "caption_locator": "Fig. D3 panel 2 (top-right): bar chart of signal (mV) by group, error bars are +/- 1 SD"},
        "3": {"kind": "scatter", "panel": "3", "panel_id": "3",
              "xticks": "0,0.5,1,1.5,2", "yticks": "0,5,10,15,20",
              "xscale": "linear", "yscale": "linear",
              "xunit": "mM", "yunit": "uM", "xlabel": "dose", "ylabel": "uptake",
              "series": json.dumps([
                  {"name": "pts", "color": "#14963c", "legend": "green square markers"}],
                  ensure_ascii=False),
              "caption_locator": "Fig. D3 panel 3 (bottom-left): uptake (uM) vs dose (mM), green square markers"},
        "4": {"kind": "heatmap", "panel": "4", "panel_id": "4",
              "nrows": "2", "ncols": "3", "row_labels": "R1,R2", "col_labels": "C1,C2,C3",
              "cbticks": "0,5,10", "cbunit": "a.u.", "cblabel": "score",
              "caption_locator": "Fig. D3 panel 4 (bottom-middle): 2x3 score heatmap (a.u.) with gradient colorbar"},
    }


def _demo3_scale_opts():
    return {"kind": "scalebar", "panel": "1", "panel_id": "5", "full_image": "1",
            "bar_label": "10 um", "measure_px": "40", "measure_items": "cell",
            "measure_locator": "Fig. D3 panel 5: object 'cell' spans px 150..189 (40 px); scale bar spans px 40..119 (80 px)",
            "caption_locator": "Fig. D3 panel 5 (separate micrograph file): white scale bar labelled 10 um"}


def _demo3_case(fig_name, scale_name, table_name):
    return {
        "case_id": DEMO3_CASE_ID,
        "figure_id": DEMO3_FIGURE_ID,
        "title": "虚构样例 D3：合成多面板图 + 比例尺图 + 数据表",
        "note": "虚构样例，不代表官方评分。所有图像与表格均由 scripts/figsynth.py 生成，用于演示从像素到 result.json 的完整流程。",
        "task": "Digitise Fig. D3 (fictional), answer Q1-Q8 with units and locators, and verify every numeric claim by recomputation.",
        "materials": {
            "figure": fig_name,
            "scale_panel": scale_name,
            "table": table_name,
            "truth": "truth.json (fictional ground truth for self-checking only; do not cite as figure evidence)",
        },
        "questions": [
            {"id": "Q1", "text": "Slope of trace A in panel 1 (signal vs time), in mV/s."},
            {"id": "Q2", "text": "Signal value of bar 'ctrl' in panel 2, in mV."},
            {"id": "Q3", "text": "Upper error-bar bound of bar 'drugA' in panel 2, in mV."},
            {"id": "Q4", "text": "Pearson correlation r of the markers in panel 3."},
            {"id": "Q5", "text": "Heatmap value at row R1, column C2 in panel 4, in a.u."},
            {"id": "Q6", "text": "Physical length of object 'cell' in panel 5, reported in nm."},
            {"id": "Q7", "text": "Printed value of row 'ctrl' in table_demo, in mV."},
            {"id": "Q8", "text": "Slope of uptake vs dose in panel 3, in uM/mM."},
        ],
        "output_contract": {
            "required_fields": ["case_id", "status", "status_reason", "results", "evidence",
                                "uncertainty", "missing", "verification", "changes"],
            "required_answers": ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8"],
            "status_values": ["success", "partial", "unable", "refused"],
            "evidence_classes": ["direct", "inferred", "undetermined"],
            "answer_fields": ["id", "value", "unit", "evidence_class", "evidence", "locator",
                              "uncertainty", "recompute", "reason"],
            "note": "虚构样例：除 Q7 为表格直接读数外，其余答案均为像素标定推断值，必须带 recompute 并接受 figaudit 复算。",
        },
    }


def build_demo3_result(case, report):
    p1 = _panel_by_id(report, "1")
    p2 = _panel_by_id(report, "2")
    p3 = _panel_by_id(report, "3")
    p4 = _panel_by_id(report, "4")
    p5 = _panel_by_id(report, "5")
    fit_a = (_series_named(p1, "A").get("summary") or {}).get("linear_fit") or {}
    fit_b = (_series_named(p1, "B").get("summary") or {}).get("linear_fit") or {}
    bar_ctrl = _bar_named(p2, "ctrl")
    bar_a = _bar_named(p2, "drugA")
    eb_a = bar_a.get("error_bar") or {}
    sum3 = _series_named(p3, "pts").get("summary") or {}
    corr3 = sum3.get("correlation") or {}
    fit3 = sum3.get("linear_fit") or {}
    cell = _heat_cell(p4, "R1", "C2")
    meas = _measurement_named(p5, "cell")
    for label, val in (("Q1 fit_a.slope", fit_a.get("slope")), ("Q2 ctrl", bar_ctrl.get("value")),
                       ("Q3 drugA.upper", eb_a.get("upper")), ("Q4 pearson_r", corr3.get("pearson_r")),
                       ("Q5 cell", cell.get("value")), ("Q6 meas", meas.get("value")),
                       ("Q8 fit3.slope", fit3.get("slope"))):
        if val is None:
            raise FigError(f"demo3: report value for {label} is undetermined; cannot build answers")
    status = report.get("status") or "success"
    if status not in ("success", "partial"):
        raise FigError(f"demo3: report status {status!r} cannot support a complete result")
    answers = [
        {"id": "Q1", "value": _r(fit_a["slope"], 2), "unit": "mV/s", "evidence_class": "inferred",
         "evidence": ["E1"], "locator": "Fig. D3 panel 1 (top-left), series A blue trace, least-squares fit",
         "uncertainty": {"unit": "mV/s", "note": "OLS slope on the calibrated trace; 0.5 px stroke-centre error gives about 0.01 mV per sample"},
         "recompute": {"panel": "1", "kind": "fit", "series": "A", "field": "slope"}},
        {"id": "Q2", "value": _r(bar_ctrl["value"], 2), "unit": "mV", "evidence_class": "inferred",
         "evidence": ["E2"], "locator": "Fig. D3 panel 2 (top-right), bar 'ctrl' top edge against zero baseline",
         "uncertainty": {"sigma": _r(bar_ctrl.get("sigma") or 0.0, 2), "unit": "mV", "note": "0.5 px tick-reading uncertainty propagated through the y calibration"},
         "recompute": {"panel": "2", "kind": "bar", "name": "ctrl"}},
        {"id": "Q3", "value": _r(eb_a["upper"], 2), "unit": "mV", "evidence_class": "inferred",
         "evidence": ["E2"], "locator": "Fig. D3 panel 2 (top-right), bar 'drugA' upper error cap",
         "uncertainty": {"unit": "mV", "note": "upper cap read at the cap centre; lower cap symmetric about the bar top"},
         "recompute": {"panel": "2", "kind": "bar_error", "name": "drugA", "bound": "upper"}},
        {"id": "Q4", "value": _r(corr3["pearson_r"], 3), "unit": "1", "evidence_class": "inferred",
         "evidence": ["E3"], "locator": "Fig. D3 panel 3 (bottom-left), series 'pts' (8 green markers), Pearson correlation",
         "uncertainty": {"note": "marker centres rounded to 0.5 px bound |delta r| below 0.005"},
         "recompute": {"panel": "3", "kind": "correlation", "series": "pts", "field": "pearson_r"}},
        {"id": "Q5", "value": _r(cell["value"], 2), "unit": "a.u.", "evidence_class": "inferred",
         "evidence": ["E4"], "locator": "Fig. D3 panel 4 (bottom-middle), heatmap cell row R1, column C2",
         "uncertainty": {"sigma": _r(cell.get("sigma") or 0.0, 3), "unit": "a.u.", "note": "cell colour matched to the gradient colorbar; sigma from the +/-2 row matching band"},
         "recompute": {"panel": "4", "kind": "heatmap_cell", "row": "R1", "col": "C2"}},
        {"id": "Q6", "value": _r(meas["value"] * 1000.0, 1), "unit": "nm", "evidence_class": "inferred",
         "evidence": ["E5"], "locator": "Fig. D3 panel 5 (separate micrograph), object 'cell' pixel span against the 80 px = 10 um scale bar",
         "uncertainty": {"sigma": _r((meas.get("sigma") or 0.0) * 1000.0, 1), "unit": "nm", "note": "reported in nm; the reading sheet stores the value in um and the audit converts units"},
         "recompute": {"panel": "5", "kind": "scale_measure", "item": "cell"}},
        {"id": "Q7", "value": 12.0, "unit": "mV", "evidence_class": "direct",
         "evidence": ["E6"], "locator": "table_demo.csv row ctrl, column mean_sd",
         "uncertainty": {"sigma": 2.0, "unit": "mV", "note": "cell prints mean +/- SD (fictional table); sigma taken from the printed cell"},
         "recompute": {"kind": "table_cell", "table": "table_demo", "row": "ctrl", "col": "mean_sd"}},
        {"id": "Q8", "value": _r(fit3["slope"], 3), "unit": "uM/mM", "evidence_class": "inferred",
         "evidence": ["E3"], "locator": "Fig. D3 panel 3 (bottom-left), series 'pts', least-squares slope of uptake (uM) vs dose (mM)",
         "uncertainty": {"unit": "uM/mM", "note": "OLS slope of 8 calibrated markers; compound unit uM/mM checked by canonical_unit"},
         "recompute": {"panel": "3", "kind": "fit", "series": "pts", "field": "slope"}},
    ]
    evidence = [
        {"id": "E1", "figure": "Fig. D3 (fictional)", "panel": "1", "kind": "axis_ticks",
         "locator": "Fig. D3 panel 1 frame px (60,40)-(290,200): x ticks at px 70..270 labelled 0..4 (s); y ticks at px 200..40 labelled 0..40 (mV)",
         "text": "fictional caption panel 1: time (s) vs signal (mV); blue trace A, red trace B"},
        {"id": "E2", "figure": "Fig. D3 (fictional)", "panel": "2", "kind": "bars_and_error_caps",
         "locator": "Fig. D3 panel 2 frame px (350,40)-(590,200): bars at px 390/470/550 labelled ctrl/drugA/drugB; symmetric black error caps above and below each bar top",
         "text": "fictional caption panel 2: signal (mV) per group; error bars are +/- 1 SD (n = 5)"},
        {"id": "E3", "figure": "Fig. D3 (fictional)", "panel": "3", "kind": "scatter_markers",
         "locator": "Fig. D3 panel 3 frame px (60,260)-(290,420): eight 5x5 px green markers between px 72 and 255; x ticks 0..2 mM, y ticks 0..20 uM",
         "text": "fictional caption panel 3: uptake (uM) vs dose (mM), green square markers"},
        {"id": "E4", "figure": "Fig. D3 (fictional)", "panel": "4", "kind": "heatmap_colorbar",
         "locator": "Fig. D3 panel 4 frame px (360,270)-(480,390): 2x3 cells; vertical gradient colorbar px 500..520 rows 270..390 with ticks 0, 5, 10 at rows 390, 330, 270",
         "text": "fictional caption panel 4: score (a.u.) heatmap, rows R1-R2, columns C1-C3, shared colorbar 0-10"},
        {"id": "E5", "figure": "Fig. D3 scale panel (fictional)", "panel": "5", "kind": "scale_bar",
         "locator": "Fig. D3 panel 5: white bar rows 95..100, px 40..119 (80 px wide) labelled 10 um; grey object 'cell' spans px 150..189 (40 px)",
         "text": "fictional label under scale bar: 10 um"},
        {"id": "E6", "figure": "Table D3 (fictional, table_demo.csv)", "source": "table_demo.csv", "kind": "table_cell",
         "locator": "table_demo.csv row ctrl, column mean_sd (first data row, second column)",
         "text": "ctrl: '12.0 \u00b1 2.0 mV' (n = 5) - fictional table cell"},
    ]
    uncertainty = [
        {"scope": "pixel reading (Q1-Q6, Q8)", "note": "every axis reading carries 0.5 px uncertainty plus the calibration residual stored in the reading sheet"},
        {"scope": "Q1, Q8", "note": "OLS slopes on calibrated traces; trace thickness is 2 px so the stroke centre is known to +/-0.25 px"},
        {"scope": "Q5", "note": "colorbar lookup uses a +/-2 row matching band; sigma is recorded per cell in the reading sheet"},
        {"scope": "Q6", "note": "scale-bar calibration assumes the printed 10 um label is exact; measurement px is manual to +/-1 px"},
        {"scope": "Q7", "note": "direct text read from table_demo.csv; sigma 2.0 mV is the printed SD, not a pixel uncertainty"},
    ]
    missing = [
        {"id": "M1", "what": "Panels 1-4 of Fig. D3 print no point values, only tick labels; the scale panel has no numeric axes",
         "handling": "panels 1-4 and 5 are reported as inferred from calibrated pixels and marked recomputed; Q7 is the only direct read (table cell)"},
    ]
    changes = [
        {"rev": 1, "note": "digitised panels 1-4 from demo_figure.png and panel 5 from scale_panel.png into sheet.json via scripts/figimage.py"},
        {"rev": 2, "note": "read sheet.json with scripts/figread.py into report.json; built answers Q1-Q8 with recompute specs"},
        {"rev": 3, "note": "ran scripts/figaudit.py with table_demo; filled this verification block and re-ran the audit"},
    ]
    result = {"case_id": case.get("case_id"), "status": status,
              "status_reason": report.get("status_reason") or "all panels calibrated without warnings",
              "results": {"figure_id": case.get("figure_id"), "answers": answers},
              "evidence": evidence, "uncertainty": uncertainty, "missing": missing,
              "verification": {"ok": False, "note": "pending recompute audit"},
              "changes": changes,
              "notes": "虚构样例，不代表官方评分；truth.json 仅用于自检，不作为图内证据引用。"}
    return result


def cmd_demo3(args):
    pos, opts = _parse_args(args)
    _validate_opts("demo3", opts)
    out_dir = Path(pos[0] if pos else "demo3_out")
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = figsynth.write_demo_figure(str(out_dir))
    truth = load_json(paths["truth"])
    checks = []

    def check(name, ok, got, want):
        checks.append({"check": name, "ok": bool(ok), "got": got, "want": want})

    fig_path, scale_path, table_path = paths["figure"], paths["scale_panel"], paths["table"]
    sheet_path = str(out_dir / "sheet.json")
    report_path = str(out_dir / "report.json")
    case_path = str(out_dir / "case.json")
    result_path = str(out_dir / "result.json")
    audit_path = str(out_dir / "audit.json")
    if Path(sheet_path).exists():
        Path(sheet_path).unlink()

    img, masks = _open(fig_path)
    layout = figimage.find_panels(img, masks=masks)
    want_panels = truth["multipanel"]["panels"]
    check("multipanel_count", len(layout["panels"]) == 4, len(layout["panels"]), 4)
    for pid in sorted(want_panels):
        try:
            p = figimage.pick_panel(layout, pid)
        except FigError as exc:
            check(f"panel_{pid}_frame", False, str(exc), "detected")
            continue
        wr = want_panels[pid]["rect"]
        got = [p["left"], p["top"], p["right"], p["bottom"]]
        want = [wr["left"], wr["top"], wr["right"], wr["bottom"]]
        close = all(abs(float(g) - float(w)) <= 1.0 for g, w in zip(got, want))
        check(f"panel_{pid}_frame", close and p.get("frame") in ("box", "frame"),
              {"rect": got, "frame": p.get("frame")}, {"rect": want, "frame": "box"})
    for pid, o in sorted(_demo3_panel_opts().items()):
        res = figimage.digitize_panel(img, opts=o, masks=masks, panel_id=pid)
        figimage.append_sheet_panel(sheet_path, res["panel"], figure_id=DEMO3_FIGURE_ID, replace=True)

    simg, smasks = _open(scale_path)
    slayout = figimage.find_panels(simg, masks=smasks)
    check("scale_layout_panels", len(slayout["panels"]) >= 1, len(slayout["panels"]), ">=1")
    res5 = figimage.digitize_panel(simg, opts=_demo3_scale_opts(), masks=smasks, panel_id="5")
    figimage.append_sheet_panel(sheet_path, res5["panel"], figure_id=DEMO3_FIGURE_ID, replace=True)

    report = figread.read_sheet(load_json(sheet_path))
    write_json(report_path, report)
    check("report_status_success", report["status"] == "success", report["status"], "success")
    check("report_warnings_zero", report["counts"]["warnings"] == 0,
          report["counts"]["warnings"], 0)

    rp = {str(p["id"]): p for p in report["panels"]}
    # panel 1: line slopes and point counts
    for name in ("A", "B"):
        spec = want_panels["1"]["series"][name]
        got = next((s for s in rp["1"]["series"] if s["name"] == name), None)
        fit = ((got or {}).get("summary") or {}).get("linear_fit") or {}
        gs = fit.get("slope")
        check(f"line_{name}_slope", gs is not None and abs(gs - spec["slope"]) <= 0.03 * abs(spec["slope"]),
              gs, spec["slope"])
        gi = fit.get("intercept")
        check(f"line_{name}_intercept", gi is not None and abs(gi - spec["intercept"]) <= 0.05 * abs(spec["intercept"]),
              gi, spec["intercept"])
        check(f"line_{name}_points", bool(got) and got.get("n_points", 0) >= 150,
              (got or {}).get("n_points"), ">=150")
    # panel 2: bars + error upper
    gb = {str(b["name"]): b for b in rp["2"]["bars"]}
    for spec in want_panels["2"]["bars"]:
        b = gb.get(spec["name"]) or {}
        val = b.get("value")
        check(f"bar_{spec['name']}_value", val is not None and abs(val - spec["value"]) <= 0.15, val, spec["value"])
        eb = b.get("error_bar") or {}
        up = eb.get("upper")
        check(f"bar_{spec['name']}_upper", up is not None and abs(up - spec["err"]) <= 0.15, up, spec["err"])
        check(f"bar_{spec['name']}_kind", str(eb.get("kind") or "").lower() == "sd", eb.get("kind"), "sd")
    # panel 3: scatter points + correlation + fit
    sp = (rp["3"]["series"] or [{}])[0]
    check("scatter_n_points", sp.get("n_points") == len(want_panels["3"]["points"]),
          sp.get("n_points"), len(want_panels["3"]["points"]))
    sum3 = sp.get("summary") or {}
    gr = (sum3.get("correlation") or {}).get("pearson_r")
    check("scatter_pearson_r", gr is not None and abs(gr - want_panels["3"]["pearson_r"]) <= 0.005,
          gr, want_panels["3"]["pearson_r"])
    gsl = (sum3.get("linear_fit") or {}).get("slope")
    check("scatter_fit_slope", gsl is not None and abs(gsl - want_panels["3"]["slope"]) <= 0.03 * abs(want_panels["3"]["slope"]),
          gsl, want_panels["3"]["slope"])
    # panel 4: heatmap cells
    hm = rp["4"].get("heatmap") or {}
    cells = {(str(c["row"]), str(c["col"])): c for c in hm.get("cells") or []}
    worst = 0.0
    for i, row in enumerate(want_panels["4"]["row_labels"]):
        for j, col in enumerate(want_panels["4"]["col_labels"]):
            want = want_panels["4"]["values"][i][j]
            c = cells.get((row, col)) or {}
            gv = c.get("value")
            if gv is None:
                worst = None
                break
            worst = max(worst, abs(gv - want))
        if worst is None:
            break
    check("heatmap_cells_6", len([c for c in cells.values() if c.get("value") is not None]) == 6,
          len(cells), 6)
    check("heatmap_cell_max_err", worst is not None and worst <= 0.15, worst, "<=0.15")
    check("heatmap_unit", hm.get("unit") == want_panels["4"]["cbunit"], hm.get("unit"), want_panels["4"]["cbunit"])
    # panel 5: scale bar + measurement
    sb = rp["5"].get("scale_bar") or {}
    check("scale_bar_px", sb.get("px") == truth["scale"]["scale_bar"]["px"],
          sb.get("px"), truth["scale"]["scale_bar"]["px"])
    m0 = (rp["5"].get("measurements") or [{}])[0]
    mv = m0.get("value")
    check("scale_measure_value", mv is not None and abs(mv - truth["scale"]["measurement"]["value"]) <= 0.05,
          mv, truth["scale"]["measurement"]["value"])
    check("scale_measure_unit", m0.get("unit") == "um", m0.get("unit"), "um")

    case = _demo3_case(Path(fig_path).name, Path(scale_path).name, Path(table_path).name)
    write_json(case_path, case)
    result = build_demo3_result(case, report)
    write_json(result_path, result)
    tables = {"table_demo": table_path}
    audit1 = audit_result(result, case=case, report=report, tables=tables)
    if audit1["ok"]:
        result["verification"] = {"checked": audit1["counts"]["answers"], "issues": len(audit1["issues"]),
                                  "recomputed": audit1["counts"]["recomputed"], "ok": True,
                                  "method": "scripts/figaudit.py recomputed all 8 claims from report.json and table_demo.csv"}
        write_json(result_path, result)
    audit2 = audit_result(result, case=case, report=report, tables=tables)
    write_json(audit_path, audit2)

    passed = sum(1 for c in checks if c["ok"])
    print(f"demo3 out={out_dir} figure={Path(fig_path).name} scale={Path(scale_path).name} table={Path(table_path).name}")
    print(f"  panels_detected={len(layout['panels'])} sheet_panels={len(report['panels'])} "
          f"report_status={report['status']} warnings={report['counts']['warnings']}")
    for c in checks:
        if not c["ok"]:
            print(f"  CHECK FAIL {c['check']} got={c['got']} want={c['want']}")
    print(f"  truth_checks {passed}/{len(checks)} passed")
    print(f"  audit1 ok={audit1['ok']} issues={len(audit1['issues'])} counts={audit1['counts']}")
    print(f"  audit2 ok={audit2['ok']} issues={len(audit2['issues'])} "
          f"verification={result['verification'].get('ok')} checked={result['verification'].get('checked')} "
          f"recomputed={result['verification'].get('recomputed')}")
    for row in audit2["recomputed"]:
        print(f"  recompute {row['id']}: claimed={row['claimed']} {row.get('unit') or ''} "
              f"recomputed={row['recomputed']} tol={row['tolerance']:.4g} diff={row['diff']:.4g} ok={row['ok']}")
    for it in audit2["issues"]:
        print(f"  issue [{it['severity']}] {it['code']} {it['path']}: {it['message']}")
    ok_all = all(c["ok"] for c in checks) and audit2["ok"] and result["verification"].get("ok") is True
    return 0 if ok_all else 3


def cmd_case(args):
    pos, opts = _parse_args(args)
    _validate_opts("case", opts)
    if pos:
        opts.setdefault("input", pos[0])
    force = str(opts.get("force", "")).strip().lower() in ("1", "true", "yes", "on")
    res = figcase.run_case(opts.get("input") or "/input", opts.get("out") or "/app/output",
                           opts.get("work") or "/app/work", case_path=opts.get("case"), force=force)
    c = res["counts"]
    print(f"case_id={res['case_id']} status={res['status']} images={c['images']} tables={c['tables']} "
          f"pdfs={c['pdfs']} documents={c['documents']} others={c['others']}")
    print(f"  case_file={res['case_file'] or '-'} case_error={res['case_error'] or '-'}")
    print(f"  probe=work/{res['case_probe']} skeleton=work/{res['skeleton']} result=out/{res['result_name']} ({res['result_action']})")
    for img in res["materials"]["images"]:
        panels = " ".join(f"p{p['id']}:{p['bbox_px']}" for p in img.get("panels", [])) or "-"
        err = img.get("error") or "-"
        print(f"  image {img['file']} {img.get('width')}x{img.get('height')} format={img.get('format') or '?'} "
              f"decoded={bool(img.get('decoded'))} panels=[{panels}] error={err}")
    for tb in res["materials"]["tables"]:
        print(f"  table {tb['file']} parsed={bool(tb.get('parsed'))} format={tb.get('format') or '?'} "
              f"rows={tb.get('n_rows')} cols={tb.get('n_cols')} error={tb.get('error') or '-'}")
    for pdf in res["materials"]["pdfs"]:
        print(f"  pdf {pdf['file']} header={bool(pdf.get('pdf_header'))} encrypted={bool(pdf.get('encrypted'))} "
              f"pages~{pdf.get('pages_estimate')} image_streams={pdf.get('image_streams')}")
    for doc in res["materials"]["documents"]:
        print(f"  document {doc['file']} bytes={doc['size_bytes']}")
    for oth in res["materials"]["others"]:
        print(f"  other {oth['file']} bytes={oth['size_bytes']}")
    print("next_steps:")
    for i, step in enumerate(res["next_steps"], 1):
        print(f"  {i}. {step}")
    return 0


def cmd_extract(args):
    pos, opts = _parse_args(args)
    _validate_opts("extract", opts)
    if not pos:
        raise FigError("usage: extract <file.pdf|image> --out DIR [--limit 20]")
    out = opts.get("out") or "extracted"
    src = pos[0]
    if Path(src).suffix.lower() == ".pdf":
        try:
            limit = max(1, int(str(opts.get("limit", "20"))))
        except ValueError:
            raise FigError("extract: --limit expects an integer")
        res = figcase.extract_pdf_images(src, out, limit=limit)
        print(f"pdf={Path(src).name} extracted={res['n_extracted']} skipped={len(res['skipped'])} encrypted={res['encrypted']}")
        for it in res["extracted"]:
            print(f"  image {it['file']} {it['format']} {it['width']}x{it['height']} bytes={it['bytes']}")
        for it in res["skipped"]:
            print(f"  skipped #{it['index']}: {it['reason']}")
        return 0
    res = figcase.convert_image_file(src, out)
    print(f"image={res['file']} format={res['format']} size={res['width']}x{res['height']} out={res['out']}")
    return 0
