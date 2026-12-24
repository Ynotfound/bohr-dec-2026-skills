'''vk_stats: deterministic standard-library inference helpers for annotating group comparisons.

Used by vk_chart (annotations) and vk_check (independent recomputation):
two-sided Welch t-tests, one-way ANOVA, Kruskal-Wallis (rank fallback), Holm adjustment,
star symbols and a compact letter display (exact maximal cliques, <= 8 groups).
No external dependencies, no randomness, identical output on every run.
'''
import math

ALPHA = 0.05
MAX_GROUPS = 8


def _finite(x):
    return isinstance(x, (int, float)) and x == x and x not in (float('inf'), float('-inf'))


def _betacf(a, b, x):
    '''Continued fraction for the incomplete beta function (Lentz iteration).'''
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
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betai(a, b, x):
    '''Regularised incomplete beta function I_x(a, b).'''
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    bt = math.exp(lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    '''Two-sided p-value for Student's t with df degrees of freedom.'''
    if df is None or df <= 0 or t is None or not _finite(t):
        return None
    x = df / (df + t * t)
    return max(0.0, min(1.0, betai(0.5 * df, 0.5, x)))


def f_sf(f, d1, d2):
    '''Upper-tail p-value of the F distribution.'''
    if f is None or d1 is None or d2 is None or d1 <= 0 or d2 <= 0 or not _finite(f):
        return None
    if f <= 0:
        return 1.0
    x = d2 / (d2 + d1 * f)
    return max(0.0, min(1.0, betai(0.5 * d2, 0.5 * d1, x)))


def gammaincc(a, x):
    '''Regularised upper incomplete gamma function Q(a, x).'''
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        ap, s, term = a, 1.0 / a, 1.0 / a
        for _ in range(400):
            ap += 1.0
            term *= x / ap
            s += term
            if abs(term) < abs(s) * 1e-16:
                break
        p = s * math.exp(-x + a * math.log(x) - math.lgamma(a))
        return max(0.0, min(1.0, 1.0 - p))
    b = x + 1.0 - a
    c = 1.0 / 1e-300
    d = 1.0 / b if abs(b) > 1e-300 else 1e300
    h = d
    for i in range(1, 400):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-300:
            d = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-16:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return max(0.0, min(1.0, q))


def chi2_sf(x, k):
    '''Upper-tail p-value of the chi-square distribution with k degrees of freedom.'''
    if x is None or k is None or k <= 0 or not _finite(x):
        return None
    if x <= 0:
        return 1.0
    return gammaincc(0.5 * k, 0.5 * x)


def summarize_vals(vals):
    xs = [float(v) for v in vals if v is not None and _finite(float(v))] if vals else []
    n = len(xs)
    if n == 0:
        return {'n': 0, 'mean': None, 'sd': None}
    m = sum(xs) / n
    if n < 2:
        return {'n': n, 'mean': m, 'sd': 0.0}
    var = sum((v - m) ** 2 for v in xs) / (n - 1)
    return {'n': n, 'mean': m, 'sd': math.sqrt(max(0.0, var))}


def _t_crit95(df):
    '''Two-sided 95% critical value of Student's t by bisection (no lookup tables).'''
    lo, hi = 0.0, 200.0
    for _ in range(80):
        mid = (lo + hi) / 2.0
        p = t_two_sided_p(mid, df)
        if p is not None and p > 0.05:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def welch_t(xs, ys):
    '''Two-sided Welch t-test (unequal variances), 95% CI of the mean difference and Cohen's d.'''
    a, b = summarize_vals(xs), summarize_vals(ys)
    if a['n'] < 3 or b['n'] < 3:
        return None
    va, vb = a['sd'] ** 2, b['sd'] ** 2
    se2 = va / a['n'] + vb / b['n']
    if se2 <= 0:
        return None
    diff = a['mean'] - b['mean']
    se = math.sqrt(se2)
    t = diff / se
    df = se2 ** 2 / ((va / a['n']) ** 2 / (a['n'] - 1) + (vb / b['n']) ** 2 / (b['n'] - 1))
    p = t_two_sided_p(t, df)
    tc = _t_crit95(df)
    sp2 = ((a['n'] - 1) * va + (b['n'] - 1) * vb) / (a['n'] + b['n'] - 2)
    d = (diff / math.sqrt(sp2)) if sp2 > 0 else None
    return {'diff': diff, 'se': se, 't': t, 'df': df, 'p': p, 'ci95': [diff - tc * se, diff + tc * se], 'cohen_d': d, 'n_a': a['n'], 'n_b': b['n']}


def anova_oneway(groups):
    '''Classic one-way ANOVA: F, df1, df2, p and eta-squared. groups is a list of value lists.'''
    gs = [[float(v) for v in g if v is not None and _finite(float(v))] for g in groups]
    gs = [g for g in gs if len(g) >= 3]
    k = len(gs)
    if k < 2:
        return None
    n = sum(len(g) for g in gs)
    if n - k < 1:
        return None
    means = [sum(g) / len(g) for g in gs]
    grand = sum(means[i] * len(gs[i]) for i in range(k)) / n
    ssb = sum(len(gs[i]) * (means[i] - grand) ** 2 for i in range(k))
    ssw = sum(sum((v - means[i]) ** 2 for v in gs[i]) for i in range(k))
    if ssw <= 0:
        return None
    df1, df2 = k - 1, n - k
    f = (ssb / df1) / (ssw / df2)
    p = f_sf(f, df1, df2)
    sst = ssb + ssw
    return {'method': 'one_way_anova', 'F': f, 'df1': df1, 'df2': df2, 'p': p, 'eta2': (ssb / sst if sst > 0 else None), 'k': k, 'n': n}


def kruskal(groups):
    '''Kruskal-Wallis H test with tie correction (chi-square approximation).'''
    gs = [[float(v) for v in g if v is not None and _finite(float(v))] for g in groups]
    gs = [g for g in gs if len(g) >= 3]
    k = len(gs)
    if k < 2:
        return None
    allv = [(v, gi) for gi, g in enumerate(gs) for v in g]
    n = len(allv)
    if n < 3:
        return None
    allv.sort(key=lambda t: t[0])
    ranks = [0.0] * n
    tie_sum = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and allv[j + 1][0] == allv[i][0]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for t in range(i, j + 1):
            ranks[t] = r
        tie = j - i + 1
        if tie > 1:
            tie_sum += tie ** 3 - tie
        i = j + 1
    rs = [0.0] * k
    for idx, (v, gi) in enumerate(allv):
        rs[gi] += ranks[idx]
    h = 12.0 / (n * (n + 1.0)) * sum(rs[gi] ** 2 / len(gs[gi]) for gi in range(k)) - 3.0 * (n + 1.0)
    denom = 1.0 - tie_sum / (n ** 3 - n) if n > 1 else 1.0
    if denom > 0:
        h /= denom
    df = k - 1
    return {'method': 'kruskal_wallis', 'H': h, 'df': df, 'p': chi2_sf(h, df), 'k': k, 'n': n}


def holm(pvals):
    '''Holm step-down adjusted p-values, returned in the input order.'''
    m = len(pvals)
    idx = sorted(range(m), key=lambda i: (pvals[i] if pvals[i] is not None else 1.0, i))
    adj = [None] * m
    run = 0.0
    for rank, i in enumerate(idx):
        p = pvals[i]
        if p is None:
            adj[i] = None
            continue
        v = min(1.0, (m - rank) * p)
        run = max(run, v)
        adj[i] = run
    return adj


def stars(p, alpha=ALPHA):
    '''Conventional significance stars for an (adjusted) p-value (thresholds alpha/100, alpha/5, alpha).'''
    if p is None:
        return 'n/a'
    if p < alpha / 100.0:
        return '***'
    if p < alpha / 5.0:
        return '**'
    if p < alpha:
        return '*'
    return 'ns'


def compact_letters(names, means, sig_pairs):
    '''Compact letter display from exact maximal cliques of the non-significance graph (<= 8 groups).

    Groups sharing a letter are NOT significantly different; every non-significant pair shares at
    least one letter. Groups with no non-significant partner receive a letter of their own.
    '''
    names = list(names)
    k = len(names)
    if k == 0 or k > MAX_GROUPS:
        return {}
    ns = set()
    for i in range(k):
        for j in range(i + 1, k):
            if frozenset((names[i], names[j])) not in sig_pairs:
                ns.add((i, j))
    cliques = []
    for mask in range(1, 1 << k):
        members = [i for i in range(k) if mask & (1 << i)]
        ok = True
        for a in range(len(members)):
            for b in range(a + 1, len(members)):
                if (members[a], members[b]) not in ns:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            cliques.append(frozenset(members))
    multi = [c for c in cliques if len(c) >= 2 and not any(c < d for d in cliques)]
    covered = set()
    for c in multi:
        covered |= c
    sing = [frozenset([i]) for i in range(k) if i not in covered]
    cols = multi + sing
    if not cols:
        cols = [frozenset([i]) for i in range(k)]

    def order_key(i):
        m = means.get(names[i])
        return (0 if m is not None else 1, -(m if m is not None else 0.0), i)

    rank = {}
    for pos, i in enumerate(sorted(range(k), key=order_key)):
        rank[i] = pos
    cols.sort(key=lambda c: (min(rank[i] for i in c), -len(c), sorted(rank[i] for i in c)))
    out = dict((n, '') for n in names)
    for li, c in enumerate(cols):
        ch = chr(97 + li) if li < 26 else chr(65 + (li - 26) % 26)
        for i in c:
            out[names[i]] += ch
    return out


def compare_groups(names, groups, alpha=ALPHA, correction='holm'):
    '''Annotate a one-way layout: pairwise Welch t-tests (adjusted), omnibus test and letters.

    names: display order of the groups; groups: dict name -> list of raw numeric values.
    Returns None when fewer than two groups have n >= 3. Groups with n < 3 are reported in
    'untested' and receive no letter.
    '''
    names = list(names)
    if len(names) < 2 or len(names) > MAX_GROUPS:
        return None
    vals = {}
    tested, untested = [], []
    for n in names:
        a = summarize_vals(groups.get(n) or [])
        vals[n] = a
        if a['n'] >= 3:
            tested.append(n)
        else:
            untested.append(n)
    if len(tested) < 2:
        return None
    pairs = []
    for i in range(len(tested)):
        for j in range(i + 1, len(tested)):
            a, b = tested[i], tested[j]
            r = welch_t(groups.get(a) or [], groups.get(b) or [])
            if r is None:
                continue
            pairs.append({'a': a, 'b': b, 'diff': r['diff'], 'se': r['se'], 't': r['t'], 'df': r['df'], 'p_raw': r['p'], 'ci95': r['ci95'], 'cohen_d': r['cohen_d'], 'n_a': r['n_a'], 'n_b': r['n_b']})
    if not pairs:
        return None
    adj = holm([p['p_raw'] for p in pairs])
    for p, pa in zip(pairs, adj):
        p['p_adj'] = pa
        p['stars'] = stars(pa, alpha)
        p['significant'] = bool(pa is not None and pa < alpha)
    if len(tested) == 2:
        p0 = pairs[0]
        om = {'method': 'welch_t', 'statistic': p0['t'], 'df': p0['df'], 'p': p0['p_raw'], 'p_adj': p0['p_adj'], 'note': 'two-group comparison equals the pairwise Welch t-test'}
    else:
        om = anova_oneway([groups.get(n) or [] for n in tested])
        kw = kruskal([groups.get(n) or [] for n in tested])
        if om is None and kw is not None:
            om = dict(kw)
        elif om is not None and kw is not None:
            om = dict(om)
            om['kruskal_wallis'] = kw
    means = {n: vals[n]['mean'] for n in tested}
    sig_pairs = set(frozenset((p['a'], p['b'])) for p in pairs if p['significant'])
    letters = compact_letters(tested, means, sig_pairs)
    return {
        'performed': True,
        'method': 'welch_t',
        'method_label': 'two-sided Welch t-test on raw observations',
        'alpha': alpha,
        'correction': 'Holm' if correction == 'holm' else str(correction),
        'correction_key': correction,
        'n_pairs': len(pairs),
        'groups': tested,
        'untested': untested,
        'n_by_group': dict((n, vals[n]['n']) for n in names),
        'means': means,
        'pairs': pairs,
        'omnibus': om,
        'letters': letters,
    }


def compare_groups_within(series_names, buckets, alpha=ALPHA, correction='holm'):
    '''Annotate a wide-format grouped layout: several measures (series) share one value axis and each
    measure is compared across its groups separately (within-series Welch t-tests).

    buckets: series -> (group_names, groups dict name -> raw values). Raw p-values of all series are
    combined into one Holm adjustment, compact letters are computed inside each series, and the block
    keeps the same keys as compare_groups (structure = 'within_series', per_series holds the omnibus
    test and tested/untested labels of every series). Returns None when no series has two testable groups.
    '''
    merged = []
    order_groups, untested, n_by_group, means, per_series = [], [], {}, {}, []
    for s in list(series_names or []):
        item = buckets.get(s) or ([], {})
        names, groups = item[0], item[1]
        rec = compare_groups(names, groups, alpha=alpha, correction=correction)
        if rec is None:
            labs = []
            for g in names:
                lab = '%s|%s' % (g, s)
                labs.append(lab)
                untested.append(lab)
                n_by_group[lab] = summarize_vals((groups or {}).get(g) or [])['n']
            per_series.append({'series': s, 'performed': False, 'groups': [], 'untested': labs, 'omnibus': {},
                               'reason': 'fewer than two groups with n >= 3'})
            continue
        ps = {'series': s, 'performed': True, 'groups': [], 'untested': [], 'omnibus': rec['omnibus'],
              'n_pairs': len(rec['pairs'])}
        for g in rec['groups']:
            lab = '%s|%s' % (g, s)
            ps['groups'].append(lab)
            order_groups.append(lab)
            n_by_group[lab] = rec['n_by_group'].get(g)
            means[lab] = rec['means'].get(g)
        for g in rec['untested']:
            lab = '%s|%s' % (g, s)
            ps['untested'].append(lab)
            untested.append(lab)
            n_by_group[lab] = rec['n_by_group'].get(g)
        for q0 in rec['pairs']:
            q = dict(q0)
            q['a'] = '%s|%s' % (q0['a'], s)
            q['b'] = '%s|%s' % (q0['b'], s)
            q['series'] = s
            merged.append(q)
        per_series.append(ps)
    if not merged:
        return None
    adj = holm([q['p_raw'] for q in merged])
    for q, pa in zip(merged, adj):
        q['p_adj'] = pa
        q['stars'] = stars(pa, alpha)
        q['significant'] = bool(pa is not None and pa < alpha)
    letters = {}
    for ps in per_series:
        if not ps.get('performed'):
            continue
        gl = list(ps['groups'])
        sig_pairs = set(frozenset((q['a'], q['b'])) for q in merged if q.get('series') == ps['series'] and q.get('significant'))
        lt = compact_letters(gl, dict((g, means.get(g)) for g in gl), sig_pairs)
        for g, v in (lt or {}).items():
            if v:
                letters[g] = v
    first_om = None
    for ps in per_series:
        if ps.get('performed') and ps.get('omnibus'):
            first_om = ps['omnibus']
            break
    return {
        'performed': True,
        'method': 'welch_t',
        'method_label': 'two-sided Welch t-test on raw observations within each series',
        'structure': 'within_series',
        'alpha': alpha,
        'correction': 'Holm' if correction == 'holm' else str(correction),
        'correction_key': correction,
        'n_pairs': len(merged),
        'groups': order_groups,
        'untested': untested,
        'n_by_group': n_by_group,
        'means': means,
        'pairs': merged,
        'omnibus': first_om or {},
        'per_series': per_series,
        'letters': letters,
    }
