#!/usr/bin/env python3
"""make_figure.py - 多通道荧光显微组图与比例尺 (graphics-microscopy).

调用方式:
    python -X utf8 make_figure.py <输入目录> <输出目录>

输入目录需含 figure.json 及 16 位灰度多页 TIFF (OME-XML 或同名 JSON 元数据)。
输出目录写入 figure.svg / figure.pdf / figure.png (300 dpi) / figure_info.json,
并附带一份 result.json 摘要。依赖 numpy、Pillow、matplotlib (不需 tifffile /
scikit-image)。确定性输出: 固定排序、固定 SVG hashsalt、关闭时间戳元数据。
详见 references/rules.md 与 references/contract.md。
"""
from __future__ import annotations

import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

DEFAULT_WIDTH_CM = 17.1
DEFAULT_BITS = 16
DEFAULT_UNIT = 'µm'
MICRO_SIGNS = ('\u00b5', '\u03bc')  # MICRO SIGN / GREEK SMALL LETTER MU
PALETTE_BLUE = (0.0, 0.0, 1.0)
PALETTE_GREEN = (0.0, 1.0, 0.0)
PALETTE_MAGENTA = (1.0, 0.0, 1.0)
PALETTE_WHITE = (1.0, 1.0, 1.0)
FONT_PT = 7.0
SVG_HASHSALT = 'graphics-microscopy'
NUM_RE = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


class InputError(Exception):
    """输入材料问题；main() 以退出码 2 输出可读诊断。"""


def _local(tag):
    return str(tag).rsplit('}', 1)[-1]


def _attr(el, key):
    v = el.attrib.get(key)
    if v is not None:
        return v
    low = key.lower()
    for k, val in el.attrib.items():
        if str(k).lower() == low:
            return val
    return None


def parse_float(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v if math.isfinite(v) else None
    m = NUM_RE.search(str(value))
    if not m:
        return None
    try:
        v = float(m.group(0))
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _ci_get(mapping, key):
    if not isinstance(mapping, dict):
        return None
    if key in mapping:
        return mapping[key]
    low = key.lower()
    for k, v in mapping.items():
        if str(k).lower() == low:
            return v
    return None


def unit_to_um(unit):
    raw = '' if unit is None else str(unit).strip()
    norm = raw
    for mu in MICRO_SIGNS:
        norm = norm.replace(mu, 'µ')
    low = norm.lower().strip()
    if low == 'nm':
        return 0.001, 'nm', None
    if low in ('µm', 'um', 'micron', 'microns', 'micrometer', 'micrometers',
               'micrometre', 'micrometres'):
        return 1.0, 'µm', None
    if low == 'mm':
        return 1000.0, 'mm', None
    if low in ('', 'none'):
        return 1.0, 'µm', None
    return 1.0, 'µm', '无法识别的像素尺寸单位 %r，按 µm 处理' % raw


def dir_index(directory):
    directory = Path(directory)
    out = {}
    try:
        entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return out
    for p in entries:
        if p.is_file():
            out.setdefault(p.name.lower(), p)
    return out


def resolve_sample_path(input_dir, dir_idx, ref):
    ref = str(ref).strip().replace(chr(92), '/')
    tried = [ref]
    direct = Path(input_dir) / ref
    if direct.is_file():
        return direct
    low = ref.lower()
    if low in dir_idx:
        return dir_idx[low]
    base_low = Path(ref).name.lower()
    if base_low in dir_idx:
        return dir_idx[base_low]
    for ext in ('.ome.tif', '.ome.tiff', '.tif', '.tiff'):
        cand = low + ext
        tried.append(cand)
        if cand in dir_idx:
            return dir_idx[cand]
    stem = Path(ref).name.lower()
    for suf in ('.ome.tiff', '.ome.tif', '.tiff', '.tif'):
        if stem.endswith(suf):
            root = stem[:-len(suf)]
            for ext in ('.ome.tif', '.ome.tiff', '.tif', '.tiff'):
                c = root + ext
                tried.append(c)
                if c in dir_idx:
                    return dir_idx[c]
            break
    raise InputError('找不到样品图像文件 %r（已尝试: %s）' % (ref, ', '.join(tried)))


def find_sidecar_json(dir_idx, tiff_path):
    low = tiff_path.name.lower()
    bases = []
    b = low
    for _ in range(3):
        removed = False
        for suf in ('.ome.tiff', '.ome.tif', '.tiff', '.tif', '.ome'):
            if b.endswith(suf):
                b = b[:-len(suf)]
                bases.append(b)
                removed = True
                break
        if not removed:
            break
    cands = []
    seen = set()
    for base in bases:
        c = base + '.json'
        if c not in seen:
            seen.add(c)
            cands.append(c)
    c = low + '.json'
    if c not in seen:
        seen.add(c)
        cands.append(c)
    for c in cands:
        if c in dir_idx:
            return dir_idx[c], cands
    return None, cands


def read_ome_description(tiff_path):
    with Image.open(tiff_path) as im:
        n = int(getattr(im, 'n_frames', 1) or 1)
        for page in range(max(1, min(n, 2))):
            try:
                im.seek(page)
            except Exception:
                pass
            desc = None
            tag_v2 = getattr(im, 'tag_v2', None)
            if tag_v2 is not None:
                try:
                    desc = tag_v2.get(270)
                except Exception:
                    desc = None
            if desc is None:
                desc = im.info.get('description') or im.info.get('Description')
            if desc:
                if isinstance(desc, bytes):
                    try:
                        return desc.decode('utf-8')
                    except UnicodeDecodeError:
                        return desc.decode('latin-1', errors='replace')
                return str(desc)
    return None


def parse_ome_xml(xml_text, n_frames, warnings):
    try:
        root = ET.fromstring(xml_text.encode('utf-8', 'replace'))
    except ET.ParseError as exc:
        raise InputError('OME-XML 语法错误: %s' % exc)
    pixels = None
    for el in root.iter():
        if _local(el.tag) == 'Pixels':
            pixels = el
            if _attr(el, 'PhysicalSizeX') not in (None, ''):
                break
    if pixels is None:
        raise InputError('OME-XML 中找不到 Pixels 元素')
    psx = parse_float(_attr(pixels, 'PhysicalSizeX'))
    if psx is None or psx <= 0:
        raise InputError('OME-XML 的 Pixels 缺少有效的 PhysicalSizeX')
    unit_raw = _attr(pixels, 'PhysicalSizeXUnit')
    unit_in = DEFAULT_UNIT if unit_raw in (None, '') else unit_raw
    factor, _unit_name, uwarn = unit_to_um(unit_in)
    if uwarn:
        warnings.append('OME-XML: ' + uwarn)
    pixel_size_um = psx * factor
    bits_raw = _attr(pixels, 'SignificantBits')
    bits = DEFAULT_BITS
    if bits_raw not in (None, ''):
        b = parse_float(bits_raw)
        if b is not None and b >= 1:
            bits = int(round(b))
        else:
            warnings.append('OME-XML: SignificantBits=%r 无效，按 16 位处理' % (bits_raw,))
    ch_els = [el for el in list(pixels) if _local(el.tag) == 'Channel']
    if not ch_els:
        ch_els = [el for el in pixels.iter() if _local(el.tag) == 'Channel']
    if not ch_els:
        raise InputError('OME-XML 的 Pixels 中没有任何 Channel 元素')
    channels = []
    for idx, el in enumerate(ch_els):
        nm = _attr(el, 'Name')
        if nm is None or str(nm).strip() == '':
            nm = _attr(el, 'ID') or ('Channel %d' % (idx + 1))
            warnings.append('OME-XML: 第 %d 个 Channel 缺少 Name，使用 %r' % (idx + 1, nm))
        wl = parse_float(_attr(el, 'EmissionWavelength'))
        if wl is None:
            wl = parse_float(_attr(el, 'ExcitationWavelength'))
            if wl is not None:
                warnings.append('OME-XML: 通道 %s 缺少 EmissionWavelength，暂用 ExcitationWavelength=%g' % (nm, wl))
        channels.append({'name': str(nm).strip(), 'wavelength': wl, 'page': None})
    n_ch = len(channels)
    page_to_ch = [None] * max(n_frames, n_ch, 1)
    td_els = [el for el in list(pixels) if _local(el.tag) == 'TiffData']
    if td_els:
        for td in td_els:
            ifd_v = parse_float(_attr(td, 'IFD'))
            ifd = int(ifd_v) if ifd_v is not None else 0
            fc_v = parse_float(_attr(td, 'FirstC'))
            firstc = int(fc_v) if fc_v is not None else 0
            pc_raw = _attr(td, 'PlaneCount')
            if pc_raw in (None, ''):
                count = 1
            else:
                pc_v = parse_float(pc_raw)
                count = int(pc_v) if pc_v is not None and pc_v >= 1 else 1
            if (len(td_els) == 1 and pc_raw in (None, '') and ifd == 0
                    and firstc == 0 and n_frames == n_ch):
                count = n_ch
            for j in range(count):
                p = ifd + j
                c = firstc + j
                if 0 <= p < len(page_to_ch) and 0 <= c < n_ch:
                    page_to_ch[p] = c
    for p in range(n_frames):
        if page_to_ch[p] is None and p < n_ch:
            page_to_ch[p] = p
    ch_to_page = {}
    for p in range(n_frames):
        c = page_to_ch[p]
        if c is not None and c not in ch_to_page:
            ch_to_page[c] = p
    for idx, ch in enumerate(channels):
        ch['page'] = ch_to_page.get(idx)
        if ch['page'] is None and idx < n_frames:
            ch['page'] = idx
    return {'pixel_size_um': pixel_size_um, 'bit_depth': bits, 'channels': channels}


def parse_sidecar_json(obj, n_frames, warnings):
    if not isinstance(obj, dict):
        raise InputError('元数据 JSON 顶层必须是对象')
    psx = parse_float(_ci_get(obj, 'PhysicalSizeX'))
    if psx is None or psx <= 0:
        raise InputError('元数据 JSON 缺少有效的 PhysicalSizeX（键名大小写不敏感）')
    unit_raw = _ci_get(obj, 'PhysicalSizeXUnit')
    unit_in = DEFAULT_UNIT if unit_raw in (None, '') else unit_raw
    factor, _unit_name, uwarn = unit_to_um(unit_in)
    if uwarn:
        warnings.append('元数据 JSON: ' + uwarn)
    pixel_size_um = psx * factor
    bits_raw = _ci_get(obj, 'SignificantBits')
    bits = DEFAULT_BITS
    if bits_raw not in (None, ''):
        b = parse_float(bits_raw)
        if b is not None and b >= 1:
            bits = int(round(b))
        else:
            warnings.append('元数据 JSON: SignificantBits=%r 无效，按 16 位处理' % (bits_raw,))
    ch_raw = _ci_get(obj, 'Channels')
    if not isinstance(ch_raw, list) or not ch_raw:
        raise InputError('元数据 JSON 缺少非空的 Channels 列表（键名大小写不敏感）')
    channels = []
    for idx, item in enumerate(ch_raw):
        if isinstance(item, dict):
            nm = _ci_get(item, 'Name')
            wl = parse_float(_ci_get(item, 'EmissionWavelength'))
            if wl is None:
                wl = parse_float(_ci_get(item, 'ExcitationWavelength'))
        elif isinstance(item, str):
            nm = item
            wl = None
        else:
            raise InputError('元数据 JSON 的 Channels[%d] 必须是对象或字符串' % idx)
        if nm is None or str(nm).strip() == '':
            nm = 'Channel %d' % (idx + 1)
            warnings.append('元数据 JSON: Channels[%d] 缺少 Name，使用 %r' % (idx, nm))
        channels.append({'name': str(nm).strip(), 'wavelength': wl,
                         'page': idx if idx < n_frames else None})
    if len(ch_raw) < n_frames:
        warnings.append('元数据 JSON 只列出 %d 个通道，少于 TIFF 页数 %d；多余页忽略' % (len(ch_raw), n_frames))
    return {'pixel_size_um': pixel_size_um, 'bit_depth': bits, 'channels': channels}


def load_sample(input_dir, dir_idx, name, file_ref, warnings):
    path = resolve_sample_path(input_dir, dir_idx, file_ref)
    desc = read_ome_description(path)
    with Image.open(path) as im:
        n_frames = int(getattr(im, 'n_frames', 1) or 1)
        im.seek(0)
        width, height = im.size
        for pg in range(1, n_frames):
            im.seek(pg)
            if im.size != (width, height):
                raise InputError('TIFF 各页尺寸不一致: %s 第 %d 页 %s，第 0 页 %s'
                                 % (path.name, pg, im.size, (width, height)))
    meta = None
    if desc and '<ome' in desc.lower():
        try:
            meta = parse_ome_xml(desc, n_frames, warnings)
            meta['source'] = 'ome-xml'
        except InputError as exc:
            side, tried = find_sidecar_json(dir_idx, path)
            if side is None:
                raise InputError('样品 %s 的 OME-XML 解析失败 (%s)，且没有同名 JSON 元数据（尝试: %s）'
                                 % (path.name, exc, ', '.join(tried)))
            warnings.append('样品 %s 的 OME-XML 解析失败 (%s)，改用同名 JSON 元数据' % (path.name, exc))
    if meta is None:
        side, tried = find_sidecar_json(dir_idx, path)
        if side is None:
            raise InputError('样品 %s 既没有可用的 OME-XML (tag 270)，也没有同名 JSON 元数据（尝试: %s）'
                             % (path.name, ', '.join(tried)))
        try:
            obj = json.loads(side.read_text('utf-8-sig'))
        except json.JSONDecodeError as exc:
            raise InputError('元数据 JSON 解析失败 %s: %s' % (side.name, exc))
        try:
            meta = parse_sidecar_json(obj, n_frames, warnings)
        except InputError as exc:
            raise InputError('元数据 JSON 无效 %s: %s' % (side.name, exc))
        meta['source'] = 'json-sidecar'
    channels = meta['channels']
    if not channels:
        raise InputError('样品 %s 的元数据中没有任何通道' % path.name)
    used_pages = [c['page'] for c in channels if c.get('page') is not None]
    if used_pages and max(used_pages) >= n_frames:
        warnings.append('样品 %s 的 TIFF 页数 (%d) 少于元数据通道数 (%d)' % (path.name, n_frames, len(channels)))
    for ch in channels:
        pg = ch.get('page')
        if pg is not None and not (0 <= pg < n_frames):
            warnings.append('样品 %s 通道 %s 指向不存在的页 %s，按缺失处理' % (path.name, ch['name'], pg))
            ch['page'] = None
    px_um = round(float(meta['pixel_size_um']), 9)
    if px_um <= 0:
        raise InputError('样品 %s 的物理像素尺寸必须为正数' % path.name)
    if not (0.065 - 1e-9 <= px_um <= 0.5 + 1e-9):
        warnings.append('样品 %s 的物理像素尺寸 %.6g µm 超出常见范围 0.065–0.5 µm，仍按给定值计算'
                        % (path.name, px_um))
    bits = int(meta['bit_depth'])
    if bits < 1 or bits > 32:
        warnings.append('样品 %s 的位深 %s 异常，按 16 位处理' % (path.name, bits))
        bits = DEFAULT_BITS
    return {'name': name, 'file': str(file_ref), 'path': path,
            'width_px': int(width), 'height_px': int(height), 'n_frames': n_frames,
            'pixel_size_um': px_um, 'bit_depth': bits,
            'channels': channels, 'source': meta['source']}


def build_columns(samples, warnings):
    order = []
    info = {}
    for s in samples:
        for ch in s['channels']:
            nm = ch['name']
            if nm not in info:
                info[nm] = {'name': nm, 'wavelength': ch['wavelength'], 'first': len(order)}
                order.append(nm)
            else:
                prev = info[nm]['wavelength']
                cur = ch['wavelength']
                if prev is None and cur is not None:
                    info[nm]['wavelength'] = cur
                elif prev is not None and cur is not None and abs(prev - cur) > 1e-6:
                    warnings.append('通道 %s 在不同样品中发射波长不一致 (%g vs %g nm)，按首次出现的值排序'
                                    % (nm, prev, cur))
    cols = []
    for nm in order:
        it = info[nm]
        if it['wavelength'] is None:
            warnings.append('通道 %s 缺少 EmissionWavelength，排在带波长的通道之后' % nm)
        cols.append({'name': nm, 'wavelength': it['wavelength'], 'first': it['first']})

    def key(c):
        if c['wavelength'] is None:
            return (1, 0.0, c['first'])
        return (0, float(c['wavelength']), c['first'])
    cols.sort(key=key)
    return [{'name': c['name'], 'wavelength': c['wavelength']} for c in cols]


def new_hist():
    return np.zeros(65536, dtype=np.int64)


def hist_add(hist, arr):
    a = np.asarray(arr)
    if a.size == 0:
        return hist
    flat = a.ravel()
    if flat.dtype.kind == 'f':
        flat = np.rint(flat)
    mn = int(flat.min())
    if mn < 0:
        flat = np.clip(flat, 0, None)
    mx = int(flat.max())
    need = mx + 1
    if need > hist.size:
        hist = np.concatenate([hist, np.zeros(need - hist.size, dtype=np.int64)])
    if flat.dtype.kind in 'iu' and mx < 2 ** 31:
        vals = flat.astype(np.int32, copy=False)
    else:
        vals = flat.astype(np.int64)
    counts = np.bincount(vals, minlength=hist.size)
    if counts.size > hist.size:
        hist = np.concatenate([hist, np.zeros(counts.size - hist.size, dtype=np.int64)])
    hist += counts[:hist.size]
    return hist


def _pct_from_cum(cum, total, q):
    if total <= 0:
        return 0.0
    q = min(100.0, max(0.0, float(q)))
    idx = (total - 1) * q / 100.0
    lo = int(math.floor(idx))
    hi = min(lo + 1, total - 1)
    frac = idx - lo
    k0 = int(np.searchsorted(cum, lo, side='right'))
    k1 = int(np.searchsorted(cum, hi, side='right'))
    return float(k0 + frac * (k1 - k0))


def hist_percentile(hist, q):
    h = np.asarray(hist, dtype=np.int64)
    total = int(h.sum())
    if total <= 0:
        return 0.0
    return _pct_from_cum(np.cumsum(h), total, q)


def compute_lut(hist, max_bits):
    h = np.asarray(hist, dtype=np.int64)
    total = int(h.sum())
    if total <= 0:
        return 0, 1, {'median': 0.0, 'p1': 0.0, 'p99': 0.0, 'p995': 0.0, 'observed_max': 0}
    cum = np.cumsum(h)
    med = _pct_from_cum(cum, total, 50.0)
    p1 = _pct_from_cum(cum, total, 1.0)
    p99 = _pct_from_cum(cum, total, 99.0)
    p995 = _pct_from_cum(cum, total, 99.5)
    observed_max = int(np.searchsorted(cum, total - 1, side='right'))
    bits = int(max_bits) if int(max_bits) >= 1 else DEFAULT_BITS
    upper = max((1 << bits) - 1, observed_max)
    dmin = max(0, int(math.floor(p1)))
    dmax = int(math.ceil(p995)) + 1
    if dmax > upper:
        dmax = upper
    if dmax <= dmin:
        dmax = min(upper, dmin + 1)
    if dmax <= dmin:
        dmin = max(0, dmax - 1)
    if dmin > med:
        dmin = max(0, int(math.floor(med)))
    if dmax < p99:
        dmax = min(upper, int(math.ceil(p99)))
    stats = {'median': round(med, 4), 'p1': round(p1, 4), 'p99': round(p99, 4),
             'p995': round(p995, 4), 'observed_max': observed_max}
    return int(dmin), int(dmax), stats


def wave_color(wavelength):
    if wavelength is None:
        return PALETTE_WHITE
    wl = float(wavelength)
    if wl < 490.0:
        return PALETTE_BLUE
    if wl < 560.0:
        return PALETTE_GREEN
    if wl < 640.0:
        return PALETTE_MAGENTA
    return PALETTE_WHITE


def choose_scalebar(px_um, width_px):
    if not (px_um > 0 and width_px > 0):
        raise InputError('比例尺参数无效: pixel_size_um=%r width_px=%r' % (px_um, width_px))
    phys_um = float(width_px) * float(px_um)
    cands = []
    for exp in range(-4, 6):
        for m in (1, 2, 5):
            L = m * (10.0 ** exp)
            frac = L / phys_um
            if 0.08 - 1e-12 <= frac <= 0.40 + 1e-12:
                cands.append((abs(math.log(frac / 0.20)), L, frac))
    if not cands:
        best = None
        for exp in range(-4, 6):
            for m in (1, 2, 5):
                L = m * (10.0 ** exp)
                frac = L / phys_um
                pen = 0.0 if 0.08 <= frac <= 0.40 else min(abs(frac - 0.08), abs(frac - 0.40))
                item = (pen, abs(math.log(max(frac, 1e-12) / 0.20)), L, frac)
                if best is None or item < best:
                    best = item
        cands = [(best[1], best[2], best[3])]
    cands.sort(key=lambda t: (t[0], t[1]))
    _, L, frac = cands[0]
    if L >= 1.0 - 1e-9:
        unit = 'µm'
        val = L
    else:
        unit = 'nm'
        val = L * 1000.0
    if abs(val - round(val)) < 1e-6:
        num = str(int(round(val)))
    else:
        num = ('%.6g' % val)
    return {'length_um': float(L), 'length_px': float(L) / float(px_um),
            'fraction': float(frac), 'unit': unit, 'value': float(val),
            'label': '%s %s' % (num, unit)}


def measure_text_width_in(text, fontsize=FONT_PT):
    try:
        from matplotlib.textpath import TextPath
        from matplotlib.font_manager import FontProperties
        tp = TextPath((0, 0), str(text), size=fontsize, prop=FontProperties(family='DejaVu Sans'))
        return float(tp.get_extents().width) / 72.0
    except Exception:
        return 0.55 * fontsize / 72.0 * len(str(text))


def normalize_array(arr, dmin, dmax):
    a = np.asarray(arr)
    data = a.astype(np.float32, copy=False)
    span = float(dmax - dmin)
    if span <= 0:
        span = 1.0
    out = (data - np.float32(dmin)) / np.float32(span)
    np.clip(out, 0.0, 1.0, out=out)
    return out


def read_page_array(im, page, n_frames, width_px, height_px):
    if page is None or not (0 <= page < n_frames):
        return np.zeros((height_px, width_px), dtype=np.uint16)
    im.seek(page)
    return np.asarray(im)


def setup_matplotlib():
    import matplotlib
    matplotlib.use('Agg')
    matplotlib.rcParams.update({
        'svg.fonttype': 'none',
        'pdf.fonttype': 42,
        'ps.fonttype': 42,
        'svg.hashsalt': SVG_HASHSALT,
        'image.composite_image': False,
        'font.family': 'DejaVu Sans',
        'font.size': FONT_PT,
        'axes.titlesize': FONT_PT,
        'axes.labelsize': FONT_PT,
        'xtick.labelsize': FONT_PT,
        'ytick.labelsize': FONT_PT,
        'axes.unicode_minus': False,
    })


def render_figure(prep, output_dir):
    setup_matplotlib()
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    samples = prep['samples']
    columns = prep['columns']
    sample_pages = prep['sample_pages']
    luts = prep['luts']
    width_cm = prep['width_cm']
    scalebars = prep['scalebars']
    S = len(samples)
    K = len(columns)
    has_merge = K >= 2
    ncols = K + (1 if has_merge else 0)
    fig_w_in = width_cm / 2.54
    side_margin = 0.03
    col_gap = 0.05
    row_gap = 0.07
    header_h = 0.22
    top_margin = 0.03
    bottom_margin = 0.03
    names = [s['name'] for s in samples]
    max_name_w = max(measure_text_width_in(n, FONT_PT) for n in names) if names else 0.0
    rotate_labels = False
    label_gutter = max(0.12, max_name_w + 0.10)
    if label_gutter > 0.42 * fig_w_in:
        rotate_labels = True
        label_gutter = 0.22
    avail_w = fig_w_in - 2 * side_margin - label_gutter - col_gap * (ncols - 1)
    if avail_w < 0.6:
        col_gap = 0.02
        avail_w = max(0.5, fig_w_in - 2 * side_margin - label_gutter - col_gap * (ncols - 1))
    panel_w = avail_w / ncols
    row_hs = [panel_w * (s['height_px'] / float(s['width_px'])) for s in samples]
    total_h = top_margin + header_h + sum(row_hs) + row_gap * max(0, S - 1) + bottom_margin
    fig = plt.figure(figsize=(fig_w_in, total_h), dpi=100)
    fig.patch.set_facecolor('white')
    col_x = [side_margin + label_gutter + j * (panel_w + col_gap) for j in range(ncols)]
    header_cy = (total_h - top_margin - header_h / 2.0) / total_h
    for k, col in enumerate(columns):
        cx = (col_x[k] + panel_w / 2.0) / fig_w_in
        fig.text(cx, header_cy, col['name'], ha='center', va='center',
                 fontsize=FONT_PT, color='black', gid='chlabel-%d' % (k + 1))
    if has_merge:
        cx = (col_x[K] + panel_w / 2.0) / fig_w_in
        fig.text(cx, header_cy, 'Merge', ha='center', va='center',
                 fontsize=FONT_PT, color='black', gid='chlabel-merge')
    y_cursor = total_h - top_margin - header_h
    row_geo = []
    for i, s in enumerate(samples):
        h_i = row_hs[i]
        y0 = y_cursor - h_i
        row_geo.append((y0, h_i))
        lab_x = side_margin + label_gutter - 0.04
        yc = y0 + h_i / 2.0
        if rotate_labels:
            fig.text((side_margin + 0.07) / fig_w_in, yc / total_h, s['name'],
                     ha='center', va='bottom', rotation=90, fontsize=FONT_PT,
                     color='black', gid='name-%d' % (i + 1))
        else:
            fig.text(lab_x / fig_w_in, yc / total_h, s['name'], ha='right', va='center',
                     fontsize=FONT_PT, color='black', gid='name-%d' % (i + 1))
        y_cursor = y0 - row_gap

    def add_axes(rect):
        x0, y0, w, h = rect
        ax = fig.add_axes([x0 / fig_w_in, y0 / total_h, w / fig_w_in, h / total_h])
        ax.set_aspect('equal', adjustable='box')
        return ax

    def dress_axes(ax, W, H):
        ax.set_xlim(-0.5, W - 0.5)
        ax.set_ylim(H - 0.5, -0.5)
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)

    def add_scalebar(ax, sb, sample_idx, W, H):
        bar_px = float(sb['length_px'])
        margin_x = 0.055 * W
        margin_y = 0.065 * H
        bar_h = max(1.5, 0.028 * H)
        x0 = W - 1.0 - margin_x - bar_px
        y0 = H - 1.0 - margin_y - bar_h
        ax.add_patch(Rectangle((x0, y0), bar_px, bar_h, facecolor='white',
                               edgecolor='none', linewidth=0.0, zorder=5, clip_on=True,
                               gid='scalebar-%d' % sample_idx))
        gap = 0.018 * H
        ax.text(x0 + bar_px, y0 - gap, sb['label'], color='white', fontsize=FONT_PT,
                ha='right', va='bottom', zorder=6, clip_on=True,
                gid='scalelabel-%d' % sample_idx)

    for i, s in enumerate(samples):
        W = int(s['width_px'])
        H = int(s['height_px'])
        y0, h_i = row_geo[i]
        with Image.open(s['path']) as im:
            n_frames = int(getattr(im, 'n_frames', 1) or 1)
            for k, col in enumerate(columns):
                ax = add_axes((col_x[k], y0, panel_w, h_i))
                page = sample_pages[i].get(col['name'])
                arr = read_page_array(im, page, n_frames, W, H)
                dmin, dmax = luts[col['name']]
                norm = normalize_array(arr, dmin, dmax)
                ax.imshow(norm, cmap='gray', vmin=0.0, vmax=1.0, interpolation='none',
                          origin='upper', aspect='equal', gid='img-%d-%d' % (i + 1, k + 1))
                dress_axes(ax, W, H)
                if k == 0:
                    add_scalebar(ax, scalebars[i], i + 1, W, H)
            if has_merge:
                ax = add_axes((col_x[K], y0, panel_w, h_i))
                rgb = np.zeros((H, W, 3), dtype=np.float32)
                for k, col in enumerate(columns):
                    page = sample_pages[i].get(col['name'])
                    arr = read_page_array(im, page, n_frames, W, H)
                    dmin, dmax = luts[col['name']]
                    norm = normalize_array(arr, dmin, dmax)
                    color = wave_color(col['wavelength'])
                    for ci in range(3):
                        if color[ci]:
                            rgb[..., ci] += norm * np.float32(color[ci])
                np.clip(rgb, 0.0, 1.0, out=rgb)
                ax.imshow(rgb, interpolation='none', origin='upper', aspect='equal',
                          gid='merge-%d' % (i + 1))
                dress_axes(ax, W, H)
    out_dir = Path(output_dir)
    fig.savefig(out_dir / 'figure.svg', format='svg', metadata={'Date': None})
    fig.savefig(out_dir / 'figure.pdf', format='pdf',
                metadata={'CreationDate': None, 'ModDate': None})
    fig.savefig(out_dir / 'figure.png', format='png', dpi=300, metadata={'Software': None})
    plt.close(fig)


def prepare_inputs(input_dir, warnings):
    input_dir = Path(input_dir)
    if not input_dir.is_dir():
        raise InputError('输入目录不存在: %s' % input_dir)
    dir_idx = dir_index(input_dir)
    cfg_path = dir_idx.get('figure.json')
    if cfg_path is None:
        raise InputError('输入目录缺少 figure.json: %s' % input_dir)
    try:
        cfg = json.loads(cfg_path.read_text('utf-8-sig'))
    except json.JSONDecodeError as exc:
        raise InputError('figure.json 不是合法 JSON: %s' % exc)
    if not isinstance(cfg, dict):
        raise InputError('figure.json 顶层必须是 JSON 对象')
    width_raw = _ci_get(cfg, 'width_cm')
    width_cm = parse_float(width_raw)
    if width_raw is None:
        width_cm = DEFAULT_WIDTH_CM
        warnings.append('figure.json 缺少 width_cm，按默认 %.1f cm 处理' % DEFAULT_WIDTH_CM)
    elif width_cm is None or width_cm <= 0:
        width_cm = DEFAULT_WIDTH_CM
        warnings.append('figure.json 的 width_cm=%r 无效，按默认 %.1f cm 处理' % (width_raw, DEFAULT_WIDTH_CM))
    elif abs(width_cm - 8.3) > 1e-6 and abs(width_cm - 17.1) > 1e-6:
        warnings.append('width_cm=%.4g 不在 8.3/17.1 中，仍按给定值绘制' % width_cm)
    raw_samples = _ci_get(cfg, 'samples')
    if not isinstance(raw_samples, list) or not raw_samples:
        raise InputError('figure.json 缺少非空 samples 数组')
    samples = []
    for si, item in enumerate(raw_samples):
        if isinstance(item, str):
            fref = item
            nm = Path(item).stem
        elif isinstance(item, dict):
            fref = _ci_get(item, 'file')
            nm = _ci_get(item, 'name')
            if not isinstance(fref, str) or not fref.strip():
                raise InputError('figure.json 的 samples[%d] 缺少 file 字段' % si)
            if nm is None or str(nm).strip() == '':
                nm = Path(fref).stem
                warnings.append('figure.json 的 samples[%d] 缺少 name，使用 %r' % (si, nm))
        else:
            raise InputError('figure.json 的 samples[%d] 必须是 {name, file} 对象' % si)
        s = load_sample(input_dir, dir_idx, str(nm), fref, warnings)
        s['index'] = si + 1
        samples.append(s)
    if len(samples) > 4:
        warnings.append('样品数 %d 超过题面常见范围 1–4，仍按顺序全部绘制' % len(samples))
    columns = build_columns(samples, warnings)
    if not columns:
        raise InputError('未从元数据中解析到任何通道')
    sample_pages = []
    for s in samples:
        m = {}
        for ch in s['channels']:
            nm = ch['name']
            if nm in m:
                warnings.append('样品 %s 存在重复通道名 %s，仅使用首次出现的页' % (s['name'], nm))
                continue
            m[nm] = ch.get('page')
        for col in columns:
            if col['name'] not in m:
                warnings.append('样品 %s 缺少通道 %s，该格以空白图占位' % (s['name'], col['name']))
        sample_pages.append(m)
    hists = {col['name']: new_hist() for col in columns}
    for i, s in enumerate(samples):
        with Image.open(s['path']) as im:
            n = int(getattr(im, 'n_frames', 1) or 1)
            for col in columns:
                page = sample_pages[i].get(col['name'])
                if page is None or not (0 <= page < n):
                    continue
                im.seek(page)
                arr = np.asarray(im)
                hists[col['name']] = hist_add(hists[col['name']], arr)
    luts = {}
    lut_stats = {}
    for col in columns:
        nm = col['name']
        seen_any = False
        max_bits = 0
        for i, s in enumerate(samples):
            if sample_pages[i].get(nm) is not None:
                max_bits = max(max_bits, int(s['bit_depth']))
                seen_any = True
        if not seen_any or max_bits < 1:
            max_bits = DEFAULT_BITS
        dmin, dmax, stats = compute_lut(hists[nm], max_bits)
        luts[nm] = (dmin, dmax)
        lut_stats[nm] = stats
    scalebars = []
    for i, s in enumerate(samples):
        sb = choose_scalebar(s['pixel_size_um'], s['width_px'])
        sb['sample_index'] = i + 1
        sb['sample_name'] = s['name']
        scalebars.append(sb)
    case_id = _ci_get(cfg, 'case_id')
    if case_id is None and 'case.json' in dir_idx:
        try:
            cobj = json.loads(dir_idx['case.json'].read_text('utf-8-sig'))
            if isinstance(cobj, dict):
                case_id = _ci_get(cobj, 'case_id')
        except Exception:
            pass
    return {'config': cfg, 'width_cm': width_cm, 'samples': samples, 'columns': columns,
            'sample_pages': sample_pages, 'hists': hists, 'luts': luts, 'lut_stats': lut_stats,
            'scalebars': scalebars, 'case_id': case_id}


def build_figure_info(prep):
    samples = prep['samples']
    columns = prep['columns']
    luts = prep['luts']
    out = {'samples': []}
    for s in samples:
        chs = []
        for col in columns:
            dmin, dmax = luts[col['name']]
            chs.append({'name': col['name'],
                        'display_min': int(dmin),
                        'display_max': int(dmax)})
        out['samples'].append({
            'name': s['name'],
            'pixel_size_um': float(s['pixel_size_um']),
            'bit_depth': int(s['bit_depth']),
            'channels': chs,
        })
    return out


def build_result(prep, figure_info, warnings):
    samples_out = []
    for i, s in enumerate(prep['samples']):
        pages = prep['sample_pages'][i]
        ch_out = []
        for col in prep['columns']:
            ch_out.append({
                'name': col['name'],
                'emission_wavelength_nm': col['wavelength'],
                'page_index': pages.get(col['name']),
                'palette_rgb': list(wave_color(col['wavelength'])),
            })
        samples_out.append({
            'name': s['name'],
            'file': s['file'],
            'metadata_source': s['source'],
            'pixel_size_um': float(s['pixel_size_um']),
            'bit_depth': int(s['bit_depth']),
            'image_width_px': int(s['width_px']),
            'image_height_px': int(s['height_px']),
            'channels': ch_out,
            'scalebar': {
                'label': sb['label'],
                'length_um': round(float(sb['length_um']), 6),
                'fraction_of_width': round(float(sb['fraction']), 6),
            } if (sb := prep['scalebars'][i]) else None,
        })
    ranges = {}
    for col in prep['columns']:
        dmin, dmax = prep['luts'][col['name']]
        st = prep['lut_stats'][col['name']]
        ranges[col['name']] = {
            'display_min': int(dmin),
            'display_max': int(dmax),
            'combined_median': st['median'],
            'combined_p99': st['p99'],
        }
    return {
        'case_id': prep['case_id'],
        'status': 'ok',
        'width_cm': round(float(prep['width_cm']), 4),
        'outputs': {
            'figure_svg': 'figure.svg',
            'figure_pdf': 'figure.pdf',
            'figure_png': 'figure.png',
            'figure_info': 'figure_info.json',
        },
        'figure_info': figure_info,
        'channel_order': [c['name'] for c in prep['columns']],
        'display_ranges': ranges,
        'samples': samples_out,
        'warnings': list(warnings),
        'notes': [
            'figure.svg 采用 svg.fonttype=none，文字保留为可编辑 text 元素',
            'figure.png 为 300 dpi；显微图像未裁剪、未翻转、保持原始纵横比',
            'figure_info.json 的 display_min/display_max 为原始灰度值，与图中线性映射一致',
        ],
    }


def write_json(path, obj):
    text = json.dumps(obj, ensure_ascii=False, indent=2) + chr(10)
    Path(path).write_text(text, encoding='utf8', newline=chr(10))


def build_figure(input_dir, output_dir):
    warnings = []
    prep = prepare_inputs(input_dir, warnings)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    render_figure(prep, out_dir)
    figure_info = build_figure_info(prep)
    write_json(out_dir / 'figure_info.json', figure_info)
    result = build_result(prep, figure_info, warnings)
    write_json(out_dir / 'result.json', result)
    return result


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print('usage: python -X utf8 make_figure.py <input_dir> <output_dir>', file=sys.stderr)
        return 2
    try:
        build_figure(args[0], args[1])
    except InputError as exc:
        print('make_figure: input error: %s' % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
