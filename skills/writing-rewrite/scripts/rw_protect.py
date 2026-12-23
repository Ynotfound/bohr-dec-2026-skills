"""Fidelity protection extraction and comparison (hard facts + soft claim cues)."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from rw_tells import analyze, content_units, mask_spans, soft_mask_spans

NUM_CORE_RE = re.compile(r"(?<![A-Za-z0-9_.])[0-9]+(?:\.[0-9]+)?(?:\s*±\s*[0-9]+(?:\.[0-9]+)?)?(?:\s*[%％‰])?")
UNIT_RE = re.compile(r"[ \t]*(?:mg/L|μg/L|ug/L|g/L|mg/kg|°C|℃|mg|kg|μg|ng|mL|mM|μM|nM|mol|min|MPa|kPa|cm|mm|km|m²|m2|ha|kWh|kW|Hz|rpm|mV|g|L|h|s|d|W|V)(?![A-Za-z0-9])")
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
    u = _nfkc(unit).strip().replace("℃", "°C").replace("μ", "u").replace("µ", "u")
    u = re.sub(r"\s+", "", u)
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


def extract_numbers(text: str) -> list[dict]:
    out = []
    for m in NUM_CORE_RE.finditer(text):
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
            "extra_terms": hard["extra_terms"],
        },
        "soft": soft,
        "soft_window": masked,
    }


def compare(original: str, rewrite: str, extra_terms=None) -> dict:
    hard_o = extract_hard(original, extra_terms)
    hard_r = extract_hard(rewrite, [])
    soft_masked, soft_o = soft_source(original)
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
    for k in sorted(keys_o - keys_r):
        fail("F_NUMBER_MISSING", tok_o.get(k, k))
    for k in sorted(keys_r - keys_o):
        fail("F_NUMBER_ADDED", tok_r.get(k, k))

    ck_o = {x["key"]: x for x in hard_o["citations"]}
    ck_r = {x["key"]: x for x in hard_r["citations"]}
    for k in sorted(ck_o):
        if k not in ck_r:
            fail("F_CITATION_MISSING", ck_o[k]["token"])
    for k in sorted(ck_r):
        if k not in ck_o:
            fail("F_CITATION_ADDED", ck_r[k]["token"])
    for k in sorted(set(ck_o) & set(ck_r)):
        src = ck_o[k]
        anchor_units = content_units(original[max(0, src["start"] - 24):src["start"]])
        if not anchor_units:
            continue
        attached = False
        for r in [x for x in hard_r["citations"] if x["key"] == k]:
            win = _text_key(rewrite[max(0, r["start"] - 20):min(len(rewrite), r["end"] + 2)])
            if len(anchor_units & content_units(win)) / len(anchor_units) >= 0.34:
                attached = True
                break
        if not attached:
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

    mo_o, mo_r = soft_o["modality"], soft_r["modality"]
    if mo_o["plan"] and not mo_r["plan"]:
        fail("F_STATUS_PLAN_ERASED", "原稿的计划/待验证标记在改稿中消失: " + "、".join(sorted(set(mo_o["plan"]))[:4]))
    if not mo_o["done"] and mo_r["done"]:
        fail("F_STATUS_UPGRADED", "原稿无已完成/实证标记，改稿新增: " + "、".join(sorted(set(mo_r["done"]))[:4]))
    if mo_o["done"] and not mo_r["done"]:
        warn("W_EVIDENCE_WEAKENED", "原稿的已完成/实证标记在改稿中消失: " + "、".join(sorted(set(mo_o["done"]))[:4]))
    if mo_o["tentative"] and not mo_r["tentative"]:
        warn("W_TENTATIVE_REMOVED", "原稿的初步/试探性标记消失: " + "、".join(sorted(set(mo_o["tentative"]))[:4]))

    h_o, h_r = soft_o["hedges"], soft_r["hedges"]
    if len(h_r) < len(h_o):
        fail("F_HEDGE_REDUCED", f"限定词由 {len(h_o)} 个减为 {len(h_r)} 个（原稿: {'、'.join(sorted(set(h_o)))}）")
    elif len(h_r) > len(h_o):
        warn("W_HEDGE_ADDED", f"限定词由 {len(h_o)} 个增为 {len(h_r)} 个，核对是否削弱了原结论")
    n_o, n_r = soft_o["negations"], soft_r["negations"]
    if len(n_r) < len(n_o):
        fail("F_NEGATION_DROPPED", f"否定/例外由 {len(n_o)} 处减为 {len(n_r)} 处（原稿: {'、'.join(sorted(set(n_o)))}；改稿: {'、'.join(sorted(set(n_r))) or '无'}）")
    elif len(n_r) > len(n_o):
        fail("F_NEGATION_ADDED", f"否定/例外由 {len(n_o)} 处增为 {len(n_r)} 处（改稿: {'、'.join(sorted(set(n_r)))}）")

    dir_o, dir_r = soft_o["directions"], soft_r["directions"]
    for d in dir_o:
        if d not in dir_r:
            fail("F_DIRECTION_DROPPED", f"方向/作用类线索丢失: {d}")
    for d in dir_r:
        if d not in dir_o:
            fail("F_DIRECTION_ADDED", f"新增原稿没有的方向/作用类线索: {d}")
    sc_o, sc_r = soft_o["scope"], soft_r["scope"]
    for s in sc_o:
        if s not in sc_r:
            fail("F_SCOPE_DROPPED", f"范围/例外量词丢失: {s}")
    for s in sc_r:
        if s not in sc_o:
            fail("F_SCOPE_ADDED", f"新增原稿没有的范围量词: {s}")

    return {
        "failures": failures,
        "warnings": warnings,
        "facts": {
            "numbers": {"total": len(keys_o), "missing": sorted(tok_o.get(k, k) for k in keys_o - keys_r), "added": sorted(tok_r.get(k, k) for k in keys_r - keys_o)},
            "citations": {"total": len(ck_o), "missing": sorted(ck_o[k]["token"] for k in ck_o if k not in ck_r), "added": sorted(ck_r[k]["token"] for k in ck_r if k not in ck_o)},
            "quotes": {"total": len(hard_o["quotes"])},
            "locators": {"total": len(hard_o["locators"])},
            "terms": {"total": len(hard_o["terms"]), "extra": len(hard_o["extra_terms"])},
        },
        "claims": {
            "plan": {"original": sorted(set(mo_o["plan"])), "rewrite": sorted(set(mo_r["plan"]))},
            "done": {"original": sorted(set(mo_o["done"])), "rewrite": sorted(set(mo_r["done"]))},
            "tentative": {"original": sorted(set(mo_o["tentative"])), "rewrite": sorted(set(mo_r["tentative"]))},
            "hedges": {"original": len(h_o), "rewrite": len(h_r)},
            "negations": {"original": len(n_o), "rewrite": len(n_r)},
            "directions": {"original": dir_o, "rewrite": dir_r},
            "scope": {"original": sc_o, "rewrite": sc_r},
        },
        "soft_window": soft_masked,
    }
