'''Representative-work selection and evidence-backed research gaps.'''
from __future__ import annotations

import re

from rt_io import norm_key, norm_text, to_sentences
from rt_topics import STOPWORDS, canon_surface, singular

METHOD_CUES = [
    (r'\bfirst\b', 'first'),
    (r'\bfor the first time\b', 'first'),
    (r'\bwe (?:propose|introduce|present|develop|report|design|construct|build|synthesize|establish|devise|formulate|demonstrate)\b', 'we propose'),
    (r'\bnovel (?:method|framework|approach|model|mechanism|architecture|paradigm|strategy)\b', 'novel method'),
    (r'\bnew (?:method|framework|approach|mechanism|paradigm)\b', 'new method'),
    (r'\bpioneer', 'pioneer'),
    (r'首次', '首次'),
    (r'提出(?:一种|了)?', '提出'),
    (r'开创', '开创'),
]
METHOD_CUE_PATTERNS = [(re.compile(p, re.I), label) for p, label in METHOD_CUES]


def method_cues(rec):
    text = rec.get('title', '') + ' ' + rec.get('abstract', '')
    hits = []
    for pat, label in METHOD_CUE_PATTERNS:
        if pat.search(text) and label not in hits:
            hits.append(label)
    if rec.get('first_author_claim') and 'explicit_first_flag' not in hits:
        hits.append('explicit_first_flag')
    return hits


def percentile_ranks(values):
    '''values: dict id -> number. Highest value gets percentile 1.0.'''
    ids = sorted(values)
    ordered = sorted(ids, key=lambda i: (values[i], i))
    ranks = {}
    n = len(ordered)
    pos = 0
    while pos < n:
        end = pos
        while end + 1 < n and values[ordered[end + 1]] == values[ordered[pos]]:
            end += 1
        pct = ((pos + end) / 2.0) / (n - 1) if n > 1 else 1.0
        for k in range(pos, end + 1):
            ranks[ordered[k]] = round(pct, 4)
        pos = end + 1
    return ranks


def select_representatives(records, stages, cfg):
    k = max(1, int(cfg.get('reps_per_stage', 3)))
    min_method = max(0, int(cfg.get('min_method_first', 1)))
    yearly = [rec for rec in records if rec.get('year') is not None]
    ref_year = int(cfg.get('reference_year') or (max(rec['year'] for rec in yearly) if yearly else 0))
    min_year = min((rec['year'] for rec in yearly), default=ref_year)
    info = {}
    for rec in records:
        year = rec.get('year')
        age = max(1, ref_year - year + 1) if year is not None else max(1, ref_year - min_year + 1)
        info[rec['id']] = {'rec': rec, 'cite_per_year': round(rec.get('citations', 0) / age, 4),
                           'age_adjusted': year is not None, 'cues': method_cues(rec)}
    topic_years = {}
    for rec in yearly:
        for topic in rec.get('topics', []):
            topic_years.setdefault(topic, []).append((rec['year'], rec['id']))
    topic_introducers = {}
    for topic, pairs in topic_years.items():
        earliest = min(y for y, _ in pairs)
        topic_introducers[topic] = sorted(rid for y, rid in pairs if y == earliest)
    stage_out = []
    for stage in stages:
        lo, hi = stage['year_span']
        stage_recs = [rec for rec in yearly if lo <= rec['year'] <= hi]
        stage_topics = sorted({t for rec in stage_recs for t in rec.get('topics', [])})
        if not stage_recs:
            stage_out.append({'stage': stage['stage'], 'year_span': [lo, hi], 'n_stage_records': 0,
                              'selected': [], 'median_citations': 0,
                              'coverage': {'stage_topics': [], 'covered': [], 'uncovered': []}})
            continue
        stage_ids = [rec['id'] for rec in stage_recs]
        impact = percentile_ranks({rid: info[rid]['cite_per_year'] for rid in stage_ids})
        cites_sorted = sorted(rec.get('citations', 0) for rec in stage_recs)
        mid = len(cites_sorted) // 2
        median_cites = cites_sorted[mid] if len(cites_sorted) % 2 else round(
            (cites_sorted[mid - 1] + cites_sorted[mid]) / 2.0, 2)
        by_cites = sorted(stage_ids, key=lambda i: (-info[i]['rec'].get('citations', 0), i))
        topic_counts = {}
        for rec in stage_recs:
            for topic in rec.get('topics', []):
                topic_counts[topic] = topic_counts.get(topic, 0) + 1
        candidates = {}
        for rec in stage_recs:
            rid = rec['id']
            topics = rec.get('topics', [])
            topic_first = [t for t in topics if rid in topic_introducers.get(t, [])]
            novelty = [t for t in topics if all(y >= lo for y, _ in topic_years.get(t, []))]
            comp = {'impact_percentile': impact[rid],
                    'method_first': 1.0 if info[rid]['cues'] else 0.0,
                    'topic_introduction': 1.0 if topic_first else 0.0,
                    'stage_novelty': 1.0 if novelty else 0.0}
            score = round(0.40 * comp['impact_percentile'] + 0.20 * comp['method_first']
                          + 0.20 * comp['topic_introduction'] + 0.20 * comp['stage_novelty'], 4)
            candidates[rid] = {'id': rid, 'title': rec.get('title', ''), 'year': rec['year'],
                               'citations': rec.get('citations', 0),
                               'cite_per_year': info[rid]['cite_per_year'], 'topics': topics,
                               'score': score, 'components': comp, 'method_cues': info[rid]['cues'],
                               'rank_by_citations': by_cites.index(rid) + 1,
                               'topic_first': topic_first, 'new_in_stage_topics': novelty}
        pool = sorted(stage_ids, key=lambda i: (-candidates[i]['score'],
                                                -info[i]['rec'].get('citations', 0), i))
        selected = []

        def take(rid):
            if rid not in selected and rid in candidates:
                selected.append(rid)

        for topic in sorted(topic_counts, key=lambda t: (-topic_counts[t], t)):
            if len(selected) >= k:
                break
            take([rid for rid in pool if topic in candidates[rid]['topics']][0])
        for rid in pool:
            if len(selected) >= k:
                break
            take(rid)
        if min_method > 0:
            have = sum(1 for rid in selected if candidates[rid]['method_cues'])
            method_pool = [rid for rid in pool if candidates[rid]['method_cues'] and rid not in selected]
            while have < min_method and method_pool:
                cand = method_pool.pop(0)
                if len(selected) < k:
                    selected.append(cand)
                else:
                    weakest = sorted(selected, key=lambda rid: (candidates[rid]['score'],
                                                                 candidates[rid]['citations'], rid))[0]
                    selected[selected.index(weakest)] = cand
                have += 1
        rows = []
        covered = set()
        for rid in selected:
            cand = candidates[rid]
            reasons = ['stage citation percentile %.2f (%.2f cites/year)' % (
                cand['components']['impact_percentile'], cand['cite_per_year'])]
            if cand['method_cues']:
                reasons.append('method-first cue: ' + ', '.join(cand['method_cues'][:2]))
            if cand['topic_first']:
                reasons.append('earliest corpus record on: ' + ', '.join(cand['topic_first']))
            if cand['new_in_stage_topics']:
                reasons.append('introduces topic absent before %d: %s' % (lo, ', '.join(cand['new_in_stage_topics'])))
            row = dict(cand)
            row['reasons'] = reasons
            row['long_tail'] = bool(cand['rank_by_citations'] > k or cand['citations'] < median_cites)
            rows.append(row)
            covered.update(cand['topics'])
        rows.sort(key=lambda r: (-r['score'], -r['citations'], r['id']))
        stage_out.append({'stage': stage['stage'], 'year_span': [lo, hi],
                          'n_stage_records': len(stage_recs), 'selected': rows,
                          'median_citations': median_cites,
                          'coverage': {'stage_topics': stage_topics,
                                       'covered': sorted(covered & set(stage_topics)),
                                       'uncovered': sorted(set(stage_topics) - covered)},
                          'criterion': '40% stage citation percentile + 20% method-first + 20% topic introduction + 20% stage novelty; coverage first then score; reserve method-first slot'})
    return {'criterion': 'per-stage selection; not a total-citation ranking',
            'topic_introducers': {t: ids for t, ids in sorted(topic_introducers.items())},
            'stages': stage_out}


GAP_CUES = re.compile(r'(open question|remains? (?:unclear|unknown|unresolved|open|elusive|debated|controversial|uncertain|untested|unexplored|disputed)|remains? to be (?:seen|tested|determined|established|verified)|unresolved|unanswered|not yet|has not been|have not been|has yet to|have yet to|lack of|lacking|insufficient|no consensus|controvers|conflicting|limitation|future (?:work|studies|research)|further (?:study|research|work)|warrants? further|requires? further|underexplored|understudied|under-explored|under-studied|尚无|尚未|仍不清楚|仍未知|仍不清楚|仍待|仍需|尚需|未解决|缺乏|不足|存在争议|有待|空白|局限)', re.I)
TYPE_RULES = [
    ('unresolved_conflict', re.compile(r'(conflict|controvers|disagree|contradict|inconsisten|no consensus|争议|冲突|矛盾)', re.I)),
    ('data_scarcity', re.compile(r'(lack of|insufficient|few studies|scarce|understudied|缺乏|不足|较少|数据不足)', re.I)),
    ('method_failure_boundary', re.compile(r'(fail|cannot|unable|only works?|limit|degrad|unclear|remains? (?:unclear|unknown)|失效|无法|局限|仅适用|退化)', re.I)),
]
SKIP_QUOTES = {'none', 'n/a', 'na', 'nil', 'no known limitations', '无', '暂无', '没有'}


def classify_gap_type(text):
    for gtype, pattern in TYPE_RULES:
        if pattern.search(text):
            return gtype
    return 'open_question'


def key_terms(text):
    tokens = canon_surface(text).split()
    return sorted({singular(t) for t in tokens if len(t) >= 4 and t not in STOPWORDS and not t.isdigit()})


def gap_candidates(rec):
    out = []
    seen = set()
    for sent in rec.get('limitations', []):
        cleaned = sent.strip()
        if len(cleaned) < 12 or cleaned.lower() in SKIP_QUOTES:
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            out.append({'field': 'limitations', 'quote': cleaned[:320]})
    for field in ('abstract', 'text'):
        for sent in to_sentences(rec.get(field, '')):
            if sent not in seen and len(sent) <= 400 and GAP_CUES.search(sent):
                seen.add(sent)
                out.append({'field': field, 'quote': sent[:320]})
    return out


def find_gaps(records, cfg):
    min_records = max(1, int(cfg.get('gap_min_records', 2)))
    cluster_min = float(cfg.get('gap_cluster_jaccard', 0.25))
    themes = [t for t in (cfg.get('gap_themes') or []) if isinstance(t, dict) and t.get('id')]
    theme_pats = []
    for theme in themes:
        pats = [re.compile(re.escape(norm_key(t)), re.I) for t in theme.get('terms', []) if norm_text(t)]
        theme_pats.append((theme, pats))
    clusters = []
    by_theme = {}
    n_candidates = 0
    for rec in sorted(records, key=lambda r: r['id']):
        for cand in gap_candidates(rec):
            n_candidates += 1
            quote = cand['quote']
            low = quote.lower()
            matched = None
            for theme, pats in theme_pats:
                if any(p.search(low) for p in pats):
                    matched = theme
                    break
            entry = {'id': rec['id'], 'field': cand['field'], 'quote': quote,
                     'locator': rec.get('locator', ''), 'source_file': rec.get('source_file', '')}
            if matched is not None:
                key = matched['id']
                if key not in by_theme:
                    cluster = {'cluster_id': key, 'type': matched.get('type') or classify_gap_type(quote),
                               'title': matched.get('title') or key,
                               'statement_zh': matched.get('statement_zh') or '',
                               'min_records': int(matched.get('min_records') or min_records),
                               'quotes': [], 'auto': False, 'tokens': set()}
                    by_theme[key] = cluster
                    clusters.append(cluster)
                by_theme[key]['quotes'].append(entry)
                continue
            gtype = classify_gap_type(quote)
            tokens = set(key_terms(quote))
            best = None
            best_j = 0.0
            for cluster in clusters:
                if not (cluster['auto'] and cluster['type'] == gtype and cluster['tokens']):
                    continue
                inter = len(tokens & cluster['tokens'])
                union = len(tokens | cluster['tokens'])
                j = inter / union if union else 0.0
                if j >= cluster_min and j > best_j:
                    best, best_j = cluster, j
            if best is None:
                best = {'cluster_id': '', 'type': gtype, 'title': '', 'statement_zh': '',
                        'min_records': min_records, 'quotes': [], 'auto': True, 'tokens': set()}
                clusters.append(best)
            best['quotes'].append(entry)
            best['tokens'] |= tokens
    items = []
    for index, cluster in enumerate(clusters, start=1):
        ids = sorted({q['id'] for q in cluster['quotes']})
        distinct = len(ids)
        lim_fields = sum(1 for q in cluster['quotes'] if q['field'] == 'limitations')
        needed = cluster['min_records']
        supported = distinct >= needed
        if supported:
            confidence = 'high' if distinct >= max(3, needed + 1) and lim_fields >= 2 else 'medium'
        else:
            confidence = 'low'
        shortest = sorted(cluster['quotes'], key=lambda q: (len(q['quote']), q['id'], q['quote']))[0]
        statement = shortest['quote']
        items.append({
            'gap_id': '',
            'cluster_id': cluster['cluster_id'] or ('auto-%02d' % index),
            'title': cluster['title'],
            'type': cluster['type'],
            'status': 'gap' if supported else 'single_source_lead',
            'statement': statement,
            'statement_zh': cluster['statement_zh'] or statement[:200],
            'distinct_records': distinct,
            'mentions': len(cluster['quotes']),
            'support_ids': ids,
            'evidence': sorted(cluster['quotes'], key=lambda q: (q['id'], q['field'], q['quote'])),
            'confidence': confidence,
            'criterion': '>= %d distinct records with explicit limitation/open-question/conflict statements' % needed,
            'limitation_field_quotes': lim_fields,
        })
    items.sort(key=lambda g: (0 if g['status'] == 'gap' else 1, -g['distinct_records'], g['type'], g['statement']))
    for i, item in enumerate(items, start=1):
        item['gap_id'] = 'G%02d' % i
    gaps = [g for g in items if g['status'] == 'gap']
    leads = [g for g in items if g['status'] == 'single_source_lead']
    return {'items': items, 'n_candidates': n_candidates, 'n_gaps': len(gaps),
            'n_single_source': len(leads), 'gap_min_records': min_records,
            'rule': 'absence of records in the corpus is never evidence of a gap; only explicit statements in >= gap_min_records distinct records qualify',
            'excluded_notes': ['statements without explicit limitation/open-question cues are not treated as gaps',
                               'multiple mentions inside one record count once per record'],
            'scope_note': ''}


CONFLICT_CUES = re.compile(r'(conflict|controvers|disagree|contradict|inconsisten|no consensus|debated|dispute|争议|冲突|矛盾|不一致)', re.I)


def find_conflicts(records, gaps, cfg):
    '''Surface conflict-flavoured gap clusters as reported-conflict evidence.'''
    items = []
    for gap in gaps.get('items', []):
        if gap.get('type') != 'unresolved_conflict' or gap.get('status') != 'gap':
            continue
        statements = []
        for ev in gap.get('evidence', []):
            quote = ev.get('quote', '')
            cues = sorted({m.group(0).lower() for m in CONFLICT_CUES.finditer(quote)})
            statements.append({'id': ev['id'], 'field': ev.get('field', ''),
                               'quote': quote, 'cues': cues,
                               'explicit_conflict_cue': bool(cues),
                               'locator': ev.get('locator', ''), 'source_file': ev.get('source_file', '')})
        statements.sort(key=lambda s: (0 if s['explicit_conflict_cue'] else 1, s['id'], s['quote']))
        explicit = [s for s in statements if s['explicit_conflict_cue']]
        items.append({
            'conflict_id': 'CF%02d' % (len(items) + 1),
            'gap_id': gap.get('gap_id', ''),
            'cluster_id': gap.get('cluster_id', ''),
            'status': 'reported_conflict',
            'distinct_records': gap.get('distinct_records', 0),
            'support_ids': gap.get('support_ids', []),
            'statement': gap.get('statement', ''),
            'statement_zh': gap.get('statement_zh', ''),
            'statements': statements,
            'n_cue_statements': len(explicit),
            'confidence': gap.get('confidence', 'low'),
            'criterion': 'gap cluster typed unresolved_conflict with >= gap_min_records distinct records',
            'note': 'reported disagreement in corpus statements; sides are not adjudicated and no external validation is implied',
        })
    n = len(items)
    return {'items': items, 'n_conflicts': n,
            'status': 'reported_conflict' if n else 'none_found',
            'rule': 'conflicts are derived only from unresolved_conflict gap clusters with explicit statements in multiple distinct records',
            'scope_note': 'absence of conflict clusters means no conflicting claims were stated in the supplied corpus, not that the field agrees'}
