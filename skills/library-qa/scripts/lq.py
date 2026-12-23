'''Command line entry point for the library-qa skill (Python 3.10+ stdlib only).'''
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lq_answer
import lq_io
import lq_library
import lq_verify

SKILL_NAME = 'library-qa'
SCHEMA_VERSION = '1.0'
CONTRACT_ALIASES = {'answers': 'questions', 'answer': 'questions', 'qa': 'questions', 'sources': 'citations', 'source': 'citations', 'inventory': 'library', 'files': 'library', 'uncertainties': 'uncertainty', 'uncertainty_items': 'uncertainty', 'errors': 'failures_and_recovery', 'recovery': 'failures_and_recovery', 'failures': 'failures_and_recovery', 'changes': 'operations', 'logs': 'operations', 'log': 'operations', 'operations_log': 'operations'}
LIMITATIONS = ['Offline deterministic extraction only: scanned or image-only PDFs without a text layer are reported as gaps unless a sibling text file or a pdf-text tool output is available.', 'Retrieval is lexical (BM25-style weighted term matching with a light stemmer and CJK bigrams); paraphrased or cross-language-only matches are aborted as insufficient rather than guessed.', 'Numeric conflicts are detected between distinct documents on shared context keys; differences inside one document family are resolved by version authority instead.', 'Files whose access is restricted are never read: only listed metadata, size and the permission flag are reported.', 'Contradiction detection compares numeric assertions and polarity of short extracted sentences; subtle qualitative contradictions may be missed.']


DEFAULT_CASE_CANDIDATES = ('/input/case.json', 'input/case.json', '/app/input/case.json', 'case.json', 'work/case.json', '/app/work/case.json')


def default_confidence(status):
    return {'answered': 0.6, 'partial': 0.4, 'conflict': 0.25, 'insufficient': 0.0}.get(status, 0.0)


def normalize_questions(questions):
    out = []
    for i, q in enumerate(questions or [], 1):
        if isinstance(q, str):
            out.append({'id': 'q%d' % i, 'question': q.strip(), 'scope': None, 'top_k': None})
            continue
        rec = q if isinstance(q, dict) else {}
        text, _ = lq_io.ci_get(rec, lq_io.Q_TEXT_KEYS)
        qid, _ = lq_io.ci_get(rec, lq_io.Q_ID_KEYS)
        scope, _ = lq_io.ci_get(rec, lq_io.Q_SCOPE_KEYS)
        topk, _ = lq_io.ci_get(rec, lq_io.Q_K_KEYS)
        if isinstance(scope, str):
            scope = [scope]
        out.append({'id': str(qid) if qid else 'q%d' % i, 'question': str(text or '').strip(), 'scope': scope if isinstance(scope, list) else None, 'top_k': topk if isinstance(topk, int) else None})
    return out


CONTRACT_PATTERNS = (
    (('version_note', 'version_notes', 'admin_note', 'admin_notes', 'administrative_note', 'administrative_notes', 'version_relation', 'version_relations', 'version_history', 'revision_notes'), 'library.admin_version_notes'),
    (('version_group', 'version_groups', 'versions', 'version_diff', 'version_diffs', 'version_members', 'version_comparison'), 'library.version_groups'),
    (('duplicate', 'duplicates', 'dedupe', 'dedup', 'duplicate_groups'), 'library.duplicates'),
    (('alias', 'aliases', 'alias_map'), 'library.aliases'),
    (('provenance', 'source_metadata', 'metadata_provenance'), 'library.provenance'),
    (('metadata', 'metadata_catalog', 'catalog', 'meta'), 'metadata'),
    (('permission', 'permissions', 'access', 'access_control', 'restrictions', 'access_report'), 'permissions'),
    (('directory', 'directories', 'dir_tree', 'tree', 'folder', 'folders', 'hierarchy', 'layout'), 'library.directories'),
    (('gap', 'gaps', 'missing', 'missing_sources', 'unavailable', 'source_gaps'), 'library.gaps'),
    (('search_result', 'search_results', 'searches', 'retrieval', 'retrieval_results', 'search_hits', 'hits'), 'search_results'),
    (('index', 'index_summary', 'index_entries', 'corpus_index', 'indexed_files'), 'index'),
    (('recover', 'recovery', 'remediation', 'remediation_plan', 'repair_plan', 'recovery_plan', 'unresolved'), 'recovery'),
    (('uncertainty', 'uncertainties', 'limitation', 'limitations', 'caveats'), 'uncertainty'),
    (('citation', 'citations', 'cited_files', 'quote', 'quotes', 'evidence', 'reference', 'references', 'locators', 'evidence_list'), 'citations'),
    (('failure', 'failures', 'skipped', 'skip', 'conflict', 'conflicts', 'issues', 'errors', 'recoveries'), 'failures_and_recovery'),
    (('operation', 'operations', 'action_log', 'change', 'changes', 'audit', 'audit_log', 'trace', 'log', 'logs', 'steps'), 'operations'),
    (('summary', 'stat', 'stats', 'statistics', 'count', 'counts', 'metrics', 'overview'), 'summary'),
    (('inventory', 'manifest', 'file_list', 'files', 'documents', 'library_files', 'file_inventory'), 'library.files'),
    (('answer', 'answers', 'question', 'questions', 'qa', 'query_results', 'responses', 'answers_list'), 'questions'),
    (('file_type', 'file_types', 'kinds', 'formats'), 'library.file_types'),
    (('case_id', 'case'), 'case_id'),
    (('run_status', 'status'), 'status'),
    (('library', 'library_summary', 'library_overview'), 'library'),
)
MUTATING_TOKENS = ('delete', 'remove', 'purge', 'erase', 'overwrite', 'modify', 'edit', 'rename', 'move', 'write', 'rewrite', 'merge_files', 'drop', 'commit', 'wipe', 'truncate', 'destroy')
REQUESTED_OP_STEPS = {'scan': 'scan_library', 'scan_library': 'scan_library', 'inventory': 'scan_library', 'manifest': 'scan_library', 'relate': 'relate_versions_and_duplicates', 'dedupe': 'relate_versions_and_duplicates', 'deduplicate': 'relate_versions_and_duplicates', 'versions': 'relate_versions_and_duplicates', 'version_diff': 'relate_versions_and_duplicates', 'diff': 'relate_versions_and_duplicates', 'relate_versions_and_duplicates': 'relate_versions_and_duplicates', 'index': 'build_index', 'reindex': 'build_index', 'build_index': 'build_index', 'index_library': 'build_index', 'answer': 'answer_questions', 'answer_questions': 'answer_questions', 'search': 'answer_questions', 'retrieve': 'answer_questions', 'qa': 'answer_questions', 'query': 'answer_questions', 'recover': 'plan_recovery', 'recovery': 'plan_recovery', 'plan_recovery': 'plan_recovery', 'repair': 'plan_recovery', 'resolve_aliases': 'plan_recovery', 'verify': 'self_verify', 'validate': 'self_verify', 'self_verify': 'self_verify', 'audit': 'self_verify'}
OP_KEYWORD_MAP = (
    (('recover', 'recovery', 'repair', 'remediat', 'restore', 'fix'), 'plan_recovery'),
    (('verif', 'valid', 'audit'), 'self_verify'),
    (('dedup', 'duplicat', 'alias', 'version', 'supersed', 'diff'), 'relate_versions_and_duplicates'),
    (('answer', 'question', 'query', 'qa', 'search', 'retriev', 'ask', 'find', 'lookup', 'rank'), 'answer_questions'),
    (('index', 'corpus'), 'build_index'),
    (('scan', 'inventory', 'list', 'manifest', 'enumerate', 'walk'), 'scan_library'),
)




def _norm_field_name(name):
    s = str(name).strip().lower()
    s = ''.join(ch if (ch.isalnum() or ch == '_') else '_' for ch in s)
    while '__' in s:
        s = s.replace('__', '_')
    return s.strip('_')


def _contract_value(result, path):
    cur = result
    for part in path.split('.'):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def resolve_contract_keyword(result, field):
    # Deterministic keyword mapping for contract field names that have no explicit alias.
    norm = _norm_field_name(field)
    if not norm:
        return None, None
    for tokens, path in CONTRACT_PATTERNS:
        for tok in tokens:
            if norm == tok or re.search(r'(?:^|_)' + re.escape(tok) + r'(?:$|_)', norm):
                val = _contract_value(result, path)
                if val is not None:
                    return val, path
    return None, None


def run_requested_operations(requests, scan, info, n_questions, n_citations):
    # Requested operations are mapped onto the read-only pipeline; mutating requests are refused and recorded.
    out = []
    counts = scan.get('counts') or {}
    for i, req in enumerate(requests or [], 1):
        if not isinstance(req, dict):
            continue
        act = str(req.get('action') or '').strip().lower()
        rid = str(req.get('id') or ('op%d' % i))
        rec = {'id': rid, 'requested_action': act, 'target': req.get('target'), 'params': req.get('params') or {}, 'source': req.get('source'), 'mapped_step': None, 'status': 'unsupported', 'detail': ''}
        if any(tok in act for tok in MUTATING_TOKENS):
            rec['status'] = 'refused'
            rec['detail'] = 'library-qa is read-only: input library files are never modified, moved, or deleted; the request is recorded but not executed'
            out.append(rec)
            continue
        step = REQUESTED_OP_STEPS.get(act)
        if step is None:
            for words, target in OP_KEYWORD_MAP:
                if any(w in act for w in words):
                    step = target
                    break
        if step is None:
            rec['detail'] = 'action not recognized by the read-only offline pipeline; supported requests: scan, relate versions/duplicates, build index, answer/search, plan recovery, verify'
            out.append(rec)
            continue
        rec['mapped_step'] = step
        rec['status'] = 'performed'
        details = {
            'scan_library': 'library scan executed for this run; files=%d; gaps=%d' % (counts.get('files', 0), len(scan.get('gaps') or [])),
            'relate_versions_and_duplicates': 'duplicates=%d; aliases=%d; version_groups=%d; admin_version_notes=%d' % (len(scan.get('duplicates') or []), len(scan.get('aliases') or []), len(scan.get('version_groups') or []), len(scan.get('admin_version_notes') or [])),
            'build_index': 'index built over readable non-restricted documents; see index section',
            'answer_questions': 'answers for %d questions and %d citations produced by the standard pipeline' % (n_questions, n_citations),
            'plan_recovery': 'recovery actions planned for duplicates, aliases, gaps and unresolved items; see recovery section',
            'self_verify': 'self verification runs after composition and is stored in run_log.verify',
        }
        rec['detail'] = details.get(step, 'performed')
        out.append(rec)
    return out


def _build_summary(result, scan):
    questions = result.get('questions') or []
    citations = result.get('citations') or []
    statuses = {}
    for q in questions:
        st = q.get('status') or 'unknown'
        statuses[st] = statuses.get(st, 0) + 1
    verified = sum(1 for c in citations if c.get('match') == 'exact_substring' and isinstance(c.get('quote'), str) and c.get('quote'))
    return {
        'case_id': result.get('case_id'),
        'status': result.get('status'),
        'question_count': len(questions),
        'question_statuses': statuses,
        'answered': statuses.get('answered', 0),
        'partial': statuses.get('partial', 0),
        'conflict': statuses.get('conflict', 0),
        'insufficient': statuses.get('insufficient', 0),
        'citations': len(citations),
        'exact_substring_citations': verified,
        'files': len(scan.get('files') or []),
        'searchable_files': sum(1 for r in scan.get('files') or [] if r.get('searchable')),
        'authoritative_files': sum(1 for r in scan.get('files') or [] if r.get('is_active')),
        'restricted_files': sum(1 for r in scan.get('files') or [] if r.get('permission') == 'restricted'),
        'duplicates': sum(len(d.get('copies') or []) for d in scan.get('duplicates') or []),
        'aliases': len(scan.get('aliases') or []),
        'version_groups': len(scan.get('version_groups') or []),
        'admin_version_notes': len(scan.get('admin_version_notes') or []),
        'gaps': len(scan.get('gaps') or []),
        'warnings': len(scan.get('warnings') or []),
        'files_by_type': dict(scan.get('file_types') or {}),
    }


def _build_metadata(scan):
    fields = {}
    for rec in scan.get('files') or []:
        for k, v in (rec.get('metadata') or {}).items():
            f = fields.setdefault(k, {'field': k, 'files_with_value': 0, 'values_sample': []})
            if v is None or v == '' or v == []:
                continue
            f['files_with_value'] += 1
            sv = v if isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False)
            if isinstance(sv, str):
                sv = sv[:120]
            if len(f['values_sample']) < 5 and sv not in f['values_sample']:
                f['values_sample'].append(sv)
    by_file = {}
    for rec in scan.get('files') or []:
        m = rec.get('metadata') or {}
        by_file[rec['path']] = {'title': rec.get('title'), 'authors': m.get('authors'), 'date': m.get('date'), 'year': m.get('year'), 'version': rec.get('version_label'), 'status': m.get('status'), 'doc_group': rec.get('doc_group'), 'source': m.get('source'), 'doi': m.get('doi'), 'tags': m.get('tags'), 'type': m.get('type'), 'permission': m.get('permission')}
    return {'fields': [fields[k] for k in sorted(fields)], 'field_names': sorted(fields.keys()), 'by_file': by_file, 'sources': list(scan.get('metadata_sources') or []), 'admin_version_notes': list(scan.get('admin_version_notes') or [])}


def _build_permissions(scan):
    by_file = {}
    restricted = []
    unreadable = []
    for rec in scan.get('files') or []:
        is_restricted = rec.get('permission') == 'restricted'
        content_read = bool(rec.get('readable')) and not is_restricted
        by_file[rec['path']] = {'permission': rec.get('permission'), 'readable': bool(rec.get('readable')), 'content_read': content_read, 'restricted': is_restricted, 'mode': rec.get('mode'), 'text_status': rec.get('text_status'), 'hash_status': rec.get('hash_status')}
        if is_restricted:
            restricted.append(rec['path'])
        elif not rec.get('readable'):
            unreadable.append(rec['path'])
    return {'policy': 'restricted_sources_are_never_read', 'restricted_files': sorted(restricted), 'unreadable_files': sorted(unreadable), 'by_file': by_file, 'counts': {'restricted': len(restricted), 'unreadable': len(unreadable), 'allowed': len(by_file) - len(restricted)}}


def _build_recovery(scan, questions, op_results=None):
    actions = []
    unresolved = []
    for d in scan.get('duplicates') or []:
        actions.append({'action': 'deduplicate', 'status': 'auto_recovered', 'targets': list(d.get('copies') or []), 'canonical': d.get('canonical'), 'evidence': 'identical_sha256', 'detail': 'byte-identical copies of %s linked and excluded from retrieval' % d.get('canonical')})
    for a in scan.get('aliases') or []:
        actions.append({'action': 'redirect_alias', 'status': 'auto_recovered', 'targets': [a.get('alias')], 'canonical': a.get('target'), 'evidence': a.get('evidence'), 'detail': 'alias of %s (%s); hash_match=%s' % (a.get('target'), a.get('evidence'), a.get('hash_match'))})
    for f in scan.get('failures') or []:
        if isinstance(f, dict):
            actions.append({'action': 'record_failure', 'status': 'open', 'targets': [f.get('path')], 'code': f.get('code'), 'detail': f.get('message')})
    for g in scan.get('gaps') or []:
        actions.append({'action': 'record_gap', 'status': 'open', 'targets': [g.get('path')], 'code': g.get('code'), 'detail': 'gap %s recorded; content cannot be searched without manual recovery' % g.get('code')})
        unresolved.append({'kind': 'source_gap', 'file': g.get('path'), 'code': g.get('code'), 'detail': g.get('message')})
    for w in scan.get('warnings') or []:
        ws = str(w)
        if ws.startswith('alias_target_not_found:') or ws.startswith('alias_without_source_file:'):
            unresolved.append({'kind': 'alias_unresolved', 'detail': ws})
        elif ws.startswith('multiple_active_in_group:') or ws.startswith('no_active_version_in_group:') or ws.startswith('multiple_active_in_group'):
            unresolved.append({'kind': 'version_ambiguity', 'detail': ws})
        elif ws.startswith('library_root') or ws.startswith('manifest_') or '_parse_error:' in ws:
            unresolved.append({'kind': 'manifest_or_root_issue', 'detail': ws})
    for q in questions or []:
        st = q.get('status')
        if st == 'insufficient':
            me = q.get('missing_evidence') if isinstance(q.get('missing_evidence'), dict) else {}
            sug = [d.get('file') for d in (me.get('suggested_documents') or []) if isinstance(d, dict)]
            actions.append({'action': 'abstain', 'status': 'open', 'targets': [q.get('id')], 'detail': 'insufficient evidence; missing terms: ' + ', '.join(q.get('missing_terms') or []) + ('; documents to check: ' + ', '.join(str(s) for s in sug) if sug else '')})
            unresolved.append({'kind': 'insufficient_evidence', 'question': q.get('id'), 'missing_terms': list(q.get('missing_terms') or []), 'suggested_documents': sug})
        elif st == 'conflict':
            actions.append({'action': 'report_conflict', 'status': 'open', 'targets': [q.get('id')], 'detail': 'conflicting authoritative statements reported without picking a side; manual review of versions or conditions needed'})
            unresolved.append({'kind': 'evidence_conflict', 'question': q.get('id')})
        elif st == 'partial':
            actions.append({'action': 'partial_answer_with_caveat', 'status': 'recorded', 'targets': [q.get('id')], 'detail': 'partial coverage answered with caveat; missing terms: ' + ', '.join(q.get('missing_terms') or [])})
    for r in op_results or []:
        if r.get('status') in ('unsupported', 'refused'):
            actions.append({'action': 'report_unfulfilled_request', 'status': 'open', 'targets': [r.get('id')], 'requested_action': r.get('requested_action'), 'detail': r.get('detail')})
    status_counts = {}
    for a in actions:
        status_counts[a['status']] = status_counts.get(a['status'], 0) + 1
    return {'actions': actions, 'counts': {'actions': len(actions), 'auto_recovered': status_counts.get('auto_recovered', 0), 'recorded': status_counts.get('recorded', 0), 'open': status_counts.get('open', 0), 'unresolved': len(unresolved)}, 'unresolved': unresolved}


def _refresh_derived(result, scan, info):
    # Recompute every section derived from the inventory, questions and citations (used after overlay too).
    questions = result.get('questions') or []
    prev_items = []
    old_unc = result.get('uncertainty') if isinstance(result.get('uncertainty'), dict) else {}
    for it in old_unc.get('items') or []:
        if not isinstance(it, dict):
            continue
        if it.get('question_id') is not None or it.get('code') == 'scan_warning':
            continue
        prev_items.append(it)
    items = []
    for q in questions:
        for u in q.get('uncertainties') or []:
            it = dict(u)
            it['question_id'] = q.get('id')
            items.append(it)
    for w in scan.get('warnings') or []:
        items.append({'code': 'scan_warning', 'level': 'low', 'message': w})
    items.extend(prev_items)
    result['uncertainty'] = {'overall_level': _overall_level(items), 'items': items, 'questions_with_uncertainty': [q.get('id') for q in questions if q.get('uncertainties')]}
    far = result.setdefault('failures_and_recovery', {})
    far['conflicts'] = [q.get('id') for q in questions if q.get('status') == 'conflict']
    far['insufficient'] = [q.get('id') for q in questions if q.get('status') == 'insufficient']
    index = lq_answer.build_index(scan)
    result['index'] = lq_answer.build_index_summary(scan, index)
    result['metadata'] = _build_metadata(scan)
    result['permissions'] = _build_permissions(scan)
    result['recovery'] = _build_recovery(scan, questions, result.get('operation_requests') or [])
    result['search_results'] = lq_answer.build_search_results(scan, questions, questions, (info or {}).get('searches') or [], result.get('citations') or [])
    result['summary'] = _build_summary(result, scan)
    return result


def _overall_level(items):
    if any(i.get('level') == 'high' for i in items):
        return 'high'
    if any(i.get('level') == 'medium' for i in items):
        return 'medium'
    if items:
        return 'low'
    return 'none'


def _coerce_contract(value, template):
    # When the contract supplies an example template of a different container kind, reshape the derived value to match it.
    if isinstance(template, list) and isinstance(value, dict):
        for key in ('entries', 'items', 'actions', 'files', 'citations', 'questions', 'notes', 'groups', 'members', 'unresolved'):
            if isinstance(value.get(key), list):
                return value[key]
        return value
    if isinstance(template, dict) and isinstance(value, list):
        return {'items': value}
    return value


def compose_result(info, scan, answers, case_name='case', mode='auto'):
    questions = answers['questions']
    citations = answers['citations']
    counts = scan['counts']
    lib_out = {'root': '.', 'directories': scan['directories'], 'files': scan['files'], 'duplicates': scan['duplicates'], 'aliases': scan['aliases'], 'version_groups': scan['version_groups'], 'admin_version_notes': scan['admin_version_notes'], 'metadata_sources': scan['metadata_sources'], 'file_types': scan['file_types'], 'metadata_fields': scan['metadata_fields'], 'provenance': scan['provenance'], 'gaps': scan['gaps'], 'counts': counts, 'warnings': scan['warnings']}
    op_results = run_requested_operations(info.get('operation_requests') or [], scan, info, len(questions), len(citations))
    operations = [
        {'step': 1, 'action': 'load_case', 'target': case_name, 'result': 'ok', 'detail': 'questions=%d; listed_sources=%d; requested_operations=%d; version_notes=%d' % (len(questions), len(scan['files']), len(op_results), len(scan.get('admin_version_notes') or []))},
        {'step': 2, 'action': 'scan_library', 'target': 'library', 'result': 'ok', 'detail': 'files=%d; readable=%d; restricted=%d; gaps=%d' % (counts.get('files', 0), counts.get('searchable_files', 0), counts.get('restricted_files', 0), counts.get('gaps', 0))},
        {'step': 3, 'action': 'relate_versions_and_duplicates', 'target': 'library', 'result': 'ok', 'detail': 'duplicates=%d; aliases=%d; version_groups=%d; admin_version_notes=%d' % (len(scan['duplicates']), len(scan['aliases']), len(scan['version_groups']), len(scan['admin_version_notes']))},
        {'step': 4, 'action': 'build_index', 'target': 'library', 'result': 'ok', 'detail': 'paragraphs=%d; questions=%d' % (counts.get('paragraphs', 0), len(questions))},
    ]
    step = 5
    for q in questions:
        operations.append({'step': step, 'action': 'answer_question', 'target': q['id'], 'result': q['status'], 'detail': 'coverage=%.2f; claims=%d; citations=%d; mode=%s' % (q.get('coverage') or 0.0, len(q.get('claims') or []), len(q.get('citations') or []), (q.get('search_log') or {}).get('mode', 'authoritative'))})
        step += 1
    for op in op_results:
        operations.append({'step': step, 'action': 'requested_operation', 'target': op.get('target') or op.get('id'), 'result': op.get('status'), 'detail': 'id=%s; action=%s; %s' % (op.get('id'), op.get('requested_action') or op.get('action'), op.get('detail') or '')})
        step += 1
    failures = []
    recoveries = []
    for f in scan.get('failures') or []:
        failures.append(f if isinstance(f, dict) else {'kind': 'scan_failure', 'detail': str(f)})
    for g in scan.get('gaps') or []:
        failures.append({'kind': 'source_gap', 'code': g.get('code'), 'file': g.get('path'), 'message': g.get('message')})
    for d in scan.get('duplicates') or []:
        recoveries.append({'action': 'deduplicate', 'files': list(d.get('copies') or []), 'detail': 'byte-identical copies of %s linked and excluded from retrieval' % d.get('canonical')})
    for a in scan.get('aliases') or []:
        recoveries.append({'action': 'redirect_alias', 'file': a.get('alias'), 'detail': 'alias of %s (%s)' % (a.get('target'), a.get('evidence'))})
    for n in scan.get('admin_version_notes') or []:
        recoveries.append({'action': 'record_version_note', 'file': n.get('file'), 'detail': 'administrative version note: %s' % n.get('text')})
    for g in scan.get('gaps') or []:
        recoveries.append({'action': 'record_gap_and_lower_confidence', 'file': g.get('path'), 'detail': 'gap code %s recorded; affected questions carry explicit uncertainty instead of guessing' % g.get('code')})
    for q in questions:
        if q['status'] == 'insufficient':
            recoveries.append({'action': 'abstain', 'question': q['id'], 'detail': 'insufficient evidence; missing terms: ' + ', '.join(q.get('missing_terms') or [])})
        elif q['status'] == 'conflict':
            recoveries.append({'action': 'report_conflict', 'question': q['id'], 'detail': 'conflicting authoritative statements reported without picking a side'})
        elif q['status'] == 'partial':
            recoveries.append({'action': 'partial_answer_with_note', 'question': q['id'], 'detail': 'partial coverage answered with caveat; missing terms: ' + ', '.join(q.get('missing_terms') or [])})
    for op in op_results:
        if op.get('status') != 'performed':
            recoveries.append({'action': 'record_operation_limit', 'detail': 'requested operation %s (%s) was %s: %s' % (op.get('id'), op.get('requested_action') or op.get('action'), op.get('status'), op.get('detail'))})
    for w in scan.get('warnings') or []:
        recoveries.append({'action': 'record_warning', 'detail': w})
    skipped = [r['path'] for r in scan['files'] if r['authority'] in ('duplicate', 'alias', 'unavailable')]
    failures_and_recovery = {'failures': failures, 'recoveries': recoveries, 'gaps': scan.get('gaps') or [], 'skipped': skipped, 'conflicts': [q['id'] for q in questions if q['status'] == 'conflict'], 'insufficient': [q['id'] for q in questions if q['status'] == 'insufficient']}
    items = []
    for q in questions:
        for u in q.get('uncertainties') or []:
            it = dict(u)
            it['question_id'] = q['id']
            items.append(it)
    for w in scan.get('warnings') or []:
        items.append({'code': 'scan_warning', 'level': 'low', 'message': w})
    uncertainty = {'overall_level': _overall_level(items), 'items': items, 'questions_with_uncertainty': [q['id'] for q in questions if q.get('uncertainties')]}
    run_log = {'tool': SKILL_NAME, 'schema_version': SCHEMA_VERSION, 'mode': mode, 'case_file': case_name + '.json', 'question_count': len(questions), 'library_counts': dict(counts), 'warnings': list(scan.get('warnings') or []), 'unfilled_contract_fields': [], 'requested_operations': [{'id': op.get('id'), 'action': op.get('requested_action') or op.get('action'), 'mapped_step': op.get('mapped_step'), 'status': op.get('status')} for op in op_results], 'limitations': list(LIMITATIONS)}
    result = {'schema_version': SCHEMA_VERSION, 'skill': SKILL_NAME, 'case_id': info.get('case_id'), 'status': 'complete', 'library': lib_out, 'questions': questions, 'citations': citations, 'operations': operations, 'operation_requests': op_results, 'failures_and_recovery': failures_and_recovery, 'uncertainty': uncertainty, 'contract_coverage': {}, 'contract_fields': [], 'run_log': run_log, 'limitations': list(LIMITATIONS)}
    result = _refresh_derived(result, scan, info)
    req = (info.get('contract') or {}).get('required_fields') or []
    raw_tpl = (info.get('contract') or {}).get('template')
    tpl = {str(k).lower(): v for k, v in raw_tpl.items()} if isinstance(raw_tpl, dict) else {}
    unfilled = []
    for f in req:
        if lq_io.ci_get(result, [str(f)])[0] is not None:
            result['contract_coverage'][f] = 'present'
            result['contract_fields'].append(f)
            continue
        target = CONTRACT_ALIASES.get(str(f).lower())
        if target and result.get(target) is not None:
            result[f] = _coerce_contract(json.loads(json.dumps(result[target], ensure_ascii=False)), tpl.get(str(f).lower()))
            result['contract_coverage'][f] = 'aliased_from:' + target
        else:
            _val, target2 = resolve_contract_keyword(result, str(f))
            if target2 is not None and _val is not None:
                result[f] = _coerce_contract(json.loads(json.dumps(_val, ensure_ascii=False)), tpl.get(str(f).lower()))
                result['contract_coverage'][f] = 'derived_from:' + target2
            else:
                result[f] = None
                result['contract_coverage'][f] = 'unfilled_placeholder'
                unfilled.append(str(f))
        result['contract_fields'].append(f)
    degraded = [op for op in op_results if op.get('status') in ('unsupported', 'refused')]
    proc_err = [q['id'] for q in questions if any(u.get('code') == 'question_processing_error' for u in q.get('uncertainties') or [])]
    if unfilled or degraded or proc_err:
        result['status'] = 'partial'
    if unfilled:
        items.append({'code': 'contract_field_unfilled', 'level': 'medium', 'message': 'required output contract fields without a matching skill value: ' + ', '.join(unfilled)})
    if degraded:
        items.append({'code': 'operation_request_limited', 'level': 'medium', 'message': 'requested library operations that were not performed: ' + ', '.join('%s=%s' % (op.get('id'), op.get('status')) for op in degraded)})
    if proc_err:
        items.append({'code': 'question_processing_error', 'level': 'high', 'message': 'questions that failed to process: ' + ', '.join(proc_err)})
    if counts.get('files', 0) == 0:
        result['status'] = 'blocked'
        items.append({'code': 'empty_library', 'level': 'high', 'message': 'no files were found under the library root; nothing could be verified'})
    run_log['unfilled_contract_fields'] = unfilled
    uncertainty['overall_level'] = _overall_level(items)
    result['uncertainty'] = uncertainty
    result = _refresh_derived(result, scan, info)
    return result

def render_report(result):
    lines = ['# library-qa report', '', '- case_id: `%s`' % result.get('case_id'), '- run status: `%s`' % result.get('status'), '- questions: %d' % len(result.get('questions') or []), '']
    c = (result.get('library') or {}).get('counts') or {}
    lines += ['## Library summary', '', '| files | readable | restricted | paragraphs | duplicates | aliases | version groups | gaps |', '|---|---|---|---|---|---|---|---|', '| %s | %s | %s | %s | %s | %s | %s | %s |' % (c.get('files', 0), c.get('searchable_files', 0), c.get('restricted_files', 0), c.get('paragraphs', 0), c.get('duplicates', 0), c.get('aliases', 0), c.get('version_groups', 0), c.get('gaps', 0)), '', '## Answers', '', '| question | status | short answer | citations | uncertainty codes |', '|---|---|---|---|---|']
    for q in result.get('questions') or []:
        sa = q.get('short_answer')
        sa = sa.replace('|', '/') if isinstance(sa, str) else '-'
        codes = ', '.join(sorted(set(str(u.get('code', '')) for u in (q.get('uncertainties') or [])))) or '-'
        lines.append('| %s: %s | %s | %s | %s | %s |' % (q.get('id'), str(q.get('question') or '').replace('|', '/'), q.get('status'), sa, ', '.join(q.get('citations') or []) or '-', codes))
    idx = result.get('index') or {}
    sr = (result.get('search_results') or {}).get('counts') or {}
    rec = (result.get('recovery') or {}).get('counts') or {}
    vok = ((result.get('run_log') or {}).get('verify') or {}).get('ok')
    lines += ['', '## Index, search and verification', '', '- indexed files: %s; excluded files: %s; indexed paragraphs: %s' % (idx.get('indexed_files_count', '-'), len(idx.get('excluded_files') or []), idx.get('indexed_paragraphs', '-')), '- search requests: %d; hits: %d; no-match requests: %d' % (sr.get('requests', 0), sr.get('total_hits', 0), sr.get('no_match', 0)), '- recovery actions: %d; unresolved: %d' % (rec.get('actions', 0), rec.get('unresolved', 0)), '- self verification: %s' % ('ok' if vok else ('not ok' if vok is False else 'not recorded')), '', '## Citations', '']
    for cit in result.get('citations') or []:
        loc = cit.get('locator') or {}
        locs = ', '.join('%s=%s' % (k, loc[k]) for k in sorted(loc) if loc[k] is not None)
        lines.append('- `%s` (%s, %s, %s): [%s] "%s"' % (cit.get('id'), cit.get('question_id'), cit.get('file'), locs, cit.get('match'), str(cit.get('quote', '')).replace('\n', ' ')))
    gaps = (result.get('library') or {}).get('gaps') or []
    lines += ['', '## Gaps and uncertainty', '']
    if gaps:
        for g in gaps:
            lines.append('- `%s`: %s (%s)' % (g.get('path'), g.get('code'), g.get('message')))
    else:
        lines.append('- no source gaps recorded')
    lines += ['', '## Limitations', '']
    for lim in result.get('limitations') or []:
        lines.append('- ' + lim)
    lines.append('')
    return '\n'.join(lines)


def _find_para_with_quote(paras, quote, paragraph_idx=None):
    if paragraph_idx is not None:
        for p in paras:
            if p.get('i') == paragraph_idx:
                return (p, 1) if quote in p.get('text', '') else (None, 0)
        return None, 0
    hits = [p for p in paras if quote in p.get('text', '')]
    if not hits:
        return None, 0
    return hits[0], len(hits)


def apply_overlay(result, scan, info, answers_payload):
    if isinstance(answers_payload, dict):
        answers_list = answers_payload.get('answers')
        if answers_list is None:
            answers_list = answers_payload.get('questions')
    elif isinstance(answers_payload, list):
        answers_list = answers_payload
    else:
        raise lq_io.LqError('answers file must be a JSON object with an "answers" list or a JSON list')
    if not isinstance(answers_list, list):
        raise lq_io.LqError('answers must be a list')
    rescan = {r['path']: r for r in scan['files']}
    paras_map = scan['paras']
    questions = result.get('questions') or []
    q_by_id = {q['id']: q for q in questions}
    cites = list(result.get('citations') or [])
    cite_by_id = {c['id']: c for c in cites}
    max_n = 0
    for c in cites:
        digits = ''.join(ch for ch in str(c['id']) if ch.isdigit())
        if digits:
            max_n = max(max_n, int(digits))
    cite_state = {'n': max_n}
    fake_index = {'files': rescan}
    new_cites = []
    warnings = []
    operations = list(result.get('operations') or [])
    steps = [o.get('step', 0) for o in operations if isinstance(o, dict) and isinstance(o.get('step'), int)]
    step = max(steps or [0])
    touched = []
    for a in answers_list:
        if not isinstance(a, dict):
            raise lq_io.LqError('each answer must be a JSON object')
        qid = a.get('id') or a.get('question_id')
        if qid not in q_by_id:
            raise lq_io.LqError('answer references unknown question id: ' + repr(qid))
        q = q_by_id[qid]
        status = a.get('status') or q.get('status')
        if status not in lq_verify.VALID_STATUSES:
            raise lq_io.LqError('invalid status for %s: %r' % (qid, status))
        claims_in = a.get('claims')
        if claims_in is None:
            claims_in = []
        if not isinstance(claims_in, list):
            raise lq_io.LqError('claims must be a list for ' + str(qid))
        new_claims = []
        new_qcites = []
        added_here = 0
        for k, cl in enumerate(claims_in, 1):
            if not isinstance(cl, dict):
                raise lq_io.LqError('claim must be an object for ' + str(qid))
            specs = cl.get('citations')
            if specs is None:
                specs = cl.get('sources') or []
            if not isinstance(specs, list) or not specs:
                raise lq_io.LqError('claim %d of %s has no citations' % (k, qid))
            claim_id = '%s-k%d' % (qid, k)
            claim_texts = []
            claim_cite_ids = []
            for sp in specs:
                if not isinstance(sp, dict):
                    raise lq_io.LqError('citation spec must be an object for ' + str(qid))
                ref = sp.get('citation_id') or sp.get('id')
                if ref:
                    existing = cite_by_id.get(ref)
                    if existing is None:
                        raise lq_io.LqError('unknown citation_id %r in %s' % (ref, qid))
                    if existing.get('question_id') != qid:
                        raise lq_io.LqError('citation %s belongs to another question (%s), not %s' % (ref, existing.get('question_id'), qid))
                    if sp.get('quote') is not None and sp.get('quote') != existing.get('quote'):
                        raise lq_io.LqError('citation %s quote differs from existing citation (%s)' % (ref, qid))
                    if ref not in claim_cite_ids:
                        claim_cite_ids.append(ref)
                    claim_texts.append(existing.get('quote', ''))
                    continue
                fpath = lq_io.clean_rel(sp.get('file') or sp.get('path'))
                quote = sp.get('quote')
                if not fpath or not isinstance(quote, str) or not quote:
                    raise lq_io.LqError('new citation needs file and non-empty quote (%s claim %d)' % (qid, k))
                rec = rescan.get(fpath)
                if rec is None:
                    raise lq_io.LqError('citation file not in library: %s (%s)' % (fpath, qid))
                if rec['permission'] == 'restricted':
                    raise lq_io.LqError('refusing to cite restricted file: ' + fpath)
                if not rec['searchable'] or rec['authority'] not in ('active', 'superseded', 'draft'):
                    raise lq_io.LqError('file is not a searchable document (authority=%s): %s' % (rec['authority'], fpath))
                paras = paras_map.get(fpath) or []
                loc = sp.get('locator') if isinstance(sp.get('locator'), dict) else {}
                pidx = loc.get('paragraph')
                para, nhits = _find_para_with_quote(paras, quote, pidx)
                if para is None:
                    raise lq_io.LqError('quote not found as exact substring in %s (%s claim %d)' % (fpath, qid, k))
                if nhits > 1:
                    warnings.append('overlay_quote_multiple_matches: %s: %s' % (qid, fpath))
                for lk in ('line_start', 'line_end', 'page', 'pointer', 'row', 'sheet'):
                    if loc.get(lk) is not None and para.get(lk) != loc.get(lk):
                        raise lq_io.LqError('locator %s mismatch for %s (%s)' % (lk, fpath, qid))
                text = para.get('text', '')
                cs = text.find(quote)
                ce = cs + len(quote)
                cand = {'p': {'para': para, 'file': fpath, 'authority': rec['authority']}, 'score': None}
                cite = lq_answer.make_citation(cite_state, qid, claim_id, fake_index, cand, None, (quote, cs, ce))
                cite_by_id[cite['id']] = cite
                new_cites.append(cite)
                added_here += 1
                claim_cite_ids.append(cite['id'])
                claim_texts.append(quote)
            ctext = cl.get('text')
            if not isinstance(ctext, str) or not ctext.strip():
                ctext = ' '.join(claim_texts)
            elif ctext not in claim_texts:
                raise lq_io.LqError('claim text is not one of its cited quotes (%s claim %d)' % (qid, k))
            claim = {'claim_id': claim_id, 'text': ctext, 'basis': 'overlay', 'file': cite_by_id[claim_cite_ids[0]]['file'], 'paragraph': cite_by_id[claim_cite_ids[0]]['locator'].get('paragraph'), 'citations': claim_cite_ids}
            if isinstance(cl.get('stance'), str):
                claim['stance'] = cl['stance']
            elif status == 'conflict':
                claim['stance'] = 'conflicting'
            new_claims.append(claim)
            for cid in claim_cite_ids:
                if cid not in new_qcites:
                    new_qcites.append(cid)
        old_conf = q.get('confidence')
        new_conf = a.get('confidence')
        if new_conf is None:
            new_conf = old_conf if (status == q.get('status') and isinstance(old_conf, (int, float))) else default_confidence(status)
        if not isinstance(new_conf, (int, float)) or isinstance(new_conf, bool) or new_conf < 0 or new_conf > 1:
            raise lq_io.LqError('confidence must be a number in [0, 1] for ' + str(qid))
        unc = a.get('uncertainties')
        if unc is None:
            unc = q.get('uncertainties') or []
        if not isinstance(unc, list):
            raise lq_io.LqError('uncertainties must be a list for ' + str(qid))
        for u in unc:
            if not isinstance(u, dict) or not u.get('code') or not u.get('message') or u.get('level') not in lq_verify.VALID_LEVELS:
                raise lq_io.LqError('invalid uncertainty entry for %s: %r' % (qid, str(u)[:80]))
        ans_text = a.get('answer')
        if not isinstance(ans_text, str) or not ans_text.strip():
            ans_text = lq_answer.render_answer(new_claims) if new_claims else str(q.get('answer') or '')
        if 'short_answer' in a:
            sa = a.get('short_answer')
        else:
            sa = q.get('short_answer') if status == q.get('status') else None
        if sa is not None and not isinstance(sa, str):
            raise lq_io.LqError('short_answer must be a string or null for ' + str(qid))
        hist = any(cite_by_id[cid].get('historical') for cid in new_qcites)
        q.update({'status': status, 'answer': ans_text, 'short_answer': sa, 'claims': new_claims, 'citations': new_qcites, 'confidence': new_conf, 'uncertainties': unc, 'historical': bool(hist), 'overlay_applied': True})
        q['evidence_summary'] = lq_answer.evidence_summary([cite_by_id[cid] for cid in new_qcites if cid in cite_by_id])
        if status != 'insufficient':
            q['missing_evidence'] = None
        step += 1
        operations.append({'step': step, 'action': 'apply_authored_answer', 'target': qid, 'result': status, 'detail': 'claims=%d; citations=%d; new_citations=%d' % (len(new_claims), len(new_qcites), added_here)})
        touched.append(qid)
    referenced = []
    for q in questions:
        for cid in q.get('citations') or []:
            if cid not in referenced:
                referenced.append(cid)
    ordered = [c for c in cites if c['id'] in referenced] + [c for c in new_cites if c['id'] in referenced]
    seen = set()
    final_cites = []
    for c in ordered:
        if c['id'] in seen:
            continue
        seen.add(c['id'])
        final_cites.append(c)
    result['citations'] = final_cites
    result['operations'] = operations
    for q in questions:
        qc = [c for c in final_cites if c['id'] in (q.get('citations') or [])]
        q['evidence_summary'] = lq_answer.evidence_summary(qc)
        if q.get('status') != 'insufficient':
            q['missing_evidence'] = None
    far = result.get('failures_and_recovery') or {}
    far['conflicts'] = [q['id'] for q in questions if q.get('status') == 'conflict']
    far['insufficient'] = [q['id'] for q in questions if q.get('status') == 'insufficient']
    result['failures_and_recovery'] = far
    run_log = result.setdefault('run_log', {})
    run_log['mode'] = 'auto+overlay' if 'auto' in str(run_log.get('mode', 'auto')) else 'overlay'
    run_log['overlay_questions'] = touched
    if warnings:
        run_log.setdefault('warnings', []).extend(warnings)
    result = _refresh_derived(result, scan, info)
    return result


def _scan(info):
    warnings = list(info.get('warnings') or [])
    scan = lq_library.scan_library(info['library_root'], info['entries'], info['meta_overrides'], info['aliases'], info['permissions'], warnings, info.get('notes') or [], info.get('skip_rel') or [])
    return scan, warnings


def _write_outputs(result, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    lq_io.write_json(str(outdir / 'result.json'), result)
    (outdir / 'report.md').write_text(render_report(result), encoding='utf8', newline='\n')


def cmd_inspect(args):
    info = lq_io.detect_case(args.case, library_override=args.library)
    out = {'case_id': info.get('case_id'), 'library_root_is_dir': Path(info['library_root']).is_dir(), 'listed_entries': len(info['entries']), 'meta_overrides': len(info['meta_overrides']), 'aliases': len(info['aliases']), 'permissions': len(info['permissions']), 'version_notes': len(info.get('notes') or []), 'searches': len(info.get('searches') or []), 'operation_requests': len(info.get('operation_requests') or []), 'questions': [q.get('id') for q in info['questions']], 'contract_required_fields': (info.get('contract') or {}).get('required_fields'), 'manifest_paths': info.get('manifest_paths'), 'warnings': info.get('warnings')}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_scan(args):
    info = lq_io.detect_case(args.case, library_override=args.library)
    scan, warnings = _scan(info)
    out = {'case_id': info.get('case_id'), 'counts': scan['counts'], 'file_types': scan['file_types'], 'metadata_fields': sorted(scan['metadata_fields'].keys()) if isinstance(scan['metadata_fields'], dict) else scan['metadata_fields'], 'duplicates': scan['duplicates'], 'aliases': scan['aliases'], 'version_groups': scan['version_groups'], 'admin_version_notes': scan['admin_version_notes'], 'gaps': scan['gaps'], 'failures': scan['failures'], 'files': [{'path': r['path'], 'role': r['role'], 'kind': r['kind'], 'size': r['size'], 'sha256': r['sha256'], 'hash_status': r['hash_status'], 'text_status': r['text_status'], 'permission': r['permission'], 'doc_group': r['doc_group'], 'version_label': r['version_label'], 'authority': r['authority'], 'version_state': r['version_state'], 'duplicate_of': r['duplicate_of'], 'alias_of': r['alias_of'], 'superseded_by': r['superseded_by']} for r in scan['files']], 'warnings': scan['warnings']}
    payload = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload + '\n', encoding='utf8', newline='\n')
    print(payload)
    return 0


def _resolve_case(raw):
    if raw:
        return Path(raw)
    # Absolute sandbox paths only apply on POSIX hosts; on Windows they would resolve onto the current drive root.
    cands = tuple(c for c in DEFAULT_CASE_CANDIDATES if os.name != 'nt' or not c.startswith('/'))
    for cand in cands:
        p = Path(cand)
        if p.is_file():
            return p
    if os.name != 'nt' and Path('/input').is_dir():
        return Path('/input/case.json')
    return Path('case.json')


def _resolve_out(raw):
    if raw:
        return Path(raw)
    if os.name != 'nt' and Path('/app').is_dir():
        return Path('/app/output')
    return Path('output')


def _read_raw_case(case_path):
    try:
        txt, _enc = lq_io.read_text_safe(str(case_path))
        raw = json.loads(txt)
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


def _empty_scan():
    return {'root': '.', 'files': [], 'paras': {}, 'duplicates': [], 'aliases': [], 'version_groups': [], 'admin_version_notes': [], 'metadata_sources': [], 'directories': [], 'file_types': {}, 'metadata_fields': [], 'provenance': {}, 'gaps': [], 'failures': [], 'warnings': [], 'counts': {'files': 0, 'searchable_files': 0, 'authoritative_files': 0, 'paragraphs': 0, 'directories': 0, 'duplicates': 0, 'aliases': 0, 'version_groups': 0, 'restricted_files': 0, 'gaps': 0, 'metadata_sources': 0, 'admin_version_notes': 0, 'metadata_fields': 0}}


def _honest_partial(case_path, exc=None, stage='in_progress'):
    # Structurally complete, conservative result written before and after the pipeline so result.json always exists and never overclaims.
    raw = _read_raw_case(case_path)
    cid, _ck = (lq_io.ci_get(raw, ('case_id', 'caseId', 'id', 'name')) if isinstance(raw, dict) else (None, None))
    if not isinstance(cid, str) or not cid.strip():
        try:
            cid = Path(case_path).stem
        except Exception:
            cid = 'case'
    cid = str(cid)
    scan = _empty_scan()
    counts = dict(scan['counts'])
    lib_out = {'root': '.', 'directories': [], 'files': [], 'duplicates': [], 'aliases': [], 'version_groups': [], 'admin_version_notes': [], 'metadata_sources': [], 'file_types': {}, 'metadata_fields': [], 'provenance': {}, 'gaps': [], 'counts': counts, 'warnings': []}
    code = 'run_in_progress'
    level = 'low'
    msg = 'the result file was written before the pipeline finished; rerun the skill to replace it with the complete result'
    err_text = None
    if exc is not None:
        level = 'high'
        if isinstance(exc, lq_io.LqError):
            code = 'input_error'
            detail = str(exc)
        elif isinstance(exc, (OSError, json.JSONDecodeError)):
            code = 'input_error'
            detail = '%s: %s' % (type(exc).__name__, exc)
        else:
            code = 'skill_internal_error'
            detail = '%s: %s' % (type(exc).__name__, exc)
        err_text = code + ': ' + detail[:400]
        msg = 'the pipeline did not finish (' + code + '); nothing was answered and no citation is claimed: ' + detail[:400]
    has_case = isinstance(raw, dict)
    status = ('partial' if has_case else 'blocked') if exc is not None else 'partial'
    items = [{'code': code, 'level': level, 'message': msg}]
    unc = {'overall_level': _overall_level(items), 'items': items, 'questions_with_uncertainty': []}
    verify = {'ok': False, 'errors': [err_text] if err_text else [], 'warnings': [] if err_text else [code], 'checks': []}
    run_log = {'tool': SKILL_NAME, 'schema_version': SCHEMA_VERSION, 'mode': 'auto', 'case_file': Path(case_path).name, 'question_count': 0, 'library_counts': counts, 'warnings': [], 'unfilled_contract_fields': [], 'requested_operations': [], 'limitations': list(LIMITATIONS), 'stage': stage, 'error': err_text, 'verify': verify}
    far = {'failures': [{'kind': code, 'message': msg}], 'recoveries': [], 'conflicts': [], 'insufficient': []}
    result = {'schema_version': SCHEMA_VERSION, 'skill': SKILL_NAME, 'case_id': cid, 'status': status, 'library': lib_out, 'questions': [], 'citations': [], 'operations': [{'step': 1, 'action': 'placeholder', 'target': Path(case_path).name, 'result': stage, 'detail': msg}], 'operation_requests': [], 'failures_and_recovery': far, 'uncertainty': unc, 'contract_coverage': {}, 'contract_fields': [], 'run_log': run_log, 'limitations': list(LIMITATIONS)}
    _refresh_derived(result, scan, {'searches': [], 'case_id': cid})
    req = []
    if has_case:
        try:
            cf_raw, _cfk = lq_io.ci_get(raw, list(lq_io.CONTRACT_KEYS))
            for f in (lq_io._norm_contract(cf_raw).get('required_fields') or []):
                if str(f) not in req:
                    req.append(str(f))
        except Exception:
            req = []
    unfilled = []
    for f in req:
        if lq_io.ci_get(result, [f])[0] is not None:
            result['contract_coverage'][f] = 'present'
            result['contract_fields'].append(f)
            continue
        if f not in result:
            result[f] = None
        result['contract_coverage'][f] = 'unfilled_placeholder'
        result['contract_fields'].append(f)
        unfilled.append(f)
    run_log['unfilled_contract_fields'] = unfilled
    result['summary']['status'] = result['status']
    return result


def cmd_run(args):
    outdir = _resolve_out(getattr(args, 'out', None))
    case_path = _resolve_case(getattr(args, 'case', None))
    try:
        _write_outputs(_honest_partial(case_path, None, 'in_progress'), outdir)
    except Exception:
        pass
    try:
        info = lq_io.detect_case(str(case_path), library_override=args.library)
        scan, warnings = _scan(info)
        questions = normalize_questions(info['questions'])
        answers = lq_answer.answer_questions(scan, questions)
        result = compose_result(info, scan, answers, case_name=case_path.stem, mode='auto')
        if args.answers:
            payload = lq_io.load_json_file(args.answers)
            result = apply_overlay(result, scan, info, payload)
    except (lq_io.LqError, OSError, json.JSONDecodeError) as exc:
        msg = str(exc) if isinstance(exc, lq_io.LqError) else '%s: %s' % (type(exc).__name__, exc)
        print('library-qa error: ' + msg, file=sys.stderr)
        try:
            _write_outputs(_honest_partial(case_path, exc, 'input_error'), outdir)
            print('library-qa: wrote an honest partial result.json to the output directory', file=sys.stderr)
        except Exception:
            pass
        return 2
    except Exception as exc:
        print('library-qa error: %s: %s' % (type(exc).__name__, exc), file=sys.stderr)
        try:
            _write_outputs(_honest_partial(case_path, exc, 'internal_error'), outdir)
            print('library-qa: wrote an honest partial result.json to the output directory', file=sys.stderr)
        except Exception:
            return 2
        return 0
    try:
        verify = lq_verify.verify_result(result, str(case_path), library_override=args.library)
    except Exception as exc:
        verify = {'ok': False, 'errors': ['verify_internal_error: %s: %s' % (type(exc).__name__, exc)], 'warnings': [], 'checks': []}
    result.setdefault('run_log', {})['verify'] = {'ok': bool(verify['ok']), 'errors': verify['errors'][:25], 'warnings': verify['warnings'][:25], 'checks': verify['checks']}
    if not verify['ok'] and result.get('status') == 'complete':
        if any(str(e).startswith('verify_internal_error') for e in verify['errors']):
            result['uncertainty']['items'].append({'code': 'verify_unavailable', 'level': 'medium', 'message': 'self verification could not finish; the result is kept but was not self-checked'})
        else:
            result['status'] = 'partial'
            result['uncertainty']['items'].append({'code': 'self_verify_failed', 'level': 'high', 'message': 'self verification reported errors; see run_log.verify'})
        result['uncertainty']['overall_level'] = _overall_level(result['uncertainty']['items'])
        if isinstance(result.get('summary'), dict):
            result['summary']['status'] = result['status']
    _write_outputs(result, outdir)
    summary = {'ok': bool(verify['ok']), 'status': result.get('status'), 'case_id': result.get('case_id'), 'questions': {q['id']: q['status'] for q in result['questions']}, 'citations': len(result['citations']), 'verify_errors': len(verify['errors']), 'verify_warnings': len(verify['warnings']), 'counts': result['library']['counts'], 'result_file': outdir.name + '/result.json'}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_overlay(args):
    case_path = Path(args.case)
    info = lq_io.detect_case(str(case_path), library_override=args.library)
    scan, warnings = _scan(info)
    result = lq_io.load_json_file(args.result)
    if not isinstance(result, dict):
        raise lq_io.LqError('result file must contain a JSON object')
    payload = lq_io.load_json_file(args.answers)
    result = apply_overlay(result, scan, info, payload)
    verify = lq_verify.verify_result(result, str(case_path), library_override=args.library)
    if not verify['ok']:
        print(json.dumps({'ok': False, 'errors': verify['errors'][:25], 'warnings': verify['warnings'][:10]}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    result.setdefault('run_log', {})['verify'] = {'ok': True, 'errors': [], 'warnings': verify['warnings'][:25], 'checks': verify['checks']}
    if args.out:
        _write_outputs(result, args.out)
    else:
        lq_io.write_json(args.result, result)
        sib = Path(args.result).with_name('report.md')
        if sib.is_file():
            sib.write_text(render_report(result), encoding='utf8', newline='\n')
    print(json.dumps({'ok': True, 'status': result.get('status'), 'questions': {q['id']: q['status'] for q in result.get('questions') or []}, 'citations': len(result.get('citations') or []), 'verify_warnings': len(verify['warnings'])}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    result = lq_io.load_json_file(args.result)
    rep = lq_verify.verify_result(result, args.case, library_override=args.library)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep['ok'] else 1


def cmd_bench(args):
    import lq_bench
    rep = lq_bench.run_bench(args.case, library_override=args.library, expected_path=args.expected, out_path=args.out)
    print(rep['markdown'])
    return 0 if rep.get('ok', True) else 1


def cmd_demo(args):
    sample = Path(args.sample) if args.sample else (Path(__file__).resolve().parents[1] / 'assets' / 'sample')
    import base64
    import shutil
    import tempfile
    tmp_root = Path(tempfile.mkdtemp(prefix='lq_demo_'))
    try:
        lib = tmp_root / 'library'
        shutil.copytree(sample / 'library', lib)
        for b64 in sorted(lib.rglob('*.b64')):
            raw = base64.b64decode(b64.read_text('utf8'))
            b64.with_suffix('').write_bytes(raw)
            b64.unlink()
        case_path = tmp_root / 'case.json'
        shutil.copyfile(sample / 'case.json', case_path)
        run_args = argparse.Namespace(case=str(case_path), library=None, out=args.out, answers=None)
        rc = cmd_run(run_args)
        if rc != 0:
            return rc
        import lq_bench
        rep = lq_bench.run_bench(str(case_path), library_override=None, expected_path=str(sample / 'expected.json'), out_path=None)
        print(rep['markdown'])
        return 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def build_parser():
    p = argparse.ArgumentParser(prog='lq.py', description='library-qa: source-linked question answering over a research library')
    sub = p.add_subparsers(dest='cmd')
    sp = sub.add_parser('inspect', help='summarize how a case file was interpreted')
    sp.add_argument('case')
    sp.add_argument('--library', default=None)
    sp.set_defaults(func=cmd_inspect)
    sp = sub.add_parser('scan', help='scan the library and print the inventory')
    sp.add_argument('case')
    sp.add_argument('--library', default=None)
    sp.add_argument('--out', default=None)
    sp.set_defaults(func=cmd_scan)
    sp = sub.add_parser('run', help='answer all questions and write result.json + report.md (default command)')
    sp.add_argument('case', nargs='?', default=None, help='case file; default: first existing of /input/case.json, input/case.json, case.json')
    sp.add_argument('--library', default=None)
    sp.add_argument('--out', default=None, help='output directory; default: /app/output when /app exists, else ./output')
    sp.add_argument('--answers', default=None)
    sp.set_defaults(func=cmd_run)
    sp = sub.add_parser('overlay', help='apply agent-authored answers and re-verify')
    sp.add_argument('case')
    sp.add_argument('--result', required=True)
    sp.add_argument('--answers', required=True)
    sp.add_argument('--library', default=None)
    sp.add_argument('--out', default=None)
    sp.set_defaults(func=cmd_overlay)
    sp = sub.add_parser('verify', help='self-verify a result.json')
    sp.add_argument('case')
    sp.add_argument('--result', required=True)
    sp.add_argument('--library', default=None)
    sp.set_defaults(func=cmd_verify)
    sp = sub.add_parser('bench', help='compare the skill with a naive baseline')
    sp.add_argument('case')
    sp.add_argument('--library', default=None)
    sp.add_argument('--expected', default=None)
    sp.add_argument('--out', default=None)
    sp.set_defaults(func=cmd_bench)
    sp = sub.add_parser('demo', help='run the bundled fictional sample end to end')
    sp.add_argument('--out', required=True)
    sp.add_argument('--sample', default=None)
    sp.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ['run']
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    if not getattr(args, 'func', None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except lq_io.LqError as exc:
        print('library-qa error: ' + str(exc), file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        print('library-qa error: %s: %s' % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print('library-qa error: %s: %s' % (type(exc).__name__, exc), file=sys.stderr)
        if getattr(args, 'cmd', None) == 'run':
            try:
                outdir = _resolve_out(getattr(args, 'out', None))
                case_path = _resolve_case(getattr(args, 'case', None))
                _write_outputs(_honest_partial(case_path, exc, 'unhandled_error'), outdir)
                print('library-qa: wrote an honest partial result.json after the error', file=sys.stderr)
                return 0
            except Exception:
                return 2
        return 2


if __name__ == '__main__':
    sys.exit(main())
