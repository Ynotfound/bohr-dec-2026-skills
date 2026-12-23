"""Core library for graphics-curve: lenient meta parsing, axis calibration,
series extraction, CSV/SVG/result generation and verification.
Python 3.10+ standard library only; deterministic and offline."""
import csv
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

try:
    from imgio import load_image, ImageError
except ImportError:
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from imgio import load_image, ImageError

NAMED_COLORS = {
    'black': (0, 0, 0), 'white': (255, 255, 255), 'red': (255, 0, 0), 'green': (0, 128, 0),
    'blue': (0, 0, 255), 'orange': (255, 165, 0), 'purple': (128, 0, 128), 'brown': (165, 42, 42),
    'pink': (255, 192, 203), 'gray': (128, 128, 128), 'grey': (128, 128, 128), 'yellow': (255, 255, 0),
    'cyan': (0, 255, 255), 'magenta': (255, 0, 255), 'navy': (0, 0, 128), 'teal': (0, 128, 128),
    'olive': (128, 128, 0), 'maroon': (128, 0, 0), 'lime': (0, 255, 0), 'gold': (255, 215, 0),
    'silver': (192, 192, 192), 'darkgray': (169, 169, 169), 'darkgrey': (169, 169, 169),
    'lightgray': (211, 211, 211), 'lightgrey': (211, 211, 211), 'crimson': (220, 20, 60),
    'darkblue': (0, 0, 139), 'darkgreen': (0, 100, 0), 'darkred': (139, 0, 0),
    'royalblue': (65, 105, 225), 'steelblue': (70, 130, 180), 'skyblue': (135, 206, 235),
    'forestgreen': (34, 139, 34), 'seagreen': (46, 139, 87), 'darkorange': (255, 140, 0),
    'indigo': (75, 0, 130), 'violet': (238, 130, 238), 'turquoise': (64, 224, 208),
    'tab:blue': (31, 119, 180), 'tab:orange': (255, 127, 14), 'tab:green': (44, 160, 44),
    'tab:red': (214, 39, 40), 'tab:purple': (148, 103, 189), 'tab:brown': (140, 86, 75),
    'tab:pink': (227, 119, 194), 'tab:gray': (127, 127, 127), 'tab:grey': (127, 127, 127),
    'tab:olive': (188, 189, 34), 'tab:cyan': (23, 190, 207),
    '红': (255, 0, 0), '红色': (255, 0, 0), '蓝': (0, 0, 255), '蓝色': (0, 0, 255),
    '绿': (0, 128, 0), '绿色': (0, 128, 0), '黑': (0, 0, 0), '黑色': (0, 0, 0),
    '橙': (255, 165, 0), '橙色': (255, 165, 0), '紫': (128, 0, 128), '紫色': (128, 0, 128),
    '灰': (128, 128, 128), '灰色': (128, 128, 128), '黄': (255, 215, 0), '黄色': (255, 215, 0),
    '青': (0, 128, 128), '青色': (0, 128, 128), '棕': (165, 42, 42), '棕色': (165, 42, 42),
    '粉': (255, 192, 203), '粉色': (255, 192, 203),
}
TAB10 = [(31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40), (148, 103, 189),
         (140, 86, 75), (227, 119, 194), (127, 127, 127), (188, 189, 34), (23, 190, 207)]


def _norm_key(k):
    return re.sub(r'[\s_\-]+', '', str(k).strip().lower())


def col_dist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def color_hex(rgb):
    return '#%02x%02x%02x' % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def parse_color(value):
    if value is None:
        return None
    if isinstance(value, dict):
        low = {_norm_key(k): v for k, v in value.items()}
        for key in ('hex', 'color', 'colour', 'value', '颜色'):
            if key in low and not isinstance(low[key], (dict, list)):
                got = parse_color(low[key])
                if got is not None:
                    return got
        if all(k in low for k in ('r', 'g', 'b')):
            return parse_color([low['r'], low['g'], low['b']])
        if all(k in low for k in ('red', 'green', 'blue')):
            return parse_color([low['red'], low['green'], low['blue']])
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        nums = []
        for v in value[:3]:
            try:
                nums.append(float(v))
            except (TypeError, ValueError):
                return None
        if max(nums) <= 1.0 and min(nums) >= 0.0:
            return tuple(int(round(n * 255)) for n in nums)
        return tuple(max(0, min(255, int(round(n)))) for n in nums)
    if not isinstance(value, str):
        return None
    s = value.strip().lower()
    if not s:
        return None
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    if re.fullmatch(r'c[0-9]', s):
        return TAB10[int(s[1])]
    h = None
    if s.startswith('#'):
        h = s[1:]
    elif re.fullmatch(r'[0-9a-f]{6}', s) or re.fullmatch(r'[0-9a-f]{8}', s) or re.fullmatch(r'[0-9a-f]{3}', s):
        h = s
    if h and len(h) in (3, 4, 6, 8) and re.fullmatch(r'[0-9a-f]+', h):
        if len(h) in (3, 4):
            h = ''.join(ch * 2 for ch in h[:3])
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = re.fullmatch(r'rgba?\(([^)]+)\)', s)
    if m:
        parts = re.split(r'[,\s]+', m.group(1).strip())
        try:
            nums = [float(p) for p in parts[:3]]
        except ValueError:
            return None
        if max(nums) <= 1.0 and any('.' in p for p in parts[:3]):
            return tuple(int(round(n * 255)) for n in nums)
        return tuple(max(0, min(255, int(round(n)))) for n in nums)
    if s.startswith('0x') and len(s) == 8 and re.fullmatch(r'0x[0-9a-f]{6}', s):
        return (int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16))
    return None


_SUPER = {'⁰': '0', '¹': '1', '²': '2', '³': '3', '⁴': '4', '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9', '⁻': '-', '⁺': '+'}


def parse_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            v = float(value)
        except (TypeError, ValueError):
            return None
        return None if (math.isnan(v) or math.isinf(v)) else v
    if not isinstance(value, str):
        return None
    s = value.strip().replace('\u2212', '-').replace('\u2013', '-').replace(',', '')
    if not s:
        return None
    if s.endswith('%'):
        s = s[:-1].strip()
    sup = ''.join(_SUPER.get(ch, ch) for ch in s)
    try:
        m = re.fullmatch(r'([+-]?\d*\.?\d+)\s*[x×*]\s*10\^?([+-]?\d+)', sup)
        if m:
            num = float(m.group(1)) * (10.0 ** int(m.group(2)))
        elif '^' in sup:
            a, b = sup.split('^', 1)
            num = float(a) ** float(b)
        else:
            num = float(sup)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    return None if (math.isnan(num) or math.isinf(num)) else num


def _walk_dicts(obj, depth=0):
    if depth > 4:
        return
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            if isinstance(v, (dict, list)):
                for d in _walk_dicts(v, depth + 1):
                    yield d
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                for d in _walk_dicts(v, depth + 1):
                    yield d


def _find(obj, names):
    norm = [_norm_key(n) for n in names]
    for d in _walk_dicts(obj):
        low = {}
        for k, v in d.items():
            low.setdefault(_norm_key(k), v)
        for n in norm:
            if n in low:
                v = low[n]
                if v is None or v == '' or v == [] or v == {}:
                    continue
                return v
    return None


_VALUE_KEYS = ['value', 'v', 'val', 'tick', 'number', 'tick_value', 'data_value', '刻度值', '值']
_LABEL_KEYS = ['label', 'text', 'name', 'tick_label', 'caption', '显示', '标签', '文字']
_PX_KEYS = ['px', 'pixel', 'pos_px', 'pixel_pos', 'pixel_position', 'pixel_x', 'pixel_y', 'x_px', 'y_px',
            'coord_px', 'position_px', 'pos', 'position', 'p', 'screen', '像素', '像素位置', '像素坐标']


def _tick_lists(vals, labs, pxs):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out_v = [vals[i] for i in order]
    out_l = [str(labs[i]) for i in order] if labs is not None and len(labs) == len(vals) else None
    out_p = [pxs[i] for i in order] if pxs is not None and len(pxs) == len(vals) else None
    return out_v, out_l, out_p


def parse_ticks(raw):
    values = []
    labels = []
    pxs = []
    if raw is None:
        return [], None, None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return [], None, None
    if isinstance(raw, str):
        toks = [t for t in re.split(r'[,\s;，；]+', raw.strip()) if t]
        vals = [parse_number(t) for t in toks]
        if vals and all(v is not None for v in vals):
            vs, ls, _ = _tick_lists(vals, toks, None)
            return vs, ls, None
        return [], None, None
    if isinstance(raw, dict):
        low0 = {_norm_key(k): v for k, v in raw.items()}
        val_list = None
        lab_list = None
        px_list = None
        for key in ('values', 'ticks', 'tickvalues', 'valuelist', 'ticklist', 'numbers'):
            if isinstance(low0.get(_norm_key(key)), list):
                val_list = low0[_norm_key(key)]
                break
        for key in ('labels', 'ticklabels', 'ticktexts', 'texts', 'names'):
            if isinstance(low0.get(_norm_key(key)), list):
                lab_list = low0[_norm_key(key)]
                break
        for key in ('tickpx', 'tickpixels', 'px', 'pixels', 'positions', 'tickpositions', 'pixelpositions'):
            if isinstance(low0.get(_norm_key(key)), list):
                px_list = low0[_norm_key(key)]
                break
        if val_list is not None:
            vals = [parse_number(v) for v in val_list]
            if vals and all(v is not None for v in vals):
                labs = [str(x) for x in lab_list] if lab_list is not None else None
                pxs2 = [parse_number(x) for x in px_list] if px_list is not None else None
                if pxs2 is not None and any(p is None for p in pxs2):
                    pxs2 = None
                vs, ls, ps = _tick_lists(vals, labs, pxs2)
                return vs, ls, ps
    if isinstance(raw, dict):
        items = []
        for k, v in raw.items():
            kv = parse_number(k)
            if kv is None:
                continue
            px = None
            lab = None
            if isinstance(v, str):
                lab = v
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                fv = float(v)
                if abs(fv) > 8.0 * max(1.0, abs(kv)) and abs(fv) > 30.0:
                    px = fv
                else:
                    lab = ('%.6g' % fv)
            elif isinstance(v, dict):
                low = {_norm_key(kk): vv for kk, vv in v.items()}
                for key in _PX_KEYS:
                    if _norm_key(key) in low:
                        px = parse_number(low[_norm_key(key)])
                        if px is not None:
                            break
                for key in _LABEL_KEYS:
                    if _norm_key(key) in low:
                        lab = str(low[_norm_key(key)])
                        break
            items.append((kv, lab, px))
        items.sort(key=lambda t: t[0])
        values = [t[0] for t in items]
        labels = [t[1] for t in items]
        pxs = [t[2] for t in items]
        has_px = any(p is not None for p in pxs)
        return values, (labels if any(l is not None for l in labels) else None), (pxs if has_px else None)
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, bool):
                continue
            if isinstance(item, (int, float)):
                values.append(float(item))
                labels.append(None)
                pxs.append(None)
            elif isinstance(item, str):
                n = parse_number(item)
                values.append(n)
                labels.append(item)
                pxs.append(None)
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                n = parse_number(item[0])
                bp = parse_number(item[1])
                values.append(n)
                if bp is not None:
                    pxs.append(bp)
                    labels.append(None)
                else:
                    pxs.append(None)
                    labels.append(str(item[1]))
            elif isinstance(item, dict):
                low = {_norm_key(k): v for k, v in item.items()}
                val = None
                lab = None
                px = None
                for key in _VALUE_KEYS:
                    nk = _norm_key(key)
                    if nk in low:
                        v = parse_number(low[nk])
                        if v is not None:
                            val = v
                            break
                for key in _LABEL_KEYS:
                    nk = _norm_key(key)
                    if nk in low:
                        lab = str(low[nk])
                        break
                for key in _PX_KEYS:
                    nk = _norm_key(key)
                    if nk in low:
                        px = parse_number(low[nk])
                        if px is not None:
                            break
                if val is None and lab is not None:
                    val = parse_number(lab)
                values.append(val)
                labels.append(lab)
                pxs.append(px)
        if values and all(v is not None for v in values):
            order = sorted(range(len(values)), key=lambda i: values[i])
            values = [values[i] for i in order]
            labels = [labels[i] for i in order]
            pxs = [pxs[i] for i in order]
        else:
            values = []
        has_px = bool(pxs) and any(p is not None for p in pxs)
        return values, (labels if any(l is not None for l in labels) else None), (pxs if has_px else None)
    return [], None, None


def classify_scale(raw, label='', is_y=False, fallback='linear'):
    if isinstance(raw, dict):
        if raw.get('log') or raw.get('logarithmic'):
            return 'log'
        raw = (raw.get('type') or raw.get('scale') or raw.get('axis_type') or raw.get('scale_type') or
               raw.get('kind') or raw.get('mode') or raw.get('transform'))
    if isinstance(raw, bool):
        return 'log' if raw else fallback
    s = str(raw or '').strip().lower().replace(' ', '').replace('-', '').replace('_', '')
    if s:
        if 'log2' in s or 'log₂' in s or '以2为底' in s:
            return 'log2'
        if s in ('ln', 'lnscale', 'naturallog', 'loge', '自然对数') or '自然对数' in s:
            return 'ln'
        if any(t in s for t in ('log', '对数', 'semilog')):
            return 'log'
        if is_y and any(t in s for t in ('height', 'ratio', 'proportion', 'fraction', 'percent', 'relative',
                                         'scaled', '比例', '高度', '相对', '归一', '百分')):
            return 'height_ratio'
        if any(t in s for t in ('linear', 'lin', 'normal', 'regular', '线性', '数值', 'numeric', '常规')):
            return 'linear'
    low = str(label or '').lower()
    if is_y and ('比例' in low or 'height ratio' in low or 'ratio of' in low or 'fraction of' in low
                 or '相对高度' in low):
        return 'height_ratio'
    if is_y and ('log' in low or '对数' in low):
        if 'log2' in low or 'log 2' in low or 'log₂' in low or '以2' in low:
            return 'log2'
        return 'log'
    return fallback


_AXIS_CONTAINERS = {
    'x': ['x_axis', 'xaxis', 'x', 'x_axes', 'x_meta', '横轴', 'x轴', '横坐标轴', '横坐标', 'x轴说明'],
    'y': ['y_axis', 'yaxis', 'y', 'y_axes', 'y_meta', '纵轴', 'y轴', '纵坐标轴', '纵坐标', 'y轴说明'],
}
_AXIS_FALLBACK = {
    'x': {
        'label': ['x_label', 'xlabel', 'x_title', 'x_name', 'x_axis_label', 'x_axis_name', 'x轴名称', 'x轴标签', 'x标签', '横轴名称', '横轴标签'],
        'scale': ['x_scale', 'x_type', 'x_axis_type', 'x_scale_type', 'x_axis_scale', 'x_log', 'x轴类型', '横轴类型', 'x比例'],
        'ticks': ['x_ticks', 'xticks', 'x_tick_values', 'x_axis_ticks', 'x刻度', 'x轴刻度', '横轴刻度', 'x_tick_labels', 'xticklabels', 'x_ticklabels'],
        'tick_px': ['x_tick_px', 'x_tick_pixels', 'x_pixels', 'x_tick_positions', 'x_tick_pos', 'x刻度像素', 'x刻度位置'],
        'range': ['x_range', 'x_limits', 'xlim', 'x_lim', 'x范围', '横轴范围'],
        'min': ['x_min', 'xmin', 'x_start', 'x_from', 'x最小值'],
        'max': ['x_max', 'xmax', 'x_end', 'x_to', 'x最大值'],
    },
    'y': {
        'label': ['y_label', 'ylabel', 'y_title', 'y_name', 'y_axis_label', 'y_axis_name', 'y轴名称', 'y轴标签', 'y标签', '纵轴名称', '纵轴标签'],
        'scale': ['y_scale', 'y_type', 'y_axis_type', 'y_scale_type', 'y_axis_scale', 'y_log', 'y轴类型', '纵轴类型', 'y比例'],
        'ticks': ['y_ticks', 'yticks', 'y_tick_values', 'y_axis_ticks', 'y刻度', 'y轴刻度', '纵轴刻度', 'y_tick_labels', 'yticklabels', 'y_ticklabels'],
        'tick_px': ['y_tick_px', 'y_tick_pixels', 'y_pixels', 'y_tick_positions', 'y_tick_pos', 'y刻度像素', 'y刻度位置'],
        'range': ['y_range', 'y_limits', 'ylim', 'y_lim', 'y范围', '纵轴范围'],
        'min': ['y_min', 'ymin', 'y_start', 'y_from', 'y最小值'],
        'max': ['y_max', 'ymax', 'y_end', 'y_to', 'y最大值'],
    },
}


def _parse_range_pair(raw_range):
    vmin = vmax = None
    if isinstance(raw_range, (list, tuple)) and len(raw_range) >= 2:
        vmin = parse_number(raw_range[0])
        vmax = parse_number(raw_range[1])
    elif isinstance(raw_range, dict):
        low = {_norm_key(k): v for k, v in raw_range.items()}
        for key in ('min', 'start', 'from', 'lo', 'lower', '最小值', '起始'):
            if _norm_key(key) in low:
                vmin = parse_number(low[_norm_key(key)])
                break
        for key in ('max', 'end', 'to', 'hi', 'upper', '最大值', '结束'):
            if _norm_key(key) in low:
                vmax = parse_number(low[_norm_key(key)])
                break
    elif isinstance(raw_range, str):
        s = raw_range.strip()
        parts = [p for p in re.split(r'[,\s;，；]+|\bto\b|~|至|到', s) if p]
        if len(parts) < 2:
            m = re.fullmatch(r'([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)\s*[-–—]\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?)', s)
            if m:
                parts = [m.group(1), m.group(2)]
        if len(parts) >= 2:
            vmin = parse_number(parts[0])
            vmax = parse_number(parts[1])
    if vmin is not None and vmax is not None and vmin > vmax:
        vmin, vmax = vmax, vmin
    return vmin, vmax


def parse_axis(meta, which):
    is_y = which == 'y'
    container = _find(meta, _AXIS_CONTAINERS[which])
    if not isinstance(container, (dict, str)):
        raw_axes = _find(meta, ['axes', 'axis_list', 'axes_list', 'axesinfo', 'axes_info', '坐标轴列表', '轴列表'])
        if isinstance(raw_axes, list):
            for it in raw_axes:
                if not isinstance(it, dict):
                    continue
                tag = str(it.get('axis') or it.get('name') or it.get('id') or it.get('which') or
                          it.get('position') or it.get('direction') or it.get('方向') or '').strip().lower()
                if (tag == which or tag.startswith(which) or (which == 'x' and '横' in tag)
                        or (which == 'y' and '纵' in tag)):
                    container = it
                    break
    if isinstance(container, str):
        container = {'label': container}
    if not isinstance(container, dict):
        container = {}
    fb = _AXIS_FALLBACK[which]

    def get(field, names):
        v = _find(container, names)
        if v is None:
            v = _find(meta, fb[field])
        return v

    label = get('label', ['label', 'name', 'title', 'text', 'axis_label', 'axis_name', '名称', '轴名称',
                           '标签', '标题', '显示文字', 'caption'])
    unit = _find(container, ['unit', 'units', '单位'])
    raw_scale = get('scale', ['scale', 'type', 'axis_type', 'scale_type', 'kind', 'mode', 'log', 'is_log',
                              'logarithmic', 'transform', 'scale_kind', 'scale_mode', 'log_scale',
                              '类型', '轴类型', '刻度类型', '比例', '是否对数', '坐标类型'])
    raw_ticks = get('ticks', ['ticks', 'tick_values', 'tickvalues', 'values', 'tick_labels', 'labels', 'marks',
                              '刻度', '刻度值', '刻度标签'])
    raw_tick_px = get('tick_px', ['tick_px', 'tick_pixels', 'tick_positions', 'tick_pos', 'tick_pixel_positions',
                                  'pixels', 'px', 'positions', '刻度像素', '像素位置', '刻度位置'])
    raw_range = get('range', ['range', 'limits', 'lim', 'min_max', 'domain', 'span', 'extent', 'bounds',
                              '范围', '区间'])
    raw_min = get('min', ['min', 'minimum', 'start', 'from', 'lo', 'lower', '最小值', '起始'])
    raw_max = get('max', ['max', 'maximum', 'end', 'to', 'hi', 'upper', '最大值', '结束'])
    values, labels, tick_px = parse_ticks(raw_ticks)
    axis_note = None
    if not values and labels:
        parsed = [parse_number(lb) for lb in labels]
        if parsed and all(v is not None for v in parsed):
            values = [float(v) for v in parsed]
        else:
            values = [float(k) for k in range(len(labels))]
            axis_note = 'categorical labels mapped to ordinal 0..n-1'
    if labels is None or isinstance(raw_ticks, str):
        pref = ['tick_labels', 'ticklabels', 'tick_texts', 'labels', '刻度标签', '刻度文字']
        if which == 'x':
            pref += ['x_tick_labels', 'xticklabels', 'x_ticklabels', 'x_labels', '横轴刻度标签', '横轴标签']
        else:
            pref += ['y_tick_labels', 'yticklabels', 'y_ticklabels', 'y_labels', '纵轴刻度标签', '纵轴标签']
        raw_lbl = _find(container, pref)
        if raw_lbl is None:
            raw_lbl = _find(meta, pref)
        if isinstance(raw_lbl, list) and values and len(raw_lbl) == len(values):
            labels = [str(x) for x in raw_lbl]
    if raw_tick_px is not None:
        px_list = []
        if isinstance(raw_tick_px, dict):
            tmp = {}
            for k, v in raw_tick_px.items():
                kv = parse_number(k)
                pv = parse_number(v)
                if kv is not None and pv is not None:
                    tmp[kv] = pv
            px_list = [tmp.get(v) for v in values]
        elif isinstance(raw_tick_px, list):
            if raw_tick_px and isinstance(raw_tick_px[0], (list, tuple)):
                tmp = {}
                for pair in raw_tick_px:
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                        kv = parse_number(pair[0])
                        pv = parse_number(pair[1])
                        if kv is not None and pv is not None:
                            tmp[kv] = pv
                px_list = [tmp.get(v) for v in values]
            else:
                px_list = [parse_number(p) for p in raw_tick_px]
        if px_list and values and len(px_list) == len(values) and all(p is not None for p in px_list):
            if tick_px is None or not any(p is not None for p in tick_px):
                tick_px = px_list
            else:
                tick_px = [a if a is not None else b for a, b in zip(tick_px, px_list)]
    vmin, vmax = _parse_range_pair(raw_range)
    if vmin is None:
        vmin = parse_number(raw_min)
    if vmax is None:
        vmax = parse_number(raw_max)
    if vmin is not None and vmax is not None and vmin > vmax:
        vmin, vmax = vmax, vmin
    label_s = str(label) if label is not None else ''
    scale = classify_scale(raw_scale, label_s, is_y=is_y, fallback='linear')
    if not is_y and scale == 'height_ratio':
        scale = 'linear'
    pct_raw = _find(container, ['percent', 'percentage', 'is_percent', '百分比'])
    pct = False
    if isinstance(pct_raw, str):
        pct = pct_raw.strip().lower() in ('1', 'true', 'yes', 'y', '是', '%')
    elif pct_raw is not None:
        pct = bool(pct_raw)
    pct = pct or ('%' in label_s) or (unit is not None and '%' in str(unit))
    factor = 100.0 if pct else 1.0
    return {'label': label_s, 'scale': scale, 'values': values, 'labels': labels, 'tick_px': tick_px,
            'vmin': vmin, 'vmax': vmax, 'percent': pct, 'factor': factor, 'raw_scale': raw_scale,
            'note': axis_note}


def classify_kind(raw):
    if isinstance(raw, bool):
        return 'bar' if raw else 'line'
    if isinstance(raw, dict):
        raw = raw.get('type') or raw.get('kind') or raw.get('name')
    s = str(raw or '').strip().lower().replace('_', '').replace('-', '').replace(' ', '')
    if any(t in s for t in ('bar', 'column', 'stick', 'stem', 'vbar', 'lollipop', '竖棒', '柱', '棒', '竖条', '竖线')):
        return 'bar'
    return 'line'


def _series_from_item(item, fallback=None):
    if isinstance(item, str):
        return {'name': item, 'color': None, 'color_raw': None, 'kind': None, 'kind_explicit': False}
    if isinstance(item, (list, tuple)) and len(item) >= 1:
        raw_col = item[1] if len(item) >= 2 else None
        return {'name': str(item[0]), 'color': parse_color(raw_col), 'color_raw': raw_col,
                'kind': None, 'kind_explicit': False}
    if not isinstance(item, dict):
        return None
    low = {_norm_key(k): v for k, v in item.items()}
    name = None
    for key in ['name', 'label', 'series', 'id', 'title', 'key', '名称', '系列', '系列名称', '显示名称', 'text']:
        nk = _norm_key(key)
        if nk in low and low[nk] not in (None, ''):
            name = str(low[nk])
            break
    if name is None:
        name = fallback
    raw_color = None
    for key in ['color', 'colour', 'hex', 'stroke', 'line_color', 'bar_color', 'rgb', '颜色', '色', '色彩', 'color_hex']:
        nk = _norm_key(key)
        if nk in low and low[nk] not in (None, ''):
            raw_color = low[nk]
            break
    kind_raw = None
    for key in ['chart_type', 'plot_type', 'type', 'kind', 'style', 'mode', 'chart', '图表类型', '类型', '图形']:
        nk = _norm_key(key)
        if nk in low and low[nk] not in (None, ''):
            kind_raw = low[nk]
            break
    return {'name': name, 'color': parse_color(raw_color), 'color_raw': raw_color,
            'kind': classify_kind(kind_raw) if kind_raw is not None else None,
            'kind_explicit': kind_raw is not None}


def parse_series(meta):
    raw = _find(meta, ['series', 'data_series', 'series_list', 'dataseries', 'lines', 'curves', 'groups',
                       'series_info', '数据系列', '系列', '数据组', '图例系列'])
    items = []
    if isinstance(raw, list):
        for it in raw:
            s = _series_from_item(it)
            if s is not None:
                items.append(s)
    elif isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict):
                s = _series_from_item(v, fallback=str(k))
            else:
                s = _series_from_item([k, v])
            if s is not None:
                items.append(s)
    pool = _find(meta, ['colors', 'palette', 'series_colors', 'line_colors', 'curve_colors',
                        '颜色表', '系列颜色', '配色'])
    pool_colors = []
    pool_map = {}
    if isinstance(pool, list):
        for c in pool:
            col = parse_color(c)
            if col is not None:
                pool_colors.append(col)
    elif isinstance(pool, dict):
        for k, v in pool.items():
            col = parse_color(v)
            if col is not None:
                pool_map[str(k)] = col
    for i, s in enumerate(items):
        if s.get('color') is None:
            if s.get('name') in pool_map:
                s['color'] = pool_map[s['name']]
            elif pool_colors and i < len(pool_colors):
                s['color'] = pool_colors[i]
    gtype = None
    if isinstance(meta, dict):
        for k, v in meta.items():
            if (_norm_key(k) in ('charttype', 'plottype', 'graphtype', 'figuretype', 'diagramtype',
                                 '图表类型', '图型', '图表种类') and not isinstance(v, (dict, list))):
                gtype = v
                break
    default_kind = classify_kind(gtype) if gtype is not None else 'line'
    seen = set()
    for i, s in enumerate(items):
        if not s.get('kind_explicit') and s.get('kind') is None:
            s['kind'] = default_kind
        if s.get('kind') is None:
            s['kind'] = 'line'
        nm = s.get('name') or ('series-%d' % (i + 1))
        base = nm
        k = 2
        while nm in seen:
            nm = '%s-%d' % (base, k)
            k += 1
        seen.add(nm)
        s['name'] = nm
    return items


def parse_plot_box(meta, w, h):
    raw = _find(meta, ['plot_box', 'plot_area', 'plot_rect', 'axes_box', 'axes_rect', 'axes_area', 'plot_bounds',
                       'plot_pixel_box', 'plot_pixels', 'frame_box', 'bbox', '坐标框', '绘图区', '绘图区域',
                       'axes_pixel', 'axes_bbox'])
    box = None
    if isinstance(raw, (list, tuple)) and len(raw) >= 4:
        nums = [parse_number(v) for v in raw[:4]]
        if all(n is not None for n in nums):
            a, b, c, d = nums
            if max(nums) <= 1.0001 and min(nums) >= 0:
                box = [a * w, b * h, c * w, d * h]
            elif a < c and b < d and c <= w + 2 and d <= h + 2:
                box = [a, b, c, d]
            elif a < b and c < d and b <= w + 2 and d <= h + 2:
                box = [a, c, b, d]
    elif isinstance(raw, dict):
        low = {_norm_key(k): v for k, v in raw.items()}

        def g(keys):
            for k in keys:
                nk = _norm_key(k)
                if nk in low:
                    n = parse_number(low[nk])
                    if n is not None:
                        return n
            return None
        x0 = g(['left', 'x0', 'xmin', 'l', 'x'])
        y0 = g(['top', 'y0', 'ymin', 't', 'y'])
        x1 = g(['right', 'x1', 'xmax', 'r'])
        y1 = g(['bottom', 'y1', 'ymax', 'b'])
        bw = g(['width', 'w'])
        bh = g(['height', 'h'])
        if x0 is not None and y0 is not None:
            if x1 is None and bw is not None:
                x1 = x0 + bw
            if y1 is None and bh is not None:
                y1 = y0 + bh
        if None not in (x0, y0, x1, y1):
            if max(x0, y0, x1, y1) <= 1.0001:
                box = [x0 * w, y0 * h, x1 * w, y1 * h]
            else:
                box = [x0, y0, x1, y1]
    if box is not None:
        x0, y0, x1, y1 = box
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        if x0 < -1 or y0 < -1 or x1 > w + 1 or y1 > h + 1 or (x1 - x0) < 8 or (y1 - y0) < 8:
            return None
        return [x0, y0, x1, y1]
    return None


def parse_meta(meta):
    if not isinstance(meta, dict):
        raise ValueError('meta.json must contain a JSON object')
    spec = {}
    spec['case_id'] = None
    for key in ['case_id', 'caseId', 'id', '案例编号', '案例号']:
        v = _find(meta, [key])
        if v is not None and not isinstance(v, (dict, list)):
            spec['case_id'] = str(v)
            break
    title = _find(meta, ['title', 'chart_title', 'figure_title', '标题', '图标题'])
    spec['title'] = str(title) if isinstance(title, (str, int, float)) else ''
    spec['x'] = parse_axis(meta, 'x')
    spec['y'] = parse_axis(meta, 'y')
    spec['series'] = parse_series(meta)
    spec['plot_box_raw'] = _find(meta, ['plot_box', 'plot_area', 'plot_rect', 'axes_box', 'axes_rect', 'axes_area',
                                        'plot_bounds', 'plot_pixel_box', 'plot_pixels', 'frame_box', 'bbox', '坐标框',
                                        '绘图区', '绘图区域', 'axes_pixel', 'axes_bbox'])
    spec['baseline'] = parse_number(_find(meta, ['baseline', 'baseline_px', 'zero_line_px', '基线', '基线像素']))
    spec['raw'] = meta
    return spec


def apply_override(meta, override):
    if not isinstance(override, dict):
        return meta
    out = json.loads(json.dumps(meta))
    if 'plot_box' in override and override['plot_box'] is not None:
        out['plot_box'] = override['plot_box']
    if 'baseline' in override:
        out['baseline'] = override['baseline']
    for axis, zh in (('x', '横轴'), ('y', '纵轴')):
        ov = override.get(axis)
        if not isinstance(ov, dict):
            continue
        base = None
        for key in (axis + '_axis', axis, zh):
            if isinstance(out.get(key), dict):
                base = out[key]
                break
        if base is None:
            base = {}
            out[axis + '_axis'] = base
        for k_src, k_dst in (('ticks', 'ticks'), ('tick_labels', 'tick_labels'), ('tick_px', 'tick_px'),
                             ('scale', 'scale'), ('min', 'min'), ('max', 'max'), ('label', 'label')):
            if k_src in ov:
                base[k_dst] = ov[k_src]
    if isinstance(override.get('series'), dict):
        sl = out.get('series')
        if isinstance(sl, list):
            for item in sl:
                if isinstance(item, dict):
                    nm = item.get('name') or item.get('label') or item.get('名称')
                    ov = override['series'].get(nm)
                    if isinstance(ov, dict):
                        item.update(ov)
    return out


def estimate_background(w, h, rgb, box=None, step=None):
    if box is None:
        x0, y0, x1, y1 = 0, 0, w, h
    else:
        x0, y0, x1, y1 = [int(round(v)) for v in box]
        x0 = max(0, min(w - 1, x0))
        x1 = max(x0 + 1, min(w, x1))
        y0 = max(0, min(h - 1, y0))
        y1 = max(y0 + 1, min(h, y1))
    area = (x1 - x0) * (y1 - y0)
    if step is None:
        step = max(1, int(math.sqrt(area / 30000.0)))
    hist = {}
    sums = {}
    for y in range(y0, y1, step):
        base = y * w
        for x in range(x0, x1, step):
            i = (base + x) * 3
            r = rgb[i]
            g = rgb[i + 1]
            b = rgb[i + 2]
            key = (r >> 4, g >> 4, b >> 4)
            hist[key] = hist.get(key, 0) + 1
            acc = sums.get(key)
            if acc is None:
                sums[key] = [r, g, b]
            else:
                acc[0] += r
                acc[1] += g
                acc[2] += b
    if not hist:
        return (255, 255, 255)
    key = max(hist.items(), key=lambda kv: (kv[1], kv[0]))[0]
    n = hist[key]
    acc = sums[key]
    return (int(round(acc[0] / n)), int(round(acc[1] / n)), int(round(acc[2] / n)))


def raster_stats(w, h, rgb, bg):
    n = w * h
    diff = bytearray(n)
    sat = bytearray(n)
    br, bgc, bb = bg
    for i in range(n):
        j = 3 * i
        r = rgb[j]
        g = rgb[j + 1]
        b = rgb[j + 2]
        d = abs(r - br) + abs(g - bgc) + abs(b - bb)
        diff[i] = 255 if d > 255 else d
        mx = r if r > g else g
        if b > mx:
            mx = b
        mn = r if r < g else g
        if b < mn:
            mn = b
        sat[i] = mx - mn
    return diff, sat


def make_ink(w, h, diff, sat, thresh=180, sat_max=90):
    ink = bytearray(w * h)
    for i in range(w * h):
        if diff[i] >= thresh and sat[i] <= sat_max:
            ink[i] = 1
    return ink


def _long_runs_1d(flags, min_len):
    runs = []
    n = len(flags)
    i = 0
    while i < n:
        if flags[i]:
            s = i
            while i < n and flags[i]:
                i += 1
            if i - s >= min_len:
                runs.append((s, i))
        else:
            i += 1
    return runs


def detect_frame(ink, w, h):
    min_h = max(30, int(0.30 * w))
    min_v = max(30, int(0.30 * h))
    hlines = []
    for y in range(h):
        base = y * w
        for a, b in _long_runs_1d(ink[base:base + w], min_h):
            hlines.append({'pos': y + 0.5, 'a': a, 'b': b})
    vlines = []
    for x in range(w):
        col = bytearray(h)
        for y in range(h):
            col[y] = ink[y * w + x]
        for a, b in _long_runs_1d(col, min_v):
            vlines.append({'pos': x + 0.5, 'a': a, 'b': b})

    def merge(lines):
        lines.sort(key=lambda l: l['pos'])
        merged = []
        for l in lines:
            if merged:
                m = merged[-1]
                if abs(l['pos'] - m['pos']) <= 2.01 and not (l['b'] < m['a'] - 4 or l['a'] > m['b'] + 4):
                    n = m['_n'] + 1
                    m['pos'] = m['pos'] + (l['pos'] - m['pos']) / n
                    m['_n'] = n
                    m['a'] = min(m['a'], l['a'])
                    m['b'] = max(m['b'], l['b'])
                    continue
            merged.append(dict(l, _n=1))
        return merged

    hm = merge(hlines)
    vm = merge(vlines)
    hs = sorted(hm, key=lambda l: (-(l['b'] - l['a']), l['pos']))[:14]
    vs = sorted(vm, key=lambda l: (-(l['b'] - l['a']), l['pos']))[:14]
    best = None
    for tl in hs:
        for bl in hs:
            if bl['pos'] <= tl['pos'] + 12:
                continue
            for ll in vs:
                for rl in vs:
                    if rl['pos'] <= ll['pos'] + 12:
                        continue
                    if not (ll['a'] <= tl['pos'] + 8 and ll['b'] >= bl['pos'] - 8):
                        continue
                    if not (rl['a'] <= tl['pos'] + 8 and rl['b'] >= bl['pos'] - 8):
                        continue
                    if not (tl['a'] <= ll['pos'] + 8 and tl['b'] >= rl['pos'] - 8):
                        continue
                    if not (bl['a'] <= ll['pos'] + 8 and bl['b'] >= rl['pos'] - 8):
                        continue
                    ww = rl['pos'] - ll['pos']
                    hh = bl['pos'] - tl['pos']
                    if ww < 0.22 * w or hh < 0.22 * h:
                        continue
                    err = (abs(tl['a'] - ll['pos']) + abs(tl['b'] - rl['pos']) +
                           abs(bl['a'] - ll['pos']) + abs(bl['b'] - rl['pos']) +
                           abs(ll['a'] - tl['pos']) + abs(ll['b'] - bl['pos']) +
                           abs(rl['a'] - tl['pos']) + abs(rl['b'] - bl['pos']))
                    score = ww + hh - 0.6 * err
                    if best is None or score > best[0]:
                        best = (score, {'left': ll['pos'], 'right': rl['pos'], 'top': tl['pos'],
                                        'bottom': bl['pos'], 'has_top': True, 'has_right': True,
                                        'mode': 'box', 'score': score})
    if best is not None:
        return best[1]
    for bl in hs:
        for ll in vs:
            if not (ll['a'] <= bl['pos'] + 8 and ll['b'] >= bl['pos'] - 4):
                continue
            if not (bl['a'] <= ll['pos'] + 8 and bl['b'] >= ll['pos'] + 30):
                continue
            ww = bl['b'] - bl['a']
            hh = ll['b'] - ll['a']
            if ww < 0.22 * w or hh < 0.22 * h:
                continue
            err = abs(bl['a'] - ll['pos']) + abs(ll['b'] - bl['pos'])
            score = ww + hh - 0.8 * err
            if best is None or score > best[0]:
                best = (score, {'left': ll['pos'], 'right': None, 'top': None, 'bottom': bl['pos'],
                                'has_top': False, 'has_right': False, 'mode': 'L', 'score': score})
    if best is not None:
        return best[1]
    for bl in hs:
        ww = bl['b'] - bl['a']
        if ww >= 0.3 * w and (best is None or ww > best[0]):
            best = (ww, {'left': float(bl['a']), 'right': float(bl['b']), 'top': None, 'bottom': bl['pos'],
                         'has_top': False, 'has_right': False, 'mode': 'bottom_only', 'score': ww})
    if best is not None:
        return best[1]
    return {'left': None, 'right': None, 'top': None, 'bottom': None, 'has_top': False, 'has_right': False,
            'mode': 'none', 'score': 0}


def _clusters(idxs, weights, max_gap=0):
    out = []
    cur = []
    for k, idx in enumerate(idxs):
        if cur and idx - cur[-1][0] > max_gap + 1:
            out.append(cur)
            cur = []
        cur.append((idx, weights[k]))
    if cur:
        out.append(cur)
    res = []
    for cl in out:
        wsum = sum(w for _, w in cl)
        if wsum <= 0:
            continue
        center = sum((i + 0.5) * w for i, w in cl) / wsum
        res.append({'px': center, 'width': len(cl), 'weight': wsum})
    return res


def detect_ticks(ink, w, h, frame, mode='outward'):
    res = {'x': [], 'y': []}
    bottom = frame.get('bottom')
    left = frame.get('left')
    if bottom is not None:
        L = max(4, min(12, int(0.016 * h) + 3))
        yb = int(round(bottom))
        if mode == 'outward':
            r0 = yb + 1
            r1 = min(h, r0 + L)
        else:
            r1 = max(0, yb - 1)
            r0 = max(0, r1 - L)
        xa = int(max(0, math.floor((frame.get('left') if frame.get('left') is not None else 0.0) - 2)))
        xb = int(min(w - 1, math.ceil((frame.get('right') if frame.get('right') is not None else float(w - 1)) + 2)))
        cols = []
        weights = []
        min_count = max(2, L // 2)
        for x in range(xa, xb + 1):
            cnt = 0
            for y in range(r0, r1):
                if ink[y * w + x]:
                    cnt += 1
            if cnt >= min_count:
                cols.append(x)
                weights.append(cnt)
        for cl in _clusters(cols, weights, max_gap=0):
            if cl['width'] <= 6:
                res['x'].append(cl['px'])
    if left is not None:
        L = max(4, min(12, int(0.016 * w) + 3))
        xl = int(round(left))
        if mode == 'outward':
            c0 = max(0, xl - L - 1)
            c1 = max(0, xl - 1)
        else:
            c0 = xl + 1
            c1 = min(w, c0 + L)
        ya = int(max(0, math.floor((frame.get('top') if frame.get('top') is not None else 0.0) - 2)))
        yb2 = int(min(h - 1, math.ceil((frame.get('bottom') if frame.get('bottom') is not None else float(h - 1)) + 2)))
        rows = []
        weights = []
        min_count = max(2, L // 2)
        for y in range(ya, yb2 + 1):
            cnt = 0
            for x in range(c0, c1):
                if ink[y * w + x]:
                    cnt += 1
            if cnt >= min_count:
                rows.append(y)
                weights.append(cnt)
        for cl in _clusters(rows, weights, max_gap=0):
            if cl['width'] <= 6:
                res['y'].append(cl['px'])
    return res


class CalibrationError(Exception):
    """Raised when an axis cannot be calibrated."""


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
    if abs(b) < 1e-12:
        return None
    a = mu - b * mp
    resid = math.sqrt(sum(((u - (a + b * p)) / b) ** 2 for p, u in pairs) / n)
    return a, b, resid


def _sign_ok(b, is_y):
    return (b < 0) if is_y else (b > 0)


def _match_ticks(us, det, is_y, tol=3.0):
    us = list(us)
    det = sorted(det)
    if len(us) < 2 or len(det) < 2:
        return None
    best = None
    if len(us) == len(det):
        order = sorted(det, reverse=bool(is_y))
        pairs = [(p, u) for p, u in zip(order, us)]
        fit = _fit_line(pairs)
        if fit is not None and _sign_ok(fit[1], is_y):
            a, b, resid = fit
            span0 = max(p for p, _ in pairs) - min(p for p, _ in pairs)
            best = (len(us), -resid, span0, a, b, resid, pairs)
    nv = min(len(us), 24)
    nd = min(len(det), 40)
    det = det[:nd]
    for i in range(nv):
        for k in range(nv):
            if k == i:
                continue
            du = us[k] - us[i]
            if abs(du) < 1e-12:
                continue
            for j in range(nd):
                for l in range(nd):
                    if l == j:
                        continue
                    dp = det[l] - det[j]
                    if abs(dp) < 1e-9:
                        continue
                    b = du / dp
                    if not _sign_ok(b, is_y):
                        continue
                    a = us[i] - b * det[j]
                    used = set()
                    pairs = []
                    for m in range(nv):
                        pred = (us[m] - a) / b
                        bd = tol
                        bi = -1
                        for q in range(nd):
                            if q in used:
                                continue
                            d = abs(det[q] - pred)
                            if d < bd:
                                bd = d
                                bi = q
                        if bi >= 0:
                            used.add(bi)
                            pairs.append((det[bi], us[m]))
                    n_in = len(pairs)
                    if n_in < 2:
                        continue
                    fit = _fit_line(pairs)
                    if fit is None or not _sign_ok(fit[1], is_y):
                        continue
                    a2, b2, resid2 = fit
                    span2 = max(p for p, _ in pairs) - min(p for p, _ in pairs)
                    key = (n_in, -resid2, span2)
                    if best is None or key > (best[0], best[1], best[2]):
                        best = (n_in, -resid2, span2, a2, b2, resid2, pairs)
    if best is None:
        return None
    return {'a': best[3], 'b': best[4], 'resid': best[5], 'n': best[0], 'pairs': best[6]}


def _make_cal(transform, a, b, resid, method, n_ticks, scale, ticks_px=None, tick_values=None):
    return {'transform': transform, 'a': a, 'b': b, 'resid_px': resid, 'method': method,
            'n_ticks': n_ticks, 'scale': scale,
            'ticks_px': list(ticks_px or []), 'tick_values': list(tick_values or [])}


def cal_px_to_val(cal, p):
    u = cal['a'] + cal['b'] * p
    return _from_u(cal['transform'], u)


def cal_val_to_px(cal, v):
    u = _to_u(cal['transform'], v)
    return (u - cal['a']) / cal['b']


def fallback_cal(low_px, high_px, warnings, name):
    span = high_px - low_px
    if abs(span) < 1e-6:
        span = 1.0
    b = 1.0 / span
    a = -b * low_px
    warnings.append('%s 轴缺少足够刻度信息，已按像素归一化 0-1 估算（不可当作真实物理量）' % name)
    return _make_cal('linear', a, b, 0.0, 'fallback_normalized', 0, 'linear')


def fit_calibration(axis, detected, frame, is_y, warnings, name, low_px=None, high_px=None):
    scale = axis.get('scale') or 'linear'
    if scale not in ('linear', 'log', 'log2', 'ln', 'height_ratio'):
        scale = 'linear'
    if is_y and scale == 'height_ratio':
        transform = 'linear'
    elif scale in ('log', 'log2', 'ln'):
        transform = scale
    else:
        transform = 'linear'
    tag = 'y' if is_y else 'x'
    values = list(axis.get('values') or [])
    labels = axis.get('labels')
    if not values and labels:
        parsed = []
        ok = True
        for lb in labels:
            num = parse_number(lb)
            if num is None:
                ok = False
                break
            parsed.append(num)
        if ok and len(parsed) == len(labels):
            values = parsed
            labels = None
    tpx = list(axis.get('tick_px') or [])
    if tpx and values and len(tpx) == len(values):
        order = sorted(tpx, reverse=bool(is_y))
        pairs = []
        ok = True
        for p, v in zip(order, values):
            try:
                pairs.append((float(p), _to_u(transform, v)))
            except CalibrationError:
                ok = False
                break
        if ok:
            fit = _fit_line(pairs)
            if fit is not None and _sign_ok(fit[1], is_y):
                a, b, resid = fit
                if resid <= 2.0:
                    return _make_cal(transform, a, b, resid, 'meta_tick_px', len(pairs), scale,
                                     [p for p, _ in pairs], values)
    if values and detected and len(values) >= 2 and len(detected) >= 2:
        vv = []
        us = []
        for v in values:
            try:
                us.append(_to_u(transform, v))
                vv.append(v)
            except CalibrationError:
                continue
        if len(vv) >= 2 and len(vv) == len(values):
            m = _match_ticks(us, detected, is_y, tol=3.0)
            if m is not None:
                ps = [p for p, _ in m['pairs']]
                vs = [_from_u(transform, u) for p, u in m['pairs']]
                order = sorted(range(len(ps)), key=lambda i: ps[i])
                return _make_cal(transform, m['a'], m['b'], m['resid'], 'detected_ticks', m['n'], scale,
                                 [ps[i] for i in order], [vs[i] for i in order])
    top = frame.get('top')
    bottom = frame.get('bottom')
    left = frame.get('left')
    right = frame.get('right')
    if is_y and scale == 'height_ratio' and top is not None and bottom is not None and bottom - top > 4:
        factor = float(axis.get('factor') or 1.0)
        vmin_a = axis.get('vmin')
        vmax_a = axis.get('vmax')
        if vmin_a is not None and vmax_a is not None and float(vmax_a) > float(vmin_a):
            v_lo = float(vmin_a)
            v_hi = float(vmax_a)
        else:
            v_lo = 0.0
            if vmax_a is not None and float(vmax_a) > 0:
                v_hi = float(vmax_a)
            else:
                v_hi = factor
        if axis.get('percent') and abs(v_hi - 1.0) < 1e-9 and abs(factor - 100.0) < 1e-9:
            v_hi = factor
        b = -(v_hi - v_lo) / (bottom - top)
        a = v_lo - b * bottom
        warnings.append('y 轴按坐标框高度比例估计：框底为 %g，框顶为 %g' % (v_lo, v_hi))
        return _make_cal('linear', a, b, 0.0, 'frame_height_ratio', 0, scale)
    vmin = axis.get('vmin')
    vmax = axis.get('vmax')
    if vmin is not None and vmax is not None and float(vmax) != float(vmin):
        try:
            u0 = _to_u(transform, float(vmin))
            u1 = _to_u(transform, float(vmax))
        except CalibrationError:
            u0 = float(vmin)
            u1 = float(vmax)
            transform = 'linear'
        p0 = p1 = None
        if is_y and top is not None and bottom is not None and bottom - top > 4:
            p0, p1 = bottom, top
        elif (not is_y) and left is not None and right is not None and right - left > 4:
            p0, p1 = left, right
        if p0 is not None:
            b = (u1 - u0) / (p1 - p0)
            a = u0 - b * p0
            warnings.append('%s 轴依据 meta 给出的范围 [%g, %g] 映射到坐标框' % (tag, vmin, vmax))
            return _make_cal(transform, a, b, 0.0, 'frame_range', 0, scale, [p0, p1], [vmin, vmax])
    if low_px is None or high_px is None:
        if is_y:
            low_px = bottom if bottom is not None else 0.0
            high_px = top if top is not None else 0.0
        else:
            low_px = left if left is not None else 0.0
            high_px = right if right is not None else 0.0
    return fallback_cal(float(low_px), float(high_px), warnings, name)


def build_masks(w, h, rgb, box, bg, colors, tol=46.0, min_t=0.22):
    """Exclusive per-pixel color classification inside box along the bg->color segment model."""
    x0, y0, x1, y1 = [int(v) for v in box]
    n = w * h
    masks = [bytearray(n) for _ in colors]
    counts = [0] * len(colors)
    br, bgc, bb = bg
    segs = []
    for (r, g, b) in colors:
        dr = r - br
        dg = g - bgc
        db = b - bb
        L = dr * dr + dg * dg + db * db
        segs.append((dr, dg, db, L if L > 0 else 1.0))
    tol2 = tol * tol
    for y in range(max(0, y0), min(h, y1)):
        base = y * w
        for x in range(max(0, x0), min(w, x1)):
            i = base + x
            j = 3 * i
            vr = rgb[j] - br
            vg = rgb[j + 1] - bgc
            vb = rgb[j + 2] - bb
            if vr * vr + vg * vg + vb * vb < 64:
                continue
            best = -1
            best_res = tol2 + 1.0
            for k in range(len(segs)):
                dr, dg, db, L = segs[k]
                t = (vr * dr + vg * dg + vb * db) / L
                if t < min_t or t > 1.4:
                    continue
                er = vr - t * dr
                eg = vg - t * dg
                eb = vb - t * db
                res = er * er + eg * eg + eb * eb
                if res <= tol2 and res < best_res:
                    best_res = res
                    best = k
            if best >= 0:
                masks[best][i] = 1
                counts[best] += 1
    return masks, counts


def _loose_mask(w, h, rgb, box, bg, color, tol=78.0, min_t=0.15):
    x0, y0, x1, y1 = [int(v) for v in box]
    mask = bytearray(w * h)
    cnt = 0
    br, bgc, bb = bg
    dr = color[0] - br
    dg = color[1] - bgc
    db = color[2] - bb
    L = dr * dr + dg * dg + db * db
    if L <= 0:
        return mask, 0
    tol2 = tol * tol
    for y in range(max(0, y0), min(h, y1)):
        base = y * w
        for x in range(max(0, x0), min(w, x1)):
            i = base + x
            j = 3 * i
            vr = rgb[j] - br
            vg = rgb[j + 1] - bgc
            vb = rgb[j + 2] - bb
            t = (vr * dr + vg * dg + vb * db) / L
            if t < min_t or t > 1.4:
                continue
            er = vr - t * dr
            eg = vg - t * dg
            eb = vb - t * db
            if er * er + eg * eg + eb * eb <= tol2:
                mask[i] = 1
                cnt += 1
    return mask, cnt


def discover_colors(w, h, rgb, box, bg, exclude=None, k=4, min_count=None):
    x0, y0, x1, y1 = [max(0, int(v)) for v in box]
    x1 = min(w, x1)
    y1 = min(h, y1)
    excl = [tuple(c) for c in (exclude or [])]
    area = max(1, (x1 - x0) * (y1 - y0))
    if min_count is None:
        min_count = max(8, int(area * 0.0002))
    step = max(1, int(math.sqrt(area / 40000.0)))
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
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) < 180:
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
    for key in hist:
        cnt = hist[key]
        if cnt * step * step < min_count:
            continue
        acc = sums[key]
        c = (int(round(acc[0] / acc[3])), int(round(acc[1] / acc[3])), int(round(acc[2] / acc[3])))
        dup = False
        for e in excl:
            if col_dist(c, e) < 60:
                dup = True
                break
        if not dup:
            for other, _ in items:
                if col_dist(c, other) < 60:
                    dup = True
                    break
        if not dup:
            items.append((c, cnt))
    items.sort(key=lambda it: (-it[1], it[0]))
    return [c for c, _ in items[:k]]


def crop_mask(mask, w, box):
    x0, y0, x1, y1 = [int(v) for v in box]
    pw = x1 - x0
    ph = y1 - y0
    lm = bytearray(pw * ph)
    for y in range(ph):
        src = (y + y0) * w + x0
        dst = y * pw
        lm[dst:dst + pw] = mask[src:src + pw]
    return lm, pw, ph


def _components(lm, pw, ph):
    """8-connected components. Returns (comps, owner) with 1-based ids in owner."""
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
                      'w': maxx - minx + 1, 'h': maxy - miny + 1, 'cx': sx / size, 'cy': sy / size})
    return comps, owner


def filter_line_mask(lm, pw, ph, comps=None, owner=None):
    if comps is None or owner is None:
        comps, owner = _components(lm, pw, ph)
    if not comps:
        return bytearray(lm), [], []
    largest = max(c['size'] for c in comps)
    keep = set()
    dropped = []
    for c in comps:
        ok = False
        if c['size'] >= largest:
            ok = True
        elif c['size'] >= 0.25 * largest and c['w'] >= 0.08 * pw:
            ok = True
        elif c['w'] >= 0.30 * pw and c['size'] >= 24:
            ok = True
        elif c['size'] >= 0.45 * largest:
            ok = True
        if ok:
            keep.add(c['id'])
        else:
            dropped.append({'size': c['size'], 'x': c['minx'], 'y': c['miny'], 'w': c['w'], 'h': c['h']})
    out = bytearray(len(lm))
    for i in range(len(lm)):
        o = owner[i]
        if o and o in keep:
            out[i] = 1
    kept = [c['id'] for c in comps if c['id'] in keep]
    return out, kept, dropped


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
            best = min(runs, key=lambda r: abs((r[0] + r[1] + 1) / 2.0 - prev))
            c_best = (best[0] + best[1] + 1) / 2.0
            if (best[1] - best[0] + 1) <= 2 and abs(c_best - prev) > 4.5:
                nxt = _col_runs(lm, pw, x + 1, ph) if x + 1 < pw else []
                near_next = any(abs((r[0] + r[1] + 1) / 2.0 - prev) <= 4.5 for r in nxt)
                near_cur = any(abs((r[0] + r[1] + 1) / 2.0 - prev) <= 4.5 for r in runs)
                if near_next and not near_cur:
                    continue
        c = (best[0] + best[1] + 1) / 2.0
        centers[x] = c
        prev = c
    xs = sorted(centers)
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
        px_img = x0 + x + 0.5
        py_img = y0 + filled[x]
        try:
            vx = cal_px_to_val(calx, px_img)
            vy = cal_px_to_val(caly, py_img)
        except CalibrationError:
            continue
        if not (math.isfinite(vx) and math.isfinite(vy)):
            continue
        points.append({'x': vx, 'y': vy, 'px': px_img, 'py': py_img, 'interp': x in interp})
    return points, {'columns': len(xs), 'interpolated': len(interp)}


def extract_bars(lm, pw, ph, x0, y0, calx, caly, baseline_local=None, notes=None):
    if notes is None:
        notes = []
    cols = {}
    for x in range(pw):
        runs = _col_runs(lm, pw, x, ph)
        if runs:
            cols[x] = runs
    bars = []
    if not cols:
        return bars, notes
    xs_sorted = sorted(cols)
    groups = []
    cur = [xs_sorted[0]]
    for x in xs_sorted[1:]:
        if x - cur[-1] <= 1:
            cur.append(x)
        else:
            groups.append(cur)
            cur = [x]
    groups.append(cur)
    for grp in groups:
        minx = grp[0]
        maxx = grp[-1]
        gw = maxx - minx + 1
        tops = []
        bottoms = []
        wsum = 0.0
        wx = 0.0
        for x in grp:
            runs = cols[x]
            run = max(runs, key=lambda r: r[1])
            s, e = run
            b_bot = e + 1.0
            if baseline_local is not None and abs(b_bot - baseline_local) > 3.5:
                continue
            tops.append(float(s))
            bottoms.append(b_bot)
            wcol = e - s + 1
            wsum += wcol
            wx += wcol * (x + 0.5)
        if not tops or wsum <= 0:
            continue
        if len(tops) < max(1, int(0.6 * gw)):
            continue
        rows = {}
        for x in grp:
            for s, e in cols[x]:
                for yy in range(s, e + 1):
                    rows[yy] = rows.get(yy, 0) + 1
        s_top = int(round(min(tops)))
        b_bottom = max(bottoms)
        hgt = max(1, int(round(b_bottom - s_top)))
        stem_rows = []
        for yy in range(s_top + hgt // 2, int(round(b_bottom))):
            if yy in rows:
                stem_rows.append(rows[yy])
        stem_w = sorted(stem_rows)[len(stem_rows) // 2] if stem_rows else gw
        max_row = max(rows.values()) if rows else gw
        top_px_local = sorted(tops)[len(tops) // 2]
        py_local = top_px_local
        note_kind = 'bar'
        if stem_w <= 6 and max_row >= stem_w + 2:
            py_local = top_px_local + max_row / 2.0
            note_kind = 'marker_head'
        cx_local = wx / wsum
        px_img = x0 + cx_local
        py_img = y0 + py_local
        try:
            vx = cal_px_to_val(calx, px_img)
            vy = cal_px_to_val(caly, py_img)
        except CalibrationError:
            continue
        if not (math.isfinite(vx) and math.isfinite(vy)):
            continue
        if baseline_local is not None and b_bottom < baseline_local - 3.5:
            notes.append('bar at x=%.4g does not reach baseline' % vx)
        bars.append({'x': vx, 'y': vy, 'px': px_img, 'py': py_img,
                     'px_left': x0 + float(minx), 'px_right': x0 + float(maxx + 1),
                     'top_px': y0 + top_px_local, 'bottom_px': y0 + b_bottom, 'kind': note_kind})
    return bars, notes


def fmt_num(v, sig=6):
    if v is None:
        return ''
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return ''
    if f == 0:
        return '0'
    return '%.*g' % (sig, f)


def write_csv(path, rows):
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        wr = csv.writer(fh, lineterminator=chr(10))
        wr.writerow(['series', 'x', 'y'])
        for name, x, y in rows:
            if isinstance(x, str):
                wr.writerow([name, x, y])
            else:
                wr.writerow([name, fmt_num(x), fmt_num(y)])


def _fmt_tick(v):
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    f = float(v)
    if f == 0:
        return '0'
    a = abs(f)
    if a >= 1e6 or a < 1e-3:
        return '%.4g' % f
    s = ('%.6f' % f).rstrip('0').rstrip('.')
    return s if s not in ('-0', '') else '0'


def _nice_ticks(vmin, vmax, n=5):
    if vmax < vmin:
        vmin, vmax = vmax, vmin
    span = vmax - vmin
    if span <= 0:
        return [vmin]
    raw = span / float(max(1, n))
    mag = 10.0 ** math.floor(math.log10(raw))
    step = 10.0 * mag
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= m * mag:
            step = m * mag
            break
    start = math.ceil(vmin / step - 1e-9) * step
    out = []
    v = start
    guard = 0
    while v <= vmax + step * 1e-6 and guard < 200:
        out.append(round(v, 10))
        v += step
        guard += 1
    return out


def _axis_tick_marks(cal, axis, lo_px, hi_px):
    tpx = cal.get('ticks_px') or []
    tvals = cal.get('tick_values') or []
    labels = axis.get('labels')
    out = []
    if tpx and len(tpx) == len(tvals):
        for k in range(len(tpx)):
            if labels and len(labels) == len(tpx):
                lab = str(labels[k])
            else:
                lab = _fmt_tick(tvals[k])
                if axis.get('percent') and not lab.endswith('%'):
                    lab = lab + '%'
            out.append((float(tpx[k]), lab))
        return out
    vals = None
    tr = cal.get('transform') or 'linear'
    if cal['method'] == 'frame_height_ratio':
        try:
            v_lo = cal_px_to_val(cal, lo_px)
            v_hi = cal_px_to_val(cal, hi_px)
            vals = _nice_ticks(min(v_lo, v_hi), max(v_lo, v_hi), 4)
        except CalibrationError:
            vals = []
    elif tr == 'linear':
        try:
            v_lo = cal_px_to_val(cal, lo_px)
            v_hi = cal_px_to_val(cal, hi_px)
            vals = _nice_ticks(min(v_lo, v_hi), max(v_lo, v_hi), 5)
        except CalibrationError:
            vals = []
    else:
        base = 10.0 if tr == 'log' else (2.0 if tr == 'log2' else math.e)
        try:
            v_lo = cal_px_to_val(cal, lo_px)
            v_hi = cal_px_to_val(cal, hi_px)
            if v_lo > 0 and v_hi > 0:
                lo_v = min(v_lo, v_hi)
                hi_v = max(v_lo, v_hi)
                e0 = int(math.floor(math.log(lo_v) / math.log(base) + 1e-9))
                e1 = int(math.ceil(math.log(hi_v) / math.log(base) - 1e-9))
                if e1 - e0 <= 8:
                    vals = [base ** e for e in range(e0, e1 + 1)]
                else:
                    vals = []
        except CalibrationError:
            vals = []
    if not vals:
        return out
    for v in vals:
        try:
            p = cal_val_to_px(cal, v)
        except CalibrationError:
            continue
        if axis.get('percent') and cal['method'] == 'frame_height_ratio':
            lab = _fmt_tick(v) + '%'
        else:
            lab = _fmt_tick(v)
        out.append((p, lab))
    return out


def _svg_num(v, nd=2):
    s = ('%.*f' % (nd, float(v))).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def render_svg(w, h, spec, calx, caly, frame, plot_box, series_out, baseline_px=None):
    ET.register_namespace('', 'http://www.w3.org/2000/svg')
    x0, y0, x1, y1 = plot_box
    root = ET.Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'width': str(w), 'height': str(h),
                              'viewBox': '0 0 %d %d' % (w, h)})
    ET.SubElement(root, 'title').text = str(spec.get('title') or 'digitized chart')
    ET.SubElement(root, 'rect', {'class': 'background', 'x': '0', 'y': '0', 'width': str(w), 'height': str(h),
                                 'fill': '#ffffff'})
    mode = frame.get('mode') or 'none'
    left = frame.get('left')
    right = frame.get('right')
    top = frame.get('top')
    bottom = frame.get('bottom')
    if mode == 'none':
        left, right, top, bottom = x0, x1, y0, y1
    if left is None:
        left = x0
    if right is None:
        right = x1
    if bottom is None:
        bottom = y1
    if top is None:
        top = y0
    g_ax = ET.SubElement(root, 'g', {'class': 'axes'})
    spine = {'stroke': '#1e1e1e', 'stroke-width': '1.5', 'stroke-linecap': 'square'}
    ET.SubElement(g_ax, 'line', dict(spine, **{'x1': _svg_num(left), 'y1': _svg_num(bottom),
                                                'x2': _svg_num(right), 'y2': _svg_num(bottom)}))
    ET.SubElement(g_ax, 'line', dict(spine, **{'x1': _svg_num(left), 'y1': _svg_num(top),
                                                'x2': _svg_num(left), 'y2': _svg_num(bottom)}))
    if frame.get('has_top') and top is not None:
        ET.SubElement(g_ax, 'line', dict(spine, **{'x1': _svg_num(left), 'y1': _svg_num(top),
                                                    'x2': _svg_num(right), 'y2': _svg_num(top)}))
    if frame.get('has_right') and right is not None:
        ET.SubElement(g_ax, 'line', dict(spine, **{'x1': _svg_num(right), 'y1': _svg_num(top),
                                                    'x2': _svg_num(right), 'y2': _svg_num(bottom)}))
    tick_len = 6.0
    g_xt = ET.SubElement(root, 'g', {'class': 'x-ticks'})
    for p, lab in _axis_tick_marks(calx, spec['x'], left, right):
        ET.SubElement(g_xt, 'line', {'class': 'tick', 'x1': _svg_num(p), 'y1': _svg_num(bottom),
                                     'x2': _svg_num(p), 'y2': _svg_num(bottom + tick_len),
                                     'stroke': '#1e1e1e', 'stroke-width': '1.2'})
        ET.SubElement(g_xt, 'text', {'class': 'tick-label', 'x': _svg_num(p), 'y': _svg_num(bottom + tick_len + 13),
                                     'text-anchor': 'middle', 'font-size': '11', 'fill': '#222222'}).text = str(lab)
    g_yt = ET.SubElement(root, 'g', {'class': 'y-ticks'})
    for p, lab in _axis_tick_marks(caly, spec['y'], bottom, top):
        ET.SubElement(g_yt, 'line', {'class': 'tick', 'x1': _svg_num(left), 'y1': _svg_num(p),
                                     'x2': _svg_num(left - tick_len), 'y2': _svg_num(p),
                                     'stroke': '#1e1e1e', 'stroke-width': '1.2'})
        ET.SubElement(g_yt, 'text', {'class': 'tick-label', 'x': _svg_num(left - tick_len - 4), 'y': _svg_num(p + 4),
                                     'text-anchor': 'end', 'font-size': '11', 'fill': '#222222'}).text = str(lab)
    ttl = str(spec.get('title') or '')
    if ttl:
        ET.SubElement(root, 'text', {'class': 'chart-title', 'x': _svg_num(w / 2.0), 'y': '22',
                                     'text-anchor': 'middle', 'font-size': '15', 'font-weight': 'bold',
                                     'fill': '#111111'}).text = ttl
    xl = spec['x'].get('label')
    if xl:
        ET.SubElement(root, 'text', {'class': 'axis-label x-axis-label', 'x': _svg_num((x0 + x1) / 2.0),
                                     'y': _svg_num(h - 10), 'text-anchor': 'middle', 'font-size': '12',
                                     'fill': '#111111'}).text = str(xl)
    yl = spec['y'].get('label')
    if yl:
        cy = (y0 + y1) / 2.0
        ET.SubElement(root, 'text', {'class': 'axis-label y-axis-label', 'x': '16', 'y': _svg_num(cy),
                                     'text-anchor': 'middle', 'font-size': '12', 'fill': '#111111',
                                     'transform': 'rotate(-90 16 %s)' % _svg_num(cy)}).text = str(yl)
    base_px = baseline_px if baseline_px is not None else bottom
    for s in series_out:
        name = s['name']
        g = ET.SubElement(root, 'g', {'class': 'data-series', 'data-series': str(name), 'data-kind': s['kind'],
                                      'data-index': str(s['index'])})
        if s['kind'] == 'bar':
            for b in s['points']:
                px = cal_val_to_px(calx, b['x'])
                py_top = cal_val_to_px(caly, b['y'])
                wd = max(1.0, float(b.get('px_right', px + 3.0)) - float(b.get('px_left', px - 3.0)))
                top_px = min(py_top, base_px)
                hgt = abs(base_px - py_top)
                ET.SubElement(g, 'rect', {'class': 'data-bar', 'data-series': str(name),
                                          'x': _svg_num(px - wd / 2.0), 'y': _svg_num(top_px),
                                          'width': _svg_num(wd), 'height': _svg_num(hgt), 'fill': s['color']})
        else:
            pts = []
            for p in s['points']:
                pts.append('%s,%s' % (_svg_num(cal_val_to_px(calx, p['x'])), _svg_num(cal_val_to_px(caly, p['y']))))
            ET.SubElement(g, 'polyline', {'class': 'data-line', 'data-series': str(name), 'fill': 'none',
                                          'stroke': s['color'], 'stroke-width': '2.2',
                                          'stroke-linejoin': 'round', 'stroke-linecap': 'round',
                                          'points': ' '.join(pts)})
    g_leg = ET.SubElement(root, 'g', {'class': 'legend'})
    if series_out:
        line_h = 16
        maxlen = max(len(str(s['name'])) for s in series_out)
        bw = 34 + maxlen * 6.5
        bh = 8 + line_h * len(series_out)
        bx = x1 - bw - 8
        by = y0 + 8
        ET.SubElement(g_leg, 'rect', {'class': 'legend-box', 'x': _svg_num(bx), 'y': _svg_num(by),
                                      'width': _svg_num(bw), 'height': _svg_num(bh), 'rx': '3',
                                      'fill': '#ffffff', 'fill-opacity': '0.88', 'stroke': '#999999',
                                      'stroke-width': '0.8'})
        for k, s in enumerate(series_out):
            cyy = by + 4 + line_h * k + line_h / 2.0
            if s['kind'] == 'bar':
                ET.SubElement(g_leg, 'rect', {'class': 'legend-swatch', 'x': _svg_num(bx + 8),
                                              'y': _svg_num(cyy - 4), 'width': _svg_num(14),
                                              'height': _svg_num(8), 'fill': s['color']})
            else:
                ET.SubElement(g_leg, 'line', {'class': 'legend-swatch', 'x1': _svg_num(bx + 8), 'y1': _svg_num(cyy),
                                              'x2': _svg_num(bx + 22), 'y2': _svg_num(cyy),
                                              'stroke': s['color'], 'stroke-width': '2.2'})
            ET.SubElement(g_leg, 'text', {'class': 'legend-label', 'x': _svg_num(bx + 28),
                                          'y': _svg_num(cyy + 4), 'font-size': '11', 'fill': '#222222'}).text = str(s['name'])
    meta = {
        'generator': 'graphics-curve digitize.py',
        'image_size': [w, h],
        'plot_box': [round(float(v), 2) for v in (x0, y0, x1, y1)],
        'baseline_px': round(float(base_px), 2),
        'calibration': {
            'x': {'transform': calx['transform'], 'a': calx['a'], 'b': calx['b'], 'method': calx['method'],
                  'ticks_px': [round(float(v), 3) for v in calx.get('ticks_px', [])],
                  'tick_values': calx.get('tick_values', [])},
            'y': {'transform': caly['transform'], 'a': caly['a'], 'b': caly['b'], 'method': caly['method'],
                  'ticks_px': [round(float(v), 3) for v in caly.get('ticks_px', [])],
                  'tick_values': caly.get('tick_values', [])},
        },
        'series': [{'name': s['name'], 'kind': s['kind'], 'color': s['color'], 'count': len(s['points'])}
                   for s in series_out],
        'note': 'digitized by visual estimation; editable vector redraw, source bitmap not embedded',
    }
    ET.SubElement(root, 'metadata', {'id': 'curve-metadata'}).text = json.dumps(meta, ensure_ascii=False)
    xml = '<?xml version="1.0" encoding="UTF-8"?>' + chr(10) + ET.tostring(root, encoding='unicode') + chr(10)
    return xml


def _tag_of(el):
    t = el.tag
    return t.rsplit('}', 1)[-1] if '}' in t else t


def verify_directory(outdir):
    issues = []
    info = {'ok': False, 'issues': issues, 'counts': {}, 'max_px_deviation': None}
    csv_path = os.path.join(outdir, 'data.csv')
    svg_path = os.path.join(outdir, 'figure.svg')
    by_series = {}
    rows = []
    if not os.path.isfile(csv_path):
        issues.append('data.csv missing')
    else:
        with open(csv_path, encoding='utf-8-sig', newline='') as fh:
            rd = csv.reader(fh)
            header = next(rd, None)
            if header != ['series', 'x', 'y']:
                issues.append('data.csv header must be series,x,y (got %r)' % (header,))
            for li, rec in enumerate(rd, start=2):
                if not rec or all(not c.strip() for c in rec):
                    continue
                if len(rec) != 3:
                    issues.append('data.csv line %d: expected 3 columns' % li)
                    continue
                name, xs, ys = rec[0].strip(), rec[1].strip(), rec[2].strip()
                try:
                    xv = float(xs)
                    yv = float(ys)
                    if not (math.isfinite(xv) and math.isfinite(yv)):
                        raise ValueError
                except ValueError:
                    issues.append('data.csv line %d: non-finite or non-numeric value' % li)
                    continue
                by_series.setdefault(name, []).append((xv, yv))
                rows.append((name, xv, yv))
        info['counts']['csv_rows'] = len(rows)
        info['counts']['csv_series'] = len(by_series)
    if not os.path.isfile(svg_path):
        issues.append('figure.svg missing')
        return info
    with open(svg_path, 'rb') as fh:
        raw = fh.read()
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        issues.append('figure.svg is not valid UTF-8')
        return info
    low = text.lower()
    if 'data:image' in low or 'base64' in low:
        issues.append('figure.svg embeds raster data (data:image/base64)')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        issues.append('figure.svg is not well-formed XML: %s' % exc)
        return info
    tags = {}
    for el in root.iter():
        t = _tag_of(el)
        tags[t] = tags.get(t, 0) + 1
    info['counts']['text_elements'] = tags.get('text', 0)
    info['counts']['polyline_elements'] = tags.get('polyline', 0)
    info['counts']['rect_elements'] = tags.get('rect', 0)
    if tags.get('image', 0) > 0:
        issues.append('figure.svg contains <image> element (bitmap embedding forbidden)')
    if tags.get('text', 0) < 2:
        issues.append('figure.svg has too few <text> elements for editability')
    meta = None
    for el in root.iter():
        if _tag_of(el) == 'metadata' and el.get('id') == 'curve-metadata':
            try:
                meta = json.loads(el.text or '')
            except Exception:
                issues.append('curve metadata JSON is corrupted')
    if meta is None:
        issues.append('curve metadata block missing')
    svg_data = {}
    for el in root.iter():
        t = _tag_of(el)
        cls = el.get('class') or ''
        series = el.get('data-series')
        if series is None:
            continue
        if t == 'polyline' and 'data-line' in cls.split():
            pts = []
            for pair in (el.get('points') or '').split():
                if ',' not in pair:
                    issues.append('bad polyline point %r' % pair)
                    continue
                a, b = pair.split(',', 1)
                try:
                    pts.append((float(a), float(b)))
                except ValueError:
                    issues.append('bad polyline point %r' % pair)
            svg_data.setdefault(series, {'kind': 'line', 'pts': []})['pts'].extend(pts)
        elif t == 'rect' and 'data-bar' in cls.split():
            try:
                x = float(el.get('x'))
                y = float(el.get('y'))
                wd = float(el.get('width'))
                hg = float(el.get('height'))
            except (TypeError, ValueError):
                issues.append('bar rect missing geometry')
                continue
            svg_data.setdefault(series, {'kind': 'bar', 'bars': []})['bars'].append((x + wd / 2.0, y, wd, hg))
    info['counts']['svg_series'] = len(svg_data)
    for name in by_series:
        if name not in svg_data:
            issues.append('series %r present in data.csv but not drawn in figure.svg' % name)
    if meta is not None and isinstance(meta.get('calibration'), dict):
        calx = meta['calibration']['x']
        caly = meta['calibration']['y']
        maxdev = 0.0
        for name in by_series:
            if name not in svg_data:
                continue
            s = svg_data[name]
            pts = by_series[name]
            if s['kind'] == 'bar':
                if len(s['bars']) != len(pts):
                    issues.append('series %r: CSV has %d rows but SVG has %d bars' % (name, len(pts), len(s['bars'])))
                for (xv, yv), b in zip(pts, s['bars']):
                    px = cal_val_to_px(calx, xv)
                    py = cal_val_to_px(caly, yv)
                    d = max(abs(py - b[1]), abs(px - b[0]))
                    maxdev = max(maxdev, d)
                    if d > 0.1:
                        issues.append('series %r: bar at x=%.6g deviates %.3f px from CSV' % (name, xv, d))
                        break
            else:
                if len(s['pts']) != len(pts):
                    issues.append('series %r: CSV has %d rows but SVG polyline has %d points' % (name, len(pts), len(s['pts'])))
                for (xv, yv), (pxs, pys) in zip(pts, s['pts']):
                    px = cal_val_to_px(calx, xv)
                    py = cal_val_to_px(caly, yv)
                    d = max(abs(px - pxs), abs(py - pys))
                    maxdev = max(maxdev, d)
                    if d > 0.1:
                        issues.append('series %r: point deviates %.3f px from CSV' % (name, d))
                        break
        info['max_px_deviation'] = round(maxdev, 4)
    elif by_series:
        issues.append('cannot cross-check CSV and SVG without calibration metadata')
    info['ok'] = len(issues) == 0
    return info


def _load_json(path):
    with open(path, encoding='utf-8-sig') as fh:
        return json.load(fh)


def _guess_case_id(case, meta):
    for src in (case, meta):
        if isinstance(src, dict):
            for key in ('case_id', 'caseId', 'id', 'task_id', 'taskId'):
                v = src.get(key)
                if isinstance(v, (str, int)) and str(v).strip():
                    return str(v).strip()
    return 'unknown-case'


def _extract_contract(case):
    if not isinstance(case, dict):
        return []
    req = []

    def add_fields(v):
        if isinstance(v, str):
            req.append(v)
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str):
                    req.append(x)
                elif isinstance(x, dict):
                    nm = x.get('name') or x.get('path') or x.get('file') or x.get('key')
                    if nm:
                        req.append(str(nm))
        elif isinstance(v, dict):
            for k in ('required', 'required_fields', 'fields', 'result_fields', 'keys',
                      'required_keys', 'items'):
                if k in v:
                    add_fields(v[k])
                    break

    for key in ('output_contract', 'outputContract', 'result_contract', 'resultContract',
                'result_schema', 'resultSchema'):
        if key in case:
            add_fields(case[key])
    for key in ('required_result_fields', 'result_fields', 'required_fields', 'output_fields'):
        if key in case:
            add_fields(case[key])
    seen = set()
    out = []
    for f in req:
        f = str(f).strip()
        if f and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def _rng(vals):
    if not vals:
        return None
    return [min(vals), max(vals)]


def _error_svg(w, h, msg):
    ET.register_namespace('', 'http://www.w3.org/2000/svg')
    root = ET.Element('svg', {'xmlns': 'http://www.w3.org/2000/svg', 'width': str(w), 'height': str(h),
                              'viewBox': '0 0 %d %d' % (w, h)})
    ET.SubElement(root, 'rect', {'class': 'background', 'x': '0', 'y': '0', 'width': str(w), 'height': str(h),
                                 'fill': '#ffffff'})
    ET.SubElement(root, 'text', {'class': 'error-message', 'x': '16', 'y': str(max(24, h // 2)),
                                 'font-size': '13', 'fill': '#aa2222'}).text = str(msg)
    return '<?xml version="1.0" encoding="UTF-8"?>' + chr(10) + ET.tostring(root, encoding='unicode') + chr(10)


def _dump_result(path, result):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write(chr(10))


def _finalize_result(result, case):
    req = _extract_contract(case)
    result['contract_required_fields'] = req
    missing = [f for f in req if f not in result]
    for f in missing:
        if isinstance(f, str) and f.isidentifier():
            result[f] = None
    result['contract_missing_fields'] = missing
    rname = os.path.basename((result.get('artifacts') or {}).get('result_json') or 'result.json')
    if 'output_files' not in result:
        result['output_files'] = ['data.csv', 'figure.svg', rname]
    return result


def _analyze(meta, image_path, warnings, notes):
    spec = parse_meta(meta)
    for tag in ('x', 'y'):
        if spec[tag].get('note'):
            notes.append('%s 轴: %s' % (tag, spec[tag]['note']))
    w, h, rgb = load_image(image_path)
    plot_box = parse_plot_box(meta, w, h)
    if plot_box is not None:
        x0 = max(0, min(w - 4, int(round(plot_box[0]))))
        x1 = max(x0 + 4, min(w, int(round(plot_box[2]))))
        y0 = max(0, min(h - 4, int(round(plot_box[1]))))
        y1 = max(y0 + 4, min(h, int(round(plot_box[3]))))
        frame = {'left': float(plot_box[0]), 'right': float(plot_box[2]), 'top': float(plot_box[1]),
                 'bottom': float(plot_box[3]), 'has_top': True, 'has_right': True, 'mode': 'meta'}
        notes.append('plot box taken from meta.json')
        bg = estimate_background(w, h, rgb, (x0, y0, x1, y1))
        diff, sat = raster_stats(w, h, rgb, bg)
        ink = make_ink(w, h, diff, sat)
    else:
        bg = estimate_background(w, h, rgb)
        diff, sat = raster_stats(w, h, rgb, bg)
        ink = make_ink(w, h, diff, sat)
        frame = detect_frame(ink, w, h)
        if frame['mode'] == 'none':
            frame = {'left': 0.06 * w, 'right': 0.94 * w, 'top': 0.06 * h, 'bottom': 0.94 * h,
                     'has_top': False, 'has_right': False, 'mode': 'assumed'}
            warnings.append('未检测到坐标框，按整图内缩 6% 作为估算范围')
        left_px = frame['left'] if frame.get('left') is not None else 0.0
        right_px = frame['right'] if frame.get('right') is not None else float(w)
        top_px = frame['top'] if frame.get('top') is not None else 0.0
        bottom_px = frame['bottom'] if frame.get('bottom') is not None else float(h)
        inset = 2.0
        x0 = max(0, min(w - 4, int(math.ceil(left_px + inset))))
        x1 = max(x0 + 4, min(w, int(math.floor(right_px - inset))))
        y0 = max(0, min(h - 4, int(math.ceil(top_px + inset))))
        y1 = max(y0 + 4, min(h, int(math.floor(bottom_px - inset))))
        if frame['mode'] in ('L', 'bottom_only'):
            if frame.get('right') is None:
                x1 = max(x0 + 4, w - 1)
            if frame.get('top') is None:
                y0 = 0
            warnings.append('坐标框仅部分被识别（模式 %s），未识别边按图像边界估计' % frame['mode'])
        bg = estimate_background(w, h, rgb, (x0, y0, x1, y1))
    det = detect_ticks(ink, w, h, frame, mode='outward')
    if not det['x'] or not det['y']:
        det2 = detect_ticks(ink, w, h, frame, mode='inward')
        if len(det2['x']) + len(det2['y']) > len(det['x']) + len(det['y']):
            det = det2
            notes.append('刻度线按向内方向检测')
    low_y = frame['bottom'] if frame.get('bottom') is not None else float(y1)
    high_y = frame['top'] if frame.get('top') is not None else float(y0)
    calx = fit_calibration(spec['x'], det['x'], frame, False, warnings, 'x', low_px=float(x0), high_px=float(x1))
    caly = fit_calibration(spec['y'], det['y'], frame, True, warnings, 'y', low_px=float(low_y), high_px=float(high_y))
    box_i = (x0, y0, x1, y1)
    series_in = spec['series']
    if not series_in:
        found = discover_colors(w, h, rgb, box_i, bg, exclude=[], k=3)
        for idx, c in enumerate(found):
            series_in.append({'name': 'series-%d' % (idx + 1), 'color': c, 'color_raw': None, 'kind': 'line'})
            warnings.append('series-%d 颜色由自动发现得到: %s' % (idx + 1, color_hex(c)))
        if not found:
            warnings.append('meta.json 未提供系列且未发现可辨认的彩色数据')
    known = [s['color'] for s in series_in if s.get('color') is not None]
    auto_pool = None
    if any(s.get('color') is None for s in series_in):
        auto_pool = discover_colors(w, h, rgb, box_i, bg, exclude=known, k=6)
    for s in series_in:
        if s.get('color') is None:
            if auto_pool:
                c = auto_pool.pop(0)
                s['color'] = c
                warnings.append('系列 %s 未提供颜色，自动发现颜色 %s' % (s['name'], color_hex(c)))
            else:
                warnings.append('系列 %s 未提供颜色且无法自动发现，跳过' % s['name'])
    valid_idx = [i for i, s in enumerate(series_in) if s.get('color') is not None]
    colors = [series_in[i]['color'] for i in valid_idx]
    if colors:
        masks, counts = build_masks(w, h, rgb, box_i, bg, colors)
    else:
        masks, counts = [], []
    strict_counts = list(counts)

    def _loose_fill():
        for k, i in enumerate(valid_idx):
            if counts[k] == 0:
                lm2, c2 = _loose_mask(w, h, rgb, box_i, bg, colors[k], tol=78.0, min_t=0.15)
                if c2 > 0:
                    masks[k] = lm2
                    counts[k] = c2
                    warnings.append('系列 %s 严格颜色匹配为 0 像素，已使用宽松容差' % series_in[i]['name'])

    _loose_fill()
    if valid_idx and any(strict_counts[k] == 0 for k in range(len(valid_idx))):
        used = [series_in[i]['color'] for i in valid_idx]
        alt = discover_colors(w, h, rgb, box_i, bg, exclude=used, k=len(valid_idx) + 2)
        changed = []
        for k, i in enumerate(valid_idx):
            if strict_counts[k] != 0 or not alt:
                continue
            c_new = alt.pop(0)
            tm, tc = build_masks(w, h, rgb, box_i, bg, [c_new])
            trial_count = tc[0] if tc else 0
            if trial_count <= 0:
                continue
            if counts[k] == 0 or trial_count > 2 * counts[k]:
                series_in[i]['color'] = c_new
                colors[k] = c_new
                changed.append('%s->%s' % (series_in[i]['name'], color_hex(c_new)))
        if changed:
            warnings.append('部分系列在 meta 指定颜色下未找到像素，已用自动发现颜色替换: ' + ', '.join(changed))
            masks, counts = build_masks(w, h, rgb, box_i, bg, colors)
            _loose_fill()
    series_out = []
    rows = []
    partial = False
    baseline_px = spec.get('baseline')
    if baseline_px is None:
        baseline_px = float(frame['bottom']) if frame.get('bottom') is not None else float(y1)
    baseline_local = float(baseline_px) - float(y0)
    for k, i in enumerate(valid_idx):
        s = series_in[i]
        name = s['name']
        kind = s.get('kind') or 'line'
        color = color_hex(s['color'])
        if counts[k] == 0:
            partial = True
            warnings.append('系列 %s 未匹配到任何像素，跳过' % name)
            continue
        lm, pw, ph = crop_mask(masks[k], w, box_i)
        if kind == 'bar':
            bars, bnotes = extract_bars(lm, pw, ph, x0, y0, calx, caly, baseline_local=baseline_local, notes=[])
            bars = _snap_bars(bars, calx)
            pts = [{'x': b['x'], 'y': b['y'], 'px': b['px'], 'py': b['py'],
                    'px_left': b['px_left'], 'px_right': b['px_right']} for b in bars]
            for nt in bnotes:
                notes.append('%s: %s' % (name, nt))
            if not pts:
                partial = True
                warnings.append('系列 %s 未提取到竖棒' % name)
                continue
            kind_used = 'bar'
        else:
            comps, owner = _components(lm, pw, ph)
            fm, kept, dropped = filter_line_mask(lm, pw, ph, comps, owner)
            pts, st = extract_line(fm, pw, ph, x0, y0, calx, caly)
            if not pts:
                pts, st = extract_line(lm, pw, ph, x0, y0, calx, caly)
                warnings.append('系列 %s 连通域过滤后为空，改用原始掩膜' % name)
            if not pts:
                partial = True
                warnings.append('系列 %s 未提取到折线点' % name)
                continue
            if dropped:
                notes.append('%s: 丢弃 %d 个孤立色块（最大 %d 像素），疑似图例或标注' % (name, len(dropped), max(d['size'] for d in dropped)))
            if st.get('interpolated'):
                notes.append('%s: 折线断点补偿插值 %d 列' % (name, st['interpolated']))
            kind_used = 'line'
        for p in pts:
            rows.append((name, p['x'], p['y']))
        xs = [p['x'] for p in pts]
        ys = [p['y'] for p in pts]
        series_out.append({'index': len(series_out), 'name': name, 'color': color, 'kind': kind_used,
                           'points': pts, 'count': len(pts), 'x_range': _rng(xs), 'y_range': _rng(ys)})
    return {'w': w, 'h': h, 'spec': spec, 'frame': frame, 'box': box_i, 'calx': calx, 'caly': caly,
            'baseline_px': float(baseline_px), 'series_out': series_out, 'rows': rows, 'partial': partial,
            'bg': bg}


def _fail(result, out_dir, result_path, case, status, rc, msg, quiet):
    csv_path = os.path.join(out_dir, 'data.csv')
    svg_path = os.path.join(out_dir, 'figure.svg')
    write_csv(csv_path, [])
    with open(svg_path, 'w', encoding='utf-8', newline='') as fh:
        fh.write(_error_svg(480, 240, msg))
    result['status'] = status
    result['error'] = msg
    result['artifacts'] = {'data_csv': 'data.csv', 'figure_svg': 'figure.svg',
                           'result_json': os.path.basename(result_path)}
    result['uncertainties'] = [msg]
    _finalize_result(result, case)
    _dump_result(result_path, result)
    if not quiet:
        print('DIGITIZE ERROR:', msg)
    return 0


def run_pipeline(image_path, meta_path, out_dir, case_path=None, override_path=None, result_path=None, quiet=False):
    os.makedirs(out_dir, exist_ok=True)
    if result_path is None:
        result_path = os.path.join(out_dir, 'result.json')
    csv_path = os.path.join(out_dir, 'data.csv')
    svg_path = os.path.join(out_dir, 'figure.svg')
    warnings = []
    notes = []
    result = {'case_id': 'unknown-case', 'task': 'graphics-curve', 'status': 'error', 'error': None,
              'summary': {}, 'axes': {}, 'series': [], 'artifacts': {}, 'verification': {},
              'uncertainties': [], 'notes': [],
              'method': 'pixel calibration + exclusive color segmentation + connected-component filtering (visual estimation)'}
    meta = None
    case = None
    try:
        meta = _load_json(meta_path)
        if case_path and os.path.isfile(case_path):
            try:
                case = _load_json(case_path)
            except Exception as exc:
                warnings.append('case.json could not be parsed: %s' % exc)
        if override_path and os.path.isfile(override_path):
            meta = apply_override(meta, _load_json(override_path) or {})
        spec = parse_meta(meta)
    except Exception as exc:
        return _fail(result, out_dir, result_path, case, 'error', 2, 'input error: %s' % exc, quiet)
    result['case_id'] = _guess_case_id(case, meta)
    try:
        ctx = _analyze(meta, image_path, warnings, notes)
    except ImageError as exc:
        return _fail(result, out_dir, result_path, case, 'error', 2, 'image decode failed: %s' % exc, quiet)
    except Exception as exc:
        return _fail(result, out_dir, result_path, case, 'error', 1, 'analysis failed: %s: %s' % (type(exc).__name__, exc), quiet)
    w = ctx['w']
    h = ctx['h']
    spec = ctx['spec']
    frame = ctx['frame']
    box = ctx['box']
    calx = ctx['calx']
    caly = ctx['caly']
    series_out = ctx['series_out']
    rows = ctx['rows']
    partial = ctx['partial']
    try:
        write_csv(csv_path, rows)
        svg_series = [{'index': n, 'name': s['name'], 'color': s['color'], 'kind': s['kind'], 'points': s['points']}
                      for n, s in enumerate(series_out)]
        svg_text = render_svg(w, h, spec, calx, caly, frame, [float(v) for v in box], svg_series,
                              baseline_px=ctx['baseline_px'])
        with open(svg_path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(svg_text)
    except Exception as exc:
        return _fail(result, out_dir, result_path, case, 'error', 1,
                     'render failed: %s: %s' % (type(exc).__name__, exc), quiet)
    try:
        ver = verify_directory(out_dir)
    except Exception as exc:
        ver = {'ok': False, 'issues': ['verify crashed: %s: %s' % (type(exc).__name__, exc)]}
    if not ver.get('ok'):
        partial = True
        warnings.append('CSV 与 SVG 往返校验未通过: %s' % '; '.join(str(x) for x in (ver.get('issues') or [])[:4]))
    if not rows:
        partial = True
        warnings.append('未能从图中提取到任何数据点')
    kinds = sorted(set(s['kind'] for s in series_out))
    chart_type = kinds[0] if len(kinds) == 1 else ('mixed' if kinds else 'unknown')
    result['status'] = 'partial' if partial else 'completed'
    result['error'] = None
    result['summary'] = {
        'title': spec.get('title') or '',
        'chart_type': chart_type,
        'image_size': [w, h],
        'n_series': len(series_out),
        'n_points': len(rows),
        'series': [{'name': s['name'], 'kind': s['kind'], 'color': s['color'], 'points': s['count']} for s in series_out],
        'warnings': warnings,
    }
    result['axes'] = {
        'x': {'label': spec['x'].get('label', ''), 'scale': calx['scale'], 'transform': calx['transform'],
              'method': calx['method'], 'n_ticks': calx['n_ticks'], 'resid_px': round(float(calx['resid_px']), 4),
              'tick_values': calx.get('tick_values', [])},
        'y': {'label': spec['y'].get('label', ''), 'scale': caly['scale'], 'transform': caly['transform'],
              'method': caly['method'], 'n_ticks': caly['n_ticks'], 'resid_px': round(float(caly['resid_px']), 4),
              'tick_values': caly.get('tick_values', [])},
    }
    result['series'] = [{'name': s['name'], 'kind': s['kind'], 'color': s['color'], 'points': s['count'],
                         'x_range': s['x_range'], 'y_range': s['y_range'],
                         'source': 'image', 'method': 'visual_estimation'} for s in series_out]
    result['artifacts'] = {'data_csv': 'data.csv', 'figure_svg': 'figure.svg',
                           'result_json': os.path.basename(result_path)}
    result['verification'] = ver
    uncertainties = []
    for tag, cal in (('x', calx), ('y', caly)):
        if cal['method'] in ('frame_height_ratio', 'fallback_normalized', 'frame_range'):
            uncertainties.append('%s 轴刻度为估算标定（%s），数值基于坐标框范围推断' % (tag, cal['method']))
        if cal['resid_px'] is not None and cal['resid_px'] > 1.2:
            uncertainties.append('%s 轴刻度拟合残差 %.2f px 偏大' % (tag, cal['resid_px']))
    uncertainties.append('数据由图像视觉估计恢复，存在像素级（约 0.5-1 px 对应量）读数误差，不等同原始测量记录')
    for nt in notes:
        uncertainties.append(nt)
    for wtxt in warnings:
        uncertainties.append('提示: ' + wtxt)
    result['uncertainties'] = uncertainties
    result['notes'] = notes
    _finalize_result(result, case)
    _dump_result(result_path, result)
    if not quiet:
        print('case_id:', result['case_id'])
        print('axes: x=%s(%d ticks) y=%s(%d ticks) frame=%s' % (calx['method'], calx['n_ticks'], caly['method'], caly['n_ticks'], frame.get('mode')))
        for s in series_out:
            print('series %s [%s %s] %d points' % (s['name'], s['kind'], s['color'], s['count']))
        print('verify:', 'OK' if ver['ok'] else 'FAILED', 'issues=%d' % len(ver['issues']))
    return 0


def _snap_bars(bars, calx):
    tpx = list(calx.get('ticks_px') or [])
    tvals = list(calx.get('tick_values') or [])
    if len(tpx) < 2 or len(tpx) != len(tvals):
        return bars
    pairs = sorted(zip([float(p) for p in tpx], tvals))
    gaps = [pairs[i + 1][0] - pairs[i][0] for i in range(len(pairs) - 1)]
    gaps = [g for g in gaps if g > 0]
    if not gaps:
        return bars
    gaps.sort()
    spacing = gaps[len(gaps) // 2]
    if spacing < 10:
        return bars
    lim = 0.22 * spacing
    for b in bars:
        best = None
        for p, v in pairs:
            d = abs(b['px'] - p)
            if d <= lim and (best is None or d < best[0]):
                best = (d, p, v)
        if best is not None:
            b['px'] = best[1]
            b['x'] = float(best[2])
            b['snapped'] = True
    return bars
