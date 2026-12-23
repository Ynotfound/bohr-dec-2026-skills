'''Deterministic classification, tagging, naming, dedup, version grouping and result planning.'''
from __future__ import annotations

import json
import re
from pathlib import Path

from lc_core import (
    TEXT_LIMIT, STOPWORDS, DEFAULT_RULES, CASE_LIST_KEYS, CASE_DIR_KEYS, LCError, read_json,
    dump_json, write_json, sha256_bytes, clean_text, collapse_ws, norm_title, norm_doi, find_doi,
    map_type, normalize_fields, parse_kv_block, parse_bibtex, parse_ris, parse_jats,
    parse_filename, decode_text_bytes, extract_pdf, extract_docx, slugify,
    first_author_surname, safe_filename, load_rules, collect_case, safe_relpath,
)

DATA_EXT = {'.csv', '.tsv', '.dat', '.nc', '.fits', '.h5', '.hdf5', '.parquet', '.xlsx', '.xls'}
CANON_KINDS = {'article', 'preprint', 'conference', 'thesis', 'supplement', 'dataset', 'erratum', 'revision', 'scanned', 'misc'}
SUPP_RE = re.compile('(?i)(supplement|supporting\\s+information|supplementary|appendix|附加材料|补充材料|补充信息|\\bSI\\b|table\\s+S\\d|fig(?:ure)?\\.?\\s*S\\d)')
ERRATUM_RE = re.compile('(?i)^\\s*(erratum|corrigendum|correction|retraction|勘误)')
THESIS_RE = re.compile("(?i)(?<![a-z])(thesis|dissertation|doctoral|ph[.]?d|master(?:'s|s)?[ ]+(?:thesis|dissertation))(?![a-z])|学位论文|博士|硕士")
CONF_RE = re.compile('(?i)(conference|proceedings|workshop|symposium|会议|neurips|\\bnips\\b|icml|cvpr|iccv|eccv|\\bacl\\b|emnlp|naacl|aaai|ijcai|iclr|\\bkdd\\b|siggraph|\\bchi\\b|icra|miccai|ismb|\\buai\\b|aistats)')
PREPRINT_VENUE_RE = re.compile('(?i)(arxiv|biorxiv|medrxiv|chemrxiv|ssrn|research\\s*square|preprints?\\.org|preprint)')
REVISION_RE = re.compile('(?i)(revis(?:ed|ion)|updated|v(?:ersion)?\\s*\\d+|修订|修改稿)')


def ext_of(rel):
    name = rel.rsplit('/', 1)[-1]
    if '.' in name and not name.startswith('.'):
        return '.' + name.rsplit('.', 1)[1].lower()
    return ''


def _add_cand(cands, priority, source, raw, loc=None):
    if not raw:
        return
    meta, _ = normalize_fields(raw, source)
    if not meta:
        return
    evidence = {}
    for k, v in (loc or {}).items():
        if k in meta:
            evidence[k] = source + ': ' + str(v)[:120]
    cands.append((priority, len(cands), source, meta, evidence))


def _merge_cands(cands):
    meta = {}
    sources = {}
    evidences = {}
    prio = {}
    for priority, seq, source, m, loc in sorted(cands, key=lambda c: (c[0], c[1])):
        for k, v in m.items():
            if priority >= prio.get(k, -1):
                meta[k] = v
                prio[k] = priority
                sources[k] = source
                evidences[k] = loc.get(k, source)
    return meta, sources, evidences


def build_item(item_id, entry):
    rel = entry['rel']
    name = rel.rsplit('/', 1)[-1]
    item = {
        'id': item_id, 'rel_path': rel, 'name': name, 'ext': ext_of(rel),
        'source_path': entry.get('source_path'), 'data': entry.get('data'), 'error': entry.get('error'),
        'sha256': None, 'size': 0, 'binary': False, 'garbled': False,
        'text_source': 'none', 'text_encoding': None, 'pdf': None,
        'metadata': {}, 'metadata_sources': {}, 'metadata_evidence': {},
        'notes': list(entry.get('notes') or []), 'warnings': [], '_body': '',
    }
    if item['error']:
        return item
    data = item['data']
    if data is None and item['source_path']:
        try:
            data = Path(item['source_path']).read_bytes()
        except OSError as exc:
            item['error'] = 'read_error: ' + type(exc).__name__
            return item
    if data is None:
        item['error'] = 'empty_entry'
        return item
    item['data'] = data
    item['sha256'] = sha256_bytes(data)
    item['size'] = len(data)
    if item['size'] == 0:
        item['warnings'].append('empty_file')
    cands = []
    raw, pev = parse_filename(rel)
    _add_cand(cands, 2, 'filename', raw, pev)
    extracted_text = ''
    ext = item['ext']
    if data.startswith(b'%PDF'):
        pdf = extract_pdf(data)
        item['pdf'] = {k: v for k, v in pdf.items() if k != 'text'}
        if pdf.get('encrypted'):
            item['warnings'].append('encrypted_pdf')
            item['text_source'] = 'pdf_encrypted'
        else:
            if pdf.get('meta'):
                _add_cand(cands, 5, 'pdf_meta', pdf['meta'], {k: 'info dict' for k in pdf['meta']})
            if pdf.get('text'):
                extracted_text = pdf['text']
                item['text_source'] = 'pdf_stream'
            if pdf.get('text_layer_missing'):
                item['warnings'].append('no_text_layer')
    elif ext == '.docx' or data[:2] == b'PK':
        docx_text = extract_docx(data)
        if docx_text is not None:
            extracted_text = docx_text
            item['text_source'] = 'docx'
        elif ext in DATA_EXT:
            item['binary'] = True
            item['warnings'].append('binary_dataset')
        else:
            item['binary'] = True
            item['warnings'].append('unreadable_binary')
    else:
        text, enc, garbled = decode_text_bytes(data)
        item['text_encoding'] = enc
        if enc == 'binary':
            item['binary'] = True
            if ext in DATA_EXT:
                item['warnings'].append('binary_dataset')
            else:
                item['warnings'].append('unreadable_binary')
        else:
            extracted_text = text[:TEXT_LIMIT]
            item['text_source'] = 'file'
            if garbled:
                item['garbled'] = True
                item['warnings'].append('garbled_text')
            elif enc not in ('utf-8', 'utf-8-sig'):
                item['warnings'].append('legacy_encoding:' + enc)
    body = extracted_text
    side = entry.get('sidecar_text')
    if isinstance(side, str) and side.strip():
        body = clean_text(side)[:TEXT_LIMIT]
        item['text_source'] = 'sidecar'
    item['_body'] = body[:8000]
    if body:
        d = find_doi(body[:20000])
        if d:
            _add_cand(cands, 4, 'text_scan', {'doi': d}, {'doi': 'doi token in body text'})
        for parser, label in ((parse_kv_block, 'text'), (parse_bibtex, 'bibtex'), (parse_ris, 'ris'), (parse_jats, 'jats')):
            raw, pev = parser(body)
            if raw:
                _add_cand(cands, 5, label, raw, pev)
    prov = entry.get('metadata') or {}
    if prov:
        _add_cand(cands, 7, 'provided', prov, {})
    meta, sources, evid = _merge_cands(cands)
    item['metadata'] = meta
    item['metadata_sources'] = sources
    item['metadata_evidence'] = evid
    return item


def detect_kind(item, meta):
    declared = meta.get('declared_type', '')
    if declared in CANON_KINDS:
        return declared, [{'signal': 'declared_type', 'value': declared, 'source': item['metadata_sources'].get('declared_type', '')}]
    name = item['name']
    title = meta.get('title', '')
    journal = meta.get('journal', '')
    notes = ' '.join(item['notes'])
    kws = ' '.join(meta.get('keywords', []))
    head = ' '.join([title, name, notes, kws])
    ext = item['ext']
    reasons = []
    if SUPP_RE.search(head):
        return 'supplement', [{'signal': 'supplement_marker', 'source': 'title/filename/keywords'}]
    if ERRATUM_RE.search(title) or ERRATUM_RE.search(name):
        return 'erratum', [{'signal': 'erratum_marker', 'source': 'title/filename'}]
    if meta.get('degree') or THESIS_RE.search(head) or THESIS_RE.search(journal):
        return 'thesis', [{'signal': 'thesis_marker', 'source': 'title/filename/degree'}]
    if ext in DATA_EXT:
        return 'dataset', [{'signal': 'data_extension', 'value': ext, 'source': 'filename'}]
    if re.search('(?i)(dataset|data availability|dryad|zenodo|figshare|\\bosf\\b)', head):
        return 'dataset', [{'signal': 'dataset_marker', 'source': 'title/notes'}]
    if CONF_RE.search(journal) or CONF_RE.search(name) or CONF_RE.search(title):
        return 'conference', [{'signal': 'conference_venue', 'value': journal or 'marker', 'source': 'journal/title/filename'}]
    arxiv_id = meta.get('arxiv_id', '')
    venue_preprint = bool(PREPRINT_VENUE_RE.search(journal)) if journal else False
    has_pub_venue = bool(journal) and not venue_preprint
    if arxiv_id and not has_pub_venue and not meta.get('volume') and not meta.get('pages'):
        return 'preprint', [{'signal': 'arxiv_id', 'value': arxiv_id, 'source': item['metadata_sources'].get('arxiv_id', '')}]
    if venue_preprint:
        return 'preprint', [{'signal': 'preprint_venue', 'value': journal, 'source': 'journal'}]
    if PREPRINT_VENUE_RE.search(name) and not has_pub_venue and not meta.get('doi'):
        return 'preprint', [{'signal': 'preprint_filename', 'source': 'filename'}]
    if has_pub_venue or meta.get('doi') or meta.get('volume') or meta.get('pages'):
        return 'article', [{'signal': 'published_metadata', 'source': 'journal/doi'}]
    if meta.get('title') and meta.get('authors') and meta.get('year') and item['text_source'] not in ('none', 'pdf_encrypted'):
        return 'article', [{'signal': 'title_authors_year', 'source': 'text metadata'}]
    pdf = item.get('pdf') or {}
    if item['ext'] == '.pdf' and (pdf.get('encrypted') or pdf.get('text_layer_missing')):
        return 'scanned', [{'signal': 'pdf_without_text_layer', 'source': 'pdf scan'}]
    if meta.get('authors') or meta.get('year') or meta.get('title'):
        return 'misc', [{'signal': 'weak_metadata_only', 'source': 'filename/text'}]
    return 'misc', [{'signal': 'no_kind_evidence', 'source': 'fallback'}]


def _is_cjk(ch):
    return chr(0x3400) <= ch <= chr(0x9fff)


def kw_matches(text, kw):
    if not text or not kw:
        return False
    k = kw.lower().strip()
    low = text.lower()
    if any(_is_cjk(ch) for ch in k):
        return k in low
    pat = '(?<![a-z0-9])' + re.escape(k) + '(?:s|es)?(?![a-z0-9])'
    return re.search(pat, low) is not None


def assign_topics(item, meta, rules):
    topics = rules.get('topics') or {}
    if not topics:
        return None, [], []
    fields = [
        ('title', collapse_ws(meta.get('title', '')), 3),
        ('keywords', ' ; '.join(meta.get('keywords', [])), 2),
        ('abstract', collapse_ws(meta.get('abstract', '')), 1),
    ]
    scores = {}
    matched = {}
    for topic, kws in sorted(topics.items()):
        score = 0
        hits = []
        for kw in kws:
            for fname, ftext, weight in fields:
                if kw_matches(ftext, kw):
                    score += weight
                    hits.append({'keyword': kw, 'field': fname, 'weight': weight})
        if score > 0:
            scores[topic] = score
            matched[topic] = hits
    if not scores:
        return rules.get('unknown_topic', 'general'), [], []
    prio = {t: i for i, t in enumerate(rules.get('topic_priority') or [])}
    ordered = sorted(scores, key=lambda t: (-scores[t], prio.get(t, 10 ** 6), t))
    evidence = [{'topic': t, 'score': scores[t], 'matched': matched[t][:6]} for t in ordered]
    return ordered[0], ordered, evidence


def norm_tag(tag, synonyms):
    t = collapse_ws(tag).lower().strip(' .,;:()[]{}')
    t = re.sub('[\\s_]+', ' ', t)
    t = synonyms.get(t, t)
    if not t or len(t) > 40:
        return ''
    if t in STOPWORDS:
        return ''
    if all(ch.isdigit() or ch in '-./ ' for ch in t):
        return ''
    if len(t) < 2 and not any(_is_cjk(ch) for ch in t):
        return ''
    return t


def build_tags(meta, kind, all_topics, rules):
    syn = rules.get('tag_synonyms') or {}
    max_tags = rules.get('max_tags', 8)
    tags = []

    def add(t):
        t = norm_tag(t, syn)
        if t and t not in tags:
            tags.append(t)
    add(kind)
    for t in all_topics:
        add(t)
    for kw in meta.get('keywords', []):
        add(kw)
    return sorted(tags[:max_tags])


AUX_ROLES = {'supplement', 'erratum', 'dataset'}


def item_tokens(item, rules):
    meta = item['metadata']
    notes = []
    authors = meta.get('authors') or []
    fa = first_author_surname(authors)
    if not fa:
        fa = 'anon'
        notes.append('missing_authors->anon')
    year = meta.get('year')
    y = str(year) if year else 'nd'
    if not year:
        notes.append('missing_year->nd')
    maxlen = rules.get('max_name_length', 80)
    title = meta.get('title', '')
    title_slug = slugify(title, max(20, maxlen - 12))
    if not title_slug:
        title_slug = 'untitled'
        notes.append('missing_title->untitled')
    words_n = rules.get('truncate_title_words', 5)
    title_words = title.split()
    short_src = ' '.join(title_words[:words_n])
    short_slug = slugify(short_src, max(20, maxlen - 12)) or title_slug
    if len(title_words) > words_n:
        notes.append('title_shortened_to_words:' + str(words_n))
    full_slug = slugify(title, 0)
    if full_slug and len(title_slug) < len(full_slug):
        notes.append('title_truncated')
    doi = meta.get('doi', '')
    arxiv = meta.get('arxiv_id', '')
    tokens = {
        'first_author': fa, 'author': fa, 'year': y,
        'title': title_slug, 'short_title': short_slug,
        'doi': safe_filename(doi.replace('/', '_'), 60) if doi else 'nodoi',
        'arxiv': safe_filename(arxiv.replace('/', '_'), 40) if arxiv else 'noarxiv',
        'journal': slugify(meta.get('journal', ''), 30) or 'nojournal',
        'kind': item['kind'],
        'topic': slugify(item.get('primary_topic') or rules.get('unknown_topic', 'general'), 30),
        'id': item['id'],
    }
    return tokens, notes


def render_template(template, tokens, notes):
    out = template
    keys = re.findall('[{]([A-Za-z_][A-Za-z0-9_]*)[}]', template)
    for key in keys:
        if key in tokens:
            out = out.replace('{' + key + '}', str(tokens[key]))
        else:
            notes.append('unknown_token:' + key)
            out = out.replace('{' + key + '}', key)
    return out


def target_base(item, rules):
    tokens, notes = item_tokens(item, rules)
    all_tokens = dict(tokens)
    all_tokens['year'] = tokens['year'] if tokens['year'] != 'nd' else 'unknown'
    dir_template = rules.get('dir_template', '{kind}/{year}')
    dir_raw = render_template(dir_template, all_tokens, notes)
    parts = []
    for seg in dir_raw.replace('\\', '/').split('/'):
        seg = seg.strip()
        if not seg or seg in ('.', '..'):
            continue
        clean = safe_filename(seg, 60)
        if clean and clean != 'untitled':
            parts.append(clean)
    name_template = rules.get('name_template', '{first_author}-{year}-{short_title}')
    stem = safe_filename(render_template(name_template, tokens, notes), rules.get('max_name_length', 80))
    ext = item['ext'] or ''
    if ext and stem.lower().endswith(ext.lower()):
        stem = stem[:-len(ext)].rstrip('- .') or 'untitled'
    return '/'.join(parts + [stem + ext]), notes


def resolve_collisions(active):
    used = {}
    for entry in sorted(active, key=lambda e: (e['base_path'].lower(), e['item']['id'])):
        path = entry['base_path']
        if path.lower() not in used:
            used[path.lower()] = entry['item']['id']
            entry['target'] = path
            continue
        d, _, fname = path.rpartition('/')
        stem, dot, ext = fname.rpartition('.')
        if not dot or not stem:
            stem, ext = fname, ''
        n = 2
        while True:
            cand_f = stem + '-' + str(n) + ('.' + ext if ext else '')
            cand = (d + '/' + cand_f) if d else cand_f
            if cand.lower() not in used:
                break
            n += 1
        used[cand.lower()] = entry['item']['id']
        entry['target'] = cand
        entry['name_notes'].append('collision_resolved:-' + str(n))
    return {e['item']['id']: e['target'] for e in active}


class _DSU:
    def __init__(self, ids):
        self.p = {i: i for i in ids}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if rb < ra:
                ra, rb = rb, ra
            self.p[rb] = ra


def _work_keys(item):
    meta = item['metadata']
    keys = []
    if meta.get('doi'):
        keys.append(('doi', meta['doi']))
    if meta.get('related_doi'):
        keys.append(('doi', meta['related_doi']))
    arxiv = meta.get('arxiv_id')
    if arxiv:
        keys.append(('arxiv', re.sub('v\\d+$', '', arxiv)))
    nt = norm_title(meta.get('title', ''))
    fa = first_author_surname(meta.get('authors') or [])
    if nt and fa:
        if meta.get('year'):
            keys.append(('titlekey', nt + '|' + fa + '|' + str(meta['year'])))
        if len(nt) >= 20:
            keys.append(('titleauth', nt + '|' + fa))
    sha = item.get('sha256')
    if sha and item.get('size', 0) > 0:
        keys.append(('sha', sha))
    return keys


def _key_label(k):
    if k[0] == 'sha':
        return 'sha256:' + k[1][:12]
    return k[0] + ':' + k[1]


def version_role(item):
    kind = item['kind']
    meta = item['metadata']
    if kind in ('supplement', 'erratum', 'dataset'):
        return kind
    if kind == 'preprint':
        return 'preprint'
    if kind == 'thesis':
        return 'thesis'
    if kind == 'conference':
        return 'conference'
    if kind in ('misc', 'scanned'):
        return 'other'
    dv = (meta.get('declared_version') or '').lower()
    if kind == 'revision' or any(tok in dv for tok in ('revis', '修订', 'corrected')) or REVISION_RE.search(item['name']):
        return 'revision'
    return 'published'


def _role_rank(role, keep_priority):
    base = {'published': 'article', 'conference': 'conference', 'thesis': 'thesis', 'revision': 'revision', 'preprint': 'preprint'}.get(role)
    if base is None:
        return 10 ** 6
    try:
        return keep_priority.index(base)
    except ValueError:
        return 10 ** 6


def _group_basis(members):
    counts = {}
    for it in members:
        for k in _work_keys(it):
            lab = _key_label(k)
            counts[lab] = counts.get(lab, 0) + 1
    shared = sorted(lab for lab, n in counts.items() if n >= 2)
    if shared:
        return shared[:8]
    return sorted(counts)[:6]


def _copy_penalty(name):
    low = (name or '').lower()
    if re.search('[(][0-9]+[)]', low) or 'copy' in low or '副本' in low or 'duplicate' in low:
        return 1
    return 0


def _resolve_component(members, rules):
    keep_priority = rules.get('keep_priority') or []
    primary = [it for it in members if it['version_role'] not in AUX_ROLES]
    aux = [it for it in members if it['version_role'] in AUX_ROLES]
    canon_id = None
    conflict_flag = False
    conflict_members = []
    if primary:
        best_rank = min(_role_rank(it['version_role'], keep_priority) for it in primary)
        top = [it for it in primary if _role_rank(it['version_role'], keep_priority) == best_rank]
        top_sorted = sorted(top, key=lambda x: (-(x['metadata'].get('year') or -1), x['id']))
        top_year = top_sorted[0]['metadata'].get('year')
        top_year_group = [it for it in top_sorted if it['metadata'].get('year') == top_year]
        if len({it['sha256'] for it in top_year_group}) > 1:
            conflict_flag = True
            conflict_members = [it['id'] for it in top_year_group]
        else:
            canon_id = min(top_year_group, key=lambda x: (_copy_penalty(x['name']), x['id']))['id']
    rep_of_sha = {}
    if canon_id:
        canon = next(it for it in members if it['id'] == canon_id)
        rep_of_sha[canon['sha256']] = canon['id']
    keep_set = set()
    if conflict_flag:
        keep_set = set(conflict_members)
        for it in sorted((x for x in primary if x['id'] in keep_set), key=lambda x: x['id']):
            rep_of_sha.setdefault(it['sha256'], it['id'])
    archived_primary = [it for it in primary if it['id'] != canon_id and it['id'] not in keep_set]
    for it in sorted(archived_primary, key=lambda x: (_role_rank(x['version_role'], keep_priority), x['id'])):
        rep_of_sha.setdefault(it['sha256'], it['id'])
    primary_rep_ids = set(rep_of_sha.values())
    aux_rep = {}
    for it in sorted(aux, key=lambda x: x['id']):
        aux_rep.setdefault(it['sha256'], it['id'])
    outcomes = {}
    for it in primary:
        if it['id'] == canon_id:
            outcomes[it['id']] = {'status': 'canonical', 'canonical': True, 'duplicate_of': None, 'archive_kind': None}
        elif it['id'] in keep_set:
            outcomes[it['id']] = {'status': 'conflict_retained', 'canonical': False, 'duplicate_of': None, 'archive_kind': None}
        else:
            rep = rep_of_sha.get(it['sha256'])
            if rep != it['id']:
                outcomes[it['id']] = {'status': 'duplicate', 'canonical': False, 'duplicate_of': rep, 'archive_kind': 'duplicates'}
            else:
                outcomes[it['id']] = {'status': 'archived_version', 'canonical': False, 'duplicate_of': None, 'archive_kind': 'versions'}
    for it in aux:
        rep = aux_rep.get(it['sha256'])
        if rep != it['id']:
            outcomes[it['id']] = {'status': 'duplicate', 'canonical': False, 'duplicate_of': rep, 'archive_kind': 'duplicates'}
        else:
            outcomes[it['id']] = {'status': 'related_material', 'canonical': False, 'duplicate_of': None, 'archive_kind': None}
    related_main = canon_id or (conflict_members[0] if conflict_members else (primary[0]['id'] if primary else None))
    for it in members:
        oc = outcomes[it['id']]
        oc['related_to'] = related_main if (it['version_role'] in AUX_ROLES and oc['status'] == 'related_material') else None
        if oc['status'] in ('archived_version',) and related_main:
            oc['related_to'] = related_main
        it.update(oc)
    group = {
        'work_key': (_group_basis(members)[0] if _group_basis(members) else 'group:' + members[0]['id']),
        'basis': _group_basis(members),
        'canonical_id': canon_id,
        'conflict': conflict_flag,
        'members': [{'id': it['id'], 'original_path': it['rel_path'], 'version_role': it['version_role'], 'status': outcomes[it['id']]['status'], 'canonical': outcomes[it['id']]['canonical'], 'duplicate_of': outcomes[it['id']]['duplicate_of'], 'related_to': outcomes[it['id']]['related_to'], 'year': it['metadata'].get('year'), 'sha256': it['sha256']} for it in sorted(members, key=lambda x: x['id'])],
        'kept': sorted(it['id'] for it in members if outcomes[it['id']]['status'] in ('canonical', 'conflict_retained', 'related_material')),
        'archived': sorted(it['id'] for it in members if outcomes[it['id']]['status'] in ('duplicate', 'archived_version')),
    }
    conflicts = []
    if conflict_flag:
        conflicts.append({'work_key': group['work_key'], 'kind': 'version_conflict', 'reason': 'multiple distinct contents share top version priority and year', 'members': conflict_members, 'resolution': 'both_retained_requires_review'})
    return {'group': group, 'conflicts': conflicts}


def resolve_versions(items, rules):
    readable = [it for it in items if not it['error'] and it['sha256']]
    dsu = _DSU([it['id'] for it in readable])
    keymap = {}
    alias = {}

    def addkey(key, id_):
        if key in keymap:
            dsu.union(keymap[key], id_)
        else:
            keymap[key] = id_
    for it in readable:
        it['version_role'] = version_role(it)
        for k in _work_keys(it):
            addkey(k, it['id'])
        for a in (it['id'], it['rel_path'], it['name'], it['name'].rsplit('.', 1)[0]):
            alias.setdefault(str(a).lower(), it['id'])
    for it in readable:
        for field in ('duplicate_of', 'version_of'):
            ref = it['metadata'].get(field)
            if isinstance(ref, str) and ref.strip():
                low = ref.strip().lower().replace('\\', '/')
                tgt = alias.get(low) or alias.get(low.rsplit('/', 1)[-1]) or alias.get(low.rsplit('.', 1)[0])
                if tgt:
                    dsu.union(it['id'], tgt)
    comps = {}
    for it in readable:
        comps.setdefault(dsu.find(it['id']), []).append(it)
    groups = []
    conflicts = []
    for root in sorted(comps):
        members = sorted(comps[root], key=lambda x: x['id'])
        if len(members) == 1:
            it = members[0]
            it.update({'status': 'canonical', 'canonical': True, 'duplicate_of': None, 'related_to': None, 'archive_kind': None})
            continue
        res = _resolve_component(members, rules)
        groups.append(res['group'])
        conflicts.extend(res['conflicts'])
    return groups, conflicts


REVIEW_WARNINGS = {'encrypted_pdf', 'no_text_layer', 'garbled_text', 'empty_file', 'binary_dataset'}
CONTRACT_ALIASES = {
    'items': 'library', 'files': 'library', 'file_list': 'library', 'files_result': 'library', 'records': 'library',
    'library_items': 'library', 'versions': 'versions', 'version_relations': 'versions', 'version_groups': 'versions',
    'operations': 'operations', 'operation_log': 'operations', 'logs': 'operations', 'changes': 'operations',
    'change_log': 'operations', 'path_changes': 'path_changes', 'renames': 'path_changes', 'tags': 'tags',
    'tag_index': 'tags', 'tag_map': 'tags', 'skipped': 'skipped', 'failures': 'failures', 'errors': 'failures',
    'conflicts': 'conflicts', 'uncertainty': 'uncertainty', 'uncertainties': 'uncertainty', 'status': 'status',
    'case_id': 'case_id', 'summary': 'summary', 'directories': 'directories', 'sources': 'sources',
    'evidence': 'sources', 'recovery': 'recovery', 'rollback': 'recovery', 'metadata': 'metadata',
    'manifest': 'manifest', 'output_contract': 'output_contract', 'query_results': 'query_results',
    'queries': 'query_results', 'questions': 'query_results', 'searches': 'query_results',
    'search_results': 'query_results', 'answers': 'query_results',
}


def contract_keys(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get('fields'), dict):
            return [str(k) for k in contract['fields'].keys()]
        if isinstance(contract.get('fields'), list):
            return [str(k) for k in contract['fields']]
        if isinstance(contract.get('required'), list):
            return [str(k) for k in contract['required']]
        if isinstance(contract.get('properties'), dict):
            return [str(k) for k in contract['properties'].keys()]
        return [str(k) for k in contract.keys() if not str(k).startswith('$')]
    if isinstance(contract, list):
        out = []
        for x in contract:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict):
                name = x.get('name') or x.get('field') or x.get('key')
                if name:
                    out.append(str(name))
        return out
    return []


def adapt_contract(result, contract):
    keys = contract_keys(contract)
    added = []
    missing = []
    for k in keys:
        if k in result:
            continue
        target = CONTRACT_ALIASES.get(k)
        if target and target in result:
            result[k] = result[target]
            added.append(k)
        else:
            result[k] = None
            missing.append(k)
    if added:
        result['contract_aliases'] = sorted(set(result.get('contract_aliases', []) + added))
    if missing:
        result['contract_notes'] = {
            'unmapped_contract_fields': sorted(missing),
            'note': 'filled with null; inspect the task rules and fill from evidence without dropping existing keys',
        }
    return result


def _item_uncertainty(pub):
    meta = pub['metadata']
    u = [w for w in pub['warnings'] if not w.startswith('legacy_encoding:')]
    kind = pub['kind'] or ''
    fields = ('title', 'authors', 'year') if kind in ('article', 'preprint', 'conference', 'thesis', 'misc') else ('title',)
    for f in fields:
        if not meta.get(f):
            u.append('missing:' + f)
    srcs = pub['metadata_sources']
    present = [s for f, s in srcs.items() if f in ('title', 'authors', 'year', 'journal', 'doi')]
    if present and all(s == 'filename' for s in present):
        u.append('metadata_filename_only')
    if pub['status'] == 'conflict_retained':
        u.append('version_conflict_both_retained')
    return sorted(set(u))


def _unique_archive(path, used):
    if path.lower() not in used:
        used.add(path.lower())
        return path
    d, _, fname = path.rpartition('/')
    stem, dot, ext = fname.rpartition('.')
    if not dot or not stem:
        stem, ext = fname, ''
    n = 2
    while True:
        cand_f = stem + '-' + str(n) + ('.' + ext if ext else '')
        cand = (d + '/' + cand_f) if d else cand_f
        if cand.lower() not in used:
            used.add(cand.lower())
            return cand
        n += 1


QUERY_STOP = {'the', 'and', 'for', 'with', 'from', 'what', 'which', 'about', 'find', 'show', 'list', 'are', 'was', 'were', 'does', 'did', 'how', 'who', 'that', 'this', 'into'}


def run_queries(case, public_items, tag_index):
    queries = None
    for key in ('queries', 'questions', 'searches'):
        if isinstance(case.get(key), list):
            queries = case[key]
            break
    if not queries:
        return []
    results = []
    for idx, q in enumerate(queries, 1):
        qid = 'Q%03d' % idx
        if isinstance(q, str):
            text = q
        elif isinstance(q, dict):
            qid = str(q.get('id') or qid)
            text = ''
            for tk in ('query', 'question', 'text', 'q', 'prompt'):
                if isinstance(q.get(tk), str):
                    text = q[tk]
                    break
        else:
            text = str(q)
        low = collapse_ws(text).lower()
        tokens = [t for t in re.findall('[0-9a-z_]+', low) if len(t) >= 2 and t not in QUERY_STOP]
        if not tokens and low:
            tokens = [low]
        matches = []
        for p in public_items:
            if p['status'] == 'skipped':
                continue
            meta = p['metadata']
            hay = ' '.join([p['original_path'], str(p.get('final_path') or ''), str(meta.get('title') or ''), ' '.join(meta.get('authors') or []), str(meta.get('journal') or ''), str(meta.get('doi') or ''), ' '.join(meta.get('keywords') or []), ' '.join(p['tags']), str(p.get('primary_topic') or ''), str(p.get('kind') or '')]).lower()
            score = sum(1 for t in tokens if t in hay)
            if score:
                matches.append({'id': p['id'], 'score': score, 'path': p.get('final_path'), 'status': p['status'], 'title': meta.get('title')})
        matches.sort(key=lambda x: (-x['score'], x['id']))
        results.append({'query_id': qid, 'query': text, 'total_matches': len(matches), 'matches': matches[:10], 'evidence': 'matched over filename, title, authors, journal, doi, keywords, tags, topic and kind of organized library items'})
    return results


def plan_case(case_path, rules_path=None, sidecar_dir=None, rules_override=None):
    prep = collect_case(case_path, sidecar_dir=sidecar_dir)
    if rules_override is not None:
        rules = dict(rules_override)
        for k, v in DEFAULT_RULES.items():
            rules.setdefault(k, v)
        rules['topics'] = dict(rules.get('topics') or {})
        rules['tag_synonyms'] = dict(rules.get('tag_synonyms') or {})
    else:
        rules = load_rules(prep['case'], prep['base_dir'], rules_path)
    items = []
    for idx, entry in enumerate(prep['entries'], 1):
        items.append(build_item('F%03d' % idx, entry))
    for it in items:
        if not it['error'] and 'unreadable_binary' in it['warnings']:
            it['error'] = 'unreadable_binary'
        if not it['error']:
            kind, kind_ev = detect_kind(it, it['metadata'])
            it['kind'] = kind
            it['kind_evidence'] = kind_ev
            primary, ordered, topic_ev = assign_topics(it, it['metadata'], rules)
            it['primary_topic'] = primary
            it['topics'] = ordered
            it['topic_evidence'] = topic_ev
            it['tags'] = build_tags(it['metadata'], kind, ordered, rules)
    groups, conflicts = resolve_versions(items, rules)
    active_entries = []
    for it in items:
        if it['error'] or it.get('status') is None:
            continue
        if it['status'] in ('canonical', 'conflict_retained', 'related_material', 'kept'):
            base, notes = target_base(it, rules)
            it['name_notes'] = notes
            active_entries.append({'item': it, 'base_path': base, 'name_notes': it['name_notes']})
    targets = resolve_collisions(active_entries)
    used_archive = set()
    for it in sorted(items, key=lambda x: x['id']):
        st = it.get('status')
        if it['error'] or st is None:
            it['status'] = 'skipped'
            it['skip_reason'] = it['error'] or 'unknown'
            it['organized_path'] = None
            it['archive_path'] = None
        elif st in ('canonical', 'conflict_retained', 'related_material', 'kept'):
            it['organized_path'] = targets[it['id']]
            it['archive_path'] = None
        elif st == 'duplicate':
            it['organized_path'] = None
            it['archive_path'] = _unique_archive('_archive/duplicates/' + it['rel_path'], used_archive)
        elif st == 'archived_version':
            it['organized_path'] = None
            it['archive_path'] = _unique_archive('_archive/versions/' + it['rel_path'], used_archive)
    operations = []
    path_changes = []
    manifest = []
    public_items = []
    dirs = set()
    failures = []
    skipped_list = []
    seq = 0
    for it in sorted(items, key=lambda x: x['id']):
        st = it['status']
        seq += 1
        if st == 'skipped':
            reason = it.get('skip_reason') or 'unknown'
            operations.append({'seq': seq, 'id': it['id'], 'action': 'skip', 'source': it['rel_path'], 'target': None, 'sha256_before': it.get('sha256'), 'sha256_after': None, 'reversible': True, 'detail': reason})
            skipped_list.append({'id': it['id'], 'original_path': it['rel_path'], 'reason': reason, 'bytes': it.get('size', 0)})
            stage = 'read' if reason in ('missing_file', 'permission_denied', 'read_error', 'symlink_not_followed', 'unsafe_or_empty_path', 'empty_entry') else 'extract'
            failures.append({'id': it['id'], 'original_path': it['rel_path'], 'stage': stage, 'reason': reason})
            final_path = None
            change = 'skip'
        else:
            final_path = it['organized_path'] or it['archive_path']
            action = 'place' if it['organized_path'] else 'archive'
            operations.append({'seq': seq, 'id': it['id'], 'action': action, 'source': it['rel_path'], 'target': final_path, 'sha256_before': it['sha256'], 'sha256_after': it['sha256'], 'reversible': True, 'detail': st})
            d = final_path.rpartition('/')[0]
            if d:
                dirs.add(d)
            manifest.append({'id': it['id'], 'input_path': it['rel_path'], 'output_path': final_path, 'sha256': it['sha256'], 'size': it['size'], 'action': action})
            if final_path == it['rel_path']:
                change = 'unchanged'
            else:
                orig_d, _, orig_n = it['rel_path'].rpartition('/')
                new_d, _, new_n = final_path.rpartition('/')
                if action == 'archive':
                    change = 'archive'
                elif orig_d == new_d and orig_n != new_n:
                    change = 'rename'
                elif orig_n == new_n and orig_d != new_d:
                    change = 'move'
                else:
                    change = 'rename_and_move'
            path_changes.append({'id': it['id'], 'before': it['rel_path'], 'after': final_path, 'change': change})
        pub = {
            'id': it['id'], 'original_path': it['rel_path'], 'organized_path': it.get('organized_path'),
            'archive_path': it.get('archive_path'), 'final_path': final_path,
            'directory': (final_path.rpartition('/')[0] if final_path else None) or None,
            'filename': final_path.rpartition('/')[2] if final_path else None,
            'action': ('skip' if st == 'skipped' else ('place' if it.get('organized_path') else 'archive')),
            'status': st, 'canonical': bool(it.get('canonical', False)),
            'version_role': it.get('version_role'), 'duplicate_of': it.get('duplicate_of'),
            'related_to': it.get('related_to'), 'kind': it.get('kind'),
            'primary_topic': it.get('primary_topic'), 'topics': it.get('topics') or [],
            'tags': it.get('tags') or [], 'metadata': it.get('metadata') or {},
            'metadata_sources': it.get('metadata_sources') or {},
            'metadata_evidence': it.get('metadata_evidence') or {},
            'kind_evidence': it.get('kind_evidence') or [],
            'topic_evidence': it.get('topic_evidence') or [],
            'name_notes': it.get('name_notes') or [], 'entry_notes': it.get('notes') or [],
            'warnings': it.get('warnings') or [],
            'sha256': it.get('sha256'), 'size': it.get('size', 0),
            'text_source': it.get('text_source'), 'skip_reason': it.get('skip_reason'),
        }
        if st == 'skipped':
            pub['uncertainty'] = ['skipped:' + (it.get('skip_reason') or 'unknown')]
            pub['needs_review'] = False
        else:
            pub['uncertainty'] = _item_uncertainty(pub)
            pub['needs_review'] = any(w in REVIEW_WARNINGS for w in pub['warnings'])
        public_items.append(pub)
    tag_index = {}
    for pub in public_items:
        for t in pub['tags']:
            tag_index.setdefault(t, []).append(pub['id'])
    tag_index = {k: sorted(v) for k, v in sorted(tag_index.items())}
    counts = {
        'input_files': len(public_items),
        'placed': sum(1 for p in public_items if p['action'] == 'place'),
        'archived': sum(1 for p in public_items if p['action'] == 'archive'),
        'skipped': len(skipped_list),
        'canonical': sum(1 for p in public_items if p['canonical']),
        'related_material': sum(1 for p in public_items if p['status'] == 'related_material'),
        'duplicates': sum(1 for p in public_items if p['status'] == 'duplicate'),
        'versions_archived': sum(1 for p in public_items if p['status'] == 'archived_version'),
        'conflict_retained': sum(1 for p in public_items if p['status'] == 'conflict_retained'),
        'needs_review': sum(1 for p in public_items if p.get('needs_review')),
        'groups': len(groups), 'conflicts': len(conflicts),
        'tags': len(tag_index), 'directories': len(dirs),
    }
    reasons = []
    if counts['skipped']:
        reasons.append(str(counts['skipped']) + ' skipped item(s)')
    if counts['conflicts']:
        reasons.append(str(counts['conflicts']) + ' version conflict(s) require review')
    if counts['needs_review']:
        reasons.append(str(counts['needs_review']) + ' item(s) need manual review')
    if counts['placed'] + counts['archived'] == 0:
        status = 'failed'
        reasons.append('no file could be organized')
    elif reasons:
        status = 'partial'
    else:
        status = 'ok'
    metadata_list = [{'id': p['id'], 'original_path': p['original_path'], 'metadata': p['metadata'], 'sources': p['metadata_sources']} for p in public_items if p['metadata']]
    sources = [{'id': p['id'], 'original_path': p['original_path'], 'sha256': p['sha256'], 'size': p['size'], 'text_source': p['text_source'], 'metadata_evidence': p['metadata_evidence']} for p in public_items]
    uncertainty = []
    for p in public_items:
        for u in p['uncertainty']:
            uncertainty.append({'id': p['id'], 'issue': u})
    case = prep['case']
    result = {
        'case_id': prep['case_id'],
        'skill': {'name': 'library-classify', 'version': '1.0.0'},
        'status': status,
        'status_reasons': reasons,
        'summary': counts,
        'input': {
            'file_count': len(prep['entries']), 'discovery_mode': prep['how'],
            'rules': {'dir_template': rules.get('dir_template'), 'name_template': rules.get('name_template'), 'topics': sorted((rules.get('topics') or {}).keys()), 'max_tags': rules.get('max_tags')},
        },
        'output_contract': case.get('output_contract'),
        'library': public_items,
        'manifest': manifest,
        'metadata': metadata_list,
        'directories': sorted(dirs),
        'versions': groups,
        'tags': tag_index,
        'operations': operations,
        'path_changes': path_changes,
        'sources': sources,
        'skipped': skipped_list,
        'failures': failures,
        'conflicts': conflicts,
        'uncertainty': uncertainty,
        'recovery': {
            'strategy': 'copy_based_inputs_untouched', 'managed_library': 'library',
            'operation_log': 'operations.jsonl', 'rollback_manifest': 'rollback.json',
            'undo_command': 'python3 -B scripts/library_classify.py rollback <outdir>',
            'notes': ['Input files are never modified or deleted; duplicates and older versions are copied under library/_archive for audit and recovery.'],
        },
        'notes': prep['notes'],
        'limits': [
            'Classification, tags and names use only metadata and text extracted from the supplied materials; missing fields stay null and are flagged.',
            'PDF text extraction is a conservative built-in parser; encrypted or image-only PDFs are flagged for manual review instead of guessing.',
            'Version grouping links records by DOI, related DOI, arXiv id, normalized title plus first author, or identical bytes; ambiguous same-year conflicts retain every member for review.',
        ],
    }
    query_results = run_queries(case, public_items, tag_index)
    if query_results:
        result['query_results'] = query_results
    consumed = set(CASE_LIST_KEYS + CASE_DIR_KEYS + ('case_id', 'id', 'rules', 'sidecars', 'output_contract', 'task', 'aliases', 'metadata', 'metadata_overrides', 'version_notes', 'administrative_notes', 'admin_notes', 'queries', 'questions', 'searches'))
    extras = {k: v for k, v in case.items() if k not in consumed}
    if extras:
        result['case_context'] = extras
    for k in ('aliases', 'version_notes', 'administrative_notes'):
        if k in case:
            result[k] = case[k]
    result = adapt_contract(result, case.get('output_contract'))
    return {'prep': prep, 'rules': rules, 'items': items, 'groups': groups, 'result': result}


def naive_baseline(entries):
    out = []
    used = set()
    for i, e in enumerate(entries, 1):
        rel = e['rel']
        name = rel.rsplit('/', 1)[-1]
        stem = name.rsplit('.', 1)[0] if '.' in name else name
        ext = ext_of(rel)
        low = name.lower()
        if e.get('error'):
            kind = 'skipped'
        elif ext in DATA_EXT:
            kind = 'dataset'
        elif 'supp' in low:
            kind = 'supplement'
        elif 'preprint' in low or 'arxiv' in low:
            kind = 'preprint'
        elif 'thesis' in low or 'dissertation' in low:
            kind = 'thesis'
        elif 'conference' in low or 'proceedings' in low or 'neurips' in low:
            kind = 'conference'
        else:
            kind = 'article'
        naive_rel = kind + '/' + slugify(stem, 80) + ext
        lost = naive_rel.lower() in used
        used.add(naive_rel.lower())
        out.append({'id': 'F%03d' % i, 'original_path': rel, 'naive_kind': kind, 'naive_path': naive_rel, 'naive_lost_by_overwrite': lost})
    return out


def _gold_meta_equal(field, expected, actual):
    if actual is None:
        return False
    if field == 'title':
        return norm_title(str(expected)) == norm_title(str(actual))
    if field == 'year':
        return str(expected) == str(actual)
    if field == 'doi':
        return norm_doi(str(expected)) == norm_doi(str(actual))
    return collapse_ws(str(expected)).lower() == collapse_ws(str(actual)).lower()


def evaluate_gold(prep, plan, gold):
    result = plan['result']
    ours = {p['original_path']: p for p in result['library']}
    naive = {b['original_path']: b for b in naive_baseline(prep['entries'])}
    side_names = ('ours', 'baseline')
    stats = {'gold_files': len(gold), 'ours': {}, 'baseline': {}}
    for side in side_names:
        stats[side] = {
            'kind_correct': 0, 'kind_total': 0, 'topic_correct': 0, 'topic_total': 0,
            'status_correct': 0, 'status_total': 0, 'meta_correct': 0, 'meta_total': 0,
            'collisions_lost': 0, 'files_lost': 0,
        }
    for rel, g in sorted(gold.items()):
        p = ours.get(rel)
        b = naive.get(rel)
        if g.get('kind'):
            stats['ours']['kind_total'] += 1
            stats['baseline']['kind_total'] += 1
            if p and p.get('kind') == g['kind']:
                stats['ours']['kind_correct'] += 1
            if b and b['naive_kind'] == g['kind']:
                stats['baseline']['kind_correct'] += 1
        if g.get('topic'):
            stats['ours']['topic_total'] += 1
            stats['baseline']['topic_total'] += 1
            if p and p.get('primary_topic') == g['topic']:
                stats['ours']['topic_correct'] += 1
        if 'canonical' in g or 'archived' in g:
            stats['ours']['status_total'] += 1
            stats['baseline']['status_total'] += 1
            want_c = g.get('canonical')
            want_a = bool(g.get('archived'))
            if p and (want_c is None or p.get('canonical') == want_c) and (('archived' not in g) or (p.get('archive_path') is not None) == want_a):
                stats['ours']['status_correct'] += 1
            if b and (want_c is None or True is want_c) and not want_a:
                stats['baseline']['status_correct'] += 1
        for field, expected in sorted((g.get('metadata') or {}).items()):
            stats['ours']['meta_total'] += 1
            stats['baseline']['meta_total'] += 1
            if p and _gold_meta_equal(field, expected, (p.get('metadata') or {}).get(field)):
                stats['ours']['meta_correct'] += 1
        if b and b['naive_lost_by_overwrite']:
            stats['baseline']['collisions_lost'] += 1
            stats['baseline']['files_lost'] += 1
        if p is None or (p.get('status') == 'skipped'):
            stats['ours']['files_lost'] += 1
    ours_outputs = [p.get('final_path') for p in result['library'] if p.get('final_path')]
    stats['ours']['collisions_lost'] = len(ours_outputs) - len({x.lower() for x in ours_outputs})
    return stats


def verify_output(case_path, outdir, rules_path=None, sidecar_dir=None):
    out = Path(outdir)
    errors = []
    checks = []

    def check(name, cond, detail='', fail_detail=None):
        if not cond and fail_detail is not None:
            detail = fail_detail
        checks.append({'name': name, 'ok': bool(cond), 'detail': detail})
        if not cond:
            errors.append(name + (': ' + detail if detail else ''))
        return bool(cond)

    def report():
        summary = {'checks': len(checks), 'failed_checks': len(errors)}
        return {'ok': not errors, 'checks': checks, 'errors': errors, 'summary': summary}

    if not out.is_dir():
        return {'ok': False, 'checks': [], 'errors': ['output directory not found'], 'summary': {}}
    result_p = out / 'result.json'
    manifest_p = out / 'manifest.json'
    ops_p = out / 'operations.jsonl'
    snap_p = out / 'rules.snapshot.json'
    missing = [p.name for p in (result_p, manifest_p, ops_p) if not p.is_file()]
    if not check('required_output_files', not missing, ', '.join(missing)):
        return report()
    try:
        stored = read_json(result_p)
    except LCError as exc:
        check('result_json_parse', False, str(exc))
        return report()
    if not isinstance(stored, dict):
        check('result_json_object', False, 'result.json must be an object')
        return report()
    rules_override = None
    if snap_p.is_file():
        try:
            rules_override = read_json(snap_p)
        except LCError:
            rules_override = None
    try:
        plan = plan_case(case_path, rules_path=rules_path, sidecar_dir=sidecar_dir, rules_override=rules_override)
    except LCError as exc:
        check('recompute_from_case', False, str(exc))
        return report()
    fresh = plan['result']
    check('case_id_matches', stored.get('case_id') == fresh['case_id'], 'stored=' + str(stored.get('case_id')) + ' expected=' + str(fresh['case_id']))
    required = ['case_id', 'status', 'library', 'manifest', 'operations', 'versions', 'tags', 'skipped', 'failures', 'conflicts', 'uncertainty', 'sources', 'recovery']
    missing_keys = [k for k in required if k not in stored]
    check('required_sections', not missing_keys, ', '.join(missing_keys))
    ck = contract_keys(fresh.get('output_contract'))
    missing_contract = [k for k in ck if k not in stored]
    check('output_contract_fields_present', not missing_contract, ', '.join(missing_contract))
    check('manifest_matches_plan', stored.get('manifest') == fresh['manifest'], '', 'stored manifest differs from recomputation')
    key_proj = ('id', 'original_path', 'organized_path', 'archive_path', 'status', 'canonical', 'kind', 'primary_topic', 'tags', 'duplicate_of', 'related_to', 'sha256')

    def project_lib(lst):
        d = {}
        for p in lst or []:
            if isinstance(p, dict):
                d[p.get('id')] = tuple(json.dumps(p.get(k), ensure_ascii=False, sort_keys=True) for k in key_proj)
        return d
    check('library_matches_plan', isinstance(stored.get('library'), list) and project_lib(stored.get('library')) == project_lib(fresh['library']), '', 'library fields differ from recomputation')
    try:
        file_ops = [json.loads(ln) for ln in ops_p.read_text('utf8').splitlines() if ln.strip()]
    except Exception as exc:
        file_ops = None

    def project_ops(ops):
        return [tuple(json.dumps(o.get(k), ensure_ascii=False, sort_keys=True) for k in ('seq', 'id', 'action', 'source', 'target', 'sha256_before', 'sha256_after', 'reversible')) for o in (ops or []) if isinstance(o, dict)]
    check('operations_jsonl_matches_result', file_ops is not None and project_ops(file_ops) == project_ops(fresh['operations']) and project_ops(stored.get('operations')) == project_ops(fresh['operations']), '', 'operations log differs from recomputation')
    check('all_operations_reversible', all(op.get('reversible') is True for op in (stored.get('operations') or []) if isinstance(op, dict)), '')
    op_ids = {op.get('id') for op in (stored.get('operations') or []) if isinstance(op, dict)}
    check('every_input_covered', len(op_ids) == fresh['summary']['input_files'], str(len(op_ids)) + ' of ' + str(fresh['summary']['input_files']))
    expected = {}
    safe_ok = True
    for m in fresh['manifest']:
        rel = m['output_path']
        if safe_relpath(rel) is None:
            safe_ok = False
            continue
        expected[rel] = (m['sha256'], m['size'])
    check('manifest_paths_safe', safe_ok, '', 'unsafe output path detected')
    lib = out / 'library'
    actual = {}
    if lib.is_dir():
        for p in sorted(lib.rglob('*')):
            if p.is_file():
                actual[p.relative_to(lib).as_posix()] = p
    missing_files = sorted(set(expected) - set(actual))
    extra_files = sorted(set(actual) - set(expected))
    check('library_files_complete', not missing_files, ', '.join(missing_files[:5]))
    check('library_no_extra_files', not extra_files, ', '.join(extra_files[:5]))
    bad_hash = []
    for rel, (sha, size) in sorted(expected.items()):
        p = actual.get(rel)
        if p is None:
            continue
        try:
            data = p.read_bytes()
        except OSError:
            bad_hash.append(rel + ' (unreadable)')
            continue
        if sha256_bytes(data) != sha or len(data) != size:
            bad_hash.append(rel)
    check('library_hashes_match', not bad_hash, ', '.join(bad_hash[:5]))
    rb_p = out / 'rollback.json'
    if check('rollback_manifest_present', rb_p.is_file(), ''):
        try:
            rb = read_json(rb_p)
            check('rollback_manifest_matches', isinstance(rb, list) and len(rb) == len(fresh['manifest']) and [(x.get('path'), x.get('sha256')) for x in rb if isinstance(x, dict)] == [(m['output_path'], m['sha256']) for m in fresh['manifest']], '', 'rollback list differs')
        except LCError as exc:
            check('rollback_manifest_parse', False, str(exc))
    rep = report()
    rep['summary'].update({'library_files': len(actual), 'expected_files': len(expected), 'operations': len(fresh['operations'])})
    return rep
