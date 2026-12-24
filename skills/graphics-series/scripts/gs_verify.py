"""SVG auditing and deliverable verification for the graphics-series pipeline."""
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET

import gs_icons
import gs_style

_BANNED = [
    ('script tag', '<script'),
    ('inline event handler', 'onload='),
    ('inline event handler', 'onerror='),
    ('inline event handler', 'onclick='),
    ('javascript uri', 'javascript:'),
    ('embedded raster image', '<image'),
    ('entity declaration', '<!entity'),
    ('external stylesheet', '<?xml-stylesheet'),
    ('file scheme reference', 'file://'),
]

_HREF_RE = re.compile(r'(?:href|src)\s*=\s*["\']([^"\']*)["\']')


def _clean_text(value):
    out = []
    for ch in str(value):
        o = ord(ch)
        if ch in '\r\n\t':
            out.append(' ')
        elif o < 32 or o == 127 or 0xD800 <= o <= 0xDFFF or o in (0xFFFE, 0xFFFF):
            out.append(' ')
        else:
            out.append(ch)
    return ''.join(out)


def scan_svg_text(text):
    low = str(text).lower()
    problems = []
    for label, needle in _BANNED:
        if needle in low:
            problems.append('banned content: ' + label)
    for m in _HREF_RE.finditer(low):
        v = m.group(1).strip()
        if v.startswith('http:') or v.startswith('https:') or v.startswith('//') or v.startswith('data:'):
            problems.append('external reference: ' + v[:60])
    return problems


def load_text(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return fh.read()


def _local(tag):
    if not isinstance(tag, str):
        return ''
    return tag.split('}')[-1]


def _text_content(elem):
    kids = [k for k in list(elem) if isinstance(k.tag, str)]
    if kids:
        return ''.join(''.join(t.itertext()) for t in kids)
    return elem.text or ''


def _classes(elem):
    return (elem.get('class') or '').split()


def _font_tokens(value):
    out = []
    for part in str(value or '').split(','):
        t = part.strip().strip('"').strip("'").strip().lower()
        if t:
            out.append(t)
    return out


def _norm_hex(value):
    if not isinstance(value, str):
        return None
    v = value.strip()
    if not v:
        return None
    try:
        n = gs_style.normalize_color(v)
    except Exception:
        return None
    if isinstance(n, str) and n.startswith('#') and len(n) in (4, 7):
        if len(n) == 4:
            n = '#' + n[1] * 2 + n[2] * 2 + n[3] * 2
        return n.upper()
    return None


def style_sets(style):
    pal = set()
    for c in gs_style.palette_values(style):
        if isinstance(c, str) and c.startswith('#'):
            pal.add(c.upper())
    st = style.get('stroke') or {}
    widths = []
    for k in ('width', 'width_emphasis'):
        try:
            widths.append(float(st.get(k)))
        except (TypeError, ValueError):
            pass
    try:
        radius = float(st.get('corner_radius'))
    except (TypeError, ValueError):
        radius = None
    canon = _font_tokens((style.get('font') or {}).get('stack'))
    return {'palette': pal, 'widths': widths, 'radius': radius, 'font_tokens': canon}


def _new_raw(fid):
    return {'figure': fid, 'colors_total': 0, 'colors_ok': 0, 'fonts_total': 0, 'fonts_ok': 0,
            'widths_total': 0, 'widths_ok': 0, 'radii_total': 0, 'radii_ok': 0,
            'icons': [], 'objects': [], 'titles': [], 'captions': []}


def _walk(elem, state, sets, raw):
    tag = _local(elem.tag)
    cls = _classes(elem)
    st = dict(state)
    if 'gs-figure' in cls:
        st['fig'] = elem.get('data-figure') or st['fig']
    if 'gs-object' in cls:
        obj = {'id': elem.get('data-object') or '', 'asset': elem.get('data-asset') or '',
               'inst': elem.get('data-instance') or '', 'labels': []}
        st['obj'] = obj
        st['asset'] = obj['asset']
        raw['objects'].append(obj)
    in_icon = st['icon']
    if tag == 'g' and 'gs-icon' in cls:
        in_icon = True
        st['icon'] = True
        raw['icons'].append({'asset': st.get('asset') or '', 'glyph': elem.get('data-glyph') or '',
                             'slot': elem.get('data-palette-slot') or '',
                             'object': (st.get('obj') or {}).get('id') or ''})
    for attr in ('fill', 'stroke'):
        v = elem.get(attr)
        if v is None:
            continue
        vv = v.strip()
        if not vv or vv.lower() == 'none':
            continue
        raw['colors_total'] += 1
        if _norm_hex(vv) in sets['palette']:
            raw['colors_ok'] += 1
    ff = elem.get('font-family')
    if ff is not None:
        raw['fonts_total'] += 1
        if _font_tokens(ff) == sets['font_tokens'] and sets['font_tokens']:
            raw['fonts_ok'] += 1
    swv = elem.get('stroke-width')
    if swv is not None:
        raw['widths_total'] += 1
        try:
            x = float(swv)
        except (TypeError, ValueError):
            x = None
        if x is not None and any(abs(x - w) <= 0.011 for w in sets['widths']):
            raw['widths_ok'] += 1
    rxv = elem.get('rx')
    if rxv is not None and not in_icon:
        raw['radii_total'] += 1
        try:
            r = float(rxv)
        except (TypeError, ValueError):
            r = None
        if r is not None and sets['radius'] is not None and abs(r - sets['radius']) <= 0.011:
            raw['radii_ok'] += 1
    if tag == 'text':
        joined = _text_content(elem)
        if 'gs-title' in cls:
            raw['titles'].append(joined)
        elif 'gs-caption' in cls:
            raw['captions'].append(joined)
        elif 'gs-label' in cls and st.get('obj') is not None:
            st['obj']['labels'].append(joined)
        return
    for child in list(elem):
        _walk(child, st, sets, raw)


def scan_svg(text, style, fid=None):
    sets = style_sets(style)
    raw = _new_raw(fid or '')
    try:
        root = ET.fromstring(text)
    except Exception as exc:
        raw['parse_error'] = str(exc)
        return raw
    rid = root.get('data-figure') or fid or ''
    raw['figure'] = rid
    state = {'fig': rid, 'icon': False, 'obj': None, 'asset': ''}
    for child in list(root):
        _walk(child, state, sets, raw)
    return raw
def _pct(ok, total):
    if total <= 0:
        return 100.0
    return round(100.0 * ok / total, 2)


def _expected_glyphs(raw_list, mapping):
    expect = {}
    if isinstance(mapping, dict):
        for a in mapping.get('assets', []) or []:
            if isinstance(a, dict) and a.get('id') and a.get('icon'):
                ikey = gs_icons.resolve_icon_key(str(a['icon']))
                expect[str(a['id'])] = gs_icons.icon_fingerprint(ikey, '')
    buckets = {}
    for raw in raw_list:
        for ico in raw.get('icons', []):
            key = ico.get('asset') or ''
            g = ico.get('glyph') or ''
            b = buckets.setdefault(key, {})
            b[g] = b.get(g, 0) + 1
    modal = {}
    for key, counts in buckets.items():
        modal[key] = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return expect, modal


def _preservation(raw_list, scene):
    res = {'count_preservation_pct': 100.0, 'label_preservation_pct': 100.0,
           'expected_instances': 0, 'matched_instances': 0, 'expected_labels': 0, 'matched_labels': 0,
           'extra_instances': 0, 'missing_figures': []}
    if not isinstance(scene, dict):
        return res
    by_fig = {}
    for raw in raw_list:
        by_fig[str(raw.get('figure') or '')] = raw
    for fig in scene.get('figures', []) or []:
        if not isinstance(fig, dict):
            continue
        fid = str(fig.get('id'))
        raw = by_fig.get(fid)
        obs = {}
        if raw is None:
            res['missing_figures'].append(fid)
        else:
            for o in raw.get('objects', []):
                rec = obs.setdefault(o['id'], {'count': 0, 'labels': []})
                rec['count'] += 1
                rec['labels'].extend(o['labels'])
        for obj in fig.get('objects', []) or []:
            if not isinstance(obj, dict):
                continue
            oid = str(obj.get('id'))
            try:
                c = int(obj.get('count')) if obj.get('count') else 1
            except (TypeError, ValueError):
                c = 1
            c = max(1, min(12, c))
            label = str(obj.get('label') if obj.get('label') is not None else oid)
            rec = obs.get(oid, {'count': 0, 'labels': []})
            res['expected_instances'] += c
            res['matched_instances'] += min(rec['count'], c)
            if rec['count'] > c:
                res['extra_instances'] += rec['count'] - c
            for i in range(c):
                res['expected_labels'] += 1
                if i < len(rec['labels']) and _clean_text(rec['labels'][i]) == _clean_text(label):
                    res['matched_labels'] += 1
    res['count_preservation_pct'] = _pct(res['matched_instances'], res['expected_instances'])
    res['label_preservation_pct'] = _pct(res['matched_labels'], res['expected_labels'])
    return res


def audit_raws(raw_list, style, mapping=None, scene=None):
    expect, modal = _expected_glyphs(raw_list, mapping)
    totals = {'colors': [0, 0], 'fonts': [0, 0], 'widths': [0, 0], 'radii': [0, 0], 'glyphs': [0, 0]}
    per_fig = []
    problems = []
    for raw in raw_list:
        g_ok = 0
        icons = raw.get('icons', [])
        for ico in icons:
            g = ico.get('glyph') or ''
            key = ico.get('asset') or ''
            want = expect.get(key, modal.get(key, ''))
            if g and g == want:
                g_ok += 1
        g_tot = len(icons)
        m = {
            'palette_adherence_pct': _pct(raw['colors_ok'], raw['colors_total']),
            'font_adherence_pct': _pct(raw['fonts_ok'], raw['fonts_total']),
            'stroke_adherence_pct': _pct(raw['widths_ok'], raw['widths_total']),
            'radius_adherence_pct': _pct(raw['radii_ok'], raw['radii_total']),
            'glyph_consistency_pct': _pct(g_ok, g_tot),
        }
        entry = {'figure': raw.get('figure') or '', 'metrics': m, 'objects': len(raw.get('objects', [])),
                 'icons': g_tot, 'titles': list(raw.get('titles', [])), 'captions': list(raw.get('captions', []))}
        if raw.get('parse_error'):
            entry['parse_error'] = raw['parse_error']
            problems.append('figure %s: svg parse error: %s' % (entry['figure'], raw['parse_error']))
        per_fig.append(entry)
        for k, ok, tot in (('colors', raw['colors_ok'], raw['colors_total']),
                           ('fonts', raw['fonts_ok'], raw['fonts_total']),
                           ('widths', raw['widths_ok'], raw['widths_total']),
                           ('radii', raw['radii_ok'], raw['radii_total']),
                           ('glyphs', g_ok, g_tot)):
            totals[k][0] += ok
            totals[k][1] += tot
    metrics = {
        'palette_adherence_pct': _pct(totals['colors'][0], totals['colors'][1]),
        'font_adherence_pct': _pct(totals['fonts'][0], totals['fonts'][1]),
        'stroke_adherence_pct': _pct(totals['widths'][0], totals['widths'][1]),
        'radius_adherence_pct': _pct(totals['radii'][0], totals['radii'][1]),
        'glyph_consistency_pct': _pct(totals['glyphs'][0], totals['glyphs'][1]),
    }
    pres = _preservation(raw_list, scene)
    metrics['label_preservation_pct'] = pres['label_preservation_pct']
    metrics['count_preservation_pct'] = pres['count_preservation_pct']
    parts = [metrics['palette_adherence_pct'], metrics['font_adherence_pct'], metrics['stroke_adherence_pct'],
             metrics['radius_adherence_pct'], metrics['glyph_consistency_pct']]
    metrics['consistency_index'] = round(sum(parts) / float(len(parts)), 2)
    counts = {
        'objects': sum(len(r.get('objects', [])) for r in raw_list),
        'icons': totals['glyphs'][1],
        'color_attributes': totals['colors'][1],
        'font_attributes': totals['fonts'][1],
        'stroke_width_attributes': totals['widths'][1],
        'radius_attributes': totals['radii'][1],
        'expected_instances': pres['expected_instances'],
        'matched_instances': pres['matched_instances'],
        'expected_labels': pres['expected_labels'],
        'matched_labels': pres['matched_labels'],
        'extra_instances': pres['extra_instances'],
    }
    return {'schema': 'graphics-series.audit/1', 'metrics': metrics, 'counts': counts,
            'figures': per_fig, 'problems': problems}


def audit_svg_list(items, style, mapping=None, scene=None):
    raws = []
    problems = []
    for fid, text in items:
        raw = scan_svg(text, style, fid=fid)
        raw['figure'] = raw.get('figure') or fid
        if raw.get('parse_error'):
            problems.append('parse error in %s: %s' % (raw['figure'], raw['parse_error']))
        raws.append(raw)
    audit = audit_raws(raws, style, mapping=mapping, scene=scene)
    if problems:
        audit['problems'] = list(problems) + list(audit.get('problems', []))
    return audit


def audit_files(paths, style, mapping=None, scene=None):
    items = []
    for p in paths:
        fid = os.path.splitext(os.path.basename(p))[0]
        items.append((fid, load_text(p)))
    return audit_svg_list(items, style, mapping=mapping, scene=scene)
PNG_SIG = b'\x89PNG\r\n\x1a\n'


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def add_check(verification, cid, ok, detail=''):
    checks = [c for c in verification.get('checks', []) if c.get('id') != cid]
    checks.append({'id': cid, 'ok': bool(ok), 'detail': str(detail)})
    verification['checks'] = checks
    failed = [c['id'] for c in checks if not c['ok']]
    verification['failed'] = failed
    verification['status'] = 'passed' if not failed else 'failed'
    return verification


def verify_output(outdir, scene, style, mapping, manifest_name='render_manifest.json', require_png=True):
    verification = {'schema': 'graphics-series.verify/1', 'status': 'passed', 'mode': 'unified',
                    'checks': [], 'failed': [], 'metrics': {}, 'counts': {}, 'figures': [],
                    'warnings': [], 'unresolved': []}
    mpath = os.path.join(outdir, manifest_name)
    manifest = None
    entries = {}
    if os.path.isfile(mpath):
        try:
            with open(mpath, 'r', encoding='utf-8') as fh:
                manifest = json.load(fh)
        except Exception:
            manifest = None
    if isinstance(manifest, dict):
        verification['mode'] = manifest.get('mode') or 'unified'
        for e in manifest.get('figures', []) or []:
            if isinstance(e, dict) and e.get('figure_id') is not None:
                entries[str(e['figure_id'])] = e
        verification['warnings'] = list(manifest.get('warnings') or [])
    figures = (scene or {}).get('figures') or []
    svg_ok = True
    svg_detail = []
    hash_ok = True
    hash_detail = []
    png_ok = True
    png_detail = []
    hygiene_ok = True
    hygiene_detail = []
    title_ok = True
    title_detail = []
    items = []
    fig_rows = []
    for fig in figures:
        fid = str(fig.get('id'))
        e = entries.get(fid)
        row = {'figure': fid, 'svg': None, 'png': None, 'png_backend': None, 'stem': None}
        fig_rows.append(row)
        if e is None:
            svg_ok = False
            svg_detail.append('%s: no manifest entry' % fid)
            continue
        row['stem'] = e.get('stem')
        rel = e.get('svg') or ('figures/%s.svg' % e.get('stem'))
        spath = os.path.join(outdir, rel.replace('/', os.sep))
        row['svg'] = rel
        if not os.path.isfile(spath):
            svg_ok = False
            svg_detail.append('%s: missing %s' % (fid, rel))
            continue
        with open(spath, 'rb') as fh:
            data = fh.read()
        if e.get('svg_sha256') and _sha256_bytes(data) != e.get('svg_sha256'):
            hash_ok = False
            hash_detail.append('%s: svg differs from manifest sha256' % fid)
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError:
            text = ''
            svg_ok = False
            svg_detail.append('%s: svg is not valid utf-8' % fid)
        items.append((fid, text))
        probs = scan_svg_text(text)
        if probs:
            hygiene_ok = False
            for p in probs:
                hygiene_detail.append('%s: %s' % (fid, p))
        expect_title = fig.get('title')
        if not (isinstance(expect_title, str) and expect_title.strip()):
            expect_title = fid
        expect_title = _clean_text(expect_title.strip())
        raw_probe = scan_svg(text, style, fid=fid)
        if raw_probe.get('parse_error'):
            svg_ok = False
            svg_detail.append('%s: %s' % (fid, raw_probe['parse_error']))
        elif expect_title not in [_clean_text(t).strip() for t in raw_probe.get('titles', [])]:
            title_ok = False
            title_detail.append('%s: header title text not found' % fid)
        row['svg_bytes'] = len(data)
        row['object_count'] = e.get('object_count')
        row['edges'] = e.get('edges')
        prel = e.get('png')
        row['png'] = prel
        row['png_backend'] = e.get('png_backend')
        if require_png:
            ppath = os.path.join(outdir, prel.replace('/', os.sep)) if prel else None
            if not prel or not os.path.isfile(ppath):
                png_ok = False
                png_detail.append('%s: png preview missing' % fid)
                continue
            with open(ppath, 'rb') as fh:
                pdata = fh.read()
            if not pdata.startswith(PNG_SIG):
                png_ok = False
                png_detail.append('%s: png signature invalid' % fid)
            elif len(pdata) < 200:
                png_ok = False
                png_detail.append('%s: png suspiciously small' % fid)
            elif e.get('png_sha256') and _sha256_bytes(pdata) != e.get('png_sha256'):
                png_ok = False
                png_detail.append('%s: png differs from manifest sha256' % fid)
    audit = audit_svg_list(items, style, mapping=mapping, scene=scene)
    metrics = audit['metrics']
    counts = audit['counts']
    unresolved = list((mapping or {}).get('unresolved') or []) if isinstance(mapping, dict) else []
    verification['metrics'] = metrics
    verification['counts'] = counts
    verification['figures'] = fig_rows
    verification['unresolved'] = unresolved
    for p in audit.get('problems', []):
        if p not in verification['warnings']:
            verification['warnings'].append(p)
    add_check(verification, 'manifest_present', manifest is not None,
              manifest_name if manifest is not None else 'manifest missing or unreadable')
    add_check(verification, 'figures_rendered', svg_ok and len(items) == len(figures),
              '%d/%d svg readable' % (len(items), len(figures)) + ('; ' + '; '.join(svg_detail) if svg_detail else ''))
    parse_errs = [f['figure'] for f in audit['figures'] if f.get('parse_error')]
    add_check(verification, 'svg_xml_valid', not parse_errs,
              'all svg parsed' if not parse_errs else 'parse errors: ' + ', '.join(parse_errs))
    add_check(verification, 'svg_hashes', hash_ok,
              'manifest sha256 matches' if hash_ok else '; '.join(hash_detail))
    add_check(verification, 'svg_hygiene', hygiene_ok,
              'no scripts, event attributes or external references' if hygiene_ok else '; '.join(hygiene_detail))
    add_check(verification, 'titles_present', title_ok,
              'figure titles rendered' if title_ok else '; '.join(title_detail))
    if require_png:
        add_check(verification, 'png_previews', png_ok,
                  'all png previews valid' if png_ok else '; '.join(png_detail))
    add_check(verification, 'palette_locked', metrics['palette_adherence_pct'] >= 100.0,
              'palette_adherence_pct=%s' % metrics['palette_adherence_pct'])
    add_check(verification, 'fonts_locked', metrics['font_adherence_pct'] >= 100.0,
              'font_adherence_pct=%s' % metrics['font_adherence_pct'])
    add_check(verification, 'strokes_locked', metrics['stroke_adherence_pct'] >= 100.0,
              'stroke_adherence_pct=%s' % metrics['stroke_adherence_pct'])
    add_check(verification, 'radii_locked', metrics['radius_adherence_pct'] >= 100.0,
              'radius_adherence_pct=%s' % metrics['radius_adherence_pct'])
    add_check(verification, 'icons_consistent', metrics['glyph_consistency_pct'] >= 100.0,
              'glyph_consistency_pct=%s' % metrics['glyph_consistency_pct'])
    add_check(verification, 'counts_preserved',
              metrics['count_preservation_pct'] >= 100.0 and counts.get('extra_instances', 0) == 0,
              'count_preservation_pct=%s extra_instances=%s' % (metrics['count_preservation_pct'], counts.get('extra_instances', 0)))
    add_check(verification, 'labels_preserved', metrics['label_preservation_pct'] >= 100.0,
              'label_preservation_pct=%s' % metrics['label_preservation_pct'])
    add_check(verification, 'assets_resolved', len(unresolved) == 0,
              'no unresolved objects' if not unresolved else '%d unresolved objects' % len(unresolved))
    return verification
