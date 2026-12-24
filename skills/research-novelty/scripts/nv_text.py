"""Deterministic text utilities for research-novelty (stdlib only).

Covers: whitespace normalization, mixed CJK/Latin tokens, IDF cosine
similarity (whole document + best sentence/title chunk), quote verification,
polarity cues, claim-type cues, question component cues and premise cues.
"""
import math
import re
import unicodedata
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
    "object": ["研究对象", "针对", "面向", "目标", "应用场景", "场景", "问题背景",
               "object", "target", "we study", "we consider", "we investigate", "we examine",
               "we evaluate", "we test", "domain", "population", "study", "investigate",
               "examine", "evaluate", "assess"],
    "variables": ["变量", "指标", "参数", "误差", "精度", "损失", "方差", "准确率", "召回率", "分位数", "阈值", "延迟",
                  "吞吐", "成本", "得分", "性能", "稳定性", "效率", "校准", "鲁棒", "泛化", "衰减", "速率", "影响", "效果",
                  "variable", "metric", "loss", "accuracy", "latency", "error", "score", "rmse", "mae", "mape",
                  "auc", "f1", "precision", "recall", "pinball", "cost", "throughput", "performance", "stability",
                  "efficiency", "calibration", "robustness", "degradation", "retention", "yield", "impact",
                  "effect", "runtime", "memory"],
    "baseline": ["基线", "对照", "相比", "对比", "相对", "较", "参照", "未处理", "未钝化", "传统", "现有", "既有",
                 "baseline", "compared with", "compared to", "compared against", "versus", " vs ", "against",
                 "relative to", "than", "control", "reference", "state-of-the-art", "current", "existing",
                 "traditional", "conventional"],
    "expected": ["预期", "预计", "假设", "期望", "目标", "期待", "拟", "是否", "能否", "预期效果",
                 "hypothes", "expect", "we predict", "predict", "anticipat", "aim", "goal", "target",
                 "whether", "test whether", "investigate whether", "we test", "检验", "验证"],
    "falsification": ["可证伪", "证伪", "推翻", "反驳", "若不", "如果不", "若未", "若低", "若高", "若不能",
                      "若无法", "若不足", "若没有", "若低于", "若高于", "若未能", "否则", "不成立", "未达到",
                      "未下降", "未提升", "未改善", "未优于", "falsif", "refut", "disconfirm", "reject if",
                      "would reject", "would refute", "refute if", "if not", "otherwise", "unless",
                      "fail to", "fails to", "failed to", "no improvement", "no significant", "null hypothesis"],
}

CLAIM_TYPES = ["method", "data", "scenario_transfer", "conclusion_revision", "unspecified"]

_TYPE_EXPLICIT = {
    "method": "method", "methodological": "method", "methodology": "method", "approach": "method",
    "algorithm": "method", "software": "method", "tool": "method", "framework": "method",
    "方法": "method", "算法": "method", "方法创新": "method", "模型": "method", "模型创新": "method",
    "技术创新": "method",
    "data": "data", "dataset": "data", "benchmark": "data", "corpus": "data", "data_resource": "data",
    "dataset_release": "data", "benchmark_dataset": "data", "open_data": "data",
    "数据": "data", "数据集": "data", "数据创新": "data", "数据资源": "data", "数据发布": "data", "开源数据": "data",
    "scenario_transfer": "scenario_transfer", "scenario": "scenario_transfer", "transfer": "scenario_transfer",
    "application": "scenario_transfer", "domain": "scenario_transfer", "new_scenario": "scenario_transfer",
    "cross_domain": "scenario_transfer",
    "场景迁移": "scenario_transfer", "应用": "scenario_transfer", "迁移": "scenario_transfer",
    "场景": "scenario_transfer", "跨领域": "scenario_transfer",
    "conclusion_revision": "conclusion_revision", "conclusion": "conclusion_revision", "revision": "conclusion_revision",
    "correction": "conclusion_revision", "refutation": "conclusion_revision", "conclusion_correction": "conclusion_revision",
    "negative_result": "conclusion_revision",
    "结论修正": "conclusion_revision", "修正": "conclusion_revision", "反驳": "conclusion_revision",
    "结论": "conclusion_revision", "修正结论": "conclusion_revision", "纠错": "conclusion_revision",
}

_TYPE_CUES = [
    ("data", ["数据集", "数据资源", "数据资产", "基准数据集", "公开数据集", "语料库", "数据库", "数据发布",
              "数据收集", "数据标注", "标注数据", "标注语料", "发布数据集", "公开数据", "收集数据", "采集数据",
              "dataset", "datasets", "benchmark", "corpus", "data resource", "data release", "data collection",
              "data annotation", "collected data", "open data", "annotated data"]),
    ("scenario_transfer", ["首次将", "首次在", "应用于", "应用到", "应用在", "迁移到", "迁移", "场景迁移", "新场景",
                           "跨领域", "跨场景", "场景", "applied to", "application of", "transfer to", "first study",
                           "new domain", "new scenario", "in the context of"]),
    ("conclusion_revision", ["修正", "纠正", "反驳", "推翻", "重新评估", "重新检验", "挑战", "revise", "refute",
                             "re-evaluate", "reexamine", "challenge", "reassess", "revisit"]),
    ("method", ["提出", "设计了", "构建", "搭建", "开发", "方法", "模块", "框架", "算法", "架构", "机制", "策略",
                "propose", "method", "module", "framework", "algorithm", "architecture", "mechanism", "design",
                "introduce", "approach", "pipeline", "we develop", "we present"]),
]

_NEG_CUES = [
    "没有显著提升", "无显著提升", "没有显著", "未显著", "未见显著", "不显著", "未提升", "没有提升",
    "无提升", "未改善", "无改善", "没有改善", "未能改善", "未降低", "未见降低", "无明显", "无效",
    "不成立", "未优于", "不优于", "低于基线", "劣于", "反而下降", "未能提升", "没有提高", "未提高",
    "no significant", "no improvement", "no gain", "not significant", "did not improve",
    "does not improve", "does not significantly", "fails to", "failed to", "ineffective",
    "no better", "not better", "worse than", "no benefit",
]
_POS_CUES = [
    "显著提升", "显著改善", "显著优于", "提升", "改善", "优于", "降低", "下降", "减少", "提高", "缩短",
    "达到", "有效", "outperform", "improves", "improved", "improvement", "reduces", "reduce",
    "decrease", "increase", "gain", "better than", "higher", "lower",
]

_POL_POS = {"support", "supports", "supporting", "positive", "pro", "yes", "true", "支持", "正面", "一致", "+1", "1"}
_POL_NEG = {"oppose", "opposes", "contradict", "contradicts", "negative", "con", "no", "false", "refute", "against", "反对", "相反", "负面", "-1"}

_ASSUME_CUES = ["假设", "假定", "估计", "估算", "预计", "预算", "计划", "希望", "暂无", "尚未", "待确认", "待核实",
                "assume", "assumed", "assuming", "assumption", "estimat", "expect", "suppose", "supposed",
                "presume", "approximately", "roughly", "tentative", "to be confirmed", "pending"]

_CATEGORY_EXPLICIT = {
    "data": "data", "dataset": "data", "数据": "data",
    "compute": "compute", "算力": "compute", "计算": "compute", "gpu": "compute",
    "experimental": "experimental", "experiment": "experimental", "实验": "experimental", "实验条件": "experimental",
    "time": "time", "时间": "time", "时间窗口": "time", "schedule": "time",
    "personnel": "personnel", "人员": "personnel", "人员能力": "personnel", "team": "personnel",
    "other": "other", "其他": "other", "budget": "other", "funding": "other", "cost": "other",
    "预算": "other", "经费": "other", "成本": "other",
}
_CATEGORY_CUES = [
    ("compute", ["算力", "显存", "计算资源", "gpu", "cpu", "显卡", "compute", "cluster", "a100", "h100"]),
    ("experimental", ["实验", "设备", "仪器", "传感器", "湿实验", "部署", "场地", "instrument", "apparatus",
                      "experiment", "lab", "facility"]),
    ("data", ["数据", "样本", "语料", "标注", "dataset", "data"]),
    ("personnel", ["人员", "团队", "工程师", "人力", "staff", "team", "person", "expert", "经验"]),
    ("time", ["时间", "周期", "个月", "deadline", "时间窗", "month", "week", "schedule"]),
    ("other", ["经费", "预算", "资金", "funding", "budget", "grant", "成本"]),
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


_HYPH_BREAK_RE = re.compile(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])")
_ELLIPSIS_RE = re.compile(r"(?:(?:\.\s*){3,}|…+|⋯+)")


def _quote_key(text):
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = s.replace("\u2010", "-").replace("\u2011", "-").replace("\u2013", "-")
    s = s.replace("\u2014", "-").replace("\u2015", "-").replace("\u2212", "-")
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u201e", '"')
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201a", "'")
    s = s.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = _HYPH_BREAK_RE.sub("", s)
    s = _WS_RE.sub(" ", s).strip().lower()
    return s.strip("\"'")


def _ellipsis_parts(q):
    parts = [p.strip() for p in _ELLIPSIS_RE.split(q) if p.strip()]
    if len(parts) < 2:
        return []
    strong = [p for p in parts if len(tokens(p)) >= 2 or len(p) >= 6]
    if not strong:
        return []
    return [p for p in parts if len(p) >= 3 or p in strong]


def quote_match(source_text, quote):
    """Return 'exact' | 'ellipsis_fragments' | 'empty' | 'none'.

    Comparison is NFKC + case-folded + whitespace-collapsed; hyphenated line
    breaks are rejoined. Ellipsis quotes ("..." / "…") are accepted only when
    every kept fragment (>=3 chars) appears in order inside the source.
    """
    q = _quote_key(quote)
    if not q:
        return "empty"
    src = _quote_key(source_text)
    if q in src:
        return "exact"
    parts = _ellipsis_parts(q)
    if parts:
        pos = 0
        ok = True
        for frag in parts:
            idx = src.find(frag, pos)
            if idx < 0:
                ok = False
                break
            pos = idx + len(frag)
        if ok:
            return "ellipsis_fragments"
    return "none"


def quote_found(source_text, quote):
    return quote_match(source_text, quote) not in ("empty", "none")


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


def match_terms(text, terms, idf, n_docs, min_cover=0.6):
    """Keyword substring match, plus significant-token coverage for long criteria."""
    low = str(text or "").lower()
    have = None
    hits = []
    for t in terms:
        term = str(t or "").strip()
        if not term:
            continue
        hit = term.lower() in low
        if not hit and len(term) >= 12:
            sig = {tok for tok in tokens(term) if tok not in _STOP}
            if len(sig) >= 3:
                if have is None:
                    have = set(tokens(text))
                shared = len(sig & have)
                need = max(2, int(math.ceil(len(sig) * min_cover)))
                if len(sig) >= 4:
                    need = min(need, max(3, int(math.ceil(len(sig) * 0.5))))
                if shared >= need:
                    hit = True
        if hit and term not in hits:
            hits.append(term)
    return hits


_STOP = set(
    "的 了 和 与 及 在 对 为 是 以 并 或 等 中 上 下 通过 基于 一种 用于 进行 研究 方法 结果 工作 问题 分析 任务 模型 数据 提出 使用 可以 能够 实现 提升 提高 降低 改善 首次 我们 本文 该 其 此 这 那 一个 不同 以及 相对 相比 关于 面向 针对 "
    "the and for with from that this into using based on of in to is are be as an by we our method methods results paper study data approach model new novel via can may not no than then also such "
    "about above after again all any are because been before being below between both but could did do does doing during each few further had has have having here how if in into itself just more most myself no nor not now off once only or other ought our ours out over own same she should so some such theirs themselves there these they those through too under until up very was we were what when where which while who whom why will with would you your yours papers article articles journal".split()
)


def top_terms(text, idf, n_docs, k=6):
    toks = [t for t in tokens(text) if len(t) >= 2 and t not in _STOP]
    if not toks:
        return []
    tf = Counter(toks)
    default_idf = math.log(n_docs + 1.0) + 1.0 if n_docs else 1.0
    scored = [(tf[t] * idf.get(t, default_idf), t) for t in tf]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [t for _, t in scored[:k]]
