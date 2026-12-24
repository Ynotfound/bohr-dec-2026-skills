"""Independent deck analyzer, V-checks and verifier for slides-template (stdlib only)."""
import zipfile, posixpath, re, json
from pathlib import Path
import xml.etree.ElementTree as ET
import st_core as C
import st_fit as F

NS = C.NS
NS_R = C.NS_R
NUM_UNIT_RE = re.compile(r'(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(%|\u00b0C|\u00b5m|\u03bcm|nm|mm|cm|min|mM|ppm|mW|mV|mA|mg|mL|eV|kWh|\bh\b|\bs\b|\bK\b|\bV\b|\bW\b|\bM\b|\bg\b|\bL\b|\bx\b)')
REF_RE = re.compile(r'(?i)(?:\bFig(?:ure)?s?\.?\s*|\bTable\s*|\u56fe\s*|\u8868\s*)(\d+)')


def slide_parts(z):
    pres = ET.fromstring(z.read('ppt/presentation.xml'))
    prels = C._rels_map(z, 'ppt/presentation.xml')
    out = []
    for sid in pres.findall('p:sldIdLst/p:sldId', NS):
        rid = sid.get(NS_R + 'id')
        if rid in prels:
            out.append(C._resolve('ppt/presentation.xml', prels[rid][1]))
    return out


def _sp_info(sp, ph_map, master_geo):
    ph = sp.find('p:nvSpPr/p:nvPr/p:ph', NS)
    ph_type = ph.get('type', 'obj') if ph is not None else None
    ph_idx = ph.get('idx', '0') if ph is not None else None
    xfrm = sp.find('p:spPr/a:xfrm', NS)
    box, explicit = None, False
    if xfrm is not None:
        off, ext = xfrm.find('a:off', NS), xfrm.find('a:ext', NS)
        if off is not None and ext is not None:
            box = {'x': C.emu_to_in(off.get('x')), 'y': C.emu_to_in(off.get('y')),
                   'w': C.emu_to_in(ext.get('cx')), 'h': C.emu_to_in(ext.get('cy'))}
            explicit = True
    inherited, missing = False, False
    key = None
    if ph is not None:
        key = ph_idx if str(ph_idx) not in ('0', '') else ph_type
        if box is None:
            g = ph_map.get(key)
            if g:
                box = dict(g)
                inherited = True
            else:
                g = master_geo.get((ph_type, ph_idx))
                if g:
                    box = dict(g)
                else:
                    missing = True
    cn = sp.find('p:nvSpPr/p:cNvPr', NS)
    name = cn.get('name', '') if cn is not None else ''
    tx = sp.find('p:txBody', NS)
    paras, sizes, colors, fonts = [], [], set(), set()
    has_field = False
    if tx is not None:
        for p in tx.findall('a:p', NS):
            txt = ''.join(t.text or '' for t in p.findall('.//a:t', NS))
            fld = p.find('a:fld', NS)
            if fld is not None and fld.get('type') == 'slidenum':
                has_field = True
            rpr = None
            for tag in ('a:r/a:rPr', 'a:fld/a:rPr', 'a:endParaRPr'):
                el = p.find(tag, NS)
                if el is not None:
                    rpr = el
                    break
            pt = int(rpr.get('sz')) / 100.0 if (rpr is not None and rpr.get('sz')) else None
            bold = any(str(r.get('b', '')).lower() in ('1', 'true') for r in p.findall('a:r/a:rPr', NS))
            if rpr is not None and str(rpr.get('b', '')).lower() in ('1', 'true'):
                bold = True
            if rpr is not None:
                col = rpr.find('a:solidFill/a:srgbClr', NS)
                if col is not None:
                    colors.add(col.get('val', '').upper())
                lat = rpr.find('a:latin', NS)
                if lat is not None and lat.get('typeface'):
                    fonts.add(lat.get('typeface'))
            if txt.strip() or fld is not None:
                paras.append({'text': txt, 'pt': pt, 'bold': bold})
                if pt:
                    sizes.append(pt)
    return {'name': name, 'ph_type': ph_type, 'ph_idx': ph_idx, 'ph_key': key, 'box': box, 'explicit': explicit,
            'inherited': inherited, 'missing_ph': missing, 'paras': paras, 'sizes': sizes,
            'colors': sorted(colors), 'fonts': sorted(fonts), 'has_field': has_field}


def analyze_pptx(path, template, constraints=None, roles=None, footer_text=None):
    path = Path(path)
    cons = constraints or {}
    ladder = template.get('ladder') or C.DEFAULT_LADDER
    min_body = float(cons.get('min_body', ladder.get('min_body', 12)))
    min_title = float(cons.get('min_title', ladder.get('min_title', 24)))
    min_ppi = float(cons.get('min_ppi', ladder.get('min_ppi', 120)))
    min_fig_h = float(cons.get('min_figure_height', ladder.get('min_figure_height', 2.0)))
    spacing = float(ladder.get('line_spacing', 1.18))
    res = {'file': path.name, 'bytes': path.stat().st_size, 'sha256': C.sha_file(path), 'errors': [],
           'slides': [], 'xml_errors': [], 'missing_content_types': []}
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad:
            res['errors'].append('bad_zip_entry:%s' % bad)
        names = z.namelist()
        nameset = set(names)
        for n in names:
            if n.endswith('.xml') or n.endswith('.rels'):
                try:
                    ET.fromstring(z.read(n))
                except Exception:
                    res['xml_errors'].append(n)
        ct = ET.fromstring(z.read('[Content_Types].xml'))
        cts = set((el.get('PartName') or '').lstrip('/') for el in ct if el.tag.endswith('Override'))
        defaults = {el.get('Extension').lower() for el in ct if el.tag.endswith('Default')}
        res['missing_content_types'] = [n for n in names if n not in cts and '.' in n and n.rsplit('.', 1)[-1].lower() not in defaults]
        tpl = C.parse_pptx_template(path)
        bg_col = F.normalize_hex(((tpl.get('theme') or {}).get('colors') or {}).get('bg1') or 'FFFFFF')
        res['theme'] = tpl['theme']
        res['size'] = tpl['size']
        layout_by_part = {l['part']: l for l in tpl['layouts']}
        master_geo = {}
        pres = ET.fromstring(z.read('ppt/presentation.xml'))
        prels = C._rels_map(z, 'ppt/presentation.xml')
        for mid in pres.findall('p:sldMasterIdLst/p:sldMasterId', NS):
            rid = mid.get(NS_R + 'id')
            if rid not in prels:
                continue
            mp = C._resolve('ppt/presentation.xml', prels[rid][1])
            if mp not in nameset:
                continue
            mr = ET.fromstring(z.read(mp))
            for p in C._ph_shapes(mr.find('.//p:cSld/p:spTree', NS), mp, z):
                if p['geo']:
                    master_geo[(p['type'], p['idx'])] = p['geo']
        theme_fonts = {tpl['theme'].get('major_font', ''), tpl['theme'].get('minor_font', '')}
        for i, spart in enumerate(slide_parts(z), 1):
            if spart not in nameset:
                res['errors'].append('missing_slide_part:%s' % spart)
                continue
            sroot = ET.fromstring(z.read(spart))
            srels = C._rels_map(z, spart)
            layout_part, notes_part = None, None
            for typ, tgt in srels.values():
                if typ == 'slideLayout' and layout_part is None:
                    layout_part = C._resolve(spart, tgt)
                if typ == 'notesSlide' and notes_part is None:
                    notes_part = C._resolve(spart, tgt)
            layout = layout_by_part.get(layout_part)
            ph_map = {}
            if layout is not None:
                for p in layout['placeholders']:
                    if p.get('geo'):
                        ph_map[p['idx'] if str(p['idx']) not in ('0', '') else p['type']] = p['geo']
            sl = {'index': i, 'part': spart, 'layout_part': layout_part, 'layout_name': layout['name'] if layout else None,
                  'layout_exists': layout is not None, 'role': (roles[i - 1] if roles and len(roles) >= i else None),
                  'inherited_placeholders': 0, 'explicit_placeholders': 0, 'missing_placeholders': [],
                  'overflow_boxes': [], 'below_floor': [], 'images': [], 'out_of_bounds': [], 'contrast_violations': [],
                  'font_mismatch': [], 'footer_present': False, 'slidenum_present': False, 'notes_present': False,
                  'notes_chars': 0, 'text_chars': 0, 'shapes': 0, 'title_box': None, 'footer_box': None, 'slidenum_box': None}
            spTree = sroot.find('.//p:cSld/p:spTree', NS)
            if spTree is None:
                spTree = sroot
            sw, sh = tpl['size']['w'], tpl['size']['h']
            for sp in spTree.findall('p:sp', NS):
                sl['shapes'] += 1
                info = _sp_info(sp, ph_map, master_geo)
                if info['ph_type'] is not None:
                    if info['inherited']:
                        sl['inherited_placeholders'] += 1
                    elif info['explicit']:
                        sl['explicit_placeholders'] += 1
                    if info['missing_ph']:
                        sl['missing_placeholders'].append(info['ph_key'])
                box = info['box']
                if box:
                    if box['x'] < -0.02 or box['y'] < -0.02 or box['x'] + box['w'] > sw + 0.03 or box['y'] + box['h'] > sh + 0.03:
                        sl['out_of_bounds'].append(info['name'])
                if info['ph_type'] in ('title', 'ctrTitle') and box:
                    sl['title_box'] = [round(box['x'], 3), round(box['y'], 3), round(box['w'], 3), round(box['h'], 3)]
                if info['ph_type'] == 'ftr':
                    sl['footer_present'] = True
                    if box:
                        sl['footer_box'] = [round(box['x'], 3), round(box['y'], 3), round(box['w'], 3), round(box['h'], 3)]
                if info['ph_type'] == 'sldNum' or info['has_field']:
                    sl['slidenum_present'] = True
                    if box:
                        sl['slidenum_box'] = [round(box['x'], 3), round(box['y'], 3), round(box['w'], 3), round(box['h'], 3)]
                texts = [p for p in info['paras'] if p['text'].strip()]
                if texts and 'footer' in info['name'].lower() and footer_text and any(footer_text in p['text'] for p in texts):
                    sl['footer_present'] = True
                if texts:
                    sl['text_chars'] += sum(len(p['text']) for p in texts)
                    for p in texts:
                        pt = p['pt'] or 18.0
                        if info['ph_type'] not in ('title', 'ctrTitle') and info['name'] not in ('Claim', 'Figure Caption', 'Table Cell', 'Footer', 'Slide Number'):
                            if pt < min_body - 1e-6:
                                sl['below_floor'].append({'name': info['name'], 'pt': pt, 'min': min_body})
                        if info['ph_type'] in ('title', 'ctrTitle') and pt < min_title - 1e-6:
                            sl['below_floor'].append({'name': info['name'], 'pt': pt, 'min': min_title})
                    if box and box['w'] > 0.1 and box['h'] > 0.1:
                        w_eff = max(0.15, box['w'] - 0.16) if info['name'] != 'Table Cell' else max(0.15, box['w'] - 0.1)
                        total = 0.0
                        for k, p in enumerate(texts):
                            pt = p['pt'] or 18.0
                            ln = F.wrap_lines(p['text'], w_eff, pt)
                            total += ln * pt * spacing / 72.0 + (0.35 * pt / 72.0 if k > 0 else 0.0)
                        if total > box['h'] + 0.05:
                            sl['overflow_boxes'].append({'name': info['name'], 'need_in': round(total, 3), 'have_in': round(box['h'], 3),
                                                         'text': texts[0]['text'][:40]})
                    for col in info['colors']:
                        cr = F.contrast_ratio(col, bg_col)
                        big = any((p['pt'] or 18.0) >= 18.0 - 1e-6 or (p.get('bold') and (p['pt'] or 18.0) >= 14.0 - 1e-6)
                                  for p in texts)
                        if cr < (3.0 if big else 4.5) - 1e-6:
                            sl['contrast_violations'].append({'name': info['name'], 'color': col, 'ratio': cr})
                    for f in info['fonts']:
                        if f not in theme_fonts and f not in ('Arial',):
                            sl['font_mismatch'].append({'name': info['name'], 'font': f})
            for pic in spTree.findall('p:pic', NS):
                sl['shapes'] += 1
                blip = pic.find('.//a:blip', NS)
                ext = pic.find('.//p:spPr/a:xfrm/a:ext', NS)
                off = pic.find('.//p:spPr/a:xfrm/a:off', NS)
                rid = blip.get(NS_R + 'embed') if blip is not None else None
                if ext is None or off is None or not rid or rid not in srels:
                    continue
                w, h = C.emu_to_in(ext.get('cx')), C.emu_to_in(ext.get('cy'))
                x, y = C.emu_to_in(off.get('x')), C.emu_to_in(off.get('y'))
                mpart = C._resolve(spart, srels[rid][1])
                img = {'part': mpart, 'box': [x, y, w, h], 'exists': mpart in nameset}
                if mpart in nameset:
                    data = z.read(mpart)
                    pw, ph = C.image_dims(data)
                    img.update({'px_w': pw, 'px_h': ph, 'sha256': C.sha_bytes(data), 'bytes': len(data)})
                    if pw > 0 and ph > 0 and w > 0 and h > 0:
                        aspect = pw / float(ph)
                        img['aspect_error'] = round(abs((w / h) - aspect) / aspect, 5)
                        img['ppi'] = round(pw / w, 1)
                        img['distorted'] = img['aspect_error'] > 0.02
                        img['low_ppi'] = img['ppi'] < min_ppi
                        img['small'] = h < min_fig_h
                sl['images'].append(img)
                if x < -0.02 or y < -0.02 or x + w > sw + 0.03 or y + h > sh + 0.03:
                    sl['out_of_bounds'].append('picture')
            if notes_part and notes_part in nameset:
                nr = ET.fromstring(z.read(notes_part))
                texts = []
                for sp in nr.findall('.//p:cSld/p:spTree/p:sp', NS):
                    ph = sp.find('p:nvSpPr/p:nvPr/p:ph', NS)
                    if ph is not None and ph.get('type') == 'body':
                        texts = [''.join(t.text or '' for t in p.findall('.//a:t', NS)) for p in sp.findall('.//a:p', NS)]
                joined = '\n'.join(texts).strip()
                sl['notes_chars'] = len(joined)
                sl['notes_present'] = bool(joined)
            res['slides'].append(sl)
    res.update(_summarize(res, min_body, min_title))
    return res


def _summarize(res, min_body, min_title):
    slides = res['slides']
    imgs = [im for s in slides for im in s['images']]
    by_role = {}
    for s in slides:
        by_role.setdefault(s.get('role') or 'unspecified', []).append(s)
    title_variants, footer_variants = 0, 0
    for role, group in by_role.items():
        tboxes = {tuple(s['title_box']) for s in group if s['title_box']}
        if len(tboxes) > 1:
            title_variants += len(tboxes) - 1
        fboxes = {tuple(s['footer_box']) for s in group if s['footer_box']}
        if len(fboxes) > 1:
            footer_variants += len(fboxes) - 1
    cons_roles = ('content', 'figure', 'table', 'summary', 'outline', 'two-col')
    footer_missing = [s['index'] for s in slides if (s.get('role') in cons_roles) and not s['footer_present']]
    slidenum_missing = [s['index'] for s in slides if not s['slidenum_present']]
    return {'summary': {
        'slides': len(slides), 'shapes': sum(s['shapes'] for s in slides),
        'inherited_placeholders': sum(s['inherited_placeholders'] for s in slides),
        'explicit_placeholders': sum(s['explicit_placeholders'] for s in slides),
        'missing_placeholders': sum(len(s['missing_placeholders']) for s in slides),
        'missing_layouts': sum(1 for s in slides if not s['layout_exists']),
        'overflow_boxes': sum(len(s['overflow_boxes']) for s in slides),
        'below_floor': sum(len(s['below_floor']) for s in slides),
        'distorted_images': sum(1 for im in imgs if im.get('distorted')),
        'low_ppi_images': sum(1 for im in imgs if im.get('low_ppi')),
        'small_images': sum(1 for im in imgs if im.get('small')),
        'images': len(imgs), 'image_missing': sum(1 for im in imgs if not im.get('exists')),
        'footer_missing': len(footer_missing), 'footer_missing_slides': footer_missing,
        'slidenum_missing': len(slidenum_missing),
        'notes_missing': sum(1 for s in slides if not s['notes_present']),
        'out_of_bounds': sum(len(s['out_of_bounds']) for s in slides),
        'contrast_violations': sum(len(s['contrast_violations']) for s in slides),
        'font_mismatch': sum(len(s['font_mismatch']) for s in slides),
        'title_geometry_variants': title_variants, 'footer_geometry_variants': footer_variants,
        'text_chars': sum(s['text_chars'] for s in slides), 'notes_chars': sum(s['notes_chars'] for s in slides),
        'error_count': len(res.get('errors', [])) + len(res.get('xml_errors', [])) + len(res.get('missing_content_types', []))}}


def _txt_files(out):
    for p in sorted(out.rglob('*')):
        if p.is_file() and p.suffix.lower() in ('.json', '.html', '.txt', '.md'):
            yield p


def _deck_texts(deck_path):
    texts = []
    with zipfile.ZipFile(deck_path) as z:
        for n in z.namelist():
            if n.endswith('.xml'):
                try:
                    texts.append(z.read(n).decode('utf8', 'replace'))
                except Exception:
                    pass
    return texts


def extract_numbers(text):
    out = []
    for m in NUM_UNIT_RE.finditer(text or ''):
        out.append((m.group(1) + ' ' + m.group(2)).strip())
    return out


def verify(outdir):
    out = Path(outdir)
    required = ['result.json', 'outline.json', 'layout_report.json', 'source_coverage.json', 'template_report.json',
                'figure_report.json', 'evidence_map.json', 'render_record.json', 'preview.html', 'deck.pptx']
    missing = [f for f in required if not (out / f).is_file()]
    if missing:
        return {'checks': [{'id': 'V00', 'name': 'required_files', 'pass': False, 'detail': 'missing: ' + ','.join(missing)}],
                'passed': 0, 'failed': 1, 'all_pass': False}
    checks = []

    def add(vid, name, ok, detail):
        checks.append({'id': vid, 'name': name, 'pass': bool(ok), 'detail': detail})

    result = C.load_json(out / 'result.json')
    outline = C.load_json(out / 'outline.json')
    layout_rep = C.load_json(out / 'layout_report.json')
    tpl_rep = C.load_json(out / 'template_report.json')
    fig_rep = C.load_json(out / 'figure_report.json')
    ev_map = C.load_json(out / 'evidence_map.json')
    render = C.load_json(out / 'render_record.json')
    naive = C.load_json(out / 'naive_comparison.json', default={})
    cov_rep = C.load_json(out / 'source_coverage.json', default=None)
    ladder = layout_rep.get('ladder') or C.DEFAULT_LADDER
    cons = layout_rep.get('constraints') or {}
    roles = [s.get('role') for s in outline.get('slides', [])]
    an = analyze_pptx(out / 'deck.pptx', {'ladder': ladder}, cons, roles=roles, footer_text=outline.get('footer'))
    sm = an['summary']
    slides = outline.get('slides', [])
    # V01 package integrity
    ok = not an['errors'] and not an['xml_errors'] and not an['missing_content_types'] and sm['error_count'] == 0
    add('V01', 'pptx_package_integrity', ok, {'errors': an['errors'], 'xml_errors': an['xml_errors'], 'missing_ct': an['missing_content_types']})
    # V02 structure
    ok = sm['slides'] == len(slides) and sm['slides'] >= 1 and sm['notes_missing'] == 0 and an['summary']['missing_layouts'] == 0
    add('V02', 'slides_notes_structure', ok, {'deck_slides': sm['slides'], 'outline_slides': len(slides), 'notes_missing': sm['notes_missing']})
    # V03 template inheritance
    dp = C.parse_pptx_template(out / 'deck.pptx')
    deck_layout_sha = {l['part']: l['sha256'] for l in dp['layouts']}
    tpl_layouts = {l['part']: l['sha256'] for l in tpl_rep.get('layouts', [])}
    tampered = [s['index'] for s in an['slides'] if s['layout_part'] not in tpl_layouts or deck_layout_sha.get(s['layout_part']) != tpl_layouts.get(s['layout_part'])]
    exp_inh = [s.get('inherited_placeholders') for s in layout_rep.get('slides', [])]
    got_inh = [s['inherited_placeholders'] for s in an['slides']]
    exact = len(exp_inh) == len(got_inh) and bool(exp_inh) and all(e is not None for e in exp_inh) and exp_inh == got_inh
    tpl_ph_total = sum(len(l.get('placeholders') or []) for l in tpl_rep.get('layouts', []))
    ok = (sm['missing_layouts'] == 0 and not tampered and exact
          and (sm['inherited_placeholders'] > 0 or tpl_ph_total == 0))
    add('V03', 'template_layout_inheritance', ok, {'inherited_placeholders': sm['inherited_placeholders'], 'slides': len(slides),
                                                   'expected_per_slide': exp_inh, 'recomputed_per_slide': got_inh,
                                                   'exact_match': exact, 'tampered_layout_slides': tampered,
                                                   'template_layouts': len(tpl_layouts), 'template_placeholders': tpl_ph_total})
    # V04 placeholder coverage
    gaps = layout_rep.get('placeholder_gaps', [])
    ok = sm['missing_placeholders'] == 0 and all(g.get('fallback') for g in gaps)
    add('V04', 'placeholder_coverage', ok, {'missing_placeholders': sm['missing_placeholders'], 'recorded_gaps': len(gaps)})
    # V05 text fit
    ok = sm['overflow_boxes'] == 0 and sm['below_floor'] == 0
    add('V05', 'text_fit_and_readability', ok, {'overflow_boxes': sm['overflow_boxes'], 'below_floor': sm['below_floor'],
                                                'shortened': len(layout_rep.get('shortened_texts', [])),
                                                'moved_to_notes': len(layout_rep.get('moved_to_notes', []))})
    # V06 figure integrity
    fig_shas = {f.get('sha256') for f in fig_rep.get('figures', [])}
    img_shas = {im.get('sha256') for im in [im for s in an['slides'] for im in s['images']]}
    flagged = fig_rep.get('figures', [])
    low_expected = sum(1 for f in flagged if f.get('low_ppi'))
    small_expected = sum(1 for f in flagged if f.get('small'))
    ok = (sm['distorted_images'] == 0 and sm['image_missing'] == 0 and img_shas <= fig_shas and
          sm['low_ppi_images'] == low_expected and sm['small_images'] == small_expected)
    add('V06', 'figure_aspect_and_resolution', ok, {'distorted': sm['distorted_images'], 'low_ppi': sm['low_ppi_images'],
                                                    'small': sm['small_images'], 'images': sm['images']})
    # V07 numbering and cross references
    all_text = ' '.join(' '.join([s.get('title') or ''] + [b if isinstance(b, str) else '' for b in (s.get('bullets') or [])]
                                  + [f.get('caption') or '' for f in (s.get('figures') or [])]) for s in slides)
    known_fig_nums = set()
    known_tab_nums = set()
    for f in fig_rep.get('figures', []):
        m = re.search(r'(\d+)', f.get('label') or '')
        if m:
            known_fig_nums.add(m.group(1))
    for t in fig_rep.get('tables', []):
        m = re.search(r'(\d+)', t.get('label') or '')
        if m:
            known_tab_nums.add(m.group(1))
    dangling = []
    for m in REF_RE.finditer(all_text):
        tok = m.group(0).lower()
        num = m.group(1)
        if ('fig' in tok or '\u56fe' in tok):
            if num not in known_fig_nums:
                dangling.append(m.group(0).strip())
        else:
            if num not in known_tab_nums:
                dangling.append(m.group(0).strip())
    ok = not dangling and not fig_rep.get('dangling_refs')
    add('V07', 'figure_numbering_crossrefs', ok, {'dangling_refs': sorted(set(dangling)), 'figures': sorted(known_fig_nums), 'tables': sorted(known_tab_nums)})
    # V08 batch consistency
    ok = (sm['title_geometry_variants'] == 0 and sm['footer_geometry_variants'] == 0 and sm['footer_missing'] == 0
          and sm['slidenum_missing'] == 0 and sm['out_of_bounds'] == 0)
    add('V08', 'batch_consistency', ok, {'title_variants': sm['title_geometry_variants'], 'footer_variants': sm['footer_geometry_variants'],
                                         'footer_missing': sm['footer_missing_slides'], 'slidenum_missing': sm['slidenum_missing'],
                                         'out_of_bounds': sm['out_of_bounds']})
    # V09 evidence map
    mat_path = out / 'material.txt'
    mat_text = mat_path.read_text('utf8') if mat_path.is_file() else None
    ev_slides = ev_map.get('slides', [])
    bad_ev = []
    quote_total, quote_ok, el_total, el_quotes, el_ok = 0, 0, 0, 0, 0
    for es in ev_slides:
        if not es.get('evidence'):
            bad_ev.append(es.get('slide_index'))
            continue
        for e in es['evidence']:
            if not e.get('locator'):
                bad_ev.append(es.get('slide_index'))
            if e.get('quote'):
                quote_total += 1
                hit = bool(mat_text) and e['quote'] in mat_text
                if hit:
                    quote_ok += 1
                elif mat_text is not None:
                    bad_ev.append(es.get('slide_index'))
        for el in es.get('elements') or []:
            el_total += 1
            if not el.get('locator'):
                bad_ev.append(es.get('slide_index'))
            if el.get('quote'):
                el_quotes += 1
                hit = bool(mat_text) and el['quote'] in mat_text
                if hit:
                    el_ok += 1
                elif mat_text is not None:
                    bad_ev.append(es.get('slide_index'))
    cov_ok = False
    cov_detail = {}
    if isinstance(cov_rep, dict):
        units = cov_rep.get('units') or []
        summ = cov_rep.get('summary') or {}
        recount = {'units_total': len(units),
                   'covered': sum(1 for u in units if u.get('status') == 'covered'),
                   'partial': sum(1 for u in units if u.get('status') == 'partial'),
                   'uncovered': sum(1 for u in units if u.get('status') == 'uncovered'),
                   'excluded': sum(1 for u in units if u.get('status') == 'excluded'),
                   'sentences_total': sum(int(u.get('sentences_total') or 0) for u in units),
                   'sentences_on_slides': sum(int(u.get('on_slides') or 0) for u in units),
                   'sentences_in_notes': sum(int(u.get('in_notes') or 0) for u in units)}
        rec_cov = result.get('source_coverage') or {}
        cov_ok = (cov_rep.get('case_id') == result.get('case_id')
                  and all(summ.get(k) == v for k, v in recount.items())
                  and sorted(str(x) for x in (summ.get('uncovered_units') or [])) ==
                  sorted(str(u.get('id')) for u in units if u.get('status') == 'uncovered')
                  and isinstance(rec_cov, dict) and rec_cov.get('file') == 'source_coverage.json'
                  and (rec_cov.get('summary') or {}).get('units_total') == len(units)
                  and (rec_cov.get('summary') or {}).get('uncovered_units') == (summ.get('uncovered_units') or [])
                  and len(ev_slides) == len(slides))
        cov_detail = {'units': len(units), 'unit_kind': cov_rep.get('unit_kind'), 'summary_match': cov_ok}
    else:
        cov_detail = {'file_missing': True}
    ok = (len(ev_slides) == len(slides) and el_total > 0 and not bad_ev
          and ev_map.get('case_id') == result.get('case_id') and cov_ok)
    add('V09', 'evidence_map_provenance', ok, {'slides_with_evidence': len(ev_slides), 'bad': sorted(set(bad_ev)),
                                               'quotes_total': quote_total, 'quotes_verified': quote_ok,
                                               'elements_total': el_total, 'element_quotes': el_quotes,
                                               'element_quotes_verified': el_ok, 'material_available': mat_text is not None,
                                               'coverage': cov_detail})
    # V10 numeric traceability
    nums = extract_numbers(all_text)
    traced, untraced = 0, []
    for n in nums:
        core = n.split()[0].replace(',', '')
        if mat_text is None:
            untraced.append(n)
        elif re.search(r'(?<![0-9.])' + re.escape(core) + r'(?![0-9])', mat_text.replace(',', '')):
            traced += 1
        else:
            untraced.append(n)
    rec = (result.get('metrics') or {}).get('numbers', {})
    ok = rec.get('total') == len(nums) and rec.get('traced') == traced and (rec.get('total') == 0 or rec.get('traced', 0) == traced) and sorted(rec.get('untraced', [])) == sorted(untraced)
    if mat_text is None:
        ok = rec.get('total') == len(nums) and rec.get('traced') is None
    add('V10', 'numeric_traceability', ok, {'total': len(nums), 'traced': traced, 'untraced': sorted(set(untraced))[:8], 'recorded': rec})
    # V11 theme contrast fonts
    th = tpl_rep.get('theme', {})
    theme_ok = (an['theme'].get('major_font') == th.get('major_font') and an['theme'].get('minor_font') == th.get('minor_font'))
    ok = theme_ok and sm['font_mismatch'] == 0 and sm['contrast_violations'] == 0
    add('V11', 'theme_fonts_contrast', ok, {'theme_match': theme_ok, 'font_mismatch': sm['font_mismatch'], 'contrast_violations': sm['contrast_violations']})
    # V12 privacy
    hits = []
    for p in _txt_files(out):
        m = C.PRIV_RE.search(p.read_text('utf8', 'replace'))
        if m:
            hits.append(p.name)
    for blob in _deck_texts(out / 'deck.pptx'):
        m = C.PRIV_RE.search(blob)
        if m:
            hits.append('deck.pptx')
            break
    add('V12', 'output_privacy_scan', not hits, {'hits': sorted(set(hits))})
    # V13 render honesty
    pptx_sha = C.sha_file(out / 'deck.pptx')
    ok = render.get('pptx_sha256') == pptx_sha
    pdf_rec = render.get('pdf') or {}
    detail = {'mode': render.get('mode'), 'is_office_render': render.get('is_office_render'),
              'pptx_sha_match': render.get('pptx_sha256') == pptx_sha}
    if render.get('is_office_render'):
        ok = bool(pdf_rec.get('file')) and ok
        pdfp = out / pdf_rec.get('file', '')
        ok = ok and pdfp.is_file() and C.sha_file(pdfp) == pdf_rec.get('sha256')
    else:
        prev = out / 'preview.html'
        txt = prev.read_text('utf8', 'replace') if prev.is_file() else ''
        ok = ok and render.get('mode') in ('html_fallback', 'preview_pdf') and 'HTML fallback' in txt
        if render.get('mode') == 'preview_pdf':
            pdfp = out / (pdf_rec.get('file') or '')
            if pdfp.is_file():
                raw = pdfp.read_bytes()
                pages = len(re.findall(rb'/Type\s*/Page\b', raw))
                sha_ok = C.sha_file(pdfp) == pdf_rec.get('sha256')
                marker_ok = b'non-Office preview' in raw
                pages_ok = pages == sm['slides']
                ok = ok and sha_ok and marker_ok and pages_ok and not pdf_rec.get('office_render', False)
                detail.update({'pdf_sha_match': sha_ok, 'pdf_marker': marker_ok, 'pdf_pages': pages,
                               'pdf_pages_match': pages_ok})
            else:
                ok = False
                detail['pdf_missing'] = True
        elif pdf_rec:
            ok = False
            detail['pdf_unexpected'] = True
    add('V13', 'render_record_honesty', bool(ok), detail)
    # V14 result contract
    deliv = result.get('deliverables', {})
    bad_deliv = [k for k, v in deliv.items() if isinstance(v, dict) and v.get('file') and not (out / v['file']).is_file()]
    oc = result.get('output_contract') or {}
    unmapped = [f for f in oc.get('required_fields', []) if f not in result]
    ok = (result.get('case_id') == outline.get('case_id') and result.get('status') in ('complete', 'partial', 'needs_input')
          and not bad_deliv and not unmapped and isinstance(result.get('uncertainty'), list))
    add('V14', 'result_contract_and_case_id', ok, {'case_id': result.get('case_id'), 'status': result.get('status'),
                                                  'missing_deliverables': bad_deliv, 'unmapped_fields': unmapped})
    # V15 metrics consistency
    mm = result.get('metrics') or {}
    ok = (mm.get('slides') == sm['slides'] and mm.get('inherited_placeholders') == sm['inherited_placeholders']
          and mm.get('images') == sm['images'] and mm.get('footer_missing') == sm['footer_missing']
          and mm.get('overflow_boxes') == sm['overflow_boxes'] and mm.get('distorted_images') == sm['distorted_images'])
    add('V15', 'metrics_recomputed_consistency', ok, {'recorded': {k: mm.get(k) for k in ('slides', 'inherited_placeholders', 'images', 'footer_missing', 'overflow_boxes', 'distorted_images')},
                                                     'recomputed': {k: sm[k] for k in ('slides', 'inherited_placeholders', 'images', 'footer_missing', 'overflow_boxes', 'distorted_images')}})
    # V16 naive comparison
    ok = False
    detail = {'naive_present': False}
    nd = out / 'naive_deck.pptx'
    if nd.is_file() and naive:
        nan = analyze_pptx(nd, {'ladder': ladder}, cons, roles=roles, footer_text=outline.get('footer'))
        stored = (naive.get('naive') or {}).get('metrics') or {}
        keys = ('inherited_placeholders', 'overflow_boxes', 'distorted_images', 'footer_missing', 'below_floor')
        ok = all(stored.get(k) == nan['summary'][k] for k in keys) and (naive.get('naive') or {}).get('deck_sha256') == C.sha_file(nd)
        ok = ok and nan['summary']['distorted_images'] >= 0 and stored.get('slides') == nan['summary']['slides']
        detail = {'naive_present': True, 'stored': {k: stored.get(k) for k in keys}, 'recomputed': {k: nan['summary'][k] for k in keys}}
    add('V16', 'naive_baseline_recomputable', ok, detail)
    passed = sum(1 for c in checks if c['pass'])
    return {'checks': checks, 'passed': passed, 'failed': len(checks) - passed, 'all_pass': passed == len(checks)}
