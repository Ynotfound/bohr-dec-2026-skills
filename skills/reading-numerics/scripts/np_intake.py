'''Adapt an arbitrary input package into a numrepro case draft.

The intake step never guesses paper values. It maps common key synonyms to the
numrepro case contract, inventories every file in the input package with a
sha256 fingerprint, detects candidate method scripts (JSON in / metrics out)
and infers the parameter names they read. Everything it changed is recorded
under the draft's `_intake` block so the adaptation stays auditable.
'''
from __future__ import annotations

import copy
import hashlib
import os
import platform
import re
import sys

import np_params as P
import np_util as U

TEXT_EXTENSIONS = ('.py', '.md', '.txt', '.tex', '.json', '.yaml', '.yml', '.csv', '.tsv', '.toml', '.cfg', '.ini', '.rst', '.ipynb', '.log')
MAX_SCAN_FILES = 200
MAX_HASH_BYTES = 4 * 1024 * 1024

TOP_ALIASES = [
    ('methods', ['candidate_methods', 'method_list', 'candidates', 'implementations']),
    ('claims', ['paper_claims', 'reported_results', 'reported_values', 'paper_results', 'table_values', 'reported_metrics', 'expected_metrics', 'targets', 'reported', 'paper_values', 'claims_table']),
    ('parameters', ['parameter_entries', 'paper_parameters', 'hyperparameters', 'params']),
    ('required_params', ['required_parameter_names']),
    ('param_aliases', ['parameter_aliases']),
    ('tolerance_policy', ['tolerances', 'default_tolerance', 'tolerance_default']),
    ('environment', ['env', 'runtime_environment']),
    ('materials', ['files', 'artifacts', 'resources', 'inputs']),
    ('convergence', ['convergence_studies', 'grid_studies', 'studies', 'step_studies']),
    ('source_priority', ['source_ranks']),
    ('audit_expected', ['expected_audit']),
    ('output_contract', ['contract', 'output_requirements']),
    ('case_id', ['caseId']),
]

Q = '[' + chr(39) + chr(92) + 'x22]'
PARAM_PATTERNS = (
    re.compile(r'params\s*(?:\.get\s*\(\s*|\[\s*)' + Q + r'([A-Za-z_][A-Za-z0-9_\-]*)' + Q),
    re.compile(r'payload\s*\.get\s*\(\s*[' + chr(39) + chr(92) + 'x22]params[' + chr(39) + chr(92) + 'x22][^)]*\)\s*\.get\s*\(\s*' + Q + r'([A-Za-z_][A-Za-z0-9_\-]*)' + Q),
)

KIND_BY_EXT = {
    '.py': 'code', '.md': 'document', '.txt': 'document', '.tex': 'document', '.rst': 'document',
    '.pdf': 'paper_or_document', '.csv': 'table_or_data', '.tsv': 'table_or_data',
    '.json': 'config_or_data', '.yaml': 'config_or_data', '.yml': 'config_or_data',
    '.toml': 'config', '.cfg': 'config', '.ini': 'config', '.ipynb': 'notebook', '.log': 'log',
}


def _norm_id(text, limit=44):
    key = P.norm_name(text)
    if len(key) > limit:
        key = key[-limit:]
    return key or 'item'


def _sha256_file(path):
    digest = hashlib.sha256()
    size = os.path.getsize(path)
    if size > MAX_HASH_BYTES:
        return None, size
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(65536), b''):
            digest.update(block)
    return digest.hexdigest(), size


def _read_text(path):
    try:
        with open(path, 'rb') as handle:
            return handle.read().decode('utf-8-sig', errors='replace')
    except OSError:
        return None


def _excerpt(text):
    for line in (text or '').splitlines():
        stripped = line.strip().lstrip('#').strip()
        if stripped and not stripped.startswith(('#!/', chr(34) * 3, chr(39) * 3)):
            return U.clean_text(stripped, 120)
    return ''


def scan_package(root, skip_paths):
    files = []
    truncated = False
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in ('__pycache__', 'node_modules'))
        for name in sorted(names):
            if name.startswith('.'):
                continue
            path = os.path.join(base, name)
            if os.path.islink(path):
                continue
            if os.path.abspath(path) in skip_paths:
                continue
            rel = os.path.relpath(path, root).replace(os.sep, '/')
            files.append({'rel': rel, 'abs': path})
            if len(files) >= MAX_SCAN_FILES:
                truncated = True
                return files, truncated
    return files, truncated


def looks_like_candidate(rel, text):
    if not rel.lower().endswith('.py') or not text:
        return False
    if '__main__' not in text and 'def main' not in text:
        return False
    if 'json' not in text:
        return False
    if 'sys.argv' not in text and 'argparse' not in text:
        return False
    return ('metrics' in text) or ('output' in text)


def sniff_params(text):
    found = []
    for pattern in PARAM_PATTERNS:
        for match in pattern.finditer(text or ''):
            name = match.group(1)
            if name not in found:
                found.append(name)
            if len(found) >= 12:
                return found
    return found


PARAM_GET_PATTERN = re.compile(
    r'params\s*\.\s*get\s*\(\s*' + Q + r'([A-Za-z_][A-Za-z0-9_\-]*)' + Q + r'(?:\s*,\s*([^()]+?))?\s*\)'
)
PAYLOAD_GET_PATTERN = re.compile(
    r'payload\s*\.\s*get\s*\(\s*' + Q + r'params' + Q + r'\s*(?:,\s*[^()]+?)?\)\s*\.\s*get\s*\(\s*'
    + Q + r'([A-Za-z_][A-Za-z0-9_\-]*)' + Q + r'(?:\s*,\s*([^()]+?))?\s*\)'
)
PARAM_INDEX_PATTERN = re.compile(r'params\s*\[\s*' + Q + r'([A-Za-z_][A-Za-z0-9_\-]*)' + Q + r'\s*\]')


def _literal(text):
    import ast
    try:
        value = ast.literal_eval(text)
    except Exception:
        return None
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float) and (value != value or value in (float('inf'), float('-inf'))):
        return None
    if isinstance(value, float):
        return value
    return None


def sniff_param_usage(text):
    # Best-effort audit of params.get()/params[] accesses and literal defaults.
    usage = []
    seen = {}

    def add(name, access):
        item = seen.get(name)
        if item is None:
            item = {'name': name, 'access': access, 'has_default': False, 'default': None}
            seen[name] = item
            usage.append(item)
        return item

    if not text:
        return usage
    for pattern in (PARAM_GET_PATTERN, PAYLOAD_GET_PATTERN):
        for match in pattern.finditer(text):
            item = add(match.group(1), 'get')
            default_text = (match.group(2) or '').strip()
            if default_text:
                item['has_default'] = True
                item['default_text'] = default_text[:60]
                item['default'] = _literal(default_text)
    for match in PARAM_INDEX_PATTERN.finditer(text):
        add(match.group(1), 'index')
    return usage


def recover_declared_methods(raw, case_dir):
    # Infer argparse interfaces and parameter names for declared candidate scripts.
    if not isinstance(raw, dict):
        return raw, None
    methods = raw.get('methods')
    if isinstance(methods, dict):
        converted = []
        for key in sorted(methods):
            spec = methods[key]
            if isinstance(spec, dict):
                item = dict(spec)
                item.setdefault('id', key)
            elif isinstance(spec, str):
                item = {'id': key, 'path': spec}
            else:
                continue
            converted.append(item)
        methods = converted
    if not isinstance(methods, list):
        return raw, None
    changed = False
    new_methods = []
    recovered = []
    for item in methods:
        if not isinstance(item, dict):
            new_methods.append(item)
            continue
        entry = dict(item)
        has_command = bool(entry.get('command'))
        has_code = entry.get('code') is not None
        raw_path = entry.get('path') or entry.get('script') or entry.get('entry') or entry.get('file') or entry.get('file_path')
        if not has_command and not has_code and raw_path:
            path = str(raw_path) if os.path.isabs(str(raw_path)) else os.path.join(case_dir, str(raw_path))
            text = _read_text(path) if os.path.isfile(path) else None
            if text:
                interface = sniff_interface(text)
                sniffed = sniff_params(text)
                if interface:
                    if interface.get('output_flag'):
                        entry['command'] = ['{python}', '{script}', interface['input_flag'], '{input}', interface['output_flag'], '{output}']
                    else:
                        entry['command'] = ['{python}', '{script}', interface['input_flag'], '{input}']
                    entry['interface'] = interface['style']
                    changed = True
                    recovered.append({'method_id': entry.get('id') or entry.get('method_id') or entry.get('name') or '', 'path': str(raw_path), 'interface': interface['style'], 'command': entry['command']})
                if not entry.get('params') and sniffed:
                    entry['params'] = sniffed
                    changed = True
        new_methods.append(entry)
    if not changed:
        return raw, None
    out = dict(raw)
    out['methods'] = new_methods
    note = {'note': 'method interfaces and parameter names were inferred from candidate script sources', 'methods': [r['path'] for r in recovered], 'interfaces': recovered, 'original_methods': copy.deepcopy(raw.get('methods'))}
    existing = raw.get('_recovery')
    if isinstance(existing, dict):
        merged = dict(existing)
        merged.setdefault('note', note['note'])
        merged['methods'] = sorted(set(list(existing.get('methods') or []) + note['methods']))
        merged['interfaces'] = list(existing.get('interfaces') or []) + recovered
        note = merged
    out['_recovery'] = note
    return out, note


def _material_id(rel, used):
    ext = os.path.splitext(rel)[1].lower()
    stem = rel[:-len(ext)] if ext and rel.lower().endswith(ext) else rel
    base = _norm_id(stem + ('_' + ext.strip('.') if ext else ''))
    candidate = base
    counter = 2
    while candidate in used:
        candidate = '%s_%d' % (base, counter)
        counter += 1
    used.add(candidate)
    return candidate


def _relative_method_path(abs_path, out_dir, root):
    try:
        rel = os.path.relpath(abs_path, out_dir).replace(os.sep, '/')
        if not rel.startswith('..') or os.path.normcase(os.path.abspath(os.path.join(out_dir, rel))) == os.path.normcase(os.path.abspath(abs_path)):
            return rel
    except ValueError:
        pass
    return os.path.relpath(abs_path, root).replace(os.sep, '/')


FLAG_PATTERN = re.compile(r'add_argument\(\s*' + Q + r'(--[A-Za-z0-9_-]+)' + Q)


def claims_from_mapping(raw):
    items = []
    for key in sorted(raw):
        spec = raw[key]
        if isinstance(spec, dict):
            item = dict(spec)
            item.setdefault('id', key)
        else:
            item = {'id': key, 'value': spec}
        items.append(item)
    return items, ['claims mapping converted into %d claim entries keyed by id' % len(items)]


def sniff_interface(text):
    flags = FLAG_PATTERN.findall(text or '')
    in_flag = None
    out_flag = None
    for flag in flags:
        low = flag.lower()
        if out_flag is None and any(tok in low for tok in ('out', 'result', 'metric')):
            out_flag = flag
        elif in_flag is None and any(tok in low for tok in ('param', 'input', 'case', 'config')):
            in_flag = flag
    if in_flag and out_flag and in_flag != out_flag:
        return {'style': 'cli-flags', 'input_flag': in_flag, 'output_flag': out_flag}
    if in_flag and not out_flag:
        return {'style': 'cli-flags-input', 'input_flag': in_flag, 'output_flag': None}
    return None


def build_draft(raw, root, case_path, out_path=None):
    notes = []
    warnings = []
    draft = dict(raw) if isinstance(raw, dict) else {}
    aliases_applied = {}
    for canonical, names in TOP_ALIASES:
        if draft.get(canonical) not in (None, '', [], {}):
            continue
        for name in names:
            if name in draft and draft[name] not in (None, ''):
                draft[canonical] = draft[name]
                aliases_applied[canonical] = name
                break
    if isinstance(draft.get('parameters'), dict):
        draft['parameters'], pnotes = P.coerce_entries(draft['parameters'])
        notes.extend(pnotes)
    if isinstance(draft.get('claims'), dict):
        draft['claims'], cnotes = claims_from_mapping(draft['claims'])
        notes.extend(cnotes)
    root = os.path.abspath(root)
    case_abs = os.path.abspath(case_path) if case_path else ''
    out_dir = os.path.dirname(os.path.abspath(out_path)) if out_path else root
    files, truncated = scan_package(root, {case_abs})
    if truncated:
        warnings.append('scan stopped at %d files' % MAX_SCAN_FILES)
    discovered_methods = []
    raw_methods = draft.get('methods')
    existing_paths = set()
    if isinstance(raw_methods, dict):
        converted = []
        for key in sorted(raw_methods):
            spec = raw_methods[key]
            if isinstance(spec, dict):
                item = dict(spec)
                item.setdefault('id', key)
            elif isinstance(spec, str):
                item = {'id': key, 'path': spec}
            else:
                continue
            converted.append(item)
        raw_methods = converted
        draft['methods'] = converted
    case_dir = os.path.dirname(case_abs) if case_abs else root
    declared_notes = []
    if isinstance(raw_methods, list):
        rewritten = []
        for spec in raw_methods:
            if not isinstance(spec, dict):
                rewritten.append(spec)
                continue
            entry = dict(spec)
            path = entry.get('path') or entry.get('script') or entry.get('entry')
            if path:
                existing_paths.add(os.path.normpath(str(path)).replace(os.sep, '/'))
                resolved = str(path) if os.path.isabs(str(path)) else os.path.join(case_dir, str(path))
                if os.path.isfile(resolved):
                    text = _read_text(resolved)
                    if text and not entry.get('command') and entry.get('code') is None:
                        interface = sniff_interface(text)
                        sniffed = sniff_params(text)
                        if interface:
                            if interface.get('output_flag'):
                                entry['command'] = ['{python}', '{script}', interface['input_flag'], '{input}', interface['output_flag'], '{output}']
                            else:
                                entry['command'] = ['{python}', '{script}', interface['input_flag'], '{input}']
                            entry['interface'] = interface['style']
                            declared_notes.append('declared method %s: inferred %s interface' % (entry.get('id') or path, interface['style']))
                        if not entry.get('params') and sniffed:
                            entry['params'] = sniffed
                            declared_notes.append('declared method %s: sniffed parameter names %s' % (entry.get('id') or path, ','.join(sniffed)))
                    if out_path:
                        entry['path'] = _relative_method_path(resolved, out_dir, root)
                        if entry.get('package_path') is None:
                            entry['package_path'] = os.path.relpath(resolved, root).replace(os.sep, '/')
            rewritten.append(entry)
        raw_methods = rewritten
        draft['methods'] = rewritten
        notes.extend(declared_notes)
    materials_raw = draft.get('materials')
    existing_materials = []
    if isinstance(materials_raw, dict):
        for key in sorted(materials_raw):
            spec = materials_raw[key]
            item = dict(spec) if isinstance(spec, dict) else {'status': str(spec)}
            item.setdefault('id', key)
            existing_materials.append(item)
    elif isinstance(materials_raw, list):
        for idx, item in enumerate(materials_raw):
            if isinstance(item, dict):
                entry = dict(item)
                entry.setdefault('id', 'material_%d' % (idx + 1))
                existing_materials.append(entry)
    material_paths = set()
    for item in existing_materials:
        loc = item.get('locator')
        if isinstance(loc, dict) and loc.get('path'):
            material_paths.add(str(loc['path']))
        if item.get('path'):
            material_paths.add(str(item['path']))
    used_ids = {str(item.get('id')) for item in existing_materials}
    new_materials = []
    for info in files:
        rel = info['rel']
        ext = os.path.splitext(rel)[1].lower()
        text = _read_text(info['abs']) if ext in TEXT_EXTENSIONS else None
        if looks_like_candidate(rel, text or ''):
            if rel not in existing_paths:
                stem = os.path.splitext(os.path.basename(rel))[0]
                mid = re.sub(r'[^A-Za-z0-9_-]+', '_', stem).strip('_') or 'method_%d' % (len(discovered_methods) + 1)
                interface = sniff_interface(text or '')
                spec = {
                    'id': mid, 'path': _relative_method_path(info['abs'], out_dir, root),
                    'package_path': rel,
                    'params': sniff_params(text or ''),
                    'note': 'discovered by intake from package file ' + rel,
                }
                if interface:
                    if interface.get('output_flag'):
                        spec['command'] = ['{python}', '{script}', interface['input_flag'], '{input}', interface['output_flag'], '{output}']
                    else:
                        spec['command'] = ['{python}', '{script}', interface['input_flag'], '{input}']
                    spec['interface'] = interface['style']
                discovered_methods.append(spec)
        if rel in material_paths:
            continue
        sha, size = _sha256_file(info['abs']) if os.path.isfile(info['abs']) else (None, 0)
        kind = KIND_BY_EXT.get(ext, 'file')
        new_materials.append({
            'id': _material_id(rel, used_ids), 'kind': kind, 'status': 'provided', 'blocking': False,
            'path': rel, 'sha256': sha or '', 'bytes': size,
            'locator': {'source': 'input package', 'path': rel},
            'note': _excerpt(text) if text is not None else '',
        })
    draft['materials'] = existing_materials + new_materials
    method_ids = []
    if isinstance(raw_methods, list) and raw_methods:
        draft['methods'] = raw_methods
        method_ids = [str(m.get('id')) for m in raw_methods if isinstance(m, dict)]
    elif discovered_methods:
        dedup = []
        seen = set()
        for item in discovered_methods:
            mid = str(item['id'])
            base_mid = mid
            counter = 2
            while mid in seen:
                mid = '%s_%d' % (base_mid, counter)
                counter += 1
            seen.add(mid)
            item['id'] = mid
            dedup.append(item)
        draft['methods'] = dedup
        method_ids = [m['id'] for m in dedup]
        notes.append('methods section was absent; %d candidate script(s) discovered from the package' % len(dedup))
    else:
        draft['methods'] = []
        warnings.append('no candidate method scripts detected; declare methods explicitly')
    env_raw = draft.get('environment')
    if not isinstance(env_raw, dict):
        env_raw = {}
    observed = env_raw.get('observed')
    if not isinstance(observed, dict):
        observed = {}
    filled = []
    runtime_values = [('python', platform.python_version()), ('implementation', platform.python_implementation()),
                      ('platform', sys.platform), ('float_mode', 'ieee754-binary64')]
    for key, value in runtime_values:
        if key not in observed or observed[key] in (None, ''):
            observed[key] = value
            filled.append(key)
    env_raw['observed'] = observed
    draft['environment'] = env_raw
    if draft.get('claims') in (None, ''):
        draft['claims'] = []
    if isinstance(draft.get('claims'), list) and not draft.get('claims'):
        notes.append('no claims found; transcribe paper-reported values with value_text, tolerance and locator before judging')
    if draft.get('convergence') is None:
        draft['convergence'] = []
    draft['_intake'] = {
        'source_case': os.path.basename(case_path) if case_path else '',
        'scanned_files': [info['rel'] for info in files],
        'methods_in_draft': [{'id': m.get('id'), 'path': m.get('path'), 'params': m.get('params', []), 'command': m.get('command')} for m in (draft.get('methods') or []) if isinstance(m, dict)],
        'discovered_candidate_scripts': [m.get('package_path', m['path']) for m in discovered_methods],
        'discovered_material_ids': [m['id'] for m in new_materials],
        'observed_env_filled': filled,
        'aliases_applied': aliases_applied,
        'notes': notes,
        'warnings': warnings,
    }
    draft['case_id'] = str(draft.get('case_id') or draft.get('id') or 'unknown')
    summary = {
        'case_id': draft['case_id'],
        'source_case': os.path.basename(case_path) if case_path else '',
        'methods': len(draft.get('methods') or []),
        'discovered_candidate_scripts': [m.get('package_path', m['path']) for m in discovered_methods],
        'claims': len(draft.get('claims') or []) if isinstance(draft.get('claims'), list) else 0,
        'parameters': len(draft.get('parameters') or []) if isinstance(draft.get('parameters'), list) else 0,
        'materials_total': len(draft['materials']),
        'materials_added': len(new_materials),
        'convergence_studies': len(draft.get('convergence') or []) if isinstance(draft.get('convergence'), list) else 0,
        'output_contract_present': isinstance(draft.get('output_contract'), (dict, list, str)),
        'scanned_files': len(files),
        'aliases_applied': aliases_applied,
        'observed_env_filled': filled,
        'notes': notes,
        'warnings': warnings,
    }
    return draft, summary
