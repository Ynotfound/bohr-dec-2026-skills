'''Library inventory, metadata, permissions, duplicates and version relations.'''
import difflib
import hashlib
import os
import re
import stat
from pathlib import Path

import lq_extract
import lq_io

KEY_ALIASES = {
    'author': 'authors', 'authors': 'authors', 'creator': 'authors', 'created_by': 'authors',
    'title': 'title',
    'date': 'date', 'created': 'date', 'modified': 'date', 'updated': 'date',
    'year': 'year',
    'status': 'status', 'state': 'status',
    'version': 'version', 'ver': 'version', 'version_label': 'version',
    'doc_id': 'doc_id', 'document_id': 'doc_id', 'group': 'doc_group', 'series': 'doc_group',
    'work': 'doc_group', 'work_id': 'doc_group', 'record_id': 'doc_group', 'version_group': 'doc_group',
    'alias_of': 'alias_of', 'duplicate_of': 'alias_of', 'same_as': 'alias_of', 'copy_of': 'alias_of',
    'supersedes': 'supersedes', 'replaces': 'supersedes', 'previous': 'supersedes', 'previous_version': 'supersedes',
    'superseded_by': 'superseded_by', 'replaced_by': 'superseded_by',
    'permission': 'permission', 'access': 'permission', 'visibility': 'permission', 'access_level': 'permission',
    'readable': 'readable',
    'source': 'source', 'origin': 'source', 'provenance': 'source', 'url': 'source', 'uri': 'source',
    'doi': 'doi',
    'tags': 'tags', 'keywords': 'tags',
    'type': 'type', 'category': 'type', 'media_type': 'type',
    'notes': 'notes', 'note': 'notes', 'comment': 'notes',
}
STATUS_ACTIVE = {'active', 'current', 'final', 'published', 'authoritative', 'approved', 'released'}
STATUS_INACTIVE = {'superseded', 'archived', 'deprecated', 'obsolete', 'old', 'replaced', 'outdated', 'retracted'}
STATUS_DRAFT = {'draft', 'preprint', 'working', 'wip', 'review'}
RESTRICTED_VALUES = {'restricted', 'denied', 'deny', 'no', 'none', 'false', 'blocked', 'confidential', 'private', 'embargoed', 'unreadable', 'closed', 'forbidden', 'limited'}
COPY_NAME_RE = re.compile(r'(?:\(\d+\)|\bcopy\b|\bduplicate\b|副本|拷贝)', re.I)
VERSION_NAME_RE = re.compile(r'(?:^|[_\-\s.])(?:v|ver|rev|version)[_\-\s.]?(\d+(?:[._]\d+)*)(?=$|[_\-\s.])', re.I)
REL_VERBS = r'(?:supersedes|supersede|replaces|replace|obsoletes|overrides|takes\s+over|in\s+place\s+of|取代|替代|替换|覆盖|代替|更新为|更新)'
REL_RE = re.compile(r'(?i)(?:版本\s*)?(?:v(?:ersion)?\s*)?(\d+(?:\.\d+)+|\d+)\s*(?:版)?\s*' + REL_VERBS + r'\s*(?:版本\s*)?(?:v(?:ersion)?\s*)?(\d+(?:\.\d+)+|\d+)')
REL_FILE_RE = re.compile(r'([\w.\-]+\.\w+)\s*(?:版)?\s*' + REL_VERBS + r'\s*([\w.\-]+\.\w+)', re.I)

def normalize_metadata(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        lk = str(k).strip().lower()
        canon = KEY_ALIASES.get(lk, lk)
        if canon in ('tags', 'authors') and isinstance(v, str):
            v = [x.strip() for x in re.split(r'[,;]', v) if x.strip()]
        elif isinstance(v, str):
            v = v.strip()[:400]
        out[canon] = v
    return out

def parse_version(v):
    if v is None:
        return None
    s = str(v).strip().lower()
    m = re.search(r'(\d+(?:[._-]\d+)*)', s)
    if not m:
        return None
    out = []
    for part in re.split(r'[._-]', m.group(1)):
        try:
            out.append(int(part))
        except ValueError:
            return None
    return tuple(out) if out else None

def version_from_name(name):
    m = VERSION_NAME_RE.search(Path(name).stem)
    if m:
        return parse_version(m.group(1))
    return None

def base_doc_key(name):
    s = Path(name).stem.lower()
    s = re.sub(r'\(\d+\)', ' ', s)
    s = VERSION_NAME_RE.sub(' ', s)
    s = re.sub(r'(?:^|[\s_\-.]+)(?:v|ver|rev|version)[_\-\s.]?\d+(?:[._]\d+)*', ' ', s)
    s = re.sub(r'(?:^|[\s_\-.]+)(?:final|copy|copy-of|duplicate|old|draft|final-version|副本|拷贝)(?=$|[\s_\-.])', ' ', s)
    s = re.sub(r'[\s_.\-]+', '-', s).strip('-')
    return s or 'document'

def split_refs(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value]
    return [x.strip() for x in re.split(r'[,;]', str(value)) if x.strip()]

def is_restricted(perm_value):
    if perm_value is None:
        return False
    if isinstance(perm_value, bool):
        return not perm_value
    if isinstance(perm_value, (int, float)):
        return perm_value == 0
    return str(perm_value).strip().lower() in RESTRICTED_VALUES

def walk_files(root):
    root = Path(root)
    out = []
    symlinks = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        dp = Path(dirpath)
        keep = []
        for d in dirnames:
            if (dp / d).is_symlink():
                symlinks.append((dp / d).relative_to(root).as_posix())
            else:
                keep.append(d)
        dirnames[:] = keep
        for fn in filenames:
            p = dp / fn
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                symlinks.append(rel)
                continue
            out.append((rel, p))
    out.sort(key=lambda x: x[0])
    return out, sorted(symlinks)

MAX_READ_BYTES = 64 * 1024 * 1024

def _build_path_lookup(paths):
    exact = {}
    by_lower = {}
    by_base = {}
    for p in paths:
        exact[p] = p
        by_lower[p.lower()] = p
        by_base.setdefault(p.split('/')[-1].lower(), []).append(p)
    return exact, by_lower, by_base

def _remap_path(raw, lookup, warnings, label):
    # Map manifest or metadata keys written as bare names or foreign prefixes onto real disk paths.
    if not isinstance(raw, str) or not raw.strip():
        return raw
    exact, by_lower, by_base = lookup
    s = raw.strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    s = s.strip('/')
    if not s:
        return raw
    if s in exact:
        return s
    low = s.lower()
    if low in by_lower:
        if by_lower[low] != s:
            warnings.append(label + '_resolved_case_insensitive: ' + s)
        return by_lower[low]
    cands = sorted(p for p in exact if p.lower().endswith('/' + low))
    if len(cands) == 1:
        warnings.append(label + '_resolved_by_suffix: ' + s)
        return cands[0]
    cands = by_base.get(low.split('/')[-1], [])
    if len(cands) == 1:
        warnings.append(label + '_resolved_by_name: ' + s)
        return cands[0]
    return s

def match_file(value, files):
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip().replace('\\', '/')
    while s.startswith('./'):
        s = s[2:]
    for f in files:
        if f['path'] == s:
            return f['path']
    base = s.split('/')[-1].lower()
    for f in files:
        if f['name'].lower() == base or f['path'].lower().endswith('/' + s.lower()):
            return f['path']
    kv = parse_version(s)
    if kv is not None:
        cands = [f['path'] for f in files if f.get('version_key') == list(kv)]
        if len(cands) == 1:
            return cands[0]
    return None

def ver_tuple(rec):
    vk = parse_version(rec['metadata'].get('version'))
    if vk is None:
        vk = version_from_name(rec['name'])
    return vk

def _base_record(rel, size, mode):
    p = Path(rel)
    return {
        'id': None, 'path': rel, 'dir': p.parent.as_posix(), 'name': p.name, 'ext': p.suffix.lower(),
        'kind': lq_extract.classify(p.name), 'role': 'document', 'size': size, 'mode': mode,
        'sha256': None, 'hash_status': 'pending', 'readable': False, 'permission': 'allowed',
        'text_status': 'pending', 'extractor': None, 'encoding': None, 'paragraph_count': 0,
        'title': p.stem, 'metadata': {}, 'doc_group': None, 'version_label': None, 'version_key': None,
        'version_state': None, 'authority': None, 'is_active': False, 'searchable': False,
        'duplicate_of': None, 'alias_of': None, 'superseded_by': None, 'authority_reason': None,
        'listed': None, 'warnings': [],
    }

def _resolve_note_token(tok, file_path, files):
    # Resolve a version label or file reference to one library path, preferring the note's document group.
    if not isinstance(tok, str) or not tok.strip():
        return None
    s = tok.strip()
    file_like = bool(re.search(r'\.\w+$', s)) or ('/' in s)
    ctx = None
    if isinstance(file_path, str):
        for f in files:
            if f['path'] == file_path:
                ctx = f.get('doc_group')
                break
    mf = match_file(s, files)
    if mf is not None and file_like:
        return mf
    tup = parse_version(s)
    if tup is not None:
        cands = [f['path'] for f in files if ver_tuple(f) == tup and not f.get('duplicate_of')]
        if ctx is not None:
            in_ctx = [p for p in cands if any(f['path'] == p and f.get('doc_group') == ctx for f in files)]
            if in_ctx:
                cands = in_ctx
        if len(cands) == 1:
            return cands[0]
        if len(cands) > 1:
            return None
    return mf

def _versionish(text):
    low = (text or '').lower()
    for w in ('version', 'supersed', 'replaces', 'replaced', 'authoritative', 'deprecat', 'archiv', 'current', 'active'):
        if w in low:
            return True
    for w in ('版本', '取代', '替代', '替换', '覆盖', '代替', '作废', '现行', '权威', '最新', '旧版', '新版'):
        if w in (text or ''):
            return True
    return False

def _extract_admin_notes(files, paras, input_notes=None):
    notes = []
    for rec in files:
        if rec['path'] not in paras:
            continue
        for p in paras[rec['path']]:
            text = p.get('text', '')
            found = False
            for m in REL_RE.finditer(text):
                a = parse_version(m.group(1))
                b = parse_version(m.group(2))
                if a and b:
                    notes.append({'file': rec['path'], 'paragraph': p.get('i'), 'quote': m.group(0), 'supersedes': m.group(1), 'supersedes_tuple': list(a), 'from': m.group(2), 'from_tuple': list(b)})
                    found = True
            if not found:
                for m in REL_FILE_RE.finditer(text):
                    notes.append({'file': rec['path'], 'paragraph': p.get('i'), 'quote': m.group(0), 'supersedes_file': m.group(1), 'from_file': m.group(2)})
    for item in (input_notes or []):
        if not isinstance(item, dict):
            continue
        text = item.get('text') or ''
        src = item.get('source') or 'input_note'
        raw = item.get('raw')
        resolved = match_file(raw, files) if isinstance(raw, str) else None
        newer = item.get('newer')
        older = item.get('older')
        if newer and older:
            notes.append({'file': resolved, 'paragraph': None, 'quote': text or (str(newer) + ' -> ' + str(older)), 'supersedes': str(newer), 'from': str(older), 'supersedes_token': str(newer), 'from_token': str(older), 'source': src, 'input_note': True})
            continue
        matched = False
        for m in REL_RE.finditer(text):
            a = parse_version(m.group(1))
            b = parse_version(m.group(2))
            if a and b:
                notes.append({'file': resolved, 'paragraph': None, 'quote': m.group(0), 'supersedes': m.group(1), 'supersedes_tuple': list(a), 'from': m.group(2), 'from_tuple': list(b), 'source': src, 'input_note': True})
                matched = True
        if matched:
            continue
        for m in REL_FILE_RE.finditer(text):
            notes.append({'file': resolved, 'paragraph': None, 'quote': m.group(0), 'supersedes_file': m.group(1), 'from_file': m.group(2), 'source': src, 'input_note': True})
            matched = True
        if matched:
            continue
        if text and _versionish(text):
            notes.append({'file': resolved, 'paragraph': None, 'quote': text[:240], 'source': src, 'input_note': True, 'informational': True})
    return notes

def _family_sort_key(rec):
    vk = ver_tuple(rec) or ()
    date = rec['metadata'].get('date') or rec['metadata'].get('year') or ''
    return (vk, str(date), rec['path'])

def _diff_family(fam, paras):
    diffs = []
    ordered = sorted(fam, key=_family_sort_key)
    for a, b in zip(ordered, ordered[1:]):
        ta = [p['text'] for p in paras.get(a['path'], [])]
        tb = [p['text'] for p in paras.get(b['path'], [])]
        sm = difflib.SequenceMatcher(a=ta, b=tb, autojunk=False)
        added = removed = changed = 0
        samples = []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == 'equal':
                continue
            if tag == 'insert':
                added += j2 - j1
                for k in range(j1, min(j2, j1 + 4)):
                    if len(samples) < 8:
                        samples.append({'change': 'added', 'to_paragraph': k + 1, 'after': tb[k][:240]})
            elif tag == 'delete':
                removed += i2 - i1
                for k in range(i1, min(i2, i1 + 4)):
                    if len(samples) < 8:
                        samples.append({'change': 'removed', 'from_paragraph': k + 1, 'before': ta[k][:240]})
            else:
                changed += max(i2 - i1, j2 - j1)
                for k in range(max(i2 - i1, j2 - j1)):
                    if len(samples) < 8:
                        item = {'change': 'changed'}
                        if i1 + k < i2:
                            item['from_paragraph'] = i1 + k + 1
                            item['before'] = ta[i1 + k][:240]
                        if j1 + k < j2:
                            item['to_paragraph'] = j1 + k + 1
                            item['after'] = tb[j1 + k][:240]
                        samples.append(item)
        diffs.append({'from': a['path'], 'to': b['path'], 'added': added, 'removed': removed, 'changed': changed, 'changed_total': added + removed + changed, 'sample': samples})
    return diffs

def scan_library(root, entries=None, meta_overrides=None, aliases=None, permissions=None, warnings=None, notes=None, skip_rel=None):
    root = Path(root)
    entries = list(entries or [])
    meta_overrides = dict(meta_overrides or {})
    aliases = dict(aliases or {})
    permissions = dict(permissions or {})
    warnings = list(warnings or [])
    input_notes = list(notes or [])
    skip_set = set(skip_rel or [])
    failures = []
    files = []
    paras = {}
    metadata_sources = []
    if not root.exists() or not root.is_dir():
        failures.append({'code': 'library_root_missing', 'path': '.', 'message': 'library root is missing or not a directory'})
        relations = {'duplicates': [], 'aliases': [], 'version_groups': [], 'admin_version_notes': []}
        return _assemble(root, files, paras, relations, metadata_sources, failures, warnings)
    disk_files, symlinks = walk_files(root)
    lookup = _build_path_lookup([rel for rel, _ in disk_files])
    remapped = []
    remapped_seen = set()
    for e in entries:
        rel = _remap_path(e.get('path'), lookup, warnings, 'entry_path')
        if rel and rel not in remapped_seen:
            ne = dict(e)
            ne['path'] = rel
            remapped_seen.add(rel)
            remapped.append(ne)
    entries = remapped
    fixed_meta = {}
    for k, v in meta_overrides.items():
        rk = _remap_path(k, lookup, warnings, 'metadata_path')
        if rk:
            fixed_meta.setdefault(rk, {}).update(v)
    meta_overrides = fixed_meta
    fixed_aliases = {}
    for a, t in aliases.items():
        ra = _remap_path(a, lookup, warnings, 'alias_path')
        rt = _remap_path(t, lookup, warnings, 'alias_target')
        if ra and rt:
            fixed_aliases[ra] = rt
    aliases = fixed_aliases
    fixed_perms = {}
    for k, v in permissions.items():
        rk = _remap_path(k, lookup, warnings, 'permission_path')
        if rk:
            fixed_perms[rk] = v
    permissions = fixed_perms
    listed = {e['path'] for e in entries}
    for s in symlinks:
        failures.append({'code': 'symlink_skipped', 'path': s, 'message': 'symbolic links are not followed'})
    found = set()
    for rel, p in disk_files:
        name = p.name
        low = name.lower()
        dir_rel = Path(rel).parent.as_posix()
        if dir_rel == '.' and low in lq_io.ROLE_NAMES:
            try:
                h = hashlib.sha256(p.read_bytes()).hexdigest()
                metadata_sources.append({'path': rel, 'size': p.stat().st_size, 'sha256': h, 'role': 'manifest'})
            except OSError as exc:
                failures.append({'code': 'manifest_read_error', 'path': rel, 'message': exc.__class__.__name__})
            continue
        if dir_rel == '.' and low in lq_io.CASE_NAMES:
            continue
        if dir_rel == '.' and (low in lq_io.EXTRA_SKIP or rel in skip_set):
            continue
        if name.startswith('.') or any(part.startswith('.') for part in Path(rel).parts):
            failures.append({'code': 'hidden_skipped', 'path': rel, 'message': 'hidden files are not indexed'})
            continue
        found.add(rel)
        override = meta_overrides.get(rel, {})
        meta = normalize_metadata(override)
        try:
            st = p.stat()
            size = st.st_size
            mode = stat.S_IMODE(st.st_mode)
        except OSError as exc:
            rec = _base_record(rel, 0, None)
            rec.update({'text_status': 'unreadable', 'readable': False, 'hash_status': 'failed', 'permission': 'unknown', 'listed': rel in listed, 'warnings': ['stat_error: ' + exc.__class__.__name__]})
            files.append(rec)
            failures.append({'code': 'stat_error', 'path': rel, 'message': exc.__class__.__name__})
            continue
        perm_raw = permissions.get(rel)
        if perm_raw is None:
            perm_raw = meta.get('permission')
        if perm_raw is None and 'readable' in meta:
            perm_raw = meta.get('readable')
        restricted = is_restricted(perm_raw)
        mode_restricted = (os.name != 'nt') and ((mode & 0o444) == 0)
        if mode_restricted:
            restricted = True
        rec = _base_record(rel, size, format(mode, '04o'))
        rec['metadata'] = meta
        rec['listed'] = rel in listed
        if restricted:
            rec.update({'text_status': 'restricted', 'readable': False, 'permission': 'restricted', 'hash_status': 'skipped_permission', 'sha256': None, 'extractor': 'none', 'paragraph_count': 0})
            rec['warnings'] = ['content_not_read_due_to_permission']
            if mode_restricted:
                rec['warnings'].append('unix_mode_no_read_bits')
            files.append(rec)
            continue
        if size > MAX_READ_BYTES:
            rec.update({'text_status': 'too_large', 'readable': False, 'permission': 'allowed', 'hash_status': 'skipped_too_large', 'sha256': None, 'paragraph_count': 0, 'extractor': 'none'})
            rec['warnings'] = ['file_exceeds_read_limit']
            files.append(rec)
            failures.append({'code': 'file_too_large', 'path': rel, 'message': 'file size ' + str(size) + ' exceeds read limit ' + str(MAX_READ_BYTES)})
            continue
        try:
            data = p.read_bytes()
        except OSError as exc:
            rec.update({'text_status': 'unreadable', 'readable': False, 'permission': 'allowed', 'hash_status': 'failed', 'sha256': None, 'paragraph_count': 0, 'extractor': 'none'})
            rec['warnings'] = ['read_error: ' + exc.__class__.__name__]
            files.append(rec)
            failures.append({'code': 'read_error', 'path': rel, 'message': exc.__class__.__name__})
            continue
        h = hashlib.sha256(data).hexdigest()
        ext = lq_extract.extract_bytes(name, data, str(p))
        merged = {}
        merged.update(normalize_metadata(ext.get('hints') or {}))
        merged.update(normalize_metadata(ext.get('embedded_meta') or {}))
        merged.update(meta)
        rec['metadata'] = merged
        rec.update({'kind': ext['kind'], 'readable': True, 'permission': 'allowed', 'hash_status': 'computed', 'sha256': h, 'text_status': ext['text_status'], 'extractor': ext['extractor'], 'encoding': ext['encoding'], 'paragraph_count': len(ext['paragraphs']), 'size': len(data), 'warnings': list(ext['warnings'])})
        paras[rel] = ext['paragraphs']
        files.append(rec)
    seen_paths = {f['path'] for f in files}
    for e in entries:
        rel = e['path']
        if rel in seen_paths or rel in found:
            continue
        if (root / rel).is_dir():
            continue
        rec = _base_record(rel, 0, None)
        rec['metadata'] = normalize_metadata(meta_overrides.get(rel, {}))
        rec.update({'text_status': 'missing', 'hash_status': 'missing', 'permission': 'unknown', 'listed': True, 'warnings': ['listed_in_input_but_missing_on_disk']})
        files.append(rec)
        failures.append({'code': 'missing_file', 'path': rel, 'message': 'listed in case input but not present in library'})
    relations = _assign_relations(files, paras, aliases, warnings, input_notes)
    return _assemble(root, files, paras, relations, metadata_sources, failures, warnings)

def _assign_relations(files, paras, aliases, warnings, input_notes=None):
    by_path = {f['path']: f for f in files}
    for rec in files:
        meta = rec['metadata']
        g = meta.get('doc_group') or meta.get('doc_id')
        if isinstance(g, str) and g.strip():
            rec['doc_group'] = 'id:' + g.strip().lower()
        else:
            rec['doc_group'] = 'stem:' + base_doc_key(rec['name'])
        vk = parse_version(meta.get('version'))
        if vk is None:
            vk = version_from_name(rec['name'])
        label = None
        if meta.get('version') is not None and str(meta.get('version')).strip():
            label = str(meta.get('version')).strip()
        elif vk is not None:
            label = 'v' + '.'.join(str(x) for x in vk)
        rec['version_label'] = label
        rec['version_key'] = list(vk) if vk is not None else None
        if rec['title'] == Path(rec['name']).stem:
            t = meta.get('title')
            if isinstance(t, str) and t.strip():
                rec['title'] = t.strip()
            elif paras.get(rec['path']):
                for p in paras[rec['path']]:
                    if p.get('kind') in ('heading', 'html_heading') and p.get('text'):
                        rec['title'] = p['text'].lstrip('# ').strip()[:200]
                        break
    dup_groups = []
    hash_map = {}
    for rec in files:
        if rec['hash_status'] == 'computed' and rec['sha256'] and rec['size'] > 0:
            hash_map.setdefault(rec['sha256'], []).append(rec)
    for h in sorted(hash_map, key=lambda x: sorted(r['path'] for r in hash_map[x])[0]):
        grp = hash_map[h]
        if len(grp) < 2:
            continue
        ordered = sorted(grp, key=lambda r: r['path'])
        scored = sorted(ordered, key=lambda r: (1 if r['text_status'] == 'ok' else 0, 1 if str(r['metadata'].get('status') or '').lower() in STATUS_ACTIVE else 0, 0 if COPY_NAME_RE.search(r['name']) else 1, ver_tuple(r) or ()), reverse=True)
        canonical = scored[0]
        copies = []
        for r in ordered:
            if r is canonical:
                continue
            r['duplicate_of'] = canonical['path']
            r['duplicate_evidence'] = 'identical_sha256'
            copies.append(r['path'])
        dup_groups.append({'sha256': h, 'size': canonical['size'], 'canonical': canonical['path'], 'copies': copies})
    alias_records = []
    alias_map = {}
    for a, t in aliases.items():
        alias_map[a] = (t, 'case_or_manifest_alias_map')
    for rec in files:
        av = rec['metadata'].get('alias_of')
        if isinstance(av, str) and av.strip():
            alias_map.setdefault(rec['path'], (av, 'metadata_alias_of'))
    for a in sorted(alias_map):
        t, ev = alias_map[a]
        arec = by_path.get(a)
        if arec is None:
            am = match_file(a, files)
            if am is not None:
                arec = by_path.get(am)
                if arec is not None:
                    a = am
        tgt = match_file(t, files)
        if tgt is None:
            tgt = _resolve_note_token(t, None, files)
        if arec is None:
            if tgt is None:
                warnings.append('alias_without_source_file: ' + a)
            continue
        if tgt is None or tgt == a:
            warnings.append('alias_target_not_found: ' + a)
            continue
        trec = by_path[tgt]
        if trec.get('duplicate_of'):
            tgt = trec['duplicate_of']
            trec = by_path[tgt]
        arec['alias_of'] = tgt
        arec['alias_evidence'] = ev
        if not arec.get('duplicate_of'):
            if arec['sha256'] is not None and arec['sha256'] == trec['sha256']:
                arec['duplicate_of'] = tgt
                arec['duplicate_evidence'] = 'alias_hash_match'
            else:
                arec['alias_only'] = True
        alias_records.append({'alias': a, 'target': tgt, 'evidence': ev, 'hash_match': bool(arec['sha256'] is not None and arec['sha256'] == trec['sha256'])})
    notes = _extract_admin_notes(files, paras, input_notes)
    forced = {}
    for rec in files:
        meta = rec['metadata']
        for tok in split_refs(meta.get('supersedes')):
            if not isinstance(tok, str):
                continue
            if re.search(r'\.\w+$', tok.strip()) or '/' in tok:
                mf = match_file(tok, files)
                if mf and mf != rec['path'] and by_path[mf]['doc_group'] == rec['doc_group']:
                    forced.setdefault(mf, rec['path'])
                continue
            tup = parse_version(tok)
            if tup is None:
                continue
            for other in files:
                if other is rec or other['doc_group'] != rec['doc_group']:
                    continue
                if ver_tuple(other) == tup:
                    forced.setdefault(other['path'], rec['path'])
        for tok in split_refs(meta.get('superseded_by')):
            tgt = match_file(tok, files)
            if tgt is None:
                tgt = _resolve_note_token(tok, rec['path'], files)
            if tgt and tgt != rec['path'] and by_path[tgt]['doc_group'] == rec['doc_group']:
                forced[rec['path']] = tgt
    for note in notes:
        if 'supersedes_token' in note:
            newer_path = _resolve_note_token(note.get('supersedes_token'), note.get('file'), files)
            older_path = _resolve_note_token(note.get('from_token'), note.get('file'), files)
            if newer_path and older_path and newer_path != older_path and by_path[older_path]['doc_group'] == by_path[newer_path]['doc_group']:
                forced.setdefault(older_path, newer_path)
            continue
        if 'supersedes_tuple' not in note:
            fa = match_file(note.get('from_file'), files)
            fb = match_file(note.get('supersedes_file'), files)
            if fa and fb and fa != fb and by_path[fa]['doc_group'] == by_path[fb]['doc_group']:
                forced.setdefault(fa, fb)
            continue
        tup_to = tuple(note['supersedes_tuple'])
        tup_from = tuple(note['from_tuple'])
        ctx = None
        if isinstance(note.get('file'), str):
            mf = match_file(note['file'], files)
            if mf and mf in by_path:
                ctx = by_path[mf].get('doc_group')
        pairs = []
        for a in files:
            if ver_tuple(a) != tup_from or a.get('duplicate_of'):
                continue
            for b in files:
                if b is a or ver_tuple(b) != tup_to or b.get('duplicate_of'):
                    continue
                if a['doc_group'] == b['doc_group']:
                    pairs.append((a['path'], b['path']))
        if ctx:
            ctx_pairs = [p for p in pairs if by_path[p[0]]['doc_group'] == ctx]
            if ctx_pairs:
                pairs = ctx_pairs
        groups = {by_path[x]['doc_group'] for x, _ in pairs}
        if len(groups) == 1 and pairs:
            for x, y in pairs:
                forced.setdefault(x, y)
    families = {}
    for rec in files:
        if rec.get('duplicate_of') or rec.get('alias_only'):
            continue
        families.setdefault(rec['doc_group'], []).append(rec)
    for g in sorted(families):
        fam = families[g]
        active = None
        reason = ''
        if len(fam) == 1:
            active = fam[0]
            reason = 'only_version_in_group'
        else:
            def status_of(r):
                return str(r['metadata'].get('status') or '').strip().lower()
            explicit_active = [r for r in fam if status_of(r) in STATUS_ACTIVE]
            draft_like = [r for r in fam if status_of(r) in STATUS_DRAFT]
            inactive_like = [r for r in fam if status_of(r) in STATUS_INACTIVE or r['path'] in forced]
            clean = [r for r in fam if r not in draft_like and r not in inactive_like]
            if explicit_active:
                cands = sorted(explicit_active, key=_family_sort_key)
                active = cands[-1]
                reason = 'explicit_active_status'
                if len(explicit_active) > 1:
                    warnings.append('multiple_active_in_group: ' + g)
            elif clean:
                cands = sorted(clean, key=_family_sort_key)
                non_copy = [r for r in cands if not COPY_NAME_RE.search(r['name'])]
                active = (non_copy or cands)[-1]
                reason = 'inferred_latest_version'
                if draft_like or inactive_like:
                    reason = 'inferred_latest_unmarked_member'
            else:
                cands = sorted(fam, key=_family_sort_key)
                active = cands[-1]
                reason = 'inferred_latest_all_inactive_or_draft'
                warnings.append('no_active_version_in_group: ' + g)
        for r in fam:
            if r is active:
                r['version_state'] = 'active'
                r['authority_reason'] = reason
                continue
            st = str(r['metadata'].get('status') or '').strip().lower()
            r['version_state'] = 'draft' if st in STATUS_DRAFT else 'superseded'
            r['superseded_by'] = forced.get(r['path']) or active['path']
            if r['path'] in forced:
                r['authority_reason'] = 'marked_superseded_by_relation_record'
            elif st in STATUS_INACTIVE:
                r['authority_reason'] = 'explicit_inactive_status'
            elif st in STATUS_DRAFT:
                r['authority_reason'] = 'explicit_draft_status'
            else:
                r['authority_reason'] = 'older_or_lower_version_in_group'
    for rec in files:
        rec['searchable'] = bool(paras.get(rec['path'])) and rec['permission'] != 'restricted' and rec['text_status'] not in ('missing', 'unreadable', 'unsupported', 'encrypted', 'restricted')
        if rec.get('duplicate_of'):
            rec['searchable'] = False
            rec['authority'] = 'duplicate'
            rec['is_active'] = False
            rec['version_state'] = 'duplicate'
            rec['authority_reason'] = rec.get('authority_reason') or ('byte_identical_copy_of_' + rec['duplicate_of'])
        elif rec.get('alias_only'):
            rec['searchable'] = False
            rec['authority'] = 'alias'
            rec['is_active'] = False
            rec['version_state'] = 'alias'
            rec['authority_reason'] = 'alias_of_' + str(rec.get('alias_of'))
        elif not rec['searchable']:
            rec['authority'] = 'unavailable'
            rec['is_active'] = False
            if rec.get('version_state') is None:
                rec['version_state'] = 'unavailable'
            rec['authority_reason'] = rec.get('authority_reason') or ('not_searchable: ' + rec['text_status'])
        else:
            rec['authority'] = rec.get('version_state') or 'active'
            rec['is_active'] = rec['authority'] == 'active'
            if rec.get('version_state') is None:
                rec['version_state'] = rec['authority']
            rec['authority_reason'] = rec.get('authority_reason') or 'searchable_document'
    version_groups = []
    for g in sorted(families):
        fam = families[g]
        if len(fam) < 2:
            continue
        searchable_members = [r for r in fam if r['searchable']]
        active_rec = next((r for r in fam if r['version_state'] == 'active'), None)
        diffs = _diff_family(searchable_members, paras) if len(searchable_members) >= 2 else []
        version_groups.append({
            'doc_group': g,
            'active': active_rec['path'] if active_rec else None,
            'members': [{'path': r['path'], 'version': r['version_label'], 'version_key': r['version_key'], 'version_state': r['version_state'], 'authority': r['authority'], 'superseded_by': r['superseded_by']} for r in sorted(fam, key=_family_sort_key)],
            'diffs': diffs,
        })
    return {'duplicates': dup_groups, 'aliases': alias_records, 'version_groups': version_groups, 'admin_version_notes': notes}

def _assemble(root, files, paras, relations, metadata_sources, failures, warnings):
    files.sort(key=lambda r: r['path'])
    for i, rec in enumerate(files, 1):
        rec['id'] = 'F%02d' % i
    directories = {}
    for rec in files:
        d = rec['dir']
        slot = directories.setdefault(d, {'path': d, 'file_count': 0, 'total_bytes': 0, 'files': []})
        slot['file_count'] += 1
        slot['total_bytes'] += rec['size'] or 0
        slot['files'].append(rec['path'])
    dirs = [directories[k] for k in sorted(directories)]
    kinds = {}
    for rec in files:
        kinds[rec['kind']] = kinds.get(rec['kind'], 0) + 1
    gaps = []
    for rec in files:
        if rec.get('duplicate_of') or rec.get('alias_only') or rec['searchable']:
            continue
        code = {'restricted': 'permission_restricted', 'missing': 'missing_file', 'no_text_layer': 'scanned_no_text', 'encrypted': 'encrypted_pdf', 'empty': 'empty_file', 'unreadable': 'unreadable_file', 'unsupported': 'unsupported_format', 'too_large': 'oversized_file'}.get(rec['text_status'], 'unreadable_file')
        gaps.append({'path': rec['path'], 'code': code, 'text_status': rec['text_status'], 'permission': rec['permission'], 'message': '; '.join(rec['warnings']) or rec['text_status']})
    meta_fields = set()
    for rec in files:
        for k in rec['metadata']:
            meta_fields.add(k)
    provenance = {}
    for rec in files:
        m = rec['metadata']
        provenance[rec['path']] = {'title': rec['title'], 'authors': m.get('authors'), 'date': m.get('date'), 'year': m.get('year'), 'version': rec['version_label'], 'doc_group': rec['doc_group'], 'version_state': rec.get('version_state'), 'authority': rec.get('authority'), 'source': m.get('source'), 'doi': m.get('doi'), 'permission': rec['permission']}
    counts = {
        'files': len(files),
        'searchable_files': sum(1 for r in files if r['searchable']),
        'authoritative_files': sum(1 for r in files if r['is_active']),
        'paragraphs': sum(len(v) for v in paras.values()),
        'directories': len(dirs),
        'duplicates': sum(len(g['copies']) for g in relations['duplicates']),
        'aliases': len(relations['aliases']),
        'version_groups': len(relations['version_groups']),
        'restricted_files': sum(1 for r in files if r['permission'] == 'restricted'),
        'gaps': len(gaps),
        'metadata_sources': len(metadata_sources),
        'admin_version_notes': len(relations['admin_version_notes']),
        'metadata_fields': len(meta_fields),
    }
    return {'root': str(root), 'files': files, 'paras': paras, 'duplicates': relations['duplicates'], 'aliases': relations['aliases'], 'version_groups': relations['version_groups'], 'admin_version_notes': relations['admin_version_notes'], 'metadata_sources': metadata_sources, 'directories': dirs, 'file_types': kinds, 'metadata_fields': sorted(meta_fields), 'provenance': provenance, 'gaps': gaps, 'failures': failures, 'warnings': warnings, 'counts': counts}
