"""Standard-library audit for make_plot.py outputs.

Checks figure.svg (gid counts, text sizes 6-8 pt, font family, width/height,
group labels in x tick order, numeric y ticks, n labels, data geometry inside
the axes clip rectangle, text anchors inside the canvas), figure.png (600 dpi,
pixel size) and caption.txt (center wording, unique error-bar wording,
unit_name, technical replicates, paired/exclusion wording including excluded
individual IDs and per-group n). Statistics are recomputed with plot_core to
derive the expected element counts.

Usage:
    python -X utf8 scripts/audit.py <raw.csv> <design.json> <output_dir>
"""
from __future__ import annotations

import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import plot_core  # noqa: E402

MAX_HEIGHT_CM = 8.0
WIDTH_TOL_CM = 0.05
FONT_MIN = 6.0
FONT_MAX = 8.0


def normalize_text(text):
    return re.sub(r"\s+", " ", text).strip()


def expected_counts(stats):
    groups = stats["groups"]
    d = stats["design"]
    pts = sum(g["n"] for g in groups)
    mean = sum(1 for g in groups if g["n"] > 0)
    err = sum(1 for g in groups if g["n"] >= 2)
    pair = stats["groups"][0]["n"] if (d["paired"] and len(groups) >= 2) else 0
    return {"pts": pts, "mean": mean, "err": err, "pair": pair}


def audit_svg(svg_path, stats):
    problems, info = [], {}
    expected = expected_counts(stats)
    d = stats["design"]
    width_cm = float(d["width_cm"])
    info["expected_gid_counts"] = expected
    try:
        root = ET.parse(str(svg_path)).getroot()
    except (OSError, ET.ParseError) as exc:
        return ["cannot parse figure.svg: %s" % exc], info

    def local(tag):
        return tag.split("}")[-1]

    ids = [el.get("id") for el in root.iter() if el.get("id")]
    counts = {"pts": 0, "mean": 0, "err": 0, "pair": 0}
    data_ids = []
    for gid in ids:
        for prefix in counts:
            if gid == prefix or gid.startswith(prefix + "-"):
                counts[prefix] += 1
                data_ids.append(gid)
                break
    info["gid_counts"] = counts
    if len(data_ids) != len(set(data_ids)):
        problems.append("duplicate data gid values")
    for key, want in expected.items():
        if counts[key] != want:
            problems.append("gid %s count %d, expected %d" % (key, counts[key], want))

    width_attr = root.get("width", "").strip()
    height_attr = root.get("height", "").strip()
    m_w = re.match(r"^([0-9.]+)pt$", width_attr)
    m_h = re.match(r"^([0-9.]+)pt$", height_attr)
    svg_w_pt = svg_h_pt = None
    if not m_w or not m_h:
        problems.append("unexpected SVG width/height attributes: %r, %r" % (width_attr, height_attr))
    else:
        svg_w_pt = float(m_w.group(1))
        svg_h_pt = float(m_h.group(1))
        svg_w_cm = svg_w_pt / 72.0 * 2.54
        svg_h_cm = svg_h_pt / 72.0 * 2.54
        info["svg_width_cm"] = round(svg_w_cm, 4)
        info["svg_height_cm"] = round(svg_h_cm, 4)
        if abs(svg_w_cm - width_cm) > WIDTH_TOL_CM:
            problems.append("SVG width %.3f cm differs from width_cm %.3f" % (svg_w_cm, width_cm))
        if svg_h_cm > MAX_HEIGHT_CM + 0.005:
            problems.append("SVG height %.3f cm exceeds 8 cm" % svg_h_cm)

    texts, sizes, families = [], [], []
    for el in root.iter():
        if local(el.tag) != "text":
            continue
        texts.append(normalize_text("".join(el.itertext())))
        style = (el.get("style") or "") + ";" + (el.get("font") or "")
        for m in re.finditer(r"font-size:\s*([0-9.]+)px", style):
            sizes.append(float(m.group(1)))
        for m in re.finditer(r"font:\s*(?:[a-z ]+\s+)*([0-9.]+)px", style):
            sizes.append(float(m.group(1)))
        for m in re.finditer(r"font-family:\s*([^;]+)", style):
            families.append(m.group(1).strip())
    info["text_count"] = len(texts)
    info["font_sizes"] = sorted(set(sizes))
    info["font_families"] = sorted(set(families))
    if not sizes:
        problems.append("no font sizes found in SVG text elements")
    elif min(sizes) < FONT_MIN - 1e-6 or max(sizes) > FONT_MAX + 1e-6:
        problems.append("font sizes outside 6-8 pt: %s" % sorted(set(sizes)))
    if not families:
        problems.append("no font-family found in SVG text elements")
    elif not any("Arial" in fam for fam in families):
        problems.append("font-family does not mention Arial")

    text_set = set(texts)
    y_label = normalize_text(d["y_label"])
    if not any(t == y_label or y_label in t for t in texts):
        problems.append("y_label text not found in SVG")
    for g in stats["groups"]:
        if g["group"] not in text_set:
            problems.append("group label missing in SVG: %s" % g["group"])
        label = "n = %d" % g["n"]
        if label not in text_set:
            problems.append("n label missing in SVG: %s (%s)" % (label, g["group"]))
    n_texts = [t for t in texts if re.fullmatch(r"n = \d+", t)]
    if len(n_texts) != len(stats["groups"]):
        problems.append("expected %d n labels, found %d" % (len(stats["groups"]), len(n_texts)))

    # --- x tick labels must match the configured group order exactly ---
    def axis_tick_labels(prefix):
        items = []
        pattern = re.compile(prefix + r"_(\d+)$")
        for el in root.iter():
            gid = el.get("id") or ""
            m = pattern.match(gid)
            if not m:
                continue
            pieces = [normalize_text("".join(t.itertext())) for t in el.iter() if local(t.tag) == "text"]
            items.append((int(m.group(1)), " ".join(p for p in pieces if p)))
        items.sort()
        return [t for _, t in items]

    x_ticks = axis_tick_labels("xtick")
    y_ticks = axis_tick_labels("ytick")
    info["xtick_labels"] = x_ticks
    info["ytick_labels"] = y_ticks
    want_labels = [normalize_text(g["group"]) for g in stats["groups"]]
    if x_ticks != want_labels:
        problems.append("x tick labels %r do not match groups order %r" % (x_ticks, want_labels))
    if len(y_ticks) < 2:
        problems.append("y axis has fewer than 2 tick labels: %r" % (y_ticks,))
    else:
        y_vals = []
        for label in y_ticks:
            try:
                y_vals.append(float(label.replace("\u2212", "-")))
            except ValueError:
                problems.append("non-numeric y tick label: %r" % (label,))
        if len(y_vals) == len(y_ticks):
            if any(b <= a for a, b in zip(y_vals, y_vals[1:])):
                problems.append("y tick labels are not strictly increasing: %r" % (y_ticks,))
            if d["scale"] == "log" and any(v <= 0 for v in y_vals):
                problems.append("log axis has non-positive tick labels: %r" % (y_ticks,))

    # --- data geometry must lie inside the axes clip rectangle ---
    parent = {}
    for p in root.iter():
        for child in p:
            parent[child] = p

    def float_attr(el, name):
        try:
            return float(el.get(name))
        except (TypeError, ValueError):
            return None

    clip_rects = {}
    for el in root.iter():
        gid = el.get("id") or ""
        if local(el.tag) == "clipPath" and gid:
            for child in el:
                if local(child.tag) == "rect":
                    rx, ry = float_attr(child, "x"), float_attr(child, "y")
                    rw, rh = float_attr(child, "width"), float_attr(child, "height")
                    if None not in (rx, ry, rw, rh):
                        clip_rects[gid] = (rx, ry, rx + rw, ry + rh)

    def inside_defs(el):
        cur = el
        while cur in parent:
            cur = parent[cur]
            if local(cur.tag) == "defs":
                return True
        return False

    num_re = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")

    def geometry_points(gid_el):
        pts = []
        for el in gid_el.iter():
            if inside_defs(el):
                continue
            tag = local(el.tag)
            if tag == "use":
                x, y = float_attr(el, "x"), float_attr(el, "y")
                if x is not None and y is not None:
                    pts.append((x, y))
            elif tag == "path":
                nums = [float(n) for n in num_re.findall(el.get("d") or "")]
                for i in range(0, len(nums) - 1, 2):
                    pts.append((nums[i], nums[i + 1]))
        return pts

    def clip_rect_of(gid_el):
        starts = [gid_el] + [el for el in gid_el.iter() if el is not gid_el]
        for start in starts:
            cur = start
            while True:
                attr = cur.get("clip-path") or ""
                m = re.search(r"url\(#([^)]+)\)", attr)
                if m and m.group(1) in clip_rects:
                    return clip_rects[m.group(1)]
                if cur not in parent:
                    break
                cur = parent[cur]
        return None

    checked, outside = 0, []
    for el in root.iter():
        gid = el.get("id") or ""
        if not any(gid == k or gid.startswith(k + "-") for k in counts):
            continue
        pts = geometry_points(el)
        if not pts:
            problems.append("data element %s has no drawable geometry" % gid)
            continue
        rect = clip_rect_of(el)
        if rect is None:
            problems.append("data element %s has no axes clip rectangle" % gid)
            continue
        x0, y0, x1, y1 = rect
        for px, py in pts:
            if px < x0 - 3.0 or px > x1 + 3.0 or py < y0 - 3.0 or py > y1 + 3.0:
                outside.append(gid)
                break
        checked += 1
    info["geometry"] = {"elements": checked, "outside": len(outside)}
    if outside:
        problems.append("data elements outside axes: %s" % ", ".join(outside[:5]))

    # --- text anchors must stay inside the canvas ---
    if svg_w_pt and svg_h_pt:
        for el in root.iter():
            if local(el.tag) != "text":
                continue
            x, y = float_attr(el, "x"), float_attr(el, "y")
            if x is None or y is None:
                continue
            if x < -0.5 or x > svg_w_pt + 0.5 or y < -0.5 or y > svg_h_pt + 0.5:
                snippet = normalize_text("".join(el.itertext()))[:30]
                problems.append("text anchor outside canvas: %r at (%.1f, %.1f)" % (snippet, x, y))
    return problems, info


def audit_caption(caption, stats):
    problems, info = [], {}
    d = stats["design"]
    groups = stats["groups"]
    if not caption.strip():
        return ["caption.txt is empty"], info
    low = caption.lower()
    if d["unit_name"] not in caption:
        problems.append("caption lacks unit_name: %s" % d["unit_name"])
    unit = d["columns"]["unit"]
    if unit not in caption:
        problems.append("caption lacks unit column name: %s" % unit)
    if d["scale"] == "log":
        if "geometric mean" not in low:
            problems.append("log caption lacks geometric mean")
        if "arithmetic mean" in low:
            problems.append("log caption wrongly mentions arithmetic mean")
    else:
        if "arithmetic mean" not in low:
            problems.append("linear caption lacks arithmetic mean")
        if "geometric mean" in low:
            problems.append("linear caption wrongly mentions geometric mean")
    found = {
        "SD": re.search(r"\bSD\b", caption) is not None,
        "SEM": re.search(r"\bSEM\b", caption) is not None,
        "CI95": bool(re.search(r"95%\s*CI\b", caption)) or bool(re.search(r"95%\s*confidence interval", caption, re.I)),
    }
    info["error_tokens"] = found
    if not found[d["error_bar"]]:
        problems.append("caption lacks requested error bar wording: %s" % plot_core.error_token(d["error_bar"]))
    for other in ("SD", "SEM", "CI95"):
        if other != d["error_bar"] and found[other]:
            problems.append("caption mentions conflicting error bar wording: %s" % plot_core.error_token(other))
    if d["columns"]["technical"]:
        if "technical replicates" not in caption:
            problems.append("caption lacks technical replicates wording")
    else:
        if "technical" in low:
            problems.append("caption mentions technical replicates when columns.technical is null")
    if d["paired"]:
        if "paired" not in low:
            problems.append("paired caption lacks paired wording")
        if "exclud" not in low:
            problems.append("paired caption lacks exclusion rule wording")
        excluded = stats.get("excluded_units") or []
        if excluded:
            missing_ids = [u for u in excluded[:15] if u not in caption]
            if missing_ids:
                problems.append("paired caption lacks excluded individuals: %s" % ", ".join(missing_ids))
            info["excluded_units"] = list(excluded)
    for g in groups:
        if g["group"] not in caption:
            problems.append("caption lacks group name: %s" % g["group"])
        if ("n = %d" % g["n"]) not in caption:
            problems.append("caption lacks n = %d for group %s" % (g["n"], g["group"]))
    return problems, info


def audit_png(png_path, stats):
    problems, info = [], {}
    width_cm = float(stats["design"]["width_cm"])
    try:
        data = Path(png_path).read_bytes()
    except OSError as exc:
        return ["cannot read figure.png: %s" % exc], info
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ["figure.png has no PNG signature"], info
    pos = 8
    ihdr = None
    phys = None
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR" and length >= 8:
            ihdr = struct.unpack(">II", chunk[:8])
        elif ctype == b"pHYs" and length >= 9:
            phys = struct.unpack(">IIB", chunk[:9])
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if ihdr is None:
        problems.append("PNG has no IHDR chunk")
    else:
        info["png_px"] = {"width": ihdr[0], "height": ihdr[1]}
        expect_w = width_cm / 2.54 * 600.0
        if abs(ihdr[0] - expect_w) > 2.5:
            problems.append("PNG width %d px, expected about %.1f px at 600 dpi" % (ihdr[0], expect_w))
        png_h_cm = ihdr[1] / 600.0 * 2.54
        info["png_height_cm"] = round(png_h_cm, 4)
        if png_h_cm > MAX_HEIGHT_CM + 0.02:
            problems.append("PNG height %.3f cm exceeds 8 cm" % png_h_cm)
    if phys is None or phys[2] != 1:
        problems.append("PNG has no pHYs meter unit chunk")
    else:
        dpi = phys[0] * 0.0254
        info["png_dpi"] = round(dpi, 3)
        if abs(dpi - 600.0) > 1.0:
            problems.append("PNG dpi %.2f is not 600" % dpi)
    return problems, info


def audit(raw_path, design_path, out_dir):
    stats = plot_core.compute(raw_path, design_path)
    out = Path(out_dir)
    problems, info = [], {}
    svg_path = out / "figure.svg"
    png_path = out / "figure.png"
    cap_path = out / "caption.txt"
    for path in (svg_path, png_path, cap_path):
        if not path.is_file():
            problems.append("missing output file: %s" % path.name)
    if svg_path.is_file():
        p, i = audit_svg(svg_path, stats)
        problems += p
        info["svg"] = i
    if png_path.is_file():
        p, i = audit_png(png_path, stats)
        problems += p
        info["png"] = i
    if cap_path.is_file():
        caption = cap_path.read_text(encoding="utf-8")
        p, i = audit_caption(caption, stats)
        problems += p
        info["caption"] = i
    return {"ok": not problems, "problems": problems, "info": info}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3:
        print("usage: python -X utf8 scripts/audit.py <raw.csv> <design.json> <output_dir>", file=sys.stderr)
        return 2
    try:
        report = audit(argv[0], argv[1], argv[2])
    except plot_core.DesignError as exc:
        print("design error: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
