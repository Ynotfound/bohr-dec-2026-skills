"""Slide planning: template layout mapping, size ladder fitting, figure/table adaptation, naive baseline."""
import re
from pathlib import Path
import st_core as C
import st_fit as F


def _first_sentence(text):
    m = re.match(r'(.{8,240}?[.!?\u3002\uff01\uff1f])(?:\s|$)', (text or '').strip())
    return m.group(1).strip() if m else (text or '').strip()[:160]


def auto_evidence(slide, paper, slide_index):
    ev = list(slide.get('evidence') or [])
    if ev:
        return ev
    if paper is not None:
        words = set(w.lower() for w in re.findall(r'[A-Za-z][A-Za-z-]{2,}', ' '.join([slide.get('title') or ''] + (slide.get('bullets') or []))))
        best, best_score = None, 0
        for s in paper['sections']:
            sw = set(w.lower() for w in re.findall(r'[A-Za-z][A-Za-z-]{2,}', s['title'] + ' ' + s['text'][:400]))
            score = len(words & sw) + (2 if s['title'] and s['title'].lower() in (slide.get('title') or '').lower() else 0)
            if score > best_score:
                best, best_score = s, score
        if best is not None and best_score > 0:
            q = _first_sentence(best['text'])
            return [{'locator': '%s#%s' % (paper.get('name') or 'paper.md', best['id']), 'quote': q if q in paper['flat'] else None}]
    return [{'locator': 'source_deck#slide-%d' % slide_index, 'quote': None}]


def font_plan(template):
    th = template.get('theme') or {}
    major, minor = th.get('major_font') or 'Calibri', th.get('minor_font') or 'Calibri'
    ea_major, ea_minor = th.get('major_ea') or '', th.get('minor_ea') or ''
    return {'major_font': major, 'minor_font': minor,
            'major_ea': ea_major or 'Microsoft YaHei', 'minor_ea': ea_minor or 'Microsoft YaHei',
            'major_safe': major.lower() in C.SAFE_FONTS, 'minor_safe': minor.lower() in C.SAFE_FONTS,
            'ea_fallback_used': not (ea_major and ea_minor),
            'note': 'latin runs use the theme major/minor fonts; CJK runs use the theme East Asian font, or Microsoft YaHei when the theme defines none'}


def color_plan(template):
    colors = ((template.get('theme') or {}).get('colors')) or {}
    bg = F.normalize_hex(colors.get('bg1') or colors.get('lt1') or 'FFFFFF')
    tx, tx_r, tx_fb = F.pick_contrast_color([colors.get('tx1'), colors.get('dk1'), '1F2933', '000000'], bg, 4.5)
    muted, muted_r, muted_fb = F.pick_contrast_color([colors.get('dk2'), colors.get('tx2'), tx, '3E4C59', '222222'], bg, 4.5)
    accent, accent_r, accent_fb = F.pick_contrast_color(
        [colors.get(k) for k in ('accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6')] + ['1F4E79', '1F2933', '000000'], bg, 3.0)
    hdr_fill, hdr_r = 'FFFFFF', F.contrast_ratio(tx, 'FFFFFF')
    for cand in (colors.get('lt2'), colors.get('lt1'), bg, 'F5F7FA', 'FFFFFF'):
        if cand:
            c = F.normalize_hex(cand)
            if F.contrast_ratio(tx, c) >= 4.5 - 1e-6:
                hdr_fill, hdr_r = c, F.contrast_ratio(tx, c)
                break
    def _decl(v):
        return F.normalize_hex(v) if v else None
    tx_decl = _decl(colors.get('tx1') or colors.get('dk1'))
    muted_decl = _decl(colors.get('dk2') or colors.get('tx2'))
    accent_decl = _decl(colors.get('accent1'))
    return {'bg': bg, 'text': tx, 'text_contrast': tx_r, 'muted': muted, 'muted_contrast': muted_r,
            'accent': accent, 'accent_contrast': accent_r, 'table_header_fill': hdr_fill,
            'table_header_contrast': hdr_r,
            'adjusted': {'text': bool(tx_decl and tx != tx_decl) or bool(tx_fb),
                         'muted': bool(muted_decl and muted != muted_decl) or bool(muted_fb),
                         'accent': bool(accent_decl and accent != accent_decl) or bool(accent_fb)},
            'declared': {'text': tx_decl, 'muted': muted_decl, 'accent': accent_decl},
            'note': 'colors are checked for WCAG contrast on the template background; failing theme colors are replaced by safe fallbacks'}


def _split_overflow(template, slides, cons, ladder, min_body):
    try:
        max_slides = int(cons.get('max_slides')) if cons.get('max_slides') else 0
    except Exception:
        max_slides = 0
    if not max_slides or not slides:
        return slides, []
    spare = max_slides - len(slides)
    if spare <= 0:
        return slides, []
    spacing = float(ladder.get('line_spacing', 1.18))
    W, H = template['size']['w'], template['size']['h']
    m = float(cons.get('margin', ladder.get('margin', 0.5)))
    eligible = ('content', 'outline', 'summary', 'two-col')
    sizes = sorted([int(x) for x in (ladder.get('body') or C.DEFAULT_LADDER['body']) if int(x) >= min_body], reverse=True) or [int(min_body)]
    out, splits = [], []
    for si, s in enumerate(slides, 1):
        role = s.get('role')
        bullets = list(s.get('bullets') or [])
        if role not in eligible or len(bullets) < 2 or spare <= 0 or s.get('figures') or s.get('table'):
            out.append(s)
            continue
        layout, _score, _fb = C.choose_layout(template, role)
        body_phs = [p for p in (layout['placeholders'] if layout else []) if p['type'] in ('body', 'obj') and p.get('geo')]
        if body_phs:
            reg = dict(body_phs[0]['geo'])
        else:
            tph = C.layout_ph(layout, ('title', 'ctrTitle'))
            top = round((tph['geo']['y'] + tph['geo']['h'] if tph and tph.get('geo') else 1.3) + 0.15, 4)
            reg = {'x': m, 'y': top, 'w': round(W - 2 * m, 4), 'h': round(H - top - m - 0.45, 4)}
        full = F.fit_block(bullets, max(0.5, reg['w'] - 0.16), max(0.3, reg['h'] - 0.06), sizes, min_body, spacing)
        if not (full.get('moved_to_notes') or full.get('shortened')):
            out.append(s)
            continue
        half = (len(bullets) + 1) // 2
        parts = [bullets[:half], bullets[half:]]
        ok = True
        for part in parts:
            fb = F.fit_block(part, max(0.5, reg['w'] - 0.16), max(0.3, reg['h'] - 0.06), sizes, min_body, spacing)
            if fb.get('moved_to_notes') or fb.get('shortened'):
                ok = False
                break
        if not ok:
            out.append(s)
            continue
        a = dict(s)
        a['bullets'] = parts[0]
        b = dict(s)
        b['bullets'] = parts[1]
        b['title'] = ((s.get('title') or 'Continued') + ' (cont.)')
        b['claim'] = None
        b['notes'] = ''
        a['_split_from'] = si
        a['_split_part'] = 1
        b['_split_from'] = si
        b['_split_part'] = 2
        splits.append({'source_slide': si, 'title': s.get('title') or '', 'part1_bullets': len(parts[0]),
                       'part2_bullets': len(parts[1])})
        out.extend([a, b])
        spare -= 1
    return out, splits


def _merge_constraints(template, constraints):
    ladder = dict(C.DEFAULT_LADDER)
    ladder.update(template.get('ladder') or {})
    cons = dict(template.get('constraints') or {})
    if isinstance(constraints, dict):
        cons.update(constraints)
    if 'slide_count' in cons and 'max_slides' not in cons:
        cons['max_slides'] = cons['slide_count']
    return ladder, cons


def _ladder(vals, min_pt):
    v = sorted([int(x) for x in vals if int(x) >= min_pt], reverse=True)
    return v or [int(min_pt)]


def plan_deck(template, slides, constraints, footer_text, paper, source_meta, media_src):
    ladder, cons = _merge_constraints(template, constraints)
    W, H = template['size']['w'], template['size']['h']
    m = float(cons.get('margin', ladder.get('margin', 0.5)))
    gutter = float(cons.get('gutter', ladder.get('gutter', 0.15)))
    spacing = float(ladder.get('line_spacing', 1.18))
    min_body = float(cons.get('min_body', ladder.get('min_body', 12)))
    min_title = float(cons.get('min_title', ladder.get('min_title', 24)))
    min_table = float(ladder.get('min_table', 10))
    min_ppi = float(cons.get('min_ppi', ladder.get('min_ppi', 120)))
    min_fig_h = float(cons.get('min_figure_height', ladder.get('min_figure_height', 2.0)))
    footer_text = (footer_text or cons.get('footer_text') or template.get('name') or '').strip() or 'Slides'
    all_ftr = [p['geo'] for l in template['layouts'] for p in l['placeholders'] if p['type'] == 'ftr' and p.get('geo')]
    all_num = [p['geo'] for l in template['layouts'] for p in l['placeholders'] if p['type'] == 'sldNum' and p.get('geo')]
    fallback_ftr = dict(all_ftr[0]) if all_ftr else {'x': m, 'y': round(H - 0.42, 4), 'w': round(W * 0.6, 4), 'h': 0.3}
    fallback_num = dict(all_num[0]) if all_num else {'x': round(W - m - 1.0, 4), 'y': round(H - 0.42, 4), 'w': 1.0, 'h': 0.3}
    dropped = []
    if slides and cons.get('max_slides') and len(slides) > int(cons['max_slides']) and int(cons['max_slides']) >= 2:
        budget = int(cons['max_slides'])
        prio = {'figure': 5, 'table': 4, 'content': 3, 'two-col': 3, 'summary': 2, 'outline': 1, 'section': 1}
        keep = {0, len(slides) - 1}
        order = sorted([i for i in range(1, len(slides) - 1)], key=lambda i: (-prio.get(slides[i]['role'], 2), i))
        for i in order:
            if len(keep) >= budget:
                dropped.append({'index': i + 1, 'title': slides[i].get('title') or '', 'role': slides[i]['role']})
            else:
                keep.add(i)
        slides = [s for i, s in enumerate(slides) if i in keep]
    slides, split_slides = _split_overflow(template, slides, cons, ladder, min_body)
    plan_slides, gaps, shortened, moved_all, changes = [], [], [], [], []
    missing_figs, bad_quotes, info = [], [], []
    media, fig_meta, table_meta = {}, [], []
    img_seq, tab_seq = 0, 0
    for idx, slide in enumerate(slides, 1):
        role = slide['role']
        if slide.get('_split_from'):
            changes.append({'slide': idx, 'kind': 'slide_split_for_fit',
                            'detail': 'continuation of slide %d: overflow bullets kept on a new slide instead of shortening or moving them to speaker notes' % slide['_split_from']})
        layout, score, fb = C.choose_layout(template, role)
        title_ph = C.layout_ph(layout, ('title', 'ctrTitle'))
        sub_ph = C.layout_ph(layout, 'subTitle')
        body_phs = [p for p in (layout['placeholders'] if layout else []) if p['type'] in ('body', 'obj') and p.get('geo')]
        pic_ph = C.layout_ph(layout, 'pic')
        ftr_ph = C.layout_ph(layout, 'ftr')
        num_ph = C.layout_ph(layout, 'sldNum')
        lay_rec = {'part': layout['part'] if layout else None, 'name': layout['name'] if layout else None,
                   'type': layout['type'] if layout else None, 'match_score': score, 'fallback_used': bool(fb),
                   'ph_title_type': title_ph['type'] if title_ph else None, 'ph_title_idx': title_ph['idx'] if title_ph else '0',
                   'title_inherited': bool(title_ph and title_ph.get('geo')),
                   'ph_subtitle': bool(sub_ph), 'subtitle_inherited': bool(sub_ph and sub_ph.get('geo')),
                   'body_phs': [p['idx'] for p in body_phs], 'has_pic_ph': bool(pic_ph),
                   'has_ftr_ph': bool(ftr_ph), 'has_sldnum_ph': bool(num_ph),
                   'ftr_ph_idx': ftr_ph['idx'] if ftr_ph else None, 'sldnum_ph_idx': num_ph['idx'] if num_ph else None}
        if fb:
            gaps.append({'slide': idx, 'kind': 'layout_fallback', 'fallback': True,
                         'detail': 'no role-optimal layout for %s; used %s' % (role, lay_rec['name'])})
        if title_ph and title_ph.get('geo'):
            tbox = dict(title_ph['geo'])
        else:
            tbox = {'x': m, 'y': 0.35, 'w': round(W - 2 * m, 4), 'h': 0.95}
            gaps.append({'slide': idx, 'kind': 'title_placeholder_missing', 'fallback': True, 'detail': 'explicit title box'})
        if role == 'figure' and pic_ph and pic_ph.get('geo'):
            region = dict(pic_ph['geo'])
        elif body_phs:
            region = dict(body_phs[0]['geo'])
        else:
            top = round(tbox['y'] + tbox['h'] + 0.15, 4)
            region = {'x': m, 'y': top, 'w': round(W - 2 * m, 4), 'h': round(H - top - m - 0.45, 4)}
            if role in ('content', 'figure', 'table', 'two-col', 'outline', 'summary', 'section'):
                gaps.append({'slide': idx, 'kind': 'body_placeholder_missing', 'fallback': True, 'detail': 'explicit content region'})
        t_text = (slide.get('title') or '').strip()
        if not t_text:
            t_text = '(untitled)'
            changes.append({'slide': idx, 'kind': 'title_text_filled', 'detail': 'empty title replaced by label'})
        tf = F.fit_text(t_text, max(0.5, tbox['w'] - 0.16), max(0.2, tbox['h'] - 0.06), _ladder(ladder['title'], min_title), min_title, spacing)
        title_plan = {'text': tf['text'], 'pt': tf['pt'], 'box': tbox, 'align': 'ctr' if role in ('title', 'closing') else 'l',
                      'lines': tf['lines'], 'fits': tf['fits'], 'shortened': tf['shortened'], 'full': t_text,
                      'inherited': bool(title_ph and title_ph.get('geo')),
                      'ph_type': title_ph['type'] if title_ph else None, 'ph_idx': title_ph['idx'] if title_ph else '0'}
        if tf['shortened']:
            shortened.append({'slide': idx, 'field': 'title', 'full': t_text, 'shown': tf['text'], 'pt': tf['pt']})
            changes.append({'slide': idx, 'kind': 'title_shortened', 'detail': '%d -> %d chars' % (len(t_text), len(tf['text']))})
        if not tf['fits']:
            info.append({'slide': idx, 'kind': 'title_overflow_risk'})
        sub_plan = None
        if role in ('title', 'closing') and slide.get('subtitle'):
            stext = slide['subtitle']
            if sub_ph and sub_ph.get('geo'):
                sbox = dict(sub_ph['geo'])
            else:
                sbox = {'x': tbox['x'], 'y': round(tbox['y'] + tbox['h'] + 0.12, 4), 'w': tbox['w'], 'h': 0.8}
            sf = F.fit_text(stext, max(0.5, sbox['w'] - 0.16), max(0.2, sbox['h'] - 0.06), _ladder(ladder['body'], min_body), min_body, spacing)
            sub_plan = {'text': sf['text'], 'pt': sf['pt'], 'box': sbox, 'align': 'ctr', 'lines': sf['lines'], 'fits': sf['fits'],
                        'shortened': sf['shortened'], 'full': stext, 'inherited': bool(sub_ph and sub_ph.get('geo')),
                        'ph_type': (sub_ph['type'] if sub_ph else 'subTitle'), 'ph_idx': sub_ph['idx'] if sub_ph else '0'}
            if sf['shortened']:
                shortened.append({'slide': idx, 'field': 'subtitle', 'full': stext, 'shown': sf['text'], 'pt': sf['pt']})
        claim_plan = None

        def claim_strip(R):
            nonlocal claim_plan
            ctext = (slide.get('claim') or '').strip()
            if not ctext:
                return R
            cmin = max(min_body, 16)
            cf = F.fit_text(ctext, max(0.5, R['w'] - 0.16), 0.85, _ladder(ladder['claim'], cmin), cmin, spacing)
            ch = round(min(0.85, max(0.32, cf['height'] + 0.12)), 4)
            box = {'x': R['x'], 'y': R['y'], 'w': R['w'], 'h': ch}
            rule = {'x': R['x'], 'y': round(R['y'] + ch + 0.02, 4), 'w': R['w'], 'h': 0.03}
            claim_plan = {'text': cf['text'], 'pt': cf['pt'], 'box': box, 'rule': rule, 'lines': cf['lines'],
                          'fits': cf['fits'], 'shortened': cf['shortened'], 'full': ctext}
            if cf['shortened']:
                shortened.append({'slide': idx, 'field': 'claim', 'full': ctext, 'shown': cf['text'], 'pt': cf['pt']})
                changes.append({'slide': idx, 'kind': 'claim_shortened', 'detail': '%d -> %d chars' % (len(ctext), len(cf['text']))})
            return {'x': R['x'], 'y': round(R['y'] + ch + 0.12, 4), 'w': R['w'], 'h': round(R['h'] - (ch + 0.12), 4)}

        bullets = list(slide.get('bullets') or [])
        notes_extra = []
        body_plan, figures_plan, table_plan = None, [], None
        prepared_figs = []
        if role == 'figure':
            for f in (slide.get('figures') or []):
                label = f.get('label') or f.get('id') or ''
                if not label:
                    label = 'Fig. %d' % (len(fig_meta) + 1)
                elif not re.search(r'\d', str(label)):
                    label = '%s %d' % (label, len(fig_meta) + 1)
                data = None
                if f.get('media_part') and f['media_part'] in media_src:
                    data = media_src[f['media_part']]
                elif f.get('_resolved') and Path(f['_resolved']).is_file():
                    data = Path(f['_resolved']).read_bytes()
                if data is None:
                    missing_figs.append({'slide': idx, 'label': label, 'reason': 'figure_source_missing'})
                    continue
                ext = C.img_ext(data)
                if ext not in ('png', 'jpeg', 'gif'):
                    missing_figs.append({'slide': idx, 'label': label, 'reason': 'unsupported_image_format'})
                    continue
                pw, ph = C.image_dims(data)
                img_seq += 1
                part_name = 'stimg%d.%s' % (img_seq, 'jpeg' if ext == 'jpeg' else ext)
                out_name = 'fig%d.%s' % (img_seq, 'jpg' if ext == 'jpeg' else ext)
                media[part_name] = data
                prepared_figs.append({'label': label, 'caption': f.get('caption') or f.get('title') or '',
                                      'source': f.get('source') or '', 'out_name': out_name, 'part_name': part_name,
                                      'sha256': C.sha_bytes(data), 'px_w': pw, 'px_h': ph, 'bytes': len(data)})
        elif slide.get('figures'):
            changes.append({'slide': idx, 'kind': 'figures_ignored', 'detail': 'role %s does not render figures' % role})
        if role == 'figure' and prepared_figs:
            R2 = claim_strip(region)
            grid = F.grid_cells(len(prepared_figs), R2, gutter)
            caption_h = 0.44
            for k, pf in enumerate(prepared_figs):
                cell = grid['cells'][k]
                render = F.fit_picture(pf['px_w'], pf['px_h'], cell, caption_h)
                cap_box = {'x': cell['x'], 'y': round(cell['y'] + cell['h'] - caption_h + 0.02, 4), 'w': cell['w'], 'h': round(caption_h - 0.04, 4)}
                cap_text = (pf['label'] + ' \u00b7 ' + pf['caption']).strip(' \u00b7') if pf['caption'] else pf['label']
                if pf['source']:
                    cap_text += ' (%s)' % pf['source']
                cf = F.fit_text(cap_text, max(0.5, cell['w'] - 0.16), max(0.15, caption_h - 0.08), _ladder(ladder['caption'], 10), 10, spacing)
                if cf['shortened']:
                    shortened.append({'slide': idx, 'field': 'figure_caption', 'full': cap_text, 'shown': cf['text'], 'pt': cf['pt']})
                    notes_extra.append('完整图注：' + (pf['label'] + ' ' + pf['caption']).strip())
                low = bool(render['ppi'] and render['ppi'] < min_ppi)
                small = bool(render['ppi'] and render['h'] < min_fig_h)
                figures_plan.append({'label': pf['label'], 'caption': cf['text'], 'caption_full': cap_text, 'caption_box': cap_box,
                                     'caption_pt': cf['pt'], 'part_name': pf['part_name'], 'out_name': pf['out_name'],
                                     'sha256': pf['sha256'], 'px_w': pf['px_w'], 'px_h': pf['px_h'],
                                     'render': {'x': render['x'], 'y': render['y'], 'w': render['w'], 'h': render['h']},
                                     'cell_box': cell, 'caption_h': caption_h, 'fit_mode': 'contain',
                                     'aspect_error': render['aspect_error'], 'ppi': render['ppi'], 'low_ppi': low, 'small': small,
                                     'slide': idx})
                fig_meta.append({'slide': idx, 'label': pf['label'], 'out_name': pf['out_name'], 'part_name': pf['part_name'],
                                 'sha256': pf['sha256'], 'bytes': pf['bytes'], 'px_w': pf['px_w'], 'px_h': pf['px_h'],
                                 'render': {'x': render['x'], 'y': render['y'], 'w': render['w'], 'h': render['h']},
                                 'fit_mode': 'contain', 'aspect_error': render['aspect_error'], 'ppi': render['ppi'],
                                 'low_ppi': low, 'small': small, 'caption': cf['text'], 'source': pf['source']})
            if bullets:
                notes_extra.extend('\u8865\u5145\u8981\u70b9\uff1a' + b for b in bullets)
                moved_all.extend({'slide': idx, 'text': b} for b in bullets)
                changes.append({'slide': idx, 'kind': 'bullets_moved_to_notes', 'detail': 'figure slide keeps 1 line claim; %d bullets moved to speaker notes' % len(bullets)})
        elif role == 'table' and slide.get('table'):
            R2 = claim_strip(region)
            left_w = 0.0
            if bullets:
                left_w = round(R2['w'] * 0.36, 4)
                lbox = {'x': R2['x'], 'y': R2['y'], 'w': round(left_w - 0.15, 4), 'h': R2['h']}
                fb2 = F.fit_block(bullets, max(0.5, lbox['w'] - 0.16), max(0.3, lbox['h'] - 0.06), _ladder(ladder['body'], min_body), min_body, spacing)
                body_plan = {'mode': 'box', 'parts': [{'ph_idx': None, 'box': lbox, 'pt': fb2['pt'], 'items': [{'text': t} for t in fb2['items']],
                                                       'lines': fb2['lines'], 'fits': fb2['fits'], 'shortened': fb2['shortened'], 'moved': fb2['moved_to_notes']}]}
                for mvd in fb2['moved_to_notes']:
                    moved_all.append({'slide': idx, 'text': mvd})
                    notes_extra.append('\u8865\u5145\u8981\u70b9\uff1a' + mvd)
                if fb2['shortened']:
                    shortened.append({'slide': idx, 'field': 'bullets', 'detail': 'truncated for readability floor', 'items': fb2['items']})
                if not fb2['fits']:
                    info.append({'slide': idx, 'kind': 'body_overflow_risk'})
            tbx = {'x': round(R2['x'] + left_w + (0.24 if left_w else 0.0), 4), 'y': R2['y'], 'w': round(R2['w'] - left_w - (0.24 if left_w else 0.0), 4), 'h': R2['h']}
            tab_seq += 1
            tinfo = slide['table']
            tlabel = tinfo.get('label') or ''
            if not tlabel:
                tlabel = 'Table %d' % tab_seq
            elif not re.search(r'\d', str(tlabel)):
                tlabel = '%s %d' % (tlabel, tab_seq)
            rows = [r for r in ([tinfo['headers']] + tinfo['rows']) if r]
            ncols = max([len(r) for r in rows]) if rows else 0
            nrows = len(rows)
            cells = []
            if ncols and nrows:
                gap = 0.04
                cw = (tbx['w'] - gap * (ncols - 1)) / ncols
                rh = max(0.3, min(0.72, (tbx['h'] - gap * (nrows - 1)) / nrows))
                for ri, row in enumerate(rows):
                    for ci in range(ncols):
                        txt = str(row[ci]) if ci < len(row) else ''
                        cbox = {'x': round(tbx['x'] + ci * (cw + gap), 4), 'y': round(tbx['y'] + ri * (rh + gap), 4), 'w': round(cw, 4), 'h': round(rh, 4)}
                        cf = F.fit_text(txt, max(0.3, cw - 0.1), max(0.15, rh - 0.08), _ladder(ladder['table'], min_table), min_table, spacing)
                        cells.append({'box': cbox, 'text': cf['text'], 'header': ri == 0, 'pt': cf['pt'], 'shortened': cf['shortened'], 'full': txt})
                        if cf['shortened']:
                            shortened.append({'slide': idx, 'field': 'table_cell', 'full': txt, 'shown': cf['text'], 'pt': cf['pt']})
                table_plan = {'label': tlabel, 'box': tbx, 'cells': cells, 'rows': nrows, 'cols': ncols, 'pt': cells[0]['pt'], 'source': tinfo.get('source') or ''}
                table_meta.append({'slide': idx, 'label': tlabel, 'rows': nrows - 1, 'cols': ncols, 'source': tinfo.get('source') or '', 'cells': len(cells)})
        if body_plan is None and table_plan is None and not figures_plan and bullets:
            R2 = claim_strip(region)
            if role == 'two-col' and len(body_phs) >= 2 and claim_plan is None:
                half = (len(bullets) + 1) // 2
                parts = []
                for ph, items in ((body_phs[0], bullets[:half]), (body_phs[1], bullets[half:])):
                    if not items:
                        continue
                    box = dict(ph['geo'])
                    fb2 = F.fit_block(items, max(0.5, box['w'] - 0.16), max(0.3, box['h'] - 0.06), _ladder(ladder['body'], min_body), min_body, spacing)
                    parts.append({'ph_idx': ph['idx'], 'ph_type': ph['type'], 'box': box, 'pt': fb2['pt'], 'items': [{'text': t} for t in fb2['items']],
                                  'lines': fb2['lines'], 'fits': fb2['fits'], 'shortened': fb2['shortened'], 'moved': fb2['moved_to_notes']})
                    for mvd in fb2['moved_to_notes']:
                        moved_all.append({'slide': idx, 'text': mvd})
                        notes_extra.append('\u8865\u5145\u8981\u70b9\uff1a' + mvd)
                    if fb2['shortened']:
                        shortened.append({'slide': idx, 'field': 'bullets', 'detail': 'truncated for readability floor', 'items': fb2['items']})
                    if not fb2['fits']:
                        info.append({'slide': idx, 'kind': 'body_overflow_risk'})
                body_plan = {'mode': 'two-col-ph', 'parts': parts}
            elif body_phs and claim_plan is None and role in ('content', 'outline', 'summary'):
                box = dict(body_phs[0]['geo'])
                fb2 = F.fit_block(bullets, max(0.5, box['w'] - 0.16), max(0.3, box['h'] - 0.06), _ladder(ladder['body'], min_body), min_body, spacing)
                body_plan = {'mode': 'ph', 'parts': [{'ph_idx': body_phs[0]['idx'], 'ph_type': body_phs[0]['type'], 'box': box, 'pt': fb2['pt'], 'items': [{'text': t} for t in fb2['items']],
                                                      'lines': fb2['lines'], 'fits': fb2['fits'], 'shortened': fb2['shortened'], 'moved': fb2['moved_to_notes']}]}
                for mvd in fb2['moved_to_notes']:
                    moved_all.append({'slide': idx, 'text': mvd})
                    notes_extra.append('\u8865\u5145\u8981\u70b9\uff1a' + mvd)
                if fb2['shortened']:
                    shortened.append({'slide': idx, 'field': 'bullets', 'detail': 'truncated for readability floor', 'items': fb2['items']})
                if not fb2['fits']:
                    info.append({'slide': idx, 'kind': 'body_overflow_risk'})
            else:
                fb2 = F.fit_block(bullets, max(0.5, R2['w'] - 0.16), max(0.3, R2['h'] - 0.06), _ladder(ladder['body'], min_body), min_body, spacing)
                body_plan = {'mode': 'box', 'parts': [{'ph_idx': None, 'box': R2, 'pt': fb2['pt'], 'items': [{'text': t} for t in fb2['items']],
                                                       'lines': fb2['lines'], 'fits': fb2['fits'], 'shortened': fb2['shortened'], 'moved': fb2['moved_to_notes']}]}
                for mvd in fb2['moved_to_notes']:
                    moved_all.append({'slide': idx, 'text': mvd})
                    notes_extra.append('\u8865\u5145\u8981\u70b9\uff1a' + mvd)
                if fb2['shortened']:
                    shortened.append({'slide': idx, 'field': 'bullets', 'detail': 'truncated for readability floor', 'items': fb2['items']})
                if not fb2['fits']:
                    info.append({'slide': idx, 'kind': 'body_overflow_risk'})
        footer_plan = None
        if footer_text and role in ('content', 'figure', 'table', 'summary', 'outline', 'two-col'):
            if ftr_ph and ftr_ph.get('geo'):
                footer_plan = {'text': footer_text, 'inherited': True, 'box': dict(ftr_ph['geo']), 'pt': 10,
                               'ph_type': 'ftr', 'ph_idx': ftr_ph['idx']}
            else:
                footer_plan = {'text': footer_text, 'inherited': False, 'box': dict(fallback_ftr), 'pt': 10,
                               'ph_type': 'ftr', 'ph_idx': '0'}
                gaps.append({'slide': idx, 'kind': 'footer_placeholder_missing', 'fallback': True, 'detail': 'explicit footer box using template footer geometry'})
        if num_ph and num_ph.get('geo'):
            num_plan_n = {'inherited': True, 'box': dict(num_ph['geo']), 'ph_type': 'sldNum', 'ph_idx': num_ph['idx']}
        else:
            num_plan_n = {'inherited': False, 'box': dict(fallback_num), 'ph_type': 'sldNum', 'ph_idx': '0'}
            if role not in ('title', 'closing', 'section'):
                gaps.append({'slide': idx, 'kind': 'slidenum_placeholder_missing', 'fallback': True, 'detail': 'explicit slide number box'})
        evs = auto_evidence(slide, paper, idx)
        ev_plan = []
        for e in evs:
            loc = (e.get('locator') or '').strip() or ('source_deck#slide-%d' % idx)
            q = e.get('quote')
            entry = {'locator': loc, 'quote': None, 'quote_verified': None,
                     'source_kind': 'material' if (loc.startswith('paper') or (paper is not None and not loc.startswith('source_deck#'))) else 'source_deck'}
            if q:
                if paper is not None:
                    if q in paper['flat']:
                        entry['quote'] = q
                        entry['quote_verified'] = True
                    else:
                        entry['quote_verified'] = False
                        bad_quotes.append({'slide': idx, 'quote': str(q)[:100], 'locator': loc})
                        changes.append({'slide': idx, 'kind': 'evidence_quote_unverified', 'detail': 'quote not found verbatim in material; omitted from evidence map'})
                else:
                    entry['quote'] = q
                    entry['quote_verified'] = None
            ev_plan.append(entry)
        elements = []
        ev_loc = ev_plan[0]['locator'] if ev_plan else ('source_deck#slide-%d' % idx)
        pflat = paper['flat'] if paper is not None else None

        def add_el(el_role, text, loc=None, quote=None):
            t = str(text or '').strip()
            if not t:
                return
            q = quote if (quote and (pflat is None or quote in pflat)) else None
            elements.append({'role': el_role, 'text': t[:140], 'locator': loc or ev_loc, 'quote': q,
                             'quote_verified': True if q else None})

        add_el('title', title_plan['full'], ev_loc)
        if sub_plan:
            add_el('subtitle', sub_plan['full'], ev_loc)
        if claim_plan:
            add_el('claim', claim_plan['full'], ev_loc)
        for bt in bullets:
            add_el('bullet', bt, ev_loc, bt if (pflat and len(bt) <= 220 and bt in pflat) else None)
        for fg in slide.get('figures') or []:
            add_el('figure', fg.get('caption') or fg.get('title') or fg.get('label') or fg.get('path') or '',
                   fg.get('source') or ev_loc)
        if slide.get('table'):
            tin = slide['table']
            add_el('table', tin.get('label') or tin.get('name') or 'table', tin.get('source') or ev_loc)
        note_txt = (slide.get('notes') or '').strip()
        nparts = []
        if note_txt:
            nparts.append(note_txt)
        else:
            c0 = claim_plan['text'] if claim_plan else ''
            nparts.append('\u8bb2\u89e3\uff1a' + (c0 or title_plan['text']) + '\u3002')
        if title_plan['shortened']:
            nparts.append('\u5b8c\u6574\u6807\u9898\uff1a' + title_plan['full'])
        if claim_plan and claim_plan['shortened']:
            nparts.append('\u5b8c\u6574\u4e3b\u5f20\uff1a' + claim_plan['full'])
        if sub_plan and sub_plan['shortened']:
            nparts.append('\u5b8c\u6574\u526f\u6807\u9898\uff1a' + sub_plan['full'])
        if any(sp.get('slide') == idx and sp.get('field') == 'bullets' for sp in shortened):
            nparts.append('\u5b8c\u6574\u8981\u70b9\uff1a' + '\uff1b'.join(bullets))
        nparts.extend(notes_extra)
        if ev_plan:
            nparts.append('\u4f9d\u636e\uff1a' + '\uff1b'.join(sorted({e['locator'] for e in ev_plan})))
        notes = '\n'.join([p for p in nparts if p])
        plan_slides.append({'index': idx, 'source_index': slide.get('source_index'), 'role': role, 'layout': lay_rec, 'title': title_plan, 'subtitle': sub_plan,
                            'claim': claim_plan, 'body': body_plan, 'figures': figures_plan, 'table': table_plan,
                            'footer': footer_plan, 'slidenum': num_plan_n, 'notes': notes, 'evidence': ev_plan,
                            'elements': elements,
                            'bullets_full': bullets, 'claim_full': slide.get('claim') or '',
                            'title_full': slide.get('title') or ''})
    out = {'deck_title': '', 'slides': plan_slides, 'media': media, 'figures': fig_meta, 'tables': table_meta,
           'gaps': gaps, 'shortened': shortened, 'moved_to_notes': moved_all, 'dropped_slides': dropped,
           'changes': changes, 'info': info, 'ladder': ladder, 'constraints': cons, 'footer': footer_text,
           'source': source_meta, 'split_slides': split_slides,
           'palette': color_plan(template), 'font_plan': font_plan(template),
           'uncertainty': {'missing_figures': missing_figs, 'unverified_quotes': bad_quotes,
                           'overflow_risks': info, 'layout_fallbacks': [g for g in gaps if g['kind'] == 'layout_fallback'],
                           'placeholder_fallbacks': [g for g in gaps if g['kind'] != 'layout_fallback'],
                           'shortened': shortened, 'moved_to_notes': moved_all, 'dropped_slides': dropped}}
    return out


def naive_plan(plan):
    med = plan.get('media') or {}
    n = {'deck_title': plan.get('deck_title') or 'naive', 'title': plan.get('title') or 'naive deck',
         'slides': [], 'media': med, 'naive': True}
    for ps in plan['slides']:
        title = {'text': ps['title']['full'], 'pt': 28, 'box': ps['title']['box'],
                 'align': ps['title'].get('align', 'l'), 'naive': True}
        sub = None
        if ps.get('subtitle'):
            s = ps['subtitle']
            sub = {'text': s['full'], 'pt': 18, 'box': s['box'], 'align': 'ctr', 'naive': True}
        claim = None
        if ps.get('claim'):
            c = ps['claim']
            claim = {'text': c['full'], 'pt': 16, 'box': c['box'], 'rule': c['rule'], 'align': 'l', 'naive': True}
        body = None
        bfull = list(ps.get('bullets_full') or [])
        if ps.get('body') and bfull:
            parts = []
            src_parts = ps['body']['parts']
            if len(src_parts) == 1:
                chunks = [bfull]
            else:
                half = (len(bfull) + 1) // 2
                chunks = [bfull[:half], bfull[half:]]
            for k, sp in enumerate(src_parts):
                items = chunks[k] if k < len(chunks) else []
                if not items:
                    continue
                parts.append({'ph_idx': None, 'box': sp['box'], 'pt': 18, 'items': [{'text': t} for t in items], 'naive': True})
            body = {'mode': 'box', 'parts': parts, 'naive': True}
        figs = []
        for f in (ps.get('figures') or []):
            cell = f['cell_box']
            render = F.fit_picture(f['px_w'], f['px_h'], cell, f['caption_h'], mode='stretch')
            figs.append({'label': f['label'], 'caption': f['caption_full'], 'caption_full': f['caption_full'],
                         'caption_box': f['caption_box'], 'caption_pt': 10, 'part_name': f['part_name'],
                         'out_name': f['out_name'], 'sha256': f['sha256'],
                         'render': {'x': render['x'], 'y': render['y'], 'w': render['w'], 'h': render['h']},
                         'aspect_error': render['aspect_error'], 'ppi': render['ppi'], 'naive': True})
        table = None
        if ps.get('table'):
            t = ps['table']
            cells = [{'box': c['box'], 'text': c['full'], 'header': c['header'], 'pt': 14, 'naive': True} for c in t['cells']]
            table = {'label': t['label'], 'box': t['box'], 'cells': cells, 'pt': 14, 'rows': t['rows'],
                     'cols': t['cols'], 'source': t.get('source') or '', 'naive': True}
        footer = {'text': ps['footer']['text'], 'box': ps['footer']['box'], 'pt': 10, 'naive': True} if ps.get('footer') else None
        slidenum = {'box': ps['slidenum']['box'], 'naive': True}
        n['slides'].append({'index': ps['index'], 'role': ps['role'],
                            'layout': {'part': ps['layout']['part'], 'type': ps['layout']['type']},
                            'title': title, 'subtitle': sub, 'claim': claim, 'body': body, 'figures': figs,
                            'table': table, 'footer': footer, 'slidenum': slidenum, 'notes': '', 'naive': True})
    return n
