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
        return {'record_id': rec['id'], 'basis': 'agent_override', 'provisional': False, 'dimensions': dims, 'total': total, 'max': 10, 'grade': grade, 'weight': _weight(grade), 'grade_meaning': GRADE_MEANING.get(grade), 'source': 'agent_override', 'provided_quality': provided_q, 'notes': notes}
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
        return {'record_id': rec['id'], 'basis': basis, 'provisional': True, 'dimensions': dims, 'total': total, 'max': 10, 'grade': grade, 'weight': _weight(grade), 'grade_meaning': GRADE_MEANING.get(grade), 'source': source, 'provided_quality': provided_q, 'notes': [note]}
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
    return {'record_id': rec['id'], 'basis': basis, 'provisional': provisional, 'dimensions': dims, 'total': total, 'max': 10, 'grade': grade, 'weight': _weight(grade), 'grade_meaning': GRADE_MEANING.get(grade), 'source': 'rubric', 'provided_quality': provided_q, 'notes': notes}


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
    nulls = _NULL_PAT.findall(s)
    pos = _POS_PAT.findall(s)
    neg = _NEG_PAT.findall(s)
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


def _find_finding(rec):
    for field in ('abstract', 'fulltext'):
        text = rec.get(field) or ''
        if text.strip():
            hit = _find_sentence(text, field, _FINDING_CUE)
            if hit:
                return hit
    return None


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


def extract_study(rec):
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
            'fields': fields, 'missing_fields': missing}


def detect_conflicts(included_recs, extractions):
    ext_by = {e['record_id']: e for e in extractions}
    groups = {}
    for rec in included_recs:
        rid = rec['id']
        f = ext_by[rid]['fields']
        out = f.get('outcome')
        label = out['value'] if out and out.get('value') else 'overall reported finding'
        okey = (norm_title(out['value']) if out and out.get('value') else '') or 'overall_finding'
        d = f.get('direction')
        dv = d['value'] if d and d.get('value') in ('positive', 'negative', 'null', 'mixed') else 'unclear'
        kf = f.get('key_finding')
        g = groups.setdefault(okey, {'outcome_label': label, 'items': []})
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
    for rec in included_recs:
        rid = rec['id']
        f = ext_by[rid]['fields']
        out = f.get('outcome')
        label = out['value'] if out and out.get('value') else 'overall reported finding'
        okey = (norm_title(out['value']) if out and out.get('value') else '') or 'overall_finding'
        groups.setdefault(okey, {'label': label, 'rids': []})['rids'].append(rid)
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


def build_search(scope, question, records_all, included_ids):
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
    proposed = None
    if not provided or all(not p.get('ok') for p in provided):
        if terms:
            q = 'TS=(' + ' OR '.join('"' + t.replace('"', '') + '"' for t in terms) + ')'
            ev = evaluate_query(q, records_all)
            ev['hits_included'] = [r for r in ev['hits'] if r in included_set]
            ev['misses_included'] = [r for r in (included_ids or []) if r not in ev['hits']]
            proposed = {'query': q, 'intent': 'Auto-built broad OR query from ' + derived['source'] + '; refine with controlled vocabulary and Boolean blocks before running against a real database.', 'terms': terms, 'term_source': derived['source'], 'evaluation': ev, 'executed': False}
    databases = scope.get('databases') or []
    if isinstance(databases, str):
        databases = [databases]
    date_range = None
    if scope.get('year_min') is not None or scope.get('year_max') is not None:
        date_range = {'from': scope.get('year_min'), 'to': scope.get('year_max')}
    notes = []
    if not provided:
        notes.append('No search string was supplied in the case; a proposed query is given but was not executed against any external database (offline skill).')
    for p in provided:
        if p.get('ok'):
            zero = [t['term'] for t in p.get('term_stats', []) if t['hits'] == 0]
            if zero:
                notes.append('Query has zero-hit terms on the supplied corpus: ' + ', '.join(zero))
            if p.get('misses_included'):
                notes.append('Query misses included records on the supplied corpus: ' + ', '.join(p['misses_included']))
        else:
            notes.append('Query could not be parsed: ' + str(p.get('error')))
    return {'databases': databases, 'database_declared': bool(databases), 'fields': ['title', 'abstract', 'keywords', 'fulltext'], 'date_range': date_range, 'language': scope.get('language') or [], 'provided_queries': provided, 'proposed_query': proposed, 'derived_terms': derived, 'execution_status': 'not_executed_offline', 'notes': notes}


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
