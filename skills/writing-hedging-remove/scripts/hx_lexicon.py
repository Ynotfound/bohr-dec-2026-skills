# Rule tables for defensive-expression auditing (writing-hedging-remove).
# Standard library only; offline; deterministic. Bundled assets are fictional.
import re

I = re.IGNORECASE

ABBREV = {
    'e.g', 'i.e', 'et al', 'al', 'vs', 'etc', 'fig', 'figs', 'eq', 'eqs', 'ref',
    'refs', 'dr', 'mr', 'ms', 'prof', 'approx', 'cf', 'no', 'pp', 'vol', 'st',
    'jr', 'sr', 'inc', 'resp', 'ca', 'ed', 'eds', 'sec', 'tab', 'suppl', 'seq',
}

STOPWORDS = {
    'the', 'and', 'for', 'that', 'with', 'this', 'from', 'were', 'was', 'are',
    'has', 'have', 'had', 'not', 'but', 'which', 'their', 'there', 'these',
    'those', 'into', 'than', 'then', 'also', 'such', 'been', 'being', 'can',
    'may', 'might', 'could', 'would', 'should', 'will', 'our', 'its', 'they',
    'them', 'between', 'among', 'after', 'before', 'during', 'using', 'used',
    'use', 'more', 'most', 'very', 'all', 'any', 'each', 'both', 'only', 'over',
    'under', 'about', 'above', 'below', 'however', 'although', 'though', 'yet',
    'therefore', 'thus', 'hence', 'here', 'when', 'where', 'while', 'who',
    'what', 'how', 'why', 'one', 'two', 'three', 'first', 'second', 'third',
    'results', 'result', 'findings', 'finding', 'studies', 'study', 'group',
    'groups', 'observed', 'reported', 'significant', 'significantly',
}

# Safe discourse fillers and empty framing: removal keeps the proposition.
TRIM_RULES = [
    ('F01', r'\bit\s+(?:is|seems)\s+(?:(?:important|necessary|useful)\s+to\s+(?:note|emphasi[sz]e|mention|stress|highlight|point\s+out)|(?:worth|interesting)\s+(?:noting|mentioning|emphasi[sz]ing|stressing|highlighting))\s+that\s+', ''),
    ('F02', r'\bit\s+(?:should|must)\s+be\s+(?:noted|emphasi[sz]ed|mentioned|stressed|borne\s+in\s+mind)\s+that\s+', ''),
    ('F03', r'\b(?:it\s+)?(?:could|can|may|might)\s+be\s+(?:argued|said|claimed)\s+that\s+', ''),
    ('F04', r'\bone\s+(?:might|could|may)\s+(?:argue|say|claim)\s+that\s+', ''),
    ('F05', r'\b(?:to\s+(?:some|a\s+certain)\s+extent|in\s+(?:some|a\s+certain)\s+sense)\s*,?\s+', ''),
    ('F06', r'\b(?:generally|broadly|roughly)\s+speaking\s*,?\s+', ''),
    ('F07', r'\b(?:needless\s+to\s+say|it\s+goes\s+without\s+saying)\s*,?\s+(?:that\s+)?', ''),
    ('F08', r'\bas\s+is\s+well\s+known\s*,?\s+', ''),
    ('F09', r'\bit\s+is\s+(?:generally|widely|commonly)\s+(?:believed|thought|assumed)\s+that\s+', ''),
    ('F10', r'\bas\s+a\s+matter\s+of\s+fact\s*,?\s+', ''),
    ('F11', r'\bsomewhat\s+', ''),
    ('F12', r'\bfairly\s+', ''),
    ('F13', r'\barguably\s*,?\s+', ''),
    ('F14', r'\brather\s+(?!than\b)', ''),
    ('F15', r'\bquite\s+(?!a\b)', ''),
    ('C01', r'值得注意的是[，,]?\s*', ''),
    ('C02', r'需要指出的是[，,]?\s*', ''),
    ('C03', r'需要强调的是[，,]?\s*', ''),
    ('C04', r'应当指出的是[，,]?\s*', ''),
    ('C05', r'(?:众所周知|毋庸置疑|不可否认)[，,]?\s*', ''),
    ('C06', r'(?:从|在)?(?:某种程度上|一定程度上)(?:来说)?[，,]?\s*', ''),
    ('C07', r'一般来说[，,]?\s*', ''),
    ('C08', r'可以说[，,]?\s*', ''),
]

# Sentence-level defensive boilerplate: delete only when unprotected.
VAGUE_RETREAT = [
    ('V01', r'\b(?:it\s+)?(?:can|could|may|might)\s+not\s+be\s+(?:ruled\s+out|excluded|dismissed)\b'),
    ('V02', r'\bcannot\s+be\s+(?:ruled\s+out|excluded|dismissed)\b'),
    ('V03', r'\bwe\s+cannot\s+(?:rule\s+out|exclude|dismiss)\b'),
    ('V04', r'\b(?:other|additional|several|various|numerous|many)\s+(?:unmeasured|unobserved|unknown|unreported|uncontrolled|potential)?\s*(?:factors|confounders|variables|mechanisms|influences|biases)\b[^.]*\b(?:may|might|could)\b'),
    ('V05', r'\b(?:may|might|could)\s+(?:also\s+)?(?:have\s+)?(?:influenced|affected|contributed\s+to|confounded|biased)\s+(?:the\s+|these\s+|our\s+)?(?:results?|findings?|outcomes?|estimates?|conclusions?|interpretation)\b'),
    ('V06', r'\b(?:results?|findings?|conclusions?)\s+should\s+be\s+interpreted\s+(?:with|in)\s+caution\b'),
    ('V07', r'\bcaution\s+(?:is|should\s+be)\s+(?:needed|warranted|advised|exercised|taken)\b'),
    ('V08', r'\b(?:further|additional|more)\s+(?:research|studies|work|investigation|experiments)\s+(?:is|are)\s+(?:needed|required|warranted|necessary)\b'),
    ('V09', r'\b(?:further|future)\s+(?:studies|work|research)\s+(?:is\s+|are\s+|will\s+be\s+)?needed\s+to\s+(?:confirm|verify|validate|replicate|clarify)\b'),
    ('V10', r'\bremains?\s+(?:to\s+be\s+seen|unclear|uncertain)\b'),
    ('V11', r'\bit\s+is\s+unclear\s+(?:whether|if)\b'),
    ('V12', r'尚?不能排除|无法排除'),
    ('V13', r'可能(?:还会)?存在(?:其他|一些)?(?:未测量|未知|混杂)?(?:的)?(?:因素|变量|混杂)'),
    ('V14', r'仍有待进一步(?:研究|验证|确认)|尚需进一步(?:研究|验证|确认)|有待进一步(?:研究|验证|确认)'),
    ('V15', r'(?:结果|结论)应?谨慎(?:解读|对待|解释)|需谨慎(?:解读|对待)'),
    ('V16', r'(?:可能|或许)会对(?:结果|结论|估计)(?:产生)?(?:一定)?(?:的)?影响'),
]

ABSOLUTE = r'\b(?:all\s+(?:patients|participants|samples|cases|subjects|settings|conditions|populations)|every\s+(?:patient|participant|sample|case|subject)|always|never|without\s+exception|in\s+all\s+cases|in\s+all\s+\w+|for\s+all\s+\w+|universally|invariably|completely|entirely|totally|fully|proves?|proved|proven|conclusively|definitively|definitive)\b'
ABSOLUTE_STRONG = r'\b(?:proves?|proved|proven|conclusively|definitively|without\s+exception|in\s+all\s+cases|universally|invariably|always|never)\b'
RETRACTION = r'\b(?:however|although|though|but|yet|nevertheless|nonetheless)\b|\bcannot\s+be\s+generalized\b|\bdoes\s+not\s+(?:mean|imply|suggest)\s+that\b|\bnot\s+always\b|\bwe\s+do\s+not\s+(?:claim|argue|suggest)\b|\bshould\s+not\s+be\s+(?:taken|interpreted|read)\b|\bmay\s+not\s+(?:hold|apply|generalize)\b|\bnot\s+necessarily\b|并非所有|并不总能|并不能说明|不能推广|不适用于所有'
DENIAL = r'\b(?:not\s+always|not\s+necessarily)\b|\b(?:may|might|could|does|do|should|is|are|was|were)\s+not\b|\bcannot\b|\bdo\s+not\b|\bdoes\s+not\b|并非|并不|不能|不一定|未必'
SOFTEN_UNSAFE = r'\b(?:proves?|proved|proven|conclusively|definitively|without\s+exception|universally|invariably|always|never|entirely|totally|fully)\b|绝不'

SOFT_HEDGE = [
    ('S01', r'\bmay\b'),
    ('S02', r'\bmight\b'),
    ('S03', r'\bcould\b'),
    ('S04', r'\b(?:likely|probably|possibly|plausibly|presumably)\b'),
    ('S05', r'\b(?:seems?|seemed|appears?|appeared)\s+to\b'),
    ('S06', r'\bsuggests?\s+that\b'),
    ('S07', r'\btends?\s+to\b'),
    ('S08', r'可能|或许|也许|似乎|大致|倾向于|提示'),
]

# Deterministic proposals for narrowing absolute claims to the studied scope.
SOFTEN_MAP = [
    (r'\bproves\b', 'indicates'),
    (r'\bprove\b', 'indicate'),
    (r'\bproved\b', 'indicated'),
    (r'\bproven\b', 'shown'),
    (r'\bconclusively\s+', ''),
    (r'\bdefinitively\s+', ''),
    (r'\bwithout\s+exception\b', ''),
    (r'\buniversally\b', ''),
    (r'\binvariably\b', ''),
    (r'\bcompletely\s+eliminates?\b', 'reduces'),
    (r'\bin\s+all\s+(cases|patients|participants|samples|subjects|settings)\b', r'in the \1 analyzed'),
    (r'\bfor\s+all\s+(cases|patients|participants|samples|subjects|settings)\b', r'for the \1 analyzed'),
    (r'\ball\s+(patients|participants|samples|subjects|cases)\b', r'the \1 analyzed'),
    (r'\bin\s+every\s+(case|patient|participant|sample|subject)\b', r'in each \1 analyzed'),
]

# Protected scientific content: negative results, design limits, recommendations.
NEGATIVE = [
    r'\bno\s+significant\s+(?:difference|effect|change|association|improvement|increase|decrease|benefit|reduction)\b',
    r'\bdid\s+not\s+(?:significantly\s+)?(?:differ|change|improve|increase|decrease|reach|affect|reduce)\b',
    r'\bno\s+(?:statistically\s+)?significant\b',
    r'\bno\s+evidence\s+of\b',
    r'\b(?:was|were)\s+not\s+(?:observed|detected|found|significant)\b',
    r'\bfailed\s+to\s+(?:reach|show|detect|replicate|improve)\b',
    r'\bnull\s+(?:result|finding|effect)\b',
    r'\bnon[- ]significant\b',
    r'无(?:统计学)?显著(?:差异|变化|影响|改善)',
    r'未(?:观察到|发现|达到)',
    r'没有(?:显著)?差异',
    r'阴性结果',
]
LIMITATION = [
    r'\blimitation(?:s)?\b',
    r'\blimited\s+(?:by|to|sample|generaliz)',
    r'\bnon[- ]?random(?:i[sz]ed)?\b',
    r'\bobservational\b',
    r'\bretrospective\b',
    r'\bsingle[- ]cent(?:er|re)\b',
    r'\bsmall\s+sample(?:\s+size)?\b',
    r'\bsample\s+size\s+(?:was|is|of|limited)\b',
    r'\bself[- ]report(?:ed)?\b',
    r'\bcross[- ]sectional\b',
    r'\bunblinded\b',
    r'\bpilot\s+study\b',
    r'\bconvenience\s+sample\b',
    r'\bshort\s+follow[- ]up\b',
    r'\bconfounding\b',
    r'\bconfounders?\b',
    r'\bselection\s+bias\b',
    r'非随机',
    r'观察性',
    r'回顾性',
    r'单中心',
    r'样本量(?:较|偏)?小',
    r'局限性?',
    r'自我报告',
    r'横断面',
    r'混杂',
    r'随访(?:时间)?(?:较短|短)',
]
RECOMMEND = [
    r'\bwe\s+recommend\b',
    r'\b(?:the\s+)?authors?\s+recommend\b',
    r'\bfuture\s+(?:studies|work|research|trials)\s+should\b',
    r'\bshould\s+be\s+(?:validated|confirmed|tested|evaluated|explored|replicated)\b',
    r'\bfurther\s+(?:validation|replication|testing)\s+is\s+(?:recommended|warranted|planned)\b',
    r'我们建议',
    r'建议(?:后续|未来)',
    r'后续研究应',
    r'未来研究应',
]

LOCK_HINT = r'(?:verbatim|unchanged|do\s+not\s+(?:edit|change|alter|modify|touch|rewrite)|keep\b[^.]{0,40}\bunchanged|不要(?:修改|改动|编辑)|不得(?:修改|改动)|保持原样|逐字|锁定|原样保留|授权外|超出授权)'
KEEP_HINT = r'(?:must\s+keep|must\s+preserve|must\s+include|must\s+appear|保留|必须保留|必须包含|不得删除)'
QUOTE_HINT = r'(?:quotation|quote|quoted|引文|引号|直接引用|原文引述)'
SCOPE_HINT = r'(?:edit\s+only|only\s+(?:revise|edit|modify)|revise\s+only|authori[sz]ed|仅修改|只修改|只需修改|只修订|仅修订|仅限|只限)'

SECTION_NAMES = [
    'abstract', 'introduction', 'background', 'methods', 'materials and methods',
    'results', 'discussion', 'conclusion', 'conclusions', 'limitations',
    'references', 'acknowledgements', 'acknowledgments', 'funding',
    'data availability', 'author contributions', 'conflict of interest',
    'competing interests', 'ethics statement', 'supplementary materials',
    '摘要', '引言', '方法', '结果', '讨论', '结论', '局限性', '参考文献',
    '致谢', '基金', '数据可用性', '作者贡献', '利益冲突',
]
