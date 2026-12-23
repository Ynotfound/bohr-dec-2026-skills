# fs_core.py - core for federated multi-database literature search (stdlib only)
import csv
import io
import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

VERSION = '1.0.0'
CORE_FIELDS = ['title', 'authors', 'year', 'journal', 'doi', 'pmid', 'pmcid', 'arxiv_id', 'abstract', 'type', 'volume', 'issue', 'pages', 'language', 'url', 'keywords']
QUALITY_FIELDS = ['title', 'authors', 'year', 'journal', 'doi', 'abstract', 'type']
DB_NAMES = {'pubmed', 'crossref', 'openalex', 'europepmc', 'europe pmc', 'semantic scholar', 'semanticscholar', 'arxiv', 'scopus', 'wos', 'web of science', 'ieee', 'doaj', 'core', 'scholar', 'google scholar', 'springer', 'elsevier', 'wiley', 'unknown', 'other'}
STOPWORDS = set('a an the of and or for in on with to from by as at is are was were be been being this that these those we our their its it into via using use used study studies review systematic meta analysis between among versus vs not no than then also can may might should could will would about across within without over under more most less least new novel based toward towards'.split())
DEFAULT_CONFIG = {
    'source_priority': ['crossref', 'pubmed', 'europepmc', 'openalex', 'semanticscholar', 'arxiv', 'scopus', 'wos', 'ieee', 'springer', 'elsevier', 'other'],
    'dedupe': {'auto_merge': 0.86, 'review': 0.62, 'weights': {'title': 0.62, 'authors': 0.20, 'year': 0.13, 'venue': 0.05}},
    'ranking': {'relevance': 0.55, 'agreement': 0.25, 'completeness': 0.20, 'min_relevance': 0.08, 'include_retracted': False},
    'max_scan_bytes': 2000000,
    'max_scan_files': 40,
}
DOI_RE = re.compile(r'^10\.\d{4,9}/\S+$')
INITIALS_RE = re.compile(r'^[A-Z]\.?$|^[A-Z]{1,2}$')
LIST_KEYS = {'records', 'record', 'items', 'item', 'hits', 'results', 'result', 'documents', 'docs', 'entries', 'papers', 'works', 'articles', 'data', 'list', 'rows', 'response', 'output'}
CONTAINER_KEYS = {'sources', 'databases', 'dbs', 'exports', 'responses', 'search_results', 'results_by_database', 'per_source', 'by_source', 'records_by_source', 'payload', 'body', 'blocks', 'runs', 'queries', 'batches', 'imports', 'snapshots'}
GENERIC_NAMES = LIST_KEYS | CONTAINER_KEYS | {'message', 'resultlist', 'root', ''}


def deep_merge(base, extra):
    out = dict(base)
    if not isinstance(extra, dict):
        return out
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path=None):
    cfg = DEFAULT_CONFIG
    if path:
        try:
            with open(path, encoding='utf-8') as f:
                cfg = deep_merge(cfg, json.load(f))
        except Exception:
            pass
    return cfg


def clean_text(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        parts = [clean_text(x) for x in v]
        return '; '.join(p for p in parts if p)
    if isinstance(v, dict):
        for k in ('value', 'name', 'title', 'display_name', 'text'):
            if k in v:
                return clean_text(v[k])
        return ''
    if not isinstance(v, str):
        return ''
    return v.replace('\u00a0', ' ').replace('\u200b', '').strip()


def fix_mojibake(s):
    if not s:
        return s, False
    if any(m in s for m in ('Ã', 'Â', 'â€', 'Ð', 'Ñ')):
        for enc in ('latin-1', 'cp1252'):
            try:
                fixed = s.encode(enc).decode('utf-8')
                if fixed != s:
                    return fixed, True
            except Exception:
                continue
    return s, False


def norm_text(v):
    s = clean_text(v)
    fixed, _ = fix_mojibake(s)
    s = unicodedata.normalize('NFKC', fixed)
    return re.sub(r'\s+', ' ', s).strip()


def fold(s):
    s = norm_text(s).lower().replace('&', ' and ')
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    keep = []
    for ch in s:
        if ch.isalnum():
            keep.append(ch)
        else:
            keep.append(' ')
    return re.sub(r'\s+', ' ', ''.join(keep)).strip()


def tokenize(text):
    toks = []
    for w in fold(text).split():
        has_cjk = any('\u4e00' <= ch <= '\u9fff' for ch in w)
        if has_cjk:
            core = ''.join(ch for ch in w if '\u4e00' <= ch <= '\u9fff')
            if len(core) == 1:
                toks.append(core)
            else:
                for i in range(len(core) - 1):
                    toks.append(core[i:i + 2])
        elif len(w) >= 2 and w not in STOPWORDS:
            toks.append(w)
    return toks


def norm_doi(v):
    s = norm_text(v if not isinstance(v, dict) else v.get('value', ''))
    if not s:
        return ''
    s = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*|doi\s+)', '', s, flags=re.I).strip()
    s = s.rstrip('.,;').lower()
    return s if DOI_RE.match(s) else ''


def norm_pmid(v):
    s = norm_text(v)
    s = re.sub(r'^pmid:?\s*', '', s, flags=re.I)
    return s if re.fullmatch(r'\d{1,9}', s) else ''


def norm_pmcid(v):
    s = norm_text(v).upper().replace('PMCID:', '').replace(' ', '').strip()
    return s if re.fullmatch(r'PMC\d+', s) else ''


def norm_arxiv(v):
    s = norm_text(v).lower()
    s = re.sub(r'^(arxiv:\s*|https?://arxiv\.org/abs/)', '', s).strip()
    s = re.sub(r'v\d+$', '', s)
    return s if s else ''


def parse_year(v):
    if v is None or v == '':
        return None, 'missing'
    if isinstance(v, bool):
        return None, 'unknown'
    if isinstance(v, int):
        return (v, 'ok') if 1500 <= v <= 2100 else (v, 'unknown')
    if isinstance(v, float):
        return parse_year(int(v))
    if isinstance(v, dict):
        for k in ('date-parts', 'date_parts'):
            arr = v.get(k)
            if isinstance(arr, list) and arr and isinstance(arr[0], list) and arr[0]:
                return parse_year(arr[0][0])
        for k in ('year', 'value', 'date', 'published', 'issued', 'raw'):
            if k in v:
                return parse_year(v[k])
        return None, 'unknown'
    if isinstance(v, list):
        if not v:
            return None, 'missing'
        return parse_year(v[0])
    s = norm_text(v)
    if not s:
        return None, 'missing'
    m = re.search(r'(1[5-9]\d{2}|20\d{2}|21\d{2})', s)
    if m:
        y = int(m.group(1))
        return (y, 'ok') if 1500 <= y <= 2100 else (y, 'unknown')
    return None, 'unknown'


def make_author(name):
    name = norm_text(name)
    if not name:
        return None
    if ',' in name and name.count(',') == 1:
        a, b = [x.strip() for x in name.split(',')]
        if a and b:
            return {'name': (b + ' ' + a).strip(), 'family': a, 'given': b}
    toks = name.split()
    if len(toks) == 1:
        return {'name': name, 'family': toks[0], 'given': ''}
    tail = toks[1:]
    if all(INITIALS_RE.match(t) for t in tail) and not INITIALS_RE.match(toks[0]):
        return {'name': name, 'family': toks[0], 'given': ' '.join(tail)}
    return {'name': name, 'family': toks[-1], 'given': ' '.join(toks[:-1])}


def parse_authors(v):
    out = []
    if v is None:
        return out
    if isinstance(v, str):
        s = norm_text(v)
        if not s:
            return out
        if ';' in s:
            parts = [p.strip() for p in s.split(';') if p.strip()]
        elif ',' in s:
            p0 = [p.strip() for p in s.split(',') if p.strip()]
            if len(p0) == 2 and len(p0[0].split()) == 1 and len(p0[1].split()) >= 1 and not INITIALS_RE.match(p0[1].split()[0]):
                parts = [p0[1] + ' ' + p0[0]]
            else:
                parts = p0
        else:
            parts = [s]
        for p in parts:
            a = make_author(p)
            if a:
                out.append(a)
        return out
    if isinstance(v, dict):
        v = [v]
    if isinstance(v, list):
        for item in v:
            if isinstance(item, str):
                segs = item.split(';') if ';' in item else [item]
                for seg in segs:
                    a = make_author(seg)
                    if a:
                        out.append(a)
            elif isinstance(item, dict):
                inner = item.get('author') if isinstance(item.get('author'), dict) else item
                fam = ''
                giv = ''
                name = ''
                for k in ('family', 'last_name', 'surname', 'familyName'):
                    if inner.get(k):
                        fam = norm_text(inner.get(k))
                        break
                for k in ('given', 'first_name', 'given_name', 'givenName'):
                    if inner.get(k):
                        giv = norm_text(inner.get(k))
                        break
                for k in ('display_name', 'name', 'full_name', 'literal', 'value'):
                    if isinstance(inner.get(k), str) and inner.get(k).strip():
                        name = norm_text(inner.get(k))
                        break
                a = None
                if fam:
                    disp = (giv + ' ' + fam).strip() if giv else fam
                    a = {'name': disp, 'family': fam, 'given': giv}
                elif name:
                    a = make_author(name)
                if a:
                    out.append(a)
    return out


def keymap(rec):
    m = {}
    for k, v in rec.items():
        if isinstance(k, str):
            kk = re.sub(r'[^a-z0-9]+', '_', k.lower()).strip('_')
            if kk and kk not in m:
                m[kk] = v
    return m


TITLE_KEYS = ['title', 'article_title', 'paper_title', 'document_title', 'display_name', 'primary_title', 'headline']
AUTHOR_KEYS = ['authors', 'author', 'author_list', 'authorships', 'creators', 'byline', 'contributors', 'authorstring', 'author_string', 'author_names']
YEAR_KEYS = ['year', 'pub_year', 'pubyear', 'publication_year', 'published_year', 'publication_date', 'pubdate', 'pub_date', 'issued', 'published_print', 'published_online', 'published', 'date', 'year_published']
JOURNAL_KEYS = ['journal', 'venue', 'container_title', 'journal_title', 'source_title', 'publication_title', 'publication', 'periodical', 'journal_name', 'journaltitle', 'fulljournalname']
DOI_KEYS = ['doi', 'digital_object_identifier', 'doi_url']
PMID_KEYS = ['pmid', 'pubmed_id', 'medline_id', 'pubmedid']
PMCID_KEYS = ['pmcid', 'pmc_id', 'pmc']
ARXIV_KEYS = ['arxiv_id', 'arxiv', 'arxivid']
ABSTRACT_KEYS = ['abstract', 'abstract_text', 'abstracttext', 'summary', 'description']
VOLUME_KEYS = ['volume', 'vol', 'journal_volume']
ISSUE_KEYS = ['issue', 'number', 'journal_issue', 'no']
PAGES_KEYS = ['pages', 'page', 'page_range', 'pagination', 'pageinfo', 'first_page', 'fpage']
TYPE_KEYS = ['type', 'publication_type', 'pubtype', 'publicationtypes', 'doc_type', 'work_type', 'genre', 'document_type', 'article_type']
LANG_KEYS = ['language', 'lang']
URL_KEYS = ['url', 'link', 'landing_page', 'html_url', 'fulltext_url', 'doi_link']
KEYWORD_KEYS = ['keywords', 'keyword', 'subjects', 'concepts', 'mesh_terms', 'topics']
RETRACT_KEYS = ['is_retracted', 'retracted', 'retraction', 'is_retraction']
ALL_ALIAS_KEYS = set(TITLE_KEYS + AUTHOR_KEYS + YEAR_KEYS + JOURNAL_KEYS + DOI_KEYS + PMID_KEYS + PMCID_KEYS + ARXIV_KEYS + ABSTRACT_KEYS + VOLUME_KEYS + ISSUE_KEYS + PAGES_KEYS + TYPE_KEYS + LANG_KEYS + URL_KEYS + KEYWORD_KEYS + RETRACT_KEYS + ['id', 'uid', 'record_id', 'key', 'source', 'database', 'db'])


def find_key(m, keys):
    for k in keys:
        if k in m:
            v = m[k]
            if v is None:
                continue
            if isinstance(v, str) and not v.strip():
                continue
            if isinstance(v, (list, dict)) and not v:
                continue
            return k
    return None


def first_val(m, keys):
    rk = find_key(m, keys)
    return m[rk] if rk else None


def unwrap_name(v):
    if isinstance(v, list):
        for x in v:
            r = unwrap_name(x)
            if r:
                return r
        return ''
    if isinstance(v, dict):
        for k in ('display_name', 'name', 'title', 'journal_title', 'value'):
            if k in v:
                r = unwrap_name(v[k])
                if r:
                    return r
        for k in ('source', 'journal'):
            if k in v:
                r = unwrap_name(v[k])
                if r:
                    return r
        return ''
    return norm_text(v)


def extract_journal(m):
    for k in JOURNAL_KEYS:
        if k in m:
            r = unwrap_name(m[k])
            if r:
                return r
    for k in ('primary_location', 'host_venue', 'journal_info', 'journalinfo', 'journal', 'source'):
        if k in m:
            v = m[k]
            r = unwrap_name(v)
            if k == 'source' and r.lower() in DB_NAMES:
                continue
            if not r and isinstance(v, dict) and v.get('journal') is not None:
                r = unwrap_name(v.get('journal'))
            if r:
                return r
    return ''


def extract_title(m):
    for k in TITLE_KEYS:
        if k in m:
            v = m[k]
            if isinstance(v, list):
                for x in v:
                    r = norm_text(x)
                    if r:
                        return r
            elif isinstance(v, dict):
                r = unwrap_name(v)
                if r:
                    return r
            else:
                r = norm_text(v)
                if r:
                    return r
    return ''


def nested_ids(m):
    doi = ''
    pmid = ''
    pmcid = ''
    arxiv = ''
    for k in ('ids', 'externalids', 'external_ids', 'articleids', 'article_ids', 'identifiers'):
        v = m.get(k)
        if isinstance(v, dict):
            for kk, vv in v.items():
                lk = str(kk).lower()
                if lk == 'doi' and not doi:
                    doi = norm_doi(vv)
                elif lk in ('pubmed', 'pmid') and not pmid:
                    pmid = norm_pmid(vv)
                elif lk in ('pmc', 'pmcid') and not pmcid:
                    pmcid = norm_pmcid(vv)
                elif lk in ('arxiv', 'arxiv_id') and not arxiv:
                    arxiv = norm_arxiv(vv)
        elif isinstance(v, list):
            for it in v:
                if not isinstance(it, dict):
                    continue
                t = str(it.get('idtype') or it.get('type') or it.get('source') or it.get('scheme') or '').lower()
                val = it.get('value')
                if val is None:
                    val = it.get('id')
                if val is None:
                    val = it.get('identifier')
                if t == 'doi' and not doi:
                    doi = norm_doi(val)
                elif t in ('pubmed', 'pmid') and not pmid:
                    pmid = norm_pmid(val)
                elif t in ('pmc', 'pmcid') and not pmcid:
                    pmcid = norm_pmcid(val)
                elif t in ('arxiv', 'arxiv_id') and not arxiv:
                    arxiv = norm_arxiv(val)
    return doi, pmid, pmcid, arxiv


def extract_ids(m):
    n_doi, n_pmid, n_pmcid, n_arxiv = nested_ids(m)
    doi = ''
    for k in DOI_KEYS:
        if k in m:
            doi = norm_doi(m[k])
            if doi:
                break
    if not doi:
        doi = n_doi
    pmid = ''
    for k in PMID_KEYS:
        if k in m:
            pmid = norm_pmid(m[k])
            if pmid:
                break
    if not pmid:
        pmid = n_pmid
    pmcid = ''
    for k in PMCID_KEYS:
        if k in m:
            pmcid = norm_pmcid(m[k])
            if pmcid:
                break
    if not pmcid:
        pmcid = n_pmcid
    arxiv = ''
    for k in ARXIV_KEYS:
        if k in m:
            arxiv = norm_arxiv(m[k])
            if arxiv:
                break
    if not arxiv:
        arxiv = n_arxiv
    if not arxiv and doi.startswith('10.48550/arxiv.'):
        arxiv = norm_arxiv(doi.split('arxiv.', 1)[1])
    return doi, pmid, pmcid, arxiv


def parse_retracted(m, title):
    for k in RETRACT_KEYS:
        if k in m:
            v = m[k]
            if isinstance(v, bool):
                return v, 'explicit_bool'
            if isinstance(v, str):
                s = v.strip().lower()
                if s in ('true', 'yes', '1', 'y', 'retracted'):
                    return True, 'explicit_flag'
                if s in ('false', 'no', '0', 'n', 'none', 'not_retracted'):
                    return False, 'explicit_flag'
                if s:
                    return True, 'explicit_text'
    typ = norm_text(first_val(m, TYPE_KEYS) or '').lower()
    tl = (title or '').lower()
    if 'retract' in typ or tl.startswith('retracted') or tl.startswith('[retracted') or 'retraction note' in tl or 'retraction:' in tl[:25]:
        return True, 'inferred_type_or_title'
    return None, 'absent'


def compact_val(v, limit=160):
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        return v if len(v) <= limit else v[:limit] + '...'
    if isinstance(v, list):
        if len(v) <= 8 and all(isinstance(x, (str, int, float)) for x in v):
            return [x if not isinstance(x, str) or len(x) <= limit else x[:limit] + '...' for x in v]
        return 'list[' + str(len(v)) + ']'
    if isinstance(v, dict):
        out = {}
        for k in list(v.keys())[:10]:
            out[str(k)] = compact_val(v[k], 80)
        return out
    return str(v)[:limit]


def looks_like_record(d):
    if not isinstance(d, dict):
        return False
    m = keymap(d)
    hits = 0
    for keys in (TITLE_KEYS, AUTHOR_KEYS, DOI_KEYS, PMID_KEYS, JOURNAL_KEYS, YEAR_KEYS, ABSTRACT_KEYS):
        if first_val(m, keys) is not None:
            hits += 1
    return hits >= 2


def normalize_record(raw, source, idx, source_prefix):
    m = keymap(raw)
    title_raw_val = first_val(m, TITLE_KEYS)
    title = extract_title(m)
    authors = parse_authors(first_val(m, AUTHOR_KEYS))
    year, year_state = parse_year(first_val(m, YEAR_KEYS))
    journal = extract_journal(m)
    doi, pmid, pmcid, arxiv = extract_ids(m)
    doi_raw_val = first_val(m, DOI_KEYS)
    if doi:
        doi_state = 'ok'
    elif doi_raw_val is not None:
        doi_state = 'unknown' if isinstance(doi_raw_val, dict) else 'invalid'
    else:
        doi_state = 'missing'
    abstract = norm_text(first_val(m, ABSTRACT_KEYS))
    typ = norm_text(first_val(m, TYPE_KEYS))
    volume = norm_text(first_val(m, VOLUME_KEYS))
    issue = norm_text(first_val(m, ISSUE_KEYS))
    pages = norm_text(first_val(m, PAGES_KEYS))
    lang = norm_text(first_val(m, LANG_KEYS))
    url = norm_text(first_val(m, URL_KEYS))
    kwv = first_val(m, KEYWORD_KEYS)
    keywords = []
    if isinstance(kwv, list):
        for x in kwv:
            t = unwrap_name(x) if isinstance(x, dict) else norm_text(x)
            if t:
                keywords.append(t)
    elif kwv not in (None, ''):
        keywords = [x.strip() for x in re.split(r'[;,]', norm_text(kwv)) if x.strip()]
    retracted, retract_signal = parse_retracted(m, title)
    anomalies = []
    _, mj = fix_mojibake(clean_text(title_raw_val))
    if mj:
        anomalies.append('mojibake_repaired')
    raw_ab = first_val(m, ABSTRACT_KEYS)
    if isinstance(raw_ab, str):
        _, mj2 = fix_mojibake(raw_ab)
        if mj2 and 'mojibake_repaired' not in anomalies:
            anomalies.append('mojibake_repaired')
    fields = {'title': title, 'authors': [a['name'] for a in authors], 'year': year, 'journal': journal, 'doi': doi, 'pmid': pmid, 'pmcid': pmcid, 'arxiv_id': arxiv, 'abstract': abstract, 'type': typ, 'volume': volume, 'issue': issue, 'pages': pages, 'language': lang, 'url': url, 'keywords': keywords}
    states = {}
    for f in CORE_FIELDS:
        v = fields[f]
        empty = v is None or v == '' or v == []
        if f == 'year':
            states[f] = year_state
        elif f == 'doi':
            states[f] = doi_state
        else:
            states[f] = 'missing' if empty else 'ok'
    rf = {}
    for f, keys in (('title', TITLE_KEYS), ('authors', AUTHOR_KEYS), ('year', YEAR_KEYS), ('journal', JOURNAL_KEYS + ['primary_location', 'host_venue', 'journal_info', 'journalinfo', 'journal']), ('doi', DOI_KEYS), ('pmid', PMID_KEYS), ('pmcid', PMCID_KEYS), ('arxiv_id', ARXIV_KEYS), ('abstract', ABSTRACT_KEYS), ('type', TYPE_KEYS), ('volume', VOLUME_KEYS), ('issue', ISSUE_KEYS), ('pages', PAGES_KEYS), ('language', LANG_KEYS), ('url', URL_KEYS), ('keywords', KEYWORD_KEYS)):
        rk = find_key(m, keys)
        if rk:
            rf[f] = rk
    for f in CORE_FIELDS:
        if f not in rf and fields[f] not in (None, '', []):
            rf[f] = 'nested'
    snapshot = {}
    for f, rk in rf.items():
        if rk != 'nested' and rk in m:
            snapshot[rk] = compact_val(m[rk])
    raw_id = source_prefix + '-R' + str(idx + 1).zfill(3)
    return {'raw_id': raw_id, 'source': source, 'index': idx, 'fields': fields, 'states': states, 'families': [fold(a['family']) for a in authors if a.get('family')], 'retracted': retracted, 'retraction_signal': retract_signal, 'anomalies': anomalies, 'raw_field_names': rf, 'raw_snapshot': snapshot}


def normalize_raw(raw, source, idx, source_prefix):
    if not isinstance(raw, dict):
        return None, 'not_a_mapping'
    rec = normalize_record(raw, source, idx, source_prefix)
    f = rec['fields']
    if not (f['title'] or f['doi'] or f['pmid'] or f['arxiv_id'] or f['pmcid']):
        return None, 'no_title_or_identifier'
    return rec, None


SKIP_KEY_PARTS = ('expected', 'answer', 'ground_truth', 'gold', 'rubric', 'whiteboard', 'example', 'contract', 'scoring', 'evaluation')
KNOWN_DB_NAMES = {'crossref', 'pubmed', 'openalex', 'europepmc', 'semanticscholar', 'arxiv', 'scopus', 'wos', 'ieee', 'doaj', 'springer', 'elsevier'}
BAD_WORDS = ('error', 'fail', 'rate', 'limit', 'timeout', 'denied', 'unauthor', 'forbidden', 'permission', 'quota', 'expired', 'unavailable', 'throttl', '429', '500', '503')


def is_failed_words(s):
    s = str(s or '').lower()
    return any(w in s for w in BAD_WORDS)


def canon_source(name):
    s = re.sub(r'[^a-z0-9 ]+', ' ', str(name or '').strip().lower())
    s = re.sub(r'\s+', ' ', s).strip()
    compact = s.replace(' ', '_')
    if not compact:
        return 'unknown'
    for key, val in (('crossref', 'crossref'), ('pubmed', 'pubmed'), ('medline', 'pubmed'), ('europepmc', 'europepmc'), ('europe_pmc', 'europepmc'), ('openalex', 'openalex'), ('semantic', 'semanticscholar'), ('arxiv', 'arxiv'), ('scopus', 'scopus'), ('web_of_science', 'wos'), ('wos', 'wos'), ('ieee', 'ieee'), ('doaj', 'doaj'), ('springer', 'springer'), ('elsevier', 'elsevier')):
        if key in compact:
            return val
    return compact


def explicit_name(m):
    for k in ('database', 'source', 'db', 'provider', 'index', 'source_name', 'database_name', 'platform', 'name'):
        v = m.get(k)
        if isinstance(v, str) and 0 < len(v.strip()) <= 60:
            c = canon_source(v)
            if c not in GENERIC_NAMES:
                return c
    return ''


def record_source_name(m):
    for k in ('database', 'db', 'provider', 'index', 'source_name', 'database_name', 'platform'):
        v = m.get(k)
        if isinstance(v, str) and 0 < len(v.strip()) <= 60:
            c = canon_source(v)
            if c not in GENERIC_NAMES:
                return c
    v = m.get('source')
    if isinstance(v, str):
        c = canon_source(v)
        if c in KNOWN_DB_NAMES:
            return c
    return ''


def block_meta(m):
    meta = {}
    for k in ('status', 'state', 'http_status', 'httpstatus'):
        if k in m and isinstance(m[k], (str, int)) and str(m[k]).strip():
            meta['status'] = str(m[k]).strip().lower()
            break
    for k in ('error', 'errors', 'error_message', 'error_description', 'failure_reason'):
        if k in m:
            v = m[k]
            if isinstance(v, list) and v:
                v = v[0]
            if isinstance(v, dict) and v.get('message'):
                v = v['message']
            if isinstance(v, str) and v.strip():
                meta['error'] = v.strip()[:300]
                break
    msg = m.get('message')
    if 'error' not in meta and isinstance(msg, str) and any(w in msg.lower() for w in ('error', 'fail', 'timeout', 'rate limit', 'denied', 'unauthorized', 'forbidden', '429')):
        meta['error'] = msg.strip()[:300]
    for k in ('query', 'query_string', 'query_text', 'search_query', 'q', 'query_terms', 'query_used'):
        if k in m and isinstance(m[k], str) and m[k].strip():
            meta['query'] = m[k].strip()[:500]
            break
    if isinstance(m.get('url'), str):
        meta['url'] = m['url'][:500]
    if m.get('request') is not None:
        rv = m['request']
        meta['request'] = rv[:500] if isinstance(rv, str) else json.dumps(rv, ensure_ascii=False, default=str)[:500]
    for k in ('total', 'total_count', 'count', 'hit_count', 'num_found', 'totalresults'):
        if isinstance(m.get(k), int):
            meta['reported_total'] = m[k]
            break
    return meta


def looks_record_list(val):
    if not isinstance(val, list) or not val:
        return False
    recs = [x for x in val if isinstance(x, dict)]
    if not recs:
        return False
    probe = recs[:20]
    hits = sum(1 for x in probe if looks_like_record(x))
    return hits >= 1 and hits >= 0.4 * len(probe)


def make_group(name, meta, records, path):
    cname = canon_source(name) if name else 'unknown'
    if cname in GENERIC_NAMES:
        cname = 'unknown'
    return {'name': cname, 'meta': meta or {}, 'records': records, 'path': path}


def walk(node, ctx, path, groups, depth=0):
    if depth > 14:
        return
    if isinstance(node, dict):
        m = keymap(node)
        own = explicit_name(m)
        name = own or ctx
        meta = block_meta(m)
        for key, val in node.items():
            kk = re.sub(r'[^a-z0-9]+', '_', str(key).lower()).strip('_') if isinstance(key, str) else ''
            if kk and any(part in kk for part in SKIP_KEY_PARTS):
                continue
            if isinstance(val, list):
                if val and looks_record_list(val):
                    recs = [x for x in val if isinstance(x, dict)]
                    use = name if (name and name not in GENERIC_NAMES) else (kk if kk and kk not in GENERIC_NAMES else '')
                    if not use:
                        named = 0
                        per = {}
                        for x in recs:
                            sn = record_source_name(keymap(x))
                            if sn:
                                named += 1
                            per.setdefault(sn, []).append(x)
                        if named >= max(1, int(0.5 * len(recs))):
                            for sn, rr in per.items():
                                groups.append(make_group(sn or 'unknown', meta, rr, path + [kk]))
                            continue
                        use = 'unknown'
                    groups.append(make_group(use, meta, recs, path + [kk]))
                    continue
                if not val and kk in LIST_KEYS:
                    if (name and name not in GENERIC_NAMES) or meta.get('status') or meta.get('error') or meta.get('query'):
                        gname = name if (name and name not in GENERIC_NAMES) else kk
                        if gname not in GENERIC_NAMES:
                            groups.append(make_group(gname, meta, [], path + [kk]))
                    continue
                if not val:
                    continue
                child_ctx = name if name not in GENERIC_NAMES else (kk if kk and kk not in GENERIC_NAMES else name)
                walk(val, child_ctx, path + [kk], groups, depth + 1)
                continue
            if isinstance(val, dict):
                child_ctx = name if name not in GENERIC_NAMES else (kk if kk and kk not in GENERIC_NAMES else name)
                walk(val, child_ctx, path + [kk], groups, depth + 1)
        return
    if isinstance(node, list):
        if node and looks_record_list(node):
            recs = [x for x in node if isinstance(x, dict)]
            use = ctx if (ctx and ctx not in GENERIC_NAMES) else ''
            if not use:
                named = 0
                per = {}
                for x in recs:
                    sn = record_source_name(keymap(x))
                    if sn:
                        named += 1
                    per.setdefault(sn, []).append(x)
                if named >= max(1, int(0.5 * len(recs))):
                    for sn, rr in per.items():
                        groups.append(make_group(sn or 'unknown', {}, rr, path))
                else:
                    groups.append(make_group('unknown', {}, recs, path))
            else:
                groups.append(make_group(use, {}, recs, path))
            return
        for i, x in enumerate(node):
            if isinstance(x, (dict, list)):
                walk(x, ctx, path + [str(i)], groups, depth + 1)


def consolidate_groups(groups):
    by = {}
    for g in groups:
        name = g.get('name') or 'unknown'
        if name in GENERIC_NAMES:
            name = 'unknown'
        b = by.get(name)
        if b is None:
            b = {'name': name, 'metas': [], 'records': [], 'paths': []}
            by[name] = b
        b['metas'].append(g.get('meta') or {})
        b['records'].extend(g.get('records') or [])
        b['paths'].append('/'.join(str(x) for x in (g.get('path') or [])))
    return [by[k] for k in sorted(by.keys())]


def source_status(blk):
    metas = blk.get('metas') or []
    errs = [str(m.get('error')) for m in metas if m.get('error')]
    statuses = [str(m.get('status')) for m in metas if m.get('status')]
    n_raw = len(blk.get('records') or [])
    if n_raw > 0:
        if any(is_failed_words(s) for s in statuses) or any(is_failed_words(e) for e in errs):
            return 'partial', (errs[0] if errs else ('reported status: ' + ','.join(statuses) if statuses else 'source reported an issue')), statuses, errs
        return 'ok', '', statuses, errs
    if any(is_failed_words(s) for s in statuses) or any(is_failed_words(e) for e in errs):
        return 'failed', (errs[0] if errs else ('reported status: ' + ','.join(statuses) if statuses else 'failed')), statuses, errs
    return 'empty', '', statuses, errs


DATA_EXT = {'.json', '.jsonl', '.csv', '.tsv'}
SKIP_FILE_NAMES = {'case.json', 'task.md', 'result.json', 'compare.json', 'verify.json', 'workbench-public.jsonl', 'authoring.jsonl'}


def scan_directory(base, cfg, case_path=None):
    groups = []
    materials = []
    if not base.is_dir():
        return groups, materials
    try:
        target = Path(case_path).resolve() if case_path else None
    except Exception:
        target = None
    files = []
    for p in sorted(base.rglob('*')):
        try:
            if not p.is_file():
                continue
            rel = p.relative_to(base)
        except Exception:
            continue
        if len(rel.parts) > 3:
            continue
        if any(part.startswith('.') for part in rel.parts):
            continue
        low_parts = [x.lower() for x in rel.parts]
        if p.name.lower() in SKIP_FILE_NAMES or 'output' in low_parts:
            continue
        try:
            if target is not None and p.resolve() == target:
                continue
        except Exception:
            pass
        if p.suffix.lower() not in DATA_EXT:
            continue
        try:
            if p.stat().st_size > cfg.get('max_scan_bytes', 2000000):
                continue
        except OSError:
            continue
        files.append(p)
        if len(files) >= cfg.get('max_scan_files', 40):
            break
    for p in files:
        rel = p.relative_to(base).as_posix()
        entry = {'file': rel, 'type': p.suffix.lower().lstrip('.'), 'parsed': False, 'records_detected': 0, 'groups': [], 'note': ''}
        try:
            text = p.read_text(encoding='utf-8-sig', errors='replace')
        except Exception as e:
            entry['note'] = 'read_error: ' + type(e).__name__
            materials.append(entry)
            continue
        data = None
        try:
            if p.suffix.lower() == '.json':
                data = json.loads(text)
            elif p.suffix.lower() == '.jsonl':
                rows = []
                for line in text.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        rows.append({'__unparsed_line__': line[:120]})
                data = rows
            else:
                delim = '\t' if p.suffix.lower() == '.tsv' else ','
                rows = list(csv.reader(io.StringIO(text), delimiter=delim))
                if rows:
                    hdr = [re.sub(r'[^a-z0-9]+', '_', h.lower()).strip('_') for h in rows[0]]
                    hits = sum(1 for h in hdr if h in ALL_ALIAS_KEYS)
                    if hits >= 2:
                        data = [dict(zip(rows[0], r)) for r in rows[1:] if any(c.strip() for c in r)]
                    else:
                        entry['note'] = 'csv header matched ' + str(hits) + ' bibliographic aliases; not treated as records'
        except Exception as e:
            entry['note'] = 'parse_error: ' + type(e).__name__
            materials.append(entry)
            continue
        entry['parsed'] = data is not None
        if isinstance(data, (dict, list)):
            before = len(groups)
            walk(data, canon_source(p.stem), [rel], groups)
            for g in groups[before:]:
                entry['records_detected'] += len(g.get('records') or [])
                gname = g.get('name')
                if gname not in entry['groups']:
                    entry['groups'].append(gname)
        materials.append(entry)
    return groups, materials


def resolve_case_id(case, path=None):
    if isinstance(case, dict):
        for k in ('case_id', 'caseId', 'id'):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v).strip()
        c = case.get('case')
        if isinstance(c, dict):
            for k in ('case_id', 'caseId', 'id'):
                v = c.get(k)
                if isinstance(v, (str, int)) and str(v).strip():
                    return str(v).strip()
        meta = case.get('meta')
        if isinstance(meta, dict):
            for k in ('case_id', 'caseId', 'id'):
                v = meta.get(k)
                if isinstance(v, (str, int)) and str(v).strip():
                    return str(v).strip()
    if path is not None:
        return Path(path).stem
    return 'unknown'


def load_case(path):
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError('case file not found: ' + str(p))
    text = p.read_text(encoding='utf-8-sig', errors='replace')
    if not text.strip():
        raise ValueError('empty case file')
    try:
        return json.loads(text)
    except Exception as e:
        try:
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
            if rows and all(isinstance(r, dict) for r in rows):
                return {'case_id': p.stem, 'records': rows, 'note': 'case parsed as jsonl'}
        except Exception:
            pass
        raise ValueError('invalid case json: ' + type(e).__name__ + ': ' + str(e)[:120])


def expected_dbs_from_case(case):
    out = []
    if not isinstance(case, dict):
        return out
    for k in ('expected_databases', 'required_databases', 'required_sources', 'target_databases', 'database_set', 'databases_expected', 'expected_sources', 'databases', 'sources'):
        v = case.get(k)
        items = []
        if isinstance(v, list):
            items = v
        elif isinstance(v, dict):
            items = list(v.keys())
        elif isinstance(v, str):
            items = [v]
        for it in items:
            if isinstance(it, str) and it.strip():
                out.append(canon_source(it))
            elif isinstance(it, dict):
                nm = it.get('name') or it.get('database') or it.get('source') or it.get('db')
                if isinstance(nm, str) and nm.strip():
                    out.append(canon_source(nm))
    res = []
    for x in out:
        if x not in res and x not in GENERIC_NAMES:
            res.append(x)
    return res


def norm_query_entry(d, default_db=''):
    m = keymap(d) if isinstance(d, dict) else {}
    q = ''
    for k in ('query_text', 'query', 'query_string', 'q', 'text', 'search_query', 'query_used', 'expression'):
        if isinstance(m.get(k), str) and m[k].strip():
            q = m[k].strip()[:500]
            break
    db = default_db or ''
    for k in ('database', 'source', 'db', 'provider'):
        if isinstance(m.get(k), str) and m[k].strip():
            db = m[k].strip()
            break
    st = ''
    for k in ('status', 'state', 'outcome'):
        if isinstance(m.get(k), str) and m[k].strip():
            st = m[k].strip()[:80]
            break
    cnt = None
    for k in ('returned_count', 'count', 'results', 'hits', 'returned', 'num_results'):
        if isinstance(m.get(k), int):
            cnt = m[k]
            break
        if isinstance(m.get(k), list):
            cnt = len(m[k])
            break
    return {'database': canon_source(db) if db else '', 'query_text': q, 'status': st, 'returned_count': cnt}


def extract_query_log(case):
    out = []
    if not isinstance(case, dict):
        return out
    for key in ('queries', 'query_log', 'query_plan', 'iterations', 'iteration_log', 'search_log', 'searches', 'query_history', 'query_workflow', 'workflow', 'steps'):
        v = case.get(key)
        if isinstance(v, dict):
            for dk, dv in v.items():
                if isinstance(dv, str):
                    out.append({'database': canon_source(dk), 'query_text': dv[:500], 'status': '', 'returned_count': None})
                elif isinstance(dv, list):
                    for it in dv:
                        if isinstance(it, str):
                            out.append({'database': canon_source(dk), 'query_text': it[:500], 'status': '', 'returned_count': None})
                        elif isinstance(it, dict):
                            out.append(norm_query_entry(it, default_db=str(dk)))
                elif isinstance(dv, dict):
                    out.append(norm_query_entry(dv, default_db=str(dk)))
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, str):
                    out.append({'database': '', 'query_text': it[:500], 'status': '', 'returned_count': None})
                elif isinstance(it, dict):
                    out.append(norm_query_entry(it))
    res = []
    seen = set()
    for e in out:
        if not e.get('query_text'):
            continue
        k = (e.get('database'), e.get('query_text'))
        if k not in seen:
            seen.add(k)
            res.append(e)
    return res


def prepare_case(case, case_path=None, config=None, scan_dir=True):
    cfg = load_config(None)
    if isinstance(config, str):
        cfg = deep_merge(cfg, load_config(config))
    elif isinstance(config, dict):
        cfg = deep_merge(cfg, config)
    if isinstance(case, dict) and isinstance(case.get('config'), dict):
        cfg = deep_merge(cfg, case['config'])
    case_id = resolve_case_id(case, case_path)
    sections = {}
    if isinstance(case, dict):
        for k, v in case.items():
            sections[str(k)] = {'type': type(v).__name__, 'size': len(v) if isinstance(v, (list, dict, str)) else None}
    groups = []
    materials = []
    if case is not None:
        walk(case, '', [], groups)
    if scan_dir and case_path:
        try:
            base = Path(case_path).resolve().parent
        except Exception:
            base = None
        if base is not None:
            extra, mat = scan_directory(base, cfg, case_path)
            groups.extend(extra)
            materials.extend(mat)
    blocks = consolidate_groups(groups)
    raw_records = []
    source_data = []
    skipped_all = []
    total_raw = 0
    for si, blk in enumerate(blocks):
        st, err, statuses, errs = source_status(blk)
        prefix = 'S' + str(si + 1)
        parsed = []
        skipped = []
        raws = blk.get('records') or []
        for i, raw in enumerate(raws):
            rid = prefix + '-R' + str(i + 1).zfill(3)
            rec, why = normalize_raw(raw, blk['name'], i, prefix)
            if rec is None:
                skipped.append({'source': blk['name'], 'index': i, 'raw_id': rid, 'reason': why})
            else:
                rec['source_index'] = si
                parsed.append(rec)
        raw_records.extend(parsed)
        total_raw += len(raws)
        skipped_all.extend(skipped)
        source_data.append({'name': blk['name'], 'block': blk, 'status': st, 'error': err, 'statuses': statuses, 'errors': errs, 'parsed': parsed, 'skipped': skipped, 'raw_count': len(raws)})
    return {'cfg': cfg, 'case_id': case_id, 'sections': sections, 'materials': materials, 'source_data': source_data, 'raw_records': raw_records, 'skipped': skipped_all, 'total_raw': total_raw, 'expected_dbs': expected_dbs_from_case(case), 'query_log': extract_query_log(case), 'case': case}


def match_title_key(t):
    f = fold(t)
    f = re.sub(r'^(retracted|retraction note|erratum|corrigendum|withdrawn)\s+', '', f)
    return f


def priority_rank(source, cfg):
    pri = [canon_source(x) for x in cfg.get('source_priority', [])]
    s = canon_source(source)
    return pri.index(s) if s in pri else len(pri)


def pair_score(a, b, cfg):
    d = cfg['dedupe']
    fa = a['fields']
    fb = b['fields']
    for idf in ('doi', 'pmid', 'arxiv_id'):
        va = fa.get(idf)
        vb = fb.get(idf)
        if va and vb and va == vb:
            return {'score': 1.0, 'class': 'exact', 'reasons': [idf + '_exact'], 'components': {'identifier': 1.0, 'identifier_field': idf}}
    conflict = ''
    for idf in ('doi', 'pmid', 'arxiv_id'):
        va = fa.get(idf)
        vb = fb.get(idf)
        if va and vb and va != vb:
            if idf == 'doi':
                return {'score': 0.0, 'class': 'distinct', 'reasons': ['doi_conflict'], 'components': {'doi_a': va, 'doi_b': vb}}
            conflict = idf + '_conflict'
    ta = match_title_key(fa.get('title') or '')
    tb = match_title_key(fb.get('title') or '')
    if not ta or not tb:
        return {'score': 0.0, 'class': 'none', 'reasons': ['missing_title'], 'components': {}}
    ratio = SequenceMatcher(None, ta, tb).ratio()
    sa = set(ta.split())
    sb = set(tb.split())
    union = sa | sb
    jac = len(sa & sb) / len(union) if union else 0.0
    title_sim = 0.6 * ratio + 0.4 * jac
    comps = {'title': round(title_sim, 4), 'title_ratio': round(ratio, 4), 'title_jaccard': round(jac, 4)}
    fam_a = set(a['families'])
    fam_b = set(b['families'])
    author_sim = None
    if fam_a and fam_b:
        au = fam_a | fam_b
        author_sim = len(fam_a & fam_b) / len(au) if au else 0.0
        comps['authors'] = round(author_sim, 4)
    ya = fa.get('year')
    yb = fb.get('year')
    year_sim = None
    delta = None
    if ya and yb:
        delta = abs(ya - yb)
        year_sim = 1.0 if delta == 0 else (0.5 if delta == 1 else 0.0)
        comps['year'] = year_sim
        comps['year_delta'] = delta
    ja = fold(fa.get('journal') or '')
    jb = fold(fb.get('journal') or '')
    venue_sim = None
    if ja and jb:
        venue_sim = SequenceMatcher(None, ja, jb).ratio()
        comps['venue'] = round(venue_sim, 4)
    w = d.get('weights', {})
    num = 0.0
    den = 0.0
    for name, sim in (('title', title_sim), ('authors', author_sim), ('year', year_sim), ('venue', venue_sim)):
        if sim is not None:
            ww = float(w.get(name, 0.0))
            num += ww * sim
            den += ww
    score = (num / den) if den else 0.0
    reasons = ['title_fuzzy']
    if title_sim < 0.5:
        score = min(score, 0.35)
        reasons.append('title_below_gate')
    if delta is not None and delta > 2:
        score = min(score, 0.35)
        reasons.append('year_gap_gate')
    if fam_a and fam_b and author_sim is not None and author_sim < 0.2:
        score = min(score, 0.55)
        reasons.append('author_disjoint_gate')
    if conflict:
        score = min(score, 0.5)
        reasons.append(conflict)
    score = round(score, 4)
    cls = 'auto' if score >= float(d['auto_merge']) else ('review' if score >= float(d['review']) else 'none')
    return {'score': score, 'class': cls, 'reasons': reasons, 'components': comps}


def candidate_pairs(recs, cfg):
    n = len(recs)
    pairs = []
    if n <= 140:
        for i in range(n):
            for j in range(i + 1, n):
                pairs.append((i, j))
        return pairs
    blocks = {}
    for i, r in enumerate(recs):
        f = r['fields']
        keys = []
        for idf in ('doi', 'pmid', 'arxiv_id'):
            if f.get(idf):
                keys.append(idf + ':' + str(f[idf]))
        fam = r['families'][0] if r['families'] else ''
        yr = f.get('year') or ''
        if fam and yr:
            keys.append('ay:' + fam + ':' + str(yr))
        tt = tokenize(f.get('title') or '')
        if len(tt) >= 3:
            keys.append('t:' + ' '.join(tt[:3]))
        for k in keys:
            blocks.setdefault(k, []).append(i)
    seen = set()
    for ids in blocks.values():
        if len(ids) > 400:
            ids = ids[:400]
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                i = ids[a]
                j = ids[b]
                if i == j:
                    continue
                pair = (min(i, j), max(i, j))
                if pair not in seen:
                    seen.add(pair)
                    pairs.append(pair)
    pairs.sort()
    return pairs


def cluster_records(records, cfg):
    parent = list(range(len(records)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra = find(a)
        rb = find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    pair_results = {}
    for i, j in candidate_pairs(records, cfg):
        res = pair_score(records[i], records[j], cfg)
        pair_results[(i, j)] = res
        if res['class'] in ('exact', 'auto'):
            union(i, j)
    grouped = {}
    for idx in range(len(records)):
        grouped.setdefault(find(idx), []).append(idx)
    clusters = [sorted(v) for v in grouped.values()]
    clusters.sort(key=lambda idxs: min(idxs))
    arbitration = []
    for (i, j), res in sorted(pair_results.items()):
        if res['class'] == 'review' and find(i) != find(j):
            arbitration.append({'left_raw_id': records[i]['raw_id'], 'left_source': records[i]['source'], 'left_title': records[i]['fields']['title'], 'right_raw_id': records[j]['raw_id'], 'right_source': records[j]['source'], 'right_title': records[j]['fields']['title'], 'score': res['score'], 'components': res['components'], 'reasons': res['reasons'], 'suggested_action': 'human review: merge iff same work; not auto-merged'})
    return clusters, pair_results, arbitration


def cluster_confidence(members, pair_results, records):
    if len(members) == 1:
        return 'single'
    for idf in ('doi', 'pmid', 'arxiv_id'):
        vals = [records[i]['fields'].get(idf) for i in members]
        if all(vals) and len(set(vals)) == 1:
            return 'exact'
    best = 1.0
    saw_exact = False
    for a in range(len(members)):
        for b in range(a + 1, len(members)):
            i = members[a]
            j = members[b]
            res = pair_results.get((min(i, j), max(i, j)))
            if res:
                if res['class'] == 'exact':
                    saw_exact = True
                best = min(best, res['score'])
    if saw_exact or best >= 0.95:
        return 'high'
    return 'fuzzy'


def merge_cluster(member_recs, cfg):
    ordered = sorted(member_recs, key=lambda r: (priority_rank(r['source'], cfg), r['raw_id']))
    fields = {}
    states = {}
    provenance = {}
    conflicts = []
    for f in CORE_FIELDS:
        cands = []
        nonok = []
        for r in ordered:
            st = r['states'].get(f, 'missing')
            v = r['fields'].get(f)
            if st == 'ok' and v not in (None, '', []):
                cands.append((priority_rank(r['source'], cfg), -len(str(v)), r['raw_id'], r))
            elif st in ('invalid', 'unknown'):
                nonok.append(st)
        if not cands:
            fields[f] = None
            states[f] = nonok[0] if nonok else 'missing'
            continue
        cands.sort(key=lambda x: (x[0], x[1], x[2]))
        chosen_rank, _, chosen_raw_id, chosen_rec = cands[0]
        chosen_val = chosen_rec['fields'][f]
        fields[f] = chosen_val
        states[f] = 'ok'
        other_sources = []
        for rk, _, rid, r in cands[1:]:
            if r['source'] not in other_sources:
                other_sources.append(r['source'])
        provenance[f] = {'source': chosen_rec['source'], 'raw_id': chosen_raw_id, 'raw_field': chosen_rec.get('raw_field_names', {}).get(f) or 'nested', 'method': 'source_priority', 'also_sources': sorted(other_sources)}
        distinct = []
        for rk, _, rid, r in cands:
            val = r['fields'][f]
            if f == 'authors' and r.get('families'):
                fv = ('authors',) + tuple(sorted(set(r['families'])))
            else:
                fv = tuple(sorted(fold(x) for x in val)) if isinstance(val, list) else fold(str(val))
            if not any(fv == d[0] for d in distinct):
                distinct.append((fv, r))
        if len(distinct) > 1:
            conflicts.append({'field': f, 'chosen': chosen_val, 'chosen_source': chosen_rec['source'], 'chosen_raw_id': chosen_raw_id, 'values': [{'source': r['source'], 'raw_id': r['raw_id'], 'value': r['fields'][f]} for rk, _, rid, r in cands], 'resolution': 'priority_order', 'priority_rank': chosen_rank})
    ret_flags = [(r['retracted'], r) for r in ordered if r['retracted'] is not None]
    ret_val = None
    if any(v is True for v, _ in ret_flags):
        ret_val = True
    elif ret_flags:
        ret_val = False
    ret_signal = None
    true_srcs = sorted({r['source'] for v, r in ret_flags if v is True})
    if true_srcs:
        ret_signal = 'any_source_retracted:' + ','.join(true_srcs)
    if len({v for v, _ in ret_flags}) > 1:
        conflicts.append({'field': 'retracted', 'chosen': ret_val, 'chosen_source': '', 'chosen_raw_id': '', 'values': [{'source': r['source'], 'raw_id': r['raw_id'], 'value': v} for v, r in ret_flags], 'resolution': 'safety_any_true', 'priority_rank': 0})
    return {'fields': fields, 'field_states': states, 'provenance': provenance, 'conflicts': conflicts, 'retracted': ret_val, 'retraction_signal': ret_signal, 'sources': sorted({r['source'] for r in ordered}), 'member_raw_ids': [r['raw_id'] for r in member_recs], 'member_sources': [r['source'] for r in member_recs], 'anomalies': sorted({a for r in member_recs for a in r.get('anomalies', [])})}


def build_query(case):
    if not isinstance(case, dict):
        return '', []
    parts = []
    for keys in (('research_question', 'question', 'query', 'topic', 'objective', 'task_description', 'goal', 'task'), ('title',)):
        for k in keys:
            v = case.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
            elif isinstance(v, list) and v and all(isinstance(x, str) for x in v):
                parts.extend(x.strip() for x in v if x.strip())
        if parts:
            break
    rd = case.get('research')
    if isinstance(rd, dict):
        for k in ('question', 'query', 'objective', 'topic'):
            v = rd.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
    qtext = ' '.join(parts).strip()
    terms = []
    for t in tokenize(qtext):
        if t not in terms:
            terms.append(t)
    return qtext, terms


def score_relevance(fields, terms):
    if not terms:
        return None
    t_toks = set(tokenize(fields.get('title') or ''))
    k_toks = set(tokenize(' '.join(fields.get('keywords') or [])))
    a_toks = set(tokenize(fields.get('abstract') or ''))
    matched = []
    raw = 0.0
    for t in terms:
        if t in t_toks:
            w = 3.0
        elif t in k_toks:
            w = 2.0
        elif t in a_toks:
            w = 1.0
        else:
            w = 0.0
        if w > 0:
            matched.append(t)
        raw += w
    score = min(1.0, raw / (3.0 * len(terms)))
    return {'score': round(score, 4), 'matched_terms': matched[:15], 'matched_count': len(matched), 'query_terms': len(terms)}


def completeness(fields):
    filled = 0
    for f in QUALITY_FIELDS:
        v = fields.get(f)
        if v not in (None, '', []):
            filled += 1
    return round(filled / len(QUALITY_FIELDS), 4)


def derive_query(qtext, terms, db):
    core = (qtext or '').strip()
    ts = terms[:8] if terms else []
    if db == 'pubmed':
        return ' AND '.join('(' + t + '[tiab])' for t in ts) if ts else core[:300]
    if db == 'crossref':
        return 'query.bibliographic=' + (core[:200] if core else ' '.join(ts))
    if db == 'openalex':
        return 'search=' + (core[:200] if core else ' '.join(ts))
    if db == 'arxiv':
        return ' AND '.join('all:' + t for t in ts) if ts else 'all:' + core[:200]
    return core[:300] if core else ' '.join(ts)


def run_case(case, case_path=None, config=None, scan_dir=True):
    prep = prepare_case(case, case_path, config, scan_dir)
    cfg = prep['cfg']
    raw_records = prep['raw_records']
    clusters, pair_results, arbitration = cluster_records(raw_records, cfg)
    merged_list = []
    for members in clusters:
        mrecs = [raw_records[i] for i in members]
        m = merge_cluster(mrecs, cfg)
        m['confidence'] = cluster_confidence(members, pair_results, raw_records)
        merged_list.append(m)
    qtext, terms = build_query(case)
    query_origin = 'case_research_question' if terms else 'none'
    provided_queries = prep['query_log']
    if not terms and provided_queries:
        qt = ' '.join(str(e.get('query_text') or '') for e in provided_queries).strip()
        if qt:
            qtext, terms = build_query({'query': qt})
            if terms:
                query_origin = 'case_query_log'
    if not terms:
        for sd in prep['source_data']:
            found = ''
            for meta in sd['block'].get('metas') or []:
                if isinstance(meta.get('query'), str) and meta['query'].strip():
                    found = meta['query'].strip()
                    break
            if found:
                qtext, terms = build_query({'query': found})
                if terms:
                    query_origin = 'source_block_query'
                    break
    max_src = max([len(m['sources']) for m in merged_list], default=1) or 1
    rk = cfg.get('ranking', {})
    ranked = []
    for m in merged_list:
        f = m['fields']
        rel = score_relevance(f, terms)
        agreement = len(m['sources']) / max_src
        comp = completeness(f)
        if rel is None:
            score = 0.45 * agreement + 0.35 * comp + 0.20 * (1.0 if f.get('doi') else 0.0)
            formula = 'no_query_terms: 0.45*agreement + 0.35*completeness + 0.20*has_doi'
        else:
            score = float(rk.get('relevance', 0.55)) * rel['score'] + float(rk.get('agreement', 0.25)) * agreement + float(rk.get('completeness', 0.20)) * comp
            formula = '0.55*relevance + 0.25*agreement + 0.20*completeness'
        flags = []
        if m['retracted']:
            flags.append('retracted')
        if m['anomalies']:
            flags.extend(m['anomalies'])
        if m['conflicts']:
            flags.append('has_conflicts')
        if len(m['sources']) == 1:
            flags.append('single_source')
        if m['confidence'] == 'fuzzy':
            flags.append('fuzzy_merge')
        elif m['confidence'] == 'high':
            flags.append('fuzzy_merge_high')
        decision = 'include'
        reasons = []
        if m['retracted'] and not rk.get('include_retracted', False):
            decision = 'exclude_retracted'
            score *= 0.4
            reasons.append('retracted flag set by at least one source')
        elif rel is not None and rel['score'] < float(rk.get('min_relevance', 0.08)):
            decision = 'exclude_low_relevance'
            reasons.append('relevance ' + str(rel['score']) + ' below min_relevance ' + str(rk.get('min_relevance', 0.08)))
        else:
            reasons.append('relevance above threshold' if rel is not None else 'no query terms; retained by metadata signals')
        if len(m['sources']) > 1:
            reasons.append('found in ' + str(len(m['sources'])) + ' sources')
        if m['conflicts']:
            reasons.append('resolved field conflicts: ' + ','.join(c['field'] for c in m['conflicts']))
        if m['confidence'] == 'fuzzy':
            reasons.append('fuzzy auto-merge; needs review')
        m['relevance'] = rel
        m['rank_score'] = round(score, 4)
        m['rank_components'] = {'relevance': rel['score'] if rel else None, 'agreement': round(agreement, 4), 'completeness': comp, 'sources_count': len(m['sources']), 'max_sources': max_src, 'formula': formula}
        m['flags'] = flags
        m['decision'] = decision
        m['decision_reasons'] = reasons
        ranked.append(m)
    ranked.sort(key=lambda m: (1 if m['decision'] == 'exclude_retracted' else 0, -m['rank_score'], fold(m['fields'].get('title') or ''), str(m['fields'].get('doi') or ''), tuple(m['member_raw_ids'])))
    records_out = []
    candidates_out = []
    by_id = {r['raw_id']: r for r in raw_records}
    for i, m in enumerate(ranked):
        mid = 'M' + str(i + 1).zfill(3)
        m['merged_id'] = mid
        f = m['fields']
        raw_members = []
        for rid in m['member_raw_ids']:
            r = by_id.get(rid)
            if not r:
                continue
            raw_members.append({'raw_id': rid, 'source': r['source'], 'raw_field_map': r.get('raw_field_names', {}), 'raw_snapshot': r.get('raw_snapshot', {})})
        rec_out = {'merged_id': mid, 'rank': i + 1, 'decision': m['decision'], 'decision_reasons': m['decision_reasons'], 'rank_score': m['rank_score'], 'rank_components': m['rank_components'], 'flags': m['flags'], 'fields': f, 'field_states': m['field_states'], 'provenance': m['provenance'], 'conflicts': m['conflicts'], 'merge': {'confidence': m['confidence'], 'n_records': len(m['member_raw_ids']), 'n_sources': len(m['sources']), 'sources': m['sources'], 'member_raw_ids': m['member_raw_ids'], 'anomalies': m['anomalies'], 'retraction_signal': m['retraction_signal'], 'retracted': m['retracted']}, 'relevance': m['relevance'], 'raw_members': raw_members}
        records_out.append(rec_out)
        candidates_out.append({'merged_id': mid, 'rank': i + 1, 'title': f.get('title'), 'year': f.get('year'), 'doi': f.get('doi'), 'journal': f.get('journal'), 'decision': m['decision'], 'decision_reasons': m['decision_reasons'], 'rank_score': m['rank_score'], 'rank_components': m['rank_components'], 'flags': m['flags'], 'sources': m['sources'], 'confidence': m['confidence'], 'relevance': m['relevance']})
    n_merged = len(records_out)
    merged_by_source = {}
    for m in merged_list:
        for s in m['sources']:
            merged_by_source[s] = merged_by_source.get(s, 0) + 1
    sources_out = []
    for sd in prep['source_data']:
        name = sd['name']
        parsed = sd['parsed']
        fpres = {}
        for fld in QUALITY_FIELDS + ['pmid', 'pmcid', 'arxiv_id', 'keywords', 'url', 'volume', 'issue', 'pages', 'language']:
            c = 0
            for r in parsed:
                v = r['fields'].get(fld)
                if r['states'].get(fld) == 'ok' and v not in (None, '', []):
                    c += 1
            fpres[fld] = c
        qs = []
        rep_total = None
        for meta in sd['block'].get('metas') or []:
            qv = meta.get('query')
            if isinstance(qv, str) and qv and qv not in qs:
                qs.append(qv)
            if isinstance(meta.get('reported_total'), int):
                rep_total = meta['reported_total']
        sources_out.append({'name': name, 'status': sd['status'], 'status_reported': sd['statuses'], 'error': sd['error'] or None, 'raw_count': sd['raw_count'], 'parsed_count': len(parsed), 'skipped_count': len(sd['skipped']), 'skipped': sd['skipped'][:20], 'merged_contribution': merged_by_source.get(name, 0), 'field_presence': fpres, 'fields_never_present': [k for k, v in fpres.items() if v == 0], 'queries_in_block': qs, 'reported_total': rep_total, 'paths': sd['block'].get('paths', [])})
    field_fill = {}
    for fld in CORE_FIELDS:
        cnt = 0
        for m in merged_list:
            v = m['fields'].get(fld)
            if v not in (None, '', []):
                cnt += 1
        field_fill[fld] = {'present': cnt, 'missing': n_merged - cnt, 'total': n_merged, 'ratio': round(cnt / n_merged, 4) if n_merged else 0.0}
    systematic_missing = [fld for fld in QUALITY_FIELDS if n_merged > 0 and field_fill[fld]['present'] == 0]
    single_source_ids = [r['merged_id'] for r in records_out if len(r['merge']['sources']) == 1]
    duplicate_removed = len(raw_records) - n_merged
    coverage = {'per_source': {s['name']: {'status': s['status'], 'raw_count': s['raw_count'], 'parsed_count': s['parsed_count'], 'skipped_count': s['skipped_count'], 'merged_contribution': s['merged_contribution']} for s in sources_out}, 'global': {'total_merged': n_merged, 'duplicate_records_removed': duplicate_removed, 'field_fill': field_fill, 'systematic_missing_fields': systematic_missing, 'single_source_records': len(single_source_ids), 'single_source_merged_ids': single_source_ids, 'multi_source_records': n_merged - len(single_source_ids), 'source_contributions': {s['name']: s['merged_contribution'] for s in sources_out}}}
    queries_out = []
    for e in provided_queries:
        queries_out.append({'origin': 'case_query_log', 'database': e.get('database') or '', 'query_text': e.get('query_text'), 'status': e.get('status') or '', 'returned_count': e.get('returned_count'), 'executed_by_skill': False})
    for s in sources_out:
        for q in s['queries_in_block']:
            queries_out.append({'origin': 'source_block', 'database': s['name'], 'query_text': q, 'status': s['status'], 'returned_count': s['raw_count'], 'executed_by_skill': False})
    covered = {q['database'] for q in queries_out if q.get('query_text') and q.get('database')}
    for s in sources_out:
        if s['name'] in covered:
            continue
        queries_out.append({'origin': 'derived_template_not_executed', 'database': s['name'], 'query_text': derive_query(qtext, terms, s['name']), 'status': 'not_executed_offline', 'returned_count': s['raw_count'] if s['raw_count'] else None, 'executed_by_skill': False, 'note': 'query syntax template derived from the research question; this skill does not call remote APIs; records in this run come only from provided exports'})
    gaps = []
    for s in sources_out:
        if s['status'] == 'failed':
            gaps.append({'type': 'source_failed', 'source': s['name'], 'detail': s['error'] or ('reported status: ' + ','.join(s['status_reported']) if s['status_reported'] else 'no records and no failure status provided'), 'impact': 'records from this source are missing from the merged set'})
        elif s['status'] == 'partial':
            gaps.append({'type': 'source_partial', 'source': s['name'], 'detail': s['error'] or 'source reported an issue while also returning records', 'impact': 'records from this source may be incomplete'})
        elif s['status'] == 'empty':
            gaps.append({'type': 'source_empty', 'source': s['name'], 'detail': 'zero records were provided for this source; it was not re-queried', 'impact': 'coverage from this source is unverified'})
        elif s['status'] == 'not_available':
            gaps.append({'type': 'source_not_available', 'source': s['name'], 'detail': 'source block had no records and no usable status', 'impact': 'coverage unknown'})
        if s['skipped_count']:
            gaps.append({'type': 'records_skipped', 'source': s['name'], 'count': s['skipped_count'], 'items': s['skipped'][:10], 'impact': 'records without title or identifier were not merged'})
    known_sources = {s['name'] for s in sources_out}
    for dbn in prep['expected_dbs']:
        if dbn not in known_sources:
            gaps.append({'type': 'source_not_provided', 'source': dbn, 'detail': 'listed as an expected database but no export/response block was found', 'impact': 'coverage from this source is missing'})
    if systematic_missing:
        gaps.append({'type': 'systematic_missing_fields', 'fields': systematic_missing, 'detail': 'these fields are absent from every merged record', 'impact': 'field-level questions cannot be answered from the provided sources'})
    for fld in QUALITY_FIELDS:
        ff = field_fill[fld]
        if n_merged and 0 < ff['present'] < n_merged and ff['ratio'] < 0.5:
            gaps.append({'type': 'low_field_coverage', 'field': fld, 'present': ff['present'], 'total': n_merged, 'ratio': ff['ratio']})
    if single_source_ids:
        gaps.append({'type': 'single_source_records', 'count': len(single_source_ids), 'merged_ids': single_source_ids, 'note': 'these merged records appear in only one provided source; absence in other databases cannot be verified offline'})
    if arbitration:
        gaps.append({'type': 'arbitration_pending', 'count': len(arbitration), 'pairs': [{'left': a['left_raw_id'], 'right': a['right_raw_id'], 'score': a['score']} for a in arbitration], 'note': 'possible duplicates below auto-merge threshold; left unmerged for human arbitration'})
    for q in queries_out:
        if q.get('origin') != 'derived_template_not_executed' and is_failed_words(str(q.get('status') or '')):
            gaps.append({'type': 'query_failed', 'database': q.get('database'), 'query_text': q.get('query_text'), 'status': q.get('status')})
    conflict_records = []
    for r in records_out:
        for c in r['conflicts']:
            conflict_records.append({'merged_id': r['merged_id'], 'field': c['field'], 'chosen_source': c.get('chosen_source'), 'chosen': c.get('chosen'), 'values': c.get('values'), 'resolution': c.get('resolution')})
    uncertainty = []
    if arbitration:
        uncertainty.append({'type': 'possible_duplicates_unmerged', 'count': len(arbitration), 'pairs': arbitration, 'note': 'human arbitration required; these pairs were not merged'})
    if conflict_records:
        uncertainty.append({'type': 'field_conflicts_resolved_by_priority', 'count': len(conflict_records), 'items': conflict_records, 'note': 'chosen value follows configured source priority; it is not guaranteed to be semantically correct'})
    fuzzy_ids = [r['merged_id'] for r in records_out if r['merge']['confidence'] in ('high', 'fuzzy')]
    if fuzzy_ids:
        uncertainty.append({'type': 'fuzzy_merged_records', 'merged_ids': fuzzy_ids, 'note': 'merged by title/author/year similarity, not by an exact identifier'})
    retracted_ids = [r['merged_id'] for r in records_out if r['merge']['retracted']]
    if retracted_ids:
        uncertainty.append({'type': 'retracted_records', 'merged_ids': retracted_ids, 'note': 'retraction flag set by at least one source; excluded from include set unless configured otherwise'})
    anomaly_ids = [r['merged_id'] for r in records_out if r['merge']['anomalies']]
    if anomaly_ids:
        uncertainty.append({'type': 'encoding_anomalies_repaired', 'merged_ids': anomaly_ids, 'note': 'mojibake in raw text was repaired for normalization; raw values remain in raw_members'})
    miss_core = {}
    for fld in QUALITY_FIELDS:
        c = field_fill[fld]['missing']
        if c:
            miss_core[fld] = c
    if miss_core:
        uncertainty.append({'type': 'missing_metadata', 'merged_records_missing': miss_core, 'total': n_merged, 'note': 'missing=absent in the record; unknown=present but unparseable'})
    uncertainty.append({'type': 'offline_exports_only', 'detail': 'no remote database was queried by this skill; results cover only the records present in the provided input', 'affects': 'recall and coverage'})
    if terms:
        uncertainty.append({'type': 'relevance_heuristic', 'detail': 'relevance is token overlap over title/keywords/abstract, not semantic or expert screening', 'query_terms': len(terms)})
    n_failed = sum(1 for s in sources_out if s['status'] == 'failed')
    n_partial = sum(1 for s in sources_out if s['status'] == 'partial')
    n_empty = sum(1 for s in sources_out if s['status'] == 'empty')
    n_skipped = len(prep['skipped'])
    status_reasons = []
    if n_failed:
        status_reasons.append(str(n_failed) + ' source(s) failed')
    if n_partial:
        status_reasons.append(str(n_partial) + ' source(s) partially failed')
    if n_skipped:
        status_reasons.append(str(n_skipped) + ' record(s) skipped as unparseable or missing identifiers')
    if arbitration:
        status_reasons.append(str(len(arbitration)) + ' duplicate pair(s) awaiting human arbitration')
    if n_merged == 0:
        status = 'empty'
    elif status_reasons:
        status = 'partial'
    else:
        status = 'completed'
    limitations = ['Only records present in the provided case input and attached data files are used; no live remote database query is executed.', 'Relevance ranking is token-overlap heuristic, not semantic or expert screening.', 'Fuzzy deduplication is heuristic: missed matches stay as separate records; borderline pairs go to arbitration_queue or are flagged fuzzy_merge.', 'Field conflicts are resolved by configured source priority; the chosen value is not guaranteed to be semantically correct.', 'Metadata completeness and coverage apply only to the provided exports.', 'output_contract fields with unknown names are flagged in contract_check rather than fabricated.']
    included = sum(1 for r in records_out if r['decision'] == 'include')
    summary = {'total_raw_records': prep['total_raw'], 'total_parsed': len(raw_records), 'total_skipped': n_skipped, 'total_merged': n_merged, 'duplicate_records_removed': duplicate_removed, 'sources_total': len(sources_out), 'sources_ok': sum(1 for s in sources_out if s['status'] == 'ok'), 'sources_partial': n_partial, 'sources_empty': n_empty, 'sources_failed': n_failed, 'conflicts': len(conflict_records), 'arbitration_pairs': len(arbitration), 'retracted_records': len(retracted_ids), 'fuzzy_merged_records': len(fuzzy_ids), 'single_source_records': len(single_source_ids), 'included_candidates': included, 'excluded_candidates': n_merged - included, 'query_terms': len(terms), 'reconciliation': 'total_raw_records = total_parsed + total_skipped; total_parsed = total_merged + duplicate_records_removed'}
    merge_groups = []
    for r in records_out:
        merge_groups.append({'merged_id': r['merged_id'], 'confidence': r['merge']['confidence'], 'member_raw_ids': r['merge']['member_raw_ids'], 'sources': r['merge']['sources'], 'title': r['fields'].get('title'), 'provenance_raw_ids': sorted({p['raw_id'] for p in r['provenance'].values()})})
    evidence = {'pipeline': ['source detection', 'record normalization', 'pair scoring and clustering', 'priority merge with conflicts', 'relevance and ranking', 'coverage and gap analysis'], 'merge_groups': merge_groups, 'arbitration_queue': arbitration, 'conflicts': conflict_records, 'provenance_policy': 'every non-empty merged field has provenance {source, raw_id, raw_field}; raw_members holds the per-record raw snapshot', 'pair_scoring': {'auto_merge_threshold': cfg['dedupe']['auto_merge'], 'review_threshold': cfg['dedupe']['review'], 'weights': cfg['dedupe']['weights'], 'pair_scores_evaluated': len(pair_results)}}
    completed_parts = []
    if sources_out:
        completed_parts.append('source_detection')
    if raw_records:
        completed_parts.append('normalization')
    if n_merged:
        completed_parts.extend(['dedupe_merge', 'ranking'])
    completed_parts.append('coverage_gaps')
    incomplete_parts = []
    if n_failed:
        incomplete_parts.append({'part': 'failed_sources', 'sources': [s['name'] for s in sources_out if s['status'] == 'failed']})
    if n_partial:
        incomplete_parts.append({'part': 'partial_sources', 'sources': [s['name'] for s in sources_out if s['status'] == 'partial']})
    if n_skipped:
        incomplete_parts.append({'part': 'skipped_records', 'count': n_skipped})
    if arbitration:
        incomplete_parts.append({'part': 'arbitration_queue', 'count': len(arbitration)})
    if not raw_records:
        incomplete_parts.append({'part': 'no_records_parsed', 'detail': 'input contained no usable bibliographic records'})
    meaning = {'completed': 'all provided sources parsed without failure, skipped records or pending arbitration', 'partial': 'usable merged result delivered, but part of the input failed or was skipped, or duplicate decisions are pending', 'empty': 'no usable records found; gaps explain why', 'failed': 'input case could not be read'}
    status_detail = {'meaning': meaning.get(status, ''), 'reasons': status_reasons, 'completed_parts': completed_parts, 'incomplete_parts': incomplete_parts}
    change_records = [{'step': 'input_load', 'status': 'done', 'detail': 'case parsed; sources detected: ' + str(len(sources_out))}, {'step': 'normalization', 'status': 'done', 'detail': 'parsed=' + str(len(raw_records)) + ' skipped=' + str(n_skipped)}, {'step': 'dedupe', 'status': 'done', 'detail': 'clusters=' + str(n_merged) + ' pairs_evaluated=' + str(len(pair_results)) + ' arbitration=' + str(len(arbitration))}, {'step': 'merge', 'status': 'done', 'detail': 'conflicts=' + str(len(conflict_records))}, {'step': 'ranking', 'status': 'done', 'detail': 'included=' + str(included) + ' excluded=' + str(n_merged - included)}, {'step': 'coverage', 'status': 'done', 'detail': 'gaps=' + str(len(gaps)) + ' uncertainty=' + str(len(uncertainty))}]
    method = {'skill': 'search-federated', 'version': VERSION, 'deterministic': True, 'offline': True, 'config': cfg, 'source_priority_used': [canon_source(x) for x in cfg.get('source_priority', [])], 'relevance_formula': 'token overlap: title=3, keywords=2, abstract=1; normalized by 3*len(query_terms); null when no query terms', 'ranking_formula': 'with query terms: 0.55*relevance + 0.25*agreement + 0.20*completeness; without: 0.45*agreement + 0.35*completeness + 0.20*has_doi', 'notes': 'synthetic self-tests and demo assets are not official case results'}
    input_scan = {'case_sections': prep['sections'], 'attached_files': prep['materials'], 'note': 'only lists whose items look like bibliographic records are converted; non-record material such as reference graphs or narrative notes is not turned into records'}
    research_question = {'query_text': qtext, 'terms': terms, 'term_count': len(terms), 'origin': query_origin}
    result = {'case_id': prep['case_id'], 'status': status, 'status_detail': status_detail, 'summary': summary, 'research_question': research_question, 'queries': queries_out, 'sources': sources_out, 'coverage': coverage, 'records': records_out, 'candidates': candidates_out, 'evidence': evidence, 'gaps': gaps, 'uncertainty': uncertainty, 'limitations': limitations, 'retracted_records': retracted_ids, 'input_scan': input_scan, 'method': method, 'contract_check': {}, 'change_records': change_records}
    return apply_contract(result, extract_contract_fields(case))


def extract_contract_fields(case):
    fields = []
    if not isinstance(case, dict):
        return fields
    oc = case.get('output_contract')
    if oc is None:
        oc = case.get('output_schema')
    if oc is None:
        return fields
    if isinstance(oc, list):
        for x in oc:
            if isinstance(x, str) and x.strip():
                fields.append(x.strip())
            elif isinstance(x, dict):
                for k in ('name', 'field', 'key', 'id'):
                    if isinstance(x.get(k), str) and x[k].strip():
                        fields.append(x[k].strip())
                        break
    elif isinstance(oc, dict):
        for k in ('required_fields', 'fields', 'required', 'keys', 'top_level_fields', 'output_fields'):
            v = oc.get(k)
            if isinstance(v, list):
                for x in v:
                    if isinstance(x, str) and x.strip():
                        fields.append(x.strip())
                    elif isinstance(x, dict):
                        for kk in ('name', 'field', 'key', 'id'):
                            if isinstance(x.get(kk), str) and x[kk].strip():
                                fields.append(x[kk].strip())
                                break
            elif isinstance(v, dict):
                for x in v:
                    if isinstance(x, str) and x.strip():
                        fields.append(x.strip())
        if not fields and isinstance(oc.get('properties'), dict):
            for x in oc['properties']:
                if isinstance(x, str) and x.strip():
                    fields.append(x.strip())
        if not fields:
            for k, v in oc.items():
                if isinstance(k, str) and re.fullmatch(r'[a-z][a-z0-9_]*', k) and isinstance(v, (str, list, dict)):
                    fields.append(k)
    out = []
    for f in fields:
        if f not in out:
            out.append(f)
    return out


def apply_contract(result, required):
    present = []
    mapped = []
    unresolved = []
    for f in required:
        if f in result:
            present.append(f)
            continue
        low = f.lower()
        val = None
        source_key = None
        if 'case' in low:
            val = result.get('case_id')
            source_key = 'case_id'
        elif any(w in low for w in ('status', 'state', 'progress')):
            val = result.get('status_detail') if low not in ('status', 'state') else result.get('status')
            source_key = 'status_detail' if low not in ('status', 'state') else 'status'
        elif any(w in low for w in ('uncertain', 'risk', 'limit', 'gap', 'miss', 'issue')):
            val = {'gaps': result.get('gaps'), 'uncertainty': result.get('uncertainty'), 'limitations': result.get('limitations')}
            source_key = 'gaps+uncertainty+limitations'
        elif 'conflict' in low:
            val = result.get('evidence', {}).get('conflicts')
            source_key = 'evidence.conflicts'
        elif any(w in low for w in ('evid', 'trace', 'provenance', 'audit', 'track')):
            val = result.get('evidence')
            source_key = 'evidence'
        elif any(w in low for w in ('quer', 'strategy', 'plan', 'search')):
            val = {'research_question': result.get('research_question'), 'queries': result.get('queries')}
            source_key = 'research_question+queries'
        elif any(w in low for w in ('coverage', 'source', 'database', 'db_')):
            val = {'sources': result.get('sources'), 'coverage': result.get('coverage')}
            source_key = 'sources+coverage'
        elif any(w in low for w in ('rank', 'order', 'sort', 'screen', 'select', 'candidate')):
            val = result.get('candidates')
            source_key = 'candidates'
        elif any(w in low for w in ('record', 'paper', 'literature', 'result', 'item', 'document', 'doc', 'merged', 'corpus', 'article', 'work')):
            val = result.get('records')
            source_key = 'records'
        elif any(w in low for w in ('method', 'config', 'setting')):
            val = result.get('method')
            source_key = 'method'
        elif any(w in low for w in ('summary', 'stat', 'count', 'metric', 'overview')):
            val = result.get('summary')
            source_key = 'summary'
        elif any(w in low for w in ('term', 'keyword')):
            val = result.get('research_question')
            source_key = 'research_question'
        elif any(w in low for w in ('note', 'comment', 'explain')):
            val = result.get('status_detail')
            source_key = 'status_detail'
        if val is not None:
            result[f] = val
            mapped.append({'contract_field': f, 'source_key': source_key})
        else:
            result[f] = {'status': 'not_directly_mapped', 'note': 'no deterministic content mapping; see records/candidates/evidence/sources/coverage/gaps/uncertainty', 'related_sections': ['records', 'candidates', 'evidence', 'sources', 'coverage', 'gaps', 'uncertainty']}
            unresolved.append(f)
    result['contract_check'] = {'source': 'case.output_contract', 'required_fields': required, 'already_present': present, 'mapped_fields': mapped, 'unmapped_fields': unresolved, 'note': 'adapter adds missing contract fields from the nearest core section; unknown names are flagged, never fabricated'}
    return result


def failed_result(case_path, err):
    cid = Path(case_path).stem if case_path else 'unknown'
    msg = type(err).__name__ + ': ' + str(err)[:300]
    status_detail = {'meaning': 'input case could not be read', 'reasons': [msg], 'completed_parts': [], 'incomplete_parts': [{'part': 'input_load', 'detail': msg}]}
    result = {'case_id': cid, 'status': 'failed', 'status_detail': status_detail, 'summary': {'total_raw_records': 0, 'total_parsed': 0, 'total_skipped': 0, 'total_merged': 0, 'duplicate_records_removed': 0, 'sources_total': 0, 'sources_ok': 0, 'sources_partial': 0, 'sources_empty': 0, 'sources_failed': 0}, 'research_question': {'query_text': '', 'terms': [], 'term_count': 0, 'origin': 'none'}, 'queries': [], 'sources': [], 'coverage': {'per_source': {}, 'global': {}}, 'records': [], 'candidates': [], 'evidence': {'pipeline': [], 'merge_groups': [], 'arbitration_queue': [], 'conflicts': []}, 'gaps': [{'type': 'input_failed', 'detail': msg}], 'uncertainty': [{'type': 'input_failed', 'detail': msg}], 'limitations': ['case.json could not be parsed; no records were processed'], 'retracted_records': [], 'input_scan': {'case_sections': {}, 'attached_files': []}, 'method': {'skill': 'search-federated', 'version': VERSION, 'deterministic': True, 'offline': True}, 'contract_check': {'source': 'case.output_contract', 'required_fields': [], 'already_present': ['case_id', 'status'], 'mapped_fields': [], 'unmapped_fields': []}, 'change_records': [{'step': 'input_load', 'status': 'failed', 'detail': msg}]}
    return result


def compare_naive(case, case_path=None, config=None):
    prep = prepare_case(case, case_path, config, True)
    res = run_case(case, case_path, config, True)
    raw = prep['raw_records']
    seen = set()
    exact_unique = 0
    for r in raw:
        f = r['fields']
        key = f.get('doi') or match_title_key(f.get('title') or '') or r['raw_id']
        if key not in seen:
            seen.add(key)
            exact_unique += 1
    n_parsed = len(raw)
    n_merged = res['summary']['total_merged']
    issue_sources = [s['name'] for s in res['sources'] if s['status'] in ('failed', 'partial', 'empty')]
    failed_sources = [s['name'] for s in res['sources'] if s['status'] in ('failed', 'partial')]
    prov_count = sum(1 for r in res['records'] if r.get('provenance'))
    return {'disclaimer': 'Computed by search-federated on the given case (synthetic demo or user-provided input); not an official score.', 'case_id': res['case_id'], 'naive_concatenation': {'records_after_concat': n_parsed, 'distinct_after_exact_id_or_title_dedupe': exact_unique, 'duplicates_left_after_exact_dedupe': n_parsed - exact_unique, 'field_level_provenance': False, 'conflict_log': False, 'coverage_gap_report': False, 'failed_or_empty_sources_reported': False}, 'skill_pipeline': {'merged_records': n_merged, 'duplicates_removed': n_parsed - n_merged, 'conflicts_explained': res['summary']['conflicts'], 'arbitration_pairs_kept_separate': res['summary']['arbitration_pairs'], 'records_with_field_provenance': prov_count, 'single_source_records_identified': res['summary']['single_source_records'], 'failed_or_empty_sources_reported': len(issue_sources), 'gaps_reported': len(res['gaps']), 'uncertainty_items': len(res['uncertainty'])}, 'delta': {'extra_duplicates_resolved_beyond_exact_dedupe': exact_unique - n_merged, 'records_with_provenance': prov_count, 'failed_sources_explicitly_reported': len(failed_sources)}}


def inspect_case(case, case_path=None, config=None):
    res = run_case(case, case_path, config, True)
    return {'case_id': res['case_id'], 'status': res['status'], 'top_level_sections': res.get('input_scan', {}).get('case_sections'), 'contract_required_fields': res.get('contract_check', {}).get('required_fields'), 'contract_unmapped_fields': res.get('contract_check', {}).get('unmapped_fields'), 'research_question': res.get('research_question'), 'sources': [{'name': s['name'], 'status': s['status'], 'raw_count': s['raw_count'], 'parsed_count': s['parsed_count'], 'skipped_count': s['skipped_count'], 'error': s['error']} for s in res['sources']], 'attached_files': res.get('input_scan', {}).get('attached_files'), 'summary': res['summary'], 'gap_types': [g.get('type') for g in res['gaps']], 'uncertainty_types': [u.get('type') for u in res['uncertainty']], 'titles_preview': [c.get('title') for c in res['candidates'][:5]], 'note': 'inspect runs the same deterministic pipeline as run but writes nothing'}
