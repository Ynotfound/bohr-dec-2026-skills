"""Pure-stdlib PNG probe, synthetic chart renderer and axis/curve scanner.

Supports 8-bit grayscale/RGB/gray+alpha/RGBA non-interlaced PNG files. Palette,
16-bit and interlaced files are rejected with a readable diagnostic. The
synthetic chart renders an L-shaped frame with ticks and one curve so the
pixel-to-data path can be tested without shipping binary images.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

from figio import FigError, parse_number
from figcal import calibrate_axis, px_to_value

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png(path):
    """Decode an 8-bit non-interlaced PNG into gray rows (0..255)."""
    p = Path(path)
    if not p.is_file():
        raise FigError(f"{p.name}: image file not found")
    data = p.read_bytes()
    if not data.startswith(PNG_SIG):
        raise FigError(f"{p.name}: not a PNG file (bad signature)")
    pos = 8
    idat = []
    ihdr = None
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        pos += 8
        if pos + length + 4 > len(data):
            raise FigError(f"{p.name}: truncated PNG chunk {ctype.decode('latin1', 'replace')}")
        chunk = data[pos:pos + length]
        crc_blob = data[pos + length:pos + length + 4]
        if zlib.crc32(ctype + chunk) & 0xffffffff != struct.unpack(">I", crc_blob)[0]:
            raise FigError(f"{p.name}: CRC mismatch in chunk {ctype.decode('latin1', 'replace')}")
        pos += length + 4
        if ctype == b"IHDR":
            if length != 13:
                raise FigError(f"{p.name}: malformed IHDR header")
            ihdr = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise FigError(f"{p.name}: missing IHDR header")
    width, height, depth, ctype, comp, filt, interlace = ihdr
    if depth != 8:
        raise FigError(f"{p.name}: unsupported bit depth {depth}; export an 8-bit PNG")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if channels is None:
        raise FigError(f"{p.name}: unsupported PNG color type {ctype}; use 8-bit grayscale or RGB, not a palette")
    if comp != 0 or filt != 0:
        raise FigError(f"{p.name}: unsupported PNG compression or filter method")
    if interlace != 0:
        raise FigError(f"{p.name}: interlaced PNG is not supported; re-save without interlacing")
    if not idat:
        raise FigError(f"{p.name}: no image data (IDAT) found")
    if width <= 0 or height <= 0 or width * height > 25000000:
        raise FigError(f"{p.name}: invalid or oversized dimensions {width}x{height}")
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise FigError(f"{p.name}: corrupt image data ({exc})")
    stride = width * channels
    if len(raw) != height * (stride + 1):
        raise FigError(f"{p.name}: image data size does not match the header")
    rows = []
    prev = bytearray(stride)
    off = 0
    for _ in range(height):
        ft = raw[off]
        line = bytearray(raw[off + 1:off + 1 + stride])
        off += stride + 1
        if ft == 0:
            pass
        elif ft == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xff
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xff
        elif ft == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xff
        elif ft == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                up = prev[i]
                upleft = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, up, upleft)) & 0xff
        else:
            raise FigError(f"{p.name}: unknown PNG scanline filter {ft}")
        prev = line
        if channels == 1:
            rows.append(list(line))
        elif channels == 2:
            rows.append([line[i * 2] for i in range(width)])
        else:
            rows.append([(line[i * channels] + line[i * channels + 1] + line[i * channels + 2]) // 3 for i in range(width)])
    return {"width": width, "height": height, "gray": rows, "source": p.name}


def _chunk(ctype, payload):
    return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", zlib.crc32(ctype + payload) & 0xffffffff)


def write_gray_png(path, width, height, gray):
    raw = bytearray()
    for row in gray:
        raw.append(0)
        raw.extend(int(max(0, min(255, v))) for v in row)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    blob = PNG_SIG + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + _chunk(b"IEND", b"")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)


def synthetic_spectrum_spec():
    """Fictional chart definition used by the demo and tests (not real data)."""
    return {
        "name": "synthetic-spectrum",
        "note": "Fictional synthetic chart drawn by figscan.py; not a real measurement.",
        "width": 640,
        "height": 420,
        "box": {"left": 80, "right": 600, "top": 50, "bottom": 350},
        "x": {"min": 380.0, "max": 720.0, "ticks": [400, 450, 500, 550, 600, 650, 700],
              "scale": "linear", "unit": "nm", "label": "Wavelength (nm)"},
        "y": {"min": 0.05, "max": 200.0, "ticks": [0.1, 1.0, 10.0, 100.0],
              "scale": "log10", "unit": "a.u.", "label": "Absorbance (a.u.)"},
        "peak": {"center": 532.0, "width": 18.0, "amplitude": 45.0, "offset": 0.5},
        "curve_half_thickness": 1,
    }


def synthetic_y(x, peak):
    return peak["offset"] + peak["amplitude"] * math.exp(-((x - peak["center"]) / peak["width"]) ** 2)


def map_x(spec, x):
    b = spec["box"]
    xcfg = spec["x"]
    return b["left"] + (x - xcfg["min"]) / (xcfg["max"] - xcfg["min"]) * (b["right"] - b["left"])


def map_y(spec, y):
    b = spec["box"]
    ycfg = spec["y"]
    lo, hi = ycfg["min"], ycfg["max"]
    if ycfg["scale"] == "log10":
        frac = (math.log10(y) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    else:
        frac = (y - lo) / (hi - lo)
    return b["bottom"] - frac * (b["bottom"] - b["top"])


def render_synthetic_chart(spec=None):
    """Return (gray_rows, spec) for a clean L-shaped synthetic plot."""
    spec = spec or synthetic_spectrum_spec()
    w, h, b = spec["width"], spec["height"], spec["box"]
    gray = [[255] * w for _ in range(h)]

    def dot(x, y):
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < w and 0 <= yi < h:
            gray[yi][xi] = 0

    for x in range(b["left"], b["right"] + 1):
        dot(x, b["bottom"])
    for y in range(b["top"], b["bottom"] + 1):
        dot(b["left"], y)
    for v in spec["x"]["ticks"]:
        px = map_x(spec, float(v))
        for yy in range(b["bottom"] + 2, b["bottom"] + 8):
            dot(px, yy)
    for v in spec["y"]["ticks"]:
        py = map_y(spec, float(v))
        for xx in range(b["left"] - 7, b["left"] - 1):
            dot(xx, py)
    half = int(spec.get("curve_half_thickness", 1))
    for col in range(b["left"] + 3, b["right"] - 2):
        x_val = spec["x"]["min"] + (col - b["left"]) / (b["right"] - b["left"]) * (spec["x"]["max"] - spec["x"]["min"])
        py = map_y(spec, synthetic_y(x_val, spec["peak"]))
        for dy in range(-half, half + 1):
            yy = int(round(py)) + dy
            if b["top"] + 2 <= yy <= b["bottom"] - 3:
                dot(col, yy)
    return gray, spec


def _longest_run_index(flags):
    best = cur = start = best_start = 0
    for i, f in enumerate(flags):
        if f:
            if cur == 0:
                start = i
            cur += 1
            if cur > best:
                best, best_start = cur, start
        else:
            cur = 0
    return best, best_start


def _clusters(indices):
    out = []
    for i in sorted(indices):
        if out and i - out[-1][-1] <= 2:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def scan_chart(img, x_labels, y_labels, x_scale="auto", y_scale="auto", dark_threshold=128, px_sigma=0.5):
    """Locate an L-shaped frame, detect tick pixels, calibrate both axes and trace one curve.

    x_labels run left to right; y_labels run bottom to top (lowest tick first).
    """
    if not isinstance(img, dict) or "gray" not in img:
        raise FigError("scan: expected an image dict returned by read_png")
    xv = [parse_number(v, f"x tick label #{i + 1}") for i, v in enumerate(x_labels or [])]
    yv = [parse_number(v, f"y tick label #{i + 1}") for i, v in enumerate(y_labels or [])]
    if not xv or not yv:
        raise FigError("scan: both x_labels and y_labels are required (visible tick values)")
    w, h = img["width"], img["height"]
    g = img["gray"]
    dark = [[1 if g[y][x] < dark_threshold else 0 for x in range(w)] for y in range(h)]
    row_runs = [_longest_run_index(dark[y]) for y in range(h)]
    col_runs = [_longest_run_index([dark[y][x] for y in range(h)]) for x in range(w)]
    max_row_run = max(n for n, _s in row_runs) if row_runs else 0
    max_col_run = max(n for n, _s in col_runs) if col_runs else 0
    row_thr = max(20, int(0.60 * max_row_run))
    col_thr = max(20, int(0.60 * max_col_run))
    row_cl = _clusters([y for y, (n, _s) in enumerate(row_runs) if n >= row_thr])
    col_cl = _clusters([x for x, (n, _s) in enumerate(col_runs) if n >= col_thr])
    if not row_cl or not col_cl:
        raise FigError("axis scan: could not find a long horizontal and vertical axis line; use a reading sheet instead")
    if len(row_cl) > 1 or len(col_cl) > 1:
        raise FigError(f"axis scan: found {len(row_cl)} horizontal and {len(col_cl)} vertical line candidates; keep a clean L-shaped frame or use a reading sheet")
    bottom_row = int(round(sum(row_cl[0]) / len(row_cl[0])))
    left_col = int(round(sum(col_cl[0]) / len(col_cl[0])))
    n_row, start_x = row_runs[bottom_row]
    n_col, start_y = col_runs[left_col]
    left_edge, right_edge = start_x, start_x + n_row - 1
    top_edge, bottom_edge = start_y, start_y + n_col - 1
    if abs(left_edge - left_col) > 2 or abs(bottom_edge - bottom_row) > 2:
        raise FigError(f"axis scan: axis lines do not meet as an L-shaped frame (left {left_edge}/{left_col}, bottom {bottom_edge}/{bottom_row})")
    frame = {"left": left_edge, "right": right_edge, "top": top_edge, "bottom": bottom_row}
    if right_edge - left_edge < 40 or bottom_row - top_edge < 40:
        raise FigError(f"axis scan: plot frame too small to scan ({right_edge - left_edge}x{bottom_row - top_edge} px)")
    tick_cols = []
    for x in range(left_edge + 2, right_edge - 1):
        if sum(dark[y][x] for y in range(bottom_row + 2, min(h, bottom_row + 8))) >= 4:
            tick_cols.append(x)
    tick_centers_x = [sum(c) / len(c) for c in _clusters(tick_cols)]
    tick_rows = []
    for y in range(top_edge + 2, bottom_row - 1):
        if sum(dark[y][x] for x in range(max(0, left_col - 7), left_col - 1)) >= 4:
            tick_rows.append(y)
    tick_centers_y = [sum(c) / len(c) for c in _clusters(tick_rows)]
    if len(tick_centers_x) != len(xv):
        raise FigError(f"axis scan: detected {len(tick_centers_x)} x ticks at pixels {tick_centers_x} but got {len(xv)} x labels; match labels to visible ticks")
    if len(tick_centers_y) != len(yv):
        raise FigError(f"axis scan: detected {len(tick_centers_y)} y ticks at pixels {tick_centers_y} but got {len(yv)} y labels; match labels to visible ticks")
    cal_x = calibrate_axis({"scale": x_scale, "ticks": list(zip(tick_centers_x, xv))}, what="x_axis", px_sigma=px_sigma)
    cal_y = calibrate_axis({"scale": y_scale, "ticks": list(zip(tick_centers_y, list(reversed(yv))))}, what="y_axis", px_sigma=px_sigma)
    for cal in (cal_x, cal_y):
        if not cal.get("calibrated"):
            msgs = "; ".join(f["message"] for f in cal.get("flags", [])) or "calibration failed"
            raise FigError(f"axis scan: {msgs}")
    trace = []
    for x in range(left_edge + 3, right_edge - 2):
        ys = [y for y in range(top_edge + 2, bottom_row - 2) if dark[y][x]]
        if not ys:
            continue
        grp = max(_clusters(ys), key=len)
        py = sum(grp) / len(grp)
        trace.append({"px": float(x), "py": py, "x": px_to_value(cal_x, x), "y": px_to_value(cal_y, py)})
    if not trace:
        raise FigError("axis scan: no curve pixels found inside the plot frame")
    return {"image": img.get("source"), "size": [w, h], "frame": frame, "x_axis": cal_x, "y_axis": cal_y,
            "ticks": {"x_px": tick_centers_x, "y_px": tick_centers_y}, "trace": trace}


def naive_frame_calibration(frame, x_labels, y_labels):
    """Naive shortcut: map frame edges linearly onto the first/last tick labels."""
    xs = [parse_number(v) for v in x_labels]
    ys = [parse_number(v) for v in y_labels]
    width = frame["right"] - frame["left"]
    height = frame["bottom"] - frame["top"]
    if width <= 0 or height <= 0:
        raise FigError("naive baseline: frame has no extent")
    ax = (xs[-1] - xs[0]) / width
    bx = xs[0] - ax * frame["left"]
    ay = (ys[-1] - ys[0]) / height
    by = ys[0] + ay * frame["bottom"]
    return {"x": {"a": ax, "b": bx}, "y": {"a": -ay, "b": by},
            "note": "frame edges mapped linearly to first/last tick labels; log axes ignored"}
