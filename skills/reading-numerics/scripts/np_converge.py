'''Convergence-order, error-norm and stability studies for numrepro.

A study varies one numeric parameter (mesh size, step size, panel count) over a
declared grid, runs the candidate method through the deterministic runner,
computes absolute errors against a declared reference (or the finest level) and
estimates the observed order of accuracy from successive refinements. Errors
are exact decimal fractions; logarithms are needed only for the order estimate.
Nothing is judged without a pre-registered order tolerance.
'''
from __future__ import annotations

import math
from fractions import Fraction

import np_params as P
import np_util as U

MAX_LEVELS = 6
STUDY_RUN_BUDGET = 16
NOISE_DIVISOR = 2 ** 47
CSV_COLUMNS = ['study_id', 'method', 'parameter', 'metric', 'level', 'parameter_value', 'run_status',
               'metric_value', 'error', 'error_ratio', 'observed_order', 'noise_floor', 'roundoff_limited',
               'study_status', 'cause']
STUDY_STATUSES = ('match', 'mismatch', 'indeterminate_roundoff_limited', 'missing_measurement',
                  'tolerance_missing', 'tolerance_invalid', 'invalid_study', 'informational')


def _pick(raw, names, default=None):
    return U.pick(raw, names, default)


def normalize_studies(raw_studies, method_ids, aliases=None):
    diags = []
    studies = []
    seen = set()
    if raw_studies in (None, []):
        return studies, diags
    if isinstance(raw_studies, dict):
        if isinstance(raw_studies.get('studies'), list):
            raw_studies = raw_studies['studies']
        else:
            raw_studies = [raw_studies]
    if not isinstance(raw_studies, list):
        diags.append(U.diag('convergence_invalid', 'convergence section must be a list of study objects'))
        return studies, diags
    for idx, raw in enumerate(raw_studies):
        where = 'convergence[%d]' % idx
        if not isinstance(raw, dict):
            diags.append(U.diag('convergence_study_invalid', 'study entry must be an object', where))
            continue
        raw_id = _pick(raw, ['id', 'study_id', 'name'])
        sid = str(raw_id).strip() if raw_id not in (None, '') else 'study_%d' % (idx + 1)
        base_sid = sid
        counter = 2
        while sid in seen:
            sid = '%s#%d' % (base_sid, counter)
            counter += 1
        seen.add(sid)
        method = _pick(raw, ['method', 'method_id', 'candidate'])
        if method in (None, '') and len(method_ids) == 1:
            method = method_ids[0]
        method = str(method).strip() if method not in (None, '') else ''
        param_raw = _pick(raw, ['parameter', 'param', 'step_parameter', 'grid_parameter'])
        param = P.norm_name(param_raw) if param_raw not in (None, '') else ''
        if param and aliases:
            param = aliases.get(param, param)
        metric_raw = _pick(raw, ['metric', 'metric_name', 'quantity', 'key'])
        metric = str(metric_raw).strip() if metric_raw not in (None, '') else ''
        values_raw = _pick(raw, ['values', 'grid', 'levels', 'parameter_values', 'sizes'], [])
        if isinstance(values_raw, dict):
            values_raw = list(values_raw.values())
        if not isinstance(values_raw, list):
            diags.append(U.diag('convergence_values_invalid', 'study %s values must be a list' % sid, where))
            values_raw = []
        pairs = []
        problems = []
        for value in values_raw:
            frac = U.as_fraction(value)
            if frac is None or frac <= 0:
                problems.append('non_positive_or_non_numeric_level_value')
                continue
            if any(frac == existing for existing, _shown in pairs):
                problems.append('duplicate_level_value')
                continue
            if U.finite_float(frac) is None:
                problems.append('level_value_out_of_range')
                continue
            pairs.append((frac, int(frac) if frac.denominator == 1 else float(frac)))
        refine = str(_pick(raw, ['refine', 'direction', 'order_direction'], '') or '').strip().lower()
        if refine not in ('increase', 'decrease'):
            refine = 'decrease' if (len(pairs) >= 2 and pairs[0][0] > pairs[-1][0]) else 'increase'
        pairs.sort(key=lambda item: item[0], reverse=(refine == 'decrease'))
        if len(pairs) > MAX_LEVELS:
            diags.append(U.diag('convergence_levels_truncated', 'study %s keeps %d finest levels' % (sid, MAX_LEVELS), where))
            pairs = pairs[-MAX_LEVELS:]
        ref_raw = _pick(raw, ['reference', 'exact', 'exact_value', 'reference_value'])
        ref_frac = U.as_fraction(ref_raw) if ref_raw is not None else None
        ref_float = U.finite_float(ref_frac) if ref_frac is not None else None
        claimed_raw = _pick(raw, ['claimed_order', 'theoretical_order', 'expected_order', 'paper_order', 'order'])
        claimed_frac = U.as_fraction(claimed_raw) if claimed_raw is not None else None
        claimed_float = U.finite_float(claimed_frac) if claimed_frac is not None else None
        tol_raw = _pick(raw, ['order_tolerance', 'order_tol', 'tolerance'])
        tol_frac = None
        tol_invalid = False
        if isinstance(tol_raw, dict):
            inner = tol_raw.get('abs', tol_raw.get('order', tol_raw.get('value')))
            tol_frac = U.as_fraction(inner) if inner is not None else None
            tol_invalid = tol_frac is None or tol_frac < 0
        elif tol_raw is not None:
            tol_frac = U.as_fraction(tol_raw)
            tol_invalid = tol_frac is None or tol_frac < 0
        if tol_frac is not None and tol_frac < 0:
            tol_invalid = True
        if tol_frac is not None and not tol_invalid and U.finite_float(tol_frac) is None:
            tol_invalid = True
        required = raw.get('required', False)
        if isinstance(required, str):
            required = required.strip().lower() in ('true', 'yes', '1')
        locator = U.pick(raw, ['locator', 'location', 'evidence', 'source'], None)
        ref_locator = U.pick(raw, ['reference_locator', 'exact_locator'], None)
        if not method:
            problems.append('method_missing')
        if not param:
            problems.append('parameter_missing')
        if not metric:
            problems.append('metric_missing')
        if len(pairs) < 2:
            problems.append('need_two_distinct_positive_levels')
        if claimed_raw is not None and claimed_frac is None:
            problems.append('claimed_order_not_numeric')
        elif claimed_frac is not None and claimed_float is None:
            problems.append('claimed_order_out_of_range')
        if ref_frac is not None and ref_float is None:
            problems.append('reference_out_of_range')
        study = {
            'study_id': sid, 'method': method, 'parameter': param, 'metric': metric,
            'values': [shown for _frac, shown in pairs],
            'value_fractions': [frac for frac, _shown in pairs],
            'refine': refine,
            'reference': ref_float,
            'reference_fraction': ref_frac,
            'reference_locator': ref_locator,
            'claimed_order': claimed_float,
            'order_tolerance': U.finite_float(tol_frac) if (tol_frac is not None and not tol_invalid) else None,
            'order_tolerance_invalid': bool(tol_invalid),
            'required': bool(required), 'locator': locator, 'locator_text': U.locator_label(locator),
            'note': U.clean_text(raw.get('note') or '', 300),
            'spec_problems': sorted(set(problems)),
        }
        if study['spec_problems']:
            diags.append(U.diag('convergence_study_incomplete', 'study %s: %s' % (sid, ', '.join(study['spec_problems'])), where))
        studies.append(study)
    return studies, diags


def _noise_floor(ref_f, value_f):
    mag = max(Fraction(1), abs(ref_f), abs(value_f))
    return mag * Fraction(1, NOISE_DIVISOR)


def _order(prev_err, cur_err, ratio):
    if prev_err is None or cur_err is None or prev_err <= 0 or cur_err <= 0 or ratio <= 1:
        return None
    err_ratio = U.finite_float(prev_err / cur_err)
    ratio_float = U.finite_float(ratio)
    if err_ratio is None or ratio_float is None or err_ratio <= 0 or ratio_float <= 1:
        return None
    return math.log(err_ratio) / math.log(ratio_float)


def _fit_order(points, refine):
    '''Least-squares slope of log(error) vs log(parameter) over usable levels.'''
    xs = []
    ys = []
    for v, e in points:
        vf = U.finite_float(v)
        ef = U.finite_float(e)
        if vf is None or ef is None or vf <= 0 or ef <= 0:
            return None
        xs.append(math.log(vf))
        ys.append(math.log(ef))
    if len(xs) < 2:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom <= 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom
    return -slope if refine == 'increase' else slope


def _level_cause(level):
    detail = str(level.get('detail') or '')
    status = level.get('run_status')
    if status == 'blocked':
        if 'method_not_found' in detail:
            return 'method_not_found'
        if 'execution_disabled' in detail:
            return 'execution_disabled'
        if 'unresolved' in detail:
            return 'parameter_unresolved'
        if 'study_budget_exceeded' in detail:
            return 'study_budget_exceeded'
        if 'missing_required_parameter' in detail:
            return 'missing_required_parameter'
        return 'missing_required_parameter'
    if status == 'run_failed':
        return 'method_run_failed'
    if status == 'metric_invalid':
        return 'non_finite_metric'
    if status == 'metric_absent':
        return 'missing_implementation_output'
    if status == 'invalid_spec':
        return 'invalid_study_spec'
    return 'missing_implementation_output'


def _row(idx, lv, problem_detail=''):
    return {
        'level': idx + 1, 'parameter_value': lv.get('parameter_value'), 'run_status': lv.get('run_status'),
        'metric_value': lv.get('metric_value'), 'error': None, 'error_ratio': None, 'observed_order': None,
        'noise_floor': None, 'roundoff_limited': None, 'run_tag': lv.get('run_tag'),
        'output_sha256': lv.get('output_sha256'), 'detail': lv.get('detail') or problem_detail,
    }


def evaluate_study(study, levels):
    rec = {
        'study_id': study['study_id'], 'method': study['method'], 'parameter': study['parameter'],
        'metric': study['metric'], 'values_in_order': list(study.get('values') or []),
        'refine': study.get('refine'), 'reference_value': study.get('reference'),
        'reference_source': 'declared' if study.get('reference_fraction') is not None else 'finest_level',
        'claimed_order': study.get('claimed_order'), 'order_tolerance': study.get('order_tolerance'),
        'required': bool(study.get('required', False)),
        'status': 'invalid_study', 'cause': None, 'observed_order': None, 'fit_order': None,
        'order_gap': None, 'median_order': None, 'orders': [], 'stability': {'monotone': None, 'flags': []},
        'levels': [], 'locator': study.get('locator'), 'locator_text': study.get('locator_text', ''),
        'reference_locator': study.get('reference_locator'), 'note': study.get('note', ''), 'action': '',
    }
    problems = study.get('spec_problems') or []
    if problems:
        rec['cause'] = 'invalid_study_spec'
        fallback = {'parameter_value': None, 'run_status': 'invalid_spec', 'metric_value': None, 'run_tag': None, 'output_sha256': None}
        shown_values = study.get('values') or []
        rec['levels'] = []
        for idx in range(max(len(levels), len(shown_values))):
            base = levels[idx] if idx < len(levels) else dict(fallback, parameter_value=shown_values[idx])
            rec['levels'].append(_row(idx, base, ';'.join(problems)))
        rec['action'] = 'Fix the study specification: method, metric, one varied parameter, at least two distinct positive levels, numeric claimed_order and reference if needed.'
        return rec
    values_f = list(study.get('value_fractions') or [])
    ref_f = study.get('reference_fraction')
    missing = [lv for lv in levels if lv.get('run_status') != 'ok' or lv.get('metric_value') is None]
    if ref_f is None:
        for lv in reversed(levels):
            if lv.get('run_status') == 'ok' and lv.get('metric_value') is not None:
                candidate_ref = U.as_fraction(lv['metric_value'])
                ref_float_value = U.finite_float(candidate_ref) if candidate_ref is not None else None
                if ref_float_value is None:
                    continue
                ref_f = candidate_ref
                rec['reference_value'] = ref_float_value
                break
    level_rows = []
    errors = []
    orders = []
    usable = []
    prev_err = None
    prev_limited = False
    prev_val = None
    for idx, lv in enumerate(levels):
        row = _row(idx, lv)
        if lv.get('run_status') == 'ok' and lv.get('metric_value') is not None and ref_f is not None:
            val_f = U.as_fraction(lv['metric_value'])
            if val_f is not None:
                err_f = abs(val_f - ref_f)
                noise_f = _noise_floor(ref_f, val_f)
                row['error'] = U.finite_float(err_f)
                row['noise_floor'] = U.finite_float(noise_f)
                row['roundoff_limited'] = bool(err_f <= noise_f)
                val_param = values_f[idx] if idx < len(values_f) else None
                if prev_err is not None and val_param is not None and prev_val is not None and prev_val != val_param:
                    ratio = prev_val / val_param if prev_val > val_param else val_param / prev_val
                    row['error_ratio'] = U.finite_float(prev_err / err_f) if err_f > 0 else None
                    order = _order(prev_err, err_f, ratio)
                    row['observed_order'] = order
                    usable_pair = bool(order is not None and not row['roundoff_limited'] and not prev_limited)
                    orders.append({'from_level': idx, 'to_level': idx + 1, 'parameter_ratio': U.finite_float(ratio),
                                   'error_ratio': row['error_ratio'], 'observed_order': order,
                                   'roundoff_limited': bool(row['roundoff_limited']), 'usable': usable_pair})
                    if usable_pair:
                        usable.append(order)
                prev_err = err_f
                prev_limited = bool(row['roundoff_limited'])
                prev_val = val_param
                errors.append(err_f)
        level_rows.append(row)
    rec['levels'] = level_rows
    rec['orders'] = orders
    if missing:
        rec['status'] = 'missing_measurement'
        rec['cause'] = _level_cause(missing[0])
        rec['action'] = 'Resolve the failed or blocked level (see method_runs), then rerun the study.'
        return rec
    if ref_f is None:
        rec['status'] = 'invalid_study'
        rec['cause'] = 'missing_reference'
        rec['action'] = 'Declare a numeric reference value (exact or paper value) so errors and orders can be computed.'
        return rec
    flags = []
    if len(errors) < 2:
        flags.append('insufficient_levels')
    else:
        for i in range(1, len(errors)):
            if errors[i] > errors[i - 1]:
                flags.append('non_monotonic_error')
                break
    if any(row['roundoff_limited'] for row in level_rows[1:]):
        flags.append('roundoff_limited_fine_level')
    scale = max(Fraction(1), abs(ref_f))
    if any(err > scale for err in errors):
        flags.append('error_exceeds_reference_scale')
    monotone = None
    if errors and all(e is not None for e in errors):
        monotone = 'non_monotonic_error' not in flags
    rec['stability'] = {'monotone': monotone, 'flags': sorted(set(flags))}
    if usable:
        rec['observed_order'] = usable[-1]
        rec['median_order'] = sorted(usable)[len(usable) // 2]
    fit_points = []
    for idx, row in enumerate(level_rows):
        if row.get('roundoff_limited') is False and row.get('error') is not None and row['error'] > 0:
            param_val = values_f[idx] if idx < len(values_f) else None
            if param_val is not None:
                fit_points.append((param_val, U.as_fraction(row['error'])))
    if len(fit_points) >= 2:
        rec['fit_order'] = _fit_order(fit_points, study.get('refine', 'increase'))
    claimed = study.get('claimed_order')
    tol = study.get('order_tolerance')
    if claimed is not None and rec['observed_order'] is not None:
        rec['order_gap'] = U.finite_float(rec['observed_order'] - claimed)
    if claimed is None:
        rec['status'] = 'informational'
        rec['action'] = 'No claimed order to test; report the observed and fitted order as evidence.'
        return rec
    if study.get('order_tolerance_invalid'):
        rec['status'] = 'tolerance_invalid'
        rec['cause'] = 'invalid_tolerance'
        rec['action'] = 'Provide a non-negative numeric order_tolerance before judging the order.'
        return rec
    if tol is None:
        rec['status'] = 'tolerance_missing'
        rec['cause'] = 'tolerance_not_preregistered'
        rec['action'] = 'Declare order_tolerance before comparing the observed order with the claimed order.'
        return rec
    finest_limited = bool(level_rows[-1].get('roundoff_limited')) if level_rows else False
    if not usable or finest_limited:
        rec['status'] = 'indeterminate_roundoff_limited'
        rec['cause'] = 'floating_point_noise'
        rec['action'] = 'Errors reach the float64 noise floor at the finest level; use a coarser grid or compensated arithmetic before judging the order.'
        return rec
    if 'non_monotonic_error' in flags:
        rec['status'] = 'mismatch'
        rec['cause'] = 'non_monotonic_error'
        rec['action'] = 'Errors do not decrease monotonically with refinement; inspect pre-asymptotic levels, stability or the implementation before blaming the paper.'
        return rec
    if abs(rec['observed_order'] - claimed) <= tol:
        rec['status'] = 'match'
        rec['cause'] = None
        rec['action'] = ''
    else:
        rec['status'] = 'mismatch'
        rec['cause'] = 'order_outside_tolerance'
        rec['action'] = 'Observed asymptotic order differs from the claimed order beyond the pre-registered tolerance; check the implemented scheme, the stated norm and the paper table before concluding.'
    return rec


def summary_counts(records):
    counts = {'convergence_total': len(records), 'convergence_match': 0, 'convergence_mismatch': 0,
              'convergence_indeterminate': 0, 'convergence_missing': 0}
    for rec in records:
        status = rec.get('status')
        if status == 'match':
            counts['convergence_match'] += 1
        elif status == 'mismatch':
            counts['convergence_mismatch'] += 1
        elif status == 'indeterminate_roundoff_limited':
            counts['convergence_indeterminate'] += 1
        elif status == 'missing_measurement':
            counts['convergence_missing'] += 1
    return counts


def apply_verdict_conditions(verdict, records):
    required = [r for r in records if r.get('required')]
    if not required:
        return verdict
    matched = [r['study_id'] for r in required if r.get('status') == 'match']
    mismatched = [r['study_id'] for r in required if r.get('status') == 'mismatch']
    if matched:
        verdict['conditions'].append('convergence_match:' + ','.join(matched))
    if mismatched:
        verdict['conditions'].append('convergence_mismatch:' + ','.join(mismatched))
        if verdict.get('label') == 'reproduced':
            verdict['label'] = 'partially_reproduced'
            verdict['basis'].append('required convergence study mismatch: ' + ', '.join(mismatched))
    return verdict


def downgrade_confidence(confidence, records):
    required = [r for r in records if r.get('required')]
    weak = ('mismatch', 'indeterminate_roundoff_limited', 'missing_measurement', 'tolerance_missing', 'tolerance_invalid', 'invalid_study')
    if confidence == 'high' and any(r.get('status') in weak for r in required):
        return 'medium'
    return confidence


def naive_study_result(rec):
    if rec.get('status') not in ('match', 'mismatch', 'indeterminate_roundoff_limited', 'informational'):
        return {'status': 'missing_measurement', 'cause': None}
    errors = [row.get('error') for row in rec.get('levels', []) if row.get('run_status') == 'ok']
    if len(errors) < 2 or any(e is None for e in errors):
        return {'status': 'missing_measurement', 'cause': None}
    decreasing = all(errors[i] < errors[i - 1] for i in range(1, len(errors)))
    return {'status': 'match' if decreasing else 'mismatch', 'cause': None}


def csv_rows(records):
    rows = []
    for rec in records:
        for row in rec.get('levels', []):
            rows.append([rec.get('study_id'), rec.get('method'), rec.get('parameter'), rec.get('metric'),
                         row.get('level'), U.fmt(row.get('parameter_value'), 12), row.get('run_status'),
                         U.fmt(row.get('metric_value'), 12), U.fmt(row.get('error'), 12), U.fmt(row.get('error_ratio'), 12),
                         U.fmt(row.get('observed_order'), 12), U.fmt(row.get('noise_floor'), 12),
                         U.fmt(row.get('roundoff_limited')), rec.get('status'), rec.get('cause') or ''])
    return rows
