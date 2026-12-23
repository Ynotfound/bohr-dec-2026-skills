"""reading-kg evidence binding: confirm a quoted span really occurs in the claimed paragraph.

Location repairs stay inside the claimed paper. A quote that only exists in another
paper is never silently re-attributed; it is reported with a suggestion.
"""
from __future__ import annotations

import re

from kgcorpus import clean_text, identity_name, index_paragraphs, source_map

_IGNORABLE = {"\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad"}
_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_QUOTE_MAP = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u201c": '\"', "\u201d": '\"', "\u201e": '\"', "\u2032": "'", "\u2033": '\"', "\u00b4": "'", "\u0060": "'"}
_WS = set(" \t\r\n\f\v\u00a0\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000")
_WORD = re.compile(r"[a-z0-9]+")


def normalize_with_map(text):
    """Lowercase and fold unicode dashes/quotes/whitespace, keeping a map to the original."""
    out, org = [], []
    prev_space = False
    for i, ch in enumerate(text):
        if ch in _IGNORABLE:
            continue
        if ch in _WS:
            if prev_space:
                continue
            out.append(" ")
            org.append(i)
            prev_space = True
            continue
        prev_space = False
        if ch in _DASHES:
            out.append("-")
            org.append(i)
        elif ch in _QUOTE_MAP:
            out.append(_QUOTE_MAP[ch])
            org.append(i)
        else:
            for c in ch.lower():
                out.append(c)
                org.append(i)
    return "".join(out), org


def normalize_text(text):
    return normalize_with_map(str(text or ""))[0].strip()


class CorpusView:
    """Pre-normalised view of corpus paragraphs for repeated quote lookups."""

    def __init__(self, corpus):
        self.corpus = corpus
        self.paragraphs = list(corpus.get("paragraphs", []))
        self.sources = source_map(corpus)
        self.index = index_paragraphs(corpus)
        self.by_source = {}
        for p in self.paragraphs:
            self.by_source.setdefault(p["source_id"], []).append(p)
        self._norm = {}

    def norm(self, para):
        key = (para["source_id"], para["paragraph_id"])
        if key not in self._norm:
            self._norm[key] = normalize_with_map(para["text"])
        return self._norm[key]

    def paragraph(self, source_id, paragraph_id):
        return self.index.get((source_id, paragraph_id))


def _count_raw(text, sub):
    count = 0
    start = 0
    while True:
        pos = text.find(sub, start)
        if pos < 0:
            return count
        count += 1
        start = pos + max(1, len(sub))


def _match_in(view, para, quote):
    q_raw = str(quote or "").strip()
    text = para["text"]
    if q_raw:
        pos = text.find(q_raw)
        if pos >= 0:
            return {"match": "exact", "char_start": pos, "char_end": pos + len(q_raw), "source_quote": text[pos:pos + len(q_raw)], "occurrences": _count_raw(text, q_raw)}
    q_norm = normalize_text(quote)
    if not q_norm:
        return None
    nt, org = view.norm(para)
    npos = nt.find(q_norm)
    if npos < 0:
        return None
    start = org[npos]
    end = org[npos + len(q_norm) - 1] + 1
    return {"match": "normalized", "char_start": start, "char_end": end, "source_quote": text[start:end], "occurrences": nt.count(q_norm)}


def _tokens(text):
    return {t for t in _WORD.findall(str(text or "").lower()) if len(t) >= 3}


def _best_fuzzy(view, quote, source_id):
    qt = _tokens(quote)
    if not qt:
        return None
    scored = []
    for p in view.paragraphs:
        pt = _tokens(p["text"])
        if not pt:
            continue
        inter = len(qt & pt)
        if inter == 0:
            continue
        score = round(inter / len(qt), 3)
        scored.append((score, p["source_id"] == source_id, p))
    if not scored:
        return None
    scored.sort(key=lambda t: (-t[0], not t[1], t[2]["order"], t[2]["paragraph_id"]))
    score, same_source, p = scored[0]
    if score < 0.34:
        return None
    return {"source_id": p["source_id"], "paragraph_id": p["paragraph_id"], "overlap": score, "same_source": same_source}


def locate_quote(view, source_id, paragraph_id, quote):
    """Locate a quoted span in the corpus; never silently crosses to another paper."""
    res = {
        "status": "unverified",
        "match": "none",
        "diagnostics": [],
        "source_id": str(source_id or ""),
        "paragraph_id": str(paragraph_id or ""),
        "char_start": None,
        "char_end": None,
        "source_quote": None,
    }
    q_raw = str(quote or "").strip()
    if not q_raw:
        res["diagnostics"].append("empty_quote")
        return res
    if len(q_raw) > 400:
        res["diagnostics"].append("quote_longer_than_400_chars")
    if len(q_raw) < 12:
        res["diagnostics"].append("quote_shorter_than_12_chars")
    if res["source_id"] not in view.sources:
        res["diagnostics"].append("source_not_found")
    claimed = view.paragraph(res["source_id"], res["paragraph_id"])
    if claimed is None:
        res["diagnostics"].append("paragraph_not_found")
    if claimed is not None:
        hit = _match_in(view, claimed, quote)
        if hit:
            res.update(hit)
            res["status"] = "verified"
            return res
    same_source, other_source = [], []
    for p in view.paragraphs:
        if (p["source_id"], p["paragraph_id"]) == (res["source_id"], res["paragraph_id"]):
            continue
        hit = _match_in(view, p, quote)
        if not hit:
            continue
        entry = {"source_id": p["source_id"], "paragraph_id": p["paragraph_id"], "hit": hit}
        (same_source if p["source_id"] == res["source_id"] else other_source).append(entry)
    if len(same_source) == 1:
        entry = same_source[0]
        res.update(entry["hit"])
        res["status"] = "repaired"
        res["repaired_from"] = res["paragraph_id"]
        res["paragraph_id"] = entry["paragraph_id"]
        res["diagnostics"].append("paragraph_repaired_unique_match_in_same_source")
        return res
    if len(same_source) > 1:
        res["diagnostics"].append("quote_in_several_paragraphs_of_same_source")
        res["candidates"] = [{"source_id": e["source_id"], "paragraph_id": e["paragraph_id"]} for e in same_source[:5]]
        return res
    if other_source:
        entry = other_source[0]
        hit = entry["hit"]
        res["suggested_source"] = entry["source_id"]
        res["suggested_paragraph"] = entry["paragraph_id"]
        res["suggested_quote"] = hit["source_quote"]
        res["suggested_match"] = hit["match"]
        res["suggested_char_start"] = hit["char_start"]
        res["suggested_char_end"] = hit["char_end"]
        res["diagnostics"].append("quote_in_different_source" if len(other_source) == 1 else "quote_in_several_other_sources")
        return res
    fuzzy = _best_fuzzy(view, quote, res["source_id"])
    if fuzzy:
        res["fuzzy_suggestion"] = fuzzy
        res["diagnostics"].append("quote_not_found_best_candidate_%s" % fuzzy["paragraph_id"])
    else:
        res["diagnostics"].append("quote_not_found")
    return res


def bind_evidence(view, item):
    """Bind evidence fields of a claim dict; returns (bound, ok, raw_location)."""
    data = item if isinstance(item, dict) else {}
    loc = locate_quote(view, data.get("source_id"), data.get("paragraph_id"), data.get("quote"))
    ok = loc["status"] in ("verified", "repaired")
    bound = {
        "status": loc["status"],
        "ok": ok,
        "source_id": loc["source_id"],
        "paragraph_id": loc["paragraph_id"],
        "quote": loc["source_quote"] if ok else clean_text(data.get("quote")),
        "char_start": loc["char_start"],
        "char_end": loc["char_end"],
        "match": loc["match"],
        "diagnostics": loc["diagnostics"],
    }
    if loc.get("repaired_from"):
        bound["repaired_from"] = loc["repaired_from"]
    for key in ("suggested_source", "suggested_paragraph", "suggested_quote", "suggested_match", "candidates", "fuzzy_suggestion"):
        if key in loc:
            bound[key] = loc[key]
    return bound, ok, loc


def name_grounding(view, name, source_id, paragraph_id, quote=""):
    """How a claimed entity name is grounded in its evidence: in_quote / in_paragraph / missing."""
    ident = identity_name(name)
    if not ident:
        return "empty"
    if quote and ident in identity_name(quote):
        return "in_quote"
    para = view.paragraph(source_id, paragraph_id)
    if para is not None and ident in identity_name(para["text"]):
        return "in_paragraph"
    return "missing"
