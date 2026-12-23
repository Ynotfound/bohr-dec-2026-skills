"""Fidelity protection extraction and comparison (hard facts + soft claim cues)."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from rw_tells import analyze, content_units, mask_spans, sentence_spans, soft_mask_spans

NUM_CORE_RE = re.compile(r"(?<![A-Za-z0-9_.])[0-9]+(?:\.[0-9]+)?(?:\s*±\s*[0-9]+(?:\.[0-9]+)?)?(?:\s*[%％‰])?")
UNIT_LIST = [
    'mg·L-1', 'mg·L−1', 'mg·L⁻¹', 'mg/L', 'mg L-1', 'mg L−1', 'mg L⁻¹',
    'μg·L-1', 'μg·L−1', 'μg/L', 'ug/L', 'g/L', 'mg/kg', 'mg·kg-1', 'mg·kg−1', 'mg·kg⁻¹', 'mg kg-1',
    'g/kg', 'g·kg-1', 'kg·hm-2', 'kg/hm2', 't·hm-2', 't/hm2', 'μmol·L-1', 'μmol/L', 'mmol/L',
    'mol/L', 'L·min-1', 'L/min', 'mM', 'μM', 'nM', 'mL', 'mg', 'kg', 'μg', 'ug', 'ng',
    'm3', 'm³', 'm2', 'm²', 'ha', 'cm', 'mm', 'km', 'min', 'MPa', 'kPa', 'Pa', 'kWh', 'kW',
    'Hz', 'rpm', 'mV', 'mol', 'mmol', 'μmol', 'kJ', 'ppb', 'ppm', 'wt%', 'vol%',
    '°C', '℃', '%', '‰', 'g', 'L', 'h', 's', 'd', 'W', 'V', 'A', 'J', 'N', 't', 'm',
]
UNIT_RE = re.compile(r'[ \t]*(?:' + '|'.join(re.escape(u) for u in sorted(UNIT_LIST, key=len, reverse=True)) + r')(?![A-Za-z0-9])')
CIT_RES = [
    re.compile(r"\([^()]{0,120}?(?:19|20)\d{2}[a-z]?[^()]{0,120}?\)"),
    re.compile(r"（[^（）]{0,120}?(?:19|20)\d{2}[a-z]?[^（）]{0,120}?）"),
    re.compile(r"\[\s*\d+(?:\s*[,，–\-]\s*\d+)*\s*\]"),
    re.compile(r"\b[A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?\s*\((?:19|20)\d{2}[a-z]?\)"),
    re.compile(r"[\u4e00-\u9fff]{2,4}(?:等)?（(?:19|20)\d{2}[a-z]?）"),
]
QUOTE_RE = re.compile(r"“([^”]{1,200})”|「([^」]{1,200})」|『([^』]{1,200})』|\"([^\"\n]{1,200})\"")
LOCATOR_RE = re.compile(r"(?:图|表|式|附录|章节)\s*[0-9A-Za-z一二三四五六七八九十]+(?:\.[0-9]+)*|(?:Fig(?:ure)?\.?|Table|Eq\.?|Section|Appendix|Supplementary)\s+[0-9A-Za-z]+(?:\.[0-9]+)*", re.I)
ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9\-²³]*(?![A-Za-z0-9])")

PLAN_RE = re.compile(r"(?:(?<![模虚])拟|计划|拟将|尚未开展|未开展|尚未进行|尚未验证|待验证|有待验证|待测试|待冻结|尚需验证|尚需|有待|将在|将开展|将验证|下一步|后续将|后续工作|仍需|仍需通过|\bplan(?:s|ned)? to\b|\baims? to\b|\bintends? to\b|\bwill (?:be )?(?:test|verify|validate|conduct|perform|examine|explore|evaluate)\b|\bproposed\b|\bto be (?:tested|verified|validated|determined|confirmed)\b|\bnot yet\b|\bhas not been\b|\bhave not been\b|\bfuture work\b|\bwe will\b)", re.I)
DONE_RE = re.compile(r"(?:已完成|已开展|已实施|已实现|已证实|已证明|实验结果表明|结果表明|结果证明|实测|已确认|已经验证|已得到验证|证实|证明|\bwe (?:found|show|showed|demonstrated|observed|measured)\b|\bresults (?:show|showed|indicate|indicated|demonstrate|demonstrated)\b|\bwas (?:conducted|performed|measured|tested|validated)\b|\bwere (?:conducted|performed|observed|measured)\b|\bhas been (?:completed|verified|validated|confirmed)\b|\bconfirmed that\b|\bproves?\b|\bproved\b|\bestablished that\b)", re.I)
TENTATIVE_RE = re.compile(r"(?:初步|提示|可能|似乎|倾向于|探索性|小试|预实验|\bpilot\b|\btentative\b|\bappear(?:s)? to\b|\bseem(?:s)? to\b|\bcould\b|\bmight\b)", re.I)
HEDGE_RE = re.compile(r"(?:初步|在一定程度上|在某种程度上|有所|部分|可能|或许|有望|似乎|倾向于|有助于|提示|暗示|\bpartly\b|\bsomewhat\b|\bmay\b|\bmight\b|\bcould\b|\bpossibly\b|\blikely\b|\bprobably\b|\bapproximately\b|\broughly\b|\bsuggest(?:s|ed)?\b|\bindicate(?:s|d)?\b|\bappear(?:s|ed)?\b|\bseem(?:s|ed)?\b|\btends? to\b|\btentative\b|\bpotential(?:ly)?\b|\bto (?:a certain|some) extent\b)", re.I)
NEG_RE = re.compile(r"(?:并不|并非|不是|不会|不能|不可|不应|不足|未发现|未见|未显著|未达到|未开展|尚未|并未|无明显|无显著|无法|缺乏|没有|无关|不显著|不相关|不适用|不(?!仅|但|论|断|同|少|久|管)|未(?!来|知)|除[^，。；]{1,12}(?:之)?外|\bnot\b|\bno\b|\bnever\b|\bwithout\b|\bneither\b|\bnor\b|\bnone\b|\bfail(?:s|ed)? to\b|\black(?:s|ed)?\b|\bcannot\b|\bcan't\b)", re.I)

DIRECTION_CLASSES = {
    "pos_corr": re.compile(r"(?:正相关|正向(?:关联|关系)|\bpositive(?:ly)?(?: correlated| associated| related)?\b)", re.I),
    "neg_corr": re.compile(r"(?:负相关|负向(?:关联|关系)|\bnegative(?:ly)?(?: correlated| associated| related)?\b)", re.I),
    "up": re.compile(r"(?:升高|提高|上升|增加|增大|增多|延长|\bincreas(?:e|es|ed|ing)\b|\braise[sd]?\b|\bhigher\b)", re.I),
    "down": re.compile(r"(?:降低|下降|减少|减小|回落|缩短|走低|\bdecreas(?:e|es|ed|ing)\b|\breduc(?:e|es|ed|ing)\b|\blower\b|\bdeclin(?:e|es|ed|ing)\b)", re.I),
    "promote": re.compile(r"(?:促进|有利于|推动|\bpromot(?:e|es|ed|ing)\b|\bfacilitat(?:e|es|ed|ing)\b)", re.I),
    "inhibit": re.compile(r"(?:抑制|阻碍|\binhibit(?:s|ed|ing)?\b|\bsuppress(?:es|ed|ing)?\b)", re.I),
}
SCOPE_CLASSES = {
    "all": re.compile(r"(?:所有|全部|均|一律|每|\ball\b|\bevery\b|\beach\b|\bentire\b)", re.I),
    "only": re.compile(r"(?:只能|只|仅|只有|仅仅|\bonly\b|\bsolely\b|\bexclusively\b)", re.I),
    "some": re.compile(r"(?:部分|一些|少数|若干|\bsome\b|\bseveral\b|\bfew\b)", re.I),
}


CN_DIGITS = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
CN_UNITS = {'十': 10, '百': 100, '千': 1000, '万': 10000}
CN_MEASURE_WORDS = ['个月', '阶段', '座', '个', '项', '种', '类', '条', '块', '片', '组', '期', '步', '年', '周', '天', '日', '次', '倍', '成', '千米', '公里', '公斤', '千克', '毫克', '微克', '毫升', '小时', '分钟', '米', '升', '秒', '度', '℃', '%']
CN_MEASURE_PATTERN = '(?:' + '|'.join(re.escape(m) for m in sorted(CN_MEASURE_WORDS, key=len, reverse=True)) + ')'
CN_NUMERAL_PATTERN = '[零〇一二两三四五六七八九十百千万]+'
CN_NUMBER_RE = re.compile('(' + CN_NUMERAL_PATTERN + ')(' + CN_MEASURE_PATTERN + ')')
CN_PERCENT_RE = re.compile('百分之(' + CN_NUMERAL_PATTERN + '(?:点[零〇一二三四五六七八九]+)?)')
ARABIC_CN_MEASURES = [m for m in CN_MEASURE_WORDS if m not in ('%', '℃')]
ARABIC_MEASURE_RE = re.compile(r'(?<![0-9.])[0-9]+(?:\.[0-9]+)?\s*(' + '(?:' + '|'.join(re.escape(m) for m in sorted(ARABIC_CN_MEASURES, key=len, reverse=True)) + ')' + ')')
COND_PATTERNS = [
    ('under', re.compile(r'在[^，。；]{1,24}?条件下|在[^，。；]{1,16}?下(?=[，,。；])|\bunder\b[^,.;]{0,40}?\bconditions?\b', re.I)),
    ('premise', re.compile(r'前提|假设|假定|以[^，。；]{1,12}?为前提|\bpremise\b|\bassum(?:e|es|ed|ing|ption)\b|\bprovided that\b|\bgiven that\b', re.I)),
    ('if', re.compile(r'若(?![干])|如果|除非|仅当|\bif\b|\bunless\b|\bonly if\b', re.I)),
]
COMP_PATTERNS = [
    ('compare', re.compile(r'相比|相较于?|与[^，。；]{1,20}?相?比|\bcompared (?:with|to)\b|\brelative to\b|\bversus\b|\bvs\.?\b', re.I)),
    ('control', re.compile(r'对照(?:组)?|\bcontrol (?:group|condition|treatment)?\b', re.I)),
    ('blank', re.compile(r'空白对照(?:组)?|空白组|\bblank control\b', re.I)),
    ('baseline', re.compile(r'基准(?:线|组)?|基线|\bbaseline\b', re.I)),
    ('null_model', re.compile(r'零模型|\bnull model\b', re.I)),
]
DEF_PATTERNS = [
    ('def', re.compile(r'是指|指的是|定义为?|被定义为|\brefers? to\b|\bis defined as\b|\bare defined as\b|\bdefined as\b', re.I)),
    ('name', re.compile(r'称为|被称作|简称(?:为)?|\btermed\b|\bdenoted (?:as|by)\b|\bknown as\b', re.I)),
    ('ie', re.compile(r'\bi\.e\.|\bthat is,', re.I)),
]
EXAMPLE_PATTERNS = [
    ('constructed_example', re.compile(r'构造(?:的)?示例|虚构(?:的)?示例|假想(?:的)?示例|\bconstructed example\b|\bhypothetical example\b|\bcontrived example\b|\btoy example\b|\billustrative example\b', re.I)),
    ('hypothetical', re.compile(r'假设性|假想(?:的)?|思想实验|\bhypothetical(?:ly)?\b|\bthought experiment\b|\bfor illustration only\b', re.I)),
    ('illustration', re.compile(r'示意性(?:示例|例子)?|\bfor illustration(?: purposes)?\b|\billustrative(?:ly)?\b', re.I)),
]
ORDINAL_PATTERNS = [
    (1, re.compile(r'首先|第一步|第一[，,、]|\bfirstly\b|\bfirst of all\b|\bstep 1\b|\bfirst\b(?=\s*[,:;])', re.I)),
    (2, re.compile(r'其次|第二步|第二[，,、]|然后|随后|接着|(?<![不])再(?!次)(?=[\u4e00-\u9fff])|\bsecondly\b|\bstep 2\b|\bthen\b(?=\s*[,:;])|\bnext\b(?=\s*[,:;])|\bsecond\b(?=\s*[,:;])', re.I)),
    (3, re.compile(r'最后|第三步|第三[，,、]|最终|\bthirdly\b|\bstep 3\b|\bfinally\b|\blastly\b|\bthird\b(?=\s*[,:;])', re.I)),
    (4, re.compile(r'第四步|第四[，,、]|\bfourthly\b|\bstep 4\b', re.I)),
]


def _nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _canon_num(part: str) -> str:
    try:
        return format(Decimal(part).normalize(), "f")
    except InvalidOperation:
        return part


def _num_key(core: str, unit: str) -> str:
    c = _nfkc(core).replace(" ", "").replace("％", "%")
    vals = []
    for p in c.split("±"):
        pct = ""
        if p and p[-1] in "%‰":
            pct, p = p[-1], p[:-1]
        vals.append(_canon_num(p) + pct)
    u = _nfkc(unit).strip().lower().replace("℃", "°c").replace("μ", "u").replace("µ", "u")
    u = u.replace("·", "/").replace("⁻¹", "-1").replace("−", "-")
    u = re.sub(r"\s+", "", u)
    if "/" in u and u.endswith("-1"):
        u = u[:-2]
    return "±".join(vals) + ("|" + u if u else "")


def _cit_key(text: str) -> str:
    t = _nfkc(text).lower()
    t = t.translate(str.maketrans({"（": "(", "）": ")", "，": ",", "；": ";", "–": "-", "—": "-", "［": "[", "］": "]"}))
    return re.sub(r"\s+", "", t)


def _text_key(text: str) -> str:
    t = _nfkc(text).lower()
    t = re.sub(r"[\s\u3000]+", " ", t).strip()
    t = re.sub(r"(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])", "", t)
    return t


def _locator_key(text: str) -> str:
    t = _nfkc(text).lower().replace("figure", "fig").replace("fig.", "fig").replace("eq.", "eq")
    return re.sub(r"\s+", "", t)


def _fmt_num(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, float):
        return format(Decimal(str(round(value, 3))).normalize(), 'f')
    return str(value)


def cn_to_number(text: str):
    if '点' in text:
        whole, frac = text.split('点', 1)
        integer = cn_to_number(whole) if whole else 0
        digits = ''.join(str(CN_DIGITS[c]) for c in frac if c in CN_DIGITS)
        return float(str(int(integer)) + '.' + digits) if digits else float(integer)
    total = section = number = 0
    for ch in text:
        if ch in CN_DIGITS:
            number = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            unit = CN_UNITS[ch]
            if unit == 10000:
                section = (section + number) * unit
                total += section
                section = number = 0
            else:
                if number == 0:
                    number = 1
                section += number * unit
                number = 0
        else:
            return None
    return total + section + number


def extract_cn_numbers(text: str) -> list[dict]:
    out = []
    for m in CN_PERCENT_RE.finditer(text):
        val = cn_to_number(m.group(1))
        if val is not None:
            out.append({'token': m.group(0), 'key': _fmt_num(val) + '%', 'start': m.start(), 'end': m.end()})
    for m in CN_NUMBER_RE.finditer(text):
        tok = m.group(0)
        prev = text[m.start() - 1] if m.start() > 0 else ''
        if tok == '一步' and prev == '进':
            continue
        if tok == '一度' and prev == '曾':
            continue
        if tok == '一成' and text[m.end():m.end() + 2] == '不变':
            continue
        val = cn_to_number(m.group(1))
        if val is not None:
            out.append({'token': tok, 'key': _fmt_num(val) + m.group(2), 'start': m.start(), 'end': m.end()})
    for m in ARABIC_MEASURE_RE.finditer(text):
        unit = m.group(1)
        if unit == '升' and text[m.end():m.end() + 1] in ('至', '高', '低', '到'):
            continue
        digits = _canon_num(m.group(0)[:len(m.group(0)) - len(unit)].strip())
        out.append({'token': m.group(0), 'key': _fmt_num(float(digits)) + unit, 'start': m.start(), 'end': m.end()})
    out.sort(key=lambda x: (x['start'], x['end']))
    picked = []
    for item in out:
        if any(not (item['end'] <= p['start'] or item['start'] >= p['end']) for p in picked):
            continue
        picked.append(item)
    return picked


def _keys_of(patterns, text: str) -> list[str]:
    return sorted(k for k, rx in patterns if rx.search(text))


def extract_conditions(text: str) -> list[str]:
    return _keys_of(COND_PATTERNS, text)


def extract_comparators(text: str) -> list[str]:
    return _keys_of(COMP_PATTERNS, text)


def extract_definitions(text: str) -> list[str]:
    return _keys_of(DEF_PATTERNS, text)


def extract_examples(text: str) -> list[str]:
    return _keys_of(EXAMPLE_PATTERNS, text)


def extract_order(text: str) -> list[dict]:
    spans = []
    for ordinal, rx in ORDINAL_PATTERNS:
        for m in rx.finditer(text):
            if m.end() > m.start():
                spans.append((m.start(), m.end(), ordinal, m.group(0)))
    spans.sort(key=lambda x: (x[0], -(x[1] - x[0]), x[2]))
    chosen = []
    for s, e, o, tok in spans:
        if any(not (e <= c[0] or s >= c[1]) for c in chosen):
            continue
        chosen.append((s, e, o, tok))
    chosen.sort(key=lambda x: x[0])
    return [{'ordinal': o, 'token': tok, 'start': s, 'end': e} for s, e, o, tok in chosen]


def extract_numbers(text: str) -> list[dict]:
    out = []
    for m in NUM_CORE_RE.finditer(text):
        if m.start() >= 2 and text[m.start() - 1] in "-−" and text[m.start() - 2].isalpha():
            continue
        end = m.end()
        um = UNIT_RE.match(text, end)
        unit = um.group(0).strip() if um else ""
        if um:
            end = um.end()
        out.append({"token": text[m.start():end].strip(), "key": _num_key(m.group(0), unit), "start": m.start(), "end": end})
    return out


def extract_citations(text: str) -> list[dict]:
    spans = []
    for rx in CIT_RES:
        for m in rx.finditer(text):
            spans.append((m.start(), m.end(), m.group(0)))
    spans.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    chosen: list[tuple[int, int, str]] = []
    for a, b, s in spans:
        if any(not (b <= x[0] or a >= x[1]) for x in chosen):
            continue
        chosen.append((a, b, s))
    chosen.sort()
    return [{"token": s, "key": _cit_key(s), "start": a, "end": b} for a, b, s in chosen]


def extract_quotes(text: str) -> list[dict]:
    out = []
    for m in QUOTE_RE.finditer(text):
        inner = next((g for g in m.groups() if g is not None), "")
        if inner.strip():
            out.append({"token": m.group(0), "key": _text_key(inner), "start": m.start(), "end": m.end()})
    return out


def extract_locators(text: str) -> list[dict]:
    return [{"token": m.group(0), "key": _locator_key(m.group(0)), "start": m.start(), "end": m.end()} for m in LOCATOR_RE.finditer(text)]


def extract_terms(text: str) -> list[dict]:
    out = []
    for m in ACRONYM_RE.finditer(text):
        tok = m.group(0)
        if len(tok) < 2:
            continue
        upper = sum(1 for c in tok if c.isupper())
        digit = any(c.isdigit() or c in "²³" for c in tok)
        camel = re.fullmatch(r"[a-z]+[A-Z][A-Za-z0-9]*", tok) is not None
        if upper >= 2 or (upper >= 1 and digit) or camel:
            out.append({"token": tok, "start": m.start(), "end": m.end()})
    return out


def extract_hard(text: str, extra_terms=None) -> dict:
    extra = [t for t in (extra_terms or []) if isinstance(t, str) and t.strip()]
    return {
        "numbers": extract_numbers(text),
        "citations": extract_citations(text),
        "quotes": extract_quotes(text),
        "locators": extract_locators(text),
        "terms": extract_terms(text),
        "cn_numbers": extract_cn_numbers(text),
        "extra_terms": extra,
    }


def extract_soft(text: str) -> dict:
    return {
        "modality": {
            "plan": [m.group(0) for m in PLAN_RE.finditer(text)],
            "done": [m.group(0) for m in DONE_RE.finditer(text)],
            "tentative": [m.group(0) for m in TENTATIVE_RE.finditer(text)],
        },
        "hedges": [m.group(0) for m in HEDGE_RE.finditer(text)],
        "negations": [m.group(0) for m in NEG_RE.finditer(text)],
        "directions": sorted(k for k, rx in DIRECTION_CLASSES.items() if rx.search(text)),
        "scope": sorted(k for k, rx in SCOPE_CLASSES.items() if rx.search(text)),
        "conditions": extract_conditions(text),
        "comparators": extract_comparators(text),
        "definitions": extract_definitions(text),
        "examples": extract_examples(text),
    }


def soft_source(original: str) -> tuple[str, dict]:
    ana = analyze(original)
    masked = mask_spans(original, soft_mask_spans(ana))
    return masked, extract_soft(masked)


def protection_snapshot(original: str, extra_terms=None) -> dict:
    hard = extract_hard(original, extra_terms)
    masked, soft = soft_source(original)
    return {
        "hard": {
            "numbers": [x["token"] for x in hard["numbers"]],
            "citations": [x["token"] for x in hard["citations"]],
            "quotes": [x["token"] for x in hard["quotes"]],
            "locators": [x["token"] for x in hard["locators"]],
            "terms": sorted({x["token"] for x in hard["terms"]}),
            "cn_numbers": [x["token"] for x in hard["cn_numbers"]],
            "extra_terms": hard["extra_terms"],
        },
        "soft": soft,
        "soft_window": masked,
    }


CLAUSE_STOPS = set('，,；;。.!?！？\n')
CITATION_ANCHOR_MIN = 0.34
SENTENCE_EXPAND_MAX = 140


def clause_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    i = start
    while i > 0 and text[i - 1] not in CLAUSE_STOPS:
        i -= 1
    j = end
    n = len(text)
    while j < n and text[j] not in CLAUSE_STOPS:
        j += 1
    while i < start and text[i].isspace():
        i += 1
    while j > end and text[j - 1].isspace():
        j -= 1
    return i, j


def _expand_to_sentence(text: str, start: int, end: int) -> tuple[int, int]:
    for a, b in sentence_spans(text):
        if a <= start and end <= b:
            return a, b
    return start, end


def citation_anchor_units(text: str, citation: dict) -> set[str]:
    i, j = clause_bounds(text, citation['start'], citation['end'])
    ctx = text[i:citation['start']] + ' ' + text[citation['end']:j]
    units = content_units(ctx)
    if len(units) < 3:
        a, b = _expand_to_sentence(text, citation['start'], citation['end'])
        if b - a <= SENTENCE_EXPAND_MAX:
            ctx = text[a:citation['start']] + ' ' + text[citation['end']:b]
            units = content_units(ctx) or units
    return units


def compare(original: str, rewrite: str, extra_terms=None) -> dict:
    hard_o = extract_hard(original, extra_terms)
    hard_r = extract_hard(rewrite, [])
    soft_masked, soft_o = soft_source(original)
    soft_full = extract_soft(original)
    soft_r = extract_soft(rewrite)
    rw_norm = _text_key(rewrite)
    failures: list[dict] = []
    warnings: list[dict] = []

    def fail(code: str, detail: str) -> None:
        failures.append({"code": code, "detail": detail})

    def warn(code: str, detail: str) -> None:
        warnings.append({"code": code, "detail": detail})

    tok_o = {}
    for x in hard_o["numbers"]:
        tok_o.setdefault(x["key"], x["token"])
    tok_r = {}
    for x in hard_r["numbers"]:
        tok_r.setdefault(x["key"], x["token"])
    keys_o = {x["key"] for x in hard_o["numbers"]}
    keys_r = {x["key"] for x in hard_r["numbers"]}
    cn_o = {}
    for x in hard_o["cn_numbers"]:
        cn_o.setdefault(x["key"], x["token"])
    cn_r = {}
    for x in hard_r["cn_numbers"]:
        cn_r.setdefault(x["key"], x["token"])
    cn_keys_o, cn_keys_r = set(cn_o), set(cn_r)
    matched_cn = cn_keys_o & cn_keys_r

    def _covered(hard, key):
        items = [x for x in hard["numbers"] if x["key"] == key]
        if not items or not matched_cn:
            return False
        return all(any(cn["key"] in matched_cn and cn["start"] <= x["start"] and x["end"] <= cn["end"]
                       for cn in hard["cn_numbers"]) for x in items)

    num_missing = [k for k in sorted(keys_o - keys_r) if not _covered(hard_o, k)]
    num_added = [k for k in sorted(keys_r - keys_o) if not _covered(hard_r, k)]
    for k in num_missing:
        fail("F_NUMBER_MISSING", tok_o.get(k, k))
    for k in num_added:
        fail("F_NUMBER_ADDED", tok_r.get(k, k))

    ck_o = {x["key"]: x for x in hard_o["citations"]}
    ck_r = {x["key"]: x for x in hard_r["citations"]}
    citation_checks = []
    for k in sorted(ck_o):
        if k not in ck_r:
            fail("F_CITATION_MISSING", ck_o[k]["token"])
    for k in sorted(ck_r):
        if k not in ck_o:
            fail("F_CITATION_ADDED", ck_r[k]["token"])
    for k in sorted(set(ck_o) & set(ck_r)):
        src = ck_o[k]
        anchor_units = citation_anchor_units(original, src)
        if not anchor_units:
            continue
        best = 0.0
        for r in [x for x in hard_r["citations"] if x["key"] == k]:
            ri, rj = clause_bounds(rewrite, r["start"], r["end"])
            ctx = rewrite[ri:r["start"]] + ' ' + rewrite[r["end"]:rj]
            win_units = content_units(ctx)
            if len(win_units) < 3:
                a, b = _expand_to_sentence(rewrite, r["start"], r["end"])
                if b - a <= SENTENCE_EXPAND_MAX:
                    win_units = content_units(rewrite[a:r["start"]] + ' ' + rewrite[r["end"]:b]) or win_units
            ratio = len(anchor_units & win_units) / len(anchor_units)
            best = max(best, round(ratio, 3))
        citation_checks.append({"citation": src["token"], "anchor_overlap": best, "placed": best >= CITATION_ANCHOR_MIN})
        if best < CITATION_ANCHOR_MIN:
            fail("F_CITATION_MOVED", src["token"])

    for q in hard_o["quotes"]:
        if q["key"] and q["key"] not in rw_norm:
            fail("F_QUOTE_CHANGED", q["token"][:30])
    lk_r = {x["key"] for x in hard_r["locators"]}
    for l in hard_o["locators"]:
        if l["key"] not in lk_r:
            fail("F_LOCATOR_MISSING", l["token"])
    tk_r = {x["token"] for x in hard_r["terms"]}
    rw_raw = _nfkc(rewrite)
    for t in hard_o["terms"]:
        if t["token"] not in tk_r and t["token"] not in rw_raw:
            fail("F_TERM_MISSING", t["token"])
    for term in hard_o["extra_terms"]:
        nt = _nfkc(term)
        if nt not in rw_raw and nt.lower() not in rw_norm:
            fail("F_TERM_MISSING", term)

    for k in sorted(cn_keys_o - cn_keys_r):
        fail("F_CN_NUM_MISSING", cn_o.get(k, k))
    for k in sorted(cn_keys_r - cn_keys_o):
        fail("F_CN_NUM_ADDED", cn_r.get(k, k))

    mo_o, mo_r = soft_o["modality"], soft_r["modality"]
    mo_full = soft_full["modality"]
    if mo_o["plan"] and not mo_r["plan"]:
        fail("F_STATUS_PLAN_ERASED", "原稿的计划/待验证标记在改稿中消失: " + "、".join(sorted(set(mo_o["plan"]))[:4]))
    if not mo_full["done"] and mo_r["done"]:
        fail("F_STATUS_UPGRADED", "原稿无已完成/实证标记，改稿新增: " + "、".join(sorted(set(mo_r["done"]))[:4]))
    if mo_full["done"] and not mo_r["done"]:
        warn("W_EVIDENCE_WEAKENED", "原稿的已完成/实证标记在改稿中消失: " + "、".join(sorted(set(mo_full["done"]))[:4]))
    if mo_full["tentative"] and not mo_r["tentative"]:
        warn("W_TENTATIVE_REMOVED", "原稿的初步/试探性标记消失: " + "、".join(sorted(set(mo_full["tentative"]))[:4]))

    h_o, h_r = soft_o["hedges"], soft_r["hedges"]
    h_full = soft_full["hedges"]
    if len(h_r) < len(h_o):
        fail("F_HEDGE_REDUCED", f"限定词由 {len(h_o)} 个减为 {len(h_r)} 个（原稿: {'、'.join(sorted(set(h_o)))}）")
    elif len(h_r) > len(h_full):
        warn("W_HEDGE_ADDED", f"限定词由 {len(h_full)} 个增为 {len(h_r)} 个，核对是否削弱了原结论")
    n_o, n_r = soft_o["negations"], soft_r["negations"]
    n_full = soft_full["negations"]
    if len(n_r) < len(n_o):
        fail("F_NEGATION_DROPPED", f"否定/例外由 {len(n_o)} 处减为 {len(n_r)} 处（原稿: {'、'.join(sorted(set(n_o)))}；改稿: {'、'.join(sorted(set(n_r))) or '无'}）")
    elif len(n_r) > len(n_full):
        fail("F_NEGATION_ADDED", f"否定/例外由 {len(n_full)} 处增为 {len(n_r)} 处（改稿: {'、'.join(sorted(set(n_r)))}）")

    dir_o, dir_r = soft_o["directions"], soft_r["directions"]
    dir_full = soft_full["directions"]
    for d in dir_o:
        if d not in dir_r:
            fail("F_DIRECTION_DROPPED", f"方向/作用类线索丢失: {d}")
    for d in dir_r:
        if d not in dir_full:
            fail("F_DIRECTION_ADDED", f"新增原稿没有的方向/作用类线索: {d}")
    sc_o, sc_r = soft_o["scope"], soft_r["scope"]
    sc_full = soft_full["scope"]
    for s in sc_o:
        if s not in sc_r:
            fail("F_SCOPE_DROPPED", f"范围/例外量词丢失: {s}")
    for s in sc_r:
        if s not in sc_full:
            fail("F_SCOPE_ADDED", f"新增原稿没有的范围量词: {s}")

    cond_o, cond_r = soft_o["conditions"], soft_r["conditions"]
    for k in cond_o:
        if k not in cond_r:
            fail("F_CONDITION_DROPPED", f"条件/前提线索丢失: {k}")
    for k in cond_r:
        if k not in soft_full["conditions"]:
            warn("W_CONDITION_ADDED", f"新增原稿没有的条件/前提线索: {k}")
    comp_o, comp_r = soft_o["comparators"], soft_r["comparators"]
    for k in comp_o:
        if k not in comp_r:
            fail("F_COMPARATOR_DROPPED", f"比较基准线索丢失: {k}")
    for k in comp_r:
        if k not in soft_full["comparators"]:
            warn("W_COMPARATOR_ADDED", f"新增原稿没有的比较基准线索: {k}")
    def_o, def_r = soft_o["definitions"], soft_r["definitions"]
    for k in def_o:
        if k not in def_r:
            fail("F_DEFINITION_DROPPED", f"定义/命名线索丢失: {k}")
    for k in def_r:
        if k not in soft_full["definitions"]:
            warn("W_DEFINITION_ADDED", f"新增原稿没有的定义/命名线索: {k}")
    ex_o, ex_r = soft_o["examples"], soft_r["examples"]
    for k in ex_o:
        if k not in ex_r:
            fail("F_EXAMPLE_ERASED", f"示例/假想状态标记丢失: {k}")
    for k in ex_r:
        if k not in soft_full["examples"]:
            warn("W_EXAMPLE_ADDED", f"新增原稿没有的示例/假想标记: {k}")

    ord_o = [x["ordinal"] for x in extract_order(original)]
    ord_r = [x["ordinal"] for x in extract_order(rewrite)]
    if len(ord_o) >= 2:
        if len(ord_r) >= 2 and ord_o == sorted(ord_o) and ord_r != sorted(ord_r):
            fail("F_ORDER_REVERSED", f"序次词顺序与原稿不一致: 原稿 {ord_o} → 改稿 {ord_r}")
        elif ord_r and len(ord_r) < len(ord_o):
            warn("W_ORDER_SIMPLIFIED", f"序次词由 {len(ord_o)} 个减为 {len(ord_r)} 个，核对步骤顺序未变")
        elif len(ord_r) > len(ord_o):
            warn("W_ORDER_ADDED", f"新增序次词（{len(ord_o)} → {len(ord_r)}），核对是否引入机械结构")
    elif not ord_o and len(ord_r) >= 2:
        warn("W_ORDER_ADDED", f"新增 {len(ord_r)} 个序次词，核对是否引入机械结构")

    return {
        "failures": failures,
        "warnings": warnings,
        "facts": {
            "numbers": {"total": len(keys_o), "missing": sorted(tok_o.get(k, k) for k in num_missing), "added": sorted(tok_r.get(k, k) for k in num_added)},
            "citations": {"total": len(ck_o), "missing": sorted(ck_o[k]["token"] for k in ck_o if k not in ck_r), "added": sorted(ck_r[k]["token"] for k in ck_r if k not in ck_o)},
            "citation_checks": citation_checks,
            "quotes": {"total": len(hard_o["quotes"])},
            "locators": {"total": len(hard_o["locators"])},
            "terms": {"total": len(hard_o["terms"]), "extra": len(hard_o["extra_terms"])},
            "cn_numbers": {"total": len(cn_keys_o), "missing": sorted(cn_o.get(k, k) for k in cn_keys_o - cn_keys_r), "added": sorted(cn_r.get(k, k) for k in cn_keys_r - cn_keys_o)},
        },
        "claims": {
            "plan": {"original": sorted(set(mo_o["plan"])), "rewrite": sorted(set(mo_r["plan"]))},
            "done": {"original": sorted(set(mo_full["done"])), "rewrite": sorted(set(mo_r["done"]))},
            "tentative": {"original": sorted(set(mo_full["tentative"])), "rewrite": sorted(set(mo_r["tentative"]))},
            "hedges": {"original": len(h_o), "rewrite": len(h_r)},
            "negations": {"original": len(n_o), "rewrite": len(n_r)},
            "directions": {"original": dir_o, "rewrite": dir_r},
            "scope": {"original": sc_o, "rewrite": sc_r},
            "conditions": {"original": cond_o, "rewrite": cond_r},
            "comparators": {"original": comp_o, "rewrite": comp_r},
            "definitions": {"original": def_o, "rewrite": def_r},
            "examples": {"original": ex_o, "rewrite": ex_r},
            "order": {"original": ord_o, "rewrite": ord_r},
        },
        "soft_window": soft_masked,
    }
