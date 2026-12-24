'''Bilingual lexicons and text helpers for writing-hedging-prevent (part 1: status, topics, text).'''
import re
import unicodedata


def norm(text):
    if text is None:
        return ''
    s = unicodedata.normalize('NFC', str(text))
    return s.replace('\ufeff', '').replace('\r\n', '\n').replace('\r', '\n')


CJK_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
MARKER_RE = re.compile(r'\[(?:([A-Za-z0-9_-]{1,16}):([A-Za-z])|(C))\]')
TAGLIKE_RE = re.compile(r'\[[A-Za-z0-9_-]{1,16}:[A-Za-z]{1,6}\]')
TAG_ROLE = {'F': 'finding', 'N': 'negative', 'B': 'boundary', 'Q': 'open_question', 'R': 'future', 'C': 'context'}
ROLE_TAG = {'finding': 'F', 'negative': 'N', 'boundary': 'B', 'open_question': 'Q', 'future': 'R', 'context': 'C'}
ROLE_LABEL = {'finding': '已核实发现', 'negative': '阴性结果', 'boundary': '设计边界/真实限制',
              'open_question': '待核实问题', 'future': '未来建议', 'context': '背景/过渡', 'omit': '不写入'}
STATUS_ROLE = {'fact': 'finding', 'negative': 'negative', 'boundary': 'boundary',
               'unverified': 'open_question', 'future': 'future', 'unreported': 'omit', 'ambiguous': 'omit'}
STATUS_LABEL = {'fact': '研究事实', 'negative': '阴性结果', 'boundary': '设计边界/真实限制',
                'unverified': '待核实问题', 'future': '未来建议', 'unreported': '记录未报告', 'ambiguous': '状态不明'}
STATUS_ORDER = ('unreported', 'unverified', 'negative', 'boundary', 'future', 'fact')

STATUS_ALIASES = [
    ('fact', ('fact', 'verified', 'confirmed', 'established', 'observed', 'finding', '已核实', '已确认', '事实', '研究事实', '已观察', '实测', '已核实事实', '确认事实', '已证实')),
    ('negative', ('negative', 'null', 'negative_result', 'no_effect', 'null_result', '阴性', '阴性结果', '无显著', '无显著差异', '未发现显著', '未见显著')),
    ('boundary', ('boundary', 'limitation', 'limit', 'design_boundary', 'scope', 'constraint', '设计边界', '边界', '局限', '限制', '真实限制', '设计局限', '研究局限', '边界条件', '范围限制', '方法局限')),
    ('unverified', ('unverified', 'hypothesis', 'open_question', 'unconfirmed', 'question', 'speculation', 'not_verified', 'not verified', 'not_confirmed', 'not confirmed', 'not_established', 'not established', 'unestablished', 'unproven', '待核实', '待确认', '待核实问题', '待定', '待查', '未验证', '未核实', '未确认', '未证实', '假设', '开放问题', '存疑')),
    ('future', ('future', 'recommendation', 'future_work', 'future_direction', '未来', '未来建议', '建议', '后续', '未来工作', '后续研究', '后续工作', '建议方向')),
    ('unreported', ('unreported', 'not_reported', 'not reported', 'not_recorded', 'not recorded', 'missing', 'not_measured', 'not measured', 'not_collected', 'not collected', '未报告', '未记录', '未测量', '缺失')),
]

STATUS_SOURCES = {
    'unreported': ['未报告', '未记录', '未测量', '未采集', '未收集', '未提供', '没有记录', '缺少数据', '数据缺失',
                   'not reported', 'not recorded', 'not measured', 'not collected', 'not available',
                   'no data (?:on|for|about)', 'missing data', 'unreported', 'not documented'],
    'unverified': ['待核(?:实|查|对)', '待确认', '待验证', '待检验', '未验证', '未经验证', '未确认', '尚不清楚', '尚不明确',
                   '不确定', '未知', '开放问题', '假设', '推测', '猜想', '有待核实', '需核实', '需要核实', '存疑',
                   'open question', 'unverified', 'unconfirmed', 'to be (?:verified|confirmed|checked)',
                   'needs? (?:verification|checking|confirmation)', 'hypothes[ie]s', 'hypothetical', 'speculat',
                   'unknown', 'unclear', 'untested', 'remains? to be', 'may exist', 'it is possible'],
    'negative': ['阴性(?:结果)?', '无显著', '没有显著', '未(?:能)?观察到[^。，；]{0,30}(?:显著|明显)', '未(?:能)?发现[^。，；]{0,30}(?:显著|明显|差异|关联)',
                 '未见(?:明显)?(?:差异|关联)', '无统计学?差异', '不显著', '无差异',
                 '(?:无|没有|未见)[^。，；]{0,15}(?:显著|明显)(?:差异|关联|相关|效果|影响)', '无效', '阴性结果',
                 'no significant', 'not significant', 'non-?significant', 'no (?:statistically )?(?:significant )?(?:difference|association|effect|correlation)',
                 'did not differ', 'failed to', 'negative result', 'null result', 'no evidence of (?:an? )?(?:effect|difference|association)'],
    'boundary': ['设计边界', '边界', '局限性?', '真实限制', '仅(?:限于|包括|纳入|覆盖|针对|来自)', '只(?:限于|包括|纳入|覆盖|针对)',
                 '范围(?:限|仅|为)?', '单中心', '单中心', '小样本', '样本量(?:较?小|有限|为)', '横断面', '回顾性', '观察性',
                 '队列设计', '体外', '短期', '随访(?:时间|期)?(?:较短|有限|仅)', '不(?:能|可)确立因果', '无法(?:确立|推断)因果',
                 '局限', 'limitation', 'limited to', 'boundary', 'single[- ]cent(?:er|re)', 'single site', 'small sample',
                 'restricted to', 'only (?:included|enrolled|measured|assessed|from)', 'cross-?sectional', 'retrospective',
                 'observational', 'in vitro', 'short[- ]term', 'cannot establish', 'not designed to',
                 'scope (?:was|is|limited)', 'design was', '单一城市'],
    'future': ['未来', '后续(?:研究|工作|验证)', '建议', '应(?:当)?进一步', '有待(?:进一步)?', '需要(?:进一步|更多)', '下一步',
               '可考虑', '值得(?:进一步|在)', 'future (?:research|studies|work)', 'further (?:research|studies|study|work|investigation)',
               'recommend', 'should (?:be )?(?:test|verify|explore|examine|conduct|include)', 'next step',
               'follow[- ]up study', 'warrant(?:s|ed)? (?:further|additional)', 'needed to (?:confirm|verify|test|establish)'],
    'fact': ['已核实', '已确认', '已观察', '观察到', '发现', '记录显示', '记录表明', '事实', '证实', '已验证', '实测',
             '显著(?:高于|低于|增加|减少|相关|关联)', 'verified', 'confirmed', 'observed', 'fact', 'established',
             'measured', 'we found', 'showed that', 'was significantly'],
}
STATUS_PATTERN_RES = {k: re.compile('|'.join(v), re.I) for k, v in STATUS_SOURCES.items()}
INLINE_TAG_RE = re.compile(r'[\[（(【]\s*([A-Za-z_\u4e00-\u9fff]{2,12})\s*[\]）)】]')

TOPIC_SOURCES = {
    'confounding': ['混杂', '其他因素', '别的因素', '其他原因', '替代解释', '工作压力', '夜间光照',
                    '未测量', '未控制', '未调整', 'una?measured', 'residual confound', 'confounding',
                    'other factors', 'alternative explanation', 'other variables'],
    'generalizability': ['外推', '推广', '普适', '一般化', '代表性', 'generaliz', 'external validity',
                         'representative', 'broader population'],
    'sample_size': ['样本量', '样本(?:较?小|不足|有限|偏小)', '统计功效', '检验效能', 'sample size',
                    'small sample', 'statistical power', 'underpowered'],
    'design_causal': ['因果', '横断面', '回顾性', '观察性', '时间顺序', '时间先后', '方向性', '反向因果',
                      '随机', '对照', '研究设计', 'causal', 'cross-?sectional', 'observational',
                      'temporal order', 'reverse causation', 'randomi[sz]ed', 'study design'],
    'measurement': ['测量', '自报', '自评', '自测', '问卷', '客观', '主观', '误差', '偏倚', '回忆', 'measurement',
                    'self[- ]report', 'recall bias', 'misclassification', 'questionnaire', 'objective'],
    'duration': ['随访', '时长', '周期', '短期', '长期', 'follow[- ]up', 'long[- ]term', 'short[- ]term', 'duration'],
    'scope': ['范围', '仅限', '仅来自', '只包括', '单一', '单中心', '城市', '社区', '人群', '年龄', '地区',
              '医院', '学校', '门诊', '住院', '抽样', '样本来源', '招募', '机构', '场所',
              'scope', 'restricted', 'single[- ]?cent', 'single[- ]?site', 'single city', 'population', 'age range'],
}
TOPIC_RES = {k: re.compile('|'.join(v), re.I) for k, v in TOPIC_SOURCES.items()}

NO_HEADINGS_RE = re.compile(r'(?:不(?:要|得|能|应|可以)?|禁止|避免|无需|不用)(?:使用|添加|加|附|带|出现|设|设置)?(?:任何)?(?:小标题|分节标题|子标题|小节标题|章节标题)|无小标题|no (?:sub)?headings?', re.I)

DEFECT_RE = re.compile('|'.join([
    '局限', '限制', '不足(?!以)', '缺陷', '短板', '弱点', '偏差', '偏倚', '混杂', '混淆',
    '影响(?:了)?(?:结果|结论|可靠性|准确性|解释)', '可能影响', '不能排除', '无法排除', '未能排除',
    '未能控制', '未控制', '未考虑', '忽略', 'limitation', 'weakness', 'shortcoming', 'flaw', 'caveat',
    'confound', 'bias', 'could have affected', 'may have affected', 'may have influenced',
    'may have contributed', 'cannot rule out', 'cannot exclude', 'failed to account',
    'did not account', 'did not control', 'did not adjust', 'did not measure', 'were not measured',
    'was not measured', 'not measured',
]), re.I)
UNREPORTED_RE = re.compile('|'.join([
    '未报告', '未记录', '未测量', '未收集', '未采集', '没有记录', '未提供', 'not reported', 'not recorded',
    'not measured', 'not collected', 'no data (?:on|for|about)', 'missing data', 'unreported',
]), re.I)


NEG_PREFIX_RE = re.compile(r'(?:^|[^a-z])(?:un|non|not|no|dis)[ _-]?$|[未无非不没]$')


def normalize_status(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return 'fact' if value else 'unverified'
    s = str(value).strip().lower()
    if not s:
        return None
    for status, aliases in STATUS_ALIASES:
        for a in aliases:
            if s == a.lower():
                return status
    for status, aliases in sorted(STATUS_ALIASES, key=lambda kv: kv[0] == 'fact'):
        for a in aliases:
            al = a.lower()
            start = 0
            while True:
                idx = s.find(al, start)
                if idx < 0:
                    break
                if not NEG_PREFIX_RE.search(s[max(0, idx - 6):idx]):
                    return status
                start = idx + 1
    return None


def inline_status(text):
    for m in INLINE_TAG_RE.finditer(text or ''):
        st = normalize_status(m.group(1))
        if st:
            return st, m.group(0)
    return None, None


def strip_inline_tags(text):
    t = norm(text or '')
    out = []
    last = 0
    for m in INLINE_TAG_RE.finditer(t):
        if normalize_status(m.group(1)):
            out.append(t[last:m.start()])
            last = m.end()
    out.append(t[last:])
    s = ''.join(out)
    s = re.sub(r'^[\s:：]+', '', s)
    return re.sub(r'\s{2,}', ' ', s).strip()


def classify_status(text, meta=None):
    meta = meta or {}
    for k in ('source_status', 'status', 'evidence_status', 'verification', '来源状态', '状态', 'verification_status'):
        if k in meta:
            st = normalize_status(meta[k])
            if st:
                return st, 'meta:' + k
    if 'verified' in meta and isinstance(meta['verified'], bool):
        return ('fact' if meta['verified'] else 'unverified'), 'meta:verified'
    st, tag = inline_status(text)
    if st:
        return st, 'inline:' + tag
    for k in ('type', 'kind', 'tag', 'label', 'category', 'role', 'source_type', '来源类型', '条目类型'):
        if k in meta:
            st = normalize_status(meta[k])
            if st:
                return st, 'meta:' + k
    s = str(text or '')
    for status in ('unreported', 'unverified'):
        m = STATUS_PATTERN_RES[status].search(s)
        if m:
            return status, 'text:' + m.group(0)[:20]
    if re.search(r'[?？]\s*$', s.strip()) or re.search(r'是否|会不会|能否|有没有|还是', s):
        return 'unverified', 'text:question-form'
    for status in ('negative', 'boundary', 'future', 'fact'):
        m = STATUS_PATTERN_RES[status].search(s)
        if m:
            return status, 'text:' + m.group(0)[:20]
    for k in ('section', 'section_title', 'group', 'part'):
        if k in meta:
            st = normalize_status(meta[k])
            if st:
                return st, 'meta:' + k
    return 'ambiguous', 'none'


def detect_topics(text):
    t = norm(text or '')
    return sorted(k for k, rx in TOPIC_RES.items() if rx.search(t))


NUM_RE = re.compile(r'(?<![\w.])\d{1,3}(?:,\d{3})*(?:\.\d+)?%?')


def canonical_number(raw):
    s = str(raw).replace(',', '').rstrip('%')
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    s = s.lstrip('0') or '0'
    if s.startswith('.'):
        s = '0' + s
    return s


def extract_numbers(text):
    return sorted(set(canonical_number(m.group(0)) for m in NUM_RE.finditer(str(text or ''))))


CJK_STOP = set('的了在是与和及或等中为对将把被也就都而之其这那有个所')
EN_STOP = set('the a an and or of to in on for with by was were is are that this as at be it its from we our than then also but not no'.split())


def tokenize(text):
    t = norm(text or '').lower()
    out = set()
    for run in re.findall(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+', t):
        if len(run) == 1:
            if run not in CJK_STOP:
                out.add(run)
        for i in range(len(run) - 1):
            pair = run[i:i + 2]
            if pair[0] not in CJK_STOP and pair[1] not in CJK_STOP:
                out.add(pair)
    for w in re.findall(r'[a-z0-9.]+', CJK_RE.sub(' ', t)):
        w = w.strip('.')
        if len(w) >= 2 and w not in EN_STOP:
            out.add(w)
    return out


def split_sentences(text):
    t = norm(text)
    sents = []
    for para in re.split(r'\n\s*\n', t.strip()):
        para = para.strip()
        if not para:
            continue
        lines = [re.sub(r'^\s{0,3}#{1,6}\s*', '', line) for line in para.split('\n')]
        para = ' '.join(lines).strip()
        parts = re.split(r'(?<=[。！？!?])|(?<=[.!?])\s+', para)
        merged = []
        for part in parts:
            p = part.strip()
            if not p:
                continue
            if merged and re.fullmatch(r'(?:\[[^\[\]\n]+\]\s*[。．.，,；;]?\s*)+', p):
                tags = re.findall(r'\[[^\[\]\n]+\]', p)
                merged[-1] = merged[-1] + ' ' + ' '.join(tags)
            else:
                merged.append(p)
        for p in merged:
            markers = []
            unknown = []

            def _sub(m):
                if m.group(3):
                    markers.append(('C', 'context'))
                else:
                    letter = (m.group(2) or '').upper()
                    if letter in TAG_ROLE:
                        markers.append((m.group(1), TAG_ROLE[letter]))
                    else:
                        unknown.append(m.group(0))
                return ''

            clean = MARKER_RE.sub(_sub, p)
            for m in TAGLIKE_RE.finditer(clean):
                if m.group(0) not in unknown:
                    unknown.append(m.group(0))
            for u in unknown:
                clean = clean.replace(u, '')
            clean = re.sub(r'\s{2,}', ' ', clean).strip()
            if clean or markers or unknown:
                sents.append({'raw': p, 'clean': clean, 'markers': markers, 'unknown_tags': unknown})
    return sents


def split_sentences_simple(text):
    return [s['clean'] for s in split_sentences(text) if s['clean']]


HEDGE_PATTERNS = [
    ('caution_generic', 'boilerplate', 'interpreted with caution', r'(?:should|must|needs? to|could|can)\s+be\s+(?:interpreted|viewed|read|taken|considered|treated)\s+(?:with|in|more)\s+(?:some\s+|great\s+|considerable\s+|due\s+)?cautio(?:usly|n)'),
    ('caution_generic', 'boilerplate', 'treated cautiously', r'(?:treated|approached|interpreted)\s+cautiously'),
    ('caution_generic', 'boilerplate', 'caution is warranted', r'caution\s+(?:is|should be|is therefore|is thus)\s+(?:warranted|needed|advised|urged|required)'),
    ('caution_generic', 'boilerplate', 'results viewed with caution', r'(?:results?|findings?|conclusions?|data)\s+(?:should|must)\s+be\s+(?:viewed|interpreted|treated|read)\s+(?:with|in|more)\s+cautio(?:usly|n)'),
    ('caution_generic', 'boilerplate', '谨慎解读', r'(?<![无不非需必])(?:应|应当|需要|需|必须|可以)?(?:谨慎|慎重)(?:地)?(?:解读|看待|解释|对待|理解)'),
    ('caution_generic', 'boilerplate', '需谨慎', r'(?<![无不非])(?:仍需|需要|需|应|应当|应该|必须)(?:更加|保持)?(?:谨慎|慎重)(?:对待|看待|解释|解读|处理)?'),
    ('caution_generic', 'boilerplate', '存在局限性', r'(?:存在|有|具有)(?:一定|一些|若干|诸多|明显|不可避免)?[^。，；]{0,6}?(?:局限|不足|欠缺)(?:性)?'),
    ('caution_generic', 'boilerplate', '难免不足', r'(?:难免|不可避免|难以避免)(?:地)?(?:存在)?(?:一些|一定的)?不足'),
    ('caution_generic', 'boilerplate', 'several limitations', r'(?:several|some|a number of|a few|multiple|various|inherent)\s+(?:inherent\s+)?limitations?\b'),
    ('caution_generic', 'boilerplate', 'as with any study', r'(?:like|as with)\s+(?:all|any|most|every)\s+stud(?:y|ies)'),
    ('caution_generic', 'boilerplate', 'no study is without limitations', r'no\s+study\s+is\s+without\s+limitations?'),
    ('caution_generic', 'boilerplate', 'for reference only', r'仅供[^。；]{0,8}参考|仅供参考'),
    ('future_generic', 'boilerplate', 'further research needed', r'(?:further|additional|more|future)\s+(?:research|studies|study|work|investigation|efforts?)\s+(?:are|is|will be|would be)?\s*(?:needed|required|necessary|warranted|essential|imperative)'),
    ('future_generic', 'boilerplate', 'further research needed to', r'(?:further|additional|future)\s+(?:research|studies|work)\s+(?:is\s+)?(?:needed|required|warranted)\s+to\s+(?:confirm|verify|validate|fully\s+understand|clarify|elucidate)'),
    ('future_generic', 'boilerplate', 'more research needed', r'more\s+(?:research|work|studies)\s+(?:is|are)\s+(?:needed|required|warranted)'),
    ('future_generic', 'boilerplate', '尚需进一步研究', r'(?:尚需|尚待|有待|仍需|还需|需要|期待)(?:未来)?(?:进一步|更多|深入)?的?(?:研究|验证|探索|确认|检验)'),
    ('future_generic', 'boilerplate', '有待进一步验证', r'(?:有待|尚待)(?:进一步|更多|后续)的?(?:验证|确认|研究|探索|检验)'),
    ('future_generic', 'boilerplate', '值得进一步研究', r'值得(?:进一步|深入)(?:研究|探讨|验证|探索)'),
    ('confounding', 'boilerplate', 'confounding', r'(?:unmeasured|residual|potential|possible|other|unknown|hidden)\s+confound(?:ing|ers?|ed)?|\bconfound(?:ing|ers?)\b'),
    ('confounding', 'boilerplate', 'other factors may influence', r'(?:other|additional|unmeasured|unknown|unaccounted)\s+(?:factors|variables|covariates)\s+(?:may|might|could|can)\s+(?:have\s+)?(?:influenced?|affected?|contributed?|explained?|played?)'),
    ('confounding', 'boilerplate', 'cannot rule out', r'(?:cannot|can not|could not|it is not possible to)\s+(?:rule out|exclude|discount|dismiss)|cannot be (?:ruled out|excluded)'),
    ('confounding', 'boilerplate', 'there may be other factors', r'(?:there\s+)?(?:may|might|could)\s+be\s+(?:other|additional|unmeasured|unknown)\s+(?:factors|variables)'),
    ('confounding', 'boilerplate', '不能排除', r'(?:不能|无法|未能|不|难以)(?:完全)?排除'),
    ('confounding', 'boilerplate', '可能受其他因素影响', r'(?:可能|或许|也许)(?:还)?(?:会)?(?:存在|有|受到)(?:其他|别的|未知|未测量|未控制|一些)?(?:因素|变量|混杂因素?|干扰因素?|影响)'),
    ('confounding', 'boilerplate', '可能影响结果', r'(?:可能|或许|也许)(?:会)?(?:影响|干扰|改变)(?:研究)?(?:结果|结论|可靠性|准确性|解释)'),
    ('confounding', 'boilerplate', '混杂', r'混杂(?:因素|偏倚|效应|作用)?|残(?:余|留)混杂'),
    ('confounding', 'boilerplate', '未控制变量', r'(?:未测量|未控制|未能控制|未调整|未考虑|忽略(?:了)?|未纳入)(?:的)?(?:其他)?(?:因素|变量|混杂|协变量)'),
    ('generalizability', 'boilerplate', 'may not be generalizable', r'(?:may|might|could|can)\s+not\s+be\s+(?:generali[sz]ed|generalizable|extrapolated)'),
    ('generalizability', 'boilerplate', 'limited generalizability', r'(?:generali[sz]ability|external validity)[^.]{0,40}(?:limited|is limited|may be limited|questioned|compromised|restricted)'),
    ('generalizability', 'boilerplate', '外推需谨慎', r'(?:外推|推广|普适)(?:性|到其他|至其他)?[^。；]{0,12}(?:谨慎|受限|有限)'),
    ('generalizability', 'boilerplate', '结论外推需谨慎', r'(?:结论|结果)[^。；]{0,10}(?:外推|推广)[^。；]{0,10}(?:谨慎|受限|有限)'),
    ('generalizability', 'boilerplate', '代表性有限', r'(?:代表性|外部效度|外推性|普适性)[^。；]{0,6}(?:有限|不足|受限|较差|较弱)'),
    ('sample_size', 'boilerplate', 'small sample size', r'(?:limited|small|modest|insufficient)\s+sample\s+size|sample\s+size\s+(?:was|is|were)?\s*(?:limited|small|modest|insufficient)'),
    ('sample_size', 'boilerplate', 'underpowered', r'underpowered|low statistical power|limited statistical power|insufficient (?:statistical )?power'),
    ('sample_size', 'boilerplate', '样本量有限', r'样本量(?:较?小|有限|不足|偏小|较少)|样本(?:量)?不足'),
    ('sample_size', 'boilerplate', '统计功效不足', r'(?:统计功效|检验效能|统计效力)(?:不足|有限|较低|偏低)'),
    ('design_causal', 'boilerplate', 'cannot establish causality', r'(?:cannot|can not|could not|unable to|it is not possible to)\s+(?:establish|infer|determine|demonstrate|prove)\s+(?:the\s+)?(?:causal|temporal|causality|time order)'),
    ('design_causal', 'boilerplate', '无法确立因果', r'(?:无法|不能|难以)(?:确立|推断|证明|确定|判断)(?:其)?(?:因果|时间顺序|时间先后|方向性)'),
    ('design_causal', 'boilerplate', 'design limitation', r'(?:study|research|observational|cross-sectional|retrospective)\s+design[^.]{0,30}(?:limit|preclud|cannot|could not|unable)'),
    ('measurement', 'boilerplate', 'measurement bias', r'(?:measurement|recall|reporting|misclassification|information)\s+bias'),
    ('measurement', 'boilerplate', 'self-report limitation', r'(?:self[- ]report(?:ed)?|subjective)\s+(?:measures?|data|outcomes?)[^.]{0,40}(?:bias|error|inaccura|limit|may)'),
    ('measurement', 'boilerplate', '测量误差', r'(?:测量|回忆|自报|信息)(?:误差|偏倚|偏差|不准确)'),
    ('duration', 'boilerplate', 'short follow-up', r'(?:short|limited)\s+(?:follow[- ]up|duration|observation period)'),
    ('duration', 'boilerplate', '随访时间短', r'(?:随访|观察)(?:时间|期)(?:较短|有限|不足)'),
    ('epistemic', 'epistemic', 'may/might/could', r'\b(?:may|might|could|possibly|perhaps|potentially|conceivably|arguably|presumably|probably|likely)\b'),
    ('epistemic', 'epistemic', 'it is possible that', r'\bit\s+(?:is|seems|remains)\s+possible\s+that\b'),
    ('epistemic', 'epistemic', 'seem/appear to', r'\b(?:seems?|seemed|appears?|appeared|tends?|tended)\s+to\b'),
    ('epistemic', 'epistemic', 'to some extent', r'\bto\s+some\s+extent\b|\bsomewhat\b|\bpartly\b'),
    ('epistemic', 'epistemic', '可能/或许', r'(?<![尽不但非])可能|或许|也许|大概|似乎|恐怕|未必|不一定'),
    ('epistemic', 'epistemic', '一定程度上', r'(?:在)?某种?程度上|或多或少'),
]
HEDGE_RES = [(t, k, c, re.compile(rx, re.I)) for t, k, c, rx in HEDGE_PATTERNS]


def find_hedges(text):
    t = norm(text or '')
    spans = []
    for topic, kind, cue, rx in HEDGE_RES:
        for m in rx.finditer(t):
            if m.end() > m.start():
                spans.append({'start': m.start(), 'end': m.end(), 'cue': m.group(0), 'label': cue, 'topic': topic, 'kind': kind})
    spans.sort(key=lambda s: (s['start'], -(s['end'] - s['start']), 0 if s['kind'] == 'boilerplate' else 1))
    picked = []
    last_end = -1
    for s in spans:
        if s['start'] >= last_end:
            picked.append(s)
            last_end = s['end']
    return picked


CAUSAL_RE = re.compile('|'.join([
    '导致', '引起', '造成', '致使', '使得', '证明', '证实了?(?:因果|导致|引起)', '决定了', '促进了',
    '改善了?', '提高了', '降低了', '增强了', '削弱了', '驱动了?',
    r'\b(?:causes?|caused|causing|leads?\s+to|led\s+to|results?\s+in|resulted\s+in|proves?|proved|drives?|drove|promotes?|promoted|improves?|improved|reduces?|reduced|increases?|increased)\b',
]), re.I)
ASSOC_RE = re.compile(r'相关|关联|有关|伴随|一致|平行|associated|correlat|link(?:ed)?\s+to|relationship|relat(?:ed|ion)\s+(?:to|with)', re.I)
OBS_RE = re.compile(r'横断面|观察性|回顾性|队列(?:研究|设计)|病例对照|问卷调查|调查(?:研究|设计)|相关性(?:研究|分析)|现况调查|cross-?sectional|observational|retrospective|cohort|survey|questionnaire|correlational', re.I)
EXP_RE = re.compile(r'随机对照|随机分组|随机分配|随机化|随机双盲|干预(?:试验|研究|组|措施)|实验组|对照组|randomi[sz]ed|controlled trial|intervention(?:al)?|experimental|quasi-experimental|placebo', re.I)
