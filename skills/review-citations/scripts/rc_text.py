"""Tokenization, light stemming and claim-strength / hedging cues.

Shared by the support-alignment and numeric-consistency modules. The lexicons
are deliberately small, documented in references/rules.md, and deterministic.
"""
from __future__ import annotations

import re
import unicodedata

_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

STOPWORDS = {
    # function words
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "of", "to", "in", "on", "at", "by", "for",
    "with", "from", "into", "onto", "over", "under", "about", "after", "before", "during", "through", "across",
    "between", "among", "within", "without", "per", "via", "as", "is", "are", "was", "were", "be", "been",
    "being", "am", "do", "does", "did", "done", "has", "have", "had", "having", "will", "would", "shall",
    "should", "can", "could", "may", "might", "must", "this", "that", "these", "those", "it", "its", "they",
    "them", "their", "theirs", "we", "us", "our", "ours", "you", "your", "he", "she", "his", "her", "who",
    "whom", "which", "what", "where", "when", "why", "how", "there", "here", "not", "no", "nor", "so", "such",
    "than", "too", "very", "also", "just", "only", "both", "each", "either", "neither", "other", "others",
    "some", "any", "many", "much", "more", "most", "less", "least", "few", "several", "all", "every", "one",
    "two", "three", "first", "second", "third", "however", "therefore", "thus", "moreover", "furthermore",
    "meanwhile", "although", "though", "because", "while", "whereas", "whether", "since", "until", "unless",
    # generic academic vocabulary (carry little topical content for coverage)
    "study", "studies", "result", "results", "finding", "findings", "show", "shows", "shown", "showed",
    "report", "reports", "reported", "reporting", "paper", "article", "research", "work", "works", "author",
    "authors", "data", "analysis", "analyses", "method", "methods", "approach", "approaches", "evidence",
    "significant", "significantly", "significance", "statistical", "statistically", "group", "groups",
    "using", "used", "use", "uses", "based", "present", "presented", "presents", "provide", "provides",
    "provided", "observe", "observed", "observation", "observations", "found", "find", "finds", "suggest",
    "suggests", "suggested", "suggesting", "indicate", "indicates", "indicated", "demonstrate",
    "demonstrates", "demonstrated", "support", "supports", "supported", "examine", "examined", "investigate",
    "investigated", "assess", "assessed", "evaluate", "evaluated", "compare", "compared", "comparison",
    "versus", "vs", "table", "tables", "figure", "figures", "fig", "supplementary", "appendix", "respectively",
    "overall", "total", "number", "numbers", "level", "levels", "high", "low", "higher", "lower", "large",
    "small", "main", "major", "minor", "new", "novel", "recent", "recently", "previous", "previously",
    "current", "currently", "well", "known", "common", "commonly", "important", "key", "primary", "secondary",
    "patient", "patients", "participant", "participants", "subject", "subjects", "adult", "adults", "case",
    "cases", "individual", "individuals", "people", "person", "sample", "samples", "cohort", "population",
    "baseline", "endpoint", "outcome", "outcomes", "follow", "followed", "time", "times", "year", "years",
    "month", "months", "week", "weeks", "day", "days", "rate", "rates", "ratio", "score", "scores",
}

STRENGTH_STOP = {
    "prove", "proves", "proven", "proved", "demonstrate", "demonstrates", "demonstrated", "confirm", "confirms",
    "confirmed", "establish", "establishes", "established", "definitive", "definitively", "clearly", "cause",
    "causes", "caused", "causing", "cure", "cures", "cured", "eliminate", "eliminates", "eliminated",
    "eradicate", "eradicates", "guarantee", "guarantees", "effective", "efficacy", "always", "never", "none",
    "must", "unprecedented", "superior", "outperform", "outperforms", "outperformed", "only", "every",
}

CJK_STOP = {
    "研究", "结果", "表明", "显示", "我们", "本文", "通过", "进行", "以及", "并且", "可以", "其中", "一个",
    "这种", "这些", "显著", "相关", "影响", "作用", "方法", "数据", "分析", "发现", "采用", "基于", "不同",
    "具有", "对于", "由于", "因此", "但是", "然而", "而且", "或者", "如果", "那么", "所有", "一些", "该项",
    "该研", "文献", "报道", "提出", "认为", "存在", "没有", "不是", "能够", "可能", "需要", "应该", "已经",
    "目前", "近年来", "患者", "受试", "试者", "参与", "与者", "水平", "两组", "组间", "比较", "统计", "学上",
}

_STRONG_EN = re.compile(
    r"\b(prove[sdn]?|proof|demonstrate[sd]?|confirm(?:s|ed)?|establish(?:es|ed)?|definitive(?:ly)?|"
    r"clearly\s+(?:show|shows|demonstrate|demonstrates|prove|proves)|cures?|cured|curing|eliminates?|"
    r"eradicates?|guarantees?|must|always|never|every|none|no\s+(?:patient|participant|subject)|"
    r"all\s+(?:patients|participants|subjects|cases|individuals|women|men|children|adults)|"
    r"only\s+(?:approved|known|available|effective|therapy|treatment)|first\s+(?:to|ever|report)|"
    r"unprecedented|superior|outperforms?|definitely|certainly|clearly\s+superior|proves?\s+that)\b",
    re.I,
)
_STRONG_ZH = re.compile(r"证明|证实|确证|确定|完全消除|治愈|所有|全部|总是|从不|唯一|首个|首次|必须|优于所有")
_UNIVERSAL_EN = re.compile(r"\b(all|every|always|never|none|entire|universally|any\s+patient|no\s+patient|no\s+participant)\b", re.I)
_UNIVERSAL_ZH = re.compile(r"所有|全部|总是|从不|任何|均|一律")
_CAUSAL_EN = re.compile(
    r"\b(causes?|caused|causing|leads?\s+to|led\s+to|results?\s+in|resulted\s+in|drives?|driven\s+by|due\s+to|"
    r"induces?|induced|attributable\s+to|because\s+of|causes?\s+the)\b",
    re.I,
)
_CAUSAL_ZH = re.compile(r"导致|引起|造成|使得.*发生|因为|归因于")
_HEDGE_EN = re.compile(
    r"\b(may|might|could|possibly|potential(?:ly)?|suggest(?:s|ed|ing)?|likely|unlikely|appears?\s+to|"
    r"seems?\s+to|preliminary|early|hypothes[ie]s|speculat\w*|warrant\w*|further\s+(?:studies|research|work|"
    r"trials)|not\s+(?:yet\s+)?established|did\s+not\s+establish|does\s+not\s+establish|did\s+not\s+show|"
    r"does\s+not\s+show|cannot\s+(?:establish|conclude|determine)|no\s+evidence|remains?\s+unclear|uncertain|"
    r"exploratory|hypothesis[- ]generating|associated\s+with|correlat\w*)\b",
    re.I,
)
_HEDGE_ZH = re.compile(r"可能|或许|提示|潜在|初步|有待|尚不明确|不能确定|相关|关联|探索性")
_COMPARATIVE_EN = re.compile(
    r"\b(higher\s+than|lower\s+than|greater\s+than|less\s+than|compared\s+(?:with|to)|versus|vs\.?|"
    r"outperform\w*|better\s+than|superior\s+to|more\s+effective|more\s+than|fewer\s+than|exceeds?)\b",
    re.I,
)
_COMPARATIVE_ZH = re.compile(r"优于|高于|低于|相比|对比|多于|少于")
_HUMAN_EN = re.compile(r"\b(patients?|participants?|subjects?|adults?|children|women|men|humans?|clinical|clinicians?)\b", re.I)
_HUMAN_ZH = re.compile(r"患者|受试者|参与者|成人|儿童|人类|临床|病人")
_PRECLINICAL_EN = re.compile(
    r"\b(mice|mouse|murine|rats?|cells?|cell\s+lines?|in\s+vitro|ex\s+vivo|xenograft\w*|organoids?|zebrafish|"
    r"animal\s+models?|rabbits?|dogs?|pigs?)\b",
    re.I,
)
_PRECLINICAL_ZH = re.compile(r"小鼠|大鼠|细胞|体外|动物模型|斑马鱼|类器官")
_OBSERVATIONAL_EN = re.compile(
    r"\b(observational|retrospective|prospective\s+cohort|cohort\s+study|cross[- ]sectional|survey|"
    r"case[- ]control|correlational|registry|database\s+study|chart\s+review)\b",
    re.I,
)
_OBSERVATIONAL_ZH = re.compile(r"回顾性|观察性|横断面|队列研究|病例对照|调查|登记")
_TRIAL_EN = re.compile(
    r"\b(randomi[sz]ed|randomly\s+assigned|randomi[sz]ation|\brct\b|double[- ]blind|placebo[- ]controlled|"
    r"randomi[sz]ed\s+controlled|clinical\s+trial|interventional)\b",
    re.I,
)
_TRIAL_ZH = re.compile(r"随机对照|随机分组|随机分配|双盲|临床试验|干预性")
_EFFICACY_EN = re.compile(
    r"\b(improves?|improved|improving|reduces?|reduced|reducing|increases?|increased|increasing|effective|"
    r"efficacious|efficacy|outperforms?|superior|better\s+than|benefit(?:s|ed)?|prevents?|restores?|eliminates?|"
    r"cures?|prolongs?|protects?)\b",
    re.I,
)
_EFFICACY_ZH = re.compile(r"改善|降低|减少|提高|增加|有效|疗效|优于|预防|恢复|消除|治愈|延长")
_NEG_EN = re.compile(
    r"\b(not|no|never|none|neither|nor|without|failed?|fails?|failing|absence|did\s+not|does\s+not|do\s+not|"
    r"was\s+not|were\s+not|is\s+not|are\s+not|cannot|can't|no\s+longer|absence\s+of)\b",
    re.I,
)
_NEG_ZH = re.compile(r"未|不|无|没有|非|未见|并非|未能|缺乏")
_LIMITED_SCOPE_EN = re.compile(
    r"\b(mice|mouse|murine|rats?|cells?|cell\s+lines?|in\s+vitro|ex\s+vivo|xenograft\w*|organoids?|zebrafish|"
    r"case\s+report|case\s+series|pilot|single[- ]cent(?:er|re)|small\s+sample|preliminary|exploratory|"
    r"hypothesis[- ]generating|n\s*=\s*\d{1,2}\b|post\s+hoc|subgroup)\b",
    re.I,
)
_LIMITED_SCOPE_ZH = re.compile(r"小鼠|大鼠|细胞|体外|个案|单中心|初步|探索性|小样本|亚组")
_ATTRIBUTION_EN = re.compile(
    r"\b(previous(?:ly)?\s+studies|prior\s+studies|earlier\s+studies|studies\s+have|has\s+been\s+reported|"
    r"have\s+been\s+reported|it\s+is\s+(?:known|well\s+known|established|widely\s+accepted)|widely\s+accepted|"
    r"well\s+known|consensus|evidence\s+suggests|literature\s+suggests|reported\s+that|shown\s+that|"
    r"demonstrated\s+that|established\s+that)\b",
    re.I,
)
_ATTRIBUTION_ZH = re.compile(r"已有研究|既往研究|先前研究|据报道|已知|众所周知|普遍认为|已有共识|文献表明")
_CONSENSUS_RE = re.compile(
    r"\b(well[- ]known|widely\s+accepted|consensus|it\s+is\s+known|it\s+is\s+established|generally\s+accepted|"
    r"commonly\s+believed|textbook)\b",
    re.I,
)
_CONSENSUS_ZH = re.compile(r"众所周知|普遍认为|已有共识|公认为|众所周知的是")
_STRONG_WORDS_RE = re.compile(
    r"\b(improves?|reduces?|increases?|effective|efficacious|outperforms?|superior|better\s+than|prevents?|"
    r"restores?|eliminates?|cures?|prolongs?|protects?|causes?|leads?\s+to|results?\s+in)\b",
    re.I,
)


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def stem(w: str) -> str:
    w = w.lower()
    for suf, repl, minlen in (("ies", "y", 3), ("ing", "", 3), ("ed", "", 3), ("es", "", 3), ("s", "", 3), ("ly", "", 4), ("ment", "", 4)):
        if w.endswith(suf) and len(w) - len(suf) >= minlen:
            if suf == "s" and w.endswith(("ss", "us", "is")):
                continue
            w = w[: -len(suf)] + repl
            break
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w


def raw_tokens(text: str):
    if not text:
        return []
    # fold Latin diacritics so "Muller" and "M\u00fcller" share content tokens
    t = unicodedata.normalize("NFKC", unicodedata.normalize("NFKD", text))
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn").lower()
    toks = []
    for m in re.finditer(r"[a-z][a-z0-9]*(?:['\-][a-z0-9]+)*", t):
        w = m.group(0)
        if "'" in w or "-" in w:
            toks.extend(p for p in re.split(r"['\-]", w) if p)
        else:
            toks.append(w)
    for m in re.finditer(r"[\u3400-\u9fff\uf900-\ufaff]+", t):
        run = m.group(0)
        if len(run) == 1:
            toks.append(run)
        else:
            for i in range(len(run) - 1):
                toks.append(run[i:i + 2])
    return toks


def content_tokens(text: str):
    out = []
    for t in raw_tokens(text):
        if has_cjk(t):
            if t in CJK_STOP:
                continue
            out.append(t)
        else:
            if t in STOPWORDS or t in STRENGTH_STOP:
                continue
            if len(t) <= 1 and not t.isdigit():
                continue
            if t.isdigit():
                continue
            out.append(stem(t))
    return out


def content_set(text: str):
    return set(content_tokens(text))


def token_overlap(tokens_a, tokens_b):
    a = set(tokens_a)
    b = set(tokens_b)
    if not a or not b:
        return 0.0, 0, 0.0
    inter = a & b
    return len(inter) / min(len(a), len(b)), len(inter), len(inter) / len(a | b)


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def negation_count(text: str) -> int:
    t = text or ""
    t = re.sub(r"\bnot\s+only\b|\bnot\s+until\b|\bno\s+fewer\s+than\b|\bnot\s+limited\s+to\b", " ", t, flags=re.I)
    n = len(_NEG_EN.findall(t))
    n += len(_NEG_ZH.findall(t))
    return n


def strength_features(text: str) -> dict:
    t = text or ""
    strong_en = [m.group(0) for m in _STRONG_EN.finditer(t)]
    strong_zh = [m.group(0) for m in _STRONG_ZH.finditer(t)]
    univ_en = [m.group(0) for m in _UNIVERSAL_EN.finditer(t)]
    univ_zh = [m.group(0) for m in _UNIVERSAL_ZH.finditer(t)]
    causal_en = [m.group(0) for m in _CAUSAL_EN.finditer(t)]
    causal_zh = [m.group(0) for m in _CAUSAL_ZH.finditer(t)]
    hedge_en = [m.group(0) for m in _HEDGE_EN.finditer(t)]
    hedge_zh = [m.group(0) for m in _HEDGE_ZH.finditer(t)]
    comp_en = [m.group(0) for m in _COMPARATIVE_EN.finditer(t)]
    comp_zh = [m.group(0) for m in _COMPARATIVE_ZH.finditer(t)]
    human_en = [m.group(0) for m in _HUMAN_EN.finditer(t)]
    human_zh = [m.group(0) for m in _HUMAN_ZH.finditer(t)]
    precl_en = [m.group(0) for m in _PRECLINICAL_EN.finditer(t)]
    precl_zh = [m.group(0) for m in _PRECLINICAL_ZH.finditer(t)]
    obs_en = [m.group(0) for m in _OBSERVATIONAL_EN.finditer(t)]
    obs_zh = [m.group(0) for m in _OBSERVATIONAL_ZH.finditer(t)]
    trial_en = [m.group(0) for m in _TRIAL_EN.finditer(t)]
    trial_zh = [m.group(0) for m in _TRIAL_ZH.finditer(t)]
    eff_en = [m.group(0) for m in _EFFICACY_EN.finditer(t)]
    eff_zh = [m.group(0) for m in _EFFICACY_ZH.finditer(t)]
    scope_en = [m.group(0) for m in _LIMITED_SCOPE_EN.finditer(t)]
    scope_zh = [m.group(0) for m in _LIMITED_SCOPE_ZH.finditer(t)]
    attr_en = [m.group(0) for m in _ATTRIBUTION_EN.finditer(t)]
    attr_zh = [m.group(0) for m in _ATTRIBUTION_ZH.finditer(t)]
    cons_en = [m.group(0) for m in _CONSENSUS_RE.finditer(t)]
    cons_zh = [m.group(0) for m in _CONSENSUS_ZH.finditer(t)]
    return {
        "strong": bool(strong_en or strong_zh),
        "strong_words": sorted(set(x.lower() for x in strong_en + strong_zh)),
        "universal": bool(univ_en or univ_zh),
        "universal_words": sorted(set(x.lower() for x in univ_en + univ_zh)),
        "causal": bool(causal_en or causal_zh),
        "causal_words": sorted(set(x.lower() for x in causal_en + causal_zh)),
        "hedged": bool(hedge_en or hedge_zh),
        "hedge_words": sorted(set(x.lower() for x in hedge_en + hedge_zh)),
        "comparative": bool(comp_en or comp_zh),
        "comparative_words": sorted(set(x.lower() for x in comp_en + comp_zh)),
        "human_terms": bool(human_en or human_zh),
        "human_words": sorted(set(x.lower() for x in human_en + human_zh)),
        "preclinical_terms": bool(precl_en or precl_zh),
        "preclinical_words": sorted(set(x.lower() for x in precl_en + precl_zh)),
        "observational": bool(obs_en or obs_zh),
        "observational_words": sorted(set(x.lower() for x in obs_en + obs_zh)),
        "trial": bool(trial_en or trial_zh),
        "trial_words": sorted(set(x.lower() for x in trial_en + trial_zh)),
        "efficacy": bool(eff_en or eff_zh),
        "efficacy_words": sorted(set(x.lower() for x in eff_en + eff_zh)),
        "limited_scope": bool(scope_en or scope_zh),
        "limited_scope_words": sorted(set(x.lower() for x in scope_en + scope_zh)),
        "attribution": bool(attr_en or attr_zh),
        "attribution_words": sorted(set(x.lower() for x in attr_en + attr_zh)),
        "consensus": bool(cons_en or cons_zh),
        "consensus_words": sorted(set(x.lower() for x in cons_en + cons_zh)),
        "negations": negation_count(t),
    }


SYNONYM_CUES = {
    "increase": r"increas\w*|ris(?:e|es|ing|en)|rais\w*|elevat\w*|higher|greater|增加|提高|升高|上升",
    "decrease": r"decreas\w*|reduc\w*|declin\w*|lower|less|降低|减少|下降",
    "reduce": r"reduc\w*|decreas\w*|declin\w*|lower|降低|减少",
    "improve": r"improv\w*|ameliorat\w*|better|改善|提高",
    "higher": r"higher|greater|elevat\w*|高于",
    "lower": r"lower|less|reduc\w*|低于",
    "superior": r"superior|better|outperform\w*|优于",
    "effective": r"effective|efficacious|efficacy|有效",
    "longer": r"longer|prolong\w*|延长",
    "positive": r"positive|正向|阳性",
}

OPPOSITE_CUES = {
    "increase": r"decreas\w*|reduc\w*|declin\w*|lower|降低|减少|下降",
    "decrease": r"increas\w*|ris(?:e|es|ing|en)|rais\w*|elevat\w*|higher|增加|提高|升高|上升",
    "reduce": r"increas\w*|ris(?:e|es|ing|en)|rais\w*|elevat\w*|higher|增加|提高|升高|上升",
    "improve": r"deteriorat\w*|worsen\w*|impair\w*|ineffective|no\s+effect|no\s+benefit|恶化|无效",
    "higher": r"lower|less|低于|降低",
    "lower": r"higher|greater|高于|升高",
    "superior": r"inferior|worse|劣于",
    "effective": r"ineffective|no\s+effect|no\s+benefit|not\s+effective|无效",
    "longer": r"shorter|缩短",
    "positive": r"negative|负向|阴性",
}


def _cue_present(text: str, pattern: str) -> bool:
    return bool(re.search(pattern, text or "", re.I))


def direction_opposites(claim_text: str, evidence_text: str):
    """Return list of dicts when claim uses a direction word and evidence only cues its opposite."""
    c = claim_text or ""
    e = evidence_text or ""
    hits = []
    for term, claim_pat in SYNONYM_CUES.items():
        if not _cue_present(c, claim_pat):
            continue
        if not _cue_present(e, OPPOSITE_CUES[term]):
            continue
        if _cue_present(e, claim_pat):
            continue
        hits.append({"claim_term": term, "opposite_pattern": OPPOSITE_CUES[term]})
    return hits
