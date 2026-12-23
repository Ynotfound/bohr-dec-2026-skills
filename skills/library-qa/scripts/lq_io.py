'''Input loading and schema auto-detection for library-qa.

Standard library only, offline and deterministic. Malformed inputs raise
LqError with a readable diagnostic instead of crashing.
'''
import csv
import json
from pathlib import Path

class LqError(Exception):
    '''Readable diagnostic for bad or missing inputs.'''

CASE_NAMES = ('case.json', 'task.md', 'questions.json', 'questions.jsonl', 'questions.csv')
ROLE_NAMES = ('metadata.json', 'manifest.json', 'index.json', 'library.json', 'inventory.json')
LIB_DIR_CANDIDATES = ('library', 'files', 'materials', 'docs', 'documents', 'corpus', 'data')
LIB_KEYS = ('library_root', 'library_dir', 'library_path', 'library', 'materials_dir', 'materials_root', 'materials', 'corpus_dir', 'corpus', 'files_dir', 'documents_dir', 'docs_dir', 'input_dir', 'root_dir', 'root', 'workspace')
ENTRY_KEYS = ('files', 'documents', 'docs', 'entries', 'records', 'library_files', 'items')
META_KEYS = ('metadata', 'meta', 'file_metadata', 'catalog', 'catalog_metadata')
QUESTION_KEYS = ('questions', 'queries', 'searches', 'qa', 'qa_pairs', 'asks', 'prompts')
PATH_KEYS = ('path', 'file', 'filename', 'relpath', 'rel_path', 'name', 'key', 'href')
Q_TEXT_KEYS = ('question', 'query', 'q', 'text', 'prompt', 'ask', 'title', 'request')
Q_ID_KEYS = ('id', 'qid', 'query_id', 'question_id', 'name', 'key')
Q_K_KEYS = ('top_k', 'k', 'limit', 'n')
Q_SCOPE_KEYS = ('scope', 'path', 'file', 'files', 'dir', 'directory', 'filter', 'source_scope')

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

def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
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
    cands = [p] if p.is_absolute() else [Path(root) / p, Path(case_dir) / p]
    for c in cands:
        try:
            if c.exists():
                return c.resolve().relative_to(Path(root).resolve()).as_posix()
        except (OSError, ValueError):
            continue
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
        elif is_case and lk in QUESTION_KEYS:
            st['questions'].extend(_parse_questions(v))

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
    return root

def _norm_contract(raw):
    out = {'raw': raw, 'required_fields': [], 'template': None}
    if raw is None:
        return out
    if isinstance(raw, list):
        out['required_fields'] = [str(x) for x in raw if isinstance(x, (str, int, float))]
        return out
    if not isinstance(raw, dict):
        return out
    ignored = {'notes', 'note', 'description', 'rules', 'example', 'version', 'format', 'comment', 'instructions', 'required_fields', 'required', 'fields', 'must_include', 'keys'}
    holder, _ = ci_get(raw, ('required_fields', 'required', 'fields', 'must_include', 'keys'))
    if isinstance(holder, list):
        out['required_fields'] = [str(x) for x in holder]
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
    skip = set(CASE_NAMES) | set(ROLE_NAMES)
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

def detect_case(case_path, library_override=None):
    case_path = Path(case_path)
    case = load_json_file(case_path)
    if not isinstance(case, dict):
        raise LqError('case file must contain a JSON object: ' + case_path.name)
    case_dir = case_path.parent
    warnings = []
    st = {'raw_entries': [], 'raw_meta': {}, 'raw_aliases': {}, 'raw_permissions': {}, 'questions': []}
    root = None
    for k in list(case.keys()):
        lk = str(k).lower()
        if lk in LIB_KEYS:
            root = _probe_library_value(case[k], root, case_dir, st, warnings, lk)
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
    qs = []
    for i, q in enumerate(st['questions'], 1):
        rec = dict(q)
        if not rec.get('id'):
            rec['id'] = 'q%d' % i
        qs.append(rec)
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
    contract = _norm_contract(ci_get(case, ('output_contract', 'contract', 'output'))[0])
    task_text = None
    tp = case_dir / 'task.md'
    if tp.is_file():
        try:
            task_text, _ = read_text_safe(tp)
        except LqError:
            task_text = None
    if not root.is_dir():
        warnings.append('library_root_not_a_directory')
    return {'case': case, 'case_id': str(case_id), 'case_dir': case_dir, 'library_root': root, 'entries': entries, 'meta_overrides': meta_overrides, 'aliases': aliases, 'permissions': permissions, 'questions': qs, 'contract': contract, 'task_text': task_text, 'manifest_paths': manifest_paths, 'warnings': warnings, 'listed_any': bool(entries)}
