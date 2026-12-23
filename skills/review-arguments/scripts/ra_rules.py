"""Deterministic rule engine, result builder, verifier and naive baseline for review-arguments.

Python 3.10+ standard library only. Offline, deterministic, stable ordering.
"""
import json
import re

import ra_core as core

GENERIC_SUGGESTIONS = ('建议补充论证', '建议加强逻辑', '补充论证', '加强逻辑', '改进论证', '增强逻辑', '建议完善')

CITE_IGNORE = {'previous', 'prior', 'reported', 'shown', 'demonstrated', 'suggested', 'found', 'argued', 'proposed',
               'observed', 'noted', 'entirely', 'have', 'been', 'that', 'has'}

GOAL_CUE = re.compile(
    r'\b(?:we\s+(?:aim|aimed|set\s+out|seek|investigate|examine|test|assess|explore|evaluate|quantify)|'
    r'this\s+(?:study|paper|work|article)\s+(?:aims?|investigates?|examines?|tests?|assesses?|explores?|quantifies?)|'
    r'the\s+(?:aim|objective|goal|purpose)\s+of\s+this\s+(?:study|paper|work)|here\s+we)\b'
    r'|本文(?:旨在|研究|考察|探讨)|本研究(?:旨在|研究|考察|探讨)|旨在', re.I)
GOAL_IGNORE = {'investigate', 'investigates', 'examine', 'examines', 'aim', 'aims', 'assess', 'assesses',
               'evaluate', 'evaluates', 'explores', 'explore', 'test', 'tests', 'quantify', 'quantifies',
               'paper', 'study', 'work', 'article', 'effect', 'effects', 'influence', 'impact',
               'understanding', 'understand', 'here', 'seek', 'sets', 'aimed'}

ABS_CUE = re.compile(
    r'\b(?:prove[sdn]?|guarantee[sd]?|always|never|certainly|definitively|unambiguously|conclusively)\b'
    r'|证明|必然|总是|绝对|毫无疑问', re.I)
SUBJ_RE = re.compile(
    r'\b(\d+)\s+(?:human\s+|healthy\s+|adult\s+)?(?:adults|participants|patients|subjects|samples|'
    r'individuals|students|mice|rats|volunteers)\b', re.I)
DIR_WORDS = {
    'increase': re.compile(
        r'\b(?:increase[sd]?|increasing|higher|rise[sn]?|rose|elevat(?:e|ed|es|ion)|'
        r'positively\s+associated|up[-\s]?regulat\w*|greater)\b|升高|上升|提高|增加|高于|正相关|增强', re.I),
    'decrease': re.compile(
        r'\b(?:decrease[sd]?|decreasing|lower|decline[sd]?|reduc(?:e|ed|es|tion)|diminish(?:ed|es)?|'
        r'negatively\s+associated|down[-\s]?regulat\w*|smaller)\b|下降|降低|减少|低于|负相关|减弱', re.I),
}
NEGATION = re.compile(r'\b(?:no\s+significant|not\s+significant|did\s+not|no\s+(?:increase|decrease|difference|change)|'
                      r'without\s+(?:any\s+)?(?:significant\s+)?change)\b|无显著|未见显著|未发现显著|没有显著|未(?:升高|降低|增加|减少)', re.I)
COMPARATOR = re.compile(
    r'\b(?:than|compared\s+(?:with|to)|versus|vs\.?|relative\s+to|against|control\s+group|baseline|placebo|reference\s+group)\b'
    r'|比|对照|基线|相比', re.I)
SIGNIFICANT = re.compile(
    r'\b(?:statistically\s+significant|significantly\s+(?:higher|lower|greater|better|different|associated|'
    r'improved|reduced|increased|decreased)|significant\s+(?:difference|effect|association|correlation|'
    r'reduction|increase|decrease|improvement))\b|显著(?:高于|低于|差异|相关|改善|降低|提高|增加|减少)', re.I)
STATS_CUE = re.compile(
    r'\bp\s*[<=>]\s*0?\.\d+|\bp\s*=\s*0?\.\d+|\bCI\b|confidence\s+interval|95%\s*(?:CI|interval)|effect\s+size|'
    r'Cohen|\bd\s*=\s*-?\d|η2|η²|\bOR\s*=|\bHR\s*=|\bβ\s*=|\br\s*=\s*-?0?\.\d|置信区间|效应量', re.I)


def _loc(sent):
    return {'section': sent['section'], 'sentence_index': sent['section_index'],
            'sentence_index_global': sent['index'], 'paragraph': sent['paragraph'],
            'char_start': sent['char_start'], 'char_end': sent['char_end']}


def finding(rule, type_, category, severity, severity_basis, sent, basis, suggestion):
    return {'id': None, 'rule': rule, 'type': type_, 'category': category, 'severity': severity,
            'severity_basis': severity_basis, 'location': _loc(sent), 'quote': sent['quote'],
            'basis': basis, 'suggestion': suggestion,
            'review_status': 'needs_review' if severity == 'needs_review' else 'rule_confirmed'}


def _cite_ids(quote):
    ids = set()
    for m in re.finditer(r'\[(\d+(?:\s*[,\-]\s*\d+)*)\]', quote):
        for part in re.split(r'[,\-]', m.group(1)):
            if part.strip().isdigit():
                ids.add(part.strip())
    for m in re.finditer(r'([A-Z][A-Za-z\-]+)\s+et\s+al\.', quote):
        ids.add(m.group(1).lower())
    for m in re.finditer(r'\(([A-Z][A-Za-z\-]+),?\s*(?:19|20)\d{2}[a-z]?\)', quote):
        ids.add(m.group(1).lower())
    return ids


def _ref_matches(ref, ids, quote):
    rid = str(ref['id']).strip().lower()
    if rid in ids:
        return True
    if not rid.isdigit():
        if rid in quote.lower():
            return True
        short = rid.split(':')[-1].split('.')[0]
        if len(short) >= 4 and short in quote.lower():
            return True
    return False


def rule_r1(parsed, design, design_cues):
    out = []
    for c in parsed['claims']:
        s = c['sentence']
        q = c['quote']
        role = s['section']
        st = c['strength']
        if st not in ('certain', 'causal'):
            continue
        cert_cues = core.strength_cues(q, 'certain')
        caus_cues = core.strength_cues(q, 'causal')
        abs_hit = ABS_CUE.search(q)
        if design == 'experimental':
            if st != 'certain' or not abs_hit:
                continue
            sev, dse = 'major', '实验设计支持因果推断，但使用绝对化表述 %s' % abs_hit.group(0)
        elif design == 'correlational':
            if role == 'discussion' and not (cert_cues and abs_hit):
                continue
            sev = 'critical' if role in ('abstract', 'conclusion') else 'major'
            kind = '确定性' if st == 'certain' else '因果性'
            dse = 'Methods 为相关性/观察设计（%s），%s 中的%s主张缺少实验支撑' % (
                '、'.join(design_cues[:4]) or '未列出设计词', role, kind)
        elif design == 'mixed':
            if st != 'certain' or not abs_hit:
                continue
            sev, dse = 'major', '混合设计下使用绝对化表述 %s' % abs_hit.group(0)
        else:
            if st == 'certain' and abs_hit:
                sev, dse = 'major', '未识别到实验设计，但使用绝对化表述 %s' % abs_hit.group(0)
            else:
                sev, dse = 'needs_review', 'Methods 设计无法确认，需人工核对强表述是否有实验支撑'
        cues = sorted(set(cert_cues + caus_cues)) or [c['strength_cue']]
        basis = '%s；触发词：%s；证据句：%s' % (dse, '、'.join(cues), q[:110])
        if cert_cues or st == 'certain':
            sug = ('将 %s 降级为与设计匹配的表述（is consistent with / suggests；中文：提示、与…一致）；'
                   '若保留强结论，需在 Methods/Results 补充随机分组、干预或时序证据，并说明替代解释。'
                   '修改后复核 %s 与 Methods 设计描述是否一致。') % ('/'.join(cues[:3]), role)
        else:
            sug = ('将 %s 改为 is associated with / may contribute to（中文：与…相关、可能促成），'
                   '并补充排除反向因果与混杂的说明；若要作因果结论，请增加干预或纵向设计。'
                   '修改后复核 %s 与 Methods 设计描述是否一致。') % ('/'.join(cues[:3]), role)
        out.append(finding('R1', 'evidence_gap', '证据不足', sev, dse, s, basis, sug))
    return out


def rule_r2(parsed, refs):
    out = []
    for g in parsed['guards']:
        if g['guard'] != 'cited_claim':
            continue
        q = g['quote']
        s = g['sentence']
        ids = _cite_ids(q)
        cite_txt = '、'.join(sorted(ids)) or '未编号引用'
        if not refs:
            out.append(finding(
                'R2', 'citation', '证据不足', 'needs_review', '输入未提供引用原文或摘要，引用支持无法确认', s,
                '转述句引用 %s，但输入没有 references 文本，无法核对文献是否支持该转述：%s' % (cite_txt, q[:90]),
                '人工核对 %s 原文是否报告了该转述（重点：%s）；若文献仅部分支持，把转述收窄到文献实际报告的对象与条件，并保留引用。' % (cite_txt, q[:70])))
            continue
        matched = [r for r in refs if _ref_matches(r, ids, q)]
        if not matched:
            out.append(finding(
                'R2', 'citation', '证据不足', 'needs_review', '引用标识 %s 在提供的引用列表中无对应条目' % cite_txt, s,
                '转述句引用 %s，但提供的引用条目（%s）中没有对应编号或作者，无法核对支持关系。' % (cite_txt, ', '.join(r['id'] for r in refs[:8])),
                '找到 %s 的原文或摘要并核对是否支持“%s”；确认前不要把该句当作已证实事实，也不要凭猜测删除引用标记。' % (cite_txt, q[:60])))
            continue
        cterms = core.content_terms(core.CITE_MARK.sub(' ', q)) - CITE_IGNORE
        rterms = set()
        for r in matched:
            rterms |= core.content_terms(r['text'])
        overlap = sorted(cterms & rterms)
        ratio = (len(overlap) / len(cterms)) if cterms else 1.0
        if cterms and len(overlap) < 2 and ratio < 0.25:
            basis = '引用 %s 的提供文本与转述句共享实词过少（重叠：%s；转述关键词：%s）。' % (
                cite_txt, ', '.join(overlap) or '无', ', '.join(sorted(cterms))[:120])
            sug = ('核对 %s 原文：若文献未报告“%s”，删除该引用或把转述改写为文献实际报告的结论；'
                   '若文献确有报告，请在引用文本中补齐对应证据句后再复核。') % (cite_txt, q[:70])
            out.append(finding('R2', 'citation', '证据不足', 'major',
                               '转述强结论与所给引用文本缺少共同关键词', s, basis, sug))
    return out


def rule_r3(parsed, coverage_terms):
    out = []
    for s in parsed['sentences']:
        if s['section'] not in ('abstract', 'introduction') or s.get('guard'):
            continue
        q = s['quote']
        if not GOAL_CUE.search(q):
            continue
        missing_all = []
        delivered_all = []
        chunk_info = []
        for chunk in re.split(r'\band\b|以及|并且|和|、|;|；', q, flags=re.I):
            terms = core.content_terms(chunk) - GOAL_IGNORE
            if len(terms) < 2:
                continue
            delivered = terms & coverage_terms
            chunk_info.append((chunk.strip(), sorted(terms), sorted(delivered)))
            if len(delivered) / len(terms) < 0.75:
                missing_all.extend(sorted(terms - coverage_terms))
                delivered_all.extend(sorted(delivered))
        if not missing_all:
            continue
        missing_u = sorted(set(missing_all))
        delivered_u = sorted(set(delivered_all))
        basis = '研究目标分句中的关键词 %s 在 Methods/Results 中未出现（已交付：%s）。目标原句：%s' % (
            ', '.join(missing_u), ', '.join(delivered_u) or '无', q[:110])
        sug = ('在 Results 补充与 %s 对应的分析或结果（并同步 Methods 的变量与测量）；'
               '若未实际研究这些内容，则在 Introduction/摘要中把目标收窄为已交付的 %s。'
               '修改后核对摘要、引言与结果章节逐项对应。') % (', '.join(missing_u), ', '.join(delivered_u[:5]) or '现有结果')
        out.append(finding('R3', 'consistency', '论证断裂', 'major',
                           '引言/摘要承诺的研究目标未在方法、结果或讨论中交付', s, basis, sug))
    return out


TOPIC_STOP = {'associated', 'association', 'positive', 'negative', 'positively', 'negatively', 'increase',
              'increased', 'increasing', 'decrease', 'decreased', 'decreasing', 'higher', 'lower', 'greater',
              'smaller', 'significantly', 'significant', 'reported', 'report', 'observed', 'showed', 'show',
              'found', 'results', 'result', 'scores', 'score', 'group', 'groups'}


def _role_text(parsed, roles):
    return ' '.join(s['quote'] for s in parsed['sentences'] if s['section'] in roles)


def rule_r4(parsed):
    out = []
    role_vals = {}
    role_sents = {}
    for s in parsed['sentences']:
        if s['section'] not in ('abstract', 'methods', 'results', 'conclusion'):
            continue
        vals = [m['n'] for m in core.extract_sample_sizes(s['quote'])]
        vals += [int(m.group(1)) for m in SUBJ_RE.finditer(s['quote'])]
        for v in vals:
            role_vals.setdefault(s['section'], set()).add(v)
            role_sents.setdefault(s['section'], []).append((v, s))
    all_vals = set()
    for v in role_vals.values():
        all_vals |= v
    if len(all_vals) <= 1 or len([r for r in role_vals if role_vals[r]]) < 2:
        return out, all_vals
    summary = '; '.join('%s=%s' % (r, ','.join(str(x) for x in sorted(role_vals[r]))) for r in sorted(role_vals))
    method_vals = role_vals.get('methods', set())
    anchor = None
    for role in ('abstract', 'conclusion', 'results', 'methods'):
        for v, s in role_sents.get(role, []):
            if v not in method_vals or role == 'methods' and v not in (role_vals.get('abstract', set()) | role_vals.get('results', set()) | role_vals.get('conclusion', set())):
                anchor = s
                break
        if anchor is not None:
            break
    if anchor is None:
        anchor = role_sents[sorted(role_sents)[0]][0][1]
    basis = '同一研究样本量在不同章节取值不一致：%s；涉及原句：%s' % (summary, anchor['quote'][:100])
    sug = ('统一样本量口径（当前 %s）：以 Methods 实际纳入/分析人数为准，在 Abstract、Results 与 Conclusion 使用同一数字，并说明排除、缺失或分组人数；'
           '修改后复核摘要、方法与结果中所有 N/n 表述一致。') % summary
    out.append(finding('R4', 'consistency', '口径不一致', 'critical',
                       '样本量在不同章节字面冲突，影响可复现性与结果解释', anchor, basis, sug))
    return out, all_vals


def rule_r5(parsed):
    out = []
    left = [s for s in parsed['sentences'] if s['section'] in ('abstract', 'conclusion') and not s.get('guard')]
    right = [s for s in parsed['sentences'] if s['section'] == 'results' and not s.get('guard')]
    for a in left:
        qa = a['quote']
        if NEGATION.search(qa):
            continue
        da = {name for name, pat in DIR_WORDS.items() if pat.search(qa)}
        if len(da) != 1:
            continue
        da = next(iter(da))
        ta = (core.content_terms(qa) - TOPIC_STOP) - {w for w in core.content_terms(qa) if w in TOPIC_STOP}
        best = None
        for b in right:
            qb = b['quote']
            if NEGATION.search(qb):
                continue
            db = {name for name, pat in DIR_WORDS.items() if pat.search(qb)}
            if len(db) != 1:
                continue
            db = next(iter(db))
            if db == da:
                continue
            tb = core.content_terms(qb) - TOPIC_STOP
            shared = sorted(ta & tb)
            if len(shared) >= 2 and (best is None or len(shared) > len(best[2])):
                best = (b, db, shared, qb)
        if best is None:
            continue
        b, db, shared, qb = best
        basis = 'Abstract/Conclusion 称方向为 %s（“%s”），Results 同一主题（%s）报告方向为 %s（“%s”）。' % (
            da, qa[:90], ', '.join(shared[:5]), db, qb[:90])
        sug = ('以 Results 的统计方向为准改写 %s 中的方向表述（或在 Results 说明分组/指标差异）；'
               '复核 %s 与 Results 同一指标的方向词与术语一致，必要时同时修正摘要数值。') % (a['section'], a['section'])
        out.append(finding('R5', 'consistency', '口径不一致', 'critical',
                           '摘要/结论与结果章节对同一主题的方向描述相反', a, basis, sug))
    return out


def rule_r6(parsed, design, design_cues, skip_ids):
    out = []
    for s in parsed['sentences']:
        if s['section'] not in ('discussion', 'conclusion') or s.get('guard') or s['index'] in skip_ids:
            continue
        q = s['quote']
        cms = sorted(set(m.group(0).lower() for m in core.STRENGTH['causal'].finditer(q)))
        if not cms:
            continue
        if core.STRENGTH['hedged'].search(q):
            continue
        if design == 'correlational':
            sev, dse = 'major', 'Methods 仅描述相关性/观察设计（%s），该句使用无限定因果动词' % ('、'.join(design_cues[:4]) or '相关性设计')
        elif design == 'unknown':
            sev, dse = 'needs_review', 'Methods 未提供可判定的设计描述，无法确认因果表述是否有实验支撑'
        else:
            continue
        basis = '%s：%s；原句：%s' % (dse, '、'.join(cms), q[:110])
        sug = ('将 %s 改为 is associated with / may contribute to（中文：与…相关、可能促成），并在同段补充替代解释（混杂、反向因果）；'
               '若要保留因果结论，请在 Methods/Results 增加干预或时序证据。修改后复核 Discussion 与 Methods 的设计口径一致。') % ('/'.join(cms[:3]))
        out.append(finding('R6', 'reasoning', '推理跳跃', sev, dse, s, basis, sug))
    return out


def rule_r7(parsed, has_control):
    out = []
    for c in parsed['claims']:
        s = c['sentence']
        q = c['quote']
        if s['section'] not in ('abstract', 'introduction', 'results', 'discussion', 'conclusion'):
            continue
        comp = sorted(set(m.group(0).lower() for m in core.STRENGTH['comparative'].finditer(q)))
        if not comp:
            continue
        if COMPARATOR.search(q) or has_control:
            continue
        basis = '比较级表述（%s）未给出比较对象，且 Methods/Results 未描述对照或基线；原句：%s' % ('、'.join(comp[:3]), q[:110])
        sug = ('写明比较对象与依据（如 higher than the control group (n=20)，中文：高于对照组），并在 Results 补报两组数值与检验量；'
               '若没有对照，将 %s 改为不含比较的描述性表述。修改后复核 Results 与 %s 的比较口径一致。') % ('/'.join(comp[:2]), s['section'])
        out.append(finding('R7', 'reasoning', '推理跳跃', 'minor',
                           '比较级结论缺少可核对的比较对象或基线', s, basis, sug))
    return out


def rule_r8(parsed):
    out = []
    for s in parsed['sentences']:
        if s.get('guard') or s['section'] not in ('abstract', 'results', 'discussion', 'conclusion'):
            continue
        q = s['quote']
        if not SIGNIFICANT.search(q) or STATS_CUE.search(q):
            continue
        missing = []
        if not re.search(r'\bp\s*[<=>]', q):
            missing.append('p 值')
        if not re.search(r'CI|confidence interval|置信区间', q, re.I):
            missing.append('置信区间')
        if not re.search(r'effect\s+size|Cohen|\bd\s*=|η2|η²|\br\s*=|\bOR\s*=|\bHR\s*=', q, re.I):
            missing.append('效应量')
        basis = '使用显著性表述（%s）但缺少 %s；原句：%s' % (SIGNIFICANT.search(q).group(0), '、'.join(missing), q[:110])
        sug = ('在 Results 补报具体检验量、p 值、效应量与 95%% 置信区间（例如 p = 0.03, d = 0.42, 95%% CI ...），'
               '或把 %s 改为描述性表述并说明样本量；修改后复核 %s 与统计报告一致。') % (SIGNIFICANT.search(q).group(0), s['section'])
        out.append(finding('R8', 'norm', '规范与统计报告', 'minor',
                           '显著性结论缺少可核查的统计量，不涉及重算', s, basis, sug))
    return out


def rule_r9(parsed, has_limitations, strong_claims):
    out = []
    if has_limitations or not strong_claims:
        return out
    anchor = strong_claims[0]
    for c in strong_claims:
        if c['sentence']['section'] in ('abstract', 'conclusion'):
            anchor = c
            break
    s = anchor['sentence']
    basis = '全文没有 Limitations 章节或局限披露句，但存在 %d 条因果/强主张（如：%s）。' % (len(strong_claims), anchor['quote'][:100])
    sug = ('新增 Limitations 段落，逐条写明：研究设计（观察/相关性或样本来源）不能确立因果、未测量的混杂因素、外部效度与样本量限制；并在摘要/讨论强主张句后补一句限制说明。修改后复核 %s 中强主张是否已加限定。') % s['section']
    out.append(finding('R9', 'norm', '规范', 'minor',
                       '强主张存在但未披露研究局限，属建议性完善', s, basis, sug))
    return out


def rule_r10(parsed, sample_values):
    out = []
    res_vals = set()
    for s in parsed['sentences']:
        if s['section'] == 'results':
            for n in core.extract_numbers(s['quote']):
                res_vals.add(n['value'])
                res_vals.add(n['raw'])
    cue = re.compile(r'%|increase|decrease|reduc|higher|lower|improve|significant|correlat|提升|降低|提高|增加|减少|显著', re.I)
    for s in parsed['sentences']:
        if s['section'] != 'abstract' or s.get('guard'):
            continue
        q = s['quote']
        clean = core.CITE_MARK.sub(' ', q)
        if not cue.search(clean) and not core.STRENGTH['comparative'].search(clean):
            continue
        for n in core.extract_numbers(clean):
            raw, val = n['raw'], n['value']
            if raw in res_vals or val in res_vals or val in {str(x) for x in sample_values}:
                continue
            try:
                num = float(val.rstrip('%'))
            except ValueError:
                continue
            if not n['percent'] and '.' not in raw and (num < 10 or 1900 <= num <= 2100):
                continue
            basis = 'Abstract 报告数值 %s，但 Results 正文未出现同一数值（Results 数值：%s）；可能位于表格、经换算或被改写。原句：%s' % (
                raw, ', '.join(sorted(res_vals - {v for v in res_vals if v.endswith('%')})[:10]) or '无', q[:100])
            sug = ('回到 Results 正文与表格核对 %s 的出处与计算方式；若来自表格，在摘要注明来源并核对表内数值；'
                   '若无法对应，修正摘要数值使其与 Results 一致。确认前不把该数值当作已复核结果。') % raw
            out.append(finding('R10', 'consistency', '一致性', 'needs_review',
                               '摘要定量结果在结果正文中找不到对应，需人工核对表格/换算', s, basis, sug))
            break
    return out


def run_rules(parsed, case):
    methods_text = _role_text(parsed, ('methods',))
    results_text = _role_text(parsed, ('results',))
    design, design_cues = core.detect_design(methods_text)
    coverage_terms = core.content_terms(_role_text(parsed, ('methods', 'results')))
    has_control = bool(re.search(r'control\s+group|placebo|baseline|对照组|空白对照', methods_text + ' ' + results_text, re.I))
    has_limitations = any(sec['role'] == 'limitations' for sec in parsed['sections']) or any(g['guard'] == 'limitation' for g in parsed['guards'])
    findings = []
    findings += rule_r1(parsed, design, design_cues)
    findings += rule_r2(parsed, case.get('references') or [])
    findings += rule_r3(parsed, coverage_terms)
    r4, sample_vals = rule_r4(parsed)
    findings += r4
    findings += rule_r5(parsed)
    r1_ids = {f['location']['sentence_index_global'] for f in findings if f['rule'] == 'R1'}
    findings += rule_r6(parsed, design, design_cues, r1_ids)
    findings += rule_r7(parsed, has_control)
    findings += rule_r8(parsed)
    strong = [c for c in parsed['claims'] if c['strength'] in ('certain', 'causal')]
    findings += rule_r9(parsed, has_limitations, strong)
    findings += rule_r10(parsed, sample_vals)
    seen = set()
    uniq = []
    for f in findings:
        key = (f['location']['sentence_index_global'], f['rule'])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    uniq.sort(key=lambda f: (f['location']['sentence_index_global'], f['rule']))
    for i, f in enumerate(uniq, 1):
        f['id'] = 'F%02d' % i
    return uniq, {'design': design, 'design_cues': design_cues, 'has_control': has_control,
                  'has_limitations': has_limitations, 'checked_rules': ['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'R8', 'R9', 'R10']}


SEVERITY_ORDER = ('critical', 'major', 'minor', 'needs_review')
STATUS_VALUES = ('pass', 'issues', 'partial', 'incomplete')


def _public_claim(c):
    return {'id': c['id'], 'location': c['location'], 'quote': c['quote'],
            'strength': c['strength'], 'strength_cue': c['strength_cue']}


def _public_guard(g, i):
    return {'id': 'G%02d' % i, 'guard': g['guard'], 'cue': g['cue'],
            'location': g['location'], 'quote': g['quote']}


def _counts(findings):
    by_sev = {k: 0 for k in SEVERITY_ORDER}
    by_cat = {}
    for f in findings:
        by_sev[f['severity']] = by_sev.get(f['severity'], 0) + 1
        by_cat[f['category']] = by_cat.get(f['category'], 0) + 1
    return by_sev, {k: by_cat[k] for k in sorted(by_cat)}


def _report_text(result):
    lines = ['Review report for case %s (status: %s)' % (result['case_id'], result['status'])]
    s = result['summary']
    lines.append('sections=%d sentences=%d claims=%d guards=%d findings=%d (%s)' % (
        s['sections'], s['sentences'], s['claims'], s['guards'], s['findings_total'],
        ', '.join('%s=%d' % (k, s['by_severity'][k]) for k in SEVERITY_ORDER)))
    for f in result['findings']:
        loc = f['location']
        lines.append('[%s] %s %s/%s at %s#%d: %s | basis: %s | suggestion: %s' % (
            f['id'], f['severity'], f['rule'], f['type'], loc['section'], loc['sentence_index'],
            f['quote'], f['basis'], f['suggestion']))
    if not result['findings']:
        lines.append('No rule-based findings.')
    return '\n'.join(lines)


FIELD_ALIASES = {
    'report': 'report_text', 'review_report': 'report_text', 'report_text': 'report_text',
    'findings': 'findings', 'issues': 'findings', 'problems': 'findings', 'review': 'findings',
    'review_findings': 'findings', 'comments': 'findings',
    'status': 'status', 'summary': 'summary', 'claims': 'claims', 'guards': 'guards',
    'evidence': 'evidence', 'sources': 'evidence', 'citations': 'evidence',
    'uncertainties': 'uncertainties', 'needs_review': 'needs_review', 'unchecked': 'unchecked',
    'case_id': 'case_id', 'verification': 'verification', 'reviewer': 'reviewer',
}


def _incomplete_result(case, reason):
    fields = case.get('contract_fields') or []
    unresolved = []
    cf = {}
    for f in fields:
        low = f.strip().lower()
        if low == 'case_id':
            cf[f] = case.get('case_id')
        elif low == 'status':
            cf[f] = 'incomplete'
        elif low in ('unchecked', 'uncertainties'):
            cf[f] = [{'item': 'manuscript', 'reason': reason}]
        elif low in ('findings', 'issues', 'problems', 'review', 'review_findings', 'comments'):
            cf[f] = []
        else:
            cf[f] = None
            unresolved.append({'item': 'contract_field:' + f, 'reason': 'cannot populate for unreadable input', 'needs': 'manual completion after fixing input'})
    result = {
        'case_id': case.get('case_id') or Path_stem(case.get('path')),
        'status': 'incomplete',
        'summary': {'sections': 0, 'sentences': 0, 'claims': 0, 'guards': 0, 'findings_total': 0,
                    'by_severity': {k: 0 for k in SEVERITY_ORDER}, 'by_category': {}, 'needs_review': 0, 'unchecked': 1},
        'findings': [], 'claims': [], 'guards': [], 'evidence': [], 'needs_review': [],
        'unchecked': [{'item': 'manuscript', 'reason': reason}],
        'uncertainties': unresolved,
        'verification': {'quotes_verified': False, 'findings_count': 0, 'checked_rules': [], 'deterministic': True, 'error': reason},
        'contract_fields': cf,
    }
    for k, v in cf.items():
        if k not in result:
            result[k] = v
    return result


def Path_stem(path):
    p = str(path or '').replace('\\', '/').split('/')[-1]
    return p.rsplit('.', 1)[0] if '.' in p else (p or 'unknown')


def review_case(case):
    """Run full deterministic review on loaded case info; always returns a result dict."""
    if not case.get('ok'):
        return _incomplete_result(case, case.get('error') or 'input could not be loaded')
    parsed = core.analyze_text(case['text'])
    findings, meta = run_rules(parsed, case)
    refs = case.get('references') or []
    unchecked = list(case.get('unchecked') or [])
    uncertainties = list(case.get('uncertainties') or [])
    roles = [sec['role'] for sec in parsed['sections']]
    for need in ('abstract', 'methods', 'results', 'discussion'):
        if need not in roles and need not in ('discussion',):
            unchecked.append({'item': 'section:' + need,
                              'reason': 'no %s section heading found; related checks are limited' % need})
    if not refs:
        unchecked.append({'item': 'references', 'reason': 'no reference texts provided; citation support checks degrade to needs_review'})
    unchecked.append({'item': 'scope:statistics-reanalysis', 'reason': 'raw data re-analysis, similarity checks and reference formatting are out of scope; R8 checks reporting completeness only'})
    evidence = []
    for f in findings:
        evidence.append({'finding_id': f['id'], 'rule': f['rule'], 'source': 'manuscript',
                         'location': f['location'], 'quote': f['quote'], 'basis': f['basis']})
    for r in refs:
        evidence.append({'finding_id': None, 'rule': 'REF', 'source': 'references',
                         'ref_id': r['id'], 'chars': len(r['text'])})
    needs = []
    for f in findings:
        if f['severity'] == 'needs_review':
            needs.append({'finding_id': f['id'], 'rule': f['rule'], 'location': f['location'],
                          'quote': f['quote'], 'reason': f['severity_basis'],
                          'needed_action': f['suggestion']})
    for m in uncertainties:
        needs.append({'finding_id': None, 'rule': 'INPUT', 'item': m.get('item'),
                      'reason': m.get('reason'), 'needed_action': m.get('needs', 'confirm with task.md')})
    by_sev, by_cat = _counts(findings)
    real = [f for f in findings if f['severity'] != 'needs_review']
    material_unchecked = [u for u in unchecked if u.get('item', '').startswith(('section:', 'truncation', 'material:'))]
    if real:
        status = 'issues'
    elif findings or material_unchecked or uncertainties:
        status = 'partial'
    else:
        status = 'pass'
    summary = {'sections': len(parsed['sections']), 'sections_roles': [s['role'] for s in parsed['sections']],
               'sentences': len(parsed['sentences']), 'claims': len(parsed['claims']), 'guards': len(parsed['guards']),
               'findings_total': len(findings), 'by_severity': by_sev, 'by_category': by_cat,
               'needs_review': len(needs), 'unchecked': len(unchecked),
               'design': meta['design'], 'design_cues': meta['design_cues']}
    quotes_ok = all(case['text'].find(f['quote']) == f['location']['char_start'] for f in findings) and \
        all(case['text'][f['location']['char_start']:f['location']['char_end']] == f['quote'] for f in findings)
    result = {
        'case_id': case.get('case_id'),
        'status': status,
        'summary': summary,
        'findings': findings,
        'claims': [_public_claim(c) for c in parsed['claims']],
        'guards': [_public_guard(g, i) for i, g in enumerate(parsed['guards'], 1)],
        'evidence': evidence,
        'needs_review': needs,
        'unchecked': unchecked,
        'uncertainties': uncertainties,
        'verification': {'quotes_verified': quotes_ok, 'findings_count': len(findings),
                         'checked_rules': meta['checked_rules'], 'deterministic': True,
                         'design': meta['design'], 'has_limitations': meta['has_limitations']},
        'contract_fields': {},
    }
    report_text = _report_text(result)
    cf = {}
    for field in case.get('contract_fields') or []:
        low = field.strip().lower()
        target = FIELD_ALIASES.get(low)
        if target == 'report_text':
            value = report_text
        elif target == 'reviewer':
            value = 'review-arguments'
        elif target and target in result:
            value = result[target]
        elif field in result:
            value = result[field]
        else:
            value = None
            uncertainties.append({'item': 'contract_field:' + field,
                                  'reason': 'no deterministic mapping for required field',
                                  'needs': 'fill manually from report without fabricating data'})
            result['needs_review'].append({'finding_id': None, 'rule': 'CONTRACT', 'item': field,
                                           'reason': 'required output field cannot be mapped deterministically',
                                           'needed_action': 'fill manually from report'})
            summary['needs_review'] = len(result['needs_review'])
        cf[field] = value
        if field not in result:
            result[field] = value
    result['contract_fields'] = cf
    return result


def verify_result(case, result):
    """Self-check a result JSON against the input case and deterministic recomputation."""
    report = {'ok': False, 'checks': [], 'errors': [], 'warnings': [], 'stats': {}}

    def check(name, ok, detail=''):
        report['checks'].append({'name': name, 'ok': bool(ok), 'detail': detail})
        if not ok:
            report['errors'].append('%s: %s' % (name, detail))

    if not isinstance(result, dict):
        check('result_is_object', False, 'result must be a JSON object')
        return report
    check('result_is_object', True, '')
    if not case.get('ok'):
        check('incomplete_status', result.get('status') == 'incomplete', 'status=%r' % result.get('status'))
        check('incomplete_error_recorded', bool(result.get('unchecked')), 'unchecked must record the input error')
        report['ok'] = not report['errors']
        report['stats'] = {'checks': len(report['checks']), 'errors': len(report['errors'])}
        return report
    check('input_ok', True, 'loaded')
    check('case_id', result.get('case_id') == case.get('case_id'), 'expected %r got %r' % (case.get('case_id'), result.get('case_id')))
    required = case.get('contract_fields') or []
    cf = result.get('contract_fields') if isinstance(result.get('contract_fields'), dict) else {}
    missing = [f for f in required if f not in cf and f not in result]
    check('contract_fields_present', not missing, 'missing: %s' % ', '.join(missing))
    findings = result.get('findings')
    check('findings_list', isinstance(findings, list), 'findings must be a list')
    findings = findings if isinstance(findings, list) else []
    text = case['text']
    quote_errors = []
    order_errors = []
    for i, f in enumerate(findings, 1):
        fid = 'F%02d' % i
        if f.get('id') != fid:
            order_errors.append('%s != %s' % (f.get('id'), fid))
        if f.get('severity') not in core.VALID_SEVERITIES:
            quote_errors.append('%s bad severity %r' % (fid, f.get('severity')))
        q = f.get('quote') or ''
        loc = f.get('location') or {}
        if not q or text.find(q) < 0:
            quote_errors.append('%s quote not found verbatim in manuscript' % fid)
        elif loc.get('char_start') != text.find(q) or loc.get('char_end') != text.find(q) + len(q):
            quote_errors.append('%s offset mismatch (expected %d)' % (fid, text.find(q)))
        if 'sentence_index' not in loc or not loc.get('section'):
            quote_errors.append('%s location lacks section/sentence_index' % fid)
        sug = f.get('suggestion') or ''
        if len(sug) < 12 or any(g in sug for g in GENERIC_SUGGESTIONS):
            quote_errors.append('%s suggestion is generic or too short' % fid)
        if not f.get('basis') or not f.get('type') or not f.get('category'):
            quote_errors.append('%s lacks type/category/basis' % fid)
    check('finding_ids_sequential', not order_errors, '; '.join(order_errors[:4]))
    check('quotes_locations_suggestions', not quote_errors, '; '.join(quote_errors[:4]))
    summary = result.get('summary') or {}
    counts_ok = summary.get('findings_total') == len(findings)
    by_sev, _ = _counts(findings)
    counts_ok = counts_ok and summary.get('by_severity') == by_sev
    check('summary_counts', counts_ok, 'summary=%s actual_total=%d actual_by_severity=%s' % (
        summary.get('findings_total'), len(findings), by_sev))
    check('status_valid', result.get('status') in STATUS_VALUES, 'status=%r' % result.get('status'))
    expected = review_case(case)
    sig_actual = [(f.get('id'), f.get('rule'), f.get('severity'), f.get('quote')) for f in findings]
    sig_expected = [(f['id'], f['rule'], f['severity'], f['quote']) for f in expected['findings']]
    check('deterministic_recompute', sig_actual == sig_expected,
          'actual %d findings vs recomputed %d findings' % (len(sig_actual), len(sig_expected)))
    check('status_consistent', result.get('status') == expected['status'],
          'actual %r expected %r' % (result.get('status'), expected['status']))
    report['ok'] = not report['errors']
    report['stats'] = {'findings': len(findings), 'checks': len(report['checks']), 'errors': len(report['errors']),
                       'by_severity': by_sev}
    return report


from pathlib import Path


def baseline_findings(parsed):
    """Naive baseline: flag every sentence in conclusion-like sections with 'medium' severity,
    section-only location and generic advice."""
    out = []
    for s in parsed['sentences']:
        if s['section'] in ('abstract', 'introduction', 'discussion', 'conclusion'):
            out.append({'id': 'N%02d' % (len(out) + 1), 'rule': 'NAIVE', 'type': 'general', 'category': '逻辑',
                        'severity': 'medium', 'location': {'section': s['section']},
                        'quote': s['quote'], 'basis': '句子位于结论性章节，可能证据不足',
                        'suggestion': '建议补充论证，加强逻辑', 'review_status': 'unchecked'})
    return out


def _metrics(labels, findings, require_rule):
    used = set()
    tp = 0
    sev_ok = 0
    matched_ids = set()
    for f in findings:
        for i, l in enumerate(labels):
            if i in used:
                continue
            if l['contains'] in (f.get('quote') or '') and (not require_rule or f.get('rule') == l.get('rule')):
                used.add(i)
                tp += 1
                matched_ids.add(f.get('id'))
                if f.get('severity') == l.get('severity'):
                    sev_ok += 1
                break
    total = len(findings)
    loc_exact = sum(1 for f in findings if 'sentence_index' in (f.get('location') or {}))
    actionable = sum(1 for f in findings
                     if len(f.get('suggestion') or '') >= 12
                     and not any(g in (f.get('suggestion') or '') for g in GENERIC_SUGGESTIONS))
    return {
        'findings_total': total,
        'matched_labels': tp,
        'labels_total': len(labels),
        'precision': round(tp / total, 4) if total else 0.0,
        'recall': round(tp / len(labels), 4) if labels else 0.0,
        'location_exact': round(loc_exact / total, 4) if total else 0.0,
        'actionable_suggestion': round(actionable / total, 4) if total else 0.0,
        'severity_accuracy': round(sev_ok / tp, 4) if tp else 0.0,
        'unmatched_finding_ids': [f.get('id') for f in findings if f.get('id') not in matched_ids],
    }


def compare_table(labels, method_findings, naive_findings):
    return {'labels_total': len(labels),
            'method': _metrics(labels, method_findings, True),
            'baseline': _metrics(labels, naive_findings, False)}


def _esc(s, limit=None):
    if limit and len(s) > limit:
        s = s[:limit - 3] + '...'
    return str(s).replace('|', '\\|').replace('\n', ' ')


def report_md(result):
    s = result['summary']
    out = ['# Review report: %s' % result['case_id'], '',
           '- status: `%s`' % result['status'],
           '- sections: %d (%s); sentences: %d; claims: %d; guards: %d' % (
               s['sections'], ', '.join(s.get('sections_roles') or []), s['sentences'], s['claims'], s['guards']),
           '- findings: %d (critical=%d, major=%d, minor=%d, needs_review=%d)' % (
               s['findings_total'], s['by_severity']['critical'], s['by_severity']['major'],
               s['by_severity']['minor'], s['by_severity']['needs_review']),
           '- design: %s; has_limitations: %s' % (s.get('design'), result['verification'].get('has_limitations')), ''
           ]
    if result['findings']:
        out += ['| id | severity | rule | type | section#sentence | quote | basis | suggestion |',
                '| --- | --- | --- | --- | --- | --- | --- | --- |']
        for f in result['findings']:
            loc = f['location']
            out.append('| %s | %s | %s | %s | %s#%d | %s | %s | %s |' % (
                f['id'], f['severity'], f['rule'], _esc(f['type']), loc['section'], loc['sentence_index'],
                _esc(f['quote'], 80), _esc(f['basis'], 140), _esc(f['suggestion'], 200)))
        out.append('')
    else:
        out += ['No rule-based findings.', '']
    out += ['## Needs review (%d)' % len(result['needs_review'])]
    for n in result['needs_review']:
        out.append('- %s %s: %s -> %s' % (n.get('finding_id') or n.get('rule'), n.get('rule'), _esc(n.get('reason') or '', 140), _esc(n.get('needed_action') or '', 160)))
    out += ['', '## Unchecked (%d)' % len(result['unchecked'])]
    for u in result['unchecked']:
        out.append('- %s: %s' % (u.get('item'), _esc(u.get('reason') or '', 160)))
    out += ['', '## Verification', '`%s`' % json.dumps(result['verification'], ensure_ascii=False, sort_keys=True), '']
    return '\n'.join(out)


def _write(path, text):
    Path(path).write_text(text, encoding='utf8', newline='\n')


def demo(outdir, assets_dir):
    """Run fictional synthetic samples, verify, and compare with the naive baseline."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    comparison = None
    for name in ('sample_case', 'sample_edge'):
        path = Path(assets_dir) / (name + '.json')
        case = core.load_case(path)
        res = review_case(case)
        ver = verify_result(case, res)
        _write(out / (name + '.result.json'), json.dumps(res, ensure_ascii=False, indent=2) + '\n')
        _write(out / (name + '.report.md'), report_md(res))
        lines.append('%s: status=%s findings=%d verified=%s checks=%d' % (
            name, res['status'], len(res['findings']), ver['ok'], len(ver['checks'])))
        if name == 'sample_case':
            raw = json.loads(path.read_text('utf8'))
            labels = raw.get('_labels') or []
            parsed = core.analyze_text(case['text'])
            naive = baseline_findings(parsed)
            comparison = compare_table(labels, res['findings'], naive)
            _write(out / 'compare.json', json.dumps(comparison, ensure_ascii=False, indent=2) + '\n')
            _write(out / 'naive.result.json', json.dumps({
                'case_id': case['case_id'], 'status': 'baseline', 'findings': naive,
                'metrics': comparison['baseline']}, ensure_ascii=False, indent=2) + '\n')
            lines.append('comparison: labels=%d' % len(labels))
            for key in ('method', 'baseline'):
                m = comparison[key]
                lines.append('%-8s findings=%d precision=%.3f recall=%.3f location_exact=%.3f actionable=%.3f severity_acc=%.3f' % (
                    key, m['findings_total'], m['precision'], m['recall'], m['location_exact'],
                    m['actionable_suggestion'], m['severity_accuracy']))
    _write(out / 'demo.txt', '\n'.join(lines) + '\n')
    return lines, comparison
