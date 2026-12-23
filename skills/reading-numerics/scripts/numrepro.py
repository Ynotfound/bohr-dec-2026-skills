#!/usr/bin/env python3
'''numrepro: run and validate numerical methods from research-package cases.'''
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile

import np_compare as C
import np_params as P
import np_runner as R
import np_util as U

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(SKILL_ROOT, 'assets')
DEMO_CASE = os.path.join(ASSETS, 'demo_case.json')
MISSING_STATUSES = ('missing', 'not_provided', 'unavailable', 'absent', 'todo')


def _as_string_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(v) for v in value if v is not None]
    return []


def normalize_case(raw):
    if not isinstance(raw, dict):
        raise U.NumReproError('case file must contain a JSON object', [U.diag('case_not_object', 'top-level JSON must be an object')])
    diags = []
    raw_id = U.pick(raw, ['case_id', 'id', 'input_id'])
    case_id = str(raw_id) if raw_id not in (None, '') else 'unknown'
    if raw_id in (None, ''):
        diags.append(U.diag('case_id_missing', 'case has no case_id or id; using unknown'))
    methods_raw = U.pick(raw, ['methods', 'candidates', 'implementations'], [])
    if isinstance(methods_raw, dict):
        converted = []
        for key in sorted(methods_raw):
            spec = methods_raw[key]
            if isinstance(spec, dict):
                item = dict(spec)
                item.setdefault('id', key)
            elif isinstance(spec, str):
                item = {'id': key, 'path': spec}
            else:
                diags.append(U.diag('method_invalid', 'method spec must be an object or path string', 'methods.' + str(key)))
                continue
            converted.append(item)
        methods_raw = converted
    if not isinstance(methods_raw, list):
        raise U.NumReproError('methods must be a list or mapping', [U.diag('methods_invalid', 'methods section must be a list of method objects or a mapping id -> spec')])
    methods = []
    seen = set()
    for idx, item in enumerate(methods_raw):
        if not isinstance(item, dict):
            diags.append(U.diag('method_invalid', 'method entry must be an object', 'methods[%d]' % idx))
            continue
        mid = U.pick(item, ['id', 'method_id', 'name'])
        mid = str(mid).strip() if mid not in (None, '') else 'method_%d' % (idx + 1)
        base = mid
        counter = 2
        while mid in seen:
            mid = '%s#%d' % (base, counter)
            counter += 1
        seen.add(mid)
        entry = dict(item)
        entry['id'] = mid
        entry['params'] = [P.norm_name(x) for x in _as_string_list(U.pick(item, ['params', 'parameters', 'needs'], []))]
        methods.append(entry)
    claims_raw = U.pick(raw, ['claims', 'paper_claims', 'targets', 'reported_metrics', 'expected_metrics'], [])
    if claims_raw is None:
        claims_raw = []
    if not isinstance(claims_raw, list):
        raise U.NumReproError('claims must be a list', [U.diag('claims_invalid', 'claims section must be a list of claim objects')])
    params_raw = U.pick(raw, ['parameters', 'params', 'hyperparameters'], [])
    if isinstance(params_raw, dict):
        raise U.NumReproError('parameters must keep provenance', [U.diag('parameters_shape', 'parameters is an object; expected a list of {name, value, unit, source, locator} entries so provenance is not lost')])
    if not isinstance(params_raw, list):
        raise U.NumReproError('parameters must be a list', [U.diag('parameters_invalid', 'parameters section must be a list of entries')])
    alias_map = {}
    aliases_raw = raw.get('param_aliases') or {}
    if isinstance(aliases_raw, dict):
        for key, values in aliases_raw.items():
            target = P.norm_name(key)
            alias_map[target] = target
            for alias in _as_string_list(values):
                alias_map[P.norm_name(alias)] = target
    required_names = []
    for name in _as_string_list(raw.get('required_params')):
        key = P.norm_name(name)
        key = alias_map.get(key, key)
        if key and key not in required_names:
            required_names.append(key)
    tol_policy = U.pick(raw, ['tolerance_policy', 'tolerances'], None)
    tol_default = None
    tol_direction = None
    if isinstance(tol_policy, dict):
        tol_default = U.pick(tol_policy, ['default', 'defaults', 'global'], None)
        tol_direction = tol_policy.get('direction')
        if tol_default is None and ('abs' in tol_policy or 'rel' in tol_policy):
            tol_default = tol_policy
    elif tol_policy is not None:
        tol_default = tol_policy
    if tol_default is None and raw.get('default_tolerance') is not None:
        tol_default = raw.get('default_tolerance')
    env_raw = U.pick(raw, ['environment', 'env'], {}) or {}
    materials = []
    materials_raw = raw.get('materials') or []
    if isinstance(materials_raw, dict):
        for key in sorted(materials_raw):
            spec = materials_raw[key]
            item = dict(spec) if isinstance(spec, dict) else {'status': str(spec)}
            item.setdefault('id', key)
            materials.append(item)
    elif isinstance(materials_raw, list):
        for idx, item in enumerate(materials_raw):
            if isinstance(item, dict):
                entry = dict(item)
                entry.setdefault('id', 'material_%d' % (idx + 1))
                materials.append(entry)
            else:
                diags.append(U.diag('material_invalid', 'material entry must be an object', 'materials[%d]' % idx))
    elif materials_raw:
        diags.append(U.diag('materials_invalid', 'materials must be a list or mapping'))
    cleaned_materials = []
    for item in materials:
        raw_blocking = item.get('blocking', False)
        if isinstance(raw_blocking, str):
            blocking = raw_blocking.strip().lower() in ('true', 'yes', '1')
        else:
            blocking = bool(raw_blocking)
        status = str(item.get('status', 'unknown')).strip().lower()
        cleaned_materials.append({
            'id': str(item.get('id')), 'kind': str(item.get('kind') or item.get('type') or 'unspecified'),
            'status': status, 'present': status not in MISSING_STATUSES, 'blocking': blocking,
            'locator': item.get('locator'), 'locator_text': U.locator_label(item.get('locator')),
            'note': U.clean_text(item.get('note') or '', 300),
        })
    priority = raw.get('source_priority') or {}
    if not isinstance(priority, dict):
        priority = {}
    return {
        'case_id': case_id, 'methods': methods, 'claims_raw': claims_raw, 'params_raw': params_raw,
        'aliases': alias_map, 'required_names': required_names, 'tol_default': tol_default,
        'tol_direction': tol_direction, 'env': env_raw, 'materials': cleaned_materials,
        'priority': priority, 'diags': diags, 'raw': raw,
    }


def _build_sources(claim_records, params_report, env_findings, materials):
    sources = {}

    def add(locator, label, used_for):
        text = label or U.locator_label(locator)
        if not text:
            return
        item = sources.get(text)
        if item is None:
            item = {'text': text, 'locator': locator if isinstance(locator, dict) else ({'raw': locator} if locator else None), 'used_for': set()}
            sources[text] = item
        if used_for:
            item['used_for'].add(used_for)

    for rec in claim_records:
        add(rec.get('locator'), rec.get('locator_text', ''), 'claim:' + rec['claim_id'])
    for rec in params_report.get('resolved_global', []):
        add(rec.get('locator'), rec.get('locator_text', ''), 'parameter:' + rec['name'])
        for alt in rec.get('alternatives', []):
            add(alt.get('locator'), alt.get('locator_text', ''), 'parameter_alt:' + rec['name'])
        for cand in rec.get('candidates', []):
            add(cand.get('locator'), cand.get('locator_text', ''), 'parameter_conflict:' + rec['name'])
    for mid, items in sorted(params_report.get('resolved_by_method', {}).items()):
        for name in sorted(items):
            rec = items[name]
            add(rec.get('locator'), rec.get('locator_text', ''), 'parameter:' + mid + '.' + name)
    for finding in env_findings:
        add(finding.get('locator'), finding.get('locator_text', ''), 'environment:' + finding['key'])
    for item in materials:
        add(item.get('locator'), item.get('locator_text', ''), 'material:' + item['id'])
    if not sources and claim_records:
        fallback_key = 'case_input (no locator provided)'
        sources[fallback_key] = {'text': fallback_key, 'locator': None, 'used_for': set('claim:' + rec['claim_id'] for rec in claim_records)}
    return [{'text': key, 'locator': sources[key]['locator'], 'used_for': sorted(sources[key]['used_for'])} for key in sorted(sources)]


def _assemble_report(norm, claim_records, params_report, env_findings, method_runs, sensitivity_records, verdict, confidence, sources, material_records, diags, executed, case_meta):
    req_total = sum(1 for rec in claim_records if rec.get('required', True))
    summary = dict(verdict['counts'])
    summary.update({
        'required_total': req_total,
        'required_matched': sum(1 for rec in claim_records if rec.get('required', True) and rec['status'] == 'match'),
        'attributed_confirmed': sum(1 for rec in claim_records if (rec.get('attribution') or {}).get('confidence') == 'confirmed' and rec.get('cause')),
        'attributed_suspected': sum(1 for rec in claim_records if (rec.get('attribution') or {}).get('confidence') == 'suspected'),
        'attributed_open': sum(1 for rec in claim_records if (rec.get('attribution') or {}).get('confidence') == 'open'),
    })
    uncertainty = []
    for rec in claim_records:
        if rec['status'] != 'match':
            attr = rec.get('attribution') or {}
            uncertainty.append({'kind': 'claim', 'ref': rec['claim_id'], 'status': rec['status'], 'cause': rec.get('cause'), 'action': attr.get('action', '')})
    for finding in env_findings:
        if finding['status'] != 'match':
            uncertainty.append({'kind': 'environment', 'ref': finding['key'], 'status': finding['status'], 'cause': 'environment_mismatch', 'action': 'Rebuild the declared environment or justify the difference with evidence.'})
    for conflict in params_report.get('conflicts', []):
        uncertainty.append({'kind': 'parameter_conflict', 'ref': conflict['name'], 'status': conflict['resolution'], 'cause': 'parameter_conflict', 'action': 'Record the authoritative source and rerun; see sensitivity results.'})
    for name in params_report.get('missing_required', []):
        uncertainty.append({'kind': 'parameter_missing', 'ref': name, 'status': 'missing_required', 'cause': 'missing_required_parameter', 'action': 'Supply the value with a source and locator.'})
    for item in material_records:
        if not item['present']:
            uncertainty.append({'kind': 'material', 'ref': item['id'], 'status': item['status'], 'cause': 'material_missing', 'action': 'Register the missing material explicitly; do not substitute an unrelated source silently.'})
    limitations = [
        'Candidate methods are not the original authors code unless the case pins an upstream commit.',
        'The verdict covers only the listed claims and the recorded environment; metrics without pre-registered tolerances stay indeterminate.',
        'Float comparisons use exact decimal readings of repr-level values; sub-ulp behaviour inside a candidate cannot be recovered.',
        'Counterfactual sensitivity reruns are capped at 6 extra executions and only test documented alternative parameter values.',
    ]
    if not executed:
        limitations.append('Methods were not executed (--no-exec); no measured values are available.')
    return {
        'tool': U.TOOL, 'version': U.VERSION, 'schema': U.SCHEMA,
        'case_id': norm['case_id'], 'case': case_meta, 'executed': bool(executed),
        'runtime': R.runtime_info(), 'verdict': verdict, 'confidence': confidence,
        'summary': summary, 'claims': claim_records, 'parameters': params_report,
        'environment': {'findings': env_findings}, 'materials': material_records,
        'method_runs': method_runs, 'sensitivity': sensitivity_records, 'sources': sources,
        'uncertainty': uncertainty, 'limitations': limitations, 'diagnostics': diags,
        'change_log': ['generated by numrepro ' + U.VERSION + ' from the actual input case and executed candidate outputs'],
    }


def execute_pipeline(raw, case_path, workdir, do_exec=True, sensitivity=True):
    case_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else os.getcwd()
    norm = normalize_case(raw)
    diags = list(norm['diags'])
    method_ids = [m['id'] for m in norm['methods']]
    claims, cdiags = C.normalize_claims(norm['claims_raw'], method_ids)
    diags.extend(cdiags)
    params_report, contexts, pdiags = P.reconcile(norm['params_raw'], norm['methods'], norm['required_names'], norm['aliases'], norm['priority'])
    diags.extend(pdiags)
    method_runs = []
    metrics_by_method = {}
    run_status = {}
    blocked = {}
    method_by_id = {m['id']: m for m in norm['methods']}
    resolved_for = {}
    for method in norm['methods']:
        mid = method['id']
        resolved = contexts.get(mid) or contexts.get('global') or {}
        resolved_for[mid] = resolved
        if not do_exec:
            blocked[mid] = 'execution_disabled'
            run_status[mid] = 'blocked'
            method_runs.append(R.blocked_record(method, ['execution_disabled']))
            continue
        blockers = []
        for name in sorted(resolved):
            rec = resolved[name]
            needed = (name in norm['required_names']) or (name in method['params'])
            if not needed:
                continue
            if rec['status'] == 'unresolved_conflict':
                blockers.append('parameter_unresolved:' + name)
            elif rec['status'] == 'missing_required':
                blockers.append('missing_required_parameter:' + name)
        if blockers:
            blocked[mid] = ';'.join(blockers)
            run_status[mid] = 'blocked'
            method_runs.append(R.blocked_record(method, blockers))
            continue
        params_in = {}
        for name in sorted(resolved):
            rec = resolved[name]
            if rec['status'] == 'resolved':
                params_in[name] = rec['value']
        run = R.run_method(method, params_in, norm['case_id'], params_in.get('seed'), case_dir, workdir, run_tag='base')
        method_runs.append(run)
        run_status[mid] = run['status']
        if run['status'] == 'ok':
            metrics_by_method[mid] = run['metrics']

    def measured_for(mid, metric):
        if mid not in method_by_id:
            return {'present': False, 'reason': 'method_not_found'}
        if mid in blocked:
            return {'present': False, 'reason': 'blocked', 'detail': blocked[mid]}
        if mid not in metrics_by_method:
            return {'present': False, 'reason': 'run_failed', 'detail': run_status.get(mid, 'unknown')}
        metrics = metrics_by_method[mid]
        if metric not in metrics or metrics[metric] is None:
            return {'present': False, 'reason': 'metric_absent', 'detail': 'available=' + ','.join(sorted(metrics))}
        return {'present': True, 'value': metrics[metric]}

    claim_records = [C.evaluate_claim(claim, measured_for, norm['tol_default'], norm['tol_direction']) for claim in claims]

    sensitivity_records = []
    alt_matches = {}
    if sensitivity and do_exec:
        budget = 6
        for method in norm['methods']:
            mid = method['id']
            if mid in blocked:
                continue
            resolved = resolved_for.get(mid) or {}
            for name in sorted(resolved):
                rec = resolved[name]
                if not (name in norm['required_names'] or name in method['params'] or not method['params']):
                    continue
                if rec['status'] != 'resolved' or not rec['conflict']:
                    continue
                for alt_index, alt in enumerate(P.numeric_alternatives(rec, limit=3)):
                    if budget <= 0:
                        break
                    budget -= 1
                    alt_value = P.alternate_value(rec, alt)
                    params_alt = {}
                    for pname in sorted(resolved):
                        if resolved[pname]['status'] == 'resolved':
                            params_alt[pname] = resolved[pname]['value']
                    params_alt[name] = alt_value
                    run_tag = 'alt_%s_%d' % (P.norm_name(name), alt_index + 1)
                    run = R.run_method(method, params_alt, norm['case_id'], params_alt.get('seed'), case_dir, workdir, run_tag=run_tag)
                    method_runs.append(run)
                    matches = []
                    alt_claim_results = {}
                    if run['status'] == 'ok':
                        def alt_lookup(_mid, metric, _metrics=run['metrics']):
                            if metric in _metrics and _metrics[metric] is not None:
                                return {'present': True, 'value': _metrics[metric]}
                            return {'present': False, 'reason': 'metric_absent'}
                        for claim, base_rec in zip(claims, claim_records):
                            if claim['method'] != mid:
                                continue
                            alt_rec = C.evaluate_claim(claim, alt_lookup, norm['tol_default'], norm['tol_direction'])
                            alt_claim_results[claim['claim_id']] = alt_rec['status']
                            if alt_rec['status'] == 'match' and base_rec['status'] != 'match':
                                matches.append(claim['claim_id'])
                    alt_id = '%s:%s:%s' % (mid, name, alt.get('value_text') or alt.get('value'))
                    sensitivity_records.append({
                        'id': alt_id, 'method': mid, 'parameter': name, 'alternative_value': alt_value,
                        'alternative_source': alt.get('source'), 'alternative_unit': alt.get('unit', ''),
                        'alternative_locator_text': alt.get('locator_text', ''), 'run_status': run['status'],
                        'claim_results': alt_claim_results, 'matches': matches,
                    })
                    for claim_id in matches:
                        alt_matches.setdefault(claim_id, []).append({
                            'parameter': name, 'alternative_value': alt_value, 'unit': alt.get('unit', ''),
                            'source': alt.get('source'), 'locator_text': alt.get('locator_text', ''),
                        })
                if budget <= 0:
                    break
            if budget <= 0:
                break
    env_findings, ediags = C.evaluate_environment(norm['env'])
    diags.extend(ediags)
    for rec in claim_records:
        rec['alternative_matches'] = alt_matches.get(rec['claim_id'], [])
        method_info = method_by_id.get(rec['method']) or {}
        resolved = resolved_for.get(rec['method']) or contexts.get('global') or {}
        method_params = method_info.get('params') or []
        under_specified = []
        for name in sorted(resolved):
            prec = resolved[name]
            if prec.get('classification') == 'self_assigned' and (not method_params or name in method_params):
                under_specified.append(name)
        C.attribute_claim(rec, {
            'alt_matches': alt_matches, 'env_findings': env_findings,
            'method_info': method_info, 'under_specified': under_specified,
        })
    material_records = [
        {'id': m['id'], 'kind': m['kind'], 'status': m['status'], 'present': m['present'],
         'blocking': m['blocking'], 'locator': m.get('locator'),
         'locator_text': m.get('locator_text', ''), 'note': m.get('note', '')}
        for m in norm['materials']
    ]
    verdict = C.compute_verdict(claim_records, env_findings, params_report, material_records)
    confidence = C.compute_confidence(claim_records, env_findings, params_report)
    sources = _build_sources(claim_records, params_report, env_findings, material_records)
    if claim_records and sources and sources[0]['text'] == 'case_input (no locator provided)':
        diags.append(U.diag('source_locator_missing', 'no claim, parameter, environment or material locators were provided; sources fall back to the input case file'))
    case_meta = {
        'name': os.path.basename(case_path) if case_path else '',
        'sha256': U.sha256_text(U.canonical_json(raw)),
    }
    report = _assemble_report(norm, claim_records, params_report, env_findings, method_runs, sensitivity_records, verdict, confidence, sources, material_records, diags, do_exec, case_meta)
    return norm, report


def _md(value):
    text = U.clean_text(value if value is not None else '', 200)
    return text.replace('|', '/').replace('\n', ' ')


def render_markdown(report):
    verdict = report['verdict']
    lines = ['# numrepro report - ' + _md(report['case_id']), '']
    lines.append('- Verdict: **%s** (confidence: %s)' % (verdict['label'], report['confidence']))
    lines.append('- Executed: %s; tool: %s %s; runtime Python %s' % ('yes' if report['executed'] else 'no', report['tool'], report['version'], report['runtime'].get('python')))
    for reason in verdict.get('basis', []):
        lines.append('- Basis: ' + _md(reason))
    for condition in verdict.get('conditions', []):
        lines.append('- Condition: ' + _md(condition))
    lines.extend(['', '## Claims', '', '| claim | method | metric | paper | measured | abs_err | allowed | status | cause |', '| --- | --- | --- | --- | --- | --- | --- | --- | --- |'])
    for rec in report['claims']:
        paper = rec.get('paper_value_text') if rec.get('paper_value_text') is not None else U.fmt(rec.get('paper_value'))
        lines.append('| %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            _md(rec['claim_id']), _md(rec['method']), _md(rec['metric']), _md(paper),
            _md(U.fmt(rec.get('measured'))), _md(U.fmt(rec.get('abs_err'))), _md(U.fmt(rec.get('allowed'))),
            _md(rec['status']), _md(rec.get('cause') or '-')))
    lines.extend(['', '## Attributions and next actions', ''])
    for rec in report['claims']:
        attr = rec.get('attribution') or {}
        if rec['status'] != 'match' or rec.get('alternative_matches'):
            lines.append('- %s: cause=%s confidence=%s; %s' % (_md(rec['claim_id']), _md(rec.get('cause') or '-'), _md(attr.get('confidence') or '-'), _md(attr.get('action') or '')))
            for ev in attr.get('evidence') or []:
                lines.append('  - evidence: ' + _md(ev))
            for alt in rec.get('alternative_matches') or []:
                lines.append('  - alternative matches: %s=%s (%s, %s)' % (_md(alt.get('parameter')), _md(alt.get('alternative_value')), _md(alt.get('source')), _md(alt.get('locator_text'))))
    lines.extend(['', '## Parameters', '', '| name | value | unit | source | classification | status | locator |', '| --- | --- | --- | --- | --- | --- | --- |'])
    params = report['parameters']
    for rec in params.get('resolved_global', []):
        lines.append('| %s | %s | %s | %s | %s | %s | %s |' % (_md(rec['name']), _md(U.fmt(rec.get('value'))), _md(rec.get('unit')), _md(rec.get('source') or '-'), _md(rec.get('classification')), _md(rec.get('status')), _md(rec.get('locator_text') or '-')))
    for mid, items in sorted(params.get('resolved_by_method', {}).items()):
        for name in sorted(items):
            rec = items[name]
            lines.append('| %s.%s | %s | %s | %s | %s | %s | %s |' % (_md(mid), _md(name), _md(U.fmt(rec.get('value'))), _md(rec.get('unit')), _md(rec.get('source') or '-'), _md(rec.get('classification')), _md(rec.get('status')), _md(rec.get('locator_text') or '-')))
    lines.extend(['', '## Environment', '', '| key | required | observed | status | severity |', '| --- | --- | --- | --- | --- |'])
    for finding in report['environment'].get('findings', []):
        lines.append('| %s | %s | %s | %s | %s |' % (_md(finding['key']), _md(finding['spec']), _md(finding['observed'] if finding['observed'] is not None else 'not recorded'), _md(finding['status']), _md(finding['severity'])))
    lines.extend(['', '## Method runs', '', '| method | run | status | exit | metrics | output_sha256 |', '| --- | --- | --- | --- | --- | --- |'])
    for run in report['method_runs']:
        metric_text = ', '.join('%s=%s' % (k, U.fmt(v)) for k, v in sorted(run.get('metrics', {}).items())) or '-'
        lines.append('| %s | %s | %s | %s | %s | %s |' % (_md(run['method_id']), _md(run['run_tag']), _md(run['status']), _md(run.get('exit_code')), _md(metric_text), _md((run.get('output_sha256') or '-')[:12])))
    if report.get('sensitivity'):
        lines.extend(['', '## Sensitivity reruns', '', '| id | run | claims matched under alternative |', '| --- | --- | --- |'])
        for item in report['sensitivity']:
            lines.append('| %s | %s | %s |' % (_md(item['id']), _md(item['run_status']), _md(', '.join(item.get('matches') or []) or '-')))
    lines.extend(['', '## Materials', '', '| id | kind | status | blocking | note |', '| --- | --- | --- | --- | --- |'])
    for item in report['materials']:
        lines.append('| %s | %s | %s | %s | %s |' % (_md(item['id']), _md(item['kind']), _md(item['status']), 'yes' if item['blocking'] else 'no', _md(item.get('note') or '-')))
    lines.extend(['', '## Uncertainty and open items', ''])
    for item in report['uncertainty']:
        lines.append('- [%s] %s (%s): %s' % (_md(item['kind']), _md(item['ref']), _md(item['status']), _md(item.get('cause') or '-')))
    lines.extend(['', '## Sources', ''])
    for source in report['sources']:
        lines.append('- %s <- %s' % (_md(source['text']), _md(', '.join(source['used_for']))))
    lines.extend(['', '## Limitations', ''])
    for item in report['limitations']:
        lines.append('- ' + _md(item))
    if report.get('diagnostics'):
        lines.extend(['', '## Input diagnostics', ''])
        for item in report['diagnostics']:
            lines.append('- %s: %s (%s)' % (_md(item.get('code')), _md(item.get('message')), _md(item.get('where') or '-')))
    return '\n'.join(lines) + '\n'


def write_outputs(report, original_raw, outdir, base_result_path=None):
    os.makedirs(outdir, exist_ok=True)
    report_path = os.path.join(outdir, 'report.json')
    result_path = os.path.join(outdir, 'result.json')
    md_path = os.path.join(outdir, 'report.md')
    U.write_json(report_path, report)
    result = {}
    if base_result_path:
        base = U.load_json(base_result_path, 'base result')
        if not isinstance(base, dict):
            raise U.NumReproError('base result must be a JSON object', [U.diag('base_result_invalid', '--result input must contain a JSON object')])
        result = copy.deepcopy(base)
    elif isinstance(original_raw, dict):
        result = copy.deepcopy(original_raw)
    result['case_id'] = report['case_id']
    result['status'] = report['verdict']['label']
    result['verdict'] = report['verdict']
    result['reproduction'] = report
    result['uncertainty'] = report['uncertainty']
    result['sources'] = report['sources']
    result['change_log'] = report['change_log']
    U.write_json(result_path, result)
    U.write_text(md_path, render_markdown(report))
    return report_path, result_path, md_path


def cmd_inspect(args):
    raw = U.load_json(args.case, 'case file')
    if not isinstance(raw, dict):
        raise U.NumReproError('case file must contain a JSON object', [U.diag('case_not_object', 'top-level JSON must be an object')])
    norm = normalize_case(raw)
    known = {'case_id', 'id', 'input_id', 'methods', 'candidates', 'implementations', 'claims', 'paper_claims', 'targets', 'reported_metrics', 'expected_metrics', 'parameters', 'params', 'hyperparameters', 'required_params', 'param_aliases', 'tolerance_policy', 'tolerances', 'default_tolerance', 'environment', 'env', 'materials', 'source_priority', 'audit_expected'}
    unknown = sorted(k for k in raw if k not in known)
    methods_view = [{'id': m['id'], 'path': m.get('path') or m.get('script') or m.get('entry') or ('inline' if m.get('code') is not None else None), 'command': bool(m.get('command')), 'params': m.get('params', [])} for m in norm['methods']]
    env_required = norm['env'].get('required', {}) if isinstance(norm['env'], dict) else {}
    env_count = len(env_required) if isinstance(env_required, (dict, list)) else 0
    summary = {
        'case_id': norm['case_id'], 'case_file': os.path.basename(args.case),
        'methods': len(norm['methods']), 'method_list': methods_view,
        'claims': len(norm['claims_raw']), 'parameter_entries': len(norm['params_raw']),
        'required_params': norm['required_names'], 'tolerance_default': norm['tol_default'] is not None,
        'environment_requirements': env_count,
        'materials': len(norm['materials']),
        'missing_materials': [m['id'] for m in norm['materials'] if not m['present']],
        'unknown_top_level_keys': unknown,
        'diagnostics': norm['diags'],
    }
    if args.json:
        print(U.canonical_json(summary, pretty=True))
    else:
        print('case_id: ' + summary['case_id'])
        print('methods: %d (%s)' % (len(methods_view), ', '.join(m['id'] for m in methods_view) or '-'))
        print('claims: %d; parameter entries: %d; required params: %s' % (summary['claims'], summary['parameter_entries'], ', '.join(norm['required_names']) or '-'))
        print('tolerance default: %s; environment requirements: %d; materials: %d (missing: %s)' % ('yes' if summary['tolerance_default'] else 'no', env_count, len(norm['materials']), ', '.join(summary['missing_materials']) or 'none'))
        if unknown:
            print('unrecognized top-level keys: ' + ', '.join(unknown))
        for item in norm['diags']:
            print('diagnostic %s: %s (%s)' % (item['code'], item['message'], item.get('where', '-')))
    return 0


def cmd_run(args):
    raw = U.load_json(args.case, 'case file')
    outdir = args.out
    if os.path.exists(outdir) and os.listdir(outdir):
        raise U.NumReproError('output directory is not empty', [U.diag('outdir_not_empty', 'choose a new or empty output directory: ' + outdir)])
    norm, report = execute_pipeline(raw, args.case, outdir, do_exec=not args.no_exec, sensitivity=not args.no_sensitivity)
    write_outputs(report, raw, outdir, args.result)
    print('verdict: %s (confidence: %s)' % (report['verdict']['label'], report['confidence']))
    print('summary: ' + U.canonical_json(report['summary'], pretty=False))
    print('wrote report.json, result.json, report.md in ' + outdir)
    return 0


def cmd_demo(args):
    if not os.path.isfile(DEMO_CASE):
        raise U.NumReproError('demo case missing', [U.diag('demo_missing', 'assets/demo_case.json not found next to the scripts directory')])
    outdir = args.out
    if os.path.exists(outdir) and os.listdir(outdir):
        raise U.NumReproError('output directory is not empty', [U.diag('outdir_not_empty', 'choose a new or empty output directory: ' + outdir)])
    raw = U.load_json(DEMO_CASE, 'demo case')
    norm, report = execute_pipeline(raw, DEMO_CASE, outdir, do_exec=True, sensitivity=True)
    write_outputs(report, raw, outdir)
    print('synthetic demo case (fictional fixture, not an official case)')
    print('verdict: %s (confidence: %s)' % (report['verdict']['label'], report['confidence']))
    print('summary: ' + U.canonical_json(report['summary'], pretty=False))
    print('wrote report.json, result.json, report.md in ' + outdir)
    return 0


def _load_strict(path, label):
    text = U.read_text(path)

    def reject(token):
        raise ValueError('non-finite JSON token: ' + token)

    try:
        return json.loads(text, parse_constant=reject)
    except ValueError as exc:
        raise U.NumReproError(label + ' is not valid strict JSON', [U.diag('json_strict_error', str(exc), os.path.basename(path))])


def cmd_verify(args):
    failures = []
    warnings = []
    checks = []
    try:
        raw = U.load_json(args.case, 'case file')
    except U.NumReproError as exc:
        print(U.canonical_json({'ok': False, 'checks': [], 'failure_messages': [exc.message] + [d['message'] for d in exc.diagnostics], 'warnings': []}, pretty=True))
        return 3
    outdir = args.out
    paths = {name: os.path.join(outdir, name) for name in ('report.json', 'result.json', 'report.md')}
    for name, path in paths.items():
        if not os.path.isfile(path):
            failures.append('missing output file: ' + name)
    if failures:
        print(U.canonical_json({'ok': False, 'checks': checks, 'failure_messages': failures, 'warnings': warnings}, pretty=True))
        return 3
    try:
        report = _load_strict(paths['report.json'], 'report.json')
        result = _load_strict(paths['result.json'], 'result.json')
    except U.NumReproError as exc:
        print(U.canonical_json({'ok': False, 'checks': checks, 'failure_messages': [exc.message] + [d['message'] for d in exc.diagnostics], 'warnings': warnings}, pretty=True))
        return 3
    md_text = U.read_text(paths['report.md'])
    checks.append('files_present')
    if not isinstance(report, dict) or report.get('schema') != U.SCHEMA or report.get('tool') != U.TOOL:
        failures.append('report.json does not carry the numrepro schema/tool header')
    else:
        checks.append('schema_header')
    case_id = str(U.pick(raw, ['case_id', 'id', 'input_id'], 'unknown')) if isinstance(raw, dict) else 'unknown'
    if not isinstance(report, dict) or report.get('case_id') != case_id:
        failures.append('report case_id does not match the input case')
    else:
        checks.append('case_id_matches')
    if not isinstance(result, dict):
        failures.append('result.json is not a JSON object')
        result = {}
    else:
        checks.append('result_object')
        if result.get('case_id') != case_id:
            failures.append('result.json case_id does not match the input case')
        else:
            checks.append('result_case_id')
        if isinstance(raw, dict):
            missing_keys = sorted(k for k in raw if k not in result)
            changed = sorted(k for k in raw if k in result and k != 'case_id' and result.get(k) != raw.get(k))
            if missing_keys:
                failures.append('result.json dropped original case fields: ' + ', '.join(missing_keys))
            if changed:
                failures.append('result.json changed original case fields: ' + ', '.join(changed))
            if not missing_keys and not changed:
                checks.append('input_fields_preserved')
        if result.get('reproduction') != report:
            failures.append('result.json reproduction block differs from report.json')
        else:
            checks.append('result_embeds_report')
    claims = report.get('claims') if isinstance(report, dict) else None
    runs = report.get('method_runs') if isinstance(report, dict) else None
    params = report.get('parameters') if isinstance(report, dict) else None
    if isinstance(claims, list) and isinstance(runs, list) and isinstance(params, dict):
        counts = {}
        for rec in claims:
            key = rec.get('status') if isinstance(rec, dict) else 'invalid_record'
            counts[key] = counts.get(key, 0) + 1
        summary = report.get('summary') or {}
        expected_counts = {
            'claims_total': len(claims), 'match': counts.get('match', 0),
            'mismatch': counts.get('mismatch', 0),
            'indeterminate_within_paper_rounding': counts.get('indeterminate_within_paper_rounding', 0),
            'missing_measurement': counts.get('missing_measurement', 0),
            'tolerance_missing': counts.get('tolerance_missing', 0),
        }
        bad_counts = sorted(k for k, v in expected_counts.items() if summary.get(k) != v)
        if bad_counts:
            failures.append('summary counts inconsistent: ' + ', '.join(bad_counts))
        else:
            checks.append('summary_counts')
        bad_hashes = []
        for run in runs:
            if isinstance(run, dict) and run.get('status') == 'ok':
                digest = U.sha256_text(U.canonical_json(run.get('metrics') or {}))
                if digest != run.get('output_sha256'):
                    bad_hashes.append(str(run.get('method_id', '?')) + '/' + str(run.get('run_tag', '?')))
        if bad_hashes:
            failures.append('stored output hashes do not match stored metrics: ' + ', '.join(bad_hashes))
        else:
            checks.append('run_hashes')
        for rec in claims:
            if isinstance(rec, dict) and rec.get('status') != 'match' and not rec.get('locator_text'):
                warnings.append('claim without evidence locator: ' + str(rec.get('claim_id')))
        if claims and not report.get('sources'):
            failures.append('report has claims but the sources list is empty')
        else:
            checks.append('sources_present')
        if not report.get('uncertainty') and any(isinstance(rec, dict) and rec.get('status') != 'match' for rec in claims):
            failures.append('non-matching claims exist but the uncertainty list is empty')
        for token in ('NaN', 'Infinity'):
            if token in md_text:
                warnings.append('report.md mentions the token ' + token)
    else:
        failures.append('report.json is missing claims, parameters or method_runs')
    try:
        with tempfile.TemporaryDirectory(prefix='numrepro-verify-') as tmp:
            _norm, fresh = execute_pipeline(raw, args.case, tmp, do_exec=bool(report.get('executed')), sensitivity=True)
        if U.canonical_json(fresh, pretty=True) != U.canonical_json(report, pretty=True):
            failures.append('rerun produced a different report (non-deterministic output or stale report)')
        else:
            checks.append('deterministic_rerun')
    except U.NumReproError as exc:
        failures.append('rerun failed: ' + exc.message)
    ok = not failures
    print(U.canonical_json({'ok': ok, 'checks': checks, 'failure_messages': failures, 'warnings': warnings}, pretty=True))
    return 0 if ok else 3


def cmd_baseline(args):
    raw = U.load_json(args.case, 'case file')
    if not isinstance(raw, dict):
        raise U.NumReproError('case file must contain a JSON object', [U.diag('case_not_object', 'top-level JSON must be an object')])
    expected = raw.get('audit_expected')
    if not isinstance(expected, dict) or not isinstance(expected.get('claims'), dict):
        raise U.NumReproError('baseline needs synthetic audit annotations', [U.diag('baseline_no_expected', 'case has no audit_expected.claims block; baseline scoring only applies to synthetic self-test cases')])
    with tempfile.TemporaryDirectory(prefix='numrepro-base-') as tmp:
        norm, report = execute_pipeline(raw, args.case, tmp, do_exec=True, sensitivity=True)
    expected_claims = expected['claims']
    expected_overall = expected.get('overall_verdict')
    rows = []
    for rec in report['claims']:
        naive = C.naive_claim_result(rec)
        exp = expected_claims.get(rec['claim_id']) or {}
        rows.append({
            'claim_id': rec['claim_id'], 'naive': naive,
            'rigorous': {'status': rec['status'], 'cause': rec.get('cause')},
            'expected': {'status': exp.get('status'), 'cause': exp.get('cause')},
        })
    naive_overall = C.naive_verdict([row['naive'] for row in rows])
    rigorous_overall = report['verdict']['label']

    def score(key, overall):
        return {
            'overall': overall, 'overall_matches_expected': overall == expected_overall,
            'status_correct': sum(1 for row in rows if row[key]['status'] == row['expected']['status']),
            'cause_correct': sum(1 for row in rows if row[key]['status'] == row['expected']['status'] and row[key]['cause'] == row['expected']['cause']),
            'claims_total': len(rows),
            'overclaim_claims': [row['claim_id'] for row in rows if row[key]['status'] == 'match' and row['expected']['status'] not in ('match', None)],
            'wrong_causes': [row['claim_id'] for row in rows if row[key]['cause'] != row['expected']['cause']],
            'overall_overclaim': overall == 'reproduced' and expected_overall != 'reproduced',
        }

    summary = {
        'case_id': report['case_id'], 'synthetic': True,
        'note': 'self-test comparison on a synthetic fixture only; not an official score',
        'expected_overall': expected_overall,
        'naive': score('naive', naive_overall), 'rigorous': score('rigorous', rigorous_overall),
        'rows': rows,
    }
    print(U.canonical_json(summary, pretty=True))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog='numrepro', description='Run candidate numerical methods and validate paper claims against pre-registered tolerances.')
    parser.add_argument('--version', action='version', version='%(prog)s ' + U.VERSION)
    sub = parser.add_subparsers(dest='command')
    p_inspect = sub.add_parser('inspect', help='summarize a case file and list missing or unrecognized sections')
    p_inspect.add_argument('case')
    p_inspect.add_argument('--json', action='store_true')
    p_run = sub.add_parser('run', help='execute candidates, compare claims and write report.json/result.json/report.md')
    p_run.add_argument('case')
    p_run.add_argument('out')
    p_run.add_argument('--result', default=None, help='existing draft result.json to augment while preserving contract fields')
    p_run.add_argument('--no-exec', action='store_true', help='skip candidate execution (static reconciliation only)')
    p_run.add_argument('--no-sensitivity', action='store_true', help='skip counterfactual reruns for conflicted parameters')
    p_demo = sub.add_parser('demo', help='run the synthetic demo case shipped in assets/')
    p_demo.add_argument('out')
    p_verify = sub.add_parser('verify', help='recompute and verify outputs written by run/demo')
    p_verify.add_argument('case')
    p_verify.add_argument('out')
    p_base = sub.add_parser('baseline', help='compare naive rounding-equality checking with the rigorous pipeline on a synthetic fixture')
    p_base.add_argument('case')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    handlers = {'inspect': cmd_inspect, 'run': cmd_run, 'demo': cmd_demo, 'verify': cmd_verify, 'baseline': cmd_baseline}
    try:
        return handlers[args.command](args)
    except U.NumReproError as exc:
        print(U.canonical_json({'error': exc.message, 'diagnostics': exc.diagnostics}, pretty=True))
        return 2
    except OSError as exc:
        print(U.canonical_json({'error': 'os error', 'diagnostics': [U.diag('os_error', str(exc))]}, pretty=True))
        return 2


if __name__ == '__main__':
    sys.exit(main())
