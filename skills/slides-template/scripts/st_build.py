"""Deterministic OOXML writer, template package builder and HTML fallback preview (stdlib only)."""
import zipfile, posixpath, struct, zlib, base64, html, re
from pathlib import Path
import st_core as C

A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT_NS = 'http://schemas.openxmlformats.org/package/2006/content-types'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
GRP = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
       '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')


def esc(s):
    t = str(s)
    t = ''.join(ch for ch in t if ch in '\t\n\r' or (0x20 <= ord(ch) <= 0xD7FF) or (0xE000 <= ord(ch) <= 0xFFFD) or ord(ch) >= 0x10000)
    return html.escape(t, quote=True)


def xfrm(box):
    return '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>' % (
        C.in_to_emu(box['x']), C.in_to_emu(box['y']), C.in_to_emu(max(0.05, box['w'])), C.in_to_emu(max(0.05, box['h'])))


def rpr(pt, color, bold=False, font=None, tag='a:rPr', ea=None):
    s = '<%s lang="en-US" sz="%d" b="%d" dirty="0">' % (tag, int(round(pt * 100)), 1 if bold else 0)
    s += '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % C.normalize_hex(color)
    if font:
        s += '<a:latin typeface="%s"/><a:ea typeface="%s"/>' % (esc(font), esc(ea or font))
    return s + '</%s>' % tag


def txbody(paras, anchor='t', insets=True):
    ins = ' lIns="91440" tIns="45720" rIns="91440" bIns="45720"' if insets else ' lIns="45720" tIns="27432" rIns="45720" bIns="27432"'
    out = ['<p:txBody><a:bodyPr wrap="square"%s anchor="%s"><a:normAutofit/></a:bodyPr><a:lstStyle/>' % (ins, anchor)]
    for p in paras:
        algn = p.get('align', 'l')
        ppr = '<a:pPr algn="%s">' % algn
        if p.get('bullet'):
            ppr += '<a:buFont typeface="Arial"/><a:buChar char="\u2022"/>'
        else:
            ppr += '<a:buNone/>'
        ppr += '</a:pPr>'
        txt = p.get('text', '')
        run = '<a:r>%s<a:t>%s</a:t></a:r>' % (rpr(p.get('pt', 18), p.get('color', '000000'), p.get('bold', False), p.get('font'), ea=p.get('ea')), esc(txt))
        out.append('<a:p>%s%s</a:p>' % (ppr, run))
    out.append('</p:txBody>')
    return ''.join(out)


def sp_box(sid, name, box, paras, anchor='t', fill=None, line=None, insets=True):
    fill_xml = ('<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % C.normalize_hex(fill)) if fill else '<a:noFill/>'
    line_xml = ('<a:ln w="9525"><a:solidFill><a:srgbClr val="%s"/></a:solidFill></a:ln>' % C.normalize_hex(line)) if line else ''
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>%s%s</p:spPr>%s</p:sp>'
            % (sid, esc(name), xfrm(box), fill_xml, line_xml, txbody(paras, anchor, insets)))


def sp_rect(sid, name, box, fill):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="%s"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr>'
            '</p:sp>' % (sid, esc(name), xfrm(box), C.normalize_hex(fill)))


def _ph_open(sid, name, ptype, pidx):
    ph = '<p:ph type="%s"%s/>' % (ptype, '' if str(pidx) in ('0', '', 'None') else ' idx="%s"' % pidx)
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr>%s</p:nvPr></p:nvSpPr><p:spPr/>' % (sid, esc(name), ph))


def sp_ph(sid, name, ptype, pidx, paras, anchor='t'):
    return _ph_open(sid, name, ptype, pidx) + txbody(paras, anchor) + '</p:sp>'


def sp_num(sid, name, ptype, pidx, num, color, font, align='r', pt=10, ea=None):
    fld = ('<a:p><a:pPr algn="%s"/><a:fld id="{B4B3B1A0-0000-4000-8000-%012d}" type="slidenum">%s<a:t>%d</a:t></a:fld></a:p>'
           % (align, num, rpr(pt, color, False, font, ea=ea), num))
    return _ph_open(sid, name, ptype, pidx) + '<p:txBody><a:bodyPr wrap="square" anchor="ctr"/><a:lstStyle/>' + fld + '</p:txBody></p:sp>'


def sp_num_box(sid, name, box, num, color, font, align='r', pt=10, ea=None):
    fld = ('<a:p><a:pPr algn="%s"/><a:fld id="{B4B3B1A0-0000-4000-8000-%012d}" type="slidenum">%s<a:t>%d</a:t></a:fld></a:p>'
           % (align, num, rpr(pt, color, False, font, ea=ea), num))
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            '<p:txBody><a:bodyPr wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" anchor="b"><a:normAutofit/></a:bodyPr><a:lstStyle/>%s</p:txBody></p:sp>'
            % (sid, esc(name), xfrm(box), fld))


def pic_xml(sid, name, rid, box, descr=''):
    return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s" descr="%s"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
            '<p:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (sid, esc(name), esc(descr), rid, xfrm(box)))


def theme_xml(theme):
    order = ['dk1', 'lt1', 'dk2', 'lt2', 'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6', 'hlink', 'folHlink']
    d = dict(C.DEFAULT_THEME['colors'])
    d.update(theme.get('colors') or {})
    clr = ''.join('<a:%s><a:srgbClr val="%s"/></a:%s>' % (k, C.normalize_hex(d.get(k, '808080')), k) for k in order)
    major, minor = esc(theme.get('major_font', 'Calibri')), esc(theme.get('minor_font', 'Calibri'))
    major_ea = esc(theme.get('major_ea') or 'Microsoft YaHei')
    minor_ea = esc(theme.get('minor_ea') or 'Microsoft YaHei')
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    ln = '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    return (HEAD + '<a:theme xmlns:a="%s" name="st-theme"><a:themeElements><a:clrScheme name="st">%s</a:clrScheme>'
            '<a:fontScheme name="st"><a:majorFont><a:latin typeface="%s"/><a:ea typeface="%s"/><a:cs typeface=""/></a:majorFont>'
            '<a:minorFont><a:latin typeface="%s"/><a:ea typeface="%s"/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
            '<a:fmtScheme name="st"><a:fillStyleLst>%s%s%s</a:fillStyleLst><a:lnStyleLst>%s%s%s</a:lnStyleLst>'
            '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
            '<a:bgFillStyleLst>%s%s%s</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>' % (
                A_NS, clr, major, major_ea, minor, minor_ea, fill, fill, fill, ln, ln, ln, fill, fill, fill))


def layout_xml(layout, theme):
    ltype = {'title': 'title', 'section': 'secHead', 'content': 'obj', 'two-col': 'twoTxTwoObj', 'figure': 'obj', 'closing': 'titleOnly'}.get(layout.get('type', ''), 'obj')
    shapes = []
    sid = 2
    major, minor = theme.get('major_font', 'Calibri'), theme.get('minor_font', 'Calibri')
    dk = theme['colors'].get('tx1') or theme['colors'].get('dk1', '1F2933')
    for p in layout['placeholders']:
        t = p['type']
        geo = p.get('geo') or {'x': 0, 'y': 0, 'w': 1, 'h': 0.5}
        is_title = t in ('title', 'ctrTitle')
        pt = {'title': 32, 'ctrTitle': 36, 'subTitle': 18, 'body': 20, 'obj': 20, 'pic': 12, 'ftr': 10, 'sldNum': 10}.get(t, 18)
        font = major if is_title else minor
        ea_font = (theme.get('major_ea') or 'Microsoft YaHei') if is_title else (theme.get('minor_ea') or 'Microsoft YaHei')
        ph = '<p:ph type="%s"%s/>' % (t, '' if str(p.get('idx', '0')) in ('0', '') else ' idx="%s"' % p['idx'])
        algn = 'ctr' if t in ('ctrTitle', 'subTitle') else 'l'
        lst = ('<a:lstStyle><a:lvl1pPr algn="%s"><a:defRPr sz="%d"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
               '<a:latin typeface="%s"/><a:ea typeface="%s"/></a:defRPr></a:lvl1pPr></a:lstStyle>' % (algn, pt * 100, esc(font), esc(ea_font)))
        shapes.append('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>%s</p:nvPr></p:nvSpPr>'
                      '<p:spPr>%s</p:spPr><p:txBody><a:bodyPr wrap="square" anchor="%s"><a:normAutofit/></a:bodyPr>%s<a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
                      % (sid, esc(p.get('name') or ('%s Placeholder' % t)), ph, xfrm(geo), 'ctr' if t in ('ctrTitle', 'subTitle') else 't', lst))
        sid += 1
    return (HEAD + '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="%s" preserve="1"><p:cSld name="%s"><p:spTree>%s%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>' % (A_NS, R_NS, P_NS, ltype, esc(layout.get('name', 'Layout')), GRP, ''.join(shapes)))


def master_xml(size, layout_parts):
    ids = ''.join('<p:sldLayoutId id="%d" r:id="rId%d"/>' % (2147483649 + i, i + 1) for i in range(len(layout_parts)))
    return (HEAD + '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>'
            '<p:spTree>%s</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt1" tx2="dk1" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst>%s</p:sldLayoutIdLst></p:sldMaster>' % (A_NS, R_NS, P_NS, GRP, ids))


def rels_xml(entries):
    body = ''.join('<Relationship Id="%s" Type="%s/%s" Target="%s"/>' % (rid, REL_NS.replace('/package/2006/relationships', '/officeDocument/2006/relationships') if not typ.startswith('pkg:') else REL_NS, typ.replace('pkg:', ''), esc(tgt)) for rid, typ, tgt in entries)
    return HEAD + '<Relationships xmlns="%s">%s</Relationships>' % (REL_NS, body)


def template_package(template, template_path=None):
    parts = {}
    if template.get('kind') == 'pptx' and template_path:
        with zipfile.ZipFile(template_path) as z:
            keep_prefix = ('ppt/theme/', 'ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/media/')
            keep_exact = {'ppt/presProps.xml', 'ppt/viewProps.xml', 'ppt/tableStyles.xml', 'ppt/theme/theme1.xml'}
            for n in z.namelist():
                if n.endswith('/'):
                    continue
                if n.startswith(keep_prefix) or n in keep_exact:
                    if n.startswith('ppt/notesMasters/') or n.startswith('ppt/notesSlides/') or n.startswith('ppt/slides/'):
                        continue
                    parts[n] = z.read(n)
        layout_map = [(m['part'], [l['part'] for l in m['layouts']]) for m in template['masters']]
        # strip master rels pointing to dropped parts (notesSlides etc.) is unnecessary; layout rels kept intact
        for mp, lps in layout_map:
            for lp in lps:
                rp = posixpath.join(posixpath.dirname(lp), '_rels', posixpath.basename(lp) + '.rels')
                if rp not in parts:
                    parts[rp] = rels_xml([('rId1', 'slideMaster', '../slideMasters/%s' % posixpath.basename(mp))])
        mrels = {}
        for mp, lps in layout_map:
            entries = [('rId%d' % (i + 1), 'slideLayout', '../slideLayouts/%s' % posixpath.basename(lp)) for i, lp in enumerate(lps)]
            theme = [n for n in parts if n.startswith('ppt/theme/theme')]
            if theme:
                entries.append(('rId%d' % (len(lps) + 1), 'theme', '../theme/%s' % posixpath.basename(sorted(theme)[0])))
            mrp = posixpath.join('ppt/slideMasters/_rels', posixpath.basename(mp) + '.rels')
            if mrp not in parts:
                parts[mrp] = rels_xml(entries)
        # keep only layouts that belong to kept masters
        keep_layouts = set(lp for _, lps in layout_map for lp in lps)
        for n in list(parts):
            if n.startswith('ppt/slideLayouts/') and not n.endswith('.rels') and n not in keep_layouts:
                del parts[n]
        ct_defaults = dict(template.get('ct_defaults') or {})
        if not ct_defaults:
            try:
                raw_ct = z.read('[Content_Types].xml').decode('utf8', 'ignore')
                for m in re.finditer(r'<Default[^>]*Extension="([^"]+)"[^>]*ContentType="([^"]+)"', raw_ct):
                    ct_defaults[m.group(1).lower()] = m.group(2)
                for m in re.finditer(r'<Default[^>]*ContentType="([^"]+)"[^>]*Extension="([^"]+)"', raw_ct):
                    ct_defaults[m.group(2).lower()] = m.group(1)
            except Exception:
                pass
        return {'parts': parts, 'masters': layout_map, 'ct_defaults': ct_defaults,
                'theme_part': sorted(n for n in parts if n.startswith('ppt/theme/theme'))[0] if any(n.startswith('ppt/theme/theme') for n in parts) else 'ppt/theme/theme1.xml'}
    # synthetic from spec
    theme = template['theme']
    parts['ppt/theme/theme1.xml'] = theme_xml(theme)
    layouts = template['layouts']
    layout_parts = []
    for l in layouts:
        part = l['part']
        layout_parts.append(part)
        parts[part] = layout_xml(l, theme)
        parts[posixpath.join('ppt/slideLayouts/_rels', posixpath.basename(part) + '.rels')] = rels_xml([('rId1', 'slideMaster', '../slideMasters/slideMaster1.xml')])
    mpart = 'ppt/slideMasters/slideMaster1.xml'
    parts[mpart] = master_xml(template['size'], layout_parts)
    entries = [('rId%d' % (i + 1), 'slideLayout', '../slideLayouts/%s' % posixpath.basename(lp)) for i, lp in enumerate(layout_parts)]
    entries.append(('rId%d' % (len(layout_parts) + 1), 'theme', '../theme/theme1.xml'))
    parts['ppt/slideMasters/_rels/slideMaster1.xml.rels'] = rels_xml(entries)
    parts['ppt/presProps.xml'] = HEAD + '<p:presentationPr xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"/>' % (A_NS, R_NS, P_NS)
    parts['ppt/viewProps.xml'] = HEAD + '<p:viewPr xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:normalViewPr><p:restoredLeft sz="15620"/><p:restoredTop sz="94660"/></p:normalViewPr><p:slideViewPr><p:cSldViewPr><p:cViewPr varScale="1"><p:scale><a:sx n="100" d="100"/><a:sy n="100" d="100"/></p:scale><p:origin x="0" y="0"/></p:cViewPr></p:cSldViewPr></p:slideViewPr><p:notesTextViewPr><p:cViewPr><p:scale><a:sx n="100" d="100"/><a:sy n="100" d="100"/></p:scale><p:origin x="0" y="0"/></p:cViewPr></p:notesTextViewPr></p:viewPr>' % (A_NS, R_NS, P_NS)
    parts['ppt/tableStyles.xml'] = HEAD + '<a:tblStyleLst xmlns:a="%s" def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>' % A_NS
    return {'parts': parts, 'masters': [(mpart, layout_parts)], 'theme_part': 'ppt/theme/theme1.xml', 'ct_defaults': {}}


def slide_xml(template, slide, slide_no, naive=False, palette=None):
    theme = template['theme']
    colors = theme['colors']
    pal = palette or {}
    major, minor = theme.get('major_font', 'Calibri'), theme.get('minor_font', 'Calibri')
    tx = pal.get('text') or colors.get('tx1') or colors.get('dk1', '1F2933')
    accent = pal.get('accent') or colors.get('accent1', '1F4E79')
    muted = pal.get('muted') or colors.get('dk2', '3E4C59')
    hdr_fill = pal.get('table_header_fill') or colors.get('lt2', 'F5F7FA')
    title_font = 'Calibri' if naive else major
    body_font = 'Calibri' if naive else minor
    title_ea = 'Microsoft YaHei' if naive else (theme.get('major_ea') or 'Microsoft YaHei')
    body_ea = 'Microsoft YaHei' if naive else (theme.get('minor_ea') or 'Microsoft YaHei')
    title_color = '000000' if naive else tx
    sps = []
    rid_targets = []
    sid = [2]

    def nid():
        sid[0] += 1
        return sid[0]

    def add_media(part_name):
        rid_targets.append(part_name)
        return 'rId%d' % (len(rid_targets) + 1)

    t = slide.get('title')
    if t:
        paras = [{'text': t['text'], 'pt': t['pt'], 'bold': True, 'color': title_color, 'font': title_font, 'ea': title_ea, 'align': t.get('align', 'l')}]
        lay = slide.get('layout') or {}
        if naive or not t.get('inherited', True):
            sps.append(sp_box(nid(), 'Title', t['box'], paras, anchor='ctr'))
        else:
            sps.append(sp_ph(nid(), 'Title', t.get('ph_type') or lay.get('ph_title_type') or 'title', t.get('ph_idx') or lay.get('ph_title_idx') or '0', paras, anchor='ctr'))
    sub = slide.get('subtitle')
    if sub:
        paras = [{'text': sub['text'], 'pt': sub['pt'], 'color': '000000' if naive else muted, 'font': body_font, 'ea': body_ea, 'align': sub.get('align', 'ctr')}]
        if naive or not sub.get('inherited', bool((slide.get('layout') or {}).get('ph_subtitle'))):
            sps.append(sp_box(nid(), 'Subtitle', sub['box'], paras, anchor='t'))
        else:
            sps.append(sp_ph(nid(), 'Subtitle', sub.get('ph_type') or 'subTitle', sub.get('ph_idx') or '0', paras, anchor='t'))
    b = slide.get('body')
    if b:
        use_ph = (b.get('mode') in ('ph', 'two-col-ph')) and not naive
        for part in b.get('parts', []):
            paras = [{'text': it['text'], 'pt': part['pt'], 'color': '000000' if naive else tx, 'font': body_font, 'ea': body_ea, 'bullet': True} for it in part['items']]
            if use_ph and part.get('ph_idx') is not None:
                sps.append(sp_ph(nid(), 'Body', part.get('ph_type') or 'body', part['ph_idx'], paras, anchor='t'))
            else:
                sps.append(sp_box(nid(), 'Body', part['box'], paras, anchor='t'))
    cl = slide.get('claim')
    if cl:
        paras = [{'text': cl['text'], 'pt': cl['pt'], 'bold': True, 'color': accent, 'font': title_font, 'ea': title_ea}]
        sps.append(sp_box(nid(), 'Claim', cl['box'], paras, anchor='t'))
        if cl.get('rule'):
            sps.append(sp_rect(nid(), 'Claim Rule', cl['rule'], accent))
    for f in slide.get('figures', []):
        rid = add_media(f['part_name'])
        sps.append(pic_xml(nid(), f.get('label', 'Figure'), rid, f['render'], f.get('caption', '')))
        if f.get('caption_box'):
            paras = [{'text': f['caption'], 'pt': f.get('caption_pt', 10), 'color': muted, 'font': body_font, 'ea': body_ea, 'align': 'l'}]
            sps.append(sp_box(nid(), 'Figure Caption', f['caption_box'], paras, anchor='t', insets=False))
    tb = slide.get('table')
    if tb:
        for c in tb.get('cells', []):
            paras = [{'text': c['text'], 'pt': c.get('pt', tb['pt']), 'bold': c.get('header', False), 'color': tx, 'font': body_font, 'ea': body_ea, 'align': 'l'}]
            sps.append(sp_box(nid(), 'Table Cell', c['box'], paras, fill=(hdr_fill if c.get('header') else None), line=muted, insets=False))
    ft = slide.get('footer')
    if ft:
        if naive and slide_no > 3:
            pass
        elif not naive and ft.get('inherited'):
            sps.append(sp_ph(nid(), 'Footer', ft.get('ph_type') or 'ftr', ft.get('ph_idx') or '0', [{'text': ft['text'], 'pt': 10, 'color': muted, 'font': body_font, 'ea': body_ea}], anchor='b'))
        else:
            sps.append(sp_box(nid(), 'Footer', ft['box'], [{'text': ft['text'], 'pt': ft.get('pt', 10), 'color': muted, 'font': body_font, 'ea': body_ea}], anchor='b'))
    sn = slide.get('slidenum')
    if sn:
        if naive and slide_no > 3:
            pass
        elif not naive and sn.get('inherited'):
            sps.append(sp_num(nid(), 'Slide Number', sn.get('ph_type') or 'sldNum', sn.get('ph_idx') or '0', slide_no, muted, body_font, ea=body_ea))
        else:
            sps.append(sp_num_box(nid(), 'Slide Number', sn['box'], slide_no, muted, body_font, ea=body_ea))
    xml = (HEAD + '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>'
           '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>' % (A_NS, R_NS, P_NS, GRP, ''.join(sps)))
    return xml, rid_targets


def notes_master_xml():
    def ph(sid, name, ptype, idx, box):
        return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>'
                '<p:ph type="%s"%s/></p:nvPr></p:nvSpPr><p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
                % (sid, name, ptype, (' idx="%s"' % idx) if idx else '', xfrm(box)))
    sps = ph(2, 'Slide Image Placeholder', 'sldImg', '', {'x': 1.0, 'y': 0.5, 'w': 5.5, 'h': 3.1})
    sps += ph(3, 'Notes Placeholder', 'body', '1', {'x': 0.6, 'y': 3.9, 'w': 6.3, 'h': 5.6})
    return (HEAD + '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>'
            '<p:spTree>%s%s</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt1" tx2="dk1" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:notesStyle><a:lvl1pPr marL="0" algn="l"><a:defRPr sz="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr></p:notesStyle></p:notesMaster>'
            % (A_NS, R_NS, P_NS, GRP, sps))


def notes_slide_xml(text):
    paras = []
    for line in (str(text or '').split('\n') or ['']):
        paras.append('<a:p><a:r><a:rPr lang="en-US" dirty="0"/><a:t>%s</a:t></a:r></a:p>' % esc(line))
    return (HEAD + '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>%s'
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noRot="1" noGrp="1" noSnGrp="1" noChangeAspect="1"/></p:cNvSpPr>'
            '<p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
            '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
            % (A_NS, R_NS, P_NS, GRP, ''.join(paras)))


def content_types(parts, extra_defaults=None):
    P = 'application/vnd.openxmlformats-officedocument.presentationml.'
    mime = {'rels': 'application/vnd.openxmlformats-package.relationships+xml', 'xml': 'application/xml',
            'png': 'image/png', 'jpeg': 'image/jpeg', 'jpg': 'image/jpeg', 'gif': 'image/gif', 'svg': 'image/svg+xml', 'bmp': 'image/bmp',
            'emf': 'image/x-emf', 'wmf': 'image/x-wmf', 'tif': 'image/tiff', 'tiff': 'image/tiff',
            'wdp': 'image/vnd.ms-photo', 'ico': 'image/x-icon', 'webp': 'image/webp',
            'bin': 'application/octet-stream', 'mp4': 'video/mp4', 'm4v': 'video/mp4',
            'wav': 'audio/wav', 'mp3': 'audio/mpeg', 'm4a': 'audio/mp4', 'wma': 'audio/x-ms-wma',
            'avi': 'video/x-msvideo', 'wmv': 'video/x-ms-wmv', 'mov': 'video/quicktime',
            'mpeg': 'video/mpeg', 'mpg': 'video/mpeg'}
    for k, v in (extra_defaults or {}).items():
        kk = str(k or '').lower().lstrip('.')
        if kk and kk not in mime and v:
            mime[kk] = v
    exts = sorted({n.rsplit('.', 1)[-1].lower() for n in parts if '.' in n})
    defaults = ''.join('<Default Extension="%s" ContentType="%s"/>'
                       % (e, mime.get(e, 'application/octet-stream')) for e in exts)
    overrides = []
    for n in sorted(parts):
        ct = None
        if n == 'ppt/presentation.xml':
            ct = P + 'presentation.main+xml'
        elif n.startswith('ppt/slideMasters/') and n.endswith('.xml'):
            ct = P + 'slideMaster+xml'
        elif n.startswith('ppt/slideLayouts/') and n.endswith('.xml'):
            ct = P + 'slideLayout+xml'
        elif n.startswith('ppt/slides/') and n.endswith('.xml'):
            ct = P + 'slide+xml'
        elif n.startswith('ppt/notesSlides/') and n.endswith('.xml'):
            ct = P + 'notesSlide+xml'
        elif n.startswith('ppt/notesMasters/') and n.endswith('.xml'):
            ct = P + 'notesMaster+xml'
        elif n.startswith('ppt/theme/') and n.endswith('.xml'):
            ct = 'application/vnd.openxmlformats-officedocument.theme+xml'
        elif n == 'ppt/presProps.xml':
            ct = P + 'presProps+xml'
        elif n == 'ppt/viewProps.xml':
            ct = P + 'viewProps+xml'
        elif n == 'ppt/tableStyles.xml':
            ct = P + 'tableStyles+xml'
        elif n == 'docProps/core.xml':
            ct = 'application/vnd.openxmlformats-package.core-properties+xml'
        elif n == 'docProps/app.xml':
            ct = 'application/vnd.openxmlformats-officedocument.extended-properties+xml'
        if ct:
            overrides.append((n, ct))
    body = ''.join('<Override PartName="/%s" ContentType="%s"/>' % (n, ct) for n, ct in overrides)
    return HEAD + '<Types xmlns="%s">%s%s</Types>' % (CT_NS, defaults, body)


def write_parts_package(parts, out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    order = sorted(parts, key=lambda n: (n != '[Content_Types].xml', n != '_rels/.rels', n))
    with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in order:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            data = parts[name]
            z.writestr(info, data if isinstance(data, bytes) else data.encode('utf8'))
    return out_path


def core_props(title, subject=''):
    return (HEAD + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:title>%s</dc:title><dc:subject>%s</dc:subject><dc:creator>slides-template</dc:creator>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:modified></cp:coreProperties>' % (esc(title), esc(subject)))


def app_props(n_slides):
    return (HEAD + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>slides-template</Application>'
            '<PresentationFormat>Widescreen</PresentationFormat><Slides>%d</Slides><Notes>%d</Notes></Properties>' % (n_slides, n_slides))


def root_rels():
    return (HEAD + '<Relationships xmlns="%s">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
            '</Relationships>' % REL_NS)


def build_template_pptx(template, out_path):
    pkg = template_package(template, None)
    parts = dict(pkg['parts'])
    masters = pkg['masters']
    size = template['size']
    m_ids = ''.join('<p:sldMasterId id="%d" r:id="rId%d"/>' % (2147483648 + i, i + 1) for i in range(len(masters)))
    entries = [('rId%d' % (i + 1), 'slideMaster', posixpath.relpath(mp, 'ppt')) for i, (mp, _) in enumerate(masters)]
    n = len(masters)
    for part, typ in (('presProps.xml', 'presProps'), ('viewProps.xml', 'viewProps'), ('tableStyles.xml', 'tableStyles')):
        if 'ppt/' + part in parts:
            n += 1
            entries.append(('rId%d' % n, typ, part))
    parts['ppt/presentation.xml'] = (HEAD + '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" saveSubsetFonts="1">'
        '<p:sldMasterIdLst>%s</p:sldMasterIdLst><p:sldIdLst/><p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        % (A_NS, R_NS, P_NS, m_ids, C.in_to_emu(size['w']), C.in_to_emu(size['h'])))
    parts['ppt/_rels/presentation.xml.rels'] = rels_xml(entries)
    parts['docProps/core.xml'] = core_props(template.get('name', 'template'))
    parts['docProps/app.xml'] = app_props(0)
    parts['_rels/.rels'] = root_rels()
    parts['[Content_Types].xml'] = content_types(parts, pkg.get('ct_defaults'))
    return write_parts_package(parts, out_path)


def build_pptx(template, plan, out_path, media, template_path=None, naive=False):
    pkg = template_package(template, template_path)
    parts = dict(pkg['parts'])
    masters = pkg['masters']
    all_layouts = [lp for _, lps in masters for lp in lps]
    size = template['size']
    slides = plan['slides']
    for i, sl in enumerate(slides, 1):
        lp = sl['layout'].get('part')
        if lp not in all_layouts:
            lp = all_layouts[0] if all_layouts else None
        xml, rid_targets = slide_xml(template, sl, i, naive=naive, palette=plan.get('palette'))
        parts['ppt/slides/slide%d.xml' % i] = xml
        rel_entries = [('rId1', 'slideLayout', posixpath.relpath(lp, 'ppt/slides'))]
        for j, pn in enumerate(rid_targets, 2):
            data = media.get(pn)
            if data is None:
                raise ValueError('missing media bytes: %s' % pn)
            parts['ppt/media/' + pn] = data
            rel_entries.append(('rId%d' % j, 'image', posixpath.relpath('ppt/media/' + pn, 'ppt/slides')))
        rel_entries.append(('rId%d' % (len(rel_entries) + 1), 'notesSlide', '../notesSlides/notesSlide%d.xml' % i))
        parts['ppt/slides/_rels/slide%d.xml.rels' % i] = rels_xml(rel_entries)
        parts['ppt/notesSlides/notesSlide%d.xml' % i] = notes_slide_xml(sl.get('notes', ''))
        parts['ppt/notesSlides/_rels/notesSlide%d.xml.rels' % i] = rels_xml([
            ('rId1', 'notesMaster', '../notesMasters/notesMaster1.xml'),
            ('rId2', 'slide', '../slides/slide%d.xml' % i)])
    parts['ppt/notesMasters/notesMaster1.xml'] = notes_master_xml()
    parts['ppt/notesMasters/_rels/notesMaster1.xml.rels'] = rels_xml([('rId1', 'theme', '../theme/%s' % posixpath.basename(pkg['theme_part']))])
    m_ids = ''.join('<p:sldMasterId id="%d" r:id="rId%d"/>' % (2147483648 + k, k + 1) for k in range(len(masters)))
    entries = [('rId%d' % (k + 1), 'slideMaster', posixpath.relpath(mp, 'ppt')) for k, (mp, _) in enumerate(masters)]
    n = len(masters) + 1
    nm_rid = 'rId%d' % n
    entries.append((nm_rid, 'notesMaster', 'notesMasters/notesMaster1.xml'))
    sld_ids = []
    for i in range(1, len(slides) + 1):
        n += 1
        entries.append(('rId%d' % n, 'slide', 'slides/slide%d.xml' % i))
        sld_ids.append('<p:sldId id="%d" r:id="rId%d"/>' % (255 + i, n))
    for part, typ in (('presProps.xml', 'presProps'), ('viewProps.xml', 'viewProps'), ('tableStyles.xml', 'tableStyles')):
        if 'ppt/' + part in parts:
            n += 1
            entries.append(('rId%d' % n, typ, part))
    parts['ppt/presentation.xml'] = (HEAD + '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" saveSubsetFonts="1">'
        '<p:sldMasterIdLst>%s</p:sldMasterIdLst><p:notesMasterIdLst><p:notesMasterId r:id="%s"/></p:notesMasterIdLst>'
        '<p:sldIdLst>%s</p:sldIdLst><p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        % (A_NS, R_NS, P_NS, m_ids, nm_rid, ''.join(sld_ids), C.in_to_emu(size['w']), C.in_to_emu(size['h'])))
    parts['ppt/_rels/presentation.xml.rels'] = rels_xml(entries)
    parts['docProps/core.xml'] = core_props(plan.get('title', 'deck'))
    parts['docProps/app.xml'] = app_props(len(slides))
    parts['_rels/.rels'] = root_rels()
    parts['[Content_Types].xml'] = content_types(parts, pkg.get('ct_defaults'))
    write_parts_package(parts, out_path)
    raw = Path(out_path).read_bytes()
    return {'path': Path(out_path).name, 'bytes': len(raw), 'sha256': C.sha_bytes(raw), 'slides': len(slides),
            'package_parts': len(parts), 'masters': len(masters), 'layouts': len(all_layouts)}


def _css_box(box, extra=''):
    return 'left:%.1fpx;top:%.1fpx;width:%.1fpx;height:%.1fpx;%s' % (
        box['x'] * 96.0, box['y'] * 96.0, max(2.0, box['w'] * 96.0), max(2.0, box['h'] * 96.0), extra)


def preview_html(plan, media, out_path, template):
    t = template
    colors = t['theme']['colors']
    major, minor = t['theme'].get('major_font', 'Calibri'), t['theme'].get('minor_font', 'Calibri')
    pal = plan.get('palette') or {}
    tx = pal.get('text') or colors.get('tx1') or colors.get('dk1', '1F2933')
    accent = pal.get('accent') or colors.get('accent1', '1F4E79')
    muted = pal.get('muted') or colors.get('dk2', '3E4C59')
    bg = pal.get('bg') or colors.get('bg1') or colors.get('lt1', 'FFFFFF')
    W, H = t['size']['w'] * 96.0, t['size']['h'] * 96.0
    P = []
    P.append('<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>HTML fallback preview</title><style>')
    P.append('body{font-family:sans-serif;background:#e9edf2;margin:0;padding:0 0 24px}')
    P.append('.banner{background:#7a2e2e;color:#fff;padding:10px 16px;font-size:14px}')
    P.append('.slide{position:relative;width:%.0fpx;height:%.0fpx;background:#%s;margin:18px auto 6px;box-shadow:0 1px 4px rgba(0,0,0,.3);overflow:hidden}' % (W, H, bg))
    P.append('.s{position:absolute;overflow:hidden;white-space:pre-wrap;word-wrap:break-word;box-sizing:border-box;line-height:1.18}')
    P.append('.cap{margin:0 auto 14px;width:%.0fpx;font-size:12px;color:#333}' % W)
    P.append('.notes{font-size:12px;color:#333;white-space:pre-wrap}')
    P.append('</style></head><body>')
    P.append('<div class="banner">\u975e Office \u6e32\u67d3 \u00b7 HTML fallback preview\uff08\u4ec5\u4f9b\u7248\u5f0f\u6838\u5bf9\uff0c\u4e0d\u4ee3\u8868 PowerPoint / LibreOffice \u50cf\u7d20\u7ea7\u6e32\u67d3\uff09\u00b7 \u5171 %d \u9875</div>' % len(plan['slides']))
    for sl in plan['slides']:
        ix = sl['index']
        P.append('<div class="slide" id="slide-%d">' % ix)
        def div(box, text, pt, color, font, bold=False, align='left', pad=True, extra=''):
            st = _css_box(box, 'font-size:%.1fpx;color:#%s;font-family:%s;font-weight:%s;text-align:%s;%s' % (
                pt * 96.0 / 72.0, C.normalize_hex(color), html.escape(font), 'bold' if bold else 'normal', align, ('padding:3px 5px;' if pad else '') + extra))
            return '<div class="s" style="%s">%s</div>' % (st, html.escape(str(text)))
        if sl.get('title'):
            P.append(div(sl['title']['box'], sl['title']['text'], sl['title']['pt'], tx, major, True, sl['title'].get('align', 'left'), extra='border-bottom:2px solid #%s;' % accent if False else ''))
        if sl.get('subtitle'):
            P.append(div(sl['subtitle']['box'], sl['subtitle']['text'], sl['subtitle']['pt'], muted, minor, False, 'center'))
        if sl.get('claim'):
            P.append(div(sl['claim']['box'], sl['claim']['text'], sl['claim']['pt'], accent, major, True))
            if sl['claim'].get('rule'):
                P.append('<div class="s" style="%sbackground:#%s;"></div>' % (_css_box(sl['claim']['rule']), C.normalize_hex(accent)))
        if sl.get('body'):
            for part in sl['body'].get('parts', []):
                lines = '\n'.join('\u2022 ' + it['text'] for it in part['items'])
                P.append(div(part['box'], lines, part['pt'], tx, minor))
        for f in sl.get('figures', []):
            data = media.get(f['part_name'], b'')
            ext = f['part_name'].rsplit('.', 1)[-1].lower()
            mime = 'image/jpeg' if ext in ('jpg', 'jpeg') else 'image/%s' % ext
            uri = 'data:%s;base64,%s' % (mime, base64.b64encode(data).decode('ascii'))
            P.append('<img class="s" alt="%s" src="%s" style="%s"/>' % (html.escape(f.get('caption', '')), uri, _css_box(f['render'], 'object-fit:fill;')))
            if f.get('caption_box'):
                P.append(div(f['caption_box'], f['caption'], f.get('caption_pt', 10), muted, minor, False, 'left'))
        if sl.get('table'):
            for c in sl['table'].get('cells', []):
                b = C.normalize_hex(tx)
                P.append(div(c['box'], c['text'], sl['table']['pt'], tx, minor, c.get('header', False), 'left', pad=True,
                             extra='border:1px solid #%s;background:#%s;' % (b, C.normalize_hex(pal.get('table_header_fill') or colors.get('lt2', 'F5F7FA')) if c.get('header') else 'transparent')))
        if sl.get('footer'):
            P.append(div(sl['footer']['box'], sl['footer']['text'], sl['footer'].get('pt', 10), muted, minor))
        if sl.get('slidenum'):
            P.append(div(sl['slidenum']['box'], str(ix), 10, muted, minor, False, 'right'))
        P.append('</div>')
        P.append('<div class="cap">Slide %d \u00b7 role=%s \u00b7 layout=%s</div>' % (ix, html.escape(sl.get('role', '')), html.escape(sl.get('layout', {}).get('name', ''))))
        if sl.get('notes'):
            P.append('<div class="cap"><div class="notes"><b>Speaker notes:</b> %s</div></div>' % html.escape(sl['notes']))
    P.append('</body></html>')
    out_path = Path(out_path)
    out_path.write_text('\n'.join(P) + '\n', encoding='utf8', newline='\n')
    return out_path


def _chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


def _row_bars(y, w, h, seed):
    row = bytearray(w * 3)
    heights = [0.35, 0.55, 0.70, 0.50, 0.80, 0.62, 0.45, 0.90]
    base, left, right = h - 40, 30, w - 30
    bw = max(1, (right - left) // 8)
    for x in range(w):
        r, g, b = 247, 249, 252
        if left <= x < right and 20 <= y <= base:
            idx = min(7, (x - left) // bw)
            hh = int((base - 24) * heights[(idx + seed) % 8])
            if y > base - hh:
                r, g, b = (31, 78, 121) if idx % 2 == 0 else (200, 80, 60)
        if (16 <= y <= 19 and 24 <= x <= w - 25) or (25 <= x <= 28 and 16 <= y <= base) or (y == base and 25 <= x <= w - 25):
            r, g, b = (60, 60, 60)
        row[x * 3:x * 3 + 3] = bytes((r, g, b))
    return row


def _row_curve(y, w, h, seed):
    row = bytearray(w * 3)
    base, left, right = h - 40, 30, w - 30
    for x in range(w):
        r, g, b = 247, 249, 252
        if left <= x < right and 20 <= y <= base:
            t = (x - left) / float(max(1, right - left))
            v = 0.15 + 0.8 * (1 - t) ** (1.6 if seed % 2 == 0 else 1.1)
            cy = int(base - (base - 30) * v)
            cy2 = int(base - (base - 30) * min(1.0, v * 0.72))
            if abs(y - cy) <= 2:
                r, g, b = (31, 78, 121)
            if abs(y - cy2) <= 2:
                r, g, b = (200, 80, 60)
        if (16 <= y <= 19 and 24 <= x <= w - 25) or (25 <= x <= 28 and 16 <= y <= base) or (y == base and 25 <= x <= w - 25):
            r, g, b = (60, 60, 60)
        row[x * 3:x * 3 + 3] = bytes((r, g, b))
    return row


def _row_blocks(y, w, h, seed):
    row = bytearray(w * 3)
    cols = [(31, 78, 121), (200, 80, 60), (242, 177, 52), (11, 110, 79)]
    for x in range(w):
        r, g, b = 247, 249, 252
        for k in range(4):
            bx = 30 + (k % 2) * (w // 2)
            by = 30 + (k // 2) * (h // 2)
            if bx <= x <= bx + w // 2 - 60 and by <= y <= by + h // 2 - 60:
                r, g, b = cols[(k + seed) % 4]
        if 12 <= y <= 15 or y >= h - 16:
            r, g, b = (220, 225, 232)
        row[x * 3:x * 3 + 3] = bytes((r, g, b))
    return row


def make_png(w, h, kind='bars', seed=1):
    fn = {'bars': _row_bars, 'curve': _row_curve, 'blocks': _row_blocks}.get(kind, _row_bars)
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(fn(y, w, h, seed))
    return (b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + _chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + _chunk(b'IEND', b''))
