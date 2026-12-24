"""Deterministic rule engine, result builder, verifier and naive baseline for review-arguments.

Python 3.10+ standard library only. Offline, deterministic, stable ordering.
"""
import json
import re

import ra_core as core

GENERIC_SUGGESTIONS = ('建议补充论证', '建议加强逻辑', '补充论证', '加强逻辑', '改进论证', '增强逻辑', '建议完善')
DET_RULES = ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7', 'R8', 'R9', 'R10')
MANUAL_TYPES = ('evidence_gap', 'fact_error', 'citation', 'consistency', 'reasoning', 'norm', 'suggestion')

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
    r'(?<![\d.,])((?:\d{1,3}(?:,\d{3})+|\d+))\s+(?:human\s+|healthy\s+|adult\s+)?(?:adults|participants|patients|subjects|samples|'
    r'individuals|students|mice|rats|volunteers)\b', re.I)
SUBGROUP_AFTER = re.compile(
    r'^\s*(?:per\s+(?:group|arm|site|cent(?:er|re))|each\b|respectively\b|of\s+whom\b|'
    r'(?:in|from|across)\s+(?:each|the|a|two|three|four)\b[\w\s-]{0,20}?\b(?:group|arm|cohort|site)\b|'
    r'(?:in|from|within)\s+(?:the\s+)?(?:treatment|control|intervention|placebo|sham|experimental|comparison|reference)\s+'
    r'(?:group|arm|condition)\b|'
    r'\)\s*(?:or\b|versus\b|vs\.?\s|and\s+(?:the\s+)?(?:control|placebo|comparison|other|remaining)\b)|'
    r'(?:were|was)\s+(?:analy[sz]ed|randomi[sz]ed|randomly\s+assigned|assigned|allocated|enrolled|included|excluded|retained|'
    r'followed|consented|screened|approached|invited|recruited|evaluated|assessed|withdrawn|removed|re-?analy[sz]ed|re-?evaluated)\b|'
    r'(?:included|excluded|retained|enrolled)\s+in\s+the\s+(?:final\s+|main\s+|primary\s+)?analysis\b|'
    r'(?:were\s+|was\s+)?(?:lost\s+to\s+follow-?up|withdrew|dropped\s+out|available\s+for|eligible\s+for)\b|'
    r'(?:\([^)]{0,24}\)\s*)?completed\b|subgroup\b)', re.I)
SUBGROUP_BEFORE = re.compile(
    r'\b(?:each|per|only|among|subgroup\s+of)(?:\s+(?:group|arm|condition))?\s*(?:of\s+)?(?:\(\s*)?$|'
    r'\b(?:treatment|control|intervention|placebo|sham|experimental|comparison|reference|usual[-\s]care|standard[-\s]care|'
    r'low[-\s]dose|high[-\s]dose|first|second|third|one|other|either|both)\s+'
    r'(?:group|arm|condition)?\s*(?:of\s+)?(?:\(\s*)?$|'
    r'\b(?:in|within|across|of|from)\s+(?:the\s+)?(?:[\w-]+\s+){0,3}(?:group|arm|condition)\s*(?:of\s+)?(?:\(\s*)?$|'
    r'\b(?:randomi[sz]ed|assigned|allocated)\s+to\s+[^,.;()]{1,30}\(\s*$', re.I)
COHORT_CTX = re.compile(
    r'\b(?:total|sample|participants?|patients?|subjects?|adults?|students?|individuals?|volunteers?|'
    r'enrolled|recruited|included|surveyed|cohort|trial|population)\b|共|名|例|位|受试者|参与者|患者', re.I)
MIN_COHORT_N = 20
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
    for m in re.finditer(r'([A-Z][A-Za-z\-]+)\s+et\s+al\.,?(?:\s*\(?\s*((?:19|20)\d{2})[a-z]?\)?)?', quote):
        ids.add(m.group(1).lower())
        if m.group(2):
            ids.add((m.group(1) + m.group(2)).lower())
    for m in re.finditer(r'\(([A-Z][A-Za-z\-]+),?\s*((?:19|20)\d{2})[a-z]?\)', quote):
        ids.add(m.group(1).lower())
        ids.add((m.group(1) + m.group(2)).lower())
    for m in re.finditer(r'\b([A-Z][A-Za-z\-]+)\s*\(\s*((?:19|20)\d{2})[a-z]?\s*\)', quote):
        ids.add(m.group(1).lower())
        ids.add((m.group(1) + m.group(2)).lower())
    return ids


def _alnum(s):
    return re.sub(r'[^a-z0-9]', '', str(s).lower())


def _ref_matches(ref, ids, quote):
    rid = str(ref['id']).strip().lower()
    qlow = quote.lower()
    if rid in ids:
        return True
    m = re.fullmatch(r'(?:r|ref|reference)?\s*\[?0*(\d{1,3})\]?', rid)
    if m and m.group(1) in ids:
        return True
    if ref.get('number') is not None and str(ref['number']) in ids:
        return True
    rid_key = _alnum(rid)
    if rid_key:
        for cid in ids:
            cid_key = _alnum(cid)
            if not cid_key:
                continue
            if cid_key == rid_key or (len(rid_key) >= 4 and rid_key in cid_key) \
                    or (len(cid_key) >= 4 and cid_key in rid_key):
                return True
    if not rid.isdigit():
        if rid in qlow:
            return True
        short = rid.split(':')[-1].split('.')[0]
        if len(short) >= 4 and short in qlow:
            return True
    if len(rid_key) >= 4 and rid_key in _alnum(quote):
        return True
    return False


ASSOC_RE = re.compile(
    r'\b(?:associat(?:e|es|ed|ion)|correlat(?:e|es|ed|ion)|relationship|linked\s+to|related\s+to|'
    r'predict(?:s|ed|or|ors|ive)?|risk\s+factor)\b|相关|关联|关系', re.I)
CAUSAL_SKIP = ('due to', 'because of')
MODAL_CAUSE = re.compile(
    r'\b(?:may|might|could|possibly|potentially|likely|probably)\s+(?:\w+\s+){0,2}'
    r'(?:cause[sd]?|lead\s+to|led\s+to|drive[sd]?|result\s+in|resulted\s+in|contribute\s+to|affect|impact|influence)\b'
    r'|\b(?:suggest(?:s|ed)?|appear(?:s|ed)?\s+to|seem(?:s|ed)?\s+to|likely\s+to|propose[sd]?)\b[^.;]{0,90}?'
    r'\b(?:cause[sd]?|lead\s+to|led\s+to|drive[sd]?|result\s+in|resulted\s+in|contribute\s+to)\b'
    r'|(?:可能|或许|也许|提示|推测)[^。；]{0,15}(?:导致|引起|造成|促使|归因于)',
    re.I)
SELF_RE = re.compile(
    r'\b(?:we|our|us|this\s+(?:study|paper|work|article|analysis|trial|cohort))\b|我们|本研究|本文', re.I)


def _causal_hedged(q):
    return bool(MODAL_CAUSE.search(q))


def rule_r1(parsed, design, design_cues):
    out = []
    for c in parsed['claims']:
        s = c['sentence']
        q = c['quote']
        role = s['section']
        st = c['strength']
        if st not in ('certain', 'causal'):
            continue
        if role in ('introduction', 'body') and not SELF_RE.search(q):
            continue
        cert_cues = core.strength_cues(q, 'certain')
        caus_cues = [x for x in core.strength_cues(q, 'causal') if x not in CAUSAL_SKIP]
        if st == 'causal' and not caus_cues:
            continue
        abs_hit = ABS_CUE.search(q)
        if _causal_hedged(q):
            continue
        if design == 'experimental':
            if st != 'certain' or not abs_hit:
                continue
            sev, dse = 'major', '实验设计支持因果推断，但使用绝对化表述 %s' % abs_hit.group(0)
        elif design == 'correlational':
            if role == 'discussion' and not (cert_cues and abs_hit):
                continue
            if not caus_cues and not abs_hit and ASSOC_RE.search(q):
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
                continue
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

BIBLIO_RE = re.compile(
    r'\b(?:19|20)\d{2}\b|\bdoi\b|10\.\d{4}/|[\u201c\u201d]|\bet\s+al\b|\b[A-Z][a-z]{2,}[A-Z]{1,3}\b')


def _biblio_only(ref):
    txt = ref.get('text') or ''
    return len(txt) < 450 and bool(BIBLIO_RE.search(txt))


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
        if not (cterms and len(overlap) < 2 and ratio < 0.25):
            continue
        basis = '引用 %s 的提供文本与转述句共享实词过少（重叠：%s；转述关键词：%s）。' % (
            cite_txt, ', '.join(overlap) or '无', ', '.join(sorted(cterms))[:120])
        sug = ('核对 %s 原文：若文献未报告“%s”，删除该引用或把转述改写为文献实际报告的结论；'
               '若文献确有报告，请在引用文本中补齐对应证据句后再复核。') % (cite_txt, q[:70])
        if all(_biblio_only(r) for r in matched):
            if not overlap:
                out.append(finding('R2', 'citation', '证据不足', 'needs_review',
                                   '仅提供引用题录信息（作者/标题/期刊），无法据标题确证是否支持该转述，需核对文献摘要或原文',
                                   s, basis, sug))
            else:
                out.append(finding('R2', 'citation', '证据不足', 'needs_review',
                                   '转述与所给引用题录仅有少量共同实词（%s），题录无法确证支持关系，需人工核对原文' % ', '.join(overlap),
                                   s, basis, sug))
        elif not overlap:
            out.append(finding('R2', 'citation', '证据不足', 'major',
                               '转述强结论与所给引用文本没有共同实词，引用文本未报告该转述的核心对象', s, basis, sug))
        else:
            out.append(finding('R2', 'citation', '证据不足', 'needs_review',
                               '转述与所给引用文本仅有少量共同实词（%s），词面无法确证支持关系，需人工核对原文' % ', '.join(overlap), s, basis, sug))
    return out

def rule_r3(parsed, coverage_terms, roles):
    out = []
    if 'methods' not in roles and 'results' not in roles:
        return out
    for s in parsed['sentences']:
        if s['section'] not in ('abstract', 'introduction') or s.get('guard'):
            continue
        q = s['quote']
        if not GOAL_CUE.search(q):
            continue
        missing_all = []
        delivered_all = []
        hard_missing = False
        for chunk in re.split(r'\band\b|以及|并且|和|、|;|；', q, flags=re.I):
            terms = core.content_terms(chunk) - GOAL_IGNORE
            if len(terms) < 2:
                continue
            delivered = terms & coverage_terms
            ratio = len(delivered) / len(terms)
            if ratio < 0.75:
                missing_all.extend(sorted(terms - coverage_terms))
                delivered_all.extend(sorted(delivered))
                if ratio < 0.5:
                    hard_missing = True
        if not missing_all:
            continue
        missing_u = sorted(set(missing_all))
        delivered_u = sorted(set(delivered_all))
        basis = '研究目标分句中的关键词 %s 在 Methods/Results 中未出现（已交付：%s）。目标原句：%s' % (
            ', '.join(missing_u), ', '.join(delivered_u) or '无', q[:110])
        sug = ('在 Results 补充与 %s 对应的分析或结果（并同步 Methods 的变量与测量）；'
               '若未实际研究这些内容，则在 Introduction/摘要中把目标收窄为已交付的 %s。'
               '修改后核对摘要、引言与结果章节逐项对应。') % (', '.join(missing_u), ', '.join(delivered_u[:5]) or '现有结果')
        if hard_missing:
            out.append(finding('R3', 'consistency', '论证断裂', 'major',
                               '引言/摘要承诺的研究目标未在方法、结果或讨论中交付', s, basis, sug))
        else:
            out.append(finding('R3', 'consistency', '论证断裂', 'needs_review',
                               '目标关键词在 Methods/Results 中仅部分以字面出现，可能为同义改写，需人工核对是否已交付', s, basis, sug))
    return out


TOPIC_STOP = {'associated', 'association', 'positive', 'negative', 'positively', 'negatively', 'increase',
              'increased', 'increasing', 'decrease', 'decreased', 'decreasing', 'higher', 'lower', 'greater',
              'smaller', 'significantly', 'significant', 'reported', 'report', 'observed', 'showed', 'show',
              'found', 'results', 'result', 'scores', 'score', 'group', 'groups'}


def _role_text(parsed, roles):
    return ' '.join(s['quote'] for s in parsed['sentences'] if s['section'] in roles)


def _is_subgroup_span(q, start, end):
    after = q[end:end + 40]
    before = q[max(0, start - 48):start]
    return bool(SUBGROUP_AFTER.match(after) or SUBGROUP_BEFORE.search(before))


def _cohort_vals_in(q):
    vals = []
    for m in SUBJ_RE.finditer(q):
        if _is_subgroup_span(q, m.start(), m.end()):
            continue
        digits = m.group(1).replace(',', '')
        if digits.isdigit() and int(digits) >= MIN_COHORT_N:
            vals.append(int(digits))
    if COHORT_CTX.search(q):
        for m in core.extract_sample_sizes(q):
            if m['n'] >= MIN_COHORT_N and not _is_subgroup_span(q, m['start'], m['end']):
                vals.append(m['n'])
    return vals


def rule_r4(parsed):
    out = []
    role_vals = {}
    role_sents = {}
    for s in parsed['sentences']:
        role = s['section']
        if role not in ('abstract', 'methods', 'results', 'conclusion'):
            continue
        g = s.get('guard')
        if g in ('hypothesis', 'counterfactual', 'limitation') or (g == 'control' and role == 'methods'):
            continue
        for v in _cohort_vals_in(s['quote']):
            role_vals.setdefault(role, set()).add(v)
            role_sents.setdefault(role, []).append((v, s))
    all_vals = set()
    for v in role_vals.values():
        all_vals |= v
    if len(all_vals) <= 1 or len([r for r in role_vals if role_vals[r]]) < 2:
        return out, all_vals
    summary = '; '.join('%s=%s' % (r, ','.join(str(x) for x in sorted(role_vals[r]))) for r in sorted(role_vals))
    anchor = None
    if 'methods' in role_vals:
        method_vals = role_vals['methods']
        for role in ('abstract', 'conclusion', 'results'):
            for v, s in role_sents.get(role, []):
                if v not in method_vals:
                    anchor = s
                    break
            if anchor is not None:
                break
    else:
        abs_vals = role_vals.get('abstract', set())
        out_vals = role_vals.get('results', set()) | role_vals.get('conclusion', set())
        for role in ('abstract', 'results', 'conclusion'):
            other = out_vals if role == 'abstract' else abs_vals
            if not other:
                continue
            for v, s in role_sents.get(role, []):
                if v not in other:
                    anchor = s
                    break
            if anchor is not None:
                break
    if anchor is None:
        return out, all_vals
    basis = '同一研究样本量（整群口径）在不同章节取值不一致：%s；涉及原句：%s' % (summary, anchor['quote'][:100])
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
            if len(shared) < 2:
                continue
            if len(shared) / max(1, len(ta)) < 0.5 or len(shared) / max(1, len(tb)) < 0.5:
                continue
            if best is None or len(shared) > len(best[2]):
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
        aq = core.assertion_text(q)
        cms = sorted(set(m.group(0).lower() for m in core.STRENGTH['causal'].finditer(aq)))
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


FIG_TAB = re.compile(
    r'\b(?:Fig(?:ure)?s?\.?|Tables?)\s*S?\d|\bSupplementary\s+(?:Fig(?:ure)?s?|Tables?)\b|图\s*\d|表\s*\d', re.I)


def rule_r7(parsed, has_control):
    out = []
    for c in parsed['claims']:
        s = c['sentence']
        q = c['quote']
        if s['section'] not in ('abstract', 'introduction', 'results', 'discussion', 'conclusion'):
            continue
        if FIG_TAB.search(q):
            continue
        comp = sorted(set(m.group(0).lower() for m in core.STRENGTH['comparative'].finditer(core.assertion_text(q))))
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
        if re.search(r'\b(?:Fig(?:ure)?s?\.?|Tables?)\s*S?\d|图\s*\d|表\s*\d', q):
            continue
        if not SIGNIFICANT.search(q) or STATS_CUE.search(q):
            continue
        missing = []
        if not re.search(r'\bp\s*[<=>]', q, re.I):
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
    has_control = bool(re.search(
        r'\b(?:control|vehicle|sham|untreated|naive)[-\s](?:group|groups|mice|rats|animals|treated|condition|arm|samples?|cells?)\b'
        r'|\b(?:placebo|baseline|negative\s+control|positive\s+control|reference\s+group|comparison\s+group)\b'
        r'|对照组|空白对照|基线', methods_text + ' ' + results_text, re.I))
    has_limitations = any(sec['role'] == 'limitations' for sec in parsed['sections']) or any(g['guard'] == 'limitation' for g in parsed['guards'])
    findings = []
    findings += rule_r1(parsed, design, design_cues)
    findings += rule_r2(parsed, case.get('references') or [])
    findings += rule_r3(parsed, coverage_terms, [sec['role'] for sec in parsed['sections']])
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
    if result.get('checklist'):
        lines.append('checklist: ' + '; '.join('%s=%s(%d)' % (c['facet'], c['status'], c.get('count', 0)) for c in result['checklist']))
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
    'checklist': 'checklist', 'coverage': 'checklist', 'facets': 'checklist',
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


CANON_FACETS = [
    ('claims', '论点与主张抽取', ('R1', 'R3', 'R6', 'R7')),
    ('evidence_support', '证据支撑核查：结论是否超出数据', ('R1', 'R2', 'R10')),
    ('citation_support', '引用支持核查：转述句与所引文献文本', ('R2',)),
    ('reasoning_chain', '推理链完整性：跳跃、替代解释、相关与因果', ('R6', 'R7')),
    ('cross_section', '章节衔接与前后一致性', ('R3', 'R4', 'R5', 'R10')),
    ('method_design', '研究方法设计与主张强度匹配', ('R1', 'R6')),
    ('stats_reporting', '统计报告完整性（只查报告，不重算）', ('R8',)),
    ('academic_norms', '学术规范与局限披露', ('R9',)),
    ('fact_check', '事实核验：文内数值与方向一致性', ('R4', 'R5', 'R10')),
    ('severity_revision', '严重度判据与可执行修改建议', ()),
    ('agent_review', 'Agent 逐句复核补充的稿件特定发现', ()),
]
CHECKLIST_STATUSES = ('checked', 'issues', 'needs_review', 'limited', 'not_checked')
MANUAL_BASIS = {
    'critical': '影响主结论成立或与数据方向冲突，需在修订前解决',
    'major': '影响核心主张的证据支撑或跨章节对应，可定位并修订',
    'minor': '报告规范或建议性补全，不改变主结论',
    'needs_review': '文本证据不足以判定，需人工核对原始材料或外部来源',
}


def _derive_status(findings, unchecked, uncertainties):
    real = [f for f in findings if isinstance(f, dict) and f.get('severity') != 'needs_review']
    if real:
        return 'issues'
    material_unchecked = [u for u in (unchecked or [])
                          if isinstance(u, dict) and str(u.get('item', '')).startswith(('section:', 'truncation', 'material:'))]
    if findings or material_unchecked or uncertainties:
        return 'partial'
    return 'pass'


def build_checklist(findings, roles, has_refs, unchecked, agent_reviewed=False):
    def fstat(fs):
        if any(f.get('severity') != 'needs_review' for f in fs):
            return 'issues'
        if fs:
            return 'needs_review'
        return None

    rows = []
    for facet, label, rules in CANON_FACETS:
        note = ''
        if facet == 'severity_revision':
            fs = []
            st = 'checked'
            count = len(findings)
            note = '每条 finding 均带 severity_basis 与落到具体句子的 suggestion，禁止泛化短语'
        elif facet == 'agent_review':
            fs = [f for f in findings if f.get('rule') not in DET_RULES and not f.get('facet')]
            count = len(fs)
            if agent_reviewed:
                st = fstat(fs) or 'checked'
                note = 'Agent 复核已运行：脚本无法判定的稿件特定发现经 add 命令合并，引文逐字校验'
            else:
                st = 'not_checked'
                note = '尚未运行 add 复核；当前仅为确定性规则基线，agent_review 需由 Agent 读全文后补充并经 add 合并'
        else:
            fs = [f for f in findings if f.get('rule') in rules or f.get('facet') == facet]
            st = fstat(fs)
            count = len(fs)
            if st is None:
                if facet == 'citation_support' and not has_refs:
                    st, note = 'limited', '未提供引用原文或摘要，引用支持只能标记待复核'
                elif facet in ('cross_section', 'evidence_support') and 'results' not in roles:
                    st, note = 'limited', '缺少 Results 章节，跨章节核对受限'
                elif facet == 'method_design' and 'methods' not in roles:
                    st, note = 'limited', '缺少 Methods 章节，设计判定受限'
                else:
                    st = 'checked'
                    if facet == 'fact_check':
                        note = '仅核对文内数值与方向一致性；外部事实、原始数据与文献真伪无法离线核验'
            elif facet == 'fact_check':
                note = '文内数值或方向存在不一致；外部事实与原始数据仍需人工核对'
        rows.append({'facet': facet, 'label': label, 'status': st, 'count': count,
                     'findings': [f['id'] for f in fs], 'note': note})
    extras = {}
    canon_ids = {row[0] for row in CANON_FACETS}
    for f in findings:
        if f.get('rule') not in DET_RULES and f.get('facet') and str(f['facet']) not in canon_ids:
            extras.setdefault(str(f['facet']), []).append(f)
    for facet in sorted(extras):
        fs = extras[facet]
        rows.append({'facet': facet, 'label': 'task facet: ' + facet, 'status': fstat(fs) or 'checked',
                     'count': len(fs), 'findings': [f['id'] for f in fs], 'note': 'Agent 按 task.md 检查面补充'})
    return rows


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
               'needs_review': len(needs), 'unchecked': len(unchecked), 'manual_findings': 0,
               'design': meta['design'], 'design_cues': meta['design_cues']}
    quotes_ok = all(case['text'].find(f['quote']) >= 0 and
                    case['text'][f['location']['char_start']:f['location']['char_end']] == f['quote'] for f in findings)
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
                         'deterministic_findings': len(findings), 'agent_findings': 0,
                         'checked_rules': meta['checked_rules'], 'deterministic': True,
                         'design': meta['design'], 'has_limitations': meta['has_limitations'],
                         'agent_reviewed': False},
        'contract_fields': {},
    }
    result['checklist'] = build_checklist(findings, roles, bool(refs), unchecked)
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


_CHAR_MAP = {'\u2018': "'", '\u2019': "'", '\u201a': "'", '\u201b': "'", '\u201c': '"', '\u201d': '"',
             '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-', '\u2015': '-',
             '\u2212': '-', '\ufb01': 'fi', '\ufb02': 'fl', '\ufeff': '', '\u200b': '', '\u2009': ' ',
             '\u202f': ' ', '\u00a0': ' ', '\u00ad': ''}


def _norm_stream(text, with_index=False):
    out = []
    idx = []
    prev_space = False
    for i, ch in enumerate(text):
        mapped = _CHAR_MAP.get(ch, ch)
        for mc in mapped:
            if mc.isspace():
                if not prev_space:
                    out.append(' ')
                    idx.append(i)
                prev_space = True
            else:
                out.append(mc)
                idx.append(i)
                prev_space = False
    if with_index:
        return ''.join(out), idx
    return ''.join(out)


def _norm_quote(quote):
    return _norm_stream(quote or '').strip()


def _pick_section_offset(parsed, offsets, hint_section):
    if len(offsets) > 1 and hint_section:
        for pos in offsets:
            for sec in parsed['sections']:
                if sec['role'] == hint_section and sec['start'] <= pos < sec['end']:
                    return pos
    return offsets[0]


def _locate_quote(text, quote, hint_section, parsed):
    """Locate quote in text; exact match first, then whitespace/unicode-normalized match.

    Returns (start, end, original_slice) or None; the returned slice always
    satisfies text[start:end] == original_slice.
    """
    offsets = []
    start = 0
    while True:
        pos = text.find(quote, start)
        if pos < 0:
            break
        offsets.append(pos)
        start = pos + 1
    if offsets:
        pos = _pick_section_offset(parsed, offsets, hint_section)
        return pos, pos + len(quote), quote
    nq = _norm_quote(quote)
    if len(nq) < 3:
        return None
    norm_text, idx = _norm_stream(text, True)
    offsets = []
    start = 0
    while True:
        pos = norm_text.find(nq, start)
        if pos < 0:
            break
        offsets.append(pos)
        start = pos + 1
    if not offsets:
        return None
    npos = _pick_section_offset(parsed, offsets, hint_section)
    s0 = idx[npos]
    e0 = idx[npos + len(nq) - 1] + 1
    return s0, e0, text[s0:e0]


def _loc_for_offset(parsed, start, end):
    section = 'body'
    for sec in parsed['sections']:
        if sec['start'] <= start < sec['end']:
            section = sec['role']
            break
    for s in parsed['sentences']:
        if s['char_start'] <= start < s['char_end']:
            return {'section': s['section'], 'sentence_index': s['section_index'],
                    'sentence_index_global': s['index'], 'paragraph': s['paragraph'],
                    'char_start': start, 'char_end': end}
    return {'section': section, 'sentence_index': 0, 'sentence_index_global': 0,
            'paragraph': 1, 'char_start': start, 'char_end': end}


def normalize_manual_item(item, idx, text, parsed, label='added'):
    """Validate one agent-authored finding; quotes must appear verbatim in the manuscript."""
    if not isinstance(item, dict):
        return None, ['%s[%d]: entry must be an object' % (label, idx)]
    quote = item.get('quote')
    if not isinstance(quote, str) or len(quote.strip()) < 3:
        return None, ['%s[%d]: missing verbatim quote' % (label, idx)]
    quote = quote.strip()
    loc = _locate_quote(text, quote, item.get('section'), parsed)
    if loc is None:
        inner = quote
        for a, b in (('"', '"'), ("'", "'"), ('\u201c', '\u201d'), ('\u2018', '\u2019'),
                     ('\u300c', '\u300d'), ('\u300e', '\u300f'), ('\u00ab', '\u00bb')):
            if len(inner) > len(a) + len(b) and inner.startswith(a) and inner.endswith(b):
                inner = inner[len(a):len(inner) - len(b)].strip()
                break
        if inner != quote:
            loc = _locate_quote(text, inner, item.get('section'), parsed)
    if loc is None:
        return None, ['%s[%d]: quote does not appear verbatim in manuscript (whitespace/unicode-normalized match also failed): %s' % (label, idx, quote[:60])]
    pos, end, quote = loc
    errs = []
    sev = item.get('severity')
    if sev not in core.VALID_SEVERITIES:
        errs.append('%s[%d]: bad severity %r (use %s)' % (label, idx, sev, '/'.join(core.VALID_SEVERITIES)))
    typ = item.get('type') or 'evidence_gap'
    if typ not in MANUAL_TYPES:
        errs.append('%s[%d]: bad type %r (use %s)' % (label, idx, typ, '/'.join(MANUAL_TYPES)))
    cat = str(item.get('category') or '论证审查').strip()
    basis = str(item.get('basis') or '').strip()
    suggestion = str(item.get('suggestion') or '').strip()
    if len(basis) < 8:
        errs.append('%s[%d]: basis is required and must state the evidence reasoning' % (label, idx))
    if len(suggestion) < 12 or any(g in suggestion for g in GENERIC_SUGGESTIONS):
        errs.append('%s[%d]: suggestion is too short or generic (name the sentence change or missing evidence)' % (label, idx))
    rule = str(item.get('rule') or 'A').strip().upper()
    if rule in DET_RULES:
        errs.append('%s[%d]: rule %s is reserved for deterministic rules; omit rule or use a code such as A1' % (label, idx, rule))
    elif not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,5}', rule):
        errs.append('%s[%d]: bad rule code %r' % (label, idx, rule))
    if errs:
        return None, errs
    f = {'id': None, 'rule': rule, 'type': typ, 'category': cat, 'severity': sev,
         'severity_basis': str(item.get('severity_basis') or MANUAL_BASIS[sev]).strip(),
         'location': _loc_for_offset(parsed, pos, end), 'quote': quote,
         'basis': basis, 'suggestion': suggestion,
         'review_status': str(item.get('review_status') or ('needs_review' if sev == 'needs_review' else 'agent_confirmed'))}
    if item.get('facet'):
        f['facet'] = str(item['facet']).strip()
    return f, []


def finalize_result(case, result, findings, parsed, extra_fields=None):
    """Recompute ids, summary, evidence, needs_review, status, checklist and contract fields."""
    for i, f in enumerate(findings, 1):
        f['id'] = 'F%02d' % i
    result['findings'] = findings
    by_sev, by_cat = _counts(findings)
    s = result['summary']
    s['sections'] = len(parsed['sections'])
    s['sections_roles'] = [x['role'] for x in parsed['sections']]
    s['sentences'] = len(parsed['sentences'])
    s['claims'] = len(parsed['claims'])
    s['guards'] = len(parsed['guards'])
    s['findings_total'] = len(findings)
    s['by_severity'] = by_sev
    s['by_category'] = by_cat
    s['manual_findings'] = sum(1 for f in findings if f.get('rule') not in DET_RULES)
    refs = case.get('references') or []
    evidence = []
    for f in findings:
        evidence.append({'finding_id': f['id'], 'rule': f['rule'],
                         'source': 'manuscript' if f.get('rule') in DET_RULES else 'agent_review',
                         'location': f['location'], 'quote': f['quote'], 'basis': f['basis']})
    for r in refs:
        evidence.append({'finding_id': None, 'rule': 'REF', 'source': 'references',
                         'ref_id': r['id'], 'chars': len(r['text'])})
    result['evidence'] = evidence
    keep_needs = [n for n in result.get('needs_review') or [] if isinstance(n, dict) and n.get('finding_id') is None]
    needs = []
    for f in findings:
        if f['severity'] == 'needs_review':
            needs.append({'finding_id': f['id'], 'rule': f['rule'], 'location': f['location'], 'quote': f['quote'],
                          'reason': f['severity_basis'], 'needed_action': f['suggestion']})
    needs.extend(keep_needs)
    result['needs_review'] = needs
    s['needs_review'] = len(needs)
    text = case['text']
    quotes_ok = all(text.find(f['quote']) >= 0 and
                    text[f['location']['char_start']:f['location']['char_end']] == f['quote'] for f in findings)
    result['status'] = _derive_status(findings, result.get('unchecked') or [], result.get('uncertainties') or [])
    roles = [x['role'] for x in parsed['sections']]
    result['checklist'] = build_checklist(findings, roles, bool(refs), result.get('unchecked') or [],
                                         bool((result.get('verification') or {}).get('agent_reviewed')))
    ver = result.get('verification') or {}
    det_n = sum(1 for f in findings if f.get('rule') in DET_RULES)
    ver['quotes_verified'] = quotes_ok
    ver['findings_count'] = len(findings)
    ver['deterministic_findings'] = det_n
    ver['agent_findings'] = len(findings) - det_n
    if len(findings) > det_n:
        rules_checked = list(ver.get('checked_rules') or [])
        if 'agent_review' not in rules_checked:
            rules_checked.append('agent_review')
        ver['checked_rules'] = rules_checked
    result['verification'] = ver
    report_text = _report_text(result)
    cf = result.get('contract_fields') if isinstance(result.get('contract_fields'), dict) else {}
    cf_new = {}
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
            value = cf.get(field)
        cf_new[field] = value
        if field not in result:
            result[field] = value
    if isinstance(extra_fields, dict):
        for k, v in extra_fields.items():
            key = str(k).strip()
            if not key or key in result or key in cf_new:
                continue
            if v is None:
                item_name = 'contract_field:' + key
                if not any(isinstance(u, dict) and u.get('item') == item_name
                           for u in result.get('uncertainties') or []):
                    result.setdefault('uncertainties', []).append({
                        'item': item_name,
                        'reason': 'agent marked this field as not determinable from input',
                        'needs': 'fill manually without fabricating data'})
                if not any(isinstance(n, dict) and n.get('rule') == 'CONTRACT' and n.get('item') == key
                           for n in result.get('needs_review') or []):
                    result.setdefault('needs_review', []).append({
                        'finding_id': None, 'rule': 'CONTRACT', 'item': key,
                        'reason': 'agent marked this field as not determinable from input',
                        'needed_action': 'fill manually without fabricating data'})
                s['needs_review'] = len(result['needs_review'])
                result['status'] = _derive_status(findings, result.get('unchecked') or [], result.get('uncertainties') or [])
            result[key] = v
            cf_new[key] = v
    result['contract_fields'] = cf_new
    return result


def add_findings(case, existing, added, extra_uncertainties=None, extra_fields=None):
    """Merge agent-authored findings (verbatim quotes) with the deterministic baseline.

    existing may be None (baseline is recomputed from the case). Quotes are
    matched verbatim first, then by whitespace/unicode-normalized text; the
    stored quote is always the exact manuscript slice.
    """
    if not case.get('ok'):
        return None, ['input case is not readable: %s' % (case.get('error') or 'unknown')]
    parsed = core.analyze_text(case['text'])
    base = review_case(case)
    base['verification']['agent_reviewed'] = True
    carried = {}
    if isinstance(existing, dict):
        # Keep uncertainties, needs_review notes and extra contract fields from earlier add calls.
        for u in existing.get('uncertainties') or []:
            if not isinstance(u, dict) or not str(u.get('item') or '').strip():
                continue
            key_u = (u.get('item'), u.get('reason'))
            if any((x.get('item'), x.get('reason')) == key_u for x in base['uncertainties']):
                continue
            entry = {'item': str(u.get('item')).strip(), 'reason': str(u.get('reason') or '').strip()}
            if u.get('needs'):
                entry['needs'] = str(u['needs']).strip()
            base['uncertainties'].append(entry)
        for n in existing.get('needs_review') or []:
            if not isinstance(n, dict) or n.get('finding_id') is not None:
                continue
            key_n = (n.get('rule'), n.get('item'), n.get('reason'))
            if any((x.get('rule'), x.get('item'), x.get('reason')) == key_n for x in base['needs_review']):
                continue
            base['needs_review'].append(dict(n))
        if isinstance(existing.get('contract_fields'), dict):
            declared = set(str(x).strip().lower() for x in (case.get('contract_fields') or []))
            base_cf = base.get('contract_fields') if isinstance(base.get('contract_fields'), dict) else {}
            for k, v in existing['contract_fields'].items():
                ks = str(k)
                if ks in base_cf or ks in base or ks.lower() in declared or ks.lower() in FIELD_ALIASES:
                    continue
                carried[ks] = v
    text = case['text']
    manual = []
    errors = []
    seen = set()
    existing_items = []
    if isinstance(existing, dict):
        existing_items = [f for f in (existing.get('findings') or [])
                          if isinstance(f, dict) and f.get('rule') not in DET_RULES]
    for label, items in (('existing', existing_items), ('added', added or [])):
        for i, item in enumerate(items, 1):
            f, errs = normalize_manual_item(item, i, text, parsed, label)
            if errs:
                errors.extend(errs)
                continue
            key = (f['rule'], f['quote'])
            if key in seen or any((d['rule'], d['quote']) == key for d in base['findings']):
                continue
            seen.add(key)
            manual.append(f)
    for i, item in enumerate(extra_uncertainties or [], 1):
        if not isinstance(item, dict) or not str(item.get('item') or '').strip() or not str(item.get('reason') or '').strip():
            errors.append('uncertainties[%d]: item and reason are required' % i)
            continue
        entry = {'item': str(item['item']).strip(), 'reason': str(item['reason']).strip()}
        if item.get('needs'):
            entry['needs'] = str(item['needs']).strip()
        key_u = (entry['item'], entry['reason'])
        if any((u.get('item'), u.get('reason')) == key_u for u in base['uncertainties']):
            continue
        base['uncertainties'].append(entry)
        base['needs_review'].append({'finding_id': None, 'rule': 'INPUT', 'item': entry['item'],
                                     'reason': entry['reason'], 'needed_action': entry.get('needs', 'confirm with task.md')})
    if extra_fields is not None and not isinstance(extra_fields, dict):
        errors.append('extra_fields must be an object mapping contract field names to values')
    if errors:
        return None, errors
    merged_extra = dict(carried)
    if isinstance(extra_fields, dict):
        merged_extra.update(extra_fields)
    manual.sort(key=lambda f: (f['location']['char_start'], f['rule'], f['quote']))
    return finalize_result(case, base, base['findings'] + manual, parsed, merged_extra or None), []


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
        if not isinstance(f, dict):
            quote_errors.append('finding %d is not an object' % i)
            continue
        fid = 'F%02d' % i
        if f.get('id') != fid:
            order_errors.append('%s != %s' % (f.get('id'), fid))
        rule = str(f.get('rule') or '')
        if rule not in DET_RULES and not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,5}', rule):
            quote_errors.append('%s bad rule code %r' % (fid, rule))
        if f.get('severity') not in core.VALID_SEVERITIES:
            quote_errors.append('%s bad severity %r' % (fid, f.get('severity')))
        q = f.get('quote') or ''
        loc = f.get('location') or {}
        pos = text.find(q) if q else -1
        if not q or pos < 0:
            quote_errors.append('%s quote not found verbatim in manuscript' % fid)
        else:
            cs, ce = loc.get('char_start'), loc.get('char_end')
            if not isinstance(cs, int) or not isinstance(ce, int) or text[cs:ce] != q:
                quote_errors.append('%s offset mismatch (quote occurs at %d)' % (fid, pos))
        if 'sentence_index' not in loc or not loc.get('section'):
            quote_errors.append('%s location lacks section/sentence_index' % fid)
        sug = f.get('suggestion') or ''
        if len(sug) < 12 or any(g in sug for g in GENERIC_SUGGESTIONS):
            quote_errors.append('%s suggestion is generic or too short' % fid)
        if not f.get('basis') or not f.get('type') or not f.get('category'):
            quote_errors.append('%s lacks type/category/basis' % fid)
        if rule not in DET_RULES and not f.get('severity_basis'):
            quote_errors.append('%s lacks severity_basis' % fid)
    check('finding_ids_sequential', not order_errors, '; '.join(order_errors[:4]))
    check('quotes_locations_suggestions', not quote_errors, '; '.join(quote_errors[:4]))
    summary = result.get('summary') or {}
    counts_ok = summary.get('findings_total') == len(findings)
    by_sev, _ = _counts(findings)
    counts_ok = counts_ok and summary.get('by_severity') == by_sev
    check('summary_counts', counts_ok, 'summary=%s actual_total=%d actual_by_severity=%s' % (
        summary.get('findings_total'), len(findings), by_sev))
    check('status_valid', result.get('status') in STATUS_VALUES, 'status=%r' % result.get('status'))
    checklist = result.get('checklist')
    checklist_ok = isinstance(checklist, list) and all(isinstance(r, dict) for r in checklist)
    facets = {r.get('facet') for r in checklist} if checklist_ok else set()
    required_facets = {row[0] for row in CANON_FACETS}
    missing_facets = sorted(required_facets - facets)
    check('checklist_facets', checklist_ok and not missing_facets, 'missing facets: %s' % ', '.join(missing_facets))
    bad_status = sorted(str(r.get('facet')) for r in (checklist or [])
                        if isinstance(r, dict) and r.get('status') not in CHECKLIST_STATUSES)
    check('checklist_status_valid', checklist_ok and not bad_status, 'bad status: %s' % ', '.join(bad_status))
    known_ids = {str(f.get('id')) for f in findings if isinstance(f, dict)}
    dangling = sorted({str(i) for r in (checklist or []) if isinstance(r, dict)
                       for i in (r.get('findings') or []) if str(i) not in known_ids})
    check('checklist_finding_refs', not dangling, 'unknown finding ids: %s' % ', '.join(dangling[:6]))
    expected = review_case(case)
    det = [f for f in findings if isinstance(f, dict) and f.get('rule') in DET_RULES]
    det_actual = sorted((str(f.get('rule')), f.get('severity'), f.get('quote')) for f in det)
    det_expected = sorted((f['rule'], f['severity'], f['quote']) for f in expected['findings'])
    check('deterministic_recompute', det_actual == det_expected,
          'deterministic %d vs recomputed %d findings' % (len(det_actual), len(det_expected)))
    derived = _derive_status(findings, result.get('unchecked') or [], result.get('uncertainties') or [])
    check('status_consistent', result.get('status') == derived, 'actual %r expected %r' % (result.get('status'), derived))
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
    out += ['## Checklist (%d facets)' % len(result.get('checklist') or []), '']
    for c in result.get('checklist') or []:
        out.append('- %s (%s): %s; findings=%d%s' % (
            c.get('facet'), c.get('label'), c.get('status'), c.get('count', 0),
            ('; ' + c['note']) if c.get('note') else ''))
    out.append('')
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
