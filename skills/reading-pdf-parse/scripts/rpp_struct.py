'''Structure recognition: front matter, headings, captions, equations, tables, references (part 1).'''
from __future__ import annotations
import re
import rpp_io
import rpp_layout
from rpp_io import r4

KNOWN_HEADINGS = {
    'abstract': 'abstract', 'summary': 'abstract', '摘要': 'abstract',
    'introduction': 'introduction', 'background': 'introduction', '引言': 'introduction', '前言': 'introduction',
    'methods': 'methods', 'method': 'methods', 'materials and methods': 'methods', 'methodology': 'methods',
    'experimental': 'methods', 'experimental section': 'methods', 'experimental procedures': 'methods', 'online methods': 'methods', '方法': 'methods', '材料与方法': 'methods',
    'results': 'results', 'results and discussion': 'results', '结果': 'results',
    'discussion': 'discussion', '讨论': 'discussion',
    'conclusion': 'conclusion', 'conclusions': 'conclusion', 'concluding remarks': 'conclusion', 'conclusions and outlook': 'conclusion', '结论': 'conclusion',
    'references': 'references', 'reference': 'references', 'bibliography': 'references', 'literature cited': 'references', 'works cited': 'references', '参考文献': 'references',
    'acknowledgments': 'acknowledgments', 'acknowledgements': 'acknowledgments', 'acknowledgment': 'acknowledgments',
    'acknowledgement': 'acknowledgments', '致谢': 'acknowledgments',
    'keywords': 'keywords', 'key words': 'keywords', 'index terms': 'keywords', 'key terms': 'keywords', '关键词': 'keywords',
    'appendix': 'appendix', 'supplementary information': 'appendix', 'supporting information': 'appendix', '附录': 'appendix',
    'author contributions': 'back_matter', 'funding': 'back_matter', 'data availability': 'back_matter',
    'conflict of interest': 'back_matter', 'competing interests': 'back_matter',
}
NUM_HEAD_RE = re.compile(r'^([0-9]{1,2}(?:\.[0-9]{1,2}){0,3})\.?[ \t]+([A-Za-z' + chr(0x4e00) + '-' + chr(0x9fff) + r'][^.;!?]{0,88})$')
ROMAN_HEAD_RE = re.compile(r'^([IVXLC]{1,5})\.?[ \t]+([A-Z][^.;!?]{0,88})$')
CAPTION_RE = re.compile(r'^(Figure|Fig\.?|Table|Scheme|Chart|Extended Data Fig(?:ure)?\.?|Extended Data Table|Supplementary (?:Table|Fig(?:ure)?\.?)|图|表)[ \t]*([A-Z]?[0-9]{1,3}[A-Za-z]?|[IVXLC]{1,4})(?:[.:：|][ \t]*|[ \t]+|$)(.*)$')
EQUATION_NUM_RE = re.compile(r'\(([0-9]{1,3}(?:\.[0-9]{1,3})?[a-z]?)\)[ \t]*$')
KEYWORDS_RE = re.compile(r'^(?i:Key\s?words?|Index\s+Terms|关键词)[ \t]*[:：—–-][ \t]*(.+)$')
ABSTRACT_RE = re.compile(r'^(?:(?i:Abstract)\b|摘要)[ \t]*[.:：—–-]?[ \t]*(.*)$')
REF_BRACKET_RE = re.compile(r'\[([0-9]{1,3})\][ \t]*')
DOI_RE = re.compile(r'10\.[0-9]{4,9}/[^ \t]+')
YEAR_RE = re.compile(r'\((?:19|20)[0-9]{2}[a-z]?\)|(?<![0-9])(?:19|20)[0-9]{2}[a-z]?(?![0-9])')
CAPTION_VERB_RE = re.compile(r'^(?:shows?|lists?|summari[sz]es?|presents?|reports?|gives?|compares?|displays?|contains?|is|are|was|were)(?![A-Za-z])')
REF_NUM_RE = re.compile(r'^\[([0-9]{1,3})\][ \t]*')
REF_PLAIN_RE = re.compile(r'^([0-9]{1,3})[.)][ \t]+')
REF_AUTHOR_RE = re.compile(r"^[A-Z][A-Za-z'\-]+,\s+(?:[A-Z]\.|[A-Z][a-z]+)")
URL_RE = re.compile(r'https?://[^\s]+')
ARXIV_RE = re.compile(r'(?:arXiv:\s*|arxiv\.org/abs/)([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)', re.I)

def caption_info(text):
    t = rpp_io.norm_ws(text)
    m = CAPTION_RE.match(t)
    if not m:
        return None
    raw_label, num, rest = m.group(1), m.group(2), (m.group(3) or '').strip()
    if CAPTION_VERB_RE.match(rest):
        return None
    if raw_label.startswith('表') or 'Table' in raw_label:
        kind = 'table'
        base = 'Table'
    else:
        kind = 'figure'
        base = 'Figure'
    return {'kind': kind, 'label': '%s %s' % (base, num), 'raw_label': raw_label, 'number': num,
            'caption_text': rpp_io.norm_ws('%s %s %s' % (raw_label, num, rest)), 'rest': rest}

def equation_info(text):
    t = rpp_io.norm_ws(text)
    if len(t) < 3 or len(t) > 170:
        return None
    words = t.split()
    if len(words) > 26:
        return None
    num = None
    m = EQUATION_NUM_RE.search(t)
    if m:
        num = m.group(1)
        body = t[:m.start()].strip()
    else:
        body = t
    math_n = sum(1 for c in body if c in rpp_io.MATH_CHARS)
    has_eq = '=' in body or '≈' in body or '≤' in body or '≥' in body
    if m and len(words) <= 22 and (math_n >= 1 or has_eq) and body:
        return {'number': num, 'text': body, 'symbols': sorted(set(c for c in body if c in rpp_io.MATH_CHARS))}
    if not m and math_n >= 2 and has_eq and len(words) <= 16 and not body.endswith('.'):
        return {'number': None, 'text': body, 'symbols': sorted(set(c for c in body if c in rpp_io.MATH_CHARS))}
    return None

def match_heading(b, body_size, cfg):
    '''Heuristic heading decision for an unassigned block. Returns dict or None.'''
    t = rpp_io.norm_ws(b.get('text') or '')
    if not t or len(t) > 120 or int(b.get('line_count') or 1) > 3:
        return None
    if caption_info(t):
        return None
    if equation_info(t):
        return None
    num = None
    title = t
    depth = None
    m = NUM_HEAD_RE.match(t)
    if m:
        num = m.group(1).rstrip('.')
        title = m.group(2).strip()
        depth = num.count('.') + 1
    else:
        m2 = ROMAN_HEAD_RE.match(t)
        if m2:
            num = m2.group(1).rstrip('.')
            title = m2.group(2).strip()
            depth = 1
    key = re.sub('[ ]+', ' ', title.strip(' :：.')).lower()
    if key in KNOWN_HEADINGS:
        kind = KNOWN_HEADINGS[key]
        level = depth if depth else 1
        return {'number': num, 'title': title.strip(' :：'), 'kind': kind, 'level': min(4, level),
                'basis': 'known heading title' + (' with numbering' if depth else '')}
    if num and len(t) <= 100 and not t.endswith('.') and len(t.split()) <= 14:
        return {'number': num, 'title': title.strip(' :：'), 'kind': 'section', 'level': min(4, depth or 1),
                'basis': 'numbered heading pattern'}
    sz = b.get('size') or 0
    if sz and sz >= cfg['heading_ratio'] * body_size and not t.endswith(('.', ';')) and len(t.split()) <= 14:
        lvl = 1 if sz >= 1.28 * body_size else 2
        return {'number': None, 'title': t.strip(' :：'), 'kind': 'section', 'level': lvl,
                'basis': 'font size %.2fx body' % (sz / body_size)}
    if b.get('bold') and len(t.split()) <= 10 and len(t) <= 80 and not t.endswith(('.', ';')) and int(b.get('line_count') or 1) <= 2:
        return {'number': None, 'title': t.strip(' :：'), 'kind': 'section', 'level': 3, 'basis': 'bold short line'}
    return None

def markdown_table(rows):
    if not rows:
        return ''
    ncols = max(len(r) for r in rows)
    rr = [list(r) + [''] * (ncols - len(r)) for r in rows]
    esc = lambda c: str(c).replace('|', '/').replace(chr(10), ' ').strip()
    out = ['| ' + ' | '.join(esc(c) for c in rr[0]) + ' |', '| ' + ' | '.join(['---'] * ncols) + ' |']
    for r in rr[1:]:
        out.append('| ' + ' | '.join(esc(c) for c in r) + ' |')
    return chr(10).join(out)

def _line_anchors(ln, tol=6.0):
    runs = [r for r in (ln.get('runs') or []) if r and str(r[2]).strip()]
    anchors = []
    for r in sorted(runs, key=lambda r: float(r[0])):
        x0 = float(r[0])
        if anchors and abs(x0 - anchors[-1]) <= tol:
            continue
        anchors.append(x0)
    return anchors

def _row_cells(ln, anchors):
    cells = [''] * len(anchors)
    for r in sorted(ln.get('runs') or [], key=lambda r: float(r[0])):
        txt = rpp_io.norm_ws(str(r[2]))
        if not txt:
            continue
        idx = min(range(len(anchors)), key=lambda k: abs(anchors[k] - float(r[0])))
        cells[idx] = rpp_io.norm_ws(cells[idx] + ' ' + txt) if cells[idx] else txt
    return cells

def _try_table(seq, i):
    b0, l0 = seq[i]
    if not l0.get('bbox'):
        return None
    a0 = _line_anchors(l0)
    if len(a0) < 2 or len(a0) > 10:
        return None
    runs0 = sorted((float(r[0]), float(r[1])) for r in (l0.get('runs') or []) if str(r[2]).strip())
    if len(runs0) != len(a0):
        return None
    max_gap = max(q[0] - p[1] for p, q in zip(runs0, runs0[1:]))
    sz0 = float(l0.get('size') or 10.0)
    if max_gap < max(10.0, 1.6 * sz0):
        return None
    rows = [_row_cells(l0, a0)]
    consumed = 1
    prev = l0
    j = i + 1
    while j < len(seq):
        bj, lj = seq[j]
        if not lj.get('bbox'):
            break
        szj = float(lj.get('size') or sz0)
        if lj['bbox'][1] - prev['bbox'][3] > max(4.0, 1.9 * szj):
            break
        aj = _line_anchors(lj)
        if len(aj) != len(a0) or any(abs(x - y) > 7.0 for x, y in zip(aj, a0)):
            break
        rows.append(_row_cells(lj, a0))
        consumed += 1
        prev = lj
        j += 1
    if len(rows) < 2:
        return None
    cells = [c for r in rows for c in r if c]
    if len(cells) < 4:
        return None
    if sum(len(c) for c in cells) / float(len(cells)) > 28.0:
        return None
    return rows, len(a0), consumed

def _row_rows(seq):
    '''Merge consecutive same-baseline lines into synthetic row lines (for backends that split table cells into separate lines).'''
    out = []
    i = 0
    while i < len(seq):
        b, ln = seq[i]
        if not ln.get('bbox'):
            out.append(([(b, ln)], ln))
            i += 1
            continue
        sz = float(ln.get('size') or 10.0)
        cy = 0.5 * (ln['bbox'][1] + ln['bbox'][3])
        bundle = [(b, ln)]
        j = i + 1
        while j < len(seq):
            bj, lj = seq[j]
            if not lj.get('bbox'):
                break
            szj = float(lj.get('size') or sz)
            cyj = 0.5 * (lj['bbox'][1] + lj['bbox'][3])
            if abs(cyj - cy) > max(1.5, 0.35 * max(sz, szj)):
                break
            bundle.append((bj, lj))
            j += 1
        if len(bundle) == 1:
            out.append((bundle, ln))
            i = j
            continue
        runs = []
        for _bb, l2 in bundle:
            r2 = [r for r in (l2.get('runs') or []) if r and str(r[2]).strip()]
            if r2:
                runs.extend([float(r[0]), float(r[1]), str(r[2])] for r in r2)
            else:
                runs.append([float(l2['bbox'][0]), float(l2['bbox'][2]), str(l2.get('text', ''))])
        runs.sort(key=lambda r: r[0])
        merged = []
        for r in runs:
            if merged and r[0] - merged[-1][1] < max(0.9 * sz, 6.0):
                merged[-1][1] = max(merged[-1][1], r[1])
                merged[-1][2] = (merged[-1][2].rstrip() + ' ' + r[2].strip()).strip()
            else:
                merged.append([r[0], r[1], r[2].strip()])
        synth = {'bbox': rpp_io.bbox_union([l2.get('bbox') for _bb, l2 in bundle]),
                 'text': ' '.join(str(l2.get('text', '')) for _bb, l2 in bundle),
                 'size': rpp_io.median([float(l2.get('size') or 0) for _bb, l2 in bundle]) or sz,
                 'runs': merged, 'flags': []}
        out.append((bundle, synth))
        i = j
    return out

def _overlaps_frac(a, b):
    if not a or not b or not rpp_io.overlaps(a, b):
        return 0.0
    x = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    return (x * y) / area

def extract_text_tables(layout, cfg):
    '''Detect column-aligned text grids from raw line runs; consume their lines and add table blocks.'''
    blocks = layout['blocks']
    pages = sorted(layout['page_stats'], key=lambda p: p['page'])
    tables = []
    for ps in pages:
        pno = ps['page']
        raw = []
        for b in blocks:
            if b['page'] != pno or b['role'] != 'unassigned':
                continue
            for ln in b.get('lines', []):
                raw.append((b, ln))
        seq = _row_rows(raw)
        backend_boxes = [t.get('bbox') for t in (ps.get('tables_backend') or []) if t.get('bbox')]
        used = {}
        k = 0
        i = 0
        while i < len(seq):
            res = _try_table(seq, i)
            if res is None:
                i += 1
                continue
            rows, ncols, consumed = res
            chunk = seq[i:i + consumed]
            tb_box = rpp_io.bbox_union([s.get('bbox') for _b, s in chunk])
            if tb_box and any(_overlaps_frac(tb_box, bb) >= 0.4 for bb in backend_boxes):
                i += 1
                continue
            orig = [pair for bundle, _s in chunk for pair in bundle]
            k += 1
            src_blocks = []
            for b, _ln in orig:
                if b not in src_blocks:
                    src_blocks.append(b)
            tb = {'id': 'tbl-p%d-%02d' % (pno, k), 'page': pno, 'bbox': tb_box,
                  'rows': rows, 'n_rows': len(rows), 'n_cols': ncols, 'label': None, 'caption': None,
                  'header_rows': 1, 'method': 'text_grid_runs', 'confidence': 'medium', 'source': 'layout',
                  'block_ids': [b['id'] for b in src_blocks], 'lines': [ln for _, ln in orig]}
            for b, ln in orig:
                used.setdefault(b['id'], set()).add(id(ln))
            tables.append(tb)
            i += consumed
        if not used:
            continue
        new_blocks = []
        for b in blocks:
            if b['page'] != pno or b['id'] not in used:
                new_blocks.append(b)
                continue
            keep = [ln for ln in b.get('lines', []) if id(ln) not in used[b['id']]]
            if keep:
                text, jflags = rpp_io.join_lines([l.get('text', '') for l in keep])
                if text.strip():
                    nb = dict(b)
                    nb['lines'] = keep
                    nb['text'] = text
                    nb['bbox'] = rpp_io.bbox_union([l.get('bbox') for l in keep])
                    nb['line_count'] = len(keep)
                    nb['flags'] = sorted(set(jflags))
                    new_blocks.append(nb)
        blocks = new_blocks
        for tb in tables:
            if tb['page'] != pno:
                continue
            src = [b for b in layout['blocks'] if b['id'] in tb['block_ids']]
            order0 = min(b['order'] for b in src) - 0.25 if src else 0
            tb['_order'] = order0
            blocks.append({'id': tb['id'].replace('tbl', 'tab'), 'page': pno, 'order': order0,
                           'bbox': tb['bbox'], 'text': markdown_table(tb['rows']), 'size': None,
                           'bold': False, 'flags': [], 'line_count': 0, 'lines': [], 'hint': '',
                           'role': 'table', 'table_id': tb['id']})
    layout['blocks'] = sorted(blocks, key=lambda b: (float(b.get('order', 0)), b['id']))
    return tables

AFFIL_RE = re.compile(r'(?i)(?:universit|institut|department|laborator|college|school|academy|cent(?:er|re)|faculty|大学|学院|研究所|实验室|研究院|系)')

def _split_terms(text, seps):
    if seps == 'semicolon':
        parts = re.split('[;；|·]', text)
    else:
        parts = re.split('[,;；、]|[ ]+and[ ]+', text)
    return [p.strip() for p in parts if p.strip()]

def merge_backend_tables(layout, cfg):
    '''Convert backend table grids into table records, drop overlapping text blocks, add table blocks.'''
    tables = []
    removed = {}
    removed_chars = 0
    blocks = layout['blocks']
    for ps in layout['page_stats']:
        pno = ps['page']
        for bt in ps.get('tables_backend', []):
            rows = bt.get('rows') or []
            rows = [[rpp_io.norm_ws(str(c)) if c is not None else '' for c in row] for row in rows]
            rows = [r for r in rows if any(c for c in r)]
            if not rows:
                continue
            ncols = max(len(r) for r in rows)
            rows = [r + [''] * (ncols - len(r)) for r in rows]
            bb = bt.get('bbox')
            tb = {'id': 'tbl-p%d-%02d' % (pno, len([t for t in tables if t['page'] == pno]) + 1),
                  'page': pno, 'bbox': bb, 'rows': rows, 'n_rows': len(rows), 'n_cols': ncols, 'label': None,
                  'caption': None, 'header_rows': 1 if len(rows) > 1 else 0,
                  'method': bt.get('method', 'backend'), 'confidence': bt.get('confidence', 'medium'),
                  'source': 'backend', 'block_ids': []}
            src_orders = []
            if bb:
                for b in blocks:
                    if b['page'] != pno or not b.get('bbox') or b.get('role') == 'table':
                        continue
                    if rpp_io.overlaps(b['bbox'], bb):
                        x = max(0.0, min(b['bbox'][2], bb[2]) - max(b['bbox'][0], bb[0]))
                        y = max(0.0, min(b['bbox'][3], bb[3]) - max(b['bbox'][1], bb[1]))
                        area = max(1.0, (b['bbox'][2] - b['bbox'][0]) * (b['bbox'][3] - b['bbox'][1]))
                        if x * y >= 0.5 * area:
                            removed[b['id']] = True
                            tb['block_ids'].append(b['id'])
                            src_orders.append(float(b.get('order', 0)))
                            removed_chars += len(b.get('text', ''))
            if src_orders:
                order0 = min(src_orders) - 0.25
            else:
                page_orders = [float(b.get('order', 0)) for b in blocks if b['page'] == pno]
                order0 = (max(page_orders) + 0.1) if page_orders else 0.0
            tb['_order'] = order0
            tables.append(tb)
            blocks.append({'id': tb['id'].replace('tbl', 'tab'), 'page': pno, 'order': order0, 'bbox': bb,
                           'text': markdown_table(rows), 'size': None, 'bold': False, 'flags': [],
                           'line_count': 0, 'lines': [], 'hint': '', 'role': 'table', 'table_id': tb['id']})
    if removed:
        layout['blocks'] = [b for b in blocks if b['id'] not in removed]
    else:
        layout['blocks'] = blocks
    layout['blocks'] = sorted(layout['blocks'], key=lambda b: (float(b.get('order', 0)), b['id']))
    return tables, removed_chars

def split_reference_text(t):
    marks = list(REF_BRACKET_RE.finditer(t))
    if len(marks) >= 2 and marks[0].start() == 0:
        out = []
        for i, m in enumerate(marks):
            start = m.end()
            end = marks[i + 1].start() if i + 1 < len(marks) else len(t)
            out.append(('[%s]' % m.group(1), t[start:end].strip()))
        return out
    m = REF_BRACKET_RE.match(t)
    if m:
        return [('[%s]' % m.group(1), t[m.end():].strip())]
    return [(None, t)]

def _ref_groups(b):
    lines = [rpp_io.norm_ws(l.get('text') or '') for l in (b.get('lines') or [])]
    lines = [t for t in lines if t]
    groups = []
    cur = None
    for t in lines:
        m = REF_NUM_RE.match(t)
        mp = None if m else REF_PLAIN_RE.match(t)
        starts = bool(m or mp) or (cur is not None and bool(REF_AUTHOR_RE.match(t)))
        if cur is None or starts:
            if cur is not None:
                groups.append(cur)
            cur = {'label': None, 'lines': [], 'raw': [t]}
            if m:
                cur['label'] = '[%s]' % m.group(1)
                cur['lines'].append(t[m.end():].strip())
            elif mp:
                cur['label'] = '%s.' % mp.group(1)
                cur['lines'].append(t[mp.end():].strip())
            else:
                cur['lines'].append(t)
        else:
            cur['raw'].append(t)
            cur['lines'].append(t)
    if cur is not None:
        groups.append(cur)
    return groups

def split_reference_block(b):
    '''Split a reference block into (label, text) entries: line-start markers first, then inline [n].'''
    groups = _ref_groups(b)
    full = rpp_io.norm_ws(b.get('text') or '')
    if len(groups) >= 2:
        out = []
        for g in groups:
            txt, _fl = rpp_io.join_lines(g['lines'])
            if txt:
                out.append((g['label'], txt))
        return out
    if len(groups) == 1 and groups[0]['label'] is not None:
        rawtext = ' '.join(groups[0]['raw'])
        marks = list(REF_BRACKET_RE.finditer(rawtext))
        if not (rawtext.startswith('[') and len(marks) >= 2):
            txt, _fl = rpp_io.join_lines(groups[0]['lines'])
            return [(groups[0]['label'], txt)] if txt else []
    if not full:
        return []
    return split_reference_text(full)

def _ref_fields(txt):
    out = {'authors': None, 'title': None, 'venue': None, 'url': None, 'arxiv': None}
    um = URL_RE.search(txt)
    if um:
        out['url'] = um.group(0).rstrip('.,;')
    am = ARXIV_RE.search(txt)
    if am:
        out['arxiv'] = am.group(1)
    ym = YEAR_RE.search(txt)
    rest = txt
    if ym and ym.start() >= 3:
        authors = txt[:ym.start()].strip().strip(',;').strip()
        if authors and len(authors) <= 200:
            out['authors'] = rpp_io.norm_ws(authors)
        rest = txt[ym.end():].lstrip(' ).,;:')
    if not out['authors']:
        parts = re.split(r'\.\s+', txt, maxsplit=1)
        if len(parts) == 2 and 0 < len(parts[0]) <= 120:
            out['authors'] = rpp_io.norm_ws(parts[0])
            rest = parts[1]
    rest = rest.strip()
    if rest:
        cut = None
        for m in re.finditer(r'\.\s+', rest):
            nxt = rest[m.end():m.end() + 1]
            if (not nxt) or nxt.isupper() or nxt.isdigit():
                cut = m
                break
        if cut is not None and cut.start() >= 8:
            out['title'] = rpp_io.norm_ws(rest[:cut.start()]).strip(' .') or None
            out['venue'] = rpp_io.norm_ws(rest[cut.end():]).strip(' .') or None
        else:
            out['title'] = rpp_io.norm_ws(rest).strip(' .') or None
    if out['venue']:
        v = out['venue']
        dm = DOI_RE.search(txt)
        if dm:
            v = v.replace(dm.group(0), '')
        if out['url']:
            v = v.replace(out['url'], '')
        if out['arxiv']:
            v = v.replace(out['arxiv'], '')
        v = re.sub(r'(?:doi:\s*|arXiv:\s*|arxiv\.org/abs/)', '', v, flags=re.I)
        out['venue'] = rpp_io.norm_ws(v).strip(' .,;') or None
    for k in ('authors', 'title', 'venue'):
        if out[k] and len(out[k]) > 300:
            out[k] = out[k][:297] + '...'
    return out

def parse_references(ref_blocks):
    entries = []
    for b in ref_blocks:
        for label, txt in split_reference_block(b):
            if not txt:
                continue
            ym = YEAR_RE.search(txt)
            dm = DOI_RE.search(txt)
            ent = {'index': len(entries) + 1, 'label': label, 'text': txt,
                   'year': ym.group(0).strip('()') if ym else None,
                   'doi': dm.group(0).rstrip('.,;') if dm else None,
                   'page': b['page'], 'block_id': b['id'], 'bbox': b.get('bbox')}
            ent.update(_ref_fields(txt))
            entries.append(ent)
    return entries

def _md_cell(v):
    return rpp_io.norm_ws(str(v if v is not None else '')).replace('|', '/')

def _md_meta_rows(parsed):
    d = parsed.get('document') or parsed.get('metadata') or {}
    diag = parsed.get('diagnostics') or {}
    rows = []
    if d.get('authors'):
        rows.append(('Authors', ', '.join(str(a) for a in d['authors'])))
    if d.get('affiliations'):
        rows.append(('Affiliations', '; '.join(str(a) for a in d['affiliations'])))
    if d.get('doi'):
        rows.append(('DOI', d['doi']))
    if d.get('year') is not None and str(d.get('year')).strip():
        rows.append(('Year', str(d['year'])))
    if d.get('venue'):
        rows.append(('Venue', d['venue']))
    if d.get('arxiv'):
        rows.append(('arXiv', d['arxiv']))
    npages = diag.get('pages') or len(diag.get('page_sizes') or []) or d.get('page_count')
    if npages:
        rows.append(('Pages', str(npages)))
    counts = []
    for key, lab in (('sections', 'sections'), ('tables', 'tables'), ('figures', 'figures'),
                     ('equations', 'equations'), ('references', 'references'),
                     ('headers_footers', 'running headers/footers removed'),
                     ('footnotes', 'footnotes')):
        n = diag.get(key)
        if n:
            counts.append('%s %s' % (n, lab))
    if counts:
        rows.append(('Structure', ', '.join(counts)))
    return rows

def _md_ref_summary(r):
    parts = []
    for key in ('authors', 'title', 'venue'):
        v = r.get(key)
        if v:
            parts.append(rpp_io.norm_ws(str(v)))
    if r.get('year'):
        parts.append('(%s)' % r['year'])
    if r.get('doi'):
        parts.append('doi:' + str(r['doi']))
    if r.get('arxiv'):
        parts.append('arXiv:' + str(r['arxiv']))
    if r.get('url') and not r.get('doi'):
        parts.append(str(r['url']))
    if parts:
        return '; '.join(parts)
    return rpp_io.norm_ws(str(r.get('text') or ''))[:240]

def _md_structure_index(parsed):
    out = []
    tables = parsed.get('tables') or []
    if tables:
        out.append('### Tables')
        out.append('')
        for t in tables:
            cap = rpp_io.norm_ws(str(t.get('caption') or ''))
            out.append('- `%s` (page %s, %sx%s, %s, confidence %s)%s' % (
                t.get('id'), t.get('page'), t.get('n_rows'), t.get('n_cols'),
                t.get('method') or 'table', t.get('confidence') or 'n/a',
                (' - ' + cap) if cap else ''))
        out.append('')
    figs = parsed.get('figures') or []
    if figs:
        out.append('### Figures')
        out.append('')
        for f in figs:
            cap = rpp_io.norm_ws(str(f.get('caption') or ''))
            out.append('- `%s` (page %s, %s, %s)%s' % (
                f.get('id'), f.get('page'), f.get('label') or 'figure', f.get('source') or 'unknown',
                (' - ' + cap) if cap else ''))
        out.append('')
    eqs = parsed.get('equations') or []
    if eqs:
        out.append('### Equations')
        out.append('')
        for e in eqs:
            txt = rpp_io.norm_ws(str(e.get('text') or e.get('raw') or '')).replace('`', "'")
            out.append('- `%s` (page %s%s): `%s`' % (
                e.get('id'), e.get('page'), (', eq. ' + str(e['number'])) if e.get('number') else '', txt))
        out.append('')
    refs = parsed.get('references') or []
    if refs:
        out.append('### References (parsed)')
        out.append('')
        for r in refs[:200]:
            lab = r.get('label') or ('%s.' % r.get('index'))
            out.append('- %s %s (p.%s)' % (lab, _md_ref_summary(r), r.get('page')))
        if len(refs) > 200:
            out.append('- ... and %d more entries' % (len(refs) - 200))
        out.append('')
    return out

def render_markdown(parsed):
    """Render a parsed document as anchored Markdown for human review."""
    out = []
    d = parsed.get('document') or parsed.get('metadata') or {}
    diag = parsed.get('diagnostics') or {}
    src = parsed.get('source') or {'file': parsed.get('file'), 'backend': diag.get('backend')}
    out.append('# ' + (d.get('title') or 'Untitled document'))
    out.append('')
    out.append('> source: %s | backend: %s | status: %s' % (src.get('file'), src.get('backend'), parsed.get('status')))
    out.append('')
    rows = _md_meta_rows(parsed)
    if rows:
        out.append('| Field | Value |')
        out.append('| --- | --- |')
        for k, v in rows:
            out.append('| %s | %s |' % (k, _md_cell(v)))
        out.append('')
    if d.get('abstract'):
        out.append('## Abstract')
        out.append('')
        out.append(rpp_io.norm_ws(str(d['abstract'])))
        out.append('')
    if d.get('keywords'):
        out.append('Keywords: ' + '; '.join(str(k) for k in d['keywords']))
        out.append('')
    secs = parsed.get('sections') or []
    if secs:
        out.append('## Document outline')
        out.append('')
        for s in secs:
            lvl = min(6, max(1, int(s.get('level') or 1)))
            name = ('%s %s' % (s.get('number') or '', s.get('title') or '')).strip() or str(s.get('id'))
            out.append('%s- %s (p.%s, %s)' % ('  ' * (lvl - 1), name, s.get('page'), s.get('id')))
        out.append('')
    skip_roles = set()
    if d.get('title'):
        skip_roles.add('title')
    if d.get('authors'):
        skip_roles.add('authors')
    if d.get('affiliations'):
        skip_roles.add('affiliation')
    if d.get('abstract'):
        skip_roles.add('abstract')
    if d.get('keywords'):
        skip_roles.add('keywords')
    cur_page = None
    for b in parsed.get('blocks', []):
        role = b.get('role')
        hd = b.get('heading') or {}
        if role in skip_roles:
            continue
        if role == 'heading' and 'abstract' in skip_roles and rpp_io.norm_ws(str(hd.get('title') or '')).lower() == 'abstract':
            continue
        if b.get('page') != cur_page:
            cur_page = b.get('page')
            out.append('---')
            out.append('')
            out.append('<!-- page %s -->' % cur_page)
            out.append('')
        tag = '[%s | %s]' % (b.get('id'), role)
        if role == 'heading':
            lvl = min(4, max(2, int(hd.get('level') or 1) + 1))
            name = ('%s %s' % (hd.get('number') or '', hd.get('title') or b.get('text', ''))).strip()
            if out and out[-1] != '':
                out.append('')
            out.append('#' * lvl + ' ' + name)
            out.append('')
            out.append(tag)
            out.append('')
        elif role == 'table':
            out.append(tag)
            out.append('')
            out.append(b.get('text', ''))
            out.append('')
        elif role == 'equation':
            eq = b.get('equation') or {}
            out.append(tag + ' equation (%s)' % (eq.get('number') or 'unnumbered'))
            out.append('')
            out.append('```')
            out.append(b.get('text', ''))
            out.append('```')
            out.append('')
        else:
            out.append(tag + ' ' + b.get('text', ''))
            out.append('')
    idx = _md_structure_index(parsed)
    if idx:
        out.append('---')
        out.append('')
        out.append('## Extracted structure index')
        out.append('')
        out.extend(idx)
    if parsed.get('uncertainties'):
        out.append('---')
        out.append('')
        out.append('## Uncertainties')
        out.append('')
        for u in parsed['uncertainties']:
            out.append('- [%s] %s' % (u.get('kind'), u.get('detail')))
    return chr(10).join(out) + chr(10)

def build_document(doc, cfg):
    '''Full structure pass: layout, tables, front matter, sections, captions, equations, references.'''
    layout = rpp_layout.layout_document(doc, cfg)
    body_size = float(layout.get('body_size') or 10.0)
    uncertainties = []
    for w in doc.get('warnings') or []:
        uncertainties.append({'kind': 'backend_warning', 'detail': str(w), 'page': None})
    tables = extract_text_tables(layout, cfg)
    btables, removed_chars = merge_backend_tables(layout, cfg)
    tables.extend(btables)
    blocks = sorted(layout['blocks'], key=lambda b: (float(b.get('order', 0)), b['id']))
    page1 = [b for b in blocks if b['page'] == 1 and b['role'] == 'unassigned']
    title_b = None
    title_basis = None
    front_blocks = []
    if page1:
        head = page1[:10]
        sized = [b for b in head if b.get('size')]
        best = max(head, key=lambda b: (float(b.get('size') or 0), -float(b.get('order', 0))))
        sz = best.get('size')
        others = [b.get('size') for b in head if b is not best and b.get('size')]
        if sz and sz >= cfg['title_ratio'] * body_size:
            title_b = best
            title_basis = 'largest font %.2fx body on page 1' % (sz / body_size)
        elif sz and sz >= 1.15 * body_size and others and sz >= max(others) and len(best.get('text', '')) <= 260:
            title_b = best
            title_basis = 'largest page-1 font'
        elif not sized:
            title_b = head[0]
            title_basis = 'first page-1 block (no font sizes available)'
            uncertainties.append({'kind': 'title_basis', 'page': 1,
                                  'detail': 'font sizes unavailable; assumed first page-1 block is the title'})
    title_ids = {title_b['id']} if title_b else set()
    if title_b is not None:
        title_b['role'] = 'title'
        for b in blocks:
            if b['page'] == 1 and b['role'] == 'unassigned' and b['id'] != title_b['id'] and float(b.get('order', 0)) < float(title_b.get('order', 0)):
                b['role'] = 'front'
                front_blocks.append(b['id'])
    sections = []
    sec_by_id = {}
    stack = []
    cur_sec = None
    front = {'authors': [], 'affiliations': [], 'abstract': [], 'keywords': []}
    caption_blocks = []
    equation_blocks = []
    ref_blocks = []
    abstract_mode = False
    keyword_mode = False
    front_open = True
    in_refs = False
    for b in blocks:
        if b['id'] in title_ids:
            continue
        if b.get('role') == 'table':
            if cur_sec is not None:
                b['section_id'] = cur_sec['id']
                cur_sec['blocks'].append(b['id'])
            continue
        if b.get('role') in ('footnote', 'front'):
            continue
        t = rpp_io.norm_ws(b.get('text') or '')
        if not t:
            b['role'] = 'empty'
            continue
        mk = KEYWORDS_RE.match(t)
        if mk and (front_open or abstract_mode or keyword_mode):
            b['role'] = 'keywords'
            front['keywords'].append(b['id'])
            abstract_mode = False
            keyword_mode = True
            continue
        hd = None
        if keyword_mode:
            if b.get('size') and b['size'] >= cfg['heading_ratio'] * body_size and len(t) < 80:
                keyword_mode = False
            elif caption_info(t) or equation_info(t):
                keyword_mode = False
            else:
                b['role'] = 'keywords'
                front['keywords'].append(b['id'])
                continue
        hd = match_heading(b, body_size, cfg)
        if in_refs and hd is not None and hd.get('kind') == 'section':
            if not (b.get('size') and b['size'] >= cfg['heading_ratio'] * body_size):
                hd = None
        if abstract_mode:
            if hd is not None:
                abstract_mode = False
            else:
                b['role'] = 'abstract'
                front['abstract'].append(b['id'])
                continue
        if hd is not None:
            kind = hd['kind']
            front_open = False
            abstract_mode = False
            keyword_mode = False
            if kind == 'abstract':
                ma = ABSTRACT_RE.match(t)
                inline = ma.group(1).strip() if ma else ''
                if inline and len(inline) >= 25:
                    b['role'] = 'abstract'
                    front['abstract'].append(b['id'])
                else:
                    b['role'] = 'heading'
                    b['heading'] = hd
                abstract_mode = True
                continue
            if kind == 'keywords':
                b['role'] = 'heading'
                b['heading'] = hd
                keyword_mode = True
                continue
            b['role'] = 'heading'
            b['heading'] = hd
            sec = {'id': 'sec-%02d' % (len(sections) + 1), 'number': hd.get('number'), 'title': hd.get('title'),
                   'kind': kind, 'level': int(hd['level']), 'basis': hd.get('basis'), 'parent': None,
                   'heading_block': b['id'], 'page': b['page'], 'bbox': b.get('bbox'),
                   'blocks': [], 'children': [], 'text': ''}
            while stack and stack[-1][0] >= sec['level']:
                stack.pop()
            if stack:
                sec['parent'] = stack[-1][1]
                sec_by_id[stack[-1][1]]['children'].append(sec['id'])
            stack.append((sec['level'], sec['id']))
            sections.append(sec)
            sec_by_id[sec['id']] = sec
            cur_sec = sec
            b['section_id'] = sec['id']
            in_refs = kind == 'references'
            continue
        if front_open and cur_sec is None:
            if not front['abstract']:
                ma = ABSTRACT_RE.match(t)
                if ma and len(t) > 40:
                    b['role'] = 'abstract'
                    front['abstract'].append(b['id'])
                    abstract_mode = True
                    continue
                if AFFIL_RE.search(t) and len(t) <= 280:
                    b['role'] = 'affiliation'
                    front['affiliations'].append(b['id'])
                else:
                    b['role'] = 'authors'
                    front['authors'].append(b['id'])
                continue
        if in_refs:
            b['role'] = 'reference'
            ref_blocks.append(b)
            b['section_id'] = cur_sec['id'] if cur_sec else None
            if cur_sec is not None:
                cur_sec['blocks'].append(b['id'])
            continue
        ci = caption_info(t)
        if ci:
            b['role'] = 'caption'
            b['caption'] = ci
            caption_blocks.append(b)
            b['section_id'] = cur_sec['id'] if cur_sec else None
            if cur_sec is not None:
                cur_sec['blocks'].append(b['id'])
            continue
        eq = equation_info(t)
        if eq:
            b['role'] = 'equation'
            b['equation'] = eq
            equation_blocks.append(b)
            b['section_id'] = cur_sec['id'] if cur_sec else None
            if cur_sec is not None:
                cur_sec['blocks'].append(b['id'])
            continue
        b['role'] = 'body'
        b['section_id'] = cur_sec['id'] if cur_sec else None
        if cur_sec is not None:
            cur_sec['blocks'].append(b['id'])
    block_by_id = {b['id']: b for b in blocks}
    images_meta = []
    for ps in layout['page_stats']:
        for im in ps.get('images_backend') or []:
            images_meta.append({'page': ps['page'], 'bbox': im.get('bbox'), 'index': im.get('index')})
    caps_by_kind = {'table': [], 'figure': []}
    for cap in caption_blocks:
        caps_by_kind.setdefault(cap['caption']['kind'], []).append(cap)
        cap['target'] = None
    tables_sorted = sorted(tables, key=lambda x: (x['page'], (x.get('bbox') or [0, 0, 0, 0])[1], x['id']))
    tables_out = []
    for tb in tables_sorted:
        tb.pop('lines', None)
        tb.pop('_order', None)
        tb['block_id'] = tb['id'].replace('tbl', 'tab', 1) if tb['id'].startswith('tbl') else tb['id']
        tmid = rpp_io.median([(tb['bbox'][1] + tb['bbox'][3]) / 2.0]) if tb.get('bbox') else None
        best = None
        for cap in caps_by_kind['table']:
            if cap.get('target') or cap['page'] != tb['page']:
                continue
            cbx = cap.get('bbox')
            if tmid is None or not cbx:
                continue
            dist = abs((cbx[1] + cbx[3]) / 2.0 - tmid)
            if dist <= 240 and (best is None or dist < best[0]):
                best = (dist, cap)
        cb = best[1]['id'] if best else None
        basis = 'nearest caption on same page' if best else None
        tb['caption_block'] = cb
        tb['caption_basis'] = basis
        tb['caption'] = block_by_id[cb]['text'] if cb in block_by_id else None
        if cb is not None:
            block_by_id[cb]['target'] = {'kind': 'table', 'id': tb['id'], 'basis': basis}
        data_rows = tb['rows'][tb.get('header_rows', 1):] or tb['rows']
        num_cols = []
        for ci in range(int(tb.get('n_cols') or 0)):
            vals = [str(r[ci]).strip() for r in data_rows if ci < len(r) and str(r[ci]).strip()]
            if vals and sum(1 for v in vals if re.fullmatch(r'[-+]?[0-9]+(?:[.,][0-9]+)?%?', v)) * 2 >= len(vals):
                num_cols.append(ci)
        tb['numeric_cols'] = num_cols
        tables_out.append(tb)
    figures = []
    used_imgs = set()
    for cap in caps_by_kind.get('figure', []):
        ci = cap['caption']
        cbx = cap.get('bbox') or [0, 0, 0, 0]
        cands = []
        for idx, im in enumerate(images_meta):
            if im['page'] != cap['page'] or idx in used_imgs or not im.get('bbox'):
                continue
            ib = im['bbox']
            dist = abs((ib[1] + ib[3]) / 2.0 - (cbx[1] + cbx[3]) / 2.0) + 0.25 * abs(ib[0] - cbx[0])
            cands.append((dist, idx))
        cands.sort()
        img = None
        basis = 'unmatched'
        if cands and cands[0][0] <= 560:
            img = images_meta[cands[0][1]]
            used_imgs.add(cands[0][1])
            basis = 'nearest image on same page'
        elif len(cands) == 1 and len(caps_by_kind.get('figure', [])) == 1:
            img = images_meta[cands[0][1]]
            used_imgs.add(cands[0][1])
            basis = 'only image on page'
        fid = 'fig-%02d' % (len(figures) + 1)
        figures.append({'id': fid, 'label': ci.get('label'), 'caption': cap['text'], 'caption_block': cap['id'],
                        'page': cap['page'], 'bbox': img.get('bbox') if img else None,
                        'image_index': img.get('index') if img else None,
                        'source': 'caption+image' if img else 'caption_only', 'basis': basis})
        cap['target'] = {'kind': 'figure', 'id': fid, 'basis': basis}
    for sec in sections:
        texts = []
        for bid in sec['blocks']:
            bb = block_by_id.get(bid)
            if bb and bb.get('text'):
                texts.append(bb['text'])
        sec['text'] = chr(10).join(texts)
    ref_entries = parse_references(ref_blocks)
    for r in ref_entries:
        if r.get('block_id') in block_by_id:
            r['section_id'] = block_by_id[r['block_id']].get('section_id')
    authors = []
    if front['authors']:
        for a in _split_terms(', '.join(block_by_id[i]['text'] for i in front['authors']), 'list'):
            c = re.sub('[0-9*\u2020\u2021\u00a7\u00b6\u2217]+$', '', a).strip()
            if c and c not in authors:
                authors.append(c)
    affiliations = []
    if front['affiliations']:
        affiliations = _split_terms('; '.join(block_by_id[i]['text'] for i in front['affiliations']), 'semicolon')
    kw = []
    for i in front['keywords']:
        t = block_by_id[i]['text']
        mk = KEYWORDS_RE.match(t)
        if mk:
            t = mk.group(1)
        parts = _split_terms(t, 'semicolon')
        if len(parts) == 1 and ',' in parts[0]:
            parts = _split_terms(parts[0], 'list')
        for part in parts:
            part = part.strip(' .')
            if part and len(part) <= 80 and part not in kw:
                kw.append(part)
    docmeta = {'title': rpp_io.norm_ws(title_b['text']) if title_b else None,
               'title_block': title_b['id'] if title_b else None, 'title_basis': title_basis,
               'authors': authors[:60], 'affiliations': affiliations[:30],
               'abstract': rpp_io.norm_ws(' '.join(block_by_id[i]['text'] for i in front['abstract'])) or None,
               'keywords': kw[:40], 'page_count': len(layout['page_stats']), 'body_font_size': rpp_io.r4(body_size),
               'author_blocks': list(front['authors']), 'affiliation_blocks': list(front['affiliations']),
               'abstract_blocks': list(front['abstract']), 'keyword_blocks': list(front['keywords']),
               'front_matter': [block_by_id[i]['text'] for i in front_blocks if i in block_by_id],
               'front_blocks': list(front_blocks)}
    doi = None
    year = None
    year_basis = None
    venue = None
    arxiv = None
    meta_blocks = [b for b in blocks if b.get('page') in (1, 2) and b.get('role') not in ('reference', 'footnote', 'table') and (b.get('text') or '').strip()]
    for b in meta_blocks:
        if doi is None:
            md = DOI_RE.search(b['text'])
            if md:
                cand = md.group(0).rstrip('.,;:)]}>')
                if len(cand) >= 8 and cand.split('/', 1)[1]:
                    doi = cand
                    docmeta['doi_block'] = b['id']
        if arxiv is None:
            ma = ARXIV_RE.search(b['text'])
            if ma:
                arxiv = 'arXiv:' + ma.group(1)
                docmeta['arxiv_block'] = b['id']
    year_re = re.compile(r'(?<![0-9])((?:19|20)[0-9]{2})(?![0-9])')
    front_roles = ('front', 'title', 'authors', 'affiliation', 'keywords', 'abstract', 'heading')
    for b in meta_blocks:
        t = b['text']
        mc = re.search(r'(?:©|\(c\)|copyright)[ \t]*((?:19|20)[0-9]{2})', t, re.I)
        if mc:
            year, year_basis = int(mc.group(1)), 'copyright line'
            docmeta['year_block'] = b['id']
            break
        if b.get('role') in front_roles:
            mp = re.search(r'(?i)(?:published(?: online)?|publication date|available online|received|accepted)[^0-9]{0,40}((?:19|20)[0-9]{2})', t)
            if mp:
                year, year_basis = int(mp.group(1)), 'date phrase'
                docmeta['year_block'] = b['id']
                break
    if year is None and arxiv:
        yy = int(arxiv[6:8])
        year, year_basis = (2000 + yy if yy < 90 else 1900 + yy), 'arXiv identifier'
    if year is None:
        for b in meta_blocks:
            if b.get('role') == 'front':
                my = year_re.search(b['text'])
                if my:
                    year, year_basis = int(my.group(1)), 'year in page-1 banner'
                    docmeta['year_block'] = b['id']
                    break
    venue_re = re.compile(r'(?i)(journal of|proceedings of|transactions on|conference on|symposium on|workshop on|advances in|annals of|bulletin of|letters on|letters in|review of|communications in|preprints? in|arxiv)')
    for b in meta_blocks:
        if b.get('role') in ('front', 'title', 'authors', 'affiliation', 'abstract'):
            t = rpp_io.norm_ws(ARXIV_RE.sub(' ', DOI_RE.sub(' ', b['text']))).strip(' ,;|-·')
            t = re.split(r'(?i)\bdoi\b', t)[0].strip(' ,;|-·')
            if 4 <= len(t) <= 140 and venue_re.search(t) and 'keyword' not in t.lower():
                venue = t.rstrip(' .')
                docmeta['venue_block'] = b['id']
                break
    if venue is None and arxiv:
        venue = 'arXiv preprint'
    docmeta['doi'] = doi
    docmeta['year'] = year
    docmeta['year_basis'] = year_basis
    docmeta['venue'] = venue
    docmeta['arxiv'] = arxiv

    total_extracted = int((doc.get('stats') or {}).get('text_chars', 0))
    garbled_blocks = []
    for ps in layout['page_stats']:
        fl = ps.get('flags') or []
        if ps.get('no_text_layer'):
            ocr = ps.get('ocr') or {}
            if ocr.get('attempted'):
                uncertainties.append({'kind': 'no_text_layer', 'page': ps['page'], 'detail': 'page %d has no embedded text layer; OCR was attempted (engine: %s)' % (ps['page'], ocr.get('engine') or 'unknown')})
            else:
                uncertainties.append({'kind': 'no_text_layer', 'page': ps['page'], 'detail': 'page %d has no embedded text layer and OCR was not available; its content was not extracted' % ps['page']})
        if 'ocr_text' in fl:
            uncertainties.append({'kind': 'ocr_text', 'page': ps['page'], 'detail': 'page %d text comes from OCR and may contain recognition errors' % ps['page']})
    for b in blocks:
        if 'garbled' in (b.get('flags') or []):
            garbled_blocks.append(b['id'])
    if int((doc.get('stats') or {}).get('garbled_chars', 0)) > 0:
        uncertainties.append({'kind': 'garbled_font', 'page': None, 'detail': '%d characters failed font/CMap decoding and were replaced by U+FFFD; blocks: %s' % (int(doc['stats']['garbled_chars']), ', '.join(garbled_blocks[:12]))})
    if title_b is None and total_extracted > 0:
        uncertainties.append({'kind': 'title_missing', 'page': 1, 'detail': 'no page-1 block met the title threshold; see block roles and font sizes'})
    if not layout['page_stats']:
        uncertainties.append({'kind': 'no_pages', 'page': None, 'detail': 'the PDF contains no pages; nothing could be extracted'})
    for ps in layout['page_stats']:
        if (not ps.get('no_text_layer')) and ps.get('images') and 0 < int(ps.get('chars') or 0) < 40:
            uncertainties.append({'kind': 'sparse_text_layer', 'page': ps['page'],
                                  'detail': 'page %d has only %d extracted characters plus images; it may be a partially scanned page' % (ps['page'], int(ps.get('chars') or 0))})
    if doc.get('truncated'):
        uncertainties.append({'kind': 'truncated', 'page': None,
                              'detail': 'only the first %d of %s pages were extracted (max_pages limit); later pages were not read' % (len(layout['page_stats']), doc.get('total_pages'))})
    if total_extracted == 0:
        status = 'failed'
    elif uncertainties:
        status = 'partial'
    else:
        status = 'success'
    blocks = sorted(blocks, key=lambda b: (float(b.get('order', 0)), b['id']))
    for b in blocks:
        sc = []
        seen = set()
        for ln in b.get('lines') or []:
            for s in ln.get('scripts') or []:
                k = (s.get('kind'), s.get('text'), tuple(s.get('bbox') or []))
                if k in seen:
                    continue
                seen.add(k)
                sc.append(s)
        if sc:
            b['scripts'] = sc[:40]
    last_by_page = {}
    first_by_page = {}
    for b in blocks:
        if b.get('role') != 'body':
            continue
        p = b['page']
        if p not in first_by_page:
            first_by_page[p] = b
        last_by_page[p] = b
    for p in sorted(last_by_page):
        a = last_by_page[p]
        c = first_by_page.get(p + 1)
        if c is None or a is c:
            continue
        if a.get('section_id') != c.get('section_id'):
            continue
        at = (a.get('text') or '').rstrip()
        ct = (c.get('text') or '').lstrip()
        if not at or not ct:
            continue
        if at[-1] in '.!?:;。！？：；':
            continue
        if not (ct[0].islower() or rpp_io.is_cjk(ct[0])):
            continue
        a['continued_to'] = c['id']
        c['continued_from'] = a['id']
    out_blocks = []
    for idx, b in enumerate(blocks, 1):
        ob = {'id': b['id'], 'page': b['page'], 'order': idx, 'role': b.get('role') or 'body', 'bbox': b.get('bbox'),
              'text': b.get('text', ''), 'size': b.get('size'), 'bold': bool(b.get('bold')), 'flags': list(b.get('flags') or [])}
        if b.get('section_id') is not None:
            ob['section_id'] = b['section_id']
        if b.get('scripts'):
            ob['scripts'] = b['scripts']
        if b.get('continued_to'):
            ob['continued_to'] = b['continued_to']
        if b.get('continued_from'):
            ob['continued_from'] = b['continued_from']
        if ob['role'] == 'heading':
            ob['heading'] = b.get('heading')
        elif ob['role'] == 'caption':
            ob['caption'] = b.get('caption')
            ob['target'] = b.get('target')
        elif ob['role'] == 'equation':
            ob['equation'] = b.get('equation')
        elif ob['role'] == 'table':
            ob['table_id'] = b.get('table_id')
        out_blocks.append(ob)
    caps_out = []
    for cap in sorted(caption_blocks, key=lambda c: (float(c.get('order', 0)), c['id'])):
        ci = cap['caption']
        caps_out.append({'id': 'cap-%02d' % (len(caps_out) + 1), 'block_id': cap['id'], 'page': cap['page'],
                         'bbox': cap.get('bbox'), 'kind': ci.get('kind'), 'label': ci.get('label'),
                         'text': cap['text'], 'target': cap.get('target')})
    eqs_out = []
    for b in sorted(equation_blocks, key=lambda c: (float(c.get('order', 0)), c['id'])):
        eq = b['equation']
        sc = b.get('scripts') or []
        eqs_out.append({'id': 'eq-%02d' % (len(eqs_out) + 1), 'block_id': b['id'], 'page': b['page'], 'bbox': b.get('bbox'),
                        'number': eq.get('number'), 'text': eq.get('text'), 'raw': b['text'],
                        'symbols': eq.get('symbols', []), 'section_id': b.get('section_id'),
                        'superscripts': [s.get('text') for s in sc if s.get('kind') == 'sup'],
                        'subscripts': [s.get('text') for s in sc if s.get('kind') == 'sub']})
    chunks = []
    cur_page = None
    for b in out_blocks:
        if b['page'] != cur_page:
            cur_page = b['page']
            chunks.append('[[page %d]]' % cur_page)
        if b.get('text'):
            chunks.append(b['text'])
    full_text = chr(10).join(chunks)
    diagnostics = {'backend': doc.get('backend'), 'backend_attempts': doc.get('backend_attempts', []),
                   'pdf_version': doc.get('pdf_version'), 'pages': len(layout['page_stats']),
                   'blocks': len(out_blocks), 'text_lines': sum(ps['lines_total'] for ps in layout['page_stats']),
                   'sections': len(sections), 'tables': len(tables_out), 'figures': len(figures),
                   'captions': len(caps_out), 'equations': len(eqs_out), 'references': len(ref_entries),
                   'headers_footers': len(layout['headers_footers']), 'footnotes': len(layout['footnotes']),
                   'extracted_chars': total_extracted,
                   'block_chars': sum(len(b['text']) for b in out_blocks),
                   'excluded_table_chars': removed_chars,
                   'truncated': bool(doc.get('truncated')),
                   'garbled_chars': int((doc.get('stats') or {}).get('garbled_chars', 0)),
                   'body_font_size': rpp_io.r4(body_size),
                   'page_sizes': [[rpp_io.r4(ps['width']), rpp_io.r4(ps['height'])] for ps in layout['page_stats']]}
    return {'schema': rpp_io.SCHEMA_PARSE, 'tool': rpp_io.TOOL, 'file': doc.get('file'),
            'sha256': doc.get('sha256'), 'bytes': doc.get('bytes'), 'status': status,
            'metadata': docmeta, 'sections': sections, 'tables': tables_out, 'figures': figures,
            'equations': eqs_out, 'captions': caps_out, 'references': ref_entries, 'blocks': out_blocks,
            'full_text': full_text, 'headers_footers': layout['headers_footers'], 'footnotes': layout['footnotes'],
            'uncertainties': uncertainties, 'diagnostics': diagnostics,
            'reading_order_basis': layout.get('order_basis', []), 'warnings': list(doc.get('warnings') or [])}
