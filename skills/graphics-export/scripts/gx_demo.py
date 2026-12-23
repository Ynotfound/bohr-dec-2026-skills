#!/usr/bin/env python3
# Reproducible demo / comparison harness for graphics-export (synthetic
# samples only; they do not represent official scoring).
#
# Usage (from the package root):
#   python -X utf8 scripts/gx_demo.py baseline <figure.py> <requirement.json> <out_dir>
#   python -X utf8 scripts/gx_demo.py table <out_dir> [tool]
#
# baseline: naive fig.savefig(name, dpi=req dpi) with matplotlib defaults
# (Type 3 fonts, alpha kept, no size calibration), measured with the same
# preflight code; contrast only.
# table: run export_artwork.py and the baseline on every demo pair and print
# a markdown comparison table.
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / 'assets'
TOOL = ROOT / 'export_artwork.py'
PAIRS = [
    ('demo_mixed.py', 'pdf_embed.json'),
    ('demo_mixed.py', 'pdf_outline.json'),
    ('demo_mixed.py', 'eps_embed.json'),
    ('demo_mixed.py', 'eps_outline.json'),
    ('demo_mixed.py', 'tiff_lzw_rgb.json'),
    ('demo_mixed.py', 'tiff_cmyk.json'),
    ('demo_mixed.py', 'tiff_gray_lzw.json'),
    ('demo_vector.py', 'pdf_embed.json'),
]


def _measure(path):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import export_artwork as ea
    suf = Path(path).suffix.lower()
    if suf in ('.tif', '.tiff'):
        return ea.measure_tiff(path)
    if suf == '.pdf':
        return ea.measure_pdf(path)
    return ea.measure_eps(path)


def baseline(fig_path, req_path, out_dir):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import export_artwork as ea   # sets MPLCONFIGDIR; apply_rc() is NOT called
    import matplotlib
    matplotlib.use('Agg', force=True)
    req = json.loads(Path(req_path).read_text(encoding='utf-8-sig'))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('gx_naive_fig', str(Path(fig_path).resolve()))
    mod = importlib.util.module_from_spec(spec)
    sys.modules['gx_naive_fig'] = mod
    spec.loader.exec_module(mod)
    fig = mod.make_figure()
    target = out / req['file_name']
    fig.savefig(str(target), dpi=int(round(float(req.get('dpi') or 300))))
    measured = _measure(target)
    pre = ea.build_preflight(req, req['file_name'], target.stat().st_size, measured)
    (out / 'naive_preflight.json').write_text(json.dumps(pre, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return pre


def _fmt(v):
    if isinstance(v, float):
        s = ('%.4f' % v).rstrip('0').rstrip('.')
        return s or '0'
    return str(v)


def _run(cmd):
    cp = subprocess.run(cmd, capture_output=True, encoding='utf8', errors='replace')
    if cp.returncode != 0:
        raise RuntimeError('command failed (%d): %s' % (cp.returncode, (cp.stderr or '')[-400:]))
    return cp


def table(out_dir, tool=TOOL):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    me = str(Path(__file__).resolve())
    rows = ['| figure / requirement | naive failed checks | skill all_pass | width_mm | height_mm | dpi | min_line_width_pt | fonts / color | transparency | file_size_mb |',
            '|---|---|---|---|---|---|---|---|---|---|']
    for fig_name, req_name in PAIRS:
        case = req_name[:-5]
        fig = ASSETS / 'figures' / fig_name
        req = ASSETS / 'requirements' / req_name
        sout = out / ('skill_' + case)
        bout = out / ('naive_' + case)
        _run([sys.executable, '-B', '-X', 'utf8', str(tool), str(req), str(fig), str(sout)])
        _run([sys.executable, '-B', '-X', 'utf8', me, 'baseline', str(fig), str(req), str(bout)])
        spre = json.loads((sout / 'preflight.json').read_text('utf8'))
        npre = json.loads((bout / 'naive_preflight.json').read_text('utf8'))
        nfail = [k for k, c in npre['checks'].items() if not c['pass']]
        s = spre['checks']
        rows.append('| %s / %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            fig_name[:-3], case, ', '.join(nfail) if nfail else 'none', spre['all_pass'],
            _fmt(s['width_mm']['measured']), _fmt(s['height_mm']['measured']),
            _fmt(s['dpi']['measured']) if 'dpi' in s else 'n/a',
            _fmt(s['min_line_width_pt']['measured']) if 'min_line_width_pt' in s else 'n/a',
            s['fonts']['measured'] if 'fonts' in s else s['color_mode']['measured'],
            s['transparency']['measured'] if 'transparency' in s else 'allowed',
            _fmt(s['file_size_mb']['measured'])))
    print('\n'.join(rows))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 4 and argv[0] == 'baseline':
        pre = baseline(argv[1], argv[2], argv[3])
        print(json.dumps(pre, ensure_ascii=False, separators=(',', ':')))
        return 0
    if len(argv) in (2, 3) and argv[0] == 'table':
        table(argv[1], argv[2] if len(argv) == 3 else TOOL)
        return 0
    sys.stderr.write('usage: gx_demo.py baseline <figure.py> <requirement.json> <out_dir> | table <out_dir> [tool]\n')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
