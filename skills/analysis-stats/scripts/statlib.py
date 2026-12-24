"""Pure-standard-library statistics core for the analysis-stats skill.

Deterministic, offline, Python 3.10+.  No third-party imports.  Formulas are
noted next to each routine so every number can be re-derived by hand or
cross-checked against SciPy (see scripts/verify_result.py --crosscheck).
"""
from __future__ import annotations

import math
import random
from statistics import NormalDist

_ND = NormalDist()
ALPHA = 0.05
BOOT_SEED = 20261224
Z_975 = 1.959963984540054
TINY = 1e-300


# ---------------------------------------------------------------- normal
def norm_cdf(x):
    return _ND.cdf(x)


def norm_sf(x):
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def norm_ppf(p):
    if not (0.0 < p < 1.0):
        raise ValueError("norm_ppf requires 0 < p < 1")
    return _ND.inv_cdf(p)


# ------------------------------------------------- incomplete beta / gamma
def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < TINY:
        d = TINY
    d = 1.0 / d
    h = d
    for m in range(1, 501):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < TINY:
            d = TINY
        c = 1.0 + aa / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < TINY:
            d = TINY
        c = 1.0 + aa / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-16:
            break
    return h


def _betainc_parts(a, b, x):
    ln_bt = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
             + a * math.log(x) + b * math.log1p(-x))
    return math.exp(ln_bt)


def betainc(a, b, x):
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = _betainc_parts(a, b, x)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def betainc_sf(a, b, x):
    """Upper tail 1 - I_x(a, b) evaluated without cancellation."""
    if x <= 0.0:
        return 1.0
    if x >= 1.0:
        return 0.0
    bt = _betainc_parts(a, b, x)
    if x < (a + 1.0) / (a + b + 2.0):
        return 1.0 - bt * _betacf(a, b, x) / a
    return bt * _betacf(b, a, 1.0 - x) / b


def betainc_inv(a, b, p):
    """Quantile of the beta distribution by bisection (deterministic)."""
    if not (0.0 < p < 1.0):
        raise ValueError("betainc_inv requires 0 < p < 1")
    lo, hi = 0.0, 1.0
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        if betainc(a, b, mid) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-14:
            break
    return 0.5 * (lo + hi)


def gammainc_p(a, x):
    """Regularised lower incomplete gamma P(a, x)."""
    if x <= 0.0:
        return 0.0
    if x < a + 1.0:
        ap = a
        s = 1.0 / a
        d = s
        for _ in range(1000):
            ap += 1.0
            d *= x / ap
            s += d
            if abs(d) < abs(s) * 1e-16:
                break
        return s * math.exp(-x + a * math.log(x) - math.lgamma(a))
    return 1.0 - gammainc_q(a, x)


def gammainc_q(a, x):
    """Regularised upper incomplete gamma Q(a, x)."""
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - gammainc_p(a, x)
    b = x + 1.0 - a
    c = 1.0 / TINY
    d = 1.0 / b
    h = d
    for i in range(1, 1001):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < TINY:
            d = TINY
        c = b + an / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-16:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


# ------------------------------------------------------------- distributions
def t_pdf(t, df):
    return (math.exp(math.lgamma((df + 1.0) / 2.0) - math.lgamma(df / 2.0))
            / math.sqrt(df * math.pi) * (1.0 + t * t / df) ** (-(df + 1.0) / 2.0))


def t_cdf(t, df):
    """Student t CDF via the regularised incomplete beta function."""
    if df <= 0:
        raise ValueError("df must be positive")
    x = df / (df + t * t)
    ib = betainc(df / 2.0, 0.5, x)
    return 1.0 - 0.5 * ib if t >= 0 else 0.5 * ib


def t_sf(t, df):
    return t_cdf(-t, df)


def t_two_sided(t, df):
    return min(1.0, 2.0 * t_cdf(-abs(t), df))


def t_ppf(p, df):
    if not (0.0 < p < 1.0):
        raise ValueError("t_ppf requires 0 < p < 1")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    lo, hi = 0.0, max(1.0, norm_ppf(p))
    while t_cdf(hi, df) < p:
        hi *= 2.0
        if hi > 1e12:
            break
    for _ in range(160):
        mid = 0.5 * (lo + hi)
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-13 * (1.0 + abs(mid)):
            break
    return 0.5 * (lo + hi)


def f_cdf(f, d1, d2):
    if f <= 0.0:
        return 0.0
    x = d1 * f / (d1 * f + d2)
    return betainc(d1 / 2.0, d2 / 2.0, x)


def f_sf(f, d1, d2):
    if f <= 0.0:
        return 1.0
    x = d1 * f / (d1 * f + d2)
    return betainc_sf(d1 / 2.0, d2 / 2.0, x)


def chi2_sf(x, df):
    if x <= 0.0:
        return 1.0
    if df <= 0:
        raise ValueError("df must be positive")
    return gammainc_q(df / 2.0, x / 2.0)


def binom_pmf(k, n, p):
    if k < 0 or k > n:
        return 0.0
    return math.exp(math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
                    + k * math.log(p) + (n - k) * math.log1p(-p))


def binom_test_two_sided(k, n, p=0.5):
    """Exact two-sided binomial test: sum of outcomes no more likely than k."""
    if n <= 0:
        return None
    p_obs = binom_pmf(k, n, p)
    total = 0.0
    for i in range(n + 1):
        pi = binom_pmf(i, n, p)
        if pi <= p_obs * (1.0 + 1e-9):
            total += pi
    return min(1.0, total)


def wilson_interval(k, n, z=Z_975):
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return None
    phat = k / n
    denom = 1.0 + z * z / n
    centre = (phat + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(phat * (1.0 - phat) / n + z * z / (4.0 * n * n)) / denom
    return [max(0.0, centre - half), min(1.0, centre + half)]


def clopper_pearson(k, n, alpha=ALPHA):
    """Exact binomial interval via Beta quantiles."""
    if n <= 0:
        return None
    lo = 0.0 if k == 0 else betainc_inv(k, n - k + 1, alpha / 2.0)
    hi = 1.0 if k == n else betainc_inv(k + 1, n - k, 1.0 - alpha / 2.0)
    return [lo, hi]


# ------------------------------------------------------------------ helpers
def mean(x):
    return sum(x) / len(x)


def variance(x, ddof=1):
    n = len(x)
    if n <= ddof:
        return None
    m = sum(x) / n
    return sum((v - m) ** 2 for v in x) / (n - ddof)


def stdev(x, ddof=1):
    v = variance(x, ddof)
    return math.sqrt(v) if v is not None else None


def quantile(sorted_x, p):
    """Linear-interpolation quantile (type 7, same as NumPy's default)."""
    n = len(sorted_x)
    if n == 0:
        return None
    if n == 1:
        return sorted_x[0]
    h = (n - 1) * p
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    frac = h - lo
    return sorted_x[lo] + frac * (sorted_x[hi] - sorted_x[lo])


def ranks(values):
    """Average ranks (1-based) with tie handling."""
    n = len(values)
    order = sorted(range(n), key=lambda i: (values[i], i))
    out = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j + 2) / 2.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def trimmed_mean(x, prop=0.1):
    n = len(x)
    k = int(math.floor(prop * n))
    if n - 2 * k < 1:
        return None
    xs = sorted(x)[k:n - k] if k > 0 else sorted(x)
    return sum(xs) / len(xs)


# -------------------------------------------------------------- descriptive
def describe(x, alpha=ALPHA):
    n = len(x)
    if n == 0:
        return None
    xs = sorted(float(v) for v in x)
    m = sum(xs) / n
    out = {"n": n, "mean": m, "sum": sum(xs), "min": xs[0], "max": xs[-1],
           "range": xs[-1] - xs[0], "median": quantile(xs, 0.5),
           "q1": quantile(xs, 0.25), "q3": quantile(xs, 0.75)}
    out["iqr"] = out["q3"] - out["q1"]
    if n >= 2:
        ss = sum((v - m) ** 2 for v in xs)
        var = ss / (n - 1)
        sd = math.sqrt(var)
        se = sd / math.sqrt(n)
        tcrit = t_ppf(1.0 - alpha / 2.0, n - 1)
        out.update({"sd": sd, "variance": var, "se": se, "sd_ddof": 1,
                    "ci_95_mean": [m - tcrit * se, m + tcrit * se]})
        out["cv"] = sd / abs(m) if m != 0 else None
    else:
        out.update({"sd": None, "variance": None, "se": None, "ci_95_mean": None, "cv": None})
    out["trimmed_mean_10"] = trimmed_mean(xs, 0.1) if n >= 5 else None
    if n >= 3:
        m2 = sum((v - m) ** 2 for v in xs) / n
        if m2 > 0:
            m3 = sum((v - m) ** 3 for v in xs) / n
            g1 = m3 / m2 ** 1.5
            out["skewness"] = g1 * math.sqrt(n * (n - 1)) / (n - 2)
            if n >= 4:
                m4 = sum((v - m) ** 4 for v in xs) / n
                g2 = m4 / m2 ** 2 - 3.0
                out["kurtosis_excess"] = ((n + 1) * g2 + 6.0) * (n - 1) / ((n - 2) * (n - 3))
    return out


# ------------------------------------------------------------ normality tests
def _poly(cc, x):
    """Horner evaluation matching Algorithm AS 181.2 (cc[0] is the constant)."""
    ret = cc[0]
    p = x * cc[-1]
    for j in range(len(cc) - 2, 0, -1):
        p = (p + cc[j]) * x
    return ret + p


def shapiro_wilk(x):
    """Shapiro-Wilk W and p-value, following Royston (1995) AS R94.

    Coefficients a(i) follow the AS R94 normalisation (polynomials in
    1/sqrt(n)); the p-value uses the Royston log(1-W) approximation.
    Valid for 3 <= n <= 5000.
    """
    n = len(x)
    if n < 3 or n > 5000:
        return None
    xs = sorted(float(v) for v in x)
    nn2 = n // 2
    an = float(n)
    if n == 3:
        a = [0.0, 0.70710678]
    else:
        an25 = an + 0.25
        a = [0.0] + [norm_ppf((i - 0.375) / an25) for i in range(1, nn2 + 1)]
        summ2 = 2.0 * sum(v * v for v in a[1:])
        ssumm2 = math.sqrt(summ2)
        rsn = 1.0 / math.sqrt(an)
        c1 = [0.0, 0.221157, -0.147981, -2.07119, 4.434685, -2.706056]
        c2 = [0.0, 0.042981, -0.293762, -1.752461, 5.682633, -3.582633]
        a1 = _poly(c1, rsn) - a[1] / ssumm2
        if n > 5:
            i1 = 3
            a2 = -a[2] / ssumm2 + _poly(c2, rsn)
            denom = 1.0 - 2.0 * a1 * a1 - 2.0 * a2 * a2
            numer = summ2 - 2.0 * a[1] ** 2 - 2.0 * a[2] ** 2
            a[2] = a2
        else:
            i1 = 2
            denom = 1.0 - 2.0 * a1 * a1
            numer = summ2 - 2.0 * a[1] ** 2
        if denom <= 0 or numer <= 0:
            return None
        fac = math.sqrt(numer / denom)
        a[1] = a1
        for i in range(i1, nn2 + 1):
            a[i] = a[i] / (-fac)
    rng = xs[-1] - xs[0]
    if rng <= 1e-19:
        return None
    c = [0.0] * n
    for i in range(nn2):
        c[i] = -a[i + 1]
        c[n - 1 - i] = a[i + 1]
    xr = [v / rng for v in xs]
    sa = sum(c) / n
    sx = sum(xr) / n
    ssa = ssx = sax = 0.0
    for ci, xi in zip(c, xr):
        asa = ci - sa
        xsx = xi - sx
        ssa += asa * asa
        ssx += xsx * xsx
        sax += asa * xsx
    if ssa <= 0 or ssx <= 0:
        return None
    ssassx = math.sqrt(ssa * ssx)
    w1 = (ssassx - sax) * (ssassx + sax) / (ssa * ssx)
    w = 1.0 - w1
    w = min(1.0, max(0.0, w))
    if n == 3:
        pi6 = 1.90985931710274
        stqr = 1.04719755119660
        p = pi6 * (math.asin(math.sqrt(w)) - stqr)
        return {"W": w, "p_value": max(0.0, min(1.0, p)), "method": "shapiro_wilk_as_r94"}
    if w1 <= 0.0:
        return {"W": 1.0, "p_value": 1.0, "method": "shapiro_wilk_as_r94"}
    y = math.log(w1)
    xx = math.log(an)
    if n <= 11:
        gamma = -2.273 + 0.459 * an
        if y >= gamma:
            return {"W": w, "p_value": 1e-99, "method": "shapiro_wilk_as_r94"}
        y = -math.log(gamma - y)
        mu = _poly([0.544, -0.39978, 0.025054, -6.714e-4], an)
        sigma = math.exp(_poly([1.3822, -0.77857, 0.062767, -0.0020322], an))
    else:
        mu = _poly([-1.5861, -0.31082, -0.083751, 0.0038915], xx)
        sigma = math.exp(_poly([-0.4803, -0.082676, 0.0030302], xx))
    z = (y - mu) / sigma
    return {"W": w, "p_value": max(0.0, min(1.0, norm_sf(z))),
            "method": "shapiro_wilk_as_r94"}


def dagostino_k2(x):
    """D'Agostino-Pearson omnibus normality test (requires n >= 8)."""
    n = len(x)
    if n < 8:
        return None
    m = sum(x) / n
    m2 = sum((v - m) ** 2 for v in x) / n
    if m2 <= 0:
        return None
    m3 = sum((v - m) ** 3 for v in x) / n
    m4 = sum((v - m) ** 4 for v in x) / n
    b1 = m3 / m2 ** 1.5
    b2 = m4 / m2 ** 2
    y = b1 * math.sqrt((n + 1.0) * (n + 3.0) / (6.0 * (n - 2.0)))
    beta2 = 3.0 * (n * n + 27.0 * n - 70.0) * (n + 1.0) * (n + 3.0) / (
        (n - 2.0) * (n + 5.0) * (n + 7.0) * (n + 9.0))
    w2 = -1.0 + math.sqrt(2.0 * (beta2 - 1.0))
    if w2 <= 0:
        return None
    delta = 1.0 / math.sqrt(math.log(math.sqrt(w2)))
    alpha = math.sqrt(2.0 / (w2 - 1.0))
    z1 = delta * math.log(y / alpha + math.sqrt((y / alpha) ** 2 + 1.0))
    e = 3.0 - 6.0 / (n + 1.0)
    var = 24.0 * n * (n - 2.0) * (n - 3.0) / ((n + 1.0) ** 2 * (n + 3.0) * (n + 5.0))
    xx = (b2 - e) / math.sqrt(var)
    sb1 = (6.0 * (n * n - 5.0 * n + 2.0) / ((n + 7.0) * (n + 9.0))
           * math.sqrt(6.0 * (n + 3.0) * (n + 5.0) / (n * (n - 2.0) * (n - 3.0))))
    aa = 6.0 + 8.0 / sb1 * (2.0 / sb1 + math.sqrt(1.0 + 4.0 / (sb1 * sb1)))
    denom = 1.0 + xx * math.sqrt(2.0 / (aa - 4.0))
    term2 = (1.0 if denom >= 0 else -1.0) * ((1.0 - 2.0 / aa) / abs(denom)) ** (1.0 / 3.0)
    z2 = ((1.0 - 2.0 / (9.0 * aa)) - term2) / math.sqrt(2.0 / (9.0 * aa))
    k2 = z1 * z1 + z2 * z2
    return {"K2": k2, "p_value": chi2_sf(k2, 2), "skew_z": z1, "kurtosis_z": z2,
            "skewness": b1, "kurtosis_excess": b2 - 3.0, "method": "dagostino_pearson_k2"}


def normality_test(x):
    """Shapiro-Wilk for 3 <= n <= 5000; D'Agostino K2 otherwise."""
    n = len(x)
    if n < 3:
        return {"test": "none", "p_value": None, "note": "n < 3: normality not testable"}
    if n <= 5000:
        r = shapiro_wilk(x)
        if r is not None:
            r["test"] = "shapiro_wilk"
            r["n"] = n
            return r
    r = dagostino_k2(x)
    if r is None:
        return {"test": "none", "p_value": None, "note": "normality test not available", "n": n}
    r["test"] = "dagostino_k2"
    r["n"] = n
    return r


# ---------------------------------------------------- variance homogeneity
def _anova_f(groups):
    k = len(groups)
    ns = [len(g) for g in groups]
    total = sum(ns)
    if k < 2 or any(n < 1 for n in ns) or total <= k:
        return None
    grand = sum(sum(g) for g in groups) / total
    ssb = sum(n * (sum(g) / n - grand) ** 2 for g, n in zip(groups, ns))
    ssw = 0.0
    for g, n in zip(groups, ns):
        gm = sum(g) / n
        ssw += sum((v - gm) ** 2 for v in g)
    dfb, dfw = k - 1, total - k
    msb, msw = ssb / dfb, ssw / dfw
    if msw <= 0:
        return {"F": None, "p_value": None, "note": "within-group variance is zero"}
    f = msb / msw
    return {"F": f, "df1": dfb, "df2": dfw, "p_value": f_sf(f, dfb, dfw),
            "ss_between": ssb, "ss_within": ssw, "ss_total": ssb + ssw,
            "ms_between": msb, "ms_within": msw, "n": total, "k": k}


def levene(groups, center="median"):
    """Levene / Brown-Forsythe test on absolute deviations from group centre."""
    zs = []
    for g in groups:
        if len(g) < 2:
            return None
        if center == "median":
            xs = sorted(g)
            c = quantile(xs, 0.5)
        else:
            c = sum(g) / len(g)
        zs.append([abs(v - c) for v in g])
    r = _anova_f(zs)
    if r is None:
        return None
    r["center"] = center
    r["method"] = "levene_median" if center == "median" else "levene_mean"
    return r


def variance_ratio_test(x, y):
    """Two-sided F test for equal variances."""
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    v1, v2 = variance(x), variance(y)
    if v1 is None or v2 is None or v1 <= 0 or v2 <= 0:
        return None
    f = v1 / v2
    p = min(1.0, 2.0 * f_sf(f, n1 - 1, n2 - 1)) if f >= 1 else min(1.0, 2.0 * f_cdf(f, n1 - 1, n2 - 1))
    return {"F": f, "df1": n1 - 1, "df2": n2 - 1, "p_value": p,
            "variance_ratio": f, "sd_ratio": math.sqrt(f)}


# ---------------------------------------------------------- group tests
def anova_oneway(groups):
    r = _anova_f(groups)
    if r is None:
        return None
    if r.get("F") is None:
        return r
    k = len(groups)
    sst = r["ss_total"]
    eta2 = r["ss_between"] / sst if sst > 0 else None
    omega2 = None
    if sst + r["ms_within"] > 0:
        omega2 = max(0.0, (r["ss_between"] - (k - 1) * r["ms_within"]) / (sst + r["ms_within"]))
    r.update({"eta_squared": eta2, "omega_squared": omega2, "method": "oneway_anova"})
    return r


def welch_anova(groups):
    k = len(groups)
    if k < 2:
        return None
    stats = []
    for g in groups:
        n = len(g)
        if n < 2:
            return None
        m = sum(g) / n
        s2 = sum((v - m) ** 2 for v in g) / (n - 1)
        if s2 <= 0:
            return {"F": None, "p_value": None, "note": "zero variance in a group"}
        stats.append((n, m, s2))
    w = sum(n / s2 for n, m, s2 in stats)
    mw = sum((n / s2) * m for n, m, s2 in stats) / w
    num = sum((n / s2) * (m - mw) ** 2 for n, m, s2 in stats) / (k - 1)
    lam = sum((1.0 - (n / s2) / w) ** 2 / (n - 1) for n, m, s2 in stats)
    den = 1.0 + 2.0 * (k - 2) / (k * k - 1.0) * lam
    f = num / den
    df1 = k - 1
    df2 = (k * k - 1.0) / (3.0 * lam) if lam > 0 else float("inf")
    return {"F": f, "df1": df1, "df2": df2, "p_value": f_sf(f, df1, df2),
            "method": "welch_anova"}


def kruskal(groups):
    k = len(groups)
    if k < 2 or any(len(g) < 1 for g in groups):
        return None
    allv = []
    for gi, g in enumerate(groups):
        for v in g:
            allv.append((v, gi))
    total = len(allv)
    if total <= k:
        return None
    rs = ranks([v for v, _ in allv])
    rsum = [0.0] * k
    for (v, gi), r in zip(allv, rs):
        rsum[gi] += r
    h = 12.0 / (total * (total + 1.0)) * sum(rsum[j] ** 2 / len(groups[j]) for j in range(k)) - 3.0 * (total + 1.0)
    counts = {}
    for v, _ in allv:
        counts[v] = counts.get(v, 0) + 1
    tie = sum(t ** 3 - t for t in counts.values() if t > 1)
    c = 1.0 - tie / (total ** 3 - total) if total > 1 else 1.0
    if c > 0:
        h = h / c
    df = k - 1
    p = chi2_sf(h, df) if h > 0 else 1.0
    return {"H": h, "df": df, "p_value": p, "n": total,
            "epsilon_squared": h / (total - 1) if total > 1 else None,
            "method": "kruskal_wallis"}


def mann_whitney(x, y):
    """Two-sided Mann-Whitney U.  Exact when no ties and small; else asymptotic."""
    n1, n2 = len(x), len(y)
    if n1 < 1 or n2 < 1:
        return None
    total = n1 + n2
    combined = [(v, 0) for v in x] + [(v, 1) for v in y]
    vals = [v for v, _ in combined]
    rs = ranks(vals)
    r1 = sum(r for r, (_, g) in zip(rs, combined) if g == 0)
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    umin = min(u1, u2)
    counts = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    ties = any(t > 1 for t in counts.values())
    p = None
    method = None
    if not ties and min(n1, n2) <= 10 and n1 * n2 <= 250:
        k = min(n1, n2)
        target = int(round(umin)) + k * (k + 1) // 2
        dp = [[0] * (target + 1) for _ in range(k + 1)]
        dp[0][0] = 1
        for r in range(1, total + 1):
            for kk in range(min(k, r), 0, -1):
                prev = dp[kk - 1]
                cur = dp[kk]
                for s in range(target, r - 1, -1):
                    cur[s] += prev[s - r]
        count = sum(dp[k])
        denom = math.comb(total, k)
        p = min(1.0, 2.0 * count / denom)
        method = "exact"
    else:
        mu = n1 * n2 / 2.0
        tie_term = sum(t ** 3 - t for t in counts.values() if t > 1)
        var = n1 * n2 / 12.0 * ((total + 1.0) - tie_term / (total * (total - 1.0))) if total > 1 else 0.0
        if var <= 0:
            auc0 = u1 / (n1 * n2)
            return {"U1": u1, "U2": u2, "U": umin, "p_value": None,
                    "note": "zero variance: all observations tied",
                    "method": "zero_variance_tied", "n1": n1, "n2": n2,
                    "auc": auc0, "rank_biserial_r": 2.0 * auc0 - 1.0}
        z = (abs(u1 - mu) - 0.5) / math.sqrt(var)
        p = min(1.0, 2.0 * norm_sf(max(0.0, z))) if z > 0 else 1.0
        method = "asymptotic_tie_corrected"
    auc = u1 / (n1 * n2)
    return {"U1": u1, "U2": u2, "U": umin, "p_value": p, "method": method,
            "n1": n1, "n2": n2, "auc": auc, "rank_biserial_r": 2.0 * auc - 1.0}


def wilcoxon_signed_rank(d):
    """Two-sided Wilcoxon signed-rank test.  Exact (no ties) for n <= 20."""
    zeros = sum(1 for v in d if v == 0)
    d = [v for v in d if v != 0]
    n = len(d)
    if n < 1:
        return {"W_plus": None, "p_value": None, "note": "all differences are zero", "zeros_dropped": zeros}
    absd = [abs(v) for v in d]
    rs = ranks(absd)
    wplus = sum(r for v, r in zip(d, rs) if v > 0)
    wminus = sum(r for v, r in zip(d, rs) if v < 0)
    t_stat = min(wplus, wminus)
    counts = {}
    for v in absd:
        counts[v] = counts.get(v, 0) + 1
    ties = any(t > 1 for t in counts.values())
    if n <= 30:
        # exact null distribution over doubled ranks (average ranks are multiples of 0.5, so ties are handled)
        weights = [int(round(2.0 * r)) for r in rs]
        total_s = sum(weights)
        ways = [0] * (total_s + 1)
        ways[0] = 1
        for w in weights:
            for s in range(total_s, w - 1, -1):
                ways[s] += ways[s - w]
        cut = int(round(2.0 * t_stat))
        p = min(1.0, 2.0 * sum(ways[:cut + 1]) / (2 ** n))
        method = "exact"
    else:
        mu = n * (n + 1) / 4.0
        tie_term = sum(t ** 3 - t for t in counts.values() if t > 1)
        var = n * (n + 1) * (2 * n + 1) / 24.0 - tie_term / 48.0
        if var <= 0:
            return {"W_plus": wplus, "p_value": None, "note": "zero variance"}
        z = (abs(wplus - mu) - 0.5) / math.sqrt(var)
        p = min(1.0, 2.0 * norm_sf(max(0.0, z))) if z > 0 else 1.0
        method = "asymptotic_tie_corrected"
    maxw = n * (n + 1) / 2.0
    return {"W_plus": wplus, "W_minus": wminus, "T": t_stat, "p_value": p, "method": method,
            "n_nonzero": n, "zeros_dropped": zeros,
            "rank_biserial_r": (2.0 * wplus / maxw - 1.0) if maxw > 0 else None}


def chi2_contingency(table, yates=False):
    rows = len(table)
    cols = len(table[0]) if rows else 0
    if rows < 1 or cols < 1 or any(len(r) != cols for r in table):
        return None
    n = sum(sum(r) for r in table)
    if n <= 0:
        return None
    row_sums = [sum(r) for r in table]
    col_sums = [sum(table[i][j] for i in range(rows)) for j in range(cols)]
    expected = [[row_sums[i] * col_sums[j] / n for j in range(cols)] for i in range(rows)]
    chi2 = 0.0
    for i in range(rows):
        for j in range(cols):
            e = expected[i][j]
            if e <= 0:
                return None
            o = table[i][j]
            diff = max(0.0, abs(o - e) - 0.5) if (yates and rows == 2 and cols == 2) else (o - e)
            chi2 += diff * diff / e
    df = (rows - 1) * (cols - 1)
    p = chi2_sf(chi2, df) if chi2 > 0 else 1.0
    min_e = min(min(r) for r in expected)
    cells = rows * cols
    pct_lt5 = sum(1 for r in expected for e in r if e < 5.0) / cells
    k = min(rows, cols) - 1
    v = math.sqrt(chi2 / (n * k)) if k > 0 else None
    v_bc = None
    if k > 0 and n > 1:
        phi2 = chi2 / n
        corrected = max(0.0, phi2 - (rows - 1) * (cols - 1) / (n - 1))
        v_bc = math.sqrt(corrected / k)
    return {"chi2": chi2, "df": df, "p_value": p, "n": n, "expected": expected,
            "min_expected": min_e, "pct_expected_lt5": pct_lt5,
            "cramers_v": v, "cramers_v_bias_corrected": v_bc,
            "yates_correction": bool(yates and rows == 2 and cols == 2),
            "method": "chi_square_yates" if (yates and rows == 2 and cols == 2) else "chi_square"}


def fisher_exact_2x2(a, b, c, d):
    """Two-sided Fisher exact test for [[a, b], [c, d]] plus odds ratios."""
    n = a + b + c + d
    if n <= 0 or min(a, b, c, d) < 0:
        return None
    r1 = a + b
    c1 = a + c
    denom = math.comb(n, c1)
    if denom == 0:
        return None

    def pmf(k):
        return math.comb(r1, k) * math.comb(n - r1, c1 - k) / denom

    p_obs = pmf(a)
    lo = max(0, c1 - (n - r1))
    hi = min(r1, c1)
    p = 0.0
    for k in range(lo, hi + 1):
        pk = pmf(k)
        if pk <= p_obs * (1.0 + 1e-9):
            p += pk
    odds_raw = (a * d) / (b * c) if b * c > 0 else None
    aa, bb, cc, dd = a + 0.5, b + 0.5, c + 0.5, d + 0.5
    or_corr = (aa * dd) / (bb * cc)
    se = math.sqrt(1.0 / aa + 1.0 / bb + 1.0 / cc + 1.0 / dd)
    ci = [math.exp(math.log(or_corr) - Z_975 * se), math.exp(math.log(or_corr) + Z_975 * se)]
    return {"p_value": min(1.0, p), "odds_ratio": odds_raw,
            "odds_ratio_haldane": or_corr, "odds_ratio_ci_95": ci,
            "ci_method": "woolf_logit_haldane_0.5", "n": n, "method": "fisher_exact_two_sided"}


def two_proportion_test(k1, n1, k2, n2):
    """Two-proportion z test (pooled) with Wald CI for the difference."""
    if n1 <= 0 or n2 <= 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    pool = (k1 + k2) / (n1 + n2)
    se_pool = math.sqrt(pool * (1 - pool) * (1.0 / n1 + 1.0 / n2))
    diff = p1 - p2
    if se_pool <= 0:
        return {"diff": diff, "z": None, "p_value": None, "note": "pooled proportion is 0 or 1"}
    z = diff / se_pool
    se_wald = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    return {"diff": diff, "z": z, "p_value": min(1.0, 2.0 * norm_sf(abs(z))),
            "se_pooled": se_pool, "ci_95": [diff - Z_975 * se_wald, diff + Z_975 * se_wald],
            "p1": p1, "p2": p2, "n1": n1, "n2": n2,
            "ci_95_p1_wilson": wilson_interval(k1, n1), "ci_95_p2_wilson": wilson_interval(k2, n2),
            "method": "two_proportion_z_pooled"}


# ------------------------------------------------------ correlation / OLS
def pearson(x, y):
    n = len(x)
    if n != len(y) or n < 3:
        return None
    mx = sum(x) / n
    my = sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    if sxx <= 0 or syy <= 0:
        return None
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    p = 0.0 if abs(r) >= 1.0 else t_two_sided(r * math.sqrt((n - 2) / (1.0 - r * r)), n - 2)
    ci = None
    if n > 3 and abs(r) < 1.0:
        z = math.atanh(r)
        se = 1.0 / math.sqrt(n - 3)
        ci = [math.tanh(z - Z_975 * se), math.tanh(z + Z_975 * se)]
    return {"r": r, "p_value": p, "n": n, "df": n - 2, "ci_95": ci,
            "ci_method": "fisher_z", "r_squared": r * r, "method": "pearson"}


def spearman(x, y):
    n = len(x)
    if n != len(y) or n < 3:
        return None
    rx, ry = ranks(x), ranks(y)
    base = pearson(rx, ry)
    if base is None:
        return None
    rho = base["r"]
    # SciPy-style t approximation, df = n - 2 (same convention as scipy.stats.spearmanr)
    p = 0.0 if abs(rho) >= 1.0 else t_two_sided(rho * math.sqrt((n - 2) / (1.0 - rho * rho)), n - 2)
    ci = None
    if n > 3 and abs(rho) < 1.0:
        z = math.atanh(rho)
        se = 1.0 / math.sqrt(n - 3)
        ci = [math.tanh(z - Z_975 * se), math.tanh(z + Z_975 * se)]
    return {"rho": rho, "p_value": p, "n": n, "ci_95": ci,
            "ci_method": "fisher_z_approx", "method": "spearman"}


def kendall_tau_b(x, y):
    n = len(x)
    if n != len(y) or n < 3:
        return None
    # O(n log n) pair counting with a Fenwick tree over y-ranks; rows are
    # processed in ascending x groups so equal-x pairs never count as concordant.
    ys = sorted(set(y))
    yidx = {v: i + 1 for i, v in enumerate(ys)}
    order = sorted(range(n), key=lambda i: x[i])
    size = len(ys)
    bit = [0] * (size + 1)
    seen = 0
    concordant = discordant = ties_y = 0
    tx = txy = 0
    i = 0
    while i < n:
        j = i
        xv = x[order[i]]
        while j < n and x[order[j]] == xv:
            j += 1
        g = j - i
        if g > 1:
            tx += g * (g - 1) // 2
            cnt = {}
            for k in range(i, j):
                yv = y[order[k]]
                cnt[yv] = cnt.get(yv, 0) + 1
            for c in cnt.values():
                if c > 1:
                    txy += c * (c - 1) // 2
        for k in range(i, j):
            yi = yidx[y[order[k]]]
            s = s2 = 0
            m = yi - 1
            while m > 0:
                s += bit[m]
                m -= m & -m
            m = yi
            while m > 0:
                s2 += bit[m]
                m -= m & -m
            concordant += s
            discordant += seen - s2
            ties_y += s2 - s
        for k in range(i, j):
            m = yidx[y[order[k]]]
            while m <= size:
                bit[m] += 1
                m += m & -m
        seen += g
        i = j
    ties_x = tx - txy
    denom = math.sqrt((concordant + discordant + ties_x) * (concordant + discordant + ties_y))
    if denom <= 0:
        return None
    tau = (concordant - discordant) / denom
    def _tie_stats(vals):
        cnt = {}
        for v in vals:
            cnt[v] = cnt.get(v, 0) + 1
        t0 = t1 = t2 = 0.0
        for t in cnt.values():
            if t > 1:
                t0 += t * (t - 1) / 2.0
                t1 += t * (t - 1.0) * (t - 2.0)
                t2 += t * (t - 1.0) * (2.0 * t + 5.0)
        return t0, t1, t2
    xtie, x0, x1 = _tie_stats(x)
    ytie, y0, y1 = _tie_stats(y)
    m = n * (n - 1.0)
    var = ((m * (2.0 * n + 5.0) - x1 - y1) / 18.0
           + 2.0 * xtie * ytie / m + x0 * y0 / (9.0 * m * (n - 2.0)))
    if var <= 0:
        return None
    z = (concordant - discordant) / math.sqrt(var)
    return {"tau": tau, "p_value": min(1.0, 2.0 * norm_sf(abs(z))), "n": n,
            "method": "kendall_tau_b_asymptotic_tie_corrected"}


def _invert(matrix):
    """Gauss-Jordan inverse with partial pivoting; None if singular."""
    n = len(matrix)
    a = [list(row) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
        pv = a[col][col]
        a[col] = [v / pv for v in a[col]]
        for r in range(n):
            if r != col and a[r][col] != 0.0:
                factor = a[r][col]
                a[r] = [vr - factor * vc for vr, vc in zip(a[r], a[col])]
    return [row[n:] for row in a]


def ols(y, xcols, names=None):
    """Ordinary least squares with intercept, t tests and 95% CIs."""
    n = len(y)
    k = len(xcols)
    if names is None:
        names = ["x%d" % (i + 1) for i in range(k)]
    p = k + 1
    if n <= p:
        return {"error": "insufficient observations", "n": n, "p": p}
    X = [[1.0] + [xcols[j][i] for j in range(k)] for i in range(n)]
    xtx = [[sum(X[m][i] * X[m][j] for m in range(n)) for j in range(p)] for i in range(p)]
    xty = [sum(X[m][i] * y[m] for m in range(n)) for i in range(p)]
    inv = _invert(xtx)
    if inv is None:
        return {"error": "singular design matrix (collinear predictors or constant column)"}
    beta = [sum(inv[i][j] * xty[j] for j in range(p)) for i in range(p)]
    fitted = [sum(X[m][i] * beta[i] for i in range(p)) for m in range(n)]
    resid = [y[m] - fitted[m] for m in range(n)]
    rss = sum(r * r for r in resid)
    ybar = sum(y) / n
    sst = sum((v - ybar) ** 2 for v in y)
    df = n - p
    s2 = rss / df
    se = [math.sqrt(max(0.0, s2 * inv[i][i])) for i in range(p)]
    tvals = [beta[i] / se[i] if se[i] > 0 else None for i in range(p)]
    pvals = [t_two_sided(tvals[i], df) if tvals[i] is not None else None for i in range(p)]
    tcrit = t_ppf(0.975, df)
    ci = [[beta[i] - tcrit * se[i], beta[i] + tcrit * se[i]] for i in range(p)]
    r2 = 1.0 - rss / sst if sst > 0 else None
    adj = 1.0 - (1.0 - r2) * (n - 1) / df if r2 is not None else None
    f_stat = ((sst - rss) / (p - 1)) / (rss / df) if rss > 0 and p > 1 else None
    f_p = f_sf(f_stat, p - 1, df) if f_stat is not None else None
    sdy = stdev(y)
    std_beta = []
    for j in range(k):
        sdx = stdev(xcols[j])
        std_beta.append(beta[j + 1] * sdx / sdy if sdx and sdy and sdy > 0 else None)
    return {"names": ["intercept"] + names, "coefficients": beta, "se": se,
            "t": tvals, "p_value": pvals, "ci_95": ci,
            "standardized_beta": [None] + std_beta,
            "r_squared": r2, "adj_r_squared": adj, "f": f_stat, "f_p_value": f_p,
            "n": n, "df_resid": df, "residual_sd": math.sqrt(s2), "rss": rss,
            "residuals": resid, "method": "ols"}


# -------------------------------------------------------------- effect sizes
def pooled_sd(x, y):
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    v1, v2 = variance(x), variance(y)
    if v1 is None or v2 is None:
        return None
    return math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))


_SQRT2 = math.sqrt(2.0)


def noncentral_t_cdf(t, df, nc):
    """CDF of the non-central t via the Lenth (AS 243) Poisson-beta series.

    The incomplete-beta terms I_y(j+1/2, df/2), I_y(j+1, df/2) are summed by a
    downward recurrence from a high starting index (one betainc call plus O(emax)
    log-space terms), ~8x faster than one betainc per j with identical accuracy."""
    if t < 0:
        return 1.0 - noncentral_t_cdf(-t, df, -nc)
    if t == 0.0:
        return norm_cdf(-nc)
    y = t * t / (t * t + df)
    lam = 0.5 * nc * nc
    emax = int(lam + 12.0 * math.sqrt(lam) + 60.0)
    b = df / 2.0
    m = emax + 25
    lx = math.log(y)
    l1x = math.log1p(-y) if y < 1.0 else -1e10
    lb = math.lgamma(b)
    lg = math.lgamma
    i05 = [0.0] * (emax + 1)
    i10 = [0.0] * (emax + 1)
    acc05 = betainc(m + 0.5, b, y)
    acc10 = betainc(m + 1.0, b, y)
    for k in range(m - 1, -1, -1):
        a05 = k + 0.5
        acc05 += math.exp(a05 * lx + b * l1x - math.log(a05) - lg(a05) - lb + lg(a05 + b))
        a10 = k + 1.0
        acc10 += math.exp(a10 * lx + b * l1x - math.log(a10) - lg(a10) - lb + lg(a10 + b))
        if k <= emax:
            i05[k] = acc05
            i10[k] = acc10
    tot = norm_cdf(-nc)
    if lam > 0.0:
        log_lam = math.log(lam)
        cut = -0.5 * math.log(2.0 * math.pi * lam) - 45.0
        for j in range(0, emax + 1):
            base = j * log_lam - lam
            lp = base - lg(j + 1.0)
            if lp > cut:
                tot += 0.5 * math.exp(lp) * i05[j]
            lq = base - lg(j + 1.5)
            if lq > cut:
                tot += 0.5 * (nc / _SQRT2) * math.exp(lq) * i10[j]
    else:
        tot += 0.5 * i05[0] + 0.5 * (nc / _SQRT2) / math.gamma(1.5) * i10[0]
    return min(1.0, max(0.0, tot))


def _solve_nc(target, t_abs, df, tol=1e-7):
    """Solve noncentral_t_cdf(t_abs, df, nc) == target (the CDF decreases in nc)."""
    lo, hi = -2.0, 2.0
    flo = noncentral_t_cdf(t_abs, df, lo)
    fhi = noncentral_t_cdf(t_abs, df, hi)
    step = 4.0
    while flo < target:
        hi, fhi = lo, flo
        lo -= step
        flo = noncentral_t_cdf(t_abs, df, lo)
        step *= 2.0
    step = 4.0
    while fhi > target:
        lo, flo = hi, fhi
        hi += step
        fhi = noncentral_t_cdf(t_abs, df, hi)
        step *= 2.0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        fm = noncentral_t_cdf(t_abs, df, mid)
        if fm > target:
            lo, flo = mid, fm
        else:
            hi, fhi = mid, fm
        if hi - lo <= tol * (1.0 + abs(mid)):
            break
    return 0.5 * (lo + hi)


def noncentral_t_ci(t_obs, df, alpha=ALPHA):
    """Two-sided (1-alpha) CI for the non-centrality parameter."""
    t_abs = abs(t_obs)
    nc_lo_abs = _solve_nc(1.0 - alpha / 2.0, t_abs, df)
    nc_hi_abs = _solve_nc(alpha / 2.0, t_abs, df)
    if t_obs >= 0:
        return [nc_lo_abs, nc_hi_abs]
    return [-nc_hi_abs, -nc_lo_abs]


def cohens_d(x, y, with_ci=True):
    """Cohen's d (pooled SD) with Hedges g; non-central t CI unless with_ci=False."""
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    sp = pooled_sd(x, y)
    if sp is None or sp <= 0:
        return None
    diff = mean(x) - mean(y)
    d = diff / sp
    df = n1 + n2 - 2
    j = 1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0)
    out = {"d": d, "g": d * j, "j_correction": j, "sd_pooled": sp, "mean_diff": diff,
           "ci_95": None, "ci_95_g": None, "ci_method": "not_computed", "df": df, "n1": n1, "n2": n2}
    if with_ci:
        n_eff = n1 * n2 / (n1 + n2)
        lo, hi = noncentral_t_ci(d * math.sqrt(n_eff), df)
        ci_d = [lo / math.sqrt(n_eff), hi / math.sqrt(n_eff)]
        out.update({"ci_95": ci_d, "ci_95_g": [ci_d[0] * j, ci_d[1] * j], "ci_method": "noncentral_t"})
    return out


def cohens_d_point(x, y):
    """Point-only Cohen's d / Hedges g (no non-central t CI) for post-hoc tables."""
    return cohens_d(x, y, with_ci=False)


def paired_effect(d):
    n = len(d)
    if n < 2:
        return None
    m = mean(d)
    sd = stdev(d)
    if sd is None or sd <= 0:
        return None
    dz = m / sd
    df = n - 1
    lo, hi = noncentral_t_ci(dz * math.sqrt(n), df)
    return {"d_z": dz, "mean_diff": m, "sd_diff": sd,
            "ci_95_dz": [lo / math.sqrt(n), hi / math.sqrt(n)],
            "ci_method": "noncentral_t", "df": df}


# ---------------------------------------------------------- bootstrap helper
def bootstrap_ci(stat_fn, arrays, n_boot=1000, alpha=ALPHA, seed=BOOT_SEED):
    """Deterministic percentile bootstrap CI (fixed seed, pure Python)."""
    rng = random.Random(seed)
    sizes = [len(a) for a in arrays]
    stats = []
    for _ in range(n_boot):
        sample = []
        for arr, n in zip(arrays, sizes):
            sample.append([arr[rng.randrange(n)] for _ in range(n)])
        try:
            v = stat_fn(*sample)
        except (ValueError, ZeroDivisionError, IndexError):
            v = None
        if isinstance(v, (int, float)) and math.isfinite(v):
            stats.append(float(v))
    if len(stats) < 25:
        return None
    stats.sort()
    return [quantile(stats, alpha / 2.0), quantile(stats, 1.0 - alpha / 2.0)]


# ------------------------------------------------------------- interpretation
def magnitude_d(d):
    a = abs(d)
    if a < 0.2:
        return "negligible"
    if a < 0.5:
        return "small"
    if a < 0.8:
        return "medium"
    return "large"


def magnitude_r(r):
    a = abs(r)
    if a < 0.1:
        return "negligible"
    if a < 0.3:
        return "small"
    if a < 0.5:
        return "medium"
    return "large"


def magnitude_eta2(e):
    if e is None:
        return None
    if e < 0.01:
        return "negligible"
    if e < 0.06:
        return "small"
    if e < 0.14:
        return "medium"
    return "large"


def magnitude_v(v, df_star):
    if v is None:
        return None
    table = {1: (0.1, 0.3, 0.5), 2: (0.07, 0.21, 0.35), 3: (0.06, 0.17, 0.29),
             4: (0.05, 0.15, 0.25)}
    small, medium, large = table.get(min(max(df_star, 1), 4), (0.05, 0.15, 0.25))
    if v < small:
        return "negligible"
    if v < medium:
        return "small"
    if v < large:
        return "medium"
    return "large"
