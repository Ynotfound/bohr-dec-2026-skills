"""Pure-stdlib distribution helpers for the methods/statistics audit skill.

All functions deterministic, offline, Python 3.10+ standard library only.
"""
import math


def _betacf(a, b, x):
    maxit, eps, fpmin = 300, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < eps:
            break
    return h


def betai(a, b, x):
    """Regularized incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    if df is None or df <= 0:
        raise ValueError('df must be positive')
    t = abs(float(t))
    if t == 0.0:
        return 1.0
    x = df / (df + t * t)
    return betai(df / 2.0, 0.5, x)


def f_upper_p(f, d1, d2):
    if d1 <= 0 or d2 <= 0:
        raise ValueError('df must be positive')
    if f <= 0.0:
        return 1.0
    x = d2 / (d2 + d1 * f)
    return betai(d2 / 2.0, d1 / 2.0, x)


def _gser(a, x):
    ap = a
    s = 1.0 / a
    d = s
    for _ in range(600):
        ap += 1.0
        d *= x / ap
        s += d
        if abs(d) < abs(s) * 1e-15:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a, x):
    fpmin = 1e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 600):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_upper_p(x, df):
    if df is None or df <= 0:
        raise ValueError('df must be positive')
    if x <= 0.0:
        return 1.0
    a, y = df / 2.0, x / 2.0
    if y < a + 1.0:
        return 1.0 - _gser(a, y)
    return _gcf(a, y)


def z_two_sided_p(z):
    return math.erfc(abs(float(z)) / math.sqrt(2.0))


def r_two_sided_p(r, df):
    """Two-sided p for a correlation with df = n - 2 (or n itself if n passed)."""
    if df is None or df <= 0 or abs(r) >= 1.0:
        return None
    t = abs(r) * math.sqrt(df / (1.0 - r * r))
    return t_two_sided_p(t, df)


def welch_t(m1, s1, n1, m2, s2, n2):
    """Return (t, df_welch) from group means, SDs and ns; None if undefined."""
    if min(n1, n2) < 2 or s1 < 0 or s2 < 0:
        return None, None
    v1, v2 = s1 * s1 / n1, s2 * s2 / n2
    se2 = v1 + v2
    if se2 <= 0:
        return None, None
    t = (m1 - m2) / math.sqrt(se2)
    den = v1 * v1 / (n1 - 1) + v2 * v2 / (n2 - 1)
    df = (se2 * se2 / den) if den > 0 else None
    return t, df


def pearson_2x2(a, b, c, d):
    """Pearson chi-square (no continuity correction) and min expected count."""
    n = a + b + c + d
    if min(a, b, c, d) < 0 or n <= 0:
        return None, None
    r1, r2, c1, c2 = a + b, c + d, a + c, b + d
    if r1 * r2 * c1 * c2 == 0:
        return None, None
    chi2 = n * (a * d - b * c) ** 2 / (r1 * r2 * c1 * c2)
    exp_min = min(r1 * c1, r1 * c2, r2 * c1, r2 * c2) / float(n)
    return chi2, exp_min


def ci_mid_halfwidth(lo, hi):
    return (lo + hi) / 2.0, (hi - lo) / 2.0


def selfcheck():
    """Verify critical values against textbook cutoffs; returns list of failures."""
    bad = []
    probes = [
        ('t(2.2281,10)~0.05', t_two_sided_p(2.2281, 10), 0.05, 0.002),
        ('t(2.0,1000)~0.0455', t_two_sided_p(2.0, 1000), 0.0455, 0.002),
        ('chi2(3.8415,1)~0.05', chi2_upper_p(3.8415, 1), 0.05, 0.001),
        ('chi2(5.9915,2)~0.05', chi2_upper_p(5.9915, 2), 0.05, 0.001),
        ('F(4.9646,1,10)~0.05', f_upper_p(4.9646, 1, 10), 0.05, 0.002),
        ('z(1.95996)~0.05', z_two_sided_p(1.95996), 0.05, 0.001),
        ('r(0.4438,18)~0.05', r_two_sided_p(0.4438, 18), 0.05, 0.002),
    ]
    for name, got, want, tol in probes:
        if got is None or abs(got - want) > tol:
            bad.append('%s got %r want %r' % (name, got, want))
    # Welch t from summary stats: mean 5.0 (sd 1.5, n 30) vs 4.0 (sd 1.2, n 30)
    t, df = welch_t(5.0, 1.5, 30, 4.0, 1.2, 30)
    if t is None or abs(t - 2.8513) > 0.01:
        bad.append('welch_t got %r' % (t,))
    if df is None or not (53.0 < df < 60.0):
        bad.append('welch df got %r' % (df,))
    chi2, emin = pearson_2x2(10, 20, 20, 10)
    if chi2 is None or abs(chi2 - 6.6667) > 0.01:
        bad.append('pearson_2x2 got %r' % (chi2,))
    return bad


if __name__ == '__main__':
    fails = selfcheck()
    for line in fails:
        print('FAIL', line)
    print('msstats selfcheck', 'ok' if not fails else 'failed', 'probes=9')
    raise SystemExit(1 if fails else 0)
