"""AI-style tell detector: rule catalog, scoring, duplicate sentences, directives."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

CATALOG_VERSION = "tells-v3"
CATEGORY_ORDER = ["boilerplate", "repetition", "mechanical", "hedge_vague", "overclaim"]
CATEGORY_LABELS = {
    "boilerplate": "套话与空泛表态",
    "repetition": "无效重复与趋势重报",
    "mechanical": "机械结构与冗余",
    "hedge_vague": "模糊限定",
    "overclaim": "拔高与过度断言",
}

# (rule_id, category, lang, weight, deletable, swap, pattern, directive)
_RULES = [
    ("zh_worth_noting", "boilerplate", "zh", 1.0, True, "", r"(?:值得(?:注意|一提|关注|重视)的是|值得一提的是|需要(?:指出|注意|强调)的是|必须(?:指出|承认)的是|不可(?:忽视|否认)的是)[，,：:]?", "删除开场标签，直接给出命题"),
    ("zh_background", "boilerplate", "zh", 1.2, True, "", r"(?:在当今|随着)[^，。；]{2,30}?(?:的)?(?:快速发展|不断深入|持续推进|日益普及|广泛应用|背景下)[，,]?", "删除宏观背景铺垫，保留与对象直接相关的条件"),
    ("zh_significance", "boilerplate", "zh", 1.2, True, "", r"(?:具有|有着|拥有)(?:重要|深远|重大|突出)的?[\u4e00-\u9fff]{0,4}?(?:意义|价值|作用)", "删除空泛意义评价，改写为具体命题"),
    ("zh_insight", "boilerplate", "zh", 1.0, True, "", r"(?:为|给)[^，。；]{0,25}?(?:提供|带来)了?(?:新|全新|有益|重要|有力)的?(?:思路|视角|参考|启示|契机|理论依据|实践指导|新方向)", "删除空泛价值承诺，写出具体用途或限制"),
    ("zh_foundation", "boilerplate", "zh", 1.0, True, "", r"(?:为|给)[^，。；]{0,25}?(?:奠定|打下)了?[^，。；]{0,12}?(?:坚实基础|扎实基础|重要基础|基础)", "删除套式收尾，保留实际用途"),
    ("zh_role", "boilerplate", "zh", 1.1, False, "", r"(?:(?:发挥|起到|扮演)(?:着|了)?|(?<!引)起(?:着|了)?)[^，。；]{0,8}?(?:的(?:作用|角色)|(?:至关重要的|不可替代的|重要的|关键的|积极的|突出的|巨大的|核心的)(?:作用|角色))", "保留事实命题，删去角色拔高；确为结论时写出具体效应"),
    ("zh_summary", "boilerplate", "zh", 1.0, True, "", r"(?:综上所述|总而言之|总的来说|总体来看|总体而言|综上|由此可见|不难(?:看出|发现)|可以看出)[，,：:]?", "删除总结标签，直接陈述要点"),
    ("zh_obvious", "boilerplate", "zh", 1.1, True, "", r"(?:众所周知|毋庸置疑|不可否认|显而易见|毫无疑问)(?:的是)?[，,]?", "删除常识性套话"),
    ("en_worth_noting", "boilerplate", "en", 1.0, True, "", r"\b(?:it is worth noting that|it is worth mentioning that|it is worth pointing out that|it should be noted that|it should be stressed that|it must be noted that|it is important to (?:note|emphasize|stress|highlight|mention) that|it should be (?:emphasized|stressed|highlighted) that|notably,|importantly,)\s*", "删去提示标签，直接陈述发现"),
    ("en_background", "boilerplate", "en", 1.2, True, "", r"\b(?:in today'?s [^,.;]{1,40}|with the (?:rapid|continuous|growing) (?:development|growth|advancement) of\b[^,.;]{0,60})[,.;]?", "删除宏观背景铺垫"),
    ("en_role", "boilerplate", "en", 1.1, False, "", r"\b(?:plays?|played|playing) (?:a |an )?(?:crucial|pivotal|vital|key|critical|indispensable|significant|important|central|major|essential|fundamental) role\b", "保留具体效应，删去角色拔高"),
    ("en_significance", "boilerplate", "en", 1.1, True, "", r"\b(?:holds?|has|have) (?:great|significant|profound|important) (?:significance|value|implications)\b", "删除空泛意义评价"),
    ("en_insight", "boilerplate", "en", 1.0, True, "", r"\b(?:provides?|offers?|sheds?) (?:new |valuable |important )?(?:insights?|perspectives?|implications?) (?:into|for|on)\b", "删除空泛价值承诺"),
    ("en_summary", "boilerplate", "en", 1.0, True, "", r"\b(?:in conclusion|in summary|overall,|taken together,|needless to say,|it is undeniable that)\s*", "删除总结标签"),
    ("en_delve", "boilerplate", "en", 1.2, True, "", r"\b(?:delve[sd]? into|pave[sd]? the way for|bridge[sd]? the gap between|underscore[sd]? the (?:importance|need|significance) of|lay[sd]? the groundwork for)\b", "删除套式学术动词"),
    ("en_landscape", "boilerplate", "en", 0.9, True, "", r"\b(?:in the realm of|in the field of|in the landscape of|a growing body of literature)\b", "压缩领域背景套话"),
    ("zh_paraphrase", "repetition", "zh", 0.9, True, "", r"(?:也就是说|换句话说|换言之|简而言之|简言之|一言以蔽之|如前所述|正如前文所述|正如上文所述)[，,：:]?", "删除重述连接语，保留一次最清楚的说法"),
    ("en_paraphrase", "repetition", "en", 0.9, True, "", r"\b(?:in other words|that is to say|simply put|as mentioned (?:above|earlier)|as noted (?:above|earlier))\b[,]?\s*", "删除重述连接语"),
    ("zh_sequence", "mechanical", "zh", 0.7, True, "", r"(?:首先|其次|再次|最后|第一|第二|第三)[，,、]", "删去机械序次词并保持原有先后；若颠倒步骤顺序将判 F_ORDER_REVERSED"),
    ("zh_further", "mechanical", "zh", 0.35, True, "", r"进一步(?:地)?(?=[\u4e00-\u9fff])", "删除无信息量的“进一步”"),
    ("zh_nominal", "mechanical", "zh", 0.5, True, "", r"(?:进行|加以|给予)(?:了)?(?=[\u4e00-\u9fff]{2})", "轻动词结构改为直接动词"),
    ("zh_very", "mechanical", "zh", 0.6, True, "", r"(?:非常|十分|相当|极其|格外|尤为)(?:的)?", "删除空泛程度副词"),
    ("zh_effective", "mechanical", "zh", 0.7, True, "", r"(?:有效地|高效地|顺利地|切实地?|深入地|全面地|充分地|最大限度地|尽可能地)", "删除无证据的修饰副词"),
    ("en_sequence", "mechanical", "en", 0.7, True, "", r"(?<!at )(?<!and )\b(?:Firstly|Secondly|Thirdly|First of all|Last but not least|First|Second|Third|Finally)\b,\s*", "删去机械序次词并保持原有先后；若颠倒步骤顺序将判 F_ORDER_REVERSED"),
    ("en_notonly", "mechanical", "en", 0.6, False, "", r"\bnot only\b[^.;]{1,60}\bbut also\b", "拆解机械对举，直接陈述两项事实"),
    ("en_wordy1", "mechanical", "en", 0.6, True, "to", r"\bin order to\b", "in order to 改为 to"),
    ("en_wordy2", "mechanical", "en", 0.6, True, "because", r"\bdue to the fact that\b", "改为 because"),
    ("en_wordy3", "mechanical", "en", 0.5, True, "many", r"\ba large number of\b", "简化为 many"),
    ("en_wordy4", "mechanical", "en", 0.5, True, "for", r"\bin terms of\b", "简化为 for"),
    ("zh_to_extent", "hedge_vague", "zh", 0.8, True, "有所", r"在一定程度上", "改为具体限定“有所”，不得净删限定"),
    ("zh_to_some_extent", "hedge_vague", "zh", 0.8, True, "有所", r"在某种程度上", "改为具体限定“有所”"),
    ("zh_certain", "hedge_vague", "zh", 0.6, True, "部分", r"(?:一定的|某种程度的)(?=[\u4e00-\u9fff])", "改为“部分/有所”，保留限定力度"),
    ("en_to_extent", "hedge_vague", "en", 0.8, True, "partly", r"\bto (?:a certain|some) extent\b", "改为 partly，保留限定力度"),
    ("zh_overclaim", "overclaim", "zh", 1.5, False, "", r"(?:填补了?[^，。；]{0,8}?(?:空白|空缺)|开辟了?[^，。；]{0,8}?新(?:途径|纪元|局面|范式)|首次(?:揭示|提出|实现|证实|发现|报道|构建)|国际领先|颠覆性|革命性|完美(?:解决|实现)?|前所未有)", "降回证据强度，不得保留“首次/填补/颠覆”等无支撑拔高"),
    ("zh_major", "overclaim", "zh", 1.3, False, "", r"(?:极大地|大幅度地?|空前地?|彻底地?)(?:推动|促进|提升|改善|改变|提高)", "删去夸大修饰，保留原有方向与幅度数字"),
    ("zh_fully_prove", "overclaim", "zh", 1.4, False, "", r"(?:充分|完全|确凿地?)(?:证明|表明|说明|证实)", "改为证据支持的说法（如“提示/与…一致/结果表明”）"),
    ("en_overclaim", "overclaim", "en", 1.5, False, "", r"\b(?:groundbreaking|paradigm[- ]shifting|revolution(?:ize[sd]?|ising|izing)|game[- ]changing|unprecedented|first[- ]ever|for the first time|transformative (?:role|impact|power))\b", "删除无支撑的拔高措辞"),
    ("en_prove", "overclaim", "en", 1.3, False, "", r"\b(?:conclusively (?:demonstrates?|shows?|proves?)|clearly (?:demonstrates?|shows?|proves?)|definitively (?:shows?|demonstrates?)|(?:proves?|proved|proven) that|undoubtedly|undeniably)\b", "改为与设计相称的表述（suggest/indicate）"),
    ("en_boost", "overclaim", "en", 1.0, False, "", r"\b(?:greatly|dramatically|remarkably|substantially) (?:enhance[sd]?|improve[sd]?|boost(?:s|ed)?|increase[sd]?|promote[sd]?|advance[sd]?)\b", "保留方向与数字，删去夸大程度词；统计显著需与显著检验区分"),
    ('zh_transition', 'boilerplate', 'zh', 0.6, True, '', r'(?:与此同时|在此基础上|在此背景下|有鉴于此|基于此|在此情形下)[，,]?', '删除空泛过渡语，直接陈述事实或衔接'),
    ('zh_in_depth', 'mechanical', 'zh', 0.6, True, '', r'(?:深入|系统|全面|细致)(?:地)?(?=(?:探讨|分析|研究|考察|探究|揭示|梳理|评估))', '删除无信息量的修饰副词，保留动词'),
    ('zh_notonly', 'mechanical', 'zh', 0.6, False, '', r'(?:不仅|不但)[^。；]{1,40}?(?:而且|并且|还)', '拆解机械对举，直接陈述两项事实'),
    ('zh_promise', 'boilerplate', 'zh', 1.0, False, '', r'(?:以期为|旨在为|有助于为)[^。；]{1,24}?(?:提供|奠定|给出)[^。；]{0,14}?(?:参考|依据|支持|支撑|借鉴|基础)', '删去空泛目的承诺，保留实际用途与条件'),
    ('en_hedge_frame', 'boilerplate', 'en', 0.8, True, '', r'\b(?:it (?:is|can be|may be) (?:argued|seen|said|noted) that|it is (?:generally|widely) (?:believed|recognized|acknowledged) that)\b\s*', '删去空泛引述框架，直接陈述有依据的命题'),
    ('en_in_depth', 'mechanical', 'en', 0.5, True, '', r'\b(?:deeply|systematically|comprehensively|thoroughly)\s+(?=(?:investigate[sd]?|examine[sd]?|explore[sd]?|analy[sz]e[sd]?|evaluate[sd]?|study|studied|assess(?:ed)?))\b', '删除无证据的修饰副词，保留动词'),
    ('zh_generalize', 'overclaim', 'zh', 1.3, False, '', r'(?:可|可以|能够|有望)(?:推广|外推|应用)(?:到|至|于)?[^，。；]{0,16}?(?:所有|各类|各种|任意|一切|其他)[^，。；]{0,14}', '删除无限外推，改写为数据支持的具体适用范围；不得保留“推广到所有”类断言'),
    ('en_generalize', 'overclaim', 'en', 1.3, False, '', r'\b(?:can|could|may) be (?:generalized|extrapolated|applied) to (?:all|any|every|other|various)\b[^,.;]{0,40}', '删除无限外推，改写为数据支持的具体适用范围；不得保留“推广到所有”类断言'),
    ('zh_attention', 'boilerplate', 'zh', 1.0, True, '', r'(?:受到|引起|引发|赢得)(?:了)?(?:广泛|普遍|高度|持续|极大|越来越多的?)?的?关注|成为[^，。；]{0,12}?(?:研究)?热点|备受关注|广受关注', '删除“受到关注/成为热点”式背景评价，直接给出与对象相关的具体命题'),
    ('zh_both_sides', 'mechanical', 'zh', 0.7, False, '', r'(?:一方面|一则)[^。；]{1,40}?(?:另一方面|二则)', '拆解机械对举，直接陈述两方面事实'),
    ('zh_insight_plain', 'boilerplate', 'zh', 1.0, True, '', r'(?:为|给)[^，。；]{0,20}?(?:提供|带来)了?(?:参考|借鉴|依据|支撑|支持|指导)', '删去空泛价值收尾，保留实际用途或限制'),
    ('en_attention', 'boilerplate', 'en', 1.0, True, '', r'\b(?:has|have|is|are|was|were) (?:attracted|drawn) (?:increasing|considerable|widespread|growing|much) attention\b|\bhas (?:become|emerged as) (?:a )?(?:hot|central|key|important) (?:topic|issue|focus)\b', '删除“受到关注/成为热点”式背景评价，直接给出研究问题'),
    ('en_additive', 'mechanical', 'en', 0.5, True, '', r'\b(?:furthermore|moreover|additionally|in addition),?\s+', '删除空泛递进连接词，直接陈述事实或必要衔接'),
    ('en_obvious', 'boilerplate', 'en', 1.0, True, '', r'\b(?:it is (?:clear|obvious|evident) that|obviously,|clearly,|it goes without saying that)\b\s*', '删除“显而易见”式套话，直接陈述命题'),
    ('en_both_sides', 'mechanical', 'en', 0.7, False, '', r'\bon the one hand\b[^.;]{1,80}\bon the other hand\b', '拆解机械对举，直接陈述两方面事实'),
    ('en_wordy5', 'mechanical', 'en', 0.5, True, 'regarding', r'\bwith regard to\b', 'with regard to 改为 regarding'),
    ('en_wordy6', 'mechanical', 'en', 0.5, True, 'can', r'\b(?:has|have|had) the ability to\b|\bis able to\b', '改为 can'),
    ('en_wordy7', 'mechanical', 'en', 0.5, True, 'many', r'\ba considerable number of\b', '简化为 many'),
    ('en_wordy8', 'mechanical', 'en', 0.5, True, 'for', r'\bfor the purpose of\b', '简化为 for'),
    ('en_wordy9', 'mechanical', 'en', 0.5, True, 'currently', r'\bat (?:the present time|this point in time)\b', '改为 currently'),
    ('en_wordy10', 'mechanical', 'en', 0.5, True, 'before', r'\bprior to\b', '改为 before'),
]

STOP_UNITS = {
    "的是", "我们", "可以", "以及", "这些", "这个", "进行", "通过", "对于", "其中", "并且", "或者", "因此", "但是", "然而", "已经", "一个", "一种", "相关", "具有", "能够", "为了", "由于", "如果", "那么", "不是", "没有", "不同", "相同", "进行", "表明", "显示", "说明", "研究", "结果",
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "has", "have", "had", "not", "but", "which", "into", "than", "then", "they", "their", "these", "those", "been", "being", "also", "such", "more", "most", "some", "can", "may", "will", "would", "should", "could", "about", "between", "among", "during", "using", "used", "use", "its", "our", "study", "results", "show", "shows", "suggest", "suggests", "based", "however", "therefore", "thus", "both", "each", "other", "only", "all", "while", "when", "what", "which", "there", "here", "they", "them",
}


@lru_cache(maxsize=1)
def _compiled() -> tuple[dict, ...]:
    out = []
    for rule_id, category, lang, weight, deletable, swap, pattern, directive in _RULES:
        flags = re.IGNORECASE if lang == "en" else 0
        out.append({
            "id": rule_id, "category": category, "lang": lang, "weight": weight,
            "deletable": deletable, "swap": swap, "regex": re.compile(pattern, flags),
            "directive": directive,
        })
    return tuple(out)


def text_units(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z][A-Za-z0-9\-']*", text))
    return cjk + words


def content_units(text: str) -> set[str]:
    norm = unicodedata.normalize("NFKC", text).lower()
    units: set[str] = set()
    for run in re.findall(r"[\u4e00-\u9fff]+", norm):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in STOP_UNITS:
                units.add(bg)
    for w in re.findall(r"[a-z][a-z\-']{2,}", norm):
        w = w.strip("-'")
        if len(w) >= 4 and w.endswith("s"):
            w = w[:-1]
        if w and w not in STOP_UNITS:
            units.add(w)
    return units


def _mode(text: str, lang: str | None) -> str:
    if lang in {"zh", "en"}:
        return lang
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    return "zh" if cjk >= 6 else "en"


def sentence_spans(text: str, lang: str | None = None) -> list[tuple[int, int]]:
    mode = _mode(text, lang)
    spans: list[tuple[int, int]] = []
    if mode == "en":
        start = 0
        n = len(text)
        for i, ch in enumerate(text):
            if ch in ".!?":
                nxt = text[i + 1] if i + 1 < n else ""
                if nxt == "" or nxt.isspace():
                    end = i + 1
                    if text[start:end].strip():
                        spans.append((start, end))
                    start = end
        if start < n and text[start:].strip():
            spans.append((start, n))
    else:
        for m in re.finditer(r"[^。！？!?\n]+[。！？!?]?", text):
            if m.group(0).strip():
                spans.append((m.start(), m.end()))
    return spans


def mask_spans(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        for i in range(max(0, a), min(len(chars), b)):
            chars[i] = " "
    return "".join(chars)


def analyze(text: str, lang: str | None = None) -> dict:
    if not text or not text.strip():
        return {"score": 0.0, "units": 0, "hits": [], "by_category": {}, "hit_count": 0}
    mode = _mode(text, lang)
    candidates: list[dict] = []
    for rule in _compiled():
        for m in rule["regex"].finditer(text):
            if m.end() <= m.start() or not m.group(0).strip():
                continue
            candidates.append({
                "rule": rule["id"], "category": rule["category"], "lang": rule["lang"],
                "start": m.start(), "end": m.end(), "match": m.group(0),
                "weight": rule["weight"], "deletable": rule["deletable"], "swap": rule["swap"],
                "directive": rule["directive"],
            })
    spans = sentence_spans(text, mode)
    sent_units = [content_units(text[a:b]) for a, b in spans]
    for j in range(1, len(spans)):
        uj = sent_units[j]
        if len(uj) < 4:
            continue
        for i in range(max(0, j - 60), j):
            ui = sent_units[i]
            if len(uj) <= len(ui) * 1.15 and len(uj & ui) / len(uj) >= 0.65:
                a, b = spans[j]
                raw = text[a:b]
                lead = len(raw) - len(raw.lstrip())
                trail = len(raw) - len(raw.rstrip())
                candidates.append({
                    "rule": "rep_similar_sentence", "category": "repetition", "lang": mode,
                    "start": a + lead, "end": b - trail, "match": raw.strip(),
                    "weight": 1.2, "deletable": True, "swap": "",
                    "directive": f"与第 {i + 1} 句内容高度重复：删除重复句或合并为一句",
                })
                break
    candidates.sort(key=lambda h: (h["start"], -(h["end"] - h["start"]), h["rule"]))
    chosen: list[dict] = []
    for h in candidates:
        if any(not (h["end"] <= c["start"] or h["start"] >= c["end"]) for c in chosen):
            continue
        chosen.append(h)
    chosen.sort(key=lambda h: (h["start"], h["end"], h["rule"]))
    weighted = sum(h["weight"] for h in chosen)
    units = text_units(text)
    score = round(min(100.0, 1000.0 * weighted / max(units, 12)), 1)
    by_cat: dict[str, int] = {}
    for h in chosen:
        by_cat[h["category"]] = by_cat.get(h["category"], 0) + 1
    ordered = {k: by_cat[k] for k in CATEGORY_ORDER if k in by_cat}
    for k in sorted(by_cat):
        if k not in ordered:
            ordered[k] = by_cat[k]
    return {"score": score, "units": units, "hits": chosen, "by_category": ordered, "hit_count": len(chosen)}


OVERCLAIM_REWRITE_RULES = {"zh_overclaim", "en_overclaim", "zh_generalize", "en_generalize"}


def soft_mask_spans(analysis: dict) -> list[tuple[int, int]]:
    """Spans exempt from soft-cue protection: deletable tells plus removable overclaim statements."""
    out = []
    for h in analysis.get("hits", []):
        if (h["deletable"] and h["category"] != "hedge_vague") or h["rule"] in OVERCLAIM_REWRITE_RULES:
            out.append((h["start"], h["end"]))
    return out


def rhythm_profile(text: str, lang: str | None = None) -> dict:
    mode = _mode(text, lang)
    spans = sentence_spans(text, mode)
    lengths = []
    long_sents = []
    openers: dict[str, int] = {}
    for idx, (a, b) in enumerate(spans):
        raw = text[a:b].strip()
        if mode == "en":
            words = re.findall(r"[A-Za-z][A-Za-z0-9\-']*", raw)
            n = len(words)
            opener = " ".join(w.lower() for w in words[:2])
            long_mark = n >= 34
        else:
            n = len(re.findall(r"[\u4e00-\u9fff]", raw))
            opener = raw[:4]
            long_mark = n >= 65
        lengths.append(n)
        if opener:
            openers[opener] = openers.get(opener, 0) + 1
        if long_mark:
            long_sents.append({"index": idx + 1, "length": n, "excerpt": raw[:36] + ("…" if len(raw) > 36 else "")})
    repeated = [k for k, v in sorted(openers.items(), key=lambda kv: (-kv[1], kv[0])) if v >= 2][:5]
    count = len(lengths)
    mean = round(sum(lengths) / count, 1) if count else 0.0
    mx = max(lengths) if lengths else 0
    mn = min(lengths) if lengths else 0
    passive = len(re.findall(r"\b(?:is|are|was|were|be|been|being)\s+(?:[a-z]+ed|done|made|shown|found|given|taken|seen)\b", text)) if mode == "en" else 0
    return {
        "lang": mode, "sentences": count, "mean_length": mean, "min_length": mn, "max_length": mx,
        "lengths": lengths, "long_sentences": long_sents[:6], "repeated_openers": repeated,
        "passive_markers": passive,
    }


def directive_groups(analysis: dict) -> list[dict]:
    groups: dict[str, dict] = {}
    for h in analysis.get("hits", []):
        g = groups.setdefault(h["category"], {
            "category": h["category"], "label": CATEGORY_LABELS.get(h["category"], h["category"]),
            "rules": [], "spans": [], "directives": [],
        })
        if h["rule"] not in g["rules"]:
            g["rules"].append(h["rule"])
        g["spans"].append({"rule": h["rule"], "match": h["match"]})
        if h["directive"] not in g["directives"]:
            g["directives"].append(h["directive"])
    return [groups[k] for k in CATEGORY_ORDER if k in groups]
