'''Topic canonicalization, evolution states and stage segmentation.'''
from __future__ import annotations

import re

from rt_io import norm_key, norm_text

STOPWORDS = frozenset((
    'the', 'and', 'for', 'with', 'from', 'that', 'this', 'are', 'was', 'were', 'has', 'have',
    'into', 'using', 'used', 'based', 'via', 'its', 'their', 'our', 'can', 'not', 'but', 'than',
    'then', 'when', 'which', 'while', 'also', 'such', 'more', 'most', 'between', 'under', 'over',
    'through', 'within', 'without', 'these', 'those', 'they', 'them', 'been', 'being', 'may',
    'might', 'could', 'would', 'should', 'about', 'after', 'before', 'during', 'among', 'across',
    'study', 'studies', 'paper', 'papers', 'results', 'result', 'show', 'shows', 'shown', 'found',
    'propose', 'proposed', 'present', 'presented', 'new', 'novel', 'approach', 'method', 'methods',
    'model', 'models', 'analysis', 'data', 'review', 'research', 'however', 'although', 'because',
))


def singular(token):
    if len(token) > 4 and token.endswith('ies'):
        return token[:-3] + 'y'
    if len(token) > 4 and token.endswith(('ches', 'shes', 'xes', 'zes', 'ses')):
        return token[:-2]
    if len(token) > 3 and token.endswith('s') and not token.endswith(('ss', 'us', 'is')):
        return token[:-1]
    return token


def canon_surface(text):
    key = norm_key(text).replace('-', ' ').replace('_', ' ').replace('/', ' ')
    key = re.sub(r'[^\w\s\u4e00-\u9fff+]', ' ', key)
    return ' '.join(singular(tok) for tok in key.split()).strip()


def build_alias_index(cfg):
    '''Map canonical surface form -> canonical label; also keep declared variants.'''
    index = {}
    variants = {}
    for canonical, aliases in (cfg.get('aliases') or {}).items():
        label = norm_text(canonical)
        if not label:
            continue
        surfaces = [label] + [norm_text(a) for a in (aliases or []) if norm_text(a)]
        variants[label] = sorted(set(surfaces))
        for surface in surfaces:
            key = canon_surface(surface)
            if key and key not in index:
                index[key] = label
    for canonical in (cfg.get('lexicon') or {}):
        label = norm_text(canonical)
        key = canon_surface(label)
        if label and key and key not in index:
            index[key] = label
            variants.setdefault(label, [label])
    return index, variants


def build_lexicon(cfg, alias_index):
    '''Build word-boundary phrase patterns for topics listed in cfg lexicon.'''
    phrases = {}
    for canonical, terms in (cfg.get('lexicon') or {}).items():
        label = norm_text(canonical)
        if not label:
            continue
        bucket = phrases.setdefault(label, set())
        for term in [label] + [norm_text(t) for t in terms or []]:
            surface = canon_surface(term)
            if surface:
                bucket.add(surface)
        for alias in (cfg.get('aliases') or {}).get(label, []) or []:
            surface = canon_surface(alias)
            if surface:
                bucket.add(surface)
    lexicon = {}
    for label, terms in phrases.items():
        pats = [re.compile(r'(?<![a-z0-9])' + re.escape(t) + r'(?:s|es)?(?![a-z0-9])')
                for t in sorted(terms)]
        if pats:
            lexicon[label] = pats
    return lexicon


def assign_topics(records, cfg):
    alias_index, variants = build_alias_index(cfg)
    lexicon = build_lexicon(cfg, alias_index)
    ambiguous = {norm_key(t) for t in (cfg.get('ambiguous_terms') or [])}
    unknown_map = {}
    for rec in records:
        topics = []
        evidence = {}
        surfaces = {}

        def add_topic(label, surface, source):
            if label not in topics:
                topics.append(label)
                surfaces[label] = []
            evidence.setdefault(label, []).append({'surface': surface, 'source': source})
            if surface and surface not in surfaces[label]:
                surfaces[label].append(surface)

        for kw in rec.get('keywords', []):
            key = canon_surface(kw)
            if not key:
                continue
            if key in alias_index:
                add_topic(alias_index[key], kw, 'keyword')
            else:
                add_topic(unknown_map.setdefault(key, norm_key(kw)), kw, 'keyword')
        scan = ' ' + canon_surface(rec.get('title', '') + ' ' + rec.get('abstract', '')) + ' '
        for label, pats in lexicon.items():
            for pat in pats:
                match = pat.search(scan)
                if match:
                    add_topic(label, match.group(0).strip(), 'text')
                    break
        rec['topics'] = topics
        rec['topic_evidence'] = evidence
        rec['topic_surfaces'] = surfaces
        flags = []
        for label in topics:
            if any(norm_key(s) in ambiguous for s in surfaces.get(label, [])):
                flags.append('ambiguous_term:' + label)
        rec['topic_flags'] = flags
    return {'alias_index': alias_index, 'variants': variants, 'ambiguous_terms': sorted(ambiguous)}


def topic_tables(records, windows):
    unclassified = sorted(rec['id'] for rec in records if not rec['topics'])
    per_topic = {}
    for rec in records:
        year = rec.get('year')
        for label in rec['topics']:
            info = per_topic.setdefault(label, {'label': label, 'total': 0, 'ids': [], 'windows': {},
                                                'years': {}, 'surfaces': {}, 'all_surfaces': []})
            info['total'] += 1
            info['ids'].append(rec['id'])
            rec_surfaces = rec.get('topic_surfaces', {}).get(label, [])
            for surface in rec_surfaces:
                if surface not in info['all_surfaces']:
                    info['all_surfaces'].append(surface)
            if year is None:
                continue
            info['years'][str(year)] = info['years'].get(str(year), 0) + 1
            for win in windows:
                if win['start'] <= year <= win['end']:
                    key = win['label']
                    info['windows'][key] = info['windows'].get(key, 0) + 1
                    bucket = info['surfaces'].setdefault(key, {})
                    for surface in rec_surfaces:
                        bucket[surface] = bucket.get(surface, 0) + 1
                    break
    for info in per_topic.values():
        info['ids'] = sorted(info['ids'])
        info['all_surfaces'] = sorted(info['all_surfaces'])
        info['years'] = {k: info['years'][k] for k in sorted(info['years'], key=int)}
    return per_topic, unclassified


def classify_topic(label, info, windows, cfg):
    min_active = int(cfg.get('topic_min_records', 2))
    labels = [w['label'] for w in windows]
    totals = [w['n'] for w in windows]
    counts = [info['windows'].get(lbl, 0) for lbl in labels]
    shares = [(round(c / t, 4) if t else 0.0) for c, t in zip(counts, totals)]
    total = info['total']
    n = len(labels)
    evidence = {'window_counts': dict(zip(labels, counts)), 'window_shares': dict(zip(labels, shares))}
    early, late, share_delta = [], [], 0.0
    first_idx = None
    if counts:
        first_idx = next((i for i, c in enumerate(counts) if c > 0), None)
        last_idx = next((i for i in range(n - 1, -1, -1) if counts[i] > 0), None)
        peak_idx = max(range(n), key=lambda i: (counts[i], -i))
        evidence['first_window'] = labels[first_idx] if first_idx is not None else None
        evidence['last_window'] = labels[last_idx] if last_idx is not None else None
        evidence['peak_window'] = labels[peak_idx]
        half = max(1, n // 2) if n >= 2 else 1
        early = counts[:n - half] if n >= 2 else counts[:1]
        late = counts[n - half:] if n >= 2 else counts[:1]
        early_share = sum(shares[:len(early)]) / max(1, len(early))
        late_share = sum(shares[len(shares) - len(late):]) / max(1, len(late))
        share_delta = round(late_share - early_share, 4)
        evidence.update({'early_sum': sum(early), 'late_sum': sum(late),
                         'early_mean_share': round(early_share, 4),
                         'late_mean_share': round(late_share, 4), 'share_delta': share_delta})
    if total < min_active:
        state = 'sparse_evidence'
    elif n < 2 or not counts:
        state = 'undetermined_short_span'
    elif sum(early) == 0 and sum(late) >= min_active:
        state = 'emerging'
    elif sum(early) >= min_active and sum(late) * 2 <= sum(early) and counts[-1] == 0:
        state = 'declining'
    elif sum(early) >= min_active and sum(late) * 2 <= sum(early) and shares[-1] < shares[first_idx]:
        state = 'declining'
    elif share_delta >= 0.05 and sum(late) > sum(early):
        state = 'growing'
    else:
        state = 'stable'
    dominant = {}
    for lbl, bucket in sorted(info['surfaces'].items()):
        if bucket:
            dominant[lbl] = sorted(bucket.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return {'label': label, 'state': state, 'total': total, 'evidence': evidence,
            'dominant_surface_by_window': dominant,
            'terminology_drift': len(set(dominant.values())) > 1,
            'variants_observed': info['all_surfaces'], 'n_variants': len(info['all_surfaces'])}


def build_stages(windows, per_topic, turning_points, cfg):
    '''Split windows into stages at output turning points or topic turnover.'''
    if not windows:
        return []
    jaccard_min = float(cfg.get('stage_jaccard', 0.5))
    labels = [w['label'] for w in windows]
    active = [{t for t, info in per_topic.items() if info['windows'].get(lbl, 0) > 0} for lbl in labels]
    turn_years = sorted({tp['boundary_year'] for tp in turning_points})
    breaks = {}
    for i in range(1, len(windows)):
        a, b = active[i - 1], active[i]
        union = a | b
        jac = round(len(a & b) / len(union), 4) if union else 1.0
        triggers = []
        if jac < jaccard_min:
            triggers.append('topic_turnover:jaccard=' + str(jac))
        for year in turn_years:
            if windows[i]['start'] <= year <= windows[i]['end']:
                triggers.append('output_turn:' + str(year))
        if triggers:
            breaks[i] = triggers
    bounds = [0] + sorted(breaks) + [len(windows)]
    stages = []
    prev_topics = set()
    for s_idx in range(len(bounds) - 1):
        lo, hi = bounds[s_idx], bounds[s_idx + 1]
        wins = windows[lo:hi]
        stage_labels = [w['label'] for w in wins]
        counts = [w['n'] for w in wins]
        n_total = sum(counts)
        stage_topics = {}
        for lbl in stage_labels:
            for topic, info in per_topic.items():
                c = info['windows'].get(lbl, 0)
                if c:
                    stage_topics[topic] = stage_topics.get(topic, 0) + c
        first_n, last_n = counts[0], counts[-1]
        growth = round((last_n - first_n) / first_n, 4) if first_n else None
        prior_n = windows[lo - 1]['n'] if lo > 0 else None
        vs_prior = round((first_n - prior_n) / prior_n, 4) if prior_n else None
        if lo == 0 and first_n <= 2 and n_total <= 10:
            label = 'emergence'
        elif growth is not None and growth >= 0.25:
            label = 'growth'
        elif growth is not None and growth <= -0.25:
            label = 'decline'
        else:
            label = 'plateau'
        topics_now = set(stage_topics)
        top = sorted(stage_topics.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        stages.append({
            'stage': 'S%d' % (s_idx + 1),
            'windows': stage_labels,
            'year_span': [wins[0]['start'], wins[-1]['end']],
            'n_records': n_total,
            'window_counts': dict(zip(stage_labels, counts)),
            'growth_first_to_last': growth,
            'growth_vs_prior_window': vs_prior,
            'label': label,
            'triggers': breaks.get(lo, ['start_of_series'] if lo == 0 else []),
            'top_topics': [{'topic': t, 'n': c} for t, c in top],
            'all_topics': sorted(topics_now),
            'new_topics': sorted(topics_now - prev_topics) if lo > 0 else sorted(topics_now),
            'dropped_topics': sorted(prev_topics - topics_now) if lo > 0 else [],
        })
        prev_topics = topics_now
    return stages
