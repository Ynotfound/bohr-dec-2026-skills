"""gb_layout.py - deterministic label layout planner and naive baseline (stdlib only)."""
import re

NO_LINE_START = set(',.;:!?)]}%\uff05\u3001\u3002\uff0c\uff1b\uff1a\uff01\uff1f\uff09\u3011\u300b\u300d\u300f\u201d\u2019')
NO_LINE_END = set('([{\uff08\u3010\u300a\u300c\u300e\u201c\u2018')
STYLE_KEYS = ('line_height', 'min_ratio', 'hard_min_ratio', 'width_scale', 'en_scale', 'gap_ratio', 'pad')
DEFAULT_STYLE = {'line_height': 1.25, 'min_ratio': 0.65, 'hard_min_ratio': 0.55, 'width_scale': 1.0, 'en_scale': 1.0, 'gap_ratio': 0.25, 'pad': 4}


def is_cjk(c):
    o = ord(c)
    return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF


def char_em(c):
    o = ord(c)
    if is_cjk(c):
        return 1.0
    if c in "iljtfIr.,:;'!|":
        return 0.30
    if c in '()[]{}/-':
        return 0.36
    if c in 'mwMW@':
        return 0.86
    if c == ' ':
        return 0.30
    if c.isdigit():
        return 0.56
    if 'A' <= c <= 'Z':
        return 0.68
    if 'a' <= c <= 'z':
        return 0.52
    if 0x2070 <= o <= 0x209F:
        return 0.40
    if c in '\u00b0\u00b1\u00d7\u03bc\u00b5\u00b7':
        return 0.62
    return 0.58


def text_em(text):
    return sum(char_em(c) for c in (text or ''))


def text_px(text, size, width_scale=1.0):
    return text_em(text) * float(size) * float(width_scale)


_QUANT = re.compile(r'^\d+(?:\.\d+)?$')
_UNIT_RE = re.compile(r'^(?:[\u00b0\u2103]C?|%|[A-Za-z\u03bc\u00b5][A-Za-z\u03bc\u00b50-9\u00b2\u00b3\u00b9\u2070-\u209f]*)(?:[/\u00b7][A-Za-z\u03bc\u00b50-9\u00b2\u00b3\u00b9\u2070-\u209f]+)*$')


def _punct_only(t, chars):
    return bool(t) and all(c in chars for c in t)


def tokenize(text):
    """Split text into unbreakable units: CJK chars separate, Latin words whole, quantity+unit glued."""
    s = (text or '').strip()
    raw = []
    buf = ''
    sp = False
    for ch in s:
        if is_cjk(ch):
            if buf:
                raw.append([buf, sp])
                buf = ''
                sp = False
            raw.append([ch, sp])
            sp = False
        elif ch in ' \u00a0\u2009\u202f':
            if buf:
                raw.append([buf, sp])
                buf = ''
            sp = True
        else:
            buf += ch
    if buf:
        raw.append([buf, sp])
    if raw:
        raw[0][1] = False
    i = 0
    while i < len(raw) - 1:
        t, spb = raw[i]
        if t in ('\u00b1', '\u00d7', '=') or _punct_only(t, NO_LINE_END):
            nxt, nsp = raw[i + 1]
            sep = ' ' if nsp else ''
            raw[i + 1] = [t + sep + nxt, spb]
            del raw[i]
            continue
        i += 1
    merged = []
    for t, spb in raw:
        if merged and t and t[0] in NO_LINE_START:
            merged[-1] = [merged[-1][0] + (' ' if spb else '') + t, merged[-1][1]]
            continue
        if merged and _QUANT.match(merged[-1][0].split(' ')[-1]) and _UNIT_RE.match(t):
            merged[-1] = [merged[-1][0] + (' ' if spb else '') + t, merged[-1][1]]
            continue
        if merged and merged[-1][0].split(' ')[-1].endswith('\u00b1') and _QUANT.match(t):
            merged[-1] = [merged[-1][0] + (' ' if spb else '') + t, merged[-1][1]]
            continue
        merged.append([t, spb])
    if merged:
        merged[0][1] = False
    return [{'t': t, 'sp': spb} for t, spb in merged]


def join_tokens(tokens):
    out = ''
    for i, tk in enumerate(tokens):
        if i == 0:
            out = tk['t']
        else:
            out += (' ' if tk['sp'] else '') + tk['t']
    return out


def wrap_text(text, size, max_width, width_scale=1.0):
    toks = tokenize(text)
    lines = []
    cur = []
    cur_w = 0.0
    overflow = False
    space_px = 0.30 * float(size) * float(width_scale)
    for tk in toks:
        w = text_px(tk['t'], size, width_scale)
        add = w + (space_px if (cur and tk['sp']) else 0.0)
        if cur and cur_w + add > max_width + 1e-6:
            lines.append(cur)
            cur = [tk]
            cur_w = w
        else:
            cur.append(tk)
            cur_w += add
        if len(cur) == 1 and cur_w > max_width + 1e-6:
            overflow = True
    if cur:
        lines.append(cur)
    out_lines = [join_tokens(l) for l in lines]
    max_px = max([text_px(l, size, width_scale) for l in out_lines] or [0.0])
    return {'lines': out_lines, 'max_line_px': max_px, 'n_lines': len(out_lines), 'overflow': bool(overflow or max_px > max_width + 1e-6)}


def rects_intersect(a, b, pad=0):
    return not (a['x'] + a['w'] + pad <= b['x'] or b['x'] + b['w'] + pad <= a['x'] or a['y'] + a['h'] + pad <= b['y'] or b['y'] + b['h'] + pad <= a['y'])


def point_in_rect(p, r, pad=0):
    return r['x'] - pad < p['x'] < r['x'] + r['w'] + pad and r['y'] - pad < p['y'] < r['y'] + r['h'] + pad


def in_canvas(r, canvas, margin=0):
    return r['x'] >= margin and r['y'] >= margin and r['x'] + r['w'] <= canvas['width'] - margin + 1e-6 and r['y'] + r['h'] <= canvas['height'] - margin + 1e-6


def box_free(r, canvas, obstacles, occupied, anchors, pad=4, margin=2):
    if r['w'] <= 0 or r['h'] <= 0:
        return False
    if not in_canvas(r, canvas, margin):
        return False
    for ob in obstacles:
        if rects_intersect(r, ob['box'], pad):
            return False
    for oc in occupied:
        if rects_intersect(r, oc, pad):
            return False
    for a in anchors:
        if point_in_rect(a, r, 2):
            return False
    return True


def direction_to(box, pt):
    cx = box['x'] + box['w'] / 2.0
    cy = box['y'] + box['h'] / 2.0
    dx = pt['x'] - cx
    dy = pt['y'] - cy
    if abs(dy) >= abs(dx):
        return 'below' if dy > 0 else 'above'
    return 'right' if dx > 0 else 'left'


def round_box(b):
    return {'x': round(b['x'], 1), 'y': round(b['y'], 1), 'w': round(b['w'], 1), 'h': round(b['h'], 1)}


def parts_for(texts, language, order='zh_first'):
    req = texts or {}
    if language == 'zh':
        return [('zh', req.get('zh'))] if req.get('zh') else []
    if language == 'en':
        return [('en', req.get('en'))] if req.get('en') else []
    parts = []
    for lg in (('en', 'zh') if order == 'en_first' else ('zh', 'en')):
        if req.get(lg):
            parts.append((lg, req[lg]))
    return parts


def fit_in_box(parts, box, base_size, max_lines, style):
    ws = float(style['width_scale'])
    lh = float(style['line_height'])
    gap = float(style['gap_ratio'])
    min_size = max(8, int(round(base_size * float(style['min_ratio']))))
    hard_size = max(8, int(round(base_size * float(style['hard_min_ratio']))))
    for size in range(int(round(base_size)), hard_size - 1, -1):
        total_lines = 0
        total_h = 0.0
        max_px = 0.0
        overflow = False
        groups = []
        for k, (plang, ptext) in enumerate(parts):
            s = size * (float(style['en_scale']) if plang == 'en' else 1.0)
            w = wrap_text(ptext, s, box['w'], ws)
            total_lines += w['n_lines']
            total_h += w['n_lines'] * s * lh
            if k > 0:
                total_h += size * gap
            if w['overflow']:
                overflow = True
            max_px = max(max_px, w['max_line_px'])
            groups.append({'lang': plang, 'font_size': int(round(s)), 'lines': w['lines'], 'n_lines': w['n_lines'], 'max_line_px': round(w['max_line_px'], 1)})
        if not overflow and total_lines <= max_lines and total_h <= box['h'] + 1e-6:
            quality = 'ok' if size >= min_size else 'below_min_ratio'
            return {'fits': True, 'quality': quality, 'font_size': size, 'groups': groups, 'total_lines': total_lines, 'total_h': round(total_h, 1), 'max_line_px': round(max_px, 1)}
    return None


def _w_variants(box, w):
    return [{'x': box['x'], 'y': box['y'], 'w': w, 'h': box['h']},
            {'x': box['x'] + box['w'] - w, 'y': box['y'], 'w': w, 'h': box['h']},
            {'x': box['x'] + (box['w'] - w) / 2.0, 'y': box['y'], 'w': w, 'h': box['h']}]


def _h_variants(box, h):
    return [{'x': box['x'], 'y': box['y'] + box['h'] - h, 'w': box['w'], 'h': h},
            {'x': box['x'], 'y': box['y'], 'w': box['w'], 'h': h},
            {'x': box['x'], 'y': box['y'] + (box['h'] - h) / 2.0, 'w': box['w'], 'h': h}]


def expand_candidates(box, canvas):
    wmax = canvas['width'] * 0.6
    hmax = canvas['height'] * 0.8
    out = []
    for wf in (1.25, 1.5, 1.8):
        w = min(box['w'] * wf, wmax)
        if w <= box['w'] + 1:
            continue
        for cand in _w_variants(box, w):
            bb = dict(cand)
            bb['_scale'] = wf
            out.append(bb)
    for hf in (1.5, 2.2, 2.8):
        h = min(box['h'] * hf, hmax)
        if h <= box['h'] + 1:
            continue
        for cand in _h_variants(box, h):
            bb = dict(cand)
            bb['_scale'] = hf
            out.append(bb)
    for wf in (1.25, 1.5, 1.8):
        w = min(box['w'] * wf, wmax)
        if w <= box['w'] + 1:
            continue
        for hf in (1.5, 2.2, 2.8):
            h = min(box['h'] * hf, hmax)
            if h <= box['h'] + 1:
                continue
            for wc in _w_variants(box, w):
                for hc in _h_variants({'x': wc['x'], 'y': wc['y'], 'w': w, 'h': box['h']}, h):
                    bb = dict(hc)
                    bb['_scale'] = wf + hf
                    out.append(bb)
    out.sort(key=lambda r: r['_scale'])
    return out


def shift_candidates(box, anchor, canvas):
    step = max(8.0, box['h'] * 0.3)
    if anchor:
        cx = box['x'] + box['w'] / 2.0
        cy = box['y'] + box['h'] / 2.0
        dx = anchor['x'] - cx
        dy = anchor['y'] - cy
        seq = []
        if abs(dy) >= abs(dx):
            sign = -1 if dy > 0 else 1
            seq += [(0, sign * step * k) for k in (1, 2, 3, 4, 6)]
            for k in (1, 2):
                seq.append((step * k, sign * step * k))
                seq.append((-step * k, sign * step * k))
            seq += [(step * k, 0) for k in (1, 2, 3)] + [(-step * k, 0) for k in (1, 2, 3)]
        else:
            sign = -1 if dx > 0 else 1
            seq += [(sign * step * k, 0) for k in (1, 2, 3, 4, 6)]
            for k in (1, 2):
                seq.append((sign * step * k, step * k))
                seq.append((sign * step * k, -step * k))
            seq += [(0, step * k) for k in (1, 2, 3)] + [(0, -step * k) for k in (1, 2, 3)]
    else:
        seq = [(0, -step), (0, step), (step, 0), (-step, 0), (0, -2 * step), (0, 2 * step), (2 * step, 0), (-2 * step, 0)]
    out = []
    for ddx, ddy in seq:
        c = {'x': box['x'] + ddx, 'y': box['y'] + ddy, 'w': box['w'], 'h': box['h']}
        if in_canvas(c, canvas):
            out.append(c)
    return out


def _clean(cand):
    return {'x': cand['x'], 'y': cand['y'], 'w': cand['w'], 'h': cand['h']}


def _emergency_fit(parts, box, hard, style):
    ws = float(style['width_scale'])
    lh = float(style['line_height'])
    gap = float(style['gap_ratio'])
    groups = []
    total_lines = 0
    total_h = 0.0
    max_px = 0.0
    for k, (plang, ptext) in enumerate(parts):
        s = hard * (float(style['en_scale']) if plang == 'en' else 1.0)
        w = wrap_text(ptext, s, box['w'], ws)
        total_lines += w['n_lines']
        total_h += w['n_lines'] * s * lh + (hard * gap if k > 0 else 0.0)
        max_px = max(max_px, w['max_line_px'])
        groups.append({'lang': plang, 'font_size': int(round(s)), 'lines': w['lines'], 'n_lines': w['n_lines'], 'max_line_px': round(w['max_line_px'], 1)})
    return {'fits': False, 'quality': 'crowded', 'font_size': hard, 'groups': groups, 'total_lines': total_lines, 'total_h': round(total_h, 1), 'max_line_px': round(max_px, 1)}


def _entry(lab, fit, base, orig_box, box, anchor, anchor_dir, max_lines, kind, warnings):
    if isinstance(fit, dict):
        groups = fit.get('groups') or []
        font_size = fit.get('font_size', int(round(base)))
        total_lines = fit.get('total_lines', 0)
        total_h = fit.get('total_h', 0.0)
        max_px = fit.get('max_line_px', 0.0)
    else:
        groups = []
        font_size = int(round(base))
        total_lines = 0
        total_h = 0.0
        max_px = 0.0
    lines = [ln for g in groups for ln in g['lines']]
    acts = []
    if any(g['n_lines'] > 1 for g in groups):
        acts.append('wrap')
    if font_size < int(round(base)):
        acts.append('shrink')
    moved = round(box['x'], 1) != round(orig_box['x'], 1) or round(box['y'], 1) != round(orig_box['y'], 1)
    resized = round(box['w'], 1) != round(orig_box['w'], 1) or round(box['h'], 1) != round(orig_box['h'], 1)
    if kind == 'expand' or (resized and not moved):
        acts.append('expand')
    if kind == 'move' or moved:
        acts.append('move')
    if not acts:
        acts = ['keep']
    return {
        'id': lab['id'], 'original_text': lab.get('original_text') or '',
        'required': dict(lab.get('required') or {}),
        'text': '\n'.join(lines), 'lines': lines, 'line_groups': groups,
        'font_family': dict(lab.get('font_family') or {}),
        'base_font_size': base, 'font_size': font_size,
        'size_ratio': round(font_size / base, 3) if base else 1.0,
        'original_box': round_box(orig_box), 'box': round_box(box),
        'shift': {'dx': round(box['x'] - orig_box['x'], 1), 'dy': round(box['y'] - orig_box['y'], 1)},
        'align': lab.get('align') or 'center', 'anchor': anchor, 'anchor_dir': anchor_dir,
        'max_lines': max_lines, 'total_lines': total_lines,
        'text_height_px': total_h, 'max_line_px': max_px,
        'actions': acts, 'warnings': warnings,
    }


def plan_layout(spec):
    style = dict(DEFAULT_STYLE)
    for k, v in (spec.get('style') or {}).items():
        if k in STYLE_KEYS and isinstance(v, (int, float)):
            style[k] = v
    canvas = spec['canvas']
    obstacles = spec.get('obstacles') or []
    labels = spec.get('labels') or []
    language = spec.get('language') or 'en'
    order = spec.get('order') or 'zh_first'
    anchors_all = [l['anchor'] for l in labels if l.get('anchor')]
    default_base = float(spec.get('default_font_size') or 28)
    occ_order = sorted(range(len(labels)), key=lambda i: (labels[i]['box']['w'] * labels[i]['box']['h'], i))
    occupied = []
    done = {}
    for idx in occ_order:
        lab = labels[idx]
        base = float(lab.get('base_font_size') or default_base)
        box = dict(lab['box'])
        max_lines = int(lab.get('max_lines') or (4 if language == 'bilingual' else 3))
        parts = parts_for(lab.get('required'), language, order)
        anchor = lab.get('anchor')
        anchor_dir = direction_to(box, anchor) if anchor else None
        warnings = list(lab.get('warnings') or [])
        if not parts:
            warnings.append('missing_required_translation')
            entry = _entry(lab, None, base, box, box, anchor, anchor_dir, max_lines, 'in_place', warnings)
            done[idx] = entry
            occupied.append(entry['box'])
            continue
        fit0 = fit_in_box(parts, box, base, max_lines, style)
        chosen = None
        kind = 'in_place'
        if fit0 and fit0['quality'] == 'ok':
            chosen = (box, fit0)
        else:
            fallback = (box, fit0) if fit0 else None
            for cand in expand_candidates(box, canvas):
                cb = _clean(cand)
                if not box_free(cb, canvas, obstacles, occupied, anchors_all, pad=style['pad']):
                    continue
                f = fit_in_box(parts, cb, base, max_lines, style)
                if f and f['quality'] == 'ok':
                    chosen = (cb, f)
                    kind = 'expand'
                    break
            if chosen is None:
                for cb in shift_candidates(box, anchor, canvas):
                    if not box_free(cb, canvas, obstacles, occupied, anchors_all, pad=style['pad']):
                        continue
                    f = fit_in_box(parts, cb, base, max_lines, style)
                    if f and f['quality'] == 'ok':
                        chosen = (cb, f)
                        kind = 'move'
                        break
            if chosen is None and fallback is not None:
                chosen = fallback
                warnings.append('below_min_ratio')
            if chosen is None:
                for kind_try, seq in (('expand', expand_candidates(box, canvas)), ('move', shift_candidates(box, anchor, canvas))):
                    for cand in seq:
                        cb = _clean(cand)
                        if not box_free(cb, canvas, obstacles, occupied, anchors_all, pad=style['pad']):
                            continue
                        f = fit_in_box(parts, cb, base, max_lines, style)
                        if f:
                            chosen = (cb, f)
                            kind = kind_try
                            break
                    if chosen is not None:
                        break
            if chosen is None:
                hard = max(8, int(round(base * float(style['hard_min_ratio']))))
                chosen = (box, _emergency_fit(parts, box, hard, style))
                warnings.append('crowded_text_overflow')
        final_box, fit = chosen
        entry = _entry(lab, fit, base, box, final_box, anchor, anchor_dir, max_lines, kind, warnings)
        done[idx] = entry
        occupied.append(entry['box'])
    planned = [done[i] for i in range(len(labels))]
    violations = check_layout(planned, canvas, obstacles, anchors_all, style)
    summary = _summary(planned, violations, style)
    return {'labels': planned, 'violations': violations, 'summary': summary, 'obstacles': obstacles, 'anchors': anchors_all, 'style': style}


def check_layout(planned, canvas, obstacles, anchors, style):
    out = []
    min_ratio = float(style.get('min_ratio', DEFAULT_STYLE['min_ratio']))
    for e in planned:
        b = e['box']
        if not in_canvas(b, canvas):
            out.append({'id': e['id'], 'code': 'out_of_canvas'})
        for ob in obstacles:
            if rects_intersect(b, ob['box'], 0):
                out.append({'id': e['id'], 'code': 'covers_obstacle', 'obstacle': ob.get('id', '?')})
        for a in anchors:
            if point_in_rect(a, b, 0):
                out.append({'id': e['id'], 'code': 'covers_anchor', 'anchor': a})
        if e['size_ratio'] < min_ratio - 1e-9:
            out.append({'id': e['id'], 'code': 'size_ratio_low', 'ratio': e['size_ratio']})
        if e['line_groups'] and e['max_line_px'] > b['w'] + 0.5:
            out.append({'id': e['id'], 'code': 'text_overflow_width', 'text_px': e['max_line_px'], 'box_w': b['w']})
        if e['line_groups'] and e['text_height_px'] > b['h'] + 0.5:
            out.append({'id': e['id'], 'code': 'text_overflow_height', 'text_px': e['text_height_px'], 'box_h': b['h']})
    for i in range(len(planned)):
        for j in range(i + 1, len(planned)):
            if rects_intersect(planned[i]['box'], planned[j]['box'], 0):
                out.append({'id': planned[i]['id'], 'code': 'label_overlap', 'other': planned[j]['id']})
    return out


def _summary(planned, violations, style):
    min_ratio = float(style.get('min_ratio', DEFAULT_STYLE['min_ratio']))
    return {
        'labels': len(planned),
        'kept': sum(1 for e in planned if e['actions'] == ['keep']),
        'wrapped': sum(1 for e in planned if 'wrap' in e['actions']),
        'shrunk': sum(1 for e in planned if 'shrink' in e['actions']),
        'moved': sum(1 for e in planned if 'move' in e['actions']),
        'expanded': sum(1 for e in planned if 'expand' in e['actions']),
        'below_min_ratio': sum(1 for e in planned if e['size_ratio'] < min_ratio - 1e-9),
        'violations': len(violations),
        'min_size_ratio': min([e['size_ratio'] for e in planned] or [1.0]),
    }


def naive_eval(spec):
    """Naive baseline: single-line texts per language at base size inside the unchanged original box."""
    style = dict(DEFAULT_STYLE)
    for k, v in (spec.get('style') or {}).items():
        if k in STYLE_KEYS and isinstance(v, (int, float)):
            style[k] = v
    canvas = spec['canvas']
    obstacles = spec.get('obstacles') or []
    labels = spec.get('labels') or []
    language = spec.get('language') or 'en'
    order = spec.get('order') or 'zh_first'
    default_base = float(spec.get('default_font_size') or 28)
    anchors = [l['anchor'] for l in labels if l.get('anchor')]
    stats = {'labels': len(labels), 'overflow_w': 0, 'overflow_h': 0, 'out_of_canvas': 0, 'covers_obstacle': 0, 'covers_anchor': 0, 'overlaps': 0, 'unreadable': 0, 'problem_labels': 0, 'max_overflow_ratio': 0.0}
    boxes = []
    problem = set()
    for i, lab in enumerate(labels):
        base = float(lab.get('base_font_size') or default_base)
        parts = parts_for(lab.get('required'), language, order)
        n_lines = max(1, len(parts))
        max_px = max([text_px(t, base * (float(style['en_scale']) if pl == 'en' else 1.0), style['width_scale']) for pl, t in parts] or [0.0])
        h_px = n_lines * base * float(style['line_height']) + max(0, n_lines - 1) * base * float(style['gap_ratio'])
        box = dict(lab['box'])
        ratio = max(max_px / box['w'] if box['w'] else 99.0, h_px / box['h'] if box['h'] else 99.0)
        stats['max_overflow_ratio'] = max(stats['max_overflow_ratio'], round(ratio, 3))
        bad = False
        if max_px > box['w'] + 0.5:
            stats['overflow_w'] += 1
            bad = True
        if h_px > box['h'] + 0.5:
            stats['overflow_h'] += 1
            bad = True
        if max_px > box['w'] * 1.5 or h_px > box['h'] * 1.5:
            stats['unreadable'] += 1
        if not in_canvas(box, canvas):
            stats['out_of_canvas'] += 1
            bad = True
        for ob in obstacles:
            if rects_intersect(box, ob['box'], 0):
                stats['covers_obstacle'] += 1
                bad = True
                break
        for a in anchors:
            if point_in_rect(a, box, 0):
                stats['covers_anchor'] += 1
                bad = True
                break
        if bad:
            problem.add(i)
        boxes.append((i, box))
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            if rects_intersect(boxes[a][1], boxes[b][1], 0):
                stats['overlaps'] += 1
                problem.add(boxes[a][0])
                problem.add(boxes[b][0])
    stats['problem_labels'] = len(problem)
    stats['clean_labels'] = len(labels) - len(problem)
    return stats
