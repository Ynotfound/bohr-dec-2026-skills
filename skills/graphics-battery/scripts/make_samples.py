#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_samples.py -- Synthetic (fictional) battery test samples and expectations.

All CSV rows, column names, capacities, voltages and JSON requests produced by
this module are fabricated for self-testing.  They are NOT official test data
and carry no physical meaning beyond exercising the plotting rules.

Usage:
  python -B scripts/make_samples.py list
  python -B scripts/make_samples.py write <scenario> <outdir>
  python -B scripts/make_samples.py all <outdir>
  python -B scripts/make_samples.py assets <outdir>

Python API:
  SCENARIO_NAMES
  scenario(name) -> {'csv': str, 'request': dict, 'expected': dict}
  asset_files()  -> {filename: text}
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCENARIO_NAMES = [
    'example',
    'dual_chinese_wide',
    'no_step_current_sign',
    'negative_discharge_mV',
    'partial_missing',
    'charge_base_retention',
]


def _lin(a, b, n):
    if n <= 1:
        return [a]
    return [a + (b - a) * k / float(n - 1) for k in range(n)]


def _csv_escape(text):
    s = str(text)
    if any(ch in s for ch in (',', '"', '\n')):
        return '"' + s.replace('"', '""') + '"'
    return s


def _fmt_cell(key, val, unit_v, unit_i, unit_c):
    if val is None:
        return ''
    if key == 'cycle':
        return str(int(val))
    if key == 'step':
        return str(val)
    if key == 'voltage':
        if unit_v == 'mV':
            return '%.3f' % (val * 1000.0)
        return '%.4f' % val
    if key == 'current':
        if unit_i == 'mA':
            return '%.4f' % (val * 1000.0)
        return '%.6f' % val
    if key in ('cap_charge', 'cap_discharge', 'cap_neutral'):
        if unit_c == 'Ah':
            return '%.8f' % (val / 1000.0)
        return '%.6f' % val
    return str(val)


def _new_row(cycle, step, voltage, current, mode):
    return {'cycle': cycle, 'step': step, 'voltage': voltage, 'current': current,
            'cap_charge': None, 'cap_discharge': None, 'cap_neutral': None}


def _build_items(spec):
    mode = spec['mode']
    labels = spec['step_labels']
    items = []

    def add(cycle, seg, idx, row):
        items.append({'cycle': cycle, 'seg': seg, 'idx': idx, 'row': row, 'ov': {}})

    for cyc in spec['cycles']:
        c = cyc['cycle']
        qcc = float(cyc.get('qcc', 0.0))
        qcv = float(cyc.get('qcv', 0.0))
        qd = float(cyc.get('qd', 0.0))

        if not cyc.get('missing_charge'):
            if cyc.get('charge_single_row'):
                row = _new_row(c, labels['cc_charge'], 3.0, 0.0008, mode)
                if mode == 'dual':
                    row['cap_charge'] = 0.0
                else:
                    row['cap_neutral'] = 0.0
                add(c, 'charge', 0, row)
            else:
                n_cc, n_cv = 5, 4
                for k, v in enumerate(_lin(3.0, 3.8, n_cc)):
                    row = _new_row(c, labels['cc_charge'], v, 0.0008, mode)
                    val = qcc * k / float(n_cc - 1)
                    if mode == 'dual':
                        row['cap_charge'] = val
                    else:
                        row['cap_neutral'] = val
                    add(c, 'charge', k, row)
                for k, (v, cur) in enumerate(zip([3.8] * n_cv, _lin(0.0006, 0.00008, n_cv))):
                    row = _new_row(c, labels['cv_charge'], v, cur, mode)
                    if mode == 'dual':
                        row['cap_charge'] = qcc + qcv * (k + 1) / float(n_cv)
                    else:
                        row['cap_neutral'] = qcv * k / float(n_cv - 1)
                    add(c, 'cv', k, row)
            for k, v in enumerate(_lin(3.8, 3.78, 3)):
                row = _new_row(c, labels['rest'], v, 0.0, mode)
                if mode != 'dual':
                    row['cap_neutral'] = 0.0
                add(c, 'rest1', k, row)

        if not cyc.get('missing_discharge'):
            n_d = 6
            for k, v in enumerate(_lin(3.8, 2.8, n_d)):
                row = _new_row(c, labels['discharge'], v, -0.0008, mode)
                frac = qd * k / float(n_d - 1)
                if mode == 'dual':
                    row['cap_discharge'] = frac
                elif mode == 'single_negative':
                    row['cap_neutral'] = -frac
                else:
                    row['cap_neutral'] = frac
                add(c, 'discharge', k, row)
            for k, v in enumerate(_lin(2.8, 2.85, 3)):
                row = _new_row(c, labels['rest'], v, 0.0, mode)
                if mode != 'dual':
                    row['cap_neutral'] = 0.0
                add(c, 'rest2', k, row)

        if cyc.get('discharge_voltage_blank'):
            for it in items:
                if it['cycle'] == c and it['seg'] == 'discharge':
                    it['row']['voltage'] = None

    for fault in spec.get('faults', []):
        for it in items:
            if (it['cycle'] == fault['cycle'] and it['seg'] == fault['seg']
                    and it['idx'] == fault['idx']):
                it['ov'][fault['key']] = fault['token']
    return items


def _serialize(spec, items):
    cols = spec['columns']
    reverse = {header: key for key, header in spec['colmap'].items()}
    uv = spec.get('unit_voltage', 'V')
    ui = spec.get('unit_current', 'A')
    uc = spec.get('unit_capacity', 'mAh')
    lines = [','.join(_csv_escape(c) for c in cols)]
    for it in items:
        row = it['row']
        ov = it['ov']
        cells = []
        for col in cols:
            key = reverse[col]
            if key in ov:
                cells.append(ov[key])
            else:
                cells.append(_fmt_cell(key, row.get(key), uv, ui, uc))
        lines.append(','.join(_csv_escape(c) for c in cells))
    return '\n'.join(lines) + '\n'


def _expected(spec):
    mass_g = spec['mass_g']
    req = spec['request']
    caps = []
    curve_flags = {}
    for cyc in sorted(spec['cycles'], key=lambda x: x['cycle']):
        c = cyc['cycle']
        qcc = float(cyc.get('qcc', 0.0))
        qcv = float(cyc.get('qcv', 0.0))
        qd = float(cyc.get('qd', 0.0))
        # capacity validity depends on measurable capacity rows only; curve
        # validity additionally requires at least two rows with finite V and x
        cap_charge = None
        cap_discharge = None
        if not cyc.get('missing_charge') and not cyc.get('charge_single_row'):
            cap_charge = (qcc + qcv) / mass_g
        if not cyc.get('missing_discharge'):
            cap_discharge = qd / mass_g
        caps.append([c, cap_charge, cap_discharge])
        chg_curve = cap_charge is not None and not cyc.get('charge_voltage_blank')
        dchg_curve = cap_discharge is not None and not cyc.get('discharge_voltage_blank')
        curve_flags[c] = [bool(chg_curve), bool(dchg_curve)]

    rel_of = req['retention_of']
    base = int(req['retention_base_cycle'])
    idx = 1 if rel_of == 'charge' else 2
    base_cap = None
    for row in caps:
        if row[0] == base:
            base_cap = row[idx]
    retention = []
    if base_cap:
        for row in caps:
            v = row[idx]
            if v:
                retention.append([row[0], v / base_cap * 100.0])
    ce = []
    for row in caps:
        c, chg, dchg = row
        if chg and dchg:
            if req['coulombic_efficiency'] == 'charge/discharge':
                val = chg / dchg * 100.0
            else:
                val = dchg / chg * 100.0
            ce.append([c, val])

    present = {row[0] for row in caps}
    plotted, chg_plot, dchg_plot, skipped = [], [], [], []
    for n in [int(x) for x in req['cycles']]:
        if n not in present:
            skipped.append([n, 'absent_in_data'])
            continue
        cv, dv = curve_flags[n]
        if not (cv or dv):
            skipped.append([n, 'no_valid_half_curve'])
            continue
        plotted.append(n)
        if cv:
            chg_plot.append(n)
        if dv:
            dchg_plot.append(n)

    return {
        'name': spec['name'],
        'mass_g': mass_g,
        'cycles_present': [row[0] for row in caps],
        'caps': caps,
        'retention_points': retention,
        'ce_points': ce,
        'plotted_cycles': plotted,
        'plotted_chg': chg_plot,
        'plotted_dchg': dchg_plot,
        'skipped_cycles': skipped,
        'request': req,
    }


def _spec_common():
    return _scenario_specs()


def _scenario_specs():
    specs = {}

    # 1) shipped example: single capacity column reset per step, CC+CV charge,
    #    rest rows, one cycle with charge only, one requested cycle absent,
    #    a few missing cells (fictional).
    cyc1 = []
    for c in range(1, 7):
        cyc1.append({
            'cycle': c,
            'qcc': 1.03 * (1 - 0.008 * (c - 1)),
            'qcv': 0.05 * (1 - 0.02 * (c - 1)),
            'qd': 1.07 * (1 - 0.011 * (c - 1)),
            'missing_discharge': (c == 4),
        })
    specs['example'] = {
        'name': 'example',
        'mode': 'single_reset',
        'columns': ['Cycle ID', 'Step Type', 'Voltage (V)', 'Current (mA)', 'Capacity (mAh)'],
        'colmap': {'cycle': 'Cycle ID', 'step': 'Step Type', 'voltage': 'Voltage (V)',
                   'current': 'Current (mA)', 'cap_neutral': 'Capacity (mAh)'},
        'unit_voltage': 'V', 'unit_current': 'mA', 'unit_capacity': 'mAh',
        'mass_g': 3.27e-3,
        'step_labels': {'cc_charge': 'CC_Chg', 'cv_charge': 'CV_Chg',
                        'rest': 'Rest', 'discharge': 'CC_DChg'},
        'cycles': cyc1,
        'faults': [
            {'cycle': 2, 'seg': 'charge', 'idx': 1, 'key': 'voltage', 'token': 'NaN'},
            {'cycle': 2, 'seg': 'discharge', 'idx': 2, 'key': 'voltage', 'token': ''},
            {'cycle': 3, 'seg': 'discharge', 'idx': 2, 'key': 'cap_neutral', 'token': '--'},
            {'cycle': 1, 'seg': 'rest1', 'idx': 1, 'key': 'voltage', 'token': '--'},
        ],
        'request': {
            'active_mass': 3.27, 'active_mass_unit': 'mg',
            'cycles': [1, 2, 5, 9],
            'retention_base_cycle': 1,
            'retention_of': 'discharge',
            'coulombic_efficiency': 'discharge/charge',
            'width_cm': 8.3,
        },
    }

    # 2) Chinese headers, full-width brackets, dual capacity columns in Ah,
    #    mV/mA, wide layout, missing charge half on cycle 4, requested 7 absent.
    cyc2 = []
    for c in (1, 2, 3, 4, 5):
        cyc2.append({
            'cycle': c,
            'qcc': 1.60 * (1 - 0.006 * (c - 1)),
            'qcv': 0.10 * (1 - 0.012 * (c - 1)),
            'qd': 1.72 * (1 - 0.004 * (c - 1)),
            'missing_charge': (c == 4),
        })
    specs['dual_chinese_wide'] = {
        'name': 'dual_chinese_wide',
        'mode': 'dual',
        'columns': ['循环号', '工步状态', '电压（mV）', '电流（mA）', '充电容量（Ah）', '放电容量（Ah）'],
        'colmap': {'cycle': '循环号', 'step': '工步状态', 'voltage': '电压（mV）',
                   'current': '电流（mA）', 'cap_charge': '充电容量（Ah）',
                   'cap_discharge': '放电容量（Ah）'},
        'unit_voltage': 'mV', 'unit_current': 'mA', 'unit_capacity': 'Ah',
        'mass_g': 2.5e-3,
        'step_labels': {'cc_charge': '恒流充电', 'cv_charge': '恒压充电',
                        'rest': '静置', 'discharge': '恒流放电'},
        'cycles': cyc2,
        'faults': [],
        'request': {
            'active_mass': 2.5, 'active_mass_unit': 'mg',
            'cycles': [1, 2, 5, 7],
            'retention_base_cycle': 2,
            'retention_of': 'charge',
            'coulombic_efficiency': 'charge/discharge',
            'width_cm': 17.1,
        },
    }

    # 3) no step column: classify by current sign; shuffled column order;
    #    capacity single column reset per step; mass given in g.
    cyc3 = []
    for c in range(1, 5):
        cyc3.append({
            'cycle': c,
            'qcc': 1.30 * (1 - 0.007 * (c - 1)),
            'qcv': 0.07 * (1 - 0.01 * (c - 1)),
            'qd': 1.35 * (1 - 0.009 * (c - 1)),
        })
    specs['no_step_current_sign'] = {
        'name': 'no_step_current_sign',
        'mode': 'single_reset',
        'columns': ['Voltage (V)', 'cycle number', 'Capacity (mAh)', 'Current (A)'],
        'colmap': {'cycle': 'cycle number', 'voltage': 'Voltage (V)',
                   'current': 'Current (A)', 'cap_neutral': 'Capacity (mAh)'},
        'unit_voltage': 'V', 'unit_current': 'A', 'unit_capacity': 'mAh',
        'mass_g': 4.2e-3,
        'step_labels': {'cc_charge': 'CC_Chg', 'cv_charge': 'CV_Chg',
                        'rest': 'Rest', 'discharge': 'CC_DChg'},
        'cycles': cyc3,
        'faults': [],
        'request': {
            'active_mass': 0.0042, 'active_mass_unit': 'g',
            'cycles': [1, 3, 4],
            'retention_base_cycle': 3,
            'retention_of': 'discharge',
            'coulombic_efficiency': 'discharge/charge',
            'width_cm': 8.3,
        },
    }

    # 4) no current column; step labels generic; mV + Ah; discharge capacity
    #    recorded as negative decreasing values in a single column.
    cyc4 = []
    for c in range(1, 5):
        cyc4.append({
            'cycle': c,
            'qcc': 0.92 * (1 - 0.010 * (c - 1)),
            'qcv': 0.04,
            'qd': 0.95 * (1 - 0.012 * (c - 1)),
        })
    specs['negative_discharge_mV'] = {
        'name': 'negative_discharge_mV',
        'mode': 'single_negative',
        'columns': ['Cycle_Index', 'Step Type', 'Voltage (mV)', 'Capacity (Ah)'],
        'colmap': {'cycle': 'Cycle_Index', 'step': 'Step Type', 'voltage': 'Voltage (mV)',
                   'cap_neutral': 'Capacity (Ah)'},
        'unit_voltage': 'mV', 'unit_current': 'A', 'unit_capacity': 'Ah',
        'mass_g': 1.8e-3,
        'step_labels': {'cc_charge': 'Charge', 'cv_charge': 'Charge',
                        'rest': 'Rest', 'discharge': 'Discharge'},
        'cycles': cyc4,
        'faults': [],
        'request': {
            'active_mass': 1.8, 'active_mass_unit': 'mg',
            'cycles': [1, 2, 3, 4],
            'retention_base_cycle': 1,
            'retention_of': 'discharge',
            'coulombic_efficiency': 'discharge/charge',
            'width_cm': 8.3,
        },
    }

    # 5) dual columns in mAh with missing cells, a cycle whose discharge
    #    voltages are all blank (curve skipped, capacity still measured),
    #    and a cycle with only one charge row (charge half invalid).
    specs['partial_missing'] = {
        'name': 'partial_missing',
        'mode': 'dual',
        'columns': ['Cycle_Index', 'Step Type', 'Voltage (V)',
                    'Charge Capacity/mAh', 'Discharge Capacity/mAh'],
        'colmap': {'cycle': 'Cycle_Index', 'step': 'Step Type', 'voltage': 'Voltage (V)',
                   'cap_charge': 'Charge Capacity/mAh', 'cap_discharge': 'Discharge Capacity/mAh'},
        'unit_voltage': 'V', 'unit_current': 'A', 'unit_capacity': 'mAh',
        'mass_g': 4.0e-3,
        'step_labels': {'cc_charge': 'Charge', 'cv_charge': 'Charge',
                        'rest': 'Rest', 'discharge': 'Discharge'},
        'cycles': [
            {'cycle': 1, 'qcc': 1.20, 'qcv': 0.06, 'qd': 1.24},
            {'cycle': 2, 'qcc': 1.19, 'qcv': 0.06, 'qd': 1.23},
            {'cycle': 3, 'qcc': 1.18, 'qcv': 0.06, 'qd': 1.22, 'discharge_voltage_blank': True},
            {'cycle': 5, 'qcc': 0.0, 'qcv': 0.0, 'qd': 1.20, 'charge_single_row': True},
        ],
        'faults': [
            {'cycle': 2, 'seg': 'charge', 'idx': 2, 'key': 'voltage', 'token': ''},
            {'cycle': 2, 'seg': 'cv', 'idx': 1, 'key': 'voltage', 'token': 'nan'},
            {'cycle': 2, 'seg': 'discharge', 'idx': 3, 'key': 'cap_discharge', 'token': '--'},
            {'cycle': 2, 'seg': 'rest1', 'idx': 0, 'key': 'cap_charge', 'token': 'N/A'},
        ],
        'request': {
            'active_mass': 0.004, 'active_mass_unit': 'g',
            'cycles': [1, 2, 3, 5],
            'retention_base_cycle': 1,
            'retention_of': 'discharge',
            'coulombic_efficiency': 'discharge/charge',
            'width_cm': 8.3,
        },
    }

    # 6) retention_of charge, base cycle 2, CE charge/discharge, wide layout,
    #    cycle 4 absent from the data altogether.
    cyc6 = []
    for c in (1, 2, 3, 5):
        cyc6.append({
            'cycle': c,
            'qcc': 2.10 * (1 - 0.005 * (c - 1)),
            'qcv': 0.08,
            'qd': 2.20 * (1 - 0.004 * (c - 1)),
        })
    specs['charge_base_retention'] = {
        'name': 'charge_base_retention',
        'mode': 'dual',
        'columns': ['Cycle', 'Step Type', 'Voltage (V)', 'Current (A)',
                    'Charge Capacity (mAh)', 'Discharge Capacity (mAh)'],
        'colmap': {'cycle': 'Cycle', 'step': 'Step Type', 'voltage': 'Voltage (V)',
                   'current': 'Current (A)', 'cap_charge': 'Charge Capacity (mAh)',
                   'cap_discharge': 'Discharge Capacity (mAh)'},
        'unit_voltage': 'V', 'unit_current': 'A', 'unit_capacity': 'mAh',
        'mass_g': 5.0e-3,
        'step_labels': {'cc_charge': 'CC_Chg', 'cv_charge': 'CV_Chg',
                        'rest': 'Rest', 'discharge': 'CC_DChg'},
        'cycles': cyc6,
        'faults': [],
        'request': {
            'active_mass': 5.0, 'active_mass_unit': 'mg',
            'cycles': [1, 2, 3, 5],
            'retention_base_cycle': 2,
            'retention_of': 'charge',
            'coulombic_efficiency': 'charge/discharge',
            'width_cm': 17.1,
        },
    }
    return specs


_CACHE = {}


def scenario(name):
    if name in _CACHE:
        return _CACHE[name]
    specs = _scenario_specs()
    if name not in specs:
        raise KeyError('unknown scenario: %s (available: %s)' % (name, ', '.join(SCENARIO_NAMES)))
    spec = specs[name]
    items = _build_items(spec)
    result = {
        'csv': _serialize(spec, items),
        'request': spec['request'],
        'expected': _expected(spec),
    }
    _CACHE[name] = result
    return result


ASSET_MAP = [
    ('example', 'example.csv', 'example_request.json'),
    ('dual_chinese_wide', 'example_dual.csv', 'example_dual_request.json'),
]


def asset_files():
    files = {}
    for name, csv_name, req_name in ASSET_MAP:
        data = scenario(name)
        files[csv_name] = data['csv']
        files[req_name] = json.dumps(data['request'], ensure_ascii=False, indent=2) + '\n'
    return files


def _write(outdir, filename, text):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    (out / filename).write_text(text, encoding='utf-8', newline='\n')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] == 'list':
        print('\n'.join(SCENARIO_NAMES))
        return 0
    if argv[0] == 'write' and len(argv) == 3:
        name, outdir = argv[1], argv[2]
        data = scenario(name)
        _write(outdir, name + '.csv', data['csv'])
        _write(outdir, name + '_request.json',
               json.dumps(data['request'], ensure_ascii=False, indent=2) + '\n')
        _write(outdir, name + '_expected.json',
               json.dumps(data['expected'], ensure_ascii=False, indent=2) + '\n')
        print('wrote %s -> %s' % (name, outdir))
        return 0
    if argv[0] == 'all' and len(argv) == 2:
        for name in SCENARIO_NAMES:
            main(['write', name, argv[1]])
        return 0
    if argv[0] == 'assets' and len(argv) == 2:
        files = asset_files()
        for filename, text in files.items():
            _write(argv[1], filename, text)
        print('wrote assets: ' + ', '.join(sorted(files)))
        return 0
    print('usage: make_samples.py list|write <scenario> <outdir>|all <outdir>|assets <outdir>',
          file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
