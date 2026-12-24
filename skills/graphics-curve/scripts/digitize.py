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
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import curve_core  # noqa: E402

IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.webp', '.gif', '.tif', '.tiff')
META_KEYS = ('series', 'axes', 'axis', 'chart', 'charttype', 'chart_type', 'xticks', 'yticks', 'xlabel', 'ylabel', 'xaxis', 'yaxis', 'xscale', 'yscale', 'ticks')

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
    with open(path, 'rb') as fh:
        raw = fh.read()
    last = None
    for enc in ('utf-8-sig', 'utf-16', 'latin-1'):
        try:
            return json.loads(raw.decode(enc))
        except Exception as exc:
            last = exc
    raise last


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
                if isinstance(v, (dict, list)) and len(stack) < 128:
                    stack.append(v)
        elif isinstance(cur, list):
            for v in cur[:16]:
                if isinstance(v, (dict, list)):
                    stack.append(v)
    return any(k in keys for k in META_KEYS)


def _pick_meta(dirpath, files):
    jsons = [f for f in files if _is_json(f)]
    if not jsons:
        return None
    for name in ('meta.json', 'META.JSON', 'Meta.json'):
        if name in jsons:
            return os.path.join(dirpath, name)
    pref = sorted([f for f in jsons if 'meta' in f.lower() and f.lower() not in ('case.json', 'task.json')])
    if pref:
        return os.path.join(dirpath, pref[0])
    for name in sorted(jsons):
        if name.lower() in ('case.json', 'task.json', 'request.json'):
            continue
        full = os.path.join(dirpath, name)
        if _looks_like_meta(full):
            return full
    for name in ('case.json', 'task.json', 'request.json'):
        for f in jsons:
            if f.lower() == name and _looks_like_meta(os.path.join(dirpath, f)):
                return os.path.join(dirpath, f)
    for name in ('case.json', 'task.json', 'request.json'):
        for f in jsons:
            if f.lower() == name:
                return os.path.join(dirpath, f)
    for name in sorted(jsons):
        full = os.path.join(dirpath, name)
        if _looks_like_meta(full):
            return full
    return None


def _scan_image_sources(data):
    paths = []
    b64 = []
    if not isinstance(data, (dict, list)):
        return paths, b64
    path_keys = ('image', 'imagefile', 'imagepath', 'imagename', 'imagefilename', 'chartimage',
                 'inputimage', 'chart', 'img', 'imgfile', 'imgpath', 'imageurl', 'chartfile',
                 'figurefile', 'picture', 'picturepath', 'src', 'sourceimage', 'imagesrc')
    b64_keys = ('imagebase64', 'imageb64', 'imagedata', 'imagecontent', 'imgbase64', 'pngbase64',
                'jpegbase64', 'jpgbase64', 'chartbase64', 'base64', 'b64', 'imageuri', 'dataurl',
                'imagedataurl', 'imageembed', 'imagebits')
    stack = [(data, 0)]
    seen = 0
    while stack and seen < 160:
        cur, depth = stack.pop(0)
        seen += 1
        if isinstance(cur, list):
            if depth <= 3:
                for it in cur[:8]:
                    if isinstance(it, (dict, list)):
                        stack.append((it, depth + 1))
            continue
        if not isinstance(cur, dict) or depth > 4:
            continue
        for k, v in cur.items():
            nk = str(k).lower().replace('_', '').replace('-', '').replace(' ', '')
            if isinstance(v, str):
                sv = v.strip()
                if not sv:
                    continue
                if sv.startswith('data:image'):
                    b64.append(sv)
                elif nk in b64_keys and len(sv) > 80 and ' ' not in sv[:80]:
                    b64.append(sv)
                elif nk in path_keys and len(sv) <= 400 and ('.' in sv or '/' in sv or chr(92) in sv):
                    paths.append(sv)
            elif isinstance(v, (dict, list)):
                stack.append((v, depth + 1))
    return paths, b64


def _meta_image_hint(meta_path):
    try:
        data = _read_json(meta_path)
    except Exception:
        return []
    return _scan_image_sources(data)[0]


def _decode_b64_image(text, temp_dirs):
    import base64
    try:
        txt = str(text).strip()
        if txt.startswith('data:'):
            txt = txt.split(',', 1)[1]
        txt = ''.join(txt.split())
        txt = txt.replace('-', '+').replace('_', '/')
        pad = len(txt) % 4
        if pad:
            txt += '=' * (4 - pad)
        raw = base64.b64decode(txt)
    except Exception:
        return None
    if len(raw) < 32:
        return None
    if raw[:8] == bytes([137, 80, 78, 71, 13, 10, 26, 10]):
        ext = '.png'
    elif raw[:3] == bytes([255, 216, 255]):
        ext = '.jpg'
    elif raw[:2] == bytes([66, 77]):
        ext = '.bmp'
    else:
        ext = '.png'
    try:
        d = tempfile.mkdtemp(prefix='gc_img_')
        path = os.path.join(d, 'embedded' + ext)
        with open(path, 'wb') as fh:
            fh.write(raw)
        temp_dirs.append(d)
        return path
    except Exception:
        return None


def _embedded_image_from_json(paths, temp_dirs):
    for jp in paths:
        if not jp or not os.path.isfile(jp):
            continue
        try:
            data = _read_json(jp)
        except Exception:
            continue
        hint_paths, b64s = _scan_image_sources(data)
        for item in b64s:
            out = _decode_b64_image(item, temp_dirs)
            if out:
                return out
        for h in hint_paths:
            cand = h if os.path.isabs(h) else os.path.join(os.path.dirname(os.path.abspath(jp)), h)
            if os.path.isfile(cand) and _is_image(cand):
                return os.path.abspath(cand)
    return None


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


def _scan_dir(dirpath, depth, out_dir, skip_dirs, budget=None, images=None, metas=None):
    if budget is None:
        budget = [400]
    try:
        names = sorted(os.listdir(dirpath))
    except OSError:
        return None
    files = [n for n in names if os.path.isfile(os.path.join(dirpath, n))]
    meta = _pick_meta(dirpath, files)
    img = _pick_image(dirpath, files, meta_path=meta)
    if images is not None and img:
        if not any(os.path.abspath(x[0]) == os.path.abspath(img) for x in images):
            images.append((img, meta))
    if metas is not None and meta:
        if not any(os.path.abspath(x) == os.path.abspath(meta) for x in metas):
            metas.append(meta)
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
        found = _scan_dir(sub, depth - 1, out_dir, skip_dirs, budget, images, metas)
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
    images = []
    metas = []
    for c in candidates:
        if not c:
            continue
        ap = os.path.abspath(c)
        if ap in seen or not os.path.isdir(ap):
            continue
        seen.add(ap)
        found = _scan_dir(ap, 3, out_dir, skip, images=images, metas=metas)
        if found:
            return found
    if images:
        return images[0]
    if metas:
        return None, metas[0]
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


def _resolve(opts, out_dir, temp_dirs=None):
    if temp_dirs is None:
        temp_dirs = []
    image, meta = opts['image'], opts['meta']
    if image and not os.path.isabs(image):
        image = os.path.abspath(image)
    if meta and not os.path.isabs(meta):
        meta = os.path.abspath(meta)
    case_path = opts['case']
    result_path = opts['result']
    if meta and not os.path.isfile(meta):
        sib = os.path.join(os.path.dirname(meta), 'case.json')
        if os.path.isfile(sib):
            meta = sib
    if image and not os.path.isfile(image):
        d_img, d_meta = discover(opts.get('in_dir'), out_dir)
        if d_img and os.path.isfile(d_img):
            image = d_img
            if not meta and d_meta:
                meta = d_meta
    if meta and not os.path.isfile(meta):
        cand = os.path.join(os.path.dirname(meta), 'case.json')
        if os.path.isfile(cand):
            meta = cand
        else:
            d_img2, d_meta2 = discover(opts.get('in_dir'), out_dir)
            if d_meta2 and os.path.isfile(d_meta2):
                meta = d_meta2
            if (not image or not os.path.isfile(image)) and d_img2 and os.path.isfile(d_img2):
                image = d_img2
    if image and meta:
        if not case_path:
            case_path = _find_case(os.path.dirname(meta)) or _find_case(os.path.dirname(image))
            if not case_path:
                parent = os.path.dirname(os.path.dirname(meta))
                case_path = _find_case(parent)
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
    if not image:
        srcs = []
        for jp in (meta, case_path, opts.get('case')):
            if jp and os.path.isfile(jp) and jp not in srcs:
                srcs.append(jp)
        for d in (opts.get('in_dir'), os.environ.get('GC_INPUT_DIR'), '/input', '/app/input'):
            if d and os.path.isdir(d):
                for nm in ('case.json', 'task.json', 'request.json', 'meta.json'):
                    jp = os.path.join(d, nm)
                    if os.path.isfile(jp) and jp not in srcs:
                        srcs.append(jp)
        if srcs:
            image = _embedded_image_from_json(srcs, temp_dirs)
    if image and not case_path:
        case_path = _find_case(os.path.dirname(image))
        if not case_path and meta:
            case_path = _find_case(os.path.dirname(meta))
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
    case_path = opts.get('case')
    temp_dirs = []
    try:
        image, meta, case_path, result_path = _resolve(opts, out_dir, temp_dirs)
        if not image:
            msg = 'No chart image found. Pass: digitize.py <image> <meta.json> <out_dir>'
            curve_core.write_error_artifacts(out_dir, msg, case_path=case_path, meta_path=meta)
            sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
            return 0
        if not os.path.isfile(image):
            msg = 'Image file not found: ' + str(image)
            curve_core.write_error_artifacts(out_dir, msg, case_path=case_path, meta_path=meta)
            sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
            return 0
        if meta is not None and not os.path.isfile(meta):
            msg = 'Meta file not found: ' + str(meta)
            curve_core.write_error_artifacts(out_dir, msg, case_path=case_path, meta_path=None)
            sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
            return 0
        return curve_core.run_pipeline(image, meta, out_dir, case_path=case_path,
                                       result_path=result_path, quiet=bool(opts['quiet']))
    except Exception as exc:  # never fail the caller: always leave the 3 artifacts
        msg = 'Unhandled pipeline exception: %s: %s' % (type(exc).__name__, exc)
        try:
            curve_core.write_error_artifacts(out_dir, msg, case_path=case_path, meta_path=meta)
        except Exception:
            pass
        sys.stdout.write('DIGITIZE ERROR: ' + msg + '\n')
        return 0
    finally:
        for d in temp_dirs:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
