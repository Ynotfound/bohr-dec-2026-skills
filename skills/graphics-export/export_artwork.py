#!/usr/bin/env python3
# Spec-compliant artwork exporter for journal figures.
# Usage: python -X utf8 export_artwork.py <requirement.json> <figure_script.py> <output_dir>
#
# Pipeline: load make_figure() -> force safe rcParams -> flatten every colour
# and image over white -> uniformly rescale (layout preserving) to the required
# physical width / height cap -> clamp stroke widths -> resample rasters ->
# write TIFF / PDF / EPS -> measure the real output file -> preflight.json.
# Dependencies: stdlib, matplotlib, numpy, Pillow, PyMuPDF. No external tools.
from __future__ import annotations

import base64
import contextlib
import importlib.util
import io
import json
import math
import os
import re
import sys
import tempfile
import zlib
from pathlib import Path

os.environ.setdefault('MPLCONFIGDIR', os.path.join(tempfile.gettempdir(), 'gx-mplconfig'))

import matplotlib
matplotlib.use('Agg', force=True)
import matplotlib.pyplot as plt
from matplotlib import colors as mcolors
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import Collection
from matplotlib.figure import Figure
from matplotlib.image import AxesImage, FigureImage
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch
from matplotlib.text import Text
import numpy as np
from PIL import Image

PAD_IN = 0.04
MAX_IMG_PIXELS = 16_000_000


def _fitz():
    try:
        import fitz
        return fitz
    except Exception:
        import pymupdf as fitz
        return fitz


def apply_rc():
    matplotlib.rcParams.update({
        'pdf.fonttype': 42,
        'ps.fonttype': 42,
        'svg.fonttype': 'path',
        'pdf.use14corefonts': False,
        'ps.useafm': False,
        'text.usetex': False,
        'savefig.transparent': False,
        'figure.facecolor': 'white',
        'savefig.facecolor': 'white',
        'path.simplify': False,
    })


def load_figure(script_path):
    script = Path(script_path).resolve()
    if str(script.parent) not in sys.path:
        sys.path.insert(0, str(script.parent))
    spec = importlib.util.spec_from_file_location('gx_user_figure', str(script))
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot import figure script: ' + script.name)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['gx_user_figure'] = mod
    old_cwd = None
    try:
        old_cwd = os.getcwd()
        os.chdir(str(script.parent))
    except Exception:
        old_cwd = None
    try:
        try:
            spec.loader.exec_module(mod)
        except Exception as exc:
            raise RuntimeError('figure script failed to import: %s: %s' % (type(exc).__name__, exc))
        fn = getattr(mod, 'make_figure', None)
        if not callable(fn):
            raise RuntimeError('figure script does not define make_figure()')
        try:
            fig = fn()
        except Exception as exc:
            raise RuntimeError('make_figure() raised %s: %s' % (type(exc).__name__, exc))
    finally:
        if old_cwd is not None:
            try:
                os.chdir(old_cwd)
            except Exception:
                pass
    if fig is None:
        fig = plt.gcf()
    elif not isinstance(fig, Figure) and hasattr(fig, 'figure'):
        fig = fig.figure
    if not isinstance(fig, Figure):
        raise RuntimeError('make_figure() must return a matplotlib Figure')
    apply_rc()
    return fig


def iter_artists(fig):
    # Every artist that may carry colour, alpha, line width or font size.
    seen = set()
    out = []

    def add(a):
        if a is None:
            return
        k = id(a)
        if k not in seen:
            seen.add(k)
            out.append(a)

    add(getattr(fig, 'patch', None))
    for a in fig.findobj():
        add(a)
    for ax in fig.axes:
        for a in (getattr(ax, 'patch', None), getattr(ax, 'title', None),
                  getattr(ax, '_left_title', None), getattr(ax, '_right_title', None)):
            add(a)
        for t in list(getattr(ax, 'texts', [])):
            add(t)
        for axis in (ax.xaxis, ax.yaxis):
            add(getattr(axis, 'label', None))
            add(getattr(axis, 'offsetText', None))
            for tick in list(axis.get_major_ticks()) + list(axis.get_minor_ticks()):
                for a in (tick.tick1line, tick.tick2line, tick.gridline):
                    add(a)
                add(getattr(tick, 'label1', None))
                add(getattr(tick, 'label2', None))
    legs = [ax.get_legend() for ax in fig.axes]
    legs += list(getattr(fig, 'legends', None) or [])
    for leg in legs:
        if leg is None:
            continue
        add(leg)
        try:
            add(leg.get_frame())
            add(leg.get_title())
            for t in leg.get_texts():
                add(t)
            for h in list(getattr(leg, 'legend_handles', None) or []):
                add(h)
        except Exception:
            pass
    for a in list(out):
        if isinstance(a, Text):
            try:
                add(a.get_bbox_patch())
            except Exception:
                pass
            add(getattr(a, 'arrow_patch', None))
    return out


def _rgba(color, alpha=None):
    if color is None:
        return None
    try:
        c = mcolors.to_rgba(color)
    except Exception:
        return None
    a = float(c[3])
    if alpha is not None and a > 0.0:
        # An explicit artist alpha overrides the colour's own alpha channel
        # (matches matplotlib Agg rendering; verified by pixel probes).  A
        # fully transparent colour (e.g. edgecolor 'none' -> (0, 0, 0, 0))
        # stays unpainted and is NOT revived by the artist alpha.
        try:
            a = float(alpha)
        except Exception:
            pass
    a = min(max(a, 0.0), 1.0)
    return (float(c[0]), float(c[1]), float(c[2]), a)


def _opaque_or_none(c):
    # White composite c_out = a * c + (1 - a) * 1.0; alpha == 0 means not painted.
    if c is None or c[3] <= 0.0:
        return (0.0, 0.0, 0.0, 0.0)
    a = c[3]
    return (c[0] * a + (1.0 - a), c[1] * a + (1.0 - a), c[2] * a + (1.0 - a), 1.0)


def _flatten_text(t):
    c = _rgba(t.get_color(), t.get_alpha())
    if c is None:
        return
    t.set_color(_opaque_or_none(c))
    t.set_alpha(None)


def _flatten_line(l):
    alpha = l.get_alpha()
    pairs = ((l.get_color, l.set_color),
             (l.get_markerfacecolor, l.set_markerfacecolor),
             (l.get_markeredgecolor, l.set_markeredgecolor))
    for getter, setter in pairs:
        try:
            raw = getter()
        except Exception:
            continue
        c = _rgba(raw, alpha)
        if c is None:
            continue
        try:
            setter(_opaque_or_none(c))
        except Exception:
            pass
    l.set_alpha(None)


def _flatten_patch(p):
    alpha = p.get_alpha()
    pairs = ((p.get_facecolor, p.set_facecolor), (p.get_edgecolor, p.set_edgecolor))
    for getter, setter in pairs:
        try:
            raw = getter()
        except Exception:
            continue
        c = _rgba(raw, alpha)
        if c is None:
            continue
        try:
            setter(_opaque_or_none(c))
        except Exception:
            pass
    p.set_alpha(None)


def _flatten_color_array(arr, alpha):
    arr = np.asarray(arr, float)
    if arr.ndim != 2 or arr.shape[1] != 4:
        return None
    out = np.zeros_like(arr)
    a = arr[:, 3].copy()
    if alpha is not None:
        if np.isscalar(alpha):
            a = np.where(a > 0.0, float(alpha), 0.0)
        else:
            try:
                av = np.asarray(alpha, float).ravel()
                if len(av) == len(arr):
                    a = np.where(a > 0.0, av, 0.0)
            except Exception:
                pass
    a = np.clip(a, 0.0, 1.0)
    vis = a > 0.0
    for k in range(3):
        out[:, k] = np.where(vis, arr[:, k] * a + (1.0 - a), 0.0)
    out[:, 3] = np.where(vis, 1.0, 0.0)
    return out


def _flatten_collection(c):
    # Scalar-mapped collections (contourf / pcolormesh / scatter arrays) must
    # be realized before reading colours; otherwise get_facecolor() returns a
    # default single colour and flattening corrupts the mapped faces.  After
    # replacing colours we drop the scalar array so a later draw cannot remap
    # semi-transparent colours back over the opaque ones.
    arr = None
    try:
        arr = c.get_array()
    except Exception:
        arr = None
    if arr is not None:
        try:
            c.update_scalarmappable()
        except Exception:
            pass
    alpha = c.get_alpha()
    pairs = ((c.get_facecolor, c.set_facecolor), (c.get_edgecolor, c.set_edgecolor))
    for getter, setter in pairs:
        try:
            raw = getter()
        except Exception:
            continue
        if raw is None:
            continue
        arr2 = _flatten_color_array(raw, alpha)
        if arr2 is None:
            continue
        try:
            setter(arr2)
        except Exception:
            pass
    if arr is not None:
        try:
            c.set_array(None)
        except Exception:
            pass
    try:
        c.set_alpha(None)
    except Exception:
        pass


def _iter_images(fig):
    return [a for a in fig.findobj() if isinstance(a, (AxesImage, FigureImage))]


def _flatten_images(fig):
    for im in _iter_images(fig):
        try:
            arr = im.get_array()
        except Exception:
            continue
        if arr is None:
            continue
        try:
            rgba = np.asarray(im.to_rgba(arr), dtype=np.float64)
        except Exception:
            continue
        if rgba.ndim != 3 or rgba.shape[2] != 4:
            continue
        a = rgba[:, :, 3].copy()
        alpha = im.get_alpha()
        if alpha is not None:
            if np.isscalar(alpha):
                a = a * float(alpha)
            else:
                try:
                    a = a * np.asarray(alpha, dtype=np.float64)
                except Exception:
                    pass
        a = np.clip(a, 0.0, 1.0)
        out = np.empty(rgba.shape, dtype=np.float32)
        for k in range(3):
            out[:, :, k] = rgba[:, :, k] * a + (1.0 - a)
        out[:, :, 3] = 1.0
        try:
            im.set_alpha(None)
            im.set_data(out)
        except Exception:
            continue


def _flatten_offset_images(fig):
    # OffsetImage / AnnotationBbox insets carry their own RGBA arrays which
    # are not AxesImage/FigureImage instances.  Composite them over white and
    # drop the alpha channel so PDF backends never need a soft mask (SMask).
    try:
        from matplotlib.offsetbox import OffsetImage
    except Exception:
        return
    try:
        images = [a for a in fig.findobj(OffsetImage)]
    except Exception:
        images = []
    for im in images:
        try:
            raw = im.get_data()
        except Exception:
            continue
        if raw is None:
            continue
        try:
            arr = np.ma.filled(raw, 0) if np.ma.isMaskedArray(raw) else raw
            arr = np.asarray(arr)
        except Exception:
            continue
        if arr.ndim == 2:
            rgb = np.repeat(arr[:, :, None].astype(np.float64), 3, axis=2)
            al = np.ones(arr.shape, dtype=np.float64)
        elif arr.ndim == 3 and arr.shape[2] == 1:
            rgb = np.repeat(arr.astype(np.float64), 3, axis=2)
            al = np.ones(arr.shape[:2], dtype=np.float64)
        elif arr.ndim == 3 and arr.shape[2] == 3:
            rgb = arr.astype(np.float64)
            al = np.ones(arr.shape[:2], dtype=np.float64)
        elif arr.ndim == 3 and arr.shape[2] == 4:
            rgb = arr[:, :, :3].astype(np.float64)
            al = arr[:, :, 3].astype(np.float64)
        else:
            continue
        if arr.dtype.kind in 'ui' or float(np.nanmax(rgb)) > 1.5:
            rgb = rgb / 255.0
        if arr.dtype.kind in 'ui' or float(np.nanmax(al)) > 1.5:
            al = al / 255.0
        rgb = np.clip(rgb, 0.0, 1.0)
        al = np.clip(al, 0.0, 1.0)
        alpha = im.get_alpha()
        if alpha is not None:
            try:
                if np.isscalar(alpha):
                    al = al * float(alpha)
                else:
                    al = al * np.asarray(alpha, dtype=np.float64)
            except Exception:
                pass
        al = np.clip(al, 0.0, 1.0)
        out = np.empty(rgb.shape[:2] + (4,), dtype=np.float32)
        for k in range(3):
            out[:, :, k] = rgb[:, :, k] * al + (1.0 - al)
        out[:, :, 3] = 1.0
        try:
            im.set_alpha(None)
            im.set_data(out)
        except Exception:
            continue


def flatten_alpha(fig):
    # Composite every visible colour and raster over white. Paints that were
    # fully transparent stay transparent (not painted) instead of turning white.
    for a in iter_artists(fig):
        try:
            if isinstance(a, Text):
                _flatten_text(a)
            elif isinstance(a, Line2D):
                _flatten_line(a)
            elif isinstance(a, Patch):
                _flatten_patch(a)
            elif isinstance(a, Collection):
                _flatten_collection(a)
        except Exception:
            continue
    _flatten_images(fig)
    _flatten_offset_images(fig)


def _resample_array(arr, tw, th, smooth):
    masked = np.ma.isMaskedArray(arr)
    data = np.ma.filled(arr, 0) if masked else np.asarray(arr)
    data = np.asarray(data)
    resample = Image.Resampling.BILINEAR if smooth else Image.Resampling.NEAREST
    mask_src = np.ma.getmaskarray(arr) if masked else None
    if data.ndim == 2:
        f = data.astype(np.float64)
        if data.dtype.kind not in 'fiub':
            return arr
        lo = float(np.nanmin(f)) if f.size else 0.0
        hi = float(np.nanmax(f)) if f.size else 1.0
        if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
            lo, hi = 0.0, 1.0
        u8 = np.clip((f - lo) / (hi - lo) * 255.0 + 0.5, 0, 255).astype(np.uint8)
        pil = Image.fromarray(u8).resize((tw, th), resample)
        out = np.asarray(pil, dtype=np.float32) / 255.0 * (hi - lo) + lo
        if mask_src is not None:
            pm = Image.fromarray(mask_src.astype(np.uint8) * 255).resize((tw, th), Image.Resampling.NEAREST)
            out = np.ma.array(out, mask=np.asarray(pm) > 127)
        return out
    c = data.astype(np.float64)
    if data.dtype.kind in 'ui':
        scale = 255.0 if float(data.max(initial=0)) > 1.0 else 1.0
        c = c / scale
    elif float(np.nanmax(c)) > 1.5:
        c = c / 255.0
    c = np.clip(c, 0.0, 1.0)
    chans = []
    for i in range(c.shape[2]):
        u8 = (c[:, :, i] * 255.0 + 0.5).astype(np.uint8)
        pil = Image.fromarray(u8).resize((tw, th), resample)
        chans.append(np.asarray(pil, dtype=np.float32) / 255.0)
    out = np.stack(chans, axis=-1)
    if mask_src is not None:
        pm = Image.fromarray(mask_src.astype(np.uint8) * 255).resize((tw, th), Image.Resampling.NEAREST)
        out = np.ma.array(out, mask=np.asarray(pm) > 127)
    return out


def _ensure_canvas(fig):
    canvas = getattr(fig, 'canvas', None)
    if canvas is None or not hasattr(canvas, 'get_renderer'):
        FigureCanvasAgg(fig)
    return fig.canvas


def prepare_images(fig, dpi_target):
    # Resample every raster so the embedded bitmap carries at least
    # dpi_target pixels per inch of its displayed size.  Returns the list of
    # actual resampling events so result.json can disclose that this is
    # interpolation, not recovery of native high-resolution detail.
    events = []
    canvas = _ensure_canvas(fig)
    fig.canvas.draw()
    renderer = canvas.get_renderer()
    for im in _iter_images(fig):
        try:
            arr = im.get_array()
        except Exception:
            continue
        if arr is None or getattr(arr, 'ndim', 0) < 2:
            continue
        try:
            ext = im.get_window_extent(renderer)
            x0, y0, x1, y1 = float(ext.x0), float(ext.y0), float(ext.x1), float(ext.y1)
        except Exception:
            continue
        # Clip the displayed rectangle to the clip box (axes) or figure box;
        # log-scale imshow extents can otherwise map y=0 to a near-infinite
        # window height and trigger a pointless 16M-pixel upsample.
        try:
            if getattr(im, 'get_clip_on', lambda: False)() and getattr(im, 'axes', None) is not None:
                cb = im.axes.get_window_extent(renderer)
            else:
                cb = fig.bbox
            x0 = max(x0, float(cb.x0))
            y0 = max(y0, float(cb.y0))
            x1 = min(x1, float(cb.x1))
            y1 = min(y1, float(cb.y1))
        except Exception:
            pass
        w_in = max(0.0, x1 - x0) / float(fig.dpi)
        h_in = max(0.0, y1 - y0) / float(fig.dpi)
        if w_in <= 0 or h_in <= 0:
            continue
        ny, nx = int(arr.shape[0]), int(arr.shape[1])
        have = min(nx / w_in, ny / h_in)
        if have >= dpi_target * 1.004:
            continue
        tw = max(nx, int(math.ceil(w_in * dpi_target * 1.03)))
        th = max(ny, int(math.ceil(h_in * dpi_target * 1.03)))
        capped = False
        if tw * th > MAX_IMG_PIXELS:
            s = math.sqrt(MAX_IMG_PIXELS / float(tw * th))
            tw = max(nx, int(tw * s))
            th = max(ny, int(th * s))
            capped = True
        smooth = True
        try:
            interp = str(im.get_interpolation() or 'nearest').lower()
            if interp in ('none', 'nearest'):
                smooth = False
        except Exception:
            pass
        try:
            im.set_data(_resample_array(arr, tw, th, smooth))
            events.append({'before_px': [nx, ny], 'after_px': [tw, th],
                           'method': 'bilinear' if smooth else 'nearest',
                           'target_dpi': float(dpi_target), 'capped': capped})
        except Exception:
            continue
    return events


def scale_figure(fig, k):
    # Layout-preserving uniform rescale: figure size and every length-valued
    # typographic / stroke / marker property are multiplied by k.
    if k <= 0 or abs(k - 1.0) < 1e-7:
        return
    w, h = fig.get_size_inches()
    fig.set_size_inches(float(w) * k, float(h) * k)
    for a in iter_artists(fig):
        try:
            if isinstance(a, Text):
                fs = a.get_fontsize()
                if fs:
                    a.set_fontsize(float(fs) * k)
            elif isinstance(a, Line2D):
                a.set_linewidth(float(a.get_linewidth()) * k)
                a.set_markersize(float(a.get_markersize()) * k)
                a.set_markeredgewidth(float(a.get_markeredgewidth()) * k)
            elif isinstance(a, FancyArrowPatch):
                a.set_linewidth(float(a.get_linewidth()) * k)
                ms = a.get_mutation_scale()
                if ms:
                    a.set_mutation_scale(float(ms) * k)
            elif isinstance(a, Patch):
                a.set_linewidth(float(a.get_linewidth()) * k)
                if hasattr(a, 'get_hatch_linewidth'):
                    a.set_hatch_linewidth(float(a.get_hatch_linewidth()) * k)
            elif isinstance(a, Collection):
                lws = list(a.get_linewidths())
                if lws:
                    a.set_linewidths([float(x) * k for x in lws])
                if hasattr(a, 'get_hatch_linewidth'):
                    a.set_hatch_linewidth(float(a.get_hatch_linewidth()) * k)
                sz = list(a.get_sizes())
                if sz:
                    a.set_sizes([float(x) * k * k for x in sz])
        except Exception:
            continue
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            try:
                if getattr(axis, 'labelpad', None):
                    axis.labelpad = float(axis.labelpad) * k
            except Exception:
                pass
            try:
                ticks = list(axis.get_major_ticks()) + list(axis.get_minor_ticks())
            except Exception:
                ticks = []
            for tick in ticks:
                try:
                    pad = tick.get_pad()
                    if pad:
                        tick.set_pad(float(pad) * k)
                except Exception:
                    pass
    try:
        matplotlib.rcParams['hatch.linewidth'] = float(matplotlib.rcParams['hatch.linewidth']) * k
    except Exception:
        pass


def clamp_line_widths(fig, min_pt):
    # Every stroked line must be at least min_pt wide (width 0 is a hairline, clamp it too).
    if not min_pt or min_pt <= 0:
        return

    def fix(v):
        v = float(v)
        return min_pt if v < min_pt else v

    for a in iter_artists(fig):
        try:
            if isinstance(a, Line2D):
                lw = float(a.get_linewidth())
                if lw < min_pt:
                    a.set_linewidth(min_pt)
                mew = float(a.get_markeredgewidth())
                if mew < min_pt:
                    a.set_markeredgewidth(min_pt)
            elif isinstance(a, Patch):
                lw = float(a.get_linewidth())
                if lw < min_pt:
                    a.set_linewidth(min_pt)
                if hasattr(a, 'get_hatch_linewidth'):
                    hl = float(a.get_hatch_linewidth())
                    if hl < min_pt:
                        a.set_hatch_linewidth(float(min_pt))
            elif isinstance(a, Collection):
                lws = list(a.get_linewidths())
                if lws:
                    new = [fix(x) for x in lws]
                    if new != lws:
                        a.set_linewidths(new)
                if hasattr(a, 'get_hatch_linewidth'):
                    hl = float(a.get_hatch_linewidth())
                    if hl < min_pt:
                        a.set_hatch_linewidth(float(min_pt))
        except Exception:
            continue
    # Hatch outlines are stroked too: keep their global line width above min_pt.
    try:
        if float(matplotlib.rcParams['hatch.linewidth']) < float(min_pt):
            matplotlib.rcParams['hatch.linewidth'] = float(min_pt)
    except Exception:
        pass


def measure_tight(fig, pad_in=PAD_IN):
    canvas = _ensure_canvas(fig)
    fig.canvas.draw()
    renderer = canvas.get_renderer()
    bb = fig.get_tightbbox(renderer)
    return float(bb.width) + 2.0 * pad_in, float(bb.height) + 2.0 * pad_in


def _fit_width(fig, target_w_in, pad_in=PAD_IN, rounds=3):
    w, h = measure_tight(fig, pad_in)
    for _ in range(rounds):
        if w <= 0 or abs(w - target_w_in) <= target_w_in * 0.0002:
            break
        k = target_w_in / w
        fw, fh = fig.get_size_inches()
        fig.set_size_inches(float(fw) * k, float(fh))
        w, h = measure_tight(fig, pad_in)
    return w, h


def calibrate(fig, target_w_in, max_h_in, pad_in=PAD_IN):
    # Uniform, layout-preserving scaling.  First fit the tight width to the
    # requested width; if the tight height still exceeds max_height_mm, scale
    # the whole layout down uniformly (no axis squeezing).  The narrower
    # artwork is centred on a page of exact target width by the exporters.
    w, h = measure_tight(fig, pad_in)
    if w > 0 and abs(w - target_w_in) > 1e-4:
        scale_figure(fig, target_w_in / w)
        w, h = measure_tight(fig, pad_in)
        if w > 0 and abs(w - target_w_in) > target_w_in * 0.0003:
            scale_figure(fig, target_w_in / w)
            w, h = measure_tight(fig, pad_in)
    if max_h_in and h > max_h_in:
        scale_figure(fig, max_h_in / h)
        w, h = measure_tight(fig, pad_in)
        for _ in range(4):
            if h <= max_h_in:
                break
            scale_figure(fig, max(0.4, (max_h_in * 0.997) / h))
            w, h = measure_tight(fig, pad_in)
    return w, h


def _savefig_bytes(fig, fmt, dpi, pad_in=PAD_IN):
    buf = io.BytesIO()
    kw = {}
    if fmt in ('pdf', 'eps', 'ps', 'svg'):
        # Deterministic metadata: no wall-clock timestamps in the file.
        kw['metadata'] = {'CreationDate': None, 'ModDate': None, 'Creator': 'graphics-export'}
    fig.savefig(buf, format=fmt, dpi=dpi, bbox_inches='tight', pad_inches=pad_in,
                facecolor='white', edgecolor='none', transparent=False, **kw)
    data = buf.getvalue()
    if fmt in ('eps', 'ps'):
        txt = data.decode('latin-1')
        txt = re.sub(r'^%%CreationDate:.*$', '%%CreationDate: Thu Jan 01 00:00:00 1970', txt, flags=re.M)
        data = txt.encode('latin-1')
    return data


def _flatten_pil(im):
    # Composite any alpha channel over white and return RGB.
    if im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info):
        rgba = im.convert('RGBA')
        bg = Image.new('RGB', rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    return im.convert('RGB')


def _convert_mode(im_rgb, mode):
    low = str(mode or 'RGB').strip().lower()
    if low == 'cmyk':
        return im_rgb.convert('CMYK')
    if low in ('grayscale', 'grey', 'gray', 'l'):
        return im_rgb.convert('L')
    return im_rgb


def _posterize(im, bits):
    arr = np.asarray(im)
    levels = float((1 << bits) - 1)
    q = np.clip(np.rint(arr.astype(np.float32) / 255.0 * levels), 0.0, levels)
    u8 = np.rint(q / levels * 255.0).astype(np.uint8)
    return Image.frombytes(im.mode, im.size, u8.tobytes())


def _tiff_bytes(im, dpi, comp, predictor=False):
    buf = io.BytesIO()
    kw = {'format': 'TIFF', 'dpi': (float(dpi), float(dpi)), 'compression': comp}
    if predictor and comp in ('tiff_lzw', 'tiff_adobe_deflate'):
        kw['tiffinfo'] = {317: 2}
    im.save(buf, **kw)
    return buf.getvalue()


def _tiff_ladder(im, want_lzw):
    # Deterministic sequence of (image, compression, predictor, bits) attempts.
    steps = []
    if want_lzw:
        steps.append((im, 'tiff_lzw', False, None))
        steps.append((im, 'tiff_lzw', True, None))
        for bits in (7, 6, 5, 4, 3, 2):
            steps.append((_posterize(im, bits), 'tiff_lzw', True, bits))
    else:
        steps.append((im, 'raw', False, None))
        steps.append((im, 'tiff_lzw', False, None))
        steps.append((im, 'tiff_adobe_deflate', False, None))
        steps.append((im, 'tiff_lzw', True, None))
        for bits in (6, 5, 4, 3, 2):
            steps.append((_posterize(im, bits), 'tiff_lzw', True, bits))
    return steps


def export_tiff(fig, req, out_path, target_w_in=None):
    dpi = int(round(float(req.get('dpi') or 300)))
    mode = req.get('color_mode') or 'RGB'
    comp = req.get('compression')
    want_lzw = isinstance(comp, str) and comp.strip().upper() == 'LZW'
    limit = int(float(req.get('max_file_size_mb') or 10) * 1024 * 1024)
    png = _savefig_bytes(fig, 'png', dpi)
    im = Image.open(io.BytesIO(png))
    im.load()
    im_rgb = _flatten_pil(im)
    if target_w_in:
        target_px = max(1, int(round(float(target_w_in) * dpi)))
        if im_rgb.size[0] != target_px:
            canvas = Image.new('RGB', (target_px, im_rgb.size[1]), (255, 255, 255))
            canvas.paste(im_rgb, ((target_px - im_rgb.size[0]) // 2, 0))
            im_rgb = canvas
    im_mode = _convert_mode(im_rgb, mode)
    data = b''
    chosen_comp = 'none'
    chosen_bits = None
    for candidate, comp_name, pred, bits in _tiff_ladder(im_mode, want_lzw):
        try:
            data = _tiff_bytes(candidate, dpi, comp_name, pred)
        except Exception:
            continue
        if len(data) <= limit or (comp_name == 'tiff_lzw' and bits == 2):
            chosen_comp = comp_name
            chosen_bits = bits
            if len(data) <= limit:
                break
    Path(out_path).write_bytes(data)
    return {'dpi': dpi, 'color_mode': mode,
            'chosen_compression': chosen_comp, 'posterized_bits': chosen_bits}


_NAME_RE = re.compile(r'/([A-Za-z0-9_.+-]+)\s*<<')
_PDF_WS = b' \t\r\n\f\x00'
_PDF_DELIM = b'()<>[]{}/%'
_PDF_NUM_RE = re.compile(r'^[-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)$')


def _fmt_lw(v):
    s = ('%.4f' % float(v)).rstrip('0').rstrip('.')
    return s if s and s != '-0' else '0'


def _pdf_skip_literal(text, i):
    n = len(text)
    j = i + 1
    depth = 1
    while j < n and depth > 0:
        ch = text[j]
        if ch == '\\':
            j += 2
            continue
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        j += 1
    return j


def _pdf_span_value(text, i):
    # End index of one PDF object value starting at text[i].
    n = len(text)
    if i >= n:
        return i
    if text.startswith('<<', i):
        depth = 0
        j = i
        while j < n:
            if text.startswith('<<', j):
                depth += 1
                j += 2
            elif text.startswith('>>', j):
                depth -= 1
                j += 2
                if depth == 0:
                    return j
            elif text[j] == '(':
                j = _pdf_skip_literal(text, j)
            elif text[j] == '<':
                k = text.find('>', j + 1)
                j = (k + 1) if k >= 0 else n
            else:
                j += 1
        return n
    if text[i] == '(':
        return _pdf_skip_literal(text, i)
    if text[i] == '<':
        k = text.find('>', i + 1)
        return (k + 1) if k >= 0 else n
    if text[i] == '[':
        depth = 0
        j = i
        while j < n:
            ch = text[j]
            if ch == '(':
                j = _pdf_skip_literal(text, j)
                continue
            if ch == '<':
                k = text.find('>', j + 1)
                j = (k + 1) if k >= 0 else n
                continue
            if ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        return n
    m = re.match(r'[0-9]+\s+[0-9]+\s+R\b', text[i:])
    if m:
        return i + m.end()
    m = re.match(r'[^\s/<>\[\]()]+', text[i:])
    if m:
        return i + m.end()
    return i + 1


def _pdf_dict_drop(text, key):
    # Remove the "/key value" entry from a PDF dictionary text, handling
    # indirect references, nested dictionaries, strings and arrays.
    m = re.search(r'/' + re.escape(key) + r'(?![A-Za-z0-9_.+-])', text)
    if not m:
        return text
    i = m.end()
    n = len(text)
    while i < n and text[i] in ' \t\r\n':
        i += 1
    end = _pdf_span_value(text, i)
    return text[:m.start()] + text[end:]


def _pdf_extgstate_names(doc, page):
    names = set()
    try:
        kind, val = doc.xref_get_key(page.xref, 'Resources/ExtGState')
        if kind == 'xref':
            val = doc.xref_object(int(str(val).split()[0]))
        val = str(val or '')
        if val.startswith('<<'):
            for m in re.finditer(r'/([A-Za-z0-9_.+-]+)\s*(?=<<|[0-9]+\s+[0-9]+\s+R)', val):
                names.add(m.group(1))
            names.update(_NAME_RE.findall(val))
    except Exception:
        pass
    return names


def _pdf_content_xrefs(doc, page):
    # Page content streams plus any Form XObject / tiling Pattern streams
    # reachable from the page Resources (those may also carry "w"/"gs" ops).
    out = []
    seen = set()

    def add(x):
        try:
            x = int(x)
        except Exception:
            return
        if x not in seen:
            seen.add(x)
            out.append(x)

    for x in (page.get_contents() or []):
        add(x)
    owners = set()

    def scan(owner):
        try:
            owner = int(owner)
        except Exception:
            return
        if owner in owners:
            return
        owners.add(owner)
        for key in ('Resources/XObject', 'Resources/Pattern'):
            try:
                kind, val = doc.xref_get_key(owner, key)
            except Exception:
                continue
            if kind == 'null' or not val:
                continue
            s = str(val)
            if kind == 'xref':
                try:
                    s = doc.xref_object(int(s.split()[0])) or ''
                except Exception:
                    s = ''
            for m in re.finditer(r'/([A-Za-z0-9_.+-]+)\s+([0-9]+)\s+[0-9]+\s+R', s):
                x = int(m.group(2))
                try:
                    obj = doc.xref_object(x) or ''
                except Exception:
                    continue
                if 'stream' in obj and ('/Form' in obj or '/PatternType' in obj):
                    add(x)
                    scan(x)

    scan(page.xref)
    return out


def _clamp_pdf_ops_bytes(data, mval):
    # Token-aware scan: replace the operand of every "w" operator below
    # mval with mval. Strings, comments and inline images are copied as-is.
    n = len(data)
    out = bytearray()
    i = 0
    prev_kind = None
    prev_start = prev_end = 0
    prev_val = 0.0
    while i < n:
        c = data[i]
        if c in _PDF_WS:
            out.append(c)
            i += 1
            continue
        if c == 0x25:  # % comment (acts as whitespace)
            j = data.find(b'\n', i)
            if j < 0:
                j = n - 1
            out += data[i:j + 1]
            i = j + 1
            continue
        if c == 0x28:  # ( literal string
            j = i + 1
            depth = 1
            while j < n and depth > 0:
                ch = data[j]
                if ch == 0x5c:
                    j += 2
                    continue
                if ch == 0x28:
                    depth += 1
                elif ch == 0x29:
                    depth -= 1
                j += 1
            out += data[i:j]
            i = j
            prev_kind = None
            continue
        if c == 0x3c:  # < hex string or <<
            if i + 1 < n and data[i + 1] == 0x3c:
                out += b'<<'
                i += 2
            else:
                j = data.find(b'>', i + 1)
                j = n if j < 0 else j + 1
                out += data[i:j]
                i = j
            prev_kind = None
            continue
        if c == 0x3e and i + 1 < n and data[i + 1] == 0x3e:
            out += b'>>'
            i += 2
            prev_kind = None
            continue
        if c in b'[]{}':
            out.append(c)
            i += 1
            prev_kind = None
            continue
        if c == 0x2f:  # /Name
            j = i + 1
            while j < n and data[j] not in _PDF_WS and data[j] not in _PDF_DELIM:
                j += 1
            out += data[i:j]
            i = j
            prev_kind = None
            continue
        j = i
        while j < n and data[j] not in _PDF_WS and data[j] not in _PDF_DELIM:
            j += 1
        tok = data[i:j]
        if tok == b'BI':
            # Inline image: copy verbatim through the EI terminator.
            k = data.find(b'ID', j)
            if k < 0:
                out += tok
                i = j
                prev_kind = None
                continue
            e = data.find(b'EI', k + 2)
            while e >= 0:
                before = data[e - 1] if e > 0 else 0x20
                after = data[e + 2] if e + 2 < n else 0x20
                if before in _PDF_WS and after in _PDF_WS:
                    break
                e = data.find(b'EI', e + 2)
            end = (e + 2) if e >= 0 else n
            out += data[i:end]
            i = end
            prev_kind = None
            continue
        out_start = len(out)
        out += tok
        i = j
        if tok == b'w' and prev_kind == 'num' and prev_val < mval - 1e-9:
            repl = _fmt_lw(mval).encode('ascii')
            out[prev_start:prev_end] = repl
            prev_kind = None
            continue
        if prev_kind != 'str':
            try:
                if _PDF_NUM_RE.match(tok.decode('latin-1')):
                    prev_val = float(tok)
                    prev_kind = 'num'
                    prev_start = out_start
                    prev_end = out_start + len(tok)
                    continue
            except Exception:
                pass
        prev_kind = None
    return bytes(out)


def _clamp_pdf_widths(data, min_lw):
    # Make every raw "w" line-width operand in the written PDF at least
    # min_lw.  Filling operators ignore line width, so only fill-only blocks
    # whose backend emitted "0 w" change on the operator level, while all
    # genuinely stroked paths already have widths >= min_lw.
    mval = float(min_lw or 0.0)
    if mval <= 0:
        return data
    fitz = _fitz()
    doc = fitz.open('pdf', data)
    try:
        changed = False
        for page in doc:
            for xref in _pdf_content_xrefs(doc, page):
                try:
                    cont = doc.xref_stream(xref)
                except Exception:
                    cont = None
                if not cont:
                    continue
                new = _clamp_pdf_ops_bytes(cont, mval)
                if new != cont:
                    try:
                        doc.update_stream(xref, new)
                        changed = True
                    except Exception:
                        pass
        out = doc.tobytes(garbage=3, deflate=True, no_new_id=True) if changed else data
    finally:
        doc.close()
    return out


def _pdf_strip_extgstate(data):
    # Remove ExtGState usage (matplotlib always emits alpha states such as
    # /A1 << /CA 0 /ca 1 >> even for fully opaque artwork).  The resource
    # entry itself is deleted from the Resources dictionary (never left as a
    # null or placeholder value) so strict readers see no /ExtGState at all.
    fitz = _fitz()
    doc = fitz.open('pdf', data)
    try:
        for page in doc:
            names = _pdf_extgstate_names(doc, page)
            streams = _pdf_content_xrefs(doc, page)
            if names:
                pat = re.compile(rb'/(?:' + b'|'.join(re.escape(n.encode('latin-1')) for n in sorted(names)) + rb')\s+gs\b')
                for xref in streams:
                    try:
                        cont = doc.xref_stream(xref) or b''
                    except Exception:
                        continue
                    new = pat.sub(b'', cont)
                    if new != cont:
                        doc.update_stream(xref, new)
            # Delete /ExtGState from page Resources (indirect object or inline dict).
            try:
                kind, val = doc.xref_get_key(page.xref, 'Resources')
            except Exception:
                kind, val = 'null', ''
            if kind == 'xref':
                try:
                    rx = int(str(val).split()[0])
                    obj = doc.xref_object(rx) or ''
                    new_obj = _pdf_dict_drop(obj, 'ExtGState')
                    if new_obj != obj:
                        try:
                            doc.update_object(rx, new_obj)
                        except Exception:
                            try:
                                doc.xref_set_key(rx, 'ExtGState', 'null')
                                obj2 = doc.xref_object(rx) or ''
                                new2 = _pdf_dict_drop(obj2, 'ExtGState')
                                if new2 != obj2:
                                    doc.update_object(rx, new2)
                            except Exception:
                                pass
                except Exception:
                    pass
            elif kind == 'dict':
                try:
                    pobj = doc.xref_object(page.xref) or ''
                    new_p = _pdf_dict_drop(pobj, 'ExtGState')
                    if new_p != pobj:
                        doc.update_object(page.xref, new_p)
                except Exception:
                    pass
            # Clean up placeholder strings left by older PyMuPDF calls.
            for xx in (page.xref,):
                try:
                    obj = doc.xref_object(xx) or ''
                    if 'fitz: replace me!' in obj:
                        doc.update_object(xx, _pdf_dict_drop(obj, 'ExtGState'))
                except Exception:
                    pass
        for x in range(1, doc.xref_length()):
            try:
                obj = doc.xref_object(x) or ''
            except Exception:
                continue
            if 'fitz: replace me!' in obj:
                try:
                    doc.update_object(x, _pdf_dict_drop(obj, 'ExtGState'))
                except Exception:
                    pass
        out = doc.tobytes(garbage=3, deflate=True, no_new_id=True)
    finally:
        doc.close()
    return out


def _eps_clamp_widths(data, min_lw):
    mval = float(min_lw or 0.0)
    if mval <= 0:
        return data
    txt = data.decode('latin-1')

    def repl(m):
        try:
            v = float(m.group(1))
        except Exception:
            return m.group(0)
        if v < 0 or v >= mval - 1e-9:
            return m.group(0)
        return _fmt_lw(mval) + m.group(2) + 'setlinewidth'

    txt = re.sub(r'(?<![\w.+-])([0-9]*\.?[0-9]+)([ \t\r\n]+)setlinewidth\b', repl, txt)
    return txt.encode('latin-1')


def _pdf_pad_page(data, target_w_pt):
    # Widen the page to the exact requested width and centre the existing
    # content before translating it.  A white page rectangle is filled first
    # so the margins remain opaque white.
    fitz = _fitz()
    doc = fitz.open('pdf', data)
    try:
        page = doc[0]
        W = float(page.rect.width)
        H = float(page.rect.height)
        tw = float(target_w_pt) if target_w_pt else W
        dx = (tw - W) / 2.0
        contents = list(page.get_contents() or [])
        if contents:
            pre = ('q 1 g 0 0 ' + _fmt(tw, 4) + ' ' + _fmt(H, 4) + ' re f Q\nq 1 0 0 1 ' + _fmt(dx, 4) + ' 0 cm\n').encode('ascii')
            post = b'\nQ\n'
            x0 = contents[0]
            x1 = contents[-1]
            c0 = doc.xref_stream(x0) or b''
            doc.update_stream(x0, pre + c0)
            if x1 == x0:
                c1 = doc.xref_stream(x0) or b''
                doc.update_stream(x0, c1 + post)
            else:
                c1 = doc.xref_stream(x1) or b''
                doc.update_stream(x1, c1 + post)
        doc.xref_set_key(page.xref, 'MediaBox', '[0 0 ' + _fmt(tw, 4) + ' ' + _fmt(H, 4) + ']')
        for box in ('CropBox', 'TrimBox', 'BleedBox', 'ArtBox'):
            try:
                kind, val = doc.xref_get_key(page.xref, box)
                if kind != 'null':
                    doc.xref_set_key(page.xref, box, 'null')
            except Exception:
                pass
        out = doc.tobytes(garbage=3, deflate=True, no_new_id=True)
    finally:
        doc.close()
    return out


def export_pdf_embed(fig, req, out_path, dpi_pdf, target_w_pt=None):
    data = _savefig_bytes(fig, 'pdf', dpi_pdf)
    data = _pdf_strip_extgstate(data)
    if target_w_pt:
        data = _pdf_pad_page(data, target_w_pt)
    try:
        data = _clamp_pdf_widths(data, float(req.get('min_line_width_pt') or 0.0))
    except Exception:
        pass
    Path(out_path).write_bytes(data)
    return data


def _eps_pad_page(data, target_w_pt):
    # Widen the EPS page box to the exact requested width, paint an opaque
    # white page, then translate the original tight artwork to be centred.
    txt = data.decode('latin-1')
    m = re.search(r'^%%HiResBoundingBox:\s*([-0-9.eE]+)\s+([-0-9.eE]+)\s+([-0-9.eE]+)\s+([-0-9.eE]+)\s*$', txt, re.M)
    if m:
        x0, y0, x1, y1 = [float(v) for v in m.groups()]
        W, H = x1 - x0, y1 - y0
    else:
        m2 = re.search(r'^%%BoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s*$', txt, re.M)
        if not m2:
            return data
        x0, y0, x1, y1 = [float(v) for v in m2.groups()]
        W, H = x1 - x0, y1 - y0
    tw = float(target_w_pt) if target_w_pt else W
    dx = (tw - W) / 2.0
    txt = re.sub(r'^%%HiResBoundingBox:.*$', lambda _m: '%%HiResBoundingBox: 0 0 ' + _fmt(tw, 4) + ' ' + _fmt(H, 4), txt, count=1, flags=re.M)
    txt = re.sub(r'^%%BoundingBox:.*$', lambda _m: '%%BoundingBox: 0 0 ' + str(int(math.ceil(tw - 1e-6))) + ' ' + str(int(math.ceil(H - 1e-6))), txt, count=1, flags=re.M)
    if not re.search(r'^%%Pages:', txt, re.M):
        txt = re.sub(r'^(%%BoundingBox:.*)$', lambda _m: '%%Pages: 1' + chr(10) + _m.group(1), txt, count=1, flags=re.M)
    ep = txt.find('%%EndProlog')
    if ep >= 0:
        nl = txt.find('\n', ep)
        pos = (nl + 1) if nl >= 0 else len(txt)
        block = ('gsave\n1 setgray\nnewpath\n0 0 moveto\n' + _fmt(tw, 4) + ' 0 lineto\n' + _fmt(tw, 4) + ' ' + _fmt(H, 4) + ' lineto\n0 ' + _fmt(H, 4) + ' lineto\nclosepath\nfill\ngrestore\ngsave\n' + _fmt(dx, 4) + ' 0 translate\n')
        txt = txt[:pos] + block + txt[pos:]
        tail = '\nend\nshowpage'
        k = txt.rfind(tail)
        if k >= 0:
            txt = txt[:k] + '\ngrestore' + txt[k:]
        else:
            txt = txt + '\ngrestore\n'
    return txt.encode('latin-1')


def export_eps_embed(fig, req, out_path, dpi_pdf, target_w_pt=None):
    data = _savefig_bytes(fig, 'eps', dpi_pdf)
    if target_w_pt:
        data = _eps_pad_page(data, target_w_pt)
    try:
        data = _eps_clamp_widths(data, float(req.get('min_line_width_pt') or 0.0))
    except Exception:
        pass
    Path(out_path).write_bytes(data)
    return data


def _mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def _mat_pt(m, x, y):
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def _parse_transform(text):
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not text:
        return m
    for name, args in re.findall(r'([A-Za-z]+)\s*\(([^)]*)\)', text):
        vals = [float(v) for v in re.findall(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', args)]
        t = None
        if name == 'matrix' and len(vals) >= 6:
            t = tuple(vals[:6])
        elif name == 'translate' and vals:
            t = (1.0, 0.0, 0.0, 1.0, vals[0], vals[1] if len(vals) > 1 else 0.0)
        elif name == 'scale' and vals:
            sx = vals[0]
            sy = vals[1] if len(vals) > 1 else sx
            t = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == 'rotate' and vals:
            ang = math.radians(vals[0])
            ca, sa = math.cos(ang), math.sin(ang)
            rot = (ca, sa, -sa, ca, 0.0, 0.0)
            if len(vals) >= 3:
                cx, cy = vals[1], vals[2]
                t = _mat_mul(_mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), rot), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            else:
                t = rot
        elif name == 'skewX' and vals:
            t = (1.0, 0.0, math.tan(math.radians(vals[0])), 1.0, 0.0, 0.0)
        elif name == 'skewY' and vals:
            t = (1.0, math.tan(math.radians(vals[0])), 0.0, 1.0, 0.0, 0.0)
        if t is not None:
            m = _mat_mul(m, t)
    return m


def _parse_color(text):
    # '#rgb' / '#rrggbb' / 'rgb(r,g,b)' / colour name -> (r, g, b) or None.
    if text is None:
        return None
    s = str(text).strip()
    low = s.lower()
    if low in ('', 'none', 'transparent') or low.startswith('url('):
        return None
    if s.startswith('#'):
        h = s[1:]
        try:
            if len(h) == 3:
                return tuple(int(ch * 2, 16) / 255.0 for ch in h)
            if len(h) >= 6:
                return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
        except ValueError:
            return None
        return None
    if low.startswith('rgb') and '(' in s:
        nums = re.findall(r'[-+]?\d*\.?\d+%?', s[s.find('(') + 1:s.rfind(')')])
        vals = []
        for tk in nums[:3]:
            if tk.endswith('%'):
                vals.append(float(tk[:-1]) / 100.0)
            else:
                vals.append(float(tk) / 255.0)
        if len(vals) == 3:
            return tuple(min(max(v, 0.0), 1.0) for v in vals)
        return None
    try:
        c = mcolors.to_rgb(s)
        return (float(c[0]), float(c[1]), float(c[2]))
    except Exception:
        return None


_PATH_TOK = re.compile(r'[MmZzLlHhVvCcSsQqTtAa]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


def _arc_to_cubics(x0, y0, rx, ry, phi_deg, large, sweep, x, y):
    if rx == 0 or ry == 0 or (x0 == x and y0 == y):
        return [('L', x, y)]
    rx = abs(rx)
    ry = abs(ry)
    phi = math.radians(phi_deg % 360.0)
    cp, sp = math.cos(phi), math.sin(phi)
    dx2 = (x0 - x) / 2.0
    dy2 = (y0 - y) / 2.0
    x1p = cp * dx2 + sp * dy2
    y1p = -sp * dx2 + cp * dy2
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den > 0 else 0.0
    if bool(large) == bool(sweep):
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x0 + x) / 2.0
    cy = sp * cxp + cp * cyp + (y0 + y) / 2.0

    def ang(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    ux = (x1p - cxp) / rx
    uy = (y1p - cyp) / ry
    vx = (-x1p - cxp) / rx
    vy = (-y1p - cyp) / ry
    theta1 = ang(1.0, 0.0, ux, uy)
    dtheta = ang(ux, uy, vx, vy)
    if not sweep and dtheta > 0:
        dtheta -= 2.0 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2.0 * math.pi
    nseg = max(1, int(math.ceil(abs(dtheta) / (math.pi / 2.0) - 1e-9)))
    delta = dtheta / nseg
    k = (4.0 / 3.0) * math.tan(delta / 4.0)

    def mp(px, py):
        ex = rx * px
        ey = ry * py
        return (cx + cp * ex - sp * ey, cy + sp * ex + cp * ey)

    segs = []
    for i in range(nseg):
        a1 = theta1 + i * delta
        a2 = a1 + delta
        c1, s1 = math.cos(a1), math.sin(a1)
        c2, s2 = math.cos(a2), math.sin(a2)
        p1 = mp(c1 - k * s1, s1 + k * c1)
        p2 = mp(c2 + k * s2, s2 - k * c2)
        pe = mp(c2, s2)
        segs.append(('C', p1[0], p1[1], p2[0], p2[1], pe[0], pe[1]))
    return segs


def _parse_path_d(d):
    # Parse SVG path data into absolute M/L/C/Z ops in local coordinates.
    toks = _PATH_TOK.findall(d or '')
    out = []
    i = 0
    n = len(toks)
    cmd = ''
    cx = cy = sx = sy = 0.0
    pcx = pcy = None
    last = ''

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < n:
        tk = toks[i]
        if len(tk) == 1 and tk.isalpha():
            cmd = tk
            i += 1
            if cmd in 'Zz':
                out.append(('Z',))
                cx, cy = sx, sy
                pcx = pcy = None
                last = 'Z'
                continue
        if not cmd:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        if c == 'M':
            x = num()
            y = num()
            if rel:
                x += cx
                y += cy
            out.append(('M', x, y))
            cx, cy = x, y
            sx, sy = x, y
            pcx = pcy = None
            last = 'M'
            cmd = 'l' if rel else 'L'
        elif c == 'L':
            x = num()
            y = num()
            if rel:
                x += cx
                y += cy
            out.append(('L', x, y))
            cx, cy = x, y
            pcx = pcy = None
            last = 'L'
        elif c == 'H':
            x = num()
            if rel:
                x += cx
            out.append(('L', x, cy))
            cx = x
            pcx = pcy = None
            last = 'L'
        elif c == 'V':
            y = num()
            if rel:
                y += cy
            out.append(('L', cx, y))
            cy = y
            pcx = pcy = None
            last = 'L'
        elif c == 'C':
            x1 = num(); y1 = num(); x2 = num(); y2 = num(); x = num(); y = num()
            if rel:
                x1 += cx; y1 += cy; x2 += cx; y2 += cy; x += cx; y += cy
            out.append(('C', x1, y1, x2, y2, x, y))
            pcx, pcy = x2, y2
            cx, cy = x, y
            last = 'C'
        elif c == 'S':
            x2 = num(); y2 = num(); x = num(); y = num()
            if rel:
                x2 += cx; y2 += cy; x += cx; y += cy
            if last == 'C' and pcx is not None:
                x1 = 2.0 * cx - pcx
                y1 = 2.0 * cy - pcy
            else:
                x1, y1 = cx, cy
            out.append(('C', x1, y1, x2, y2, x, y))
            pcx, pcy = x2, y2
            cx, cy = x, y
            last = 'C'
        elif c in ('Q', 'T'):
            if c == 'Q':
                qx = num(); qy = num(); x = num(); y = num()
                if rel:
                    qx += cx; qy += cy; x += cx; y += cy
            else:
                x = num(); y = num()
                if rel:
                    x += cx; y += cy
                if last == 'Q' and pcx is not None:
                    qx = 2.0 * cx - pcx
                    qy = 2.0 * cy - pcy
                else:
                    qx, qy = cx, cy
            x1 = cx + (2.0 / 3.0) * (qx - cx)
            y1 = cy + (2.0 / 3.0) * (qy - cy)
            x2 = x + (2.0 / 3.0) * (qx - x)
            y2 = y + (2.0 / 3.0) * (qy - y)
            out.append(('C', x1, y1, x2, y2, x, y))
            pcx, pcy = qx, qy
            cx, cy = x, y
            last = 'Q'
        elif c == 'A':
            rx = num(); ry = num(); rot = num(); large = num(); sweep = num(); x = num(); y = num()
            if rel:
                x += cx; y += cy
            out.extend(_arc_to_cubics(cx, cy, rx, ry, rot, large, sweep, x, y))
            cx, cy = x, y
            pcx = pcy = None
            last = 'A'
        else:
            i += 1
    return out


def _transform_ops(ops, m):
    if m == (1.0, 0.0, 0.0, 1.0, 0.0, 0.0):
        return list(ops)
    out = []
    for op in ops:
        t = op[0]
        if t == 'Z':
            out.append(op)
        elif t in ('M', 'L'):
            x, y = _mat_pt(m, op[1], op[2])
            out.append((t, x, y))
        elif t == 'C':
            x1, y1 = _mat_pt(m, op[1], op[2])
            x2, y2 = _mat_pt(m, op[3], op[4])
            x, y = _mat_pt(m, op[5], op[6])
            out.append(('C', x1, y1, x2, y2, x, y))
    return out


_XLINK_HREF = '{http://www.w3.org/1999/xlink}href'
_IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_NUM = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'


def _tag(el):
    t = el.tag
    if isinstance(t, str) and '}' in t:
        return t.split('}', 1)[1]
    return t if isinstance(t, str) else ''


def _num_attr(el, name, default=None):
    v = el.get(name)
    if v is None:
        return default
    m = re.search(_NUM, str(v))
    if not m:
        return default
    try:
        return float(m.group(0))
    except Exception:
        return default


def _len_attr(el, name):
    v = el.get(name)
    if v is None:
        return None
    s = str(v).strip()
    m = re.search(_NUM, s)
    if not m:
        return None
    val = float(m.group(0))
    tail = s[m.end():].strip().lower()
    if tail.startswith('mm'):
        val *= 72.0 / 25.4
    elif tail.startswith('cm'):
        val *= 72.0 / 2.54
    elif tail.startswith('in'):
        val *= 72.0
    elif tail.startswith('px'):
        val *= 0.75
    return val


def _root_box(root):
    vb = root.get('viewBox')
    w = _len_attr(root, 'width')
    h = _len_attr(root, 'height')
    if vb:
        parts = re.findall(_NUM, vb)
        if len(parts) == 4:
            vx, vy, vw, vh = [float(p) for p in parts]
            if not w or not h:
                w = w or vw
                h = h or vh
            sx = (w / vw) if vw else 1.0
            sy = (h / vh) if vh else 1.0
            return w, h, (sx, 0.0, 0.0, sy, -vx * sx, -vy * sy)
    if not w:
        w = 595.276
    if not h:
        h = 841.89
    return w, h, _IDENTITY


def _sub_style(style, el):
    s = dict(style)
    for k, name in (('fill', 'fill'), ('stroke', 'stroke'), ('fill-rule', 'fill-rule')):
        v = el.get(name)
        if v is not None:
            s[k] = v.strip() if k == 'fill-rule' else v
    sw = el.get('stroke-width')
    if sw is not None:
        m = re.search(_NUM, sw)
        if m:
            s['stroke-width'] = float(m.group(0))
    lc = el.get('stroke-linecap')
    if lc is not None:
        s['cap'] = {'butt': 0, 'round': 1, 'square': 2}.get(lc.strip().lower(), 0)
    lj = el.get('stroke-linejoin')
    if lj is not None:
        s['join'] = {'miter': 0, 'round': 1, 'bevel': 2}.get(lj.strip().lower(), 0)
    ml = el.get('stroke-miterlimit')
    if ml is not None:
        m = re.search(_NUM, ml)
        if m:
            s['miter'] = float(m.group(0))
    da = el.get('stroke-dasharray')
    if da is not None:
        d = str(da).strip()
        if d.lower() in ('', 'none'):
            s['dash'] = []
        else:
            vals = [float(v) for v in re.findall(_NUM, d)]
            s['dash'] = vals if (vals and len(vals) % 2 == 0) else []
    do = el.get('stroke-dashoffset')
    if do is not None:
        m = re.search(_NUM, do)
        if m:
            s['dash_phase'] = float(m.group(0))
    fo = el.get('fill-opacity')
    if fo is not None:
        m = re.search(_NUM, fo)
        if m:
            s['fill-alpha'] = float(m.group(0))
    so = el.get('stroke-opacity')
    if so is not None:
        m = re.search(_NUM, so)
        if m:
            s['stroke-alpha'] = float(m.group(0))
    op = el.get('opacity')
    if op is not None:
        m = re.search(_NUM, op)
        if m:
            o = float(m.group(0))
            s['fill-alpha'] = s['fill-alpha'] * o
            s['stroke-alpha'] = s['stroke-alpha'] * o
    st = el.get('style')
    if st:
        for part in st.split(';'):
            if ':' not in part:
                continue
            k, v = part.split(':', 1)
            k = k.strip().lower()
            v = v.strip()
            m = re.search(_NUM, v)
            if k == 'fill':
                s['fill'] = v
            elif k == 'stroke':
                s['stroke'] = v
            elif k == 'fill-rule':
                s['fill-rule'] = v.lower()
            elif k == 'stroke-width' and m:
                s['stroke-width'] = float(m.group(0))
            elif k == 'fill-opacity' and m:
                s['fill-alpha'] = float(m.group(0))
            elif k == 'stroke-opacity' and m:
                s['stroke-alpha'] = float(m.group(0))
            elif k == 'opacity' and m:
                s['fill-alpha'] *= float(m.group(0))
                s['stroke-alpha'] *= float(m.group(0))
            elif k == 'stroke-linecap':
                s['cap'] = {'butt': 0, 'round': 1, 'square': 2}.get(v.lower(), 0)
            elif k == 'stroke-linejoin':
                s['join'] = {'miter': 0, 'round': 1, 'bevel': 2}.get(v.lower(), 0)
    return s


def _default_style():
    return {'fill': '#000000', 'stroke': 'none', 'stroke-width': 1.0, 'cap': 0, 'join': 0,
            'miter': 10.0, 'dash': [], 'dash_phase': 0.0, 'fill-alpha': 1.0,
            'stroke-alpha': 1.0, 'fill-rule': 'nonzero'}


def _svg_ops_bounds(ops):
    xs = []
    ys = []
    for op in ops:
        t = op[0]
        if t in ('M', 'L'):
            xs.append(float(op[1]))
            ys.append(float(op[2]))
        elif t == 'C':
            xs.extend([float(op[1]), float(op[3]), float(op[5])])
            ys.extend([float(op[2]), float(op[4]), float(op[6])])
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _parse_svg_scene(svg_text):
    # Convert MuPDF SVG output (text_as_path=True) into a flat display list.
    import xml.etree.ElementTree as ET
    txt = svg_text
    if '<!DOCTYPE' in txt:
        a = txt.find('<!DOCTYPE')
        b = txt.find('>', a)
        if b > a:
            txt = txt[:a] + txt[b + 1:]
    root = ET.fromstring(txt.encode('utf8'))
    W, H, base = _root_box(root)
    defs = {}
    for el in root.iter():
        eid = el.get('id')
        if eid and el is not root:
            defs[eid] = el
    scene = {'width': float(W), 'height': float(H), 'items': [], 'allow_alpha': False}
    items = scene['items']
    style0 = _default_style()

    def clip_ops_for(el, ctm):
        ref = el.get('clip-path')
        if not ref or 'url(' not in ref:
            return None
        i = ref.find('#')
        j = ref.find(')', i)
        cid = ref[i + 1:j].strip() if i >= 0 else ''
        cp = defs.get(cid)
        if cp is None:
            return None
        ops = []
        evenodd = False
        for ch in list(cp):
            if _tag(ch) != 'path':
                continue
            cm = _mat_mul(ctm, _parse_transform(ch.get('transform')))
            try:
                ops.extend(_transform_ops(_parse_path_d(ch.get('d') or ''), cm))
            except Exception:
                continue
            fr = ch.get('clip-rule') or cp.get('clip-rule')
            if fr and fr.strip().lower() == 'evenodd':
                evenodd = True
        if not ops:
            return None
        return (ops, evenodd)

    def emit_ops(ops, s, ctm):
        if not ops:
            return
        fill = _parse_color(s['fill'])
        stroke = _parse_color(s['stroke'])
        fa = min(max(float(s['fill-alpha']), 0.0), 1.0)
        sa = min(max(float(s['stroke-alpha']), 0.0), 1.0)
        sw = float(s['stroke-width'])
        if fill is None or fa <= 0.0:
            fill = None
        if stroke is None or sa <= 0.0 or sw <= 0.0:
            stroke = None
        if fill is None and stroke is None:
            return
        a, b, c, d, e, f = ctm
        scale = math.sqrt(abs(a * d - b * c)) or 1.0
        item = {'kind': 'path', 'ops': ops, 'fill': fill, 'stroke': stroke,
                'fill_alpha': fa, 'stroke_alpha': sa, 'evenodd': s['fill-rule'] == 'evenodd'}
        if stroke is not None:
            item['width'] = sw * scale
            item['cap'] = int(s['cap'])
            item['join'] = int(s['join'])
            item['miter'] = float(s['miter'])
            item['dash'] = [float(v) * scale for v in s['dash']]
            item['dash_phase'] = float(s['dash_phase']) * scale
        items.append(item)

    def emit_image(el, ctm):
        href = el.get(_XLINK_HREF) or el.get('href') or ''
        if not href.startswith('data:'):
            return
        try:
            raw = base64.b64decode(href.split(',', 1)[1])
            pil = Image.open(io.BytesIO(raw))
            pil.load()
            rgba = np.asarray(pil.convert('RGBA'), dtype=np.uint8)
        except Exception:
            return
        x = _num_attr(el, 'x', 0.0) or 0.0
        y = _num_attr(el, 'y', 0.0) or 0.0
        w = _num_attr(el, 'width', 0.0) or 0.0
        h = _num_attr(el, 'height', 0.0) or 0.0
        if w <= 0 or h <= 0:
            h, w = float(rgba.shape[0]), float(rgba.shape[1])
        m_svg = _mat_mul(ctm, (w, 0.0, 0.0, h, x, y))
        items.append({'kind': 'image', 'matrix': m_svg, 'rgba': rgba})

    pattern_cache = {}

    def tile_items(pat_id):
        if pat_id in pattern_cache:
            return pattern_cache[pat_id]
        pat = defs.get(pat_id)
        out_items = []
        if pat is not None:
            def rec(el, ctm, style, depth):
                if depth > 24:
                    return
                tag = _tag(el)
                if tag in ('defs', 'clipPath', 'mask', 'pattern', 'metadata',
                           'title', 'desc', 'style', 'marker'):
                    return
                local = _mat_mul(ctm, _parse_transform(el.get('transform')))
                s = _sub_style(style, el)
                if tag == 'use':
                    href = el.get(_XLINK_HREF) or el.get('href') or ''
                    ref = defs.get(href[1:]) if href.startswith('#') else None
                    if ref is not None and depth < 24:
                        ux = _num_attr(el, 'x', 0.0) or 0.0
                        uy = _num_attr(el, 'y', 0.0) or 0.0
                        um = local
                        if ux or uy:
                            um = _mat_mul(local, (1.0, 0.0, 0.0, 1.0, ux, uy))
                        rec(ref, um, s, depth + 1)
                    return
                if tag == 'path':
                    try:
                        ops = _parse_path_d(el.get('d') or '')
                    except Exception:
                        ops = []
                    if ops:
                        out_items.append((ops, s, local))
                elif tag == 'rect':
                    x = _num_attr(el, 'x', 0.0) or 0.0
                    y = _num_attr(el, 'y', 0.0) or 0.0
                    w = _num_attr(el, 'width', 0.0) or 0.0
                    h = _num_attr(el, 'height', 0.0) or 0.0
                    if w > 0 and h > 0:
                        ops = [('M', x, y), ('L', x + w, y),
                               ('L', x + w, y + h), ('L', x, y + h), ('Z',)]
                        out_items.append((ops, s, local))
                elif tag in ('polygon', 'polyline'):
                    pts = [float(v) for v in re.findall(_NUM, el.get('points') or '')]
                    if len(pts) >= 4:
                        ops = [('M', pts[0], pts[1])]
                        for i in range(2, len(pts) - 1, 2):
                            ops.append(('L', pts[i], pts[i + 1]))
                        if tag == 'polygon':
                            ops.append(('Z',))
                        out_items.append((ops, s, local))
                elif tag == 'line':
                    x1 = _num_attr(el, 'x1', 0.0) or 0.0
                    y1 = _num_attr(el, 'y1', 0.0) or 0.0
                    x2 = _num_attr(el, 'x2', 0.0) or 0.0
                    y2 = _num_attr(el, 'y2', 0.0) or 0.0
                    out_items.append(([('M', x1, y1), ('L', x2, y2)], s, local))
                if tag not in ('use', 'image'):
                    for ch in list(el):
                        rec(ch, local, s, depth + 1)
            for ch in list(pat):
                rec(ch, _IDENTITY, style0, 1)
        pattern_cache[pat_id] = out_items
        return out_items

    def emit_shape(raw_ops, s, ctm):
        shape_ops = _transform_ops(raw_ops, ctm)
        fill_ref = str(s.get('fill') or '')
        mref = re.search(r'url\(\s*#([^)]+)\)', fill_ref)
        pat = defs.get(mref.group(1).strip()) if mref else None
        if pat is None or _tag(pat) != 'pattern':
            emit_ops(shape_ops, s, ctm)
            return
        tw = _num_attr(pat, 'width', 0.0) or 0.0
        th = _num_attr(pat, 'height', 0.0) or 0.0
        tiles = tile_items(mref.group(1).strip())
        bbox = _svg_ops_bounds(raw_ops)
        if tw <= 0 or th <= 0 or not tiles or bbox is None:
            s2 = dict(s)
            s2['fill'] = 'none'
            emit_ops(shape_ops, s2, ctm)
            return
        minx, miny, maxx, maxy = bbox
        px = _num_attr(pat, 'x', 0.0) or 0.0
        py = _num_attr(pat, 'y', 0.0) or 0.0
        k0 = int(math.floor((minx - px) / tw)) - 1
        k1 = int(math.floor((maxx - px) / tw)) + 1
        m0 = int(math.floor((miny - py) / th)) - 1
        m1 = int(math.floor((maxy - py) / th)) + 1
        cells = []
        for k in range(k0, k1 + 1):
            for mm in range(m0, m1 + 1):
                cells.append((px + k * tw, py + mm * th))
        if len(cells) <= 6000:
            items.append({'kind': 'clip', 'ops': shape_ops,
                          'evenodd': s.get('fill-rule') == 'evenodd'})
            for ox, oy in cells:
                base = _mat_mul(ctm, (1.0, 0.0, 0.0, 1.0, ox, oy))
                for t_raw, t_style, t_ctm in tiles:
                    cm = _mat_mul(base, t_ctm)
                    try:
                        tops = _transform_ops(t_raw, cm)
                    except Exception:
                        continue
                    emit_ops(tops, t_style, cm)
            items.append({'kind': 'clip_end'})
            if s.get('stroke') and _parse_color(s.get('stroke')) is not None:
                s3 = dict(s)
                s3['fill'] = 'none'
                emit_ops(shape_ops, s3, ctm)
            return
        # Very large pattern area: fall back to the tile's solid fill colour.
        solid = None
        for _r, ts, _c in tiles:
            if _parse_color(ts.get('fill')) is not None:
                solid = ts.get('fill')
                break
        if solid is not None:
            s4 = dict(s)
            s4['fill'] = solid
            emit_ops(shape_ops, s4, ctm)
        if s.get('stroke') and _parse_color(s.get('stroke')) is not None:
            s5 = dict(s)
            s5['fill'] = 'none'
            emit_ops(shape_ops, s5, ctm)

    def emit_path(el, ctm, style):
        try:
            ops = _parse_path_d(el.get('d') or '')
        except Exception:
            return
        emit_shape(ops, _sub_style(style, el), ctm)

    def walk(el, ctm, style, depth=0, allow_symbol=False):
        if depth > 64:
            return
        tag = _tag(el)
        if tag in ('defs', 'clipPath', 'mask', 'pattern', 'metadata', 'title', 'desc', 'style', 'marker'):
            return
        if tag == 'symbol' and not allow_symbol:
            return
        local = _mat_mul(ctm, _parse_transform(el.get('transform')))
        clip = clip_ops_for(el, local)
        if clip is not None:
            items.append({'kind': 'clip', 'ops': clip[0], 'evenodd': clip[1]})
        if tag == 'path':
            emit_path(el, local, style)
        elif tag == 'rect':
            x = _num_attr(el, 'x', 0.0) or 0.0
            y = _num_attr(el, 'y', 0.0) or 0.0
            w = _num_attr(el, 'width', 0.0) or 0.0
            h = _num_attr(el, 'height', 0.0) or 0.0
            if w > 0 and h > 0:
                ops = [('M', x, y), ('L', x + w, y), ('L', x + w, y + h), ('L', x, y + h), ('Z',)]
                emit_shape(ops, _sub_style(style, el), local)
        elif tag in ('polygon', 'polyline'):
            pts = [float(v) for v in re.findall(_NUM, el.get('points') or '')]
            if len(pts) >= 4:
                ops = [('M', pts[0], pts[1])]
                for i in range(2, len(pts) - 1, 2):
                    ops.append(('L', pts[i], pts[i + 1]))
                if tag == 'polygon':
                    ops.append(('Z',))
                emit_shape(ops, _sub_style(style, el), local)
        elif tag == 'line':
            x1 = _num_attr(el, 'x1', 0.0) or 0.0
            y1 = _num_attr(el, 'y1', 0.0) or 0.0
            x2 = _num_attr(el, 'x2', 0.0) or 0.0
            y2 = _num_attr(el, 'y2', 0.0) or 0.0
            emit_shape([('M', x1, y1), ('L', x2, y2)], _sub_style(style, el), local)
        elif tag == 'use':
            href = el.get(_XLINK_HREF) or el.get('href') or ''
            ref = defs.get(href[1:]) if href.startswith('#') else None
            if ref is not None:
                ux = _num_attr(el, 'x', 0.0) or 0.0
                uy = _num_attr(el, 'y', 0.0) or 0.0
                um = local
                if ux or uy:
                    um = _mat_mul(local, (1.0, 0.0, 0.0, 1.0, ux, uy))
                walk(ref, um, _sub_style(style, el), depth + 1, True)
        elif tag == 'image':
            emit_image(el, local)
        else:
            style = _sub_style(style, el)
        if tag not in ('use', 'image'):
            for ch in list(el):
                walk(ch, local, style, depth + 1)
        if clip is not None:
            items.append({'kind': 'clip_end'})

    walk(root, base, style0)
    return scene


def _fmt(v, nd=3):
    v = round(float(v), nd)
    if v == 0:
        return '0'
    s = ('%.' + str(nd) + 'f') % v
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def _pdf_path_ops(ops):
    parts = []
    for op in ops:
        t = op[0]
        if t == 'M':
            parts.append(_fmt(op[1]) + ' ' + _fmt(op[2]) + ' m')
        elif t == 'L':
            parts.append(_fmt(op[1]) + ' ' + _fmt(op[2]) + ' l')
        elif t == 'C':
            parts.append(' '.join(_fmt(v) for v in op[1:7]) + ' c')
        elif t == 'Z':
            parts.append('h')
    return '\n'.join(parts)


def write_vector_pdf(scene, allow_alpha=False, page_w=None, offset_x=None, min_lw=0.0):
    # Minimal deterministic PDF 1.4 writer for a parsed SVG scene. The leading
    # matrix flips the y-down scene coordinates into PDF page space.
    W = float(scene['width'])
    H = float(scene['height'])
    pw = float(page_w) if page_w else W
    dx = ((pw - W) / 2.0) if offset_x is None else float(offset_x)
    body = ['q 1 0 0 -1 0 ' + _fmt(H) + ' cm']
    if page_w:
        body.append('q 1 g 0 0 ' + _fmt(pw, 4) + ' ' + _fmt(H, 4) + ' re f Q')
        body.append('q 1 0 0 1 ' + _fmt(dx, 4) + ' 0 cm')
    gs_defs = []
    img_entries = []
    for it in scene['items']:
        k = it['kind']
        if k == 'clip':
            body.append('q')
            body.append(_pdf_path_ops(it['ops']))
            body.append('W* n' if it.get('evenodd') else 'W n')
        elif k == 'clip_end':
            body.append('Q')
        elif k == 'path':
            fill = it.get('fill')
            stroke = it.get('stroke')
            fa = min(max(float(it.get('fill_alpha', 1.0)), 0.0), 1.0)
            sa = min(max(float(it.get('stroke_alpha', 1.0)), 0.0), 1.0)
            if fill is not None and fa <= 0.0:
                fill = None
            if stroke is not None and sa <= 0.0:
                stroke = None
            if not allow_alpha:
                if fill is not None and fa < 0.999:
                    fill = tuple(float(v) * fa + (1.0 - fa) for v in fill[:3]) + (1.0,)
                if stroke is not None and sa < 0.999:
                    stroke = tuple(float(v) * sa + (1.0 - sa) for v in stroke[:3]) + (1.0,)
                fa = 1.0
                sa = 1.0
            if fill is None and stroke is None:
                continue
            inner = []
            if fa < 0.999 or sa < 0.999:
                name = 'GS%d' % (len(gs_defs) + 1)
                gs_defs.append('/' + name + ' << /Type /ExtGState /ca ' + _fmt(fa) + ' /CA ' + _fmt(sa) + ' >>')
                inner.append('/' + name + ' gs')
            if fill is not None:
                inner.append(' '.join(_fmt(v) for v in fill[:3]) + ' rg')
            if stroke is not None:
                inner.append(' '.join(_fmt(v) for v in stroke[:3]) + ' RG')
                inner.append(_fmt(max(float(it.get('width', 1.0)), float(min_lw or 0.0))) + ' w')
                inner.append('%d J' % int(it.get('cap', 0)))
                inner.append('%d j' % int(it.get('join', 0)))
                inner.append(_fmt(it.get('miter', 10.0)) + ' M')
                dash = it.get('dash') or []
                if dash:
                    inner.append('[' + ' '.join(_fmt(v) for v in dash) + '] ' + _fmt(it.get('dash_phase', 0.0)) + ' d')
                else:
                    inner.append('[] 0 d')
            inner.append(_pdf_path_ops(it['ops']))
            if fill is not None and stroke is not None:
                inner.append('B*' if it.get('evenodd') else 'B')
            elif fill is not None:
                inner.append('f*' if it.get('evenodd') else 'f')
            else:
                inner.append('S')
            body.append('q\n' + '\n'.join(inner) + '\nQ')
        elif k == 'image':
            rgba = it['rgba']
            h, w = int(rgba.shape[0]), int(rgba.shape[1])
            alpha = rgba[:, :, 3]
            rgb = rgba[:, :, :3]
            amin = int(alpha.min()) if alpha.size else 255
            keep_a = bool(allow_alpha and amin < 255)
            if (not keep_a) and amin < 255:
                af = alpha.astype(np.float32)[:, :, None] / 255.0
                rgb = np.clip(rgb.astype(np.float32) * af + 255.0 * (1.0 - af) + 0.5, 0.0, 255.0).astype(np.uint8)
            name = 'Im%d' % (len(img_entries) + 1)
            img_entries.append({'name': name, 'rgb': rgb, 'alpha': (alpha if keep_a else None), 'matrix': it['matrix']})
            a, b, c, d, e, f = it['matrix']
            m = (a, b, -c, -d, c + e, d + f)
            body.append('q\n' + ' '.join(_fmt(v) for v in m) + ' cm\n/' + name + ' Do\nQ')
    body.append('Q')
    if page_w:
        body.append('Q')
    content = zlib.compress('\n'.join(body).encode('latin-1'), 9)
    objs = {}
    next_no = 5
    xobj_names = []
    for ent in img_entries:
        img_no = next_no
        next_no += 1
        rgb = np.ascontiguousarray(ent['rgb'])
        rgb_bytes = zlib.compress(rgb.tobytes(), 9)
        h, w = int(rgb.shape[0]), int(rgb.shape[1])
        sm_no = None
        if ent['alpha'] is not None:
            sm_no = next_no
            next_no += 1
        d = '<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode' % (w, h)
        if sm_no is not None:
            d += ' /SMask %d 0 R' % sm_no
        d += ' /Length %d >>\nstream\n' % len(rgb_bytes)
        objs[img_no] = d.encode('latin-1') + rgb_bytes + b'\nendstream'
        if sm_no is not None:
            a_bytes = zlib.compress(np.ascontiguousarray(ent['alpha']).tobytes(), 9)
            d2 = '<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n' % (w, h, len(a_bytes))
            objs[sm_no] = d2.encode('latin-1') + a_bytes + b'\nendstream'
        xobj_names.append('/' + ent['name'] + ' %d 0 R' % img_no)
    res = ''
    if gs_defs:
        res += '/ExtGState << ' + ' '.join(gs_defs) + ' >> '
    if xobj_names:
        res += '/XObject << ' + ' '.join(xobj_names) + ' >> '
    objs[1] = b'<< /Type /Catalog /Pages 2 0 R >>'
    objs[2] = b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>'
    objs[3] = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' + _fmt(pw, 4) + ' ' + _fmt(H, 4) + '] /Resources << ' + res + '>> /Contents 4 0 R >>').encode('latin-1')
    objs[4] = ('<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(content)).encode('latin-1') + content + b'\nendstream'
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = {}
    for no in sorted(objs):
        offsets[no] = len(out)
        out += ('%d 0 obj\n' % no).encode('latin-1') + objs[no] + b'\nendobj\n'
    xref_pos = len(out)
    max_no = max(objs)
    out += ('xref\n0 %d\n' % (max_no + 1)).encode('latin-1')
    out += b'0000000000 65535 f \n'
    for no in range(1, max_no + 1):
        if no in offsets:
            out += ('%010d 00000 n \n' % offsets[no]).encode('latin-1')
        else:
            out += b'0000000000 65535 f \n'
    out += ('trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (max_no + 1, xref_pos)).encode('latin-1')
    return bytes(out)


def _eps_path_ops(ops):
    parts = ['newpath']
    for op in ops:
        t = op[0]
        if t == 'M':
            parts.append(_fmt(op[1]) + ' ' + _fmt(op[2]) + ' moveto')
        elif t == 'L':
            parts.append(_fmt(op[1]) + ' ' + _fmt(op[2]) + ' lineto')
        elif t == 'C':
            parts.append(' '.join(_fmt(v) for v in op[1:7]) + ' curveto')
        elif t == 'Z':
            parts.append('closepath')
    return '\n'.join(parts)


def _eps_stroke_state(it, min_lw=0.0):
    parts = [_fmt(max(float(it.get('width', 1.0)), float(min_lw or 0.0))) + ' setlinewidth',
             '%d setlinecap' % int(it.get('cap', 0)),
             '%d setlinejoin' % int(it.get('join', 0)),
             _fmt(it.get('miter', 10.0)) + ' setmiterlimit']
    dash = it.get('dash') or []
    if dash:
        parts.append('[' + ' '.join(_fmt(v) for v in dash) + '] ' + _fmt(it.get('dash_phase', 0.0)) + ' setdash')
    else:
        parts.append('[] 0 setdash')
    return ' '.join(parts)


def write_vector_eps(scene, title='artwork', page_w=None, offset_x=None, allow_alpha=False, min_lw=0.0):
    # Deterministic EPSF-3.0 writer for a parsed SVG scene (no fonts, no text).
    W = float(scene['width'])
    H = float(scene['height'])
    pw = float(page_w) if page_w else W
    dx = ((pw - W) / 2.0) if offset_x is None else float(offset_x)
    safe_title = re.sub(r'[^\x20-\x7e]', '?', str(title or 'artwork')).strip()[:120] or 'artwork'
    out = ['%!PS-Adobe-3.0 EPSF-3.0',
           '%%Title: ' + safe_title,
           '%%Creator: graphics-export outline writer',
           '%%BoundingBox: 0 0 ' + str(int(math.ceil(pw - 1e-6))) + ' ' + str(int(math.ceil(H - 1e-6))),
           '%%HiResBoundingBox: 0 0 ' + _fmt(pw, 4) + ' ' + _fmt(H, 4),
           '%%LanguageLevel: 2',
           '%%Pages: 1',
           '%%EndComments',
           '%%Page: 1 1',
           'gsave',
           '1 setgray',
           'newpath',
           '0 0 moveto',
           _fmt(pw, 4) + ' 0 lineto',
           _fmt(pw, 4) + ' ' + _fmt(H, 4) + ' lineto',
           '0 ' + _fmt(H, 4) + ' lineto',
           'closepath',
           'fill',
           _fmt(dx, 4) + ' ' + _fmt(H, 4) + ' translate',
           '1 -1 scale']
    for it in scene['items']:
        k = it['kind']
        if k == 'clip':
            out.append('gsave')
            out.append(_eps_path_ops(it['ops']))
            out.append('eoclip newpath' if it.get('evenodd') else 'clip newpath')
        elif k == 'clip_end':
            out.append('grestore')
        elif k == 'path':
            fill = it.get('fill')
            stroke = it.get('stroke')
            fa = min(max(float(it.get('fill_alpha', 1.0)), 0.0), 1.0)
            sa = min(max(float(it.get('stroke_alpha', 1.0)), 0.0), 1.0)
            if fill is not None and fa <= 0.0:
                fill = None
            if stroke is not None and sa <= 0.0:
                stroke = None
            if fill is not None and fa < 0.999:
                fill = tuple(float(v) * fa + (1.0 - fa) for v in fill[:3]) + (1.0,)
            if stroke is not None and sa < 0.999:
                stroke = tuple(float(v) * sa + (1.0 - sa) for v in stroke[:3]) + (1.0,)
            if fill is None and stroke is None:
                continue
            if fill is not None and stroke is not None:
                out.append('gsave')
                out.append(' '.join(_fmt(v) for v in fill[:3]) + ' setrgbcolor')
                out.append(_eps_path_ops(it['ops']))
                out.append('eofill' if it.get('evenodd') else 'fill')
                out.append('grestore')
                out.append(' '.join(_fmt(v) for v in stroke[:3]) + ' setrgbcolor')
                out.append(_eps_stroke_state(it, min_lw))
                out.append(_eps_path_ops(it['ops']))
                out.append('stroke')
            elif fill is not None:
                out.append(' '.join(_fmt(v) for v in fill[:3]) + ' setrgbcolor')
                out.append(_eps_path_ops(it['ops']))
                out.append('eofill' if it.get('evenodd') else 'fill')
            else:
                out.append(' '.join(_fmt(v) for v in stroke[:3]) + ' setrgbcolor')
                out.append(_eps_stroke_state(it, min_lw))
                out.append(_eps_path_ops(it['ops']))
                out.append('stroke')
        elif k == 'image':
            rgba = it['rgba']
            h, w = int(rgba.shape[0]), int(rgba.shape[1])
            pil = Image.fromarray(rgba)
            bg = Image.new('RGB', pil.size, (255, 255, 255))
            bg.paste(pil, mask=pil.split()[3])
            rgb = np.asarray(bg, dtype=np.uint8)
            a, b, c, d, e, f = it['matrix']
            outer = (a, b, c, d, e, f)
            out.append('gsave')
            out.append('[' + ' '.join(_fmt(v, 4) for v in outer) + '] concat')
            out.append('/DataString %d string def' % w)
            out.append('%d %d 8' % (w, h))
            out.append('[%d 0 0 %d 0 0]' % (w, h))
            out.append('{ currentfile DataString readhexstring pop }')
            out.append('bind false 3 colorimage')
            hex_all = rgb.tobytes().hex()
            step = 128
            for j in range(0, len(hex_all), step):
                out.append(hex_all[j:j + step])
            out.append('grestore')
    out.append('grestore')
    out.append('%%Trailer')
    out.append('%%EOF')
    return ('\n'.join(out) + '\n').encode('latin-1')


def measure_tiff(path):
    im = Image.open(str(path))
    try:
        frames = int(getattr(im, 'n_frames', 1) or 1)
        mode = im.mode
        w_px, h_px = im.size
        info = dict(im.info)
    finally:
        im.close()
    dpi_x = dpi_y = None
    dpi_val = info.get('dpi')
    if isinstance(dpi_val, (tuple, list)) and len(dpi_val) >= 2:
        try:
            dpi_x = float(dpi_val[0])
            dpi_y = float(dpi_val[1])
        except Exception:
            dpi_x = dpi_y = None
    if not dpi_x or not dpi_y:
        try:
            res = info.get('resolution')
            unit = int(info.get('resolution_unit', 2) or 2)
            dpi_x = float(res[0])
            dpi_y = float(res[1])
            if unit == 3:
                dpi_x *= 2.54
                dpi_y *= 2.54
        except Exception:
            dpi_x = dpi_x or 72.0
            dpi_y = dpi_y or 72.0
    comp = info.get('compression')
    comp_map = {'raw': 'none', 'tiff_lzw': 'LZW', 'tiff_adobe_deflate': 'deflate',
                'tiff_deflate': 'deflate', 'packbits': 'PackBits',
                'tiff_packbits': 'PackBits', 'jpeg': 'JPEG', 'tiff_jpeg': 'JPEG'}
    compression = comp_map.get(comp, str(comp) if comp else 'none')
    colors = {'RGB': 'RGB', 'RGBA': 'RGB', 'CMYK': 'CMYK', 'L': 'Grayscale',
              'LA': 'Grayscale', '1': 'Grayscale', 'P': 'RGB', 'PA': 'RGB',
              'I': 'Grayscale', 'I;16': 'Grayscale', 'F': 'Grayscale'}
    has_alpha = mode in ('RGBA', 'LA', 'PA', 'RGBa', 'La') or ('transparency' in info)
    return {'kind': 'TIFF', 'pages': frames, 'mode': mode,
            'color_mode': colors.get(mode, mode), 'has_alpha': bool(has_alpha),
            'dpi_x': dpi_x, 'dpi_y': dpi_y, 'width_px': w_px, 'height_px': h_px,
            'width_mm': w_px / dpi_x * 25.4, 'height_mm': h_px / dpi_y * 25.4,
            'compression': compression}


def _font_embedded(doc, xref, ext):
    if ext and ext.lower() not in ('n/a', 'none', 'unknown', ''):
        return True
    if not xref:
        return False
    try:
        if '/FontFile' in (doc.xref_object(xref) or ''):
            return True
        kind, val = doc.xref_get_key(xref, 'FontDescriptor')
        if kind == 'xref':
            fd = int(str(val).split()[0])
            if '/FontFile' in (doc.xref_object(fd) or ''):
                return True
        kind, val = doc.xref_get_key(xref, 'DescendantFonts')
        if val and str(val) != 'null':
            for tok in re.findall(r'([0-9]+)\s+0\s+R', str(val)):
                cid = int(tok)
                cobj = doc.xref_object(cid) or ''
                if '/FontFile' in cobj:
                    return True
                k2, v2 = doc.xref_get_key(cid, 'FontDescriptor')
                if k2 == 'xref':
                    fd = int(str(v2).split()[0])
                    if '/FontFile' in (doc.xref_object(fd) or ''):
                        return True
    except Exception:
        return False
    return False


def _pdf_measured_font_type(doc, xref, ftype, ext):
    # A Type0 CID font is a wrapper; report the embedded outline program's
    # actual kind (matplotlib pdf.fonttype=42 embeds TrueType under
    # /CIDFontType2 with an Identity-H Type0 parent).  This is measured from
    # the descendant font object, not assumed from the wrapper name.
    if ftype != 'Type0':
        return ftype
    if str(ext).lower() in ('ttf', 'ttc'):
        return 'TrueType'
    try:
        kind, val = doc.xref_get_key(xref, 'DescendantFonts')
        for tok in re.findall(r'([0-9]+)\s+0\s+R', str(val or '')):
            cobj = doc.xref_object(int(tok)) or ''
            if '/CIDFontType2' in cobj:
                return 'TrueType'
            if '/CIDFontType0' in cobj:
                return 'Type1C'
    except Exception:
        pass
    return ftype


def _pdf_fonts(doc, page):
    out = []
    seen = set()
    try:
        items = page.get_fonts(full=True)
    except Exception:
        items = []
    for it in items:
        try:
            xref = int(it[0] or 0)
            ext = str(it[1] or '')
            ftype = str(it[2] or '')
            basefont = str(it[3] or '')
            name = str(it[4] or '')
        except Exception:
            continue
        key = (xref, name)
        if key in seen:
            continue
        seen.add(key)
        out.append({'name': basefont, 'type': _pdf_measured_font_type(doc, xref, ftype, ext),
                    'pdf_type': ftype, 'ext': ext,
                    'embedded': _font_embedded(doc, xref, ext)})
    return out


def _pdf_transparency(doc, page):
    kinds = []
    try:
        for im in page.get_images(full=True):
            if len(im) > 1 and int(im[1] or 0) > 0:
                kinds.append('soft-mask')
                break
    except Exception:
        pass
    names = set()
    try:
        kind, val = doc.xref_get_key(page.xref, 'Resources/ExtGState')
        if kind == 'xref':
            val = doc.xref_object(int(str(val).split()[0]))
        val = str(val or '')
        if val.startswith('<<'):
            for m in re.finditer(r'/([A-Za-z0-9_.+-]+)\s*<<([^<>]*)>>', val):
                body = m.group(2)
                low = False
                for key in ('ca', 'CA'):
                    mm = re.search(r'/' + key + r'\s+([0-9.]+)', body)
                    if mm:
                        try:
                            if float(mm.group(1)) < 0.999:
                                low = True
                        except Exception:
                            pass
                if low:
                    names.add(m.group(1))
    except Exception:
        names = set()
    if names:
        pat = re.compile(rb'/(?:' + b'|'.join(re.escape(n.encode('latin-1')) for n in sorted(names)) + rb')\s+gs\b')
        hit = False
        try:
            for xref in (page.get_contents() or []):
                try:
                    cont = doc.xref_stream(xref) or b''
                except Exception:
                    continue
                if pat.search(cont):
                    hit = True
                    break
        except Exception:
            pass
        if hit:
            kinds.append('alpha-state')
    try:
        kind, val = doc.xref_get_key(page.xref, 'Group')
        if kind != 'null' and val and '/Transparency' in str(val):
            kinds.append('transparency-group')
    except Exception:
        pass
    if not kinds:
        return 'none', []
    return kinds[0], kinds


def measure_pdf(path):
    fitz = _fitz()
    doc = fitz.open('pdf', Path(path).read_bytes())
    out = {'kind': 'PDF', 'pages': 0, 'fonts': [], 'has_text': False, 'text_len': 0,
           'min_line_width_pt': None, 'has_images': False, 'min_image_dpi': None,
           'transparency': 'none', 'transparency_detail': [],
           'width_mm': 0.0, 'height_mm': 0.0}
    try:
        out['pages'] = int(doc.page_count)
        if doc.page_count < 1:
            return out
        page = doc[0]
        out['width_mm'] = float(page.rect.width) * 25.4 / 72.0
        out['height_mm'] = float(page.rect.height) * 25.4 / 72.0
        out['fonts'] = _pdf_fonts(doc, page)
        try:
            txt = page.get_text() or ''
        except Exception:
            txt = ''
        out['text_len'] = len(txt.strip())
        out['has_text'] = out['text_len'] > 0
        widths = []
        try:
            for dr in page.get_drawings():
                t = str(dr.get('type') or '')
                if 's' in t:
                    try:
                        w = float(dr.get('width'))
                    except Exception:
                        w = 0.0
                    widths.append(max(0.0, w))
        except Exception:
            pass
        out['min_line_width_pt'] = min(widths) if widths else None
        dpis = []
        try:
            for img in page.get_images(full=True):
                xref = int(img[0])
                try:
                    rects = page.get_image_rects(xref)
                except Exception:
                    rects = []
                for r in rects:
                    rw = float(r.width)
                    rh = float(r.height)
                    if rw > 0 and rh > 0:
                        d1 = float(img[2]) / (rw / 72.0)
                        d2 = float(img[3]) / (rh / 72.0)
                        dpis.append(min(d1, d2))
        except Exception:
            pass
        if dpis:
            out['has_images'] = True
            out['min_image_dpi'] = min(dpis)
        tr, detail = _pdf_transparency(doc, page)
        out['transparency'] = tr
        out['transparency_detail'] = detail
    finally:
        doc.close()
    return out


def _ps_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return [a1 * a2 + b1 * c2, a1 * b2 + b1 * d2,
            c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2]


def _eps_image_dpis(body):
    # Tiny PostScript scanner: replays gsave/grestore/translate/scale/concat
    # to get the CTM at each image operator, then converts the pixel size of
    # the image mask into an effective resolution.  Procedure bodies in braces
    # (marker defs, DataString reader) are skipped.
    ctm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    stack = []
    nums = []
    arr = None
    last_mat = None
    depth = 0
    dps = []
    tokens = re.findall(r'[\[\]{}]|[^ \t\r\n\[\]{}]+', body)
    for tok in tokens:
        if tok == '{':
            depth += 1
            continue
        if tok == '}':
            if depth > 0:
                depth -= 1
            continue
        if depth > 0:
            continue
        if arr is not None:
            if tok == ']':
                try:
                    mat = [float(x) for x in arr]
                except Exception:
                    mat = None
                if mat is not None and len(mat) == 6:
                    last_mat = mat
                    nums.append(('m', mat))
                arr = None
            else:
                arr.append(tok)
            continue
        if tok == '[':
            arr = []
        elif tok == ']':
            continue
        elif tok == 'gsave':
            stack.append(list(ctm))
            nums = []
        elif tok == 'grestore':
            if stack:
                ctm = stack.pop()
            nums = []
        elif tok == 'translate':
            tx = ty = 0.0
            if len(nums) >= 2 and not isinstance(nums[-1], tuple) and not isinstance(nums[-2], tuple):
                ty = float(nums.pop())
                tx = float(nums.pop())
            ctm = _ps_mul([1.0, 0.0, 0.0, 1.0, tx, ty], ctm)
        elif tok == 'scale':
            sx = sy = 1.0
            if len(nums) >= 2 and not isinstance(nums[-1], tuple) and not isinstance(nums[-2], tuple):
                sy = float(nums.pop())
                sx = float(nums.pop())
            ctm = _ps_mul([sx, 0.0, 0.0, sy, 0.0, 0.0], ctm)
        elif tok == 'concat':
            if nums and isinstance(nums[-1], tuple):
                mat = nums.pop()[1]
                ctm = _ps_mul(mat, ctm)
        elif tok in ('colorimage', 'image', 'imagemask'):
            # The colorimage matrix maps user space -> image space (pixel
            # coordinates).  The image covers the preimage of the pixel
            # rectangle, so map pixel vectors back through the inverse matrix
            # and then through the CTM to get the displayed size in points.
            if last_mat is not None:
                ma, mb, mc, md, me, mf = last_mat
                det = ma * md - mb * mc
                px_w = abs(ma)
                px_h = abs(md)
                if abs(det) > 1e-12 and px_w > 0 and px_h > 0:
                    ux, uy = px_w * md / det, -px_w * mb / det
                    vx, vy = -px_h * mc / det, px_h * ma / det
                    dw = math.hypot(ctm[0] * ux + ctm[2] * uy, ctm[1] * ux + ctm[3] * uy)
                    dh = math.hypot(ctm[0] * vx + ctm[2] * vy, ctm[1] * vx + ctm[3] * vy)
                    if dw > 0 and dh > 0:
                        dps.append(min(px_w * 72.0 / dw, px_h * 72.0 / dh))
            last_mat = None
            nums = []
        else:
            try:
                nums.append(float(tok))
            except Exception:
                pass
    return dps


def measure_eps(path):
    raw = Path(path).read_bytes()
    txt = raw.decode('latin-1')
    out = {'kind': 'EPS', 'pages': 0, 'fonts': [], 'has_text': False, 'text_ops': 0,
           'min_line_width_pt': None, 'has_images': False, 'min_image_dpi': None,
           'transparency': 'none', 'transparency_detail': [],
           'width_mm': 0.0, 'height_mm': 0.0}
    lines = txt.splitlines()
    w = h = None
    bbox = None
    for ln in lines:
        s = ln.strip()
        if s.startswith('%%HiResBoundingBox:') and w is None:
            parts = s.split(':', 1)[1].split()
            if len(parts) == 4:
                try:
                    b = [float(x) for x in parts]
                    w = b[2] - b[0]
                    h = b[3] - b[1]
                except Exception:
                    pass
        elif s.startswith('%%BoundingBox:'):
            parts = s.split(':', 1)[1].split()
            if len(parts) == 4:
                try:
                    bbox = [float(x) for x in parts]
                except Exception:
                    bbox = None
        elif s.startswith('%%Pages:'):
            try:
                out['pages'] = int(float(s.split(':', 1)[1].strip().split()[0]))
            except Exception:
                pass
        elif s.startswith('%%EndComments'):
            break
    if w is None and bbox is not None:
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
    if out['pages'] <= 0:
        head = txt[:60]
        if '%!PS-Adobe' in head and 'EPSF' in head:
            out['pages'] = 1
        elif '\n%%Page:' in txt or txt.startswith('%%Page:'):
            out['pages'] = 1
    if w is not None and h is not None:
        out['width_mm'] = w * 25.4 / 72.0
        out['height_mm'] = h * 25.4 / 72.0
    body = '\n'.join(ln for ln in lines if not ln.lstrip().startswith('%'))
    types = []
    for m in re.finditer(r'/FontType\s+([0-9]+)', body):
        n = int(m.group(1))
        tname = {0: 'Type1', 1: 'Type1', 2: 'MMType1', 3: 'Type3', 42: 'TrueType'}.get(n, 'Type%d' % n)
        if tname not in types:
            types.append(tname)
    has_sfnts = bool(re.search(r'/sfnts\b', body))
    has_fontfile = bool(re.search(r'/FontFile\b', body))
    for tname in types:
        emb = (tname == 'TrueType' and has_sfnts) or (tname in ('Type1', 'MMType1') and has_fontfile)
        out['fonts'].append({'name': tname, 'type': tname, 'ext': '', 'embedded': bool(emb)})
    text_ops = re.findall(r'\b(?:glyphshow|widthshow|awidthshow|xshow|yshow|xyshow|ashow|show)\b', body)
    out['text_ops'] = len(text_ops)
    out['has_text'] = len(text_ops) > 0
    widths = []
    for m in re.finditer(r'([0-9]*\.?[0-9]+)\s+setlinewidth\b', body):
        try:
            v = float(m.group(1))
            if v >= 0:
                widths.append(v)
        except Exception:
            pass
    out['min_line_width_pt'] = min(widths) if widths else None
    if re.search(r'\b(?:colorimage|image)\b', body):
        out['has_images'] = True
        dps = _eps_image_dpis(body)
        if dps:
            out['min_image_dpi'] = min(dps)
    return out


def _outline_scene(fig, dpi_pdf):
    # Native matplotlib PDF -> MuPDF SVG with text converted to paths ->
    # own scene dict (paths / clips / images, zero fonts, zero text).
    pdf_bytes = _savefig_bytes(fig, 'pdf', dpi_pdf)
    try:
        pdf_bytes = _pdf_strip_extgstate(pdf_bytes)
    except Exception:
        pass
    fitz = _fitz()
    doc = fitz.open('pdf', pdf_bytes)
    try:
        svg = doc[0].get_svg_image(text_as_path=True)
    finally:
        doc.close()
    return _parse_svg_scene(svg)


def export_outline(fig, req, fmt, out_path, dpi_pdf, target_w_pt=None):
    scene = _outline_scene(fig, dpi_pdf)
    allow_a = bool(req.get('transparency_allowed'))
    min_lw = float(req.get('min_line_width_pt') or 0.0)
    if fmt == 'PDF':
        data = write_vector_pdf(scene, allow_alpha=allow_a, page_w=target_w_pt, min_lw=min_lw)
        try:
            data = _clamp_pdf_widths(data, min_lw)
        except Exception:
            pass
    else:
        data = write_vector_eps(scene, title=Path(out_path).stem, page_w=target_w_pt,
                                allow_alpha=allow_a, min_lw=min_lw)
    Path(out_path).write_bytes(data)
    return data


def _g(v):
    return '%g' % float(v)


def build_preflight(req, file_name, size_bytes, measured):
    # Preflight is built ONLY from real measurements of the written file
    # (see measure_tiff / measure_pdf / measure_eps).
    checks = {}
    fmt_req = str(req.get('format') or '').upper()
    fmt_got = str(measured.get('kind') or '')
    pages = int(measured.get('pages') or 0)
    fmt_ok = fmt_got == fmt_req and pages == 1
    checks['format'] = {'required': fmt_req,
                        'measured': fmt_got if pages == 1 else '%s/%d pages' % (fmt_got, pages),
                        'pass': bool(fmt_ok)}
    width_req = float(req.get('width_mm'))
    width_got = round(float(measured.get('width_mm') or 0.0), 2)
    checks['width_mm'] = {'required': int(width_req) if width_req == int(width_req) else width_req,
                          'measured': width_got,
                          'pass': bool(abs(width_got - width_req) <= 0.5)}
    height_max = float(req.get('max_height_mm'))
    height_got = round(float(measured.get('height_mm') or 0.0), 2)
    checks['height_mm'] = {'required': '<= ' + _g(height_max), 'measured': height_got,
                           'pass': bool(height_got <= height_max + 1e-9)}
    dpi_req = float(req.get('dpi'))
    if fmt_got == 'TIFF':
        dpi_x = float(measured.get('dpi_x') or 0.0)
        dpi_y = float(measured.get('dpi_y') or 0.0)
        dpi_got = round(min(dpi_x, dpi_y), 2)
        checks['dpi'] = {'required': int(dpi_req) if dpi_req == int(dpi_req) else dpi_req,
                         'measured': dpi_got,
                         'pass': bool(abs(dpi_x - dpi_req) <= 0.5 and abs(dpi_y - dpi_req) <= 0.5)}
        cm_req = str(req.get('color_mode') or 'RGB')
        cm_got = str(measured.get('color_mode') or '')
        checks['color_mode'] = {'required': cm_req, 'measured': cm_got,
                                'pass': bool(cm_got.lower() == cm_req.lower())}
        comp = req.get('compression')
        if isinstance(comp, str) and comp.strip().upper() == 'LZW':
            cg = str(measured.get('compression') or '')
            checks['compression'] = {'required': 'LZW', 'measured': cg,
                                     'pass': bool(cg == 'LZW')}
    else:
        fonts_req = str(req.get('fonts') or 'embed').strip().lower()
        fonts = list(measured.get('fonts') or [])
        types = []
        for f in fonts:
            t = str(f.get('type') or f.get('name') or '')
            if t == 'Type0':
                t = 'TrueType'
            if t and t not in types:
                types.append(t)
        has_text = bool(measured.get('has_text'))
        all_emb = all(bool(f.get('embedded')) for f in fonts) if fonts else True
        no_t3 = all(str(f.get('type')) != 'Type3' for f in fonts)
        if fonts_req == 'outline':
            ok = (len(fonts) == 0 and not has_text)
            if ok:
                fmeas = 'outline'
            elif fonts:
                fmeas = '+'.join(types or ['unknown'])
            else:
                fmeas = 'text-ops'
            checks['fonts'] = {'required': 'outline', 'measured': fmeas, 'pass': bool(ok)}
        else:
            if not fonts and not has_text:
                fmeas = 'none'
                ok = True
            else:
                fmeas = '+'.join(types) if types else 'none'
                ok = bool(fonts and all_emb and no_t3 and has_text)
                if fonts and not all_emb:
                    fmeas = fmeas + ' (not embedded)'
                if not no_t3:
                    fmeas = fmeas + ' (Type3)'
                if fonts and not has_text:
                    fmeas = fmeas + ' (text not extractable)'
            checks['fonts'] = {'required': 'embed', 'measured': fmeas, 'pass': bool(ok)}
        lw_req = float(req.get('min_line_width_pt'))
        lw_raw = measured.get('min_line_width_pt')
        if lw_raw is None:
            # No stroked path exists in the measured file; report that fact
            # instead of inventing a width (the universal check is vacuous).
            lw_got = 'none'
            lw_ok = True
        else:
            lw_got = round(float(lw_raw), 3)
            lw_ok = lw_got >= round(lw_req, 3) - 1e-6
        checks['min_line_width_pt'] = {'required': '>= ' + _g(lw_req), 'measured': lw_got,
                                       'pass': bool(lw_ok)}
        if measured.get('has_images'):
            mid = measured.get('min_image_dpi')
            dpi_got = round(float(mid), 2) if mid is not None else 0.0
            checks['dpi'] = {'required': int(dpi_req) if dpi_req == int(dpi_req) else dpi_req,
                             'measured': dpi_got,
                             'pass': bool(mid is not None and float(mid) >= dpi_req - 1e-6)}
    if not bool(req.get('transparency_allowed')):
        if fmt_got == 'TIFF':
            t_got = 'alpha-channel' if measured.get('has_alpha') else 'none'
        else:
            t_got = str(measured.get('transparency') or 'none')
        checks['transparency'] = {'required': 'none', 'measured': t_got,
                                  'pass': bool(t_got == 'none')}
    max_mb = float(req.get('max_file_size_mb'))
    size_mb = round(float(size_bytes) / 1048576.0, 4)
    checks['file_size_mb'] = {'required': '<= ' + _g(max_mb), 'measured': size_mb,
                              'pass': bool(float(size_bytes) <= max_mb * 1048576.0 + 1e-6)}
    return {'file': file_name, 'checks': checks,
            'all_pass': all(bool(c['pass']) for c in checks.values())}


def _write_fallback(fig, req, fmt, out_path, dpi_pdf, target_w_pt, outline):
    # Last-resort writers so a valid, measurable file and an honest preflight
    # are still produced when the primary backend path fails.
    if fmt in ('PDF', 'EPS'):
        try:
            if fmt == 'PDF':
                if outline:
                    export_pdf_embed(fig, req, out_path, dpi_pdf, target_w_pt)
                else:
                    export_outline(fig, req, 'PDF', out_path, dpi_pdf, target_w_pt)
                return measure_pdf(out_path), False
            if outline:
                export_eps_embed(fig, req, out_path, dpi_pdf, target_w_pt)
            else:
                export_outline(fig, req, 'EPS', out_path, dpi_pdf, target_w_pt)
            return measure_eps(out_path), False
        except Exception:
            pass
        # Native raster page wrapped in our own deterministic PDF/EPS writer.
        png = _savefig_bytes(fig, 'png', dpi_pdf)
        im = _flatten_pil(Image.open(io.BytesIO(png)))
        rgba = np.asarray(im.convert('RGBA'), dtype=np.uint8)
        w_pt = im.size[0] * 72.0 / float(dpi_pdf)
        h_pt = im.size[1] * 72.0 / float(dpi_pdf)
        scene = {'width': w_pt, 'height': h_pt,
                 'items': [{'kind': 'image', 'matrix': (w_pt, 0.0, 0.0, h_pt, 0.0, 0.0), 'rgba': rgba}]}
        if fmt == 'PDF':
            data = write_vector_pdf(scene, allow_alpha=False, page_w=target_w_pt)
            Path(out_path).write_bytes(data)
            return measure_pdf(out_path), True
        data = write_vector_eps(scene, title=Path(out_path).stem, page_w=target_w_pt)
        Path(out_path).write_bytes(data)
        return measure_eps(out_path), True
    # TIFF fallback: straight PNG -> PIL conversion without the size ladder.
    dpi = int(round(float(req.get('dpi') or 300)))
    im = Image.open(io.BytesIO(_savefig_bytes(fig, 'png', dpi)))
    im.load()
    im_rgb = _flatten_pil(im)
    if target_w_pt:
        target_px = max(1, int(round(float(target_w_pt) / 72.0 * dpi)))
        if im_rgb.size[0] != target_px:
            canvas = Image.new('RGB', (target_px, im_rgb.size[1]), (255, 255, 255))
            canvas.paste(im_rgb, ((target_px - im_rgb.size[0]) // 2, 0))
            im_rgb = canvas
    im_mode = _convert_mode(im_rgb, req.get('color_mode'))
    buf = io.BytesIO()
    im_mode.save(buf, format='TIFF', dpi=(float(dpi), float(dpi)))
    Path(out_path).write_bytes(buf.getvalue())
    return measure_tiff(out_path), False


def _result_payload(req, file_name, pre, error=None, extra_notes=None):
    checks = pre.get('checks') or {}
    fmt = str(req.get('format') or '').upper()
    notes = ['preflight values are direct measurements of the written file (see references/measurement.md)']
    if fmt == 'PDF':
        notes.append('fonts, line widths, embedded-bitmap dpi and transparency come from PyMuPDF parsing of the PDF')
    elif fmt == 'EPS':
        notes.append('EPS content is parsed from the PostScript text; no external PostScript interpreter was run')
    else:
        notes.append('dpi, colour mode, compression and alpha come from the TIFF tags and pixel data')
    notes.append('no external software compatibility was verified')
    for item in (extra_notes or []):
        if item and item not in notes:
            notes.append(str(item))
    failed = sorted(k for k, c in checks.items() if not c.get('pass'))
    if failed:
        notes.append('failed checks: ' + ', '.join(failed))
    if error:
        notes.append('export fallback/error: ' + error)
    res = dict(req)
    res['file_name'] = file_name
    res['case_id'] = req.get('case_id') or Path(file_name).stem
    res['status'] = 'pass' if pre.get('all_pass') else 'fail'
    res['status_reason'] = 'all preflight checks passed' if pre.get('all_pass') else 'failed checks: ' + ', '.join(failed)
    res['all_pass'] = bool(pre.get('all_pass'))
    res['file'] = pre.get('file', file_name)
    res['outputs'] = {'file': pre.get('file', file_name), 'preflight': 'preflight.json', 'result': 'result.json'}
    res['artifacts'] = dict(res['outputs'])
    res['uncertainty'] = notes
    res['uncertainties'] = list(notes)
    res['checks'] = checks
    return res


def _failure_preflight(req, file_name, msg, out_dir):
    # Readable failure report: every check is marked failed with an explicit
    # 'unavailable' measurement; this is never presented as a passing export.
    checks = {}
    fmt_req = str(req.get('format') or '').upper()
    checks['format'] = {'required': fmt_req, 'measured': 'unavailable', 'pass': False}
    width_req = float(req.get('width_mm'))
    checks['width_mm'] = {'required': int(width_req) if width_req == int(width_req) else width_req,
                          'measured': 'unavailable', 'pass': False}
    height_max = float(req.get('max_height_mm'))
    checks['height_mm'] = {'required': '<= ' + _g(height_max), 'measured': 'unavailable', 'pass': False}
    dpi_req = float(req.get('dpi'))
    checks['dpi'] = {'required': int(dpi_req) if dpi_req == int(dpi_req) else dpi_req,
                     'measured': 'unavailable', 'pass': False}
    if fmt_req == 'TIFF':
        cm_req = str(req.get('color_mode') or 'RGB')
        checks['color_mode'] = {'required': cm_req, 'measured': 'unavailable', 'pass': False}
        comp = req.get('compression')
        if isinstance(comp, str) and comp.strip().upper() == 'LZW':
            checks['compression'] = {'required': 'LZW', 'measured': 'unavailable', 'pass': False}
    else:
        fonts_req = str(req.get('fonts') or 'embed').strip().lower()
        checks['fonts'] = {'required': fonts_req, 'measured': 'unavailable', 'pass': False}
        lw_req = float(req.get('min_line_width_pt'))
        checks['min_line_width_pt'] = {'required': '>= ' + _g(lw_req), 'measured': 'unavailable', 'pass': False}
    if not bool(req.get('transparency_allowed')):
        checks['transparency'] = {'required': 'none', 'measured': 'unavailable', 'pass': False}
    max_mb = float(req.get('max_file_size_mb'))
    fp = Path(out_dir) / file_name
    size_mb = round(fp.stat().st_size / 1048576.0, 4) if fp.is_file() else 'unavailable'
    checks['file_size_mb'] = {'required': '<= ' + _g(max_mb), 'measured': size_mb, 'pass': False}
    pre = {'file': file_name, 'checks': checks, 'all_pass': False, 'error': msg}
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / 'preflight.json').write_text(json.dumps(pre, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    res = _result_payload(req, file_name, pre, error=msg)
    (Path(out_dir) / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return pre


def export_one(fig, req, out_dir):
    fmt = str(req.get('format') or '').upper()
    file_name = str(req.get('file_name') or 'artwork')
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / file_name
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    width_req = float(req.get('width_mm'))
    target_w_in = width_req / 25.4
    target_w_pt = target_w_in * 72.0
    max_h_in = float(req.get('max_height_mm')) / 25.4
    dpi_req = int(round(float(req.get('dpi') or 300)))
    dpi_pdf = int(math.ceil(float(req.get('dpi') or 300) * 1.01))
    w_in, h_in = calibrate(fig, target_w_in, max_h_in)
    min_lw = req.get('min_line_width_pt')
    if fmt in ('PDF', 'EPS') and min_lw:
        clamp_line_widths(fig, float(min_lw))
    if fmt == 'TIFF':
        resamples = prepare_images(fig, dpi_req) or []
    else:
        resamples = prepare_images(fig, dpi_pdf) or []
    outline = str(req.get('fonts') or 'embed').strip().lower() == 'outline'
    max_h_mm = float(req.get('max_height_mm'))
    measured = {}
    export_err = None
    fb_raster = False
    tiff_meta = {}
    for attempt in range(4):
        try:
            if fmt == 'TIFF':
                tiff_meta = export_tiff(fig, req, out_path, target_w_in) or {}
                measured = measure_tiff(out_path)
            elif fmt == 'PDF':
                if outline:
                    export_outline(fig, req, 'PDF', out_path, dpi_pdf, target_w_pt)
                else:
                    export_pdf_embed(fig, req, out_path, dpi_pdf, target_w_pt)
                measured = measure_pdf(out_path)
            elif fmt == 'EPS':
                if outline:
                    export_outline(fig, req, 'EPS', out_path, dpi_pdf, target_w_pt)
                else:
                    export_eps_embed(fig, req, out_path, dpi_pdf, target_w_pt)
                measured = measure_eps(out_path)
            else:
                raise ValueError('unsupported format: ' + fmt)
        except Exception as exc:
            export_err = '%s: %s' % (type(exc).__name__, str(exc).replace('\n', ' '))
            try:
                measured, fb_raster = _write_fallback(fig, req, fmt, out_path, dpi_pdf, target_w_pt, outline)
            except Exception as exc2:
                measured = None
                fb_raster = False
                export_err = export_err + '; fallback failed: %s: %s' % (type(exc2).__name__, str(exc2).replace('\n', ' '))
                break
        width_got = float(measured.get('width_mm') or 0.0)
        height_got = float(measured.get('height_mm') or 0.0)
        w_ok = width_got > 0 and abs(width_got - width_req) <= 0.15
        h_ok = height_got > 0 and height_got <= max_h_mm + 1e-6
        if (w_ok and h_ok) or width_got <= 0 or attempt == 3:
            break
        if not h_ok:
            # Uniform shrink keeps the layout/aspect intact; the page width
            # stays exact because the exporters centre content on target width.
            scale_figure(fig, max(0.4, (max_h_mm * 0.995) / height_got))
            if min_lw and fmt in ('PDF', 'EPS'):
                clamp_line_widths(fig, float(min_lw))
        else:
            break
    if measured is None:
        pre = _failure_preflight(req, file_name, export_err or 'export failed', out_dir)
        return pre, {'error': export_err or 'export failed'}
    size_bytes = out_path.stat().st_size
    pre = build_preflight(req, file_name, size_bytes, measured)
    if export_err:
        pre['fallback_reason'] = export_err
        if fb_raster:
            pre['checks']['vector'] = {'required': 'vector artwork (not rasterized)',
                                       'measured': 'raster-only fallback', 'pass': False}
            pre['all_pass'] = False
    extra_notes = []
    if resamples:
        parts = []
        for ev in resamples[:4]:
            parts.append('%dx%d -> %dx%d (%s%s)' % (
                ev['before_px'][0], ev['before_px'][1], ev['after_px'][0], ev['after_px'][1],
                ev['method'], ', pixel cap applied' if ev.get('capped') else ''))
        if len(resamples) > 4:
            parts.append('... %d more' % (len(resamples) - 4))
        extra_notes.append('raster images were resampled before embedding: ' + '; '.join(parts)
                           + '; this is interpolation/upsampling and does not restore native high-resolution detail')
    if fmt == 'TIFF' and tiff_meta:
        note = 'TIFF stored with compression=' + str(tiff_meta.get('chosen_compression') or 'none')
        if tiff_meta.get('posterized_bits'):
            note += '; per-channel posterization to %d bits was used to fit the size limit' % int(tiff_meta['posterized_bits'])
        extra_notes.append(note)
    (out_dir / 'preflight.json').write_text(json.dumps(pre, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    res = _result_payload(req, file_name, pre, error=export_err, extra_notes=extra_notes)
    (out_dir / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return pre, measured


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3:
        sys.stderr.write('usage: python -X utf8 export_artwork.py <requirement.json> <figure_script.py> <output_dir>\n')
        return 2
    req_path, script_path, out_dir = argv
    try:
        req = json.loads(Path(req_path).read_text(encoding='utf-8-sig'))
        if not isinstance(req, dict):
            raise ValueError('requirement JSON must be an object')
        for key in ('file_name', 'format', 'width_mm', 'max_height_mm', 'dpi',
                    'transparency_allowed', 'max_file_size_mb'):
            if key not in req:
                raise ValueError('requirement JSON missing field: ' + key)
        fmt = str(req.get('format') or '').upper()
        if fmt not in ('TIFF', 'PDF', 'EPS'):
            raise ValueError('unsupported format: ' + str(req.get('format')))
        if fmt == 'TIFF':
            if req.get('color_mode') is None:
                raise ValueError('TIFF requirement needs color_mode')
        else:
            for key in ('fonts', 'min_line_width_pt'):
                if req.get(key) is None:
                    raise ValueError('%s requirement needs %s' % (fmt, key))
        with contextlib.redirect_stdout(sys.stderr):
            fig = load_figure(script_path)
            apply_rc()
            flatten_alpha(fig)
            try:
                pre, measured = export_one(fig, req, out_dir)
            except Exception as exc:
                msg = '%s: %s' % (type(exc).__name__, str(exc).replace('\n', ' '))
                pre = _failure_preflight(req, str(req.get('file_name') or 'artwork'), msg, out_dir)
    except Exception as exc:
        sys.stderr.write('export_artwork: ERROR: ' + str(exc).replace('\n', ' ') + '\n')
        return 2
    sys.stdout.write(json.dumps(pre, ensure_ascii=False, separators=(',', ':')) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
