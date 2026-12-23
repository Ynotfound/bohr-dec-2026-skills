"""Core IO, template/deck parsing and shared helpers for slides-template (Python stdlib only)."""
import json, re, zipfile, hashlib, posixpath
from pathlib import Path
import xml.etree.ElementTree as ET

NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
NS_R = '{%s}' % NS['r']
EMU = 914400.0
PRIV_RE = re.compile(r'(?i)(?<![a-z])[a-z]:\\[\w.]+\\|/mnt/[a-z]/|/h[o]me/|/u[s]ers/|\.l[o]cal/share/|[a-z0-9_+-]+@[\w-]+\.\w+|github_pat_\w+|ghp_\w+|(?<![a-z0-9_])sk-[a-zA-Z0-9_-]{19,}|(?:TOKEN|PASSWORD)\s*=\s*\S')

DEFAULT_THEME = {'major_font': 'Calibri', 'minor_font': 'Calibri', 'colors': {
    'dk1': '1F2933', 'lt1': 'FFFFFF', 'dk2': '3E4C59', 'lt2': 'F5F7FA', 'accent1': '1F4E79',
    'accent2': 'C0504D', 'accent3': '2E75B6', 'accent4': '9BBB59', 'accent5': '8064A2',
    'accent6': '4BACC6', 'hlink': '0563C1', 'folHlink': '954F72', 'bg1': 'FFFFFF', 'tx1': '1F2933'}}
SAFE_FONTS = {'calibri', 'arial', 'aptos', 'aptos display', 'times new roman', 'cambria', 'georgia',
              'segoe ui', 'microsoft yahei', 'simhei', 'simsun', 'noto sans cjk sc', 'source han sans sc',
              'dejavu sans', 'liberation sans', 'tahoma', 'verdana'}
DEFAULT_LADDER = {'title': [40, 36, 32, 28, 24], 'claim': [24, 22, 20, 18, 16],
    'body': [24, 22, 20, 18, 16, 14, 12], 'caption': [14, 12, 10], 'footer': [10],
    'table': [14, 12, 10], 'min_body': 12, 'min_title': 24, 'min_table': 10, 'min_ppi': 120,
    'min_figure_height': 2.0, 'gutter': 0.15, 'line_spacing': 1.18, 'margin': 0.5}


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p):
    return sha_bytes(Path(p).read_bytes())


def emu_to_in(v):
    return round(float(v) / EMU, 4)


def in_to_emu(v):
    return int(round(float(v) * EMU))


def load_json(path, default=None):
    p = Path(path)
    if not p.is_file():
        if default is not None:
            return default
        raise FileNotFoundError('missing json: %s' % p.name)
    return json.loads(p.read_text('utf8'))


def save_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf8', newline='\n')
    return p


def privacy_hits(obj):
    hits = []

    def walk(o):
        if isinstance(o, str):
            m = PRIV_RE.search(o)
            if m:
                hits.append(m.group(0)[:40])
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)
    walk(obj)
    return hits


def _rels_map(z, part):
    d, b = posixpath.split(part)
    rp = posixpath.join(d, '_rels', b + '.rels')
    out = {}
    if rp in z.namelist():
        for el in ET.fromstring(z.read(rp)):
            out[el.get('Id')] = (el.get('Type', '').rsplit('/', 1)[-1], el.get('Target', ''))
    return out


def _resolve(base_part, target):
    if target.startswith('/'):
        return target.lstrip('/')
    return posixpath.normpath(posixpath.join(posixpath.dirname(base_part), target))


def image_dims(data):
    if data[:8] == b'\x89PNG\r\n\x1a\n' and len(data) >= 24:
        return int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return int.from_bytes(data[6:8], 'little'), int.from_bytes(data[8:10], 'little')
    if data[:2] == b'\xff\xd8':
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            m = data[i + 1]
            i += 2
            if m in (0xC0, 0xC1, 0xC2, 0xC3):
                h = int.from_bytes(data[i + 3:i + 5], 'big')
                w = int.from_bytes(data[i + 5:i + 7], 'big')
                return w, h
            if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7 or m == 0x01:
                continue
            seg = int.from_bytes(data[i:i + 2], 'big')
            if seg < 2:
                break
            i += seg
    return 0, 0


def img_ext(data):
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    return 'bin'


def read_theme(z):
    theme = {'major_font': 'Calibri', 'minor_font': 'Calibri', 'colors': dict(DEFAULT_THEME['colors'])}
    cand = [n for n in z.namelist() if n.startswith('ppt/theme/theme') and n.endswith('.xml')]
    if not cand:
        return theme
    try:
        root = ET.fromstring(z.read(sorted(cand)[0]))
    except Exception:
        return theme
    for key, tag in (('major_font', 'majorFont'), ('minor_font', 'minorFont')):
        f = root.find('.//a:fontScheme/a:%s/a:latin' % tag, NS)
        if f is not None and f.get('typeface'):
            theme[key] = f.get('typeface')
    cs = root.find('.//a:clrScheme', NS)
    if cs is not None:
        for ch in cs:
            name = ch.tag.split('}')[-1]
            val = None
            for c in ch:
                val = c.get('val') or c.get('lastClr')
            if val:
                theme['colors'][name] = val.upper()
    for k in ('bg1', 'tx1'):
        theme['colors'].setdefault(k, theme['colors'].get('lt1' if k == 'bg1' else 'dk1', 'FFFFFF'))
    theme['colors']['bg1'] = theme['colors'].get('lt1', theme['colors'].get('bg1', 'FFFFFF'))
    theme['colors']['tx1'] = theme['colors'].get('dk1', theme['colors'].get('tx1', '000000'))
    return theme


def _ph_shapes(sp_tree, slide_part, z):
    out = []
    if sp_tree is None:
        return out
    for sp in sp_tree.findall('p:sp', NS):
        ph = sp.find('p:nvSpPr/p:nvPr/p:ph', NS)
        if ph is None:
            continue
        xfrm = sp.find('p:spPr/a:xfrm', NS)
        geo = None
        if xfrm is not None:
            off, ext = xfrm.find('a:off', NS), xfrm.find('a:ext', NS)
            if off is not None and ext is not None:
                geo = {'x': emu_to_in(off.get('x')), 'y': emu_to_in(off.get('y')),
                       'w': emu_to_in(ext.get('cx')), 'h': emu_to_in(ext.get('cy'))}
        cn = sp.find('p:nvSpPr/p:cNvPr', NS)
        out.append({'type': ph.get('type', 'obj'), 'idx': ph.get('idx', '0'),
                    'name': cn.get('name', '') if cn is not None else '', 'geo': geo})
    return out


def parse_pptx_template(path):
    path = Path(path)
    raw = path.read_bytes()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        pres = ET.fromstring(z.read('ppt/presentation.xml'))
        rels = _rels_map(z, 'ppt/presentation.xml')
        sz = pres.find('p:sldSz', NS)
        size = {'w': emu_to_in(sz.get('cx')), 'h': emu_to_in(sz.get('cy'))} if sz is not None else {'w': 13.333, 'h': 7.5}
        masters = []
        for mid in pres.findall('p:sldMasterIdLst/p:sldMasterId', NS):
            rid = mid.get(NS_R + 'id')
            if rid not in rels:
                continue
            mpart = _resolve('ppt/presentation.xml', rels[rid][1])
            if mpart not in names:
                continue
            mroot = ET.fromstring(z.read(mpart))
            mtree = mroot.find('.//p:cSld/p:spTree', NS)
            mgeo = {(p['type'], p['idx']): p['geo'] for p in _ph_shapes(mtree, mpart, z) if p['geo']}
            layouts = []
            lrels = _rels_map(z, mpart)
            for lrid, (ltyp, ltgt) in sorted(lrels.items(), key=lambda kv: kv[0]):
                if ltyp != 'slideLayout':
                    continue
                lpart = _resolve(mpart, ltgt)
                if lpart not in names:
                    continue
                lroot = ET.fromstring(z.read(lpart))
                c = lroot.find('p:cSld', NS)
                lname = c.get('name', lpart) if c is not None else lpart
                phs = _ph_shapes(lroot.find('.//p:cSld/p:spTree', NS), lpart, z)
                for p in phs:
                    if p['geo'] is None:
                        g = mgeo.get((p['type'], p['idx']))
                        if g is None and p['type'] == 'ctrTitle':
                            g = mgeo.get(('title', '0')) or mgeo.get(('ctrTitle', '0'))
                        if g is None and p['type'] == 'subTitle':
                            g = mgeo.get(('body', '1'))
                        p['geo'] = g
                        p['geo_from_master'] = bool(g)
                layouts.append({'part': lpart, 'name': lname, 'type': lroot.get('type', 'custom'),
                                'placeholders': phs, 'sha256': sha_bytes(z.read(lpart))})
            masters.append({'part': mpart, 'sha256': sha_bytes(z.read(mpart)), 'layouts': layouts})
        theme = read_theme(z)
    layouts_all = [dict(l, master_part=m['part']) for m in masters for l in m['layouts']]
    return {'kind': 'pptx', 'name': path.name, 'source': str(path.name), 'sha256': sha_bytes(raw),
            'size': size, 'theme': theme, 'masters': masters, 'layouts': layouts_all}


def _para_text(p):
    return ''.join(t.text or '' for t in p.findall('.//a:t', NS))


def parse_pptx_deck(path):
    path = Path(path)
    raw = path.read_bytes()
    slides = []
    media = {}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        pres = ET.fromstring(z.read('ppt/presentation.xml'))
        prels = _rels_map(z, 'ppt/presentation.xml')
        for idx, sid in enumerate(pres.findall('p:sldIdLst/p:sldId', NS), 1):
            rid = sid.get(NS_R + 'id')
            if rid not in prels:
                continue
            spart = _resolve('ppt/presentation.xml', prels[rid][1])
            if spart not in names:
                continue
            sroot = ET.fromstring(z.read(spart))
            srels = _rels_map(z, spart)
            layout_part = None
            for t, tgt in srels.values():
                if t == 'slideLayout':
                    layout_part = _resolve(spart, tgt)
                    break
            layout_type = ''
            if layout_part and layout_part in names:
                layout_type = ET.fromstring(z.read(layout_part)).get('type', '')
            title, subtitle, paras, figures, table, notes, claim = '', '', [], [], None, '', ''
            cells, captions = [], []
            spTree = sroot.find('.//p:cSld/p:spTree', NS)
            if spTree is None:
                spTree = sroot
            for sp in spTree.findall('p:sp', NS):
                ph = sp.find('p:nvSpPr/p:nvPr/p:ph', NS)
                tx = sp.find('p:txBody', NS)
                if tx is None:
                    continue
                ps = [_para_text(p).strip() for p in tx.findall('a:p', NS)]
                ps = [x for x in ps if x]
                if not ps:
                    continue
                cn = sp.find('p:nvSpPr/p:cNvPr', NS)
                nm = cn.get('name', '') if cn is not None else ''
                if nm == 'Claim':
                    if not claim:
                        claim = ' '.join(ps)
                    continue
                if nm == 'Figure Caption':
                    captions.append(' '.join(ps))
                    continue
                if nm in ('Footer', 'Slide Number', 'Claim Rule'):
                    continue
                if nm == 'Table Cell':
                    xf = sp.find('p:spPr/a:xfrm', NS)
                    cx, cy = 0.0, 0.0
                    if xf is not None and xf.find('a:off', NS) is not None and xf.find('a:ext', NS) is not None:
                        cx = emu_to_in(xf.find('a:off', NS).get('x'))
                        cy = emu_to_in(xf.find('a:off', NS).get('y'))
                    cells.append((round(cy, 2), round(cx, 2), ' '.join(ps)))
                    continue
                ptype = ph.get('type', 'obj') if ph is not None else 'text'
                if ptype in ('title', 'ctrTitle') and not title:
                    title = ' '.join(ps)
                elif ptype == 'subTitle' and not subtitle:
                    subtitle = ' '.join(ps)
                else:
                    paras.extend(ps)
            if cells and table is None:
                rows_by_y = {}
                for cy, cx, txt in sorted(cells):
                    rows_by_y.setdefault(cy, []).append(txt)
                grid = [rows_by_y[k] for k in sorted(rows_by_y)]
                if grid:
                    table = {'headers': grid[0], 'rows': grid[1:]}
            for g in spTree.findall('p:graphicFrame', NS):
                tbl = g.find('.//a:tbl', NS)
                if tbl is not None and table is None:
                    rows = [[_para_text(tc).strip() for tc in tr.findall('a:tc', NS)] for tr in tbl.findall('a:tr', NS)]
                    if rows:
                        table = {'headers': rows[0], 'rows': rows[1:]}
            for pic in spTree.findall('p:pic', NS):
                blip = pic.find('.//a:blip', NS)
                rid2 = blip.get(NS_R + 'embed') if blip is not None else None
                if not rid2 or rid2 not in srels:
                    continue
                mpart = _resolve(spart, srels[rid2][1])
                if mpart not in names:
                    continue
                data = z.read(mpart)
                media[mpart] = data
                w, h = image_dims(data)
                figures.append({'media_part': mpart, 'bytes': len(data), 'px_w': w, 'px_h': h, 'sha256': sha_bytes(data)})
            if captions and len(captions) >= len(figures):
                for i, fg in enumerate(figures):
                    cap = captions[i]
                    m = re.match(r'^(Fig\.?\s*\d+)\s*\u00b7\s*(.*)$', cap)
                    if m:
                        fg['label'] = m.group(1).strip()
                        rest = m.group(2).strip()
                    else:
                        rest = cap
                    m2 = re.match(r'^(.*?)\s*\(([^()]*[#.][^()]*)\)\s*$', rest)
                    if m2:
                        fg['caption'] = m2.group(1).strip()
                        fg['source'] = m2.group(2).strip()
                    else:
                        fg['caption'] = rest
            for t, tgt in srels.values():
                if t == 'notesSlide':
                    npart = _resolve(spart, tgt)
                    if npart in names:
                        nr = ET.fromstring(z.read(npart))
                        caps = []
                        for sp in nr.findall('.//p:cSld/p:spTree/p:sp', NS):
                            ph = sp.find('p:nvSpPr/p:nvPr/p:ph', NS)
                            if ph is not None and ph.get('type') == 'body':
                                caps = [_para_text(p) for p in sp.findall('.//a:p', NS)]
                        notes = '\n'.join(x for x in caps if x.strip()).strip()
            role = guess_role(layout_type, bool(figures), table is not None)
            slides.append({'source_index': idx, 'role': role, 'title': title, 'subtitle': subtitle,
                           'claim': claim or None, 'bullets': paras, 'figures': figures, 'table': table, 'notes': notes})
    if slides:
        if slides[0]['role'] == 'title' and not slides[0]['bullets']:
            slides[0]['role'] = 'title'
        if slides[-1]['role'] == 'title' and len(slides) > 1:
            slides[-1]['role'] = 'closing'
    return {'kind': 'pptx_deck', 'name': path.name, 'sha256': sha_bytes(raw), 'slides': slides, 'media': media}


def guess_role(ltype, has_fig, has_table):
    lt = (ltype or '').lower()
    if lt in ('title', 'ctrtitle'):
        return 'title'
    if lt in ('sechead', 'section'):
        return 'section'
    if lt in ('twotxtwoobj', 'twoobj', 'twoobjtx', 'twotx'):
        return 'two-col'
    if has_fig:
        return 'figure'
    if has_table:
        return 'table'
    return 'content'


def parse_paper_text(text, name='paper'):
    sections = []
    cur = None
    for line in text.splitlines():
        m = re.match(r'^(#{1,6})\s+(.*)$', line)
        if m:
            cur = {'id': 'sec-%d' % (len(sections) + 1), 'title': m.group(2).strip(), 'level': len(m.group(1)), 'lines': []}
            sections.append(cur)
        elif cur is not None:
            cur['lines'].append(line)
        else:
            cur = {'id': 'sec-%d' % (len(sections) + 1), 'title': '', 'level': 0, 'lines': [line]}
            sections.append(cur)
    for s in sections:
        s['text'] = re.sub(r'\s+', ' ', ' '.join(s.pop('lines'))).strip()
    return {'name': name, 'text': text, 'flat': re.sub(r'\s+', ' ', text), 'sha256': sha_bytes(text.encode('utf8')),
            'sections': sections}


def builtin_layouts(size, m=0.5):
    w, h = size['w'], size['h']
    top, foot_y = 0.35, h - 0.42
    return [
        {'name': 'Title Slide', 'type': 'title', 'placeholders': [
            {'type': 'ctrTitle', 'idx': '0', 'x': m + 0.5, 'y': 1.7, 'w': w - 2 * m - 1.0, 'h': 1.6},
            {'type': 'subTitle', 'idx': '0', 'x': m + 0.5, 'y': 3.5, 'w': w - 2 * m - 1.0, 'h': 0.9},
            {'type': 'ftr', 'idx': '0', 'x': m, 'y': foot_y, 'w': w * 0.6, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': w - m - 1.0, 'y': foot_y, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Section Header', 'type': 'section', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': m + 0.5, 'y': 2.3, 'w': w - 2 * m - 1.0, 'h': 1.2}]},
        {'name': 'Title and Content', 'type': 'content', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': m, 'y': top, 'w': w - 2 * m, 'h': 0.95},
            {'type': 'body', 'idx': '1', 'x': m, 'y': 1.45, 'w': w - 2 * m, 'h': h - 2.1},
            {'type': 'ftr', 'idx': '0', 'x': m, 'y': foot_y, 'w': w * 0.6, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': w - m - 1.0, 'y': foot_y, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Two Content', 'type': 'two-col', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': m, 'y': top, 'w': w - 2 * m, 'h': 0.95},
            {'type': 'body', 'idx': '1', 'x': m, 'y': 1.45, 'w': (w - 2 * m - 0.4) / 2, 'h': h - 2.1},
            {'type': 'body', 'idx': '2', 'x': m + (w - 2 * m - 0.4) / 2 + 0.4, 'y': 1.45, 'w': (w - 2 * m - 0.4) / 2, 'h': h - 2.1},
            {'type': 'ftr', 'idx': '0', 'x': m, 'y': foot_y, 'w': w * 0.6, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': w - m - 1.0, 'y': foot_y, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Title and Picture', 'type': 'figure', 'placeholders': [
            {'type': 'title', 'idx': '0', 'x': m, 'y': top, 'w': w - 2 * m, 'h': 0.95},
            {'type': 'pic', 'idx': '1', 'x': m, 'y': 1.45, 'w': w - 2 * m, 'h': h - 2.1},
            {'type': 'ftr', 'idx': '0', 'x': m, 'y': foot_y, 'w': w * 0.6, 'h': 0.3},
            {'type': 'sldNum', 'idx': '0', 'x': w - m - 1.0, 'y': foot_y, 'w': 1.0, 'h': 0.3}]},
        {'name': 'Closing', 'type': 'closing', 'placeholders': [
            {'type': 'ctrTitle', 'idx': '0', 'x': m + 0.5, 'y': 2.4, 'w': w - 2 * m - 1.0, 'h': 1.3}]}]


def normalize_template(spec, name='template'):
    size = spec.get('slide_size') or spec.get('size') or {'w': 13.333, 'h': 7.5}
    size = {'w': float(size.get('w', 13.333)), 'h': float(size.get('h', 7.5))}
    th = {'major_font': DEFAULT_THEME['major_font'], 'minor_font': DEFAULT_THEME['minor_font'],
          'colors': dict(DEFAULT_THEME['colors'])}
    ts = spec.get('theme') or {}
    th['major_font'] = ts.get('major_font') or ts.get('major') or th['major_font']
    th['minor_font'] = ts.get('minor_font') or ts.get('minor') or th['minor_font']
    for k, v in (ts.get('colors') or {}).items():
        th['colors'][k] = str(v).lstrip('#').upper()
    th['colors']['bg1'] = th['colors'].get('bg1') or th['colors'].get('lt1', 'FFFFFF')
    th['colors']['tx1'] = th['colors'].get('tx1') or th['colors'].get('dk1', '1F2933')
    ladder = dict(DEFAULT_LADDER)
    ladder.update(spec.get('ladder') or {})
    raw_layouts = spec.get('layouts') or builtin_layouts(size, ladder.get('margin', 0.5))
    layouts = []
    for i, l in enumerate(raw_layouts, 1):
        phs = []
        for p in l.get('placeholders', []):
            geo = {'x': round(float(p.get('x', 0)), 4), 'y': round(float(p.get('y', 0)), 4),
                   'w': round(float(p.get('w', 1)), 4), 'h': round(float(p.get('h', 0.5)), 4)}
            phs.append({'type': p.get('type', 'obj'), 'idx': str(p.get('idx', '0')), 'name': p.get('name', ''),
                        'geo': geo, 'x': geo['x'], 'y': geo['y'], 'w': geo['w'], 'h': geo['h']})
        layouts.append({'part': 'ppt/slideLayouts/slideLayout%d.xml' % i, 'name': l.get('name', 'Layout %d' % i),
                        'type': l.get('type', 'custom'), 'placeholders': phs,
                        'master_part': 'ppt/slideMasters/slideMaster1.xml'})
    return {'kind': 'json', 'name': spec.get('name') or name, 'source': str(name), 'size': size,
            'theme': th, 'layouts': layouts, 'ladder': ladder, 'constraints': spec.get('constraints') or {}}


def attach_ladder(template, spec=None):
    ladder = dict(DEFAULT_LADDER)
    if spec:
        ladder.update(spec.get('ladder') or {})
    template['ladder'] = ladder
    template.setdefault('constraints', {})
    return template


def load_template(path, spec=None):
    path = Path(path)
    if path.suffix.lower() == '.pptx':
        return attach_ladder(parse_pptx_template(path), spec)
    if path.suffix.lower() == '.json':
        return normalize_template(load_json(path), path.name)
    raise ValueError('unsupported template type: %s' % path.suffix)


def choose_layout(template, role):
    best, best_score = None, -1e9
    for i, l in enumerate(template['layouts']):
        phs = [p['type'] for p in l['placeholders']]
        titles = [t for t in phs if t in ('title', 'ctrTitle')]
        bodies = [t for t in phs if t in ('body', 'obj')]
        pics = [t for t in phs if t == 'pic']
        ltyp = (l.get('type') or '').lower()
        other = [t for t in phs if t not in ('title', 'ctrTitle', 'body', 'obj', 'pic', 'ftr', 'sldNum', 'dt', 'hdr', 'subTitle')]
        score = 0.0
        if role == 'title':
            score = 6 if 'ctrTitle' in titles else (2 if ltyp == 'title' else 0)
            score += 1 if 'subTitle' in phs else 0
            if ltyp.startswith('sec'):
                score -= 2
        elif role == 'closing':
            score = 5 if 'ctrTitle' in titles else (3 if (titles and not bodies and not pics) else 0)
            if ltyp in ('titleonly', 'blank'):
                score += 1
            if len(phs) == 1:
                score += 1
            if 'subTitle' in phs:
                score -= 1
        elif role == 'section':
            score = 5 if (titles and not bodies and not pics) else 0
            if ltyp in ('sechead', 'section'):
                score += 3
            if 'ctrTitle' in titles:
                score -= 2
            if bodies:
                score += 1
        elif role in ('content', 'table', 'summary', 'outline'):
            score = 5 if (titles and len(bodies) == 1 and not pics) else (2 if (titles and bodies) else 0)
            if ltyp in ('obj', 'tx', 'twoobj'):
                score += 1
            if pics:
                score -= 2
        elif role == 'figure':
            score = 6 if (titles and pics) else (4 if (titles and len(bodies) == 1) else (1 if titles else 0))
            if ltyp == 'pictx':
                score += 1
        elif role == 'two-col':
            score = 6 if (titles and len(bodies) >= 2) else (2 if (titles and bodies) else 0)
        score -= 0.01 * i + 0.5 * len(other)
        if score > best_score:
            best_score, best = score, l
    if best is None:
        best = template['layouts'][0] if template.get('layouts') else None
    return best, round(best_score, 2), best_score <= 0


def layout_ph(layout, types):
    if layout is None:
        return None
    if isinstance(types, str):
        types = (types,)
    for p in layout['placeholders']:
        if p['type'] in types and p.get('geo'):
            return p
    return None


from st_fit import normalize_hex  # re-exported for writer modules
