"""se_pptx.py - deterministic stdlib OOXML deck reader/editor for the slides-edit skill.

Only the Python 3.10+ standard library is used. Unmodified package parts are
copied byte-for-byte; output zip metadata is fixed so repeated runs are
byte-identical. No slide images or fonts are fabricated.
"""
import copy
import hashlib
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
XML = 'http://www.w3.org/XML/1998/namespace'
CHART_NS = 'http://schemas.openxmlformats.org/drawingml/2006/chart'

for _p, _u in (('a', A), ('p', P), ('r', R)):
    ET.register_namespace(_p, _u)

SLIDE_CT = 'application/vnd.openxmlformats-officedocument.presentationml.slide+xml'
NOTES_CT = 'application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml'
NOTES_MASTER_CT = 'application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml'
FIXED_DT = (2026, 1, 1, 0, 0, 0)
FIXED_TS = '2026-01-01T00:00:00Z'
SLDNUM_GUID = '{B4E2A6A0-0000-4000-8000-000000000001}'
TITLE_TYPES = ('title', 'ctrTitle')
BODY_TYPES = ('body', 'subTitle', 'obj')
TPL_PREFIXES = ('ppt/theme/', 'ppt/slideMasters/', 'ppt/slideLayouts/')


def q(ns, tag):
    return '{' + ns + '}' + tag


def P_(tag):
    return q(P, tag)


def A_(tag):
    return q(A, tag)


def R_(tag):
    return q(R, tag)


def sha(data):
    if isinstance(data, str):
        data = data.encode('utf8')
    return hashlib.sha256(data).hexdigest()


def xesc(text):
    return escape(str(text), {'"': '&quot;'})


def _xml_out(root, orig=None, default_ns=None, decl=True):
    if default_ns is not None:
        ET.register_namespace('', default_ns)
    body = ET.tostring(root, encoding='unicode')
    if orig:
        if isinstance(orig, bytes):
            orig = orig.decode('utf8', 'replace')
        m = re.match(r'\s*(?:<\?xml[^>]*\?>\s*)?(<[^>]+>)', orig)
        n = re.match(r'<[^>]+>', body)
        if m and n:
            have = n.group(0)
            add = []
            for pm, uri in re.findall(r'xmlns(?::([A-Za-z0-9]+))?="([^"]+)"', m.group(1)):
                key = ('xmlns:' + pm + '=') if pm else 'xmlns='
                if key + '"' not in have and key not in have:
                    add.append(key + '"' + uri + '"')
            if add:
                newtag = have[:-1] + ' ' + ' '.join(add) + '>'
                body = body.replace(have, newtag, 1)
    if decl:
        body = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body
    return body.encode('utf8')


class Deck:
    def __init__(self, parts=None, order=None):
        self.parts = dict(parts or {})
        self.order = list(order if order is not None else self.parts.keys())

    @classmethod
    def from_bytes(cls, data):
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        return cls({n: z.read(n) for n in names}, names)

    @classmethod
    def from_file(cls, path):
        with open(path, 'rb') as fh:
            return cls.from_bytes(fh.read())

    def copy(self):
        return Deck(dict(self.parts), list(self.order))

    def put(self, name, data):
        if isinstance(data, str):
            data = data.encode('utf8')
        if name not in self.parts:
            self.order.append(name)
        self.parts[name] = data

    def drop(self, name):
        self.parts.pop(name, None)
        if name in self.order:
            self.order.remove(name)

    def to_bytes(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            names = [n for n in self.order if n in self.parts]
            names += [n for n in sorted(set(self.parts) - set(self.order))]
            for n in names:
                zi = zipfile.ZipInfo(n, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o600 << 16
                zi.create_system = 3
                z.writestr(zi, self.parts[n])
        return buf.getvalue()

    def write(self, path):
        data = self.to_bytes()
        with open(path, 'wb') as fh:
            fh.write(data)
        return data


def rels_path(part):
    if not part:
        return '_rels/.rels'
    d, b = posixpath.split(part)
    return posixpath.join(d, '_rels', b + '.rels') if d else posixpath.join('_rels', b + '.rels')


def read_rels(deck, part):
    rp = rels_path(part)
    out = {}
    if rp not in deck.parts:
        return out
    root = ET.fromstring(deck.parts[rp])
    for el in root:
        if el.tag != q(REL, 'Relationship'):
            continue
        out[el.get('Id') or ''] = {'type': el.get('Type') or '', 'target': el.get('Target') or '', 'mode': el.get('TargetMode') or ''}
    return out


def write_rels(deck, part, rels):
    root = ET.Element(q(REL, 'Relationships'))
    for rid in rels:
        r = ET.SubElement(root, q(REL, 'Relationship'))
        r.set('Id', rid)
        r.set('Type', rels[rid]['type'])
        r.set('Target', rels[rid]['target'])
        if rels[rid].get('mode'):
            r.set('TargetMode', rels[rid]['mode'])
    deck.put(rels_path(part), _xml_out(root, default_ns=REL))


def resolve_target(part, rel):
    if not rel or rel.get('mode') == 'External':
        return None
    t = (rel.get('target') or '').replace('\\', '/')
    if t.startswith('/'):
        return posixpath.normpath(t.lstrip('/'))
    d = posixpath.dirname(part)
    out = posixpath.normpath(posixpath.join(d, t)) if d else posixpath.normpath(t)
    return out.lstrip('/')


def relative_target(from_part, to_part):
    d = posixpath.dirname(from_part)
    return posixpath.relpath(to_part, d) if d else to_part


def add_rel(deck, part, rtype, target, mode=None):
    rels = read_rels(deck, part)
    ids = []
    for k in rels:
        m = re.fullmatch(r'rId(\d+)', k)
        if m:
            ids.append(int(m.group(1)))
    rid = 'rId%d' % ((max(ids) if ids else 0) + 1)
    rels[rid] = {'type': rtype, 'target': target, 'mode': mode or ''}
    write_rels(deck, part, rels)
    return rid


def find_rel(deck, part, suffix):
    for rid, rel in read_rels(deck, part).items():
        if rel['type'].endswith(suffix):
            return rid, rel, resolve_target(part, rel)
    return None, None, None


def ct_ensure(deck, partname, ctype):
    if '[Content_Types].xml' not in deck.parts:
        return
    root = ET.fromstring(deck.parts['[Content_Types].xml'])
    pn = '/' + partname.lstrip('/')
    for el in root.findall(q(CT, 'Override')):
        if el.get('PartName') == pn:
            if el.get('ContentType') != ctype:
                el.set('ContentType', ctype)
                deck.put('[Content_Types].xml', _xml_out(root, default_ns=CT))
            return
    el = ET.SubElement(root, q(CT, 'Override'))
    el.set('PartName', pn)
    el.set('ContentType', ctype)
    deck.put('[Content_Types].xml', _xml_out(root, default_ns=CT))


def ct_ensure_default(deck, ext, ctype):
    if '[Content_Types].xml' not in deck.parts:
        return
    root = ET.fromstring(deck.parts['[Content_Types].xml'])
    for el in root.findall(q(CT, 'Default')):
        if (el.get('Extension') or '').lower() == ext.lower():
            return
    el = ET.Element(q(CT, 'Default'))
    el.set('Extension', ext)
    el.set('ContentType', ctype)
    root.insert(0, el)
    deck.put('[Content_Types].xml', _xml_out(root, default_ns=CT))


def ct_remove_override(deck, partname):
    if '[Content_Types].xml' not in deck.parts:
        return
    root = ET.fromstring(deck.parts['[Content_Types].xml'])
    pn = '/' + partname.lstrip('/')
    changed = False
    for el in list(root.findall(q(CT, 'Override'))):
        if el.get('PartName') == pn:
            root.remove(el)
            changed = True
    if changed:
        deck.put('[Content_Types].xml', _xml_out(root, default_ns=CT))


def pres_root(deck):
    root = ET.fromstring(deck.parts['ppt/presentation.xml'])
    rels = read_rels(deck, 'ppt/presentation.xml')
    entries = []
    lst = root.find(P_('sldIdLst'))
    if lst is not None:
        for i, el in enumerate(lst.findall(P_('sldId'))):
            rid = el.get(R_('id'))
            rel = rels.get(rid) or {}
            tgt = resolve_target('ppt/presentation.xml', rel) if rel else None
            if tgt:
                entries.append({'index': i + 1, 'sldId': el.get('id'), 'rId': rid, 'part': tgt})
    return root, entries


def pres_entries(deck):
    return pres_root(deck)[1]


def slide_size(deck):
    root = ET.fromstring(deck.parts['ppt/presentation.xml'])
    sz = root.find(P_('sldSz'))
    if sz is None:
        return {'cx': 12192000, 'cy': 6858000}
    return {'cx': int(sz.get('cx') or 12192000), 'cy': int(sz.get('cy') or 6858000)}


def _ph(sp):
    ph = sp.find('.//' + P_('ph'))
    if ph is None:
        return None, None
    return (ph.get('type') or 'obj'), ph.get('idx')


def _text(el):
    return ''.join(t.text or '' for t in el.iter(A_('t')))


def _paras(tx):
    if tx is None:
        return []
    return [_text(p) for p in tx.findall(A_('p'))]


def _xfrm(el):
    xf = el.find('.//' + A_('xfrm'))
    if xf is None:
        return None
    off = xf.find(A_('off'))
    ext = xf.find(A_('ext'))
    if off is None or ext is None:
        return None
    return {'x': int(off.get('x') or 0), 'y': int(off.get('y') or 0), 'cx': int(ext.get('cx') or 0), 'cy': int(ext.get('cy') or 0)}


def _run_props(tx):
    fonts, sizes, colors = set(), set(), set()
    if tx is None:
        return fonts, sizes, colors
    for tag in ('rPr', 'defRPr', 'endParaRPr'):
        for rp in tx.iter(A_(tag)):
            if rp.get('sz'):
                sizes.add(int(rp.get('sz')))
            for lt in rp.findall(A_('latin')) + rp.findall(A_('ea')) + rp.findall(A_('cs')):
                if lt.get('typeface'):
                    fonts.add(lt.get('typeface'))
            for sf in rp.findall(A_('solidFill')):
                for c in list(sf):
                    if c.tag in (A_('srgbClr'), A_('schemeClr'), A_('sysClr')) and c.get('val'):
                        colors.add(c.get('val'))
    return fonts, sizes, colors


def parse_slide(deck, part):
    raw = deck.parts.get(part, b'')
    out = {'part': part, 'placeholders': [], 'pictures': [], 'charts': [], 'shapes': [], 'has_sldnum': False, 'raw_sha': sha(raw)}
    rels = read_rels(deck, part)
    root = None
    if raw:
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return out, rels, None
    if root is None:
        return out, rels, root
    spTree = root.find(P_('cSld') + '/' + P_('spTree'))
    if spTree is None:
        return out, rels, root
    for el in list(spTree):
        if el.tag == P_('sp'):
            ph_type, ph_idx = _ph(el)
            tx = el.find(P_('txBody'))
            paras = _paras(tx)
            fonts, sizes, colors = _run_props(tx)
            cnv = el.find('.//' + P_('cNvPr'))
            shape = {'kind': 'sp',
                     'id': cnv.get('id') if cnv is not None else None,
                     'name': (cnv.get('name') or '') if cnv is not None else '',
                     'ph': ph_type, 'ph_idx': ph_idx, 'paras': paras, 'xfrm': _xfrm(el),
                     'fonts': sorted(fonts), 'sizes': sorted(sizes), 'colors': sorted(colors),
                     'sldnum': any(f.get('type') == 'slidenum' for f in el.iter(A_('fld')))}
            out['shapes'].append(shape)
            if ph_type is not None:
                out['placeholders'].append(shape)
            if ph_type == 'sldNum' or shape['sldnum']:
                out['has_sldnum'] = True
        elif el.tag == P_('pic'):
            blip = el.find('.//' + A_('blip'))
            rid = blip.get(R_('embed')) if blip is not None else None
            rel = rels.get(rid) if rid else None
            tgt = resolve_target(part, rel) if rel else None
            sr = el.find('.//' + A_('srcRect'))
            crop = {k: int(sr.get(k) or 0) for k in ('l', 't', 'r', 'b')} if sr is not None else {'l': 0, 't': 0, 'r': 0, 'b': 0}
            cnv = el.find('.//' + P_('cNvPr'))
            pic = {'kind': 'pic', 'id': cnv.get('id') if cnv is not None else None,
                   'name': (cnv.get('name') or '') if cnv is not None else '',
                   'rid': rid, 'target': tgt, 'crop': crop, 'xfrm': _xfrm(el),
                   'sha': sha(deck.parts[tgt]) if tgt and tgt in deck.parts else None}
            out['pictures'].append(pic)
            out['shapes'].append(pic)
        elif el.tag == P_('graphicFrame'):
            cnv = el.find('.//' + P_('cNvPr'))
            name = (cnv.get('name') or '') if cnv is not None else ''
            chart_el = el.find('.//' + '{%s}chart' % CHART_NS)
            if chart_el is not None:
                rid = chart_el.get(R_('id'))
                rel = rels.get(rid) if rid else None
                tgt = resolve_target(part, rel) if rel else None
                ch = {'kind': 'chart', 'id': cnv.get('id') if cnv is not None else None,
                      'name': name, 'rid': rid, 'target': tgt, 'xfrm': _xfrm(el)}
                out['charts'].append(ch)
                out['shapes'].append(ch)
            else:
                out['shapes'].append({'kind': 'graphicFrame',
                                      'id': cnv.get('id') if cnv is not None else None,
                                      'name': name, 'xfrm': _xfrm(el)})
    return out, rels, root


def slide_content(slide):
    title = ''
    body = []
    for sh in slide['placeholders']:
        if sh['ph'] in TITLE_TYPES and sh['paras']:
            txt = ' '.join(p for p in sh['paras'] if p.strip())
            if txt and not title:
                title = txt
        elif sh['ph'] in BODY_TYPES:
            body.extend([p for p in sh['paras'] if p.strip()])
    return title, body


def slide_notes(deck, part):
    rid, rel, tgt = find_rel(deck, part, '/notesSlide')
    if not tgt or tgt not in deck.parts:
        return '', None
    root = ET.fromstring(deck.parts[tgt])
    texts = []
    for sp in root.iter(P_('sp')):
        t, _i = _ph(sp)
        if t == 'body':
            texts = _paras(sp.find(P_('txBody')))
            break
    if not texts:
        for sp in root.iter(P_('sp')):
            tx = sp.find(P_('txBody'))
            if tx is not None:
                ps = [p for p in _paras(tx) if p.strip()]
                if ps:
                    texts = ps
                    break
    return '\n'.join(texts).strip(), tgt


def layout_of_slide(deck, slide_part):
    return find_rel(deck, slide_part, '/slideLayout')[2]


def master_of_layout(deck, layout_part):
    if not layout_part:
        return None
    return find_rel(deck, layout_part, '/slideMaster')[2]


def theme_of_master(deck, master_part):
    if not master_part:
        return None
    return find_rel(deck, master_part, '/theme')[2]


def parse_layout(deck, layout_part):
    info = {'part': layout_part, 'name': '', 'type': '', 'placeholders': [], 'static': {}, 'has_sldnum': False,
            'sha': sha(deck.parts.get(layout_part, b''))}
    if not layout_part or layout_part not in deck.parts:
        return info
    root = ET.fromstring(deck.parts[layout_part])
    cs = root.find(P_('cSld'))
    if cs is not None:
        info['name'] = cs.get('name') or ''
    info['type'] = root.get('type') or ''
    spTree = cs.find(P_('spTree')) if cs is not None else None
    if spTree is None:
        return info
    for sp in spTree.findall(P_('sp')):
        t, idx = _ph(sp)
        if t is None:
            continue
        tx = sp.find(P_('txBody'))
        fonts, sizes, colors = _run_props(tx)
        lvl_sz = None
        if tx is not None:
            ls = tx.find(A_('lstStyle'))
            if ls is not None:
                lvl = ls.find(A_('lvl1pPr'))
                dr = lvl.find(A_('defRPr')) if lvl is not None else None
                if dr is not None and dr.get('sz'):
                    lvl_sz = int(dr.get('sz'))
        ph = {'ph': t, 'ph_idx': idx, 'xfrm': _xfrm(sp), 'paras': _paras(tx),
              'fonts': sorted(fonts), 'sizes': sorted(sizes | ({lvl_sz} if lvl_sz else set())),
              'colors': sorted(colors)}
        info['placeholders'].append(ph)
        if t in ('ftr', 'sldNum', 'dt') and ph['paras']:
            txt = ' '.join(p for p in ph['paras'] if p.strip())
            if txt:
                info['static'][t] = txt
        if t == 'sldNum':
            info['has_sldnum'] = True
    return info


def parse_master(deck, master_part):
    info = {'part': master_part, 'placeholders': [], 'tx_sz': {}, 'sha': sha(deck.parts.get(master_part, b''))}
    if not master_part or master_part not in deck.parts:
        return info
    root = ET.fromstring(deck.parts[master_part])
    cs = root.find(P_('cSld'))
    spTree = cs.find(P_('spTree')) if cs is not None else None
    if spTree is not None:
        for sp in spTree.findall(P_('sp')):
            t, idx = _ph(sp)
            if t is None:
                continue
            info['placeholders'].append({'ph': t, 'ph_idx': idx, 'xfrm': _xfrm(sp)})
    ts = root.find(P_('txStyles'))
    if ts is not None:
        for key, tag in (('title', 'titleStyle'), ('body', 'bodyStyle'), ('other', 'otherStyle')):
            st = ts.find(P_(tag))
            if st is None:
                continue
            lvl = st.find(A_('lvl1pPr'))
            dr = lvl.find(A_('defRPr')) if lvl is not None else None
            if dr is not None and dr.get('sz'):
                info['tx_sz'][key] = int(dr.get('sz'))
    return info


def parse_theme(deck, theme_part):
    info = {'part': theme_part, 'name': '', 'fonts': [], 'colors': [], 'sha': sha(deck.parts.get(theme_part, b''))}
    if not theme_part or theme_part not in deck.parts:
        return info
    root = ET.fromstring(deck.parts[theme_part])
    info['name'] = root.get('name') or ''
    for key in ('majorFont', 'minorFont'):
        f = root.find('.//' + A_(key))
        if f is not None:
            for tag in ('latin', 'ea', 'cs'):
                el = f.find(A_(tag))
                if el is not None and el.get('typeface'):
                    info['fonts'].append(el.get('typeface'))
    for c in root.iter(A_('srgbClr')):
        if c.get('val'):
            info['colors'].append(c.get('val').upper())
    info['fonts'] = sorted(set(f for f in info['fonts'] if f))
    info['colors'] = sorted(set(info['colors']))
    return info


def summary(deck):
    root, entries = pres_root(deck)
    layouts = {}
    slides = []
    fonts, sizes, colors = set(), set(), set()
    for e in entries:
        part = e['part']
        sl, rels, _r = parse_slide(deck, part)
        lay_part = find_rel(deck, part, '/slideLayout')[2]
        if lay_part and lay_part not in layouts:
            lay = parse_layout(deck, lay_part)
            mast = parse_master(deck, master_of_layout(deck, lay_part))
            th = parse_theme(deck, theme_of_master(deck, mast['part']))
            lay['master'] = mast
            lay['theme'] = th
            layouts[lay_part] = lay
        lay = layouts.get(lay_part) or {'name': '', 'placeholders': [], 'static': {}, 'has_sldnum': False}
        title, body = slide_content(sl)
        notes, notes_part = slide_notes(deck, part)
        for sh in sl['placeholders']:
            fonts.update(sh['fonts'])
            sizes.update(sh['sizes'])
            colors.update(sh['colors'])
        slides.append({'index': e['index'], 'part': part, 'layout_part': lay_part,
                       'layout_name': lay.get('name', ''), 'title': title, 'body': body,
                       'notes': notes, 'notes_part': notes_part, 'has_sldnum': sl['has_sldnum'],
                       'placeholders': sl['placeholders'], 'pictures': sl['pictures'],
                       'charts': sl.get('charts', []),
                       'shape_count': len(sl['shapes']), 'raw_sha': sl['raw_sha']})
    theme_fonts, theme_colors, layout_fonts = set(), set(), set()
    for lay in layouts.values():
        for p in lay.get('placeholders', []):
            layout_fonts.update(p.get('fonts', []))
        th = lay.get('theme') or {}
        theme_fonts.update(th.get('fonts', []))
        theme_colors.update(th.get('colors', []))
    layout_list = []
    for k, v in layouts.items():
        layout_list.append({'part': k, 'name': v.get('name', ''),
                            'placeholders': [p['ph'] for p in v.get('placeholders', [])],
                            'static': v.get('static', {}), 'has_sldnum': v.get('has_sldnum', False),
                            'master': (v.get('master') or {}).get('part'),
                            'theme': (v.get('theme') or {}).get('part')})
    return {'size': slide_size(deck), 'slides': slides, 'layouts': layout_list,
            'theme_fonts': sorted(theme_fonts), 'theme_colors': sorted(theme_colors),
            'layout_fonts': sorted(layout_fonts), 'explicit_fonts': sorted(fonts),
            'explicit_sizes': sorted(sizes), 'explicit_colors': sorted(colors)}


DEFAULT_SZ = {'title': 3600, 'body': 1800, 'other': 1200}


def _pick_ph(phs, t, idx):
    if idx is not None:
        for p in phs:
            if str(p.get('ph_idx')) == str(idx) and p.get('ph') == t:
                return p
    for p in phs:
        if p.get('ph') == t:
            return p
    if t in TITLE_TYPES:
        for p in phs:
            if p.get('ph') in TITLE_TYPES:
                return p
    if t in BODY_TYPES:
        for p in phs:
            if p.get('ph') in BODY_TYPES:
                return p
    return None


def resolve_boxes(deck):
    out = []
    _root, entries = pres_root(deck)
    size = slide_size(deck)
    for e in entries:
        part = e['part']
        sl, _rels, _r = parse_slide(deck, part)
        lay_part = find_rel(deck, part, '/slideLayout')[2]
        lay = parse_layout(deck, lay_part)
        mast = parse_master(deck, master_of_layout(deck, lay_part))
        for sh in sl['placeholders']:
            t = sh['ph']
            if t == 'dt':
                continue
            lp = _pick_ph(lay['placeholders'], t, sh['ph_idx']) or {}
            mp = _pick_ph(mast['placeholders'], t, sh['ph_idx']) or {}
            xf = sh['xfrm'] or lp.get('xfrm') or mp.get('xfrm')
            if not xf:
                xf = {'x': int(size['cx'] * 0.06), 'y': int(size['cy'] * 0.2),
                      'cx': int(size['cx'] * 0.88), 'cy': int(size['cy'] * 0.65)}
            if t in TITLE_TYPES:
                style_key = 'title'
            elif t in BODY_TYPES:
                style_key = 'body'
            else:
                style_key = 'other'
            sizes = sh['sizes'] or lp.get('sizes') or []
            if sizes:
                font_pt = max(sizes) / 100.0
            else:
                sz = mast['tx_sz'].get(style_key) or DEFAULT_SZ[style_key]
                font_pt = sz / 100.0
            out.append({'slide': e['index'], 'slot': t, 'ph_idx': sh['ph_idx'], 'box': xf,
                        'font_pt': font_pt, 'paras': sh['paras'], 'sldnum': sh['sldnum']})
    return out


def _clone_rpr(src):
    if src is None:
        return None
    el = ET.Element(A_('rPr'))
    for k, v in src.attrib.items():
        el.set(k, v)
    for ch in list(src):
        el.append(copy.deepcopy(ch))
    return el


def set_slot_text(slide_bytes, target_types, paragraphs):
    raw = slide_bytes.decode('utf8') if isinstance(slide_bytes, bytes) else slide_bytes
    root = ET.fromstring(raw)
    spTree = root.find(P_('cSld') + '/' + P_('spTree'))
    cands = []
    if spTree is not None:
        for sp in spTree.iter(P_('sp')):
            t, _idx = _ph(sp)
            if t in target_types:
                cands.append((len(_text(sp)), sp, t))
    if not cands:
        orig = slide_bytes if isinstance(slide_bytes, bytes) else slide_bytes.encode('utf8')
        return orig, {'slot_found': False, 'changed': False, 'slot': list(target_types)}
    cands.sort(key=lambda x: -x[0])
    sp = cands[0][1]
    slot = cands[0][2]
    tx = sp.find(P_('txBody'))
    if tx is None:
        tx = ET.SubElement(sp, P_('txBody'))
        ET.SubElement(tx, A_('bodyPr'))
        ET.SubElement(tx, A_('lstStyle'))
    old = tx.findall(A_('p'))
    old_paras = [_text(p) for p in old]
    new_paras = list(paragraphs or [''])
    if old_paras == new_paras:
        orig = slide_bytes if isinstance(slide_bytes, bytes) else slide_bytes.encode('utf8')
        return orig, {'slot_found': True, 'changed': False, 'slot': slot}
    base_pPr = None
    base_rPr = None
    if old:
        pp = old[0].find(A_('pPr'))
        if pp is not None:
            base_pPr = copy.deepcopy(pp)
        for r in old[0].findall(A_('r')):
            rp = r.find(A_('rPr'))
            if rp is not None:
                base_rPr = _clone_rpr(rp)
                break
        if base_rPr is None:
            ep = old[0].find(A_('endParaRPr'))
            if ep is not None:
                base_rPr = _clone_rpr(ep)
    for p in old:
        tx.remove(p)
    for text in new_paras:
        p = ET.SubElement(tx, A_('p'))
        if base_pPr is not None:
            p.append(copy.deepcopy(base_pPr))
        r = ET.SubElement(p, A_('r'))
        if base_rPr is not None:
            r.append(_clone_rpr(base_rPr))
        t = ET.SubElement(r, A_('t'))
        t.set(q(XML, 'space'), 'preserve')
        t.text = str(text)
    return _xml_out(root, orig=raw), {'slot_found': True, 'changed': True, 'slot': slot}


def _master_of(deck):
    for _rid, rel in read_rels(deck, 'ppt/presentation.xml').items():
        if rel['type'].endswith('/slideMaster'):
            return resolve_target('ppt/presentation.xml', rel)
    return None


def _notes_master_part(deck):
    _rid, _rel, tgt = find_rel(deck, 'ppt/presentation.xml', '/notesMaster')
    return tgt if tgt and tgt in deck.parts else None


def _ensure_notes_master(deck):
    cur = _notes_master_part(deck)
    if cur:
        return cur
    name = 'ppt/notesMasters/notesMaster1.xml'
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
           '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
           '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
           '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:notesStyle/></p:notesMaster>') % (A, R, P)
    deck.put(name, xml.encode('utf8'))
    th = theme_of_master(deck, _master_of(deck))
    rels = {}
    if th:
        rels['rId1'] = {'type': R + '/theme', 'target': relative_target(name, th), 'mode': ''}
    if rels:
        write_rels(deck, name, rels)
    ct_ensure(deck, name, NOTES_MASTER_CT)
    rid = add_rel(deck, 'ppt/presentation.xml', R + '/notesMaster', relative_target('ppt/presentation.xml', name))
    root = ET.fromstring(deck.parts['ppt/presentation.xml'])
    nm = root.find(P_('notesMasterIdLst'))
    if nm is None:
        nm = ET.Element(P_('notesMasterIdLst'))
        ml = root.find(P_('sldMasterIdLst'))
        idx = list(root).index(ml) + 1 if ml is not None else 0
        root.insert(idx, nm)
    e = ET.SubElement(nm, P_('notesMasterId'))
    e.set(R_('id'), rid)
    deck.put('ppt/presentation.xml', _xml_out(root, orig=deck.parts['ppt/presentation.xml']))
    return name


def set_notes(deck, slide_part, text):
    paras = str(text).split('\n') if text is not None else []
    _rid, _rel, tgt = find_rel(deck, slide_part, '/notesSlide')
    if tgt and tgt in deck.parts:
        _ensure_notes_master(deck)
        new_xml, meta = set_slot_text(deck.parts[tgt], ('body',), paras if paras else [''])
        if meta.get('slot_found'):
            deck.put(tgt, new_xml)
        return {'notes_part': tgt, 'created': False, 'changed': bool(meta.get('changed'))}
    nm = _ensure_notes_master(deck)
    existing = [n for n in deck.parts if re.match(r'ppt/notesSlides/notesSlide\d+\.xml$', n)]
    nums = []
    for n in existing:
        m = re.match(r'ppt/notesSlides/notesSlide(\d+)\.xml$', n)
        if m:
            nums.append(int(m.group(1)))
    part = 'ppt/notesSlides/notesSlide%d.xml' % ((max(nums) if nums else 0) + 1)
    pxml = []
    for ptext in (paras if paras else ['']):
        pxml.append('<a:p><a:r><a:rPr lang="en-US"/><a:t>' + xesc(ptext) + '</a:t></a:r></a:p>')
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
           '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
           '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
           '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
           '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
           '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>') % (A, R, P, ''.join(pxml))
    deck.put(part, xml.encode('utf8'))
    write_rels(deck, part, {
        'rId1': {'type': R + '/notesMaster', 'target': relative_target(part, nm), 'mode': ''},
        'rId2': {'type': R + '/slide', 'target': relative_target(part, slide_part), 'mode': ''}})
    ct_ensure(deck, part, NOTES_CT)
    add_rel(deck, slide_part, R + '/notesSlide', relative_target(slide_part, part))
    return {'notes_part': part, 'created': True, 'changed': True}


def _slide_number(part):
    m = re.search(r'slide(\d+)\.xml$', part or '')
    return int(m.group(1)) if m else 0


def next_slide_part(deck):
    nums = [_slide_number(n) for n in deck.parts if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
    return 'ppt/slides/slide%d.xml' % ((max(nums) if nums else 0) + 1)


def delete_slide(deck, index):
    root = ET.fromstring(deck.parts['ppt/presentation.xml'])
    lst = root.find(P_('sldIdLst'))
    items = lst.findall(P_('sldId')) if lst is not None else []
    if index < 1 or index > len(items):
        return False, 'bad_index'
    el = items[index - 1]
    rid = el.get(R_('id'))
    rels = read_rels(deck, 'ppt/presentation.xml')
    rel = rels.pop(rid, None)
    part = resolve_target('ppt/presentation.xml', rel) if rel else None
    lst.remove(el)
    write_rels(deck, 'ppt/presentation.xml', rels)
    deck.put('ppt/presentation.xml', _xml_out(root, orig=deck.parts['ppt/presentation.xml']))
    if part:
        _nrid, _nrel, ntgt = find_rel(deck, part, '/notesSlide')
        if ntgt:
            deck.drop(ntgt)
            deck.drop(rels_path(ntgt))
            ct_remove_override(deck, ntgt)
        deck.drop(rels_path(part))
        deck.drop(part)
        ct_remove_override(deck, part)
    return True, part


def _shape_xml(sid, name, ph_type, ph_idx, paras, sldnum=False):
    attrs = ' type="%s"' % ph_type + (' idx="%s"' % ph_idx if ph_idx else '')
    if sldnum:
        body = '<a:p><a:fld id="%s" type="slidenum"><a:rPr lang="en-US"/><a:t>\u2039#\u203a</a:t></a:fld></a:p>' % SLDNUM_GUID
    else:
        ps = []
        for t in (paras or ['']):
            ps.append('<a:p><a:r><a:t>' + xesc(t) + '</a:t></a:r></a:p>')
        body = ''.join(ps) if ps else '<a:p/>'
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr><p:ph%s/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>') % (sid, xesc(name), attrs, body)


def build_slide_xml(layout, title, body_paras, foot_text=''):
    shapes = []
    sid = 2
    used = set()
    for lp in layout.get('placeholders', []):
        t = lp['ph']
        if t in TITLE_TYPES and 'title' not in used:
            shapes.append(_shape_xml(sid, 'Title 1', t, lp.get('ph_idx'), [title or '']))
            used.add('title')
        elif t in BODY_TYPES and 'body' not in used:
            shapes.append(_shape_xml(sid, 'Content Placeholder 2', t, lp.get('ph_idx'), body_paras or ['']))
            used.add('body')
        elif t == 'ftr' and 'ftr' not in used:
            ftxt = foot_text or ' '.join(p for p in (lp.get('paras') or []) if p.strip())
            shapes.append(_shape_xml(sid, 'Footer Placeholder 3', 'ftr', lp.get('ph_idx'), [ftxt]))
            used.add('ftr')
        elif t == 'sldNum' and 'sldnum' not in used:
            shapes.append(_shape_xml(sid, 'Slide Number Placeholder 4', 'sldNum', lp.get('ph_idx'), [], sldnum=True))
            used.add('sldnum')
        else:
            continue
        sid += 1
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
           '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
           '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
           '%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>') % (A, R, P, ''.join(shapes))
    return xml.encode('utf8')


def add_slide(deck, layout_part, title, body_paras, foot_text='', position=None, after_part=None):
    part = next_slide_part(deck)
    layout = parse_layout(deck, layout_part)
    deck.put(part, build_slide_xml(layout, title, body_paras, foot_text))
    write_rels(deck, part, {'rId1': {'type': R + '/slideLayout', 'target': relative_target(part, layout_part), 'mode': ''}})
    ct_ensure(deck, part, SLIDE_CT)
    rid = add_rel(deck, 'ppt/presentation.xml', R + '/slide', relative_target('ppt/presentation.xml', part))
    root = ET.fromstring(deck.parts['ppt/presentation.xml'])
    lst = root.find(P_('sldIdLst'))
    if lst is None:
        lst = ET.SubElement(root, P_('sldIdLst'))
    items = lst.findall(P_('sldId'))
    ids = [int(x.get('id') or 255) for x in items]
    el = ET.Element(P_('sldId'))
    el.set('id', str((max(ids) if ids else 255) + 1))
    el.set(R_('id'), rid)
    pos = len(items)
    if after_part:
        prels = read_rels(deck, 'ppt/presentation.xml')
        for i, item in enumerate(items):
            rel = prels.get(item.get(R_('id')))
            tgt = resolve_target('ppt/presentation.xml', rel) if rel else None
            if tgt == after_part:
                pos = i + 1
                break
    elif position is not None:
        pos = max(0, min(int(position), len(items)))
    if pos >= len(items):
        lst.append(el)
    else:
        lst.insert(pos, el)
    deck.put('ppt/presentation.xml', _xml_out(root, orig=deck.parts['ppt/presentation.xml']))
    return part


def _sp_element(sid, name, ph_type, ph_idx, paras, sldnum=False):
    sp = ET.Element(P_('sp'))
    nv = ET.SubElement(sp, P_('nvSpPr'))
    c = ET.SubElement(nv, P_('cNvPr'))
    c.set('id', str(sid))
    c.set('name', name)
    cnv = ET.SubElement(nv, P_('cNvSpPr'))
    ET.SubElement(cnv, A_('spLocks')).set('noGrp', '1')
    nvp = ET.SubElement(nv, P_('nvPr'))
    ph = ET.SubElement(nvp, P_('ph'))
    ph.set('type', ph_type)
    if ph_idx:
        ph.set('idx', str(ph_idx))
    ET.SubElement(sp, P_('spPr'))
    tx = ET.SubElement(sp, P_('txBody'))
    ET.SubElement(tx, A_('bodyPr'))
    ET.SubElement(tx, A_('lstStyle'))
    if sldnum:
        p = ET.SubElement(tx, A_('p'))
        f = ET.SubElement(p, A_('fld'))
        f.set('id', SLDNUM_GUID)
        f.set('type', 'slidenum')
        rp = ET.SubElement(f, A_('rPr'))
        rp.set('lang', 'en-US')
        t = ET.SubElement(f, A_('t'))
        t.text = '\u2039#\u203a'
    else:
        for text in (paras or ['']):
            p = ET.SubElement(tx, A_('p'))
            r = ET.SubElement(p, A_('r'))
            t = ET.SubElement(r, A_('t'))
            t.set(q(XML, 'space'), 'preserve')
            t.text = text
    return sp


def _replace_first_text(tx, text):
    ps = tx.findall(A_('p'))
    if not ps:
        p = ET.SubElement(tx, A_('p'))
        r = ET.SubElement(p, A_('r'))
        t = ET.SubElement(r, A_('t'))
        t.text = text
        return
    p = ps[0]
    for extra in ps[1:]:
        tx.remove(extra)
    runs = p.findall(A_('r'))
    for extra in runs[1:]:
        p.remove(extra)
    for fld in p.findall(A_('fld')):
        p.remove(fld)
    if runs:
        r = runs[0]
        ts = r.findall(A_('t'))
        if ts:
            ts[0].text = text
            for extra in ts[1:]:
                r.remove(extra)
        else:
            t = ET.SubElement(r, A_('t'))
            t.text = text
    else:
        r = ET.Element(A_('r'))
        t = ET.SubElement(r, A_('t'))
        t.text = text
        p.append(r)


def sync_footer(deck, slide_part, foot_text, need_sldnum):
    raw = deck.parts[slide_part].decode('utf8')
    root = ET.fromstring(raw)
    spTree = root.find(P_('cSld') + '/' + P_('spTree'))
    out = {'footer': 'none', 'sldnum': 'none', 'changed': False}
    if spTree is None or (not foot_text and not need_sldnum):
        return out
    sps = list(spTree.findall(P_('sp')))
    ids = []
    for sp in sps:
        c = sp.find('.//' + P_('cNvPr'))
        if c is not None and (c.get('id') or '').isdigit():
            ids.append(int(c.get('id')))
    next_id = (max(ids) if ids else 1) + 1
    if foot_text:
        ftr = None
        for sp in sps:
            t, _i = _ph(sp)
            if t == 'ftr':
                ftr = sp
                break
        if ftr is None:
            spTree.append(_sp_element(next_id, 'Footer Placeholder', 'ftr', None, [foot_text]))
            next_id += 1
            out['footer'] = 'added'
            out['changed'] = True
        else:
            tx = ftr.find(P_('txBody'))
            cur = ' '.join(p for p in _paras(tx) if p.strip())
            if cur != foot_text:
                _replace_first_text(tx, foot_text)
                out['footer'] = 'updated'
                out['changed'] = True
            else:
                out['footer'] = 'ok'
    if need_sldnum:
        sn = None
        for sp in sps:
            t, _i = _ph(sp)
            if t == 'sldNum' or any(f.get('type') == 'slidenum' for f in sp.iter(A_('fld'))):
                sn = sp
                break
        if sn is None:
            spTree.append(_sp_element(next_id, 'Slide Number Placeholder', 'sldNum', None, [], sldnum=True))
            out['sldnum'] = 'added'
            out['changed'] = True
        else:
            out['sldnum'] = 'ok'
    if out['changed']:
        deck.put(slide_part, _xml_out(root, orig=raw))
    return out


def strip_explicit_style(slide_bytes):
    raw = slide_bytes.decode('utf8') if isinstance(slide_bytes, bytes) else slide_bytes
    root = ET.fromstring(raw)
    count = 0
    for tx in root.iter(P_('txBody')):
        rps = list(tx.iter(A_('rPr'))) + list(tx.iter(A_('endParaRPr')))
        for rp in rps:
            for tag in ('latin', 'ea', 'cs', 'sym'):
                for ch in list(rp.findall(A_(tag))):
                    rp.remove(ch)
                    count += 1
            for ch in list(rp.findall(A_('solidFill'))):
                rp.remove(ch)
                count += 1
    if count == 0:
        return slide_bytes, 0
    return _xml_out(root, orig=raw), count


def class_hashes(deck, prefixes=TPL_PREFIXES):
    out = {}
    for n in sorted(deck.parts):
        if any(n.startswith(p) for p in prefixes):
            out[n] = sha(deck.parts[n])
    return out


def template_meta(deck):
    masters = []
    prels = read_rels(deck, 'ppt/presentation.xml')
    for _rid, rel in prels.items():
        if not rel['type'].endswith('/slideMaster'):
            continue
        mp = resolve_target('ppt/presentation.xml', rel)
        if not mp or mp not in deck.parts:
            continue
        m = parse_master(deck, mp)
        th = parse_theme(deck, theme_of_master(deck, mp))
        layouts = []
        for _lr, lrel in read_rels(deck, mp).items():
            if not lrel['type'].endswith('/slideLayout'):
                continue
            lp = resolve_target(mp, lrel)
            if not lp or lp not in deck.parts:
                continue
            pl = parse_layout(deck, lp)
            layouts.append({'part': lp, 'name': pl['name'], 'type': pl.get('type', ''),
                            'placeholders': [p['ph'] for p in pl['placeholders']],
                            'static': pl['static'], 'has_sldnum': pl['has_sldnum']})
        masters.append({'part': mp, 'placeholders': [p['ph'] for p in m['placeholders']],
                        'tx_sz': m['tx_sz'],
                        'theme': {'part': th['part'], 'name': th['name'], 'fonts': th['fonts'],
                                  'colors': th['colors'], 'sha': th['sha']},
                        'layouts': layouts})
    return {'size': slide_size(deck), 'masters': masters}


def adapt_to_template(deck, template):
    tmeta = template_meta(template)
    first = tmeta['masters'][0] if tmeta['masters'] else None
    report = {'adapted': False, 'reason': '', 'layout_map': {}, 'slide_layouts': [],
              'restyled_runs': 0, 'restyled_slides': [], 'footers_synced': 0, 'footers_added': 0,
              'sldnum_added': 0, 'size_before': slide_size(deck), 'size_after': slide_size(deck),
              'template_sha256': sha(template.to_bytes()), 'media_renamed': {},
              'theme_fonts': first['theme']['fonts'] if first else [],
              'theme_colors': first['theme']['colors'] if first else [],
              'layouts': [{'name': l['name'], 'placeholders': l['placeholders']} for l in first['layouts']] if first else []}
    if not first:
        report['reason'] = 'template_has_no_master'
        return deck.copy(), report
    if class_hashes(deck) == class_hashes(template):
        report['reason'] = 'already_matches_template'
        return deck.copy(), report
    out = deck.copy()
    # Snapshot old layout metadata before template layout parts overwrite the same part names;
    # otherwise layout matching would compare template layouts with themselves.
    old_layout_by_part = {}
    for m in template_meta(out)['masters']:
        for l in m['layouts']:
            lp = l.get('part')
            if lp and lp not in old_layout_by_part and lp in out.parts:
                old_layout_by_part[lp] = parse_layout(out, lp)
    old_slide_layouts = {}
    for e in pres_entries(out):
        lp = layout_of_slide(out, e['part'])
        old_lay = old_layout_by_part.get(lp)
        if old_lay is None:
            old_lay = parse_layout(out, lp)
            if lp:
                old_layout_by_part[lp] = old_lay
        old_slide_layouts[e['part']] = (lp, old_lay)
    prefixes = TPL_PREFIXES + ('ppt/media/', 'ppt/notesMasters/')
    tpl_parts = sorted(n for n in template.parts if any(n.startswith(p) for p in prefixes))
    tpl_set = set(tpl_parts)
    media_map = {}
    copy_names = {}
    used = set(out.parts)
    for n in tpl_parts:
        tgt = n
        if n.startswith('ppt/media/') and n in used and out.parts[n] != template.parts[n]:
            base = posixpath.basename(n)
            k = 1
            while True:
                cand = 'ppt/media/tpl_%d_%s' % (k, base)
                if cand not in used and cand not in tpl_set:
                    break
                k += 1
            tgt = cand
            media_map[base] = posixpath.basename(cand)
            report['media_renamed'][n] = tgt
        copy_names[n] = tgt
        used.add(tgt)
    for n in tpl_parts:
        data = template.parts[n]
        if n.endswith('.rels'):
            root = ET.fromstring(data)
            changed = False
            for el in root.findall(q(REL, 'Relationship')):
                t = el.get('Target') or ''
                if '../media/' in t:
                    base = t.split('../media/', 1)[1]
                    if base in media_map:
                        el.set('Target', t.replace('../media/' + base, '../media/' + media_map[base]))
                        changed = True
            if changed:
                data = _xml_out(root, default_ns=REL)
        out.put(copy_names[n], data)
    copied = set(copy_names.values())
    has_tpl_notes_master = any(n.startswith('ppt/notesMasters/') for n in tpl_parts)
    rm_prefixes = TPL_PREFIXES + (('ppt/notesMasters/',) if has_tpl_notes_master else ())
    for n in list(out.parts):
        if any(n.startswith(p) for p in rm_prefixes) and n not in copied:
            out.drop(n)
            if not n.endswith('.rels'):
                ct_remove_override(out, n)
    tproot = ET.fromstring(template.parts['ppt/presentation.xml'])
    tprels = read_rels(template, 'ppt/presentation.xml')
    out_rels = read_rels(out, 'ppt/presentation.xml')
    for rid in [k for k, v in out_rels.items() if v['type'].endswith('/slideMaster')]:
        out_rels.pop(rid)
    write_rels(out, 'ppt/presentation.xml', out_rels)
    tl = tproot.find(P_('sldMasterIdLst'))
    pairs = []
    if tl is not None:
        for el in tl.findall(P_('sldMasterId')):
            trel = tprels.get(el.get(R_('id'))) or {}
            mp = resolve_target('ppt/presentation.xml', trel) if trel else None
            if not mp:
                continue
            mp = copy_names.get(mp, mp)
            if mp not in out.parts:
                continue
            nrid = add_rel(out, 'ppt/presentation.xml', R + '/slideMaster', relative_target('ppt/presentation.xml', mp))
            pairs.append((el.get('id'), nrid))
    proot = ET.fromstring(out.parts['ppt/presentation.xml'])
    old = proot.find(P_('sldMasterIdLst'))
    if old is not None:
        proot.remove(old)
    newlst = ET.Element(P_('sldMasterIdLst'))
    for mid, nrid in pairs:
        e = ET.SubElement(newlst, P_('sldMasterId'))
        e.set('id', mid)
        e.set(R_('id'), nrid)
    proot.insert(0, newlst)
    tsz = tmeta['size']
    sz = proot.find(P_('sldSz'))
    if sz is not None:
        sz.set('cx', str(tsz['cx']))
        sz.set('cy', str(tsz['cy']))
    out.put('ppt/presentation.xml', _xml_out(proot, orig=out.parts['ppt/presentation.xml']))
    report['size_after'] = tsz
    tpl_nm = [n for n in copied if re.match(r'ppt/notesMasters/[^/]+\.xml$', n)]
    if tpl_nm:
        nm_target = sorted(tpl_nm)[0]
        for n in list(out.parts):
            base = posixpath.basename(n)
            if n.startswith('ppt/notesSlides/_rels/') and base.startswith('notesSlide') and base.endswith('.rels'):
                part = 'ppt/notesSlides/' + base[:-5]
                rels = read_rels(out, part)
                ch = False
                for rid, rel in rels.items():
                    if rel['type'].endswith('/notesMaster'):
                        rel['target'] = relative_target(part, nm_target)
                        ch = True
                if ch:
                    write_rels(out, part, rels)
    tlayouts = []
    for m in tmeta['masters']:
        tlayouts.extend(m['layouts'])
    by_name, by_name_ci, by_sig, by_core = {}, {}, {}, {}
    for l in tlayouts:
        by_name.setdefault(l['name'], l)
        if (l['name'] or '').strip():
            by_name_ci.setdefault(l['name'].strip().lower(), l)
        by_sig.setdefault(tuple(sorted(l['placeholders'])), l)
        by_core.setdefault(tuple(sorted(p for p in l['placeholders'] if p not in ('ftr', 'sldNum', 'dt', 'hdr'))), l)

    def _core(phs):
        return set(p for p in phs if p not in ('ftr', 'sldNum', 'dt', 'hdr'))

    def _score(old_core, old_type, old_has_body, old_has_title, old_ctr, lay):
        l_core = _core(lay['placeholders'])
        union = old_core | l_core
        jac = (len(old_core & l_core) / float(len(union))) if union else 1.0
        sc = 3.0 * jac
        if old_type and lay.get('type') and old_type == lay.get('type'):
            sc += 1.0
        l_has_body = any(p in ('body', 'obj') for p in lay['placeholders'])
        l_has_title = any(p in TITLE_TYPES for p in lay['placeholders'])
        l_ctr = 'ctrTitle' in lay['placeholders']
        if old_has_body == l_has_body:
            sc += 0.75
        if old_has_title == l_has_title:
            sc += 0.5
        if old_ctr == l_ctr:
            sc += 0.25
        return sc

    def _pick_layout(old_lay):
        old_name = old_lay.get('name', '')
        old_phs = [p['ph'] for p in old_lay.get('placeholders', [])]
        old_sig = tuple(sorted(old_phs))
        old_core = tuple(sorted(_core(old_phs)))
        if old_name in by_name:
            return by_name[old_name], 'name'
        low = (old_name or '').strip().lower()
        if low and low in by_name_ci:
            return by_name_ci[low], 'name_ci'
        if old_sig in by_sig:
            return by_sig[old_sig], 'signature'
        if old_core in by_core:
            return by_core[old_core], 'core_signature'
        old_type = old_lay.get('type', '')
        old_has_body = any(p in ('body', 'obj') for p in old_phs)
        old_has_title = any(p in TITLE_TYPES for p in old_phs)
        old_ctr = 'ctrTitle' in old_phs
        best, best_score = None, -1.0
        for lay in tlayouts:
            sc = _score(set(old_core), old_type, old_has_body, old_has_title, old_ctr, lay)
            if sc > best_score:
                best, best_score = lay, sc
        if best is not None and best_score > 0:
            return best, 'scored'
        return tlayouts[0], 'fallback'

    _proot, entries = pres_root(out)
    for e in entries:
        part = e['part']
        old_lp, old_lay = old_slide_layouts.get(part) or (layout_of_slide(out, part), {})
        old_name = old_lay.get('name', '')
        target, matched_by = _pick_layout(old_lay)
        srels = read_rels(out, part)
        for _rid, rel in srels.items():
            if rel['type'].endswith('/slideLayout'):
                rel['target'] = relative_target(part, target['part'])
        write_rels(out, part, srels)
        report['layout_map'][old_name or (old_lp or '')] = target['name']
        report['slide_layouts'].append({'slide': e['index'], 'from': old_name, 'to': target['name'],
                                        'matched_by': matched_by})
        new_lay = parse_layout(out, target['part'])
        new_bytes, stripped = strip_explicit_style(out.parts[part])
        if stripped:
            out.put(part, new_bytes)
            report['restyled_runs'] += stripped
            report['restyled_slides'].append(e['index'])
        foot = (new_lay.get('static') or {}).get('ftr', '')
        res = sync_footer(out, part, foot, bool(new_lay.get('has_sldnum')))
        if res['footer'] == 'updated':
            report['footers_synced'] += 1
        elif res['footer'] == 'added':
            report['footers_added'] += 1
        if res['sldnum'] == 'added':
            report['sldnum_added'] += 1
    for lp, old_lay in sorted(old_layout_by_part.items()):
        old_name = old_lay.get('name', '')
        key = old_name or lp
        if key and key not in report['layout_map']:
            tgt_lay, _tgt_mb = _pick_layout(old_lay)
            report['layout_map'][key] = tgt_lay['name']
    if '[Content_Types].xml' in template.parts:
        tct = ET.fromstring(template.parts['[Content_Types].xml'])
        for el in tct.findall(q(CT, 'Default')):
            ct_ensure_default(out, el.get('Extension') or '', el.get('ContentType') or '')
        t_over = {el.get('PartName') or '': el.get('ContentType') or '' for el in tct.findall(q(CT, 'Override'))}
        for pn, ctype in t_over.items():
            rel = pn.lstrip('/')
            if rel in out.parts:
                ct_ensure(out, rel, ctype)
    report['adapted'] = True
    report['reason'] = 'template_applied'
    return out, report


def quick_slide(deck, part):
    sl, _rels, _r = parse_slide(deck, part)
    title, body = slide_content(sl)
    notes, _np = slide_notes(deck, part)
    lp = layout_of_slide(deck, part)
    footer = ''
    for sh in sl['placeholders']:
        if sh['ph'] == 'ftr':
            txt = ' '.join(p for p in sh['paras'] if p.strip())
            if txt:
                footer = txt
    return {'part': part, 'raw_sha': sl['raw_sha'], 'title': title, 'body': body, 'notes': notes,
            'layout_part': lp, 'layout_name': parse_layout(deck, lp).get('name', ''),
            'pictures': sorted([p.get('sha') or '' for p in sl['pictures']]),
            'has_sldnum': sl['has_sldnum'], 'footer': footer}


def diff_decks(baseline, final, plan_map=None):
    b_entries = pres_entries(baseline)
    f_entries = pres_entries(final)
    bq = [quick_slide(baseline, e['part']) for e in b_entries]
    fq = [quick_slide(final, e['part']) for e in f_entries]
    pmap = {p['final_slide']: p for p in (plan_map or [])}
    pages = []
    counts = {'keep': 0, 'edit': 0, 'insert': 0, 'delete': 0, 'restyled_only': 0, 'unchanged': 0}
    n = max(len(bq), len(fq))
    for i in range(n):
        b = bq[i] if i < len(bq) else None
        f = fq[i] if i < len(fq) else None
        info = pmap.get(i + 1, {})
        action = info.get('action')
        if b is None:
            action = 'inserted'
        elif f is None:
            action = 'deleted'
        elif not action:
            action = 'unchanged' if (b['title'] == f['title'] and b['body'] == f['body'] and b['notes'] == f['notes']) else 'edited'
        title_changed = bool(b and f and b['title'] != f['title'])
        bullets_changed = bool(b and f and b['body'] != f['body'])
        notes_changed = bool(b and f and b['notes'] != f['notes'])
        xml_identical = bool(b and f and b['raw_sha'] == f['raw_sha'])
        text_changed = title_changed or bullets_changed or notes_changed
        keep_like = bool(b and f and action in ('keep', 'unchanged') and not text_changed)
        restyled_only = bool(keep_like and not xml_identical)
        page = {'slide': i + 1, 'action': action, 'baseline_present': b is not None, 'final_present': f is not None,
                'baseline_title': b['title'] if b else None, 'final_title': f['title'] if f else None,
                'baseline_bullets': b['body'] if b else [], 'final_bullets': f['body'] if f else [],
                'baseline_notes': b['notes'] if b else '', 'final_notes': f['notes'] if f else '',
                'title_changed': title_changed, 'bullets_changed': bullets_changed, 'notes_changed': notes_changed,
                'slide_xml_identical': xml_identical, 'text_changed': text_changed, 'restyled_only': restyled_only,
                'pictures_identical': bool(b and f and b['pictures'] == f['pictures']),
                'layout_baseline': b['layout_name'] if b else None, 'layout_final': f['layout_name'] if f else None,
                'layout_changed': bool(b and f and b['layout_name'] != f['layout_name']),
                'footer_baseline': b['footer'] if b else '', 'footer_final': f['footer'] if f else '',
                'reason': info.get('reason') or ''}
        if keep_like:
            counts['restyled_only' if restyled_only else 'unchanged'] += 1
        elif action in ('edit', 'edited'):
            counts['edit'] += 1
        elif action in ('insert', 'inserted'):
            counts['insert'] += 1
        elif action in ('delete', 'deleted'):
            counts['delete'] += 1
        pages.append(page)
    return {'schema': 'slides-edit.diff/1',
            'baseline_sha256': sha(baseline.to_bytes()), 'final_sha256': sha(final.to_bytes()),
            'summary': {'pages': len(pages),
                        'changed': sum(1 for p in pages if p['text_changed'] or p['action'] in ('inserted', 'deleted', 'insert', 'delete')),
                        'text_changed': sum(1 for p in pages if p['text_changed']),
                        'slide_xml_identical': sum(1 for p in pages if p['slide_xml_identical']),
                        'restyled_only': counts['restyled_only'], 'edited': counts['edit'],
                        'inserted': counts['insert'], 'deleted': counts['delete'],
                        'untouched_slides_preserved': [p['slide'] for p in pages if p['action'] in ('keep', 'unchanged') and not p['text_changed']]},
            'pages': pages}


def _emu(inches):
    return int(round(float(inches) * 914400))


def _theme_xml(th):
    name = xesc(th.get('name', 'Demo'))
    major = xesc(th.get('major', 'Calibri Light'))
    minor = xesc(th.get('minor', 'Calibri'))
    accent = th.get('accent', '1F4E79')
    accents = [accent, '2E75B6', '9DC3E6', 'F4B183', '70AD47', '7030A0']
    cp = ['<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>',
          '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>',
          '<a:dk2><a:srgbClr val="%s"/></a:dk2>' % xesc(th.get('text') or '1F1F1F'),
          '<a:lt2><a:srgbClr val="F2F2F2"/></a:lt2>']
    for i, c in enumerate(accents, 1):
        cp.append('<a:accent%d><a:srgbClr val="%s"/></a:accent%d>' % (i, c, i))
    cp.append('<a:hlink><a:srgbClr val="0563C1"/></a:hlink>')
    cp.append('<a:folHlink><a:srgbClr val="954F72"/></a:folHlink>')
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    fmt = ('<a:fmtScheme name="Demo"><a:fillStyleLst>' + fill * 3 + '</a:fillStyleLst><a:lnStyleLst>'
           '<a:ln w="6350">' + fill + '</a:ln><a:ln w="12700">' + fill + '</a:ln><a:ln w="19050">' + fill + '</a:ln></a:lnStyleLst>'
           '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
           '<a:bgFillStyleLst>' + fill * 3 + '</a:bgFillStyleLst></a:fmtScheme>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<a:theme xmlns:a="%s" name="%s"><a:themeElements>'
            '<a:clrScheme name="Demo">%s</a:clrScheme>'
            '<a:fontScheme name="Demo"><a:majorFont><a:latin typeface="%s"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
            '<a:minorFont><a:latin typeface="%s"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
            '%s</a:themeElements></a:theme>') % (A, name, ''.join(cp), major, minor, fmt)


def _layout_xml(lay, idx):
    phs = []
    sid = 2
    for p in lay.get('placeholders', []):
        t = p['type']
        idx_attr = ' idx="%s"' % p['idx'] if p.get('idx') else ''
        xf = '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>' % (
            _emu(p.get('x', 0.8)), _emu(p.get('y', 1.5)), _emu(p.get('cx', 11.5)), _emu(p.get('cy', 1.0)))
        sz = int(p.get('sz') or (3600 if t in ('title', 'ctrTitle') else 1800))
        text = p.get('text') or ''
        if t == 'sldNum':
            body = '<a:p><a:fld id="%s" type="slidenum"><a:rPr lang="en-US"/><a:t>\u2039#\u203a</a:t></a:fld></a:p>' % SLDNUM_GUID
        else:
            body = '<a:p><a:r><a:t>' + xesc(text) + '</a:t></a:r></a:p>'
        phs.append('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s %d"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                   '<p:nvPr><p:ph type="%s"%s/></p:nvPr></p:nvSpPr><p:spPr>%s</p:spPr>'
                   '<p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr><a:defRPr sz="%d"/></a:lvl1pPr></a:lstStyle>%s</p:txBody></p:sp>'
                   % (sid, xesc(t), sid, t, idx_attr, xf, sz, body))
        sid += 1
    typ = lay.get('type', 'obj')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="%s" preserve="1"><p:cSld name="%s"><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>') % (A, R, P, xesc(typ), xesc(lay.get('name', 'Layout')), ''.join(phs))


def _master_xml(spec):
    layouts = spec.get('layouts', [])
    phs = []
    sid = 2
    for t, x, y, cx, cy in (('title', 0.85, 0.3, 11.6, 0.9), ('body', 0.85, 1.4, 11.6, 4.8),
                            ('ftr', 0.85, 6.95, 9.5, 0.35), ('sldNum', 11.15, 6.95, 1.35, 0.35)):
        xf = '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>' % (
            _emu(x), _emu(y), _emu(cx), _emu(cy))
        phs.append('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s %d"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                   '<p:nvPr><p:ph type="%s"/></p:nvPr></p:nvSpPr><p:spPr>%s</p:spPr>'
                   '<p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>' % (sid, t, sid, t, xf))
        sid += 1
    ids = []
    for i in range(1, len(layouts) + 1):
        ids.append('<p:sldLayoutId id="%d" r:id="rId%d"/>' % (2147483648 + i, i))
    styles = ('<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3600"/></a:lvl1pPr></p:titleStyle>'
              '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="2000"/></a:lvl1pPr></p:bodyStyle>'
              '<p:otherStyle><a:lvl1pPr><a:defRPr sz="1200"/></a:lvl1pPr></p:otherStyle></p:txStyles>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '%s</p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst>%s</p:sldLayoutIdLst>%s</p:sldMaster>') % (A, R, P, ''.join(phs), ''.join(ids), styles)


def _run_rpr(style):
    if not style:
        return ''
    attrs = ' lang="en-US"'
    if style.get('sz'):
        attrs += ' sz="%d"' % int(style['sz'])
    inner = ''
    if style.get('color'):
        inner += '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % xesc(style['color'])
    if style.get('font'):
        inner += '<a:latin typeface="%s"/>' % xesc(style['font'])
    return '<a:rPr%s>%s</a:rPr>' % (attrs, inner)


def _spec_slide_xml(slide, layout, deck_spec):
    shapes = []
    sid = [2]
    ph_by_type = {p['type']: p for p in layout.get('placeholders', [])}

    def add_shape(ph_type, paras_xml):
        shapes.append('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s %d"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                      '<p:nvPr><p:ph type="%s"/></p:nvPr></p:nvSpPr><p:spPr/>'
                      '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>' % (sid[0], ph_type, sid[0], ph_type, paras_xml))
        sid[0] += 1

    t_style = slide.get('title_style')
    b_style = slide.get('body_style')
    if 'ctrTitle' in ph_by_type or 'title' in ph_by_type:
        ttype = 'ctrTitle' if 'ctrTitle' in ph_by_type else 'title'
        add_shape(ttype, '<a:p><a:r>' + _run_rpr(t_style) + '<a:t>' + xesc(slide.get('title', '')) + '</a:t></a:r></a:p>')
    btype = 'subTitle' if 'subTitle' in ph_by_type else ('body' if 'body' in ph_by_type else ('obj' if 'obj' in ph_by_type else None))
    if btype and slide.get('body'):
        ps = ''.join('<a:p><a:r>' + _run_rpr(b_style) + '<a:t>' + xesc(t) + '</a:t></a:r></a:p>' for t in slide.get('body', []))
        add_shape(btype, ps)
    if slide.get('footer') is not None and 'ftr' in ph_by_type:
        fstyle = {'font': 'Arial', 'color': (deck_spec.get('theme') or {}).get('text', '1F1F1F'), 'sz': 1000}
        if b_style:
            fstyle = {'font': b_style.get('font'), 'color': b_style.get('color'), 'sz': 1000}
        add_shape('ftr', '<a:p><a:r>' + _run_rpr(fstyle) + '<a:t>' + xesc(slide.get('footer', '')) + '</a:t></a:r></a:p>')
    if slide.get('sldnum') and 'sldNum' in ph_by_type:
        add_shape('sldNum', '<a:p><a:fld id="%s" type="slidenum"><a:rPr lang="en-US"/><a:t>\u2039#\u203a</a:t></a:fld></a:p>' % SLDNUM_GUID)
    pic = slide.get('picture')
    if pic:
        crop = int(pic.get('crop') or 0)
        src = '<a:srcRect l="%d" t="%d" r="%d" b="%d"/>' % (crop, crop, crop, crop) if crop else ''
        shapes.append('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                      '<p:blipFill><a:blip r:embed="rIdPic"/>%s<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                      '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
                      % (sid[0], xesc(pic.get('name', 'Picture')), src, _emu(pic.get('x', 1.0)), _emu(pic.get('y', 1.0)),
                         _emu(pic.get('cx', 1.0)), _emu(pic.get('cy', 1.0))))
        sid[0] += 1
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>') % (A, R, P, ''.join(shapes))


def tiny_png(w=96, h=96, rgb=(31, 78, 121)):
    import struct
    import zlib
    rows = b''.join(b'\x00' + bytes(rgb) * w for _ in range(h))

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b'')


def build_deck_from_spec(spec):
    deck = Deck()
    layouts = spec.get('layouts', [])
    slides = spec.get('slides', [])
    has_notes = any(s.get('notes') for s in slides)
    has_pic = any(s.get('picture') for s in slides)
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="%s">' % CT,
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>']
    if has_pic:
        ct.append('<Default Extension="png" ContentType="image/png"/>')

    def add_ov(part, ctype):
        ct.append('<Override PartName="/%s" ContentType="%s"/>' % (part, ctype))

    add_ov('ppt/presentation.xml', 'application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml')
    add_ov('ppt/theme/theme1.xml', 'application/vnd.openxmlformats-officedocument.theme+xml')
    add_ov('ppt/slideMasters/slideMaster1.xml', 'application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml')
    for i in range(1, len(layouts) + 1):
        add_ov('ppt/slideLayouts/slideLayout%d.xml' % i, 'application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml')
    for i in range(1, len(slides) + 1):
        add_ov('ppt/slides/slide%d.xml' % i, SLIDE_CT)
    add_ov('docProps/core.xml', 'application/vnd.openxmlformats-package.core-properties+xml')
    add_ov('docProps/app.xml', 'application/vnd.openxmlformats-officedocument.extended-properties+xml')
    if has_notes:
        add_ov('ppt/notesMasters/notesMaster1.xml', NOTES_MASTER_CT)
        for i, s in enumerate(slides, 1):
            if s.get('notes'):
                add_ov('ppt/notesSlides/notesSlide%d.xml' % i, NOTES_CT)
    ct.append('</Types>')
    deck.put('[Content_Types].xml', ''.join(ct).encode('utf8'))
    deck.put('_rels/.rels', ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s">'
        '<Relationship Id="rId1" Type="%s/officeDocument" Target="ppt/presentation.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="%s/extended-properties" Target="docProps/app.xml"/>'
        '</Relationships>') % (REL, R, R))
    deck.put('docProps/core.xml', ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dc:title>%s</dc:title><dc:creator>slides-edit synthetic builder</dc:creator>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
        '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
        '</cp:coreProperties>') % (xesc(spec.get('name', 'synthetic deck')), FIXED_TS, FIXED_TS))
    deck.put('docProps/app.xml', ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        '<Application>slides-edit synthetic builder</Application></Properties>'))
    deck.put('ppt/theme/theme1.xml', _theme_xml(spec.get('theme') or {}))
    deck.put('ppt/slideMasters/slideMaster1.xml', _master_xml(spec))
    mrels = {}
    for i in range(1, len(layouts) + 1):
        mrels['rId%d' % i] = {'type': R + '/slideLayout', 'target': '../slideLayouts/slideLayout%d.xml' % i, 'mode': ''}
    mrels['rId%d' % (len(layouts) + 1)] = {'type': R + '/theme', 'target': '../theme/theme1.xml', 'mode': ''}
    write_rels(deck, 'ppt/slideMasters/slideMaster1.xml', mrels)
    for i, lay in enumerate(layouts, 1):
        lp = 'ppt/slideLayouts/slideLayout%d.xml' % i
        deck.put(lp, _layout_xml(lay, i))
        write_rels(deck, lp, {'rId1': {'type': R + '/slideMaster', 'target': '../slideMasters/slideMaster1.xml', 'mode': ''}})
    by_layout = {l.get('name'): (i + 1, l) for i, l in enumerate(layouts)}
    if has_notes:
        deck.put('ppt/notesMasters/notesMaster1.xml', ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:notesStyle/></p:notesMaster>') % (A, R, P))
        write_rels(deck, 'ppt/notesMasters/notesMaster1.xml', {'rId1': {'type': R + '/theme', 'target': '../theme/theme1.xml', 'mode': ''}})
    if has_pic:
        deck.put('ppt/media/image1.png', tiny_png())
    sld_ids = []
    for i, s in enumerate(slides, 1):
        entry = by_layout.get(s.get('layout')) or list(by_layout.values())[0]
        lay_idx, lay = entry
        sp = 'ppt/slides/slide%d.xml' % i
        deck.put(sp, _spec_slide_xml(s, lay, spec))
        sr = {'rId1': {'type': R + '/slideLayout', 'target': '../slideLayouts/slideLayout%d.xml' % lay_idx, 'mode': ''}}
        if s.get('picture'):
            sr['rIdPic'] = {'type': R + '/image', 'target': '../media/image1.png', 'mode': ''}
        write_rels(deck, sp, sr)
        if s.get('notes'):
            np = 'ppt/notesSlides/notesSlide%d.xml' % i
            ps = ''.join('<a:p><a:r><a:t>' + xesc(line) + '</a:t></a:r></a:p>' for line in str(s['notes']).split('\n'))
            deck.put(np, ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
                '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
                '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>') % (A, R, P, ps))
            write_rels(deck, np, {'rId1': {'type': R + '/notesMaster', 'target': '../notesMasters/notesMaster1.xml', 'mode': ''},
                                  'rId2': {'type': R + '/slide', 'target': '../slides/slide%d.xml' % i, 'mode': ''}})
            add_rel(deck, sp, R + '/notesSlide', '../notesSlides/notesSlide%d.xml' % i)
        sld_ids.append('<p:sldId id="%d" r:id="rId%d"/>' % (255 + i, i + 1))
    deck.put('ppt/presentation.xml', ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '%s<p:sldIdLst>%s</p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>'
        '<p:defaultTextStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:defaultTextStyle>'
        '</p:presentation>') % (A, R, P,
        ('<p:notesMasterIdLst><p:notesMasterId r:id="rId%d"/></p:notesMasterIdLst>' % (len(slides) + 2)) if has_notes else '',
        ''.join(sld_ids)))
    prels = {'rId1': {'type': R + '/slideMaster', 'target': 'slideMasters/slideMaster1.xml', 'mode': ''}}
    for i in range(1, len(slides) + 1):
        prels['rId%d' % (i + 1)] = {'type': R + '/slide', 'target': 'slides/slide%d.xml' % i, 'mode': ''}
    if has_notes:
        prels['rId%d' % (len(slides) + 2)] = {'type': R + '/notesMaster', 'target': 'notesMasters/notesMaster1.xml', 'mode': ''}
    write_rels(deck, 'ppt/presentation.xml', prels)
    return deck


def build_sample_decks(out_dir, spec_path):
    import json
    import os
    with open(spec_path, 'r', encoding='utf8') as fh:
        spec = json.load(fh)
    os.makedirs(out_dir, exist_ok=True)
    t = build_deck_from_spec(spec['template'])
    s = build_deck_from_spec(spec['starting'])
    tp = os.path.join(out_dir, 'template.pptx')
    sp = os.path.join(out_dir, 'starting.pptx')
    t.write(tp)
    s.write(sp)
    return {'template': tp, 'starting': sp, 'template_sha256': sha(t.to_bytes()), 'starting_sha256': sha(s.to_bytes())}
