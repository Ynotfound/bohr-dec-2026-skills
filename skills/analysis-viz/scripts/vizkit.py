#!/usr/bin/env python3
'''vizkit command line: profile a case, plan a figure, render SVG/HTML, verify, write result.json.

Subcommands (offline, standard library only, deterministic):
  inspect <case.json> [--input-dir DIR] [--task-file FILE] [--json]
  plan    <case.json> [--input-dir DIR] [--task-file FILE] [--out FILE]
  render  <plan.json> [--input-dir DIR] --outdir DIR
  verify  <plan.json> [--input-dir DIR] [--result FILE] [--case FILE] --outdir DIR
  run     <case.json> [--input-dir DIR] [--task-file FILE] --outdir DIR
  demo    [--outdir DIR]
'''
import argparse
import hashlib
import json
import os
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import vk_io
import vk_style as S
import vk_chart
import vk_check
import vk_plan

GENERATOR = 'vizkit 1.0'


def _read_json(path):
    with open(path, 'r', encoding='utf-8-sig') as f:
        return json.load(f)


def _write_text(path, text):
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def _write_json(path, obj):
    _write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def _sha256(data):
    if isinstance(data, str):
        data = data.encode('utf-8')
    return hashlib.sha256(data).hexdigest()


def _file_digest(path):
    try:
        with open(path, 'rb') as f:
            data = f.read()
        return hashlib.sha256(data).hexdigest(), len(data)
    except OSError:
        return None, None


def _case_id_from(case, case_path):
    for k in ('case_id', 'id', 'task_id', 'name'):
        v = case.get(k) if isinstance(case, dict) else None
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v)
    return os.path.splitext(os.path.basename(case_path))[0]


def _read_task_text(case_path, task_file=None):
    cands = []
    if task_file:
        cands.append(task_file)
    d = os.path.dirname(os.path.abspath(case_path)) if case_path else ''
    if d:
        cands.append(os.path.join(d, 'task.md'))
    cands.append('/input/task.md')
    for p in cands:
        if p and os.path.isfile(p):
            try:
                with open(p, 'r', encoding='utf-8', errors='replace') as f:
                    return f.read(), p
            except OSError:
                pass
    return '', None


def default_outdir():
    env = os.environ.get('VIZKIT_OUT')
    if env:
        return env
    if os.path.isdir('/app'):
        return '/app/output'
    return 'out'


def discover_tables(case, input_dir, exclude=None):
    '''Load every table referenced by case.json or found under input_dir.

    Source paths are stored relative to input_dir so plans and results do not
    depend on the machine-specific location of the input directory.
    '''
    base = os.path.abspath(input_dir or '.')
    items = vk_io.find_case_sources(case, input_dir)
    tables, errors = [], []
    ex = {os.path.abspath(p) for p in (exclude or []) if p}
    for it in items:
        apath = it['path']
        if apath in ex:
            continue
        try:
            rel = os.path.relpath(apath, base).replace(os.sep, '/')
        except ValueError:
            rel = os.path.basename(apath)
        if rel.startswith('../') or os.path.isabs(rel):
            rel = os.path.basename(apath)
        disp = rel
        if it.get('tables') is not None:
            tnames = [t.get('table') if isinstance(t, dict) else t for t in (it.get('tables') or [])]
            if not tnames:
                errors.append('%s: sqlite database has no user tables' % disp)
            for tname in tnames:
                spec = {'path': rel, 'table': tname}
                try:
                    header, rows, note = vk_io.load_source(spec, base)
                except Exception as e:
                    errors.append('%s#%s: %s' % (disp, tname, str(e)[:120]))
                    continue
                if not rows:
                    errors.append('%s#%s: table is empty' % (disp, tname))
                    continue
                tables.append(OrderedDict([('source', spec), ('display', '%s#%s' % (disp, tname)), ('header', header), ('rows', rows), ('note', note), ('profile', vk_io.profile_table(header, rows))]))
        else:
            spec = {'path': rel}
            try:
                header, rows, note = vk_io.load_source(spec, base)
            except Exception as e:
                errors.append('%s: %s' % (disp, str(e)[:120]))
                continue
            if not rows:
                errors.append('%s: no data rows' % disp)
                continue
            tables.append(OrderedDict([('source', spec), ('display', disp), ('header', header), ('rows', rows), ('note', note), ('profile', vk_io.profile_table(header, rows))]))
    return tables, errors


def _num(v):
    if v is None:
        return None
    return round(v, 6) if isinstance(v, float) else v


def _snum(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, float):
        if v != v or v in (float('inf'), float('-inf')):
            return None
        return float('%.6g' % v)
    if isinstance(v, (list, tuple)):
        return [_snum(x) for x in v]
    if isinstance(v, dict):
        return OrderedDict((k, _snum(x)) for k, x in v.items())
    return v


def _sig_block(block):
    '''Copy one panel significance block with numeric fields rounded for result.json.'''
    out = OrderedDict()
    for k in ('performed', 'method', 'method_label', 'structure', 'alpha', 'correction', 'correction_key', 'n_pairs', 'groups', 'untested', 'n_by_group', 'means'):
        if k in block:
            out[k] = _snum(block[k])
    pairs = []
    for q in block.get('pairs') or []:
        pr = OrderedDict()
        for k in ('a', 'b', 'diff', 'se', 't', 'df', 'p_raw', 'ci95', 'cohen_d', 'n_a', 'n_b', 'p_adj', 'stars', 'significant'):
            pr[k] = _snum(q.get(k))
        pairs.append(pr)
    out['pairs'] = pairs
    if block.get('omnibus'):
        out['omnibus'] = _snum(block['omnibus'])
    if block.get('per_series'):
        out['per_series'] = _snum(block['per_series'])
    out['letters'] = block.get('letters') or {}
    if block.get('reason'):
        out['reason'] = block['reason']
    return out


def _collect_significance(items):
    '''items: list of (figure_id, meta). Merge performed significance blocks across figures.'''
    blocks = []
    for fid, meta in items:
        for p in meta.get('panels') or []:
            sig = p.get('significance')
            if sig and sig.get('performed'):
                sb = OrderedDict([('figure_id', fid), ('panel', p.get('panel')), ('chart', p.get('chart'))])
                sb.update(_sig_block(sig))
                blocks.append(sb)
    if not blocks:
        return None
    out = OrderedDict()
    out['performed'] = True
    out['method'] = 'two-sided Welch t-test on raw observations (pairwise), Holm step-down adjustment'
    out['alpha'] = blocks[0].get('alpha')
    out['omnibus'] = blocks[0].get('omnibus')
    out['panels'] = blocks
    out['summary'] = '; '.join('%s/%s: %d of %d pairwise comparisons significant at alpha = %s' % (b['figure_id'], b['panel'], sum(1 for q in b['pairs'] if q.get('significant')), len(b['pairs']), b.get('alpha')) for b in blocks)
    out['notes'] = ['Pairwise comparisons are two-sided Welch t-tests on raw observations with Holm adjustment across pairs; groups with n < 3 are not tested; independence and approximate normality are assumed; a non-significant result does not prove equality.']
    return out


def _figure_entry_from(fid, fig, rendered, attempts):
    meta = rendered['meta']
    summ = summarize_meta(meta)
    ups = []
    for p in meta.get('panels') or []:
        for c in p.get('palette') or []:
            if c not in ups:
                ups.append(c)
    entry = OrderedDict([
        ('figure_id', fid), ('chart', fig.get('chart')), ('title', fig.get('title')), ('caption', rendered['caption']),
        ('encoding', fig.get('encoding')), ('stats_options', fig.get('stats')), ('axes', fig.get('axes')),
        ('n', summ['n']), ('dropped_rows', summ['dropped_rows']),
        ('stats', summ['stats']), ('correlation', summ['correlation']),
        ('palette', {'name': 'Okabe-Ito', 'colors': ups}),
        ('plan', fig.get('plan') or {}), ('render_attempts', attempts),
    ])
    if summ.get('significance'):
        entry['significance'] = summ['significance']
    return entry, summ, ups


def summarize_meta(meta):
    '''Collect the data-bearing numbers of a rendered figure for result.json.'''
    out = OrderedDict([('charts', []), ('stats', OrderedDict()), ('correlation', []), ('n', 0), ('dropped_rows', 0), ('panels', [])])
    for p in meta.get('panels') or []:
        ch = p.get('chart')
        pid = p.get('panel')
        st = p.get('stats') or {}
        enc = p.get('encoding') or {}
        out['charts'].append(ch)
        out['dropped_rows'] += int(p.get('dropped_rows') or 0)
        pn = 0
        if ch in ('bar', 'grouped_bar'):
            bars = []
            for b in st.get('bars') or []:
                bars.append(OrderedDict([('group', b.get('category')), ('series', b.get('series')), ('value', _num(b.get('value'))), ('error', _num(b.get('err'))), ('n', b.get('n'))]))
            out['stats']['bars'] = bars
            out['stats']['aggregate'] = p.get('aggregate')
            out['stats']['error_bar'] = p.get('error_bar')
            pn = int(p.get('n_values') or 0)
        elif ch == 'scatter':
            fits = []
            for s in st.get('series') or []:
                if s.get('r') is None:
                    continue
                fits.append(OrderedDict([('series', s.get('series')), ('n', s.get('n')), ('r', _num(s.get('r'))), ('rho', _num(s.get('rho'))), ('slope', _num(s.get('slope'))), ('intercept', _num(s.get('intercept')))]))
                out['correlation'].append(OrderedDict([('panel', pid), ('type', 'pearson'), ('series', s.get('series')), ('r', _num(s.get('r'))), ('n', s.get('n'))]))
            out['stats']['fits'] = fits
            pn = int(p.get('n_points') or 0)
        elif ch == 'line':
            ser = []
            for s in st.get('series') or []:
                ser.append(OrderedDict([('series', s.get('series')), ('n', s.get('n')), ('x_min', _num(s.get('x_min'))), ('x_max', _num(s.get('x_max'))), ('y_min', _num(s.get('y_min'))), ('y_max', _num(s.get('y_max')))]))
            out['stats']['series'] = ser
            pn = int(p.get('n_points') or 0)
        elif ch == 'box':
            boxes = []
            for b in st.get('boxes') or []:
                boxes.append(OrderedDict([('group', b.get('category')), ('n', b.get('n')), ('q1', _num(b.get('q1'))), ('median', _num(b.get('median'))), ('q3', _num(b.get('q3'))), ('iqr', _num(b.get('iqr'))), ('whisker_lo', _num(b.get('ws_lo'))), ('whisker_hi', _num(b.get('ws_hi'))), ('outliers', [_num(v) for v in (b.get('outliers') or [])])]))
            out['stats']['boxes'] = boxes
            pn = int(p.get('n_values') or 0)
        elif ch == 'histogram':
            b = p.get('bins') or {}
            out['stats']['distribution'] = OrderedDict([
                ('n', st.get('n')), ('mean', _num(st.get('mean'))), ('sd', _num(st.get('sd'))), ('min', _num(st.get('min'))),
                ('q1', _num(st.get('q1'))), ('median', _num(st.get('median'))), ('q3', _num(st.get('q3'))), ('max', _num(st.get('max'))),
                ('bins', b.get('k')), ('bin_width', _num(b.get('width'))), ('bin_rule', b.get('rule')),
            ])
            pn = int(p.get('n_values') or 0)
        elif ch == 'heatmap_corr':
            fields = st.get('fields') or []
            mat = st.get('matrix') or []
            nmat = st.get('n_pairs') or []
            out['stats']['matrix'] = OrderedDict([
                ('fields', fields),
                ('r', [[_num(v) for v in row] for row in mat]),
                ('pair_n_min', st.get('pair_n_min')), ('pair_n_max', st.get('pair_n_max')),
            ])
            for i in range(len(fields)):
                for j in range(i + 1, len(fields)):
                    r = mat[i][j] if i < len(mat) and j < len(mat[i]) else None
                    if r is not None:
                        out['correlation'].append(OrderedDict([('panel', pid), ('type', 'pearson'), ('x', fields[i]), ('y', fields[j]), ('r', _num(r)), ('n', nmat[i][j] if i < len(nmat) and j < len(nmat[i]) else None)]))
            pn = int(st.get('pair_n_max') or 0)
        out['n'] += pn
        out['panels'].append(OrderedDict([('panel', pid), ('chart', ch), ('encoding', enc), ('n', pn), ('dropped_rows', int(p.get('dropped_rows') or 0)), ('unit_x', p.get('unit_x')), ('unit_y', p.get('unit_y')), ('notes', p.get('notes') or [])]))
        sig = p.get('significance')
        if sig and sig.get('performed'):
            sb = OrderedDict([('panel', pid), ('chart', ch)])
            sb.update(_sig_block(sig))
            out.setdefault('significance', []).append(sb)
    return out


def contract_context(res):
    f0 = (res.get('figures') or [{}])[0]
    pl = f0.get('plan') or {}
    ctx = OrderedDict()
    ctx['case_id'] = res.get('case_id')
    ctx['status'] = res.get('status')
    ctx['figure_id'] = f0.get('figure_id')
    ctx['chart'] = f0.get('chart')
    ctx['title'] = f0.get('title')
    ctx['caption'] = f0.get('caption')
    ctx['rule'] = pl.get('rule')
    ctx['rationale'] = pl.get('rationale')
    ctx['alternatives'] = pl.get('alternatives')
    ctx['avoid'] = pl.get('avoid')
    ctx['stats'] = f0.get('stats')
    ctx['correlation'] = f0.get('correlation')
    ctx['n'] = f0.get('n')
    ctx['palette'] = res.get('palette')
    ctx['sources'] = res.get('sources')
    ctx['uncertainty'] = res.get('uncertainty')
    ctx['notes'] = res.get('notes')
    ctx['cleaning'] = res.get('cleaning')
    ctx['export'] = res.get('export')
    ctx['verification'] = res.get('verification')
    ctx['artifacts'] = res.get('artifacts')
    ctx['html'] = [a.get('path') for a in res.get('artifacts') or [] if str(a.get('path', '')).endswith('.html')]
    ctx['spec'] = OrderedDict([('figure_id', f0.get('figure_id')), ('chart', f0.get('chart')), ('title', f0.get('title')), ('encoding', f0.get('encoding')), ('stats_options', f0.get('stats_options')), ('axes', f0.get('axes'))])
    ctx['method'] = res.get('method')
    ctx['narrative'] = res.get('summary_text') or f0.get('caption')
    figs = res.get('figures') or []
    charts = []
    for f in figs:
        fid = str(f.get('figure_id') or '')
        files = [a.get('path') for a in res.get('artifacts') or [] if a.get('role') in ('figure', 'figure-preview') and str(a.get('path', '')).startswith(fid + '.')]
        charts.append(OrderedDict([
            ('figure_id', fid), ('chart', f.get('chart')), ('title', f.get('title')), ('caption', f.get('caption')),
            ('encoding', f.get('encoding')), ('n', f.get('n')), ('stats', f.get('stats')), ('files', files),
        ]))
    ctx['charts'] = charts
    ctx['figure_count'] = len(figs)
    ctx['code'] = OrderedDict([
        ('entry_point', '/skills/weekly-skill/scripts/vizkit.py'),
        ('reproduce_command', 'python3 /skills/weekly-skill/scripts/vizkit.py run --case /input/case.json --outdir /app/output'),
        ('modules', ['vizkit.py', 'vk_io.py', 'vk_plan.py', 'vk_stats.py', 'vk_chart.py', 'vk_check.py', 'vk_style.py']),
        ('plan_file', 'plan.json'),
        ('stdlib_only', True), ('offline', True), ('deterministic', True),
        ('notes', 'Every figure, statistic and verification check in this result.json is regenerated by the command above from the input files using the Python standard library only (no network, no external packages, byte-identical output across runs).'),
    ])
    sig = res.get('significance')
    if sig is not None:
        ctx['significance'] = sig
    ctx['interpretation'] = OrderedDict([
        ('summary', res.get('summary_text') or f0.get('caption')),
        ('captions', [f.get('caption') for f in figs]),
        ('findings', [f.get('caption') for f in figs]),
        ('limitations', res.get('uncertainty') or []),
        ('notes', res.get('notes') or []),
    ])
    return ctx


def inspect_case(case, case_path, input_dir, task_file=None):
    task_text, tpath = _read_task_text(case_path, task_file)
    tables, errors = discover_tables(case, input_dir, exclude=[case_path])
    fields, _ = vk_io.extract_output_contract(case)
    unit_hints = vk_io.extract_unit_hints(case)
    text = vk_io.collect_text(case, task_text)
    intents = vk_plan.detect_intents(text)
    out = OrderedDict()
    out['case'] = os.path.basename(case_path)
    out['task_file'] = os.path.basename(tpath) if tpath else None
    out['intents'] = intents
    out['contract_fields'] = [f['name'] if isinstance(f, dict) else str(f) for f in fields]
    out['unit_hints'] = unit_hints
    out['tables'] = []
    for t in tables[:8]:
        prof = t['profile']
        cols = []
        for c in prof['columns']:
            d = OrderedDict([('name', c['name']), ('kind', c['kind']), ('n_missing', c['n_missing']), ('n_unique', c['n_unique'])])
            if c.get('unit'):
                d['unit'] = c['unit']
            if c.get('id_like'):
                d['id_like'] = True
            if c.get('stats'):
                d['stats'] = c['stats']
            if c.get('n_outliers_iqr'):
                d['n_outliers_iqr'] = c['n_outliers_iqr']
            if c.get('n_unparseable'):
                d['n_unparseable'] = c['n_unparseable']
            if c['kind'] == 'categorical' and c.get('top_values'):
                d['top_values'] = c['top_values'][:6]
            if c['kind'] == 'datetime':
                d['min'] = c.get('min')
                d['max'] = c.get('max')
            cols.append(d)
        out['tables'].append(OrderedDict([('name', t['display']), ('n_rows', prof['n_rows']), ('n_columns', prof['n_columns']), ('duplicate_rows', prof.get('duplicate_rows', 0)), ('columns', cols)]))
    out['errors'] = errors
    if tables:
        plan = vk_plan.build_plan(tables, text=text, unit_hints=unit_hints)
        pl = plan.get('plan') or {}
        out['recommended'] = OrderedDict([
            ('chart', plan.get('chart')), ('rule', pl.get('rule')), ('score', pl.get('score')),
            ('table', pl.get('table')), ('encoding', plan.get('encoding')), ('stats', plan.get('stats')),
            ('rationale', pl.get('rationale')),
            ('alternatives', [OrderedDict([('chart', a.get('chart')), ('rule', a.get('rule')), ('score', a.get('score'))]) for a in pl.get('alternatives') or []]),
            ('avoid', pl.get('avoid')),
        ])
    return out, tables


def _print_inspect(info):
    print('intents: %s' % ', '.join(info.get('intents') or ['(none detected; comparison default)']))
    if info.get('contract_fields'):
        print('output_contract fields: %s' % ', '.join(info['contract_fields']))
    if info.get('unit_hints'):
        print('unit hints: %s' % ', '.join('%s=%s' % kv for kv in info['unit_hints'].items()))
    for t in info.get('tables') or []:
        extra_t = (' (%d duplicate rows)' % t['duplicate_rows']) if t.get('duplicate_rows') else ''
        print('table %s: %d rows x %d cols%s' % (t['name'], t['n_rows'], t['n_columns'], extra_t))
        for c in t['columns']:
            extra = ''
            if c['kind'] == 'numeric' and c.get('stats'):
                s = c['stats']
                extra = ' mean=%s sd=%s range=[%s, %s]' % (s.get('mean'), s.get('sd'), s.get('min'), s.get('max'))
            elif c['kind'] == 'categorical' and c.get('top_values'):
                extra = ' values=' + ', '.join('%s(%d)' % (k, n) for k, n in c['top_values'][:6])
                if c['n_unique'] > 6:
                    extra += ', ...'
            elif c['kind'] == 'datetime':
                extra = ' %s .. %s' % (c.get('min'), c.get('max'))
            flags = []
            if c.get('unit'):
                flags.append('unit=' + c['unit'])
            if c.get('id_like'):
                flags.append('id-like, excluded')
            if c.get('n_missing'):
                flags.append('missing=%d' % c['n_missing'])
            if c.get('n_outliers_iqr'):
                flags.append('IQR outliers=%d' % c['n_outliers_iqr'])
            if c.get('n_unparseable'):
                flags.append('unparseable=%d' % c['n_unparseable'])
            print('  - %-24s %-11s uniq=%-4d%s%s' % (c['name'], c['kind'], c['n_unique'], extra, (' [' + '; '.join(flags) + ']') if flags else ''))
    for e in info.get('errors') or []:
        print('  ! ' + e)
    rec = info.get('recommended')
    if rec:
        print('recommended: %s (%s, score %.2f) on %s' % (rec['chart'], rec['rule'], rec['score'] or 0, rec.get('table')))
        print('  encoding: %s' % json.dumps(rec.get('encoding') or {}, ensure_ascii=False))
        for w in rec.get('rationale') or []:
            print('  why: ' + w)
        for a in rec.get('alternatives') or []:
            print('  alternative: %s (%s, %.2f)' % (a['chart'], a['rule'], a['score'] or 0))
        for w in rec.get('avoid') or []:
            print('  avoid: ' + w)


def cmd_inspect(args):
    case = _read_json(args.case)
    input_dir = args.input_dir or os.path.dirname(os.path.abspath(args.case)) or '.'
    info, _tables = inspect_case(case, args.case, input_dir, args.task_file)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=1))
    else:
        _print_inspect(info)
    return 0


def plan_from_case(case, case_path, input_dir, task_file=None, figure_id='figure1', title=None, caption=None, candidate=0):
    task_text, tpath = _read_task_text(case_path, task_file)
    tables, errors = discover_tables(case, input_dir, exclude=[case_path])
    if not tables:
        raise ValueError('no readable tabular data found: ' + '; '.join(errors[:3]))
    unit_hints = vk_io.extract_unit_hints(case)
    text = vk_io.collect_text(case, task_text)
    fig = vk_plan.build_plan(tables, text=text, unit_hints=unit_hints, figure_id=figure_id, title=title, caption=caption, candidate_index=candidate)
    out = OrderedDict()
    out['input_dir'] = input_dir
    out['figure_id'] = fig.get('figure_id')
    out['title'] = fig.get('title')
    if fig.get('caption'):
        out['caption'] = fig.get('caption')
    out['chart'] = fig.get('chart')
    out['source'] = fig.get('source')
    out['encoding'] = fig.get('encoding')
    for k in ('stats', 'options', 'axes', 'width_mm', 'height_mm'):
        if fig.get(k) is not None:
            out[k] = fig.get(k)
    out['plan'] = fig.get('plan')
    out['plan_candidates'] = fig.get('plan_candidates')
    return out, tables, errors


def cmd_plan(args):
    case = _read_json(args.case)
    input_dir = args.input_dir or os.path.dirname(os.path.abspath(args.case)) or '.'
    try:
        out, _tables, _errors = plan_from_case(case, args.case, input_dir, task_file=args.task_file, figure_id=args.figure_id, title=args.title, caption=args.caption, candidate=args.candidate)
    except ValueError as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False, indent=1))
        return 2
    if args.out:
        _write_json(args.out, out)
        pl = out.get('plan') or {}
        print(json.dumps({'ok': True, 'plan': args.out, 'chart': out.get('chart'), 'rule': pl.get('rule'), 'score': pl.get('score'), 'title': out.get('title')}, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def inspect_candidates(case, case_path, input_dir, task_file=None):
    task_text, tpath = _read_task_text(case_path, task_file)
    tables, errors = discover_tables(case, input_dir, exclude=[case_path])
    if not tables:
        raise ValueError('no readable tabular data found: ' + '; '.join(errors[:3]))
    unit_hints = vk_io.extract_unit_hints(case)
    text = vk_io.collect_text(case, task_text)
    scored, intents = vk_plan.list_candidates(tables, text=text, unit_hints=unit_hints)
    out = []
    for i, c in enumerate(scored):
        out.append(OrderedDict([
            ('index', i), ('chart', c['chart']), ('rule', c['rule']), ('score', c['score']),
            ('table', c.get('display')), ('encoding', c['spec'].get('encoding') or {}),
            ('options', c['spec'].get('options') or {}), ('stats', c['spec'].get('stats') or {}),
            ('why', c.get('why') or []),
        ]))
    return out, intents


def cmd_candidates(args):
    case = _read_json(args.case)
    input_dir = args.input_dir or os.path.dirname(os.path.abspath(args.case)) or '.'
    try:
        cands, intents = inspect_candidates(case, args.case, input_dir, args.task_file)
    except ValueError as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False, indent=1))
        return 2
    if args.json:
        print(json.dumps({'intents': intents or ['comparison'], 'candidates': cands}, ensure_ascii=False, indent=1))
    else:
        print('intents: %s' % ', '.join(intents or ['comparison']))
        for c in cands:
            print('[%d] %-13s %-3s score=%-6.2f %s %s' % (c['index'], c['chart'], c['rule'], c['score'], c.get('table') or '', json.dumps(c['encoding'], ensure_ascii=False)))
        print('next: vizkit.py plan <case.json> --candidate N  (or run --candidate N) to build that alternative figure')
    return 0


def _fig_from_plan(plan):
    fig = OrderedDict()
    for k in ('figure_id', 'title', 'chart', 'source', 'encoding', 'stats', 'options', 'axes', 'caption', 'width_mm', 'height_mm', 'plan'):
        if plan.get(k) is not None:
            fig[k] = plan[k]
    fig['figure_id'] = plan.get('figure_id') or 'figure1'
    return fig


def cmd_render(args):
    plan = _read_json(args.plan)
    input_dir = args.input_dir or plan.get('input_dir') or ('/input' if os.path.isdir('/input') else '.')
    outdir = args.outdir or default_outdir()
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    fig = _fig_from_plan(plan)
    try:
        rendered = vk_chart.render_figure(fig, vk_io.load_source, input_dir)
    except Exception as e:
        print(json.dumps({'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:200])}, ensure_ascii=False, indent=1))
        return 2
    fid = fig.get('figure_id')
    svg_name, html_name = fid + '.svg', fid + '.html'
    _write_text(os.path.join(outdir, svg_name), rendered['svg'])
    _write_text(os.path.join(outdir, html_name), vk_chart.html_wrapper(rendered, ['Generated by ' + GENERATOR, 'Chart rule: %s' % ((plan.get('plan') or {}).get('rule'))]))
    print(json.dumps({'ok': True, 'svg': svg_name, 'html': html_name, 'svg_bytes': len(rendered['svg'].encode('utf-8')), 'caption': rendered['caption']}, ensure_ascii=False, indent=1))
    return 0


def cmd_verify(args):
    plan = _read_json(args.plan)
    outdir = args.outdir or default_outdir()
    input_dir = args.input_dir or plan.get('input_dir') or ('/input' if os.path.isdir('/input') else '.')
    fig = _fig_from_plan(plan)
    svg_name = plan.get('svg') or (fig['figure_id'] + '.svg')
    svg_path = svg_name if os.path.isabs(svg_name) else os.path.join(outdir, svg_name)
    if not os.path.isfile(svg_path):
        rep = {'ok': False, 'summary': {'pass': 0, 'warn': 0, 'fail': 1, 'total': 1}, 'checks': [{'id': 'V00', 'status': 'FAIL', 'panel': None, 'detail': 'SVG artifact not found: ' + os.path.basename(svg_path)}]}
    else:
        try:
            rep = vk_check.verify_figure(fig, vk_check.read_svg(svg_path), vk_check.make_loader(input_dir))
        except Exception as e:
            rep = {'ok': False, 'summary': {'pass': 0, 'warn': 0, 'fail': 1, 'total': 1}, 'checks': [{'id': 'V00', 'status': 'FAIL', 'panel': None, 'detail': 'verification crashed: %s: %s' % (type(e).__name__, str(e)[:160])}]}
    res = None
    if args.result:
        result_obj = _read_json(args.result)
        fields = None
        exp = result_obj.get('case_id') if isinstance(result_obj, dict) else None
        if args.case:
            c = _read_json(args.case)
            fields, _ = vk_io.extract_output_contract(c)
            if isinstance(c.get('case_id'), (str, int)):
                exp = str(c.get('case_id'))
        res = vk_check.verify_result(result_obj, expected_case_id=exp, contract_fields=fields, out_dir=outdir)
    ok = bool(rep['ok']) and (res is None or res['ok'])
    out = OrderedDict([('figure', rep), ('result', res)])
    if args.out:
        _write_json(args.out, out)
    fails = [c['id'] + ': ' + c['detail'][:140] for c in rep['checks'] if c['status'] == 'FAIL']
    warns = [c['id'] + ': ' + c['detail'][:140] for c in rep['checks'] if c['status'] == 'WARN']
    if res:
        fails += ['result ' + c['id'] + ': ' + c['detail'][:140] for c in res['checks'] if c['status'] == 'FAIL']
        warns += ['result ' + c['id'] + ': ' + c['detail'][:140] for c in res['checks'] if c['status'] == 'WARN']
    print(json.dumps({'ok': ok, 'figure_summary': rep['summary'], 'result_summary': (res['summary'] if res else None), 'fails': fails, 'warns': warns}, ensure_ascii=False, indent=1))
    return 0 if ok else 1


def _run_extra_figures(case, case_path, input_dir, tables, base_dir, loader, outdir, primary_chart, task_file=None, max_extra=2):
    '''Render additional figures when the task text names several chart families.'''
    out = {'entries': [], 'artifacts': [], 'checks': [], 'fig_summaries': [], 'uncertainty': [], 'notes': [], 'caps': [], 'sigs': []}
    try:
        task_text, _tpath = _read_task_text(case_path, task_file)
        text = vk_io.collect_text(case, task_text)
        req = vk_plan.requested_charts(text)
    except Exception:
        return out
    if len(req) < 2:
        return out
    pfam = vk_plan.FAMILY_OF.get(primary_chart, primary_chart)
    fams = set(vk_plan.FAMILY_OF.values())
    try:
        unit_hints = vk_io.extract_unit_hints(case)
    except Exception:
        unit_hints = {}
    n = 1
    for item in req:
        fam = item.get('family')
        if fam == pfam or fam not in fams or n > max_extra:
            continue
        n += 1
        fid = 'figure%d' % n
        try:
            chain = vk_plan.build_family_chain(tables, text=text, unit_hints=unit_hints, family=fam, figure_id=fid, limit=3)
        except Exception as e:
            out['notes'].append('%s (%s): planning failed: %s' % (fid, fam, str(e)[:120]))
            continue
        chosen = None
        attempts = []
        tried = set()
        for figx in chain:
            key = json.dumps({'chart': figx.get('chart'), 'encoding': figx.get('encoding'), 'options': figx.get('options'), 'source': figx.get('source')}, sort_keys=True, ensure_ascii=False, default=str)
            if key in tried:
                continue
            tried.add(key)
            try:
                rendered = vk_chart.render_figure(figx, vk_io.load_source, base_dir)
            except Exception as e:
                attempts.append({'figure_id': fid, 'chart': figx.get('chart'), 'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:140])})
                continue
            rep = vk_check.verify_figure(figx, rendered['svg'], loader)
            attempts.append({'figure_id': fid, 'chart': figx.get('chart'), 'ok': rep['ok'], 'summary': rep['summary']})
            if chosen is None or rep['ok']:
                chosen = (figx, rendered, rep)
            if rep['ok']:
                break
        if chosen is None:
            out['notes'].append('%s (%s) requested by the task text could not be rendered; see render_attempts in result.json.' % (fid, fam))
            out['uncertainty'].append('%s (%s) requested by the task text could not be rendered by any candidate.' % (fid, fam))
            continue
        figx, rendered, rep = chosen
        meta = rendered['meta']
        svg_name, html_name = fid + '.svg', fid + '.html'
        plan_name = 'plan%s.json' % fid[len('figure'):]
        pl = figx.get('plan') or {}
        svg_text = rendered['svg']
        html_text = vk_chart.html_wrapper(rendered, ['Generated by %s (offline, deterministic, standard library only)' % GENERATOR, 'Source: %s' % pl.get('table'), 'Rule %s' % pl.get('rule')])
        _write_text(os.path.join(outdir, svg_name), svg_text)
        _write_text(os.path.join(outdir, html_name), html_text)
        plan_out = OrderedDict()
        if os.path.abspath(input_dir) != os.path.dirname(os.path.abspath(case_path)):
            plan_out['input_dir'] = input_dir
        plan_out.update([('figure_id', fid), ('title', figx.get('title')), ('caption', rendered['caption']), ('chart', figx.get('chart')), ('source', figx.get('source')), ('encoding', figx.get('encoding')), ('stats', figx.get('stats')), ('options', figx.get('options')), ('axes', figx.get('axes'))])
        for k in ('width_mm', 'height_mm'):
            if figx.get(k) is not None:
                plan_out[k] = figx[k]
        plan_out.update([('plan', pl), ('svg', svg_name), ('html', html_name)])
        plan_text = json.dumps(plan_out, ensure_ascii=False, indent=2) + chr(10)
        _write_text(os.path.join(outdir, plan_name), plan_text)
        for nm, role, fmt, txt in ((svg_name, 'figure', 'svg', svg_text), (html_name, 'figure-preview', 'html', html_text), (plan_name, 'plan', 'json', plan_text)):
            out['artifacts'].append(OrderedDict([('path', nm), ('format', fmt), ('role', role), ('bytes', len(txt.encode('utf-8'))), ('sha256', _sha256(txt))]))
        entry, summ, ups = _figure_entry_from(fid, figx, rendered, attempts)
        if len(attempts) > 1:
            out['notes'].append('%s fallback chain: %s' % (fid, ' -> '.join('%s(%s)' % (a.get('chart'), 'ok' if a.get('ok') else 'rejected') for a in attempts)))
        for pn in summ['panels']:
            if pn.get('dropped_rows'):
                out['uncertainty'].append('%s/%s: %d source rows lacked a valid value for the encoded columns and were excluded from the plot.' % (fid, pn['panel'], pn['dropped_rows']))
        for kk in ('bars', 'boxes'):
            for b in summ['stats'].get(kk) or []:
                if b.get('n') is not None and b['n'] < 3:
                    out['uncertainty'].append('%s: group %s has n = %d (< 3): interpret its %s with care.' % (fid, b.get('group'), b['n'], 'error bar' if kk == 'bars' else 'quartiles'))
        out['entries'].append(entry)
        out['fig_summaries'].append(OrderedDict([('figure_id', fid), ('chart', figx.get('chart')), ('ok', rep['ok']), ('summary', rep['summary']), ('rule', pl.get('rule')), ('width_mm', meta.get('width_mm')), ('height_mm', meta.get('height_mm')), ('svg', svg_name), ('plan_file', plan_name)]))
        out['caps'].append(rendered['caption'])
        out['sigs'].append((fid, meta))
        for c in rep['checks']:
            cc = dict(c)
            cc['figure'] = fid
            cc['panel'] = ('%s/%s' % (fid, c.get('panel'))) if c.get('panel') else fid
            out['checks'].append(cc)
        out['notes'].append('%s: rule %s (%s), chart family %s named in the task text; %s' % (fid, pl.get('rule'), pl.get('rule_text'), fam, '; '.join(pl.get('rationale') or [])))
    return out


def _run_case(case, case_path, input_dir, outdir, task_file=None, title=None, caption=None, figure_id='figure1', candidate=0):
    '''Full pipeline for one case. Returns the result dict (also written to outdir/result.json).'''
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    case_id = _case_id_from(case, case_path)
    fields, _raw = vk_io.extract_output_contract(case)
    result_path = os.path.join(outdir, 'result.json')

    def _unmapped(spec, reason):
        return OrderedDict([('status', 'unmapped'), ('spec', spec), ('reason', reason)])

    # 1) early partial result so an interrupted run still leaves a contract-shaped file
    partial = OrderedDict([('case_id', case_id), ('status', 'running'), ('generator', GENERATOR), ('artifacts', []), ('sources', []), ('uncertainty', ['run started but did not finish; rerun vizkit run']), ('notes', [])])
    for f in fields:
        nm = f['name'] if isinstance(f, dict) else str(f)
        partial[nm] = _unmapped(f.get('spec', '') if isinstance(f, dict) else '', 'run did not finish')
    _write_json(result_path, partial)

    def fail(message, details):
        res = OrderedDict([('case_id', case_id), ('status', 'failed'), ('generator', GENERATOR), ('error', message), ('details', details or []), ('artifacts', []), ('sources', []), ('uncertainty', ['run failed: ' + message]), ('notes', [])])
        for f in fields:
            nm = f['name'] if isinstance(f, dict) else str(f)
            if nm not in res:
                res[nm] = _unmapped(f.get('spec', '') if isinstance(f, dict) else '', 'run failed: ' + message)
        _write_json(result_path, res)
        return res

    try:
        fig0, tables, src_errors = plan_from_case(case, case_path, input_dir, task_file=task_file, figure_id=figure_id, title=title, caption=caption, candidate=candidate)
    except Exception as e:
        return fail('planning failed: %s' % str(e)[:200], [])
    base_dir = os.path.abspath(input_dir)
    loader = vk_check.make_loader(base_dir)
    cands = fig0.get('plan_candidates') or []
    chain = ([fig0] + [vk_plan.candidate_spec(fig0, c) for c in cands[1:]])[:4]
    chosen = None
    attempts = []
    tried = set()
    for fig in chain:
        key = json.dumps({'chart': fig.get('chart'), 'encoding': fig.get('encoding'), 'options': fig.get('options'), 'source': fig.get('source')}, sort_keys=True, ensure_ascii=False, default=str)
        if key in tried:
            continue
        tried.add(key)
        try:
            rendered = vk_chart.render_figure(fig, vk_io.load_source, base_dir)
        except Exception as e:
            attempts.append({'chart': fig.get('chart'), 'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:140])})
            continue
        rep = vk_check.verify_figure(fig, rendered['svg'], loader)
        attempts.append({'chart': fig.get('chart'), 'ok': rep['ok'], 'summary': rep['summary']})
        if chosen is None or rep['ok']:
            chosen = (fig, rendered, rep)
        if rep['ok']:
            break
    if chosen is None:
        return fail('every chart candidate failed to render', attempts + src_errors)
    fig, rendered, rep = chosen
    meta = rendered['meta']
    fid = fig.get('figure_id') or 'figure1'
    svg_name, html_name = fid + '.svg', fid + '.html'
    pl = fig.get('plan') or {}
    svg_text = rendered['svg']
    html_text = vk_chart.html_wrapper(rendered, ['Generated by %s (offline, deterministic, standard library only)' % GENERATOR, 'Source: %s' % pl.get('table'), 'Rule %s' % pl.get('rule')])
    _write_text(os.path.join(outdir, svg_name), svg_text)
    _write_text(os.path.join(outdir, html_name), html_text)
    plan_out = OrderedDict()
    if os.path.abspath(input_dir) != os.path.dirname(os.path.abspath(case_path)):
        plan_out['input_dir'] = input_dir
    plan_out.update([('figure_id', fid), ('title', fig.get('title')), ('caption', rendered['caption']), ('chart', fig.get('chart')), ('source', fig.get('source')), ('encoding', fig.get('encoding')), ('stats', fig.get('stats')), ('options', fig.get('options')), ('axes', fig.get('axes'))])
    for k in ('width_mm', 'height_mm'):
        if fig.get(k) is not None:
            plan_out[k] = fig[k]
    plan_out.update([('plan', pl), ('svg', svg_name), ('html', html_name)])
    plan_text = json.dumps(plan_out, ensure_ascii=False, indent=2) + '\n'
    _write_text(os.path.join(outdir, 'plan.json'), plan_text)
    summ = summarize_meta(meta)
    artifacts = []
    for nm, role, fmt, txt in ((svg_name, 'figure', 'svg', svg_text), (html_name, 'figure-preview', 'html', html_text), ('plan.json', 'plan', 'json', plan_text)):
        artifacts.append(OrderedDict([('path', nm), ('format', fmt), ('role', role), ('bytes', len(txt.encode('utf-8'))), ('sha256', _sha256(txt))]))
    extra = None
    if candidate == 0 and fid == 'figure1':
        extra = _run_extra_figures(case, case_path, input_dir, tables, base_dir, loader, outdir, fig.get('chart'), task_file=task_file, max_extra=2)
        if extra and extra['entries']:
            artifacts.extend(extra['artifacts'])
        else:
            extra = None
    chart = fig.get('chart')
    ups = []
    for p in meta.get('panels') or []:
        for c in p.get('palette') or []:
            if c not in ups:
                ups.append(c)
    uncertainty = []
    notes = []
    for p in summ['panels']:
        if p.get('dropped_rows'):
            uncertainty.append('%s: %d source rows lacked a valid value for the encoded columns and were excluded from the plot.' % (p['panel'], p['dropped_rows']))
    for key in ('bars', 'boxes'):
        for b in summ['stats'].get(key) or []:
            if b.get('n') is not None and b['n'] < 3:
                uncertainty.append('Group %s has n = %d (< 3): its %s is unstable; interpret with care.' % (b.get('group'), b['n'], 'error bar' if key == 'bars' else 'quartiles'))
    if chart == 'scatter':
        uncertainty.append('Pearson r and the OLS line summarise linear association on complete pairs only; they are sensitive to outliers and do not imply causation.')
    elif chart == 'heatmap_corr':
        mx = summ['stats'].get('matrix') or {}
        uncertainty.append('Pairwise Pearson r uses complete pairs per variable pair (pair n = %s..%s); it measures linear association only and does not imply causation.' % (mx.get('pair_n_min'), mx.get('pair_n_max')))
    elif chart == 'histogram':
        d = summ['stats'].get('distribution') or {}
        uncertainty.append('Histogram appearance depends on the binning rule (%s, %s bins of width %s).' % (d.get('bin_rule'), d.get('bins'), d.get('bin_width')))
    elif chart == 'line':
        uncertainty.append('Line segments connect observations in x order within each series; values in between were not measured.')
    elif chart in ('bar', 'grouped_bar'):
        ebk = (fig.get('stats') or {}).get('error_bar', 'sd')
        if ebk not in ('none', None, ''):
            uncertainty.append('Error bars show +/- 1 %s computed per group; they describe variability of the plotted groups.' % {'sd': 'SD', 'sem': 'SEM', 'ci95': '95% t-based CI'}.get(ebk, str(ebk)))
        wser = (fig.get('encoding') or {}).get('series')
        if isinstance(wser, (list, tuple)) and wser:
            uncertainty.append('Grouped bars place several measures (%s) on one raw value axis: compare bars within a measure series; heights of different measures are not directly comparable when their units or ranges differ.' % ', '.join(str(x) for x in wser))
    if src_errors:
        uncertainty.append('Some candidate sources could not be read: ' + '; '.join(src_errors[:3]))
    uncertainty.append('Figure produced automatically by rule %s from the profiled table; check domain-specific axis limits, units and group definitions before submission.' % pl.get('rule'))
    notes.append('Rule %s: %s' % (pl.get('rule'), pl.get('rule_text')))
    notes.append('Chart choice rationale: ' + '; '.join(pl.get('rationale') or []))
    if len(attempts) > 1:
        notes.append('Fallback chain: %s' % ' -> '.join('%s(%s)' % (a.get('chart'), 'ok' if a.get('ok') else 'rejected') for a in attempts))
    used_tab = None
    for t in tables:
        if t['display'] == pl.get('table'):
            used_tab = t
            break
    prof_cols = used_tab['profile']['columns'] if used_tab else []
    idcols = [c['name'] for c in prof_cols if c.get('id_like')]
    if idcols:
        notes.append('Identifier-like columns excluded from encodings (R1): ' + ', '.join(idcols[:6]))
    drops = [c['name'] for c in prof_cols if c['kind'] in ('numeric', 'datetime') and c.get('n_missing')]
    if drops:
        notes.append('Columns with missing values: ' + ', '.join('%s(%d)' % (c['name'], c['n_missing']) for c in prof_cols if c.get('n_missing'))[:200])
    f0_entry = OrderedDict([
        ('figure_id', fid), ('chart', chart), ('title', fig.get('title')), ('caption', rendered['caption']),
        ('encoding', fig.get('encoding')), ('stats_options', fig.get('stats')), ('axes', fig.get('axes')),
        ('n', summ['n']), ('dropped_rows', summ['dropped_rows']),
        ('stats', summ['stats']), ('correlation', summ['correlation']),
        ('palette', {'name': 'Okabe-Ito', 'colors': ups}),
        ('plan', pl), ('render_attempts', attempts),
    ])
    if summ.get('significance'):
        f0_entry['significance'] = summ['significance']
    res = OrderedDict()
    res['case_id'] = case_id
    res['status'] = 'ok'
    res['generator'] = GENERATOR
    res['artifacts'] = artifacts
    res['figures'] = [f0_entry] + (extra['entries'] if extra else [])
    res['caption'] = rendered['caption']
    res['title'] = fig.get('title')
    src_entries = []
    for t in tables[:8]:
        src_spec = t.get('source') or {}
        fpath = os.path.join(base_dir, str(src_spec.get('path') or ''))
        digest, nbytes = _file_digest(fpath)
        entry = OrderedDict([('path', t['display']), ('n_rows', t['profile']['n_rows']), ('n_columns', t['profile']['n_columns']), ('columns', [c['name'] for c in t['profile']['columns']]), ('format', (t.get('note') or {}).get('format')), ('encoding', (t.get('note') or {}).get('encoding')), ('sha256', digest), ('bytes', nbytes)])
        if src_spec.get('table'):
            entry['table'] = src_spec.get('table')
        if (t.get('note') or {}).get('header_repairs'):
            entry['header_repairs'] = (t.get('note') or {}).get('header_repairs')
        src_entries.append(entry)
    res['sources'] = src_entries
    res['palette'] = f0_entry['palette']
    cleaning = OrderedDict([
        ('policy', 'Source rows are never modified or dropped silently: cells that are missing or non-numeric are excluded only from the encoded columns of the plotted figure (counted in dropped_rows and uncertainty); duplicate rows, ragged rows and IQR outliers are reported but retained.'),
        ('figure_dropped_rows', summ['dropped_rows']),
        ('sources', []),
    ])
    for t in tables[:8]:
        prof = t['profile']
        note = t.get('note') or {}
        cleaning['sources'].append(OrderedDict([
            ('path', t['display']),
            ('n_rows', prof['n_rows']),
            ('encoding', note.get('encoding')),
            ('duplicate_rows', prof.get('duplicate_rows', 0)),
            ('ragged_rows', note.get('ragged_rows')),
            ('header_repairs', note.get('header_repairs') or []),
            ('columns_with_missing', [OrderedDict([('name', c['name']), ('n_missing', c['n_missing'])]) for c in prof['columns'] if c.get('n_missing')]),
            ('numeric_outliers_iqr', [OrderedDict([('name', c['name']), ('n_outliers', c['n_outliers_iqr'])]) for c in prof['columns'] if c.get('kind') == 'numeric' and c.get('n_outliers_iqr')]),
            ('non_numeric_codes', [OrderedDict([('name', c['name']), ('n_unparseable', c['n_unparseable'])]) for c in prof['columns'] if c.get('n_unparseable')]),
        ]))
    res['cleaning'] = cleaning
    res['export'] = OrderedDict([
        ('figure_id', fid), ('format', 'svg'), ('vector', True),
        ('width_mm', meta.get('width_mm')), ('height_mm', meta.get('height_mm')),
        ('canvas_px', [meta.get('width_px'), meta.get('height_px')]),
        ('base_font_pt', meta.get('font_pt')), ('min_font_pt_floor', 6.0),
        ('palette', 'Okabe-Ito (CVD-safe fixed order, never cycled)'),
        ('rasterization', 'not performed here (standard library only); the vector SVG is resolution independent - rasterise to >= 300 dpi PNG/TIFF with an external tool if the venue requires a bitmap'),
        ('preview', html_name),
    ])
    if extra:
        res['export']['figures'] = [OrderedDict([('figure_id', fid), ('chart', chart), ('width_mm', meta.get('width_mm')), ('height_mm', meta.get('height_mm')), ('svg', svg_name), ('html', html_name)])] + [OrderedDict([('figure_id', fs['figure_id']), ('chart', fs['chart']), ('width_mm', fs.get('width_mm')), ('height_mm', fs.get('height_mm')), ('svg', fs['svg']), ('html', fs['figure_id'] + '.html')]) for fs in extra['fig_summaries']]
    for t in tables[:8]:
        prof = t['profile']
        note = t.get('note') or {}
        if prof.get('duplicate_rows'):
            notes.append('%s: %d duplicate data rows detected; retained unchanged and reported in cleaning (not dropped silently).' % (t['display'], prof['duplicate_rows']))
        if note.get('ragged_rows'):
            notes.append('%s: %d ragged rows had missing cells padded with empty strings.' % (t['display'], note['ragged_rows']))
        for hr in (note.get('header_repairs') or []):
            notes.append('%s: the header row had %d comma-separated cells while every data row has %d fields; joined %s into the single column %r so names and values stay aligned (raw bytes untouched; see cleaning.sources.header_repairs).' % (t['display'], hr.get('header_cells') or 0, hr.get('data_fields') or 0, ' + '.join(str(x) for x in (hr.get('merged_from') or [])), hr.get('merged_name')))
        if note.get('encoding') and note.get('encoding') != 'utf-8':
            notes.append('%s: decoded with encoding fallback (%s); raw bytes are unchanged.' % (t['display'], note['encoding']))
    outl = []
    for t in tables[:8]:
        for c in t['profile']['columns']:
            if c.get('kind') == 'numeric' and c.get('n_outliers_iqr'):
                outl.append('%s:%s(%d)' % (t['display'], c['name'], c['n_outliers_iqr']))
    if outl:
        uncertainty.append('IQR outliers (outside 1.5 x IQR) detected and retained as plotted: ' + ', '.join(outl)[:180] + '. Review before drawing conclusions.')
    all_metas = [meta] + ([m for _fid, m in extra['sigs']] if extra else [])
    sig_perf = [p.get('significance') for m in all_metas for p in (m.get('panels') or []) if (p.get('significance') or {}).get('performed')]
    if sig_perf:
        if any(sg.get('structure') == 'within_series' for sg in sig_perf):
            uncertainty.append('Significance markers: two-sided Welch t-tests on raw observations within each measure series, with one Holm adjustment across every pair of every series; observations are assumed independent and approximately normal, groups with n < 3 are not tested, and a non-significant result does not prove equality.')
        else:
            uncertainty.append('Significance markers: two-sided Welch t-tests on raw observations with Holm adjustment across pairs; observations are assumed independent and approximately normal, groups with n < 3 are not tested, and a non-significant result does not prove equality.')
    if extra:
        uncertainty.extend(extra['uncertainty'])
        notes.extend(extra['notes'])
    res['uncertainty'] = uncertainty
    res['notes'] = notes
    res['method'] = [
        'Load case.json and task.md; discover data sources: ' + ', '.join(t['display'] for t in tables[:8]),
        'Profile every table (types, missing values, summary statistics).',
        'Select chart with rule %s (intents: %s; %d candidates scored).' % (pl.get('rule'), ', '.join(pl.get('intents') or []), pl.get('candidates_considered') or 0),
        'Render SVG + HTML wrapper; every mark carries its source values in data-* attributes and the SVG embeds machine-readable axis metadata.',
        'Verify: recompute marks, statistics and pixel mapping from the source rows; check axis titles/units, ticks, zero baseline, error-bar definitions, legend, CVD/grayscale separation, font floor and caption content.',
        'Write result.json with case_id, artifacts, findings and every output_contract field.',
    ]
    if extra:
        res['method'].append('Multi-figure task: the task text names several chart families; primary %s plus %s were planned, rendered and verified separately (each with its own plan file, SVG with embedded metadata and HTML preview).' % (fid, ', '.join('%s (%s)' % (e.get('figure_id'), e.get('chart')) for e in extra['entries'])))
        res['summary_text'] = ' '.join([rendered['caption']] + extra['caps'])
        sig_all = _collect_significance([(fid, meta)] + extra['sigs'])
    else:
        res['summary_text'] = rendered['caption']
        sig_all = _collect_significance([(fid, meta)])
    if sig_all is not None:
        res['significance'] = sig_all
    if extra:
        all_checks = list(rep['checks']) + list(extra['checks'])
        fsum = {'pass': 0, 'warn': 0, 'fail': 0, 'total': len(all_checks)}
        for c in all_checks:
            if c['status'] == 'PASS':
                fsum['pass'] += 1
            elif c['status'] == 'WARN':
                fsum['warn'] += 1
            else:
                fsum['fail'] += 1
        fig_ver = OrderedDict([('ok', fsum['fail'] == 0), ('summary', fsum)])
        flist = [OrderedDict([('figure_id', fid), ('chart', fig.get('chart')), ('ok', rep['ok']), ('summary', rep['summary'])])]
        for fs in extra['fig_summaries']:
            flist.append(OrderedDict([('figure_id', fs['figure_id']), ('chart', fs['chart']), ('ok', fs['ok']), ('summary', fs['summary'])]))
        fig_ver['figures'] = flist
        fig_ver['checks'] = all_checks
    else:
        fig_ver = OrderedDict([('ok', rep['ok']), ('summary', rep['summary']), ('checks', rep['checks'])])
    res['verification'] = OrderedDict([('figure', fig_ver)])
    ctx = contract_context(res)
    mapped, unmapped = vk_plan.map_contract(fields, ctx)
    for k, v in mapped.items():
        if k not in res:
            res[k] = v
    res['contract'] = OrderedDict([('origin', 'case.json output_contract' if fields else 'none supplied'), ('fields', [f['name'] if isinstance(f, dict) else str(f) for f in fields]), ('mapped', [k for k in mapped if k not in unmapped]), ('unmapped', unmapped)])
    rrep = vk_check.verify_result(res, expected_case_id=case_id, contract_fields=fields, out_dir=outdir)
    res['verification']['result'] = OrderedDict([('ok', rrep['ok']), ('summary', rrep['summary']), ('checks', rrep['checks'])])
    tot = {'pass': 0, 'warn': 0, 'fail': 0}
    for blk in (res['verification']['figure'], res['verification']['result']):
        for k in tot:
            tot[k] += blk['summary'][k]
    res['verification']['summary'] = tot
    res['verification']['ok'] = bool(res['verification']['figure']['ok'] and rrep['ok'])
    res['status'] = 'ok' if res['verification']['ok'] else 'needs_review'
    ver_payload = OrderedDict([('figure', res['verification']['figure']), ('result', res['verification']['result']), ('summary', tot), ('ok', res['verification']['ok'])])
    ver_text = json.dumps(ver_payload, ensure_ascii=False, indent=2) + '\n'
    _write_text(os.path.join(outdir, 'verification.json'), ver_text)
    artifacts.append(OrderedDict([('path', 'verification.json'), ('format', 'json'), ('role', 'verification'), ('bytes', len(ver_text.encode('utf-8'))), ('sha256', _sha256(ver_text))]))
    _write_json(result_path, res)
    return res


def run_case(case, case_path, input_dir, outdir, task_file=None, title=None, caption=None, figure_id='figure1', candidate=0):
    '''Full pipeline for one case with a last-resort guard: an unexpected error still leaves an honest contract-shaped failed result.json.'''
    try:
        return _run_case(case, case_path, input_dir, outdir, task_file=task_file, title=title, caption=caption, figure_id=figure_id, candidate=candidate)
    except Exception as e:
        case_id = _case_id_from(case, case_path)
        fields, _raw = vk_io.extract_output_contract(case)
        msg = 'pipeline error: %s: %s' % (type(e).__name__, str(e)[:160])
        res = OrderedDict([('case_id', case_id), ('status', 'failed'), ('generator', GENERATOR), ('error', msg), ('details', []), ('artifacts', []), ('sources', []), ('uncertainty', ['run failed: ' + msg]), ('notes', [])])
        for f in fields:
            nm = f['name'] if isinstance(f, dict) else str(f)
            if nm not in res:
                res[nm] = OrderedDict([('status', 'unmapped'), ('spec', f.get('spec', '') if isinstance(f, dict) else ''), ('reason', 'run failed: ' + msg)])
        try:
            if not os.path.isdir(outdir):
                os.makedirs(outdir)
            _write_json(os.path.join(outdir, 'result.json'), res)
        except OSError:
            pass
        return res


def cmd_run(args):
    case_path = args.case
    try:
        case = _read_json(case_path)
    except Exception as e:
        print(json.dumps({'ok': False, 'error': 'cannot read case.json: %s' % str(e)[:160]}, ensure_ascii=False, indent=1))
        return 2
    if not isinstance(case, dict):
        case = {'case': case}
    input_dir = args.input_dir or os.path.dirname(os.path.abspath(case_path)) or '.'
    outdir = args.outdir or default_outdir()
    res = run_case(case, case_path, input_dir, outdir, task_file=args.task_file, title=args.title, caption=args.caption, figure_id=args.figure_id, candidate=args.candidate)
    out = OrderedDict([
        ('ok', res.get('status') == 'ok'),
        ('status', res.get('status')),
        ('outdir', outdir),
        ('chart', ((res.get('figures') or [{}])[0]).get('chart')),
        ('artifacts', [a.get('path') for a in res.get('artifacts') or []]),
        ('verification', (res.get('verification') or {}).get('summary')),
        ('unmapped_contract_fields', (res.get('contract') or {}).get('unmapped') or []),
        ('error', res.get('error')),
    ])
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if res.get('status') == 'ok' else (2 if res.get('status') == 'failed' else 1)


def _demo_data(input_dir):
    import math
    if not os.path.isdir(input_dir):
        os.makedirs(input_dir)
    rows = ['cycle,chemistry,capacity_mAh,resistance_mOhm']
    chems = [('LFP', 1500.0, 1.15, 0.9), ('NMC', 1700.0, 0.62, 1.25), ('LTO', 900.0, 1.45, 0.75)]
    for name, c0, slope, r0 in chems:
        for k in range(1, 13):
            cap = c0 - slope * k * 12.0 + 14.0 * math.sin(k * 1.1) + (k % 3) * 4.0
            res = r0 * 20.0 + (0.55 if name == 'NMC' else 0.3) * k + 1.5 * math.cos(k * 0.7)
            rows.append('%d,%s,%.1f,%.2f' % (k, name, cap, res))
    _write_text(os.path.join(input_dir, 'battery_cycles.csv'), '\n'.join(rows) + '\n')
    task = ('# Synthetic demo task\n\n'
            'The table battery_cycles.csv comes from a fictional battery ageing test (3 chemistries, 12 cycles each).\n'
            'Question: how does the capacity trend over cycle number for each chemistry, and how do the chemistries compare?\n'
            'Deliver a publication-ready figure plus result.json.\n')
    _write_text(os.path.join(input_dir, 'task.md'), task)
    case = OrderedDict([
        ('case_id', 'demo-battery-cycles'),
        ('title', 'Synthetic battery ageing demo'),
        ('input_files', ['battery_cycles.csv']),
        ('columns', {'capacity_mAh': {'unit': 'mAh'}, 'resistance_mOhm': {'unit': 'mOhm'}}),
        ('output_contract', OrderedDict([
            ('chart_type', 'the chart family chosen'),
            ('figure_files', 'paths of the delivered figure files'),
            ('caption', 'the figure caption'),
            ('selection_rationale', 'why this chart was chosen'),
            ('summary_statistics', 'key numbers behind the chart'),
            ('verification', 'self-check results'),
            ('thumbnail', 'optional preview image'),
        ])),
    ])
    case_path = os.path.join(input_dir, 'case.json')
    _write_text(case_path, json.dumps(case, ensure_ascii=False, indent=2) + '\n')
    return case_path, case


def cmd_demo(args):
    outdir = args.outdir or os.path.join('out', 'demo')
    input_dir = os.path.join(outdir, 'input')
    output_dir = os.path.join(outdir, 'output')
    naive_dir = os.path.join(outdir, 'naive')
    for d in (output_dir, naive_dir):
        if not os.path.isdir(d):
            os.makedirs(d)
    case_path, case = _demo_data(input_dir)
    res = run_case(case, case_path, input_dir, output_dir)
    naive_fig = OrderedDict([
        ('figure_id', 'naive_bars'), ('title', 'Mean capacity by chemistry'),
        ('chart', 'bar'), ('source', {'path': 'battery_cycles.csv'}),
        ('encoding', {'x': 'chemistry', 'y': 'capacity_mAh'}),
        ('stats', {'aggregate': 'mean', 'error_bar': 'none'}),
        ('options', {'zero_baseline': False}),
        ('caption', 'Average capacity per chemistry.'),
        ('font_pt', 5.0),
    ])
    try:
        nrend = vk_chart.render_figure(naive_fig, vk_io.load_source, os.path.abspath(input_dir))
        naive_svg = nrend['svg'].replace('#0072B2', '#FF0000')
        _write_text(os.path.join(naive_dir, 'naive_bars.svg'), naive_svg)
        naive_rep = vk_check.verify_figure(naive_fig, naive_svg, vk_check.make_loader(os.path.abspath(input_dir)))
    except Exception as e:
        naive_rep = {'ok': False, 'summary': {'pass': 0, 'warn': 0, 'fail': 1, 'total': 1}, 'checks': [{'id': 'V00', 'status': 'FAIL', 'panel': None, 'detail': '%s: %s' % (type(e).__name__, str(e)[:140])}]}
    ok3 = S.OKABE_ITO[:3]
    naive3 = ['#D62728', '#2CA02C', '#1F77B4']
    pr_ok = S.palette_report(ok3)
    pr_naive = S.palette_report(naive3)
    f0 = (res.get('figures') or [{}])[0]
    skill_rep = (res.get('verification') or {}).get('figure') or {}
    report = OrderedDict([
        ('demo', 'synthetic battery ageing data, fictional; not an official score'),
        ('case_id', res.get('case_id')),
        ('skill', OrderedDict([('chart', f0.get('chart')), ('rule', (f0.get('plan') or {}).get('rule')), ('summary', skill_rep.get('summary')), ('ok', skill_rep.get('ok')), ('artifacts', [a.get('path') for a in res.get('artifacts') or []])])),
        ('naive', OrderedDict([('chart', 'bar'), ('issues', ['font 5 pt < 6 pt floor', 'zero baseline removed from a bar value axis', 'caption lacks n and error-bar definition', 'no error bars', 'default-ish red/green/blue palette (fails deuteranopia separation)']), ('summary', naive_rep.get('summary')), ('ok', naive_rep.get('ok')), ('failing_checks', [c['id'] for c in naive_rep.get('checks') or [] if c['status'] == 'FAIL'])])),
        ('palette', OrderedDict([('okabe_ito_3', ok3), ('okabe_ito_report', pr_ok), ('naive_rgb_3', naive3), ('naive_rgb_report', pr_naive)])),
    ])
    _write_json(os.path.join(outdir, 'demo_report.json'), report)
    lines = ['== vizkit demo (synthetic, fictional data; not an official score) ==']
    lines.append('skill : chart=%s rule=%s checks=%s ok=%s' % (report['skill']['chart'], report['skill']['rule'], json.dumps(report['skill']['summary']), report['skill']['ok']))
    lines.append('naive : chart=bar checks=%s ok=%s failing=%s' % (json.dumps(report['naive']['summary']), report['naive']['ok'], ','.join(report['naive']['failing_checks'])))
    lines.append('palette Okabe-Ito 3 : min dE76 protan=%.1f deutan=%.1f tritan=%.1f | min dL*=%.1f' % (pr_ok['min_de_protan'], pr_ok['min_de_deutan'], pr_ok['min_de_tritan'], pr_ok['min_dl_star']))
    lines.append('palette naive R/G/B : min dE76 protan=%.1f deutan=%.1f tritan=%.1f | min dL*=%.1f' % (pr_naive['min_de_protan'], pr_naive['min_de_deutan'], pr_naive['min_de_tritan'], pr_naive['min_dl_star']))
    lines.append('outputs: output/result.json, output/figure1.svg, output/figure1.html, output/plan.json, output/verification.json, naive/naive_bars.svg, demo_report.json')
    print('\n'.join(lines))
    return 0 if report['skill']['ok'] else 1


def build_parser():
    p = argparse.ArgumentParser(prog='vizkit', description='Offline, deterministic research-data visualization toolkit (Python standard library only).')
    sp = p.add_subparsers(dest='cmd')
    q = sp.add_parser('inspect', help='profile case.json inputs and recommend a chart')
    q.add_argument('case')
    q.add_argument('--input-dir')
    q.add_argument('--task-file')
    q.add_argument('--json', action='store_true')
    q = sp.add_parser('plan', help='write a figure plan (chart, encoding, rationale, alternatives)')
    q.add_argument('case')
    q.add_argument('--input-dir')
    q.add_argument('--task-file')
    q.add_argument('--out')
    q.add_argument('--figure-id', default='figure1')
    q.add_argument('--title')
    q.add_argument('--caption')
    q.add_argument('--candidate', type=int, default=0)
    q = sp.add_parser('candidates', help='list every scored chart candidate (index, chart, rule, score, encoding)')
    q.add_argument('case')
    q.add_argument('--input-dir')
    q.add_argument('--task-file')
    q.add_argument('--json', action='store_true')
    q = sp.add_parser('render', help='render SVG + HTML from a plan file')
    q.add_argument('plan')
    q.add_argument('--input-dir')
    q.add_argument('--outdir')
    q = sp.add_parser('verify', help='verify a rendered SVG (and optionally result.json) against the source data')
    q.add_argument('plan')
    q.add_argument('--input-dir')
    q.add_argument('--outdir')
    q.add_argument('--result')
    q.add_argument('--case')
    q.add_argument('--out')
    q = sp.add_parser('run', help='full pipeline: case.json -> charts + result.json')
    q.add_argument('case')
    q.add_argument('--input-dir')
    q.add_argument('--task-file')
    q.add_argument('--outdir')
    q.add_argument('--title')
    q.add_argument('--caption')
    q.add_argument('--figure-id', default='figure1')
    q.add_argument('--candidate', type=int, default=0)
    q = sp.add_parser('demo', help='generate synthetic demo data, run the pipeline and compare with a naive chart')
    q.add_argument('--outdir')
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0
    fn = {'inspect': cmd_inspect, 'plan': cmd_plan, 'candidates': cmd_candidates, 'render': cmd_render, 'verify': cmd_verify, 'run': cmd_run, 'demo': cmd_demo}[args.cmd]
    try:
        return fn(args)
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        print(json.dumps({'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:240])}, ensure_ascii=False, indent=1))
        return 3


if __name__ == '__main__':
    sys.exit(main())
