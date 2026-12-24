"""curve_core.py -- deterministic curve/bar chart digitization (stdlib only).

Input : raster chart image (PNG/JPEG via imgio) + meta.json
Output: data.csv (series,x,y), figure.svg (editable vector), result.json

Pipeline:
  meta aliases -> plot box (detected frame or meta) -> tick marks along the
  frame -> pixel/value calibration (linear, log, log2, ln, height ratio) ->
  exclusive per-series colour masks -> line tracing / bar clustering ->
  CSV + SVG redraw from recovered values + self verification + result.json.
"""
import bisect
import json
import math
import os
import re
from xml.sax.saxutils import escape as _xml_escape

try:
    from imgio import ImageError, load_image
except ImportError:  # pragma: no cover - package style import
    from .imgio import ImageError, load_image


class CalibrationError(Exception):
    """Raised when an axis value cannot be transformed or calibrated."""


# ---------------------------------------------------------------------------
# basic parsing helpers
# ---------------------------------------------------------------------------

_NAMED_COLORS = {
    'black': (0, 0, 0), 'white': (255, 255, 255), 'red': (255, 0, 0), 'green': (0, 128, 0),
    'blue': (0, 0, 255), 'orange': (255, 165, 0), 'purple': (128, 0, 128), 'brown': (165, 42, 42),
    'pink': (255, 192, 203), 'gray': (128, 128, 128), 'grey': (128, 128, 128), 'olive': (128, 128, 0),
    'cyan': (0, 255, 255), 'magenta': (255, 0, 255), 'yellow': (255, 255, 0), 'navy': (0, 0, 128),
    'teal': (0, 128, 128), 'maroon': (128, 0, 0), 'lime': (0, 255, 0), 'aqua': (0, 255, 255),
    'gold': (255, 215, 0), 'silver': (192, 192, 192), 'crimson': (220, 20, 60),
    'darkred': (139, 0, 0), 'darkblue': (0, 0, 139), 'darkgreen': (0, 100, 0),
    'darkorange': (255, 140, 0), 'steelblue': (70, 130, 180), 'skyblue': (135, 206, 235),
    'tab:blue': (31, 119, 180), 'tab:orange': (255, 127, 14), 'tab:green': (44, 160, 44),
    'tab:red': (214, 39, 40), 'tab:purple': (148, 103, 189), 'tab:brown': (140, 86, 75),
    'tab:pink': (227, 119, 194), 'tab:gray': (127, 127, 127), 'tab:olive': (188, 189, 34),
    'tab:cyan': (23, 190, 207),
}
_CSS_HEX = (
    'aliceblue:f0f8ff,antiquewhite:faebd7,aquamarine:7fffd4,azure:f0ffff,beige:f5f5dc,bisque:ffe4c4,blanchedalmond:ffebcd,blueviolet:8a2be2,burlywood:deb887,cadetblue:5f9ea0,chartreuse:7fff00,chocolate:d2691e,coral:ff7f50,cornflowerblue:6495ed,cornsilk:fff8dc,darkcyan:008b8b,darkgoldenrod:b8860b,darkgray:a9a9a9,darkkhaki:bdb76b,darkmagenta:8b008b,darkolivegreen:556b2f,darkorchid:9932cc,darksalmon:e9967a,darkseagreen:8fbc8f,darkslateblue:483d8b,darkslategray:2f4f4f,darkturquoise:00ced1,darkviolet:9400d3,deeppink:ff1493,deepskyblue:00bfff,dimgray:696969,dodgerblue:1e90ff,firebrick:b22222,floralwhite:fffaf0,forestgreen:228b22,fuchsia:ff00ff,gainsboro:dcdcdc,ghostwhite:f8f8ff,goldenrod:daa520,greenyellow:adff2f,honeydew:f0fff0,hotpink:ff69b4,indianred:cd5c5c,indigo:4b0082,ivory:fffff0,khaki:f0e68c,lavender:e6e6fa,lavenderblush:fff0f5,lawngreen:7cfc00,lemonchiffon:fffacd,lightblue:add8e6,lightcoral:f08080,lightcyan:e0ffff,lightgoldenrodyellow:fafad2,lightgray:d3d3d3,lightgreen:90ee90,lightpink:ffb6c1,lightsalmon:ffa07a,lightseagreen:20b2aa,lightskyblue:87cefa,lightslategray:778899,lightsteelblue:b0c4de,lightyellow:ffffe0,limegreen:32cd32,linen:faf0e6,mediumaquamarine:66cdaa,mediumblue:0000cd,mediumorchid:ba55d3,mediumpurple:9370db,mediumseagreen:3cb371,mediumslateblue:7b68ee,mediumspringgreen:00fa9a,mediumturquoise:48d1cc,mediumvioletred:c71585,midnightblue:191970,mintcream:f5fffa,mistyrose:ffe4e1,moccasin:ffe4b5,navajowhite:ffdead,oldlace:fdf5e6,olivedrab:6b8e23,orangered:ff4500,orchid:da70d6,palegoldenrod:eee8aa,palegreen:98fb98,paleturquoise:afeeee,palevioletred:db7093,papayawhip:ffefd5,peachpuff:ffdab9,peru:cd853f,plum:dda0dd,powderblue:b0e0e6,rebeccapurple:663399,rosybrown:bc8f8f,royalblue:4169e1,saddlebrown:8b4513,salmon:fa8072,sandybrown:f4a460,seagreen:2e8b57,seashell:fff5ee,sienna:a0522d,slateblue:6a5acd,slategray:708090,snow:fffafa,springgreen:00ff7f,tomato:ff6347,turquoise:40e0d0,violet:ee82ee,wheat:f5deb3,whitesmoke:f5f5f5,yellowgreen:9acd32')
for _it in _CSS_HEX.split(','):
    _nm, _hx = _it.split(':')
    if _nm not in _NAMED_COLORS:
        _NAMED_COLORS[_nm] = (int(_hx[0:2], 16), int(_hx[2:4], 16), int(_hx[4:6], 16))
for _nm in list(_NAMED_COLORS):
    if 'gray' in _nm and _nm.replace('gray', 'grey') not in _NAMED_COLORS:
        _NAMED_COLORS[_nm.replace('gray', 'grey')] = _NAMED_COLORS[_nm]


def _norm_key(key):
    return re.sub(r'[\s_\-]+', '', str(key)).strip().lower()


def _norm_dict(obj):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out[_norm_key(k)] = v
    return out


def _first(d, keys, default=None):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def color_hex(rgb):
    return '#%02x%02x%02x' % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def _col_dist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def parse_color(raw):
    """Parse '#rgb', '#rrggbb', 'rgb(r,g,b)', [r,g,b], or a common colour name."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, dict):
        dn = _norm_dict(raw)
        for k in ('hex', 'value', 'color', 'colour', 'rgb'):
            if k in dn:
                c = parse_color(dn[k])
                if c is not None:
                    return c
        rv = parse_number(_first(dn, ('r', 'red')))
        gv = parse_number(_first(dn, ('g', 'green')))
        bv = parse_number(_first(dn, ('b', 'blue')))
        if rv is not None and gv is not None and bv is not None:
            return parse_color([rv, gv, bv])
        return None
    if isinstance(raw, (list, tuple)):
        try:
            vals = [float(v) for v in raw[:3]]
        except (TypeError, ValueError):
            return None
        if len(vals) != 3:
            return None
        if min(vals) >= 0.0 and max(vals) <= 1.0:
            vals = [v * 255.0 for v in vals]
        if min(vals) < 0.0 or max(vals) > 255.0:
            return None
        return (int(round(vals[0])), int(round(vals[1])), int(round(vals[2])))
    if isinstance(raw, int):
        return ((raw >> 16) & 255, (raw >> 8) & 255, raw & 255)
    if not isinstance(raw, str):
        return None
    s = raw.strip().lower()
    if not s:
        return None
    m = re.fullmatch(r'(?:tab10|tab|c)[:_\- ]?(\d)', s)
    if m:
        s = ('tab:blue', 'tab:orange', 'tab:green', 'tab:red', 'tab:purple', 'tab:brown',
             'tab:pink', 'tab:gray', 'tab:olive', 'tab:cyan')[int(m.group(1))]
    if s in _NAMED_COLORS:
        return _NAMED_COLORS[s]
    m = re.fullmatch(r'#([0-9a-f]{3,8})', s)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = ''.join(ch * 2 for ch in h)
        if len(h) == 8:
            h = h[:6]
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        return None
    m = re.fullmatch(r'0x([0-9a-f]{6})', s)
    if m:
        h = m.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = re.fullmatch(r'rgba?\(([^)]+)\)', s)
    if m:
        parts = [q for q in re.split(r'[,\s/]+', m.group(1).strip()) if q]
        if len(parts) >= 3:
            try:
                vals = [float(p) for p in parts[:3]]
            except ValueError:
                return None
            if max(vals) > 1.0 and '%' in m.group(1):
                vals = [v * 255.0 / 100.0 for v in vals]
            return parse_color(vals)
        return None
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)', s)
    if m:
        return parse_color([float(m.group(1)), float(m.group(2)), float(m.group(3))])
    return None


def _num_simple(s):
    s = s.strip()
    if not s:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


_SUP_MAP = {
    '⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4',
    '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9',
    '⁺': '+', '⁻': '-', '⁼': '=', '⁽': '(', '⁾': ')',
}


def _decode_superscript(s):
    """Turn unicode superscript runs into caret exponents: '10⁻³' -> '10^(-3)'."""
    out = []
    found = False
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in _SUP_MAP:
            j = i
            exp = []
            while j < n and s[j] in _SUP_MAP:
                exp.append(_SUP_MAP[s[j]])
                j += 1
            out.append('^(' + ''.join(exp) + ')')
            i = j
            found = True
        else:
            out.append(ch)
            i += 1
    return ''.join(out), found


def parse_number(raw):
    """Parse a number from int/float or a string.

    Handles commas, percent / per-mille, unicode minus signs, superscript
    exponents ('10⁻³', '1.5×10⁻²'), caret exponents
    ('10^3', '1.2x10^-3'), 'e' notation, fractions ('3/4') and 'k' suffix.
    """
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v if math.isfinite(v) else None
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    for ch in ('−', '–', '—', '－'):
        s = s.replace(ch, '-')
    s = s.replace(' ', '').replace(' ', '').replace(' ', '').replace(' ', '')
    if not s:
        return None
    mult = 1.0
    if s.endswith('%'):
        s = s[:-1]
    elif s.endswith('‰'):
        s = s[:-1]
        mult = 0.001
    if not s:
        return None
    if '$' in s or '{' in s or '}' in s or chr(92) in s:
        s = s.replace('$', '')
        bs = chr(92)
        for tok in ('mathregular', 'mathrm', 'mathit', 'text', 'rm', 'bf', 'displaystyle', 'mathsf'):
            s = s.replace(bs + tok, '')
        for tok in ('times', 'cdot', 'ast'):
            s = s.replace(bs + tok, 'x')
        s = s.replace('{', '').replace('}', '')
    s, _had_sup = _decode_superscript(s)
    s = s.replace('×', 'x').replace('⋅', 'x').replace('·', 'x').replace('*', 'x')
    s = s.replace(',', '')
    v = _num_simple(s)
    if v is None:
        m = re.fullmatch(r'([+-]?(?:\d+\.?\d*|\.\d+)?)x?10\^?\(?([+-]?\d+(?:\.\d+)?)\)?', s)
        if m:
            mant = m.group(1)
            ev = _num_simple(m.group(2))
            if mant in ('', '+', '-'):
                mv = -1.0 if mant == '-' else 1.0
            else:
                mv = _num_simple(mant)
            if mv is not None and ev is not None and abs(ev) <= 300:
                v = mv * (10.0 ** ev)
    if v is None and '/' in s:
        a, _, b = s.partition('/')
        va = _num_simple(a)
        vb = _num_simple(b)
        if va is not None and vb not in (None, 0.0) and mult == 1.0:
            return va / vb
        return None
    if v is None and s.lower().endswith('k'):
        base = _num_simple(s[:-1])
        if base is not None:
            v = base * 1000.0
    if v is None or not math.isfinite(v):
        return None
    return v * mult


def fmt_num(value, sig=6):
    """Plain decimal for ordinary magnitudes, compact %g for extreme ones."""
    if value is None:
        return ''
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(f):
        return ''
    if f == 0.0:
        return '0'
    a = abs(f)
    if 1e-4 <= a < 1e7:
        digits = sig - 1 - int(math.floor(math.log10(a)))
        digits = max(0, min(12, digits))
        s = '%.*f' % (digits, f)
    else:
        s = '%.*g' % (sig, f)
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    if s in ('', '-0'):
        s = '0'
    return s


def _load_json(path):
    with open(path, 'rb') as fh:
        raw = fh.read()
    last = None
    for enc in ('utf-8-sig', 'utf-16', 'latin-1'):
        try:
            return json.loads(raw.decode(enc))
        except Exception as exc:
            last = exc
    raise last


def _esc(text):
    return _xml_escape(str(text), {'"': '&quot;'})


# ---------------------------------------------------------------------------
# meta.json parsing (tolerant to field aliases)
# ---------------------------------------------------------------------------

_AXIS_ALIASES = {
    'x': ('xaxis', 'xaxes', 'x', 'axisx', '横轴', 'x轴', 'x坐标轴', 'horizontalaxis', 'abscissa'),
    'y': ('yaxis', 'yaxes', 'y', 'axisy', '纵轴', 'y轴', 'y坐标轴', 'verticalaxis', 'ordinate'),
}


def parse_ticks(raw):
    """Return (values, labels, categorical). Strings that are not numbers become ordinals."""
    if raw is None:
        return [], None, False
    if isinstance(raw, dict):
        d = _norm_dict(raw)
        vals_raw = _first(d, ('values', 'ticks', 'tickvalues', 'ticknumbers', 'pos', 'positions'))
        labs_raw = _first(d, ('labels', 'ticklabels', 'ticknames', 'texts', 'names'))
        if vals_raw is None and labs_raw is None and raw:
            mp_vals = []
            mp_labs = []
            for k, v in raw.items():
                num = parse_number(k)
                if num is None:
                    continue
                mp_vals.append(num)
                mp_labs.append(str(v) if v is not None else None)
            if mp_vals:
                order = sorted(range(len(mp_vals)), key=lambda i: mp_vals[i])
                values = [mp_vals[i] for i in order]
                labels = [mp_labs[i] for i in order]
                if all(x is not None for x in labels) and len(set(labels)) == len(labels):
                    return values, labels, any(parse_number(x) is None for x in labels)
                return values, None, False
        values, labels, _ = parse_ticks(vals_raw) if vals_raw is not None else ([], None, False)
        if labs_raw is not None:
            if isinstance(labs_raw, str):
                labels = [p.strip() for p in re.split(r'[;；|\n]+', labs_raw) if p.strip()]
            elif isinstance(labs_raw, (list, tuple)):
                labels = [str(x) for x in labs_raw]
            else:
                labels = [str(labs_raw)]
        has_lab = bool(labels)
        categorical = False
        for lab in (labels or []):
            if parse_number(lab) is None:
                categorical = True
                break
        return values, (labels if has_lab else None), categorical
    if isinstance(raw, str):
        raw = [p.strip() for p in re.split(r'[;；|\n]+', raw) if p.strip()]
    if not isinstance(raw, (list, tuple)):
        num = parse_number(raw)
        if num is None:
            return [], None, False
        return [num], None, False
    values = []
    labels = []
    ordinals = 0
    for item in raw:
        if isinstance(item, bool):
            continue
        if isinstance(item, dict):
            dd = _norm_dict(item)
            num = None
            for k in ('value', 'val', 'x', 'y', 'pos', 'position', 'tick'):
                if k in dd:
                    num = parse_number(dd[k])
                    if num is not None:
                        break
            lab = None
            for k in ('label', 'text', 'name', 'ticklabel'):
                if k in dd and dd[k] is not None:
                    lab = str(dd[k])
                    break
            if num is None and lab is not None:
                num = parse_number(lab)
            if num is None and lab is not None:
                values.append(float(ordinals))
                labels.append(lab)
                ordinals += 1
            elif num is not None:
                values.append(num)
                labels.append(lab)
        elif isinstance(item, (int, float)):
            values.append(float(item))
            labels.append(None)
        elif isinstance(item, str):
            num = parse_number(item)
            if num is not None:
                values.append(num)
                labels.append(item.strip())
            else:
                values.append(float(ordinals))
                labels.append(item.strip())
                ordinals += 1
    if not values:
        return [], None, False
    has_labels = any(lab is not None for lab in labels)
    labs = None
    if has_labels or ordinals:
        labs = [lab if lab is not None else fmt_num(v) for lab, v in zip(labels, values)]
    categorical = ordinals > 0
    if not categorical and labs:
        for lab in labs:
            if parse_number(lab) is None:
                categorical = True
                break
    return values, labs, categorical


def _classify_scale(raw, axis_norm, tag=''):
    log_flag = False
    for flag in ('log', 'islog', 'logscale'):
        if isinstance(axis_norm.get(flag), bool) and axis_norm.get(flag):
            log_flag = True
    s = ''
    if isinstance(raw, str):
        s = raw.strip().lower()
    elif isinstance(raw, dict):
        d = _norm_dict(raw)
        s = str(_first(d, ('type', 'name', 'scale'), '')).lower()
    if s in ('true', '1') and log_flag:
        s = 'log'
    if 'log2' in s or 'log_2' in s or 'logbase2' in s:
        return 'log2'
    if s in ('ln', 'loge', 'natural_log', 'naturallog', '自然对数'):
        return 'ln'
    if any(t in s for t in ('log', '对数')):
        return 'log'
    if any(t in s for t in ('height', 'ratio', 'percent', 'fraction', 'boxheight', '框高',
                            '高度', '比例', '百分比', 'relative', 'normalized_height', 'normalized', 'relativeheight', 'heightratio', 'boxratio', '归一化', '相对高度')):
        return 'height_ratio'
    if log_flag:
        return 'log'
    return 'linear'


def _parse_range(raw):
    if raw is None:
        return None
    if isinstance(raw, dict):
        d = _norm_dict(raw)
        lo = parse_number(_first(d, ('min', 'vmin', 'lo', 'low', 'start', 'from')))
        hi = parse_number(_first(d, ('max', 'vmax', 'hi', 'high', 'end', 'to')))
    elif isinstance(raw, str):
        nums = re.findall(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', raw.replace('\u2212', '-'))
        if len(nums) < 2:
            return None
        lo, hi = float(nums[0]), float(nums[1])
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        lo = parse_number(raw[0])
        hi = parse_number(raw[1])
        if lo is None or hi is None:
            return None
        lo = float(lo)
        hi = float(hi)
    else:
        return None
    if lo is None or hi is None:
        return None
    lo = float(lo)
    hi = float(hi)
    if lo == hi:
        return None
    return (lo, hi) if hi > lo else (hi, lo)


def _get_axis_dict(meta_n, tag):
    axes = meta_n.get('axes')
    if isinstance(axes, dict):
        an = _norm_dict(axes)
        for k in _AXIS_ALIASES[tag]:
            if isinstance(an.get(k), dict):
                return an[k]
    elif isinstance(axes, (list, tuple)):
        for item in axes:
            if isinstance(item, dict):
                itn = _norm_dict(item)
                nm = str(_first(itn, ('axis', 'name', 'id', 'type', 'which'), '')).lower()
                if tag == 'x' and ('x' in nm or '横' in nm):
                    return item
                if tag == 'y' and ('y' in nm or '纵' in nm):
                    return item
        if len(axes) == 2 and all(isinstance(a, dict) for a in axes):
            return axes[0] if tag == 'x' else axes[1]
    for k in _AXIS_ALIASES[tag]:
        v = meta_n.get(k)
        if isinstance(v, dict):
            return v
    return None


def _ticks_px_from(raw):
    out = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if not isinstance(item, dict):
                continue
            dd = _norm_dict(item)
            for k in ('px', 'pixel', 'xpx', 'ypx', 'tickpx', 'positionpx', 'pixelposition',
                      'pxpos', 'pix', 'tickpos', 'tickposition', 'pixelpos', 'coord', 'pixelcoord'):
                if k in dd:
                    num = parse_number(dd[k])
                    if num is not None:
                        out.append(num)
                    break
    return out


def _parse_axis(meta_n, tag):
    raw = _get_axis_dict(meta_n, tag)
    ad = _norm_dict(raw) if raw is not None else {}

    def pick(names, default=None):
        v = _first(ad, names)
        if v is not None:
            return v
        for n in names:
            key = tag + n
            if key in meta_n and meta_n[key] is not None:
                return meta_n[key]
        return default

    label = pick(('label', 'name', 'title', 'axislabel', 'axisname', 'labeltext', 'text', '名称', '轴名称'), '')
    scale_raw = pick(('scale', 'axistype', 'scaletype', 'type', 'kind', 'mode', '类型', '刻度类型'), 'linear')
    scale = _classify_scale(scale_raw, ad, tag)
    values_raw = pick(('tickvalues', 'tickvals', 'ticknumbers', 'ticknums', 'values', 'ticks', 'ticklist', 'tickarray', '刻度值', '刻度'))
    labels_raw = pick(('ticklabels', 'ticknames', 'labels', 'ticktext', '刻度标签'))
    values = []
    labels = None
    categorical = False
    if values_raw is not None:
        values, labels, categorical = parse_ticks(values_raw)
    if labels_raw is not None:
        if isinstance(labels_raw, (list, tuple)):
            labs2 = [str(x) for x in labels_raw]
        elif isinstance(labels_raw, str):
            labs2 = [p.strip() for p in re.split(r'[;；|\n]+', labels_raw) if p.strip()]
        else:
            labs2 = [str(labels_raw)]
        if values and len(labs2) == len(values):
            labels = labs2
            if not categorical:
                categorical = any(parse_number(lab) is None for lab in labels)
        elif not values:
            values, labels, categorical = parse_ticks(labs2)
    tpx_raw = pick(('tickpx', 'tickspx', 'tickpositionspx', 'tickpixels', 'tickpositions',
                    'pixelticks', 'pxticks', 'tickpixel', 'tickpix', '位置像素'))
    tick_px = []
    if isinstance(tpx_raw, (list, tuple)):
        for item in tpx_raw:
            num = parse_number(item)
            if num is not None:
                tick_px.append(num)
    if not tick_px:
        tick_px = _ticks_px_from(values_raw)
    rng = _parse_range(pick(('range', 'lim', 'limits', 'bounds', 'minmax', '范围')))
    vmin = parse_number(pick(('vmin', 'min', 'low', 'minvalue')))
    vmax = parse_number(pick(('vmax', 'max', 'high', 'maxvalue')))
    if vmin is None and rng is not None:
        vmin = rng[0]
    if vmax is None and rng is not None:
        vmax = rng[1]
    percent = bool(pick(('percent', 'percentage', 'ispercent'), False))
    if not percent and isinstance(scale_raw, str) and any(t in scale_raw.lower() for t in ('percent', '百分比')):
        percent = True
    if not percent and labels:
        pct_labels = sum(1 for lab in labels if str(lab).strip().endswith('%'))
        if pct_labels >= max(1, len(labels) // 2):
            percent = True
    factor = parse_number(pick(('factor', 'scalefactor', 'multiplier')))
    return {'label': str(label) if label is not None else '', 'scale': scale, 'values': values,
            'labels': labels, 'categorical': categorical, 'tick_px': tick_px,
            'vmin': float(vmin) if vmin is not None else None,
            'vmax': float(vmax) if vmax is not None else None,
            'percent': percent, 'factor': factor, 'raw_scale': scale_raw}


def _kind_from_text(raw):
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if not s:
        return None
    if any(t in s for t in ('bar', 'column', 'hist', '柱', '竖棒', '条')):
        return 'bar'
    if any(t in s for t in ('line', 'curve', 'plot', 'polyline', 'step', 'area', '折线', '曲线', '线')):
        return 'line'
    return None


def _norm_loc(raw):
    s = str(raw or '').strip().lower()
    if any(t in s for t in ('右上', 'upperright', 'topright', 'upper right', 'top right')):
        return 'upper right'
    if any(t in s for t in ('左上', 'upperleft', 'topleft', 'upper left', 'top left')):
        return 'upper left'
    if any(t in s for t in ('右下', 'lowerright', 'bottomright', 'lower right', 'bottom right')):
        return 'lower right'
    if any(t in s for t in ('左下', 'lowerleft', 'bottomleft', 'lower left', 'bottom left')):
        return 'lower left'
    if any(t in s for t in ('中右', 'centerright', 'middle right', 'center right')):
        return 'center right'
    if any(t in s for t in ('中左', 'centerleft', 'middle left', 'center left')):
        return 'center left'
    if any(t in s for t in ('center', 'centre', '中')):
        return 'center'
    return 'upper right'


def parse_meta(meta):
    """Normalize meta.json into a spec dict used by the pipeline."""
    if not isinstance(meta, dict):
        raise ValueError('meta.json must contain a JSON object')
    mn = _norm_dict(meta)
    for _pass in range(3):
        hit = False
        for wrap in ('meta', 'task', 'input', 'config', 'metadata', 'chart', 'data', 'payload',
                     'spec', 'figure', 'plot', 'chartmeta', 'content', 'material', 'materials', 'case'):
            inner = mn.get(wrap)
            if isinstance(inner, dict):
                inn = _norm_dict(inner)
                if any(k in inn for k in ('series', 'serieslist', 'axes', 'xaxis', 'yaxis', 'charttype',
                                          'xticks', 'yticks', 'xscale', 'yscale')):
                    merged = dict(mn)
                    merged.update(inn)
                    mn = merged
                    hit = True
                    break
        if not hit:
            break
    title = _first(mn, ('title', 'charttitle', 'chartname', '标题'), '')
    title = str(title) if title is not None else ''
    x = _parse_axis(mn, 'x')
    y = _parse_axis(mn, 'y')
    chart_type_raw = _first(mn, ('charttype', 'plottype', 'graphtype', 'figuretype', 'chartkind', 'plotkind', '图表类型', '图型'), '')
    default_kind = _kind_from_text(chart_type_raw)
    raw_series = _first(mn, ('series', 'serieslist', 'seriesdata', 'dataseries', 'datasets', 'datalist',
                             'plotseries', 'lines', 'bars', 'curves', 'groups', '数据系列', '系列'))
    items = []
    if isinstance(raw_series, dict):
        rsn = _norm_dict(raw_series)
        if any(k in rsn for k in ('name', 'label', 'color', 'colour', 'type', 'kind', 'charttype')):
            items = [dict(raw_series)]
        else:
            for key, val in raw_series.items():
                if isinstance(val, dict):
                    it = dict(val)
                    it.setdefault('name', key)
                    items.append(it)
                elif isinstance(val, (str, list, tuple)):
                    items.append({'name': key, 'color': val})
    elif isinstance(raw_series, (list, tuple)):
        items = list(raw_series)
    colors_pool = _first(mn, ('colors', 'seriescolors', 'palette', 'colours'))
    if not items:
        names = _first(mn, ('seriesnames', 'names', 'serieslabels'))
        if isinstance(names, (list, tuple)):
            for i, nm in enumerate(names):
                it = {'name': str(nm)}
                if isinstance(colors_pool, (list, tuple)) and i < len(colors_pool):
                    it['color'] = colors_pool[i]
                items.append(it)
    series = []
    for idx, raw in enumerate(items):
        if isinstance(raw, str):
            raw = {'name': raw}
        if not isinstance(raw, dict):
            continue
        rn = _norm_dict(raw)
        nm = _first(rn, ('name', 'label', 'series', 'title', 'legend', 'id', 'seriesname', '名称', '系列名'))
        name = str(nm) if nm is not None and str(nm).strip() != '' else 'series-%d' % (idx + 1)
        col_raw = _first(rn, ('color', 'colour', 'hex', 'c', 'linecolor', 'seriescolor', 'colorhex', 'fill', 'fillcolor', 'facecolor', 'edgecolor', 'stroke', 'markercolor', '颜色', '色值'))
        if col_raw is None and isinstance(colors_pool, (list, tuple)) and idx < len(colors_pool):
            col_raw = colors_pool[idx]
        color = parse_color(col_raw)
        kind_raw = _first(rn, ('kind', 'type', 'charttype', 'plottype', 'seriestype', 'chartkind', 'style', 'shape', '类型'))
        ke = _kind_from_text(kind_raw)
        kind = ke or default_kind or 'line'
        series.append({'name': name, 'color_raw': col_raw, 'color': color, 'kind': kind,
                       'kind_explicit': bool(ke or default_kind)})
    if not series:
        nm0 = _first(mn, ('seriesname', 'name', 'label', '曲线名', '系列名'))
        col0 = _first(mn, ('seriescolor', 'color', 'colour'))
        kind0 = _first(mn, ('serieskind', 'kind', 'type'))
        ke0 = _kind_from_text(kind0)
        kind_txt = ke0 or default_kind or 'line'
        series.append({'name': str(nm0) if nm0 else (title or 'series-1'),
                       'color_raw': col0, 'color': parse_color(col0), 'kind': kind_txt,
                       'kind_explicit': bool(ke0 or default_kind)})
    raw_loc = _first(mn, ('legendloc', 'legendposition', 'legendpos', 'legend', '图例位置'), 'upper right')
    if isinstance(raw_loc, dict):
        ld = _norm_dict(raw_loc)
        raw_loc = _first(ld, ('loc', 'position', 'pos', 'place'), 'upper right')
    return {'title': title, 'x': x, 'y': y, 'series': series,
            'legend_loc': _norm_loc(raw_loc), 'chart_type': default_kind or 'line'}


def parse_plot_box(meta, w, h):
    """Optional explicit plot box in meta.json (pixels, or fractions when <= 1)."""
    if not isinstance(meta, dict):
        return None
    mn = _norm_dict(meta)
    raw = _first(mn, ('plotbox', 'axesbox', 'axesrect', 'plotrect', 'box', 'roi', 'plotarea', '绘图框', '绘图区', '坐标框'))
    if raw is None:
        return None
    if isinstance(raw, dict):
        d = _norm_dict(raw)
        l = parse_number(_first(d, ('left', 'x0', 'l')))
        t = parse_number(_first(d, ('top', 'y0', 't')))
        r = parse_number(_first(d, ('right', 'x1', 'r')))
        b = parse_number(_first(d, ('bottom', 'y1', 'b')))
        if None in (l, t, r, b):
            l = parse_number(d.get('xmin'))
            r = parse_number(d.get('xmax'))
            t = parse_number(d.get('ymin'))
            b = parse_number(d.get('ymax'))
        if None in (l, t, r, b):
            return None
        vals = [l, t, r, b]
    elif isinstance(raw, (list, tuple)) and len(raw) >= 4:
        vals = [parse_number(v) for v in raw[:4]]
        if any(v is None for v in vals):
            return None
        l, t, r, b = vals
        vals = [l, t, r, b]
    else:
        return None
    x0, y0, x1, y1 = [float(v) for v in vals]
    if max(x0, y0, x1, y1) <= 1.0:
        x0 *= w
        x1 *= w
        y0 *= h
        y1 *= h
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


# ---------------------------------------------------------------------------
# raster analysis: background, ink, plot frame, tick marks
# ---------------------------------------------------------------------------

def estimate_bg(w, h, rgb):
    """Dominant colour of the image (sampled on a grid + border), usually white."""
    counts = {}
    sums = {}
    sx = max(1, w // 64)
    sy = max(1, h // 64)
    pts = []
    for x in range(0, w, sx):
        pts.append((x, 0))
        pts.append((x, h - 1))
    for y in range(0, h, sy):
        pts.append((0, y))
        pts.append((w - 1, y))
    for y in range(0, h, sy):
        for x in range(0, w, sx):
            pts.append((x, y))
    for (x, y) in pts:
        j = 3 * (y * w + x)
        r = rgb[j]
        g = rgb[j + 1]
        b = rgb[j + 2]
        key = (r >> 4, g >> 4, b >> 4)
        counts[key] = counts.get(key, 0) + 1
        acc = sums.get(key)
        if acc is None:
            sums[key] = [r, g, b, 1]
        else:
            acc[0] += r
            acc[1] += g
            acc[2] += b
            acc[3] += 1
    best_key = None
    best_cnt = -1
    for key, cnt in counts.items():
        if cnt > best_cnt:
            best_cnt = cnt
            best_key = key
    acc = sums[best_key]
    return (int(round(acc[0] / acc[3])), int(round(acc[1] / acc[3])), int(round(acc[2] / acc[3])))


def build_ink(w, h, rgb, bg, thresh=250):
    """Strong-ink mask: pixels far from the background (spines, ticks, text, data)."""
    n = w * h
    ink = bytearray(n)
    br, bgc, bb = bg
    j = 0
    for i in range(n):
        d = abs(rgb[j] - br) + abs(rgb[j + 1] - bgc) + abs(rgb[j + 2] - bb)
        if d > thresh:
            ink[i] = 1
        j += 3
    return ink


def _row_long_runs(ink, w, y, min_len, gap=1):
    runs = []
    base = y * w
    start = -1
    last = -1
    for x in range(w):
        if ink[base + x]:
            if start < 0:
                start = x
            last = x
        elif start >= 0 and x - last > gap:
            if last - start + 1 >= min_len:
                runs.append((start, last))
            start = -1
    if start >= 0 and last - start + 1 >= min_len:
        runs.append((start, last))
    return runs


def _col_long_runs(ink, w, h, x, min_len, gap=1):
    runs = []
    start = -1
    last = -1
    for y in range(h):
        if ink[y * w + x]:
            if start < 0:
                start = y
            last = y
        elif start >= 0 and y - last > gap:
            if last - start + 1 >= min_len:
                runs.append((start, last))
            start = -1
    if start >= 0 and last - start + 1 >= min_len:
        runs.append((start, last))
    return runs


def _merge_lines(cands):
    cands = sorted(cands, key=lambda l: l['pos'])
    merged = []
    for c in cands:
        if merged:
            m = merged[-1]
            if abs(c['pos'] - m['pos']) <= 2.01 and not (c['b'] < m['a'] - 4 or c['a'] > m['b'] + 4):
                n = m['n'] + 1
                m['pos'] = m['pos'] + (c['pos'] - m['pos']) / n
                if 'sf' in m and 'sf' in c:
                    m['sf'] = (m['sf'] * m['n'] + c['sf']) / n
                m['n'] = n
                m['a'] = min(m['a'], c['a'])
                m['b'] = max(m['b'], c['b'])
                m['len'] = m['b'] - m['a'] + 1
                continue
        m2 = dict(c)
        m2['n'] = 1
        merged.append(m2)
    return merged


def _strong_frac_h(strong, w, y, a, b):
    if strong is None:
        return 1.0
    tot = b - a + 1
    if tot <= 0:
        return 0.0
    base = y * w
    cnt = 0
    for x in range(a, b + 1):
        if strong[base + x]:
            cnt += 1
    return cnt / float(tot)


def _strong_frac_v(strong, w, x, a, b):
    if strong is None:
        return 1.0
    tot = b - a + 1
    if tot <= 0:
        return 0.0
    cnt = 0
    for y in range(a, b + 1):
        if strong[y * w + x]:
            cnt += 1
    return cnt / float(tot)


def detect_frame(ink, w, h, strong=None):
    """Locate the plot rectangle from long straight lines (axes spines).

    When a second, stricter ink map (strong = very dark pixels) is supplied,
    candidate borders must be mostly covered by strong ink, so light grey
    grid lines or pastel curves cannot masquerade as spines (falls back to
    the plain ink map when no strong box exists, e.g. JPEG-blurred spines).
    """
    min_h = max(24, int(0.28 * w))
    min_v = max(24, int(0.28 * h))
    hc = []
    for y in range(h):
        for a, b in _row_long_runs(ink, w, y, min_h):
            hc.append({'pos': y + 0.5, 'a': a, 'b': b, 'len': b - a + 1,
                       'sf': _strong_frac_h(strong, w, y, a, b)})
    vc = []
    for x in range(w):
        for a, b in _col_long_runs(ink, w, h, x, min_v):
            vc.append({'pos': x + 0.5, 'a': a, 'b': b, 'len': b - a + 1,
                       'sf': _strong_frac_v(strong, w, x, a, b)})
    hs = _merge_lines(hc)
    vs = _merge_lines(vc)
    hs = sorted(hs, key=lambda l: (-l['len'], l['pos']))[:12]
    vs = sorted(vs, key=lambda l: (-l['len'], l['pos']))[:12]
    tol_px = max(10.0, 0.025 * max(w, h))
    sf_min = 0.45 if strong is not None else 0.0

    def pick_box(min_sf):
        best = None
        for tl in hs:
            if tl.get('sf', 1.0) < min_sf:
                continue
            for bl in hs:
                if bl.get('sf', 1.0) < min_sf:
                    continue
                if bl['pos'] <= tl['pos'] + 12:
                    continue
                for ll in vs:
                    if ll.get('sf', 1.0) < min_sf:
                        continue
                    for rl in vs:
                        if rl.get('sf', 1.0) < min_sf:
                            continue
                        if rl['pos'] <= ll['pos'] + 12:
                            continue
                        ww = rl['pos'] - ll['pos']
                        hh = bl['pos'] - tl['pos']
                        if ww < 0.2 * w or hh < 0.2 * h:
                            continue
                        errs = (abs(tl['a'] - ll['pos']), abs(tl['b'] - rl['pos']),
                                abs(bl['a'] - ll['pos']), abs(bl['b'] - rl['pos']),
                                abs(ll['a'] - tl['pos']), abs(ll['b'] - bl['pos']),
                                abs(rl['a'] - tl['pos']), abs(rl['b'] - bl['pos']))
                        if max(errs) > tol_px:
                            continue
                        score = ww + hh - 0.8 * sum(errs)
                        if best is None or score > best[0]:
                            best = (score, {'left': ll['pos'], 'right': rl['pos'], 'top': tl['pos'],
                                            'bottom': bl['pos'], 'has_top': True, 'has_right': True,
                                            'mode': 'box', 'score': score})
        return best

    def pick_L(min_sf):
        best = None
        for bl in hs:
            if bl.get('sf', 1.0) < min_sf:
                continue
            if bl['len'] < 0.3 * w:
                continue
            for ll in vs:
                if ll.get('sf', 1.0) < min_sf:
                    continue
                if ll['len'] < 0.3 * h:
                    continue
                if abs(bl['a'] - ll['pos']) > tol_px or abs(ll['b'] - bl['pos']) > tol_px:
                    continue
                if bl['b'] <= ll['pos'] + 0.3 * w or ll['a'] >= bl['pos'] - 0.3 * h:
                    continue
                score = bl['len'] + ll['len'] - 0.8 * (abs(bl['a'] - ll['pos']) + abs(ll['b'] - bl['pos']))
                if best is None or score > best[0]:
                    best = (score, {'left': ll['pos'], 'right': float(bl['b']), 'top': float(ll['a']),
                                    'bottom': bl['pos'], 'has_top': False, 'has_right': False,
                                    'mode': 'L', 'score': score})
        return best

    best = pick_box(sf_min)
    if best is None and sf_min > 0.0:
        best = pick_box(0.0)
    if best is not None:
        return best[1]
    best = pick_L(sf_min)
    if best is None and sf_min > 0.0:
        best = pick_L(0.0)
    if best is not None:
        return best[1]
    for min_sf in ([sf_min, 0.0] if sf_min > 0.0 else [0.0]):
        best = None
        for bl in hs:
            if bl.get('sf', 1.0) < min_sf:
                continue
            if bl['len'] >= 0.3 * w and (best is None or bl['len'] > best[0]):
                best = (bl['len'], {'left': float(bl['a']), 'right': float(bl['b']), 'top': None,
                                    'bottom': bl['pos'], 'has_top': False, 'has_right': False,
                                    'mode': 'bottom_only', 'score': bl['len']})
        if best is not None:
            return best[1]
    return {'left': None, 'right': None, 'top': None, 'bottom': None,
            'has_top': False, 'has_right': False, 'mode': 'none', 'score': 0}


def _cluster_ticks(idxs, wts, max_w=6):
    out = []
    cur = []
    for k, i in enumerate(idxs):
        if cur and i - cur[-1][0] > 1:
            out.append(cur)
            cur = []
        cur.append((i, wts[k]))
    if cur:
        out.append(cur)
    centers = []
    strengths = []
    for cl in out:
        if len(cl) > max_w:
            continue
        tot = sum(wt for _, wt in cl)
        if tot <= 0:
            continue
        centers.append(sum((i + 0.5) * wt for i, wt in cl) / tot)
        strengths.append(float(max(wt for _, wt in cl)))
    return centers, strengths


def detect_ticks(ink, w, h, frame, mode='outward'):
    """Detect short tick marks attached to the bottom/left spines.

    Each tick is traced with a contiguous run starting right at the spine, so
    the result does not depend on tick length or tick-label distance.  Besides
    the tick centres the traced ink length ("strength") is returned, which
    separates long major ticks from short minor ticks on log axes.
    """
    res = {'x': [], 'y': [], 'x_w': [], 'y_w': []}
    bottom = frame.get('bottom')
    if bottom is not None:
        yb = int(round(bottom))
        max_run = max(10, min(24, int(0.04 * h) + 2))
        xa = int(math.floor((frame.get('left') if frame.get('left') is not None else 0.0) - 2))
        xb = int(math.ceil((frame.get('right') if frame.get('right') is not None else float(w - 1)) + 2))
        xa = max(0, xa)
        xb = min(w - 1, xb)
        cols = []
        wts = []
        for x in range(xa, xb + 1):
            if mode == 'outward':
                y0 = yb + 1
                dy = 1
            else:
                y0 = yb - 1
                dy = -1
            if y0 < 0 or y0 >= h:
                continue
            if not ink[y0 * w + x]:
                continue
            cnt = 0
            gap = 0
            span = 0
            y = y0
            while 0 <= y < h and span < max_run:
                if ink[y * w + x]:
                    cnt += 1
                    gap = 0
                else:
                    gap += 1
                    if gap >= 2:
                        break
                y += dy
                span += 1
            if cnt >= 2 and span <= max_run:
                cols.append(x)
                wts.append(cnt)
        res['x'], res['x_w'] = _cluster_ticks(cols, wts)
    left = frame.get('left')
    if left is not None:
        xl = int(round(left))
        max_run = max(10, min(24, int(0.04 * w) + 2))
        ya = int(math.floor((frame.get('top') if frame.get('top') is not None else 0.0) - 2))
        yb2 = int(math.ceil((frame.get('bottom') if frame.get('bottom') is not None else float(h - 1)) + 2))
        ya = max(0, ya)
        yb2 = min(h - 1, yb2)
        rows = []
        wts = []
        for y in range(ya, yb2 + 1):
            if mode == 'outward':
                x0 = xl - 1
                dx = -1
            else:
                x0 = xl + 1
                dx = 1
            if x0 < 0 or x0 >= w:
                continue
            if not ink[y * w + x0]:
                continue
            cnt = 0
            gap = 0
            span = 0
            x = x0
            while 0 <= x < w and span < max_run:
                if ink[y * w + x]:
                    cnt += 1
                    gap = 0
                else:
                    gap += 1
                    if gap >= 2:
                        break
                x += dx
                span += 1
            if cnt >= 2 and span <= max_run:
                rows.append(y)
                wts.append(cnt)
        res['y'], res['y_w'] = _cluster_ticks(rows, wts)
    return res


def detect_tick_labels(ink, w, h, frame):
    """Fallback tick locator: group ink blobs outside the frame into label tokens."""
    res = {'x': [], 'x_w': [], 'y': [], 'y_w': []}
    bottom = frame.get('bottom')
    left = frame.get('left')
    right = frame.get('right')
    top = frame.get('top')

    def tokens(x0, y0, x1, y1, axis):
        x0 = max(0, int(x0))
        y0 = max(0, int(y0))
        x1 = min(w, int(x1))
        y1 = min(h, int(y1))
        lw = x1 - x0
        lh = y1 - y0
        if lw < 8 or lh < 8:
            return [], []
        lm = bytearray(lw * lh)
        for yy in range(lh):
            base = (yy + y0) * w + x0
            lm[yy * lw:(yy + 1) * lw] = ink[base:base + lw]
        comps, _own = _components(lm, lw, lh)
        max_h = max(10.0, 0.05 * (h if axis == 'x' else h) + 4.0)
        comps = [c for c in comps if c['size'] >= 3 and c['h'] >= 4 and c['h'] <= max_h and c['w'] <= 0.6 * lw]
        if not comps:
            return [], []
        groups = []
        if axis == 'x':
            comps.sort(key=lambda c: c['cx'])
            cur = [comps[0]]
            for c in comps[1:]:
                gap = c['minx'] - cur[-1]['maxx']
                if gap <= max(4.0, 0.9 * max(cur[-1]['h'], c['h'])):
                    cur.append(c)
                else:
                    groups.append(cur)
                    cur = [c]
            groups.append(cur)
        else:
            comps.sort(key=lambda c: c['cy'])
            bins = []
            for c in comps:
                placed = False
                for g in bins:
                    if c['miny'] <= g['maxy'] and c['maxy'] >= g['miny']:
                        g['items'].append(c)
                        g['miny'] = min(g['miny'], c['miny'])
                        g['maxy'] = max(g['maxy'], c['maxy'])
                        placed = True
                        break
                if not placed:
                    bins.append({'items': [c], 'miny': c['miny'], 'maxy': c['maxy']})
            groups = [g['items'] for g in bins]
        pos = []
        wts = []
        for g in groups:
            minx = min(c['minx'] for c in g)
            maxx = max(c['maxx'] for c in g)
            miny = min(c['miny'] for c in g)
            maxy = max(c['maxy'] for c in g)
            gw = maxx - minx + 1
            gh = maxy - miny + 1
            if gw < 3 or gh < 4:
                continue
            if axis == 'x' and gw > 0.45 * lw:
                continue
            if axis == 'y' and (gw > 0.5 * lw or gh > max_h):
                continue
            ctr = ((minx + maxx + 1) / 2.0 + x0) if axis == 'x' else ((miny + maxy + 1) / 2.0 + y0)
            pos.append(ctr)
            wts.append(float(gh))
        return pos, wts

    if bottom is not None:
        pad_x = max(12.0, 0.08 * w)
        span_y = max(18.0, min(0.11 * h, 60.0))
        res['x'], res['x_w'] = tokens((left if left is not None else 0.0) - pad_x, bottom + 2.0,
                                      (right if right is not None else float(w)) + pad_x,
                                      bottom + 2.0 + span_y, 'x')
    if left is not None:
        pad_x = min(max(18.0, 0.08 * w), 0.16 * w)
        res['y'], res['y_w'] = tokens(left - pad_x, (top if top is not None else 0.0) - 6.0,
                                      left - 1.0, (bottom if bottom is not None else float(h)) + 6.0, 'y')
    return res


# ---------------------------------------------------------------------------
# calibration
# ---------------------------------------------------------------------------

def _to_u(transform, v):
    if transform == 'log':
        if v <= 0:
            raise CalibrationError('log axis requires positive tick values, got %r' % (v,))
        return math.log10(v)
    if transform == 'log2':
        if v <= 0:
            raise CalibrationError('log2 axis requires positive tick values, got %r' % (v,))
        return math.log(v, 2)
    if transform == 'ln':
        if v <= 0:
            raise CalibrationError('ln axis requires positive tick values, got %r' % (v,))
        return math.log(v)
    return float(v)


def _from_u(transform, u):
    if transform == 'log':
        return 10.0 ** u
    if transform == 'log2':
        return 2.0 ** u
    if transform == 'ln':
        return math.exp(u)
    return u


def _fit_line(pairs):
    n = len(pairs)
    if n < 2:
        return None
    mp = sum(p for p, _ in pairs) / n
    mu = sum(u for _, u in pairs) / n
    var = sum((p - mp) ** 2 for p, _ in pairs)
    if var <= 1e-9:
        return None
    b = sum((p - mp) * (u - mu) for p, u in pairs) / var
    if abs(b) < 1e-15:
        return None
    a = mu - b * mp
    resid = math.sqrt(sum(((u - (a + b * p)) / b) ** 2 for p, u in pairs) / n)
    return a, b, resid


def _sign_ok(b, is_y):
    return (b < 0) if is_y else (b > 0)


def _make_cal(transform, a, b, resid, method, n_ticks, scale, ticks_px=None, tick_values=None):
    return {'transform': transform, 'a': a, 'b': b, 'resid_px': float(resid), 'method': method,
            'n_ticks': int(n_ticks), 'scale': scale,
            'ticks_px': list(ticks_px or []), 'tick_values': list(tick_values or [])}


def cal_px_to_val(cal, p):
    u = cal['a'] + cal['b'] * p
    return _from_u(cal['transform'], u)


def cal_val_to_px(cal, v):
    u = _to_u(cal['transform'], v)
    return (u - cal['a']) / cal['b']


def _greedy_pairs(us, qs, a0, b0, tol):
    pairs = []
    used = set()
    nq = len(qs)
    for u in us:
        pred = (u - a0) / b0
        i = bisect.bisect_left(qs, pred)
        cand = None
        for k in (i - 1, i, i + 1, i - 2, i + 2):
            if 0 <= k < nq and k not in used:
                d = abs(qs[k] - pred)
                if d <= tol and (cand is None or d < cand[0] or (d == cand[0] and k < cand[1])):
                    cand = (d, k)
        if cand is not None:
            used.add(cand[1])
            pairs.append((qs[cand[1]], u))
    pairs.sort()
    return pairs


def _match_ticks(us, qs, tol=3.0, aux=None, ws=None):
    """Match expected transformed tick values to detected tick positions.

    Oriented space: q increases with u.  Candidate alignments are scored by
    (matched count, total tick strength, -rounded residual, -range agreement,
    span).  Rounding the residual removes floating-point tie noise, the total
    traced tick strength prefers long major ticks over short minor ticks, and
    the optional aux tuple (q_at_vmin, q_at_vmax, u_vmin, u_vmax) breaks true
    ties using the meta range mapped onto the plot frame.
    """
    us = sorted(float(u) for u in us)
    order = sorted(range(len(qs)), key=lambda i: float(qs[i]))
    qs = [float(qs[i]) for i in order]
    if ws is None or len(ws) != len(order):
        ws = [1.0] * len(qs)
    else:
        ws = [float(ws[i]) for i in order]
    wmap = {}
    for q, w in zip(qs, ws):
        wmap[q] = max(w, wmap.get(q, 0.0))
    nv = len(us)
    nd = len(qs)
    if nv < 2 or nd < 2:
        return None
    best = [None]

    def consider(pairs):
        pairs = sorted(pairs)
        if len(pairs) < 2:
            return
        fit = _fit_line(pairs)
        if fit is None:
            return
        a, b, resid = fit
        if b <= 1e-12 or resid > max(1.5, tol):
            return
        aux_pen = 0.0
        if aux is not None:
            qa, qb, ua, ub = aux
            if ub > ua:
                aux_pen = abs((ua - a) / b - qa) + abs((ub - a) / b - qb)
        wsum = sum(wmap.get(q, 1.0) for q, _ in pairs)
        span = pairs[-1][0] - pairs[0][0]
        key = (len(pairs), round(wsum, 2), -round(resid, 2), -round(aux_pen, 1), round(span, 3))
        if best[0] is None or key > best[0][0]:
            best[0] = (key, {'a': a, 'b': b, 'resid': resid, 'n': len(pairs),
                             'wsum': wsum, 'pairs': list(pairs)})

    def is_optimal():
        if best[0] is None:
            return False
        d = best[0][1]
        if d['n'] < nv or d['resid'] > 0.05:
            return False
        top = sum(sorted(ws, reverse=True)[:nv])
        return d['wsum'] >= top - 1e-9

    if nd >= nv:
        # uniform index-stride alignments: majors interleaved with minor ticks
        max_stride = (nd - 1) // (nv - 1)
        for stride in range(1, max_stride + 1):
            for start in range(0, nd - (nv - 1) * stride):
                sel = [qs[start + k * stride] for k in range(nv)]
                consider(list(zip(sel, us)))
    if not is_optimal() and nd == nv:
        consider(list(zip(qs, us)))
    if not is_optimal() and nd <= nv:
        for off in range(0, nv - nd + 1):
            consider([(qs[k], us[off + k]) for k in range(nd)])
    if not is_optimal():
        if nv <= 8 and nd <= 30:
            vgaps = list(range(1, nv))
            dgaps = list(range(1, nd))
        else:
            vgaps = list(range(1, min(nv, 5)))
            dgaps = list(range(1, min(nd, 7)))
        for ai in range(nv):
            for g in vgaps:
                bi = ai + g
                if bi >= nv:
                    continue
                du = us[bi] - us[ai]
                if du <= 1e-12:
                    continue
                for j in range(nd):
                    for h in dgaps:
                        l = j + h
                        if l >= nd:
                            continue
                        dq = qs[l] - qs[j]
                        if dq <= 1e-6:
                            continue
                        slope = du / dq
                        if slope <= 1e-12:
                            continue
                        a0 = us[ai] - slope * qs[j]
                        pairs = _greedy_pairs(us, qs, a0, slope, tol)
                        if len(pairs) >= 2:
                            consider(pairs)
    if best[0] is None:
        return None
    return best[0][1]


def _fit_axis(axis, det, frame, is_y, warnings, name, edge_low_px, edge_high_px, det_w=None, alt=None, alt_w=None):
    tag = 'y' if is_y else 'x'
    scale = axis.get('scale') or 'linear'
    transform = scale if scale in ('log', 'log2', 'ln') else 'linear'
    values = sorted(set(float(v) for v in (axis.get('values') or [])))
    if transform in ('log', 'log2', 'ln'):
        values = [v for v in values if v > 0.0]
    vmin = axis.get('vmin')
    vmax = axis.get('vmax')
    # 1) explicit tick pixel positions from meta
    tpx = list(axis.get('tick_px') or [])
    if len(values) >= 2 and len(tpx) == len(values):
        try:
            vvals = sorted(values)
            us = [_to_u(transform, v) for v in vvals]
            pxs = sorted(float(p) for p in tpx)
            order_px = sorted(pxs, reverse=bool(is_y))
            pairs = [(p, u) for p, u in zip(order_px, us)]
            fit = _fit_line(pairs)
            if fit is not None and _sign_ok(fit[1], is_y) and fit[2] <= 2.0:
                a, b, resid = fit
                pv = sorted(zip(order_px, vvals))
                return _make_cal(transform, a, b, resid, 'meta_tick_px', len(pairs), scale,
                                 [p for p, _ in pv], [v for _, v in pv])
        except CalibrationError:
            pass
    # 2) detected tick marks or tick label centres matched to meta tick values
    def _try_det(darr, warr, method):
        darr = list(darr or [])
        if warr is not None and len(warr) == len(darr):
            pairs0 = sorted((float(p), float(wt)) for p, wt in zip(darr, warr))
        else:
            pairs0 = sorted((float(p), 1.0) for p in darr)
        ds = [p for p, _ in pairs0]
        dw = [wt for _, wt in pairs0]
        if len(values) < 2 or len(ds) < 2:
            return None
        try:
            vvals = sorted(values)
            us = [_to_u(transform, v) for v in vvals]
        except CalibrationError:
            return None
        if len(set(us)) != len(us):
            return None
        s = -1.0 if is_y else 1.0
        pw = sorted(zip(ds, dw), key=lambda t: s * t[0])
        qs = [s * p for p, _ in pw]
        ws = [wt for _, wt in pw]
        aux = None
        if vmin is not None and vmax is not None and float(vmax) > float(vmin):
            try:
                if edge_low_px is not None and edge_high_px is not None:
                    ua = _to_u(transform, float(vmin))
                    ub = _to_u(transform, float(vmax))
                    aux = (s * float(edge_low_px), s * float(edge_high_px), ua, ub)
            except CalibrationError:
                aux = None
        m = _match_ticks(us, qs, tol=3.0, aux=aux, ws=ws)
        if m is None or m['resid'] > 2.5:
            return None
        a = m['a']
        b = m['b'] * s
        pairs_px = sorted((s * q, _from_u(transform, u)) for q, u in m['pairs'])
        return _make_cal(transform, a, b, m['resid'], method, m['n'], scale,
                         [p for p, _ in pairs_px], [v for _, v in pairs_px])

    cal = _try_det(det, det_w, 'detected_ticks')
    if cal is not None:
        return cal
    if alt is not None:
        cal = _try_det(alt, alt_w, 'tick_label_centers')
        if cal is not None:
            return cal
    # 3) height ratio (y axis only): frame bottom -> v_lo, frame top -> v_hi
    top = frame.get('top')
    bottom = frame.get('bottom')
    if is_y and scale == 'height_ratio' and top is not None and bottom is not None and bottom - top > 4:
        v_lo = float(vmin) if vmin is not None else 0.0
        if vmax is not None:
            v_hi = float(vmax)
        elif axis.get('factor'):
            v_hi = float(axis['factor'])
        elif axis.get('percent'):
            v_hi = 100.0
        else:
            v_hi = 1.0
        if v_hi <= v_lo:
            v_hi = v_lo + 1.0
        b = -(v_hi - v_lo) / (bottom - top)
        a = v_lo - b * bottom
        warnings.append('y 轴按坐标框高度比例标定：框底=%g，框顶=%g' % (v_lo, v_hi))
        return _make_cal('linear', a, b, 0.0, 'frame_height_ratio', 0, scale)
    # 4) frame range mapping
    if vmin is not None and vmax is not None and float(vmax) != float(vmin):
        lo = float(vmin)
        hi = float(vmax)
        if hi < lo:
            lo, hi = hi, lo
        try:
            u0 = _to_u(transform, lo)
            u1 = _to_u(transform, hi)
        except CalibrationError:
            transform = 'linear'
            u0, u1 = lo, hi
        if edge_low_px is not None and edge_high_px is not None and abs(float(edge_high_px) - float(edge_low_px)) > 4:
            b = (u1 - u0) / (float(edge_high_px) - float(edge_low_px))
            a = u0 - b * float(edge_low_px)
            warnings.append('%s 轴缺少可用刻度，按 meta 范围 [%g, %g] 映射到坐标框' % (tag, lo, hi))
            return _make_cal(transform, a, b, 0.0, 'frame_range', 0, scale,
                             [float(edge_low_px), float(edge_high_px)], [lo, hi])
    # 5) normalized fallback
    lo_px = float(edge_low_px) if edge_low_px is not None else 0.0
    hi_px = float(edge_high_px) if edge_high_px is not None else lo_px + 1.0
    if abs(hi_px - lo_px) < 1e-6:
        hi_px = lo_px + 1.0
    b = 1.0 / (hi_px - lo_px)
    a = -b * lo_px
    warnings.append('%s 轴缺少刻度与范围信息，仅按像素位置归一化 0-1 估计（非真实物理量）' % tag)
    return _make_cal('linear', a, b, 0.0, 'fallback_normalized', 0, scale)


# ---------------------------------------------------------------------------
# colour masks and extraction
# ---------------------------------------------------------------------------

def build_masks(w, h, rgb, box, bg, colors, tol=58.0, min_t=0.24, rel_tol=0.30, rel_floor=14.0):
    """Exclusive per-series colour masks over the plot box (cropped to the box).

    A pixel belongs to a series when it lies close to the bg->colour blend
    segment: absolute residual <= tol AND relative residual (residual / distance
    travelled along the segment) <= rel_tol, with rel_floor as noise floor.
    The relative test keeps neutral grey grid lines (parallel-ish to the blend
    ray in RGB space) out of saturated series masks, also for JPEG inputs.
    """
    x0, y0, x1, y1 = [int(v) for v in box]
    pw = x1 - x0
    ph = y1 - y0
    masks = [bytearray(pw * ph) for _ in colors]
    counts = [0] * len(colors)
    br, bgc, bb = bg
    segs = []
    for c in colors:
        dr = c[0] - br
        dg = c[1] - bgc
        db = c[2] - bb
        L = float(dr * dr + dg * dg + db * db)
        segs.append((dr, dg, db, L))
    tol2 = tol * tol
    nseg = len(segs)
    for yy in range(ph):
        base = (yy + y0) * w + x0
        dst = yy * pw
        for xx in range(pw):
            j = 3 * (base + xx)
            vr = rgb[j] - br
            vg = rgb[j + 1] - bgc
            vb = rgb[j + 2] - bb
            if vr * vr + vg * vg + vb * vb < 625:
                continue
            best = -1
            best_res = tol2 + 1.0
            for k in range(nseg):
                dr, dg, db, L = segs[k]
                if L <= 0.0:
                    continue
                t = (vr * dr + vg * dg + vb * db) / L
                if t < min_t or t > 1.32:
                    continue
                er = vr - t * dr
                eg = vg - t * dg
                eb = vb - t * db
                res = er * er + eg * eg + eb * eb
                if res <= tol2 and res < best_res:
                    along = abs(t) * math.sqrt(L)
                    cap = rel_floor if rel_floor > rel_tol * along else rel_tol * along
                    if res <= cap * cap:
                        best_res = res
                        best = k
            if best >= 0:
                masks[best][dst + xx] = 1
                counts[best] += 1
    return masks, counts


def discover_colors(w, h, rgb, box, bg, exclude=None, k=4):
    """Find dominant saturated colours inside the plot box (for missing colours)."""
    x0, y0, x1, y1 = [max(0, int(v)) for v in box]
    x1 = min(w, x1)
    y1 = min(h, y1)
    excl = [tuple(c) for c in (exclude or [])]
    area = max(1, (x1 - x0) * (y1 - y0))
    step = max(1, int(math.sqrt(area / 30000.0)))
    hist = {}
    sums = {}
    for y in range(y0, y1, step):
        base = y * w
        for x in range(x0, x1, step):
            j = 3 * (base + x)
            r = rgb[j]
            g = rgb[j + 1]
            b = rgb[j + 2]
            mx = r if r > g else g
            if b > mx:
                mx = b
            mn = r if r < g else g
            if b < mn:
                mn = b
            if mx - mn < 45:
                continue
            dr = r - bg[0]
            dg = g - bg[1]
            db = b - bg[2]
            if dr * dr + dg * dg + db * db < 120 * 120:
                continue
            key = (r >> 5, g >> 5, b >> 5)
            hist[key] = hist.get(key, 0) + 1
            acc = sums.get(key)
            if acc is None:
                sums[key] = [r, g, b, 1]
            else:
                acc[0] += r
                acc[1] += g
                acc[2] += b
                acc[3] += 1
    items = []
    min_cnt = max(8, int(area * 0.0002))
    for key, cnt in hist.items():
        if cnt * step * step < min_cnt:
            continue
        acc = sums[key]
        c = (int(round(acc[0] / acc[3])), int(round(acc[1] / acc[3])), int(round(acc[2] / acc[3])))
        dup = False
        for e in excl:
            if _col_dist(c, e) < 60:
                dup = True
                break
        if not dup:
            for other, _ in items:
                if _col_dist(c, other) < 60:
                    dup = True
                    break
        if not dup:
            items.append((c, cnt))
    items.sort(key=lambda it: (-it[1], it[0]))
    return [c for c, _ in items[:k]]


def _components(lm, pw, ph):
    """8-connected components; returns comps with bbox/size and a 1-based owner map."""
    owner = [0] * (pw * ph)
    comps = []
    for start in range(pw * ph):
        if not lm[start] or owner[start]:
            continue
        cid = len(comps) + 1
        owner[start] = cid
        stack = [start]
        size = 0
        sx = 0
        sy = 0
        minx = pw
        maxx = -1
        miny = ph
        maxy = -1
        while stack:
            cur = stack.pop()
            y = cur // pw
            x = cur - y * pw
            size += 1
            sx += x
            sy += y
            if x < minx:
                minx = x
            if x > maxx:
                maxx = x
            if y < miny:
                miny = y
            if y > maxy:
                maxy = y
            for dy in (-1, 0, 1):
                ny = y + dy
                if ny < 0 or ny >= ph:
                    continue
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx = x + dx
                    if nx < 0 or nx >= pw:
                        continue
                    ni = ny * pw + nx
                    if lm[ni] and not owner[ni]:
                        owner[ni] = cid
                        stack.append(ni)
        comps.append({'id': cid, 'size': size, 'minx': minx, 'maxx': maxx, 'miny': miny, 'maxy': maxy,
                      'w': maxx - minx + 1, 'h': maxy - miny + 1, 'cx': sx / float(size), 'cy': sy / float(size)})
    return comps, owner


def filter_line_mask(lm, pw, ph):
    """Drop isolated blobs (legend handles, text fragments) from a series mask."""
    comps, owner = _components(lm, pw, ph)
    if not comps:
        return bytearray(lm), 0, 0
    largest = max(c['size'] for c in comps)
    keep = set()
    dropped = 0
    for c in comps:
        ok = False
        if c['size'] >= largest:
            ok = True
        elif c['size'] >= 0.30 * largest and c['w'] >= 0.08 * pw:
            ok = True
        elif c['w'] >= 0.12 * pw and c['size'] >= 16:
            ok = True
        elif c['size'] >= 0.5 * largest:
            ok = True
        if ok:
            keep.add(c['id'])
        else:
            dropped += 1
    out = bytearray(len(lm))
    for i, o in enumerate(owner):
        if o and o in keep:
            out[i] = 1
    return out, len(keep), dropped


def _col_runs(lm, pw, x, ph):
    runs = []
    y = 0
    while y < ph:
        if lm[y * pw + x]:
            s = y
            while y < ph and lm[y * pw + x]:
                y += 1
            runs.append((s, y - 1))
        else:
            y += 1
    return runs


def extract_line(lm, pw, ph, x0, y0, calx, caly, gap_max=None):
    """Trace a series column by column, taking the run closest to the previous centre."""
    if gap_max is None:
        gap_max = max(2, int(round(0.04 * pw)))
    centers = {}
    prev = None
    for x in range(pw):
        runs = _col_runs(lm, pw, x, ph)
        if not runs:
            continue
        if prev is None:
            best = max(runs, key=lambda r: (r[1] - r[0], -r[0]))
        else:
            best = min(runs, key=lambda r: (abs((r[0] + r[1] + 1) / 2.0 - prev), -(r[1] - r[0])))
            c_best = (best[0] + best[1] + 1) / 2.0
            if (best[1] - best[0] + 1) <= 2 and abs(c_best - prev) > 6.0:
                nxt = _col_runs(lm, pw, x + 1, ph) if x + 1 < pw else []
                if any(abs((r[0] + r[1] + 1) / 2.0 - prev) <= 5.0 for r in nxt):
                    continue
        c = (best[0] + best[1] + 1) / 2.0
        centers[x] = c
        prev = c
    xs = sorted(centers)
    if not xs:
        return [], {'columns': 0, 'interpolated': 0}
    filled = dict(centers)
    interp = set()
    for a, b in zip(xs, xs[1:]):
        gap = b - a - 1
        if 0 < gap <= gap_max:
            ca = centers[a]
            cb = centers[b]
            for k in range(1, gap + 1):
                filled[a + k] = ca + (cb - ca) * k / (gap + 1)
                interp.add(a + k)
    points = []
    for x in sorted(filled):
        px = x0 + x + 0.5
        py = y0 + filled[x]
        try:
            vx = cal_px_to_val(calx, px)
            vy = cal_px_to_val(caly, py)
        except CalibrationError:
            continue
        if math.isfinite(vx) and math.isfinite(vy):
            points.append({'x': vx, 'y': vy, 'px': px, 'py': py})
    return points, {'columns': len(xs), 'interpolated': len(interp)}


def extract_bars(lm, pw, ph, x0, y0, calx, caly, baseline_local, tol_px=4.0, allow_float=False):
    """Extract vertical bars: columns whose ink run touches the baseline, grouped by x.

    Positive bars end at the baseline; bars hanging below the baseline (negative
    values) start at the baseline and are measured at their bottom end.  Only
    baseline-touching runs participate, so legend handles above a bar do not
    merge into the bar's column group.  With allow_float=True (fallback when a
    series has no baseline-touching bars) any tall run above the baseline is
    accepted and measured from its top edge.
    """
    notes = []
    per_col = {}
    for x in range(pw):
        runs = _col_runs(lm, pw, x, ph)
        if not runs:
            continue
        best = None
        for (s, e) in runs:
            b_bot = e + 1.0
            hgt = b_bot - s
            if hgt < 2.0:
                continue
            cand = None
            if abs(b_bot - baseline_local) <= tol_px:
                cand = (float(s), b_bot, hgt, 0, float(s))
            elif abs(float(s) - baseline_local) <= tol_px and b_bot > baseline_local + 2.0:
                cand = (float(s), b_bot, hgt, 1, b_bot)
            elif allow_float and hgt >= 3.0 and b_bot <= baseline_local + tol_px:
                cand = (float(s), b_bot, hgt, 0, float(s))
            if cand is not None and (best is None or hgt > best[2]):
                best = cand
        if best is not None:
            per_col[x] = best
    if not per_col:
        return [], notes
    xs = sorted(per_col)
    groups = []
    cur = [xs[0]]
    for x in xs[1:]:
        if x - cur[-1] <= 1 and per_col[x][3] == per_col[cur[-1]][3]:
            cur.append(x)
        else:
            groups.append(cur)
            cur = [x]
    groups.append(cur)
    bars = []
    for grp in groups:
        gw = grp[-1] - grp[0] + 1
        if gw < 2:
            continue
        tops = sorted(per_col[x][0] for x in grp)
        bottoms = sorted(per_col[x][1] for x in grp)
        top = tops[len(tops) // 2]
        bottom = bottoms[len(bottoms) // 2]
        if bottom - top < 1.5:
            continue
        neg = per_col[grp[0]][3]
        cx = sum(x + 0.5 for x in grp) / float(len(grp))
        px_img = x0 + cx
        py_img = y0 + (bottom if neg else top)
        try:
            vx = cal_px_to_val(calx, px_img)
            vy = cal_px_to_val(caly, py_img)
        except CalibrationError:
            continue
        if not (math.isfinite(vx) and math.isfinite(vy)):
            continue
        bars.append({'x': vx, 'y': vy, 'px': px_img, 'py': py_img, 'neg': bool(neg),
                     'px_left': x0 + float(grp[0]), 'px_right': x0 + float(grp[-1] + 1),
                     'top_px': y0 + top, 'bottom_px': y0 + bottom})
    return bars, notes


def snap_bars(bars, calx):
    """Snap bar centres to the nearest x tick when within 0.32 tick spacings."""
    tpx = list(calx.get('ticks_px') or [])
    tvals = list(calx.get('tick_values') or [])
    if len(tpx) < 2 or len(tpx) != len(tvals):
        return bars
    pairs = sorted(zip([float(p) for p in tpx], tvals))
    gaps = [pairs[i + 1][0] - pairs[i][0] for i in range(len(pairs) - 1) if pairs[i + 1][0] > pairs[i][0]]
    if not gaps:
        return bars
    gaps.sort()
    spacing = gaps[len(gaps) // 2]
    if spacing < 6.0:
        return bars
    lim = 0.32 * spacing
    for b in bars:
        best = None
        for p, v in pairs:
            d = abs(b['px'] - p)
            if d <= lim and (best is None or d < best[0]):
                best = (d, p, v)
        if best is not None:
            b['px'] = best[1]
            b['x'] = float(best[2])
    return bars


# ---------------------------------------------------------------------------
# analysis driver
# ---------------------------------------------------------------------------

def analyze(meta, image_path, warnings, notes):
    spec = parse_meta(meta)
    try:
        w, h, rgb = load_image(image_path)
    except ImageError:
        raise
    except Exception as exc:
        raise ImageError('image decode failed: %s' % exc)
    if w < 8 or h < 8:
        raise ValueError('image too small: %dx%d' % (w, h))
    bg = estimate_bg(w, h, rgb)
    ink = build_ink(w, h, rgb, bg)
    ink_strong = build_ink(w, h, rgb, bg, thresh=520)
    plot_box = parse_plot_box(meta, w, h)
    if plot_box is not None:
        x0 = max(0, min(w - 4, int(round(plot_box[0]))))
        x1 = max(x0 + 4, min(w, int(round(plot_box[2]))))
        y0 = max(0, min(h - 4, int(round(plot_box[1]))))
        y1 = max(y0 + 4, min(h, int(round(plot_box[3]))))
        frame = {'left': float(plot_box[0]), 'right': float(plot_box[2]), 'top': float(plot_box[1]),
                 'bottom': float(plot_box[3]), 'has_top': True, 'has_right': True, 'mode': 'meta'}
        notes.append('plot box 取自 meta.json')
    else:
        frame = detect_frame(ink, w, h, strong=ink_strong)
        if frame['mode'] == 'none':
            ink_low = build_ink(w, h, rgb, bg, thresh=120)
            frame2 = detect_frame(ink_low, w, h)
            if frame2['mode'] != 'none':
                frame = frame2
                notes.append('坐标框按低对比度墨迹重新识别')
        if frame['mode'] == 'none':
            frame = {'left': 0.05 * w, 'right': 0.95 * w, 'top': 0.05 * h, 'bottom': 0.95 * h,
                     'has_top': False, 'has_right': False, 'mode': 'assumed'}
            warnings.append('未检测到坐标框，按整图内缩 5% 作为绘图区估计')
        elif frame['mode'] in ('L', 'bottom_only'):
            warnings.append('坐标框仅部分被识别（模式 %s），缺失边按已识别线段或图像边界估计' % frame['mode'])
        left_px = frame['left'] if frame.get('left') is not None else 0.0
        right_px = frame['right'] if frame.get('right') is not None else float(w)
        top_px = frame['top'] if frame.get('top') is not None else 0.0
        bottom_px = frame['bottom'] if frame.get('bottom') is not None else float(h)
        x0 = max(0, min(w - 4, int(math.ceil(left_px + 1.5))))
        x1 = max(x0 + 4, min(w, int(math.floor(right_px - 1.5))))
        y0 = max(0, min(h - 4, int(math.ceil(top_px + 1.5))))
        y1 = max(y0 + 4, min(h, int(math.floor(bottom_px - 1.5))))
    det = detect_ticks(ink, w, h, frame, mode='outward')
    if len(det['x']) < 2 or len(det['y']) < 2:
        det_in = detect_ticks(ink, w, h, frame, mode='inward')
        changed = False
        for k in ('x', 'y'):
            if len(det[k]) < 2 and len(det_in[k]) > len(det[k]):
                det[k] = det_in[k]
                det[k + '_w'] = det_in.get(k + '_w') or []
                changed = True
        if changed:
            notes.append('部分刻度按向内方向检测')
    det_lab = detect_tick_labels(ink, w, h, frame)
    e_x_lo = frame['left'] if frame.get('left') is not None else float(x0)
    e_x_hi = frame['right'] if frame.get('right') is not None else float(x1)
    e_y_lo = frame['bottom'] if frame.get('bottom') is not None else float(y1)
    e_y_hi = frame['top'] if frame.get('top') is not None else float(y0)
    calx = _fit_axis(spec['x'], det['x'], frame, False, warnings, 'x', float(e_x_lo), float(e_x_hi),
                     det_w=det.get('x_w'), alt=det_lab.get('x'), alt_w=det_lab.get('x_w'))
    caly = _fit_axis(spec['y'], det['y'], frame, True, warnings, 'y', float(e_y_lo), float(e_y_hi),
                     det_w=det.get('y_w'), alt=det_lab.get('y'), alt_w=det_lab.get('y_w'))
    box = (x0, y0, x1, y1)
    series_in = spec['series']
    known = [s['color'] for s in series_in if s.get('color') is not None]
    if any(s.get('color') is None for s in series_in):
        pool = discover_colors(w, h, rgb, box, bg, exclude=known, k=len(series_in) + 2)
        for s in series_in:
            if s.get('color') is None:
                if pool:
                    s['color'] = pool.pop(0)
                    warnings.append('系列 %s 未提供可用颜色，自动发现颜色 %s' % (s['name'], color_hex(s['color'])))
                else:
                    warnings.append('系列 %s 未提供可用颜色且无法自动发现，跳过' % s['name'])
    valid_idx = [i for i, s in enumerate(series_in) if s.get('color') is not None]
    colors = [series_in[i]['color'] for i in valid_idx]
    masks = []
    counts = []
    if colors:
        masks, counts = build_masks(w, h, rgb, box, bg, colors)
        for k in range(len(colors)):
            if counts[k] == 0:
                lm2, c2 = build_masks(w, h, rgb, box, bg, [colors[k]], tol=92.0, min_t=0.16)
                if c2[0] > 0:
                    masks[k] = lm2[0]
                    counts[k] = c2[0]
                    warnings.append('系列 %s 使用宽松颜色容差匹配' % series_in[valid_idx[k]]['name'])
        if any(c == 0 for c in counts):
            alt = discover_colors(w, h, rgb, box, bg, exclude=colors, k=counts.count(0) + 2)
            for k in range(len(colors)):
                if counts[k] != 0:
                    continue
                while alt:
                    c_new = alt.pop(0)
                    tm, tc = build_masks(w, h, rgb, box, bg, [c_new])
                    if tc[0] > 0:
                        masks[k] = tm[0]
                        counts[k] = tc[0]
                        series_in[valid_idx[k]]['color'] = c_new
                        colors[k] = c_new
                        warnings.append('系列 %s 在 meta 颜色下未找到像素，已改用图中发现的颜色 %s' % (
                            series_in[valid_idx[k]]['name'], color_hex(c_new)))
                        break
    kinds_present = set(s['kind'] for s in series_in)
    baseline_px = float(e_y_lo)
    if 'bar' in kinds_present and caly['transform'] == 'linear':
        try:
            p0 = cal_val_to_px(caly, 0.0)
            if math.isfinite(p0) and float(e_y_hi) - 2.0 <= p0 <= baseline_px + 2.0:
                baseline_px = p0
        except CalibrationError:
            pass
    baseline_local = baseline_px - float(y0)
    series_out = []
    rows = []
    partial = False
    for k, i in enumerate(valid_idx):
        s = series_in[i]
        name = s['name']
        kind = s['kind']
        color = color_hex(s['color'])
        if counts[k] == 0:
            partial = True
            warnings.append('系列 %s 未匹配到任何像素，跳过' % name)
            continue
        lm = masks[k]
        pw_box = x1 - x0
        ph_box = y1 - y0
        if not s.get('kind_explicit'):
            touch = 0
            cols_seen = 0
            for xx in range(pw_box):
                runs_b = _col_runs(lm, pw_box, xx, ph_box)
                if not runs_b:
                    continue
                cols_seen += 1
                for (bs, be) in runs_b:
                    if abs((be + 1.0) - baseline_local) <= 4.0 and (be + 1.0 - bs) >= 2.0:
                        touch += 1
                        break
            if cols_seen > 0 and touch >= 0.5 * cols_seen:
                kind = 'bar'
                notes.append('%s: 未显式声明类型，按柱状（触及基线列占比 %.2f）处理' % (name, touch / float(cols_seen)))
        if kind == 'bar':
            bars, bnotes = extract_bars(lm, pw_box, ph_box, x0, y0, calx, caly, baseline_local)
            if not bars:
                bars2, _bn2 = extract_bars(lm, pw_box, ph_box, x0, y0, calx, caly, baseline_local,
                                           allow_float=True)
                if bars2:
                    bars = bars2
                    warnings.append('系列 %s 的竖棒未触及基线，已按柱顶估计（浮动柱或堆叠柱）' % name)
            bars = snap_bars(bars, calx)
            for nt in bnotes:
                notes.append('%s: %s' % (name, nt))
            if not bars:
                partial = True
                warnings.append('系列 %s 未提取到竖棒（可能被遮挡或基线不匹配）' % name)
                continue
            pts = [{'x': b['x'], 'y': b['y'], 'px': b['px'], 'py': b['py'],
                    'px_left': b['px_left'], 'px_right': b['px_right'],
                    'neg': bool(b.get('neg'))} for b in bars]
            kind_used = 'bar'
        else:
            fm, kept_n, dropped_n = filter_line_mask(lm, pw_box, ph_box)
            pts, st = extract_line(fm, pw_box, ph_box, x0, y0, calx, caly)
            if not pts:
                pts, st = extract_line(lm, pw_box, ph_box, x0, y0, calx, caly)
                if pts:
                    warnings.append('系列 %s 连通域过滤后为空，改用原始掩膜' % name)
            if not pts:
                partial = True
                warnings.append('系列 %s 未提取到折线点' % name)
                continue
            if dropped_n:
                notes.append('%s: 丢弃 %d 个孤立色块，疑似图例或标注' % (name, dropped_n))
            if st.get('interpolated'):
                notes.append('%s: 折线缺口插值 %d 列' % (name, st['interpolated']))
            kind_used = 'line'
        for p in pts:
            rows.append((name, p['x'], p['y']))
        xs = [p['x'] for p in pts]
        ys = [p['y'] for p in pts]
        series_out.append({'index': len(series_out), 'name': name, 'color': color, 'kind': kind_used,
                           'points': pts, 'count': len(pts),
                           'x_range': [min(xs), max(xs)] if xs else None,
                           'y_range': [min(ys), max(ys)] if ys else None})
    return {'w': w, 'h': h, 'spec': spec, 'frame': frame, 'box': box, 'calx': calx, 'caly': caly,
            'baseline_px': baseline_px, 'series_out': series_out, 'rows': rows, 'partial': partial, 'bg': bg}


# ---------------------------------------------------------------------------
# output writers
# ---------------------------------------------------------------------------

def write_csv(path, rows):
    lines = ['series,x,y']
    for nm, x, y in rows:
        nm_s = str(nm).replace(',', ' ').replace('\n', ' ').replace('\r', ' ')
        lines.append('%s,%s,%s' % (nm_s, fmt_num(x), fmt_num(y)))
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(lines) + '\n')


def _error_svg(w, h, message):
    msg = str(message)
    if len(msg) > 110:
        msg = msg[:107] + '...'
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n'
            '  <rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>\n'
            '  <text x="20" y="%d" font-family="sans-serif" font-size="14" fill="#b00020">graphics-curve: no data recovered</text>\n'
            '  <text x="20" y="%d" font-family="sans-serif" font-size="11" fill="#555555">%s</text>\n'
            '</svg>\n') % (w, h, w, h, w, h, h // 2 - 8, h // 2 + 14, _esc(msg))


def _axis_tick_items(axis, cal, tag, left, right, bottom, top):
    is_y = (tag == 'y')
    values = list(axis.get('values') or [])
    labels = axis.get('labels')
    items = []
    if values:
        for i, v in enumerate(values):
            lab = labels[i] if labels and i < len(labels) else fmt_num(v)
            if labels is None and axis.get('percent') and not str(lab).endswith('%'):
                lab = str(lab) + '%'
            items.append((float(v), str(lab)))
    else:
        try:
            lo = cal_px_to_val(cal, bottom if is_y else left)
            hi = cal_px_to_val(cal, top if is_y else right)
        except CalibrationError:
            lo, hi = 0.0, 1.0
        if cal['transform'] in ('log', 'log2', 'ln') and lo > 0 and hi > lo:
            base = 10.0 if cal['transform'] == 'log' else (2.0 if cal['transform'] == 'log2' else math.e)
            k0 = int(math.ceil(math.log(lo, base) - 1e-9))
            k1 = int(math.floor(math.log(hi, base) + 1e-9))
            if 1 <= k1 - k0 <= 8:
                items = [(base ** k, fmt_num(base ** k)) for k in range(k0, k1 + 1)]
        if not items:
            if lo > hi:
                lo, hi = hi, lo
            if hi - lo < 1e-12:
                hi = lo + 1.0
            suffix = '%' if axis.get('percent') else ''
            for i in range(5):
                v = lo + (hi - lo) * i / 4.0
                items.append((v, fmt_num(v) + suffix))
    res = []
    for v, lab in items:
        try:
            px = cal_val_to_px(cal, v)
        except CalibrationError:
            px = None
        if px is not None and not math.isfinite(px):
            px = None
        res.append((v, lab, px))
    return res


def render_svg(w, h, spec, calx, caly, frame, box, series_out, baseline_px):
    left = frame.get('left') if frame.get('left') is not None else float(box[0])
    right = frame.get('right') if frame.get('right') is not None else float(box[2])
    top = frame.get('top') if frame.get('top') is not None else float(box[1])
    bottom = frame.get('bottom') if frame.get('bottom') is not None else float(box[3])
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (w, h, w, h))
    title = spec.get('title') or ''
    out.append('  <title>%s</title>' % _esc(title or 'graphics-curve recovered figure'))
    out.append('  <desc>Editable vector redraw generated from recovered chart data; no raster image is embedded.</desc>')
    out.append('  <rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (w, h))
    font = 'DejaVu Sans, Arial, Helvetica, sans-serif'
    out.append('  <g id="axes" font-family="%s" font-size="13" fill="#222222">' % font)
    out.append('    <rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="none" stroke="#222222" stroke-width="1.2"/>'
               % (left, top, right - left, bottom - top))
    for (v, lab, px) in _axis_tick_items(spec['x'], calx, 'x', left, right, bottom, top):
        if px is None or px < left - 2 or px > right + 2:
            continue
        out.append('    <line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#222222" stroke-width="1.1"/>'
                   % (px, bottom, px, bottom + 5.0))
        out.append('    <text x="%.2f" y="%.2f" text-anchor="middle" font-size="12">%s</text>'
                   % (px, bottom + 19.0, _esc(lab)))
    for (v, lab, py) in _axis_tick_items(spec['y'], caly, 'y', left, right, bottom, top):
        if py is None or py < top - 2 or py > bottom + 2:
            continue
        out.append('    <line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#222222" stroke-width="1.1"/>'
                   % (left, py, left - 5.0, py))
        out.append('    <text x="%.2f" y="%.2f" text-anchor="end" font-size="12">%s</text>'
                   % (left - 9.0, py + 4.0, _esc(lab)))
    xlab = spec['x'].get('label') or ''
    ylab = spec['y'].get('label') or ''
    if xlab:
        out.append('    <text x="%.2f" y="%.2f" text-anchor="middle" font-size="14">%s</text>'
                   % ((left + right) / 2.0, min(h - 8.0, bottom + 42.0), _esc(xlab)))
    if ylab:
        ylx = max(16.0, left - 52.0)
        yly = (top + bottom) / 2.0
        out.append('    <text x="%.2f" y="%.2f" text-anchor="middle" font-size="14" transform="rotate(-90 %.2f %.2f)">%s</text>'
                   % (ylx, yly, ylx, yly, _esc(ylab)))
    if title:
        out.append('    <text x="%.2f" y="%.2f" text-anchor="middle" font-size="15" font-weight="bold">%s</text>'
                   % (w / 2.0, max(20.0, top - 26.0), _esc(title)))
    out.append('  </g>')
    out.append('  <g id="data">')
    for s in series_out:
        if s['kind'] == 'bar':
            for p in s['points']:
                try:
                    px_c = cal_val_to_px(calx, p['x'])
                    py_top = cal_val_to_px(caly, p['y'])
                except CalibrationError:
                    continue
                if not (math.isfinite(px_c) and math.isfinite(py_top)):
                    continue
                width = float(p.get('px_right', p.get('px', px_c) + 4.0)) - float(p.get('px_left', p.get('px', px_c) - 4.0))
                if width < 1.0:
                    width = 1.0
                y_top = min(py_top, baseline_px)
                hgt = abs(py_top - baseline_px)
                if hgt < 0.0:
                    hgt = 0.0
                out.append('    <rect class="series bar" data-series="%s" x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s" stroke="none"/>'
                           % (_esc(s['name']), px_c - width / 2.0, y_top, width, hgt, s['color']))
        else:
            pts_svg = []
            for p in s['points']:
                try:
                    px = cal_val_to_px(calx, p['x'])
                    py = cal_val_to_px(caly, p['y'])
                except CalibrationError:
                    continue
                if math.isfinite(px) and math.isfinite(py):
                    pts_svg.append('%.2f,%.2f' % (px, py))
            out.append('    <polyline class="series line" data-series="%s" fill="none" stroke="%s" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="%s"/>'
                       % (_esc(s['name']), s['color'], ' '.join(pts_svg)))
    out.append('  </g>')
    out.append('  <g id="legend" font-family="%s" font-size="12" fill="#222222">' % font)
    if series_out:
        rowh = 20.0
        lw = max(70.0, max(len(str(s['name'])) * 7.5 + 46.0 for s in series_out))
        lh = rowh * len(series_out) + 8.0
        loc = _norm_loc(spec.get('legend_loc'))
        pad = 10.0
        if 'left' in loc:
            lx = left + pad
        elif 'center' in loc and 'right' not in loc:
            lx = (left + right) / 2.0 - lw / 2.0
        else:
            lx = right - pad - lw
        if 'lower' in loc:
            ly = bottom - pad - lh
        elif 'center' in loc:
            ly = (top + bottom) / 2.0 - lh / 2.0
        else:
            ly = top + pad
        lx = max(left + 2.0, min(right - lw - 2.0, lx))
        ly = max(top + 2.0, min(bottom - lh - 2.0, ly))
        out.append('    <rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="#ffffff" fill-opacity="0.9" stroke="#cccccc" stroke-width="1"/>'
                   % (lx, ly, lw, lh))
        for i, s in enumerate(series_out):
            cy = ly + 4.0 + rowh * i + rowh / 2.0
            if s['kind'] == 'bar':
                out.append('    <rect x="%.2f" y="%.2f" width="14" height="12" fill="%s"/>' % (lx + 10.0, cy - 6.0, s['color']))
            else:
                out.append('    <line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="3"/>'
                           % (lx + 8.0, cy, lx + 30.0, cy, s['color']))
            out.append('    <text x="%.2f" y="%.2f" font-size="12">%s</text>' % (lx + 38.0, cy + 4.0, _esc(s['name'])))
    out.append('  </g>')
    meta_obj = {'generator': 'graphics-curve',
                'axes': {'x': {'label': spec['x'].get('label', ''), 'scale': calx['scale'], 'method': calx['method']},
                         'y': {'label': spec['y'].get('label', ''), 'scale': caly['scale'], 'method': caly['method']}},
                'series': [{'name': s['name'], 'kind': s['kind'], 'color': s['color'], 'points': s['count']} for s in series_out],
                'csv': 'data.csv'}
    out.append('  <metadata id="curve-metadata">%s</metadata>' % _esc(json.dumps(meta_obj, ensure_ascii=False, separators=(',', ':'))))
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def verify_directory(out_dir):
    """Self-check: CSV parseable + SVG has editable text, vector data, no bitmap."""
    import xml.etree.ElementTree as ET
    issues = []
    counts = {'csv_rows': 0, 'csv_series': 0, 'text_elements': 0, 'polyline_elements': 0,
              'rect_elements': 0, 'svg_series': 0}
    csv_path = os.path.join(out_dir, 'data.csv')
    svg_path = os.path.join(out_dir, 'figure.svg')
    csv_counts = {}
    order = []
    if not os.path.isfile(csv_path):
        issues.append('缺少 data.csv')
    else:
        try:
            with open(csv_path, encoding='utf-8') as fh:
                lines = [ln.rstrip('\n').rstrip('\r') for ln in fh if ln.strip() != '']
            if not lines or lines[0].strip() != 'series,x,y':
                issues.append('data.csv 表头应为 series,x,y')
            for ln in lines[1:]:
                parts = ln.split(',')
                if len(parts) != 3:
                    issues.append('data.csv 行格式错误: %r' % (ln[:40],))
                    continue
                nm = parts[0]
                try:
                    xv = float(parts[1])
                    yv = float(parts[2])
                except ValueError:
                    issues.append('data.csv 非数值行: %r' % (ln[:40],))
                    continue
                if not (math.isfinite(xv) and math.isfinite(yv)):
                    issues.append('data.csv 含非有限数值')
                    continue
                csv_counts[nm] = csv_counts.get(nm, 0) + 1
                if nm not in order:
                    order.append(nm)
                counts['csv_rows'] += 1
        except Exception as exc:
            issues.append('读取 data.csv 失败: %s' % exc)
    counts['csv_series'] = len(csv_counts)
    svg_series = {}
    if not os.path.isfile(svg_path):
        issues.append('缺少 figure.svg')
    else:
        try:
            tree = ET.parse(svg_path)
            root = tree.getroot()

            def walk(el, in_data):
                tag = el.tag.split('}')[-1]
                if tag == 'text':
                    counts['text_elements'] += 1
                elif tag == 'image':
                    issues.append('figure.svg 含有 <image> 位图元素')
                elif tag == 'polyline':
                    counts['polyline_elements'] += 1
                    sname = el.get('data-series')
                    npts = len((el.get('points') or '').split())
                    if sname is not None:
                        info = svg_series.setdefault(sname, {'line': 0, 'bar': 0, 'points': 0})
                        info['line'] += 1
                        info['points'] += npts
                elif tag == 'rect':
                    if in_data:
                        counts['rect_elements'] += 1
                        sname = el.get('data-series')
                        if sname is not None:
                            info = svg_series.setdefault(sname, {'line': 0, 'bar': 0, 'points': 0})
                            info['bar'] += 1
                child_in = in_data or (el.get('id') == 'data')
                for ch in list(el):
                    walk(ch, child_in)

            walk(root, False)
            with open(svg_path, encoding='utf-8') as fh:
                raw_svg = fh.read()
            low = raw_svg.lower()
            if 'data:image' in low or '<image' in low:
                issues.append('figure.svg 疑似嵌入位图')
            if counts['text_elements'] < 1:
                issues.append('figure.svg 缺少 <text> 文本元素')
            if counts['csv_rows'] > 0:
                if counts['polyline_elements'] == 0 and counts['rect_elements'] == 0:
                    issues.append('figure.svg 缺少数据矢量对象(polyline/rect)')
                for nm, cnt in csv_counts.items():
                    info = svg_series.get(nm)
                    if info is None:
                        issues.append('figure.svg 数据层缺少系列 %s' % nm)
                        continue
                    if info['line'] > 0:
                        if info['points'] != cnt:
                            issues.append('系列 %s SVG 折线点数 %d 与 CSV 行数 %d 不一致' % (nm, info['points'], cnt))
                    elif info['bar'] > 0:
                        if info['bar'] != cnt:
                            issues.append('系列 %s SVG 柱数 %d 与 CSV 行数 %d 不一致' % (nm, info['bar'], cnt))
                    else:
                        issues.append('系列 %s 在 SVG 数据层没有可见对象' % nm)
        except Exception as exc:
            issues.append('解析 figure.svg 失败: %s' % exc)
    counts['svg_series'] = len(svg_series)
    return {'ok': not issues, 'issues': issues, 'counts': counts}


# ---------------------------------------------------------------------------
# result.json helpers and pipeline entry
# ---------------------------------------------------------------------------

def _guess_case_id(case, meta):
    def scan(obj, keys, depth=0):
        if depth > 2 or not isinstance(obj, dict):
            return None
        on = _norm_dict(obj)
        for k in keys:
            v = on.get(k)
            if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                return str(v)
        return None

    for obj in (case, meta):
        v = scan(obj, ('caseid', 'sampleid', 'taskid'))
        if v:
            return v
    for obj in (case, meta):
        v = scan(obj, ('case', 'id'))
        if v:
            return v
    for obj in (case, meta):
        if isinstance(obj, dict):
            for sub in obj.values():
                if isinstance(sub, dict):
                    v = scan(sub, ('caseid', 'sampleid', 'taskid', 'id'), 1)
                    if v:
                        return v
    return 'unknown-case'


def _extract_contract(case, meta=None):
    found = []
    files = []
    list_keys = ('contractrequiredfields', 'requiredfields', 'requiredoutputfields', 'required',
                 'requiredkeys', 'outputfields', 'resultfields', 'expectedfields')
    dict_keys = ('outputcontract', 'contract', 'resultcontract', 'outputspec', 'expectedoutput',
                 'requiredoutput', 'resultformat')

    def clean(x):
        if not isinstance(x, str):
            return ''
        x = x.strip()
        if not x or len(x) > 80:
            return ''
        low = x.lower()
        if low.endswith(('.csv', '.svg', '.json', '.png', '.txt', '.md', '.jpg', '.jpeg')):
            if x not in files:
                files.append(x)
            return ''
        if x.replace('_', '').replace('-', '').replace('.', '').replace('[', '').replace(']', '').isalnum():
            return x
        return ''

    def add(v, naming=False):
        if isinstance(v, str):
            f = clean(v)
            if f and f not in found:
                found.append(f)
            return
        if isinstance(v, (list, tuple)):
            for x in v[:64]:
                add(x)
            return
        if isinstance(v, dict):
            vn = _norm_dict(v)
            if naming:
                for k, desc in v.items():
                    add(str(k))
                    if isinstance(desc, dict):
                        dn = _norm_dict(desc)
                        hit = False
                        for kk in ('fields', 'required', 'requiredfields', 'keys', 'columns'):
                            if kk in dn:
                                add(dn[kk])
                                hit = True
                        if not hit:
                            for k2 in desc.keys():
                                add(str(k2))
                    elif isinstance(desc, (list, tuple)):
                        add(desc)
                return
            hit = False
            for kk in list_keys + ('fields', 'files', 'artifacts', 'outputs', 'keys', 'columns', 'requiredcolumns'):
                if kk in vn:
                    add(vn[kk])
                    hit = True
            if not hit:
                for k in v.keys():
                    add(str(k))

    def scan(obj, depth):
        if depth > 4 or not isinstance(obj, dict):
            return
        on = _norm_dict(obj)
        for k in list_keys:
            add(on.get(k))
        for k in dict_keys:
            v = on.get(k)
            if isinstance(v, (dict, list, tuple, str)):
                add(v, naming=isinstance(v, dict))
        for v in obj.values():
            if isinstance(v, dict):
                scan(v, depth + 1)
            elif isinstance(v, list) and depth < 2:
                for it in v[:8]:
                    if isinstance(it, dict):
                        scan(it, depth + 1)

    scan(case, 0)
    scan(meta, 0)
    return found


def _finalize_result(result, case, meta=None, rows=None):
    req = _extract_contract(case, meta)
    result['contract_required_fields'] = req
    summary = result.get('summary') or {}
    axes = result.get('axes') or {}
    series = result.get('series') or []
    arts = result.get('artifacts') or {}
    ver = result.get('verification') or {}
    ofiles = result.get('output_files') or []
    xa = axes.get('x') or {}
    ya = axes.get('y') or {}
    isize = summary.get('image_size') or []
    vals = {
        'caseid': result.get('case_id'), 'task': result.get('task'), 'status': result.get('status'),
        'error': result.get('error'), 'summary': summary, 'axes': axes, 'series': series,
        'artifacts': arts, 'verification': ver, 'uncertainties': result.get('uncertainties'),
        'notes': result.get('notes'), 'outputfiles': ofiles, 'files': ofiles,
        'method': result.get('method'), 'outputcontract': result.get('output_contract'),
        'title': summary.get('title'), 'charttype': summary.get('chart_type'),
        'nseries': summary.get('n_series', len(series)), 'seriescount': summary.get('n_series', len(series)),
        'npoints': summary.get('n_points'), 'pointcount': summary.get('n_points'), 'rowcount': summary.get('n_points'),
        'imagesize': isize, 'width': isize[0] if len(isize) > 0 else None,
        'height': isize[1] if len(isize) > 1 else None,
        'seriesnames': [x.get('name') for x in series], 'legend': [x.get('name') for x in series],
        'colors': [x.get('color') for x in series], 'kinds': [x.get('kind') for x in series],
        'xaxis': xa, 'yaxis': ya, 'xticks': xa.get('tick_values'), 'yticks': ya.get('tick_values'),
        'ticklabels': xa.get('tick_labels'), 'xticklabels': xa.get('tick_labels'), 'yticklabels': ya.get('tick_labels'),
        'xscale': xa.get('scale'), 'yscale': ya.get('scale'),
        'datacsv': 'data.csv', 'csv': 'data.csv', 'figuresvg': 'figure.svg', 'svg': 'figure.svg',
        'resultjson': arts.get('result_json') or 'result.json', 'outputs': ofiles,
        'ok': ver.get('ok'), 'issues': ver.get('issues'), 'warnings': summary.get('warnings'),
        'rows': rows, 'data': rows, 'points': rows,
    }
    xr = [x.get('x_range') for x in series if isinstance(x.get('x_range'), (list, tuple)) and len(x['x_range']) == 2]
    yr = [x.get('y_range') for x in series if isinstance(x.get('y_range'), (list, tuple)) and len(x['y_range']) == 2]
    if xr:
        vals['xrange'] = [min(a for a, b in xr), max(b for a, b in xr)]
    if yr:
        vals['yrange'] = [min(a for a, b in yr), max(b for a, b in yr)]
    missing = []
    for f in req:
        if f in result:
            continue
        nk = f.lower().replace('_', '').replace('-', '').replace(' ', '')
        if nk in vals and vals[nk] is not None:
            result[f] = vals[nk]
        else:
            if isinstance(f, str) and f.isidentifier():
                result[f] = ''
            missing.append(f)
    result['contract_missing_fields'] = missing
    if not result.get('output_files'):
        rname = os.path.basename((result.get('artifacts') or {}).get('result_json') or 'result.json')
        result['output_files'] = ['data.csv', 'figure.svg', rname]
    if 'files' not in result:
        result['files'] = list(result['output_files'])
    return result


def _dump_result(path, result):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write('\n')


def _fail(result, out_dir, result_path, case, status, msg, quiet, meta=None):
    csv_path = os.path.join(out_dir, 'data.csv')
    svg_path = os.path.join(out_dir, 'figure.svg')
    try:
        write_csv(csv_path, [])
    except Exception:
        pass
    try:
        with open(svg_path, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(_error_svg(640, 240, msg))
    except Exception:
        pass
    result['status'] = status
    result['error'] = msg
    result['summary'] = {'warnings': [msg]}
    result['artifacts'] = {'data_csv': 'data.csv', 'figure_svg': 'figure.svg',
                           'result_json': os.path.basename(result_path)}
    result['verification'] = {'ok': False, 'issues': [msg], 'counts': {}}
    result['uncertainties'] = [msg]
    result['output_files'] = ['data.csv', 'figure.svg', os.path.basename(result_path)]
    _finalize_result(result, case, meta)
    try:
        _dump_result(result_path, result)
    except Exception:
        pass
    if not quiet:
        print('DIGITIZE ERROR:', msg)
    return 0


def write_error_artifacts(out_dir, message, case_path=None, meta_path=None):
    """Write the three fallback artifacts (used by the CLI on unexpected errors)."""
    result = {'case_id': 'unknown-case', 'task': 'graphics-curve', 'status': 'error', 'error': None,
              'summary': {}, 'axes': {}, 'series': [], 'artifacts': {}, 'verification': {},
              'uncertainties': [], 'notes': [], 'output_files': [],
              'method': 'pixel calibration + exclusive color segmentation + connected-component filtering (visual estimation)'}
    case = None
    meta = None
    try:
        if case_path and os.path.isfile(case_path):
            case = _load_json(case_path)
    except Exception:
        case = None
    try:
        if meta_path and os.path.isfile(meta_path):
            meta = _load_json(meta_path)
    except Exception:
        meta = None
    if not isinstance(case, dict):
        case = None
    if not isinstance(meta, dict):
        meta = None
    try:
        result['case_id'] = _guess_case_id(case, meta)
    except Exception:
        pass
    for srcobj in (meta, case):
        if isinstance(srcobj, dict):
            on = _norm_dict(srcobj)
            oc = _first(on, ('outputcontract', 'contract', 'resultcontract'))
            if isinstance(oc, dict) and 'output_contract' not in result:
                result['output_contract'] = oc
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass
    return _fail(result, out_dir, os.path.join(out_dir, 'result.json'), case, 'error', message, False, meta=meta)


def run_pipeline(image_path, meta_path, out_dir, case_path=None, result_path=None, quiet=False):
    os.makedirs(out_dir, exist_ok=True)
    if result_path is None:
        result_path = os.path.join(out_dir, 'result.json')
    csv_path = os.path.join(out_dir, 'data.csv')
    svg_path = os.path.join(out_dir, 'figure.svg')
    warnings = []
    notes = []
    result = {'case_id': 'unknown-case', 'task': 'graphics-curve', 'status': 'error', 'error': None,
              'summary': {}, 'axes': {}, 'series': [],
              'artifacts': {'data_csv': 'data.csv', 'figure_svg': 'figure.svg',
                            'result_json': os.path.basename(result_path)},
              'verification': {}, 'uncertainties': [], 'notes': [], 'output_files': [],
              'method': 'pixel calibration + exclusive color segmentation + connected-component filtering (visual estimation)'}
    case = None
    meta = {}
    try:
        if meta_path:
            loaded = _load_json(meta_path)
            if not isinstance(loaded, dict):
                raise ValueError('meta.json must contain a JSON object')
            meta = loaded
    except Exception as exc:
        return _fail(result, out_dir, result_path, case, 'error', 'meta.json 读取失败: %s' % exc, quiet)
    if case_path and os.path.isfile(case_path):
        try:
            loaded_case = _load_json(case_path)
            if isinstance(loaded_case, dict):
                case = loaded_case
        except Exception:
            case = None
    if case is not None and meta_path and case_path and os.path.abspath(case_path) == os.path.abspath(meta_path):
        meta = {}
    merged = meta
    if isinstance(case, dict):
        merged = dict(case)
        merged.update(meta)
    if result['case_id'] == 'unknown-case':
        result['case_id'] = _guess_case_id(case, merged)
    try:
        ctx = analyze(merged, image_path, warnings, notes)
    except ImageError as exc:
        return _fail(result, out_dir, result_path, case, 'error', '图片读取失败: %s' % exc, quiet, meta=merged)
    except Exception as exc:
        return _fail(result, out_dir, result_path, case, 'error', '%s: %s' % (type(exc).__name__, exc), quiet, meta=merged)
    spec = ctx['spec']
    w = ctx['w']
    h = ctx['h']
    frame = ctx['frame']
    box = ctx['box']
    calx = ctx['calx']
    caly = ctx['caly']
    series_out = ctx['series_out']
    rows = ctx['rows']
    partial = ctx['partial']
    try:
        write_csv(csv_path, rows)
        svg_text = render_svg(w, h, spec, calx, caly, frame, box, series_out, ctx['baseline_px'])
        with open(svg_path, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(svg_text)
    except Exception as exc:
        return _fail(result, out_dir, result_path, case, 'error', '写出产物失败: %s: %s' % (type(exc).__name__, exc), quiet)
    try:
        ver = verify_directory(out_dir)
    except Exception as exc:
        ver = {'ok': False, 'issues': ['verify 异常: %s' % exc], 'counts': {}}
    if not ver.get('ok'):
        partial = True
        warnings.append('CSV/SVG 自检未通过: ' + '; '.join(str(x) for x in (ver.get('issues') or [])[:4]))
    if not rows:
        partial = True
        warnings.append('未从图中提取到任何数据点')
    kinds = sorted(set(s['kind'] for s in series_out))
    chart_type = kinds[0] if len(kinds) == 1 else ('mixed' if kinds else (spec.get('chart_type') or 'unknown'))
    result['status'] = 'partial' if partial else 'completed'
    result['error'] = None
    result['summary'] = {'title': spec.get('title') or '', 'chart_type': chart_type, 'image_size': [w, h],
                         'n_series': len(series_out), 'n_points': len(rows),
                         'series': [{'name': s['name'], 'kind': s['kind'], 'color': s['color'], 'points': s['count']} for s in series_out],
                         'warnings': warnings}
    result['axes'] = {
        'x': {'label': spec['x'].get('label', ''), 'scale': calx['scale'], 'transform': calx['transform'],
              'method': calx['method'], 'n_ticks': calx['n_ticks'], 'resid_px': round(float(calx['resid_px']), 4),
              'tick_values': calx.get('tick_values', []),
              'tick_labels': spec['x'].get('labels') or [],
              'ticks_px': [round(float(p), 2) for p in calx.get('ticks_px', [])]},
        'y': {'label': spec['y'].get('label', ''), 'scale': caly['scale'], 'transform': caly['transform'],
              'method': caly['method'], 'n_ticks': caly['n_ticks'], 'resid_px': round(float(caly['resid_px']), 4),
              'tick_values': caly.get('tick_values', []),
              'tick_labels': spec['y'].get('labels') or [],
              'ticks_px': [round(float(p), 2) for p in caly.get('ticks_px', [])]},
    }
    result['series'] = [{'name': s['name'], 'kind': s['kind'], 'color': s['color'], 'points': s['count'],
                         'x_range': s['x_range'], 'y_range': s['y_range'],
                         'source': 'image', 'method': 'visual_estimation'} for s in series_out]
    result['artifacts'] = {'data_csv': 'data.csv', 'figure_svg': 'figure.svg',
                           'result_json': os.path.basename(result_path)}
    result['verification'] = ver
    uncertainties = []
    for tag, cal in (('x', calx), ('y', caly)):
        if cal['method'] in ('frame_height_ratio', 'frame_range', 'fallback_normalized'):
            uncertainties.append('%s 轴标定为估算（%s），数值基于坐标框或给定范围推断' % (tag, cal['method']))
        if cal.get('resid_px') is not None and cal['resid_px'] > 1.2:
            uncertainties.append('%s 轴刻度拟合残差 %.2f px 偏大' % (tag, cal['resid_px']))
    uncertainties.append('数据由图像视觉估计恢复，存在像素级（约 0.5-1 px 对应量）读数误差，不等同原始测量记录')
    for nt in notes:
        uncertainties.append(nt)
    for wtxt in warnings:
        uncertainties.append('提示: ' + wtxt)
    result['uncertainties'] = uncertainties
    result['notes'] = notes
    for srcobj in (merged, meta, case):
        if isinstance(srcobj, dict):
            on = _norm_dict(srcobj)
            oc = _first(on, ('outputcontract', 'contract', 'resultcontract'))
            if isinstance(oc, dict) and 'output_contract' not in result:
                result['output_contract'] = oc
    _finalize_result(result, case, merged, rows=rows)
    _dump_result(result_path, result)
    if not quiet:
        print('case_id:', result['case_id'])
        print('status:', result['status'])
        print('axes: x=%s(%d ticks) y=%s(%d ticks) frame=%s' % (
            calx['method'], calx['n_ticks'], caly['method'], caly['n_ticks'], frame.get('mode')))
        for s in series_out:
            print('series %s [%s %s] %d points' % (s['name'], s['kind'], s['color'], s['count']))
        print('verify:', 'OK' if ver.get('ok') else 'FAILED', 'issues=%d' % len(ver.get('issues') or []))
        print('outputs:', csv_path, svg_path, result_path)
    return 0
