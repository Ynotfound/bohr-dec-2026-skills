"""Ledger construction, independent re-read verification, lookup and draft citation checking."""

import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from pp_tables import (TableError, col_letter, load_table, resolve_column,
                       resolve_row, _norm, _cell)
from pp_units import header_base, header_unit, normalize_unit, parse_cell, parse_decimal, plain_decimal

ABS_PATH_RE = re.compile(r'^([A-Za-z]:[\\/]|/|\\\\)')

PROVENANCE_KEYS = ['source_id', 'file', 'sha256', 'format', 'row', 'column',
                   'column_index', 'header']

_UNIT_PAT = (
    r'mA\s*h\s*g\s*\^?-1|mAh\s*g\s*-?1|mAh/g|Ah\s*kg\s*-?1|Ah/kg|'
    r'Wh\s*kg\s*-?1|Wh/kg|Wh\s*l\s*-?1|Wh/L|J\s*g\s*-?1|J/g|'
    r'mA\s*cm\s*-?2|mA/cm2|mg\s*cm\s*-?2|mg/cm2|mg\s*g\s*-?1|mg/g|'
    r'mmol/L|mol/L|mol/kg|kHz|MHz|Hz|GPa|MPa|kPa|Pa|bar|'
    r'°C|℃|wt%|at%|vol%|%|µm|μm|um|nm|mm|cm|mV|kV|mA|min|'
    r'K|V|A|C|M|h|s|g|mg|kg|m'
)
QTY_RE = re.compile(
    r'(?<![A-Za-z0-9_.])(?P<num>[+\-−]?\d(?:[\d,]*\d)?(?:\.\d+)?)'
    r'\s*(?P<unc>±\s*\d(?:[\d,]*\d)?(?:\.\d+)?\s*)?'
    r'(?P<unit>' + _UNIT_PAT + r')(?![A-Za-z0-9/^])')
CITE_RE = re.compile(r'\[@([A-Za-z][A-Za-z0-9_-]*)\]')


def _rel(path_text):
    return str(path_text).replace('\\', '/').strip()


def _source_specs(src_spec, issues):
    out = []
    if isinstance(src_spec, dict):
        for k, v in src_spec.items():
            if isinstance(v, str):
                out.append({'id': k, 'path': v})
            elif isinstance(v, dict):
                d = dict(v)
                d.setdefault('id', k)
                out.append(d)
            else:
                issues.append({'code': 'bad_source', 'source_id': str(k), 'detail': 'source must be a path string or object'})
    elif isinstance(src_spec, list):
        for i, sp in enumerate(src_spec):
            if isinstance(sp, str):
                out.append({'id': 'S%d' % (i + 1), 'path': sp})
            elif isinstance(sp, dict):
                d = dict(sp)
                d.setdefault('id', 'S%d' % (i + 1))
                out.append(d)
            else:
                issues.append({'code': 'bad_source', 'detail': 'source %d is not a path string or object' % (i + 1)})
    elif src_spec is not None:
        issues.append({'code': 'bad_sources', 'detail': 'sources must be a list or object'})
    return out


def build_ledger(case, case_dir):
    """Build the evidence ledger from a case dict. Never raises on bad selections."""
    issues = []
    case_id = str(case.get('case_id') or 'case')
    source_root = _rel(case.get('source_root') or '.') or '.'
    case_dir = Path(case_dir)
    base = case_dir if source_root in ('', '.') else (case_dir / source_root)
    sources, tables, src_by_id = [], {}, {}
    for i, sp in enumerate(_source_specs(case.get('sources'), issues)):
        sid = str(sp.get('id') or 'S%d' % (i + 1))
        raw_rel = sp.get('path') or sp.get('file') or sp.get('name')
        if sid in src_by_id:
            issues.append({'code': 'duplicate_source', 'source_id': sid,
                           'detail': 'source id %s repeated; later entry skipped' % sid})
            continue
        if not raw_rel:
            issues.append({'code': 'source_missing_path', 'source_id': sid,
                           'detail': 'source %s has no path' % sid})
            continue
        rel = _rel(raw_rel)
        if ABS_PATH_RE.match(rel) or '..' in rel.split('/'):
            issues.append({'code': 'absolute_path_rejected', 'source_id': sid, 'file': rel,
                           'detail': 'source paths must be relative to the case directory'})
            continue
        if rel.startswith('./'):
            rel = rel[2:]
        try:
            table = load_table(base / rel, sp.get('format'))
        except TableError as exc:
            issues.append({'code': 'source_unreadable', 'source_id': sid, 'file': rel,
                           'detail': str(exc)})
            continue
        except Exception as exc:  # pragma: no cover - defensive
            issues.append({'code': 'source_unreadable', 'source_id': sid, 'file': rel,
                           'detail': type(exc).__name__})
            continue
        rec = {'id': sid, 'file': rel, 'format': table['format'],
               'sha256': table['sha256'], 'bytes': table['bytes'],
               'n_rows': table['n_rows'], 'n_cols': table['n_cols'],
               'header': table['header'],
               'columns': [{'letter': col_letter(j), 'index': j + 1, 'name': h}
                           for j, h in enumerate(table['header'])]}
        sources.append(rec)
        tables[sid] = table
        src_by_id[sid] = rec

    entries, used_ids = [], set()
    selections = case.get('selections')
    if selections is None:
        selections = case.get('values')
    if selections is None:
        selections = []
    if not isinstance(selections, list):
        issues.append({'code': 'bad_selections', 'detail': 'selections must be a list'})
        selections = []
    if not selections:
        issues.append({'code': 'no_selections', 'detail': 'case defines no selections'})

    for i, sel in enumerate(selections):
        if not isinstance(sel, dict):
            issues.append({'code': 'bad_selection', 'detail': 'selection %d is not an object' % (i + 1)})
            continue
        raw_id = str(sel.get('id') or 'E%02d' % (i + 1))
        eid = raw_id
        if eid in used_ids:
            k = 2
            while '%s-%d' % (raw_id, k) in used_ids:
                k += 1
            eid = '%s-%d' % (raw_id, k)
            issues.append({'code': 'duplicate_entry_id', 'entry_id': eid,
                           'detail': 'entry id %s already used; renamed to %s' % (raw_id, eid)})
        src_ref = sel.get('source')
        if src_ref is None:
            src_ref = sel.get('table', sel.get('source_id'))
        sid = None
        if isinstance(src_ref, str) and src_ref.strip():
            ref = src_ref.strip()
            if ref in src_by_id:
                sid = ref
            else:
                ref_n = _rel(ref)
                for s in sources:
                    if s['file'] == ref_n or Path(s['file']).name == Path(ref_n).name:
                        sid = s['id']
                        break
        elif src_ref is None and len(sources) == 1:
            sid = sources[0]['id']
        if sid is None:
            issues.append({'code': 'selection_unresolved', 'selection_id': raw_id,
                           'detail': 'unknown source %r' % (src_ref,)})
            continue
        table = tables[sid]
        srec = src_by_id[sid]
        try:
            r_idx = resolve_row(table, sel.get('row'), sel.get('row_key'))
            c_spec = sel.get('column', sel.get('col'))
            if c_spec is None:
                raise TableError('selection needs column')
            c_idx = resolve_column(table, c_spec)
        except TableError as exc:
            issues.append({'code': 'selection_unresolved', 'selection_id': raw_id,
                           'detail': str(exc)})
            continue
        raw_cell = table['rows'][r_idx][c_idx] if c_idx < len(table['rows'][r_idx]) else ''
        header = table['header'][c_idx]
        h_unit = header_unit(header)
        parsed = parse_cell(raw_cell, h_unit)
        entry = {
            'id': eid,
            'label': str(sel.get('label') or '%s row %d' % (header_base(header), r_idx + 1)),
            'quantity': str(sel.get('quantity') or header_base(header)),
            'status': 'ok',
            'raw_cell': raw_cell,
            'value_text': parsed['value_text'],
            'value_decimal': parsed['value_decimal'],
            'uncertainty': parsed['uncertainty'],
            'unit_raw': parsed['unit_raw'],
            'unit_canonical': parsed['unit_canonical'],
            'unit_known': parsed['unit_known'],
            'dimension': parsed['dimension'],
            'unit_from': parsed['unit_from'],
            'header_unit': h_unit,
            'unit_conflict': False,
            'note': str(sel.get('note') or ''),
            'provenance': {
                'source_id': sid, 'file': srec['file'], 'sha256': srec['sha256'],
                'format': srec['format'], 'row': r_idx + 1,
                'row_line': table['row_lines'][r_idx],
                'row_start_line': table['row_start_lines'][r_idx],
                'column': col_letter(c_idx), 'column_index': c_idx + 1,
                'header': header,
            },
        }
        if not parsed['ok']:
            entry['status'] = 'unparsed'
            issues.append({'code': 'non_numeric_cell', 'entry_id': eid,
                           'detail': '%s: %r (%s)' % (header, raw_cell, parsed.get('error') or 'unparsed')})
        if parsed['unit_from'] == 'cell' and h_unit:
            hu = normalize_unit(h_unit)
            if hu['canonical'] != parsed['unit_canonical']:
                if entry['status'] == 'ok':
                    entry['status'] = 'unit_mismatch_cell_header'
                issues.append({'code': 'cell_header_unit_mismatch', 'entry_id': eid,
                               'detail': 'cell unit %r (%s) vs header unit %r (%s)' % (
                                   parsed['unit_raw'], parsed['unit_canonical'], h_unit, hu['canonical'])})
        entries.append(entry)
        used_ids.add(eid)

    conflicts = []
    groups = {}
    for e in entries:
        groups.setdefault(e['quantity'], []).append(e)
    for q in sorted(groups):
        es = groups[q]
        units = sorted({(e['unit_canonical'] or '') for e in es})
        if len(units) > 1:
            conflicts.append({'quantity': q, 'units': units, 'entry_ids': [e['id'] for e in es]})
            for e in es:
                e['unit_conflict'] = True
            issues.append({'code': 'unit_conflict', 'quantity': q,
                           'detail': 'mixed canonical units: ' + ', '.join(u or '(none)' for u in units)})
    return {'schema': 'plugin-personal-ledger/v1', 'case_id': case_id,
            'source_root': source_root, 'sources': sources,
            'unit_conflict_groups': conflicts, 'entries': entries, 'issues': issues}


def _candidates(ledger, source_dir, ledger_dir):
    root = _rel(ledger.get('source_root') or '.') or '.'
    if source_dir is not None:
        sd = Path(source_dir)
        return [sd / root, sd] if root not in ('', '.') else [sd]
    ld = Path(ledger_dir) if ledger_dir is not None else Path('.')
    cands = []
    if root not in ('', '.'):
        cands.append(ld / root)
    cands.extend([ld, ld.parent])
    return cands


def _locate_source(rel, ledger, source_dir, ledger_dir):
    for cand in _candidates(ledger, source_dir, ledger_dir):
        p = cand / rel
        if p.is_file():
            return p
    return None


def has_complete_provenance(entry):
    p = entry.get('provenance') or {}
    if not all(p.get(k) not in (None, '') for k in PROVENANCE_KEYS):
        return False
    if not re.fullmatch(r'[0-9a-f]{64}', str(p.get('sha256', ''))):
        return False
    return True


def verify_ledger(ledger, source_dir=None, ledger_dir=None):
    """Independently re-read every cited source cell and compare with the ledger."""
    src_map = {s.get('id'): s for s in ledger.get('sources', [])}
    results, cache = [], {}
    for e in ledger.get('entries', []):
        p = e.get('provenance') or {}
        rel = _rel(p.get('file') or '')
        rec = {'id': e.get('id'), 'file': rel, 'row': p.get('row'), 'column': p.get('column'),
               'hash_match': False, 'raw_match': False, 'value_match': False,
               'status': 'ok', 'detail': ''}
        path = _locate_source(rel, ledger, source_dir, ledger_dir) if rel else None
        if path is None:
            rec['status'] = 'source_missing'
            rec['detail'] = 'source file not found: %s' % rel
            results.append(rec)
            continue
        digest = sha256(path.read_bytes()).hexdigest()
        rec['hash_match'] = (digest == p.get('sha256'))
        key = str(path)
        if key not in cache:
            fmt = (src_map.get(p.get('source_id')) or {}).get('format')
            try:
                cache[key] = load_table(path, fmt)
            except Exception:
                cache[key] = None
        table = cache[key]
        if table is None:
            rec['status'] = 'source_unreadable'
            rec['detail'] = 'cannot parse source: %s' % rel
            results.append(rec)
            continue
        try:
            row_i = int(p.get('row')) - 1
            if p.get('column_index'):
                col_i = int(p.get('column_index')) - 1
            else:
                col_i = resolve_column(table, p.get('column'))
            if row_i < 0 or row_i >= table['n_rows'] or col_i < 0 or col_i >= table['n_cols']:
                raise TableError('cell out of range')
            raw_now = table['rows'][row_i][col_i]
            hdr_now = table['header'][col_i]
        except Exception as exc:
            rec['status'] = 'cell_missing'
            rec['detail'] = str(exc) or type(exc).__name__
            results.append(rec)
            continue
        rec['raw_match'] = (raw_now == e.get('raw_cell'))
        parsed = parse_cell(raw_now, header_unit(hdr_now))
        exp_unparsed = (e.get('status') == 'unparsed')
        rec['value_match'] = (
            parsed['value_decimal'] == e.get('value_decimal')
            and parsed['unit_canonical'] == e.get('unit_canonical')
            and (parsed['ok'] is False) == exp_unparsed)
        if rec['hash_match'] and rec['raw_match'] and rec['value_match']:
            rec['status'] = 'ok'
        elif rec['raw_match'] and rec['value_match']:
            rec['status'] = 'source_modified_cell_ok'
            rec['detail'] = 'source hash differs but the cited cell is unchanged'
        elif not rec['raw_match']:
            rec['status'] = 'raw_mismatch'
            rec['detail'] = 'stored raw %r vs current %r' % (e.get('raw_cell'), raw_now)
        else:
            rec['status'] = 'value_mismatch'
            rec['detail'] = 'stored value/unit differs from re-parse of the source cell'
        results.append(rec)
    n_ok = sum(1 for r in results if r['status'] == 'ok')
    return {'verified': bool(results) and n_ok == len(results),
            'entries': len(results), 'ok': n_ok, 'failed': len(results) - n_ok,
            'hash_ok': sum(1 for r in results if r['hash_match']),
            'raw_ok': sum(1 for r in results if r['raw_match']),
            'value_ok': sum(1 for r in results if r['value_match']),
            'results': results}


def lookup_entry(ledger, query, source_dir=None, ledger_dir=None):
    """Return a back-to-source card for one entry id (or a unique id/label substring)."""
    q = str(query).strip()
    entries = ledger.get('entries', [])
    e = next((x for x in entries if x.get('id') == q), None)
    if e is None:
        low = q.lower()
        hits = [x for x in entries if low and (
            low in str(x.get('id', '')).lower() or low in str(x.get('label', '')).lower()
            or low in str(x.get('raw_cell', '')).lower())]
        if len(hits) != 1:
            return {'found': False, 'query': q, 'candidates': [h.get('id') for h in hits]}
        e = hits[0]
    sub = {'sources': ledger.get('sources', []), 'entries': [e],
           'source_root': ledger.get('source_root')}
    rep = verify_ledger(sub, source_dir, ledger_dir)
    p = e.get('provenance') or {}
    card = {'found': True, 'id': e.get('id'), 'label': e.get('label'),
            'value_text': e.get('value_text'), 'uncertainty': e.get('uncertainty'),
            'value_decimal': e.get('value_decimal'),
            'unit_canonical': e.get('unit_canonical'), 'unit_raw': e.get('unit_raw'),
            'unit_from': e.get('unit_from'), 'quantity': e.get('quantity'),
            'raw_cell': e.get('raw_cell'), 'entry_status': e.get('status'),
            'provenance': p, 'recheck': rep['results'][0] if rep['results'] else None,
            'source_excerpt': []}
    rel = _rel(p.get('file') or '')
    path = _locate_source(rel, ledger, source_dir, ledger_dir) if rel else None
    if path is not None and (p.get('row_line') or p.get('row_start_line')):
        try:
            lines = path.read_text('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').split('\n')
            start = int(p.get('row_start_line') or p.get('row_line'))
            end = int(p.get('row_line') or start)
            lo = max(1, start - 1)
            hi = min(len(lines), end + 1)
            picked = list(range(lo, hi + 1))
            if len(picked) > 8:
                picked = picked[:4] + [None] + picked[-2:]
            for k in picked:
                if k is None:
                    card['source_excerpt'].append({'line': None, 'text': '...'})
                else:
                    card['source_excerpt'].append({'line': k, 'text': lines[k - 1][:240]})
        except Exception:
            card['source_excerpt'] = []
    return card


def format_lookup_card(card):
    """Human-readable Chinese back-to-source card (no absolute paths)."""
    if not card.get('found'):
        cands = card.get('candidates') or []
        tail = ('; 候选: ' + ', '.join(str(c) for c in cands)) if cands else ''
        return '未找到条目 %r%s' % (card.get('query'), tail)
    p = card.get('provenance') or {}
    rc = card.get('recheck') or {}
    val = card.get('value_text') or '(未解析)'
    unc = (' ± ' + card['uncertainty']) if card.get('uncertainty') else ''
    lines = [
        '回查卡片 %s | %s' % (card.get('id'), card.get('label')),
        '  数值: %s%s；规范单位 %s（原表写法 %s，来源: %s）' % (
            val, unc, card.get('unit_canonical') or '(无)', card.get('unit_raw') or '(无)',
            card.get('unit_from')),
        '  原表: %s，第 %s 数据行，%s 列（表头 %s），文件第 %s 行，sha256 %s' % (
            p.get('file'), p.get('row'), p.get('column'), p.get('header'),
            p.get('row_line') if p.get('row_line') is not None else '(JSON 表无物理行号)',
            str(p.get('sha256') or '')[:12]),
        '  原文单元格: "%s"' % card.get('raw_cell'),
        '  复核: %s (hash_match=%s, raw_match=%s, value_match=%s)%s' % (
            rc.get('status'), rc.get('hash_match'), rc.get('raw_match'), rc.get('value_match'),
            ('；' + rc['detail']) if rc.get('detail') else ''),
    ]
    if card.get('source_excerpt'):
        lines.append('  来源上下文:')
        for ex in card['source_excerpt']:
            if ex.get('line') is None:
                lines.append('    ...')
            else:
                lines.append('    %d | %s' % (ex['line'], ex['text']))
    return '\n'.join(lines)


NUM_TAIL_RE = re.compile(
    r'(?<![A-Za-z0-9_.])(?P<num>[+\-−]?\d(?:[\d,]*\d)?(?:\.\d+)?)'
    r'\s*(?P<unc>±\s*\d(?:[\d,]*\d)?(?:\.\d+)?\s*)?$')


def _token_before(line, pos):
    """Return (token dict or None, span or None) for the token immediately before pos."""
    prefix = line[:pos]
    tail = prefix[-90:]
    base = pos - len(tail)
    for qm in QTY_RE.finditer(tail):
        if qm.end() >= len(tail) - 3:
            return ({'num': qm.group('num'), 'unc': qm.group('unc'), 'unit': qm.group('unit'),
                     'token': qm.group(0).strip()}, (base + qm.start(), pos))
    nm = NUM_TAIL_RE.search(tail)
    if nm is not None:
        return ({'num': nm.group('num'), 'unc': nm.group('unc'), 'unit': None,
                 'token': nm.group(0).strip()}, (base + nm.start(), pos))
    return None, None


def check_draft(text, entries, allow=None):
    """Check number+unit tokens cited as [@ENTRY_ID] in a draft against ledger entries."""
    emap = {e.get('id'): e for e in entries}
    allow_set = {str(a).strip() for a in (allow or []) if str(a).strip()}
    norm_text = str(text).replace('\r\n', '\n').replace('\r', '\n')
    citations, problems, untraced = [], [], []
    for ln, line in enumerate(norm_text.split('\n'), 1):
        claimed = []
        for m in CITE_RE.finditer(line):
            eid = m.group(1)
            tok, span = _token_before(line, m.start())
            if span is not None:
                claimed.append((span[0], m.end()))
            item = {'id': eid, 'line': ln, 'column': m.start() + 1, 'status': 'ok', 'detail': ''}
            ent = emap.get(eid)
            if tok is not None:
                item['token'] = tok['token']
            if ent is None:
                item['status'] = 'unknown_entry'
                item['detail'] = 'no ledger entry with id %s' % eid
                problems.append(item)
                citations.append(item)
                continue
            item['expected'] = {'value': ent.get('value_decimal'),
                                'uncertainty': ent.get('uncertainty'),
                                'unit': ent.get('unit_canonical')}
            if tok is None:
                item['status'] = 'missing_value_token'
                item['detail'] = 'no number+unit token immediately before the citation'
                problems.append(item)
                citations.append(item)
                continue
            num = parse_decimal(tok['num'])
            unc = parse_decimal(re.sub(r'^[±\s]+', '', tok['unc'])) if tok['unc'] else None
            uinfo = normalize_unit(tok['unit']) if tok['unit'] is not None else None
            item['found'] = {
                'value': None if num is None else plain_decimal(num),
                'uncertainty': None if unc is None else plain_decimal(unc),
                'unit_raw': tok['unit'].strip() if tok['unit'] else None,
                'unit_canonical': uinfo['canonical'] if uinfo else None,
            }
            e_val = parse_decimal(ent['value_decimal']) if ent.get('value_decimal') is not None else None
            e_unc = parse_decimal(ent['uncertainty']) if ent.get('uncertainty') else None
            if num is None or e_val is None or num != e_val:
                item['status'] = 'value_mismatch'
                item['detail'] = 'draft value %s vs ledger %s' % (
                    item['found']['value'], ent.get('value_decimal'))
                problems.append(item)
            elif uinfo is None and ent.get('unit_canonical'):
                item['status'] = 'unit_missing'
                item['detail'] = 'draft omits the unit %r' % (ent.get('unit_canonical'),)
                problems.append(item)
            elif uinfo is not None and uinfo['canonical'] != ent.get('unit_canonical'):
                item['status'] = 'unit_mismatch'
                item['detail'] = 'draft unit %r (%s) vs ledger %r (%s)' % (
                    tok['unit'].strip(), uinfo['canonical'],
                    ent.get('unit_raw'), ent.get('unit_canonical'))
                problems.append(item)
            elif unc is not None and e_unc is not None and unc != e_unc:
                item['status'] = 'uncertainty_mismatch'
                item['detail'] = 'draft uncertainty %s vs ledger %s' % (
                    plain_decimal(unc), ent.get('uncertainty'))
                problems.append(item)
            elif unc is not None and e_unc is None:
                item['status'] = 'uncertainty_extra'
                item['detail'] = 'ledger entry carries no uncertainty'
                problems.append(item)
            elif e_unc is not None and unc is None:
                item['status'] = 'uncertainty_omitted'
                item['detail'] = 'ledger uncertainty ± %s is not shown in the draft' % ent.get('uncertainty')
                problems.append(item)
            citations.append(item)
        for qm in QTY_RE.finditer(line):
            s, e2 = qm.start(), qm.end()
            if any(s < ce and e2 > cs for cs, ce in claimed):
                continue
            tok_text = qm.group(0).strip()
            if tok_text in allow_set or qm.group('num') in allow_set:
                continue
            untraced.append({'line': ln, 'column': s + 1, 'token': tok_text})
    counts = {}
    for it in citations:
        counts[it['status']] = counts.get(it['status'], 0) + 1
    return {'citations_total': len(citations),
            'ok': counts.get('ok', 0),
            'problems': len(problems),
            'problem_counts': {k: counts[k] for k in sorted(counts) if k != 'ok'},
            'untraced_total': len(untraced),
            'passed': len(problems) == 0 and len(untraced) == 0 and len(citations) > 0,
            'citations': citations, 'untraced': untraced, 'allow': sorted(allow_set)}
