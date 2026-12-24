"""Adapter: normalize an arbitrary case.json into an internal CaseModel."""
import json
import os
import re
from pathlib import Path
from common import is_hex, parse_date, split_ext

def _nk(k):
    return re.sub(r'[^a-z0-9]', '', str(k).lower())

PATH_KEYS = ('file_path', 'filepath', 'path', 'relpath', 'relative_path', 'location', 'source_path', 'src', 'filename', 'name', 'file', 'abspath', 'absolute_path', 'uri')
ID_KEYS = ('file_id', 'doc_id', 'document_id', 'id', 'key', 'ref', 'code', 'label', 'uid')
CONTENT_KEYS = ('content', 'text', 'body', 'contents', 'payload', 'raw')
HASH_KEYS = ('sha256', 'sha_256', 'expected_sha256', 'declared_sha256', 'hash', 'checksum', 'digest', 'md5', 'sha1')
SIZE_KEYS = ('size_bytes', 'byte_size', 'size', 'bytes', 'length')
MTIME_KEYS = ('mtime', 'modified', 'modified_at', 'updated_at', 'updated', 'created_at', 'created', 'date')
META_KEYS = ('metadata', 'meta', 'fields', 'properties', 'attributes', 'info', 'frontmatter')
TAG_KEYS = ('tags', 'keywords', 'labels')
REL_KEYS = ('supersedes', 'replaces', 'previous_version', 'previous', 'prev', 'alias_of', 'duplicate_of', 'same_as', 'copy_of', 'original', 'renamed_from', 'new_version_of', 'is_version_of')
META_INLINE_KEYS = ('title', 'author', 'authors', 'year', 'project', 'instrument', 'version', 'description', 'doi', 'access', 'doc_type', 'license', 'language', 'retention_class', 'date', 'category', 'type', 'owner', 'series', 'document_id', 'confidentiality', 'visibility')
QUERY_TEXT_KEYS = ('query', 'question', 'q', 'prompt', 'ask', 'request', 'search', 'query_text', 'question_text', 'search_query', 'ask_text')

FILE_LIST_KEYS = {'files', 'filelist', 'documents', 'docs', 'documentlist', 'documentlibrary', 'libraryfiles', 'library', 'items', 'entries', 'materials', 'resources', 'assets', 'corpus', 'collection', 'records', 'inputfiles', 'inventory', 'fileentries', 'manuscripts'}
META_TABLE_KEYS = {'metadata', 'metadatatable', 'metadatacatalog', 'metadatafile', 'metadataentries', 'extrametadata', 'supplementarymetadata', 'metadatarecords'}
NOTE_KEYS = {'versionnotes', 'notes', 'adminnotes', 'administrativenotes', 'versionhistory', 'history', 'relations', 'relationnotes', 'aliases', 'renamehistory', 'auditnotes', 'comments', 'remarks', 'annotations', 'revisions', 'revisionhistory', 'supersedes', 'administrative', 'versioncomments'}
QUERY_KEYS = {'queries', 'questions', 'searches', 'searchrequests', 'qa', 'querieslist', 'questionslist', 'userqueries', 'asks', 'questionlist', 'querylist'}
OP_KEYS = {'operations', 'ops', 'actions', 'workflow', 'requests', 'tasks', 'steps', 'operationlist', 'recoveryoperations'}
STATE_KEYS = {'state', 'priorstate', 'previousstate', 'priorprogress', 'existingindex', 'previousmanifest', 'priorindex', 'resumestate', 'resumeinfo', 'recovery', 'checkpoint', 'index', 'prior', 'existing'}
CONTRACT_KEYS = {'outputcontract', 'contract', 'outputcontractfields', 'requiredoutput', 'requiredfields', 'outputfields', 'resultcontract', 'expectedoutput', 'outputschema', 'fieldsrequired', 'requiredoutputfields', 'outputcontractschema', 'outputcontractspec', 'resultfields', 'requiredsections', 'requiredoutputsections', 'expectedfields', 'requiredoutputschema', 'outputcontractspec'}
ROOT_KEYS = ('inputdir', 'input_dir', 'root', 'librarydir', 'library_dir', 'base_dir', 'basedir', 'paths', 'path', 'workdir', 'filesdir', 'files_dir', 'materialsdir', 'materials_dir', 'datadir', 'data_dir', 'source_dir', 'sourcedir', 'libraryroot', 'library_root', 'filesroot', 'files_root', 'inputroot', 'input_root', 'sourceroot', 'source_root', 'rootdir', 'root_dir', 'basepath', 'base_path', 'librarybase', 'library_base', 'dataroot', 'data_root', 'mount', 'workspace')

def _as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]

def _get(d, keys):
    for k in keys:
        nk = _nk(k)
        for dk in d:
            if _nk(dk) == nk and d[dk] not in (None, '', [], {}):
                return d[dk]
    return None

def _get_any(d, keys):
    for k in keys:
        nk = _nk(k)
        for dk in d:
            if _nk(dk) == nk:
                return d[dk]
    return None

def _extract_contract_fields(value):
    names = []
    if isinstance(value, str):
        names = [x.strip() for x in re.split(r'[,\n]', value) if x.strip()]
    elif isinstance(value, list):
        for it in value:
            if isinstance(it, str):
                names.append(it.strip())
            elif isinstance(it, dict):
                nm = it.get('name') or it.get('field') or it.get('key')
                if isinstance(nm, str):
                    names.append(nm.strip())
    elif isinstance(value, dict):
        for sub in ('fields', 'required_fields', 'required', 'requiredfields', 'properties', 'keys', 'output_fields', 'outputfields', 'required_sections', 'sections'):
            for k in value:
                if _nk(k) == _nk(sub):
                    names.extend(_extract_contract_fields(value[k]))
        if not names:
            names = [str(k) for k in value.keys()]
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out

def find_contract(root):
    if not isinstance(root, dict):
        return []
    for k in root:
        if _nk(k) in CONTRACT_KEYS:
            fields = _extract_contract_fields(root[k])
            if fields:
                return fields
    return []

def collect_roots(root, case_dir, env=None):
    roots = []
    def add(p):
        try:
            rp = Path(p).expanduser()
        except (TypeError, ValueError):
            return
        if rp.exists() and rp.resolve() not in roots:
            roots.append(rp.resolve())
    cd = Path(case_dir).resolve()
    add(cd)
    for sub in ('files', 'input', 'library', 'materials', 'data', 'documents', 'uploads', 'raw', 'input_files'):
        cand = cd / sub
        if cand.is_dir():
            add(cand)
    if isinstance(root, dict):
        for k, v in root.items():
            if _nk(k) in {_nk(x) for x in ROOT_KEYS}:
                for item in _as_list(v):
                    if isinstance(item, str):
                        ip = Path(item)
                        add(ip if ip.is_absolute() else cd / ip)
    env = env if env is not None else os.environ
    for var in ('LIBRARY_INGEST_ROOTS', 'LIBRARY_INGEST_ROOT'):
        raw = env.get(var) or ''
        for part in raw.split(os.pathsep):
            if part.strip():
                add(part.strip())
    return roots

def _looks_like_file_entry(d):
    if not isinstance(d, dict):
        return False
    keys = {_nk(k) for k in d}
    if keys & {_nk(k) for k in QUERY_TEXT_KEYS}:
        return False
    if keys & {_nk(k) for k in PATH_KEYS}:
        return True
    if ('content' in keys or 'contents' in keys or 'payload' in keys) and keys & {'id', 'path', 'name', 'filename'}:
        return True
    return False

def _nested_doc_files(d):
    if not isinstance(d, dict):
        return None
    for k in d:
        if _nk(k) in ('files', 'documents', 'members', 'attachments', 'copies'):
            v = d[k]
            ctx = {kk: vv for kk, vv in d.items() if kk != k}
            if isinstance(v, list) and v and all(isinstance(x, (str, dict)) for x in v):
                out = []
                for x in v:
                    e = {'path': x} if isinstance(x, str) else dict(x)
                    for ck, cv in ctx.items():
                        e.setdefault('__ctx__' + str(ck), cv)
                    out.append(e)
                return out
            if isinstance(v, dict) and v and all(isinstance(x, (str, dict)) for x in v.values()):
                out = []
                for mk, x in v.items():
                    e = {'id': mk, 'path': x} if isinstance(x, str) else dict(x)
                    if isinstance(x, dict):
                        e.setdefault('id', mk)
                    for ck, cv in ctx.items():
                        e.setdefault('__ctx__' + str(ck), cv)
                    out.append(e)
                return out
    return None

def discover_file_entries(root):
    """BFS for file entries; returns list of raw entry dicts (with __ctx__ keys)."""
    found = []
    seen = set()
    skip_keys = META_TABLE_KEYS | NOTE_KEYS | QUERY_KEYS | OP_KEYS | STATE_KEYS | CONTRACT_KEYS
    def push(entries):
        for e in entries:
            if isinstance(e, str):
                e = {'path': e}
            if isinstance(e, dict) and id(e) not in seen:
                seen.add(id(e))
                found.append(e)
    def visit(node, depth):
        if depth > 5:
            return
        if isinstance(node, dict):
            nested = _nested_doc_files(node)
            if nested is not None and node is not root:
                push(nested)
                return
            for k, v in node.items():
                kn = _nk(k)
                if kn in skip_keys:
                    continue
                if kn in FILE_LIST_KEYS:
                    if isinstance(v, list):
                        for it in v:
                            if isinstance(it, (str, dict)):
                                sub = _nested_doc_files(it) if isinstance(it, dict) else None
                                if sub is not None:
                                    push(sub)
                                elif isinstance(it, dict) and _looks_like_file_entry(it):
                                    push([it])
                                elif isinstance(it, str):
                                    push([it])
                    elif isinstance(v, dict):
                        sub = _nested_doc_files(v)
                        if sub is not None:
                            push(sub)
                        else:
                            for mk, mv in v.items():
                                if isinstance(mv, dict):
                                    e = dict(mv)
                                    e.setdefault('id', mk)
                                    if _looks_like_file_entry(e):
                                        push([e])
                                elif isinstance(mv, str):
                                    push([{'id': mk, 'path': mv}])
                    continue
                if isinstance(v, (dict, list)):
                    visit(v, depth + 1)
        elif isinstance(node, list):
            for it in node:
                if isinstance(it, dict):
                    sub = _nested_doc_files(it)
                    if sub is not None:
                        push(sub)
                    elif _looks_like_file_entry(it):
                        push([it])
                    else:
                        visit(it, depth + 1)
    if isinstance(root, list):
        visit(root, 0)
    elif isinstance(root, dict):
        visit(root, 0)
    return found

def _hash_info(src):
    cands = []
    for k in src:
        nk = _nk(k)
        v = src[k]
        if nk in ('md5', 'sha1') and isinstance(v, str) and is_hex(v, {32, 40}):
            cands.append((1 if nk == 'sha1' else 2, v.strip().lower(), nk, None))
            continue
        if nk in {_nk(x) for x in HASH_KEYS}:
            if not isinstance(v, str) or not v.strip():
                continue
            raw = v.strip().lower()
            if is_hex(raw, {64}):
                cands.append((0, raw, 'sha256', None))
            elif is_hex(raw, {40}):
                cands.append((1, raw, 'sha1', None))
            elif is_hex(raw, {32}):
                cands.append((2, raw, 'md5', None))
            else:
                cands.append((3, None, None, 'unrecognized_hash_format'))
    if not cands:
        return None, None, None
    cands.sort(key=lambda x: x[0])
    return cands[0][1], cands[0][2], cands[0][3]

def norm_entry(raw, index):
    ctx, src = {}, {}
    for k, v in raw.items():
        if str(k).startswith('__ctx__'):
            ctx[str(k)[7:]] = v
        else:
            src[k] = v
    e = {'index': index}
    meta = []
    eid = _get(src, ID_KEYS)
    e['id_hint'] = str(eid) if isinstance(eid, (str, int)) and str(eid).strip() else None
    gid = _get(ctx, ('id', 'doc_id', 'document_id', 'key'))
    e['doc_group_id'] = (str(gid) if isinstance(gid, (str, int)) and str(gid).strip() else None) or (str(_get(src, ('doc_id', 'document_id'))) if _get(src, ('doc_id', 'document_id')) not in (None, '') else None)
    path = _get(src, PATH_KEYS)
    if isinstance(path, str):
        path = path.strip()
        if path.lower().startswith('file://'):
            path = path[7:]
    else:
        path = None
    e['path'] = path
    e['name'] = split_ext(path.replace('\\', '/').split('/')[-1])[0] + ('.' + split_ext(path.replace('\\', '/').split('/')[-1])[1] if split_ext(path.replace('\\', '/').split('/')[-1])[1] else '') if path else None
    h, algo, herr = _hash_info(src)
    e['declared_hash'] = h
    e['declared_algo'] = algo
    e['declared_hash_error'] = herr
    sv = _get(src, SIZE_KEYS)
    e['declared_size'] = sv if isinstance(sv, int) and sv >= 0 else None
    e['mtime_raw'] = _get_any(src, MTIME_KEYS)
    content = _get_any(src, CONTENT_KEYS)
    e['content_text'] = content if isinstance(content, str) else None
    for mk in META_KEYS:
        for dk in src:
            if _nk(dk) == _nk(mk) and isinstance(src[dk], dict):
                for fk, fv in src[dk].items():
                    meta.append((str(fk), fv, 'case.metadata', 1.0))
    for k in src:
        if _nk(k) in {_nk(x) for x in META_INLINE_KEYS}:
            if not isinstance(src[k], (dict, list)) or _nk(k) in ('authors', 'keywords', 'tags'):
                meta.append((str(k), src[k], 'case.record_field', 0.9))
            if _nk(k) == 'confidentiality':
                meta.append(('access', src[k], 'case.record_field', 0.9))
        if _nk(k) in {_nk(x) for x in TAG_KEYS}:
            meta.append(('keywords', src[k], 'case.record_field', 0.8))
    for mk in META_KEYS:
        for dk in ctx:
            if _nk(dk) == _nk(mk) and isinstance(ctx[dk], dict):
                for fk, fv in ctx[dk].items():
                    meta.append((str(fk), fv, 'case.doc_metadata', 0.8))
    for k in ctx:
        if _nk(k) in {_nk(x) for x in META_INLINE_KEYS} | {_nk(x) for x in TAG_KEYS}:
            meta.append((('keywords' if _nk(k) in {_nk(x) for x in TAG_KEYS} else str(k)), ctx[k], 'case.doc_metadata', 0.8))
    e['meta_inline'] = meta
    hints = {}
    for k in src:
        if _nk(k) in {_nk(x) for x in REL_KEYS} and src[k] not in (None, '', []):
            hints[_nk(k)] = src[k]
    e['relation_hints'] = hints
    mf = _get(src, ('metadata_file', 'sidecar', 'meta_path', 'sidecar_path'))
    e['sidecar_ref'] = mf if isinstance(mf, str) else None
    return e

def collect_metadata_rows(root):
    rows = []
    def treat(v):
        def ok(d):
            keys = {_nk(k) for k in d}
            return not (keys & {'content', 'contents', 'payload', 'raw', 'text', 'body'})
        if isinstance(v, list):
            for it in v:
                if isinstance(it, dict) and ok(it):
                    rows.append(dict(it))
        elif isinstance(v, dict):
            for mk, mv in v.items():
                if isinstance(mv, dict) and ok(mv):
                    row = dict(mv)
                    row['__ref__'] = mk
                    rows.append(row)
    def visit(node, depth):
        if depth > 4:
            return
        if isinstance(node, dict):
            if _looks_like_file_entry(node):
                return
            for k, v in node.items():
                if _nk(k) in META_TABLE_KEYS:
                    treat(v)
                    continue
                if isinstance(v, (dict, list)):
                    visit(v, depth + 1)
        elif isinstance(node, list):
            for it in node:
                if isinstance(it, dict) and not _looks_like_file_entry(it):
                    visit(it, depth + 1)
    if isinstance(root, dict):
        visit(root, 0)
    return rows

def collect_notes(root):
    notes, structured, alias_pairs = [], [], []
    def handle(kn, v, source):
        if isinstance(v, str):
            if v.strip():
                notes.append({'text': v.strip(), 'source': source})
        elif isinstance(v, list):
            for i, it in enumerate(v):
                src_i = '%s[%d]' % (source, i)
                if isinstance(it, str) and it.strip():
                    notes.append({'text': it.strip(), 'source': src_i})
                elif isinstance(it, dict) and not _looks_like_file_entry(it):
                    txt = _get(it, ('text', 'note', 'content', 'message', 'description', 'detail', 'body', 'comment'))
                    if isinstance(txt, str) and txt.strip():
                        notes.append({'text': txt.strip(), 'source': src_i, 'structured': it})
                    else:
                        structured.append(dict(it, __source__=src_i))
        elif isinstance(v, dict):
            if kn == 'aliases':
                for mk, mv in v.items():
                    if isinstance(mv, list):
                        for tgt in mv:
                            if isinstance(tgt, str):
                                alias_pairs.append({'a': str(mk), 'b': tgt, 'source': source})
                    elif isinstance(mv, str):
                        alias_pairs.append({'a': mk, 'b': mv, 'source': source})
                return
            got = False
            for mk, mv in v.items():
                if isinstance(mv, str) and mv.strip():
                    key = str(mk).strip()
                    if key and _nk(key) not in ('text', 'note', 'notes', 'summary', 'content', 'body', 'detail', 'comment', 'description', 'message', 'info', 'remark'):
                        text = key + ': ' + mv.strip()
                    else:
                        text = mv.strip()
                    notes.append({'text': text, 'source': '%s.%s' % (source, mk)})
                    got = True
                elif isinstance(mv, dict) and not _looks_like_file_entry(mv):
                    structured.append(dict(mv, __source__='%s.%s' % (source, mk)))
                    got = True
            if not got:
                structured.append(dict(v, __source__=source))
    def visit(node, depth, path):
        if depth > 4:
            return
        if isinstance(node, dict):
            if _looks_like_file_entry(node):
                return
            for k, v in node.items():
                kn = _nk(k)
                if kn in NOTE_KEYS:
                    handle(kn, v, path + '/' + str(k))
                    continue
                if isinstance(v, (dict, list)):
                    visit(v, depth + 1, path + '/' + str(k))
        elif isinstance(node, list):
            for i, it in enumerate(node):
                if isinstance(it, dict) and not _looks_like_file_entry(it):
                    visit(it, depth + 1, '%s[%d]' % (path, i))
    if isinstance(root, (dict, list)):
        visit(root, 0, '')
    return notes, structured, alias_pairs

def collect_queries(root):
    out = []
    def handle(v, src):
        if isinstance(v, dict):
            qkeys = {_nk(x) for x in QUERY_TEXT_KEYS + ('text', 'content')}
            if not any(_nk(k) in qkeys for k in v):
                for i, (qk, qv) in enumerate(v.items()):
                    txt, kind = None, None
                    if isinstance(qv, str):
                        txt = qv
                    elif isinstance(qv, dict):
                        txt = _get(qv, QUERY_TEXT_KEYS + ('text', 'content'))
                        kd = _get(qv, ('kind', 'type', 'category', 'mode'))
                        kind = str(kd) if kd else None
                    if isinstance(txt, str) and txt.strip():
                        out.append({'source_index': i, 'id': str(qk), 'text': txt.strip(), 'kind': kind, 'source': src})
                return
        items = v if isinstance(v, list) else [v]
        for i, it in enumerate(items):
            if isinstance(it, str) and it.strip():
                out.append({'source_index': i, 'id': None, 'text': it.strip(), 'kind': None, 'source': src})
            elif isinstance(it, dict):
                txt = _get(it, QUERY_TEXT_KEYS + ('text', 'content'))
                if isinstance(txt, str) and txt.strip():
                    qid = _get(it, ('query_id', 'qid', 'id', 'key', 'ref'))
                    kind = _get(it, ('kind', 'type', 'category', 'mode'))
                    out.append({'source_index': i, 'id': str(qid) if qid is not None else None, 'text': txt.strip(), 'kind': str(kind) if kind else None, 'source': src})
    def visit(node, depth, path):
        if depth > 4:
            return
        if isinstance(node, dict):
            if _looks_like_file_entry(node):
                return
            for k, v in node.items():
                kn = _nk(k)
                if kn in QUERY_KEYS:
                    handle(v, path + '/' + str(k))
                    continue
                if isinstance(v, (dict, list)):
                    visit(v, depth + 1, path + '/' + str(k))
        elif isinstance(node, list):
            for i, it in enumerate(node):
                if isinstance(it, dict) and not _looks_like_file_entry(it):
                    visit(it, depth + 1, '%s[%d]' % (path, i))
    if isinstance(root, (dict, list)):
        visit(root, 0, '')
    return out

def collect_operations(root):
    out = []
    def handle(v):
        items = v if isinstance(v, list) else [v]
        for it in items:
            if isinstance(it, str) and it.strip():
                out.append({'op': it.strip(), 'args': {}})
            elif isinstance(it, dict):
                op = _get(it, ('op', 'action', 'operation', 'command', 'step', 'type', 'name'))
                if isinstance(op, str) and op.strip():
                    args = {k: val for k, val in it.items() if _nk(k) not in ('op', 'action', 'operation')}
                    out.append({'op': op.strip(), 'args': args})
    def visit(node, depth):
        if depth > 4:
            return
        if isinstance(node, dict):
            if _looks_like_file_entry(node):
                return
            for k, v in node.items():
                kn = _nk(k)
                if kn in OP_KEYS:
                    items = v if isinstance(v, list) else [v]
                    ok = any((isinstance(x, str) and len(x) < 40) or (isinstance(x, dict) and _get(x, ('op', 'action', 'operation', 'command')) is not None) for x in items)
                    if ok:
                        handle(v)
                        continue
                    if isinstance(v, dict) and not any(_nk(k2) in ('op', 'action', 'operation', 'command', 'name', 'type', 'step') for k2 in v):
                        if all(isinstance(k2, str) and 0 < len(k2) < 60 for k2 in v):
                            for k2, v2 in v.items():
                                if isinstance(v2, dict) and _get(v2, ('op', 'action', 'operation', 'command')) is not None:
                                    handle(v2)
                                elif v2 in (None, True, False) or isinstance(v2, (str, dict, list)):
                                    args = v2 if isinstance(v2, dict) else ({'value': v2} if v2 not in (None, True) else {})
                                    out.append({'op': k2.strip(), 'args': args})
                            continue
                if isinstance(v, (dict, list)):
                    visit(v, depth + 1)
        elif isinstance(node, list):
            for it in node:
                if isinstance(it, dict) and not _looks_like_file_entry(it):
                    visit(it, depth + 1)
    if isinstance(root, dict):
        visit(root, 0)
    return out

STATE_PRIORITY = ('state', 'priorstate', 'previousstate', 'priorprogress', 'existingindex', 'previousmanifest', 'priorindex',
                  'resumestate', 'resumeinfo', 'recovery', 'checkpoint', 'prior', 'existing', 'index')
STATE_VALUE_TOKENS = {'complete', 'completed', 'done', 'ingested', 'archived', 'ok', 'verified', 'success', 'pending', 'in_progress', 'partial',
                      'interrupted', 'uploading', 'failed', 'error', 'incomplete', 'queued', 'resumable', 'skipped', 'missing', 'not_started',
                      'todo', 'progress', 'cancelled', 'canceled', 'new', 'processed', 'uploaded', 'partially_uploaded', 'partially_complete',
                      'incomplete_upload', 'upload_interrupted', 'interrupted_upload', 'resumed', 'restart', 'retry', 'restored', 'deduplicated',
                      'organized', 'indexed', 'unindexed', 'pending_index', 'needs_repair', 'repaired', 'corrupt', 'corrupted', 'damaged', 'paused',
                      'blocked', 'denied', 'unreadable', 'inaccessible'}
STATE_STATUS_LISTS = ('completed', 'pending', 'in_progress', 'failed', 'incomplete')
_RECORD_KEYS = {'status', 'state', 'stage', 'progress', 'ref', 'file', 'fileid', 'path', 'name', 'filename', 'id', 'docid', 'document', 'sha256', 'sha256hash', 'hash'}

def _looks_like_state_value(v):
    s = str(v).strip()
    if not s or len(s) > 40:
        return False
    low = s.lower()
    if low in STATE_VALUE_TOKENS:
        return True
    head = re.split(r'[\s:：,，;(（/]+', low)[0]
    if head in STATE_VALUE_TOKENS:
        return True
    return bool(re.search(r'完成|进行中|中断|失败|待处理|待上传|上传中|已上传|已归档|跳过|未处理|处理中|已验证|已存在|缺失|已修复|待修复|待重试|已去重|已整理|已索引|待索引|损坏|已恢复|恢复中|已确认|未索引', s))

def collect_state(root):
    entries = []
    if not isinstance(root, dict):
        return entries
    def add(it):
        if not isinstance(it, dict):
            return
        ref = _get(it, ('file', 'file_id', 'path', 'name', 'filename', 'ref', 'id', 'doc_id', 'document'))
        status = _get(it, ('status', 'state', 'stage', 'progress'))
        sha = _get(it, ('sha256', 'sha_256', 'hash'))
        if not (ref is not None or sha):
            return
        if status is None and not sha:
            return
        entries.append({'ref': str(ref) if ref is not None else None, 'status': str(status).strip().lower() if status is not None else 'unknown',
                        'sha256': sha.lower() if isinstance(sha, str) and is_hex(sha, {64}) else None})
    def ingest(st):
        if isinstance(st, list):
            for it in st:
                add(it)
            for it in st:
                if isinstance(it, str) and it.strip():
                    sref = it.strip()
                    mm = re.match(r'^([^:=：\s]+)\s*[:=：]\s*(.+)$', sref) or re.match(r'^(\S+)\s+(\S+)$', sref)
                    if mm and _looks_like_state_value(mm.group(2)):
                        entries.append({'ref': mm.group(1), 'status': mm.group(2).strip().lower(), 'sha256': None})
                    elif re.search(r'[./\\]|\.[A-Za-z0-9]{1,8}$', sref) or re.fullmatch(r'[A-Za-z]{0,4}[-_]?\d{1,6}', sref) or (' ' not in sref and '_' in sref and re.fullmatch(r'[\w.\-]+', sref)):
                        entries.append({'ref': sref, 'status': 'complete', 'sha256': None})
        elif isinstance(st, dict):
            for key in ('entries', 'files', 'items', 'records', 'documents') + STATE_STATUS_LISTS:
                v = _get(st, (key,))
                if isinstance(v, list):
                    for it in v:
                        if isinstance(it, dict):
                            if key in STATE_STATUS_LISTS and _get(it, ('status', 'state', 'stage', 'progress')) is None:
                                it2 = dict(it)
                                it2['status'] = key
                                add(it2)
                            else:
                                add(it)
                        elif isinstance(it, str) and it.strip():
                            entries.append({'ref': it.strip(), 'status': key, 'sha256': None})
            for k, v in st.items():
                if isinstance(v, dict):
                    if v and not any(_nk(x) in _RECORD_KEYS for x in v) and all(isinstance(x, str) for x in v.values()):
                        for subk, subv in v.items():
                            if _looks_like_state_value(subv):
                                entries.append({'ref': subk, 'status': subv.strip().lower(), 'sha256': None})
                    elif v and not any(_nk(x) in _RECORD_KEYS for x in v) and all(isinstance(x, dict) for x in v.values()):
                        for subk, subv in v.items():
                            e = dict(subv)
                            e.setdefault('__ref__', subk)
                            add(e)
                    else:
                        e = dict(v)
                        e.setdefault('__ref__', k)
                        add(e)
                elif isinstance(v, str) and _nk(k) not in ('notes', 'comment', 'comments', 'updated', 'at', 'time', 'version', 'schema', 'caseid', 'id', 'path', 'source', 'root', 'dir', 'directory', 'location'):
                    if _looks_like_state_value(v):
                        entries.append({'ref': k, 'status': v.strip().lower(), 'sha256': None})
    for wanted in STATE_PRIORITY:
        for dk in root:
            if _nk(dk) == wanted:
                ingest(root[dk])
                break
    return entries

META_FILE_REF_KEYS = {'metadatafile', 'metadatapath', 'metadatafilepath', 'metadatatablefile', 'metadatatablepath',
                       'metadatacsv', 'metadatajson', 'metadataref', 'metadatareffile'}

def load_metadata_file_rows(root, roots, case_dir):
    rows, refs = [], []
    if not isinstance(root, dict):
        return rows
    for k, v in root.items():
        if _nk(k) in META_FILE_REF_KEYS:
            for item in _as_list(v):
                if isinstance(item, str) and item.strip():
                    refs.append(item.strip())
    if not refs:
        return rows
    try:
        import organize as _org
        import csv
        from pathlib import Path as _P
    except Exception:
        return rows
    for ref in refs[:5]:
        try:
            found, _how = _org.find_on_disk(ref, [_P(r) for r in roots], case_dir)
        except Exception:
            found = None
        if found is None:
            continue
        ext = found.suffix.lower()
        try:
            text = found.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeDecodeError):
            continue
        if ext == '.json':
            try:
                obj = json.loads(text)
            except ValueError:
                continue
            if isinstance(obj, list):
                for it in obj:
                    if isinstance(it, dict):
                        rows.append(dict(it))
            elif isinstance(obj, dict):
                sub = None
                for k in obj:
                    if _nk(k) in ('rows', 'entries', 'records', 'items', 'metadata') and isinstance(obj[k], list):
                        sub = obj[k]
                        break
                if sub is not None:
                    for it in sub:
                        if isinstance(it, dict):
                            rows.append(dict(it))
                else:
                    for mk, mv in obj.items():
                        if isinstance(mv, dict):
                            row = dict(mv)
                            row['__ref__'] = mk
                            rows.append(row)
        else:
            delim = '\t' if ext == '.tsv' else ','
            try:
                rdr = csv.DictReader(text.splitlines(), delimiter=delim)
                for row in rdr:
                    clean = {str(k): v for k, v in row.items() if k is not None}
                    if any(v not in (None, '') for v in clean.values()):
                        rows.append(clean)
            except Exception:
                continue
    return rows

def collect_rules(root):
    rules = {}
    for k in root:
        kn = _nk(k)
        if kn in ('rules', 'config', 'policy', 'organization', 'organizerrules', 'settings', 'options', 'directives', 'config') and isinstance(root[k], dict):
            for rk, rv in root[k].items():
                rules[str(rk)] = rv
        elif kn in ('directorytemplate', 'organizationtemplate', 'retentionpolicy', 'accessdefault', 'namingrules', 'archiverules', 'fieldaliases'):
            rules[str(k)] = root[k]
    return rules

def scan_input_dir(case_dir, limit=500):
    entries = []
    cd = Path(case_dir)
    if not cd.is_dir():
        return entries
    skip_names = {'case.json', 'task.md', 'instruction.md', 'environment', '__pycache__'}
    for p in sorted(cd.rglob('*')):
        if len(entries) >= limit:
            break
        try:
            if not p.is_file() or p.is_symlink():
                continue
        except OSError:
            continue
        rel = p.relative_to(cd).as_posix()
        parts = rel.split('/')
        if any(part.startswith('.') or part in skip_names for part in parts):
            continue
        if p.suffix.lower() in ('.sha256', '.pyc') or rel.startswith('environment/'):
            continue
        entries.append({'path': rel})
    return entries

def load_case(case_path, env=None):
    case_path = Path(case_path).resolve()
    case_dir = case_path.parent
    root = json.loads(case_path.read_text(encoding='utf-8-sig'))
    if isinstance(root, list):
        root = {'files': root}
    if not isinstance(root, dict):
        raise ValueError('case root must be an object or array of files')
    contract = find_contract(root)
    cid = _get(root, ('case_id', 'caseid', 'id', 'task_id'))
    if cid is None:
        for sub in ('meta', 'case', 'metadata'):
            d = _get(root, (sub,))
            if isinstance(d, dict):
                cid = _get(d, ('case_id', 'id', 'task_id'))
                if cid is not None:
                    break
    case_id = str(cid) if cid not in (None, '') else 'unknown-case'
    title = _get(root, ('title', 'case_title', 'task_title'))
    raw_entries = discover_file_entries(root)
    discovery = 'case_fields'
    if not raw_entries:
        scanned = scan_input_dir(case_dir)
        if scanned:
            raw_entries = scanned
            discovery = 'directory_scan'
    files = [norm_entry(re_, i) for i, re_ in enumerate(raw_entries)]
    seen_ids = set()
    for i, e in enumerate(files):
        fid = e.get('id_hint')
        if not fid or fid in seen_ids:
            fid = 'F%02d' % (i + 1)
            while fid in seen_ids:
                fid = fid + 'x'
        seen_ids.add(fid)
        e['file_id'] = fid
    notes, structured, alias_pairs = collect_notes(root)
    rules = collect_rules(root)
    defaults = {}
    for k in root:
        if _nk(k) in ('defaults', 'defaultmetadata', 'casedefaults', 'defaultfields') and isinstance(root[k], dict):
            defaults.update(root[k])
    as_of = _get(root, ('as_of', 'asof', 'run_date', 'today', 'current_date'))
    if as_of is None:
        as_of = _get(rules, ('as_of', 'asof'))
    roots = collect_roots(root, case_dir, env)
    meta_rows = collect_metadata_rows(root)
    try:
        meta_rows.extend(load_metadata_file_rows(root, roots, case_dir))
    except Exception:
        pass
    return {'case_id': case_id, 'title': str(title) if title else None, 'as_of': str(as_of) if as_of is not None else None,
            'contract': contract, 'files': files, 'roots': [str(r) for r in roots], 'meta_rows': meta_rows,
            'notes': notes, 'structured_notes': structured, 'alias_pairs': alias_pairs, 'queries': collect_queries(root),
            'operations': collect_operations(root), 'state': collect_state(root), 'rules': rules, 'defaults': defaults,
            'discovery': discovery, 'case_dir': str(case_dir)}
