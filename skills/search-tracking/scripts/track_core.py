'''Record normalization: identifiers, dates, authors, status and version labels.'''
from __future__ import annotations

import re
from datetime import timedelta

from track_io import (
    alnum_len, as_list, find_doi, first_str, fold_text, norm_author_family, norm_doi,
    norm_pmcid, norm_pmid, norm_source, parse_authors, parse_temporal, split_arxiv,
    short_hash, strip_markup, title_key,
)

PREPRINT_SOURCES = {'arxiv', 'biorxiv', 'medrxiv', 'chemrxiv', 'ssrn'}
CONTAINERS = ('message', 'metadata', 'meta', '_source', 'biblio', 'item', 'record', 'work', 'journalInfo')

POSTED_KEYS = ('posted', 'posted_date', 'posted-date', 'submitted', 'submission_date', 'preprint_date',
               'first_posted', 'received', 'date_received')
PUBLISHED_KEYS = ('published', 'published_date', 'publication_date', 'pub_date', 'issued',
                  'published-print', 'published-online', 'print_date', 'online_date',
                  'firstPublicationDate', 'first_publication_date', 'publicationDate',
                  'electronicPublicationDate', 'ePublicationDate', 'epubDate', 'epub_date',
                  'dateOfPublication', 'pubYear', 'pubyear', 'firstPostingDate', 'year')
YEAR_KEYS = {'year', 'pubYear', 'pubyear'}
UPDATED_KEYS = ('updated', 'updated_date', 'modified', 'revision_date', 'last_updated', 'last_modified', 'revised',
                'dateOfRevision', 'lastUpdateDate', 'last_update_date')
INDEXED_KEYS = ('imported_at', 'import_time', 'ingested_at', 'added_at', 'first_seen', 'first_seen_at',
                'firstIndexDate', 'first_index_date', 'firstIndexedDate', 'first_indexed_date',
                'dateOfCreation', 'created', 'deposited', 'indexed', 'indexed_date', 'first_indexed',
                'indexedDate', 'entryDate', 'retrieved_at', 'fetched_at', 'date', 'timestamp')
RECORD_HINT_KEYS = {'title', 'doi', 'arxiv', 'arxiv_id', 'eprint', 'pmid', 'pmcid', 'id', 'identifier', 'identifiers', 'ids'}
WRAPPER_KEYS = ('records', 'papers', 'items', 'entries', 'results', 'works', 'documents', 'candidates', 'articles', 'publications', 'hits', 'corpus', 'imported', 'fetched')
PAYLOAD_KEYS = {'sources', 'sourceresponses', 'responses', 'response', 'payloads', 'sourcepayloads', 'sourcedata',
                'rawresponses', 'fetched', 'sourcesnapshots', 'snapshotdata', 'rawdata', 'sourcerecords', 'payload', 'batch'}


def _keys_lower(d):
    return {re.sub(r'[^a-z0-9]', '', str(k).lower()) for k in d}


def looks_like_record(d):
    if not isinstance(d, dict):
        return False
    keys = _keys_lower(d)
    strong = {'title', 'doi', 'arxiv', 'arxivid', 'eprint', 'pmid', 'pmcid', 'identifier', 'identifiers', 'ids'}
    return bool(keys & strong)


def _is_payload_key(key):
    kl = re.sub(r'[^a-z0-9]', '', str(key).lower())
    return kl in PAYLOAD_KEYS or kl in ('sources', 'source', 'payloads', 'payload')


def _source_from_key(key):
    label = re.sub(r'[^a-z0-9]', '', str(key).lower())
    if not label or label in {'data', 'list', 'items', 'records', 'value', 'values', 'payload', 'sources',
                              'source', 'responses', 'response', 'payloads', 'snapshots', 'batch',
                              'sourceresponses', 'sourcepayloads', 'sourcedata', 'rawresponses', 'fetched',
                              'sourcesnapshots', 'snapshotdata', 'results', 'rawdata', 'sourcerecords'}:
        return ''
    return norm_source(key)


def _is_case_container(d):
    keys = _keys_lower(d)
    if keys & {'rounds', 'imports', 'importstates', 'incrementalimportstates', 'incrementalimports',
               'iterations', 'iterationstates', 'importsnapshots', 'outputcontract', 'referencegraph'}:
        return True
    if 'windows' in keys and isinstance(d.get('windows'), (list, dict)):
        return True
    if 'records' in keys and isinstance(d.get('records'), (list, dict)):
        return True
    if 'snapshot' in keys and isinstance(d.get('snapshot'), dict):
        return True
    return False


def extract_records(value, hint=''):
    '''Walk an arbitrary container and return [(source_hint, record_dict)].'''
    out = []
    if value is None:
        return out
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict) and looks_like_record(item) and not _is_case_container(item) \
                    and not any(k in item for k in ('message', 'resultList')):
                out.append((hint, item))
            else:
                out.extend(extract_records(item, hint))
        return out
    if not isinstance(value, dict):
        return out
    if isinstance(value.get('message'), dict):
        inner = value['message']
        if isinstance(inner.get('items'), list):
            return extract_records(inner['items'], 'crossref')
        if looks_like_record(inner):
            return [('crossref', inner)]
        return extract_records(inner, 'crossref')
    if isinstance(value.get('message'), list):
        return extract_records(value['message'], 'crossref')
    if isinstance(value.get('resultList'), dict):
        return extract_records(value['resultList'].get('result', []), 'europepmc')
    if isinstance(value.get('esearchresult'), dict) or 'search-results' in value:
        return out
    if looks_like_record(value) and not _is_case_container(value) \
            and not any((look_like_source_key(k) or _is_payload_key(k)) and isinstance(v, (list, dict))
                        for k, v in value.items()):
        return [(hint, value)]
    for key, val in value.items():
        if not isinstance(val, (list, dict)):
            continue
        key_low = re.sub(r'[^a-z0-9]', '', str(key).lower())
        if not (any(k in key_low for k in WRAPPER_KEYS) or _is_payload_key(key) or look_like_source_key(key)
                or key_low in ('data', 'body', 'content', 'result', 'payload', 'article', 'work', 'item',
                               'record', 'entry', 'collection', 'feed', 'response', 'items')):
            continue
        sub_hint = _source_from_key(key) or hint
        out.extend(extract_records(val, sub_hint))
    if not out:
        deny = {'subscription', 'config', 'tracking', 'subscription_config', 'plan', 'snapshot',
                'previous_snapshot', 'last_snapshot', 'state', 'previous_state', 'prior_state', 'last_state',
                'initial_state', 'baseline_snapshot', 'known_works', 'output_contract', 'outputcontract',
                'queries', 'search_queries', 'query_log', 'query_plan', 'reference_graph', 'referencegraph',
                'workflow', 'workflows', 'quality', 'contract', 'meta', 'metadata', 'status', 'source_status',
                'source_statuses', 'source_health', 'sources_status', 'failed_sources', 'errors', 'source_errors'}
        for key, val in value.items():
            if not isinstance(val, (list, dict)):
                continue
            kl = re.sub(r'[^a-z0-9]', '', str(key).lower())
            if kl in deny:
                continue
            out.extend(extract_records(val, hint))
    return out


SOURCE_WORDS = ('crossref', 'europepmc', 'europe_pmc', 'europe pmc', 'arxiv', 'pubmed', 'pmc', 'biorxiv',
                'medrxiv', 'chemrxiv', 'ssrn', 'openalex', 'semanticscholar', 'semantic_scholar', 's2', 'dblp', 'scopus', 'wos', 'publisher')


def look_like_source_key(key):
    low = str(key).lower()
    return any(w in low for w in SOURCE_WORDS)


def _dig(rec, names):
    if not isinstance(rec, dict):
        return None
    for name in names:
        if name in rec and rec[name] not in (None, '', [], {}):
            return rec[name]
    lowered = {str(k).lower().replace('-', '_'): k for k in rec}
    for name in names:
        alt = lowered.get(name.lower().replace('-', '_'))
        if alt is not None and rec[alt] not in (None, '', [], {}):
            return rec[alt]
    for container in CONTAINERS:
        inner = rec.get(container)
        if isinstance(inner, dict):
            got = _dig(inner, names)
            if got not in (None, '', [], {}):
                return got
    for inner_key, inner in rec.items():
        if isinstance(inner, dict) and str(inner_key) not in CONTAINERS:
            for name in names:
                if name in inner and inner[name] not in (None, '', [], {}):
                    return inner[name]
    return None


def _first_temporal(rec, keys, tz):
    '''Return (parsed|None, key_used, unparsed_literals).'''
    bad = []
    first_ok = None
    for key in keys:
        val = _dig(rec, (key,))
        if val in (None, '', [], {}):
            continue
        parsed = parse_temporal(val, tz)
        if parsed['ok']:
            if first_ok is None:
                first_ok = (parsed, key)
            elif first_ok[1] in YEAR_KEYS and key not in YEAR_KEYS:
                first_ok = (parsed, key)
        else:
            bad.append({key: parsed['raw']})
    return (first_ok[0] if first_ok else None), (first_ok[1] if first_ok else ''), bad


def _earliest_temporal(rec, keys, tz):
    '''Parse every candidate date and keep the earliest valid one (online-first rule).'''
    bad = []
    best = None
    for key in keys:
        val = _dig(rec, (key,))
        if val in (None, '', [], {}):
            continue
        parsed = parse_temporal(val, tz)
        if not parsed['ok']:
            bad.append({key: parsed['raw']})
            continue
        if key in YEAR_KEYS and best is not None:
            continue
        if best is None or parsed['utc'] < best[0]['utc']:
            best = (parsed, key)
    return (best[0] if best else None), (best[1] if best else ''), bad


TYPE_KEYS = ('type', 'subtype', 'status', 'publication_type', 'pubType', 'pub_type', 'publicationType',
             'kind', 'category', 'record_status', 'relation', 'update_type')
ISSUE_LABELS = {
    'missing_title': 'missing_title', 'weak_identity': 'weak_identity', 'unparsed_date': 'unparsed_date',
    'undated': 'undated', 'indexed_before_published': 'date_conflict', 'updated_before_published': 'date_conflict',
    'missing_authors': 'missing_authors', 'date_fallback': 'date_fallback', 'unknown_version': 'unknown_version',
    'title_short': 'title_short',
}


def _notice_kind_from_text(text):
    low = fold_text(text)
    if 'retract' in low:
        return 'retraction'
    if 'expression of concern' in low:
        return 'concern'
    if 'corrigendum' in low or 'corrigenda' in low or 'erratum' in low or 'correction' in low or 'corrected' in low:
        return 'correction'
    return ''


def _type_texts(rec):
    out = []
    for key in TYPE_KEYS:
        val = _dig(rec, (key,))
        if val is None:
            continue
        if isinstance(val, dict):
            inner = first_str(val.get('type') or val.get('label') or val.get('name') or '')
            if inner:
                out.append(inner)
        else:
            for item in as_list(val):
                if isinstance(item, str):
                    out.append(strip_markup(item))
                elif isinstance(item, dict):
                    inner = first_str(item.get('type') or item.get('label') or item.get('name') or '')
                    if inner:
                        out.append(inner)
    return [t for t in out if t]


def _unwrap_entries(val):
    if isinstance(val, dict):
        for k in ('commentCorrection', 'comment_correction', 'comment-correction', 'update-to', 'update_to',
                  'updates', 'items', 'list', 'entries', 'relations', 'relation', 'records', 'results', 'data'):
            if k in val and isinstance(val[k], (list, dict)):
                return _unwrap_entries(val[k])
        return [val]
    if isinstance(val, list):
        out = []
        for item in val:
            if isinstance(item, dict) and any(k in item for k in ('commentCorrection', 'comment_correction', 'update-to')):
                out.extend(_unwrap_entries(item))
            else:
                out.append(item)
        return out
    return as_list(val)


def _relation_entries(rec, keys):
    val = _dig(rec, keys)
    out = []
    for item in _unwrap_entries(val):
        if isinstance(item, str):
            out.append({'doi': find_doi(item), 'arxiv': split_arxiv(item)[0], 'pmid': '', 'pmcid': '', 'type': ''})
        elif isinstance(item, dict):
            raw_id = first_str(item.get('DOI') or item.get('doi') or item.get('id') or item.get('ID')
                               or item.get('target') or '')
            doi = norm_doi(raw_id) or find_doi(first_str(item.get('url') or item.get('link') or ''))
            arxiv = split_arxiv(first_str(item.get('arxiv') or item.get('arXiv') or ('' if doi else raw_id)))[0]
            pmid = ''
            pmcid = ''
            if not doi and not arxiv:
                raw_pmid = item.get('pmid') or item.get('pmId') or item.get('PMID')
                raw_pmcid = item.get('pmcid') or item.get('pmcId') or item.get('PMCID')
                src_hint = fold_text(first_str(item.get('source') or item.get('src') or ''))
                if raw_pmid:
                    pmid = norm_pmid(first_str(raw_pmid))
                if raw_pmcid:
                    pmcid = norm_pmcid(first_str(raw_pmcid))
                if not pmid and not pmcid and raw_id:
                    if raw_id.upper().startswith('PMC') or src_hint == 'pmc':
                        pmcid = norm_pmcid(raw_id)
                    elif 1 <= len(re.sub(r'\D', '', raw_id)) <= 9:
                        pmid = norm_pmid(raw_id)
            typ = strip_markup(first_str(item.get('type') or item.get('label') or item.get('update_type')
                                        or item.get('update-type') or item.get('kind') or item.get('commentType')
                                        or item.get('relationshipType') or ''))
            out.append({'doi': doi, 'arxiv': arxiv, 'pmid': pmid, 'pmcid': pmcid, 'type': typ})
    return [e for e in out if e['doi'] or e['arxiv'] or e['pmid'] or e['pmcid']]


def derive_notice(rec, type_texts, own_doi):
    '''Return (notice_kind, targets, work_status_flags) for one raw record.'''
    notices = []
    flags = []
    joined = fold_text(' '.join(type_texts))
    for entry in _relation_entries(rec, ('update-to', 'update_to', 'updateTo', 'updates', 'update_to_list')):
        kind = _notice_kind_from_text(entry['type']) or _notice_kind_from_text(joined)
        if kind:
            notices.append({'kind': kind, 'doi': entry['doi'], 'arxiv': entry['arxiv'],
                            'pmid': entry.get('pmid', ''), 'pmcid': entry.get('pmcid', '')})
    for entry in _relation_entries(rec, ('commentCorrectionList', 'comment_correction', 'commentCorrection')):
        kind = _notice_kind_from_text(entry['type'])
        low = fold_text(entry['type'])
        if not kind:
            continue
        if ' of' in low or ' for' in low:
            notices.append({'kind': kind, 'doi': entry['doi'], 'arxiv': entry['arxiv'],
                            'pmid': entry.get('pmid', ''), 'pmcid': entry.get('pmcid', '')})
        elif ' in' in low:
            flags.append(kind)
    for entry in _relation_entries(rec, ('updated-by', 'updated_by', 'updatedBy')):
        kind = _notice_kind_from_text(entry['type'])
        if kind:
            flags.append(kind)
    explicit = _dig(rec, ('retracts', 'retraction_of', 'retraction_of_doi', 'retracts_doi'))
    for item in as_list(explicit):
        if item in (None, '', [], {}):
            continue
        text = first_str(item)
        doi = norm_doi(text) if not isinstance(item, dict) else norm_doi(first_str(item.get('DOI') or item.get('doi') or ''))
        arxiv = split_arxiv(text)[0] if not isinstance(item, dict) else split_arxiv(first_str(item.get('arxiv') or ''))[0]
        kind = _notice_kind_from_text(joined) or 'retraction'
        if doi or arxiv:
            notices.append({'kind': kind, 'doi': doi, 'arxiv': arxiv})
    if not notices and not flags:
        if 'retract' in joined:
            if 'retracted' in joined and 'retraction' not in joined and 'retract' not in joined.replace('retracted', ''):
                flags.append('retraction')
            else:
                notices.append({'kind': 'retraction', 'doi': '', 'arxiv': ''})
        elif 'expression of concern' in joined:
            notices.append({'kind': 'concern', 'doi': '', 'arxiv': ''})
        elif any(w in joined for w in ('corrigendum', 'erratum', 'correction')):
            notices.append({'kind': 'correction', 'doi': '', 'arxiv': ''})
    order = {'retraction': 3, 'concern': 2, 'correction': 1}
    notice_kind = ''
    targets = []
    if notices:
        notice_kind = max((n['kind'] for n in notices), key=lambda k: order.get(k, 0))
        total = max(1, len(notices))
        for n in notices:
            cand = None
            for kind_key in ('doi', 'arxiv', 'pmid', 'pmcid'):
                if n.get(kind_key):
                    cand = {'kind': kind_key, 'value': n[kind_key]}
                    break
            if cand and cand not in targets:
                targets.append(cand)
        if not targets:
            notices = [{'kind': notice_kind, 'doi': '', 'arxiv': ''}]
    flag = max(flags, key=lambda k: order.get(k, 0)) if flags else ''
    status_flag = {'retraction': 'retracted', 'concern': 'concern', 'correction': 'corrected'}.get(flag, '')
    return notice_kind, targets, status_flag


def derive_label(source, type_texts, notice_kind, version, has_pub, has_venue, own_doi):
    if notice_kind:
        return 'notice'
    joined = fold_text(' '.join(type_texts))
    arxiv_doi = own_doi.startswith('10.48550/arxiv.')
    preprinty = source in PREPRINT_SOURCES or any(w in joined for w in ('preprint', 'posted-content', 'posted content', 'working paper', 'submitted'))
    if preprinty and not (has_pub and has_venue and own_doi and not arxiv_doi):
        if version >= 2 or any(w in joined for w in ('revision', 'revised', 'new version')):
            return 'revision'
        return 'preprint'
    if version >= 2 or any(w in joined for w in ('revision', 'revised', 'new version')):
        return 'revision'
    if has_pub or has_venue or any(w in joined for w in ('journal-article', 'research-article', 'article', 'review',
                                                         'proceedings', 'letter', 'editorial', 'book-chapter', 'report',
                                                         'published', 'journal')):
        return 'published'
    return 'unknown'


def extract_references(raw):
    '''Pull reference identifiers/titles out of raw source metadata without remote lookups.'''
    out, seen, blocks = [], set(), []
    for key in ('reference', 'references', 'referenceList', 'reference_list', 'reference-list',
                'reference_list_items', 'cited_references', 'references_list'):
        val = _dig(raw, (key,))
        if val not in (None, '', [], {}):
            blocks.append(val)
    for block in blocks:
        stack = [block]
        while stack:
            cur = stack.pop(0)
            if isinstance(cur, list):
                stack = list(cur) + stack
                continue
            if not isinstance(cur, dict):
                continue
            descended = False
            for sub in ('reference', 'references', 'reference_list', 'items', 'entries', 'list', 'data'):
                if isinstance(cur.get(sub), (list, dict)):
                    stack.insert(0, cur[sub])
                    descended = True
                    break
            if descended:
                continue
            doi = norm_doi(first_str(cur.get('DOI') or cur.get('doi') or '')) or find_doi(first_str(
                cur.get('url') or cur.get('link') or cur.get('unstructured') or cur.get('citation') or ''))
            arxiv = split_arxiv(first_str(cur.get('arxiv') or cur.get('arXiv') or ''))[0]
            pmid = norm_pmid(first_str(cur.get('pmid') or cur.get('PMID') or ''))
            pmcid = norm_pmcid(first_str(cur.get('pmcid') or cur.get('PMCID') or ''))
            raw_id = first_str(cur.get('id') or cur.get('ID') or '')
            src_hint = fold_text(first_str(cur.get('source') or ''))
            if not (doi or arxiv or pmid or pmcid) and raw_id:
                if raw_id.upper().startswith('PMC') or src_hint == 'pmc':
                    pmcid = norm_pmcid(raw_id)
                elif raw_id.isdigit() and len(raw_id) <= 9:
                    pmid = norm_pmid(raw_id)
                else:
                    arxiv = split_arxiv(raw_id)[0]
            title = strip_markup(first_str(cur.get('article-title') or cur.get('article_title') or cur.get('title')
                                         or cur.get('unstructured') or cur.get('citation') or ''))[:240]
            year = first_str(cur.get('year') or '')
            if not (year and year.strip().isdigit()):
                m = re.search(r'(19|20)\d{2}', year)
                year = m.group(0) if m else ''
            if not (doi or arxiv or pmid or pmcid or title):
                continue
            ref = {'key': first_str(cur.get('key') or '')[:40], 'doi': doi, 'arxiv': arxiv, 'pmid': pmid,
                   'pmcid': pmcid, 'title': title, 'year': year.strip()[:4]}
            sig = (doi, arxiv, pmid, pmcid, title.lower()[:120])
            if sig in seen:
                continue
            seen.add(sig)
            out.append({k: v for k, v in ref.items() if v})
            if len(out) >= 80:
                return out
    return out


def normalize_record(raw, ref, source_hint, tz, cfg):
    '''Turn one raw source record into a normalized observation with issues.'''
    raw = raw if isinstance(raw, dict) else {'title': first_str(raw)}
    issues = []
    date_raw = {}
    source_val = _dig(raw, ('database', 'provider', 'platform', 'origin', 'host', 'repository', 'index', 'record_source', 'source'))
    hint = source_hint or ''
    if isinstance(source_val, dict):
        source_val = first_str(source_val.get('name') or source_val.get('title') or '')
    source = norm_source(hint) if hint else norm_source(first_str(source_val) if source_val else 'unknown')
    if source == 'unknown' and source_val:
        source = norm_source(first_str(source_val))

    # --- identifiers ---
    raw_doi = _dig(raw, ('doi', 'DOI', 'doi_url', 'article_doi'))
    doi = norm_doi(first_str(raw_doi))
    if not doi:
        for key in ('url', 'link', 'identifier', 'id', 'uri', 'landing_page'):
            got = _dig(raw, (key,))
            if got and 'doi' in first_str(got).lower() or (got and '10.' in first_str(got)):
                doi = find_doi(first_str(got))
                if doi:
                    break
    raw_arxiv = _dig(raw, ('arxiv', 'arxiv_id', 'arxivId', 'eprint', 'eprint_id', 'preprint_id'))
    if not raw_arxiv:
        for key in ('id', 'identifier', 'url', 'uri', 'link', 'alt_id', 'altid'):
            got = first_str(_dig(raw, (key,)))
            if got and ('arxiv' in got.lower()):
                raw_arxiv = got
                break
            if got and source == 'arxiv' and split_arxiv(got)[0]:
                raw_arxiv = got
                break
    arxiv, arxiv_version = split_arxiv(first_str(raw_arxiv) if raw_arxiv else '')
    if not arxiv and doi.startswith('10.48550/arxiv.'):
        arxiv, arxiv_version = split_arxiv(doi)
        doi = ''
    pmid = norm_pmid(first_str(_dig(raw, ('pmid', 'pubmed_id', 'pubmedId', 'pubmedid')) or ''))
    pmcid = norm_pmcid(first_str(_dig(raw, ('pmcid', 'pmc_id', 'pmcId', 'pmc')) or ''))
    ids_block = _dig(raw, ('ids', 'identifiers', 'identifier', 'external_ids', 'externalIds'))
    if isinstance(ids_block, dict):
        doi = doi or norm_doi(first_str(ids_block.get('doi') or ids_block.get('DOI') or ''))
        if not arxiv:
            arxiv, arxiv_version = split_arxiv(first_str(ids_block.get('arxiv') or ids_block.get('arXiv') or ''))
        pmid = pmid or norm_pmid(first_str(ids_block.get('pmid') or ids_block.get('PubMed') or ''))
        pmcid = pmcid or norm_pmcid(first_str(ids_block.get('pmcid') or ids_block.get('PMCID') or ''))
    if isinstance(ids_block, list):
        for item in ids_block:
            if not isinstance(item, dict):
                continue
            typ = fold_text(first_str(item.get('type') or item.get('source') or ''))
            val = first_str(item.get('value') or item.get('id') or '')
            if 'doi' in typ:
                doi = doi or norm_doi(val)
            elif 'arxiv' in typ and not arxiv:
                arxiv, arxiv_version = split_arxiv(val)
            elif 'pmid' in typ or typ == 'med':
                pmid = pmid or norm_pmid(val)
            elif 'pmc' in typ:
                pmcid = pmcid or norm_pmcid(val)

    # --- text fields ---
    title = strip_markup(_dig(raw, ('title', 'title_full', 'article_title', 'name', 'headline')) or '')
    if not title:
        issues.append('missing_title')
    tkey = title_key(title)
    if title and alnum_len(tkey) < 12:
        issues.append('title_short')
    authors = parse_authors(_dig(raw, ('authors', 'author', 'authorList', 'author_list', 'authorships', 'creator', 'creator_list', 'authorString', 'author_string')))
    if not authors:
        issues.append('missing_authors')
    first_author = authors[0]['key'] if authors else ''
    venue_raw = _dig(raw, ('journal', 'journal_title', 'journalTitle', 'container-title', 'container_title',
                           'venue', 'book_title', 'proceedings', 'source_title', 'journalInfo'))
    for _ in range(2):
        if isinstance(venue_raw, dict):
            venue_raw = (venue_raw.get('title') or venue_raw.get('name')
                         or _dig(venue_raw, ('journal', 'journal_title', 'journalTitle', 'container-title')) or '')
    venue = strip_markup(venue_raw or '')
    if not venue and isinstance(raw.get('primary_location'), dict):
        src = raw['primary_location'].get('source')
        if isinstance(src, dict):
            venue = strip_markup(first_str(src.get('display_name') or src.get('name') or ''))
    if not venue and isinstance(raw.get('host_venue'), dict):
        venue = strip_markup(first_str(raw['host_venue'].get('display_name') or raw['host_venue'].get('name') or ''))
    if venue and 'printPublicationDate' in venue:
        venue = ''
    vkey = title_key(venue)
    abstract = strip_markup(_dig(raw, ('abstract', 'abstractText', 'abstract_text', 'summary', 'description')) or '')[:6000]
    kw_block = _dig(raw, ('keywords', 'keyword', 'subjects', 'subject', 'mesh_terms', 'concepts', 'tags'))
    keywords = []
    for item in as_list(kw_block):
        if isinstance(item, dict):
            item = first_str(item.get('term') or item.get('name') or item.get('keyword') or item.get('value') or '')
        s = strip_markup(first_str(item))
        if s:
            keywords.append(s)
    if not keywords:
        mesh = _dig(raw, ('meshHeadingList', 'mesh_heading_list'))
        if isinstance(mesh, dict):
            for item in as_list(mesh.get('meshHeading') or mesh.get('mesh_headings')):
                if isinstance(item, dict):
                    s = strip_markup(first_str(item.get('descriptorName') or item.get('descriptor_name')
                                                or item.get('name') or ''))
                    if s:
                        keywords.append(s)
    kw_join = ' ; '.join(keywords)
    references = extract_references(raw)

    # --- dates ---
    posted, _pk, bad = _earliest_temporal(raw, POSTED_KEYS, tz)
    date_raw.update({k: v for d in bad for k, v in d.items()})
    published, pub_key, bad = _earliest_temporal(raw, PUBLISHED_KEYS, tz)
    date_raw.update({k: v for d in bad for k, v in d.items()})
    if bad:
        issues.append('unparsed_date')
    updated, _uk, bad2 = _earliest_temporal(raw, UPDATED_KEYS, tz)
    if bad2:
        issues.append('unparsed_date')
    if updated and published and updated['utc'] < published['utc'] and updated['day'] < published['day']:
        issues.append('date_conflict')
    indexed, idx_key, bad3 = _first_temporal(raw, INDEXED_KEYS, tz)
    if bad3:
        issues.append('unparsed_date')
    indexed_from = idx_key or ''
    if indexed is None:
        for fallback_key, cand in (('updated', updated), ('published', published), ('posted', posted)):
            if cand is not None:
                indexed, indexed_from = cand, fallback_key + '_fallback'
                issues.append('date_fallback')
                break
    if indexed is None:
        issues.append('undated')
    if indexed and published and indexed['utc'] < published['utc']:
        issues.append('date_conflict')
    if posted and not published and source in PREPRINT_SOURCES:
        pass
    if source in PREPRINT_SOURCES and published:
        # arXiv `published` is the v1 posting timestamp; keep it as posted evidence.
        if posted is None and source == 'arxiv':
            posted = published
            published = None

    # --- version / status ---
    type_texts = _type_texts(raw)
    notice_kind, targets, status_flag = derive_notice(raw, type_texts, doi)
    raw_version = _dig(raw, ('version', 'v', 'version_number', 'versionNumber'))
    version = 0
    if raw_version not in (None, ''):
        m = re.search(r'\d+', first_str(raw_version))
        if m:
            version = int(m.group(0))
    version = max(version, arxiv_version)
    label = derive_label(source, type_texts, notice_kind, version, bool(published), bool(venue), doi)
    if label == 'unknown' and not notice_kind:
        issues.append('unknown_version')
    if not (doi or arxiv or pmid or pmcid):
        issues.append('weak_identity' if alnum_len(tkey) < 25 else 'title_only_identity')

    return {
        'ref': ref, 'source': source, 'doi': doi, 'arxiv': arxiv, 'arxiv_version': arxiv_version,
        'pmid': pmid, 'pmcid': pmcid, 'title': title, 'title_key': tkey,
        'authors': authors, 'first_author': first_author, 'author_count': len(authors),
        'venue': venue, 'venue_key': vkey, 'abstract': abstract, 'keywords': keywords, 'kw_join': kw_join,
        'posted': posted, 'published': published, 'updated': updated, 'indexed': indexed,
        'indexed_from': indexed_from, 'date_raw': date_raw,
        'references': references, 'reference_count': len(references),
        'version': version, 'label': label, 'notice_kind': notice_kind, 'targets': targets,
        'status_flag': status_flag, 'type_texts': type_texts[:12],
        'issues': sorted(set(issues)),
    }


KIND_PRIORITY = {'retraction': 100, 'concern': 85, 'correction': 80, 'published_version': 60,
                 'revision': 55, 'new_work': 50, 'preprint_linked': 20, 'metadata_update': 10,
                 'already_retracted': 5, 'notice_external': 0}
SUPPRESS_ONLY = {'metadata_update', 'preprint_linked', 'already_retracted'}
DEFAULT_SOURCE_RANK = ['crossref', 'europepmc', 'pubmed', 'pmc', 'publisher', 'openalex', 'semanticscholar',
                       'dblp', 'scopus', 'wos', 'biorxiv', 'medrxiv', 'chemrxiv', 'arxiv', 'ssrn', 'unknown']
LABEL_RANK = {'published': 0, 'revision': 1, 'preprint': 2, 'unknown': 3, 'notice': 4}
STATUS_RANK = {'active': 0, 'corrected': 1, 'concern': 2, 'retracted': 3}
NOTICE_TO_STATUS = {'retraction': 'retracted', 'correction': 'corrected', 'concern': 'concern'}
FLAG_TO_STATUS = {'retracted': 'retracted', 'corrected': 'corrected', 'concern': 'concern'}


def day_of(temporal):
    return temporal['day'] if temporal else ''


def work_year(rec):
    for key in ('published', 'posted', 'indexed', 'updated'):
        if rec.get(key):
            return int(rec[key]['day'][:4])
    return 0


def record_keys(rec):
    keys = []
    if rec['notice_kind']:
        if rec['doi']:
            keys.append('doi:' + rec['doi'])
        if rec['arxiv']:
            keys.append('arxiv:' + rec['arxiv'])
        if not keys:
            stamp = day_of(rec['posted'] or rec['published'] or rec['indexed'])
            keys.append('nt:' + short_hash((rec['title_key'] or rec['ref']) + '|' + stamp, 16))
        return keys
    if rec['doi']:
        keys.append('doi:' + rec['doi'])
    if rec['arxiv']:
        keys.append('arxiv:' + rec['arxiv'])
    if rec['pmid']:
        keys.append('pmid:' + rec['pmid'])
    if rec['pmcid']:
        keys.append('pmcid:' + rec['pmcid'])
    tlen = alnum_len(rec['title_key'])
    year = work_year(rec)
    if tlen >= 25 and rec['first_author']:
        keys.append('ta:' + rec['title_key'] + '|a:' + rec['first_author'])
    elif tlen >= 40 and year:
        keys.append('ty:' + rec['title_key'] + '|y:' + str(year))
    elif tlen >= 40:
        keys.append('tt:' + rec['title_key'])
    return keys


def version_fp(rec):
    ident = rec['doi'] or rec['arxiv'] or rec['pmid'] or rec['pmcid'] or rec['title_key']
    day = day_of(rec['published'] or rec['posted'] or rec['updated'] or rec['indexed'])
    parts = [rec['label'], str(rec['version']), ident, day, rec['title_key'], rec['venue_key'],
             rec['first_author'], rec['status_flag'], rec['notice_kind']]
    return 'V-' + short_hash('|'.join(parts), 12)


def version_entry(rec, fp):
    return {
        'fp': fp, 'ref': rec['ref'], 'source': rec['source'], 'label': rec['label'], 'version': rec['version'],
        'doi': rec['doi'], 'arxiv': rec['arxiv'], 'pmid': rec['pmid'], 'pmcid': rec['pmcid'],
        'title': rec['title'], 'title_key': rec['title_key'], 'venue': rec['venue'], 'venue_key': rec['venue_key'],
        'authors': rec['authors'], 'author_count': rec['author_count'], 'first_author': rec['first_author'],
        'posted_day': day_of(rec['posted']), 'published_day': day_of(rec['published']),
        'updated_day': day_of(rec['updated']), 'indexed_utc': rec['indexed']['utc'] if rec['indexed'] else '',
        'notice_kind': rec['notice_kind'], 'status_flag': rec['status_flag'], 'targets': rec['targets'],
        'issues': rec['issues'], 'reference_count': len(rec.get('references') or []),
    }


def _source_rank(source, source_rank):
    try:
        return source_rank.index(source)
    except ValueError:
        return len(source_rank)


def _rec_order(rec, source_rank):
    sealed = rec['notice_kind'] if rec['notice_kind'] else (rec['label'] or 'unknown')
    return (LABEL_RANK.get(sealed, 9), _source_rank(rec['source'], source_rank), rec['ref'])


class _UF:
    def __init__(self):
        self.parent = {}

    def add(self, x):
        self.parent.setdefault(x, x)

    def find(self, x):
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if str(ra) <= str(rb):
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def cluster_records(recs, snapshot):
    '''Union new records with each other and with snapshot works via shared keys.'''
    uf = _UF()
    key_owner = {}
    key_index = snapshot.get('key_index', {}) if snapshot else {}
    snap_hits = {}
    for i, rec in enumerate(recs):
        uf.add(i)
        rec['keys'] = record_keys(rec)
        for k in rec['keys']:
            if k in key_owner:
                uf.union(i, key_owner[k])
            else:
                key_owner[k] = i
            wid = key_index.get(k)
            if wid:
                snap_hits.setdefault(i, set()).add(wid)
    for i, rec in enumerate(recs):
        if not rec['notice_kind']:
            continue
        for target in rec['targets']:
            k = target['kind'] + ':' + target['value']
            if k in key_owner:
                uf.union(i, key_owner[k])
            wid = key_index.get(k)
            if wid:
                snap_hits.setdefault(i, set()).add(wid)
    for i, wids in snap_hits.items():
        for wid in wids:
            uf.add('S:' + wid)
            uf.union(i, 'S:' + wid)
    groups = {}
    for node in list(uf.parent):
        groups.setdefault(uf.find(node), []).append(node)
    clusters = []
    works = snapshot.get('works', {}) if snapshot else {}
    for root in sorted(groups, key=str):
        members = groups[root]
        recs_i = sorted(x for x in members if isinstance(x, int))
        snaps = sorted(x[2:] for x in members if isinstance(x, str) and x.startswith('S:'))
        primary = ''
        if snaps:
            snaps.sort(key=lambda w: (0 if works.get(w, {}).get('version_label') == 'published' else 1,
                                      works.get(w, {}).get('first_seen_window', '~'), w))
            primary = snaps[0]
        if not recs_i:
            continue
        clusters.append({
            'work_id': primary,
            'snapshot_work_id': primary,
            'absorbed': [w for w in snaps if w != primary],
            'snapshot_entry': works.get(primary) if primary else None,
            'recs': [recs[i] for i in recs_i],
            'is_new': not snaps,
        })
    return clusters


def _jaccard(a, b):
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _preferred(versions, source_rank):
    return sorted(versions.values(), key=lambda v: (LABEL_RANK.get(v['label'], 9),
                                                    _source_rank(v['source'], source_rank), v['ref']))


def merge_work_entry(work_id, snap_entry, recs, window_id, cfg):
    '''Merge snapshot state and this round's records into one canonical work entry.'''
    source_rank = cfg.get('source_rank') or DEFAULT_SOURCE_RANK
    prev_versions = dict(snap_entry.get('versions', {})) if snap_entry else {}
    prev_label = snap_entry.get('version_label', '') if snap_entry else ''
    prev_status = snap_entry.get('work_status', 'active') if snap_entry else 'active'
    new_fps, new_versions, new_by_fp = [], {}, {}
    for rec in recs:
        fp = version_fp(rec)
        if fp in prev_versions or fp in new_versions:
            continue
        new_fps.append(fp)
        new_versions[fp] = version_entry(rec, fp)
        new_by_fp[fp] = rec
    all_versions = dict(prev_versions)
    all_versions.update(new_versions)
    has_article = any(not v['notice_kind'] for v in all_versions.values())

    kinds = set()
    for fp in new_fps:
        rec = new_by_fp[fp]
        if rec['notice_kind']:
            kinds.add(rec['notice_kind'])
        if rec['status_flag'] == 'retracted':
            kinds.add('retraction')
        elif rec['status_flag'] == 'corrected':
            kinds.add('correction')
        elif rec['status_flag'] == 'concern':
            kinds.add('concern')
        label = rec['label']
        if snap_entry is None:
            if label != 'notice':
                kinds.add('new_work')
        elif label == 'published':
            kinds.add('published_version' if prev_label in ('preprint', 'revision') else 'metadata_update')
        elif label == 'revision':
            kinds.add('revision')
        elif label == 'preprint':
            kinds.add('preprint_linked' if prev_label == 'published' else 'metadata_update')
        elif label == 'unknown':
            kinds.add('metadata_update')
    if snap_entry is None and not has_article and any(v['notice_kind'] for v in all_versions.values()):
        kinds = {'notice_external'}
    if 'notice_external' in kinds and len(kinds) > 1:
        kinds.discard('notice_external')

    status = prev_status
    for fp in new_fps:
        rec = new_by_fp[fp]
        cand = NOTICE_TO_STATUS.get(rec['notice_kind'], '') if rec['notice_kind'] else ''
        if rec['status_flag']:
            cand = FLAG_TO_STATUS.get(rec['status_flag'], cand)
        if cand and STATUS_RANK.get(cand, 0) > STATUS_RANK.get(status, 0):
            status = cand
    if snap_entry is not None and prev_status == 'retracted' and 'retraction' in kinds and not (kinds & {'new_work', 'published_version', 'revision'}):
        kinds = {'already_retracted'}

    ordered = _preferred(all_versions, source_rank)
    articles = [v for v in ordered if v['label'] != 'notice']
    pubs = [v for v in ordered if v['label'] in ('published', 'revision')]
    pool = pubs or articles or ordered
    best = next((v for v in pool if v['title']), pool[0] if pool else None)

    conflicts = []
    distinct_titles = []
    for v in articles:
        if v['title'] and alnum_len(v['title_key']) >= 12 and all(v['title_key'] != x['title_key'] for x in distinct_titles):
            distinct_titles.append(v)
    if len(distinct_titles) > 1:
        base = distinct_titles[0]
        for other in distinct_titles[1:]:
            if (_jaccard(base['title_key'], other['title_key']) < 0.6 and base['title_key'] not in other['title_key']
                    and other['title_key'] not in base['title_key']):
                conflicts.append({'field': 'title', 'kept': base['title'], 'kept_ref': base['ref'],
                                  'alternative': other['title'], 'alternative_ref': other['ref']})
    venues = []
    for v in pubs:
        if v['venue_key'] and all(v['venue_key'] != x['venue_key'] for x in venues):
            venues.append(v)
    for other in venues[1:]:
        if (_jaccard(venues[0]['venue_key'], other['venue_key']) < 0.5 and venues[0]['venue_key'] not in other['venue_key']
                and other['venue_key'] not in venues[0]['venue_key']):
            conflicts.append({'field': 'venue', 'kept': venues[0]['venue'], 'kept_ref': venues[0]['ref'],
                              'alternative': other['venue'], 'alternative_ref': other['ref']})
    if snap_entry:
        for c in snap_entry.get('conflicts', []):
            if c not in conflicts:
                conflicts.append(c)

    def pick_doi():
        for v in pubs + ordered:
            if v['doi'] and not v['doi'].startswith('10.48550/arxiv.'):
                return v['doi']
        return ''

    def pick(field):
        for v in pubs + ordered:
            if v.get(field):
                return v[field]
        return ''

    authors = []
    if best and best.get('authors'):
        authors = best['authors']
    else:
        longest = max(ordered, key=lambda v: len(v.get('authors') or []), default=None)
        authors = longest['authors'] if longest else []
    posted_days = sorted(v['posted_day'] for v in articles if v.get('posted_day'))
    pub_days = sorted(v['published_day'] for v in pubs if v.get('published_day'))
    if not pub_days:
        pub_days = sorted(v['published_day'] for v in articles if v.get('published_day'))
    updated_days = sorted(v['updated_day'] for v in ordered if v.get('updated_day'))
    indexed = sorted(v['indexed_utc'] for v in ordered if v.get('indexed_utc'))
    if pubs:
        label = 'published'
    elif any(v['label'] in ('preprint', 'revision') for v in articles):
        label = 'preprint'
    elif ordered and all(v['label'] == 'notice' for v in ordered):
        label = 'notice'
    else:
        label = 'unknown'
    strong = [k for k in (set(pick_doi()), pick('arxiv'), pick('pmid'), pick('pmcid')) if k]
    rec_keys = sorted({k for rec in recs for k in rec.get('keys', [])} | set((snap_entry or {}).get('keys', [])))
    bridge = any(k.startswith(('ta:', 'ty:', 'tt:')) for k in rec_keys)
    confidence = 'high' if strong else ('medium' if bridge else 'low')
    if not (pick_doi() or pick('arxiv') or pick('pmid') or pick('pmcid')):
        confidence = 'low' if not best or not best.get('first_author') else 'medium'
    notice_refs = sorted({v['ref'] for v in ordered if v['notice_kind']} | set((snap_entry or {}).get('notice_refs', [])))
    entry = {
        'work_id': work_id,
        'keys': rec_keys,
        'title': best['title'] if best else '',
        'title_key': best['title_key'] if best else '',
        'authors': authors,
        'author_count': len(authors),
        'doi': pick_doi(),
        'arxiv': pick('arxiv'),
        'pmid': pick('pmid'),
        'pmcid': pick('pmcid'),
        'venue': (next((v['venue'] for v in pubs if v.get('venue')), '') or (best.get('venue', '') if best else '')),
        'posted_day': posted_days[0] if posted_days else '',
        'published_day': pub_days[0] if pub_days else '',
        'updated_day': updated_days[-1] if updated_days else '',
        'latest_indexed_utc': indexed[-1] if indexed else '',
        'version_label': label,
        'version': max((v['version'] for v in all_versions.values()), default=0),
        'work_status': status,
        'versions': all_versions,
        'notice_refs': notice_refs,
        'conflicts': conflicts,
        'reference_count': max((v.get('reference_count', 0) for v in all_versions.values()), default=0),
        'identity_confidence': confidence,
        'sources': sorted({v['source'] for v in all_versions.values()}),
        'first_seen_window': (snap_entry or {}).get('first_seen_window', window_id),
        'notified': bool((snap_entry or {}).get('notified', False)),
    }
    return entry, new_fps, sorted(kinds, key=lambda k: (-KIND_PRIORITY.get(k, 0), k)), has_article
