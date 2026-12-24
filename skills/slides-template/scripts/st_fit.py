"""Deterministic text-fit, image-fit, grid and contrast math (stdlib only)."""
import math, re


def normalize_hex(s, default='000000'):
    s = re.sub('[^0-9A-Fa-f]', '', str(s or ''))
    return s[:6].upper() if len(s) >= 6 else default.upper()


def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex6):
    h = normalize_hex(hex6)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(h1, h2):
    l1, l2 = luminance(h1), luminance(h2)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 3)


def char_em(ch):
    o = ord(ch)
    if o >= 0x2E80:
        return 1.0
    if ch == ' ':
        return 0.28
    if ch in '.,:;\'!|':
        return 0.28
    if ch in 'iljI1':
        return 0.32
    if ch in 'mwMW':
        return 0.85
    if ch in '-\u2013\u2014()[]/':
        return 0.36
    if ch.isupper():
        return 0.64
    if ch.isdigit():
        return 0.56
    return 0.52


def text_width_em(s):
    return sum(char_em(c) for c in s)


def _tokens(text):
    out = []
    buf = ''
    for ch in text:
        if ord(ch) >= 0x2E80 or ch == ' ':
            if buf:
                out.append(buf)
                buf = ''
            out.append(ch)
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def wrap_lines(text, width_in, pt):
    cap = max(1.0, width_in * 72.0 / max(1.0, pt))
    lines = 0
    for para in str(text).split('\n'):
        cur = 0.0
        n = 1
        for tok in _tokens(para):
            w = text_width_em(tok)
            if tok == ' ' and cur == 0:
                continue
            if cur + w <= cap + 1e-9:
                cur += w
                continue
            if tok == ' ':
                n += 1
                cur = 0.0
                continue
            if w > cap:
                extra = int(w // cap)
                n += extra
                cur = w - extra * cap
                continue
            n += 1
            cur = w
        lines += n
    return max(1, lines)


def text_height_in(lines, pt, spacing=1.18, para_gap_em=0.0, n_paras=1):
    return round((lines * pt * spacing + max(0, n_paras - 1) * para_gap_em * pt) / 72.0, 3)


def truncate_text(text, n):
    text = str(text)
    if n >= len(text):
        return text
    cut = max(2, n - 1)
    while cut > 2 and text[cut - 1].isdigit() and text[cut:cut + 1].isdigit():
        cut -= 1
    return text[:cut].rstrip(' ,;:\uff0c\uff1b\u3001') + '\u2026'


def shorten_candidates(text):
    text = str(text)
    poses = [i for i, ch in enumerate(text) if ch in '\uff1b;\u3002\uff0c,\u3001' or (ch == ' ' and i > len(text) * 0.45)]
    out = []
    seen = set()
    for pos in sorted(poses, reverse=True):
        piece = text[:pos].rstrip(' \uff0c,;\uff1b\u3001')
        if len(piece) < 8:
            continue
        cand = piece + '\u2026'
        if cand not in seen:
            seen.add(cand)
            out.append(cand)
    if text and (not out or out[-1] != text):
        out.append(truncate_text(text, max(8, int(len(text) * 0.7))))
    return out


def fit_text(text, box_w, box_h, ladder, min_pt, spacing=1.18, max_lines=None):
    text = str(text or '').strip()
    sizes = [int(s) for s in ladder if int(s) >= min_pt] or [int(min_pt)]
    for pt in sizes:
        ln = wrap_lines(text, box_w, pt)
        h = text_height_in(ln, pt, spacing)
        if (max_lines is None or ln <= max_lines) and h <= box_h + 1e-6:
            return {'text': text, 'pt': pt, 'lines': ln, 'height': h, 'fits': True,
                    'below_floor': pt < min_pt, 'shortened': False, 'min_pt': min_pt}
    base = str(min_pt) if min_pt in sizes or not sizes else str(sizes[0])
    pt = int(min_pt)
    for cand in shorten_candidates(text):
        ln = wrap_lines(cand, box_w, pt)
        h = text_height_in(ln, pt, spacing)
        if (max_lines is None or ln <= max_lines) and h <= box_h + 1e-6:
            return {'text': cand, 'pt': pt, 'lines': ln, 'height': h, 'fits': True,
                    'below_floor': False, 'shortened': True, 'full': text, 'min_pt': min_pt}
    n = max(8, int(len(text) * 0.6))
    while n > 8:
        cand = truncate_text(text, n)
        ln = wrap_lines(cand, box_w, pt)
        h = text_height_in(ln, pt, spacing)
        if (max_lines is None or ln <= max_lines) and h <= box_h + 1e-6:
            return {'text': cand, 'pt': pt, 'lines': ln, 'height': h, 'fits': True,
                    'below_floor': False, 'shortened': True, 'full': text, 'min_pt': min_pt}
        n = int(n * 0.85)
    cand = truncate_text(text, 8)
    ln = wrap_lines(cand, box_w, pt)
    h = text_height_in(ln, pt, spacing)
    return {'text': cand, 'pt': pt, 'lines': ln, 'height': h, 'fits': h <= box_h + 1e-6,
            'below_floor': False, 'shortened': True, 'full': text, 'min_pt': min_pt, 'overflow': h > box_h + 1e-6}


def fit_block(paragraphs, box_w, box_h, ladder, min_pt, spacing=1.18, para_gap_em=0.35):
    paras = [str(p).strip() for p in paragraphs if str(p).strip()]
    sizes = [int(s) for s in ladder if int(s) >= min_pt] or [int(min_pt)]

    def measure(items, pt):
        lines = [wrap_lines(t, box_w, pt) for t in items]
        total_lines = sum(lines)
        h = round((total_lines * pt * spacing + max(0, len(items) - 1) * para_gap_em * pt) / 72.0, 3)
        return lines, h

    for pt in sizes:
        lines, h = measure(paras, pt)
        if h <= box_h + 1e-6:
            return {'pt': pt, 'items': paras, 'lines': lines, 'height': h, 'fits': True,
                    'below_floor': pt < min_pt, 'shortened': False, 'moved_to_notes': []}
    pt = int(min_pt)
    cur = list(paras)
    shortened = False
    for _ in range(12):
        lines, h = measure(cur, pt)
        if h <= box_h + 1e-6:
            return {'pt': pt, 'items': cur, 'lines': lines, 'height': h, 'fits': True,
                    'below_floor': False, 'shortened': shortened, 'moved_to_notes': []}
        changed = False
        for j in range(len(cur)):
            ln = wrap_lines(cur[j], box_w, pt)
            if ln <= 1:
                continue
            cand = truncate_text(cur[j], max(8, int(len(cur[j]) * 0.75)))
            if cand != cur[j]:
                cur[j] = cand
                shortened = True
                changed = True
        if not changed:
            break
    moved = []
    while len(cur) > 1:
        m = cur.pop()
        if m not in moved:
            moved.append(m)
        lines, h = measure(cur, pt)
        if h <= box_h + 1e-6:
            return {'pt': pt, 'items': cur, 'lines': lines, 'height': h, 'fits': True,
                    'below_floor': False, 'shortened': shortened, 'moved_to_notes': moved}
    lines, h = measure(cur, pt)
    return {'pt': pt, 'items': cur, 'lines': lines, 'height': h, 'fits': h <= box_h + 1e-6,
            'below_floor': False, 'shortened': shortened, 'moved_to_notes': moved,
            'overflow': h > box_h + 1e-6}


def grid_cells(n, box, gutter=0.15, cols=None):
    n = max(1, int(n))
    bw, bh = box['w'], box['h']
    if cols is None:
        if n <= 1:
            cols = 1
        elif n <= 4:
            cols = 2 if bw / max(bh, 0.01) >= 1.0 else 1
        else:
            cols = 3
    cols = max(1, min(cols, n))
    rows = int(math.ceil(n / float(cols)))
    cw = (bw - (cols - 1) * gutter) / cols
    ch = (bh - (rows - 1) * gutter) / rows
    cells = []
    for i in range(n):
        r, c = divmod(i, cols)
        cells.append({'row': r, 'col': c, 'x': round(box['x'] + c * (cw + gutter), 4),
                      'y': round(box['y'] + r * (ch + gutter), 4), 'w': round(cw, 4), 'h': round(ch, 4)})
    return {'cols': cols, 'rows': rows, 'gutter': gutter, 'cells': cells}


def fit_picture(px_w, px_h, box, caption_h=0.0, mode='contain'):
    iw, ih = box['w'], max(0.1, box['h'] - caption_h)
    px_w = int(px_w or 0)
    px_h = int(px_h or 0)
    known = px_w > 0 and px_h > 0
    aspect = (px_w / float(px_h)) if known else 16.0 / 9.0
    if mode == 'stretch':
        return {'x': round(box['x'], 4), 'y': round(box['y'], 4), 'w': round(iw, 4), 'h': round(ih, 4),
                'scale_x': round(iw / iw, 4), 'scale_y': round(ih / ih, 4), 'aspect_error': round(abs((iw / ih) - aspect) / aspect, 4),
                'ppi': round(px_w / iw, 1) if known else 0, 'mode': 'stretch', 'intrinsic_known': known}
    box_aspect = iw / max(ih, 0.01)
    if aspect >= box_aspect:
        w = iw
        h = iw / aspect
    else:
        h = ih
        w = ih * aspect
    x = box['x'] + (iw - w) / 2.0
    y = box['y'] + (ih - h) / 2.0
    return {'x': round(x, 4), 'y': round(y, 4), 'w': round(w, 4), 'h': round(h, 4),
            'scale': round(w / (px_w / 96.0), 4) if known else None,
            'aspect_error': round(abs((w / h) - aspect) / aspect, 5), 'ppi': round(px_w / w, 1) if known else 0,
            'mode': 'contain', 'intrinsic_known': known,
            'letterbox': {'w': round(iw - w, 4), 'h': round(ih - h, 4)}}
def wrap_text_lines(text, width_in, pt):
    cap = max(1.0, width_in * 72.0 / max(1.0, pt))
    out = []
    for para in str(text).split('\n'):
        if not para:
            out.append('')
            continue
        cur, cur_w = '', 0.0
        for tok in _tokens(para):
            w = text_width_em(tok)
            if tok == ' ' and cur == '':
                continue
            if cur_w + w <= cap + 1e-9:
                cur += tok
                cur_w += w
                continue
            if tok == ' ':
                out.append(cur)
                cur, cur_w = '', 0.0
                continue
            if w > cap:
                piece, piece_w = '', 0.0
                for ch in tok:
                    cw = char_em(ch)
                    if piece and piece_w + cw > cap + 1e-9:
                        out.append(piece)
                        piece, piece_w = '', 0.0
                    piece += ch
                    piece_w += cw
                cur, cur_w = piece, piece_w
                continue
            out.append(cur)
            cur, cur_w = tok, w
        out.append(cur)
    return out or ['']


def pick_contrast_color(candidates, bg='FFFFFF', threshold=4.5):
    cands = [normalize_hex(c) for c in candidates if c]
    for c in cands:
        r = contrast_ratio(c, bg)
        if r >= threshold - 1e-6:
            return c, r, False
    white_r, black_r = contrast_ratio('FFFFFF', bg), contrast_ratio('000000', bg)
    if white_r >= black_r:
        return 'FFFFFF', white_r, True
    return '000000', black_r, True
