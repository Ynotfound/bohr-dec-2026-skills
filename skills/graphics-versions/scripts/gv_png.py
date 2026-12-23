"""gv_png.py - pure-stdlib PNG codec, mask rasterizer, pixel diff and masked composite.

Deterministic, offline, Python 3.10+. No third-party packages.
"""
import hashlib
import struct
import zlib
from pathlib import Path

SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])
MAX_PIXELS = 40000000


class PNGError(Exception):
    pass


class RegionError(Exception):
    pass


class Image:
    __slots__ = ("width", "height", "pixels")

    def __init__(self, width, height, pixels=None, fill=(255, 255, 255, 255)):
        width = int(width)
        height = int(height)
        if width <= 0 or height <= 0:
            raise PNGError("image dimensions must be positive")
        if width * height > MAX_PIXELS:
            raise PNGError("image too large for stdlib codec")
        self.width = width
        self.height = height
        if pixels is None:
            pixels = bytearray(bytes(fill) * (width * height))
        if len(pixels) != width * height * 4:
            raise PNGError("pixel buffer size mismatch")
        self.pixels = bytearray(pixels)

    def copy(self):
        return Image(self.width, self.height, bytearray(self.pixels))

    def get(self, x, y):
        i = (y * self.width + x) * 4
        p = self.pixels
        return p[i], p[i + 1], p[i + 2], p[i + 3]

    def set(self, x, y, rgba):
        if 0 <= x < self.width and 0 <= y < self.height:
            i = (y * self.width + x) * 4
            self.pixels[i:i + 4] = bytes(rgba)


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


def _unfilter(raw, width, height, bpp):
    stride = width * bpp
    out = bytearray(height * stride)
    prev = bytes(stride)
    pos = 0
    for y in range(height):
        ft = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if len(line) != stride:
            raise PNGError("truncated image data")
        if ft == 0:
            pass
        elif ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                upleft = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 255
        else:
            raise PNGError("unsupported PNG filter " + str(ft))
        out[y * stride:(y + 1) * stride] = line
        prev = bytes(line)
    return out


def decode_png(data):
    if data[:8] != SIGNATURE:
        raise PNGError("not a PNG file (bad signature)")
    pos = 8
    ihdr = None
    palette = None
    trns = None
    idat = bytearray()
    ended = False
    while pos + 8 <= len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        if len(body) != ln:
            raise PNGError("truncated chunk " + typ.decode("latin1", "replace"))
        if pos + 12 + ln > len(data):
            raise PNGError("missing chunk CRC")
        crc = struct.unpack(">I", data[pos + 8 + ln:pos + 12 + ln])[0]
        if (zlib.crc32(typ + body) & 0xffffffff) != crc:
            raise PNGError("bad chunk CRC")
        pos += 12 + ln
        if typ == b"IHDR":
            if len(body) != 13:
                raise PNGError("bad IHDR")
            ihdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"PLTE":
            palette = body
        elif typ == b"tRNS":
            trns = body
        elif typ == b"IDAT":
            idat.extend(body)
        elif typ == b"IEND":
            ended = True
            break
    if ihdr is None:
        raise PNGError("missing IHDR")
    if not ended:
        raise PNGError("missing IEND")
    width, height, depth, ctype, comp, filt, inter = ihdr
    if depth != 8:
        raise PNGError("only 8-bit PNG supported (got %d)" % depth)
    if comp != 0 or filt != 0:
        raise PNGError("unsupported PNG compression or filter method")
    if inter != 0:
        raise PNGError("interlaced PNG not supported; export a non-interlaced PNG")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if channels is None:
        raise PNGError("unsupported PNG color type %d" % ctype)
    if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        raise PNGError("image size out of supported range")
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise PNGError("corrupt PNG zlib stream: %s" % exc)
    need = height * (1 + width * channels)
    if len(raw) < need:
        raise PNGError("short PNG image data (need %d, got %d)" % (need, len(raw)))
    planes = _unfilter(raw[:need], width, height, channels)
    out = bytearray(width * height * 4)
    n = width * height
    if ctype == 0:
        for i in range(n):
            v = planes[i]
            j = i * 4
            out[j] = v
            out[j + 1] = v
            out[j + 2] = v
            out[j + 3] = 255
    elif ctype == 2:
        for i in range(n):
            j = i * 4
            k = i * 3
            out[j:j + 4] = planes[k:k + 3] + bytes([255])
    elif ctype == 3:
        if palette is None or len(palette) % 3 != 0:
            raise PNGError("palette PNG without valid PLTE")
        for i in range(n):
            idx = planes[i]
            j = i * 4
            k = idx * 3
            if k + 3 > len(palette):
                raise PNGError("palette index out of range")
            a = trns[idx] if trns is not None and idx < len(trns) else 255
            out[j] = palette[k]
            out[j + 1] = palette[k + 1]
            out[j + 2] = palette[k + 2]
            out[j + 3] = a
    elif ctype == 4:
        for i in range(n):
            j = i * 4
            k = i * 2
            v = planes[k]
            out[j] = v
            out[j + 1] = v
            out[j + 2] = v
            out[j + 3] = planes[k + 1]
    else:
        out[:] = planes
    return Image(width, height, out)


def read_png(path):
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise PNGError("cannot read image file: %s" % exc)
    return decode_png(data)


def _chunk(typ, body):
    return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xffffffff)


def encode_png(img, with_alpha=None):
    p = img.pixels
    if with_alpha is None:
        with_alpha = any(p[i] != 255 for i in range(3, len(p), 4))
    raw = bytearray()
    for y in range(img.height):
        raw.append(0)
        base = y * img.width * 4
        row = p[base:base + img.width * 4]
        if with_alpha:
            raw.extend(row)
        else:
            for x in range(0, len(row), 4):
                raw.extend(row[x:x + 3])
    ihdr = struct.pack(">IIBBBBB", img.width, img.height, 8, 6 if with_alpha else 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 9)
    return SIGNATURE + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def write_png(path, img, with_alpha=None):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(encode_png(img, with_alpha))
    return p


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fill_rect(img, x0, y0, x1, y1, rgba):
    x0 = max(0, int(x0))
    y0 = max(0, int(y0))
    x1 = min(img.width, int(x1))
    y1 = min(img.height, int(y1))
    for y in range(y0, y1):
        for x in range(x0, x1):
            img.set(x, y, rgba)


def rect_outline(img, x0, y0, x1, y1, rgba, width=1):
    for k in range(width):
        fill_rect(img, x0 + k, y0 + k, x1 - k, y0 + k + 1, rgba)
        fill_rect(img, x0 + k, y1 - k - 1, x1 - k, y1 - k, rgba)
        fill_rect(img, x0 + k, y0 + k, x0 + k + 1, y1 - k, rgba)
        fill_rect(img, x1 - k - 1, y0 + k, x1 - k, y1 - k, rgba)


def fill_circle(img, cx, cy, r, rgba):
    r2 = r * r
    for y in range(int(cy - r), int(cy + r) + 1):
        for x in range(int(cx - r), int(cx + r) + 1):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r2:
                img.set(x, y, rgba)


def normalize_region(region):
    if region is None:
        raise RegionError("empty region")
    if isinstance(region, (list, tuple)):
        if len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
            return normalize_region({"bbox": list(region)})
        if len(region) >= 3 and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in region):
            return normalize_region({"polygon": [list(p) for p in region]})
        raise RegionError("list region must be bbox (4 numbers) or polygon (>=3 points)")
    if not isinstance(region, dict):
        raise RegionError("unsupported region value")
    r = dict(region)
    unit = r.get("unit")
    normalized = r.get("normalized")
    if unit in ("normalized", "relative", "fraction", "norm"):
        norm_flag = True
    elif unit in ("pixel", "pixels", "px", "absolute"):
        norm_flag = False
    elif normalized is True:
        norm_flag = True
    elif normalized is False:
        norm_flag = False
    else:
        norm_flag = None
    rtype = r.get("type")
    if rtype is None:
        for cand in ("bbox", "rect", "polygon", "points", "circle", "ellipse"):
            if cand in r:
                rtype = cand
                break
    if rtype in ("rect", "rectangle"):
        rtype = "bbox"
    if rtype == "points":
        rtype = "polygon"
    if rtype == "bbox":
        bbox = r.get("bbox") if "bbox" in r else r.get("rect")
        if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4
                and all(isinstance(v, (int, float)) for v in bbox)):
            raise RegionError("bbox must be [x0, y0, x1, y1]")
        out = [float(v) for v in bbox]
        if out[2] <= out[0] or out[3] <= out[1]:
            raise RegionError("bbox must satisfy x0 < x1 and y0 < y1")
        return {"type": "bbox", "bbox": out, "unit": unit, "normalized": norm_flag}
    if rtype == "polygon":
        pts = r.get("polygon", r.get("points", r.get("vertices")))
        if not isinstance(pts, (list, tuple)) or len(pts) < 3:
            raise RegionError("polygon needs at least 3 points")
        out_pts = []
        for p in pts:
            if not (isinstance(p, (list, tuple)) and len(p) == 2
                    and all(isinstance(v, (int, float)) for v in p)):
                raise RegionError("polygon point must be [x, y]")
            out_pts.append([float(p[0]), float(p[1])])
        return {"type": "polygon", "points": out_pts, "unit": unit, "normalized": norm_flag}
    if rtype in ("circle", "ellipse"):
        inner = r.get(rtype) if isinstance(r.get(rtype), dict) else r
        center = inner.get("center", r.get("center"))
        if not (isinstance(center, (list, tuple)) and len(center) == 2
                and all(isinstance(v, (int, float)) for v in center)):
            raise RegionError("circle/ellipse needs center [cx, cy]")
        c = [float(center[0]), float(center[1])]
        if rtype == "circle":
            rad = inner.get("radius", r.get("radius"))
            if not isinstance(rad, (int, float)) or rad <= 0:
                raise RegionError("circle needs positive radius")
            return {"type": "circle", "center": c, "radius": float(rad), "unit": unit, "normalized": norm_flag}
        rx = inner.get("rx", r.get("rx"))
        ry = inner.get("ry", r.get("ry"))
        if not isinstance(rx, (int, float)) or not isinstance(ry, (int, float)) or rx <= 0 or ry <= 0:
            raise RegionError("ellipse needs positive rx and ry")
        return {"type": "ellipse", "center": c, "rx": float(rx), "ry": float(ry), "unit": unit, "normalized": norm_flag}
    raise RegionError("unknown region type: %r" % (rtype,))


def _resolved_norm(reg):
    flag = reg.get("normalized")
    if flag is not None:
        return bool(flag)
    t = reg["type"]
    if t == "bbox":
        vals = list(reg["bbox"])
    elif t == "polygon":
        vals = [v for p in reg["points"] for v in p]
    elif t == "circle":
        vals = list(reg["center"]) + [reg["radius"]]
    else:
        vals = list(reg["center"]) + [reg["rx"], reg["ry"]]
    if not vals or any(v < 0.0 or v > 1.0 for v in vals):
        return False
    return any(v != int(v) for v in vals)


def region_mask(region, width, height):
    if width <= 0 or height <= 0:
        raise RegionError("image dimensions must be positive")
    reg = normalize_region(region)
    bits = bytearray(width * height)
    norm = _resolved_norm(reg)
    t = reg["type"]
    if t == "bbox":
        x0, y0, x1, y1 = reg["bbox"]
        if norm:
            x0 *= width
            x1 *= width
            y0 *= height
            y1 *= height
        ix0 = max(0, int(round(x0)))
        iy0 = max(0, int(round(y0)))
        ix1 = min(width, int(round(x1)))
        iy1 = min(height, int(round(y1)))
        if ix1 <= ix0 or iy1 <= iy0:
            raise RegionError("bbox lies outside image bounds")
        fill = bytes([1]) * (ix1 - ix0)
        for y in range(iy0, iy1):
            base = y * width
            bits[base + ix0:base + ix1] = fill
    elif t == "polygon":
        pts = reg["points"]
        if norm:
            pts = [[p[0] * width, p[1] * height] for p in pts]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bx0 = max(0, int(min(xs)))
        bx1 = min(width, int(max(xs)) + 1)
        by0 = max(0, int(min(ys)))
        by1 = min(height, int(max(ys)) + 1)
        n = len(pts)
        for y in range(by0, by1):
            py = y + 0.5
            for x in range(bx0, bx1):
                px = x + 0.5
                inside = False
                j = n - 1
                for i in range(n):
                    xi, yi = pts[i]
                    xj, yj = pts[j]
                    if (yi > py) != (yj > py):
                        xcross = (xj - xi) * (py - yi) / (yj - yi) + xi
                        if px < xcross:
                            inside = not inside
                    j = i
                if inside:
                    bits[y * width + x] = 1
    else:
        cx, cy = reg["center"]
        if t == "circle":
            rx = ry = reg["radius"]
            if norm:
                cx *= width
                cy *= height
                rx *= min(width, height)
                ry = rx
        else:
            rx = reg["rx"]
            ry = reg["ry"]
            if norm:
                cx *= width
                cy *= height
                rx *= width
                ry *= height
        bx0 = max(0, int(cx - rx - 1))
        bx1 = min(width, int(cx + rx + 2))
        by0 = max(0, int(cy - ry - 1))
        by1 = min(height, int(cy + ry + 2))
        for y in range(by0, by1):
            dy = (y + 0.5 - cy) / ry
            for x in range(bx0, bx1):
                dx = (x + 0.5 - cx) / rx
                if dx * dx + dy * dy <= 1.0:
                    bits[y * width + x] = 1
    if not any(bits):
        raise RegionError("region mask is empty inside the image")
    return bits


def mask_to_image(bits, width, height):
    px = bytearray(width * height * 4)
    for i, v in enumerate(bits):
        c = 255 if v else 0
        j = i * 4
        px[j] = c
        px[j + 1] = c
        px[j + 2] = c
        px[j + 3] = 255
    return Image(width, height, px)


def save_mask(path, bits, width, height):
    return write_png(path, mask_to_image(bits, width, height), with_alpha=False)


def load_mask(path):
    img = read_png(path)
    bits = bytearray(img.width * img.height)
    p = img.pixels
    for i in range(img.width * img.height):
        j = i * 4
        bits[i] = 1 if (p[j] + p[j + 1] + p[j + 2]) >= 384 else 0
    return bits, img.width, img.height


def dilate_mask(bits, width, height, radius=1):
    cur = bytearray(1 if b else 0 for b in bits)
    for _ in range(max(0, int(radius))):
        tmp = bytearray(width * height)
        for y in range(height):
            base = y * width
            for x in range(width):
                if cur[base + x]:
                    tmp[base + x] = 1
                    if x > 0:
                        tmp[base + x - 1] = 1
                    if x + 1 < width:
                        tmp[base + x + 1] = 1
        nxt = bytearray(width * height)
        for y in range(height):
            base = y * width
            for x in range(width):
                if tmp[base + x]:
                    nxt[base + x] = 1
                    if y > 0:
                        nxt[base - width + x] = 1
                    if y + 1 < height:
                        nxt[base + width + x] = 1
        cur = nxt
    return cur


def diff_images(base, edited, mask=None):
    if base.width != edited.width or base.height != edited.height:
        return {"same_dimensions": False, "base_size": [base.width, base.height],
                "edited_size": [edited.width, edited.height]}
    w, h = base.width, base.height
    n = w * h
    a = base.pixels
    b = edited.pixels
    changed_total = 0
    sum_abs = 0
    max_abs = 0
    m_in = m_in_changed = m_out = m_out_changed = 0
    sum_abs_in = sum_abs_out = 0
    for i in range(n):
        j = i * 4
        d0 = abs(a[j] - b[j])
        d1 = abs(a[j + 1] - b[j + 1])
        d2 = abs(a[j + 2] - b[j + 2])
        d3 = abs(a[j + 3] - b[j + 3])
        changed = bool(d0 or d1 or d2 or d3)
        if changed:
            changed_total += 1
            sum_abs += d0 + d1 + d2 + d3
            md = max(d0, d1, d2, d3)
            if md > max_abs:
                max_abs = md
        if mask is not None:
            if mask[i]:
                m_in += 1
                if changed:
                    m_in_changed += 1
                    sum_abs_in += d0 + d1 + d2 + d3
            else:
                m_out += 1
                if changed:
                    m_out_changed += 1
                    sum_abs_out += d0 + d1 + d2 + d3
    stats = {
        "same_dimensions": True,
        "size": [w, h],
        "total_pixels": n,
        "changed_pixels": changed_total,
        "changed_ratio": round(changed_total / n, 6),
        "max_channel_diff": max_abs,
        "mean_abs_diff_all_channels": round(sum_abs / (4.0 * n), 4),
        "identical": changed_total == 0,
    }
    if mask is not None:
        stats["mask_pixels"] = m_in
        stats["outside_pixels"] = m_out
        stats["changed_inside"] = m_in_changed
        stats["changed_outside"] = m_out_changed
        stats["inside_changed_ratio"] = round(m_in_changed / m_in, 6) if m_in else None
        stats["outside_changed_ratio"] = round(m_out_changed / m_out, 6) if m_out else None
        stats["mean_abs_diff_inside"] = round(sum_abs_in / (4.0 * m_in), 4) if m_in else None
        stats["mean_abs_diff_outside"] = round(sum_abs_out / (4.0 * m_out), 4) if m_out else None
    return stats


def verdicts(stats, mask_given=True, require_change=True, warn_outside=0.01, fail_outside=0.05):
    codes = []
    if not stats.get("same_dimensions"):
        return ["DIMENSION_MISMATCH"]
    if require_change and stats.get("changed_pixels", 0) == 0:
        codes.append("NO_CHANGE")
    if mask_given and "inside_changed_ratio" in stats:
        ir = stats.get("inside_changed_ratio") or 0.0
        orr = stats.get("outside_changed_ratio") or 0.0
        if require_change and ir == 0.0:
            codes.append("EDIT_NO_EFFECT")
        if orr > fail_outside:
            codes.append("PROTECTED_VIOLATION")
        elif orr > warn_outside:
            codes.append("PROTECTED_DRIFT")
    return codes


def _box_blur(bits, width, height, radius):
    r = int(radius)
    tmp = [0.0] * (width * height)
    for y in range(height):
        base = y * width
        s = 0.0
        for x in range(-r, width + r):
            add = x + r
            rem = x - r - 1
            if 0 <= add < width:
                s += bits[base + add]
            if 0 <= rem < width:
                s -= bits[base + rem]
            if 0 <= x < width:
                tmp[base + x] = s
    out = [0.0] * (width * height)
    denom = float((2 * r + 1) * (2 * r + 1))
    for x in range(width):
        s = 0.0
        for y in range(-r, height + r):
            add = y + r
            rem = y - r - 1
            if 0 <= add < height:
                s += tmp[add * width + x]
            if 0 <= rem < height:
                s -= tmp[rem * width + x]
            if 0 <= y < height:
                out[y * width + x] = s / denom
    return out


def composite(base, edited, mask_bits, feather=0):
    if base.width != edited.width or base.height != edited.height:
        raise PNGError("base and edited images must have identical dimensions")
    if len(mask_bits) != base.width * base.height:
        raise PNGError("mask size does not match image size")
    w, h = base.width, base.height
    n = w * h
    out = base.copy()
    a = base.pixels
    b = edited.pixels
    o = out.pixels
    if not feather or feather <= 0:
        for i in range(n):
            if mask_bits[i]:
                j = i * 4
                o[j:j + 4] = b[j:j + 4]
        return out
    band = dilate_mask(mask_bits, w, h, int(feather))
    weights = _box_blur(band, w, h, int(feather))
    for i in range(n):
        wt = weights[i]
        if wt <= 0.0:
            continue
        j = i * 4
        if wt >= 1.0:
            o[j:j + 4] = b[j:j + 4]
        else:
            inv = 1.0 - wt
            o[j] = int(round(a[j] * inv + b[j] * wt))
            o[j + 1] = int(round(a[j + 1] * inv + b[j + 1] * wt))
            o[j + 2] = int(round(a[j + 2] * inv + b[j + 2] * wt))
            o[j + 3] = int(round(a[j + 3] * inv + b[j + 3] * wt))
    return out
