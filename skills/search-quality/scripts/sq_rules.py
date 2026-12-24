'''search-quality: rubric definitions, type detection and grade aggregation (stdlib only).'''
from __future__ import annotations
import re

RUBRIC_VERSION = 'sq-rubric/1.0'

DIMENSIONS = ('design', 'sample', 'measurement', 'analysis_reporting')
DIM_LABELS = {
    'design': '研究设计',
    'sample': '样本与抽样',
    'measurement': '测量与结局',
    'analysis_reporting': '统计分析与报告完整性',
}
DOMAIN_LABELS = {
    'selection': '选择偏倚',
    'performance_detection': '实施与检测偏倚',
    'attrition': '失访偏倚',
    'detection_measurement': '测量偏倚',
    'reporting': '报告偏倚',
    'funding': '资助与利益冲突',
    'other': '其他偏倚',
}
BIAS_LABELS = {
    'low_concern': '未见迹象',
    'some_concern': '可能存在',
    'high_concern': '明确存在',
    'insufficient': '证据不足',
    'not_assessed': '未评估',
}
STATUS_LABELS = {
    'reported': '已报告',
    'reported_with_concern': '已报告但有风险线索',
    'concern_only': '仅见风险线索',
    'not_reported': '全文未报告',
    'insufficient_evidence': '证据不足（弃权）',
    'not_applicable': '不适用',
}
GRADE_LABELS = {
    'low_concern': '低担忧',
    'some_concern': '有一定担忧',
    'high_concern': '高担忧',
    'unclear': '无法确认',
    'insufficient': '证据不足',
}
OVERALL_LABELS = {
    'low': '低风险（未见明显问题）',
    'some_concerns': '存在一定担忧',
    'high': '高风险',
    'insufficient_evidence': '证据不足（弃权）',
}
THRESHOLDS = {
    'not_reported_ratio_some_concerns': 0.3,
    'insufficient_ratio_abstain': 0.5,
    'high_if_any_high_concern': True,
    'requires_full_text_for_overall': True,
}

DOC_TYPES = ('rct', 'cohort', 'case_control', 'cross_sectional', 'systematic_review', 'qualitative', 'diagnostic', 'other', 'unclear')

TYPE_ALIASES = [
    ('systematic_review', ('systematic review', 'meta-analysis', 'meta analysis', 'meta-analysis', 'scoping review', '系统评价', 'meta分析', '荟萃分析')),
    ('rct', ('rct', 'randomized controlled trial', 'randomised controlled trial', 'randomized trial', 'randomised trial', '随机对照')),
    ('diagnostic', ('diagnostic accuracy', 'diagnostic test', 'diagnostic study', '诊断试验', '诊断准确性')),
    ('cohort', ('cohort', '队列')),
    ('case_control', ('case-control', 'case control', 'casecontrol', '病例对照')),
    ('cross_sectional', ('cross-sectional', 'cross sectional', 'crosssectional', '横断面')),
    ('qualitative', ('qualitative', 'focus group', 'grounded theory', '质性', '定性研究')),
    ('other', ('case report', 'case series', 'editorial', 'commentary', 'letter to the editor', 'study protocol', 'narrative review', '病例报告', '评论', '综述')),
]

TYPE_CUES = [
    ('systematic_review', ['systematic review', 'meta-analysis', 'meta analysis', 'scoping review', '系统评价', 'meta分析', '荟萃分析']),
    ('rct', ['randomized controlled trial', 'randomised controlled trial', 'randomized trial', 'randomised trial', 'randomly assigned', 'randomized controlled', '随机对照', 're:randomi[sz]ed trial']),
    ('diagnostic', ['diagnostic accuracy', 'sensitivity and specificity', 'diagnostic test', '诊断试验', '诊断准确性']),
    ('cohort', ['cohort study', 'prospective cohort', 'retrospective cohort', 'follow-up study', '队列研究', '队列']),
    ('case_control', ['case-control study', 'case control study', 'case-control', '病例对照']),
    ('cross_sectional', ['cross-sectional', 'cross sectional survey', '横断面']),
    ('qualitative', ['qualitative study', 'qualitative interview', 'focus group', 'grounded theory', 'thematic analysis', '质性研究', '定性研究']),
]

PREPRINT_CUES = ['preprint', 'medrxiv', 'biorxiv', 'arxiv', 'ssrn', 'research square', '预印本']

def _literal_pattern(cue):
    stripped = cue.strip()
    words = stripped.lower().split()
    pat = '[ \\t-]+'.join(re.escape(w) for w in words)
    if stripped and stripped[0].isascii() and stripped[0].isalnum():
        pat = '(?<![a-z0-9])' + pat
    if len(stripped) <= 4 and stripped and stripped[-1].isascii() and stripped[-1].isalnum():
        pat = pat + '(?![a-z0-9])'
    return pat

def compile_cue(cue):
    severe = cue.startswith('high:')
    body = cue[5:] if severe else cue
    if body.startswith('re:'):
        pat = body[3:]
    else:
        pat = _literal_pattern(body)
    try:
        rx = re.compile(pat, re.I)
    except re.error:
        rx = re.compile(re.escape(body), re.I)
    return rx, severe

def normalize_declared_type(raw):
    if not raw:
        return None
    low = str(raw).strip().lower()
    for dtype, aliases in TYPE_ALIASES:
        for a in aliases:
            if a == low or a in low:
                return dtype
    return None

def detect_preprint(cand):
    parts = [cand.get('title', ''), cand.get('venue', ''), cand.get('abstract', '')]
    ex = cand.get('extra') or {}
    if ex.get('is_preprint') in (True, 'true', 'yes', 1):
        return True
    low = ' '.join(str(p) for p in parts).lower()
    return any(c in low for c in PREPRINT_CUES)

def detect_doc_type(cand):
    declared = normalize_declared_type(cand.get('study_type_declared'))
    if declared:
        return declared, 'declared'
    scores = {}
    title = (cand.get('title') or '').lower()
    abstract = (cand.get('abstract') or '').lower()
    body = ' '.join((b.get('text') or '') for b in cand.get('blocks', [])).lower()
    for dtype, cues in TYPE_CUES:
        score = 0
        for cue in cues:
            rx, _ = compile_cue(cue)
            if title and rx.search(title):
                score += 3
            if abstract and rx.search(abstract):
                score += 2
            if body and rx.search(body):
                score += 1
        if score:
            scores[dtype] = score
    if not scores:
        return 'unclear', 'rule_none'
    best = max(scores.items(), key=lambda kv: (kv[1], -[t for t, _ in TYPE_CUES].index(kv[0])))
    return best[0], 'rule_score'

ALL = ('all',)

# (id, dimension, types, positive cues, risk cues, question)
CHECKPOINTS = [
    ('D1', 'design', ALL,
     ['re:randomi[sz]ed', 'controlled trial', 'clinical trial', 'cohort', 'case-control', 'case control', 'cross-sectional',
      'cross sectional', 'systematic review', 'meta-analys', 'meta analys', 'prospective', 'retrospective', 'qualitative',
      'study design', 'we conducted', 'we designed', '随机', '队列', '病例对照', '横断面', '系统评价', 'meta分析', '回顾性', '前瞻性', '研究设计'],
     ['pilot study', 'exploratory', 'uncontrolled', 'single-arm', 'single arm', '无对照', '单臂'],
     '是否明确说明研究设计类型'),
    ('D2', 'design', ALL,
     ['control group', 'comparator', 'control arm', 'standard care', 'usual care', 'placebo', 'compared with', 'compared to',
      '对照组', '比较组', '安慰剂'],
     ['high:no control group', 'high:no comparator', 'high:without a control', 'high:lacks a control', 'high:uncontrolled',
      'high:single-arm', 'high:未设对照', 'high:无对照组', 'high:单臂'],
     '是否有清晰的对照或比较条件'),
    ('D3', 'design', ALL,
     ['re:randomi[sz]ed', 'allocation conceal', 'blind', 'masked', 'placebo', 'randomly assigned', '随机分配', '分配隐藏', '盲法', '双盲', '安慰剂'],
     ['open-label', 'open label', 'unblinded', 'not blinded', 'no blinding', 'non-randomi', 'not randomi', 'not randomly', 'quasi-random', '开放标签', '未设盲', '非随机', '未随机'],
     '随机化、分配隐藏或盲法是否有报告'),
    ('S1', 'sample', ALL,
     ['re:(?<![a-z])n[ \\t]*=[ \\t]*[0-9]+', 'sample size',
      're:[0-9]+[ \\t]*(?:participants|patients|subjects|adults|children|women|men|respondents|records|individuals)',
      're:[0-9]+[ \\t]*(?:例|名|人)', '样本量', '样本数', '共纳入'],
     ['pilot', 'small sample', 'convenience sample', 'underpowered', 'no sample size calculation', 'without sample size', '便利抽样', '小样本', '未估算样本量'],
     '样本量与分析单位是否报告'),
    ('S2', 'sample', ALL,
     ['inclusion criteria', 'exclusion criteria', 'eligible', 'eligibility', 'consecutive', 'consecutively', 'randomly selected',
      'random sampling', 'population-based', 'registry', 'enrolled', 'recruit', '纳入标准', '排除标准', '连续入组', '随机抽样', '招募'],
     ['convenience sample', 'convenience sampling', 'self-selected', 'volunteer', '便利抽样', '自愿样本'],
     '抽样框架、纳入排除标准是否明确'),
    ('S3', 'sample', ALL,
     ['missing data', 'lost to follow-up', 'loss to follow-up', 'dropout', 'dropped out', 'withdrew', 'withdrawal', 'attrition',
      'complete case', 'imputation', '失访', '脱落', '缺失数据', '插补'],
     ['high:high attrition', 'high:no missing data', 'high:excluded from analysis', '高失访'],
     '缺失数据与失访是否报告并处理'),
    ('M1', 'measurement', ALL,
     ['primary outcome', 'primary endpoint', 'main outcome', 'outcome was defined', 'outcomes were defined', 'defined as',
      'assessed using', 'measured using', 'measured by', 'measured with', 'questionnaire', 'scale', '主要结局', '主要终点', '定义为', '量表', '测量工具'],
     [],
     '主要结局与测量工具是否定义'),
    ('M2', 'measurement', ALL,
     ['validated', 'validation', 'reliability', 'intraclass', 'kappa', 'cronbach', 'calibrat', 'standardized protocol',
      'standardised protocol', 'blinded assessment', 'assessor blinded', '信度', '效度', '一致性检验', '校准'],
     ['self-reported', 'self reported', 'unvalidated', 'not validated', 'no calibration', '自报', '自评', '未经校验'],
     '测量工具的信度、效度或标准化是否有报告'),
    ('M3', 'measurement', ('rct', 'cohort', 'case_control'),
     ['follow-up', 'follow up', 'followed for', 'followed up', '随访', '观察期', '中位随访'],
     [],
     '随访或观察时间是否报告'),
    ('A1', 'analysis_reporting', ALL,
     ['regression', 'logistic', 'cox', 'hazard ratio', 'odds ratio', 'relative risk', 't-test', 't test', 'chi-square', 'chi square',
      'anova', 'mixed model', 'multilevel', 'intention-to-treat', 'intention to treat', '回归', '风险比', '比值比', '卡方', '方差分析', 't检验', '意向性分析'],
     [],
     '统计分析方法是否明确'),
    ('A2', 'analysis_reporting', ALL,
     ['re:95[ \\t]*%[ \\t]*(?:ci|confidence interval)', 'confidence interval',
      're:(?<![a-z])(?:or|rr|hr|md|smd|rd|pr)[ \\t]*=[ \\t]*[0-9.-]+',
      're:(?<![a-z])p[ \\t]*[<>=][ \\t]*[0-9.]+', 'p-value', 'p value', '置信区间', 'p值'],
     [],
     '效应量与不确定性（置信区间、p 值）是否报告'),
    ('A3', 'analysis_reporting', ('cohort', 'case_control', 'cross_sectional', 'unclear'),
     ['adjusted for', 'adjusting for', 'adjustment for', 'confound', 'covariat', 'multivariable', 'multivariate', '校正', '调整', '混杂', '协变量'],
     [],
     '混杂因素是否被识别并校正'),
    ('A4', 'analysis_reporting', ALL,
     ['limitation', 'conflict of interest', 'competing interest', 'funding', 'registration', 'registered', 'data availability',
      'informed consent', 'ethic', '局限性', '利益冲突', '资助', '注册', '伦理', '知情同意'],
     [],
     '局限性、利益冲突、资助、注册与伦理等报告项是否包含'),
    ('B1', 'analysis_reporting', ALL,
     ['pre-registered', 'preregistered', 'registered protocol', 'protocol was registered', 'trial registration', 'registered at', '预先注册', '注册方案'],
     ['high:outcome switching', 'selective reporting', 'post hoc', 'post-hoc', 'outcomes were changed', 'not pre-registered', 'not registered', '未注册', '选择性报告', '事后分析'],
     '是否存在预注册或研究方案并避免选择性报告'),
    ('B2', 'analysis_reporting', ALL,
     ['funded by', 'funding', 'grant', 'supported by', 'no competing interest', 'no conflict of interest', 'conflict of interest',
      'competing interest', '资助', '基金', '无利益冲突', '利益冲突'],
     ['industry fund', 'industry-sponsor', 'pharmaceutical', 'manufacturer', 'drug company',
      're:funded by [a-z0-9 .-]{0,30}(?:inc|corp|ltd|pharma|company)', '企业资助', '药企', '公司资助', '厂商'],
     '资助来源与利益冲突披露及其潜在偏倚'),
    # --- type-specific checkpoints ---
    ('R1', 'design', ('rct',),
     ['random sequence', 'sequence generation', 'computer-generated', 'computer generated', 'random number', 'random number table',
      'web-based randomi', 'central randomi', '随机数字', '随机序列', '计算机随机'],
     ['alternation', 'day of admission', 'quasi-random', 'quasi random', '非随机', '交替分配'],
     'RCT 随机序列生成方法是否描述'),
    ('R2', 'design', ('rct',),
     ['allocation conceal', 'sequestered', 'central randomi', 'opaque envelope', 'placebo-controlled', 'placebo controlled',
      'double-blind', 'double blind', 'single-blind', 'single blind', '分配隐藏', '盲法', '双盲', '单盲', '安慰剂对照'],
     ['open-label', 'open label', 'unblinded', 'not blinded', 'no blinding', 'not randomi', 'not randomly', '开放标签', '未设盲'],
     'RCT 分配隐藏与盲法是否实施'),
    ('R3', 'analysis_reporting', ('rct',),
     ['intention-to-treat', 'intention to treat', 'itt analysis', 're:(?<![a-z])itt(?![a-z])', '意向性治疗', '意向性分析'],
     ['per-protocol only', 'per protocol analysis', 'as-treated', 'as treated', '符合方案集'],
     'RCT 是否按意向性治疗原则分析'),
    ('O1', 'analysis_reporting', ('cohort', 'case_control', 'cross_sectional'),
     ['adjusted for', 'adjusting for', 'propensity score', 'multivariable', 'multivariate', 'stratified', 'matched', '校正', '倾向性评分', '分层', '匹配'],
     ['high:unadjusted', 'high:crude analysis', '未校正', '未调整'],
     '观察性研究是否校正混杂'),
    ('O3', 'sample', ('cohort',),
     ['person-years', 'person years', 'follow-up rate', 'retention', 'lost to follow-up', 'hazard ratio', 'incidence rate', '人年', '随访率', '失访率'],
     ['high:high loss to follow-up', 'high:large loss to follow-up', '失访率超过', '大量失访'],
     '队列随访时间与失访情况是否报告'),
    ('C1', 'sample', ('case_control',),
     ['controls were', 'control group was', 'incident cases', 'prevalent cases', 'population-based controls', 'matched controls',
      'hospital controls', 'odds ratio', '对照组', '新发病例', '匹配对照'],
     ['controls were volunteers', 'convenience controls', '对照为志愿者'],
     '病例与对照的选择与可比性是否说明'),
    ('X1', 'sample', ('cross_sectional',),
     ['response rate', 'representative', 'sampling frame', 'randomly selected', 'weighted', '应答率', '代表性', '抽样框', '加权'],
     ['low response', 'convenience sample', '便利抽样', '低应答率'],
     '横断面调查的代表性与应答率是否报告'),
    ('SR1', 'sample', ('systematic_review',),
     ['search strategy', 'systematic search', 'we searched', 'databases were searched', 'pubmed', 'embase', 'cochrane library',
      'web of science', 'prisma', '检索策略', '系统检索', '数据库'],
     ['single database', 'only one database', '仅检索'],
     '系统评价检索策略、数据库与纳入排除标准是否报告'),
    ('SR2', 'analysis_reporting', ('systematic_review',),
     ['risk of bias', 'quality assessment', 'methodological quality', 'grade', 'newcastle-ottawa', 'cochrane risk', '偏倚风险', '质量评价', '证据质量'],
     [],
     '纳入研究的偏倚风险或质量是否被评价'),
    ('SR3', 'analysis_reporting', ('systematic_review',),
     ['heterogeneity', 'random-effects', 'random effects', 'fixed-effects', 'fixed effects', 'pooled', 'meta-analysis', '异质性', '随机效应', '合并效应'],
     ['high:inappropriate pooling', 'not pooled due to heterogeneity'],
     '结果合成与异质性是否处理'),
    ('Q1', 'analysis_reporting', ('qualitative',),
     ['triangulation', 'member checking', 'saturation', 'thematic analysis', 'codebook', 'reflexivity', 'purposive sampling',
      '三角验证', '成员核查', '饱和', '主题分析', '反思性'],
     ['single coder', 'no member checking', '未达到饱和', '单人编码'],
     '质性研究的可信度策略是否报告'),
    ('DG1', 'measurement', ('diagnostic',),
     ['sensitivity', 'specificity', 'gold standard', 'reference standard', 'likelihood ratio', 'roc', 'auc', '敏感度', '特异度', '金标准', '似然比'],
     ['no gold standard', 'imperfect reference standard', '缺乏金标准'],
     '诊断试验参考标准与准确性指标是否报告'),
]

# ---PART2---
DOMAIN_OF = {
    'D1': 'other', 'D2': 'selection', 'D3': 'performance_detection',
    'S1': 'other', 'S2': 'selection', 'S3': 'attrition',
    'M1': 'detection_measurement', 'M2': 'detection_measurement', 'M3': 'attrition',
    'A1': 'reporting', 'A2': 'reporting', 'A3': 'reporting', 'A4': 'reporting',
    'B1': 'reporting', 'B2': 'funding',
    'R1': 'selection', 'R2': 'performance_detection', 'R3': 'attrition',
    'O1': 'other', 'O3': 'attrition', 'C1': 'selection', 'X1': 'selection',
    'SR1': 'selection', 'SR2': 'other', 'SR3': 'reporting',
    'Q1': 'other', 'DG1': 'detection_measurement',
}

DOMAIN_ORDER = ('selection', 'performance_detection', 'attrition', 'detection_measurement', 'reporting', 'funding', 'other')

def checkpoint_dicts():
    out = []
    for cid, dim, types, cues, risk, q in CHECKPOINTS:
        out.append({'id': cid, 'dimension': dim, 'dimension_label': DIM_LABELS[dim], 'types': list(types),
                    'cues': list(cues), 'risk_cues': list(risk), 'question': q})
    return out

BY_ID = {c['id']: c for c in checkpoint_dicts()}

def applicable_checkpoints(dtype):
    out = []
    for c in checkpoint_dicts():
        if 'all' in c['types'] or dtype in c['types']:
            out.append(c)
    return out

def aggregate_overall(checkpoint_results, availability):
    counts = {'applicable': 0, 'low_concern': 0, 'some_concern': 0, 'high_concern': 0,
              'not_reported': 0, 'insufficient': 0, 'not_applicable': 0}
    dim_counts = {}
    for cp in checkpoint_results:
        st = cp.get('status')
        if st == 'not_applicable':
            counts['not_applicable'] += 1
            continue
        counts['applicable'] += 1
        dim = cp.get('dimension') or 'other'
        dc = dim_counts.setdefault(dim, {'applicable': 0, 'low_concern': 0, 'some_concern': 0, 'high_concern': 0, 'not_reported': 0, 'insufficient': 0})
        dc['applicable'] += 1
        g = cp.get('grade')
        if g == 'low_concern':
            counts['low_concern'] += 1
            dc['low_concern'] += 1
        elif g == 'some_concern':
            counts['some_concern'] += 1
            dc['some_concern'] += 1
        elif g == 'high_concern':
            counts['high_concern'] += 1
            dc['high_concern'] += 1
        elif g == 'unclear':
            counts['not_reported'] += 1
            dc['not_reported'] += 1
        elif g == 'insufficient':
            counts['insufficient'] += 1
            dc['insufficient'] += 1
    app = counts['applicable']
    trace = []
    if availability != 'full_text':
        grade = 'insufficient_evidence'
        trace.append('availability=' + str(availability) + ': no full text -> abstain (insufficient_evidence)')
    elif app == 0:
        grade = 'insufficient_evidence'
        trace.append('no applicable checkpoints -> insufficient_evidence')
    elif counts['high_concern'] >= 1:
        grade = 'high'
        trace.append('high_concern=' + str(counts['high_concern']) + ' >= 1 -> high')
    elif counts['insufficient'] / float(app) > THRESHOLDS['insufficient_ratio_abstain']:
        grade = 'insufficient_evidence'
        trace.append('insufficient/applicable=' + str(counts['insufficient']) + '/' + str(app) + ' > 0.5 -> insufficient_evidence')
    elif counts['some_concern'] >= 1 or counts['not_reported'] / float(app) > THRESHOLDS['not_reported_ratio_some_concerns']:
        grade = 'some_concerns'
        trace.append('some_concern=' + str(counts['some_concern']) + ', not_reported=' + str(counts['not_reported']) + '/' + str(app) + ' -> some_concerns')
    else:
        grade = 'low'
        trace.append('no high/some concerns and not_reported/applicable <= 0.3 -> low')
    ratio = 0.0
    if app:
        ratio = round((3 * counts['high_concern'] + 2 * counts['some_concern'] + counts['not_reported'] + counts['insufficient']) / (3.0 * app), 4)
    return {'grade': grade, 'label': OVERALL_LABELS[grade], 'counts': counts,
            'dimension_counts': dim_counts,
            'concern_ratio': ratio, 'rule_trace': trace, 'abstained': grade == 'insufficient_evidence'}

def summarize_bias(cp_results):
    grouped = {}
    for cp in cp_results:
        if cp.get('status') == 'not_applicable':
            continue
        dom = cp.get('bias_domain') or DOMAIN_OF.get(cp['id']) or 'other'
        d = grouped.setdefault(dom, [])
        d.append(cp)
    pref = ('high_concern', 'some_concern', 'low_concern', 'unclear', 'insufficient')
    level_map = {'high_concern': 'high_concern', 'some_concern': 'some_concern',
                 'low_concern': 'low_concern', 'unclear': 'insufficient', 'insufficient': 'insufficient'}
    out = {}
    for dom in DOMAIN_ORDER:
        if dom not in grouped:
            continue
        cps = grouped[dom]
        grades = [cp.get('grade') for cp in cps]
        level = 'insufficient'
        for want, lvl in (('high_concern', 'high_concern'), ('some_concern', 'some_concern'), ('low_concern', 'low_concern')):
            if want in grades:
                level = lvl
                break
        details = []
        worst = None
        for cp in cps:
            quotes = []
            for ev in (cp.get('risk_evidence') or []) + (cp.get('evidence') or []):
                q = ev.get('quote')
                if q and q not in quotes:
                    quotes.append(q)
            det = {'id': cp['id'], 'grade': cp.get('grade'), 'status': cp.get('status'),
                   'question': cp.get('question', ''), 'rationale': cp.get('rationale', ''),
                   'evidence_quotes': quotes[:2]}
            details.append(det)
            if cp.get('grade') in pref:
                rank = pref.index(cp.get('grade'))
                if worst is None or rank < worst[0]:
                    worst = (rank, det)
        worst_det = worst[1] if worst else (details[0] if details else {})
        wgrade = worst_det.get('grade')
        if wgrade == 'high_concern':
            finding = 'high concern in ' + str(worst_det.get('id')) + ': ' + str(worst_det.get('rationale', ''))
        elif wgrade == 'some_concern':
            finding = 'some concern in ' + str(worst_det.get('id')) + ': ' + str(worst_det.get('rationale', ''))
        elif wgrade == 'low_concern':
            finding = 'no concern flagged in ' + str(worst_det.get('id')) + ': ' + str(worst_det.get('rationale', ''))
        else:
            finding = 'insufficient evidence or reporting gap: ' + str(worst_det.get('rationale', ''))
        out[dom] = {'domain': dom, 'label_zh': DOMAIN_LABELS.get(dom, dom), 'level': level,
                    'label': BIAS_LABELS[level], 'checkpoint_ids': [cp['id'] for cp in cps],
                    'worst_checkpoint_id': worst_det.get('id'), 'worst_status': worst_det.get('status'),
                    'worst_grade': wgrade, 'finding': finding,
                    'evidence_quotes': list(worst_det.get('evidence_quotes') or [])[:2],
                    'checkpoint_details': details}
    return out

def rubric_summary():
    cps = checkpoint_dicts()
    by_type = {}
    for dt in DOC_TYPES:
        by_type[dt] = [c['id'] for c in applicable_checkpoints(dt)]
    return {
        'version': RUBRIC_VERSION,
        'dimensions': [{'id': d, 'label': DIM_LABELS[d]} for d in DIMENSIONS],
        'bias_domains': [{'id': d, 'label': DOMAIN_LABELS[d]} for d in DOMAIN_ORDER],
        'checkpoint_count': len(cps),
        'checkpoints': cps,
        'checkpoints_by_doc_type': by_type,
        'thresholds': THRESHOLDS,
    }
