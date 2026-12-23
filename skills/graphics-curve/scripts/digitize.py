#!/usr/bin/env python3
"""CLI entry point for the graphics-curve skill (Python stdlib only, offline, deterministic).

Main usage (runtime contract; both <skill>/digitize.py and <skill>/scripts/digitize.py work):
    digitize.py <image> <meta.json> <output_dir> [--case case.json] [--result result.json]
                [--override override.json] [--quiet]
    digitize.py [auto] [<input_dir>] [<output_dir>]
        no positional arguments: auto-discover the chart image and meta.json under
        $GC_INPUT_DIR, /input, /app/input, ./input or the current directory, and write to
        /app/output when /app exists (otherwise ./output).

Extra helpers:
    digitize.py verify <output_dir>        validate data.csv / figure.svg consistency
    digitize.py inspect <image> <meta>     print detected frame, ticks and parsed meta
    digitize.py demo <new_dir>             render synthetic fictional demo charts, digitize
                                           them and compare against a naive baseline
"""
import csv
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import curvelib
import imgio
import synthviz

USAGE = '''usage:
  digitize.py <image> <meta.json> <output_dir> [options]
  digitize.py [auto] [<input_dir>] [<output_dir>]
  digitize.py verify <output_dir>
  digitize.py inspect <image> <meta.json>
  digitize.py demo <new_dir>
options:
  --case <case.json>      platform case metadata (case_id + output contract fields)
  --result <result.json>  result.json path (default <output_dir>/result.json)
  --override <file.json>  manual overrides (plot_box, ticks, scale, min/max, ...)
  --input-dir <dir>       where to auto-find the image and meta.json
  --out <dir>             output directory (same as the 3rd positional argument)
  --quiet                 less console output
'''


def _pop_opt(args, name, default=None):
    if name in args:
        k = args.index(name)
        if k + 1 >= len(args):
            raise SystemExit('missing value for ' + name)
        v = args[k + 1]
        del args[k:k + 2]
        return v
    return default


def _pop_flag(args, name):
    if name in args:
        args.remove(name)
        return True
    return False


_IMG_EXT = ('.png', '.jpg', '.jpeg')


def _scan_dir(root, max_depth=2):
    out = []
    if not root or not os.path.isdir(root):
        return out
    base_depth = root.rstrip('/' + chr(92)).count(os.sep)
    for dp, dn, fn in os.walk(root):
        depth = dp.rstrip('/' + chr(92)).count(os.sep) - base_depth
        dn[:] = sorted(d for d in dn if d not in ('__pycache__', '.git', 'node_modules', 'output', 'out')
                       and not d.startswith('.'))
        for f in sorted(fn):
            out.append(os.path.join(dp, f))
        if depth + 1 >= max_depth:
            dn[:] = []
    return out


def _read_json_dict(path):
    try:
        with open(path, encoding='utf-8-sig') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def discover_inputs(input_dir=None):
    """Find chart image + meta.json without hard-coded file names."""
    roots = []
    if input_dir:
        roots.append(input_dir)
    env_dir = os.environ.get('GC_INPUT_DIR')
    if env_dir:
        roots.append(env_dir)
    roots.extend(['/input', '/app/input', '/data/input', 'input', '.'])
    seen = set()

    def pick_from(files):
        images = []
        metas = []
        seen_f = set()
        for p in files:
            ap = os.path.abspath(p)
            if ap in seen_f:
                continue
            seen_f.add(ap)
            low = os.path.basename(p).lower()
            if low.endswith(_IMG_EXT):
                images.append(p)
            elif low.endswith('.json'):
                metas.append(p)

        def img_rank(p):
            b = os.path.basename(p).lower()
            s = 0
            for kw in ('meta', 'truth', 'override', 'case', 'spec', 'summary', 'result', 'plan', 'config'):
                if kw in b:
                    s += 40
            for k, kw in enumerate(('chart', 'curve', 'figure', 'plot', 'graph', 'input', 'image', 'data')):
                if kw in b:
                    s -= (10 - k)
            return (s, b, p)

        def meta_rank(p):
            b = os.path.basename(p).lower()
            if b == 'meta.json':
                return (0, b, p)
            if 'meta' in b:
                return (1, b, p)
            return (2, b, p)

        images.sort(key=img_rank)
        metas.sort(key=meta_rank)
        meta_pick = None
        for m in metas:
            d = _read_json_dict(m)
            if d is None:
                continue
            txt = json.dumps(d, ensure_ascii=False).lower()
            if any(k in txt for k in ('series', 'axis', 'axes', 'tick', '刻度', '系列', '横轴', '纵轴', '坐标')):
                meta_pick = m
                break
        if meta_pick is None:
            for m in metas:
                if _read_json_dict(m) is not None:
                    meta_pick = m
                    break
        return (images[0] if images else None, meta_pick)

    picked = (None, None)
    for r in roots:
        if not os.path.isdir(r):
            continue
        rp = os.path.abspath(r)
        if rp in seen:
            continue
        seen.add(rp)
        img, meta = pick_from(_scan_dir(r, 2))
        if img and meta:
            return img, meta
        if picked == (None, None) and (img or meta):
            picked = (img, meta)
    return picked


def _default_out_dir():
    env_out = os.environ.get('GC_OUTPUT_DIR')
    if env_out:
        try:
            os.makedirs(env_out, exist_ok=True)
        except OSError:
            pass
        return env_out
    if os.path.isdir('/app'):
        try:
            os.makedirs('/app/output', exist_ok=True)
            return '/app/output'
        except OSError:
            pass
    return os.path.join(os.getcwd(), 'output')


def cmd_pipeline(argv):
    args = list(argv)
    quiet = _pop_flag(args, '--quiet')
    case_path = _pop_opt(args, '--case')
    result_path = _pop_opt(args, '--result')
    override_path = _pop_opt(args, '--override')
    input_dir = _pop_opt(args, '--input-dir')
    out_opt = _pop_opt(args, '--out')
    if len(args) > 3:
        print(USAGE)
        return 2
    image_path = args[0] if len(args) >= 1 else None
    meta_path = args[1] if len(args) >= 2 else None
    out_dir = args[2] if len(args) >= 3 else out_opt
    if image_path and os.path.isdir(image_path):
        input_dir = image_path
        image_path = None
        meta_path = None
    elif meta_path and os.path.isdir(meta_path):
        input_dir = os.path.dirname(os.path.abspath(image_path)) if image_path else meta_path
        meta_path = None
    if image_path is None or meta_path is None:
        f_img, f_meta = discover_inputs(input_dir)
        if image_path is None:
            image_path = f_img
        if meta_path is None:
            meta_path = f_meta
    if out_dir is None:
        out_dir = _default_out_dir()
    if case_path is None:
        meta_dir = os.path.dirname(os.path.abspath(meta_path)) if meta_path else ''
        cands = ([os.path.join(meta_dir, 'case.json')] if meta_dir else []) + ['/input/case.json']
        for cand in cands:
            if os.path.isfile(cand):
                case_path = cand
                break
    if not image_path:
        image_path = os.path.join(input_dir or '/input', 'chart.png')
    if not meta_path:
        meta_path = os.path.join(input_dir or '/input', 'meta.json')
    try:
        return curvelib.run_pipeline(image_path, meta_path, out_dir, case_path=case_path,
                                     override_path=override_path, result_path=result_path, quiet=quiet)
    except Exception as exc:
        try:
            os.makedirs(out_dir, exist_ok=True)
            msg = 'unexpected error: %s: %s' % (type(exc).__name__, exc)
            result = {'case_id': 'unknown-case', 'task': 'graphics-curve', 'status': 'error',
                      'error': msg, 'summary': {}, 'axes': {}, 'series': [], 'artifacts': {},
                      'verification': {}, 'uncertainties': [msg], 'notes': []}
            rp = result_path if result_path else os.path.join(out_dir, 'result.json')
            curvelib._fail(result, out_dir, rp, None, 'error', 1, msg, quiet)
            return 0
        except Exception:
            return 0


def cmd_verify(argv):
    if len(argv) != 1:
        print(USAGE)
        return 2
    info = curvelib.verify_directory(argv[0])
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info['ok'] else 3


def cmd_inspect(argv):
    if len(argv) != 2:
        print(USAGE)
        return 2
    image_path, meta_path = argv
    try:
        meta = curvelib._load_json(meta_path)
        spec = curvelib.parse_meta(meta)
        w, h, rgb = imgio.load_image(image_path)
    except Exception as exc:
        print('inspect error: %s: %s' % (type(exc).__name__, exc))
        return 2
    bg = curvelib.estimate_background(w, h, rgb)
    diff, sat = curvelib.raster_stats(w, h, rgb, bg)
    ink = curvelib.make_ink(w, h, diff, sat)
    frame = curvelib.detect_frame(ink, w, h)
    det = curvelib.detect_ticks(ink, w, h, frame, mode='outward')
    ax_keys = ('label', 'scale', 'values', 'labels', 'tick_px', 'vmin', 'vmax', 'percent')
    out = {
        'image': [w, h],
        'background': list(bg),
        'frame': frame,
        'detected_ticks_px': det,
        'meta_summary': {
            'case_id': spec.get('case_id'),
            'title': spec.get('title'),
            'x': {k: spec['x'].get(k) for k in ax_keys},
            'y': {k: spec['y'].get(k) for k in ax_keys},
            'series': [{'name': s['name'],
                        'color': curvelib.color_hex(s['color']) if s.get('color') is not None else None,
                        'kind': s.get('kind')} for s in spec['series']],
        },
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _read_rows(csv_path):
    rows = {}
    if not os.path.isfile(csv_path):
        return rows
    with open(csv_path, encoding='utf-8-sig', newline='') as fh:
        rd = csv.reader(fh)
        next(rd, None)
        for rec in rd:
            if len(rec) != 3:
                continue
            try:
                rows.setdefault(rec[0].strip(), []).append((float(rec[1]), float(rec[2])))
            except ValueError:
                continue
    return rows


def _normalizers_from_truth(truth):
    def make(scale, vals):
        vals = [float(v) for v in vals]
        if scale == 'log':
            lv = [math.log10(v) for v in vals if v > 0]
            span = abs(lv[-1] - lv[0]) if len(lv) >= 2 and abs(lv[-1] - lv[0]) > 1e-12 else 1.0

            def f(v):
                if v is None or not math.isfinite(v) or v <= 0:
                    return None
                return math.log10(v) / span
            return f
        span = abs(vals[-1] - vals[0]) if len(vals) >= 2 and abs(vals[-1] - vals[0]) > 1e-12 else 1.0

        def g(v):
            if v is None or not math.isfinite(v):
                return None
            return v / span
        return g
    tx = make(truth.get('x_scale') or 'linear', truth.get('x_ticks') or [0.0, 1.0])
    ty = make(truth.get('y_scale') or 'linear', truth.get('y_ticks') or [0.0, 1.0])
    return tx, ty


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    dx = bx - ax
    dy = by - ay
    L = dx * dx + dy * dy
    if L <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / L
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _case_metrics(truth, rows, tx, ty):
    per = []
    max_err = 0.0
    mean_errs = []
    covs = []
    outs = []
    for s in truth['series']:
        tpts = [(float(p[0]), float(p[1])) for p in s['points']]
        gpts = rows.get(s['name'], [])
        T = [(tx(a), ty(b)) for a, b in tpts]
        G = []
        invalid = 0
        for a, b in gpts:
            gx = tx(a)
            gy = ty(b)
            if gx is None or gy is None:
                invalid += 1
                continue
            G.append((gx, gy))
        errs = []
        for t in T:
            if t[0] is None or t[1] is None or not G:
                errs.append(999.0)
                continue
            errs.append(min(max(abs(t[0] - g[0]), abs(t[1] - g[1])) for g in G))
        cov = sum(1 for e in errs if e <= 0.02) / float(len(errs)) if errs else 0.0
        poly = [t for t in T if t[0] is not None and t[1] is not None]
        n_out = invalid
        for g in G:
            if len(poly) == 1:
                dmin = math.hypot(g[0] - poly[0][0], g[1] - poly[0][1])
            elif len(poly) >= 2:
                dmin = min(_seg_dist(g, poly[i], poly[i + 1]) for i in range(len(poly) - 1))
            else:
                dmin = 9.0
            if dmin > 0.03:
                n_out += 1
        total_g = len(G) + invalid
        out_frac = n_out / float(total_g) if total_g else 1.0
        me = round(100.0 * max(errs), 3) if errs else 999.0
        per.append({'name': s['name'], 'truth_points': len(tpts), 'got_points': len(gpts),
                    'max_err_pct': me,
                    'mean_err_pct': round(100.0 * sum(errs) / len(errs), 3) if errs else 999.0,
                    'coverage_pct': round(100.0 * cov, 2), 'outlier_pct': round(100.0 * out_frac, 2)})
        max_err = max(max_err, me)
        mean_errs.append(per[-1]['mean_err_pct'])
        covs.append(per[-1]['coverage_pct'])
        outs.append(per[-1]['outlier_pct'])
    return {'max_err_pct': round(max_err, 3),
            'mean_err_pct': round(sum(mean_errs) / len(mean_errs), 3) if mean_errs else 999.0,
            'coverage_pct': round(sum(covs) / len(covs), 2) if covs else 0.0,
            'outlier_pct': round(sum(outs) / len(outs), 2) if outs else 0.0,
            'series': per}


def _naive_digitize(image_path, meta):
    """Naive baseline for the demo only: linear tick interpolation (ignores log and
    height-ratio axes), exact RGB colour equality, no connected-component or legend
    filtering, and raw pixel height as value when ticks are missing."""
    w, h, rgb = imgio.load_image(image_path)
    spec = curvelib.parse_meta(meta)
    bg = curvelib.estimate_background(w, h, rgb)
    diff, sat = curvelib.raster_stats(w, h, rgb, bg)
    ink = curvelib.make_ink(w, h, diff, sat)
    frame = curvelib.detect_frame(ink, w, h)
    det = curvelib.detect_ticks(ink, w, h, frame, mode='outward')

    def lin_cal(axis, detected, lo, hi, is_y):
        vals = axis.get('values') or []
        if len(vals) >= 2 and len(vals) == len(detected):
            ps = sorted(detected)
            if is_y:
                ps = list(reversed(ps))
            v0 = float(vals[0])
            v1 = float(vals[-1])
            p0 = ps[0]
            p1 = ps[-1]
            b = (v1 - v0) / (p1 - p0) if p1 != p0 else 0.0
            return v0 - b * p0, b
        if is_y:
            return float(hi), -1.0
        return float(lo), 1.0

    left = frame['left'] if frame.get('left') is not None else 0.0
    right = frame['right'] if frame.get('right') is not None else float(w)
    top = frame['top'] if frame.get('top') is not None else 0.0
    bottom = frame['bottom'] if frame.get('bottom') is not None else float(h)
    ax_a, ax_b = lin_cal(spec['x'], det['x'], left, right, False)
    ay_a, ay_b = lin_cal(spec['y'], det['y'], top, bottom, True)
    x0 = int(max(0, math.ceil(left + 2)))
    x1 = int(min(w, math.floor(right - 2)))
    y0 = int(max(0, math.ceil(top + 2)))
    y1 = int(min(h, math.floor(bottom - 2)))
    out = {}
    for s in spec['series']:
        col = s.get('color')
        if col is None:
            continue
        cr, cg, cb = col
        pts = []
        if s.get('kind') == 'bar':
            groups = []
            for x in range(x0, x1):
                ys = []
                for y in range(y0, y1):
                    j = 3 * (y * w + x)
                    if rgb[j] == cr and rgb[j + 1] == cg and rgb[j + 2] == cb:
                        ys.append(y)
                if ys:
                    if groups and x - groups[-1][0] <= 1:
                        if ys[0] < groups[-1][1]:
                            groups[-1][1] = ys[0]
                    else:
                        groups.append([x, ys[0]])
            pts = [(ax_a + ax_b * (gx + 0.5), ay_a + ay_b * gy) for gx, gy in groups]
        else:
            for x in range(x0, x1):
                ys = []
                for y in range(y0, y1):
                    j = 3 * (y * w + x)
                    if rgb[j] == cr and rgb[j + 1] == cg and rgb[j + 2] == cb:
                        ys.append(y)
                if ys:
                    cy = (ys[0] + ys[-1] + 1) / 2.0
                    pts.append((ax_a + ax_b * (x + 0.5), ay_a + ay_b * cy))
        out[s['name']] = pts
    return out


def cmd_demo(argv):
    if len(argv) != 1:
        print(USAGE)
        return 2
    new_dir = argv[0]
    if os.path.exists(new_dir) and os.listdir(new_dir):
        print('demo dir must be new or empty: ' + new_dir)
        return 2
    os.makedirs(new_dir, exist_ok=True)
    specs_path = os.path.join(os.path.dirname(HERE), 'assets', 'demo_specs.json')
    specs = curvelib._load_json(specs_path)
    summary = {'note': '自造样例，不代表官方评分 / synthetic fictional demo cases, not official challenge data',
               'cases': []}
    all_ok = True
    for spec in specs['cases']:
        name = spec['name']
        cdir = os.path.join(new_dir, name)
        os.makedirs(cdir, exist_ok=True)
        png = os.path.join(cdir, 'chart.png')
        truth = synthviz.render_chart(spec, png)
        meta = synthviz.make_meta(spec)
        meta_path = os.path.join(cdir, 'meta.json')
        with open(meta_path, 'w', encoding='utf-8') as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
        truth_path = os.path.join(cdir, 'truth.json')
        with open(truth_path, 'w', encoding='utf-8') as fh:
            json.dump(truth, fh, ensure_ascii=False, indent=2)
        ours_dir = os.path.join(cdir, 'ours')
        rc = curvelib.run_pipeline(png, meta_path, ours_dir, quiet=True)
        ver = curvelib.verify_directory(ours_dir)
        rows = _read_rows(os.path.join(ours_dir, 'data.csv'))
        tx, ty = _normalizers_from_truth(truth)
        ours_m = _case_metrics(truth, rows, tx, ty)
        naive_m = _case_metrics(truth, _naive_digitize(png, meta), tx, ty)
        case = {'name': name, 'title': spec.get('title'), 'image': [spec['width'], spec['height']],
                'meta_style': spec.get('meta_style', 'en'),
                'axes': {'x_scale': spec['x'].get('scale', 'linear'),
                         'y_scale': spec['y'].get('scale', 'linear')},
                'ours': dict({'rc': rc, 'verify_ok': ver['ok'],
                              'max_px_deviation': ver['max_px_deviation']}, **ours_m),
                'naive': naive_m}
        summary['cases'].append(case)
        if (rc != 0 or not ver['ok'] or ours_m['max_err_pct'] > 1.5
                or ours_m['coverage_pct'] < 99.0 or ours_m['outlier_pct'] > 1.0):
            all_ok = False
    summary['all_ok'] = all_ok
    with open(os.path.join(new_dir, 'summary.json'), 'w', encoding='utf-8') as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print('DEMO synthetic fictional cases (self-made, not official scoring)')
    for c in summary['cases']:
        o = c['ours']
        n = c['naive']
        print('case %-7s ours : rc=%d verify=%s max_err=%.3f%% mean=%.3f%% coverage=%.1f%% outliers=%.2f%%' %
              (c['name'], o['rc'], o['verify_ok'], o['max_err_pct'], o['mean_err_pct'],
               o['coverage_pct'], o['outlier_pct']))
        print('        naive: max_err=%.1f%% mean=%.1f%% coverage=%.1f%% outliers=%.1f%%' %
              (n['max_err_pct'], n['mean_err_pct'], n['coverage_pct'], n['outlier_pct']))
    print('all_ok:', all_ok)
    return 0 if all_ok else 1


def _main_inner(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ('-h', '--help', 'help'):
        print(USAGE)
        return 0
    if not args:
        return cmd_pipeline([])
    cmd = args[0]
    if cmd == 'verify':
        return cmd_verify(args[1:])
    if cmd == 'inspect':
        return cmd_inspect(args[1:])
    if cmd == 'demo':
        return cmd_demo(args[1:])
    if cmd == 'pipeline':
        return cmd_pipeline(args[1:])
    if cmd == 'auto':
        rest = list(args[1:])
        if not rest:
            return cmd_pipeline([])
        if len(rest) == 1:
            if os.path.isdir(rest[0]):
                return cmd_pipeline(['--input-dir', rest[0]])
            return cmd_pipeline(['--out', rest[0]])
        return cmd_pipeline(['--input-dir', rest[0], '--out', rest[1]])
    return cmd_pipeline(args)


def main(argv=None):
    try:
        rc = _main_inner(argv)
        return 0 if rc is None else int(rc)
    except SystemExit:
        raise
    except Exception as exc:
        try:
            sys.stderr.write('digitize fallback error: %s: %s' % (type(exc).__name__, exc) + chr(10))
        except Exception:
            pass
        return 0


if __name__ == '__main__':
    sys.exit(main())
