'''Quality appraisal, data extraction, conflicts, synthesis, search and gaps.'''
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slr_query import evaluate_query
from slr_util import (clean_text, first_author, has_cjk, make_locator, norm_title, norm_type, sentences, sha16)

DEFAULT_RUBRIC = {
    'name': 'SLR-Lite 5-dimension appraisal (0-2 each, total 0-10)',
    'scale': {'0': 'no signal in available text', '1': 'partial / generic signal', '2': 'clearly reported'},
    'dimensions': [
        {'id': 'question_clarity', 'label_zh': '研究问题与目的', 'label_en': 'Question clarity',
         'strong': [r'\baim\b', r'\bobjective\b', r'\bwe (investigate|investigated|examine|examined|test|tested|explore|explored)\b', r'this (study|trial|review) (examined|investigated|aimed|tested)', r'研究目的', r'旨在', r'本文(考察|研究|分析)', r'目的[:：]'],
         'weak': [r'\bpurpose\b', r'research question', r'研究问题', r'\bfocus\b']},
        {'id': 'design_reporting', 'label_zh': '研究设计与方法报告', 'label_en': 'Design reporting',
         'strong': [r'\brandomi[sz]ed\b', r'\bcontrolled trial\b', r'\bcohort\b', r'\blongitudinal\b', r'\bcrossover\b', r'\bsystematic review\b', r'\bmeta-analys', r'随机对照', r'队列', r'系统综述'],
         'weak': [r'\bmethod', r'\bdesign\b', r'\bsurvey\b', r'cross[- ]sectional', r'questionnaire', r'\binterview', r'方法', r'设计', r'问卷', r'横断面', r'访谈']},
        {'id': 'sample_context', 'label_zh': '样本与情境', 'label_en': 'Sample and context',
         'strong': [r'\bn\s*=\s*\d+', r'\b\d{2,7}\s+(?:healthy\s+)?(participants|subjects|patients|adults|respondents|volunteers|children|students)\b', r'样本量', r'受试者', r'\d+\s*名(参与者|受试者|患者|学生)'],
         'weak': [r'\bsample\b', r'\bparticipants\b', r'\bdataset\b', r'样本', r'数据', r'对象']},
        {'id': 'analysis_reporting', 'label_zh': '分析与结果报告', 'label_en': 'Analysis reporting',
         'strong': [r'\bp\s*[<=>]\s*0?\.\d+', r'\b\d+(?:\.\d+)?\s*%', r'confidence interval', r'\bodds ratio\b', r'\bhazard ratio\b', r'\beffect size\b', r'显著', r'置信区间', r'效应量', r'结果显示'],
         'weak': [r'\bresult', r'\banalysis\b', r'\bfound\b', r'结果', r'分析', r'发现']},
        {'id': 'limitations_bias', 'label_zh': '局限与偏倚披露', 'label_en': 'Limitations and bias',
         'strong': [r'\blimitation', r'conflict of interest', r'competing interest', r'\bfunding\b', r'局限', r'偏倚', r'利益冲突', r'资助', r'不足'],
         'weak': [r'\bbias\b', r'\bcaution\b', r'限制', r'偏差']},
    ],
    'grade_bands': {'high': [8, 10], 'moderate': [5, 7], 'low': [0, 4]},
}

GRADE_MEANING = {
    'high': 'Score 8-10/10. Counted at full weight (1.0) in synthesis confidence; can support a claim on its own.',
    'moderate': 'Score 5-7/10 or provisional capped grade. Counted at weight 0.75; claims supported only by moderate studies are marked moderate and carry caveats.',
    'low': 'Score 0-4/10. Counted at weight 0.5; claims supported only by low-quality studies are downgraded to low confidence and flagged.',
    'not_assessable': 'No usable appraisal evidence. Counted at weight 0.0; listed in uncertainty and never used as sole support for a conclusion.',
}


def load_rubric():
    p = Path(__file__).resolve().parent.parent / 'assets' / 'rubric.json'
    try:
        data = json.loads(p.read_text(encoding='utf-8-sig'))
        if isinstance(data, dict) and data.get('dimensions'):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return DEFAULT_RUBRIC


def _choose_basis(rec):
    ft = (rec.get('fulltext') or '').strip()
    ab = (rec.get('abstract') or '').strip()
    ti = (rec.get('title') or '').strip()
    if len(ft) >= 60:
        return 'fulltext', rec.get('fulltext'), 'fulltext'
    if len(ab) >= 40:
        return 'abstract', rec.get('abstract'), 'abstract'
    if ti:
        return 'title', ti, 'title'
    return 'metadata_only', '', ''


def _sentence_at(text, pos):
    sents = sentences(text)
    for i, s in enumerate(sents):
        if s['start'] <= pos < s['end']:
            return i, s
    if sents:
        return len(sents) - 1, sents[-1]
    return 0, {'text': text[:200], 'start': 0, 'end': min(len(text), 200)}


def _evidence_from_match(text, field, pos):
    i, s = _sentence_at(text, pos)
    start, end = s['start'], s['end']
    quote = s['text']
    if len(quote) > 400:
        quote = quote[:400]
        end = start + len(quote)
    return {'locator': make_locator(field, i, start, end, text), 'quote': quote}


def _negated_before(text, pos):
    prefix = text[max(0, pos - 28):pos].lower()
    if re.search(r'\b(no|not|none|without|never)\b[^.;]{0,16}$', prefix):
        return True
    zh = text[max(0, pos - 12):pos]
    return re.search(r'(无|未|没有|不)[^。；]{0,6}$', zh) is not None


def _find_signal(text, patterns):
    for pat in patterns:
        try:
            for m in re.finditer(pat, text, re.I):
                if not _negated_before(text, m.start()):
                    return m
        except re.error:
            continue
    return None


def _normalize_provided_quality(raw):
    s = clean_text(raw, False).lower()
    if not s:
        return None
    total10 = None
    m = re.search(r'(?:^|\s)(\d+(?:\.\d+)?)\s*(?:/|out of)\s*(10|5|100)\b', s)
    if m:
        v = float(m.group(1))
        den = float(m.group(2))
        total10 = int(round(v / den * 10))
    else:
        m2 = re.fullmatch(r'(?:score\s*)?(\d+(?:\.\d+)?)\s*(?:/10)?', s)
        if m2 and float(m2.group(1)) <= 10:
            total10 = int(round(float(m2.group(1))))
    if total10 is not None:
        grade = 'high' if total10 >= 8 else ('moderate' if total10 >= 5 else 'low')
        return {'raw': clean_text(raw, False), 'total': total10, 'grade': grade}
    for g, words in (('high', ('high', 'strong', 'good', '高', '较好', '较强')), ('moderate', ('moderate', 'medium', 'fair', '中')), ('low', ('low', 'poor', 'weak', '低', '较差'))):
        if any(w in s for w in words):
            return {'raw': clean_text(raw, False), 'total': None, 'grade': g}
    return {'raw': clean_text(raw, False), 'total': None, 'grade': None}


def _weight(grade):
    return {'high': 1.0, 'moderate': 0.75, 'low': 0.5, 'not_assessable': 0.0}.get(grade, 0.0)


def _grade_rationale(dims, total, grade, basis, provisional=False):
    parts = []
    for d in dims or []:
        sc = d.get('score')
        parts.append(str(d.get('id')) + '=' + ('NA' if sc is None else str(sc)))
    txt = 'SLR-Lite total ' + ('NA' if total is None else str(total)) + '/10 on ' + str(basis) + ' (' + ', '.join(parts) + ') -> ' + str(grade)
    if provisional and total is not None and total >= 8 and grade == 'moderate':
        txt += ' (provisional cap: abstract-only evidence downgrades high to moderate)'
    txt += '; weight ' + str(_weight(grade)) + ' used in synthesis confidence and conflict adjudication.'
    return txt


def appraise_record(rec, rubric=None, override=None):
    rubric = rubric or DEFAULT_RUBRIC
    provided_q = _normalize_provided_quality(rec.get('quality'))
    if isinstance(override, dict) and isinstance(override.get('dimensions'), dict):
        dims = []
        total = 0
        for spec in rubric.get('dimensions', []):
            dim_id = spec['id']
            od = override['dimensions'].get(dim_id) or {}
            score = od.get('score')
            if isinstance(score, bool) or not isinstance(score, int) or score < 0 or score > 2:
                score = None
            ev = []
            if score is None:
                dims.append({'id': dim_id, 'label_zh': spec.get('label_zh'), 'label_en': spec.get('label_en'), 'max': 2, 'score': None, 'judgment': 'not_assessable', 'evidence': ev, 'matched': []})
                continue
            if clean_text(od.get('quote')):
                ev.append({'locator': clean_text(od.get('locator')) or 'override:quote', 'quote': clean_text(od.get('quote'))})
            elif clean_text(od.get('evidence')):
                ev.append({'locator': clean_text(od.get('locator')) or 'override:note', 'quote': None, 'text': clean_text(od.get('evidence'))})
            total += score
            judgment = {2: 'clearly_reported', 1: 'partially_reported', 0: 'no_signal_in_available_text'}[score]
            dims.append({'id': dim_id, 'label_zh': spec.get('label_zh'), 'label_en': spec.get('label_en'), 'max': 2, 'score': score, 'judgment': judgment, 'evidence': ev, 'matched': []})
        grade = 'high' if total >= 8 else ('moderate' if total >= 5 else 'low')
        notes = [clean_text(override.get('note'), False)] if override.get('note') else []
        return {'record_id': rec['id'], 'basis': 'agent_override', 'provisional': False, 'dimensions': dims, 'total': total, 'max': 10, 'grade': grade, 'weight': _weight(grade), 'grade_meaning': GRADE_MEANING.get(grade), 'grade_rationale': _grade_rationale(dims, total, grade, 'agent_override', False), 'source': 'agent_override', 'provided_quality': provided_q, 'notes': notes}
    basis, text, field = _choose_basis(rec)
    if basis in ('metadata_only', 'title'):
        dims = [{'id': spec['id'], 'label_zh': spec.get('label_zh'), 'label_en': spec.get('label_en'), 'max': 2, 'score': None, 'judgment': 'not_assessable', 'evidence': [], 'matched': []} for spec in rubric.get('dimensions', [])]
        if provided_q and provided_q.get('grade'):
            grade = provided_q['grade']
            total = provided_q.get('total')
            source = 'case_provided'
            note = 'No abstract/full text available; grade taken from case-provided quality field.'
        else:
            grade = 'not_assessable'
            total = None
            source = 'rubric'
            note = 'No abstract or full text available; quality cannot be appraised.'
        return {'record_id': rec['id'], 'basis': basis, 'provisional': True, 'dimensions': dims, 'total': total, 'max': 10, 'grade': grade, 'weight': _weight(grade), 'grade_meaning': GRADE_MEANING.get(grade), 'grade_rationale': _grade_rationale(dims, total, grade, basis, True), 'source': source, 'provided_quality': provided_q, 'notes': [note]}
    dims = []
    total = 0
    any_signal = False
    for spec in rubric.get('dimensions', []):
        strong = _find_signal(text, spec.get('strong', []))
        weak = _find_signal(text, spec.get('weak', [])) if strong is None else None
        if strong is not None:
            score, judgment = 2, 'clearly_reported'
            ev = [_evidence_from_match(text, field, strong.start())]
            matched = [strong.group(0)[:60]]
        elif weak is not None:
            score, judgment = 1, 'partially_reported'
            ev = [_evidence_from_match(text, field, weak.start())]
            matched = [weak.group(0)[:60]]
        else:
            score, judgment, ev, matched = 0, 'no_signal_in_available_text', [], []
        total += score
        any_signal = any_signal or score > 0
        dims.append({'id': spec['id'], 'label_zh': spec.get('label_zh'), 'label_en': spec.get('label_en'), 'max': 2, 'score': score, 'judgment': judgment, 'evidence': ev, 'matched': matched})
    provisional = basis != 'fulltext'
    grade = 'high' if total >= 8 else ('moderate' if total >= 5 else 'low')
    notes = []
    if provisional:
        notes.append('Appraisal based on ' + basis + ' only; dimensions not visible in the available text score 0 and the grade is provisional (high is capped to moderate).')
        if grade == 'high':
            grade = 'moderate'
    if not any_signal:
        grade = 'not_assessable'
        notes.append('No rubric signals found in available text; grade set to not_assessable rather than guessing.')
    if provided_q:
        notes.append('Case-provided quality value present; rubric assessment is reported separately and does not overwrite it.')
    return {'record_id': rec['id'], 'basis': basis, 'provisional': provisional, 'dimensions': dims, 'total': total, 'max': 10, 'grade': grade, 'weight': _weight(grade), 'grade_meaning': GRADE_MEANING.get(grade), 'grade_rationale': _grade_rationale(dims, total, grade, basis, provisional), 'source': 'rubric', 'provided_quality': provided_q, 'notes': notes}


EXTRACT_ALIASES = {
    'population': ['population', 'participants', 'sample', 'subjects', 'cohort', 'study_population', '人群', '对象'],
    'intervention': ['intervention', 'exposure', 'treatment', 'strategy', 'approach', '干预', '暴露', '措施'],
    'comparison': ['comparison', 'comparator', 'control', '对照'],
    'outcome': ['outcome', 'outcomes', 'outcome_measure', 'endpoint', 'primary_outcome', '指标', '结局'],
    'design': ['design', 'study_design', '研究设计'],
    'sample_size': ['sample_size', 'sample_n', 'participants_n', 'n', '样本量'],
    'key_finding': ['key_finding', 'main_finding', 'finding', 'findings', 'result', 'results', 'conclusion', 'conclusions', '关键发现', '主要结论', '结果'],
    'effect': ['effect', 'effect_size', 'estimate', 'metric', '效应', '效应量'],
    'direction': ['direction', 'finding_polarity', 'stance', 'direction_of_effect', '方向'],
    'limitations': ['limitations', 'limitation', 'risk_of_bias', '局限', '偏倚'],
    'setting': ['setting', 'country', 'region', 'context', '国家', '地区', '场景'],
}

_NULL_PAT = re.compile(r'no significant|not significant|no association|not associated|no effect|no difference|无显著|不显著|无关联|无差异|未见显著|无影响|未发现|未观察到|未见关联|无显著关联|无明显', re.I)
_POS_PAT = re.compile(r'\bincreas|\bimprov|\benhanc|\bhigher\b|\bgreater\b|\bpositive(?:ly)?\b|提高|增加|改善|增强|正向|升高|上升|提升|增大|优于', re.I)
_NEG_PAT = re.compile(r'\bdecreas|\breduc|\blower\b|\bdeclin|\bnegative(?:ly)?\b|\bworse\b|降低|减少|下降|减弱|负向|恶化|变差', re.I)


def classify_direction(text):
    s = text or ''
    if not s.strip():
        return 'unclear', []
    nulls = list(_NULL_PAT.findall(s))
    pos, neg = [], []
    for m in _POS_PAT.finditer(s):
        if _negated_before(s, m.start()):
            nulls.append(('not ' + m.group(0))[:40])
        else:
            pos.append(m.group(0))
    for m in _NEG_PAT.finditer(s):
        if _negated_before(s, m.start()):
            nulls.append(('not ' + m.group(0))[:40])
        else:
            neg.append(m.group(0))
    if nulls:
        return 'null', nulls[:3]
    if pos and neg:
        return 'mixed', pos[:2] + neg[:2]
    if pos:
        return 'positive', pos[:3]
    if neg:
        return 'negative', neg[:3]
    return 'unclear', []


def norm_direction_value(v):
    s = clean_text(v, False).lower()
    if not s:
        return None
    if s in ('positive', 'pos', 'increase', 'increased', 'improved', 'improvement', 'supports', 'support', 'yes', '+', '+1', 'higher'):
        return 'positive'
    if s in ('negative', 'neg', 'decrease', 'decreased', 'reduced', 'reduction', 'opposes', 'does not support', 'no', '-', '-1', 'lower'):
        return 'negative'
    if s in ('null', 'no_effect', 'no effect', 'none', 'neutral', 'not_supported'):
        return 'null'
    if s == 'mixed':
        return 'mixed'
    return None


def _extra_lookup(rec, aliases):
    extra = rec.get('extra') or {}
    lower = {str(k).lower(): (k, v) for k, v in extra.items()}
    for a in aliases:
        if a in extra and clean_text(extra[a]):
            return a, extra[a]
        hit = lower.get(a.lower())
        if hit and clean_text(hit[1]):
            return hit
    for a in aliases:
        if a in ('title', 'abstract', 'fulltext', 'id', 'year', 'language'):
            continue
        if rec.get(a) is not None and clean_text(rec.get(a)):
            return a, rec[a]
    return None, None


_FINDING_CUE = re.compile(r'(?i)\b(results?|findings?|showed|found|suggest(?:s|ed)?|demonstrat(?:e|ed|es)|conclud(?:e|ed|es)|indicat(?:e|ed|es)|associated|improved|decreased|increased|reduced|no significant|not significant|no association|no effect)\b|结果显示|结果|发现|表明|提示|结论|显著|无显著|未见|未发现|未观察到|提高|降低|改善|升高|增加|下降|减少|相关')
_SAMPLE_RE = re.compile(r'(?i)\bn\s*=\s*(\d{1,7})\b|(\d{1,7})\s+(?:healthy\s+)?(?:participants|subjects|patients|adults|respondents|volunteers)\b|(\d{1,7})\s*名(?:参与者|受试者|患者|老年人|成人|儿童|居民|个体|人群|对象)')
_LIM_CUE = re.compile(r'(?i)\blimitations?\b|conflict of interest|competing interest|\bfunding\b|局限|偏倚|利益冲突|资助|不足')
_NEG_LIM = re.compile(r'(?i)\bno limitations?\b|no limitations were|not report')


def _find_sentence(text, field, cue, skip_negated=False):
    for i, s in enumerate(sentences(text)):
        m = cue.search(s['text'])
        if not m:
            continue
        if skip_negated and (_negated_before(s['text'], m.start()) or _NEG_LIM.search(s['text'])):
            continue
        quote = s['text'][:320]
        end = s['start'] + len(quote)
        return {'value': quote, 'quote': quote, 'field': field, 'locator': make_locator(field, i, s['start'], end, text)}
    return None


_FIND_START = re.compile(r'(?i)^\s*(?:results?|findings?|conclusions?|results and conclusions|结果|结果显示|结论)\s*[:：]')
_FIND_BAD = re.compile(r'(?i)^\s*(?:background|introduction|objective|objectives|aim|aims|purpose|methods?|design|setting|participants?)\s*[:：]|^\s*(?:背景|目的|方法|设计)\s*[:：]')
_FIND_NUM = re.compile(r'(?i)\bp\s*[=<>≤≥]\s*0?\.\d+|\d+(?:\.\d+)?\s*%|\b(?:a?RR|a?OR|a?HR)\s*[=:]|\bCI\b|提高|降低|改善|升高|增加|下降|减少|无显著|未见')


def _find_finding(rec):
    best = None
    for field in ('abstract', 'fulltext'):
        text = rec.get(field) or ''
        if not text.strip():
            continue
        for i, sent in enumerate(sentences(text)):
            st = sent['text']
            if not _FINDING_CUE.search(st):
                continue
            score = 0
            if _FIND_START.search(st):
                score += 3
            if _FIND_NUM.search(st):
                score += 1
            if _FIND_BAD.search(st):
                score -= 2
            if _NULL_PAT.search(st) or _POS_PAT.search(st) or _NEG_PAT.search(st):
                score += 1
            if best is None or score > best[0]:
                quote = st[:320]
                end = sent['start'] + len(quote)
                best = (score, {'value': quote, 'quote': quote, 'field': field,
                                'locator': make_locator(field, i, sent['start'], end, text)})
        if best and best[0] >= 3:
            break
    return best[1] if best else None


def _find_sample_size(rec):
    for field in ('abstract', 'fulltext'):
        text = rec.get(field) or ''
        if not text.strip():
            continue
        for i, s in enumerate(sentences(text)):
            m = _SAMPLE_RE.search(s['text'])
            if m:
                num = m.group(1) or m.group(2) or m.group(3)
                quote = s['text'][:320]
                end = s['start'] + len(quote)
                return {'value': int(num), 'quote': quote, 'field': field, 'locator': make_locator(field, i, s['start'], end, text)}
    return None


def _find_limitations(rec):
    for field in ('fulltext', 'abstract'):
        text = rec.get(field) or ''
        if text.strip():
            hit = _find_sentence(text, field, _LIM_CUE, skip_negated=True)
            if hit:
                return hit
    return None


def _term_search_forms(term):
    t = clean_text(term, False).strip().lower()
    if not t:
        return []
    out = [t]
    if '-' in t:
        out.append(t.replace('-', ' '))
    if ' ' in t:
        words = t.split()
        if words[-1].endswith('s') and not words[-1].endswith('ss') and len(words[-1]) > 3:
            out.append(' '.join(words[:-1] + [words[-1][:-1]]))
    elif t.endswith('s') and not t.endswith('ss') and len(t) > 3:
        out.append(t[:-1])
    return out


def _match_terms_in_text(text, terms):
    low = clean_text(text, False).lower()
    hits = []
    for t in terms or []:
        for v in _term_search_forms(t):
            if v and v in low and v not in [x.lower() for x in hits]:
                hits.append(v)
    return hits


def _find_text_field(rec, key, terms):
    """Find the sentence with the most concept-term matches; value = matched phrases, quote = verbatim sentence."""
    if not terms:
        return None
    best = None
    for field in ('abstract', 'fulltext'):
        text = rec.get(field) or ''
        if not text.strip():
            continue
        for i, sent in enumerate(sentences(text)):
            hits = _match_terms_in_text(sent['text'], terms)
            if not hits:
                continue
            if best is None or len(hits) > best[0]:
                quote = sent['text'][:320]
                end = sent['start'] + len(quote)
                best = (len(hits), {'value': '; '.join(hits[:3])[:120], 'quote': quote, 'field': field,
                                    'locator': make_locator(field, i, sent['start'], end, text),
                                    'matched_terms': hits[:6]})
        if best and best[0] >= 2:
            break
    return best[1] if best else None


_EFFECT_PAT = re.compile(r'(?i)\b(?:a?RR|a?OR|a?HR|IRR|a?IRR|RRR|beta|a?MD|SMD|WMD|RD|NNT)\s*[=:]\s*[-+]?\d+(?:\.\d+)?(?:\s*\((?:[^()]{0,48})\))?|\b(?:p|P)\s*[=<>≤≥]\s*0?\.\d+|\bCI\s*[:=]?\s*\[?[-+]?\d+(?:\.\d+)?\s*[,;–-]\s*[-+]?\d+(?:\.\d+)?\]?|[-+]?\d+(?:\.\d+)?\s*%\s*(?:increase|decrease|reduction|improvement|higher|lower|risk)?|升高|降低|增加|减少|提高|下降\s*\d+(?:\.\d+)?\s*%')


def _find_effect(rec, key_finding=None):
    fields_order = []
    if isinstance(key_finding, dict) and key_finding.get('field'):
        fields_order.append(key_finding['field'])
    for f in ('abstract', 'fulltext'):
        if f not in fields_order:
            fields_order.append(f)
    for field in fields_order:
        text = rec.get(field) or ''
        if not text.strip():
            continue
        for i, sent in enumerate(sentences(text)):
            if not _EFFECT_PAT.search(sent['text']):
                continue
            quote = sent['text'][:320]
            end = sent['start'] + len(quote)
            vals = []
            for mm in _EFFECT_PAT.finditer(sent['text']):
                v = clean_text(mm.group(0), False)
                if v and v.lower() not in [x.lower() for x in vals]:
                    vals.append(v)
                if len(vals) >= 3:
                    break
            return {'value': '; '.join(vals)[:160], 'quote': quote, 'field': field,
                    'locator': make_locator(field, i, sent['start'], end, text)}
    return None


_SETTING_RE = re.compile(r'(?i)\b(?:community[- ]dwelling|community[- ]based|community|hospital|clinic|outpatient|inpatient|primary care|secondary care|tertiary care|school|university|rural|urban|national|population[- ]based|multi[- ]?cent(?:er|re)|single[- ]cent(?:er|re)|nursing home|household|workplace|emergency department|intensive care)\b|社区|医院|门诊|住院|基层|农村|城市|多中心|单中心|全国|养老院|家庭')
_COMP_RE = re.compile(r'(?i)\b(?:compared (?:with|to)|versus|vs\.?)\s+([A-Za-z][A-Za-z0-9 \-]{1,50})')


def _find_setting(rec):
    for field in ('abstract', 'fulltext'):
        text = rec.get(field) or ''
        if not text.strip():
            continue
        for i, sent in enumerate(sentences(text)):
            if not _SETTING_RE.search(sent['text']):
                continue
            quote = sent['text'][:320]
            end = sent['start'] + len(quote)
            vals = []
            for mm in _SETTING_RE.finditer(sent['text']):
                v = clean_text(mm.group(0), False)
                if v and v.lower() not in [x.lower() for x in vals]:
                    vals.append(v)
                if len(vals) >= 3:
                    break
            return {'value': '; '.join(vals)[:120], 'quote': quote, 'field': field,
                    'locator': make_locator(field, i, sent['start'], end, text)}
    return None


def _find_comparison(rec, terms=None):
    hit = _find_text_field(rec, 'comparison', terms) if terms else None
    if hit:
        return hit
    for field in ('abstract', 'fulltext'):
        text = rec.get(field) or ''
        if not text.strip():
            continue
        for i, sent in enumerate(sentences(text)):
            m = _COMP_RE.search(sent['text'])
            if not m:
                continue
            cand = ' '.join(clean_text(m.group(1), False).strip(' .,;:').split()[:6])
            if cand:
                quote = sent['text'][:320]
                end = sent['start'] + len(quote)
                return {'value': cand[:100], 'quote': quote, 'field': field,
                        'locator': make_locator(field, i, sent['start'], end, text)}
    return None


def extract_study(rec, pico=None):
    pico = pico if isinstance(pico, dict) else {}
    pico_terms = {}
    for pk in ('population', 'intervention', 'comparison', 'outcome', 'context'):
        try:
            pico_terms[pk] = _search_terms(pico.get(pk))
        except Exception:
            pico_terms[pk] = []
    fields = {}
    missing = []

    def put(key, value, source, locator=None, quote=None, field=None, extra=None):
        item = {'value': value, 'source': source, 'locator': locator, 'quote': quote}
        if field:
            item['field'] = field
        if extra:
            item.update(extra)
        fields[key] = item
    for key in ('population', 'intervention', 'comparison', 'outcome', 'effect', 'setting'):
        k, v = _extra_lookup(rec, EXTRACT_ALIASES[key])
        if v is not None:
            put(key, clean_text(v, False), 'provided:' + str(k), str(k) + ':provided')
            continue
        hit = None
        try:
            if key == 'effect':
                hit = _find_effect(rec, fields.get('key_finding'))
            elif key == 'setting':
                hit = _find_text_field(rec, 'setting', pico_terms.get('context')) or _find_setting(rec)
            elif key == 'comparison':
                hit = _find_comparison(rec, pico_terms.get('comparison'))
            elif pico_terms.get(key):
                hit = _find_text_field(rec, key, pico_terms.get(key))
        except Exception:
            hit = None
        if hit:
            put(key, hit['value'], 'text_extraction:' + hit['field'], hit['locator'], hit['quote'], hit['field'],
                extra={'matched_terms': hit.get('matched_terms', [])})
        else:
            fields[key] = None
            missing.append(key)
    if rec.get('type_raw'):
        put('design', rec['type_raw'], 'provided:type', 'type:value', quote=rec['type_raw'], field='type')
    else:
        k, v = _extra_lookup(rec, EXTRACT_ALIASES['design'])
        if v is not None:
            put('design', clean_text(v, False), 'provided:' + str(k), str(k) + ':provided')
        else:
            fields['design'] = None
            missing.append('design')
    k, v = _extra_lookup(rec, EXTRACT_ALIASES['key_finding'])
    if v is not None:
        put('key_finding', clean_text(v, False), 'provided:' + str(k), str(k) + ':provided')
    else:
        hit = _find_finding(rec)
        if hit:
            put('key_finding', hit['value'], 'text_extraction:' + hit['field'], hit['locator'], hit['quote'], hit['field'])
        else:
            fields['key_finding'] = None
            missing.append('key_finding')
    k, v = _extra_lookup(rec, EXTRACT_ALIASES['sample_size'])
    if v is not None:
        put('sample_size', clean_text(v, False), 'provided:' + str(k), str(k) + ':provided')
    else:
        hit = _find_sample_size(rec)
        if hit:
            put('sample_size', hit['value'], 'text_extraction:' + hit['field'], hit['locator'], hit['quote'], hit['field'])
        else:
            fields['sample_size'] = None
            missing.append('sample_size')
    k, v = _extra_lookup(rec, EXTRACT_ALIASES['limitations'])
    if v is not None:
        put('limitations', clean_text(v, False), 'provided:' + str(k), str(k) + ':provided')
    else:
        hit = _find_limitations(rec)
        if hit:
            put('limitations', hit['value'], 'text_extraction:' + hit['field'], hit['locator'], hit['quote'], hit['field'])
        else:
            fields['limitations'] = None
            missing.append('limitations')
    k, v = _extra_lookup(rec, EXTRACT_ALIASES['direction'])
    if v is not None:
        nd = norm_direction_value(v)
        if nd:
            put('direction', nd, 'provided:' + str(k), str(k) + ':provided', extra={'method': 'provided_field'})
        else:
            fields['direction'] = None
            missing.append('direction')
    elif fields.get('key_finding'):
        kf = fields['key_finding']
        d, terms = classify_direction(kf['value'])
        put('direction', d, 'keyword_polarity', kf.get('locator'), kf.get('quote'), kf.get('field'), extra={'method': 'keyword_polarity', 'matched_terms': terms})
    else:
        fields['direction'] = None
        missing.append('direction')
    return {'record_id': rec['id'],
            'citation': {'title': rec.get('title', ''), 'authors': clean_text(rec.get('authors'), False), 'year': rec.get('year'), 'venue': clean_text(rec.get('venue'), False), 'doi': rec.get('doi_norm') or '', 'language': rec.get('language', ''), 'type': rec.get('type_raw') or rec.get('type_norm') or '', 'url': clean_text(rec.get('url'), False)},
            'fields': fields, 'missing_fields': missing,
            'extraction_notes': 'Fields sourced from case-provided values are marked provided:<field>; fields sourced from text carry verbatim quotes and locators (source=text_extraction:<field>) whose value is the matched phrase(s) from the quoted sentence - verify against the quote. Fields without provided or quoted support stay null and are listed in missing_fields.'}


def _assign_outcome_keys(included_recs, ext_by):
    keys = {}
    labels = {}
    for rec in included_recs:
        rid = rec['id']
        f = (ext_by.get(rid) or {}).get('fields') or {}
        out = f.get('outcome')
        if isinstance(out, dict) and out.get('value'):
            okey = norm_title(out['value']) or 'overall_finding'
            keys[rid] = okey
            labels[okey] = out['value']
        else:
            keys[rid] = 'overall_finding'
            labels.setdefault('overall_finding', 'overall reported finding')
    explicit = sorted(set(k for k in keys.values() if k != 'overall_finding'))
    if len(explicit) == 1 and 'overall_finding' in keys.values():
        for rid in list(keys):
            if keys[rid] == 'overall_finding':
                keys[rid] = explicit[0]
        labels.pop('overall_finding', None)
    return keys, labels


def detect_conflicts(included_recs, extractions):
    ext_by = {e['record_id']: e for e in extractions}
    keys, labels = _assign_outcome_keys(included_recs, ext_by)
    groups = {}
    for rec in included_recs:
        rid = rec['id']
        f = ext_by[rid]['fields']
        okey = keys.get(rid, 'overall_finding')
        d = f.get('direction')
        dv = d['value'] if d and d.get('value') in ('positive', 'negative', 'null', 'mixed') else 'unclear'
        kf = f.get('key_finding')
        g = groups.setdefault(okey, {'outcome_label': labels.get(okey, 'overall reported finding'), 'items': []})
        g['items'].append({'record_id': rid, 'direction': dv, 'field': (kf.get('field') if kf else None), 'locator': (kf.get('locator') if kf else None), 'quote': (kf.get('quote') if kf else None), 'finding': (kf.get('value') if kf else None), 'grade': ext_by[rid].get('quality_grade')})
    conflicts = []
    for okey in sorted(groups):
        g = groups[okey]
        dirs = set(it['direction'] for it in g['items'])
        has_pos = 'positive' in dirs
        has_neg = 'negative' in dirs
        has_null = 'null' in dirs
        if has_pos and has_neg:
            conflicts.append({'id': 'CF' + str(len(conflicts) + 1), 'outcome': g['outcome_label'], 'outcome_key': okey, 'type': 'directional_conflict', 'severity': 'conflict', 'records': g['items'], 'detail': 'Included studies report opposite directions for the same outcome; synthesis must not average them away. Manual adjudication is required.'})
            if has_null:
                conflicts.append({'id': 'CF' + str(len(conflicts) + 1), 'outcome': g['outcome_label'], 'outcome_key': okey, 'type': 'mixed_including_null', 'severity': 'mixed', 'records': g['items'], 'detail': 'No-effect findings coexist with positive and negative findings.'})
        elif has_null and (has_pos or has_neg):
            conflicts.append({'id': 'CF' + str(len(conflicts) + 1), 'outcome': g['outcome_label'], 'outcome_key': okey, 'type': 'mixed_including_null', 'severity': 'mixed', 'records': g['items'], 'detail': 'No-effect findings coexist with directional findings.'})
    return conflicts


def _cite(rec, zh):
    a = first_author(rec.get('authors'))
    y = rec.get('year')
    bits = [rec.get('id', '')]
    if a:
        bits.append(a)
    if y:
        bits.append(str(y))
    if zh:
        return bits[0] + '\uff08' + '\uff0c'.join(bits[1:]) + '\uff09' if len(bits) > 1 else bits[0]
    return bits[0] + (' (' + ', '.join(bits[1:]) + ')' if len(bits) > 1 else '')


def build_synthesis(zh, included_recs, appraisals, extractions, conflicts):
    claims = []
    app_by = {a['record_id']: a for a in appraisals}
    ext_by = {e['record_id']: e for e in extractions}

    def add(typ, statement, evidence, supporting, confidence, scope_note=None):
        c = {'id': 'C' + str(len(claims) + 1), 'type': typ, 'statement': statement, 'evidence': evidence or [],
             'supporting_record_ids': supporting or [], 'confidence': confidence}
        if scope_note:
            c['scope_note'] = scope_note
        claims.append(c)

    for rec in included_recs:
        rid = rec['id']
        ext = ext_by[rid]
        kf = ext['fields'].get('key_finding')
        a = app_by[rid]
        cite = _cite(rec, zh)
        if kf and kf.get('value'):
            if kf.get('quote'):
                ev = [{'record_id': rid, 'field': kf.get('field'), 'locator': kf.get('locator'), 'quote': kf.get('quote')}]
            else:
                ev = [{'record_id': rid, 'field': 'provided', 'locator': kf.get('locator'), 'quote': None, 'text': kf.get('value')}]
            stmt = (cite + ' \u62a5\u544a\uff1a' + kf['value']) if zh else (cite + ' reports: ' + kf['value'])
            conf = 'high' if a['grade'] == 'high' else ('moderate' if a['grade'] == 'moderate' else 'low')
            add('material_fact', stmt, ev, [rid], conf, 'Quoted from available record text; no interpretation added.')
        else:
            ev = [{'record_id': rid, 'field': 'metadata', 'locator': 'record:metadata', 'quote': None}]
            stmt = (cite + ' \u7684\u53ef\u7528\u6750\u6599\u672a\u62a5\u544a\u53ef\u63d0\u53d6\u7684\u4e3b\u8981\u53d1\u73b0\u3002') if zh else (cite + ' has no extractable main finding in the available material.')
            add('uncertain', stmt, ev, [rid], 'uncertain', 'Missing finding text; excluded from directional synthesis.')

    groups = {}
    ok_keys, ok_labels = _assign_outcome_keys(included_recs, ext_by)
    for rec in included_recs:
        rid = rec['id']
        okey = ok_keys.get(rid, 'overall_finding')
        groups.setdefault(okey, {'label': ok_labels.get(okey, 'overall reported finding'), 'rids': []})['rids'].append(rid)
    for okey in sorted(groups):
        g = groups[okey]
        rids = g['rids']
        dirs = {}
        for rid in rids:
            d = ext_by[rid]['fields'].get('direction')
            dirs[rid] = d['value'] if d and d.get('value') in ('positive', 'negative', 'null', 'mixed') else 'unclear'
        pos = [r for r in rids if dirs[r] == 'positive']
        neg = [r for r in rids if dirs[r] == 'negative']
        nul = [r for r in rids if dirs[r] == 'null']
        mix = [r for r in rids if dirs[r] == 'mixed']
        unc = [r for r in rids if dirs[r] == 'unclear']
        conflict_here = [c for c in conflicts if c.get('outcome_key') == okey]
        graded = [r for r in rids if dirs[r] in ('positive', 'negative', 'null', 'mixed')]
        support_weight = sum(app_by[r]['weight'] for r in graded)
        grades = [app_by[r]['grade'] for r in graded]
        if conflict_here:
            conf = 'low'
        elif not grades or all(x == 'not_assessable' for x in grades):
            conf = 'uncertain'
        elif all(x == 'low' for x in grades):
            conf = 'low'
        elif support_weight >= 1.5 and any(x == 'high' for x in grades) and not any(x == 'not_assessable' for x in grades):
            conf = 'high'
        elif support_weight >= 0.75:
            conf = 'moderate'
        elif support_weight > 0:
            conf = 'low'
        else:
            conf = 'uncertain'
        if zh:
            stmt = ('\u5728\u7eb3\u5165\u7684 ' + str(len(rids)) + ' \u9879\u7814\u7a76\u4e2d\uff0c\u5173\u4e8e\u201c' + g['label'] + '\u201d\u7684\u53ef\u5224\u65b9\u5411\u7ed3\u679c\uff1a\u6b63\u5411 ' + str(len(pos)) + ' \u9879\u3001\u8d1f\u5411 ' + str(len(neg)) + ' \u9879\u3001\u65e0\u663e\u8457\u5dee\u5f02 ' + str(len(nul)) + ' \u9879\u3001\u65b9\u5411\u6df7\u5408 ' + str(len(mix)) + ' \u9879\u3001\u65e0\u6cd5\u5224\u65ad ' + str(len(unc)) + ' \u9879\uff08' + '\u3001'.join(rids) + '\uff09\u3002')
            if conflict_here:
                stmt += '\u8bc1\u636e\u5b58\u5728\u65b9\u5411\u51b2\u7a81\uff0c\u4e0d\u80fd\u5408\u5e76\u4e3a\u5355\u4e00\u6548\u5e94\u7ed3\u8bba\u3002'
        else:
            stmt = ('Across ' + str(len(rids)) + ' included studies reporting on "' + g['label'] + '": ' + str(len(pos)) + ' positive, ' + str(len(neg)) + ' negative, ' + str(len(nul)) + ' null, ' + str(len(mix)) + ' mixed, ' + str(len(unc)) + ' unclear (' + ', '.join(rids) + ').')
            if conflict_here:
                stmt += ' Evidence conflicts in direction and must not be pooled into a single effect claim.'
        ev = []
        for rid in rids:
            kf = ext_by[rid]['fields'].get('key_finding')
            if kf and kf.get('quote'):
                ev.append({'record_id': rid, 'field': kf.get('field'), 'locator': kf.get('locator'), 'quote': kf.get('quote')})
        add('inference', stmt, ev, rids, conf, 'Counts describe only the supplied corpus; they are not a meta-analytic estimate.')

    for cf in conflicts:
        rids = [it['record_id'] for it in cf.get('records', [])]
        ev = [{'record_id': it['record_id'], 'field': it.get('field'), 'locator': it.get('locator'), 'quote': it.get('quote')} for it in cf.get('records', []) if it.get('quote')]
        if zh:
            kind = '\u65b9\u5411\u76f8\u53cd' if cf['type'] == 'directional_conflict' else '\u65e0\u6548\u5e94\u4e0e\u65b9\u5411\u6027\u6548\u5e94\u5e76\u5b58'
            stmt = '\u5173\u4e8e\u201c' + cf['outcome'] + '\u201d\u7684\u7eb3\u5165\u7814\u7a76\u51fa\u73b0' + kind + '\u7684\u8bc1\u636e\uff0c\u5c1a\u4e0d\u80fd\u5224\u5b9a\u51c0\u65b9\u5411\u3002'
        else:
            kind = 'opposite directions' if cf['type'] == 'directional_conflict' else 'null findings alongside directional findings'
            stmt = 'Included studies on "' + cf['outcome'] + '" show ' + kind + '; the net direction cannot be determined from this corpus.'
        add('uncertain', stmt, ev, rids, 'uncertain', 'Conflict recorded explicitly instead of averaging; both sides are kept.')

    grades = {}
    for a in appraisals:
        grades[a['grade']] = grades.get(a['grade'], 0) + 1
    dir_counts = {}
    for e in extractions:
        d = e['fields'].get('direction')
        dv = d['value'] if d and d.get('value') else 'unclear'
        dir_counts[dv] = dir_counts.get(dv, 0) + 1
    claim_counts = {}
    for c in claims:
        claim_counts[c['type']] = claim_counts.get(c['type'], 0) + 1
    return {'claims': claims, 'summary': {'included': len(included_recs), 'grades': grades, 'directions': dir_counts, 'conflicts': len(conflicts), 'claim_counts': claim_counts, 'scope_note': 'Synthesis is limited to the supplied records and available texts; no external database was queried at runtime.'}}


def synthesize_answer(zh, question, included_recs, appraisals, extractions, conflicts, synthesis, gaps):
    app_by = {a['record_id']: a for a in appraisals}
    ext_by = {e['record_id']: e for e in extractions}
    inc_ids = [r['id'] for r in included_recs]
    dirs = ('positive', 'negative', 'null', 'mixed', 'unclear')
    dir_counts = dict((k, 0) for k in dirs)
    dir_ids = dict((k, []) for k in dirs)
    for rid in inc_ids:
        d = (ext_by.get(rid) or {}).get('fields', {}).get('direction')
        dv = d.get('value') if isinstance(d, dict) and d.get('value') in dirs else 'unclear'
        dir_counts[dv] += 1
        dir_ids[dv].append(rid)
    graded_ids = dir_ids['positive'] + dir_ids['negative'] + dir_ids['null'] + dir_ids['mixed']
    support_weight = sum(app_by[r]['weight'] for r in graded_ids if r in app_by)
    grades = [app_by[r]['grade'] for r in graded_ids if r in app_by]
    if not inc_ids:
        status, certainty = 'no_included_studies', 'uncertain'
    elif conflicts:
        status, certainty = 'conflicting_evidence', 'low'
    elif not graded_ids or all(g == 'not_assessable' for g in grades):
        status, certainty = 'inconclusive', 'uncertain'
    elif all(g == 'low' for g in grades):
        status, certainty = 'consistent_within_corpus', 'low'
    elif support_weight >= 1.5 and any(g == 'high' for g in grades) and not any(g == 'not_assessable' for g in grades):
        status, certainty = 'consistent_within_corpus', 'high'
    elif support_weight >= 0.75:
        status, certainty = 'consistent_within_corpus', 'moderate'
    elif support_weight > 0:
        status, certainty = 'consistent_within_corpus', 'low'
    else:
        status, certainty = 'inconclusive', 'uncertain'
    order = ['positive', 'negative', 'null', 'mixed']
    ranked = sorted(order, key=lambda k: (-dir_counts[k], order.index(k)))
    top_dir = ranked[0] if dir_counts[ranked[0]] > 0 else None
    dominant = top_dir if status == 'consistent_within_corpus' else None
    if status == 'conflicting_evidence':
        supporting = dir_ids['positive'] + dir_ids['negative'] + dir_ids['null'] + dir_ids['mixed']
    elif status == 'consistent_within_corpus' and top_dir:
        supporting = list(dir_ids[top_dir])
    else:
        supporting = []
    label = 'overall reported finding'
    for r in included_recs:
        out = (ext_by.get(r['id']) or {}).get('fields', {}).get('outcome')
        if isinstance(out, dict) and out.get('value'):
            label = out['value']
            break
    if conflicts:
        label = conflicts[0].get('outcome') or label
    zh_dir = {'positive': '\u6b63\u5411', 'negative': '\u8d1f\u5411', 'null': '\u65e0\u663e\u8457\u5dee\u5f02', 'mixed': '\u65b9\u5411\u6df7\u5408', 'unclear': '\u65e0\u6cd5\u5224\u65ad'}
    en_dir = {'positive': 'positive', 'negative': 'negative', 'null': 'null', 'mixed': 'mixed', 'unclear': 'unclear'}
    en_leads = {'positive': 'toward a positive/increased outcome', 'negative': 'toward a negative/decreased outcome', 'null': 'toward no significant effect', 'mixed': 'mixed within studies'}
    zh_leads = {'positive': '\u503e\u5411\u6b63\u5411\u6548\u5e94', 'negative': '\u503e\u5411\u8d1f\u5411\u6548\u5e94', 'null': '\u503e\u5411\u65e0\u663e\u8457\u5dee\u5f02', 'mixed': '\u7814\u7a76\u5185\u65b9\u5411\u6df7\u5408'}
    if status == 'no_included_studies':
        stmt = ('\u6ca1\u6709\u7eb3\u5165\u4efb\u4f55\u7814\u7a76\uff0c\u56e0\u6b64\u65e0\u6cd5\u5bf9\u7814\u7a76\u95ee\u9898\u7ed9\u51fa\u7ed3\u8bba\u3002' if zh else 'No eligible study was included from the supplied corpus, so no answer to the research question can be asserted.')
    elif status == 'conflicting_evidence':
        ids_txt = ', '.join(inc_ids)
        counts_txt = ('\u6b63\u5411 ' + str(dir_counts['positive']) + '\u3001\u8d1f\u5411 ' + str(dir_counts['negative']) + '\u3001\u65e0\u663e\u8457\u5dee\u5f02 ' + str(dir_counts['null']) + '\u3001\u65b9\u5411\u6df7\u5408 ' + str(dir_counts['mixed']) + '\u3001\u65e0\u6cd5\u5224\u65ad ' + str(dir_counts['unclear'])) if zh else (str(dir_counts['positive']) + ' positive, ' + str(dir_counts['negative']) + ' negative, ' + str(dir_counts['null']) + ' null, ' + str(dir_counts['mixed']) + ' mixed, ' + str(dir_counts['unclear']) + ' unclear')
        if zh:
            stmt = '\u7efc\u5408\u56de\u7b54\uff1a\u6240\u63d0\u4f9b\u6587\u732e\u4e2d\u7eb3\u5165\u7684 ' + str(len(inc_ids)) + ' \u9879\u7814\u7a76\uff08' + ids_txt + '\uff09\u5173\u4e8e\u201c' + label + '\u201d\u7684\u65b9\u5411\u4e3a\uff1a' + counts_txt + '\u3002\u8bc1\u636e\u5b58\u5728\u51b2\u7a81\uff0c\u6682\u4e0d\u80fd\u5224\u5b9a\u51c0\u65b9\u5411\uff1b\u4e0d\u63d0\u4f9b\u5408\u5e76\u6548\u5e94\u4f30\u8ba1\u3002'
        else:
            stmt = 'Bottom line: across ' + str(len(inc_ids)) + ' included studies (' + ids_txt + ') on "' + label + '", directions are ' + counts_txt + '. Evidence conflicts, so the net direction cannot be determined from this corpus; no pooled effect is claimed.'
    elif status == 'consistent_within_corpus' and top_dir:
        ids_txt = ', '.join(dir_ids[top_dir])
        if zh:
            stmt = '\u7efc\u5408\u56de\u7b54\uff1a\u5728\u6240\u63d0\u4f9b\u6587\u732e\u7684 ' + str(len(inc_ids)) + ' \u9879\u7eb3\u5165\u7814\u7a76\uff08' + '\u3001'.join(inc_ids) + '\uff09\u4e2d\uff0c\u6700\u5e38\u89c1\u65b9\u5411\u4e3a' + zh_dir[top_dir] + '\uff08' + str(dir_counts[top_dir]) + '/' + str(len(inc_ids)) + '\uff0c' + ids_txt + '\uff09\uff0c' + zh_leads[top_dir] + '\uff1b\u81ea\u4fe1\u5ea6\u4e3a ' + certainty + '\u3002\u6b64\u4e3a\u57fa\u4e8e\u6240\u63d0\u4f9b\u8bb0\u5f55\u7684\u6709\u9650\u7efc\u5408\uff0c\u4e0d\u662f\u6c47\u5408\u6548\u5e94\u4f30\u8ba1\u3002'
        else:
            stmt = 'Bottom line: within the supplied corpus (' + str(len(inc_ids)) + ' included studies: ' + '; '.join(inc_ids) + '), the most frequent direction is ' + en_dir[top_dir] + ' (' + str(dir_counts[top_dir]) + '/' + str(len(inc_ids)) + ': ' + ids_txt + '), leaning ' + en_leads[top_dir] + '; certainty ' + certainty + '. This is a bounded synthesis of the supplied records, not a pooled effect estimate.'
    else:
        if zh:
            stmt = '\u7efc\u5408\u56de\u7b54\uff1a\u7eb3\u5165\u7684 ' + str(len(inc_ids)) + ' \u9879\u7814\u7a76\u4e2d\u6709 ' + str(dir_counts['unclear']) + ' \u9879\u65b9\u5411\u65e0\u6cd5\u5224\u65ad\uff0c\u5c1a\u4e0d\u80fd\u7ed9\u51fa\u65b9\u5411\u6027\u7ed3\u8bba\u3002'
        else:
            stmt = 'Bottom line: of ' + str(len(inc_ids)) + ' included studies, direction could not be classified for ' + str(dir_counts['unclear']) + ' (unclear), so no directional answer can be asserted from this corpus.'
    caveats = ['Corpus-only synthesis of the supplied records; no external database was searched at runtime.',
               'Descriptive direction counts, not a meta-analytic pooled estimate.', 'Certainty derives from SLR-Lite grades and recorded conflicts, not from GRADE.']
    if gaps:
        caveats.append(str(len(gaps)) + ' research gap(s) recorded (see research_gaps).')
    if dir_counts['unclear']:
        caveats.append(str(dir_counts['unclear']) + ' included record(s) had an unclear direction (' + ', '.join(dir_ids['unclear']) + ').')
    low_ids = [r for r in inc_ids if r in app_by and app_by[r]['grade'] in ('low', 'not_assessable')]
    if low_ids:
        caveats.append('Low or not-assessable quality grades in: ' + ', '.join(low_ids) + '.')
    cannot = ['The true effect size or net direction beyond the supplied corpus.',
              'Generalisations to populations, settings, languages or databases not represented in the included studies.']
    if status == 'conflicting_evidence':
        cannot.append('A single pooled net direction for the conflicting outcome.')
    if status == 'no_included_studies':
        cannot = ['Any substantive answer to the research question from this corpus.']
    return {'question': question, 'status': status, 'certainty': certainty,
            'statement': stmt, 'outcome_label': label, 'dominant_direction': dominant,
            'direction_counts': dict((k, dir_counts[k]) for k in dirs),
            'direction_record_ids': dict((k, dir_ids[k]) for k in dirs),
            'supporting_record_ids': supporting, 'caveats': caveats,
            'what_cannot_be_concluded': cannot,
            'scope_note': 'Answer is bounded to the supplied records and available texts.'}


STOPWORDS = set('a an the and or of to in for on with without from by is are was were be been being does do did how what which whether among between into than that this these those their there we our study studies review effect effects impact impacts influence influences association associations relationship relationships compared versus using used use can could may might will would should about after before during over under more less most least all any each other such not no yes'.split())


def derive_terms(question, scope):
    terms = []
    source = 'none'
    for k in ('search_terms', 'query_terms', 'keywords', 'synonyms', 'controlled_terms', 'vocabulary', 'mesh', 'topic_terms'):
        v = scope.get(k)
        if isinstance(v, dict):
            for kk, vv in v.items():
                for item in (vv if isinstance(vv, list) else [vv]):
                    t = clean_text(item, False)
                    if t and t.lower() not in [x.lower() for x in terms]:
                        terms.append(t)
            source = 'provided_vocabulary'
        elif isinstance(v, list):
            for item in v:
                t = clean_text(item, False)
                if t and t.lower() not in [x.lower() for x in terms]:
                    terms.append(t)
            source = 'provided_vocabulary'
    q = clean_text(question, False)
    if not terms and q:
        if has_cjk(q):
            chunks = re.split(r'[\uff0c\u3002\uff1b\uff1a\u3001\uff01\uff1f\s\uff08\uff09()\[\]]+', q)
            chunks = [re.sub(r'^(\u662f\u5426\u5728|\u662f\u5426\u5bf9|\u662f\u5426|\u5bf9|\u5728|\u4e0e|\u548c|\u53ca|\u6216|\u5173\u4e8e)', '', c) for c in chunks]
            chunks = [c for c in chunks if 2 <= len(c) <= 12]
            terms = chunks[:8]
        else:
            words = re.findall(r'[A-Za-z][A-Za-z0-9-]{2,}', q)
            seen = set()
            for w in words:
                lw = w.lower()
                if lw in STOPWORDS or lw in seen or len(lw) < 4:
                    continue
                seen.add(lw)
                terms.append(w)
                if len(terms) >= 10:
                    break
        source = 'question_tokens'
    return {'terms': terms, 'source': source}


_LANG_DB = {'en': 'english', 'zh': 'chinese', 'de': 'german', 'fr': 'french', 'es': 'spanish', 'ja': 'japanese', 'ru': 'russian', 'pt': 'portuguese'}


def _search_terms(pico):
    """Split a PICOC element into searchable terms (full phrase first, then components)."""
    s = clean_text(pico, False).strip(' .,;:')
    if not s:
        return []
    out = []

    def add(t):
        t = clean_text(t, False).strip(' .,;:')
        if len(t) >= 2 and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    parts = [x for x in re.split(r'\s*(?:;|,|/|\bor\b|\band\b|\u6216|\u548c|\u4e0e|\u53ca)\s*', s, flags=re.I) if clean_text(x, False).strip(' .,;:')]
    if len(parts) > 1:
        for part in parts:
            add(part)
    else:
        add(s)
        if re.search(r'\bwith\b', s, re.I):
            for part in re.split(r'\s+\bwith\b\s+', s, flags=re.I):
                add(part)
    return out[:6]


def _word_variants(w):
    out = [w]
    low = w.lower()
    if low.endswith('s') and not low.endswith('ss') and len(w) > 3:
        cand = w[:-1]
        if cand.lower() not in [x.lower() for x in out]:
            out.append(cand)
    return out


def _term_variants(term):
    t = clean_text(term, False)
    if not t:
        return []
    out = [t]

    def add(x):
        x = clean_text(x, False)
        if x and x.lower() not in [y.lower() for y in out]:
            out.append(x)
    if '-' in t:
        add(t.replace('-', ' '))
        add(t.replace('-', ''))
    if not has_cjk(t):
        if ' ' in t:
            words = t.split()
            for v in _word_variants(words[-1]):
                if v.lower() != words[-1].lower():
                    add(' '.join(words[:-1] + [v]))
        else:
            for v in _word_variants(t):
                add(v)
    return out


def _q(term):
    t = re.sub(r'["()]', ' ', clean_text(term, False))
    return '"' + re.sub(r'\s+', ' ', t).strip() + '"'


def _build_concepts(scope, derived, pico):
    pico = pico if isinstance(pico, dict) else {}
    syn_map = {}
    free_syn = []
    for key in ('synonyms', 'term_variants', 'controlled_terms', 'mesh', 'vocabulary'):
        v = scope.get(key)
        if isinstance(v, dict):
            for k, vv in v.items():
                items = vv if isinstance(vv, list) else [vv]
                bucket = syn_map.setdefault(str(k).lower(), [])
                for x in items:
                    cx = clean_text(x, False)
                    if cx and cx.lower() not in [y.lower() for y in bucket]:
                        bucket.append(cx)
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str):
                    for part in re.split(r'\s*[;|]\s*', x):
                        cx = clean_text(part, False)
                        if cx and cx.lower() not in [y.lower() for y in free_syn]:
                            free_syn.append(cx)
    concepts = []

    def make(element, label, text, intent):
        core = _search_terms(text)
        if not core:
            return None
        cid = 'C' + str(len(concepts) + 1).zfill(2)
        synonyms = []
        provided_syn = []
        for t in core:
            for key in (t.lower(), element):
                for cand in syn_map.get(key, []):
                    if cand.lower() not in [x.lower() for x in core + synonyms + provided_syn]:
                        provided_syn.append(cand)
            for v in _term_variants(t):
                if v.lower() not in [x.lower() for x in core + provided_syn + synonyms] and v.lower() != t.lower():
                    synonyms.append(v)
        for cand in free_syn:
            if cand.lower() not in [x.lower() for x in core + provided_syn + synonyms]:
                if any(cand.lower() in (t + ' ' + text).lower() or cand.lower() == t.lower() for t in core):
                    synonyms.append(cand)
        block_terms = []

        def add_term(x):
            x = clean_text(x, False)
            if x and x.lower() not in [y.lower() for y in block_terms]:
                block_terms.append(x)
        for x in core + provided_syn + synonyms:
            add_term(x)
        ctl = []
        for key in ('controlled_terms', 'mesh'):
            v = scope.get(key)
            if isinstance(v, dict) and key == 'controlled_terms':
                for kk, vv in v.items():
                    vals = vv if isinstance(vv, list) else [vv]
                    for x in vals:
                        cx = clean_text(x, False)
                        if cx and cx.lower() in [t.lower() for t in core]:
                            ctl.append(cx)
        boolean = '(' + ' OR '.join(_q(x) for x in block_terms) + ')'
        concepts.append({'id': cid, 'element': element, 'label': label, 'terms': core,
                         'synonyms': provided_syn + synonyms,
                         'controlled_terms': {'terms': ctl,
                                              'status': 'case_provided' if ctl else 'not_provided',
                                              'note': 'Add database-specific subject headings (MeSH/Emtree/Scopus indexed keywords) before running the search.' if not ctl else 'Controlled terms supplied in the case scope.'},
                         'intent': intent, 'boolean': boolean, 'term_count': len(block_terms)})
        return cid

    make('population', 'Population / participants', pico.get('population'),
         'Restrict to the population or study objects named in the review question.')
    make('intervention', 'Intervention / exposure', pico.get('intervention'),
         'Restrict to the intervention or exposure of interest and its synonyms.')
    make('comparison', 'Comparison / comparator', pico.get('comparison'),
         'Optional comparator block; omit it from the AND chain when any comparator or single-arm data are eligible.')
    make('outcome', 'Outcome', pico.get('outcome'),
         'Restrict to the outcomes named in the review question.')
    make('context', 'Context / setting', pico.get('context'),
         'Optional context or setting block; include it only when the question restricts the setting.')
    if not concepts and derived.get('terms'):
        make('topic', 'Topic (derived terms)', ' OR '.join(derived.get('terms') or []),
             'Auto-built topic block from question/scope vocabulary (no PICO elements were available); refine with controlled vocabulary before running.')
    return concepts




def _render_database_query(db, concepts, limits):
    core = [c for c in concepts if c['element'] in ('population', 'intervention', 'outcome', 'topic')]
    optional = [c for c in concepts if c['element'] in ('comparison', 'context')]
    if not core:
        core = list(concepts)
    d = (db or '').lower()
    langs = [_LANG_DB.get(x, x) for x in (limits.get('languages') or [])]
    yr = limits.get('date_range') or {}
    ylo, yhi = yr.get('from'), yr.get('to')
    if 'pubmed' in d or 'medline' in d:
        blocks = []
        for c in core:
            parts = []
            for t in c['terms'] + c['synonyms']:
                parts.append(_q(t) + '[Title/Abstract]')
                if t not in c['terms'] and c.get('controlled_terms', {}).get('terms'):
                    pass
            blocks.append('(' + ' OR '.join(parts) + ')')
        q = ' AND '.join(blocks)
        if ylo is not None and yhi is not None:
            q += ' AND ("' + str(ylo) + '/01/01"[Date - Publication] : "' + str(yhi) + '/12/31"[Date - Publication])'
        for lg in langs:
            q += ' AND (' + lg + '[la])'
        return {'database': 'PubMed', 'query': q,
                'syntax': 'Field tags [Title/Abstract], [Date - Publication], [la]; add [MeSH Terms] for controlled vocabulary.',
                'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}
    if 'web of science' in d or d == 'wos':
        blocks = ['TS=((' + ' OR '.join(_q(t) for t in c['terms'] + c['synonyms']) + '))' for c in core]
        q = ' AND '.join(blocks)
        if ylo is not None and yhi is not None:
            q += ' AND PY=(' + str(ylo) + '-' + str(yhi) + ')'
        if langs:
            q += ' AND LA=(' + ' OR '.join(lg.title() for lg in langs) + ')'
        return {'database': 'Web of Science', 'query': q,
                'syntax': 'TS= topic field; PY= publication year; LA= language; TS= also covers author keywords and Keywords Plus.',
                'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}
    if 'scopus' in d:
        blocks = ['TITLE-ABS-KEY((' + ' OR '.join(_q(t) for t in c['terms'] + c['synonyms']) + '))' for c in core]
        q = ' AND '.join(blocks)
        if ylo is not None and yhi is not None:
            if ylo is not None:
                q += ' AND PUBYEAR > ' + str(int(ylo) - 1)
            if yhi is not None:
                q += ' AND PUBYEAR < ' + str(int(yhi) + 1)
        for lg in langs:
            q += ' AND LANGUAGE(' + lg + ')'
        return {'database': 'Scopus', 'query': q,
                'syntax': 'TITLE-ABS-KEY field code; PUBYEAR limits; LANGUAGE() limit; use INDEXTERMS() for controlled terms.',
                'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}
    if 'embase' in d:
        blocks = ['(' + ' OR '.join("'" + t.replace("'", ' ') + "':ti,ab,kw" for t in c['terms'] + c['synonyms']) + ')' for c in core]
        q = ' AND '.join(blocks)
        if ylo is not None and yhi is not None:
            q += ' AND [' + str(ylo) + '-' + str(yhi) + ']/py'
        for lg in langs:
            q += ' AND [' + lg + ']/lim'
        return {'database': 'Embase', 'query': q,
                'syntax': "':ti,ab,kw' field codes; [year]/py and [language]/lim limits; use /exp for Emtree terms.",
                'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}
    if 'cnki' in d or d == 'wanfang':
        blocks = []
        for c in core:
            blocks.append('SU=(' + ' + '.join("'" + t.replace("'", ' ') + "'" for t in c['terms'] + c['synonyms']) + ')')
        q = ' AND '.join(blocks)
        if ylo is not None and yhi is not None:
            q += ' AND 发表时间 BETWEEN ' + str(ylo) + ' AND ' + str(yhi)
        return {'database': 'CNKI', 'query': q,
                'syntax': 'SU= subject search with + as OR inside a block; add SU= for each concept; adjust 发表时间/文献类型 limits in the CNKI interface.',
                'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}
    if 'google scholar' in d:
        q = ' AND '.join(c['boolean'] for c in core)
        return {'database': 'Google Scholar', 'query': q,
                'syntax': 'Plain Boolean and quoted phrases; Google Scholar has no field tags, so apply the date/language limits with the interface filters (custom range ' + str(ylo) + '-' + str(yhi) + ').',
                'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}
    q = ' AND '.join(c['boolean'] for c in core)
    return {'database': db or 'Generic', 'query': q, 'syntax': 'Generic Boolean syntax; map each block to the database field tags and apply the recorded limits.',
            'optional_blocks': [{'id': c['id'], 'element': c['element'], 'boolean': c['boolean']} for c in optional], 'executed': False}




def build_search(scope, question, records_all, included_ids, pico=None):
    provided = []
    raw = scope.get('search_queries') or scope.get('queries') or scope.get('search_strings') or []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    included_set = set(included_ids or [])
    if isinstance(raw, list):
        for q in raw:
            if isinstance(q, dict):
                query = clean_text(q.get('query') or q.get('string') or q.get('search'), False)
                db = clean_text(q.get('database') or q.get('source') or '', False)
                date = clean_text(q.get('date') or q.get('search_date') or '', False)
                fields = q.get('fields') or []
            else:
                query = clean_text(q, False)
                db, date, fields = '', '', []
            if not query:
                continue
            ev = evaluate_query(query, records_all)
            ev['hits_included'] = [r for r in ev['hits'] if r in included_set]
            ev['misses_included'] = [r for r in (included_ids or []) if r not in ev['hits']]
            ev['database'] = db
            ev['search_date'] = date
            ev['fields_declared'] = fields
            provided.append(ev)
    derived = derive_terms(question, scope)
    terms = derived['terms']
    concepts = _build_concepts(scope, derived, pico)
    date_range = None
    if scope.get('year_min') is not None or scope.get('year_max') is not None:
        date_range = {'from': scope.get('year_min'), 'to': scope.get('year_max')}
    limits = {'date_range': date_range, 'languages': list(scope.get('language') or []),
              'study_types': list(scope.get('study_types') or []),
              'fulltext_required': scope.get('fulltext_required'),
              'apply_limits_in_interface': 'Date and language limits are listed separately and also appended to each database query where the database syntax supports it.'}
    proposed = None
    validation = None
    if not provided or all(not p.get('ok') for p in provided):
        core = [c for c in concepts if c['element'] in ('population', 'intervention', 'outcome', 'topic')] or concepts
        if core:
            q = ' AND '.join(c['boolean'] for c in core)
        elif terms:
            q = 'TS=(' + ' OR '.join(_q(t) for t in terms) + ')'
        else:
            q = None
        if q:
            ev = evaluate_query(q, records_all)
            ev['hits_included'] = [r for r in ev['hits'] if r in included_set]
            ev['misses_included'] = [r for r in (included_ids or []) if r not in ev['hits']]
            proposed = {'query': q, 'intent': 'Auto-built concept-block query (' + ' AND '.join(c['id'] + ':' + c['element'] for c in concepts) + ') from ' + derived['source'] + '. Blocks, synonyms and per-database renderings are listed under concepts/database_queries; refine with database-specific controlled vocabulary before running.', 'terms': terms, 'term_source': derived['source'], 'block_ids': [c['id'] for c in concepts], 'evaluation': ev, 'executed': False}
    zh = has_cjk(question or '')
    databases = scope.get('databases') or []
    if isinstance(databases, str):
        databases = [databases]
    rec_db = ['PubMed', 'Web of Science', 'Scopus', 'Embase'] + (['CNKI'] if zh else [])
    if databases and not any(any(k in str(x).lower() for k in ('pubmed', 'medline', 'scopus', 'embase', 'web of science', 'wos', 'cnki')) for x in databases):
        rec_db = [str(x) for x in databases] + ['PubMed', 'Web of Science', 'Scopus', 'Embase'] + (['CNKI'] if zh else [])
    elif databases:
        names = []
        for x in databases:
            xl = str(x).lower()
            mapped = None
            for key, name in (('pubmed', 'PubMed'), ('medline', 'PubMed'), ('scopus', 'Scopus'), ('embase', 'Embase'), ('web of science', 'Web of Science'), ('wos', 'Web of Science'), ('cnki', 'CNKI')):
                if key in xl:
                    mapped = name
                    break
            if mapped and mapped not in names:
                names.append(mapped)
        for extra in ('PubMed', 'Web of Science', 'Scopus', 'Embase'):
            if extra not in names:
                names.append(extra)
        if zh and 'CNKI' not in names:
            names.append('CNKI')
        rec_db = names
    db_queries = []
    if concepts:
        for db in rec_db:
            entry = _render_database_query(db, concepts, limits)
            entry['limits'] = limits
            entry['note'] = 'Proposed string for the prospective protocol; not executed at runtime (offline skill). Verify local field syntax and filters before running.'
            db_queries.append(entry)
        block_eval = []
        for c in concepts:
            ev = evaluate_query(c['boolean'], records_all)
            block_eval.append({'id': c['id'], 'element': c['element'], 'boolean': c['boolean'],
                               'hits_count': len(ev.get('hits') or []), 'ok': bool(ev.get('ok')),
                               'hits_included': [r for r in (ev.get('hits') or []) if r in included_set],
                               'misses_included': [r for r in (included_ids or []) if r not in (ev.get('hits') or [])]})
        core_c = [c for c in concepts if c['element'] in ('population', 'intervention', 'outcome', 'topic')] or concepts
        cq = ' AND '.join(c['boolean'] for c in core_c)
        cev = evaluate_query(cq, records_all)
        inc_hits = [r for r in (cev.get('hits') or []) if r in included_set]
        miss_inc = [r for r in (included_ids or []) if r not in inc_hits]
        relaxed = None
        secondary = [c for c in concepts if c['element'] in ('intervention', 'outcome', 'topic')]
        if secondary and len(secondary) < len(concepts):
            rq = ' AND '.join(c['boolean'] for c in secondary)
            rev = evaluate_query(rq, records_all)
            rhits = [r for r in (rev.get('hits') or []) if r in included_set]
            relaxed = {'query': rq, 'block_ids': [c['id'] for c in secondary],
                       'hits_included': rhits,
                       'misses_included': [r for r in (included_ids or []) if r not in rhits],
                       'included_recall': (round(len(rhits) / len(included_set), 4) if included_set else None)}
        vnote = 'Offline validation checks only whether the proposed blocks retrieve the supplied records; it is not evidence of recall in external databases.'
        if miss_inc and relaxed is not None and not relaxed['misses_included']:
            vnote += ' The strict AND of all core blocks misses included record(s) ' + ', '.join(miss_inc) + ' on the supplied corpus; the intervention+outcome blocks alone retrieve them, so broaden the population/setting block with synonyms or controlled terms before running.'
        validation = {'scope': 'supplied_corpus_only', 'records_checked': len(records_all or []),
                      'combined_boolean': cq, 'combined_ok': bool(cev.get('ok')),
                      'combined_hits': cev.get('hits') or [], 'combined_misses': cev.get('misses') or [],
                      'included_recall': (round(len(inc_hits) / len(included_set), 4) if included_set else None),
                      'hits_included': inc_hits, 'misses_included': miss_inc,
                      'relaxed': relaxed, 'blocks': block_eval,
                      'zero_hit_terms': [t['term'] for t in (cev.get('term_stats') or []) if t.get('hits') == 0],
                      'note': vnote}
    search_date = {'status': 'not_executed_offline',
                   'value': None,
                   'note': 'No external database was queried at runtime. When the proposed strings are run, record the execution date, database edition, limits and hit counts here.'}
    notes = []
    if not provided:
        notes.append('No search string was supplied in the case; a proposed concept-block strategy with per-database renderings is given but was not executed against any external database (offline skill).')
    for p in provided:
        if p.get('ok'):
            zero = [t['term'] for t in p.get('term_stats', []) if t['hits'] == 0]
            if zero:
                notes.append('Query has zero-hit terms on the supplied corpus: ' + ', '.join(zero))
            if p.get('misses_included'):
                notes.append('Query misses included records on the supplied corpus: ' + ', '.join(p['misses_included']))
        else:
            notes.append('Query could not be parsed: ' + str(p.get('error')))
    if concepts:
        notes.append('Concept blocks derived from the question breakdown and scope vocabulary; synonyms are automatic variants unless supplied in the case; controlled vocabulary is marked not_provided when absent. Add MeSH/Emtree terms before running.')
    return {'databases': databases, 'database_declared': bool(databases), 'databases_recommended': rec_db,
            'fields': ['title', 'abstract', 'keywords', 'fulltext'], 'date_range': date_range,
            'language': scope.get('language') or [], 'limits': limits,
            'concepts': concepts, 'database_queries': db_queries,
            'validation': validation, 'search_date': search_date,
            'provided_queries': provided, 'proposed_query': proposed, 'derived_terms': derived,
            'execution_status': 'not_executed_offline', 'notes': notes}
def detect_gaps(zh, question, scope, all_records, included_recs, extractions, conflicts, assessments, prisma):
    gaps = []

    def add(typ, detail, basis=None, handling=None):
        g = {'id': 'G' + str(len(gaps) + 1), 'type': typ, 'detail': detail, 'basis': basis or [], 'scope': 'within_supplied_corpus_only'}
        if handling:
            g['handling'] = handling
        gaps.append(g)

    if not included_recs:
        add('no_included_studies', 'No records met all criteria.' if not zh else '\u6ca1\u6709\u8bb0\u5f55\u6ee1\u8db3\u5168\u90e8\u7eb3\u6392\u6807\u51c6\u3002', [], 'Do not state substantive conclusions; report the empty evidence base.')
        return gaps
    years = sorted(set(r['year'] for r in included_recs if r.get('year')))
    if scope.get('year_min') is not None or scope.get('year_max') is not None:
        lo = scope.get('year_min') if scope.get('year_min') is not None else (years[0] if years else 1900)
        hi = scope.get('year_max') if scope.get('year_max') is not None else (years[-1] if years else 2100)
        missing_years = [y for y in range(lo, hi + 1) if y not in years]
        if missing_years and len(missing_years) <= 30:
            detail = ('No included study has a publication year in: ' + ', '.join(str(y) for y in missing_years) + ' (requested range ' + str(lo) + '-' + str(hi) + ').') if not zh else ('\u7eb3\u5165\u7814\u7a76\u672a\u8986\u76d6\u7684\u5e74\u4efd\uff1a' + ', '.join(str(y) for y in missing_years) + '\uff08\u8303\u56f4 ' + str(lo) + '-' + str(hi) + '\uff09\u3002')
            add('temporal_gap', detail, [r['id'] for r in included_recs])
    langs = sorted(set(r['language'] for r in included_recs if r.get('language')))
    if len(langs) <= 1:
        add('language_coverage', 'Included records cover only language(s): ' + (', '.join(langs) or 'unknown') + '.', [r['id'] for r in included_recs])
    no_ft = [r['id'] for r in included_recs if not r.get('has_fulltext')]
    if no_ft:
        add('fulltext_availability', 'Included records with no full text (appraised on abstract/metadata only): ' + ', '.join(no_ft), no_ft)
    terms = derive_terms(question, scope)['terms']
    corpus = ' '.join(((r.get('title', '') or '') + ' ' + (r.get('abstract', '') or '') + ' ' + (r.get('keywords', '') or '')).lower() for r in included_recs)
    uncovered = [t for t in terms if t and t.lower() not in corpus]
    if terms and uncovered:
        add('aspect_coverage', 'Derived question terms not found in included record titles/abstracts: ' + ', '.join(uncovered[:10]) + ' (possible evidence gap or vocabulary mismatch).', [r['id'] for r in included_recs])
    miss = {}
    for e in extractions:
        for k in e.get('missing_fields', []):
            miss[k] = miss.get(k, 0) + 1
    if miss:
        add('extraction_gaps', 'Extraction fields not reported in available material (counts): ' + ', '.join(k + '=' + str(v) for k, v in sorted(miss.items())), [])
    designs = {}
    for r in included_recs:
        d = r.get('type_norm') or r.get('_inferred_type') or 'unknown'
        designs[d] = designs.get(d, 0) + 1
    allowed = scope.get('study_types') or []
    if allowed:
        present = set(designs.keys())
        allowed_norm = [norm_type(a) for a in allowed]
        absent = [a for a in allowed_norm if a and not any(a in p or p in a for p in present)]
        if absent:
            add('design_coverage', 'Allowed design types absent from the included set: ' + ', '.join(absent), [r['id'] for r in included_recs])
    if conflicts:
        add('conflicting_evidence', str(len(conflicts)) + ' conflict or mixed finding group(s) identified; no pooled estimate is warranted.', sorted(set(it['record_id'] for c in conflicts for it in c.get('records', []))))
    weak = [a['record_id'] for a in assessments if a.get('grade') in ('low', 'not_assessable')]
    if weak:
        add('quality_limitation', 'Included records with low or not-assessable quality: ' + ', '.join(weak), weak)
    unc = prisma.get('uncertain_ids') or []
    if unc:
        add('screening_uncertainty', 'Records left uncertain at screening: ' + ', '.join(unc), unc, 'Resolve with full text or manual adjudication before including in conclusions.')
    return gaps
