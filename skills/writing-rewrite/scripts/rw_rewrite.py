"""Deterministic rule rewriters: identity, naive baseline and protection-aware guarded floor."""
from __future__ import annotations

import re

from rw_protect import extract_hard, extract_soft
from rw_tells import analyze

NAIVE_SWAPS = [
    ("显著", "明显"), ("提高", "提升"), ("因此", "所以"), ("此外", "另外"),
    ("重要", "关键"), ("表明", "显示"), ("important", "key"), ("shows", "demonstrates"),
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


def _hard_spans(text: str, extra_terms) -> list[tuple[int, int]]:
    hard = extract_hard(text, extra_terms)
    spans: list[tuple[int, int]] = []
    for key in ("numbers", "citations", "quotes", "locators", "terms", "cn_numbers"):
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


def rewrite_text(text: str, mode: str = "guarded", policy: dict | None = None, lang: str | None = None) -> dict:
    policy = policy or {}
    extra_terms = policy.get("extra_terms", [])
    lang_code = _lang_of(text, lang)
    ending = text.strip()[-1:] if text.strip() else ""
    if mode == "identity":
        return {"mode": mode, "text": text, "operations": [], "skipped": []}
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
            repl = h.get("swap", "")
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
        repl = h.get("swap", "")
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
        "policy_version": (policy or {}).get("policy_version", "rw-policy-v2"),
        "drafts": drafts,
        "operations": operations,
        "skipped": skipped,
    }
