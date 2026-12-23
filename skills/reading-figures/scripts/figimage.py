"""Image-level helpers for reading real figure images (RGB pixels -> geometry).

All functions work on the RGB image dict produced by figdecode.decode_image
({"width", "height", "rows": [bytes(3*w), ...]}) and plain JSON-like dicts, so
they can be driven from figure_skill.py, the demo builders and the tests.
Pure standard library, offline, deterministic.

Conventions used throughout:
- "ink" pixels differ from the estimated background colour;
- "strong" pixels are dark or saturated (spines, ticks, text, coloured curves);
- horizontal bands use `pos` = y, `start`/`end` = x range;
  vertical bands use `pos` = x, `start`/`end` = y range.
"""
from __future__ import annotations

import json
import math
import os
from collections import Counter

from figdecode import decode_image, luma, write_rgb_png
from figio import FigError, parse_number, round_with_sigma
from figcal import calibrate_axis, px_to_value, value_to_px, value_with_sigma, is_extrapolated


def hex_to_rgb(text):
    t = str(text).strip().lstrip("#")
    if len(t) == 3:
        t = "".join(c * 2 for c in t)
    if len(t) != 6:
        raise FigError(f"colour {text!r}: expected #rgb or #rrggbb")
    try:
        return (int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16))
    except ValueError:
        raise FigError(f"colour {text!r}: expected hex digits")


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def color_dist(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


def contrast(rgb):
    return max(rgb) - min(rgb)


def load_image(path):
    return decode_image(path)


def estimate_background(img):
    """Most common colour along the outer 2-pixel frame (figure background)."""
    w, h = img["width"], img["height"]
    rows = img["rows"]
    cnt = Counter()
    step_x = max(1, w // 160)
    step_y = max(1, h // 120)
    for y in (0, 1, h - 2, h - 1):
        if 0 <= y < h:
            row = rows[y]
            for x in range(0, w, step_x):
                p = row[x * 3:x * 3 + 3]
                cnt[(p[0], p[1], p[2])] += 1
    for x in (0, 1, w - 2, w - 1):
        if 0 <= x < w:
            for y in range(0, h, step_y):
                row = rows[y]
                p = row[x * 3:x * 3 + 3]
                cnt[(p[0], p[1], p[2])] += 1
    if not cnt:
        return (255, 255, 255)
    return cnt.most_common(1)[0][0]


def build_masks(img, bg=None, ink_tol=36):
    """Return ink/strong pixel masks (list of bytearrays, 1 = true) and polarity."""
    w, h = img["width"], img["height"]
    bg = tuple(bg) if bg is not None else estimate_background(img)
    bg_l = luma(bg[0], bg[1], bg[2])
    light_bg = bg_l >= 110
    ink_rows, strong_rows = [], []
    for row in img["rows"]:
        ink = bytearray(w)
        strong = bytearray(w)
        for x in range(w):
            i = x * 3
            r, g, b = row[i], row[i + 1], row[i + 2]
            dr = r - bg[0]
            dg = g - bg[1]
            db = b - bg[2]
            dr = dr if dr >= 0 else -dr
            dg = dg if dg >= 0 else -dg
            db = db if db >= 0 else -db
            d = dr if dr >= dg else dg
            if db > d:
                d = db
            if d <= ink_tol:
                continue
            ink[x] = 1
            l = (299 * r + 587 * g + 114 * b) // 1000
            if light_bg:
                if l <= 145 and bg_l - l >= 55:
                    strong[x] = 1
            elif l - bg_l >= 55:
                strong[x] = 1
            if not strong[x]:
                mx = r if r >= g else g
                if b > mx:
                    mx = b
                mn = r if r <= g else g
                if b < mn:
                    mn = b
                if mx - mn >= 64:
                    strong[x] = 1
        ink_rows.append(ink)
        strong_rows.append(strong)
    return {"ink": ink_rows, "strong": strong_rows, "bg": bg, "bg_luma": bg_l, "light_bg": light_bg}


def column_masks(mask_rows):
    h = len(mask_rows)
    w = len(mask_rows[0]) if h else 0
    cols = [bytearray(h) for _ in range(w)]
    for y, row in enumerate(mask_rows):
        for x, v in enumerate(row):
            if v:
                cols[x][y] = 1
    return cols


def ink_bbox(mask_rows, margin=0):
    h = len(mask_rows)
    w = len(mask_rows[0]) if h else 0
    x0, y0, x1, y1 = w, h, -1, -1
    for y, row in enumerate(mask_rows):
        if not any(row):
            continue
        if y < y0:
            y0 = y
        y1 = y
        first = row.find(1)
        last = row.rfind(1)
        if first >= 0 and first < x0:
            x0 = first
        if last > x1:
            x1 = last
    if x1 < 0:
        return None
    return (max(0, x0 - margin), max(0, y0 - margin), min(w - 1, x1 + margin), min(h - 1, y1 + margin))


def color_histogram(img, bg=None, top=8, tol=36):
    """Dominant non-background colours (quantised to 16 levels per channel)."""
    bg = tuple(bg) if bg is not None else estimate_background(img)
    counts = Counter()
    sums = {}
    for row in img["rows"]:
        for x in range(0, img["width"]):
            i = x * 3
            r, g, b = row[i], row[i + 1], row[i + 2]
            if max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2])) <= tol:
                continue
            key = (r >> 4, g >> 4, b >> 4)
            counts[key] += 1
            s = sums.get(key)
            if s is None:
                sums[key] = [r, g, b]
            else:
                s[0] += r
                s[1] += g
                s[2] += b
    total = sum(counts.values()) or 1
    out = []
    for key, n in counts.most_common(top):
        s = sums[key]
        rgb = (s[0] // n, s[1] // n, s[2] // n)
        out.append({"rgb": list(rgb), "hex": rgb_to_hex(rgb), "pixels": n,
                    "share": round(n / total, 4), "contrast": contrast(rgb)})
    return out


def longest_run(flags, lo, hi, gap=1):
    """Longest run of truthy values in flags[lo:hi], bridging gaps of <= gap zeros."""
    best_len = 0
    best_s = lo
    best_e = lo - 1
    i = lo
    while i < hi:
        while i < hi and not flags[i]:
            i += 1
        if i >= hi:
            break
        s = i
        last = i
        j = i + 1
        while j < hi:
            if flags[j]:
                last = j
                j += 1
            elif gap and j + 1 < hi and flags[j + 1] and (j - last) <= gap:
                j += 1
            else:
                break
        e = last
        L = e - s + 1
        if L > best_len:
            best_len, best_s, best_e = L, s, e
        i = j if j > last else last + 1
    return best_len, best_s, best_e


def _merge_bands(cand, orient):
    groups = []
    cur = None
    for pos, s, e, L in cand:
        if cur is not None and pos - cur["last"] <= 1 and abs(s - cur["start"]) <= 6 and abs(e - cur["end"]) <= 6:
            cur["items"].append((pos, s, e, L))
            cur["last"] = pos
        else:
            if cur is not None:
                groups.append(cur)
            cur = {"items": [(pos, s, e, L)], "last": pos, "start": s, "end": e}
    if cur is not None:
        groups.append(cur)
    out = []
    for g in groups:
        items = g["items"]
        lmax = max(it[3] for it in items)
        good = [it for it in items if it[3] >= 0.8 * lmax]
        pos = sum(it[0] for it in good) / len(good)
        start = sum(it[1] for it in good) / len(good)
        end = sum(it[2] for it in good) / len(good)
        out.append({"orient": orient, "pos": round(pos, 2), "thick": len(good),
                    "start": round(start, 2), "end": round(end, 2), "len": round(end - start + 1, 2)})
    return out


def detect_bands(mask_rows, axis="h", min_frac=0.18, gap=1):
    """Detect long straight line bands (spines, frame edges, gridlines)."""
    h = len(mask_rows)
    w = len(mask_rows[0]) if h else 0
    cand = []
    if axis == "h":
        min_len = max(20, int(min_frac * w))
        for y in range(h):
            L, s, e = longest_run(mask_rows[y], 0, w, gap)
            if L >= min_len:
                cand.append((y, s, e, L))
        return _merge_bands(cand, "h")
    cols = column_masks(mask_rows)
    min_len = max(20, int(min_frac * h))
    for x in range(len(cols)):
        L, s, e = longest_run(cols[x], 0, h, gap)
        if L >= min_len:
            cand.append((x, s, e, L))
    return _merge_bands(cand, "v")


def _reading_order(rects):
    """Sort panels top-to-bottom (rows) then left-to-right."""
    if not rects:
        return []
    heights = sorted(r["bottom"] - r["top"] for r in rects)
    tol = max(8.0, 0.5 * heights[len(heights) // 2])
    ordered = sorted(rects, key=lambda r: r["top"])
    rows = []
    for r in ordered:
        if rows and abs(r["top"] - rows[-1][0]["top"]) <= tol:
            rows[-1].append(r)
        else:
            rows.append([r])
    out = []
    for row in rows:
        row.sort(key=lambda r: r["left"])
        out.extend(row)
    return out


def _is_thin_stroke(img, x, y, axis, ref, tol=60, max_thick=6):
    """True when the stroke of colour `ref` through (x, y) is thin perpendicular to `axis`."""
    w, h = img["width"], img["height"]
    dx, dy = (0, 1) if axis == "h" else (1, 0)
    t = 1
    for sign in (-1, 1):
        k = 1
        while k <= max_thick:
            xx, yy = x + sign * k * dx, y + sign * k * dy
            if xx < 0 or xx >= w or yy < 0 or yy >= h:
                break
            rgb = _sample_rgb(img, xx, yy)
            if max(abs(rgb[0] - ref[0]), abs(rgb[1] - ref[1]), abs(rgb[2] - ref[2])) > tol:
                break
            t += 1
            k += 1
        if t > max_thick:
            return False
    return True


def _spine_candidates(img, mask_rows, axis, min_frac=0.18):
    """Thin straight strokes long enough to be axis spines; several collinear segments per row/col."""
    h = len(mask_rows)
    w = len(mask_rows[0]) if h else 0
    lines = mask_rows if axis == "h" else column_masks(mask_rows)
    span = w if axis == "h" else h
    min_len = max(10, min_frac * span)
    segs = []
    for pos in range(len(lines)):
        row = lines[pos]
        i = 0
        while i < span:
            while i < span and not row[i]:
                i += 1
            s = i
            while i < span and row[i]:
                i += 1
            e = i - 1
            if e - s + 1 < min_len:
                continue
            ok = 0
            for frac in (0.2, 0.5, 0.8):
                q = int(round(s + frac * (e - s)))
                x, y = (q, pos) if axis == "h" else (pos, q)
                if _is_thin_stroke(img, x, y, axis, _sample_rgb(img, x, y)):
                    ok += 1
            if ok >= 2:
                segs.append((pos, float(s), float(e), e - s + 1))
    out = []
    used = [False] * len(segs)
    for i in range(len(segs)):
        if used[i]:
            continue
        p, s, e, L = segs[i]
        used[i] = True
        group = [(p, s, e, L)]
        changed = True
        while changed:
            changed = False
            for j in range(len(segs)):
                if used[j]:
                    continue
                p2, s2, e2, L2 = segs[j]
                if any(abs(p2 - gp) <= 2 and abs(s2 - gs) <= 6 and abs(e2 - ge) <= 6 for (gp, gs, ge, _gL) in group):
                    group.append((p2, s2, e2, L2))
                    used[j] = True
                    changed = True
        lmax = max(g[3] for g in group)
        good = [g for g in group if g[3] >= 0.8 * lmax]
        pos = sum(g[0] for g in good) / len(good)
        start = sum(g[1] for g in good) / len(good)
        end = sum(g[2] for g in good) / len(good)
        out.append({"pos": round(pos, 2), "start": round(start, 2), "end": round(end, 2), "len": int(lmax)})
    out.sort(key=lambda c: (c["pos"], c["start"]))
    return out


def find_panels(img, masks=None, bg=None, min_frac=0.18, min_size=36):
    """Locate plot rectangles from axis-spine corners (L-frame or full box)."""
    masks = masks or build_masks(img, bg)
    w, h = img["width"], img["height"]
    hs = _spine_candidates(img, masks["strong"], "h", min_frac)
    vs = _spine_candidates(img, masks["strong"], "v", min_frac)
    tol = 5.0
    rects = []
    for v in vs:
        for b in hs:
            if not (b["start"] - tol <= v["pos"] <= b["end"] + tol and v["start"] - tol <= b["pos"] <= v["end"] + tol):
                continue
            left, bottom = v["pos"], b["pos"]
            top = v["start"]
            right = b["end"]
            snap_t = [o["pos"] for o in hs if abs(o["pos"] - top) <= 4 and o["start"] - 8 <= left and o["end"] >= left + 10]
            if snap_t:
                top = min(snap_t, key=lambda q: abs(q - top))
            snap_r = [u["pos"] for u in vs if abs(u["pos"] - right) <= 4 and u["start"] - 8 <= top and u["end"] >= top + 10]
            if snap_r:
                right = min(snap_r, key=lambda q: abs(q - right))
            if right - left < min_size or bottom - top < min_size:
                continue
            has_top = any(abs(o["pos"] - top) <= 3 and o["start"] - 8 <= left and abs(o["end"] - right) <= 10 for o in hs if o is not b)
            has_right = any(abs(o["pos"] - right) <= 3 and o["start"] - 8 <= top and abs(o["end"] - bottom) <= 10 for o in vs if o is not v)
            rects.append({"left": round(left, 2), "right": round(right, 2), "top": round(top, 2),
                          "bottom": round(bottom, 2), "has_top": has_top, "has_right": has_right,
                          "frame": "box" if (has_top and has_right) else ("partial" if (has_top or has_right) else "L")})
    uniq = []
    for r in sorted(rects, key=lambda r: (r["top"], r["left"], -r["right"])):
        dup = any(abs(r["left"] - u["left"]) <= 4 and abs(r["bottom"] - u["bottom"]) <= 4 and abs(r["right"] - u["right"]) <= 4 for u in uniq)
        if not dup:
            uniq.append(r)
    flags = []
    if not uniq:
        bbox = ink_bbox(masks["ink"], margin=1)
        if bbox is None:
            raise FigError("image has no visible ink; cannot locate a plot area")
        flags.append({"code": "frame_not_found", "severity": "warning",
                      "message": "no axis frame was detected; falling back to the ink bounding box as the panel area; pass --rect x0,y0,x1,y1 to set the plot area manually"})
        uniq = [{"left": float(bbox[0]), "right": float(bbox[2]), "top": float(bbox[1]), "bottom": float(bbox[3]),
                 "has_top": False, "has_right": False, "frame": "none"}]
    uniq = _reading_order(uniq)
    total = float(w * h)
    for i, r in enumerate(uniq):
        r["id"] = str(i + 1)
        r["width"] = round(r["right"] - r["left"], 1)
        r["height"] = round(r["bottom"] - r["top"], 1)
        r["area_share"] = round((r["right"] - r["left"]) * (r["bottom"] - r["top"]) / total, 4)
    return {"size": [w, h], "background": list(masks["bg"]), "panels": uniq, "flags": flags,
            "bands": {"h": hs, "v": vs}}


def pick_panel(layout, which):
    """Select a panel from a find_panels layout by 1-based index or id."""
    panels = layout["panels"]
    if which is None:
        if len(panels) == 1:
            return panels[0]
        return panels[0]
    text = str(which).strip()
    for p in panels:
        if p["id"] == text:
            return p
    raise FigError(f"panel {which!r} not found; detected panel ids: {[p['id'] for p in panels]}")


def parse_rect(text):
    if isinstance(text, (list, tuple)) and len(text) == 4:
        vals = [parse_number(v, "rect") for v in text]
    else:
        parts = [p.strip() for p in str(text).replace(";", ",").split(",") if p.strip()]
        if len(parts) != 4:
            raise FigError(f"rect {text!r}: expected four numbers x0,y0,x1,y1")
        vals = [parse_number(p, "rect") for p in parts]
    x0, y0, x1, y1 = vals
    if x1 <= x0 or y1 <= y0:
        raise FigError(f"rect {text!r}: need x1 > x0 and y1 > y0")
    return {"left": float(min(x0, x1)), "right": float(max(x0, x1)), "top": float(min(y0, y1)), "bottom": float(max(y0, y1))}


def _scan_runs(at, c, spine, step, limit, max_len):
    """Length of the contiguous ink run starting one pixel off `spine` along `step`."""
    n = 0
    for k in range(1, max_len + 2):
        p = spine + step * k
        if p < 0 or p >= limit:
            break
        if at(c, p):
            n += 1
        else:
            break
    return n


def _group_tick_columns(lens, min_len, max_len):
    cols = sorted(c for c, v in lens.items() if min_len <= v <= max_len)
    groups = []
    cur = []
    for c in cols:
        if cur and c - cur[-1] <= 1:
            cur.append(c)
        else:
            if cur:
                groups.append(cur)
            cur = [c]
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        if len(g) > 3:
            continue
        ls = [lens[c] for c in g]
        wsum = float(sum(ls))
        center = sum(c * lens[c] for c in g) / wsum
        out.append({"pos": round(center, 2), "len": max(ls), "width": len(g)})
    return out


def find_ticks(masks, rect, side="bottom", min_len=3, max_len=None, minor_frac=0.6):
    """Detect tick marks along one side of a panel; returns major/minor positions."""
    ink = masks["ink"]
    strong = masks["strong"]
    h = len(strong)
    w = len(strong[0]) if h else 0
    left, right = int(round(rect["left"])), int(round(rect["right"]))
    top, bottom = int(round(rect["top"])), int(round(rect["bottom"]))
    orient = "h" if side in ("bottom", "top") else "v"
    span = (bottom - top) if orient == "h" else (right - left)
    if max_len is None:
        max_len = max(8, min(30, int(round(0.025 * (h if orient == "h" else w)))))
    if orient == "h":
        coords = range(left, right + 1)
        limit = h
        if side == "bottom":
            spine, inner, outer = bottom, -1, 1
        else:
            spine, inner, outer = top, 1, -1

        def at(c, p):
            return strong[p][c]
    else:
        coords = range(top, bottom + 1)
        limit = w
        if side == "left":
            spine, inner, outer = left, 1, -1
        else:
            spine, inner, outer = right, -1, 1

        def at(c, p):
            return strong[c][p]
    if span < 12:
        return {"side": side, "direction": None, "positions": [], "major": [], "minor_count": 0,
                "flags": [{"code": "ticks_not_found", "severity": "warning", "message": f"{side}: panel side is too short for tick detection"}]}
    lens_in, lens_out = {}, {}
    for c in coords:
        li = _scan_runs(at, c, spine, inner, limit, max_len)
        if li >= min_len:
            lens_in[c] = li
        lo = _scan_runs(at, c, spine, outer, limit, max_len)
        if lo >= min_len:
            lens_out[c] = lo
    g_in = _group_tick_columns(lens_in, min_len, max_len)
    g_out = _group_tick_columns(lens_out, min_len, max_len)
    if len(g_out) >= 2 and len(g_out) >= len(g_in):
        direction, ticks = "out", g_out
    elif len(g_in) >= 2:
        direction, ticks = "in", g_in
    elif g_out:
        direction, ticks = "out", g_out
    else:
        direction, ticks = ("in", g_in) if g_in else (None, [])
    ticks.sort(key=lambda t: t["pos"])
    flags = []
    if not ticks:
        flags.append({"code": "ticks_not_found", "severity": "warning",
                      "message": f"{side}: no tick marks were detected; supply tick pixel positions manually (--{orient}tick-px)"})
        return {"side": side, "direction": direction, "positions": [], "major": [], "minor_count": 0, "flags": flags}
    lmax = max(t["len"] for t in ticks)
    major, minor = [], []
    for t in ticks:
        (major if t["len"] >= max(min_len, minor_frac * lmax) else minor).append(t)
    if minor:
        flags.append({"code": "minor_ticks_ignored", "severity": "info",
                      "message": f"{side}: {len(minor)} shorter (minor) tick mark(s) ignored; {len(major)} major tick(s) kept"})
    if len(major) < 2:
        flags.append({"code": "ticks_not_found", "severity": "warning",
                      "message": f"{side}: fewer than two major ticks were detected; supply tick pixel positions manually"})
    return {"side": side, "direction": direction, "positions": [t["pos"] for t in ticks],
            "major": [t["pos"] for t in major], "minor_count": len(minor),
            "lengths": {str(t["pos"]): t["len"] for t in ticks}, "flags": flags}
def parse_labels(raw, what="labels"):
    """Split a comma/semicolon separated label list; numeric strings become numbers."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        parts = [str(v).strip() for v in raw]
    else:
        text = str(raw).replace("，", ",").replace("；", ",").replace(";", ",")
        parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        return []
    out = []
    for p in parts:
        try:
            out.append(parse_number(p, what))
        except FigError:
            out.append(p)
    return out


def align_ticks_labels(positions, labels, orient, what="axis"):
    """Pair sorted tick pixel positions with printed labels (either read order)."""
    pos = sorted(float(p) for p in positions)
    vals = list(labels)
    if not pos:
        raise FigError(f"{what}: no tick pixel positions available")
    if len(vals) != len(pos):
        raise FigError(f"{what}: {len(pos)} tick position(s) {[round(p, 1) for p in pos]} do not match "
                       f"{len(vals)} label(s) {vals}; pass tick pixel positions explicitly (--xtick-px/--ytick-px) or check minor ticks")
    num_ok = all(isinstance(v, (int, float)) for v in vals)
    flipped = False
    if num_ok and len(vals) > 1:
        inc = all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1))
        dec = all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1))
        if orient == "y" and inc and not dec:
            vals = vals[::-1]
            flipped = True
        elif orient == "x" and dec and not inc:
            vals = vals[::-1]
            flipped = True
    return [[p, v] for p, v in zip(pos, vals)], flipped


def build_panel_axis(what, masks, rect, opts, flags, px_sigma=0.5, tol_px=1.5):
    """Detect (or accept) ticks and build a calibrated axis dict for a sheet panel."""
    orient = "x" if what == "x_axis" else "y"
    key_px = "xtick_px" if orient == "x" else "ytick_px"
    key_labels = "xticks" if orient == "x" else "yticks"
    key_scale = "xscale" if orient == "x" else "yscale"
    key_unit = "xunit" if orient == "x" else "yunit"
    key_label = "xlabel" if orient == "x" else "ylabel"
    labels_raw = opts.get(key_labels)
    labels = parse_labels(labels_raw, key_labels)
    px_override = opts.get(key_px)
    info = {"source": "manual", "positions": [], "ticks": None}
    if px_override not in (None, ""):
        positions = sorted(parse_number(v, key_px) for v in (px_override if isinstance(px_override, (list, tuple)) else [p.strip() for p in str(px_override).replace(";", ",").split(",") if p.strip()]))
    else:
        side = opts.get("xtick_side", "bottom") if orient == "x" else opts.get("ytick_side", "left")
        tk = find_ticks(masks, rect, side)
        flags.extend(tk["flags"])
        positions = list(tk["major"])
        info = {"source": "detected", "side": side, "direction": tk["direction"],
                "positions": positions, "minor_ignored": tk["minor_count"]}
    if not labels:
        return None, None, info
    numeric = all(isinstance(v, (int, float)) for v in labels)
    if not numeric:
        axis = {"scale": "categorical", "categories": [str(v) for v in labels]}
        info["positions"] = sorted(positions) if len(positions) == len(labels) else positions
        return axis, None, info
    pairs, flipped = align_ticks_labels(positions, labels, orient, what=what)
    info["flipped"] = flipped
    axis = {"scale": str(opts.get(key_scale, "auto")), "ticks": pairs}
    if opts.get(key_unit):
        axis["unit"] = opts.get(key_unit)
    if opts.get(key_label):
        axis["label"] = opts.get(key_label)
    try:
        cal = calibrate_axis(axis, what=what, px_sigma=px_sigma, tol_px=tol_px)
    except FigError as exc:
        raise FigError(f"{what}: {exc}")
    for fl in cal.get("flags", []):
        f2 = dict(fl)
        f2["message"] = f"{what}: {fl['message']}"
        flags.append(f2)
    return axis, cal, info


def _column_runs(sel, x, y0, y1, min_len=1):
    runs = []
    y = y0
    while y < y1:
        if not sel[y][x]:
            y += 1
            continue
        s = y
        y += 1
        while y < y1 and sel[y][x]:
            y += 1
        if y - s >= min_len:
            runs.append((s, y - 1))
    return runs


def _row_runs(flags, x0, x1, min_len=1):
    runs = []
    x = x0
    while x < x1:
        if not flags[x]:
            x += 1
            continue
        s = x
        while x < x1 and flags[x]:
            x += 1
        if x - s >= min_len:
            runs.append((s, x - 1))
    return runs


def _interior(rect, inset=2):
    return (int(round(rect["left"])) + inset, int(round(rect["right"])) - inset + 1,
            int(round(rect["top"])) + inset, int(round(rect["bottom"])) - inset + 1)


def _in_excluded(x, y, exclude):
    for r in exclude or []:
        if r[0] <= x <= r[2] and r[1] <= y <= r[3]:
            return True
    return False


def parse_exclude(raw):
    """Parse --exclude "x0,y0,x1,y1;x0,y0,x1,y1" into rect lists."""
    if raw is None or raw == "":
        return []
    if isinstance(raw, list):
        out = []
        for v in raw:
            if isinstance(v, str):
                r = parse_rect(v)
                out.append([r["left"], r["top"], r["right"], r["bottom"]])
            else:
                x0, y0, x1, y1 = [parse_number(q, "exclude rect") for q in v]
                out.append([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)])
        return out
    out = []
    for part in str(raw).replace("|", ";").split(";"):
        part = part.strip()
        if not part:
            continue
        vals = [parse_number(p, "exclude rect") for p in part.replace("，", ",").split(",") if p.strip()]
        if len(vals) != 4:
            raise FigError(f"exclude rect {part!r}: expected x0,y0,x1,y1")
        x0, y0, x1, y1 = vals
        out.append([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)])
    return out


def color_mask(img, target, tol=60):
    """Pixels within max-channel distance `tol` of an RGB target colour."""
    w = img["width"]
    rows = []
    for row in img["rows"]:
        sel = bytearray(w)
        for x in range(w):
            i = x * 3
            r, g, b = row[i], row[i + 1], row[i + 2]
            if abs(r - target[0]) <= tol and abs(g - target[1]) <= tol and abs(b - target[2]) <= tol:
                sel[x] = 1
        rows.append(sel)
    return rows


def find_gridlines(masks, rect):
    """Light straight gridlines inside a panel (excluded from curve extraction)."""
    ink = masks["ink"]
    strong = masks["strong"]
    x0, x1, y0, y1 = _interior(rect, 1)
    x1 -= 1
    y1 -= 1
    width = x1 - x0
    height = y1 - y0
    rows, cols = [], []
    if width < 20 or height < 20:
        return {"rows": [], "cols": []}
    for y in range(y0, y1):
        L, s, e = longest_run(ink[y], x0, x1, 1)
        if L >= 0.55 * width:
            st, _, _ = longest_run(strong[y], x0, x1, 1)
            if st < 0.35 * width:
                rows.append(y)
    for x in range(x0, x1):
        col = bytearray(height)
        for k, y in enumerate(range(y0, y1)):
            if ink[y][x]:
                col[k] = 1
        L, s, e = longest_run(col, 0, height, 1)
        if L >= 0.55 * height:
            dark = 0
            for y in range(y0, y1):
                if strong[y][x]:
                    dark += 1
            if dark < 0.35 * height:
                cols.append(x)
    return {"rows": _cluster_ints(rows), "cols": _cluster_ints(cols)}


def _cluster_ints(vals, gap=1):
    out = []
    cur = []
    for v in sorted(vals):
        if cur and v - cur[-1] <= gap:
            cur.append(v)
        else:
            if cur:
                out.append(sum(cur) / float(len(cur)))
            cur = [v]
    if cur:
        out.append(sum(cur) / float(len(cur)))
    return out


def selection_mask(img, masks, rect, grid=None, color=None, tol=60, exclude=None, ink_only=True):
    """Build a per-column selection mask restricted to the panel interior.

    Returns (sel_rows, (x0, x1, y0, y1)) where sel_rows is a list of bytearrays
    covering [y0, y1) with full image width (zeros outside the interior).
    """
    w, h = img["width"], img["height"]
    x0, x1, y0, y1 = _interior(rect, 2)
    x0 = max(0, x0)
    y0 = max(0, y0)
    x1 = min(w, x1)
    y1 = min(h, y1)
    if color is not None:
        src = color_mask(img, color, tol)
        sel = [bytearray(w) for _ in range(h)]
        for y in range(y0, y1):
            srcrow = src[y]
            selrow = sel[y]
            for x in range(x0, x1):
                if srcrow[x]:
                    selrow[x] = 1
    else:
        src = masks["ink"] if ink_only else masks["strong"]
        sel = [bytearray(w) for _ in range(h)]
        for y in range(y0, y1):
            sel[y][x0:x1] = src[y][x0:x1]
    if grid:
        for gy in grid.get("rows") or []:
            yy = int(round(gy))
            for dy in (-1, 0, 1):
                if y0 <= yy + dy < y1:
                    sel[yy + dy] = bytearray(w)
        for gx in grid.get("cols") or []:
            xx = int(round(gx))
            for dx in (-1, 0, 1):
                if 0 <= xx + dx < w:
                    for y in range(y0, y1):
                        sel[y][xx + dx] = 0
    for r in exclude or []:
        rx0, ry0, rx1, ry1 = [int(round(v)) for v in r]
        for y in range(max(y0, ry0), min(y1, ry1 + 1)):
            row = sel[y]
            for x in range(max(x0, rx0), min(x1, rx1 + 1)):
                row[x] = 0
    return sel, (x0, x1, y0, y1)


def find_components(sel, region, exclude=None, max_area=400, max_side=24):
    """8-connected components inside region (x0, x1, y0, y1); returns centroids/bboxes."""
    x0, x1, y0, y1 = region
    parent = {}
    runs = []
    prev = []

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for y in range(y0, y1):
        row = sel[y]
        cur = []
        x = x0
        while x < x1:
            if not row[x]:
                x += 1
                continue
            s = x
            while x < x1 and row[x]:
                x += 1
            e = x - 1
            rid = len(runs)
            runs.append((y, s, e))
            parent[rid] = rid
            for (ps, pe, pid) in prev:
                if ps <= e + 1 and s <= pe + 1:
                    ra, rb = find(rid), find(pid)
                    if ra != rb:
                        parent[rb] = ra
            cur.append((s, e, rid))
        prev = cur
    comps = {}
    for rid, (y, s, e) in enumerate(runs):
        r = find(rid)
        c = comps.get(r)
        n = e - s + 1
        if c is None:
            comps[r] = {"n": n, "sx": (s + e) * 0.5 * n, "sy": float(y) * n,
                        "x0": s, "x1": e, "y0": y, "y1": y}
        else:
            c["n"] += n
            c["sx"] += (s + e) * 0.5 * n
            c["sy"] += y * n
            if s < c["x0"]:
                c["x0"] = s
            if e > c["x1"]:
                c["x1"] = e
            c["y1"] = y
    out = []
    for c in comps.values():
        if c["n"] > max_area:
            continue
        if c["x1"] - c["x0"] + 1 > max_side or c["y1"] - c["y0"] + 1 > max_side:
            continue
        cx, cy = c["sx"] / c["n"], c["sy"] / c["n"]
        if exclude and _in_excluded(cx, cy, exclude):
            continue
        out.append({"cx": cx, "cy": cy, "area": c["n"], "bbox": [c["x0"], c["y0"], c["x1"], c["y1"]]})
    out.sort(key=lambda d: (d["cx"], d["cy"]))
    return out


def series_options(opts, flags):
    """Normalise the --series option (JSON list or --color shorthand)."""
    raw = opts.get("series")
    defs = []
    if raw not in (None, ""):
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raise FigError('series: expected JSON like [{"name": "A", "color": "#1f77b4", "legend": "blue line"}]')
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            raise FigError("series: expected a list of objects")
        for i, item in enumerate(raw):
            if not isinstance(item, dict):
                raise FigError(f"series #{i + 1}: expected an object with name/color")
            color = item.get("color")
            rgb = hex_to_rgb(color) if color not in (None, "") else None
            defs.append({"name": str(item.get("name") or f"series-{i + 1}"), "rgb": rgb,
                         "legend": item.get("legend"), "axis": item.get("axis", "y")})
    elif opts.get("color") not in (None, ""):
        defs.append({"name": str(opts.get("series_name") or "series-1"), "rgb": hex_to_rgb(opts["color"]),
                     "legend": opts.get("legend"), "axis": opts.get("series_axis", "y")})
    elif str(opts.get("mode", "line")).lower() in ("line", "scatter"):
        defs.append({"name": "series-1", "rgb": None, "legend": opts.get("legend"), "axis": opts.get("series_axis", "y")})
    return defs


def extract_line(img, masks, rect, opts, flags, series_defs):
    """Trace curve pixels column by column; returns sheet-style series dicts."""
    grid = find_gridlines(masks, rect)
    exclude = parse_exclude(opts.get("exclude"))
    tol = float(opts.get("color_tol", 60))
    x0, x1, y0, y1 = _interior(rect, 2)
    plot_h = max(1, y1 - y0)
    jump_raw = opts.get("jump_px")
    jump_tol = float(jump_raw) if jump_raw not in (None, "") else max(6.0, 0.10 * plot_h)
    max_stroke = max(4, int(0.08 * plot_h))
    min_stroke = int(opts.get("min_stroke", 1))
    out = []
    for sd in series_defs:
        sel, region = selection_mask(img, masks, rect, grid=grid, color=sd["rgb"], tol=tol, exclude=exclude)
        rx0, rx1, ry0, ry1 = region
        pts = []
        prev_y = None
        gaps = 0
        for x in range(rx0, rx1):
            cands = []
            for (s, e) in _column_runs(sel, x, ry0, ry1, 1):
                length = e - s + 1
                if length < min_stroke or length > max_stroke:
                    continue
                cy = (s + e) / 2.0
                if any(abs(cy - g) <= 1.5 for g in grid["rows"]):
                    continue
                cands.append((s, e, cy, length))
            if not cands:
                gaps += 1
                if gaps > 4:
                    prev_y = None
                continue
            if prev_y is None:
                best = max(cands, key=lambda c: (c[3], -c[2]))
            else:
                best = min(cands, key=lambda c: (abs(c[2] - prev_y), -c[3]))
                if abs(best[2] - prev_y) > jump_tol:
                    gaps += 1
                    if gaps > 4:
                        prev_y = None
                    continue
            pts.append([x, round(best[2], 2)])
            prev_y = best[2]
            gaps = 0
        rec = {"name": sd["name"], "axis": sd["axis"], "pixels": pts}
        if sd.get("legend") is not None:
            rec["legend"] = sd["legend"]
        out.append(rec)
        if not pts:
            flags.append({"code": "series_empty", "severity": "warning",
                          "message": f"series {sd['name']}: no curve pixels matched inside the panel; use --color/--series or check the rect"})
    return out


def extract_scatter(img, masks, rect, opts, flags, series_defs):
    """Find marker blobs as connected components and return their centroids."""
    grid = find_gridlines(masks, rect)
    exclude = parse_exclude(opts.get("exclude"))
    tol = float(opts.get("color_tol", 60))
    min_area = int(opts.get("min_area", 3))
    max_area = int(opts.get("max_area", 300))
    max_side = int(opts.get("max_side", 18))
    out = []
    for sd in series_defs:
        sel, region = selection_mask(img, masks, rect, grid=grid, color=sd["rgb"], tol=tol, exclude=exclude)
        comps = find_components(sel, region, exclude=None, max_area=max_area, max_side=max_side)
        comps = [c for c in comps if c["area"] >= min_area]
        if sd["rgb"] is None and comps:
            colored = []
            for c in comps:
                rgb = _sample_rgb(img, int(round(c["cx"])), int(round(c["cy"])))
                if contrast(rgb) >= 40:
                    colored.append(c)
            if len(colored) >= max(1, int(0.6 * len(comps))):
                dropped = len(comps) - len(colored)
                comps = colored
                if dropped:
                    flags.append({"code": "low_chroma_components_ignored", "severity": "info",
                                  "message": f"{dropped} low-chroma blob(s) (text or symbols) were ignored; {len(comps)} coloured marker blob(s) kept"})
        pts = [[round(c["cx"], 2), round(c["cy"], 2)] for c in comps]
        rec = {"name": sd["name"], "axis": sd["axis"], "pixels": pts}
        if sd.get("legend") is not None:
            rec["legend"] = sd["legend"]
        out.append(rec)
        if not pts:
            flags.append({"code": "series_empty", "severity": "warning",
                          "message": f"series {sd['name']}: no marker blobs were found inside the panel; use --color/--series or check the rect"})
    return out


def _sample_rgb(img, x, y):
    w, h = img["width"], img["height"]
    x = 0 if x < 0 else (w - 1 if x >= w else x)
    y = 0 if y < 0 else (h - 1 if y >= h else y)
    row = img["rows"][y]
    i = x * 3
    return (row[i], row[i + 1], row[i + 2])


def find_solid_bars(img, masks, rect=None, min_len=12, max_len=None, min_thick=3, min_aspect=2.0):
    """Find solid single-colour filled bars (scale bars) as long thick runs."""
    w, h = img["width"], img["height"]
    if rect is None:
        x0, y0, x1, y1 = 0, 0, w, h
    else:
        x0, y0 = max(0, int(round(rect["left"]))), max(0, int(round(rect["top"])))
        x1, y1 = min(w, int(round(rect["right"])) + 1), min(h, int(round(rect["bottom"])) + 1)
    if max_len is None:
        max_len = max(min_len, max(1, x1 - x0), max(1, y1 - y0))
    ink = masks["ink"]
    bars = []

    def _same_color(s, e, fixed, vertical):
        q1 = s + (e - s) // 4
        mid = (s + e) // 2
        q3 = e - (e - s) // 4
        if vertical:
            c1, c2, c3 = _sample_rgb(img, fixed, q1), _sample_rgb(img, fixed, mid), _sample_rgb(img, fixed, q3)
        else:
            c1, c2, c3 = _sample_rgb(img, q1, fixed), _sample_rgb(img, mid, fixed), _sample_rgb(img, q3, fixed)
        return max(color_dist(c1, c2), color_dist(c2, c3), color_dist(c1, c3)) <= 36, c2

    y = y0
    while y < y1:
        next_y = y + 1
        for (s, e) in _row_runs(ink[y], x0, x1, min_len):
            length = e - s + 1
            if length > max_len:
                continue
            q1, q3, mid = s + (e - s) // 4, e - (e - s) // 4, (s + e) // 2
            t = 1
            while y + t < y1 and t < 60 and ink[y + t][q1] and ink[y + t][mid] and ink[y + t][q3]:
                t += 1
            if t < min_thick:
                continue
            if length < min_aspect * t:
                if y + t > next_y:
                    next_y = y + t
                continue
            ok, rgb = _same_color(s, e, y + t // 2, False)
            if not ok:
                continue
            bars.append({"orientation": "h", "x0": s, "x1": e, "y0": y, "y1": y + t - 1,
                         "px": length, "thick": t, "color": rgb_to_hex(rgb)})
            if y + t > next_y:
                next_y = y + t
        y = next_y
    cols = column_masks(ink)
    x = x0
    while x < x1:
        next_x = x + 1
        col = cols[x]
        for (s, e) in _row_runs(col, y0, y1, min_len):
            length = e - s + 1
            if length > max_len:
                continue
            q1, q3, mid = s + (e - s) // 4, e - (e - s) // 4, (s + e) // 2
            t = 1
            while x + t < x1 and t < 60 and ink[q1][x + t] and ink[mid][x + t] and ink[q3][x + t]:
                t += 1
            if t < min_thick:
                continue
            if length < min_aspect * t:
                if x + t > next_x:
                    next_x = x + t
                continue
            ok, rgb = _same_color(s, e, x + t // 2, True)
            if not ok:
                continue
            bars.append({"orientation": "v", "x0": x, "x1": x + t - 1, "y0": s, "y1": e,
                         "px": length, "thick": t, "color": rgb_to_hex(rgb)})
            if x + t > next_x:
                next_x = x + t
        x = next_x
    bars.sort(key=lambda b: -b["px"])
    return bars


def _cap_center(pred, row, direction, limit):
    """Centre row of an error cap touching `row`; `pred(y)` says whether row y belongs to the cap."""
    t = 0
    while t < 5:
        r = row + direction * t
        if r < 0 or r >= limit:
            break
        if pred(r):
            t += 1
        else:
            break
    if t == 0:
        return float(row)
    return row + direction * (t - 1) / 2.0


def _bar_fill_rgb(img, g, top_i, base_i):
    """Dominant fill colour inside a bar group, sampled near the edges away from error marks."""
    cols = sorted(set([g[0], g[-1], min(max(g[0] + 3, g[0]), g[-1]), min(max(g[-1] - 3, g[0]), g[-1])]))
    rows = [top_i + dy for dy in (6, 12, 18) if top_i + dy < base_i - 1]
    if not rows:
        rows = [min(base_i - 1, top_i + 2)]
    samples = [_sample_rgb(img, x, y) for x in cols for y in rows]
    best, best_n = samples[0], -1
    for s in samples:
        n = sum(1 for q in samples if color_dist(s, q) <= 30)
        if n > best_n:
            best, best_n = s, n
    cluster = [q for q in samples if color_dist(best, q) <= 30]
    return (sum(q[0] for q in cluster) / len(cluster), sum(q[1] for q in cluster) / len(cluster),
            sum(q[2] for q in cluster) / len(cluster))


def extract_bars(img, masks, rect, opts, flags, y_cal, x_positions=None, x_labels=None):
    """Digitise filled vertical bars: top pixel, baseline and optional error caps."""
    ink = masks["ink"]
    strong = masks["strong"]
    h = len(ink)
    left, right = int(round(rect["left"])) + 2, int(round(rect["right"])) - 1
    top, bottom = int(round(rect["top"])) + 2, int(round(rect["bottom"])) - 1
    base_override = opts.get("baseline_px")
    if base_override not in (None, ""):
        base_row = parse_number(base_override, "baseline_px")
        base_src = "manual"
    elif y_cal and y_cal.get("calibrated") and y_cal.get("scale") == "linear":
        px0 = value_to_px(y_cal, 0.0)
        if top - 1 <= px0 <= bottom + 1:
            base_row = px0
            base_src = "axis_zero"
        else:
            base_row = float(bottom)
            base_src = "bottom_spine"
            flags.append({"code": "baseline_assumed_bottom", "severity": "warning",
                          "message": "y tick labels do not span zero; the bottom axis was used as the bar baseline; pass --baseline-px if bars start at another value"})
    else:
        base_row = float(bottom)
        base_src = "bottom_spine"
        flags.append({"code": "baseline_assumed_bottom", "severity": "warning",
                      "message": "no linear y calibration is available; the bottom axis was used as the bar baseline"})
    base_i = max(top + 1, min(bottom, int(round(base_row))))
    cols = {}
    for x in range(left, right):
        runs = _column_runs(ink, x, top, min(bottom, base_i) + 1, 2)
        touching = [r for r in runs if r[1] >= base_i - 1]
        if not touching:
            continue
        r = min(touching, key=lambda q: q[0])
        if r[1] - r[0] + 1 < 2:
            continue
        cols[x] = (r[0], r[1])
    active = sorted(cols)
    groups = []
    cur = []
    for x in active:
        if cur and x - cur[-1] <= 1:
            cur.append(x)
        else:
            if cur:
                groups.append(cur)
            cur = [x]
    if cur:
        groups.append(cur)
    assume_mode = str(opts.get("error_mode", "auto")).lower()
    if assume_mode not in ("auto", "symmetric", "both", "off"):
        raise FigError(f"error_mode {assume_mode!r}: allowed auto, symmetric, both, off")
    names_opt = []
    if opts.get("bar_names"):
        names_opt = [n.strip() for n in str(opts["bar_names"]).replace("，", ",").split(",") if n.strip()]
    used_names = {}
    bars = []
    info = {"baseline_px": round(base_row, 2), "baseline_source": base_src, "groups_rejected": 0}
    for g in groups:
        if len(g) < 2:
            info["groups_rejected"] += 1
            continue
        tops = sorted(cols[x][0] for x in g)
        mid_i = len(tops) // 2
        top_px = float(tops[mid_i]) if len(tops) % 2 else (tops[mid_i - 1] + tops[mid_i]) / 2.0
        cx = (g[0] + g[-1]) / 2.0
        cxi = int(round(cx))
        err_top_px, err_bot_px = None, None
        top_i = int(round(top_px))
        fill_rgb = _bar_fill_rgb(img, g, top_i, base_i)
        w_img = len(ink[0])

        def is_err(y, c):
            if y < 0 or y >= h or c < 0 or c >= w_img:
                return False
            if y < top_i:
                return bool(strong[y][c])
            rgb = _sample_rgb(img, c, y)
            return bool(ink[y][c]) and color_dist(rgb, fill_rgb) >= 50

        best = None
        for off in (-1, 0, 1):
            c = cxi + off
            if c < g[0] or c > g[-1] or c < 0 or c >= w_img:
                continue
            up = top_i - 1
            while up >= 0 and top_i - up <= 80 and is_err(up, c):
                up -= 1
            up += 1
            up_len = top_i - up if up <= top_i - 1 else 0
            down = top_i + 1
            down_lim = min(h - 1, base_i)
            while down <= down_lim and is_err(down, c):
                down += 1
            down -= 1
            down_len = down - top_i if down >= top_i + 1 else 0
            if max(up_len, down_len) < 2:
                continue
            score = up_len + down_len
            if best is None or score > best[0]:
                best = (score, c, up if up_len else None, down if down_len else None, up_len, down_len)
        if best is not None:
            _, c_err, up, down, up_len, down_len = best
            c2 = c_err + 3 if c_err + 3 <= right else c_err - 3
            if up is not None and up_len >= 2:
                err_top_px = _cap_center(lambda y: is_err(y, c2), up, 1, h)
            if down is not None and down_len >= 2:
                err_bot_px = _cap_center(lambda y: is_err(y, c2), down, -1, h)
        symmetric_assumed = False
        if assume_mode in ("auto", "symmetric"):
            if err_top_px is not None and err_bot_px is None:
                err_bot_px = 2.0 * top_px - err_top_px
                symmetric_assumed = True
            elif err_bot_px is not None and err_top_px is None:
                err_top_px = 2.0 * top_px - err_bot_px
                symmetric_assumed = True
        name = None
        if len(bars) < len(names_opt):
            name = names_opt[len(bars)]
        elif x_labels and x_positions and len(x_labels) == len(x_positions) and x_positions:
            bi = min(range(len(x_positions)), key=lambda i: abs(float(x_positions[i]) - cx))
            label = str(x_labels[bi])
            cnt = used_names.get(label, 0)
            used_names[label] = cnt + 1
            name = label if cnt == 0 else f"{label}-{cnt + 1}"
        if name is None:
            name = f"bar-{len(bars) + 1}"
        bar = {"name": name, "top_px": round(top_px, 2), "baseline_px": round(base_row, 2),
               "width_px": len(g), "center_px": round(cx, 2)}
        if err_top_px is not None and err_bot_px is not None:
            bar["error_px"] = {"top": round(min(err_top_px, err_bot_px), 2), "bottom": round(max(err_top_px, err_bot_px), 2)}
            if symmetric_assumed:
                bar["error_symmetric_assumed"] = True
        elif err_top_px is not None:
            bar["error_px"] = {"top": round(err_top_px, 2)}
        elif err_bot_px is not None:
            bar["error_px"] = {"bottom": round(err_bot_px, 2)}
        if opts.get("err_kind"):
            bar["err_kind"] = opts.get("err_kind")
        bars.append(bar)
    return bars, info


def _runs_skip(mask_rows, c, y0, y1, skip_rows):
    """Contiguous runs of an on-mask along column c, ignoring gridline rows."""
    runs = []
    start = last = None
    for y in range(y0, y1):
        if y in skip_rows:
            continue
        if mask_rows[y][c]:
            if start is None:
                start = y
            elif y - last > 2:
                runs.append([start, last])
                start = y
            last = y
    if start is not None:
        runs.append([start, last])
    return runs


def _box_band_components(mask_rows, w, h, cx, half, y_ranges, skip_rows, max_area=90, max_side=14, min_area=2):
    sel = [bytearray(w) for _ in range(h)]
    for (ya, yb) in y_ranges:
        for y in range(max(0, ya), min(h, yb)):
            if y in skip_rows:
                continue
            row = sel[y]
            src = mask_rows[y]
            for x in range(max(0, cx - half), min(w, cx + half + 1)):
                if src[x]:
                    row[x] = 1
    comps = find_components(sel, (max(0, cx - half), min(w, cx + half + 1), max(0, min(a for a, _ in y_ranges)), min(h, max(b for _, b in y_ranges))),
                            exclude=None, max_area=max_area, max_side=max_side)
    return [c for c in comps if c["area"] >= min_area]


def _box_slots(masks, rect, grid, x_positions, x_labels, opts):
    x0, x1, y0, y1 = _interior(rect, 2)
    if x_positions:
        slots = []
        for i, px in enumerate(x_positions):
            label = str(x_labels[i]) if x_labels and len(x_labels) == len(x_positions) else f"box-{i + 1}"
            slots.append((float(px), label))
        return slots, "ticks"
    raw = opts.get("slot_centers")
    if raw not in (None, ""):
        vals = [parse_number(v, "slot_centers") for v in str(raw).replace("，", ",").split(",") if v.strip() != ""]
        return [(v, f"box-{i + 1}") for i, v in enumerate(vals)], "manual"
    skip = set(grid.get("rows") or [])
    skipc = set(grid.get("cols") or [])
    height = max(1, y1 - y0)
    active = []
    for x in range(x0, x1):
        if x in skipc:
            continue
        cnt = 0
        for y in range(y0, y1):
            if y not in skip and masks["ink"][y][x]:
                cnt += 1
        if cnt >= max(6, 0.15 * height):
            active.append(x)
    if not active:
        return [], "none"
    gap = max(4, int(0.07 * (x1 - x0)))
    groups = [[active[0]]]
    for x in active[1:]:
        if x - groups[-1][-1] <= gap:
            groups[-1].append(x)
        else:
            groups.append([x])
    slots = [(sum(g) / len(g), f"box-{i + 1}") for i, g in enumerate(groups)]
    return slots, "inferred"


def extract_boxes(img, masks, rect, opts, flags, x_positions=None, x_labels=None):
    """Digitise vertical box plots: filled bodies or unfilled centre-column runs."""
    w, h = img["width"], img["height"]
    ink, strong = masks["ink"], masks["strong"]
    x0, x1, y0, y1 = _interior(rect, 2)
    grid = find_gridlines(masks, rect)
    skip = set()
    for gy in grid.get("rows") or []:
        skip.add(int(round(gy)))
    slots, slot_src = _box_slots(masks, rect, grid, x_positions, x_labels, opts)
    if slot_src == "inferred":
        flags.append({"code": "box_slots_inferred", "severity": "info",
                      "message": "box positions were inferred from dense ink columns; pass numeric x ticks or --slot-centers to pin them"})
    boxes = []
    info = {"slots": len(slots), "slot_source": slot_src, "filled": 0, "unfilled": 0, "skipped": 0}
    used_names = {}
    for cx, label in slots:
        cxi = int(round(cx))
        if cxi < x0 or cxi >= x1:
            info["skipped"] += 1
            continue
        body = []
        cur = []
        for y in range(y0, y1):
            if y in skip:
                if cur:
                    body.append(cur)
                    cur = []
                continue
            c = None
            for off in (0, -1, 1):
                if x0 <= cxi + off < x1 and ink[y][cxi + off]:
                    c = cxi + off
                    break
            if c is None:
                if cur:
                    body.append(cur)
                    cur = []
                continue
            xl = c
            while xl - 1 >= x0 and ink[y][xl - 1] and c - xl < 60:
                xl -= 1
            xr = c
            while xr + 1 < x1 and ink[y][xr + 1] and xr - c < 60:
                xr += 1
            if xr - xl + 1 >= 6:
                cur.append((y, xl, xr))
            elif cur:
                body.append(cur)
                cur = []
        if cur:
            body.append(cur)
        best = max(body, key=len) if body else []
        rec = {"name": label, "axis": "y"}
        if len(best) >= 5:
            info["filled"] += 1
            top_y, bot_y = best[0][0], best[-1][0]
            half = max(xr - xl for _, xl, xr in best) // 2 + 4
            samples = []
            for (y, xl, xr) in best:
                mx = (xl + xr) // 2
                samples.append((y, _sample_rgb(img, mx, y)))
            cols_sorted = sorted(samples, key=lambda s: sum(s[1]))
            body_rgb = cols_sorted[len(cols_sorted) // 2][1]
            marks = [y for y, rgb in samples if color_dist(rgb, body_rgb) >= 40]
            groups = []
            for y in marks:
                if groups and y - groups[-1][-1] <= 1:
                    groups[-1].append(y)
                else:
                    groups.append([y])
            mid = (top_y + bot_y) / 2.0
            rec["q3_px"] = float(top_y)
            rec["q1_px"] = float(bot_y)
            if groups:
                g = min(groups, key=lambda q: abs((q[0] + q[-1]) / 2.0 - mid))
                rec["median_px"] = (g[0] + g[-1]) / 2.0
            else:
                rec["median_px"] = None
                flags.append({"code": "box_median_missing", "severity": "warning",
                              "message": f"box {label}: no median line was visible inside the filled body; median withheld"})
            wh = top_y
            gap = 0
            y = top_y - 1
            while y >= y0 and gap <= 1:
                if y in skip:
                    y -= 1
                    continue
                if ink[y][cxi]:
                    wh = y
                    gap = 0
                else:
                    gap += 1
                y -= 1
            wl = bot_y
            gap = 0
            y = bot_y + 1
            while y < y1 and gap <= 1:
                if y in skip:
                    y += 1
                    continue
                if ink[y][cxi]:
                    wl = y
                    gap = 0
                else:
                    gap += 1
                y += 1
            rec["whisker_high_px"] = float(wh)
            rec["whisker_low_px"] = float(wl)
            comps = []
            if wh - 2 > y0:
                comps += _box_band_components(ink, w, h, cxi, half, [(y0, wh - 1)], skip)
            if wl + 3 < y1:
                comps += _box_band_components(ink, w, h, cxi, half, [(wl + 2, y1)], skip)
            rec["outliers_px"] = [round(c["cy"], 2) for c in comps]
        else:
            runs = None
            for off in (0, -1, 1):
                c = cxi + off
                if 0 <= c < w:
                    r = _runs_skip(ink, c, y0, y1, skip)
                    if runs is None or len(r) > len(runs):
                        runs = r
            if not runs or len(runs) < 2:
                info["skipped"] += 1
                flags.append({"code": "box_not_detected", "severity": "warning",
                              "message": f"box {label}: no box-plot strokes were found near x={cxi}; slot skipped"})
                continue
            info["unfilled"] += 1
            top_run, bot_run = runs[0], runs[-1]
            rec["whisker_high_px"] = float(top_run[0])
            rec["q3_px"] = float(top_run[1])
            rec["q1_px"] = float(bot_run[0])
            rec["whisker_low_px"] = float(bot_run[1])
            mids = runs[1:-1]
            if mids:
                if len(mids) > 1:
                    flags.append({"code": "box_extra_runs", "severity": "info",
                                  "message": f"box {label}: {len(mids)} strokes lie between q3 and q1; the one nearest the box centre was used as the median"})
                mid_v = (top_run[1] + bot_run[0]) / 2.0
                g = min(mids, key=lambda q: abs((q[0] + q[1]) / 2.0 - mid_v))
                rec["median_px"] = (g[0] + g[1]) / 2.0
            else:
                rec["median_px"] = None
                flags.append({"code": "box_median_missing", "severity": "warning",
                              "message": f"box {label}: no median stroke lies between q3 and q1; median withheld"})
            comps = []
            band = int(opts.get("outlier_half", 10))
            if top_run[0] - 2 > y0:
                comps += _box_band_components(ink, w, h, cxi, band, [(y0, top_run[0] - 1)], skip)
            if bot_run[1] + 3 < y1:
                comps += _box_band_components(ink, w, h, cxi, band, [(bot_run[1] + 2, y1)], skip)
            rec["outliers_px"] = [round(c["cy"], 2) for c in comps]
        cnt = used_names.get(label, 0)
        used_names[label] = cnt + 1
        if cnt:
            rec["name"] = f"{label}-{cnt + 1}"
        boxes.append(rec)
    return boxes, info


def _gradient_colorbar_rect(img, masks, rect, min_frac=0.5, min_width=3, min_contrast=40.0):
    """Locate a gradient or banded colorbar strip beside (or below) a heatmap panel."""
    ink = masks["ink"]
    w, h = img["width"], img["height"]
    left, right = int(round(rect["left"])), int(round(rect["right"]))
    top, bottom = int(round(rect["top"])), int(round(rect["bottom"]))
    best = None

    def _consider(cand, major):
        nonlocal best
        key = (-major, abs(cand["left"] + cand["right"] - left - right) if cand["right"] < left or cand["left"] > right else 0)
        if best is None or key < best[0]:
            best = (key, cand)

    y_lo, y_hi = max(0, top - 4), min(h - 1, bottom + 4)
    min_v = max(12, int(min_frac * max(1, bottom - top)))
    gap_x = max(8, int(0.35 * w))
    for rng in (range(right + 3, min(w, right + 3 + gap_x)), range(left - 3, max(-1, left - 3 - gap_x), -1)):
        runs = {}
        for x in rng:
            rr = _column_runs(ink, x, y_lo, y_hi + 1, min_v)
            if rr:
                runs[x] = max(rr, key=lambda r: r[1] - r[0])
        groups, cur = [], []
        for x in sorted(runs):
            if cur and x - cur[-1] <= 1:
                cur.append(x)
            else:
                if cur:
                    groups.append(cur)
                cur = [x]
        if cur:
            groups.append(cur)
        for grp in groups:
            if len(grp) < min_width:
                continue
            top_y = sorted(runs[x][0] for x in grp)[len(grp) // 2]
            bot_y = sorted(runs[x][1] for x in grp)[len(grp) // 2]
            if bot_y - top_y < min_v:
                continue
            mid = grp[len(grp) // 2]
            c_top = _sample_rgb(img, mid, min(bot_y, top_y + 1))
            c_bot = _sample_rgb(img, mid, max(top_y, bot_y - 1))
            if color_dist(c_top, c_bot) < min_contrast:
                continue
            _consider({"left": float(grp[0]), "right": float(grp[-1]), "top": float(top_y), "bottom": float(bot_y)}, bot_y - top_y)
    x_lo, x_hi = max(0, left - 4), min(w - 1, right + 4)
    min_h = max(12, int(min_frac * max(1, right - left)))
    gap_y = max(8, int(0.35 * h))
    for rng in (range(bottom + 3, min(h, bottom + 3 + gap_y)), range(top - 3, max(-1, top - 3 - gap_y), -1)):
        runs = {}
        for y in rng:
            rr = _row_runs(ink[y], x_lo, x_hi + 1, min_h)
            if rr:
                runs[y] = max(rr, key=lambda r: r[1] - r[0])
        groups, cur = [], []
        for y in sorted(runs):
            if cur and y - cur[-1] <= 1:
                cur.append(y)
            else:
                if cur:
                    groups.append(cur)
                cur = [y]
        if cur:
            groups.append(cur)
        for grp in groups:
            if len(grp) < min_width:
                continue
            lx = sorted(runs[y][0] for y in grp)[len(grp) // 2]
            rx = sorted(runs[y][1] for y in grp)[len(grp) // 2]
            if rx - lx < min_h:
                continue
            mid = grp[len(grp) // 2]
            c_l = _sample_rgb(img, min(rx, lx + 1), mid)
            c_r = _sample_rgb(img, max(lx, rx - 1), mid)
            if color_dist(c_l, c_r) < min_contrast:
                continue
            _consider({"left": float(lx), "right": float(rx), "top": float(grp[0]), "bottom": float(grp[-1])}, rx - lx)
    return None if best is None else best[1]


def extract_heatmap(img, masks, rect, opts, flags):
    """Sample a heatmap matrix: cell colours mapped to colorbar pixels, plus ticks."""
    w, h = img["width"], img["height"]
    x0, x1, y0, y1 = _interior(rect, 1)
    row_labels = [str(v) for v in parse_labels(opts.get("row_labels"), "row_labels")]
    col_labels = [str(v) for v in parse_labels(opts.get("col_labels"), "col_labels")]
    grid = find_gridlines(masks, rect)

    def _edges(lo, hi, internal, n_opt, what):
        pts = sorted(set(int(round(float(v))) for v in internal if lo + 2 < float(v) < hi - 2))
        if n_opt not in (None, ""):
            n = int(parse_number(n_opt, what))
            if n < 1 or n > 200:
                raise FigError(f"{what}: {n} is out of range 1..200")
            step = (hi - lo) / float(n)
            return [lo + step * i for i in range(n + 1)]
        if pts:
            return [float(lo)] + [float(p) for p in pts] + [float(hi)]
        return None

    row_edges = _edges(y0, y1, grid.get("rows") or [], opts.get("nrows"), "nrows")
    col_edges = _edges(x0, x1, grid.get("cols") or [], opts.get("ncols"), "ncols")
    if row_edges is None or col_edges is None:
        raise FigError("heatmap digitisation needs visible cell borders or explicit --nrows/--ncols")
    nrows, ncols = len(row_edges) - 1, len(col_edges) - 1
    if not row_labels:
        row_labels = [f"row-{i + 1}" for i in range(nrows)]
    if not col_labels:
        col_labels = [f"col-{j + 1}" for j in range(ncols)]
    if len(row_labels) != nrows or len(col_labels) != ncols:
        raise FigError(f"label counts ({len(row_labels)} rows, {len(col_labels)} cols) do not match the detected matrix ({nrows} x {ncols})")
    cb_raw = opts.get("colorbar_rect")
    cb_rect = parse_rect(cb_raw) if cb_raw not in (None, "") else None
    cb_source = "option" if cb_rect is not None else None
    if cb_rect is None:
        bars = find_solid_bars(img, masks, rect=None, min_len=12, max_len=int(1.2 * max(w, h)), min_thick=4, min_aspect=3.0)
        cands = []
        for b in bars:
            if b["orientation"] != "v" or not (b["x1"] < col_edges[0] or b["x0"] > col_edges[-1]):
                continue
            gap = col_edges[0] - b["x1"] if b["x1"] < col_edges[0] else b["x0"] - col_edges[-1]
            if gap > 0.35 * w:
                continue
            if b["y1"] < row_edges[0] - 6 or b["y0"] > row_edges[-1] + 6:
                continue
            cands.append((b, gap))
        if cands:
            cands.sort(key=lambda bg: (-(bg[0]["y1"] - bg[0]["y0"]), bg[1]))
            b = cands[0][0]
            cb_rect = {"left": float(b["x0"]), "right": float(b["x1"]), "top": float(b["y0"]), "bottom": float(b["y1"])}
            cb_source = "solid_bar"
    if cb_rect is None:
        g = _gradient_colorbar_rect(img, masks, rect)
        if g is not None:
            cb_rect = g
            cb_source = "gradient"
    hm = {"row_labels": row_labels, "col_labels": col_labels, "cells": [], "missing_cells": []}
    info = {"nrows": nrows, "ncols": ncols, "rows": row_edges, "cols": col_edges, "colorbar": None, "missing": []}
    if cb_rect is None:
        flags.append({"code": "colorbar_not_found", "severity": "error",
                      "message": "no colorbar strip was found inside the panel; pass --colorbar-rect x0,y0,x1,y1; heatmap cells are withheld"})
        return hm, info
    cb_labels = parse_labels(opts.get("cbticks"), "cbticks")
    cb_px_opt = opts.get("cbtick_px")
    ticks = None
    if cb_labels and cb_px_opt not in (None, ""):
        positions = sorted(parse_number(v, "cbtick_px") for v in str(cb_px_opt).replace(";", ",").split(",") if v.strip())
        ticks, flipped = align_ticks_labels(positions, cb_labels, "y", what="colorbar")
        info["ticks_flipped"] = flipped
    elif cb_labels:
        tk = find_ticks(masks, cb_rect, side=opts.get("cbtick_side", "right"))
        if not tk["major"]:
            tk = find_ticks(masks, cb_rect, side="left")
        if tk["major"]:
            ticks, flipped = align_ticks_labels(tk["major"], cb_labels, "y", what="colorbar")
            info["ticks_flipped"] = flipped
            info["ticks_source"] = "detected"
        else:
            flags.append({"code": "colorbar_ticks_missing", "severity": "warning",
                          "message": "colorbar ticks were not detected; pass --cbtick-px together with --cbticks"})
    if ticks:
        cb = {"scale": str(opts.get("cbscale", "auto")), "ticks": ticks}
        if opts.get("cbunit"):
            cb["unit"] = opts.get("cbunit")
        if opts.get("cblabel"):
            cb["label"] = opts.get("cblabel")
        hm["colorbar"] = cb
        info["colorbar"] = {"rect": [cb_rect["left"], cb_rect["top"], cb_rect["right"], cb_rect["bottom"]], "ticks": len(ticks), "source": cb_source}
    y_top = max(0, int(round(cb_rect["top"])))
    y_bot = min(h - 1, int(round(cb_rect["bottom"])))
    cbl = max(0, int(cb_rect["left"]) + 1)
    cbr = min(w - 1, int(cb_rect["right"]) - 1)
    if cbr < cbl:
        cbl = cbr = max(0, min(w - 1, int(round((cb_rect["left"] + cb_rect["right"]) / 2.0))))
    strip_cols = sorted(set([cbl, (cbl + cbr) // 2, cbr]))
    samples = []
    for y in range(y_top, y_bot + 1):
        acc = [0.0, 0.0, 0.0]
        for c in strip_cols:
            rgb = _sample_rgb(img, c, y)
            for k in range(3):
                acc[k] += rgb[k]
        samples.append((float(y), (acc[0] / len(strip_cols), acc[1] / len(strip_cols), acc[2] / len(strip_cols))))
    if len(samples) < 5:
        flags.append({"code": "colorbar_too_short", "severity": "error",
                      "message": f"colorbar strip has only {len(samples)} usable rows; pass --colorbar-rect around the full gradient"})
        return hm, info
    miss_tol = float(opts.get("cell_miss_tol", 95))
    for i in range(nrows):
        yc = int(round((row_edges[i] + row_edges[i + 1]) / 2.0))
        for j in range(ncols):
            xc = int(round((col_edges[j] + col_edges[j + 1]) / 2.0))
            acc = [0.0, 0.0, 0.0]
            cnt = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if xc + dx < 0 or xc + dx >= w or yc + dy < 0 or yc + dy >= h:
                        continue
                    rgb = _sample_rgb(img, xc + dx, yc + dy)
                    for k in range(3):
                        acc[k] += rgb[k]
                    cnt += 1
            rgb = tuple(v / cnt for v in acc)
            scores = [color_dist(rgb, s[1]) for s in samples]
            mval = min(scores)
            if mval > miss_tol:
                hm["missing_cells"].append({"row": row_labels[i], "col": col_labels[j]})
                info["missing"].append([i, j])
                continue
            band = [samples[k][0] for k in range(len(samples)) if scores[k] <= mval + 4.0]
            bar_px = sum(band) / len(band)
            hm["cells"].append({"row": i, "col": j, "bar_px": round(bar_px, 2),
                                "locator": f"heatmap cell ({row_labels[i]}, {col_labels[j]}) sampled at pixel ({xc}, {yc})"})
    if not hm["colorbar"]:
        hm["cells"] = []
        flags.append({"code": "colorbar_uncalibrated", "severity": "error",
                      "message": "heatmap colorbar ticks were not available; cell values are withheld"})
    return hm, info


def _x_slots(x_axis, x_info, opts):
    """Tick positions and labels for aligning bars/boxes with the x axis."""
    positions, labels = [], []
    if x_axis:
        if x_axis.get("scale") == "categorical":
            labels = [str(c) for c in x_axis.get("categories") or []]
            pos = x_info.get("positions") or []
            if len(pos) == len(labels):
                positions = [float(p) for p in pos]
        elif x_axis.get("ticks"):
            pairs = sorted(x_axis["ticks"], key=lambda t: float(t[0]))
            positions = [float(p) for p, _ in pairs]
            labels = [str(v) for _, v in pairs]
    return positions, labels


def _build_y2(masks, rect, opts, flags):
    """Optional right-hand axis built from --y2ticks / --y2tick-px."""
    sub = {}
    for k2, k in (("y2tick_px", "ytick_px"), ("y2ticks", "yticks"), ("y2scale", "yscale"),
                  ("y2unit", "yunit"), ("y2label", "ylabel"), ("y2tick_side", "ytick_side")):
        if opts.get(k2) not in (None, ""):
            sub[k] = opts.get(k2)
    if not sub:
        return None, None, None
    sub.setdefault("ytick_side", "right")
    return build_panel_axis("y2_axis", masks, rect, sub, flags)


def digitize_panel(img, opts=None, masks=None, rect=None, panel_id="1"):
    """Turn pixel geometry of one panel into a reading-sheet panel plus audit info."""
    opts = dict(opts or {})
    if masks is None:
        masks = build_masks(img)
    flags = []
    kind_raw = str(opts.get("kind", "line")).strip().lower()
    kmap = {"line": "line", "spectrum": "line", "curve": "line", "scatter": "scatter", "scatter_plot": "scatter",
            "points": "scatter", "bar": "bar", "bars": "bar", "column": "bar", "box": "box", "boxplot": "box",
            "heatmap": "heatmap", "matrix": "heatmap", "scalebar": "scalebar", "scale_bar": "scalebar"}
    if kind_raw not in kmap:
        raise FigError(f"kind {kind_raw!r}: allowed line, scatter, bar, box, heatmap, scalebar")
    kind = kmap[kind_raw]
    if rect is None:
        if opts.get("rect") not in (None, "", []):
            rect = parse_rect(opts.get("rect"))
        else:
            layout = find_panels(img, masks=masks)
            rect = pick_panel(layout, opts.get("panel", opts.get("panel_id", 1)))
    panel = {"id": str(panel_id), "kind": kind,
             "caption_locator": opts.get("caption_locator") or f"panel {panel_id} ({kind})",
             "source": os.path.basename(str(img["source"])) if img.get("source") else None,
             "bbox_px": [round(rect["left"], 1), round(rect["top"], 1), round(rect["right"], 1), round(rect["bottom"], 1)]}
    info = {"kind": kind, "panel_id": str(panel_id),
            "rect_px": [round(rect["left"], 1), round(rect["top"], 1), round(rect["right"], 1), round(rect["bottom"], 1)]}
    if kind == "scalebar":
        bars = find_solid_bars(img, masks, rect=None if opts.get("full_image") else rect,
                               min_len=int(opts.get("min_len", 12)),
                               max_len=int(parse_number(opts["max_len"], "max_len")) if opts.get("max_len") not in (None, "") else None,
                               min_thick=int(opts.get("min_thick", 3)),
                               min_aspect=float(opts.get("min_aspect", 2.0)))
        label = opts.get("bar_label") or opts.get("scale_label")
        panel["measurements"] = []
        if not bars:
            flags.append({"code": "scale_bar_not_found", "severity": "error",
                          "message": "no solid scale-bar-like rectangle was found; check --rect and the size thresholds"})
        elif not label:
            flags.append({"code": "scale_bar_label_missing", "severity": "error",
                          "message": "a scale bar was found but no label was supplied; pass --bar-label '10 um'"})
        else:
            idx = int(parse_number(opts.get("bar_index", 1), "bar_index")) - 1
            if idx < 0 or idx >= len(bars):
                idx = 0
            b = bars[idx]
            panel["scale_bar"] = {"px": b["px"], "label": str(label)}
            info["bar"] = {"index": idx + 1, "candidates": len(bars), "orientation": b["orientation"],
                           "px": b["px"], "rect": [b["x0"], b["y0"], b["x1"], b["y1"]], "color": b["color"]}
            raw_meas = opts.get("measure_px")
            if raw_meas not in (None, ""):
                names = [n.strip() for n in str(opts.get("measure_items", "")).replace("，", ",").split(",") if n.strip()]
                vals = [v.strip() for v in str(raw_meas).replace("，", ",").split(",") if v.strip()]
                for mi, v in enumerate(vals):
                    item = names[mi] if mi < len(names) else f"object-{mi + 1}"
                    panel["measurements"].append({"item": item, "label": item, "px": parse_number(v, "measure_px"),
                                                  "locator": opts.get("measure_locator") or f"manual pixel span for {item} in panel {panel_id}"})
        info["flags"] = flags
        return {"panel": panel, "info": info, "flags": flags}
    if kind == "heatmap":
        panel["x_axis"] = None
        panel["y_axis"] = None
        panel["y2_axis"] = None
        hm, hinfo = extract_heatmap(img, masks, rect, opts, flags)
        panel["heatmap"] = hm
        info["heatmap"] = {"nrows": hinfo["nrows"], "ncols": hinfo["ncols"], "cells": len(hm["cells"]),
                           "missing": len(hm["missing_cells"]), "colorbar": hinfo["colorbar"],
                           "row_edges": [round(v, 1) for v in hinfo["rows"]],
                           "col_edges": [round(v, 1) for v in hinfo["cols"]]}
        info["flags"] = flags
        return {"panel": panel, "info": info, "flags": flags}
    x_axis, x_cal, x_info = build_panel_axis("x_axis", masks, rect, opts, flags)
    y_axis, y_cal, y_info = build_panel_axis("y_axis", masks, rect, opts, flags)
    y2_axis, y2_cal, y2_info = _build_y2(masks, rect, opts, flags)
    panel["x_axis"] = x_axis
    panel["y_axis"] = y_axis
    panel["y2_axis"] = y2_axis
    info["x"] = {k: x_info.get(k) for k in ("source", "positions", "minor_ignored", "flipped") if k in x_info}
    info["y"] = {k: y_info.get(k) for k in ("source", "positions", "minor_ignored", "flipped") if k in y_info}
    if y2_info:
        info["y2"] = {k: y2_info.get(k) for k in ("source", "positions", "minor_ignored", "flipped") if k in y2_info}
    if kind == "line":
        sdefs = series_options(opts, flags)
        panel["series"] = extract_line(img, masks, rect, opts, flags, sdefs)
        info["series"] = [{"name": s["name"], "n": len(s["pixels"]), "axis": s.get("axis", "y")} for s in panel["series"]]
    elif kind == "scatter":
        sdefs = series_options(opts, flags)
        panel["series"] = extract_scatter(img, masks, rect, opts, flags, sdefs)
        info["series"] = [{"name": s["name"], "n": len(s["pixels"]), "axis": s.get("axis", "y")} for s in panel["series"]]
    elif kind == "bar":
        xpos, xlab = _x_slots(x_axis, x_info, opts)
        bars, binfo = extract_bars(img, masks, rect, opts, flags, y_cal, xpos, xlab)
        panel["bars"] = bars
        info["bars"] = {"n": len(bars), "baseline_px": binfo["baseline_px"], "baseline_source": binfo["baseline_source"],
                        "rejected": binfo["groups_rejected"]}
    elif kind == "box":
        xpos, xlab = _x_slots(x_axis, x_info, opts)
        boxes, binfo = extract_boxes(img, masks, rect, opts, flags, xpos, xlab)
        panel["boxes"] = boxes
        info["boxes"] = {"n": len(boxes), "slots": binfo["slots"], "slot_source": binfo["slot_source"],
                         "filled": binfo["filled"], "unfilled": binfo["unfilled"], "skipped": binfo["skipped"]}
    info["flags"] = flags
    return {"panel": panel, "info": info, "flags": flags}


def append_sheet_panel(sheet_path, panel, figure_id=None, replace=False):
    """Create or extend a reading-sheet JSON file with one digitised panel."""
    existing = None
    if os.path.exists(sheet_path):
        with open(sheet_path, "r", encoding="utf-8") as fh:
            existing = json.load(fh)
        if not isinstance(existing, dict) or not isinstance(existing.get("panels", []), list):
            raise FigError(f"{sheet_path}: existing sheet must be a JSON object with a panels list")
    if existing is None:
        existing = {"version": 1, "figure_id": figure_id or os.path.splitext(os.path.basename(sheet_path))[0], "panels": []}
    elif figure_id:
        existing["figure_id"] = figure_id
    panels = existing.setdefault("panels", [])
    pid = str(panel.get("id"))
    idx = next((i for i, p in enumerate(panels) if str(p.get("id")) == pid), None)
    if idx is not None and not replace:
        raise FigError(f"panel id {pid!r} already exists in {sheet_path}; use another --panel-id or pass --replace")
    if idx is not None:
        panels[idx] = panel
    else:
        panels.append(panel)
    with open(sheet_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(existing, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return {"sheet": sheet_path, "written": pid, "panels": [str(p.get("id")) for p in panels]}
def ascii_view(img, cols=100, crop=None, ink_only=False):
    """Coarse text rendering of an image region for visual probing."""
    w, h = img["width"], img["height"]
    x0, y0, x1, y1 = 0, 0, w, h
    if crop:
        x0 = max(0, int(crop["left"]))
        y0 = max(0, int(crop["top"]))
        x1 = min(w, int(round(crop["right"])) + 1)
        y1 = min(h, int(round(crop["bottom"])) + 1)
    cw, ch = x1 - x0, y1 - y0
    if cw <= 0 or ch <= 0:
        raise FigError(f"ascii crop {crop} is empty inside the {w}x{h} image")
    cols = max(8, min(400, int(cols)))
    rows = max(2, int(round(cols * ch / float(cw) * 0.5)))
    ramp = " .:-=+*#%@"
    bg = estimate_background(img)
    bg_l = luma(bg[0], bg[1], bg[2])
    lines = []
    for ry in range(rows):
        ya = y0 + (ry * ch) // rows
        yb = max(ya + 1, y0 + ((ry + 1) * ch) // rows)
        line = []
        for rx in range(cols):
            xa = x0 + (rx * cw) // cols
            xb = max(xa + 1, x0 + ((rx + 1) * cw) // cols)
            acc = 0.0
            cnt = 0
            for y in range(ya, yb):
                row = img["rows"][y]
                for x in range(xa, xb):
                    acc += luma(row[3 * x], row[3 * x + 1], row[3 * x + 2])
                    cnt += 1
            val = acc / max(1, cnt)
            d = abs(val - bg_l)
            idx = int(min(len(ramp) - 1, max(0, round(d / 255.0 * (len(ramp) - 1) * 1.8))))
            line.append(ramp[idx])
        lines.append("".join(line))
    return "\n".join(lines)


def crop_png(img, box, out_path, scale=2):
    """Write a nearest-neighbour enlarged crop as PNG for close visual inspection."""
    w, h = img["width"], img["height"]
    x0 = max(0, int(round(box["left"])))
    y0 = max(0, int(round(box["top"])))
    x1 = min(w - 1, int(round(box["right"])))
    y1 = min(h - 1, int(round(box["bottom"])))
    if x1 < x0 or y1 < y0:
        raise FigError(f"crop {box} is empty inside the {w}x{h} image")
    scale = max(1, min(8, int(scale)))
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    rows = []
    for y in range(y0, y1 + 1):
        src = img["rows"][y][3 * x0:3 * (x1 + 1)]
        line = bytearray()
        for _ in range(scale):
            line.extend(src)
        for _ in range(scale):
            rows.append(bytes(line))
    write_rgb_png(out_path, cw * scale, ch * scale, rows)
    return {"path": out_path, "width": cw * scale, "height": ch * scale, "scale": scale,
            "source_box": [x0, y0, x1, y1]}


def image_summary(img, masks=None, layout=None):
    """Compact JSON summary of an image for probing (no pixel dumps)."""
    if masks is None:
        masks = build_masks(img)
    if layout is None:
        layout = find_panels(img, masks=masks)
    hist = color_histogram(img, masks["bg"], top=8)
    return {"width": img["width"], "height": img["height"], "format": img.get("format"),
            "source": img.get("source"), "background": rgb_to_hex(masks["bg"]),
            "light_background": masks["light_bg"], "panels": layout["panels"],
            "flags": layout["flags"], "colors": hist}
