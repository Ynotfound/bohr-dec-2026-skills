"""Deterministic scene renderer: ops tree -> editable SVG plus metrics for PNG backends."""
import hashlib
import json
import math
import os

import gs_icons
import gs_style


def fmt(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        r = round(v, 2)
        if abs(r - round(r)) < 1e-9:
            return str(int(round(r)))
        s = ('%.2f' % r).rstrip('0').rstrip('.')
        return '0' if s in ('-0', '') else s
    return str(v)


def clean_text(s):
    s = str(s)
    out = []
    for ch in s:
        o = ord(ch)
        if ch in '\r\n\t':
            out.append(' ')
        elif o < 32 or o == 127 or 0xD800 <= o <= 0xDFFF or o in (0xFFFE, 0xFFFF):
            out.append(' ')
        else:
            out.append(ch)
    return ''.join(out)


def esc(s, attr=False):
    s = clean_text(s)
    s = s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    if attr:
        s = s.replace('"', '&quot;')
    return s


def _char_units(ch):
    o = ord(ch)
    if o >= 0x2E80 or (0x3000 <= o <= 0x303F) or (0xFF00 <= o <= 0xFFEF):
        return 1.0
    if ch == ' ':
        return 0.34
    if ch in "ilI.,:;'|!":
        return 0.34
    if ch in 'mwMW@':
        return 0.86
    return 0.58


def wrap_text(text, max_units):
    text = clean_text(text)
    if not text:
        return ['']
    max_units = max(1.0, float(max_units))
    lines = []
    cur = []
    cur_w = 0.0
    last_break = -1
    for ch in text:
        w = _char_units(ch)
        if cur and cur_w + w > max_units:
            cut = last_break if last_break > 0 else len(cur)
            lines.append(''.join(cur[:cut]))
            cur = cur[cut:]
            cur_w = sum(_char_units(c) for c in cur)
            last_break = -1
            for i, c in enumerate(cur):
                if c == ' ' or _char_units(c) >= 1.0:
                    last_break = i + 1
        cur.append(ch)
        cur_w += w
        if ch == ' ' or _char_units(ch) >= 1.0:
            last_break = len(cur)
    if cur:
        lines.append(''.join(cur))
    return lines


def sanitize_stem(s):
    out = ''.join(ch if (ch.isalnum() or ch in '._-') else '_' for ch in str(s))
    out = out.strip('._')
    return out or 'figure'


def figure_stems(figures):
    stems = {}
    used = set()
    for fig in figures:
        fid = str(fig.get('id'))
        raw = fig.get('stem') or fid
        stem = sanitize_stem(raw)
        base = stem
        k = 2
        while stem in used:
            stem = base + '_' + str(k)
            k += 1
        used.add(stem)
        stems[fid] = stem
    return stems


def mapping_index(mapping):
    idx = {}
    assets = {}
    for a in (mapping or {}).get('assets', []) or []:
        if isinstance(a, dict) and a.get('id'):
            assets[str(a['id'])] = a
    for rec in (mapping or {}).get('mappings', []) or []:
        if isinstance(rec, dict):
            idx[(str(rec.get('figure')), str(rec.get('object')))] = rec
    return idx, assets


def _object_visual(obj, fig_id, midx, assets, ws):
    oid = str(obj.get('id'))
    rec = midx.get((fig_id, oid))
    asset_id = obj.get('asset')
    if rec and rec.get('asset'):
        asset_id = rec['asset']
    slot = rec.get('palette_slot') if rec else None
    icon = rec.get('icon') if rec else None
    if asset_id and str(asset_id) in assets:
        a = assets[str(asset_id)]
        slot = slot or a.get('palette_slot')
        icon = icon or a.get('icon')
    if slot not in (ws.get('palette_slots') or []):
        slot = (ws.get('palette_slots') or ['primary'])[0]
    if not icon:
        probe = obj.get('role') or obj.get('label') or obj.get('id')
        icon = gs_icons.match_icon(probe)
    return (str(asset_id) if asset_id else '', gs_icons.resolve_icon_key(str(icon or 'generic')), slot)


def _paint(mode, color, tint_opacity):
    if mode == 'f':
        return color, 'none', None
    if mode == 't':
        return color, color, tint_opacity
    return 'none', color, None


def _xf(px, py, cx, cy, scale, rot_deg):
    x = px * scale
    y = py * scale
    if rot_deg:
        a = math.radians(rot_deg)
        ca, sa = math.cos(a), math.sin(a)
        x, y = x * ca - y * sa, x * sa + y * ca
    return cx + x, cy + y


def _pts_attr(pts):
    return ' '.join('%s,%s' % (fmt(p[0]), fmt(p[1])) for p in pts)


def icon_nodes(prims, cx, cy, size, color, sw, tint_opacity, rot_deg=0.0):
    nodes = []
    scale = float(size) / 100.0
    for prim in prims:
        kind = prim[0]
        if kind == 'rect':
            _, x, y, w, h, r, mode = prim
            fill, stroke, fo = _paint(mode, color, tint_opacity)
            if not rot_deg:
                x0, y0 = _xf(x, y, cx, cy, scale, 0.0)
                attrs = {'x': x0, 'y': y0, 'width': w * scale, 'height': h * scale, 'rx': r * scale,
                         'fill': fill, 'stroke': stroke, 'stroke-width': sw}
                if fo is not None:
                    attrs['fill-opacity'] = fo
                nodes.append({'t': 'rect', 'attrs': attrs})
            else:
                corners = [_xf(x, y, cx, cy, scale, rot_deg), _xf(x + w, y, cx, cy, scale, rot_deg),
                           _xf(x + w, y + h, cx, cy, scale, rot_deg), _xf(x, y + h, cx, cy, scale, rot_deg)]
                attrs = {'points': _pts_attr(corners), 'fill': fill, 'stroke': stroke, 'stroke-width': sw}
                if fo is not None:
                    attrs['fill-opacity'] = fo
                nodes.append({'t': 'polygon', 'attrs': attrs})
        elif kind == 'circle':
            _, ccx, ccy, r, mode = prim
            px, py = _xf(ccx, ccy, cx, cy, scale, rot_deg)
            fill, stroke, fo = _paint(mode, color, tint_opacity)
            attrs = {'cx': px, 'cy': py, 'r': r * scale, 'fill': fill, 'stroke': stroke, 'stroke-width': sw}
            if fo is not None:
                attrs['fill-opacity'] = fo
            nodes.append({'t': 'circle', 'attrs': attrs})
        elif kind == 'line':
            _, x1, y1, x2, y2, mode = prim
            p1 = _xf(x1, y1, cx, cy, scale, rot_deg)
            p2 = _xf(x2, y2, cx, cy, scale, rot_deg)
            nodes.append({'t': 'line', 'attrs': {'x1': p1[0], 'y1': p1[1], 'x2': p2[0], 'y2': p2[1],
                                                 'stroke': color, 'stroke-width': sw, 'stroke-linecap': 'round'}})
        elif kind == 'poly':
            _, pts, closed, mode = prim
            tp = [_xf(px, py, cx, cy, scale, rot_deg) for px, py in pts]
            fill, stroke, fo = _paint(mode, color, tint_opacity)
            attrs = {'points': _pts_attr(tp), 'fill': fill, 'stroke': stroke, 'stroke-width': sw}
            if fo is not None:
                attrs['fill-opacity'] = fo
            nodes.append({'t': 'polygon' if closed else 'polyline', 'attrs': attrs})
    return nodes


DRIFT_TINTS = ['#8E44AD', '#27AE60', '#E67E22', '#2C3E50', '#D35400', '#16A085']
DRIFT_FONTS = ['DejaVu Sans, Arial, sans-serif', 'Times New Roman, Noto Serif SC, serif',
               'Helvetica Neue, PingFang SC, sans-serif', 'Georgia, Source Han Serif SC, serif']
DRIFT_WIDTHS = [1.25, 2.5, 3.25, 1.75]
DRIFT_RADII = [8, 18, 10, 22]


def apply_drift(style, index):
    st = json.loads(json.dumps(style))
    tint = DRIFT_TINTS[index % len(DRIFT_TINTS)]
    for role in ('primary', 'secondary', 'accent', 'neutral', 'surface', 'border'):
        c = st['palette'].get(role)
        if isinstance(c, str):
            nv = gs_style.mix(c, tint, 0.4)
            if nv == c:
                nv = gs_style.mix(c, '#FF0000', 0.4)
            st['palette'][role] = nv
    fam = DRIFT_FONTS[index % len(DRIFT_FONTS)]
    st['font']['family'] = fam.split(',')[0].strip()
    st['font']['stack'] = gs_style.font_stack(fam)
    w = DRIFT_WIDTHS[index % len(DRIFT_WIDTHS)]
    st['stroke']['width'] = w
    st['stroke']['width_emphasis'] = round(w * 1.5, 2)
    st['stroke']['corner_radius'] = DRIFT_RADII[index % len(DRIFT_RADII)]
    return st, 'v%d' % (index % 3), (index * 30) % 360


def _fig_direction(fig, scene, ws):
    for d in (fig.get('direction'), scene.get('direction'), (ws.get('rules') or {}).get('direction')):
        if d in ('lr', 'rl', 'tb', 'bt'):
            return d
    return 'lr'
def build_figure(scene, style, mapping, fig, drift_index=None):
    warnings = []
    ws = style
    variant = ''
    rot_deg = 0.0
    if drift_index is not None:
        ws, variant, rot_deg = apply_drift(style, drift_index)
    pal = ws['palette']
    font = ws['font']
    stroke = ws['stroke']
    rules = ws.get('rules') or {}
    W = int(ws['canvas']['width'])
    H = int(ws['canvas']['height'])
    margin = int(ws['canvas'].get('margin', 40))
    size_title = int(font['size_title'])
    size_label = int(font['size_label'])
    size_note = int(font['size_note'])
    sw = float(stroke['width'])
    radius = int(stroke['corner_radius'])
    fig_id = str(fig.get('id'))
    title = fig.get('title')
    caption = fig.get('caption')
    header_text = title.strip() if isinstance(title, str) and title.strip() else fig_id
    ops = []
    ops.append({'t': 'rect', 'attrs': {'class': 'gs-background', 'x': 0, 'y': 0, 'width': W, 'height': H,
                                       'fill': pal['background'], 'stroke': 'none'}})
    header_baseline = margin + size_title
    ops.append({'t': 'text', 'attrs': {'class': 'gs-title', 'x': margin, 'y': header_baseline, 'text-anchor': 'start',
                                       'font-size': size_title, 'font-weight': font['weight_emphasis'], 'fill': pal['text']},
                'lines': [{'x': margin, 'y': header_baseline, 'text': header_text}]})
    rule_y = header_baseline + 14
    ops.append({'t': 'line', 'attrs': {'class': 'gs-header-rule', 'x1': margin, 'y1': rule_y, 'x2': W - margin, 'y2': rule_y,
                                       'stroke': pal['primary'], 'stroke-width': sw, 'stroke-linecap': 'round'}})
    cap_lines = []
    footer_h = 0.0
    if rules.get('show_captions', True) and isinstance(caption, str) and caption.strip():
        cap_text = caption.strip()
        max_cap_units = max(4.0, (W - 2 * margin - 8) / float(size_note))
        cap_lines = wrap_text(cap_text, max_cap_units)
        footer_h = len(cap_lines) * size_note * 1.35 + 10.0
    content_x0 = float(margin)
    content_x1 = float(W - margin)
    content_y0 = float(rule_y) + 18.0
    content_y1 = float(H - margin) - footer_h
    midx, assets = mapping_index(mapping)
    items = []
    for obj in fig.get('objects', []) or []:
        if not isinstance(obj, dict):
            continue
        try:
            count = int(obj.get('count')) if obj.get('count') else 1
        except (TypeError, ValueError):
            count = 1
        count = max(1, min(12, count))
        for i in range(count):
            items.append({'obj': obj, 'inst': i + 1, 'of': count})
    n = len(items)
    boxes = []
    if n > 0:
        direction = _fig_direction(fig, scene, ws)
        cols_hint = fig.get('cols')
        layout = fig.get('layout')
        free_ok = all(('x' in it['obj'] and 'y' in it['obj']) for it in items)
        if layout == 'free' or (layout is None and free_ok):
            mode = 'free'
        elif layout == 'grid' or cols_hint:
            mode = 'grid'
        elif layout == 'row':
            mode = 'row'
        else:
            mode = 'flow'
        cw = content_x1 - content_x0
        chh = content_y1 - content_y0
        if mode == 'free':
            tw = min(156.0, max(96.0, cw / 5.0))
            th = min(190.0, max(110.0, chh / 2.3))
            raw_pts = []
            for it in items:
                try:
                    x = float(it['obj'].get('x', 0.5))
                    y = float(it['obj'].get('y', 0.5))
                except (TypeError, ValueError):
                    x, y = 0.5, 0.5
                raw_pts.append([x, y])
            xs = [pt[0] for pt in raw_pts]
            ys = [pt[1] for pt in raw_pts]
            if any(v < 0.0 or v > 1.0 for v in xs + ys):
                if min(xs) >= 0.0 and min(ys) >= 0.0 and max(xs) <= W and max(ys) <= H:
                    raw_pts = [[pt[0] / float(W), pt[1] / float(H)] for pt in raw_pts]
                else:
                    span = max(1e-6, max(xs) - min(xs), max(ys) - min(ys))
                    raw_pts = [[(pt[0] - min(xs)) / span, (pt[1] - min(ys)) / span] for pt in raw_pts]
            for pt in raw_pts:
                x = max(0.0, min(1.0, pt[0]))
                y = max(0.0, min(1.0, pt[1]))
                cx = content_x0 + tw / 2.0 + x * max(0.0, cw - tw)
                cy = content_y0 + th / 2.0 + y * max(0.0, chh - th)
                boxes.append({'cx': cx, 'cy': cy, 'w': tw, 'h': th})
        else:
            vertical = direction in ('tb', 'bt')
            if mode == 'grid':
                cols = int(cols_hint) if isinstance(cols_hint, int) and 1 <= cols_hint <= 8 else max(1, min(4, int(math.ceil(math.sqrt(n)))))
                rows = int(math.ceil(n / float(cols)))
            elif mode == 'row':
                if vertical:
                    rows = n if n <= 5 else int(math.ceil(n / 4.0))
                    cols = int(math.ceil(n / float(rows)))
                    rows = int(math.ceil(n / float(cols)))
                else:
                    rows = 1 if n <= 5 else int(math.ceil(n / 5.0))
                    cols = int(math.ceil(n / float(rows)))
            else:
                if vertical:
                    per_col = 4
                    cols = 1 if n <= per_col else int(math.ceil(n / float(per_col)))
                    rows = int(math.ceil(n / float(cols)))
                else:
                    per_row = 5
                    rows = 1 if n <= per_row else int(math.ceil(n / float(per_row)))
                    cols = int(math.ceil(n / float(rows)))
            max_cols = max(1, int((cw + 4.0) // 92.0)) if cw >= 88.0 else 1
            max_rows = max(1, int((chh + 4.0) // 76.0)) if chh >= 72.0 else 1
            if cols > max_cols:
                new_cols = max(1, min(max_cols, n))
                warnings.append('figure %s: layout clamped columns %d -> %d to fit canvas width' % (fig_id, cols, new_cols))
                cols = new_cols
                rows = int(math.ceil(n / float(cols)))
            if rows > max_rows:
                new_rows = max(1, min(max_rows, n))
                warnings.append('figure %s: layout clamped rows %d -> %d to fit canvas height' % (fig_id, rows, new_rows))
                rows = new_rows
                cols = int(math.ceil(n / float(rows)))
                if cols > max_cols:
                    cols = max_cols
                    rows = int(math.ceil(n / float(cols)))
            gap_x = 48.0 if cols > 1 else 0.0
            gap_y = 30.0 if rows > 1 else 0.0
            if rows >= 4:
                gap_y = 22.0
            gap_tight = []
            if cols > 1 and cols * 88.0 + (cols - 1) * gap_x > cw:
                new_gap = max(4.0, (cw - cols * 88.0) / (cols - 1))
                if new_gap < gap_x - 1e-6:
                    gap_tight.append('x %.0f->%.1f' % (gap_x, new_gap))
                gap_x = new_gap
            if rows > 1 and rows * 72.0 + (rows - 1) * gap_y > chh:
                new_gap = max(4.0, (chh - rows * 72.0) / (rows - 1))
                if new_gap < gap_y - 1e-6:
                    gap_tight.append('y %.0f->%.1f' % (gap_y, new_gap))
                gap_y = new_gap
            if gap_tight:
                warnings.append('figure %s: layout gaps tightened to fit canvas (%s)' % (fig_id, ', '.join(gap_tight)))
            avail_w = max(24.0 * cols, cw - gap_x * (cols - 1))
            avail_h = max(24.0 * rows, chh - gap_y * (rows - 1))
            tw = min(156.0, avail_w / cols)
            th = min(196.0, avail_h / rows)
            if tw < 88.0 or th < 72.0:
                warnings.append('figure %s: layout tiles shrunk below nominal size to fit canvas (%.0fx%.0f)' % (fig_id, tw, th))
            tw = max(24.0, tw)
            th = max(24.0, th)
            grid_w = cols * tw + gap_x * (cols - 1)
            grid_h = rows * th + gap_y * (rows - 1)
            if grid_w > cw + 0.5 or grid_h > chh + 0.5:
                warnings.append('figure %s: layout %.0fx%.0f exceeds content area %.0fx%.0f' % (fig_id, grid_w, grid_h, cw, chh))
            gx0 = content_x0 + max(0.0, (cw - grid_w) / 2.0)
            gy0 = content_y0 + max(0.0, (chh - grid_h) / 2.0)
            for idx, it in enumerate(items):
                if mode == 'grid' and not vertical:
                    r = idx // cols
                    c = idx % cols
                    if direction == 'rl':
                        c = cols - 1 - c
                elif vertical:
                    c = idx // rows
                    r = idx % rows
                    if direction == 'bt':
                        r = rows - 1 - r
                    if direction == 'rl':
                        c = cols - 1 - c
                else:
                    r = idx // cols
                    c = idx % cols
                    if direction == 'rl':
                        c = cols - 1 - c
                cx = gx0 + c * (tw + gap_x) + tw / 2.0
                cy = gy0 + r * (th + gap_y) + th / 2.0
                boxes.append({'cx': cx, 'cy': cy, 'w': tw, 'h': th})
    first_box = {}
    for it, box in zip(items, boxes):
        oid = str(it['obj'].get('id'))
        if oid not in first_box:
            first_box[oid] = box
    edge_nodes = []
    edge_skips = []
    edges = fig.get('edges') or []
    if rules.get('show_edges', True) and edges and n > 0:
        for e in edges:
            a = b = lab = None
            if isinstance(e, (list, tuple)) and len(e) >= 2:
                a, b = str(e[0]), str(e[1])
                if len(e) >= 3 and e[2] is not None and str(e[2]).strip():
                    lab = str(e[2]).strip()
            elif isinstance(e, dict):
                a = str(e.get('from') or e.get('source') or e.get('a') or '')
                b = str(e.get('to') or e.get('target') or e.get('b') or '')
                if e.get('label'):
                    lab = str(e.get('label')).strip()
            if not a or not b or a not in first_box or b not in first_box:
                edge_skips.append({'edge': e, 'reason': 'unknown object id'})
                continue
            A = first_box[a]
            B = first_box[b]
            dx = B['cx'] - A['cx']
            dy = B['cy'] - A['cy']
            dist = math.hypot(dx, dy)
            if dist < 1e-6:
                edge_skips.append({'edge': e, 'reason': 'zero length'})
                continue
            ux, uy = dx / dist, dy / dist

            def boundary_t(box):
                tx = (box['w'] / 2.0 + 5.0) / abs(ux) if abs(ux) > 1e-6 else float('inf')
                ty = (box['h'] / 2.0 + 5.0) / abs(uy) if abs(uy) > 1e-6 else float('inf')
                return min(tx, ty)

            t1 = boundary_t(A)
            t2 = boundary_t(B)
            if t1 + t2 >= dist - 6.0:
                t1 = min(t1, dist * 0.42)
                t2 = min(t2, dist * 0.42)
                if t1 + t2 >= dist - 3.0:
                    edge_skips.append({'edge': e, 'reason': 'no room for arrow'})
                    continue
            p1 = (A['cx'] + ux * t1, A['cy'] + uy * t1)
            p2 = (B['cx'] - ux * t2, B['cy'] - uy * t2)
            ah = 12.0
            base = (p2[0] - ux * ah, p2[1] - uy * ah)
            line_end = (p2[0] - ux * (ah - 1.0), p2[1] - uy * (ah - 1.0))
            px, py = -uy, ux
            hw = 6.5
            tri = [p2, (base[0] + px * hw, base[1] + py * hw), (base[0] - px * hw, base[1] - py * hw)]
            kids = [
                {'t': 'line', 'attrs': {'x1': p1[0], 'y1': p1[1], 'x2': line_end[0], 'y2': line_end[1],
                                        'stroke': pal['neutral'], 'stroke-width': sw, 'stroke-linecap': 'round'}},
                {'t': 'polygon', 'attrs': {'points': _pts_attr(tri), 'fill': pal['neutral'], 'stroke': 'none'}},
            ]
            if lab:
                mx = (p1[0] + p2[0]) / 2.0
                my = (p1[1] + p2[1]) / 2.0
                units = sum(_char_units(c) for c in lab)
                pw = units * size_note + 12.0
                ph = size_note + 8.0
                off = ph / 2.0 + 6.0
                if abs(ux) >= abs(uy):
                    my -= off
                else:
                    mx += pw / 2.0 + 6.0
                kids.append({'t': 'rect', 'attrs': {'x': mx - pw / 2.0, 'y': my - ph / 2.0, 'width': pw, 'height': ph,
                                                    'rx': radius, 'fill': pal['background'], 'stroke': pal['border'], 'stroke-width': sw}})
                kids.append({'t': 'text', 'attrs': {'x': mx, 'y': my + size_note * 0.36, 'text-anchor': 'middle',
                                                    'font-size': size_note, 'font-weight': font['weight_normal'], 'fill': pal['muted']},
                             'lines': [{'x': mx, 'y': my + size_note * 0.36, 'text': lab}]})
            edge_nodes.append({'t': 'g', 'attrs': {'class': 'gs-edge'}, 'kids': kids})
    ops.extend(edge_nodes)
    used_assets = {}
    obj_nodes = []
    for it, box in zip(items, boxes):
        obj = it['obj']
        oid = str(obj.get('id'))
        label = str(obj.get('label') if obj.get('label') is not None else oid)
        note = obj.get('note')
        note = str(note).strip() if isinstance(note, str) and note.strip() else None
        aid, icon_key, slot = _object_visual(obj, fig_id, midx, assets, ws)
        color = pal.get(slot, pal['primary'])
        glyph = gs_icons.icon_fingerprint(icon_key, variant)
        cx, cy, tw, th = box['cx'], box['cy'], box['w'], box['h']
        max_label_units = max(2.0, (tw - 14.0) / float(size_label))
        label_lines = wrap_text(label, max_label_units)
        note_lines = wrap_text(note, max(2.0, (tw - 14.0) / float(size_note))) if note else []
        lh = size_label * 1.25
        lnh = size_note * 1.32
        label_h = len(label_lines) * lh
        note_h = (len(note_lines) * lnh + 2.0) if note_lines else 0.0
        pad = 12.0
        avail = th - 2 * pad - 6.0 - label_h - note_h
        base_icon = int(ws['icon']['size'])
        icon_size = int(max(20, min(base_icon, tw * 0.56, avail)))
        used = 2 * pad + 6.0 + icon_size + label_h + note_h
        if used > th + 0.5:
            warnings.append('figure %s object %s: text block overflows tile height' % (fig_id, oid))
        kids = [{'t': 'title', 'text': label}]
        kids.append({'t': 'rect', 'attrs': {'class': 'gs-tile', 'x': cx - tw / 2.0, 'y': cy - th / 2.0, 'width': tw, 'height': th,
                                            'rx': radius, 'fill': pal['surface'], 'stroke': pal['border'], 'stroke-width': sw}})
        y_cur = cy - th / 2.0 + pad
        icon_cx = cx
        icon_cy = y_cur + icon_size / 2.0
        prims = gs_icons.get_icon(icon_key)['prims']
        icon_children = icon_nodes(prims, icon_cx, icon_cy, icon_size, color, sw, ws['icon'].get('tint_opacity', 0.15),
                                   rot_deg if drift_index is not None else 0.0)
        kids.append({'t': 'g', 'attrs': {'class': 'gs-icon', 'data-glyph': glyph, 'data-palette-slot': slot}, 'kids': icon_children})
        y_cur += icon_size + 6.0
        first_base = y_cur + size_label * 0.95
        lines = [{'x': cx, 'y': first_base + i * lh, 'text': ln} for i, ln in enumerate(label_lines)]
        kids.append({'t': 'text', 'attrs': {'class': 'gs-label', 'x': cx, 'y': first_base, 'text-anchor': 'middle',
                                            'font-size': size_label, 'font-weight': font['weight_emphasis'], 'fill': pal['text']},
                     'lines': lines})
        y_cur += label_h
        if note_lines:
            y_cur += 2.0
            nfirst = y_cur + size_note * 0.95
            nlines = [{'x': cx, 'y': nfirst + j * lnh, 'text': ln} for j, ln in enumerate(note_lines)]
            kids.append({'t': 'text', 'attrs': {'class': 'gs-note', 'x': cx, 'y': nfirst, 'text-anchor': 'middle',
                                                'font-size': size_note, 'font-weight': font['weight_normal'], 'fill': pal['muted']},
                         'lines': nlines})
        obj_nodes.append({'t': 'g', 'attrs': {'class': 'gs-object', 'data-object': oid, 'data-asset': aid,
                                              'data-palette-slot': slot, 'data-instance': str(it['inst'])}, 'kids': kids})
        ua = used_assets.setdefault(aid or '_unmapped', {'asset': aid or None, 'icon': icon_key, 'glyph': glyph,
                                                         'palette_slot': slot, 'occurrences': 0})
        ua['occurrences'] += 1
    ops.extend(obj_nodes)
    if cap_lines:
        lh_n = size_note * 1.35
        cap_y0 = H - margin - footer_h + size_note + 4.0
        clines = [{'x': margin, 'y': cap_y0 + i * lh_n, 'text': ln} for i, ln in enumerate(cap_lines)]
        ops.append({'t': 'text', 'attrs': {'class': 'gs-caption', 'x': margin, 'y': cap_y0, 'text-anchor': 'start',
                                           'font-size': size_note, 'font-weight': font['weight_normal'], 'fill': pal['muted']},
                    'lines': clines})
    top_group = {'t': 'g', 'attrs': {'class': 'gs-figure', 'font-family': font['stack'], 'data-style-lock': '1'}, 'kids': ops}
    doc = {
        'figure_id': fig_id,
        'title': header_text,
        'canvas': {'width': W, 'height': H},
        'root_title': header_text,
        'case_id': scene.get('case_id') or '',
        'style': ws,
        'ops': [top_group],
        'meta': {
            'figure_id': fig_id,
            'title': header_text,
            'object_count': n,
            'objects': [{'id': str(it['obj'].get('id')), 'instances': it['of']} for it in items],
            'edges': len(edge_nodes),
            'edge_skips': edge_skips,
            'assets_used': used_assets,
            'warnings': warnings,
            'drift': drift_index is not None,
        },
    }
    return doc
def _write_text(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    data = text.encode('utf-8')
    with open(path, 'wb') as fh:
        fh.write(data)
    return data


def _serialize_node(node, out, depth=1):
    pad = '  ' * depth
    t = node.get('t')
    if t == 'title':
        out.append(pad + '<title>' + esc(node.get('text', '')) + '</title>')
        return
    attrs = node.get('attrs') or {}
    parts = []
    for k, v in attrs.items():
        if isinstance(v, bool):
            parts.append('%s="%s"' % (k, 'true' if v else 'false'))
        elif isinstance(v, float):
            parts.append('%s="%s"' % (k, fmt(v)))
        elif isinstance(v, int):
            parts.append('%s="%d"' % (k, v))
        else:
            parts.append('%s="%s"' % (k, esc(v, attr=True)))
    astr = (' ' + ' '.join(parts)) if parts else ''
    if t == 'text':
        lines = node.get('lines') or []
        if len(lines) <= 1:
            txt = lines[0]['text'] if lines else ''
            out.append(pad + '<text%s xml:space="preserve">%s</text>' % (astr, esc(txt)))
        else:
            inner = ''.join('<tspan x="%s" y="%s">%s</tspan>' % (fmt(ln['x']), fmt(ln['y']), esc(ln['text'])) for ln in lines)
            out.append(pad + '<text%s xml:space="preserve">%s</text>' % (astr, inner))
        return
    kids = node.get('kids') or []
    if not kids:
        out.append(pad + '<%s%s/>' % (t, astr))
        return
    out.append(pad + '<%s%s>' % (t, astr))
    for k in kids:
        _serialize_node(k, out, depth + 1)
    out.append(pad + '</%s>' % t)


def to_svg(doc):
    W = int(doc['canvas']['width'])
    H = int(doc['canvas']['height'])
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" data-schema="graphics-series.figure/1" data-figure="%s" data-case="%s">'
               % (W, H, W, H, esc(doc['figure_id'], attr=True), esc(doc.get('case_id') or '', attr=True)))
    out.append('  <title>%s</title>' % esc(doc.get('root_title') or doc['figure_id']))
    out.append('  <desc>Deterministic editable figure from the graphics-series pipeline. Text stays live; object groups carry data-object, data-asset and data-palette-slot.</desc>')
    for node in doc.get('ops') or []:
        _serialize_node(node, out, 1)
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def render_svg_text(scene, style, mapping, fig, drift_index=None, index=0):
    doc = build_figure(scene, style, mapping, fig, drift_index=drift_index)
    return to_svg(doc), doc, index


def render_dir(scene, style, mapping, outdir, png='auto', naive=False):
    import gs_png
    figdir = os.path.join(outdir, 'figures')
    if not os.path.isdir(figdir):
        os.makedirs(figdir)
    figures = scene.get('figures') or []
    stems = figure_stems(figures)
    entries = []
    all_warnings = []
    backends_used = []
    for i, fig in enumerate(figures):
        stem = stems[str(fig.get('id'))]
        drift = i if naive else None
        doc = build_figure(scene, style, mapping, fig, drift_index=drift)
        svg_text = to_svg(doc)
        svg_path = os.path.join(figdir, stem + '.svg')
        data = _write_text(svg_path, svg_text)
        meta = doc['meta']
        entry = {
            'figure_id': meta['figure_id'],
            'stem': stem,
            'svg': 'figures/' + stem + '.svg',
            'svg_bytes': len(data),
            'svg_sha256': hashlib.sha256(data).hexdigest(),
            'png': None,
            'png_backend': None,
            'png_bytes': None,
            'png_sha256': None,
            'object_count': meta['object_count'],
            'edges': meta['edges'],
            'edge_skips': meta['edge_skips'],
            'warnings': list(meta['warnings']),
            'assets_used': meta['assets_used'],
        }
        all_warnings.extend(meta['warnings'])
        for sk in meta['edge_skips']:
            all_warnings.append('figure %s: skipped edge %r (%s)' % (meta['figure_id'], sk.get('edge'), sk.get('reason')))
        if png and png != 'none':
            png_path = os.path.join(figdir, stem + '.png')
            notes = []
            used = None
            err = None
            try:
                used, notes = gs_png.render_png(doc, png_path, backend=png)
            except Exception as exc:
                err = str(exc)
                if png != 'native':
                    try:
                        used, notes = gs_png.render_png(doc, png_path, backend='native')
                        notes = list(notes) + ['fallback to native: ' + err]
                        err = None
                    except Exception as exc2:
                        err = err + ' | ' + str(exc2)
                        used = None
            if used and os.path.isfile(png_path):
                with open(png_path, 'rb') as fh:
                    pdata = fh.read()
                entry['png'] = 'figures/' + stem + '.png'
                entry['png_backend'] = used
                entry['png_bytes'] = len(pdata)
                entry['png_sha256'] = hashlib.sha256(pdata).hexdigest()
                entry['png_notes'] = list(notes)
                if used not in backends_used:
                    backends_used.append(used)
            else:
                entry['png_error'] = err or 'png backend produced no file'
                all_warnings.append('figure %s: png failed: %s' % (meta['figure_id'], entry['png_error']))
        entries.append(entry)
    manifest = {
        'schema': 'graphics-series.render/1',
        'case_id': scene.get('case_id') or '',
        'mode': 'naive-drift' if naive else 'unified',
        'png_backend_requested': png,
        'png_backends_used': backends_used,
        'figures': entries,
        'warnings': all_warnings,
    }
    manifest_name = 'naive_manifest.json' if naive else 'render_manifest.json'
    mpath = os.path.join(outdir, manifest_name)
    _write_text(mpath, json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    manifest['manifest'] = manifest_name
    return manifest
