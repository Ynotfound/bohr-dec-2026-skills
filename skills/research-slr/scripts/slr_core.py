'''Core SLR pipeline: record normalization, deduplication, criteria and screening.'''
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slr_util import (SlrError, clean_text, discover_material_files, first_author, has_cjk, make_locator,
                      match_material_file, norm_doi, norm_lang, norm_title, norm_type, parse_year,
                      read_document, sentences, sha16, type_matches, valid_doi)


ALIASES = {
    'id': ['id', 'record_id', 'rid', 'key', 'source_id', 'bibkey', 'uid', 'code', '编号',
           '记录id', '记录编号', '文献id', '文献编号', '条目id', 'study_id', 'ref_id', 'label'],
    'title': ['title', 'name', 'name_en', '标题', '题目'],
    'abstract': ['abstract', 'summary', 'snippet', 'abstract_en', '摘要'],
    'authors': ['authors', 'author', 'creators', 'authorships', '作者'],
    'year': ['year', 'publication_year', 'pub_year', 'date', 'published', 'publication_date', '年份'],
    'venue': ['venue', 'journal', 'conference', 'source', 'publisher', 'journal_name', 'container_title', '期刊', '来源'],
    'doi': ['doi', 'DOI', 'identifier_doi', 'doi_url'],
    'url': ['url', 'link', 'href', 'source_url', '链接'],
    'language': ['language', 'lang', '语言'],
    'type': ['type', 'study_type', 'publication_type', 'doc_type', 'design', '类型', '研究类型', '文献类型', '研究设计'],
    'keywords': ['keywords', 'keyword', 'terms', 'subject', 'topics', '关键词'],
    'fulltext': ['fulltext', 'full_text', 'text', 'content', 'body', 'fulltext_path', 'full_text_path', '全文', '正文'],
    'quality': ['quality', 'quality_score', 'appraisal', 'risk_of_bias', 'study_quality', '质量评价', '偏倚风险'],
}

_ALIAS_KEYS = set(a.lower() for vals in ALIASES.values() for a in vals)

INC_WORDS = {'include', 'included', 'eligible', 'yes', 'true', 'accept', 'keep', '纳入', '保留', '符合'}
EXC_WORDS = {'exclude', 'excluded', 'ineligible', 'no', 'false', 'reject', '排除', '不符合', '剔除'}
UNC_WORDS = {'uncertain', 'unclear', 'maybe', 'pending', 'unresolved', 'borderline', '待定', '不确定', '存疑'}


def _flat(d):
    out = {}
    for k in ('metadata', 'bibliographic', 'bib', 'meta'):
        if isinstance(d.get(k), dict):
            out.update(d[k])
    out.update(d)
    return out


def _lookup(flat, aliases):
    lower = {str(k).lower(): v for k, v in flat.items()}
    for a in aliases:
        if a in flat and clean_text(flat[a]):
            return flat[a]
        v = lower.get(a.lower())
        if v is not None and clean_text(v):
            return v
    return None


def _lookup_key(flat, aliases):
    for a in aliases:
        if a in flat:
            return a
        for k in flat:
            if str(k).lower() == a.lower():
                return k
    return None


def norm_decision(value):
    if isinstance(value, bool):
        return 'include' if value else 'exclude'
    s = clean_text(value, False).lower().strip()
    if s in INC_WORDS:
        return 'include'
    if s in EXC_WORDS:
        return 'exclude'
    if s in UNC_WORDS:
        return 'uncertain'
    return None


def _norm_provided_entry(value, source_field):
    if isinstance(value, dict):
        d = None
        for k in ('decision', 'result', 'status', 'verdict', 'judgment'):
            d = norm_decision(value.get(k))
            if d:
                break
        return {'decision': d,
                'reason_code': clean_text(value.get('reason_code') or value.get('code'), False),
                'reason': clean_text(value.get('reason') or value.get('exclusion_reason') or value.get('note'), False),
                'reviewer': clean_text(value.get('reviewer') or value.get('by'), False),
                'source_field': source_field}
    return {'decision': norm_decision(value), 'reason_code': '', 'reason': '', 'reviewer': '', 'source_field': source_field}


def extract_provided(flat):
    out = {}
    scr = flat.get('screening')
    if isinstance(scr, dict):
        for k in ('title_abstract', 'ta', 'title', 'fulltext', 'ft'):
            if k in scr:
                stage = 'fulltext' if k in ('fulltext', 'ft') else 'title_abstract'
                entry = _norm_provided_entry(scr[k], 'screening.' + k)
                if entry['decision'] and stage not in out:
                    out[stage] = entry
    pairs = [('decision', 'fulltext'), ('screening_decision', 'title_abstract'),
             ('eligibility', 'title_abstract'), ('eligible', 'title_abstract'),
             ('include', 'title_abstract'), ('included', 'title_abstract'),
             ('title_abstract_decision', 'title_abstract'), ('ta_decision', 'title_abstract'),
             ('fulltext_decision', 'fulltext'), ('ft_decision', 'fulltext')]
    for key, stage in pairs:
        if key in flat and stage not in out:
            d = norm_decision(flat[key])
            if d:
                out[stage] = {
                    'decision': d,
                    'reason_code': clean_text(flat.get('reason_code') or flat.get('exclusion_reason_code') or flat.get('screening_reason_code'), False),
                    'reason': clean_text(flat.get('reason') or flat.get('exclusion_reason') or flat.get('exclude_reason') or flat.get('screening_reason'), False),
                    'reviewer': clean_text(flat.get('reviewer') or 'provided', False),
                    'source_field': key,
                }
    return out


def _resolve_fulltext(value, case_dir, flags, rid='', search_dirs=None, flat=None):
    text = clean_text(value)
    if not text:
        return ''
    head = text.strip()[:400]
    looks_path = (bool(re.search(r'\.(txt|md|markdown|text|rst|tex|json|jsonl|csv|tsv|html|htm|pdf)$', head, re.I))
                  or ('\n' not in text and '/' in text and len(text) < 300)
                  or ('\n' not in text and os.sep in text and len(text) < 300))
    if not looks_path:
        return text
    name = text.strip()
    cand = Path(name)
    candidates = []
    if cand.is_absolute():
        candidates.append(cand)
    else:
        candidates.append(Path(case_dir) / name)
        for d in search_dirs or []:
            candidates.append(Path(d) / name)
            candidates.append(Path(d) / cand.name)
    for c in candidates:
        try:
            if not c.is_file():
                continue
            doc_text, method = read_document(c)
            if doc_text:
                flags.append('fulltext_loaded_from_file:' + c.name + ':' + method)
                return clean_text(doc_text)
            flags.append('fulltext_path_unreadable:' + c.name)
            return ''
        except (OSError, ValueError, UnicodeError):
            continue
    flags.append('fulltext_path_unreadable:' + Path(name).name)
    return ''


_PATH_KEYS = ('fulltext_path', 'full_text_path', 'file_path', 'filepath', 'file', 'filename',
              'path', 'txt_path', 'text_path', 'source_file', 'material_path')
_STATUS_KEYS = ('status', 'retrieval_status', 'fetch_status', 'availability', 'state', 'source_status')
_ERROR_KEYS = ('error', 'retrieval_error', 'fetch_error', 'download_error', 'load_error',
               'failure_reason', 'failure', 'missing_reason')
_FAIL_WORDS = ('error', 'fail', 'unavailable', 'missing', 'not_found', 'timeout', 'denied',
               'forbidden', 'not_retrieved', 'unreadable', 'locked')


def _boolish(v):
    if isinstance(v, bool):
        return v
    s = clean_text(v, False).lower()
    if s in ('true', 'yes', '1', 'available', 'ok', 'success', 'retrieved'):
        return True
    if s in ('false', 'no', '0', 'unavailable', 'missing', 'error', 'failed'):
        return False
    return None


def _retrieval_info(flat):
    status = clean_text(_lookup(flat, list(_STATUS_KEYS)), False)
    err = ''
    for k in _ERROR_KEYS:
        val = _lookup(flat, [k])
        if val is None:
            continue
        s = clean_text(val, False)
        if not s and isinstance(val, dict):
            s = clean_text(val.get('message') or val.get('detail') or val.get('reason') or val.get('code') or '', False)
        if s:
            err = s
            break
    avail = None
    for k in ('available', 'accessible', 'retrieved', 'fulltext_available', 'text_available'):
        if k in flat:
            avail = _boolish(flat.get(k))
            if avail is not None:
                break
    low = (status + ' ' + err).lower()
    failed = bool(err) or avail is False or any(w in low for w in _FAIL_WORDS)
    return {'status': status, 'error': err, 'failed': failed,
            'available': False if failed else (True if avail is True else None)}


_TYPE_PATTERNS = [
    ('protocol', r'\bprotocol\b|study protocol|研究方案'),
    ('meta_analysis', r'\bmeta[- ]analys'),
    ('systematic_review', r'\bsystematic review\b|系统综述'),
    ('review', r'\breview\b|综述'),
    ('rct', r'randomi[sz]ed[^.]{0,40}(trial|study|crossover)|随机对照'),
    ('cohort', r'\bcohort\b|队列'),
    ('case_control', r'\bcase[- ]control\b|病例对照'),
    ('cross_sectional', r'\bcross[- ]sectional\b|横断面'),
    ('survey', r'\bsurvey\b|questionnaire|问卷'),
    ('experiment', r'\bexperiment\b|\btrial\b|实验|试验'),
]


def infer_type_from_text(title, abstract):
    low = ((title or '') + ' ' + (abstract or '')).lower()
    if not low.strip():
        return ''
    for code, pat in _TYPE_PATTERNS:
        if re.search(pat, low):
            return code
    return ''


def infer_language(title, abstract):
    text = (title or '') + ' ' + (abstract or '')
    if not text.strip():
        return ''
    if has_cjk(text):
        return 'zh'
    letters = sum(1 for ch in text if ch.isalpha())
    latin = sum(1 for ch in text if 'a' <= ch.lower() <= 'z')
    if letters and latin / letters > 0.8:
        return 'en'
    return ''


def _refresh_derived(rec):
    title = clean_text(rec.get('title'))
    abstract = clean_text(rec.get('abstract'))
    fulltext = clean_text(rec.get('fulltext'))
    keywords = clean_text(rec.get('keywords'), False)
    rec['title'] = title
    rec['abstract'] = abstract
    rec['fulltext'] = fulltext
    rec['keywords'] = keywords
    rec['title_norm'] = norm_title(title)
    rec['doi_norm'] = valid_doi(rec.get('doi'))
    rec['year'] = parse_year(rec.get('year'))
    lang = norm_lang(rec.get('language'))
    if not lang:
        inferred = infer_language(title, abstract)
        if inferred:
            lang = inferred
            if 'language_inferred:' + inferred not in rec['_flags']:
                rec['_flags'].append('language_inferred:' + inferred)
    rec['language'] = lang
    rec['type_raw'] = clean_text(rec.get('type'), False)
    rec['type_norm'] = norm_type(rec.get('type'))
    rec['_inferred_type'] = rec['type_norm'] or infer_type_from_text(title, abstract)
    rec['has_fulltext'] = bool(fulltext)
    rec['_texts'] = {'title': title, 'abstract': abstract, 'keywords': keywords, 'fulltext': fulltext}


def normalize_records(raw_items, case_dir, search_dirs=None):
    records = []
    issues = []
    remap = []
    used = set()
    files = discover_material_files(case_dir, search_dirs) if search_dirs is not None else []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            issues.append({'index': idx, 'issue': 'non_object_record_skipped'})
            continue
        flat = _flat(item)
        if not clean_text(flat.get('title')) and any(clean_text(flat.get(k)) for k in ('abstract', 'fulltext')):
            issues.append({'index': idx, 'issue': 'missing_title'})
        rid_key = _lookup_key(flat, ALIASES['id'])
        raw_id = clean_text(flat.get(rid_key), False) if rid_key else ''
        base = re.sub(r'\s+', '_', raw_id) if raw_id else ('R' + str(idx + 1).zfill(3))
        rid = base
        n = 2
        while rid in used:
            rid = base + '-' + str(n)
            n += 1
        if rid != raw_id:
            remap.append({'input_id': raw_id, 'assigned_id': rid, 'index': idx})
        used.add(rid)
        flags = []
        rec = {
            'id': rid,
            '_order': idx,
            '_flags': flags,
            '_merged_ids': [],
            'title': _lookup(flat, ALIASES['title']) or '',
            'abstract': _lookup(flat, ALIASES['abstract']) or '',
            'authors': _lookup(flat, ALIASES['authors']) or '',
            'year': _lookup(flat, ALIASES['year']),
            'venue': _lookup(flat, ALIASES['venue']) or '',
            'doi': _lookup(flat, ALIASES['doi']) or '',
            'url': _lookup(flat, ALIASES['url']) or '',
            'language': _lookup(flat, ALIASES['language']) or '',
            'type': _lookup(flat, ALIASES['type']) or '',
            'keywords': _lookup(flat, ALIASES['keywords']) or '',
            'fulltext': _resolve_fulltext((_lookup(flat, ALIASES['fulltext']) or _lookup(flat, list(_PATH_KEYS))), case_dir, flags, rid, search_dirs, flat),
            'quality': _lookup(flat, ALIASES['quality']) or '',
            '_provided': extract_provided(flat),
            '_retrieval': _retrieval_info(flat),
            'extra': {},
        }
        for k, v in flat.items():
            lk = str(k).lower()
            if lk in _ALIAS_KEYS or lk in ('screening', 'metadata', 'bibliographic', 'bib', 'meta'):
                continue
            if isinstance(v, (dict, list)):
                rec['extra'][str(k)] = v
            else:
                rec['extra'][str(k)] = clean_text(v, False)
        _refresh_derived(rec)
        if files and not rec.get('fulltext'):
            probe = {'id': rid, 'doi': rec.get('doi') or '', 'title': rec.get('title') or ''}
            for k in ('source_id', 'record_id', 'ref', 'ref_key', 'key', 'uid', 'doc_id', 'document_id', 'label', 'code'):
                v = flat.get(k)
                if v not in (None, '') and not isinstance(v, (dict, list)):
                    probe[k] = v
            hit = match_material_file(probe, files)
            if hit is not None:
                doc_text, method = read_document(hit)
                if doc_text:
                    rec['fulltext'] = clean_text(doc_text)
                    if 'fulltext_auto_matched:' + hit.name + ':' + method not in flags:
                        flags.append('fulltext_auto_matched:' + hit.name + ':' + method)
                    _refresh_derived(rec)
        ret = rec.get('_retrieval') or {}
        if ret.get('failed'):
            detail = ret.get('error') or ret.get('status') or 'unavailable'
            if 'source_error:' + detail not in flags:
                flags.append('source_error:' + detail)
            if not rec.get('fulltext') and 'fulltext_unavailable_at_source' not in flags:
                flags.append('fulltext_unavailable_at_source')
        records.append(rec)
    return records, issues, remap


def _author_tokens(authors):
    s = norm_title(authors)
    return set(t for t in s.split() if len(t) >= 2)


def deduplicate(records):
    n = len(records)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    by_doi = {}
    by_title = {}
    possible = []
    dup_reason = {}
    for i, rec in enumerate(records):
        d = rec.get('doi_norm')
        if d:
            if d in by_doi:
                j = by_doi[d]
                parent[i] = find(j)
                dup_reason[i] = 'same_doi:' + d
            else:
                by_doi[d] = i
    for i, rec in enumerate(records):
        if i in dup_reason:
            continue
        t = rec.get('title_norm')
        if len(t) < 12:
            continue
        cand = by_title.setdefault(t, [])
        merged = False
        for j in cand:
            rj = records[j]
            di, dj = rec.get('doi_norm'), rj.get('doi_norm')
            if di and dj and di != dj:
                possible.append({'ids': [rj['id'], rec['id']], 'reason': 'same_title_different_doi'})
                continue
            yi, yj = rec.get('year'), rj.get('year')
            if yi and yj and yi != yj:
                possible.append({'ids': [rj['id'], rec['id']], 'reason': 'same_title_different_year'})
                continue
            ai = _author_tokens(rec.get('authors'))
            aj = _author_tokens(rj.get('authors'))
            if ai and aj and not (ai & aj):
                possible.append({'ids': [rj['id'], rec['id']], 'reason': 'same_title_different_authors'})
                continue
            if not yi and not yj and not ai and not aj:
                possible.append({'ids': [rj['id'], rec['id']], 'reason': 'same_title_missing_year_and_authors'})
                continue
            parent[i] = find(j)
            dup_reason[i] = 'same_title_compatible'
            merged = True
            break
        if not merged:
            cand.append(i)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    kept = []
    duplicates = []
    fields_for_score = ('title', 'abstract', 'fulltext', 'year', 'doi', 'authors', 'venue', 'language', 'type')
    for root in sorted(groups, key=lambda r: min(groups[r])):
        members = groups[root]
        if len(members) == 1:
            kept.append(records[members[0]])
            continue
        ordered = sorted(members, key=lambda idx: (-sum(1 for f in fields_for_score if records[idx].get(f)), idx))
        primary = records[ordered[0]]
        primary['_order'] = min(records[idx]['_order'] for idx in members)
        for idx in sorted(members):
            if idx == ordered[0]:
                continue
            other = records[idx]
            filled = []
            for f in ('abstract', 'fulltext', 'year', 'doi', 'authors', 'venue', 'language', 'type', 'keywords', 'url'):
                if not primary.get(f) and other.get(f):
                    primary[f] = other[f]
                    filled.append(f)
            if filled and other.get('_retrieval') and not other['_retrieval'].get('failed'):
                if (primary.get('_retrieval') or {}).get('failed'):
                    primary['_retrieval'] = other['_retrieval']
                    primary['_flags'] = [fl for fl in primary.get('_flags', []) if not fl.startswith('source_error:')]
            primary['_merged_ids'].append(other['id'])
            if other.get('_provided'):
                for stage, pe in other['_provided'].items():
                    primary['_provided'].setdefault(stage, pe)
            reason = dup_reason.get(idx, 'duplicate_group')
            duplicates.append({'id': other['id'], 'merged_into': primary['id'], 'reason': reason,
                               'match_basis': 'doi' if reason.startswith('same_doi') else 'title',
                               'merged_fields': filled, 'title': other.get('title', '')})
        _refresh_derived(primary)
        kept.append(primary)
    kept.sort(key=lambda r: r['_order'])
    duplicates.sort(key=lambda d: [r['id'] for r in records].index(d['id']) if d['id'] in [r['id'] for r in records] else 0)
    return kept, duplicates, possible


YEAR_RANGE_RE = re.compile(r'((?:19|20)\d{2})\s*(?:-|\u2013|\u2014|~|to|through|\u81f3|\u5230)\s*((?:19|20)\d{2})', re.I)
LANG_WORDS = [('english', 'en'), ('\u82f1\u6587', 'en'), ('\u82f1\u8bed', 'en'), ('chinese', 'zh'), ('\u4e2d\u6587', 'zh'), ('\u6c49\u8bed', 'zh'), ('german', 'de'), ('\u5fb7\u8bed', 'de'), ('french', 'fr'), ('\u6cd5\u8bed', 'fr'), ('spanish', 'es'), ('\u897f\u73ed\u7259\u8bed', 'es'), ('japanese', 'ja'), ('\u65e5\u8bed', 'ja')]


def _ckey(key):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]', '', str(key).lower())


_RULE_FIELD_SYNONYMS = {
    'publication_year': 'year', 'pub_year': 'year', 'published_year': 'year', 'published': 'year',
    'year_published': 'year', 'date': 'year', '发表年份': 'year', '年份': 'year',
    'lang': 'language', 'language_code': 'language', 'languages': 'language', '语言': 'language',
    'study_type': 'type', 'study_design': 'type', 'design': 'type', 'publication_type': 'type',
    'doc_type': 'type', 'article_type': 'type', '研究类型': 'type', '类型': 'type',
    'full_text': 'has_fulltext', 'fulltext_available': 'has_fulltext', 'full_text_available': 'has_fulltext',
    'has_full_text': 'has_fulltext', '全文': 'has_fulltext',
    'keyword': 'keywords', 'title_or_abstract': 'title_abstract', 'titleabstract': 'title_abstract',
    'text': 'any_text', 'full_text_body': 'fulltext',
}
_RULE_OP_SYNONYMS = {
    '≥': 'gte', '>=': 'gte', 'gte': 'gte', 'at_least': 'gte', 'min': 'gte', 'no_less_than': 'gte',
    '>': 'gt', 'gt': 'gt', 'after': 'gt', 'newer_than': 'gt',
    '≤': 'lte', '<=': 'lte', 'lte': 'lte', 'at_most': 'lte', 'max': 'lte', 'no_more_than': 'lte',
    '<': 'lt', 'lt': 'lt', 'before': 'lt', 'older_than': 'lt',
    '==': 'eq', '=': 'eq', 'eq': 'eq', 'equals': 'eq', 'equal': 'eq', 'is': 'eq',
    '!=': 'ne', '<>': 'ne', 'ne': 'ne', 'not_equal': 'ne', 'is_not': 'ne',
    'in': 'in', 'one_of': 'in', 'is_one_of': 'in',
    'not_in': 'not_in', 'nin': 'not_in', 'not_one_of': 'not_in',
    'between': 'between', 'within': 'between', 'inside': 'between', 'in_range': 'between',
    'outside': 'outside', 'not_between': 'outside', 'outside_range': 'outside',
    'contains': 'contains_any', 'contains_any': 'contains_any', 'any_of': 'contains_any', 'includes': 'contains_any', 'has': 'contains_any',
    'contains_all': 'contains_all', 'all_of': 'contains_all',
    'not_contains': 'not_contains_any', 'not_contains_any': 'not_contains_any', 'excludes': 'not_contains_any',
    'exists': 'exists', 'present': 'exists', 'missing': 'missing', 'absent': 'missing', 'is_missing': 'missing',
}


def _norm_rule(rule):
    if not isinstance(rule, dict):
        return None
    raw_field = rule.get('field') or rule.get('dimension') or rule.get('key') or rule.get('variable') or rule.get('attribute')
    field = clean_text(raw_field, False).lower().replace(' ', '_').replace('-', '_')
    field = _RULE_FIELD_SYNONYMS.get(field, field)
    raw_op = rule.get('op') if rule.get('op') is not None else (rule.get('operator') if rule.get('operator') is not None else rule.get('comparison'))
    op = clean_text(raw_op, False).lower().strip().replace(' ', '_')
    op = _RULE_OP_SYNONYMS.get(op, op)
    value = rule.get('value') if 'value' in rule else (rule.get('values') if 'values' in rule else rule.get('threshold'))
    if field == 'year' and isinstance(value, str):
        m = YEAR_RANGE_RE.search(value)
        if m:
            value = [int(m.group(1)), int(m.group(2))]
        else:
            ys = re.findall(r'(?:19|20)\d{2}', value)
            if len(ys) == 1:
                value = int(ys[0])
            elif len(ys) >= 2:
                value = [int(ys[0]), int(ys[-1])]
    if field in ('language', 'type') and isinstance(value, str):
        value = [value]
    if field == 'has_fulltext' and isinstance(value, str):
        value = value.strip().lower() in ('true', 'yes', '1', 'required', 'available', 'must', 'must_have')
    if field and op:
        return {'field': field, 'op': op, 'value': value}
    return None


_CRIT_META_KEYS = {'clause', 'text', 'description', 'criterion', 'statement', 'definition', 'requirement', 'rule', 'rules', 'id', 'code', 'criterionid', 'key', 'type', 'kind', 'ruletype', 'category', 'priority', 'stage'}


def _crit_item(value, default_type=None):
    if isinstance(value, dict):
        typ = clean_text(value.get('type') or value.get('kind') or value.get('rule_type') or value.get('category') or default_type, False).lower()
        cid = clean_text(value.get('id') or value.get('code') or value.get('criterion_id') or value.get('key'), False)
        if typ not in ('include', 'exclude'):
            typ = 'exclude' if cid.upper().startswith('E') else (default_type or 'include')
        clause = clean_text(value.get('clause') or value.get('text') or value.get('description') or value.get('criterion') or value.get('statement') or value.get('definition') or value.get('requirement') or value.get('label'), False)
        raw_rule = value.get('rule') if value.get('rule') is not None else (value.get('rules') if value.get('rules') is not None else value.get('rule_spec'))
        if raw_rule is None and isinstance(value.get('condition'), dict):
            raw_rule = value.get('condition')
        rules = []
        if isinstance(raw_rule, dict):
            nr = _norm_rule(raw_rule)
            if nr:
                rules.append(nr)
        elif isinstance(raw_rule, list):
            for r in raw_rule:
                nr = _norm_rule(r)
                if nr:
                    rules.append(nr)
        return {'id': cid, 'type': typ, 'clause': clause, 'rule': (rules or None),
                'priority': value.get('priority'), 'stage': value.get('stage')}
    return {'id': '', 'type': default_type or 'include', 'clause': clean_text(value, False), 'rule': None,
            'priority': None, 'stage': None}


def _normalize_explicit_criteria(raw, default_type):
    out = []
    if raw is None:
        return out
    if isinstance(raw, dict):
        lower_map = {_ckey(k): k for k in raw}
        label_map = (('include', 'include'), ('inclusion', 'include'), ('includecriteria', 'include'), ('inclusioncriteria', 'include'),
                     ('exclude', 'exclude'), ('exclusion', 'exclude'), ('excludecriteria', 'exclude'), ('exclusioncriteria', 'exclude'))
        if any(lbl in lower_map for lbl, _ in label_map):
            for lbl, typ in label_map:
                if lbl not in lower_map:
                    continue
                v = raw[lower_map[lbl]]
                if isinstance(v, dict) and not (set(_ckey(x) for x in v.keys()) & _CRIT_META_KEYS):
                    for kk, vv in v.items():
                        vals = vv if isinstance(vv, list) else [vv]
                        for item in vals:
                            it = _crit_item(item, typ)
                            if not it['id']:
                                it['id'] = clean_text(kk, False)
                            out.append(it)
                else:
                    vals = v if isinstance(v, list) else [v]
                    for item in vals:
                        out.append(_crit_item(item, typ))
        elif isinstance(raw.get('rule'), (dict, list)) or 'clause' in raw or 'rules' in raw:
            out.append(_crit_item(raw, default_type))
        else:
            for k, v in raw.items():
                kl = str(k).lower()
                typ = 'exclude' if kl.startswith('ex') else ('include' if kl.startswith('in') else (default_type or 'include'))
                vals = v if isinstance(v, list) else [v]
                for item in vals:
                    it = _crit_item(item, typ)
                    if not it['id']:
                        it['id'] = clean_text(k, False)
                    out.append(it)
    elif isinstance(raw, list):
        for v in raw:
            out.append(_crit_item(v, default_type))
    return out


def _year_rule(text, typ):
    m = YEAR_RANGE_RE.search(text)
    if m:
        lo, hi = sorted([int(m.group(1)), int(m.group(2))])
        return {'field': 'year', 'op': ('outside' if typ == 'exclude' else 'between'), 'value': [lo, hi]}
    low = text.lower()
    m = re.search(r'(?:since|from|after|>=|\u2265|\u81ea|\u4ece)\s*((?:19|20)\d{2})', low)
    if m:
        y = int(m.group(1))
        after = 'after' in m.group(0)
        if typ == 'exclude':
            return {'field': 'year', 'op': ('lte' if after else 'lt'), 'value': y}
        return {'field': 'year', 'op': ('gt' if after else 'gte'), 'value': y}
    m = re.search(r'(?:until|before|prior to|<=|\u2264|\u622a\u81f3|\u65e9\u4e8e)\s*((?:19|20)\d{2})', low)
    if m:
        y = int(m.group(1))
        before = ('before' in m.group(0)) or ('prior' in m.group(0)) or ('\u65e9\u4e8e' in m.group(0))
        if typ == 'exclude':
            return {'field': 'year', 'op': ('lt' if before else 'gt'), 'value': y}
        return {'field': 'year', 'op': ('lt' if before else 'lte'), 'value': y}
    return None


def _lang_rule(text, typ):
    low = text.lower()
    langs = []
    for word, code in LANG_WORDS:
        if word in low and code not in langs:
            langs.append(code)
    if not langs:
        return None
    non = bool(re.search(r'non[- ]?(english|chinese|german|french|spanish|japanese)', low)) or ('\u975e\u82f1\u6587' in text) or ('\u975e\u4e2d\u6587' in text)
    if typ == 'include':
        return {'field': 'language', 'op': 'in', 'value': langs}
    if non:
        return {'field': 'language', 'op': 'not_in', 'value': langs}
    return {'field': 'language', 'op': 'in', 'value': langs}


def _fulltext_rule(text, typ):
    low = text.lower()
    if 'full text' in low or 'full-text' in low or '\u5168\u6587' in text:
        if any(k in low for k in ('available', 'required', 'must', 'obtain', '\u53ef\u5f97', '\u83b7\u53d6', '\u5fc5\u987b')) or '\u5168\u6587\u4e0d\u53ef\u5f97' in text:
            if typ == 'exclude':
                return {'field': 'has_fulltext', 'op': 'eq', 'value': False}
            return {'field': 'has_fulltext', 'op': 'eq', 'value': True}
    return None


_QUESTION_STOP = set('''what which whether does did how why when where who whom whose will would could should may might can about among between within during across after before under over into onto from without versus vs compared comparison compare effect effects impact impacts influence influences affect affects association associations relationship relationships literature review reviews evidence research studies study systematic article articles paper papers source sources finding findings result results outcome outcomes population intervention context question questions problem evaluate evaluating assessment role roles using used use based report reports reported data analysis'''.split())


def _term_variants(t):
    vs = [t]
    for suf in ('ing', 'ed', 'es', 's'):
        if t.endswith(suf) and len(t) - len(suf) >= 4:
            vs.append(t[:-len(suf)])
    return vs


def _question_terms(question):
    q = clean_text(question, False)
    if not q:
        return []
    terms = []
    if has_cjk(q):
        chunks = re.split(r'[，。；：、！？\s（）()\[\]“”]+', q)
        lead = re.compile(r'^(是否在|是否对|是否|对于|关于|如何|哪些|什么|能否|以及|和|与|及|对|在)')
        for c in chunks:
            c2 = lead.sub('', c).strip()
            if 2 <= len(c2) <= 12 and c2 not in terms:
                terms.append(c2)
        return terms[:8]
    for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", q):
        lw = w.lower()
        if lw in _QUESTION_STOP or len(lw) < 4 or lw in terms:
            continue
        terms.append(lw)
        if len(terms) >= 10:
            break
    return terms


def build_criteria(scope, question):
    raw = []
    for key, typ in (('exclusion_criteria', 'exclude'), ('exclude_criteria', 'exclude'), ('exclusions', 'exclude'),
                     ('inclusion_criteria', 'include'), ('include_criteria', 'include'), ('inclusions', 'include'),
                     ('criteria', None), ('eligibility_criteria', None), ('eligibility', None)):
        if scope.get(key) is not None:
            raw.extend(_normalize_explicit_criteria(scope[key], typ))
    criteria = []
    unchecked = []
    seen = set()
    for i, item in enumerate(raw):
        typ = item.get('type') or 'include'
        clause = clean_text(item.get('clause'), False)
        cid = clean_text(item.get('id'), False) or (('E' if typ == 'exclude' else 'I') + str(i + 1).zfill(2))
        if cid in seen:
            cid = cid + '-b'
        seen.add(cid)
        rule = item.get('rule')
        rules = []
        if isinstance(rule, dict) and rule.get('field') and rule.get('op'):
            rules = [rule]
        elif isinstance(rule, list):
            rules = [r for r in rule if isinstance(r, dict) and r.get('field') and r.get('op')]
        if not rules and clause:
            parsed = [r for r in (_year_rule(clause, typ), _lang_rule(clause, typ), _fulltext_rule(clause, typ)) if r]
            if parsed:
                rules = parsed
            else:
                unchecked.append({'id': cid, 'type': typ, 'clause': clause, 'reason': 'not_machine_checkable',
                                  'handling': 'Carried verbatim into the protocol; the agent must judge records against this clause and record decisions as overrides with evidence.'})
        if rules:
            criteria.append({'id': cid, 'type': typ, 'clause': clause or (typ + ' rule from case scope'),
                             'rules': rules, 'priority': int(item.get('priority') or (10 if typ == 'exclude' else 50)),
                             'source': 'case', 'stage': item.get('stage')})
        elif not clause:
            unchecked.append({'id': cid, 'type': typ, 'clause': '', 'reason': 'empty_clause', 'handling': 'Ignored empty criterion.'})
    derived = []
    ymin, ymax = scope.get('year_min'), scope.get('year_max')
    if ymin is not None or ymax is not None:
        derived.append({'id': 'D-year', 'type': 'exclude', 'clause': 'Publication year outside scope range',
                        'rules': [{'field': 'year', 'op': 'outside', 'value': [ymin if ymin is not None else 1800, ymax if ymax is not None else 2100]}],
                        'priority': 20, 'source': 'scope_fields', 'stage': 'title_abstract'})
    lang = scope.get('language') or []
    if lang:
        derived.append({'id': 'D-lang', 'type': 'exclude', 'clause': 'Language outside allowed scope',
                        'rules': [{'field': 'language', 'op': 'not_in', 'value': lang}], 'priority': 21, 'source': 'scope_fields', 'stage': 'title_abstract'})
    types = scope.get('study_types') or []
    if types:
        derived.append({'id': 'D-type', 'type': 'exclude', 'clause': 'Study type outside allowed scope',
                        'rules': [{'field': 'type', 'op': 'not_in', 'value': types}], 'priority': 22, 'source': 'scope_fields', 'stage': 'title_abstract'})
    if scope.get('fulltext_required'):
        derived.append({'id': 'D-fulltext', 'type': 'exclude', 'clause': 'Full text unavailable',
                        'rules': [{'field': 'has_fulltext', 'op': 'eq', 'value': False}], 'priority': 23, 'source': 'scope_fields', 'stage': 'fulltext'})
    topic_terms = scope.get('topic_terms') or []
    has_text_rules = any(r.get('field') in ('searchable', 'title', 'abstract', 'title_abstract', 'any_text', 'keywords')
                         for c in criteria + derived for r in c['rules'])
    if topic_terms and not has_text_rules:
        derived.append({'id': 'D-topic', 'type': 'exclude', 'clause': 'No overlap with research-question topic terms (derived filter; review manually)',
                        'rules': [{'field': 'searchable', 'op': 'not_contains_any', 'value': topic_terms}], 'priority': 90, 'source': 'derived_topic_filter', 'stage': 'title_abstract'})
    elif not topic_terms and not has_text_rules and question and unchecked:
        qterms = _question_terms(question)
        if len(qterms) >= 2:
            derived.append({'id': 'D-question-topics', 'type': 'exclude',
                            'clause': 'No overlap with question terms derived automatically from the research question (no machine-checkable topical rule was supplied; review manually)',
                            'rules': [{'field': 'searchable', 'op': 'not_contains_any_variants', 'value': qterms}],
                            'priority': 90, 'source': 'derived_question_terms', 'stage': 'title_abstract'})
    criteria_all = sorted(criteria + derived, key=lambda c: (0 if c['type'] == 'exclude' else 1, c['priority'], c['id']))
    inventory = []
    for c in criteria_all:
        inventory.append({'id': c['id'], 'type': c['type'], 'clause': c.get('clause') or '',
                          'machine_checkable': True, 'stage': _criterion_stage(c),
                          'source': c.get('source') or 'case', 'rules': c.get('rules') or []})
    for u in unchecked:
        inventory.append({'id': u.get('id'), 'type': u.get('type') or '', 'clause': u.get('clause') or '',
                          'machine_checkable': False, 'stage': None, 'source': 'case', 'rules': [],
                          'reason': u.get('reason') or '', 'handling': u.get('handling') or ''})
    return {'criteria': criteria_all, 'explicit_count': len(criteria), 'derived_count': len(derived), 'unchecked_clauses': unchecked,
            'inventory': inventory,
            'version': sha16(json.dumps(criteria_all, ensure_ascii=False, sort_keys=True)),
            'priority_policy': 'Exclusion criteria are evaluated first, in ascending (priority, id) order; the first triggered exclusion becomes the recorded reason. Inclusion criteria are evaluated next. Missing metadata never silently excludes: it yields an uncertain decision unless another rule decides.'}


def evaluate_rule(rule, rec):
    field = rule.get('field')
    op = rule.get('op')
    value = rule.get('value')
    if field == 'year':
        y = rec.get('year')
        if y is None:
            return None
        try:
            if op == 'outside':
                lo, hi = (value or [1800, 2100])[:2]
                return not (lo <= y <= hi)
            if op == 'between':
                lo, hi = value
                return lo <= y <= hi
            if op == 'gte': return y >= value
            if op == 'lte': return y <= value
            if op == 'gt': return y > value
            if op == 'lt': return y < value
            if op == 'eq': return y == value
            if op == 'ne': return y != value
            if op == 'in': return y in (value or [])
            if op == 'not_in': return y not in (value or [])
        except TypeError:
            return None
        return None
    if field == 'language':
        lang = rec.get('language')
        if not lang:
            return None
        vals = value if isinstance(value, list) else [value]
        vals = [norm_lang(v) for v in vals]
        if op == 'in': return lang in vals
        if op == 'not_in': return lang not in vals
        if op == 'eq': return lang == norm_lang(value)
        if op == 'ne': return lang != norm_lang(value)
        return None
    if field == 'type':
        t = rec.get('type_norm') or rec.get('_inferred_type')
        if not t:
            return None
        vals = value if isinstance(value, list) else [value]
        if op in ('in', 'not_in'):
            m = type_matches(t, vals)
            if m is None:
                return None
            return m if op == 'in' else (not m)
        if op == 'eq': return t == norm_type(value)
        if op == 'ne': return t != norm_type(value)
        if op == 'contains_any':
            return any(clean_text(v, False).lower() in t for v in vals)
        if op == 'not_contains_any':
            return not any(clean_text(v, False).lower() in t for v in vals)
        return None
    if field == 'has_fulltext':
        if op == 'eq': return bool(rec.get('has_fulltext')) == bool(value)
        if op == 'ne': return bool(rec.get('has_fulltext')) != bool(value)
        return None
    if field in ('title', 'abstract', 'fulltext', 'keywords', 'searchable', 'title_abstract', 'any_text'):
        if field == 'searchable':
            text = (rec.get('title') or '') + ' ' + (rec.get('abstract') or '') + ' ' + (rec.get('keywords') or '')
        elif field == 'title_abstract':
            text = (rec.get('title') or '') + ' ' + (rec.get('abstract') or '')
        elif field == 'any_text':
            text = (rec.get('title') or '') + ' ' + (rec.get('abstract') or '') + ' ' + (rec.get('keywords') or '') + ' ' + (rec.get('fulltext') or '')
        else:
            text = rec.get(field) or ''
        low = clean_text(text, False).lower()
        if not low:
            return None
        vals = value if isinstance(value, list) else [value]
        vals = [clean_text(v, False).lower() for v in vals if clean_text(v, False)]
        if op == 'contains_any':
            return any(v in low for v in vals) if vals else None
        if op == 'contains_all':
            return all(v in low for v in vals) if vals else None
        if op == 'not_contains_any':
            return not any(v in low for v in vals) if vals else None
        if op == 'not_contains_any_variants':
            return (not any(any(v in low for v in _term_variants(t)) for t in vals)) if vals else None
        if op == 'regex':
            try:
                return re.search(value if isinstance(value, str) else '', low, re.I) is not None
            except re.error:
                return None
        if op == 'eq': return low == clean_text(value, False).lower()
        if op == 'ne': return low != clean_text(value, False).lower()
        if op == 'exists': return bool(low)
        if op == 'missing': return not low
        return None
    raw = rec.get(field)
    if raw is None:
        raw = (rec.get('extra') or {}).get(field)
    if raw is None:
        return None
    s = clean_text(raw, False).lower()
    if op == 'contains_any':
        vals = value if isinstance(value, list) else [value]
        return any(clean_text(v, False).lower() in s for v in vals)
    if op == 'not_contains_any':
        vals = value if isinstance(value, list) else [value]
        return not any(clean_text(v, False).lower() in s for v in vals)
    if op == 'eq': return s == clean_text(value, False).lower()
    if op == 'ne': return s != clean_text(value, False).lower()
    if op == 'in':
        vals = value if isinstance(value, list) else [value]
        return s in [clean_text(v, False).lower() for v in vals]
    if op == 'not_in':
        vals = value if isinstance(value, list) else [value]
        return s not in [clean_text(v, False).lower() for v in vals]
    if op == 'exists': return bool(s)
    if op == 'missing': return not s
    return None


_DERIVED_CODES = {'year': 'E4', 'language': 'E5', 'type': 'E3', 'has_fulltext': 'E6', 'searchable': 'E1',
                  'title': 'E1', 'abstract': 'E1', 'title_abstract': 'E1', 'any_text': 'E1', 'keywords': 'E1'}


def _criterion_stage(c):
    if c.get('stage') in ('title_abstract', 'fulltext'):
        return c['stage']
    for r in c.get('rules', []):
        if r.get('field') in ('fulltext', 'has_fulltext'):
            return 'fulltext'
    return 'title_abstract'


def _criterion_reason_code(c, rule):
    if c.get('source') == 'case' or c['type'] == 'include':
        return c['id']
    return _DERIVED_CODES.get(rule.get('field'), 'E9')


def _criterion_reason_text(c, rule):
    clause = c.get('clause') or ''
    detail = 'field=' + str(rule.get('field')) + ', op=' + str(rule.get('op')) + ', value=' + json.dumps(rule.get('value'), ensure_ascii=False)
    return (clause + ' [' + detail + ']') if clause else ('excluded by ' + c['id'] + ' [' + detail + ']')


def _rule_evidence(rule, rec):
    field = rule.get('field')
    if field == 'year':
        y = rec.get('year')
        return [{'field': 'year', 'locator': 'year:value', 'quote': (str(y) if y is not None else None)}]
    if field == 'language':
        return [{'field': 'language', 'locator': 'language:value', 'quote': rec.get('language') or None}]
    if field == 'type':
        return [{'field': 'type', 'locator': 'type:value', 'quote': rec.get('type_raw') or rec.get('_inferred_type') or None}]
    if field == 'has_fulltext':
        return [{'field': 'fulltext', 'locator': 'fulltext:availability', 'quote': None}]
    title = rec.get('title') or ''
    if title:
        q = title[:160]
        return [{'field': 'title', 'locator': 'title#s1[0:' + str(len(q)) + ']', 'quote': q}]
    return []


_EVIDENCE_CUE = re.compile(r'(?i)\b(results?|findings?|showed|found|suggest\w*|demonstrat\w*|conclud\w*|indicat\w*|associated|correlat\w*|improved?|increased?|decreased?|reduced?|no significant|not significant|no association|no effect)\b|结果|发现|表明|提示|结论|显著|无显著|未见|提高|降低|改善|影响')


def _checked_ids(criteria, stage):
    return [c['id'] for c in criteria if _criterion_stage(c) == stage]


def _include_evidence(rec, stage):
    texts = rec.get('_texts') or {}
    fields = ('fulltext', 'abstract', 'title') if stage == 'fulltext' else ('abstract', 'title', 'fulltext')
    for field in fields:
        text = texts.get(field) or ''
        if not text:
            continue
        if field == 'title':
            quote = text[:240]
            if quote.strip():
                return [{'field': 'title', 'locator': make_locator('title', 0, 0, len(quote), text), 'quote': quote}]
            continue
        sents = sentences(text)
        pick = None
        for s in sents:
            if _EVIDENCE_CUE.search(s['text']):
                pick = s
                break
        if pick is None and sents:
            pick = sents[0]
        if pick and pick['text'].strip():
            idx = sents.index(pick)
            return [{'field': field, 'locator': make_locator(field, idx, pick['start'], pick['end'], text), 'quote': pick['text']}]
    return []


def _eval_stage(rec, criteria, stage):
    excl = [c for c in criteria if c['type'] == 'exclude' and _criterion_stage(c) == stage]
    incl = [c for c in criteria if c['type'] == 'include' and _criterion_stage(c) == stage]
    triggered = []
    uncertain_rules = []
    passed_ids = []
    for c in excl:
        for rule in c.get('rules', []):
            res = evaluate_rule(rule, rec)
            if res is True:
                triggered.append((c, rule))
            elif res is None:
                uncertain_rules.append((c, rule))
    if triggered:
        c, rule = triggered[0]
        return {'excluded': {'reason_code': _criterion_reason_code(c, rule), 'reason': _criterion_reason_text(c, rule),
                             'rule_ids': [c['id']], 'evidence': _rule_evidence(rule, rec),
                             'criterion_ids_also_triggered': [x[0]['id'] for x in triggered[1:]]},
                'uncertain': None, 'passed_ids': [], 'uncertain_rules': [x[0]['id'] for x in uncertain_rules]}
    incl_uncertain = []
    for c in incl:
        bad = []
        unknown = []
        for rule in c.get('rules', []):
            res = evaluate_rule(rule, rec)
            if res is False:
                bad.append(rule)
            elif res is None:
                unknown.append(rule)
        if bad:
            rule = bad[0]
            return {'excluded': {'reason_code': _criterion_reason_code(c, rule),
                                 'reason': 'Does not meet inclusion criterion ' + c['id'] + ': ' + (c.get('clause') or '') + ' [' + str(rule.get('field')) + '=' + json.dumps(rule.get('value'), ensure_ascii=False) + ']',
                                 'rule_ids': [c['id']], 'evidence': _rule_evidence(rule, rec), 'criterion_ids_also_triggered': []},
                    'uncertain': None, 'passed_ids': passed_ids, 'uncertain_rules': []}
        if unknown:
            incl_uncertain.append((c, unknown[0]))
        else:
            passed_ids.append(c['id'])
    if incl_uncertain:
        c, rule = incl_uncertain[0]
        return {'excluded': None, 'uncertain': {'reason_code': 'U-metadata',
                                               'reason': 'Missing metadata to evaluate criterion ' + c['id'] + ': ' + (c.get('clause') or ''),
                                               'rule_ids': [c['id']], 'evidence': []},
                'passed_ids': passed_ids, 'uncertain_rules': [x[0]['id'] for x in uncertain_rules] + [x[0]['id'] for x in incl_uncertain]}
    if uncertain_rules:
        c, rule = uncertain_rules[0]
        return {'excluded': None, 'uncertain': {'reason_code': 'U-metadata',
                                               'reason': 'Missing metadata to evaluate exclusion criterion ' + c['id'] + ': ' + (c.get('clause') or ''),
                                               'rule_ids': [c['id']], 'evidence': []},
                'passed_ids': passed_ids, 'uncertain_rules': [c['id'] for c, _ in uncertain_rules]}
    return {'excluded': None, 'uncertain': None, 'passed_ids': passed_ids, 'uncertain_rules': []}


def _mk_dec(rec, stage, decision, reason_code, reason, source, rule_ids, evidence, caveats=None, extra=None):
    d = {'record_id': rec['id'], 'stage': stage, 'decision': decision, 'reason_code': reason_code,
         'reason': reason, 'reviewer': source, 'rule_ids': rule_ids or [], 'evidence': evidence or [],
         'caveats': caveats or []}
    if extra:
        d.update(extra)
    return d


def _get_override(overrides, rid):
    if not isinstance(overrides, dict):
        return None
    scr = overrides.get('screening')
    if not isinstance(scr, dict):
        return None
    o = scr.get(rid)
    if o is None and isinstance(scr.get('records'), dict):
        o = scr['records'].get(rid)
    if isinstance(o, dict) and clean_text(o.get('decision')):
        return o
    return None


def _validate_override(o):
    d = norm_decision(o.get('decision'))
    if not d:
        return None, 'invalid_decision'
    stage = clean_text(o.get('stage') or 'auto', False).lower()
    if stage not in ('auto', 'title_abstract', 'fulltext'):
        return None, 'invalid_stage'
    if d == 'exclude' and not (clean_text(o.get('reason_code')) and clean_text(o.get('reason'))):
        return None, 'exclude_override_requires_reason_code_and_reason'
    if not clean_text(o.get('note') or o.get('reason')):
        return None, 'override_requires_note_or_reason'
    return {'decision': d, 'stage': stage,
            'reason_code': clean_text(o.get('reason_code'), False) or ('E9' if d == 'exclude' else None),
            'reason': clean_text(o.get('reason') or o.get('note'), False),
            'note': clean_text(o.get('note'), False), 'evidence': o.get('evidence') or [],
            'reviewer': clean_text(o.get('reviewer') or 'agent', False)}, None


def _mk_override_entry(rec, stage, o):
    ev = o.get('evidence')
    if isinstance(ev, dict):
        ev = [ev]
    if not isinstance(ev, list):
        ev = []
    return {'record_id': rec['id'], 'stage': stage, 'decision': o['decision'], 'reason_code': o.get('reason_code'),
            'reason': o.get('reason'), 'reviewer': 'agent_override', 'rule_ids': [], 'evidence': ev,
            'caveats': [], 'override_note': o.get('note') or ''}


def _provided_to_entry(rec, stage, pe, prev):
    d = pe.get('decision')
    extra = {'rule_decision': prev.get('decision'), 'rule_reason_code': prev.get('reason_code')}
    if d == 'exclude':
        return _mk_dec(rec, stage, 'exclude', pe.get('reason_code') or 'E9', pe.get('reason') or 'excluded by case-provided screening decision', 'case_provided', prev.get('rule_ids', []), prev.get('evidence', []), prev.get('caveats', []), extra)
    if d == 'uncertain':
        return _mk_dec(rec, stage, 'uncertain', pe.get('reason_code') or 'U-provided', pe.get('reason') or 'uncertain in case-provided screening', 'case_provided', prev.get('rule_ids', []), prev.get('evidence', []), prev.get('caveats', []), extra)
    return _mk_dec(rec, stage, 'include', None, None, 'case_provided', prev.get('rule_ids', []), prev.get('evidence', []), prev.get('caveats', []), extra)


def screen_records(records, criteria_info, overrides):
    criteria = criteria_info['criteria']
    ta_round = []
    ft_round = []
    disagreements = []
    override_issues = []
    override_changes = []
    for rec in records:
        rid = rec['id']
        provided = rec.get('_provided') or {}
        p_ta = provided.get('title_abstract')
        p_ft = provided.get('fulltext')
        o = _get_override(overrides, rid)
        valid_o = None
        if o is not None:
            valid_o, err = _validate_override(o)
            if err:
                override_issues.append({'record_id': rid, 'issue': err, 'override': o})
        ta_eval = _eval_stage(rec, criteria, 'title_abstract')
        if ta_eval['excluded']:
            ex = ta_eval['excluded']
            ta_entry = _mk_dec(rec, 'title_abstract', 'exclude', ex['reason_code'], ex['reason'], 'rule_engine', ex['rule_ids'], ex['evidence'])
        elif ta_eval['uncertain']:
            un = ta_eval['uncertain']
            ta_entry = _mk_dec(rec, 'title_abstract', 'uncertain', un['reason_code'], un['reason'], 'rule_engine', un['rule_ids'], un['evidence'], ['missing_metadata'])
        else:
            ta_extra = {'matched_criteria': ta_eval['passed_ids'] or ['no_exclusion_triggered'],
                        'criteria_checked': _checked_ids(criteria, 'title_abstract')}
            ta_entry = _mk_dec(rec, 'title_abstract', 'include', None,
                               'No exclusion criterion triggered; all machine-checkable inclusion criteria passed at title/abstract stage',
                               'rule_engine', ta_eval['passed_ids'], _include_evidence(rec, 'title_abstract'), [], ta_extra)
        if p_ta and p_ta.get('decision'):
            if p_ta['decision'] != ta_entry['decision']:
                disagreements.append({'record_id': rid, 'stage': 'title_abstract', 'rule_decision': ta_entry['decision'], 'provided_decision': p_ta['decision'], 'resolution': 'provided_decision_applied'})
                if p_ta['decision'] != 'include' or not p_ft:
                    ta_entry = _provided_to_entry(rec, 'title_abstract', p_ta, ta_entry)
                else:
                    ta_entry = _mk_dec(rec, 'title_abstract', 'include', None, None, 'case_provided', ta_entry['rule_ids'], ta_entry['evidence'], ['ta_implied_by_provided_fulltext'], {'rule_decision': ta_entry['decision']})
        if ta_entry['decision'] != 'include' and p_ft and p_ft.get('decision'):
            disagreements.append({'record_id': rid, 'stage': 'title_abstract', 'rule_decision': ta_entry['decision'], 'provided_decision': 'include', 'resolution': 'ta_implied_by_provided_fulltext', 'detail': 'Case supplies a full-text decision for this record, so it is treated as having passed title/abstract screening.'})
            ta_entry = _mk_dec(rec, 'title_abstract', 'include', None, None, 'case_provided', ta_entry.get('rule_ids', []), ta_entry.get('evidence', []), ['ta_implied_by_provided_fulltext'], {'rule_decision': ta_entry['decision'], 'rule_reason_code': ta_entry.get('reason_code')})
        force_ft_include = False
        if valid_o:
            apply_ta = valid_o['stage'] == 'title_abstract' or (valid_o['stage'] == 'auto' and valid_o['decision'] in ('exclude', 'include', 'uncertain'))
            if apply_ta:
                if valid_o['decision'] == 'include' and valid_o['stage'] == 'auto':
                    force_ft_include = True
                want = valid_o['decision']
                if ta_entry['decision'] != want:
                    prev = ta_entry
                    new_ta = _mk_override_entry(rec, 'title_abstract', valid_o if valid_o['stage'] != 'auto' else {'decision': want, 'reason_code': valid_o.get('reason_code'), 'reason': valid_o.get('reason'), 'note': valid_o.get('note'), 'evidence': valid_o.get('evidence')})
                    new_ta['overridden_decision'] = {'decision': prev['decision'], 'source': prev['reviewer'], 'reason_code': prev.get('reason_code')}
                    ta_entry = new_ta
                    override_changes.append({'record_id': rid, 'stage': 'title_abstract', 'from': prev['decision'], 'to': want, 'reason': (valid_o.get('reason_code') + ': ' + valid_o.get('reason')) if want == 'exclude' else valid_o.get('reason')})
            elif valid_o['stage'] == 'fulltext' and valid_o['decision'] == 'include':
                if ta_entry['decision'] != 'include':
                    prev = ta_entry
                    ta_entry = _mk_override_entry(rec, 'title_abstract', {'decision': 'include', 'reason_code': None, 'reason': valid_o.get('note') or valid_o.get('reason'), 'note': valid_o.get('note') or valid_o.get('reason'), 'evidence': valid_o.get('evidence')})
                    ta_entry['caveats'] = ['ta_forced_by_fulltext_include_override']
                    ta_entry['overridden_decision'] = {'decision': prev['decision'], 'source': prev['reviewer'], 'reason_code': prev.get('reason_code')}
                    override_changes.append({'record_id': rid, 'stage': 'title_abstract', 'from': prev['decision'], 'to': 'include', 'reason': valid_o.get('note') or valid_o.get('reason')})
        ta_round.append(ta_entry)
        if ta_entry['decision'] != 'include':
            continue
        ft_eval = _eval_stage(rec, criteria, 'fulltext')
        if ft_eval['excluded']:
            ex = ft_eval['excluded']
            ft_entry = _mk_dec(rec, 'fulltext', 'exclude', ex['reason_code'], ex['reason'], 'rule_engine', ex['rule_ids'], ex['evidence'])
        elif ft_eval['uncertain']:
            un = ft_eval['uncertain']
            ft_entry = _mk_dec(rec, 'fulltext', 'uncertain', un['reason_code'], un['reason'], 'rule_engine', un['rule_ids'], un['evidence'], ['missing_metadata'])
        else:
            caveats = []
            if not rec.get('has_fulltext'):
                caveats.append('fulltext_not_available_assessed_on_abstract_and_metadata')
            carried = list(ta_eval['passed_ids'] or []) if ta_entry.get('reviewer') == 'rule_engine' else list(ta_entry.get('rule_ids') or [])
            bound = carried + [x for x in (ft_eval['passed_ids'] or []) if x not in carried]
            ft_checked = [c['id'] for c in criteria if _criterion_stage(c) in ('title_abstract', 'fulltext')]
            ft_extra = {'matched_criteria': bound or ['no_exclusion_triggered'],
                        'criteria_checked': ft_checked}
            ft_entry = _mk_dec(rec, 'fulltext', 'include', None,
                               'No exclusion criterion triggered; all machine-checkable inclusion criteria passed at full-text stage',
                               'rule_engine', bound, _include_evidence(rec, 'fulltext'), caveats, ft_extra)
        if p_ft and p_ft.get('decision'):
            if p_ft['decision'] != ft_entry['decision']:
                disagreements.append({'record_id': rid, 'stage': 'fulltext', 'rule_decision': ft_entry['decision'], 'provided_decision': p_ft['decision'], 'resolution': 'provided_decision_applied'})
                ft_entry = _provided_to_entry(rec, 'fulltext', p_ft, ft_entry)
        if valid_o and (valid_o['stage'] == 'fulltext' or (valid_o['stage'] == 'auto' and force_ft_include)):
            want = valid_o['decision'] if valid_o['stage'] == 'fulltext' else 'include'
            if ft_entry['decision'] != want:
                prev = ft_entry
                new_ft = _mk_override_entry(rec, 'fulltext', {'decision': want, 'reason_code': valid_o.get('reason_code') if want == 'exclude' else None, 'reason': valid_o.get('reason'), 'note': valid_o.get('note'), 'evidence': valid_o.get('evidence')})
                new_ft['overridden_decision'] = {'decision': prev['decision'], 'source': prev['reviewer'], 'reason_code': prev.get('reason_code')}
                ft_entry = new_ft
                override_changes.append({'record_id': rid, 'stage': 'fulltext', 'from': prev['decision'], 'to': want, 'reason': (valid_o.get('reason_code') + ': ' + valid_o.get('reason')) if want == 'exclude' else (valid_o.get('note') or valid_o.get('reason'))})
        ft_round.append(ft_entry)
    catalog = {}
    for c in criteria:
        code = _criterion_reason_code(c, (c.get('rules') or [{}])[0])
        ent = catalog.setdefault(code, {'code': code, 'criterion_ids': [], 'clause': c.get('clause') or '',
                                        'criterion_type': c.get('type') or '', 'stage': _criterion_stage(c)})
        ent['criterion_ids'].append(c['id'])
    for stage, entries in (('title_abstract', ta_round), ('fulltext', ft_round)):
        for d in entries:
            code = d.get('reason_code')
            if not code:
                continue
            ent = catalog.setdefault(code, {'code': code, 'criterion_ids': [], 'clause': '',
                                            'criterion_type': 'exclude' if d['decision'] == 'exclude' else '', 'stage': stage})
            if not ent.get('clause') and d['decision'] == 'exclude':
                ent['clause'] = d.get('reason') or ''
            if d.get('reviewer') != 'rule_engine' and not ent.get('origin'):
                ent['origin'] = d.get('reviewer')
    excl_reason_ids = {'title_abstract': {}, 'fulltext': {}}
    for stage, entries in (('title_abstract', ta_round), ('fulltext', ft_round)):
        for d in sorted([x for x in entries if x['decision'] == 'exclude'], key=lambda x: (x.get('reason_code') or '', x['record_id'])):
            k = d.get('reason_code') or 'unspecified'
            excl_reason_ids[stage].setdefault(k, []).append(d['record_id'])
    return {'rounds': {'title_abstract': ta_round, 'fulltext': ft_round}, 'disagreements': disagreements,
            'override_issues': override_issues, 'override_changes': override_changes,
            'reason_catalog': catalog, 'excluded_reason_ids': excl_reason_ids}


def compute_prisma(identified, duplicates, rounds, records=None):
    ta = rounds.get('title_abstract', [])
    ft = rounds.get('fulltext', [])
    ta_exc = [d for d in ta if d['decision'] == 'exclude']
    ta_unc = [d for d in ta if d['decision'] == 'uncertain']
    ta_inc = [d for d in ta if d['decision'] == 'include']
    ft_exc = [d for d in ft if d['decision'] == 'exclude']
    ft_unc = [d for d in ft if d['decision'] == 'uncertain']
    ft_inc = [d for d in ft if d['decision'] == 'include']
    counts = {
        'identified': identified,
        'duplicates_removed': len(duplicates),
        'screened': identified - len(duplicates),
        'title_abstract_excluded': len(ta_exc),
        'title_abstract_uncertain': len(ta_unc),
        'fulltext_assessed': len(ta_inc),
        'fulltext_excluded': len(ft_exc),
        'fulltext_uncertain': len(ft_unc),
        'included': len(ft_inc),
    }
    checks = [
        {'id': 'identified_minus_duplicates', 'expression': 'identified = duplicates_removed + screened', 'ok': counts['identified'] == counts['duplicates_removed'] + counts['screened']},
        {'id': 'screened_partition', 'expression': 'screened = title_abstract_excluded + title_abstract_uncertain + fulltext_assessed', 'ok': counts['screened'] == counts['title_abstract_excluded'] + counts['title_abstract_uncertain'] + counts['fulltext_assessed']},
        {'id': 'fulltext_partition', 'expression': 'fulltext_assessed = fulltext_excluded + fulltext_uncertain + included', 'ok': counts['fulltext_assessed'] == counts['fulltext_excluded'] + counts['fulltext_uncertain'] + counts['included']},
        {'id': 'round_sizes', 'expression': 'len(title_abstract_round) = screened and len(fulltext_round) = fulltext_assessed', 'ok': len(ta) == counts['screened'] and len(ft) == counts['fulltext_assessed']},
    ]

    def _ordered(entries):
        return sorted(entries, key=lambda x: ((x.get('reason_code') or ''), x['record_id']))

    def breakdown(entries):
        out = {}
        for d in _ordered(entries):
            k = d.get('reason_code') or 'unspecified'
            out[k] = out.get(k, 0) + 1
        return out

    def ids_by_reason(entries):
        out = {}
        for d in _ordered(entries):
            k = d.get('reason_code') or 'unspecified'
            out.setdefault(k, []).append(d['record_id'])
        return out

    dup_ids = sorted([d.get('id') for d in duplicates if isinstance(d, dict) and d.get('id')])
    ta_exc_ids = sorted(d['record_id'] for d in ta_exc)
    ft_exc_ids = sorted(d['record_id'] for d in ft_exc)
    ft_inc_ids = [d['record_id'] for d in ft_inc]
    missing_ids = []
    if records is not None:
        by_id = {}
        for r in records:
            if isinstance(r, dict) and r.get('id'):
                by_id[r['id']] = r
        missing_ids = sorted(d['record_id'] for d in ft if d['record_id'] in by_id and not by_id[d['record_id']].get('has_fulltext'))
    counts['excluded_reasons'] = {'title_abstract': breakdown(ta_exc), 'fulltext': breakdown(ft_exc)}
    counts['excluded_reason_ids'] = {'title_abstract': ids_by_reason(ta_exc), 'fulltext': ids_by_reason(ft_exc)}
    counts['excluded_ids'] = {'title_abstract': ta_exc_ids, 'fulltext': ft_exc_ids}
    counts['fulltext_missing'] = len(missing_ids)
    counts['fulltext_missing_ids'] = missing_ids
    counts['duplicate_ids'] = dup_ids
    counts['flow'] = [
        {'box': 'identification', 'label': 'Records identified from supplied material', 'n': counts['identified']},
        {'box': 'duplicates_removed', 'label': 'Duplicate records removed', 'n': counts['duplicates_removed'], 'ids': dup_ids},
        {'box': 'screened', 'label': 'Records screened at title/abstract', 'n': counts['screened']},
        {'box': 'title_abstract_excluded', 'label': 'Records excluded at title/abstract', 'n': counts['title_abstract_excluded'], 'ids': ta_exc_ids, 'by_reason': ids_by_reason(ta_exc)},
        {'box': 'title_abstract_uncertain', 'label': 'Records uncertain at title/abstract (not advanced)', 'n': counts['title_abstract_uncertain'], 'ids': sorted(d['record_id'] for d in ta_unc)},
        {'box': 'fulltext_assessed', 'label': 'Full-text reports assessed', 'n': counts['fulltext_assessed'], 'ids': sorted(d['record_id'] for d in ft)},
        {'box': 'fulltext_missing', 'label': 'Assessed records without full text in supplied material', 'n': len(missing_ids), 'ids': missing_ids},
        {'box': 'fulltext_excluded', 'label': 'Records excluded after full-text assessment', 'n': counts['fulltext_excluded'], 'ids': ft_exc_ids, 'by_reason': ids_by_reason(ft_exc)},
        {'box': 'fulltext_uncertain', 'label': 'Records uncertain after full-text assessment', 'n': counts['fulltext_uncertain'], 'ids': sorted(d['record_id'] for d in ft_unc)},
        {'box': 'included', 'label': 'Studies included in synthesis', 'n': counts['included'], 'ids': ft_inc_ids},
    ]
    counts['identities'] = checks
    counts['consistent'] = all(c['ok'] for c in checks)
    counts['included_ids'] = ft_inc_ids
    counts['uncertain_ids'] = [d['record_id'] for d in ta_unc] + [d['record_id'] for d in ft_unc]
    return counts
