"""Style token normalization, defaults and contrast checks for graphics-series."""
import json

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


def _collect(raw):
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


def build_style(raw, case_id=None, overrides=None):
    if not isinstance(raw, dict):
        raise ValueError('style source must be a JSON object')
    tokens = _collect(raw)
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
