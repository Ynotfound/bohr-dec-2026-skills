'''Parameter provenance reconciliation for numrepro.

Every parameter entry keeps its source, priority and locator. Numeric values
are compared as exact decimal fractions in base units after unit conversion.
Conflicts are resolved by explicit source priority and never silently merged.
'''
from __future__ import annotations

from fractions import Fraction

import np_util as U

SOURCE_RANKS = {
    'paper_body': 40, 'paper': 40, 'paper_text': 40, 'main_text': 40, 'abstract': 40,
    'appendix': 30, 'paper_appendix': 30, 'supplement': 30, 'supplementary': 30,
    'repo_config': 20, 'repo': 20, 'config': 20, 'readme': 20,
    'code_default': 10, 'code': 10, 'default': 10,
    'assumption': 0, 'self_assigned': 0, 'manual': 0, 'inferred': 0,
}

UNIT_ALIASES = {
    'sec': 's', 'second': 's', 'seconds': 's',
    'hr': 'h', 'hours': 'h', 'hour': 'h',
    'byte': 'b', 'bytes': 'b',
    'pct': '%', 'percent': '%', 'percentage': '%',
    'none': '', 'unitless': '', 'fraction': '',
}

UNIT_TABLE = {
    'ns': ('time', Fraction(1, 10 ** 9)), 'us': ('time', Fraction(1, 10 ** 6)),
    'ms': ('time', Fraction(1, 1000)), 's': ('time', Fraction(1)),
    'min': ('time', Fraction(60)), 'h': ('time', Fraction(3600)),
    'mm': ('length', Fraction(1, 1000)), 'cm': ('length', Fraction(1, 100)),
    'm': ('length', Fraction(1)), 'km': ('length', Fraction(1000)),
    'b': ('memory', Fraction(1)), 'kb': ('memory', Fraction(1000)),
    'mb': ('memory', Fraction(10 ** 6)), 'gb': ('memory', Fraction(10 ** 9)),
    'kib': ('memory', Fraction(1024)), 'mib': ('memory', Fraction(1024 ** 2)),
    'gib': ('memory', Fraction(1024 ** 3)),
    '%': ('ratio', Fraction(1, 100)), 'ppm': ('ratio', Fraction(1, 10 ** 6)),
    'count': ('count', Fraction(1)), 'panels': ('count', Fraction(1)), 'iterations': ('count', Fraction(1)), 'epochs': ('count', Fraction(1)), 'steps': ('count', Fraction(1)), 'samples': ('count', Fraction(1)), 'nodes': ('count', Fraction(1)), 'workers': ('count', Fraction(1)),
}


def norm_name(name):
    text = str(name).strip().lower()
    chars = [ch if ch.isalnum() else '_' for ch in text]
    key = ''.join(chars)
    while '__' in key:
        key = key.replace('__', '_')
    return key.strip('_')


def norm_text(value):
    return ''.join(str(value).split()).lower()


def _entry_key(rec):
    if rec['kind'] == 'number':
        if rec['unit_status'] == 'unknown':
            return ('unknown', rec['base_text'], rec['unit'].lower())
        return ('number', rec['dimension'], rec['base_text'])
    return ('text', rec['base_text'])


def _summary(rec):
    item = {
        'value': rec['value'], 'value_text': rec['value_text'], 'unit': rec['unit'],
        'source': rec['source'], 'priority': rec['priority'], 'locator': rec['locator'],
        'locator_text': rec['locator_text'], 'kind': rec['kind'],
    }
    if rec['kind'] == 'number':
        item['base_text'] = rec['base_text']
        item['dimension'] = rec['dimension']
        item['unit_status'] = rec['unit_status']
    if rec['note']:
        item['note'] = rec['note']
    if rec['warnings']:
        item['warnings'] = list(rec['warnings'])
    return item


def classify(source, status):
    if status == 'unresolved_conflict':
        return 'unresolved_conflict'
    if status == 'missing_required':
        return 'missing_required'
    rank = SOURCE_RANKS.get(source, 0)
    if rank >= 30:
        return 'explicit_reported'
    if rank >= 10:
        return 'inferred_from_code'
    return 'self_assigned'


def _parse_entry(entry, index, aliases, priority_override):
    where = 'parameters[%d]' % index
    diags = []
    if not isinstance(entry, dict):
        return None, [U.diag('param_entry_invalid', 'parameter entry must be an object with name, value, source, locator', where)]
    raw_name = entry.get('name')
    if raw_name is None or str(raw_name).strip() == '':
        return None, [U.diag('param_name_missing', 'parameter entry has no name', where)]
    name = norm_name(raw_name)
    name = aliases.get(name, name)
    raw_source = entry.get('source') if entry.get('source') is not None else entry.get('origin')
    source = norm_name(raw_source) if raw_source not in (None, '') else ''
    if not source:
        diags.append(U.diag('param_source_missing', 'parameter %s has no source; recorded as assumption' % name, where))
        source = 'assumption'
    elif source not in SOURCE_RANKS:
        diags.append(U.diag('param_source_unknown', 'unknown source for %s; treated as assumption' % name, where))
        source = 'assumption'
    priority = entry.get('priority')
    if priority is None:
        priority = priority_override.get(source, SOURCE_RANKS[source])
    try:
        priority = int(priority)
    except (TypeError, ValueError):
        diags.append(U.diag('param_priority_invalid', 'priority for %s is not an integer; using default rank' % name, where))
        priority = SOURCE_RANKS[source]
    value_raw = entry.get('value')
    if value_raw is None:
        return None, diags + [U.diag('param_value_missing', 'parameter %s has no value' % name, where)]
    scope = norm_name(entry.get('scope') or entry.get('method') or 'global') or 'global'
    if scope in ('all', '*'):
        scope = 'global'
    locator = U.pick(entry, ['locator', 'location', 'evidence', 'source_ref'], None)
    note = U.clean_text(entry.get('note') or '', 240)
    unit_raw = entry.get('unit')
    unit = '' if unit_raw is None else str(unit_raw).strip()
    frac = U.as_fraction(value_raw)
    record = {
        'name': name, 'index': index, 'source': source, 'priority': priority, 'scope': scope,
        'locator': locator, 'locator_text': U.locator_label(locator), 'note': note,
        'unit': unit, 'warnings': [],
    }
    if frac is not None:
        unit_key = UNIT_ALIASES.get(unit.lower(), unit.lower())
        if unit_key == '':
            dimension, factor, unit_status, shown_unit = 'none', Fraction(1), 'unitless', ''
        elif unit_key in UNIT_TABLE:
            dimension, factor = UNIT_TABLE[unit_key]
            unit_status, shown_unit = 'known', unit_key
        else:
            dimension, factor, unit_status, shown_unit = 'unknown', Fraction(1), 'unknown', unit
            record['warnings'].append('unknown_unit:' + unit)
            diags.append(U.diag('param_unit_unknown', 'parameter %s uses unknown unit; compared as raw numbers' % name, where))
        base = frac * factor
        if frac.denominator == 1:
            display = int(frac)
        else:
            display = U.finite_float(frac)
            if display is None:
                display = U.clean_text(value_raw, 80)
        record.update({
            'kind': 'number', 'value': display, 'value_text': U.clean_text(value_raw, 80),
            'unit': shown_unit, 'base_text': str(base), 'dimension': dimension, 'unit_status': unit_status,
        })
    else:
        if isinstance(value_raw, (dict, list)):
            return None, diags + [U.diag('param_value_unsupported', 'parameter %s has a structured value; use a scalar' % name, where)]
        record.update({
            'kind': 'text', 'value': norm_text(value_raw), 'value_text': U.clean_text(value_raw, 80),
            'unit': '', 'base_text': norm_text(value_raw), 'dimension': 'text', 'unit_status': 'text',
        })
    return record, diags


def _resolve_group(name, items, required):
    if not items:
        return {
            'name': name, 'status': 'missing_required' if required else 'missing_optional',
            'classification': 'missing_required' if required else 'missing', 'conflict': False,
            'value': None, 'value_text': None, 'unit': '', 'source': '', 'priority': None,
            'locator': None, 'locator_text': '', 'kind': None, 'base_text': None,
            'dimension': None, 'alternatives': [], 'candidates': [], 'note': '',
        }
    ordered = sorted(items, key=lambda r: (-r['priority'], r['index']))
    keys = []
    for rec in ordered:
        key = _entry_key(rec)
        if key not in keys:
            keys.append(key)
    conflict = len(keys) > 1
    top_priority = ordered[0]['priority']
    top_recs = [r for r in ordered if r['priority'] == top_priority]
    top_keys = []
    for rec in top_recs:
        key = _entry_key(rec)
        if key not in top_keys:
            top_keys.append(key)
    notes = []
    if len(top_keys) > 1:
        status = 'unresolved_conflict'
        chosen = None
        notes.append('unresolved_conflict: ' + str(len(top_keys)) + ' values share top priority ' + str(top_priority))
    else:
        status = 'resolved'
        chosen = top_recs[0]
        if conflict:
            notes.append('conflict_resolved: ' + str(len(keys)) + ' distinct values; kept highest priority source ' + chosen['source'])
    alternatives = []
    seen_keys = {_entry_key(chosen)} if chosen is not None else set()
    for rec in ordered:
        if chosen is not None and rec is chosen:
            continue
        key = _entry_key(rec)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        alternatives.append(_summary(rec))
    out = {
        'name': name, 'status': status,
        'classification': classify(chosen['source'], status) if chosen else 'unresolved_conflict',
        'conflict': conflict, 'value': chosen['value'] if chosen else None,
        'value_text': chosen['value_text'] if chosen else None,
        'unit': chosen['unit'] if chosen else '', 'source': chosen['source'] if chosen else '',
        'priority': chosen['priority'] if chosen else None,
        'locator': chosen['locator'] if chosen else None,
        'locator_text': chosen['locator_text'] if chosen else '',
        'kind': chosen['kind'] if chosen else None,
        'base_text': chosen['base_text'] if chosen else None,
        'dimension': chosen['dimension'] if chosen else None,
        'alternatives': alternatives,
        'candidates': [_summary(r) for r in top_recs] if status == 'unresolved_conflict' else [],
        'note': '',
    }
    notes_final = list(notes)
    if chosen and chosen['note']:
        notes_final.append(chosen['note'])
    out['note'] = '; '.join(notes_final)
    if chosen and chosen['warnings']:
        out['warnings'] = list(chosen['warnings'])
    return out


def _conflict_records(entries_subset, context):
    grouped = {}
    for rec in entries_subset:
        grouped.setdefault(rec['name'], []).append(rec)
    out = []
    for name in sorted(grouped):
        best = {}
        for rec in grouped[name]:
            key = _entry_key(rec)
            rank = (-rec['priority'], rec['index'])
            if key not in best or rank < (-best[key]['priority'], best[key]['index']):
                best[key] = rec
        if len(best) <= 1:
            continue
        ordered = sorted(best.values(), key=lambda r: (-r['priority'], r['index']))
        top_priority = ordered[0]['priority']
        top = [r for r in ordered if r['priority'] == top_priority]
        chosen = top[0] if len(top) == 1 else None
        out.append({
            'name': name, 'context': context,
            'resolution': 'resolved' if chosen is not None else 'unresolved',
            'chosen': {'value': chosen['value'], 'unit': chosen['unit'], 'source': chosen['source'], 'priority': chosen['priority'], 'locator_text': chosen['locator_text']} if chosen else None,
            'distinct_values': [_summary(r) for r in ordered],
            'note': 'kept highest priority source' if chosen else 'top priority sources disagree; manual adjudication required',
        })
    return out


_VALUE_KEYS = ('value', 'val', 'reported', 'claimed', 'number', 'setting')
_LIST_KEYS = ('values', 'entries', 'occurrences', 'candidates', 'sources', 'items', 'reports')
_META_KEYS = ('unit', 'units', 'locator', 'location', 'note', 'notes', 'scope', 'method', 'priority', 'name', 'id', 'description', 'reason')


def coerce_entries(raw):
    '''Turn a parameters mapping into the canonical list of provenance entries.'''
    if not isinstance(raw, dict):
        return raw, []
    entries = []
    notes = []

    def add(label, value_spec, default_source=None, extra=None):
        if isinstance(value_spec, dict):
            item = dict(value_spec)
        else:
            item = {'value': value_spec}
        item.setdefault('name', label)
        for key, val in (extra or {}).items():
            item.setdefault(key, val)
        if default_source and item.get('source') is None and item.get('origin') is None:
            item['source'] = default_source
        entries.append(item)

    for name in sorted(raw):
        spec = raw[name]
        label = str(name)
        shared = {k: spec[k] for k in _META_KEYS if k in spec and k not in ('name', 'id')} if isinstance(spec, dict) else {}
        if isinstance(spec, list):
            for value in spec:
                add(label, value, extra=shared)
            notes.append('parameters mapping key %s: list expanded into %d entries' % (label, len(spec)))
            continue
        if isinstance(spec, dict):
            if any(spec.get(k) is not None for k in _VALUE_KEYS):
                add(label, spec)
                continue
            list_key = next((k for k in _LIST_KEYS if isinstance(spec.get(k), list)), None)
            if list_key is not None:
                extra = dict(shared)
                if spec.get('source') is not None:
                    extra['source'] = spec['source']
                items = spec[list_key]
                for value in items:
                    add(label, value, extra=extra)
                notes.append('parameters mapping key %s.%s: list expanded into %d entries' % (label, list_key, len(items)))
                continue
            source_items = [(k, v) for k, v in sorted(spec.items()) if k not in _META_KEYS and k not in ('source', 'origin', 'status')]
            if not source_items:
                add(label, spec)
                continue
            for src_key, value in source_items:
                add(label, value, default_source=src_key, extra=shared)
            notes.append('parameters mapping key %s: %d source entries expanded' % (label, len(source_items)))
            continue
        add(label, spec)
    notes.append('parameters mapping coerced into %d provenance entries' % len(entries))
    return entries, notes


def reconcile(entries_raw, methods, required_names, aliases, priority_override):
    diags = []
    entries = []
    override = {}
    for raw_key, raw_val in (priority_override or {}).items():
        try:
            override[norm_name(raw_key)] = int(raw_val)
        except (TypeError, ValueError):
            diags.append(U.diag('priority_override_invalid', 'source_priority entry is not an integer', str(raw_key)))
    for idx, raw in enumerate(entries_raw or []):
        rec, ds = _parse_entry(raw, idx, aliases, override)
        diags.extend(ds)
        if rec is not None:
            entries.append(rec)
    method_params = set()
    for method in methods or []:
        for name in method.get('params') or []:
            key = norm_name(name)
            if key:
                method_params.add((aliases or {}).get(key, key))
    names = sorted({r['name'] for r in entries} | set(required_names or []) | method_params)

    def collect(scopes):
        grouped = {}
        for rec in entries:
            if rec['scope'] in scopes:
                grouped.setdefault(rec['name'], []).append(rec)
        return grouped

    global_items = collect({'global'})
    contexts = {}
    resolved_global = [_resolve_group(name, global_items.get(name, []), name in (required_names or [])) for name in names]
    contexts['global'] = {rec['name']: rec for rec in resolved_global}
    by_method = {}
    conflicts = _conflict_records([r for items in global_items.values() for r in items if r['scope'] == 'global'], 'global')
    for method in methods or []:
        mid = method['id']
        scopes = {'global', norm_name(mid)}
        items = collect(scopes)
        resolved = [_resolve_group(name, items.get(name, []), name in (required_names or [])) for name in names]
        contexts[mid] = {rec['name']: rec for rec in resolved}
        changed = {rec['name']: rec for rec in resolved if rec != contexts['global'][rec['name']]}
        if changed:
            by_method[mid] = changed
        scoped_entries = [r for r in entries if r['scope'] == norm_name(mid)]
        if scoped_entries:
            for item in _conflict_records(scoped_entries + [r for r in entries if r['scope'] == 'global'], mid):
                if any(c['context'] == 'global' and c['name'] == item['name'] and (c['resolution'] != 'resolved' or item['resolution'] != 'resolved') and c['chosen'] and item['chosen'] and c['chosen']['value'] == item['chosen']['value'] and c['chosen']['source'] == item['chosen']['source'] for c in conflicts):
                    continue
                conflicts.append(item)
    missing_required = sorted({name for name in names if any(ctx[name]['status'] == 'missing_required' for ctx in contexts.values())})
    report = {
        'entries_total': len(entries),
        'names': names,
        'resolved_global': resolved_global,
        'resolved_by_method': by_method,
        'conflicts': conflicts,
        'missing_required': missing_required,
        'diagnostics': diags,
    }
    return report, contexts, diags


def numeric_alternatives(record, limit=4):
    out = []
    seen = set()
    chosen_base = record.get('base_text')
    for alt in record.get('alternatives', []):
        if alt.get('kind') != 'number' or not alt.get('base_text'):
            continue
        if alt.get('unit_status') == 'unknown':
            continue
        if alt['base_text'] == chosen_base or alt['base_text'] in seen:
            continue
        seen.add(alt['base_text'])
        out.append(alt)
        if len(out) >= limit:
            break
    return out


def alternate_value(record, alt):
    '''Express an alternative value in the chosen entry unit.'''
    chosen_unit = str(record.get('unit') or '').lower()
    chosen_unit = UNIT_ALIASES.get(chosen_unit, chosen_unit)
    if chosen_unit in UNIT_TABLE and record.get('dimension') == UNIT_TABLE[chosen_unit][0]:
        base = U.as_fraction(alt.get('base_text'))
        if base is not None:
            value = base / UNIT_TABLE[chosen_unit][1]
            if value.denominator == 1:
                return int(value)
            shown = U.finite_float(value)
            if shown is not None:
                return shown
    return alt.get('value')
