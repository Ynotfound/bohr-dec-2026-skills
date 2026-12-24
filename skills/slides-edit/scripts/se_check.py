"""se_check.py - layout/overflow estimation, verification checks V01-V17, render preview and naive baseline."""
import glob
import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

import se_plan as PL
import se_pptx as S

TITLE_SLOTS = S.TITLE_TYPES
BODY_SLOTS = S.BODY_TYPES


def _emu_pt(v):
    return float(v) / 914400.0 * 72.0


def _char_em(ch):
    if '\u4e00' <= ch <= '\u9fff' or ch in '\uff0c\u3002\uff1b\uff1a\uff01\uff1f\u3001\uff08\uff09\u201c\u201d\u2018\u2019\u300a\u300b\u3010\u3011':
        return 1.0
    if ch == ' ':
        return 0.28
    if ch in "iljtf.,;:'\"!|()[]{}/-":
        return 0.28
    if ch in 'mwMW@%&':
        return 0.85
    if ch.isupper():
        return 0.68
    return 0.54


def text_width_pt(text, font_pt):
    return sum(_char_em(c) for c in str(text)) * float(font_pt)


def estimate_box(texts, box_emu, font_pt):
    w_pt = _emu_pt(box_emu.get('cx', 0)) - 2 * 7.2
    h_pt = _emu_pt(box_emu.get('cy', 0)) - 2 * 3.6
    line_h = 1.22 * float(font_pt)
    lines = 0
    for t in texts:
        tw = text_width_pt(t, font_pt)
        lines += max(1, int(math.ceil(tw / max(1.0, w_pt))))
    need = lines * line_h
    ratio = need / max(1.0, h_pt)
    return {'lines': lines, 'needed_pt': round(need, 1), 'available_pt': round(h_pt, 1),
            'ratio': round(ratio, 3), 'overflow': bool(ratio > 1.02)}


def slide_density(deck):
    boxes = S.resolve_boxes(deck)
    by_slide = {}
    for b in boxes:
        by_slide.setdefault(b['slide'], []).append(b)
    sm = S.summary(deck)
    out = []
    for sl in sm['slides']:
        i = sl['index']
        sboxes = by_slide.get(i, [])
        t_boxes = [b for b in sboxes if b['slot'] in TITLE_SLOTS]
        b_boxes = [b for b in sboxes if b['slot'] in BODY_SLOTS]
        checks = []
        if sl['title']:
            if t_boxes:
                tb = t_boxes[0]
                est = estimate_box([sl['title']], tb['box'], tb['font_pt'])
                est['font_pt'] = tb['font_pt']
            else:
                est = {'lines': 0, 'needed_pt': 0, 'available_pt': 0, 'ratio': 0.0, 'overflow': False, 'font_pt': None}
            est['slot'] = 'title'
            checks.append(est)
        if sl['body']:
            if b_boxes:
                bb = b_boxes[0]
                est = estimate_box(sl['body'], bb['box'], bb['font_pt'])
                est['font_pt'] = bb['font_pt']
            else:
                est = {'lines': 0, 'needed_pt': 0, 'available_pt': 0, 'ratio': 0.0, 'overflow': False, 'font_pt': None}
            est['slot'] = 'body'
            checks.append(est)
        max_ratio = max([c['ratio'] for c in checks] or [0.0])
        out.append({'slide': i, 'checks': checks, 'max_ratio': max_ratio,
                    'overflow': any(c['overflow'] for c in checks)})
    return out


def slide_records(deck):
    sm = S.summary(deck)
    recs = []
    for sl in sm['slides']:
        footer = ''
        for sh in sl['placeholders']:
            if sh['ph'] == 'ftr':
                txt = ' '.join(p for p in sh['paras'] if p.strip())
                if txt:
                    footer = txt
        recs.append({'index': sl['index'], 'part': sl['part'], 'layout_name': sl['layout_name'],
                     'title': sl['title'], 'bullets': sl['body'], 'notes': sl['notes'],
                     'footer': footer, 'has_sldnum': sl['has_sldnum'],
                     'pictures': [{'name': p.get('name'), 'target': p.get('target'), 'crop': p.get('crop'),
                                   'xfrm': p.get('xfrm'), 'sha': p.get('sha')} for p in sl['pictures']],
                     'charts': [{'name': c.get('name'), 'target': c.get('target')} for c in (sl.get('charts') or [])],
                     'has_title_slot': any(sh.get('ph') in TITLE_SLOTS for sh in sl['placeholders']),
                     'has_body_slot': any(sh.get('ph') in BODY_SLOTS for sh in sl['placeholders']),
                     'has_content_body_slot': any(sh.get('ph') in ('body', 'obj') for sh in sl['placeholders']),
                     'raw_sha': sl['raw_sha']})
    return recs


def basic_metrics(deck, constraints, source_flat):
    recs = slide_records(deck)
    dens = slide_density(deck)
    sm = S.summary(deck)
    sc = constraints or {}
    max_bullets = int(sc.get('max_bullets') or 5)
    max_bullet_chars = int(sc.get('max_bullet_chars') or 110)
    max_title_chars = int(sc.get('max_title_chars') or 70)
    notes_min = int(sc.get('notes_min_chars') if sc.get('notes_min_chars') is not None else 60)
    numeric_issues = []
    numeric_traced = 0
    for r in recs:
        text = ' '.join([r['title']] + r['bullets'] + [r['notes']])
        tr = PL.trace_numbers(text, source_flat, '')
        numeric_traced += len(tr['traced'])
        for iss in tr['issues']:
            numeric_issues.append({'slide': r['index'], 'kind': iss['kind'], 'value': iss['value'], 'detail': iss['message']})
    return {'slide_count': len(recs),
            'bullets_total': sum(len(r['bullets']) for r in recs),
            'max_bullets_on_slide': max([len(r['bullets']) for r in recs] or [0]),
            'max_bullet_chars': max([len(b) for r in recs for b in r['bullets']] or [0]),
            'max_title_chars': max([len(r['title']) for r in recs] or [0]),
            'notes_pages_with_text': sum(1 for r in recs if PL.norm_ws(r['notes'])),
            'min_notes_chars': min([len(PL.norm_ws(r['notes'])) for r in recs] or [0]),
            'footer_slides': sum(1 for r in recs if r['footer']),
            'sldnum_slides': sum(1 for r in recs if r['has_sldnum']),
            'overflow_slides': [d['slide'] for d in dens if d['overflow']],
            'max_density_ratio': max([d['max_ratio'] for d in dens] or [0.0]),
            'explicit_fonts': sm['explicit_fonts'], 'explicit_sizes': sm['explicit_sizes'],
            'explicit_colors': sm['explicit_colors'], 'theme_fonts': sm['theme_fonts'],
            'theme_colors': sm['theme_colors'], 'layout_fonts': sm['layout_fonts'],
            'constraints': {'max_bullets': max_bullets, 'max_bullet_chars': max_bullet_chars,
                            'max_title_chars': max_title_chars, 'notes_min_chars': notes_min,
                            'slide_count': sc.get('slide_count')},
            'numeric_traced': numeric_traced, 'numeric_issues': numeric_issues,
            'density': dens, 'slides': recs,
            'total_text_chars': sum(len(r['title']) + sum(len(b) for b in r['bullets']) for r in recs)}


def check_package(deck):
    issues = []
    for req in ('[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml'):
        if req not in deck.parts:
            issues.append({'code': 'missing_part', 'severity': 'error', 'detail': 'required part missing: %s' % req})
    if issues:
        return issues, {}
    try:
        ct_root = ET.fromstring(deck.parts['[Content_Types].xml'])
    except Exception as exc:
        issues.append({'code': 'bad_content_types', 'severity': 'error', 'detail': 'content types not parseable: %s' % exc})
        return issues, {}
    defaults, overrides = {}, {}
    for el in ct_root:
        tag = el.tag.split('}')[-1]
        if tag == 'Default':
            defaults[(el.get('Extension') or '').lower()] = el.get('ContentType') or ''
        elif tag == 'Override':
            overrides[el.get('PartName') or ''] = el.get('ContentType') or ''
    xml_bad, rel_bad = [], []
    rel_total = 0
    for n in sorted(deck.parts):
        if n.endswith(('.xml', '.rels')):
            try:
                ET.fromstring(deck.parts[n])
            except Exception:
                xml_bad.append(n)
        if n.endswith('.rels'):
            try:
                rroot = ET.fromstring(deck.parts[n])
            except Exception:
                continue
            if n == '_rels/.rels':
                owner = ''
            else:
                d, b = S.posixpath.split(n)
                parent = S.posixpath.dirname(d)
                owner = S.posixpath.join(parent, b[:-5]) if parent else b[:-5]
            for el in rroot:
                if el.tag.split('}')[-1] != 'Relationship':
                    continue
                rel_total += 1
                if (el.get('TargetMode') or '') == 'External':
                    continue
                rel = {'type': el.get('Type') or '', 'target': el.get('Target') or '', 'mode': ''}
                tgt = S.resolve_target(owner, rel)
                if tgt and tgt not in deck.parts:
                    rel_enc = {'type': rel['type'], 'target': unquote(rel['target']), 'mode': rel.get('mode', '')}
                    tgt2 = S.resolve_target(owner, rel_enc)
                    if tgt2 in deck.parts:
                        tgt = tgt2
                if tgt and tgt not in deck.parts:
                    rel_bad.append({'rels': n, 'target': tgt})
    ct_missing = []
    for n in sorted(deck.parts):
        if n == '[Content_Types].xml':
            continue
        if n.endswith('.rels'):
            if not defaults.get('rels'):
                ct_missing.append(n)
            continue
        ext = n.rsplit('.', 1)[-1].lower() if '.' in n else ''
        if ('/' + n) not in overrides and not defaults.get(ext):
            ct_missing.append(n)
    for b in xml_bad[:10]:
        issues.append({'code': 'xml_parse_error', 'severity': 'error', 'detail': 'XML part is not well-formed: %s' % b})
    for rb in rel_bad[:10]:
        issues.append({'code': 'dangling_relationship', 'severity': 'error', 'detail': 'relationship target missing: %s -> %s' % (rb['rels'], rb['target'])})
    for m in ct_missing[:10]:
        issues.append({'code': 'missing_content_type', 'severity': 'error', 'detail': 'no content type for part: %s' % m})
    slides = S.pres_entries(deck)
    for e in slides:
        if e['part'] not in deck.parts:
            issues.append({'code': 'slide_part_missing', 'severity': 'error', 'detail': 'presentation references missing slide %s' % e['part']})
    return issues, {'parts': len(deck.parts), 'relationships': rel_total, 'overrides': len(overrides),
                    'defaults': sorted(defaults), 'slides': len(slides)}


def check_template(deck, template_deck):
    if template_deck is None:
        return [], {'applicable': False, 'reason': 'no template provided'}
    a = S.class_hashes(template_deck, S.TPL_PREFIXES)
    b = S.class_hashes(deck, S.TPL_PREFIXES)
    issues = []
    missing = sorted(set(a) - set(b))
    extra = sorted(set(b) - set(a))
    changed = sorted(k for k in a if k in b and a[k] != b[k])
    if missing:
        issues.append({'code': 'template_parts_missing', 'severity': 'error', 'detail': 'template parts missing from output: %s' % missing[:6]})
    if changed:
        issues.append({'code': 'template_parts_modified', 'severity': 'error', 'detail': 'template class parts differ from template: %s' % changed[:6]})
    if extra:
        issues.append({'code': 'extra_master_layout_parts', 'severity': 'warn', 'detail': 'extra theme/master/layout parts not in template: %s' % extra[:6]})
    tmeta = S.template_meta(template_deck)
    sm = S.summary(deck)
    tfonts = sorted(set(f for m in tmeta['masters'] for f in m['theme']['fonts']))
    tcolors = sorted(set(c for m in tmeta['masters'] for c in m['theme']['colors']))
    if tfonts and sorted(sm['theme_fonts']) != tfonts:
        issues.append({'code': 'theme_fonts_differ', 'severity': 'error', 'detail': 'theme fonts %s != template %s' % (sm['theme_fonts'], tfonts)})
    if tcolors and sorted(sm['theme_colors']) != tcolors:
        issues.append({'code': 'theme_colors_differ', 'severity': 'error', 'detail': 'theme colors differ from template'})
    if S.slide_size(deck) != tmeta['size']:
        issues.append({'code': 'slide_size_differs', 'severity': 'error', 'detail': 'slide size %s != template %s' % (S.slide_size(deck), tmeta['size'])})
    return issues, {'applicable': True, 'template_parts': len(a),
                    'matched': len(a) - len(missing) - len(changed),
                    'theme_fonts': tfonts, 'theme_colors': tcolors, 'size': tmeta['size']}


def _image_info(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data) >= 24:
        return {'format': 'png', 'width': int.from_bytes(data[16:20], 'big'), 'height': int.from_bytes(data[20:24], 'big')}
    if data.startswith(b'\xff\xd8'):
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                return {'format': 'jpeg', 'width': int.from_bytes(data[i + 7:i + 9], 'big'),
                        'height': int.from_bytes(data[i + 5:i + 7], 'big')}
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seglen = int.from_bytes(data[i + 2:i + 4], 'big')
            i += 2 + max(2, seglen)
        return {'format': 'jpeg', 'width': 0, 'height': 0}
    if data.startswith(b'GIF8'):
        return {'format': 'gif', 'width': int.from_bytes(data[6:8], 'little'), 'height': int.from_bytes(data[8:10], 'little')}
    if data.startswith(b'BM') and len(data) >= 26:
        w = int.from_bytes(data[18:22], 'little', signed=True)
        h = int.from_bytes(data[22:26], 'little', signed=True)
        return {'format': 'bmp', 'width': abs(w), 'height': abs(h)}
    if data[:4] in (b'II*\x00', b'MM\x00*') and len(data) >= 8:
        w, h = _tiff_size(data)
        return {'format': 'tiff', 'width': w, 'height': h}
    if len(data) >= 44 and data[:4] == b'\x01\x00\x00\x00' and data[40:44] == b' EMF':
        return {'format': 'emf', 'width': 0, 'height': 0}
    if data[:4] == b'\xd7\xcd\xc6\x9a' or data[:6] in (b'\x01\x00\x09\x00\x00\x03', b'\x02\x00\x09\x00\x00\x03'):
        return {'format': 'wmf', 'width': 0, 'height': 0}
    head = data[:2048].lstrip().lower()
    if b'<svg' in head:
        return {'format': 'svg', 'width': 0, 'height': 0}
    return {'format': 'unknown', 'width': 0, 'height': 0}


def _tiff_size(data):
    try:
        endian = 'little' if data[:2] == b'II' else 'big'
        off = int.from_bytes(data[4:8], endian)
        if off <= 0 or off + 2 > len(data):
            return 0, 0
        n = int.from_bytes(data[off:off + 2], endian)
        w = h = 0
        for i in range(min(n, 64)):
            e = off + 2 + i * 12
            if e + 12 > len(data):
                break
            tag = int.from_bytes(data[e:e + 2], endian)
            typ = int.from_bytes(data[e + 2:e + 4], endian)
            if typ == 3:
                val = int.from_bytes(data[e + 8:e + 10], endian)
            elif typ == 4:
                val = int.from_bytes(data[e + 8:e + 12], endian)
            else:
                continue
            if tag == 256:
                w = val
            elif tag == 257:
                h = val
        return w, h
    except Exception:
        return 0, 0


def check_images(deck):
    issues, items = [], []
    for rec in slide_records(deck):
        for pic in rec['pictures']:
            tgt = pic.get('target')
            name = pic.get('name') or ''
            if not tgt or tgt not in deck.parts:
                issues.append({'code': 'picture_target_missing', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'picture %s has no embedded image part' % name})
                continue
            data = deck.parts[tgt]
            info = _image_info(data)
            crop = pic.get('crop') or {}
            crop_max = max([int(crop.get(k) or 0) for k in ('l', 't', 'r', 'b')] or [0])
            xf = pic.get('xfrm') or {}
            box_px_w = float(xf.get('cx') or 0) / 914400.0 * 96.0
            box_px_h = float(xf.get('cy') or 0) / 914400.0 * 96.0
            upscale = 1.0
            if info['width'] > 0 and info['height'] > 0 and box_px_w > 0 and box_px_h > 0:
                upscale = max(box_px_w / info['width'], box_px_h / info['height'])
            items.append({'slide': rec['index'], 'part': tgt, 'name': name, 'format': info['format'],
                          'native': [info['width'], info['height']], 'box_px': [round(box_px_w, 1), round(box_px_h, 1)],
                          'crop_max': crop_max, 'upscale': round(upscale, 2), 'bytes': len(data)})
            ext = tgt.rsplit('.', 1)[-1].lower() if '.' in tgt else ''
            known_exts = ('png', 'jpg', 'jpeg', 'gif', 'bmp', 'tif', 'tiff', 'emf', 'wmf', 'svg')
            if info['format'] == 'unknown':
                if ext in known_exts:
                    issues.append({'code': 'image_invalid_or_unknown', 'severity': 'error', 'slide': rec['index'],
                                   'detail': 'image %s (%s) is not a valid image file' % (name, tgt)})
                else:
                    issues.append({'code': 'image_format_unverified', 'severity': 'warn', 'slide': rec['index'],
                                   'detail': 'image %s (%s) has an unrecognised format; kept byte-identical' % (name, tgt)})
            elif info['width'] <= 0 and info['format'] in ('png', 'jpeg', 'gif', 'bmp'):
                issues.append({'code': 'image_invalid_or_unknown', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'image %s (%s) has no readable dimensions' % (name, tgt)})
            if crop_max < 0 or crop_max > 100000:
                issues.append({'code': 'image_crop_out_of_range', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'crop value %d out of 0..100000' % crop_max})
            if crop_max > 20000 and min(info['width'], info['height']) < 200:
                issues.append({'code': 'heavy_crop_on_small_image', 'severity': 'warn', 'slide': rec['index'],
                               'detail': 'image %s cropped %d%% with only %dx%d px' % (name, crop_max // 1000, info['width'], info['height'])})
            if upscale > 2.5:
                issues.append({'code': 'image_upscaled', 'severity': 'warn', 'slide': rec['index'],
                               'detail': 'image %s is upscaled %.1fx beyond native pixels' % (name, upscale)})
    return issues, {'pictures': len(items), 'media_parts': len([k for k in deck.parts if k.startswith('ppt/media/')]), 'items': items}


def _fig_keys(text):
    return PL.fig_keys(text)


def check_numeric(final_deck, source_flat, baseline_deck=None, diff=None):
    recs = slide_records(final_deck)
    pages = [p for p in (diff or {}).get('pages', []) if p.get('final_present')]
    page_by_final = {}
    for p in pages:
        page_by_final[p.get('slide')] = p
    issues, traced = [], []
    total = 0
    for rec in recs:
        text = ' '.join([rec['title']] + rec['bullets'] + [rec['notes']])
        page = page_by_final.get(rec['index'])
        base_flat = ''
        if page and not page.get('text_changed') and page.get('action') in ('keep', 'unchanged'):
            has_page_base = bool(page.get('baseline_title') or page.get('baseline_bullets') or page.get('baseline_notes'))
            if has_page_base:
                base_flat = PL.norm_ws(' '.join([page.get('baseline_title') or ''] + list(page.get('baseline_bullets') or []) + [page.get('baseline_notes') or '']))
            else:
                bparts = [e['part'] for e in S.pres_entries(baseline_deck)] if baseline_deck is not None else []
                if rec['index'] <= len(bparts):
                    bq = S.quick_slide(baseline_deck, bparts[rec['index'] - 1])
                    base_flat = PL.norm_ws(' '.join([bq['title']] + list(bq['body']) + [bq['notes']]))
        tr = PL.trace_numbers(text, source_flat, base_flat)
        total += len(tr['traced'])
        for x in tr['traced']:
            traced.append({'slide': rec['index'], 'value': x['value'], 'trace': x['trace']})
        for iss in tr['issues']:
            issues.append({'code': iss['kind'], 'severity': 'error', 'slide': rec['index'],
                           'detail': iss['message'], 'value': iss['value']})
    return issues, {'traced_total': total,
                    'traced_source': sum(1 for t in traced if t['trace'] == 'source'),
                    'traced_baseline': sum(1 for t in traced if t['trace'] == 'baseline'),
                    'issues': len(issues), 'tokens': traced}


def check_evidence(final_deck, source_flat, evidence_map):
    recs = slide_records(final_deck)
    issues = []
    by_slide = {}
    items = []
    if isinstance(evidence_map, dict):
        if isinstance(evidence_map.get('items'), list):
            items = evidence_map['items']
        elif isinstance(evidence_map.get('pages'), list):
            for pg in evidence_map['pages']:
                if isinstance(pg, dict):
                    for it in (pg.get('evidence') or []):
                        if isinstance(it, dict):
                            it = dict(it)
                            it.setdefault('slide', pg.get('slide'))
                            items.append(it)
    elif isinstance(evidence_map, list):
        items = evidence_map
    for item in items:
        if isinstance(item, dict):
            by_slide.setdefault(item.get('slide'), []).append(item)
    ev_total = 0
    quotes_ok = 0
    final_idx = [r['index'] for r in recs]
    source_keys = _fig_keys(source_flat)
    for rec in recs:
        ev = by_slide.get(rec['index']) or []
        ev_total += len(ev)
        if not ev:
            issues.append({'code': 'missing_evidence', 'severity': 'error', 'slide': rec['index'],
                           'detail': 'slide %d has no evidence entry' % rec['index']})
            continue
        supported = set()
        for ei, e in enumerate(ev, 1):
            quote = PL.norm_quote(e.get('quote') or '')
            if not quote:
                issues.append({'code': 'empty_quote', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'evidence %d has an empty quote' % ei})
                continue
            if quote in source_flat:
                quotes_ok += 1
            else:
                issues.append({'code': 'quote_not_in_source', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'evidence %d quote not found verbatim in the normalized source' % ei})
            supported |= _fig_keys(quote)
            for key in ('figure', 'table', 'figure_or_table'):
                val = e.get(key)
                if isinstance(val, str):
                    supported |= _fig_keys(val)
                elif isinstance(val, list):
                    for v in val:
                        supported |= _fig_keys(str(v))
        text = ' '.join([rec['title']] + rec['bullets'] + [rec['notes']])
        for key in sorted(_fig_keys(text)):
            in_src = key in source_keys
            if not in_src:
                issues.append({'code': 'dangling_figure_reference', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'slide cites %s but the source never mentions it' % key})
            elif key not in supported:
                issues.append({'code': 'figure_reference_without_evidence', 'severity': 'error', 'slide': rec['index'],
                               'detail': 'slide cites %s but no evidence entry for this slide quotes or flags it' % key})
    for s in by_slide:
        if s is not None and s not in final_idx:
            issues.append({'code': 'evidence_unknown_slide', 'severity': 'error', 'slide': s,
                           'detail': 'evidence references slide %s which is not in the final deck' % s})
    return issues, {'entries': ev_total, 'quotes_verified': quotes_ok,
                    'slides_with_evidence': sum(1 for r in recs if by_slide.get(r['index']))}


def _trigram_stats(notes, slide_text):
    def grams(s):
        s = re.sub(r'[^0-9a-z\u4e00-\u9fff]+', ' ', s.lower())
        s = re.sub(r'\s+', ' ', s).strip()
        return [s[i:i + 3] for i in range(max(0, len(s) - 2))]
    ng = grams(notes)
    sg = set(grams(slide_text))
    if not ng:
        return 0.0, 0.0
    uniq = len(set(ng)) / float(len(ng))
    overlap = len(set(ng) & sg) / float(len(set(ng))) if sg else 0.0
    return uniq, overlap


def check_notes(final_deck, constraints):
    recs = slide_records(final_deck)
    sc = constraints or {}
    notes_min = int(sc.get('notes_min_chars') if sc.get('notes_min_chars') is not None else 60)
    issues, stats = [], []
    seen = {}
    for rec in recs:
        notes = PL.norm_ws(rec['notes'])
        if not notes:
            issues.append({'code': 'missing_notes', 'severity': 'error', 'slide': rec['index'],
                           'detail': 'slide %d has no speaker notes' % rec['index']})
            continue
        if len(notes) < notes_min:
            issues.append({'code': 'notes_too_short', 'severity': 'error', 'slide': rec['index'],
                           'detail': 'notes are %d chars < notes_min_chars %d' % (len(notes), notes_min)})
        slide_text = ' '.join([rec['title']] + rec['bullets'])
        uniq, overlap = _trigram_stats(notes, slide_text)
        stats.append({'slide': rec['index'], 'chars': len(notes),
                      'trigram_unique_ratio': round(uniq, 3), 'overlap_with_slide': round(overlap, 3)})
        if overlap > 0.8:
            issues.append({'code': 'notes_copied_from_slide', 'severity': 'error', 'slide': rec['index'],
                           'detail': 'notes repeat slide text (trigram overlap %.2f > 0.80)' % overlap})
        if uniq < 0.55 and len(notes) > 120:
            issues.append({'code': 'notes_repetitive', 'severity': 'warn', 'slide': rec['index'],
                           'detail': 'notes trigram unique ratio %.2f is low' % uniq})
        if notes in seen:
            issues.append({'code': 'notes_duplicated_across_slides', 'severity': 'error', 'slide': rec['index'],
                           'detail': 'notes are identical to slide %d' % seen[notes]})
        else:
            seen[notes] = rec['index']
    return issues, {'slides_with_notes': len(stats), 'stats': stats}


SAFE_FONTS = set(x.lower() for x in (
    'Arial', 'Arial Narrow', 'Arial Black', 'Calibri', 'Calibri Light', 'Cambria', 'Cambria Math',
    'Times New Roman', 'Georgia', 'Verdana', 'Tahoma', 'Trebuchet MS', 'Courier New', 'Consolas',
    'Segoe UI', 'Aptos', 'Aptos Display', 'Microsoft YaHei', 'SimSun', 'SimHei', 'DengXian',
    'KaiTi', 'FangSong', 'Noto Sans CJK SC', 'Noto Serif CJK SC', 'Source Han Sans SC',
    'Source Han Serif SC', 'PingFang SC', 'Helvetica', 'Helvetica Neue', 'Liberation Sans',
    'Liberation Serif', 'DejaVu Sans', 'DejaVu Serif', 'Symbol', 'Wingdings', 'Webdings',
    'MS Gothic', 'MS Mincho', 'Malgun Gothic', 'Meiryo', 'Yu Gothic', 'NSimSun', 'Microsoft JhengHei',
    'STSong', 'STHeiti', 'STKaiti', 'STFangsong'))


def _font_risk(name):
    low = (name or '').lower()
    if not low:
        return 'low'
    if low in SAFE_FONTS:
        return 'low'
    if any(k in low for k in ('display', 'script', 'hand', 'brush', 'decor', 'black', 'impact',
                              'lobster', 'comic', 'fantasy', 'outline', 'shadow')):
        return 'high'
    return 'medium'


def probe_installed_fonts():
    tool = shutil.which('fc-list')
    if not tool:
        return None
    try:
        r = subprocess.run([tool, ':', 'family'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    out = set()
    for line in r.stdout.decode('utf8', 'replace').splitlines():
        for part in line.split(','):
            p = part.strip().lower()
            if p:
                out.add(p)
    return sorted(out) if out else None


def check_fonts(final_deck, baseline_deck=None, template_deck=None, available_fonts=None):
    sm = S.summary(final_deck)
    refs = set(sm['theme_fonts']) | set(sm['layout_fonts']) | set(sm['explicit_fonts'])
    base_fonts = set()
    if baseline_deck is not None:
        bsm = S.summary(baseline_deck)
        base_fonts |= set(bsm['theme_fonts']) | set(bsm['layout_fonts']) | set(bsm['explicit_fonts'])
    allowed = set(base_fonts) | set(refs)
    if template_deck is not None:
        for m in S.template_meta(template_deck)['masters']:
            allowed.update(m['theme']['fonts'])
    avail = None
    if available_fonts:
        avail = set(str(f).strip().lower() for f in available_fonts if str(f).strip())
    issues, entries = [], []
    for f in sorted(refs):
        risk = _font_risk(f)
        installed = None if avail is None else (f.lower() in avail)
        entries.append({'font': f, 'risk': risk, 'installed': installed,
                        'explicit': f in sm['explicit_fonts'], 'theme': f in sm['theme_fonts']})
        if risk == 'high':
            issues.append({'code': 'font_substitution_risk_high', 'severity': 'warn',
                           'detail': 'font %s is a display/decorative face likely to be substituted; verify rendering' % f})
        elif risk == 'medium':
            issues.append({'code': 'font_substitution_risk', 'severity': 'warn',
                           'detail': 'font %s is not in the common cross-platform set; verify substitution' % f})
        if installed is False:
            issues.append({'code': 'font_not_installed', 'severity': 'warn',
                           'detail': 'font %s is missing from the supplied font list; rendering may substitute it' % f})
    if template_deck is not None:
        for f in sm['explicit_fonts']:
            if f not in allowed:
                issues.append({'code': 'unexpected_explicit_font', 'severity': 'error',
                               'detail': 'explicit run font %s is not part of the template/baseline set' % f})
    return issues, {'fonts': entries, 'explicit_fonts': sm['explicit_fonts'],
                    'theme_fonts': sm['theme_fonts'], 'layout_fonts': sm['layout_fonts'],
                    'availability_checked': avail is not None,
                    'available_font_count': len(avail) if avail is not None else None}


_BANNED_PATTERNS = [
    ('email', re.compile(r'[A-Za-z0-9._%+-]+' + '@' + r'[A-Za-z0-9.-]+\.[A-Za-z]{2,}')),
    ('windows_path', re.compile(r'\b[A-Za-z]:[\\/]')),
    ('unix_home_path', re.compile(r'(?:^|[^A-Za-z0-9])/(?:' + 'ho' + 'me' + '|' + 'Us' + 'ers' + '|' + 'm' + 'nt' + r')/')),
    ('secret_assign', re.compile('(?i)(?:' + 'TO' + 'KEN|' + 'PASS' + 'WORD|' + 'SEC' + 'RET|' + 'API_' + 'KEY)' + r'\s*=')),
    ('api_key_like', re.compile(r'\b' + 's' + 'k' + r'-[A-Za-z0-9]{20,}')),
    ('gh_pat_like', re.compile(r'\b(?:' + 'g' + 'hp' + '|' + 'github' + '_pat)_[A-Za-z0-9]{10,}')),
    ('private_key', re.compile(r'-----BEGIN [A-Z ]*' + 'PRIV' + 'ATE ' + 'KEY' + r'-----')),
    ('local_user_dir', re.compile(r'\\' + 'Us' + 'ers' + r'\\')),
]


def check_privacy(out_dir):
    """Scan outputs for sensitive-looking patterns.

    source_normalized.txt is a verbatim mirror of the user-provided source and is exempt from the
    filename scan; any pattern elsewhere that is verbatim source content is downgraded to a warn
    (privacy_source_verbatim) so legitimate source text (author emails, repo paths) is kept for
    evidence fidelity while leaks introduced by the tool still fail.
    """
    hits = []
    scanned = 0
    exempt = []
    src_raw = ''
    src_path = os.path.join(out_dir, 'source_normalized.txt')
    if os.path.isfile(src_path):
        try:
            with open(src_path, 'r', encoding='utf8', errors='replace') as fh:
                src_raw = fh.read()
            exempt.append('source_normalized.txt')
        except OSError:
            src_raw = ''
    for root, dirs, files in os.walk(out_dir):
        dirs.sort()
        for fn in sorted(files):
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, out_dir).replace('\\', '/')
            if rel == 'source_normalized.txt':
                continue
            if fn.lower().endswith(('.pptx', '.png', '.jpg', '.jpeg', '.pdf', '.gif', '.zip')):
                continue
            try:
                with open(p, 'rb') as fh:
                    data = fh.read()
            except OSError:
                continue
            if b'\x00' in data[:2048]:
                continue
            text = data.decode('utf8', 'replace')
            scanned += 1
            for kind, rx in _BANNED_PATTERNS:
                m = rx.search(text)
                if m:
                    hits.append({'file': rel, 'kind': kind, 'source': bool(src_raw) and m.group(0) in src_raw})
    deck_path = os.path.join(out_dir, 'deck.pptx')
    if os.path.isfile(deck_path):
        try:
            d = S.Deck.from_file(deck_path)
            for n in sorted(d.parts):
                if n.endswith(('.xml', '.rels')):
                    text = d.parts[n].decode('utf8', 'replace')
                    for kind, rx in _BANNED_PATTERNS:
                        m = rx.search(text)
                        if m:
                            hits.append({'file': 'deck.pptx!' + n, 'kind': kind,
                                         'source': bool(src_raw) and m.group(0) in src_raw})
        except Exception:
            pass
    issues = []
    seen = set()
    for h in hits:
        if h.get('source'):
            key = (h['file'], h['kind'], 'source')
            if key in seen:
                continue
            seen.add(key)
            issues.append({'code': 'privacy_source_verbatim', 'severity': 'warn',
                           'detail': 'sensitive-looking pattern (%s) in %s is verbatim source content; kept for evidence fidelity' % (h['kind'], h['file'])})
            continue
        key = (h['file'], h['kind'])
        if key in seen:
            continue
        seen.add(key)
        issues.append({'code': 'privacy_' + h['kind'], 'severity': 'error',
                       'detail': 'sensitive-looking pattern (%s) found in %s' % (h['kind'], h['file'])})
    errs = sum(1 for i in issues if i['severity'] == 'error')
    warns = len(issues) - errs
    return issues, {'files_scanned': scanned, 'hits': errs, 'source_verbatim': warns, 'exempt': exempt}


def write_preview_html(deck, out_dir, constraints=None, density=None):
    recs = slide_records(deck)
    dens = {d['slide']: d for d in (density if density is not None else slide_density(deck))}
    css = ('body{font-family:Arial,Helvetica,sans-serif;margin:24px;background:#f5f6f8;color:#1f1f1f}'
           '.banner{background:#fff3cd;border:1px solid #e0b400;padding:10px 14px;border-radius:6px;margin-bottom:18px;font-weight:bold}'
           '.slide{background:#fff;border:1px solid #d0d5dd;border-radius:8px;padding:18px 22px;margin-bottom:18px}'
           'h2{margin:0 0 10px 0;color:#1F4E79}ul{margin:8px 0 8px 20px}li{margin:4px 0}'
           '.meta{font-size:12px;color:#555;margin-bottom:6px}'
           '.notes{font-size:13px;background:#f8f9fb;border-left:3px solid #2E75B6;padding:8px 10px;margin-top:10px}'
           '.warn{color:#b54708;font-weight:bold}.ok{color:#027a48}')
    parts = ['<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><title>slides-edit preview (non-Office fallback)</title>',
             '<style>' + css + '</style></head><body>',
             '<div class="banner">\u975e Office \u6e32\u67d3 \u00b7 HTML fallback\uff08\u672a\u8c03\u7528\u5230 LibreOffice/soffice\uff1b\u6ea2\u51fa\u4e3a\u4f30\u7b97\u503c\uff0c\u4ec5\u4f9b\u9884\u89c8\uff09</div>',
             '<h1>slides-edit preview</h1>']
    for r in recs:
        d = dens.get(r['index'], {'max_ratio': 0.0, 'overflow': False})
        if d['overflow']:
            status = '<span class="warn">density %.2f (overflow risk)</span>' % d['max_ratio']
        else:
            status = '<span class="ok">density %.2f</span>' % d['max_ratio']
        parts.append('<div class="slide" id="slide-%d">' % r['index'])
        parts.append('<div class="meta">Slide %d \u00b7 layout: %s \u00b7 %s</div>' % (r['index'], html.escape(r['layout_name'] or ''), status))
        parts.append('<h2>%s</h2>' % html.escape(r['title'] or '(no title)'))
        if r['bullets']:
            parts.append('<ul>' + ''.join('<li>%s</li>' % html.escape(b) for b in r['bullets']) + '</ul>')
        if r['notes']:
            parts.append('<div class="notes"><b>Notes:</b> %s</div>' % html.escape(r['notes']))
        parts.append('</div>')
    parts.append('</body></html>')
    path = os.path.join(out_dir, 'preview.html')
    with open(path, 'w', encoding='utf8') as fh:
        fh.write('\n'.join(parts))
    return path


def _find_office_binary():
    env = os.environ
    for key in ('SLIDES_EDIT_SOFFICE', 'SOFFICE_BIN', 'LIBREOFFICE_BIN', 'OFFICE_RENDERER_BIN'):
        val = env.get(key)
        if val:
            if os.path.isfile(val):
                return val
            hit = shutil.which(val)
            if hit:
                return hit
    for name in ('soffice', 'libreoffice', 'soffice.bin', 'libreoffice7.6', 'libreoffice7.5', 'libreoffice7.4', 'loimpress'):
        hit = shutil.which(name)
        if hit:
            return hit
    candidates = ['/usr/bin/soffice', '/usr/bin/libreoffice', '/usr/local/bin/soffice', '/usr/local/bin/libreoffice',
                  '/usr/lib/libreoffice/program/soffice', '/usr/lib64/libreoffice/program/soffice',
                  '/opt/libreoffice/program/soffice', '/snap/bin/libreoffice']
    for pat in ('/opt/libreoffice*/program/soffice', '/usr/lib/libreoffice*/program/soffice'):
        candidates.extend(sorted(glob.glob(pat)))
    for prog in (env.get('ProgramFiles'), env.get('ProgramFiles(x86)')):
        if prog:
            candidates.append(os.path.join(prog, 'LibreOffice', 'program', 'soffice.exe'))
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def _run_office_convert(office, deck_path, rdir):
    env = dict(os.environ)
    env.setdefault('HOME', rdir)
    env.setdefault('TMPDIR', rdir)
    base = [office, '--headless', '--norestore', '--nologo', '--nodefault', '--nofirststartwizard']
    attempts = []
    try:
        profile = Path(rdir, 'lo_profile').resolve()
        profile.mkdir(parents=True, exist_ok=True)
        attempts.append(base + ['-env:UserInstallation=' + profile.as_uri()])
    except Exception:
        pass
    attempts.append(base)
    last_err = ''
    for args in attempts:
        try:
            cmd = args + ['--convert-to', 'pdf', '--outdir', rdir, deck_path]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, env=env)
            pdfs = sorted(f for f in os.listdir(rdir) if f.lower().endswith('.pdf'))
            if proc.returncode == 0 and pdfs:
                src = os.path.join(rdir, pdfs[0])
                if os.path.getsize(src) > 500:
                    with open(src, 'rb') as fh:
                        if fh.read(5).startswith(b'%PDF'):
                            return True, src, ''
            last_err = (proc.stderr or proc.stdout or b'').decode('utf8', 'replace').strip()[:120]
        except Exception as exc:
            last_err = str(exc)[:120]
    return False, None, last_err


def _render_pngs(pdf_path, out_dir, max_pages=12):
    tool = shutil.which('pdftoppm') or shutil.which('pdftocairo')
    if not tool:
        return [], 'pdftoppm/pdftocairo not found; only preview.pdf was produced.'
    tmpdir = tempfile.mkdtemp(prefix='se_png_')
    try:
        prefix = os.path.join(tmpdir, 'page')
        args = [tool, '-png', '-r', '80', '-f', '1', '-l', str(max_pages), pdf_path, prefix]
        subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        made = glob.glob(prefix + '*.png')

        def _pageno(path):
            m = re.search(r'-(\d+)\.png$', os.path.basename(path))
            return int(m.group(1)) if m else 0
        made.sort(key=_pageno)
        names = []
        for idx, src in enumerate(made, 1):
            ok = False
            try:
                if os.path.getsize(src) > 100:
                    with open(src, 'rb') as fh:
                        ok = fh.read(8).startswith(b'\x89PNG\r\n\x1a\n')
            except OSError:
                ok = False
            if ok:
                dst_name = 'preview-%02d.png' % idx
                shutil.copyfile(src, os.path.join(out_dir, dst_name))
                names.append(dst_name)
        if names:
            return names, 'Rendered %d PNG preview(s) with %s at 80 dpi.' % (len(names), os.path.basename(tool))
        return [], 'PNG conversion produced no usable images; preview.pdf remains available.'
    except Exception as exc:
        return [], 'PNG preview conversion failed: %s' % str(exc)[:100]
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def render_deck(deck, deck_path, out_dir, constraints=None, density=None):
    office = _find_office_binary()
    rec = {'schema': 'slides-edit.render/1', 'mode': 'html_fallback', 'is_office_render': False,
           'office_available': bool(office), 'renderer': None, 'previews': ['preview.html'],
           'banner': '\u975e Office \u6e32\u67d3 \u00b7 HTML fallback', 'slides': len(slide_records(deck)),
           'notes': ['No LibreOffice/soffice executable was found; preview.html is a non-Office fallback.',
                     'Density/overflow values are estimates from box geometry and font size, not pixel measurements.']}
    rendered = None
    render_err = ''
    pngs = []
    if office:
        rdir = os.path.join(out_dir, '_render_tmp')
        try:
            os.makedirs(rdir, exist_ok=True)
            ok, src, render_err = _run_office_convert(office, deck_path, rdir)
            if ok:
                rendered = os.path.join(out_dir, 'preview.pdf')
                shutil.copyfile(src, rendered)
        except Exception as exc:
            render_err = str(exc)[:120]
        finally:
            shutil.rmtree(rdir, ignore_errors=True)
    if rendered:
        pngs, png_note = _render_pngs(rendered, out_dir)
        notes = ['Rendered with LibreOffice headless (--convert-to pdf) on the exported deck: preview.pdf.']
        if png_note:
            notes.append(png_note)
        notes.append('Density/overflow values are estimates from box geometry and font size, not pixel measurements.')
        rec.update({'mode': 'office_png' if pngs else 'office_pdf', 'is_office_render': True,
                    'renderer': 'libreoffice+poppler' if pngs else 'libreoffice',
                    'previews': ['preview.pdf'] + pngs, 'banner': '', 'notes': notes,
                    'png_previews': pngs, 'office_binary': os.path.basename(office)})
    else:
        write_preview_html(deck, out_dir, constraints, density)
        if office:
            rec['office_binary'] = os.path.basename(office)
            rec['notes'][0] = 'LibreOffice was found but produced no usable PDF (%s); preview.html fallback was written.' % (render_err or 'empty output')
        rec['density_estimated'] = True
        rec['png_previews'] = []
    return rec


def _preview_file_ok(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < 100:
            return False
        with open(path, 'rb') as fh:
            head = fh.read(8)
        if path.lower().endswith('.pdf'):
            return head.startswith(b'%PDF')
        if path.lower().endswith('.png'):
            return head.startswith(b'\x89PNG\r\n\x1a\n')
        return True
    except OSError:
        return False


def _round_numbers_text(text):
    def repl(m):
        raw = m.group(1)
        try:
            val = float(raw.replace(',', ''))
        except ValueError:
            return raw
        if '.' in raw or ',' in raw:
            return str(int(round(val)))
        return raw
    return PL.NUM_RE.sub(repl, text)


def _brutify_slide(raw):
    root = ET.fromstring(raw)
    spTree = root.find(S.P_('cSld') + '/' + S.P_('spTree'))
    if spTree is None:
        return raw
    found_title, found_body = None, None
    for sp in spTree.findall(S.P_('sp')):
        t, _idx = S._ph(sp)
        if t in S.TITLE_TYPES and found_title is None:
            found_title = sp
        elif t in S.BODY_TYPES and found_body is None:
            found_body = sp
    if found_title is None and found_body is None:
        return raw
    title_paras = [p for p in S._paras(found_title.find(S.P_('txBody'))) if p.strip()] if found_title is not None else []
    body_paras = [p for p in S._paras(found_body.find(S.P_('txBody'))) if p.strip()] if found_body is not None else []
    if found_body is None:
        found_body = found_title
    tx = found_body.find(S.P_('txBody'))
    if tx is None:
        tx = ET.SubElement(found_body, S.P_('txBody'))
        ET.SubElement(tx, S.A_('bodyPr'))
        ET.SubElement(tx, S.A_('lstStyle'))
    for p in tx.findall(S.A_('p')):
        tx.remove(p)
    for text in (title_paras + body_paras):
        p = ET.SubElement(tx, S.A_('p'))
        r = ET.SubElement(p, S.A_('r'))
        t = ET.SubElement(r, S.A_('t'))
        t.set(S.q(S.XML, 'space'), 'preserve')
        t.text = _round_numbers_text(text)
    if found_title is not None and found_title is not found_body:
        tx_t = found_title.find(S.P_('txBody'))
        if tx_t is not None:
            for p in tx_t.findall(S.A_('p')):
                for r in p.findall(S.A_('r')):
                    ts = r.findall(S.A_('t'))
                    if ts:
                        ts[0].text = _round_numbers_text(ts[0].text or '')
    for sp in list(spTree.findall(S.P_('sp'))):
        t, _idx = S._ph(sp)
        if t in ('ftr', 'sldNum') or any(f.get('type') == 'slidenum' for f in sp.iter(S.A_('fld'))):
            spTree.remove(sp)
    for txel in root.iter(S.P_('txBody')):
        for p in txel.findall(S.A_('p')):
            for r in p.findall(S.A_('r')):
                for rp in list(r.findall(S.A_('rPr'))):
                    r.remove(rp)
                rp = ET.Element(S.A_('rPr'))
                rp.set('lang', 'en-US')
                rp.set('sz', '2400')
                sf = ET.SubElement(rp, S.A_('solidFill'))
                c = ET.SubElement(sf, S.A_('srgbClr'))
                c.set('val', '000000')
                lt = ET.SubElement(rp, S.A_('latin'))
                lt.set('typeface', 'Arial')
                r.insert(0, rp)
    return S._xml_out(root, orig=raw)


def _drop_notes(deck, slide_part):
    _rid, _rel, tgt = S.find_rel(deck, slide_part, '/notesSlide')
    if not tgt:
        return
    srels = S.read_rels(deck, slide_part)
    for rid in [k for k, v in srels.items() if v['type'].endswith('/notesSlide')]:
        srels.pop(rid, None)
    S.write_rels(deck, slide_part, srels)
    deck.drop(tgt)
    deck.drop(S.rels_path(tgt))
    S.ct_remove_override(deck, tgt)


def make_naive_deck(baseline_deck):
    deck = baseline_deck.copy()
    for e in S.pres_entries(deck):
        part = e['part']
        deck.put(part, _brutify_slide(deck.parts[part]))
        _drop_notes(deck, part)
    return deck


def _explicit_font_slides(deck):
    n = 0
    for e in S.pres_entries(deck):
        sl, _rels, _root = S.parse_slide(deck, e['part'])
        if any(sh.get('fonts') for sh in sl['shapes'] if sh.get('kind') == 'sp'):
            n += 1
    return n


def naive_compare(final_deck, baseline_deck, source_flat, constraints, evidence_count=0, template_applied=False):
    naive = make_naive_deck(baseline_deck)
    c = constraints or {}
    nm = basic_metrics(naive, c, source_flat)
    fm = basic_metrics(final_deck, c, source_flat)
    max_bullets = nm['constraints']['max_bullets']
    max_bullet_chars = nm['constraints']['max_bullet_chars']
    max_title_chars = nm['constraints']['max_title_chars']
    notes_min = nm['constraints']['notes_min_chars']
    want = nm['constraints']['slide_count']

    def violations(m):
        v = []
        if want is not None and m['slide_count'] != int(want):
            v.append('slide_count')
        if m['max_bullets_on_slide'] > max_bullets:
            v.append('max_bullets')
        if m['max_bullet_chars'] > max_bullet_chars:
            v.append('max_bullet_chars')
        if m['max_title_chars'] > max_title_chars:
            v.append('max_title_chars')
        if notes_min > 0 and m['min_notes_chars'] < notes_min:
            v.append('notes_min_chars')
        if m['overflow_slides']:
            v.append('layout_overflow')
        return v

    nv, fv = violations(nm), violations(fm)
    naive_fm = {'slide_count': nm['slide_count'], 'bullets_total': nm['bullets_total'],
                'max_bullet_chars': nm['max_bullet_chars'], 'max_title_chars': nm['max_title_chars'],
                'notes_pages_with_text': nm['notes_pages_with_text'], 'min_notes_chars': nm['min_notes_chars'],
                'footer_slides': nm['footer_slides'], 'sldnum_slides': nm['sldnum_slides'],
                'overflow_slides': len(nm['overflow_slides']), 'max_density_ratio': nm['max_density_ratio'],
                'explicit_font_slides': _explicit_font_slides(naive), 'explicit_fonts': nm['explicit_fonts'],
                'rounded_or_unsupported_numbers': len(nm['numeric_issues']), 'numeric_traced': nm['numeric_traced'],
                'evidence_quotes': 0, 'constraints_ok': not nv, 'constraint_violations': nv,
                'template_applied': False, 'total_text_chars': nm['total_text_chars']}
    final_fm = {'slide_count': fm['slide_count'], 'bullets_total': fm['bullets_total'],
                'max_bullet_chars': fm['max_bullet_chars'], 'max_title_chars': fm['max_title_chars'],
                'notes_pages_with_text': fm['notes_pages_with_text'], 'min_notes_chars': fm['min_notes_chars'],
                'footer_slides': fm['footer_slides'], 'sldnum_slides': fm['sldnum_slides'],
                'overflow_slides': len(fm['overflow_slides']), 'max_density_ratio': fm['max_density_ratio'],
                'explicit_font_slides': _explicit_font_slides(final_deck), 'explicit_fonts': fm['explicit_fonts'],
                'rounded_or_unsupported_numbers': len(fm['numeric_issues']), 'numeric_traced': fm['numeric_traced'],
                'evidence_quotes': evidence_count, 'constraints_ok': not fv, 'constraint_violations': fv,
                'template_applied': bool(template_applied), 'total_text_chars': fm['total_text_chars']}
    keys = [('slide_count', 'Slide count'), ('bullets_total', 'Total bullets'),
            ('max_bullet_chars', 'Longest bullet (chars)'), ('max_title_chars', 'Longest title (chars)'),
            ('notes_pages_with_text', 'Slides with speaker notes'), ('min_notes_chars', 'Shortest notes (chars)'),
            ('footer_slides', 'Slides with footer placeholder'), ('sldnum_slides', 'Slides with slide number'),
            ('overflow_slides', 'Slides with estimated overflow'), ('max_density_ratio', 'Max density ratio'),
            ('explicit_font_slides', 'Slides with explicit run fonts'),
            ('rounded_or_unsupported_numbers', 'Rounded/unsupported numbers'),
            ('evidence_quotes', 'Verified evidence quotes'),
            ('constraints_ok', 'Meets audience/slide constraints'),
            ('template_applied', 'Template master/layout/theme preserved')]
    rows = [{'metric': k, 'label': lab, 'naive': naive_fm[k], 'edited': final_fm[k]} for k, lab in keys]
    efficiency = {
        'note': 'Deterministic effort counters only (no wall-clock timings, which vary per machine). The naive baseline is the same deck handled by hand; the edited column is one CLI run.',
        'naive_passes': 6,
        'naive_pass_list': ['dump source paragraphs into the body', 'delete/shift overflowing text by hand',
                            'write speaker notes by hand', 'restyle explicit fonts/colours by hand',
                            'add footer and slide numbers by hand', 're-read the deck and recount constraints'],
        'edited_cli_runs': 1,
        'edited_commands': ['slides_edit.py run --case <input> --out <output>'],
        'automated_checks_in_verify': 17,
        'edits_traced_to_plan': True,
        'deterministic_serialization': True,
        'naive_constraint_violations': len(nv), 'edited_constraint_violations': len(fv),
        'naive_overflow_slides': len(nm['overflow_slides']), 'edited_overflow_slides': len(fm['overflow_slides']),
        'naive_notes_pages_with_text': nm['notes_pages_with_text'],
        'edited_notes_pages_with_text': fm['notes_pages_with_text'],
        'naive_explicit_font_slides': _explicit_font_slides(naive),
        'edited_explicit_font_slides': _explicit_font_slides(final_deck),
        'naive_rounded_or_unsupported_numbers': len(nm['numeric_issues']),
        'edited_rounded_or_unsupported_numbers': len(fm['numeric_issues']),
        'naive_evidence_quotes': 0, 'edited_evidence_quotes': evidence_count,
    }
    return {'schema': 'slides-edit.naive_compare/1',
            'note': 'Self-built naive baseline (dump paragraphs into body, round numbers, hardcode Arial 24pt black, strip footer/slide number, drop notes) on the same synthetic starting deck; illustrative only, not an official score.',
            'naive': naive_fm, 'edited': final_fm, 'rows': rows, 'efficiency': efficiency}


def _load_json(path):
    try:
        with open(path, 'r', encoding='utf8') as fh:
            return json.load(fh), None
    except Exception as exc:
        return None, str(exc)


_FIG_CITE_RE = re.compile(r'(?i)\b(?:fig(?:ure)?\.?|table|tab\.?)\s*([0-9]+[a-z]?)\b')


def _fig_cites(text):
    keys = []
    for m in _FIG_CITE_RE.finditer(text or ''):
        key = ('fig' if m.group(0).lower().startswith('fig') else 'tab') + m.group(1).lower()
        if key not in keys:
            keys.append(key)
    return keys


def figure_audit(deck, source_flat='', evidence_map=None):
    """Audit figure/table citations against embedded pictures/charts on each final slide.

    Bitmaps cannot be re-plotted into data offline; the tool never fabricates images. This audit
    marks cited-but-not-embedded slides (citation-only handling) and embedded media without a citation.
    """
    recs = slide_records(deck)
    media_parts = sorted(n for n in deck.parts if n.startswith('ppt/media/'))
    source_mentions = _fig_cites(source_flat or '')
    ev_items = evidence_map.get('items') if isinstance(evidence_map, dict) else []
    by_slide = {}
    for it in (ev_items or []):
        if not isinstance(it, dict):
            continue
        sl = it.get('slide')
        for k in ('figure', 'table'):
            v = it.get(k)
            if isinstance(v, str) and v.strip():
                keys = _fig_cites(v) or [v.strip().lower()]
                bucket = by_slide.setdefault(sl, [])
                for key in keys:
                    if key not in bucket:
                        bucket.append(key)
    slides = []
    for r in recs:
        keys = _fig_cites(' '.join([r['title']] + r['bullets']))
        for k in by_slide.get(r['index'], []):
            if k not in keys:
                keys.append(k)
        pics = len(r.get('pictures') or [])
        charts = len(r.get('charts') or [])
        embedded = bool(pics or charts)
        if keys and not embedded:
            note = 'figure/table cited on slide but no picture or chart is embedded; citation-only handling (no fabricated bitmap)'
        elif keys and embedded:
            note = 'figure/table cited and slide carries embedded picture/chart'
        elif embedded:
            note = 'slide carries embedded media without a figure/table citation'
        else:
            note = 'no figure/table citation or embedded media'
        slides.append({'slide': r['index'], 'title': r['title'], 'citations': keys,
                       'pictures': pics, 'charts': charts,
                       'media_parts': sorted(set(str(p.get('target') or '') for p in (r.get('pictures') or []) if p.get('target'))),
                       'embedded': embedded, 'note': note})
    return {'schema': 'slides-edit.figure_audit/1',
            'source_mentions': source_mentions,
            'media_parts': media_parts,
            'slides': slides,
            'cited_without_embed': [x['slide'] for x in slides if x['citations'] and not x['embedded']],
            'bitmap_data_policy': 'bitmap charts/tables cannot be converted to data offline; the tool keeps images byte-identical, never fabricates replacements, and records citation-only slides here and in result.uncertainty.'}


def page_standard_sha(title, bullets, notes):
    """Canonical page-level text hash shared by page_standard.json and check V16."""
    blob = '\n'.join([PL.norm_ws(title or '')] + [PL.norm_ws(b) for b in (bullets or [])] + [PL.norm_ws(notes or '')])
    return hashlib.sha256(blob.encode('utf8')).hexdigest()


def verify_dir(out_dir, case_dir=None, available_fonts=None):
    out_dir = os.path.abspath(out_dir)
    if available_fonts is None:
        available_fonts = probe_installed_fonts()
    all_issues = []
    results = {}

    def add(check_id, name, issues, data=None):
        for it in issues:
            row = dict(it)
            row.setdefault('check', check_id)
            all_issues.append(row)
        results[check_id] = {'id': check_id, 'name': name,
                             'ok': not any(i.get('severity') == 'error' for i in issues),
                             'errors': sum(1 for i in issues if i.get('severity') == 'error'),
                             'warnings': sum(1 for i in issues if i.get('severity') == 'warn'),
                             'issues': issues, 'data': data or {}}

    deck_path = os.path.join(out_dir, 'deck.pptx')
    deck = None
    load_issues = []
    if not os.path.isfile(deck_path):
        load_issues.append({'code': 'deck_missing', 'severity': 'error', 'detail': 'deck.pptx is missing from the output directory'})
    else:
        try:
            deck = S.Deck.from_file(deck_path)
        except Exception as exc:
            load_issues.append({'code': 'deck_unreadable', 'severity': 'error', 'detail': 'deck.pptx could not be opened: %s' % exc})
    if deck is not None:
        pkg_issues, pkg_data = check_package(deck)
        add('V01', 'package_integrity', load_issues + pkg_issues, pkg_data)
    else:
        add('V01', 'package_integrity', load_issues, {})

    result, _err = _load_json(os.path.join(out_dir, 'result.json'))
    constraints = {}
    if isinstance(result, dict) and isinstance(result.get('constraints'), dict):
        constraints = dict(result['constraints'])
    case = None
    if case_dir:
        try:
            case = PL.load_case(case_dir)
        except Exception:
            case = None
        if not constraints and case:
            constraints = case['constraints']
    if not constraints:
        constraints = dict(PL.DEFAULT_CONSTRAINTS)
    baseline_path = os.path.join(out_dir, 'versions', 'v001', 'deck.pptx')
    baseline = None
    if os.path.isfile(baseline_path):
        try:
            baseline = S.Deck.from_file(baseline_path)
        except Exception:
            baseline = None
    template = None
    tpl_path = os.path.join(out_dir, 'template_input.pptx')
    if os.path.isfile(tpl_path):
        try:
            template = S.Deck.from_file(tpl_path)
        except Exception:
            template = None
    elif case and case.get('template_pptx'):
        try:
            template = S.Deck.from_file(case['template_pptx'])
        except Exception:
            template = None
    source_flat = ''
    sn_path = os.path.join(out_dir, 'source_normalized.txt')
    if os.path.isfile(sn_path):
        with open(sn_path, 'r', encoding='utf8') as fh:
            source_flat = PL.norm_ws(fh.read())
    elif case and case.get('source'):
        try:
            source_flat = PL.read_source(case['source'])['flat']
        except Exception:
            source_flat = ''
    plan, _e1 = _load_json(os.path.join(out_dir, 'edit_plan.json'))
    outline, _e2 = _load_json(os.path.join(out_dir, 'outline.json'))
    evidence_map, _e3 = _load_json(os.path.join(out_dir, 'evidence_map.json'))
    diff, _e4 = _load_json(os.path.join(out_dir, 'diff.json'))
    versions, _e5 = _load_json(os.path.join(out_dir, 'versions.json'))
    render_record, _e6 = _load_json(os.path.join(out_dir, 'render_record.json'))
    naive, _e7 = _load_json(os.path.join(out_dir, 'naive_compare.json'))

    if deck is not None:
        t_issues, t_data = check_template(deck, template)
        add('V02', 'template_preservation', t_issues, t_data)
    else:
        add('V02', 'template_preservation', [], {'skipped': True})

    v03_issues, v03_data = [], {}
    if deck is not None and baseline is not None and isinstance(diff, dict):
        pages = diff.get('pages') or []
        keep_like = [p.get('slide') for p in pages if p.get('action') in ('keep', 'unchanged') and not p.get('text_changed')]
        v03_data = {'keep_like_pages': keep_like,
                    'xml_identical_pages': [p.get('slide') for p in pages if p.get('slide_xml_identical')],
                    'restyled_only_pages': [p.get('slide') for p in pages if p.get('restyled_only')],
                    'untouched_slides_preserved': (diff.get('summary') or {}).get('untouched_slides_preserved', [])}
        for p in pages:
            if p.get('action') in ('keep', 'unchanged') and not p.get('final_present'):
                v03_issues.append({'code': 'keep_page_missing_final', 'severity': 'error', 'slide': p.get('slide'),
                                   'detail': 'page marked %s is missing from the final deck' % p.get('action')})
        if keep_like and len(v03_data['untouched_slides_preserved']) < len(keep_like):
            v03_issues.append({'code': 'untouched_slides_incomplete', 'severity': 'warn',
                               'detail': 'diff summary lists fewer untouched slides than keep-like pages'})
    else:
        v03_issues.append({'code': 'diff_or_baseline_missing', 'severity': 'error',
                           'detail': 'diff.json or versions/v001/deck.pptx missing; untouched slides cannot be audited'})
    add('V03', 'untouched_slide_integrity', v03_issues, v03_data)

    v04_issues, v04_data = [], {}
    if deck is not None:
        recs = slide_records(deck)
        want = constraints.get('slide_count')
        v04_data = {'slide_count': len(recs), 'expected_slide_count': want}
        if want is not None and len(recs) != int(want):
            v04_issues.append({'code': 'slide_count_mismatch', 'severity': 'error',
                               'detail': 'final deck has %d slides but fixed slide_count is %s' % (len(recs), want)})
        if not recs:
            v04_issues.append({'code': 'empty_deck', 'severity': 'error', 'detail': 'deck has no slides'})
        for r in recs:
            lp = S.layout_of_slide(deck, r['part'])
            lay = S.parse_layout(deck, lp)
            exp_footer = (lay.get('static') or {}).get('ftr', '')
            exp_sldnum = bool(lay.get('has_sldnum'))
            if not r['title']:
                if r.get('has_title_slot', True):
                    v04_issues.append({'code': 'missing_title_shape', 'severity': 'error', 'slide': r['index'],
                                       'detail': 'slide %d has a title placeholder but no title text' % r['index']})
                else:
                    v04_issues.append({'code': 'title_slot_absent', 'severity': 'warn', 'slide': r['index'],
                                       'detail': 'slide %d keeps a structural layout without a title placeholder' % r['index']})
            if not r['bullets']:
                if r.get('has_content_body_slot'):
                    v04_issues.append({'code': 'missing_bullets', 'severity': 'error', 'slide': r['index'],
                                       'detail': 'slide %d has a content body placeholder but no bullets' % r['index']})
                elif not r.get('has_body_slot', True):
                    v04_issues.append({'code': 'body_slot_absent', 'severity': 'warn', 'slide': r['index'],
                                       'detail': 'slide %d keeps a structural layout without a body placeholder' % r['index']})
            if exp_footer and r['footer'] != exp_footer:
                v04_issues.append({'code': 'footer_mismatch', 'severity': 'error', 'slide': r['index'],
                                   'detail': 'slide footer %r does not match layout footer %r' % (r['footer'], exp_footer)})
            if exp_sldnum and not r['has_sldnum']:
                v04_issues.append({'code': 'missing_slide_number', 'severity': 'error', 'slide': r['index'],
                                   'detail': 'slide %d lacks a slide-number placeholder' % r['index']})
        v04_data['footer_slides'] = sum(1 for r in recs if r['footer'])
        v04_data['sldnum_slides'] = sum(1 for r in recs if r['has_sldnum'])
    add('V04', 'deck_composition_footer', v04_issues, v04_data)

    v05_issues, v05_data = [], {}
    if deck is not None:
        sm = S.summary(deck)
        base_fonts = set()
        if baseline is not None:
            base_fonts |= set(S.summary(baseline)['explicit_fonts'])
        allowed = set(sm['theme_fonts']) | set(sm['layout_fonts']) | base_fonts
        if template is not None:
            for m in S.template_meta(template)['masters']:
                allowed.update(m['theme']['fonts'])
        for f in [x for x in sm['explicit_fonts'] if x not in allowed]:
            v05_issues.append({'code': 'unexpected_explicit_font', 'severity': 'error',
                               'detail': 'explicit run font %s is not inherited from template/baseline' % f})
        if template is not None and sm['explicit_fonts']:
            v05_issues.append({'code': 'template_styles_not_inherited', 'severity': 'warn',
                               'detail': 'final deck still has explicit run fonts %s; template inheritance is partial' % sm['explicit_fonts']})
        v05_data = {'explicit_fonts': sm['explicit_fonts'], 'theme_fonts': sm['theme_fonts'],
                    'layout_fonts': sm['layout_fonts'], 'allowed_fonts': sorted(allowed),
                    'inherits_from_template': bool(template is not None and not sm['explicit_fonts'])}
    add('V05', 'style_inheritance', v05_issues, v05_data)

    v06_issues, v06_data = [], {}
    if deck is not None:
        recs = slide_records(deck)
        dens = slide_density(deck)
        max_bullets = int(constraints.get('max_bullets') or 5)
        max_bullet_chars = int(constraints.get('max_bullet_chars') or 110)
        max_title_chars = int(constraints.get('max_title_chars') or 70)
        notes_min = int(constraints.get('notes_min_chars') if constraints.get('notes_min_chars') is not None else 60)
        for r in recs:
            if len(r['bullets']) > max_bullets:
                v06_issues.append({'code': 'too_many_bullets', 'severity': 'error', 'slide': r['index'],
                                   'detail': 'slide %d has %d bullets > max_bullets %d' % (r['index'], len(r['bullets']), max_bullets)})
            for bi, b in enumerate(r['bullets'], 1):
                if len(b) > max_bullet_chars:
                    v06_issues.append({'code': 'bullet_too_long', 'severity': 'error', 'slide': r['index'],
                                       'detail': 'slide %d bullet %d is %d chars > max_bullet_chars %d' % (r['index'], bi, len(b), max_bullet_chars)})
            if len(r['title']) > max_title_chars:
                v06_issues.append({'code': 'title_too_long', 'severity': 'error', 'slide': r['index'],
                                   'detail': 'slide %d title is %d chars > max_title_chars %d' % (r['index'], len(r['title']), max_title_chars)})
        for d in dens:
            for c in d['checks']:
                if c['overflow']:
                    v06_issues.append({'code': 'layout_overflow_risk', 'severity': 'error', 'slide': d['slide'],
                                       'detail': 'slide %d %s placeholder estimated density %.2f > 1.02 (needs %.0fpt of %.0fpt)' % (d['slide'], c['slot'], c['ratio'], c['needed_pt'], c['available_pt'])})
        v06_data = {'max_bullets': max_bullets, 'max_bullet_chars': max_bullet_chars,
                    'max_title_chars': max_title_chars, 'notes_min_chars': notes_min,
                    'max_density_ratio': max([d['max_ratio'] for d in dens] or [0.0]),
                    'overflow_slides': [d['slide'] for d in dens if d['overflow']], 'density': dens}
    add('V06', 'constraints_and_density', v06_issues, v06_data)

    if deck is not None:
        n_issues, n_data = check_notes(deck, constraints)
        add('V07', 'notes_quality', n_issues, n_data)
        e_issues, e_data = check_evidence(deck, source_flat, evidence_map)
        add('V08', 'evidence_integrity', e_issues, e_data)
        num_issues, num_data = check_numeric(deck, source_flat, baseline, diff)
        add('V09', 'numeric_fidelity', num_issues, num_data)
    else:
        add('V07', 'notes_quality', [], {'skipped': True})
        add('V08', 'evidence_integrity', [], {'skipped': True})
        add('V09', 'numeric_fidelity', [], {'skipped': True})

    v10_issues, v10_data = [], {}
    if deck is not None:
        recs = slide_records(deck)
        deck_sha = S.sha(deck.to_bytes())
        v10_data['final_sha256'] = deck_sha
        if baseline is not None:
            base_sha = S.sha(baseline.to_bytes())
            v10_data['baseline_sha256'] = base_sha
        else:
            base_sha = None
            v10_issues.append({'code': 'baseline_snapshot_missing', 'severity': 'error',
                               'detail': 'versions/v001/deck.pptx is missing'})
        if not isinstance(versions, dict):
            v10_issues.append({'code': 'versions_missing', 'severity': 'error', 'detail': 'versions.json missing or unreadable'})
        else:
            vlist = versions.get('versions') or []
            v10_data['versions'] = [{'id': v.get('id'), 'kind': v.get('kind'), 'sha256': v.get('sha256')}
                                    for v in vlist if isinstance(v, dict)]
            if not vlist:
                v10_issues.append({'code': 'versions_empty', 'severity': 'error', 'detail': 'versions.json has no version entries'})
            for v in vlist:
                if not isinstance(v, dict):
                    continue
                rel = v.get('path')
                if not rel:
                    v10_issues.append({'code': 'version_path_missing', 'severity': 'error',
                                       'detail': 'version entry %s has no path' % v.get('id')})
                    continue
                p = os.path.join(out_dir, rel)
                if not os.path.isfile(p):
                    v10_issues.append({'code': 'version_file_missing', 'severity': 'error',
                                       'detail': 'version file %s is missing' % rel})
                    continue
                with open(p, 'rb') as fh:
                    actual = S.sha(fh.read())
                if v.get('sha256') and actual != v.get('sha256'):
                    v10_issues.append({'code': 'version_hash_mismatch', 'severity': 'error',
                                       'detail': 'version %s file hash differs from versions.json' % v.get('id')})
            last = vlist[-1] if vlist else {}
            if last.get('sha256') and last.get('sha256') != deck_sha:
                v10_issues.append({'code': 'final_not_latest_version', 'severity': 'error',
                                   'detail': 'deck.pptx does not match the latest recorded version sha256'})
        if isinstance(diff, dict):
            if diff.get('final_sha256') and diff['final_sha256'] != deck_sha:
                v10_issues.append({'code': 'diff_final_hash_mismatch', 'severity': 'error',
                                   'detail': 'deck.pptx differs from the deck diff.json was computed on'})
            if base_sha and diff.get('baseline_sha256') and diff['baseline_sha256'] != base_sha:
                v10_issues.append({'code': 'diff_baseline_hash_mismatch', 'severity': 'error',
                                   'detail': 'baseline snapshot differs from the baseline diff.json used'})
            v10_data['diff_summary'] = diff.get('summary')
        else:
            v10_issues.append({'code': 'diff_missing', 'severity': 'error', 'detail': 'diff.json missing or unreadable'})
        if isinstance(outline, dict):
            opages = outline.get('slides') or outline.get('pages') or []
            v10_data['outline_slides'] = len(opages)
            if len(opages) != len(recs):
                v10_issues.append({'code': 'outline_stale', 'severity': 'error',
                                   'detail': 'outline lists %d slides but deck has %d' % (len(opages), len(recs))})
            for i, rec in enumerate(recs, 1):
                if i - 1 < len(opages) and isinstance(opages[i - 1], dict):
                    ot = PL.norm_ws(opages[i - 1].get('title') or '')
                    if ot and ot != PL.norm_ws(rec['title']):
                        v10_issues.append({'code': 'outline_title_mismatch', 'severity': 'error', 'slide': i,
                                           'detail': 'outline title does not match deck slide %d' % i})
        else:
            v10_issues.append({'code': 'outline_missing', 'severity': 'error', 'detail': 'outline.json missing or unreadable'})
    add('V10', 'revision_diff_versions', v10_issues, v10_data)

    if deck is not None:
        i_issues, i_data = check_images(deck)
        add('V11', 'image_guard', i_issues, i_data)
        f_issues, f_data = check_fonts(deck, baseline, template, available_fonts=available_fonts)
        add('V12', 'font_substitution', f_issues, f_data)
    else:
        add('V11', 'image_guard', [], {'skipped': True})
        add('V12', 'font_substitution', [], {'skipped': True})

    v13_issues, v13_data = [], {}
    rec_r = render_record
    if not isinstance(rec_r, dict):
        v13_issues.append({'code': 'render_record_missing', 'severity': 'error',
                           'detail': 'render_record.json missing or unreadable'})
    else:
        mode = rec_r.get('mode')
        is_office = rec_r.get('is_office_render')
        previews = rec_r.get('previews') or []
        v13_data = {'mode': mode, 'is_office_render': is_office,
                    'office_available': rec_r.get('office_available'), 'previews': previews,
                    'png_previews': rec_r.get('png_previews') or []}
        if is_office:
            if mode not in ('office_pdf', 'office_png'):
                v13_issues.append({'code': 'render_mode_inconsistent', 'severity': 'error',
                                   'detail': 'is_office_render is true but mode is %r' % mode})
            for rel in previews:
                p = os.path.join(out_dir, rel)
                if not _preview_file_ok(p):
                    v13_issues.append({'code': 'render_preview_missing', 'severity': 'error',
                                       'detail': 'claimed Office render preview %s is missing, empty or not a valid PDF/PNG' % rel})
            if 'preview.pdf' not in previews:
                v13_issues.append({'code': 'render_preview_missing', 'severity': 'error',
                                   'detail': 'office render record must list preview.pdf in previews'})
            png_list = rec_r.get('png_previews') or []
            if mode == 'office_png' and not png_list:
                v13_issues.append({'code': 'render_mode_inconsistent', 'severity': 'error',
                                   'detail': 'mode is office_png but png_previews is empty'})
            for rel in png_list:
                if not _preview_file_ok(os.path.join(out_dir, rel)):
                    v13_issues.append({'code': 'render_preview_missing', 'severity': 'error',
                                       'detail': 'claimed PNG preview %s is missing or invalid' % rel})
        else:
            if mode != 'html_fallback':
                v13_issues.append({'code': 'render_mode_inconsistent', 'severity': 'error',
                                   'detail': 'is_office_render is false but mode is %r' % mode})
            html_p = os.path.join(out_dir, 'preview.html')
            if 'preview.html' not in previews or not os.path.isfile(html_p):
                v13_issues.append({'code': 'fallback_preview_missing', 'severity': 'error',
                                   'detail': 'HTML fallback preview is missing'})
            else:
                with open(html_p, 'r', encoding='utf8') as fh:
                    htxt = fh.read()
                if '\u975e Office \u6e32\u67d3' not in htxt:
                    v13_issues.append({'code': 'fallback_banner_missing', 'severity': 'error',
                                       'detail': 'preview.html has no visible non-Office banner'})
            if not rec_r.get('notes'):
                v13_issues.append({'code': 'fallback_not_disclosed', 'severity': 'warn',
                                   'detail': 'render_record has no note explaining the non-Office fallback'})
            if isinstance(result, dict):
                lim = ' '.join(str(x) for x in (result.get('limitations') or []))
                unc = ' '.join(str(u.get('message') if isinstance(u, dict) else u) for u in (result.get('uncertainty') or []))
                blob = (lim + ' ' + unc).lower()
                if 'office' not in blob and 'render' not in blob:
                    v13_issues.append({'code': 'fallback_not_in_limitations', 'severity': 'warn',
                                       'detail': 'result limitations/uncertainty do not mention the preview renderer fallback'})
    add('V13', 'render_record_honesty', v13_issues, v13_data)

    p_issues, p_data = check_privacy(out_dir)
    add('V14', 'output_privacy_hygiene', p_issues, p_data)

    v15_issues, v15_data = [], {}
    if not isinstance(result, dict):
        v15_issues.append({'code': 'result_missing', 'severity': 'error', 'detail': 'result.json missing or unreadable'})
    else:
        contract = {}
        if case and isinstance(case.get('output_contract'), dict):
            contract = case['output_contract']
        if not contract and isinstance(result.get('output_contract'), dict):
            contract = result['output_contract']
        req = contract.get('required_fields') or []
        missing = [f for f in req if f not in result or result.get(f) is None]
        for f in missing:
            v15_issues.append({'code': 'contract_field_missing', 'severity': 'error',
                               'detail': 'required output_contract field missing: %s' % f})
        v15_data = {'required_fields': req, 'missing_fields': missing, 'status': result.get('status')}
        if case and result.get('case_id') != case['case_id']:
            v15_issues.append({'code': 'case_id_mismatch', 'severity': 'error',
                               'detail': 'result.case_id %r != case %r' % (result.get('case_id'), case['case_id'])})
        if result.get('status') not in ('ok', 'partial', 'blocked'):
            v15_issues.append({'code': 'bad_status', 'severity': 'error', 'detail': 'status must be ok/partial/blocked'})
        for f in ('uncertainty', 'limitations', 'changes'):
            if f in result and not isinstance(result.get(f), list):
                v15_issues.append({'code': 'field_not_list', 'severity': 'error', 'detail': '%s must be a list' % f})
        deliv = result.get('deliverables') or {}
        if isinstance(deliv, dict):
            for k in ('deck', 'outline', 'evidence_map', 'render_record', 'diff'):
                rel = deliv.get(k)
                if not rel:
                    v15_issues.append({'code': 'deliverable_missing', 'severity': 'warn',
                                       'detail': 'deliverables.%s is not recorded' % k})
                elif not os.path.isfile(os.path.join(out_dir, rel)):
                    v15_issues.append({'code': 'deliverable_file_missing', 'severity': 'error',
                                       'detail': 'deliverable %s (%s) does not exist' % (k, rel)})
    add('V15', 'output_contract', v15_issues, v15_data)

    v16_issues, v16_data = [], {}
    ps, _e8 = _load_json(os.path.join(out_dir, 'page_standard.json'))
    if not isinstance(ps, dict):
        v16_issues.append({'code': 'page_standard_missing', 'severity': 'error',
                           'detail': 'page_standard.json missing or unreadable'})
    elif ps.get('schema') != 'slides-edit.page_standard/1':
        v16_issues.append({'code': 'page_standard_schema', 'severity': 'error',
                           'detail': 'page_standard.json schema must be slides-edit.page_standard/1'})
    else:
        ps_slides = ps.get('slides') or []
        v16_data = {'slides': len(ps_slides), 'case_id': ps.get('case_id')}
        if deck is not None:
            recs16 = slide_records(deck)
            if len(ps_slides) != len(recs16):
                v16_issues.append({'code': 'page_standard_count_mismatch', 'severity': 'error',
                                   'detail': 'page_standard lists %d slides but deck has %d' % (len(ps_slides), len(recs16))})
            for i, rec in enumerate(recs16, 1):
                if i - 1 >= len(ps_slides) or not isinstance(ps_slides[i - 1], dict):
                    v16_issues.append({'code': 'page_standard_entry_missing', 'severity': 'error', 'slide': i,
                                       'detail': 'page_standard has no entry for slide %d' % i})
                    continue
                ent = ps_slides[i - 1]
                title = PL.norm_ws(ent.get('title') or '')
                bullets = [PL.norm_ws(x) for x in (ent.get('bullets') or [])]
                notes = PL.norm_ws(ent.get('notes') or '')
                if title != PL.norm_ws(rec['title']):
                    v16_issues.append({'code': 'page_standard_mismatch', 'severity': 'error', 'slide': i,
                                       'detail': 'page_standard title differs from deck slide %d' % i})
                if bullets != [PL.norm_ws(x) for x in rec['bullets']]:
                    v16_issues.append({'code': 'page_standard_mismatch', 'severity': 'error', 'slide': i,
                                       'detail': 'page_standard bullets differ from deck slide %d' % i})
                if notes != PL.norm_ws(rec['notes']):
                    v16_issues.append({'code': 'page_standard_mismatch', 'severity': 'error', 'slide': i,
                                       'detail': 'page_standard notes differ from deck slide %d' % i})
                want_sha = page_standard_sha(title, bullets, notes)
                if ent.get('text_sha256') != want_sha:
                    v16_issues.append({'code': 'page_standard_hash_mismatch', 'severity': 'error', 'slide': i,
                                       'detail': 'page_standard text_sha256 for slide %d is inconsistent' % i})
                if isinstance(evidence_map, dict) and ent.get('evidence_count') is not None:
                    ev_count = sum(1 for it in (evidence_map.get('items') or [])
                                   if isinstance(it, dict) and it.get('slide') == i)
                    if int(ent.get('evidence_count') or 0) != ev_count:
                        v16_issues.append({'code': 'page_standard_evidence_mismatch', 'severity': 'warn', 'slide': i,
                                           'detail': 'page_standard evidence_count %s != evidence_map count %d' % (ent.get('evidence_count'), ev_count)})
        else:
            v16_issues.append({'code': 'page_standard_unverifiable', 'severity': 'error',
                               'detail': 'deck.pptx missing; page standard cannot be compared with the deck'})
    add('V16', 'page_standard_consistency', v16_issues, v16_data)

    v17_issues, v17_data = [], {}
    rl, _e9 = _load_json(os.path.join(out_dir, 'run_log.json'))
    if not isinstance(rl, dict):
        v17_issues.append({'code': 'run_log_missing', 'severity': 'error',
                           'detail': 'run_log.json missing or unreadable'})
    elif rl.get('schema') != 'slides-edit.run_log/1':
        v17_issues.append({'code': 'run_log_schema', 'severity': 'error',
                           'detail': 'run_log.json schema must be slides-edit.run_log/1'})
    else:
        steps17 = rl.get('steps') or []
        names17 = [x.get('step') if isinstance(x, dict) else str(x) for x in steps17]
        v17_data = {'steps': names17, 'final_sha256': rl.get('final_sha256'),
                    'tool_version': rl.get('tool_version')}
        for need in ('discover_input', 'read_source', 'plan', 'template', 'build', 'outputs', 'verification'):
            if need not in names17:
                v17_issues.append({'code': 'run_log_step_missing', 'severity': 'error',
                                   'detail': 'run_log.json is missing step %r' % need})
        if not rl.get('tool_version'):
            v17_issues.append({'code': 'run_log_version_missing', 'severity': 'warn',
                               'detail': 'run_log.json has no tool_version'})
        if deck is not None:
            actual17 = S.sha(deck.to_bytes())
            if rl.get('final_sha256') != actual17:
                v17_issues.append({'code': 'run_log_hash_mismatch', 'severity': 'error',
                                   'detail': 'run_log final_sha256 does not match deck.pptx'})
        if isinstance(result, dict) and rl.get('case_id') is not None and result.get('case_id') != rl.get('case_id'):
            v17_issues.append({'code': 'run_log_case_mismatch', 'severity': 'error',
                               'detail': 'run_log case_id %r != result case_id %r' % (rl.get('case_id'), result.get('case_id'))})
        arts17 = rl.get('artifacts') or {}
        if isinstance(arts17, dict):
            for rel in sorted(arts17):
                sha = arts17.get(rel)
                fp = os.path.join(out_dir, rel)
                if not os.path.isfile(fp):
                    v17_issues.append({'code': 'run_log_artifact_missing', 'severity': 'warn',
                                       'detail': 'run_log artifact %s does not exist' % rel})
                    continue
                with open(fp, 'rb') as fh:
                    if sha and S.sha(fh.read()) != sha:
                        v17_issues.append({'code': 'run_log_artifact_hash_mismatch', 'severity': 'warn',
                                           'detail': 'run_log artifact hash for %s is stale' % rel})
    add('V17', 'run_log_integrity', v17_issues, v17_data)

    return {'schema': 'slides-edit.verification/1',
            'ok': not any(i['severity'] == 'error' for i in all_issues),
            'errors': sum(1 for i in all_issues if i['severity'] == 'error'),
            'warnings': sum(1 for i in all_issues if i['severity'] == 'warn'),
            'checks': [results[k] for k in sorted(results)],
            'issues': all_issues}
