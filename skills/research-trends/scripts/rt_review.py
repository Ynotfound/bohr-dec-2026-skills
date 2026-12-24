'''Literature review synthesis, bias and boundary assessment, prospective protocols.

Deterministic, offline, standard library only. Every statement is derived from
the supplied corpus; undetermined items are reported as such.
'''
from __future__ import annotations

import json
import re

from rt_io import norm_key, norm_text
from rt_topics import extract_term_candidates


STOP_WORDS = {'the', 'and', 'for', 'with', 'are', 'was', 'were', 'that', 'this', 'from', 'into',
              'using', 'used', 'study', 'paper', 'based', 'under', 'over', 'between', 'among',
              'have', 'has', 'not', 'but', 'its', 'their', 'our', 'we', 'can', 'may', 'also',
              'such', 'than', 'then', 'when', 'which', 'what', 'how', 'why', 'all', 'any', 'one',
              'two', 'more', 'most', 'some', 'these', 'those', 'been', 'being', 'does', 'did',
              'will', 'would', 'could', 'should', 'about', 'after', 'before', 'during', 'within',
              'without', 'synthetic', 'fictional'}


def _fmt(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def top_terms(texts, limit=8):
    counts = {}
    order = {}
    for text in texts:
        seen = set()
        for tok in extract_term_candidates(text or ''):
            key = norm_key(tok)
            if not key or key in seen:
                continue
            seen.add(key)
            counts[key] = counts.get(key, 0) + 1
            order.setdefault(key, tok)
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [{'term': order[k], 'count': c} for k, c in ranked]


def span_in(text, quote):
    hay = norm_text(text)
    needle = norm_text(quote)
    if not hay or not needle:
        return None
    pos = hay.find(needle)
    if pos < 0:
        return None
    return [pos, pos + len(needle)]


def comparison_fields(rec, ref_year=None):
    '''Comparable extraction fields for one record (metadata + supplied extra keys).'''
    year = rec.get('year')
    citations = rec.get('citations', 0) or 0
    std = {'citations': citations, 'has_abstract': bool(rec.get('abstract')),
           'n_limitations': len(rec.get('limitations') or []),
           'topics': list(rec.get('topics') or [])}
    if year is not None:
        std['year'] = year
        if ref_year is not None:
            std['citations_per_year'] = round(citations / max(1, ref_year - year + 1), 4)
    if rec.get('venue'):
        std['venue'] = rec['venue']
    if rec.get('type'):
        std['type'] = rec['type']
    for key in sorted(rec.get('extra') or {}):
        val = rec['extra'][key]
        if val in (None, '', [], {}):
            continue
        std[str(key)] = val
    return std


def inclusion_reason(rec):
    parts = []
    if rec.get('title') and rec.get('abstract'):
        parts.append('has title and abstract')
    elif rec.get('title'):
        parts.append('has title')
    elif rec.get('abstract'):
        parts.append('has abstract only')
    if rec.get('year') is None:
        parts.append('no parseable year -> kept in evidence matrix, excluded from year statistics')
    else:
        parts.append('year %s from basis %s' % (rec['year'], rec.get('year_basis') or 'unknown'))
    if rec.get('topics'):
        parts.append('topics: ' + ', '.join(rec['topics'][:5]))
    if rec.get('limitations'):
        parts.append('%d explicit limitation statement(s)' % len(rec['limitations']))
    if rec.get('citations', 0):
        parts.append('citations=%s' % rec['citations'])
    return '; '.join(parts) or 'included as non-empty record'


def _section(heading, kind, text, supports, valid):
    clean = sorted({s for s in supports if s in valid})
    return {'heading': heading, 'kind': kind, 'text': text, 'supports': clean}


def build_literature_review(question, records, evidence, trends, topic_evolution,
                            per_topic, stages, reps, gaps, conflicts, frontier,
                            proposal, constraints, protocol, boundaries):
    valid = {row['id'] for row in evidence}
    all_ids = sorted(valid)
    n = len(records)
    years = [rec['year'] for rec in records if rec.get('year') is not None]
    year_range = [min(years), max(years)] if years else None
    type_counts = {}
    venue_counts = {}
    for rec in records:
        key = rec.get('type') or 'unspecified'
        type_counts[key] = type_counts.get(key, 0) + 1
        venue = rec.get('venue')
        if venue:
            venue_counts[venue] = venue_counts.get(venue, 0) + 1
    top_venues = sorted(venue_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    source_files = sorted({rec.get('source_file') for rec in records if rec.get('source_file')})
    evidence_base = {
        'n_records': n,
        'n_with_year': len(years),
        'year_range': year_range,
        'n_with_abstract': sum(1 for rec in records if rec.get('abstract')),
        'n_with_limitations': sum(1 for rec in records if rec.get('limitations')),
        'n_with_keywords': sum(1 for rec in records if rec.get('keywords')),
        'n_with_citations': sum(1 for rec in records if rec.get('citations', 0)),
        'record_types': {k: type_counts[k] for k in sorted(type_counts)},
        'top_venues': [{'venue': v, 'n': c} for v, c in top_venues],
        'source_files': source_files[:50],
        'n_source_files': len(source_files),
    }
    sections = []
    if question:
        scope_text = '研究问题：%s。' % question[:300]
    else:
        scope_text = '研究问题未在输入中显式给出，本综述围绕所给语料的主题展开。'
    scope_text += '证据范围：所给语料去重后 %d 条记录' % n
    if year_range:
        scope_text += '（%d 条有年份，跨度 %d–%d）' % (len(years), year_range[0], year_range[1])
    else:
        scope_text += '（没有记录带可解析年份）'
    scope_text += '；检索协议来源：%s。' % (
        '输入 case 提供' if protocol.get('source') == 'case' else 'case 未提供，见前瞻性协议（仅提议、未执行）')
    if constraints.get('supplied'):
        scope_text += '输入约束 %d 条：%s。' % (
            len(constraints.get('items', [])), '；'.join(constraints.get('items', []))[:240])
    sections.append(_section('研究问题与证据范围', 'scope', scope_text, all_ids, valid))

    base_text = '纳入 %d 条记录，来自 %d 个来源文件；记录类型 %s；主要来源/期刊 %s。元数据覆盖：摘要 %d/%d、关键词 %d/%d、显式局限或未决陈述 %d/%d、被引数 %d/%d。' % (
        n, evidence_base['n_source_files'] or 1, _fmt(evidence_base['record_types']),
        _fmt(evidence_base['top_venues']) if top_venues else '未提供',
        evidence_base['n_with_abstract'], n, evidence_base['n_with_keywords'], n,
        evidence_base['n_with_limitations'], n, evidence_base['n_with_citations'], n)
    sections.append(_section('证据基础与元数据覆盖', 'evidence_base', base_text, all_ids[:15], valid))

    ordered_topics = sorted(topic_evolution, key=lambda k: (-topic_evolution[k].get('total', 0), k))
    if ordered_topics:
        for label in ordered_topics[:6]:
            info = topic_evolution[label]
            ids = sorted(per_topic.get(label, {}).get('ids', []))
            ev = info.get('evidence') or {}
            yr = per_topic.get(label, {}).get('years', {})
            text = '主题“%s”共 %d 篇（占纳入文献 %.1f%%），年份分布 %s，状态 %s（窗口计数 %s，占比变化 %+.4f）；术语变体 %d 个%s。相关记录：%s。' % (
                label, info.get('total', 0), (100.0 * info.get('total', 0) / n) if n else 0.0,
                _fmt(yr) if yr else '无年份信息', info.get('state'),
                _fmt(ev.get('window_counts', {})), float(ev.get('share_delta', 0.0) or 0.0),
                int(info.get('n_variants', 0) or 0),
                '，存在术语漂移' if info.get('terminology_drift') else '',
                ', '.join(ids[:12]) + (' 等' if len(ids) > 12 else ''))
            sections.append(_section('主题综合：' + label, 'theme', text, ids, valid))
        if len(ordered_topics) > 6:
            rest = ordered_topics[6:]
            text = '其余 %d 个主题：%s。' % (len(rest), '；'.join(
                '%s(%s,%s 篇)' % (t, topic_evolution[t].get('state'), topic_evolution[t].get('total'))
                for t in rest[:12]))
            rest_ids = [i for t in rest for i in per_topic.get(t, {}).get('ids', [])]
            sections.append(_section('其余主题', 'theme', text, rest_ids, valid))
    else:
        sections.append(_section('主题综合', 'theme', '语料未能归并出可比较的主题。', [], valid))

    tt = trends or {}
    tp = tt.get('turning_points') or []
    yearly_ids = [sid for row in tt.get('annual', []) for sid in row.get('ids', [])]
    trend_text = '年度产出序列：%s。' % (
        '；'.join('%s 年 %s 篇' % (r['year'], r['n']) for r in tt.get('annual', [])) or '无可解析年份')
    if tp:
        trend_text += '检出持续拐点：%s。' % '；'.join(
            '%d 年%s（前两年均值 %.2f → 后两年均值 %.2f，比例 %s，持续 %s，置信度 %s）' % (
                t['boundary_year'], '上升' if t['direction'] == 'rise' else '回落', t['before_mean'],
                t['after_mean'], t['ratio'], t['sustained'], t['confidence']) for t in tp)
    else:
        trend_text += '未检出持续拐点（%s）。' % tt.get('turn_status')
    if tt.get('fluctuations'):
        trend_text += '单年尖峰判为波动：%s。' % '、'.join(str(s['year']) for s in tt['fluctuations'])
    if stages:
        trend_text += '阶段划分：%s。' % '；'.join('%s %d–%d（%s，%d 篇）' % (
            s['stage'], s['year_span'][0], s['year_span'][1], s['label'], s['n_records']) for s in stages)
    if not year_range:
        trend_text += '年份证据不足，未做时间趋势判断。'
    sections.append(_section('时间趋势与阶段', 'time_trends', trend_text, yearly_ids, valid))

    gap_items = [g for g in gaps.get('items', []) if g.get('status') == 'gap']
    agreements = []
    for g in gap_items:
        agreements.append({'type': 'shared_limitation', 'gap_id': g.get('gap_id'),
                           'statement': (g.get('statement') or '')[:240],
                           'supports': sorted(g.get('support_ids', [])),
                           'confidence': g.get('confidence')})
    shared_topics = []
    for label in sorted(topic_evolution):
        ids = sorted(per_topic.get(label, {}).get('ids', []))
        if len(ids) >= 2:
            shared_topics.append({'topic': label, 'n_records': len(ids), 'ids': ids})
    agree_text = ''
    if shared_topics:
        agree_text += '至少 2 条独立文献共同涉及的主题：%s。' % '；'.join(
            '%s(%d 篇)' % (t['topic'], t['n_records']) for t in shared_topics[:8])
    if gap_items:
        agree_text += '被 ≥%s 条独立文献共同指出的局限/未决问题：%s。' % (
            gaps.get('gap_min_records', 2),
            '；'.join('%s: %s' % (g['gap_id'], (g.get('statement') or '')[:120]) for g in gap_items[:6]))
    if not agree_text:
        agree_text = '语料中未形成多篇文献共同支持的主题或局限陈述。'
    sections.append(_section('跨文献共识（共同主题与共同局限）', 'agreements', agree_text,
                             [i for t in shared_topics[:8] for i in t['ids']], valid))

    disagreement_rows = []
    cf_items = conflicts.get('items') or []
    for cf in cf_items:
        disagreement_rows.append({
            'conflict_id': cf.get('conflict_id'), 'gap_id': cf.get('gap_id'),
            'statement': (cf.get('statement') or '')[:240],
            'n_statements': len(cf.get('statements') or []),
            'supports': sorted(cf.get('support_ids', [])), 'confidence': cf.get('confidence'),
            'status': cf.get('status')})
    if cf_items:
        dis_text = '发现 %d 项冲突证据（仅转述，不裁决）：%s。' % (len(cf_items), '；'.join(
            '%s（%d 条陈述，涉及 %s）：%s' % (
                cf['conflict_id'], len(cf.get('statements') or []),
                ', '.join(cf.get('support_ids', [])), (cf.get('statement') or '')[:160])
            for cf in cf_items[:5]))
    else:
        dis_text = '语料中未发现由多条独立文献显式陈述的冲突（absence of reported conflict 不等于领域一致）。'
    sections.append(_section('冲突与分歧', 'disagreements', dis_text,
                             [sid for cf in cf_items for sid in cf.get('support_ids', [])], valid))

    rep_lines = []
    rep_ids = []
    for st in reps.get('stages', []) or []:
        sel = st.get('selected') or []
        if not sel:
            continue
        ids = [r['id'] for r in sel]
        rep_ids.extend(ids)
        cov = st.get('coverage') or {}
        span = st.get('year_span') or [None, None]
        rep_lines.append('%s（%s–%s，%d 篇）代表：%s；覆盖主题 %d/%d' % (
            st.get('stage'), span[0], span[1], st.get('n_stage_records', 0), ', '.join(ids),
            len(cov.get('covered', [])), len(cov.get('stage_topics', []))))
    rep_text = ('按阶段选取代表作（非总被引排序）：' + '；'.join(rep_lines) + '。') if rep_lines else '未形成分阶段代表作（阶段不足或年份缺失）。'
    sections.append(_section('代表性工作', 'representative_works', rep_text, rep_ids, valid))

    lead_items = [g for g in gaps.get('items', []) if g.get('status') != 'gap']
    gap_text = ''
    if gap_items:
        gap_text += '有证据支撑的研究空白 %d 项（需 ≥%s 条独立文献显式陈述）：%s。' % (
            len(gap_items), gaps.get('gap_min_records', 2), '；'.join(
                '%s[%s，%s 条文献，%s]：%s' % (
                    g['gap_id'], g.get('type'), g.get('distinct_records', 0),
                    g.get('confidence'), (g.get('statement') or '')[:160]) for g in gap_items[:8]))
    else:
        gap_text += '没有空白簇达到 ≥%s 条独立文献的阈值；缺少证据本身不构成空白。' % gaps.get('gap_min_records', 2)
    if lead_items:
        gap_text += '未升级的单源线索 %d 条（各 1 条文献）：%s。' % (
            len(lead_items), '；'.join('%s(%s)' % (g['gap_id'], (g.get('statement') or '')[:80]) for g in lead_items[:8]))
    sections.append(_section('研究空白与未决问题', 'research_gaps', gap_text,
                             [sid for g in gap_items for sid in g.get('support_ids', [])], valid))

    fr_items = frontier.get('items') or []
    if frontier.get('signal') == 'recent_activity_proxy':
        fr_text = '没有新兴/增长主题达到状态阈值；仅按最新窗口活动给出低置信度代理候选（非确认前沿）：%s。' % (
            '；'.join('%s（proxy，score %s，共 %s 篇）' % (it['topic'], it['score'], it['total'])
                      for it in fr_items[:3]) or '无')
    elif fr_items:
        fr_text = '研究前沿候选（基于新兴/增长主题状态与占比变化）：%s。' % '；'.join(
            '%s（%s，score %s，占比变化 %+.4f，共 %s 篇）' % (
                it['topic'], it['state'], it['score'], it['share_delta'], it['total']) for it in fr_items[:3])
    else:
        fr_text = '未检出新兴/增长主题（%s）。' % frontier.get('status')
    pr_text = '限定研究方案 %s：status=%s，bounded=%s，executed=%s，约束来源=%s。' % (
        proposal.get('proposal_id'), proposal.get('status'), proposal.get('bounded'),
        proposal.get('executed'), '输入 case' if proposal.get('constraints_supplied') else '默认边界')
    if proposal.get('objective'):
        pr_text += '目标：%s。' % proposal['objective'][:200]
    sections.append(_section('研究前沿与限定方案', 'frontier_proposal', fr_text + pr_text,
                             [sid for it in fr_items[:3] for sid in it.get('support_ids', [])]
                             + list(proposal.get('basis_ids', [])), valid))

    boundary_statements = list(boundaries.get('boundary_statements', []))
    unc_text = ('；'.join(boundary_statements[:8]) + '。') if boundary_statements else '证据边界见 boundaries。'
    sections.append(_section('证据边界与不确定性', 'boundaries', unc_text, [], valid))

    references = []
    for rec in sorted(records, key=lambda r: r['id']):
        references.append({'id': rec['id'], 'aliases': list(rec.get('aliases') or [rec['id']]),
                           'title': rec.get('title', ''), 'year': rec.get('year'),
                           'venue': rec.get('venue', ''), 'doi': rec.get('doi', ''),
                           'citations': rec.get('citations', 0), 'topics': list(rec.get('topics') or []),
                           'locator': rec.get('locator', ''), 'source_file': rec.get('source_file', '')})
    word_count = sum(len(s['text']) for s in sections)
    return {
        'title': '文献综述：' + (question[:80] if question else '语料主题'),
        'status': 'composed' if n else 'insufficient_input',
        'method': 'deterministic cross-source synthesis from the supplied corpus only; each section lists supporting record ids; facts, inferences and unknowns are separated in fact_inference_unknown',
        'evidence_base': evidence_base,
        'sections': sections,
        'agreements': agreements,
        'disagreements': disagreement_rows,
        'boundary_statements': boundary_statements,
        'references': references,
        'n_sections': len(sections),
        'word_count': word_count,
        'note': '文献综述只重组所给语料中的证据；不包含外部检索，不声明全球完整性或新颖性',
    }


def build_bias_assessment(records, trends, topic_evolution, gaps, conflicts, screening):
    n = len(records)
    items = []

    def add(kind, level, detail, mitigation):
        items.append({'type': kind, 'level': level, 'detail': detail, 'mitigation': mitigation})

    trends = trends or {}
    add('small_sample', 'high' if n < 10 else ('medium' if n < 30 else 'low'),
        'n=%d 条纳入文献%s' % (n, '（<10，比例与拐点稳定性有限）' if n < 10 else ''),
        '所有结论标注置信度；小样本下不宣称统计显著性')
    miss = trends.get('n_missing_year', 0)
    add('missing_year_metadata', 'high' if (n and miss * 2 > n) else ('medium' if miss else 'low'),
        '%d/%d 条记录缺可解析年份，已排除出年度/窗口统计' % (miss, n),
        '缺失项列于 uncertainty.missing_year_ids 与 fact_inference_unknown.unknowns；不猜测年份')
    bs = trends.get('basis_sensitivity') or {}
    shifted = bs.get('shifted_records') or []
    add('year_basis_shift', 'medium' if shifted else 'low',
        '%d 条记录在不同年份口径（online/print/preprint）间不一致；跨口径拐点%s' % (
            len(shifted), '不同' if bs.get('turning_point_differs_across_bases') else '一致或不足以比较'),
        '并列呈现各口径序列与拐点（time_trends.basis_sensitivity），不择一隐藏')
    with_cit = sum(1 for rec in records if rec.get('citations', 0))
    add('citation_bias', 'high' if (n and with_cit == 0) else ('medium' if with_cit < n else 'low'),
        '%d/%d 条记录有被引数；被引受发表年份与领域规模影响' % (with_cit, n),
        '代表作评分中被引仅占 40% 且用阶段内百分位；保留方法首创名额与长尾入选')
    venues = {}
    for rec in records:
        v = rec.get('venue')
        if v:
            venues[v] = venues.get(v, 0) + 1
    top_share = (max(venues.values()) / n) if (venues and n) else 0.0
    add('venue_concentration', 'high' if (top_share >= 0.6 and n >= 4) else ('medium' if top_share >= 0.4 else 'low'),
        '单一来源/期刊最高占比 %.1f%%（%d 个不同 venue）' % (100.0 * top_share, len(venues)),
        '证据矩阵保留 venue 与 source_file，便于按来源复核')
    add('selection_scope', 'medium',
        '语料由输入固定（%d 条），本次分析未做外部检索，不能排除检索/选择偏倚' % n,
        '筛选与检索协议、前瞻性协议及纳排标准公开列出（search_protocol / screening）')
    leads = [g for g in gaps.get('items', []) if g.get('status') != 'gap']
    if leads:
        add('single_source_statements', 'low',
            '%d 条局限/未决陈述仅由单条文献提及，作为单源线索保留' % len(leads),
            '单源线索不计入研究空白与冲突证据')
    if conflicts.get('n_conflicts'):
        add('unresolved_conflict', 'medium',
            '%d 项冲突证据由多篇文献陈述但未裁决' % conflicts.get('n_conflicts'),
            '冲突仅转述双方陈述，不裁决；在 proposal 中列为待验证问题')
    add('language_region_bias', 'undetermined',
        '语料元数据未提供语言/地区字段，无法评估语言与地区偏倚', '如需评估请在检索协议中补充语言与地区限制')
    add('publication_bias', 'undetermined',
        '语料缺少发表状态/阴性结果元数据，无法评估发表偏倚', '不声明效应量或显著性汇总')
    levels = [i['level'] for i in items]
    overall = 'high' if 'high' in levels else ('medium' if 'medium' in levels else 'low')
    return {'level': overall, 'items': items, 'n_items': len(items),
            'note': '偏倚评估仅基于所给语料的可得元数据；level=undetermined 表示语料不足以判断，而非没有偏倚'}


def build_fact_inference_unknown(question, records, evidence, trends, topic_evolution,
                                 per_topic, gaps, conflicts, frontier, proposal, screening):
    facts = []
    ids_all = sorted(row['id'] for row in evidence)
    n = len(records)
    facts.append({'fact': '语料包含 %d 条去重后记录（%d 个证据矩阵行）；研究问题：%s' % (
        n, len(evidence), question[:60] if question else '未提供'), 'supports': ids_all[:15], 'field': 'corpus'})
    years = [r['year'] for r in records if r.get('year') is not None]
    if years:
        by_year = {}
        for r in records:
            if r.get('year') is not None:
                by_year[str(r['year'])] = by_year.get(str(r['year']), 0) + 1
        facts.append({'fact': '有年份记录 %d 条，范围 %d–%d，逐年计数 %s' % (
            len(years), min(years), max(years), _fmt(by_year)), 'supports': [], 'field': 'annual'})
    else:
        facts.append({'fact': '没有任何记录带可解析年份', 'supports': [], 'field': 'annual'})
    facts.append({'fact': '元数据覆盖：摘要 %d、关键词 %d、显式局限/未决 %d、被引数 %d' % (
        sum(1 for r in records if r.get('abstract')), sum(1 for r in records if r.get('keywords')),
        sum(1 for r in records if r.get('limitations')), sum(1 for r in records if r.get('citations', 0))),
        'supports': [], 'field': 'metadata'})
    cited = [r for r in records if r.get('citations', 0)]
    if cited:
        top = sorted(cited, key=lambda r: (-r.get('citations', 0), r['id']))[0]
        facts.append({'fact': '被引最高的记录是 %s（%s 次，%s 年）：%s' % (
            top['id'], top.get('citations'), top.get('year'), (top.get('title') or '')[:120]),
            'supports': [top['id']], 'field': 'citations'})
    for label in sorted(topic_evolution, key=lambda k: (-topic_evolution[k].get('total', 0), k))[:5]:
        yr = per_topic.get(label, {}).get('years', {})
        if yr:
            first = sorted(yr, key=int)[0]
            ids = sorted(per_topic[label]['ids'])
            facts.append({'fact': '主题“%s”最早出现于 %s 年，共 %d 篇' % (label, first, topic_evolution[label].get('total', 0)),
                          'supports': ids[:10], 'field': 'topics'})
    gap_items = [g for g in gaps.get('items', []) if g.get('status') == 'gap']
    for g in gap_items[:5]:
        ev = (g.get('evidence') or [])[:1]
        quote = (ev[0].get('quote') or '')[:140] if ev else (g.get('statement') or '')[:140]
        facts.append({'fact': '显式局限/未决陈述（%s）：%s' % (g.get('gap_id'), quote),
                      'supports': sorted(g.get('support_ids', []))[:8], 'field': 'limitations'})

    inferences = []
    for tp in trends.get('turning_points', []) or []:
        ids = []
        for row in trends.get('annual', []) or []:
            if tp['boundary_year'] - 2 <= row['year'] < tp['boundary_year'] + 2:
                ids.extend(row.get('ids', []))
        inferences.append({'inference': '年度产出在 %d 年前后发生变化（%.2f→%.2f 篇/年，%s）' % (
            tp['boundary_year'], tp['before_mean'], tp['after_mean'],
            '上升' if tp['direction'] == 'rise' else '回落'),
            'basis': sorted(set(ids)), 'confidence': tp.get('confidence', 'medium')})
    for label in sorted(topic_evolution):
        st = topic_evolution[label].get('state')
        if st in ('emerging', 'growing', 'declining'):
            inferences.append({'inference': '主题“%s”判为 %s（基于窗口计数与占比变化）' % (label, st),
                               'basis': sorted(per_topic.get(label, {}).get('ids', [])),
                               'confidence': 'medium'})
    for it in (frontier.get('items') or [])[:3]:
        inferences.append({'inference': '研究前沿%s：%s（%s，score %s）' % (
            '代理候选' if frontier.get('signal') == 'recent_activity_proxy' else '候选',
            it['topic'], it['state'], it['score']),
            'basis': sorted(it.get('support_ids', [])), 'confidence': it.get('confidence', 'low')})
    for g in gap_items:
        inferences.append({'inference': '研究空白 %s（%s，%d 条独立文献）：%s' % (
            g['gap_id'], g.get('type'), g.get('distinct_records', 0), (g.get('statement') or '')[:140]),
            'basis': sorted(g.get('support_ids', [])), 'confidence': g.get('confidence', 'low')})
    for cf in conflicts.get('items', []) or []:
        inferences.append({'inference': '冲突证据 %s 存在未决分歧（仅转述，不裁决）' % cf['conflict_id'],
                           'basis': sorted(cf.get('support_ids', [])), 'confidence': cf.get('confidence', 'low')})
    if proposal.get('status') == 'proposed':
        inferences.append({'inference': '限定研究方案 %s 为待验证建议（未执行）' % proposal.get('proposal_id'),
                           'basis': sorted(proposal.get('basis_ids', [])), 'confidence': proposal.get('confidence', 'low')})

    unknowns = []
    for rec in sorted(records, key=lambda r: r['id']):
        if rec.get('year') is None:
            unknowns.append({'item': '记录 %s 缺可解析年份，未进入年度与窗口统计' % rec['id'],
                             'ids': [rec['id']], 'reason': 'missing_year'})
        elif rec.get('year_basis') == 'text' or 'year_from_text' in (rec.get('issues') or []):
            unknowns.append({'item': '记录 %s 的年份由全文线索恢复，需人工核对原文献' % rec['id'],
                             'ids': [rec['id']], 'reason': 'year_from_text'})
    if not (trends.get('turning_points') or []):
        unknowns.append({'item': '未检出持续拐点（%s）；跨年趋势不能判定为真实拐点' % trends.get('turn_status'),
                         'ids': [], 'reason': 'trend_rule_or_short_span'})
    for g in gaps.get('items', []) or []:
        if g.get('status') != 'gap':
            unknowns.append({'item': '单源线索 %s：%s' % (g['gap_id'], (g.get('statement') or '')[:120]),
                             'ids': sorted(g.get('support_ids', [])), 'reason': 'single_source_only'})
    for cf in conflicts.get('items', []) or []:
        unknowns.append({'item': '冲突 %s 双方陈述均记录在案，孰是未裁决' % cf['conflict_id'],
                         'ids': sorted(cf.get('support_ids', [])), 'reason': 'unresolved_conflict'})
    for s in (screening.get('excluded') or []):
        unknowns.append({'item': '排除记录 %s（%s）未纳入分析' % (s.get('id'), s.get('reason')),
                         'ids': [s.get('id')], 'reason': 'excluded_record'})
    return {'facts': facts, 'inferences': inferences, 'unknowns': unknowns,
            'counts': {'n_facts': len(facts), 'n_inferences': len(inferences), 'n_unknowns': len(unknowns)},
            'note': 'facts=可直接回到记录字段的陈述；inferences=规则从多条记录聚合得到的判断；unknowns=语料缺失或不足，不作结论'}


def build_prospective_protocol(question, protocol, declared_criteria, constraints, records, topic_evolution, trends):
    protocol = protocol if isinstance(protocol, dict) else {}
    supplied = protocol.get('source') == 'case'
    q_texts = [question or ''] + [str(rec.get('title', '')) + ' ' + str(rec.get('abstract', '')) for rec in records]
    terms = [t['term'] for t in top_terms(q_texts, limit=20)
             if len(t['term']) >= 3 and norm_key(t['term']) not in STOP_WORDS][:6]
    queries = []
    if len(terms) >= 3:
        queries.append(' AND '.join('"%s"' % t for t in terms[:2]))
        queries.append(' AND '.join('"%s"' % t for t in terms[:3]))
        queries.append('(%s) AND (%s)' % (' OR '.join('"%s"' % t for t in terms[:3]),
                                         ' OR '.join('"%s"' % t for t in terms[3:6])))
    elif len(terms) == 2:
        queries.append(' AND '.join('"%s"' % t for t in terms))
    elif len(terms) == 1:
        queries.append('"%s"' % terms[0])
    default_inc = [
        '记录须含标题或摘要之一（可识别的文献/来源条目）',
        '记录须与研究问题直接相关，且来自给定材料或其显式引用',
        '同一 DOI 或规范化标题的重复记录合并，保留最早输入的 id',
        '无年份记录保留在证据矩阵，但不进入年度/窗口统计',
    ]
    default_exc = [
        '空记录（无标题且无摘要）排除',
        '无法解析的材料列入 skipped_materials，不猜测其内容',
        '仅有单条文献提及的未决陈述记为单源线索，不升级为研究空白',
    ]
    year_range = trends.get('year_range') if isinstance(trends, dict) else None
    databases = protocol.get('databases')
    if not isinstance(databases, (list, str)) or not databases:
        databases = ['case 未指定数据库；在目标领域可用的文献数据库与预印本平台中执行（由执行者补充）']
    time_window = protocol.get('time_range') or protocol.get('time_window')
    if not time_window:
        time_window = [year_range[0] - 1, year_range[1] + 1] if year_range else 'not specified'
    out = {
        'status': 'proposed_not_executed',
        'executed': False,
        'source': 'case_supplied' if supplied else 'derived_default',
        'research_question': question or '',
        'query_terms': terms,
        'suggested_queries': queries,
        'databases': databases,
        'time_window': time_window,
        'declared_criteria': list(declared_criteria or []),
        'inclusion_criteria': (list(declared_criteria) if declared_criteria else []) + default_inc,
        'exclusion_criteria': default_exc,
        'screening_steps': [
            '按检索式检索并去重（DOI/规范化标题）',
            '题名/摘要初筛：逐条记录给出纳入/排除决定与理由（screening.rationale）',
            '全文复核：抽取年份口径、主题、方法、关键发现与局限（evidence_matrix.comparison_fields）',
            '证据回链：每条结论引用记录 id、字段、原文引文与字符定位（claims / evidence_quotes）',
            '汇总：主题/趋势/空白/冲突、边界与不确定性；复核单源线索与冲突陈述',
        ],
        'constraints_supplied': bool(constraints.get('supplied')) if isinstance(constraints, dict) else False,
        'note': ('case 已提供检索协议；本 Skill 不新增外部检索，前瞻性字段为可复现补充' if supplied
                 else 'case 未提供检索协议；以上为前瞻性（prospective）提议，仅计划、未执行；实际分析范围=输入语料'),
        'limits': ['前瞻性协议未被本次分析执行', '不声明检索穷尽或全球完整性'],
    }
    if protocol:
        out['supplied_protocol' if supplied else 'case_protocol_note'] = protocol
    return out


def build_boundaries(question, constraints, screening, trends, gaps, conflicts, records,
                     protocol, skipped_materials, case_bounds, protocol_source='default'):
    case_bounds = case_bounds if isinstance(case_bounds, dict) else {}
    trends = trends or {}
    n = len(records)
    in_scope = [norm_text(x) for x in (case_bounds.get('in_scope') or []) if norm_text(x)]
    if not in_scope:
        in_scope = ['仅使用输入 case 及其引用的材料（%d 条纳入记录）' % n]
        if question:
            in_scope.append('研究问题：' + question[:200])
    out_of_scope = [norm_text(x) for x in (case_bounds.get('out_of_scope') or []) if norm_text(x)]
    out_of_scope += [
        '未做外部检索或联网补充，不声明语料之外的全球完整性',
        '未运行实验、计算验证或基准测试，不声明已完成的实验',
        '不裁决冲突证据中哪一方正确',
        '不把单源线索或“未检索到”当作研究空白',
    ]
    assumptions = [norm_text(x) for x in (case_bounds.get('assumptions') or []) if norm_text(x)]
    evidence_limits = []
    if trends.get('n_missing_year'):
        evidence_limits.append('%d 条记录缺年份，未进入年度/窗口统计' % trends['n_missing_year'])
    yr = trends.get('year_range')
    if yr and (yr[1] - yr[0] + 1) < 4:
        evidence_limits.append('有年份跨度仅 %d 年（<4），未判定持续拐点' % (yr[1] - yr[0] + 1))
    if n < 10:
        evidence_limits.append('样本量 n=%d 较小，比例与排序稳定性有限' % n)
    if not (trends.get('turning_points') or []):
        evidence_limits.append('未检出持续拐点（%s）' % trends.get('turn_status'))
    if not [g for g in (gaps.get('items') or []) if g.get('status') == 'gap']:
        evidence_limits.append('没有空白簇达到多文献阈值')
    if not conflicts.get('n_conflicts'):
        evidence_limits.append('未发现多文献显式冲突陈述（不等于领域一致）')
    bs = trends.get('basis_sensitivity') or {}
    if bs.get('shifted_records'):
        evidence_limits.append('%d 条记录跨年份口径存在偏移' % len(bs['shifted_records']))
    if skipped_materials:
        evidence_limits.append('%d 个材料引用无法解析或缺失（见 scope.skipped_materials）' % len(skipped_materials))
    if protocol_source != 'case':
        evidence_limits.append('case 未提供检索协议；检索范围为输入语料，前瞻性协议未执行')
    not_claimed = [
        '不声明全球完整性或穷尽检索 (no global completeness)',
        '不声明全球新颖性 (no global novelty)',
        '不声明已执行实验或完成验证 (no completed experiments)',
        '不裁决冲突证据 (no adjudication of conflicting claims)',
        '不将单源线索当作研究空白 (single-source leads are not gaps)',
    ]
    boundary_statements = ['结论仅基于输入语料（%d 条纳入记录）与输入约束；未做外部检索，不代表全球完整性。' % n]
    if yr:
        boundary_statements.append('年份相关结论只覆盖 %d/%d 条有年份记录（%d–%d）。' % (
            trends.get('n_with_year', 0), n, yr[0], yr[1]))
    else:
        boundary_statements.append('没有记录带可解析年份，时间趋势结论不成立。')
    boundary_statements += evidence_limits
    if constraints.get('supplied'):
        boundary_statements.append('输入约束：' + '；'.join(constraints.get('items', []))[:240])
    return {
        'in_scope': in_scope, 'out_of_scope': out_of_scope, 'assumptions': assumptions,
        'evidence_limits': evidence_limits, 'not_claimed': not_claimed,
        'boundary_statements': boundary_statements,
        'applicable': ['输入为带标题/摘要/全文的文献或来源集合，且研究问题可由这些材料部分回答'],
        'not_applicable': [
            '需要外部检索、系统综述全库覆盖或最新文献更新',
            '需要实验验证、因果推断或元分析效应量合并',
            '需要声明全球优先权或全球新颖性',
        ],
        'constraints_supplied': bool(constraints.get('supplied')),
        'protocol_source': protocol_source,
    }


def build_timeline(trends, per_topic, topic_evolution, reps):
    events = {}
    for row in (trends or {}).get('annual', []) or []:
        events[row['year']] = {'year': row['year'], 'n': row['n'],
                               'records': list(row.get('ids', [])), 'new_topics': [],
                               'representative_ids': [], 'turning_point': None}
    for label in sorted(topic_evolution or {}):
        years = (per_topic.get(label, {}) or {}).get('years') or {}
        if years:
            first = int(sorted(years, key=int)[0])
            if first in events:
                events[first]['new_topics'].append(label)
    for st in (reps or {}).get('stages', []) or []:
        for r in st.get('selected', []) or []:
            y = r.get('year')
            if y in events:
                events[y]['representative_ids'].append(r['id'])
    for tp in (trends or {}).get('turning_points', []) or []:
        y = tp.get('boundary_year')
        if y in events:
            events[y]['turning_point'] = {'direction': tp.get('direction'), 'confidence': tp.get('confidence')}
    ordered = []
    for y in sorted(events):
        ev = events[y]
        ev['new_topics'] = sorted(set(ev['new_topics']))
        ev['representative_ids'] = sorted(set(ev['representative_ids']))
        ordered.append(ev)
    return {'events': ordered, 'n_years': len(ordered),
            'note': '按年份列出产出、首次出现主题、代表作与被判定的拐点；仅覆盖有年份记录'}


def build_recommendations(gaps, frontier, proposal, constraints):
    items = []
    for step in (proposal or {}).get('steps', []) or []:
        if step.get('action'):
            items.append({'id': 'R%02d' % (len(items) + 1), 'action': step['action'],
                          'basis': list(proposal.get('basis_ids', [])),
                          'status': 'proposed', 'executed': False})
    for g in (gaps or {}).get('items', []) or []:
        if g.get('status') == 'gap':
            items.append({'id': 'R%02d' % (len(items) + 1),
                          'action': '针对 %s（%s）设计专门验证：%s' % (
                              g['gap_id'], g.get('type'), (g.get('statement') or '')[:140]),
                          'basis': sorted(g.get('support_ids', [])),
                          'status': 'proposed', 'executed': False})
    for it in ((frontier or {}).get('items') or [])[:2]:
        items.append({'id': 'R%02d' % (len(items) + 1),
                      'action': '在更大样本与不同年份口径下复核主题“%s”的增长信号' % it['topic'],
                      'basis': sorted(it.get('support_ids', [])),
                      'status': 'proposed', 'executed': False})
    return {'items': items, 'n_items': len(items),
            'note': '均为待验证建议（proposed，未执行）；依据来自 proposal/gaps/frontier，约束见 constraints',
            'constraints_supplied': bool((constraints or {}).get('supplied'))}


def build_methods_block(cfg):
    cfg = cfg or {}
    return {
        'pipeline': ['load_case', 'collect_corpus', 'normalize', 'merge_same_id', 'dedupe', 'screen',
                     'assign_topics', 'time_trends', 'topic_evolution', 'build_stages',
                     'select_representatives', 'find_gaps', 'find_conflicts', 'compute_frontier',
                     'build_proposal', 'literature_review', 'bias_assessment', 'fact_inference_unknown',
                     'prospective_protocol', 'timeline', 'claims', 'verify'],
        'parameters': {
            'window_size': int(cfg.get('window_size', 3)),
            'basis_priority': list(cfg.get('basis_priority') or ['stated', 'print', 'online', 'preprint']),
            'topic_min_records': int(cfg.get('topic_min_records', 2)),
            'gap_min_records': int(cfg.get('gap_min_records', 2)),
            'gap_cluster_jaccard': float(cfg.get('gap_cluster_jaccard', 0.25)),
            'reps_per_stage': int(cfg.get('reps_per_stage', 3)),
            'turning': dict(cfg.get('turning') or {}),
        },
        'rules': [
            '年份按 stated→print→online→preprint 优先级；缺年份不猜测',
            'DOI/规范化标题并查集去重，保留最早 id',
            '主题由关键词、别名表、词表匹配；无主题记录用确定性自动短语（df>=2）补足',
            '拐点为去尖峰后的 2 年 vs 2 年均值比较（比例与最小差阈值）',
            '空白需 >= gap_min_records 条独立文献显式陈述；单源仅记线索',
            '前沿只表示语料内近期相对增长或近期活跃代理，不宣称全球新颖性',
            '结论均在 claims 中回链证据 id 与原文引文；verify 从输入重算比对',
        ],
        'reproduce': [
            'python3 -B /skills/weekly-skill/scripts/research_trends.py run',
            'python3 -B /skills/weekly-skill/scripts/research_trends.py verify',
        ],
        'note': '阈值与规则同时写入各结果块的 rule 字段与本块 parameters',
    }


REQUIREMENT_KEYS = ('requirements', 'requirement', 'must_include', 'deliverables', 'deliverable',
                    'task_requirements', 'output_requirements', 'expected_outputs', 'checklist',
                    '要求', '任务要求', '交付物', '交付要求', '必须包含')


def extract_case_requirements(case):
    out = []
    if not isinstance(case, dict):
        return out
    for key in REQUIREMENT_KEYS:
        val = case.get(key)
        if val in (None, '', [], {}):
            continue
        raw = val if isinstance(val, list) else [val]
        for item in raw:
            text = ''
            if isinstance(item, str):
                text = norm_text(item)
            elif isinstance(item, dict):
                text = '; '.join('%s=%s' % (k, norm_text(v)) for k, v in sorted(item.items(), key=lambda kv: str(kv[0]))
                                 if isinstance(v, (str, int, float)) and str(v).strip())
            if text and len(text) <= 500 and text not in out:
                out.append(text)
    return out[:15]


CONTRACT_KEYS = ('output_contract', 'output', 'required_output', 'contract', 'output_format',
                 'output_spec', 'outputs', 'expected_output', 'result_contract', 'required_output_fields',
                 '输出契约', '输出要求', '输出字段')
LIST_CONTRACT_KEYS = ('required_fields', 'fields', 'sections', 'must_include', 'required', 'include', 'keys',
                      'required_output_fields', 'output_fields', 'sections_required', 'deliverables',
                      'must_include_fields', '必需字段', '输出字段', '字段')
DESC_KEYS = ('description', 'desc', 'detail', 'details', 'note', 'notes', 'reason', 'why', 'explanation',
             'requirement', 'criteria', '说明', '描述', '要求')


def _spec_name(item):
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for k in ('name', 'field', 'key', 'id'):
            if isinstance(item.get(k), str) and item[k].strip():
                return item[k].strip()
    return ''


def _spec_desc(item):
    if isinstance(item, dict):
        for k in DESC_KEYS:
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                return ' '.join(v.split())
    return ''


def _spec_list(items):
    out = []
    for x in items:
        name = _spec_name(x)
        if name:
            out.append({'name': name, 'description': _spec_desc(x)})
    return out


def contract_specs(case):
    '''Ordered contract fields as {name, description}; mirrors collect_contract_fields.'''
    if not isinstance(case, dict):
        return []
    contract = None
    for key in CONTRACT_KEYS:
        if key in case and case[key] not in (None, '', [], {}):
            contract = case[key]
            break
    if contract is None:
        return []
    specs = []
    if isinstance(contract, str):
        names = [p.strip() for p in re.split(r'[,\n;，；]', contract) if p.strip()]
        specs = [{'name': n, 'description': ''} for n in names]
    elif isinstance(contract, list):
        specs = _spec_list(contract)
    elif isinstance(contract, dict):
        found = False
        for key in LIST_CONTRACT_KEYS:
            val = contract.get(key)
            if isinstance(val, list):
                specs = _spec_list(val)
                found = True
                break
            if isinstance(val, dict):
                for k2 in val:
                    v2 = val[k2]
                    desc = ' '.join(v2.split()) if isinstance(v2, str) else ''
                    specs.append({'name': str(k2), 'description': desc})
                found = True
                break
        if not found:
            skip = {'notes', 'note', 'description', 'format', 'version', 'schema'}
            contract_desc = ''
            for k in ('notes', 'note', 'description', '说明', '描述'):
                if isinstance(contract.get(k), str) and contract[k].strip():
                    contract_desc = ' '.join(contract[k].split())
                    break
            for k in contract:
                if str(k).lower() in skip or k in LIST_CONTRACT_KEYS:
                    continue
                v = contract[k]
                if isinstance(v, str) and v.strip():
                    desc = ' '.join(v.split())
                elif isinstance(v, dict):
                    desc = ' '.join(sv for sv in (v.get(sk) for sk in DESC_KEYS) if isinstance(sv, str)).strip()
                    desc = (' '.join(desc.split()) or contract_desc)[:300]
                else:
                    desc = contract_desc if isinstance(v, (list, bool)) else ''
                specs.append({'name': str(k), 'description': desc})
    out = []
    seen = set()
    for spec in specs:
        if spec['name'] and spec['name'] not in seen:
            seen.add(spec['name'])
            out.append(spec)
    return out


SEMANTIC_ROUTES = [
    (r'(prospective|screening.?protocol|search.?protocol|search.?plan|retrieval.?plan|retrieval.?protocol|search.?strategy|检索协议|检索策略|检索式|检索方案|检索计划|筛选协议|筛选方案|前瞻)', 'search_protocol'),
    (r'(literature.?review|review|synthesis|narrative|综述|文献综合|综合证据|证据综合|研究现状)', 'literature_review'),
    (r'(bias|偏倚|偏误|risk.?of)', 'bias_assessment'),
    (r'(boundar|边界|适用条件|不适用|out.?of.?scope|scope.?limit)', 'boundaries'),
    (r'(fact|inference|unknown|事实|推断|未知|确定与不确定|可确定)', 'fact_inference_unknown'),
    (r'(comparison|comparable|比较字段|对比字段|比较维度|抽取字段|extraction.?fields)', 'comparison_fields'),
    (r'(timeline|时间线|时间轴|里程碑|历程)', 'timeline'),
    (r'(reference|bibliograph|参考文献|引用文献|来源列表|文献列表)', 'references'),
    (r'(recommend|next.?step|future.?direction|建议|后续|展望|对策)', 'recommendations'),
    (r'(requirement|checklist|交付|要求核对|任务清单|需求)', 'requirements_trace'),
    (r'(completion|完成度|交付状态)', 'completion'),
    (r'(methodolog|method|方法|流程|workflow|pipeline)', 'methods'),
    (r'(quality|自查|self.?check|verif|验证|复核|检查)', 'verification'),
    (r'(evidence|证据|matrix|矩阵|quote|引文|locator|定位|来源|source)', 'evidence_matrix'),
    (r'(gap|空白|缺口|未解决|open.?question|局限)', 'research_gaps'),
    (r'(frontier|前沿)', 'research_frontier'),
    (r'(conflict|controvers|disagree|contradict|冲突|争议|矛盾)', 'conflict_evidence'),
    (r'(trend|annual|year|temporal|趋势|年度|年份|时间分布|产出)', 'time_trends'),
    (r'(topic|theme|演化|主题|keyword|关键词|词表|词频)', 'topic_evolution'),
    (r'(representative|landmark|key.?paper|key.?work|key.?study|代表作|代表工作|关键文献)', 'representative_works'),
    (r'(uncertain|limitation|risk|不确定|风险)', 'uncertainty'),
    (r'(proposal|plan|方案|研究设计|study.?design|proposed)', 'research_proposal'),
    (r'(scope|范围|corpus|语料|材料|样本|sample|数据集|database)', 'scope'),
    (r'(screening|screen|eligib|inclusion|exclusion|纳排|筛选|纳入|排除)', 'screening'),
    (r'(claim|assert|statement|结论|断言|回链)', 'claims'),
    (r'(summary|abstract|摘要|概述|总结|answer|report|final)', 'summary'),
    (r'(case.?id|caseid|案例|输入标识)', 'case_id'),
    (r'(status|状态)', 'status'),
    (r'(constraint|约束|限制条件)', 'constraints'),
]


def _route_key(text):
    return norm_key(text).replace(' ', '_').replace('-', '_')


def semantic_target(name, desc=''):
    '''Route a contract field label (and optional description) to a native result key.'''
    for text in (name, desc):
        if not text:
            continue
        key = _route_key(text)
        for pattern, target in SEMANTIC_ROUTES:
            if re.search(pattern, key):
                return target
    return None


def _resolution_target(field, res_text):
    if res_text == 'native':
        return str(field)
    if res_text.startswith('override:'):
        return str(field)
    if ':' in res_text:
        return res_text.split(':', 1)[1]
    if res_text == 'copied_from_case':
        return str(field)
    return ''


def build_requirements_trace(requirements, contract_resolved, present_keys, core_missing):
    rows = []
    for text in requirements or []:
        target = semantic_target(text, '')
        if target and target in present_keys:
            rows.append({'requirement': text, 'kind': 'case_requirement', 'mapped_to': target,
                         'status': 'covered_by_mapping', 'mapping': 'semantic_keywords'})
        else:
            rows.append({'requirement': text, 'kind': 'case_requirement', 'mapped_to': '',
                         'status': 'manual_check_needed', 'mapping': 'no_keyword_route'})
    for c in contract_resolved or []:
        field = str(c.get('field'))
        res_text = str(c.get('resolution'))
        rows.append({'requirement': 'output_contract:' + field, 'kind': 'contract_field',
                     'mapped_to': _resolution_target(field, res_text),
                     'status': 'covered' if res_text != 'not_computed' else 'unresolved',
                     'mapping': res_text})
    for name in core_missing or []:
        rows.append({'requirement': name, 'kind': 'core_deliverable', 'mapped_to': name,
                     'status': 'missing', 'mapping': 'deliverable_check'})
    counts = {}
    for row in rows:
        counts[row['status']] = counts.get(row['status'], 0) + 1
    return {'items': rows, 'n_items': len(rows), 'counts': {k: counts[k] for k in sorted(counts)},
            'note': '逐条核对 case 要求与输出契约字段：mapped_to 为命中的结果块；manual_check_needed 表示无关键词路由，需人工对照正文复核；core_deliverable 仅在缺失时列出'}
