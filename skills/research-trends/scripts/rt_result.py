'''Build result.json, verify it against a fresh computation, naive baseline and report.'''
from __future__ import annotations

import json
import re

from rt_evid import find_gaps, select_representatives
from rt_io import (DEFAULT_BASIS_PRIORITY, collect_corpus, dedupe, dump_json, norm_key, norm_text,
                   normalize_corpus)
from rt_topics import assign_topics, build_stages, classify_topic, topic_tables
from rt_trend import analyze_trends

SCHEMA_VERSION = 'research-trends/1.0'
CONTRACT_KEYS = ('output_contract', 'output', 'required_output', 'contract', 'output_format')
LIST_CONTRACT_KEYS = ('required_fields', 'fields', 'sections', 'must_include', 'required', 'include', 'keys')
PROTOCOL_KEYS = ('search_protocol', 'search_scope', 'query', 'search_query', 'search', 'protocol',
                 'coverage', 'search_string', 'queries')
QUESTION_KEYS = ('research_question', 'question', 'title', 'topic', 'objective', 'goal', 'task')
CONTRACT_ALIASES = {
    'summary': 'summary', 'conclusion': 'summary', 'conclusions': 'summary', 'overview': 'summary',
    'research_question': 'research_question', 'question': 'research_question',
    'scope': 'scope', 'search_scope': 'scope', 'search_protocol': 'scope', 'methods': 'scope', 'method': 'scope',
    'screening': 'screening', 'screening_log': 'screening', 'screening_criteria': 'screening',
    'evidence_matrix': 'evidence_matrix', 'evidence': 'evidence_matrix', 'literature': 'evidence_matrix',
    'included_studies': 'evidence_matrix', 'records': 'evidence_matrix',
    'time_trends': 'time_trends', 'trends': 'time_trends', 'trend_analysis': 'time_trends',
    'temporal_trends': 'time_trends', 'annual_counts': 'time_trends', 'trend': 'time_trends',
    'topic_evolution': 'topic_evolution', 'topics': 'topic_evolution', 'thematic_evolution': 'topic_evolution',
    'evolution': 'topic_evolution', 'themes': 'topic_evolution',
    'representative_works': 'representative_works', 'representatives': 'representative_works',
    'representative_papers': 'representative_works', 'key_papers': 'representative_works',
    'representative_work': 'representative_works',
    'research_gaps': 'research_gaps', 'gaps': 'research_gaps', 'gap_analysis': 'research_gaps',
    'research_gap': 'research_gaps',
    'claims': 'claims', 'evidence_links': 'claims', 'claim_evidence': 'claims',
    'uncertainty': 'uncertainty', 'uncertainties': 'uncertainty', 'limitations': 'uncertainty',
    'verification': 'verification', 'self_check': 'verification', 'checks': 'verification',
    'change_log': 'change_log', 'changes': 'change_log',
    'case_id': 'case_id', 'caseid': 'case_id', 'status': 'status', 'issues': 'issues',
}


def effective_config(cfg, case):
    merged = dict(cfg or {})
    if isinstance(case, dict) and isinstance(case.get('config'), dict):
        merged.update(case['config'])
    return merged


def field_key(name):
    return norm_key(name).replace(' ', '_').replace('-', '_')


def pick_text(obj, keys):
    if not isinstance(obj, dict):
        return ''
    for key in keys:
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return ' '.join(val.split())
        if isinstance(val, dict):
            for sub in ('question', 'text', 'title', 'statement'):
                if isinstance(val.get(sub), str) and val[sub].strip():
                    return ' '.join(val[sub].split())
    return ''


def _name_of(item):
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ('name', 'field', 'key', 'id'):
            if isinstance(item.get(key), str) and item[key].strip():
                return item[key].strip()
    return ''


def collect_contract_fields(case):
    if not isinstance(case, dict):
        return []
    contract = None
    for key in CONTRACT_KEYS:
        if key in case and case[key] not in (None, '', [], {}):
            contract = case[key]
            break
    if contract is None:
        return []
    names = []
    if isinstance(contract, str):
        names = [p.strip() for p in re.split(r'[,\n;，；]', contract) if p.strip()]
    elif isinstance(contract, list):
        names = [_name_of(x) for x in contract]
    elif isinstance(contract, dict):
        found = False
        for key in LIST_CONTRACT_KEYS:
            val = contract.get(key)
            if isinstance(val, list):
                names = [_name_of(x) for x in val]
                found = True
                break
            if isinstance(val, dict):
                names = [str(k) for k in val]
                found = True
                break
        if not found:
            skip = {'notes', 'note', 'description', 'format', 'version', 'schema'}
            names = [str(k) for k in contract if str(k).lower() not in skip]
    out = []
    for name in names:
        if name and name not in out:
            out.append(name)
    return out


def extract_search_protocol(case):
    if isinstance(case, dict):
        for key in PROTOCOL_KEYS:
            val = case.get(key)
            if val not in (None, '', [], {}):
                return val if isinstance(val, (dict, list)) else {'text': norm_text(val)}
    return {'note': 'search protocol not supplied; analysis is restricted to the provided corpus'}


def ensure_unique_ids(records):
    '''Rename colliding explicit ids so evidence rows stay unique.'''
    seen = set()
    for idx, rec in enumerate(records):
        rid = rec['id']
        if rid in seen:
            new_id = '%s~%d' % (rid, idx + 1)
            while new_id in seen:
                new_id += 'x'
            rec['id'] = new_id
            rec['issues'] = sorted(set(rec.get('issues', [])) | {'id_renamed_collision'})
            rid = new_id
        seen.add(rid)
    return records


def build_result(case, case_path, cfg, extra_dirs=None):
    '''Compute the full analysis result from a case. Never raises on bad records.'''
    cfg = effective_config(cfg, case)
    case_dict = case if isinstance(case, dict) else {}
    case_id = ''
    for key in ('case_id', 'id', 'caseId'):
        if isinstance(case_dict.get(key), (str, int)) and str(case_dict[key]).strip():
            case_id = str(case_dict[key]).strip()
            break
    if not case_id:
        case_id = 'unknown-case'
    contract_fields = collect_contract_fields(case_dict)
    question = pick_text(case_dict, QUESTION_KEYS)
    corpus = collect_corpus(case, case_path, extra_dirs)
    raw_records = corpus['records']
    n_raw = len(raw_records)
    raw_norm, rejected = normalize_corpus(raw_records, cfg)
    ensure_unique_ids(raw_norm)
    unique, dedupe_info = dedupe(raw_norm)
    kept = []
    excluded = []
    exclude_types = {norm_key(t) for t in (cfg.get('exclude_types') or [])}
    for rec in unique:
        if not rec['title'] and not rec['abstract']:
            excluded.append({'id': rec['id'], 'reason': 'empty_record'})
            continue
        if rec.get('type') and norm_key(rec['type']) in exclude_types:
            excluded.append({'id': rec['id'], 'reason': 'type_excluded_by_config'})
            continue
        kept.append(rec)
    kept.sort(key=lambda r: r['id'])
    topic_meta = assign_topics(kept, cfg)
    trends = analyze_trends(kept, cfg)
    windows = trends['windows']
    per_topic, unclassified = topic_tables(kept, windows)
    topic_evolution = {label: classify_topic(label, per_topic[label], windows, cfg)
                       for label in sorted(per_topic)}
    stages = build_stages(windows, per_topic, trends['turning_points'], cfg)
    reps = select_representatives(kept, stages, cfg)
    gaps = find_gaps(kept, cfg)
    protocol = extract_search_protocol(case_dict)
    gaps['scope_note'] = ('scope: ' + json.dumps(protocol, ensure_ascii=False, sort_keys=True))[:400]
    n_included = len(kept)
    n_with_year = trends['n_with_year']
    n_missing_year = trends['n_missing_year']
    year_range = trends['year_range']
    screening = {
        'n_raw_records': n_raw,
        'n_normalized': len(raw_norm),
        'n_unique': len(unique),
        'n_included': n_included,
        'n_excluded': len(excluded),
        'merged_duplicates': dedupe_info['merged_groups'],
        'duplicate_of': dedupe_info['duplicate_of'],
        'excluded': sorted(excluded, key=lambda e: e['id']),
        'rejected_non_objects': rejected,
        'criteria': [
            'records must have a title or abstract to be included',
            'duplicates sharing DOI or normalized title are merged; earliest input id is kept',
            'records without a parseable year stay in the evidence matrix but are excluded from year statistics',
        ],
    }
    if exclude_types:
        screening['criteria'].append('excluded types from config: ' + ', '.join(sorted(exclude_types)))
    evidence = []
    for rec in kept:
        evidence.append({
            'id': rec['id'], 'aliases': rec.get('aliases', [rec['id']]), 'title': rec['title'],
            'year': rec['year'], 'year_basis': rec['year_basis'],
            'years': {k: rec['years'][k] for k in sorted(rec['years'])},
            'citations': rec['citations'], 'venue': rec['venue'], 'doi': rec['doi'],
            'keywords': rec['keywords'], 'topics': rec['topics'], 'status': 'included',
            'used_in_year_stats': rec['year'] is not None,
            'flags': sorted(set(rec['issues']) | set(rec['topic_flags'])),
            'source': {'input_index': rec['input_index'], 'locator': rec['locator'],
                       'source_file': rec['source_file']},
        })
    evidence_ids = {row['id'] for row in evidence}
    claims = []

    def add_claim(kind, statement_zh, supports, numbers, confidence):
        clean = sorted({s for s in supports if s in evidence_ids})
        if not clean:
            return
        claims.append({'claim_id': 'C%02d' % (len(claims) + 1), 'kind': kind,
                       'statement_zh': statement_zh, 'supports': clean,
                       'numbers': numbers, 'confidence': confidence})

    annual_by_year = {row['year']: row for row in trends['annual']}
    for tp in trends['turning_points']:
        boundary = tp['boundary_year']
        supports = []
        for year in range(boundary - 2, boundary + 2):
            row = annual_by_year.get(year)
            if row:
                supports.extend(row['ids'])
        add_claim('trend_turning_point',
                  '年度产出在 %d 年前后由 %.2f 篇/年（前两年均值）变为 %.2f 篇/年（后两年均值），方向为%s，置信度 %s。' % (
                      boundary, tp['before_mean'], tp['after_mean'],
                      '上升' if tp['direction'] == 'rise' else '回落', tp['confidence']),
                  supports,
                  {'boundary_year': boundary, 'direction': tp['direction'],
                   'before_mean': tp['before_mean'], 'after_mean': tp['after_mean'],
                   'ratio': tp['ratio'], 'sustained': tp['sustained'],
                   'before_years': tp['before_years'], 'after_years': tp['after_years']},
                  tp['confidence'])
    for spike in trends['fluctuations']:
        row = annual_by_year.get(spike['year'])
        add_claim('trend_fluctuation',
                  '%d 年单年篇数 %d 明显高于两侧 %s，判为离散波动而非持续拐点。' % (
                      spike['year'], spike['n'], str(spike['neighbors'])),
                  row['ids'] if row else [], dict(spike), 'medium')
    bs = trends['basis_sensitivity']
    shift_ids = [s['id'] for s in bs['shifted_records']]
    per_basis_turns = {b: [[tp['boundary_year'], tp['direction']] for tp in info['turning_points']]
                       for b, info in sorted(bs['per_basis'].items())}
    if shift_ids and bs['per_basis']:
        add_claim('year_basis_sensitivity',
                  '%d 条记录的见刊/在线/预印本年份不一致（最大相差 %d 年）；各口径拐点为 %s，跨口径是否改变：%s。' % (
                      len(shift_ids), bs['max_year_delta'],
                      json.dumps(per_basis_turns, ensure_ascii=False, sort_keys=True),
                      '是' if bs['turning_point_differs_across_bases'] else '否（或样本不足以比较）'),
                  shift_ids,
                  {'per_basis_turning_points': per_basis_turns, 'max_year_delta': bs['max_year_delta'],
                   'differs': bs['turning_point_differs_across_bases']},
                  'high' if bs['turning_point_differs_across_bases'] else 'medium')
    for label in sorted(topic_evolution):
        info = topic_evolution[label]
        ev = info['evidence']
        if info['state'] in ('emerging', 'growing', 'declining'):
            counts_txt = json.dumps(ev.get('window_counts', {}), ensure_ascii=False, sort_keys=True)
            if info['state'] == 'emerging':
                text = '主题“%s”为新兴主题：前段窗口无记录，后段窗口共 %d 篇（窗口计数 %s）。' % (
                    label, ev.get('late_sum', 0), counts_txt)
                conf = 'high' if ev.get('late_sum', 0) >= 4 else 'medium'
            elif info['state'] == 'declining':
                text = '主题“%s”呈衰退：前段 %d 篇降至后段 %d 篇，占比变化 %+.4f。' % (
                    label, ev.get('early_sum', 0), ev.get('late_sum', 0), ev.get('share_delta', 0.0))
                conf = 'medium'
            else:
                text = '主题“%s”呈增长：占比变化 %+.4f，窗口计数 %s。' % (
                    label, ev.get('share_delta', 0.0), counts_txt)
                conf = 'medium'
            add_claim('topic_evolution', text, per_topic[label]['ids'],
                      {'state': info['state'], 'total': info['total'], 'evidence': ev,
                       'terminology_drift': info['terminology_drift'], 'n_variants': info['n_variants']}, conf)
        if info['terminology_drift']:
            add_claim('terminology_drift',
                      '主题“%s”的主导表面词随窗口变化（%s），已归并为同一规范主题并提示术语漂移。' % (
                          label, json.dumps(info['dominant_surface_by_window'], ensure_ascii=False, sort_keys=True)),
                      per_topic[label]['ids'],
                      {'dominant_surface_by_window': info['dominant_surface_by_window'],
                       'variants_observed': info['variants_observed']}, 'medium')
    for st in reps['stages']:
        sel = st['selected']
        if not sel:
            continue
        supports = [r['id'] for r in sel]
        covered = len(st['coverage']['covered'])
        total_topics = len(st['coverage']['stage_topics'])
        method_n = sum(1 for r in sel if r['method_cues'])
        long_tail_n = sum(1 for r in sel if r['long_tail'])
        add_claim('representative_works',
                  '阶段 %s（%d–%d）选出 %d 篇代表作：%s；覆盖主题 %d/%d，方法首创 %d 篇，长尾入选 %d 篇。' % (
                      st['stage'], st['year_span'][0], st['year_span'][1], len(sel),
                      ', '.join(supports), covered, total_topics, method_n, long_tail_n),
                  supports,
                  {'stage': st['stage'], 'scores': {r['id']: r['score'] for r in sel},
                   'covered_topics': covered, 'stage_topics': total_topics, 'method_first': method_n},
                  'medium')
    for gap in gaps['items']:
        if gap['status'] != 'gap':
            continue
        add_claim('research_gap',
                  '研究空白 %s（%s）：%s；由 %d 条独立文献提及，置信度 %s。' % (
                      gap['gap_id'], gap['type'], gap['statement_zh'], gap['distinct_records'],
                      gap['confidence']),
                  gap['support_ids'],
                  {'gap_id': gap['gap_id'], 'type': gap['type'],
                   'distinct_records': gap['distinct_records'], 'mentions': gap['mentions'],
                   'confidence': gap['confidence']},
                  gap['confidence'])
    issues = []
    if n_included == 0:
        status = 'insufficient_input'
        issues.append('no_usable_records')
    else:
        if n_with_year == 0:
            issues.append('no_parseable_years')
        if n_missing_year:
            issues.append('records_missing_year:%d' % n_missing_year)
        if year_range and (year_range[1] - year_range[0] + 1) < 4:
            issues.append('span_under_4_years')
        if unclassified:
            issues.append('records_without_topics:%d' % len(unclassified))
        if not trends['turning_points']:
            issues.append('no_sustained_turning_point:' + trends['turn_status'])
        ok_complete = (n_with_year > 0 and n_missing_year == 0 and not unclassified
                       and year_range and (year_range[1] - year_range[0] + 1) >= 4)
        status = 'complete' if ok_complete else 'partial'
    ambiguous_topics = sorted({label for rec in kept for label in rec['topics']
                               if ('ambiguous_term:' + label) in rec['topic_flags']})
    missing_ids = sorted(rec['id'] for rec in kept if rec['year'] is None)
    lead_ids = [g['gap_id'] for g in gaps['items'] if g['status'] == 'single_source_lead']
    uncertainty_items = []
    if n_missing_year:
        uncertainty_items.append({'kind': 'missing_year',
                                  'detail': '%d records lack a parseable year and are excluded from year statistics' % n_missing_year,
                                  'ids': missing_ids})
    if unclassified:
        uncertainty_items.append({'kind': 'no_topics',
                                  'detail': '%d records have no keyword or lexicon topic match' % len(unclassified),
                                  'ids': unclassified})
    if ambiguous_topics:
        uncertainty_items.append({'kind': 'ambiguous_topic',
                                  'detail': 'configured ambiguous terms matched: ' + ', '.join(ambiguous_topics),
                                  'ids': ambiguous_topics})
    if lead_ids:
        uncertainty_items.append({'kind': 'single_source_gap_leads',
                                  'detail': 'explicit statements found in only one record stay leads, not gaps',
                                  'ids': lead_ids})
    if bs['shifted_records']:
        uncertainty_items.append({'kind': 'year_basis_shift',
                                  'detail': 'online/print/preprint years differ for some records; boundary years may depend on the chosen basis',
                                  'ids': shift_ids})
    if not trends['turning_points']:
        uncertainty_items.append({'kind': 'weak_trend_evidence',
                                  'detail': 'no sustained turning point passed the rule; status=' + trends['turn_status'],
                                  'ids': []})
    if n_included == 0 or n_with_year == 0 or n_missing_year * 2 > n_included:
        level = 'high'
    elif uncertainty_items:
        level = 'medium'
    else:
        level = 'low'
    uncertainty = {
        'level': level, 'items': uncertainty_items,
        'missing_year_ids': missing_ids, 'topicless_ids': unclassified,
        'ambiguous_topics': ambiguous_topics, 'single_source_gap_leads': lead_ids,
        'basis_shift_ids': shift_ids,
        'limits': [
            'conclusions are derived from the provided corpus only; no external search is performed',
            'year values come from record metadata; basis priority is ' + ', '.join(cfg.get('basis_priority') or list(DEFAULT_BASIS_PRIORITY)),
            'topic assignment depends on configured aliases and lexicon plus record keywords; unlisted terms stay separate topics',
            'gaps require explicit statements in multiple records; absence from the corpus is not evidence of a gap',
            'turning points use a deterministic rule and are sensitive to window size and small annual counts',
        ],
    }
    if n_included == 0:
        summary = '未找到可用的结构化文献记录，无法计算趋势、主题演化、代表作或空白；结果仅保留 case_id、状态与契约字段，并说明缺失。'
    else:
        parts = ['纳入 %d 条去重后文献（原始 %d 条，合并重复 %d 组），其中 %d 条有可用年份' % (
            n_included, n_raw, len(dedupe_info['merged_groups']), n_with_year)]
        parts.append('，范围 %d–%d。' % (year_range[0], year_range[1]) if year_range else '。')
        if trends['turning_points']:
            tp_txt = '；'.join('%d 年%s（%.2f→%.2f 篇/年，%s）' % (
                t['boundary_year'], '上升' if t['direction'] == 'rise' else '回落',
                t['before_mean'], t['after_mean'], t['confidence']) for t in trends['turning_points'])
            parts.append('持续拐点：' + tp_txt + '。')
        else:
            parts.append('未检出持续拐点（%s）。' % trends['turn_status'])
        if trends['fluctuations']:
            parts.append('单年尖峰判为波动：' + '、'.join(str(s['year']) for s in trends['fluctuations']) + '。')
        by_state = {}
        for label, info in sorted(topic_evolution.items()):
            by_state.setdefault(info['state'], []).append(label)
        parts.append('主题状态：' + '；'.join('%s=%s' % (state, ', '.join(labels))
                                              for state, labels in sorted(by_state.items())) + '。')
        parts.append('阶段：' + '；'.join('%s %d–%d（%s）' % (s['stage'], s['year_span'][0], s['year_span'][1], s['label'])
                                         for s in stages) + '。')
        parts.append('研究空白：%d 项有证据支撑（≥%d 条独立文献），另有 %d 条单源线索未升级。' % (
            gaps['n_gaps'], gaps['gap_min_records'], gaps['n_single_source']))
        parts.append('年份口径：%d 条记录口径间存在偏移，跨口径拐点%s。' % (
            len(shift_ids), '不同' if bs['turning_point_differs_across_bases'] else '一致或不足以比较'))
        if issues:
            parts.append('状态 %s；未决项：%s。' % (status, ', '.join(issues)))
        summary = ''.join(parts)
    change_log = [
        'normalized %d raw records from %s' % (n_raw, ', '.join(s['name'] for s in corpus['sources']) or 'no source'),
        'deduplicated to %d unique records (%d merged groups)' % (len(unique), len(dedupe_info['merged_groups'])),
        'screened to %d included records; %d excluded' % (n_included, len(excluded)),
        'assigned %d canonical topics (%d declared variant surfaces)' % (
            len(topic_evolution), sum(len(v) for v in topic_meta['variants'].values())),
        'computed %d annual rows, %d windows, %d turning points, %d fluctuations' % (
            len(trends['annual']), len(windows), len(trends['turning_points']), len(trends['fluctuations'])),
        'selected %d representatives across %d stages; found %d gaps and %d single-source leads' % (
            sum(len(s['selected']) for s in reps['stages']), len(stages), gaps['n_gaps'], gaps['n_single_source']),
    ]
    result = {
        'schema_version': SCHEMA_VERSION,
        'case_id': case_id,
        'status': status,
        'issues': issues,
        'research_question': question or 'not supplied in input; analysis follows the corpus topic',
        'summary': summary,
        'scope': {
            'research_question': question,
            'search_protocol': protocol,
            'corpus_sources': corpus['sources'],
            'skipped_materials': corpus['skipped'],
            'corpus_warnings': corpus['warnings'],
            'n_records_input': n_raw,
            'n_unique': len(unique),
            'n_included': n_included,
            'n_excluded': len(excluded),
            'year_range': year_range,
            'year_basis_priority': cfg.get('basis_priority') or list(DEFAULT_BASIS_PRIORITY),
            'window_size': int(cfg.get('window_size', 3)),
        },
        'screening': screening,
        'evidence_matrix': evidence,
        'time_trends': trends,
        'topic_evolution': {
            'canonicalization': {
                'n_canonical_topics': len(topic_evolution),
                'variants': {k: v for k, v in sorted(topic_meta['variants'].items())},
                'ambiguous_terms': topic_meta['ambiguous_terms'],
                'rule': 'keywords map through aliases and canon_surface; lexicon phrases also match title and abstract',
            },
            'topics': {label: dict(topic_evolution[label], ids=per_topic[label]['ids'],
                                   by_year=per_topic[label]['years'])
                       for label in sorted(topic_evolution)},
            'unclassified_ids': unclassified,
            'stages': stages,
        },
        'representative_works': reps,
        'research_gaps': gaps,
        'claims': claims,
        'uncertainty': uncertainty,
        'change_log': change_log,
        'verification': {'checked': False, 'passed': None,
                         'note': 'run the verify subcommand or use run which embeds verification'},
    }
    native = set(result.keys())
    resolved = []
    for name in contract_fields:
        key = field_key(name)
        if key in native:
            if name not in result:
                result[name] = result[key]
            resolved.append({'field': name, 'resolution': 'native'})
        elif key in CONTRACT_ALIASES and CONTRACT_ALIASES[key] in result:
            result[key] = result[CONTRACT_ALIASES[key]]
            if name != key:
                result[name] = result[key]
            resolved.append({'field': name, 'resolution': 'alias:' + CONTRACT_ALIASES[key]})
        elif name in case_dict:
            result[name] = case_dict[name]
            resolved.append({'field': name, 'resolution': 'copied_from_case'})
        elif key in case_dict:
            result[key] = case_dict[key]
            if name != key:
                result[name] = result[key]
            resolved.append({'field': name, 'resolution': 'copied_from_case'})
        else:
            result[name] = {'status': 'not_computed',
                            'reason': 'no derivation rule for this contract field; see available_fields',
                            'available_fields': sorted(native)}
            resolved.append({'field': name, 'resolution': 'not_computed'})
    result['contract_fields'] = resolved
    return result


def _projection(result):
    tt = result.get('time_trends') or {}
    te = result.get('topic_evolution') or {}
    return {
        'case_id': result.get('case_id'),
        'status': result.get('status'),
        'annual': [[r.get('year'), r.get('n'), r.get('ids')] for r in tt.get('annual', [])],
        'windows': [[w.get('label'), w.get('start'), w.get('end'), w.get('n')] for w in tt.get('windows', [])],
        'turning_points': [[t.get('boundary_year'), t.get('direction'), t.get('before_mean'), t.get('after_mean')]
                           for t in tt.get('turning_points', [])],
        'fluctuations': [[s.get('year'), s.get('n')] for s in tt.get('fluctuations', [])],
        'basis_turns': {b: [[t.get('boundary_year'), t.get('direction')] for t in info.get('turning_points', [])]
                        for b, info in sorted((tt.get('basis_sensitivity') or {}).get('per_basis', {}).items())},
        'topic_states': {k: v.get('state') for k, v in sorted((te.get('topics') or {}).items())},
        'stages': [[s.get('stage'), s.get('windows'), s.get('year_span')] for s in te.get('stages', [])],
        'reps': {s.get('stage'): sorted(r.get('id') for r in s.get('selected', []))
                 for s in (result.get('representative_works') or {}).get('stages', [])},
        'gaps': [[g.get('gap_id'), g.get('type'), g.get('status'), g.get('support_ids')]
                 for g in (result.get('research_gaps') or {}).get('items', [])],
        'claims': [[c.get('claim_id'), c.get('kind'), c.get('supports')] for c in result.get('claims', [])],
    }


def verify_result(case, case_path, result, cfg, extra_dirs=None):
    '''Recompute from input and compare with the provided result.'''
    checks = []

    def check(name, ok, detail=''):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        return bool(ok)

    if not isinstance(result, dict):
        check('result_is_object', False, 'result must be a JSON object')
        return {'passed': False, 'n_checks': 1, 'n_failed': 1, 'failed': ['result_is_object'], 'checks': checks}
    try:
        fresh = build_result(case, case_path, cfg, extra_dirs)
    except Exception as exc:
        check('rebuild_from_case', False, type(exc).__name__ + ': ' + str(exc)[:120])
        return {'passed': False, 'n_checks': 1, 'n_failed': 1, 'failed': ['rebuild_from_case'], 'checks': checks}
    check('rebuild_from_case', True, '')
    check('case_id_matches', result.get('case_id') == fresh.get('case_id'),
          'expected %r got %r' % (fresh.get('case_id'), result.get('case_id')))
    check('schema_version_matches', result.get('schema_version') == fresh.get('schema_version'), '')
    try:
        scope = result.get('scope') or {}
        ev = result.get('evidence_matrix') or []
        ev_ids = [row.get('id') for row in ev if isinstance(row, dict)]
        ann = (result.get('time_trends') or {}).get('annual') or []
        ann_sum = sum(r.get('n', 0) for r in ann if isinstance(r, dict))
        missing_n = len((result.get('uncertainty') or {}).get('missing_year_ids') or [])
        n_incl = scope.get('n_included')
        check('counts_conservation', isinstance(n_incl, int) and ann_sum + missing_n == n_incl,
              'annual_sum=%s + missing=%s vs n_included=%s' % (ann_sum, missing_n, n_incl))
        check('evidence_ids_unique', len(ev_ids) == len(set(ev_ids)), 'duplicate ids in evidence_matrix')
        check('evidence_rows_match_included', len(ev_ids) == n_incl,
              'rows=%d n_included=%s' % (len(ev_ids), n_incl))
        windows = (result.get('time_trends') or {}).get('windows') or []
        year_total = sum(r.get('n', 0) for r in ann if isinstance(r, dict))
        check('windows_sum_matches_year_records',
              sum(w.get('n', 0) for w in windows if isinstance(w, dict)) == year_total,
              'windows vs annual=%s' % year_total)
        fresh_proj = _projection(fresh)
        got_proj = _projection(result)
        labels = [('status_matches', fresh_proj['status'], got_proj['status']),
                  ('annual_matches', fresh_proj['annual'], got_proj['annual']),
                  ('windows_match', fresh_proj['windows'], got_proj['windows']),
                  ('turning_points_match', fresh_proj['turning_points'], got_proj['turning_points']),
                  ('fluctuations_match', fresh_proj['fluctuations'], got_proj['fluctuations']),
                  ('basis_turns_match', fresh_proj['basis_turns'], got_proj['basis_turns']),
                  ('topic_states_match', fresh_proj['topic_states'], got_proj['topic_states']),
                  ('stages_match', fresh_proj['stages'], got_proj['stages']),
                  ('reps_match', fresh_proj['reps'], got_proj['reps']),
                  ('gaps_match', fresh_proj['gaps'], got_proj['gaps']),
                  ('claims_match', fresh_proj['claims'], got_proj['claims'])]
        for name, expected, got in labels:
            detail = '' if expected == got else 'expected ' + json.dumps(expected, ensure_ascii=False)[:200]
            check(name, expected == got, detail)
        ev_set = set(ev_ids)
        bad_refs = []
        for st in (result.get('representative_works') or {}).get('stages', []):
            for r in st.get('selected', []):
                if r.get('id') not in ev_set:
                    bad_refs.append('rep:' + str(r.get('id')))
        gap_block = result.get('research_gaps') or {}
        for g in gap_block.get('items', []):
            for sid in g.get('support_ids', []):
                if sid not in ev_set:
                    bad_refs.append('gap:' + str(sid))
        for c in result.get('claims', []):
            if not c.get('supports'):
                bad_refs.append('claim_without_support:' + str(c.get('claim_id')))
            for sid in c.get('supports', []):
                if sid not in ev_set:
                    bad_refs.append('claim:' + str(sid))
        for r in ann:
            for sid in r.get('ids', []):
                if sid not in ev_set:
                    bad_refs.append('annual:' + str(sid))
        check('all_references_in_evidence', not bad_refs, ', '.join(bad_refs[:8]))
        min_gap = int(gap_block.get('gap_min_records', 2))
        gap_rule_bad = [g.get('gap_id') for g in gap_block.get('items', [])
                        if g.get('status') == 'gap' and len(g.get('support_ids', [])) < min_gap]
        check('gaps_meet_min_support', not gap_rule_bad, ', '.join(str(x) for x in gap_rule_bad))
        contract_names = [c.get('field') for c in result.get('contract_fields', []) if isinstance(c, dict)]
        missing_contract = [name for name in contract_names if name not in result]
        check('contract_fields_present', not missing_contract, ', '.join(str(x) for x in missing_contract[:8]))
    except Exception as exc:
        check('result_structure_readable', False, type(exc).__name__ + ': ' + str(exc)[:120])
    failed = [c['name'] for c in checks if not c['ok']]
    return {'passed': not failed, 'n_checks': len(checks), 'n_failed': len(failed),
            'failed': failed, 'checks': checks}


def naive_analysis(case, case_path, cfg, extra_dirs=None):
    '''Naive baseline: explicit year only, no dedup, no alias merge, top citations, sentence-level gaps.'''
    corpus = collect_corpus(case, case_path, extra_dirs)
    rows = [r for r in corpus['records'] if isinstance(r, dict)]
    n = len(rows)
    years = []
    annual = {}
    raw_keywords = set()
    topic_hits = {}

    def cites(row):
        val = row.get('citations', 0)
        try:
            return int(val)
        except (TypeError, ValueError):
            try:
                return int(float(str(val).replace(',', '')))
            except (TypeError, ValueError):
                return 0

    for row in rows:
        y = row.get('year')
        year = y if isinstance(y, int) and not isinstance(y, bool) and 1800 <= y <= 2100 else None
        if year is None and isinstance(y, str) and y.strip().isdigit() and len(y.strip()) == 4:
            year = int(y.strip())
        if year is not None:
            years.append(year)
            annual[year] = annual.get(year, 0) + 1
        kws = row.get('keywords') or row.get('topics') or []
        if isinstance(kws, str):
            kws = [k.strip() for k in re.split(r'[;；,，]', kws) if k.strip()]
        for kw in kws if isinstance(kws, list) else []:
            text = norm_key(kw)
            if text:
                raw_keywords.add(text)
                topic_hits[text] = topic_hits.get(text, 0) + 1
    top_cited = sorted(rows, key=lambda r: (-cites(r), str(r.get('id', ''))))[:5]
    gap_sentences = []
    for row in rows:
        for key in ('limitations', 'open_questions', 'future_work'):
            val = row.get(key)
            items = val if isinstance(val, list) else ([val] if val else [])
            for item in items:
                text = norm_text(item)
                if len(text) >= 12:
                    gap_sentences.append({'id': str(row.get('id', '')), 'quote': text[:200]})
    exact = {}
    for g in gap_sentences:
        exact.setdefault(norm_key(g['quote']), set()).add(g['id'])
    gaps_ge2 = sum(1 for ids in exact.values() if len(ids) >= 2)
    verdict = 'stable'
    if annual:
        first_year, last_year = min(annual), max(annual)
        if annual[last_year] > annual[first_year]:
            verdict = 'emerging'
        elif annual[last_year] < annual[first_year]:
            verdict = 'declining'
    top_terms = sorted(topic_hits.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    case_id = 'unknown-case'
    if isinstance(case, dict):
        case_id = str(case.get('case_id') or case.get('id') or 'unknown-case')
    return {
        'mode': 'naive baseline',
        'rule': 'explicit year only; no deduplication; raw lowercase keywords without alias merging; single first-vs-last-year comparison; global top citations; each limitation sentence counted as one gap',
        'case_id': case_id,
        'n_records': n,
        'year_coverage': round(len(years) / n, 4) if n else 0.0,
        'annual': {str(y): annual[y] for y in sorted(annual)},
        'trend_verdict': verdict,
        'turning_points': [],
        'top_keywords': [{'keyword': k, 'n': v} for k, v in top_terms],
        'n_raw_keyword_variants': len(raw_keywords),
        'top_cited': [{'id': str(r.get('id', '')), 'citations': cites(r), 'year': r.get('year')}
                      for r in top_cited],
        'gaps': gap_sentences,
        'n_gaps': len(gap_sentences),
        'gaps_with_ge2_records': gaps_ge2,
        'claims_total': len(top_terms),
        'claims_with_support': 0,
    }


def compare_with_naive(result, naive):
    tt = result.get('time_trends') or {}
    reps = result.get('representative_works') or {}
    gaps = result.get('research_gaps') or {}
    te = result.get('topic_evolution') or {}
    ev = result.get('evidence_matrix') or []
    n_incl = len(ev)
    stage_topics = set()
    stage_topics_covered = 0
    stage_topics_total = 0
    method_first = 0
    for st in reps.get('stages', []):
        cov = st.get('coverage') or {}
        stage_topics_total += len(cov.get('stage_topics', []))
        stage_topics_covered += len(cov.get('covered', []))
        stage_topics.update(cov.get('stage_topics', []))
        for r in st.get('selected', []):
            if r.get('method_cues'):
                method_first += 1
    skill_cov = round(stage_topics_covered / stage_topics_total, 4) if stage_topics_total else 0.0
    topic_by_id = {row.get('id'): set(row.get('topics', [])) for row in ev}
    naive_ids = [r['id'] for r in naive.get('top_cited', [])]
    naive_topics = set()
    for rid in naive_ids:
        naive_topics |= topic_by_id.get(rid, set())
    naive_cov = round(len(naive_topics & stage_topics) / stage_topics_total, 4) if stage_topics_total else 0.0
    gap_items = gaps.get('items', [])
    skill_gaps = len([g for g in gap_items if g.get('status') == 'gap'])
    claims = result.get('claims', [])
    claims_ge2 = sum(1 for c in claims if len(c.get('supports', [])) >= 2)
    metrics = {
        'distinct_records': {'naive': naive.get('n_records'), 'skill': n_incl},
        'year_coverage': {'naive': naive.get('year_coverage'),
                          'skill': round(tt.get('n_with_year', 0) / n_incl, 4) if n_incl else 0.0},
        'duplicates_merged': {'naive': 0,
                              'skill': len((result.get('screening') or {}).get('merged_duplicates', []))},
        'keyword_terms': {'naive': naive.get('n_raw_keyword_variants'),
                          'skill': (te.get('canonicalization') or {}).get('n_canonical_topics')},
        'turning_points': {'naive': 0, 'skill': len(tt.get('turning_points', []))},
        'stages_with_representatives': {'naive': 1 if naive_ids else 0,
                                        'skill': len([s for s in reps.get('stages', []) if s.get('selected')])},
        'representative_topic_coverage': {'naive': naive_cov, 'skill': skill_cov},
        'method_first_representatives': {'naive': 0, 'skill': method_first},
        'gap_claims': {'naive': naive.get('n_gaps'), 'skill': skill_gaps},
        'gap_claims_with_ge2_support': {'naive': naive.get('gaps_with_ge2_records'), 'skill': skill_gaps},
        'claims_total': {'naive': naive.get('claims_total'), 'skill': len(claims)},
        'claims_with_ge2_supports': {'naive': 0, 'skill': claims_ge2},
    }
    return {'metrics': metrics,
            'note': 'naive baseline vs this skill on the same input corpus; synthetic demo values are self-tests only'}


def render_report(result, compare=None):
    '''Render a deterministic markdown report from a result and optional comparison.'''
    def j(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    lines = []
    add = lines.append
    tt = result.get('time_trends') or {}
    te = result.get('topic_evolution') or {}
    reps = result.get('representative_works') or {}
    gaps = result.get('research_gaps') or {}
    unc = result.get('uncertainty') or {}
    add('# 研究前沿与趋势分析报告（%s）' % result.get('case_id'))
    add('')
    add('- 状态：%s' % result.get('status'))
    add('- 研究问题：%s' % result.get('research_question'))
    add('- 年份跨度：%s；纳入文献：%s' % (j(tt.get('year_range')), len(result.get('evidence_matrix') or [])))
    add('- 检索范围：%s' % j((result.get('scope') or {}).get('search_protocol')))
    add('')
    add('## 摘要')
    add('')
    add(result.get('summary', ''))
    add('')
    add('## 年度产出与拐点')
    add('')
    add('| 年份 | 篇数 | 记录 id |')
    add('| --- | ---: | --- |')
    for row in tt.get('annual', []):
        add('| %s | %s | %s |' % (row.get('year'), row.get('n'), ', '.join(row.get('ids', []))))
    add('')
    add('| 窗口 | 年份范围 | 篇数 | 完整窗口 | 环比 |')
    add('| --- | --- | ---: | --- | ---: |')
    for w in tt.get('windows', []):
        add('| %s | %s–%s | %s | %s | %s |' % (w.get('label'), w.get('start'), w.get('end'), w.get('n'),
                                               '是' if w.get('complete') else '否',
                                               '—' if w.get('growth_vs_prev') is None else w.get('growth_vs_prev')))
    add('')
    if tt.get('turning_points'):
        for tp in tt['turning_points']:
            add('- 拐点 %s 年（%s）：%.2f → %.2f 篇/年，比例 %s，持续 %s，置信度 %s；前段 %s；后段 %s' % (
                tp['boundary_year'], tp['direction'], tp['before_mean'], tp['after_mean'], tp['ratio'],
                tp['sustained'], tp['confidence'], j(tp['before_years']), j(tp['after_years'])))
    else:
        add('- 未检出持续拐点：%s' % tt.get('turn_status'))
    for sp in tt.get('fluctuations', []):
        add('- 单年波动 %s 年：%s 篇（两侧 %s），不视为持续拐点' % (sp['year'], sp['n'], j(sp['neighbors'])))
    add('')
    bs = tt.get('basis_sensitivity') or {}
    add('## 年份口径敏感性')
    add('')
    shifted = bs.get('shifted_records', [])
    add('- 口径间偏移记录：%s' % ('; '.join('%s %s' % (s['id'], j(s['years'])) for s in shifted) or '无'))
    add('- 跨口径拐点是否不同：%s' % bs.get('turning_point_differs_across_bases'))
    per = bs.get('per_basis') or {}
    for basis in sorted(per):
        info = per[basis]
        add('- %s 口径（n=%s，span=%s）：拐点 %s，状态 %s' % (
            basis, info.get('n'), j(info.get('span')), j(info.get('turning_points')), info.get('status')))
    add('')
    add('## 主题演化')
    add('')
    add('| 主题 | 状态 | 总数 | 窗口计数 | 占比变化 | 术语漂移 | 变体数 |')
    add('| --- | --- | ---: | --- | ---: | --- | ---: |')
    for label in sorted((te.get('topics') or {})):
        info = te['topics'][label]
        ev = info.get('evidence') or {}
        add('| %s | %s | %s | %s | %s | %s | %s |' % (
            label, info.get('state'), info.get('total'), j(ev.get('window_counts')),
            ev.get('share_delta'), '是' if info.get('terminology_drift') else '否', info.get('n_variants')))
    add('')
    add('阶段划分：')
    add('')
    for st in te.get('stages', []):
        add('- %s %s–%s（%s）：窗口计数 %s；触发 %s；新增主题 %s；退出主题 %s' % (
            st['stage'], st['year_span'][0], st['year_span'][1], st['label'], j(st['window_counts']),
            j(st['triggers']), j(st['new_topics']), j(st['dropped_topics'])))
    add('')
    add('## 各阶段代表作')
    add('')
    for st in reps.get('stages', []):
        cov = st.get('coverage') or {}
        add('### %s（%s–%s），主题覆盖 %s/%s' % (
            st['stage'], st['year_span'][0], st['year_span'][1],
            len(cov.get('covered', [])), len(cov.get('stage_topics', []))))
        add('')
        for r in st.get('selected', []):
            add('- **%s**（%s 年，被引 %s，评分 %s%s）：%s' % (
                r['id'], r['year'], r['citations'], r['score'],
                '，长尾' if r['long_tail'] else '', '；'.join(r.get('reasons', []))))
        if cov.get('uncovered'):
            add('- 未覆盖主题：%s' % ', '.join(cov['uncovered']))
        add('')
    add('## 研究空白与单源线索')
    add('')
    add('- 判定规则：%s' % gaps.get('rule'))
    for g in gaps.get('items', []):
        add('- %s [%s/%s] %s（独立文献 %s，置信度 %s）：%s' % (
            g['gap_id'], g['status'], g['type'], g.get('title') or '', g['distinct_records'],
            g['confidence'], g['statement']))
        for q in g.get('evidence', []):
            add('  - %s · %s：%s' % (q['id'], q['field'], q['quote']))
    add('')
    add('## 结论回链（claims）')
    add('')
    for c in result.get('claims', []):
        add('- %s [%s，%s] %s（支持：%s）' % (
            c['claim_id'], c['kind'], c['confidence'], c['statement_zh'], ', '.join(c['supports'])))
    add('')
    add('## 不确定性')
    add('')
    add('- 等级：%s' % unc.get('level'))
    for item in unc.get('items', []):
        add('- %s：%s（%s）' % (item.get('kind'), item.get('detail'), ', '.join(str(x) for x in item.get('ids', []))))
    for lim in unc.get('limits', []):
        add('- 限制：%s' % lim)
    add('')
    if compare:
        add('## 朴素基线对照')
        add('')
        add('| 指标 | 朴素基线 | 本方法 |')
        add('| --- | ---: | ---: |')
        for name in sorted(compare.get('metrics', {})):
            vals = compare['metrics'][name]
            add('| %s | %s | %s |' % (name, vals.get('naive'), vals.get('skill')))
        add('')
        add('说明：' + compare.get('note', ''))
        add('')
    return '\n'.join(lines) + '\n'
