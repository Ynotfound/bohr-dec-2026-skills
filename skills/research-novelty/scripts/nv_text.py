"""Deterministic text utilities for research-novelty (stdlib only).

Covers: whitespace normalization, mixed CJK/Latin tokens, IDF cosine
similarity (whole document + best sentence/title chunk), quote verification,
polarity cues, claim-type cues, question component cues and premise cues.
"""
import math
import re
from collections import Counter

_LATIN_RE = re.compile(r"[a-z0-9]+")
_SPLIT_RE = re.compile(r"[。！？；;!?\n]+|(?<=[a-z0-9])\.\s+")
_WS_RE = re.compile(r"\s+")

COMPONENTS = ["object", "variables", "baseline", "expected", "falsification"]

COMPONENT_LABELS = {
    "object": "研究对象",
    "variables": "关键变量/指标",
    "baseline": "比较基线",
    "expected": "预期结论",
    "falsification": "可证伪条件",
}

COMPONENT_CUES = {
    "object": ["研究对象", "针对", "面向", "目标", "object", "target", "we study", "we consider"],
    "variables": ["变量", "指标", "参数", "误差", "精度", "variable", "metric", "loss", "accuracy", "latency"],
    "baseline": ["基线", "对照", "相比", "对比", "baseline", "compared with", "compared to", "versus", " vs "],
    "expected": ["预期", "预计", "假设", "hypothes", "expect", "we predict"],
    "falsification": ["可证伪", "证伪", "推翻", "若不", "如果不", "若不足", "否则不成立", "falsif", "reject if", "would reject", "would refute", "refute if"],
}

CLAIM_TYPES = ["method", "data", "scenario_transfer", "conclusion_revision", "unspecified"]

_TYPE_EXPLICIT = {
    "method": "method", "methodological": "method", "methodology": "method", "approach": "method",
    "algorithm": "method", "方法": "method", "算法": "method", "方法创新": "method",
    "data": "data", "dataset": "data", "benchmark": "data", "corpus": "data",
    "数据": "data", "数据集": "data", "数据创新": "data",
    "scenario_transfer": "scenario_transfer", "scenario": "scenario_transfer", "transfer": "scenario_transfer",
    "application": "scenario_transfer", "domain": "scenario_transfer",
    "场景迁移": "scenario_transfer", "应用": "scenario_transfer", "迁移": "scenario_transfer", "场景": "scenario_transfer",
    "conclusion_revision": "conclusion_revision", "conclusion": "conclusion_revision", "revision": "conclusion_revision",
    "correction": "conclusion_revision", "refutation": "conclusion_revision",
    "结论修正": "conclusion_revision", "修正": "conclusion_revision", "反驳": "conclusion_revision", "结论": "conclusion_revision",
}

_TYPE_CUES = [
    ("data", ["数据集", "数据资源", "基准数据集", "语料库", "dataset", "benchmark", "corpus"]),
    ("scenario_transfer", ["首次将", "首次在", "应用于", "应用到", "迁移到", "场景迁移", "新场景", "场景", "applied to", "application of", "transfer to", "first study"]),
    ("conclusion_revision", ["修正", "纠正", "反驳", "推翻", "重新评估", "挑战", "revise", "refute", "re-evaluate", "reexamine", "challenge"]),
    ("method", ["提出", "设计了", "方法", "模块", "框架", "算法", "架构", "propose", "method", "module", "framework", "algorithm", "architecture", "mechanism"]),
]

_NEG_CUES = [
    "没有显著提升", "无显著提升", "没有显著", "未提升", "没有提升", "无提升", "未改善", "无改善",
    "无效", "不成立", "未优于", "低于基线", "反而下降", "未能提升", "没有提高", "未提高",
    "no significant", "no improvement", "no gain", "not significant", "did not improve",
    "does not improve", "fails to", "failed to", "ineffective", "no better", "worse than",
]
_POS_CUES = [
    "显著提升", "显著改善", "显著优于", "提升", "改善", "优于", "降低", "减少", "提高", "缩短",
    "outperform", "improves", "improved", "improvement", "reduces", "reduce", "gain", "better than", "higher",
]

_POL_POS = {"support", "supports", "supporting", "positive", "pro", "yes", "true", "支持", "正面", "一致", "+1", "1"}
_POL_NEG = {"oppose", "opposes", "contradict", "contradicts", "negative", "con", "no", "false", "refute", "against", "反对", "相反", "负面", "-1"}

_ASSUME_CUES = ["假设", "假定", "估计", "估算", "预计", "预算", "计划", "希望", "assume", "assumed", "assumption", "estimat", "expect"]

_CATEGORY_EXPLICIT = {
    "data": "data", "dataset": "data", "数据": "data",
    "compute": "compute", "算力": "compute", "计算": "compute", "gpu": "compute",
    "experimental": "experimental", "experiment": "experimental", "实验": "experimental", "实验条件": "experimental",
    "time": "time", "时间": "time", "时间窗口": "time", "schedule": "time",
    "personnel": "personnel", "人员": "personnel", "人员能力": "personnel", "team": "personnel",
    "other": "other", "其他": "other",
}
_CATEGORY_CUES = [
    ("compute", ["算力", "显存", "计算资源", "gpu", "cpu", "显卡", "compute", "cluster", "a100", "h100"]),
    ("experimental", ["实验", "设备", "仪器", "传感器", "湿实验", "部署", "instrument", "apparatus", "experiment", "lab"]),
    ("data", ["数据", "样本", "语料", "标注", "dataset", "data"]),
    ("personnel", ["人员", "团队", "工程师", "人力", "staff", "team", "person", "expert", "经验"]),
    ("time", ["时间", "周期", "个月", "deadline", "时间窗", "month", "week", "schedule"]),
]


def squash(text):
    return _WS_RE.sub(" ", str(text or "")).strip()


def is_cjk(ch):
    return "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf"


def tokens(text):
    """Lowercase Latin alnum words (len>=2) plus CJK bigrams."""
    s = str(text or "").lower()
    out = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch.isascii() and ch.isalnum():
            j = i
            while j < n and s[j].isascii() and s[j].isalnum():
                j += 1
            w = s[i:j]
            if len(w) >= 2:
                out.append(w)
            i = j
        elif is_cjk(ch):
            j = i
            while j < n and is_cjk(s[j]):
                j += 1
            run = s[i:j]
            if len(run) == 1:
                out.append(run)
            else:
                for k in range(len(run) - 1):
                    out.append(run[k:k + 2])
            i = j
        else:
            i += 1
    return out


def build_idf(doc_tokens):
    n = len(doc_tokens)
    df = Counter()
    for toks in doc_tokens:
        df.update(set(toks))
    idf = {t: math.log((n + 1.0) / (c + 1.0)) + 1.0 for t, c in df.items()}
    return idf, n


def _cos(vec_a, vec_b, idf, n):
    if not vec_a or not vec_b:
        return 0.0
    ca, cb = Counter(vec_a), Counter(vec_b)
    default_idf = math.log(n + 1.0) + 1.0
    dot = 0.0
    for t, va in ca.items():
        if t in cb:
            w = idf.get(t, default_idf)
            dot += va * cb[t] * w * w
    na = math.sqrt(sum((v * idf.get(t, default_idf)) ** 2 for t, v in ca.items()))
    nb = math.sqrt(sum((v * idf.get(t, default_idf)) ** 2 for t, v in cb.items()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def split_sentences(text):
    return [p.strip() for p in _SPLIT_RE.split(str(text or "")) if p and p.strip()]


def similarity(claim, title, body, idf, n):
    """0.5*cosine(claim, title+body) + 0.5*best chunk (title or a sentence)."""
    claim_toks = tokens(claim)
    if not claim_toks:
        return 0.0
    full = tokens((title or "") + "\n" + (body or ""))
    whole = _cos(claim_toks, full, idf, n)
    chunks = []
    if title:
        chunks.append(tokens(title))
    for sent in split_sentences(body or ""):
        chunks.append(tokens(sent))
    best = max((_cos(claim_toks, c, idf, n) for c in chunks if c), default=0.0)
    return round(0.5 * whole + 0.5 * best, 4)


def quote_found(source_text, quote):
    q = squash(quote).lower()
    if not q:
        return False
    return q in squash(source_text).lower()


def polarity(text, explicit=None):
    """Return +1 (supporting), -1 (opposing) or 0 (neutral/unknown)."""
    if isinstance(explicit, bool):
        return 1 if explicit else -1
    if explicit is not None and str(explicit).strip() != "":
        e = str(explicit).strip().lower()
        if e in _POL_POS:
            return 1
        if e in _POL_NEG:
            return -1
        if e in {"neutral", "none", "0", "中性", "无"}:
            return 0
    s = str(text or "").lower()
    for cue in _NEG_CUES:
        if cue in s:
            return -1
    for cue in _POS_CUES:
        if cue in s:
            return 1
    return 0


def claim_type(text, explicit=None):
    """Return (type, basis). Types: method/data/scenario_transfer/conclusion_revision/unspecified."""
    if explicit is not None:
        key = str(explicit).strip().lower()
        if key in _TYPE_EXPLICIT:
            return _TYPE_EXPLICIT[key], "explicit"
    s = str(text or "").lower()
    for tname, cues in _TYPE_CUES:
        for cue in cues:
            if cue.lower() in s:
                return tname, "cue:" + cue
    if explicit not in (None, ""):
        return "unspecified", "explicit_unrecognized:" + str(explicit)[:30]
    return "unspecified", "no_cue"


def cue_snippet(name, text):
    """Locate a question-component cue and return a short evidence snippet."""
    s = str(text or "")
    low = s.lower()
    for cue in COMPONENT_CUES.get(name, []):
        pos = low.find(cue.lower())
        if pos >= 0:
            start = max(0, pos - 12)
            return s[start:pos + len(cue) + 24].strip()
    return ""


def assumption_cue(text):
    s = str(text or "").lower()
    for cue in _ASSUME_CUES:
        if cue.lower() in s:
            return cue
    return ""


def premise_category(text, explicit=None):
    if explicit not in (None, ""):
        key = str(explicit).strip().lower()
        if key in _CATEGORY_EXPLICIT:
            return _CATEGORY_EXPLICIT[key], "explicit"
    s = str(text or "").lower()
    for cat, cues in _CATEGORY_CUES:
        for cue in cues:
            if cue.lower() in s:
                return cat, "cue:" + cue
    return "other", "default"


def screen_hit(text, terms):
    low = str(text or "").lower()
    hits = []
    for t in terms:
        term = str(t or "").strip()
        if term and term.lower() in low and term not in hits:
            hits.append(term)
    return hits
