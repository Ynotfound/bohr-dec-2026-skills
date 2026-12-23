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

VERSION = "1.0.0"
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
    v = str(value).strip().lower()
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
    """Parse simple <style> rules into [(specificity, order, selector, decls)]."""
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
                if not sel or ":" in sel or ">" in sel:
                    continue
                spec = (sel.count("#") * 100 + sel.count(".") * 10 + (0 if sel.startswith(".") or sel.startswith("#") else 1))
                rules.append((spec, order, sel, decls))
                order += 1
    rules.sort(key=lambda r: (r[0], r[1]))
    return rules


def css_matches(elem, selector):
    tag = local_tag(elem.tag)
    m = re.fullmatch(r"([a-zA-Z][\w-]*)?((?:[.#][\w-]+)*)", selector)
    if not m:
        return False
    stag, rest = m.group(1), m.group(2)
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
            if eid and eid not in self.ids:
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
            if css_matches(elem, sel):
                for k, v in decls.items():
                    if k in PROP_ATTRS:
                        props[k] = v
        props.update({k: v for k, v in parse_style_attr(elem.get("style")).items() if k in PROP_ATTRS})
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
        el = self.ids.get(eid)
        if el is None:
            return None
        if local_tag(el.tag) == "text":
            return el
        for d in el.iter():
            if local_tag(d.tag) == "text":
                return d
        return None

    def find_shapes(self, eid, tags=("line", "path", "polyline", "rect")):
        el = self.ids.get(eid)
        if el is None:
            return []
        out = []
        if local_tag(el.tag) in tags:
            out.append(el)
        for d in el.iter():
            if d is not el and local_tag(d.tag) in tags:
                out.append(d)
        return out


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
        dy = to_float(own.get("dy"))
        if dy is not None and node is not text_el:
            if dy > 0.05 * fs:
                st = "sub"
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


def normalize_ws(s):
    s = s.replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", s).strip()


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


def render_formula_text(s):
    """Canonical rendering: formula stoichiometry as unicode subscripts, PDF card numbers normal."""
    s = decode_unicode_subsup(str(s))
    s = s.replace("\u00a0", " ")
    tokens = re.split(r"(\s+)", s)
    out = []
    for tok in tokens:
        if not tok:
            continue
        if tok.isspace():
            out.append(tok)
            continue
        if re.match(r"(?i)^pdf\s*#", tok) or re.search(r"(?i)pdf\s*#", tok):
            out.append(re.sub(r"\s+", " ", tok))
            continue
        pieces = re.split(r"([-–—/·_])", tok)
        buf = []
        for pc in pieces:
            if not pc:
                continue
            if is_formula_piece(pc):
                buf.append(_subscript_digits(pc))
            else:
                buf.append(pc)
        out.append("".join(buf))
    return "".join(out)


def desired_styles(rendered):
    return ["sub" if ch in SUB_CHARS else "normal" for ch in rendered]


def styles_equal(plain_actual, styles_actual, rendered):
    """Compare actual per-char baseline style with the canonical rendering."""
    plain_rendered = decode_unicode_subsup(rendered)
    if plain_actual != plain_rendered:
        return False
    want = desired_styles(rendered)
    if len(want) != len(styles_actual):
        return False
    for st, w in zip(styles_actual, want):
        if w == "sub":
            if st != "sub":
                return False
        else:
            if st != "normal":
                return False
    return True


def round_half_up_1(v):
    return math.floor(float(v) * 10.0 + 0.5) / 10.0


def set_text_content(text_el, s):
    for c in list(text_el):
        text_el.remove(c)
    text_el.text = s


def set_prop(doc, elem, prop, value):
    """Set a presentation property, keeping priority over any matching CSS rule."""
    elem.set(prop, value)
    css_hits = [sel for _, _, sel, decls in doc.css if prop in decls and css_matches(elem, sel)]
    if css_hits:
        style = parse_style_attr(elem.get("style"))
        style[prop] = value
        elem.set("style", ";".join(f"{k}:{v}" for k, v in style.items()))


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
    x = to_float(text_el.get("x"), 0.0)
    y = to_float(text_el.get("y"), 0.0)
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
    x = to_float(text_el.get("x"), 0.0)
    y = to_float(text_el.get("y"), 0.0)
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
    text_el.set("x", fmt_num(nx))
    text_el.set("y", fmt_num(ny))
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

    def hits(self, box, min_pts=3, chord_frac=0.35):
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
    return ix > 0.30 * min(wa, wb) and iy > 0.25 * min(ha, hb)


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
        self.order = list(doc.ids.keys())
        self.doc_order = {eid: k for k, eid in enumerate(self.order)}

    # ---------- bookkeeping ----------
    def flag(self, eid, problem, fix=None):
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
        changed = False
        if plain_c != plain_exp:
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
                self.check_text_content(eid, f"({info['panel']})",
                                        "分图编号与元素 id 不一致",
                                        "分图编号文本样式异常", "分图编号")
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

    def check_fonts(self):
        entries = []
        for eid, kind, info, el in self.text_elements():
            pt = font_pt_value(self.doc.props(el).get("font-size"))
            if pt is not None:
                entries.append((eid, el, pt))
        valid = [p for _, _, p in entries if FONT_MIN_PT - 0.05 <= p <= FONT_MAX_PT + 0.05]
        canon = median(valid) if valid else DEFAULT_FONT_PT
        if canon is None or not (FONT_MIN_PT <= canon <= FONT_MAX_PT):
            canon = DEFAULT_FONT_PT
        self.canon_font_pt = canon
        for eid, el, pt in entries:
            if pt < FONT_MIN_PT - 0.05 or pt > FONT_MAX_PT + 0.05:
                set_prop(self.doc, el, "font-size", fmt_num(canon))
                self.doc.invalidate()
                self.flag(eid, f"字号 {fmt_num(pt)} pt 超出 6–8 pt 的允许范围",
                          f"将字号修正为 {fmt_num(canon)} pt")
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

    def compute_sample_colors(self):
        self.sample_color = {}
        order = ["curve", "name", "legend", "leghandle", "card", "sticks"]
        for i in range(1, len(self.samples) + 1):
            cols = []
            for kind in order:
                for p in (("a", "b") if kind == "curve" else (None,)):
                    eid = f"curve-{p}{i}" if kind == "curve" else f"{kind}-{i}"
                    if eid in self.doc.ids:
                        c = self.element_paint(eid)
                        if c and c != "none":
                            cols.append((kind, c))
            if not cols:
                self.sample_color[i] = None
                continue
            counts = {}
            for kind, c in cols:
                counts.setdefault(c, []).append(kind)
            best_n = max(len(v) for v in counts.values())
            tied = [c for c, v in counts.items() if len(v) == best_n]
            if len(tied) == 1:
                canon = tied[0]
            else:
                canon = None
                for kind in order:
                    for c in tied:
                        if kind in counts[c]:
                            canon = c
                            break
                    if canon:
                        break
                canon = canon or tied[0]
            self.sample_color[i] = canon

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
            set_prop(d, sh, "stroke", color)

    def fix_sample_colors(self):
        self.compute_sample_colors()
        # sticks expectation: per-sample colour when at least one sample matches its curve colour
        stick_samples = [i for i in range(1, len(self.samples) + 1)
                         if f"sticks-{i}" in self.doc.ids and self.sample_color.get(i)]
        match = [colors_close(self.element_paint(f"sticks-{i}"), self.sample_color[i]) for i in stick_samples]
        sticks_use_sample = any(match)
        modal_stick = None
        if not sticks_use_sample and stick_samples:
            sc = {}
            for i in stick_samples:
                c = self.element_paint(f"sticks-{i}")
                if c:
                    sc[c] = sc.get(c, 0) + 1
            if sc:
                modal_stick = max(sc.items(), key=lambda kv: kv[1])[0]
        for i in range(1, len(self.samples) + 1):
            canon = self.sample_color.get(i)
            targets = []
            if canon:
                for kind in ("name", "legend", "card"):
                    targets.append((f"{kind}-{i}", "text"))
                targets.append((f"leghandle-{i}", "stroke"))
                targets.append((f"sticks-{i}", "stroke" if sticks_use_sample else "stick_common"))
                for p in ("a", "b"):
                    targets.append((f"curve-{p}{i}", "stroke"))
            for eid, mode in targets:
                if eid not in self.doc.ids:
                    continue
                cur = self.element_paint(eid)
                if cur is None:
                    continue
                if mode == "stick_common":
                    want = modal_stick
                    if not want or colors_close(cur, want):
                        continue
                else:
                    want = canon
                    if colors_close(cur, want):
                        continue
                if mode == "text":
                    self._set_text_fill(eid, want)
                else:
                    self._set_shape_stroke(eid, want)
                self.doc.invalidate()
                self.flag(eid, f"颜色与样品 {i} 的曲线颜色 {want} 不一致（图中为 {cur}）",
                          f"将颜色统一为 {want}")
                self.bump(eid)
        # uniform colour within fixed-style role families
        groups = {"xtick": [], "axis": [], "panel": []}
        for eid, kind, info, el in self.text_elements():
            if kind == "xtick":
                groups["xtick"].append((eid, el))
            elif kind in ("xlabel", "ylabel"):
                groups["axis"].append((eid, el))
            elif kind == "panel":
                groups["panel"].append((eid, el))
        for gname, items in groups.items():
            cols = [(eid, el, get_paint(self.doc, el, "fill")) for eid, el in items
                    if get_paint(self.doc, el, "fill") not in (None, "none")]
            if len(cols) < 2:
                continue
            counts = {}
            for _, _, c in cols:
                counts[c] = counts.get(c, 0) + 1
            best_n = max(counts.values())
            canon = [c for c, n in counts.items() if n == best_n][0]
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


def main_pts(fx, p, i):
    key = (p, i)
    if key in fx._pts:
        return fx._pts[key]
    polys = fx._curves.get(p, {}).get(i) or []
    pts = sorted(max(polys, key=len), key=lambda q: (q[0], q[1])) if polys else None
    fx._pts[key] = pts
    return pts


def prepare_curves(fx):
    fx._curves = {p: curves_of(fx, p) for p in ("a", "b")}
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
                        "cy": bb["anchor_pt"][1]})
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
    inl = 0
    errs = []
    for tk in ticks:
        if tk["val"] is None:
            continue
        err = abs(tk["cx"] - (A * tk["val"] + B))
        errs.append(err)
        if err <= tol:
            inl += 1
    med = median(errs) if errs else 0.0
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
        xr = fx.panel_range(p)
        K = len(ticks)
        if K >= 2:
            if src == "ticks":
                known = [(k + 1, tk["val"]) for k, tk in enumerate(ticks) if tk["val"] is not None]
                if len(known) < 2:
                    continue
                slopes = []
                for i in range(len(known)):
                    for j in range(i + 1, len(known)):
                        dv = known[j][1] - known[i][1]
                        if dv > 0:
                            slopes.append(dv / (known[j][0] - known[i][0]))
                a = median(slopes)
                if not a or a <= 0:
                    continue
                c0 = median([v - a * k for k, v in known])
            else:
                vpos = [((tk["cx"] - B) / A) for tk in ticks]
                slopes = []
                for i in range(K):
                    for j in range(i + 1, K):
                        dv = vpos[j] - vpos[i]
                        if dv > 0:
                            slopes.append(dv / (j - i))
                a = median(slopes)
                if not a or a <= 0:
                    continue
                c0 = median([vpos[idx] - a * (idx + 1) for idx in range(K)])
            dec_list = []
            for idx, tk in enumerate(ticks):
                line_v = c0 + a * (idx + 1)
                if tk["val"] is not None and abs(tk["val"] - line_v) <= 0.30 * abs(a):
                    t = tk["text"]
                    dec_list.append(len(t.split(".")[1]) if "." in t else 0)
            dec_a = 3
            for d in range(0, 5):
                if abs(a * (10 ** d) - round(a * (10 ** d))) < 0.03:
                    dec_a = d
                    break
            dec_t = 0
            if dec_list:
                counts = {}
                for d in dec_list:
                    counts[d] = counts.get(d, 0) + 1
                best_n = max(counts.values())
                dec_t = max(d for d, n in counts.items() if n == best_n)
            dec = max(dec_a, dec_t) if dec_list else dec_a
        else:
            continue
        tol_pos = max(1.2, 0.012 * mp.get("span", fx.doc.w * 0.25))
        for idx, tk in enumerate(ticks):
            k = idx + 1
            raw = c0 + a * k
            exp_val = math.floor(raw * (10 ** dec) + 0.5) / (10 ** dec)
            if abs(exp_val) < 0.5 * (10 ** -dec):
                exp_val = 0.0
            exp_text = f"{exp_val:.{dec}f}"
            norm_t = normalize_ws(tk["text"])
            text_ok = norm_t == exp_text
            if not text_ok and tk["val"] is not None:
                dec_act = len(norm_t.split(".")[1]) if "." in norm_t else 0
                if dec_act <= dec and abs(tk["val"] - exp_val) <= 0.5 * (10 ** -dec) + 1e-9:
                    text_ok = True
            pred_px = A * exp_val + B
            pos_ok = src == "ticks" or abs(tk["cx"] - pred_px) <= tol_pos
            outc = _outside_canvas(fx, tk["el"])
            if text_ok and pos_ok and not outc:
                continue
            problems, fixes = [], []
            if not text_ok:
                old = tk["text"]
                set_text_content(tk["el"], exp_text)
                fx.doc.invalidate()
                problems.append(f"横轴刻度值与数据范围不一致（图中为“{old}”，应为“{exp_text}”）")
                fixes.append(f"将刻度值修正为 {exp_text}")
            if outc:
                problems.append("刻度文字超出画布范围")
            if not pos_ok or outc:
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
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind != "plabel":
            continue
        el = fx.doc.find_text_el(eid)
        if el is None:
            continue
        sample = fx.sample(info["sample"])
        if not sample:
            continue
        peaks = sample.get("peaks") or []
        j = info["peak"]
        if not (1 <= j <= len(peaks)):
            continue
        try:
            theta = float(peaks[j - 1])
        except (TypeError, ValueError):
            continue
        exp_text = f"{round_half_up_1(theta):.1f}"
        ti = extract_text(fx.doc, el)
        plain_c, styles_c = core_text_styles(ti)
        if plain_c != exp_text:
            old = normalize_ws(ti["plain"])
            set_text_content(el, exp_text)
            fx.doc.invalidate()
            fx.flag(eid, f"峰位标签值与 data.json 不一致（图中为“{old}”，应为 {exp_text}）",
                    f"修正为 {exp_text}")
            fx.bump(eid)
        elif any(st != "normal" for st in styles_c):
            set_text_content(el, exp_text)
            fx.doc.invalidate()
            fx.flag(eid, "峰位标签文本样式异常", f"规范为 {exp_text}")
            fx.bump(eid)
        geo = None
        for p in ("a", "b"):
            mp = fx.mappings.get(p)
            if not mp:
                continue
            pts = main_pts(fx, p, info["sample"])
            if not pts:
                continue
            xr = fx.panel_range(p)
            if xr and not (xr[0] - 1e-6 <= theta <= xr[1] + 1e-6):
                continue
            px = mp["A"] * theta + mp["B"]
            lim = None
            for jj, pv in enumerate(peaks, 1):
                if jj == j:
                    continue
                try:
                    ot = float(pv)
                except (TypeError, ValueError):
                    continue
                if xr and not (xr[0] - 1e-6 <= ot <= xr[1] + 1e-6):
                    continue
                d = abs(mp["A"] * ot + mp["B"] - px)
                if d > 0.05 and (lim is None or d < lim):
                    lim = 0.45 * d
            py = _peak_top_y(pts, px, lim)
            if py is None:
                continue
            geo = (p, px, py, mp.get("span", fx.doc.w * 0.25))
            break
        if not geo:
            continue
        p, px, py, span = geo
        bb = text_bbox(fx.doc, el)
        cx = 0.5 * (bb["x0"] + bb["x1"])
        entries.append({"eid": eid, "el": el, "theta": theta, "px": px, "peak_y": py,
                        "cx": cx, "baseline_y": bb["anchor_pt"][1], "anchor": bb["anchor"],
                        "fs": bb["fs"], "tol_x": max(1.2, 0.02 * span)})
    gaps = []
    for e in entries:
        g = e["peak_y"] - e["baseline_y"]
        if 0.10 * e["fs"] < g < 6.0 * e["fs"]:
            gaps.append(g)
    gap_ref = median(gaps)
    for e in entries:
        if gap_ref is None or gap_ref < 0.15 * e["fs"]:
            gap_ref = 0.6 * e["fs"]
        bad_anchor = e["anchor"] != "middle"
        bad_x = abs(e["cx"] - e["px"]) > e["tol_x"]
        g = e["peak_y"] - e["baseline_y"]
        bad_y = not (0.12 * e["fs"] <= g <= 6.0 * e["fs"]
                     and abs(g - gap_ref) <= max(0.45 * gap_ref, 1.4))
        outc = _outside_canvas(fx, e["el"])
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
            set_prop(fx.doc, e["el"], "text-anchor", "middle")
        place_text_abs(fx.doc, e["el"], e["px"], e["peak_y"] - gap_ref)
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
                        "fs": bb["fs"], "gap": right_y - baseline_y,
                        "tol_x": max(2.0, 0.06 * span)})
    gaps = [e["gap"] for e in entries if 0.10 * e["fs"] < e["gap"] < 6.0 * e["fs"]]
    gap_ref = median(gaps)
    for e in entries:
        if gap_ref is None or gap_ref < 0.1 * e["fs"]:
            gap_ref = 0.6 * e["fs"]
        bad_anchor = e["anchor"] != "end"
        bad_x = abs(e["right_edge"] - e["right_x"]) > e["tol_x"]
        bad_y = not (0.12 * e["fs"] <= e["gap"] <= 6.0 * e["fs"]
                     and abs(e["gap"] - gap_ref) <= max(0.5 * gap_ref, 1.6))
        outc = _outside_canvas(fx, e["el"])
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
            set_prop(fx.doc, e["el"], "text-anchor", "end")
        place_text_abs(fx.doc, e["el"], e["right_x"], e["right_y"] - gap_ref)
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


def check_sticks(fx):
    mp = fx.mappings.get("a")
    if not mp:
        return
    A, B = mp["A"], mp["B"]
    xr = fx.panel_range("a")
    groups = []
    for i in range(1, len(fx.samples) + 1):
        eid = f"sticks-{i}"
        if eid not in fx.doc.ids:
            continue
        sample = fx.sample(i)
        card = sample.get("card") if isinstance(sample, dict) else None
        if not isinstance(card, dict):
            continue
        try:
            theta = [float(v) for v in (card.get("two_theta") or [])]
            inten = [float(v) for v in (card.get("intensity") or [])]
        except (TypeError, ValueError):
            continue
        if not theta or len(theta) != len(inten):
            continue
        lines = [sh for sh in fx.doc.find_shapes(eid, tags=("line",))]
        if not lines:
            fx.notes.append(f"{eid}: 非 <line> 竖线，仅检查颜色")
            continue
        items = []
        for ln in lines:
            m = fx.doc.matrix(ln)
            p1 = mat_apply(m, to_float(ln.get("x1"), 0.0), to_float(ln.get("y1"), 0.0))
            p2 = mat_apply(m, to_float(ln.get("x2"), 0.0), to_float(ln.get("y2"), 0.0))
            items.append({"ln": ln, "x": 0.5 * (p1[0] + p2[0]),
                          "ytop": min(p1[1], p2[1]), "ybot": max(p1[1], p2[1])})
        items.sort(key=lambda it: it["x"])
        idx_in = [k for k, t in enumerate(theta)
                  if xr is None or (xr[0] - 1e-6 <= t <= xr[1] + 1e-6)]
        if len(items) == len(theta):
            sel = list(range(len(theta)))
        elif len(items) == len(idx_in):
            sel = idx_in
        else:
            fx.notes.append(f"{eid}: 竖线数量 {len(items)} 与 card 峰数 {len(theta)} 无法对应，仅检查颜色")
            continue
        dth = [theta[k] for k in sel]
        dint = [inten[k] for k in sel]
        ybase = median([it["ybot"] for it in items])
        imax = max(dint) if dint else 0
        if imax <= 0:
            continue
        slopes = [(ybase - it["ytop"]) / di for it, di in zip(items, dint) if di > 0]
        groups.append({"eid": eid, "items": items, "th": dth, "int": dint,
                       "ybase": ybase, "slope": median(slopes) or 0.0})
    if not groups:
        return
    slopes = [g["slope"] for g in groups if g["slope"] > 0]
    if not slopes:
        return
    canon_slope = median(slopes)
    canon_base = median([g["ybase"] for g in groups])
    base_spread = max(abs(g["ybase"] - canon_base) for g in groups)
    plot_h = abs(canon_slope * max(max(g["int"]) for g in groups))
    tol_y_base = max(2.0, 0.25 * plot_h)
    tol_y = max(1.2, 0.12 * plot_h) if plot_h else 1.5
    tol_x = max(1.0, 0.012 * mp.get("span", fx.doc.w * 0.25))
    for g in groups:
        use_base = canon_base if base_spread <= tol_y_base else g["ybase"]
        use_slope = canon_slope if len(groups) > 1 else g["slope"]
        problems, fixes = [], []
        for it, t, di in zip(g["items"], g["th"], g["int"]):
            exp_x = A * t + B
            exp_top = use_base - di * use_slope
            exp_bot = use_base
            dx = abs(it["x"] - exp_x)
            dy = max(abs(it["ytop"] - exp_top), abs(it["ybot"] - exp_bot))
            if dx <= tol_x and dy <= tol_y:
                continue
            ln = it["ln"]
            inv = mat_inv(fx.doc.matrix(ln))
            lx, ly_top = mat_apply(inv, exp_x, exp_top)
            _, ly_bot = mat_apply(inv, exp_x, exp_bot)
            top_first = to_float(ln.get("y1"), 0.0) <= to_float(ln.get("y2"), 0.0)
            ln.set("x1", fmt_num(lx))
            ln.set("x2", fmt_num(lx))
            ln.set("y1", fmt_num(ly_top if top_first else ly_bot))
            ln.set("y2", fmt_num(ly_bot if top_first else ly_top))
            if dx > tol_x:
                problems.append(f"卡片竖线 x 坐标与 card.two_theta 不一致（图中 {fmt_num(it['x'], 2)}，应为 {fmt_num(exp_x, 2)}）")
            if dy > tol_y:
                problems.append("卡片竖线高度或基线位置与 card.intensity 不一致")
            fixes.append("按 card.two_theta 与相对强度重新定位竖线")
        if problems:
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
    mp = fx.mappings.get("a")
    xr = fx.panel_range("a")
    if not mp or not xr:
        return
    A, B = mp["A"], mp["B"]
    ax0, ax1 = A * xr[0] + B, A * xr[1] + B
    if ax1 - ax0 < 1.0:
        return
    info = {}
    for eid in fx.order:
        kind, sinfo = role_of(eid)
        if kind != "card":
            continue
        i = sinfo["sample"]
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
        dy = max(0.0, bb["y0"] - sb[3], sb[1] - bb["y1"])
        info[i] = {"eid": eid, "el": el, "ax": bb["anchor_pt"][0], "ay": bb["anchor_pt"][1],
                   "fs": bb["fs"], "sb": sb, "dy": dy}
    if len(info) < 2:
        return
    refs = [d for d in info.values() if d["dy"] <= 1.0 * d["fs"]]
    if not refs:
        return
    ref = min(refs, key=lambda d: d["dy"])
    u_ref = (ref["ax"] - ax0) / (ax1 - ax0)
    below = ref["ay"] >= 0.5 * (ref["sb"][1] + ref["sb"][3])
    off_y = ref["ay"] - (ref["sb"][3] if below else ref["sb"][1])
    for i in sorted(info):
        d = info[i]
        if d["dy"] <= max(2.0 * d["fs"], ref["dy"] + 1.5 * d["fs"]):
            continue
        exp_x = ax0 + u_ref * (ax1 - ax0)
        exp_y = (d["sb"][3] if below else d["sb"][1]) + off_y
        dx, dy = exp_x - d["ax"], exp_y - d["ay"]
        if abs(dx) < 1.0 and abs(dy) < 1.0:
            continue
        anchor = text_bbox(fx.doc, d["el"])["anchor_pt"]
        shift_text_abs(fx.doc, d["el"], dx, dy)
        fx.doc.invalidate()
        fx.flag(d["eid"], "卡片名称位置偏离所属卡片竖线（疑似被移位）",
                "移回所属卡片竖线旁的规范位置")
        fx.bump(d["eid"])



# --------------------------------------------------------------------------
# global geometry: canvas bounds, text overlap and text-over-line
# --------------------------------------------------------------------------

def _core(box, fw=0.18, fh=0.22):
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
    for eid in fx.order:
        kind, info = role_of(eid)
        if kind not in ("curve", "sticks", "leghandle"):
            continue
        for sh in fx.doc.find_shapes(eid):
            for pl in shape_polylines(fx.doc, sh):
                if len(pl) >= 2:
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


def geometry_pass(fx):
    d = fx.doc
    cx0, cy0, cx1, cy1 = fx.canvas()
    ents = _text_entries(fx)
    obs = _obstacles(fx)
    margin = 0.4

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
            dx = (cx0 + margin) - bx0
        elif bx1 > cx1 - margin:
            dx = (cx1 - margin) - bx1
        if by0 < cy0 + margin:
            dy = (cy0 + margin) - by0
        elif by1 > cy1 - margin:
            dy = (cy1 - margin) - by1
        if dx or dy:
            shift_ent(ent, dx, dy)
            fx.flag(ent["eid"], "文字超出画布范围", "平移回画布边界内")
            fx.bump(ent["eid"])

    def box_ok(box, self_eid):
        if box[0] < cx0 + 0.3 or box[1] < cy0 + 0.3 or box[2] > cx1 - 0.3 or box[3] > cy1 - 0.3:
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
                moved = try_shift(ent)
                fx.flag(ent["eid"], "文字与曲线或线条重叠（压线）",
                        "微移到最近的无重叠位置" if moved else "调整位置以消除压线")
                fx.bump(ent["eid"])
                changed = True
        for a_idx in range(len(ents)):
            for b_idx in range(a_idx + 1, len(ents)):
                a, b = ents[a_idx], ents[b_idx]
                if not boxes_overlap(a["box"], b["box"], 0.22):
                    continue
                cul, oth = (a, b) if _culprit_score(fx, a) >= _culprit_score(fx, b) else (b, a)
                moved = try_shift(cul)
                fx.flag(cul["eid"], f"文字与 {oth['eid']} 重叠（压字）",
                        "微移到最近的无重叠位置" if moved else "调整位置以消除重叠")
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
    ppm = int(round(dpi / 0.0254))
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


def render_std_png(doc, out_path, width_cm, dpi):
    ppm = int(round(dpi / 0.0254))
    width_cm = width_cm or 8.3
    W = max(1, int(round(width_cm / 2.54 * dpi)))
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


def export_png(pkg_dir, svg_path, out_png, width_cm, doc):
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
                                    cwd=str(pkg_dir), capture_output=True, timeout=60)
            except Exception as exc:  # noqa: BLE001
                attempts.append(f"tool error {type(exc).__name__}")
                continue
            info = png_info(out_png) if out_png.is_file() else None
            if info:
                ok, why = _png_conforms(info, width_cm)
                if ok:
                    return {"method": f"package-tool:{tool.name}", "info": info, "attempts": attempts}
                if info.get("width"):
                    eff = info["width"] / (width_cm / 2.54)
                    if eff >= TARGET_DPI - 1.0 and abs(info["width"] / TARGET_DPI * 2.54 - width_cm) <= max(0.08, 0.01 * width_cm):
                        set_png_dpi(out_png, TARGET_DPI)
                        return {"method": f"package-tool+phys:{tool.name}",
                                "info": png_info(out_png), "attempts": attempts}
                attempts.append(f"tool output not conforming: {why}")
            else:
                attempts.append(f"tool produced no PNG (exit {cp.returncode})")
        if out_png.is_file():
            try:
                out_png.unlink()
            except OSError:
                pass
    try:
        import fitz  # type: ignore
        fdoc = fitz.open(str(svg_path))
        pix = fdoc[0].get_pixmap(dpi=TARGET_DPI)
        pix.save(str(out_png))
        set_png_dpi(out_png, TARGET_DPI)
        info = png_info(out_png)
        ok, why = _png_conforms(info, width_cm, tol_cm=max(0.08, 0.01 * width_cm))
        if ok:
            return {"method": "pymupdf-fallback", "info": info, "attempts": attempts}
        attempts.append("pymupdf output not conforming: " + why)
    except Exception as exc:  # noqa: BLE001
        attempts.append(f"pymupdf unavailable: {type(exc).__name__}")
    try:
        render_std_png(doc, out_png, width_cm, TARGET_DPI)
        return {"method": "stdlib-fallback", "info": png_info(out_png), "attempts": attempts}
    except Exception as exc:  # noqa: BLE001
        attempts.append(f"stdlib renderer failed: {type(exc).__name__}: {exc}")
    return {"method": None, "info": None, "attempts": attempts}


# --------------------------------------------------------------------------
# command line entry point
# --------------------------------------------------------------------------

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

    doc = SvgDoc(svg_path)
    fx = Fixer(doc, data, style)
    fx.check_panels_and_axes()
    fx.check_fonts()
    check_cards_legends(fx)
    fx.fix_sample_colors()
    prepare_curves(fx)
    infer_mappings(fx)
    check_ticks(fx)
    check_names(fx)
    check_plabels(fx)
    check_sticks(fx)
    check_card_home(fx)
    geometry_pass(fx)
    issues = build_issues(fx)

    png_issue = check_input_png(pkg / "figure.png", fx.width_cm)
    if png_issue:
        issues.append({"element": "figure.png", "problem": png_issue["problem"], "fix": png_issue["fix"]})

    out.mkdir(parents=True, exist_ok=True)
    out_svg = out / "figure.svg"
    out_png = out / "figure.png"
    out_issues = out / "issues.json"
    write_svg(doc, out_svg)
    exp = export_png(pkg, out_svg, out_png, fx.width_cm, doc)
    payload = json.dumps(issues, ensure_ascii=False, indent=2) + "\n"
    out_issues.write_text(payload, encoding="utf-8", newline="\n")
    summary = {
        "status": "ok" if exp.get("method") else "partial",
        "version": VERSION,
        "width_cm": fx.width_cm,
        "issues_count": len(issues),
        "issue_elements": [it["element"] for it in issues],
        "png_method": exp.get("method"),
        "png": {k: exp["info"].get(k) for k in ("width", "height", "dpi")} if exp.get("info") else None,
        "notes": fx.notes,
        "attempts": exp.get("attempts", []),
    }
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
    if not args.quiet:
        print(json.dumps(summary, ensure_ascii=False))
    if summary["status"] != "ok":
        print("fix_figure.py: warning: PNG export fell back or failed: "
              + "; ".join(summary.get("attempts", [])), file=sys.stderr)
        out_png = Path(args.output_dir) / "figure.png"
        return 0 if out_png.is_file() else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
