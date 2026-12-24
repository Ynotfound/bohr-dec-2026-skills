'''Input loading and schema auto-detection for library-qa.

Standard library only, offline and deterministic. Malformed inputs raise
LqError with a readable diagnostic instead of crashing.
'''
import csv
import json
import re
from pathlib import Path

class LqError(Exception):
    '''Readable diagnostic for bad or missing inputs.'''

CASE_NAMES = ('case.json', 'task.md', 'questions.json', 'questions.jsonl', 'questions.csv')
ROLE_NAMES = ('metadata.json', 'manifest.json', 'index.json', 'library.json', 'inventory.json')
EXTRA_SKIP = ('expected.json', 'answers.json', 'schema.json')
LIB_DIR_CANDIDATES = ('library', 'files', 'materials', 'docs', 'documents', 'corpus', 'data')
LIB_KEYS = ('library_root', 'library_dir', 'library_path', 'library', 'materials_dir', 'materials_root', 'materials', 'materials_path', 'corpus_dir', 'corpus', 'files_dir', 'files_root', 'documents_dir', 'docs_dir', 'data_dir', 'input_dir', 'root_dir', 'root', 'workspace')
ENTRY_KEYS = ('files', 'documents', 'docs', 'entries', 'records', 'library_files', 'items')
META_KEYS = ('metadata', 'meta', 'file_metadata', 'catalog', 'catalog_metadata')
QUESTION_KEYS = ('questions', 'queries', 'qa', 'qa_pairs', 'asks', 'prompts')
SEARCH_KEYS = ('searches', 'search_requests', 'retrieval_requests', 'search_tasks', 'retrieval_tasks')
NOTE_KEYS = ('version_notes', 'administrative_notes', 'admin_notes', 'admin_version_notes', 'version_history', 'revision_notes', 'version_relations')
OPERATION_KEYS = ('operations', 'operation_requests', 'requested_operations', 'index_operations', 'recovery_operations')
CONTRACT_KEYS = ('output_contract', 'contract', 'output', 'output_schema', 'required_outputs', 'deliverables')
PATH_KEYS = ('path', 'file', 'filename', 'relpath', 'rel_path', 'file_path', 'source_path', 'name', 'key', 'href')
Q_TEXT_KEYS = ('question', 'query', 'q', 'text', 'prompt', 'ask', 'request', 'question_text', 'query_text', 'prompt_text', 'title')
Q_ID_KEYS = ('id', 'qid', 'query_id', 'question_id', 'search_id', 'request_id', 'item_id', 'name', 'key')
Q_K_KEYS = ('top_k', 'k', 'limit', 'n')
Q_SCOPE_KEYS = ('scope', 'path', 'file', 'files', 'dir', 'directory', 'filter', 'source_scope')
NOTE_TEXT_KEYS = ('note', 'text', 'message', 'comment', 'detail', 'summary', 'description')

def read_text_safe(path):
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise LqError('cannot read file ' + p.name + ': ' + exc.__class__.__name__)
    for enc in ('utf-8-sig', 'utf-16', 'utf-8'):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode('latin-1'), 'latin-1'

def load_json_file(path):
    p = Path(path)
    if not p.is_file():
        raise LqError('input file not found: ' + p.name)
    text, _ = read_text_safe(p)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LqError('invalid JSON in ' + p.name + ' at line ' + str(exc.lineno) + ', column ' + str(exc.colno) + ': ' + exc.msg)

def ci_get(d, names):
    if not isinstance(d, dict):
        return None, None
    lower = {}
    for k in d:
        lower.setdefault(str(k).lower(), k)
    for n in names:
        k = lower.get(str(n).lower())
        if k is not None:
            return d[k], k
    return None, None

def _inline_json(v, limit):
    try:
        s = json.dumps(v, ensure_ascii=False, separators=(', ', ': '))
    except (TypeError, ValueError):
        return None
    return s if len(s) <= limit and '\n' not in s else None

def _render_kv(k, v, indent, comma, out):
    pad = '  ' * indent
    key = json.dumps(str(k), ensure_ascii=False)
    compact = _inline_json({str(k): v}, 260 - len(pad))
    if compact is not None:
        out.append(pad + compact[1:-1] + comma)
        return
    if isinstance(v, dict) and v:
        out.append(pad + key + ': {')
        keys = list(v.keys())
        for i, kk in enumerate(keys):
            _render_kv(kk, v[kk], indent + 1, ',' if i < len(keys) - 1 else '', out)
        out.append(pad + '}' + comma)
    elif isinstance(v, list) and v:
        out.append(pad + key + ': [')
        for i, x in enumerate(v):
            _render_item(x, indent + 1, ',' if i < len(v) - 1 else '', out)
        out.append(pad + ']' + comma)
    else:
        out.append(pad + key + ': ' + json.dumps(v, ensure_ascii=False) + comma)

def _render_item(v, indent, comma, out):
    pad = '  ' * indent
    compact = _inline_json(v, 240 - len(pad))
    if compact is not None:
        out.append(pad + compact + comma)
        return
    if isinstance(v, dict):
        out.append(pad + '{')
        keys = list(v.keys())
        for i, kk in enumerate(keys):
            _render_kv(kk, v[kk], indent + 1, ',' if i < len(keys) - 1 else '', out)
        out.append(pad + '}' + comma)
    elif isinstance(v, list):
        out.append(pad + '[')
        for i, x in enumerate(v):
            _render_item(x, indent + 1, ',' if i < len(v) - 1 else '', out)
        out.append(pad + ']' + comma)
    else:
        out.append(pad + json.dumps(v, ensure_ascii=False) + comma)

def dumps_readable(obj):
    # Deterministic JSON: small containers stay on one line, large ones expand, so result files stay compact yet skimmable.
    out = []
    if isinstance(obj, dict) and obj:
        out.append('{')
        keys = list(obj.keys())
        for i, k in enumerate(keys):
            _render_kv(k, obj[k], 1, ',' if i < len(keys) - 1 else '', out)
        out.append('}')
    elif isinstance(obj, list) and obj:
        out.append('[')
        for i, x in enumerate(obj):
            _render_item(x, 1, ',' if i < len(obj) - 1 else '', out)
        out.append(']')
    else:
        out.append(json.dumps(obj, ensure_ascii=False))
    return '\n'.join(out) + '\n'

def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(dumps_readable(obj), encoding='utf8', newline='\n')
    tmp.replace(p)

def clean_rel(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    if not s or s == '.':
        return None
    if len(s) > 2 and s[1] == ':':
        return s.split('/')[-1]
    return s.strip('/')

def resolve_rel(raw, root, case_dir):
    rel = clean_rel(raw)
    if rel is None:
        return None
    p = Path(rel)
    cands = []
    if p.is_absolute():
        cands.append(p)
    else:
        cands.extend([Path(root) / p, Path(case_dir) / p])
    raw_s = str(raw).strip().replace('\\', '/')
    for prefix in ('/input/', 'input/', '/app/input/', '/app/work/'):
        if raw_s.startswith(prefix):
            rest = raw_s[len(prefix):]
            cands.extend([Path(case_dir) / rest, Path(case_dir).parent / rest, Path(root) / rest])
            break
    for c in cands:
        try:
            if c.exists():
                return c.resolve().relative_to(Path(root).resolve()).as_posix()
        except (OSError, ValueError):
            continue
    m = re.search(r'(?:^|/)(?:input|library)/(.+)$', raw_s)
    if m:
        for base in (case_dir, Path(root)):
            c = base / m.group(1)
            try:
                if c.exists():
                    return c.resolve().relative_to(Path(root).resolve()).as_posix()
            except (OSError, ValueError):
                continue
    if p.is_absolute() or raw_s.startswith('/'):
        return rel.split('/')[-1]
    return rel

def _norm_meta_value(v):
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, str):
        return v[:400]
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, (str, int, float, bool)):
                out.append(x[:200] if isinstance(x, str) else x)
        return out[:20]
    return str(v)[:200]

def _add_meta_map(mapping, st):
    if not isinstance(mapping, dict):
        return
    for k, v in mapping.items():
        rel = clean_rel(k)
        if rel is None:
            continue
        slot = st['raw_meta'].setdefault(rel, {})
        if isinstance(v, dict):
            for mk, mv in v.items():
                slot[str(mk).lower()] = _norm_meta_value(mv)
        else:
            slot.setdefault('note', _norm_meta_value(v))

def _add_entry(item, st):
    if isinstance(item, str):
        rel = clean_rel(item)
        if rel:
            st['raw_entries'].append({'raw': rel, 'meta': {}})
        return
    if not isinstance(item, dict):
        return
    path_key, _ = ci_get(item, PATH_KEYS)
    meta = {}
    for k, v in item.items():
        lk = str(k).lower()
        if lk == 'metadata' and isinstance(v, dict):
            for mk, mv in v.items():
                meta[str(mk).lower()] = _norm_meta_value(mv)
        elif isinstance(path_key, str) and v == path_key and lk in PATH_KEYS:
            continue
        else:
            meta[lk] = _norm_meta_value(v)
    rel = clean_rel(path_key) if isinstance(path_key, str) else None
    if rel:
        st['raw_entries'].append({'raw': rel, 'meta': meta})

def _add_entries(value, st):
    if isinstance(value, list):
        for item in value:
            _add_entry(item, st)
    elif isinstance(value, dict):
        pk, _ = ci_get(value, PATH_KEYS)
        if isinstance(pk, str):
            _add_entry(value, st)
        else:
            _add_meta_map(value, st)

def _add_aliases(value, st):
    if isinstance(value, dict):
        for a, t in value.items():
            ar = clean_rel(a)
            tr = None
            if isinstance(t, str):
                tr = clean_rel(t)
            elif isinstance(t, dict):
                tgt, _ = ci_get(t, ('target', 'canonical', 'original', 'of', 'path', 'file'))
                if isinstance(tgt, str):
                    tr = clean_rel(tgt)
            if ar and tr:
                st['raw_aliases'][ar] = tr
    elif isinstance(value, list):
        for pair in value:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                ar, tr = clean_rel(pair[0]), clean_rel(pair[1])
            elif isinstance(pair, dict):
                a, _ = ci_get(pair, ('alias', 'copy', 'from', 'source', 'alias_path'))
                t, _ = ci_get(pair, ('target', 'original', 'to', 'canonical', 'target_path'))
                ar = clean_rel(a) if isinstance(a, str) else None
                tr = clean_rel(t) if isinstance(t, str) else None
            else:
                continue
            if ar and tr:
                st['raw_aliases'][ar] = tr

def _add_permissions(value, st):
    if isinstance(value, dict):
        for k, v in value.items():
            rel = clean_rel(k)
            if rel is None:
                continue
            vv = v
            if isinstance(v, dict):
                vv, _ = ci_get(v, ('permission', 'access', 'readable', 'visibility'))
            st['raw_permissions'][rel] = vv
    elif isinstance(value, list):
        for item in value:
            rel = clean_rel(item) if isinstance(item, str) else None
            if rel:
                st['raw_permissions'][rel] = 'restricted'

def _parse_questions(value):
    out = []
    items = value
    if isinstance(items, dict):
        items = []
        for k, v in value.items():
            if isinstance(v, dict):
                cp = dict(v)
                cp.setdefault('id', str(k))
                items.append(cp)
            else:
                items.append({'id': str(k), 'question': str(v)})
    if not isinstance(items, list):
        return out
    for item in items:
        if isinstance(item, str) and item.strip():
            out.append({'id': None, 'question': item.strip(), 'scope': None, 'top_k': None})
        elif isinstance(item, dict):
            text, _ = ci_get(item, Q_TEXT_KEYS)
            if not isinstance(text, str) or not text.strip():
                continue
            qid, _ = ci_get(item, Q_ID_KEYS)
            scope, _ = ci_get(item, Q_SCOPE_KEYS)
            topk, _ = ci_get(item, Q_K_KEYS)
            if isinstance(scope, str):
                scope = [scope]
            elif isinstance(scope, list):
                scope = [str(x) for x in scope]
            else:
                scope = None
            try:
                topk = int(topk) if topk is not None else None
            except (TypeError, ValueError):
                topk = None
            out.append({'id': str(qid) if qid is not None else None, 'question': text.strip(), 'scope': scope, 'top_k': topk})
    return out

NOTE_STRUCT_KEYS = set(NOTE_TEXT_KEYS) | {'newer', 'new_version', 'newer_version', 'new_version_id', 'older', 'old_version', 'older_version', 'old_version_id', 'supersedes', 'replaces', 'replaces_version', 'supersedes_version', 'superseded_by', 'replaced_by', 'file', 'path', 'filename', 'doc', 'document', 'source_file', 'relpath', 'rel_path', 'applies_to', 'doc_path', 'from', 'from_version', 'to', 'to_version', 'version', 'version_id', 'previous', 'previous_version', 'prior_version', 'current_version', 'winner', 'winning_version'}
NOTE_PATH_KEYS = ('file', 'path', 'filename', 'doc', 'document', 'source_file', 'relpath', 'rel_path', 'applies_to', 'doc_path')
OP_ACTION_KEYS = ('action', 'operation', 'op', 'task', 'type', 'kind', 'request', 'command', 'name')
OP_TARGET_KEYS = ('target', 'path', 'file', 'files', 'scope', 'targets', 'directory', 'dir')

def _note_rec(raw, text, newer, older, source, st):
    rec = {'raw': clean_rel(raw) if isinstance(raw, str) else None, 'text': text if isinstance(text, str) else '', 'newer': newer, 'older': older, 'source': source}
    if rec['raw'] or rec['text'] or rec['newer'] or rec['older']:
        st['raw_notes'].append(rec)

def _note_from_dict(item, raw, st, source):
    # One structured note: optional file path, free text, and newer/older version or file tokens.
    text, _ = ci_get(item, NOTE_TEXT_KEYS)
    text = str(text).strip() if isinstance(text, (str, int, float)) else ''
    if raw is None:
        pk, _ = ci_get(item, NOTE_PATH_KEYS)
        if isinstance(pk, str):
            raw = pk
    newer = None
    older = None
    fwd, _ = ci_get(item, ('newer', 'new_version', 'newer_version', 'new_version_id', 'current_version', 'winner', 'winning_version', 'to', 'to_version'))
    if fwd is not None and str(fwd).strip():
        newer = str(fwd).strip()
    bwd, _ = ci_get(item, ('older', 'old_version', 'older_version', 'old_version_id', 'previous', 'previous_version', 'prior_version', 'loser', 'from', 'from_version'))
    if bwd is not None and str(bwd).strip():
        older = str(bwd).strip()
    sup, _ = ci_get(item, ('supersedes', 'replaces', 'replaces_version', 'supersedes_version'))
    sby, _ = ci_get(item, ('superseded_by', 'replaced_by'))
    ver, _ = ci_get(item, ('version', 'version_id'))
    if sup is not None and str(sup).strip():
        base = clean_rel(raw) if isinstance(raw, str) else None
        if newer is None:
            newer = base
        if older is None:
            older = str(sup).strip()
    if sby is not None and str(sby).strip():
        if newer is None:
            newer = str(sby).strip()
        if older is None and isinstance(raw, str):
            older = clean_rel(raw)
    if ver is not None and str(ver).strip() and isinstance(raw, str) is False:
        if sup is not None and newer is None:
            newer = str(ver).strip()
        if sby is not None and older is None:
            older = str(ver).strip()
    _note_rec(raw, text, newer, older, source, st)

def _add_notes(value, st, source):
    # Accepts free text, lists, path -> note maps and structured note objects.
    if isinstance(value, str):
        if value.strip():
            _note_rec(None, value.strip(), None, None, source, st)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, (list, tuple)) and len(item) == 2 and all(isinstance(x, str) for x in item):
                _note_rec(None, '', item[0].strip(), item[1].strip(), source, st)
            else:
                _add_notes(item, st, source)
        return
    if not isinstance(value, dict):
        return
    low = {str(k).lower() for k in value.keys()}
    if low & NOTE_STRUCT_KEYS:
        _note_from_dict(value, None, st, source)
        return
    for k, v in value.items():
        kr = clean_rel(k) if isinstance(k, str) else None
        if isinstance(v, dict):
            _note_from_dict(v, kr, st, source)
        elif isinstance(v, str) and v.strip():
            _note_rec(kr, v.strip(), None, None, source, st)
        elif isinstance(v, (list, tuple)):
            _add_notes(v, st, source)

def _parse_operations(value, st, source):
    # Requested operations become auditable step records; unknown actions are reported, never guessed.
    items = []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    elif isinstance(value, dict):
        low = {str(k).lower() for k in value.keys()}
        if low & set(OP_ACTION_KEYS):
            items = [value]
        else:
            for k, v in value.items():
                if isinstance(v, dict):
                    cp = dict(v)
                    cp.setdefault('id', str(k))
                    items.append(cp)
                elif isinstance(v, str):
                    items.append({'id': str(k), 'action': v})
    for item in items:
        rec = {'id': None, 'action': '', 'target': None, 'params': {}, 'source': source}
        if isinstance(item, str):
            rec['action'] = item.strip().lower()
        elif isinstance(item, dict):
            act, _ = ci_get(item, OP_ACTION_KEYS)
            oid, _ = ci_get(item, Q_ID_KEYS)
            tgt, _ = ci_get(item, OP_TARGET_KEYS)
            rec['action'] = str(act).strip().lower() if isinstance(act, str) else ''
            rec['id'] = str(oid) if oid is not None else None
            if isinstance(tgt, (str, list)):
                rec['target'] = tgt
            skip = set(OP_ACTION_KEYS) | set(Q_ID_KEYS) | set(OP_TARGET_KEYS)
            params = {}
            for k, v in item.items():
                lk = str(k).lower()
                if lk in skip:
                    continue
                if lk == 'params' and isinstance(v, dict):
                    for pk, pv in v.items():
                        params[str(pk).lower()] = _norm_meta_value(pv)
                    continue
                params[lk] = _norm_meta_value(v)
            rec['params'] = params
        if not rec['action']:
            rec['action'] = 'unspecified'
        if not rec['id']:
            rec['id'] = 'op%d' % (len(st['op_requests']) + 1)
        st['op_requests'].append(rec)

def _consume_container(data, st, is_case):
    if not isinstance(data, dict):
        return
    for k in list(data.keys()):
        lk = str(k).lower()
        v = data[k]
        if is_case and lk in LIB_KEYS:
            continue
        if lk in ENTRY_KEYS:
            _add_entries(v, st)
        elif lk in META_KEYS:
            _add_meta_map(v, st)
        elif lk in ('aliases', 'alias_map', 'duplicate_aliases'):
            _add_aliases(v, st)
        elif lk in ('permissions', 'access', 'restrictions', 'access_control'):
            _add_permissions(v, st)
        elif lk in ('restricted', 'denied', 'blocked', 'unreadable', 'inaccessible', 'restricted_files'):
            _add_permissions(v, st)
        elif lk in NOTE_KEYS:
            _add_notes(v, st, lk)
        elif lk in SEARCH_KEYS:
            parsed_s = _parse_questions(v)
            st['searches'].extend(parsed_s)
            if is_case and lk == 'searches':
                st['questions'].extend(parsed_s)
        elif lk in OPERATION_KEYS:
            _parse_operations(v, st, lk)
        elif is_case and lk in QUESTION_KEYS:
            st['questions'].extend(_parse_questions(v))
        elif is_case and lk in CONTRACT_KEYS and st.get('contract_raw') is None:
            st['contract_raw'] = v

def _probe_library_value(v, root, case_dir, st, warnings, key):
    if isinstance(v, str):
        s = v.strip()
        if not s or len(s) > 400 or '\n' in s:
            return root
        p = Path(s)
        if not p.is_absolute():
            p = case_dir / p
        if p.is_dir():
            return root if root is not None else p
        if p.is_file():
            try:
                data = load_json_file(p)
            except LqError as exc:
                warnings.append('library_manifest_error: ' + str(exc))
                return root
            if isinstance(data, list):
                _add_entries(data, st)
            elif isinstance(data, dict):
                _consume_container(data, st, False)
                sub_root, _ = ci_get(data, ('root', 'dir', 'directory', 'path', 'base'))
                if isinstance(sub_root, str):
                    sp = Path(sub_root)
                    if not sp.is_absolute():
                        sp = p.parent / sp
                    if sp.is_dir():
                        return root if root is not None else sp
            return root
        warnings.append('library_key_path_missing: ' + key)
        return root
    if isinstance(v, list):
        _add_entries(v, st)
        return root
    if isinstance(v, dict):
        sub_root, _ = ci_get(v, ('root', 'dir', 'directory', 'path', 'base'))
        if isinstance(sub_root, str):
            sp = Path(sub_root)
            if not sp.is_absolute():
                sp = case_dir / sp
            if sp.is_dir():
                root = root if root is not None else sp
        entries_v, _ = ci_get(v, list(ENTRY_KEYS))
        if entries_v is not None:
            _add_entries(entries_v, st)
        else:
            _add_meta_map(v, st)
        av, _ = ci_get(v, ('aliases',))
        if av is not None:
            _add_aliases(av, st)
        pv, _ = ci_get(v, ('permissions', 'access', 'restrictions'))
        if pv is not None:
            _add_permissions(pv, st)
        nv, _ = ci_get(v, NOTE_KEYS)
        if nv is not None:
            _add_notes(nv, st, 'library')
        sv, _ = ci_get(v, SEARCH_KEYS)
        if sv is not None:
            st['searches'].extend(_parse_questions(sv))
        ov, _ = ci_get(v, OPERATION_KEYS)
        if ov is not None:
            _parse_operations(ov, st, 'library')
    return root

def _norm_contract(raw):
    out = {'raw': raw, 'required_fields': [], 'template': None}
    if raw is None:
        return out
    if isinstance(raw, list):
        names = []
        for x in raw:
            if isinstance(x, (str, int, float)):
                names.append(str(x))
            elif isinstance(x, dict):
                nm, _ = ci_get(x, ('name', 'field', 'key', 'id', 'path', 'output'))
                if isinstance(nm, str) and nm.strip():
                    names.append(nm.strip())
        out['required_fields'] = names
        return out
    if not isinstance(raw, dict):
        return out
    ignored = {'notes', 'note', 'description', 'rules', 'example', 'version', 'format', 'comment', 'instructions', 'required_fields', 'required', 'fields', 'must_include', 'keys'}
    holder, _ = ci_get(raw, ('required_fields', 'required', 'fields', 'must_include', 'keys'))
    if isinstance(holder, list):
        names = []
        for x in holder:
            if isinstance(x, (str, int, float)):
                names.append(str(x))
            elif isinstance(x, dict):
                nm, _ = ci_get(x, ('name', 'field', 'key', 'id', 'path', 'output'))
                if isinstance(nm, str) and nm.strip():
                    names.append(nm.strip())
        out['required_fields'] = names
    elif isinstance(holder, dict):
        out['required_fields'] = [str(x) for x in holder.keys()]
        out['template'] = {str(k): v for k, v in holder.items()}
    else:
        out['required_fields'] = [str(k) for k in raw.keys() if str(k).lower() not in ignored]
        out['template'] = {str(k): v for k, v in raw.items() if str(k).lower() not in ignored}
    seen = []
    for f in out['required_fields']:
        if f and f not in seen:
            seen.append(f)
    out['required_fields'] = seen
    return out

def _load_question_file(path, warnings):
    suffix = path.suffix.lower()
    try:
        if suffix == '.json':
            data = load_json_file(path)
            if isinstance(data, dict):
                qv, _ = ci_get(data, QUESTION_KEYS)
                if qv is not None:
                    data = qv
            return _parse_questions(data)
        if suffix == '.jsonl':
            items = []
            text, _ = read_text_safe(path)
            for line in text.splitlines():
                if not line.strip():
                    continue
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    warnings.append('question_line_skipped: ' + path.name)
            return _parse_questions(items)
        if suffix == '.csv':
            text, _ = read_text_safe(path)
            items = []
            for row in csv.DictReader(text.splitlines()):
                low = {}
                for k, v in row.items():
                    if k is not None:
                        low[str(k).lower()] = v
                q = low.get('question') or low.get('query') or low.get('text')
                if q:
                    items.append({'id': low.get('id') or low.get('qid'), 'question': q, 'scope': low.get('scope')})
            return _parse_questions(items)
    except (LqError, csv.Error) as exc:
        warnings.append('question_file_error: ' + str(exc))
    return []

def _fallback_root(case_dir, st):
    if st['raw_entries'] or st['raw_meta']:
        return case_dir
    skip = set(CASE_NAMES) | set(ROLE_NAMES) | set(EXTRA_SKIP)
    def has_docs(base):
        try:
            for x in Path(base).rglob('*'):
                if x.is_file() and x.name.lower() not in skip:
                    return True
        except OSError:
            return False
        return False
    if has_docs(case_dir):
        return case_dir
    for name in LIB_DIR_CANDIDATES:
        p = case_dir / name
        if p.is_dir() and has_docs(p):
            return p
    return case_dir

def _acceptable_root(cand, case_dir):
    # A library root must not be the filesystem root and must not be a strict ancestor of the case directory
    # (such a directory would sweep harness inputs or outputs into the inventory); the case directory itself is allowed.
    try:
        rp = Path(cand).resolve()
        cd = Path(case_dir).resolve()
    except OSError:
        return False
    if rp.parent == rp:
        return False
    if rp != cd and rp in cd.parents:
        return False
    return True

def detect_case(case_path, library_override=None):
    case_path = Path(case_path)
    case = load_json_file(case_path)
    if not isinstance(case, dict):
        raise LqError('case file must contain a JSON object: ' + case_path.name)
    case_dir = case_path.parent
    warnings = []
    st = {'raw_entries': [], 'raw_meta': {}, 'raw_aliases': {}, 'raw_permissions': {}, 'questions': [], 'searches': [], 'raw_notes': [], 'op_requests': [], 'contract_raw': None}
    root = None
    lower_map = {}
    for k in case.keys():
        lower_map.setdefault(str(k).lower(), k)
    for lk in LIB_KEYS:
        if lk not in lower_map:
            continue
        v = case[lower_map[lk]]
        if root is None and isinstance(v, str) and v.strip() and len(v) <= 400 and '\n' not in v:
            cand = Path(v.strip())
            if not cand.is_absolute():
                cand = case_dir / cand
            if cand.is_dir() and not _acceptable_root(cand, case_dir):
                warnings.append('library_key_skipped_not_library_root: ' + lk)
                continue
        root = _probe_library_value(v, root, case_dir, st, warnings, lk)
    _consume_container(case, st, True)
    if library_override is not None:
        root = Path(library_override)
        if not root.is_absolute():
            root = Path.cwd() / root
        st['raw_entries'] = []
        st['raw_meta'] = {}
        warnings.append('library_override_applied')
    if root is None:
        root = _fallback_root(case_dir, st)
    root = Path(root)
    if not root.exists():
        warnings.append('library_root_missing')
    manifest_paths = []
    for rn in ROLE_NAMES:
        mp = root / rn
        try:
            if mp.is_file() and mp.resolve() != case_path.resolve():
                data = load_json_file(mp)
                manifest_paths.append(rn)
                if isinstance(data, list):
                    _add_entries(data, st)
                else:
                    _consume_container(data, st, False)
        except (LqError, OSError) as exc:
            warnings.append('manifest_parse_error: ' + rn + ': ' + str(exc))
    if not st['questions']:
        for qn in ('questions.json', 'questions.jsonl', 'questions.csv'):
            qp = case_dir / qn
            if qp.is_file():
                st['questions'].extend(_load_question_file(qp, warnings))
                if st['questions']:
                    break
    if not st['questions']:
        single, _ = ci_get(case, ('question', 'query', 'prompt', 'ask'))
        if isinstance(single, str) and single.strip():
            st['questions'].append({'id': None, 'question': single.strip(), 'scope': None, 'top_k': None})
    if not st['questions'] and st['searches']:
        st['questions'] = [dict(s) for s in st['searches']]
        warnings.append('questions_from_searches')
    qs = []
    for i, q in enumerate(st['questions'], 1):
        rec = dict(q)
        if not rec.get('id'):
            rec['id'] = 'q%d' % i
        qs.append(rec)
    ss = []
    for i, s in enumerate(st['searches'], 1):
        rec = dict(s)
        if not rec.get('id'):
            rec['id'] = 's%d' % i
        ss.append(rec)
    entries = []
    seen = {}
    for e in st['raw_entries']:
        rel = resolve_rel(e['raw'], root, case_dir)
        if rel is None:
            continue
        if rel in seen:
            seen[rel]['meta'].update(e['meta'])
            continue
        rec = {'path': rel, 'meta': dict(e['meta']), 'listed': True}
        seen[rel] = rec
        entries.append(rec)
    meta_overrides = {}
    for raw, meta in st['raw_meta'].items():
        rel = resolve_rel(raw, root, case_dir)
        if rel:
            meta_overrides.setdefault(rel, {}).update(meta)
    for rec in entries:
        meta_overrides.setdefault(rec['path'], {}).update(rec['meta'])
    aliases = {}
    for a, t in st['raw_aliases'].items():
        ra = resolve_rel(a, root, case_dir)
        rt = resolve_rel(t, root, case_dir)
        if ra and rt:
            aliases[ra] = rt
    permissions = {}
    for raw, v in st['raw_permissions'].items():
        rel = resolve_rel(raw, root, case_dir)
        if rel:
            permissions[rel] = v
    case_id, _ = ci_get(case, ('case_id', 'caseId', 'id', 'name'))
    if not isinstance(case_id, str) or not case_id.strip():
        case_id = case_path.stem
    raw_contract = st['contract_raw']
    if raw_contract is None:
        raw_contract = ci_get(case, CONTRACT_KEYS)[0]
    contract = _norm_contract(raw_contract)
    task_text = None
    tp = case_dir / 'task.md'
    if tp.is_file():
        try:
            task_text, _ = read_text_safe(tp)
        except LqError:
            task_text = None
    if not root.is_dir():
        warnings.append('library_root_not_a_directory')
    skip_rel = []
    try:
        if root.is_dir() and root.resolve() == case_dir.resolve():
            for nm in (case_path.name, 'case.json', 'task.md', 'expected.json', 'answers.json', 'schema.json'):
                if (case_dir / nm).is_file() and nm not in skip_rel:
                    skip_rel.append(nm)
    except OSError:
        skip_rel = []
    return {'case': case, 'case_id': str(case_id), 'case_dir': case_dir, 'library_root': root, 'entries': entries, 'meta_overrides': meta_overrides, 'aliases': aliases, 'permissions': permissions, 'questions': qs, 'searches': ss, 'notes': st['raw_notes'], 'operation_requests': st['op_requests'], 'contract': contract, 'task_text': task_text, 'manifest_paths': manifest_paths, 'skip_rel': skip_rel, 'warnings': warnings, 'listed_any': bool(entries)}
