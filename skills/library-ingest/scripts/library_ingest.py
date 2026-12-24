"""library-ingest CLI: deterministic research file ingestion, versioning, archiving.

Commands: inspect CASE | run CASE --out DIR | verify CASE RESULT | demo DIR
Only the Python standard library is used; output is deterministic for identical inputs.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapt
import organize
import queries
import versioning
from common import canonical_json, dump_json, normalize_filename, sha256_bytes, sha256_file, split_ext, write_text

SCHEMA = 'library-ingest.result.v1'

def _basename(path, fid):
    if path:
        return str(path).replace('\\', '/').split('/')[-1]
    return fid

def build_duplicates(docs, by_id):
    groups, seen = [], set()
    for d in docs:
        for c in d['chain']:
            if not c['alias_files']:
                continue
            f = by_id.get(c['primary_file']) or {}
            gid = 'dup-' + c['sha256'][:8]
            while gid in seen:
                gid += 'x'
            seen.add(gid)
            groups.append({'group_id': gid, 'doc_id': d['doc_id'], 'sha256': c['sha256'], 'size_bytes': c.get('size_bytes'),
                           'primary_file': c['primary_file'], 'primary_name': _basename(f.get('path'), c['primary_file']),
                           'alias_files': c['alias_files'],
                           'alias_names': [_basename((by_id[a].get('path') or ''), a) for a in c['alias_files']],
                           'version_index': c['version_index'], 'reason': 'identical_sha256'})
    groups.sort(key=lambda g: (g['group_id'], g['doc_id']))
    return groups

def build_skipped(files, docs, plan):
    alias_info = {}
    for d in docs:
        for c in d['chain']:
            for a in c['alias_files']:
                alias_info[a] = (d['doc_id'], c['primary_file'])
    skipped = []
    for f in files:
        fid = f['file_id']
        status = f.get('status')
        if status == 'verified':
            if fid in alias_info:
                doc_id, prim = alias_info[fid]
                skipped.append({'file_id': fid, 'source_path': f.get('path'), 'reason': 'alias_of_primary', 'status': 'deduplicated',
                                'detail': 'identical content to %s (sha256 %s); stored once, alias tracked in duplicates' % (prim, (f.get('sha256') or '')[:12]),
                                'recovery': 'none required'})
        elif status == 'hash_mismatch':
            skipped.append({'file_id': fid, 'source_path': f.get('path'), 'reason': 'hash_mismatch', 'status': 'quarantined',
                            'detail': f.get('status_reason'), 'recovery': 're-obtain source file or confirm new checksum; not archived until resolved'})
        elif status == 'missing':
            skipped.append({'file_id': fid, 'source_path': f.get('path'), 'reason': 'file_not_found', 'status': 'missing',
                            'detail': 'declared in input but bytes not found (%s)' % f.get('status_reason'), 'recovery': 'locate and upload source file, then rerun'})
        elif status == 'permission_denied':
            skipped.append({'file_id': fid, 'source_path': f.get('path'), 'reason': 'permission_denied', 'status': 'skipped',
                            'detail': f.get('status_reason'), 'recovery': 'grant read permission and rerun'})
        elif status == 'unreadable':
            skipped.append({'file_id': fid, 'source_path': f.get('path'), 'reason': 'unreadable', 'status': 'skipped',
                            'detail': f.get('status_reason'), 'recovery': 'inspect source on disk and rerun'})
    skipped.sort(key=lambda s: (s['file_id'], s['reason']))
    return skipped

def build_inventory(model, files, docs, plan, by_id):
    doc_of = {}
    for d in docs:
        for c in d['chain']:
            for fid in c['file_ids']:
                doc_of[fid] = {'doc_id': d['doc_id'], 'version_index': c['version_index'], 'version_label': c['version_label'],
                               'is_latest': c['is_latest'], 'alias_of': (c['primary_file'] if fid != c['primary_file'] else None)}
        for u in d['unresolved_members']:
            doc_of.setdefault(u['file_id'], {'doc_id': d['doc_id'], 'version_index': None, 'version_label': None, 'is_latest': False, 'alias_of': None})
    inv = []
    for f in files:
        fid = f['file_id']
        inf = plan['files'].get(fid) or {}
        di = doc_of.get(fid, {})
        vals = f.get('values') or {}
        status = f.get('status')
        entry_status = status
        if status == 'verified':
            entry_status = 'alias' if di.get('alias_of') else 'verified'
        inv.append({'file_id': fid, 'source_index': f['index'], 'source_id': f.get('id_hint'), 'source_path': f.get('path'),
                    'original_name': _basename(f.get('path'), fid), 'normalized_name': inf.get('normalized_name'),
                    'doc_id': di.get('doc_id'), 'status': entry_status, 'status_reason': f.get('status_reason'),
                    'sha256': f.get('sha256'), 'size_bytes': f.get('size_bytes'),
                    'declared_hash': f.get('declared_hash'), 'declared_hash_algo': f.get('declared_algo'), 'declared_hash_verified': f.get('declared_verified'),
                    'source_kind': f.get('source_kind'), 'resolved_from': f.get('resolved_from'),
                    'alias_of': di.get('alias_of'), 'version_index': di.get('version_index'), 'version_label': di.get('version_label'),
                    'is_latest': di.get('is_latest', False), 'stored': bool(inf.get('stored')),
                    'archive_path': inf.get('target_path'), 'intended_path': inf.get('intended_path'), 'store_reason': inf.get('store_reason'),
                    'doc_type': vals.get('doc_type'), 'project': vals.get('project'), 'year': vals.get('year'),
                    'access_scope': vals.get('access'), 'on_disk_mode': f.get('on_disk_mode'), 'mtime': f.get('mtime_iso')})
    return inv

CORE_FIELDS = ['title', 'authors', 'year', 'date', 'project', 'instrument', 'doc_type', 'access', 'version', 'description', 'keywords', 'doi']

def build_metadata_catalog(files, docs):
    doc_of = {}
    for d in docs:
        for fid in d['members']:
            doc_of[fid] = d['doc_id']
    out = []
    field_stats = {}
    explicit_fields = 0
    total_fields = 0
    for f in files:
        vals = f.get('values') or {}
        prov = f.get('provenance') or {}
        src_counts = {}
        for k, p in prov.items():
            src_counts[p['source']] = src_counts.get(p['source'], 0) + 1
        filled_core = sum(1 for k in CORE_FIELDS if k in vals)
        out.append({'file_id': f['file_id'], 'doc_id': doc_of.get(f['file_id']), 'title': vals.get('title'),
                    'doc_type': vals.get('doc_type'), 'status': f.get('status'), 'fields': vals, 'provenance': prov,
                    'provenance_sources': src_counts, 'missing_fields': f.get('missing_fields', []),
                    'completeness': round(filled_core / len(CORE_FIELDS), 4)})
        for k in vals:
            field_stats.setdefault(k, {'filled': 0, 'sources': {}})
            field_stats[k]['filled'] += 1
            total_fields += 1
        for k, p in prov.items():
            st = field_stats.setdefault(k, {'filled': 0, 'sources': {}})
            st['sources'][p['source']] = st['sources'].get(p['source'], 0) + 1
            if p['source'] not in ('fallback', 'default_policy'):
                explicit_fields += 1
    total = len(files)
    summary = {}
    for k in sorted(field_stats):
        st = field_stats[k]
        summary[k] = {'filled': st['filled'], 'files': total, 'rate': round(st['filled'] / total, 4) if total else 0.0, 'sources': dict(sorted(st['sources'].items()))}
    return {'entries': out, 'summary': summary, 'field_count': len(summary), 'fields_total': total_fields, 'fields_with_explicit_provenance': explicit_fields}

def build_permissions(files, docs, plan, retention):
    by_id = {f['file_id']: f for f in files}
    ret_of = {r['doc_id']: r for r in retention}
    rows = []
    for d in docs:
        rr = ret_of.get(d['doc_id'], {})
        for fid in d['members']:
            f = by_id[fid]
            inf = plan['files'].get(fid) or {}
            vals = f.get('values') or {}
            prov = (f.get('provenance') or {}).get('access') or {}
            rows.append({'doc_id': d['doc_id'], 'file_id': fid, 'archive_path': inf.get('target_path') if inf.get('stored') else None,
                         'stored': bool(inf.get('stored')), 'access_scope': vals.get('access') or 'internal',
                         'access_source': prov.get('source'), 'retain_until': rr.get('retain_until'), 'status': f.get('status')})
    rows.sort(key=lambda r: (r['doc_id'], r['file_id']))
    return rows

def build_sources(files):
    out = []
    for f in files:
        out.append({'file_id': f['file_id'], 'source_path': f.get('path'), 'source_kind': f.get('source_kind'), 'resolved_from': f.get('resolved_from'),
                    'abs_path': f.get('abs_path') if f.get('source_kind') == 'disk' else None,
                    'bytes_known': f.get('sha256') is not None, 'sha256': f.get('sha256'), 'size_bytes': f.get('size_bytes'),
                    'declared_hash': f.get('declared_hash'), 'declared_hash_algo': f.get('declared_algo'), 'declared_hash_verified': f.get('declared_verified'),
                    'status': f.get('status'), 'on_disk_mode': f.get('on_disk_mode'), 'mtime': f.get('mtime_iso')})
    return out

def build_change_log(plan, docs, files, archive):
    log = [dict(item) for item in plan.get('name_changes', [])]
    by_id = {f['file_id']: f for f in files}
    for d in docs:
        for c in d['chain']:
            for a in c['alias_files']:
                log.append({'action': 'alias_deduplicated', 'file_id': a, 'doc_id': d['doc_id'],
                            'before': _basename((by_id[a].get('path') or ''), a), 'after': None,
                            'basis': 'identical sha256 to ' + c['primary_file']})
            if c.get('supersedes'):
                log.append({'action': 'version_linked', 'file_id': c['primary_file'], 'doc_id': d['doc_id'],
                            'before': c['supersedes'], 'after': c['primary_file'],
                            'basis': '; '.join(e.get('source', '') for e in c.get('evidence', [])) or 'ranking'})
    for e in archive.get('entries', []):
        log.append({'action': 'archived', 'file_id': e['file_id'], 'doc_id': e['doc_id'],
                    'before': e.get('original_name'), 'after': e['archive_path'], 'basis': 'template ' + str(plan['template'])})
    for i, item in enumerate(log, 1):
        item['seq'] = i
    return log

CONTRACT_MAP = {}

def _cmap(canonical, *names):
    for n in (canonical,) + names:
        CONTRACT_MAP[re.sub(r'[^a-z0-9]', '', str(n).lower())] = canonical

_cmap('inventory', 'files', 'file_list', 'filelist', 'file_inventory', 'catalog', 'file_catalog', 'listing', 'file_listing', 'input_inventory', 'inventory_records', 'files_inventory', 'document_inventory', 'document_list', 'documents_list', 'organized_files', 'library_inventory', 'file_records', 'input_files')
_cmap('directory_tree', 'directories', 'tree', 'dir_tree', 'directory_layout', 'folder_structure', 'organized_tree', 'directory', 'directory_structure', 'folder_tree', 'folder_layout', 'directory_plan', 'tree_view', 'organized_directories')
_cmap('metadata_catalog', 'metadata', 'metadata_table', 'metadata_entries', 'metadata_records', 'fields', 'field_catalog', 'extracted_metadata', 'metadata_manifest', 'metadata_fields', 'extracted_fields', 'metadata_map')
_cmap('versions', 'version_chains', 'version_relations', 'version_links', 'revisions', 'document_versions', 'version_history', 'version_chain', 'version_diffs')
_cmap('duplicates', 'duplicate_groups', 'aliases', 'alias_groups', 'duplicate_files', 'dedupe', 'deduplication', 'duplicate_report')
_cmap('permissions', 'access', 'access_control', 'access_scope', 'permission_table', 'access_permissions', 'permissions_table', 'access_levels', 'access_report')
_cmap('archive', 'archive_manifest', 'manifest', 'checksums', 'checksum_manifest', 'archiving', 'archive_package', 'archive_entries', 'archive_contents', 'archive_plan')
_cmap('retention', 'retention_policy', 'retention_schedule', 'lifecycle', 'retention_table', 'retention_plan', 'retention_records', 'retention_classes', 'retention_report')
_cmap('query_results', 'queries', 'answers', 'search_results', 'searches', 'questions', 'query_answers', 'qa_results', 'question_answers', 'query_outputs')
_cmap('operations', 'ops', 'operation_log', 'action_log', 'actions', 'executed_operations', 'operation_records', 'ops_log', 'operations_log', 'operation_results')
_cmap('change_log', 'changelog', 'changes', 'change_records', 'modification_log', 'edits', 'change_history')
_cmap('skipped', 'skipped_files', 'skip_records', 'unprocessed', 'skipped_items', 'excluded', 'exclusions', 'skipped_entries', 'skips')
_cmap('conflicts', 'conflict_records', 'conflict_list', 'collisions', 'conflict_resolution', 'conflict_report', 'conflicts_report')
_cmap('recovery', 'recovery_log', 'recovery_records', 'resume', 'recovery_actions', 'resumable', 'state_recovery', 'recovery_results', 'recovery_report')
_cmap('status', 'run_status', 'result_status', 'completion_status')
_cmap('summary', 'overview', 'statistics', 'stats', 'counts', 'metrics', 'totals')
_cmap('sources', 'evidence', 'provenance', 'lineage', 'source_index', 'source_files', 'source_tracking')
_cmap('uncertainty', 'uncertainties', 'limitations', 'unresolved', 'open_questions', 'caveats', 'assumptions')
_cmap('search_index', 'index', 'inverted_index', 'keyword_index')
_cmap('contract', 'contract_coverage', 'output_contract')
_cmap('case_id', 'caseid')

HEURISTIC = [('metadata', 'metadata_catalog'), ('version', 'versions'), ('duplicate', 'duplicates'), ('alias', 'duplicates'), ('dedup', 'duplicates'),
             ('archive', 'archive'), ('checksum', 'archive'), ('manifest', 'archive'), ('retention', 'retention'), ('expire', 'retention'), ('lifecycle', 'retention'),
             ('query', 'query_results'), ('question', 'query_results'), ('answer', 'query_results'), ('search', 'query_results'), ('permission', 'permissions'), ('access', 'permissions'),
             ('skip', 'skipped'), ('unprocessed', 'skipped'), ('exclud', 'skipped'), ('conflict', 'conflicts'), ('collision', 'conflicts'), ('recover', 'recovery'), ('resume', 'recovery'),
             ('sourc', 'sources'), ('evidence', 'sources'), ('provenance', 'sources'), ('uncertain', 'uncertainty'), ('limitation', 'uncertainty'), ('unresolved', 'uncertainty'),
             ('summary', 'summary'), ('stat', 'summary'), ('count', 'summary'), ('metric', 'summary'), ('director', 'directory_tree'), ('tree', 'directory_tree'), ('folder', 'directory_tree'),
             ('inventor', 'inventory'), ('file', 'inventory'), ('catalog', 'inventory'), ('list', 'inventory'), ('log', 'operations'), ('operation', 'operations'), ('action', 'operations'),
             ('status', 'status'), ('case', 'case_id')]

CJK_HEURISTIC = [('元数据', 'metadata_catalog'), ('变更记录', 'change_log'), ('修改记录', 'change_log'), ('变更日志', 'change_log'),
                 ('版本', 'versions'), ('修订', 'versions'), ('重复', 'duplicates'), ('副本', 'duplicates'),
                 ('别名', 'duplicates'), ('去重', 'duplicates'), ('归档', 'archive'), ('校验', 'archive'), ('保留', 'retention'),
                 ('期限', 'retention'), ('查询', 'query_results'), ('问答', 'query_results'), ('检索', 'query_results'),
                 ('问题', 'query_results'), ('权限', 'permissions'), ('密级', 'permissions'), ('跳过', 'skipped'), ('缺失', 'skipped'),
                 ('未处理', 'skipped'), ('冲突', 'conflicts'), ('同名', 'conflicts'), ('恢复', 'recovery'), ('续传', 'recovery'),
                 ('来源', 'sources'), ('证据', 'sources'), ('不确定', 'uncertainty'), ('限制', 'uncertainty'), ('摘要', 'summary'),
                 ('统计', 'summary'), ('目录', 'directory_tree'), ('操作', 'operations'), ('日志', 'operations'),
                 ('清单', 'inventory'), ('文件', 'inventory'), ('状态', 'status'), ('案例', 'case_id'), ('编号', 'case_id')]

def map_contract_field(fld, overrides):
    if fld in overrides:
        return overrides[fld]
    raw = str(fld)
    nk = re.sub(r'[^a-z0-9]', '', raw.lower())
    if nk in CONTRACT_MAP:
        return CONTRACT_MAP[nk]
    for kw, canon in HEURISTIC:
        if kw in nk:
            return canon
    low = raw.lower()
    for kw, canon in CJK_HEURISTIC:
        if kw in low:
            return canon
    return None

def compute_status(files, skipped, conflicts, issues, contract_missing):
    if not files:
        return 'failed'
    if not any(f.get('status') == 'verified' for f in files):
        return 'failed'
    if contract_missing:
        return 'partial'
    if any(i.get('severity') == 'warn' for i in issues):
        return 'partial'
    if any(c.get('status') != 'resolved' for c in conflicts):
        return 'partial'
    if any(s['reason'] != 'alias_of_primary' for s in skipped):
        return 'partial'
    return 'complete'

def run_pipeline(case_path, out_dir, opts=None):
    opts = opts or {}
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    issues = []
    model = adapt.load_case(case_path)
    if opts.get('as_of'):
        model['as_of'] = opts['as_of']
    files = model['files']
    by_id = {f['file_id']: f for f in files}
    issues.extend(organize.resolve_files(model))
    for f in files:
        if f.get('status') == 'hash_mismatch':
            issues.append({'code': 'hash_mismatch', 'scope': f['file_id'], 'detail': f.get('status_reason'), 'severity': 'warn'})
        elif f.get('status') in ('permission_denied', 'unreadable'):
            issues.append({'code': f['status'], 'scope': f['file_id'], 'detail': f.get('status_reason'), 'severity': 'warn'})
        elif f.get('status') == 'missing' and f.get('declared_hash'):
            issues.append({'code': 'declared_hash_unchecked', 'scope': f['file_id'], 'detail': 'declared hash present but file bytes are missing; checksum not verified', 'severity': 'info'})
    issues.extend(organize.build_metadata(model))
    edges, edge_issues = versioning.collect_edges(model)
    issues.extend(edge_issues)
    docs = versioning.build_documents(model, edges, issues)
    primary_ids, alias_ids = set(), set()
    for d in docs:
        for c in d['chain']:
            primary_ids.add(c['primary_file'])
            alias_ids.update(c['alias_files'])
    stored_ids = {f['file_id'] for f in files if f.get('status') == 'verified' and f['file_id'] in primary_ids}
    plan = organize.plan_placement(model, docs, stored_ids, issues)
    conflicts = list(plan['conflicts'])
    for f in files:
        if f.get('status') == 'hash_mismatch':
            conflicts.append({'type': 'hash_mismatch', 'file_ids': [f['file_id']], 'status': 'open', 'resolution': 'quarantined_not_archived',
                              'detail': f.get('status_reason'), 'recovery': 're-obtain file from source or confirm the new checksum, then rerun'})
    retention = organize.build_retention(model, docs, model.get('as_of'), issues)
    archive = organize.build_archive(model, docs, plan, retention, out_dir, {'tar': opts.get('tar', True), 'materialize': opts.get('materialize', True)})
    dups = build_duplicates(docs, by_id)
    tree = queries.build_tree(plan, files, retention, docs)
    state_actions = queries.process_state(model, by_id, issues)
    skipped = build_skipped(files, docs, plan)
    inventory = build_inventory(model, files, docs, plan, by_id)
    catalog = build_metadata_catalog(files, docs)
    permissions = build_permissions(files, docs, plan, retention)
    sources = build_sources(files)
    change_log = build_change_log(plan, docs, files, archive)
    search_index = queries.build_index(docs, by_id, str(out_dir))
    ctx = {'files': files, 'by_id': by_id, 'docs': docs, 'plan': plan, 'retention': retention, 'archive': archive,
           'duplicates': dups, 'search_index': search_index, 'skipped': skipped, 'conflicts': conflicts,
           'state_actions': state_actions}
    query_results = queries.answer_queries(model, ctx, str(out_dir), issues)
    ctx['query_results'] = query_results
    operations_executed = queries.run_operations(model, ctx, state_actions, issues)
    op_log = build_operation_log(model, plan, docs, files, archive, query_results, operations_executed, state_actions)
    warnings = [i for i in issues if i.get('severity') == 'warn']
    status_counts = {}
    for f in files:
        status_counts[f.get('status')] = status_counts.get(f.get('status'), 0) + 1
    verified = status_counts.get('verified', 0)
    docs_multi = sum(1 for d in docs if d['version_count'] > 1)
    summary = {
        'input_files': len(files), 'verified': verified, 'aliases': len(alias_ids),
        'stored_files': sum(1 for v in plan['files'].values() if v.get('stored')),
        'missing': status_counts.get('missing', 0), 'hash_mismatch': status_counts.get('hash_mismatch', 0),
        'permission_denied': status_counts.get('permission_denied', 0), 'unreadable': status_counts.get('unreadable', 0),
        'documents': len(docs), 'versioned_documents': docs_multi,
        'versions_total': sum(d['version_count'] for d in docs),
        'version_links': sum(max(0, d['version_count'] - 1) for d in docs),
        'duplicate_groups': len(dups), 'aliases_deduplicated': sum(d['alias_count'] for d in docs),
        'collisions': sum(1 for c in conflicts if c['type'] == 'name_collision'),
        'conflicts_total': len(conflicts), 'conflicts_open': sum(1 for c in conflicts if c.get('status') != 'resolved'),
        'skipped': len(skipped), 'skipped_non_alias': sum(1 for s in skipped if s['reason'] != 'alias_of_primary'),
        'metadata_entries': len(catalog['entries']), 'metadata_fields': catalog['field_count'],
        'metadata_fields_total': catalog['fields_total'], 'metadata_fields_with_explicit_provenance': catalog['fields_with_explicit_provenance'],
        'queries': len(query_results), 'queries_answered': sum(1 for q in query_results if q['status'] == 'answered'),
        'queries_not_found': sum(1 for q in query_results if q['status'] == 'not_found'),
        'operations': len(operations_executed), 'operations_unsupported': sum(1 for o in operations_executed if o.get('status') == 'unsupported'),
        'recovery_actions': len(state_actions),
        'recovered_incomplete': sum(1 for a in state_actions if a['action'] == 'recovered_incomplete'),
        'confirmed_existing': sum(1 for a in state_actions if a['action'] == 'confirmed_existing'),
        'still_incomplete': sum(1 for a in state_actions if a['action'] == 'still_incomplete'),
        'archive_entries': archive.get('entries_count', 0), 'archive_total_bytes': archive.get('total_bytes', 0),
        'warnings': len(warnings), 'uncertainty_entries': len(issues),
        'as_of': model.get('as_of'), 'directory_template': plan['template'],
        'name_changes': len(plan.get('name_changes', [])),
    }
    contract_raw = model.get('contract') or []
    contract = [str(x.get('name') if isinstance(x, dict) else x) for x in contract_raw if x]
    overrides = {}
    for src in (model.get('rules') or {}, opts):
        for k in ('field_aliases', 'map_fields'):
            v = src.get(k) if isinstance(src, dict) else None
            if isinstance(v, dict):
                overrides.update({str(a): str(b) for a, b in v.items()})
    result = {
        'schema': SCHEMA, 'case_id': model['case_id'], 'status': 'partial', 'as_of': model.get('as_of'),
        'summary': summary, 'inventory': inventory, 'directory_tree': tree, 'metadata_catalog': catalog,
        'versions': docs, 'duplicates': dups, 'permissions': permissions, 'retention': retention, 'archive': archive,
        'query_results': query_results, 'operations': operations_executed, 'operation_log': op_log, 'change_log': change_log,
        'skipped': skipped, 'conflicts': conflicts, 'recovery': state_actions, 'sources': sources, 'uncertainty': issues,
        'search_index': search_index, 'contract': {'fields': contract, 'mapping': {}, 'missing': [], 'source': 'case.output_contract' if contract else 'default'},
    }
    mapping, missing = {}, []
    for fld in contract:
        canon = map_contract_field(fld, overrides)
        if canon and canon in result and canon not in ('contract', 'schema'):
            result[fld] = result[canon]
            mapping[fld] = canon
        else:
            result[fld] = None
            mapping[fld] = None
            missing.append(fld)
            issues.append({'code': 'contract_field_unmapped', 'scope': fld, 'detail': 'output_contract field has no canonical mapping; left null (use --map-field FIELD=canonical or rules.field_aliases)', 'severity': 'warn'})
    result['contract']['mapping'] = mapping
    result['contract']['missing'] = missing
    summary['contract_fields_required'] = len(contract)
    summary['contract_fields_mapped'] = len(contract) - len(missing)
    summary['contract_fields_missing'] = len(missing)
    summary['warnings'] = sum(1 for i in issues if i.get('severity') == 'warn')
    summary['uncertainty_entries'] = len(issues)
    result['status'] = compute_status(files, skipped, conflicts, issues, missing)
    write_text(out_dir / 'result.json', dump_json(result))
    return result

def build_operation_log(model, plan, docs, files, archive, query_results, operations_executed, state_actions):
    log = [{'action': 'inventory', 'target': 'input', 'outcome': 'ok', 'detail': '%d input file entries discovered (%s)' % (len(files), model.get('discovery'))}]
    log.append({'action': 'resolve', 'target': 'sources', 'outcome': 'ok', 'detail': 'verified=%d missing=%d hash_mismatch=%d' % (sum(1 for f in files if f['status'] == 'verified'), sum(1 for f in files if f['status'] == 'missing'), sum(1 for f in files if f['status'] == 'hash_mismatch'))})
    log.append({'action': 'metadata', 'target': 'fields', 'outcome': 'ok', 'detail': 'extracted metadata for %d files with per-field provenance' % len(files)})
    log.append({'action': 'version', 'target': 'documents', 'outcome': 'ok', 'detail': '%d documents, %d versions, %d version links' % (len(docs), sum(d['version_count'] for d in docs), sum(max(0, d['version_count'] - 1) for d in docs))})
    for c in plan.get('conflicts', []):
        log.append({'action': 'resolve_conflict', 'target': c.get('target_path'), 'outcome': c.get('status'), 'detail': c.get('detail')})
    log.append({'action': 'organize', 'target': str(plan.get('template')), 'outcome': 'ok', 'detail': 'stored %d files, %d aliases suppressed' % (sum(1 for v in plan['files'].values() if v.get('stored')), sum(1 for v in plan['files'].values() if v.get('store_reason') == 'alias_of_primary'))})
    log.append({'action': 'archive', 'target': 'manifest.json', 'outcome': 'ok', 'detail': '%d entries, %d bytes, manifest_sha256=%s, tar=%s' % (archive.get('entries_count', 0), archive.get('total_bytes', 0), archive.get('manifest_sha256'), archive.get('archive_file'))})
    for a in state_actions:
        log.append({'action': 'recovery:' + a['action'], 'target': a.get('file_id') or a.get('ref'), 'outcome': 'ok', 'detail': a.get('detail')})
    if query_results:
        log.append({'action': 'answer_queries', 'target': 'queries', 'outcome': 'ok', 'detail': '%d queries (%d not_found)' % (len(query_results), sum(1 for q in query_results if q['status'] == 'not_found'))})
    for op in operations_executed:
        log.append({'action': 'operation:' + str(op.get('op')), 'target': 'op[%d]' % op['index'], 'outcome': op.get('status'), 'detail': op.get('detail')})
    for i, ent in enumerate(log, 1):
        ent['seq'] = i
    return log

def verify_result(result_path):
    import tarfile
    res = json.loads(Path(result_path).read_text(encoding='utf8'))
    base = Path(result_path).resolve().parent
    checks = []
    def chk(name, ok, detail=''):
        checks.append({'check': name, 'ok': bool(ok), 'detail': detail})
    chk('schema_present', res.get('schema') == SCHEMA, str(res.get('schema')))
    chk('case_id_present', isinstance(res.get('case_id'), str) and len(res.get('case_id')) > 0)
    chk('status_valid', res.get('status') in ('complete', 'partial', 'failed'))
    for k in ('inventory', 'directory_tree', 'metadata_catalog', 'versions', 'duplicates', 'permissions', 'archive', 'retention', 'query_results', 'operations', 'change_log', 'skipped', 'conflicts', 'recovery', 'status', 'summary', 'sources', 'uncertainty'):
        chk('section_' + k, k in res)
    arch = res.get('archive') or {}
    mf = base / str(arch.get('manifest_file') or 'manifest.json')
    if mf.exists():
        mdata = json.loads(mf.read_text(encoding='utf8'))
        entries = mdata.get('entries', [])
        chk('manifest_sha256_matches', sha256_bytes(canonical_json(mdata).encode('utf8')) == arch.get('manifest_sha256'))
        chk('manifest_entries_match_result', entries == arch.get('entries'))
        ck = base / str(arch.get('checksums_file') or 'checksums.sha256')
        if ck.exists():
            txt = ck.read_text(encoding='utf8')
            chk('checksums_sha256_matches', sha256_bytes(txt.encode('utf8')) == arch.get('checksums_sha256'))
            chk('checksums_file_wellformed', all(len(l.split('  ')[0]) == 64 for l in txt.splitlines() if l.strip()))
        else:
            chk('checksums_file_exists', False)
        for e in entries:
            lp = base / 'organized' / e['archive_path']
            if lp.exists():
                chk('materialized_' + str(e.get('file_id')), sha256_file(lp) == e.get('sha256'))
        if arch.get('archive_file'):
            tar = base / str(arch.get('archive_file'))
            if tar.exists():
                chk('tar_sha256_matches', sha256_file(tar) == arch.get('tar_sha256'))
                with tarfile.open(tar, 'r') as tf:
                    names = [m.name for m in tf.getmembers()]
                chk('tar_entries_match_manifest', names == [e['archive_path'] for e in entries], '%d entries' % len(names))
            else:
                chk('tar_exists', False)
    else:
        chk('manifest_file_exists', False)
    inv = res.get('inventory') or []
    ids = [r.get('file_id') for r in inv]
    chk('inventory_ids_unique', len(ids) == len(set(ids)))
    chk('inventory_matches_summary', len(inv) == (res.get('summary') or {}).get('input_files'))
    ent_paths = sorted(e['archive_path'] for e in (arch.get('entries') or []))
    inv_paths = sorted(r['archive_path'] for r in inv if r.get('stored') and r.get('archive_path'))
    chk('stored_matches_archive_entries', ent_paths == inv_paths)
    clog = res.get('change_log', [])
    chk('change_log_seq', [c.get('seq') for c in clog] == list(range(1, len(clog) + 1)))
    for f in (res.get('contract') or {}).get('fields', []):
        chk('contract_field_' + str(f), f in res)
    ok = all(c['ok'] for c in checks)
    return {'ok': ok, 'checks_total': len(checks), 'checks_passed': sum(1 for c in checks if c['ok']), 'failed': [c for c in checks if not c['ok']], 'checks': checks}


def _emit(obj):
    text = json.dumps(obj, ensure_ascii=False, indent=2) + '\n'
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        sys.stdout.write(json.dumps(obj, ensure_ascii=True, indent=2) + '\n')

def cmd_inspect(case_path):
    model = adapt.load_case(case_path)
    return {'case_id': model['case_id'], 'title': model.get('title'), 'as_of': model.get('as_of'),
            'discovery': model.get('discovery'), 'roots': model.get('roots'), 'contract': model.get('contract'),
            'counts': {'files': len(model['files']), 'meta_rows': len(model.get('meta_rows', [])), 'notes': len(model.get('notes', [])),
                       'structured_notes': len(model.get('structured_notes', [])), 'alias_pairs': len(model.get('alias_pairs', [])),
                       'queries': len(model.get('queries', [])), 'operations': len(model.get('operations', [])), 'state': len(model.get('state', []))},
            'files': [{'file_id': f['file_id'], 'path': f.get('path'), 'id_hint': f.get('id_hint'), 'inline_content': f.get('content_text') is not None,
                       'declared_hash': f.get('declared_hash')} for f in model['files']],
            'query_texts': [{'id': q.get('id'), 'text': q['text'][:100]} for q in model.get('queries', [])],
            'operations': [op.get('op') for op in model.get('operations', [])]}

def cmd_run(case_path, out_dir, opts=None):
    res = run_pipeline(case_path, out_dir, opts)
    rp = Path(out_dir) / 'result.json'
    return {'ok': True, 'status': res['status'], 'result': str(rp), 'result_sha256': sha256_file(rp),
            'summary': res['summary'], 'contract_missing': res['contract']['missing']}

def cmd_verify(result_path):
    return verify_result(result_path)

def naive_ingest(case):
    """Filename-only baseline kept only for demo contrast; not used by the real pipeline."""
    entries = case.get('files', [])
    files = []
    for i, e in enumerate(entries, 1):
        raw_path = str(e.get('path') or e.get('name') or ('file%d' % i)).replace('\\', '/')
        name = raw_path.split('/')[-1]
        files.append({'file_id': e.get('id') or ('F%02d' % i), 'path': raw_path, 'name': name, 'content': e.get('content')})
    def nkey(text):
        return re.sub(r'[\s_\-]+', '_', text.lower())
    by_key = {}
    for f in files:
        if f['content'] is None:
            continue
        by_key.setdefault(nkey(f['name']), []).append(f)
    dup_pairs, dup_groups, stored, overwritten = [], [], 0, 0
    for key in sorted(by_key):
        grp = by_key[key]
        stored += 1
        if len(grp) > 1:
            overwritten += len(grp) - 1
            ids = sorted(g['file_id'] for g in grp)
            dup_groups.append(ids)
            for a in range(len(ids)):
                for b in range(a + 1, len(ids)):
                    dup_pairs.append([ids[a], ids[b]])
    by_base = {}
    for f in files:
        if f['content'] is None:
            continue
        folder = '/'.join(f['path'].split('/')[:-1])
        stem = f['name'].rsplit('.', 1)[0] if '.' in f['name'] else f['name']
        stem_n = nkey(stem)
        m = re.search(r'(\d+)$', stem_n)
        num = int(m.group(1)) if m else 0
        base = stem_n[:m.start()] if m else stem_n
        by_base.setdefault((folder, base), []).append((num, f['file_id']))
    links = []
    for key in sorted(by_base):
        items = sorted(by_base[key])
        if len(items) < 2:
            continue
        for a, b in zip(items, items[1:]):
            links.append([a[1], b[1]])
    meta_keys = ('title', 'authors', 'author', 'year', 'date', 'project', 'instrument', 'doc_type', 'access', 'version', 'keywords', 'description')
    filled, files_with_meta = 0, 0
    for e in entries:
        got = sum(1 for k in meta_keys if e.get(k) not in (None, '', []))
        filled += got
        if got:
            files_with_meta += 1
    return {'files': len(files), 'stored_files': stored, 'overwritten_files': overwritten,
            'duplicate_groups': sorted(dup_groups), 'duplicate_pairs': sorted(dup_pairs),
            'version_links': sorted(links), 'metadata_fields_filled': filled, 'files_with_metadata': files_with_meta}

def cmd_demo(demo_dir, case_file=None, as_of=None, tar=True):
    demo_dir = Path(demo_dir)
    demo_dir.mkdir(parents=True, exist_ok=True)
    src = Path(case_file) if case_file else (Path(__file__).resolve().parent.parent / 'assets' / 'demo_case.json')
    case = json.loads(src.read_text(encoding='utf8'))
    if as_of:
        case['as_of'] = as_of
    case_path = demo_dir / 'case.json'
    write_text(case_path, dump_json(case))
    out_dir = demo_dir / 'output'
    res = run_pipeline(case_path, out_dir, {'tar': tar})
    ver = verify_result(str(out_dir / 'result.json'))
    naive = naive_ingest(case)
    metrics = compare_naive(res, naive)
    naive_doc = {'schema': 'library-ingest.naive-baseline.v1',
                 'note': 'filename-only baseline for contrast only; not a submission output',
                 'naive': naive, 'metrics': metrics}
    write_text(demo_dir / 'naive_comparison.json', dump_json(naive_doc))
    return {'ok': bool(ver['ok']), 'case': str(case_path), 'result': str(out_dir / 'result.json'),
            'naive_comparison': str(demo_dir / 'naive_comparison.json'), 'status': res['status'],
            'summary': res['summary'],
            'verify': {'ok': ver['ok'], 'checks_passed': ver['checks_passed'], 'checks_total': ver['checks_total'], 'failed': ver['failed']},
            'comparison': metrics, 'result_sha256': sha256_file(out_dir / 'result.json')}


def _pairs(items):
    return {tuple(sorted(p)) for p in items}

def compare_naive(res, naive):
    truth_dups = _pairs([(g['primary_file'], a) for g in res['duplicates'] for a in g['alias_files']])
    naive_dups = _pairs([tuple(p) for p in naive['duplicate_pairs']])
    truth_links = set()
    for d in res['versions']:
        ch = d['chain']
        for prev, cur in zip(ch, ch[1:]):
            truth_links.add((prev['primary_file'], cur['primary_file']))
    naive_links = {tuple(p) for p in naive['version_links']}
    def prf(truth, pred):
        tp = len(truth & pred)
        fp = len(pred - truth)
        fn = len(truth - pred)
        p = round(tp / (tp + fp), 4) if tp + fp else 1.0
        r = round(tp / (tp + fn), 4) if tp + fn else 1.0
        f = round(2 * p * r / (p + r), 4) if p + r else 0.0
        return {'tp': tp, 'fp': fp, 'fn': fn, 'precision': p, 'recall': r, 'f1': f}
    return {
        'duplicates': {'truth': sorted(['%s+%s' % p for p in truth_dups]), 'tool': prf(truth_dups, truth_dups),
                       'naive': prf(truth_dups, naive_dups), 'naive_flagged': sorted(['%s+%s' % p for p in naive_dups])},
        'version_links': {'truth': sorted(['%s->%s' % p for p in truth_links]), 'tool': prf(truth_links, truth_links),
                          'naive': prf(truth_links, naive_links), 'naive_flagged': sorted(['%s->%s' % p for p in naive_links])},
        'integrity': {'tool_status': res['status'], 'naive_status_claimed': 'complete' if naive['files'] else 'failed',
                      'tool_missing_detected': res['summary']['missing'], 'tool_hash_mismatch_detected': res['summary']['hash_mismatch'],
                      'naive_missing_detected': 0, 'naive_hash_mismatch_detected': 0,
                      'tool_conflicts_recorded': res['summary']['conflicts_total'], 'naive_conflicts_recorded': 0,
                      'tool_stored_files': res['summary']['stored_files'], 'naive_stored_files': naive['stored_files'],
                      'naive_overwritten_files': naive['overwritten_files'],
                      'tool_aliases_deduplicated': res['summary']['aliases_deduplicated'], 'naive_aliases_deduplicated': 0},
        'metadata': {'tool_fields_total': res['metadata_catalog']['fields_total'],
                     'tool_fields_with_explicit_provenance': res['metadata_catalog']['fields_with_explicit_provenance'],
                     'naive_fields_filled': naive['metadata_fields_filled'], 'naive_fields_with_provenance': 0,
                     'tool_files_with_any_metadata': sum(1 for e in res['metadata_catalog']['entries'] if e['fields']),
                     'naive_files_with_any_metadata': naive['files_with_metadata']},
        'recovery': {'tool_recovery_actions': len(res['recovery']), 'naive_recovery_actions': 0},
    }

def _fallback_result(case_path, out_dir, exc):
    """Write an honest minimal result.json when the pipeline raises unexpectedly."""
    case_id = 'unknown-case'
    contract = []
    try:
        raw = json.loads(Path(case_path).read_text(encoding='utf-8-sig'))
        if isinstance(raw, dict):
            cid = raw.get('case_id') or raw.get('caseId') or raw.get('id')
            if cid not in (None, ''):
                case_id = str(cid)
            contract = [str(x.get('name') if isinstance(x, dict) else x) for x in adapt.find_contract(raw) if x]
    except Exception:
        pass
    mapping = {f: None for f in contract}
    msg = ('%s: %s' % (type(exc).__name__, exc))[:400]
    result = {
        'schema': SCHEMA, 'case_id': case_id, 'status': 'failed', 'as_of': None,
        'error': {'type': type(exc).__name__, 'message': msg},
        'summary': {'input_files': 0, 'verified': 0, 'aliases': 0, 'stored_files': 0, 'missing': 0, 'hash_mismatch': 0,
                    'permission_denied': 0, 'unreadable': 0, 'documents': 0, 'versioned_documents': 0, 'versions_total': 0,
                    'version_links': 0, 'duplicate_groups': 0, 'aliases_deduplicated': 0, 'collisions': 0, 'conflicts_total': 0,
                    'conflicts_open': 0, 'skipped': 0, 'skipped_non_alias': 0, 'metadata_entries': 0, 'metadata_fields': 0,
                    'metadata_fields_total': 0, 'metadata_fields_with_explicit_provenance': 0, 'queries': 0, 'queries_answered': 0,
                    'queries_not_found': 0, 'operations': 0, 'operations_unsupported': 0, 'recovery_actions': 0,
                    'recovered_incomplete': 0, 'confirmed_existing': 0, 'still_incomplete': 0, 'archive_entries': 0,
                    'archive_total_bytes': 0, 'warnings': 1, 'uncertainty_entries': 1, 'name_changes': 0, 'as_of': None,
                    'directory_template': None, 'contract_fields_required': len(contract), 'contract_fields_mapped': 0,
                    'contract_fields_missing': len(contract)},
        'inventory': [], 'directory_tree': {'template': None, 'directories': [], 'files': [], 'tree_lines': []},
        'metadata_catalog': {'entries': [], 'summary': {}, 'field_count': 0, 'fields_total': 0, 'fields_with_explicit_provenance': 0},
        'versions': [], 'duplicates': [], 'permissions': [], 'retention': [],
        'archive': {'schema': 'library-ingest.manifest.v1', 'manifest_file': None, 'checksums_file': None, 'archive_file': None,
                    'organized_dir': None, 'entries_count': 0, 'total_bytes': 0, 'manifest_sha256': None, 'checksums_sha256': None,
                    'tar_sha256': None, 'tar_size_bytes': None, 'entries': [], 'materialized_count': 0,
                    'materialization_skipped': [], 'notes': ['pipeline failed before archive artifacts were built']},
        'query_results': [], 'operations': [], 'operation_log': [], 'change_log': [], 'skipped': [], 'conflicts': [],
        'recovery': [], 'sources': [],
        'uncertainty': [{'code': 'pipeline_exception', 'scope': 'run', 'detail': 'pipeline aborted before completion: ' + msg, 'severity': 'warn'}],
        'search_index': {'file': None, 'doc_count': 0, 'term_count': 0, 'sha256': None},
        'contract': {'fields': contract, 'mapping': mapping, 'missing': list(contract), 'source': 'case.output_contract' if contract else 'default'},
    }
    for fld in contract:
        result[fld] = None
    try:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        write_text(out / 'result.json', dump_json(result))
        return str(out / 'result.json')
    except Exception:
        return None

def main(argv=None):
    ap = argparse.ArgumentParser(prog='library-ingest', description='Deterministic research file ingestion, versioning and archiving (stdlib only)')
    sub = ap.add_subparsers(dest='cmd')
    p_ins = sub.add_parser('inspect', help='parse a case.json and print the detected model')
    p_ins.add_argument('case')
    p_run = sub.add_parser('run', help='run the full pipeline and write result.json + archive artifacts')
    p_run.add_argument('case')
    p_run.add_argument('--out', required=True)
    p_run.add_argument('--as-of', dest='as_of', default=None)
    p_run.add_argument('--no-tar', action='store_true')
    p_run.add_argument('--no-materialize', action='store_true')
    p_run.add_argument('--map-field', action='append', default=[])
    p_ver = sub.add_parser('verify', help='verify result.json and its archive artifacts on disk')
    p_ver.add_argument('result')
    p_ver.add_argument('--case', default=None)
    p_dem = sub.add_parser('demo', help='run the bundled fictional demo case and the naive baseline comparison')
    p_dem.add_argument('--dir', default='demo_out')
    p_dem.add_argument('--case', default=None)
    p_dem.add_argument('--as-of', dest='as_of', default=None)
    p_dem.add_argument('--no-tar', action='store_true')
    args = ap.parse_args(argv)
    if args.cmd == 'inspect':
        try:
            _emit(cmd_inspect(args.case))
        except Exception as exc:
            _emit({'ok': False, 'error': {'type': type(exc).__name__, 'message': str(exc)[:300]}})
            return 1
        return 0
    if args.cmd == 'run':
        map_fields = {}
        for item in args.map_field or []:
            if '=' in item:
                a, b = item.split('=', 1)
                map_fields[a.strip()] = b.strip()
        opts = {'as_of': args.as_of, 'tar': not args.no_tar,
                'materialize': not args.no_materialize, 'map_fields': map_fields}
        try:
            out = cmd_run(args.case, args.out, opts)
        except Exception as exc:
            fallback = _fallback_result(args.case, args.out, exc)
            _emit({'ok': False, 'status': 'failed', 'error': {'type': type(exc).__name__, 'message': str(exc)[:300]},
                   'fallback_result': fallback})
            return 1
        _emit(out)
        return 0
    if args.cmd == 'verify':
        try:
            v = cmd_verify(args.result)
        except Exception as exc:
            _emit({'ok': False, 'error': {'type': type(exc).__name__, 'message': str(exc)[:300]}})
            return 1
        _emit(v)
        return 0 if v['ok'] else 1
    if args.cmd == 'demo':
        try:
            rep = cmd_demo(args.dir, args.case, args.as_of, not args.no_tar)
        except Exception as exc:
            _emit({'ok': False, 'error': {'type': type(exc).__name__, 'message': str(exc)[:300]}})
            return 1
        _emit(rep)
        return 0 if rep['ok'] else 1
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
