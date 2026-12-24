"""Style token normalization, defaults and contrast checks for graphics-series."""
import json
import os
import re
import xml.etree.ElementTree as ET

SCHEMA = 'graphics-series.style/1'
ROLES = ['primary', 'secondary', 'accent', 'neutral', 'text', 'muted', 'border', 'surface', 'background']
SLOT_DEFAULT = ['primary', 'secondary', 'accent']
DEFAULT_FAMILY = 'Noto Sans SC'
DEFAULTS = {
    'background': '#FFFFFF', 'primary': '#1F4E79', 'neutral': '#595959',
    'text': '#1A1A1A', 'muted': '#5A5A5A', 'border': '#BFC9D4', 'surface': '#F2F5F9',
}
NAMED = {
    'black': '#000000', 'white': '#FFFFFF', 'red': '#FF0000', 'green': '#008000',
    'blue': '#0000FF', 'gray': '#808080', 'grey': '#808080', 'orange': '#FFA500',
    'purple': '#800080', 'yellow': '#FFFF00', 'cyan': '#00FFFF', 'magenta': '#FF00FF',
    'navy': '#000080', 'teal': '#008080', 'brown': '#A52A2A', 'pink': '#FFC0CB',
    '红': '#D62728', '红色': '#D62728', '蓝': '#1F77B4', '蓝色': '#1F77B4',
    '绿': '#2CA02C', '绿色': '#2CA02C', '橙': '#FF7F0E', '橙色': '#FF7F0E',
    '紫': '#9467BD', '紫色': '#9467BD', '黑': '#1A1A1A', '黑色': '#1A1A1A',
    '白': '#FFFFFF', '白色': '#FFFFFF', '灰': '#7F7F7F', '灰色': '#7F7F7F',
    '黄': '#FFD92F', '黄色': '#FFD92F', '青': '#17BECF', '青色': '#17BECF',
}


def _key(s):
    return ''.join(ch for ch in str(s).strip().lower() if ch not in ' _-')


def is_hex(value):
    if not isinstance(value, str) or len(value) != 7 or value[0] != '#':
        return False
    return all(c in '0123456789ABCDEFabcdef' for c in value[1:])


def normalize_color(value):
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    low = s.lower()
    if low in NAMED:
        return NAMED[low]
    if s in NAMED:
        return NAMED[s]
    if low.startswith('0x') and len(low) == 8:
        s = '#' + low[2:]
    if s.startswith('#'):
        h = s[1:]
        if len(h) in (3, 4, 6, 8) and all(c in '0123456789abcdefABCDEF' for c in h):
            if len(h) in (3, 4):
                return ('#' + h[0] * 2 + h[1] * 2 + h[2] * 2).upper()
            return ('#' + h[:6]).upper()
        return None
    if low.startswith('rgb'):
        a = s.find('(')
        b = s.find(')')
        if a < 0 or b < a:
            return None
        parts = [p.strip() for p in s[a + 1:b].split(',')]
        if len(parts) < 3:
            return None
        vals = []
        for p in parts[:3]:
            try:
                v = round(float(p[:-1]) * 2.55) if p.endswith('%') else round(float(p))
            except ValueError:
                return None
            if v < 0 or v > 255:
                return None
            vals.append(v)
        return '#%02X%02X%02X' % tuple(vals)
    return None


def hex_to_rgb(h):
    h = h.lstrip('#')
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb):
    r, g, b = [max(0, min(255, int(round(v)))) for v in rgb]
    return '#%02X%02X%02X' % (r, g, b)


def mix(a, b, t):
    t = max(0.0, min(1.0, float(t)))
    ra, ga, ba = hex_to_rgb(a)
    rb, gb, bb = hex_to_rgb(b)
    return rgb_to_hex((ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t))


def luminance(h):
    def lin(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = hex_to_rgb(h)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def hue_shift(h, deg, min_s=0.55, min_v=0.72):
    r, g, b = [v / 255.0 for v in hex_to_rgb(h)]
    mx, mn = max(r, g, b), min(r, g, b)
    v = max(mx, min_v)
    s = 0.0 if mx == 0 else (mx - mn) / mx
    s = max(s, min_s)
    if mx == mn:
        hue = 0.0
    else:
        d = mx - mn
        if mx == r:
            hue = ((g - b) / d) % 6
        elif mx == g:
            hue = (b - r) / d + 2
        else:
            hue = (r - g) / d + 4
        hue *= 60.0
    hue = (hue + deg) % 360.0
    c = v * s
    x = c * (1 - abs((hue / 60.0) % 2 - 1))
    m = v - c
    if hue < 60:
        rr, gg, bb = c, x, 0
    elif hue < 120:
        rr, gg, bb = x, c, 0
    elif hue < 180:
        rr, gg, bb = 0, c, x
    elif hue < 240:
        rr, gg, bb = 0, x, c
    elif hue < 300:
        rr, gg, bb = x, 0, c
    else:
        rr, gg, bb = c, 0, x
    return rgb_to_hex(((rr + m) * 255, (gg + m) * 255, (bb + m) * 255))


ROLE_ALIASES = {}


def _reg(canon, names):
    for n in names:
        ROLE_ALIASES[_key(n)] = canon


_reg('primary', ['primary', 'main', 'main_color', 'brand', 'brand_color', 'key', 'key_color', '主色', '主题色', '主色调', '主要颜色'])
_reg('secondary', ['secondary', 'second', 'secondary_color', 'sub', 'sub_color', '辅助色', '次要色', '次色'])
_reg('accent', ['accent', 'accent_color', 'highlight', 'highlight_color', 'emphasis', 'focus', '强调色', '点缀色', '高亮色'])
_reg('neutral', ['neutral', 'neutral_color', 'gray', 'grey', '中性色', '灰色'])
_reg('text', ['text', 'text_color', 'ink', 'foreground', 'fg', '文字色', '文本色', '字色', '前景色', '字体颜色'])
_reg('muted', ['muted', 'muted_color', 'subtle', 'secondary_text', 'caption_color', '次要文字', '辅助文字', '弱化色'])
_reg('border', ['border', 'border_color', 'outline', 'outline_color', 'stroke_color', '边框色', '描边色'])
_reg('surface', ['surface', 'surface_color', 'panel', 'panel_color', 'card', 'card_color', 'tile', 'tile_color', 'fill_color', '面板色', '卡片色', '卡片背景', '底色'])
_reg('background', ['background', 'background_color', 'bg', 'bg_color', 'page', 'page_color', '背景色', '背景'])

PALETTE_CONTAINERS = {_key(x) for x in ['palette', 'palette_color', 'palette_colors', 'palettecolors', 'colors', 'colours', 'color_scheme', 'colorscheme', 'color_map', 'colormap', 'color_palette', 'palette_config', '配色', '配色方案', '色彩', '色彩方案', '颜色', '颜色表', '颜色方案', '色板', '主题配色']}
FAMILY_KEYS = {_key(x) for x in ['family', 'font_family', 'fontfamily', 'font', 'typeface', '字体', '主字体', '字体家族', 'font_name', 'fontname']}
FONT_CONTAINERS = {_key(x) for x in ['font', 'typography', 'fonts', '字体', '文字', '字体设置', 'typography_rules']}
SIZE_ALIASES = {'title': 'title', 'heading': 'title', 'h1': 'title', '标题': 'title', '主标题': 'title', '标题字号': 'title', 'label': 'label', 'body': 'label', 'main': 'label', 'text': 'label', '标签': 'label', '正文': 'label', '对象': 'label', 'note': 'note', 'caption': 'note', 'small': 'note', 'sub': 'note', 'footnote': 'note', '注释': 'note', '图注': 'note', '说明': 'note', '脚注': 'note'}
STROKE_KEYS = {_key(x) for x in ['stroke_width', 'line_width', 'border_width', '线宽', '描边宽度']}
STROKE_EMPH_KEYS = {_key(x) for x in ['stroke_width_emphasis', 'emphasis_stroke_width', 'emphasis_width', 'line_width_emphasis', '强调线宽']}
RADIUS_KEYS = {_key(x) for x in ['corner_radius', 'border_radius', 'radius', '圆角', '圆角半径']}
ICON_SIZE_KEYS = {_key(x) for x in ['icon_size', 'glyph_size', '图标大小', '图标尺寸']}
CANVAS_CONTAINERS = {_key(x) for x in ['canvas', 'figure_size', 'canvas_size', '画布', '画布尺寸', 'page_size']}
CANVAS_W_KEYS = {_key(x) for x in ['canvas_width', 'figure_width', '画布宽度', 'canvas_w']}
CANVAS_H_KEYS = {_key(x) for x in ['canvas_height', 'figure_height', '画布高度', 'canvas_h']}
DIRECTION_KEYS = {_key(x) for x in ['direction', 'flow_direction', 'layout_direction', 'reading_direction', 'orientation', '方向', '排版方向', '流程方向', '主方向', '顺序方向']}
SLOTS_KEYS = {_key(x) for x in ['palette_slots', 'color_slots', 'slots', '角色色位', '槽位']}
SIZES_KEYS = {_key(x) for x in ['sizes', 'font_sizes', 'fontsize', '字号', '字体尺寸']}
FLAT_SIZE_KEYS = {
    _key('title_size'): 'title', _key('title_font_size'): 'title', _key('heading_size'): 'title', _key('标题字号'): 'title', _key('主标题字号'): 'title',
    _key('label_size'): 'label', _key('label_font_size'): 'label', _key('body_size'): 'label', _key('body_font_size'): 'label', _key('text_size'): 'label', _key('正文字号'): 'label', _key('标签字号'): 'label',
    _key('note_size'): 'note', _key('note_font_size'): 'note', _key('caption_size'): 'note', _key('caption_font_size'): 'note', _key('small_size'): 'note', _key('图注字号'): 'note', _key('注释字号'): 'note',
    _key('size_title'): 'title', _key('size_label'): 'label', _key('size_note'): 'note',
    _key('font_size_title'): 'title', _key('font_size_label'): 'label', _key('font_size_note'): 'note',
}


def _num(value, lo, hi, integer=False):
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if not isinstance(value, (int, float)):
        return None
    if value < lo or value > hi:
        return None
    return int(round(value)) if integer else round(float(value), 2)


def _walk(obj, path=(), depth=0, out=None, max_depth=8):
    if out is None:
        out = []
    if depth > max_depth:
        return out
    if isinstance(obj, dict):
        out.append((path, obj))
        for k, v in obj.items():
            _walk(v, path + (str(k),), depth + 1, out, max_depth)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _walk(v, path + ('[%d]' % i,), depth + 1, out, max_depth)
    return out


def _last_key(path):
    for seg in reversed(path):
        if not (seg.startswith('[') and seg.endswith(']')):
            return _key(seg)
    return ''


def _path_str(path):
    parts = []
    for seg in path:
        if seg.startswith('[') and seg.endswith(']'):
            if parts:
                parts[-1] = parts[-1] + seg
            else:
                parts.append(seg)
        else:
            parts.append(seg)
    return '.'.join(parts)
def font_stack(family):
    raw = str(family or '').strip()
    parts = []
    for p in raw.split(','):
        p = p.strip().strip('"').strip("'").strip()
        if p:
            parts.append(p)
    if not parts:
        parts = [DEFAULT_FAMILY]
    joined = ' '.join(parts).lower()
    cjk_hints = ('noto sans sc', 'noto sans cjk', 'noto serif sc', 'source han', '思源', 'microsoft yahei', '微软雅黑', 'pingfang', '苹方', 'heiti', '黑体', 'simhei', 'simsun', '宋体', 'songti', 'kaiti', '楷体', 'wqy', 'wenquanyi', 'fangsong', '仿宋', 'dengxian', '等线', 'yahei', 'hiragino')
    cjk = any(h in joined for h in cjk_hints) or any(ord(c) > 0x2E80 for c in joined)
    fallbacks = ['Noto Sans SC', 'Source Han Sans SC', 'Microsoft YaHei', 'PingFang SC', 'DejaVu Sans', 'Arial'] if cjk else ['DejaVu Sans', 'Arial', 'Helvetica', 'Noto Sans SC']
    generic = ('sans-serif', 'serif', 'monospace', 'cursive', 'fantasy', 'system-ui')
    seen = set()
    out = []
    for p in parts + fallbacks:
        k = p.lower()
        if k in generic or k in seen:
            continue
        seen.add(k)
        out.append(p)
    tail = 'serif' if any(p.lower() == 'serif' for p in parts) else 'sans-serif'
    out.append(tail)
    res = []
    for p in out:
        if p.lower() in generic:
            res.append(p.lower())
        else:
            res.append("'" + p.replace("'", '') + "'")
    return ', '.join(res)


def canonical_font(value):
    return ','.join(p.strip().strip('"').strip("'").strip().lower() for p in str(value or '').split(',') if p.strip())


def normalize_direction(value):
    if value is None:
        return None
    k = _key(value)
    table = {}
    for tok in ('lr', 'ltr', 'left-to-right', 'left_to_right', 'lefttoright', 'horizontal', 'row', '从左到右', '从左向右', '横向', '水平', '左到右', '→'):
        table[_key(tok) if tok != '→' else tok] = 'lr'
    for tok in ('rl', 'rtl', 'right-to-left', 'righttoleft', '从右到左', '从右向左', '右到左'):
        table[_key(tok)] = 'rl'
    for tok in ('tb', 'ttb', 'top-to-bottom', 'toptobottom', 'vertical', 'column', 'col', '从上到下', '从上向下', '纵向', '垂直', '上到下', '↓'):
        table[_key(tok) if tok != '↓' else tok] = 'tb'
    for tok in ('bt', 'btt', 'bottom-to-top', 'bottomtotop', '从下到上', '从下向上', '下到上', '↑'):
        table[_key(tok) if tok != '↑' else tok] = 'bt'
    return table.get(k)


def _collect(raw, style_texts=None):
    tokens = {'palette': {}, 'family': None, 'sizes': {}, 'stroke_width': None, 'stroke_emphasis': None,
              'corner_radius': None, 'icon_size': None, 'canvas': {}, 'direction': None, 'slots': None}
    dicts = _walk(raw)
    # palette containers first, then flat role keys
    for path, d in dicts:
        for k, v in d.items():
            if _key(k) not in PALETTE_CONTAINERS:
                continue
            base = _path_str(path + (str(k),))
            if isinstance(v, dict):
                for rk, rv in v.items():
                    role = ROLE_ALIASES.get(_key(rk))
                    if role is None:
                        role = _key(rk)
                        if not role or not all(c.isalnum() for c in role):
                            continue
                    hx = normalize_color(rv)
                    if hx and role not in tokens['palette']:
                        tokens['palette'][role] = {'value': hx, 'path': base + '.' + str(rk)}
            elif isinstance(v, list):
                seq = ['primary', 'secondary', 'accent', 'neutral']
                idx = 0
                for item in v:
                    hx = None
                    role = None
                    if isinstance(item, str):
                        hx = normalize_color(item)
                    elif isinstance(item, dict):
                        for nk in ('role', 'name', 'key', '角色', '名称'):
                            if nk in item and isinstance(item[nk], str):
                                role = ROLE_ALIASES.get(_key(item[nk])) or _key(item[nk])
                                break
                        for vk in ('value', 'color', 'hex', '颜色', '色值'):
                            if vk in item:
                                hx = normalize_color(item[vk])
                                break
                    if hx:
                        if role is None:
                            role = seq[idx] if idx < len(seq) else 'color%d' % (idx + 1)
                        idx += 1
                        if role not in tokens['palette']:
                            tokens['palette'][role] = {'value': hx, 'path': base + '[%d]' % (idx - 1)}
            elif isinstance(v, str):
                hx = normalize_color(v)
                if hx and 'primary' not in tokens['palette']:
                    tokens['palette']['primary'] = {'value': hx, 'path': base}
    for path, d in dicts:
        for k, v in d.items():
            role = ROLE_ALIASES.get(_key(k))
            if role is None or role in tokens['palette']:
                continue
            if isinstance(v, str):
                hx = normalize_color(v)
                if hx:
                    tokens['palette'][role] = {'value': hx, 'path': _path_str(path + (str(k),))}
    # font family
    fam_candidates = []
    order = 0
    for path, d in dicts:
        for k, v in d.items():
            order += 1
            if _key(k) not in FAMILY_KEYS:
                continue
            val = None
            if isinstance(v, str) and normalize_color(v) is None and v.strip():
                val = v.strip()
            elif isinstance(v, list) and v and isinstance(v[0], str):
                val = v[0].strip()
            elif isinstance(v, dict):
                for fk in ('family', 'font_family', 'name', 'primary', '字体', '主字体'):
                    if isinstance(v.get(fk), str) and v[fk].strip():
                        val = v[fk].strip()
                        break
            if val:
                prio = 0 if _last_key(path) in FONT_CONTAINERS else 1
                fam_candidates.append((prio, order, val, _path_str(path + (str(k),))))
    if fam_candidates:
        fam_candidates.sort()
        tokens['family'] = {'value': fam_candidates[0][2], 'path': fam_candidates[0][3]}
    # sizes
    for path, d in dicts:
        for k, v in d.items():
            kk = _key(k)
            base = _path_str(path + (str(k),))
            if kk in SIZES_KEYS and isinstance(v, dict):
                for sk, sv in v.items():
                    extra = _key(sk)
                    role = SIZE_ALIASES.get(extra)
                    if role is None and extra.endswith('size'):
                        role = SIZE_ALIASES.get(extra[:-4])
                    n = _num(sv, 8, 72, True)
                    if role and n and role not in tokens['sizes']:
                        tokens['sizes'][role] = {'value': n, 'path': base + '.' + str(sk)}
            elif kk in FLAT_SIZE_KEYS:
                n = _num(v, 8, 72, True)
                role = FLAT_SIZE_KEYS[kk]
                if n and role not in tokens['sizes']:
                    tokens['sizes'][role] = {'value': n, 'path': base}
    # stroke, radius, icon size, direction, slots, canvas
    for path, d in dicts:
        for k, v in d.items():
            kk = _key(k)
            base = _path_str(path + (str(k),))
            last = _last_key(path)
            if last == 'stroke' and kk in ('width', 'linewidth', 'strokewidth') and tokens['stroke_width'] is None:
                n = _num(v, 0.5, 12)
                if n is not None:
                    tokens['stroke_width'] = {'value': n, 'path': base}
            elif last == 'stroke' and kk in ('widthemphasis', 'emphasiswidth', 'strokewidthemphasis') and tokens['stroke_emphasis'] is None:
                n = _num(v, 0.5, 16)
                if n is not None:
                    tokens['stroke_emphasis'] = {'value': n, 'path': base}
            elif last == 'icon' and kk == 'size' and tokens['icon_size'] is None:
                n = _num(v, 24, 120, True)
                if n is not None:
                    tokens['icon_size'] = {'value': n, 'path': base}
            elif kk in STROKE_KEYS and tokens['stroke_width'] is None:
                n = _num(v, 0.5, 12)
                if n is not None:
                    tokens['stroke_width'] = {'value': n, 'path': base}
            elif kk in STROKE_EMPH_KEYS and tokens['stroke_emphasis'] is None:
                n = _num(v, 0.5, 16)
                if n is not None:
                    tokens['stroke_emphasis'] = {'value': n, 'path': base}
            elif kk in RADIUS_KEYS and tokens['corner_radius'] is None:
                n = _num(v, 0, 40, True)
                if n is not None:
                    tokens['corner_radius'] = {'value': n, 'path': base}
            elif kk in ICON_SIZE_KEYS and tokens['icon_size'] is None:
                n = _num(v, 24, 120, True)
                if n is not None:
                    tokens['icon_size'] = {'value': n, 'path': base}
            elif kk in DIRECTION_KEYS and tokens['direction'] is None:
                dv = normalize_direction(v) if isinstance(v, str) else None
                if dv:
                    tokens['direction'] = {'value': dv, 'path': base}
            elif kk in SLOTS_KEYS and tokens['slots'] is None and isinstance(v, list):
                vals = [str(x).strip() for x in v if isinstance(x, str) and str(x).strip()]
                if vals:
                    tokens['slots'] = {'value': vals, 'path': base}
            elif kk in CANVAS_W_KEYS and 'width' not in tokens['canvas']:
                n = _num(v, 320, 2400, True)
                if n:
                    tokens['canvas']['width'] = {'value': n, 'path': base}
            elif kk in CANVAS_H_KEYS and 'height' not in tokens['canvas']:
                n = _num(v, 240, 2400, True)
                if n:
                    tokens['canvas']['height'] = {'value': n, 'path': base}
    for path, d in dicts:
        if _last_key(path) not in CANVAS_CONTAINERS:
            continue
        base = _path_str(path)
        for wk in ('width', 'w', '宽', '宽度'):
            if wk in d and 'width' not in tokens['canvas']:
                n = _num(d[wk], 320, 2400, True)
                if n:
                    tokens['canvas']['width'] = {'value': n, 'path': base + '.' + wk}
        for hk in ('height', 'h', '高', '高度'):
            if hk in d and 'height' not in tokens['canvas']:
                n = _num(d[hk], 240, 2400, True)
                if n:
                    tokens['canvas']['height'] = {'value': n, 'path': base + '.' + hk}
        if 'width' in d and 'height' in d and isinstance(d.get('size'), str):
            pass
        for sk in ('size', '尺寸'):
            sv = d.get(sk)
            if isinstance(sv, str) and ('x' in sv.lower() or '*' in sv):
                sep = 'x' if 'x' in sv.lower() else '*'
                bits = sv.lower().split(sep)
                if len(bits) == 2:
                    w = _num(bits[0], 320, 2400, True)
                    h = _num(bits[1], 240, 2400, True)
                    if w and h and 'width' not in tokens['canvas'] and 'height' not in tokens['canvas']:
                        tokens['canvas']['width'] = {'value': w, 'path': base + '.' + sk}
                        tokens['canvas']['height'] = {'value': h, 'path': base + '.' + sk}
    auto_texts = collect_style_texts(raw)
    if style_texts:
        auto_texts = auto_texts + list(style_texts)
    style_texts = auto_texts
    for tpath, text in style_texts or []:
        tt = parse_style_text(text, path=tpath)
        for role, item in (tt.get('palette') or {}).items():
            if role not in tokens['palette']:
                tokens['palette'][role] = item
        fam = tt.get('family')
        if fam and not tokens.get('family'):
            tokens['family'] = fam
        for role, item in (tt.get('sizes') or {}).items():
            if role not in tokens['sizes']:
                tokens['sizes'][role] = item
        for key in ('stroke_width', 'stroke_emphasis', 'corner_radius', 'icon_size', 'direction', 'slots'):
            val = tt.get(key)
            if val and not tokens.get(key):
                tokens[key] = val
        for dim, item in (tt.get('canvas') or {}).items():
            if dim not in tokens['canvas']:
                tokens['canvas'][dim] = item
    return tokens


def apply_overrides(tokens, overrides):
    for key, raw_val in (overrides or {}).items():
        val = str(raw_val).strip()
        if key.startswith('palette.'):
            role = key.split('.', 1)[1].strip()
            hx = normalize_color(val)
            if not hx or not role:
                raise ValueError('bad --set color: ' + key + '=' + val)
            tokens['palette'][role] = {'value': hx, 'path': 'override'}
        elif key == 'font.family':
            if not val:
                raise ValueError('font.family cannot be empty')
            tokens['family'] = {'value': val, 'path': 'override'}
        elif key in ('font.size_title', 'font.size_label', 'font.size_note'):
            n = _num(val, 8, 72, True)
            if not n:
                raise ValueError('bad font size: ' + key + '=' + val)
            tokens['sizes'][key.split('.', 1)[1][5:]] = {'value': n, 'path': 'override'}
        elif key == 'stroke.width':
            n = _num(val, 0.5, 12)
            if n is None:
                raise ValueError('bad stroke width: ' + val)
            tokens['stroke_width'] = {'value': n, 'path': 'override'}
        elif key == 'stroke.width_emphasis':
            n = _num(val, 0.5, 16)
            if n is None:
                raise ValueError('bad emphasis width: ' + val)
            tokens['stroke_emphasis'] = {'value': n, 'path': 'override'}
        elif key == 'stroke.corner_radius':
            n = _num(val, 0, 40, True)
            if n is None:
                raise ValueError('bad corner radius: ' + val)
            tokens['corner_radius'] = {'value': n, 'path': 'override'}
        elif key == 'icon.size':
            n = _num(val, 24, 120, True)
            if not n:
                raise ValueError('bad icon size: ' + val)
            tokens['icon_size'] = {'value': n, 'path': 'override'}
        elif key in ('canvas.width', 'canvas.height'):
            dim = key.split('.', 1)[1]
            lo, hi = (320, 2400) if dim == 'width' else (240, 2400)
            n = _num(val, lo, hi, True)
            if not n:
                raise ValueError('bad canvas ' + dim + ': ' + val)
            tokens['canvas'][dim] = {'value': n, 'path': 'override'}
        elif key == 'rules.direction':
            dv = normalize_direction(val)
            if not dv:
                raise ValueError('bad direction: ' + val)
            tokens['direction'] = {'value': dv, 'path': 'override'}
        elif key == 'palette_slots':
            vals = [x.strip() for x in val.split(',') if x.strip()]
            if not vals:
                raise ValueError('palette_slots cannot be empty')
            tokens['slots'] = {'value': vals, 'path': 'override'}
        else:
            raise ValueError('unknown --set key: ' + key)
    return tokens


def _finalize(tokens, case_id):
    sources = {}
    adjustments = []
    contrast_warnings = []
    provided = tokens['palette']
    provided_roles = set(provided.keys())
    palette = {}
    extras = []
    for role in ROLES:
        if role in provided:
            palette[role] = provided[role]['value']
            sources['palette.' + role] = provided[role]['path']
    for role, item in provided.items():
        if role not in palette and all(c.isalnum() for c in role):
            palette[role] = item['value']
            sources['palette.' + role] = item['path']
            extras.append(role)
    if 'background' not in palette:
        palette['background'] = DEFAULTS['background']
        sources['palette.background'] = 'default'
    if 'primary' not in palette:
        if extras:
            palette['primary'] = palette[extras[0]]
            sources['palette.primary'] = 'derived:first_palette_color'
        else:
            palette['primary'] = DEFAULTS['primary']
            sources['palette.primary'] = 'default'
    if 'secondary' not in palette:
        palette['secondary'] = mix(palette['primary'], '#FFFFFF', 0.38)
        sources['palette.secondary'] = 'derived:lighten(primary,0.38)'
    if 'accent' not in palette:
        palette['accent'] = hue_shift(palette['primary'], 180)
        sources['palette.accent'] = 'derived:hue_shift(primary,180)'
    if 'neutral' not in palette:
        palette['neutral'] = mix(palette['primary'], DEFAULTS['neutral'], 0.8)
        sources['palette.neutral'] = 'derived:mix(primary,neutral,0.8)'
    if 'surface' not in palette:
        palette['surface'] = mix(palette['background'], palette['primary'], 0.06)
        sources['palette.surface'] = 'derived:mix(background,primary,0.06)'
    if 'border' not in palette:
        palette['border'] = mix(palette['secondary'], palette['background'], 0.62)
        sources['palette.border'] = 'derived:mix(secondary,background,0.62)'
    if 'text' not in palette:
        palette['text'] = mix(palette['neutral'], '#111111', 0.6)
        sources['palette.text'] = 'derived:darken(neutral,0.6)'
    if 'muted' not in palette:
        palette['muted'] = mix(palette['text'], palette['background'], 0.32)
        sources['palette.muted'] = 'derived:mix(text,background,0.32)'

    def ensure(role, bg_hex, min_ratio):
        cur = palette[role]
        ratio = contrast(cur, bg_hex)
        if ratio >= min_ratio:
            return
        if role in provided_roles:
            item = {'token': 'palette.' + role, 'value': cur, 'background': bg_hex,
                    'reason': 'given color contrast %.2f < %.1f against %s; kept verbatim' % (ratio, min_ratio, bg_hex)}
            if item not in contrast_warnings:
                contrast_warnings.append(item)
            return
        target = '#FFFFFF' if luminance(bg_hex) < 0.5 else '#000000'
        fixed = None
        for step in range(1, 21):
            cand = mix(cur, target, step / 20.0)
            if contrast(cand, bg_hex) >= min_ratio:
                fixed = cand
                break
        if fixed is None:
            fixed = target
        adjustments.append({'token': 'palette.' + role, 'from': cur, 'to': fixed,
                            'reason': 'contrast %.2f < %.1f against %s' % (ratio, min_ratio, bg_hex)})
        palette[role] = fixed

    ensure('text', palette['background'], 4.5)
    ensure('text', palette['surface'], 4.5)
    ensure('muted', palette['background'], 4.5)
    ensure('muted', palette['surface'], 4.5)
    for role in ('primary', 'secondary', 'accent'):
        ensure(role, palette['background'], 3.0)
        ensure(role, palette['surface'], 3.0)
    ensure('neutral', palette['background'], 3.0)

    slots = tokens.get('slots')
    if slots and slots.get('value'):
        use = [s for s in slots['value'] if s in palette]
        sources['palette_slots'] = slots.get('path', 'input')
    else:
        use = [s for s in SLOT_DEFAULT if s in palette]
        sources['palette_slots'] = 'default'
    if not use:
        use = ['primary']

    fam = tokens.get('family') or {'value': DEFAULT_FAMILY, 'path': 'default'}
    sizes = tokens.get('sizes') or {}
    st = tokens.get('stroke_width')
    st = st if st else {'value': 2.0, 'path': 'default'}
    se = tokens.get('stroke_emphasis')
    se = se if se else {'value': round(st['value'] * 1.5, 2), 'path': 'derived:1.5*width'}
    rad = tokens.get('corner_radius') or {'value': 14, 'path': 'default'}
    icon_size = tokens.get('icon_size') or {'value': 72, 'path': 'default'}
    canvas = tokens.get('canvas') or {}
    cw = canvas.get('width') or {'value': 960, 'path': 'default'}
    ch = canvas.get('height') or {'value': 540, 'path': 'default'}
    direction = tokens.get('direction') or {'value': 'lr', 'path': 'default'}

    sources.update({
        'font.family': fam['path'],
        'font.size_title': sizes.get('title', {}).get('path', 'default'),
        'font.size_label': sizes.get('label', {}).get('path', 'default'),
        'font.size_note': sizes.get('note', {}).get('path', 'default'),
        'stroke.width': st['path'],
        'stroke.width_emphasis': se['path'],
        'stroke.corner_radius': rad['path'],
        'icon.size': icon_size['path'],
        'canvas.width': cw['path'],
        'canvas.height': ch['path'],
        'rules.direction': direction['path'],
    })

    style = {
        'schema': SCHEMA,
        'case_id': case_id,
        'palette': palette,
        'palette_slots': use,
        'font': {
            'family': fam['value'],
            'stack': font_stack(fam['value']),
            'size_title': sizes.get('title', {}).get('value', 20),
            'size_label': sizes.get('label', {}).get('value', 16),
            'size_note': sizes.get('note', {}).get('value', 12),
            'weight_normal': 400,
            'weight_emphasis': 600,
        },
        'stroke': {
            'width': round(float(st['value']), 2),
            'width_emphasis': round(float(se['value']), 2),
            'linecap': 'round',
            'linejoin': 'round',
            'corner_radius': int(rad['value']),
        },
        'icon': {'size': int(icon_size['value']), 'mode': 'flat-tint', 'tint_opacity': 0.15},
        'canvas': {'width': int(cw['value']), 'height': int(ch['value']), 'margin': 40},
        'rules': {'direction': direction['value'], 'show_edges': True, 'show_captions': True},
        'sources': sources,
        'adjustments': adjustments,
        'contrast_warnings': contrast_warnings,
    }
    return style


def build_style(raw, case_id=None, overrides=None, style_texts=None, layers=None):
    if not isinstance(raw, dict):
        raise ValueError('style source must be a JSON object')
    tokens = _collect(raw, style_texts=style_texts)
    if layers:
        tokens = merge_token_layers(list(layers) + [tokens])
    apply_overrides(tokens, overrides)
    return _finalize(tokens, case_id)


def palette_values(style):
    pal = style.get('palette') or {}
    return {v.upper() for v in pal.values() if isinstance(v, str) and is_hex(v.upper())}


def validate_style(style):
    problems = []
    if not isinstance(style, dict):
        return ['style must be a JSON object']
    if style.get('schema') != SCHEMA:
        problems.append('schema is not ' + SCHEMA)
    pal = style.get('palette')
    if not isinstance(pal, dict):
        return problems + ['missing palette']
    for role in ROLES:
        v = pal.get(role)
        if not isinstance(v, str) or not is_hex(v):
            problems.append('palette.' + role + ' missing or not #RRGGBB')
    font = style.get('font') or {}
    stroke = style.get('stroke') or {}
    canvas = style.get('canvas') or {}
    if not isinstance(font.get('stack'), str) or not font.get('stack'):
        problems.append('font.stack missing')
    else:
        if canonical_font(font['stack']) != canonical_font(font_stack(font.get('family'))):
            problems.append('font.stack is not canonical for font.family')
    for k in ('size_title', 'size_label', 'size_note'):
        if not isinstance(font.get(k), int):
            problems.append('font.' + k + ' must be int')
    if not isinstance(stroke.get('width'), (int, float)):
        problems.append('stroke.width missing')
    if not isinstance(stroke.get('width_emphasis'), (int, float)):
        problems.append('stroke.width_emphasis missing')
    if not isinstance(stroke.get('corner_radius'), int):
        problems.append('stroke.corner_radius must be int')
    for k in ('width', 'height'):
        if not isinstance(canvas.get(k), int):
            problems.append('canvas.' + k + ' must be int')
    slots = style.get('palette_slots') or []
    if not slots or any(s not in pal for s in slots):
        problems.append('palette_slots invalid')
    if all(isinstance(pal.get(r), str) and is_hex(pal.get(r)) for r in ROLES):
        sources = style.get('sources') or {}

        def _given(role):
            src = str(sources.get('palette.' + role, ''))
            return bool(src) and src not in ('default', 'override') and not src.startswith('derived')

        checks = (('text', 'background', 4.5), ('text', 'surface', 4.5), ('muted', 'background', 4.5),
                  ('muted', 'surface', 4.5), ('primary', 'background', 3.0), ('primary', 'surface', 3.0),
                  ('secondary', 'surface', 3.0), ('accent', 'surface', 3.0), ('neutral', 'background', 3.0))
        for a, b, need in checks:
            if _given(a) or _given(b):
                continue
            c = contrast(pal[a], pal[b])
            if c < need:
                problems.append('contrast %s/%s %.2f < %.1f' % (a, b, c, need))
    return problems


STYLE_TEXT_HINTS = ('style', '样式', '风格', '视觉', '配色', '颜色', 'color', 'colour', 'palette', 'rule', '规则',
                    '规范', 'requirement', '要求', 'guide', '指南', 'design', '设计', 'theme', '主题', 'constraint',
                    '约束', 'font', '字体', 'stroke', '线宽', '圆角', 'canvas', '画布', 'direction', '方向',
                    'reference', '参考')
STYLE_TEXT_KEYS = {'style', 'stylerequirements', 'stylerules', 'styleguide', 'styleconfig', 'referencestyle',
                   'visualstyle', 'theme', 'designrules', 'stylespec', 'styledescription', 'stylenotes', 'stylenote',
                   'styletext', 'visualrequirements', 'visualrules', 'styleinstructions', 'stylepreferences',
                   'styleconstraints', 'styling', 'stylingrequirements', '样式', '样式要求', '风格', '参考样式', '视觉规范',
                   '视觉风格', '样式配置', '设计要求', '样式说明', '风格说明', '视觉要求', '风格要求', '视觉风格要求',
                   '样式规范', '字体规范', '配色要求', '绘图要求'}
ROLE_HINT_WORDS = [
    ('background', ['背景色', '背景', 'background', 'bg']),
    ('surface', ['面板', '卡片', '底色', 'surface', 'panel', 'card']),
    ('border', ['边框', '描边', 'border', 'outline']),
    ('muted', ['次要文字', '辅助文字', '弱化', 'muted', 'subtle']),
    ('text', ['文字色', '文字颜色', '字体颜色', '文本色', 'text color', 'text', 'ink']),
    ('accent', ['强调色', '点缀色', '高亮色', '高亮', 'accent', 'highlight']),
    ('secondary', ['辅助色', '次要色', '次色', 'secondary', 'sub color']),
    ('neutral', ['中性色', 'neutral', 'gray', 'grey']),
    ('primary', ['主色', '主题色', '主色调', '品牌色', '主要颜色', 'primary', 'main color', 'brand']),
]
ROLE_SEQ = ['primary', 'secondary', 'accent', 'neutral', 'background', 'surface', 'border', 'text', 'muted']
COLOR_RE = re.compile(r'(#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgb\([^)]{3,24}\))')
FONT_STOP = {'统一', '一致', '相同', '固定', '不变', '无', 'none', 'default', '默认', '统一字体'}
FONT_HINT = ('sans', 'serif', 'mono', 'arial', 'helvetica', 'times', 'noto', 'source han', 'yahei', 'simhei',
             'simsun', 'pingfang', 'calibri', 'verdana', 'georgia', 'cambria', 'roboto', 'inter', 'dejavu',
             '黑体', '宋体', '楷体', '苹方', '微软雅黑', '等线', '思源', '仿宋', '幼圆', '雅黑')


def _empty_tokens():
    return {'palette': {}, 'family': None, 'sizes': {}, 'stroke_width': None, 'stroke_emphasis': None,
            'corner_radius': None, 'icon_size': None, 'canvas': {}, 'direction': None, 'slots': None}


def collect_style_texts(raw):
    out = []
    if not isinstance(raw, dict):
        return out
    for path, d in _walk(raw):
        for k, v in d.items():
            kk = _key(k)
            if kk not in STYLE_TEXT_KEYS and not any(h in kk for h in STYLE_TEXT_HINTS):
                continue
            base = _path_str(path + (str(k),))
            if isinstance(v, str) and v.strip():
                out.append((base, v))
            elif isinstance(v, (list, tuple)):
                for i, it in enumerate(v):
                    if isinstance(it, str) and it.strip():
                        out.append(('%s[%d]' % (base, i), it))
    return out


def _last_hint(window, words):
    best = -1
    for w in words:
        wl = w.lower()
        if wl.isascii():
            for mm in re.finditer(r'(?<![a-z])' + re.escape(wl) + r'(?![a-z])', window):
                if mm.start() > best:
                    best = mm.start()
        else:
            idx = window.rfind(wl)
            if idx > best:
                best = idx
    return best


def parse_style_text(text, path='style_text'):
    tokens = _empty_tokens()
    if not isinstance(text, str) or not text.strip():
        return tokens
    low = text.lower()
    occurrences = []
    for mm in COLOR_RE.finditer(text):
        hx = normalize_color(mm.group(1))
        if not hx:
            continue
        window = low[max(0, mm.start() - 32):mm.start()]
        role = None
        best = -1
        for cand, words in ROLE_HINT_WORDS:
            pos = _last_hint(window, words)
            if pos > best:
                best = pos
                role = cand
        occurrences.append((mm.start(), hx, role if best >= 0 else None))
    named = sorted((n for n in NAMED if n.isascii()), key=len, reverse=True)
    for role, words in ROLE_HINT_WORDS:
        for w in words:
            hit = None
            for nm in named:
                pat = r'(?<![a-z])' + re.escape(w.lower()) + r'[^#\n]{0,12}?(?<![a-z])' + re.escape(nm) + r'(?![a-z])'
                m2 = re.search(pat, low)
                if m2:
                    hit = (m2.start(), NAMED[nm])
                    break
            if hit:
                occurrences.append((hit[0], hit[1], role))
                break
    occurrences.sort(key=lambda t: t[0])
    for pos, hx, role in occurrences:
        if role is None:
            for cand in ROLE_SEQ:
                if cand not in tokens['palette']:
                    role = cand
                    break
        if role is None or role in tokens['palette']:
            continue
        tokens['palette'][role] = {'value': hx, 'path': path + '.palette.' + role}
    m = re.search(r'(?:主字体|字体家族|字体|font[ _-]?family|font|typeface)\s*[:：=]\s*["“\'」]?([^,;，；。\n"”\'|]{1,48})', text, re.I)
    if m:
        val = m.group(1).strip().strip('"“”\'')
        val = re.sub(r'^(?:统一(?:使用|为)?|使用|选用|采用|为|用)\s*', '', val).strip()
        if val and val.lower() not in FONT_STOP and 2 <= len(val) <= 40:
            if any(h in val.lower() for h in FONT_HINT) or re.match(r'^[A-Za-z][A-Za-z0-9 \-]{1,39}$', val) or re.match(r'^[\u4e00-\u9fff]{2,12}$', val):
                tokens['family'] = {'value': val, 'path': path + '.font.family'}
    if not tokens['family']:
        font_names = ['Times New Roman', 'Source Han Sans', 'Source Han Serif', 'DejaVu Sans', 'DejaVu Serif',
                      'Noto Sans', 'Noto Serif', 'Courier New', 'Microsoft YaHei', 'PingFang SC',
                      'Arial', 'Helvetica', 'Calibri', 'Verdana', 'Georgia', 'Cambria', 'Roboto', 'Inter',
                      'Consolas', 'SimHei', 'SimSun', 'KaiTi', 'FangSong', 'Noto', 'DejaVu', 'PingFang',
                      'Times', 'Arial Unicode MS', 'serif', 'sans-serif', 'monospace',
                      '微软雅黑', '黑体', '宋体', '楷体', '仿宋', '思源黑体', '思源宋体', '苹方', '等线', '幼圆']
        font_names = sorted(font_names, key=len, reverse=True)
        ctx_re = re.compile(r'(?:主字体|字体家族|字体|font(?![-_ ]?(?:size|weight|color|colour))|typeface|无衬线字体|有衬线字体|等宽字体|无衬线|sans[ _-]?serif|monospace)', re.I)
        hit_family = None
        for fm in re.finditer('|'.join(re.escape(n) for n in font_names), text, re.I):
            line_start = text.rfind('\n', 0, fm.start()) + 1
            window = text[max(line_start, fm.start() - 40):fm.start()]
            if ctx_re.search(window):
                cand = fm.group(0).strip()
                if cand.lower() not in FONT_STOP and 2 <= len(cand) <= 40:
                    hit_family = cand
                    break
        if hit_family:
            tokens['family'] = {'value': hit_family, 'path': path + '.font.family'}
    size_patterns = [
        ('title', r'(?:主标题字号|标题字号|标题大小|title[ _-]*(?:font[ _-]*)?size)\s*[:：=]?\s*(\d{1,2})'),
        ('label', r'(?:标签字号|正文字号|标签大小|文字字号|body[ _-]*(?:font[ _-]*)?size|label[ _-]*(?:font[ _-]*)?size)\s*[:：=]?\s*(\d{1,2})'),
        ('note', r'(?:图注字号|注释字号|说明字号|小字字号|caption[ _-]*(?:font[ _-]*)?size|note[ _-]*(?:font[ _-]*)?size)\s*[:：=]?\s*(\d{1,2})'),
        ('label', r'(?:字号|font[ _-]?size)\s*[:：=]\s*(\d{1,2})'),
    ]
    size_fallbacks = [
        ('title', r'\b(?:title|heading)\s*(?:font[-_ ]*size)?\s*[:：=]?\s*(\d{1,2})\s*(?:px|pt)?(?![0-9a-z%])'),
        ('title', r'(?:主标题|标题)\s*(?:字号|大小)?\s*[:：=]?\s*(\d{1,2})\s*(?:px|pt)?(?![0-9])'),
        ('label', r'\b(?:label|body)(?:[-_ ]?(?:text|font))?(?:[-_ ]?size)?\s*[:：=]?\s*(\d{1,2})\s*(?:px|pt)?(?![0-9a-z%])'),
        ('label', r'(?:标签|正文)\s*(?:字号|大小)?\s*[:：=]?\s*(\d{1,2})\s*(?:px|pt)?(?![0-9])'),
        ('note', r'\b(?:note|caption|footnote)(?:[-_ ]?(?:text|font))?(?:[-_ ]?size)?\s*[:：=]?\s*(\d{1,2})\s*(?:px|pt)?(?![0-9a-z%])'),
        ('note', r'(?:注释|图注|说明)\s*(?:字号|大小)?\s*[:：=]?\s*(\d{1,2})\s*(?:px|pt)?(?![0-9])'),
    ]
    for role, pat in size_patterns + size_fallbacks:
        if role in tokens['sizes']:
            continue
        mm = re.search(pat, text, re.I)
        if mm:
            n = _num(mm.group(1), 8, 72, True)
            if n:
                tokens['sizes'][role] = {'value': n, 'path': path + '.font.size_' + role}
    mm = re.search(r'(?:强调线宽|emphasis[ _-]*width|stroke[ _-]*width[ _-]*emphasis)\s*[:：=]?\s*(\d+(?:\.\d+)?)', text, re.I)
    if mm:
        n = _num(mm.group(1), 0.5, 16)
        if n is not None:
            tokens['stroke_emphasis'] = {'value': n, 'path': path + '.stroke.width_emphasis'}
    mm = re.search(r'(?:描边宽度|笔画宽度|stroke[ _-]*width|line[ _-]*width|(?<!强调)线宽)\s*[:：=]?\s*(\d+(?:\.\d+)?)', text, re.I)
    if not mm:
        mm = re.search(r'(?:描边|笔画|stroke|line)(?![-_ ]?(?:color|colour|cap|join|style|width|emphasis))[-_ ]*(?:宽度)?\s*(?:[:：=]|为|是)?\s*(\d+(?:\.\d+)?)\s*(?:px|pt)\b', text, re.I)
    if mm:
        n = _num(mm.group(1), 0.5, 12)
        if n is not None:
            tokens['stroke_width'] = {'value': n, 'path': path + '.stroke.width'}
    mm = re.search(r'(?:圆角半径|圆角|corner[ _-]*radius|border[ _-]*radius)\s*[:：=]?\s*(\d{1,2})(?:\s*(?:px|pt))?', text, re.I)
    if not mm:
        mm = re.search(r'(?<![a-z])radius\s*(?:[:：=]|为|是)?\s*(\d{1,2})(?:\s*(?:px|pt))?', text, re.I)
    if mm:
        n = _num(mm.group(1), 0, 40, True)
        if n is not None:
            tokens['corner_radius'] = {'value': n, 'path': path + '.stroke.corner_radius'}
    mm = re.search(r'(?:图标(?:基准)?(?:尺寸|大小)|icon[ _-]*size|glyph[ _-]*size)\s*[:：=]?\s*(\d{1,3})', text, re.I)
    if not mm:
        mm = re.search(r'(?:图标|icon|glyph)\s*(?:基准)?(?:尺寸|大小)?\s*(?:[:：=]|为|是)?\s*(\d{2,3})\s*(?:px|pt)?', text, re.I)
    if mm:
        n = _num(mm.group(1), 24, 120, True)
        if n:
            tokens['icon_size'] = {'value': n, 'path': path + '.icon.size'}
    mm = re.search(r'(\d{3,4})\s*(?:px)?\s*[xX×*]\s*(\d{3,4})\s*(?:px)?', text)
    if mm:
        w = _num(mm.group(1), 320, 2400, True)
        h = _num(mm.group(2), 240, 2400, True)
        if w:
            tokens['canvas']['width'] = {'value': w, 'path': path + '.canvas.width'}
        if h:
            tokens['canvas']['height'] = {'value': h, 'path': path + '.canvas.height'}
    for tok, val in (('从左到右', 'lr'), ('从左向右', 'lr'), ('left-to-right', 'lr'), ('左到右', 'lr'),
                     ('从右到左', 'rl'), ('从右向左', 'rl'), ('right-to-left', 'rl'),
                     ('从上到下', 'tb'), ('从上向下', 'tb'), ('top-to-bottom', 'tb'), ('上到下', 'tb'),
                     ('从下到上', 'bt'), ('从下向上', 'bt'), ('bottom-to-top', 'bt'), ('下到上', 'bt')):
        if tok in low:
            tokens['direction'] = {'value': val, 'path': path + '.rules.direction'}
            break
    if not tokens['direction']:
        mm = re.search(r'(?:方向|direction|orientation)\s*[:：=]\s*([A-Za-z\u4e00-\u9fff\-→↑↓]{2,16})', text, re.I)
        if mm:
            dv = normalize_direction(mm.group(1))
            if dv:
                tokens['direction'] = {'value': dv, 'path': path + '.rules.direction'}
    mm = re.search(r'(?:色位|palette[ _-]*slots?|color[ _-]*slots?)\s*(?:[:：=]|包括|为|是|are|is)?\s*([A-Za-z\u4e00-\u9fff _，,\-]{2,80})', text, re.I)
    if mm:
        vals = []
        for part in re.split(r'[,，\s]+', mm.group(1)):
            if not part:
                continue
            r = ROLE_ALIASES.get(_key(part))
            if r is None and _key(part) in ROLES:
                r = _key(part)
            if r and r not in vals:
                vals.append(r)
        if vals:
            tokens['slots'] = {'value': vals, 'path': path + '.palette_slots'}
    return tokens



def style_to_tokens(style, prefix='base'):
    tokens = _empty_tokens()
    if not isinstance(style, dict):
        return tokens
    src = style.get('sources') or {}

    def spath(key, fallback):
        v = src.get(key)
        return v if isinstance(v, str) and v else fallback

    for role, val in (style.get('palette') or {}).items():
        hx = normalize_color(val) if isinstance(val, str) else None
        if hx:
            role = str(role)
            tokens['palette'][role] = {'value': hx, 'path': spath('palette.' + role, prefix + '.palette.' + role)}
    font = style.get('font') or {}
    if isinstance(font.get('family'), str) and font['family'].strip():
        tokens['family'] = {'value': font['family'].strip(), 'path': spath('font.family', prefix + '.font.family')}
    for k, role in (('size_title', 'title'), ('size_label', 'label'), ('size_note', 'note')):
        n = _num(font.get(k), 8, 72, True)
        if n:
            tokens['sizes'][role] = {'value': n, 'path': spath('font.size_' + role, prefix + '.font.size_' + role)}
    stroke = style.get('stroke') or {}
    for key, outkey, lo, hi, intg in (('width', 'stroke_width', 0.5, 12, False),
                                      ('width_emphasis', 'stroke_emphasis', 0.5, 16, False),
                                      ('corner_radius', 'corner_radius', 0, 40, True)):
        n = _num(stroke.get(key), lo, hi, intg)
        if n is not None:
            tokens[outkey] = {'value': n, 'path': spath('stroke.' + key, prefix + '.stroke.' + key)}
    n = _num((style.get('icon') or {}).get('size'), 24, 120, True)
    if n:
        tokens['icon_size'] = {'value': n, 'path': spath('icon.size', prefix + '.icon.size')}
    canvas = style.get('canvas') or {}
    for dim, lo, hi in (('width', 320, 2400), ('height', 240, 2400)):
        n = _num(canvas.get(dim), lo, hi, True)
        if n:
            tokens['canvas'][dim] = {'value': n, 'path': spath('canvas.' + dim, prefix + '.canvas.' + dim)}
    rules = style.get('rules') or {}
    dv = normalize_direction(rules.get('direction')) if isinstance(rules.get('direction'), str) else None
    if dv:
        tokens['direction'] = {'value': dv, 'path': spath('rules.direction', prefix + '.rules.direction')}
    slots = style.get('palette_slots')
    if isinstance(slots, (list, tuple)) and slots:
        tokens['slots'] = {'value': [str(x) for x in slots], 'path': spath('palette_slots', prefix + '.palette_slots')}
    return tokens


def merge_token_layers(layers):
    out = _empty_tokens()
    for layer in layers or []:
        if not isinstance(layer, dict):
            continue
        for role, item in (layer.get('palette') or {}).items():
            if isinstance(item, dict) and item.get('value'):
                out['palette'][role] = item
        if isinstance(layer.get('family'), dict) and layer['family'].get('value'):
            out['family'] = layer['family']
        for role, item in (layer.get('sizes') or {}).items():
            if isinstance(item, dict) and item.get('value'):
                out['sizes'][role] = item
        for key in ('stroke_width', 'stroke_emphasis', 'corner_radius', 'icon_size', 'direction', 'slots'):
            item = layer.get(key)
            if isinstance(item, dict) and item.get('value') is not None:
                out[key] = item
        for dim, item in (layer.get('canvas') or {}).items():
            if isinstance(item, dict) and item.get('value') is not None:
                out['canvas'][dim] = item
    return out



def _ref_sat(h):
    r, g, b = [v / 255.0 for v in hex_to_rgb(h)]
    mx, mn = max(r, g, b), min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / mx


def parse_reference_svg(text, source='reference'):
    tokens = _empty_tokens()
    warnings = []
    try:
        root = ET.fromstring(text.strip())
    except Exception:
        return tokens, ['reference SVG could not be parsed: ' + str(source)]

    def local(tag):
        return tag.split('}')[-1] if isinstance(tag, str) else ''

    def style_map(el):
        out = {}
        for part in (el.get('style') or '').split(';'):
            if ':' in part:
                k, v = part.split(':', 1)
                out[k.strip().lower()] = v.strip()
        return out

    fills = {}
    strokes = {}
    rect_strokes = {}
    text_fills = {}
    rect_fills = {}
    sizes = []
    widths = []
    radii = []
    families = []
    ref = 'reference:%s.' % source
    W = H = None
    if local(root.tag) == 'svg':
        for v in (root.get('width'), root.get('height')):
            pass
        try:
            W = float(str(root.get('width')).lower().replace('px', '').strip())
            if W <= 0:
                W = None
        except (TypeError, ValueError):
            W = None
        try:
            H = float(str(root.get('height')).lower().replace('px', '').strip())
            if H <= 0:
                H = None
        except (TypeError, ValueError):
            H = None
        vb = root.get('viewBox') or root.get('viewbox')
        if (not W or not H) and isinstance(vb, str):
            nums = []
            for t in vb.replace(',', ' ').split():
                try:
                    nums.append(float(t))
                except ValueError:
                    nums = []
                    break
            if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
                W = W or nums[2]
                H = H or nums[3]
    for el in root.iter():
        tag = local(el.tag)
        st = style_map(el)
        fill = el.get('fill') or st.get('fill')
        stroke = el.get('stroke') or st.get('stroke')
        fc = None
        if isinstance(fill, str) and fill.strip().lower() != 'none':
            fc = normalize_color(fill)
        sc = None
        if isinstance(stroke, str) and stroke.strip().lower() != 'none':
            sc = normalize_color(stroke)
        if fc:
            fills[fc] = fills.get(fc, 0) + 1
            if tag in ('text', 'tspan'):
                text_fills[fc] = text_fills.get(fc, 0) + 1
            if tag == 'rect':
                rect_fills[fc] = rect_fills.get(fc, 0) + 1
        if sc:
            strokes[sc] = strokes.get(sc, 0) + 1
            if tag == 'rect':
                rect_strokes[sc] = rect_strokes.get(sc, 0) + 1
        if tag == 'text':
            fs = el.get('font-size') or st.get('font-size')
            n = _num(str(fs).replace('px', '').strip(), 8, 72, True) if fs else None
            if n:
                sizes.append(n)
        sw = el.get('stroke-width') or st.get('stroke-width')
        if sw:
            n = _num(str(sw).replace('px', '').strip(), 0.5, 12)
            if n is not None:
                widths.append(n)
        if tag == 'rect':
            rx = el.get('rx') or el.get('ry') or st.get('rx')
            if rx:
                n = _num(str(rx).replace('px', '').strip(), 0, 40, True)
                if n is not None:
                    radii.append(n)
        fam = el.get('font-family') or st.get('font-family')
        if fam:
            cand = str(fam).split(',')[0].strip().strip('\'"')
            if cand and cand.lower() not in ('sans-serif', 'serif', 'monospace', 'system-ui', 'inherit') and cand not in families:
                families.append(cand)

    def by_count(d):
        return [k for k, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))]

    pal = {}
    light = [c for c in by_count(fills) if luminance(c) >= 0.72]
    bg = light[0] if light else '#FFFFFF'
    pal['background'] = bg
    for c in by_count(rect_fills):
        if c != bg and luminance(c) >= 0.55:
            pal['surface'] = c
            break
    if 'surface' not in pal:
        for c in light:
            if c != bg:
                pal['surface'] = c
                break
    tcols = by_count(text_fills)
    if tcols:
        pal['text'] = tcols[0]
    else:
        dark = [c for c in by_count(fills) if luminance(c) <= 0.35]
        if dark:
            pal['text'] = dark[0]
    rcols = by_count(rect_strokes)
    scol = by_count(strokes)
    for c in rcols + scol:
        if c != bg and c != pal.get('text'):
            pal['border'] = c
            break
    pool = {}
    for d in (fills, strokes):
        for k, v in d.items():
            if k not in (pal.get('background'), pal.get('surface'), pal.get('text'), pal.get('border')):
                pool[k] = pool.get(k, 0) + v
    cands = [c for c in by_count(pool) if 0.06 <= luminance(c) <= 0.92]
    picked = [c for c in cands if _ref_sat(c) >= 0.18][:3]
    for role, c in zip(('primary', 'secondary', 'accent'), picked):
        pal[role] = c
    grays = [c for c in cands if _ref_sat(c) < 0.18]
    if grays:
        pal['neutral'] = grays[0]
    tokens['palette'] = {r: {'value': v, 'path': ref + 'palette.' + r} for r, v in pal.items()}
    if families:
        tokens['family'] = {'value': families[0], 'path': ref + 'font.family'}
    if sizes:
        uniq = sorted(set(sizes))
        tokens['sizes']['title'] = {'value': max(uniq), 'path': ref + 'font.size_title'}
        tokens['sizes']['note'] = {'value': min(uniq), 'path': ref + 'font.size_note'}
        tokens['sizes']['label'] = {'value': uniq[len(uniq) // 2] if len(uniq) >= 3 else min(uniq),
                                    'path': ref + 'font.size_label'}
    if widths:
        w = sorted(widths, key=lambda v: (-widths.count(v), v))[0]
        tokens['stroke_width'] = {'value': w, 'path': ref + 'stroke.width'}
    if radii:
        r = sorted(radii, key=lambda v: (-radii.count(v), v))[0]
        tokens['corner_radius'] = {'value': r, 'path': ref + 'stroke.corner_radius'}
    if W and H:
        cw = _num(W, 320, 2400, True)
        ch = _num(H, 240, 2400, True)
        if cw:
            tokens['canvas']['width'] = {'value': cw, 'path': ref + 'canvas.width'}
        if ch:
            tokens['canvas']['height'] = {'value': ch, 'path': ref + 'canvas.height'}
    if not tokens['palette']:
        warnings.append('no colors found in reference style: ' + str(source))
    return tokens, warnings


def parse_reference_raster(path, source='reference'):
    tokens = _empty_tokens()
    warnings = []
    try:
        from PIL import Image
    except Exception:
        return tokens, ['Pillow not available; raster reference style skipped: ' + str(source)]
    try:
        im = Image.open(path)
        im = im.convert('RGB')
        im.thumbnail((64, 64))
        pixels = list(im.getdata())
    except Exception:
        return tokens, ['raster reference could not be read: ' + str(source)]
    counts = {}
    for r, g, b in pixels:
        q = tuple(max(0, min(255, int(round(v / 16.0) * 16))) for v in (r, g, b))
        counts[q] = counts.get(q, 0) + 1
    total = float(sum(counts.values())) or 1.0
    cols = []
    for rgb, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if n / total >= 0.02:
            cols.append((rgb_to_hex(rgb), n))
    ref = 'reference:%s.' % source
    pal = {}
    light = [c for c, n in cols if luminance(c) >= 0.72]
    if light:
        pal['background'] = light[0]
    dark = [c for c, n in cols if luminance(c) <= 0.35]
    if dark:
        pal['text'] = dark[0]
    satc = [c for c, n in cols if _ref_sat(c) >= 0.2 and 0.12 <= luminance(c) <= 0.85 and c not in pal.values()]
    for role, c in zip(('primary', 'secondary', 'accent'), satc[:3]):
        pal[role] = c
    if not pal:
        return tokens, ['no usable colors found in raster reference: ' + str(source)]
    tokens['palette'] = {r: {'value': v, 'path': ref + 'palette.' + r} for r, v in pal.items()}
    return tokens, warnings


def parse_reference(path=None, svg_text=None, source='reference'):
    if isinstance(svg_text, str) and svg_text.strip():
        return parse_reference_svg(svg_text, source=source)
    if isinstance(path, str) and path.strip():
        low = path.lower()
        if low.endswith('.svg'):
            try:
                with open(path, 'r', encoding='utf8', errors='replace') as fh:
                    return parse_reference_svg(fh.read(), source=source)
            except OSError:
                return _empty_tokens(), ['reference SVG unreadable: ' + str(source)]
        if low.endswith(('.png', '.jpg', '.jpeg', '.webp', '.bmp')):
            return parse_reference_raster(path, source=source)
    return _empty_tokens(), ['unsupported reference style input: ' + str(source)]
