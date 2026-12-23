"""Case loading, scope extraction, result assembly and verification for the SLR skill."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slr_util import (SlrError, clean_text, has_cjk, norm_doi, norm_lang, norm_title,
                      norm_type, parse_year, read_json, sha16, write_json)
from slr_core import (ALIASES, build_criteria, compute_prisma, deduplicate,
                      normalize_records, screen_records)
from slr_appraise import (appraise_record, build_search, build_synthesis,
                          derive_terms, detect_conflicts, detect_gaps, extract_study, load_rubric)
from slr_materials import default_search_dirs, discover_material_files, materials_summary

from slr_report import SKILL, SKILL_VERSION, TOP_KEYS, build_report, verify_result

RECORD_LIST_KEYS = [
    ('records', 100), ('corpus', 96), ('studies', 94), ('citations', 90), ('references', 88),
    ('bibliography', 86), ('papers', 84), ('articles', 82), ('literature', 80), ('entries', 76),
    ('items', 72), ('search_results', 70), ('search_records', 70), ('candidate_records', 70),
    ('documents', 50), ('sources', 44), ('files', 36), ('fulltexts', 30), ('full_texts', 30),
]
AUX_KEYS = {'sources', 'documents', 'files', 'fulltexts', 'full_texts', 'fulltext_files',
            'attachments', 'source_files', 'fulltext_files'}
_ID_KEYS = set(a.lower() for a in ALIASES['id'])
_TITLE_KEYS = set(a.lower() for a in ALIASES['title'])
_TEXT_KEYS = set(a.lower() for a in ('abstract', 'fulltext', 'full_text', 'text', 'content',
                                     'doi', 'doi_url', 'fulltext_path', 'full_text_path'))
_AUX_TARGET_KEYS = ('record_id', 'rid', 'record', 'ref_id', 'ref', 'citation_id', 'study_id', 'target_id')


def _nk(key):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]', '', str(key).lower())


def _iter_dicts(obj, path=(), depth=0, max_depth=4):
    if depth > max_depth:
        return
    if isinstance(obj, dict):
        yield path, obj
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                yield from _iter_dicts(v, path + (str(k),), depth + 1, max_depth)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, dict) and depth < 2:
                yield from _iter_dicts(v, path + (str(i),), depth + 1, max_depth)


def _iter_lists(obj, path=(), depth=0, max_depth=4):
    if depth > max_depth:
        return
    if isinstance(obj, list):
        yield path, obj
        for i, v in enumerate(obj[:20]):
            if isinstance(v, (dict, list)):
                yield from _iter_lists(v, path + (str(i),), depth + 1, max_depth)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                yield from _iter_lists(v, path + (str(k),), depth + 1, max_depth)


def _flat_keys(item):
    keys = set(str(k).lower() for k in item)
    for sub in ('metadata', 'bibliographic', 'bib', 'meta'):
        if isinstance(item.get(sub), dict):
            keys.update(str(k).lower() for k in item[sub])
    return keys


def _recordish(item):
    if not isinstance(item, dict):
        return False
    keys = _flat_keys(item)
    if 'properties' in keys or 'schema' in keys or '$schema' in keys:
        return False
    if keys & _TEXT_KEYS:
        return True
    return bool(keys & _TITLE_KEYS) and bool(keys & (_ID_KEYS | {'year', 'authors', 'author', 'venue', 'journal'}))


def _lookup_any(item, names):
    flat = dict(item)
    for sub in ('metadata', 'bibliographic', 'bib', 'meta'):
        if isinstance(item.get(sub), dict):
            for k, v in item[sub].items():
                flat.setdefault(k, v)
    lowered = {str(k).lower(): v for k, v in flat.items()}
    for n in names:
        if n in lowered and lowered[n] not in (None, ''):
            return lowered[n]
    return None


def _doc_only(item):
    if not isinstance(item, dict):
        return False
    keys = _flat_keys(item)
    if keys & {'abstract', 'authors', 'author', 'year', 'venue', 'journal', 'doi'}:
        return False
    return bool(keys & {'path', 'file', 'filename', 'file_path', 'fulltext_path', 'full_text_path', 'content',
                        'text', 'body', 'full_text', 'fulltext', 'url', 'source_file', 'material_path'})


def _merge_into(rec, aux, stats):
    skip = {'id', 'record_id', 'rid', 'ref_id', 'ref', 'record', 'index', 'target_id', 'source_id',
            'key', 'uid', 'citation_id', 'document_id', 'file_id', 'for_record', 'record_ids'}
    for k, v in aux.items():
        if str(k).lower() in skip:
            continue
        lk = str(k).lower()
        if lk in ('path', 'file', 'filename', 'file_path', 'fulltext_path', 'full_text_path', 'txt_path'):
            if not clean_text(rec.get('fulltext')) and not clean_text(rec.get('fulltext_path')):
                rec['fulltext_path'] = v
                stats['merged'] += 1
            continue
        if lk in ('content', 'text', 'body', 'full_text', 'fulltext'):
            if isinstance(v, str) and v.strip() and not clean_text(rec.get('fulltext')):
                rec['fulltext'] = v
                stats['merged'] += 1
            continue
        if lk in ('abstract', 'summary', 'snippet') and not clean_text(rec.get('abstract')):
            rec['abstract'] = v
            stats['merged'] += 1
            continue
        if lk in ('title', 'name') and not clean_text(rec.get('title')):
            rec['title'] = v
            stats['merged'] += 1
            continue
        if lk in ('doi',) and not clean_text(rec.get('doi')):
            rec['doi'] = v
            stats['merged'] += 1
            continue
        if lk in ('year', 'language', 'lang', 'authors', 'author', 'venue', 'journal', 'type', 'keywords', 'url'):
            if rec.get(k) in (None, '') and rec.get(lk) in (None, ''):
                rec[k] = v
                stats['merged'] += 1
            continue


def _aux_attach_value(rec, val, stats):
    if isinstance(val, str) and val.strip():
        if not clean_text(rec.get('fulltext')) and not clean_text(rec.get('fulltext_path')):
            rec['fulltext_path' if '\n' not in val and len(val) < 260 else 'fulltext'] = val
            stats['merged'] += 1
    elif isinstance(val, dict):
        _merge_into(rec, val, stats)
    elif isinstance(val, list):
        for sub in val:
            if isinstance(sub, str) and sub.strip():
                _aux_attach_value(rec, sub, stats)
            elif isinstance(sub, dict):
                _merge_into(rec, sub, stats)


def _merge_aux(items, raw, best_path):
    stats = {'merged': 0, 'appended': 0, 'skipped': 0}
    by_id, by_doi, by_title = {}, {}, {}
    for rec in items:
        for ak in ALIASES['id']:
            rid = _lookup_any(rec, (ak,))
            if rid not in (None, '') and not isinstance(rid, (dict, list)):
                s = str(rid).strip().lower()
                by_id.setdefault(s, rec)
                flat = re.sub(r'[^a-z0-9]+', '', s)
                if flat:
                    by_id.setdefault(flat, rec)
        d = _lookup_any(rec, ALIASES['doi'])
        if d:
            by_doi.setdefault(norm_doi(clean_text(d, False)), rec)
        t = _lookup_any(rec, ALIASES['title'])
        if t:
            by_title.setdefault(norm_title(clean_text(t, False)), rec)

    def _id_match(val):
        if val in (None, '') or isinstance(val, (dict, list)):
            return None
        s = str(val).strip().lower()
        if s in by_id:
            return by_id[s]
        flat = re.sub(r'[^a-z0-9]+', '', s)
        if flat and flat in by_id:
            return by_id[flat]
        return None

    def match(aux):
        for k in _AUX_TARGET_KEYS + ('source_id', 'source', 'key', 'uid', 'label', 'document_id', 'file_id', 'for_record'):
            hit = _id_match(_lookup_any(aux, (k,)))
            if hit is not None:
                return hit
        for ak in ALIASES['id']:
            hit = _id_match(_lookup_any(aux, (ak,)))
            if hit is not None:
                return hit
        d = _lookup_any(aux, ALIASES['doi'])
        if d:
            nd = norm_doi(clean_text(d, False))
            if nd in by_doi:
                return by_doi[nd]
        t = _lookup_any(aux, ALIASES['title'])
        if t:
            nt = norm_title(clean_text(t, False))
            if nt and nt in by_title:
                return by_title[nt]
        return None

    for path, value in _iter_dicts_and_aux(raw):
        last = _nk(path[-1]) if path else ''
        if not any(last == _nk(k) or last.endswith(_nk(k)) for k in AUX_KEYS):
            continue
        if list(path) == list(best_path):
            continue
        if isinstance(value, list):
            for aux in value:
                if isinstance(aux, dict):
                    hit = match(aux)
                    if hit is not None:
                        _merge_into(hit, aux, stats)
                    elif _recordish(aux) and not _doc_only(aux):
                        items.append(aux)
                        stats['appended'] += 1
                    else:
                        stats['skipped'] += 1
                elif isinstance(aux, str):
                    hit = by_id.get(str(aux).strip().lower())
                    if hit is not None:
                        _aux_attach_value(hit, aux, stats)
        elif isinstance(value, dict):
            for k, v in value.items():
                hit = by_id.get(str(k).strip().lower())
                if hit is None and isinstance(v, dict):
                    hit = match(v)
                    if hit is not None:
                        _merge_into(hit, v, stats)
                        continue
                if hit is not None:
                    _aux_attach_value(hit, v, stats)
    return stats


def _iter_dicts_and_aux(obj, path=(), depth=0, max_depth=4):
    """Yield (path, value) for dict/list nodes, including auxiliary containers."""
    if depth > max_depth:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = path + (str(k),)
            if isinstance(v, (dict, list)):
                yield p, v
                yield from _iter_dicts_and_aux(v, p, depth + 1, max_depth)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:30]):
            if isinstance(v, (dict, list)):
                yield from _iter_dicts_and_aux(v, path + (str(i),), depth + 1, max_depth)


def find_record_items(raw):
    """Locate the primary record list in a parsed case and merge auxiliary full-text sources."""
    if isinstance(raw, list):
        items = [x for x in raw if isinstance(x, dict)]
        info = {'found_at': [['<root list>']], 'aux': {'merged': 0, 'appended': 0}, 'candidate_lists': []}
        return items, info
    candidates = []
    for path, lst in _iter_lists(raw, max_depth=4):
        dicts = [x for x in lst if isinstance(x, dict)]
        if not dicts:
            continue
        rec_count = sum(1 for x in dicts if _recordish(x))
        if rec_count == 0 or rec_count < max(1, int(0.6 * len(dicts))):
            continue
        last_key = _nk(path[-1]) if path else ''
        score = 10
        for hint, val in RECORD_LIST_KEYS:
            hk = _nk(hint)
            if last_key == hk or (len(last_key) > 3 and hk in last_key):
                score = max(score, val)
                break
        depth_penalty = max(0, len(path) - 1) * 3
        score = score + min(rec_count, 200) - depth_penalty
        candidates.append((score, path, lst, rec_count))
    if not candidates:
        return [], {'found_at': [], 'aux': {'merged': 0, 'appended': 0}, 'candidate_lists': [], 'note': 'no_record_list_found'}
    candidates.sort(key=lambda x: (-x[0], len(x[1]), x[1]))
    _, best_path, best_list, _ = candidates[0]
    items = [x for x in best_list if isinstance(x, dict)]
    aux = _merge_aux(items, raw, best_path)
    info = {'found_at': [list(best_path)], 'aux': aux, 'candidate_lists': [list(c[1]) for c in candidates[:6]]}
    return items, info


SCOPE_CONTAINERS = ('scope', 'protocol', 'planned_protocol', 'review', 'review_scope', 'review_protocol',
                    'design', 'criteria', 'eligibility', 'task', 'case', 'input', 'meta', 'metadata',
                    'slr', 'plan', 'research_plan', 'brief', 'search_protocol', 'screening_protocol',
                    'prospective_protocol', 'methodology', 'methods', 'protocols')
SCOPE_ALIASES = {}


def _scope_alias(canon, names):
    for n in names:
        SCOPE_ALIASES[_nk(n)] = canon


_scope_alias('question', ['question', 'research_question', 'review_question', 'question_text',
                          'review_question_text', 'pico', 'picoc', 'pico_c', 'objective',
                          'research_objective', 'aim', 'review_aim', 'research_aim', 'problem',
                          'focus_question', 'research_problem', 'core_question', '研究问题', '核心问题', '综述问题'])
_scope_alias('year_min', ['year_min', 'min_year', 'start_year', 'from_year', 'year_from', 'date_from',
                          'pub_year_min', 'publication_year_min', 'earliest_year', 'year_start', '起始年份'])
_scope_alias('year_max', ['year_max', 'max_year', 'end_year', 'to_year', 'year_to', 'date_to',
                          'pub_year_max', 'publication_year_max', 'latest_year', 'year_end', '截止年份'])
_scope_alias('year_range', ['year_range', 'years', 'year_span', 'publication_years', 'date_range',
                            'time_range', 'period', 'search_period', 'time_frame', 'timeframe', '年份范围'])
_scope_alias('language', ['language', 'languages', 'lang', 'language_limit', 'language_restriction',
                          'languages_allowed', 'publication_language', 'language_filter', 'lang_restriction', '语言'])
_scope_alias('study_types', ['study_types', 'study_type', 'study_designs', 'study_design', 'designs',
                             'allowed_types', 'allowed_study_types', 'publication_types', 'publication_type',
                             'type_filter', 'study_type_filter', 'design_allowed', '研究类型'])
_scope_alias('fulltext_required', ['fulltext_required', 'require_fulltext', 'fulltext_only',
                                   'full_text_required', 'need_fulltext', 'requires_fulltext', '全文必需'])
_scope_alias('inclusion_criteria', ['inclusion_criteria', 'include_criteria', 'inclusions', 'inclusion',
                                    'include', 'eligibility_inclusion', '纳入标准'])
_scope_alias('exclusion_criteria', ['exclusion_criteria', 'exclude_criteria', 'exclusions', 'exclusion',
                                    'exclude', 'eligibility_exclusion', '排除标准'])
_scope_alias('criteria', ['criteria', 'eligibility_criteria', 'eligibility', 'screening_criteria',
                          'selection_criteria', 'selection_rules', '纳排标准'])
_scope_alias('search_queries', ['search_queries', 'queries', 'search_strings', 'search_query',
                                'query_strings', 'search_terms_query', '检索式'])
_scope_alias('search_strategy', ['search_strategy', 'search_plan', '检索策略'])
_scope_alias('databases', ['databases', 'database', 'info_sources', 'information_sources',
                           'sources_databases', 'bibliographic_databases', 'data_sources', '数据库'])
_scope_alias('topic_terms', ['topic_terms', 'keywords', 'terms', 'search_terms', 'concepts', 'pico_terms',
                             'vocabulary', 'controlled_terms', 'topic_keywords', 'concept_terms', '主题词'])
_scope_alias('search_strategy', ['search_protocol', 'search_plan_text', 'search_methods', 'search_approach'])
_scope_alias('protocol_text', ['protocol_text', 'prospective_protocol', 'prospective_protocol_text',
                               'screening_protocol_text', 'screening_procedure', 'screening_notes',
                               'selection_procedure', 'review_protocol_text', 'screening_protocol_description',
                               'protocol_description', 'prospective_screening_protocol_text',
                               '筛选流程说明', '筛选方案说明'])
_scope_alias('criteria', ['screening_protocol', 'prospective_screening_protocol', 'eligibility_protocol',
                          'eligibility_rules', 'selection_protocol', 'inclusion_exclusion_rules',
                          '筛选方案', '纳排方案说明'])
_scope_alias('inclusion_criteria', ['include_rules', 'inclusion_rules', 'inclusion_rule', '纳入规则'])
_scope_alias('exclusion_criteria', ['exclude_rules', 'exclusion_rules', 'exclusion_rule', '排除规则'])
_scope_alias('topic_terms', ['query_terms', 'search_vocabulary', 'search_keywords', 'search_concepts', '检索词', '关键词'])
_scope_alias('databases', ['information_source', 'bibliographic_sources', '检索数据库'])
_scope_alias('year_range', ['date_limits', 'publication_period', 'years_covered', 'time_period',
                            'publication_window', '年份'])
_scope_alias('fulltext_required', ['full_text_availability', 'fulltext_availability', 'require_full_text',
                                   'fulltext_must_be_available', '全文要求'])
_scope_alias('study_types', ['eligible_designs', 'eligible_study_types', 'allowed_designs', '纳入研究类型'])
_scope_alias('population', ['population', 'participants', 'population_description', 'study_population',
                            'target_population', 'population_studies', '研究对象', '研究人群', '人群'])
_scope_alias('intervention', ['intervention', 'interventions', 'exposure', 'exposures', 'intervention_exposure',
                              '干预', '干预措施', '暴露'])
_scope_alias('comparison', ['comparison', 'comparator', 'comparators', 'control', 'control_group', '对照', '对照措施'])
_scope_alias('outcome', ['outcome', 'outcomes', 'outcome_measures', 'outcome_measure', 'endpoints',
                         'primary_outcome', '结局', '结局指标'])
_scope_alias('context', ['context', 'setting', 'settings', 'environment', '研究情境', '情境', '背景'])
_CRITERIA_KEYS = ('inclusion_criteria', 'exclusion_criteria', 'criteria')


def _to_bool(v):
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    s = clean_text(v, False).lower()
    if s in ('true', 'yes', '1', 'required', 'require', 'must', '是', '需要', '必须'):
        return True
    if s in ('false', 'no', '0', 'optional', 'not_required', '否', '不需要'):
        return False
    return None


def _norm_langs(v):
    if v is None:
        return None
    raw = []
    if isinstance(v, str):
        parts = re.split(r'[,;/\u3001\uff0c]|\band\b|\u548c', v)
        raw = [p for p in parts if p.strip()]
    elif isinstance(v, list):
        raw = [x for x in v if x is not None]
    elif isinstance(v, dict):
        raw = [k for k, x in v.items() if x]
    out = []
    for x in raw:
        s = clean_text(x, False)
        if not s:
            continue
        code = norm_lang(s)
        for token in re.split(r'\s+', s):
            tk = norm_lang(token)
            if tk and tk not in out and _is_lang_code(tk):
                code = tk
        if code and code not in out:
            out.append(code)
    return out


def _is_lang_code(code):
    return bool(re.fullmatch(r'[a-z]{2}', code or ''))


def _str_list(v, split_words=False):
    if v is None:
        return None
    if isinstance(v, str):
        if split_words:
            return [p.strip() for p in re.split(r'[;,\uff0c\u3001]|\band\b', v) if p.strip()]
        return [v.strip()] if v.strip() else []
    if isinstance(v, dict):
        return [clean_text(k, False) for k, x in v.items() if x and clean_text(k, False)]
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, str) and x.strip():
                out.append(x.strip())
            elif isinstance(x, dict):
                nm = x.get('name') or x.get('term') or x.get('label') or x.get('id')
                if nm:
                    out.append(clean_text(nm, False))
        return out
    return [clean_text(v, False)] if clean_text(v, False) else []


def _format_pico(d):
    parts = []
    for k, v in d.items():
        val = clean_text(v, False) if not isinstance(v, (list, dict)) else '; '.join(_str_list(v, True) or [])
        if val:
            parts.append(str(k).strip() + ': ' + val)
    return ' | '.join(parts)


def _parse_year_range(v):
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) >= 2:
        lo, hi = parse_year(v[0]), parse_year(v[-1])
        if lo and hi and lo <= hi:
            return [lo, hi]
        return None
    if isinstance(v, dict):
        lo = parse_year(v.get('from') or v.get('start') or v.get('min') or v.get('year_min'))
        hi = parse_year(v.get('to') or v.get('end') or v.get('max') or v.get('year_max'))
        if lo or hi:
            return [lo if lo is not None else 1800, hi if hi is not None else 2100]
        return None
    s = clean_text(v, False)
    m = re.search(r'((?:19|20)\d{2})\s*(?:-|\u2013|\u2014|~|to|through|\u81f3|\u5230)\s*((?:19|20)\d{2})', s, re.I)
    if m:
        lo, hi = sorted([int(m.group(1)), int(m.group(2))])
        return [lo, hi]
    ys = re.findall(r'(?:19|20)\d{2}', s)
    if len(ys) >= 2:
        lo, hi = sorted([int(ys[0]), int(ys[-1])])
        return [lo, hi]
    if len(ys) == 1 and re.search(r'(since|after|\u81ea|\u4ece)', s, re.I):
        return [int(ys[0]), 2100]
    if len(ys) == 1 and re.search(r'(until|before|\u622a\u81f3|\u65e9\u4e8e)', s, re.I):
        return [1800, int(ys[0])]
    return None


def _add_unique(scope, key, items):
    cur = scope.setdefault(key, [])
    for it in items or []:
        if it not in cur:
            cur.append(it)


def _norm_query_items(v):
    out = []
    if v is None:
        return out
    if isinstance(v, str):
        if v.strip():
            out.append(v.strip())
    elif isinstance(v, dict):
        q = (v.get('query') or v.get('string') or v.get('search') or v.get('expression')
             or v.get('query_string') or v.get('search_string') or v.get('boolean') or v.get('search_expression'))
        if q:
            out.append(v)
        elif isinstance(v.get('queries'), list):
            for x in v['queries']:
                out.extend(_norm_query_items(x))
        else:
            for db, q in v.items():
                if isinstance(q, str) and q.strip():
                    out.append({'database': str(db), 'query': q.strip()})
                elif isinstance(q, list):
                    for x in q:
                        out.extend(_norm_query_items({**x, 'database': str(db)} if isinstance(x, dict) else {'database': str(db), 'query': str(x)}))
    elif isinstance(v, list):
        for x in v:
            out.extend(_norm_query_items(x))
    return out


def _scan_protocol_text(scope, text):
    t = clean_text(text, False)
    if not t:
        return
    if scope.get('year_min') is None and scope.get('year_max') is None and not scope.get('year_range'):
        r = re.search(r'(?:between\s+)?((?:19|20)\d{2})\s*(?:-|–|—|~|to|through|and|至|到)\s*((?:19|20)\d{2})', t, re.I)
        if r:
            lo, hi = int(r.group(1)), int(r.group(2))
            if lo <= hi:
                scope['year_min'], scope['year_max'] = lo, hi
                scope['year_range'] = [lo, hi]
    if not scope.get('language'):
        if re.search(r'\benglish[- ]only\b|\bonly\s+english\b|仅(?:限)?英(?:文|语)|只纳入英(?:文|语)', t, re.I):
            scope['language'] = ['en']
        elif re.search(r'\bchinese[- ]only\b|\bonly\s+chinese\b|仅(?:限)?中文|只纳入中文', t, re.I):
            scope['language'] = ['zh']
    if scope.get('fulltext_required') is None:
        if re.search(r'full[- ]?texts?\s+(?:must\s+be|is\s+required|required|available)|requires?\s+full[- ]?text|full[- ]?text\s+availability|全文(?:必须|必需|需|要求|可得)', t, re.I):
            scope['fulltext_required'] = True
    if not scope.get('study_types'):
        if re.search(r'\b(?:randomi[sz]ed controlled trials?|rcts?)\s+only\b|\bonly\s+(?:randomi[sz]ed controlled trials?|rcts?)\b|仅(?:限)?随机对照', t, re.I):
            scope['study_types'] = ['rct']
        elif re.search(r'\bcohort studies?\s+only\b|\bonly\s+cohort studies?\b|仅(?:限)?队列研究', t, re.I):
            scope['study_types'] = ['cohort']


def _assign_scope(scope, canon, v, notes):
    if v is None or v == '':
        return
    if canon == 'question':
        if isinstance(v, dict):
            v = _format_pico(v)
        s = clean_text(v, False)
        if s:
            scope['question'] = s[:2000]
    elif canon == 'year_range':
        r = _parse_year_range(v)
        if r:
            scope['year_range'] = r
            scope.setdefault('year_min', r[0])
            scope.setdefault('year_max', r[1])
            if scope.get('year_min') is None:
                scope['year_min'] = r[0]
            if scope.get('year_max') is None:
                scope['year_max'] = r[1]
        else:
            notes.append({'field': 'year_range', 'value': clean_text(v, False), 'note': 'could not parse year range'})
    elif canon in ('year_min', 'year_max'):
        y = parse_year(v)
        if y:
            scope[canon] = y
        else:
            notes.append({'field': canon, 'value': clean_text(v, False), 'note': 'could not parse year'})
    elif canon == 'language':
        langs = _norm_langs(v)
        if langs:
            scope['language'] = langs
    elif canon == 'study_types':
        vals = _str_list(v, split_words=True)
        if vals:
            scope['study_types'] = vals
    elif canon == 'fulltext_required':
        b = _to_bool(v)
        if b is not None:
            scope['fulltext_required'] = b
    elif canon in _CRITERIA_KEYS:
        if isinstance(v, list):
            _add_unique(scope, canon, [x for x in v if x not in (None, '')])
        elif isinstance(v, dict):
            if any(_nk(k) in ('inclusion', 'inclusioncriteria', 'inclusions') for k in v):
                for k, x in v.items():
                    c2 = SCOPE_ALIASES.get(_nk(k))
                    if c2 in _CRITERIA_KEYS:
                        _assign_scope(scope, c2, x, notes)
            else:
                _add_unique(scope, canon, [v])
        else:
            s = clean_text(v, False)
            if s:
                _add_unique(scope, canon, [s])
    elif canon in ('search_queries', 'search_strategy'):
        items = _norm_query_items(v)
        if items:
            _add_unique(scope, 'search_queries', items)
    elif canon == 'databases':
        vals = _str_list(v, split_words=True)
        if vals:
            _add_unique(scope, 'databases', vals)
    elif canon == 'topic_terms':
        vals = _str_list(v, split_words=True)
        if vals:
            _add_unique(scope, 'topic_terms', vals)
    elif canon == 'protocol_text':
        s = clean_text(v, False)
        if s:
            _add_unique(scope, 'protocol_text', [s])
            _scan_protocol_text(scope, s)
    elif canon in ('population', 'intervention', 'comparison', 'outcome', 'context'):
        if isinstance(v, dict):
            parts = []
            for kk, vv in v.items():
                s2 = clean_text(vv, False)
                if s2:
                    parts.append(str(kk) + ': ' + s2[:120])
            s = '; '.join(parts)
        elif isinstance(v, (list, tuple)):
            s = '; '.join(_str_list(v, False) or [])
        else:
            s = clean_text(v, False)
        if s:
            scope[canon] = s[:400]


_CONTRACT_LIKE_KEYS = {'outputcontract', 'contract', 'outputspec', 'requiredoutput', 'expectedoutput',
                       'deliverables', 'outputformat', 'responsecontract', 'resultcontract',
                       'requiredfields', 'outputfields', 'resultfields', 'requiredkeys',
                       'submissioncontract', 'outputrequirements', '交付要求', '输出要求'}


def collect_scope(raw):
    """Collect canonical scope fields from dict containers of a parsed case, skipping records and contract specs."""
    scope = {}
    notes = []
    if not isinstance(raw, dict):
        return scope, notes
    for k in ('protocol', 'screening_protocol', 'prospective_protocol', 'methodology', 'methods'):
        v = raw.get(k)
        if isinstance(v, str) and len(v.strip()) > 20:
            _assign_scope(scope, 'protocol_text', v, notes)
    for path, d in _iter_dicts(raw, max_depth=3):
        if any(str(seg).isdigit() for seg in path):
            continue
        if any(_nk(seg) in _CONTRACT_LIKE_KEYS for seg in path):
            continue
        if 'properties' in d and isinstance(d.get('properties'), dict):
            continue
        last = _nk(path[-1]) if path else ''
        is_container = (not path) or any(last == _nk(c) or last == _nk(c) + 's' for c in SCOPE_CONTAINERS)
        hits = sum(1 for k in d if _nk(k) in SCOPE_ALIASES)
        if not is_container and hits < 2:
            continue
        if path and _recordish(d):
            continue
        for k, v in d.items():
            canon = SCOPE_ALIASES.get(_nk(k))
            if not canon:
                continue
            if canon == 'search_strategy':
                if isinstance(v, dict):
                    for k2, v2 in v.items():
                        nk2 = _nk(k2)
                        c2 = SCOPE_ALIASES.get(nk2)
                        if c2 and c2 != 'search_strategy':
                            _assign_scope(scope, c2, v2, notes)
                        elif nk2 in ('query', 'string', 'expression', 'boolean', 'search_string', 'query_string', 'search_expression') and isinstance(v2, str) and v2.strip():
                            _assign_scope(scope, 'search_queries', v2, notes)
                    continue
                if isinstance(v, str):
                    s = clean_text(v, False)
                    if len(s) > 160 and not re.search(r'\b(?:AND|OR|NOT)\b', s):
                        _assign_scope(scope, 'protocol_text', s, notes)
                        continue
                    canon = 'search_queries'
                elif isinstance(v, list):
                    canon = 'search_queries'
            _assign_scope(scope, canon, v, notes)
    return scope, notes


def question_from_task(text):
    if not text:
        return ''
    lines = text.splitlines()
    labels = r'(?:研究问题|综述问题|核心问题|Research question|Review question)'
    for i, line in enumerate(lines):
        s2 = re.sub(r'^#+\s*', '', line.strip()).replace('**', '').strip()
        m = re.match(labels + r'\s*[:：]\s*(.+)$', s2)
        inline = (m.group(1).strip() if m else '')
        heading = bool(re.fullmatch(labels + r'\s*[:：]?', s2))
        if not inline and not heading:
            continue
        buf = [inline] if inline else []
        j = i + 1
        while j < len(lines):
            raw = lines[j]
            nxt = raw.strip()
            if nxt.startswith('#') or nxt.startswith('```'):
                break
            if not nxt:
                if buf:
                    break
                j += 1
                continue
            if buf and (re.match(r'^[-*]\s', nxt) or re.match(r'^[A-Za-z_一-鿿 ]{2,24}[:：]', nxt)):
                break
            if heading and re.match(r'^[A-Za-z_一-鿿 ]{2,24}[:：]', nxt):
                break
            buf.append(nxt.lstrip('-* ').strip())
            j += 1
            if len(' '.join(buf)) > 600:
                break
        if buf:
            return clean_text(' '.join(buf), False)[:1200]
    return ''


def apply_protocol_overlay(scope, overlay):
    """Apply a protocol/overrides file on top of case scope; return the change log entries."""
    changes = []
    if not isinstance(overlay, dict):
        return changes
    extra, _ = collect_scope(overlay)
    for k, v in extra.items():
        if v in (None, '', []):
            continue
        old = scope.get(k)
        if old != v:
            changes.append({'field': k, 'from': old, 'to': v})
            scope[k] = v
    return changes


CONTRACT_KEYS = ('outputcontract', 'contract', 'outputspec', 'requiredoutput', 'expectedoutput',
                 'deliverables', 'outputformat', 'responsecontract', 'resultcontract',
                 'requiredfields', 'outputfields', 'resultfields', 'requiredkeys',
                 'submissioncontract', 'outputrequirements', '交付要求', '输出要求')
CONTRACT_MAP = {}


def _contract_alias(target, names):
    for n in names:
        CONTRACT_MAP[_nk(n)] = target


_contract_alias('case_id', ['case_id', 'caseid', 'id'])
_contract_alias('research_question', ['question', 'research_question', 'review_question', 'question_text', 'pico', 'picoc'])
_contract_alias('protocol', ['protocol', 'study_protocol', 'review_protocol', 'protocol_and_criteria', 'criteria', 'eligibility_criteria', 'protocol_definition'])
_contract_alias('search_strategy', ['search', 'search_strategy', 'search_plan', 'search_records', 'search_log', 'search_query', 'search_queries', 'search_strings', 'search_protocol'])
_contract_alias('deduplication', ['deduplication', 'dedup', 'dedupe', 'duplicates', 'duplicate_removal', 'dedupe_log'])
_contract_alias('screening', ['screening', 'screening_results', 'screening_decisions', 'screening_log', 'screening_records', 'eligibility_screening', 'included_studies', 'excluded_studies', 'excluded_records', 'screening_disagreements', 'screening_table'])
_contract_alias('prisma', ['prisma', 'prisma_flow', 'prisma_counts', 'prisma_diagram', 'flow', 'flow_diagram', 'study_selection', 'selection_flow', 'counts'])
_contract_alias('quality_appraisal', ['quality_appraisal', 'quality_assessment', 'quality', 'appraisal', 'risk_of_bias', 'quality_scores', 'quality_grades', 'quality_appraisal_table'])
_contract_alias('evidence_matrix', ['evidence_matrix', 'evidence_table', 'evidence_tables', 'extraction', 'data_extraction', 'extraction_table', 'extraction_tables', 'evidence', 'study_characteristics', 'included_studies', 'included_records', 'study_table', 'study_list'])
_contract_alias('synthesis', ['synthesis', 'evidence_synthesis', 'synthesis_of_findings', 'findings', 'results_synthesis', 'evidence_summary', 'conclusions'])
_contract_alias('conflicts', ['conflicts', 'conflicting_evidence', 'conflict_analysis', 'conflict_matrix', 'contradictions', 'evidence_conflicts'])
_contract_alias('research_gaps', ['research_gaps', 'gaps', 'knowledge_gaps', 'gap_analysis', 'evidence_gaps'])
_contract_alias('uncertainty', ['uncertainty', 'uncertainties', 'uncertainty_register', 'limitations', 'limitations_and_uncertainty', 'caveats'])
_contract_alias('sources', ['sources', 'sources_and_locators', 'source_list', 'sources_used', 'evidence_quotes', 'quotes', 'locators', 'quote_locators', 'traceable_quotes', 'citations'])
_contract_alias('records', ['records', 'normalized_records', 'record_table', 'record_inventory', 'corpus', 'record_normalization'])
_contract_alias('verification', ['verification', 'self_check', 'checks', 'validation', 'quality_check'])
_contract_alias('contract', ['contract', 'contract_check'])
_contract_alias('change_log', ['change_log', 'changelog', 'changes', 'deviations', 'protocol_deviations', 'protocol_deviation', 'audit_log'])
_contract_alias('report', ['report', 'research_report', 'final_report', 'summary', 'answer', 'review_report', 'narrative'])
_contract_alias('skill', ['skill', 'skill_name'])
_contract_alias('skill_version', ['skill_version', 'version'])
_contract_alias('status', ['status', 'completion_status'])
_contract_alias('status_detail', ['status_detail', 'status_notes', 'status_message'])
_contract_alias('confidence', ['confidence', 'certainty', 'evidence_grade'])
_contract_alias('case_id', ['案例编号', '案例ID', '编号'])
_contract_alias('research_question', ['研究问题', '综述问题', '核心问题', '研究目的'])
_contract_alias('protocol', ['研究方案', '方案', '协议', '标准', '纳排标准', '纳入排除标准'])
_contract_alias('search_strategy', ['检索策略', '检索', '检索式', '检索记录', '检索计划'])
_contract_alias('deduplication', ['去重', '查重', '去重记录', '去重结果'])
_contract_alias('screening', ['筛选', '筛选结果', '筛选记录', '筛选决定', '初筛', '纳入排除', '筛选流程'])
_contract_alias('prisma', ['PRISMA', 'PRISMA流程', '文献筛选流程', '筛选流程', '流程图', '数量统计'])
_contract_alias('quality_appraisal', ['质量评价', '质量评估', '质量评分', '偏倚风险', '文献质量'])
_contract_alias('evidence_matrix', ['证据矩阵', '证据表', '数据提取', '数据提取表', '提取表', '纳入研究表', '研究特征表', '证据提取'])
_contract_alias('synthesis', ['证据综合', '综合', '综合结论', '结果综合', '发现', '结论', '证据汇总'])
_contract_alias('conflicts', ['冲突', '证据冲突', '冲突分析', '矛盾'])
_contract_alias('research_gaps', ['研究空白', '空白', '知识空白', '证据空白', '研究缺口'])
_contract_alias('uncertainty', ['不确定性', '不确定', '局限', '局限性', '局限性与不确定性', '注意事项'])
_contract_alias('sources', ['来源', '来源与定位', '证据来源', '定位', '引用定位', '证据引用', '文献来源'])
_contract_alias('records', ['记录', '规范化记录', '记录清单', '文献记录'])
_contract_alias('verification', ['验证', '自检', '检查', '校验', '核验'])
_contract_alias('contract', ['契约', '输出契约', '契约检查'])
_contract_alias('change_log', ['变更记录', '变更', '日志', '偏差记录', '审计日志'])
_contract_alias('report', ['报告', '综述报告', '执行报告', '总结', '摘要'])
_contract_alias('confidence', ['置信度', '把握度', '证据等级', '可信度'])
_contract_alias('status', ['状态', '完成状态'])
_contract_alias('status_detail', ['状态说明'])
_contract_alias('skill', ['技能'])
_contract_alias('skill_version', ['版本'])
_contract_alias('screening', ['排除研究', '排除记录', '排除原因', 'excluded_studies', 'excluded_records'])
_contract_alias('evidence_matrix', ['纳入研究', '纳入文献', '纳入研究列表', '纳入研究特征', '提取字段', '研究特征', 'included_study_table'])
_contract_alias('research_gaps', ['未解问题', '开放问题', '待解问题', '未解决问题', '未来研究方向', 'open_questions', 'unanswered_questions', 'future_directions'])
_contract_alias('protocol', ['筛选标准', '纳入排除标准', '纳排标准', 'eligibility', 'inclusion_exclusion_criteria', 'selection_criteria'])
_contract_alias('sources', ['参考文献', '引用文献', '文献引用', 'references', 'reference_list'])
_contract_alias('confidence', ['证据等级', '证据强度', '证据确定性', 'certainty_of_evidence', 'confidence_overview'])
_contract_alias('synthesis', ['关键发现', '主要发现', '综合发现', 'key_findings', 'main_findings', 'synthesis_claims'])
_contract_alias('search_strategy', ['检索过程', '检索日志', 'search_log_entries'])
_contract_alias('change_log', ['变更日志', '修改记录', 'repair_log', 'modifications'])
_contract_alias('uncertainty', ['不确定性登记', '不确定项', 'uncertainty_log', 'risk_notes'])
_contract_alias('quality_appraisal', ['质量评价表', '偏倚风险评估', 'quality_appraisal_table'])
_contract_alias('executive_summary', ['executive_summary', 'summary', 'overview', 'brief', 'abstract',
                                      'summary_text', 'bounded_summary', '执行摘要', '摘要', '概述', '内容摘要'])
_contract_alias('constraints', ['constraints', 'constraint_list', 'scenario_constraints', 'boundaries',
                                'scope_constraints', 'explicit_constraints', 'constraints_and_boundaries',
                                '约束', '约束条件', '限制条件', '边界条件'])
_contract_alias('bounded_proposal', ['bounded_proposal', 'proposal', 'scenario', 'bounded_scenario', 'next_steps',
                                     'recommendations', 'proposed_next_steps', 'research_proposal',
                                     '研究设想', '后续方案', '研究建议', '建议'])
_contract_alias('prisma', ['prisma_flow_diagram', 'prisma_flow_counts', 'prisma_flow_data', 'flow_counts'])
_contract_alias('screening', ['screening_rounds', 'title_abstract_screening', 'fulltext_screening',
                              'eligibility_screening_results'])
_contract_alias('quality_appraisal', ['quality_appraisal_results', 'appraisal_table', 'risk_of_bias_assessment',
                                      'risk_of_bias_table'])
_contract_alias('evidence_matrix', ['evidence_matrix_rows', 'data_extraction_table', 'extracted_evidence',
                                    'study_evidence_table'])
_contract_alias('search_strategy', ['search_strategy_record', 'search_protocol_record', 'search_queries_evaluated'])
_contract_alias('protocol', ['protocol_criteria', 'eligibility_protocol', 'screening_protocol_summary'])
_contract_alias('synthesis', ['synthesis_of_evidence', 'synthesis_conclusions', 'bounded_synthesis'])
_contract_alias('research_gaps', ['identified_gaps', 'evidence_gaps_found', 'open_questions'])
_contract_alias('uncertainty', ['uncertainties_list', 'uncertainty_register', 'limitations_and_caveats'])
_contract_alias('sources', ['evidence_sources', 'source_records', 'sources_and_evidence'])
_contract_alias('verification', ['verification_report', 'self_verification', 'verification_checks'])
_contract_alias('change_log', ['change_history', 'version_history', 'revision_log'])


def _contract_entries(value):
    entries = []

    def add(name, description='', typ='', required=True):
        nm = clean_text(name, False)
        if not nm or len(nm) > 120:
            return
        if any(e['name'].lower() == nm.lower() for e in entries):
            return
        entries.append({'name': nm, 'description': clean_text(description, False)[:400], 'type': clean_text(typ, False), 'required': bool(required)})

    def from_name_text(text):
        s = clean_text(text, False)
        m = re.match(r'^([A-Za-z_][\w.\-]{0,60})\s*[:：]\s*(.*)$', s)
        if m:
            add(m.group(1), m.group(2))
        else:
            add(s)

    if isinstance(value, str):
        for part in re.split(r'[,\n;\uff0c\uff1b]', value):
            if part.strip():
                from_name_text(part.strip())
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                from_name_text(item)
            elif isinstance(item, dict):
                nm = item.get('name') or item.get('field') or item.get('key') or item.get('id') or item.get('title')
                if nm:
                    add(nm, item.get('description') or item.get('desc') or item.get('requirement') or item.get('detail') or '', item.get('type') or item.get('datatype') or '', item.get('required', True))
    elif isinstance(value, dict):
        meta_skip = {'notes', 'note', 'description', 'instructions', 'hints', 'comment', 'format', 'schemaversion', 'version'}
        list_keys = tuple(_nk(x) for x in ('fields', 'required_fields', 'keys', 'items', 'outputs',
                                           'required_sections', 'sections', 'mandatory_sections',
                                           'output_sections', 'required_outputs'))
        props = value.get('properties')
        if isinstance(props, dict):
            req = set(str(x) for x in (value.get('required') or [])) if isinstance(value.get('required'), list) else set()
            for nm, spec in props.items():
                if isinstance(spec, dict):
                    add(nm, spec.get('description') or spec.get('desc') or '', spec.get('type') or '', nm in req if req else True)
                else:
                    add(nm, '' if spec is None else str(spec), '', nm in req if req else True)
        for k, v in value.items():
            nk = _nk(k)
            if nk in meta_skip or nk == 'properties' or str(k).startswith('$'):
                continue
            if nk == 'required' and not isinstance(v, (list, str, dict)):
                continue
            if nk in list_keys and isinstance(v, (list, dict, str)):
                if isinstance(v, str):
                    for part in re.split('[,;' + chr(10) + '，；]', v):
                        if part.strip():
                            from_name_text(part.strip())
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, str):
                            from_name_text(item)
                        elif isinstance(item, dict):
                            for e in _contract_entries(item):
                                add(e['name'], e['description'], e['type'], e['required'])
                else:
                    for e in _contract_entries(v):
                        add(e['name'], e['description'], e['type'], e['required'])
                continue
            if isinstance(v, dict):
                add(k, v.get('description') or v.get('desc') or v.get('requirement') or v.get('detail') or '',
                    v.get('type') or v.get('datatype') or '', v.get('required', True))
            elif isinstance(v, bool):
                if v:
                    add(k)
            elif v is None:
                add(k)
            else:
                s = clean_text(v, False)
                m = re.match(r'^([A-Za-z_][\w.\-]{0,40})\s*[:：]\s*(.*)$', s)
                if m and _nk(m.group(1)) in ('type', 'string', 'object', 'array', 'list', 'dict'):
                    add(k, m.group(2), m.group(1) if _nk(m.group(1)) in ('string', 'object', 'array', 'list', 'dict') else '')
                else:
                    add(k, s if len(s) <= 300 else s[:300])
    return entries


def _contract_from_text(text):
    """Parse required output field names from task text (JSON block after output_contract or a marked section)."""
    t = text or ''
    if not t:
        return [], ''
    m = re.search(r'output[ _]?contract\s*[:：=]?\s*\{', t, re.I)
    if m:
        start = m.end() - 1
        depth = 0
        for i in range(start, min(len(t), start + 8000)):
            ch = t[i]
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    try:
                        val = json.loads(t[start:i + 1])
                    except ValueError:
                        val = None
                    if val is not None:
                        fields = _contract_entries(val)
                        if fields:
                            return fields, 'task_json'
                    break
    hm = None
    for mm in re.finditer(r'(?m)^(#{1,4})\s*(.+)$', t):
        if re.search(r'output[ _]?contract|输出契约|输出字段|required[ _]output', mm.group(2), re.I):
            hm = mm
            break
    if not hm:
        return [], ''
    level = len(hm.group(1))
    rest = t[hm.end():]
    stop = len(rest)
    for mm in re.finditer(r'(?m)^(#{1,4})\s+', rest):
        if len(mm.group(1)) <= level:
            stop = mm.start()
            break
    section = rest[:stop]
    fields = []
    for line in section.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith('|'):
            cells = [c.strip().strip('`* ') for c in s.strip('|').split('|')]
            if not cells or not cells[0] or re.fullmatch(r':?-{2,}:?', cells[0]):
                continue
            nm = cells[0].split(':')[0].strip()
            if nm.lower() in ('field', 'key', 'name', 'section', '字段', '名称', '栏目', '项目'):
                continue
            if re.fullmatch(r'[A-Za-z_][\w.\-]{0,60}', nm):
                fields.append({'name': nm, 'description': clean_text(' | '.join(cells[1:]), False)[:400], 'type': '', 'required': True})
            continue
        s2 = re.sub(r'^(?:[-*+]|\d+[.)])\s+', '', s)
        cm = re.search(r'`([^`]{1,60})`', s2)
        mm = re.match(r'^([A-Za-z_][\w.\-]{0,60})\s*[:：]\s*(.*)$', s2)
        if mm:
            fields.append({'name': mm.group(1), 'description': clean_text(mm.group(2), False)[:400], 'type': '', 'required': True})
        elif cm and re.match(r'^[-*+\d]', s):
            fields.append({'name': cm.group(1).strip(), 'description': clean_text(s2, False)[:400], 'type': '', 'required': True})
    out, seen = [], set()
    for f in fields:
        if f['name'].lower() in seen:
            continue
        seen.add(f['name'].lower())
        out.append(f)
    return (out, 'task_section') if out else ([], '')


def parse_contract(raw, task_text=None):
    """Find and parse an output contract from the case JSON, falling back to the supplied task text."""
    res = {'declared': False, 'fields': [], 'source_path': None, 'source': None}
    if isinstance(raw, dict):
        found = None
        for path, d in _iter_dicts(raw, max_depth=3):
            for k, v in d.items():
                if _nk(k) in CONTRACT_KEYS:
                    found = (path + (k,), k, v)
                    break
            if found:
                break
        if found:
            path, key, value = found
            fields = _contract_entries(value)
            res.update(declared=bool(fields), fields=fields, source_path=list(path),
                       raw_type=type(value).__name__, source='case' if fields else None)
    tfields, tsrc = _contract_from_text(task_text)
    if tfields:
        have = {f['name'].lower() for f in res['fields']}
        added = 0
        for f in tfields:
            if f['name'].lower() not in have:
                res['fields'].append(f)
                have.add(f['name'].lower())
                added += 1
        if added or not res.get('source'):
            res['declared'] = bool(res['fields'])
            res['source'] = 'case+task' if res.get('source') == 'case' else 'task'
            res['task_extract'] = tsrc
            if not res.get('source_path'):
                res['source_path'] = ['task.md']
    return res


_MISSING = object()
_INPUT_SPEC_RE = re.compile(r'^\s*(string|number|integer|boolean|array|list|object|dict|bool|int|float)\b\s*[;:,]', re.I)
_FUZZY_RULES = [
    (('caseid', 'caseno', 'taskid'), 'case_id'),
    (('researchquestion', 'reviewquestion', 'question', 'pico'), 'research_question'),
    (('executivesummary', 'summary', 'overview', 'abstract', 'brief', '摘要', '概述'), 'executive_summary'),
    (('constraint', 'boundar', '约束', '边界'), 'constraints'),
    (('boundedproposal', 'proposal', 'propos', 'recommend', 'nextstep', 'scenario', '研究设想', '建议', '后续方案'), 'bounded_proposal'),
    (('prisma', 'flowdiagram', 'flowcount', 'screeningflow', 'flowchart'), 'prisma'),
    (('dedup', 'duplicate', '去重', '查重'), 'deduplication'),
    (('search', 'query', 'retrievalstrategy', '检索'), 'search_strategy'),
    (('screen', 'eligib', 'inclusionexclusion', '筛选', '纳排'), 'screening'),
    (('quality', 'apprais', 'riskofbias', 'bias', '质量评价', '偏倚'), 'quality_appraisal'),
    (('conflict', 'contradict', '冲突'), 'conflicts'),
    (('researchgap', 'knowledgegap', 'gap', '空白', '缺口'), 'research_gaps'),
    (('uncertain', 'caveat', 'limitation', '不确定', '局限'), 'uncertainty'),
    (('synthesis', 'finding', 'conclusion', '综合', '结论'), 'synthesis'),
    (('evidence', 'extract', 'matrix', 'quote', 'locator', 'citation', 'reference', '证据', '提取', '引用'), 'evidence_matrix'),
    (('source', 'provenance', '来源'), 'sources'),
    (('record', 'corpus', 'inventory', '记录', '语料'), 'records'),
    (('protocol', 'criteria', 'method', '标准', '方案', '设计'), 'protocol'),
    (('verification', 'selfcheck', 'validation', 'verify', '自检', '验证', '核验'), 'verification'),
    (('changelog', 'change', 'deviation', 'audit', '修改记录', '变更记录'), 'change_log'),
    (('confidence', 'certainty', 'grade', '置信', '等级'), 'confidence'),
    (('status', '状态'), 'status'),
]


def _fuzzy_target(name, result):
    nn = _nk(name)
    for needles, canonical in _FUZZY_RULES:
        if canonical in result and any(n in nn for n in needles):
            return canonical
    return None


def _input_case_field(raw, name):
    if not isinstance(raw, dict):
        return _MISSING
    nn = _nk(name)
    containers = [raw]
    for k in ('input', 'case', 'task', 'scenario', 'proposal', 'scope', 'meta', 'metadata'):
        v = raw.get(k)
        if isinstance(v, dict):
            containers.append(v)
    for d in containers:
        for k, v in d.items():
            if _nk(k) != nn or nn in CONTRACT_KEYS:
                continue
            if isinstance(v, str) and (_INPUT_SPEC_RE.match(v) or len(v) > 600):
                continue
            try:
                return json.loads(json.dumps(v, ensure_ascii=False))
            except (TypeError, ValueError):
                return v
    return _MISSING


def resolve_contract(result, contract_info, overrides, raw=None):
    """Ensure every declared contract field is present at the top level of result."""
    cf_over = {}
    if isinstance(overrides, dict) and isinstance(overrides.get('contract_fields'), dict):
        cf_over = {_nk(k): (k, v) for k, v in overrides['contract_fields'].items()}
    top_norm = {_nk(k): k for k in result.keys() if k not in ('contract',)}
    fields_out = []
    unresolved = []
    provided = []
    for spec in contract_info.get('fields', []):
        name = spec['name']
        nn = _nk(name)
        entry = {'name': name, 'required': spec.get('required', True), 'present': False, 'mapped_to': None, 'origin': None}
        if nn in cf_over:
            result[name] = cf_over[nn][1]
            entry.update({'present': True, 'mapped_to': name, 'origin': 'overrides.contract_fields'})
            provided.append(name)
        elif name in result and name not in ('contract',):
            entry.update({'present': True, 'mapped_to': name, 'origin': 'direct'})
        elif nn in top_norm and top_norm[nn] != 'contract':
            entry.update({'present': True, 'mapped_to': top_norm[nn], 'origin': 'direct_normalized'})
        elif nn in CONTRACT_MAP and CONTRACT_MAP[nn] in result:
            target = CONTRACT_MAP[nn]
            if name not in result:
                result[name] = result[target]
            entry.update({'present': True, 'mapped_to': target, 'origin': 'synonym'})
        elif '.' in name:
            cur = result
            ok = True
            for seg in name.split('.'):
                if isinstance(cur, dict) and seg in cur:
                    cur = cur[seg]
                elif isinstance(cur, dict):
                    hit = next((k for k in cur if _nk(k) == _nk(seg)), None)
                    if hit is None:
                        ok = False
                        break
                    cur = cur[hit]
                else:
                    ok = False
                    break
            if ok:
                entry.update({'present': True, 'mapped_to': name, 'origin': 'dotted_path'})
            else:
                result[name] = None
                entry.update({'present': False, 'mapped_to': None, 'origin': 'unresolved_null'})
                unresolved.append(name)
        else:
            target = _fuzzy_target(name, result)
            if target:
                result[name] = result[target]
                entry.update({'present': True, 'mapped_to': target, 'origin': 'fuzzy_alias'})
            else:
                val = _input_case_field(raw, name)
                if val is not _MISSING:
                    result[name] = val
                    entry.update({'present': True, 'mapped_to': name, 'origin': 'input_case_field'})
                else:
                    result[name] = None
                    entry.update({'present': False, 'mapped_to': None, 'origin': 'unresolved_null'})
                    unresolved.append(name)
        fields_out.append(entry)
    result['contract'] = {'declared': bool(contract_info.get('declared')), 'source_path': contract_info.get('source_path'),
                          'source': contract_info.get('source'),
                          'fields': fields_out, 'unresolved_fields': unresolved, 'provided_by_override': provided,
                          'default_sections': [k for k in TOP_KEYS if k not in ('contract',) and k not in [f['name'] for f in fields_out]],
                          'note': 'All default sections are always emitted; declared contract fields are mapped by exact name, normalized name, documented synonyms, keyword alias rules, input-case same-name fields, and dotted paths; unresolved fields are explicit nulls and fail self-check.'}
    return result


def _case_id(raw, case_path):
    if isinstance(raw, dict):
        for k in ('case_id', 'caseId', 'caseID', 'task_id', 'challenge_id', 'id'):
            v = raw.get(k)
            if isinstance(v, (str, int)) and not isinstance(v, bool) and clean_text(v, False):
                return clean_text(v, False)
        for sub in ('meta', 'metadata', 'case', 'input', 'task'):
            d = raw.get(sub)
            if isinstance(d, dict):
                for k in ('case_id', 'caseId', 'id', 'task_id'):
                    v = d.get(k)
                    if isinstance(v, (str, int)) and not isinstance(v, bool) and clean_text(v, False):
                        return clean_text(v, False)
    stem = Path(case_path).stem if case_path else 'case'
    return stem or 'case'


def _scope_public(scope):
    out = {}
    for k in ('year_min', 'year_max', 'year_range', 'language', 'study_types', 'fulltext_required',
              'databases', 'topic_terms', 'search_queries',
              'population', 'intervention', 'comparison', 'outcome', 'context'):
        v = scope.get(k)
        if v not in (None, '', []) and not isinstance(v, bool) or isinstance(v, bool):
            if isinstance(v, bool) or v not in (None, '', []):
                out[k] = v
    return out


def _build_sources(records_all, duplicates, rounds, appraisals, extractions):
    ta_by = {d['record_id']: d for d in rounds.get('title_abstract', [])}
    ft_by = {d['record_id']: d for d in rounds.get('fulltext', [])}
    dup_by = {d['id']: d for d in duplicates}
    app_by = {a['record_id']: a for a in appraisals}
    ext_by = {e['record_id']: e for e in extractions}
    out = []
    for r in records_all:
        rid = r['id']
        dec = ft_by.get(rid) or ta_by.get(rid) or {}
        locs = []

        def collect(stage, purpose, evs):
            for ev in evs or []:
                if not isinstance(ev, dict):
                    continue
                if ev.get('locator') or ev.get('quote'):
                    locs.append({'stage': stage, 'purpose': purpose, 'field': ev.get('field'),
                                 'locator': ev.get('locator'), 'quote': ev.get('quote')})

        collect('screening', 'title_abstract', (ta_by.get(rid) or {}).get('evidence'))
        collect('screening', 'fulltext', (ft_by.get(rid) or {}).get('evidence'))
        e = ext_by.get(rid)
        if e:
            for k, item in e['fields'].items():
                if isinstance(item, dict) and (item.get('locator') or item.get('quote')):
                    collect('extraction', k, [item])
        a = app_by.get(rid)
        if a:
            for d in a.get('dimensions', []):
                collect('appraisal', d.get('id'), d.get('evidence'))
        out.append({'record_id': rid, 'title': r.get('title', ''), 'authors': clean_text(r.get('authors'), False),
                    'year': r.get('year'), 'venue': clean_text(r.get('venue'), False), 'doi': r.get('doi_norm') or '',
                    'url': clean_text(r.get('url'), False), 'language': r.get('language', ''),
                    'type': r.get('type_raw') or r.get('_inferred_type') or '',
                    'screening_decision': dec.get('decision'), 'screening_stage': dec.get('stage'),
                    'reason_code': dec.get('reason_code'), 'reviewer': dec.get('reviewer'),
                    'merged_into': (dup_by.get(rid) or {}).get('merged_into'), 'merged_ids': list(r.get('_merged_ids', [])),
                    'has_fulltext': bool(r.get('has_fulltext')), 'fulltext_chars': len(r.get('fulltext') or ''),
                    'abstract_chars': len(r.get('abstract') or ''),
                    'retrieval_status': (r.get('_retrieval') or {}).get('status') or '',
                    'retrieval_error': (r.get('_retrieval') or {}).get('error') or '',
                    'flags': list(r.get('_flags', [])), 'locators': locs})
    return out


def _trim_records(sources):
    out = []
    for s in sources:
        d = {k: v for k, v in s.items() if k != 'locators'}
        d['locator_count'] = len(s.get('locators') or [])
        out.append(d)
    return out


def _build_uncertainty(zh, question, criteria_info, records_all, rec_info, issues, possible, screening,
                       prisma, appraisals, conflicts, search, scope_notes, duplicates):
    items = []

    def add(typ, detail, rids=None, effect=''):
        items.append({'id': 'U' + str(len(items) + 1).zfill(2), 'type': typ, 'detail': detail,
                      'record_ids': rids or [], 'effect_on_conclusion': effect})

    if not question:
        add('question_missing', 'No explicit research question was found in the case JSON or supplied task text.',
            effect='The protocol and gap detection rely on scope fields only.')
    if rec_info.get('note') == 'no_record_list_found':
        add('records_not_found', 'No bibliographic record list was found in the case JSON.',
            effect='The evidence base is empty; no substantive synthesis is possible.')
    if not criteria_info.get('criteria'):
        add('criteria_missing', 'No eligibility criteria could be parsed or derived from the case.',
            effect='Every record passes screening by default; screening is not substantive.')
    for u in criteria_info.get('unchecked_clauses', []):
        add('unchecked_criterion', 'Criterion ' + str(u.get('id')) + ' is not machine-checkable and was not applied automatically: ' + (u.get('clause') or '')[:180],
            effect='A human/agent must judge records against this clause and record decisions as overrides with reasons.')
    for iss in issues:
        add('record_issue', 'Record issue at input index ' + str(iss.get('index')) + ': ' + str(iss.get('issue')),
            effect='Record was skipped or kept with missing metadata.')
    for p in possible:
        rids = p.get('ids') or p.get('record_ids') or []
        add('possible_duplicate', 'Possible duplicate not merged automatically: ' + json.dumps(p, ensure_ascii=False)[:260], rids,
            'Retained as separate records; double counting is possible.')
    for r in records_all:
        for f in r.get('_flags', []):
            if f.startswith('fulltext_path_unreadable'):
                add('fulltext_unreadable', 'Record ' + r['id'] + ' points to a full-text file that could not be read (' + f.split(':', 1)[-1] + '); it was appraised on abstract/metadata only.', [r['id']],
                    'May change full-text stage decisions and quality grade.')
    for r in records_all:
        for f in r.get('_flags', []):
            if f.startswith('source_error:'):
                add('source_unavailable', 'Record ' + r['id'] + ' has a retrieval error from the supplied source material (' + f.split(':', 1)[-1] + '); its supplied text/metadata may be incomplete and missing full text is treated as unavailable.', [r['id']],
                    'The record was screened on available metadata only; the synthesis cannot rely on its missing content.')
    for oi in screening.get('override_issues', []):
        add('override_issue', 'An agent override was rejected: ' + json.dumps(oi, ensure_ascii=False)[:240], [oi.get('record_id')] if oi.get('record_id') else [],
            'The rule engine decision stands for that record.')
    for dg in screening.get('disagreements', []):
        add('screening_disagreement', 'Record ' + str(dg.get('record_id')) + ' at ' + str(dg.get('stage')) + ' stage: rule engine said "' + str(dg.get('rule_decision')) + '", case-provided decision "' + str(dg.get('provided_decision')) + '" was applied.', [dg.get('record_id')],
            'Case-provided decision takes precedence over the rule engine; both values are retained in the screening entry.')
    for stage in ('title_abstract', 'fulltext'):
        for d in screening.get('rounds', {}).get(stage, []):
            if d['decision'] == 'uncertain':
                add('screening_uncertain', 'Record ' + d['record_id'] + ' left uncertain at ' + stage + ': ' + str(d.get('reason_code')) + ' - ' + str(d.get('reason')), [d['record_id']],
                    'Not counted as included; resolve manually before drawing conclusions.')
    for a in appraisals:
        if a.get('basis') != 'fulltext' and a.get('basis') != 'agent_override':
            add('appraised_without_fulltext', 'Record ' + a['record_id'] + ' was appraised on ' + str(a.get('basis')) + ' only (provisional: ' + str(bool(a.get('provisional'))) + ').', [a['record_id']],
                'Dimensions not visible in the available text score 0; the grade may be underestimated.')
        if a.get('grade') == 'not_assessable':
            add('not_assessable_quality', 'Quality of record ' + a['record_id'] + ' could not be appraised from available material.', [a['record_id']],
                'It carries zero weight in synthesis confidence.')
    for c in conflicts:
        add('conflicting_evidence', 'Conflict ' + c['id'] + ' (' + c['type'] + ') on "' + str(c.get('outcome')) + '": included studies disagree.', [it['record_id'] for it in c.get('records', [])],
            'No pooled single-effect conclusion is drawn for this outcome.')
    if search.get('execution_status') == 'not_executed_offline':
        add('search_not_executed', 'Search strings were only evaluated against the supplied corpus; no external database was queried at runtime.',
            effect='Completeness of the corpus cannot be guaranteed; recall is unknown outside the supplied records.')
    provided = search.get('provided_queries') or []
    if not provided:
        add('search_query_missing', 'No search string was supplied; an auto-built query is proposed only.', effect='Protocol search reproducibility is limited.')
    for p in provided:
        if not p.get('ok'):
            add('search_query_invalid', 'A supplied search query could not be parsed: ' + str(p.get('query'))[:120] + ' (' + str(p.get('error')) + ')', effect='Query coverage was not evaluated.')
        else:
            zero = [t['term'] for t in p.get('term_stats', []) if t.get('hits') == 0]
            if zero:
                add('search_zero_hit_terms', 'Query terms with zero hits in the supplied corpus: ' + ', '.join(zero[:12]), effect='Either the vocabulary is wrong or the corpus lacks those concepts.')
            if p.get('misses_included'):
                add('search_misses_included', 'The supplied query does not retrieve included record(s) ' + ', '.join(p['misses_included']) + ' on the supplied corpus.', p['misses_included'],
                    'The query has a recall gap that should be fixed in the protocol.')
    for sn in scope_notes:
        add('scope_parse_note', 'Scope field "' + str(sn.get('field')) + '" value "' + str(sn.get('value')) + '" was ignored: ' + str(sn.get('note')))
    return items


def _executive_summary(zh, question, prisma, synthesis, conflicts, gaps, uncertainty):
    sm = synthesis.get('summary') or {}
    grades = sm.get('grades') or {}
    grade_bits = ', '.join(k + '=' + str(v) for k, v in sorted(grades.items())) or 'none'
    claims = synthesis.get('claims') or []
    c_counts = {}
    for c in claims:
        typ = c.get('type', 'other')
        c_counts[typ] = c_counts.get(typ, 0) + 1
    inc_ids = prisma.get('included_ids') or []
    inc_txt = ', '.join(inc_ids) if inc_ids else ('无' if zh else 'none')
    if zh:
        text = ('研究问题：' + (question[:160] if question else '未提供') + '。基于所给语料的限定范围系统综述：共识别 '
                + str(prisma.get('identified')) + ' 条记录，去重 ' + str(prisma.get('duplicates_removed'))
                + ' 条，标题/摘要筛选 ' + str(prisma.get('screened')) + ' 条，全文评估 '
                + str(prisma.get('fulltext_assessed')) + ' 篇，最终纳入 ' + str(prisma.get('included')) + ' 项研究（'
                + inc_txt + '）。质量等级：' + grade_bits + '。综合共 ' + str(len(claims)) + ' 条断言（事实 '
                + str(c_counts.get('material_fact', 0)) + '、推断 ' + str(c_counts.get('inference', 0))
                + '、不确定 ' + str(c_counts.get('uncertain', 0)) + '）；证据冲突 ' + str(len(conflicts))
                + ' 项；研究空白 ' + str(len(gaps)) + ' 项；不确定性条目 ' + str(len(uncertainty)) + ' 条。')
        if not inc_ids:
            text += '由于没有达到纳入标准且可评估的研究，在所给语料范围内无法给出实质性结论。'
        text += '所有事实均来自所给记录原文的可核对引文；推断仅限所给语料，不构成元分析合并效应；未在运行时检索外部数据库。'
        return text
    text = ('Research question: ' + (question[:200] if question else 'not provided') + '. Bounded systematic review of the supplied corpus only: '
            + str(prisma.get('identified')) + ' records identified, ' + str(prisma.get('duplicates_removed'))
            + ' duplicates removed, ' + str(prisma.get('screened')) + ' screened at title/abstract, '
            + str(prisma.get('fulltext_assessed')) + ' full texts assessed, and ' + str(prisma.get('included'))
            + ' studies included (' + inc_txt + '). Quality grades: ' + grade_bits + '. Synthesis contains '
            + str(len(claims)) + ' claims (material facts ' + str(c_counts.get('material_fact', 0))
            + ', inferences ' + str(c_counts.get('inference', 0)) + ', uncertain ' + str(c_counts.get('uncertain', 0))
            + '); ' + str(len(conflicts)) + ' conflict(s), ' + str(len(gaps)) + ' gap(s) and '
            + str(len(uncertainty)) + ' uncertainty item(s).')
    if not inc_ids:
        text += ' No eligible assessable study was included, so no substantive finding is asserted for the supplied corpus.'
    text += ' Facts are quoted from supplied record text; inferences are bounded to the supplied corpus and are not a meta-analytic pooled estimate; no external database was searched at runtime.'
    return text


def _confidence_overview(synthesis, conflicts, appraisals):
    confs = [c.get('confidence') for c in synthesis.get('claims', []) if c.get('type') == 'inference']
    if conflicts:
        level = 'conflicting'
    elif not confs:
        level = 'uncertain'
    elif all(x == 'high' for x in confs):
        level = 'high'
    elif any(x in ('high', 'moderate') for x in confs):
        level = 'moderate'
    elif any(x == 'low' for x in confs):
        level = 'low'
    else:
        level = 'uncertain'
    return {'level': level, 'inference_claim_confidence': {c['id']: c.get('confidence') for c in synthesis.get('claims', []) if c.get('type') == 'inference'},
            'has_conflicts': bool(conflicts), 'grade_counts': synthesis.get('summary', {}).get('grades', {}),
            'note': 'Confidence is derived only from appraised included studies in the supplied corpus; it is not a GRADE assessment.'}


def _constraints(zh, scope, criteria_info, search, prisma, records_all, uncertainty, conflicts, case_constraints=None):
    items = []

    def add(typ, en, cn, source, effect):
        items.append({'id': 'K' + str(len(items) + 1).zfill(2), 'type': typ,
                      'constraint': cn if zh else en, 'source': source, 'effect': effect})

    for c in (case_constraints or []):
        add('case_supplied', 'Case-supplied constraint: ' + c, '案例给定约束：' + c, 'case_input',
            'Preserved verbatim from the case input as a boundary on the review, proposed actions and conclusions.')
    if scope.get('year_min') is not None or scope.get('year_max') is not None:
        lo, hi = scope.get('year_min') or 'any', scope.get('year_max') or 'any'
        add('publication_year_window', 'Publication years restricted to ' + str(lo) + '-' + str(hi) + '.',
            '发表年份限定为 ' + str(lo) + '-' + str(hi) + '。', 'case_scope', 'Studies outside the window are excluded (E4).')
    if scope.get('language'):
        ls = ', '.join(scope['language'])
        add('language_restriction', 'Allowed languages: ' + ls + '.', '允许语言：' + ls + '。', 'case_scope',
            'Other languages are excluded (E5) and coverage gaps are reported.')
    if scope.get('study_types'):
        ts = ', '.join(scope['study_types'])
        add('study_design_restriction', 'Allowed study types: ' + ts + '.', '允许研究类型：' + ts + '。', 'case_scope',
            'Other designs are excluded (E3).')
    if scope.get('fulltext_required') is not None:
        if scope.get('fulltext_required'):
            add('fulltext_required', 'Full text is required for inclusion.', '纳入要求提供全文。', 'case_scope',
                'Records without full text are excluded at full-text stage (E6) or flagged provisional.')
        else:
            add('fulltext_optional', 'Full text is not mandatory; abstract-only records may be appraised provisionally.',
                '不强制要求全文；仅摘要记录可作临时评价。', 'case_scope', 'Abstract-only grades are provisional and capped at moderate.')
    dbs = scope.get('databases') or []
    if dbs:
        add('search_sources', 'Declared databases/sources: ' + ', '.join(dbs) + '.',
            '声明的数据库/来源：' + ', '.join(dbs) + '。', 'case_scope', 'Completeness depends on the declared sources.')
    else:
        add('search_sources', 'No external database was specified or queried in the supplied case.',
            '案例未指定或查询外部数据库。', 'pipeline', 'Recall is limited to the supplied corpus; completeness cannot be claimed.')
    if search.get('execution_status') == 'not_executed_offline':
        add('search_execution_offline', 'Search strings were evaluated only against the supplied corpus; no live database query was executed.',
            '检索式仅对所给语料求值，未在运行时查询在线数据库。', 'pipeline',
            'Search hit counts describe corpus coverage only, not real-world retrieval.')
    for u in criteria_info.get('unchecked_clauses', []):
        add('unchecked_criterion', 'Criterion ' + str(u.get('id')) + ' is not machine-checkable: ' + (u.get('clause') or '')[:160],
            '标准 ' + str(u.get('id')) + ' 无法机器校验：' + (u.get('clause') or '')[:120], 'protocol',
            'Requires documented manual/agent judgment as an override with a reason.')
    flagged = [r['id'] for r in records_all if any(f.startswith('source_error:') or f.startswith('fulltext_path_unreadable') for f in r.get('_flags', []))]
    if flagged:
        add('source_availability', 'Source material was unavailable or unreadable for record(s): ' + ', '.join(flagged) + '.',
            '以下记录来源材料不可用或不可读：' + ', '.join(flagged) + '。', 'source_material',
            'Those records are screened/appraised only on the text actually supplied.')
    if prisma.get('fulltext_missing'):
        ids = ', '.join(prisma.get('fulltext_missing_ids') or [])
        add('fulltext_not_in_material', 'No full text supplied for assessed record(s): ' + ids + '.',
            '进入全文评估但未提供全文的记录：' + ids + '。', 'source_material',
            'Full-text quality appraisal is provisional or unavailable for them.')
    if conflicts:
        ids = ', '.join(c['id'] for c in conflicts)
        add('conflicting_evidence', str(len(conflicts)) + ' conflict(s) detected among included studies: ' + ids + '.',
            '纳入研究间检测到 ' + str(len(conflicts)) + ' 项冲突：' + ids + '。', 'evidence',
            'No pooled single-effect conclusion is asserted for conflicting outcomes.')
    if not (prisma.get('included_ids') or []):
        add('no_included_studies', 'No study passed both screening rounds, so the evidence base is empty.',
            '没有研究通过两轮筛选，证据基础为空。', 'pipeline', 'Only procedural and gap findings are reported; no substantive claim is made.')
    add('evidence_boundary', 'All facts, appraisals and inferences are bounded to the supplied record text and its verifiable locators.',
        '所有事实、质量评价与推断均限定于所给记录原文及其可核对定位。', 'pipeline',
        'External generalisation and claims of global completeness are outside scope.')
    add('no_meta_analysis', 'No statistical pooling was performed; synthesis is structured narrative synthesis with per-study quotes.',
        '未做统计合并；综合为带逐研究引文的结构化叙述综合。', 'pipeline', 'Effect sizes are not estimated and cannot be inferred from this output.')
    if uncertainty:
        add('uncertainty_register', str(len(uncertainty)) + ' uncertainty item(s) are recorded in the uncertainty section and bound the conclusions.',
            '不确定性部分记录了 ' + str(len(uncertainty)) + ' 条不确定项，构成结论边界。', 'pipeline',
            'Readers must consult uncertainty items before using the synthesis.')
    return items


def _bounded_proposal(zh, question, prisma, synthesis, conflicts, gaps, uncertainty, criteria_info, search,
                      case_constraints=None, scenario=None):
    inc_ids = list(prisma.get('included_ids') or [])
    steps = []

    def add(kind, en, cn, linked, needs_new=False):
        if len(steps) >= 12:
            return
        steps.append({'id': 'P' + str(len(steps) + 1).zfill(2), 'kind': kind,
                      'action': cn if zh else en, 'linked_to': [str(x) for x in linked if x],
                      'evidence_bounded': True, 'requires_new_data': bool(needs_new)})

    if case_constraints:
        add('constraint_respect', 'Keep every proposed step inside the case-supplied constraints: ' + '; '.join(case_constraints)[:300],
            '确保每项后续步骤都位于案例给定约束之内：' + '；'.join(case_constraints)[:240], ['case_constraints'])
    if not inc_ids:
        gids = [g['id'] for g in gaps if g.get('type') == 'no_included_studies']
        add('evidence_base', 'Resolve screening/metadata uncertainties and obtain eligible full texts before any substantive synthesis; assert no findings from an empty included set.',
            '先解决筛选/元数据不确定项并取得符合条件的全文，再开展实质性综合；纳入集为空时不得给出研究结论。', gids, True)
    for c in conflicts:
        add('conflict_adjudication', 'Adjudicate conflict ' + c['id'] + ' on "' + str(c.get('outcome')) + '" by re-reading quoted evidence in each linked study and pre-specifying outcome-level rules; do not average directions.',
            '针对冲突 ' + c['id'] + '（结局：' + str(c.get('outcome')) + '）逐篇复核所引证据并预先设定结局层面规则，不得直接平均方向。', [c['id']])
    gap_actions = {
        'temporal_gap': ('search_update', 'Run a documented update search for the uncovered years (record database, date and query per PRISMA-S): ', '针对未覆盖年份执行有记录的更新检索（按 PRISMA-S 记录数据库、日期与检索式）：', True),
        'language_coverage': ('language_coverage', 'Run the same query for allowed languages not yet covered, or log a language-restriction deviation: ', '对允许但未覆盖的语言执行同一检索式，或在变更记录中登记语言限制偏差：', True),
        'fulltext_availability': ('obtain_fulltext', 'Obtain full texts for abstract-only included records and re-appraise provisional grades: ', '为仅摘要纳入研究取得全文并重新评价临时等级：', True),
        'aspect_coverage': ('vocabulary_check', 'Check uncovered question terms against controlled vocabulary and synonyms before declaring the aspect absent: ', '将未覆盖的问题词与受控词表及同义词核对后再判断该方面是否缺失：', False),
        'extraction_gaps': ('complete_extraction', 'Complete missing extraction fields from supplied full texts before any quantitative comparison: ', '在定量比较前从所给全文补齐缺失提取字段：', False),
        'design_coverage': ('design_balance', 'Verify whether the absent allowed design is a true gap or a screening result and report the imbalance: ', '核查缺失的允许设计是真实空白还是筛选结果，并报告设计分布：', False),
        'quality_limitation': ('sensitivity_analysis', 'Report high/moderate and low/not-assessable studies separately; do not pool weak evidence with stronger designs: ', '按高/中质量与低/不可评价研究分层呈现，不把弱证据与较强设计合并：', False),
        'screening_uncertainty': ('resolve_uncertain', 'Resolve records left uncertain at screening with missing metadata/full text or justified overrides: ', '通过补充元数据/全文或带理由的覆盖决定解决筛选不确定记录：', True),
    }
    for g in gaps:
        act = gap_actions.get(g.get('type'))
        if act:
            add(act[0], act[1] + str(g.get('detail', ''))[:240], act[2] + str(g.get('detail', ''))[:200],
                [g.get('id')] + list(g.get('basis') or []), act[3])
    sr = list(dict.fromkeys(rid for u in uncertainty if u.get('type') in ('source_unavailable', 'fulltext_unreadable') for rid in (u.get('record_ids') or [])))
    if sr:
        add('source_retrieval', 'Obtain readable source text for record(s) ' + ', '.join(sr) + ' and re-run screening/appraisal; current decisions rely only on supplied metadata.',
            '为记录 ' + ', '.join(sr) + ' 取得可读原文并重新筛选/评价；当前决定仅基于已提供元数据。', sr, True)
    se = [u['id'] for u in uncertainty if u.get('type') == 'search_not_executed']
    if se:
        add('protocol_search', 'Before claiming completeness, execute the supplied query in the declared databases with a documented date and add results as new supplied records.',
            '在声称完整性前，于声明数据库中按记录日期执行所给检索式，并将结果作为新记录纳入。', se, True)
    uc = [u['id'] for u in uncertainty if u.get('type') == 'unchecked_criterion']
    if uc:
        add('manual_criterion', 'Have a reviewer apply every non-machine-checkable criterion to all screened records and record each decision as an override with a reason.',
            '由评审者对所有筛选记录人工应用不可机器校验的标准，并将每项决定以带理由的覆盖记录。', uc)
    return {
        'proposal_type': 'evidence_bounded_next_step_proposal', 'basis': 'supplied_corpus_only', 'question': question,
        'evidence_status': {'included': len(inc_ids), 'included_ids': inc_ids,
                            'grades': (synthesis.get('summary') or {}).get('grades', {}),
                            'conflicts': len(conflicts), 'gaps': len(gaps), 'uncertainty_items': len(uncertainty),
                            'search_execution_status': search.get('execution_status')},
        'proposed_next_steps': steps,
        'supplied_constraints': list(case_constraints or []),
        'supplied_scenario': scenario,
        'not_claimed': ['Global completeness or recall beyond the supplied corpus.',
                        'Novelty or priority of the findings over other reviews.',
                        'Results of experiments or analyses not reported in the supplied records.'],
        'approval_gates': ['A human reviewer confirms protocol amendments and records them in change_log before any new search.',
                           'Any new evidence must be supplied as records and re-screened through the same PRISMA pipeline.'],
    }


def _change_log(protocol_changes, screening, remap, question_origin, overrides):
    log = []

    def add(typ, detail, extra=None):
        e = {'id': 'CH' + str(len(log) + 1).zfill(2), 'type': typ, 'detail': detail}
        if extra:
            e.update(extra)
        log.append(e)

    for ch in protocol_changes or []:
        add('protocol_overlay', 'Protocol file/overrides changed scope field "' + str(ch.get('field')) + '".', {'field': ch.get('field'), 'from': ch.get('from'), 'to': ch.get('to')})
    if question_origin == 'task_text':
        add('question_from_task', 'Research question was extracted from the supplied task text because the case JSON had none.')
    for rem in remap or []:
        add('record_id_assigned', 'Record input id "' + str(rem.get('input_id')) + '" became "' + str(rem.get('assigned_id')) + '" (empty, unsafe or duplicate id at input index ' + str(rem.get('index')) + ').')
    for ch in screening.get('override_changes', []):
        add('screening_override', 'Record ' + str(ch.get('record_id')) + ' at ' + str(ch.get('stage')) + ' stage: ' + str(ch.get('from')) + ' -> ' + str(ch.get('to')) + ' (' + str(ch.get('reason')) + ').', ch)
    for ch in screening.get('override_issues', []):
        add('override_rejected', 'A screening override was rejected: ' + json.dumps(ch, ensure_ascii=False)[:200], ch)
    for rid, q in sorted((overrides.get('quality') or {}).items()) if isinstance(overrides.get('quality'), dict) else []:
        if isinstance(q, dict) and isinstance(q.get('dimensions'), dict):
            add('quality_override', 'Agent quality override applied to record ' + str(rid) + '.', {'record_id': rid})
    if isinstance(overrides.get('contract_fields'), dict) and overrides['contract_fields']:
        add('contract_fields_override', 'Contract fields set externally: ' + ', '.join(sorted(overrides['contract_fields'].keys())) + '.')
    for n in overrides.get('notes', []) if isinstance(overrides.get('notes'), list) else []:
        add('agent_note', clean_text(n, False))
    return log


def _zh_hint(*texts):
    for t in texts:
        s = t if isinstance(t, str) else ''
        if has_cjk(s) or sum(1 for ch in s if '\u4e00' <= ch <= '\u9fff') >= 4:
            return True
    return False


def _review_title(raw):
    if isinstance(raw, dict):
        for k in ('title', 'review_title', 'name', 'case_title'):
            if isinstance(raw.get(k), str) and raw.get(k).strip():
                return clean_text(raw.get(k), False)[:300]
    return ''


_CONSTRAINT_KEYS = ('constraints', 'constraint_list', 'scenario_constraints', 'scope_constraints', 'explicit_constraints',
                    'case_constraints', 'constraints_and_boundaries', 'constraint', 'limits', 'limits_and_boundaries',
                    'boundaries', 'boundary_conditions', '限制条件', '约束', '约束条件', '边界条件', '限制')


def collect_case_constraints(raw):
    """Collect explicit constraints supplied by the case (skipping output-contract sections)."""
    out = []

    def push(v):
        if isinstance(v, str):
            s = clean_text(v, False)
            if s and len(s) <= 500 and s not in out:
                out.append(s)
        elif isinstance(v, list):
            for x in v:
                push(x)
        elif isinstance(v, dict):
            nm = v.get('constraint') or v.get('text') or v.get('description') or v.get('statement') or v.get('detail') or v.get('rule')
            if isinstance(nm, str) and clean_text(nm, False):
                s = clean_text(nm, False)
                code = clean_text(v.get('id') or v.get('code') or '', False)
                if code and code not in s:
                    s = code + ': ' + s
                if s[:500] not in out:
                    out.append(s[:500])
            else:
                for kk, vv in v.items():
                    if isinstance(vv, (str, list, dict)):
                        push(vv)

    if isinstance(raw, dict):
        for path, d in _iter_dicts(raw, max_depth=3):
            if any(_nk(seg) in _CONTRACT_LIKE_KEYS for seg in path):
                continue
            for k, v in d.items():
                if _nk(k) in {_nk(n) for n in _CONSTRAINT_KEYS}:
                    push(v)
    return out[:40]


def collect_scenario(raw):
    if not isinstance(raw, dict):
        return None
    for k in ('scenario', 'bounded_scenario', 'proposal_scenario', 'evaluation_scenario', '场景'):
        v = raw.get(k)
        if isinstance(v, dict):
            try:
                s = json.loads(json.dumps(v, ensure_ascii=False))
            except (TypeError, ValueError):
                continue
            if isinstance(s, dict):
                return s
    return None


def question_breakdown(scope, question):
    """Structured decomposition of the research question (PICO/PICOC elements when supplied, else heuristic)."""
    q = clean_text(question, False)
    bd = {'question': q, 'framework': 'provided', 'population': '', 'intervention': '', 'comparison': '',
          'outcome': '', 'context': '', 'study_designs': list(scope.get('study_types') or []),
          'timeframe': {'from': scope.get('year_min'), 'to': scope.get('year_max')},
          'languages': list(scope.get('language') or []), 'concepts': [], 'method': '',
          'decomposition_status': 'missing_question'}
    for k in ('population', 'intervention', 'comparison', 'outcome', 'context'):
        v = clean_text(scope.get(k), False)
        if v:
            bd[k] = v[:300]
    if any(bd[k] for k in ('population', 'intervention', 'outcome')):
        bd['method'] = 'PICO/PICOC fields supplied in the case scope'
    elif q:
        bd['framework'] = 'heuristic'
        bd['method'] = 'heuristic regex decomposition of the question text; verify elements manually'
        if has_cjk(q):
            m = re.search(r'在(.{1,40}?)(?:中|人群|患者|对象)[，,]?\s*(.+?)(?:是否|能否|会不会|与|对)(.+?)(?:有|存在)?(?:何|什么)?(?:影响|作用|关联|关系|效果|疗效)', q)
            if m:
                bd['population'], bd['intervention'], bd['outcome'] = m.group(1).strip()[:120], m.group(2).strip()[:120], m.group(3).strip()[:120]
            else:
                parts = [p.strip() for p in re.split(r'[，。；：、！？]', q) if p.strip()]
                if len(parts) >= 2:
                    bd['population'] = parts[0][:120]
                    bd['outcome'] = parts[-1][:120]
        else:
            m = re.search(r'(?i)\bin\s+([^,;?.]{2,80}?)[,;]?\s*(?:does|do|is|are|can|will|whether)\s+(.{2,80}?)\s+(affect\w*|influenc\w*|impact\w*|improv\w*|reduc\w*|alter\w*|chang\w*|associat\w*|relat\w*|compar\w*|predic\w*)\s+(.{2,100}?)(?:\?|$)', q)
            if m:
                bd['population'], bd['intervention'], bd['outcome'] = m.group(1).strip(), m.group(2).strip(), m.group(4).strip()
            else:
                m2 = re.search(r'(?i)(?:effect|effects|impact|influence|role)\s+of\s+(.{2,80}?)\s+on\s+(.{2,100}?)(?:\s+in\s+(.{2,80}?))?(?:\?|$)', q)
                if m2:
                    bd['intervention'], bd['outcome'] = m2.group(1).strip(), m2.group(2).strip()
                    if m2.group(3):
                        bd['population'] = m2.group(3).strip()
    terms = []
    try:
        terms = derive_terms(q, scope).get('terms') or []
    except Exception:
        terms = []
    bd['concepts'] = [{'id': 'C' + str(i + 1).zfill(2), 'term': t} for i, t in enumerate(terms[:12])]
    if any(bd[k] for k in ('population', 'intervention', 'outcome')):
        bd['decomposition_status'] = 'structured'
    elif terms:
        bd['decomposition_status'] = 'terms_only'
    return bd


def build_result(raw, case_path='case.json', overrides=None, protocol=None, task_text=None, fulltext_dirs=None):
    """Run the full SLR pipeline on a parsed case and return the result dictionary."""
    overrides = overrides if isinstance(overrides, dict) else {}
    case_dir = str(Path(case_path).resolve().parent) if case_path else '.'
    raw_items, rec_info = find_record_items(raw)
    has_real_case = bool(case_path) and Path(case_path).is_file()
    search_dirs = default_search_dirs(case_dir, fulltext_dirs) if (fulltext_dirs or has_real_case) else []
    material_files = discover_material_files(case_dir, search_dirs) if search_dirs else []
    records_all, issues, remap = normalize_records(raw_items, case_dir, search_dirs)
    kept, duplicates, possible = deduplicate(records_all)
    scope, scope_notes = collect_scope(raw)
    protocol_changes = []
    if protocol:
        protocol_changes += apply_protocol_overlay(scope, protocol)
    if isinstance(overrides.get('protocol'), dict):
        protocol_changes += apply_protocol_overlay(scope, overrides['protocol'])
    question = clean_text(scope.get('question'), False)
    question_origin = 'case' if question else 'missing'
    if not question and task_text:
        q = question_from_task(task_text)
        if q:
            question = q
            scope['question'] = q
            question_origin = 'task_text'
    crit_texts = []
    for k in _CRITERIA_KEYS:
        for item in scope.get(k) or []:
            crit_texts.append(json.dumps(item, ensure_ascii=False))
    zh = _zh_hint(question, ' '.join(crit_texts))
    criteria_info = build_criteria(scope, question)
    case_constraints = collect_case_constraints(raw)
    scenario = collect_scenario(raw)
    qbd = question_breakdown(scope, question)
    material_info = materials_summary(material_files, records_all)
    screening = screen_records(kept, criteria_info, overrides)
    rounds = screening['rounds']
    prisma = compute_prisma(len(records_all), duplicates, rounds, kept)
    inc_set = set(prisma['included_ids'])
    included_recs = [r for r in kept if r['id'] in inc_set]
    rubric = load_rubric()
    q_over = overrides.get('quality') if isinstance(overrides.get('quality'), dict) else {}
    q_recs = q_over.get('records') if isinstance(q_over.get('records'), dict) else q_over
    appraisals = []
    for r in included_recs:
        ov = q_recs.get(r['id']) if isinstance(q_recs, dict) else None
        appraisals.append(appraise_record(r, rubric, ov if isinstance(ov, dict) and isinstance(ov.get('dimensions'), dict) else None))
    app_by = {a['record_id']: a for a in appraisals}
    extractions = [extract_study(r) for r in included_recs]
    ext_conf = [dict(e, quality_grade=app_by[e['record_id']]['grade']) for e in extractions]
    conflicts = detect_conflicts(included_recs, ext_conf)
    synthesis = build_synthesis(zh, included_recs, appraisals, extractions, conflicts)
    search = build_search(scope, question, records_all, prisma['included_ids'])
    gaps = detect_gaps(zh, question, scope, records_all, included_recs, extractions, conflicts, appraisals, prisma)
    ext_by = {e['record_id']: e for e in extractions}
    matrix = []
    for r in included_recs:
        a = app_by[r['id']]
        e = ext_by[r['id']]
        matrix.append({
            'record_id': r['id'], 'citation': e['citation'], 'fields': e['fields'], 'missing_fields': e['missing_fields'],
            'quality': {'grade': a['grade'], 'total': a['total'], 'max': a['max'], 'basis': a['basis'],
                        'provisional': a['provisional'], 'weight': a['weight'], 'grade_meaning': a['grade_meaning'],
                        'dimension_scores': {d['id']: d['score'] for d in a['dimensions']}},
            'evidence_locators': [item.get('locator') for item in e['fields'].values() if isinstance(item, dict) and item.get('locator')]})
    sources = _build_sources(records_all, duplicates, rounds, appraisals, extractions)
    records_out = _trim_records(sources)
    reviewer_counts = {}
    for stage in ('title_abstract', 'fulltext'):
        for d in rounds[stage]:
            rv = d.get('reviewer') or 'unknown'
            reviewer_counts[stage + ':' + rv] = reviewer_counts.get(stage + ':' + rv, 0) + 1
    lang = 'zh' if zh else 'en'
    protocol_out = {
        'review_type': 'systematic_literature_review', 'title': _review_title(raw), 'question': question,
        'language': lang, 'scope': _scope_public(scope), 'provided_protocol_text': list(scope.get('protocol_text') or []),
        'criteria': criteria_info['criteria'],
        'criteria_inventory': criteria_info.get('inventory') or [],
        'criteria_version': criteria_info['version'], 'explicit_criteria_count': criteria_info['explicit_count'],
        'derived_criteria_count': criteria_info['derived_count'], 'unchecked_clauses': criteria_info['unchecked_clauses'],
        'priority_policy': criteria_info['priority_policy'], 'stage_order': ['title_abstract', 'fulltext'],
        'registration': 'not_registered',
        'deviation_policy': 'Protocol overlays and agent decisions are listed in change_log; a decision never replaces the rule result silently (the overridden value is preserved).',
    }
    screening_out = {
        'design': 'two_round_rule_engine_with_provided_and_override_precedence', 'rounds': rounds,
        'disagreements': screening['disagreements'], 'override_issues': screening['override_issues'],
        'override_changes': screening['override_changes'], 'decision_sources': reviewer_counts,
        'precedence': 'agent override (validated; exclude requires reason_code and reason) > case-provided screening decision > rule engine',
        'reason_catalog': screening.get('reason_catalog', {}),
        'excluded_reason_ids': screening.get('excluded_reason_ids', {}),
        'deduplicated_input_ids': [r['id'] for r in kept]}
    uncertainty = _build_uncertainty(zh, question, criteria_info, records_all, rec_info, issues, possible,
                                     screening, prisma, appraisals, conflicts, search, scope_notes, duplicates)
    summary_text = _executive_summary(zh, question, prisma, synthesis, conflicts, gaps, uncertainty)
    constraints = _constraints(zh, scope, criteria_info, search, prisma, records_all, uncertainty, conflicts, case_constraints)
    proposal = _bounded_proposal(zh, question, prisma, synthesis, conflicts, gaps, uncertainty, criteria_info, search, case_constraints, scenario)
    grades = {}
    for a in appraisals:
        grades[a['grade']] = grades.get(a['grade'], 0) + 1
    bases = {}
    for a in appraisals:
        bases[a['basis']] = bases.get(a['basis'], 0) + 1
    quality_out = {
        'rubric': {'name': rubric.get('name'), 'scale': rubric.get('scale'), 'grade_bands': rubric.get('grade_bands'),
                   'dimensions': [{'id': s['id'], 'label_zh': s.get('label_zh'), 'label_en': s.get('label_en'), 'max': 2} for s in rubric.get('dimensions', [])]},
        'assessments': appraisals,
        'summary': {'included_appraised': len(appraisals), 'grades': grades, 'basis_counts': bases,
                    'provisional_ids': [a['record_id'] for a in appraisals if a.get('provisional')]},
    }
    method_counts = {}
    for d in duplicates:
        basis = d.get('match_basis') or ('doi' if str(d.get('reason', '')).startswith('same_doi') else 'title')
        method_counts[basis] = method_counts.get(basis, 0) + 1
    dedup_out = {'identified': len(records_all), 'unique': len(kept), 'duplicates_removed': len(duplicates),
                 'duplicates': duplicates, 'possible_duplicates': possible,
                 'clusters': [{'kept_id': r['id'], 'merged_ids': list(r['_merged_ids']),
                               'merged_field_provenance': [{'id': d['id'], 'merged_fields': d.get('merged_fields', [])}
                                                           for d in duplicates if d.get('merged_into') == r['id']]}
                              for r in kept if r.get('_merged_ids')],
                 'method_counts': method_counts,
                 'method': 'Exact valid-DOI match first, then normalized-title match (>=12 chars) with compatible year and first author; richest record kept; merged ids and filled fields recorded.'}
    change_log = _change_log(protocol_changes, screening, remap, question_origin, overrides)

    def _chg(typ, detail, extra=None):
        e = {'id': 'CH' + str(len(change_log) + 1).zfill(2), 'type': typ, 'detail': detail}
        if extra:
            e.update(extra)
        change_log.append(e)

    for r in records_all:
        for f in r.get('_flags', []):
            if f.startswith('fulltext_loaded_from_file:') or f.startswith('fulltext_auto_matched:'):
                _chg('source_material_loaded', 'Record ' + r['id'] + ': ' + f, {'record_id': r['id']})
    if material_files:
        _chg('material_files_discovered', str(len(material_files)) + ' candidate source file(s) discovered for full-text matching.')
    if case_constraints:
        _chg('case_constraints_registered', str(len(case_constraints)) + ' case-supplied constraint(s) registered in constraints and bounded_proposal.supplied_constraints.')
    contract_info = parse_contract(raw, task_text)
    if contract_info.get('source') in ('task', 'case+task'):
        _chg('contract_from_task_text', 'Output contract fields were read from the task text (' + str(contract_info.get('task_extract') or 'section') + '); total declared fields=' + str(len(contract_info.get('fields') or [])) + '.')
    result = {
        'case_id': _case_id(raw, case_path), 'skill': SKILL, 'skill_version': SKILL_VERSION,
        'status': 'ok', 'status_detail': '', 'language': lang,
        'research_question': {'text': question, 'language': lang, 'source': question_origin, 'is_empty': not question},
        'question_breakdown': qbd,
        'executive_summary': summary_text,
        'protocol': protocol_out, 'search_strategy': search, 'deduplication': dedup_out, 'screening': screening_out,
        'prisma': prisma, 'quality_appraisal': quality_out, 'evidence_matrix': matrix, 'synthesis': synthesis,
        'confidence': _confidence_overview(synthesis, conflicts, appraisals), 'conflicts': conflicts,
        'research_gaps': gaps, 'constraints': constraints, 'bounded_proposal': proposal,
        'uncertainty': uncertainty, 'sources': sources, 'records': records_out,
        'materials': material_info,
        'report': '', 'verification': {}, 'contract': {},
        'change_log': change_log,
    }
    resolve_contract(result, contract_info, overrides, raw)
    verification = verify_result(result, records_all)
    result['verification'] = verification
    if not verification.get('ok'):
        failed = verification.get('failed') or []
        result['status'] = 'partial'
        result['status_detail'] = 'Pipeline completed with ' + str(len(failed)) + ' failed self-check(s): ' + ', '.join(failed[:8])
    else:
        result['status_detail'] = 'Pipeline completed; PRISMA identities hold, evidence quotes/locators match supplied record text, contract fields are present.'
    result['report'] = build_report(result)
    return result
