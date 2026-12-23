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

VERSION = '1.0.0'
STYLE_ALIASES = ['style', 'style_requirements', 'style_rules', 'style_guide', 'style_config', 'reference_style',
                 'visual_style', 'theme', 'design_rules', 'style_spec', '样式', '样式要求', '风格', '参考样式',
                 '视觉规范', '视觉风格', '样式配置', '设计要求']


class CliError(Exception):
    pass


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
        hit = norm.get(gs_case._key(cand))
        if isinstance(hit, (dict, list)):
            return hit
    return case


def build_style_from_case(case, overrides=None, case_id=None):
    raw = style_raw_from_case(case)
    cid = case_id
    if cid is None and isinstance(case, dict):
        cid = case.get('case_id') or case.get('caseId') or case.get('id')
    try:
        style = gs_style.build_style(raw, case_id=cid, overrides=overrides or None)
    except (ValueError, KeyError, TypeError) as exc:
        raise CliError(str(exc))
    problems = gs_style.validate_style(style)
    if problems:
        raise CliError('style validation failed: ' + '; '.join(problems))
    return style


def cmd_inspect(args):
    case = _load_json(args.case, 'case')
    scene = gs_case.adopt_case(case, direction_override=args.direction)
    parsed = gs_case.parse_contract(case)
    rep = scene.get('adopt_report') or {}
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
        'heuristic_adoption': bool(rep.get('heuristic')),
        'adopt_warnings': rep.get('warnings') or [],
        'figure_summary': [{'id': f.get('id'), 'title': f.get('title'), 'layout': f.get('layout'),
                            'direction': f.get('direction'), 'objects': len(f.get('objects') or []),
                            'edges': len(f.get('edges') or [])} for f in scene.get('figures') or []],
        'asset_summary': [{'id': a.get('id'), 'name': a.get('name'), 'type': a.get('type'),
                           'icon_hint': a.get('icon_hint'), 'count': a.get('count')} for a in scene.get('assets') or []],
    }
    _emit(out, args.out)
    return 0


def cmd_style(args):
    case = _load_json(args.case, 'case')
    style = build_style_from_case(case, overrides=_parse_overrides(args.set), case_id=args.case_id)
    _emit(style, args.out)
    return 0


def cmd_adopt(args):
    case = _load_json(args.case, 'case')
    scene = gs_case.adopt_case(case, direction_override=args.direction)
    _emit(scene, args.out)
    return 0


def cmd_map(args):
    scene = _load_json(args.scene, 'scene')
    if args.style:
        style = _load_json(args.style, 'style')
    else:
        case = _load_json(args.case, 'case')
        style = build_style_from_case(case, overrides=_parse_overrides(args.set), case_id=args.case_id)
    mapping = gs_case.match_assets(scene, style)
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
           'raw': parsed.get('raw'), 'warnings': parsed.get('warnings') or [], 'check': None}
    rc = 0
    if args.result:
        result = _load_json(args.result, 'result')
        cc = gs_case.check_contract(parsed, result)
        out['check'] = {'required_count': cc.get('required'), 'present': cc.get('present') or [],
                        'missing': cc.get('missing') or [], 'ok': not (cc.get('missing') or []),
                        'note': cc.get('note')}
        if cc.get('missing'):
            rc = 1
    _emit(out, args.out)
    return rc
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
    verification = gs_verify.verify_output(outdir, scene, style, mapping, manifest_name=args.manifest,
                                           require_png=not args.no_png)
    result = gs_result.build_result(scene, style, mapping, verification, manifest, contract=contract)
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
    s.add_argument('--out')
    s.set_defaults(func=cmd_inspect)
    s = sub.add_parser('style', help='derive a contrast-checked style config from a case')
    s.add_argument('--case', required=True)
    s.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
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
