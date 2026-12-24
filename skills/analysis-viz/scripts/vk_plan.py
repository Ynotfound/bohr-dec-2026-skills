'''vizkit planning: deterministic chart selection from profiled tables plus the task text.

Rules R1-R12 (see references/rules.md) are encoded here so that the choice of
chart, encodings and statistics is reproducible and explainable.
'''
import math
import re
from collections import OrderedDict
import vk_io
import vk_style as S

RULES = OrderedDict([
    ('R1', 'Identifier-like columns (row ids, unique integer keys) are excluded from every encoding.'),
    ('R2', 'One categorical column + one numeric column with a comparison / ranking / composition question -> bar chart of the mean (or median), with error bars when groups have replicates; a second categorical factor -> grouped bar.'),
    ('R3', 'Two numeric columns with a relationship question -> scatter plot with OLS line, Pearson r and n annotated.'),
    ('R4', 'Three to sixteen numeric columns with a correlation question -> correlation heatmap (Pearson r on complete pairs, diverging scale, values printed; more than nine columns or long labels use the 183 mm double-column canvas so every cell value stays legible).'),
    ('R5', 'Date/datetime or monotonic numeric x + numeric y with a trend question -> line chart; never for unordered categories.'),
    ('R6', 'Category + numeric with repeated values and a distribution question -> box plot (median, IQR, 1.5 x IQR whiskers, outliers).'),
    ('R7', 'One numeric column with a distribution question -> histogram (Freedman-Diaconis or Sturges bins).'),
    ('R8', 'More than 8 colour groups -> facet panels or fewer groups instead of cycling colours.'),
    ('R9', 'Length encodings (bars, histograms) always include the zero baseline.'),
    ('R10', 'Log axes only for positive values spanning several orders of magnitude, and never on a bar value axis.'),
    ('R11', 'Hard limits: heatmap <= 16 fields, colour groups <= 8, box series <= 4.'),
    ('R12', 'Every figure: caption with n and statistic, CVD-safe Okabe-Ito palette, >= 6 pt text, 89 mm (one panel) or 183 mm (two or more panels) width.'),
])

INTENT_PATTERNS = OrderedDict([
    ('trend', [r'\u8d8b\u52bf|\u968f\u65f6\u95f4|\u65f6\u95f4\u5e8f\u5217|\u8d70\u52bf|\u9010\u6708|\u9010\u5e74|\u6bcf\u6708|\u6bcf\u5e74|\u53d8\u5316\u8d8b\u52bf', r'(?i)\btrends?\b|over time|time[- ]series|trajectory|monthly|yearly|daily|weekly|seasonal|growth|decline']),
    ('correlation', [r'\u76f8\u5173|\u5173\u8054|\u5173\u7cfb|\u5f71\u54cd\u56e0\u7d20|\u9a71\u52a8|\u9884\u6d4b\u56e0\u5b50', r'(?i)correlat|relationship|associat|predictor|driver|influenc|depend|related to']),
    ('distribution', [r'\u5206\u5e03|\u76f4\u65b9\u56fe|\u9891\u6570|\u9891\u7387|\u504f\u6001|\u79bb\u6563|\u7bb1\u7ebf|\u7bb1\u5f62', r'(?i)distribut|histogram|skew|spread|dispersion|box ?plot|boxplot|frequency|variability']),
    ('composition', [r'\u5360\u6bd4|\u6bd4\u4f8b|\u6784\u6210|\u4efd\u989d|\u7ec4\u6210|\u767e\u5206\u6bd4', r'(?i)\bshare\b|proportion|composition|percentage|breakdown|fraction|make[- ]up']),
    ('ranking', [r'\u6392\u540d|\u6392\u5e8f|\u6700\u9ad8|\u6700\u4f4e|\u524d\u51e0|\u6392\u884c', r'(?i)\brank|top[- ]?\d|highest|lowest|best|worst|leading|largest|smallest']),
    ('comparison', [r'\u6bd4\u8f83|\u5bf9\u6bd4|\u5dee\u5f02|\u533a\u522b|\u54ea\u4e2a|\u54ea\u79cd|\u7ec4\u95f4|\u9ad8\u4f4e', r'(?i)compar|differ|between|versus|\bvs\b|higher|lower|group|which|across|effect of']),
])

INTENT_BONUS = {
    'trend': {'line': 3.0, 'scatter': 0.4},
    'correlation': {'scatter': 2.5, 'heatmap_corr': 2.4, 'line': 0.2},
    'distribution': {'histogram': 3.0, 'box': 2.4},
    'composition': {'bar': 2.2, 'grouped_bar': 1.0},
    'ranking': {'bar': 2.8},
    'comparison': {'bar': 2.6, 'grouped_bar': 2.5, 'box': 1.6},
}

CHART_WORDS = [
    ('heatmap_corr', r'(?i)correlation matrix|corrplot|heatmap|\u70ed\u56fe|\u76f8\u5173\u77e9\u9635'),
    ('box', r'(?i)box ?plot|boxplot|\u7bb1\u7ebf\u56fe|\u7bb1\u5f62\u56fe'),
    ('histogram', r'(?i)histogram|\u76f4\u65b9\u56fe|\u9891\u6570\u5206\u5e03'),
    ('scatter', r'(?i)scatter|\u6563\u70b9\u56fe'),
    ('line', r'(?i)line chart|line plot|line graph|\u6298\u7ebf\u56fe|\u8d8b\u52bf\u56fe'),
    ('bar', r'(?i)bar chart|bar plot|bar graph|\u67f1\u72b6\u56fe|\u6761\u5f62\u56fe|\u67f1\u5f62\u56fe'),
]

FAMILY_OF = {'bar': 'bar', 'grouped_bar': 'bar', 'line': 'line', 'scatter': 'scatter', 'box': 'box',
             'histogram': 'histogram', 'heatmap_corr': 'heatmap_corr'}
GROUPED_BAR_RE = r'(?i)grouped (?:bar|column)|clustered (?:bar|column)|grouped bar chart|\u5206\u7ec4\u67f1|\u5206\u7ec4\u6761'

SIG_PATTERNS = [
    r'(?i)significan', r'(?i)\bp[- ]?values?\b', r'(?i)\bp\s*[<>=]\s*0?\.\d', r'(?i)hypothesis test',
    r'(?i)statistical test', r'(?i)\bt[- ]tests?\b', r'(?i)\bwelch\b', r'(?i)\banova\b', r'(?i)kruskal',
    r'(?i)mann[- ]whitney', r'(?i)post[- ]hoc', r'(?i)\bholm\b', r'(?i)bonferroni', r'(?i)tukey', r'(?i)\bdunn\b',
    r'\u663e\u8457\u6027', r'\u663e\u8457\u5dee\u5f02', r'\u5047\u8bbe\u68c0\u9a8c', r'\u7edf\u8ba1\u68c0\u9a8c',
    r'\u5dee\u5f02\u68c0\u9a8c', r'\u661f\u53f7', r'\u663e\u8457\u6027\u6807\u8bb0', r'p\s*\u503c', r'\u591a\u91cd\u6bd4\u8f83',
    r'\u4e24\u4e24\u6bd4\u8f83', r'\u4e8b\u540e\u68c0\u9a8c', r'\u5b57\u6bcd\u6807\u8bb0',
]
SIG_ALPHA_RE = re.compile(r'(?i)alpha\s*[=:]\s*(0?\.\d+)|\u663e\u8457\u6027\u6c34\u5e73\s*[=:\uff1a]?\s*(0?\.\d+)')


def wants_significance(text):
    '''True when the task text explicitly asks for significance testing / p-values / markers.'''
    t = text or ''
    return any(re.search(p, t) for p in SIG_PATTERNS)


def sig_alpha(text, default=0.05):
    m = SIG_ALPHA_RE.search(text or '')
    if m:
        try:
            v = float(m.group(1) or m.group(2))
            if 0.0001 <= v <= 0.2:
                return v
        except (TypeError, ValueError):
            pass
    return default


def requested_charts(text):
    '''Ordered list of chart families named explicitly in the task text (first occurrence order).

    Each entry is {'family': family, 'prefer': chart}; family collapses bar/grouped_bar to
    'bar' and prefer suggests grouped_bar when the text asks for grouped bars.
    '''
    t = text or ''
    hits = []
    for chart, pat in CHART_WORDS:
        m = re.search(pat, t)
        if not m:
            continue
        fam = FAMILY_OF.get(chart, chart)
        pref = chart
        if chart == 'bar' and re.search(GROUPED_BAR_RE, t):
            pref = 'grouped_bar'
        hits.append((m.start(), fam, pref))
    hits.sort(key=lambda h: (h[0], h[1]))
    out, seen = [], set()
    for pos, fam, pref in hits:
        if fam in seen:
            continue
        seen.add(fam)
        out.append({'family': fam, 'prefer': pref})
    return out


def detect_intents(text):
    t = text or ''
    found = []
    for name, pats in INTENT_PATTERNS.items():
        hits = 0
        pos = None
        for p in pats:
            for m in re.finditer(p, t):
                hits += 1
                if pos is None or m.start() < pos:
                    pos = m.start()
                if hits >= 5:
                    break
            if hits >= 5:
                break
        if hits:
            found.append((pos, -hits, name))
    found.sort()
    return [name for _, _, name in found]


GENERIC_TOKENS = {
    'component', 'components', 'mixture', 'mixtures', 'value', 'values', 'group', 'groups', 'class', 'classes',
    'type', 'types', 'level', 'levels', 'total', 'mean', 'average', 'data', 'score', 'scores', 'rate', 'rates',
    'ratio', 'index', 'count', 'counts', 'number', 'numbers', 'amount', 'measure', 'measures', 'variable',
    'variables', 'feature', 'features', 'column', 'columns', 'row', 'rows', 'sample', 'samples', 'record',
    'records', 'item', 'items', 'unit', 'units', 'day', 'days', 'hour', 'hours', 'min', 'mins', 'max', 'sec',
    'year', 'years', 'month', 'months', 'week', 'weeks', 'per', 'with', 'from', 'that', 'this', 'each', 'and',
    'for', 'the', 'are', 'was', 'were', 'has', 'have', 'not', 'all', 'any', 'sum', 'new', 'old', 'use', 'used',
    'labels', 'label', 'names', 'name', 'code', 'codes', 'id', 'ids',
    'ash', 'phenols',
}


def _mention_positions(text, name):
    """Character spans in text where a column name (full name or a distinctive token) is mentioned."""
    if not text or not name or len(name) < 2:
        return []
    if re.search(r'[\u4e00-\u9fff]', name):
        out, k = [], text.find(name)
        while k >= 0:
            out.append((k, k + len(name)))
            k = text.find(name, k + 1)
        return out
    spans = []

    def scan(term):
        pat = r'(?i)(?<![A-Za-z0-9_])' + re.escape(term) + r'(?:es|s)?(?![A-Za-z0-9_])'
        for m in re.finditer(pat, text):
            spans.append((m.start(), m.end()))

    scan(name)
    raw = str(name)
    base = re.sub(r'\([^)]*\)', ' ', raw).strip()
    base = re.sub(r'\s+', ' ', base)
    if base and base != raw.strip() and len(base) >= 2:
        scan(base)
    toks = [t for t in re.split(r'[^A-Za-z0-9]+', base or raw) if t]
    if len(toks) >= 2 and all(len(t) >= 2 for t in toks):
        pat = r'(?i)(?<![A-Za-z0-9_])' + r'[\s_\-/]+'.join(re.escape(t) for t in toks) + r'(?:es|s)?(?![A-Za-z0-9_])'
        for m in re.finditer(pat, text):
            spans.append((m.start(), m.end()))
    for tok in re.split(r'[^A-Za-z0-9]+', raw):
        if len(tok) >= 3 and tok.lower() not in GENERIC_TOKENS:
            scan(tok)
    spans.sort()
    return spans


def _mentions(text, name):
    return bool(_mention_positions(text, name))


_TARGET_CUE = re.compile(r'(?i)(?:predict(?:s|es|ing|ed)?|explain(?:s|es|ing|ed)?|affect(?:s|ed|ing)?|determin\w*|driv(?:es?|en|ing)|associated\s+with|related\s+to|correlat\w*\s+with|regress(?:es|ed|ing)?|modell?(?:ed|ing|s)?)\s+(?:the\s+|a\s+)?$')
_TARGET_CUE_X = re.compile(r'(?i)^\s*(?:against|versus\s+|vs\.?\s+)')
_TARGET_CUE_ON = re.compile(r'(?i)\b(?:effects?|influences?|impacts?)\s+of\s+[^,.;:!?]{2,70}?\s+on\s+(?:the\s+|a\s+)?$')
_TARGET_AFTER = re.compile(r'(?i)^\s*(?:is|as)\s+(?:the\s+)?(?:response|dependent|target|outcome|result|y)\b')
_COUNT_RE = re.compile(r'(?i)\b(\d{1,2}|' + '|'.join(['one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen', 'twenty']) + r')\s+(?:[a-z]+\s+){0,2}?(?:numeric|numerical|chemical|measurements?|measures?|variables?|features?|columns?|predictors?|attributes?|fields?|dimensions?)\b')
_NUM_WORDS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17, 'eighteen': 18, 'nineteen': 19, 'twenty': 20}


def find_target(text, num_names):
    """Numeric column that the task text casts as the response/target (e.g. 'predictors against strength', 'effect of age on strength'). Returns the column name or None."""
    if not text:
        return None
    best = None
    for n in num_names or []:
        for a, b in _mention_positions(text, n):
            before = text[max(0, a - 56):a]
            after = text[b:b + 44]
            hit = _TARGET_CUE_ON.search(before) or _TARGET_CUE.search(before) or _TARGET_CUE_X.match(after) or _TARGET_AFTER.match(after)
            if hit is not None:
                key = (a, -len(str(n)))
                if best is None or key < best[0]:
                    best = (key, n)
    return best[1] if best else None


def mentioned_counts(text):
    """Set of small integers stated in the text right before 'numeric variables', 'chemical features', 'measurements', ..."""
    out = set()
    for m in _COUNT_RE.finditer(text or ''):
        tok = m.group(1).lower()
        v = int(tok) if tok.isdigit() else _NUM_WORDS.get(tok)
        if v and 2 <= v <= 30:
            out.add(v)
    return out


def _prioritize(names, text):
    """Put columns explicitly named in the task text first; keep input order otherwise."""
    named = [n for n in names if _mentions(text, n)]
    return named + [n for n in names if n not in named]


def classify_columns(prof):
    num, cat, dates, ordered = [], [], [], []
    for c in prof['columns']:
        if c['kind'] == 'numeric' and not c.get('id_like'):
            num.append(c['name'])
            if c.get('all_int') and 5 <= c['n_unique'] <= 60 and c['n_rows'] >= c['n_unique']:
                ordered.append(c['name'])
        elif c['kind'] == 'datetime':
            dates.append(c['name'])
        elif c['kind'] == 'categorical' and 2 <= c['n_unique'] <= 12 and not c.get('id_like'):
            cat.append(c['name'])
    return num, cat, dates, ordered


def _axes(cols, enc, unit_hints):
    by = {c['name']: c for c in cols}
    ax = OrderedDict()
    for role in ('x', 'y'):
        col = enc.get(role)
        if not col:
            continue
        if role == 'y' and enc.get('series') and not enc.get('color'):
            ax[role] = OrderedDict([('label', 'Value'), ('unit', None)])
            continue
        c = by.get(col) or {}
        label = c.get('label') or col
        unit = c.get('unit')
        if unit_hints and unit_hints.get(col):
            unit = unit_hints[col]
        ax[role] = OrderedDict([('label', label), ('unit', unit)])
    return ax


def _agg_choice(text):
    if re.search(r'(?i)\bmedian\b|\u4e2d\u4f4d', text or ''):
        return 'median'
    return 'mean'


def _err_choice(text):
    t = text or ''
    if re.search(r'(?i)95%|confidence|\u7f6e\u4fe1', t):
        return 'ci95'
    if re.search(r'(?i)\bsem\b|standard error|\u6807\u51c6\u8bef', t):
        return 'sem'
    return 'sd'


def _pair_r(rows, a, b):
    xs, ys = [], []
    for r in rows:
        x = vk_io.parse_number(r.get(a, ''))
        y = vk_io.parse_number(r.get(b, ''))
        if x is not None and y is not None:
            xs.append(x)
            ys.append(y)
    return vk_io.pearson(xs, ys) if len(xs) >= 3 else None


def _heatmap_canvas(fields):
    """Pick (width_mm, height_mm) for a correlation heatmap: up to 9 variables start at 89 mm and widen to 183 mm when labels or cells need it; 10-16 variables always get the 183 x 175 mm double-column canvas."""
    labels = [S.short_label(f, 32) for f in fields]
    if len(set(labels)) != len(labels):
        labels = list(fields)
    n = max(1, len(labels))
    fpx = 8.0 * 96.0 / 72.0
    fs_tick = fpx * 0.92
    fs_title = fpx
    maxw = max(S.est_text_w(l, fs_tick) for l in labels)
    left = fs_title * 1.5 + 3.0 + maxw + 8.0
    cbw = max(S.est_text_w(v, fs_tick * 0.92) for v in ('-1.00', '-0.50', '0.00', '0.50', '1.00'))
    right = 9.0 + max(12.0 + cbw, S.est_text_w('Pearson r', fs_tick * 0.95)) + 3.0
    top = fpx * 1.3 + 4.0
    bottom = 6.5 + maxw * 0.60 + fs_tick * 0.9 + 4.0 + fs_title * 1.45 + 3.0
    cap_chars = 53 + sum(len(l) + 2 for l in labels) + 90 + (60 if labels != list(fields) else 0)
    best = None
    cands = ((89.0, 82.0), (89.0, 110.0), (183.0, 110.0), (183.0, 150.0), (183.0, 175.0)) if n <= 9 else ((183.0, 175.0),)
    for wmm, hmm in cands:
        W = wmm * 96.0 / 25.4
        H = hmm * 96.0 / 25.4
        cap_fs = fpx * 0.9
        lines = max(1, int(math.ceil(cap_chars * 0.56 * cap_fs / max(40.0, W - 10.0)))) + 1
        cap_h = lines * cap_fs * 1.42 + 3.0
        rect_w = W - 10.0
        rect_h = H - (5.0 + fpx * 1.6) - 5.0 - cap_h
        cell = min((rect_w - left - right) / n, (rect_h - top - bottom) / n)
        if cell >= 15.0:
            return wmm, hmm
        if best is None or cell > best[0]:
            best = (cell, wmm, hmm)
    return best[1], best[2]


def candidates_for_table(tab, text='', unit_hints=None):
    '''Enumerate rule-tagged chart candidates for one table. Returns a list of dicts.'''
    prof = tab['profile']
    cols = prof['columns']
    rows = tab.get('rows') or []
    num, cat, dates, ordered_n = classify_columns(prof)
    mono = []
    for cn in ordered_n:
        if cat:
            groups = {}
            for r in rows:
                v = vk_io.parse_number(r.get(cn, ''))
                if v is None:
                    continue
                g = str(r.get(cat[0], '')).strip()
                groups.setdefault(g, []).append(v)
            seqs = [s for s in groups.values() if len(s) >= 2]
            nuniq = len({v for s in groups.values() for v in s})
            if seqs and nuniq >= 5 and all(all(s[i] < s[i + 1] for i in range(len(s) - 1)) for s in seqs):
                mono.append(cn)
        else:
            vals = [vk_io.parse_number(r.get(cn, '')) for r in rows]
            vals = [v for v in vals if v is not None]
            if len(vals) >= 5 and all(vals[i] < vals[i + 1] for i in range(len(vals) - 1)):
                mono.append(cn)
    # Small replicated non-negative integer columns (e.g. wine class 1/2/3) act as
    # group factors, never as measurement axes: they add bar/box/colour candidates
    # and stay in the heatmap, but are excluded from scatter/line/histogram axes.
    codes = []
    for c in cols:
        nm = c['name']
        if c.get('kind') != 'numeric' or c.get('id_like') or not c.get('all_int') or c.get('n_negative', 0) > 0:
            continue
        nu = c.get('n_unique', 0)
        present = c.get('n_rows', 0) - c.get('n_missing', 0)
        if 2 <= nu <= 12 and present >= 2 * nu and nm not in ordered_n and nm not in mono:
            codes.append(nm)
    cat_o = _prioritize(cat, text)
    cat_g = list(cat_o)
    for cn in _prioritize(codes, text):
        if cn not in cat_g:
            cat_g.append(cn)
    num_o = _prioritize([n for n in num if n not in codes], text)
    byname = {c['name']: c for c in cols}
    src = tab['source']
    batch = OrderedDict()

    def add(rule, chart, enc, stats=None, options=None, why='', base=0.0, absr=None, target=False, canvas=None):
        if enc:
            kk = ','.join('%s=%s' % (k, ('+'.join(enc[k]) if isinstance(enc[k], (list, tuple)) else enc[k])) for k in sorted(enc))
        else:
            kk = 'fields=' + ','.join((options or {}).get('fields') or [])
        key = chart + '|' + kk
        if key in batch:
            return
        if chart in ('bar', 'grouped_bar', 'box') and wants_significance(text):
            stats = dict(stats or {})
            stats['significance'] = True
            stats['alpha'] = sig_alpha(text)
            why = (why + '; ' if why else '') + 'task text asks for significance testing: pairwise Welch t-tests with Holm adjustment annotated on the plot'
        spec = OrderedDict([('chart', chart), ('source', src), ('encoding', OrderedDict((k, v) for k, v in enc.items() if v))])
        if canvas:
            spec['width_mm'], spec['height_mm'] = canvas
        if stats:
            spec['stats'] = stats
        if options:
            spec['options'] = options
        ax = _axes(cols, enc, unit_hints)
        if ax:
            spec['axes'] = ax
        batch[key] = {'rule': rule, 'chart': chart, 'spec': spec, 'why': why, 'base': base, 'absr': absr, 'target': bool(target), 'target_col': (enc or {}).get('y') if target else None}

    agg = _agg_choice(text)
    eb = _err_choice(text)
    if cat_g and num_o:
        for y in num_o[:3]:
            add('R2', 'bar', {'x': cat_g[0], 'y': y}, {'aggregate': agg, 'error_bar': eb}, None,
                'categorical %s vs numeric %s: bar height = %s with +/- %s error bars' % (cat_g[0], y, agg, eb), 0.6)
        if len(cat_g) >= 2:
            for y in num_o[:2]:
                add('R2', 'grouped_bar', {'x': cat_g[0], 'y': y, 'color': cat_g[1]}, {'aggregate': agg, 'error_bar': eb}, None,
                    'two categorical factors (%s, %s): grouped bars, one colour + hatch per %s level' % (cat_g[0], cat_g[1], cat_g[1]), 0.8)
        if re.search(GROUPED_BAR_RE, text or '') and len(num_o) >= 2:
            named_m = [n for n in num_o if _mentions(text, n)]
            if len(named_m) >= 2:
                pick = named_m[:8]
            elif len(named_m) == 1:
                pick = (named_m + [n for n in num_o if n not in named_m])[:4]
            else:
                pick = list(num_o[:4])
            if len(pick) >= 2:
                add('R2', 'grouped_bar', {'x': cat_g[0], 'y': pick[0], 'series': pick},
                    {'aggregate': agg, 'error_bar': eb, 'wide_series': True}, None,
                    'task asks for grouped bars: %d numeric measures (%s) melted into series along %s; one colour + hatch per measure' % (len(pick), ', '.join(pick), cat_g[0]), 0.9,
                    canvas=(183.0, 95.0))
        for y in num_o[:2]:
            add('R6', 'box', {'x': cat_g[0], 'y': y}, None, None,
                'distribution of numeric %s across %s levels: box shows median, IQR and outliers' % (y, cat_g[0]), 0.6)
    if len(num_o) >= 2:
        cc = cat_g[0] if (cat_g and (byname.get(cat_g[0]) or {}).get('n_unique', 99) <= 8) else None
        tgt = find_target(text, num_o)
        if tgt and tgt in num_o and len(num_o) >= 3:
            others = [n for n in num_o if n != tgt]
            named_o = [n for n in others if _mentions(text, n)]
            pool = (named_o + [n for n in others if n not in named_o])[:8]
            for xc in pool:
                r = _pair_r(rows, xc, tgt)
                add('R3', 'scatter', {'x': xc, 'y': tgt, 'color': cc}, None, {'regression': True},
                    'task text casts %s as the response: candidate predictor %s (x) against %s (y) with OLS fit' % (tgt, xc, tgt), 0.5, abs(r) if r is not None else None, target=True)
        else:
            lim = min(len(num_o), 4 if any(_mentions(text, n) for n in num_o[:3]) else 3)
            for i in range(lim):
                for j in range(lim):
                    if i == j:
                        continue
                    r = _pair_r(rows, num_o[i], num_o[j])
                    add('R3', 'scatter', {'x': num_o[i], 'y': num_o[j], 'color': cc}, None, {'regression': True}, None, 0.5, abs(r) if r is not None else None)
    if len(num) >= 3:
        counts = mentioned_counts(text)
        noncode = [n for n in num if n not in codes]
        hnum, hnote = list(num), ''
        if codes and len(noncode) >= 3 and len(noncode) in counts and len(num) not in counts and len(noncode) != len(num):
            hnum = noncode
            hnote = '; task text names %d features, so integer group code(s) %s stay group factors and are left out of the matrix' % (len(noncode), ', '.join(codes))
        hf = hnum[:16]
        wmm, hmm = _heatmap_canvas(hf)
        add('R4', 'heatmap_corr', {}, None, {'fields': hf}, 'pairwise Pearson correlations of %d numeric columns%s' % (len(hf), hnote), 0.9)
        hk = 'heatmap_corr|fields=' + ','.join(hf)
        if hk in batch:
            batch[hk]['spec']['width_mm'] = wmm
            batch[hk]['spec']['height_mm'] = hmm
    xcols = _prioritize(dates + mono, text)[:2]
    for xc in xcols:
        isd = xc in dates
        cc = cat_o[0] if (cat_o and (byname.get(cat_o[0]) or {}).get('n_unique', 99) <= 8) else None
        for y in num_o[:3]:
            if y == xc:
                continue
            add('R5', 'line', {'x': xc, 'y': y, 'color': cc}, None, None,
                'ordered x (%s%s) vs numeric %s: line chart' % (xc, ' dates' if isd else ' monotonic values', y), 0.9)
    for y in num_o[:3]:
        add('R7', 'histogram', {'x': y}, None, None, 'single numeric column %s: histogram of counts' % y, 0.4)
    return list(batch.values())


def score_candidates(cands, text='', intents=None, weights=(1.0, 0.45, 0.2)):
    t = text or ''
    intents = intents or detect_intents(t)
    w = OrderedDict()
    for i, name in enumerate(intents[:len(weights)]):
        w[name] = weights[i]
    if not w:
        w['comparison'] = 1.0
    chart_words = set()
    for chart, pat in CHART_WORDS:
        if re.search(pat, t):
            chart_words.add(chart)
    out = []
    for c in cands:
        chart = c['chart']
        enc = c['spec']['encoding']
        s = 1.0 + c.get('base', 0.0)
        why = [c['why']] if c.get('why') else []
        for it, wt in w.items():
            b = INTENT_BONUS.get(it, {}).get(chart, 0.0)
            if b:
                s += b * wt
                why.append('intent %s favours %s (+%.2f)' % (it, chart, b * wt))
        if ('bar' if chart == 'grouped_bar' else chart) in chart_words:
            s += 6.0
            why.append('task text names this chart family (+6.0)')
        cols_here = [enc.get('x'), enc.get('y'), enc.get('color')] + list(enc.get('series') or []) + list((c['spec'].get('options') or {}).get('fields') or [])
        hits = []
        for cn in cols_here:
            if cn and cn not in hits and _mentions(t, cn):
                hits.append(cn)
        if hits:
            s += 1.5 * len(hits)
            why.append('column(s) named in task text: ' + ', '.join(hits))
        if chart == 'heatmap_corr' and re.search(r'(?i)pairwise|matrix|\u77e9\u9635|\u591a\u53d8\u91cf|multivariate', t):
            s += 1.5
            why.append('task asks for a matrix of pairwise relationships (+1.5)')
        if chart == 'scatter' and c.get('absr') is not None:
            wr = 4.0 if c.get('target') else 2.0
            s += wr * c['absr']
            why.append('|Pearson r| = %.2f for this pair (+%.2f)' % (c['absr'], wr * c['absr']))
            if c['absr'] < 0.15:
                s -= 1.0
                why.append('very weak linear association (-1.0)')
        c2 = dict(c)
        c2['score'] = round(s, 4)
        c2['why'] = why
        out.append(c2)
    out.sort(key=lambda x: (-x['score'], x['rule'], x['chart'], repr(x['spec'].get('encoding'))))
    return out


AVOID_NOTES = {
    'bar': ['pie or donut charts for this comparison (angles are harder to judge than lengths)',
            'line charts for the categorical axis (it implies an order that does not exist)'],
    'grouped_bar': ['3-D or decorated bars when the question is a direct between-group comparison',
                    'stacked bars when the question is which group is higher on each factor'],
    'scatter': ['bar charts of binned means for two continuous variables (hides spread; draw the raw points)',
                'dual y-axes (two panels are clearer)'],
    'heatmap_corr': ['rainbow/jet colour maps (use a diverging map centred at 0 and print the values)',
                     'reading causation into correlations (state it in the uncertainty section)'],
    'line': ['line charts on unordered categories', 'smoothing that hides the raw observations without a caption note'],
    'box': ['box plots without n per group (small groups also need raw points or a histogram)'],
    'histogram': ['bin counts without stating the bin width and rule', 'density curves for tiny samples (< 20) without a note'],
}


def auto_title(spec):
    c = spec.get('chart')
    enc = spec.get('encoding') or {}
    x, y, col = enc.get('x'), enc.get('y'), enc.get('color')
    x, y, col = [S.short_label(v, 30) if v else v for v in (x, y, col)]
    if c == 'bar':
        t = '%s by %s' % (y, x)
    elif c == 'grouped_bar':
        if enc.get('series'):
            names = [S.short_label(str(v), 30) for v in enc.get('series')]
            joined = ', '.join(names)
            if len(joined) > 28:
                joined = '%d measures' % len(names)
            t = '%s by %s' % (joined, x)
        else:
            t = '%s by %s and %s' % (y, x, col)
    elif c == 'line':
        t = '%s over %s' % (y, x) + (' by %s' % col if col else '')
    elif c == 'scatter':
        t = '%s vs %s' % (y, x) + (' by %s' % col if col else '')
    elif c == 'box':
        t = '%s by %s' % (y, x)
    elif c == 'histogram':
        t = 'Distribution of %s' % x
    elif c == 'heatmap_corr':
        t = 'Correlation matrix'
    else:
        t = 'Figure'
    t = ' '.join(str(t).split())
    return t if len(t) <= 48 else t[:46] + '...'


def list_candidates(tables, text='', unit_hints=None):
    """Score every chart candidate across all loaded tables (descending). Returns (scored, intents)."""
    t = text or ''
    intents = detect_intents(t)
    allc = []
    for tab in tables:
        prof = tab.get('profile') or vk_io.profile_table(tab['header'], tab['rows'])
        tab = dict(tab, profile=prof)
        display = tab.get('display') or (tab.get('source') or {}).get('path') or ''
        for c in candidates_for_table(tab, t, unit_hints):
            c['table'] = display
            c['display'] = display
            allc.append(c)
    scored = score_candidates(allc, t, intents)
    sizes = {}
    for tab in tables:
        sizes[tab.get('display') or ''] = (tab.get('profile') or {}).get('n_rows', 0)
    big = len(tables) > 1 and any(v >= 20 for v in sizes.values())
    for c in scored:
        adj = 0.0
        rows_n = sizes.get(c.get('display'), 0)
        if big and rows_n < 5:
            adj -= 3.0
            c['why'] = list(c.get('why') or []) + ['table %s has only %d rows: likely a lookup/metadata table (-3.0)' % (c.get('display'), rows_n)]
        disp = c.get('display') or ''
        stem = disp.split('#')[-1] if '#' in disp else disp
        if '.' not in stem and _mentions(t, stem):
            adj += 2.0
            c['why'] = list(c.get('why') or []) + ['table %s is named in the task text (+2.0)' % disp]
        if adj:
            c['score'] = round(c['score'] + adj, 4)
    scored.sort(key=lambda x: (-x['score'], x['rule'], x['chart'], repr(x['spec'].get('encoding'))))
    return scored, intents


def _figure_from_choice(scored, best_idx, intents, figure_id='figure1', title=None, caption=None):
    """Build a figure spec from the scored candidate at best_idx (score-ordered chain included)."""
    best = scored[best_idx]
    ordered = [best] + [c for c in scored if c is not best]
    spec = OrderedDict()
    spec['figure_id'] = figure_id
    spec['title'] = title if title is not None else auto_title(best['spec'])
    for k, v in best['spec'].items():
        spec[k] = v
    if caption:
        spec['caption'] = caption
    alts = []
    used_charts = {best['chart']}
    for c in ordered[1:]:
        if len(alts) >= 4:
            break
        if c['chart'] in used_charts:
            continue
        used_charts.add(c['chart'])
        enc = dict(c['spec'].get('encoding') or {})
        alts.append(OrderedDict([
            ('chart', c['chart']), ('rule', c['rule']), ('score', c['score']),
            ('encoding', enc), ('table', c.get('display')),
            ('why_not_chosen', 'lower score than %s (%.2f < %.2f)' % (best['chart'], c['score'], best['score'])),
        ]))
    avoid = list(AVOID_NOTES.get(best['chart'], []))
    avoid.append('encoding identifier-like columns as values (excluded by R1)')
    if best['chart'] in ('bar', 'grouped_bar'):
        avoid.append('a truncated value axis (bars must start at zero, R9)')
    if (best['spec'].get('stats') or {}).get('significance'):
        avoid.append('bare asterisks or "NS" labels without stating the test, the alpha level and the multiplicity adjustment')
    spec['plan'] = OrderedDict([
        ('intents', intents or ['comparison']),
        ('chart', best['chart']),
        ('rule', best['rule']),
        ('rule_text', RULES[best['rule']]),
        ('score', best['score']),
        ('table', best.get('display')),
        ('rationale', best['why']),
        ('alternatives', alts),
        ('avoid', avoid),
        ('candidates_considered', len(scored)),
        ('candidate_index', best_idx),
        ('caption_mode', 'manual' if caption else 'auto'),
    ])
    cands_out = []
    for c in ordered[:6]:
        entry = OrderedDict([
            ('chart', c['chart']), ('rule', c['rule']), ('score', c['score']),
            ('encoding', dict(c['spec'].get('encoding') or {})),
            ('options', dict(c['spec'].get('options') or {})),
            ('stats', dict(c['spec'].get('stats') or {})),
            ('axes', dict(c['spec'].get('axes') or {})),
            ('source', c['spec'].get('source')),
            ('why', c['why']),
        ])
        for k in ('width_mm', 'height_mm'):
            if c['spec'].get(k) is not None:
                entry[k] = c['spec'][k]
        cands_out.append(entry)
    spec['plan_candidates'] = cands_out
    return spec


def build_plan(tables, text='', unit_hints=None, figure_id='figure1', title=None, caption=None, candidate_index=0):
    """Pick the best (or the candidate_index-th ranked) chart candidate across all loaded tables.

    Returns a figure spec (ready for vk_chart.render_figure) carrying
    'plan' (intents, rule, rationale, alternatives, avoid) and
    'plan_candidates' (chosen candidate first, then the next scored candidates for fallback).
    """
    t = text or ''
    scored, intents = list_candidates(tables, t, unit_hints)
    if not scored:
        raise ValueError('no chart candidate could be built from the available tables')
    ci = int(candidate_index or 0)
    if ci < 0 or ci >= len(scored):
        raise ValueError('candidate index %d out of range; %d candidates available (0..%d)' % (ci, len(scored), len(scored) - 1))
    return _figure_from_choice(scored, ci, intents, figure_id=figure_id, title=title, caption=caption)


def build_family_chain(tables, text='', unit_hints=None, family='bar', figure_id='figure2', limit=3):
    """Best figure specs of one chart family, highest score first (for figures named in the task text)."""
    t = text or ''
    scored, intents = list_candidates(tables, t, unit_hints)
    idxs = []
    for i, c in enumerate(scored):
        ch = c['chart']
        if ch == family or (family == 'bar' and ch in ('bar', 'grouped_bar')):
            idxs.append(i)
    out = []
    for i in idxs[:max(1, int(limit))]:
        out.append(_figure_from_choice(scored, i, intents, figure_id=figure_id))
    return out


def candidate_spec(plan, cand):
    """Rebuild a renderable figure spec from a plan_candidates entry."""
    out = OrderedDict()
    out['figure_id'] = plan.get('figure_id', 'figure1')
    out['title'] = plan.get('title') or auto_title(cand)
    out['chart'] = cand['chart']
    out['source'] = cand.get('source')
    out['encoding'] = cand.get('encoding') or {}
    if cand.get('stats'):
        out['stats'] = cand['stats']
    if cand.get('options'):
        out['options'] = cand['options']
    if cand.get('axes'):
        out['axes'] = cand['axes']
    for k in ('width_mm', 'height_mm'):
        if cand.get(k) is not None:
            out[k] = cand[k]
    if plan.get('caption'):
        out['caption'] = plan['caption']
    out['plan'] = plan.get('plan')
    return out


_FIELD_RULES = [
    ('figure_id', lambda n: n in ('figure_id', 'figureid', 'fig_id')),
    ('case_id', lambda n: n in ('case_id', 'caseid', 'id')),
    ('status', lambda n: 'status' in n or n == 'state'),
    ('html', lambda n: 'html' in n),
    ('charts', lambda n: n in ('charts', 'figures', 'plots', 'graphs', 'visualizations', 'figures_list', 'charts_list', 'chart_list', 'figure_list', 'figure_paths', 'all_figures', 'all_charts', 'figure_set')),
    ('chart', lambda n: ('chart_type' in n or n in ('chart', 'plot_type', 'figure_type', 'diagram_type', 'visualization_type')) and 'spec' not in n),
    ('caption', lambda n: any(w in n for w in ('caption', 'description', 'figure_text', 'legend_text'))),
    ('title', lambda n: 'title' in n),
    ('rationale', lambda n: any(w in n for w in ('rationale', 'reason', 'justification', 'why', 'selection', 'choice'))),
    ('alternatives', lambda n: 'alternative' in n),
    ('avoid', lambda n: any(w in n for w in ('avoid', 'anti_pattern', 'pitfall', 'not_use'))),
    ('rule', lambda n: 'rule' in n),
    ('significance', lambda n: n in ('tests', 'test', 'test_results', 'significance', 'significance_tests', 'significance_test', 'significance_letters', 'significance_markers', 'statistical_tests', 'stat_tests', 'hypothesis_tests', 'hypothesis_testing', 'hypothesis_test', 'inference', 'inferential_stats', 'p_values', 'pvalue', 'p_value_table', 'pairwise_tests', 'pairwise_comparisons', 'posthoc_tests', 'letters') or any(w in n for w in ('significan', 'hypothesis', 'p_value', 'pvalue', 'effect_size', 'confidence_interval', 'statistical_test'))),
    ('interpretation', lambda n: any(w in n for w in ('interpret', 'conclusion', 'discussion', 'implication'))),
    ('correlation', lambda n: any(w in n for w in ('correlation', 'pearson', 'corr', 'r_value'))),
    ('n', lambda n: n == 'n' or any(w in n for w in ('sample_size', 'n_total', 'n_rows', 'n_obs', 'observations', 'count'))),
    ('cleaning', lambda n: any(w in n for w in ('clean', 'preprocess', 'duplicate', 'missing', 'outlier')) or n == 'data_quality'),
    ('stats', lambda n: any(w in n for w in ('stat', 'finding', 'insight', 'metric', 'descriptive', 'result', 'value'))),
    ('verification', lambda n: any(w in n for w in ('verify', 'verification', 'check', 'qa', 'quality'))),
    ('palette', lambda n: any(w in n for w in ('palette', 'color', 'colour'))),
    ('code', lambda n: n in ('code', 'code_files', 'code_snippet', 'source_code', 'repro_code', 'reproduction_code', 'scripts', 'script', 'program', 'implementation', 'code_block', 'code_output') or n.startswith('code_') or n.endswith('_code')),
    ('artifacts', lambda n: any(w in n for w in ('svg', 'artifact', 'file', 'path', 'output', 'image', 'deliverable', 'figure'))),
    ('sources', lambda n: any(w in n for w in ('source', 'dataset', 'data_file', 'input'))),
    ('uncertainty', lambda n: any(w in n for w in ('uncertainty', 'limitation', 'caveat', 'risk'))),
    ('notes', lambda n: any(w in n for w in ('note', 'anomaly', 'change', 'assumption', 'warning'))),
    ('export', lambda n: any(w in n for w in ('export', 'dpi', 'resolution', 'width_mm', 'canvas', 'print_spec', 'figure_size'))),
    ('spec', lambda n: any(w in n for w in ('spec', 'config', 'encoding'))),
    ('method', lambda n: any(w in n for w in ('method', 'workflow', 'pipeline', 'step', 'reproduc'))),
    ('narrative', lambda n: any(w in n for w in ('summary', 'abstract', 'overview', 'narrative', 'text', 'report'))),
]

_SPEC_HINTS = [
    ('significance', r'(?i)p[- ]?value|significan|hypothesis test|statistical test|effect size|confidence interval'),
    ('code', r'(?i)\bcode\b|script|reproduc'),
    ('charts', r'(?i)list of (?:all )?(?:charts|figures)|all (?:charts|figures)|every (?:chart|figure)'),
    ('interpretation', r'(?i)interpret|conclusion'),
]


def match_field_from_spec(spec, ctx):
    """Fallback mapping from the field description when the field name alone is ambiguous."""
    t = str(spec or '')
    if not t or not ctx:
        return None
    for key, pat in _SPEC_HINTS:
        if re.search(pat, t) and ctx.get(key) not in (None, '', [], {}):
            return key
    return None


def match_field(fname):
    n = re.sub(r'[^a-z0-9]+', '_', str(fname).lower()).strip('_')
    for key, test in _FIELD_RULES:
        if test(n):
            return key
    return None


def map_contract(fields, ctx):
    """Map output_contract fields to values in ctx. Returns (mapped OrderedDict, unmapped names)."""
    mapped = OrderedDict()
    unmapped = []
    for f in fields or []:
        if isinstance(f, dict):
            name, spec = f.get('name'), f.get('spec', '')
        else:
            name, spec = str(f), ''
        key = match_field(name)
        if key is None:
            key = match_field_from_spec(spec, ctx)
        val = ctx.get(key) if key else None
        if key is None or val is None or val == '' or val == [] or val == {}:
            unmapped.append(name)
            mapped[name] = OrderedDict([
                ('status', 'unmapped'), ('spec', spec),
                ('reason', 'no confident automatic mapping; fill from the figure spec, caption and stats'),
                ('suggested', ctx.get('narrative') or ctx.get('caption') or ''),
            ])
        else:
            mapped[name] = val
    return mapped, unmapped
