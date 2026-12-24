'''Build result.json, verify it against a fresh computation, naive baseline and report.'''
from __future__ import annotations

import json
import re

from rt_evid import find_conflicts, find_gaps, select_representatives
from rt_io import (DEFAULT_BASIS_PRIORITY, collect_corpus, dedupe, dump_json, merge_same_id,
                   norm_key, norm_text, normalize_corpus, to_sentences)
from rt_review import (build_bias_assessment, build_boundaries, build_fact_inference_unknown,
                       build_literature_review, build_methods_block, build_prospective_protocol,
                       build_recommendations, build_requirements_trace, build_timeline,
                       comparison_fields, contract_specs, extract_case_requirements,
                       inclusion_reason, semantic_target, span_in)
from rt_topics import assign_topics, build_stages, classify_topic, topic_tables
from rt_trend import analyze_trends

SCHEMA_VERSION = 'research-trends/1.0'
CONTRACT_KEYS = ('output_contract', 'output', 'required_output', 'contract', 'output_format',
                 'output_spec', 'outputs', 'expected_output', 'result_contract', 'required_output_fields',
                 '输出契约', '输出要求', '输出字段')
LIST_CONTRACT_KEYS = ('required_fields', 'fields', 'sections', 'must_include', 'required', 'include', 'keys',
                      'required_output_fields', 'output_fields', 'sections_required', 'deliverables',
                      'must_include_fields', '必需字段', '输出字段', '字段')
PROTOCOL_KEYS = ('search_protocol', 'search_scope', 'query', 'search_query', 'search', 'protocol',
                 'coverage', 'search_string', 'queries', 'retrieval_protocol', 'screening_protocol',
                 'search_strategy', 'search_plan', 'retrieval', 'search_criteria', 'screening_plan',
                 'retrieval_plan', 'protocols', 'review_protocol', 'search_approach',
                 '检索协议', '检索策略', '检索式', '检索计划', '筛选标准', '纳入标准', '检索范围')
CRITERIA_KEYS = ('inclusion_criteria', 'exclusion_criteria', 'screening_criteria', 'eligibility_criteria',
                 'selection_criteria', 'criteria', 'inclusion', 'exclusion', '纳排标准', '纳入标准',
                 '排除标准', '筛选标准', '纳排规则')
QUESTION_KEYS = ('research_question', 'question', 'title', 'topic', 'objective', 'goal', 'task',
                 '研究问题', '问题', '题目', '主题', '目标', '任务')
CONSTRAINT_KEYS = ('constraints', 'constraint', 'proposal_constraints', 'scope_constraints', 'limits',
                   'boundaries', 'boundary_conditions', 'boundary', 'scope_limits', 'proposal_limits',
                   'non_goals', 'non_goal', 'out_of_scope', 'must_not', 'forbidden', 'prohibited',
                   'do_not', 'restrictions', '限制条件', '约束', '约束条件', '边界条件', '边界', '非目标',
                   '禁止', '不允许', '限制')
BOUNDS_KEYS = {
    'in_scope': ('in_scope', 'scope_in', 'included_scope', 'within_scope', '范围之内', '纳入范围', '在范围内'),
    'out_of_scope': ('out_of_scope', 'out_scope', 'excluded_scope', 'outside_scope', 'not_in_scope',
                     'non_goals', 'non_goal', 'not_covered', '范围之外', '不包含', '非目标'),
    'assumptions': ('assumptions', 'assumption', 'premises', 'premise', '假设', '前提'),
}
CORE_DELIVERABLES = (
    'research_question', 'summary', 'scope', 'screening', 'evidence_matrix', 'literature_review',
    'fact_inference_unknown', 'time_trends', 'topic_evolution', 'representative_works', 'research_gaps',
    'research_frontier', 'conflict_evidence', 'research_proposal', 'bias_assessment', 'boundaries',
    'search_protocol', 'timeline', 'comparison_fields', 'references', 'recommendations', 'claims',
    'uncertainty', 'methods', 'completion', 'requirements_trace', 'verification',
)
DEFAULT_BOUNDS = [
    '不声明全球完整性或穷尽检索 (no global completeness)',
    '不声明全球新颖性 (no global novelty)',
    '不声明已执行实验或完成验证 (no completed experiments)',
    '仅基于所给语料，不联网检索',
    '冲突证据仅转述语料陈述，不裁决孰是',
]
ZH_ALIASES = [
    (('研究前沿', '前沿'), 'research_frontier'),
    (('冲突证据', '冲突', '分歧证据'), 'conflict_evidence'),
    (('研究方案', '方案', '研究计划', '建议方案', '后续研究'), 'research_proposal'),
    (('研究空白', '空白', '研究缺口', '未解决问题'), 'research_gaps'),
    (('研究问题', '核心问题'), 'research_question'),
    (('主题演化', '主题', '演化', '主题趋势'), 'topic_evolution'),
    (('代表作', '代表工作', '代表性工作', '关键文献'), 'representative_works'),
    (('年度产出', '年度趋势', '年度计数', '时间趋势', '年度分布', '年份分布', '产出趋势', '年度', '趋势'), 'time_trends'),
    (('证据矩阵', '证据表', '文献矩阵', '文献列表', '来源定位', '证据定位', '证据清单'), 'evidence_matrix'),
    (('筛选', '纳排'), 'screening'),
    (('检索范围', '研究范围', '范围'), 'scope'),
    (('结论回链', '回链', '声明', '断言'), 'claims'),
    (('不确定性', '局限性'), 'uncertainty'),
    (('摘要', '概述', '总结', '结论'), 'summary'),
    (('验证', '自检'), 'verification'),
    (('变更记录', '变更'), 'change_log'),
    (('案例', '输入标识'), 'case_id'),
    (('状态',), 'status'),
]


def contract_candidates(name):
    '''Candidate normalized keys for a contract field label (raw, parenthetical-stripped, ascii part).'''
    out = []

    def push(value):
        key = field_key(value)
        if key and key not in out:
            out.append(key)

    push(name)
    stripped = re.sub(r'[\(（][^\)）]*[\)）]', ' ', str(name))
    if stripped != str(name):
        push(stripped)
    ascii_part = re.sub(r'[^\x00-\x7f]+', ' ', str(name))
    ascii_part = re.sub(r'[^A-Za-z0-9_\- ]+', ' ', ascii_part).strip(' _-')
    if ascii_part:
        push(ascii_part)
    return out


def zh_alias_target(name):
    '''Map Chinese contract field labels to native result keys.'''
    key = norm_text(name)
    if not key or not re.search(r'[\u4e00-\u9fff]', key):
        return None
    for terms, target in ZH_ALIASES:
        for term in terms:
            if term in key:
                return target
    return None


def extract_constraints(case):
    '''Collect user-supplied constraints; otherwise fall back to explicit default bounds.'''
    supplied = False
    items = []
    if isinstance(case, dict):
        for key in CONSTRAINT_KEYS:
            val = case.get(key)
            if val in (None, '', [], {}):
                continue
            supplied = True
            raw = val if isinstance(val, list) else [val]
            for item in raw:
                text = ''
                if isinstance(item, str):
                    text = norm_text(item)
                elif isinstance(item, dict):
                    parts = []
                    for k in sorted(item, key=str):
                        v = item[k]
                        if isinstance(v, (str, int, float)) and str(v).strip():
                            parts.append('%s=%s' % (k, norm_text(str(v))))
                        elif isinstance(v, list):
                            for sub in v:
                                if isinstance(sub, str) and sub.strip():
                                    parts.append('%s=%s' % (k, norm_text(sub)))
                    text = '; '.join(parts)
                if text and text not in items:
                    items.append(text[:300])
    return {'supplied': supplied, 'source': 'case' if supplied else 'default_bounds',
            'items': items, 'default_bounds': list(DEFAULT_BOUNDS)}


def compute_frontier(topic_evolution, per_topic, stages, cfg):
    '''Rank emerging/growing topics as the data-derived research frontier.'''
    candidates = []
    for label in sorted(topic_evolution):
        info = topic_evolution[label]
        state = info.get('state')
        if state not in ('emerging', 'growing'):
            continue
        ev = info.get('evidence') or {}
        weight = 1.0 if state == 'emerging' else 0.8
        share_delta = float(ev.get('share_delta', 0.0) or 0.0)
        total = int(info.get('total', 0) or 0)
        score = round(weight * (0.5 + max(0.0, share_delta)) + 0.05 * min(total, 10), 4)
        recent_stage = None
        for st in stages:
            if label in st.get('all_topics', []):
                recent_stage = st.get('stage')
        counts = ev.get('window_counts') or {}
        if state == 'emerging':
            signal = '前段窗口无记录，后段窗口共 %s 篇，窗口计数 %s' % (ev.get('late_sum', 0), json.dumps(counts, ensure_ascii=False, sort_keys=True))
        else:
            signal = '占比变化 %+.4f，窗口计数 %s' % (share_delta, json.dumps(counts, ensure_ascii=False, sort_keys=True))
        candidates.append({
            'topic': label, 'state': state, 'weight': weight, 'score': score, 'total': total,
            'early_sum': ev.get('early_sum', 0), 'late_sum': ev.get('late_sum', 0),
            'share_delta': share_delta, 'window_counts': counts,
            'window_shares': ev.get('window_shares', {}), 'first_window': ev.get('first_window'),
            'peak_window': ev.get('peak_window'), 'recent_stage': recent_stage,
            'support_ids': list(per_topic.get(label, {}).get('ids', [])),
            'terminology_drift': info.get('terminology_drift', False),
            'confidence': 'medium' if total >= 3 else 'low',
            'rationale_zh': '主题“%s”状态为 %s：%s。' % (label, state, signal),
        })
    proxy_used = False
    if not candidates:
        for label in sorted(topic_evolution):
            info = topic_evolution[label]
            ev = info.get('evidence') or {}
            total = int(info.get('total', 0) or 0)
            counts = ev.get('window_counts') or {}
            shares = ev.get('window_shares') or {}
            if total < 2 or not counts:
                continue
            last_lbl = sorted(counts)[-1]
            last_count = int(counts.get(last_lbl, 0) or 0)
            if last_count < 1:
                continue
            last_share = float(shares.get(last_lbl, 0.0) or 0.0)
            score = round(0.3 + 0.1 * min(last_count, 5) + 0.05 * min(total, 10) + 0.5 * last_share, 4)
            recent_stage = None
            for st in stages:
                if label in st.get('all_topics', []):
                    recent_stage = st.get('stage')
            proxy_used = True
            candidates.append({
                'topic': label, 'state': 'recent_activity_proxy', 'weight': 0.3, 'score': score,
                'total': total, 'early_sum': ev.get('early_sum', 0), 'late_sum': ev.get('late_sum', 0),
                'share_delta': float(ev.get('share_delta', 0.0) or 0.0), 'window_counts': counts,
                'window_shares': shares, 'first_window': ev.get('first_window'),
                'peak_window': ev.get('peak_window'), 'recent_stage': recent_stage,
                'support_ids': list(per_topic.get(label, {}).get('ids', [])),
                'terminology_drift': info.get('terminology_drift', False),
                'confidence': 'low',
                'last_window': last_lbl, 'last_window_count': last_count,
                'rationale_zh': '主题“%s”未通过新兴/增长阈值（原状态 %s）；仅按最新窗口 %s 计 %d 篇的活动量做代理排序，非确认前沿。' % (
                    label, info.get('state'), last_lbl, last_count),
            })
    candidates.sort(key=lambda c: (-c['score'], -c['total'], c['topic']))
    items = []
    for rank, cand in enumerate(candidates, start=1):
        row = dict(cand)
        row['rank'] = rank
        items.append(row)
    leading = []
    for label in sorted(topic_evolution):
        info = topic_evolution[label]
        if info.get('state') in ('stable', 'declining'):
            leading.append({'topic': label, 'state': info.get('state'), 'total': info.get('total', 0)})
    leading.sort(key=lambda x: (-x['total'], x['topic']))
    confirmed = [i for i in items if i.get('state') in ('emerging', 'growing')]
    status = 'identified' if confirmed else 'no_emerging_signal'
    signal = ('emerging_growing_state' if confirmed else
              ('recent_activity_proxy' if proxy_used else 'none'))
    rule_text = ('frontier = topics classified emerging (weight 1.0) or growing (weight 0.8) by the deterministic window state machine; '
                 'score = weight * (0.5 + max(0, share_delta)) + 0.05 * min(total, 10); ties by total then topic')
    if proxy_used:
        rule_text += ('; when no emerging/growing topic exists, items are labelled recent_activity_proxy: '
                      'score = 0.3 + 0.1 * min(last_window_count, 5) + 0.05 * min(total, 10) + 0.5 * last_window_share, '
                      'confidence low, status stays no_emerging_signal')
    if confirmed:
        note = 'data-derived frontier candidates from emerging/growing states; small corpora keep confidence at low/medium'
    elif proxy_used:
        note = ('no emerging/growing topic passed the state thresholds; items are low-confidence '
                'recent-activity proxy candidates only, not confirmed frontier topics')
    else:
        note = 'no emerging/growing topic passed the state thresholds; non-frontier topics listed for context only'
    return {
        'status': status, 'signal': signal, 'items': items,
        'candidate_topics': [i['topic'] for i in items],
        'leading_non_frontier': leading[:5],
        'rule': rule_text,
        'note': note,
        'scope_note': 'frontier here means recent relative growth inside the supplied corpus, not global research novelty',
    }


def build_proposal(question, frontier, gaps, conflicts, constraints, cfg):
    '''Assemble a bounded, explicitly unexecuted proposal tied to frontier/gap/conflict evidence.'''
    f_items = frontier.get('items') or []
    g_items = [g for g in gaps.get('items', []) if g.get('status') == 'gap']
    c_items = conflicts.get('items') or []
    basis_frontier = [f['topic'] for f in f_items[:3]]
    basis_gaps = [g['gap_id'] for g in g_items[:3]]
    basis_conflicts = [c['conflict_id'] for c in c_items[:2]]
    basis_ids = sorted(set([sid for f in f_items[:3] for sid in f.get('support_ids', [])]
                           + [sid for g in g_items[:3] for sid in g.get('support_ids', [])]))
    supplied = bool(constraints.get('supplied'))
    supplied_items = constraints.get('items') or []
    default_bounds = constraints.get('default_bounds') or list(DEFAULT_BOUNDS)
    not_claimed = ['不声明全球完整性或穷尽检索 (no global completeness)',
                   '不声明全球新颖性 (no global novelty)',
                   '不声明已执行实验或已完成的验证 (no completed experiments)',
                   '不裁决冲突证据中哪一方正确',
                   '不将单源线索当作研究空白']
    base = {'proposal_id': 'P01', 'bounded': True, 'executed': False,
            'constraints_supplied': supplied, 'constraints': supplied_items,
            'default_bounds': default_bounds, 'basis_gap_ids': basis_gaps,
            'basis_frontier_topics': basis_frontier, 'basis_conflict_ids': basis_conflicts,
            'not_claimed': not_claimed, 'spec_type': 'bounded_research_proposal'}
    if not basis_ids:
        out = dict(base)
        out.update({'status': 'not_proposed', 'confidence': 'low', 'objective': '语料未提供足够的前沿或研究空白证据，未生成限定研究方案。',
                    'questions': [], 'steps': [], 'basis_ids': [],
                    'limits': ['no frontier or gap evidence in the supplied corpus']})
        return out
    questions = []
    for f in f_items[:2]:
        counts = f.get('window_counts') or {}
        last_lbl = sorted(counts)[-1] if counts else ''
        questions.append('在主题“%s”（%s，最新窗口 %s 计 %s 篇）上，产出增长能否在更大样本与不同年份口径下复现？' % (
            f['topic'], f['state'], last_lbl, counts.get(last_lbl)))
    for g in g_items[:2]:
        questions.append('针对 %s（%s）：%s 能否通过专门设计的研究得到缓解？' % (
            g['gap_id'], g['type'], (g.get('statement_zh') or g.get('statement', ''))[:120]))
    for c in c_items[:1]:
        questions.append('针对冲突证据 %s：不同结论的差异是否来自数据口径、样本或评价指标？' % c['conflict_id'])
    steps = [
        {'step': 1, 'status': 'proposed', 'action': '按输入的检索/筛选协议冻结语料与纳入排除标准（本方案不新增外部检索）'},
        {'step': 2, 'status': 'proposed', 'action': '以前沿主题 %s 为假设对象，建立基线并复现年度计数与窗口占比' % ('、'.join(basis_frontier) or '（无）')},
        {'step': 3, 'status': 'proposed', 'action': '针对空白 %s 设计与数据规模匹配的评估，报告不确定性区间而非单点结论' % ('、'.join(basis_gaps) or '（无）')},
        {'step': 4, 'status': 'proposed', 'action': '若存在冲突证据 %s，预先登记口径与指标并做消融以区分实质差异与口径差异' % ('、'.join(basis_conflicts) or '（无）')},
        {'step': 5, 'status': 'proposed', 'action': '按约束与默认边界撰写报告，显式标注小样本、缺失年份与单源线索'},
    ]
    objective = '基于 %d 项前沿主题与 %d 项已证空白，提出一个受限的研究方案（仅方案，不执行实验）。' % (
        len(basis_frontier), len(basis_gaps))
    if question:
        objective += '研究问题：' + question[:160]
    limits = ['proposal 仅基于所给语料的趋势/空白/冲突证据，未做外部检索',
              'proposal 未被执行，步骤与问题均为待验证建议',
              '约束来自输入 case' if supplied else '未提供显式约束，采用默认边界']
    if frontier.get('signal') == 'recent_activity_proxy':
        limits.append('frontier 仅为最新窗口活动代理排序（未通过新兴/增长阈值），相关假设置信度低')
    out = dict(base)
    out.update({
        'status': 'proposed',
        'confidence': 'medium' if (basis_gaps and basis_frontier and frontier.get('status') == 'identified') else 'low',
        'objective': objective, 'questions': questions, 'steps': steps, 'basis_ids': basis_ids,
        'limits': limits,
    })
    return out


CONTRACT_ALIASES = {
    'summary': 'summary', 'conclusion': 'summary', 'conclusions': 'summary', 'overview': 'summary',
    'research_question': 'research_question', 'question': 'research_question',
    'scope': 'scope', 'search_scope': 'scope', 'search_protocol': 'scope', 'methods': 'scope', 'method': 'scope',
    'screening': 'screening', 'screening_log': 'screening', 'screening_criteria': 'screening',
    'evidence_matrix': 'evidence_matrix', 'evidence': 'evidence_matrix', 'literature': 'evidence_matrix',
    'included_studies': 'evidence_matrix', 'records': 'evidence_matrix',
    'time_trends': 'time_trends', 'trends': 'time_trends', 'trend_analysis': 'time_trends',
    'temporal_trends': 'time_trends', 'annual_counts': 'time_trends', 'trend': 'time_trends',
    'annual_output': 'time_trends', 'yearly_output': 'time_trends', 'yearly_counts': 'time_trends',
    'annual_trends': 'time_trends', 'publication_trends': 'time_trends',
    'topic_evolution': 'topic_evolution', 'topics': 'topic_evolution', 'thematic_evolution': 'topic_evolution',
    'evolution': 'topic_evolution', 'themes': 'topic_evolution',
    'representative_works': 'representative_works', 'representatives': 'representative_works',
    'representative_papers': 'representative_works', 'key_papers': 'representative_works',
    'representative_work': 'representative_works',
    'research_gaps': 'research_gaps', 'gaps': 'research_gaps', 'gap_analysis': 'research_gaps',
    'research_gap': 'research_gaps',
    'research_frontier': 'research_frontier', 'frontier': 'research_frontier',
    'frontier_topics': 'research_frontier', 'research_frontiers': 'research_frontier',
    'frontier_analysis': 'research_frontier', 'frontier_candidates': 'research_frontier',
    'conflict_evidence': 'conflict_evidence', 'conflicts': 'conflict_evidence',
    'conflict_analysis': 'conflict_evidence', 'controversies': 'conflict_evidence',
    'contradictions': 'conflict_evidence', 'reported_conflicts': 'conflict_evidence',
    'research_proposal': 'research_proposal', 'proposal': 'research_proposal',
    'proposed_study': 'research_proposal', 'research_plan': 'research_proposal',
    'bounded_proposal': 'research_proposal', 'proposed_work': 'research_proposal',
    'constraints': 'constraints', 'constraint': 'constraints', 'constraints_applied': 'constraints',
    'protocol': 'scope', 'retrieval_protocol': 'scope', 'retrieval': 'scope',
    'screening_protocol': 'screening', 'inclusion_criteria': 'screening', 'exclusion_criteria': 'screening',
    'screening_plan': 'screening', 'search_criteria': 'screening',
    'source_evidence': 'evidence_matrix', 'exact_source_evidence': 'evidence_matrix',
    'quotes': 'evidence_matrix', 'sources': 'evidence_matrix', 'evidence_rows': 'evidence_matrix',
    'open_questions': 'research_gaps', 'research_gap_analysis': 'research_gaps', 'gap_list': 'research_gaps',
    'changes': 'change_log', 'changelog': 'change_log',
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
    '''Ordered contract field names (labels and descriptions are kept by contract_specs).'''
    return [spec['name'] for spec in contract_specs(case)]


def extract_search_protocol(case):
    if isinstance(case, dict):
        for key in PROTOCOL_KEYS:
            val = case.get(key)
            if val not in (None, '', [], {}):
                if isinstance(val, dict):
                    out = dict(val)
                    out['source'] = out.get('source') or 'case'
                    out['source_key'] = key
                    return out
                if isinstance(val, list):
                    return {'items': val, 'source': 'case', 'source_key': key}
                return {'text': norm_text(val), 'source': 'case', 'source_key': key}
        criteria = extract_case_criteria(case)
        if criteria:
            return {'note': 'search protocol not supplied; criteria declared in case are used',
                    'criteria': criteria, 'source': 'case_criteria'}
    return {'note': 'search protocol not supplied; analysis is restricted to the provided corpus',
            'source': 'default'}


def extract_case_criteria(case):
    '''Collect explicit inclusion/exclusion criteria declared in the case.'''
    out = []
    if isinstance(case, dict):
        for key in CRITERIA_KEYS:
            val = case.get(key)
            if val in (None, '', [], {}):
                continue
            raw = val if isinstance(val, list) else [val]
            for item in raw:
                if isinstance(item, str):
                    text = norm_text(item)
                elif isinstance(item, dict):
                    text = '; '.join('%s=%s' % (k, norm_text(v))
                                     for k, v in sorted(item.items(), key=lambda kv: str(kv[0]))
                                     if isinstance(v, (str, int, float)) and str(v).strip())
                else:
                    text = ''
                if text and text not in out:
                    out.append(text[:240])
    return out


def extract_case_bounds(case):
    '''Collect explicit in-scope / out-of-scope / assumption statements declared in the case.'''
    out = {'in_scope': [], 'out_of_scope': [], 'assumptions': []}
    if not isinstance(case, dict):
        return out
    sources = [case]
    for key in ('scope', 'boundaries', 'boundary', 'scope_boundaries', 'boundary_conditions'):
        if isinstance(case.get(key), dict):
            sources.append(case[key])
    for src in sources:
        for field, keys in BOUNDS_KEYS.items():
            for key in keys:
                val = src.get(key)
                if val in (None, '', [], {}):
                    continue
                raw = val if isinstance(val, list) else [val]
                for item in raw:
                    text = norm_text(item) if isinstance(item, str) else ''
                    if text and len(text) <= 300 and text not in out[field]:
                        out[field].append(text)
    return out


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


def build_result(case, case_path, cfg, extra_dirs=None, overrides=None):
    '''Compute the full analysis result from a case. Never raises on bad records.'''
    cfg = effective_config(cfg, case)
    ov_norm = {}
    if isinstance(overrides, dict):
        for ok, ov in overrides.items():
            if isinstance(ok, str) and ok.strip() and ov not in (None, '', [], {}):
                ov_norm[field_key(ok)] = ov
    case_dict = case if isinstance(case, dict) else {}
    case_id = ''
    for key in ('case_id', 'id', 'caseId'):
        if isinstance(case_dict.get(key), (str, int)) and str(case_dict[key]).strip():
            case_id = str(case_dict[key]).strip()
            break
    if not case_id:
        case_id = 'unknown-case'
    contract_spec_list = contract_specs(case_dict)
    contract_fields = [s['name'] for s in contract_spec_list]
    contract_desc = {s['name']: s['description'] for s in contract_spec_list}
    question = pick_text(case_dict, QUESTION_KEYS)
    corpus = collect_corpus(case, case_path, extra_dirs)
    raw_records = corpus['records']
    n_raw = len(raw_records)
    raw_norm, rejected = normalize_corpus(raw_records, cfg)
    raw_norm, same_id_info = merge_same_id(raw_norm)
    ensure_unique_ids(raw_norm)
    unique, dedupe_info = dedupe(raw_norm)
    if same_id_info:
        dedupe_info['merged_groups'] = list(same_id_info) + list(dedupe_info['merged_groups'])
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
    constraints = extract_constraints(case_dict)
    case_bounds = extract_case_bounds(case_dict)
    case_requirements = extract_case_requirements(case_dict)
    protocol_source = protocol.get('source', 'default') if isinstance(protocol, dict) else 'default'
    gaps['scope_note'] = ('scope: ' + json.dumps(protocol, ensure_ascii=False, sort_keys=True))[:400]
    conflicts = find_conflicts(kept, gaps, cfg)
    if constraints['supplied']:
        conflicts['scope_note'] = conflicts['scope_note'] + '; constraints supplied in case: ' + json.dumps(constraints['items'], ensure_ascii=False)[:240]
    frontier = compute_frontier(topic_evolution, per_topic, stages, cfg)
    proposal = build_proposal(question, frontier, gaps, conflicts, constraints, cfg)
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
        'protocol': protocol,
        'constraints_supplied': constraints['supplied'],
        'case_criteria': constraints['items'],
        'declared_criteria': extract_case_criteria(case_dict),
        'criteria': [
            'records must have a title or abstract to be included',
            'duplicates sharing DOI or normalized title are merged; earliest input id is kept',
            'records without a parseable year stay in the evidence matrix but are excluded from year statistics',
            'records whose year is recovered from full text are flagged year_from_text and reported in uncertainty',
        ],
    }
    if exclude_types:
        screening['criteria'].append('excluded types from config: ' + ', '.join(sorted(exclude_types)))
    screening['criteria'].append('records sharing one explicit id across metadata and full-text materials are merged before screening')
    if constraints['supplied']:
        screening['criteria'].append('case-supplied constraints: ' + '; '.join(constraints['items'])[:240])
    if screening['declared_criteria']:
        screening['criteria'].append('case-declared inclusion/exclusion criteria: ' + '; '.join(screening['declared_criteria'])[:240])
    rationale = []
    for rec in kept:
        rationale.append({'id': rec['id'], 'decision': 'include', 'reason': inclusion_reason(rec)})
    for ex in excluded:
        rationale.append({'id': ex['id'], 'decision': 'exclude', 'reason': ex['reason']})
    for grp in dedupe_info['merged_groups']:
        for mid in grp.get('merged_ids', []):
            rationale.append({'id': mid, 'decision': 'merge', 'reason': 'duplicate_of:' + grp['kept_id']})
    for rej in rejected:
        rationale.append({'id': 'record[%s]' % rej.get('index'), 'decision': 'exclude',
                          'reason': rej.get('reason', 'not_an_object')})
    screening['rationale'] = sorted(rationale, key=lambda r: (str(r['id']), r['decision']))
    screening['prospective_protocol'] = build_prospective_protocol(
        question, protocol, screening['declared_criteria'], constraints, kept, topic_evolution, trends)
    ref_year = year_range[1] if year_range else None
    evidence = []
    for rec in kept:
        excerpt_src = rec.get('abstract') or rec.get('text') or ''
        quote_src = excerpt_src or rec.get('title') or ''
        excerpt_text = norm_text(excerpt_src)[:320]
        quote_text = norm_text(quote_src)[:320]
        evidence.append({
            'id': rec['id'], 'aliases': rec.get('aliases', [rec['id']]), 'title': rec['title'],
            'year': rec['year'], 'year_basis': rec['year_basis'],
            'years': {k: rec['years'][k] for k in sorted(rec['years'])},
            'citations': rec['citations'], 'venue': rec['venue'], 'doi': rec['doi'],
            'authors': list(rec.get('authors') or [])[:10], 'type': rec.get('type', ''),
            'keywords': rec['keywords'], 'topics': rec['topics'], 'status': 'included',
            'used_in_year_stats': rec['year'] is not None,
            'flags': sorted(set(rec['issues']) | set(rec['topic_flags'])),
            'excerpt': excerpt_text,
            'excerpt_field': 'abstract' if rec.get('abstract') else ('text' if rec.get('text') else ''),
            'excerpt_span': [0, len(excerpt_text)] if excerpt_text else None,
            'quote': quote_text,
            'quote_span': [0, len(quote_text)] if quote_text else None,
            'inclusion_reason': inclusion_reason(rec),
            'comparison_fields': comparison_fields(rec, ref_year),
            'locator': rec['locator'], 'source_file': rec['source_file'],
            'limitations': list(rec.get('limitations') or [])[:5],
            'source': {'input_index': rec['input_index'], 'locator': rec['locator'],
                       'source_file': rec['source_file']},
        })
    evidence_ids = {row['id'] for row in evidence}
    quote_index = {}
    for rec in kept:
        quotes = []
        field_texts = {
            'title': norm_text(rec.get('title')),
            'abstract': norm_text(rec.get('abstract')),
            'limitations': ' '.join(norm_text(x) for x in (rec.get('limitations') or [])[:3]),
            'text': norm_text(rec.get('text') or ''),
        }

        def add_quote(field, value, _rec=rec, _quotes=quotes, _texts=field_texts):
            q = norm_text(value)[:320]
            if q and all((x['field'], x['quote']) != (field, q) for x in _quotes):
                span = span_in(_texts.get(field, ''), q)
                _quotes.append({'id': _rec['id'], 'field': field, 'quote': q,
                                'char_span': span,
                                'locator': _rec.get('locator', ''),
                                'source_file': _rec.get('source_file', '')})

        add_quote('title', rec.get('title'))
        add_quote('abstract', rec.get('abstract'))
        for lim in (rec.get('limitations') or [])[:3]:
            add_quote('limitations', lim)
        if not rec.get('abstract'):
            add_quote('text', (rec.get('text') or '')[:240])
        quote_index[rec['id']] = quotes
    claims = []

    def add_claim(kind, statement_zh, supports, numbers, confidence):
        clean = sorted({s for s in supports if s in evidence_ids})
        if not clean:
            return
        evidence_quotes = []
        for sid in clean:
            for q in quote_index.get(sid, [])[:2]:
                if q not in evidence_quotes:
                    evidence_quotes.append(q)
            if len(evidence_quotes) >= 12:
                break
        claims.append({'claim_id': 'C%02d' % (len(claims) + 1), 'kind': kind,
                       'statement_zh': statement_zh, 'supports': clean,
                       'evidence_quotes': evidence_quotes[:12],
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
    if frontier['items']:
        top_items = frontier['items'][:3]
        supports = sorted({sid for item in top_items for sid in item.get('support_ids', [])})
        proxy = frontier.get('signal') == 'recent_activity_proxy'
        if proxy:
            f_text = ('无新兴/增长主题通过状态阈值；仅按最新窗口活动给出低置信度代理候选（非确认前沿）：%s；'
                      'score 规则见 research_frontier.rule。' % (
                          '；'.join('%s（recent_activity_proxy，score %.4f，最新窗口 %s 计 %s 篇，共 %d 篇）' % (
                              it['topic'], it['score'], it.get('last_window', ''),
                              it.get('last_window_count', 0), it['total']) for it in top_items)))
            f_numbers = {'status': frontier['status'], 'signal': frontier.get('signal'),
                         'candidate_topics': frontier['candidate_topics'][:5],
                         'scores': {it['topic']: it['score'] for it in frontier['items']},
                         'proxy_only': True}
        else:
            f_text = ('数据驱动的研究前沿候选：%s；排序依据为确定性窗口状态与占比变化（score 规则见 research_frontier.rule）。' % (
                '；'.join('%s（%s，score %.4f，占比变化 %+.4f，共 %d 篇）' % (
                    it['topic'], it['state'], it['score'], it['share_delta'], it['total']) for it in top_items)))
            f_numbers = {'status': frontier['status'], 'signal': frontier.get('signal'),
                         'candidate_topics': frontier['candidate_topics'][:5],
                         'scores': {it['topic']: it['score'] for it in frontier['items']}}
        add_claim('research_frontier', f_text, supports, f_numbers,
                  'medium' if any(it['confidence'] == 'medium' for it in top_items) else 'low')
    for cf in conflicts['items']:
        add_claim('conflict_evidence',
                  '冲突证据 %s（对应 %s）：%s；由 %d 条独立文献陈述，状态为 reported_conflict，仅转述未裁决，置信度 %s。' % (
                      cf['conflict_id'], cf['gap_id'], cf['statement_zh'], cf['distinct_records'], cf['confidence']),
                  cf['support_ids'],
                  {'conflict_id': cf['conflict_id'], 'gap_id': cf['gap_id'], 'status': cf['status'],
                   'distinct_records': cf['distinct_records'], 'n_cue_statements': cf['n_cue_statements']},
                  cf['confidence'])
    if proposal['status'] == 'proposed' and proposal['basis_ids']:
        add_claim('bounded_proposal',
                  '限定研究方案 %s（未执行，bounded=true）：%s 依据前沿 %s、空白 %s、冲突 %s；约束来源：%s。' % (
                      proposal['proposal_id'], proposal['objective'][:160],
                      ', '.join(proposal['basis_frontier_topics']) or '无',
                      ', '.join(proposal['basis_gap_ids']) or '无',
                      ', '.join(proposal['basis_conflict_ids']) or '无',
                      '输入 case' if proposal['constraints_supplied'] else '默认边界'),
                  proposal['basis_ids'],
                  {'proposal_id': proposal['proposal_id'], 'status': proposal['status'],
                   'bounded': True, 'executed': False,
                   'basis_frontier_topics': proposal['basis_frontier_topics'],
                   'basis_gap_ids': proposal['basis_gap_ids'],
                   'basis_conflict_ids': proposal['basis_conflict_ids'],
                   'constraints_supplied': proposal['constraints_supplied']},
                  proposal['confidence'])
    issues = []
    hard_issues = []
    if n_included == 0:
        status = 'insufficient_input'
        issues.append('no_usable_records')
        hard_issues.append('no_usable_records')
    else:
        status = 'complete'
        if n_with_year == 0:
            issues.append('no_parseable_years')
            hard_issues.append('no_parseable_years')
        if n_missing_year:
            issues.append('records_missing_year:%d' % n_missing_year)
        if year_range and (year_range[1] - year_range[0] + 1) < 4:
            issues.append('span_under_4_years')
        if unclassified:
            issues.append('records_without_topics:%d' % len(unclassified))
        if not trends['turning_points']:
            issues.append('no_sustained_turning_point:' + trends['turn_status'])
        if corpus['skipped']:
            issues.append('skipped_materials:%d' % len(corpus['skipped']))
    ambiguous_topics = sorted({label for rec in kept for label in rec['topics']
                               if ('ambiguous_term:' + label) in rec['topic_flags']})
    missing_ids = sorted(rec['id'] for rec in kept if rec['year'] is None)
    lead_ids = [g['gap_id'] for g in gaps['items'] if g['status'] == 'single_source_lead']
    text_year_ids = sorted(rec['id'] for rec in kept
                           if rec.get('year_basis') == 'text' or 'year_from_text' in rec.get('issues', []))
    uncertainty_items = []
    if n_missing_year:
        uncertainty_items.append({'kind': 'missing_year',
                                  'detail': '%d records lack a parseable year and are excluded from year statistics' % n_missing_year,
                                  'ids': missing_ids})
    if text_year_ids:
        uncertainty_items.append({'kind': 'year_from_text',
                                  'detail': '%d records have a year recovered from full text (no explicit publication year field); check against the original source' % len(text_year_ids),
                                  'ids': text_year_ids})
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
    auto_meta = topic_meta.get('auto_topics') or {}
    if auto_meta.get('n_auto_records'):
        uncertainty_items.append({'kind': 'auto_derived_topics',
                                  'detail': '%d records without keyword/lexicon topics received deterministic keyphrase topics; read them as surface groupings' % auto_meta.get('n_auto_records'),
                                  'ids': auto_meta.get('auto_ids', [])})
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
        'missing_year_ids': missing_ids, 'text_year_ids': text_year_ids, 'topicless_ids': unclassified,
        'ambiguous_topics': ambiguous_topics, 'single_source_gap_leads': lead_ids,
        'basis_shift_ids': shift_ids,
        'limits': [
            'conclusions are derived from the provided corpus only; no external search is performed',
            'year values come from record metadata; basis priority is ' + ', '.join(cfg.get('basis_priority') or list(DEFAULT_BASIS_PRIORITY)),
            'topic assignment depends on configured aliases and lexicon plus record keywords; unlisted terms stay separate topics',
            'gaps require explicit statements in multiple records; absence from the corpus is not evidence of a gap',
            'turning points use a deterministic rule and are sensitive to window size and small annual counts',
            'conflicts reflect disagreement stated in corpus records and are not independently validated',
            'research_frontier ranks recent relative growth inside the supplied corpus, not global research novelty',
            'the proposal is a bounded, unexecuted suggestion restricted to supplied constraints; it does not claim global completeness or completed experiments',
            'keyphrase topics auto-derived for records without keywords are deterministic surface groupings, not authoritative taxonomy',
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
        if frontier.get('signal') == 'recent_activity_proxy':
            parts.append('研究前沿：无新兴/增长主题达到阈值；仅给出低置信度最新活动代理候选：' +
                         '、'.join('%s(score=%s)' % (it['topic'], it['score'])
                                   for it in frontier['items'][:3]) + '。')
        elif frontier['items']:
            parts.append('研究前沿：' + '、'.join('%s(%s,score=%s)' % (it['topic'], it['state'], it['score'])
                                                for it in frontier['items'][:3]) + '。')
        else:
            parts.append('研究前沿：无新兴/增长主题达到阈值（%s）。' % frontier['status'])
        parts.append('冲突证据：%d 项（reported_conflict，未裁决）。' % conflicts['n_conflicts'])
        parts.append('限定方案：%s（bounded=true，未执行，约束来源：%s）。' % (
            proposal['status'], '输入 case' if proposal['constraints_supplied'] else '默认边界'))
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
        'derived %d frontier candidates and %d reported-conflict items' % (len(frontier['items']), conflicts['n_conflicts']),
        'built bounded proposal %s with status %s (constraints_supplied=%s)' % (
            proposal['proposal_id'], proposal['status'], proposal['constraints_supplied']),
    ]
    if corpus.get('resources'):
        change_log.insert(1, 'resolved %d environment resource manifest(s) with %d file(s)' % (
            len(corpus['resources']), sum(r.get('n_resolved', 0) for r in corpus['resources'])))
    original_contract = None
    for key in CONTRACT_KEYS:
        if key in case_dict and case_dict[key] not in (None, '', [], {}):
            original_contract = case_dict[key]
            break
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
            'resources': corpus.get('resources') or [],
            'n_records_input': n_raw,
            'n_unique': len(unique),
            'n_included': n_included,
            'n_excluded': len(excluded),
            'year_range': year_range,
            'year_basis_priority': cfg.get('basis_priority') or list(DEFAULT_BASIS_PRIORITY),
            'window_size': int(cfg.get('window_size', 3)),
            'constraints': {'supplied': constraints['supplied'], 'items': constraints['items'],
                            'default_bounds': constraints['default_bounds']},
            'case_bounds': case_bounds,
        },
        'screening': screening,
        'evidence_matrix': evidence,
        'time_trends': trends,
        'topic_evolution': {
            'canonicalization': {
                'n_canonical_topics': len(topic_evolution),
                'variants': {k: v for k, v in sorted(topic_meta['variants'].items())},
                'ambiguous_terms': topic_meta['ambiguous_terms'],
                'auto_topics': topic_meta.get('auto_topics'),
                'rule': 'keywords map through aliases and canon_surface; lexicon phrases also match title and abstract; records without any topic get deterministic keyphrase topics',
            },
            'topics': {label: dict(topic_evolution[label], ids=per_topic[label]['ids'],
                                   by_year=per_topic[label]['years'])
                       for label in sorted(topic_evolution)},
            'unclassified_ids': unclassified,
            'stages': stages,
        },
        'representative_works': reps,
        'research_gaps': gaps,
        'research_frontier': frontier,
        'conflict_evidence': conflicts,
        'research_proposal': proposal,
        'constraints': constraints,
        'claims': claims,
        'uncertainty': uncertainty,
        'change_log': change_log,
        'verification': {'checked': False, 'passed': None,
                         'note': 'run the verify subcommand or use run which embeds verification'},
    }
    proto_obj = protocol if isinstance(protocol, dict) else {'source': 'default'}
    boundaries = build_boundaries(question, constraints, screening, trends, gaps, conflicts, kept,
                                  proto_obj, corpus['skipped'], case_bounds, protocol_source)
    review = build_literature_review(question, kept, evidence, trends, topic_evolution, per_topic,
                                     stages, reps, gaps, conflicts, frontier, proposal,
                                     constraints, proto_obj, boundaries)
    bias = build_bias_assessment(kept, trends, topic_evolution, gaps, conflicts, screening)
    fact_inf = build_fact_inference_unknown(question, kept, evidence, trends, topic_evolution, per_topic,
                                            gaps, conflicts, frontier, proposal, screening)
    timeline = build_timeline(trends, per_topic, topic_evolution, reps)
    recommendations = build_recommendations(gaps, frontier, proposal, constraints)
    methods_block = build_methods_block(cfg)
    comparison_index = {
        'n_rows': len(evidence),
        'fields': sorted({k for row in evidence for k in (row.get('comparison_fields') or {})}),
        'extra_field_keys': sorted({k for rec in kept for k in (rec.get('extra') or {})}),
        'rule': '每条证据行含 comparison_fields（年份/被引/篇均被引/摘要/局限数/主题 + 输入记录中的额外标量或短列表字段）、inclusion_reason 与 locator，可直接跨来源比较',
        'by_id': {row['id']: row['comparison_fields'] for row in evidence},
    }
    protocol_bundle = {
        'source': protocol_source,
        'search_protocol_supplied': protocol_source == 'case',
        'screening_criteria_applied': list(screening['criteria']),
        'declared_criteria': list(screening['declared_criteria']),
        'prospective_protocol': screening['prospective_protocol'],
        'note': 'search_protocol 汇总：case 提供的检索/筛选协议 + 本次实际应用的纳排标准 + 前瞻性（未执行）协议',
    }
    result['literature_review'] = review
    result['fact_inference_unknown'] = fact_inf
    result['bias_assessment'] = bias
    result['boundaries'] = boundaries
    result['search_protocol'] = protocol_bundle
    result['timeline'] = timeline
    result['comparison_fields'] = comparison_index
    result['references'] = review['references']
    result['recommendations'] = recommendations
    result['methods'] = methods_block
    result['change_log'].append('composed literature review: %d sections, %d agreements, %d disagreements, %d references' % (
        review['n_sections'], len(review['agreements']), len(review['disagreements']), len(review['references'])))
    result['change_log'].append('assessed bias (%d items, overall=%s), wrote %d boundary statements, %d timeline events and %d recommendations' % (
        bias['n_items'], bias['level'], len(boundaries['boundary_statements']), timeline['n_years'], recommendations['n_items']))
    native = set(result.keys())
    if original_contract is not None:
        result['output_contract'] = original_contract
        result['contract_preserved'] = {'output_contract_copied': True,
                                        'n_required_fields': len(contract_fields)}
    resolved = []
    for spec in contract_spec_list:
        name = spec['name']
        desc = spec.get('description', '')
        cands = contract_candidates(name) or [field_key(name)]
        ov_key = next((c for c in [field_key(name)] + cands if c in ov_norm), None)
        if ov_key is not None:
            result[name] = ov_norm[ov_key]
            resolved.append({'field': name, 'resolution': 'override:agent'})
            continue
        hit = next((c for c in cands if c in result and c not in ('contract_fields', 'output_contract')), None)
        if hit:
            if name != hit:
                result[name] = result[hit]
            resolved.append({'field': name, 'resolution': 'native' if hit == name else 'native:' + hit})
            continue
        alias_hit = next((CONTRACT_ALIASES[c] for c in cands
                          if c in CONTRACT_ALIASES and CONTRACT_ALIASES[c] in result), None)
        if alias_hit:
            result[name] = result[alias_hit]
            resolved.append({'field': name, 'resolution': 'alias:' + alias_hit})
            continue
        zh_hit = zh_alias_target(name)
        if zh_hit in result:
            result[name] = result[zh_hit]
            resolved.append({'field': name, 'resolution': 'alias_zh:' + zh_hit})
            continue
        sem_hit = semantic_target(name, desc)
        if sem_hit and sem_hit in result:
            result[name] = result[sem_hit]
            resolved.append({'field': name, 'resolution': 'semantic:' + sem_hit})
            continue
        copied = False
        for cand in [name] + cands:
            if cand in case_dict:
                result[name] = case_dict[cand]
                resolved.append({'field': name, 'resolution': 'copied_from_case'})
                copied = True
                break
        if copied:
            continue
        result[name] = {'status': 'not_computed',
                        'reason': 'no derivation rule for this contract field; see available_fields',
                        'available_fields': sorted(native)}
        resolved.append({'field': name, 'resolution': 'not_computed'})
    result['contract_fields'] = resolved
    unresolved_fields = sorted(c['field'] for c in resolved if c['resolution'] == 'not_computed')
    resolved_fields = sorted(c['field'] for c in resolved if c['resolution'] != 'not_computed')
    if n_included > 0:
        if unresolved_fields:
            hard_issues.append('unresolved_contract_fields:%d' % len(unresolved_fields))
        status = 'partial' if hard_issues else 'complete'
    pending_blocks = ('completion', 'requirements_trace')
    core_present = [name for name in CORE_DELIVERABLES if name in result or name in pending_blocks]
    core_missing = [name for name in CORE_DELIVERABLES if name not in result and name not in pending_blocks]
    completion = {
        'deliverables_complete': not core_missing,
        'core_deliverables': list(CORE_DELIVERABLES),
        'n_core_deliverables': len(CORE_DELIVERABLES),
        'n_core_present': len(core_present),
        'missing_core_sections': core_missing,
        'n_contract_fields': len(resolved),
        'resolved_contract_fields': resolved_fields,
        'unresolved_contract_fields': unresolved_fields,
        'n_unresolved_contract_fields': len(unresolved_fields),
        'data_limitations': list(issues),
        'skipped_materials': len(corpus['skipped']),
        'note': 'status=complete 表示核心交付块均已计算并写入 result.json；数据层面的限制（缺年份、跨度短、未检出拐点、附加材料缺失等）记录在 issues 与 data_limitations，不代表交付缺失',
    }
    result['completion'] = completion
    requirements_trace = build_requirements_trace(case_requirements, resolved, set(result.keys()), core_missing)
    result['requirements_trace'] = requirements_trace
    result['status'] = status
    result['issues'] = issues
    if n_included > 0:
        tail = '状态 %s' % status
        if issues:
            tail += '；数据限制：' + ', '.join(issues)
        result['summary'] = summary + tail + '。'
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
        'frontier': [[f.get('rank'), f.get('topic'), f.get('state'), f.get('score')]
                     for f in (result.get('research_frontier') or {}).get('items', [])],
        'conflicts': [[c.get('conflict_id'), c.get('gap_id'), c.get('status'), c.get('support_ids')]
                      for c in (result.get('conflict_evidence') or {}).get('items', [])],
        'proposal': {'status': (result.get('research_proposal') or {}).get('status'),
                     'basis_ids': (result.get('research_proposal') or {}).get('basis_ids'),
                     'basis_frontier_topics': (result.get('research_proposal') or {}).get('basis_frontier_topics'),
                     'basis_gap_ids': (result.get('research_proposal') or {}).get('basis_gap_ids'),
                     'constraints_supplied': (result.get('research_proposal') or {}).get('constraints_supplied')},
        'claims': [[c.get('claim_id'), c.get('kind'), c.get('supports')] for c in result.get('claims', [])],
        'review': {'title': (result.get('literature_review') or {}).get('title'),
                   'sections': [[s.get('heading'), s.get('supports')]
                                for s in (result.get('literature_review') or {}).get('sections', [])],
                   'agreements': (result.get('literature_review') or {}).get('agreements'),
                   'disagreements': (result.get('literature_review') or {}).get('disagreements')},
        'bias': [[b.get('type'), b.get('level')] for b in (result.get('bias_assessment') or {}).get('items', [])],
        'boundaries': (result.get('boundaries') or {}).get('boundary_statements'),
        'protocol': {'source': (result.get('search_protocol') or {}).get('source'),
                     'queries': ((result.get('search_protocol') or {}).get('prospective_protocol') or {}).get('suggested_queries'),
                     'status': ((result.get('search_protocol') or {}).get('prospective_protocol') or {}).get('status')},
        'fact_inference': {'counts': (result.get('fact_inference_unknown') or {}).get('counts'),
                           'facts': [[f.get('fact'), f.get('supports')]
                                     for f in (result.get('fact_inference_unknown') or {}).get('facts', [])],
                           'unknowns': [[u.get('item'), u.get('reason')]
                                        for u in (result.get('fact_inference_unknown') or {}).get('unknowns', [])]},
        'timeline': [[e.get('year'), e.get('n'), e.get('new_topics'), e.get('representative_ids')]
                     for e in (result.get('timeline') or {}).get('events', [])],
        'comparison_fields': (result.get('comparison_fields') or {}).get('by_id'),
        'recommendations': [[r.get('id'), r.get('action')] for r in (result.get('recommendations') or {}).get('items', [])],
        'methods': (result.get('methods') or {}).get('parameters'),
        'requirements_trace': [[r.get('requirement'), r.get('status'), r.get('mapped_to')]
                               for r in (result.get('requirements_trace') or {}).get('items', [])],
    }


def verify_result(case, case_path, result, cfg, extra_dirs=None, overrides=None):
    '''Recompute from input and compare with the provided result.'''
    checks = []

    def check(name, ok, detail=''):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        return bool(ok)

    if not isinstance(result, dict):
        check('result_is_object', False, 'result must be a JSON object')
        return {'passed': False, 'n_checks': 1, 'n_failed': 1, 'failed': ['result_is_object'], 'checks': checks}
    try:
        fresh = build_result(case, case_path, cfg, extra_dirs, overrides=overrides)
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
                  ('frontier_match', fresh_proj['frontier'], got_proj['frontier']),
                  ('conflicts_match', fresh_proj['conflicts'], got_proj['conflicts']),
                  ('proposal_match', fresh_proj['proposal'], got_proj['proposal']),
                  ('claims_match', fresh_proj['claims'], got_proj['claims']),
                  ('review_match', fresh_proj['review'], got_proj['review']),
                  ('bias_match', fresh_proj['bias'], got_proj['bias']),
                  ('boundaries_match', fresh_proj['boundaries'], got_proj['boundaries']),
                  ('protocol_match', fresh_proj['protocol'], got_proj['protocol']),
                  ('fact_inference_match', fresh_proj['fact_inference'], got_proj['fact_inference']),
                  ('timeline_match', fresh_proj['timeline'], got_proj['timeline']),
                  ('comparison_fields_match', fresh_proj['comparison_fields'], got_proj['comparison_fields']),
                  ('recommendations_match', fresh_proj['recommendations'], got_proj['recommendations']),
                  ('methods_match', fresh_proj['methods'], got_proj['methods']),
                  ('requirements_trace_match', fresh_proj['requirements_trace'], got_proj['requirements_trace'])]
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
        for f in (result.get('research_frontier') or {}).get('items', []):
            for sid in f.get('support_ids', []):
                if sid not in ev_set:
                    bad_refs.append('frontier:' + str(sid))
        for cf in (result.get('conflict_evidence') or {}).get('items', []):
            for sid in cf.get('support_ids', []):
                if sid not in ev_set:
                    bad_refs.append('conflict:' + str(sid))
        for sid in (result.get('research_proposal') or {}).get('basis_ids', []):
            if sid not in ev_set:
                bad_refs.append('proposal:' + str(sid))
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
        prop_got = result.get('research_proposal') or {}
        prop_ok = (prop_got.get('bounded') is True and prop_got.get('executed') is False
                   and prop_got.get('status') in ('proposed', 'not_proposed'))
        check('proposal_bounded_unexecuted', prop_ok, 'status=%r bounded=%r executed=%r' % (
            prop_got.get('status'), prop_got.get('bounded'), prop_got.get('executed')))
        contract_names = [c.get('field') for c in result.get('contract_fields', []) if isinstance(c, dict)]
        missing_contract = [name for name in contract_names if name not in result]
        check('contract_fields_present', not missing_contract, ', '.join(str(x) for x in missing_contract[:8]))
        orig_contract = None
        if isinstance(case, dict):
            for key in CONTRACT_KEYS:
                if key in case and case[key] not in (None, '', [], {}):
                    orig_contract = case[key]
                    break
        preserved = orig_contract is None or result.get('output_contract') == orig_contract
        check('output_contract_preserved', preserved,
              '' if preserved else 'original output_contract missing or altered in result')
        ev_text = {}
        for row in ev:
            if isinstance(row, dict):
                hay = ' '.join([row.get('title') or '', row.get('excerpt') or '',
                                ' '.join(row.get('limitations') or [])])
                ev_text[row.get('id')] = norm_text(hay)
        bad_quotes = []
        n_quotes = 0
        for c in result.get('claims', []):
            for q in (c.get('evidence_quotes') or []) if isinstance(c, dict) else []:
                n_quotes += 1
                if not isinstance(q, dict):
                    bad_quotes.append(str(c.get('claim_id')) + ':not_object')
                    continue
                qid = q.get('id')
                qt = norm_text(q.get('quote'))
                if qid not in ev_set or not qt or qt not in ev_text.get(qid, '') or not q.get('field'):
                    bad_quotes.append(str(c.get('claim_id')) + ':' + str(qid))
        quotes_ok = not bad_quotes and (n_quotes > 0 or not result.get('claims'))
        check('evidence_quotes_traceable', quotes_ok,
              'n_quotes=%d; ' % n_quotes + ', '.join(bad_quotes[:8]))
        allowed_res = ('native', 'alias:', 'alias_zh:', 'semantic:', 'copied_from_case', 'not_computed',
                       'override:')
        bad_res = []
        for c in result.get('contract_fields', []):
            if not isinstance(c, dict):
                bad_res.append('not_object')
                continue
            field = c.get('field')
            res_text = str(c.get('resolution') or '')
            if not field or not any(res_text == p or res_text.startswith(p) for p in allowed_res):
                bad_res.append(str(field) + ':' + res_text[:30])
                continue
            if res_text == 'not_computed':
                if not isinstance(result.get(field), dict):
                    bad_res.append(str(field) + ':not_computed_not_object')
            elif res_text.startswith('override:'):
                if field not in result or result.get(field) in (None, ''):
                    bad_res.append(str(field) + ':override_value_missing')
            elif res_text != 'copied_from_case':
                base = res_text.split(':', 1)[1] if ':' in res_text else field
                if base not in result:
                    bad_res.append(str(field) + ':target_missing:' + base)
        check('contract_resolutions_valid', not bad_res, ', '.join(bad_res[:8]))
        cmp_bad = [str(row.get('id')) for row in ev
                   if isinstance(row, dict)
                   and not (isinstance(row.get('comparison_fields'), dict) and row.get('comparison_fields'))]
        check('evidence_rows_have_comparison_fields', not cmp_bad, ', '.join(cmp_bad[:8]))
        loc_bad = [str(row.get('id')) for row in ev
                   if isinstance(row, dict)
                   and not (row.get('locator') and row.get('source_file') and row.get('quote')
                            and row.get('inclusion_reason'))]
        check('evidence_locators_present', not loc_bad, ', '.join(loc_bad[:8]))
        scr = result.get('screening') or {}
        rat = scr.get('rationale') or []
        rat_ids = {r.get('id') for r in rat if isinstance(r, dict)}
        need_ids = set(ev_ids) | {r.get('id') for r in (scr.get('excluded') or []) if isinstance(r, dict)}
        miss_rat = sorted(str(x) for x in need_ids if x not in rat_ids)
        check('screening_rationale_complete', (bool(rat) or not need_ids) and not miss_rat,
              'n_rationale=%d missing=%s' % (len(rat), ', '.join(miss_rat[:8])))
        span_bad = []
        for row in ev:
            if not isinstance(row, dict):
                continue
            q = norm_text(row.get('quote'))
            if not q:
                continue
            span = row.get('quote_span')
            if not (isinstance(span, list) and len(span) == 2 and all(isinstance(x, int) for x in span)
                    and 0 <= span[0] < span[1]):
                span_bad.append(str(row.get('id')))
        check('evidence_quotes_spanned', not span_bad, ', '.join(span_bad[:8]))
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


def error_result(case_id, message, output_fields=None, case=None, detail=None):
    '''Last-resort honest result.json when the pipeline raises unexpectedly.'''
    fields = list(output_fields or [])
    case_dict = case if isinstance(case, dict) else {}
    result = {
        'schema_version': SCHEMA_VERSION,
        'case_id': case_id or 'unknown-case',
        'status': 'insufficient_input',
        'issues': ['internal_error'],
        'research_question': pick_text(case_dict, QUESTION_KEYS) or 'not supplied in input; analysis follows the corpus topic',
        'summary': '分析流程在运行时发生错误，未计算趋势/主题/空白等结果；本文件为诚实降级输出。错误：' + norm_text(message)[:200],
        'error': {'type': 'internal_error', 'message': norm_text(message)[:400],
                  'detail': norm_text(detail)[:300] if detail else ''},
        'scope': {'n_records_input': 0, 'n_unique': 0, 'n_included': 0, 'n_excluded': 0},
        'screening': {'n_raw_records': 0, 'n_included': 0, 'n_excluded': 0,
                      'criteria': ['internal error fallback: analysis aborted']},
        'evidence_matrix': [],
        'time_trends': {'annual': [], 'windows': [], 'turning_points': [], 'fluctuations': [],
                        'turn_status': 'internal_error',
                        'basis_sensitivity': {'turning_point_differs_across_bases': False,
                                              'shifted_records': [], 'per_basis': {}}},
        'topic_evolution': {'topics': {}, 'stages': []},
        'representative_works': {'stages': []},
        'research_gaps': {'items': [], 'n_gaps': 0, 'n_single_source': 0,
                          'rule': 'internal error fallback: no gap analysis'},
        'research_frontier': {'status': 'no_emerging_signal', 'signal': 'none', 'items': [], 'candidate_topics': [],
                              'rule': 'internal error fallback: no frontier analysis',
                              'note': 'not computed', 'scope_note': 'not computed'},
        'conflict_evidence': {'items': [], 'n_conflicts': 0,
                              'rule': 'internal error fallback: no conflict analysis',
                              'scope_note': 'not computed'},
        'research_proposal': {'proposal_id': 'P01', 'status': 'not_proposed', 'bounded': True,
                              'executed': False, 'basis_ids': [], 'confidence': 'low',
                              'objective': 'not proposed (analysis aborted)'},
        'claims': [],
        'uncertainty': {'level': 'high',
                        'items': [{'kind': 'internal_error',
                                   'detail': 'analysis aborted; no results computed', 'ids': []}],
                        'limits': ['internal error fallback: no analysis result is claimed']},
        'change_log': ['analysis aborted with internal error; wrote honest fallback result'],
        'verification': {'checked': False, 'passed': None, 'note': 'not run after internal error'},
        'literature_review': {'title': '（未生成）', 'status': 'not_composed', 'sections': [], 'agreements': [],
                              'disagreements': [], 'references': [], 'n_sections': 0, 'note': 'analysis aborted'},
        'bias_assessment': {'level': 'undetermined', 'items': [], 'n_items': 0, 'note': 'analysis aborted'},
        'boundaries': {'in_scope': [], 'out_of_scope': [], 'assumptions': [], 'evidence_limits': [],
                       'not_claimed': [], 'boundary_statements': [], 'applicable': [], 'not_applicable': [],
                       'note': 'analysis aborted'},
        'fact_inference_unknown': {'facts': [], 'inferences': [], 'unknowns': [],
                                   'counts': {'n_facts': 0, 'n_inferences': 0, 'n_unknowns': 0},
                                   'note': 'analysis aborted'},
        'search_protocol': {'source': 'unknown', 'search_protocol_supplied': False,
                            'prospective_protocol': {'status': 'not_proposed', 'executed': False},
                            'note': 'analysis aborted'},
        'timeline': {'events': [], 'n_years': 0, 'note': 'analysis aborted'},
        'comparison_fields': {'n_rows': 0, 'fields': [], 'by_id': {}, 'note': 'analysis aborted'},
        'references': [],
        'recommendations': {'items': [], 'n_items': 0, 'note': 'analysis aborted'},
        'methods': {'pipeline': [], 'parameters': {}, 'rules': [], 'note': 'analysis aborted'},
        'completion': {'deliverables_complete': False, 'n_core_present': 0, 'missing_core_sections': [],
                       'n_contract_fields': 0, 'unresolved_contract_fields': [],
                       'data_limitations': ['internal_error'], 'note': 'analysis aborted'},
        'requirements_trace': {'items': [], 'n_items': 0, 'counts': {}, 'note': 'analysis aborted'},
    }
    orig = None
    for key in CONTRACT_KEYS:
        if key in case_dict and case_dict[key] not in (None, '', [], {}):
            orig = case_dict[key]
            break
    if orig is not None:
        result['output_contract'] = orig
    resolved = []
    for name in fields:
        if name in result:
            resolved.append({'field': name, 'resolution': 'native'})
            continue
        if name in case_dict:
            result[name] = case_dict[name]
            resolved.append({'field': name, 'resolution': 'copied_from_case'})
            continue
        result[name] = {'status': 'not_computed', 'reason': 'analysis aborted before computing this field',
                        'available_fields': ['case_id', 'status', 'error', 'summary', 'uncertainty']}
        resolved.append({'field': name, 'resolution': 'not_computed'})
    result['contract_fields'] = resolved
    return result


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
    ans = result.get('answer_synthesis') or {}
    if ans.get('text'):
        add('## 研究者综述（agent_synthesis）')
        add('')
        add(ans.get('text'))
        add('')
    rev = result.get('literature_review') or {}
    add('## 文献综述')
    add('')
    if rev.get('sections'):
        for sec in rev.get('sections', []):
            add('### %s' % (sec.get('heading') or '小节'))
            add('')
            add(sec.get('text') or '—')
            add('')
        if rev.get('agreements'):
            add('- 一致点：')
            for a in rev.get('agreements', []):
                add('  - %s（支持：%s）' % ((a.get('statement') or '—')[:240], ', '.join(a.get('supports', []))))
        if rev.get('disagreements'):
            add('- 分歧点：')
            for d in rev.get('disagreements', []):
                add('  - %s（支持：%s）' % ((d.get('statement') or '—')[:240], ', '.join(d.get('supports', []))))
        add('- 参考文献：%d 条（id/title/year/venue/doi/topics/locator 见 references 块）' % len(rev.get('references') or []))
    else:
        add('- 未生成综述：%s' % (rev.get('note') or rev.get('status') or '—'))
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
    fr = result.get('research_frontier') or {}
    add('## 研究前沿')
    add('')
    add('- 状态：%s；规则：%s' % (fr.get('status'), fr.get('rule')))
    add('- 说明：%s' % fr.get('scope_note', ''))
    if fr.get('items'):
        add('')
        add('| 排名 | 主题 | 状态 | 权重 | 得分 | 总篇数 | 占比变化 | 窗口计数 | 最近阶段 | 置信度 |')
        add('| ---: | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |')
        for f in fr['items']:
            add('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
                f['rank'], f['topic'], f['state'], f['weight'], f['score'], f['total'],
                f['share_delta'], j(f.get('window_counts')), f.get('recent_stage'), f['confidence']))
        for f in fr['items']:
            add('- %s：%s（支持：%s）' % (f['topic'], f.get('rationale_zh', ''), ', '.join(f.get('support_ids', []))))
    else:
        add('- 未检出新兴/增长主题：%s' % fr.get('note'))
    if fr.get('leading_non_frontier'):
        add('- 非前沿对照（稳定/衰退主题）：%s' % '、'.join('%s(%s,%s)' % (x['topic'], x['state'], x['total']) for x in fr['leading_non_frontier']))
    add('')
    cf_block = result.get('conflict_evidence') or {}
    add('## 冲突证据')
    add('')
    add('- 判定规则：%s' % cf_block.get('rule'))
    if cf_block.get('items'):
        for cf in cf_block['items']:
            add('- %s（对应 %s，%s，独立文献 %s，置信度 %s）：%s' % (
                cf['conflict_id'], cf['gap_id'], cf['status'], cf['distinct_records'], cf['confidence'], cf['statement']))
            for st in cf.get('statements', []):
                add('  - %s · %s%s：%s' % (st['id'], st['field'],
                                           '（冲突线索：' + ', '.join(st['cues']) + '）' if st.get('cues') else '',
                                           st['quote']))
    else:
        add('- 未发现：%s' % cf_block.get('scope_note'))
    add('')
    pr = result.get('research_proposal') or {}
    add('## 限定研究方案（proposal）')
    add('')
    add('- %s：status=%s，bounded=%s，executed=%s，置信度 %s' % (
        pr.get('proposal_id'), pr.get('status'), pr.get('bounded'), pr.get('executed'), pr.get('confidence')))
    add('- 目标：%s' % pr.get('objective'))
    add('- 约束来源：%s' % ('输入 case' if pr.get('constraints_supplied') else '未提供显式约束，使用默认边界'))
    for c in pr.get('constraints', []) or []:
        add('  - 输入约束：%s' % c)
    for b in pr.get('default_bounds', []) or []:
        add('  - 默认边界：%s' % b)
    if pr.get('questions'):
        add('- 研究问题：')
        for qtext in pr['questions']:
            add('  - %s' % qtext)
    if pr.get('steps'):
        add('- 步骤（全部为 proposed，未执行）：')
        for step in pr['steps']:
            add('  - 步骤 %s [%s]：%s' % (step['step'], step['status'], step['action']))
    add('- 依据记录：%s；依据空白：%s；依据前沿：%s；依据冲突：%s' % (
        ', '.join(pr.get('basis_ids', [])), ', '.join(pr.get('basis_gap_ids', [])),
        ', '.join(pr.get('basis_frontier_topics', [])), ', '.join(pr.get('basis_conflict_ids', []))))
    add('- 明确不声明：%s' % '；'.join(pr.get('not_claimed', [])))
    for lim in pr.get('limits', []):
        add('  - 限制：%s' % lim)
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
    bias = result.get('bias_assessment') or {}
    add('## 偏倚评估')
    add('')
    add('- 总体等级：%s' % (bias.get('level') or 'undetermined'))
    for b in bias.get('items', []):
        add('- %s（%s）：%s；缓解：%s' % (b.get('type'), b.get('level'), b.get('detail') or '—',
                                         b.get('mitigation') or '—'))
    add('')
    fi = result.get('fact_inference_unknown') or {}
    fc = fi.get('counts') or {}
    add('## 事实、推断与未知')
    add('')
    add('- 计数：facts=%s，inferences=%s，unknowns=%s' % (
        fc.get('n_facts', 0), fc.get('n_inferences', 0), fc.get('n_unknowns', 0)))
    add('- 事实（可直接回到记录字段）：')
    for f in fi.get('facts', []):
        add('  - [%s] %s（支持：%s）' % (f.get('field') or '—', f.get('fact') or '—',
                                        ', '.join(f.get('supports', [])) or '—'))
    add('- 推断（规则聚合，非直接事实）：')
    for f in fi.get('inferences', []):
        add('  - %s（依据：%s；置信度 %s）' % (f.get('inference') or '—',
                                              ', '.join(f.get('basis', [])) or '—',
                                              f.get('confidence') or '—'))
    add('- 未知/无法确定：')
    for u in fi.get('unknowns', []):
        add('  - %s（%s；%s）' % (u.get('item') or '—', u.get('reason') or '—',
                                  ', '.join(str(x) for x in u.get('ids', [])) or '无 id'))
    if not fi.get('unknowns'):
        add('  - 无')
    add('')
    proto = result.get('search_protocol') or {}
    pp = proto.get('prospective_protocol') or {}
    add('## 检索与筛选协议')
    add('')
    add('- 协议来源：%s（search_protocol_supplied=%s；前瞻性协议状态 %s，executed=%s）' % (
        proto.get('source') or '—', proto.get('search_protocol_supplied'),
        pp.get('status') or '—', pp.get('executed') if pp.get('executed') is not None else '—'))
    add('- 建议检索式（未执行）：%s' % ('；'.join(pp.get('suggested_queries') or []) or '—'))
    add('- 建议检索词：%s' % (', '.join(pp.get('query_terms') or []) or '—'))
    add('- 数据库：%s' % ('；'.join(str(x) for x in (pp.get('databases') or [])) or '—'))
    add('- 时间窗：%s' % (j(pp.get('time_window')) if pp.get('time_window') is not None else '—'))
    add('- 本次实际应用纳排：%s' % ('；'.join(str(x) for x in (proto.get('screening_criteria_applied') or [])) or '—'))
    if proto.get('declared_criteria'):
        add('- case 声明标准：%s' % '；'.join(str(x) for x in proto.get('declared_criteria', [])))
    add('')
    bd = result.get('boundaries') or {}
    add('## 边界与适用条件')
    add('')
    add('- 适用：%s' % ('；'.join(str(x) for x in (bd.get('applicable') or [])) or '—'))
    add('- 不适用：%s' % ('；'.join(str(x) for x in (bd.get('not_applicable') or [])) or '—'))
    for label, key in (('范围内', 'in_scope'), ('范围外', 'out_of_scope'), ('假设', 'assumptions'),
                       ('证据限制', 'evidence_limits'), ('明确不声明', 'not_claimed')):
        vals = bd.get(key) or []
        add('- %s：%s' % (label, '；'.join(str(x) for x in vals) or '无'))
    add('')
    tl = result.get('timeline') or {}
    add('## 时间线')
    add('')
    if tl.get('events'):
        add('| 年份 | 篇数 | 首次出现主题 | 代表作 | 拐点 |')
        add('| --- | ---: | --- | --- | --- |')
        for e in tl.get('events', []):
            tp = e.get('turning_point') or {}
            add('| %s | %s | %s | %s | %s |' % (
                e.get('year'), e.get('n'), ', '.join(e.get('new_topics') or []) or '—',
                ', '.join(e.get('representative_ids') or []) or '—',
                (str(tp.get('direction')) + '/' + str(tp.get('confidence'))) if tp else '—'))
    else:
        add('- 无有年份记录，未生成时间线')
    add('')
    recs = result.get('recommendations') or {}
    add('## 后续建议（proposed，未执行）')
    add('')
    for r in recs.get('items', []):
        add('- %s [%s，executed=%s] %s（依据：%s）' % (
            r.get('id'), r.get('status'), r.get('executed'), r.get('action') or '—',
            ', '.join(r.get('basis', [])) or '—'))
    if not recs.get('items'):
        add('- 无（证据不足，未提出建议）')
    add('')
    trace = result.get('requirements_trace') or {}
    comp = result.get('completion') or {}
    add('## 需求与契约核对')
    add('')
    add('- 核心交付块：%s/%s 已写入（缺失：%s）' % (
        comp.get('n_core_present') or 0, comp.get('n_core_deliverables') or 0,
        ', '.join(comp.get('missing_core_sections') or []) or '无'))
    add('- 契约字段：%s 个，未解析：%s' % (
        comp.get('n_contract_fields') or 0,
        ', '.join(comp.get('unresolved_contract_fields') or []) or '无'))
    if comp.get('data_limitations'):
        add('- 数据限制：%s' % ', '.join(str(x) for x in comp.get('data_limitations') or []))
    add('- 覆盖统计：%s' % j(trace.get('counts') or {}))
    for row in trace.get('items', []):
        if row.get('kind') == 'contract_field':
            continue
        add('- [%s] %s → %s（%s）' % (row.get('status'), (row.get('requirement') or '')[:120],
                                     row.get('mapped_to') or '—', row.get('mapping') or '—'))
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
