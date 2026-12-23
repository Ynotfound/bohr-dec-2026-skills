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
import sp_pipeline
import sp_verify

USAGE = """用法:
  patents.py inspect <case.json>
  patents.py auto <case.json> <bundle.json>
  patents.py run <bundle.json> <outdir>
  patents.py verify <result.json> <bundle.json>
  patents.py normalize <号码> [<号码> ...]
  patents.py compare <bundle.json> <outdir>
  patents.py demo <outdir>

说明:
  - 全部命令离线运行、确定性输出、不写 __pycache__（建议 python3 -B）。
  - run 写出 <outdir>/result.json、ledger.json、verify.json。
  - compare 写出 comparison.json 与 comparison.md，仅用于自造样例对照。
  - demo 用随附虚构样例跑通 run + verify + compare。
"""

RECORD_KEYS = ('record_id', 'kind', 'source_id', 'source_locator', 'numbers', 'fields',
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

    def ok_list(lst):
        return (isinstance(lst, list) and bool(lst) and all(isinstance(x, dict) for x in lst)
                and any(('record_id' in x) or ('title' in x) or ('numbers' in x) or ('abstract' in x) for x in lst))

    def walk(obj, depth):
        if not isinstance(obj, dict) or depth > 3:
            return None
        for key in preferred:
            if ok_list(obj.get(key)):
                return obj[key]
        for _k, v in obj.items():
            if isinstance(v, dict):
                found = walk(v, depth + 1)
                if found:
                    return found
            elif ok_list(v):
                keys_union = set()
                for x in v:
                    keys_union.update(x.keys())
                if 'record_id' in keys_union or ('title' in keys_union and ('numbers' in keys_union or 'abstract' in keys_union)):
                    return v
        return None

    return walk(data, 0) or []


def _find_sources(data):
    def ok_list(lst):
        return (isinstance(lst, list) and bool(lst) and all(isinstance(x, dict) for x in lst)
                and all(('source_id' in x or 'id' in x) for x in lst))

    def walk(obj, depth):
        if not isinstance(obj, dict) or depth > 3:
            return None
        for key in ('sources', 'data_sources', 'licenses', 'source_registry'):
            if ok_list(obj.get(key)):
                return obj[key]
        for _k, v in obj.items():
            if isinstance(v, dict):
                found = walk(v, depth + 1)
                if found:
                    return found
            elif ok_list(v):
                return v
        return None

    return walk(data, 0) or []


def _find_queries(data):
    def is_query(x):
        return isinstance(x, dict) and ('query_id' in x or ('type' in x and any(
            k in x for k in ('number', 'keywords', 'text', 'query', 'family_id'))))

    def walk(obj, depth):
        if not isinstance(obj, dict) or depth > 3:
            return None
        for key in ('queries', 'search_queries', 'requests'):
            lst = obj.get(key)
            if isinstance(lst, list) and lst and all(isinstance(x, dict) for x in lst):
                return lst
        for _k, v in obj.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v) and all(is_query(x) for x in v):
                return v
            if isinstance(v, dict):
                found = walk(v, depth + 1)
                if found:
                    return found
        return None

    return walk(data, 0) or []


def summarize_case(data):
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
        'note': '仅检查结构化输入骨架；不读取被引用文件内容，不推断缺失字段。',
    }


def cmd_inspect(path):
    data = sp_pipeline.load_json(path)
    print(sp_pipeline.dump_pretty(summarize_case(data)), end='')
    return 0


def _auto_sources(data, records, todo):
    raw = _find_sources(data)
    sources = []
    covered = set()
    for i, s in enumerate(raw):
        sid = str(s.get('source_id') or s.get('id') or 's%d' % (i + 1)).strip()
        lic = s.get('license_level') or s.get('license')
        if isinstance(lic, str):
            lic = lic.strip().lower()
            if lic not in ('green', 'yellow', 'red'):
                lic = None
        else:
            lic = None
        entry = {'source_id': sid, 'name': str(s.get('name') or s.get('title') or sid),
                 'version': str(s.get('version') or 'unknown'),
                 'query_date': s.get('query_date') or s.get('accessed') or s.get('date'),
                 'license_level': lic,
                 'license': str(s.get('license_text') or ''),
                 'notes': str(s.get('notes') or 'auto 抽取，来源元数据待人工核对')}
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


def _auto_records(raw_records, todo):
    out = []
    for i, rec in enumerate(raw_records):
        if not isinstance(rec, dict):
            continue
        item = {}
        for k in RECORD_KEYS:
            if k in rec and rec[k] is not None:
                item[k] = rec[k]
        rid = item.get('record_id')
        if not isinstance(rid, str) or not rid.strip():
            item['record_id'] = 'R%02d' % (i + 1)
            todo.append('records[%d] 缺少 record_id，已占位为 %s，请核对' % (i, item['record_id']))
        else:
            item['record_id'] = rid.strip()
        fields = item.get('fields')
        if not isinstance(fields, dict):
            fields = {}
            for fk in ('title', 'abstract', 'claims_text', 'text', 'description', 'keywords',
                       'applicants', 'inventors', 'ipc_cpc', 'priority_date', 'filing_date',
                       'publication_date', 'grant_date', 'citations', 'year', 'venue',
                       'authors', 'language', 'ocr_boundary', 'ocr_note'):
                if fk in rec and rec[fk] is not None:
                    fields[fk] = rec[fk]
            item['fields'] = fields
        if item.get('kind') not in ('patent', 'literature'):
            item['kind'] = 'patent' if ('numbers' in item or fields.get('numbers')) else 'literature'
            todo.append('%s 未声明 kind，已推断为 %s，请核对' % (item['record_id'], item['kind']))
        if not item.get('source_locator') and not fields.get('source_locator'):
            todo.append('%s 缺少 source_locator，请填写原始文件与页码/段落定位' % item['record_id'])
        if not item.get('source_id') and not fields.get('source_id'):
            item['source_id'] = 'unregistered'
            todo.append('%s 缺少 source_id，请登记来源' % item['record_id'])
        if item['kind'] == 'patent' and not (item.get('numbers') or fields.get('numbers')):
            todo.append('%s 为专利但缺少 numbers，请补公开号/申请号/优先权号或改 kind' % item['record_id'])
        for ob in item.get('legal_status_observations') or []:
            if isinstance(ob, dict) and ob.get('is_official_register') and str(ob.get('source_type') or '') != 'official_register':
                todo.append('%s 有观察标 is_official_register=true 但 source_type 非 official_register，run 时会按非官方处理' % item['record_id'])
        out.append(item)
    return out


def _auto_queries(raw_queries, todo):
    queries = []
    for i, q in enumerate(raw_queries):
        if not isinstance(q, dict):
            continue
        qq = {k: q[k] for k in QUERY_KEYS if k in q and q[k] is not None}
        if 'eval' in q:
            qq['eval'] = q['eval']
        if not qq.get('query_id'):
            qq['query_id'] = 'Q%d' % (i + 1)
            todo.append('queries[%d] 缺少 query_id，已占位为 %s' % (i, qq['query_id']))
        qq['query_id'] = str(qq['query_id'])
        if not qq.get('type'):
            if qq.get('number') is not None:
                qq['type'] = 'number'
            elif qq.get('family_id'):
                qq['type'] = 'family'
            else:
                qq['type'] = 'topic'
            todo.append('%s 未声明 type，已推断为 %s' % (qq['query_id'], qq['type']))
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
    records = _auto_records(raw_records, todo)
    sources = _auto_sources(data, records, todo)
    queries = _auto_queries(_find_queries(data), todo)
    if not queries:
        todo.append('未识别到 queries 数组，请手工补全查询列表')
    contract = _find_contract(data)
    if contract is None:
        todo.append('未识别到 output_contract，请从原 case.json 原样复制')
    case_id = _find_key(data, 'case_id')
    if not case_id:
        todo.append('未识别到 case_id，请补齐')
    as_of = _find_key(data, 'as_of') or _find_key(data, 'current_date') or _find_key(data, 'run_date')
    if not as_of:
        todo.append('未识别到 as_of 日期，请补齐（用于法律状态观察过期判断）')
    bundle = {
        'bundle_version': 1,
        'case_id': case_id,
        'as_of': as_of,
        'stale_days': data.get('stale_days', 180) if isinstance(data, dict) else 180,
        'min_score': data.get('min_score', 1.0) if isinstance(data, dict) else 1.0,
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


def cmd_run(bundle_path, outdir):
    bundle = sp_pipeline.load_json(bundle_path)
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
    print(sp_pipeline.dump_pretty({
        'ok': bool(verification['verified']), 'result': result_path, 'case_id': result['case_id'],
        'status': result['status'], 'verified': verification['verified'],
        'checks_passed': verification['checks_passed'], 'checks_total': verification['checks_total'],
        'core_sha256': verification['core_sha256'], 'summary': result['summary']}), end='')
    return 0 if verification['verified'] else 1


def cmd_verify(result_path, bundle_path):
    result = sp_pipeline.load_json(result_path)
    bundle = sp_pipeline.load_json(bundle_path)
    report = sp_verify.verify_result(result, bundle)
    report['ok'] = report['verified']
    print(sp_pipeline.dump_pretty(report), end='')
    return 0 if report['verified'] else 1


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
        'files': ['result.json', 'ledger.json', 'verify.json', 'comparison.json', 'comparison.md'],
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
    except (OSError, ValueError, KeyError) as e:
        print('错误[%s]: %s' % (type(e).__name__, e), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
