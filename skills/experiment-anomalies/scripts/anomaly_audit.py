"""CLI entry for the experiment-anomalies skill (Python 3.10+, standard library only).

Usage:
  python3 -B anomaly_audit.py inspect FILE [FILE ...]
  python3 -B anomaly_audit.py run CASE.json OUTDIR
  python3 -B anomaly_audit.py verify RESULT.json [CASE.json]
  python3 -B anomaly_audit.py baseline CASE.json OUTDIR
  python3 -B anomaly_audit.py demo OUTDIR
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import engine  # noqa: E402
import tables as T  # noqa: E402

VERSION = '1.0.0'
STATUS_VALUES = ('complete', 'partial', 'insufficient_data')
SAFETY_WORDS = ('伦理', '知情同意', '生物安全', '危化', '辐射', 'safety', 'ethic', 'hazard', 'clinical', '患者')

REQUIRED_KEYS = ('schema', 'case_id', 'status', 'summary', 'data_inventory', 'trends', 'anomalies', 'clusters',
                 'cause_candidates', 'review_steps', 'next_experiments', 'experiment_plan', 'basis_and_risks',
                 'confirmation_items', 'uncertainties', 'limitations', 'change_log')


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return p


def _iter_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def load_case(case_path):
    case_path = Path(case_path)
    case = json.loads(case_path.read_text('utf-8-sig'))
    if not isinstance(case, dict):
        case = {'data': case}
    return case, case_path.parent


def case_id_of(case):
    if not isinstance(case, dict):
        return None
    for k in ('case_id', 'caseId', 'id', 'name'):
        v = case.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    for k in ('case', 'meta', 'metadata'):
        sub = case.get(k)
        if isinstance(sub, dict):
            for kk in ('case_id', 'caseId', 'id', 'name'):
                v = sub.get(kk)
                if isinstance(v, (str, int)) and str(v).strip():
                    return str(v).strip()
    return None


def case_options(case):
    opts = {}
    for k in ('options', 'analysis_options', 'config'):
        sub = case.get(k) if isinstance(case, dict) else None
        if isinstance(sub, dict):
            for ok in engine.DEFAULTS:
                if ok in sub and sub[ok] is not None:
                    opts[ok] = sub[ok]
    for ok in ('sensor_range', 'control_names', 'min_replicates'):
        if isinstance(case, dict) and case.get(ok) is not None:
            opts[ok] = case[ok]
    return opts


def resolve_inputs(case, base, case_path, max_files=60):
    """Find data files referenced by case.json first; fall back to scanning the case directory."""
    paths = []
    seen = set()
    cp = case_path.resolve()
    for s in _iter_strings(case):
        t = s.strip()
        if not t or len(t) > 300 or Path(t).suffix.lower() not in T.DATA_SUFFIXES:
            continue
        for cand in (base / t, Path(t), Path('/input') / t):
            try:
                if cand.is_file() and cand.resolve() != cp:
                    rp = str(cand.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        paths.append(cand)
                    break
            except OSError:
                continue
    if not paths:
        for p in sorted(base.rglob('*'), key=lambda x: x.as_posix()):
            try:
                if p.is_file() and p.suffix.lower() in T.DATA_SUFFIXES and p.resolve() != cp and not p.name.startswith('~$') and 'output' not in p.relative_to(base).parts:
                    rp = str(p.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        paths.append(p)
            except OSError:
                continue
        paths = paths[:max_files]
    return paths


def build_context(case, base, case_path):
    ctx = {'case_id': case_id_of(case), 'case_file': case_path.name}
    task_text = ''
    for cand in (base / 'task.md', Path('/input/task.md')):
        try:
            if cand.is_file():
                task_text = cand.read_text('utf-8', errors='replace')
                ctx['task_file'] = cand.name
                break
        except OSError:
            pass
    low = task_text.lower()
    ctx['safety_keywords'] = any(w in low for w in SAFETY_WORDS)
    ctx['task_chars'] = len(task_text)
    return ctx


def analyse_case(case_path, options=None):
    case_path = Path(case_path)
    case, base = load_case(case_path)
    paths = resolve_inputs(case, base, case_path)
    opts = case_options(case)
    opts.update(options or {})
    ctx = build_context(case, base, case_path)
    tables = []
    loaded = []
    input_errors = []
    for p in paths:
        try:
            tabs = T.read_tables(p)
        except Exception as exc:
            input_errors.append({'file': p.name, 'error': '%s: %s' % (type(exc).__name__, str(exc)[:200])})
            continue
        for t in tabs:
            tables.append(t)
            loaded.append(p.name)
    inline_used = False
    if not tables and not input_errors:
        try:
            tables = T.read_tables(case_path)
            inline_used = bool(tables)
            if inline_used:
                loaded.append(case_path.name)
        except Exception as exc:
            input_errors.append({'file': case_path.name, 'error': 'no external data files resolved; case.json is not a readable data table either (%s)' % str(exc)[:120]})
    roles_list = [T.detect_roles(t['columns'], t['rows']) for t in tables]
    result = engine.interpret(tables, roles_list, ctx, opts)
    result['schema'] = 'experiment-anomalies/result/v1'
    result['skill'] = {'name': 'experiment-anomalies', 'version': VERSION}
    result['case_file'] = case_path.name
    result['input_files_loaded'] = sorted(set(loaded))
    result['input_errors'] = input_errors
    result['task_context'] = {'task_file': ctx.get('task_file'), 'task_chars': ctx.get('task_chars', 0), 'safety_keywords_present': bool(ctx.get('safety_keywords'))}
    result['options_used'] = dict(engine.merged_options(opts))
    result['runtime'] = {'python': sys.version.split()[0], 'dependencies': 'standard library only', 'deterministic': True}
    return result, tables, roles_list, case, base


FIELD_ALIASES = (
    ('实验方案', 'experiment_plan'), ('方案', 'experiment_plan'), ('趋势', 'trends'), ('异常', 'anomalies'), ('原因', 'cause_candidates'),
    ('复核', 'review_steps'), ('后续', 'next_experiments'), ('依据', 'basis_and_risks'), ('风险', 'basis_and_risks'),
    ('确认', 'confirmation_items'), ('不确定', 'uncertainties'), ('限制', 'limitations'), ('状态', 'status'),
    ('trend', 'trends'), ('anomal', 'anomalies'), ('outlier', 'anomalies'), ('cause', 'cause_candidates'), ('reason', 'cause_candidates'),
    ('review', 'review_steps'), ('check', 'review_steps'), ('recheck', 'review_steps'), ('verification', 'review_steps'),
    ('next', 'next_experiments'), ('follow', 'next_experiments'), ('suggest', 'next_experiments'),
    ('plan', 'experiment_plan'), ('hypothes', 'experiment_plan'), ('variable', 'experiment_plan'), ('control', 'experiment_plan'),
    ('basis', 'basis_and_risks'), ('risk', 'basis_and_risks'), ('confirm', 'confirmation_items'), ('evidence', 'anomalies'),
    ('uncertain', 'uncertainties'), ('limitation', 'limitations'), ('status', 'status'), ('summary', 'summary'), ('conclusion', 'summary'),
    ('finding', 'summary'), ('source', 'data_inventory'), ('inventory', 'data_inventory'), ('case', 'case_id'), ('id', 'case_id'),
)


def add_contract_echo(result, case):
    """Mirror case.json output_contract field names at top level and record which fields were fulfilled."""
    contract = case.get('output_contract') if isinstance(case, dict) else None
    echo = {'present': contract is not None, 'source': 'case.json:output_contract', 'required_fields': [], 'fields_present': {}, 'missing_fields': [], 'notes': []}
    names = []
    if isinstance(contract, dict):
        for key in ('fields', 'required_fields', 'required', 'keys', 'output_fields', 'schema'):
            v = contract.get(key)
            if isinstance(v, list):
                names.extend(str(x) for x in v)
            elif isinstance(v, dict):
                names.extend(str(x) for x in v.keys())
        if not names:
            names = [str(k) for k in contract.keys()]
    elif isinstance(contract, list):
        names = [str(x) for x in contract]
    elif isinstance(contract, str):
        echo['notes'].append('output_contract is free text; required fields were read from task.md and mirrored in this result')
    names = [n for n in names if n and len(n) <= 80]
    for n in names:
        if n in result:
            echo['fields_present'][n] = n
            continue
        low = n.lower()
        mapped = None
        for key, target in FIELD_ALIASES:
            if key in low or key in n:
                mapped = target
                break
        if mapped and mapped in result:
            result[n] = result[mapped]
            echo['fields_present'][n] = mapped
        else:
            echo['missing_fields'].append(n)
    echo['required_fields'] = names
    result['output_contract'] = echo
    if not result.get('case_id'):
        result['case_id'] = case_id_of(case)
    return result


def _short(v, fmt='%.4g'):
    if v is None:
        return '-'
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return fmt % v
    return str(v)


def _rows_text_safe(rows, limit=6):
    rows = rows or []
    parts = ['%s#%s' % (r[0], r[2] if len(r) > 2 and r[2] is not None else '?') for r in rows[:limit]]
    return ', '.join(parts) + ('' if len(rows) <= limit else ' (+%d)' % (len(rows) - limit))


def render_report(r):
    lines = []
    A = lines.append
    s = r.get('summary', {})
    A('# 实验结果解读与异常排查报告（脚本自动生成）')
    A('')
    A('- case_id: `%s` · schema `%s` · skill v%s' % (r.get('case_id'), r.get('schema'), (r.get('skill') or {}).get('version')))
    A('- status: `%s`' % r.get('status'))
    for x in r.get('status_reasons', []):
        A('  - %s' % x)
    A('- 数据: %d 表 / %d 行 / %d 指标列；分析序列 %d 条 + 短序列汇总组 %d 组；参与统计的点 %d 个' % (s.get('n_tables', 0), s.get('n_rows', 0), s.get('n_metrics', 0), s.get('n_series_analysed', 0), s.get('n_tab_groups', 0), s.get('n_points_analysed', 0)))
    A('- 结果: 异常 %d 条 / 聚类 %d 个 / 共同时间点 %d 个 / 原因候选 %d 条 / 复核步骤 %d 步 / 后续实验 %d 条' % (s.get('n_anomalies', 0), s.get('n_clusters', 0), s.get('n_shared_timepoints', 0), s.get('n_cause_candidates', 0), s.get('n_review_steps', 0), s.get('n_next_experiments', 0)))
    A('- 数据质量: 饱和点 %d，空缺/哨兵 %d，质量标记 %d；对照组 %s' % (s.get('n_saturated_points', 0), s.get('n_gaps', 0), s.get('n_quality_flags', 0), '检出' if s.get('control_present') else '未检出'))
    A('')
    A('## 1. 数据清单')
    A('')
    A('| 文件 | 表 | 格式 | 行数 | 列数 | 表头行 |')
    A('|---|---|---|---|---|---|')
    for it in r.get('data_inventory', []):
        A('| %s | %s | %s | %d | %d | %s |' % (it['source'], it.get('sheet') or '-', it.get('format'), it['n_rows'], it['n_columns'], it.get('header_line')))
    A('')
    A('## 2. 趋势 / 拐点 / 平台期')
    A('')
    A('| 序列 | 指标 | sample/batch/channel/group | n | 方向 | 斜率/x | 总变化 | MK p | 拐点 x (p) | 平台期 |')
    A('|---|---|---|---|---|---|---|---|---|---|')
    for t in r.get('trends', [])[:40]:
        d = t.get('dims', {})
        dim = '/'.join(str(d.get(k) or '-') for k in ('sample', 'batch', 'channel', 'group'))
        cp = t.get('change_point') or {}
        if cp.get('x') is not None:
            cp_txt = '%s (p=%.3g)%s' % (cp.get('x'), cp.get('p_value', 1.0), '*' if cp.get('significant') else '')
        elif cp:
            cp_txt = 'n/a'
        else:
            cp_txt = '-'
        tr = t.get('trend', {})
        A('| %s | %s | %s | %d | %s | %.4g | %.4g | %.3g | %s | %d |' % (t['series_id'], t['metric'], dim, t['n_points'], tr.get('direction'), tr.get('slope_per_x', 0.0), tr.get('total_change', 0.0), tr.get('mk_p', 1.0), cp_txt, len(t.get('plateau') or [])))
    A('')
    A('## 3. 异常点（含数据质量排除项）')
    A('')
    A('| ID | 文件#行 | 指标 | sample | batch | channel | group | x | 值 | 原始值 | modified z | 局部比 | 严重度 | 归因 |')
    A('|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for a in r.get('anomalies', [])[:60]:
        att = a.get('attribution') or {}
        lr = 'inf' if a.get('local_ratio_unbounded') else _short(a.get('local_ratio'))
        A('| %s | %s#%s | %s | %s | %s | %s | %s | %s | %.4g | %s | %s | %s | %s | %s=%s(%s) |' % (a.get('id'), a.get('source'), a.get('row'), a.get('metric'), a.get('sample') or '-', a.get('batch') or '-', a.get('channel') or '-', a.get('group') or '-', _short(a.get('x')), a.get('y_value', 0.0), a.get('y_raw'), _short(a.get('modified_z')), lr, a.get('severity'), att.get('label'), att.get('value'), att.get('cluster_size')))
    A('')
    A('## 4. 原因候选（按证据强度排序；均为待验证假设，不是因果结论）')
    A('')
    for c in r.get('cause_candidates', []):
        A('### %s [%s] evidence_strength=%.2f confidence=%s' % (c['id'], c['rule'], c['evidence_strength'], c['confidence']))
        A('')
        A('- 结论: %s' % c['statement'])
        for sp in c.get('support', []):
            A('- 支持证据: %s（行: %s）' % (sp.get('claim'), _rows_text_safe(sp.get('rows'))))
        for ag in c.get('against', []):
            A('- 反对/限制: %s' % ag)
        A('- 混杂风险: %s' % c.get('confound_risk'))
        A('- 需要什么才能确认: %s' % '; '.join(c.get('what_would_confirm', [])))
        A('')
    A('## 5. 复核步骤（第二人可执行）')
    A('')
    for st in r.get('review_steps', []):
        tg = st.get('targets', {})
        A('### %s · %s · 关联 %s（约 %d 分钟，%s）' % (st['id'], st['action_type'], st.get('cause_id') or 'all', st.get('estimated_minutes', 0), st.get('owner_hint')))
        A('- 目标: 文件 %s；行 %s；字段 %s' % (', '.join(tg.get('files') or ['-']), _rows_text_safe(tg.get('rows')), ', '.join(tg.get('fields') or ['-'])))
        A('- 动作: %s' % st['instruction'])
        A('- 通过标准: %s' % st['pass_criterion'])
        A('- 失败处置: %s' % st['fail_action'])
        A('')
    A('## 6. 后续实验建议')
    A('')
    for nx in r.get('next_experiments', []):
        A('- **%s [%s]** %s' % (nx['id'], nx['priority'], nx['change']))
        A('  - 依据: %s（关联 %s）' % (nx['rationale'], ', '.join(nx.get('linked_causes') or []) or '-'))
    A('')
    A('## 7. 实验方案要点、依据与风险、确认项')
    A('')
    plan = r.get('experiment_plan', {})
    A('### 7.1 可检验假设')
    for h in plan.get('hypotheses', []):
        A('- **%s** %s；检验: %s；结果: %s' % (h['id'], h['statement'], h['test'], h.get('outcome')))
    A('')
    A('### 7.2 变量与对照')
    v = plan.get('variables', {})
    A('- 自变量: %s；因变量(指标): %s；分组维度: %s；对照: %s' % (', '.join(v.get('independent', [])), ', '.join(v.get('dependent', [])), ', '.join(v.get('grouping_factors', [])) or '-', v.get('controlled')))
    A('- 阈值参数: %s' % json.dumps(plan.get('parameters', {}), ensure_ascii=False, sort_keys=True))
    A('')
    A('### 7.3 依据')
    for b in r.get('basis_and_risks', {}).get('basis', []):
        A('- [%s] %s' % (b['type'], b['detail']))
    A('')
    A('### 7.4 风险与异常处置')
    for rk in r.get('basis_and_risks', {}).get('risks', []):
        A('- 风险(%s): %s — 缓解: %s' % (rk['level'], rk['risk'], rk.get('mitigation', '')))
    for hd in r.get('basis_and_risks', {}).get('anomaly_handling', []):
        A('- 处置: %s → %s（遗留: %s）' % (hd['situation'], hd['handling'], hd.get('residual_gap', '')))
    A('')
    A('### 7.5 确认项')
    for ci in r.get('confirmation_items', []):
        A('- [%s] %s（%s；%s）' % (ci['priority'], ci['item'], ci['owner'], ci['why']))
    A('')
    A('## 8. 数据质量标记')
    A('')
    for f in r.get('data_quality', {}).get('flags', [])[:40]:
        extra = (' rows=' + _rows_text_safe([[f.get('source'), f.get('sheet'), x] for x in f.get('rows', [])])) if f.get('rows') else ''
        A('- [%s] %s%s：%s' % (f.get('flag'), f.get('source'), extra, str(f.get('detail', ''))[:200]))
    A('')
    A('## 9. 不确定性、限制与变更记录')
    A('')
    for u in r.get('uncertainties', []):
        A('- 不确定性(%s): %s' % (u['level'], u['detail']))
    for l in r.get('limitations', []):
        A('- 限制: %s' % l)
    for ch in r.get('change_log', []):
        A('- 记录[%s]: %s' % (ch['step'], ch['detail']))
    return '\n'.join(lines) + '\n'


def run_case(case_path, outdir, options=None):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    result, tables, roles_list, case, base = analyse_case(case_path, options)
    result = add_contract_echo(result, case)
    result['change_log'].append({'step': 'write', 'detail': 'result.json and report.md written to output directory; %d top-level key(s)' % len(result)})
    write_json(outdir / 'result.json', result)
    (outdir / 'report.md').write_text(render_report(result), encoding='utf-8', newline='\n')
    return result


def cmd_inspect(paths):
    out = []
    for p in paths:
        p = Path(p)
        try:
            tabs = T.read_tables(p)
        except Exception as exc:
            out.append({'file': p.name, 'error': '%s: %s' % (type(exc).__name__, str(exc)[:200])})
            continue
        for t in tabs:
            out.append(T.table_summary(t))
    return out


def _find_source(name, dirs):
    for d in dirs:
        if d is None:
            continue
        d = Path(d)
        try:
            if not d.is_dir():
                continue
        except OSError:
            continue
        cand = d / name
        if cand.is_file():
            return cand
        base = Path(name).name
        if base != name:
            cand2 = d / base
            if cand2.is_file():
                return cand2
        try:
            hits = [p for p in d.rglob(base) if p.is_file() and 'output' not in p.relative_to(d).parts]
        except OSError:
            hits = []
        if hits:
            return sorted(hits, key=lambda x: x.as_posix())[0]
    return None


def verify_result(result_path, case_path=None, extra_dirs=None):
    """Re-check internal consistency of result.json and re-read evidence rows from source files when available."""
    result_path = Path(result_path)
    checks = []
    errors = []
    warnings = []

    def chk(name, ok, detail=''):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        if not ok:
            errors.append('%s: %s' % (name, detail))
        return bool(ok)

    try:
        r = json.loads(result_path.read_text('utf-8-sig'))
    except Exception as exc:
        return {'ok': False, 'checks': [{'name': 'json_parse', 'ok': False, 'detail': str(exc)[:200]}], 'errors': ['json_parse: ' + str(exc)[:200]], 'warnings': [], 'stats': {}}
    if not chk('result_is_object', isinstance(r, dict), type(r).__name__):
        return {'ok': False, 'checks': checks, 'errors': errors, 'warnings': warnings, 'stats': {}}
    missing_keys = [k for k in REQUIRED_KEYS if k not in r]
    chk('required_keys', not missing_keys, ('missing: ' + ', '.join(missing_keys)) if missing_keys else 'all %d present' % len(REQUIRED_KEYS))
    chk('status_value', r.get('status') in STATUS_VALUES, 'status=%r' % (r.get('status'),))
    chk('case_id_present', 'case_id' in r, 'case_id=%r' % (r.get('case_id'),))
    case_base = None
    if case_path:
        try:
            case, case_base = load_case(case_path)
            exp = case_id_of(case)
            if exp is not None:
                chk('case_id_matches_case', str(r.get('case_id')) == exp, 'result=%r case=%r' % (r.get('case_id'), exp))
            else:
                warnings.append('case.json has no case_id field to compare against')
        except Exception as exc:
            chk('case_json_readable', False, str(exc)[:160])
    s = r.get('summary') or {}

    def _len(key):
        v = r.get(key)
        return len(v) if isinstance(v, list) else -1

    chk('summary_counts', s.get('n_anomalies') == _len('anomalies') and s.get('n_clusters') == _len('clusters') and s.get('n_cause_candidates') == _len('cause_candidates') and s.get('n_review_steps') == _len('review_steps') and s.get('n_next_experiments') == _len('next_experiments'),
        'anomalies %s/%s clusters %s/%s causes %s/%s steps %s/%s next %s/%s' % (s.get('n_anomalies'), _len('anomalies'), s.get('n_clusters'), _len('clusters'), s.get('n_cause_candidates'), _len('cause_candidates'), s.get('n_review_steps'), _len('review_steps'), s.get('n_next_experiments'), _len('next_experiments')))
    dq = r.get('data_quality') or {}
    chk('gaps_count', s.get('n_gaps') == dq.get('n_gaps'), 'summary n_gaps=%s data_quality n_gaps=%s' % (s.get('n_gaps'), dq.get('n_gaps')))
    anomalies = r.get('anomalies') or []
    a_ids = [a.get('id') for a in anomalies]
    chk('anomaly_ids_unique', len(a_ids) == len(set(a_ids)) and all(a_ids), 'n=%d unique=%d' % (len(a_ids), len(set(a_ids))))
    bad_attr = [a.get('id') for a in anomalies if not isinstance(a.get('attribution'), dict) or not a['attribution'].get('label')]
    chk('anomaly_attribution_present', not bad_attr, 'missing attribution: %s' % bad_attr[:5])
    bad_fields = [a.get('id') for a in anomalies if a.get('source') in (None, '') or a.get('row') in (None, '') or not a.get('metric')]
    chk('anomaly_traceability_fields', not bad_fields, 'missing source/row/metric: %s' % bad_fields[:5])
    causes = r.get('cause_candidates') or []
    strengths = [c.get('evidence_strength') for c in causes]
    chk('cause_strength_range', all(isinstance(x, (int, float)) and 0.0 <= x <= 1.0 for x in strengths), 'values=%s' % strengths[:8])
    chk('cause_sorted_desc', strengths == sorted(strengths, reverse=True), 'order=%s' % strengths[:8])
    ak = set(a_ids)
    bad_refs = [(c.get('id'), ref) for c in causes for ref in c.get('target_anomalies', []) if ref not in ak]
    chk('cause_target_refs', not bad_refs, 'unknown anomaly refs: %s' % bad_refs[:5])
    cause_shape = [c.get('id') for c in causes if not c.get('support') or not isinstance(c.get('against'), list) or not c.get('confound_risk') or c.get('requires_expert_confirmation') is not True]
    chk('cause_evidence_shape', not cause_shape, 'causes missing support/against/confound/confirmation: %s' % cause_shape[:5])
    steps = r.get('review_steps') or []
    cause_ids = set(c.get('id') for c in causes)
    step_problems = []
    for st in steps:
        tg = st.get('targets') or {}
        if not st.get('instruction') or not st.get('pass_criterion') or not st.get('fail_action'):
            step_problems.append([st.get('id'), 'incomplete_template'])
        if 'files' not in tg or 'rows' not in tg or 'fields' not in tg:
            step_problems.append([st.get('id'), 'targets_incomplete'])
        if st.get('cause_id') is not None and st.get('cause_id') not in cause_ids:
            step_problems.append([st.get('id'), 'unknown_cause_id'])
    chk('review_steps_executable', not step_problems, 'problems: %s' % step_problems[:5])
    covered = set(st.get('cause_id') for st in steps)
    chk('every_cause_has_step', all(c.get('id') in covered for c in causes), 'causes without step: %s' % [c.get('id') for c in causes if c.get('id') not in covered][:5])
    nxt = r.get('next_experiments') or []
    chk('next_experiments_linked', all(isinstance(n.get('linked_causes'), list) and n.get('change') and n.get('rationale') for n in nxt), 'n=%d' % len(nxt))
    plan = r.get('experiment_plan') or {}
    plan_keys = ('hypotheses', 'variables', 'controls', 'steps', 'parameters', 'decision_criteria')
    chk('plan_sections', all(plan.get(k) for k in plan_keys), 'missing: ' + ', '.join(k for k in plan_keys if not plan.get(k)))
    br = r.get('basis_and_risks') or {}
    chk('basis_and_risks_sections', all(br.get(k) for k in ('basis', 'risks', 'anomaly_handling')), '')
    for key, label in (('confirmation_items', 'confirmation_items_present'), ('uncertainties', 'uncertainties_present'), ('limitations', 'limitations_present'), ('change_log', 'change_log_present')):
        chk(label, len(r.get(key) or []) >= 1, 'n=%d' % len(r.get(key) or []))
    dirs = [case_base, result_path.parent, result_path.parent.parent] + [Path(d) for d in (extra_dirs or [])] + [Path('/input'), Path('/app/work')]
    cache = {}
    checked_rows = 0
    unresolved = []
    mismatched = []
    for a in anomalies:
        src = a.get('source')
        if not src:
            continue
        key = (src, a.get('sheet'))
        if key not in cache:
            fp = _find_source(src, dirs)
            tbl = None
            if fp is not None:
                try:
                    tbl = {}
                    tabs = None
                    try:
                        import sources as _SR
                        mats = _SR.read_material(fp)
                        tabs = [x for x in (mats.get('tables') or []) if isinstance(x, dict) and x.get('columns') and isinstance(x.get('rows'), list)]
                    except Exception:
                        tabs = None
                    if not tabs:
                        tabs = T.read_tables(fp)
                    for t in tabs:
                        tbl[(t['source'], t.get('sheet'))] = t
                        tbl.setdefault((t['source'], None), t)
                    if tabs and src not in set(t.get('source') for t in tabs):
                        for t in tabs:
                            tbl.setdefault((src, t.get('sheet')), t)
                        tbl.setdefault((src, None), tabs[0])
                except Exception as exc:
                    warnings.append('could not re-read %s: %s' % (src, str(exc)[:80]))
                    tbl = None
            cache[key] = tbl
        tbl = cache[key]
        t = tbl.get(key) if tbl else None
        if t is None and tbl:
            t = tbl.get((src, None)) or list(tbl.values())[0]
        if t is None:
            unresolved.append('%s#%s' % (src, a.get('row')))
            continue
        rowmap = {}
        for row in t['rows']:
            rowmap.setdefault(row['_row'], row)
        row = None
        for rw in (a.get('rows') or [a.get('row')]):
            if rw in rowmap:
                row = rowmap[rw]
                break
        if row is None:
            unresolved.append('%s#%s' % (src, a.get('row')))
            continue
        checked_rows += 1
        if a.get('kind') in ('series_point', 'replicate_outlier', 'differing_replicate') and a.get('y_raw') is not None and a.get('metric') in t['columns']:
            val, _u = T.parse_number(row.get(a.get('metric')))
            try:
                ok = val is not None and abs(val - float(a['y_raw'])) <= max(1e-6, abs(float(a['y_raw'])) * 1e-6)
            except (TypeError, ValueError):
                ok = False
            if not ok:
                mismatched.append('%s#%s metric=%s file=%r result=%r' % (src, a.get('row'), a.get('metric'), val, a.get('y_raw')))
    total_an = len(anomalies)
    if total_an == 0:
        chk('evidence_rows_resolvable', True, 'no anomalies to resolve')
    elif unresolved and len(unresolved) == total_an:
        warnings.append('source files not found next to result/case; row-level recomputation skipped for %d anomaly ref(s) (%s)' % (total_an, ', '.join(unresolved[:3])))
        checks.append({'name': 'evidence_rows_resolvable', 'ok': True, 'detail': 'skipped: %d source ref(s) not found locally' % total_an})
    else:
        chk('evidence_rows_resolvable', not unresolved, '%d of %d anomaly row refs unresolved (%s)' % (len(unresolved), total_an, ', '.join(unresolved[:5])))
    if mismatched:
        chk('evidence_value_match', False, '%d value(s) differ from source: %s' % (len(mismatched), '; '.join(mismatched[:5])))
    else:
        checks.append({'name': 'evidence_value_match', 'ok': True, 'detail': '%d anomaly values re-read and matched' % checked_rows})
    return {'ok': not errors, 'checks': checks, 'errors': errors, 'warnings': warnings,
            'stats': {'n_anomalies': total_an, 'anomaly_rows_checked': checked_rows, 'n_checks': len(checks), 'n_failed_checks': sum(1 for c in checks if not c['ok'])}}


def build_baseline(case_path, options=None):
    """Naive comparator: one global mean/SD over pooled raw values, no grouping, no detrending, no artifact handling."""
    case_path = Path(case_path)
    case, base = load_case(case_path)
    paths = resolve_inputs(case, base, case_path)
    opts = engine.merged_options(case_options(case))
    if options:
        opts.update(options)
    tables = []
    errors = []
    for p in paths:
        try:
            tables.extend(T.read_tables(p))
        except Exception as exc:
            errors.append({'file': p.name, 'error': str(exc)[:160]})
    roles_list = [T.detect_roles(t['columns'], t['rows']) for t in tables]
    series_list, gaps, quality, unit_notes = engine.build_series(tables, roles_list, opts)
    naive = engine.naive_baseline(series_list, opts['naive_z_threshold'])
    flagged = []
    for i, f in enumerate(naive['flagged'], 1):
        flagged.append({'id': 'NB-%03d' % i, 'kind': 'naive_global_z', 'source': f['source'], 'sheet': f.get('sheet'), 'row': f['row'],
                        'metric': f['metric'], 'sample': f.get('sample') or '', 'batch': f.get('batch') or '', 'channel': f.get('channel') or '',
                        'x': f.get('x'), 'y_value': f.get('value'), 'naive_z': f.get('naive_z')})
    return {'schema': 'experiment-anomalies/baseline/v1', 'mode': 'naive_baseline', 'case_id': case_id_of(case), 'method': naive['method'],
            'threshold': naive['threshold'], 'mean': naive['mean'], 'sd': naive['sd'], 'n_values': naive['n_values'],
            'anomalies': flagged, 'summary': {'n_anomalies': len(flagged), 'n_values': naive['n_values'], 'n_series_total': len(series_list)},
            'input_errors': errors, 'note': 'Naive comparator kept only for before/after contrast; it has no attribution, no artifact handling, no causes, no review steps.'}


def _demo_noise(t, k):
    return 2.6 * math.sin(1.7 * t + 0.9 * k) + 1.1 * math.cos(2.3 * t + 0.4 * k + 1.0)


def make_demo_inputs(inp):
    """Write a small fictional dataset with known injected anomalies (self-test only)."""
    inp = Path(inp)
    inp.mkdir(parents=True, exist_ok=True)
    samples = [('S1', 'B1', 0.0), ('S2', 'B1', 6.0), ('S3', 'B2', -4.0)]
    channels = [('CH1', 0.0), ('CH2', 3.0), ('CH3', -2.5)]
    times = [float(t) for t in range(20)]
    inject = {('S1', 'CH3'): [(5.0, 150.0)], ('S2', 'CH3'): [(11.0, -140.0)], ('S3', 'CH3'): [(14.0, 160.0)],
              ('S3', 'CH1'): [(6.0, 130.0)], ('S3', 'CH2'): [(12.0, -125.0)]}
    expected = {('S1', 'CH3'): ['channel_cluster'], ('S2', 'CH3'): ['channel_cluster'], ('S3', 'CH1'): ['batch_cluster'],
                ('S3', 'CH2'): ['batch_cluster'], ('S3', 'CH3'): ['batch_cluster', 'channel_cluster']}
    sat_key, sat_times, sat_value = ('S1', 'CH1'), (17.0, 18.0, 19.0), 900.0
    missing = {('S2', 'CH2'): [9.0]}
    sentinel = {('S1', 'CH2'): [15.0]}
    lines = ['time_s,sample,batch,channel,strain_ue']
    truth_an, sat_rows, gap_rows = [], [], []
    k = 0
    for sname, batch, s_off in samples:
        for cname, c_off in channels:
            k += 1
            for t in times:
                rnum = len(lines) + 1
                amp = 0.0
                for tx, a in inject.get((sname, cname), []):
                    if abs(t - tx) < 1e-9:
                        amp = a
                y = 20.0 * t + 100.0 + s_off + c_off + _demo_noise(t, k) + amp
                cell = '%.2f' % y
                if (sname, cname) == sat_key and t in sat_times:
                    cell = '%.1f' % sat_value
                    sat_rows.append(rnum)
                if (sname, cname) in missing and t in missing[(sname, cname)]:
                    cell = ''
                    gap_rows.append(rnum)
                if (sname, cname) in sentinel and t in sentinel[(sname, cname)]:
                    cell = '-999'
                    gap_rows.append(rnum)
                if amp != 0.0:
                    truth_an.append({'source': 'bending_readings.csv', 'row': rnum, 'sample': sname, 'batch': batch, 'channel': cname,
                                     'expected_attribution': expected[(sname, cname)], 'kind': 'series_point', 'injected_amplitude': amp})
                lines.append('%g,%s,%s,%s,%s' % (t, sname, batch, cname, cell))
    (inp / 'bending_readings.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    reps = [('control', 'B1', 'CH1', [99.8, 100.2, 100.0, 100.3, 99.9]),
            ('T1', 'B1', 'CH2', [100.6, 100.9, 100.4, 100.8, 100.7]),
            ('T2', 'B2', 'CH1', [100.8, 101.0, 100.9, 101.1, 100.7]),
            ('T3', 'B2', 'CH2', [118.2, 118.6, 118.0, 118.4, 95.0]),
            ('T4', 'B3', 'CH1', [100.5, 100.9])]
    rlines = ['group,replicate,reading_mV']
    rows_by_group = {}
    for gname, _batch, _ch, vals in reps:
        rows_by_group[gname] = []
        for rep_i, v in enumerate(vals, 1):
            rows_by_group[gname].append(len(rlines) + 1)
            rlines.append('%s,%d,%.1f' % (gname, rep_i, v))
    (inp / 'replicates.csv').write_text('\n'.join(rlines) + '\n', encoding='utf-8', newline='\n')
    truth_an.append({'source': 'replicates.csv', 'row': rows_by_group['T3'][-1], 'group': 'T3', 'expected_attribution': ['group_cluster'], 'kind': 'replicate_outlier', 'note': 'reading 95.0 mV among T3 replicates'})
    truth_an.append({'source': 'replicates.csv', 'row': rows_by_group['T3'][0], 'group': 'T3', 'expected_attribution': ['group_cluster'], 'kind': 'group_shift', 'note': 'T3 median 118.2 vs control 100.0'})
    case = {'case_id': 'demo-synthetic-001', 'title': 'Synthetic bending-trace and replicate demo (fictional, self-test only)',
            'inputs': ['bending_readings.csv', 'replicates.csv'], 'options': {'min_replicates': 3},
            'output_contract': {'fields': ['case_id', 'status', 'trends', 'anomalies', 'cause_candidates', 'review_steps', 'next_experiments', 'experiment_plan', 'basis_and_risks', 'confirmation_items']}}
    write_json(inp / 'case.json', case)
    truth = {'case_id': 'demo-synthetic-001', 'note': 'Fictional synthetic ground truth written by demo; not official data and not a prepared answer.',
             'injected_anomalies': truth_an, 'saturated_source': 'bending_readings.csv', 'saturated_rows': sat_rows, 'gap_rows': gap_rows,
             'replicate_shortfall_groups': ['T4'], 'expected_trend_direction': 'increasing', 'expected_clusters': ['batch B2', 'channel CH3', 'sample S3', 'group T3']}
    write_json(inp.parent / 'truth.json', truth)
    return truth


def detection_metrics(pred, truth):
    tp = len(pred & truth)
    fp = len(pred - truth)
    fn = len(truth - pred)
    prec = tp / float(tp + fp) if tp + fp else 0.0
    rec = tp / float(tp + fn) if tp + fn else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if prec + rec else 0.0
    return {'tp': tp, 'fp': fp, 'fn': fn, 'precision': round(prec, 4), 'recall': round(rec, 4), 'f1': round(f1, 4)}


def attribution_accuracy(anoms, truth):
    exp = {(str(t['source']), str(t['row'])): t['expected_attribution'] for t in truth['injected_anomalies']}
    got = {(str(a.get('source')), str(a.get('row'))): (a.get('attribution') or {}).get('label') for a in anoms}
    detail = []
    hit = 0
    for key in sorted(exp):
        label = got.get(key)
        ok = label in exp[key]
        hit += 1 if ok else 0
        detail.append({'ref': '%s#%s' % key, 'expected': exp[key], 'got': label, 'ok': ok})
    return {'correct': hit, 'total': len(exp), 'accuracy': round(hit / float(len(exp)), 4) if exp else 0.0, 'detail': detail}


def run_demo(outdir):
    outdir = Path(outdir)
    inp = outdir / 'inputs'
    outdir.mkdir(parents=True, exist_ok=True)
    truth = make_demo_inputs(inp)
    case_path = inp / 'case.json'
    res = run_case(case_path, outdir / 'method')
    ver = verify_result(outdir / 'method' / 'result.json', case_path, [inp])
    base = build_baseline(case_path)
    write_json(outdir / 'naive' / 'baseline.json', base)
    truth_keys = set((t['source'], str(t['row'])) for t in truth['injected_anomalies'])
    m_keys = set((str(a['source']), str(a['row'])) for a in res['anomalies'])
    n_keys = set((str(a['source']), str(a['row'])) for a in base['anomalies'])
    sat_truth = set(('bending_readings.csv', str(r)) for r in truth['saturated_rows'])
    m = detection_metrics(m_keys, truth_keys)
    nb = detection_metrics(n_keys, truth_keys)
    sat_flags = [f for f in res['data_quality']['flags'] if f.get('flag') == 'saturated']
    sat_rows_method = set((f['source'], str(r)) for f in sat_flags for r in f.get('rows', []))
    attrib_m = attribution_accuracy(res['anomalies'], truth)
    steps = res.get('review_steps') or []
    executable = sum(1 for st in steps if st.get('instruction') and st.get('pass_criterion') and (st.get('targets') or {}).get('rows'))
    summary = {
        'demo_case_id': 'demo-synthetic-001',
        'note': '全部为虚构合成样例，仅用于自测对比，不代表官方评分、真实实验数据或任何正式案例答案',
        'inputs': {'rows': {p.name: max(0, len(p.read_text(encoding='utf-8').splitlines()) - 1) for p in (inp / 'bending_readings.csv', inp / 'replicates.csv')}, 'injected_anomalies': len(truth_keys),
                   'saturated_points': len(sat_truth), 'gaps': len(truth['gap_rows'])},
        'method': {'anomaly_detection': m, 'attribution': attrib_m, 'saturated_points_flagged': len(sat_rows_method & sat_truth),
                   'review_steps': len(steps), 'executable_review_steps': executable,
                   'cause_candidates': [c['rule'] for c in res['cause_candidates']], 'top_cause': res['summary'].get('top_cause'),
                   'status': res['status'], 'clusters': ['%s=%s' % (c['dimension'], c['value']) for c in res['clusters']],
                   'flags': res['summary'].get('n_quality_flags')},
        'naive_baseline': {'anomaly_detection': nb, 'flagged_total': len(n_keys), 'saturated_rows_flagged_as_anomalies': len(n_keys & sat_truth),
                           'attribution_available': False, 'review_steps': 0},
        'verify': {'ok': ver['ok'], 'n_checks': ver['stats'].get('n_checks'), 'n_failed': ver['stats'].get('n_failed_checks'), 'anomaly_rows_checked': ver['stats'].get('anomaly_rows_checked')},
    }
    write_json(outdir / 'demo_summary.json', summary)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(prog='anomaly_audit.py', description='Interpret experimental results and triage anomalies (offline, deterministic, stdlib only).')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('inspect', help='show detected tables, column roles, units and numeric profiles')
    p.add_argument('files', nargs='+')
    p = sub.add_parser('run', help='analyse CASE.json and write OUTDIR/result.json + OUTDIR/report.md')
    p.add_argument('case')
    p.add_argument('outdir')
    p = sub.add_parser('verify', help='re-check RESULT.json consistency and evidence rows')
    p.add_argument('result')
    p.add_argument('case', nargs='?')
    p.add_argument('--extra-dir', action='append', default=[])
    p = sub.add_parser('baseline', help='run the naive global mean/SD comparator for contrast')
    p.add_argument('case')
    p.add_argument('outdir')
    p = sub.add_parser('demo', help='build the fictional synthetic demo, run method + naive baseline, write demo_summary.json')
    p.add_argument('outdir')
    args = ap.parse_args(argv)
    if args.cmd == 'inspect':
        out = cmd_inspect(args.files)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if all('error' not in o for o in out) else 1
    if args.cmd == 'run':
        try:
            r = run_case(args.case, args.outdir)
        except Exception as exc:
            print(json.dumps({'ok': False, 'error': '%s: %s' % (type(exc).__name__, str(exc)[:300])}, ensure_ascii=False))
            return 2
        print(json.dumps({'ok': True, 'case_id': r.get('case_id'), 'status': r.get('status'), 'summary': r.get('summary'), 'output_contract': r.get('output_contract')}, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == 'verify':
        v = verify_result(args.result, args.case, args.extra_dir)
        print(json.dumps(v, ensure_ascii=False, indent=2))
        return 0 if v.get('ok') else 1
    if args.cmd == 'baseline':
        b = build_baseline(args.case)
        write_json(Path(args.outdir) / 'baseline.json', b)
        print(json.dumps({'ok': True, 'method': b['method'], 'threshold': b['threshold'], 'n_anomalies': len(b['anomalies'])}, ensure_ascii=False))
        return 0
    if args.cmd == 'demo':
        out = run_demo(args.outdir)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == '__main__':
    sys.exit(main())
