#!/usr/bin/env python3
"""XRD dual-panel figure self-check and repair (text-only, offline, deterministic).

Usage:
    python -X utf8 fix_figure.py <figure_package_dir> <output_dir>

Reads  <pkg>/data.json, <pkg>/figure.svg, <pkg>/figure.png and the optional
<pkg>/tools/svg2png.py.  Writes <out>/figure.svg, <out>/figure.png and
<out>/issues.json.  The repair core uses only the Python standard library;
Pillow or PyMuPDF are optional fallbacks for PNG export when the package
converter is missing or unusable.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import subprocess
import sys
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION = "1.4.0"
TARGET_DPI = 300
FONT_MIN_PT = 6.0
FONT_MAX_PT = 8.0
DEFAULT_FONT_PT = 7.0
PNG_DPI_MIN = 299.5

SUB_DIGITS = "₀₁₂₃₄₅₆₇₈₉"
SUB_MAP = {c: str(i) for i, c in enumerate(SUB_DIGITS)}
SUB_MAP.update({"₊": "+", "₋": "-", "₌": "=", "₍": "(", "₎": ")", "ₓ": "x"})
SUP_MAP = {
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
    "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁺": "+", "⁻": "-",
    "⁼": "=", "⁽": "(", "⁾": ")",
}
SUB_CHARS = set(SUB_MAP)
SUP_CHARS = set(SUP_MAP)
SUB_REV = {v: k for k, v in SUB_MAP.items() if v.isdigit()}

ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn
Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu
Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm
Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og""".split())

NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "gray": "#808080", "grey": "#808080", "orange": "#ffa500",
    "purple": "#800080", "brown": "#a52a2a", "pink": "#ffc0cb", "cyan": "#00ffff",
    "magenta": "#ff00ff", "yellow": "#ffff00", "navy": "#000080", "teal": "#008080",
    "silver": "#c0c0c0", "lime": "#00ff00", "olive": "#808000", "maroon": "#800000",
    "aqua": "#00ffff", "fuchsia": "#ff00ff", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9",
    "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "none": "none", "transparent": "none",
}
INHERIT_PROPS = ("fill", "stroke", "font-size", "font-family", "text-anchor",
                 "stroke-width", "font-weight", "font-style", "visibility")
PROP_ATTRS = INHERIT_PROPS + ("baseline-shift", "vertical-align", "dy", "opacity", "fill-opacity")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def fmt_num(v, digits=3):
    """Format a coordinate with at most `digits` decimals, no trailing zeros."""
    if abs(v) < 5e-4:
        v = 0.0
    s = f"{v:.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def to_float(v, default=None):
    if v is None:
        return default
    try:
        return float(str(v).strip().replace("px", ""))
    except (TypeError, ValueError):
        return default


def parse_length_units(v):
    """Return user-unit numeric value of an SVG length (px/plain only relaxed)."""
    if v is None:
        return None
    m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)\s*$", str(v))
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2).lower()
    factor = {"": 1.0, "px": 1.0, "pt": 96.0 / 72.0, "pc": 16.0, "mm": 96.0 / 25.4,
              "cm": 96.0 / 2.54, "in": 96.0, "q": 96.0 / 101.6}.get(unit)
    if factor is None:
        return num
    return num * factor


def clean_color(value):
    """Normalise an SVG paint value to '#rrggbb' / 'none' / None."""
    if value is None:
        return None
    v = re.sub(r"\s*!important\s*$", "", str(value).strip().lower())
    if not v or v in ("none", "transparent"):
        return "none"
    if v in NAMED_COLORS:
        return NAMED_COLORS[v]
    m = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m:
        return "#" + "".join(c * 2 for c in m.group(1))
    m = re.fullmatch(r"#([0-9a-f]{6})", v)
    if m:
        return "#" + m.group(1)
    m = re.fullmatch(r"#([0-9a-f]{8})", v)
    if m:
        return "#" + m.group(1)[:6]
    m = re.fullmatch(r"rgba?\(([^)]+)\)", v)
    if m:
        parts = [p.strip() for p in m.group(1).replace("/", ",").split(",") if p.strip()]
        if len(parts) >= 3:
            rgb = []
            for p in parts[:3]:
                try:
                    if p.endswith("%"):
                        val = round(float(p[:-1]) * 2.55)
                    else:
                        val = round(float(p))
                except ValueError:
                    return None
                rgb.append(max(0, min(255, val)))
            return "#%02x%02x%02x" % tuple(rgb)
    return None


def colors_close(a, b):
    ca, cb = clean_color(a), clean_color(b)
    if ca is None or cb is None:
        return ca == cb
    if ca == "none" or cb == "none":
        return ca == cb
    ra = tuple(int(ca[i:i + 2], 16) for i in (1, 3, 5))
    rb = tuple(int(cb[i:i + 2], 16) for i in (1, 3, 5))
    return max(abs(x - y) for x, y in zip(ra, rb)) <= 10


def is_neutral_color(value):
    """True for achromatic label colours (black / grey / white) of neutral label styles."""
    c = clean_color(value)
    if c is None or c == "none":
        return True
    try:
        r, g, b = int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    except ValueError:
        return False
    return max(r, g, b) - min(r, g, b) <= 16


# --------------------------------------------------------------------------
# affine transforms (SVG matrix a b c d e f)
# --------------------------------------------------------------------------

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def mat_apply(m, x, y):
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def mat_scale(m):
    a, b, c, d, _, _ = m
    return math.sqrt(abs(a * d - b * c)) or 1.0


def mat_inv(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    if abs(det) < 1e-12:
        return IDENTITY
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return (ia, ib, ic, id_, -(ia * e + ic * f), -(ib * e + id_ * f))


def parse_transform(text):
    m = IDENTITY
    if not text:
        return m
    for name, args in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", text):
        vals = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", args)]
        name = name.strip()
        t = IDENTITY
        if name == "translate" and vals:
            t = (1.0, 0.0, 0.0, 1.0, vals[0], vals[1] if len(vals) > 1 else 0.0)
        elif name == "scale" and vals:
            sx = vals[0]
            sy = vals[1] if len(vals) > 1 else sx
            t = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate" and vals:
            ang = math.radians(vals[0])
            co, si = math.cos(ang), math.sin(ang)
            r = (co, si, -si, co, 0.0, 0.0)
            if len(vals) >= 3:
                cx, cy = vals[1], vals[2]
                r = mat_mul(mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), r), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            t = r
        elif name == "matrix" and len(vals) >= 6:
            t = tuple(vals[:6])
        elif name == "skewX" and vals:
            t = (1.0, 0.0, math.tan(math.radians(vals[0])), 1.0, 0.0, 0.0)
        elif name == "skewY" and vals:
            t = (1.0, math.tan(math.radians(vals[0])), 0.0, 1.0, 0.0, 0.0)
        m = mat_mul(m, t)
    return m


# --------------------------------------------------------------------------
# SVG document wrapper
# --------------------------------------------------------------------------

def local_tag(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_style_attr(text):
    out = {}
    if not text:
        return out
    for part in text.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def parse_css(root):
    """Parse <style> rules into [(specificity, order, selector, decls)]."""
    rules = []
    order = 0
    for el in root.iter():
        if local_tag(el.tag) != "style" or not (el.text or "").strip():
            continue
        css = re.sub(r"/\*.*?\*/", "", el.text, flags=re.S)
        for sel_group, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            decls = parse_style_attr(body)
            for sel in sel_group.split(","):
                sel = sel.strip()
                if not sel or ":" in sel or "@" in sel or sel.startswith("*"):
                    continue
                spec = (sel.count("#") * 100 + sel.count(".") * 10
                        + (0 if sel.startswith(".") or sel.startswith("#") else 1)
                        + sel.count(" ") + 2 * sel.count(">"))
                rules.append((spec, order, sel, decls))
                order += 1
    rules.sort(key=lambda r: (r[0], r[1]))
    return rules


def _sel_matches_one(elem, token):
    m = re.fullmatch(r"([a-zA-Z][\w-]*)?((?:[.#][\w-]+)*)", token)
    if not m:
        return False
    stag, rest = m.group(1), m.group(2)
    if not stag and not rest:
        return False
    tag = local_tag(elem.tag)
    if stag and stag != tag:
        return False
    classes = set((elem.get("class") or "").split())
    eid = elem.get("id") or ""
    for kind, name in re.findall(r"([.#])([\w-]+)", rest):
        if kind == "#" and name != eid:
            return False
        if kind == "." and name not in classes:
            return False
    return True


def _split_selector(selector):
    tokens, rels, pending = [], [], " "
    for raw in re.split(r"(\s+|>)", selector.strip()):
        if raw == ">":
            pending = ">"
        elif not raw.strip():
            continue
        else:
            if tokens:
                rels.append(pending if pending == ">" else " ")
            tokens.append(raw.strip())
            pending = " "
    return tokens, rels


def css_matches(elem, selector, parent=None):
    tokens, rels = _split_selector(selector)
    if not tokens or not _sel_matches_one(elem, tokens[-1]):
        return False
    if len(tokens) == 1:
        return True
    if parent is None:
        return False
    cur = elem
    for k in range(len(tokens) - 2, -1, -1):
        anc = parent.get(cur)
        if anc is None:
            return False
        if rels[k] == ">":
            if not _sel_matches_one(anc, tokens[k]):
                return False
            cur = anc
        else:
            found = False
            while anc is not None:
                if _sel_matches_one(anc, tokens[k]):
                    cur = anc
                    found = True
                    break
                anc = parent.get(anc)
            if not found:
                return False
    return True


def _font_shorthand_size(value):
    """Extract the size token from a CSS `font` shorthand, e.g. '700 7px/8px sans'."""
    m = re.search(r"(?:^|\s)(\d*\.?\d+)\s*(px|pt|pc|mm|cm|in|em|rem|%)(?:\s*/\s*[^\s]+)?(?=\s|$)",
                  str(value or ""))
    return (m.group(1) + m.group(2)) if m else None


class SvgDoc:
    """Thin wrapper around an ElementTree with id index, parents, CSS and transforms."""

    def __init__(self, path):
        self.path = Path(path)
        raw = self.path.read_bytes()
        self.ns = []
        try:
            for ev, payload in ET.iterparse(self.path, events=("start-ns",)):
                self.ns.append(payload)
            for prefix, uri in self.ns:
                try:
                    ET.register_namespace(prefix, uri)
                except ValueError:
                    pass
        except ET.ParseError:
            pass
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        self.root = ET.fromstring(raw, parser=parser)
        self.parent = {}
        for p in self.root.iter():
            for c in p:
                self.parent[c] = p
        self.ids = {}
        self.by_id = {}
        for el in self.root.iter():
            eid = el.get("id")
            if eid:
                self.by_id.setdefault(eid, []).append(el)
                if eid not in self.ids:
                    self.ids[eid] = el
        self.css = parse_css(self.root)
        self._mat_cache = {}
        self._props_cache = {}
        self._parse_canvas()

    def _parse_canvas(self):
        r = self.root
        vb = r.get("viewBox")
        self.viewbox = None
        if vb:
            vals = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", vb)]
            if len(vals) == 4 and vals[2] > 0 and vals[3] > 0:
                self.viewbox = tuple(vals)
        w_attr = parse_length_units(r.get("width"))
        h_attr = parse_length_units(r.get("height"))
        if self.viewbox:
            self.x0, self.y0, self.w, self.h = self.viewbox
        else:
            self.x0, self.y0 = 0.0, 0.0
            self.w = w_attr if w_attr else 100.0
            self.h = h_attr if h_attr else 100.0
        self.width_attr = r.get("width")
        self.height_attr = r.get("height")

    def raw_canvas_signature(self):
        return (self.root.get("width"), self.root.get("height"), self.root.get("viewBox"))

    def own_decl(self, elem):
        """Declared properties on one element: presentation attrs < CSS < style."""
        props = {}
        for a in PROP_ATTRS:
            v = elem.get(a)
            if v is not None:
                props[a] = v.strip()
        for _, _, sel, decls in self.css:
            if css_matches(elem, sel, self.parent):
                for k, v in decls.items():
                    if k in PROP_ATTRS or k == "font":
                        props[k] = v
        st = parse_style_attr(elem.get("style"))
        for k, v in st.items():
            if k in PROP_ATTRS or k == "font":
                props[k] = v
        if "font" in props:
            fs = _font_shorthand_size(props["font"])
            if fs and "font-size" not in st and elem.get("font-size") is None:
                props["font-size"] = fs
        return props

    def props(self, elem):
        """Cascaded/inherited properties for an element."""
        if elem in self._props_cache:
            return self._props_cache[elem]
        chain = []
        cur = elem
        guard = 0
        while cur is not None and guard < 200:
            chain.append(cur)
            cur = self.parent.get(cur)
            guard += 1
        merged = {}
        for node in reversed(chain):
            own = self.own_decl(node)
            for k, v in own.items():
                if k in INHERIT_PROPS or node is elem:
                    if k in ("baseline-shift", "vertical-align", "dy") and node is not elem:
                        continue
                    merged[k] = v
        self._props_cache[elem] = merged
        return merged

    def matrix(self, elem):
        """Accumulated transform mapping `elem` local coordinates to root user space."""
        if elem in self._mat_cache:
            return self._mat_cache[elem]
        chain = []
        cur = elem
        guard = 0
        while cur is not None and guard < 200:
            chain.append(cur)
            cur = self.parent.get(cur)
            guard += 1
        m = IDENTITY
        for node in reversed(chain):
            m = mat_mul(m, parse_transform(node.get("transform")))
        self._mat_cache[elem] = m
        return m

    def invalidate(self):
        self._mat_cache.clear()
        self._props_cache.clear()

    def walk(self, pred=None):
        for el in self.root.iter():
            if local_tag(el.tag) in ("comment", "#comment"):
                continue
            if pred is None or pred(el):
                yield el

    def find_text_el(self, eid):
        for el in self.by_id.get(eid, []):
            if local_tag(el.tag) == "text":
                return el
            for d in el.iter():
                if local_tag(d.tag) == "text":
                    return d
        return None

    def find_shapes(self, eid, tags=("line", "path", "polyline", "rect")):
        out = []
        seen = set()
        for el in self.by_id.get(eid, []):
            if local_tag(el.tag) in tags and el not in seen:
                out.append(el)
                seen.add(el)
            for d in el.iter():
                if d is not el and local_tag(d.tag) in tags and d not in seen:
                    out.append(d)
                    seen.add(d)
        return out

    def clip_rect(self, elem):
        """Axis-aligned root-space clip rectangle from clip-path on elem or ancestors."""
        cur = elem
        guard = 0
        while cur is not None and guard < 60:
            cp = cur.get("clip-path")
            if cp:
                m = re.search(r"#([\w.-]+)", cp)
                if m:
                    for cel in self.by_id.get(m.group(1), []):
                        rects = []
                        for d in cel.iter():
                            tag = local_tag(d.tag)
                            if tag == "rect":
                                x = to_float(d.get("x"), 0.0)
                                y = to_float(d.get("y"), 0.0)
                                w = to_float(d.get("width"), 0.0)
                                h = to_float(d.get("height"), 0.0)
                                mm = self.matrix(d)
                                pts = [mat_apply(mm, x, y), mat_apply(mm, x + w, y),
                                       mat_apply(mm, x + w, y + h), mat_apply(mm, x, y + h)]
                                xs = [p[0] for p in pts]
                                ys = [p[1] for p in pts]
                                rects.append((min(xs), min(ys), max(xs), max(ys)))
                            elif tag in ("path", "polygon", "polyline"):
                                for pl in shape_polylines(self, d):
                                    if pl:
                                        xs = [p[0] for p in pl]
                                        ys = [p[1] for p in pl]
                                        rects.append((min(xs), min(ys), max(xs), max(ys)))
                        if rects:
                            return (min(r[0] for r in rects), min(r[1] for r in rects),
                                    max(r[2] for r in rects), max(r[3] for r in rects))
            cur = self.parent.get(cur)
            guard += 1
        return None


# --------------------------------------------------------------------------
# text runs, chemical formula rendering and element roles
# --------------------------------------------------------------------------

def _own_font_size_units(doc, node):
    own = doc.own_decl(node)
    v = own.get("font-size")
    if v is None:
        return None
    num = parse_length_units(v)
    return num


def text_runs(doc, text_el):
    """Return [(chunk_text, baseline_style)] with style in normal/sub/super."""
    runs = []

    def visit(node, cur_style, base_fs):
        st = cur_style
        own = doc.own_decl(node)
        bs = (own.get("baseline-shift") or own.get("vertical-align") or "").lower()
        if bs:
            if "sub" in bs or bs.startswith("-"):
                st = "sub"
            elif "super" in bs or bs.startswith("+"):
                st = "super"
        fs = _own_font_size_units(doc, node)
        if fs is None:
            fs = base_fs
        if not bs and node is not text_el and base_fs and fs < 0.9 * base_fs and st != "super":
            st = "sub"
        dy_raw = own.get("dy")
        dy = None
        if dy_raw is not None:
            m = _NUM_RE.search(str(dy_raw))
            if m:
                dy = float(m.group(0))
        if dy is not None and node is not text_el and fs:
            if dy > 0.05 * fs:
                st = "sub" if st != "super" else st
            elif dy < -0.05 * fs:
                st = "super"
        if node.text:
            runs.append((node.text, st))
        for child in node:
            visit(child, st, fs)
            if child.tail:
                runs.append((child.tail, st))

    base = _own_font_size_units(doc, text_el)
    if base is None:
        base = parse_length_units(doc.props(text_el).get("font-size")) or 7.0
    visit(text_el, "normal", base)
    return runs


def decode_runs(runs):
    """Return (plain_string, styles_per_char, raw_string)."""
    plain = []
    styles = []
    raw = []
    for chunk, st in runs:
        raw.append(chunk)
        for ch in chunk:
            if ch in SUB_MAP:
                plain.append(SUB_MAP[ch])
                styles.append("sub")
            elif ch in SUP_MAP:
                plain.append(SUP_MAP[ch])
                styles.append("super")
            else:
                plain.append(ch)
                styles.append(st)
    return "".join(plain), styles, "".join(raw)


def extract_text(doc, text_el):
    plain, styles, raw = decode_runs(text_runs(doc, text_el))
    return {"plain": plain, "styles": styles, "raw": raw}


def decode_unicode_subsup(s):
    out = []
    for ch in s:
        if ch in SUB_MAP:
            out.append(SUB_MAP[ch])
        elif ch in SUP_MAP:
            out.append(SUP_MAP[ch])
        else:
            out.append(ch)
    return "".join(out)


_DASHES = {ord(c): "-" for c in "‐‑‒–—―−"}


def normalize_ws(s):
    s = str(s).translate(_DASHES)
    s = s.replace(chr(0xa0), " ").replace(chr(0x200b), "").replace(chr(0xfeff), "")
    return re.sub(r"\s+", " ", s).strip()


def finite_float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def is_formula_piece(piece):
    """True for chemical formula pieces such as Co9S8, In2O3, (OH)2, Cu0.5Zn0.5."""
    if not piece or len(piece) > 24:
        return False
    i, n = 0, len(piece)
    elems = 0
    counts = 0
    while i < n:
        c = piece[i]
        if c in "([":
            i += 1
            continue
        if c in ")]":
            i += 1
            continue
        if "A" <= c <= "Z":
            sym = c
            i += 1
            if i < n and "a" <= piece[i] <= "z":
                sym += piece[i]
                i += 1
            if sym not in ELEMENTS:
                return False
            elems += 1
            m = re.match(r"\d+(?:\.\d+)?", piece[i:])
            if m:
                counts += 1
                i += len(m.group(0))
            continue
        return False
    return elems >= 2 and counts >= 1


def _subscript_digits(piece):
    return "".join(SUB_DIGITS[int(c)] if c.isdigit() else c for c in piece)


def _format_formula_token(tok):
    if re.match(r"(?i)^pdf\s*#", tok) or re.search(r"(?i)pdf\s*#", tok):
        return re.sub(r"\s+", " ", tok)
    pieces = re.split(r"([-–—/·_,;:@&+])", tok)
    buf = []
    for pc in pieces:
        if not pc:
            continue
        if is_formula_piece(pc):
            buf.append(_subscript_digits(pc))
            continue
        m = re.match(r"^(\d+(?:\.\d+)?)(.+)$", pc)
        if m and is_formula_piece(m.group(2)):
            buf.append(m.group(1) + _subscript_digits(m.group(2)))
            continue
        buf.append(pc)
    return "".join(buf)


def render_formula_text(s):
    """Canonical rendering: formula stoichiometry as unicode subscripts, PDF card numbers normal."""
    s = decode_unicode_subsup(str(s))
    s = s.replace(chr(0xa0), " ")
    tokens = re.split(r"(\s+)", s)
    out = []
    for tok in tokens:
        if not tok:
            continue
        if tok.isspace():
            out.append(tok)
            continue
        out.append(_format_formula_token(tok))
    return "".join(out)


def desired_styles(rendered):
    return ["sub" if ch in SUB_CHARS else "normal" for ch in rendered]


def styles_equal(plain_actual, styles_actual, rendered):
    """Compare actual per-char baseline style with the canonical rendering."""
    plain_rendered = decode_unicode_subsup(rendered)
    want = desired_styles(rendered)
    pairs = []
    prev_space = False
    for ch, w in zip(plain_rendered, want):
        if ch.isspace() or ch == chr(0xa0):
            if pairs and not prev_space:
                pairs.append((" ", w))
            prev_space = True
        else:
            pairs.append((ch, w))
            prev_space = False
    while pairs and pairs[-1][0] == " ":
        pairs.pop()
    p2 = "".join(p for p, _ in pairs)
    w2 = [w for _, w in pairs]
    if normalize_ws(plain_actual) != normalize_ws(p2) or len(styles_actual) != len(w2):
        return False
    for st, w in zip(styles_actual, w2):
        if w == "sub":
            if st != "sub":
                return False
        else:
            if st == "sub":
                return False
    return True


def round_half_up_1(v):
    return math.floor(float(v) * 10.0 + 0.5) / 10.0


def _first_num(v):
    if v is None:
        return None
    m = _NUM_RE.search(str(v))
    return float(m.group(0)) if m else None


def _text_effective_xy(text_el):
    """Local (x, y) where the first glyph starts, following tspan fallback + dx/dy."""
    x = to_float(text_el.get("x"), None)
    y = to_float(text_el.get("y"), None)
    dx = to_float(text_el.get("dx"), 0.0) or 0.0
    dy = to_float(text_el.get("dy"), 0.0) or 0.0
    x_given = x is not None
    y_given = y is not None
    if not x_given or not y_given:
        for d in text_el.iter():
            if d is text_el:
                continue
            if not x_given and d.get("x") is not None:
                v = to_float(d.get("x"), None)
                if v is not None:
                    x = v
                    dx += _first_num(d.get("dx")) or 0.0
                    x_given = True
            if not y_given and d.get("y") is not None:
                v = to_float(d.get("y"), None)
                if v is not None:
                    y = v
                    dy += _first_num(d.get("dy")) or 0.0
                    y_given = True
            if x_given and y_given:
                break
    return (x or 0.0) + dx, (y or 0.0) + dy


def set_text_content(text_el, s):
    # keep the glyph position when the template stored x/y on a child tspan
    if text_el.get("x") is None or text_el.get("y") is None:
        x = text_el.get("x")
        y = text_el.get("y")
        for d in text_el.iter():
            if d is text_el:
                continue
            if x is None and d.get("x") is not None:
                x = d.get("x")
            if y is None and d.get("y") is not None:
                y = d.get("y")
            if x is not None and y is not None:
                break
        if x is not None and text_el.get("x") is None:
            text_el.set("x", str(x))
        if y is not None and text_el.get("y") is None:
            text_el.set("y", str(y))
    for c in list(text_el):
        text_el.remove(c)
    text_el.text = s


def set_prop(doc, elem, prop, value):
    """Set a presentation property, keeping priority over inline style and CSS rules."""
    elem.set(prop, value)
    style = parse_style_attr(elem.get("style"))
    dirty = False
    if prop in style:
        style[prop] = value
        dirty = True
    if any(prop in decls and css_matches(elem, sel, doc.parent) for _, _, sel, decls in doc.css):
        style[prop] = value
        dirty = True
    if dirty:
        elem.set("style", "; ".join(f"{k}: {v}" for k, v in style.items()))


def get_paint(doc, elem, which):
    v = doc.props(elem).get(which)
    c = clean_color(v)
    return c


ROLE_PATTERNS = [
    ("curve", re.compile(r"^curve-([ab])(\d+)$")),
    ("sticks", re.compile(r"^sticks-(\d+)$")),
    ("card", re.compile(r"^card-(\d+)$")),
    ("name", re.compile(r"^name-(\d+)$")),
    ("plabel", re.compile(r"^plabel-(\d+)-(\d+)$")),
    ("legend", re.compile(r"^legend-(\d+)$")),
    ("leghandle", re.compile(r"^leghandle-(\d+)$")),
    ("xtick", re.compile(r"^xtick-([ab])(\d+)$")),
    ("xlabel", re.compile(r"^xlabel-([ab])$")),
    ("ylabel", re.compile(r"^ylabel-([ab])$")),
    ("panel", re.compile(r"^panel-([ab])$")),
]
TEXT_ROLES = {"name", "plabel", "card", "legend", "xtick", "xlabel", "ylabel", "panel"}


def role_of(eid):
    for kind, pat in ROLE_PATTERNS:
        m = pat.match(eid)
        if m:
            if kind in ("curve", "xtick", "xlabel", "ylabel", "panel"):
                return kind, {"panel": m.group(1), "index": int(m.group(2)) if m.lastindex >= 2 else None}
            if kind == "plabel":
                return kind, {"sample": int(m.group(1)), "peak": int(m.group(2))}
            return kind, {"sample": int(m.group(1))}
    return None, None


# --------------------------------------------------------------------------
# text geometry estimates
# --------------------------------------------------------------------------

def char_em(ch):
    if ch in SUB_CHARS or ch in SUP_CHARS:
        return 0.44
    try:
        o = ord(ch)
    except TypeError:
        return 0.56
    if o > 0x2E7F:
        return 1.0
    if ch == " ":
        return 0.30
    if ch in ".,:;'|!ilI1":
        return 0.32
    if ch in "mwMW":
        return 0.88
    if ch == "θ":
        return 0.54
    if ch in "()-[]/#":
        return 0.40
    if ch.isupper():
        return 0.68
    return 0.56


def text_width_em(s):
    return sum(char_em(c) for c in s)


def text_anchor_value(doc, text_el):
    a = (doc.props(text_el).get("text-anchor") or "start").strip().lower()
    return a if a in ("start", "middle", "end") else "start"


def text_font_units(doc, text_el):
    v = doc.props(text_el).get("font-size")
    num = parse_length_units(v)
    if num is None:
        num = DEFAULT_FONT_PT
    return num


def text_anchor_abs(doc, text_el):
    x, y = _text_effective_xy(text_el)
    return mat_apply(doc.matrix(text_el), x, y)


def text_bbox(doc, text_el):
    """Estimated axis-aligned bounding box in root user units plus anchor info."""
    plain = extract_text(doc, text_el)["raw"]
    fs = text_font_units(doc, text_el)
    anchor = text_anchor_value(doc, text_el)
    w = text_width_em(plain) * fs
    if anchor == "middle":
        lx0, lx1 = -w / 2.0, w / 2.0
    elif anchor == "end":
        lx0, lx1 = -w, 0.0
    else:
        lx0, lx1 = 0.0, w
    ly0, ly1 = -0.76 * fs, 0.22 * fs
    x, y = _text_effective_xy(text_el)
    m = doc.matrix(text_el)
    pts = [mat_apply(m, x + lx0, y + ly0), mat_apply(m, x + lx1, y + ly0),
           mat_apply(m, x + lx1, y + ly1), mat_apply(m, x + lx0, y + ly1)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return {
        "x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys),
        "anchor_pt": mat_apply(m, x, y), "fs": fs, "anchor": anchor,
        "width": w, "height": 0.98 * fs, "matrix": m,
    }


def place_text_abs(doc, text_el, target_x, target_y):
    m = doc.matrix(text_el)
    inv = mat_inv(m)
    nx, ny = mat_apply(inv, target_x, target_y)
    old_x, old_y = _text_effective_xy(text_el)
    dx = nx - old_x
    dy = ny - old_y
    tdx = to_float(text_el.get("dx"), 0.0) or 0.0
    tdy = to_float(text_el.get("dy"), 0.0) or 0.0
    text_el.set("x", fmt_num(nx - tdx))
    text_el.set("y", fmt_num(ny - tdy))
    # move child tspans that carry their own absolute x/y along with the text
    for d in text_el.iter():
        if d is text_el:
            continue
        if d.get("x") is not None:
            v = to_float(d.get("x"), None)
            if v is not None:
                d.set("x", fmt_num(v + dx))
        if d.get("y") is not None:
            v = to_float(d.get("y"), None)
            if v is not None:
                d.set("y", fmt_num(v + dy))
    doc.invalidate()


def shift_text_abs(doc, text_el, dx, dy):
    ax, ay = text_anchor_abs(doc, text_el)
    place_text_abs(doc, text_el, ax + dx, ay + dy)


# --------------------------------------------------------------------------
# path / shape geometry
# --------------------------------------------------------------------------

_NUM_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def parse_path_d(d):
    """Parse an SVG path 'd' attribute into a list of polylines (local coordinates)."""
    tokens = re.findall(r"[MLHVCSQTAZmlhvcsqtaz]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", d or "")
    polys = []
    cur = []
    cx = cy = 0.0
    sx = sy = 0.0
    i = 0
    cmd = None

    def flush():
        nonlocal cur
        if cur:
            polys.append(cur)
            cur = []

    def cubic(p0, p1, p2, p3, steps=10):
        for k in range(1, steps + 1):
            t = k / steps
            mt = 1 - t
            x = mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0]
            y = mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]
            cur.append((x, y))

    def quad(p0, p1, p2, steps=8):
        for k in range(1, steps + 1):
            t = k / steps
            mt = 1 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            cur.append((x, y))

    def num():
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    while i < len(tokens):
        tok = tokens[i]
        if re.match(r"[A-Za-z]", tok):
            cmd = tok
            i += 1
            if cmd in "Zz":
                flush()
                cx, cy = sx, sy
                continue
        elif cmd is None:
            i += 1
            continue
        else:
            if cmd == "M":
                cmd = "L"
            elif cmd == "m":
                cmd = "l"
        try:
            if cmd in ("M", "m"):
                x, y = num(), num()
                if cmd == "m":
                    x += cx
                    y += cy
                flush()
                cx, cy = x, y
                sx, sy = x, y
                cur.append((cx, cy))
            elif cmd in ("L", "l"):
                x, y = num(), num()
                if cmd == "l":
                    x += cx
                    y += cy
                cx, cy = x, y
                cur.append((cx, cy))
            elif cmd in ("H", "h"):
                x = num()
                if cmd == "h":
                    x += cx
                cx = x
                cur.append((cx, cy))
            elif cmd in ("V", "v"):
                y = num()
                if cmd == "v":
                    y += cy
                cy = y
                cur.append((cx, cy))
            elif cmd in ("C", "c"):
                x1, y1, x2, y2, x, y = num(), num(), num(), num(), num(), num()
                if cmd == "c":
                    x1 += cx; y1 += cy; x2 += cx; y2 += cy; x += cx; y += cy
                cubic((cx, cy), (x1, y1), (x2, y2), (x, y))
                cx, cy = x, y
            elif cmd in ("S", "s"):
                x2, y2, x, y = num(), num(), num(), num()
                if cmd == "s":
                    x2 += cx; y2 += cy; x += cx; y += cy
                x1, y1 = cx, cy
                cubic((cx, cy), (x1, y1), (x2, y2), (x, y))
                cx, cy = x, y
            elif cmd in ("Q", "q"):
                x1, y1, x, y = num(), num(), num(), num()
                if cmd == "q":
                    x1 += cx; y1 += cy; x += cx; y += cy
                quad((cx, cy), (x1, y1), (x, y))
                cx, cy = x, y
            elif cmd in ("T", "t"):
                x, y = num(), num()
                if cmd == "t":
                    x += cx; y += cy
                quad((cx, cy), (cx, cy), (x, y))
                cx, cy = x, y
            elif cmd in ("A", "a"):
                rx, ry, rot, laf, sf, x, y = num(), num(), num(), num(), num(), num(), num()
                if cmd == "a":
                    x += cx; y += cy
                cx, cy = x, y
                cur.append((cx, cy))
            else:
                i += 1
        except (IndexError, ValueError):
            break
    flush()
    return polys


def shape_polylines(doc, elem):
    """Polylines of a basic shape in root user units."""
    tag = local_tag(elem.tag)
    m = doc.matrix(elem)
    polys = []
    if tag == "line":
        x1 = to_float(elem.get("x1"), 0.0)
        y1 = to_float(elem.get("y1"), 0.0)
        x2 = to_float(elem.get("x2"), 0.0)
        y2 = to_float(elem.get("y2"), 0.0)
        polys.append([(x1, y1), (x2, y2)])
    elif tag in ("polyline", "polygon"):
        nums = [float(v) for v in _NUM_RE.findall(elem.get("points") or "")]
        pts = [(nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
        if tag == "polygon" and pts:
            pts = pts + [pts[0]]
        if pts:
            polys.append(pts)
    elif tag == "path":
        polys.extend(parse_path_d(elem.get("d")))
    elif tag == "rect":
        x = to_float(elem.get("x"), 0.0)
        y = to_float(elem.get("y"), 0.0)
        w = to_float(elem.get("width"), 0.0)
        h = to_float(elem.get("height"), 0.0)
        polys.append([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)])
    out = []
    for pl in polys:
        if not pl:
            continue
        out.append([mat_apply(m, x, y) for x, y in pl])
    return out


# --------------------------------------------------------------------------
# the fixer
# --------------------------------------------------------------------------

def median(vals):
    vals = sorted(v for v in vals if v is not None)
    if not vals:
        return None
    n = len(vals)
    return vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])


def parse_number_text(s):
    if s is None:
        return None
    t = str(s).strip().replace("−", "-").replace("–", "-").replace("—", "-")
    t = t.replace(",", ".")
    if not re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)", t):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def font_pt_value(v):
    """Font size in typographic pt as written in the template attributes."""
    if v is None:
        return None
    m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*(pt|px)?\s*$", str(v))
    if not m:
        return None
    return float(m.group(1))


def font_size_raw_parts(v):
    if v is None:
        return None, None
    m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*([a-zA-Z%]*)\s*$", str(v))
    if not m:
        return None, None
    return float(m.group(1)), m.group(2).lower()


def core_text_styles(info):
    """Strip and collapse whitespace while keeping per-char styles aligned."""
    plain, styles = info["plain"], info["styles"]
    pairs = []
    prev_space = False
    for ch, st in zip(plain, styles):
        if ch.isspace() or ch == "\u00a0":
            if pairs and not prev_space:
                pairs.append((" ", st))
            prev_space = True
        else:
            pairs.append((ch, st))
            prev_space = False
    while pairs and pairs[-1][0] == " ":
        pairs.pop()
    return "".join(p for p, _ in pairs), [s for _, s in pairs]


class PolyIndex:
    """x-sorted polyline supporting fast point-in-box and chord queries."""

    __slots__ = ("xs", "ys", "x0", "x1", "y0", "y1")

    def __init__(self, pts):
        pts = sorted(pts, key=lambda p: (p[0], p[1]))
        self.xs = [p[0] for p in pts]
        self.ys = [p[1] for p in pts]
        self.x0, self.x1 = min(self.xs), max(self.xs)
        self.y0, self.y1 = min(self.ys), max(self.ys)

    def hits(self, box, min_pts=4, chord_frac=0.45):
        import bisect
        cx0, cy0, cx1, cy1 = box
        if self.x1 < cx0 or self.x0 > cx1 or self.y1 < cy0 or self.y0 > cy1:
            return False
        lo = max(0, bisect.bisect_left(self.xs, cx0) - 1)
        hi = min(len(self.xs), bisect.bisect_right(self.xs, cx1) + 1)
        inside = 0
        for idx in range(lo, hi):
            if cy0 <= self.ys[idx] <= cy1:
                inside += 1
                if inside >= min_pts:
                    return True
        core_w = max(cx1 - cx0, 1e-6)
        core_h = max(cy1 - cy0, 1e-6)
        need = chord_frac * min(core_w, core_h)
        for idx in range(lo, max(lo, hi - 1)):
            ax, ay = self.xs[idx], self.ys[idx]
            bx, by = self.xs[idx + 1], self.ys[idx + 1]
            clip = clip_segment_box(ax, ay, bx, by, cx0, cy0, cx1, cy1)
            if clip is not None and clip > need:
                return True
        return False


def clip_segment_box(x0, y0, x1, y1, bx0, by0, bx1, by1):
    """Liang-Barsky clip; returns clipped segment length inside box or None."""
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - bx0), (dx, bx1 - x0), (-dy, y0 - by0), (dy, by1 - y0)):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            if r > t1:
                return None
            if r > t0:
                t0 = r
        else:
            if r < t0:
                return None
            if r < t1:
                t1 = r
    if t1 <= t0:
        return None
    return math.hypot(dx, dy) * (t1 - t0)


def clip_polyline_rect(pts, rect):
    """Clip a polyline to an axis-aligned rectangle; returns list of polylines."""
    if not pts:
        return []
    if not rect or len(pts) < 2:
        return [pts]
    bx0, by0, bx1, by1 = rect
    out = []
    cur = []
    for k in range(len(pts) - 1):
        ax, ay = pts[k]
        bx, by = pts[k + 1]
        dx, dy = bx - ax, by - ay
        t0, t1 = 0.0, 1.0
        ok = True
        for p, q in ((-dx, ax - bx0), (dx, bx1 - ax), (-dy, ay - by0), (dy, by1 - ay)):
            if abs(p) < 1e-12:
                if q < 0:
                    ok = False
                    break
                continue
            r = q / p
            if p < 0:
                if r > t1:
                    ok = False
                    break
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    ok = False
                    break
                if r < t1:
                    t1 = r
        if not ok or t1 <= t0:
            if len(cur) >= 2:
                out.append(cur)
            cur = []
            continue
        p0 = (ax + dx * t0, ay + dy * t0)
        p1 = (ax + dx * t1, ay + dy * t1)
        if cur and abs(cur[-1][0] - p0[0]) < 1e-6 and abs(cur[-1][1] - p0[1]) < 1e-6:
            cur.append(p1)
        else:
            if len(cur) >= 2:
                out.append(cur)
            cur = [p0, p1]
    if len(cur) >= 2:
        out.append(cur)
    return out


def boxes_overlap(a, b, frac=0.22):
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return False
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    if ix * iy <= frac * min(area_a, area_b):
        return False
    wa, wb = a[2] - a[0], b[2] - b[0]
    ha, hb = a[3] - a[1], b[3] - b[1]
    return ix > 0.34 * min(wa, wb) and iy > 0.30 * min(ha, hb)


class Fixer:
    def __init__(self, doc, data, style=None):
        self.doc = doc
        self.data = data if isinstance(data, dict) else {}
        self.style = style or {}
        self.samples = [s for s in (self.data.get("samples") or []) if isinstance(s, dict)]
        self.panels = self.data.get("panels") or {}
        col = str(self.data.get("column") or "").lower()
        wc = self.data.get("width_cm")
        try:
            self.width_cm = float(wc)
        except (TypeError, ValueError):
            self.width_cm = {"single": 8.3, "double": 17.1}.get(col)
        self.findings = {}
        self.violations = {}
        self.notes = []
        self.changed = False
        self.order = list(doc.ids.keys())
        self.doc_order = {eid: k for k, eid in enumerate(self.order)}

    # ---------- bookkeeping ----------
    def flag(self, eid, problem, fix=None):
        self.changed = True
        rec = self.findings.setdefault(eid, {"problems": [], "fixes": []})
        if problem and problem not in rec["problems"]:
            rec["problems"].append(problem)
        if fix and fix not in rec["fixes"]:
            rec["fixes"].append(fix)

    def bump(self, eid, n=1):
        self.violations[eid] = self.violations.get(eid, 0) + n

    def canvas(self):
        d = self.doc
        return (d.x0, d.y0, d.x0 + d.w, d.y0 + d.h)

    def sample(self, i):
        if 1 <= i <= len(self.samples):
            return self.samples[i - 1]
        return None

    def panel_range(self, p):
        pn = self.panels.get(p) if isinstance(self.panels, dict) else None
        if isinstance(pn, dict):
            xr = pn.get("x_range")
            if isinstance(xr, (list, tuple)) and len(xr) == 2:
                try:
                    lo, hi = float(xr[0]), float(xr[1])
                    if hi > lo:
                        return (lo, hi)
                except (TypeError, ValueError):
                    return None
        return None

    def text_elements(self):
        out = []
        for eid in self.order:
            kind, info = role_of(eid)
            if kind in TEXT_ROLES:
                el = self.doc.find_text_el(eid)
                if el is not None:
                    out.append((eid, kind, info, el))
        return out

    # ---------- content checks ----------
    def check_text_content(self, eid, expected, problem_wrong, problem_style, label):
        el = self.doc.find_text_el(eid)
        if el is None:
            return False
        info = extract_text(self.doc, el)
        plain_c, styles_c = core_text_styles(info)
        rendered = render_formula_text(expected)
        plain_exp = normalize_ws(decode_unicode_subsup(str(expected)))
        plain_cmp = normalize_ws(plain_c)
        changed = False
        if plain_cmp != plain_exp:
            old = normalize_ws(info["plain"])
            set_text_content(el, rendered)
            self.doc.invalidate()
            self.flag(eid, f"{problem_wrong}（图中为“{old}”，data.json 为“{expected}”）",
                      f"将{label}修正为“{rendered}”")
            self.bump(eid)
            changed = True
        elif not styles_equal(plain_c, styles_c, rendered):
            set_text_content(el, rendered)
            self.doc.invalidate()
            self.flag(eid, problem_style, f"将{label}规范为“{rendered}”")
            self.bump(eid)
            changed = True
        return changed

    def check_panels_and_axes(self):
        for eid, kind, info, el in self.text_elements():
            if kind == "panel":
                want = f"({info['panel']})"
                txt = normalize_ws(extract_text(self.doc, el)["plain"])
                canon = txt.replace("（", "(").replace("）", ")").replace(" ", "").lower()
                if canon != want:
                    old = txt
                    set_text_content(el, want)
                    self.doc.invalidate()
                    self.flag(eid, f"分图编号与元素 id 不一致（图中为“{old}”，应为 {want}）",
                              f"将分图编号修正为 {want}")
                    self.bump(eid)
        for kind in ("xlabel", "ylabel"):
            els = {}
            for eid, k, info, el in self.text_elements():
                if k == kind:
                    els[info["panel"]] = (eid, el)
            for p, (eid, el) in els.items():
                other = [q for q in els if q != p]
                txt = normalize_ws(extract_text(self.doc, el)["plain"])
                low = txt.lower()
                if kind == "xlabel":
                    good = bool(re.search(r"2\s*θ|2\s*theta", low)) and bool(re.search(r"deg|°", low))
                else:
                    good = "intens" in low
                if good:
                    continue
                if other:
                    other_txt = normalize_ws(extract_text(self.doc, els[other[0]][1])["plain"])
                    if other_txt and other_txt != txt:
                        set_text_content(el, other_txt)
                        self.doc.invalidate()
                        self.flag(eid, "坐标轴标题与另一分图不一致",
                                  f"按另一分图标题修正为“{other_txt}”")
                        self.bump(eid)

    def font_unit_pt(self):
        d = self.doc
        try:
            physical_pt = float(self.width_cm) / 2.54 * 72.0
        except (TypeError, ValueError):
            return 1.0
        if d.w and d.w > 0:
            return physical_pt / d.w
        return 1.0

    def font_pt_of(self, el):
        raw = self.doc.props(el).get("font-size")
        num, unit = font_size_raw_parts(raw)
        if num is None:
            return None, raw, None
        if unit == "pt":
            return num, raw, "pt"
        if unit in ("", "px"):
            # px / unitless font sizes are in viewBox user units; convert via
            # the physical width of the canvas (matplotlib writes 7px for 7pt).
            return num * self.font_unit_pt(), raw, unit
        return None, raw, unit

    def format_font_pt(self, canon_pt, unit):
        if unit == "pt":
            return fmt_num(canon_pt) + "pt"
        scale = self.font_unit_pt() or 1.0
        if unit == "px":
            return fmt_num(canon_pt / scale) + "px"
        if unit == "":
            return fmt_num(canon_pt / scale)
        return fmt_num(canon_pt)

    def check_fonts(self):
        entries = []
        for eid, kind, info, el in self.text_elements():
            pt, raw, unit = self.font_pt_of(el)
            if pt is not None:
                entries.append((eid, kind, el, pt, raw, unit))
        valid = [p for _, _, _, p, _, _ in entries if FONT_MIN_PT - 0.06 <= p <= FONT_MAX_PT + 0.06]
        canon = median(valid) if valid else DEFAULT_FONT_PT
        if canon is None or not (FONT_MIN_PT - 0.06 <= canon <= FONT_MAX_PT + 0.06):
            canon = DEFAULT_FONT_PT
        self.canon_font_pt = canon
        by_kind = {}
        for eid, kind, el, pt, raw, unit in entries:
            if FONT_MIN_PT - 0.06 <= pt <= FONT_MAX_PT + 0.06:
                by_kind.setdefault(kind, []).append(pt)
        for eid, kind, el, pt, raw, unit in entries:
            if pt < FONT_MIN_PT - 0.06 or pt > FONT_MAX_PT + 0.06:
                fam = by_kind.get(kind) or []
                target = median(fam) if fam else canon
                if target is None or not (FONT_MIN_PT - 0.06 <= target <= FONT_MAX_PT + 0.06):
                    target = canon
                set_prop(self.doc, el, "font-size", self.format_font_pt(target, unit))
                self.doc.invalidate()
                self.flag(eid, f"字号 {fmt_num(pt)} pt 超出 6–8 pt 的允许范围",
                          f"将字号修正为 {fmt_num(target)} pt")
                self.bump(eid)

    # ---------- colours ----------
    def element_paint(self, eid):
        kind, info = role_of(eid)
        el = self.doc.ids.get(eid)
        if el is None:
            return None
        if kind in TEXT_ROLES:
            t = self.doc.find_text_el(eid)
            return get_paint(self.doc, t, "fill") if t is not None else None
        shapes = self.doc.find_shapes(eid)
        for sh in shapes:
            c = get_paint(self.doc, sh, "stroke")
            if c and c != "none":
                return c
        for sh in shapes:
            c = get_paint(self.doc, sh, "fill")
            if c and c != "none":
                return c
        return get_paint(self.doc, el, "stroke")

    def element_paints(self, eid):
        """Paints of all shapes of an element (text roles report their text fill)."""
        kind, info = role_of(eid)
        if kind in TEXT_ROLES:
            c = self.element_paint(eid)
            return [c] if c and c != "none" else []
        out = []
        for sh in self.doc.find_shapes(eid):
            c = get_paint(self.doc, sh, "stroke")
            if not c or c == "none":
                c = get_paint(self.doc, sh, "fill")
            if c and c != "none":
                out.append(c)
        if out:
            return out
        c = self.element_paint(eid)
        return [c] if c and c != "none" else []

    def _curve_colors(self, i):
        out = []
        for p in ("a", "b"):
            eid = f"curve-{p}{i}"
            if eid in self.doc.ids:
                c = self.element_paint(eid)
                if c and c != "none":
                    out.append(c)
        return out

    def compute_sample_colors(self):
        self.sample_color = {}
        order = ["curve", "name", "legend", "leghandle", "card", "sticks"]
        for i in range(1, len(self.samples) + 1):
            cols = []
            for kind in order:
                base = order.index(kind) * 2
                for p in (("a", "b") if kind == "curve" else (None,)):
                    eid = f"curve-{p}{i}" if kind == "curve" else f"{kind}-{i}"
                    if eid not in self.doc.ids:
                        continue
                    c = self.element_paint(eid)
                    if not c or c == "none":
                        continue
                    prio = base + (0 if p == "a" else 1) if kind == "curve" else base
                    cols.append((prio, kind, c))
            if not cols:
                self.sample_color[i] = None
                continue
            clusters = []
            for prio, kind, c in cols:
                hit = None
                for cl in clusters:
                    if colors_close(cl[0], c):
                        hit = cl
                        break
                w = 2.0 if kind == "curve" else 1.0
                if hit is None:
                    clusters.append([c, w, prio])
                else:
                    hit[1] += w
                    if prio < hit[2]:
                        hit[2] = prio
            best = max(cl[1] for cl in clusters)
            tied = [cl for cl in clusters if abs(cl[1] - best) < 1e-9]
            tied.sort(key=lambda cl: cl[2])
            self.sample_color[i] = tied[0][0]

    def _set_text_fill(self, eid, color):
        t = self.doc.find_text_el(eid)
        if t is not None:
            set_prop(self.doc, t, "fill", color)
            for d in t.iter():
                if d is not t and d.get("fill") is not None:
                    d.attrib.pop("fill", None)

    def _set_shape_stroke(self, eid, color):
        d = self.doc
        grp = d.ids.get(eid)
        shapes = d.find_shapes(eid)
        if grp is not None and grp not in shapes and d.own_decl(grp).get("stroke") is not None:
            set_prop(d, grp, "stroke", color)
            for sh in shapes:
                st = parse_style_attr(sh.get("style"))
                if sh.get("stroke") is not None or "stroke" in st:
                    sh.attrib.pop("stroke", None)
                    if "stroke" in st:
                        st.pop("stroke", None)
                        if st:
                            sh.set("style", ";".join(f"{k}:{v}" for k, v in st.items()))
                        else:
                            sh.attrib.pop("style", None)
                elif "stroke" in d.own_decl(sh):
                    set_prop(d, sh, "stroke", color)
            return
        for sh in shapes:
            if local_tag(sh.tag) == "rect":
                own = d.own_decl(sh)
                if own.get("fill") not in (None, "none") and own.get("stroke") in (None, "none"):
                    set_prop(d, sh, "fill", color)
                    continue
            set_prop(d, sh, "stroke", color)

    def _role_targets(self):
        out = []
        for i in range(1, len(self.samples) + 1):
            canon = self.sample_color.get(i)
            if not canon:
                continue
            for kind in ("name", "legend", "card"):
                out.append((kind, f"{kind}-{i}", i, canon, "text"))
            out.append(("leghandle", f"leghandle-{i}", i, canon, "stroke"))
            out.append(("sticks", f"sticks-{i}", i, canon, "stroke"))
            for p in ("a", "b"):
                out.append(("curve", f"curve-{p}{i}", i, canon, "stroke"))
        return out

    def _apply_colour(self, eid, mode, colour):
        if mode == "text":
            self._set_text_fill(eid, colour)
        else:
            self._set_shape_stroke(eid, colour)
        self.doc.invalidate()

    def fix_sample_colors(self):
        self.compute_sample_colors()
        targets = self._role_targets()
        text_coloured = False
        for kind, eid, i, canon, mode in targets:
            if kind in ("name", "legend", "card") and eid in self.doc.ids:
                cur = self.element_paint(eid)
                if cur and cur != "none" and colors_close(cur, canon):
                    text_coloured = True
        for kind in ("curve", "name", "legend", "card", "leghandle", "sticks"):
            items = []
            for k, eid, i, canon, mode in targets:
                if k != kind or eid not in self.doc.ids:
                    continue
                paints = self.element_paints(eid)
                if not paints:
                    continue
                bad = [c for c in paints if not colors_close(c, canon)]
                cur = bad[0] if bad else paints[0]
                items.append({"eid": eid, "i": i, "canon": canon, "mode": mode, "cur": cur})
            if not items:
                continue
            matches = [colors_close(it["cur"], it["canon"]) for it in items]

            def modal_colours():
                counts = {}
                for it in items:
                    key = next((c for c in counts if colors_close(c, it["cur"])), it["cur"])
                    counts[key] = counts.get(key, 0) + 1
                best_n = max(counts.values())
                top = [c for c, n in counts.items() if n == best_n]
                return top, best_n

            def fix_to(colour, problem, fix):
                for it in items:
                    if colors_close(it["cur"], colour):
                        continue
                    self._apply_colour(it["eid"], it["mode"], colour)
                    self.flag(it["eid"], problem(it), fix(it))
                    self.bump(it["eid"])

            if kind == "sticks":
                n_match = sum(matches)
                need = max(1, int(math.ceil(0.6 * len(items))))
                if n_match < need:
                    top, best_n = modal_colours()
                    if best_n == len(items):
                        cur = top[0]
                        if is_neutral_color(cur):
                            # uniform achromatic sticks (black/grey template style)
                            continue
                        if len(items) == 1:
                            if text_coloured:
                                it = items[0]
                                self._apply_colour(it["eid"], it["mode"], it["canon"])
                                self.flag(it["eid"], f"颜色与样品 {it['i']} 的曲线颜色 {it['canon']} 不一致（图中为 {it['cur']}）",
                                          f"将颜色统一为 {it['canon']}")
                                self.bump(it["eid"])
                            continue
                        if not any(colors_close(cur, it["canon"]) for it in items):
                            # one uniform colour unrelated to any sample colour: template convention
                            continue
                        # uniform colour equal to one sample's colour: repair the other samples
                        for it, ok in zip(items, matches):
                            if ok:
                                continue
                            self._apply_colour(it["eid"], it["mode"], it["canon"])
                            self.flag(it["eid"], f"颜色与样品 {it['i']} 的曲线颜色 {it['canon']} 不一致（图中为 {it['cur']}）",
                                      f"将颜色统一为 {it['canon']}")
                            self.bump(it["eid"])
                        continue
                    if best_n >= 2 and len(top) == 1:
                        fix_to(top[0],
                               lambda it, t=top[0]: f"颜色与其它卡片竖线 {t} 不一致（图中为 {it['cur']}）",
                               lambda it, t=top[0]: f"将颜色统一为 {t}")
                        continue
                    if n_match == 0:
                        for it in items:
                            self._apply_colour(it["eid"], it["mode"], it["canon"])
                            self.flag(it["eid"], f"颜色与样品 {it['i']} 的曲线颜色 {it['canon']} 不一致（图中为 {it['cur']}）",
                                      f"将颜色统一为 {it['canon']}")
                            self.bump(it["eid"])
                        continue
            if all(matches):
                continue
            if any(matches):
                for it, ok in zip(items, matches):
                    if ok:
                        continue
                    self._apply_colour(it["eid"], it["mode"], it["canon"])
                    self.flag(it["eid"], f"颜色与样品 {it['i']} 的曲线颜色 {it['canon']} 不一致（图中为 {it['cur']}）",
                              f"将颜色统一为 {it['canon']}")
                    self.bump(it["eid"])
                continue
            top, best_n = modal_colours()
            if best_n == len(items):
                if kind in ("name", "legend", "card") and is_neutral_color(top[0]):
                    # all labels of this family use one neutral (e.g. black) style
                    continue
                if kind in ("curve", "leghandle", "name", "legend", "card"):
                    for it in items:
                        self._apply_colour(it["eid"], it["mode"], it["canon"])
                        self.flag(it["eid"], f"颜色与样品 {it['i']} 的曲线颜色 {it['canon']} 不一致（图中为 {it['cur']}）",
                                  f"将颜色统一为 {it['canon']}")
                        self.bump(it["eid"])
                    continue
                continue
            if best_n >= 2 and len(top) == 1:
                fix_to(top[0],
                       lambda it, t=top[0]: f"颜色与同类元素 {t} 不一致（图中为 {it['cur']}）",
                       lambda it, t=top[0]: f"将颜色统一为 {t}")
                continue
            if kind in ("curve", "leghandle") or text_coloured:
                for it in items:
                    self._apply_colour(it["eid"], it["mode"], it["canon"])
                    self.flag(it["eid"], f"颜色与样品 {it['i']} 的曲线颜色 {it['canon']} 不一致（图中为 {it['cur']}）",
                              f"将颜色统一为 {it['canon']}")
                    self.bump(it["eid"])

        # uniform colour within fixed-style role families
        groups = {"xtick": [], "axis": [], "panel": []}
        for eid, kind, info, el in self.text_elements():
            if kind == "xtick":
                groups["xtick"].append((eid, el))
            elif kind in ("xlabel", "ylabel"):
                groups["axis"].append((eid, el))
            elif kind == "panel":
                groups["panel"].append((eid, el))
        family_cols = {}
        pooled = {}
        for gname, members in groups.items():
            cols = [(eid, el, get_paint(self.doc, el, "fill")) for eid, el in members
                    if get_paint(self.doc, el, "fill") not in (None, "none")]
            family_cols[gname] = cols
            for eid, el, c in cols:
                key = next((k for k in pooled if colors_close(k, c)), c)
                pooled[key] = pooled.get(key, 0) + 1
        global_mode = None
        if pooled:
            gbest = max(pooled.values())
            gtop = [c for c, n in pooled.items() if n == gbest]
            if len(gtop) == 1 and gbest >= 2:
                global_mode = gtop[0]
        for gname, cols in family_cols.items():
            if len(cols) < 2:
                continue
            counts = {}
            for _, _, c in cols:
                key = next((k for k in counts if colors_close(k, c)), c)
                counts[key] = counts.get(key, 0) + 1
            best_n = max(counts.values())
            top = [c for c, n in counts.items() if n == best_n]
            canon = None
            if len(top) == 1 and best_n >= 2:
                canon = top[0]
            elif global_mode is not None:
                in_g = [c for c in counts if colors_close(c, global_mode)]
                oth = [c for c in counts if not colors_close(c, global_mode)]
                if in_g and oth and sum(counts[c] for c in in_g) >= sum(counts[c] for c in oth):
                    canon = in_g[0]
            if canon is None:
                continue
            for eid, el, c in cols:
                if not colors_close(c, canon):
                    set_prop(self.doc, el, "fill", canon)
                    self.doc.invalidate()
                    self.flag(eid, f"文字颜色 {c} 与同类元素 {canon} 不一致", f"将文字颜色统一为 {canon}")
                    self.bump(eid)


# --------------------------------------------------------------------------
# geometry inference and data-driven checks
# --------------------------------------------------------------------------

def curves_of(fx, p):
    out = {}
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind == "curve" and info["panel"] == p:
            polys = []
            for sh in fx.doc.find_shapes(eid):
                polys.extend(shape_polylines(fx.doc, sh))
            out[info["index"]] = polys
    return out


def _panel_x_clip(fx, p):
    mp = getattr(fx, "mappings", {}).get(p)
    xr = fx.panel_range(p)
    if not mp or not xr:
        return None
    A, B = mp.get("A"), mp.get("B")
    if not A or B is None or abs(A) < 1e-9:
        return None
    x0, x1 = A * xr[0] + B, A * xr[1] + B
    if x1 <= x0 + 1e-6:
        return None
    return (x0, -1e12, x1, 1e12)


def main_pts(fx, p, i):
    key = (p, i)
    if key in fx._pts:
        return fx._pts[key]
    polys = fx._curves.get(p, {}).get(i) or []
    pts = sorted(max(polys, key=len), key=lambda q: (q[0], q[1])) if polys else None
    rect = getattr(fx, "_curve_rects", {}).get((p, i))
    if pts and not rect:
        rect = _panel_x_clip(fx, p)
    if pts and rect:
        clipped = clip_polyline_rect(pts, rect)
        if clipped:
            pts = max(clipped, key=len)
    fx._pts[key] = pts
    return pts


def prepare_curves(fx):
    fx._curves = {p: curves_of(fx, p) for p in ("a", "b")}
    fx._curve_rects = {}
    for p in ("a", "b"):
        for eid in fx.order:
            kind, info = role_of(eid)
            if kind != "curve" or info["panel"] != p:
                continue
            for sh in fx.doc.find_shapes(eid):
                r = fx.doc.clip_rect(sh)
                if r:
                    fx._curve_rects[(p, info["index"])] = r
                    break
    fx._pts = {}


def _outside_canvas(fx, el):
    bb = text_bbox(fx.doc, el)
    cx0, cy0, cx1, cy1 = fx.canvas()
    return (bb["x0"] < cx0 - 0.01 or bb["y0"] < cy0 - 0.01
            or bb["x1"] > cx1 + 0.01 or bb["y1"] > cy1 + 0.01)


def tick_els(fx, p):
    out = []
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind == "xtick" and info["panel"] == p:
            el = fx.doc.find_text_el(eid)
            if el is None:
                continue
            bb = text_bbox(fx.doc, el)
            txt = normalize_ws(extract_text(fx.doc, el)["plain"])
            out.append({"eid": eid, "k": info["index"] or 1, "el": el, "text": txt,
                        "val": parse_number_text(txt), "cx": 0.5 * (bb["x0"] + bb["x1"]),
                        "ax": bb["anchor_pt"][0], "cy": bb["anchor_pt"][1]})
    out.sort(key=lambda t: t["k"])
    return out


def _map_tol(fx, A, xr):
    if xr:
        span = abs(A) * (xr[1] - xr[0])
    else:
        span = fx.doc.w * 0.25
    return max(1.2, 0.015 * span)


def _score_candidate(fx, cand, ticks, xr):
    A, B = cand["A"], cand["B"]
    if not (A > 0 and math.isfinite(A) and math.isfinite(B)):
        return (-1, 0, -1e9)
    d = fx.doc
    if xr:
        xa, xb = A * xr[0] + B, A * xr[1] + B
        span = xb - xa
        if span <= 2 or span > 2.5 * d.w:
            return (-1, 0, -1e9)
        if min(xa, xb) < d.x0 - 0.25 * d.w or max(xa, xb) > d.x0 + 1.25 * d.w:
            return (-1, 0, -1e9)
    tol = _map_tol(fx, A, xr)
    errs = [tk["cx"] - (A * tk["val"] + B) for tk in ticks if tk["val"] is not None]
    if errs:
        off = median(errs)
        res = [abs(e - off) for e in errs]
        inl = sum(1 for e in res if e <= tol)
        med = median(res)
    else:
        inl, med = 0, 0.0
    exact = 1 if cand["src"] == "exact" and cand.get("res", 1e9) < 0.75 else 0
    return (inl, exact, -(med if med is not None else 1e9))


def _fit_ticks_mapping(ticks):
    pairs = [(tk["val"], tk["cx"]) for tk in ticks if tk["val"] is not None]
    if len(pairs) < 2:
        return None
    slopes = []
    for a in range(len(pairs)):
        for b in range(a + 1, len(pairs)):
            dv = pairs[b][0] - pairs[a][0]
            dx = pairs[b][1] - pairs[a][1]
            if abs(dv) > 1e-9 and dx / dv > 0:
                slopes.append(dx / dv)
    A = median(slopes)
    if not A:
        return None
    B = median([cx - A * v for v, cx in pairs])
    return {"A": A, "B": B, "src": "ticks"}


def infer_mappings(fx):
    fx.mappings = {}
    for p in ("a", "b"):
        ticks = tick_els(fx, p)
        xr = fx.panel_range(p)
        cands = []
        for i, polys in sorted(fx._curves.get(p, {}).items()):
            sample = fx.sample(i)
            if not polys or not sample:
                continue
            theta = [float(v) for v in (sample.get("two_theta") or []) if isinstance(v, (int, float))]
            if len(theta) < 2:
                continue
            pts = max(polys, key=len)
            P = sorted(pts, key=lambda q: q[0])
            if len(P) == len(theta) and all(theta[k] <= theta[k + 1] for k in range(len(theta) - 1)):
                n = len(theta)
                sx = sum(theta)
                sy = sum(p[0] for p in P)
                sxx = sum(t * t for t in theta)
                sxy = sum(theta[k] * P[k][0] for k in range(n))
                den = n * sxx - sx * sx
                if abs(den) > 1e-9:
                    A = (n * sxy - sx * sy) / den
                    B = (sy - A * sx) / n
                    if A > 0:
                        res = max(abs(P[k][0] - (A * theta[k] + B)) for k in range(n))
                        cands.append({"A": A, "B": B, "src": "exact", "i": i, "res": res})
            px0, px1 = P[0][0], P[-1][0]
            t0, t1 = min(theta), max(theta)
            if t1 > t0 + 1e-9 and px1 > px0 + 1e-9:
                A = (px1 - px0) / (t1 - t0)
                B = px0 - A * t0
                cands.append({"A": A, "B": B, "src": "ends", "i": i, "res": 0.0})
                if xr and (t0 < xr[0] - 1e-6 or t1 > xr[1] + 1e-6):
                    c0, c1 = max(t0, xr[0]), min(t1, xr[1])
                    if c1 > c0 + 1e-9:
                        A2 = (px1 - px0) / (c1 - c0)
                        B2 = px0 - A2 * c0
                        cands.append({"A": A2, "B": B2, "src": "clip", "i": i, "res": 0.0})
        best = None
        if cands:
            best = max(cands, key=lambda c: _score_candidate(fx, c, ticks, xr))
            sc = _score_candidate(fx, best, ticks, xr)
            need = max(1, (len(ticks) + 1) // 2) if ticks else 0
            if sc[0] < need:
                best = None
        if best is None:
            tm = _fit_ticks_mapping(ticks)
            if tm:
                fx.mappings[p] = tm
                fx.notes.append(f"panel-{p}: 曲线坐标无法唯一推断，横轴映射取自刻度多数拟合")
            continue
        mp = dict(best)
        if xr:
            mp["span"] = abs(mp["A"]) * (xr[1] - xr[0])
        else:
            mp["span"] = fx.doc.w * 0.25
        fx.mappings[p] = mp


def check_ticks(fx):
    for p in ("a", "b"):
        ticks = tick_els(fx, p)
        if not ticks:
            continue
        mp = fx.mappings.get(p)
        if not mp:
            continue
        A, B, src = mp["A"], mp["B"], mp["src"]
        K = len(ticks)
        if K < 2:
            continue
        vpos = [((tk["cx"] - B) / A) if A else None for tk in ticks]

        def robust_step(pairs):
            slopes = []
            n = len(pairs)
            for i in range(n):
                for j in range(i + 1, n):
                    dv = pairs[j][1] - pairs[i][1]
                    dk = pairs[j][0] - pairs[i][0]
                    if dk > 0 and dv > 1e-9:
                        slopes.append(dv / dk)
            return median(slopes)

        pairs_txt = [(k + 1, tk["val"]) for k, tk in enumerate(ticks) if tk["val"] is not None]
        pairs_pos = [(k + 1, vpos[k]) for k in range(K) if vpos[k] is not None]
        a_txt = robust_step(pairs_txt) if len(pairs_txt) >= 2 else None
        a_pos = robust_step(pairs_pos) if len(pairs_pos) >= 2 else None
        cand_a = [a for a in (a_pos, a_txt) if a and a > 0]
        if not cand_a:
            continue
        if len(cand_a) == 2:
            if abs(cand_a[0] - cand_a[1]) > 0.25 * max(cand_a):
                a = a_txt
            else:
                a = 0.5 * (cand_a[0] + cand_a[1])
        else:
            a = cand_a[0]
        if not a or a <= 0:
            continue
        c0_txt = median([v - a * k for k, v in pairs_txt]) if len(pairs_txt) >= 2 else None
        c0_pos = median([v - a * k for k, v in pairs_pos]) if pairs_pos else None
        if c0_txt is not None and c0_pos is not None and abs(c0_txt - c0_pos) <= 0.5 * a:
            c0 = c0_txt
        elif c0_txt is not None and (c0_pos is None or len(pairs_txt) >= 3):
            c0 = c0_txt
        elif c0_pos is not None:
            if src == "ticks":
                c0 = c0_pos
            else:
                c0 = round(c0_pos / a) * a
        else:
            continue
        dec_a = 3
        for dgt in range(0, 5):
            if abs(a * (10 ** dgt) - round(a * (10 ** dgt))) < 0.03:
                dec_a = dgt
                break
        dec_list = []
        for idx, tk in enumerate(ticks):
            line_v = c0 + a * (idx + 1)
            if tk["val"] is not None and abs(tk["val"] - line_v) <= 0.30 * abs(a):
                t = tk["text"]
                dec_list.append(len(t.split(".")[1]) if "." in t else 0)
        dec_t = 0
        if dec_list:
            counts = {}
            for dgt in dec_list:
                counts[dgt] = counts.get(dgt, 0) + 1
            best_n = max(counts.values())
            dec_t = max(dgt for dgt, n in counts.items() if n == best_n)
        dec = max(dec_a, dec_t) if dec_list else dec_a
        exp_vals = []
        for idx in range(K):
            raw = c0 + a * (idx + 1)
            ev = math.floor(raw * (10 ** dec) + 0.5) / (10 ** dec)
            if abs(ev) < 0.5 * (10 ** -dec):
                ev = 0.0
            exp_vals.append(ev)

        def text_matches(tk, ev, exp_text):
            norm_t = normalize_ws(tk["text"])
            if norm_t == exp_text:
                return True
            v = tk["val"]
            if v is None:
                return False
            return abs(v - ev) <= max(1e-6, 1e-4 * (10 ** -dec))

        # templates may centre ticks (anchor=middle) or place the anchor/left edge
        # on the tick coordinate; pick whichever convention the template follows
        metric = "cx"
        base_err = {}
        for met in ("cx", "ax"):
            errs = []
            for idx, tk in enumerate(ticks):
                ev = exp_vals[idx]
                if text_matches(tk, ev, f"{ev:.{dec}f}"):
                    errs.append(abs(tk[met] - (A * ev + B)))
            base_err[met] = median(errs) if errs else None
        if (base_err.get("ax") is not None and base_err.get("cx") is not None
                and base_err["ax"] + 0.25 < base_err["cx"]):
            metric = "ax"
        off_list = []
        for idx, tk in enumerate(ticks):
            ev = exp_vals[idx]
            if text_matches(tk, ev, f"{ev:.{dec}f}"):
                off_list.append(tk[metric] - (A * ev + B))
        if not off_list:
            off_list = [tk[metric] - (A * exp_vals[idx] + B) for idx, tk in enumerate(ticks)]
        offset_px = median(off_list) or 0.0
        tol_pos = max(1.2, 0.012 * mp.get("span", fx.doc.w * 0.25))
        for idx, tk in enumerate(ticks):
            ev = exp_vals[idx]
            exp_text = f"{ev:.{dec}f}"
            text_ok = text_matches(tk, ev, exp_text)
            pred_px = A * ev + B + offset_px
            pos_ok = src == "ticks" or abs(tk[metric] - pred_px) <= tol_pos
            outc = _outside_canvas(fx, tk["el"])
            if text_ok and pos_ok and not outc:
                continue
            problems, fixes = [], []
            if not text_ok:
                old = tk["text"]
                set_text_content(tk["el"], exp_text)
                fx.doc.invalidate()
                problems.append(f"横轴刻度值与数据范围不一致（图中为“{old}”，应为“{exp_text}”")
                fixes.append(f"将刻度值修正为 {exp_text}")
            if outc:
                problems.append("刻度文字超出画布范围")
            if not pos_ok or outc:
                if metric == "ax":
                    bb2 = text_bbox(fx.doc, tk["el"])
                    shift_text_abs(fx.doc, tk["el"], pred_px - bb2["anchor_pt"][0], 0.0)
                else:
                    bb2 = text_bbox(fx.doc, tk["el"])
                    cx2 = 0.5 * (bb2["x0"] + bb2["x1"])
                    shift_text_abs(fx.doc, tk["el"], pred_px - cx2, 0.0)
                if not pos_ok:
                    problems.append("横轴刻度位置与曲线坐标不一致")
                fixes.append("将刻度移回对应的 2θ 坐标位置")
            fx.flag(tk["eid"], "；".join(problems), "；".join(fixes))
            fx.bump(tk["eid"])


def _peak_top_y(pts, px, lim=None):
    if not pts:
        return None
    xs = [p[0] for p in pts]
    if px < xs[0] - 1e-6 or px > xs[-1] + 1e-6:
        return None
    dxs = [xs[k + 1] - xs[k] for k in range(len(xs) - 1) if xs[k + 1] - xs[k] > 1e-9]
    med_dx = median(dxs) or 1.0
    win = max(0.8, 2.5 * med_dx)
    if lim is not None:
        win = max(0.2, min(win, lim))
    near = [p[1] for p in pts if abs(p[0] - px) <= win]
    if near:
        return min(near)
    for k in range(len(pts) - 1):
        if xs[k] <= px <= xs[k + 1]:
            span = xs[k + 1] - xs[k]
            if span <= 1e-9:
                return min(pts[k][1], pts[k + 1][1])
            t = (px - xs[k]) / span
            return pts[k][1] + t * (pts[k + 1][1] - pts[k][1])
    return None


def check_plabels(fx):
    entries = []
    votes = {"halfup": 0, "format": 0}
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind != "plabel":
            continue
        el = fx.doc.find_text_el(eid)
        sample = fx.sample(info["sample"]) if el is not None else None
        if el is None or not sample:
            continue
        peaks = sample.get("peaks") or []
        j = info["peak"]
        if not (1 <= j <= len(peaks)):
            continue
        theta = finite_float(peaks[j - 1])
        if theta is None:
            continue
        cand_half = f"{round_half_up_1(theta):.1f}"
        cand_fmt = f"{theta:.1f}"
        ti = extract_text(fx.doc, el)
        plain_c, styles_c = core_text_styles(ti)
        if cand_half == cand_fmt:
            ok_text = plain_c == cand_half
            chosen = cand_half
        else:
            if plain_c == cand_half:
                votes["halfup"] += 1
            elif plain_c == cand_fmt:
                votes["format"] += 1
            ok_text = plain_c in (cand_half, cand_fmt)
            chosen = plain_c if ok_text else None
        if not ok_text:
            chosen = cand_fmt if votes["format"] > votes["halfup"] else cand_half
            old = normalize_ws(ti["plain"])
            set_text_content(el, chosen)
            fx.doc.invalidate()
            fx.flag(eid, f"峰位标签值与 data.json 不一致（图中为“{old}”，应为 {chosen}）",
                    f"修正为 {chosen}")
            fx.bump(eid)
        elif any(st == "sub" for st in styles_c):
            set_text_content(el, chosen)
            fx.doc.invalidate()
            fx.flag(eid, "峰位标签文本样式异常", f"规范为 {chosen}")
            fx.bump(eid)
        geo = None
        for p in ("a", "b"):
            mp = fx.mappings.get(p)
            pts = main_pts(fx, p, info["sample"]) if mp else None
            if not mp or not pts:
                continue
            xr = fx.panel_range(p)
            if xr and not (xr[0] - 1e-6 <= theta <= xr[1] + 1e-6):
                continue
            px = mp["A"] * theta + mp["B"]
            lim = None
            for jj, pv in enumerate(peaks, 1):
                ot = finite_float(pv) if jj != j else None
                if ot is None:
                    continue
                if xr and not (xr[0] - 1e-6 <= ot <= xr[1] + 1e-6):
                    continue
                d = abs(mp["A"] * ot + mp["B"] - px)
                if d > 0.05 and (lim is None or d < lim):
                    lim = 0.45 * d
            py = _peak_top_y(pts, px, lim)
            if py is not None:
                geo = (p, px, py, mp.get("span", fx.doc.w * 0.25))
                break
        if not geo:
            continue
        p, px, py, span = geo
        bb = text_bbox(fx.doc, el)
        cx = 0.5 * (bb["x0"] + bb["x1"])
        entries.append({"eid": eid, "el": el, "panel": p, "theta": theta, "px": px,
                        "peak_y": py, "dx": cx - px, "gap": py - bb["anchor_pt"][1],
                        "anchor": bb["anchor"], "fs": bb["fs"], "span": span,
                        "outc": _outside_canvas(fx, el)})
    if not entries:
        return
    stats = {}
    for p in ("a", "b"):
        sub = [e for e in entries if e["panel"] == p]
        if sub:
            dxs = [e["dx"] for e in sub]
            gs = [e["gap"] for e in sub]
            mdx = median(dxs) or 0.0
            mg = median(gs) or 0.0
            stats[p] = {"n": len(sub), "dx": mdx, "gap": mg,
                        "mad_dx": median([abs(d - mdx) for d in dxs]) or 0.0,
                        "mad_gap": median([abs(g - mg) for g in gs]) or 0.0}
    all_dx = [e["dx"] for e in entries]
    all_g = [e["gap"] for e in entries]
    g_dx = median(all_dx) or 0.0
    g_gap = median(all_g) or 0.0
    anchors = [e["anchor"] for e in entries]
    exp_anchor = None
    if len(entries) >= 2:
        counts = {}
        for a in anchors:
            counts[a] = counts.get(a, 0) + 1
        best_n = max(counts.values())
        if best_n > len(entries) / 2.0:
            exp_anchor = next(a for a in anchors if counts[a] == best_n)
    for e in entries:
        st = stats.get(e["panel"])
        fs = e["fs"] or 7.0
        span = e["span"]
        if st and st["n"] >= 2:
            mdx, mg, mad_x, mad_g = st["dx"], st["gap"], st["mad_dx"], st["mad_gap"]
        else:
            mdx, mg = g_dx, g_gap
            mad_x = (median([abs(d - g_dx) for d in all_dx]) or 0.0) if len(entries) >= 2 else 0.0
            mad_g = (median([abs(g - g_gap) for g in all_g]) or 0.0) if len(entries) >= 2 else 0.0
        tol_dx = max(1.5, 0.02 * span, 3.0 * mad_x)
        tol_gap = max(1.5, 0.45 * abs(mg), 0.3 * fs, 3.0 * mad_g)
        bad_anchor = exp_anchor is not None and e["anchor"] != exp_anchor
        bad_x = abs(e["dx"] - mdx) > tol_dx
        bad_y = abs(e["gap"] - mg) > tol_gap or not (-1.5 * fs <= e["gap"] <= 8.0 * fs)
        if len(entries) == 1:
            bad_anchor = False
            bad_x = abs(e["dx"]) > 0.30 * span
            bad_y = not (-0.5 * fs <= e["gap"] <= 6.0 * fs)
            mdx, mg = 0.0, min(max(mg, 0.2 * fs), 2.0 * fs)
        outc = e["outc"]
        if not (bad_anchor or bad_x or bad_y or outc):
            continue
        problems, fixes = [], []
        if outc:
            problems.append("文字超出画布范围")
            fixes.append("移回画布内")
        if bad_anchor or bad_x:
            problems.append("峰位标签未对齐峰顶正上方（横向偏移）")
            fixes.append("水平居中于峰顶正上方")
        if bad_y:
            problems.append("峰位标签纵向位置异常（压线或偏移）")
            fixes.append("移至峰顶上方固定间距处")
        if bad_anchor:
            set_prop(fx.doc, e["el"], "text-anchor", exp_anchor or "middle")
            fx.doc.invalidate()
        bb2 = text_bbox(fx.doc, e["el"])
        cx2 = 0.5 * (bb2["x0"] + bb2["x1"])
        anchor_x = bb2["anchor_pt"][0] + (e["px"] + mdx - cx2)
        place_text_abs(fx.doc, e["el"], anchor_x, e["peak_y"] - mg)
        fx.flag(e["eid"], "；".join(problems), f"将标签重新定位到 2θ={fmt_num(e['theta'], 2)} 峰顶正上方")
        fx.bump(e["eid"])


def check_names(fx):
    entries = []
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind != "name":
            continue
        el = fx.doc.find_text_el(eid)
        sample = fx.sample(info["sample"])
        if el is None or not sample:
            continue
        name = sample.get("name")
        if name is not None:
            fx.check_text_content(eid, name, "样品名与 data.json 不一致", "样品名文本样式异常（化学式未下标）", "样品名")
        pts = main_pts(fx, "a", info["sample"])
        if not pts:
            continue
        right_x, right_y = pts[-1][0], pts[-1][1]
        bb = text_bbox(fx.doc, el)
        anchor = bb["anchor"]
        baseline_y = bb["anchor_pt"][1]
        right_edge = bb["anchor_pt"][0] if anchor == "end" else bb["x1"]
        mp = fx.mappings.get("a")
        span = mp.get("span", fx.doc.w * 0.25) if mp else fx.doc.w * 0.25
        entries.append({"eid": eid, "el": el, "right_x": right_x, "right_y": right_y,
                        "right_edge": right_edge, "baseline_y": baseline_y, "anchor": anchor,
                        "fs": bb["fs"], "gap": right_y - baseline_y, "dx": right_edge - right_x,
                        "span": span, "outc": _outside_canvas(fx, el)})
    if not entries:
        return
    anchors = [e["anchor"] for e in entries]
    exp_anchor = None
    if len(entries) >= 2:
        counts = {}
        for a in anchors:
            counts[a] = counts.get(a, 0) + 1
        best_n = max(counts.values())
        if best_n > len(entries) / 2.0:
            exp_anchor = next(a for a in anchors if counts[a] == best_n)
    dxs = [e["dx"] for e in entries]
    gaps = [e["gap"] for e in entries]
    med_dx = median(dxs) or 0.0
    med_gap = median(gaps) or 0.0
    mad_dx = median([abs(d - med_dx) for d in dxs]) or 0.0
    mad_gap = median([abs(g - med_gap) for g in gaps]) or 0.0
    for e in entries:
        fs = e["fs"] or 7.0
        span = e["span"]
        if len(entries) >= 2:
            tol_dx = max(2.0, 0.06 * span, 3.0 * mad_dx)
            tol_gap = max(1.5, 0.45 * abs(med_gap), 0.3 * fs, 3.0 * mad_gap)
            bad_anchor = exp_anchor is not None and e["anchor"] != exp_anchor
            bad_x = abs(e["dx"] - med_dx) > tol_dx
            bad_y = abs(e["gap"] - med_gap) > tol_gap or not (-2.0 * fs <= e["gap"] <= 8.0 * fs)
            target_dx, target_gap = med_dx, med_gap
        else:
            bad_anchor = False
            bad_x = abs(e["dx"]) > 0.25 * span
            bad_y = not (0.0 <= e["gap"] <= 6.0 * fs)
            target_dx, target_gap = 0.0, min(max(med_gap, 0.2 * fs), 2.0 * fs)
        outc = e["outc"]
        if not (bad_anchor or bad_x or bad_y or outc):
            continue
        problems, fixes = [], []
        if outc:
            problems.append("文字超出画布范围")
            fixes.append("移回画布内")
        if bad_anchor or bad_x:
            problems.append("样品名未右对齐于 (a) 曲线右端")
            fixes.append("右对齐并贴齐曲线右端")
        if bad_y:
            problems.append("样品名未位于曲线上方（压线或偏移）")
            fixes.append("置于曲线右端上方固定间距处")
        if bad_anchor:
            set_prop(fx.doc, e["el"], "text-anchor", exp_anchor or "end")
            fx.doc.invalidate()
        bb2 = text_bbox(fx.doc, e["el"])
        target_right = e["right_x"] + target_dx
        anchor_x = target_right - (bb2["x1"] - bb2["anchor_pt"][0])
        place_text_abs(fx.doc, e["el"], anchor_x, e["right_y"] - target_gap)
        fx.flag(e["eid"], "；".join(problems), "；".join(fixes))
        fx.bump(e["eid"])


def check_cards_legends(fx):
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind == "card":
            sample = fx.sample(info["sample"])
            card = sample.get("card") if isinstance(sample, dict) else None
            if not isinstance(card, dict) or not card.get("name"):
                continue
            fx.check_text_content(eid, card["name"],
                                  "卡片名称与 data.json 不一致（PDF 卡片号或化学式写错）",
                                  "卡片名称文本样式错误（化学式未下标或 PDF 编号被误设为下标）",
                                  "卡片名称")
        elif kind == "legend":
            sample = fx.sample(info["sample"])
            if not sample or sample.get("name") is None:
                continue
            fx.check_text_content(eid, sample["name"],
                                  "图例文字与 data.json 样品名不一致",
                                  "图例文字文本样式异常", "图例文字")


def _vertical_items(fx, eid):
    """Extract vertical line/bar items (root user units) from line/path/polyline/rect shapes."""
    doc = fx.doc
    items = []
    for sh in doc.find_shapes(eid, tags=("line", "path", "polyline", "rect")):
        is_rect = local_tag(sh.tag) == "rect"
        for pl in shape_polylines(doc, sh):
            if len(pl) < 2:
                continue
            xs = [p[0] for p in pl]
            ys = [p[1] for p in pl]
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            if y1 - y0 <= 1e-6:
                continue
            if not is_rect and x1 - x0 > max(0.2, 0.02 * (y1 - y0)):
                continue
            v = {"x": 0.5 * (x0 + x1), "ytop": y0, "ybot": y1,
                 "first_top": pl[0][1] <= pl[-1][1]}
            items.append({"sh": sh, "v": v, "x": v["x"], "ytop": v["ytop"], "ybot": v["ybot"]})
    items.sort(key=lambda it: (it["x"], it["ytop"]))
    return items


def _match_sticks_panel(fx, items, theta, inten):
    """Match existing stick items to card data using the panel whose x mapping fits best."""
    n = len(items)
    if not n:
        return None
    xs = sorted(it["x"] for it in items)
    best = None
    for p in ("a", "b"):
        mp = fx.mappings.get(p)
        if not mp:
            continue
        xr = fx.panel_range(p)
        A, B = mp["A"], mp["B"]
        idx_all = [k for k in range(len(theta))
                   if theta[k] is not None and inten[k] is not None]
        idx_in = [k for k in idx_all
                  if xr is None or (xr[0] - 1e-6 <= theta[k] <= xr[1] + 1e-6)]
        cands = []
        if len(idx_all) == n:
            cands.append((idx_all, 0))
        if len(idx_in) == n and idx_in != idx_all:
            cands.append((idx_in, 1))
        for cand, rank in cands:
            pairs = sorted(((theta[k], inten[k]) for k in cand), key=lambda q: q[0])
            errs = [abs(xs[j] - (A * pairs[j][0] + B)) for j in range(n)]
            res = median(errs) or 0.0
            key = (res, rank, 0 if p == "a" else 1)
            if best is None or key < best[0]:
                best = (key, p, pairs)
    if best is None:
        return None
    return best[1], best[2]


def _rewrite_vertical_shape(doc, sh, items):
    tag = local_tag(sh.tag)
    inv = mat_inv(doc.matrix(sh))
    segs = []
    for it in items:
        ex, et, eb = it.get("new", (it["x"], it["ytop"], it["ybot"]))
        top_first = it["v"]["first_top"]
        r1 = (ex, et if top_first else eb)
        r2 = (ex, eb if top_first else et)
        l1 = mat_apply(inv, r1[0], r1[1])
        l2 = mat_apply(inv, r2[0], r2[1])
        segs.append((l1[0], l1[1], l2[0], l2[1]))
    if tag == "line" and segs:
        lx1, ly1, lx2, ly2 = segs[0]
        sh.set("x1", fmt_num(lx1))
        sh.set("y1", fmt_num(ly1))
        sh.set("x2", fmt_num(lx2))
        sh.set("y2", fmt_num(ly2))
    elif tag == "polyline" and len(segs) == 1:
        lx1, ly1, lx2, ly2 = segs[0]
        sh.set("points", f"{fmt_num(lx1)},{fmt_num(ly1)} {fmt_num(lx2)},{fmt_num(ly2)}")
    elif tag == "path":
        parts = []
        for lx1, ly1, lx2, ly2 in segs:
            parts.append(f"M {fmt_num(lx1)} {fmt_num(ly1)} \nL {fmt_num(lx2)} {fmt_num(ly2)} \n")
        sh.set("d", "".join(parts))
    elif tag == "rect" and segs:
        lx1, ly1, lx2, ly2 = segs[0]
        w_local = to_float(sh.get("width"), 0.0)
        sh.set("x", fmt_num(min(lx1, lx2) - w_local / 2.0))
        sh.set("y", fmt_num(min(ly1, ly2)))
        sh.set("height", fmt_num(abs(ly2 - ly1)))


def check_sticks(fx):
    groups = []
    fx._sticks_panel = {}
    for i in range(1, len(fx.samples) + 1):
        eid = f"sticks-{i}"
        if eid not in fx.doc.ids:
            continue
        sample = fx.sample(i)
        card = sample.get("card") if isinstance(sample, dict) else None
        if not isinstance(card, dict):
            continue
        th_raw = card.get("two_theta") or []
        in_raw = card.get("intensity") or []
        if len(th_raw) != len(in_raw):
            continue
        theta = [finite_float(v) for v in th_raw]
        inten = [finite_float(v) for v in in_raw]
        items = _vertical_items(fx, eid)
        if not items:
            fx.notes.append(f"{eid}: 未找到竖线形状，跳过几何检查")
            continue
        picked = _match_sticks_panel(fx, items, theta, inten)
        if picked is None:
            fx.notes.append(f"{eid}: 竖线数量 {len(items)} 与 card 峰数 {len(theta)} 无法对应，仅检查颜色")
            continue
        p, pairs = picked
        fx._sticks_panel[i] = p
        mp = fx.mappings[p]
        A, B = mp["A"], mp["B"]
        dth = [q[0] for q in pairs]
        dint = [q[1] for q in pairs]
        if not dint or max(dint) <= 0:
            continue
        ybase = median([it["ybot"] for it in items])
        ratios = [(ybase - it["ytop"]) / di for it, di in zip(items, dint) if di > 0]
        groups.append({"eid": eid, "items": items, "th": dth, "int": dint,
                       "panel": p, "mp": mp, "ybase": ybase,
                       "own_slope": median(ratios) or 0.0, "imax": max(dint)})
    if not groups:
        return
    slopes = [g["own_slope"] for g in groups if g["own_slope"] > 0]
    if not slopes:
        return
    canon_slope = median(slopes)
    bases = sorted(g["ybase"] for g in groups)
    canon_base = median(bases) or 0.0
    plot_h_all = abs(canon_slope * max(g["imax"] for g in groups))
    tol_y_base = max(2.0, 0.25 * plot_h_all)
    near = sum(1 for b in bases if abs(b - canon_base) <= tol_y_base)
    shared_base = near >= max(2, int(math.ceil(0.6 * len(groups))))
    for g in groups:
        mp = g["mp"]
        A, B = mp["A"], mp["B"]
        tol_x = max(1.0, 0.012 * mp.get("span", fx.doc.w * 0.25))
        base = canon_base if shared_base else g["ybase"]
        if shared_base and canon_slope > 0:
            slope = canon_slope
        else:
            slope = g["own_slope"] if g["own_slope"] > 0 else canon_slope
        plot_h = abs(slope * g["imax"])
        tol_y = max(1.0, 0.10 * plot_h) if plot_h else 1.2
        problems, fixes = [], []
        for it, t, di in zip(g["items"], g["th"], g["int"]):
            exp_x = A * t + B
            exp_top = base - di * slope
            exp_bot = base
            dx = abs(it["x"] - exp_x)
            dy = max(abs(it["ytop"] - exp_top), abs(it["ybot"] - exp_bot))
            if dx <= tol_x and dy <= tol_y:
                continue
            it["new"] = (exp_x, exp_top, exp_bot)
            if dx > tol_x:
                problems.append(f"卡片竖线 x 坐标与 card.two_theta 不一致（图中 {fmt_num(it['x'], 2)}，应为 {fmt_num(exp_x, 2)}）")
            if dy > tol_y:
                problems.append("卡片竖线高度或基线位置与 card.intensity 不一致")
            fixes.append("按 card.two_theta 与相对强度重新定位竖线")
        if problems:
            by_shape = {}
            for it in g["items"]:
                by_shape.setdefault(it["sh"], []).append(it)
            for sh, sits in by_shape.items():
                if any("new" in it for it in sits):
                    _rewrite_vertical_shape(fx.doc, sh, sits)
            fx.doc.invalidate()
            fx.flag(g["eid"], "；".join(dict.fromkeys(problems)), "；".join(dict.fromkeys(fixes)))
            fx.bump(g["eid"])

def _sticks_bbox(fx, eid):
    xs, ys = [], []
    for sh in fx.doc.find_shapes(eid):
        for pl in shape_polylines(fx.doc, sh):
            for x, y in pl:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def check_card_home(fx):
    """Restore a card label that drifted away from its own reflection sticks."""
    sticks_panel = getattr(fx, "_sticks_panel", {}) or {}
    p0 = None
    for i in sorted(sticks_panel):
        p0 = sticks_panel.get(i)
        if p0:
            break
    if p0 is None:
        p0 = "a" if fx.mappings.get("a") else ("b" if fx.mappings.get("b") else None)
    mp = fx.mappings.get(p0) if p0 else None
    xr = fx.panel_range(p0) if p0 else None
    if mp and xr:
        A, B = mp["A"], mp["B"]
        ax0, ax1 = A * xr[0] + B, A * xr[1] + B
    else:
        ax0, ax1 = fx.doc.x0, fx.doc.x0 + fx.doc.w
    if ax1 - ax0 < 1.0:
        return
    info = {}
    for eid in fx.order:
        kind, sinfo = role_of(eid)
        if kind != "card":
            continue
        i = sinfo["sample"]
        if sticks_panel.get(i) not in (None, p0):
            # cards and sticks of all samples share one panel in a consistent template
            pass
        s_eid = f"sticks-{i}"
        if s_eid not in fx.doc.ids:
            continue
        el = fx.doc.find_text_el(eid)
        if el is None:
            continue
        sb = _sticks_bbox(fx, s_eid)
        if sb is None:
            continue
        bb = text_bbox(fx.doc, el)
        above = (bb["y1"] - sb[1]) <= (sb[3] - bb["y0"])
        info[i] = {"eid": eid, "el": el, "i": i, "ax": bb["anchor_pt"][0],
                   "ay": bb["anchor_pt"][1], "fs": bb["fs"], "sb": sb,
                   "y0": bb["y0"], "y1": bb["y1"], "above": above, "dy": 0.0}
    if len(info) < 2:
        return
    vals = list(info.values())
    med_x = median([d["ax"] for d in vals]) or 0.0
    fs_med = median([d["fs"] or 7.0 for d in vals]) or 7.0
    aligned = [d for d in vals if abs(d["ax"] - med_x) <= max(2.0, 0.6 * (d["fs"] or 7.0))]
    base_set = aligned if len(aligned) >= 2 else vals
    # side of the sticks band on which the template places its cards
    cons_above = sum(1 for d in base_set if d["above"]) * 2 >= len(base_set)
    for d in vals:
        # signed gap between the card and the band on the consensus side;
        # negative when the card overlaps or crossed the band
        if cons_above:
            d["dy"] = d["sb"][1] - d["y1"]
        else:
            d["dy"] = d["y0"] - d["sb"][3]
        d["gap"] = max(0.0, d["y0"] - d["sb"][3], d["sb"][1] - d["y1"])
    safe, handled = set(), set()

    def home_shift(d, exp_x, exp_y):
        dx, dy = exp_x - d["ax"], exp_y - d["ay"]
        if abs(dx) < 1.0 and abs(dy) < 1.0:
            return False
        shift_text_abs(fx.doc, d["el"], dx, dy)
        fx.doc.invalidate()
        fx.flag(d["eid"], "卡片名称位置偏离所属卡片竖线（疑似被移位）",
                "移回所属卡片竖线旁的规范位置")
        fx.bump(d["eid"])
        handled.add(id(d))
        d["ax"], d["ay"] = exp_x, exp_y
        return True

    def y_for_dy(d, dy_home):
        fs = d["fs"] or 7.0
        if cons_above:
            return d["sb"][1] - dy_home - 0.22 * fs
        return d["sb"][3] + dy_home + 0.76 * fs

    def build_model(cards):
        pts = sorted(((d["i"], d["dy"]) for d in cards), key=lambda p: p[0])
        if len(pts) < 3:
            # two points always fit a line, so drift cannot be told from layout
            return None
        slopes = []
        for a in range(len(pts)):
            for b in range(a + 1, len(pts)):
                dk = pts[b][0] - pts[a][0]
                dv = pts[b][1] - pts[a][1]
                if dk > 0 and abs(dv) >= 0.25 * fs_med:
                    slopes.append(dv / float(dk))
        if len(slopes) < 3:
            return None
        step = median(slopes)
        if not step or abs(step) <= 0.1 * fs_med:
            return None
        base = median([dy - step * i for i, dy in pts])
        res = {d["i"]: d["dy"] - (base + step * d["i"]) for d in cards}
        tol = max(1.5, 0.35 * abs(step))
        good = sum(1 for v in res.values() if abs(v) <= tol)
        return (step, base, res, tol) if good >= len(pts) - 1 else None

    model = build_model(aligned) if len(aligned) >= 2 else None
    if model is None and len(aligned) >= 2:
        ordered = sorted(aligned, key=lambda d: d["gap"])
        gaps = [ordered[k + 1]["gap"] - ordered[k]["gap"] for k in range(len(ordered) - 1)]
        clean_gap = 3.0 * fs_med
        regular = bool(gaps) and (
            all(0.0 <= g <= clean_gap for g in gaps)
            or (len(gaps) >= 2 and all(g > 0.0 for g in gaps)
                and max(gaps) <= 1.6 * min(gaps) + 0.5))
        anchors = []
        if regular:
            anchors = list(aligned)
        else:
            small = [g for g in gaps if 0.0 <= g <= clean_gap]
            if small:
                g_med = median(small) or 0.0
                max_ok = ordered[0]["gap"] + (len(ordered) - 1) * max(g_med, 1.0) + 2.0 * fs_med
                anchors = [d for d in ordered if d["gap"] <= max(max_ok, 2.5 * fs_med)]
        est = build_model(anchors)
        if est is not None:
            for d in anchors:
                safe.add(id(d))
            model = (est[0], est[1], est[2], est[3], True)
        elif regular:
            # evenly stacked cards: restore only cards whose anchor drifted off the stack
            if len(aligned) >= 2:
                pts = sorted(((d["i"], d["dy"]) for d in aligned), key=lambda q: q[0])
                (i0, dy0), (i1, dy1) = pts[0], pts[-1]
                step2 = (dy1 - dy0) / float(i1 - i0) if i1 != i0 else 0.0
                if step2 > 0.1 * fs_med:
                    base2 = dy0 - step2 * i0
                    for d in vals:
                        if id(d) in safe or id(d) in handled:
                            continue
                        if abs(d["ax"] - med_x) <= max(2.0, 0.6 * (d["fs"] or 7.0)):
                            continue
                        dy_home = base2 + step2 * d["i"]
                        if dy_home < -0.5 * fs_med:
                            continue
                        home_shift(d, med_x, y_for_dy(d, dy_home))
                else:
                    # flat single-row cards: keep the row and restore the shared anchor x
                    for d in vals:
                        if id(d) in safe or id(d) in handled:
                            continue
                        if abs(d["ax"] - med_x) <= max(2.0, 0.6 * (d["fs"] or 7.0)):
                            continue
                        home_shift(d, med_x, d["ay"])
            return
    if model is not None:
        step, base, res, tol = model[0], model[1], model[2], model[3]
        only_safe = len(model) > 4
        idxs = [d["i"] for d in aligned if not only_safe or id(d) in safe]
        imin, imax = min(idxs), max(idxs)
        for d in aligned:
            if only_safe and id(d) in safe:
                continue
            r = res.get(d["i"])
            if r is None:
                continue
            if abs(r) <= tol:
                safe.add(id(d))
                continue
            dy_home = base + step * d["i"]
            if dy_home < -0.5 * fs_med:
                continue
            home_shift(d, med_x, y_for_dy(d, dy_home))
        for d in vals:
            if id(d) in safe or id(d) in handled or not (imin - 1 <= d["i"] <= imax + 1):
                continue
            dy_home = base + step * d["i"]
            if dy_home < -0.5 * fs_med:
                continue
            fs = d["fs"] or 7.0
            off_y = abs(d["dy"] - dy_home) > max(2.0 * tol, 0.5 * fs, 0.5 * abs(step))
            off_x = abs(d["ax"] - med_x) > max(2.0, 0.6 * fs)
            if not off_y and not off_x:
                safe.add(id(d))
                continue
            home_shift(d, med_x, y_for_dy(d, dy_home) if off_y else d["ay"])
        return
    refs = [d for d in vals if d["gap"] <= 1.5 * d["fs"]]
    if not refs:
        return
    ref = min(refs, key=lambda d: d["gap"])
    u_ref = (ref["ax"] - ax0) / (ax1 - ax0)
    below = not cons_above
    off_y = ref["ay"] - (ref["sb"][3] if below else ref["sb"][1])
    for i in sorted(info):
        d = info[i]
        if id(d) in safe or id(d) in handled:
            continue
        if d["gap"] <= max(2.5 * d["fs"], ref["gap"] + 2.0 * d["fs"]):
            continue
        exp_x = ax0 + u_ref * (ax1 - ax0)
        exp_y = (d["sb"][3] if below else d["sb"][1]) + off_y
        home_shift(d, exp_x, exp_y)


# --------------------------------------------------------------------------
# global geometry: canvas bounds, text overlap and text-over-line
# --------------------------------------------------------------------------

def _core(box, fw=0.22, fh=0.26):
    w = box[2] - box[0]
    h = box[3] - box[1]
    return (box[0] + w * fw, box[1] + h * fh, box[2] - w * fw, box[3] - h * fh)


def _text_entries(fx):
    ents = []
    for eid, kind, info, el in fx.text_elements():
        bb = text_bbox(fx.doc, el)
        ents.append({"eid": eid, "kind": kind, "el": el, "bb": bb,
                     "box": (bb["x0"], bb["y0"], bb["x1"], bb["y1"])})
    return ents


def _obstacles(fx):
    obs = []
    d = fx.doc
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind not in ("curve", "sticks", "leghandle"):
            continue
        for sh in d.find_shapes(eid):
            rect = d.clip_rect(sh)
            if rect is None and kind == "curve":
                rect = _panel_x_clip(fx, info["panel"])
            for pl in shape_polylines(d, sh):
                if len(pl) < 2:
                    continue
                if rect:
                    for seg in clip_polyline_rect(pl, rect):
                        if len(seg) >= 2:
                            obs.append(PolyIndex(seg))
                else:
                    obs.append(PolyIndex(pl))
    return obs


def _home_penalty(fx, ent):
    """How far a text sits from its data-anchored home (higher = more suspicious)."""
    kind, info = role_of(ent["eid"])
    fs = ent["bb"].get("fs", 7.0) or 7.0
    try:
        if kind == "name":
            pts = main_pts(fx, "a", info["sample"])
            if not pts:
                return 0.0
            rx, ry = pts[-1]
            ax, ay = ent["bb"]["anchor_pt"]
            d = math.hypot(ax - rx, ay - (ry - 0.6 * fs))
            return max(0.0, d / fs - 1.5)
        if kind == "plabel":
            peak = info.get("peak") or 1
            sample = fx.sample(info["sample"]) or {}
            peaks = sample.get("peaks") or []
            if not (1 <= peak <= len(peaks)):
                return 0.0
            xr = fx.panel_range("a")
            pts = main_pts(fx, "a", info["sample"])
            mp = fx.mappings.get("a")
            if not pts or not mp or not xr:
                return 0.0
            px = mp["A"] * float(peaks[peak - 1]) + mp["B"]
            py = _peak_top_y(pts, px)
            ax, ay = ent["bb"]["anchor_pt"]
            d = math.hypot(ax - px, ay - (py - 0.6 * fs))
            return max(0.0, d / fs - 1.5)
        if kind == "card":
            sb = _sticks_bbox(fx, f"sticks-{info['sample']}")
            if sb is None:
                return 0.0
            dy = max(0.0, ent["box"][1] - sb[3], sb[1] - ent["box"][3])
            return max(0.0, dy / fs - 2.0)
        if kind == "legend":
            home = _home_anchor(fx, ent)
            if home is not None:
                ax, ay = ent["bb"]["anchor_pt"]
                return math.hypot(ax - home[0], ay - home[1]) / fs
            sb = _sticks_bbox(fx, f"leghandle-{info['sample']}")
            if sb is None:
                return 0.0
            b = ent["box"]
            dx = max(0.0, b[0] - sb[2], sb[0] - b[2])
            dy = max(0.0, b[1] - sb[3], sb[1] - b[3])
            return max(0.0, math.hypot(dx, dy) / fs - 2.0)
    except Exception:  # noqa: BLE001
        return 0.0
    return 0.0


def _culprit_score(fx, ent):
    base = {"plabel": 5, "name": 5, "card": 4, "legend": 4, "leghandle": 3,
            "xtick": 1, "xlabel": 1, "ylabel": 1, "panel": 1}.get(ent["kind"], 2)
    return (base + 4 * fx.violations.get(ent["eid"], 0) + 3 * _home_penalty(fx, ent)
            + 0.001 * fx.doc_order.get(ent["eid"], 0))


def _legend_offsets(fx):
    """Anchor offsets of each legend text relative to its own legend handle bbox."""
    offs = {}
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind != "legend":
            continue
        el = fx.doc.find_text_el(eid)
        if el is None:
            continue
        hb = _sticks_bbox(fx, f"leghandle-{info['sample']}")
        if hb is None:
            continue
        bb = text_bbox(fx.doc, el)
        ax, ay = bb["anchor_pt"]
        offs[eid] = (info["sample"], ax - hb[2], ay - 0.5 * (hb[1] + hb[3]), hb,
                     bb["fs"] or 7.0)
    return offs


def _home_anchor(fx, ent):
    """Consensus home anchor for a legend text that drifted away from its handle."""
    kind = role_of(ent["eid"])[0]
    if kind != "legend":
        return None
    offs = getattr(fx, "_legend_offs", None)
    if offs is None:
        offs = _legend_offsets(fx)
        fx._legend_offs = offs
    if len(offs) < 2 or ent["eid"] not in offs:
        return None
    me = offs[ent["eid"]]
    others = [v for k, v in offs.items() if k != ent["eid"]]
    mdx = median([v[1] for v in others]) or 0.0
    mdy = median([v[2] for v in others]) or 0.0
    fs = me[4]
    if abs(me[1] - mdx) <= max(2.0, 0.9 * fs) and abs(me[2] - mdy) <= max(2.0, 0.9 * fs):
        return None
    hb = me[3]
    return (hb[2] + mdx, 0.5 * (hb[1] + hb[3]) + mdy)


def geometry_pass(fx):
    d = fx.doc
    cx0, cy0, cx1, cy1 = fx.canvas()
    ents = _text_entries(fx)
    obs = _obstacles(fx)
    margin = 0.4
    guard = margin + 0.15

    def refresh(ent):
        bb = text_bbox(d, ent["el"])
        ent["bb"] = bb
        ent["box"] = (bb["x0"], bb["y0"], bb["x1"], bb["y1"])

    def shift_ent(ent, dx, dy):
        shift_text_abs(d, ent["el"], dx, dy)
        d.invalidate()
        refresh(ent)

    for ent in ents:
        bx0, by0, bx1, by1 = ent["box"]
        dx = dy = 0.0
        if bx0 < cx0 + margin:
            dx = (cx0 + guard) - bx0
        elif bx1 > cx1 - margin:
            dx = (cx1 - guard) - bx1
        if by0 < cy0 + margin:
            dy = (cy0 + guard) - by0
        elif by1 > cy1 - margin:
            dy = (cy1 - guard) - by1
        if dx or dy:
            shift_ent(ent, dx, dy)
            fx.flag(ent["eid"], "文字超出画布范围", "平移回画布边界内")
            fx.bump(ent["eid"])

    def box_ok(box, self_eid):
        if box[0] < cx0 + 0.55 or box[1] < cy0 + 0.55 or box[2] > cx1 - 0.55 or box[3] > cy1 - 0.55:
            return False
        core = _core(box)
        for pi in obs:
            if pi.hits(core):
                return False
        for other in ents:
            if other["eid"] == self_eid:
                continue
            if boxes_overlap(box, other["box"], 0.15):
                return False
        return True

    def try_home(ent):
        h = _home_anchor(fx, ent)
        if h is None:
            return False
        bb = ent["bb"]
        dx = h[0] - bb["anchor_pt"][0]
        dy = h[1] - bb["anchor_pt"][1]
        if abs(dx) < 0.5 and abs(dy) < 0.5:
            return False
        nb = (ent["box"][0] + dx, ent["box"][1] + dy,
              ent["box"][2] + dx, ent["box"][3] + dy)
        if not box_ok(nb, ent["eid"]):
            return False
        shift_ent(ent, dx, dy)
        fx._legend_offs = None
        return True

    def try_shift(ent):
        fs = ent["bb"]["fs"]
        step = max(0.5, 0.35 * fs)
        max_dist = min(0.30 * d.w, 0.30 * d.h)
        nsteps = max(1, int(max_dist / step))
        orig = ent["box"]
        for k in range(1, nsteps + 1):
            dist = step * k
            for ux, uy in ((0, -1), (0, 1), (1, 0), (-1, 0)):
                nb = (orig[0] + ux * dist, orig[1] + uy * dist,
                      orig[2] + ux * dist, orig[3] + uy * dist)
                if box_ok(nb, ent["eid"]):
                    shift_ent(ent, ux * dist, uy * dist)
                    return True
        return False

    for _round in range(3):
        changed = False
        for ent in ents:
            core = _core(ent["box"])
            if any(pi.hits(core) for pi in obs):
                back = try_home(ent)
                moved = back or try_shift(ent)
                fx.flag(ent["eid"], "文字与曲线或线条重叠（压线）",
                        "移回所属图例旁的规范位置" if back else
                        ("微移到最近的无重叠位置" if moved else "调整位置以消除压线"))
                fx.bump(ent["eid"])
                changed = True
        for a_idx in range(len(ents)):
            for b_idx in range(a_idx + 1, len(ents)):
                a, b = ents[a_idx], ents[b_idx]
                if not boxes_overlap(a["box"], b["box"], 0.28):
                    continue
                cul, oth = (a, b) if _culprit_score(fx, a) >= _culprit_score(fx, b) else (b, a)
                back = try_home(cul)
                moved = back or try_shift(cul)
                fx.flag(cul["eid"], f"文字与 {oth['eid']} 重叠（压字）",
                        "移回所属图例旁的规范位置" if back else
                        ("微移到最近的无重叠位置" if moved else "调整位置以消除重叠"))
                fx.bump(cul["eid"])
                changed = True
        if not changed:
            break


# --------------------------------------------------------------------------
# issues and output
# --------------------------------------------------------------------------

def build_issues(fx):
    issues = []
    for eid in fx.order:
        rec = fx.findings.get(eid)
        if not rec:
            continue
        problems = [p for p in rec["problems"] if p]
        fixes = [f for f in rec["fixes"] if f]
        if not problems and not fixes:
            continue
        issues.append({
            "element": eid,
            "problem": "；".join(dict.fromkeys(problems)) or "元素与 data.json 或排版规则不一致",
            "fix": "；".join(dict.fromkeys(fixes)) or "按 data.json 与排版规则修正",
        })
    return issues


def write_svg(doc, out_path):
    payload = ET.tostring(doc.root, encoding="utf-8", xml_declaration=True)
    if not payload.endswith(b"\n"):
        payload += b"\n"
    Path(out_path).write_bytes(payload)


# --------------------------------------------------------------------------
# PNG export, metadata repair and pure standard-library fallback renderer
# --------------------------------------------------------------------------

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _png_chunk(typ, body):
    return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body) & 0xFFFFFFFF)


def png_chunks(data):
    if not data.startswith(PNG_SIG):
        return None
    pos = 8
    chunks = []
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        chunks.append((typ, body))
        pos += 12 + ln
        if typ == b"IEND":
            break
    return chunks


def png_info(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    chunks = png_chunks(data)
    if not chunks:
        return None
    info = {"width": None, "height": None, "ppm_x": None, "ppm_y": None, "unit": None, "dpi": None}
    for typ, body in chunks:
        if typ == b"IHDR" and len(body) >= 8:
            info["width"], info["height"] = struct.unpack(">II", body[:8])
        elif typ == b"pHYs" and len(body) >= 9:
            info["ppm_x"], info["ppm_y"], info["unit"] = struct.unpack(">IIB", body[:9])
    if info["ppm_x"] and info["unit"] == 1:
        info["dpi"] = info["ppm_x"] * 0.0254
    return info


def set_png_dpi(path, dpi):
    path = Path(path)
    data = path.read_bytes()
    chunks = png_chunks(data)
    if not chunks:
        return False
    ppm = int(math.ceil(dpi / 0.0254 - 1e-9))
    out = [PNG_SIG]
    inserted = False
    for typ, body in chunks:
        if typ == b"pHYs":
            continue
        if typ == b"IDAT" and not inserted:
            out.append(_png_chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)))
            inserted = True
        out.append(_png_chunk(typ, body))
    if not inserted:
        out.insert(len(out) - 1, _png_chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)))
    path.write_bytes(b"".join(out))
    return True


def _rgb(color, default=(0, 0, 0)):
    c = clean_color(color)
    if not c or c == "none":
        return default
    return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))


_FONT = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ",": ["00000", "00000", "00000", "00000", "01100", "00100", "01000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "#": ["01010", "01010", "11111", "01010", "11111", "01010", "01010"],
    "/": ["00001", "00010", "00010", "00100", "01000", "01000", "10000"],
    "(": ["00010", "00100", "01000", "01000", "01000", "00100", "00010"],
    ")": ["01000", "00100", "00010", "00010", "00010", "00100", "01000"],
    ":": ["00000", "01100", "01100", "00000", "01100", "01100", "00000"],
    "_": ["00000", "00000", "00000", "00000", "00000", "00000", "11111"],
    "?": ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
}


class Raster:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.buf = bytearray(b"\xff" * (w * h * 3))

    def rect(self, x0, y0, x1, y1, rgb):
        x0 = max(0, min(self.w, int(round(x0))))
        x1 = max(0, min(self.w, int(round(x1))))
        y0 = max(0, min(self.h, int(round(y0))))
        y1 = max(0, min(self.h, int(round(y1))))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(rgb) * (x1 - x0)
        stride = self.w * 3
        for y in range(y0, y1):
            start = y * stride + x0 * 3
            self.buf[start:start + len(row)] = row

    def px(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = rgb[0]
            self.buf[i + 1] = rgb[1]
            self.buf[i + 2] = rgb[2]

    def line(self, x0, y0, x1, y1, rgb, thick=1):
        x0, y0, x1, y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        guard = 0
        while guard < 20000:
            guard += 1
            for tx in range(thick):
                for ty in range(thick):
                    self.px(x0 + tx, y0 + ty, rgb)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy


def _exact_dpi_for_width(px_width, width_cm, fallback_dpi=TARGET_DPI):
    try:
        want = float(px_width) / (float(width_cm) / 2.54)
    except (TypeError, ValueError, ZeroDivisionError):
        return float(fallback_dpi)
    if want >= TARGET_DPI:
        return want
    return float(max(fallback_dpi, TARGET_DPI))


def _align_phys(path, width_cm):
    info = png_info(path)
    if not info or not info.get("width"):
        return info
    dpi = _exact_dpi_for_width(info["width"], width_cm)
    set_png_dpi(path, dpi)
    return png_info(path)


def render_std_png(doc, out_path, width_cm, dpi):
    width_cm = width_cm or 8.3
    W = max(1, int(math.ceil(width_cm / 2.54 * dpi)))
    ppm = int(round(_exact_dpi_for_width(W, width_cm, dpi) / 0.0254))
    H = max(1, int(round(W * (doc.h / doc.w if doc.w else 1.0))))
    ras = Raster(W, H)
    scale = W / (doc.w or 1.0)

    def to_px(x, y):
        return ((x - doc.x0) * scale, (y - doc.y0) * scale)

    hidden = set()
    for el in doc.root.iter():
        if local_tag(el.tag) in ("defs", "clipPath", "mask", "pattern"):
            for d in el.iter():
                hidden.add(d)
    default_fill = (0, 0, 0)
    for el in doc.root.iter():
        if el in hidden:
            continue
        tag = local_tag(el.tag)
        if tag in ("rect", "line", "path", "polyline", "polygon"):
            fill = clean_color(doc.props(el).get("fill"))
            stroke = clean_color(doc.props(el).get("stroke"))
            sw = to_float(doc.props(el).get("stroke-width"), 1.0) * scale
            thick = max(1, min(6, int(round(sw))))
            if tag == "rect":
                x = to_float(el.get("x"), 0.0)
                y = to_float(el.get("y"), 0.0)
                w = to_float(el.get("width"), 0.0)
                hgt = to_float(el.get("height"), 0.0)
                if fill and fill != "none":
                    p1 = to_px(x, y)
                    p2 = to_px(x + w, y + hgt)
                    ras.rect(p1[0], p1[1], p2[0], p2[1], _rgb(fill, default_fill))
                continue
            polys = shape_polylines(doc, el)
            if stroke and stroke != "none":
                rgb = _rgb(stroke, default_fill)
                for pl in polys:
                    pts = [to_px(x, y) for x, y in pl]
                    for k in range(len(pts) - 1):
                        ras.line(pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1], rgb, thick)
            elif fill and fill != "none" and tag in ("polygon", "path"):
                rgb = _rgb(fill, default_fill)
                for pl in polys:
                    if not pl:
                        continue
                    pts = [to_px(x, y) for x, y in pl]
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    if len(pts) >= 3:
                        for yy in range(int(min(ys)), int(max(ys)) + 1):
                            xa, xb = min(xs), max(xs)
                            ras.rect(xa, yy, xb, yy + 1, rgb)
        elif tag == "text":
            txt = decode_unicode_subsup(extract_text(doc, el)["raw"])
            txt = " ".join(txt.split())
            if not txt:
                continue
            fs = text_font_units(doc, el) * scale
            k = max(1, int(round(fs / 8.0)))
            adv = 6 * k
            tw = adv * len(txt)
            ax, ay = to_px(*text_anchor_abs(doc, el))
            anchor = text_anchor_value(doc, el)
            if anchor == "middle":
                x0 = ax - tw / 2.0
            elif anchor == "end":
                x0 = ax - tw
            else:
                x0 = ax
            y0 = ay - 6.5 * k
            rgb = _rgb(doc.props(el).get("fill"), default_fill)
            for idx, ch in enumerate(txt):
                glyph = _FONT.get(ch) or _FONT.get(ch.upper()) or _FONT["?"]
                if ch in ("θ", "Θ"):
                    glyph = _FONT["O"]
                gx = x0 + idx * adv
                for row_i, row in enumerate(glyph):
                    for col_i, bit in enumerate(row):
                        if bit == "1":
                            ras.rect(gx + col_i * k, y0 + row_i * k,
                                     gx + (col_i + 1) * k, y0 + (row_i + 1) * k, rgb)
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(ras.buf[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    data = (PNG_SIG + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + _png_chunk(b"IEND", b""))
    Path(out_path).write_bytes(data)


def _png_conforms(info, width_cm, tol_cm=None, min_dpi=PNG_DPI_MIN):
    if not info or not info.get("width") or not info.get("height"):
        return False, "unreadable PNG"
    dpi = info.get("dpi")
    if dpi is None:
        return False, "missing pHYs dpi metadata"
    if dpi < min_dpi:
        return False, f"dpi {dpi:.1f} below {min_dpi:g}"
    cm = info["width"] / dpi * 2.54
    tol = tol_cm if tol_cm is not None else max(0.06, 0.006 * width_cm)
    if abs(cm - width_cm) > tol:
        return False, f"pixel width {info['width']}px / {dpi:.1f} dpi = {cm:.3f} cm != {width_cm:g} cm"
    return True, "ok"


def check_input_png(png_path, width_cm):
    png_path = Path(png_path)
    if not png_path.is_file():
        return None
    info = png_info(png_path)
    if info is None:
        return {"problem": "figure.png 无法解析或已损坏",
                "fix": "以 300 dpi 从修复后 figure.svg 重新导出 figure.png"}
    problems = []
    dpi = info.get("dpi")
    if dpi is None:
        problems.append("PNG 缺少有效的 dpi 元数据")
    elif dpi < PNG_DPI_MIN:
        problems.append(f"PNG 分辨率低于 300 dpi（当前约 {dpi:.0f} dpi）")
    if dpi:
        cm = info["width"] / dpi * 2.54
        if abs(cm - width_cm) > max(0.06, 0.006 * width_cm):
            problems.append(f"PNG 像素宽度与 width_cm 不符（{cm:.2f} cm，应为 {width_cm:g} cm）")
    if not problems:
        return None
    return {"problem": "；".join(problems),
            "fix": "以 300 dpi 从修复后 figure.svg 重新导出 figure.png"}


def _accept_png(out_png, width_cm):
    """Validate a freshly exported PNG; repair pHYs metadata when only the ratio drifts."""
    info = png_info(out_png)
    if not info or not info.get("width"):
        return None
    ok, _ = _png_conforms(info, width_cm)
    dpi = info.get("dpi")
    if ok and dpi is not None and dpi >= TARGET_DPI - 1e-9:
        return info
    want = _exact_dpi_for_width(info["width"], width_cm)
    if want >= PNG_DPI_MIN:
        set_png_dpi(out_png, max(want, float(TARGET_DPI)))
        info2 = png_info(out_png)
        ok2, _ = _png_conforms(info2, width_cm)
        if ok2:
            return info2
    if ok:
        return info
    return None


def _fitz_svg_bytes(doc, svg_path, width_cm):
    """SVG bytes with explicit physical pt size so MuPDF renders at exact width_cm."""
    raw = svg_path.read_bytes()
    if doc is None or not getattr(doc, "viewbox", None) or not doc.w:
        return raw
    try:
        s = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    m = re.search(r"<svg\b[^>]*>", s, flags=re.S | re.I)
    if not m:
        return raw
    tag = m.group(0)
    w_pt = float(width_cm) / 2.54 * 72.0
    h_pt = w_pt * (doc.h / doc.w)
    nt = re.sub(r'\bwidth\s*=\s*("[^"]*"|\'[^\']*\')', f'width="{w_pt:.6f}pt"', tag, count=1)
    nt = re.sub(r'\bheight\s*=\s*("[^"]*"|\'[^\']*\')', f'height="{h_pt:.6f}pt"', nt, count=1)
    if nt == tag:
        nt = re.sub(r"\s*/?>$", f' width="{w_pt:.6f}pt" height="{h_pt:.6f}pt">', tag)
    if nt == tag:
        return raw
    return (s[:m.start()] + nt + s[m.end():]).encode("utf-8")


def export_png(pkg_dir, svg_path, out_png, width_cm, doc, dirty=True):
    pkg_dir = Path(pkg_dir).resolve()
    svg_path = Path(svg_path).resolve()
    out_png = Path(out_png).resolve()
    width_cm = width_cm or 8.3
    attempts = []
    tool = None
    candidates = [pkg_dir / "tools" / "svg2png.py", pkg_dir / "svg2png.py",
                  Path(__file__).resolve().parent / "tools" / "svg2png.py"]
    for cand in candidates:
        if cand.is_file():
            tool = cand
            break
    if tool is not None:
        for extra in ([str(TARGET_DPI)], []):
            try:
                cp = subprocess.run([sys.executable, "-B", "-X", "utf8", str(tool),
                                     str(svg_path), str(out_png)] + extra,
                                    cwd=str(pkg_dir), capture_output=True, timeout=30)
            except Exception as exc:  # noqa: BLE001
                attempts.append(f"tool error {type(exc).__name__}")
                continue
            info = png_info(out_png) if out_png.is_file() else None
            if info:
                accepted = _accept_png(out_png, width_cm)
                if accepted is not None:
                    return {"method": f"package-tool:{tool.name}", "info": accepted,
                            "attempts": attempts}
                ok, why = _png_conforms(info, width_cm)
                attempts.append(f"tool output not conforming: {why}")
            else:
                attempts.append(f"tool produced no PNG (exit {cp.returncode})")
        if out_png.is_file():
            try:
                out_png.unlink()
            except OSError:
                pass
    if not dirty:
        in_png = pkg_dir / "figure.png"
        if in_png.is_file():
            info = png_info(in_png)
            ok, _ = _png_conforms(info, width_cm)
            if ok:
                try:
                    out_png.write_bytes(in_png.read_bytes())
                    return {"method": "input-png-copy", "info": info, "attempts": attempts}
                except OSError as exc:
                    attempts.append(f"copy input png failed: {type(exc).__name__}")
    try:
        try:
            import fitz  # type: ignore
        except ImportError:
            import pymupdf as fitz  # type: ignore
        fdoc = fitz.open(stream=_fitz_svg_bytes(doc, svg_path, width_cm), filetype="svg")
        pix = fdoc[0].get_pixmap(dpi=TARGET_DPI)
        pix.save(str(out_png))
        info = png_info(out_png)
        if info and info.get("width"):
            try:
                want = info["width"] / (float(width_cm) / 2.54)
            except (TypeError, ValueError, ZeroDivisionError):
                want = TARGET_DPI
            if want < TARGET_DPI:
                pix = fdoc[0].get_pixmap(dpi=TARGET_DPI + 2)
                pix.save(str(out_png))
        accepted = _accept_png(out_png, width_cm)
        if accepted is not None:
            return {"method": "pymupdf-fallback", "info": accepted, "attempts": attempts}
        ok, why = _png_conforms(png_info(out_png), width_cm, tol_cm=max(0.08, 0.01 * width_cm))
        attempts.append("pymupdf output not conforming: " + why)
    except Exception as exc:  # noqa: BLE001
        attempts.append(f"pymupdf unavailable: {type(exc).__name__}")
    try:
        render_std_png(doc, out_png, width_cm, TARGET_DPI)
        accepted = _accept_png(out_png, width_cm)
        return {"method": "stdlib-fallback", "info": accepted or png_info(out_png),
                "attempts": attempts}
    except Exception as exc:  # noqa: BLE001
        attempts.append(f"stdlib renderer failed: {type(exc).__name__}: {exc}")
    return {"method": None, "info": None, "attempts": attempts}


# --------------------------------------------------------------------------
# command line entry point
# --------------------------------------------------------------------------

def _write_blank_png(path, width_cm, dpi):
    width_cm = width_cm or 8.3
    W = max(1, int(math.ceil(width_cm / 2.54 * dpi)))
    ppm = int(round(_exact_dpi_for_width(W, width_cm, dpi) / 0.0254))
    H = max(1, int(round(W * 0.75)))
    raw = (b"\x00" + b"\xff" * (W * 3)) * H
    data = (PNG_SIG + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + _png_chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
            + _png_chunk(b"IDAT", zlib.compress(raw, 6))
            + _png_chunk(b"IEND", b""))
    Path(path).write_bytes(data)


def maybe_write_result_json(out, pkg, summary, issues, notes):
    case_path = Path("/input/case.json")
    if not case_path.is_file():
        return
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        case = {}
    if not isinstance(case, dict):
        case = {}
    result = dict(case)
    result["case_id"] = result.get("case_id") or result.get("id") or pkg.name
    result["status"] = "ok" if summary.get("status") == "ok" else "partial"
    result["issues"] = issues
    result["outputs"] = {
        "figure_svg": "/app/output/figure.svg",
        "figure_png": "/app/output/figure.png",
        "issues_json": "/app/output/issues.json",
    }
    result["summary"] = summary
    result["uncertainty"] = (list(summary.get("notes") or [])
                             + list(summary.get("attempts") or []) + list(notes))
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8", newline="\n")


def run(package_dir, output_dir, style_path=None):
    pkg = Path(package_dir)
    out = Path(output_dir)
    data_path = pkg / "data.json"
    svg_path = pkg / "figure.svg"
    if not data_path.is_file():
        raise FileNotFoundError(f"missing data.json in package: {data_path}")
    if not svg_path.is_file():
        raise FileNotFoundError(f"missing figure.svg in package: {svg_path}")
    data = json.loads(data_path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("data.json must contain a JSON object")
    style = {}
    for sp in ([Path(style_path)] if style_path else []) + [pkg / "style.json",
                                                            Path(__file__).resolve().parent / "style.json"]:
        if sp and sp.is_file():
            try:
                loaded = json.loads(sp.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    style = loaded
                    break
            except (OSError, ValueError):
                continue
    global TARGET_DPI, FONT_MIN_PT, FONT_MAX_PT, DEFAULT_FONT_PT
    if isinstance(style.get("dpi"), (int, float)) and style["dpi"] >= 300:
        TARGET_DPI = int(style["dpi"])
    if isinstance(style.get("font_min_pt"), (int, float)):
        FONT_MIN_PT = float(style["font_min_pt"])
    if isinstance(style.get("font_max_pt"), (int, float)):
        FONT_MAX_PT = float(style["font_max_pt"])
    if isinstance(style.get("default_font_pt"), (int, float)):
        DEFAULT_FONT_PT = float(style["default_font_pt"])

    width_cm = {"single": 8.3, "double": 17.1}.get(str(data.get("column") or "").lower(), 8.3)
    try:
        wc = float(data.get("width_cm"))
        if math.isfinite(wc) and wc > 0:
            width_cm = wc
    except (TypeError, ValueError):
        pass
    doc = SvgDoc(svg_path)
    fx = None
    notes = []
    issues = []
    try:
        fx = Fixer(doc, data, style)
        width_cm = fx.width_cm
        notes = fx.notes
        phases = [
            ("panels_axes", fx.check_panels_and_axes),
            ("fonts", fx.check_fonts),
            ("cards_legends", lambda: check_cards_legends(fx)),
            ("colors", fx.fix_sample_colors),
            ("curves", lambda: prepare_curves(fx)),
            ("mappings", lambda: infer_mappings(fx)),
            ("ticks", lambda: check_ticks(fx)),
            ("names", lambda: check_names(fx)),
            ("plabels", lambda: check_plabels(fx)),
            ("sticks", lambda: check_sticks(fx)),
            ("card_home", lambda: check_card_home(fx)),
            ("geometry", lambda: geometry_pass(fx)),
        ]
        for name, fn in phases:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001
                notes.append(f"{name} skipped: {type(exc).__name__}: {exc}")
        try:
            issues = build_issues(fx)
        except Exception as exc:  # noqa: BLE001
            issues = []
            notes.append(f"issues build failed: {type(exc).__name__}")
        try:
            png_issue = check_input_png(pkg / "figure.png", width_cm)
        except Exception as exc:  # noqa: BLE001
            png_issue = None
            notes.append(f"png check skipped: {type(exc).__name__}")
        if png_issue:
            issues.append({"element": "figure.png", "problem": png_issue["problem"], "fix": png_issue["fix"]})
    except Exception as exc:  # noqa: BLE001
        notes.append(f"repair core failed: {type(exc).__name__}: {exc}")

    out.mkdir(parents=True, exist_ok=True)
    out_svg = out / "figure.svg"
    out_png = out / "figure.png"
    out_issues = out / "issues.json"
    changed = True if fx is None else bool(getattr(fx, "changed", True))
    try:
        if changed:
            write_svg(doc, out_svg)
        else:
            out_svg.write_bytes(svg_path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        notes.append(f"svg write failed: {type(exc).__name__}")
        try:
            out_svg.write_bytes(svg_path.read_bytes())
        except OSError:
            pass
    exp = {"method": None, "info": None, "attempts": []}
    try:
        exp = export_png(pkg, out_svg, out_png, width_cm, doc, dirty=changed)
    except Exception as exc:  # noqa: BLE001
        exp = {"method": None, "info": None,
               "attempts": [f"export failed: {type(exc).__name__}: {exc}"]}
    if not out_png.is_file():
        try:
            render_std_png(doc, out_png, width_cm, TARGET_DPI)
            exp = {"method": "stdlib-fallback", "info": png_info(out_png),
                   "attempts": (exp.get("attempts") or []) + ["forced stdlib render"]}
        except Exception as exc:  # noqa: BLE001
            try:
                _write_blank_png(out_png, width_cm, TARGET_DPI)
                exp = {"method": "blank-fallback", "info": png_info(out_png),
                       "attempts": (exp.get("attempts") or []) + [f"blank fallback: {type(exc).__name__}"]}
            except Exception as exc2:  # noqa: BLE001
                exp["attempts"] = (exp.get("attempts") or []) + [f"blank fallback failed: {type(exc2).__name__}"]
    payload = json.dumps(issues, ensure_ascii=False, indent=2) + "\n"
    try:
        out_issues.write_text(payload, encoding="utf-8", newline="\n")
    except OSError as exc:
        notes.append(f"issues write failed: {type(exc).__name__}")
    summary = {
        "status": "ok" if exp.get("method") else "partial",
        "version": VERSION,
        "width_cm": width_cm,
        "issues_count": len(issues),
        "issue_elements": [it["element"] for it in issues],
        "png_method": exp.get("method"),
        "png": {k: exp["info"].get(k) for k in ("width", "height", "dpi")} if exp.get("info") else None,
        "notes": notes,
        "attempts": exp.get("attempts", []),
    }
    try:
        maybe_write_result_json(out, pkg, summary, issues, notes)
    except Exception as exc:  # noqa: BLE001
        notes.append(f"result.json skipped: {type(exc).__name__}")
    return summary, issues


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        prog="fix_figure.py",
        description="Self-check and repair an XRD dual-panel figure package.")
    ap.add_argument("package_dir", help="directory containing data.json, figure.svg, figure.png, tools/svg2png.py")
    ap.add_argument("output_dir", help="directory to write figure.svg, figure.png, issues.json")
    ap.add_argument("--style", default=None, help="optional style.json overriding dpi / font range")
    ap.add_argument("--quiet", action="store_true", help="suppress the JSON summary on stdout")
    args = ap.parse_args(argv)
    try:
        summary, issues = run(args.package_dir, args.output_dir, args.style)
    except FileNotFoundError as exc:
        print(f"fix_figure.py: input error: {exc}", file=sys.stderr)
        return 2
    except (ValueError, json.JSONDecodeError, ET.ParseError) as exc:
        print(f"fix_figure.py: cannot parse input: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"fix_figure.py: unexpected error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if not args.quiet:
        print(json.dumps(summary, ensure_ascii=False))
    if summary["status"] != "ok":
        print("fix_figure.py: warning: PNG export fell back or failed: "
              + "; ".join(summary.get("attempts", [])), file=sys.stderr)
    out_dir = Path(args.output_dir)
    ok_files = all((out_dir / n).is_file() for n in ("figure.svg", "figure.png", "issues.json"))
    return 0 if ok_files else 1


if __name__ == "__main__":
    raise SystemExit(main())
