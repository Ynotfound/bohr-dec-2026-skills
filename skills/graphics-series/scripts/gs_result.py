"""Assemble the final result.json: figure entries, reusable style/asset rules, verification and limits."""
import os

import gs_case
import gs_icons
import gs_verify

SCHEMA = 'graphics-series.result/1'

LIMITS = [
    'SVG is the authoritative editable deliverable; PNG is a preview rendered from the same ops tree.',
    'The native stdlib PNG rasterizer embeds a 5x7 ASCII bitmap font: non-ASCII glyphs become boxes unless Pillow or an external converter is available.',
    'Asset matching is deterministic and heuristic (explicit id, exact name, role, containment, bigram similarity, keyword cues) with threshold 48; unmatched objects stay unresolved instead of being guessed.',
    'Canvas defaults to 960x540; figures with many objects or very long labels may trigger overflow warnings but are still rendered.',
    'SVG text is never rasterized: labels stay live text nodes, wrapped with tspans that preserve every character.',
]

_ALIASES = {'style': 'style_config', 'style_rules': 'style_config', 'mapping': 'asset_mapping',
            'previews': 'preview_files', 'assets': 'assets'}


def _object_count(obj):
    try:
        c = int(obj.get('count')) if obj.get('count') else 1
    except (TypeError, ValueError):
        c = 1
    return max(1, min(12, c))


def figures_payload(scene, mapping, manifest):
    midx = {}
    for rec in (mapping or {}).get('mappings', []) or []:
        if isinstance(rec, dict):
            midx[(str(rec.get('figure')), str(rec.get('object')))] = rec
    entries = {}
    for e in (manifest or {}).get('figures', []) or []:
        if isinstance(e, dict) and e.get('figure_id') is not None:
            entries[str(e['figure_id'])] = e
    out = []
    for fig in (scene or {}).get('figures', []) or []:
        if not isinstance(fig, dict):
            continue
        fid = str(fig.get('id'))
        e = entries.get(fid) or {}
        objs = []
        seen = set()
        for o in fig.get('objects', []) or []:
            if not isinstance(o, dict):
                continue
            oid = str(o.get('id'))
            if oid in seen:
                continue
            seen.add(oid)
            rec = midx.get((fid, oid)) or {}
            objs.append({'id': oid, 'label': str(o.get('label') if o.get('label') is not None else oid),
                         'asset': rec.get('asset'), 'icon': rec.get('icon'), 'palette_slot': rec.get('palette_slot'),
                         'count': _object_count(o)})
        out.append({'id': fid, 'title': fig.get('title') or fid, 'caption': fig.get('caption') or '',
                    'svg': e.get('svg'), 'png': e.get('png'), 'png_backend': e.get('png_backend'),
                    'objects': objs, 'edges': e.get('edges'), 'assets_used': e.get('assets_used') or {}})
    return out


def reuse_payload(style, mapping, scene):
    assets = []
    unused = []
    for a in (mapping or {}).get('assets', []) or []:
        if not isinstance(a, dict):
            continue
        ikey = gs_icons.resolve_icon_key(str(a.get('icon') or 'generic'))
        rec = {'id': a.get('id'), 'name': a.get('name'), 'type': a.get('type'), 'icon': a.get('icon'),
               'glyph': gs_icons.icon_fingerprint(ikey, ''), 'palette_slot': a.get('palette_slot'),
               'used_total': a.get('used_total', 0), 'used_by_figures': a.get('used_by_figures', []),
               'unused': bool(a.get('unused'))}
        assets.append(rec)
        if rec['unused']:
            unused.append(a.get('id'))
    font = style.get('font') or {}
    tokens = {
        'palette': dict(style.get('palette') or {}),
        'palette_slots': list(style.get('palette_slots') or []),
        'font': {k: font.get(k) for k in ('family', 'stack', 'size_title', 'size_label', 'size_note',
                                          'weight_normal', 'weight_emphasis')},
        'stroke': dict(style.get('stroke') or {}),
        'icon': dict(style.get('icon') or {}),
        'canvas': dict(style.get('canvas') or {}),
        'rules': dict(style.get('rules') or {}),
    }
    return {'style_schema': style.get('schema'), 'style_tokens': tokens, 'assets': assets, 'unused_assets': unused,
            'apply_rules': [
                'Reuse style_tokens verbatim for any new figure; do not introduce colors, fonts, stroke widths or radii outside them.',
                'For an asset already listed in assets, reuse its id, icon and glyph fingerprint; for a new object pick the closest existing icon key or extend the icon library with the same flat-tint primitives.',
                'Keep object groups (class gs-object with data-object, data-asset, data-palette-slot, data-instance) and icon groups (class gs-icon with data-glyph) so later audits stay comparable.',
                'Re-run render and verify after any edit; verification must stay passed before the result is treated as final.',
            ]}
def uncertainties_payload(scene, style, mapping, manifest, contract, verification):
    out = []
    if scene:
        rep = scene.get('adopt_report') or {}
        if rep.get('heuristic'):
            out.append({'item': 'case adoption', 'detail': 'figures/assets were parsed by heuristic key detection; confirm object labels against the original request'})
        for w in rep.get('warnings') or []:
            out.append({'item': 'case adoption', 'detail': str(w)})
    for adj in (style or {}).get('adjustments') or []:
        out.append({'item': 'contrast adjustment', 'detail': str(adj)})
    for rec in (mapping or {}).get('unresolved', []) or []:
        if isinstance(rec, dict):
            out.append({'item': 'unresolved object', 'detail': 'figure %s object %s (%s) was not matched to any asset'
                        % (rec.get('figure'), rec.get('object'), rec.get('label'))})
    for w in (mapping or {}).get('warnings') or []:
        out.append({'item': 'asset mapping', 'detail': str(w)})
    for e in (manifest or {}).get('figures', []) or []:
        if not isinstance(e, dict):
            continue
        for sk in e.get('edge_skips') or []:
            out.append({'item': 'edge skipped', 'detail': 'figure %s: %s (%s)' % (e.get('figure_id'), sk.get('edge'), sk.get('reason'))})
        for note in e.get('png_notes') or []:
            if 'native' in str(note) or 'fallback' in str(note):
                out.append({'item': 'png preview', 'detail': 'figure %s: %s' % (e.get('figure_id'), note)})
        if e.get('png_error'):
            out.append({'item': 'png preview', 'detail': 'figure %s: %s' % (e.get('figure_id'), e.get('png_error'))})
        for w in e.get('warnings') or []:
            out.append({'item': 'layout', 'detail': 'figure %s: %s' % (e.get('figure_id'), w)})
    if contract and contract.get('found'):
        for w in contract.get('warnings') or []:
            out.append({'item': 'output contract', 'detail': str(w)})
    for c in (verification or {}).get('checks', []) or []:
        if not c.get('ok'):
            out.append({'item': 'failed check', 'detail': '%s: %s' % (c.get('id'), c.get('detail'))})
    seen = set()
    uniq = []
    for u in out:
        key = (u['item'], u['detail'])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(u)
    return uniq


def build_result(scene, style, mapping, verification, manifest, contract=None, extra_notes=None):
    case_id = (scene or {}).get('case_id') or (style or {}).get('case_id') or (mapping or {}).get('case_id') or ''
    figures = figures_payload(scene, mapping, manifest)
    figure_files = [f['svg'] for f in figures if f.get('svg')]
    preview_files = [f['png'] for f in figures if f.get('png')]
    reuse = reuse_payload(style, mapping, scene)
    verification = verification or {}
    result = {
        'schema': SCHEMA,
        'case_id': case_id,
        'status': 'completed' if verification.get('status') == 'passed' else 'partial',
        'figures': figures,
        'figure_files': figure_files,
        'preview_files': preview_files,
        'assets': reuse['assets'],
        'style_config': style,
        'style_config_path': 'style_config.json',
        'asset_mapping': mapping,
        'asset_mapping_path': 'asset_mapping.json',
        'reuse': reuse,
        'verification': verification,
        'uncertainties': [],
        'limits': list(LIMITS),
        'notes': [],
        'summary': {},
        'contract': None,
    }
    contract_info = None
    if isinstance(contract, dict) and contract.get('found'):
        cc = gs_case.check_contract(contract, result)
        if cc.get('missing'):
            for name in list(cc.get('missing') or []):
                src = _ALIASES.get(name)
                if src and src in result and name not in result:
                    result[name] = result[src]
            cc = gs_case.check_contract(contract, result)
        req_names = list(contract.get('required') or [])
        missing_names = list(cc.get('missing') or [])
        contract_info = {'found': True, 'path': contract.get('path'), 'required': req_names,
                         'missing': missing_names, 'ok': not missing_names}
        gs_verify.add_check(verification, 'contract_fields', contract_info['ok'],
                            ('all %d required fields present' % len(req_names)) if contract_info['ok']
                            else 'missing: ' + ', '.join(missing_names))
        result['verification'] = verification
        result['status'] = 'completed' if verification.get('status') == 'passed' else 'partial'
    elif isinstance(contract, dict):
        contract_info = {'found': False, 'path': contract.get('path'), 'required': [], 'missing': [], 'ok': True}
    result['contract'] = contract_info
    result['uncertainties'] = uncertainties_payload(scene, style, mapping, manifest, contract, verification)
    summary = (mapping or {}).get('summary') or {}
    result['summary'] = {
        'figures': len(figures), 'svg_files': len(figure_files), 'png_files': len(preview_files),
        'objects': summary.get('objects', sum(len(f['objects']) for f in figures)),
        'mapped': summary.get('mapped'), 'unresolved': summary.get('unresolved'),
        'assets_total': summary.get('assets_total'), 'assets_used': summary.get('assets_used'),
        'assets_unused': summary.get('assets_unused'),
        'verification_status': verification.get('status'),
        'consistency_index': (verification.get('metrics') or {}).get('consistency_index'),
        'png_backends': sorted(set(f['png_backend'] for f in figures if f.get('png_backend'))),
    }
    notes = ['case %s: %d figures rendered (svg=%d, png=%d); verification %s.'
             % (case_id, len(figures), len(figure_files), len(preview_files), verification.get('status'))]
    if contract_info is not None:
        if contract_info['found']:
            notes.append('output contract fields: %s; missing: %s.'
                         % (', '.join(contract_info['required']) or '-', ', '.join(contract_info['missing']) or 'none'))
        else:
            notes.append('no output_contract block found in case.json; default field set emitted.')
    if scene and (scene.get('adopt_report') or {}).get('heuristic'):
        notes.append('case structure was detected heuristically; labels and counts were preserved verbatim.')
    for x in extra_notes or []:
        notes.append(str(x))
    result['notes'] = notes
    return result


def write_result(outdir, result, style=None, mapping=None, filename='result.json'):
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    style_obj = style if style is not None else result.get('style_config')
    mapping_obj = mapping if mapping is not None else result.get('asset_mapping')
    if style_obj is not None:
        gs_case.write_json(os.path.join(outdir, 'style_config.json'), style_obj)
    if mapping_obj is not None:
        gs_case.write_json(os.path.join(outdir, 'asset_mapping.json'), mapping_obj)
    path = os.path.join(outdir, filename)
    n = gs_case.write_json(path, result)
    return path, n
