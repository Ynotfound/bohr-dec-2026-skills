#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plot_cycles.py -- Battery charge/discharge and cycling performance figure builder.

Evaluator entry point (challenge-c855eb23):
    python -X utf8 plot_cycles.py <data.csv> <request.json> <output_dir>

Writes <output_dir>/figure.svg (required), optional figure.png preview and
<output_dir>/metrics.json (audit summary).  The numeric core is pure Python
standard library; the figure is drawn with the preinstalled matplotlib when
available, otherwise with a bundled standard-library SVG fallback renderer
(same gid / text contract).  Fully deterministic: no random numbers, stable
column handling, fixed palette and fixed SVG hash salt.

Exit codes: 0 success (possibly with warnings -> metrics status "partial"),
2 unreadable / unusable input.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

VERSION = '1.0.0'
NAN = float('nan')
MISSING = float('nan')

PALETTE = ['#1f77b4', '#d62728', '#2ca02c', '#9467bd', '#ff7f0e',
           '#17becf', '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22']
RETENTION_COLOR = '#1f4e79'
CE_COLOR = '#a93226'
REF_COLOR = '#8a8a8a'

FONT_FAMILY = "'Arial', 'DejaVu Sans', 'Liberation Sans', sans-serif"

NA_TOKENS = {'', 'nan', 'na', 'n/a', '#n/a', 'null', 'none', '--', '-', '\u2014',
             '/', 'nil', 'missing', '?', 'inf', '-inf', 'infinity'}

STEP_REST_KEYS = ('rest', '静置', '搁置', 'pause', 'ocv', 'opencircuit', '开路',
                  '休止', 'standby', 'relax', 'idle', 'sleep')
STEP_DIS_KEYS = ('discharg', 'dischg', 'dchg', '放电')
STEP_CHG_KEYS = ('charg', 'chg', '充电')

UNIT_ALIASES = {
    'v': 'V', 'volt': 'V', 'volts': 'V',
    'mv': 'mV', 'mvolt': 'mV',
    'uv': 'uV',
    'a': 'A', 'amp': 'A', 'amps': 'A', 'ampere': 'A', 'amperes': 'A',
    'ma': 'mA', 'ua': 'uA',
    'ah': 'Ah', 'a.h': 'Ah', 'a*h': 'Ah',
    'mah': 'mAh', 'ma.h': 'mAh', 'ma*h': 'mAh',
    'uah': 'uAh', 'ua.h': 'uAh',
    'wh': 'Wh', 'mwh': 'mWh', 'kwh': 'kWh',
    's': 's', 'sec': 's', 'second': 's', 'seconds': 's',
    'min': 'min', 'mins': 'min', 'minute': 'min', 'minutes': 'min',
    'h': 'h', 'hr': 'h', 'hrs': 'h', 'hour': 'h', 'hours': 'h',
    'mah/g': 'mAh/g', 'ah/g': 'Ah/g',
}

VOLTAGE_SCALE = {'V': 1.0, 'mV': 1e-3, 'uV': 1e-6}
CURRENT_SCALE = {'A': 1.0, 'mA': 1e-3, 'uA': 1e-6}
CAPACITY_SCALE_MAH = {'mAh': 1.0, 'Ah': 1000.0, 'uAh': 1e-3}
MASS_SCALE_G = {'g': 1.0, 'mg': 1e-3, 'ug': 1e-6, 'kg': 1e3}
UNIT_ROLE_FALLBACK = {
    'V': 'voltage', 'mV': 'voltage', 'uV': 'voltage',
    'A': 'current', 'mA': 'current', 'uA': 'current',
    'Ah': 'capacity', 'mAh': 'capacity', 'uAh': 'capacity',
    'mAh/g': 'capacity', 'Ah/g': 'capacity',
    's': 'time', 'min': 'time', 'h': 'time',
}


class InputError(Exception):
    """Unrecoverable input problem (reported as exit code 2)."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _r4(v, nd=4):
    if v is None or not _finite(v):
        return None
    return round(float(v), nd)


def _compact_name(name):
    s = name.strip().lower()
    s = s.replace('（', '(').replace('）', ')').replace('［', '[').replace('］', ']')
    s = re.sub(r'[\s_\-./()\[\]{}]+', '', s)
    return s


def _compact_label(label):
    s = str(label).strip().lower()
    s = s.replace('（', '(').replace('）', ')')
    s = re.sub(r'[\s_\-./:：()\[\]]+', '', s)
    return s


# --------------------------------------------------------------------------
# header parsing: units and roles
# --------------------------------------------------------------------------

_BRACKET_RE = re.compile(r'[\(\[\{]([^\(\)\[\]\{\}]+)[\)\]\}]')


def normalize_unit(u):
    if u is None:
        return None
    t = str(u).strip().lower()
    for a, b in (('（', '('), ('）', ')'), ('·', '.'), ('・', '.'), ('⋅', '.'),
                 ('µ', 'u'), ('μ', 'u'), ('⁻', '-'), ('−', '-'), ('^', '')):
        t = t.replace(a, b)
    t = re.sub(r'\s*/\s*', '/', t)
    t = re.sub(r'\s+', '', t)
    t = re.sub(r'[\(\)\[\]\{\}]', '', t)
    if t in UNIT_ALIASES:
        return UNIT_ALIASES[t]
    t2 = t.replace('⁻', '-').replace('−', '-')
    if t2 in UNIT_ALIASES:
        return UNIT_ALIASES[t2]
    return None


def _specific_unit(name):
    low = str(name).lower()
    for a, b in (('（', '('), ('）', ')'), ('·', '.'), ('⁻¹', '-1'), ('−1', '-1'),
                 ('^', ''), ('µ', 'u'), ('μ', 'u')):
        low = low.replace(a, b)
    comp = re.sub(r'[\s_()\[\]{}]+', '', low)
    if re.search(r'(mah|ah)(/|\.|)g(-1|1)?$', comp):
        return 'mAh/g' if 'mah' in comp else 'Ah/g'
    return None


def extract_unit(name):
    s = str(name).strip()
    s = s.replace('（', '(').replace('）', ')').replace('［', '[').replace('］', ']')
    spec = _specific_unit(s)
    if spec:
        return spec
    for m in _BRACKET_RE.finditer(s):
        u = normalize_unit(m.group(1))
        if u:
            return u
    for pat in (r'/\s*([A-Za-zµμ]+(?:[.*]?[A-Za-z]+)*)\s*$',
                r'_([A-Za-zµμ]+(?:[.*]?[A-Za-z]+)*)\s*$',
                r'\s+([A-Za-zµμ]+(?:[.*]?[A-Za-z]+)*)\s*$'):
        m = re.search(pat, s)
        if m:
            u = normalize_unit(m.group(1))
            if u:
                return u
    return None


def role_of(name):
    h = str(name).strip().lower()
    h = h.replace('（', '(').replace('）', ')').replace('［', '[').replace('］', ']')
    hn = re.sub(r'[\s_\-./()\[\]{}:：]+', '', h)
    if not hn:
        return 'other'
    toks = [x for x in re.split(r'[\s_\-./()\[\]{}:：]+', h) if x]
    core = re.sub(r'[\(\[][^\)\]]*[\)\]]', ' ', h)
    core = re.sub(r'/[a-zµμ]+$', ' ', core)
    hc = re.sub(r'[\s_\-./()\[\]{}:：]+', '', core)
    if ('time' in hn or '时间' in hn or hc in ('t', 'elapsed', 'timestamp')
            or hn in ('t', 'elapsed', 'timestamp', 's', 'sec', 'second', 'seconds',
                      'min', 'mins', 'minute', 'minutes', 'h', 'hr', 'hrs',
                      'hour', 'hours')):
        return 'time'
    if (('step' in hn and any(k in hn for k in ('type', 'state', 'status', 'mode', 'name')))
            or hn == 'step' or hn == 'state'
            or ('工步' in hn and not any(k in hn for k in ('序号', '编号', 'index', 'number', '时间', 'time')))
            or hn == '状态'):
        return 'step'
    if ('cycle' in hn and 'step' not in hn) or '循环' in hn or '圈号' in hn:
        if any(k in hn for k in ('half', '半')):
            return 'other'
        return 'cycle'
    if ('voltage' in hn or '电压' in hn or 'potential' in hn or '电位' in hn
            or hn in ('v', 'volt', 'ewe', 'emf') or hc in ('v', 'volt', 'ewe', 'emf')):
        return 'voltage'
    if ('current' in hn or '电流' in hn or hn == 'i' or hc == 'i'
            or re.match(r'^i(a|ma|ua|amp|amps)$', hn)
            or re.match(r'^i(a|ma|ua|amp|amps)$', hc)):
        return 'current'
    if ('capacity' in hn or '容量' in hn or 'capacity' in hc
            or 'cap' in toks or 'cap' in hc or 'q' in toks or hc == 'q'
            or re.match(r'^q(charge|discharge|chg|dchg|dischg|cap)', hc)
            or re.match(r'^q(charge|discharge|chg|dchg|dischg)$', hn)
            or hn.startswith('q(') or hn.startswith('q/')):
        return 'capacity'
    return 'other'


def capacity_direction(name):
    hn = _compact_name(name)
    if any(k in hn for k in ('discharg', 'dischg', 'dchg', '放电')):
        return 'discharge'
    if any(k in hn for k in ('charg', 'chg', '充电')):
        return 'charge'
    return 'neutral'


def classify_columns(header):
    columns = {'cycle': [], 'step': [], 'voltage': [], 'current': [], 'time': [],
               'cap_charge': [], 'cap_discharge': [], 'cap_neutral': []}
    info = {}
    for i, raw in enumerate(header):
        name = str(raw).strip()
        role = role_of(name)
        unit = extract_unit(name)
        if role == 'other' and unit in UNIT_ROLE_FALLBACK:
            role = UNIT_ROLE_FALLBACK[unit]
        entry = {'index': i, 'name': name, 'role': role, 'unit': unit,
                 'specific': bool(re.search(r'(?i)specific|比容量', name))
                             or unit in ('mAh/g', 'Ah/g')}
        if role == 'capacity':
            direction = capacity_direction(name)
            entry['direction'] = direction
            columns['cap_' + direction].append(i)
        elif role in columns:
            columns[role].append(i)
        info[i] = entry
    return columns, info


# --------------------------------------------------------------------------
# CSV / number parsing
# --------------------------------------------------------------------------

def decode_bytes(raw):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')


def read_csv_table(path):
    raw = Path(path).read_bytes()
    text = decode_bytes(raw)
    text = text.replace('\r\n', '\n').replace('\r', '\n').lstrip('\ufeff')
    lines = [ln for ln in text.split('\n') if ln.strip()]
    if not lines:
        return [], []
    first = lines[0]
    counts = {d: first.count(d) for d in (',', ';', '\t')}
    best = max(counts, key=lambda d: counts[d])
    delim = best if counts[best] > 0 else ','
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    header = None
    rows = []
    for row in reader:
        if not row:
            continue
        if all(not (c or '').strip() for c in row):
            continue
        if header is None:
            header = [(c or '').strip() for c in row]
            while header and header[-1] == '' and len(header) > 1:
                header.pop()
            continue
        cells = [(c if c is not None else '').strip() for c in row]
        if len(cells) < len(header):
            cells += [''] * (len(header) - len(cells))
        elif len(cells) > len(header):
            cells = cells[:len(header)]
        rows.append(cells)
    if header is None:
        header = []
    return header, rows


_NUM_RE = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


def parse_num(s):
    if s is None:
        return NAN
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s) if math.isfinite(float(s)) else NAN
    t = str(s).strip()
    if not t:
        return NAN
    t = (t.replace('\u2212', '-').replace('−', '-').replace('－', '-')
          .replace('\u00a0', ' ').replace(',', '').strip())
    if t.lower() in NA_TOKENS:
        return NAN
    try:
        v = float(t)
        return v if math.isfinite(v) else NAN
    except ValueError:
        pass
    m = _NUM_RE.search(t)
    if m:
        try:
            v = float(m.group(0))
            return v if math.isfinite(v) else NAN
        except ValueError:
            return NAN
    return NAN


def _column_numbers(rows, idx):
    return [parse_num(r[idx]) if idx < len(r) else NAN for r in rows]


def _pick_numeric_column(cands, rows):
    best_idx = None
    best_arr = None
    best_frac = -1.0
    for idx in cands:
        arr = _column_numbers(rows, idx)
        if not rows:
            return idx, arr
        frac = sum(1 for v in arr if _finite(v)) / float(len(rows))
        if frac > best_frac + 1e-12:
            best_frac = frac
            best_idx = idx
            best_arr = arr
    return best_idx, best_arr


# --------------------------------------------------------------------------
# step classification and capacity accumulation
# --------------------------------------------------------------------------

def classify_step_label(label):
    if label is None:
        return None
    raw = str(label).strip()
    if not raw or raw.lower() in NA_TOKENS:
        return None
    h = _compact_label(raw)
    if not h:
        return None
    if any(k in h for k in STEP_REST_KEYS):
        return 'rest'
    if any(k in h for k in STEP_DIS_KEYS):
        return 'discharge'
    if any(k in h for k in STEP_CHG_KEYS):
        return 'charge'
    return None


def classify_step(label, current, cur_tol):
    kind = classify_step_label(label)
    if kind is not None:
        return kind
    if _finite(current) and _finite(cur_tol):
        if abs(current) <= cur_tol:
            return 'rest'
        return 'charge' if current > 0 else 'discharge'
    return None


def accumulate_capacity(values, labels=None):
    """Convert raw capacity readings of one half-cycle into cumulative specific
    capacity starting at 0 (mAh/g after caller conversion).

    Handles:
      * single capacity column resetting at every step (CC then CV blocks are
        concatenated continuously from 0; every reset block is measured from 0);
      * single column accumulating across steps (no reset);
      * dual columns (already cumulative per cycle, reset at cycle start);
      * negative accumulation (discharge recorded as decreasing values).

    Missing values yield NaN entries; a new block starts on a step-label change
    or when the accumulation drops below half of the block peak (a real reset,
    small backward noise stays in the same block).
    """
    n = len(values)
    xs = [NAN] * n
    if labels is None or len(labels) < n:
        labels = list(labels or []) + [None] * (n - len(labels or []))
    blocks = []
    cur = None
    for i in range(n):
        v = values[i]
        if not _finite(v):
            continue
        if cur is None:
            cur = {'idx': [i], 'first': v, 's': 0.0, 'label': labels[i],
                   'peak': abs(v)}
            continue
        prev = values[cur['idx'][-1]]
        lbl = labels[i]
        lbl_a = '' if cur['label'] is None else str(cur['label']).strip()
        lbl_b = '' if lbl is None else str(lbl).strip()
        lbl_changed = bool(lbl_a and lbl_b and lbl_a != lbl_b)
        scale = max(1.0, abs(v), abs(prev), abs(cur['first']))
        tol = 1e-9 * scale
        delta = v - cur['first']
        if cur['s'] == 0.0 and abs(delta) > tol:
            cur['s'] = 1.0 if delta > 0 else -1.0
        drop = cur['s'] * (prev - v)
        backward = (cur['s'] != 0.0
                    and drop > max(tol, 0.25 * cur['peak'])
                    and abs(v) < 0.5 * cur['peak'])
        if lbl_changed or backward:
            blocks.append(cur)
            cur = {'idx': [i], 'first': v, 's': 0.0, 'label': lbl,
                   'peak': abs(v)}
        else:
            cur['idx'].append(i)
            if abs(v) > cur['peak']:
                cur['peak'] = abs(v)
            if lbl is not None:
                cur['label'] = lbl
    if cur is not None:
        blocks.append(cur)

    prev_end_x = 0.0
    prev_end_cap = None
    prev_dir = 0.0
    for b in blocks:
        vals = [values[j] for j in b['idx']]
        first = vals[0]
        last = vals[-1]
        if prev_end_cap is None:
            base = 0.0
        else:
            scale = max(1.0, abs(first), abs(prev_end_cap))
            tol = 1e-9 * scale
            jump = first - prev_end_cap
            d = prev_dir if prev_dir != 0.0 else b['s']
            if d != 0.0:
                is_reset = (d * jump < -tol
                            and abs(jump) > 0.25 * abs(prev_end_cap))
            else:
                is_reset = (abs(jump) > tol
                            and abs(first) <= 0.5 * abs(prev_end_cap))
            base = 0.0 if is_reset else prev_end_cap
        x_block = []
        for v in vals:
            xv = prev_end_x + abs(v - base)
            if x_block and xv < x_block[-1]:
                xv = x_block[-1]
            x_block.append(xv)
        for j, xv in zip(b['idx'], x_block):
            xs[j] = xv
        prev_end_x = x_block[-1]
        prev_end_cap = last
        prev_dir = 1.0 if last > first else (-1.0 if last < first else (b['s'] or 0.0))
    return xs


def integrate_current(indices, time_arr, current_arr):
    xs = [NAN] * len(indices)
    total = 0.0
    prev_t = None
    for k, i in enumerate(indices):
        t = time_arr[i]
        cur = current_arr[i]
        if not (_finite(t) and _finite(cur)):
            continue
        if prev_t is not None:
            dt = t - prev_t
            if dt > 0:
                total += abs(cur) * dt / 3.6
        prev_t = t
        xs[k] = total
    return xs


# --------------------------------------------------------------------------
# request normalisation
# --------------------------------------------------------------------------

def normalize_request(req):
    warnings = []
    if not isinstance(req, dict):
        raise InputError('要求 JSON 必须是一个对象')
    mass_raw = req.get('active_mass')
    mass = parse_num(mass_raw)
    if not _finite(mass) or mass <= 0:
        raise InputError('active_mass 缺失或不是正数: %r' % (mass_raw,))
    unit_raw = req.get('active_mass_unit')
    unit = '' if unit_raw is None else str(unit_raw).strip().lower()
    if unit in ('mg', 'milligram', '毫克'):
        mass_g = mass * 1e-3
    elif unit in ('g', 'gram', '克'):
        mass_g = mass
    elif unit in ('ug', 'µg', 'μg', '微克'):
        mass_g = mass * 1e-6
    elif unit in ('kg', '千克'):
        mass_g = mass * 1e3
    elif unit == '':
        mass_g = mass * 1e-3
        warnings.append('active_mass_unit 未给出，按 mg 处理')
    else:
        raise InputError('不支持的 active_mass_unit: %s' % str(unit_raw))

    cycles_raw = req.get('cycles')
    if cycles_raw is None:
        cycles = None
        warnings.append('cycles 未给出，默认绘制数据中最早与最晚的圈')
    else:
        if not isinstance(cycles_raw, list):
            raise InputError('cycles 必须是整数列表')
        cycles = []
        seen = set()
        for item in cycles_raw:
            if isinstance(item, bool):
                raise InputError('cycles 含非法项: %r' % (item,))
            v = parse_num(item)
            if not _finite(v):
                raise InputError('cycles 含非数字项: %r' % (item,))
            n = int(round(v))
            if n not in seen:
                seen.add(n)
                cycles.append(n)

    base_raw = req.get('retention_base_cycle', 1)
    base_v = parse_num(base_raw)
    if not _finite(base_v):
        warnings.append('retention_base_cycle 无效，按 1 处理')
        base_cycle = 1
    else:
        base_cycle = int(round(base_v))

    of_raw = req.get('retention_of', 'discharge')
    of = str(of_raw).strip().lower()
    if of in ('discharge', '放电', 'dis', 'dchg', 'discharge_capacity'):
        retention_of = 'discharge'
    elif of in ('charge', '充电', 'chg', 'charge_capacity'):
        retention_of = 'charge'
    else:
        warnings.append('retention_of 未识别（%s），按 discharge 处理' % of_raw)
        retention_of = 'discharge'

    ce_raw = req.get('coulombic_efficiency', 'discharge/charge')
    ce = str(ce_raw).strip().lower().replace(' ', '').replace('／', '/').replace('(', '').replace(')', '')
    if ce in ('charge/discharge', '充电/放电'):
        ce_def = 'charge/discharge'
    elif ce in ('discharge/charge', '放电/充电'):
        ce_def = 'discharge/charge'
    elif ce.startswith('charge'):
        ce_def = 'charge/discharge'
    elif ce.startswith('discharge'):
        ce_def = 'discharge/charge'
    else:
        warnings.append('coulombic_efficiency 未识别（%s），按 discharge/charge 处理' % str(ce_raw))
        ce_def = 'discharge/charge'

    width_raw = req.get('width_cm', 8.3)
    width_v = parse_num(width_raw)
    if not _finite(width_v) or width_v <= 0:
        warnings.append('width_cm 无效，按 8.3 处理')
        width_v = 8.3

    return {
        'active_mass': float(mass),
        'active_mass_unit': unit if unit else 'mg',
        'mass_g': mass_g,
        'cycles': cycles,
        'retention_base_cycle': base_cycle,
        'retention_of': retention_of,
        'coulombic_efficiency': ce_def,
        'width_cm': float(width_v),
        'config_warnings': warnings,
    }


# --------------------------------------------------------------------------
# core analysis
# --------------------------------------------------------------------------

def build_analysis(csv_path, req):
    cfg = normalize_request(req)
    warnings_list = list(cfg.pop('config_warnings'))
    header, rows = read_csv_table(csv_path)
    if not header:
        raise InputError('CSV 为空或缺少表头')
    colmap, colinfo = classify_columns(header)

    if not colmap['voltage']:
        raise InputError('未找到电压列（支持列名含 Voltage/电压/Potential/电位，或 V/mV 单位）; '
                         '发现的列: %s' % ', '.join(header))
    if not (colmap['cap_charge'] or colmap['cap_discharge'] or colmap['cap_neutral']
            or (colmap['time'] and colmap['current'])):
        raise InputError('未找到容量列（列名需含 Capacity/容量/Q，单位 Ah/mAh），'
                         '也没有可用的 Time+Current 积分回退; 发现的列: ' + ', '.join(header))

    idx_cycle = colmap['cycle'][0] if colmap['cycle'] else None
    idx_step = colmap['step'][0] if colmap['step'] else None
    idx_voltage, voltage_raw = _pick_numeric_column(colmap['voltage'], rows)
    idx_current, current_raw = _pick_numeric_column(colmap['current'], rows)
    idx_time, time_raw = _pick_numeric_column(colmap['time'], rows)

    # unit scales -----------------------------------------------------------
    vinfo = colinfo[idx_voltage]
    v_unit = vinfo['unit']
    if v_unit in VOLTAGE_SCALE:
        v_scale = VOLTAGE_SCALE[v_unit]
    else:
        v_unit = None
        finite_v = [abs(v) for v in voltage_raw if _finite(v)]
        if finite_v:
            med = sorted(finite_v)[len(finite_v) // 2]
            if med > 50.0:
                v_scale = 1e-3
                v_unit = 'mV(推断)'
                warnings_list.append('电压列未写单位且数值中位数 %.3g > 50，按 mV 处理' % med)
            else:
                v_scale = 1.0
                v_unit = 'V(推断)'
                warnings_list.append('电压列未写单位，按 V 处理')
        else:
            v_scale = 1.0

    cinfo = colinfo[idx_current] if idx_current is not None else None
    c_unit = cinfo['unit'] if cinfo else None
    c_scale = CURRENT_SCALE.get(c_unit, 1.0)
    if cinfo and c_unit not in CURRENT_SCALE:
        c_unit = 'A(推断)'
        c_scale = 1.0

    tinfo = colinfo[idx_time] if idx_time is not None else None
    t_unit = tinfo['unit'] if tinfo else None
    t_scale = {'s': 1.0, 'min': 60.0, 'h': 3600.0}.get(t_unit, 1.0)

    voltage = [v * v_scale if _finite(v) else NAN for v in voltage_raw]
    current = [v * c_scale if _finite(v) else NAN for v in current_raw] if current_raw is not None else [NAN] * len(rows)
    times = [v * t_scale if _finite(v) else NAN for v in time_raw] if time_raw is not None else [NAN] * len(rows)

    # capacity column descriptors -------------------------------------------
    cap_descs = []
    for key, direction in (('cap_charge', 'charge'), ('cap_discharge', 'discharge'),
                           ('cap_neutral', 'neutral')):
        for idx in colmap[key]:
            ci = colinfo[idx]
            unit = ci['unit']
            is_spec = bool(ci['specific'])
            desc = {'idx': idx, 'name': ci['name'], 'direction': direction,
                    'unit': unit, 'specific': is_spec, 'skipped': False}
            if is_spec:
                if unit == 'Ah/g':
                    desc['scale'] = 1000.0
                else:
                    desc['scale'] = 1.0
                    if unit is None:
                        warnings_list.append('比容量列 %s 未写单位，按 mAh/g 处理' % ci['name'])
                desc['kind'] = 'specific'
            else:
                if unit in CAPACITY_SCALE_MAH:
                    desc['scale'] = CAPACITY_SCALE_MAH[unit] / cfg['mass_g']
                    desc['kind'] = 'capacity'
                elif unit is None:
                    desc['scale'] = 1.0 / cfg['mass_g']
                    desc['kind'] = 'capacity'
                    warnings_list.append('容量列 %s 未写单位，按 mAh 处理' % ci['name'])
                else:
                    desc['skipped'] = True
                    desc['kind'] = 'unsupported'
                    desc['scale'] = 1.0
                    warnings_list.append('容量列 %s 的单位 %s 不是 Ah/mAh，已忽略' % (ci['name'], unit))
            cap_descs.append(desc)

    cap_arrays = {}
    for desc in cap_descs:
        if desc['skipped']:
            continue
        raw = _column_numbers(rows, desc['idx'])
        cap_arrays[desc['idx']] = [v * desc['scale'] if _finite(v) else NAN for v in raw]

    # per-row cycle / step classification -----------------------------------
    max_abs_i = 0.0
    for v in current:
        if _finite(v) and abs(v) > max_abs_i:
            max_abs_i = abs(v)
    cur_tol = max(1e-12, max_abs_i * 1e-6)

    n_rows = len(rows)
    cycles_arr = [None] * n_rows
    labels = [None] * n_rows
    kinds = [None] * n_rows
    stats = {'rows_total': n_rows, 'rows_no_cycle': 0, 'rows_unknown_kind': 0,
             'rest_rows': 0, 'rows_missing_voltage': 0, 'rows_missing_capacity': 0}

    for i in range(n_rows):
        if idx_cycle is not None:
            cv = parse_num(rows[i][idx_cycle])
            if _finite(cv):
                cycles_arr[i] = int(round(cv))
        else:
            cycles_arr[i] = 1
        if cycles_arr[i] is None:
            stats['rows_no_cycle'] += 1
            continue
        lbl = rows[i][idx_step] if idx_step is not None else None
        if lbl is not None and str(lbl).strip().lower() in NA_TOKENS:
            lbl = None
        labels[i] = lbl
        kind = classify_step(lbl, current[i], cur_tol)
        if kind is None:
            # fallback for dual capacity columns when neither step nor current exists
            has_chg = any(_finite(cap_arrays[d['idx']][i]) for d in cap_descs
                          if d['direction'] == 'charge' and not d['skipped'])
            has_dchg = any(_finite(cap_arrays[d['idx']][i]) for d in cap_descs
                           if d['direction'] == 'discharge' and not d['skipped'])
            if has_chg and not has_dchg:
                kind = 'charge'
            elif has_dchg and not has_chg:
                kind = 'discharge'
        if kind is None:
            stats['rows_unknown_kind'] += 1
            continue
        kinds[i] = kind
        if kind == 'rest':
            stats['rest_rows'] += 1
        if not _finite(voltage[i]):
            stats['rows_missing_voltage'] += 1

    row_groups = {}
    for i in range(n_rows):
        if kinds[i] in ('charge', 'discharge'):
            row_groups.setdefault((cycles_arr[i], kinds[i]), []).append(i)
    cycles_present = sorted({c for (c, _k) in row_groups})
    cycle_any = sorted({cycles_arr[i] for i in range(n_rows) if cycles_arr[i] is not None})

    # half-cycle computation -------------------------------------------------
    order_priority = {'charge': ('cap_charge', 'cap_neutral', 'cap_discharge'),
                      'discharge': ('cap_discharge', 'cap_neutral', 'cap_charge')}
    halves = {}
    points_dropped_voltage = 0
    points_dropped_capacity = 0

    def _pick_source(kind, idxs):
        dirs = order_priority[kind]
        for dname in dirs:
            direction = dname.replace('cap_', '')
            cands = sorted([d for d in cap_descs
                            if d['direction'] == direction and not d['skipped']],
                           key=lambda d: d['idx'])
            best = None
            best_n = 0
            for d in cands:
                arr = cap_arrays[d['idx']]
                cnt = sum(1 for j in idxs if _finite(arr[j]))
                if cnt >= 2:
                    return d
                if cnt > best_n:
                    best, best_n = d, cnt
            if best is not None:
                return best
        return None

    for (cyc, kind), idxs in sorted(row_groups.items()):
        src = _pick_source(kind, idxs)
        source_label = 'none'
        if src is not None:
            vals = [cap_arrays[src['idx']][j] for j in idxs]
            lbls = [labels[j] for j in idxs]
            xs = accumulate_capacity(vals, lbls)
            source_label = 'capacity:' + src['name']
        elif idx_time is not None and idx_current is not None:
            sub_t = [times[j] for j in idxs]
            sub_i = [current[j] for j in idxs]
            xs = integrate_current(list(range(len(idxs))), sub_t, sub_i)
            source_label = 'integral:current*time'
        else:
            xs = [NAN] * len(idxs)
        vs = [voltage[j] for j in idxs]
        curve_x = []
        curve_v = []
        for x, v in zip(xs, vs):
            if _finite(x) and _finite(v):
                curve_x.append(float(x))
                curve_v.append(float(v))
            elif _finite(v) and not _finite(x):
                points_dropped_capacity += 1
            elif _finite(x) and not _finite(v):
                points_dropped_voltage += 1
        finite_x = [x for x in xs if _finite(x)]
        cap_end = max(finite_x) if len(finite_x) >= 2 else None
        if cap_end is not None and cap_end <= 0:
            cap_end = None
        valid_curve = len(curve_x) >= 2 and max(curve_x) > 0
        halves[(cyc, kind)] = {
            'cycle': cyc, 'kind': kind,
            'xs': xs, 'vs': vs, 'curve_x': curve_x, 'curve_v': curve_v,
            'cap_end': cap_end, 'valid_curve': valid_curve,
            'points': len(curve_x), 'rows': len(idxs), 'source': source_label,
        }

    stats['points_dropped_voltage'] = points_dropped_voltage
    stats['points_dropped_capacity'] = points_dropped_capacity
    stats['rows_missing_capacity'] = sum(
        1 for key, h in halves.items() for x in h['xs'] if not _finite(x))

    # requested cycles / curves ---------------------------------------------
    if cfg['cycles'] is None:
        if cycles_present:
            requested = [cycles_present[0]] if len(cycles_present) == 1 else [cycles_present[0], cycles_present[-1]]
        else:
            requested = []
    else:
        requested = list(cfg['cycles'])

    skipped_cycles = []
    plotted_cycles = []
    plotted_chg = []
    plotted_dchg = []
    curves = {}
    for pos, n in enumerate(requested):
        hc = halves.get((n, 'charge'))
        hd = halves.get((n, 'discharge'))
        has_chg = bool(hc and hc['valid_curve'])
        has_dchg = bool(hd and hd['valid_curve'])
        if n not in cycle_any:
            skipped_cycles.append({'cycle': n, 'reason': 'absent_in_data'})
            continue
        if not (has_chg or has_dchg):
            skipped_cycles.append({'cycle': n, 'reason': 'no_valid_half_curve'})
            continue
        color = PALETTE[len(plotted_cycles) % len(PALETTE)]
        plotted_cycles.append(n)
        if has_chg:
            plotted_chg.append(n)
            curves['chg-%d' % n] = {
                'cycle': n, 'kind': 'charge', 'gid': 'chg-%d' % n,
                'points': hc['points'],
                'start': [_r4(hc['curve_x'][0]), _r4(hc['curve_v'][0])],
                'end': [_r4(hc['curve_x'][-1]), _r4(hc['curve_v'][-1])],
                'color': color,
            }
        if has_dchg:
            plotted_dchg.append(n)
            curves['dchg-%d' % n] = {
                'cycle': n, 'kind': 'discharge', 'gid': 'dchg-%d' % n,
                'points': hd['points'],
                'start': [_r4(hd['curve_x'][0]), _r4(hd['curve_v'][0])],
                'end': [_r4(hd['curve_x'][-1]), _r4(hd['curve_v'][-1])],
                'color': color,
            }

    # retention & coulombic efficiency --------------------------------------
    rel_kind = cfg['retention_of']
    base_cycle = cfg['retention_base_cycle']
    base_half = halves.get((base_cycle, rel_kind))
    base_cap = base_half['cap_end'] if base_half else None
    retention_points = []
    if base_cap is not None and base_cap > 0:
        for c in cycles_present:
            h = halves.get((c, rel_kind))
            if h and h['cap_end'] is not None and h['cap_end'] > 0:
                retention_points.append({'cycle': c, 'value': _r4(h['cap_end'] / base_cap * 100.0)})
    else:
        warnings_list.append('第 %d 圈缺少有效的%s容量，无法计算容量保持率（不补造基准）'
                             % (base_cycle, '放电' if rel_kind == 'discharge' else '充电'))

    ce_points = []
    for c in cycles_present:
        hc = halves.get((c, 'charge'))
        hd = halves.get((c, 'discharge'))
        cc = hc['cap_end'] if hc else None
        cd = hd['cap_end'] if hd else None
        if cc and cd and cc > 0 and cd > 0:
            if cfg['coulombic_efficiency'] == 'charge/discharge':
                val = cc / cd * 100.0
            else:
                val = cd / cc * 100.0
            ce_points.append({'cycle': c, 'value': _r4(val)})

    # warnings & status ------------------------------------------------------
    if stats['rows_no_cycle'] > 0:
        warnings_list.append('%d 行缺少有效圈号，已丢弃' % stats['rows_no_cycle'])
    if stats['rows_unknown_kind'] > 0:
        warnings_list.append('%d 行无法判定充/放/静置工步，已丢弃' % stats['rows_unknown_kind'])
    if points_dropped_voltage > 0:
        warnings_list.append('%d 个数据点电压缺失，未绘制（未插值补造）' % points_dropped_voltage)
    if points_dropped_capacity > 0:
        warnings_list.append('%d 个数据点容量缺失，未绘制（未插值补造）' % points_dropped_capacity)

    for c in cycles_present:
        hc = halves.get((c, 'charge'))
        hd = halves.get((c, 'discharge'))
        if hc and not hc['valid_curve'] and hc['rows'] > 0:
            warnings_list.append('第 %d 圈充电半圈有效点不足，未绘制充电曲线' % c)
        if hd and not hd['valid_curve'] and hd['rows'] > 0:
            warnings_list.append('第 %d 圈放电半圈有效点不足，未绘制放电曲线' % c)
        if not hc:
            warnings_list.append('第 %d 圈缺少充电半圈数据，不绘制充电曲线与库仑效率点' % c)
        if not hd:
            warnings_list.append('第 %d 圈缺少放电半圈数据，不绘制放电曲线与库仑效率点' % c)

    for sk in skipped_cycles:
        if sk['reason'] == 'absent_in_data':
            warnings_list.append('要求圈号 %d 在数据中不存在，已跳过且不残留标注' % sk['cycle'])
        else:
            warnings_list.append('要求圈号 %d 没有可绘制的半圈曲线，已跳过' % sk['cycle'])

    if not rows:
        warnings_list.append('CSV 没有数据行')
    if idx_step is None and max_abs_i > 0:
        warnings_list.append('CSV 缺少工步列，按电流正负判别充/放/静置')
    if base_cap is None and not rows:
        pass

    # cycle metrics ---------------------------------------------------------
    cycle_metrics = []
    cap_by_cycle = {}
    for c in cycles_present:
        hc = halves.get((c, 'charge'))
        hd = halves.get((c, 'discharge'))
        chg = hc['cap_end'] if hc else None
        dchg = hd['cap_end'] if hd else None
        cap_by_cycle[c] = (chg, dchg)
        cycle_metrics.append({
            'cycle': c,
            'charge_capacity_mAh_g': _r4(chg),
            'discharge_capacity_mAh_g': _r4(dchg),
        })

    status = 'ok' if not warnings_list else 'partial'

    col_summary = {
        'cycle': colinfo[idx_cycle]['name'] if idx_cycle is not None else None,
        'step': colinfo[idx_step]['name'] if idx_step is not None else None,
        'voltage': {'name': colinfo[idx_voltage]['name'], 'unit': v_unit, 'scale': v_scale},
        'current': ({'name': cinfo['name'], 'unit': c_unit, 'scale': c_scale} if cinfo else None),
        'time': ({'name': tinfo['name'], 'unit': t_unit or 's', 'scale': t_scale} if tinfo else None),
        'capacities': [
            {'name': d['name'], 'direction': d['direction'], 'unit': d['unit'],
             'specific': d['specific'], 'scale_to_mAh_g': d['scale'], 'used': not d['skipped']}
            for d in cap_descs
        ],
    }

    return {
        'config': cfg,
        'columns': col_summary,
        'cycles_present': cycles_present,
        'cycles_all': cycle_any,
        'requested_cycles': requested,
        'plotted_cycles': plotted_cycles,
        'plotted_chg': plotted_chg,
        'plotted_dchg': plotted_dchg,
        'curves': curves,
        'halves': halves,
        'cycle_metrics': cycle_metrics,
        'cap_by_cycle': cap_by_cycle,
        'retention': {'base_cycle': base_cycle, 'of': rel_kind,
                      'base_capacity_mAh_g': _r4(base_cap), 'points': retention_points},
        'ce': {'definition': cfg['coulombic_efficiency'], 'points': ce_points},
        'skipped_cycles': skipped_cycles,
        'missing': stats,
        'warnings': warnings_list,
        'status': status,
    }


# --------------------------------------------------------------------------
# figure model (renderer independent)
# --------------------------------------------------------------------------

def nice_step(span, target=5):
    if span <= 0 or not _finite(span):
        return 1.0
    raw = span / max(1.0, float(target))
    mag = 10.0 ** math.floor(math.log10(raw))
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= m * mag:
            return m * mag
    return 10.0 * mag


def nice_ticks(lo, hi, target=5, integer=False):
    if not (_finite(lo) and _finite(hi)) or hi <= lo:
        return [round(lo, 10) if _finite(lo) else 0.0]
    span = hi - lo
    if integer:
        step = float(max(1, int(math.ceil(span / 7.0))))
        for c in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000,
                  2000, 2500, 5000, 10000, 20000):
            if span / c <= 7.0:
                step = float(c)
                break
    else:
        step = nice_step(span, target)
    if step <= 0:
        step = 1.0
    start = math.ceil(lo / step - 1e-9) * step
    ticks = []
    v = start
    guard = 0
    while v <= hi + step * 1e-9 and guard < 200:
        if v >= lo - step * 1e-9:
            ticks.append(round(v, 10))
        v += step
        guard += 1
    if not ticks:
        ticks = [round(lo, 10)]
    return ticks


def tick_labels(ticks):
    labels = []
    for v in ticks:
        if not _finite(v):
            labels.append('0')
            continue
        if abs(v - round(v)) < 1e-9:
            labels.append(str(int(round(v))))
        else:
            s = ('%.6g' % v)
            if s == '-0':
                s = '0'
            labels.append(s)
    return labels


def _axis_limits_for_points(xs, ys, x_margin=0.6):
    xlo = min(xs) - x_margin
    xhi = max(xs) + x_margin
    if xhi - xlo < 1.2:
        mid = 0.5 * (xlo + xhi)
        xlo, xhi = mid - 0.6, mid + 0.6
    return xlo, xhi


def build_figure_model(analysis):
    cfg = analysis['config']
    width_cm = cfg['width_cm']
    layout = 'stacked' if width_cm < 12.0 else 'wide'

    # ---- panel (a): voltage profiles --------------------------------------
    curves = []
    legend = []
    all_x = []
    all_v = []
    for pos, n in enumerate(analysis['plotted_cycles']):
        color = PALETTE[pos % len(PALETTE)]
        for kind, prefix in (('charge', 'chg'), ('discharge', 'dchg')):
            h = analysis['halves'].get((n, kind))
            if h and h['valid_curve']:
                curves.append({'cycle': n, 'kind': kind, 'gid': '%s-%d' % (prefix, n),
                               'x': h['curve_x'], 'y': h['curve_v'], 'color': color})
                all_x.extend(h['curve_x'])
                all_v.extend(h['curve_v'])
        legend.append({'cycle': n, 'gid': 'cyclabel-%d' % n, 'text': str(n), 'color': color})

    if all_x:
        xmax = max(all_x)
        pxlim = (0.0, xmax * 1.08 if xmax > 0 else 1.0)
        vmin = min(all_v)
        vmax = max(all_v)
        vspan = vmax - vmin
        vpad = max(0.2, abs(vmin) * 0.05) if vspan <= 0 else vspan * 0.07
        pylim = (vmin - vpad, vmax + vpad)
    else:
        pxlim = (0.0, 1.0)
        pylim = (0.0, 1.0)
    pxt = nice_ticks(pxlim[0], pxlim[1], 5)
    pyt = nice_ticks(pylim[0], pylim[1], 5)
    profile_panel = {
        'key': 'profile', 'title': '(a)',
        'xlabel': 'Specific capacity (mAh g⁻¹)', 'ylabel': 'Voltage (V)',
        'xlim': pxlim, 'ylim': pylim,
        'xticks': pxt, 'xticklabels': tick_labels(pxt),
        'yticks': pyt, 'yticklabels': tick_labels(pyt),
        'curves': curves, 'legend': legend,
        'empty_text': None if curves else 'No plottable charge/discharge curves',
    }

    # ---- panel (b): capacity retention ------------------------------------
    ret_pts = [(p['cycle'], p['value']) for p in analysis['retention']['points']]
    if ret_pts:
        rx = [p[0] for p in ret_pts]
        ry = [p[1] for p in ret_pts]
        xlo, xhi = _axis_limits_for_points(rx, ry, 0.6)
        min_y, max_y = min(ry), max(ry)
        if min_y >= 40:
            ylo = max(0.0, math.floor((min_y - 5.0) / 10.0) * 10.0)
        else:
            ylo = 0.0
        if ylo > min_y - 1.0:
            ylo = max(0.0, min_y - 10.0)
        yhi = max(105.0, math.ceil((max_y + 5.0) / 10.0) * 10.0)
        if yhi - ylo < 20.0:
            yhi = ylo + 20.0
    else:
        dc = analysis['cycles_all'] or analysis['cycles_present']
        if dc:
            xlo, xhi = _axis_limits_for_points(dc, [1], 0.6)
        else:
            xlo, xhi = 0.5, 5.5
        ylo, yhi = 0.0, 110.0
    rxt = nice_ticks(xlo, xhi, 6, integer=True)
    ryt = nice_ticks(ylo, yhi, 5)
    retention_panel = {
        'key': 'retention', 'title': '(b)',
        'xlabel': 'Cycle number', 'ylabel': 'Capacity retention (%)',
        'xlim': (xlo, xhi), 'ylim': (ylo, yhi),
        'xticks': rxt, 'xticklabels': tick_labels(rxt),
        'yticks': ryt, 'yticklabels': tick_labels(ryt),
        'series': {'gid': 'retention', 'x': [p[0] for p in ret_pts],
                   'y': [p[1] for p in ret_pts], 'color': RETENTION_COLOR},
        'ref_y': 100.0,
        'empty_text': None if ret_pts else 'No valid retention data',
    }

    # ---- panel (c): coulombic efficiency ----------------------------------
    ce_pts = [(p['cycle'], p['value']) for p in analysis['ce']['points']]
    if ce_pts:
        cx = [p[0] for p in ce_pts]
        cy = [p[1] for p in ce_pts]
        xlo, xhi = _axis_limits_for_points(cx, cy, 0.6)
        min_y, max_y = min(cy), max(cy)
        if min_y < 50:
            ylo = 0.0
        else:
            ylo = max(0.0, math.floor((min_y - 2.0) / 5.0) * 5.0)
        if ylo > min_y - 0.5:
            ylo = max(0.0, min_y - 5.0)
        yhi = max(102.0, math.ceil((max_y + 2.0) / 5.0) * 5.0)
        if yhi < max_y + 1.0:
            yhi = max_y + 5.0
        if yhi - ylo < 5.0:
            yhi = ylo + 5.0
    else:
        dc = analysis['cycles_all'] or analysis['cycles_present']
        if dc:
            xlo, xhi = _axis_limits_for_points(dc, [1], 0.6)
        else:
            xlo, xhi = 0.5, 5.5
        ylo, yhi = 0.0, 110.0
    cxt = nice_ticks(xlo, xhi, 6, integer=True)
    cyt = nice_ticks(ylo, yhi, 5)
    ce_panel = {
        'key': 'ce', 'title': '(c)',
        'xlabel': 'Cycle number', 'ylabel': 'Coulombic efficiency (%)',
        'xlim': (xlo, xhi), 'ylim': (ylo, yhi),
        'xticks': cxt, 'xticklabels': tick_labels(cxt),
        'yticks': cyt, 'yticklabels': tick_labels(cyt),
        'series': {'gid': 'ce', 'x': [p[0] for p in ce_pts],
                   'y': [p[1] for p in ce_pts], 'color': CE_COLOR},
        'ref_y': 100.0,
        'empty_text': None if ce_pts else 'No valid coulombic efficiency data',
    }

    return {
        'width_cm': width_cm,
        'layout': layout,
        'panels': [profile_panel, retention_panel, ce_panel],
        'footer': 'Solid: charge; dashed: discharge',
    }


def figure_size_inches(width_cm, layout):
    w_in = width_cm / 2.54
    if layout == 'stacked':
        h_in = max(3.1, w_in * 1.30)
    else:
        h_in = max(2.15, w_in * 0.355)
    return w_in, h_in


# --------------------------------------------------------------------------
# matplotlib renderer
# --------------------------------------------------------------------------

def render_matplotlib(model, svg_path, png_path):
    if not os.environ.get('MPLCONFIGDIR'):
        home = os.environ.get('HOME') or os.environ.get('USERPROFILE')
        if not home or not os.access(home, os.W_OK):
            os.environ['MPLCONFIGDIR'] = os.path.join(tempfile.gettempdir(), 'graphics-battery-mpl')
    import warnings as _warnings
    with _warnings.catch_warnings():
        _warnings.simplefilter('ignore')
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D

        rc = {
            'svg.fonttype': 'none',
            'svg.hashsalt': 'graphics-battery-v1',
            'font.family': 'sans-serif',
            'font.sans-serif': ['Arial', 'DejaVu Sans', 'Liberation Sans'],
            'font.size': 6.0,
            'axes.labelsize': 7.0,
            'xtick.labelsize': 6.0,
            'ytick.labelsize': 6.0,
            'legend.fontsize': 5.0,
            'axes.titlesize': 7.0,
            'axes.linewidth': 0.6,
            'xtick.major.width': 0.6, 'ytick.major.width': 0.6,
            'xtick.major.size': 2.2, 'ytick.major.size': 2.2,
            'xtick.major.pad': 1.5, 'ytick.major.pad': 1.5,
            'path.simplify': False,
            'axes.unicode_minus': False,
            'figure.facecolor': 'white',
            'axes.facecolor': 'white',
            'savefig.facecolor': 'white',
            'figure.max_open_warning': 0,
        }
        with plt.rc_context(rc):
            w_in, h_in = figure_size_inches(model['width_cm'], model['layout'])
            fig = plt.figure(figsize=(w_in, h_in))
            if model['layout'] == 'stacked':
                gs = fig.add_gridspec(3, 1, height_ratios=[1.25, 1.0, 1.0],
                                      left=0.175, right=0.965, top=0.955, bottom=0.105,
                                      hspace=0.62)
                axes = [fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0]),
                        fig.add_subplot(gs[2, 0])]
            else:
                gs = fig.add_gridspec(1, 3, width_ratios=[1.5, 1.0, 1.0],
                                      left=0.072, right=0.985, top=0.895, bottom=0.215,
                                      wspace=0.42)
                axes = [fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]),
                        fig.add_subplot(gs[0, 2])]

            for ax, panel in zip(axes, model['panels']):
                _draw_panel_mpl(ax, panel, Line2D)

            fig.text(0.5, 0.012, model['footer'], ha='center', va='bottom',
                     fontsize=5, color='#444444')

            metadata = {'Date': None}
            try:
                fig.savefig(str(svg_path), format='svg', metadata=metadata)
            except Exception:
                fig.savefig(str(svg_path), format='svg')
            png_ok = False
            try:
                fig.savefig(str(png_path), format='png', dpi=300, facecolor='white')
                png_ok = True
            except Exception:
                png_ok = False
            plt.close(fig)
    return png_ok


def _draw_panel_mpl(ax, panel, Line2D):
    ax.set_xlim(panel['xlim'])
    ax.set_ylim(panel['ylim'])
    ax.set_xticks(panel['xticks'])
    ax.set_xticklabels(panel['xticklabels'])
    ax.set_yticks(panel['yticks'])
    ax.set_yticklabels(panel['yticklabels'])
    ax.tick_params(axis='both', which='major', labelsize=6, width=0.6, length=2.2, pad=1.5)
    for sp in ax.spines.values():
        sp.set_linewidth(0.6)
        sp.set_color('#000000')
    ax.set_xlabel(panel['xlabel'], fontsize=7, labelpad=1.5)
    ax.set_ylabel(panel['ylabel'], fontsize=7, labelpad=1.5)
    ax.set_title(panel['title'], loc='left', fontsize=7, fontweight='bold', pad=2.5)

    if panel['key'] == 'profile':
        for cv in panel['curves']:
            ls = '-' if cv['kind'] == 'charge' else (0, (3.0, 1.6))
            ax.plot(cv['x'], cv['y'], color=cv['color'], linewidth=0.9, linestyle=ls,
                    gid=cv['gid'], zorder=2, solid_capstyle='round', dash_capstyle='round')
        entries = panel['legend']
        if entries:
            handles = [Line2D([0], [0], color=e['color'], linewidth=0.9) for e in entries]
            labels = [e['text'] for e in entries]
            leg = ax.legend(handles, labels, title='Cycle', loc='best',
                            fontsize=5, title_fontsize=5, frameon=True,
                            framealpha=0.9, facecolor='white', edgecolor='#888888',
                            fancybox=False, borderpad=0.3, labelspacing=0.26,
                            handlelength=1.15, handletextpad=0.45, borderaxespad=0.35,
                            ncol=2 if len(entries) > 5 else 1, columnspacing=0.8)
            leg.get_frame().set_linewidth(0.5)
            if leg.get_title() is not None:
                leg.get_title().set_fontsize(5)
                leg.get_title().set_color('#000000')
            for txt, e in zip(leg.get_texts(), entries):
                txt.set_gid(e['gid'])
                txt.set_color(e['color'])
                txt.set_fontsize(5)
        if panel['empty_text']:
            ax.text(0.5, 0.5, panel['empty_text'], transform=ax.transAxes,
                    ha='center', va='center', fontsize=6, color='#666666')
        return

    series = panel['series']
    ref_y = panel.get('ref_y')
    ylo, yhi = panel['ylim']
    if ref_y is not None and ylo <= ref_y <= yhi:
        ax.axhline(ref_y, color=REF_COLOR, linewidth=0.5,
                   linestyle=(0, (2.6, 1.8)), zorder=1)
    if series['x']:
        ax.plot(series['x'], series['y'], color=series['color'], linewidth=0.7,
                marker='o', markersize=2.3, markeredgewidth=0.3,
                markerfacecolor=series['color'], markeredgecolor=series['color'],
                gid=series['gid'], zorder=3, clip_on=True)
    if panel['empty_text']:
        ax.text(0.5, 0.5, panel['empty_text'], transform=ax.transAxes,
                ha='center', va='center', fontsize=6, color='#666666')


# --------------------------------------------------------------------------
# standard-library SVG fallback renderer
# --------------------------------------------------------------------------

def compute_axes_rects(w_pt, h_pt, layout):
    if layout == 'stacked':
        left, right = 0.175, 0.965
        top, bottom = 0.955, 0.105
        ratios = [1.25, 1.0, 1.0]
        hs = 0.62
        vertical = True
    else:
        left, right = 0.072, 0.985
        top, bottom = 0.895, 0.215
        ratios = [1.5, 1.0, 1.0]
        hs = 0.42
        vertical = False
    n = len(ratios)
    s = sum(ratios)
    rects = []
    if vertical:
        avail = (top - bottom) * h_pt
        unit = avail / (s + hs * (n - 1) * (s / n))
        gap = hs * (s / n) * unit
        y = top * h_pt
        x0 = left * w_pt
        w = (right - left) * w_pt
        for r in ratios:
            h = r * unit
            rects.append((x0, y - h, w, h))
            y -= h + gap
    else:
        avail = (right - left) * w_pt
        unit = avail / (s + hs * (n - 1) * (s / n))
        gap = hs * (s / n) * unit
        x = left * w_pt
        y0 = top * h_pt
        h = (top - bottom) * h_pt
        for r in ratios:
            w = r * unit
            rects.append((x, y0, w, h))
            x += w + gap
    return rects


def _fmt(v, nd=2):
    return ('%.' + str(nd) + 'f') % float(v)


def _text_style(size, anchor='middle', fill='#000000', weight=None):
    s = "font-size: %spx; font-family: %s; text-anchor: %s; fill: %s" % (
        ('%g' % size), FONT_FAMILY, anchor, fill)
    if weight:
        s += '; font-weight: %s' % weight
    return s


def render_svg_stdlib(model, svg_path):
    width_cm = model['width_cm']
    w_in, h_in = figure_size_inches(width_cm, model['layout'])
    W = w_in * 72.0
    H = h_in * 72.0
    rects = compute_axes_rects(W, H, model['layout'])
    out = []
    out.append('<?xml version="1.0" encoding="utf-8" standalone="no"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
               'width="%spt" height="%spt" viewBox="0 0 %s %s" version="1.1">'
               % (_fmt(W), _fmt(H), _fmt(W), _fmt(H)))
    out.append(' <defs>')
    for k, r in enumerate(rects, start=1):
        out.append('  <clipPath id="clip_axes_%d"><rect x="%s" y="%s" width="%s" height="%s"/></clipPath>'
                   % (k, _fmt(r[0], 3), _fmt(r[1], 3), _fmt(r[2], 3), _fmt(r[3], 3)))
    out.append('  <path id="mtick_x" d="M 0 0 L 0 2.2" style="fill: none; stroke: #000000; stroke-width: 0.6"/>')
    out.append('  <path id="mtick_y" d="M 0 0 L -2.2 0" style="fill: none; stroke: #000000; stroke-width: 0.6"/>')
    out.append(' </defs>')
    out.append(' <g id="figure_1">')
    out.append('  <g id="patch_bg"><path d="M 0 %s L %s %s L %s 0 L 0 0 z" style="fill: #ffffff"/></g>'
               % (_fmt(H), _fmt(W), _fmt(H), _fmt(W)))

    for k, (rect, panel) in enumerate(zip(rects, model['panels']), start=1):
        out.extend(_fallback_panel_svg(k, rect, panel))

    out.append('  <text x="%s" y="%s" style="%s">%s</text>'
               % (_fmt(W / 2.0), _fmt(H - 4.0), _text_style(5), xml_escape(model['footer'])))
    out.append(' </g>')
    out.append('</svg>')
    Path(svg_path).write_text('\n'.join(out) + '\n', encoding='utf-8', newline='\n')


def _fallback_panel_svg(k, rect, panel):
    x0, y0, w, h = rect
    x1 = x0 + w
    y1 = y0 + h
    xlo, xhi = panel['xlim']
    ylo, yhi = panel['ylim']

    def sx(v):
        if xhi == xlo:
            return x0
        return x0 + (v - xlo) / (xhi - xlo) * w

    def sy(v):
        if yhi == ylo:
            return y1
        return y1 - (v - ylo) / (yhi - ylo) * h

    p = []
    p.append('  <g id="axes_%d">' % k)
    p.append('   <g id="patch_%d"><path d="M %s %s L %s %s L %s %s L %s %s z" style="fill: #ffffff"/></g>'
             % (k + 1, _fmt(x0), _fmt(y1), _fmt(x1), _fmt(y1), _fmt(x1), _fmt(y0),
                _fmt(x0), _fmt(y0)))

    if panel['key'] == 'profile':
        for cv in panel['curves']:
            pts = list(zip(cv['x'], cv['y']))
            d = ' '.join('%s%s %s' % ('M' if i == 0 else 'L', _fmt(sx(px), 3), _fmt(sy(py), 3))
                         for i, (px, py) in enumerate(pts))
            dash = '' if cv['kind'] == 'charge' else '; stroke-dasharray: 3, 1.6'
            p.append('   <g id="%s" clip-path="url(#clip_axes_%d)"><path d="%s" '
                     'style="fill: none; stroke: %s; stroke-width: 0.9%s"/></g>'
                     % (cv['gid'], k, d, cv['color'], dash))
        if panel['empty_text']:
            p.append('   <text x="%s" y="%s" style="%s">%s</text>'
                     % (_fmt(x0 + w / 2.0), _fmt(y0 + h / 2.0), _text_style(6, fill='#666666'),
                        xml_escape(panel['empty_text'])))
        if panel['legend']:
            entries = panel['legend']
            row_h = 6.2
            box_h = 7.0 + row_h * len(entries) + 2.0
            box_w = 14.0 + max(6.0 * len(str(e['text'])) for e in entries) + 4.0
            bx = x1 - box_w - 2.0
            by = y0 + 2.0
            p.append('   <g id="legend_cycle">')
            p.append('    <rect x="%s" y="%s" width="%s" height="%s" style="fill: #ffffff; '
                     'fill-opacity: 0.88; stroke: #888888; stroke-width: 0.5"/>'
                     % (_fmt(bx), _fmt(by), _fmt(box_w), _fmt(box_h)))
            p.append('    <text x="%s" y="%s" style="%s">Cycle</text>'
                     % (_fmt(bx + 2.5), _fmt(by + 5.6), _text_style(5, anchor='start')))
            for j, e in enumerate(entries):
                ty = by + 7.2 + (j + 1) * row_h - 1.4
                p.append('    <path d="M %s %s L %s %s" style="fill: none; stroke: %s; stroke-width: 0.9"/>'
                         % (_fmt(bx + 2.5), _fmt(ty - 1.6), _fmt(bx + 8.0), _fmt(ty - 1.6), e['color']))
                p.append('    <g id="%s"><text x="%s" y="%s" style="%s">%s</text></g>'
                         % (e['gid'], _fmt(bx + 10.0), _fmt(ty), _text_style(5, anchor='start',
                                                                         fill=e['color']),
                            xml_escape(e['text'])))
            p.append('   </g>')
    else:
        series = panel['series']
        ref_y = panel.get('ref_y')
        if ref_y is not None and ylo <= ref_y <= yhi:
            ry = sy(ref_y)
            p.append('   <path d="M %s %s L %s %s" style="fill: none; stroke: %s; stroke-width: 0.5; '
                     'stroke-dasharray: 2.6, 1.8"/>'
                     % (_fmt(x0), _fmt(ry), _fmt(x1), _fmt(ry), REF_COLOR))
        if series['x']:
            pts = list(zip(series['x'], series['y']))
            p.append('   <g id="%s" clip-path="url(#clip_axes_%d)">' % (series['gid'], k))
            if len(pts) >= 2:
                d = ' '.join('%s%s %s' % ('M' if i == 0 else 'L', _fmt(sx(px), 3), _fmt(sy(py), 3))
                             for i, (px, py) in enumerate(pts))
                p.append('    <path d="%s" style="fill: none; stroke: %s; stroke-width: 0.7"/>'
                         % (d, series['color']))
            for px, py in pts:
                p.append('    <circle cx="%s" cy="%s" r="1.15" style="fill: %s; stroke: none"/>'
                         % (_fmt(sx(px), 3), _fmt(sy(py), 3), series['color']))
            p.append('   </g>')
        if panel['empty_text']:
            p.append('   <text x="%s" y="%s" style="%s">%s</text>'
                     % (_fmt(x0 + w / 2.0), _fmt(y0 + h / 2.0), _text_style(6, fill='#666666'),
                        xml_escape(panel['empty_text'])))

    # ticks and tick labels
    for i, (val, lab) in enumerate(zip(panel['xticks'], panel['xticklabels'])):
        px = sx(val)
        p.append('   <g id="xtick_%d_%d">' % (k, i + 1))
        p.append('    <g id="xmark_%d_%d"><use xlink:href="#mtick_x" x="%s" y="%s"/></g>'
                 % (k, i + 1, _fmt(px, 3), _fmt(y1, 3)))
        p.append('    <g id="xtext_%d_%d"><text x="%s" y="%s" style="%s">%s</text></g>'
                 % (k, i + 1, _fmt(px, 3), _fmt(y1 + 8.6, 3), _text_style(6), xml_escape(lab)))
        p.append('   </g>')
    for i, (val, lab) in enumerate(zip(panel['yticks'], panel['yticklabels'])):
        py = sy(val)
        p.append('   <g id="ytick_%d_%d">' % (k, i + 1))
        p.append('    <g id="ymark_%d_%d"><use xlink:href="#mtick_y" x="%s" y="%s"/></g>'
                 % (k, i + 1, _fmt(x0, 3), _fmt(py, 3)))
        p.append('    <g id="ytext_%d_%d"><text x="%s" y="%s" style="%s">%s</text></g>'
                 % (k, i + 1, _fmt(x0 - 4.2, 3), _fmt(py + 2.1, 3),
                    _text_style(6, anchor='end'), xml_escape(lab)))
        p.append('   </g>')

    # axis frame
    p.append('   <path d="M %s %s L %s %s L %s %s L %s %s z" '
             'style="fill: none; stroke: #000000; stroke-width: 0.6"/>'
             % (_fmt(x0), _fmt(y0), _fmt(x0), _fmt(y1), _fmt(x1), _fmt(y1), _fmt(x1), _fmt(y0)))
    # axis labels, title
    p.append('   <text x="%s" y="%s" style="%s">%s</text>'
             % (_fmt(x0 + w / 2.0), _fmt(y1 + 18.4), _text_style(7),
                xml_escape(panel['xlabel'])))
    cy_mid = y0 + h / 2.0
    cx_lab = x0 - 27.0
    p.append('   <text x="%s" y="%s" style="%s" transform="rotate(-90 %s %s)">%s</text>'
             % (_fmt(cx_lab), _fmt(cy_mid), _text_style(7), _fmt(cx_lab), _fmt(cy_mid),
                xml_escape(panel['ylabel'])))
    p.append('   <text x="%s" y="%s" style="%s">%s</text>'
             % (_fmt(x0), _fmt(y0 - 3.5), _text_style(7, anchor='start', weight='bold'),
                xml_escape(panel['title'])))
    p.append('  </g>')
    return p


# --------------------------------------------------------------------------
# metrics + CLI
# --------------------------------------------------------------------------

def build_metrics(analysis, renderer, png_written, extra_warnings=None):
    warnings_out = list(analysis['warnings'])
    if extra_warnings:
        warnings_out.extend(extra_warnings)
    status = 'ok' if not warnings_out else 'partial'
    cfg = analysis['config']
    return {
        'status': status,
        'renderer': renderer,
        'version': VERSION,
        'config': {
            'active_mass': cfg['active_mass'],
            'active_mass_unit': cfg['active_mass_unit'],
            'mass_g': cfg['mass_g'],
            'cycles': analysis['requested_cycles'],
            'retention_base_cycle': cfg['retention_base_cycle'],
            'retention_of': cfg['retention_of'],
            'coulombic_efficiency': cfg['coulombic_efficiency'],
            'width_cm': cfg['width_cm'],
        },
        'columns': analysis['columns'],
        'cycles_present': analysis['cycles_present'],
        'plotted': {
            'cycles': analysis['plotted_cycles'],
            'chg': analysis['plotted_chg'],
            'dchg': analysis['plotted_dchg'],
        },
        'curves': analysis['curves'],
        'cycle_metrics': analysis['cycle_metrics'],
        'retention': analysis['retention'],
        'coulombic_efficiency': analysis['ce'],
        'skipped_cycles': analysis['skipped_cycles'],
        'missing': analysis['missing'],
        'warnings': warnings_out,
        'outputs': {'svg': 'figure.svg', 'png': 'figure.png' if png_written else None},
    }


def _write_error_metrics(out_dir, message):
    if out_dir is None:
        return
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = {'status': 'error', 'error': message, 'version': VERSION}
        (out_dir / 'metrics.json').write_text(
            json.dumps(payload, ensure_ascii=False, indent=1) + '\n',
            encoding='utf-8', newline='\n')
    except Exception:
        pass


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 3:
        print(json.dumps({'error': 'usage: plot_cycles.py <data.csv> <request.json> <output_dir>'},
                         ensure_ascii=False), file=sys.stderr)
        return 2
    csv_path = Path(argv[0])
    req_path = Path(argv[1])
    out_dir = Path(argv[2])

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        print(json.dumps({'error': '无法创建输出目录: %s' % exc}, ensure_ascii=False), file=sys.stderr)
        return 2

    if not csv_path.is_file():
        msg = 'CSV 文件不存在: %s' % csv_path.name
        _write_error_metrics(out_dir, msg)
        print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
        return 2
    if not req_path.is_file():
        msg = '要求 JSON 文件不存在: %s' % req_path.name
        _write_error_metrics(out_dir, msg)
        print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
        return 2
    try:
        req = json.loads(decode_bytes(req_path.read_bytes()))
    except Exception as exc:
        msg = '无法解析要求 JSON: %s' % exc
        _write_error_metrics(out_dir, msg)
        print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
        return 2
    if not isinstance(req, dict):
        msg = '要求 JSON 顶层必须是对象'
        _write_error_metrics(out_dir, msg)
        print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
        return 2

    try:
        analysis = build_analysis(csv_path, req)
    except InputError as exc:
        msg = str(exc)
        _write_error_metrics(out_dir, msg)
        print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        msg = '解析 CSV 失败: %s: %s' % (type(exc).__name__, exc)
        _write_error_metrics(out_dir, msg)
        print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
        return 2

    model = build_figure_model(analysis)
    svg_path = out_dir / 'figure.svg'
    png_path = out_dir / 'figure.png'
    pref = os.environ.get('PLOT_CYCLES_RENDERER', '').strip().lower()
    extra_warnings = []
    renderer_used = None
    png_written = False

    if pref != 'stdlib':
        try:
            png_written = render_matplotlib(model, svg_path, png_path)
            renderer_used = 'matplotlib'
        except Exception as exc:
            renderer_used = None
            extra_warnings.append('matplotlib 渲染失败，回退到内置标准库 SVG 渲染: %s: %s'
                                  % (type(exc).__name__, exc))
    if renderer_used is None:
        try:
            render_svg_stdlib(model, svg_path)
            renderer_used = 'stdlib'
        except Exception as exc:
            msg = 'SVG 渲染失败: %s: %s' % (type(exc).__name__, exc)
            _write_error_metrics(out_dir, msg)
            print(json.dumps({'error': msg}, ensure_ascii=False), file=sys.stderr)
            return 2

    metrics = build_metrics(analysis, renderer_used, png_written, extra_warnings)
    metrics['inputs'] = {'csv': csv_path.name, 'request': req_path.name}
    (out_dir / 'metrics.json').write_text(
        json.dumps(metrics, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8', newline='\n')

    summary = {
        'status': metrics['status'],
        'renderer': renderer_used,
        'svg': 'figure.svg',
        'png': metrics['outputs']['png'],
        'plotted_cycles': metrics['plotted']['cycles'],
        'chg_curves': metrics['plotted']['chg'],
        'dchg_curves': metrics['plotted']['dchg'],
        'retention_points': len(metrics['retention']['points']),
        'ce_points': len(metrics['coulombic_efficiency']['points']),
        'warnings': len(metrics['warnings']),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
