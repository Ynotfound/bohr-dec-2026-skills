'''Layout analysis: header/footer stripping, gutter-aware column reading order, block grouping.'''
from __future__ import annotations
import bisect
import re
import rpp_io

PN_PATTERNS = [re.compile('^[0-9]{1,4}$'),
               re.compile('^[-\u2013\u2014] [0-9]{1,4} [-\u2013\u2014]$'),
               re.compile('^page [0-9]{1,4}( of [0-9]{1,4})?$'),
               re.compile('^[ivxlc]{1,7}$'),
               re.compile('^[\u00b7\u2022|] [0-9]{1,4}$'),
               re.compile('^[0-9]{1,4} [\u00b7\u2022|]$'),
               re.compile('^[\u00b7\u2022|]?[ \t]*[0-9]{1,4}[ \t]*[\u00b7\u2022|]?$')]
UNIT_HEAD_RE = re.compile(r'^(?:[0-9]{1,2}(?:\.[0-9]{1,2}){0,3}\.?|[IVXLC]{1,5}\.)[ \t]+[A-Z]')
CAPTION_START_RE = re.compile(r'^(?:Figure|Fig\.?|Scheme|Chart|Extended Data Fig(?:ure)?\.?|Supplementary Fig(?:ure)?\.?|图)[ \t]*[A-Z]?[0-9]|^(?:Table|Extended Data Table|Supplementary Table|表)[ \t]*(?:[A-Z]?[0-9]|[IVXLC]{1,4}(?=[.:：\s]|$))')
FOOT_MARK_RE = re.compile('^[\u2020\u2021\u00a7\u00b6\u2217*\u2709]')

def _norm_key(s):
    return re.sub('[0-9]+', '#', rpp_io.norm_ws(s).lower())

def _is_page_number(s):
    t = rpp_io.norm_ws(s).lower()
    return any(p.match(t) for p in PN_PATTERNS)

def detect_headers_footers(pages, cfg):
    cand = {}
    per_page = {}
    for pg in pages:
        H = float(pg.get('height') or 792.0)
        top_band = H * cfg['header_band']
        bot_band = H * (1.0 - cfg['footer_band'])
        for i, ln in enumerate(pg.get('lines', [])):
            bb = ln.get('bbox')
            if not bb:
                continue
            where = None
            if bb[1] <= top_band:
                where = 'top'
            elif bb[3] >= bot_band:
                where = 'bottom'
            if not where:
                continue
            per_page.setdefault(pg['page'], []).append((i, where, ln))
            key = _norm_key(ln.get('text', ''))
            ent = cand.setdefault(key, {'pages': set(), 'where': where})
            ent['pages'].add(pg['page'])
    marked = {}
    records = []
    for page_no in sorted(per_page):
        for i, where, ln in per_page[page_no]:
            key = _norm_key(ln.get('text', ''))
            ent = cand.get(key, {})
            seen = sorted(ent.get('pages', ()))
            repeated = len(seen) >= max(2, int(cfg['repeat_min_pages'])) and where == ent.get('where')
            role = None
            basis = None
            if repeated and len(ln.get('text', '')) <= 140:
                role = 'header' if where == 'top' else 'footer'
                basis = 'text repeats in the same page band on %d pages' % len(seen)
            elif _is_page_number(ln.get('text', '')):
                role = 'page_number'
                basis = 'page-number pattern in margin band'
            if role is None:
                continue
            marked[(page_no, i)] = role
            records.append({'page': page_no, 'text': ln.get('text', ''), 'bbox': ln.get('bbox'), 'role': role,
                            'pages_seen': seen, 'basis': basis})
    records.sort(key=lambda r: (r['page'], (r['bbox'] or [0, 0])[1], r['text']))
    return marked, records

def _weighted_body_size(pages, marked):
    vals = []
    for pg in pages:
        for i, ln in enumerate(pg.get('lines', [])):
            if (pg['page'], i) in marked:
                continue
            sz = ln.get('size')
            if sz:
                vals.append((float(sz), max(1, len(ln.get('text', '')))))
    if not vals:
        return 10.0
    vals.sort()
    total = sum(w for _, w in vals)
    acc = 0
    for sz, w in vals:
        acc += w
        if acc >= total / 2.0:
            return sz
    return vals[-1][0]

def is_footnote_line(ln, H, body_size, cfg):
    bb = ln.get('bbox')
    if not bb:
        return False
    t = (ln.get('text') or '').strip()
    if not t:
        return False
    in_bottom = bb[3] >= H * (1.0 - cfg['footer_band'] * 1.15)
    if not in_bottom:
        return False
    sz = float(ln.get('size') or body_size)
    if FOOT_MARK_RE.match(t) and len(t) > 2:
        return True
    return sz <= 0.84 * body_size and len(t) > 15

def _content_bounds(lines, width):
    xs0 = sorted(l['bbox'][0] for l in lines if l.get('bbox'))
    xs1 = sorted(l['bbox'][2] for l in lines if l.get('bbox'))
    if not xs0:
        return 0.0, float(width or 612.0)
    n = len(xs0)
    lo = float(xs0[min(n - 1, int(n * 0.02))])
    hi = float(xs1[min(n - 1, int(n * 0.98))])
    return lo, max(hi, lo + 1.0)

def _sub_gaps(ivs, lo, hi, cfg, c_margin=0.18):
    '''Find column gutters by scanning split centres: lines ending left of the centre must be
    balanced by lines starting right of it; a few spanning lines (titles, full-width notes)
    are tolerated as long as they stay a minority.'''
    W = hi - lo
    if len(ivs) < 6 or W <= 40:
        return []
    min_gap = max(cfg['col_gap_pt'], cfg['col_gap_frac'] * W)
    half = min_gap / 2.0
    x0s = sorted(t[0] for t in ivs)
    x1s = sorted(t[1] for t in ivs)
    n = len(ivs)
    start = int(lo + c_margin * W) + 1
    stop = int(hi - c_margin * W)
    if stop <= start:
        return []
    ok_pts = []
    for c in range(start, stop + 1):
        nl = bisect.bisect_right(x1s, c - half)
        nr = n - bisect.bisect_left(x0s, c + half)
        if nl < 3 or nr < 3:
            continue
        span = n - nl - nr
        if span > nl + nr:
            continue
        narrow_cross = sum(1 for t in ivs if t[1] > c - half and t[0] < c + half and (t[1] - t[0]) < 0.55 * W)
        if narrow_cross > max(2, int(0.25 * min(nl, nr))):
            continue
        left = [t for t in ivs if t[1] <= c - half]
        right = [t for t in ivs if t[0] >= c + half]
        if sum(1 for t in left if t[3] >= 24) < 3 or sum(1 for t in right if t[3] >= 24) < 3:
            continue
        pairs = sum(1 for r in right if any(abs(r[2] - l2[2]) <= 2.0 for l2 in left))
        med_l = rpp_io.median([t[3] for t in left]) or 0
        med_r = rpp_io.median([t[3] for t in right]) or 0
        if pairs > 0.5 * max(1, min(nl, nr)) and min(med_l, med_r) < 20:
            continue
        ok_pts.append((c, nl, nr))
    valleys = []
    for c, nl, nr in ok_pts:
        if valleys and c - valleys[-1][-1][0] <= 1:
            valleys[-1].append((c, nl, nr))
        else:
            valleys.append([(c, nl, nr)])
    out = []
    for run in valleys:
        mid = (run[0][0] + run[-1][0]) / 2.0
        c_best, nl, nr = max(run, key=lambda t: (t[1] + t[2], -abs(t[1] - t[2]), -abs(t[0] - mid)))
        left = [t for t in ivs if t[1] <= c_best - half]
        right = [t for t in ivs if t[0] >= c_best + half]
        g0 = max(t[1] for t in left)
        g1 = min(t[0] for t in right)
        if g1 - g0 >= min_gap * 0.999:
            out.append((g0, g1))
    out.sort()
    merged = []
    for g in out:
        if merged and g[0] <= merged[-1][1] + 1.0:
            merged[-1] = (merged[-1][0], max(merged[-1][1], g[1]))
        else:
            merged.append(g)
    return merged


def _find_gutters(lines, lo, hi, cfg, max_cols=3):
    W = hi - lo
    if len(lines) < 6 or W <= 40:
        return []
    wide_thresh = 0.80 * W
    ivs = []
    for l in lines:
        b = l['bbox']
        if (b[2] - b[0]) >= wide_thresh:
            continue
        ivs.append((b[0], b[2], (b[1] + b[3]) / 2.0, len(l.get('text') or '')))
    cands = _sub_gaps(ivs, lo, hi, cfg)
    if not cands:
        return []
    if len(cands) > max_cols - 1:
        cands = sorted(cands, key=lambda g: (-(g[1] - g[0]), g[0]))[:max_cols - 1]
    return sorted(cands)

def _simple_order(lines, cfg):
    ls = sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0]))
    rows = []
    for l in ls:
        b = l['bbox']
        cy = (b[1] + b[3]) / 2.0
        if rows:
            rb = rows[-1]['ref']['bbox']
            h = max(rb[3] - rb[1], b[3] - b[1], 1.0)
            if abs(cy - (rb[1] + rb[3]) / 2.0) <= 0.45 * h:
                rows[-1]['ls'].append(l)
                continue
        rows.append({'ref': l, 'ls': [l]})
    out = []
    for row in rows:
        out.extend(sorted(row['ls'], key=lambda l: l['bbox'][0]))
    return out

def order_lines(lines, width, cfg, info=None):
    '''Reading order: keep full-width bands top-to-bottom, read columns left-to-right per band.'''
    if not lines:
        return []
    if any(not l.get('bbox') for l in lines):
        if info is not None:
            info.update({'method': 'sequential_no_geometry', 'columns': 1})
        return list(lines)
    lo, hi = _content_bounds(lines, width)
    gutters = _find_gutters(lines, lo, hi, cfg)
    if not gutters:
        if info is not None:
            info.update({'method': 'simple_xy', 'columns': 1})
        return _simple_order(lines, cfg)
    if info is not None:
        info.update({'method': 'column_gutter_xy' if len(gutters) == 1 else 'multi_column_gutter_xy',
                     'columns': len(gutters) + 1,
                     'gutters': [[rpp_io.r4(a), rpp_io.r4(b)] for a, b in gutters]})
    mids = [(g0 + g1) / 2.0 for g0, g1 in gutters]
    ordered_in = sorted(lines, key=lambda l: (l['bbox'][1], l['bbox'][0]))
    out = []
    band = []
    def flush_band():
        if not band:
            return
        cols = [[] for _ in range(len(gutters) + 1)]
        for l in band:
            cx = (l['bbox'][0] + l['bbox'][2]) / 2.0
            idx = 0
            while idx < len(mids) and cx > mids[idx]:
                idx += 1
            cols[idx].append(l)
        for col in cols:
            out.extend(_simple_order(col, cfg))
        del band[:]
    for l in ordered_in:
        b = l['bbox']
        if any(b[0] < g1 - 1.0 and b[2] > g0 + 1.0 for g0, g1 in gutters):
            flush_band()
            out.append(l)
        else:
            band.append(l)
    flush_band()
    return out

def _starts_unit(t):
    t = (t or '').strip()
    if CAPTION_START_RE.match(t):
        return 'caption'
    if len(t) <= 100 and UNIT_HEAD_RE.match(t):
        return 'heading'
    return None

def layout_document(doc, cfg):
    '''Strip margins, order lines, group them into role-agnostic blocks (footnote role set here).'''
    pages = sorted(doc.get('pages', []), key=lambda p: p.get('page', 0))
    marked, hf_records = detect_headers_footers(pages, cfg)
    body_size = _weighted_body_size(pages, marked)
    blocks = []
    foot_records = []
    page_stats = []
    order_basis = []
    order_counter = 0
    for pg in pages:
        pno = pg['page']
        H = float(pg.get('height') or 792.0)
        W = float(pg.get('width') or 612.0)
        body = []
        foots = []
        hf_count = 0
        for i, ln in enumerate(pg.get('lines', [])):
            if (pno, i) in marked:
                hf_count += 1
                continue
            if is_footnote_line(ln, H, body_size, cfg):
                foots.append(ln)
                foot_records.append({'page': pno, 'text': ln.get('text', ''), 'bbox': ln.get('bbox'),
                                     'size': ln.get('size'), 'basis': 'bottom band small font or footnote marker'})
            else:
                body.append(ln)
        rinfo = {}
        ordered = order_lines(body, W, cfg, info=rinfo)
        has_geom = bool(body) and all(l.get('bbox') for l in body)
        basis = dict(rinfo) if (has_geom and rinfo) else {'method': 'sequential_no_geometry', 'columns': 1}
        basis['page'] = pno
        basis['body_lines'] = len(body)
        order_basis.append(basis)
        page_blocks = []
        cur = None
        prev = None
        prev_unit = False
        for ln in ordered:
            unit = _starts_unit(ln.get('text'))
            start_new = cur is None or bool(unit)
            if cur is not None and prev is not None and prev.get('bbox') and ln.get('bbox'):
                pb = prev['bbox']
                lb = ln['bbox']
                ps = float(prev.get('size') or body_size)
                ls = float(ln.get('size') or body_size)
                gap = lb[1] - pb[3]
                tight = gap <= max(1.5, cfg['block_gap_ratio'] * max(ps, ls))
                sz_same = abs(ps - ls) <= 0.13 * max(ps, ls)
                same_indent = (lb[0] >= pb[0] - 6.0) and (lb[0] - pb[0] <= 0.95 * max(ps, ls))
                same_weight = bool(prev.get('bold')) == bool(ln.get('bold'))
                if prev_unit == 'heading' and not start_new:
                    strong = bool(prev.get('bold')) or ps >= 1.08 * body_size
                    if not (strong and sz_same and tight and same_indent and same_weight):
                        start_new = True
                elif prev_unit == 'caption' and not start_new:
                    prev_open = not re.search(r'[.!?\u3002\uff01\uff1f][ \t]*$', prev.get('text') or '')
                    if not (prev_open and sz_same and tight and same_indent):
                        start_new = True
                elif prev_unit and not start_new:
                    start_new = True
                elif not start_new and not (tight and sz_same and same_indent):
                    start_new = True
            elif cur is not None and prev_unit:
                start_new = True
            if start_new:
                cur = {'page': pno, 'lines': [ln], 'hint': unit or ''}
                page_blocks.append(cur)
            else:
                cur['lines'].append(ln)
            prev = ln
            prev_unit = unit
        foots_sorted = sorted(foots, key=lambda l: ((l.get('bbox') or [0, 0, 0, 0])[1], (l.get('bbox') or [0, 0, 0, 0])[0]))
        for f in foots_sorted:
            page_blocks.append({'page': pno, 'lines': [f], 'hint': 'footnote'})
        per_page_no = 0
        for b in page_blocks:
            lines = b['lines']
            text, jflags = rpp_io.join_lines([l.get('text', '') for l in lines])
            if not text.strip():
                continue
            per_page_no += 1
            order_counter += 1
            sz = rpp_io.median([float(l['size']) for l in lines if l.get('size')])
            bold = sum(1 for l in lines if l.get('bold')) * 2 >= len(lines)
            flags = sorted(set(jflags) | set(f for l in lines for f in (l.get('flags') or [])))
            hint = b.get('hint') or ''
            blocks.append({'id': 'p%d-b%03d' % (pno, per_page_no), 'page': pno, 'order': order_counter,
                           'bbox': rpp_io.bbox_union([l.get('bbox') for l in lines]), 'text': text,
                           'size': rpp_io.r4(sz) if sz else None, 'bold': bold, 'flags': flags,
                           'line_count': len(lines), 'lines': lines, 'hint': hint,
                           'role': 'footnote' if hint == 'footnote' else 'unassigned'})
        page_stats.append({'page': pno, 'width': W, 'height': H, 'lines_total': len(pg.get('lines', [])),
                           'chars': sum(len(l.get('text') or '') for l in pg.get('lines', [])),
                           'header_footer_lines': hf_count, 'body_lines': len(body), 'footnote_lines': len(foots),
                           'blocks': per_page_no, 'images': pg.get('image_count', 0),
                           'drawings': pg.get('drawings', 0), 'no_text_layer': bool(pg.get('no_text_layer')),
                           'ocr': pg.get('ocr'), 'tables_backend': pg.get('tables', []),
                           'images_backend': pg.get('images', []), 'flags': pg.get('flags', [])})
    return {'blocks': blocks, 'headers_footers': hf_records, 'footnotes': foot_records, 'page_stats': page_stats,
            'body_size': body_size, 'order_basis': order_basis}
