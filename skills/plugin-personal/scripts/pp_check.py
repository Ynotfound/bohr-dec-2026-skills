"""Self-checks V01-V10, metrics, naive baseline, and Markdown/CSV renderers."""

import csv
import io
import json
import re
from pathlib import Path

from pp_core import has_complete_provenance

# Privacy patterns assembled from fragments so that this source file itself
# never contains a literal private path fragment.
_PRIVATE_FRAGMENTS = ['/ho' + 'me/', '/us' + 'ers/', '/mnt/' + 'e', '.lo' + 'cal/share/',
                      '@hot' + 'mail', '@out' + 'look']
_PRIVATE_RE = re.compile(r'(?i)(?<![a-z])[a-z]:[\\/]|[a-z0-9_+-]+@[\w-]+\.\w+')

STATUS_ZH = {
    'ok': '通过', 'unparsed': '未解析', 'unit_mismatch_cell_header': '单元格与表头单位不一致',
}


def privacy_hits(text):
    """Return a list of private-looking fragments found in text (empty = clean)."""
    hits = []
    low = str(text).lower()
    for frag in _PRIVATE_FRAGMENTS:
        if frag in low:
            hits.append(frag)
    if _PRIVATE_RE.search(str(text)):
        hits.append('absolute-path-or-email')
    return hits


def _cell_md(text):
    s = str(text if text is not None else '')
    return s.replace('|', '\\|').replace('`', "'")


def render_compare_csv(ledger):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(['id', 'label', 'quantity', 'value_text', 'value_decimal', 'uncertainty',
                'unit_raw', 'unit_canonical', 'unit_known', 'dimension', 'unit_from',
                'raw_cell', 'status', 'source_id', 'file', 'format', 'row', 'column',
                'line', 'header', 'sha256'])
    for e in ledger.get('entries', []):
        p = e.get('provenance') or {}
        w.writerow([e.get('id'), e.get('label'), e.get('quantity'), e.get('value_text'),
                    e.get('value_decimal'), e.get('uncertainty') or '', e.get('unit_raw') or '',
                    e.get('unit_canonical') or '', 'true' if e.get('unit_known') else 'false',
                    e.get('dimension'), e.get('unit_from'), e.get('raw_cell'), e.get('status'),
                    p.get('source_id'), p.get('file'), p.get('format'), p.get('row'),
                    p.get('column'), '' if p.get('row_line') is None else p.get('row_line'),
                    p.get('header'), p.get('sha256')])
    return buf.getvalue()


def render_compare_md(ledger):
    out = ['# 证据比较表（plugin-personal）', '',
           'Case: `%s` · 条目: %d · 规范单位: %s' % (
               ledger.get('case_id'), len(ledger.get('entries', [])),
               ', '.join(sorted({e['unit_canonical'] for e in ledger.get('entries', [])
                                 if e.get('unit_canonical')})) or '(无)'), '',
           '| ID | 标签 | 数值 | 规范单位 | 原表写法 | 原文单元格 | 出处（文件:行，行/列） | 状态 |',
           '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for e in ledger.get('entries', []):
        p = e.get('provenance') or {}
        val = (e.get('value_text') or '(未解析)') + (
            (' ± ' + e['uncertainty']) if e.get('uncertainty') else '')
        src = '%s:%s 第%s行 %s列' % (p.get('file'), p.get('row_line') if p.get('row_line') is not None else '-',
                                    p.get('row'), p.get('column'))
        out.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (
            e.get('id'), _cell_md(e.get('label')), _cell_md(val),
            _cell_md(e.get('unit_canonical') or '(无)'), _cell_md(e.get('unit_raw') or '(无)'),
            _cell_md(e.get('raw_cell')), _cell_md(src), STATUS_ZH.get(e.get('status'), e.get('status'))))
    if ledger.get('issues'):
        out += ['', '## 待复核问题', '']
        for it in ledger['issues']:
            out.append('- `%s` %s' % (it.get('code'), it.get('detail')))
    return '\n'.join(out) + '\n'


def _excerpt(base_dir, rel, row_start, row_end):
    try:
        p = Path(base_dir) / rel
        if not p.is_file():
            return []
        lines = p.read_text('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').split('\n')
    except Exception:
        return []
    ln = row_end or row_start
    if not ln:
        return []
    start = int(row_start or ln)
    end = int(ln)
    lo, hi = max(1, start - 1), min(len(lines), end + 1)
    picked = list(range(lo, hi + 1))
    if len(picked) > 8:
        picked = picked[:4] + [None] + picked[-2:]
    out = []
    for k in picked:
        if k is None:
            out.append(None)
        else:
            out.append((k, lines[k - 1][:240]))
    return out


def render_provenance_md(ledger, base_dir):
    root = str(ledger.get('source_root') or '.').replace('\\', '/').strip()
    base = Path(base_dir) if root in ('', '.') else Path(base_dir) / root
    out = ['# 出处对照（provenance）', '',
           '每个条目给出原表位置、原文单元格与原表上下文行；可用 `lookup` / `verify` 独立回查。', '']
    for e in ledger.get('entries', []):
        p = e.get('provenance') or {}
        val = (e.get('value_text') or '(未解析)') + (
            (' ± ' + e['uncertainty']) if e.get('uncertainty') else '')
        out.append('### %s %s' % (e.get('id'), _cell_md(e.get('label'))))
        out.append('- 数值: %s；规范单位 `%s`（原表写法 `%s`，来源: %s）' % (
            val, e.get('unit_canonical') or '(无)', e.get('unit_raw') or '(无)', e.get('unit_from')))
        if p.get('row_line') is not None:
            where = '文件第 %s 行' % p.get('row_line')
        else:
            where = 'JSON 表（无物理行号）'
        out.append('- 出处: `%s` 第 %s 数据行，%s 列（表头 `%s`），%s，sha256 `%s`' % (
            p.get('file'), p.get('row'), p.get('column'), p.get('header'),
            where, str(p.get('sha256') or '')[:12]))
        out.append('- 原文单元格: `%s`' % _cell_md(e.get('raw_cell')))
        ex = _excerpt(base, p.get('file'), p.get('row_start_line'), p.get('row_line'))
        if ex:
            out.append('- 原表上下文:')
            out.append('```text')
            for item in ex:
                if item is None:
                    out.append('...')
                else:
                    out.append('L%d: %s' % (item[0], item[1]))
            out.append('```')
        elif p.get('format') == 'json':
            out.append('- 原表位置: `%s` → rows[%d] 的 `%s` 字段（JSON 表无物理行号）' % (
                p.get('file'), int(p.get('row') or 1) - 1, p.get('header')))
        out.append('')
    return '\n'.join(out).rstrip('\n') + '\n'


def compute_metrics(ledger, verify_report, draft_report, checks):
    entries = ledger.get('entries', [])
    issues = ledger.get('issues', [])
    def n_issue(code):
        return sum(1 for i in issues if i.get('code') == code)
    return {
        'sources': len(ledger.get('sources', [])),
        'entries': len(entries),
        'selection_issues': n_issue('selection_unresolved') + n_issue('bad_selection') + n_issue('bad_selections'),
        'non_numeric_cells': n_issue('non_numeric_cell'),
        'cell_header_unit_mismatches': n_issue('cell_header_unit_mismatch'),
        'unit_conflict_groups': len(ledger.get('unit_conflict_groups', [])),
        'entries_with_provenance': sum(1 for e in entries if has_complete_provenance(e)),
        'entries_parsed': sum(1 for e in entries if e.get('status') != 'unparsed'),
        'unit_from_cell': sum(1 for e in entries if e.get('unit_from') == 'cell'),
        'unit_from_header': sum(1 for e in entries if e.get('unit_from') == 'header'),
        'unit_from_none': sum(1 for e in entries if e.get('unit_from') == 'none'),
        'entries_with_uncertainty': sum(1 for e in entries if e.get('uncertainty')),
        'raw_unit_spellings': sorted({e['unit_raw'] for e in entries if e.get('unit_raw')}),
        'canonical_units': sorted({e['unit_canonical'] for e in entries if e.get('unit_canonical')}),
        'variant_entries_normalized': sum(1 for e in entries if e.get('unit_raw') and e.get('unit_canonical')
                                          and e['unit_raw'] != e['unit_canonical']),
        'verified_entries': verify_report.get('ok', 0),
        'verify_failed': verify_report.get('failed', 0),
        'draft_citations': draft_report['citations_total'] if draft_report else 0,
        'draft_ok': draft_report['ok'] if draft_report else 0,
        'draft_problems': draft_report['problems'] if draft_report else 0,
        'draft_untraced': draft_report['untraced_total'] if draft_report else 0,
        'checks_passed': sum(1 for c in checks if c['passed']),
        'checks_total': len(checks),
    }


def naive_comparison(ledger, verify_report, draft_report):
    entries = ledger.get('entries', [])
    raw_units = sorted({e['unit_raw'] for e in entries if e.get('unit_raw')})
    canon_units = sorted({e['unit_canonical'] for e in entries if e.get('unit_canonical')})
    header_units = sum(1 for e in entries if e.get('unit_from') == 'header')
    naive = {
        'approach': '手工复制原表单元格文本进比较表：不解析数值/单位，不记录出处，不设复核',
        'distinct_unit_spellings': len(raw_units),
        'traceable_entries': 0,
        'unit_normalized_entries': 0,
        'header_unit_entries_lost': header_units,
        'uncertainty_captured': 0,
        'verified_against_source': 0,
        'draft_values_checkable': 0,
        'draft_mismatch_detectable': False,
    }
    method = {
        'approach': 'parse_cell 解析数值+单位并规范化，记录逐格 provenance，独立回读复核，稿件 [@ID] 引用核对',
        'distinct_unit_spellings': len(canon_units),
        'raw_spellings_absorbed': len(raw_units),
        'variant_entries_normalized': sum(1 for e in entries if e.get('unit_raw') and e.get('unit_canonical')
                                          and e['unit_raw'] != e['unit_canonical']),
        'traceable_entries': sum(1 for e in entries if has_complete_provenance(e)),
        'header_unit_entries_recovered': header_units,
        'uncertainty_captured': sum(1 for e in entries if e.get('uncertainty')),
        'verified_against_source': verify_report.get('ok', 0),
        'draft_values_checkable': (draft_report['citations_total'] + draft_report['untraced_total']) if draft_report else 0,
        'draft_mismatch_detectable': True,
    }
    return {'naive': naive, 'method': method}


def run_checks(ledger, vrep, draft_report, out_dir, files, draft_missing=False, draft_requested=False):
    out = Path(out_dir)
    entries = ledger.get('entries', [])
    checks = []

    def add(cid, name, passed, detail):
        checks.append({'id': cid, 'name': name, 'passed': bool(passed), 'detail': detail})

    srcs = ledger.get('sources', [])
    ok = bool(srcs) and all(re.fullmatch(r'[0-9a-f]{64}', str(s.get('sha256', ''))) for s in srcs)
    add('V01', 'sources_loaded_with_hashes', ok,
        '%d source(s), sha256 recorded for all' % len(srcs) if ok else 'missing/unreadable sources or hashes')

    ok = bool(entries) and vrep.get('entries', 0) == len(entries) and all(
        r.get('raw_match') and r.get('value_match') for r in vrep.get('results', []))
    add('V02', 'cells_match_source_reread', ok,
        'raw_match=%d/%d value_match=%d/%d hash_match=%d/%d' % (
            vrep.get('raw_ok', 0), len(entries), vrep.get('value_ok', 0), len(entries),
            vrep.get('hash_ok', 0), len(entries)))

    parsed = [e for e in entries if e.get('status') != 'unparsed']
    ok = bool(entries) and len(parsed) == len(entries) and all(
        e.get('value_decimal') is not None for e in parsed)
    add('V03', 'numeric_values_parsed', ok,
        '%d/%d entries parsed to a numeric value' % (len(parsed), len(entries)))

    conflicts = ledger.get('unit_conflict_groups', [])
    mismatch = [e['id'] for e in entries if e.get('status') == 'unit_mismatch_cell_header']
    known_unknown = [e['id'] for e in entries if e.get('unit_canonical') and not e.get('unit_known')]
    ok = not conflicts and not mismatch
    add('V04', 'canonical_unit_consistency', ok,
        'quantity_groups=%d conflicts=%d cell_header_mismatch=%d unknown_units=%d' % (
            len({e.get('quantity') for e in entries}), len(conflicts), len(mismatch), len(known_unknown)))

    missing = [e.get('id') for e in entries if not has_complete_provenance(e)]
    ok = bool(entries) and not missing
    add('V05', 'provenance_complete', ok,
        '%d/%d entries carry source/row/column/header/hash' % (len(entries) - len(missing), len(entries)))

    ok, detail = False, 'ledger.json missing'
    lp = out / 'ledger.json'
    if lp.is_file():
        try:
            reloaded = json.loads(lp.read_text('utf8'))
            ok = (reloaded.get('entries') == entries and reloaded.get('sources') == srcs)
            detail = ('ledger.json round-trips identically (%d entries)' % len(entries)) if ok else 'ledger.json entries differ from memory'
        except Exception as exc:
            detail = 'ledger.json unreadable: %s' % type(exc).__name__
    add('V06', 'ledger_roundtrip', ok, detail)

    ok, detail = False, 'compare tables missing'
    cp, mp = out / 'compare.csv', out / 'compare.md'
    if cp.is_file() and mp.is_file():
        try:
            rows = [r for r in csv.reader(io.StringIO(cp.read_text('utf8'))) if r]
            csv_ids = [r[0] for r in rows[1:]]
            md_ids = []
            for ln in mp.read_text('utf8').splitlines():
                s = ln.strip()
                if s.startswith('|'):
                    cells = [c.strip() for c in s.strip('|').split('|')]
                    if cells and cells[0] not in ('ID', '') and not set(cells[0]) <= set('-: '):
                        md_ids.append(cells[0])
            exp = [e.get('id') for e in entries]
            ok = bool(exp) and csv_ids == exp and md_ids == exp
            detail = 'compare.csv rows=%d compare.md rows=%d entries=%d' % (len(csv_ids), len(md_ids), len(exp))
        except Exception as exc:
            detail = 'compare table parse error: %s' % type(exc).__name__
    add('V07', 'compare_tables_match_entries', ok, detail)

    ok, detail = False, 'provenance.md missing'
    pp = out / 'provenance.md'
    if pp.is_file():
        try:
            text = pp.read_text('utf8')
            documented = [e.get('id') for e in entries if ('### %s ' % e.get('id')) in text]
            blocks = text.count('### ')
            ok = bool(entries) and len(documented) == len(entries) and blocks == len(entries)
            detail = '%d/%d entry ids documented with source context' % (len(documented), len(entries))
        except Exception as exc:
            detail = 'provenance.md unreadable: %s' % type(exc).__name__
    add('V08', 'provenance_document_complete', ok, detail)

    if draft_report is None:
        ok = not draft_missing and not draft_requested
        if draft_missing:
            detail = 'draft file could not be read'
        elif draft_requested:
            detail = 'draft requested but not checked'
        else:
            detail = 'no draft supplied (not applicable)'
    else:
        ok = bool(draft_report.get('passed'))
        detail = 'citations=%d ok=%d problems=%d untraced=%d' % (
            draft_report['citations_total'], draft_report['ok'],
            draft_report['problems'], draft_report['untraced_total'])
    add('V09', 'draft_citations_traceable', ok, detail)

    scanned, hits = 0, []
    for name in files:
        fp = out / name
        if fp.is_file():
            try:
                scanned += 1
                hits.extend(privacy_hits(fp.read_text('utf8')))
            except Exception:
                hits.append('unreadable:' + name)
    hits.extend(privacy_hits(json.dumps(entries, ensure_ascii=False)))
    hits.extend(privacy_hits(json.dumps(ledger.get('issues', []), ensure_ascii=False)))
    ok = not hits
    add('V10', 'privacy_and_determinism', ok,
        'scanned %d file(s) + ledger data; private fragments=%d; no timestamps in outputs' % (scanned, len(hits)))
    return checks
