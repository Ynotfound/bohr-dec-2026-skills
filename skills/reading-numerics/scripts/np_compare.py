'''Claim comparison, environment checks, attribution and verdict rules for numrepro.'''
from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from fractions import Fraction
import math
import platform
import re
import sys

import np_util as U

NUM_LITERAL = re.compile(r'^[+-]?(?:\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$')
SPEC_CLAUSE = re.compile(r'^(==|!=|>=|<=|~=|>|<)\s*(\S+)$')
NUMBER_TEXT = re.compile(r'\d+')


def half_ulp_from_text(text):
    '''Half of the last displayed digit unit, as an exact Fraction.'''
    if text is None:
        return None, None
    s = str(text).strip().replace('_', '').replace(' ', '')
    m = NUM_LITERAL.match(s)
    if not m:
        return None, None
    frac = m.group(1) or ''
    exp = int(m.group(2) or 0)
    place = exp - len(frac)
    if abs(place) > 300:
        return None, None
    if place >= 0:
        half = Fraction(10 ** place, 2)
    else:
        half = Fraction(1, 2 * (10 ** (-place)))
    return half, place


MODE_ALIASES = {'sum': 'sum', 'additive': 'sum', 'combined': 'sum', 'max': 'max', 'either': 'max', 'or': 'max'}
DIRECTION_ALIASES = {
    'two_sided': 'two_sided', 'two-sided': 'two_sided', 'abs': 'two_sided', 'absolute': 'two_sided',
    'symmetric': 'two_sided', 'both': 'two_sided', 'exact': 'two_sided', 'equal': 'two_sided', '==': 'two_sided',
    'upper_bound': 'upper_bound', 'upper-bound': 'upper_bound', 'upper': 'upper_bound', 'upperbound': 'upper_bound',
    'max': 'upper_bound', 'at_most': 'upper_bound', 'le': 'upper_bound', '<=': 'upper_bound',
    'lower_bound': 'lower_bound', 'lower-bound': 'lower_bound', 'lower': 'lower_bound', 'lowerbound': 'lower_bound',
    'at_least': 'lower_bound', 'ge': 'lower_bound', '>=': 'lower_bound',
}


def parse_tolerance(raw, default_direction=None):
    diags = []
    if isinstance(raw, (int, float, str)) and not isinstance(raw, bool):
        scalar = U.as_fraction(raw)
        if scalar is not None and scalar >= 0:
            raw = {'abs': raw}
        else:
            return None, [U.diag('tolerance_invalid', 'scalar tolerance must be a non-negative number')]
    if not isinstance(raw, dict):
        return None, [U.diag('tolerance_invalid', 'tolerance must be an object with abs and/or rel')]
    abs_raw = U.pick(raw, ['abs', 'abs_tol', 'atol', 'absolute', 'abs_error', 'absolute_error'], 0)
    rel_raw = U.pick(raw, ['rel', 'rel_tol', 'rtol', 'relative', 'rel_error', 'relative_error'], 0)
    abs_frac = U.as_fraction(abs_raw if abs_raw is not None else 0)
    rel_frac = U.as_fraction(rel_raw if rel_raw is not None else 0)
    if abs_frac is None or abs_frac < 0:
        diags.append(U.diag('tolerance_invalid', 'abs tolerance must be a non-negative number'))
    elif U.finite_float(abs_frac) is None:
        diags.append(U.diag('tolerance_invalid', 'abs tolerance exceeds the float64 range'))
    if rel_frac is None or rel_frac < 0:
        diags.append(U.diag('tolerance_invalid', 'rel tolerance must be a non-negative number'))
    elif U.finite_float(rel_frac) is None:
        diags.append(U.diag('tolerance_invalid', 'rel tolerance exceeds the float64 range'))
    mode = str(raw.get('mode') or 'sum').strip().lower()
    mode = MODE_ALIASES.get(mode, mode)
    if mode not in ('sum', 'max'):
        diags.append(U.diag('tolerance_invalid', 'mode must be sum or max'))
    direction = U.pick(raw, ['direction', 'bound', 'relation'], None) or default_direction or 'two_sided'
    direction = DIRECTION_ALIASES.get(str(direction).strip().lower(), str(direction).strip().lower())
    if direction not in ('two_sided', 'upper_bound', 'lower_bound'):
        diags.append(U.diag('tolerance_invalid', 'direction must be two_sided, upper_bound or lower_bound'))
    if diags:
        return None, diags
    return {
        'abs': U.finite_float(abs_frac), 'rel': U.finite_float(rel_frac), 'abs_frac': abs_frac, 'rel_frac': rel_frac,
        'mode': mode, 'direction': direction,
    }, []


def normalize_claims(raw_claims, method_ids):
    diags = []
    claims = []
    seen = set()
    for idx, raw in enumerate(raw_claims or []):
        where = 'claims[%d]' % idx
        if not isinstance(raw, dict):
            diags.append(U.diag('claim_not_object', 'claim entry must be an object', where))
            continue
        metric = U.pick(raw, ['metric', 'name', 'key', 'quantity'])
        if metric is None or str(metric).strip() == '':
            diags.append(U.diag('claim_metric_missing', 'claim has no metric name; entry skipped', where))
            continue
        metric = str(metric).strip()
        method = U.pick(raw, ['method', 'method_id', 'candidate'])
        if method is None or str(method).strip() == '':
            if len(method_ids) == 1:
                method = method_ids[0]
            else:
                diags.append(U.diag('claim_method_missing', 'claim %s has no method id and candidates are ambiguous; kept for evidence only' % metric, where))
                method = ''
        method = str(method).strip()
        raw_id = U.pick(raw, ['id', 'claim_id'])
        claim_id = str(raw_id).strip() if raw_id not in (None, '') else ('%s::%s' % (method or '?', metric))
        base_id = claim_id
        counter = 2
        while claim_id in seen:
            claim_id = '%s#%d' % (base_id, counter)
            counter += 1
        seen.add(claim_id)
        value_text = U.pick(raw, ['value_text', 'literal', 'display', 'reported_text', 'printed', 'displayed'])
        value_raw = U.pick(raw, ['value', 'paper_value', 'reported_value', 'target', 'reported', 'claimed_value'])
        value_frac = None
        display_text = None
        for cand in (value_text, value_raw):
            if cand is None:
                continue
            frac = U.as_fraction(cand)
            if frac is not None:
                value_frac = frac
                display_text = str(cand).strip()
                break
        value_float = U.finite_float(value_frac) if value_frac is not None else None
        if display_text is None and value_text is not None:
            display_text = str(value_text).strip()
        if display_text is None and value_raw is not None:
            display_text = str(value_raw).strip()
        tolerance_raw = U.pick(raw, ['tolerance', 'tol', 'pre_registered_tolerance', 'preregistered_tolerance',
                                     'acceptance_tolerance', 'tolerance_preregistered', 'allowed_error', 'acceptance'], None)
        if tolerance_raw is None:
            inline_tol = {k: raw[k] for k in ('abs', 'rel', 'abs_tol', 'rel_tol', 'atol', 'rtol', 'mode', 'direction') if raw.get(k) is not None}
            if any(k in inline_tol for k in ('abs', 'rel', 'abs_tol', 'rel_tol', 'atol', 'rtol')):
                tolerance_raw = inline_tol
        direction = U.pick(raw, ['direction', 'bound', 'relation'], None)
        if direction is None and isinstance(tolerance_raw, dict):
            direction = tolerance_raw.get('direction')
        required = raw.get('required', True)
        if isinstance(required, str):
            required = required.strip().lower() not in ('false', 'no', '0')
        if raw.get('optional') in (True, 'true', 'yes', '1', 1):
            required = False
        required = bool(required)
        locator = U.pick(raw, ['locator', 'location', 'evidence', 'source'], None)
        quote = U.pick(raw, ['quote', 'evidence_quote', 'excerpt', 'verbatim', 'source_text'], '')
        claims.append({
            'claim_id': claim_id, 'method': method, 'metric': metric,
            'value': value_float,
            'value_fraction': value_frac, 'value_text': display_text,
            'value_valid': value_frac is not None and value_float is not None,
            'value_out_of_range': value_frac is not None and value_float is None,
            'tolerance_raw': tolerance_raw, 'direction': direction,
            'required': required, 'locator': locator, 'locator_text': U.locator_label(locator),
            'quote': U.clean_text(quote or '', 300),
            'note': U.clean_text(raw.get('note') or '', 300),
        })
    return claims, diags


def _attr(cause, confidence, evidence, action):
    return {'cause': cause, 'confidence': confidence, 'evidence': evidence, 'action': action}


def evaluate_claim(claim, lookup, tol_default, default_direction=None):
    rec = {
        'claim_id': claim['claim_id'], 'method': claim['method'], 'metric': claim['metric'],
        'required': bool(claim.get('required', True)),
        'paper_value': claim.get('value'), 'paper_value_text': claim.get('value_text'),
        'paper_interval': None, 'locator': claim.get('locator'),
        'locator_text': claim.get('locator_text', ''), 'quote': claim.get('quote', ''), 'note': claim.get('note', ''),
        'measured': None, 'diff': None, 'abs_err': None, 'rel_err': None,
        'allowed': None, 'margin': None, 'half_ulp': None, 'decimals': None, 'noise_floor': None,
        'direction': None, 'tolerance': None, 'tolerance_source': 'missing',
        'status': 'invalid_claim', 'cause': None, 'attribution': None,
        'alternative_matches': [],
    }
    if not claim.get('value_valid', False):
        if claim.get('value_out_of_range'):
            rec['cause'] = 'paper_value_out_of_range'
            rec['attribution'] = _attr('paper_value_out_of_range', 'open', [str(claim.get('value_text') or '')[:60]], 'Paper value is outside the float64 range; verify the transcription or rescale the unit, and keep it as text instead of forcing a float64 comparison.')
        else:
            rec['cause'] = 'paper_value_not_numeric'
            rec['attribution'] = _attr('paper_value_not_numeric', 'open', [claim.get('value_text') or ''], 'Transcribe the paper value with display digits and keep value_text; do not guess the number.')
        return rec
    ref_f = claim['value_fraction']
    rec['paper_value'] = claim.get('value')
    half_f, place = half_ulp_from_text(claim.get('value_text'))
    if place is not None:
        half_value = U.finite_float(half_f)
        if half_value is not None:
            rec['half_ulp'] = half_value
            rec['decimals'] = max(0, -place)
            lo_f = U.finite_float(ref_f - half_f)
            hi_f = U.finite_float(ref_f + half_f)
            if lo_f is not None and hi_f is not None:
                rec['paper_interval'] = [lo_f, hi_f]
    claim_tol = claim.get('tolerance_raw')
    if claim_tol is not None:
        tol_raw, tol_source = claim_tol, 'claim'
    elif tol_default is not None:
        tol_raw, tol_source = tol_default, 'policy'
    else:
        tol_raw, tol_source = None, 'missing'
    rec['tolerance_source'] = tol_source
    if claim.get('method') == '':
        rec['status'] = 'missing_measurement'
        rec['cause'] = 'method_not_found'
        rec['attribution'] = _attr('method_not_found', 'confirmed', [], 'Set the claim method id to one of the candidate methods, then rerun.')
        return rec
    info = lookup(claim['method'], claim['metric'])
    if not info.get('present'):
        rec['status'] = 'missing_measurement'
        reason = info.get('reason') or 'metric_absent'
        detail = info.get('detail') or ''
        if reason == 'method_not_found':
            cause = 'method_not_found'
            action = 'Check the method id against the candidates list; add the missing candidate or mark the claim unverifiable.'
        elif reason == 'blocked':
            if detail.startswith('execution_disabled'):
                cause = 'execution_disabled'
                action = 'Rerun without --no-exec so the candidate method is executed.'
            elif 'unresolved' in detail:
                cause = 'parameter_unresolved'
                action = 'Adjudicate the unresolved parameter conflict, then rerun the candidate.'
            else:
                cause = 'missing_required_parameter'
                action = 'Supply the required parameter with a source and locator, then rerun.'
        elif reason == 'run_failed':
            cause = 'method_run_failed'
            action = 'Inspect method_runs stderr_tail and exit_code, fix the candidate invocation, then rerun.'
        else:
            cause = 'missing_implementation_output'
            action = 'Check whether the candidate computes this metric under another name or whether the paper metric is not implemented.'
        rec['cause'] = cause
        rec['attribution'] = _attr(cause, 'confirmed', [detail] if detail else [], action)
        return rec
    measured_float = U.as_float(info.get('value'))
    if measured_float is None:
        rec['status'] = 'invalid_measurement'
        rec['cause'] = 'non_finite_metric'
        rec['attribution'] = _attr('non_finite_metric', 'confirmed', [str(info.get('value'))[:60]], 'Candidate emitted a non-numeric or non-finite metric; fix the method output.')
        return rec
    rec['measured'] = measured_float
    meas_f = U.as_fraction(measured_float)
    err_f = meas_f - ref_f
    abs_err_f = abs(err_f)
    rec['diff'] = U.finite_float(err_f)
    rec['abs_err'] = U.finite_float(abs_err_f)
    rec['rel_err'] = U.finite_float(abs_err_f / abs(ref_f)) if ref_f != 0 else None
    if tol_raw is None:
        rec['status'] = 'tolerance_missing'
        rec['cause'] = 'tolerance_not_preregistered'
        rec['attribution'] = _attr('tolerance_not_preregistered', 'open', [], 'Declare abs/rel tolerance (and mode/direction) in the case or claim before judging match.')
        return rec
    tol, tdiags = parse_tolerance(tol_raw, claim.get('direction') or default_direction)
    if tol is None:
        rec['status'] = 'tolerance_invalid'
        rec['cause'] = 'invalid_tolerance'
        rec['attribution'] = _attr('invalid_tolerance', 'open', [d['message'] for d in tdiags], 'Fix the tolerance object: non-negative abs/rel, mode sum|max, direction two_sided|upper_bound|lower_bound.')
        return rec
    direction = tol['direction']
    rec['direction'] = direction
    rec['tolerance'] = {'abs': tol['abs'], 'rel': tol['rel'], 'mode': tol['mode'], 'direction': direction}
    scaled = tol['rel_frac'] * abs(ref_f)
    allowed_f = max(tol['abs_frac'], scaled) if tol['mode'] == 'max' else tol['abs_frac'] + scaled
    rec['allowed'] = U.finite_float(allowed_f)
    if direction == 'two_sided':
        excess_f = abs_err_f - allowed_f
    elif direction == 'upper_bound':
        excess_f = err_f - allowed_f
    else:
        excess_f = -err_f - allowed_f
    rec['margin'] = U.finite_float(-excess_f)
    if excess_f <= 0:
        rec['status'] = 'match'
        rec['cause'] = None
        rec['attribution'] = {'cause': None, 'confidence': 'confirmed', 'evidence': [], 'action': ''}
        return rec
    half_value = half_f if half_f is not None else Fraction(0)
    if excess_f <= half_value:
        rec['status'] = 'indeterminate_within_paper_rounding'
        rec['cause'] = 'paper_rounding'
        rec['attribution'] = _attr('paper_rounding', 'confirmed', [
            'excess_over_allowed=' + U.fmt(U.finite_float(excess_f)), 'half_ulp=' + U.fmt(rec['half_ulp']),
        ], 'Paper display resolution cannot separate match from mismatch; request more digits or declare a tolerance no tighter than the rounding interval and keep the claim indeterminate.')
        return rec
    mag_f = max(Fraction(1), abs(ref_f), abs(meas_f))
    noise_f = mag_f * Fraction(1, 2 ** 47)
    rec['noise_floor'] = U.finite_float(noise_f)
    rec['status'] = 'mismatch'
    if abs_err_f <= noise_f:
        rec['cause'] = 'floating_point_noise'
        rec['attribution'] = _attr('floating_point_noise', 'confirmed', ['abs_err=' + U.fmt(U.finite_float(abs_err_f)), 'noise_floor=' + U.fmt(U.finite_float(noise_f))], 'Declared tolerance is below float64 noise for this magnitude; widen the tolerance to at least the noise floor or use compensated arithmetic.')
    return rec


RUNTIME_PROBES = {
    'python': lambda: platform.python_version(),
    'python_version': lambda: platform.python_version(),
    'implementation': lambda: platform.python_implementation(),
    'platform': lambda: sys.platform,
    'float_mode': lambda: 'ieee754-binary64',
    'floating_point_mode': lambda: 'ieee754-binary64',
    'system': lambda: platform.system(),
    'os': lambda: platform.system(),
    'machine': lambda: platform.machine(),
    'arch': lambda: platform.machine(),
    'architecture': lambda: platform.machine(),
}
PROBE_PACKAGES = ('numpy', 'scipy', 'pandas', 'torch', 'sklearn', 'scikit-learn', 'matplotlib', 'sympy', 'mpmath')


def _default_version_lookup(name):
    try:
        import importlib.metadata as metadata
        return metadata.version(name)
    except Exception:
        return None


def _probe_value(key, version_lookup=None):
    raw = str(key).strip()
    low = raw.lower()
    if low in RUNTIME_PROBES:
        try:
            return RUNTIME_PROBES[low]()
        except Exception:
            return None
    package = None
    if low.startswith('packages.') or low.startswith('package.'):
        package = raw.split('.', 1)[1]
    elif low.startswith('packages_') or low.startswith('package_'):
        package = raw.split('_', 1)[1]
    elif low in PROBE_PACKAGES:
        package = low
    if package:
        lookup = version_lookup or _default_version_lookup
        try:
            value = lookup(package)
        except Exception:
            value = None
        if value in (None, ''):
            return None
        return str(value)
    return None


def _observed_get(observed, key):
    if not isinstance(observed, dict):
        return None
    if key in observed:
        return observed[key]
    node = observed
    for part in str(key).split('.'):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def _observed_set(observed, key, value):
    parts = str(key).split('.')
    node = observed
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def with_runtime_probe(env_raw, version_lookup=None):
    # Fill missing required environment observables from the actual runtime.
    if not isinstance(env_raw, dict):
        return env_raw, {}
    required = env_raw.get('required', env_raw.get('requirements', {}))
    keys = []
    if isinstance(required, dict):
        keys = sorted(str(item) for item in required)
    elif isinstance(required, list):
        keys = [str(item.get('key')) for item in required if isinstance(item, dict) and item.get('key') is not None]
    observed = env_raw.get('observed', env_raw.get('snapshot', env_raw.get('actual', {})))
    if not keys or not isinstance(observed, dict):
        return env_raw, {}
    observed_copy = copy.deepcopy(observed)
    sources = {}
    for key in keys:
        if _observed_get(observed_copy, key) is not None:
            continue
        value = _probe_value(key, version_lookup)
        if value is None:
            continue
        _observed_set(observed_copy, key, value)
        sources[key] = 'runtime_probe'
    if not sources:
        return env_raw, {}
    copied = dict(env_raw)
    copied['observed'] = observed_copy
    return copied, sources


def _parse_version(value):
    if value is None:
        return None
    parts = NUMBER_TEXT.findall(str(value))
    if not parts:
        return None
    return tuple(int(p) for p in parts)


def _pad(left, right):
    size = max(len(left), len(right))
    return left + (0,) * (size - len(left)), right + (0,) * (size - len(right))


def _check_clause(obs, op, spec):
    spec_s = str(spec).strip()
    if op == '==' and spec_s.endswith('.*'):
        prefix = _parse_version(spec_s[:-2])
        if prefix is None or obs is None:
            return None
        obs_pad, pre_pad = _pad(obs, prefix)
        return obs_pad[:len(prefix)] == pre_pad[:len(prefix)]
    target = _parse_version(spec_s)
    if target is None:
        return None
    a, b = _pad(obs, target)
    if op == '==':
        return a == b
    if op == '!=':
        return a != b
    if op == '>=':
        return a >= b
    if op == '<=':
        return a <= b
    if op == '>':
        return a > b
    if op == '<':
        return a < b
    if op == '~=':
        if len(target) < 2:
            return None
        prefix = b[:-1]
        return a >= b and a[:len(prefix)] == prefix
    return None


def compare_spec(observed, spec):
    spec_text = str(spec).strip()
    obs_text = '' if observed is None else str(observed).strip()
    clauses = [c.strip() for c in spec_text.split(',') if c.strip()]
    if not clauses:
        return 'invalid_spec'
    has_op = any(re.match(r'^(==|!=|>=|<=|~=|>|<)', c) for c in clauses)
    if not has_op:
        if observed is None:
            return 'unknown'
        if obs_text == spec_text:
            return 'match'
        ov = _parse_version(obs_text)
        sv = _parse_version(spec_text)
        if ov is not None and sv is not None:
            left, right = _pad(ov, sv)
            if left == right:
                return 'match'
        return 'mismatch'
    parsed = []
    for clause in clauses:
        match = SPEC_CLAUSE.match(clause)
        if not match:
            return 'invalid_spec'
        parsed.append((match.group(1), match.group(2)))
    for op, ver in parsed:
        if op == '==' and ver.endswith('.*'):
            if _parse_version(ver[:-2]) is None:
                return 'invalid_spec'
        elif _parse_version(ver) is None:
            return 'invalid_spec'
    if observed is None:
        return 'unknown'
    obs_v = _parse_version(obs_text)
    if obs_v is None:
        return 'mismatch'
    for op, ver in parsed:
        ok = _check_clause(obs_v, op, ver)
        if ok is None:
            return 'invalid_spec'
        if not ok:
            return 'mismatch'
    return 'match'


HIGH_KEYS = ('python', 'seed', 'numpy', 'scipy', 'torch', 'float', 'backend', 'device', 'cuda', 'package')


def evaluate_environment(env_raw, observed_sources=None):
    diags = []
    findings = []
    if not env_raw:
        return findings, diags
    if not isinstance(env_raw, dict):
        return findings, [U.diag('environment_invalid', 'environment section must be an object with required and observed')]
    required = env_raw.get('required', env_raw.get('requirements', {}))
    observed = env_raw.get('observed', env_raw.get('snapshot', env_raw.get('actual', {}))) or {}
    requirements = []
    if isinstance(required, dict):
        for key in sorted(required):
            requirements.append({'key': str(key), 'spec': required[key]})
    elif isinstance(required, list):
        for idx, item in enumerate(required):
            if isinstance(item, dict) and item.get('key') is not None:
                requirements.append({'key': str(item['key']), 'spec': item})
            else:
                diags.append(U.diag('environment_requirement_invalid', 'requirement entry needs a key', 'environment.required[%d]' % idx))
    else:
        diags.append(U.diag('environment_invalid', 'environment.required must be an object or list'))
    if not isinstance(observed, dict):
        diags.append(U.diag('environment_invalid', 'environment.observed must be an object'))
        observed = {}

    def lookup_obs(key):
        if key in observed:
            return observed[key]
        node = observed
        for part in str(key).split('.'):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return None
        return node

    for req in requirements:
        key = req['key']
        raw_spec = req['spec']
        if isinstance(raw_spec, dict):
            spec = raw_spec.get('spec', raw_spec.get('value', raw_spec.get('version')))
            severity = raw_spec.get('severity')
            affects = raw_spec.get('affects', [])
            locator = raw_spec.get('locator') or raw_spec.get('location')
            note = raw_spec.get('note', '')
        else:
            spec = raw_spec
            severity = None
            affects = []
            locator = None
            note = ''
        if isinstance(affects, str):
            affects = [affects]
        if not isinstance(affects, list):
            affects = []
        affects = [str(a) for a in affects]
        if severity is None:
            low_key = key.lower()
            severity = 'high' if any(tag in low_key for tag in HIGH_KEYS) else 'medium'
        if spec is None or str(spec).strip() == '':
            diags.append(U.diag('environment_spec_missing', 'requirement %s has no spec' % key, 'environment.required.' + key))
            continue
        obs_val = lookup_obs(key)
        status = compare_spec(obs_val, spec)
        findings.append({
            'key': key, 'spec': str(spec), 'observed': obs_val, 'status': status,
            'severity': str(severity), 'affects': affects, 'locator': locator,
            'locator_text': U.locator_label(locator), 'note': U.clean_text(note, 240),
            'observed_source': (observed_sources or {}).get(key) or ('case' if obs_val is not None else None),
        })
    return findings, diags


def _attr(cause, confidence, evidence, action):
    return {'cause': cause, 'confidence': confidence, 'evidence': evidence, 'action': action}


def _env_applies(finding, rec):
    affects = finding.get('affects') or []
    if not affects:
        return True
    targets = {'*', 'all', rec.get('claim_id'), rec.get('metric'), rec.get('method')}
    return any(item in targets for item in affects)


def attribute_claim(rec, ctx):
    if rec.get('status') != 'mismatch' or rec.get('attribution') is not None:
        return rec
    alt_matches = (ctx.get('alt_matches') or {}).get(rec['claim_id'], [])
    if alt_matches:
        rec['cause'] = 'parameter_conflict_sensitive'
        rec['attribution'] = _attr('parameter_conflict_sensitive', 'confirmed', alt_matches, 'A documented alternative parameter value reproduces the claim; adjudicate the conflicting sources and record which value is authoritative before judging the paper.')
        return rec
    env_hits = [f for f in ctx.get('env_findings', []) if f.get('status') in ('mismatch', 'unknown', 'invalid_spec') and _env_applies(f, rec)]
    if env_hits:
        rec['cause'] = 'environment_mismatch'
        evidence = ['%s required %s observed %s (%s)' % (f['key'], f['spec'], f['observed'], f['status']) for f in env_hits]
        rec['attribution'] = _attr('environment_mismatch', 'suspected', evidence, 'Reproduce the declared environment or explain why the mismatch cannot affect this metric; rerun to confirm.')
        return rec
    method_info = ctx.get('method_info') or {}
    for pinned_key, actual_key in (('pinned_version', 'version'), ('pinned_commit', 'commit')):
        if method_info.get(pinned_key) and method_info.get(actual_key) and str(method_info[pinned_key]) != str(method_info[actual_key]):
            rec['cause'] = 'implementation_version_diff'
            rec['attribution'] = _attr('implementation_version_diff', 'suspected', ['candidate differs from the pinned version recorded for the paper'], 'Run the pinned commit or document the behavioural difference between versions.')
            return rec
    under = ctx.get('under_specified', [])
    if under:
        rec['cause'] = 'paper_under_specified'
        rec['attribution'] = _attr('paper_under_specified', 'suspected', ['self_assigned:' + name for name in under], 'The paper does not report these parameters; record them as self_assigned and test sensitivity.')
        return rec
    rec['cause'] = 'unexplained'
    rec['attribution'] = _attr('unexplained', 'open', [], 'Capture full inputs, outputs, candidate version and parameter table; escalate to manual review; do not claim the paper is wrong.')
    return rec


def compute_verdict(claims, env_findings, params_report, materials):
    req = [c for c in claims if c.get('required', True)]
    counts = {'claims_total': len(claims), 'required_total': len(req), 'match': 0, 'mismatch': 0, 'indeterminate_within_paper_rounding': 0, 'missing_measurement': 0, 'tolerance_missing': 0, 'invalid': 0}
    for rec in claims:
        status = rec.get('status')
        if status == 'match':
            counts['match'] += 1
        elif status == 'mismatch':
            counts['mismatch'] += 1
        elif status == 'indeterminate_within_paper_rounding':
            counts['indeterminate_within_paper_rounding'] += 1
        elif status == 'missing_measurement':
            counts['missing_measurement'] += 1
        elif status == 'tolerance_missing':
            counts['tolerance_missing'] += 1
        else:
            counts['invalid'] += 1
    req_counts = {'match': 0, 'mismatch': 0, 'indeterminate': 0, 'missing': 0, 'tolerance': 0, 'invalid': 0}
    for rec in req:
        status = rec.get('status')
        if status == 'match':
            req_counts['match'] += 1
        elif status == 'mismatch':
            req_counts['mismatch'] += 1
        elif status == 'indeterminate_within_paper_rounding':
            req_counts['indeterminate'] += 1
        elif status == 'missing_measurement':
            req_counts['missing'] += 1
        elif status == 'tolerance_missing':
            req_counts['tolerance'] += 1
        else:
            req_counts['invalid'] += 1
    high_env = [f for f in env_findings if f.get('severity') == 'high' and f.get('status') in ('mismatch', 'unknown', 'invalid_spec')]
    conflicts = params_report.get('conflicts', [])
    unresolved = [c['name'] for c in conflicts if c.get('resolution') == 'unresolved']
    for name in params_report.get('missing_required', []):
        if name not in unresolved:
            unresolved.append(name)
    blocking_missing = []
    resolved_conflicts = []
    for item in materials or []:
        if item.get('blocking') and str(item.get('status', '')).lower() in ('missing', 'not_provided', 'unavailable', 'absent'):
            blocking_missing.append(item.get('id'))
    for item in conflicts:
        if item.get('resolution') == 'resolved':
            resolved_conflicts.append(item['name'])
    reasons = []
    conditions = []
    if not req:
        label = 'cannot_determine'
        reasons.append('no required claims to evaluate')
    elif req_counts['match'] == 0:
        if req_counts['mismatch'] > 0:
            label = 'not_reproduced'
            reasons.append('no required claim matched and %d violated the pre-registered tolerance' % req_counts['mismatch'])
        else:
            label = 'cannot_determine'
            reasons.append('no required claim could be evaluated (missing measurements, tolerances or invalid values)')
    elif req_counts['mismatch'] or req_counts['missing'] or req_counts['indeterminate'] or req_counts['tolerance'] or req_counts['invalid']:
        label = 'partially_reproduced'
        parts = []
        for key, name in (('mismatch', 'mismatch'), ('missing', 'missing'), ('indeterminate', 'indeterminate'), ('tolerance', 'tolerance missing'), ('invalid', 'invalid')):
            if req_counts[key]:
                parts.append('%d %s' % (req_counts[key], name))
        reasons.append('%d/%d required claims matched; remaining: %s' % (req_counts['match'], len(req), ', '.join(parts)))
    elif high_env or unresolved or blocking_missing:
        label = 'partially_reproduced'
        reasons.append('all required claims matched but reproduction conditions are incomplete')
    else:
        label = 'reproduced'
        reasons.append('all %d required claims matched within the pre-registered tolerance' % len(req))
    if high_env:
        conditions.append('environment_mismatch:' + ','.join('%s=%s' % (f['key'], f['status']) for f in high_env))
    if unresolved:
        conditions.append('unresolved_parameters:' + ','.join(unresolved))
    if blocking_missing:
        conditions.append('blocking_materials_missing:' + ','.join(str(x) for x in blocking_missing))
    if resolved_conflicts and label == 'reproduced':
        conditions.append('resolved_parameter_conflicts:' + ','.join(sorted(set(resolved_conflicts))))
    return {'label': label, 'basis': reasons, 'conditions': conditions, 'counts': counts, 'required_counts': req_counts}


def compute_confidence(claims, env_findings, params_report):
    req = [c for c in claims if c.get('required', True)]
    unresolved = [c['name'] for c in params_report.get('conflicts', []) if c.get('resolution') == 'unresolved']
    for name in params_report.get('missing_required', []):
        if name not in unresolved:
            unresolved.append(name)
    if unresolved:
        return 'low'
    weak = 0
    for rec in req:
        if rec.get('status') in ('indeterminate_within_paper_rounding', 'missing_measurement', 'tolerance_missing', 'invalid_measurement', 'invalid_claim', 'tolerance_invalid'):
            weak += 1
    if req and weak * 2 > len(req):
        return 'low'
    env_unknown = [f for f in env_findings if f.get('status') in ('unknown', 'invalid_spec')]
    open_attr = [c for c in req if c.get('status') == 'mismatch' and (c.get('attribution') or {}).get('confidence') == 'open']
    if weak or env_unknown or open_attr:
        return 'medium'
    return 'high'


def naive_claim_result(rec):
    if rec.get('status') not in ('match', 'mismatch', 'indeterminate_within_paper_rounding'):
        return {'status': 'missing_measurement', 'cause': None}
    measured = rec.get('measured')
    paper = rec.get('paper_value')
    if measured is None or paper is None:
        return {'status': 'missing_measurement', 'cause': None}
    decimals = rec.get('decimals')
    if decimals is None:
        decimals = 9
    try:
        quantum = Decimal(1).scaleb(-int(decimals))
        left = Decimal(repr(float(measured))).quantize(quantum, rounding=ROUND_HALF_UP)
        right = Decimal(repr(float(paper))).quantize(quantum, rounding=ROUND_HALF_UP)
        same = left == right
    except (InvalidOperation, ValueError):
        same = False
    return {'status': 'match' if same else 'mismatch', 'cause': None}


def naive_verdict(naive_claims):
    statuses = [c['status'] for c in naive_claims]
    if not statuses:
        return 'cannot_determine'
    if all(s == 'match' for s in statuses):
        return 'reproduced'
    if all(s == 'missing_measurement' for s in statuses):
        return 'cannot_determine'
    return 'not_reproduced'
