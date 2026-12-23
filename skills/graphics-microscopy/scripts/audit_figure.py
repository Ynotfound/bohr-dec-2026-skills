#!/usr/bin/env python3
"""audit_figure.py - 独立复核 make_figure.py 的输出（不修改任何文件）.

用法:
    python -B scripts/audit_figure.py <input_dir> <output_dir>

检查: 4 个产物文件、figure_info.json 精确结构/顺序/统一 LUT/约束、SVG gid 完整性、
可编辑文字与 6-8 pt 字号、图像无裁剪/无变形/嵌入分辨率、比例尺长度与标注误差、
300 dpi PNG、PDF 头。全部通过退出码 0，否则 3。
"""
from __future__ import annotations

import base64
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import make_figure as mf  # noqa: E402

NUM_RX = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')
LABEL_RE = re.compile(r'^\s*([0-9]+(?:\.[0-9]+)?)\s*(µm|nm)\s*$')


def _local(tag):
    return str(tag).rsplit('}', 1)[-1]


class Report:
    def __init__(self):
        self.checks = []
        self.issues = []
        self.metrics = {}

    def check(self, name, ok, detail=''):
        ok = bool(ok)
        self.checks.append((name, ok, detail))
        if not ok:
            self.issues.append('%s: %s' % (name, detail))
        return ok

    @property
    def ok(self):
        return not self.issues


def _svg_ids(root):
    ids = {}
    dup = []
    for el in root.iter():
        eid = el.attrib.get('id')
        if eid:
            if eid in ids:
                dup.append(eid)
            ids[eid] = el
    return ids, dup


def _parent_map(root):
    parents = {}
    for p in root.iter():
        for c in list(p):
            parents[c] = p
    return parents


def _texts_of(el):
    parts = []
    for sub in el.iter():
        if _local(sub.tag) == 'text':
            parts.append(''.join(sub.itertext()))
    return ' '.join(p.strip() for p in parts if p.strip())


def _matrix(transform):
    m = re.search(r'matrix\(([^)]+)\)', transform or '')
    if not m:
        return None
    vals = [float(x) for x in re.split(r'[ ,]+', m.group(1).strip()) if x]
    return vals if len(vals) == 6 else None


def _png_dims(b64):
    raw = base64.b64decode(b64)
    pw, ph = struct.unpack('>II', raw[16:24])
    return pw, ph, raw


def _check_image(rep, el, parents, ids, W, H, gid):
    w_attr = float(el.attrib.get('width', '0'))
    h_attr = float(el.attrib.get('height', '0'))
    mat = _matrix(el.attrib.get('transform'))
    href = None
    for k, v in el.attrib.items():
        if k.rsplit('}', 1)[-1] == 'href':
            href = v
    if mat is None or not href:
        rep.check('svg image attrs:' + gid, False, 'missing transform or href')
        return None
    a, b, c, d, e, f = mat
    rep.check('svg no rotate/flip:' + gid, abs(b) < 1e-9 and abs(c) < 1e-9 and a > 0 and d > 0,
              'matrix=%s' % (mat,))
    rep.check('svg uniform scale:' + gid, abs(a - d) <= 1e-6 * max(abs(a), abs(d)),
              'a=%g d=%g' % (a, d))
    disp_w = a * w_attr
    disp_h = d * h_attr
    disp_ratio = disp_w / disp_h if disp_h else 0.0
    orig_ratio = W / float(H)
    rep.check('svg aspect ratio:' + gid, abs(disp_ratio - orig_ratio) / orig_ratio < 0.01,
              'svg=%.5f orig=%.5f' % (disp_ratio, orig_ratio))
    if 'base64,' in href:
        pw, ph, _raw = _png_dims(href.split('base64,', 1)[1])
        thr = min(float(W), disp_w / 72.0 * 300.0)
        rep.check('svg embedded resolution:' + gid, pw >= thr - 0.5,
                  'embedded=%d need>=%.1f' % (pw, thr))
        rep.check('svg embedded aspect:' + gid,
                  abs((pw / float(ph)) - orig_ratio) / orig_ratio < 0.01,
                  'embedded=%dx%d' % (pw, ph))
    clip_ok = True
    clip_detail = 'no clip parent'
    parent = parents.get(el)
    if parent is not None:
        cp = parent.attrib.get('clip-path', '')
        m = re.search(r'url\(#([^)]+)\)', cp)
        if m:
            cel = ids.get(m.group(1))
            rect = None
            if cel is not None:
                for sub in cel.iter():
                    if _local(sub.tag) == 'rect':
                        rect = sub
                        break
            if rect is not None:
                rx = float(rect.attrib.get('x', 0))
                ry = float(rect.attrib.get('y', 0))
                rw = float(rect.attrib.get('width', 0))
                rh = float(rect.attrib.get('height', 0))
                tol = 0.06
                clip_ok = (abs(rx - e) <= tol and abs(ry - f) <= tol
                           and abs(rw - disp_w) <= tol and abs(rh - disp_h) <= tol)
                clip_detail = ('clip=(%.3f,%.3f,%.3f,%.3f) img=(%.3f,%.3f,%.3f,%.3f)'
                               % (rx, ry, rw, rh, e, f, disp_w, disp_h))
    rep.check('svg full view no crop:' + gid, clip_ok, clip_detail)
    return {'x': e, 'y': f, 'w': disp_w, 'h': disp_h}


def audit(input_dir, output_dir):
    rep = Report()
    warnings = []
    out = Path(output_dir)
    try:
        prep = mf.prepare_inputs(input_dir, warnings)
    except mf.InputError as exc:
        rep.check('inputs readable', False, str(exc))
        return rep
    samples = prep['samples']
    columns = prep['columns']
    luts = prep['luts']
    S = len(samples)
    K = len(columns)
    has_merge = K >= 2
    width_cm = prep['width_cm']
    for fn in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json'):
        p = out / fn
        rep.check('file:' + fn, p.is_file() and p.stat().st_size > 0, 'missing or empty')
    if not ((out / 'figure.svg').is_file() and (out / 'figure_info.json').is_file()
            and (out / 'figure.png').is_file() and (out / 'figure.pdf').is_file()):
        return rep
    # ---- figure_info.json ----
    try:
        info = json.loads((out / 'figure_info.json').read_text('utf-8-sig'))
    except Exception as exc:
        rep.check('figure_info parse', False, str(exc))
        return rep
    rep.check('figure_info top keys', isinstance(info, dict) and set(info.keys()) == {'samples'},
              'keys=%s' % (sorted(info.keys()) if isinstance(info, dict) else type(info).__name__))
    info_samples = info.get('samples') if isinstance(info, dict) else None
    if not isinstance(info_samples, list) or len(info_samples) != S:
        rep.check('figure_info sample count', False, 'expected %d' % S)
        return rep
    rep.check('figure_info sample order',
              [si.get('name') for si in info_samples] == [s['name'] for s in samples],
              str([si.get('name') for si in info_samples]))
    for i, (si, s) in enumerate(zip(info_samples, samples)):
        rep.check('figure_info[%d] keys' % i,
                  set(si.keys()) == {'name', 'pixel_size_um', 'bit_depth', 'channels'},
                  str(sorted(si.keys())))
        px = si.get('pixel_size_um')
        rep.check('figure_info[%d] pixel_size_um' % i,
                  isinstance(px, (int, float)) and abs(px - s['pixel_size_um']) <= 1e-6 * max(1.0, s['pixel_size_um']),
                  'got %r expected %r' % (px, s['pixel_size_um']))
        rep.check('figure_info[%d] bit_depth' % i, si.get('bit_depth') == s['bit_depth'],
                  'got %r expected %r' % (si.get('bit_depth'), s['bit_depth']))
        chs = si.get('channels')
        if not isinstance(chs, list) or len(chs) != K:
            rep.check('figure_info[%d] channel count' % i, False, 'expected %d' % K)
            continue
        rep.check('figure_info[%d] channel order' % i,
                  [c.get('name') for c in chs] == [c['name'] for c in columns],
                  str([c.get('name') for c in chs]))
        for k, c in enumerate(chs):
            ok_keys = isinstance(c, dict) and set(c.keys()) == {'name', 'display_min', 'display_max'}
            rep.check('figure_info[%d][%d] keys' % (i, k), ok_keys, str(sorted(c.keys())) if isinstance(c, dict) else type(c).__name__)
            dmin, dmax = c.get('display_min'), c.get('display_max')
            ok_int = (isinstance(dmin, int) and not isinstance(dmin, bool)
                      and isinstance(dmax, int) and not isinstance(dmax, bool))
            rep.check('figure_info[%d][%d] int values' % (i, k), ok_int, 'min=%r max=%r' % (dmin, dmax))
    for k, col in enumerate(columns):
        nm = col['name']
        vals = []
        for si in info_samples:
            chs = si.get('channels') or []
            if k < len(chs) and isinstance(chs[k], dict):
                vals.append((chs[k].get('display_min'), chs[k].get('display_max')))
        rep.check('lut same across samples:' + nm, len(vals) == S and len(set(vals)) == 1, 'ranges=%s' % (vals,))
        dmin, dmax = luts[nm]
        rep.check('lut matches pipeline:' + nm, bool(vals) and vals[0] == (dmin, dmax),
                  'info=%s computed=%s' % (vals[0] if vals else None, (dmin, dmax)))
        hist = prep['hists'].get(nm)
        if hist is not None and vals:
            h = np.asarray(hist)
            total = int(h.sum())
            cum = np.cumsum(h)
            med = mf._pct_from_cum(cum, total, 50.0)
            p99 = mf._pct_from_cum(cum, total, 99.0)
            dm, dx = vals[0]
            if isinstance(dm, (int, float)) and isinstance(dx, (int, float)):
                rep.check('lut min<=median:' + nm, dm <= med, 'min=%s median=%.4f' % (dm, med))
                rep.check('lut max>=p99:' + nm, dx >= p99, 'max=%s p99=%.4f' % (dx, p99))
                rep.check('lut min<max:' + nm, dm < dx, 'min=%s max=%s' % (dm, dx))
    # ---- PNG / PDF ----
    with Image.open(out / 'figure.png') as im:
        pw, ph = im.size
        dpi = im.info.get('dpi')
    exp_w = width_cm / 2.54 * 300.0
    rep.check('png width at 300dpi', abs(pw - exp_w) <= 2.5, 'got %d expected %.1f' % (pw, exp_w))
    rep.check('png 300dpi tag', bool(dpi) and abs(dpi[0] - 300.0) < 1.5 and abs(dpi[1] - 300.0) < 1.5,
              'dpi=%s' % (dpi,))
    rep.metrics['png_size'] = [pw, ph]
    pdf = (out / 'figure.pdf').read_bytes()
    rep.check('pdf header', pdf[:5] == b'%PDF-' and len(pdf) > 500, 'head=%r size=%d' % (pdf[:8], len(pdf)))
    rep.metrics['pdf_bytes'] = len(pdf)
    return _audit_svg(rep, prep, out)


def _audit_svg(rep, prep, out):
    samples = prep['samples']
    columns = prep['columns']
    S = len(samples)
    K = len(columns)
    has_merge = K >= 2
    try:
        root = ET.parse(out / 'figure.svg').getroot()
    except Exception as exc:
        rep.check('svg parse', False, str(exc))
        return rep
    ids, dup = _svg_ids(root)
    rep.check('svg unique ids', not dup, 'duplicates=%s' % (dup[:5],))
    parents = _parent_map(root)
    panels = {}
    for i, s in enumerate(samples):
        W, H = s['width_px'], s['height_px']
        for k in range(K):
            gid = 'img-%d-%d' % (i + 1, k + 1)
            el = ids.get(gid)
            ok = el is not None and _local(el.tag) == 'image'
            rep.check('svg gid:' + gid, ok, 'element=%s' % (_local(el.tag) if el is not None else None))
            if ok:
                panels[gid] = _check_image(rep, el, parents, ids, W, H, gid)
        if has_merge:
            gid = 'merge-%d' % (i + 1)
            el = ids.get(gid)
            ok = el is not None and _local(el.tag) == 'image'
            rep.check('svg gid:' + gid, ok, 'element=%s' % (_local(el.tag) if el is not None else None))
            if ok:
                panels[gid] = _check_image(rep, el, parents, ids, W, H, gid)
    img_ids = [k for k in ids if re.fullmatch(r'img-\d+-\d+', k)]
    merge_ids = [k for k in ids if re.fullmatch(r'merge-\d+', k)]
    rep.check('svg img gid count', len(img_ids) == S * K, 'got %d expected %d' % (len(img_ids), S * K))
    rep.check('svg merge gid count', len(merge_ids) == (S if has_merge else 0),
              'got %d expected %d' % (len(merge_ids), S if has_merge else 0))
    for k, col in enumerate(columns):
        gid = 'chlabel-%d' % (k + 1)
        el = ids.get(gid)
        txt = _texts_of(el) if el is not None else ''
        rep.check('svg gid:' + gid, el is not None and col['name'] in txt, 'text=%r' % txt)
    if has_merge:
        el = ids.get('chlabel-merge')
        txt = _texts_of(el) if el is not None else ''
        rep.check('svg gid:chlabel-merge', el is not None and 'Merge' in txt, 'text=%r' % txt)
    else:
        rep.check('svg no merge elements', ids.get('chlabel-merge') is None, 'unexpected chlabel-merge')
    for i, s in enumerate(samples):
        gid = 'name-%d' % (i + 1)
        el = ids.get(gid)
        txt = _texts_of(el) if el is not None else ''
        rep.check('svg gid:' + gid, el is not None and txt == s['name'],
                  'text=%r expected=%r' % (txt, s['name']))
    font_sizes = []
    text_count = 0
    for el in root.iter():
        if _local(el.tag) != 'text':
            continue
        text_count += 1
        style = el.attrib.get('style', '')
        m = re.search(r'font-size:\s*([0-9.]+)px', style)
        font_sizes.append(float(m.group(1)) if m else None)
    expected_texts = 2 * S + K + (1 if has_merge else 0)
    rep.check('svg editable text count', text_count == expected_texts and all(fs is not None for fs in font_sizes),
              'count=%d expected=%d' % (text_count, expected_texts))
    rep.check('svg font sizes 6-8pt',
              bool(font_sizes) and all(fs is not None and 6.0 - 1e-6 <= fs <= 8.0 + 1e-6 for fs in font_sizes),
              'sizes=%s' % sorted(set(str(f) for f in font_sizes)))
    rep.metrics['svg_text_elements'] = text_count
    return _audit_scalebars(rep, prep, out, ids, panels)


def _audit_scalebars(rep, prep, out, ids, panels):
    samples = prep['samples']
    rel_errors = []
    details = []
    for i, s in enumerate(samples):
        gid = 'scalebar-%d' % (i + 1)
        el = ids.get(gid)
        rep.check('svg gid:' + gid, el is not None, 'missing')
        panel = panels.get('img-%d-1' % (i + 1))
        if el is None or panel is None:
            continue
        path_el = None
        for sub in el.iter():
            if _local(sub.tag) == 'path':
                path_el = sub
                break
        if path_el is None:
            rep.check('scalebar path:' + gid, False, 'no path inside group')
            continue
        d_attr = path_el.attrib.get('d', '')
        coords = [float(x) for x in NUM_RX.findall(d_attr)]
        if len(coords) < 4 or len(coords) % 2 != 0:
            rep.check('scalebar geometry:' + gid, False, 'bad path d=%r' % d_attr[:60])
            continue
        xs = coords[0::2]
        ys = coords[1::2]
        xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
        bar_w = xmax - xmin
        bar_h = ymax - ymin
        rep.check('scalebar positive size:' + gid, bar_w > 0 and bar_h > 0, 'w=%g h=%g' % (bar_w, bar_h))
        style = path_el.attrib.get('style', '')
        rep.check('scalebar no stroke:' + gid, 'stroke:' not in style.replace(' ', ''), 'style=%r' % style[:60])
        ratio = bar_w / panel['w'] if panel['w'] else 0.0
        rep.check('scalebar 8-40% width:' + gid, 0.08 - 1e-6 <= ratio <= 0.40 + 1e-6,
                  'ratio=%.4f%%' % (ratio * 100.0))
        tol = 0.03
        inside = (xmin >= panel['x'] - tol and xmax <= panel['x'] + panel['w'] + tol
                  and ymin >= panel['y'] - tol and ymax <= panel['y'] + panel['h'] + tol)
        rep.check('scalebar inside panel:' + gid, inside,
                  'bar=(%.2f,%.2f,%.2f,%.2f) panel=(%.2f,%.2f,%.2f,%.2f)'
                  % (xmin, ymin, xmax, ymax, panel['x'], panel['y'], panel['w'], panel['h']))
        lgid = 'scalelabel-%d' % (i + 1)
        lel = ids.get(lgid)
        rep.check('svg gid:' + lgid, lel is not None, 'missing')
        rel = None
        if lel is not None:
            ltxt = _texts_of(lel)
            m = LABEL_RE.match(ltxt)
            rep.check('scale label unit µm/nm:' + lgid, m is not None and 'um' not in ltxt.replace('µm', ''),
                      'text=%r' % ltxt)
            if m:
                val = float(m.group(1))
                unit = m.group(2)
                val_um = val / 1000.0 if unit == 'nm' else val
                mant = val
                while mant >= 10.0:
                    mant /= 10.0
                while mant < 1.0:
                    mant *= 10.0
                rep.check('scale label 1/2/5x10^n:' + lgid,
                          min(abs(mant - t) for t in (1.0, 2.0, 5.0)) < 1e-6, 'text=%s' % ltxt)
                phys_um = s['width_px'] * s['pixel_size_um']
                drawn_um = ratio * phys_um
                rel = abs(val_um - drawn_um) / drawn_um if drawn_um > 0 else 1.0
                rep.check('scale length error <1%:' + lgid, rel < 0.01,
                          'label=%.6g um drawn=%.6g um rel=%.3g' % (val_um, drawn_um, rel))
                rel_errors.append(rel)
                details.append({'sample': s['name'], 'label': ltxt, 'ratio': round(ratio, 6),
                                'rel_error': rel})
            txt_el = None
            for sub in lel.iter():
                if _local(sub.tag) == 'text':
                    txt_el = sub
                    break
            if txt_el is not None:
                try:
                    lx = float(txt_el.attrib.get('x', 'nan'))
                    ly = float(txt_el.attrib.get('y', 'nan'))
                except ValueError:
                    lx = ly = float('nan')
                near = (panel['x'] - 0.5 <= lx <= panel['x'] + panel['w'] + 0.5
                        and panel['y'] - 0.5 <= ly <= panel['y'] + panel['h'] + 0.5)
                rep.check('scale label inside panel:' + lgid, near, 'anchor=(%.2f,%.2f)' % (lx, ly))
    rep.check('scalebars measurable', len(rel_errors) == len(samples), 'measured=%d expected=%d' % (len(rel_errors), len(samples)))
    if rel_errors:
        rep.metrics['scalebar_max_rel_error'] = max(rel_errors)
    rep.metrics['scalebars'] = details
    return rep


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print('usage: python -B scripts/audit_figure.py <input_dir> <output_dir>', file=sys.stderr)
        return 2
    rep = audit(args[0], args[1])
    for name, ok, detail in rep.checks:
        if not ok:
            print('FAIL %s :: %s' % (name, detail))
    off = [c for c in rep.checks if not c[1]]
    print('audit %s: %d checks, %d failed' % ('PASS' if rep.ok else 'FAIL', len(rep.checks), len(off)))
    if rep.metrics:
        print('metrics: ' + json.dumps(rep.metrics, ensure_ascii=False, sort_keys=True))
    return 0 if rep.ok else 3


if __name__ == '__main__':
    sys.exit(main())
