#!/usr/bin/env python3
"""Command line entry point for the graphics-series skill: deterministic pipeline from case.json to result.json."""
import argparse
import json
import os
import sys

import gs_case
import gs_icons
import gs_png
import gs_result
import gs_scene
import gs_style
import gs_verify

VERSION = '1.1.0'
STYLE_ALIASES = ['style', 'style_requirements', 'style_rules', 'style_guide', 'style_config', 'reference_style',
                 'visual_style', 'theme', 'design_rules', 'style_spec', '样式', '样式要求', '风格', '参考样式',
                 '视觉规范', '视觉风格', '样式配置', '设计要求']


class CliError(Exception):
    pass


PRIOR_STYLE_KEYS = ['style_config_path', 'base_style', 'base_style_path', 'base_style_config', 'prior_style',
                    'prior_style_path', 'confirmed_style', 'confirmed_style_config', 'previous_style',
                    'existing_style', 'reference_style_config', 'style_file', 'style_config']
PRIOR_MAPPING_KEYS = ['base_mapping', 'base_mapping_path', 'prior_mapping', 'prior_mapping_path',
                      'confirmed_mapping', 'previous_mapping', 'existing_mapping', 'asset_mapping_path',
                      'mapping_file', 'asset_mapping']
PRIOR_CONTAINERS = ['prior', 'previous', 'confirmed', 'base', 'reuse', 'existing', 'context']
REFERENCE_KEYS = ['reference_figure', 'reference_file', 'reference_style_file', 'style_reference_file',
                  'style_reference_svg', 'reference_svg', 'reference_image', 'style_reference_image',
                  'reference_image_path', 'ref_file', 'ref_image', 'ref_svg', 'style_reference',
                  '参考图', '参考图片', '参考图文件', '参考样式文件', '风格参考', '视觉参考']
REFERENCE_SCAN_HINTS = ('reference', 'ref-', 'ref_', 'refstyle', 'style-ref', 'style_ref', 'styleref', '参考')
PRIOR_STYLE_FILES = ['style_config.json', 'style_confirmed.json', 'confirmed_style.json', 'prior_style.json',
                     'style.json', 'reference_style_config.json']
PRIOR_MAPPING_FILES = ['asset_mapping.json', 'mapping.json', 'confirmed_mapping.json', 'prior_mapping.json']
TASK_TEXT_FILES = ['task.md', 'TASK.md', 'task.txt']


def load_task_style_texts(base_dir):
    out = []
    if not base_dir or not os.path.isdir(base_dir):
        return out
    for fn in TASK_TEXT_FILES:
        fp = os.path.join(base_dir, fn)
        if os.path.isfile(fp):
            try:
                with open(fp, 'r', encoding='utf8', errors='replace') as fh:
                    txt = fh.read(60000)
                if txt.strip():
                    out.append((fn, txt))
            except OSError:
                pass
            break
    return out


def load_reference_style(case, base_dir=None):
    warnings = []
    cands = []
    if isinstance(case, dict):
        cand = _find_named(case, REFERENCE_KEYS)
        if isinstance(cand, dict):
            for k in ('svg', 'svg_text', 'content', 'text'):
                v = cand.get(k)
                if isinstance(v, str) and '<svg' in v.lower():
                    cands.append(('case:' + str(k), None, v))
            for k in ('file', 'path', 'src', 'image', 'svg', 'figure', 'reference'):
                v = cand.get(k)
                if isinstance(v, str) and v.strip() and '<svg' not in v.lower():
                    cands.append((None, v.strip(), None))
        elif isinstance(cand, str) and cand.strip():
            if '<svg' in cand.lower():
                cands.append(('case', None, cand))
            else:
                cands.append((None, cand.strip(), None))
    if base_dir and os.path.isdir(base_dir):
        try:
            for fn in sorted(os.listdir(base_dir))[:80]:
                fp = os.path.join(base_dir, fn)
                if not os.path.isfile(fp):
                    continue
                root, ext = os.path.splitext(fn.lower())
                if ext not in ('.svg', '.png', '.jpg', '.jpeg'):
                    continue
                if any(t in root for t in REFERENCE_SCAN_HINTS):
                    cands.append((None, fn, None))
        except OSError:
            pass
    seen = set()
    for tag, rel, svg_text in cands:
        if svg_text is not None:
            src = str(tag or 'inline')
            if ('text', src) in seen:
                continue
            seen.add(('text', src))
            tokens, w = gs_style.parse_reference(svg_text=svg_text, source=src)
            warnings += list(w or [])
            if tokens.get('palette') or tokens.get('family') or tokens.get('stroke_width'):
                return {'source': src, 'tokens': tokens, 'warnings': warnings}
        elif rel:
            path = rel
            if base_dir and not os.path.isabs(path):
                path = os.path.join(base_dir, path)
            if not os.path.isfile(path):
                warnings.append('reference style file not found: ' + os.path.basename(rel))
                continue
            base = os.path.basename(path)
            if base in seen:
                continue
            seen.add(base)
            tokens, w = gs_style.parse_reference(path=path, source=base)
            warnings += list(w or [])
            if tokens.get('palette') or tokens.get('family') or tokens.get('stroke_width'):
                return {'source': base, 'tokens': tokens, 'warnings': warnings}
    if warnings:
        return {'source': None, 'tokens': None, 'warnings': warnings}
    return None


def _find_named(obj, keys, depth=0):
    if depth > 2 or not isinstance(obj, dict):
        return None
    norm = {}
    for k, v in obj.items():
        norm.setdefault(gs_case._key(str(k)), v)
    for cand in keys:
        v = norm.get(gs_case._key(cand))
        if v is not None and v != '' and v != [] and v != {}:
            return v
    for ck in PRIOR_CONTAINERS:
        sub = norm.get(gs_case._key(ck))
        if isinstance(sub, dict):
            hit = _find_named(sub, keys + ['style'], depth + 1)
            if hit is not None:
                return hit
    return None


def load_prior_style(case, base_dir=None, explicit_path=None):
    if explicit_path:
        path = explicit_path
        if base_dir and not os.path.isabs(path):
            path = os.path.join(base_dir, path)
        obj = _load_json(path, 'style')
        if isinstance(obj, dict) and isinstance(obj.get('style_config'), dict):
            obj = obj['style_config']
        if not isinstance(obj, dict):
            raise CliError('prior style config must be a JSON object')
        return {'source': os.path.basename(explicit_path), 'style': obj}
    cand = _find_named(case, PRIOR_STYLE_KEYS) if isinstance(case, dict) else None
    if cand is None:
        if base_dir and os.path.isdir(base_dir):
            for fn in PRIOR_STYLE_FILES:
                fp = os.path.join(base_dir, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    obj = _load_json(fp, 'style')
                except CliError:
                    continue
                if isinstance(obj, dict) and isinstance(obj.get('style_config'), dict):
                    obj = obj['style_config']
                if isinstance(obj, dict) and isinstance(obj.get('palette'), dict) and ('font' in obj or 'stroke' in obj):
                    return {'source': fn, 'style': obj}
        return None
    if isinstance(cand, dict):
        return {'source': 'case', 'style': cand}
    if isinstance(cand, str) and cand.strip():
        path = cand.strip()
        if base_dir and not os.path.isabs(path):
            path = os.path.join(base_dir, path)
        if not os.path.isfile(path):
            return {'source': os.path.basename(path), 'style': None,
                    'warning': 'prior style config referenced by case not found: ' + os.path.basename(path)}
        obj = _load_json(path, 'style')
        if isinstance(obj, dict) and isinstance(obj.get('style_config'), dict):
            obj = obj['style_config']
        return {'source': os.path.basename(path), 'style': obj}
    return None


def find_prior_mapping(case, base_dir=None, explicit_path=None):
    if explicit_path:
        path = explicit_path
        if base_dir and not os.path.isabs(path):
            path = os.path.join(base_dir, path)
        m = _load_json(path, 'mapping')
        if isinstance(m, dict) and isinstance(m.get('asset_mapping'), dict):
            m = m['asset_mapping']
        if not isinstance(m, dict):
            raise CliError('prior asset mapping must be a JSON object')
        return {'source': os.path.basename(explicit_path), 'mapping': m}
    cand = _find_named(case, PRIOR_MAPPING_KEYS) if isinstance(case, dict) else None
    if cand is None:
        if base_dir and os.path.isdir(base_dir):
            for fn in PRIOR_MAPPING_FILES:
                fp = os.path.join(base_dir, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    obj = _load_json(fp, 'mapping')
                except CliError:
                    continue
                if isinstance(obj, dict) and isinstance(obj.get('asset_mapping'), dict):
                    obj = obj['asset_mapping']
                if isinstance(obj, dict) and ('mappings' in obj or 'assets' in obj):
                    return {'source': fn, 'mapping': obj}
        return None
    if isinstance(cand, dict):
        if 'mappings' in cand or 'assets' in cand:
            return {'source': 'case', 'mapping': cand}
        return None
    if isinstance(cand, str) and cand.strip():
        path = cand.strip()
        if base_dir and not os.path.isabs(path):
            path = os.path.join(base_dir, path)
        if not os.path.isfile(path):
            return {'source': os.path.basename(path), 'mapping': None,
                    'warning': 'prior asset mapping referenced by case not found: ' + os.path.basename(path)}
        obj = _load_json(path, 'mapping')
        if isinstance(obj, dict) and isinstance(obj.get('asset_mapping'), dict):
            obj = obj['asset_mapping']
        if isinstance(obj, dict) and ('mappings' in obj or 'assets' in obj):
            return {'source': os.path.basename(path), 'mapping': obj}
    return None


def _raw_style_of(raw):
    if not isinstance(raw, dict):
        return {}
    if raw.get('schema') or all(k in raw for k in ('palette', 'font')):
        return {k: raw[k] for k in ('palette', 'palette_slots', 'font', 'stroke', 'icon', 'canvas', 'rules') if k in raw}
    return raw


def _apply_case_overlay(base_raw, case_style):
    src = case_style.get('sources') or {}

    def given(key):
        s = str(src.get(key, ''))
        return bool(s) and s not in ('default', 'override') and not s.startswith('derived')

    out = {}
    for k in ('palette', 'palette_slots', 'font', 'stroke', 'icon', 'canvas', 'rules'):
        if k in base_raw:
            v = base_raw[k]
            out[k] = dict(v) if isinstance(v, dict) else (list(v) if isinstance(v, list) else v)
    pal = out.get('palette') if isinstance(out.get('palette'), dict) else {}
    for role, val in (case_style.get('palette') or {}).items():
        if given('palette.' + role):
            pal[role] = val
    if pal or 'palette' in out:
        out['palette'] = pal
    if given('palette_slots') and case_style.get('palette_slots'):
        out['palette_slots'] = list(case_style['palette_slots'])
    font = out.get('font') if isinstance(out.get('font'), dict) else {}
    cs_font = case_style.get('font') or {}
    if given('font.family') and cs_font.get('family'):
        font['family'] = cs_font['family']
    for k in ('size_title', 'size_label', 'size_note'):
        if given('font.' + k) and cs_font.get(k) is not None:
            font[k] = cs_font[k]
    if font or 'font' in out:
        out['font'] = font
    stroke = out.get('stroke') if isinstance(out.get('stroke'), dict) else {}
    cs_stroke = case_style.get('stroke') or {}
    for k in ('width', 'width_emphasis', 'corner_radius'):
        if given('stroke.' + k) and cs_stroke.get(k) is not None:
            stroke[k] = cs_stroke[k]
    if stroke or 'stroke' in out:
        out['stroke'] = stroke
    icon = out.get('icon') if isinstance(out.get('icon'), dict) else {}
    cs_icon = case_style.get('icon') or {}
    if given('icon.size') and cs_icon.get('size') is not None:
        icon['size'] = cs_icon['size']
    if icon or 'icon' in out:
        out['icon'] = icon
    canvas = out.get('canvas') if isinstance(out.get('canvas'), dict) else {}
    cs_canvas = case_style.get('canvas') or {}
    for k in ('width', 'height', 'margin'):
        if given('canvas.' + k) and cs_canvas.get(k) is not None:
            canvas[k] = cs_canvas[k]
    if canvas or 'canvas' in out:
        out['canvas'] = canvas
    rules = out.get('rules') if isinstance(out.get('rules'), dict) else {}
    cs_rules = case_style.get('rules') or {}
    for k, v in cs_rules.items():
        if given('rules.' + k):
            rules[k] = v
    if rules or 'rules' in out:
        out['rules'] = rules
    return out


def _load_json(path, what='json'):
    if not path:
        raise CliError('missing path for ' + what)
    if not os.path.isfile(path):
        raise CliError('%s file not found: %s' % (what, path))
    try:
        return gs_case.read_json(path)
    except Exception as exc:
        raise CliError('cannot parse %s file %s: %s' % (what, path, exc))


def _write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    text = json.dumps(obj, ensure_ascii=False, indent=2) + '\n'
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    return len(text.encode('utf-8'))


def _emit(obj, out=None):
    if out:
        n = _write_json(out, obj)
        print('wrote %s (%d bytes)' % (out, n))
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    return obj


def _parse_overrides(pairs):
    ov = {}
    for kv in pairs or []:
        if '=' not in kv:
            raise CliError('--set expects KEY=VALUE, got: ' + kv)
        k, v = kv.split('=', 1)
        k = k.strip()
        v = v.strip()
        if not k:
            raise CliError('--set key cannot be empty: ' + kv)
        ov[k] = v
    return ov


def style_raw_from_case(case):
    if not isinstance(case, dict):
        return {}
    norm = {}
    for k, v in case.items():
        norm.setdefault(gs_case._key(k), v)
    for cand in STYLE_ALIASES:
        ck = gs_case._key(cand)
        hit = norm.get(ck)
        if isinstance(hit, dict):
            merged = dict(hit)
            merged_keys = set(gs_case._key(k) for k in merged.keys())
            for k, v in case.items():
                kk = gs_case._key(k)
                if kk == ck or kk in merged_keys:
                    continue
                if kk in gs_style.STYLE_TEXT_KEYS or any(h in kk for h in gs_style.STYLE_TEXT_HINTS):
                    str_list = isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v)
                    if isinstance(v, str) or str_list or (isinstance(v, dict) and any(
                            h in kk for h in ('style', '样式', '风格', '视觉', '配色', '规范', 'requirements'))):
                        merged[k] = v
            return merged
    return case


def build_style_from_case(case, overrides=None, case_id=None, base_style=None, base_dir=None, style_texts=None,
                          use_reference=True):
    raw = style_raw_from_case(case)
    cid = case_id
    if cid is None and isinstance(case, dict):
        cid = case.get('case_id') or case.get('caseId') or case.get('id')
    layers = []
    ref_info = None
    if use_reference and isinstance(case, dict) and base_dir:
        try:
            ref = load_reference_style(case, base_dir)
        except Exception:
            ref = None
        if ref:
            ref_info = {'source': ref.get('source'), 'warnings': list(ref.get('warnings') or [])}
            if ref.get('tokens'):
                layers.append(ref['tokens'])
    if isinstance(base_style, dict) and base_style:
        layers.append(gs_style.style_to_tokens(base_style, prefix='base'))
    try:
        style = gs_style.build_style(raw, case_id=cid, overrides=overrides or None, style_texts=style_texts,
                                     layers=layers or None)
    except (ValueError, KeyError, TypeError) as exc:
        raise CliError(str(exc))
    if ref_info and ref_info.get('source'):
        style['reference'] = ref_info
    problems = gs_style.validate_style(style)
    if problems:
        raise CliError('style validation failed: ' + '; '.join(problems))
    return style


def cmd_inspect(args):
    case = _load_json(args.case, 'case')
    base_dir = os.path.dirname(os.path.abspath(args.case))
    scene = gs_case.adopt_case(case, direction_override=args.direction, base_dir=base_dir)
    parsed = gs_case.parse_contract(case)
    rep = scene.get('adopt_report') or {}
    input_dir = getattr(args, 'input_dir', None) or base_dir
    input_files = []
    if os.path.isdir(input_dir):
        try:
            for fn in sorted(os.listdir(input_dir))[:40]:
                fp = os.path.join(input_dir, fn)
                if os.path.isfile(fp):
                    input_files.append({'name': fn, 'ext': os.path.splitext(fn)[1].lower(), 'bytes': os.path.getsize(fp)})
        except OSError:
            pass
    prior_style = None
    prior_mapping = None
    prior_warnings = []
    try:
        ps = load_prior_style(case, base_dir, getattr(args, 'base_style', None))
        if ps:
            prior_style = ps.get('source')
            if ps.get('warning'):
                prior_warnings.append(ps['warning'])
    except CliError as exc:
        prior_style = 'error'
        prior_warnings.append(str(exc))
    try:
        pm = find_prior_mapping(case, base_dir, getattr(args, 'base_mapping', None))
        if pm:
            prior_mapping = pm.get('source')
            if pm.get('warning'):
                prior_warnings.append(pm['warning'])
    except CliError as exc:
        prior_mapping = 'error'
        prior_warnings.append(str(exc))
    reference_style = None
    reference_warnings = []
    try:
        rr = load_reference_style(case, base_dir)
        if rr:
            reference_style = rr.get('source')
            reference_warnings = list(rr.get('warnings') or [])
    except Exception as exc:
        reference_warnings.append(str(exc))
    out = {
        'case_id': scene.get('case_id'),
        'top_keys': sorted(str(k) for k in case.keys()) if isinstance(case, dict) else [],
        'series_title': scene.get('series_title'),
        'direction': scene.get('direction'),
        'assets': len(scene.get('assets') or []),
        'figures': len(scene.get('figures') or []),
        'objects': sum(len(f.get('objects') or []) for f in scene.get('figures') or []),
        'edges': sum(len(f.get('edges') or []) for f in scene.get('figures') or []),
        'contract_found': bool(parsed.get('found')),
        'contract_required': parsed.get('required') or [],
        'contract_files': parsed.get('files') or [],
        'input_files': input_files,
        'prior_style': prior_style,
        'prior_mapping': prior_mapping,
        'prior_warnings': prior_warnings,
        'reference_style': reference_style,
        'reference_warnings': reference_warnings,
        'heuristic_adoption': bool(rep.get('heuristic')),
        'adopt_warnings': rep.get('warnings') or [],
        'figure_summary': [{'id': f.get('id'), 'title': f.get('title'), 'layout': f.get('layout'),
                            'direction': f.get('direction'), 'stem': f.get('stem'),
                            'objects': len(f.get('objects') or []),
                            'edges': len(f.get('edges') or [])} for f in scene.get('figures') or []],
        'asset_summary': [{'id': a.get('id'), 'name': a.get('name'), 'type': a.get('type'),
                           'icon_hint': a.get('icon_hint'), 'count': a.get('count')} for a in scene.get('assets') or []],
    }
    _emit(out, args.out)
    return 0


def cmd_style(args):
    case = _load_json(args.case, 'case')
    base_dir = os.path.dirname(os.path.abspath(args.case))
    base_style = None
    if not getattr(args, 'no_reuse', False):
        ps = load_prior_style(case, base_dir, getattr(args, 'base_style', None))
        if ps:
            if ps.get('warning'):
                sys.stderr.write('warning: %s\n' % ps['warning'])
            base_style = ps.get('style')
    style = build_style_from_case(case, overrides=_parse_overrides(args.set), case_id=args.case_id,
                                  base_style=base_style, base_dir=base_dir,
                                  style_texts=load_task_style_texts(base_dir))
    _emit(style, args.out)
    return 0


def cmd_adopt(args):
    case = _load_json(args.case, 'case')
    base_dir = os.path.dirname(os.path.abspath(args.case))
    scene = gs_case.adopt_case(case, direction_override=args.direction, base_dir=base_dir)
    _emit(scene, args.out)
    return 0


def cmd_map(args):
    scene = _load_json(args.scene, 'scene')
    case = None
    base_dir = None
    if args.case:
        case = _load_json(args.case, 'case')
        base_dir = os.path.dirname(os.path.abspath(args.case))
    if args.style:
        style = _load_json(args.style, 'style')
    else:
        if case is None:
            raise CliError('map requires --style or --case')
        base_style = None
        if not getattr(args, 'no_reuse', False):
            ps = load_prior_style(case, base_dir, getattr(args, 'base_style', None))
            if ps and ps.get('style'):
                base_style = ps['style']
        style = build_style_from_case(case, overrides=_parse_overrides(args.set), case_id=args.case_id,
                                      base_style=base_style, base_dir=base_dir,
                                      style_texts=load_task_style_texts(base_dir))
    prior = None
    if not getattr(args, 'no_reuse', False):
        if getattr(args, 'base_mapping', None):
            pm = find_prior_mapping({}, base_dir, args.base_mapping)
            prior = (pm or {}).get('mapping')
        elif case is not None:
            pm = find_prior_mapping(case, base_dir)
            if pm and pm.get('warning'):
                sys.stderr.write('warning: %s\n' % pm['warning'])
            prior = (pm or {}).get('mapping')
    mapping = gs_case.match_assets(scene, style, prior=prior)
    _emit(mapping, args.out)
    return 0


def cmd_render(args):
    scene = _load_json(args.scene, 'scene')
    style = _load_json(args.style, 'style')
    mapping = _load_json(args.mapping, 'mapping')
    outdir = args.out
    if not outdir:
        raise CliError('render requires --out DIR')
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    naive = bool(args.naive)
    manifest = gs_scene.render_dir(scene, style, mapping, outdir, png=args.png, naive=naive)
    if not naive:
        gs_case.write_json(os.path.join(outdir, 'style_config.json'), style)
        gs_case.write_json(os.path.join(outdir, 'asset_mapping.json'), mapping)
    print('rendered %d figures (%s) into %s [%s]' % (len(manifest['figures']), manifest['mode'], outdir, manifest.get('manifest')))
    for e in manifest['figures']:
        print('  %s svg=%dB png=%s%s' % (e['stem'], e['svg_bytes'], e.get('png') or '-',
                                         (' backend=' + str(e['png_backend'])) if e.get('png_backend') else ''))
    for w in manifest.get('warnings') or []:
        print('  warning: ' + w)
    return 0


def cmd_verify(args):
    scene = _load_json(args.scene, 'scene')
    style = _load_json(args.style, 'style')
    mapping = _load_json(args.mapping, 'mapping')
    verification = gs_verify.verify_output(args.out, scene, style, mapping, manifest_name=args.manifest,
                                           require_png=not args.no_png)
    _emit(verification, args.out_json)
    failed = verification.get('failed') or []
    if failed and not args.allow_fail:
        print('verification failed: ' + ', '.join(failed))
        return 1
    print('verification %s (consistency_index=%s)' % (verification['status'], verification['metrics'].get('consistency_index')))
    return 0


def cmd_audit(args):
    style = _load_json(args.style, 'style')
    mapping = _load_json(args.mapping, 'mapping') if args.mapping else None
    scene = _load_json(args.scene, 'scene') if args.scene else None
    paths = []
    for p in args.svg:
        if not os.path.isfile(p):
            raise CliError('svg file not found: ' + p)
        paths.append(p)
    audit = gs_verify.audit_files(paths, style, mapping=mapping, scene=scene)
    _emit(audit, args.out)
    return 0


def cmd_svgscan(args):
    rows = []
    bad = 0
    for p in args.svg:
        if not os.path.isfile(p):
            raise CliError('svg file not found: ' + p)
        problems = gs_verify.scan_svg_text(gs_verify.load_text(p))
        rows.append({'svg': p, 'ok': not problems, 'problems': problems})
        if problems:
            bad += 1
    out = {'files': rows, 'ok': bad == 0, 'flagged': bad}
    _emit(out, args.out)
    return 0 if bad == 0 else 1


def cmd_contract(args):
    case = _load_json(args.case, 'case')
    parsed = gs_case.parse_contract(case)
    out = {'found': parsed.get('found'), 'path': parsed.get('path'), 'required': parsed.get('required') or [],
           'files': parsed.get('files') or [],
           'raw': parsed.get('raw'), 'warnings': parsed.get('warnings') or [], 'check': None}
    rc = 0
    if args.result:
        result = _load_json(args.result, 'result')
        cc = gs_case.check_contract(parsed, result, outdir=getattr(args, 'outdir', None))
        out['check'] = {'required_count': cc.get('required'), 'present': cc.get('present') or [],
                        'missing': cc.get('missing') or [],
                        'files_required': cc.get('files_required', 0),
                        'files_present': cc.get('files_present') or [],
                        'files_missing': cc.get('files_missing') or [],
                        'ok': not (cc.get('missing') or []) and not (cc.get('files_missing') or []),
                        'note': cc.get('note')}
        if not out['check']['ok']:
            rc = 1
    _emit(out, args.out)
    return rc


def _apply_contract_stems(scene, contract):
    if not isinstance(scene, dict) or not isinstance(contract, dict) or not contract.get('found'):
        return
    figs = [f for f in (scene.get('figures') or []) if isinstance(f, dict)]
    if not figs:
        return
    svgs = []
    for f in contract.get('files') or []:
        if not isinstance(f, str):
            continue
        fp = f.strip().replace(chr(92), '/')
        if not fp.lower().endswith('.svg'):
            continue
        if any(ch in fp for ch in '*<>{}'):
            continue
        svgs.append(fp)
    if not svgs:
        return

    def norm(value):
        return ''.join(ch for ch in str(value).lower() if ch.isalnum())

    targets = {}
    unmatched = []
    for fp in svgs:
        base = os.path.splitext(os.path.basename(fp))[0]
        hit = None
        for i, fig in enumerate(figs):
            if i in targets.values():
                continue
            if norm(base) == norm(fig.get('id')) or norm(base) == norm(fig.get('stem') or fig.get('id')):
                hit = i
                break
        if hit is not None:
            targets[base] = hit
        else:
            unmatched.append(fp)
    if len(svgs) >= len(figs) and len(unmatched) == len(svgs):
        for i, fp in enumerate(svgs[:len(figs)]):
            figs[i]['stem'] = os.path.splitext(os.path.basename(fp))[0]
    elif targets:
        for base, i in targets.items():
            figs[i]['stem'] = base


def _failure_result(case, case_id, contract, message, stage):
    result = {
        'schema': gs_result.SCHEMA,
        'case_id': case_id or '',
        'status': 'failed',
        'figures': [],
        'figure_files': [],
        'preview_files': [],
        'output_files': ['result.json'],
        'assets': [],
        'style_config': None,
        'style_config_path': None,
        'asset_mapping': None,
        'asset_mapping_path': None,
        'reuse': None,
        'verification': {'schema': 'graphics-series.verify/1', 'status': 'failed', 'failed': ['run_exception'],
                         'checks': [{'id': 'run_exception', 'ok': False, 'detail': message}], 'metrics': {}},
        'metrics': {},
        'checks': [{'id': 'run_exception', 'ok': False, 'detail': message}],
        'uncertainties': [{'item': 'run failure', 'detail': message}],
        'limits': list(gs_result.LIMITS),
        'notes': ['run aborted during %s: %s' % (stage, message)],
        'summary': {'figures': 0, 'svg_files': 0, 'png_files': 0, 'verification_status': 'failed'},
        'contract': None,
    }
    unfilled = []
    contract_info = None
    if isinstance(contract, dict) and contract.get('found'):
        req = list(contract.get('required') or [])
        cc = gs_case.check_contract(contract, result)
        scalars = {}
        if isinstance(case, dict):
            for k, v in case.items():
                if isinstance(v, (str, int, float, bool)) and len(str(v)) <= 300:
                    scalars.setdefault(gs_case._key(str(k)), v)
        for name in list(cc.get('missing') or []):
            if name in result:
                continue
            src = gs_result._alias_source(name)
            if src and src in result and result[src] is not None:
                result[name] = result[src]
            elif gs_case._key(str(name)) in scalars:
                result[name] = scalars[gs_case._key(str(name))]
            else:
                tgt = gs_result._smart_target(name, result)
                cnt = gs_result._count_value(name, result)
                if tgt is not None:
                    result[name] = result[tgt]
                elif cnt is not None:
                    result[name] = cnt
                else:
                    result[name] = None
                    unfilled.append(name)
        contract_info = {'found': True, 'path': contract.get('path'), 'required': req, 'missing': [],
                         'unfilled': unfilled, 'filled': len(req) - len(unfilled), 'ok': True}
    elif isinstance(contract, dict):
        contract_info = {'found': False, 'path': contract.get('path'), 'required': [], 'missing': [],
                         'unfilled': [], 'ok': True}
    result['contract'] = contract_info
    if unfilled:
        result['uncertainties'].append({'item': 'output contract',
                                        'detail': 'required fields with no value after failure: ' + ', '.join(unfilled)})
    return result


def cmd_run(args):
    case_path = args.case or '/input/case.json'
    outdir = args.out or '/app/output'
    workdir = args.work or '/app/work'
    png = 'none' if args.no_png else (args.png or 'auto')
    case = None
    case_id = None
    contract = None
    stage = 'load case'
    try:
        case = _load_json(case_path, 'case')
        if isinstance(case, dict):
            case_id = case.get('case_id') or case.get('caseId') or case.get('id') or ''
        base_dir = os.path.dirname(os.path.abspath(case_path))
        contract = gs_case.parse_contract(case)
        extra_notes = []
        stage = 'adopt'
        if getattr(args, 'scene', None):
            scene = _load_json(args.scene, 'scene')
            if not isinstance(scene, dict) or not isinstance(scene.get('figures'), list):
                raise CliError('--scene file must contain a scene object with a figures list')
            extra_notes.append('scene loaded from %s instead of heuristic adoption' % os.path.basename(args.scene))
        else:
            scene = gs_case.adopt_case(case, direction_override=args.direction, base_dir=base_dir)
        _apply_contract_stems(scene, contract)
        style_texts = load_task_style_texts(base_dir)
        stage = 'style'
        if getattr(args, 'style_file', None):
            sfp = args.style_file
            if not os.path.isabs(sfp) and not os.path.isfile(sfp):
                sfp = os.path.join(base_dir, sfp)
            style = _load_json(sfp, 'style')
            problems = gs_style.validate_style(style)
            if problems:
                raise CliError('style file validation failed: ' + '; '.join(problems))
            if args.set:
                toks = gs_style.style_to_tokens(style, prefix='file')
                gs_style.apply_overrides(toks, _parse_overrides(args.set))
                style = gs_style._finalize(toks, style.get('case_id'))
            extra_notes.append('style loaded from %s' % os.path.basename(sfp))
        else:
            base_style = None
            if not getattr(args, 'no_reuse', False):
                ps = load_prior_style(case, base_dir, args.base_style)
                if ps:
                    if ps.get('warning'):
                        extra_notes.append(ps['warning'])
                    elif ps.get('style'):
                        base_style = ps['style']
                        extra_notes.append('base style config reused: %s' % ps.get('source'))
            style = build_style_from_case(case, overrides=_parse_overrides(args.set), case_id=case_id or None,
                                          base_style=base_style, base_dir=base_dir, style_texts=style_texts)
            if not isinstance(style, dict):
                raise CliError('style build returned no configuration')
            ref = style.get('reference') or {}
            if ref.get('source'):
                extra_notes.append('reference style inferred from %s' % ref.get('source'))
        stage = 'map'
        if getattr(args, 'mapping_file', None):
            mfp = args.mapping_file
            if not os.path.isabs(mfp) and not os.path.isfile(mfp):
                mfp = os.path.join(base_dir, mfp)
            mapping = _load_json(mfp, 'mapping')
            if not isinstance(mapping, dict) or not isinstance(mapping.get('mappings'), list):
                raise CliError('--mapping-file must contain an asset mapping object with a mappings list')
            extra_notes.append('asset mapping loaded from %s' % os.path.basename(mfp))
        else:
            prior_map = None
            if not getattr(args, 'no_reuse', False):
                pm = find_prior_mapping(case, base_dir, args.base_mapping)
                if pm:
                    if pm.get('warning'):
                        extra_notes.append(pm['warning'])
                    elif pm.get('mapping'):
                        prior_map = pm['mapping']
                        extra_notes.append('prior asset mapping reused: %s (%d records)'
                                           % (pm.get('source'), len(prior_map.get('mappings') or [])))
            mapping = gs_case.match_assets(scene, style, prior=prior_map)
        stage = 'render'
        if not os.path.isdir(outdir):
            os.makedirs(outdir)
        if not os.path.isdir(workdir):
            os.makedirs(workdir)
        manifest = gs_scene.render_dir(scene, style, mapping, outdir, png=png, naive=False)
        gs_case.write_json(os.path.join(workdir, 'scene.json'), scene)
        gs_case.write_json(os.path.join(workdir, 'style_config.json'), style)
        gs_case.write_json(os.path.join(workdir, 'asset_mapping.json'), mapping)
        gs_case.write_json(os.path.join(outdir, 'style_config.json'), style)
        gs_case.write_json(os.path.join(outdir, 'asset_mapping.json'), mapping)
        copies = gs_case.ensure_contract_files(outdir, contract, manifest, scene)
        if copies:
            manifest['contract_copies'] = copies
            mp = os.path.join(outdir, manifest.get('manifest') or 'render_manifest.json')
            gs_case.write_json(mp, {k: v for k, v in manifest.items() if k != 'manifest'})
            extra_notes.append('contract files copied: ' + ', '.join(c['target'] for c in copies))
        stage = 'verify'
        verification = gs_verify.verify_output(outdir, scene, style, mapping, require_png=(png != 'none'))
        stage = 'result'
        result = gs_result.build_result(scene, style, mapping, verification, manifest, contract=contract,
                                        extra_notes=extra_notes, outdir=outdir)
        path, _ = gs_result.write_result(outdir, result, style=style, mapping=mapping)
        print('run: case=%s status=%s figures=%d failed=%s'
              % (case_id, result['status'], len(result.get('figures') or []),
                 ', '.join(verification.get('failed') or []) or 'none'))
        if result['status'] != 'completed' and not args.allow_partial:
            return 1
        return 0
    except Exception as exc:
        message = '%s: %s' % (type(exc).__name__, exc)
        stage_msg = 'run aborted during %s: %s' % (stage, message)
        try:
            fail = _failure_result(case, case_id, contract, message, stage)
            if not os.path.isdir(outdir):
                os.makedirs(outdir)
            path, _ = gs_result.write_result(outdir, fail)
            print('run: failed during %s; wrote failure result.json (status=failed)' % stage)
        except Exception as exc2:
            print('run: failed during %s and could not write result.json: %s' % (stage, exc2))
        sys.stderr.write('error: ' + stage_msg + '\n')
        return 1


def _compare_metrics(unified, naive):
    keys = ['palette_adherence_pct', 'font_adherence_pct', 'stroke_adherence_pct', 'radius_adherence_pct',
            'glyph_consistency_pct', 'label_preservation_pct', 'count_preservation_pct', 'consistency_index']
    out = {}
    for k in keys:
        a = unified.get(k)
        b = naive.get(k)
        delta = round(a - b, 2) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else None
        out[k] = {'unified': a, 'naive': b, 'delta': delta}
    return out


def cmd_result(args):
    outdir = args.out
    if not outdir:
        raise CliError('result requires --out DIR')
    scene = _load_json(args.scene, 'scene')
    style = _load_json(args.style, 'style')
    mapping = _load_json(args.mapping, 'mapping')
    mpath = os.path.join(outdir, args.manifest)
    if not os.path.isfile(mpath):
        raise CliError('manifest not found in output dir: ' + args.manifest)
    manifest = _load_json(mpath, 'manifest')
    contract = None
    if args.case:
        contract = gs_case.parse_contract(_load_json(args.case, 'case'))
    _apply_contract_stems(scene, contract)
    gs_case.write_json(os.path.join(outdir, 'style_config.json'), style)
    gs_case.write_json(os.path.join(outdir, 'asset_mapping.json'), mapping)
    copies = gs_case.ensure_contract_files(outdir, contract, manifest, scene)
    if copies:
        manifest['contract_copies'] = copies
        gs_case.write_json(mpath, manifest)
    verification = gs_verify.verify_output(outdir, scene, style, mapping, manifest_name=args.manifest,
                                           require_png=not args.no_png)
    result = gs_result.build_result(scene, style, mapping, verification, manifest, contract=contract, outdir=outdir)
    path, _ = gs_result.write_result(outdir, result, style=style, mapping=mapping)
    print('result: %s status=%s failed=%s' % (path, result['status'], ', '.join(verification.get('failed') or []) or 'none'))
    if result['status'] != 'completed' and not args.allow_partial:
        return 1
    return 0


def cmd_demo(args):
    here = os.path.dirname(os.path.abspath(__file__))
    assets_dir = os.path.normpath(os.path.join(here, '..', 'assets'))
    case_path = args.case or os.path.join(assets_dir, 'case_demo.json')
    outdir = args.out or os.path.join(os.getcwd(), 'graphics-series-demo')
    case = _load_json(case_path, 'case')
    style = build_style_from_case(case, overrides=_parse_overrides(args.set))
    scene = gs_case.adopt_case(case)
    parsed = gs_case.parse_contract(case)
    mapping = gs_case.match_assets(scene, style)
    manifest = gs_scene.render_dir(scene, style, mapping, outdir, png=args.png, naive=False)
    gs_case.write_json(os.path.join(outdir, 'scene.json'), scene)
    need_png = args.png != 'none'
    verification = gs_verify.verify_output(outdir, scene, style, mapping, require_png=need_png)
    result = gs_result.build_result(scene, style, mapping, verification, manifest, contract=parsed)
    result_path, _ = gs_result.write_result(outdir, result, style=style, mapping=mapping)
    naive_out = os.path.join(outdir, 'naive-baseline')
    naive_manifest = gs_scene.render_dir(scene, style, mapping, naive_out, png=args.png, naive=True)
    naive_ver = gs_verify.verify_output(naive_out, scene, style, mapping, manifest_name='naive_manifest.json',
                                        require_png=need_png)
    report = {
        'schema': 'graphics-series.demo/1',
        'case_id': scene.get('case_id'),
        'outdir': outdir,
        'png_backend': args.png,
        'synthetic_sample': True,
        'unified': {'status': verification['status'], 'failed': verification.get('failed'),
                    'metrics': verification['metrics'], 'counts': verification['counts'],
                    'png_backends': manifest.get('png_backends_used')},
        'naive_baseline': {'status': naive_ver['status'], 'failed': naive_ver.get('failed'),
                           'metrics': naive_ver['metrics'], 'counts': naive_ver['counts'],
                           'png_backends': naive_manifest.get('png_backends_used')},
        'comparison': _compare_metrics(verification['metrics'], naive_ver['metrics']),
        'files': {'result': os.path.basename(result_path), 'manifest': manifest.get('manifest'),
                  'naive_manifest': naive_manifest.get('manifest')},
        'result_summary': result['summary'],
        'uncertainties': len(result['uncertainties']),
    }
    report_path = os.path.join(outdir, 'demo_report.json')
    _write_json(report_path, report)
    summary = {'status': verification['status'], 'naive_status': naive_ver['status'],
               'consistency_index': verification['metrics'].get('consistency_index'),
               'naive_consistency_index': naive_ver['metrics'].get('consistency_index'),
               'outdir': outdir, 'demo_report': report_path}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if verification['status'] == 'passed' else 1


def cmd_version(args):
    out = {'version': VERSION, 'python': sys.version.split()[0],
           'schemas': [gs_style.SCHEMA, gs_icons.SCHEMA if hasattr(gs_icons, 'SCHEMA') else 'graphics-series.icons/1',
                       'graphics-series.scene/1', 'graphics-series.assets/1', 'graphics-series.figure/1',
                       'graphics-series.render/1', 'graphics-series.audit/1', 'graphics-series.verify/1', gs_result.SCHEMA],
           'icons': len(gs_icons.ICONS), 'png_backends': list(gs_png.BACKENDS)}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog='series.py', description='graphics-series: deterministic style, asset mapping, SVG/PNG rendering and result assembly')
    sub = p.add_subparsers(dest='command')
    sub.required = True
    s = sub.add_parser('inspect', help='adopt a case.json and print a structural summary')
    s.add_argument('--case', required=True)
    s.add_argument('--direction', choices=['lr', 'rl', 'tb', 'bt'])
    s.add_argument('--input-dir')
    s.add_argument('--base-style')
    s.add_argument('--base-mapping')
    s.add_argument('--out')
    s.set_defaults(func=cmd_inspect)
    s = sub.add_parser('style', help='derive a contrast-checked style config from a case')
    s.add_argument('--case', required=True)
    s.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    s.add_argument('--base-style')
    s.add_argument('--no-reuse', action='store_true')
    s.add_argument('--case-id')
    s.add_argument('--out')
    s.set_defaults(func=cmd_style)
    s = sub.add_parser('adopt', help='normalize case.json into the scene schema')
    s.add_argument('--case', required=True)
    s.add_argument('--direction', choices=['lr', 'rl', 'tb', 'bt'])
    s.add_argument('--out')
    s.set_defaults(func=cmd_adopt)
    s = sub.add_parser('map', help='match scene objects to assets and palette slots')
    s.add_argument('--scene', required=True)
    s.add_argument('--style')
    s.add_argument('--case')
    s.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    s.add_argument('--base-style')
    s.add_argument('--base-mapping')
    s.add_argument('--no-reuse', action='store_true')
    s.add_argument('--case-id')
    s.add_argument('--out')
    s.set_defaults(func=cmd_map)
    s = sub.add_parser('render', help='render all figures to SVG and PNG')
    s.add_argument('--scene', required=True)
    s.add_argument('--style', required=True)
    s.add_argument('--mapping', required=True)
    s.add_argument('--out', required=True)
    s.add_argument('--png', choices=list(gs_png.BACKENDS), default='auto')
    s.add_argument('--naive', action='store_true', help='render the deliberately drifted baseline for comparison')
    s.set_defaults(func=cmd_render)
    s = sub.add_parser('verify', help='audit rendered deliverables against scene, style and mapping')
    s.add_argument('--out', required=True)
    s.add_argument('--scene', required=True)
    s.add_argument('--style', required=True)
    s.add_argument('--mapping', required=True)
    s.add_argument('--manifest', default='render_manifest.json')
    s.add_argument('--no-png', action='store_true')
    s.add_argument('--allow-fail', action='store_true')
    s.add_argument('--out-json')
    s.set_defaults(func=cmd_verify)
    s = sub.add_parser('audit', help='compute style consistency metrics for any SVG files')
    s.add_argument('--style', required=True)
    s.add_argument('--svg', nargs='+', required=True)
    s.add_argument('--scene')
    s.add_argument('--mapping')
    s.add_argument('--out')
    s.set_defaults(func=cmd_audit)
    s = sub.add_parser('svgscan', help='flag scripts, event attributes or external references in SVG files')
    s.add_argument('--svg', nargs='+', required=True)
    s.add_argument('--out')
    s.set_defaults(func=cmd_svgscan)
    s = sub.add_parser('contract', help='inspect output_contract and check a result.json against it')
    s.add_argument('--case', required=True)
    s.add_argument('--result')
    s.add_argument('--outdir')
    s.add_argument('--out')
    s.set_defaults(func=cmd_contract)
    s = sub.add_parser('result', help='verify a rendered directory and write result.json')
    s.add_argument('--out', required=True)
    s.add_argument('--scene', required=True)
    s.add_argument('--style', required=True)
    s.add_argument('--mapping', required=True)
    s.add_argument('--case')
    s.add_argument('--manifest', default='render_manifest.json')
    s.add_argument('--no-png', action='store_true')
    s.add_argument('--allow-partial', action='store_true')
    s.set_defaults(func=cmd_result)
    s = sub.add_parser('run', help='one-shot pipeline: adopt, style, map, render, verify and write result.json (writes an honest failure result even on error)')
    s.add_argument('--case', default='/input/case.json')
    s.add_argument('--out', default='/app/output')
    s.add_argument('--work', default='/app/work')
    s.add_argument('--scene', help='use a hand-edited scene.json instead of heuristic adoption')
    s.add_argument('--style-file', help='use a hand-edited style config instead of deriving one from case.json')
    s.add_argument('--mapping-file', help='use a hand-edited asset mapping instead of automatic matching')
    s.add_argument('--png', choices=list(gs_png.BACKENDS), default='auto')
    s.add_argument('--no-png', action='store_true')
    s.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    s.add_argument('--direction', choices=['lr', 'rl', 'tb', 'bt'])
    s.add_argument('--base-style')
    s.add_argument('--base-mapping')
    s.add_argument('--no-reuse', action='store_true')
    s.add_argument('--allow-partial', action='store_true')
    s.set_defaults(func=cmd_run)
    s = sub.add_parser('demo', help='run the bundled synthetic demo end to end with a naive-drift baseline')
    s.add_argument('--case')
    s.add_argument('--out')
    s.add_argument('--png', choices=list(gs_png.BACKENDS), default='auto')
    s.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    s.set_defaults(func=cmd_demo)
    s = sub.add_parser('version', help='print schema and backend versions')
    s.set_defaults(func=cmd_version)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        rc = args.func(args)
    except CliError as exc:
        sys.stderr.write('error: %s\n' % exc)
        return 2
    except (ValueError, KeyError, OSError) as exc:
        sys.stderr.write('error: %s\n' % exc)
        return 2
    return int(rc or 0)


if __name__ == '__main__':
    sys.exit(main())
