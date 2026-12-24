"""Core IO, template/deck parsing and shared helpers for slides-template (Python stdlib only)."""
import base64, io, json, re, struct, zipfile, hashlib, posixpath, zlib
from pathlib import Path
import xml.etree.ElementTree as ET

NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
NS_R = '{%s}' % NS['r']
EMU = 914400.0
PRIV_RE = re.compile(r'(?i)(?<![a-z])[a-z]:\\[\w.]+\\|/mnt/[a-z]/|/h[o]me/|/u[s]ers/|\.l[o]cal/share/|[a-z0-9_+-]+@[\w-]+\.\w+|github_pat_\w+|ghp_\w+|(?<![a-z0-9_])sk-[a-zA-Z0-9_-]{19,}|(?:TOKEN|PASSWORD)\s*=\s*\S')

DEFAULT_THEME = {'major_font': 'Calibri', 'minor_font': 'Calibri', 'major_ea': '', 'minor_ea': '', 'colors': {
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
    theme = {'major_font': 'Calibri', 'minor_font': 'Calibri', 'major_ea': '', 'minor_ea': '', 'colors': dict(DEFAULT_THEME['colors'])}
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
        fe = root.find('.//a:fontScheme/a:%s/a:ea' % tag, NS)
        if fe is not None and fe.get('typeface'):
            theme[key.replace('_font', '_ea')] = fe.get('typeface')
    cs = root.find('.//a:clrScheme', NS)
    if cs is not None:
        for ch in cs:
            name = ch.tag.split('}')[-1]
            picked = None
            for c in ch:
                for val in (c.get('lastClr'), c.get('val')):
                    if val and re.fullmatch(r'[0-9A-Fa-f]{6}', val.strip()):
                        picked = val.strip().upper()
                        break
                if picked:
                    break
            if picked:
                theme['colors'][name] = picked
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
                        pt, pi = p['type'], p['idx']
                        g = mgeo.get((pt, pi))
                        tries = []
                        if pt in ('obj', 'body'):
                            tries = [('body', pi), ('obj', pi), ('body', '1'), ('obj', '1')]
                        elif pt == 'title':
                            tries = [('title', '0'), ('ctrTitle', '0')]
                        elif pt == 'ctrTitle':
                            tries = [('title', '0'), ('ctrTitle', '0')]
                        elif pt == 'subTitle':
                            tries = [('subTitle', '0'), ('body', '1'), ('body', '0')]
                        elif pt in ('ftr', 'dt', 'sldNum', 'hdr'):
                            tries = [(pt, '0')]
                        for key in tries:
                            if g is None:
                                g = mgeo.get(key)
                        p['geo'] = g
                        p['geo_from_master'] = bool(g)
                layouts.append({'part': lpart, 'name': lname, 'type': lroot.get('type', 'custom'),
                                'placeholders': phs, 'sha256': sha_bytes(z.read(lpart))})
            masters.append({'part': mpart, 'sha256': sha_bytes(z.read(mpart)), 'layouts': layouts})
        theme = read_theme(z)
        ct_defaults = {}
        if '[Content_Types].xml' in names:
            try:
                ctr = ET.fromstring(z.read('[Content_Types].xml'))
                for el in ctr:
                    tag = el.tag.split('}')[-1]
                    if tag == 'Default' and el.get('Extension') and el.get('ContentType'):
                        ct_defaults[el.get('Extension').lower()] = el.get('ContentType')
            except Exception:
                ct_defaults = {}
    layouts_all = [dict(l, master_part=m['part']) for m in masters for l in m['layouts']]
    return {'kind': 'pptx', 'name': path.name, 'source': str(path.name), 'sha256': sha_bytes(raw),
            'size': size, 'theme': theme, 'masters': masters, 'layouts': layouts_all,
            'ct_defaults': ct_defaults}


def _para_text(p):
    return ''.join(t.text or '' for t in p.findall('.//a:t', NS))


_DECK_CAP_RE = re.compile(r'^(?:Fig(?:ure)?\.?|图)\s*(\d{1,2})\s*[.:：\-–—]\s+(.{4,})$')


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
            for sp in spTree.findall('.//p:sp', NS):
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
                nm_low = nm.strip().lower()
                if ptype in ('ftr', 'sldNum', 'dt', 'hdr'):
                    continue
                if ph is None and re.search(r'footer|slide\s*number|page\s*number|date\s*placeholder', nm_low):
                    continue
                if ptype in ('title', 'ctrTitle') and not title:
                    title = ' '.join(ps)
                elif ptype == 'subTitle' and not subtitle:
                    subtitle = ' '.join(ps)
                elif ph is None and nm_low == 'title' and not title:
                    title = ' '.join(ps)
                elif ph is None and nm_low == 'subtitle' and not subtitle:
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
            for g in spTree.findall('.//p:graphicFrame', NS):
                tbl = g.find('.//a:tbl', NS)
                if tbl is not None and table is None:
                    rows = [[_para_text(tc).strip() for tc in tr.findall('a:tc', NS)] for tr in tbl.findall('a:tr', NS)]
                    if rows:
                        table = {'headers': rows[0], 'rows': rows[1:]}
            for pic in spTree.findall('.//p:pic', NS):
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
                if (0 < w < 24) or (0 < h < 24):
                    continue
                figures.append({'media_part': mpart, 'bytes': len(data), 'px_w': w, 'px_h': h, 'sha256': sha_bytes(data)})
            cap_paras = []
            for ptxt in paras:
                mc = _DECK_CAP_RE.match(ptxt)
                if mc:
                    cap_paras.append((int(mc.group(1)), mc.group(2).strip()))
            if figures and cap_paras:
                paras = [ptxt for ptxt in paras if not _DECK_CAP_RE.match(ptxt)]
            if captions and figures:
                for i, fg in enumerate(figures):
                    if i >= len(captions):
                        break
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
            if figures and cap_paras:
                for i, fg in enumerate(figures):
                    if fg.get('caption'):
                        continue
                    item = cap_paras[i] if i < len(cap_paras) else None
                    if item is None:
                        continue
                    fg['label'] = 'Fig. %d' % item[0]
                    fg['caption'] = item[1]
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


KNOWN_HEADINGS = {
    'abstract', 'summary', 'introduction', 'background', 'related work', 'methods', 'method',
    'methodology', 'materials and methods', 'experimental', 'experimental section', 'results',
    'results and discussion', 'discussion', 'conclusion', 'conclusions', 'limitations',
    'future work', 'references', 'bibliography', 'acknowledgements', 'acknowledgments',
    'acknowledgement', 'acknowledgment', 'appendix', 'supplementary information',
    'supplementary materials', 'data availability', 'author contributions', 'keywords',
    'highlights', 'funding', 'conflict of interest', 'competing interests'}
LIGATURES = {'\ufb00': 'ff', '\ufb01': 'fi', '\ufb02': 'fl', '\ufb03': 'ffi', '\ufb04': 'ffl',
             '\ufb05': 'st', '\ufb06': 'st', '\u00ad': '', '\u2010': '-', '\u2011': '-'}


def clean_extracted_text(text):
    t = str(text or '')
    t = ''.join(ch for ch in t if ch in '\n\t\r' or (0x20 <= ord(ch) <= 0xD7FF) or (0xE000 <= ord(ch) <= 0xFFFD) or ord(ch) >= 0x10000)
    t = t.replace('\ufeff', '')
    for k, v in LIGATURES.items():
        t = t.replace(k, v)
    t = t.replace('\x0c', '\n')
    t = re.sub(r'([A-Za-z])-\n([a-z])', r'\1\2', t)
    out = []
    for ln in t.splitlines():
        s = re.sub(r'[ \t]+', ' ', ln).strip()
        if not s or re.fullmatch(r'\d{1,4}', s):
            continue
        out.append(s)
    return '\n'.join(out)


def detect_heading(line):
    s = (line or '').strip()
    if not (2 <= len(s) <= 90) or s.endswith(('.', ',', ';')):
        return None
    if s[0] in '-*\u2022|>#' or '@' in s or 'http' in s.lower():
        return None
    core = s.rstrip(':').strip()
    low = re.sub(r'\s+', ' ', core.lower())
    if low in KNOWN_HEADINGS:
        return core, 2
    m = re.match(r'^(\d+(?:\.\d+)*)[.)]?\s+([A-Z][^.]{1,70})$', core)
    if m and len(m.group(2).split()) <= 10 and not re.search(r'\d{3,}', m.group(2)):
        return m.group(2).strip(), min(4, 1 + len(m.group(1).split('.')))
    if re.fullmatch(r'[A-Z][A-Z0-9 &,/()-]{2,60}', core) and sum(c.isalpha() for c in core) >= 3 and len(core.split()) <= 8:
        return core, 2
    return None


def _detect_plain_sections(text):
    lines = [ln.strip() for ln in text.splitlines()]
    heads = []
    for i, ln in enumerate(lines):
        h = detect_heading(ln)
        if h:
            heads.append((i, h[0], h[1]))
    if len(heads) < 2:
        return None
    preamble = [ln for ln in lines[:heads[0][0]] if ln]
    secs = []
    for k, (ln_i, title, level) in enumerate(heads):
        stop = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        body = ' '.join(ln for ln in lines[ln_i + 1:stop] if ln)
        secs.append({'id': 'sec-%d' % (len(secs) + 1), 'title': title, 'level': level,
                     'text': re.sub(r'\s+', ' ', body).strip()})
    return preamble, secs


def parse_paper_text(text, name='paper'):
    has_md = bool(re.search(r'(?m)^#{1,6}\s+', text or ''))
    title, subtitle, detected = '', '', False
    sections = []
    if not has_md:
        text = clean_extracted_text(text)
        det = _detect_plain_sections(text)
        if det is not None:
            preamble, sections = det
            detected = True
            if preamble:
                title = preamble[0][:200]
                for ln in preamble[1:4]:
                    if 2 <= len(ln) <= 120 and not re.search(r'@|\d{3,}', ln):
                        subtitle = ln[:120]
                        break
    if not detected:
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
        if 'lines' in s:
            s['text'] = re.sub(r'\s+', ' ', ' '.join(s.pop('lines'))).strip()
    if has_md:
        h1 = [s for s in sections if s.get('level') == 1]
        if h1:
            title = h1[0]['title']
    return {'name': name, 'text': text, 'flat': re.sub(r'\s+', ' ', text), 'sha256': sha_bytes(text.encode('utf8')),
            'sections': sections, 'title': title, 'subtitle': subtitle,
            'headings_detected': bool(has_md or detected)}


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
    if not isinstance(spec, dict):
        spec = {}
    size = spec.get('slide_size') or spec.get('size') or {'w': 13.333, 'h': 7.5}
    if isinstance(size, str):
        size = {'4:3': {'w': 10.0, 'h': 7.5}, '16:9': {'w': 13.333, 'h': 7.5}}.get(size.strip(), {'w': 13.333, 'h': 7.5})
    if not isinstance(size, dict):
        size = {'w': 13.333, 'h': 7.5}
    size = {'w': float(size.get('w', 13.333)), 'h': float(size.get('h', 7.5))}
    if size['w'] <= 0 or size['h'] <= 0:
        size = {'w': 13.333, 'h': 7.5}
    th = {'major_font': DEFAULT_THEME['major_font'], 'minor_font': DEFAULT_THEME['minor_font'],
          'major_ea': '', 'minor_ea': '', 'colors': dict(DEFAULT_THEME['colors'])}
    ts = spec.get('theme') or {}
    th['major_font'] = ts.get('major_font') or ts.get('major') or th['major_font']
    th['minor_font'] = ts.get('minor_font') or ts.get('minor') or th['minor_font']
    th['major_ea'] = ts.get('major_ea') or ts.get('ea_font') or ''
    th['minor_ea'] = ts.get('minor_ea') or ts.get('ea_font') or ''
    user_colors = {}
    for k, v in (ts.get('colors') or {}).items():
        user_colors[str(k)] = str(v).lstrip('#').upper()
    for k, v in user_colors.items():
        th['colors'][k] = v
    th['colors']['bg1'] = user_colors.get('bg1') or user_colors.get('lt1') or th['colors'].get('bg1') or 'FFFFFF'
    th['colors']['tx1'] = user_colors.get('tx1') or user_colors.get('dk1') or th['colors'].get('tx1') or '1F2933'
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
    if path.suffix.lower() in ('.pptx', '.potx'):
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


def _pdf_filter_names(head):
    ms = list(re.finditer(rb'/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)', head or b''))
    if not ms:
        return []
    try:
        body = ms[-1].group(1)
        return [x.decode('latin-1') for x in re.findall(rb'/([A-Za-z0-9]+)', body)]
    except Exception:
        return []


def _pdf_lzw_decode(data):
    out = bytearray()
    table = [bytes([i]) for i in range(256)] + [None, None]
    buf = nbits = 0
    code_len = 9
    prev = None
    for byte in data:
        buf = (buf << 8) | byte
        nbits += 8
        while nbits >= code_len:
            nbits -= code_len
            code = (buf >> nbits) & ((1 << code_len) - 1)
            buf &= (1 << nbits) - 1 if nbits else 0
            if code == 256:
                table = table[:258]
                code_len = 9
                prev = None
                continue
            if code == 257:
                return bytes(out)
            if prev is None:
                if code >= len(table) or table[code] is None:
                    return None
                entry = table[code]
            elif code < len(table) and table[code] is not None:
                entry = table[code]
                table.append(prev + entry[:1])
            elif code == len(table):
                entry = prev + prev[:1]
                table.append(entry)
            else:
                return None
            out.extend(entry)
            prev = entry
            if len(table) + 1 >= (1 << code_len) and code_len < 12:
                code_len += 1
    return bytes(out)


def _pdf_decode_stream(raw, filters):
    data = bytes(raw)
    for f in filters or []:
        try:
            if f in ('ASCII85Decode', 'A85'):
                s = re.sub(rb'\s+', b'', data)
                if s.startswith(b'<~'):
                    s = s[2:]
                if s.endswith(b'~>'):
                    s = s[:-2]
                data = base64.a85decode(s)
            elif f in ('ASCIIHexDecode', 'AHx'):
                h = re.sub(rb'[^0-9A-Fa-f]', b'', data.split(b'>')[0])
                if len(h) % 2:
                    h += b'0'
                data = bytes.fromhex(h.decode('ascii'))
            elif f in ('FlateDecode', 'Fl'):
                try:
                    data = zlib.decompress(data)
                except Exception:
                    data = zlib.decompressobj().decompress(data)
            elif f in ('RunLengthDecode', 'RL'):
                dec, i = bytearray(), 0
                while i < len(data):
                    n = data[i]
                    i += 1
                    if n == 128:
                        break
                    if n < 128:
                        dec.extend(data[i:i + n + 1])
                        i += n + 1
                    elif i < len(data):
                        dec.extend(bytes([data[i]]) * (257 - n))
                        i += 1
                data = bytes(dec)
            elif f in ('LZWDecode', 'LZW'):
                dec = _pdf_lzw_decode(data)
                if dec is None:
                    return None
                data = dec
            elif f in ('DCTDecode', 'DCT', 'JPXDecode', 'CCITTFaxDecode', 'JBIG2Decode'):
                break
            else:
                break
        except Exception:
            return None
    return data


def _pdf_streams(data):
    out = []
    for m in re.finditer(rb'stream\r?\n', data):
        start = m.end()
        end = data.find(b'endstream', start)
        if end < 0:
            continue
        raw = data[start:end]
        if raw.endswith(b'\r\n'):
            raw = raw[:-2]
        elif raw.endswith(b'\n') or raw.endswith(b'\r'):
            raw = raw[:-1]
        if not raw or len(raw) > 8 * 1024 * 1024:
            continue
        head = data[max(0, m.start() - 1500):m.start()]
        txt = _pdf_decode_stream(raw, _pdf_filter_names(head))
        if txt is None:
            continue
        out.append(txt)
    return out


def _parse_cmap(txt):
    mp = {}
    for m in re.finditer(rb'beginbfchar(.*?)endbfchar', txt, re.S):
        for a, b in re.findall(rb'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', m.group(1)):
            try:
                mp[int(a, 16)] = bytes.fromhex(b.decode('ascii')).decode('utf-16-be', 'ignore')
            except Exception:
                pass
    for m in re.finditer(rb'beginbfrange(.*?)endbfrange', txt, re.S):
        for a, b, c in re.findall(rb'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', m.group(1)):
            try:
                lo, hi, base = int(a, 16), int(b, 16), int(c, 16)
                if hi - lo > 65535 or len(c) > 8:
                    continue
                for k in range(hi - lo + 1):
                    mp[lo + k] = chr(base + k) if base + k < 0x110000 else ''
            except Exception:
                pass
    return mp


def _pdf_unescape(s):
    out, i, n = bytearray(), 0, len(s)
    stable = {0x6e: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}
    while i < n:
        c = s[i]
        if c == 0x5c and i + 1 < n:
            nx = s[i + 1]
            if nx in stable:
                out.append(stable[nx])
                i += 2
                continue
            if 0x30 <= nx <= 0x37:
                j, octs = i + 1, b''
                while j < n and len(octs) < 3 and 0x30 <= s[j] <= 0x37:
                    octs += bytes([s[j]])
                    j += 1
                out.append(int(octs, 8) & 0xff)
                i = j
                continue
            if nx in (0x0a, 0x0d):
                i += 2
                if nx == 0x0d and i < n and s[i] == 0x0a:
                    i += 1
                continue
            out.append(nx)
            i += 2
            continue
        out.append(c)
        i += 1
    return bytes(out)


def _pdf_tokens(txt):
    i, n = 0, len(txt)
    stops = b' \t\r\n\f\x00/[]<>(){}%'
    while i < n:
        c = txt[i]
        if c in b' \t\r\n\f\x00':
            i += 1
            continue
        if c == 0x25:
            j = txt.find(b'\n', i)
            i = n if j < 0 else j + 1
            continue
        if c == 0x28:
            j, depth = i + 1, 1
            while j < n and depth:
                ch = txt[j]
                if ch == 0x5c:
                    j += 2
                    continue
                if ch == 0x28:
                    depth += 1
                elif ch == 0x29:
                    depth -= 1
                j += 1
            yield ('str', _pdf_unescape(txt[i + 1:j - 1]))
            i = j
            continue
        if c == 0x3c:
            if txt[i + 1:i + 2] == b'<':
                yield ('op', '<<')
                i += 2
                continue
            j = txt.find(b'>', i)
            if j < 0:
                break
            hx = re.sub(rb'[^0-9A-Fa-f]', b'', txt[i + 1:j])
            if len(hx) % 2:
                hx += b'0'
            try:
                yield ('str', bytes.fromhex(hx.decode('ascii')))
            except Exception:
                pass
            i = j + 1
            continue
        if c == 0x3e and txt[i + 1:i + 2] == b'>':
            yield ('op', '>>')
            i += 2
            continue
        if c == 0x5b:
            yield ('op', '[')
            i += 1
            continue
        if c == 0x5d:
            yield ('op', ']')
            i += 1
            continue
        if c == 0x2f:
            j = i + 1
            while j < n and txt[j] not in stops:
                j += 1
            yield ('name', txt[i + 1:j])
            i = j
            continue
        j = i
        while j < n and txt[j] not in stops:
            j += 1
        if j == i:
            i += 1
            continue
        tok = txt[i:j]
        if re.fullmatch(rb'[+-]?(?:\d+\.?\d*|\.\d+)', tok):
            yield ('num', float(tok))
        else:
            yield ('op', tok.decode('latin-1'))
        i = j


def _pdf_extract_text(stream_txt, cmap):
    out, stack, in_array, arr = [], [], False, []
    last_tm = [None]

    def decode(b):
        if b[:2] == b'\xfe\xff':
            return b[2:].decode('utf-16-be', 'ignore')
        if cmap:
            if max(cmap) > 255:
                if len(b) % 2 == 0:
                    s = ''.join(cmap.get((b[k] << 8) | b[k + 1], '') for k in range(0, len(b), 2))
                    if len(s) >= max(1, len(b) // 4):
                        return s
                s = ''.join(cmap.get(x, chr(x) if 32 <= x < 127 else '') for x in b)
                if s:
                    return s
            else:
                s = ''.join(cmap.get(x, chr(x) if 32 <= x < 127 else '') for x in b)
                if s:
                    return s
        if len(b) >= 2 and b.count(0) > len(b) // 3:
            return b.decode('utf-16-be', 'ignore')
        try:
            return b.decode('cp1252')
        except Exception:
            return b.decode('latin-1')

    for kind, val in _pdf_tokens(stream_txt):
        if kind == 'op':
            if val == '[':
                in_array, arr = True, []
                continue
            if val == ']':
                in_array = False
                stack.append(('arr', arr))
                arr = []
                continue
            if val == 'Tj' or val in ("'", '"'):
                if val in ("'", '"'):
                    out.append('\n')
                if stack and stack[-1][0] == 'str':
                    out.append(decode(stack[-1][1]))
            elif val == 'TJ':
                parts = stack[-1][1] if stack and stack[-1][0] == 'arr' else []
                buf = []
                for k, item in parts:
                    if k == 'str':
                        buf.append(decode(item))
                    elif k == 'num' and item < -180:
                        buf.append(' ')
                out.append(''.join(buf))
            elif val in ('Td', 'TD', 'T*', 'Tm', 'ET'):
                nums = [v for k, v in stack if k == 'num']
                if val == 'Td' and len(nums) >= 2:
                    out.append('\n' if abs(nums[-1]) > 0.5 else (' ' if nums[-2] > 0.1 else ''))
                elif val in ('TD', 'T*'):
                    out.append('\n')
                elif val == 'Tm' and len(nums) >= 6:
                    cur = (nums[-1], nums[-2])
                    if last_tm[0] is not None:
                        out.append('\n' if abs(cur[0] - last_tm[0][0]) > 0.5 else (' ' if abs(cur[1] - last_tm[0][1]) > 0.5 else ''))
                    last_tm[0] = cur
                elif val == 'ET':
                    out.append('\n')
            stack = []
            continue
        if in_array:
            if kind in ('str', 'num'):
                arr.append((kind, val))
            continue
        stack.append((kind, val))
        if len(stack) > 48:
            stack = stack[-12:]
    return ''.join(out)


def redact_private(text):
    t = str(text or '')
    t = re.sub(r'[A-Za-z0-9_+-]+@[\w-]+\.[\w.-]+', '[email]', t)
    t = re.sub(r'(?i)\b(?:github_pat_\w+|ghp_\w+|sk-[a-zA-Z0-9_-]{19,})\b', '[token]', t)
    t = re.sub(r'(?i)\b(TOKEN|PASSWORD)\s*=\s*\S+', r'\1=[redacted]', t)
    t = re.sub(r'(?i)(?<![a-z])[a-z]:\\[\w.]+\\', lambda m: '[path]' + chr(92), t)
    return t


def _png_encode(w, h, data, channels=3):
    def chunk(tag, d):
        return struct.pack('>I', len(d)) + tag + d + struct.pack('>I', zlib.crc32(tag + d) & 0xffffffff)
    row = w * channels
    raw = b''.join(b'\x00' + data[y * row:(y + 1) * row] for y in range(h))
    ct = 2 if channels == 3 else 0
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, ct, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def _png_unfilter(data, w, h, ch):
    stride = w * ch
    out = bytearray()
    prev = bytearray(stride)
    pos = 0
    for _ in range(h):
        if pos + 1 + stride > len(data):
            break
        ft = data[pos]
        pos += 1
        row = bytearray(data[pos:pos + stride])
        pos += stride
        if ft == 1:
            for i in range(ch, stride):
                row[i] = (row[i] + row[i - ch]) & 255
        elif ft == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                left = row[i - ch] if i >= ch else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                am = row[i - ch] if i >= ch else 0
                bm = prev[i]
                cm = prev[i - ch] if i >= ch else 0
                pa = abs(bm - cm); pb = abs(am - cm); pc = abs(am + bm - 2 * cm)
                pr = am if (pa <= pb and pa <= pc) else (bm if pb <= pc else cm)
                row[i] = (row[i] + pr) & 255
        out.extend(row)
        prev = row
    return bytes(out)


def _pdf_images(data, max_images=12, min_w=120, min_h=80):
    out = []
    seen = set()
    for m in re.finditer(rb'/Subtype\s*/Image', data):
        pos = m.start()
        stream_at = data.find(b'stream', pos, pos + 1600)
        if stream_at < 0:
            continue
        ds = data.rfind(b'<<', max(0, pos - 1200), pos)
        head = data[ds if ds >= 0 else max(0, pos - 1200):stream_at]
        wm = re.search(rb'/Width\s+(\d+)', head)
        hm = re.search(rb'/Height\s+(\d+)', head)
        if not (wm and hm):
            continue
        W, H = int(wm.group(1)), int(hm.group(1))
        if W < min_w or H < min_h:
            continue
        filters = _pdf_filter_names(head)
        f = ' '.join(filters)
        start = stream_at + 6
        if data[start:start + 2] == b'\r\n':
            start += 2
        elif data[start:start + 1] in (b'\n', b'\r'):
            start += 1
        exact = False
        ln = re.search(rb'/Length\s+(\d+)(?!\s*\d+\s+R)', head)
        if ln:
            end = start + int(ln.group(1))
            if end <= len(data) and b'endstream' in data[end:end + 32]:
                exact = True
            else:
                e = data.find(b'endstream', start)
                end = e if e > 0 else len(data)
        else:
            e = data.find(b'endstream', start)
            end = e if e > 0 else len(data)
        raw = data[start:end]
        if not exact:
            if raw.endswith(b'\r\n'):
                raw = raw[:-2]
            elif raw.endswith(b'\n') or raw.endswith(b'\r'):
                raw = raw[:-1]
        if not raw:
            continue
        img, ext = None, None
        dec = _pdf_decode_stream(raw, filters)
        if dec is None:
            dec = raw
        if (('DCTDecode' in f) and dec[:2] == b'\xff\xd8') or ((not filters) and dec[:2] == b'\xff\xd8'):
            img, ext = dec, 'jpeg'
        elif 'FlateDecode' in f or 'LZWDecode' in f or 'RunLengthDecode' in f:
            cs = re.search(rb'/ColorSpace\s*(/\w+|\[[^\]]*\])', head)
            cs = cs.group(1) if cs else b''
            ch = 3 if (b'RGB' in cs) else (1 if b'DeviceGray' in cs else 0)
            bpc = re.search(rb'/BitsPerComponent\s+(\d+)', head)
            bits = int(bpc.group(1)) if bpc else 8
            if ch and bits == 8:
                if b'/DecodeParms' in head:
                    if len(dec) >= H * (W * ch + 1):
                        dec = _png_unfilter(dec, W, H, ch)
                if len(dec) >= W * H * ch:
                    img, ext = _png_encode(W, H, dec[:W * H * ch], ch), 'png'
        if img is None:
            continue
        sha = sha_bytes(img)
        if sha in seen:
            continue
        seen.add(sha)
        out.append({'bytes': img, 'ext': ext, 'px_w': W, 'px_h': H, 'order': pos})
        if len(out) >= max_images:
            break
    return out


_FIG_CAP_RE = re.compile(r'(?i)^\s*(?:figure|fig\.?|图)\s*(\d{1,2})\s*[.:：–—-]\s+(.{4,240})$')


def _pdf_figures(text, images):
    caps = []
    lines = [ln.strip() for ln in (text or '').splitlines()]
    for i, ln in enumerate(lines):
        m = _FIG_CAP_RE.match(ln)
        if not m:
            continue
        cap = m.group(2).strip()
        for nxt in lines[i + 1:i + 3]:
            if not nxt or _FIG_CAP_RE.match(nxt) or detect_heading(nxt) or cap.endswith('.') or len(cap) + len(nxt) > 240:
                break
            cap = cap + ' ' + nxt
        caps.append({'num': int(m.group(1)), 'caption': cap})
    figs = []
    used = set()
    if not images or not caps:
        return figs
    for k, img in enumerate(images):
        if k >= len(caps):
            break
        c = caps[k]
        if c['num'] in used:
            continue
        used.add(c['num'])
        figs.append({'label': 'Fig. %d' % c['num'], 'caption': c['caption'], 'ext': img['ext'],
                     'bytes': img['bytes'], 'px_w': img['px_w'], 'px_h': img['px_h']})
    return figs


def _pdf_looks_like_content(s):
    if not s or len(s) > 4 * 1024 * 1024:
        return False
    sample = s[:4096]
    good = sum(1 for b in sample if 9 <= b <= 13 or b >= 32)
    return good >= len(sample) * 0.85


def extract_pdf_text(data):
    if not data[:5].startswith(b'%PDF'):
        return {'format': 'pdf', 'method': 'none', 'text': '', 'chars': 0, 'streams': 0}
    streams = _pdf_streams(data)
    cmap = {}
    for s in streams:
        if b'beginbfchar' in s or b'beginbfrange' in s:
            cmap.update(_parse_cmap(s))
    chunks = []
    for s in streams:
        if b'beginbfchar' in s or b'beginbfrange' in s:
            continue
        if b'BT' in s and (b'Tj' in s or b'TJ' in s) and _pdf_looks_like_content(s):
            chunks.append(_pdf_extract_text(s, cmap))
    text = clean_extracted_text('\n'.join(chunks))
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{2,}', '\n', text)
    text = re.sub(r'[ \t]{2,}', ' ', text).strip()
    if len(text) > 400000:
        text = text[:400000]
    images = _pdf_images(data)
    figs = _pdf_figures(text, images)
    return {'format': 'pdf', 'method': 'stream_text_decode', 'text': text, 'chars': len(text),
            'streams': len(streams), 'images_total': len(images), 'figures': figs}


def extract_docx_text(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if 'word/document.xml' not in z.namelist():
                return None
            root = ET.fromstring(z.read('word/document.xml'))
            w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
            paras = []
            for p in root.iter(w + 'p'):
                txt = ''.join(t.text or '' for t in p.iter(w + 't'))
                if txt.strip():
                    paras.append(txt.strip())
            text = '\n'.join(paras)
            return {'format': 'docx', 'method': 'ooxml_document_text', 'text': text, 'chars': len(text)}
    except Exception:
        return None


def extract_paper_bytes(data, name='paper'):
    data = bytes(data or b'')
    if data[:5].startswith(b'%PDF'):
        r = extract_pdf_text(data)
        return r if r['chars'] else {'format': 'pdf', 'method': 'none', 'text': '', 'chars': 0}
    if data[:2] == b'PK':
        r = extract_docx_text(data)
        if r is not None:
            return r
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'utf-16', 'latin-1'):
        if enc == 'utf-16' and not data.startswith((b'\xff\xfe', b'\xfe\xff')):
            continue
        try:
            text = data.decode(enc).replace('\r\n', '\n').replace('\r', '\n')
            if enc != 'utf-16' and '\x00' in text:
                continue
            if text.count('\ufffd') > max(4, len(text) // 50):
                continue
            head = text[:4000]
            ctrl = sum(1 for ch in head if ord(ch) < 32 and ch not in '\n\t\r')
            if head and ctrl > max(4, len(head) // 25):
                continue
            return {'format': 'text', 'method': 'decode:' + enc, 'text': text, 'chars': len(text)}
        except Exception:
            continue
    return {'format': 'text', 'method': 'none', 'text': '', 'chars': 0}



def ensure_paper_sections(paper):
    secs = paper.get('sections') or []
    if len(secs) > 1 or paper.get('flat', '').count(' ') < 30:
        return paper
    text = paper.get('text') or ''
    paras = [p.strip() for p in re.split(r'\n\s*\n|\n', text) if p.strip()]
    if len(paras) < 3:
        paras = [p.strip() for p in re.split(r'(?<=[.!?\u3002\uff01\uff1f])\s+', paper.get('flat', '')) if p.strip()]
    if len(paras) < 2:
        return paper
    total = sum(len(p) for p in paras)
    n = min(6, max(2, int(total / 600) + 1))
    size = max(1, (len(paras) + n - 1) // n)
    out = []
    for i in range(0, len(paras), size):
        chunk = ' '.join(paras[i:i + size])
        out.append({'id': 'sec-%d' % (len(out) + 1), 'title': 'Section %d' % (len(out) + 1), 'level': 2, 'text': chunk})
    paper = dict(paper)
    paper['sections'] = out
    paper['synthetic'] = True
    return paper
