#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""demo_bench.py -- Self-test benchmark: plot_cycles vs a naive baseline.

Runs plot_cycles.py as the evaluator would (separate process per case, twice
for determinism) on all synthetic scenarios from make_samples.py, verifies
each output with verify_figure.py, and scores item-level accuracy against a
deliberately naive baseline script.  All data are fabricated; numbers are not
an official score.

Usage:
  python -B scripts/demo_bench.py [--json report.json]
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import make_samples  # noqa: E402
import verify_figure as vf  # noqa: E402

NOTE = '自造样例，不代表官方评分'


def _sha256(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


# --------------------------------------------------------------------------
# item definitions and scoring
# --------------------------------------------------------------------------
def build_items(expected, request):
    items = {}
    caps = {row[0]: (row[1], row[2]) for row in expected['caps']}
    for cyc in caps:
        items['cap-charge-%d' % cyc] = ('capacity', caps[cyc][0])
        items['cap-discharge-%d' % cyc] = ('capacity', caps[cyc][1])
    ret = {pt[0]: pt[1] for pt in expected['retention_points']}
    ce = {pt[0]: pt[1] for pt in expected['ce_points']}
    for cyc in caps:
        items['retention-%d' % cyc] = ('retention', ret.get(cyc))
        items['ce-%d' % cyc] = ('ce', ce.get(cyc))
    plotted = set(expected['plotted_cycles'])
    chg = set(expected['plotted_chg'])
    dchg = set(expected['plotted_dchg'])
    for n in request['cycles']:
        items['curve-chg-%d' % n] = ('curves', n in chg)
        items['curve-dchg-%d' % n] = ('curves', n in dchg)
        items['label-%d' % n] = ('labels', n in plotted)
    return items


def _values_match(cat, exp, got):
    if isinstance(exp, bool):
        return isinstance(got, bool) and got == exp
    if exp is None:
        return got is None
    if not isinstance(got, (int, float)) or isinstance(got, bool):
        return False
    if cat == 'capacity':
        tol = max(0.5, 0.004 * abs(exp))
    else:
        tol = 0.2
    return abs(got - exp) <= tol


def score_predictions(pred, items):
    passed = 0
    detail = {}
    for key, (cat, exp) in items.items():
        got = pred.get(key) if isinstance(pred, dict) else None
        ok = _values_match(cat, exp, got)
        if ok:
            passed += 1
        total, good = detail.get(cat, (0, 0))
        detail[cat] = (total + 1, good + (1 if ok else 0))
    return passed, len(items), detail


def ours_predict(metrics, request):
    pred = {}
    for row in metrics.get('cycle_metrics', []):
        c = row['cycle']
        pred['cap-charge-%d' % c] = row.get('charge_capacity_mAh_g')
        pred['cap-discharge-%d' % c] = row.get('discharge_capacity_mAh_g')
    ret = {p['cycle']: p['value'] for p in (metrics.get('retention') or {}).get('points', [])}
    ce = {p['cycle']: p['value']
          for p in (metrics.get('coulombic_efficiency') or {}).get('points', [])}
    for row in metrics.get('cycle_metrics', []):
        c = row['cycle']
        pred['retention-%d' % c] = ret.get(c)
        pred['ce-%d' % c] = ce.get(c)
    plotted = set((metrics.get('plotted') or {}).get('cycles', []))
    chg = set((metrics.get('plotted') or {}).get('chg', []))
    dchg = set((metrics.get('plotted') or {}).get('dchg', []))
    for n in request['cycles']:
        pred['curve-chg-%d' % n] = n in chg
        pred['curve-dchg-%d' % n] = n in dchg
        pred['label-%d' % n] = n in plotted
    return pred


# --------------------------------------------------------------------------
# naive baseline (deliberately simplistic typical attempt)
# --------------------------------------------------------------------------
_CYCLE_NAMES = {'cycle id', 'cycle_index', 'cycle', 'cycle index', 'cycle number', '循环号', '循环'}
_STEP_NAMES = {'step type', '工步状态'}
_CURRENT_HINTS = ('current', '电流')


def _num(text):
    try:
        v = float(str(text).strip().replace(',', ''))
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    return v


def naive_predict(csv_text, request):
    rows = list(csv.reader(io.StringIO(csv_text)))
    if len(rows) < 2:
        return {}
    header = [h.strip() for h in rows[0]]
    data = rows[1:]

    def find(names=None, hints=()):
        for i, h in enumerate(header):
            low = h.strip().lower()
            if names is not None and low in names:
                return i
        for i, h in enumerate(header):
            low = h.lower()
            if any(hint in low for hint in hints):
                return i
        return None

    cycle_idx = find(_CYCLE_NAMES)
    step_idx = find(_STEP_NAMES)
    cur_idx = find(hints=_CURRENT_HINTS)
    cap_idxs = [i for i, h in enumerate(header)
                if 'capacity' in h.lower() or '容量' in h]
    if cycle_idx is None or not cap_idxs:
        return {}
    cap_idx = cap_idxs[-1]  # naive: last capacity column
    mass = _num(request.get('active_mass', 1.0)) or 1.0  # naive: ignores unit

    recs = {}
    for row in data:
        if cycle_idx >= len(row):
            continue
        cyc = _num(row[cycle_idx])
        if cyc is None:
            continue
        cyc = int(round(cyc))
        label = row[step_idx] if step_idx is not None and step_idx < len(row) else ''
        kind = None
        low = label.lower()
        if any(tok in low for tok in ('rest', '静置', 'rest')):
            kind = 'rest'
        elif 'disch' in low or '放' in label:
            kind = 'discharge'
        elif 'charg' in low or '充' in label:
            kind = 'charge'
        if kind is None:
            cur = _num(row[cur_idx]) if cur_idx is not None and cur_idx < len(row) else None
            if cur is None:
                kind = 'charge'
            elif cur < 0:
                kind = 'discharge'
            elif cur > 0:
                kind = 'charge'
            else:
                kind = 'rest'
        if kind == 'rest':
            continue
        val = _num(row[cap_idx]) if cap_idx < len(row) else None
        if val is None:
            continue
        rec = recs.setdefault(cyc, {'charge': [], 'discharge': []})
        rec[kind].append(abs(val))

    caps = {}
    for cyc, rec in recs.items():
        chg = max(rec['charge']) if rec['charge'] else None
        dchg = max(rec['discharge']) if rec['discharge'] else None
        caps[cyc] = [chg / mass if chg is not None else None,
                     dchg / mass if dchg is not None else None]

    pred = {}
    for cyc, (chg, dchg) in caps.items():
        pred['cap-charge-%d' % cyc] = chg
        pred['cap-discharge-%d' % cyc] = dchg
    base = int(request.get('retention_base_cycle', 1))
    base_d = caps.get(base, [None, None])[1]
    for cyc, (chg, dchg) in caps.items():
        if base_d:
            pred['retention-%d' % cyc] = dchg / base_d * 100.0 if dchg else None
        else:
            pred['retention-%d' % cyc] = None
        if chg and dchg:
            pred['ce-%d' % cyc] = dchg / chg * 100.0
        else:
            pred['ce-%d' % cyc] = None
    first3 = set(sorted(recs.keys())[:3])
    for n in request['cycles']:
        pred['curve-chg-%d' % n] = n in first3
        pred['curve-dchg-%d' % n] = n in first3
        pred['label-%d' % n] = n in first3
    return pred


# --------------------------------------------------------------------------
# runner
# --------------------------------------------------------------------------
def _run_case(name, script, tmpdir):
    data = make_samples.scenario(name)
    case_dir = tmpdir / name
    case_dir.mkdir(parents=True, exist_ok=True)
    csv_path = case_dir / (name + '.csv')
    req_path = case_dir / (name + '_request.json')
    csv_path.write_text(data['csv'], encoding='utf-8', newline='\n')
    req_path.write_text(json.dumps(data['request'], ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8', newline='\n')
    out1 = case_dir / 'run1'
    out2 = case_dir / 'run2'
    out1.mkdir(exist_ok=True)
    out2.mkdir(exist_ok=True)
    env = os.environ.copy()
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    cmd_base = [sys.executable, '-B', '-X', 'utf8', str(script), str(csv_path), str(req_path)]

    t0 = time.perf_counter()
    p1 = subprocess.run(cmd_base + [str(out1)], cwd=str(case_dir), env=env,
                        capture_output=True, text=True, encoding='utf-8', timeout=120)
    t1 = time.perf_counter()
    p2 = subprocess.run(cmd_base + [str(out2)], cwd=str(case_dir), env=env,
                        capture_output=True, text=True, encoding='utf-8', timeout=120)
    elapsed = t1 - t0

    deterministic = False
    verify_ok = False
    checks = 0
    failures = []
    renderer = None
    metrics = None
    if p1.returncode == 0 and p2.returncode == 0:
        try:
            deterministic = (_sha256(out1 / 'figure.svg') == _sha256(out2 / 'figure.svg')
                             and _sha256(out1 / 'metrics.json') == _sha256(out2 / 'metrics.json'))
        except OSError:
            deterministic = False
        metrics_path = out1 / 'metrics.json'
        if metrics_path.is_file():
            metrics = json.loads(metrics_path.read_text(encoding='utf-8'))
            renderer = metrics.get('renderer')
        report = vf.verify_figure(out1, data['expected'])
        verify_ok = report['ok']
        checks = report['checks']
        failures = report['failures']
    else:
        failures = ['exit codes %s/%s stderr=%s'
                    % (p1.returncode, p2.returncode, (p1.stderr or '')[-200:])]

    items = build_items(data['expected'], data['request'])
    ours_pred = ours_predict(metrics, data['request']) if metrics else {}
    ours_pass, total, ours_cat = score_predictions(ours_pred, items)
    naive_start = time.perf_counter()
    naive_pred = naive_predict(data['csv'], data['request'])
    naive_time = time.perf_counter() - naive_start
    naive_pass, _, naive_cat = score_predictions(naive_pred, items)

    return {
        'name': name,
        'items_total': total,
        'ours_passed': ours_pass,
        'naive_passed': naive_pass,
        'time_s': elapsed,
        'naive_time_s': naive_time,
        'renderer': renderer,
        'deterministic': deterministic,
        'verify_ok': verify_ok,
        'checks': checks,
        'failures': failures,
        'categories': {
            cat: {'total': ours_cat[cat][0], 'ours': ours_cat[cat][1],
                  'naive': naive_cat.get(cat, (0, 0))[1]}
            for cat in sorted(ours_cat)
        },
    }


def run_bench(script=None, workdir=None):
    script = Path(script) if script else SKILL_ROOT / 'plot_cycles.py'
    if workdir is not None:
        tmpdir = Path(workdir)
        tmpdir.mkdir(parents=True, exist_ok=True)
        cleanup = False
    else:
        tmpdir = Path(tempfile.mkdtemp(prefix='gb-demo-'))
        cleanup = True
    try:
        scenarios = [_run_case(name, script, tmpdir) for name in make_samples.SCENARIO_NAMES]
    finally:
        if cleanup:
            shutil.rmtree(tmpdir, ignore_errors=True)

    totals = {
        'cases': len(scenarios),
        'items_total': sum(s['items_total'] for s in scenarios),
        'ours_passed': sum(s['ours_passed'] for s in scenarios),
        'naive_passed': sum(s['naive_passed'] for s in scenarios),
        'checks_total': sum(s['checks'] for s in scenarios),
        'verify_failures': sum(len(s['failures']) for s in scenarios),
        'deterministic_cases': sum(1 for s in scenarios if s['deterministic']),
        'renderers': sorted({s['renderer'] for s in scenarios if s['renderer']}),
    }
    totals['ours_accuracy'] = round(totals['ours_passed'] / totals['items_total'], 4)
    totals['naive_accuracy'] = round(totals['naive_passed'] / totals['items_total'], 4)
    times = [s['time_s'] for s in scenarios]
    totals['timing_s'] = {
        'mean': round(statistics.mean(times), 3),
        'median': round(statistics.median(times), 3),
        'max': round(max(times), 3),
        'min': round(min(times), 3),
    }
    cat_totals = {}
    for s in scenarios:
        for cat, row in s['categories'].items():
            acc = cat_totals.setdefault(cat, {'total': 0, 'ours': 0, 'naive': 0})
            acc['total'] += row['total']
            acc['ours'] += row['ours']
            acc['naive'] += row['naive']
    totals['categories'] = {
        cat: {'total': row['total'], 'ours': row['ours'], 'naive': row['naive'],
              'naive_accuracy': round(row['naive'] / row['total'], 4) if row['total'] else 0.0}
        for cat, row in sorted(cat_totals.items())
    }
    return {'note': NOTE, 'scenarios': scenarios, 'totals': totals}


def _print_summary(report):
    t = report['totals']
    print('demo_bench (%s)' % report['note'])
    print('cases=%d renderers=%s verify_failures=%d deterministic=%d/%d checks_total=%d'
          % (t['cases'], ','.join(t['renderers']), t['verify_failures'],
             t['deterministic_cases'], t['cases'], t['checks_total']))
    print('items_total=%d ours=%d (acc=%.4f) naive=%d (acc=%.4f)'
          % (t['items_total'], t['ours_passed'], t['ours_accuracy'],
             t['naive_passed'], t['naive_accuracy']))
    print('timing_s mean=%.3f median=%.3f min=%.3f max=%.3f'
          % (t['timing_s']['mean'], t['timing_s']['median'],
             t['timing_s']['min'], t['timing_s']['max']))
    for cat, row in t['categories'].items():
        print('  %-8s total=%d ours=%d naive=%d naive_acc=%.4f'
              % (cat, row['total'], row['ours'], row['naive'], row['naive_accuracy']))
    for s in report['scenarios']:
        print('  %-24s items=%d ours=%d naive=%d time=%.3fs verify=%s det=%s'
              % (s['name'], s['items_total'], s['ours_passed'], s['naive_passed'],
                 s['time_s'], 'ok' if s['verify_ok'] else 'FAIL', s['deterministic']))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    json_path = None
    workdir = None
    i = 0
    while i < len(argv):
        if argv[i] == '--json' and i + 1 < len(argv):
            json_path = argv[i + 1]
            i += 2
        elif argv[i] == '--workdir' and i + 1 < len(argv):
            workdir = argv[i + 1]
            i += 2
        else:
            print('usage: demo_bench.py [--json report.json] [--workdir dir]', file=sys.stderr)
            return 2
    report = run_bench(workdir=workdir)
    if json_path:
        Path(json_path).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                                   encoding='utf-8', newline='\n')
    _print_summary(report)
    ok = (report['totals']['verify_failures'] == 0
          and report['totals']['ours_passed'] == report['totals']['items_total']
          and report['totals']['deterministic_cases'] == report['totals']['cases'])
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
