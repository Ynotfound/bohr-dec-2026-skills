'''vizkit style core: palettes, colour-vision simulation (Machado et al. 2009 matrices in linear RGB), CIELAB distances, tick and scale utilities. Standard library only, deterministic.'''
import datetime
import math
import re

OKABE_ITO = ['#0072B2', '#E69F00', '#009E73', '#CC79A7', '#D55E00', '#56B4E9', '#F0E442', '#000000']
OKABE_NAMES = ['blue', 'orange', 'bluish green', 'reddish purple', 'vermillion', 'sky blue', 'yellow', 'black']
DIVERGING = ['#2166AC', '#4393C3', '#92C5DE', '#D1E5F0', '#F7F7F7', '#FDDBC7', '#F4A582', '#D6604D', '#B2182B']
MARKERS = ['circle', 'square', 'triangle', 'diamond', 'cross', 'plus', 'star']
DASHES = ['', '5 3', '1.5 2.5', '6 3 1.5 3', '2 2']
HATCH_IDS = [None, 'hatch-a', 'hatch-b', 'hatch-c', 'hatch-d']
PROTAN = ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998))
DEUTAN = ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881))
TRITAN = ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900))


def hex_to_rgb(h):
    s = str(h).strip().lstrip('#')
    if len(s) == 3:
        s = ''.join(c * 2 for c in s)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def rgb_to_hex(rgb):
    return '#' + ''.join('%02X' % max(0, min(255, int(round(c)))) for c in rgb)


def srgb_to_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(v):
    v = max(0.0, min(1.0, v))
    c = 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1.0 / 2.4)) - 0.055
    return c * 255.0


def rel_luminance(rgb):
    r, g, b = (srgb_to_lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def rgb_to_lab(rgb):
    r, g, b = (srgb_to_lin(c) for c in rgb)
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b
    out = []
    for t, ref in ((x, 0.95047), (y, 1.0), (z, 1.08883)):
        q = t / ref
        out.append(q ** (1.0 / 3.0) if q > 0.008856 else 7.787 * q + 16.0 / 116.0)
    fx, fy, fz = out
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def delta_e(rgb1, rgb2):
    l1 = rgb_to_lab(rgb1)
    l2 = rgb_to_lab(rgb2)
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(l1, l2)))


def delta_l(rgb1, rgb2):
    return abs(rgb_to_lab(rgb1)[0] - rgb_to_lab(rgb2)[0])


def simulate_cvd(rgb, matrix):
    lin = [srgb_to_lin(c) for c in rgb]
    out = []
    for row in matrix:
        v = row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2]
        out.append(lin_to_srgb(v))
    return tuple(out)


def palette_report(colors):
    '''Pairwise distinguishability of a colour list. Returns {pairs, min_de, min_de_deutan, min_de_protan, min_dl, weakest}.
    de_* are CIELAB distances after simulated colour-vision deficiency (normal vision for de_normal).'''
    rgbs = [hex_to_rgb(c) for c in colors]
    pairs = []
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            a, b = rgbs[i], rgbs[j]
            row = {'a': i, 'b': j, 'de_normal': round(delta_e(a, b), 2), 'de_deutan': round(delta_e(simulate_cvd(a, DEUTAN), simulate_cvd(b, DEUTAN)), 2), 'de_protan': round(delta_e(simulate_cvd(a, PROTAN), simulate_cvd(b, PROTAN)), 2), 'de_tritan': round(delta_e(simulate_cvd(a, TRITAN), simulate_cvd(b, TRITAN)), 2), 'dl_star': round(delta_l(a, b), 2)}
            pairs.append(row)
    def mn(key):
        return min((p[key] for p in pairs), default=None)
    weakest = None
    if pairs:
        weakest = min(pairs, key=lambda p: p['de_deutan'])
    return {'colors': list(colors), 'pairs': pairs, 'min_de_normal': mn('de_normal'), 'min_de_deutan': mn('de_deutan'), 'min_de_protan': mn('de_protan'), 'min_de_tritan': mn('de_tritan'), 'min_dl_star': mn('dl_star'), 'weakest_pair': weakest}


def diverging_color(t):
    '''Map t in [-1, 1] onto the colour-blind-aware RdBu anchors (blue negative, red positive).'''
    t = max(-1.0, min(1.0, float(t)))
    pos = (t + 1.0) / 2.0 * (len(DIVERGING) - 1)
    i = int(math.floor(pos))
    i = min(i, len(DIVERGING) - 2)
    frac = pos - i
    a = hex_to_rgb(DIVERGING[i])
    b = hex_to_rgb(DIVERGING[i + 1])
    return rgb_to_hex([a[k] + (b[k] - a[k]) * frac for k in range(3)])


def est_text_w(s, size_px):
    w = 0.0
    for ch in str(s):
        w += size_px * (1.0 if ord(ch) >= 0x2E80 else 0.56)
    return w


_PAREN_TAIL = re.compile(r'^(.*?)\s*[\(\[\uff08][^()\[\]\uff08\uff09]*[\)\]\uff09]\s*$')


def short_label(name, max_len=30):
    """Readable display label for long column names: drop trailing bracketed unit groups when a base name remains, collapse whitespace, optionally truncate with an ellipsis. The original name stays in data-value attributes and metadata."""
    s = ' '.join(str(name).split())
    out = s
    while True:
        m = _PAREN_TAIL.match(out)
        if m and len(m.group(1).strip()) >= 2:
            out = m.group(1).strip()
        else:
            break
    if len(out) < 2:
        out = s
    if max_len and len(out) > max_len:
        out = out[:max_len - 1].rstrip() + chr(0x2026)
    return out


def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def esc_attr(s):
    return esc(s).replace('"', '&quot;')


def nice_step(span, target=6):
    if span <= 0:
        return 1.0
    raw = span / max(1.0, target - 1.0)
    mag = 10.0 ** math.floor(math.log10(raw))
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= m * mag * (1.0 + 1e-9):
            return m * mag
    return 10.0 * mag


def decimals_for(step):
    step = abs(step)
    for d in range(0, 8):
        if abs(round(step, d) - step) <= 1e-9 * max(1.0, step):
            return d
    return 6


def tick_label(v, step):
    if abs(v) < 1e-12:
        return '0'
    if abs(step) >= 1.0:
        if abs(v) >= 1e6:
            return '%.3g' % v
        return '%d' % int(round(v))
    return '%.*f' % (decimals_for(step), v)


def axis_bounds(lo, hi, zero, target=6):
    '''Return (axis_lo, axis_hi, ticks, step). zero=True forces the axis to include 0 (required for length encodings).'''
    lo = float(lo)
    hi = float(hi)
    if zero:
        lo = min(0.0, lo)
        hi = max(0.0, hi)
    if hi - lo <= 0:
        pad = abs(lo) * 0.1 if lo != 0 else 1.0
        lo -= pad
        hi += pad
        if zero:
            lo = min(0.0, lo)
            hi = max(0.0, hi)
    step = nice_step(hi - lo, target)
    a_lo = math.floor(lo / step + 1e-9) * step
    a_hi = math.ceil(hi / step - 1e-9) * step
    if zero and lo >= 0:
        a_lo = 0.0
    if zero and hi <= 0:
        a_hi = 0.0
    ticks = []
    k0 = int(math.floor(a_lo / step + 1e-9))
    k1 = int(math.ceil(a_hi / step - 1e-9))
    for k in range(k0, k1 + 1):
        v = k * step
        ticks.append(0.0 if abs(v) < step * 1e-9 else v)
    return (0.0 if a_lo == 0 else a_lo), (0.0 if a_hi == 0 else a_hi), ticks, step


def linear_ticks_in(lo, hi, target=6):
    step = nice_step(hi - lo, target)
    ticks = []
    k0 = int(math.ceil(lo / step - 1e-9))
    k1 = int(math.floor(hi / step + 1e-9))
    for k in range(k0, k1 + 1):
        v = k * step
        ticks.append(0.0 if abs(v) < step * 1e-9 else v)
    return ticks, step


def log_bounds(lo, hi):
    e0 = int(math.floor(math.log10(lo)))
    e1 = int(math.ceil(math.log10(hi)))
    if e0 == e1:
        e1 = e0 + 1
    ticks = [10.0 ** e for e in range(e0, e1 + 1)]
    minors = []
    if e1 - e0 <= 2:
        for e in range(e0, e1):
            for m in (2, 3, 4, 5, 6, 7, 8, 9):
                minors.append(m * 10.0 ** e)
    return 10.0 ** e0, 10.0 ** e1, ticks, minors


def log_label(v):
    if v >= 1e5 or v < 1e-3:
        return '1e%d' % int(round(math.log10(v)))
    if v >= 1:
        return '%d' % int(round(v))
    d = decimals_for(v)
    return '%.*f' % (d, v)


def parse_day(raw):
    '''Day ordinal for YYYY-MM-DD / YYYY-MM / YYYY values; None if not a date.'''
    s = str(raw).strip()
    m = re.match(r'^(\d{4})[-/](\d{1,2})(?:[-/](\d{1,2}))?(?:[ T].*)?$', s)
    if not m:
        m2 = re.match(r'^(\d{4})$', s)
        if m2:
            try:
                return datetime.date(int(m2.group(1)), 1, 1).toordinal()
            except ValueError:
                return None
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)).toordinal()
    except ValueError:
        return None


def day_label(o):
    return datetime.date.fromordinal(int(round(o))).isoformat()


class LinearScale:
    def __init__(self, lo, hi, p0, p1):
        self.lo = float(lo)
        self.hi = float(hi)
        self.p0 = float(p0)
        self.p1 = float(p1)

    def map(self, v):
        return self.p0 + ((float(v) - self.lo) / (self.hi - self.lo)) * (self.p1 - self.p0)

    def invert(self, px):
        return self.lo + ((float(px) - self.p0) / (self.p1 - self.p0)) * (self.hi - self.lo)


class LogScale:
    def __init__(self, lo, hi, p0, p1):
        self.lo = float(lo)
        self.hi = float(hi)
        self.p0 = float(p0)
        self.p1 = float(p1)
        self.l0 = math.log10(self.lo)
        self.l1 = math.log10(self.hi)

    def map(self, v):
        return self.p0 + ((math.log10(float(v)) - self.l0) / (self.l1 - self.l0)) * (self.p1 - self.p0)

    def invert(self, px):
        t = (float(px) - self.p0) / (self.p1 - self.p0)
        return 10.0 ** (self.l0 + t * (self.l1 - self.l0))


class BandScale:
    def __init__(self, categories, p0, p1, band_ratio=0.64):
        self.categories = list(categories)
        self.p0 = float(p0)
        self.p1 = float(p1)
        self.n = len(self.categories)
        self.step = (self.p1 - self.p0) / max(1, self.n)
        self.band = self.step * float(band_ratio)

    def index(self, cat):
        return self.categories.index(cat)

    def center(self, i):
        return self.p0 + (i + 0.5) * self.step

    def center_of(self, cat):
        return self.center(self.index(cat))

    def left(self, i, frac=1.0):
        return self.center(i) - self.band * frac / 2.0
