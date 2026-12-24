"""Bundle validation, deterministic pipeline build and output-contract preservation."""
import hashlib
import json
import re

import sp_family
import sp_legal
import sp_numbers
import sp_search

VERSION = 'search-patents/1.2'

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
    'U-AUTH-REQUIRED': '查询或来源需要授权/登录（认证受限）；未绕过权限，也未取得或补造结果内容。',
    'U-RATE-LIMITED': '查询或来源被限流或配额受限；未绕过限制，也未取得或补造结果内容，稍后重试或申请配额。',
    'U-SOURCE-UNAVAILABLE': '查询或来源因接口/网络/服务异常不可用；未取得结果，未补造内容。',
    'U-QUERY-NOT-EXECUTED': '查询未被执行或执行失败；未取得检索结果，未补造任何记录，不可据缺失结果判断无命中。',
}

ACCESS_CODES = {
    'auth_required': 'U-AUTH-REQUIRED',
    'rate_limited': 'U-RATE-LIMITED',
    'source_unavailable': 'U-SOURCE-UNAVAILABLE',
    'not_executed': 'U-QUERY-NOT-EXECUTED',
    'execution_error': 'U-QUERY-NOT-EXECUTED',
}

ACCESS_CATEGORY_LABELS = {
    'auth_required': '需授权/登录',
    'rate_limited': '限流/配额受限',
    'source_unavailable': '来源接口不可用',
    'not_executed': '未执行',
    'execution_error': '执行报错',
}

_ACCESS_KEYWORDS = (
    ('rate_limited', (
        'rate limit', 'ratelimit', 'rate limited', 'too many requests', 'throttl',
        'quota exceed', 'quota exhaust', 'usage limit', 'request limit', 'retry after',
        '限流', '频率限制', '请求过于频繁', '配额用尽', '配额不足', '超出配额', '访问频率', '调用超限')),
    ('auth_required', (
        'unauthorized', 'forbidden', 'authentication required', 'authentication failed',
        'auth required', 'auth failed', 'login required', 'requires login', 'not logged in',
        'access denied', 'permission denied', 'subscription required', 'paywall',
        'not authorized', 'requires authentication', 'credentials required', 'invalid token',
        'token expired', 'expired token', 'invalid api key', 'missing api key',
        'authorization required', 'auth required', 'login required', 'requires auth',
        '授权失败', '需登录', '需要登录', '未登录', '无权限', '权限不足', '无权访问',
        '访问被拒绝', '需要授权', '需订阅', '订阅才能', '请登录', '认证失败', '登录失效', '未授权')),
    ('source_unavailable', (
        'service unavailable', 'bad gateway', 'gateway timeout', 'connection refused',
        'connection reset', 'connection timed out', 'connection timeout', 'timed out', 'timeout',
        'server error', 'internal server error', 'temporarily unavailable', 'network error',
        'network unreachable', 'dns failure', 'source unavailable', 'interface error',
        'endpoint unavailable', 'under maintenance', 'maintenance', 'upstream error',
        'unavailable',
        '接口异常', '接口错误', '服务不可用', '服务异常', '连接超时', '连接失败', '网络错误',
        '网络异常', '网关超时', '系统繁忙', '暂时无法访问', '服务维护', '维护中')),
    ('not_executed', (
        'not executed', 'not run', 'not attempted', 'not started', 'query not executed',
        'skipped', 'skip query', 'deferred', 'disabled', 'offline',
        '未执行', '未运行', '未调用', '跳过')),
)

_ACCESS_SUCCESS_WORDS = frozenset((
    'ok', 'success', 'succeeded', 'successful', 'done', 'complete', 'completed', 'executed',
    'matched', 'no match', 'active', 'available', 'valid', 'normal', 'ready', 'passed',
    'none', 'no error', 'true', 'online', 'accessible', 'authorized', 'open', 'public'))

_ACCESS_GENERIC_WORDS = ('failed', 'failure', 'error', 'exception', 'denied', 'blocked',
                         'unreachable', '异常', '失败', '错误', '受阻')


def _extract_http_status(text):
    if isinstance(text, bool):
        return None
    if isinstance(text, int):
        return text if 100 <= text <= 599 else None
    m = re.search(r'(?<![\w.])([1-5]\d\d)(?![\w.])', str(text))
    return int(m.group(1)) if m else None


def _cat_from_http(code):
    if not isinstance(code, int):
        return None
    if code in (401, 403, 407):
        return 'auth_required'
    if code == 429:
        return 'rate_limited'
    if 400 <= code <= 499 or 500 <= code <= 599:
        return 'source_unavailable'
    return None


def _access_result(context, category, http_status, matched, message):
    return {'category': category, 'code': ACCESS_CODES.get(category),
            'label': ACCESS_CATEGORY_LABELS.get(category, category),
            'http_status': http_status, 'matched': matched,
            'message': str(message or '')[:160], 'context': context}


def _default_access_category(context):
    return 'source_unavailable' if context == 'source' else 'execution_error'


def _classify_access_dict(d, context, assume_error):
    for key in ('error', 'error_message', 'errorMessage', 'errors', 'execution_error',
                'access_error', 'failure', 'failure_reason', 'blocked_reason', 'exception',
                'message'):
        v = d.get(key)
        if v not in (None, '', [], {}, False):
            r = classify_access_error(v, context=context, assume_error=True)
            if r:
                return r
    for key in ('http_status', 'status_code', 'statusCode', 'error_status', 'error_code'):
        v = d.get(key)
        if isinstance(v, bool) or v in (None, ''):
            continue
        code = _extract_http_status(v)
        cat = _cat_from_http(code) if code is not None else None
        if cat:
            return _access_result(context, cat, code, 'http_status', str(v))
    for key in ('status', 'state', 'execution_status', 'run_status', 'condition', 'code'):
        v = d.get(key)
        if isinstance(v, str) and v.strip():
            r = classify_access_error(v, context=context, assume_error=False)
            if r:
                return r
    for key in ('reason',):
        v = d.get(key)
        if isinstance(v, str) and v.strip():
            r = classify_access_error(v, context=context, assume_error=assume_error)
            if r:
                return r
    if assume_error:
        text = str(d)[:160]
        return _access_result(context, _default_access_category(context), None, 'flag', text)
    return None


def classify_access_error(value, context='query', assume_error=False):
    """Classify an access/execution failure value into a deterministic category.

    Returns None when the value is empty or denotes success (unless assume_error=True).
    """
    if value is None:
        return None
    if isinstance(value, bool):
        if value:
            return None
        return _access_result(context, _default_access_category(context), None, 'flag', 'false') if assume_error else None
    if isinstance(value, dict):
        return _classify_access_dict(value, context, assume_error)
    if isinstance(value, (list, tuple)):
        for v in value:
            r = classify_access_error(v, context=context, assume_error=assume_error)
            if r:
                return r
        if assume_error and value:
            return _access_result(context, _default_access_category(context), None, 'flag', str(value)[:160])
        return None
    if isinstance(value, int):
        cat = _cat_from_http(value) if 100 <= value <= 599 else None
        if cat:
            return _access_result(context, cat, value, 'http_status', str(value))
        text = str(value)
    else:
        text = str(value).strip()
    if not text:
        return None
    norm = re.sub(r'[\s_\-]+', ' ', text.casefold()).strip()
    if not norm:
        return None
    if norm in _ACCESS_SUCCESS_WORDS:
        return None
    http = _extract_http_status(text)
    if http is not None:
        cat = _cat_from_http(http)
        if cat:
            return _access_result(context, cat, http, 'http_status', text[:160])
    for cat, words in _ACCESS_KEYWORDS:
        for w in words:
            if w in norm:
                return _access_result(context, cat, http, 'keyword:%s' % w, text[:160])
    if any(w in norm for w in _ACCESS_GENERIC_WORDS):
        return _access_result(context, _default_access_category(context), http, 'keyword', text[:160])
    if assume_error:
        return _access_result(context, _default_access_category(context), http, 'flag', text[:160])
    return None


def _source_access_error(src):
    if not isinstance(src, dict):
        return None
    for key, cat in (('login_required', 'auth_required'), ('auth_required', 'auth_required'),
                     ('requires_login', 'auth_required'), ('requires_auth', 'auth_required')):
        if src.get(key) is True:
            r = _access_result('source', cat, None, 'flag:%s' % key, '%s=true' % key)
            r['field'] = key
            return r
    if src.get('rate_limited') is True:
        r = _access_result('source', 'rate_limited', None, 'flag:rate_limited', 'rate_limited=true')
        r['field'] = 'rate_limited'
        return r
    for key in ('available', 'accessible', 'authorized'):
        if src.get(key) is False:
            cat = 'auth_required' if key == 'authorized' else 'source_unavailable'
            r = _access_result('source', cat, None, 'flag:%s' % key, '%s=false' % key)
            r['field'] = key
            return r
    for key in ('access_error', 'error', 'error_message', 'api_error', 'failure'):
        v = src.get(key)
        if v not in (None, '', [], {}, False):
            r = classify_access_error(v, context='source', assume_error=True)
            if r:
                r['field'] = key
                return r
    for key in ('http_status', 'status_code'):
        v = src.get(key)
        if isinstance(v, bool) or v in (None, ''):
            continue
        code = _extract_http_status(v)
        cat = _cat_from_http(code) if code is not None else None
        if cat:
            r = _access_result('source', cat, code, 'http_status', str(v))
            r['field'] = key
            return r
    for key in ('access_status', 'availability', 'status', 'state', 'condition'):
        v = src.get(key)
        if isinstance(v, str) and v.strip():
            r = classify_access_error(v, context='source', assume_error=False)
            if r:
                r['field'] = key
                return r
    for key in ('error_code', 'reason'):
        v = src.get(key)
        if isinstance(v, str) and v.strip():
            r = classify_access_error(v, context='source', assume_error=False)
            if r:
                r['field'] = key
                return r
    return None


def detect_query_access_error(q):
    if not isinstance(q, dict):
        return None
    for key in ('http_status', 'status_code', 'error_status'):
        v = q.get(key)
        if isinstance(v, bool) or v in (None, ''):
            continue
        code = _extract_http_status(v)
        cat = _cat_from_http(code) if code is not None else None
        if cat:
            r = _access_result('query', cat, code, 'http_status', str(v))
            r['field'] = key
            return r
    for key in ('error', 'error_message', 'execution_error', 'access_error', 'failure',
                'failure_reason', 'blocked_reason', 'exception'):
        v = q.get(key)
        if v not in (None, '', [], {}, False):
            r = classify_access_error(v, context='query', assume_error=True)
            if r:
                r['field'] = key
                return r
    for key in ('status', 'execution_status', 'run_status', 'state'):
        v = q.get(key)
        if isinstance(v, str) and v.strip():
            r = classify_access_error(v, context='query', assume_error=False)
            if r:
                r['field'] = key
                return r
    for key in ('executed', 'completed'):
        if q.get(key) is False:
            r = _access_result('query', 'not_executed', None, 'flag:%s' % key, '%s=false' % key)
            r['field'] = key
            return r
    for key in ('not_executed', 'skipped'):
        if q.get(key) is True:
            r = _access_result('query', 'not_executed', None, 'flag:%s' % key, '%s=true' % key)
            r['field'] = key
            return r
    for key in ('error_code',):
        v = q.get(key)
        if isinstance(v, str) and v.strip():
            r = classify_access_error(v, context='query', assume_error=False)
            if r:
                r['field'] = key
                return r
    return None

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
    'pipeline': 'pipeline', 'as_of': 'as_of', 'min_score': 'min_score',    'input_id': 'case_id', 'input_identifier': 'case_id', 'id': 'case_id',
    'primary_result': 'case_brief', 'main_result': 'case_brief', 'answer': 'case_brief',
    'report': 'case_brief', 'conclusion': 'case_brief', 'findings': 'case_brief',
    'key_findings': 'case_brief', 'brief': 'case_brief', 'executive_summary': 'case_brief',
    'summary_answer': 'case_brief', 'case_summary': 'case_brief', 'case_brief': 'case_brief',
    'ranked_candidates': 'candidates', 'candidate_patents': 'candidates', 'candidate_documents': 'candidates',
    'ranked_results': 'candidates', 'candidate_records': 'candidates', 'result_candidates': 'candidates',
    'documents': 'candidates', 'bibliography': 'candidates', 'bibliographic_records': 'candidates',
    'query_log': 'evidence', 'search_trace': 'evidence', 'search_log': 'evidence',
    'retrieval_trace': 'evidence', 'query_evidence': 'evidence', 'queries_executed': 'evidence',
    'evidence_trail': 'evidence', 'source_locators': 'evidence', 'references': 'evidence',
    'citations': 'evidence', 'provenance_records': 'evidence',
    'sources_used': 'sources', 'data_source_registry': 'sources', 'licenses': 'sources',
    'license_levels': 'sources', 'access_rights': 'sources', 'usage_rights': 'sources',
    'display_rights': 'sources', 'source_licenses': 'sources',
    'missing': 'limitations', 'missing_items': 'limitations', 'gaps': 'limitations',
    'gap_notes': 'limitations', 'omissions': 'limitations', 'omission_notes': 'limitations',
    'limitations_and_gaps': 'limitations', 'missing_and_unfinished': 'limitations',
    'uncertainties_and_conflicts': 'uncertainties', 'conflicts': 'uncertainties',
    'risk_flags': 'uncertainties', 'confidence_notes': 'uncertainties', 'uncertainty_notes': 'uncertainties',
    'status_notes': 'run_status', 'empty_results': 'run_status', 'exceptions': 'run_status',
    'errors': 'run_status', 'execution_status': 'run_status', 'run_notes': 'run_status',
    'family_groups': 'families', 'family_analysis': 'families',
    'legal_status_checks': 'legal_status', 'legal_status_observations': 'legal_status',
    'legal_status_assessment': 'legal_status',
    'blocked_items': 'restricted_items', 'redacted_items': 'restricted_items',
    'withheld_items': 'restricted_items', 'restricted_records': 'restricted_items',
    'human_review': 'review_queue', 'review_items': 'review_queue', 'manual_review': 'review_queue',
    'review_queue': 'review_queue', 'field_mapping': 'field_mapping', 'field_map': 'field_mapping',
    'reproduce': 'reproduce', 'reproduce_steps': 'reproduce', 'reproduction': 'reproduce',
    'provenance_info': 'reproduce',
}


LIST_FIELDS = ('keywords', 'ipc_cpc', 'applicants', 'inventors', 'citations', 'authors',
               'locators', 'references', 'cited_by')

# Flat top-level record keys merged into records[].fields when fields lacks the canonical key.
RECORD_FIELD_ALIASES = (
    ('title', ('title', 'name', 'patent_title', 'doc_title')),
    ('abstract', ('abstract', 'summary', 'abstract_text')),
    ('claims_text', ('claims_text', 'claims', 'claim_text', 'claims_excerpt')),
    ('text', ('text', 'description', 'full_text', 'body', 'content')),
    ('keywords', ('keywords', 'keyword', 'key_terms')),
    ('applicants', ('applicants', 'applicant', 'assignee', 'assignees')),
    ('inventors', ('inventors', 'inventor')),
    ('ipc_cpc', ('ipc_cpc', 'ipc', 'cpc', 'classifications', 'classification')),
    ('citations', ('citations', 'references', 'cited_by', 'cites')),
    ('authors', ('authors', 'author')),
    ('venue', ('venue', 'journal', 'conference', 'publication_venue')),
    ('language', ('language', 'lang')),
    ('priority_date', ('priority_date',)),
    ('filing_date', ('filing_date', 'application_date')),
    ('publication_date', ('publication_date', 'pub_date')),
    ('grant_date', ('grant_date', 'issue_date')),
    ('year', ('year',)),
    ('ocr_note', ('ocr_note', 'ocr_notes')),
)

QUERY_TYPE_GROUPS = {
    'number': ('number', 'patent_number', 'number_query', 'num', 'patent', '号码', '专利号', '号码查询'),
    'topic': ('topic', 'subject', 'keyword', 'topic_query', 'theme', 'subject_query', '主题', '关键词', '主题检索'),
    'family': ('family', 'family_id', 'family_query', '同族', '同族查询'),
}


def as_list(value):
    """Coerce scalar/string/dict/list into a list (a string stays one item)."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, dict):
        if 'value' in value or 'number' in value:
            return [value]
        out = []
        for v in value.values():
            out.extend(as_list(v))
        return out
    return [value]


def pick_first(mapping, keys, default=None):
    for key in keys:
        if mapping.get(key) not in (None, ''):
            return mapping[key]
    return default


def query_type_alias(raw):
    t = str(raw or '').strip().lower()
    for canon, aliases in QUERY_TYPE_GROUPS.items():
        if t in aliases:
            return canon
    return t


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
                if x.get('value') not in (None, '') or x.get('number') not in (None, ''):
                    items.append((x.get('type') or x.get('role'), x.get('value') or x.get('number')))
                else:
                    for k, v in x.items():
                        if isinstance(v, str) and v.strip():
                            items.append((k, v))
            else:
                items.append((None, x))
    return items


def _prepare_record(rec, index, rid, registry, as_of, warnings):
    raw_fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
    fields = dict(raw_fields)
    for lk in LIST_FIELDS:
        if lk in fields:
            fields[lk] = as_list(fields[lk])
    for canon, aliases in RECORD_FIELD_ALIASES:
        if fields.get(canon) not in (None, '', [], {}):
            continue
        for ak in aliases:
            val = rec[ak] if ak in rec else raw_fields.get(ak)
            if val in (None, ''):
                continue
            if canon in LIST_FIELDS:
                fields[canon] = as_list(val)
            elif isinstance(val, str):
                fields[canon] = val.strip()
            else:
                fields[canon] = val
            break
    for tk in ('title', 'abstract', 'claims_text', 'text', 'ocr_note'):
        val = fields.get(tk)
        if isinstance(val, list):
            fields[tk] = ' '.join(str(x).strip() for x in val if str(x).strip())
        elif isinstance(val, (int, float)) and not isinstance(val, bool):
            fields[tk] = str(val)
    raw_numbers = rec.get('numbers') if rec.get('numbers') not in (None, '', [], {}) else fields.get('numbers')
    if raw_numbers in (None, '', [], {}):
        raw_numbers = None
    alias_items = []
    if raw_numbers is None:
        alias_map = (
            ('publication', ('publication_number', 'publication_no', 'pub_number', 'pub_no')),
            ('grant', ('grant_number', 'grant_no', 'patent_number', 'patent_no')),
            ('application', ('application_number', 'application_no', 'app_number', 'app_no')),
            ('priority', ('priority_number', 'priority_no')),
            ('pct_application', ('pct_number', 'pct_application')),
            ('unknown', ('number',)),
        )
        for atype, keys in alias_map:
            for key in keys:
                val = rec[key] if key in rec else raw_fields.get(key)
                if val in (None, ''):
                    continue
                if isinstance(val, list):
                    for x in val:
                        alias_items.append((atype, x))
                elif isinstance(val, dict):
                    x = val.get('value') or val.get('number')
                    if x not in (None, ''):
                        alias_items.append((val.get('type') or atype, x))
                else:
                    alias_items.append((atype, val))
                break
        for key in ('priority_claims', 'priorities', 'priority_numbers'):
            val = rec[key] if key in rec else raw_fields.get(key)
            for x in as_list(val):
                if isinstance(x, dict):
                    x = x.get('value') or x.get('number')
                if x not in (None, ''):
                    alias_items.append(('priority', x))
        if alias_items:
            raw_numbers = [{'type': t, 'value': v} for t, v in alias_items]
    kind = rec.get('kind')
    if kind not in ('patent', 'literature'):
        has_num = bool(raw_numbers) or bool(alias_items)
        kind = 'patent' if has_num else 'literature'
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
            'license_boundary': sp_legal.build_license_boundary('yellow', {}, sp_legal.display_policy('yellow')),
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
    for v in as_list(rec.get('locators')):
        add_loc(v)
    for v in as_list(fields.get('locators')):
        add_loc(v)
    raw_cvs = rec.get('claim_versions')
    if raw_cvs is not None and not isinstance(raw_cvs, list):
        warnings.append({'code': 'SP-RECORD-FIELD-TYPE', 'scope': rid,
                         'message': '记录 %s 的 claim_versions 不是数组，已忽略' % rid})
    claim_versions = []
    for cv in (raw_cvs if isinstance(raw_cvs, list) else []):
        if not isinstance(cv, dict):
            continue
        c = dict(cv)
        for canon, keys in (('version_id', ('version_id', 'id', 'version', 'label')),
                            ('as_of', ('as_of', 'date', 'effective_date', 'published_at')),
                            ('kind', ('kind', 'type', 'stage', 'version_kind')),
                            ('text', ('text', 'claim_text', 'claims_text', 'claims', 'excerpt')),
                            ('source_locator', ('source_locator', 'locator', 'location', 'source_ref'))):
            if c.get(canon) in (None, ''):
                for ak in keys:
                    if c.get(ak) not in (None, ''):
                        c[canon] = c.get(ak)
                        break
        c['source_locator'] = str(c.get('source_locator') or '').strip()
        add_loc(c['source_locator'])
        c['as_of'], _ = sp_legal.parse_date(c.get('as_of'))
        c['verbatim'] = bool(c.get('verbatim', True))
        c['ocr_boundary'] = bool(c.get('ocr_boundary') or fields.get('ocr_boundary'))
        claim_versions.append(c)
    observations = []
    raw_obs = rec.get('legal_status_observations')
    if raw_obs is None:
        raw_alias = None
        for ak in ('legal_status', 'status_text', 'status', 'legal_status_text'):
            val = rec.get(ak)
            if val not in (None, ''):
                raw_alias = val
                break
        if isinstance(raw_alias, dict):
            raw_alias = raw_alias.get('raw_text') or raw_alias.get('status') or raw_alias.get('text')
        if raw_alias not in (None, ''):
            raw_obs = [{
                'raw_text': str(raw_alias),
                'as_of': rec.get('status_date') or rec.get('legal_status_date')
                         or rec.get('as_of') or rec.get('status_as_of'),
                'source_type': rec.get('status_source_type')
                               or rec.get('legal_status_source_type') or 'corpus_record',
                'is_official_register': bool(rec.get('is_official_register')),
                'source_locator': rec.get('status_locator') or rec.get('source_locator')
                                  or fields.get('source_locator') or '',
            }]
            warnings.append({'code': 'SP-RECORD-LEGAL-ALIAS', 'scope': rid,
                             'message': '记录 %s 的法律状态观察由平铺字段（legal_status/status_text/status）生成，请核对 as_of、source_type 与 is_official_register' % rid})
    if raw_obs is not None and not isinstance(raw_obs, list):
        warnings.append({'code': 'SP-RECORD-FIELD-TYPE', 'scope': rid,
                         'message': '记录 %s 的 legal_status_observations 不是数组，已忽略' % rid})
    for ob in (raw_obs if isinstance(raw_obs, list) else []):
        if isinstance(ob, dict):
            o = dict(ob)
            if not o.get('source_id'):
                o['source_id'] = source_id
            o['source_locator'] = str(o.get('source_locator') or '').strip()
            add_loc(o['source_locator'])
            observations.append(o)
        else:
            observations.append(ob)
    family_links = []
    raw_links = rec.get('family_links')
    if raw_links is not None and not isinstance(raw_links, list):
        warnings.append({'code': 'SP-RECORD-FIELD-TYPE', 'scope': rid,
                         'message': '记录 %s 的 family_links 不是数组，已忽略' % rid})
    for lk in (raw_links if isinstance(raw_links, list) else []):
        if isinstance(lk, dict):
            lk2 = dict(lk)
            for ak in ('locator', 'source_locator', 'location', 'source_ref'):
                if lk2.get(ak) not in (None, ''):
                    lk2['locator'] = str(lk2.get(ak)).strip()
                    break
            lk2['locator'] = str(lk2.get('locator') or '').strip()
            add_loc(lk2['locator'])
            family_links.append(lk2)
        else:
            family_links.append(lk)
    ocr_note = str(fields.get('ocr_note') or rec.get('ocr_note') or '')
    ocr_boundary = bool(rec.get('ocr_boundary') or fields.get('ocr_boundary')
                        or rec.get('ocr') or fields.get('ocr')
                        or rec.get('merged_ocr') or fields.get('merged_ocr')
                        or rec.get('ocr_merged') or fields.get('ocr_merged')
                        or ocr_note.strip())
    numbers = []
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
        'ocr_note': ocr_note,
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
    if isinstance(sources_in, dict):
        conv = []
        for k in sources_in:
            v = sources_in[k]
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault('source_id', str(k))
                conv.append(item)
            else:
                conv.append({'source_id': str(k), 'name': str(v)})
        sources_in = conv
    elif sources_in is not None and not isinstance(sources_in, list):
        warn('SP-SOURCES-TYPE', 'sources 不是数组或对象映射，已忽略')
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
            for lk in ('license', 'access_level', 'level', 'tier'):
                cand = sp_legal.normalize_level(src.get(lk))
                if cand:
                    level = cand
                    break
        if level is None:
            level = 'yellow'
            warn('SP-LICENSE-MISSING', '来源 %s 缺少有效 license_level，按 yellow 降级' % sid, sid)
        query_date, _ = sp_legal.parse_date(src.get('query_date') or src.get('accessed')
                                            or src.get('as_of') or src.get('retrieved')
                                            or src.get('last_checked') or src.get('date') or as_of)
        if query_date is None:
            warn('SP-SOURCE-DATE-MISSING', '来源 %s 缺少查询日期 query_date' % sid, sid)
        if (src.get('version') or src.get('edition')) in (None, ''):
            warn('SP-SOURCE-VERSION-MISSING', '来源 %s 缺少版本 version' % sid, sid)
        access_info = _source_access_error(src)
        if access_info is not None:
            warn('SP-SOURCE-ACCESS-ERROR',
                 '来源 %s 访问受限/不可用（%s，%s%s）：%s；受影响的查询在 run_status.not_completed 列出，未补造内容。' % (
                     sid, access_info.get('label'), access_info.get('category'),
                     (', http_status=%s' % access_info['http_status']) if access_info.get('http_status') else '',
                     access_info.get('message') or ''), sid)
        boundary = sp_legal.build_license_boundary(level, sp_legal.extract_boundary_raw(src),
                                                    sp_legal.display_policy(level))
        if boundary['declared_missing']:
            warn('SP-LICENSE-BOUNDARY-MISSING',
                 '来源 %s 未声明许可边界项（%s）：已记录为 not_declared，不推断默认留存期限或企业保密要求' % (
                     sid, ', '.join(boundary['declared_missing'])), sid)
        registry[sid] = {
            'source_id': sid, 'name': str(src.get('name') or src.get('title') or sid),
            'version': str(src.get('version') or src.get('edition') or 'unknown'),
            'query_date': query_date, 'license_level': level,
            'license': str(src.get('license') or ''),
            'display_policy': sp_legal.display_policy(level),
            'license_boundary': boundary,
            'notes': str(src.get('notes') or ''), 'implicit': False,
            'access_error': access_info,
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


FIELD_MAPPING_ROWS = [
    {'input_field': 'case_id（或 input_id/id）', 'bundle_field': 'case_id',
     'result_field': 'case_id, case_brief.case_id', 'rule': 'CASE-ID'},
    {'input_field': 'as_of / stale_days', 'bundle_field': 'as_of, stale_days',
     'result_field': 'as_of, stale_days, legal_status.*.stale', 'rule': 'DATE-ASOF/STALE'},
    {'input_field': 'records[].numbers 或 publication_number/grant_number/application_number/priority_number',
     'bundle_field': 'records[].numbers[]', 'result_field': 'query_results[].hits[].numbers_normalized',
     'rule': 'NUM-PARSE（见 sp_numbers.py）'},
    {'input_field': 'records[].fields.title/abstract/claims_text/keywords/ipc_cpc/applicants/inventors/text/citations',
     'bundle_field': 'records[].fields（标量自动转数组）',
     'result_field': 'hits[].title/abstract/claims_excerpt/ipc_cpc/applicants', 'rule': 'FIELD-COERCE'},
    {'input_field': 'records[].claim_versions[]', 'bundle_field': 'claim_versions[]',
     'result_field': 'hits[].claim_versions[]', 'rule': 'CLAIMS-VER'},
    {'input_field': 'records[].legal_status_observations[] 或 legal_status/status/status_text',
     'bundle_field': 'legal_status_observations[]',
     'result_field': 'legal_status[record_id]（含 tracking.timeline）', 'rule': 'LEGAL'},
    {'input_field': 'records[].family_links / family_id_observed / 共享号码或优先权',
     'bundle_field': 'family_links, family_id_observed',
     'result_field': 'families.items, case_brief.five_questions.family_relations', 'rule': 'FAM'},
    {'input_field': 'sources[]（或对象映射；license/access_level 等别名）',
     'bundle_field': 'sources（按 source_id 登记）',
     'result_field': 'sources[], hits[].source, restricted_items', 'rule': 'LIC'},
    {'input_field': 'sources[].license_boundary / permitted_fields / retention / confidentiality',
     'bundle_field': 'sources[].license_boundary',
     'result_field': 'sources[].license_boundary, case_brief.five_questions.access_and_display_rights.sources[].license_boundary, brief.md',
     'rule': 'LICENSE-BOUNDARY'},
    {'input_field': 'source_locator / locators / 各子项 locator', 'bundle_field': 'locators[]',
     'result_field': 'evidence[].hit_evidence[].locators, hits[].locators', 'rule': 'LOCATOR'},
    {'input_field': 'fields.ocr_boundary / ocr_note / ocr 标记', 'bundle_field': 'ocr_boundary, ocr_note',
     'result_field': 'hits[].ocr_boundary, flags U-OCR-BOUNDARY', 'rule': 'OCR-BOUNDARY'},
    {'input_field': 'queries[]（type: number/topic/family 及中文/英文别名）', 'bundle_field': 'queries[]',
     'result_field': 'query_results[]', 'rule': 'QUERY-TYPE'},
    {'input_field': 'queries[].keywords/ipc_cpc/applicants/seed_numbers/date_from/date_to/min_score',
     'bundle_field': 'queries[].*', 'result_field': 'query_results[].normalized, hits[].match_basis',
     'rule': 'SCORE-V1/DATE-FILTER-V1'},
    {'input_field': 'output_contract（任意键）', 'bundle_field': 'output_contract',
     'result_field': '同名顶层键 + contract_mapping（CONTRACT_ALIASES 映射）', 'rule': 'CONTRACT'},
    {'input_field': 'synthetic', 'bundle_field': 'synthetic', 'result_field': 'synthetic_input, limitations',
     'rule': 'SYNTHETIC'},
    {'input_field': '附件 PDF（file/pdf/pdf_path/attachments 或 source_locator 指向 .pdf；patents.py auto 离线提取）',
     'bundle_field': 'records[].fields.text / fields.extracted_text / locators[]',
     'result_field': 'hits[].locators, hits[].match_basis, evidence[].hit_evidence',
     'rule': 'PDF-TEXT（sp_pdf.py；无文本层标注 ocr_required，不伪造文本）'},
    {'input_field': 'queries[].error/error_message/http_status/status/skipped/executed；sources[].access_status/http_status/login_required 等',
     'bundle_field': 'queries[].*, sources[].*',
     'result_field': 'query_results[].access_error(及 status=error), sources[].access_error, uncertainties U-AUTH-REQUIRED/U-RATE-LIMITED/U-SOURCE-UNAVAILABLE/U-QUERY-NOT-EXECUTED, review_queue R-ACCESS-BLOCKED',
     'rule': 'ACCESS-ERROR（分类记录、不绕过权限、不补造）'},
]


def build_case_brief(case_id, as_of, status, records, legal_by_id, query_results, fam,
                     sources_out, restricted_all, summary, review_queue, run_status):
    """Condensed answer to the five task questions, built only from gated results."""
    hits_by_rid = {}
    for qr in query_results:
        for h in qr['hits']:
            ent = hits_by_rid.get(h['record_id'])
            if ent is None:
                hits_by_rid[h['record_id']] = {'hit': h, 'query_ids': [qr['query_id']]}
            else:
                ent['query_ids'].append(qr['query_id'])
    protected = []
    for rid in sorted(hits_by_rid):
        h = hits_by_rid[rid]['hit']
        src = h.get('source') or {}
        nums = [{'canonical': n.get('canonical'), 'number_type': n.get('number_type')}
                for n in (h.get('numbers_normalized') or [])]
        protected.append({
            'record_id': rid, 'kind': h.get('kind'), 'title': h.get('title'),
            'claims_excerpt': h.get('claims_excerpt'), 'abstract_excerpt': h.get('abstract'),
            'numbers_normalized': nums,
            'source': {'source_id': src.get('source_id'), 'name': src.get('name'),
                       'version': src.get('version'), 'query_date': src.get('query_date'),
                       'license_level': src.get('license_level')},
            'license_level': (h.get('license') or {}).get('level'),
            'locators': list(h.get('locators') or []),
            'flags': list(h.get('flags') or []),
            'query_ids': sorted(set(hits_by_rid[rid]['query_ids'])),
            'note': '摘自命中记录；yellow 仅短引、OCR 边界文本可能失真，引用前核对定位与原件。'})
    family_items = []
    for f in fam.get('families', []):
        if len(f.get('members') or []) < 2:
            continue
        family_items.append({k: f.get(k) for k in ('observed_family_id', 'members', 'link_bases',
                                                    'shared_priority_keys', 'scope', 'exhaustive',
                                                    'claim_scope_equal', 'link_scope', 'note')})
    legal_items = []
    for rec in records:
        if rec['kind'] != 'patent':
            continue
        la = legal_by_id.get(rec['record_id'])
        if not la:
            continue
        tr = la.get('tracking') or {}
        legal_items.append({
            'record_id': rec['record_id'], 'assessment': la['assessment'],
            'current_official_status': la['current_official_status'],
            'official_register_checked': la['official_register_checked'],
            'official_status_as_of': la['official_status_as_of'],
            'observed_statuses': list(la.get('observed_statuses') or []),
            'latest_observed_status': tr.get('latest_observed_status'),
            'status_changes': list(tr.get('status_changes') or []),
            'change_detected': bool(tr.get('change_detected')),
            'conflict': bool(la['conflict']), 'stale': bool(la['stale']),
            'restricted_observations': la.get('restricted_observations', 0),
            'needs_human_review': bool(la['needs_human_review']),
            'headline': la['headline']})
    topic_items = []
    for qr in query_results:
        if qr.get('type') != 'topic':
            continue
        top = []
        for h in (qr.get('hits') or [])[:5]:
            top.append({'record_id': h['record_id'], 'kind': h['kind'], 'rank': h['rank'],
                        'score': h['score'], 'title': h.get('title'),
                        'license_level': (h.get('license') or {}).get('level'),
                        'source_id': (h.get('source') or {}).get('source_id'),
                        'match_kind': (h.get('match_basis') or {}).get('match_kind')})
        notes = qr.get('notes') or []
        titem = {'query_id': qr['query_id'],
                 'query_text': (qr.get('input') or {}).get('text'),
                 'status': qr['status'], 'hit_count': qr['hit_count'],
                 'top_hits': top,
                 'near_misses_count': len(qr.get('near_misses') or []),
                 'screened_out_count': len(qr.get('screened_out') or []),
                 'restricted_count': len(qr.get('restricted_items') or []),
                 'note': notes[0] if notes else ''}
        if qr.get('access_error'):
            titem['error_category'] = (qr.get('access_error') or {}).get('category')
        topic_items.append(titem)
    rights = []
    for s in sources_out:
        ritem = {'source_id': s['source_id'], 'name': s['name'],
                 'license_level': s['license_level'], 'license': s.get('license', ''),
                 'query_date': s.get('query_date'), 'implicit': bool(s.get('implicit')),
                 'degradation': s.get('degradation'),
                 'license_boundary': s.get('license_boundary')}
        if s.get('access_error'):
            ritem['access_error'] = s.get('access_error')
        rights.append(ritem)
    restricted_public = []
    for r in restricted_all:
        restricted_public.append({'record_id': r['record_id'], 'source_id': r['source_id'],
                                  'source_name': r['source_name'], 'license_level': 'red',
                                  'reason': r['reason'], 'potential_match': r.get('potential_match'),
                                  'query_ids': list(r.get('query_ids') or []), 'note': r['note']})
    verified = len([la for la in legal_by_id.values() if la.get('official_register_checked')])
    invalid_qids = [qr['query_id'] for qr in query_results if qr['status'] == 'invalid']
    no_match_qids = [qr['query_id'] for qr in query_results if qr['status'] == 'no_match']
    restricted_qids = [qr['query_id'] for qr in query_results if qr['status'] == 'restricted_only']
    error_qids = [qr['query_id'] for qr in query_results if qr['status'] == 'error']
    blocked_sids = [s['source_id'] for s in sources_out if s.get('access_error')]
    missing_title = [r['record_id'] for r in records if not str(r['fields'].get('title') or '').strip()]
    one_line = ('给定语料 %d 条记录（专利 %d、文献 %d），执行 %d 个查询、命中 %d 条、去重候选 %d 条；'
                '当前官方法律状态已核验 %d 条，待人工复核 %d 项，红级受限 %d 条未展示原文。' % (
                    summary['records_total'], summary['patents_total'], summary['literature_total'],
                    summary['queries_total'], summary['hits_total'], summary['unique_candidates'],
                    verified, len(review_queue), summary['restricted_items']))
    if error_qids or blocked_sids:
        one_line += ('另有 %d 个查询因访问/接口异常未取得结果、%d 个来源访问受限或不可用（未绕过权限、未补造内容，'
                     '未取得结果不等同于无命中）。' % (len(error_qids), len(blocked_sids)))
    return {
        'case_id': case_id, 'as_of': as_of, 'status': status, 'one_line': one_line,
        'five_questions': {
            'what_is_protected': {
                'question': '要求保护什么（仅限给定语料内命中记录的可展示摘录）',
                'items': protected,
                'note': '仅摘录命中记录可展示的标题/摘要/权利要求片段；不判断侵权、等同或权项范围，不构成法律意见。'},
            'family_relations': {
                'question': '同族/文献关联如何（仅按可观察链接）',
                'items': family_items,
                'families_total': len(fam.get('families', [])),
                'multi_member_count': len(family_items),
                'unresolved_links': len(fam.get('unresolved_links', [])),
                'note': '仅按可观察链接归并；exhaustive=false 为非穷尽，claim_scope_equal=unknown 表示未比对权利要求范围。'},
            'current_legal_status': {
                'question': '当前法律状态与变化（仅语料观察 + 未过期官方登记）',
                'items': legal_items,
                'official_verified_count': verified,
                'patents_total': len(legal_items),
                'note': '当前官方法律状态仅在有未过期 official_register 观察时给出，否则为 unknown；status_changes 仅反映语料观察的变化序列。'},
            'same_topic_landscape': {
                'question': '同主题专利/文献分布如何（主题查询排名）',
                'items': topic_items,
                'note': '可解释词项/分类号/申请人/引证加权评分；top_hits 最多 5 条；红级受限来源仅计数不展示。'},
            'access_and_display_rights': {
                'question': '哪些内容可展示、如何引用（来源许可分级）',
                'sources': rights,
                'restricted_items': restricted_public,
                'note': 'green 可引用并截断超长字段；yellow 仅元数据与不超过 %d 字符短引；red 不展示标题/摘要/原文，仅登记受限条目。' % sp_legal.YELLOW_QUOTE_LIMIT},
        },
        'completeness': {
            'queries_total': summary['queries_total'],
            'invalid_queries': invalid_qids,
            'no_match_queries': no_match_qids,
            'restricted_only_queries': restricted_qids,
            'error_queries': error_qids,
            'blocked_sources': blocked_sids,
            'records_missing_title': missing_title,
            'review_items': len(review_queue),
            'not_completed': list(run_status.get('not_completed') or []),
            'note': '未完成项与待复核项如实列出，不补造缺失记录或未核验结论；访问/接口异常的查询不计为无命中。'},
        'review_queue_size': len(review_queue),
        'disclaimer': '本简报由确定性流水线从有限语料生成，非法律意见；引用须核对 locators 与原件，黄级来源受短引限制，红级来源未展示。',
    }


def build_review_queue(val, records, legal_by_id, query_results, fam, sources_out, warnings, issues):
    """Deterministic human-review checklist derived from diagnostics; no timestamps."""
    items = []

    def add(scope, code, message, locator, action, priority='normal'):
        items.append({'scope': str(scope), 'code': code, 'message': str(message),
                      'locator': str(locator), 'suggested_action': action, 'priority': priority})

    hit_rids = {h['record_id'] for qr in query_results for h in qr['hits']}
    first_loc = {r['record_id']: (r['locators'][0] if r['locators'] else 'records[%s]' % r['record_id'])
                 for r in records}
    for rid in sorted(legal_by_id):
        la = legal_by_id[rid]
        loc = first_loc.get(rid, rid)
        if la['conflict']:
            add(rid, 'R-LEGAL-CONFLICT',
                '观察到的法律状态互相冲突: %s（%s）' % (', '.join(la['conflicting_statuses']), la['headline']),
                loc, '核对冲突观察的来源、日期与 official_register 标识；必要时补官方登记。', 'high')
        if la['stale']:
            add(rid, 'R-LEGAL-STALE', '最新法律状态观察超过 stale_days 阈值，可能已发生变化。',
                loc, '获取更新日期的观察或官方登记后再下结论。')
        if la.get('restricted_observations'):
            add(rid, 'R-LEGAL-RESTRICTED',
                '存在 %d 条红级受限来源的法律状态观察，未展示原文。' % la['restricted_observations'],
                loc, '在授权环境查阅受限观察，勿据未展示内容推断状态。', 'high')
        if rid in hit_rids and not la['official_register_checked']:
            add(rid, 'R-LEGAL-UNVERIFIED', '当前官方法律状态未核验（无未过期的 official_register 观察），结果为 unknown。',
                loc, '如需现行有效性结论，查询官方登记并记录查询日期与定位。')
        if la.get('tracking', {}).get('change_detected'):
            add(rid, 'R-LEGAL-CHANGE', '观察序列显示法律状态发生变化（%s）。' % la['tracking'].get('note', ''),
                loc, '确认以最新观察为准，并在结论中说明变化时间线。')
    for rec in records:
        rid = rec['record_id']
        loc = first_loc.get(rid, rid)
        if rec['ocr_boundary']:
            add(rid, 'R-OCR-BOUNDARY', rec['ocr_note'] or 'OCR 合并边界文本，段落边界与字符可能失真。',
                loc, '引用前回看原件或原始 PDF/小册子影像。')
        if rec['claim_version_diff']:
            cvs = [c for c in rec['claim_versions'] if str(c.get('text') or '').strip()]
            cv_loc = next((c.get('source_locator') for c in cvs if c.get('source_locator')), loc)
            add(rid, 'R-CLAIM-VERSIONS-DIFFER', '存在多个不同文本版本的权利要求（%d 个版本）。' % len(cvs),
                cv_loc, '确认适用版本、公开/授权阶段与权项范围，避免混用。')
        flds = rec['fields']
        if not str(flds.get('title') or '').strip():
            add(rid, 'R-METADATA-MISSING', '记录缺少标题，检索与展示可能不完整。', loc, '补录标题及来源定位。')
        if rec['kind'] == 'patent' and not rec['numbers']:
            add(rid, 'R-METADATA-MISSING', '专利记录缺少可解析号码，号码检索无法命中。', loc, '补录公开号/申请号/优先权号。')
    for qr in query_results:
        qid = qr['query_id']
        qloc = 'queries[%s]' % qid
        if qr['status'] == 'invalid':
            add(qid, 'R-QUERY-INVALID', (qr.get('notes') or ['查询无效'])[0], qloc, '修正查询字段后重跑。', 'high')
        elif qr['status'] == 'no_match':
            add(qid, 'R-NO-MATCH', '查询在给定语料内无命中；未补造文献。', qloc, '确认范围/关键词是否需要调整或补录来源。')
        elif qr['status'] == 'restricted_only':
            add(qid, 'R-RESTRICTED-ONLY', '仅红级受限来源可能相关，未展示原文、未作为命中。', qloc,
                '在授权环境查阅受限来源或改用可授权来源。', 'high')
        elif qr['status'] == 'error':
            ae = qr.get('access_error') if isinstance(qr.get('access_error'), dict) else {}
            add(qid, 'R-ACCESS-BLOCKED',
                '查询未取得结果（%s，%s%s）：%s' % (
                    ae.get('label'), ae.get('category'),
                    (', http_status=%s' % ae['http_status']) if ae.get('http_status') else '',
                    ae.get('message') or ''),
                qloc, '核对授权/限流/接口状态后重试；不要绕过权限限制，也不要据缺失结果下无命中结论。', 'high')
        norm = qr.get('normalized') or {}
        diags = norm.get('diagnostics') or []
        if qr['type'] == 'number' and diags:
            add(qid, 'R-NUMBER-DIAGNOSTIC', '号码解析诊断: %s' % ', '.join(d['code'] for d in diags),
                qloc, '核对号码格式、国家代码与校验位。')
        flags = set(qr.get('flags') or [])
        for flag, msg in (('U-CHECK-DIGIT-MISMATCH', '校验位不一致，命中可能不精确。'),
                          ('U-KIND-NOT-MATCHED', '同号不同 kind 版本，未当作完全一致。'),
                          ('U-JURISDICTION-AMBIGUOUS', '无国家代码查询命中多个司法辖区号码。')):
            if flag in flags:
                add(qid, 'R-NUMBER-DIAGNOSTIC', msg, qloc, '核对号码对应的国家/kind/校验位。')
    for s in sources_out:
        sid = s['source_id']
        if s['license_level'] == 'red':
            add(sid, 'R-LICENSE-RED', '红级受限来源：不展示标题、摘要或原文。', 'sources[%s]' % sid,
                '仅在授权环境使用；对外交付改用可授权来源。', 'high')
        if s.get('implicit'):
            add(sid, 'R-LICENSE-UNREGISTERED', '来源未在 sources 登记，按 yellow 降级。', 'sources[%s]' % sid,
                '补登来源名称、版本、查询日期与许可等级。')
        lb = s.get('license_boundary') if isinstance(s.get('license_boundary'), dict) else {}
        miss = list(lb.get('declared_missing') or [])
        if miss:
            add(sid, 'R-LICENSE-BOUNDARY-MISSING',
                '来源未声明许可边界项: %s（已标 not_declared，未推断默认许可）。' % ', '.join(miss),
                'sources[%s]' % sid,
                '按许可条款补充字段可展示范围、留存期限与企业保密要求。')
        ae = s.get('access_error') if isinstance(s.get('access_error'), dict) else None
        if ae:
            add(sid, 'R-ACCESS-BLOCKED',
                '来源访问受限/不可用（%s，%s%s）：%s' % (
                    ae.get('label'), ae.get('category'),
                    (', http_status=%s' % ae['http_status']) if ae.get('http_status') else '',
                    ae.get('message') or ''),
                'sources[%s]' % sid,
                '核对来源授权/接口状态后重试；受影响查询与未覆盖范围见 run_status.not_completed；未补造内容。', 'high')
    for u in fam.get('unresolved_links', []):
        link = u.get('link')
        msg = '显式同族链接未能解析（%s）: %s' % (u.get('reason'), str(link)[:120])
        add(u['record_id'], 'R-FAMILY-LINK-UNRESOLVED', msg,
            'records[%s].family_links' % u['record_id'], '核对链接目标标识是否在语料中；未补造成员。')
    handled = {'SP-LICENSE-UNREGISTERED', 'SP-LICENSE-BOUNDARY-MISSING'}
    for w in warnings:
        if w['code'] in handled:
            continue
        add(w.get('scope', 'bundle'), 'R-DATA-%s' % w['code'], w['message'],
            'bundle', '按提示修正输入数据后重跑。')
    for i in issues:
        add('bundle', 'R-BUNDLE-%s' % i['code'], i['message'], 'bundle', '按提示修正 bundle 后重跑。')
    seen = set()
    uniq = []
    for it in items:
        key = (it['scope'], it['code'], it['message'], it['locator'])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    uniq.sort(key=lambda x: (0 if x['priority'] == 'high' else 1, x['scope'], x['code'], x['message'], x['locator']))
    return uniq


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
                r['record_id'], r['legal_status_observations'], registry, as_of, stale_days,
                default_source_id=r['source_id'], record_level=r['license_level'])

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
                title, cut = gated_text(raw_title, sp_legal.YELLOW_TITLE_LIMIT if level == 'yellow' else sp_legal.GREEN_TITLE_LIMIT)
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
                lim = sp_legal.GREEN_CLAIM_VERSION_LIMIT if level == 'green' else sp_legal.YELLOW_QUOTE_LIMIT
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
        extra_flags = list(extra_flags)
        restricted_items = list(restricted_items)
        restricted_ids = {item.get('record_id') for item in restricted_items if isinstance(item, dict)}
        gated = []
        for item in raw_hits:
            rec = item[0]
            if rec.get('license_level') == 'red':
                if rec['record_id'] not in restricted_ids:
                    restricted_ids.add(rec['record_id'])
                    restricted_items.append(restricted_entry(rec, potential=True))
                continue
            gated.append(item)
        raw_hits = gated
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
        raw_number = pick_first(q, ('number', 'patent_number', 'query_number', 'text', 'query', 'value'), '')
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
        fid = str(pick_first(q, ('family_id', 'family', 'observed_family_id', 'text', 'query',
                                 'family_query'), '') or '').strip()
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
        text = str(pick_first(q, ('text', 'query', 'query_text', 'question', 'topic_text', 'subject'), '') or '').strip()
        keywords = pick_first(q, ('keywords', 'terms'), None)
        if keywords is not None:
            keywords = [str(k) for k in as_list(keywords)]
        else:
            keywords = []
        if not keywords:
            keywords = sp_search.derive_terms(text)
            keywords_source = 'derived_from_text'
        else:
            keywords_source = 'declared'
        terms = sp_search.parse_terms(keywords)
        ipc_cpc = [str(x) for x in as_list(pick_first(q, ('ipc_cpc', 'ipc', 'cpc', 'classifications', 'classification'), []))]
        applicants = [str(x) for x in as_list(pick_first(q, ('applicants', 'applicant', 'assignees', 'assignee'), []))]
        seed_numbers = [str(s) for s in as_list(pick_first(q, ('seed_numbers', 'seeds', 'seed', 'citation_seeds', 'seed_number'), []))]
        date_from = pick_first(q, ('date_from', 'from_date', 'start_date', 'date_start'))
        date_to = pick_first(q, ('date_to', 'to_date', 'end_date', 'date_end'))
        date_field = pick_first(q, ('date_field', 'date_basis'))
        seed_keys = set()
        seed_norm = []
        for s in seed_numbers:
            n = sp_numbers.normalize_number(s)
            seed_norm.append({'raw': s, 'canonical': n['canonical'], 'base_key': n['base_key']})
            if n.get('base_key'):
                seed_keys.add(n['base_key'])
        qmin = pick_first(q, ('min_score', 'threshold'), None)
        min_score = qmin if isinstance(qmin, (int, float)) and not isinstance(qmin, bool) and qmin >= 0 else val['min_score']
        parsed_query = {'type': 'topic', 'text': text, 'keywords': keywords,
                        'ipc_cpc': ipc_cpc, 'applicants': applicants,
                        'seed_numbers': seed_numbers, 'date_from': date_from,
                        'date_to': date_to, 'date_field': date_field}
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
    blocked_sources = {sid: reg.get('access_error') for sid, reg in registry.items()
                       if reg.get('access_error')}
    for q in val['queries']:
        qtype = query_type_alias(q.get('type') or q.get('query_type') or q.get('kind') or '')
        if not qtype:
            if pick_first(q, ('number', 'patent_number', 'query_number'), None) is not None:
                qtype = 'number'
            elif pick_first(q, ('keywords', 'terms', 'ipc_cpc', 'ipc', 'cpc', 'applicants',
                                'applicant', 'seed_numbers', 'seeds', 'text', 'query', 'query_text'), None) is not None:
                qtype = 'topic'
            elif pick_first(q, ('family_id', 'family'), None) is not None:
                qtype = 'family'
        qid = q['query_id']
        ae = detect_query_access_error(q)
        src_ref = pick_first(q, ('source_id', 'source', 'source_name', 'via_source', 'source_ref', 'sourceId'), None)
        src_ref = str(src_ref).strip() if src_ref not in (None, '') else None
        if ae is None and src_ref and src_ref in blocked_sources:
            blocked = blocked_sources.get(src_ref) or {}
            ae = _access_result('query', blocked.get('category'), blocked.get('http_status'),
                                'blocked_source:%s' % src_ref,
                                '来源 %s 访问受限/不可用：%s' % (src_ref, blocked.get('message') or ''))
            ae['field'] = 'source_id'
            ae['source_id'] = src_ref
        if ae is not None:
            if ae.get('source_id') is None and src_ref:
                ae['source_id'] = src_ref
            note = '查询未取得结果（%s，%s%s）：%s；未执行或未取得检索结果，未补造任何记录，不据此判断语料中是否存在相关记录。' % (
                ae.get('label'), ae.get('category'),
                (', http_status=%s' % ae['http_status']) if ae.get('http_status') else '',
                ae.get('message') or '')
            err_info = {'category': ae.get('category'), 'code': ae.get('code'),
                        'label': ae.get('label'), 'http_status': ae.get('http_status'),
                        'matched': ae.get('matched'), 'field': ae.get('field'),
                        'source_id': ae.get('source_id'),
                        'message': ae.get('message') or ''}
            base = {'query_id': qid, 'type': qtype or 'unknown', 'input': dict(q),
                    'normalized': None,
                    'scope': {'records_considered': 0, 'sources_considered': [],
                              'source_reference': src_ref},
                    'access_error': err_info}
            query_results.append(finish_query(base, [], [], [], [], [note], [ae['code']],
                                              ['ACCESS-ERROR'], force_status='error'))
            continue
        if qtype == 'number':
            query_results.append(run_number_query(q))
        elif qtype == 'topic':
            query_results.append(run_topic_query(q))
        elif qtype == 'family':
            query_results.append(run_family_query(q))
        else:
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
        ev = {'query_id': qr['query_id'], 'type': qr['type'], 'input': qr['input'],
              'normalized': qr['normalized'], 'status': qr['status'],
              'scope': qr['scope'], 'rules_applied': qr['rules_applied'],
              'hit_evidence': hit_ev, 'screened_out': qr['screened_out'],
              'restricted_items': qr['restricted_items'], 'near_misses': qr['near_misses'],
              'notes': qr.get('notes', [])}
        if qr.get('access_error'):
            ev['access_error'] = qr['access_error']
        evidence.append(ev)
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
        '每个来源逐项记录许可边界（字段可展示范围、留存期限、企业保密要求）；输入未声明的项标为 not_declared，不推断默认许可或留存期限。',
        'OCR 合并边界文本标注 ocr_boundary 且不保证逐字准确，引用前需回看原件。',
        '主题检索为可解释的词项/分类号/申请人/引证加权评分，不做语义向量检索；同义词与跨语言召回依赖查询关键词与分类号。',
        '本结果不构成侵权判定、自由实施分析、专利价值评估或法律意见。',
        '日期均来自输入字段（as_of/query_date/观察日期），运行不使用系统时钟，因此可重复得到相同结果。',
    ]
    if not official_checked:
        limitations.append('本案件未提供可用的官方登记观察（official_register 且未过期），因此所有专利的当前官方法律状态均为未知。')
    error_qids = [qr['query_id'] for qr in query_results if qr['status'] == 'error']
    blocked_sids = [s['source_id'] for s in sources_out if s.get('access_error')]
    if error_qids or blocked_sids:
        limitations.append('存在访问/接口异常（未取得结果的查询: %s；受限/不可用来源: %s）：相关查询返回 0 命中仅表示未取得结果，不代表语料中不存在相关记录；未绕过权限限制、未补造内容。'
                           % (', '.join(error_qids) or '无', ', '.join(blocked_sids) or '无'))
    if val['synthetic']:
        limitations.append('输入标记 synthetic=true：为自造合成样例，所有号码、机构、标题与状态均为虚构，数字仅用于自测，不代表官方评分。')
    all_hits = [h for qr in query_results for h in qr['hits']]
    qstats = {k: sum(1 for qr in query_results if qr['status'] == k)
              for k in ('matched', 'no_match', 'invalid', 'restricted_only', 'error')}
    license_counts = {}
    for s in sources_out:
        license_counts[s['license_level']] = license_counts.get(s['license_level'], 0) + 1
    summary = {
        'queries_total': len(query_results), 'queries_matched': qstats['matched'],
        'queries_no_match': qstats['no_match'], 'queries_invalid': qstats['invalid'],
        'queries_restricted_only': qstats['restricted_only'],
        'queries_error': qstats['error'], 'sources_blocked': len(blocked_sids),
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
    if error_qids:
        partial_reasons.append('访问/接口异常导致未取得结果的查询: %s（非无命中结论）' % ', '.join(error_qids))
    if blocked_sids:
        partial_reasons.append('访问受限/不可用来源: %s' % ', '.join(blocked_sids))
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
        elif qr['status'] == 'error':
            ae = qr.get('access_error') if isinstance(qr.get('access_error'), dict) else {}
            not_completed.append('%s:查询因访问/接口异常未取得结果（%s，%s%s），非无命中，未补造内容' % (
                qr['query_id'], ae.get('label'), ae.get('category'),
                (', http_status=%s' % ae['http_status']) if ae.get('http_status') else ''))
        else:
            not_completed.append('%s:查询无效或未执行（%s）' % (qr['query_id'], qr['status']))
    if not official_checked:
        not_completed.append('official_legal_status_verification:未核验当前官方登记，仅记录语料观察值')
    not_completed.append('exhaustive_family_expansion:未做完整简单族/扩展族核验，仅按可观察链接归并')
    not_completed.append('claim_scope_equivalence:未逐项比对同族成员权利要求范围')
    run_status = {'state': status, 'completed': completed,
                  'not_completed': not_completed, 'reasons': partial_reasons}
    review_queue = build_review_queue(val, records, legal_by_id, query_results, fam,
                                      sources_out, warnings, issues)
    summary['review_items_total'] = len(review_queue)
    case_brief = build_case_brief(val['case_id'], as_of, status, records, legal_by_id,
                                  query_results, fam, sources_out, restricted_all, summary,
                                  review_queue, run_status)
    field_mapping = {'version': 'FIELD-MAP-1', 'rows': FIELD_MAPPING_ROWS,
                     'note': '字段抽取与规范化口径；完整说明见 references/contract.md 与 references/rules.md。'}
    reproduce = {
        'pipeline': VERSION,
        'bundle_sha256': sha256_hex(canonical_json(data)),
        'bundle_version': val['bundle_version'],
        'commands': ['python3 -B scripts/patents.py run <bundle.json> <outdir>',
                     'python3 -B scripts/patents.py verify <outdir>/result.json <bundle.json>'],
        'note': '同一 bundle 重复运行应得到字节一致结果；日期仅取自输入 as_of/query_date，不使用系统时钟。',
    }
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
        'field_mapping': field_mapping, 'review_queue': review_queue,
        'case_brief': case_brief, 'reproduce': reproduce,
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


def build_brief_text(result):
    '''Deterministic compact Markdown digest of result.json (fast reading aid).'''
    r = result if isinstance(result, dict) else {}
    ver = r.get('verification') if isinstance(r.get('verification'), dict) else {}
    brief = r.get('case_brief') if isinstance(r.get('case_brief'), dict) else {}
    rs = r.get('run_status') if isinstance(r.get('run_status'), dict) else {}
    out = []
    out.append('# 检索结果摘要（由 result.json 确定性派生，非独立结论）')
    out.append('')
    out.append('- case_id: %s' % r.get('case_id'))
    out.append('- pipeline: %s | status: %s | as_of: %s | synthetic_input: %s'
               % (r.get('pipeline'), r.get('status'), r.get('as_of'), r.get('synthetic_input')))
    out.append('- verification: verified=%s, checks=%s/%s, core_sha256=%s'
               % (ver.get('verified'), ver.get('checks_passed'), ver.get('checks_total'),
                  ver.get('core_sha256')))
    out.append('- 说明: 本摘要只是 result.json 的确定性摘录；完整证据、定位、原文与不确定性以 result.json 为准。')
    out.append('')
    if brief.get('one_line'):
        out.append('## 一句话结论')
        out.append('')
        out.append(str(brief.get('one_line')))
        out.append('')
    fq5 = brief.get('five_questions') if isinstance(brief.get('five_questions'), dict) else {}
    if fq5:
        out.append('## 五问答复（case_brief.five_questions 摘要）')
        out.append('')
        wq = fq5.get('what_is_protected') if isinstance(fq5.get('what_is_protected'), dict) else {}
        wq_items = wq.get('items') if isinstance(wq.get('items'), list) else []
        wparts = []
        for it in wq_items[:8]:
            if isinstance(it, dict):
                locs = it.get('locators') if isinstance(it.get('locators'), list) else []
                wparts.append('%s | %s | %s%s' % (
                    it.get('record_id'), it.get('title') or '(无标题)', it.get('license_level'),
                    (' | ' + str(locs[0])) if locs else ''))
        out.append('- 要求保护什么: 命中记录 %d 条可展示摘录%s' % (
            len(wq_items), ('；' + '; '.join(wparts)) if wparts else '（无）'))
        fr = fq5.get('family_relations') if isinstance(fq5.get('family_relations'), dict) else {}
        out.append('- 同族/文献关联: families_total=%s, multi_member_count=%s, unresolved_links=%s, exhaustive=false, claim_scope_equal=unknown' % (
            fr.get('families_total'), fr.get('multi_member_count'), fr.get('unresolved_links')))
        lq = fq5.get('current_legal_status') if isinstance(fq5.get('current_legal_status'), dict) else {}
        lq_items = lq.get('items') if isinstance(lq.get('items'), list) else []
        lparts = []
        for it in lq_items[:8]:
            if isinstance(it, dict):
                lparts.append('%s:%s(official=%s%s%s)' % (
                    it.get('record_id'), it.get('assessment'), it.get('current_official_status'),
                    ', conflict' if it.get('conflict') else '',
                    ', needs_human_review' if it.get('needs_human_review') else ''))
        out.append('- 当前法律状态: patents_total=%s, official_verified_count=%s%s' % (
            lq.get('patents_total'), lq.get('official_verified_count'),
            ('；' + '; '.join(lparts)) if lparts else '（无专利记录）'))
        tq = fq5.get('same_topic_landscape') if isinstance(fq5.get('same_topic_landscape'), dict) else {}
        tq_items = tq.get('items') if isinstance(tq.get('items'), list) else []
        tparts = []
        for it in tq_items[:8]:
            if isinstance(it, dict):
                tparts.append('%s(status=%s%s, hits=%s)' % (
                    it.get('query_id'), it.get('status'),
                    (', error=' + str(it.get('error_category'))) if it.get('error_category') else '',
                    it.get('hit_count')))
        out.append('- 同主题分布: 主题查询 %d 个%s' % (
            len(tq_items), ('；' + '; '.join(tparts)) if tparts else '（无）'))
        aq = fq5.get('access_and_display_rights') if isinstance(fq5.get('access_and_display_rights'), dict) else {}
        aq_srcs = aq.get('sources') if isinstance(aq.get('sources'), list) else []
        lv = {}
        blocked = []
        for s in aq_srcs:
            if isinstance(s, dict):
                lk = str(s.get('license_level'))
                lv[lk] = lv.get(lk, 0) + 1
                sae = s.get('access_error') if isinstance(s.get('access_error'), dict) else None
                if sae:
                    blocked.append('%s(%s)' % (s.get('source_id'), sae.get('category')))
        out.append('- 可展示/引用权利: 来源 %d 个（green=%d, yellow=%d, red=%d）；访问受限来源: %s' % (
            len(aq_srcs), lv.get('green', 0), lv.get('yellow', 0), lv.get('red', 0),
            ', '.join(blocked) if blocked else '无'))
        out.append('')
    nc = rs.get('not_completed')
    if isinstance(nc, list) and nc:
        out.append('## 未完成与限制（run_status.not_completed）')
        out.append('')
        for x in nc:
            out.append('- %s' % x)
        out.append('')
    out.append('## 查询与命中')
    out.append('')
    qrs = r.get('query_results') if isinstance(r.get('query_results'), list) else []
    for qr in qrs:
        if not isinstance(qr, dict):
            continue
        qid = qr.get('query_id')
        hits = qr.get('hits') if isinstance(qr.get('hits'), list) else []
        line = '- %s [%s] status=%s hits=%d' % (qid, qr.get('type'), qr.get('status'), len(hits))
        ex = []
        norm = qr.get('normalized') if isinstance(qr.get('normalized'), dict) else {}
        if qr.get('type') == 'number' and norm.get('canonical'):
            ex.append('canonical=%s' % norm.get('canonical'))
        for key in ('near_misses', 'screened_out', 'restricted_items'):
            lst = qr.get(key) if isinstance(qr.get(key), list) else []
            if lst:
                ex.append('%s=%d' % (key, len(lst)))
        if ex:
            line += ' (' + ', '.join(ex) + ')'
        qae = qr.get('access_error') if isinstance(qr.get('access_error'), dict) else None
        if qae:
            line += ' [access_error=%s%s]' % (
                qae.get('category'),
                (', http_status=%s' % qae['http_status']) if qae.get('http_status') else '')
        out.append(line)
        for h in hits[:3]:
            if not isinstance(h, dict):
                continue
            canon = ''
            for n in h.get('numbers_normalized') or []:
                if isinstance(n, dict) and n.get('canonical'):
                    canon = str(n['canonical'])
                    break
            out.append('  - #%s %s | %s | score=%s%s' % (
                h.get('rank'), h.get('record_id'), h.get('title') or '(无标题)',
                h.get('score'), (' | ' + canon) if canon else ''))
        if len(hits) > 3:
            out.append('  - ... 其余 %d 条命中见 result.json 的 query_results[%s].hits' % (len(hits) - 3, qid))
    out.append('')
    fq = brief.get('five_questions') if isinstance(brief.get('five_questions'), dict) else {}
    famq = fq.get('family_relations') if isinstance(fq.get('family_relations'), dict) else {}
    fam_items = famq.get('items') if isinstance(famq.get('items'), list) else []
    if fam_items:
        out.append('## 同族（仅可观察链接，exhaustive=false）')
        out.append('')
        for f in fam_items:
            if isinstance(f, dict):
                out.append('- %s: %s | bases=%s | claim_scope_equal=%s' % (
                    f.get('observed_family_id'), ', '.join(str(x) for x in (f.get('members') or [])),
                    ','.join(str(x) for x in (f.get('link_bases') or [])), f.get('claim_scope_equal')))
        out.append('')
    ls = r.get('legal_status') if isinstance(r.get('legal_status'), dict) else {}
    if ls:
        out.append('## 法律状态（语料观察值，非官方登记现状）')
        out.append('')
        for rid in sorted(ls):
            la = ls[rid] if isinstance(ls[rid], dict) else {}
            tr = la.get('tracking') if isinstance(la.get('tracking'), dict) else {}
            out.append('- %s: assessment=%s | current_official_status=%s | latest_observed=%s | change_detected=%s | conflict=%s | stale=%s | needs_human_review=%s' % (
                rid, la.get('assessment'), la.get('current_official_status'),
                tr.get('latest_observed_status'), tr.get('change_detected'),
                la.get('conflict'), la.get('stale'), la.get('needs_human_review')))
            if la.get('headline'):
                out.append('  - %s' % la.get('headline'))
        out.append('')
    rq = r.get('review_queue') if isinstance(r.get('review_queue'), list) else []
    if rq:
        out.append('## 人工复核队列（%d 项）' % len(rq))
        out.append('')
        for item in rq:
            if isinstance(item, dict):
                out.append('- [%s] %s @ %s: %s' % (
                    item.get('priority'), item.get('code'), item.get('scope'),
                    item.get('suggested_action') or item.get('message') or ''))
        out.append('')
    unc = r.get('uncertainties') if isinstance(r.get('uncertainties'), list) else []
    if unc:
        counts = {}
        for u in unc:
            if isinstance(u, dict):
                code = str(u.get('code'))
                counts[code] = counts.get(code, 0) + 1
        out.append('## 不确定性代码计数（共 %d 条）' % len(unc))
        out.append('')
        out.append('- ' + ', '.join('%s x%d' % (k, counts[k]) for k in sorted(counts)))
        out.append('')
    lim = r.get('limitations') if isinstance(r.get('limitations'), list) else []
    if lim:
        out.append('## 局限性说明')
        out.append('')
        for x in lim:
            out.append('- %s' % x)
        out.append('')
    srcs = r.get('sources') if isinstance(r.get('sources'), list) else []
    if srcs:
        out.append('## 来源与许可')
        out.append('')
        for s in srcs:
            if isinstance(s, dict):
                sae = s.get('access_error') if isinstance(s.get('access_error'), dict) else None
                lb = s.get('license_boundary') if isinstance(s.get('license_boundary'), dict) else {}
                ds = lb.get('display_scope_effective') if isinstance(lb.get('display_scope_effective'), dict) else {}
                out.append('- %s: %s | license=%s | query_date=%s | display(title<=%s,abstract<=%s,claims<=%s,quote=%s) | retention=%s | confidentiality=%s%s' % (
                    s.get('source_id'), s.get('name'), s.get('license_level'), s.get('query_date'),
                    ds.get('title_limit', 0), ds.get('abstract_limit', 0), ds.get('claims_limit', 0),
                    ds.get('can_quote'), lb.get('retention') or '未声明', lb.get('confidentiality') or '未声明',
                    (' | access_error=%s' % sae.get('category')) if sae else ''))
        out.append('')
    rep = r.get('reproduce') if isinstance(r.get('reproduce'), dict) else {}
    if rep:
        out.append('## 复现')
        out.append('')
        out.append('- pipeline: %s | bundle_sha256: %s' % (rep.get('pipeline'), rep.get('bundle_sha256')))
        for c in rep.get('commands') or []:
            out.append('- `%s`' % c)
        out.append('')
    out.append('> 本摘要由 build_brief_text 确定性生成，与 result.json 同次产出；不替代 result.json、ledger.json 与 verify.json。')
    return '\n'.join(out) + '\n'
