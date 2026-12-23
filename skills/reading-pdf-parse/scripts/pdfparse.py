#!/usr/bin/env python3
'''reading-pdf-parse CLI: probe, extract, parse, verify, finalize, run, overview, attach, demo.'''
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rpp_io
import rpp_backends
import rpp_struct
import rpp_verify
import rpp_compose

ASSET_CONFIG = os.path.join(os.path.dirname(HERE), 'assets', 'config.json')
INPUT_DIR = '/input'


def _cfg(args):
    path = getattr(args, 'config', None)
    if path is None and os.path.isfile(ASSET_CONFIG):
        path = ASSET_CONFIG
    return rpp_io.load_config(path)


def _print_json(obj):
    sys.stdout.write(rpp_io.dumps_stable(obj))


def _resolve_case_path(path):
    if path and os.path.isdir(path):
        for name in ('case.json', 'input.json', 'task.json'):
            cand = os.path.join(path, name)
            if os.path.isfile(cand):
                return cand
    return path


def _summary(parsed):
    d = parsed.get('diagnostics') or {}
    m = parsed.get('metadata') or {}
    return {'status': parsed.get('status'), 'backend': d.get('backend'), 'pages': d.get('pages'),
            'title': m.get('title'), 'sections': d.get('sections'), 'tables': d.get('tables'),
            'figures': d.get('figures'), 'equations': d.get('equations'), 'references': d.get('references'),
            'blocks': d.get('blocks'), 'uncertainties': len(parsed.get('uncertainties') or [])}


def _write_parse_outputs(parsed, out_dir, md_name='reading.md'):
    pj = os.path.join(out_dir, 'parsed.json')
    md = os.path.join(out_dir, md_name)
    rpp_io.write_json(pj, parsed)
    rpp_io.write_text(md, rpp_struct.render_markdown(parsed))
    return pj, md


def cmd_backends(args):
    _print_json({'available': rpp_backends.available_backends(), 'ocr_engine': rpp_backends.ocr_engine()})
    return 0


def cmd_probe(args):
    res = rpp_backends.probe(args.pdf, backend=args.backend, ocr=args.ocr, max_pages=args.max_pages)
    if args.out:
        rpp_io.write_json(args.out, res)
    _print_json(res)
    return 0


def cmd_extract(args):
    doc = rpp_backends.extract_document(args.pdf, backend=args.backend, ocr=args.ocr, max_pages=args.max_pages)
    if args.out:
        rpp_io.write_json(args.out, doc)
    _print_json({'backend': doc.get('backend'), 'pages': len(doc.get('pages', [])),
                 'truncated': bool(doc.get('truncated')), 'total_pages': doc.get('total_pages'),
                 'chars': (doc.get('stats') or {}).get('text_chars'), 'warnings': doc.get('warnings', []),
                 'attempts': doc.get('backend_attempts', []), 'out': args.out})
    return 0


def cmd_parse(args):
    doc = rpp_backends.extract_document(args.pdf, backend=args.backend, ocr=args.ocr, max_pages=args.max_pages)
    parsed = rpp_struct.build_document(doc, _cfg(args))
    out_dir = args.out_dir or '.'
    pj, md = _write_parse_outputs(parsed, out_dir)
    s = _summary(parsed)
    s['parsed_json'] = pj
    s['reading_md'] = md
    _print_json(s)
    return 0


def cmd_verify(args):
    data = rpp_io.read_json(args.target)
    if isinstance(data, dict) and ('parsed_document' in data or data.get('schema') == rpp_io.SCHEMA_RESULT):
        rep = rpp_verify.verify_result(data, case=None)
        pd = data.get('parsed_document')
        if isinstance(pd, dict):
            rep2 = rpp_verify.verify_parsed(pd)
            rep['checks'] = rep['checks'] + rep2['checks']
            rep['summary'] = {'total': len(rep['checks']),
                              'passed': sum(1 for c in rep['checks'] if c['passed']),
                              'failed': sum(1 for c in rep['checks'] if not c['passed'])}
            rep['ok'] = rep['summary']['failed'] == 0
    else:
        rep = rpp_verify.verify_parsed(data)
    if args.out:
        rpp_io.write_json(args.out, rep)
    _print_json({'ok': rep['ok'], 'summary': rep['summary'],
                 'failed_checks': [c for c in rep['checks'] if not c['passed']]})
    return 0 if rep['ok'] else 1


def cmd_finalize(args):
    parsed = rpp_io.read_json(args.parsed)
    case_path = _resolve_case_path(args.case) if args.case else None
    case = rpp_io.read_json(case_path) if case_path else None
    extra = [x.strip() for x in (args.require or '').split(',') if x.strip()]
    result = rpp_compose.finalize(parsed, case=case, case_id=args.case_id, extra_contract_keys=extra)
    if args.out:
        rpp_io.write_json(args.out, result)
    _print_json({'status': result.get('status'), 'case_id': result.get('case_id'),
                 'verification': result.get('verification', {}).get('summary'),
                 'result_verification': result.get('result_verification', {}).get('summary'),
                 'contract_gaps': result.get('contract_gaps', []), 'out': args.out})
    return 0


def cmd_run(args):
    out_dir = args.out_dir or '.'
    os.makedirs(out_dir, exist_ok=True)
    case = None
    notes = []
    pdf = args.pdf
    case_path = _resolve_case_path(args.case) if args.case else None
    if not case_path and not pdf and os.path.isfile(os.path.join(INPUT_DIR, 'case.json')):
        case_path = os.path.join(INPUT_DIR, 'case.json')
        notes.append('case file discovered at the default input location')
    if case_path:
        try:
            case = rpp_io.read_json(case_path)
            if not isinstance(case, dict):
                notes.append('case file is not a JSON object; treated as empty case metadata')
                case = {}
        except Exception as e:
            notes.append('case file unreadable: %s' % str(e)[:160])
            case = {}
        if not pdf:
            extra = [os.path.dirname(os.path.abspath(case_path))]
            if os.path.isdir(INPUT_DIR):
                extra.append(INPUT_DIR)
            found, dnotes = rpp_compose.discover_pdf(case, case_path=case_path, extra_dirs=extra)
            notes.extend(dnotes)
            pdf = found
    elif not pdf and os.path.isdir(INPUT_DIR):
        found, dnotes = rpp_compose.discover_pdf({}, case_path=os.path.join(INPUT_DIR, 'case.json'), extra_dirs=[INPUT_DIR])
        notes.extend(dnotes)
        pdf = found
    parsed = None
    err = None
    try:
        if not pdf:
            raise rpp_io.RppError('no PDF path provided and none discoverable from case.json or the case directory')
        doc = rpp_backends.extract_document(pdf, backend=args.backend, ocr=args.ocr, max_pages=args.max_pages)
        parsed = rpp_struct.build_document(doc, _cfg(args))
    except Exception as e:
        err = '%s: %s' % (type(e).__name__, str(e)[:400])
        parsed = {'schema': rpp_io.SCHEMA_PARSE, 'tool': rpp_io.TOOL,
                  'file': os.path.basename(pdf) if pdf else None, 'sha256': None, 'bytes': None,
                  'status': 'failed', 'metadata': {}, 'sections': [], 'tables': [], 'figures': [],
                  'equations': [], 'captions': [], 'references': [], 'blocks': [], 'full_text': '',
                  'headers_footers': [], 'footnotes': [],
                  'uncertainties': [{'kind': 'extract_failed', 'page': None, 'detail': err}],
                  'diagnostics': {'backend': None, 'backend_attempts': [], 'pages': 0, 'blocks': 0,
                                  'sections': 0, 'tables': 0, 'figures': 0, 'captions': 0, 'equations': 0,
                                  'references': 0, 'headers_footers': 0, 'footnotes': 0,
                                  'extracted_chars': 0, 'block_chars': 0, 'excluded_table_chars': 0,
                                  'garbled_chars': 0, 'page_sizes': [], 'truncated': False},
                  'reading_order_basis': [], 'warnings': []}
    result = rpp_compose.finalize(parsed, case=case, case_id=args.case_id,
                                  extra_contract_keys=[x.strip() for x in (args.require or '').split(',') if x.strip()],
                                  notes=notes)
    if err:
        result['error'] = err
    rp = os.path.join(out_dir, 'result.json')
    rpp_io.write_json(rp, result)
    pj, md = _write_parse_outputs(parsed, out_dir, 'reading.md')
    s = _summary(parsed)
    s['state_reason'] = result.get('state_reason')
    s['result_json'] = rp
    s['parsed_json'] = pj
    s['reading_md'] = md
    s['verification'] = result.get('verification', {}).get('summary')
    s['result_verification'] = result.get('result_verification', {}).get('summary')
    s['contract_gaps'] = result.get('contract_gaps', [])
    if err:
        s['error'] = err
    _print_json(s)
    return 0


def cmd_attach(args):
    result = rpp_io.read_json(args.result)
    patch = rpp_io.read_json(args.patch)
    case_path = _resolve_case_path(args.case) if args.case else None
    case = rpp_io.read_json(case_path) if case_path else None
    extra = [x.strip() for x in (args.require or '').split(',') if x.strip()]
    rpp_compose.attach(result, patch, case=case, require=extra, force=bool(args.force))
    out = args.out or args.result
    rpp_io.write_json(out, result)
    _print_json({'status': result.get('status'), 'case_id': result.get('case_id'),
                 'updated_keys': sorted(patch.keys()),
                 'contract_gaps': result.get('contract_gaps', []),
                 'result_verification': (result.get('result_verification') or {}).get('summary'),
                 'out': out})
    return 0


def cmd_overview(args):
    data = rpp_io.read_json(args.target)
    ov = rpp_compose.overview(data)
    if args.out:
        rpp_io.write_json(args.out, ov)
    _print_json(ov)
    return 0


def cmd_demo(args):
    import rpp_synth
    return rpp_synth.run_demo(args.out_dir or '.', verbose=not args.quiet)


def build_parser():
    ap = argparse.ArgumentParser(prog='pdfparse.py', description='Structured research-PDF parsing and verification.')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('backends', help='list available extraction backends')
    p.set_defaults(func=cmd_backends)
    p = sub.add_parser('probe', help='inspect a PDF and report page/text-layer facts')
    p.add_argument('pdf')
    p.add_argument('--backend', default='auto', choices=['auto', 'fitz', 'pdfplumber', 'poppler', 'native'])
    p.add_argument('--ocr', default='auto', choices=['auto', 'off'])
    p.add_argument('--max-pages', type=int, default=None, help='only extract the first N pages')
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_probe)
    p = sub.add_parser('extract', help='extract normalized lines/bboxes to JSON')
    p.add_argument('pdf')
    p.add_argument('--backend', default='auto', choices=['auto', 'fitz', 'pdfplumber', 'poppler', 'native'])
    p.add_argument('--ocr', default='auto', choices=['auto', 'off'])
    p.add_argument('--max-pages', type=int, default=None)
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser('parse', help='extract and structure a PDF; writes parsed.json and reading.md')
    p.add_argument('pdf')
    p.add_argument('--backend', default='auto', choices=['auto', 'fitz', 'pdfplumber', 'poppler', 'native'])
    p.add_argument('--ocr', default='auto', choices=['auto', 'off'])
    p.add_argument('--max-pages', type=int, default=None)
    p.add_argument('--config', default=None)
    p.add_argument('--out-dir', default='.')
    p.set_defaults(func=cmd_parse)
    p = sub.add_parser('verify', help='run structural self-checks on parsed.json or result.json')
    p.add_argument('target')
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('finalize', help='compose result.json from parsed.json and optional case.json')
    p.add_argument('parsed')
    p.add_argument('--case', default=None)
    p.add_argument('--case-id', default=None)
    p.add_argument('--require', default=None, help='extra comma-separated contract field names')
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_finalize)
    p = sub.add_parser('run', help='end-to-end: extract, structure, verify, finalize into result.json')
    p.add_argument('--pdf', default=None)
    p.add_argument('--case', default=None)
    p.add_argument('--case-id', default=None)
    p.add_argument('--out-dir', default='.')
    p.add_argument('--backend', default='auto', choices=['auto', 'fitz', 'pdfplumber', 'poppler', 'native'])
    p.add_argument('--ocr', default='auto', choices=['auto', 'off'])
    p.add_argument('--max-pages', type=int, default=None)
    p.add_argument('--config', default=None)
    p.add_argument('--require', default=None)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('attach', help='merge a JSON patch of extra contract fields into result.json')
    p.add_argument('result')
    p.add_argument('--patch', required=True)
    p.add_argument('--case', default=None)
    p.add_argument('--require', default=None)
    p.add_argument('--out', default=None)
    p.add_argument('--force', action='store_true')
    p.set_defaults(func=cmd_attach)
    p = sub.add_parser('overview', help='compact summary of result.json or parsed.json')
    p.add_argument('target')
    p.add_argument('--out', default=None)
    p.set_defaults(func=cmd_overview)
    p = sub.add_parser('demo', help='generate synthetic PDFs, compare with a naive baseline, write report')
    p.add_argument('--out-dir', default=None)
    p.add_argument('--quiet', action='store_true')
    p.set_defaults(func=cmd_demo)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 2
    try:
        return int(args.func(args) or 0)
    except rpp_io.RppError as e:
        _print_json({'ok': False, 'error': str(e)})
        return 2
    except FileNotFoundError as e:
        _print_json({'ok': False, 'error': 'file not found: %s' % str(e)[:200]})
        return 2


if __name__ == '__main__':
    sys.exit(main())
