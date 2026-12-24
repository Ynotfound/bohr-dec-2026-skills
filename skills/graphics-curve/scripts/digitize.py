#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Digitize a 2D line / vertical bar chart image back into editable data + SVG.

Usage:
    python3 -B digitize.py <image> <meta.json> <output_dir>
    python3 -B digitize.py [--input-dir DIR] [--out DIR] [--case FILE] [--result FILE] [--quiet]
    python3 -B digitize.py verify <output_dir>

With no positional arguments the script looks for one chart image + meta.json
in /input, ./input, the current directory (and --input-dir / GC_INPUT_DIR), then
writes data.csv, figure.svg and result.json into /app/output when /app exists,
otherwise ./output (or --out / GC_OUTPUT_DIR).

The pipeline never raises out of main(): on any failure it still writes the
three artifacts (with status "error" and an explanatory SVG) and exits 0.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import curve_core  # noqa: E402

IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.webp', '.gif', '.tif', '.tiff')
META_KEYS = ('series', 'axes', 'axis', 'chart', 'charttype', 'chart_type', 'xticks', 'yticks', 'xlabel', 'ylabel')

USAGE = """usage: digitize.py <image> <meta.json> <output_dir>
       digitize.py [--input-dir DIR] [--out DIR] [--case FILE] [--result FILE] [--quiet]
       digitize.py [--image FILE] [--meta FILE] [--out DIR]
       digitize.py verify <output_dir>

options:
  --input-dir DIR   directory (or file) holding the chart image and meta.json
  --out DIR         output directory (default: /app/output if /app exists, else ./output)
  -o DIR            alias of --out
  --image FILE      explicit chart image (same as first positional argument)
  --meta FILE       explicit meta.json (same as second positional argument)
  --case FILE       case.json / task json that supplies case_id and contract
  --result FILE     explicit path for result.json (default: <out>/result.json)
  --quiet           suppress the human readable summary on stdout
  -h, --help        show this help

With no arguments the script searches /input, /app/input, /app/work, /data/input,
/workspace, ./input, ./data and the current directory for one chart image plus a
meta.json (meta.json may name its image), then writes data.csv, figure.svg and
result.json into --out, GC_OUTPUT_DIR, /app/output (when /app exists) or ./output.
"""


def _is_image(path):
    return path.lower().endswith(IMAGE_EXTS)


def _is_json(path):
    return path.lower().endswith('.json')


def _read_json(path):
    with open(path, 'r', encoding='utf-8-sig') as fh:
        return json.load(fh)


def _looks_like_meta(path):
    try:
        if os.path.getsize(path) > 2 * 1024 * 1024:
            return False
        data = _read_json(path)
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    keys = set()
    stack = [data]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                keys.add(str(k).lower().replace('_', '').replace('-', '').replace(' ', ''))
                if isinstance(v, (dict, list)) and len(stack) < 64:
                    stack.append(v)
        elif isinstance(cur, list):
            for v in cur[:8]:
                if isinstance(v, (dict, list)):
                    stack.append(v)
    return any(k in keys for k in META_KEYS)


def _pick_meta(dirpath, files):
    jsons = [f for f in files if _is_json(f) and f.lower() != 'case.json' and f.lower() != 'task.json']
    if not jsons:
        return None
    for name in ('meta.json', 'meta.JSON'):
        if name in jsons:
            return os.path.join(dirpath, name)
    pref = sorted([f for f in jsons if 'meta' in f.lower()])
    for name in pref:
        return os.path.join(dirpath, name)
    for name in sorted(jsons):
        full = os.path.join(dirpath, name)
        if _looks_like_meta(full):
            return full
    return None


def _meta_image_hint(meta_path):
    """Image file names declared inside meta.json (e.g. {"image": "chart.png"})."""
    try:
        data = _read_json(meta_path)
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    cands = []
    stack = [data]
    seen = 0
    while stack and seen < 40:
        cur = stack.pop(0)
        seen += 1
        if not isinstance(cur, dict):
            continue
        for k, v in cur.items():
            nk = str(k).lower().replace('_', '').replace('-', '').replace(' ', '')
            if nk in ('image', 'imagefile', 'imagepath', 'imagename', 'imagefilename', 'chartimage',
                      'inputimage', 'chart', 'img') and isinstance(v, str) and v.strip():
                cands.append(v.strip())
            elif isinstance(v, dict) and seen < 40:
                stack.append(v)
    return cands


def _pick_image(dirpath, files, meta_path=None):
    imgs = sorted([f for f in files if _is_image(f)])
    if not imgs:
        return None
    if meta_path:
        for hint in _meta_image_hint(meta_path):
            rel = hint.replace('\\', '/').rstrip('/')
            base = os.path.basename(rel)
            for f in imgs:
                if f == base or f.lower() == base.lower():
                    return os.path.join(dirpath, f)
            cand = os.path.join(dirpath, rel)
            if os.path.isfile(cand) and _is_image(cand):
                return os.path.abspath(cand)
    for pref in ('chart', 'figure', 'plot', 'curve', 'graph', 'input', 'image', 'img',
                 'case', 'sample', 'data', 'test', 'chart'):
        for f in imgs:
            if f.lower().startswith(pref):
                return os.path.join(dirpath, f)
    return os.path.join(dirpath, imgs[0])


def _scan_dir(dirpath, depth, out_dir, skip_dirs, budget=None):
    if budget is None:
        budget = [400]
    try:
        names = sorted(os.listdir(dirpath))
    except OSError:
        return None
    files = [n for n in names if os.path.isfile(os.path.join(dirpath, n))]
    meta = _pick_meta(dirpath, files)
    img = _pick_image(dirpath, files, meta_path=meta)
    if img and meta:
        return img, meta
    if depth <= 0:
        return None
    for n in names:
        if budget[0] <= 0:
            return None
        sub = os.path.join(dirpath, n)
        low = n.lower()
        if low.startswith('.') or low in ('__pycache__', 'node_modules', 'venv', 'env', 'site-packages'):
            continue
        if not os.path.isdir(sub):
            continue
        ap = os.path.abspath(sub)
        if out_dir and ap == os.path.abspath(out_dir):
            continue
        if ap in skip_dirs:
            continue
        budget[0] -= 1
        found = _scan_dir(sub, depth - 1, out_dir, skip_dirs, budget)
        if found:
            return found
    return None


def discover(input_hint, out_dir):
    """Locate (image, meta) without explicit positional arguments."""
    env_in = os.environ.get('GC_INPUT_DIR')
    env_out = os.environ.get('GC_OUTPUT_DIR')
    cwd = os.getcwd()
    candidates = []
    for c in (input_hint, env_in, '/input', '/app/input', '/app/work/input', '/app/work', '/app/data',
              '/data/input', '/data', '/workspace/input', '/workspace', '/mnt/data', '/tmp/input'):
        if c:
            candidates.append(c)
    candidates.append(os.path.join(cwd, 'input'))
    candidates.append(os.path.join(cwd, 'data'))
    candidates.append(cwd)
    # an explicit hint may be an image or meta file itself
    for c in candidates[:2]:
        if c and os.path.isfile(c):
            d = os.path.dirname(os.path.abspath(c))
            try:
                files = os.listdir(d)
            except OSError:
                files = []
            if _is_image(c):
                meta = _pick_meta(d, files)
                if meta:
                    return c, meta
            elif _is_json(c):
                img = _pick_image(d, files, meta_path=c)
                if img:
                    return img, c
    seen = set()
    skip = set()
    if out_dir:
        skip.add(os.path.abspath(out_dir))
    if env_out:
        skip.add(os.path.abspath(env_out))
    skip.add(os.path.abspath(os.path.join(HERE, '..')))
    for c in candidates:
        if not c:
            continue
        ap = os.path.abspath(c)
        if ap in seen or not os.path.isdir(ap):
            continue
        seen.add(ap)
        found = _scan_dir(ap, 2, out_dir, skip)
        if found:
            return found
    return None, None


def default_out_dir(explicit):
    if explicit:
        return explicit
    env_out = os.environ.get('GC_OUTPUT_DIR')
    if env_out:
        return env_out
    if os.path.isdir('/app'):
        return '/app/output'
    return os.path.join(os.getcwd(), 'output')


def parse_args(argv):
    opts = {'image': None, 'meta': None, 'out': None, 'in_dir': None, 'case': None,
            'result': None, 'quiet': False, 'verify': None, 'help': False}
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        low = a.lower()
        if a in ('-h', '--help'):
            opts['help'] = True
        elif a == '--quiet':
            opts['quiet'] = True
        elif low in ('--image', '--img', '--input-image', '--chart'):
            i += 1
            if i < len(argv):
                opts['image'] = argv[i]
        elif low.startswith('--image=') or low.startswith('--img=') or low.startswith('--chart='):
            opts['image'] = a.split('=', 1)[1]
        elif low in ('--meta', '--meta-file', '--metafile'):
            i += 1
            if i < len(argv):
                opts['meta'] = argv[i]
        elif low.startswith('--meta=') or low.startswith('--meta-file=') or low.startswith('--metafile='):
            opts['meta'] = a.split('=', 1)[1]
        elif low in ('--out', '-o', '--output', '--out-dir', '--outdir'):
            i += 1
            if i < len(argv):
                opts['out'] = argv[i]
        elif low.startswith('--out=') or low.startswith('--output='):
            opts['out'] = a.split('=', 1)[1]
        elif low in ('--input-dir', '--input', '--indir', '--in'):
            i += 1
            if i < len(argv):
                opts['in_dir'] = argv[i]
        elif low.startswith('--input-dir=') or low.startswith('--input='):
            opts['in_dir'] = a.split('=', 1)[1]
        elif low == '--case':
            i += 1
            if i < len(argv):
                opts['case'] = argv[i]
        elif low.startswith('--case='):
            opts['case'] = a.split('=', 1)[1]
        elif low == '--result':
            i += 1
            if i < len(argv):
                opts['result'] = argv[i]
        elif low.startswith('--result='):
            opts['result'] = a.split('=', 1)[1]
        elif a == 'verify':
            if i + 1 < len(argv):
                opts['verify'] = argv[i + 1]
            else:
                opts['verify'] = '.'
            i += 1
        else:
            pos.append(a)
        i += 1
    if opts['verify'] is None and pos:
        if opts['image'] and opts['meta'] and len(pos) == 1:
            opts['out'] = pos[0]
        elif len(pos) == 1 and os.path.isdir(pos[0]) and not _is_image(pos[0]) and not _is_json(pos[0]):
            opts['in_dir'] = pos[0]
        elif len(pos) == 1 and not os.path.exists(pos[0]) and not _is_image(pos[0]) and not _is_json(pos[0]) \
                and '.' not in os.path.basename(pos[0].rstrip('/\\')):
            opts['out'] = pos[0]
        else:
            first = pos[0]
            if len(pos) >= 2:
                if _is_image(first) and _is_json(pos[1]):
                    opts['image'], opts['meta'] = first, pos[1]
                elif _is_json(first) and _is_image(pos[1]):
                    opts['meta'], opts['image'] = first, pos[1]
                elif os.path.isdir(first):
                    opts['in_dir'] = first
                    opts['out'] = pos[1]
                elif os.path.isdir(pos[1]) and opts['image'] is None:
                    opts['image'], opts['out'] = first, pos[1]
                elif os.path.isdir(pos[1]) and opts['meta'] is None:
                    opts['meta'], opts['out'] = first, pos[1]
                else:
                    opts['image'], opts['meta'] = first, pos[1]
            else:
                if _is_image(first):
                    opts['image'] = first
                elif _is_json(first):
                    opts['meta'] = first
                elif os.path.isdir(first):
                    opts['in_dir'] = first
                else:
                    opts['image'] = first
            if len(pos) >= 3:
                opts['out'] = pos[2]
    return opts


def _find_case(d):
    for name in ('case.json', 'task.json', 'request.json'):
        cand = os.path.join(d, name)
        if not os.path.isfile(cand):
            continue
        if name == 'case.json':
            return cand
        try:
            data = _read_json(cand)
        except Exception:
            continue
        if isinstance(data, dict):
            keys = {str(k).lower().replace('_', '').replace('-', '') for k in data}
            if keys & {'caseid', 'contractrequiredfields', 'requiredfields', 'requiredoutputfields',
                       'outputcontract', 'required'}:
                return cand
    return None


def _resolve(opts, out_dir):
    image, meta = opts['image'], opts['meta']
    if image and not os.path.isabs(image):
        image = os.path.abspath(image)
    if meta and not os.path.isabs(meta):
        meta = os.path.abspath(meta)
    case_path = opts['case']
    result_path = opts['result']
    if image and meta:
        if not case_path:
            case_path = _find_case(os.path.dirname(meta)) or _find_case(os.path.dirname(image))
        return image, meta, case_path, result_path
    # partial / no positional args -> discovery, keeping explicit hints
    hint = opts['in_dir']
    if hint and os.path.isfile(hint):
        if _is_image(hint) and not image:
            image = os.path.abspath(hint)
        elif _is_json(hint) and not meta:
            meta = os.path.abspath(hint)
    if image and not meta:
        d = os.path.dirname(image)
        try:
            m = _pick_meta(d, os.listdir(d))
        except OSError:
            m = None
        if m:
            meta = m
    if meta and not image:
        d = os.path.dirname(meta)
        try:
            files = os.listdir(d)
        except OSError:
            files = []
        im = _pick_image(d, files, meta_path=meta)
        if im:
            image = im
    if not (image and meta):
        d_img, d_meta = discover(hint, out_dir)
        if not image:
            image = d_img
        if not meta:
            meta = d_meta
    if image and not meta:
        d = os.path.dirname(image)
        try:
            m = _pick_meta(d, os.listdir(d))
        except OSError:
            m = None
        if m:
            meta = m
    if image and not case_path:
        case_path = _find_case(os.path.dirname(meta or image)) or _find_case(os.path.dirname(image))
    return image, meta, case_path, result_path


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    opts = parse_args(argv)
    if opts['help']:
        sys.stdout.write(USAGE)
        return 0
    out_dir = os.path.abspath(default_out_dir(opts['out']))
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass
    if opts['verify'] is not None:
        vdir = opts['verify']
        report = curve_core.verify_directory(vdir)
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        return 0 if report.get('ok') else 3
    image = meta = None
    try:
        image, meta, case_path, result_path = _resolve(opts, out_dir)
        if not image or not meta:
            msg = 'No chart image + meta.json found. Pass: digitize.py <image> <meta.json> <out_dir>'
            curve_core.write_error_artifacts(out_dir, msg)
            sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
            return 0
        if not os.path.isfile(image):
            msg = 'Image file not found: ' + str(image)
            curve_core.write_error_artifacts(out_dir, msg)
            sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
            return 0
        if not os.path.isfile(meta):
            msg = 'Meta file not found: ' + str(meta)
            curve_core.write_error_artifacts(out_dir, msg)
            sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
            return 0
        return curve_core.run_pipeline(image, meta, out_dir, case_path=case_path,
                                       result_path=result_path, quiet=bool(opts['quiet']))
    except Exception as exc:  # never fail the caller: always leave the 3 artifacts
        msg = 'Unhandled pipeline exception: %s: %s' % (type(exc).__name__, exc)
        try:
            curve_core.write_error_artifacts(out_dir, msg)
        except Exception:
            pass
        sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
        return 0


if __name__ == '__main__':
    sys.exit(main())
