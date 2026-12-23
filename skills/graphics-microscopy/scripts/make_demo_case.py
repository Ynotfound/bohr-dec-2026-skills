#!/usr/bin/env python3
"""make_demo_case.py - 生成虚构合成样例并可选运行自测对照报告.

用法:
    python -B scripts/make_demo_case.py <input_dir>
    python -B scripts/make_demo_case.py --report <work_dir>

样例完全由 assets/demo_case.json 描述并用固定随机种子合成，属于虚构材料，
不代表任何官方测试案例或评分。--report 会生成输入、运行 make_figure.py、
运行 audit_figure.py，并打印"朴素做法 vs 本方法"的对照数字。
"""
from __future__ import annotations

import base64
import io
import json
import math
import sys
import xml.sax.saxutils as sx
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import make_figure as mf  # noqa: E402
import audit_figure as af  # noqa: E402


def synthetic_image(rs, h, w, spec, amp, bit_depth):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    base = 160.0 + 60.0 * rs.rand()
    img = np.full((h, w), base, dtype=np.float32)
    for _ in range(int(spec.get('blobs', 4))):
        cx = rs.uniform(0.12, 0.88) * w
        cy = rs.uniform(0.12, 0.88) * h
        sx = rs.uniform(0.06, 0.15) * w
        sy = rs.uniform(0.06, 0.15) * h
        a = float(spec['intensity']) * rs.uniform(0.35, 1.0) * amp
        img += a * np.exp(-(((xx - cx) ** 2) / (2.0 * sx * sx) + ((yy - cy) ** 2) / (2.0 * sy * sy)))
    img += rs.normal(0.0, float(spec.get('noise', 50)), size=(h, w)).astype(np.float32)
    hi = float((1 << int(bit_depth)) - 1)
    return np.clip(np.rint(img), 0.0, hi).astype(np.uint16)


def ome_xml(sample, channel_list, w, h):
    unit = str(sample['pixel_size_unit'])
    unit_xml = sx.escape(unit.replace('µ', '&#181;'))
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06" Creator="graphics-microscopy-demo">',
        '  <Image ID="Image:0" Name="%s">' % sx.escape(str(sample['name'])),
        ('    <Pixels ID="Pixels:0" DimensionOrder="XYCZT" Type="uint16" SizeX="%d" SizeY="%d" '
         'SizeC="%d" SizeZ="1" SizeT="1" PhysicalSizeX="%s" PhysicalSizeXUnit="%s" SignificantBits="%d">'
         % (w, h, len(channel_list), sample['pixel_size_value'], unit_xml, int(sample['bit_depth']))),
    ]
    for idx, ch in enumerate(channel_list):
        parts.append('      <Channel ID="Channel:0:%d" Name="%s" EmissionWavelength="%s" SamplesPerPixel="1"/>'
                     % (idx, sx.escape(str(ch['name'])), ch['wavelength']))
    for idx in range(len(channel_list)):
        parts.append('      <TiffData IFD="%d" FirstC="%d" PlaneCount="1"/>' % (idx, idx))
    parts += ['    </Pixels>', '  </Image>', '</OME>']
    return chr(10).join(parts)


def sidecar_meta(sample, channel_list):
    if sample.get('json_style') == 'mixed-case':
        return {
            'physicalSizeX': sample['pixel_size_value'],
            'PHYSICALSIZEXUNIT': sample['pixel_size_unit'],
            'significantBits': int(sample['bit_depth']),
            'channels': [{'name': ch['name'], 'emissionWavelength': ch['wavelength']} for ch in channel_list],
        }
    return {
        'PhysicalSizeX': sample['pixel_size_value'],
        'PhysicalSizeXUnit': sample['pixel_size_unit'],
        'SignificantBits': int(sample['bit_depth']),
        'Channels': [{'Name': ch['name'], 'EmissionWavelength': ch['wavelength']} for ch in channel_list],
    }


def sidecar_path_for(tiff_path):
    low = tiff_path.name.lower()
    for suf in ('.ome.tiff', '.ome.tif', '.tiff', '.tif'):
        if low.endswith(suf):
            return tiff_path.with_name(tiff_path.name[:-len(suf)] + '.json')
    return tiff_path.with_name(tiff_path.name + '.json')


def build_demo_input(out_dir, spec_path=None):
    spec_path = Path(spec_path) if spec_path else ROOT / 'assets' / 'demo_case.json'
    spec = json.loads(spec_path.read_text('utf-8-sig'))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ch_by_name = {c['name']: c for c in spec['channels']}
    w, h = [int(v) for v in spec['image_size']]
    for sample in spec['samples']:
        rs = np.random.RandomState(int(sample['seed']))
        pages = []
        channel_list = []
        for name in sample['page_order']:
            cs = ch_by_name[name]
            arr = synthetic_image(rs, h, w, cs, float(sample.get('amplitude_factor', 1.0)),
                                  int(sample['bit_depth']))
            pages.append(Image.fromarray(arr))
            channel_list.append({'name': name, 'wavelength': cs['wavelength']})
        target = out / sample['file']
        if sample['metadata'] == 'ome-tiff':
            xml = ome_xml(sample, channel_list, w, h)
            pages[0].save(target, save_all=True, append_images=pages[1:], tiffinfo={270: xml})
        else:
            pages[0].save(target, save_all=True, append_images=pages[1:])
            side = sidecar_path_for(target)
            side.write_text(json.dumps(sidecar_meta(sample, channel_list), ensure_ascii=False, indent=2) + chr(10),
                            encoding='utf8', newline=chr(10))
    figure = {
        'width_cm': spec['width_cm'],
        'case_id': spec.get('case_id'),
        'samples': [{'name': s['name'], 'file': s['file']} for s in spec['samples']],
    }
    (out / 'figure.json').write_text(json.dumps(figure, ensure_ascii=False, indent=2) + chr(10),
                                     encoding='utf8', newline=chr(10))
    return spec, out


def _svg_embedded(svg_path):
    import xml.etree.ElementTree as ET
    root = ET.parse(svg_path).getroot()
    out = {}
    for el in root.iter():
        tag = str(el.tag).rsplit('}', 1)[-1]
        if tag != 'image':
            continue
        eid = el.attrib.get('id')
        href = None
        for k, v in el.attrib.items():
            if k.rsplit('}', 1)[-1] == 'href':
                href = v
        if eid and href and 'base64,' in href:
            raw = base64.b64decode(href.split('base64,', 1)[1])
            im = Image.open(io.BytesIO(raw))
            out[eid] = np.asarray(im)
    return out


def mapping_errors(prep, out):
    emb = _svg_embedded(Path(out) / 'figure.svg')
    cols = prep['columns']
    luts = prep['luts']
    max_gray = 0.0
    max_merge = 0.0
    checked_gray = 0
    checked_merge = 0
    for i, s in enumerate(prep['samples']):
        with Image.open(s['path']) as im:
            n = int(getattr(im, 'n_frames', 1) or 1)
            norms = []
            for k, col in enumerate(cols):
                arr = mf.read_page_array(im, prep['sample_pages'][i].get(col['name']), n,
                                         s['width_px'], s['height_px'])
                dmin, dmax = luts[col['name']]
                norm = mf.normalize_array(arr, dmin, dmax)
                norms.append(norm)
                png = emb.get('img-%d-%d' % (i + 1, k + 1))
                if png is not None:
                    got = png[..., 0].astype(np.float32) / 255.0
                    max_gray = max(max_gray, float(np.abs(got - norm).max()))
                    checked_gray += 1
            if len(cols) >= 2:
                rgb = np.zeros((s['height_px'], s['width_px'], 3), dtype=np.float32)
                for k, col in enumerate(cols):
                    color = mf.wave_color(col['wavelength'])
                    for ci in range(3):
                        if color[ci]:
                            rgb[..., ci] += norms[k]
                np.clip(rgb, 0.0, 1.0, out=rgb)
                png = emb.get('merge-%d' % (i + 1))
                if png is not None:
                    got = png[..., :3].astype(np.float32) / 255.0
                    max_merge = max(max_merge, float(np.abs(got - rgb).max()))
                    checked_merge += 1
    return {
        'gray_max_abs_diff_8bit': round(max_gray * 255.0, 3),
        'gray_panels_checked': checked_gray,
        'merge_max_abs_diff_8bit': round(max_merge * 255.0, 3),
        'merge_panels_checked': checked_merge,
    }


def naive_report(spec, prep, out, audit_rep):
    samples = prep['samples']
    columns = prep['columns']
    pages = prep['sample_pages']
    S = len(samples)
    K = len(columns)
    res = {}
    wrong = 0
    total = S * K
    detail = {}
    for i, s in enumerate(samples):
        stored = [ch['name'] for ch in s['channels']]
        canon = [c['name'] for c in columns]
        w = sum(1 for k in range(K) if k >= len(stored) or stored[k] != canon[k])
        wrong += w
        detail[s['name']] = '%d/%d' % (w, K)
    res['naive_mapping_wrong_cells'] = wrong
    res['mapping_total_cells'] = total
    res['mapping_detail'] = detail
    per_luts = []
    for i, s in enumerate(samples):
        row = {}
        with Image.open(s['path']) as im:
            n = int(getattr(im, 'n_frames', 1) or 1)
            for col in columns:
                pg = pages[i].get(col['name'])
                hist = mf.new_hist()
                if pg is not None and 0 <= pg < n:
                    im.seek(pg)
                    hist = mf.hist_add(hist, np.asarray(im))
                row[col['name']] = mf.compute_lut(hist, s['bit_depth'])[:2]
        per_luts.append(row)
    diff = []
    max_span_rel = 0.0
    for col in columns:
        nm = col['name']
        vals = [per_luts[i][nm] for i in range(S)]
        if len(set(vals)) > 1:
            rel = 0.0
            for a in range(S):
                for b in range(a + 1, S):
                    sa = max(1, vals[a][1] - vals[a][0])
                    sb = max(1, vals[b][1] - vals[b][0])
                    rel = max(rel, abs(sa - sb) / float(max(sa, sb)))
            diff.append({'channel': nm,
                         'per_sample': {samples[i]['name']: list(vals[i]) for i in range(S)},
                         'span_rel_diff': round(rel, 4)})
            max_span_rel = max(max_span_rel, rel)
    res['naive_lut_differing_channels'] = len(diff)
    res['naive_lut_details'] = diff
    res['naive_lut_max_span_rel_diff'] = round(max_span_rel, 4)
    naive_clip = {}
    for i, s in enumerate(samples):
        tot = 0
        over = 0
        with Image.open(s['path']) as im:
            n = int(getattr(im, 'n_frames', 1) or 1)
            for col in columns:
                pg = pages[i].get(col['name'])
                if pg is not None and 0 <= pg < n:
                    im.seek(pg)
                    a = np.asarray(im).ravel()
                    tot += int(a.size)
                    over += int((a > 255).sum())
        naive_clip[s['name']] = round(over / float(max(1, tot)), 4)
    res['naive_clip_fraction_0_255'] = naive_clip
    skill_clip = {}
    for col in columns:
        nm = col['name']
        h = np.asarray(prep['hists'][nm])
        total_n = int(h.sum())
        dmin, dmax = prep['luts'][nm]
        below = int(h[:min(dmin, h.size)].sum())
        above = int(h[min(dmax + 1, h.size):].sum())
        skill_clip[nm] = round((below + above) / float(max(1, total_n)), 4)
    res['skill_clip_fraction_shared_lut'] = skill_clip
    naive_sb = {}
    for s in samples:
        drawn_25 = 0.25 * s['width_px'] * s['pixel_size_um']
        err_fixed = abs(20.0 - drawn_25) / drawn_25
        drawn_10px = 10.0 * s['pixel_size_um']
        err_px = abs(10.0 - drawn_10px) / drawn_10px
        naive_sb[s['name']] = {
            'naive_fixed20um_at_25pct_rel_err': round(err_fixed, 4),
            'naive_10px_as_10um_rel_err': round(err_px, 4),
        }
    res['naive_scalebar'] = naive_sb
    if audit_rep is not None and 'scalebars' in audit_rep.metrics:
        res['skill_scalebar'] = audit_rep.metrics['scalebars']
        res['skill_scalebar_max_rel_err'] = audit_rep.metrics.get('scalebar_max_rel_error')
    return res


def run_report(work_dir):
    work = Path(work_dir)
    inp = work / 'input'
    outp = work / 'output'
    spec, inp = build_demo_input(inp)
    result = mf.build_figure(inp, outp)
    rep = af.audit(inp, outp)
    prep = mf.prepare_inputs(inp, [])
    mapping = mapping_errors(prep, outp)
    naive = naive_report(spec, prep, outp, rep)
    summary = {
        'fictional_demo': True,
        'audit_ok': rep.ok,
        'audit_checks': len(rep.checks),
        'audit_failed': len(rep.issues),
        'audit_issues': rep.issues,
        'audit_metrics': rep.metrics,
        'mapping_check': mapping,
        'naive_vs_skill': naive,
        'warnings': result.get('warnings', []),
        'files_bytes': {k: (outp / k).stat().st_size
                        for k in ('figure.svg', 'figure.pdf', 'figure.png', 'figure_info.json', 'result.json')},
    }
    return summary


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 1 and args[0] not in ('-h', '--help'):
        spec, out = build_demo_input(args[0])
        print('generated fictional demo input at', out)
        return 0
    if len(args) == 2 and args[0] == '--report':
        summary = run_report(args[1])
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if summary['audit_ok'] else 3
    print('usage: python -B scripts/make_demo_case.py <input_dir> | --report <work_dir>', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
