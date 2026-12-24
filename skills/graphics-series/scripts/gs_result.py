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
    'Explicitly provided palette colors are kept verbatim; low-contrast given colors are reported as contrast_warnings instead of being altered.',
    'Reference styles are inferred deterministically from SVG files or prose style rules; raster references are sampled to 64px and need Pillow, so review inferred values before reuse.',
]

_ALIASES = {
    'style': 'style_config', 'style_rules': 'style_config', 'style_guide': 'style_config', 'style_spec': 'style_config',
    'visual_style': 'style_config', 'theme': 'style_config', 'design_rules': 'style_config', '样式': 'style_config',
    '样式配置': 'style_config', '风格': 'style_config', '风格配置': 'style_config', '配色': 'style_config',
    'mapping': 'asset_mapping', 'asset_map': 'asset_mapping', 'assets_mapping': 'asset_mapping',
    'material_mapping': 'asset_mapping', '素材映射': 'asset_mapping', '素材对应关系': 'asset_mapping', '映射': 'asset_mapping',
    'figure_list': 'figures', 'panels': 'figures', '图稿': 'figures', '图列表': 'figures',
    'svg_files': 'figure_files', 'svg_paths': 'figure_files', '图稿文件': 'figure_files',
    'previews': 'preview_files', 'preview_images': 'preview_files', 'png_files': 'preview_files', 'images': 'preview_files',
    '预览文件': 'preview_files', '预览图': 'preview_files',
    'verify': 'verification', 'verification_report': 'verification', '校验': 'verification', '验证': 'verification',
    'uncertainty': 'uncertainties', '不确定项': 'uncertainties',
    'limitations': 'limits', '限制': 'limits',
    'note': 'notes', '说明': 'notes', '备注': 'notes',
    '摘要': 'summary',
    'reuse_rules': 'reuse', 'reusable_rules': 'reuse', 'reuse_config': 'reuse', '复用规则': 'reuse',
    'asset_list': 'assets', 'asset_ledger': 'assets',
    'caseId': 'case_id', 'case_no': 'case_id', '案例编号': 'case_id',
    '状态': 'status',
    'outputs': 'output_files', 'output': 'output_files', 'files': 'output_files', 'deliverables': 'output_files',
    'artifacts': 'output_files', '输出文件': 'output_files', '交付文件': 'output_files',
    'figure_outputs': 'figure_files', 'svg_outputs': 'figure_files', 'svg_files_list': 'figure_files',
    'png_previews': 'preview_files', 'previews_list': 'preview_files',
    'generated_files': 'output_files', 'output_manifest': 'output_files', 'delivered_files': 'output_files',
    'files_written': 'output_files',
    'reusable_style': 'style_config', 'locked_style': 'style_config', 'reused_style': 'style_config',
    'asset_table': 'asset_mapping', 'asset_mappings': 'asset_mapping', 'assets_map': 'asset_mapping',
    'asset_usage': 'assets', 'used_assets': 'assets', 'asset_catalog': 'assets',
    'validation': 'verification', 'validation_report': 'verification', 'checks_report': 'verification',
    'summary_report': 'summary', 'series_summary': 'summary', 'result_summary': 'summary', 'overview': 'summary',
    'limitations_notes': 'limits', 'risk_notes': 'uncertainties', 'issues': 'uncertainties', 'warnings': 'uncertainties',
    'contract_check': 'contract',
}
_ALIASES_NORM = {gs_case._key(k): v for k, v in _ALIASES.items()}


def _alias_source(name):
    if name in _ALIASES:
        return _ALIASES[name]
    return _ALIASES_NORM.get(gs_case._key(str(name)))


def _smart_target(name, result):
    k = gs_case._key(str(name)).lower()
    if not k:
        return None
    if any(t in k for t in ('count', 'num', 'total', '数量', '总数', '个数')):
        return None
    rules = [
        (('style', '样式', '风格', 'palette', '配色'), 'style_config'),
        (('mapping', '素材对应', '对应关系', '映射'), 'asset_mapping'),
        (('figurefile', 'svgfile', 'figureoutput', '图稿文件'), 'figure_files'),
        (('preview', 'png', '预览'), 'preview_files'),
        (('outputfile', 'deliverable', 'generatedfile', 'writtenfile', 'filelist', 'files', '输出文件', '交付文件'), 'output_files'),
        (('checks', '检查项', '检查结果'), 'checks'),
        (('verification', 'validation', 'verify', 'valid', '校验', '验证'), 'verification'),
        (('uncertain', 'warning', 'issue', 'risk', '不确定', '告警', '风险'), 'uncertainties'),
        (('limit', 'limitation', '限制'), 'limits'),
        (('asset', '素材'), 'assets'),
        (('reuse', '复用'), 'reuse'),
        (('note', 'remark', '说明', '备注'), 'notes'),
        (('summary', 'overview', '摘要', '概况', '总结'), 'summary'),
        (('metric', '指标'), 'metrics'),
        (('figure', '图稿', '图'), 'figures'),
        (('contract', '契约'), 'contract'),
        (('status', '状态'), 'status'),
        (('caseid', 'case', '案例'), 'case_id'),
    ]
    for toks, target in rules:
        if any(t in k for t in toks) and result.get(target) is not None:
            return target
    return None


def _count_value(name, result):
    k = gs_case._key(str(name)).lower()
    if not any(t in k for t in ('count', 'num', 'total', '数量', '总数', '个数')):
        return None
    summ = result.get('summary') or {}
    if not isinstance(summ, dict):
        return None
    table = [('figure', 'figures'), ('图', 'figures'), ('svg', 'svg_files'), ('preview', 'png_files'),
             ('png', 'png_files'), ('object', 'objects'), ('对象', 'objects'), ('asset', 'assets_total'),
             ('素材', 'assets_total'), ('unresolved', 'unresolved'), ('mapped', 'mapped')]
    for tok, key in table:
        if tok in k and summ.get(key) is not None:
            return summ[key]
    return None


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
                    'layout': fig.get('layout'), 'direction': fig.get('direction'), 'stem': e.get('stem'),
                    'svg': e.get('svg'), 'png': e.get('png'), 'png_backend': e.get('png_backend'),
                    'svg_file': e.get('svg'), 'png_file': e.get('png'),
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
               'used_total': a.get('used_total', 0), 'available': a.get('available'),
               'used_by_figures': a.get('used_by_figures', []), 'unused': bool(a.get('unused'))}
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
    bindings = []
    for rec in (mapping or {}).get('mappings', []) or []:
        if isinstance(rec, dict):
            bindings.append({'figure': rec.get('figure'), 'object': rec.get('object'), 'label': rec.get('label'),
                             'asset': rec.get('asset'), 'icon': rec.get('icon'), 'palette_slot': rec.get('palette_slot'),
                             'method': rec.get('method')})
    asset_index = {}
    for rec in assets:
        if rec.get('id') is not None:
            asset_index[str(rec['id'])] = {'icon': rec.get('icon'), 'glyph': rec.get('glyph'),
                                           'palette_slot': rec.get('palette_slot')}
    return {'style_schema': style.get('schema'), 'style_tokens': tokens, 'assets': assets, 'unused_assets': unused,
            'asset_index': asset_index, 'object_bindings': bindings,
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
    for cw in (style or {}).get('contrast_warnings') or []:
        if isinstance(cw, dict):
            out.append({'item': 'contrast warning', 'detail': '%s: %s' % (cw.get('token'), cw.get('reason'))})
        else:
            out.append({'item': 'contrast warning', 'detail': str(cw)})
    for w in ((style or {}).get('reference') or {}).get('warnings') or []:
        out.append({'item': 'reference style', 'detail': str(w)})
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
        for name in contract.get('unfilled') or []:
            out.append({'item': 'output contract',
                        'detail': "required field '%s' has no mapped value; emitted as null for manual completion" % name})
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


def _field_is_nested(name):
    raw = str(name)
    return '.' in raw or '[' in raw or ']' in raw


def _set_field(result, name, value, allow_container=True):
    raw = str(name)
    if not _field_is_nested(raw):
        if not allow_container and isinstance(value, (dict, list)):
            return False
        result[raw] = value
        return True
    if not allow_container and isinstance(value, (dict, list)):
        return False
    parts = [x for x in raw.replace('[', '.').replace(']', '.').split('.') if x != '']
    if len(parts) <= 1:
        result[raw] = value
        return True

    def assign(cur, idx):
        if idx >= len(parts):
            return False
        part = parts[idx]
        last = idx == len(parts) - 1
        if part in ('*', '?', '**'):
            if isinstance(cur, list):
                ok = False
                for it in cur:
                    if isinstance(it, (dict, list)):
                        ok = assign(it, idx + 1) or ok
                return ok
            if isinstance(cur, dict):
                ok = False
                for vv in cur.values():
                    if isinstance(vv, (dict, list)):
                        ok = assign(vv, idx + 1) or ok
                return ok
            return False
        if isinstance(cur, dict):
            if last:
                if value is cur:
                    return False
                cur[part] = value
                return True
            if part not in cur or cur.get(part) is None:
                cur[part] = {}
            nxt = cur.get(part)
            if isinstance(nxt, (dict, list)):
                return assign(nxt, idx + 1)
            return False
        if isinstance(cur, list):
            if part.isdigit():
                i = int(part)
                if 0 <= i < len(cur) and isinstance(cur[i], (dict, list)):
                    return assign(cur[i], idx + 1)
                return False
            return False
        return False

    return assign(result, 0)


def build_result(scene, style, mapping, verification, manifest, contract=None, extra_notes=None, outdir=None):
    case_id = (scene or {}).get('case_id') or (style or {}).get('case_id') or (mapping or {}).get('case_id') or ''
    figures = figures_payload(scene, mapping, manifest)
    figure_files = [f['svg'] for f in figures if f.get('svg')]
    preview_files = [f['png'] for f in figures if f.get('png')]
    reuse = reuse_payload(style, mapping, scene)
    verification = verification or {}
    copies = [c.get('target') for c in ((manifest or {}).get('contract_copies') or [])
              if isinstance(c, dict) and c.get('target')]
    base_files = figure_files + preview_files + ['style_config.json', 'asset_mapping.json', 'render_manifest.json', 'result.json'] + copies
    result = {
        'schema': SCHEMA,
        'case_id': case_id,
        'status': 'completed' if verification.get('status') == 'passed' else 'partial',
        'figures': figures,
        'figure_files': figure_files,
        'preview_files': preview_files,
        'output_files': sorted(set(base_files)),
        'assets': reuse['assets'],
        'style_config': style,
        'style_config_path': 'style_config.json',
        'asset_mapping': mapping,
        'asset_mapping_path': 'asset_mapping.json',
        'reuse': reuse,
        'verification': verification,
        'metrics': verification.get('metrics') or {},
        'checks': list(verification.get('checks') or []),
        'uncertainties': [],
        'limits': list(LIMITS),
        'notes': [],
        'summary': {},
        'contract': None,
    }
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
    contract_info = None
    unfilled = []
    if isinstance(contract, dict) and contract.get('found'):
        req_names = list(contract.get('required') or [])
        cc = gs_case.check_contract(contract, result)
        scalars = {}
        for k, v in (contract.get('case_scalars') or {}).items():
            scalars.setdefault(gs_case._key(str(k)), v)
        for name in list(cc.get('missing') or []):
            if name in result:
                continue
            nested = _field_is_nested(name)
            src = _alias_source(name)
            if src and src in result:
                if not _set_field(result, name, result[src], allow_container=not nested):
                    unfilled.append(name)
            elif gs_case._key(str(name)) in scalars:
                if not _set_field(result, name, scalars[gs_case._key(str(name))], allow_container=True):
                    unfilled.append(name)
            else:
                tgt = _smart_target(name, result)
                cnt = _count_value(name, result)
                if tgt is not None and not nested:
                    if not _set_field(result, name, result[tgt], allow_container=True):
                        unfilled.append(name)
                elif cnt is not None:
                    if not _set_field(result, name, cnt, allow_container=True):
                        unfilled.append(name)
                else:
                    _set_field(result, name, None, allow_container=True)
                    unfilled.append(name)
        cc = gs_case.check_contract(contract, result)
        missing_now = list(cc.get('missing') or [])
        contract_info = {'found': True, 'path': contract.get('path'), 'required': req_names,
                         'missing': missing_now, 'unfilled': unfilled, 'filled': len(req_names) - len(unfilled),
                         'ok': not missing_now}
        detail = ('all %d required fields present' % len(req_names)) if not missing_now else ('missing: ' + ', '.join(missing_now))
        if unfilled:
            detail += '; null-filled for manual completion: ' + ', '.join(unfilled)
        gs_verify.add_check(verification, 'contract_fields', contract_info['ok'], detail)
        files_req = gs_case.expand_contract_files(contract.get('files') or [], figures)
        if files_req:
            contract_info['files_required'] = list(files_req)
            known = set(result.get('output_files') or []) | set(figure_files) | set(preview_files)
            if isinstance(outdir, str) and os.path.isdir(outdir):
                for root, dirs, fnames in os.walk(outdir):
                    for fn in fnames:
                        known.add(os.path.relpath(os.path.join(root, fn), outdir).replace(os.sep, '/'))
            f_present = [fp for fp in files_req if gs_case._file_known(fp, known)]
            f_missing = [fp for fp in files_req if fp not in f_present]
            contract_info['files_present'] = f_present
            contract_info['files_missing'] = f_missing
            gs_verify.add_check(verification, 'contract_files', not f_missing,
                                ('all %d required files present' % len(files_req)) if not f_missing
                                else 'missing files: ' + ', '.join(f_missing))
            if f_missing:
                contract_info['ok'] = False
        result['verification'] = verification
        result['checks'] = list(verification.get('checks') or [])
        result['status'] = 'completed' if verification.get('status') == 'passed' else 'partial'
    elif isinstance(contract, dict):
        contract_info = {'found': False, 'path': contract.get('path'), 'required': [], 'missing': [],
                         'unfilled': [], 'ok': True}
    result['contract'] = contract_info
    unc_contract = dict(contract) if isinstance(contract, dict) else {}
    unc_contract['unfilled'] = list(unfilled)
    result['uncertainties'] = uncertainties_payload(scene, style, mapping, manifest, unc_contract, verification)
    notes = ['case %s: %d figures rendered (svg=%d, png=%d); verification %s.'
             % (case_id, len(figures), len(figure_files), len(preview_files), verification.get('status'))]
    if contract_info is not None:
        if contract_info['found']:
            notes.append('output contract fields: %s; missing: %s%s.'
                         % (', '.join(contract_info['required']) or '-', ', '.join(contract_info['missing']) or 'none',
                            ('; null-filled: ' + ', '.join(unfilled)) if unfilled else ''))
        else:
            notes.append('no output_contract block found in case.json; default field set emitted.')
    if scene and (scene.get('adopt_report') or {}).get('heuristic'):
        notes.append('case structure was detected heuristically; labels and counts were preserved verbatim.')
    ref = (style or {}).get('reference') or {}
    if ref.get('source'):
        notes.append('reference style inferred from %s; explicit case style tokens override it.' % ref.get('source'))
    cps = [c for c in ((manifest or {}).get('contract_copies') or []) if isinstance(c, dict) and c.get('target')]
    if cps:
        notes.append('contract files materialized by copying %d generated artifacts: %s.'
                     % (len(cps), ', '.join(str(c.get('target')) for c in cps)))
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
