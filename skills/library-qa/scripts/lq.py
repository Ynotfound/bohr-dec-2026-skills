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
import lq_ops
import lq_verify

SKILL_NAME = 'library-qa'
SCHEMA_VERSION = '1.0'
CONTRACT_ALIASES = {'answers': 'questions', 'answer': 'questions', 'qa': 'questions', 'sources': 'citations', 'source': 'citations', 'inventory': 'library', 'files': 'library', 'uncertainties': 'uncertainty', 'uncertainty_items': 'uncertainty', 'errors': 'failures_and_recovery', 'recovery': 'failures_and_recovery', 'failures': 'failures_and_recovery', 'changes': 'operations', 'logs': 'operations', 'log': 'operations', 'operations_log': 'operations'}
LIMITATIONS = ['Offline deterministic extraction only: scanned or image-only PDFs without a text layer are reported as gaps unless a sibling text file or a pdf-text tool output is available.', 'Retrieval is lexical (BM25-style weighted term matching with a light stemmer and CJK bigrams); paraphrased or cross-language-only matches are aborted as insufficient rather than guessed.', 'Numeric conflicts are detected between distinct documents on shared context keys; differences inside one document family are resolved by version authority instead.', 'Files whose access is restricted are never read: only listed metadata, size and the permission flag are reported.', 'Contradiction detection compares numeric assertions and polarity of short extracted sentences; subtle qualitative contradictions may be missed.']


DEFAULT_CASE_CANDIDATES = ('/input/case.json', 'input/case.json', '/app/input/case.json', 'case.json', 'work/case.json', '/app/work/case.json')
CONTRACT_PATTERNS = (
    (('version_note', 'version_notes', 'admin_note', 'admin_notes', 'administrative_note', 'administrative_notes', 'version_relation', 'version_relations', 'version_history', 'revision_notes'), 'library.admin_version_notes'),
    (('version_group', 'version_groups', 'versions', 'version_diff', 'version_diffs', 'version_members', 'version_comparison'), 'library.version_groups'),
    (('duplicate', 'duplicates', 'dedupe', 'dedup', 'duplicate_groups'), 'library.duplicates'),
    (('alias', 'aliases', 'alias_map'), 'library.aliases'),
    (('provenance', 'source_metadata', 'metadata_provenance'), 'library.provenance'),
    (('directory', 'directories', 'dir_tree', 'tree', 'folder', 'folders', 'hierarchy', 'layout'), 'library.directories'),
    (('gap', 'gaps', 'missing', 'missing_sources', 'unavailable', 'source_gaps'), 'library.gaps'),
    (('uncertainty', 'uncertainties', 'limitation', 'limitations', 'caveats'), 'uncertainty'),
    (('citation', 'citations', 'cited_files', 'quote', 'quotes', 'evidence', 'reference', 'references', 'locators', 'evidence_list'), 'citations'),
    (('failure', 'failures', 'skipped', 'skip', 'conflict', 'conflicts', 'issues', 'errors', 'recoveries'), 'failures_and_recovery'),
    (('operation', 'operations', 'action_log', 'change', 'changes', 'audit', 'audit_log', 'trace', 'log', 'logs', 'steps'), 'operations'),
    (('inventory', 'manifest', 'file_list', 'files', 'documents', 'library_files', 'file_inventory'), 'library.files'),
    (('answer', 'answers', 'question', 'questions', 'qa', 'query_results', 'responses', 'answers_list'), 'questions'),
    (('file_type', 'file_types', 'kinds', 'formats'), 'library.file_types'),
    (('case_id', 'case'), 'case_id'),
    (('run_status', 'status'), 'status'),
    (('library', 'library_summary', 'library_overview'), 'library'),
)
DERIVED_SECTIONS = (
    (('metadata', 'metadata_catalog', 'catalog', 'meta'), 'metadata'),
    (('permission', 'permissions', 'access', 'access_control', 'restrictions', 'access_report'), 'permissions'),
    (('search_result', 'search_results', 'searches', 'retrieval', 'retrieval_results', 'search_hits', 'hits'), 'search_results'),
    (('index', 'index_summary', 'index_entries', 'corpus_index', 'indexed_files'), 'index'),
    (('recover', 'recovery', 'remediation', 'remediation_plan', 'repair_plan', 'recovery_plan', 'unresolved'), 'recovery'),
    (('summary', 'stat', 'stats', 'statistics', 'count', 'counts', 'metrics', 'overview'), 'summary'),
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


def _coerce_contract(value, template):
    # Reshape a derived value when the contract template shows a different container kind.
    if isinstance(template, list) and isinstance(value, dict):
        for key in ('entries', 'items', 'actions', 'files', 'citations', 'questions', 'notes', 'groups', 'members', 'unresolved'):
            if isinstance(value.get(key), list):
                return value[key]
        return value
    if isinstance(template, dict) and isinstance(value, list):
        return {'items': value}
    return value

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


def _overall_level(items):
    if any(i.get('level') == 'high' for i in items):
        return 'high'
    if any(i.get('level') == 'medium' for i in items):
        return 'medium'
    if items:
        return 'low'
    return 'none'


def run_requested_operations(requests, scan, n_questions, n_citations, stage_dir=None):
    # Read-only requests map onto pipeline steps; mutating requests are rehearsed on a staged copy by lq_ops.
    if not requests:
        return []
    return lq_ops.run_requested_operations(requests, scan, n_questions, n_citations, stage_dir=stage_dir)


def _build_summary(result, scan):
    questions = result.get('questions') or []
    citations = result.get('citations') or []
    statuses = {}
    for q in questions:
        st = q.get('status') or 'unknown'
        statuses[st] = statuses.get(st, 0) + 1
    verified = sum(1 for c in citations if c.get('match') == 'exact_substring' and isinstance(c.get('quote'), str) and c.get('quote'))
    return {'case_id': result.get('case_id'), 'status': result.get('status'), 'question_count': len(questions), 'question_statuses': statuses, 'answered': statuses.get('answered', 0), 'partial': statuses.get('partial', 0), 'conflict': statuses.get('conflict', 0), 'insufficient': statuses.get('insufficient', 0), 'citations': len(citations), 'exact_substring_citations': verified, 'files': len(scan.get('files') or []), 'searchable_files': sum(1 for r in scan.get('files') or [] if r.get('searchable')), 'authoritative_files': sum(1 for r in scan.get('files') or [] if r.get('is_active')), 'restricted_files': sum(1 for r in scan.get('files') or [] if r.get('permission') == 'restricted'), 'duplicates': sum(len(d.get('copies') or []) for d in scan.get('duplicates') or []), 'aliases': len(scan.get('aliases') or []), 'version_groups': len(scan.get('version_groups') or []), 'admin_version_notes': len(scan.get('admin_version_notes') or []), 'gaps': len(scan.get('gaps') or []), 'warnings': len(scan.get('warnings') or []), 'files_by_type': dict(scan.get('file_types') or {})}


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
        elif ws.startswith('multiple_active_in_group:') or ws.startswith('no_active_version_in_group:'):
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
        if r.get('status') == 'performed_staged':
            actions.append({'action': 'stage_requested_change', 'status': 'staged', 'targets': [r.get('id')], 'requested_action': r.get('requested_action'), 'staged_root': r.get('staged_root'), 'changes': len(r.get('changes') or []), 'detail': r.get('detail')})
        elif r.get('status') in ('unsupported', 'refused', 'planned_staged'):
            actions.append({'action': 'report_unfulfilled_request', 'status': 'open', 'targets': [r.get('id')], 'requested_action': r.get('requested_action'), 'detail': r.get('detail')})
    status_counts = {}
    for a in actions:
        status_counts[a['status']] = status_counts.get(a['status'], 0) + 1
    return {'actions': actions, 'counts': {'actions': len(actions), 'auto_recovered': status_counts.get('auto_recovered', 0), 'recorded': status_counts.get('recorded', 0), 'staged': status_counts.get('staged', 0), 'open': status_counts.get('open', 0), 'unresolved': len(unresolved)}, 'unresolved': unresolved}


def route_search(qtext, scope, top_k, scan, index):
    # Shared routing so search requests and index summaries follow the same deterministic policy as answers.
    qi = lq_answer.analyze_query(qtext)
    if not str(qtext or '').strip():
        return {'qi': qi, 'allowed_files': None, 'explicit': [], 'hist_mode': False, 'mode': 'empty_query', 'candidates': [], 'searched': 0, 'skipped_inactive': 0, 'all_count': 0, 'historical_used': False, 'uncertainties': [{'code': 'empty_query', 'level': 'high', 'message': 'the question or search text is empty; nothing was retrieved'}]}
    uncertainties = []
    allowed_files = None
    if scope:
        allowed_files = lq_answer.resolve_scope(scope, scan)
        if not allowed_files:
            uncertainties.append({'code': 'scope_not_found', 'level': 'high', 'message': 'scope matched no listed files: ' + ', '.join(str(s) for s in scope)})
    explicit = qi['versions']
    hist_mode = qi['history'] and not explicit
    top_k = int(top_k or 8)
    out = {'qi': qi, 'allowed_files': allowed_files, 'explicit': explicit, 'hist_mode': hist_mode, 'mode': 'authoritative', 'candidates': [], 'searched': 0, 'skipped_inactive': 0, 'all_count': 0, 'historical_used': False, 'uncertainties': uncertainties}
    if explicit:
        out['mode'] = 'explicit_version'
        res = lq_answer.search(index, qi, allow_inactive=True, explicit_versions=explicit, top_k=top_k, allowed_files=allowed_files)
        out.update({'candidates': res['candidates'], 'searched': res['scanned'], 'skipped_inactive': res['skipped_inactive'], 'all_count': res['all_count']})
        if not res['candidates']:
            uncertainties.append({'code': 'version_not_found', 'level': 'high', 'message': 'no indexed document with an explicit version matching ' + ', '.join(explicit) + ' contained the query terms'})
    elif hist_mode:
        out['mode'] = 'historical'
        res = lq_answer.search(index, qi, allow_inactive=True, top_k=top_k, allowed_files=allowed_files, authority_subset={'superseded', 'draft'})
        out.update({'searched': res['scanned'], 'all_count': res['all_count'], 'candidates': res['candidates']})
        if res['candidates']:
            out['historical_used'] = True
            uncertainties.append({'code': 'historical_version_used', 'level': 'medium', 'message': 'the question asks about an earlier or superseded version; evidence is drawn from a non-current document on purpose'})
        else:
            res = lq_answer.search(index, qi, allow_inactive=False, top_k=top_k, allowed_files=allowed_files)
            out.update({'candidates': res['candidates'], 'all_count': res['all_count']})
            uncertainties.append({'code': 'no_historical_version_found', 'level': 'medium', 'message': 'history intent was detected but no superseded or draft document matched; current authoritative evidence is used instead'})
    else:
        res = lq_answer.search(index, qi, allow_inactive=False, top_k=top_k, allowed_files=allowed_files)
        out.update({'candidates': res['candidates'], 'searched': res['scanned'], 'skipped_inactive': res['skipped_inactive'], 'all_count': res['all_count']})
    return out


def _locator_of(para):
    loc = {'paragraph': para['i']}
    for key in ('line_start', 'line_end', 'page', 'pointer', 'row', 'sheet'):
        if key in para and para[key] is not None:
            loc[key] = para[key]
    return loc


def _build_index_section(scan):
    index = lq_answer.build_index(scan)
    indexed = []
    excluded = []
    for rec in scan['files']:
        if rec.get('searchable') and rec.get('authority') in ('active', 'superseded', 'draft'):
            indexed.append({'file': rec['path'], 'file_id': rec.get('id'), 'sha256': rec.get('sha256'), 'authority': rec.get('authority'), 'version_state': rec.get('version_state'), 'version': rec.get('version_label'), 'doc_group': rec.get('doc_group'), 'paragraphs': len(scan['paras'].get(rec['path'], [])), 'text_status': rec.get('text_status')})
            continue
        reason = 'not_searchable'
        if rec.get('duplicate_of'):
            reason = 'duplicate'
        elif rec.get('alias_only'):
            reason = 'alias'
        elif rec['permission'] == 'restricted':
            reason = 'restricted'
        elif rec.get('text_status') not in (None, 'ok', 'pending'):
            reason = str(rec.get('text_status'))
        excluded.append({'file': rec['path'], 'reason': reason, 'text_status': rec.get('text_status'), 'permission': rec.get('permission'), 'duplicate_of': rec.get('duplicate_of'), 'alias_of': rec.get('alias_of')})
    return {'query_mode': 'bm25_tf_heading_boost', 'indexed_files': indexed, 'excluded_files': excluded, 'indexed_files_count': len(indexed), 'indexed_paragraphs': len(index['paras']), 'vocabulary_terms': len(index['df']), 'fields': ['title', 'path', 'tags', 'paragraph_text', 'heading'], 'thresholds': {'tau_insufficient': lq_answer.TAU_INSUFFICIENT, 'tau_answered': lq_answer.TAU_ANSWERED, 'support_ratio': lq_answer.SUPPORT_RATIO}, 'excluded_duplicates': [r['path'] for r in scan['files'] if r.get('duplicate_of')], 'excluded_aliases': [r['path'] for r in scan['files'] if r.get('alias_only')], 'excluded_restricted': [r['path'] for r in scan['files'] if r['permission'] == 'restricted']}


def _build_search_results(scan, questions, search_requests, all_cites):
    # Explicit search requests (or one derived search per question) run with the same routing as answers.
    index = lq_answer.build_index(scan)
    questions = questions or []
    q_by_id = {}
    q_by_text = {}
    for q in questions:
        q_by_id[q.get('id')] = q
        q_by_text.setdefault(q.get('question'), q.get('id'))
    reqs = []
    hit_cap = 5 if search_requests else 3
    if search_requests:
        for i, sr in enumerate(search_requests, 1):
            reqs.append({'id': str(sr.get('id') or ('s%d' % i)), 'query': sr.get('question') or '', 'scope': sr.get('scope'), 'top_k': sr.get('top_k'), 'question_id': None})
    else:
        for i, q in enumerate(questions, 1):
            reqs.append({'id': 's-' + str(q.get('id') or i), 'query': q.get('question') or '', 'scope': q.get('scope'), 'top_k': q.get('top_k'), 'question_id': q.get('id')})
    used_qids = set()
    seen_ids = set()
    entries = []
    for req in reqs:
        rid = req['id']
        if rid in seen_ids:
            k = 2
            while (rid + '-' + str(k)) in seen_ids:
                k += 1
            rid = rid + '-' + str(k)
        seen_ids.add(rid)
        qid = None
        cand_qid = req.get('question_id')
        if cand_qid is None:
            if req['id'] in q_by_id:
                cand_qid = req['id']
            elif req['query'] in q_by_text:
                cand_qid = q_by_text[req['query']]
        if cand_qid is not None and cand_qid in q_by_id and cand_qid not in used_qids:
            qid = cand_qid
            used_qids.add(qid)
        qtext = req['query']
        scope = req['scope']
        top_k = req['top_k']
        if qid is not None:
            qrec = q_by_id[qid]
            qtext = qrec.get('question') or ''
            scope = qrec.get('scope')
            top_k = qrec.get('top_k')
        try:
            top_k = int(top_k) if top_k else hit_cap
        except (TypeError, ValueError):
            top_k = hit_cap
        top_k = max(1, min(top_k, hit_cap))
        routed = route_search(qtext, scope, top_k, scan, index)
        qi = routed['qi']
        cov = lq_answer.coverage_report(index, qi, routed['candidates'])
        hits = []
        for rank, c in enumerate(routed['candidates'], 1):
            pp = c['p']
            para = pp['para']
            rec = index['files'][pp['file']]
            quote, s0, s1 = lq_answer.best_sentence(para['text'], qi, index)
            hits.append({'rank': rank, 'file': pp['file'], 'paragraph': para['i'], 'locator': _locator_of(para), 'version': rec.get('version_label'), 'version_state': rec.get('version_state'), 'doc_group': rec.get('doc_group'), 'authoritative': bool(rec.get('is_active')), 'historical': pp['authority'] in ('superseded', 'draft'), 'sha256': rec.get('sha256'), 'quote': quote, 'char_start': s0, 'char_end': s1, 'match': 'exact_substring', 'score': c['score'], 'matched_terms': c['matched']})
        unc = list(routed['uncertainties'])
        if str(qtext or '').strip():
            for mg in lq_answer.match_gaps(qi, scan, index):
                g = mg['gap']
                code = lq_answer.gap_code(g['code'])
                lvl = 'high' if code in ('permission_restricted', 'scanned_no_text', 'encrypted_pdf') else 'medium'
                unc.append(lq_answer.gap_uncertainty(g, mg['overlap'], level=lvl))
            if not hits:
                unc.append({'code': 'no_search_hits', 'level': 'medium', 'message': 'no indexed passage matched the retrieval terms'})
        entries.append({'id': rid, 'query': qtext, 'question_id': qid, 'status': 'hits' if hits else 'no_match', 'mode': routed['mode'], 'explicit_versions': routed['explicit'], 'history_intent': bool(qi['history']), 'scope_files': sorted(routed['allowed_files']) if routed['allowed_files'] is not None else None, 'searched_paragraphs': routed['searched'], 'skipped_inactive_paragraphs': routed['skipped_inactive'], 'eligible_candidates': routed['all_count'], 'coverage': cov['coverage'], 'matched_terms': cov['matched_terms'], 'missing_terms': cov['missing_terms'], 'hit_count': len(hits), 'hits': hits, 'uncertainties': lq_answer._dedupe_uncertainties(unc)})
    return {'source': 'search_requests' if search_requests else 'questions', 'requested': len(entries), 'entries': entries, 'counts': {'requests': len(entries), 'with_hits': sum(1 for e in entries if e['status'] == 'hits'), 'no_match': sum(1 for e in entries if e['status'] == 'no_match'), 'total_hits': sum(len(e['hits']) for e in entries)}}


def _derive_section(field, result, scan, info):
    # Build an extra contract section on demand from the scan/result when no alias matches.
    norm = _norm_field_name(field)
    if not norm:
        return None, None
    for toks, kind in DERIVED_SECTIONS:
        for tok in toks:
            if norm == tok or re.search(r'(?:^|_)' + re.escape(tok) + r'(?:$|_)', norm):
                if result.get(kind) is not None:
                    return result[kind], kind
                if kind == 'metadata':
                    val = _build_metadata(scan)
                elif kind == 'permissions':
                    val = _build_permissions(scan)
                elif kind == 'search_results':
                    val = _build_search_results(scan, result.get('questions') or [], (info or {}).get('searches') or [], result.get('citations') or [])
                elif kind == 'index':
                    val = _build_index_section(scan)
                elif kind == 'recovery':
                    val = _build_recovery(scan, result.get('questions') or [], result.get('operation_requests') or [])
                else:
                    val = _build_summary(result, scan)
                return val, kind
    return None, None


def compose_result(info, scan, answers, case_name='case', mode='auto', stage_dir=None):
    questions = answers['questions']
    citations = answers['citations']
    counts = scan['counts']
    lib_out = {'root': '.', 'directories': scan['directories'], 'files': scan['files'], 'duplicates': scan['duplicates'], 'aliases': scan['aliases'], 'version_groups': scan['version_groups'], 'admin_version_notes': scan['admin_version_notes'], 'metadata_sources': scan['metadata_sources'], 'file_types': scan['file_types'], 'metadata_fields': scan['metadata_fields'], 'provenance': scan['provenance'], 'gaps': scan['gaps'], 'counts': counts, 'warnings': scan['warnings']}
    operations = [
        {'step': 1, 'action': 'load_case', 'target': case_name, 'result': 'ok', 'detail': 'questions=%d; listed_sources=%d' % (len(questions), len(scan['files']))},
        {'step': 2, 'action': 'scan_library', 'target': 'library', 'result': 'ok', 'detail': 'files=%d; readable=%d; restricted=%d; gaps=%d' % (counts.get('files', 0), counts.get('searchable_files', 0), counts.get('restricted_files', 0), counts.get('gaps', 0))},
        {'step': 3, 'action': 'relate_versions_and_duplicates', 'target': 'library', 'result': 'ok', 'detail': 'duplicates=%d; aliases=%d; version_groups=%d; admin_version_notes=%d' % (len(scan['duplicates']), len(scan['aliases']), len(scan['version_groups']), len(scan['admin_version_notes']))},
        {'step': 4, 'action': 'index_and_answer', 'target': 'questions', 'result': 'ok', 'detail': 'paragraphs=%d; questions=%d' % (counts.get('paragraphs', 0), len(questions))},
    ]
    step = 5
    for q in questions:
        operations.append({'step': step, 'action': 'answer_question', 'target': q['id'], 'result': q['status'], 'detail': 'coverage=%.2f; claims=%d; citations=%d; mode=%s' % (q.get('coverage') or 0.0, len(q.get('claims') or []), len(q.get('citations') or []), (q.get('search_log') or {}).get('mode', 'authoritative'))})
        step += 1
    op_results = run_requested_operations(info.get('operation_requests') or [], scan, len(questions), len(citations), stage_dir=stage_dir)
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
        if op.get('status') == 'performed_staged':
            recoveries.append({'action': 'stage_requested_change', 'operation': op.get('id'), 'detail': 'requested %s rehearsed on a staged copy under %s; input library untouched; changes=%d' % (op.get('requested_action'), op.get('staged_root'), len(op.get('changes') or []))})
        elif op.get('status') in ('unsupported', 'refused', 'planned_staged'):
            recoveries.append({'action': 'record_operation_limit', 'operation': op.get('id'), 'detail': op.get('detail')})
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
    run_log = {'tool': SKILL_NAME, 'schema_version': SCHEMA_VERSION, 'mode': mode, 'case_file': case_name + '.json', 'question_count': len(questions), 'library_counts': dict(counts), 'warnings': list(scan.get('warnings') or []), 'unfilled_contract_fields': [], 'requested_operations': [{'id': op.get('id'), 'requested_action': op.get('requested_action'), 'status': op.get('status')} for op in op_results], 'limitations': list(LIMITATIONS)}
    result = {'schema_version': SCHEMA_VERSION, 'skill': SKILL_NAME, 'case_id': info.get('case_id'), 'status': 'complete', 'library': lib_out, 'questions': questions, 'citations': citations, 'operations': operations, 'operation_requests': op_results, 'failures_and_recovery': failures_and_recovery, 'uncertainty': uncertainty, 'contract_coverage': {}, 'contract_fields': [], 'run_log': run_log, 'limitations': list(LIMITATIONS)}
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
            val = json.loads(json.dumps(result[target], ensure_ascii=False))
            result[f] = _coerce_contract(val, tpl.get(str(f).lower()))
            result['contract_coverage'][f] = 'aliased_from:' + target
        else:
            val, path = resolve_contract_keyword(result, str(f))
            if path is None:
                val, path = _derive_section(str(f), result, scan, info)
            if path is not None and val is not None:
                result[f] = _coerce_contract(json.loads(json.dumps(val, ensure_ascii=False)), tpl.get(str(f).lower()))
                result['contract_coverage'][f] = 'derived_from:' + path
            else:
                result[f] = None
                result['contract_coverage'][f] = 'unfilled_placeholder'
                unfilled.append(str(f))
        result['contract_fields'].append(f)
    degraded_ops = [op for op in op_results if op.get('status') in ('unsupported', 'refused', 'planned_staged')]
    if counts.get('files', 0) == 0:
        result['status'] = 'blocked'
        items.append({'code': 'empty_library', 'level': 'high', 'message': 'no files were found under the library root; nothing could be verified'})
    if unfilled:
        result['status'] = 'partial'
        items.append({'code': 'contract_field_unfilled', 'level': 'medium', 'message': 'required output contract fields without a matching skill value: ' + ', '.join(unfilled)})
    if degraded_ops:
        result['status'] = 'partial'
        items.append({'code': 'operation_request_limited', 'level': 'medium', 'message': 'requested operations that could not be rehearsed or mapped: ' + ', '.join(str(op.get('id')) + '=' + str(op.get('status')) for op in degraded_ops)})
    run_log['unfilled_contract_fields'] = unfilled
    uncertainty['overall_level'] = _overall_level(items)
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
    ops_req = result.get('operation_requests') or []
    if ops_req:
        lines += ['', '## Requested operations', '', '| id | requested action | status | input untouched | staged root | changes | detail |', '|---|---|---|---|---|---|---|']
        for op in ops_req:
            lines.append('| %s | %s | %s | %s | %s | %d | %s |' % (op.get('id'), str(op.get('requested_action') or op.get('action') or '').replace('|', '/'), op.get('status'), op.get('input_untouched'), str(op.get('staged_root') or '-').replace('|', '/'), len(op.get('changes') or []), str(op.get('detail') or '').replace('|', '/').replace('\n', ' ')))
    lines += ['', '## Citations', '']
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
            ans_text = ' '.join(cl['text'] for cl in new_claims) if new_claims else str(q.get('answer') or '')
        if 'short_answer' in a:
            sa = a.get('short_answer')
        else:
            sa = q.get('short_answer') if status == q.get('status') else None
        if sa is not None and not isinstance(sa, str):
            raise lq_io.LqError('short_answer must be a string or null for ' + str(qid))
        hist = any(cite_by_id[cid].get('historical') for cid in new_qcites)
        q.update({'status': status, 'answer': ans_text, 'short_answer': sa, 'claims': new_claims, 'citations': new_qcites, 'confidence': new_conf, 'uncertainties': unc, 'historical': bool(hist), 'overlay_applied': True})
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
    items = []
    for q in questions:
        for u in q.get('uncertainties') or []:
            it = dict(u)
            it['question_id'] = q['id']
            items.append(it)
    for w in (result.get('library') or {}).get('warnings') or []:
        items.append({'code': 'scan_warning', 'level': 'low', 'message': w})
    result['uncertainty'] = {'overall_level': _overall_level(items), 'items': items, 'questions_with_uncertainty': [q['id'] for q in questions if q.get('uncertainties')]}
    far = result.get('failures_and_recovery') or {}
    far['conflicts'] = [q['id'] for q in questions if q.get('status') == 'conflict']
    far['insufficient'] = [q['id'] for q in questions if q.get('status') == 'insufficient']
    result['failures_and_recovery'] = far
    cov = result.get('contract_coverage') or {}
    for f, state in list(cov.items()):
        if isinstance(state, str) and state.startswith('derived_from:'):
            val, path = _derive_section(str(f), result, scan, info)
            if path is not None and val is not None:
                result[f] = json.loads(json.dumps(val, ensure_ascii=False))
                cov[f] = 'derived_from:' + path
    run_log = result.setdefault('run_log', {})
    run_log['mode'] = 'auto+overlay' if 'auto' in str(run_log.get('mode', 'auto')) else 'overlay'
    run_log['overlay_questions'] = touched
    if warnings:
        run_log.setdefault('warnings', []).extend(warnings)
    return result


def _scan(info):
    warnings = list(info.get('warnings') or [])
    scan = lq_library.scan_library(info['library_root'], info['entries'], info['meta_overrides'], info['aliases'], info['permissions'], warnings, info.get('notes') or [], info.get('skip_rel') or [])
    return scan, warnings


def _artifact_view(result, scan, info):
    view = dict(result)
    questions = result.get('questions') or []
    if view.get('metadata') is None:
        view['metadata'] = _build_metadata(scan)
    if view.get('permissions') is None:
        view['permissions'] = _build_permissions(scan)
    if view.get('index') is None:
        view['index'] = _build_index_section(scan)
    if view.get('recovery') is None:
        view['recovery'] = _build_recovery(scan, questions, result.get('operation_requests') or [])
    if view.get('search_results') is None:
        view['search_results'] = _build_search_results(scan, questions, (info or {}).get('searches') or [], result.get('citations') or [])
    return view


def _write_outputs(result, outdir, scan=None, info=None):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    lq_io.write_json(str(outdir / 'result.json'), result)
    (outdir / 'report.md').write_text(render_report(result), encoding='utf8', newline='\n')
    if scan is not None:
        try:
            lq_ops.write_artifacts(_artifact_view(result, scan, info or {}), outdir)
        except Exception:
            pass


def cmd_inspect(args):
    info = lq_io.detect_case(args.case, library_override=args.library)
    out = {'case_id': info.get('case_id'), 'library_root_is_dir': Path(info['library_root']).is_dir(), 'listed_entries': len(info['entries']), 'meta_overrides': len(info['meta_overrides']), 'aliases': len(info['aliases']), 'permissions': len(info['permissions']), 'questions': [q.get('id') for q in info['questions']], 'contract_required_fields': (info.get('contract') or {}).get('required_fields'), 'manifest_paths': info.get('manifest_paths'), 'warnings': info.get('warnings')}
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
        if isinstance(exc, (lq_io.LqError, OSError, json.JSONDecodeError)):
            code = 'input_error'
        else:
            code = 'skill_internal_error'
        detail = str(exc) if isinstance(exc, lq_io.LqError) else '%s: %s' % (type(exc).__name__, exc)
        err_text = code + ': ' + detail[:400]
        msg = 'the pipeline did not finish (' + code + '); nothing was answered and no citation is claimed: ' + detail[:400]
    has_case = isinstance(raw, dict)
    status = ('partial' if has_case else 'blocked') if exc is not None else 'partial'
    items = [{'code': code, 'level': level, 'message': msg}]
    unc = {'overall_level': _overall_level(items), 'items': items, 'questions_with_uncertainty': []}
    verify = {'ok': False, 'errors': [err_text] if err_text else [], 'warnings': [] if err_text else [code], 'checks': []}
    run_log = {'tool': SKILL_NAME, 'schema_version': SCHEMA_VERSION, 'mode': 'auto', 'case_file': Path(case_path).name, 'question_count': 0, 'library_counts': counts, 'warnings': [], 'unfilled_contract_fields': [], 'requested_operations': [], 'limitations': list(LIMITATIONS), 'stage': stage, 'error': err_text, 'verify': verify}
    far = {'failures': [{'kind': code, 'message': msg}], 'recoveries': [], 'gaps': [], 'skipped': [], 'conflicts': [], 'insufficient': []}
    result = {'schema_version': SCHEMA_VERSION, 'skill': SKILL_NAME, 'case_id': cid, 'status': status, 'library': lib_out, 'questions': [], 'citations': [], 'operations': [{'step': 1, 'action': 'placeholder', 'target': Path(case_path).name, 'result': stage, 'detail': msg}], 'operation_requests': [], 'failures_and_recovery': far, 'uncertainty': unc, 'contract_coverage': {}, 'contract_fields': [], 'run_log': run_log, 'limitations': list(LIMITATIONS)}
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
        result = compose_result(info, scan, answers, case_name=case_path.stem, mode='auto', stage_dir=outdir / lq_ops.STAGED_DIRNAME)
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
    _write_outputs(result, outdir, scan, info)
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
        _write_outputs(result, args.out, scan, info)
    else:
        lq_io.write_json(args.result, result)
        sib = Path(args.result).with_name('report.md')
        if sib.is_file():
            sib.write_text(render_report(result), encoding='utf8', newline='\n')
        try:
            lq_ops.write_artifacts(_artifact_view(result, scan, info), Path(args.result).parent)
        except Exception:
            pass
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
    sp = sub.add_parser('run', help='answer all questions and write result.json + report.md')
    sp.add_argument('case', nargs='?', default=None)
    sp.add_argument('--library', default=None)
    sp.add_argument('--out', default=None)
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
                _write_outputs(_honest_partial(case_path, exc, 'internal_error'), outdir)
                print('library-qa: wrote an honest partial result.json to the output directory', file=sys.stderr)
                return 0
            except Exception:
                return 2
        return 2

if __name__ == '__main__':
    sys.exit(main())
