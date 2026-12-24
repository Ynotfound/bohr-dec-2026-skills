"""Small deterministic SVG chart builders (pure standard library).

Each function writes a self-contained UTF-8 SVG file and returns its path.
No randomness, no timestamps: identical inputs give byte-identical files.
"""
import math

import statlib as S

BG = "#ffffff"
FG = "#1f2933"
GRID = "#d9e1e8"
BLUE = "#2f6db3"
ORANGE = "#d17a22"
GREEN = "#2e8b57"
RED = "#b83b3b"
PALETTE = ["#2f6db3", "#d17a22", "#2e8b57", "#8e5aa8", "#b83b3b", "#3f9aa8", "#8a8a3a", "#6b4f9e"]


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _f(v, nd=2):
    if v is None or not isinstance(v, (int, float)) or not math.isfinite(v):
        return "NA"
    s = ("%." + str(nd) + "f") % v
    if s.startswith("-0") and float(s) == 0.0:
        s = s[1:]
    return s


def _scale(v, lo, hi, a, b):
    if hi <= lo:
        return (a + b) / 2.0
    return a + (v - lo) * (b - a) / (hi - lo)


def _nice_range(lo, hi):
    if hi <= lo:
        d = 1.0 if lo == 0 else abs(lo) * 0.1
        return lo - d, hi + d
    pad = (hi - lo) * 0.06
    return lo - pad, hi + pad


def _ticks(lo, hi, n=5):
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / max(1, n)
    mag = 10 ** math.floor(math.log10(raw))
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    start = math.ceil(lo / step - 1e-9) * step
    ticks = []
    v = start
    while v <= hi + step * 1e-6 and len(ticks) < 40:
        ticks.append(round(v, 12))
        v += step
    return ticks


def _svg_open(w, h, title):
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
           'font-family="\'Noto Sans CJK SC\',\'Microsoft YaHei\',Arial,sans-serif" font-size="12">' % (w, h, w, h),
           '<rect x="0" y="0" width="%d" height="%d" fill="%s"/>' % (w, h, BG),
           '<text x="%d" y="22" text-anchor="middle" font-size="15" font-weight="bold" fill="%s">%s</text>'
           % (w // 2, FG, _esc(title))]
    return out


def _yaxis(out, lo, hi, y_of, x0, x1, ylabel, y_top=44, y_bottom=362):
    ticks = _ticks(lo, hi)
    if len(ticks) < 2 and hi > lo:
        ticks = [lo, hi]
    for t in ticks:
        y = y_of(t)
        if y < 0 or y > 4000:
            continue
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.6"/>' % (x0, y, x1, y, GRID))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="%s">%s</text>' % (x0 - 6, y + 4, FG, _f(t, 1)))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, y_top, x0, y_bottom, FG))
    if ylabel:
        cy = (y_top + y_bottom) // 2
        out.append('<text x="16" y="%d" transform="rotate(-90 16 %d)" text-anchor="middle" fill="%s">%s</text>'
                   % (cy, cy, FG, _esc(ylabel)))


def _write(path, out):
    out.append("</svg>")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out) + "\n")
    return str(path).replace("\\", "/")


def boxplot(groups, title, path, ylabel=""):
    """groups: list of (label, values).  Box = Q1..Q3, line = median, dot = mean,
    whiskers = Tukey 1.5*IQR fences, circles = points beyond fences."""
    W, H = 680, 420
    L, R, T, B = 70, 24, 44, 58
    x0, x1, y0, y1 = L, W - R, H - B, T
    vals = [v for _, g in groups for v in g]
    if not vals:
        return None
    lo, hi = _nice_range(min(vals), max(vals))
    y_of = lambda v: _scale(v, lo, hi, y0, y1)
    out = _svg_open(W, H, title)
    _yaxis(out, lo, hi, y_of, x0, x1, ylabel, y1, y0)
    k = max(1, len(groups))
    slot = (x1 - x0) / k
    for i, (label, g) in enumerate(groups):
        cx = x0 + slot * (i + 0.5)
        bw = min(64.0, slot * 0.5)
        if not g:
            out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">n=0</text>' % (cx, (y0 + y1) // 2, FG))
            continue
        xs = sorted(float(v) for v in g)
        q1, med, q3 = S.quantile(xs, 0.25), S.quantile(xs, 0.5), S.quantile(xs, 0.75)
        iqr = q3 - q1
        lo_w = min(v for v in xs if v >= q1 - 1.5 * iqr) if iqr > 0 else xs[0]
        hi_w = max(v for v in xs if v <= q3 + 1.5 * iqr) if iqr > 0 else xs[-1]
        col = PALETTE[i % len(PALETTE)]
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.18" stroke="%s" stroke-width="1.4"/>'
                   % (cx - bw / 2, y_of(q3), bw, max(1.0, y_of(q1) - y_of(q3)), col, col))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2.4"/>' % (cx - bw / 2, y_of(med), cx + bw / 2, y_of(med), col))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.1"/>' % (cx, y_of(q3), cx, y_of(hi_w), col))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.1"/>' % (cx, y_of(q1), cx, y_of(lo_w), col))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>' % (cx - bw / 4, y_of(hi_w), cx + bw / 4, y_of(hi_w), col))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>' % (cx - bw / 4, y_of(lo_w), cx + bw / 4, y_of(lo_w), col))
        m = sum(xs) / len(xs)
        out.append('<circle cx="%.1f" cy="%.1f" r="3.4" fill="%s"/>' % (cx, y_of(m), FG))
        for j, v in enumerate(xs):
            if v < lo_w - 1e-12 or v > hi_w + 1e-12:
                jx = cx + ((j % 5) - 2) * 5.0
                out.append('<circle cx="%.1f" cy="%.1f" r="2.6" fill="none" stroke="%s" stroke-width="1.1"/>' % (jx, y_of(v), col))
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">%s (n=%d)</text>' % (cx, H - B + 20, FG, _esc(label), len(xs)))
    out.append('<text x="%d" y="%d" fill="%s">箱=IQR, 粗线=中位数, 黑点=均值, 须=1.5×IQR, 空心圆=须外数据点</text>'
               % (x0, H - 12, FG))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, H - B, x1, H - B, FG))
    return _write(path, out)


def bar_ci(labels, points, los, his, title, path, ylabel=""):
    """Bars = point estimate (group mean), error bars = 95% CI."""
    W, H = 680, 420
    L, R, T, B = 70, 24, 44, 58
    x0, x1, y0, y1 = L, W - R, H - B, T
    if not points:
        return None
    lows = [v for v in (los or []) if v is not None] + [v for v in points if v is not None]
    highs = [v for v in (his or []) if v is not None] + [v for v in points if v is not None]
    lo, hi = _nice_range(min(lows + [0.0]) if min(lows) > 0 else min(lows), max(highs) if max(highs) > 0 else 0.0)
    if min(lows) >= 0 and min(points) > 0:
        lo = 0.0 if min(lows) / max(highs) < 0.6 else _nice_range(min(lows), max(highs))[0]
    y_of = lambda v: _scale(v, lo, hi, y0, y1)
    out = _svg_open(W, H, title)
    _yaxis(out, lo, hi, y_of, x0, x1, ylabel, y1, y0)
    k = max(1, len(points))
    slot = (x1 - x0) / k
    for i, lab in enumerate(labels):
        cx = x0 + slot * (i + 0.5)
        bw = min(56.0, slot * 0.45)
        col = PALETTE[i % len(PALETTE)]
        p = points[i]
        if p is None:
            continue
        base = y_of(max(lo, 0.0)) if lo <= 0 <= hi else y_of(lo)
        top = y_of(p)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.30" stroke="%s" stroke-width="1.2"/>'
                   % (cx - bw / 2, min(top, base), bw, max(1.0, abs(base - top)), col, col))
        if los and his and los[i] is not None and his[i] is not None:
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>' % (cx, y_of(los[i]), cx, y_of(his[i]), FG))
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>' % (cx - bw / 4, y_of(los[i]), cx + bw / 4, y_of(los[i]), FG))
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>' % (cx - bw / 4, y_of(his[i]), cx + bw / 4, y_of(his[i]), FG))
        out.append('<text x="%.1f" y="%.1f" text-anchor="middle" fill="%s">%s</text>' % (cx, y_of(p) - 6, FG, _f(p, 2)))
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">%s</text>' % (cx, H - B + 20, FG, _esc(lab)))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, H - B, x1, H - B, FG))
    out.append('<text x="%d" y="%d" fill="%s">柱=点估计（均值或比例）, 误差线=95%% 置信区间（按组计算）</text>' % (x0, H - 12, FG))
    return _write(path, out)


def histogram(values, title, path, ylabel="Frequency", bins=None):
    W, H = 680, 400
    L, R, T, B = 64, 24, 44, 50
    x0, x1, y0, y1 = L, W - R, H - B, T
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 2:
        return None
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        hi = lo + 1.0
    if bins is None:
        bins = max(5, min(20, int(math.ceil(math.log2(len(vals)) + 1))))
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        idx = min(bins - 1, int((v - lo) / width))
        counts[idx] += 1
    top = max(counts) * 1.1 or 1.0
    sx = lambda v: _scale(v, lo, hi, x0, x1)
    sy = lambda c: _scale(c, 0.0, top, y0, y1)
    out = _svg_open(W, H, title)
    for t in _ticks(0.0, top, 4):
        y = sy(t)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.6"/>' % (x0, y, x1, y, GRID))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="%s">%d</text>' % (x0 - 6, y + 4, FG, int(round(t))))
    for i, c in enumerate(counts):
        bx0 = sx(lo + i * width) + 1
        bx1 = sx(lo + (i + 1) * width) - 1
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.55" stroke="%s" stroke-width="0.8"/>'
                   % (bx0, sy(c), max(1.0, bx1 - bx0), max(0.0, sy(0.0) - sy(c)), BLUE, BLUE))
    for t in _ticks(lo, hi, 6):
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">%s</text>' % (sx(t), H - B + 18, FG, _f(t, 1)))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, H - B, x1, H - B, FG))
    m = sum(vals) / len(vals)
    out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="1.4" stroke-dasharray="5,4"/>' % (sx(m), y0, sx(m), H - B, RED))
    out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">均值=%s</text>' % (sx(m), y0 - 4, RED, _f(m, 2)))
    out.append('<text x="%d" y="%d" fill="%s">%s</text>' % (x0, H - 10, FG, _esc(ylabel)))
    return _write(path, out)


def qq_plot(values, title, path):
    W, H = 470, 420
    L, R, T, B = 64, 24, 44, 50
    x0, x1, y0, y1 = L, W - R, H - B, T
    xs = sorted(float(v) for v in values if v is not None)
    n = len(xs)
    if n < 3:
        return None
    a = [(i - 0.375) / (n + 0.25) for i in range(1, n + 1)]
    theo = [S.norm_ppf(p) for p in a]
    lo, hi = _nice_range(min(xs), max(xs))
    tx0, tx1 = _nice_range(min(theo), max(theo))
    sx = lambda v: _scale(v, tx0, tx1, x0, x1)
    sy = lambda v: _scale(v, lo, hi, y0, y1)
    out = _svg_open(W, H, title)
    for t in _ticks(lo, hi, 5):
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.6"/>' % (x0, sy(t), x1, sy(t), GRID))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="%s">%s</text>' % (x0 - 6, sy(t) + 4, FG, _f(t, 1)))
    mx, my = sum(theo) / n, sum(xs) / n
    sxx = sum((v - mx) ** 2 for v in theo)
    sxy = sum((a - mx) * (b - my) for a, b in zip(theo, xs))
    slope = sxy / sxx if sxx > 0 else 0.0
    inter = my - slope * mx
    out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.3" stroke-dasharray="5,4"/>'
               % (sx(theo[0]), sy(inter + slope * theo[0]), sx(theo[-1]), sy(inter + slope * theo[-1]), RED))
    for t, v in zip(theo, xs):
        out.append('<circle cx="%.1f" cy="%.1f" r="2.1" fill="%s" fill-opacity="0.65"/>' % (sx(t), sy(v), BLUE))
    for t in _ticks(tx0, tx1, 5):
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">%s</text>' % (sx(t), H - B + 18, FG, _f(t, 1)))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, H - B, x1, H - B, FG))
    out.append('<text x="%d" y="%d" fill="%s">理论正态分位数（Blom 位置）</text>' % (x0, H - 10, FG))
    return _write(path, out)


def scatter_ols(xs, ys, slope, intercept, title, path, xlabel="x", ylabel="y"):
    W, H = 520, 420
    L, R, T, B = 64, 24, 44, 52
    x0, x1, y0, y1 = L, W - R, H - B, T
    pts = [(float(a), float(b)) for a, b in zip(xs, ys) if a is not None and b is not None]
    if len(pts) < 2:
        return None
    xlo, xhi = _nice_range(min(p[0] for p in pts), max(p[0] for p in pts))
    ylo, yhi = _nice_range(min(p[1] for p in pts), max(p[1] for p in pts))
    sx = lambda v: _scale(v, xlo, xhi, x0, x1)
    sy = lambda v: _scale(v, ylo, yhi, y0, y1)
    out = _svg_open(W, H, title)
    for t in _ticks(ylo, yhi, 5):
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.6"/>' % (x0, sy(t), x1, sy(t), GRID))
        out.append('<text x="%d" y="%.1f" text-anchor="end" fill="%s">%s</text>' % (x0 - 6, sy(t) + 4, FG, _f(t, 1)))
    for t in _ticks(xlo, xhi, 5):
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">%s</text>' % (sx(t), H - B + 18, FG, _f(t, 1)))
    for a, b in pts:
        out.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s" fill-opacity="0.55"/>' % (sx(a), sy(b), BLUE))
    if slope is not None and intercept is not None:
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>'
                   % (sx(xlo), sy(intercept + slope * xlo), sx(xhi), sy(intercept + slope * xhi), ORANGE))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x0, H - B, x1, H - B, FG))
    out.append('<text x="%d" y="%d" text-anchor="middle" fill="%s">%s</text>' % ((x0 + x1) // 2, H - 10, FG, _esc(xlabel)))
    out.append('<text x="18" y="%d" transform="rotate(-90 18 %d)" text-anchor="middle" fill="%s">%s</text>' % ((y0 + y1) // 2, (y0 + y1) // 2, FG, _esc(ylabel)))
    return _write(path, out)


def missing_bar(names, pcts, title, path):
    """Horizontal bars of missing percentage per column."""
    n = len(names)
    if n == 0:
        return None
    W = 560
    rh = 22
    H = max(160, 70 + rh * n + 30)
    L, R, T = 130, 50, 44
    x0, x1 = L, W - R
    out = _svg_open(W, H, title)
    top = max(100.0, max(pcts) * 1.05)
    sx = lambda p: _scale(p, 0.0, top, x0, x1)
    for t in _ticks(0.0, top, 5):
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="0.6"/>' % (sx(t), T - 6, sx(t), H - 30, GRID))
        out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="%s">%s%%</text>' % (sx(t), H - 14, FG, _f(t, 0)))
    for i, (nm, p) in enumerate(zip(names, pcts)):
        y = T + i * rh
        out.append('<text x="%d" y="%d" text-anchor="end" fill="%s">%s</text>' % (L - 8, y + 14, FG, _esc(nm)))
        out.append('<rect x="%.1f" y="%d" width="%.1f" height="14" fill="%s" fill-opacity="0.55" stroke="%s" stroke-width="0.8"/>'
                   % (sx(0.0), y + 3, max(0.5, sx(p) - sx(0.0)), RED if p > 10 else BLUE, RED if p > 10 else BLUE))
        out.append('<text x="%.1f" y="%d" fill="%s">%s%%</text>' % (sx(p) + 4, y + 14, FG, _f(p, 1)))
    return _write(path, out)


CHART_RULES = {
    "group_compare": ("boxplot", "比较多个组别的连续变量分布：箱线图同时显示中位数、四分位距、离群点与均值，比只画均值柱更不容易掩盖偏态和离群值；均值±95%CI 柱状图作为辅助图"),
    "group_mean_ci": ("bar_ci", "展示每组均值及 95% 置信区间：与推断检验的点估计和区间估计一一对应"),
    "distribution": ("histogram+qq", "单个连续变量的分布形态：直方图看偏态/多峰，正态 Q-Q 图看尾部偏离；与 Shapiro-Wilk 检验互相印证"),
    "correlation": ("scatter_ols", "两个连续变量的关系：散点图加最小二乘直线，同时观察线性趋势、离群点和异方差"),
    "missing": ("missing_bar", "各字段缺失比例横向条形图：缺失超过 10% 的列标红，提示在解释结果前先确认缺失机制"),
    "categorical": ("bar_ci", "分类变量关联：以各组比例及 Wilson 95% 区间呈现；列联表检验结果另见 analyses"),
    "regression_residual": ("residual_vs_fitted", "回归残差 vs 拟合值散点图：点围绕 y=0 水平线随机分布说明线性设定合理；出现漏斗形提示异方差，弯曲趋势提示遗漏非线性项，个别远离点提示强影响观测；与残差正态性/异方差代理检验互相印证"),
}


def select_chart(kind, alternatives=None):
    ctype, reason = CHART_RULES.get(kind, ("none", "无匹配的图表规则"))
    return {"purpose": kind, "chart_type": ctype, "reason": reason,
            "alternatives": alternatives or []}
