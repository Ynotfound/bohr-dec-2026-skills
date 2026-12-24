'''Subprocess runner for candidate numerical methods (offline, deterministic env).'''
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys

import np_util as U


def _safe_name(text):
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', str(text)) or 'run'


def _portable(text, case_dir, workdir):
    text = U.replace_prefix(text, workdir, '<work>')
    text = U.replace_prefix(text, case_dir, '<case>')
    text = U.replace_prefix(text, os.path.dirname(sys.executable), '<python>')
    return text


def _as_text(value):
    if value is None:
        return ''
    if isinstance(value, bytes):
        return value.decode('utf-8', errors='replace')
    return str(value)


def _base_record(method, run_tag):
    timeout = method.get('timeout', 60)
    try:
        timeout = float(timeout)
        if not (0 < timeout <= 300):
            timeout = 60.0
    except (TypeError, ValueError):
        timeout = 60.0
    return {
        'method_id': method.get('id', ''), 'run_tag': run_tag, 'status': 'pending',
        'exit_code': None, 'metrics': {}, 'metric_issues': [], 'blockers': [],
        'input_sha256': None, 'output_sha256': None, 'command': [],
        'script_sha256': None, 'script_bytes': None, 'params': {},
        'implicit_defaults': {}, 'missing_params': [],
        'stdout_tail': '', 'stderr_tail': '', 'timeout_s': timeout,
    }


def blocked_record(method, blockers, run_tag='base'):
    rec = _base_record(method, run_tag)
    rec['status'] = 'blocked'
    rec['blockers'] = list(blockers)
    return rec


def parse_output_payload(text):
    '''Return (payload dict or None, error string) from raw stdout text.'''
    stripped = text.strip()
    candidates = [stripped]
    for line in reversed(stripped.splitlines()):
        candidate = line.strip()
        if candidate.startswith('{') and candidate.endswith('}'):
            candidates.append(candidate)
            break
    for candidate in candidates:
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data, None
    return None, 'no JSON object found in candidate output'


def _sanitize_metrics(obj):
    metrics = {}
    issues = []
    raw = obj.get('metrics') if isinstance(obj.get('metrics'), dict) else None
    if raw is None:
        numeric_only = {k: v for k, v in obj.items() if isinstance(k, str) and k not in ('status', 'notes')}
        if numeric_only and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in numeric_only.values()):
            raw = numeric_only
    if raw is None:
        return metrics, ['missing_metrics_object']
    for key in sorted(raw):
        value = raw[key]
        number = U.as_float(value)
        if number is None:
            issues.append('metric_not_numeric:' + str(key))
            continue
        metrics[str(key)] = value if isinstance(value, int) and not isinstance(value, bool) else number
    if not metrics:
        issues.append('empty_metrics')
    return metrics, issues


def run_method(method, params, case_id, seed, case_dir, workdir, run_tag='base'):
    rec = _base_record(method, run_tag)
    mid = rec['method_id']
    runs_dir = os.path.join(workdir, 'runs')
    os.makedirs(runs_dir, exist_ok=True)
    stem = _safe_name('%s__%s' % (mid, run_tag))
    input_path = os.path.join(runs_dir, stem + '.input.json')
    output_path = os.path.join(runs_dir, stem + '.output.json')
    payload = {'case_id': case_id, 'method_id': mid, 'params': params, 'seed': seed, 'run_tag': run_tag}
    rec['params'] = dict(params)
    for pname in sorted(params):
        if pname not in payload:
            payload[pname] = params[pname]
    U.write_json(input_path, payload, pretty=False)
    rec['input_sha256'] = U.sha256_text(U.canonical_json(payload))
    script_path = None
    code_inline = method.get('code')
    if code_inline is not None:
        script_path = os.path.join(runs_dir, stem + '.inline.py')
        U.write_text(script_path, str(code_inline))
    else:
        raw_path = method.get('path') or method.get('script') or method.get('entry') or method.get('file') or method.get('file_path')
        if raw_path:
            script_path = str(raw_path) if os.path.isabs(str(raw_path)) else os.path.join(case_dir, str(raw_path))
    if script_path and os.path.isfile(script_path):
        try:
            with open(script_path, 'rb') as handle:
                blob = handle.read()
            rec['script_sha256'] = hashlib.sha256(blob).hexdigest()
            rec['script_bytes'] = len(blob)
        except OSError:
            pass
    base_cmd = method.get('command')
    if isinstance(base_cmd, str):
        base_cmd = [part for part in base_cmd.split() if part]
    if base_cmd:
        if not isinstance(base_cmd, list) or not base_cmd:
            rec['status'] = 'bad_spec'
            rec['stderr_tail'] = 'method command must be a non-empty list'
            return rec
        subs = {'{python}': sys.executable, '{input}': input_path, '{output}': output_path, '{script}': script_path or '', '{work}': workdir}
        cmd = []
        for part in base_cmd:
            text = str(part)
            for token, value in subs.items():
                text = text.replace(token, value)
            cmd.append(text)
    else:
        if not script_path or not os.path.isfile(script_path):
            rec['status'] = 'missing_script'
            rec['stderr_tail'] = 'candidate script not found: ' + _portable(str(script_path or ''), case_dir, workdir)
            return rec
        cmd = [sys.executable, '-B', script_path, input_path, output_path]
    cwd = workdir
    if script_path and os.path.isfile(script_path):
        cwd = os.path.dirname(os.path.abspath(script_path))
    cwd_override = method.get('cwd')
    if cwd_override:
        cwd = str(cwd_override) if os.path.isabs(str(cwd_override)) else os.path.join(case_dir, str(cwd_override))
    env = {
        'PYTHONUTF8': '1', 'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1',
        'TMP': workdir, 'TEMP': workdir, 'TMPDIR': workdir, 'PUBLIC_TMP': workdir,
        'PATH': os.environ.get('PATH', ''),
    }
    if os.environ.get('SYSTEMROOT'):
        env['SYSTEMROOT'] = os.environ['SYSTEMROOT']
    extra_env = method.get('env') or {}
    if isinstance(extra_env, dict):
        for key, value in extra_env.items():
            if isinstance(key, str) and value is not None:
                env[key] = str(value)
    rec['command'] = [_portable('<python>' if part == sys.executable else part, case_dir, workdir) for part in cmd]
    try:
        cp = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, timeout=rec['timeout_s'], encoding='utf-8', errors='replace')
    except subprocess.TimeoutExpired as exc:
        rec['status'] = 'timeout'
        rec['stdout_tail'] = U.clean_text(_portable(_as_text(exc.stdout), case_dir, workdir), 300)
        rec['stderr_tail'] = U.clean_text(_portable(_as_text(exc.stderr) or 'timeout after %ss' % rec['timeout_s'], case_dir, workdir), 500)
        return rec
    except OSError as exc:
        rec['status'] = 'launch_error'
        rec['stderr_tail'] = U.clean_text(_portable(str(exc), case_dir, workdir), 500)
        return rec
    rec['exit_code'] = cp.returncode
    rec['stdout_tail'] = U.clean_text(_portable(cp.stdout or '', case_dir, workdir), 300)
    rec['stderr_tail'] = U.clean_text(_portable(cp.stderr or '', case_dir, workdir), 500)
    payload_out = None
    parse_error = None
    if os.path.isfile(output_path) and os.path.getsize(output_path) > 0:
        try:
            with open(output_path, encoding='utf-8-sig') as handle:
                data = json.loads(handle.read())
            if isinstance(data, dict):
                payload_out = data
            else:
                parse_error = 'output file is not a JSON object'
        except (OSError, ValueError) as exc:
            parse_error = 'output file unreadable: ' + exc.__class__.__name__
    if payload_out is None:
        payload_out, stdout_err = parse_output_payload(cp.stdout or '')
        if payload_out is None:
            parse_error = parse_error or stdout_err
    if cp.returncode != 0:
        rec['status'] = 'error'
        if parse_error:
            rec['metric_issues'].append(parse_error)
        return rec
    if payload_out is None:
        rec['status'] = 'bad_output'
        rec['metric_issues'].append(parse_error or 'no metrics')
        return rec
    metrics, issues = _sanitize_metrics(payload_out)
    rec['metrics'] = metrics
    rec['metric_issues'] = issues
    if not metrics:
        rec['status'] = 'bad_output'
    else:
        rec['status'] = 'ok'
        rec['output_sha256'] = U.sha256_text(U.canonical_json(metrics))
    return rec


def runtime_info():
    return {
        'python': platform.python_version(),
        'implementation': platform.python_implementation(),
        'platform': sys.platform,
        'float_mode': 'ieee754-binary64',
    }
