#!/usr/bin/env python3
"""Offline deterministic CLI for patent and technical literature search."""
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
SKILL_ROOT = os.path.dirname(SCRIPT_DIR)

import sp_compare
import sp_numbers
import sp_pdf
import sp_pipeline
import sp_verify

USAGE = """用法:
  patents.py inspect <case.json>
  patents.py auto <case.json> <bundle.json>
  patents.py run <bundle.json> <outdir>
  patents.py verify <result.json> <bundle.json>
  patents.py brief <result.json> [<brief.md>]
  patents.py pdf <file.pdf> [<out.txt>] [--page N]
  patents.py normalize <号码> [<号码> ...]
  patents.py compare <bundle.json> <outdir>
  patents.py demo <outdir>

说明:
  - 全部命令离线运行、确定性输出、不写 __pycache__（建议 python3 -B）。
  - run 写出 <outdir>/result.json、ledger.json、verify.json、brief.md（result.json 的紧凑摘要）。
  - run 即使内部异常也会写出诚实降级 result.json（status=partial、verified=false）并返回 1。
  - brief 由 result.json 确定性生成紧凑 Markdown 摘要（可同时写入文件），便于快速阅读。
  - pdf 离线抽取 PDF 文本层（[pN Ln] 行定位）；无文本层时标注 ocr_required/encrypted，不伪造文本。
  - inspect/auto 兼容对象映射形式 records/sources/queries 与常见字段别名；auto 会抽取记录引用的本地 PDF/文本材料。
  - compare 写出 comparison.json 与 comparison.md，仅用于自造样例对照。
  - demo 用随附虚构样例跑通 run + verify + compare。
"""

RECORD_KEYS = ('record_id', 'kind', 'source_id', 'source_locator', 'locators', 'numbers', 'fields',
               'claim_versions', 'family_links', 'family_id_observed',
               'legal_status_observations', 'restrictions', 'ocr_boundary', 'ocr_note')
QUERY_KEYS = ('query_id', 'type', 'number', 'text', 'query', 'keywords', 'ipc_cpc',
              'applicants', 'seed_numbers', 'date_from', 'date_to', 'date_field',
              'min_score', 'family_id')


def _write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(sp_pipeline.dump_pretty(obj))


def _write_text(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def _find_key(obj, key, depth=2):
    if isinstance(obj, dict):
        if key in obj and obj[key] not in (None, ''):
            return obj[key]
        if depth > 0:
            for k in ('case', 'meta', 'metadata', 'input', 'task', 'context'):
                if isinstance(obj.get(k), dict):
                    found = _find_key(obj[k], key, depth - 1)
                    if found not in (None, ''):
                        return found
    return None


def _find_contract(data):
    if isinstance(data, dict):
        if isinstance(data.get('output_contract'), (dict, list)):
            return data['output_contract']
        for _k, v in data.items():
            if isinstance(v, dict):
                found = _find_contract(v)
                if found is not None:
                    return found
    return None


def _contract_keys(contract):
    if isinstance(contract, dict):
        return list(contract.keys())
    if isinstance(contract, list):
        return [str(x) for x in contract]
    return []


def _find_records(data):
    preferred = ('records', 'corpus', 'patents', 'documents', 'items', 'materials')
    rec_keys = ('record_id', 'id', 'title', 'numbers', 'abstract', 'fields',
                'publication_number', 'patent_number', 'claims_text', 'claims')

    def recish(x):
        return isinstance(x, dict) and any(k in x for k in rec_keys)

    def conv_map(m):
        if (isinstance(m, dict) and m and all(isinstance(v, dict) for v in m.values())
                and any(recish(v) for v in m.values())):
            out = []
            for k in m:
                item = dict(m[k])
                item.setdefault('record_id', str(k))
                out.append(item)
            return out
        return None

    def ok_list(lst):
        return (isinstance(lst, list) and bool(lst) and all(isinstance(x, dict) for x in lst)
                and any(recish(x) for x in lst))

    def walk(obj, depth):
        if not isinstance(obj, dict) or depth > 3:
            return None
        for key in preferred:
            val = obj.get(key)
            if ok_list(val):
                return val
            mapped = conv_map(val)
            if mapped:
                return mapped
        for _k, v in obj.items():
            if isinstance(v, dict):
                mapped = conv_map(v)
                if mapped:
                    return mapped
                found = walk(v, depth + 1)
                if found:
                    return found
            elif ok_list(v):
                keys_union = set()
                for x in v:
                    keys_union.update(x.keys())
                if keys_union & {'record_id', 'id'} or ('title' in keys_union and (
                        keys_union & {'numbers', 'abstract', 'fields', 'publication_number', 'patent_number'})):
                    return v
        return None

    return walk(data, 0) or []


def _find_sources(data):
    def srcish(x):
        return isinstance(x, dict) and any(k in x for k in ('source_id', 'id', 'name', 'license_level',
                                                             'license', 'access_level', 'query_date'))

    def conv_map(m):
        if isinstance(m, dict) and m and all(isinstance(v, (dict, str)) for v in m.values()):
            if any(srcish(v) for v in m.values()):
                out = []
                for k in m:
                    v = m[k]
                    item = dict(v) if isinstance(v, dict) else {'name': str(v)}
                    item.setdefault('source_id', str(k))
                    out.append(item)
                return out
        return None

    def ok_list(lst):
        return (isinstance(lst, list) and bool(lst) and all(isinstance(x, dict) for x in lst)
                and all(('source_id' in x or 'id' in x or 'name' in x) for x in lst))

    def walk(obj, depth):
        if not isinstance(obj, dict) or depth > 3:
            return None
        for key in ('sources', 'data_sources', 'licenses', 'source_registry'):
            val = obj.get(key)
            if ok_list(val):
                return val
            mapped = conv_map(val)
            if mapped:
                return mapped
        for _k, v in obj.items():
            if isinstance(v, dict):
                mapped = conv_map(v)
                if mapped:
                    return mapped
                found = walk(v, depth + 1)
                if found:
                    return found
            elif ok_list(v):
                return v
        return None

    return walk(data, 0) or []


def _find_queries(data):
    typed_keys = ('number_queries', 'topic_queries', 'family_queries',
                  'patent_number_queries', 'subject_queries')
    tmap = {'number_queries': 'number', 'topic_queries': 'topic', 'family_queries': 'family',
            'patent_number_queries': 'number', 'subject_queries': 'topic'}

    def is_query(x):
        return isinstance(x, dict) and ('query_id' in x or ('type' in x and any(
            k in x for k in ('number', 'keywords', 'text', 'query', 'family_id', 'topic',
                             'patent_number', 'query_text', 'subject', 'seeds', 'seed_numbers'))))

    def conv_dict(m):
        if isinstance(m, dict) and m and all(isinstance(v, (dict, str)) for v in m.values()):
            if any(is_query(v) for v in m.values()):
                out = []
                for k in m:
                    v = m[k]
                    item = dict(v) if isinstance(v, dict) else {'text': v}
                    item.setdefault('query_id', str(k))
                    out.append(item)
                return out
        return None

    def conv_list(lst):
        if isinstance(lst, list) and lst:
            out = []
            for item in lst:
                if isinstance(item, str):
                    out.append({'text': item})
                elif isinstance(item, dict) and is_query(item):
                    out.append(item)
                else:
                    return None
            return out
        return None

    def typed_list(obj, key):
        lst = obj.get(key)
        if isinstance(lst, list) and lst and all(isinstance(x, (dict, str)) for x in lst):
            out = []
            for x in lst:
                if isinstance(x, str):
                    out.append({'text': x, 'type': tmap[key]})
                else:
                    item = dict(x)
                    item.setdefault('type', tmap[key])
                    out.append(item)
            return out
        return None

    def walk(obj, depth):
        if not isinstance(obj, dict) or depth > 3:
            return None
        for key in ('queries', 'search_queries', 'requests'):
            val = obj.get(key)
            got = conv_list(val) or conv_dict(val)
            if got:
                return got
        combined = []
        for key in typed_keys:
            got = typed_list(obj, key)
            if got:
                combined.extend(got)
        if combined:
            return combined
        for _k, v in obj.items():
            got = conv_list(v) or conv_dict(v)
            if got:
                return got
            if isinstance(v, dict):
                found = walk(v, depth + 1)
                if found:
                    return found
        return None

    return walk(data, 0) or []


def _describe_ref(ref, base_dir):
    info = {'ref': ref, 'exists': False, 'kind': 'other', 'bytes': None, 'readable': False}
    low = ref.lower()
    if low.endswith('.pdf'):
        info['kind'] = 'pdf'
    elif low.endswith(('.txt', '.md')):
        info['kind'] = 'text'
    cands = []
    if os.path.isabs(ref):
        cands.append(ref)
    else:
        if base_dir:
            cands.append(os.path.join(base_dir, ref))
        cands.append(ref)
        base = os.path.basename(ref.replace('\\', '/'))
        if base_dir and base and base != ref:
            cands.append(os.path.join(base_dir, base))
    path = None
    for cand in cands:
        try:
            if os.path.isfile(cand):
                path = cand
                break
        except OSError:
            continue
    if path is None:
        return info
    info['exists'] = True
    try:
        info['bytes'] = os.path.getsize(path)
        info['readable'] = os.access(path, os.R_OK)
    except OSError:
        return info
    try:
        if info['kind'] == 'pdf':
            info['pdf_header'] = sp_pdf.looks_like_pdf(path)
            if info['pdf_header'] and info['bytes'] is not None and info['bytes'] <= 16 * 1024 * 1024:
                res = sp_pdf.extract_pdf(path, page_limit=50)
                if res.get('ok'):
                    info['pdf_summary'] = {
                        'pages_total': res.get('pages_total'),
                        'pages_extracted': res.get('pages_extracted'),
                        'text_layer': res.get('text_layer'),
                        'ocr_required': res.get('ocr_required'),
                        'likely_scanned': res.get('likely_scanned'),
                        'encrypted': res.get('encrypted'),
                        'total_chars': res.get('total_chars'),
                        'page_limit_applied': res.get('page_limit_applied'),
                    }
                else:
                    info['pdf_error'] = (res.get('error') or {}).get('code')
        elif info['kind'] == 'text':
            with open(path, 'rb') as f:
                head = f.read(4096)
            info['text_preview_chars'] = len(head.decode('utf-8', errors='replace').strip())
    except OSError:
        info['readable'] = False
    except Exception:
        pass
    return info


def summarize_case(data, base_dir=None):
    contract = _find_contract(data)
    records = _find_records(data)
    queries = _find_queries(data)
    sources = _find_sources(data)
    refs = []

    def walk_refs(obj, depth):
        if depth > 4:
            return
        if isinstance(obj, str):
            low = obj.lower()
            if len(obj) < 240 and any(low.endswith(ext) for ext in ('.pdf', '.txt', '.md', '.json', '.csv', '.xml')):
                if obj not in refs:
                    refs.append(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                walk_refs(v, depth + 1)
        elif isinstance(obj, list):
            for v in obj[:60]:
                walk_refs(v, depth + 1)

    walk_refs(data, 0)
    alias_preview = {}
    if isinstance(data, dict):
        for k in sorted(data.keys()):
            target = sp_pipeline.CONTRACT_ALIASES.get(sp_pipeline._norm_key(k))
            if target:
                alias_preview[k] = target
    records_preview = []
    for i, r in enumerate(records[:10]):
        if not isinstance(r, dict):
            continue
        flds = r.get('fields') if isinstance(r.get('fields'), dict) else {}
        rid = r.get('record_id') or r.get('id') or ('R%02d' % (i + 1))
        raw_nums = r.get('numbers') if r.get('numbers') is not None else flds.get('numbers')
        if raw_nums not in (None, ''):
            nums_count = len(raw_nums) if isinstance(raw_nums, (list, dict)) else 1
        else:
            nums_count = sum(1 for k in ('publication_number', 'grant_number', 'patent_number',
                                         'application_number', 'priority_number', 'pct_number', 'number')
                             if r.get(k) not in (None, ''))
        raw_legal = r.get('legal_status_observations')
        if isinstance(raw_legal, list):
            legal_count = len(raw_legal)
        elif r.get('legal_status') or r.get('status_text') or r.get('status'):
            legal_count = 1
        else:
            legal_count = 0
        loc = r.get('source_locator') or r.get('locator') or flds.get('source_locator')
        records_preview.append({
            'record_id': str(rid), 'kind': r.get('kind'),
            'source_id': r.get('source_id') or flds.get('source_id'),
            'has_locator': bool(isinstance(loc, str) and loc.strip()),
            'numbers_count': nums_count,
            'ocr_flag': bool(r.get('ocr_boundary') or flds.get('ocr_boundary') or r.get('ocr')
                             or flds.get('ocr') or r.get('merged_ocr') or flds.get('merged_ocr')
                             or r.get('ocr_note') or flds.get('ocr_note')),
            'legal_obs_count': legal_count,
        })
    return {
        'case_id': _find_key(data, 'case_id'),
        'top_level_keys': sorted(data.keys()) if isinstance(data, dict) else [],
        'output_contract_keys': _contract_keys(contract),
        'output_contract_present': contract is not None,
        'records_like_list_found': len(records),
        'queries_like_list_found': len(queries),
        'sources_like_list_found': len(sources),
        'sample_record_keys': sorted(records[0].keys()) if records else [],
        'sample_query_keys': sorted(queries[0].keys()) if queries else [],
        'file_references': refs[:20],
        'file_reference_details': [_describe_ref(r, base_dir) for r in refs[:20]],
        'contract_alias_preview': alias_preview,
        'records_preview': records_preview,
        'note': '检查结构化输入骨架并核对被引用本地材料的存在性与 PDF 文本层摘要（只读）；不读取内容进结果、不推断缺失字段、不伪造文本。',
    }


def cmd_inspect(path):
    data = sp_pipeline.load_json(path)
    base_dir = os.path.dirname(os.path.abspath(path))
    print(sp_pipeline.dump_pretty(summarize_case(data, base_dir=base_dir)), end='')
    return 0


LICENSE_WORDS = {
    'green': 'green', 'g': 'green', '绿': 'green', '绿级': 'green',
    'yellow': 'yellow', 'y': 'yellow', '黄': 'yellow', '黄级': 'yellow', 'amber': 'yellow', 'limited': 'yellow',
    'red': 'red', 'r': 'red', '红': 'red', '红级': 'red', 'restricted': 'red', 'blocked': 'red', 'proprietary': 'red',
}


def _auto_license(val):
    if not isinstance(val, str):
        return None
    t = val.strip().lower()
    if t in LICENSE_WORDS:
        return LICENSE_WORDS[t]
    for word in ('green', 'yellow', 'amber', 'restricted', 'red'):
        if word in t:
            return LICENSE_WORDS[word]
    for word in ('绿', '黄', '红'):
        if word in val:
            return LICENSE_WORDS[word]
    return None


SOURCE_ACCESS_KEYS = ('access_status', 'availability', 'access_error', 'error', 'error_message',
                      'api_error', 'failure', 'http_status', 'status_code', 'status', 'state',
                      'login_required', 'auth_required', 'requires_login', 'requires_auth',
                      'rate_limited', 'available', 'accessible', 'authorized', 'reason')
SOURCE_BOUNDARY_KEYS = ('license_boundary', 'rights', 'compliance', 'license_terms',
                        'permitted_fields', 'display_fields', 'field_scope', 'display_scope',
                        'retention', 'retention_period', 'retention_days', 'retention_policy',
                        'confidentiality', 'confidentiality_requirement', 'confidentiality_level',
                        'security_requirement', 'attribution', 'attribution_requirement',
                        'citation_requirement', 'redistribution', 'redistribution_policy')


def _auto_sources(data, records, todo):
    raw = _find_sources(data)
    if isinstance(raw, dict):
        conv = []
        for k in sorted(raw.keys()):
            v = raw[k]
            item = dict(v) if isinstance(v, dict) else {'name': str(v)}
            item.setdefault('source_id', str(k))
            conv.append(item)
        raw = conv
    sources = []
    covered = set()
    for i, s in enumerate(raw):
        if not isinstance(s, dict):
            continue
        sid = str(s.get('source_id') or s.get('id') or 's%d' % (i + 1)).strip()
        if sid in covered:
            todo.append('来源 %s 重复，已保留首个' % sid)
            continue
        lic = None
        for lk in ('license_level', 'license', 'access_level', 'level', 'tier'):
            lic = _auto_license(s.get(lk))
            if lic:
                if lk != 'license_level':
                    todo.append('来源 %s 的许可等级取自字段 %s，请核对口径' % (sid, lk))
                break
        entry = {'source_id': sid,
                 'name': str(s.get('name') or s.get('title') or sid),
                 'version': str(s.get('version') or s.get('edition') or 'unknown'),
                 'query_date': s.get('query_date') or s.get('accessed') or s.get('as_of')
                               or s.get('retrieved') or s.get('last_checked') or s.get('date'),
                 'license_level': lic,
                 'license': str(s.get('license_text') or s.get('license_note')
                                or (s.get('license') if isinstance(s.get('license'), str)
                                    and s.get('license').strip().lower() not in LICENSE_WORDS else '') or ''),
                 'notes': str(s.get('notes') or 'auto 抽取，来源元数据待人工核对')}
        for ak in SOURCE_ACCESS_KEYS:
            if ak in s and s[ak] not in (None, '', [], {}):
                entry[ak] = s[ak]
        for bk in SOURCE_BOUNDARY_KEYS:
            if bk in s and s[bk] not in (None, '', [], {}):
                entry[bk] = s[bk]
        if not any(k in entry for k in ('license_boundary', 'permitted_fields', 'retention', 'confidentiality')):
            todo.append('为来源 %s 补充字段可展示范围/留存期限/企业保密要求（许可边界）' % sid)
        if not entry['query_date']:
            todo.append('来源 %s 缺少 query_date，请补齐查询日期' % sid)
        if entry['license_level'] is None:
            todo.append('来源 %s 缺少有效 license_level（green/yellow/red），请按实际许可条款补齐' % sid)
        sources.append(entry)
        covered.add(sid)
    for r in records:
        sid = r.get('source_id')
        if isinstance(sid, str) and sid and sid not in covered and sid != 'unregistered':
            sources.append({'source_id': sid, 'name': sid, 'version': 'unknown',
                            'query_date': None, 'license_level': None, 'license': '',
                            'notes': 'auto 占位来源，待人工补全'})
            covered.add(sid)
            todo.append('为来源 %s 补全 name/version/query_date/license_level' % sid)
    return sources


RECORD_ID_KEYS = ('record_id', 'id', 'rid', 'key', 'patent_id', 'doc_id', 'document_id')
NUM_ALIASES = (
    ('publication', ('publication_number', 'publication_no', 'pub_number', 'pub_no', 'publn')),
    ('grant', ('grant_number', 'grant_no', 'patent_number', 'patent_no')),
    ('application', ('application_number', 'application_no', 'app_number', 'app_no')),
    ('priority', ('priority_number', 'priority_no')),
    ('pct_application', ('pct_number', 'pct_application')),
    ('unknown', ('number',)),
)
FIELD_ALIASES = (
    ('title', ('title', 'name', 'patent_title')),
    ('abstract', ('abstract', 'summary')),
    ('claims_text', ('claims_text', 'claims', 'claim_text')),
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
    ('ocr_boundary', ('ocr_boundary', 'ocr', 'merged_ocr', 'ocr_merged')),
    ('ocr_note', ('ocr_note', 'ocr_notes')),
)
KIND_WORDS = {
    'patent': 'patent', 'patents': 'patent', 'patent_record': 'patent', '专利': 'patent',
    'literature': 'literature', 'paper': 'literature', 'article': 'literature',
    'journal': 'literature', 'review': 'literature', 'conference': 'literature',
    '文献': 'literature', '论文': 'literature',
}
OCR_MARKERS = ('ocr merged', 'merged ocr', 'merged column', 'columns merged', 'merged cell',
               'ocr boundary', 'ocr 合并', '合并列', '合并文本', 'ocr合并', '合并单元格', 'ocr边界')
MATERIAL_KEYS = ('file', 'pdf', 'pdf_path', 'pdf_file', 'attachment', 'attachments',
                 'material', 'materials', 'document', 'document_path', 'document_file',
                 'source_file', 'source_path', 'local_file', 'content_file', 'path',
                 'facsimile', 'facsimile_path', 'facsimile_file', 'original_pdf',
                 'original_file', 'patent_pdf')
AUTO_PDF_TEXT_LIMIT = 12000


def _material_refs(rec, fields):
    raw = []
    for container in (rec, fields):
        if not isinstance(container, dict):
            continue
        for key in MATERIAL_KEYS:
            val = container.get(key)
            if val is None:
                continue
            if isinstance(val, dict):
                for k2 in ('path', 'file', 'pdf', 'pdf_path', 'filename', 'name', 'ref', 'href'):
                    if val.get(k2) not in (None, ''):
                        raw.append(val.get(k2))
                for v in val.values():
                    if isinstance(v, str):
                        raw.append(v)
            else:
                for x in sp_pipeline.as_list(val):
                    if isinstance(x, dict):
                        for k2 in ('path', 'file', 'filename', 'name', 'ref', 'href'):
                            if x.get(k2) not in (None, ''):
                                raw.append(x.get(k2))
                    elif isinstance(x, str):
                        raw.append(x)
    for key in ('source_locator', 'locator'):
        for container in (rec, fields):
            if isinstance(container, dict):
                v = container.get(key)
                if isinstance(v, str):
                    raw.append(v)
    for container in (rec, fields):
        if isinstance(container, dict):
            for x in sp_pipeline.as_list(container.get('locators')):
                if isinstance(x, str):
                    raw.append(x)
    refs = []
    for r in raw:
        if not isinstance(r, str):
            continue
        ref = r.strip()
        if not ref or len(ref) > 240:
            continue
        base = ref.split('#', 1)[0].strip()
        low = base.lower()
        if not any(low.endswith(ext) for ext in ('.pdf', '.txt', '.md')):
            continue
        if base not in refs:
            refs.append(base)
    return refs


def _resolve_material(base_dir, ref):
    cands = []
    if os.path.isabs(ref):
        cands.append(ref)
    else:
        if base_dir:
            cands.append(os.path.join(base_dir, ref))
        cands.append(ref)
        base = os.path.basename(ref.replace('\\', '/'))
        if base_dir and base and base != ref:
            cands.append(os.path.join(base_dir, base))
    for cand in cands:
        try:
            if os.path.isfile(cand):
                return cand
        except OSError:
            continue
    return None


def _auto_attach_materials(item, rec, fields, base_dir, todo):
    refs = _material_refs(rec, fields)
    if not refs:
        return
    rid = item.get('record_id')
    locators = []
    for src in (item.get('locators'), fields.get('locators'), rec.get('locators')):
        for v in sp_pipeline.as_list(src):
            if isinstance(v, str) and v.strip() and v.strip() not in locators:
                locators.append(v.strip())
    text_parts = []
    details = []
    for ref in refs:
        path = _resolve_material(base_dir, ref)
        base_name = os.path.basename(ref.replace('\\', '/'))
        if path is None:
            todo.append('%s 引用的材料 %s 未在本地找到，未能抽取文本；请人工补充或核对路径' % (rid, base_name))
            continue
        low = ref.lower()
        if low.endswith('.pdf'):
            if not sp_pdf.looks_like_pdf(path):
                todo.append('%s 引用的 %s 不是有效 PDF（缺 PDF 头），未抽取，请核对文件' % (rid, base_name))
                continue
            res = sp_pdf.extract_pdf(path, page_limit=200)
            if not res.get('ok'):
                err = res.get('error') or {}
                todo.append('%s 的 PDF %s 解析失败（%s），未抽取文本，请人工处理' % (rid, base_name, err.get('code')))
                continue
            loc = sp_pdf.locate(base_name, 1, 1)
            det = {
                'file': base_name, 'pages_total': res.get('pages_total'),
                'pages_extracted': res.get('pages_extracted'),
                'chars_extracted': res.get('total_chars'),
                'truncated': bool(res.get('page_limit_applied')),
                'text_layer': res.get('text_layer'),
                'ocr_required': res.get('ocr_required'),
                'likely_scanned': res.get('likely_scanned'),
                'encrypted': res.get('encrypted'),
                'image_xobjects': res.get('image_xobjects'),
                'source_locator': loc if res.get('text_layer') else None,
            }
            if res.get('encrypted'):
                det['note'] = 'encrypted'
                todo.append('%s 的 PDF %s 已加密，未解密未抽取；请提供已授权/已解密的副本' % (rid, base_name))
            elif not res.get('text_layer'):
                det['note'] = 'no_text_layer'
                todo.append('%s 的 PDF %s 未检测到文本层（疑似扫描件，需 OCR）；未伪造文本，请人工 OCR 或提供文本版' % (rid, base_name))
            else:
                extracted = sp_pdf.format_text(res.get('pages') or [], max_chars=AUTO_PDF_TEXT_LIMIT)
                if extracted:
                    text_parts.append(extracted)
                detail_pages = res.get('pages') or []
                det['pages_with_text'] = sum(1 for pg in detail_pages
                                             if isinstance(pg, dict) and pg.get('char_count'))
                if loc not in locators:
                    locators.append(loc)
                if not item.get('source_locator') and not fields.get('source_locator'):
                    item['source_locator'] = loc
                todo.append('%s 从 PDF %s 抽取文本 %d 字符（%d 页，共 %d 页%s）；已置于 fields.text，请核对文本层质量，如需逐行引用可在 locators 中补充 %s#pN-Ln 形式的定位' % (
                    rid, base_name, res.get('total_chars') or 0, res.get('pages_extracted') or 0,
                    res.get('pages_total') or 0, '，已按页数截断' if res.get('page_limit_applied') else '', base_name))
                if res.get('warnings'):
                    todo.append('%s 的 PDF %s 解析告警: %s' % (rid, base_name, '; '.join(str(w) for w in res['warnings'][:3])))
            details.append(det)
        else:
            try:
                with open(path, 'rb') as f:
                    raw = f.read(AUTO_PDF_TEXT_LIMIT * 4 + 1)
                txt = raw.decode('utf-8', errors='replace')
            except OSError as e:
                todo.append('%s 的文本材料 %s 读取失败（%s），未抽取' % (rid, base_name, type(e).__name__))
                continue
            txt = txt.strip()
            if not txt:
                todo.append('%s 的文本材料 %s 为空，未抽取' % (rid, base_name))
                continue
            loc = sp_pdf.locate(base_name, 1, 1)
            if loc not in locators:
                locators.append(loc)
            if not item.get('source_locator') and not fields.get('source_locator'):
                item['source_locator'] = loc
            text_parts.append(txt[:AUTO_PDF_TEXT_LIMIT])
            details.append({'file': base_name, 'chars_extracted': len(txt),
                            'truncated': len(txt) > AUTO_PDF_TEXT_LIMIT,
                            'text_layer': True, 'ocr_required': False, 'source_locator': loc})
            todo.append('%s 从文本材料 %s 读取 %d 字符；已置于 fields.text，请核对定位并补充 %s#pN-Ln 行定位' % (
                rid, base_name, min(len(txt), AUTO_PDF_TEXT_LIMIT), base_name))
    if details:
        prev = item.get('material_extraction')
        if not isinstance(prev, list):
            prev = []
        item['material_extraction'] = prev + details
    if text_parts:
        merged = '\n\n'.join(text_parts).strip()
        if len(merged) > AUTO_PDF_TEXT_LIMIT:
            merged = merged[:AUTO_PDF_TEXT_LIMIT]
            todo.append('%s 抽取文本超过 %d 字符，已截断；如不足请分段补充' % (rid, AUTO_PDF_TEXT_LIMIT))
        if merged:
            cur = fields.get('text')
            if cur in (None, '') or not str(cur).strip():
                fields['text'] = merged
            else:
                fields['extracted_text'] = merged
    if locators:
        item['locators'] = locators


def _auto_records(raw_records, todo, base_dir=None):
    out = []
    for i, rec in enumerate(raw_records):
        if not isinstance(rec, dict):
            continue
        item = {}
        for k in RECORD_KEYS:
            if k in rec and rec[k] is not None:
                item[k] = rec[k]
        rid = None
        for k in RECORD_ID_KEYS:
            v = rec.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                rid = str(v).strip()
                break
        if rid is None:
            rid = 'R%02d' % (i + 1)
            todo.append('records[%d] 缺少 record_id，已占位为 %s，请核对' % (i, rid))
        item['record_id'] = rid
        fields = item.get('fields')
        if not isinstance(fields, dict):
            fields = {}
            for fk in ('title', 'abstract', 'claims_text', 'text', 'description', 'keywords',
                       'applicants', 'inventors', 'ipc_cpc', 'priority_date', 'filing_date',
                       'publication_date', 'grant_date', 'citations', 'year', 'venue',
                       'authors', 'language', 'ocr_boundary', 'ocr_note'):
                if fk in rec and rec[fk] is not None:
                    fields[fk] = rec[fk]
        else:
            fields = dict(fields)
            for lk in ('keywords', 'ipc_cpc', 'applicants', 'inventors', 'citations'):
                if lk not in fields and lk in rec and rec[lk] is not None:
                    fields[lk] = rec[lk]
        item['fields'] = fields
        for canon, aliases in FIELD_ALIASES:
            if fields.get(canon) in (None, ''):
                for ak in aliases:
                    if ak != canon and ak in rec and rec[ak] not in (None, ''):
                        fields[canon] = rec[ak]
                        break
        if fields.get('ocr_boundary'):
            item['ocr_boundary'] = True
        if fields.get('ocr_note') and not item.get('ocr_note'):
            item['ocr_note'] = fields['ocr_note']
        if not item.get('numbers') and not fields.get('numbers'):
            nums = []
            for ntype, keys in NUM_ALIASES:
                for k in keys:
                    if k in rec and rec[k] not in (None, ''):
                        for x in sp_pipeline.as_list(rec[k]):
                            if isinstance(x, dict):
                                x = x.get('value') or x.get('number')
                            if x not in (None, ''):
                                nums.append({'type': ntype, 'value': x})
                        break
            for k in ('priority_claims', 'priorities', 'priority_numbers'):
                if k in rec and rec[k] not in (None, ''):
                    for x in sp_pipeline.as_list(rec[k]):
                        if isinstance(x, dict):
                            x = x.get('value') or x.get('number')
                        if x not in (None, ''):
                            nums.append({'type': 'priority', 'value': x})
            if nums:
                item['numbers'] = nums
                todo.append('%s 的 numbers 由平铺字段别名抽取（%d 项），请核对号码类型' % (item['record_id'], len(nums)))
        kind_raw = rec.get('kind') or rec.get('record_type') or rec.get('type')
        kind_alias = KIND_WORDS.get(kind_raw.strip().lower()) if isinstance(kind_raw, str) else None
        if item.get('kind') not in ('patent', 'literature'):
            if kind_alias:
                item['kind'] = kind_alias
                todo.append('%s kind 由别名字段推断为 %s，请核对' % (item['record_id'], kind_alias))
            else:
                item['kind'] = 'patent' if (item.get('numbers') or fields.get('numbers')) else 'literature'
                todo.append('%s 未声明 kind，已推断为 %s，请核对' % (item['record_id'], item['kind']))
        if not item.get('source_id'):
            for k in ('source', 'source_name'):
                v = rec.get(k)
                if isinstance(v, str) and v.strip():
                    item['source_id'] = v.strip()
                    todo.append('%s source_id 取自字段 %s，请核对与 sources 登记一致' % (rid, k))
                    break
        if not item.get('source_locator') and not fields.get('source_locator'):
            for k in ('locator', 'source_ref', 'reference_location'):
                v = rec.get(k)
                if isinstance(v, str) and v.strip():
                    item['source_locator'] = v.strip()
                    todo.append('%s source_locator 取自字段 %s，请核对定位' % (rid, k))
                    break
        if not item.get('source_locator') and not fields.get('source_locator') and isinstance(rec.get('locators'), list):
            item['locators'] = list(rec['locators'])
        if not item.get('source_locator') and not fields.get('source_locator'):
            todo.append('%s 缺少 source_locator，请填写原始文件与页码/段落定位' % rid)
        if not item.get('source_id') and not fields.get('source_id'):
            item['source_id'] = 'unregistered'
            todo.append('%s 缺少 source_id，请登记来源' % rid)
        if item.get('family_id_observed') is None:
            for k in ('family_id', 'family', 'observed_family_id'):
                v = rec.get(k)
                if isinstance(v, (str, int)) and str(v).strip():
                    item['family_id_observed'] = str(v).strip()
                    todo.append('%s family_id_observed 取自字段 %s，请核对' % (rid, k))
                    break
        obs = item.get('legal_status_observations')
        if not isinstance(obs, list):
            raw_status = None
            for k in ('legal_status', 'status_text', 'status', 'legal_status_text'):
                v = rec.get(k)
                if v not in (None, ''):
                    raw_status = v
                    break
            if isinstance(raw_status, dict):
                raw_status = raw_status.get('raw_text') or raw_status.get('status') or raw_status.get('text')
            if raw_status not in (None, ''):
                item['legal_status_observations'] = [{
                    'raw_text': str(raw_status),
                    'as_of': rec.get('status_date') or rec.get('legal_status_date')
                             or rec.get('as_of') or rec.get('status_as_of'),
                    'source_type': rec.get('status_source_type') or rec.get('legal_status_source_type') or 'corpus_record',
                    'is_official_register': bool(rec.get('is_official_register')),
                    'source_id': item.get('source_id'),
                    'source_locator': rec.get('status_locator') or item.get('source_locator') or fields.get('source_locator'),
                }]
                todo.append('%s 的法律状态观察由平铺字段生成，请核对 as_of、source_type、is_official_register 与定位' % rid)
        _auto_attach_materials(item, rec, fields, base_dir, todo)
        text_probe = ' '.join(str(fields.get(k) or '') for k in ('title', 'abstract', 'claims_text', 'text', 'extracted_text', 'ocr_note'))
        low_probe = text_probe.lower()
        if not item.get('ocr_boundary') and any(m in low_probe or m in text_probe for m in OCR_MARKERS):
            item['ocr_boundary'] = True
            todo.append('%s 文本含 OCR 合并/边界提示，已标记 ocr_boundary=true，请补充 ocr_note 并回看原件' % rid)
        if item['kind'] == 'patent' and not (item.get('numbers') or fields.get('numbers')):
            todo.append('%s 为专利但缺少 numbers，请补公开号/申请号/优先权号或改 kind' % rid)
        for ob in item.get('legal_status_observations') or []:
            if isinstance(ob, dict) and ob.get('is_official_register') and str(ob.get('source_type') or '') != 'official_register':
                todo.append('%s 有观察标 is_official_register=true 但 source_type 非 official_register，run 时会按非官方处理' % rid)
        out.append(item)
    return out


QUERY_TYPE_ALIASES = {
    'number': 'number', 'patent_number': 'number', 'number_query': 'number', 'num': 'number',
    '号码': 'number', '专利号': 'number', '号码查询': 'number',
    'topic': 'topic', 'subject': 'topic', 'keyword': 'topic', 'topic_query': 'topic',
    'theme': 'topic', 'subject_query': 'topic', '主题': 'topic', '关键词': 'topic', '主题检索': 'topic',
    'family': 'family', 'family_id': 'family', 'family_query': 'family', '同族': 'family', '同族查询': 'family',
}
QUERY_ALIAS_MAP = (
    ('type', ('type', 'query_type', 'kind')),
    ('query_id', ('query_id', 'id', 'qid')),
    ('number', ('number', 'patent_number', 'query_number', 'number_value', 'value')),
    ('text', ('text', 'query', 'query_text', 'question', 'topic_text', 'subject')),
    ('keywords', ('keywords', 'terms')),
    ('ipc_cpc', ('ipc_cpc', 'ipc', 'cpc', 'classifications', 'classification')),
    ('applicants', ('applicants', 'applicant', 'assignees', 'assignee')),
    ('seed_numbers', ('seed_numbers', 'seeds', 'seed', 'citation_seeds', 'seed_number')),
    ('date_from', ('date_from', 'from_date', 'start_date', 'date_start')),
    ('date_to', ('date_to', 'to_date', 'end_date', 'date_end')),
    ('date_field', ('date_field', 'date_basis')),
    ('min_score', ('min_score', 'threshold')),
    ('family_id', ('family_id', 'family', 'observed_family_id', 'family_query')),
)


QUERY_ACCESS_KEYS = ('error', 'error_message', 'execution_error', 'access_error', 'failure',
                     'failure_reason', 'blocked_reason', 'exception', 'http_status', 'status_code',
                     'error_status', 'status', 'execution_status', 'run_status', 'state',
                     'executed', 'completed', 'not_executed', 'skipped', 'error_code',
                     'source_id', 'source', 'source_name', 'via_source', 'source_ref')


def _auto_queries(raw_queries, todo):
    queries = []
    for i, q in enumerate(raw_queries):
        if isinstance(q, str):
            q = {'text': q}
        if not isinstance(q, dict):
            continue
        qq = {}
        for canon, aliases in QUERY_ALIAS_MAP:
            if q.get(canon) is not None:
                qq[canon] = q[canon]
                continue
            for ak in aliases:
                if ak != canon and q.get(ak) is not None:
                    qq[canon] = q[ak]
                    break
        if 'eval' in q:
            qq['eval'] = q['eval']
        for ak in QUERY_ACCESS_KEYS:
            if ak in q and q[ak] not in (None, '', [], {}) and ak not in qq:
                qq[ak] = q[ak]
        if not qq.get('query_id'):
            qq['query_id'] = 'Q%d' % (i + 1)
            todo.append('queries[%d] 缺少 query_id，已占位为 %s' % (i, qq['query_id']))
        qq['query_id'] = str(qq['query_id'])
        raw_type = str(qq.get('type') or '').strip().lower()
        qtype = QUERY_TYPE_ALIASES.get(raw_type)
        if raw_type and qtype is None:
            todo.append('%s 查询类型 %r 未知，按字段推断' % (qq['query_id'], qq.get('type')))
        if qtype is None:
            if qq.get('number') is not None:
                qtype = 'number'
            elif qq.get('family_id'):
                qtype = 'family'
            else:
                qtype = 'topic'
            todo.append('%s 未声明 type，已推断为 %s' % (qq['query_id'], qtype))
        elif raw_type != qtype:
            todo.append('%s type 别名 %r 已规范为 %s' % (qq['query_id'], qq.get('type'), qtype))
        qq['type'] = qtype
        if (qtype == 'topic' and qq.get('text')
                and not (qq.get('keywords') or qq.get('ipc_cpc') or qq.get('applicants')
                         or qq.get('seed_numbers'))):
            probe = sp_numbers.normalize_number(str(qq['text']))
            if probe.get('digits') and len(str(probe['digits'])) >= 4 and probe.get('jurisdiction'):
                qq['type'] = 'number'
                if qq.get('number') is None:
                    qq['number'] = qq.pop('text')
                todo.append('%s 字符串查询形似专利号，已按 number 类型处理，请核对' % qq['query_id'])
        queries.append(qq)
    return queries


def cmd_auto(case_path, bundle_path):
    data = sp_pipeline.load_json(case_path)
    raw_records = _find_records(data)
    if not raw_records:
        raise sp_pipeline.BundleError([{
            'code': 'SP-AUTO-NO-RECORDS',
            'message': '未在 case.json 中识别到结构化记录数组；若材料是 PDF/OCR/论文，请先抽取文本并按 references/contract.md 手工整理 bundle.json'}])
    todo = [
        '逐条核对 source_id、source_locator 与原始材料（文件、页码、段落）一致',
        '核对号码类型（publication/grant/application/priority/pct_application）与原始著录项',
        '同族链接只保留材料中实际观察到的关系（共享号码/优先权、family_links、family_id_observed）',
        '法律状态观察须写明 raw_text、as_of、source_type、is_official_register 与定位；未实际查询官方登记时不要设为 true',
        'OCR 合并或边界不清的文本标 fields.ocr_boundary=true 与 ocr_note，引用前回看原件',
        '核对 queries 是否齐全、query_id 是否唯一、检索式字段是否正确',
        '本文件由 auto 启发式生成，仅为草稿；核对并删除 _todo 后再运行 run',
    ]
    base_dir = os.path.dirname(os.path.abspath(case_path))
    records = _auto_records(raw_records, todo, base_dir=base_dir)
    sources = _auto_sources(data, records, todo)
    queries = _auto_queries(_find_queries(data), todo)
    if not queries:
        todo.append('未识别到 queries 数组，请手工补全查询列表')
    contract = _find_contract(data)
    if contract is None:
        todo.append('未识别到 output_contract，请从原 case.json 原样复制')
    case_id = _find_key(data, 'case_id') or _find_key(data, 'input_id')
    if not case_id:
        todo.append('未识别到 case_id，请补齐')
    as_of = (_find_key(data, 'as_of') or _find_key(data, 'current_date')
             or _find_key(data, 'run_date') or _find_key(data, 'accessed'))
    if not as_of:
        todo.append('未识别到 as_of 日期，请补齐（用于法律状态观察过期判断）')
    def opt(key, default):
        if isinstance(data, dict) and data.get(key) not in (None, ''):
            return data.get(key)
        v = _find_key(data, key)
        return default if v in (None, '') else v

    bundle = {
        'bundle_version': 1,
        'case_id': case_id,
        'as_of': as_of,
        'stale_days': opt('stale_days', 180),
        'min_score': opt('min_score', 1.0),
        'synthetic': bool(opt('synthetic', False) or opt('synthetic_input', False)),
        'output_contract': contract,
        'sources': sources,
        'queries': queries,
        'records': records,
        '_auto_generated': True,
        '_todo': todo,
    }
    _write_json(bundle_path, bundle)
    print(sp_pipeline.dump_pretty({
        'ok': True, 'bundle': bundle_path, 'records': len(records), 'queries': len(queries),
        'sources': len(sources), 'todo_count': len(todo),
        'note': 'auto 仅生成草稿；必须按 _todo 逐项核对后再运行 run。'}), end='')
    return 0


def _fallback_result(bundle, exc):
    """Honest minimal result when the pipeline crashes unexpectedly."""
    case_id = None
    if isinstance(bundle, dict):
        raw = bundle.get('case_id')
        if isinstance(raw, str) and raw.strip():
            case_id = raw.strip()
        elif raw not in (None, ''):
            case_id = str(raw).strip()
    if not case_id:
        case_id = 'unspecified-case'
    as_of = bundle.get('as_of') if isinstance(bundle, dict) else None
    if not isinstance(as_of, str):
        as_of = None
    contract = bundle.get('output_contract') if isinstance(bundle, dict) else None
    result = {
        'pipeline': sp_pipeline.VERSION, 'case_id': case_id, 'status': 'partial',
        'run_status': {'state': 'partial', 'completed': [],
                       'not_completed': ['pipeline_run:运行中断，未完成检索与核验'],
                       'reasons': ['流水线内部错误，已写出诚实降级结果']},
        'query_results': [], 'candidates': [], 'evidence': [], 'sources': [],
        'families': {'scope': 'observed_links_only', 'exhaustive': False,
                     'note': '运行中断，未生成同族归并。', 'items': [], 'unresolved_links': [], 'edges': []},
        'legal_status': {}, 'restricted_items': [],
        'uncertainties': [{'code': 'SP-RUNTIME-ERROR', 'scope': 'bundle',
                           'message': '流水线内部错误（%s）；未生成任何检索结论，请修复后重跑。' % type(exc).__name__}],
        'limitations': [
            '本次运行因内部错误中断，结果仅记录失败事实，不含任何检索结论或补造数据。',
            '日期与范围字段仅回显输入；请检查命令错误信息并在修复后重跑。'],
        'summary': {'queries_total': 0, 'queries_matched': 0, 'queries_no_match': 0,
                    'queries_invalid': 0, 'queries_restricted_only': 0,
                    'queries_error': 0, 'sources_blocked': 0, 'hits_total': 0,
                    'unique_candidates': 0, 'records_total': 0, 'patents_total': 0,
                    'literature_total': 0, 'families_observed': 0, 'multi_member_families': 0,
                    'unresolved_family_links': 0, 'restricted_items': 0, 'uncertainties_total': 1,
                    'warnings_total': 0, 'issues_total': 1, 'sources_total': 0,
                    'license_levels': {}, 'official_legal_status_verified': False,
                    'legal_conflicts': 0, 'as_of': as_of, 'synthetic_input': False,
                    'review_items_total': 0},
        'change_log': [{'revision': 1, 'event': 'run_failed', 'pipeline': sp_pipeline.VERSION,
                        'as_of': as_of, 'note': '流水线异常中断，写出降级结果。'}],
        'as_of': as_of, 'synthetic_input': False,
        'output_contract': contract,
        'verification': {'verified': False, 'core_sha256': '', 'checks_passed': 0, 'checks_total': 0,
                         'checks': [], 'failures': [{'id': 'RUN-FAILED', 'ok': False,
                                                     'detail': '流水线内部错误（%s）' % type(exc).__name__}]},
    }
    if isinstance(contract, dict):
        for k in contract:
            result.setdefault(str(k), None)
    elif isinstance(contract, list):
        for k in contract:
            result.setdefault(str(k), None)
    return result


def cmd_run(bundle_path, outdir):
    bundle = sp_pipeline.load_json(bundle_path)
    os.makedirs(outdir, exist_ok=True)
    result_path = os.path.join(outdir, 'result.json')
    verify_path = os.path.join(outdir, 'verify.json')
    ledger_path = os.path.join(outdir, 'ledger.json')
    brief_path = os.path.join(outdir, 'brief.md')
    try:
        result = sp_verify.seal(bundle)
        verification = result['verification']
        verify_report = dict(verification)
        verify_report['ok'] = verification['verified']
        ledger = {
            'case_id': result['case_id'], 'pipeline': result['pipeline'],
            'as_of': result['as_of'], 'status': result['status'],
            'query_evidence': result['evidence'], 'families': result['families'],
            'legal_status': result['legal_status'], 'sources': result['sources'],
            'restricted_items': result['restricted_items'],
            'uncertainty_codes': sorted({u['code'] for u in result['uncertainties']}),
            'verification': verification,
        }
        _write_json(result_path, result)
        _write_json(verify_path, verify_report)
        _write_json(ledger_path, ledger)
        try:
            _write_text(brief_path, sp_pipeline.build_brief_text(result))
        except Exception:
            pass
    except Exception as exc:
        result = _fallback_result(bundle, exc)
        verification = result['verification']
        verify_report = dict(verification)
        verify_report['ok'] = False
        ledger = {'case_id': result['case_id'], 'pipeline': result['pipeline'],
                  'as_of': result['as_of'], 'status': result['status'],
                  'verification': verification, 'error_type': type(exc).__name__}
        _write_json(result_path, result)
        _write_json(verify_path, verify_report)
        _write_json(ledger_path, ledger)
        try:
            _write_text(brief_path, sp_pipeline.build_brief_text(result))
        except Exception:
            pass
        print(sp_pipeline.dump_pretty({
            'ok': False, 'result': result_path, 'case_id': result['case_id'],
            'status': 'partial', 'verified': False, 'checks_passed': 0, 'checks_total': 0,
            'core_sha256': '', 'summary': result['summary'], 'brief': brief_path,
            'error': '流水线内部错误（%s）；已写出降级 result.json，请修复后重跑。' % type(exc).__name__
        }), end='')
        return 1
    print(sp_pipeline.dump_pretty({
        'ok': bool(verification['verified']), 'result': result_path, 'case_id': result['case_id'],
        'status': result['status'], 'verified': verification['verified'],
        'checks_passed': verification['checks_passed'], 'checks_total': verification['checks_total'],
        'core_sha256': verification['core_sha256'], 'summary': result['summary'],
        'brief': brief_path}), end='')
    return 0 if verification['verified'] else 1


def cmd_verify(result_path, bundle_path):
    result = sp_pipeline.load_json(result_path)
    bundle = sp_pipeline.load_json(bundle_path)
    report = sp_verify.verify_result(result, bundle)
    report['ok'] = report['verified']
    print(sp_pipeline.dump_pretty(report), end='')
    return 0 if report['verified'] else 1


def cmd_brief(result_path, out_path=None):
    result = sp_pipeline.load_json(result_path)
    text = sp_pipeline.build_brief_text(result)
    if out_path:
        _write_text(out_path, text)
    print(text, end='')
    return 0


def cmd_pdf(path, out_path=None, page=None):
    res = sp_pdf.extract_pdf(path, page_number=page)
    text = sp_pdf.format_text(res.get('pages') or [])
    summary = {
        'ok': bool(res.get('ok')), 'pdf': path,
        'pages_total': res.get('pages_total'),
        'pages_extracted': res.get('pages_extracted'),
        'page_selected': res.get('page_selected'),
        'text_layer': res.get('text_layer'),
        'ocr_required': res.get('ocr_required'),
        'likely_scanned': res.get('likely_scanned'),
        'encrypted': res.get('encrypted'),
        'image_xobjects': res.get('image_xobjects'),
        'total_chars': res.get('total_chars'),
        'page_limit_applied': res.get('page_limit_applied'),
        'pages': [{'page': pg.get('page'), 'line_count': pg.get('line_count'),
                   'char_count': pg.get('char_count'), 'first_line': pg.get('first_line')}
                  for pg in (res.get('pages') or []) if isinstance(pg, dict)],
        'warnings': res.get('warnings') or [],
        'note': res.get('note') or '',
    }
    if res.get('error'):
        summary['error'] = res.get('error')
    if out_path:
        payload = (text + '\n') if text else ''
        _write_text(out_path, payload)
        summary['text_out'] = out_path
        summary['text_bytes'] = len(payload.encode('utf-8'))
    else:
        cap = 20000
        summary['text'] = text[:cap]
        if len(text) > cap:
            summary['text_truncated'] = True
    print(sp_pipeline.dump_pretty(summary), end='')
    return 0 if res.get('ok') else 1


def cmd_compare(bundle_path, outdir):
    bundle = sp_pipeline.load_json(bundle_path)
    report = sp_compare.compare_bundle(bundle)
    os.makedirs(outdir, exist_ok=True)
    json_path = os.path.join(outdir, 'comparison.json')
    md_path = os.path.join(outdir, 'comparison.md')
    sp_compare.write_comparison(report, json_path, md_path)
    print(sp_pipeline.dump_pretty({
        'ok': True, 'comparison_json': json_path, 'comparison_md': md_path,
        'case_id': report['case_id'], 'skill': report['skill'], 'naive': report['naive'],
        'conclusion': report['conclusion']}), end='')
    return 0


def cmd_normalize(args):
    out = []
    for raw in args:
        n = sp_numbers.normalize_number(raw)
        out.append({
            'raw': n['raw'], 'cleaned': n['cleaned'], 'jurisdiction': n['jurisdiction'],
            'digits': n['digits'], 'check_digit': n['check_digit'], 'kind_code': n['kind_code'],
            'number_type': n['number_type'], 'canonical': n['canonical'], 'base_key': n['base_key'],
            'diagnostics': [d['code'] for d in n['diagnostics']], 'needs_review': n['needs_review'],
        })
    print(sp_pipeline.dump_pretty({'ok': True, 'items': out}), end='')
    return 0


def cmd_demo(outdir):
    sample_path = os.path.join(SKILL_ROOT, 'assets', 'sample_case.json')
    bundle = sp_pipeline.load_json(sample_path)
    result = sp_verify.seal(bundle)
    os.makedirs(outdir, exist_ok=True)
    result_path = os.path.join(outdir, 'result.json')
    verify_path = os.path.join(outdir, 'verify.json')
    ledger_path = os.path.join(outdir, 'ledger.json')
    verification = result['verification']
    verify_report = dict(verification)
    verify_report['ok'] = verification['verified']
    ledger = {
        'case_id': result['case_id'], 'pipeline': result['pipeline'],
        'as_of': result['as_of'], 'status': result['status'],
        'query_evidence': result['evidence'], 'families': result['families'],
        'legal_status': result['legal_status'], 'sources': result['sources'],
        'restricted_items': result['restricted_items'],
        'uncertainty_codes': sorted({u['code'] for u in result['uncertainties']}),
        'verification': verification,
    }
    _write_json(result_path, result)
    _write_json(verify_path, verify_report)
    _write_json(ledger_path, ledger)
    brief_path = os.path.join(outdir, 'brief.md')
    _write_text(brief_path, sp_pipeline.build_brief_text(result))
    reverify = sp_verify.verify_result(result, bundle)
    report = sp_compare.compare_bundle(bundle, result)
    cmp_json = os.path.join(outdir, 'comparison.json')
    cmp_md = os.path.join(outdir, 'comparison.md')
    sp_compare.write_comparison(report, cmp_json, cmp_md)
    ok = bool(verification['verified'] and reverify['verified'])
    print(sp_pipeline.dump_pretty({
        'ok': ok, 'demo_dir': outdir, 'case_id': result['case_id'],
        'status': result['status'], 'verified': verification['verified'],
        'checks_passed': verification['checks_passed'], 'checks_total': verification['checks_total'],
        'core_sha256': verification['core_sha256'], 'reverify_ok': reverify['verified'],
        'summary': result['summary'], 'skill': report['skill'], 'naive': report['naive'],
        'conclusion': report['conclusion'],
        'files': ['result.json', 'ledger.json', 'verify.json', 'brief.md',
                  'comparison.json', 'comparison.md'],
        'note': '示例为虚构自造合成数据，不代表官方评分。'}), end='')
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ('-h', '--help', 'help'):
        print(USAGE, end='')
        return 0 if argv else 2
    cmd = argv[0]
    try:
        if cmd == 'inspect':
            if len(argv) != 2:
                raise ValueError('inspect 需要 1 个参数: <case.json>')
            return cmd_inspect(argv[1])
        if cmd == 'auto':
            if len(argv) != 3:
                raise ValueError('auto 需要 2 个参数: <case.json> <bundle.json>')
            return cmd_auto(argv[1], argv[2])
        if cmd == 'run':
            if len(argv) != 3:
                raise ValueError('run 需要 2 个参数: <bundle.json> <outdir>')
            return cmd_run(argv[1], argv[2])
        if cmd == 'verify':
            if len(argv) != 3:
                raise ValueError('verify 需要 2 个参数: <result.json> <bundle.json>')
            return cmd_verify(argv[1], argv[2])
        if cmd == 'brief':
            if len(argv) not in (2, 3):
                raise ValueError('brief 需要 1 或 2 个参数: <result.json> [<brief.md>]')
            return cmd_brief(argv[1], argv[2] if len(argv) == 3 else None)
        if cmd == 'pdf':
            args = list(argv[1:])
            page = None
            pos = []
            i = 0
            while i < len(args):
                a = args[i]
                if a == '--page':
                    if i + 1 >= len(args):
                        raise ValueError('pdf --page 需要一个页码参数')
                    try:
                        page = int(args[i + 1])
                    except ValueError:
                        raise ValueError('pdf --page 页码必须是整数: %r' % args[i + 1])
                    i += 2
                    continue
                if a.startswith('--page='):
                    try:
                        page = int(a.split('=', 1)[1])
                    except ValueError:
                        raise ValueError('pdf --page 页码必须是整数: %r' % a)
                    i += 1
                    continue
                if a.startswith('-'):
                    raise ValueError('pdf 未知选项: %s' % a)
                pos.append(a)
                i += 1
            if len(pos) not in (1, 2):
                raise ValueError('pdf 需要 1 或 2 个位置参数: <file.pdf> [<out.txt>] [--page N]')
            return cmd_pdf(pos[0], pos[1] if len(pos) == 2 else None, page=page)
        if cmd == 'normalize':
            if len(argv) < 2:
                raise ValueError('normalize 至少需要 1 个号码参数')
            return cmd_normalize(argv[1:])
        if cmd == 'compare':
            if len(argv) != 3:
                raise ValueError('compare 需要 2 个参数: <bundle.json> <outdir>')
            return cmd_compare(argv[1], argv[2])
        if cmd == 'demo':
            if len(argv) != 2:
                raise ValueError('demo 需要 1 个参数: <outdir>')
            return cmd_demo(argv[1])
        raise ValueError('未知命令: %s（用 --help 查看用法）' % cmd)
    except sp_pipeline.BundleError as e:
        print('错误[BundleError]: ' + str(e), file=sys.stderr)
        for issue in e.issues[:8]:
            if isinstance(issue, dict):
                print('  - %s: %s' % (issue.get('code'), issue.get('message')), file=sys.stderr)
        return 2
    except Exception as e:
        print('错误[%s]: %s' % (type(e).__name__, str(e)[:200]), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
