#!/usr/bin/env python3
# Audit helpers for graphics-export: inspect a written artwork, re-verify a
# preflight.json against the real file, and assemble a platform-style
# result.json from a case.json + preflight.json.
#
# Usage (from the package root):
#   python -X utf8 scripts/gx_audit.py inspect <artwork>
#   python -X utf8 scripts/gx_audit.py verify <preflight.json> <artwork>
#   python -X utf8 scripts/gx_audit.py assemble <case.json> <preflight.json> <out_dir>
#
# Deterministic; stdlib plus the measurement functions of export_artwork.py.
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import export_artwork as ea


def measure_any(path):
    p = Path(path)
    suf = p.suffix.lower()
    if suf in ('.tif', '.tiff'):
        return ea.measure_tiff(p)
    if suf == '.pdf':
        return ea.measure_pdf(p)
    if suf in ('.eps', '.ps'):
        return ea.measure_eps(p)
    raise SystemExit('gx_audit: unsupported extension: ' + suf)


def req_from_preflight(pre):
    # Rebuild the requirement numbers that build_preflight() needs from the
    # required/ strings recorded in the preflight itself.
    checks = pre['checks']
    fmt = str(checks['format']['required']).upper()
    req = {
        'file_name': pre.get('file'),
        'format': fmt,
        'width_mm': float(checks['width_mm']['required']),
        'max_height_mm': float(str(checks['height_mm']['required']).split()[-1]),
        'dpi': checks['dpi']['required'] if 'dpi' in checks else 300,
        'max_file_size_mb': float(str(checks['file_size_mb']['required']).split()[-1]),
        'transparency_allowed': 'transparency' not in checks,
    }
    if fmt == 'TIFF':
        req['color_mode'] = checks['color_mode']['required']
        req['compression'] = 'LZW' if 'compression' in checks else None
    else:
        req['fonts'] = checks['fonts']['required']
        req['min_line_width_pt'] = float(str(checks['min_line_width_pt']['required']).split()[-1])
    return req


TOL = {'width_mm': 0.02, 'height_mm': 0.02, 'dpi': 0.05,
       'min_line_width_pt': 0.003, 'file_size_mb': 0.0002}


def _close(a, b, tol):
    try:
        return abs(float(a) - float(b)) <= tol
    except Exception:
        return a == b


def verify(pre_path, file_path):
    pre = json.loads(Path(pre_path).read_text(encoding='utf-8-sig'))
    p = Path(file_path)
    try:
        measured = measure_any(p)
        req = req_from_preflight(pre)
        fresh = ea.build_preflight(req, pre.get('file') or p.name, p.stat().st_size, measured)
    except Exception as exc:
        return {'ok': False, 'file': pre.get('file'), 'problems': ['cannot re-measure: %s: %s' % (type(exc).__name__, exc)]}
    problems = []
    checks = pre.get('checks') or {}
    for key in fresh['checks']:
        if key not in checks:
            problems.append('missing check: ' + key)
    for key, got in checks.items():
        want = fresh['checks'].get(key)
        if want is None:
            problems.append('unexpected check: ' + key)
            continue
        if bool(got.get('pass')) != bool(want['pass']):
            problems.append('%s: pass %r != re-measured %r' % (key, got.get('pass'), want['pass']))
        g, w = got.get('measured'), want['measured']
        tol = TOL.get(key)
        if tol is None:
            if g != w:
                problems.append('%s: measured %r != re-measured %r' % (key, g, w))
        elif not _close(g, w, tol):
            problems.append('%s: measured %r != re-measured %r' % (key, g, w))
    if bool(pre.get('all_pass')) != all(bool(c.get('pass')) for c in checks.values()):
        problems.append('all_pass inconsistent with its own checks')
    elif bool(pre.get('all_pass')) != bool(fresh['all_pass']):
        problems.append('all_pass %r != re-measured %r' % (pre.get('all_pass'), fresh['all_pass']))
    return {'ok': not problems, 'file': pre.get('file'), 'problems': problems, 'remeasured': fresh}


def assemble(case_path, pre_path, out_dir):
    # result.json = every case.json contract field (kept verbatim) + case_id +
    # status + uncertainty + the measured preflight summary.
    case = json.loads(Path(case_path).read_text(encoding='utf-8-sig'))
    pre = json.loads(Path(pre_path).read_text(encoding='utf-8-sig'))
    checks = pre.get('checks') or {}
    fmt = str((checks.get('format') or {}).get('required') or '').upper()
    res = dict(case)
    res['case_id'] = case.get('case_id') or Path(str(pre.get('file') or 'case')).stem
    res['status'] = 'pass' if pre.get('all_pass') else 'fail'
    notes = ['preflight values are direct measurements of the written file (see references/measurement.md)']
    if fmt == 'PDF':
        notes.append('fonts, line widths, embedded-bitmap dpi and transparency come from PyMuPDF parsing of the PDF')
    elif fmt == 'EPS':
        notes.append('EPS content is parsed from the PostScript text; no external PostScript interpreter was run')
    else:
        notes.append('dpi, colour mode, compression and alpha come from the TIFF tags and pixel data')
    notes.append('no external software compatibility was verified')
    failed = sorted(k for k, c in checks.items() if not c.get('pass'))
    if failed:
        notes.append('failed checks: ' + ', '.join(failed))
    res['status_reason'] = ('all preflight checks passed' if pre.get('all_pass')
                            else 'failed checks: ' + ', '.join(failed))
    res['uncertainty'] = notes
    res['uncertainties'] = list(notes)
    res['outputs'] = {'file': pre.get('file'), 'preflight': 'preflight.json', 'result': 'result.json'}
    res['artifacts'] = dict(res['outputs'])
    res['all_pass'] = bool(pre.get('all_pass'))
    res['checks'] = checks
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return res


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 2 and argv[0] == 'inspect':
        print(json.dumps(measure_any(argv[1]), ensure_ascii=False, indent=2))
        return 0
    if len(argv) == 3 and argv[0] == 'verify':
        rep = verify(argv[1], argv[2])
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep['ok'] else 1
    if len(argv) == 4 and argv[0] == 'assemble':
        res = assemble(argv[1], argv[2], argv[3])
        print(json.dumps({'status': res['status'], 'case_id': res['case_id'], 'all_pass': res['all_pass']}, ensure_ascii=False))
        return 0
    sys.stderr.write('usage: gx_audit.py inspect <file> | verify <preflight.json> <file> | assemble <case.json> <preflight.json> <out_dir>\n')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
