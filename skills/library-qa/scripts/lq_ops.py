'''Staged operation rehearsal and side artifacts for the library-qa skill.

Input library files are never modified. Mutating operation requests are
rehearsed on a staged copy under the output directory, every change is
recorded with SHA-256 digests, and the staged copy can be inspected or
discarded without touching the input library.
'''
import hashlib
import json
import re
import shutil
from pathlib import Path

import lq_io

STAGED_DIRNAME = 'recovered_library'
ARTIFACT_FILES = ('inventory.json', 'catalog.json', 'index.json', 'answers.json', 'recovery_plan.json')
MAX_STAGE_FILES = 400
MAX_STAGE_FILE_BYTES = 8 * 1024 * 1024
MAX_STAGE_TOTAL_BYTES = 64 * 1024 * 1024
TEXT_MERGE_EXT = ('.md', '.txt', '.csv', '.tsv', '.json')
MAX_MERGE_BYTES = 512 * 1024

RESULT_KEY_ORDER = ('schema_version', 'skill', 'case_id', 'status', 'summary', 'contract_coverage', 'contract_fields', 'questions', 'citations', 'uncertainty', 'operations', 'operation_requests', 'failures_and_recovery', 'recovery', 'search_results', 'index', 'metadata', 'permissions', 'library', 'run_log', 'limitations')

REQUESTED_OP_STEPS = {'scan': 'scan_library', 'scan_library': 'scan_library', 'inventory': 'scan_library', 'manifest': 'scan_library', 'relate': 'relate_versions_and_duplicates', 'dedupe': 'relate_versions_and_duplicates', 'deduplicate': 'relate_versions_and_duplicates', 'versions': 'relate_versions_and_duplicates', 'version_diff': 'relate_versions_and_duplicates', 'diff': 'relate_versions_and_duplicates', 'relate_versions_and_duplicates': 'relate_versions_and_duplicates', 'index': 'build_index', 'reindex': 'build_index', 'build_index': 'build_index', 'index_library': 'build_index', 'answer': 'answer_questions', 'answer_questions': 'answer_questions', 'search': 'answer_questions', 'retrieve': 'answer_questions', 'qa': 'answer_questions', 'query': 'answer_questions', 'recover': 'plan_recovery', 'recovery': 'plan_recovery', 'plan_recovery': 'plan_recovery', 'repair': 'plan_recovery', 'resolve_aliases': 'plan_recovery', 'verify': 'self_verify', 'validate': 'self_verify', 'self_verify': 'self_verify', 'audit': 'self_verify'}
OP_KEYWORD_MAP = (
    (('recover', 'recovery', 'repair', 'remediat', 'restore', 'fix'), 'plan_recovery'),
    (('verif', 'valid', 'audit'), 'self_verify'),
    (('dedup', 'duplicat', 'alias', 'version', 'supersed', 'diff'), 'relate_versions_and_duplicates'),
    (('answer', 'question', 'query', 'qa', 'search', 'retriev', 'ask', 'find', 'lookup', 'rank'), 'answer_questions'),
    (('index', 'corpus'), 'build_index'),
    (('scan', 'inventory', 'list', 'manifest', 'enumerate', 'walk'), 'scan_library'),
)

DELETE_VERBS = ('delete', 'remove', 'purge', 'erase', 'drop', 'wipe', 'truncate', 'destroy', 'discard', 'unlink')
RENAME_VERBS = ('rename', 'relabel', 'retitle')
MOVE_VERBS = ('move', 'relocate', 'reorganize', 'reorganise')
MERGE_VERBS = ('merge', 'dedupe', 'deduplicate', 'consolidate', 'combine')
ARCHIVE_VERBS = ('archive', 'compress', 'zip')
COPY_VERBS = ('copy', 'backup', 'snapshot')
REPAIR_VERBS = ('repair', 'restore', 'recover', 'fix', 'remediate', 'salvage')
MODIFY_VERBS = ('overwrite', 'modify', 'edit', 'patch', 'replace', 'annotate', 'correct', 'rewrite', 'update', 'append', 'insert', 'write', 'create', 'touch', 'add')
OUTPUT_VERBS = ('write', 'build', 'rebuild', 'reindex', 'create', 'generate', 'produce', 'render', 'export', 'save', 'update', 'refresh', 'summar', 'compile', 'emit', 'make', 'prepare', 'log', 'record', 'answer', 'search', 'scan', 'relate', 'verify', 'valid', 'audit', 'plan', 'index', 'recover', 'repair', 'fix', 'resolve', 'list', 'enumerate')
ARTIFACT_NOUNS = ('index', 'report', 'inventory', 'catalog', 'manifest', 'summary', 'export', 'answer', 'question', 'search', 'recovery', 'audit', 'verif', 'valid', 'log', 'list', 'relation', 'version', 'duplicate', 'alias', 'metadata', 'permission', 'coverage', 'result', 'overview', 'stats', 'statistic')
HARD_MUTATION = DELETE_VERBS + RENAME_VERBS + MOVE_VERBS + ('overwrite',)
ARTIFACT_STEPS = (
    (('index', 'reindex', 'corpus'), 'build_index', 'index.json'),
    (('answer', 'question', 'search', 'retriev'), 'answer_questions', 'answers.json'),
    (('report',), 'write_artifacts', 'report.md'),
    (('inventory', 'manifest'), 'write_artifacts', 'inventory.json'),
    (('catalog', 'metadata', 'permission'), 'write_artifacts', 'catalog.json'),
    (('recovery', 'repair', 'recover'), 'plan_recovery', 'recovery_plan.json'),
    (('verif', 'valid', 'audit'), 'self_verify', 'report.md'),
    (('relation', 'version', 'duplicate', 'alias', 'dedup'), 'relate_versions_and_duplicates', 'inventory.json'),
    (('list', 'scan', 'enumerate'), 'scan_library', 'inventory.json'),
    (('summar', 'stats', 'statistic', 'overview', 'export', 'log'), 'write_artifacts', 'result.json'),
)


def _norm_action(action):
    return re.sub(r'[^a-z0-9]+', '_', str(action or '').lower()).strip('_')


def classify(action):
    # Output-artifact requests and staged mutation kinds; None means "map as a read-only step".
    a = _norm_action(action)
    if not a:
        return None
    words = set(a.split('_'))

    def hit(group):
        return any((w in words) or (len(w) >= 5 and w in a) for w in group)

    if hit(HARD_MUTATION):
        for kind, group in (('rename', RENAME_VERBS), ('delete', DELETE_VERBS), ('move', MOVE_VERBS)):
            if hit(group):
                return kind
        return 'modify'
    if hit(MERGE_VERBS):
        return 'merge'
    has_artifact_noun = any(n in a for n in ARTIFACT_NOUNS)
    if has_artifact_noun and hit(OUTPUT_VERBS):
        return 'artifact'
    for kind, group in (('archive', ARCHIVE_VERBS), ('copy', COPY_VERBS), ('repair', REPAIR_VERBS), ('modify', MODIFY_VERBS)):
        if hit(group):
            if has_artifact_noun and kind == 'repair':
                return 'artifact'
            return kind
    return None


def _artifact_target(action):
    a = _norm_action(action)
    for words, step, artifact in ARTIFACT_STEPS:
        if any(w in a for w in words):
            return step, artifact
    return 'write_artifacts', 'result.json'


def request_targets(op):
    toks = []
    tgt = op.get('target')
    if isinstance(tgt, str):
        toks.append(tgt)
    elif isinstance(tgt, (list, tuple)):
        toks.extend(x for x in tgt if isinstance(x, str))
    params = op.get('params') if isinstance(op.get('params'), dict) else {}
    for key in ('paths', 'files', 'file', 'path', 'targets', 'source', 'sources', 'from'):
        v = params.get(key)
        if isinstance(v, str):
            toks.append(v)
        elif isinstance(v, (list, tuple)):
            toks.extend(x for x in v if isinstance(x, str))
    out = []
    for t in toks:
        s = str(t).strip()
        if s and s not in out:
            out.append(s)
    return out


def resolve_targets(tokens, files):
    # Exact library-relative path, then unique case-insensitive suffix or basename match.
    out = []
    for tok in tokens:
        s = str(tok or '').strip().replace('\\', '/')
        while s.startswith('./'):
            s = s[2:]
        s = s.strip('/')
        if not s:
            continue
        if s in files:
            if s not in out:
                out.append(s)
            continue
        low = s.lower()
        hits = [p for p in files if p.lower() == low or p.lower().endswith('/' + low) or p.rsplit('/', 1)[-1].lower() == low]
        if len(hits) == 1 and hits[0] not in out:
            out.append(hits[0])
    return out


def semantic_targets(tokens, scan):
    # Request targets such as "duplicates", "aliases" or "old_versions" resolve to file groups.
    out = []
    for tok in tokens:
        s = str(tok or '').strip().lower()
        if not s:
            continue
        if 'duplicate' in s or 'dedup' in s or s in ('dups', 'dupes', 'copy', 'copies'):
            for r in scan['files']:
                if r.get('duplicate_of') or r.get('authority') == 'duplicate':
                    out.append(r['path'])
        elif 'alias' in s or 'redirect' in s:
            for r in scan['files']:
                if r.get('alias_of') or r.get('authority') == 'alias':
                    out.append(r['path'])
        elif any(w in s for w in ('superseded', 'old', 'historical', 'stale', 'obsolete', 'deprecated', 'archive', 'version')):
            for r in scan['files']:
                if r.get('authority') == 'superseded' or r.get('version_state') in ('superseded', 'archived'):
                    out.append(r['path'])
    seen = []
    for p in out:
        if p not in seen:
            seen.append(p)
    return seen


def _dest_from_params(params):
    for key in ('to', 'new_path', 'new_name', 'destination', 'dest', 'new', 'target_name', 'rename_to', 'dir', 'directory', 'folder', 'target_dir'):
        v = params.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip().replace('\\', '/')
    return None


def _safe_stage_rel(dest, source_rel, directory=False):
    d = str(dest or '').strip().strip('/')
    if not d or ':' in d or '..' in d.split('/'):
        return None
    if directory or d.endswith('/'):
        return d.rstrip('/') + '/' + source_rel.rsplit('/', 1)[-1]
    if '/' not in d:
        parent = source_rel.rsplit('/', 1)[0] if '/' in source_rel else ''
        return (parent + '/' if parent else '') + d
    return d


class Stage:
    '''Lazy staged copy of the library under the output directory (restricted files are never copied).'''

    def __init__(self, scan, stage_dir):
        self.scan = scan
        self.root = Path(scan['root'])
        self.stage_dir = Path(stage_dir)
        self.files = {r['path']: r for r in scan['files']}
        self.ready = False
        self.staged = []
        self.skipped = []
        self.pending = []
        self.total_bytes = 0

    def ensure(self):
        if self.ready:
            return
        self.ready = True
        if self.stage_dir.exists():
            shutil.rmtree(self.stage_dir, ignore_errors=True)
        self.stage_dir.mkdir(parents=True, exist_ok=True)
        for rel in sorted(self.files):
            rec = self.files[rel]
            if rec.get('permission') == 'restricted':
                self.skipped.append({'path': rel, 'reason': 'permission_restricted'})
                continue
            if not rec.get('readable') or rec.get('hash_status') != 'computed':
                self.skipped.append({'path': rel, 'reason': rec.get('text_status') or 'unreadable'})
                continue
            size = rec.get('size') or 0
            if size > MAX_STAGE_FILE_BYTES:
                self.skipped.append({'path': rel, 'reason': 'too_large'})
                continue
            if len(self.staged) >= MAX_STAGE_FILES or self.total_bytes + size > MAX_STAGE_TOTAL_BYTES:
                self.skipped.append({'path': rel, 'reason': 'stage_budget_exceeded'})
                continue
            dst = self.stage_dir / rel
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.root / rel, dst)
            except OSError as exc:
                self.skipped.append({'path': rel, 'reason': 'copy_failed: ' + type(exc).__name__})
                continue
            self.staged.append(rel)
            self.total_bytes += size

    def in_stage(self, rel):
        return rel in self.staged and (self.stage_dir / rel).is_file()

    def remove(self, rel, change, **extra):
        p = self.stage_dir / rel
        if not p.is_file():
            return None
        try:
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            p.unlink()
        except OSError:
            return None
        if rel in self.staged:
            self.staged.remove(rel)
        rec = {'change': change, 'path': rel, 'sha256': digest}
        rec.update(extra)
        return rec

    def apply(self, kind, op):
        # Rehearse one mutating request on the staged copy; return the list of change records.
        self.ensure()
        params = op.get('params') if isinstance(op.get('params'), dict) else {}
        toks = request_targets(op)
        known = dict(self.files)
        for s in self.staged:
            known.setdefault(s, {'path': s})
        targets = resolve_targets(toks, known)
        changes = []
        if kind == 'delete':
            for rel in (targets or semantic_targets(toks, self.scan)):
                ch = self.remove(rel, 'staged_delete')
                if ch:
                    changes.append(ch)
        elif kind == 'rename':
            dest = _dest_from_params(params)
            for rel in targets:
                if not dest or not self.in_stage(rel):
                    break
                new_rel = _safe_stage_rel(dest, rel, directory=False)
                if not new_rel or new_rel == rel or new_rel in self.files:
                    break
                dst = self.stage_dir / new_rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    (self.stage_dir / rel).rename(dst)
                except OSError:
                    break
                if rel in self.staged:
                    self.staged.remove(rel)
                self.staged.append(new_rel)
                changes.append({'change': 'staged_rename', 'from': rel, 'to': new_rel, 'sha256': self.files.get(rel, {}).get('sha256')})
        elif kind == 'move':
            dest = _dest_from_params(params)
            pool = targets or semantic_targets(toks, self.scan)
            if dest:
                as_dir = len(pool) != 1 or '.' not in dest.rstrip('/').rsplit('/', 1)[-1]
                for rel in pool:
                    if not self.in_stage(rel):
                        continue
                    new_rel = _safe_stage_rel(dest, rel, directory=as_dir)
                    if not new_rel or new_rel == rel:
                        continue
                    dst = self.stage_dir / new_rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        (self.stage_dir / rel).rename(dst)
                    except OSError:
                        continue
                    if rel in self.staged:
                        self.staged.remove(rel)
                    self.staged.append(new_rel)
                    changes.append({'change': 'staged_move', 'from': rel, 'to': new_rel, 'sha256': self.files.get(rel, {}).get('sha256')})
        elif kind == 'copy':
            dest = _dest_from_params(params) or '_backup'
            for rel in (targets or semantic_targets(toks, self.scan)):
                if not self.in_stage(rel):
                    continue
                new_rel = dest.strip().strip('/').rstrip('/') + '/' + rel
                if '..' in new_rel.split('/') or ':' in new_rel or new_rel == rel:
                    continue
                dst = self.stage_dir / new_rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copyfile(self.stage_dir / rel, dst)
                except OSError:
                    continue
                if new_rel not in self.staged:
                    self.staged.append(new_rel)
                changes.append({'change': 'staged_copy', 'from': rel, 'to': new_rel, 'sha256': self.files.get(rel, {}).get('sha256')})
        elif kind in ('merge', 'repair'):
            alias_rows = []
            for a in self.scan.get('aliases') or []:
                al, tg = a.get('alias'), a.get('target')
                if not al or not tg:
                    continue
                alias_rows.append({'alias': al, 'target': tg, 'hash_match': a.get('hash_match'), 'evidence': a.get('evidence')})
                if kind == 'repair' and self.in_stage(al) and self.in_stage(tg):
                    try:
                        shutil.copyfile(self.stage_dir / tg, self.stage_dir / al)
                    except OSError:
                        continue
                    changes.append({'change': 'staged_repair_alias', 'path': al, 'canonical': tg, 'sha256': self.files[tg].get('sha256')})
            dup_pool = [p for p in (targets or semantic_targets(toks, self.scan) or semantic_targets(['duplicates'], self.scan)) if self.files.get(p, {}).get('duplicate_of') or self.files.get(p, {}).get('authority') == 'duplicate']
            remap = []
            for rel in dup_pool:
                canon = self.files[rel].get('duplicate_of')
                if self.in_stage(rel) and canon and self.in_stage(canon):
                    ch = self.remove(rel, 'staged_remove_duplicate', canonical=canon)
                    if ch:
                        changes.append(ch)
                        remap.append({'removed': rel, 'canonical': canon})
            if remap or alias_rows:
                map_rel = '_recovery/alias_map.json'
                mp = self.stage_dir / map_rel
                mp.parent.mkdir(parents=True, exist_ok=True)
                payload = {'note': 'staged copy only; the input library was not modified', 'removed_duplicates': remap, 'aliases': alias_rows}
                mp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf8', newline='\n')
                changes.append({'change': 'staged_write_mapping', 'path': map_rel, 'entries': len(remap) + len(alias_rows)})
            if kind == 'merge' and len(targets) >= 2:
                merged = self._text_merge(targets)
                if merged is not None:
                    changes.append({'change': 'staged_merge', 'path': merged[0], 'sources': list(targets), 'sha256': merged[1], 'bytes': merged[2]})
        elif kind == 'modify':
            self.pending.append({'id': op.get('id'), 'requested_action': op.get('requested_action'), 'target': op.get('target'), 'params': params, 'note': 'no replacement content was supplied in the request; the edit is queued for manual review on the staged copy'})
            rel = '_recovery/pending_edits.json'
            p = self.stage_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({'note': 'staged copy only; the input library was not modified', 'pending_edits': self.pending}, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf8', newline='\n')
            changes.append({'change': 'staged_queue_edit', 'path': rel, 'entries': len(self.pending)})
        return changes

    def _text_merge(self, targets):
        parts = []
        total = 0
        for rel in targets:
            if not self.in_stage(rel) or rel.rsplit('.', 1)[-1].lower() not in [e.lstrip('.') for e in TEXT_MERGE_EXT] or '.' not in rel:
                return None
            try:
                data = (self.stage_dir / rel).read_bytes()
            except OSError:
                return None
            total += len(data)
            if total > MAX_MERGE_BYTES:
                return None
            parts.append((rel, data.decode('utf8', errors='replace')))
        if len(parts) < 2:
            return None
        body = '\n\n'.join('<!-- merged from %s -->\n%s' % (rel, text.rstrip('\n')) for rel, text in parts) + '\n'
        first = targets[0]
        parent = first.rsplit('/', 1)[0] if '/' in first else ''
        new_rel = (parent + '/' if parent else '') + 'merged-' + first.rsplit('/', 1)[-1]
        dst = self.stage_dir / new_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(body, encoding='utf8', newline='\n')
        if new_rel not in self.staged:
            self.staged.append(new_rel)
        raw = body.encode('utf8')
        return new_rel, hashlib.sha256(raw).hexdigest(), len(raw)


def run_requested_operations(requests, scan, n_questions, n_citations, stage_dir=None):
    # Read-only requests map onto pipeline steps; mutating requests are rehearsed on a staged copy; the rest is reported.
    out = []
    counts = scan.get('counts') or {}
    stage = Stage(scan, stage_dir) if stage_dir else None
    for i, req in enumerate(requests or [], 1):
        if not isinstance(req, dict):
            continue
        act = str(req.get('action') or '').strip().lower()
        rid = str(req.get('id') or ('op%d' % i))
        rec = {'id': rid, 'requested_action': act, 'target': req.get('target'), 'params': req.get('params') or {}, 'source': req.get('source'), 'mapped_step': None, 'status': 'unsupported', 'detail': ''}
        kind = classify(act)
        if kind == 'artifact':
            step, artifact = _artifact_target(act)
            rec['mapped_step'] = step
            rec['artifact'] = artifact
            rec['status'] = 'performed'
            rec['detail'] = 'derived output refreshed by this run; see ' + artifact
            out.append(rec)
            continue
        if kind is not None:
            rec['mapped_step'] = 'stage_' + kind
            rec['input_untouched'] = True
            if stage is None:
                rec['status'] = 'planned_staged'
                rec['detail'] = 'mutating requests are never applied to the input library; a staged copy is created when an output directory is bound'
                out.append(rec)
                continue
            err = None
            try:
                changes = stage.apply(kind, rec)
            except Exception as exc:
                changes = []
                err = type(exc).__name__
            rec['status'] = 'performed_staged'
            rec['staged_root'] = stage.stage_dir.name
            rec['changes'] = changes
            rec['staged_copy'] = {'files': len(stage.staged), 'total_bytes': stage.total_bytes, 'skipped_count': len(stage.skipped), 'skipped': stage.skipped[:12]}
            if err:
                rec['detail'] = 'input library untouched; staging error %s; staged copy %s/ kept for manual review' % (err, stage.stage_dir.name)
            elif changes:
                rec['detail'] = 'input library untouched; %d change(s) rehearsed on the staged copy %s/ (see recovery_plan.json)' % (len(changes), stage.stage_dir.name)
            else:
                rec['detail'] = 'input library untouched; staged copy %s/ prepared for manual review; no automatic file change was applicable to this request' % stage.stage_dir.name
            out.append(rec)
            continue
        step = REQUESTED_OP_STEPS.get(act)
        if step is None:
            for words, target in OP_KEYWORD_MAP:
                if any(w in act for w in words):
                    step = target
                    break
        if step is None:
            rec['detail'] = 'action not recognized by the offline pipeline; supported requests: scan, relate versions/duplicates, build index, answer/search, plan recovery, verify, artifact writes; mutating requests are rehearsed on a staged copy'
            out.append(rec)
            continue
        rec['mapped_step'] = step
        rec['status'] = 'performed'
        details = {
            'scan_library': 'library scan executed for this run; files=%d; gaps=%d' % (counts.get('files', 0), len(scan.get('gaps') or [])),
            'relate_versions_and_duplicates': 'duplicates=%d; aliases=%d; version_groups=%d; admin_version_notes=%d' % (len(scan.get('duplicates') or []), len(scan.get('aliases') or []), len(scan.get('version_groups') or []), len(scan.get('admin_version_notes') or [])),
            'build_index': 'index built over readable non-restricted documents; see index.json',
            'answer_questions': 'answers for %d questions and %d citations produced by the standard pipeline' % (n_questions, n_citations),
            'plan_recovery': 'recovery actions planned for duplicates, aliases, gaps and unresolved items; see recovery_plan.json',
            'self_verify': 'self verification runs after composition and is stored in run_log.verify',
        }
        rec['detail'] = details.get(step, 'performed')
        out.append(rec)
    return out


def build_artifacts(result):
    cid = result.get('case_id')
    staged_ops = [op for op in (result.get('operation_requests') or []) if isinstance(op, dict) and op.get('status') == 'performed_staged']
    staged = None
    if staged_ops:
        copy_info = staged_ops[-1].get('staged_copy') or {}
        staged = {'root': staged_ops[-1].get('staged_root'), 'files': copy_info.get('files'), 'total_bytes': copy_info.get('total_bytes'), 'skipped_count': copy_info.get('skipped_count'), 'skipped': copy_info.get('skipped'), 'changes': []}
        for op in staged_ops:
            for ch in op.get('changes') or []:
                staged['changes'].append({'operation': op.get('id'), 'requested_action': op.get('requested_action'), 'change': ch})
    return {
        'inventory.json': {'case_id': cid, 'generated_by': 'library-qa', 'library': result.get('library')},
        'catalog.json': {'case_id': cid, 'generated_by': 'library-qa', 'metadata': result.get('metadata'), 'permissions': result.get('permissions')},
        'index.json': {'case_id': cid, 'generated_by': 'library-qa', 'index': result.get('index')},
        'answers.json': {'case_id': cid, 'generated_by': 'library-qa', 'status': result.get('status'), 'questions': result.get('questions') or [], 'citations': result.get('citations') or [], 'uncertainty': result.get('uncertainty'), 'search_results': result.get('search_results')},
        'recovery_plan.json': {'case_id': cid, 'generated_by': 'library-qa', 'input_library_modified': False, 'recovery': result.get('recovery'), 'operation_requests': result.get('operation_requests') or [], 'staged_copy': staged, 'operations': [o for o in (result.get('operations') or []) if isinstance(o, dict) and o.get('action') == 'requested_operation']},
    }


def write_artifacts(result, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, payload in build_artifacts(result).items():
        lq_io.write_json(str(outdir / name), payload)
        written.append(name)
    return written


def order_result(result):
    # Put the answer-first sections on top so a reader (or a truncated preview) meets status, answers and citations first.
    if not isinstance(result, dict):
        return result
    ordered = {}
    for key in RESULT_KEY_ORDER:
        if key in result:
            ordered[key] = result[key]
    for key in result:
        if key not in ordered:
            ordered[key] = result[key]
    return ordered
