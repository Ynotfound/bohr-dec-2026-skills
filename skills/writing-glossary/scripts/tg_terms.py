"""Deterministic term extraction: gloss pairs, seed concepts, evidence spans and inclusion decisions."""
from __future__ import annotations
import re
from collections import Counter
import tg_util as U

PENDING_REASONS = ['no_academic_source', 'abstract_only', 'keyword_only_no_definition', 'gloss_without_definition',
                   'mapping_unverified', 'concept_mismatch', 'access_failed', 'missing_source', 'unread_source',
                   'metadata_only', 'unpaired_concept', 'not_in_materials', 'disputed', 'evidence_not_found']
BLOCKED_ACCESS = ('access_failed', 'missing', 'unread', 'metadata_only')
BLOCKED_REASON = {'access_failed': 'access_failed', 'missing': 'missing_source', 'unread': 'unread_source',
                  'metadata_only': 'metadata_only'}


def title_regex(term):
    """Plural-tolerant term pattern used only to match concept names against blocked source titles."""
    t = (term or '').strip()
    if not t:
        return None
    if U.has_han(t):
        return re.compile(re.escape(t))
    parts = [re.escape(x) for x in re.split(r'\s+', t) if x]
    if not parts:
        return None
    body = r'[\s\-]+'.join(p + r'(?:s|es)?' for p in parts)
    return re.compile(r'(?<![A-Za-z])' + body + r'(?![A-Za-z])', re.I)


def blocked_from_titles(names, srcinfo, existing=None):
    """Blocked-access sources whose title mentions the concept; title only supports 'unavailable', never a quote."""
    out = list(existing or [])
    pats = []
    for n in names:
        rx = title_regex(n)
        if rx is not None:
            pats.append((str(n), rx))
    if not pats:
        return out
    for s in srcinfo.get('sources', []):
        if s.get('access') not in BLOCKED_ACCESS:
            continue
        title = str(s.get('title') or '')
        if not title or any(tok in title.lower() for tok in ('未命名来源', 'untitled')):
            continue
        if any(rx.search(title) for _, rx in pats):
            b = {'id': s['id'], 'access': s['access']}
            if b not in out:
                out.append(b)
    return out


def readable_units(srcinfo):
    out = []
    for s in srcinfo['sources']:
        if s['access'] in ('full_text', 'abstract_only') and s['sections']:
            out.append(s)
    return out


def base_ev(src, locator, sent):
    return {
        'source_id': src['id'], 'locator': locator, 'quote': sent,
        'read_scope': 'full_text' if src['access'] == 'full_text' else 'abstract',
        'access': src['access'], 'academic': src['academic'], 'kind': src['kind'],
    }


def extract_glosses(srcinfo):
    spans = []
    seen = set()
    for src in readable_units(srcinfo):
        for loc, stext in src['sections']:
            for si, sent in enumerate(U.split_sentences(stext)):
                locator = '%s#s%d' % (loc, si + 1)
                for m in U.GLOSS_ZH_EN.finditer(sent):
                    zh = U.trim_zh(m.group(1))
                    en = U.clean_en(m.group(2))
                    acr = (m.group(3) or '').strip()
                    if len(zh) < 2 or len(en) < 3:
                        continue
                    if acr and not re.fullmatch(r"[A-Za-z][A-Za-z0-9\-]{1,9}", acr):
                        acr = ''
                    key = (src['id'], locator, U.norm_zh(zh), U.norm_en(en))
                    if key in seen:
                        continue
                    seen.add(key)
                    rec = base_ev(src, locator, sent)
                    rec.update({'zh': zh, 'en': en, 'acronym': acr})
                    spans.append(rec)
                for m in U.GLOSS_EN_ZH.finditer(sent):
                    en = U.clean_en(m.group(1))
                    zh = U.trim_zh(m.group(2))
                    if len(zh) < 2 or len(en) < 3:
                        continue
                    key = (src['id'], locator, U.norm_zh(zh), U.norm_en(en))
                    if key in seen:
                        continue
                    seen.add(key)
                    rec = base_ev(src, locator, sent)
                    rec.update({'zh': zh, 'en': en, 'acronym': ''})
                    spans.append(rec)
    spans.sort(key=lambda x: (x['source_id'], x['locator'], U.norm_zh(x['zh']), U.norm_en(x['en'])))
    return spans


class _DSU:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.p[rb] = ra
            else:
                self.p[ra] = rb


def _pick_surface(pairs):
    counts = {}
    for key, surface in pairs:
        counts.setdefault(key, Counter())[surface] += 1
    ranked = sorted(counts.items(), key=lambda kv: (-sum(kv[1].values()), min(kv[1]), kv[0]))
    main_key, counter = ranked[0]
    surface = sorted(counter.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0][:1].isupper(), kv[0]))[0][0]
    others = sorted(s for s in counter if s != surface)
    return main_key, surface, others


def build_clusters(gloss_spans):
    dsu = _DSU()
    for g in gloss_spans:
        dsu.union('z:' + U.norm_zh(g['zh']), 'e:' + U.norm_en(g['en']))
    grouped = {}
    for g in gloss_spans:
        root = dsu.find('z:' + U.norm_zh(g['zh']))
        grouped.setdefault(root, []).append(g)
    clusters = []
    for root in sorted(grouped):
        items = grouped[root]
        zh_key, zh, zh_others = _pick_surface([(U.norm_zh(g['zh']), g['zh']) for g in items])
        en_key, en, en_others = _pick_surface([(U.norm_en(g['en']), g['en']) for g in items])
        acrs = sorted({g['acronym'] for g in items if g.get('acronym')})
        aliases = []
        for a in zh_others + en_others:
            if a not in (zh, en) and a not in aliases:
                aliases.append(a)
        clusters.append({'zh_key': zh_key, 'zh': zh, 'en_key': en_key, 'en': en, 'aliases': aliases,
                         'acronyms': acrs, 'gloss_edges': items, 'seeds': [], 'seed_only': False, 'refs': []})
    return clusters


def parse_pairs_from_text(text):
    pairs = []
    s = str(text or '')
    for m in U.GLOSS_ZH_EN.finditer(s):
        zh = U.trim_zh(m.group(1))
        en = U.clean_en(m.group(2))
        if len(zh) >= 2 and len(en) >= 3:
            pairs.append((zh, en))
    for m in U.GLOSS_EN_ZH.finditer(s):
        zh = U.trim_zh(m.group(2))
        en = U.clean_en(m.group(1))
        if len(zh) >= 2 and len(en) >= 3:
            pairs.append((zh, en))
    return pairs


def _add_seed(seeds, zh, en, origin, otype, text=''):
    zh = (zh or '').strip()
    en = (en or '').strip()
    if not zh and not en:
        return
    key = (U.norm_zh(zh) if zh else '', U.norm_en(en) if en else '')
    for sd in seeds:
        if sd['key'] == key:
            if origin not in sd['origins']:
                sd['origins'].append(origin)
            if otype not in sd['origin_types']:
                sd['origin_types'].append(otype)
            if text and text not in sd['texts']:
                sd['texts'].append(text)
            return
    seeds.append({'zh': zh, 'en': en, 'key': key, 'origins': [origin], 'origin_types': [otype],
                  'texts': [text] if text else [], 'refs': []})


def _seed_from_text(seeds, text, origin, otype):
    text = str(text or '')
    pairs = parse_pairs_from_text(text)
    if pairs:
        for zh, en in pairs:
            _add_seed(seeds, zh, en, origin, otype, text)
        return len(pairs)
    n = 0
    for m in re.finditer(r'[「『“"]([^」』”"]{2,40})[」』”"]', text):
        seg = m.group(1).strip()
        if U.has_han(seg) and len(seg) <= 12:
            _add_seed(seeds, seg, '', origin, otype, text)
            n += 1
        elif re.fullmatch(r"[A-Za-z][A-Za-z\- ]{2,40}", seg):
            _add_seed(seeds, '', seg, origin, otype, text)
            n += 1
    return n


def _bare_seed(seeds, text, origin, otype):
    seg = str(text or '').strip().strip('「」『』“”"\'，。,.;；:：')
    if not seg or re.search(r'[，。；：、]', seg):
        return
    if U.has_han(seg):
        if 2 <= len(seg) <= 12:
            _add_seed(seeds, seg, '', origin, otype, '')
    else:
        words = seg.split()
        if 1 <= len(words) <= 6 and re.fullmatch(r"[A-Za-z][A-Za-z0-9\-/ ]*", seg):
            _add_seed(seeds, '', seg, origin, otype, '')


def collect_seeds(brief, rows, requests, srcinfo):
    seeds = []
    concepts = brief.get('concepts') if isinstance(brief, dict) else None
    for i, item in enumerate(U.as_list(concepts)):
        origin = 'brief:concept%d' % (i + 1)
        if isinstance(item, dict):
            zh = str(U.first(item, ['zh', 'cn', 'chinese', 'term_zh', 'zh_name', 'name_zh', 'cn_name',
                                    'chinese_name', 'term_chinese', '中文', '中文名', '中文术语']) or '')
            en = str(U.first(item, ['en', 'english', 'term_en', 'en_name', 'name_en', 'en_term',
                                    'english_name', 'term_english', '英文', '英文名', '英文术语']) or '')
            label = str(U.first(item, ['label', 'text', 'name', 'term', 'concept', 'title', 'topic', 'theme',
                                        'subject', '主题', '关键词']) or '')
            if zh or en:
                _add_seed(seeds, zh, en, origin, 'brief', label)
            elif _seed_from_text(seeds, label, origin, 'brief') == 0:
                _bare_seed(seeds, label, origin, 'brief')
        else:
            txt = str(item)
            if _seed_from_text(seeds, txt, origin, 'brief') == 0:
                _bare_seed(seeds, txt, origin, 'brief')
    for row in rows:
        _add_seed(seeds, row.get('zh', ''), row.get('en', ''), 'existing:' + row['id'], 'existing', '')
    for rq in requests:
        origin = 'request:' + rq['id']
        text = rq.get('text', '')
        _seed_from_text(seeds, text, origin, 'request')
        if rq.get('zh') or rq.get('en'):
            _add_seed(seeds, rq.get('zh') or '', rq.get('en') or '', origin, 'request', text)
    all_ids = sorted(srcinfo['route_to_work'].keys(), key=lambda x: (-len(x), x))
    for sd in seeds:
        refs = []
        for t in sd.get('texts', []):
            for sid in all_ids:
                if re.search(r'(?<![A-Za-z0-9])' + re.escape(sid) + r'(?![A-Za-z0-9])', t) and sid not in refs:
                    refs.append(sid)
        sd['refs'] = refs
    return seeds


def seed_concept(seed, units=None):
    zh = (seed.get('zh') or '').strip()
    en = (seed.get('en') or '').strip()
    c = {'zh_key': U.norm_zh(zh) if zh else '', 'zh': zh, 'en_key': U.norm_en(en) if en else '', 'en': en,
         'aliases': [], 'acronyms': [], 'gloss_edges': [], 'seeds': [seed], 'seed_only': True,
         'refs': list(seed.get('refs', []))}
    seed['cluster'] = c
    if units is not None:
        c['_units'] = units
        c['evidence'] = gather_evidence(c)
    return c


def attach_seeds(clusters, seeds, diagnostics):
    zh_index = {}
    en_index = {}
    for c in clusters:
        if c.get('zh_key'):
            zh_index.setdefault(c['zh_key'], []).append(c)
        if c.get('en_key'):
            en_index.setdefault(c['en_key'], []).append(c)
    conflicts = []
    for sd in seeds:
        cz = zh_index.get(sd['key'][0]) if sd['key'][0] else None
        ce = en_index.get(sd['key'][1]) if sd['key'][1] else None
        if cz and ce and cz[0] is ce[0]:
            c = cz[0]
            c['seeds'].append(sd)
            for r in sd.get('refs', []):
                if r not in c.get('refs', []):
                    c.setdefault('refs', []).append(r)
            sd['cluster'] = c
        elif cz and ce and cz[0] is not ce[0]:
            info = {'zh_in_cluster_en': cz[0]['en'], 'zh_cluster': cz[0]['zh_key'],
                    'en_in_cluster_zh': ce[0]['zh'], 'en_cluster': ce[0]['en_key']}
            conflicts.append((sd, info))
            sd['conflict'] = info
        elif cz or ce:
            c = (cz or ce)[0]
            c['seeds'].append(sd)
            for r in sd.get('refs', []):
                if r not in c.get('refs', []):
                    c.setdefault('refs', []).append(r)
            sd['cluster'] = c
            if not c.get('zh_key') or not c.get('en_key'):
                sd['partial'] = True
        else:
            c = seed_concept(sd)
            clusters.append(c)
            if c['zh_key']:
                zh_index.setdefault(c['zh_key'], []).append(c)
            if c['en_key']:
                en_index.setdefault(c['en_key'], []).append(c)
            sd['cluster'] = c
    return conflicts


def gather_evidence(cluster):
    names = []
    for n in [cluster.get('zh', ''), cluster.get('en', '')] + list(cluster.get('aliases', [])) + list(cluster.get('acronyms', [])):
        n = (n or '').strip()
        if n and n not in names:
            names.append(n)
    pats = []
    for n in names:
        rx = U.word_regex(n)
        if rx is not None:
            pats.append((n, rx))
    gloss_locs = {(g['source_id'], g['locator']) for g in cluster.get('gloss_edges', [])}
    out = []
    seen = set()
    for src in cluster.get('_units', []):
        for loc, stext in src['sections']:
            for si, sent in enumerate(U.split_sentences(stext)):
                locator = '%s#s%d' % (loc, si + 1)
                matched = [n for n, rx in pats if rx.search(sent)]
                if not matched:
                    continue
                key = (src['id'], locator, sent)
                if key in seen:
                    continue
                seen.add(key)
                rec = base_ev(src, locator, sent)
                rec['is_gloss'] = (src['id'], locator) in gloss_locs
                rec['def_hit'] = U.cue_hit(sent, U.DEF_CUES)
                rec['bound_hit'] = U.cue_hit(sent, U.BOUNDARY_CUES)
                rec['matched'] = matched
                rec['origin'] = 'extracted'
                out.append(rec)
    out.sort(key=lambda x: (x['source_id'], x['locator'], x['quote']))
    return out


def _pending(reason, detail, action):
    return {'outcome': 'pending', 'reason': reason, 'reason_detail': detail, 'suggested_action': action,
            'basis': '', 'definition_ev': None, 'boundary_ev': None}


def _collected(basis, def_ev, bound_ev):
    return {'outcome': 'collected', 'basis': basis, 'definition_ev': def_ev, 'boundary_ev': bound_ev,
            'reason': '', 'reason_detail': '', 'suggested_action': ''}


def decide(cluster, evidence):
    zh = (cluster.get('zh') or '').strip()
    en = (cluster.get('en') or '').strip()
    ev = list(evidence)
    full_acad = [e for e in ev if e['access'] == 'full_text' and e['academic']]
    abs_acad = [e for e in ev if e['access'] == 'abstract_only' and e['academic']]
    nonacad = [e for e in ev if not e['academic']]
    defs = sorted([e for e in full_acad if e.get('def_hit')], key=lambda x: (x['source_id'], x['locator']))
    bounds = sorted([e for e in full_acad if e.get('bound_hit')], key=lambda x: (x['source_id'], x['locator']))
    works_full = sorted({e['source_id'] for e in full_acad})
    blocked = cluster.get('blocked', [])
    conflict = cluster.get('conflict')
    if conflict:
        return _pending('concept_mismatch', 'mapping conflicts with source glosses: zh is glossed as %s, en is glossed with %s' % (conflict.get('zh_in_cluster_en'), conflict.get('en_in_cluster_zh')), 'confirm intended concept and re-verify against source')
    if not zh or not en:
        detail = 'only %s surface form available; counterpart not found in readable materials' % ('Chinese' if zh else 'English')
        return _pending('unpaired_concept', detail, 'supply a source that carries the missing-language expression')
    if full_acad:
        if defs:
            return _collected('explicit_definition', defs[0], bounds[0] if bounds else None)
        if len(works_full) >= 2:
            anchor = sorted(full_acad, key=lambda x: (not x.get('is_gloss'), x['source_id'], x['locator']))[0]
            return _collected('usage_consensus', anchor, bounds[0] if bounds else None)
        if cluster.get('gloss_edges'):
            return _pending('gloss_without_definition', 'bilingual gloss in one full-text academic source (%s) but no definition cue and no second work' % ', '.join(works_full), 'locate a definition sentence or a second independent source')
        return _pending('keyword_only_no_definition', 'occurrence in %s without definition cue; keyword presence alone is not a definition' % ', '.join(works_full), 'locate a definition sentence or a second independent source')
    if abs_acad:
        return _pending('abstract_only', 'evidence limited to abstract-level material: %s' % ', '.join(sorted({e['source_id'] for e in abs_acad})), 'obtain and read the full text')
    if nonacad:
        return _pending('no_academic_source', 'evidence only from non-academic sources: %s' % ', '.join(sorted({e['source_id'] for e in nonacad})), 'find an academic source with a verifiable quote')
    if blocked:
        acc = blocked[0].get('access') or 'access_failed'
        reason = BLOCKED_REASON.get(acc, acc if acc in PENDING_REASONS else 'access_failed')
        return _pending(reason, 'no readable evidence; referenced source(s) %s' % ', '.join('%s=%s' % (b['id'], b['access']) for b in blocked), 'retry access to the referenced source; do not quote from title or metadata only')
    if cluster.get('seed_only'):
        return _pending('not_in_materials', 'seed appears only in brief, old records or requests; no occurrence in readable materials', 'collect a source that uses the term')
    return _pending('not_in_materials', 'no readable evidence found', 'collect a source that uses the term')
