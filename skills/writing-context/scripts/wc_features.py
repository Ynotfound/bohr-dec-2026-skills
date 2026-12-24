"""Feature catalog and deterministic detector: AI-style surface forms vs protected academic functions.

A hit is only a signal. Nothing here decides 应修改/应保留; the worksheet lens and the
editor (LLM) decision procedure do. Patterns are bilingual (Chinese + English).
"""
from __future__ import annotations
import re


def _rx(items):
    return [re.compile(p, re.IGNORECASE) for p in items]


AI_FEATURES = [
    {"key": "F1_degree", "label": "比较/程度拔高", "patterns": _rx([
        r'至关重要|尤为关键|极其重要|极为重要|具有重要意义|意义重大|举足轻重',
        r'日益(?:受到)?(?:关注|重视|增多|凸显)',
        r'不仅[^。；\n]{0,30}(?:而且|还|也|更)',
        r'play(?:s|ed)?\s+a\s+(?:vital|crucial|key|pivotal|critical)\s+role',
        r'not\s+only[^.;\n]{0,50}\bbut\s+also\b',
        r'极大地|大幅度',
        r'显著地?(?:提高|提升|改善|增强|促进|推动|降低|减少|高于|低于)',
        r'\b(?:remarkably|pivotal|crucial|paramount)\b',
        r'significantly\s+(?:improve[sd]?|enhance[sd]?|increase[sd]?|boost(?:s|ed)?)',
        r'significantly\s+(?:higher|lower|greater|smaller|larger)\b',
    ])},
    {"key": "F2_enum", "label": "编号/序数结构", "patterns": _rx([
        r'首先[^。\n]{0,100}?(?:其次|然后|再次|最后)',
        r'第一[，,、.．][^。\n]{0,60}?第二',
        r'一是[^。\n]{0,60}?二是',
        r'一方面[^。\n]{0,60}?另一方面',
        r'其一[^。\n]{0,50}?其二',
        r'第[一二三四五]步',
        r'[①②③④⑤]',
        r'[（(][一二三四五1-5][）)]',
        r'\bfirst(?:ly)?\b[^.\n]{0,140}?\bsecond(?:ly)?\b',
        r'\bfirst\b[^.\n]{0,140}?\bfinally\b',
    ])},
    {"key": "F3_emphasis", "label": "强调与断言", "patterns": _rx([
        r'值得注意的是|需要指出的是|需要强调的是|值得一提的是|尤其值得(?:注意|一提)',
        r'不容忽视|不可忽视',
        r'显而易见|众所周知|毫无疑问|毋庸置疑|不言而喻',
        r'深刻地|有力地',
        r'it\s+is\s+worth\s+noting|it\s+is\s+important\s+to\s+note|\bundoubtedly\b|\bobviously\b',
        r'\bclearly\s+(?:demonstrate[sd]?|show[sd]?|indicate[sd]?)\b',
    ])},
    {"key": "F4_wrap", "label": "总结包装", "patterns": _rx([
        r'综上所述|总而言之|总的来说|总体而言|概括而言|综合来看|由此可见',
        r'in\s+conclusion|to\s+sum\s+up|taken\s+together|\bcollectively\b|(?<![a-z])overall,',
    ])},
    {"key": "F5_transition", "label": "空泛过渡连接", "patterns": _rx([
        r'与此同时|除此之外|不仅如此|在此基础上|进一步地',
        r'此外(?=[，,])|另外(?=[，,])',
        r'\bmoreover\b|\bfurthermore\b|\bin\s+addition\b|\badditionally\b|\bon\s+this\s+basis\b',
    ])},
    {"key": "F6_hedge", "label": "模糊限制", "patterns": _rx([
        r'可能|或许|也许|大概|似乎|一定程度上|在一定程度上|相对而言',
        r'初步(?:表明|提示|显示)',
        r'\bmay\b|\bmight\b|\bcould\b|\bpossibly\b|\bpotentially\b|\bto\s+some\s+extent\b|\bsuggests?\b|\bappears?\s+to\b',
    ])},
    {"key": "F7_causal", "label": "因果推断", "patterns": _rx([
        r'因此|因而|从而|由此(?:推断|可知)|导致|致使|促使|使得|由于',
        r'\btherefore\b|\bthus\b|\bconsequently\b|\bleads?\s+to\b|\bled\s+to\b',
        r'\bresults?\s+in\b|\bresulted\s+in\b|\bdue\s+to\b|\bowing\s+to\b|\bdriven\s+by\b',
    ])},
    {"key": "F8_claim", "label": "结论/价值断言", "patterns": _rx([
        r'必须|应当|应该|亟需|迫切需要|势在必行|具有重要(?:意义|价值)|发挥重要作用',
        r'应(?:优先|进一步|加强|推广|限制|控制|将|把|避免|重视)',
        r'\bmust\b|\bshould\b|\bneed\s+to\b|\bit\s+is\s+(?:essential|imperative)\b|\bimportant\s+role\b',
    ])},
]

PROTECT_FEATURES = [
    {"key": "P1_definition", "label": "正式定义/命名", "strength": "strong", "patterns": _rx([
        r'是指|指的是|定义为|被称为|称为|简称|记作|命名为|可定义为|所谓[^。\n]{0,20}是指',
        r'\brefers?\s+to\b|\bis\s+defined\s+as\b|\bis\s+termed\b|\bwe\s+define\b|\bdenotes\b',
    ])},
    {"key": "P2_method_order", "label": "方法步骤/顺序", "strength": "strong", "patterns": _rx([
        r'首先[^。\n]{0,100}?(?:然后|随后|接着|再|最后)',
        r'第[一二三四五]步|依次(?:进行|完成|执行|测定|处理|筛选|提取)',
        r'按(?:以下|如下)?(?:顺序|步骤)|按预设标准|先[^。\n]{0,40}?再[^。\n]{0,40}?(?:最后|然后)',
        r'\bstep\s*\d\b|\bsubsequently\b|\bsequentially\b|\bin\s+the\s+following\s+order\b',
        r'\bfirst\b[^.\n]{0,100}?\b(?:then|next|finally)\b',
    ])},
    {"key": "P3_condition_scope", "label": "条件/适用边界", "strength": "strong", "patterns": _rx([
        r'在[^。，\n]{0,25}(?:条件|情况|范围|背景|情景)下|在未[^。\n]{0,25}(?:前|之前)',
        r'限于|仅针对[^。，,\n]{0,15}(?:人群|患者|群体|对象|样本|地区|物种|机构)',
        r'仅(?:适用于?|限于|对|当|在|纳入|包括|选取|选择|针对|用于|作为|供)|只(?:适用于?|有在|在|对|纳入|包括)',
        r'适用于|对于[^。\n]{0,25}(?:患者|人群|样本|地区|物种|个体|机构|参与者|学生|老年人|儿童)',
        r'(?<![应相恰])当[^。\n，]{0,20}时|若[^。\n]{0,15}则',
        r'\bunless\b|\bonly\s+(?:if|when|for|in|among|applies)\b|\bin\s+patients\s+with\b',
        r'\bonly\s+(?:[a-z]+\s+){0,4}(?:were|was)\s+(?:included|retained|analy[sz]ed|selected|considered|used)\b',
        r'\bunder\s+[^.,\n]{0,25}conditions\b|\bwithin\s+the\s+scope\b',
    ])},
    {"key": "P4_negation_contrast", "label": "否定/对照范围", "strength": "strong", "patterns": _rx([
        r'并非|而非|而不是|不是[^。\n]{0,30}而是|不等同于|不宜|不能排除|不排除',
        r'不能(?:证明|推断|说明|代替|视为|直接)|无法(?:证明|推断|判断|确定|区分)|并未(?:发现|显示|观察到|证实)|尚未|并不(?:意味着|代表|支持|等同于)|无显著',
        r'\brather\s+than\b|\binstead\s+of\b|\bdoes\s+not\b|\bdo\s+not\b|\bcannot\b|\bfailed\s+to\b',
        r'\bno\s+significant\b|\bnot\b[^.\n]{0,20}\bbut\b',
        r'不应将|不应(?:被)?(?:视为|等同于|解读|简单|直接|据此|归因)|不得将|不能将|不能把|不能简单|不能据此|难以(?:证明|推断|说明|确定|区分|归因)|无法据此|不必然',
        r'\bnot\s+necessarily\b|\bshould\s+not\s+be\s+(?:interpreted|taken|seen)\b|\bmay\s+not\s+(?:be|reflect|indicate)\b',
    ])},
    {"key": "P5_evidence_limit", "label": "证据/外推边界", "strength": "strong", "patterns": _rx([
        r'本研究|本综述|本文[^。\n]{0,12}(?:仅|只|提示|表明|发现|认为|聚焦|纳入)',
        r'样本量|横断面|观察性研究|相关性分析|仅提示|仅表明|仅显示|仅纳入|关联性',
        r'不能(?:证明|推断|外推|推广|说明)|不足以|有待(?:进一步)?(?:验证|研究|证实|检验)|尚需|外部效度|可推广性|局限性?|谨慎(?:解读|对待)|因果关系',
        r'\bcross-sectional\b|\bobservational\b|\blimitations?\b|\bcaveats?\b|\bcorrelat(?:ion|ional)\b',
        r'\bcannot\s+(?:establish|infer|prove|generalize)\b|\bshould\s+be\s+interpreted\b|\bsmall\s+sample\b',
        r'\bfurther\s+(?:research|studies|work)\s+(?:is|are)\s+needed\b|\bgenerali[sz]ability\b',
        r'不能(?:据此)?(?:外推|推广|得出因果|作出因果|推断因果)|相关性不等于因果|相关不等于因果|不等于(?:因果|证明)|仅(?:供|作)参考',
        r'\bonly\s+(?:associated|correlated)\b|\bnot\s+causal\b|\bdoes\s+not\s+imply\s+causation\b',
    ])},
    {"key": "P6_conclusion_limit", "label": "结论强度限定", "strength": "strong", "patterns": _rx([
        r'提示|暗示',
        r'表明[^。\n]{0,20}(?:可能|相关|关联)',
        r'与[^。\n]{0,20}(?:一致|吻合|相符|并不矛盾)|支持[^。\n]{0,15}(?:假说|假设|观点|解释|结论)',
        r'尚不明确|仍不清楚|尚不能|有待|不确定性',
        r'\bconsistent\s+with\b|\bsuggests?\s+that\b|\bsupports?\s+the\s+(?:view|hypothesis|notion)\b',
        r'\bremains?\s+(?:unclear|uncertain|unknown)\b|\binconclusive\b',
    ])},
    {"key": "P7_measure_corroboration", "label": "测量互证", "strength": "strong", "patterns": _rx([
        r'(?:独立|另一|另一项|多种|多种方法|外部|重复)[^。\n]{0,15}(?:测量|数据|结果|方法|评估|验证)[^。\n]{0,20}(?:一致|吻合|相符|互证)',
        r'相互(?:印证|验证)|交叉验证|多种(?:测量|数据源|方法)|独立(?:测量|验证|评估|数据)|三角(?:互证|验证)',
        r'\bconverge(?:nt)?\b|\bcorroborat(?:e|ed|ion)\b|\bconsisten(?:t|cy)\s+(?:with|across)\b',
        r'\bcross-validat(?:e|ed|ion)\b|\btriangulat(?:e|ed|ion)\b|\bindependently\s+(?:measured|assessed|validated)\b',
    ])},
    {"key": "P8_theory_framework", "label": "理论/概念框架", "strength": "strong", "patterns": _rx([
        r'理论框架|概念框架|分析框架|理论视角|分析视角|基于[^。\n]{0,15}理论|操作化定义|核心概念',
        r'(?:依据|借助|运用|采用|以)[^。\n]{0,20}理论|理论(?:基础|指导|依据|框架|视角|脉络|资源|传统|命题)|概念(?:界定|操作化|框架)',
        r'\btheoretical\s+framework\b|\bconceptual\s+framework\b|\banalytical\s+framework\b',
        r'\btheoretical\s+lens\b|\boperationali[sz]ation\b',
    ])},
    {"key": "P9_proposition", "label": "研究命题/论证结构", "strength": "strong", "patterns": _rx([
        r'本文[^。\n]{0,10}(?:提出|主张|认为|论证|试图|关注)|核心命题|研究问题|研究假设|旨在|本研究的?目的',
        r'\bwe\s+argue\b|\bthis\s+(?:paper|study|article)\s+(?:argues|proposes|examines|asks)\b',
        r'\bresearch\s+question\b|\bcentral\s+(?:claim|proposition)\b|\bhypothes[ie]s\b',
    ])},
    {"key": "P10_ethical_normative", "label": "伦理/价值边界", "strength": "strong", "patterns": _rx([
        r'伦理(?:审查|边界|原则|风险|考量|委员会)|知情同意|隐私保护|匿名化?|保密|不伤害|知情权|价值立场|规范性|公平(?:性)?|底线|不可接受',
        r'伦理(?:上|层面|维度|争议|困境|责任|义务)|价值(?:表述|判断|中立|取向)|规范(?:性|边界|要求|判断|意义)|道义|尊严|公正',
        r'\bethics?\b|\bethical\b|\binformed\s+consent\b|\bprivacy\b|\bconfidential\b|\bnormative\b|\bequity\b|\bought\s+to\b',
    ])},
    {"key": "P13_statistical_significance", "label": "统计学显著表述", "strength": "strong", "patterns": _rx([
        r'显著(?:性)?(?:高于|低于|提高|提升|改善|增强|降低|减少|增加|差异|相关)[^。\n]{0,20}[（(]?\s*[Pp]\s*[<＜=＝≤]',
        r'[Pp]\s*[<＜=＝≤]\s*0?\.\d+|统计学显著|差异有统计学意义',
        r'\bstatistically\s+significant\b|\bp\s*[<=]\s*0?\.\d+',
    ])},
    {"key": "P11_sorting_comparison", "label": "排序/比较基线", "strength": "weak", "patterns": _rx([
        r'与[^。\n]{0,20}相比|相较(?:于|之下)|相比之下|高于|低于|多于|少于|第一(?:组|类|阶段|级)',
        r'\bcompared\s+(?:with|to)\b|\brelative\s+to\b|\bhigher\s+than\b|\blower\s+than\b',
    ])},
    {"key": "P12_result_interpret", "label": "结果陈述/解释", "strength": "weak", "patterns": _rx([
        r'结果(?:表明|显示)|数据(?:表明|显示)|研究(?:发现|表明)|结果显示',
        r'表明[^。\n]{0,20}(?:存在|相关|关联|差异|趋势)',
        r'\bresults?\s+(?:show|indicate|suggest)\b|\bfindings?\s+(?:show|indicate|suggest)\b|\bdata\s+(?:show|indicate)\b',
    ])},
]

ALL_FEATURES = AI_FEATURES + PROTECT_FEATURES
FEATURE_BY_KEY = {f["key"]: f for f in ALL_FEATURES}
STRONG_KEYS = {f["key"] for f in PROTECT_FEATURES if f["strength"] == "strong"}
WEAK_KEYS = {f["key"] for f in PROTECT_FEATURES if f["strength"] == "weak"}
AI_KEYS = {f["key"] for f in AI_FEATURES}
PACKAGING_KEYS = {"F3_emphasis", "F4_wrap", "F5_transition"}

TRIGGER_ALIASES = {
    "F1_degree": ["比较", "程度", "拔高", "夸张", "程度副词", "degree", "comparison", "superlative"],
    "F2_enum": ["编号", "序数", "枚举", "列举", "首先", "第一", "enumeration", "numbered", "ordinal"],
    "F3_emphasis": ["强调", "断言", "emphasi", "emphas", "值得注意"],
    "F4_wrap": ["总结", "收束", "wrap", "summary", "conclusion", "综上所述"],
    "F5_transition": ["过渡", "连接", "衔接", "transition", "connector", "此外"],
    "F6_hedge": ["模糊", "缓和", "hedge", "hedging"],
    "F7_causal": ["因果", "推断", "causal", "causation"],
    "F8_claim": ["价值", "规范", "处方", "claim", "prescription", "should"],
}


def detect(text):
    """Return all feature hits in text, sorted by start offset; drop hits contained in a larger hit of the same key."""
    raw = []
    for feat in ALL_FEATURES:
        kind = "ai_form" if feat["key"] in AI_KEYS else "protected"
        for rx in feat["patterns"]:
            for m in rx.finditer(text or ""):
                if m.end() <= m.start():
                    continue
                raw.append({"key": feat["key"], "label": feat["label"], "kind": kind,
                            "strength": feat.get("strength", ""), "start": m.start(), "end": m.end(),
                            "match": m.group(0)})
    raw.sort(key=lambda h: (h["start"], -(h["end"] - h["start"]), h["key"]))
    kept = []
    for h in raw:
        if any(k["key"] == h["key"] and k["start"] <= h["start"] and h["end"] <= k["end"] for k in kept):
            continue
        kept.append(h)
    return kept


def overlaps(hit, start, end):
    return hit["start"] < end and start < hit["end"]


def match_trigger(trigger, text, hits):
    """Check whether a script-supplied trigger is reproduced in the anchor context."""
    trigger = (trigger or "").strip()
    if not trigger:
        return {"families": [], "reproduced": None, "note": "no script trigger text provided"}
    rx_ok = False
    try:
        rx = re.compile(trigger)
        rx_ok = True
        if rx.search(text or ""):
            return {"families": ["regex"], "reproduced": True,
                    "note": "script trigger pattern reproduced in anchor context"}
    except re.error:
        pass
    low = trigger.lower()
    fams = [k for k, al in TRIGGER_ALIASES.items() if any(a.lower() in low for a in al)]
    if not fams:
        note = ("script trigger looks like a regex but did not match context" if rx_ok
                else "script trigger wording not in catalog; treated as formal trigger only")
        return {"families": [], "reproduced": None, "note": note}
    ai_keys = {h["key"] for h in hits if h["kind"] == "ai_form"}
    rep = any(f in ai_keys for f in fams)
    note = ("script trigger family reproduced in anchor paragraph" if rep else
            "script trigger family NOT reproduced in anchor paragraph; a formal trigger alone is not a list hit")
    return {"families": fams, "reproduced": rep, "note": note}
