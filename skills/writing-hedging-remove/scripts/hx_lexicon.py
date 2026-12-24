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
    ('F01', r'\bit\s+(?:is|seems)\s+(?:also\s+)?(?:(?:important|necessary|useful|essential)\s+(?:(?:also\s+)?to\s+(?:note|emphasi[sz]e|mention|stress|highlight|point\s+out)|(?:noting|mentioning|emphasi[sz]ing|stressing|highlighting))|(?:worth|interesting)\s+(?:(?:also\s+)?to\s+(?:note|mention)|(?:noting|mentioning|emphasi[sz]ing|stressing|highlighting)))\b(?:\s*,\s*(?:however|nevertheless|nonetheless)\s*,)?\s+that\s+', ''),
    ('F02', r'\bit\s+(?:should|must|may)\s+(?:also\s+)?be\s+(?:noted|emphasi[sz]ed|mentioned|stressed|pointed\s+out|borne\s+in\s+mind|kept\s+in\s+mind)\b(?:\s*,\s*(?:however|nevertheless|nonetheless)\s*,)?\s+that\s+', ''),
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
    ('C09', r'不难(?:看出|发现|注意到)[，,]?\s*', ''),
    ('C10', r'(?:客观|公允)(?:地)?(?:说|讲)[，,]?\s*', ''),
    ('F16', r'(?:,\s*)?\b(?:to\s+(?:the\s+best\s+of\s+)?our\s+knowledge|as\s+far\s+as\s+we\s+know)\b\s*,?\s*', ''),
    ('F17', r'^\s*(?:please\s+note|note)\s+that\s+', ''),
    ('F18', r'\bwe\s+(?:would\s+like|wish)\s+to\s+(?:note|mention|emphasi[sz]e|stress|point\s+out)\s+that\s+', ''),
    ('C11', r'(?:需要|必须|应当|应该)(?:说明|补充说明)的是?[，,]?\s*', ''),
    ('F19', r'\b(?:the\s+)?readers?\s+should\s+(?:bear|keep)\s+in\s+mind\s+that\s+', ''),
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
    ('V17', r'\b(?:results?|findings?|conclusions?|estimates?|data)\s+should\s+be\s+(?:viewed|considered|read|treated|approached)\s+(?:with|in)\s+caution\b'),
    ('V18', r'\b(?:interpreted|viewed|considered|read)\s+(?:cautiously|conservatively)\b'),
    ('V19', r'\b(?:unmeasured|residual|unknown|uncontrolled)\s+(?:confounding|confounders?)\b[^.]*\b(?:may|might|could)\b'),
    ('V20', r'\bit\s+is\s+(?:possible|plausible|conceivable)\s+that\b[^.]{0,120}\b(?:influenced|affected|confounded|biased|explained?|accounted?|driven)\b'),
    ('V21', r'\bcaution\s+should\s+be\s+(?:taken|exercised|used)\s+(?:when|in)\s+(?:interpreting|reading|generalizing)\b'),
    ('V22', r'\bthe\s+(?:present\s+|current\s+)?(?:findings?|results?)\s+(?:are|remain)\s+(?:preliminary|exploratory)\b[^.]*\b(?:should|cannot|caution|confirm)'),
    ('V23', r'尚需(?:开展)?(?:更多|进一步)(?:的)?(?:研究|试验|验证)'),
    ('V24', r'仍(?:需|需要|有待)(?:进一步)?(?:明确|探讨|验证|确认|研究)'),
    ('V25', r'可能(?:会)?受到(?:其他|一些)?(?:未(?:测量|报告)|未知|混杂)?(?:因素|变量|混杂)(?:的)?影响'),
]

ABSOLUTE = r'\b(?:all\s+(?:patients|participants|samples|cases|subjects|settings|conditions|populations|contexts|groups|clinics|hospitals|centers|centres|sites)|every\s+(?:patient|participant|sample|case|subject|setting|condition|population|context|group|clinic|hospital|center|centre|site)|always|never|without\s+exception|in\s+all\s+cases|in\s+all\s+\w+|for\s+all\s+\w+|universally|invariably|completely|entirely|totally|fully|proves?|proved|proven|conclusively|definitively|definitive)\b'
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
    ('S09', r'\bpotentially\b'),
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
    (r'\bin\s+all\s+(cases|patients|participants|samples|subjects|settings|conditions|populations|contexts|groups|clinics|hospitals|centers|centres|sites)\b', r'in the \1 analyzed'),
    (r'\bfor\s+all\s+(cases|patients|participants|samples|subjects|settings|conditions|populations|contexts|groups|clinics|hospitals|centers|centres|sites)\b', r'for the \1 analyzed'),
    (r'\ball\s+(patients|participants|samples|subjects|cases|settings|conditions|populations|contexts|groups|clinics|hospitals|centers|centres|sites)\b', r'the \1 analyzed'),
    (r'\bin\s+every\s+(case|patient|participant|sample|subject|setting|condition|population|context|group|clinic|hospital|center|centre|site)\b', r'in each \1 analyzed'),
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
    r'\bcomparable\s+(?:between|across)\b',
    r'\bsimilar\s+(?:between|across)\b',
    r'\babsence\s+of\s+(?:a\s+)?(?:significant\s+)?(?:effect|difference|association|benefit)\b',
    r'\bnot\s+(?:statistically\s+)?significant\b',
    r'无(?:统计学)?显著差异',
    r'未见(?:明显|显著)?差异',
    r'差异无统计学意义',
    r'\b(?:was|were)\s+similar\s+(?:in|between|across)\b',
    r'\bno\s+(?:meaningful|clinically\s+meaningful)\s+(?:difference|benefit|effect)\b',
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
    r'\bconfounding\s+(?:is|remains|was|may\s+be|as)\s+(?:a\s+)?(?:limitation|concern|unavoidable|present|possible\s+limitation)',
    r'\blimited\s+by\s+(?:residual\s+|potential\s+|unmeasured\s+)?confounding\b',
    r'\bconfounding\s+by\s+indication\b',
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
    r'\bgeneraliz\w*\s+(?:is|are|was|were|may\s+be|might\s+be)\s+(?:limited|restricted)\b',
    r'\blimits?\s+(?:the\s+)?generaliz\w*',
    r'\blimited\s+generaliz\w*',
    r'\bexternal\s+validity\b',
    r'\bsingle[- ](?:center|centre|hospital|clinic|site|institution)\b',
    r'\bone\s+(?:center|centre|hospital|clinic|site|institution)\b',
    r'\bsmall\s+(?:sample|number\s+of\s+(?:participants|patients|subjects)|cohort)\b',
    r'\b(?:underpowered|not\s+powered)\b',
    r'\bpost\s+hoc\b',
    r'\bonly\s+\d+\s+(?:patients|participants|subjects|adults|children)\b',
    r'\bno\s+control\s+group\b',
    r'\bshort[- ]term\s+follow[- ]up\b',
    r'不能推广|外部效度|单家医院|单中心医院|仅纳入|选择偏倚|信息偏倚|局限在于',
    r'\bsingle[- ](?:arm|group|cohort)\b',
    r'\bopen[- ]label\b',
    r'\bexploratory\s+(?:study|analysis|design|nature)\b',
    r'\bfeasibility\s+(?:study|trial)\b',
    r'\bproof[- ]of[- ]concept\b',
    r'单臂|开放标签|探索性(?:研究|分析)',
    r'\bhypothesis[- ]generating\b',
    r'\b(?:study|analysis|design|trial)\s+(?:was|is|were)\s+exploratory\b',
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
    r'\bfuture\s+(?:studies|work|research|trials|investigations?)\b[^.]{0,60}\bshould\b',
    r'\bwe\s+(?:recommend|suggest)\b',
    r'\b(?:should|need\s+to)\s+be\s+(?:confirmed|validated|replicated|tested|evaluated|examined|explored)\s+in\s+(?:larger|prospective|randomi[sz]ed|multicent(?:er|re)|well[- ]powered)',
    r'未来(?:研究|工作|试验)(?:应|应当|需要|可)',
    r'后续(?:研究|工作|试验)(?:应|应当|需要|可)',
    r'建议(?:开展|进行|采用|扩大)',
    r'建议进一步',
    r'\b(?:larger|bigger|longer|prospective|randomi[sz]ed|multicent(?:er|re))\s+(?:trials?|studies|cohorts?|follow[- ]up)\s+(?:is|are)\s+(?:warranted|needed|recommended|required|advisable)\b',
    r'未来(?:应|需要)(?:开展|进行)',
]

LOCK_HINT = r'(?:verbatim|unchanged|as[- ]is|as\s+written|intact|do\s+not\s+(?:edit|change|alter|modify|touch|rewrite)|keep\b[^.]{0,40}\b(?:unchanged|verbatim|intact|as[- ]is|as\s+written)|leave\b[^.]{0,40}\b(?:unchanged|verbatim|intact|as[- ]is)|不要(?:修改|改动|编辑)|不得(?:修改|改动|编辑)|保持原样|保持不变|保留不变|原封不动|逐字|锁定|原样保留|授权外|超出授权)'
KEEP_HINT = r'(?:must\s+keep|must\s+preserve|must\s+include|must\s+appear|保留|必须保留|必须包含|不得删除)'
QUOTE_HINT = r'(?:quotation|quote|quoted|引文|引号|直接引用|原文引述)'
SCOPE_HINT = r'(?:edit\s+only|only\s+(?:revise|edit|modify|change|rewrite)\b|only\s+(?:the\s+)?(?:discussion|results?|methods?|conclusions?|abstract|introduction|limitations?)\b|(?:revise|edit|modify|change|rewrite)\b[^.;]{0,40}\bonly\b|revise\s+only|limit\s+(?:changes|edits|revisions|modifications)\s+to|authori[sz]ed|only\s+within\b|仅修改|只修改|只需修改|只修订|仅修订|仅限|只限|限于|只(?:处理|编辑|改动))'
OUTSIDE_HINT = r'\b(?:outside|except(?:\s+for)?|other\s+than|besides|beyond)\b'
OUTSIDE_ZH = r'除了?([^，。;；]{0,24}?)(?:之外|以外|外)'

SECTION_NAMES = [
    'abstract', 'introduction', 'background', 'method', 'methods', 'materials and methods',
    'results', 'discussion', 'conclusion', 'conclusions', 'limitations',
    'references', 'acknowledgements', 'acknowledgments', 'funding',
    'data availability', 'author contributions', 'conflict of interest',
    'competing interests', 'ethics statement', 'supplementary materials',
    'supplementary material', 'statistical analysis', 'appendix', 'figure legends',
    '摘要', '引言', '背景', '方法', '方法学', '结果', '讨论', '结论', '局限性', '参考文献',
    '致谢', '基金', '数据可用性', '作者贡献', '利益冲突', '统计方法', '统计分析', '附录',
]

# Canonical English section key -> alternative keys (other language / plural forms) found in drafts.
SECTION_ALIASES = {
    'abstract': ('摘要', '摘要部分'),
    'introduction': ('引言', '背景', 'background'),
    'background': ('引言', '背景', 'introduction'),
    'method': ('方法', 'methods', '方法学', '研究方法'),
    'methods': ('方法', 'method', '方法学', '研究方法', 'materials and methods'),
    'materials and methods': ('方法', 'methods', '材料与方法'),
    'results': ('结果', '结果部分'),
    'discussion': ('讨论', '讨论部分'),
    'conclusion': ('结论', 'conclusions'),
    'conclusions': ('结论', 'conclusion'),
    'limitations': ('局限性', '局限'),
    'references': ('参考文献',),
    'acknowledgements': ('致谢', 'acknowledgments'),
    'acknowledgments': ('致谢', 'acknowledgements'),
    'funding': ('基金', '基金资助'),
    'data availability': ('数据可用性',),
    'author contributions': ('作者贡献',),
    'conflict of interest': ('利益冲突',),
    'statistical analysis': ('统计方法', '统计分析'),
    'supplementary material': ('附录', 'supplementary materials', '附录材料'),
    'supplementary materials': ('附录', 'supplementary material'),
    'appendix': ('附录',),
}
