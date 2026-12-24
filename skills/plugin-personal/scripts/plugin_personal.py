#!/usr/bin/env python3
"""plugin-personal CLI: turn source-table values into a traceable comparison ledger.

Pure Python standard library, offline, deterministic. Entry points:
  run / lookup / verify / checktext / demo / version
"""

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pp_check  # noqa: E402
import pp_core  # noqa: E402

VERSION = '1.0.0'
SCHEMA_RESULT = 'plugin-personal-result/v1'
LIMITATIONS = [
    '单位规范化只做同义写法归并（如 mAh g-1 / mA h g^-1 -> mAh/g），不做量纲换算或数值缩放（°C 不换算为 K，Ah/kg 不折算为 mAh/g）；同一量出现不同规范单位时只标 unit_conflict，不自动裁定。',
    '数值解析按单元格文本确定性完成：支持 ± 不确定度、千分位与科学计数法；范围值、不等式、括号负号或带脚注标记的单元格记为 unparsed，需人工处理。',
    '稿件核对依赖显式 [@条目ID] 引用标记，只检查紧跟标记之前的“数值+单位”记号；未带单位或未紧邻标记的数字不做语义猜测。',
    '不调用模型、不联网；不做 OCR 或 PDF/Excel 二进制表格解析（仅 CSV/TSV/分号分隔文本、Markdown 管道表、JSON 表）。',
]


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + '\n'


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf8', newline='\n')


def base_result(case_id, status, reason):
    return {
        'schema': SCHEMA_RESULT, 'plugin': 'plugin-personal', 'version': VERSION,
        'case_id': case_id, 'status': status,
        'summary': {'entries': 0, 'sources': 0, 'checks_passed': 0, 'checks_total': 0, 'verified': False},
        'entries': [], 'sources': [], 'unit_conflict_groups': [], 'issues': [{'code': 'input_error', 'detail': reason}],
        'draft_check': None,
        'verification': {'verified': False, 'entries': 0, 'ok': 0, 'failed': 0,
                         'hash_ok': 0, 'raw_ok': 0, 'value_ok': 0, 'results': []},
        'checks': [], 'metrics': {}, 'naive_comparison': {},
        'deliverables': ['result.json'], 'uncertainty': [reason], 'limitations': LIMITATIONS,
    }


def build_uncertainty(ledger, vrep, draft_report, draft_missing, draft_requested):
    unc = []
    entries = ledger.get('entries', [])
    if not ledger.get('sources'):
        unc.append('no readable source table; nothing could be extracted')
    elif not entries:
        unc.append('no selection resolved to a cell')
    n_unparsed = sum(1 for e in entries if e.get('status') == 'unparsed')
    if n_unparsed:
        unc.append('%d cell(s) could not be parsed into value+unit' % n_unparsed)
    for g in ledger.get('unit_conflict_groups', []):
        unc.append('unit conflict in quantity %r: %s (not auto-converted)' % (g['quantity'], ', '.join(g['units'])))
    mm = [e['id'] for e in entries if e.get('status') == 'unit_mismatch_cell_header']
    if mm:
        unc.append('cell unit differs from column header unit for: ' + ', '.join(mm))
    unknown = [e['id'] for e in entries if e.get('unit_canonical') and not e.get('unit_known')]
    if unknown:
        unc.append('unit spelling not in alias table (kept verbatim) for: ' + ', '.join(unknown))
    if vrep.get('failed'):
        unc.append('%d entr(y/ies) failed independent re-read verification' % vrep['failed'])
    if draft_requested and draft_missing:
        unc.append('draft file could not be read')
    if draft_report is not None:
        if draft_report['problems']:
            unc.append('%d draft citation problem(s) flagged; see draft_check' % draft_report['problems'])
        if draft_report['untraced_total']:
            unc.append('%d number+unit token(s) in draft carry no [@ID] citation' % draft_report['untraced_total'])
        if draft_report['citations_total'] == 0:
            unc.append('draft contains no [@ID] citation markers')
    if not draft_requested:
        unc.append('no draft supplied; manuscript consistency not checked')
    return unc


def run_case(case_path, out_dir, draft_override=None):
    case_path = Path(case_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        case = json.loads(case_path.read_text('utf-8-sig'))
        if not isinstance(case, dict):
            raise ValueError('case must be a JSON object')
    except Exception as exc:
        reason = 'cannot read case JSON (%s)' % type(exc).__name__
        result = base_result('', 'needs_input', reason)
        write_text(out / 'result.json', dumps(result))
        return result
    case_id = str(case.get('case_id') or 'case')
    case_dir = case_path.resolve().parent
    ledger = pp_core.build_ledger(case, case_dir)
    vrep = pp_core.verify_ledger(ledger, source_dir=case_dir)

    draft_requested = bool(draft_override or case.get('draft'))
    draft_report, draft_text, draft_name, draft_missing = None, None, None, False
    if draft_requested:
        try:
            if draft_override:
                dp = Path(draft_override)
                draft_name = dp.name
            else:
                raw = str(case.get('draft')).replace('\\', '/')
                dp = case_dir / raw
                draft_name = raw
            draft_text = dp.read_text('utf-8-sig')
        except Exception:
            draft_missing = True
    if draft_text is not None:
        draft_report = pp_core.check_draft(draft_text, ledger['entries'], case.get('untraced_allow'))
        draft_report['draft_file'] = draft_name
        draft_report['line_count'] = len(draft_text.replace('\r\n', '\n').replace('\r', '\n').split('\n'))

    ledger_doc = {'schema': ledger['schema'], 'case_id': case_id, 'source_root': ledger['source_root'],
                  'sources': ledger['sources'], 'unit_conflict_groups': ledger['unit_conflict_groups'],
                  'entries': ledger['entries'], 'issues': ledger['issues']}
    write_text(out / 'ledger.json', dumps(ledger_doc))
    write_text(out / 'compare.csv', pp_check.render_compare_csv(ledger))
    write_text(out / 'compare.md', pp_check.render_compare_md(ledger))
    write_text(out / 'provenance.md', pp_check.render_provenance_md(ledger, case_dir))
    if draft_report is not None:
        write_text(out / 'draft_check.json', dumps(draft_report))
    files = ['ledger.json', 'compare.csv', 'compare.md', 'provenance.md']
    if draft_report is not None:
        files.append('draft_check.json')
    checks = pp_check.run_checks(ledger, vrep, draft_report, out, files,
                                 draft_missing=draft_missing, draft_requested=draft_requested)
    checks_passed = sum(1 for c in checks if c['passed'])
    metrics = pp_check.compute_metrics(ledger, vrep, draft_report, checks)
    naive = pp_check.naive_comparison(ledger, vrep, draft_report)
    uncertainty = build_uncertainty(ledger, vrep, draft_report, draft_missing, draft_requested)
    fatal_codes = {'bad_source', 'bad_sources', 'duplicate_source', 'source_missing_path',
                   'absolute_path_rejected', 'source_unreadable', 'bad_selections', 'no_selections',
                   'bad_selection', 'duplicate_entry_id', 'selection_unresolved'}
    has_fatal = any(i.get('code') in fatal_codes for i in ledger['issues'])
    if not ledger['sources'] or not ledger['entries']:
        status = 'needs_input'
    elif checks_passed == len(checks) and not draft_missing and not has_fatal:
        status = 'complete'
    else:
        status = 'partial'
    result = {
        'schema': SCHEMA_RESULT, 'plugin': 'plugin-personal', 'version': VERSION,
        'case_id': case_id, 'status': status,
        'summary': {'entries': len(ledger['entries']), 'sources': len(ledger['sources']),
                    'checks_passed': checks_passed, 'checks_total': len(checks),
                    'verified': vrep['verified']},
        'entries': ledger['entries'], 'sources': ledger['sources'],
        'unit_conflict_groups': ledger['unit_conflict_groups'],
        'issues': ledger['issues'], 'draft_check': draft_report,
        'verification': vrep, 'checks': checks, 'metrics': metrics,
        'naive_comparison': naive,
        'deliverables': files + ['result.json'],
        'uncertainty': uncertainty, 'limitations': LIMITATIONS,
    }
    write_text(out / 'result.json', dumps(result))
    return result


def cmd_run(args):
    out = Path(args.out)
    try:
        result = run_case(Path(args.case), out, args.draft)
    except Exception as exc:
        reason = 'run failed: %s' % type(exc).__name__
        result = base_result('', 'needs_input', reason)
        try:
            write_text(out / 'result.json', dumps(result))
        except Exception:
            pass
    s = result['summary']
    d = result.get('draft_check')
    print('status=%s entries=%d checks=%d/%d verified=%s draft=%s' % (
        result['status'], s['entries'], s['checks_passed'], s['checks_total'], s['verified'],
        ('passed' if d['passed'] else 'issues') if d else 'none'))
    print('deliverables: ' + ' '.join(result.get('deliverables', [])))
    for c in result.get('checks', []):
        if not c['passed']:
            print('  failed %s %s: %s' % (c['id'], c['name'], c['detail']))
    return 0 if result['status'] == 'complete' else 2


def _load_ledger(path):
    obj = json.loads(Path(path).read_text('utf-8-sig'))
    if not isinstance(obj, dict) or not isinstance(obj.get('entries', []), list):
        raise ValueError('not a ledger object')
    return obj


def cmd_verify(args):
    lp = Path(args.ledger)
    try:
        ledger = _load_ledger(lp)
    except Exception as exc:
        print('verify: cannot read ledger (%s)' % type(exc).__name__)
        return 2
    rep = pp_core.verify_ledger(ledger, source_dir=args.source_dir, ledger_dir=lp.resolve().parent)
    if args.out:
        write_text(Path(args.out), dumps(rep))
    print('verified=%s entries=%d ok=%d failed=%d hash_ok=%d raw_ok=%d value_ok=%d' % (
        rep['verified'], rep['entries'], rep['ok'], rep['failed'],
        rep['hash_ok'], rep['raw_ok'], rep['value_ok']))
    for r in rep['results']:
        if r['status'] != 'ok':
            print('  %s: %s (%s) %s' % (r['id'], r['status'], r['file'], r['detail']))
    return 0 if rep['verified'] else 2


def cmd_lookup(args):
    lp = Path(args.ledger)
    try:
        ledger = _load_ledger(lp)
    except Exception as exc:
        print('lookup: cannot read ledger (%s)' % type(exc).__name__)
        return 2
    card = pp_core.lookup_entry(ledger, args.id, source_dir=args.source_dir, ledger_dir=lp.resolve().parent)
    if args.json:
        print(dumps(card).rstrip('\n'))
    else:
        print(pp_core.format_lookup_card(card))
    return 0 if card.get('found') else 2


def cmd_checktext(args):
    lp = Path(args.ledger)
    try:
        ledger = _load_ledger(lp)
        text = Path(args.draft).read_text('utf-8-sig')
    except Exception as exc:
        print('checktext: cannot read input (%s)' % type(exc).__name__)
        return 2
    report = pp_core.check_draft(text, ledger.get('entries', []), args.allow)
    report['draft_file'] = Path(args.draft).name
    report['line_count'] = len(text.replace('\r\n', '\n').replace('\r', '\n').split('\n'))
    if args.out:
        write_text(Path(args.out), dumps(report))
    print('draft_passed=%s citations=%d ok=%d problems=%d untraced=%d' % (
        report['passed'], report['citations_total'], report['ok'],
        report['problems'], report['untraced_total']))
    for c in report['citations']:
        if c['status'] != 'ok':
            print('  line %d %s %s: %s' % (c['line'], c['id'], c['status'], c['detail']))
    for u in report['untraced']:
        print('  line %d untraced: %s' % (u['line'], u['token']))
    return 0 if report['passed'] else 2


def cmd_demo(args):
    out = Path(args.out)
    inp, res = out / 'input', out / 'output'
    assets = SKILL_DIR / 'assets'
    needed = ['sample_case.json', 'draft.md', 'tables/capacity.csv',
              'tables/retention.md', 'tables/samples.json']
    for rel in needed:
        if not (assets / rel).is_file():
            print('demo: missing sample asset %s' % rel)
            return 2
    for rel in needed:
        dst = inp / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((assets / rel).read_bytes())
    (inp / 'case.json').write_bytes((assets / 'sample_case.json').read_bytes())
    result = run_case(inp / 'case.json', res)
    v = pp_core.verify_ledger(json.loads((res / 'ledger.json').read_text('utf8')), source_dir=inp)
    d = result.get('draft_check')
    print('demo status=%s entries=%d checks=%d/%d verified=%s draft_passed=%s' % (
        result['status'], result['summary']['entries'], result['summary']['checks_passed'],
        result['summary']['checks_total'], v['verified'], bool(d and d['passed'])))
    print('inputs: input/case.json input/draft.md input/tables/*')
    print('outputs: output/ledger.json output/compare.csv output/compare.md output/provenance.md output/draft_check.json output/result.json')
    return 0 if result['status'] == 'complete' and v['verified'] else 2


def build_parser():
    p = argparse.ArgumentParser(prog='plugin_personal', description='plugin-personal: source-table value ledger with provenance, verification and draft citation checks')
    sub = p.add_subparsers(dest='cmd')
    rp = sub.add_parser('run', help='extract selected cells into a traceable ledger and reports')
    rp.add_argument('--case', required=True)
    rp.add_argument('--out', required=True)
    rp.add_argument('--draft', help='override the draft path from the case')
    lp = sub.add_parser('lookup', help='show the back-to-source card for one ledger entry')
    lp.add_argument('--ledger', required=True)
    lp.add_argument('--id', required=True)
    lp.add_argument('--source-dir')
    lp.add_argument('--json', action='store_true')
    vp = sub.add_parser('verify', help='independently re-read sources and verify every ledger entry')
    vp.add_argument('--ledger', required=True)
    vp.add_argument('--source-dir')
    vp.add_argument('--out')
    cp = sub.add_parser('checktext', help='check [@ID] citations in a draft against a ledger')
    cp.add_argument('--ledger', required=True)
    cp.add_argument('--draft', required=True)
    cp.add_argument('--out')
    cp.add_argument('--allow', action='append', default=[], help='number or number+unit token to ignore as untraced')
    dp = sub.add_parser('demo', help='copy the bundled sample inputs to DIR/input and run them into DIR/output')
    dp.add_argument('--out', required=True)
    sub.add_parser('version', help='print plugin version')
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv and Path('/input/case.json').is_file():
        argv = ['run', '--case', '/input/case.json', '--out', '/app/output']
    p = build_parser()
    args = p.parse_args(argv)
    if args.cmd == 'run':
        return cmd_run(args)
    if args.cmd == 'verify':
        return cmd_verify(args)
    if args.cmd == 'lookup':
        return cmd_lookup(args)
    if args.cmd == 'checktext':
        return cmd_checktext(args)
    if args.cmd == 'demo':
        return cmd_demo(args)
    if args.cmd == 'version':
        print('plugin-personal %s' % VERSION)
        return 0
    p.print_help()
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - last-resort honesty guard
        print('plugin_personal fatal: %s' % type(exc).__name__)
        sys.exit(2)
