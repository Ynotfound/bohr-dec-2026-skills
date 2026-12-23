"""Deterministic rule rewriters: identity, naive baseline, protection-aware guarded floor and wordiness polish."""
from __future__ import annotations

import re

from rw_protect import extract_hard, extract_soft
from rw_tells import analyze

NAIVE_SWAPS = [
    ("显著", "明显"), ("因此", "所以"), ("此外", "另外"),
    ("重要", "关键"), ("表明", "证明"), ("important", "key"), ("shows", "demonstrates"),
]
NEG_BOILERPLATE_RULES = {"zh_summary", "zh_obvious", "en_summary"}


def _lang_of(text: str, lang: str | None = None) -> str:
    if lang in {"zh", "en"}:
        return lang
    return "zh" if len(re.findall(r"[\u4e00-\u9fff]", text)) >= 6 else "en"


def _cleanup(text: str, lang: str, ending: str) -> str:
    t = re.sub(r"[ \t]{2,}", " ", text)
    t = re.sub(r"([，,])(?:\s*[，,])+", r"\1", t)
    t = re.sub(r"[，,]\s*([。！？；])", r"\1", t)
    t = re.sub(r"([。！？；])\s*[，,、]+", r"\1", t)
    t = re.sub(r"([；;])\s*([；;])+", r"\1", t)
    t = re.sub(r"([。])\s*([。])+", r"\1", t)
    t = re.sub(r"^[\s，,、；;：:。]+", "", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    if lang == "en":
        t = re.sub(r"([,;:])(?=[^\s\d])", r"\1 ", t)
        t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+([。！？；，、])", r"\1", t)
    t = t.strip()
    if ending and t and t[-1] not in "。！？.!?；;":
        t = t + ending
    return t


def _sentence_case(text: str, start: int, repl: str) -> str:
    """Keep sentence-initial capitalisation when a lowercase ASCII swap starts a sentence."""
    if not repl or not ("a" <= repl[0] <= "z"):
        return repl
    before = text[:start]
    if not before.strip() or re.search(r"[.!?]\s+$", before) or before.endswith("\n"):
        return repl[0].upper() + repl[1:]
    return repl


def _hard_spans(text: str, extra_terms) -> list[tuple[int, int]]:
    hard = extract_hard(text, extra_terms)
    spans: list[tuple[int, int]] = []
    for key in ("numbers", "citations", "quotes", "locators", "terms", "cn_numbers", "formulas", "code", "urls"):
        for x in hard[key]:
            spans.append((x["start"], x["end"]))
    for term in hard["extra_terms"]:
        idx = text.find(term)
        while idx != -1:
            spans.append((idx, idx + len(term)))
            idx = text.find(term, idx + 1)
    return spans


def _make_guard(work: str, extra_terms):
    hard_spans = _hard_spans(work, extra_terms)

    def guard(h: dict) -> str | None:
        a, b = h["start"], h["end"]
        if any(not (b <= x[0] or a >= x[1]) for x in hard_spans):
            return "skip_protected"
        span = work[a:b]
        repl = h.get("swap", "")
        s_span = extract_soft(span)
        s_repl = extract_soft(repl)
        if len(s_repl["hedges"]) < len(s_span["hedges"]):
            return "skip_protected"
        if len(s_repl["negations"]) < len(s_span["negations"]) and h["rule"] not in NEG_BOILERPLATE_RULES:
            return "skip_protected"
        for key in ("plan", "done", "tentative"):
            if len(s_span["modality"][key]) > len(s_repl["modality"][key]):
                return "skip_protected"
        if s_span["directions"] and not set(s_span["directions"]) <= set(s_repl["directions"]):
            return "skip_protected"
        if s_span["scope"] and not set(s_span["scope"]) <= set(s_repl["scope"]):
            return "skip_protected"
        for key in ("conditions", "comparators", "definitions", "examples"):
            if s_span[key] and not set(s_span[key]) <= set(s_repl[key]):
                return "skip_protected"
        return None

    return guard


_CUE_LIST_KEYS = ("directions", "scope", "conditions", "comparators", "definitions", "examples", "boundary", "negation_classes")


def _cue_ok(span: str, repl: str) -> bool:
    """A polish swap is accepted only when it preserves every cue class of the span and adds none."""
    a = extract_soft(span)
    b = extract_soft(repl)
    if len(b["hedges"]) < len(a["hedges"]) or len(b["negations"]) < len(a["negations"]):
        return False
    for key in ("plan", "done", "tentative"):
        if len(b["modality"][key]) < len(a["modality"][key]):
            return False
    for key in _CUE_LIST_KEYS:
        if a[key] and not set(a[key]) <= set(b[key]):
            return False
        if b[key] and not set(b[key]) <= set(a[key]):
            return False
    if (b["causal"] and not a["causal"]) or (b["consequence"] and not a["consequence"]) or (b["contrast"] and not a["contrast"]):
        return False
    return True


POLISH_RULES = [
    ("en", "polish_wordy", re.compile(r"\bwith regard to\b", re.I), "regarding", "with regard to -> regarding"),
    ("en", "polish_wordy", re.compile(r"\b(?:has|have|had) the ability to\b", re.I), "can", "has the ability to -> can"),
    ("en", "polish_wordy", re.compile(r"\b(?:is|are|was|were|be) able to\b", re.I), "can", "be able to -> can"),
    ("en", "polish_wordy", re.compile(r"\ba considerable number of\b", re.I), "many", "a considerable number of -> many"),
    ("en", "polish_wordy", re.compile(r"\ba large number of\b", re.I), "many", "a large number of -> many"),
    ("en", "polish_wordy", re.compile(r"\b(?:at the present time|at this point in time|at the present moment)\b", re.I), "currently", "at the present time -> currently"),
    ("en", "polish_wordy", re.compile(r"\bprior to\b", re.I), "before", "prior to -> before"),
    ("en", "polish_wordy", re.compile(r"\bin order to\b", re.I), "to", "in order to -> to"),
    ("en", "polish_wordy", re.compile(r"\bdue to the fact that\b", re.I), "because", "due to the fact that -> because"),
    ("en", "polish_wordy", re.compile(r"\b(?:conduct|perform|carry out) an analysis of\b", re.I), "analyze", "conduct/perform/carry out an analysis of -> analyze"),
    ("en", "polish_wordy", re.compile(r"\b(?:conducted|performed|carried out) an analysis of\b", re.I), "analyzed", "conducted/performed/carried out an analysis of -> analyzed"),
    ("en", "polish_wordy", re.compile(r"\bmake a contribution to\b", re.I), "contribute to", "make a contribution to -> contribute to"),
    ("en", "polish_wordy", re.compile(r"\bmade a contribution to\b", re.I), "contributed to", "made a contribution to -> contributed to"),
    ("en", "polish_wordy", re.compile(r"\butili[sz]es\b", re.I), "uses", "utilizes -> uses"),
    ("en", "polish_wordy", re.compile(r"\butili[sz]ed\b", re.I), "used", "utilized -> used"),
    ("en", "polish_wordy", re.compile(r"\butili[sz]ing\b", re.I), "using", "utilizing -> using"),
    ("en", "polish_wordy", re.compile(r"\butili[sz]e\b", re.I), "use", "utilize -> use"),
    ("en", "polish_wordy", re.compile(r"\butili[sz]ation\b", re.I), "use", "utilization -> use"),
    ("zh", "polish_wordy", re.compile(r"由于([^，。；]{1,20}?)的原因"), r"由于\1", "由于X的原因 -> 由于X"),
    ("zh", "polish_wordy", re.compile(r"为了([^，。；]{1,20}?)的目的"), r"为了\1", "为了X的目的 -> 为了X"),
    ("zh", "polish_wordy", re.compile(r"(?:截至目前为止|到目前为止|截止目前)"), "目前", "截至目前为止 -> 目前"),
]


def _apply_polish(base: dict, lang: str, extra_terms) -> dict:
    work = base["text"]
    ops = list(base["operations"])
    skipped = list(base["skipped"])
    polish_ops: list[dict] = []
    for rule_lang, rule_id, rx, tmpl, label in POLISH_RULES:
        if rule_lang != lang:
            continue
        hard = _hard_spans(work, extra_terms)
        cur_score = analyze(work, lang)["score"]
        for m in reversed(list(rx.finditer(work))):
            a, b = m.start(), m.end()
            span = work[a:b]
            repl = _sentence_case(work, a, m.expand(tmpl))
            if any(not (b <= x[0] or a >= x[1]) for x in hard):
                skipped.append({"rule": rule_id, "span": span[:40], "action": "skip_protected"})
                continue
            if not _cue_ok(span, repl):
                skipped.append({"rule": rule_id, "span": span[:40], "action": "skip_cue"})
                continue
            cand = work[:a] + repl + work[b:]
            cand_score = analyze(cand, lang)["score"]
            if cand_score > cur_score:
                skipped.append({"rule": rule_id, "span": span[:40], "action": "skip_tells"})
                continue
            work = cand
            cur_score = cand_score
            polish_ops.append({"rule": rule_id, "action": "polish", "span": span[:60], "replacement": repl[:60], "label": label})
    ops.extend(reversed(polish_ops))
    return {"mode": "polish", "text": work, "operations": ops, "skipped": skipped}


def rewrite_text(text: str, mode: str = "guarded", policy: dict | None = None, lang: str | None = None) -> dict:
    policy = policy or {}
    extra_terms = policy.get("extra_terms", [])
    lang_code = _lang_of(text, lang)
    ending = text.strip()[-1:] if text.strip() else ""
    if mode == "identity":
        return {"mode": mode, "text": text, "operations": [], "skipped": []}
    if mode == "polish":
        return _apply_polish(rewrite_text(text, "guarded", policy, lang), lang_code, extra_terms)
    if mode not in {"naive", "guarded"}:
        raise ValueError(f"unknown rewrite mode: {mode}")
    ana = analyze(text, lang_code)
    if mode == "naive":
        out = text
        ops: list[dict] = []
        for h in sorted(ana["hits"], key=lambda x: (x["start"], x["end"]), reverse=True):
            if not h["deletable"]:
                ops.append({"rule": h["rule"], "action": "keep_manual", "span": h["match"]})
                continue
            repl = _sentence_case(out, h["start"], h.get("swap", ""))
            out = out[:h["start"]] + repl + out[h["end"]:]
            ops.append({"rule": h["rule"], "action": "swap" if repl else "delete", "span": h["match"], "replacement": repl})
        for a, b in NAIVE_SWAPS:
            out = out.replace(a, b)
        ops.append({"rule": "naive_synonym_swap", "action": "swap", "span": "、".join(a for a, _ in NAIVE_SWAPS)})
        ops.reverse()
        return {"mode": mode, "text": _cleanup(out, lang_code, ending), "operations": ops, "skipped": []}
    ops = []
    skipped: list[dict] = []
    work = text
    guard1 = _make_guard(work, extra_terms)
    dup_hits = [h for h in ana["hits"] if h["rule"] == "rep_similar_sentence"]
    for h in sorted(dup_hits, key=lambda x: x["start"], reverse=True):
        decision = guard1(h)
        if decision:
            skipped.append({"rule": h["rule"], "span": h["match"][:40], "action": decision})
            continue
        work = work[:h["start"]] + work[h["end"]:]
        ops.append({"rule": h["rule"], "action": "delete_sentence", "span": h["match"][:60]})
    ana2 = analyze(work, lang_code)
    guard2 = _make_guard(work, extra_terms)
    hits2 = [h for h in ana2["hits"] if h["rule"] != "rep_similar_sentence"]
    local_ops: list[dict] = []
    for h in sorted(hits2, key=lambda x: (x["start"], x["end"]), reverse=True):
        if not h["deletable"]:
            skipped.append({"rule": h["rule"], "span": h["match"], "action": "keep_manual"})
            continue
        decision = guard2(h)
        if decision:
            skipped.append({"rule": h["rule"], "span": h["match"], "action": decision})
            continue
        repl = _sentence_case(work, h["start"], h.get("swap", ""))
        work = work[:h["start"]] + repl + work[h["end"]:]
        local_ops.append({"rule": h["rule"], "action": "swap" if repl else "delete", "span": h["match"], "replacement": repl})
    local_ops.reverse()
    ops.extend(local_ops)
    skipped.reverse()
    return {"mode": mode, "text": _cleanup(work, lang_code, ending), "operations": ops, "skipped": skipped}


def rewrite_case(case: dict, mode: str = "guarded", policy: dict | None = None) -> dict:
    drafts: dict[str, str] = {}
    operations: dict[str, list] = {}
    skipped: dict[str, list] = {}
    for t in case["targets"]:
        res = rewrite_text(t["paragraph"], mode, policy, case.get("language"))
        drafts[t["id"]] = res["text"]
        operations[t["id"]] = res["operations"]
        skipped[t["id"]] = res["skipped"]
    return {
        "case_id": case["case_id"],
        "mode": mode,
        "policy_version": (policy or {}).get("policy_version", "rw-policy-v3"),
        "drafts": drafts,
        "operations": operations,
        "skipped": skipped,
    }
