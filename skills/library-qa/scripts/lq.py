'''Command line entry point for the library-qa skill (Python 3.10+ stdlib only).'''
import argparse
import json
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


def compose_result(info, scan, answers, case_name='case', mode='auto'):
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
    run_log = {'tool': SKILL_NAME, 'schema_version': SCHEMA_VERSION, 'mode': mode, 'case_file': case_name + '.json', 'question_count': len(questions), 'library_counts': dict(counts), 'warnings': list(scan.get('warnings') or []), 'unfilled_contract_fields': [], 'limitations': list(LIMITATIONS)}
    result = {'schema_version': SCHEMA_VERSION, 'skill': SKILL_NAME, 'case_id': info.get('case_id'), 'status': 'complete', 'library': lib_out, 'questions': questions, 'citations': citations, 'operations': operations, 'failures_and_recovery': failures_and_recovery, 'uncertainty': uncertainty, 'contract_coverage': {}, 'contract_fields': [], 'run_log': run_log, 'limitations': list(LIMITATIONS)}
    req = (info.get('contract') or {}).get('required_fields') or []
    unfilled = []
    for f in req:
        if lq_io.ci_get(result, [str(f)])[0] is not None:
            result['contract_coverage'][f] = 'present'
            result['contract_fields'].append(f)
            continue
        target = CONTRACT_ALIASES.get(str(f).lower())
        if target and result.get(target) is not None:
            result[f] = json.loads(json.dumps(result[target], ensure_ascii=False))
            result['contract_coverage'][f] = 'aliased_from:' + target
        else:
            result[f] = None
            result['contract_coverage'][f] = 'unfilled_placeholder'
            unfilled.append(str(f))
        result['contract_fields'].append(f)
    if counts.get('files', 0) == 0:
        result['status'] = 'blocked'
        items.append({'code': 'empty_library', 'level': 'high', 'message': 'no files were found under the library root; nothing could be verified'})
    if unfilled:
        result['status'] = 'partial'
        items.append({'code': 'contract_field_unfilled', 'level': 'medium', 'message': 'required output contract fields without a matching skill value: ' + ', '.join(unfilled)})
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
    run_log = result.setdefault('run_log', {})
    run_log['mode'] = 'auto+overlay' if 'auto' in str(run_log.get('mode', 'auto')) else 'overlay'
    run_log['overlay_questions'] = touched
    if warnings:
        run_log.setdefault('warnings', []).extend(warnings)
    return result


def _scan(info):
    warnings = list(info.get('warnings') or [])
    scan = lq_library.scan_library(info['library_root'], info['entries'], info['meta_overrides'], info['aliases'], info['permissions'], warnings)
    return scan, warnings


def _write_outputs(result, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    lq_io.write_json(str(outdir / 'result.json'), result)
    (outdir / 'report.md').write_text(render_report(result), encoding='utf8', newline='\n')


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


def cmd_run(args):
    case_path = Path(args.case)
    info = lq_io.detect_case(str(case_path), library_override=args.library)
    scan, warnings = _scan(info)
    questions = normalize_questions(info['questions'])
    answers = lq_answer.answer_questions(scan, questions)
    result = compose_result(info, scan, answers, case_name=case_path.stem, mode='auto')
    if args.answers:
        payload = lq_io.load_json_file(args.answers)
        result = apply_overlay(result, scan, info, payload)
    verify = lq_verify.verify_result(result, str(case_path), library_override=args.library)
    result['run_log']['verify'] = {'ok': verify['ok'], 'errors': verify['errors'][:25], 'warnings': verify['warnings'][:25], 'checks': verify['checks']}
    if not verify['ok'] and result.get('status') == 'complete':
        result['status'] = 'partial'
        result['uncertainty']['items'].append({'code': 'self_verify_failed', 'level': 'high', 'message': 'self verification reported errors; see run_log.verify'})
        result['uncertainty']['overall_level'] = _overall_level(result['uncertainty']['items'])
    _write_outputs(result, args.out)
    summary = {'ok': verify['ok'], 'status': result.get('status'), 'case_id': result.get('case_id'), 'questions': {q['id']: q['status'] for q in result['questions']}, 'citations': len(result['citations']), 'verify_errors': len(verify['errors']), 'verify_warnings': len(verify['warnings']), 'counts': result['library']['counts']}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if verify['ok'] else 1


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
    sp = sub.add_parser('run', help='answer all questions and write result.json + report.md')
    sp.add_argument('case')
    sp.add_argument('--library', default=None)
    sp.add_argument('--out', required=True)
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
    parser = build_parser()
    args = parser.parse_args(argv)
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


if __name__ == '__main__':
    sys.exit(main())
