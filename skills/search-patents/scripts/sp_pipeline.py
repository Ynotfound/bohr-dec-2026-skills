"""Bundle validation, deterministic pipeline build and output-contract preservation."""
import hashlib
import json
import re

import sp_family
import sp_legal
import sp_numbers
import sp_search

VERSION = 'search-patents/1.0'

UNC_MESSAGES = {
    'U-FAMILY-NONEXHAUSTIVE': '同族仅按可观察链接归并，非穷尽；未见链接不代表不存在同族成员。',
    'U-CLAIM-SCOPE-NOT-COMPARED': '同族成员权利要求范围未逐项比对，不假定相同。',
    'U-CLAIM-VERSIONS-DIFFER': '同一记录存在多个权利要求版本且文本不同；逐版本保留来源与日期，不合并为单一范围。',
    'U-OCR-BOUNDARY': 'OCR 合并文本或边界不清；文本非逐字保证，引用前需回看原件。',
    'U-LICENSE-YELLOW': '黄级来源：仅展示元数据与不超过 160 字符的短引，全文未展示。',
    'U-LEGAL-UNVERIFIED': '当前官方法律状态未核验；仅记录语料观察值（非官方登记）。',
    'U-LEGAL-NO-OBSERVATION': '语料中没有该专利的法律状态观察；当前状态未知。',
    'U-LEGAL-CONFLICT': '观察到的法律状态互相冲突；已并列保留，不按多数或时间裁决，需人工核对官方登记。',
    'U-LEGAL-STALE': '法律状态观察已超过 stale_days 或日期缺失/晚于案件日期，可能滞后。',
    'U-LEGAL-RESTRICTED-OBSERVATION': '部分法律状态观察来自红级受限来源，未展示也未作为依据。',
    'U-KIND-NOT-MATCHED': '查询 kind code 与该号已有 kind 不同；按同号不同版本提示，未当作完全一致。',
    'U-JURISDICTION-INFERRED': '查询号码无国家/组织前缀，按数字核心在语料中匹配得到。',
    'U-JURISDICTION-AMBIGUOUS': '无前缀查询在多个国家/组织代码下均命中，全部列出并标歧义。',
    'U-CHECK-DIGIT-MISMATCH': '查询与记录的校验位不一致，需核对号码录入。',
    'U-NO-MATCH': '在登记语料范围内未命中；已给出接近项或说明无接近项，未补造文献。',
    'U-NEAR-MISS': '存在数字核心相同但国家/组织不同的号码，仅作接近提示、不计为命中。',
    'U-RESTRICTED-WITHHELD': '红级受限来源可能相关的条目已隐去，不展示原文，需授权环境查阅。',
    'U-DATE-MISSING': '记录缺少可用于日期过滤的有效日期，未被日期范围筛除但需复核。',
    'U-METADATA-MISSING': '记录缺少标题或摘要等元数据，按现有字段计分并提示。',
    'U-NUMBER-INVALID': '号码查询无法解析，未执行检索；诊断见 normalized.diagnostics。',
    'U-TOPIC-EMPTY': '主题查询缺少可用词项/分类号/申请人/引证种子，未执行检索。',
    'U-SCREENED-OUT': '存在得分低于阈值或日期超出范围的记录，原因见 screened_out。',
    'U-FAMILY-MEMBER-LINKED': '非号码直接命中的同族成员因可观察链接列入，排名较低。',
}

CONTRACT_ALIASES = {
    'case_id': 'case_id', 'caseid': 'case_id', 'case': 'case_id',
    'query_results': 'query_results', 'query_result': 'query_results',
    'search_results': 'query_results', 'search_result': 'query_results',
    'results': 'query_results', 'result': 'query_results', 'queries': 'query_results',
    'candidates': 'candidates', 'candidate_set': 'candidates', 'candidate_list': 'candidates',
    'hits': 'candidates', 'records': 'candidates', 'ordered_candidates': 'candidates',
    'evidence': 'evidence', 'evidence_records': 'evidence', 'evidence_log': 'evidence',
    'provenance': 'evidence', 'trace': 'evidence', 'evidence_record': 'evidence',
    'sources': 'sources', 'source_index': 'sources', 'source_registry': 'sources',
    'data_sources': 'sources', 'source_list': 'sources',
    'status': 'status', 'run_status': 'run_status', 'state': 'status', 'run_state': 'status',
    'uncertainty': 'uncertainties', 'uncertainties': 'uncertainties', 'risks': 'uncertainties',
    'risk_notes': 'uncertainties',
    'limitations': 'limitations', 'notes': 'limitations', 'caveats': 'limitations',
    'missing_and_limits': 'limitations',
    'summary': 'summary', 'statistics': 'summary', 'counts': 'summary',
    'families': 'families', 'family_index': 'families', 'patent_families': 'families',
    'legal_status': 'legal_status', 'legal_status_summary': 'legal_status', 'legal_status_notes': 'legal_status',
    'restricted_items': 'restricted_items', 'restricted': 'restricted_items',
    'change_log': 'change_log', 'changes': 'change_log', 'revisions': 'change_log',
    'output_contract': 'output_contract', 'contract_mapping': 'contract_mapping',
    'pipeline': 'pipeline', 'as_of': 'as_of', 'min_score': 'min_score',
}


class BundleError(Exception):
    def __init__(self, issues):
        self.issues = issues
        super().__init__('; '.join(str(i.get('message', i)) for i in (issues or [])[:5]))


def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def sha256_hex(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def dump_pretty(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + '\n'


def load_json(path):
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError as e:
        raise BundleError([{'code': 'SP-IO-READ', 'message': '无法读取文件: %s (%s)' % (path, e)}])
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        raise BundleError([{'code': 'SP-IO-ENCODING', 'message': '文件不是有效 UTF-8: %s (%s)' % (path, e)}])
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise BundleError([{'code': 'SP-IO-JSON',
                            'message': 'JSON 解析失败 %s 第%d行第%d列: %s' % (path, e.lineno, e.colno, e.msg)}])
    if not isinstance(data, dict):
        raise BundleError([{'code': 'SP-IO-TYPE', 'message': 'JSON 顶层必须是对象: %s' % path}])
    return data


def _iter_number_items(raw):
    items = []
    if raw is None:
        return items
    if isinstance(raw, str):
        return [(None, raw)]
    if isinstance(raw, dict):
        if 'value' in raw or 'number' in raw:
            return [(raw.get('type') or raw.get('role'), raw.get('value') or raw.get('number'))]
        for k in raw:
            v = raw[k]
            if isinstance(v, list):
                for x in v:
                    items.append((k, x))
            else:
                items.append((k, v))
        return items
    if isinstance(raw, list):
        for x in raw:
            if isinstance(x, dict):
                items.append((x.get('type') or x.get('role'), x.get('value') or x.get('number')))
            else:
                items.append((None, x))
    return items


def _prepare_record(rec, index, rid, registry, as_of, warnings):
    fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
    kind = rec.get('kind')
    if kind not in ('patent', 'literature'):
        kind = 'patent' if (rec.get('numbers') or fields.get('numbers')) else 'literature'
        warnings.append({'code': 'SP-RECORD-KIND-INFERRED', 'scope': rid,
                         'message': '记录 %s 未声明 kind，推断为 %s' % (rid, kind)})
    source_id = str(rec.get('source_id') or fields.get('source_id') or 'unregistered')
    src = registry.get(source_id)
    rec_level = None
    restrictions = rec.get('restrictions')
    if isinstance(restrictions, dict):
        rec_level = sp_legal.normalize_level(restrictions.get('license_level'))
    if rec_level is None:
        rec_level = sp_legal.normalize_level(rec.get('license_level'))
    if src is None:
        registry[source_id] = {
            'source_id': source_id,
            'name': str(rec.get('source_name') or ('未登记来源 ' + source_id)),
            'version': str(rec.get('source_version') or 'unknown'),
            'query_date': as_of, 'license_level': 'yellow',
            'license': '未登记许可，按黄级降级',
            'display_policy': sp_legal.display_policy('yellow'),
            'notes': '由运行过程补建的隐式来源', 'implicit': True,
        }
        warnings.append({'code': 'SP-LICENSE-UNREGISTERED', 'scope': rid,
                         'message': '记录 %s 的来源 %s 未在 sources 登记；按 yellow 降级，仅元数据与短引' % (rid, source_id)})
        level = sp_legal.stricter_level(rec_level, 'yellow') if rec_level else 'yellow'
    else:
        level = sp_legal.stricter_level(rec_level, src['license_level']) if rec_level else src['license_level']
    locators = []

    def add_loc(v):
        if isinstance(v, str) and v.strip() and v.strip() not in locators:
            locators.append(v.strip())

    add_loc(rec.get('source_locator'))
    add_loc(fields.get('source_locator'))
    for v in (rec.get('locators') or []):
        add_loc(v)
    for v in (fields.get('locators') or []):
        add_loc(v)
    claim_versions = []
    for cv in rec.get('claim_versions') or []:
        if not isinstance(cv, dict):
            continue
        c = dict(cv)
        c['source_locator'] = str(c.get('source_locator') or '').strip()
        add_loc(c['source_locator'])
        c['as_of'], _ = sp_legal.parse_date(c.get('as_of'))
        c['verbatim'] = bool(c.get('verbatim', True))
        c['ocr_boundary'] = bool(c.get('ocr_boundary') or fields.get('ocr_boundary'))
        claim_versions.append(c)
    observations = []
    for ob in (rec.get('legal_status_observations') or []):
        if isinstance(ob, dict):
            o = dict(ob)
            o['source_locator'] = str(o.get('source_locator') or '').strip()
            add_loc(o['source_locator'])
            observations.append(o)
        else:
            observations.append(ob)
    family_links = []
    for lk in (rec.get('family_links') or []):
        if isinstance(lk, dict):
            lk2 = dict(lk)
            lk2['locator'] = str(lk2.get('locator') or '').strip()
            add_loc(lk2['locator'])
            family_links.append(lk2)
        else:
            family_links.append(lk)
    ocr_boundary = bool(rec.get('ocr_boundary') or fields.get('ocr_boundary'))
    numbers = []
    raw_numbers = rec.get('numbers') if rec.get('numbers') is not None else fields.get('numbers')
    for declared, raw in _iter_number_items(raw_numbers):
        if raw in (None, ''):
            continue
        n = sp_numbers.normalize_number(raw, declared_type=(declared or None))
        n['locator'] = rec.get('source_locator') or fields.get('source_locator') or ''
        numbers.append(n)
    if not locators:
        add_loc('records[%s]' % rid)
        warnings.append({'code': 'SP-LOCATOR-MISSING', 'scope': rid,
                         'message': '记录 %s 缺少 source_locator，使用结构定位 records[%s]' % (rid, rid)})
    dates = {}
    for key in ('priority_date', 'filing_date', 'publication_date', 'grant_date'):
        if fields.get(key) not in (None, ''):
            iso, _ = sp_legal.parse_date(fields.get(key))
            dates[key] = iso
    return {
        'record_id': rid, 'index': index, 'kind': kind, 'source_id': source_id,
        'license_level': level, 'fields': fields, 'numbers': numbers,
        'claim_versions': claim_versions, 'legal_status_observations': observations,
        'family_links': family_links, 'family_id_observed': rec.get('family_id_observed'),
        'locators': locators, 'ocr_boundary': ocr_boundary,
        'ocr_note': str(fields.get('ocr_note') or rec.get('ocr_note') or ''),
        'dates': dates,
        'claim_version_diff': len({str(c.get('text') or '') for c in claim_versions
                                   if str(c.get('text') or '').strip()}) > 1,
    }


def validate_bundle(data):
    issues = []
    warnings = []

    def warn(code, message, scope='bundle'):
        warnings.append({'code': code, 'scope': scope, 'message': message})

    if not isinstance(data, dict):
        raise BundleError([{'code': 'SP-BUNDLE-TYPE', 'message': 'bundle 顶层必须是 JSON 对象'}])
    case_id = data.get('case_id')
    if not isinstance(case_id, str) or not case_id.strip():
        case_id = str(case_id).strip() if case_id not in (None, '') else 'unspecified-case'
        warn('SP-CASE-ID-MISSING', 'bundle 缺少 case_id，使用占位值并在结果中标注')
        issues.append({'code': 'SP-CASE-ID-MISSING', 'message': 'bundle 缺少 case_id'})
    else:
        case_id = case_id.strip()
    as_of_raw = data.get('as_of')
    as_of, _ = sp_legal.parse_date(as_of_raw) if as_of_raw else (None, False)
    if as_of is None:
        warn('SP-ASOF-MISSING', 'bundle 缺少有效 as_of 日期；过期判断与证据日期可能不完整')
    stale_days = data.get('stale_days', 180)
    if not isinstance(stale_days, int) or isinstance(stale_days, bool) or stale_days <= 0:
        warn('SP-STALE-DAYS-BAD', 'stale_days 非正整数，改用 180')
        stale_days = 180
    min_score = data.get('min_score', 1.0)
    if not isinstance(min_score, (int, float)) or isinstance(min_score, bool) or min_score < 0:
        warn('SP-MIN-SCORE-BAD', 'min_score 非数字，改用 1.0')
        min_score = 1.0
    registry = {}
    sources_in = data.get('sources')
    if sources_in is not None and not isinstance(sources_in, list):
        warn('SP-SOURCES-TYPE', 'sources 不是数组，已忽略')
        sources_in = []
    for i, src in enumerate(sources_in or []):
        if not isinstance(src, dict):
            warn('SP-SOURCE-INVALID', 'sources[%d] 不是对象，已忽略' % i)
            continue
        sid = str(src.get('source_id') or '').strip()
        if not sid:
            warn('SP-SOURCE-ID-MISSING', 'sources[%d] 缺少 source_id，已忽略' % i)
            continue
        if sid in registry:
            warn('SP-SOURCE-DUPLICATE', 'source_id 重复: %s（保留首个）' % sid, sid)
            continue
        level = sp_legal.normalize_level(src.get('license_level'))
        if level is None:
            level = 'yellow'
            warn('SP-LICENSE-MISSING', '来源 %s 缺少有效 license_level，按 yellow 降级' % sid, sid)
        query_date, _ = sp_legal.parse_date(src.get('query_date') or src.get('accessed')
                                            or src.get('as_of') or as_of)
        if query_date is None:
            warn('SP-SOURCE-DATE-MISSING', '来源 %s 缺少查询日期 query_date' % sid, sid)
        if src.get('version') in (None, ''):
            warn('SP-SOURCE-VERSION-MISSING', '来源 %s 缺少版本 version' % sid, sid)
        registry[sid] = {
            'source_id': sid, 'name': str(src.get('name') or sid),
            'version': str(src.get('version') or 'unknown'),
            'query_date': query_date, 'license_level': level,
            'license': str(src.get('license') or ''),
            'display_policy': sp_legal.display_policy(level),
            'notes': str(src.get('notes') or ''), 'implicit': False,
        }
    records_in = data.get('records')
    if not isinstance(records_in, list):
        raise BundleError([{'code': 'SP-BUNDLE-RECORDS', 'message': 'bundle.records 必须是数组'}])
    records = []
    seen_ids = set()
    for i, rec in enumerate(records_in):
        if not isinstance(rec, dict):
            issues.append({'code': 'SP-RECORD-INVALID', 'message': 'records[%d] 不是对象，已跳过' % i})
            continue
        rid = rec.get('record_id')
        if not isinstance(rid, str) or not rid.strip():
            issues.append({'code': 'SP-RECORD-ID-MISSING', 'message': 'records[%d] 缺少 record_id，已跳过' % i})
            continue
        rid = rid.strip()
        if rid in seen_ids:
            issues.append({'code': 'SP-RECORD-ID-DUPLICATE', 'message': 'record_id 重复: %s（保留首个）' % rid})
            continue
        seen_ids.add(rid)
        records.append(_prepare_record(rec, i, rid, registry, as_of, warnings))
    if not records:
        raise BundleError([{'code': 'SP-BUNDLE-EMPTY', 'message': 'bundle.records 为空或全部无效，无法检索'}])
    queries_in = data.get('queries')
    if not isinstance(queries_in, list):
        raise BundleError([{'code': 'SP-BUNDLE-QUERIES', 'message': 'bundle.queries 必须是数组'}])
    queries = []
    seen_q = set()
    for i, q in enumerate(queries_in):
        if not isinstance(q, dict):
            issues.append({'code': 'SP-QUERY-INVALID', 'message': 'queries[%d] 不是对象，已跳过' % i})
            continue
        qid = str(q.get('query_id') or 'Q%d' % (i + 1)).strip()
        if qid in seen_q:
            newid = '%s-%d' % (qid, i + 1)
            issues.append({'code': 'SP-QUERY-ID-DUPLICATE', 'message': 'query_id 重复: %s，改用 %s' % (qid, newid)})
            qid = newid
        seen_q.add(qid)
        qq = dict(q)
        qq['query_id'] = qid
        queries.append(qq)
    if not queries:
        warn('SP-QUERIES-EMPTY', 'bundle.queries 为空；结果只含说明')
        issues.append({'code': 'SP-QUERIES-EMPTY', 'message': 'bundle.queries 为空'})
    return {'case_id': case_id, 'as_of': as_of, 'stale_days': stale_days,
            'min_score': float(min_score), 'sources': registry, 'records': records,
            'queries': queries, 'warnings': warnings, 'issues': issues,
            'output_contract': data.get('output_contract'),
            'synthetic': bool(data.get('synthetic')),
            'bundle_version': data.get('bundle_version', 1)}


def build_core(data):
    val = validate_bundle(data)
    registry = val['sources']
    as_of = val['as_of']
    stale_days = val['stale_days']
    records = val['records']
    by_id = {r['record_id']: r for r in records}
    warnings = list(val['warnings'])
    issues = list(val['issues'])
    patents = [{'record_id': r['record_id'], 'numbers': r['numbers'],
                'family_links': r['family_links'], 'family_id_observed': r['family_id_observed'],
                'source_locator': r['locators'][0] if r['locators'] else ''}
               for r in records if r['kind'] == 'patent']
    fam = sp_family.build_families(patents)
    legal_by_id = {}
    for r in records:
        if r['kind'] == 'patent':
            legal_by_id[r['record_id']] = sp_legal.assess_legal(
                r['record_id'], r['legal_status_observations'], registry, as_of, stale_days)

    def gated_text(text, limit):
        s = str(text)
        if len(s) > limit:
            return s[:limit], True
        return s, False

    def restricted_entry(rec, potential=False):
        src = registry[rec['source_id']]
        return {'record_id': rec['record_id'], 'source_id': rec['source_id'],
                'source_name': src['name'], 'license_level': 'red',
                'reason': 'license_level_red_no_display', 'potential_match': bool(potential),
                'note': '红级受限来源：未展示标题、摘要或原文，未作为检索依据；需在授权环境查阅。'}

    def base_hit(rec, rank, score, match_basis, flags):
        level = rec['license_level']
        pol = sp_legal.display_policy(level)
        fields = rec['fields']
        title = None
        abstract = None
        claims_excerpt = None
        truncated = {}
        if level in ('green', 'yellow'):
            raw_title = str(fields.get('title') or '').strip()
            if raw_title:
                title, cut = gated_text(raw_title, sp_legal.YELLOW_TITLE_LIMIT if level == 'yellow' else 400)
                if cut:
                    truncated['title'] = True
            raw_abs = str(fields.get('abstract') or '').strip()
            if raw_abs:
                abstract, cut = gated_text(raw_abs, pol['abstract_limit'])
                if cut:
                    truncated['abstract'] = True
            raw_claims = str(fields.get('claims_text') or '').strip()
            if raw_claims:
                claims_excerpt, cut = gated_text(raw_claims, pol['claims_limit'])
                if cut:
                    truncated['claims_excerpt'] = True
        cv_out = []
        for cv in rec['claim_versions']:
            entry = {'version_id': cv.get('version_id'), 'as_of': cv.get('as_of'),
                     'kind': cv.get('kind'), 'source_locator': cv.get('source_locator'),
                     'verbatim': cv.get('verbatim'), 'ocr_boundary': cv.get('ocr_boundary')}
            if level in ('green', 'yellow') and str(cv.get('text') or '').strip():
                lim = 240 if level == 'green' else sp_legal.YELLOW_QUOTE_LIMIT
                txt, cut = gated_text(str(cv.get('text')), lim)
                entry['text_excerpt'] = txt
                if cut:
                    entry['text_truncated'] = True
            else:
                entry['text_withheld'] = True
            cv_out.append(entry)
        flags = set(flags)
        if level == 'yellow':
            flags.add('U-LICENSE-YELLOW')
        if rec['ocr_boundary']:
            flags.add('U-OCR-BOUNDARY')
        if rec['claim_version_diff']:
            flags.add('U-CLAIM-VERSIONS-DIFFER')
        if rec['kind'] == 'patent':
            flags.add('U-FAMILY-NONEXHAUSTIVE')
            flags.update(legal_by_id[rec['record_id']]['uncertainty_codes'])
        fam_info = fam['by_record'].get(rec['record_id'])
        fam_public = None
        if fam_info is not None:
            fam_public = {k: fam_info[k] for k in ('observed_family_id', 'members', 'link_bases',
                                                   'shared_priority_keys', 'scope', 'exhaustive',
                                                   'claim_scope_equal', 'link_scope', 'is_singleton', 'note')}
        src = registry[rec['source_id']]
        src_public = {'source_id': src['source_id'], 'name': src['name'], 'version': src['version'],
                      'query_date': src['query_date'], 'license_level': src['license_level'],
                      'license': src['license'], 'implicit': src['implicit']}
        withheld = []
        if level == 'yellow':
            withheld = ['full_text', 'full_claims', 'legal_raw_long_quotes']
        flags_sorted = sorted(flags)
        return {
            'record_id': rec['record_id'], 'kind': rec['kind'], 'rank': rank, 'score': score,
            'title': title, 'abstract': abstract, 'claims_excerpt': claims_excerpt,
            'truncated': truncated, 'claim_versions': cv_out,
            'numbers_normalized': [{'raw': n['raw'], 'canonical': n['canonical'], 'base_key': n['base_key'],
                                    'number_type': n['number_type'], 'kind_code': n['kind_code'],
                                    'check_digit': n['check_digit']} for n in rec['numbers']],
            'ipc_cpc': [str(x) for x in (fields.get('ipc_cpc') or rec.get('ipc_cpc') or [])],
            'applicants': [str(x) for x in (fields.get('applicants') or rec.get('applicants') or [])],
            'match_basis': match_basis, 'family': fam_public,
            'legal_status': legal_by_id.get(rec['record_id']),
            'source': src_public,
            'license': {'level': level, 'policy': pol['note'], 'quote_limit': pol['abstract_limit'],
                        'truncated_fields': sorted(truncated), 'fields_withheld': withheld},
            'locators': list(rec['locators']), 'flags': flags_sorted,
            'uncertainty_codes': list(flags_sorted),
            'ocr_boundary': rec['ocr_boundary'], 'ocr_note': rec['ocr_note'],
        }

    def finish_query(base, raw_hits, screened_out, restricted_items, near, notes, extra_flags, rules, force_status=None):
        raw_hits.sort(key=lambda x: (-x[1], x[0]['record_id']))
        hits = []
        for i, (rec, sc, mb, fl) in enumerate(raw_hits, 1):
            hits.append(base_hit(rec, i, sc, mb, fl))
        flags = set(extra_flags)
        for h in hits:
            flags.update(h['flags'])
        if not hits and not restricted_items and force_status is None:
            flags.add('U-NO-MATCH')
        if near:
            flags.add('U-NEAR-MISS')
        if restricted_items:
            flags.add('U-RESTRICTED-WITHHELD')
        if screened_out:
            flags.add('U-SCREENED-OUT')
        if force_status:
            status = force_status
        elif hits:
            status = 'matched'
        elif restricted_items:
            status = 'restricted_only'
        else:
            status = 'no_match'
        base.update({'status': status, 'hits': hits, 'hit_count': len(hits),
                     'screened_out': screened_out, 'restricted_items': restricted_items,
                     'near_misses': near, 'rules_applied': rules,
                     'flags': sorted(flags), 'uncertainty_codes': sorted(flags), 'notes': notes})
        return base

    def run_number_query(q):
        qid = q['query_id']
        raw_number = q.get('number')
        if raw_number in (None, ''):
            raw_number = q.get('text') or q.get('query') or q.get('value') or ''
        qn = sp_numbers.normalize_number(raw_number)
        normalized = {'raw': qn['raw'], 'canonical': qn['canonical'], 'base_key': qn['base_key'],
                      'jurisdiction': qn['jurisdiction'], 'number_type': qn['number_type'],
                      'kind_code': qn['kind_code'], 'check_digit': qn['check_digit'],
                      'diagnostics': qn['diagnostics'], 'needs_review': qn['needs_review']}
        base = {'query_id': qid, 'type': 'number', 'input': {'number': raw_number},
                'normalized': normalized,
                'scope': {'sources_considered': sorted({r['source_id'] for r in records}),
                          'records_considered': len(records),
                          'fields': ['numbers (publication/grant/application/priority)']}}
        invalid_codes = {'SP-NUM-EMPTY', 'SP-NUM-NO-DIGITS', 'SP-NUM-TOO-SHORT', 'SP-NUM-JUNK'}
        if not qn.get('digits') or any(d['code'] in invalid_codes for d in qn['diagnostics']):
            return finish_query(base, [], [], [], [], ['号码查询无法解析，未执行检索；诊断见 normalized.diagnostics。'],
                                ['U-NUMBER-INVALID'], ['NUM-PARSE', 'NUM-INVALID'], force_status='invalid')
        qbase = qn['base_key']
        qdigits = qn['digits']
        qcc = qn['jurisdiction']
        matches = []
        near = []
        for rec in records:
            if rec['kind'] != 'patent':
                continue
            best = None
            for n in rec['numbers']:
                if not n.get('base_key'):
                    continue
                info = {'number_raw': n['raw'], 'canonical': n['canonical'],
                        'number_type': n['number_type'], 'kind_code': n['kind_code'],
                        'check_digit': n['check_digit'], 'record_type_source': n['type_source']}
                if n['base_key'] == qbase:
                    if qn['kind_code'] and n['kind_code'] and qn['kind_code'] == n['kind_code']:
                        cand_score, lvl = 1.0, 'direct_base_kind'
                    elif qn['kind_code'] and n['kind_code'] and qn['kind_code'] != n['kind_code']:
                        cand_score, lvl = 0.9, 'direct_base_kind_diff'
                    elif n['number_type'] == 'priority' or qn['number_type'] == 'priority':
                        cand_score, lvl = 0.92, 'direct_priority'
                    else:
                        cand_score, lvl = 1.0, 'direct_base'
                    if qn['check_digit'] and n['check_digit'] and qn['check_digit'] != n['check_digit']:
                        lvl = lvl + '+check_digit_mismatch'
                        cand_score = min(cand_score, 0.85)
                    cand = (cand_score, lvl, info)
                    if best is None or cand[0] > best[0]:
                        best = cand
                elif qcc is None and n['digits'] == qdigits:
                    info['inferred_jurisdiction'] = n['jurisdiction']
                    cand = (0.95, 'direct_digits_without_country', info)
                    if best is None or cand[0] > best[0]:
                        best = cand
                elif qcc is not None and n['digits'] == qdigits and n['jurisdiction'] != qcc:
                    near.append({'record_id': rec['record_id'], 'number_raw': n['raw'],
                                 'canonical': n['canonical'], 'reason': 'same_digits_other_jurisdiction',
                                 'note': '数字核心相同但国家/组织代码不同，不视为命中'})
            if best is not None:
                matches.append((rec, best))
        extra_flags = []
        if qcc is None and matches:
            extra_flags.append('U-JURISDICTION-INFERRED')
            juris = sorted({m[1][2].get('inferred_jurisdiction') or '?' for m in matches})
            if len(juris) > 1:
                extra_flags.append('U-JURISDICTION-AMBIGUOUS')
        direct_ids = {m[0]['record_id'] for m in matches}
        raw_hits = []
        for rec, (sc, lvl, info) in matches:
            mb = {'match_kind': lvl, 'query_canonical': qn['canonical'], 'query_base_key': qbase,
                  'matched_number': info}
            fl = list(extra_flags)
            if lvl.startswith('direct_base_kind_diff'):
                mb['same_base_kinds'] = sorted({n['kind_code'] for n in rec['numbers']
                                                if n.get('base_key') == qbase and n.get('kind_code')})
                mb['note'] = '同号不同 kind 版本；未当作完全一致。'
                fl.append('U-KIND-NOT-MATCHED')
            if 'check_digit_mismatch' in lvl:
                fl.append('U-CHECK-DIGIT-MISMATCH')
            if lvl == 'direct_priority':
                mb['note'] = '按优先权号/含优先权号码命中，注意与公开号、申请号口径不同。'
            raw_hits.append((rec, sc, mb, fl))
        fam_seen = set(direct_ids)
        family_ids = []
        for rec, _ in matches:
            fi = fam['by_record'].get(rec['record_id'])
            if not fi:
                continue
            for mid in fi['members']:
                if mid not in fam_seen and mid in by_id:
                    fam_seen.add(mid)
                    family_ids.append(mid)
        for mid in family_ids:
            rec = by_id[mid]
            fi = fam['by_record'].get(mid)
            edges = [e for e in (fi['edges'] if fi else []) if e['a'] in direct_ids or e['b'] in direct_ids]
            mb = {'match_kind': 'family_member', 'query_canonical': qn['canonical'],
                  'query_base_key': qbase, 'via_records': sorted(direct_ids & set(fi['members'])) if fi else [],
                  'family_link_bases': sorted({e['basis'] for e in edges}), 'family_edges': edges,
                  'note': '非号码直接命中；仅因可观察同族链接（非穷尽）列入，权利要求范围不假定相同。'}
            raw_hits.append((rec, 0.5, mb, ['U-FAMILY-MEMBER-LINKED']))
        notes = []
        if family_ids:
            notes.append('另有 %d 条同族成员通过可观察链接纳入（排名较低，非号码直接命中，同族非穷尽）。' % len(family_ids))
        if near:
            notes.append('未命中直接号码，但存在 %d 条同数字核心异国/组织号码，仅作接近提示。' % len(near))
        return finish_query(base, raw_hits, [], [], near, notes, extra_flags,
                            ['NUM-PARSE', 'NUM-MATCH', 'FAMILY-OBSERVED', 'LICENSE-GATE'])

    def run_family_query(q):
        fid = str(q.get('family_id') or q.get('text') or q.get('query') or '').strip()
        base = {'query_id': q['query_id'], 'type': 'family', 'input': {'family_id': fid},
                'normalized': {'family_id': fid},
                'scope': {'sources_considered': sorted({r['source_id'] for r in records}),
                          'records_considered': len(records), 'fields': ['family_id_observed', 'observed_family_id']}}
        raw_hits = []
        if fid:
            for rec in records:
                if rec['kind'] != 'patent':
                    continue
                observed = str(rec['family_id_observed'] or '').strip()
                fi = fam['by_record'].get(rec['record_id'])
                if observed == fid:
                    mb = {'match_kind': 'family_id_observed', 'family_query': fid,
                          'note': '按案件给出的观察族标识匹配；不代表完整同族。'}
                    raw_hits.append((rec, 0.8, mb, []))
                elif fi and fi['observed_family_id'] == fid:
                    mb = {'match_kind': 'family_id_assigned', 'family_query': fid,
                          'note': '按本次观察归并结果匹配；非号码直接命中，同族非穷尽。'}
                    raw_hits.append((rec, 0.7, mb, ['U-FAMILY-MEMBER-LINKED']))
        notes = [] if raw_hits else ['未找到匹配的观察族标识：%s（不推断更多成员）。' % (fid or '(空)')]
        return finish_query(base, raw_hits, [], [], [], notes, [],
                            ['FAMILY-OBSERVED', 'LICENSE-GATE'])

    def run_topic_query(q):
        qid = q['query_id']
        text = str(q.get('text') or q.get('query') or q.get('query_text') or '').strip()
        keywords = q.get('keywords')
        if isinstance(keywords, str):
            keywords = [keywords]
        if not keywords:
            keywords = sp_search.derive_terms(text)
            keywords_source = 'derived_from_text'
        else:
            keywords = [str(k) for k in keywords]
            keywords_source = 'declared'
        terms = sp_search.parse_terms(keywords)
        seed_numbers = [str(s) for s in (q.get('seed_numbers') or [])]
        seed_keys = set()
        seed_norm = []
        for s in seed_numbers:
            n = sp_numbers.normalize_number(s)
            seed_norm.append({'raw': s, 'canonical': n['canonical'], 'base_key': n['base_key']})
            if n.get('base_key'):
                seed_keys.add(n['base_key'])
        qmin = q.get('min_score')
        min_score = qmin if isinstance(qmin, (int, float)) and not isinstance(qmin, bool) and qmin >= 0 else val['min_score']
        parsed_query = {'type': 'topic', 'text': text, 'keywords': keywords,
                        'ipc_cpc': [str(x) for x in (q.get('ipc_cpc') or [])],
                        'applicants': [str(x) for x in (q.get('applicants') or [])],
                        'seed_numbers': seed_numbers, 'date_from': q.get('date_from'),
                        'date_to': q.get('date_to'), 'date_field': q.get('date_field')}
        normalized = {'keywords': keywords, 'keywords_source': keywords_source,
                      'parsed_terms': [t['norm'] for t in terms],
                      'ipc_cpc': parsed_query['ipc_cpc'], 'applicants': parsed_query['applicants'],
                      'seed_numbers': seed_norm, 'date_from': parsed_query['date_from'],
                      'date_to': parsed_query['date_to'], 'date_field': parsed_query['date_field'],
                      'min_score': min_score}
        considered = len([r for r in records if r['license_level'] != 'red'])
        base = {'query_id': qid, 'type': 'topic',
                'input': {'text': text, 'keywords': keywords, 'ipc_cpc': parsed_query['ipc_cpc'],
                          'applicants': parsed_query['applicants'], 'seed_numbers': seed_numbers,
                          'date_from': parsed_query['date_from'], 'date_to': parsed_query['date_to']},
                'normalized': normalized,
                'scope': {'sources_considered': sorted({r['source_id'] for r in records if r['license_level'] != 'red'}),
                          'restricted_sources': sorted({r['source_id'] for r in records if r['license_level'] == 'red'}),
                          'records_considered': considered,
                          'fields': ['title', 'keywords', 'abstract', 'claims', 'text', 'ipc_cpc',
                                     'applicants', 'citations', 'dates'],
                          'min_score': min_score}}
        if not terms and not parsed_query['ipc_cpc'] and not parsed_query['applicants'] and not seed_numbers:
            return finish_query(base, [], [], [], [], ['主题查询缺少可用关键词、分类号、申请人与引证种子，未执行检索。'],
                                ['U-TOPIC-EMPTY'], ['SCORE-V1', 'TOPIC-INVALID'], force_status='invalid')
        raw_hits = []
        screened_out = []
        restricted_items = []
        for rec in records:
            if rec['license_level'] == 'red':
                internal = sp_search.score_topic(rec, parsed_query, terms, seed_keys)
                if internal['score'] > 0:
                    restricted_items.append(restricted_entry(rec, potential=internal['score'] >= min_score))
                continue
            res = sp_search.score_topic(rec, parsed_query, terms, seed_keys)
            score = res['score']
            if score <= 0:
                continue
            date_dec, date_info = sp_search.check_date_range(rec, parsed_query)
            base_flags = list(res['flags'])
            if date_dec == 'missing':
                base_flags.append('U-DATE-MISSING')
            if score < min_score:
                screened_out.append({'record_id': rec['record_id'], 'reason': 'below_min_score',
                                     'score': score, 'min_score': min_score, 'basis': res['basis']})
                continue
            if date_dec == 'out':
                screened_out.append({'record_id': rec['record_id'], 'reason': 'date_out_of_range',
                                     'score': score, 'date_filter': date_info})
                continue
            mb = {'match_kind': 'topic_score', 'score_components': res['basis'],
                  'terms_used': res['terms_used'],
                  'date_filter': date_info if date_dec != 'no_filter' else None}
            raw_hits.append((rec, score, mb, base_flags))
        notes = []
        if restricted_items:
            notes.append('存在 %d 条红级受限来源条目可能相关，未展示原文、未作为命中或依据。' % len(restricted_items))
        if screened_out:
            notes.append('有 %d 条记录因低于阈值或日期范围被筛出，原因见 screened_out。' % len(screened_out))
        if not raw_hits and not restricted_items:
            notes.append('检索范围内无命中；未补造文献。')
        res = finish_query(base, raw_hits, screened_out, restricted_items, [], notes, [],
                           ['SCORE-V1', 'DATE-FILTER-V1', 'LICENSE-GATE'])
        for h in res['hits']:
            h['relevance_basis'] = h['match_basis']['score_components']
        return res

    query_results = []
    for q in val['queries']:
        qtype = str(q.get('type') or q.get('kind') or '').strip().lower()
        if not qtype:
            if q.get('number') not in (None, ''):
                qtype = 'number'
            elif q.get('keywords') or q.get('ipc_cpc') or q.get('applicants') or q.get('text'):
                qtype = 'topic'
            elif q.get('family_id'):
                qtype = 'family'
        if qtype in ('number', 'patent_number', 'number_query'):
            query_results.append(run_number_query(q))
        elif qtype in ('topic', 'subject', 'keyword'):
            query_results.append(run_topic_query(q))
        elif qtype in ('family', 'family_id'):
            query_results.append(run_family_query(q))
        else:
            qid = q['query_id']
            flags = ['U-QUERY-TYPE-UNKNOWN', 'U-NO-MATCH']
            query_results.append({
                'query_id': qid, 'type': qtype or 'unknown', 'input': dict(q), 'normalized': None,
                'status': 'invalid', 'hits': [], 'hit_count': 0, 'screened_out': [],
                'restricted_items': [], 'near_misses': [],
                'scope': {'records_considered': 0, 'sources_considered': []},
                'rules_applied': ['QUERY-TYPE'], 'flags': flags, 'uncertainty_codes': flags,
                'notes': ['未知查询类型: %r；支持 number/topic/family。' % qtype]})

    evidence = []
    for qr in query_results:
        hit_ev = []
        for h in qr['hits']:
            hit_ev.append({'record_id': h['record_id'], 'score': h['score'], 'rank': h['rank'],
                           'match_basis': h['match_basis'], 'locators': h['locators'],
                           'source_id': h['source']['source_id'], 'source_name': h['source']['name'],
                           'source_version': h['source']['version'],
                           'query_date': h['source']['query_date'],
                           'license_level': h['license']['level'], 'flags': h['flags'],
                           'rules': qr['rules_applied']})
        evidence.append({'query_id': qr['query_id'], 'type': qr['type'], 'input': qr['input'],
                         'normalized': qr['normalized'], 'status': qr['status'],
                         'scope': qr['scope'], 'rules_applied': qr['rules_applied'],
                         'hit_evidence': hit_ev, 'screened_out': qr['screened_out'],
                         'restricted_items': qr['restricted_items'], 'near_misses': qr['near_misses'],
                         'notes': qr.get('notes', [])})
    cand = {}
    for qr in query_results:
        for h in qr['hits']:
            rid = h['record_id']
            ent = cand.get(rid)
            if ent is None:
                ent = {'record_id': rid, 'kind': h['kind'], 'title': h['title'],
                       'observed_family_id': (h['family'] or {}).get('observed_family_id'),
                       'source_id': h['source']['source_id'], 'license_level': h['license']['level'],
                       'queries': [], 'best_score': 0.0}
                cand[rid] = ent
            ent['queries'].append({'query_id': qr['query_id'], 'score': h['score']})
            if h['score'] > ent['best_score']:
                ent['best_score'] = h['score']
    candidates = sorted(cand.values(), key=lambda c: (-c['best_score'], c['record_id']))
    restricted_all = []
    seen_restricted = {}
    for qr in query_results:
        for item in qr['restricted_items']:
            rid = item['record_id']
            if rid not in seen_restricted:
                ent = dict(item)
                ent['query_ids'] = [qr['query_id']]
                seen_restricted[rid] = ent
                restricted_all.append(ent)
            else:
                seen_restricted[rid]['query_ids'].append(qr['query_id'])
                if item.get('potential_match'):
                    seen_restricted[rid]['potential_match'] = True
    sources_out = []
    for sid in sorted(registry, key=lambda s: (sp_legal.LEVEL_RANK.get(registry[s]['license_level'], 1), s)):
        s = registry[sid]
        entry = dict(s)
        if s['license_level'] == 'green':
            entry['degradation'] = '无降级'
        elif s['license_level'] == 'yellow':
            entry['degradation'] = '仅元数据与不超过 %d 字符的短引' % sp_legal.YELLOW_QUOTE_LIMIT
        else:
            entry['degradation'] = '不展示标题、摘要或原文；仅登记受限条目，需授权环境查阅'
        if s['implicit']:
            entry['degradation'] += '；来源未登记，按黄级降级'
        sources_out.append(entry)
    unc = {}

    def add_unc(code, scope, message):
        unc[(code, str(scope), message)] = True

    for w in warnings:
        add_unc(w['code'], w.get('scope', 'bundle'), w['message'])
    for i in issues:
        add_unc(i['code'], 'bundle', i['message'])
    for qr in query_results:
        for code in qr['uncertainty_codes']:
            add_unc(code, qr['query_id'], UNC_MESSAGES.get(code, '见对应查询结果与依据。'))
    for rid, la in legal_by_id.items():
        for code in la['uncertainty_codes']:
            add_unc(code, rid, la['headline'])
    hit_rids = sorted({h['record_id'] for qr in query_results for h in qr['hits']})
    for rid in hit_rids:
        rec = by_id[rid]
        if rec['kind'] != 'patent':
            continue
        fi = fam['by_record'].get(rid)
        if fi:
            add_unc('U-FAMILY-NONEXHAUSTIVE', fi['observed_family_id'], fi['note'])
            add_unc('U-CLAIM-SCOPE-NOT-COMPARED', fi['observed_family_id'], UNC_MESSAGES['U-CLAIM-SCOPE-NOT-COMPARED'])
        if rec['ocr_boundary']:
            add_unc('U-OCR-BOUNDARY', rid, rec['ocr_note'] or UNC_MESSAGES['U-OCR-BOUNDARY'])
        if rec['claim_version_diff']:
            add_unc('U-CLAIM-VERSIONS-DIFFER', rid, UNC_MESSAGES['U-CLAIM-VERSIONS-DIFFER'])
        if rec['license_level'] == 'yellow':
            add_unc('U-LICENSE-YELLOW', rid, UNC_MESSAGES['U-LICENSE-YELLOW'])
    for item in restricted_all:
        add_unc('U-RESTRICTED-WITHHELD', item['source_id'], UNC_MESSAGES['U-RESTRICTED-WITHHELD'])
    for u in fam['unresolved_links']:
        add_unc('U-FAMILY-LINK-UNRESOLVED', u['record_id'], '显式同族链接目标不在语料中: %r（未补造成员）' % (u.get('link'),))
    uncertainties = [{'code': k[0], 'scope': k[1], 'message': k[2]} for k in sorted(unc)]
    official_checked = any(la['official_register_checked'] for la in legal_by_id.values())
    limitations = [
        '仅检索 bundle 登记的有限语料（records=%d）；不联网，未收录的专利/论文不在结果内，未收录不等于不存在。' % len(records),
        '同族仅按可观察链接（共享号码、共享优先权、显式 family_links、family_id_observed）归并，不代表完整简单族或扩展同族，未逐项比对权利要求范围。',
        '法律状态仅记录语料观察值（含来源、日期与非官方/官方标识）；未核验的当前官方法律状态标为 unknown，不作现行有效/无效结论。',
        '按来源许可分级展示：green 可引用并截断超长字段，yellow 仅元数据与不超过 %d 字符短引，red 不展示原文、仅登记受限条目。' % sp_legal.YELLOW_QUOTE_LIMIT,
        'OCR 合并边界文本标注 ocr_boundary 且不保证逐字准确，引用前需回看原件。',
        '主题检索为可解释的词项/分类号/申请人/引证加权评分，不做语义向量检索；同义词与跨语言召回依赖查询关键词与分类号。',
        '本结果不构成侵权判定、自由实施分析、专利价值评估或法律意见。',
        '日期均来自输入字段（as_of/query_date/观察日期），运行不使用系统时钟，因此可重复得到相同结果。',
    ]
    if not official_checked:
        limitations.append('本案件未提供可用的官方登记观察（official_register 且未过期），因此所有专利的当前官方法律状态均为未知。')
    if val['synthetic']:
        limitations.append('输入标记 synthetic=true：为自造合成样例，所有号码、机构、标题与状态均为虚构，数字仅用于自测，不代表官方评分。')
    all_hits = [h for qr in query_results for h in qr['hits']]
    qstats = {k: sum(1 for qr in query_results if qr['status'] == k)
              for k in ('matched', 'no_match', 'invalid', 'restricted_only')}
    license_counts = {}
    for s in sources_out:
        license_counts[s['license_level']] = license_counts.get(s['license_level'], 0) + 1
    summary = {
        'queries_total': len(query_results), 'queries_matched': qstats['matched'],
        'queries_no_match': qstats['no_match'], 'queries_invalid': qstats['invalid'],
        'queries_restricted_only': qstats['restricted_only'],
        'hits_total': len(all_hits), 'unique_candidates': len(candidates),
        'records_total': len(records),
        'patents_total': len([r for r in records if r['kind'] == 'patent']),
        'literature_total': len([r for r in records if r['kind'] == 'literature']),
        'families_observed': len(fam['families']),
        'multi_member_families': len([f for f in fam['families'] if len(f['members']) > 1]),
        'unresolved_family_links': len(fam['unresolved_links']),
        'restricted_items': len(restricted_all), 'uncertainties_total': len(uncertainties),
        'warnings_total': len(warnings), 'issues_total': len(issues),
        'sources_total': len(sources_out), 'license_levels': license_counts,
        'official_legal_status_verified': official_checked,
        'legal_conflicts': len([la for la in legal_by_id.values() if la['conflict']]),
        'as_of': as_of, 'synthetic_input': val['synthetic'],
    }
    partial_reasons = []
    if issues:
        partial_reasons.append('bundle 存在 %d 项问题（见 uncertainties/warnings）' % len(issues))
    invalid_qids = [qr['query_id'] for qr in query_results if qr['status'] == 'invalid']
    if invalid_qids:
        partial_reasons.append('无效查询: %s' % ', '.join(invalid_qids))
    if any(s['implicit'] for s in sources_out):
        partial_reasons.append('存在未登记许可来源，按黄级降级')
    if any(w['code'] in ('SP-LICENSE-MISSING', 'SP-SOURCE-DATE-MISSING', 'SP-CASE-ID-MISSING', 'SP-ASOF-MISSING')
           for w in warnings):
        partial_reasons.append('案件或来源登记不完整（case_id/as_of/license/query_date）')
    status = 'partial' if partial_reasons else 'ok'
    completed = []
    not_completed = []
    for qr in query_results:
        if qr['status'] in ('matched', 'no_match'):
            completed.append('%s:%s' % (qr['query_id'], qr['status']))
        elif qr['status'] == 'restricted_only':
            completed.append('%s:restricted_only_partial' % qr['query_id'])
            not_completed.append('%s:红级受限来源可能相关但未展示（需授权查阅）' % qr['query_id'])
        else:
            not_completed.append('%s:查询无效或未执行（%s）' % (qr['query_id'], qr['status']))
    if not official_checked:
        not_completed.append('official_legal_status_verification:未核验当前官方登记，仅记录语料观察值')
    not_completed.append('exhaustive_family_expansion:未做完整简单族/扩展族核验，仅按可观察链接归并')
    not_completed.append('claim_scope_equivalence:未逐项比对同族成员权利要求范围')
    run_status = {'state': status, 'completed': completed,
                  'not_completed': not_completed, 'reasons': partial_reasons}
    core = {
        'pipeline': VERSION, 'case_id': val['case_id'], 'status': status,
        'run_status': run_status, 'query_results': query_results, 'candidates': candidates,
        'evidence': evidence, 'sources': sources_out,
        'families': {'scope': 'observed_links_only', 'exhaustive': False,
                     'note': '仅按 bundle 可观察链接归并；非完整 INPADOC 扩展同族，成员权利要求范围不假定相同。',
                     'items': fam['families'], 'unresolved_links': fam['unresolved_links'],
                     'edges': fam['edges']},
        'legal_status': legal_by_id, 'restricted_items': restricted_all,
        'uncertainties': uncertainties, 'limitations': limitations, 'summary': summary,
        'change_log': [{'revision': 1, 'event': 'build', 'pipeline': VERSION, 'as_of': as_of,
                        'note': '由 bundle 确定性生成；日期取自输入，未使用系统时钟。'}],
        'as_of': as_of, 'stale_days': stale_days, 'min_score': val['min_score'],
        'synthetic_input': val['synthetic'],
        'output_contract': val['output_contract'],
    }
    core, mapping = apply_output_contract(core, val['output_contract'])
    core['contract_mapping'] = mapping
    return core


def _norm_key(k):
    return re.sub(r'[\s\-]+', '_', str(k).strip().lower())


def _apply_nested(contract_obj, core):
    out = {}
    mapped = {}
    unmapped = []
    for k, v in contract_obj.items():
        target = CONTRACT_ALIASES.get(_norm_key(k))
        if target and target in core:
            out[k] = core[target]
            mapped[k] = target
        elif isinstance(v, dict) and v:
            sub, sub_m, sub_u = _apply_nested(v, core)
            out[k] = sub
            mapped[k] = {'nested': sub_m}
            unmapped.extend('%s.%s' % (k, s) for s in sub_u)
        else:
            out[k] = None
            unmapped.append(k)
    return out, mapped, unmapped


def apply_output_contract(core, contract):
    mapped = {}
    unmapped = []
    if contract is None:
        return core, {'applied': False, 'mapped': {}, 'unmapped': [],
                      'note': 'bundle 未提供 output_contract'}
    if isinstance(contract, dict) and contract:
        for k, v in contract.items():
            target = CONTRACT_ALIASES.get(_norm_key(k))
            if target and target in core:
                core[k] = core[target]
                mapped[k] = target
            elif isinstance(v, dict) and v:
                sub, sub_m, sub_u = _apply_nested(v, core)
                core[k] = sub
                mapped[k] = {'nested': sub_m}
                unmapped.extend('%s.%s' % (k, s) for s in sub_u)
            else:
                core[k] = None
                unmapped.append(k)
    elif isinstance(contract, list):
        for item in contract:
            k = str(item)
            target = CONTRACT_ALIASES.get(_norm_key(k))
            if target and target in core:
                core[k] = core[target]
                mapped[k] = target
            else:
                core.setdefault(k, None)
                if k not in core or core[k] is None:
                    unmapped.append(k)
    return core, {'applied': True, 'mapped': mapped, 'unmapped': unmapped,
                  'note': '契约键对应规范字段时填入规范值；未知键置 null 并在此列出，不复制示例值。'}
