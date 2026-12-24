"""Claim extraction, source-to-reference matching and citation-support judgment.

The module separates three questions that are easy to conflate:
  1. does the citation target exist in the reference list? (C01/D06, reported by rc_rules)
  2. is the cited source reliable and which version is authoritative? (R01-R04)
  3. does the cited source text actually support the claim wording? (S01-S08, E01-E03, U01-U02)

Support verdicts compare the claim sentence with verbatim sentences of the
available source text. When no source text is available the verdict is
"undetermined" and the finding requires manual review; nothing is invented.
"""
from __future__ import annotations

import re
from collections import defaultdict

from rc_io import find_spans, locate_span, split_sentences, dedupe, _as_list
from rc_text import content_set, strength_features, direction_opposites, negation_count
from rc_numbers import extract_quantities, statement_features, p_side, _canon_float
from rc_model import make_finding, evidence_item, VERDICT_ZH, map_enum, VERDICT_ALIASES, sha256_text
import rc_citations as rc_cit

VERSION = "1.0.0"

DECL_SECTIONS = {"references", "funding", "data_availability", "code_availability", "conflict", "ethics",
                 "author_contributions", "acknowledgements", "supplementary"}
NAMED_CLASSES = ("pvalue", "percent", "sample_size", "effect", "mean_sd", "fraction", "combo_count_percent")
EXPLICIT_VERSION_RE = re.compile(r"\bpreprint|pre-print|medrxiv|biorxiv|arxiv|posted\s+preprint\b|预印本", re.I)
SELF_REF_RE = re.compile(r"\b(we|our|us|this\s+study|this\s+cohort|the\s+present\s+study|in\s+this\s+analysis)\b", re.I)


def _first_in(d, keys, default=None):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v
    return default


def _norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


# ---------------------------------------------------------------------------
# Claims
# ---------------------------------------------------------------------------

def _parse_input_cites(value):
    out = []
    if value is None:
        return out
    if isinstance(value, bool):
        return out
    if isinstance(value, int):
        return [str(value)]
    if isinstance(value, str):
        toks = re.findall(r"[A-Za-z]{0,3}\d{1,4}[A-Za-z0-9_]*", value)
        if toks:
            return dedupe(toks)
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        for v in value:
            out.extend(_parse_input_cites(v))
        return dedupe(out)
    if isinstance(value, dict):
        for k in ("ref_id", "id", "number", "ref", "reference", "index"):
            if k in value:
                out.extend(_parse_input_cites(value[k]))
        return dedupe(out)
    return out


def _structured_claim_fields(item, idx):
    if isinstance(item, str):
        return {"id": None, "quote": item.strip(), "cites": [], "claim_type": None, "facet": None}
    if not isinstance(item, dict):
        return {"id": None, "quote": str(item), "cites": [], "claim_type": None, "facet": None}
    quote = _first_in(item, ("quote", "text", "claim", "statement", "sentence", "content", "passage", "assertion", "span"))
    if isinstance(quote, dict):
        quote = _first_in(quote, ("quote", "text", "content", "sentence"))
    quote = (quote or "").strip() if isinstance(quote, str) else ""
    cites = _parse_input_cites(_first_in(item, ("refs", "ref_ids", "references", "citations", "citation_numbers",
                                                "ref", "ref_id", "reference", "cites", "citation", "supported_by")))
    cid = _first_in(item, ("claim_id", "id", "item_id", "key"))
    ctype = _first_in(item, ("claim_type", "type", "kind", "category"))
    facet = _first_in(item, ("facet", "review_facet", "dimension"))
    return {"id": cid, "quote": quote, "cites": cites,
            "claim_type": str(ctype) if ctype else None, "facet": str(facet) if facet else None}


def _resolve_input_ref_token(tok, refs, ref_num_map):
    t = str(tok).strip()
    if not t:
        return None
    low = t.lower()
    for r in refs:
        if str(r.get("ref_id", "")).lower() == low:
            return r["ref_id"]
    digits = re.findall(r"\d+", t)
    if digits:
        d = digits[0]
        if d in ref_num_map:
            return ref_num_map[d]
    return None


def _claim_type_for(section_kind, strength):
    if strength["causal"] and (strength["strong"] or strength["efficacy"]):
        return "causal_claim"
    if strength["strong"]:
        return "strong_claim"
    return {
        "abstract": "abstract_statement",
        "conclusion": "conclusion_statement",
        "results": "own_result",
        "methods": "method_statement",
        "introduction": "background_claim",
        "discussion": "discussion_claim",
        "limitations": "limitation_statement",
    }.get(section_kind, "statement")


def _sentence_is_claim(s, strength, occs):
    quote = s["quote"]
    sk = s["section_kind"]
    if occs:
        return True
    if s.get("quantities"):
        return True
    if (s.get("statements") or {}).get("statements"):
        return True
    if strength["strong"] or strength["causal"] or strength["attribution"] or strength["consensus"] \
            or strength["efficacy"] or strength["universal"]:
        return True
    if sk in ("introduction", "background", "discussion", "body", "abstract") and re.search(r"\d", quote) and len(quote) >= 25:
        return True
    return False


def _make_sentence_claim(s, opp, idx_unused=None):
    strength = strength_features(s["quote"])
    st = s.get("statements") or statement_features(s["quote"])
    cited = dedupe([o["ref_id"] for o in opp if o.get("ref_id") and o.get("resolved")])
    return {
        "claim_id": None,
        "sid": s["sid"],
        "doc": s["doc"],
        "section": s["section"],
        "section_kind": s["section_kind"],
        "locator": s["locator"],
        "loc": s["loc"],
        "quote": s["quote"],
        "quote_sha256": sha256_text(s["quote"]),
        "claim_type": _claim_type_for(s["section_kind"], strength),
        "strength": strength,
        "numbers": s.get("quantities") or [],
        "statements": st,
        "cited_ref_ids": cited,
        "citations": [o["id"] for o in opp],
        "in_source": True,
        "source": "manuscript",
        "input_id": None,
        "input_ref_ids": [],
        "support": {"verdict": None, "verdict_label": None, "links": [], "notes": []},
    }


def _make_external_claim(quote, doc_name, loc, ref_ids, fields, in_source):
    strength = strength_features(quote)
    st = statement_features(quote)
    loc2 = dict(loc) if loc else {
        "doc": "input_claim",
        "synthetic": True,
        "section": "input",
        "section_kind": "input",
        "paragraph": None,
        "sentence": None,
        "line": None,
        "char_start": 0,
        "char_end": len(quote),
        "locator": f"input_claim:{fields.get('id') or 'claim'}",
    }
    return {
        "claim_id": None,
        "sid": None,
        "doc": doc_name if doc_name else "input_claim",
        "section": loc2.get("section") if loc2 else "input",
        "section_kind": loc2.get("section_kind") if loc2 else "input",
        "locator": loc2.get("locator", ""),
        "loc": loc2,
        "quote": quote,
        "quote_sha256": sha256_text(quote),
        "claim_type": fields.get("claim_type") or "input_claim",
        "strength": strength,
        "numbers": extract_quantities(quote),
        "statements": st,
        "cited_ref_ids": list(ref_ids),
        "citations": [],
        "in_source": bool(in_source),
        "source": "input",
        "input_id": fields.get("id"),
        "input_ref_ids": list(ref_ids),
        "support": {"verdict": None, "verdict_label": None, "links": [], "notes": []},
    }


def extract_claims(bundle, segs, refs, citations):
    """Build the claim table from manuscript sentences plus structured input claims."""
    ref_by_id = {r["ref_id"]: r for r in refs}
    ref_num_map = {str(r["number"]): r["ref_id"] for r in refs if r.get("number") is not None}
    occ_by_sid = defaultdict(list)
    for occ in citations["occurrences"]:
        occ_by_sid[occ["sid"]].append(occ)
    manuscript_docs = [d for d in bundle["docs"] if d["role"] == "manuscript"]
    if not manuscript_docs:
        manuscript_docs = [d for d in bundle["docs"] if d["role"] == "extra"]
    claims = []
    claim_by_sid = {}
    for doc in manuscript_docs:
        seg = segs.get(doc["name"])
        if not seg:
            continue
        for s in seg["sentences"]:
            if s["section_kind"] in DECL_SECTIONS or s["kind"] == "caption":
                continue
            strength = strength_features(s["quote"])
            opp = occ_by_sid.get(s["sid"], [])
            if not _sentence_is_claim(s, strength, opp):
                continue
            cl = _make_sentence_claim(s, opp)
            claims.append(cl)
            claim_by_sid[s["sid"]] = cl
    for i, item in enumerate(bundle.get("claims_input") or [], start=1):
        fields = _structured_claim_fields(item, i)
        quote = fields["quote"]
        if not quote:
            continue
        resolved_input_refs = []
        for tok in fields["cites"]:
            rid = _resolve_input_ref_token(tok, refs, ref_num_map)
            if rid and rid not in resolved_input_refs:
                resolved_input_refs.append(rid)
        found_doc = None
        found_span = None
        found_sent = None
        for doc in manuscript_docs:
            seg = segs.get(doc["name"])
            if not seg:
                continue
            spans = find_spans(doc["text"], quote)
            if spans:
                st0, en0, _mode = spans[0]
                found_doc = doc
                found_span = (st0, en0)
                best_s, best_ov = None, 0
                for s in seg["sentences"]:
                    ov = min(en0, s["char_end"]) - max(st0, s["char_start"])
                    if ov > best_ov:
                        best_ov = ov
                        best_s = s
                found_sent = best_s
                break
        if found_sent is not None and found_sent["sid"] in claim_by_sid:
            cl = claim_by_sid[found_sent["sid"]]
            for rid in resolved_input_refs:
                if rid not in cl["cited_ref_ids"]:
                    cl["cited_ref_ids"].append(rid)
            cl["input_id"] = fields["id"]
            cl["input_ref_ids"] = list(resolved_input_refs)
            if fields["claim_type"]:
                cl["claim_type"] = fields["claim_type"]
            continue
        if found_sent is not None:
            s = found_sent
            opp = occ_by_sid.get(s["sid"], [])
            cl = _make_sentence_claim(s, opp)
            for rid in resolved_input_refs:
                if rid not in cl["cited_ref_ids"]:
                    cl["cited_ref_ids"].append(rid)
            cl["input_id"] = fields["id"]
            cl["input_ref_ids"] = list(resolved_input_refs)
            if fields["claim_type"]:
                cl["claim_type"] = fields["claim_type"]
            claims.append(cl)
            claim_by_sid[s["sid"]] = cl
            continue
        if found_span is not None and found_doc is not None:
            seg = segs.get(found_doc["name"])
            st0, en0 = found_span
            loc = locate_span(seg, st0, en0, doc_name=found_doc["name"])
            quote_exact = found_doc["text"][st0:en0]
            cl = _make_external_claim(quote_exact, found_doc["name"], loc, resolved_input_refs, fields, in_source=True)
            claims.append(cl)
            continue
        cl = _make_external_claim(quote, None, None, resolved_input_refs, fields, in_source=False)
        claims.append(cl)
    # If structured input listed claims that duplicate a sentence claim quote but
    # with different wrapping (e.g. a sub-span already merged), they were merged above.
    for i, c in enumerate(claims, start=1):
        c["claim_id"] = f"CL{i:03d}"
    for c in claims:
        c["_occs"] = []
        if c.get("sid"):
            opp = occ_by_sid.get(c["sid"], [])
            c["_occs"] = list(opp)
            for o in opp:
                if o.get("claim_id") is None:
                    o["claim_id"] = c["claim_id"]
        else:
            for rid in c["cited_ref_ids"]:
                ref = ref_by_id.get(rid)
                c["_occs"].append({
                    "id": None, "sid": None, "doc": c["doc"], "marker": f"[{ref.get('number') if ref else rid}]",
                    "marker_style": "input", "item_raw": rid, "style": "input", "ref_id": rid,
                    "ref_number": ref.get("number") if ref else None, "resolved": True,
                    "resolution": "input_ref", "year_mismatch": False, "claim_id": c["claim_id"],
                })
    return claims


# ---------------------------------------------------------------------------
# Source status helpers
# ---------------------------------------------------------------------------

def source_is_retracted(src):
    v = src.get("retracted")
    if v is True:
        return True
    if isinstance(v, str) and v.strip().lower() in ("true", "yes", "retracted", "1"):
        return True
    blob = " ".join(str(src.get(k) or "") for k in ("status", "type_hint", "note"))
    return bool(re.search(r"\bretracted\b|\bretraction\b|\bwithdrawn\b", blob, re.I))


def source_is_corrected(src):
    if src.get("correction"):
        return True
    blob = " ".join(str(src.get(k) or "") for k in ("status", "type_hint", "note", "correction"))
    return bool(re.search(r"erratum|corrigendum|\bcorrection\b|expression of concern", blob, re.I))


def source_is_preprint(src):
    pr = src.get("peer_reviewed_hint")
    if pr is False:
        return True
    if pr is True:
        return False
    blob = " ".join(str(src.get(k) or "") for k in ("type_hint", "status", "venue", "doi", "arxiv", "url", "note"))
    return bool(re.search(r"preprint|medrxiv|biorxiv|arxiv|ssrn|research\s+square|preprints\.org|chemrxiv|techrxiv", blob, re.I))


def source_type_label(src):
    if source_is_preprint(src):
        return "preprint"
    if src.get("peer_reviewed_hint") is True:
        return "published"
    blob = " ".join(str(src.get(k) or "") for k in ("type_hint", "status", "venue", "doi"))
    if re.search(r"journal|article|published|accepted|proceedings|book", blob, re.I):
        return "published"
    return "unknown"


def source_numbers(ctx, source):
    sid = source["source_id"]
    if sid not in ctx._num_cache:
        ctx._num_cache[sid] = extract_quantities(source.get("text") or "")
    return ctx._num_cache[sid]


def num_match(a, b):
    ca, cb = a.get("class"), b.get("class")
    if ca != cb:
        return False
    if ca == "pvalue":
        return a.get("comparator") == b.get("comparator") and abs(a["value"] - b["value"]) < 1e-9
    if ca == "percent":
        ta = 0.5 * 10 ** (-a.get("decimals", 0)) + 0.01
        tb = 0.5 * 10 ** (-b.get("decimals", 0)) + 0.01
        return abs(a["value"] - b["value"]) <= max(ta, tb)
    if ca in ("effect", "sample_size"):
        return abs(float(a["value"]) - float(b["value"])) < 1e-9
    if ca == "mean_sd":
        return abs(a["mean"] - b["mean"]) < 1e-9 and abs(a["sd"] - b["sd"]) < 1e-9
    if ca in ("fraction", "combo_count_percent"):
        if int(a["numerator"]) == int(b["numerator"]) and int(a["denominator"]) == int(b["denominator"]):
            return True
        if ca == "combo_count_percent" and a.get("pct") is not None and b.get("pct") is not None:
            return abs(a["pct"] - b["pct"]) <= 0.5
        return False
    return False


def _named_numbers(nums):
    return [q for q in (nums or []) if q.get("class") in NAMED_CLASSES]


def _num_label(q):
    c = q.get("class")
    if c == "pvalue":
        return f"p {q.get('comparator', '=')} {_canon_float(q.get('value'))}"
    if c == "percent":
        return f"{_canon_float(q.get('value'))}%"
    if c == "sample_size":
        return f"N = {q.get('value')}"
    if c == "effect":
        return f"{q.get('label', 'effect')} = {_canon_float(q.get('value'))}"
    if c == "mean_sd":
        return f"{_canon_float(q.get('mean'))} \u00b1 {_canon_float(q.get('sd'))}"
    if c == "fraction":
        return f"{q.get('numerator')}/{q.get('denominator')}"
    if c == "combo_count_percent":
        return f"{q.get('numerator')}/{q.get('denominator')} ({_canon_float(q.get('pct'))}%)"
    return str(q.get("raw", ""))


# ---------------------------------------------------------------------------
# Support context: source links, version groups, evidence search
# ---------------------------------------------------------------------------

class SupportContext:
    def __init__(self, bundle, refs, citations, info):
        self.bundle = bundle
        self.refs = refs
        self.ref_by_id = {r["ref_id"]: r for r in refs}
        self.citations = citations
        self.alpha = (info or {}).get("alpha", 0.05)
        self.sources = bundle.get("sources") or []
        self.src_by_id = {s["source_id"]: s for s in self.sources}
        self.source_links = []
        self.source_conflicts = []
        self.ref_sources = defaultdict(list)
        self.source_refs = defaultdict(list)
        self.ref_group = {}
        self.version_groups = []
        self._sent_cache = {}
        self._num_cache = {}
        self._match_sources()
        self._build_versions()

    def source_sentences(self, src):
        sid = src["source_id"]
        if sid in self._sent_cache:
            return self._sent_cache[sid]
        text = src.get("text") or ""
        out = []
        if text.strip():
            spans = split_sentences(text, 0)
            for i, (s, e) in enumerate(spans, start=1):
                q = text[s:e]
                if not q.strip():
                    continue
                out.append({"sid": f"{sid}-s{i}", "quote": q, "start": s, "end": e,
                            "locator": f"source:{sid} [{s}-{e}]"})
            if not out:
                out.append({"sid": f"{sid}-s1", "quote": text, "start": 0, "end": len(text),
                            "locator": f"source:{sid} [0-{len(text)}]"})
        self._sent_cache[sid] = out
        return out

    def _match_sources(self):
        for src in self.sources:
            sid = src["source_id"]
            hint_raw = str(src.get("ref_hint") or "").strip()
            hint_nums = set(re.findall(r"\d+", hint_raw)) if hint_raw else set()
            s_title_key = rc_cit.title_key(src.get("title") or "")
            s_title_set = set(s_title_key)
            for ref in self.refs:
                hint_match = False
                if hint_raw:
                    if str(ref.get("number")) in hint_nums or str(ref.get("ref_id")).lower() == hint_raw.lower() \
                            or str(ref.get("number")) == hint_raw:
                        hint_match = True
                # conflicting strong identifiers mean these are different versions/works,
                # even when titles are nearly identical (preprint vs published record)
                conflicts = []
                if src.get("doi") and ref.get("doi") and rc_cit.norm_doi(src["doi"]) != rc_cit.norm_doi(ref["doi"]):
                    conflicts.append("doi")
                if src.get("arxiv") and ref.get("arxiv") and \
                        re.sub(r"v\d+$", "", src["arxiv"].lower()) != re.sub(r"v\d+$", "", ref["arxiv"].lower()):
                    conflicts.append("arxiv")
                if src.get("pmid") and ref.get("pmid") and str(src["pmid"]) != str(ref["pmid"]):
                    conflicts.append("pmid")
                if conflicts:
                    if hint_match:
                        # the source claims to belong to this reference number, but the identifiers disagree
                        self.source_conflicts.append({
                            "source_id": sid, "ref_id": ref["ref_id"], "fields": sorted(conflicts),
                            "ref_doi": ref.get("doi") or "", "source_doi": src.get("doi") or "",
                            "ref_arxiv": ref.get("arxiv") or "", "source_arxiv": src.get("arxiv") or "",
                            "ref_pmid": str(ref.get("pmid") or ""), "source_pmid": str(src.get("pmid") or ""),
                            "ref_title": ref.get("title") or "", "source_title": src.get("title") or "",
                        })
                    continue
                why = []
                if hint_match:
                    why.append("ref_hint")
                if src.get("doi") and ref.get("doi") and rc_cit.norm_doi(src["doi"]) == rc_cit.norm_doi(ref["doi"]):
                    why.append("doi")
                if src.get("arxiv") and ref.get("arxiv") and \
                        re.sub(r"v\d+$", "", src["arxiv"].lower()) == re.sub(r"v\d+$", "", ref["arxiv"].lower()):
                    why.append("arxiv")
                if src.get("pmid") and ref.get("pmid") and str(src["pmid"]) == str(ref["pmid"]):
                    why.append("pmid")
                if src.get("work_id") and ref.get("work_id") and str(src["work_id"]).lower() == str(ref["work_id"]).lower():
                    why.append("work_id")
                r_title_set = set(ref.get("title_key") or ())
                if len(s_title_set) >= 3 and len(r_title_set) >= 3:
                    jac = len(s_title_set & r_title_set) / len(s_title_set | r_title_set)
                    if jac >= 0.6:
                        why.append(f"title:{jac:.2f}")
                if not why and src.get("title") and ref.get("title") and len(s_title_key) >= 1 \
                        and len(rc_cit.norm_title(src["title"])) >= 3:
                    # exact normalised title match for short titles such as "Trial one"
                    if rc_cit.norm_title(src["title"]) == rc_cit.norm_title(ref["title"]):
                        why.append("title_exact")
                if not why:
                    continue
                link = {"source_id": sid, "ref_id": ref["ref_id"], "matched_by": sorted(why)}
                self.source_links.append(link)
                self.ref_sources[ref["ref_id"]].append(link)
                if ref["ref_id"] not in self.source_refs[sid]:
                    self.source_refs[sid].append(ref["ref_id"])
        # deterministic ordering
        ref_order = {r["ref_id"]: i for i, r in enumerate(self.refs)}
        self.source_links.sort(key=lambda l: (ref_order.get(l["ref_id"], 9999), str(l["source_id"])))
        self.source_conflicts.sort(key=lambda c: (ref_order.get(c["ref_id"], 9999), str(c["source_id"])))
        for rid in self.ref_sources:
            self.ref_sources[rid].sort(key=lambda l: str(l["source_id"]))

    def _build_versions(self):
        n = len(self.refs)
        parent = list(range(n))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        def same_work_duplicate(a, b):
            if a.get("doi") and b.get("doi") and rc_cit.norm_doi(a["doi"]) == rc_cit.norm_doi(b["doi"]):
                return True
            if _norm_ws(a.get("raw", "")).lower() and _norm_ws(a.get("raw", "")).lower() == _norm_ws(b.get("raw", "")).lower():
                return True
            ta, tb = a.get("title_key") or (), b.get("title_key") or ()
            if len(ta) >= 3 and ta == tb and a.get("year") == b.get("year"):
                return True
            return False

        for i in range(n):
            for j in range(i + 1, n):
                ri, rj = self.refs[i], self.refs[j]
                if same_work_duplicate(ri, rj):
                    continue  # duplicate entry (D01), not a version family
                link = False
                if ri.get("arxiv") and rj.get("arxiv") and \
                        re.sub(r"v\d+$", "", ri["arxiv"].lower()) == re.sub(r"v\d+$", "", rj["arxiv"].lower()):
                    link = True
                if ri.get("work_id") and rj.get("work_id") and str(ri["work_id"]).lower() == str(rj["work_id"]).lower():
                    link = True
                si = {l["source_id"] for l in self.ref_sources.get(ri["ref_id"], [])}
                sj = {l["source_id"] for l in self.ref_sources.get(rj["ref_id"], [])}
                if si & sj:
                    link = True
                ti, tj = set(ri.get("title_key") or ()), set(rj.get("title_key") or ())
                if len(ti) >= 4 and len(tj) >= 4:
                    jac = len(ti & tj) / len(ti | tj)
                    if jac >= 0.7:
                        authors_share = bool(set(a.lower() for a in ri.get("author_candidates", [])) &
                                             set(a.lower() for a in rj.get("author_candidates", [])))
                        y1, y2 = ri.get("year"), rj.get("year")
                        differs = bool(ri.get("is_preprint") != rj.get("is_preprint")) or (y1 and y2 and y1 != y2) \
                            or (ri.get("venue") and rj.get("venue") and ri["venue"].lower() != rj["venue"].lower()) \
                            or (ri.get("doi") and rj.get("doi") and ri["doi"].lower() != rj["doi"].lower())
                        if authors_share and y1 and y2 and abs(int(y1) - int(y2)) <= 3 and differs:
                            link = True
                if link:
                    union(i, j)
        groups = defaultdict(list)
        for i in range(n):
            groups[find(i)].append(i)
        gid = 0
        for root in sorted(groups.keys(), key=lambda rt: min(groups[rt])):
            idxs = groups[root]
            if len(idxs) <= 1:
                continue
            gid += 1
            rs = [self.refs[i] for i in sorted(idxs, key=lambda k: self.refs[k].get("idx", k))]
            preprint_ids = [r["ref_id"] for r in rs if r.get("is_preprint") or not r.get("peer_reviewed", True)]
            published_ids = [r["ref_id"] for r in rs if r["ref_id"] not in preprint_ids]
            if published_ids:
                primary = sorted([r for r in rs if r["ref_id"] in published_ids],
                                 key=lambda r: (-(int(r.get("year") or 0)), str(r.get("ref_id"))))[0]
            else:
                primary = sorted(rs, key=lambda r: (-(int(r.get("year") or 0)), str(r.get("ref_id"))))[0]
            src_ids = sorted({l["source_id"] for r in rs for l in self.ref_sources.get(r["ref_id"], [])})
            g = {
                "group_id": f"V{gid}",
                "ref_ids": [r["ref_id"] for r in rs],
                "refs": [{"ref_id": r["ref_id"], "number": r.get("number"), "year": r.get("year"),
                          "venue": r.get("venue"), "doi": r.get("doi"), "is_preprint": bool(r.get("is_preprint")),
                          "title": r.get("title")} for r in rs],
                "preprint_ref_ids": preprint_ids,
                "published_ref_ids": published_ids,
                "primary_ref_id": primary["ref_id"],
                "source_ids": src_ids,
            }
            self.version_groups.append(g)
            for r in rs:
                self.ref_group[r["ref_id"]] = g

    def _sort_sources(self, srcs):
        seen = set()
        uniq = []
        for s in srcs:
            if s["source_id"] in seen:
                continue
            seen.add(s["source_id"])
            uniq.append(s)

        def key(s):
            has_text = 1 if (s.get("text") or "").strip() else 0
            final = 0 if source_is_preprint(s) else 1
            return (-has_text, -final, -len(s.get("text") or ""), str(s.get("source_id")))

        return sorted(uniq, key=key)

    def cited_sources(self, ref_id):
        srcs = [self.src_by_id[l["source_id"]] for l in self.ref_sources.get(ref_id, []) if l["source_id"] in self.src_by_id]
        return self._sort_sources(srcs)

    def sources_for_refs(self, ref_ids):
        srcs = []
        for rid in ref_ids:
            for l in self.ref_sources.get(rid, []):
                if l["source_id"] in self.src_by_id:
                    srcs.append(self.src_by_id[l["source_id"]])
        return self._sort_sources(srcs)

    def authoritative_sources(self, ref_id):
        group = self.ref_group.get(ref_id)
        if group:
            ref_ids = group["published_ref_ids"] or group["ref_ids"]
        else:
            ref_ids = [ref_id]
        srcs = self.sources_for_refs(ref_ids)
        published = [s for s in srcs if not source_is_preprint(s) and (s.get("text") or "").strip()]
        if published:
            return self._sort_sources(published)
        return srcs

    def best_evidence_across(self, claim, sources):
        claim_tokens = content_set(claim["quote"])
        claim_named = _named_numbers(claim.get("numbers"))
        best = None
        for src in sources:
            if not (src.get("text") or "").strip():
                continue
            pref = -0.25 if source_is_preprint(src) else 0.0
            for s in self.source_sentences(src):
                ev_tokens = content_set(s["quote"])
                shared = claim_tokens & ev_tokens
                cov = len(shared) / min(len(claim_tokens), len(ev_tokens)) if claim_tokens and ev_tokens else 0.0
                ev_nums = extract_quantities(s["quote"])
                nhits = 0
                for q in claim_named:
                    if any(num_match(q, eq) for eq in ev_nums):
                        nhits += 1
                score = len(shared) * 1.0 + cov * 1.5 + nhits * 0.8 + pref
                cand = {"source_id": src["source_id"], "quote": s["quote"], "start": s["start"], "end": s["end"],
                        "locator": s["locator"], "shared_tokens": sorted(shared), "coverage": round(cov, 3),
                        "numeric_hits": nhits, "score": round(score, 4)}
                if best is None or cand["score"] > best["score"] + 1e-12:
                    best = cand
        return best


def _source_loc(source, ev):
    return {
        "doc": f"source:{source['source_id']}",
        "source_id": source["source_id"],
        "locator": ev["locator"],
        "section": "source_text",
        "section_kind": "source",
        "paragraph": None,
        "sentence": None,
        "line": None,
        "char_start": ev["start"],
        "char_end": ev["end"],
    }


def _metadata_evidence(source=None, ref=None, note=None):
    if source is not None:
        quote = " | ".join(str(x) for x in [source.get("source_id"), source.get("title"), source.get("venue"),
                                             source.get("year"), source.get("doi"),
                                             ("vol " + str(source.get("volume"))) if source.get("volume") else "",
                                             ("no " + str(source.get("issue"))) if source.get("issue") else "",
                                             ("pp " + str(source.get("pages"))) if source.get("pages") else ""] if x)
        loc = {
            "doc": f"source_meta:{source.get('source_id')}",
            "source_id": source.get("source_id"),
            "locator": f"metadata:{source.get('source_id')}",
            "section": "metadata", "section_kind": "metadata", "paragraph": None, "sentence": None, "line": None,
            "char_start": 0, "char_end": len(quote),
        }
        return evidence_item(loc, quote, kind="metadata", source_id=source.get("source_id"), verified=False,
                             note=note or "source metadata only; no source text was provided")
    ref = ref or {}
    raw = ref.get("raw") or ""
    loc = ref.get("loc") or {"doc": "references", "locator": f"reference:{ref.get('ref_id')}",
                             "section": "References", "section_kind": "references"}
    return evidence_item(loc, raw[:400], kind="metadata", ref_id=ref.get("ref_id"), verified=False,
                         note=note or "reference metadata only; no source text was provided")


def _source_list_text(srcs):
    return "\n".join((s.get("text") or "") for s in srcs if (s.get("text") or "").strip())


def _source_quote_verified(src, best, note):
    return evidence_item(_source_loc(src, best), best["quote"], kind="source", source_id=src["source_id"],
                         verified=True, note=note)


def summarize_sources(ctx):
    out = []
    for s in ctx.sources:
        text = s.get("text") or ""
        kind = s.get("text_kind") if s.get("text_kind") in ("passage", "abstract") and text.strip() else ("none" if not text.strip() else "passage")
        out.append({
            "source_id": s["source_id"],
            "title": s.get("title") or "",
            "authors": s.get("authors") or "",
            "year": s.get("year") or "",
            "venue": s.get("venue") or "",
            "doi": s.get("doi") or "",
            "volume": s.get("volume") or "",
            "issue": s.get("issue") or "",
            "pages": s.get("pages") or "",
            "type": source_type_label(s),
            "retracted": source_is_retracted(s),
            "corrected": source_is_corrected(s),
            "text_kind": kind,
            "text_chars": len(text),
            "ref_ids": sorted(ctx.source_refs.get(s["source_id"], [])),
            "locator_text": s.get("locator_text") or "",
        })
    return out


# ---------------------------------------------------------------------------
# Support evaluation
# ---------------------------------------------------------------------------

def aggregate_verdict(verdicts):
    vs = [v for v in verdicts if v]
    if not vs:
        return None
    if all(v == "supported" for v in vs):
        return "supported"
    if all(v == "unsupported" for v in vs):
        return "unsupported"
    if all(v == "undetermined" for v in vs):
        return "undetermined"
    if any(v == "unsupported" for v in vs):
        if any(v in ("supported", "partially_supported") for v in vs):
            return "partially_supported"
        return "unsupported"
    if any(v == "partially_supported" for v in vs):
        return "partially_supported"
    if any(v == "undetermined" for v in vs):
        return "undetermined"
    return "supported"


def evaluate_support(bundle, segs, refs, citations, claims, info):
    ctx = SupportContext(bundle, refs, citations, info)
    findings = []
    links = []
    missing_src = []
    link_counter = 0
    for claim in claims:
        claim["support"] = {"verdict": None, "verdict_label": None, "links": [], "links_detail": [], "notes": []}
        occs = claim.get("_occs") or []
        if not occs:
            if not citations.get("style_undetected"):
                _uncited_claim_checks(claim, findings)
            continue
        for occ in occs:
            link_counter += 1
            link_id = f"L{link_counter:03d}"
            link = _evaluate_link(ctx, claim, occ, link_id, findings, missing_src)
            links.append(link)
            claim["support"]["links"].append(link["link_id"])
            claim["support"]["links_detail"].append({
                "link_id": link_id, "ref_id": link.get("ref_id"), "ref_number": link.get("ref_number"),
                "source_id": link.get("source_id"), "verdict": link["verdict"],
                "verdict_label": VERDICT_ZH.get(link["verdict"], link["verdict"]),
                "rule_ids": link["rule_ids"], "coverage": link.get("coverage"),
                "evidence_locator": (link.get("evidence") or [{}])[0].get("locator") if link.get("evidence") else None,
            })
            for f in findings:
                if f.get("_link_id") == link_id:
                    f["chain_verdict"] = link["verdict"]
        claim["support"]["verdict"] = aggregate_verdict([l["verdict"] for l in links
                                                         if l["claim_id"] == claim["claim_id"]])
        claim["support"]["verdict_label"] = VERDICT_ZH.get(claim["support"]["verdict"], claim["support"]["verdict"])
    # consolidate "no usable source text" into one finding per rule (E01 / E02)
    for rule_id in ("E01", "E02"):
        items = [x for x in missing_src if x["rule_id"] == rule_id]
        if not items:
            continue
        ref_ids = dedupe([x["ref_id"] for x in items])
        link_ids = ", ".join(x["link_id"] for x in items[:12]) + (" ..." if len(items) > 12 else "")
        refs_txt = ", ".join("[" + str(rid) + "]" for rid in ref_ids[:20]) + (" ..." if len(ref_ids) > 20 else "")
        first = items[0]
        if rule_id == "E01":
            title = "Source text unavailable: citation support cannot be verified"
            meta_title = (first.get("meta_src") or {}).get("title") or ""
            reason = (f"{len(items)} citation link(s) to {len(ref_ids)} cited reference(s) ({refs_txt}) could not be verified: "
                      "the linked source record(s) contain no usable text (metadata only"
                      + (f", e.g. {meta_title}" if meta_title else "")
                      + "). Existence and topic can be noted, but support for the claim wording cannot be judged from metadata alone.")
        else:
            title = "No source text provided for cited references"
            reason = (f"{len(items)} citation link(s) to {len(ref_ids)} cited reference(s) ({refs_txt}) have no source record with text in the provided input. "
                      "Existence and topic can be noted from the reference list, but support for the claim wording cannot be judged from metadata alone.")
        f = make_finding(
            rule_id, "citation_support", "insufficient_evidence", "major", title,
            first["loc"], first["quote"], reason,
            "Retrieve the source full text (or at least the relevant abstract/section), add it as a source with the passage, and rerun; until then mark the affected claims (" + link_ids + ") as pending verification.",
            status="needs_review", requires_review=True, confidence="high", evidence=first["evidence"],
            claim=first["quote"], key_extra=f"{rule_id}:consolidated:{','.join(str(x) for x in ref_ids)}",
        )
        f["judgment"] = "undetermined"
        f["verdict_label"] = VERDICT_ZH["undetermined"]
        f["claim_id"] = first["claim_id"]
        f["ref_id"] = first["ref_id"]
        f["ref_ids"] = ref_ids
        f["link_ids"] = [x["link_id"] for x in items]
        findings.append(f)
    # drop internal fields from claims
    for c in claims:
        c.pop("_occs", None)
    for f in findings:
        f.pop("_link_id", None)
    return {
        "ctx": ctx,
        "findings": findings,
        "links": links,
        "sources": summarize_sources(ctx),
        "version_groups": ctx.version_groups,
        "source_links": ctx.source_links,
        "source_conflicts": ctx.source_conflicts,
    }


def _uncited_claim_checks(claim, findings):
    q = claim["quote"]
    loc = claim["loc"]
    strength = claim["strength"]
    sk = claim["section_kind"]
    if sk not in ("introduction", "background", "discussion", "body", "abstract") and claim.get("source") == "manuscript":
        return
    if strength.get("consensus"):
        claim["support"]["notes"].append("consensus_without_citation: handled by A05")
        return
    if strength.get("attribution"):
        f = make_finding(
            "U02", "citation_support", "insufficient_evidence", "minor",
            "Attribution phrase has no citation",
            loc, q,
            f"The sentence uses attribution language ({', '.join(strength.get('attribution_words', [])[:3])}) but carries no citation marker to a reference or source.",
            "Add the supporting citation(s) or remove the unsupported attribution wording.",
            confidence="medium", requires_review=True, status="needs_review", claim=q,
            key_extra=claim["claim_id"],
        )
        f["claim_id"] = claim["claim_id"]
        findings.append(f)
        claim["support"]["notes"].append("attribution_without_citation")
        return
    if sk in ("introduction", "background", "body") and not SELF_REF_RE.search(q) \
            and (re.search(r"\d", q) or strength.get("efficacy")):
        f = make_finding(
            "U01", "citation_support", "insufficient_evidence", "minor",
            "Specific external claim has no citation",
            loc, q,
            "The sentence makes a specific factual or quantitative claim about the field (not this study's own result) without any citation marker.",
            "Add a supporting citation with a source locator, or qualify the statement as background without specific numbers.",
            confidence="low", requires_review=True, status="needs_review", claim=q,
            key_extra=claim["claim_id"],
        )
        f["claim_id"] = claim["claim_id"]
        findings.append(f)
        claim["support"]["notes"].append("specific_claim_without_citation")


def _evaluate_link(ctx, claim, occ, link_id, findings, missing_src=None):
    q = claim["quote"]
    loc = claim["loc"]
    strength = claim["strength"]
    sk = claim["section_kind"]
    ref = ctx.ref_by_id.get(occ.get("ref_id")) if occ.get("ref_id") else None
    link = {
        "link_id": link_id, "claim_id": claim["claim_id"], "occurrence_id": occ.get("id"), "sid": claim["sid"],
        "ref_id": ref["ref_id"] if ref else None,
        "ref_number": ref.get("number") if ref else occ.get("ref_number"),
        "marker": occ.get("marker"), "resolution": occ.get("resolution"),
        "verdict": None, "verdict_label": None, "rule_ids": [], "evidence": [], "notes": [],
        "coverage": None, "shared_tokens": [], "best_evidence": None, "version_group": None,
        "source_id": None, "cited_source_ids": [],
    }
    start_i = len(findings)

    def emit(rule_id, facet, ptype, sev, title, reason, suggestion, status="issue", requires_review=False,
             confidence="medium", evidence=None, key_extra=""):
        f = make_finding(rule_id, facet, ptype, sev, title, loc, q, reason, suggestion, confidence=confidence,
                         requires_review=requires_review, status=status, evidence=evidence or [], claim=q,
                         key_extra=key_extra or f"{link_id}:{rule_id}")
        f["_link_id"] = link_id
        f["claim_id"] = claim["claim_id"]
        f["ref_id"] = ref["ref_id"] if ref else None
        findings.append(f)
        if rule_id not in link["rule_ids"]:
            link["rule_ids"].append(rule_id)
        return f

    resolution = occ.get("resolution")
    if resolution == "numeric_not_found":
        link["verdict"] = "unsupported"
        link["verdict_label"] = VERDICT_ZH.get("unsupported")
        link["rule_ids"].append("C01")
        link["notes"].append("numeric citation target is missing from the reference list")
        return link
    if resolution == "unresolved":
        link["verdict"] = "undetermined"
        link["verdict_label"] = VERDICT_ZH.get("undetermined")
        link["rule_ids"].append("D06")
        link["notes"].append("author-year citation could not be resolved to a reference entry")
        return link
    if ref is None:
        link["verdict"] = "undetermined"
        link["verdict_label"] = VERDICT_ZH.get("undetermined")
        link["notes"].append("citation target could not be resolved")
        return link

    group = ctx.ref_group.get(ref["ref_id"])
    if group:
        link["version_group"] = group["group_id"]
    cited_srcs = ctx.cited_sources(ref["ref_id"])
    link["cited_source_ids"] = [s["source_id"] for s in cited_srcs]
    explicit_version = bool(EXPLICIT_VERSION_RE.search(q))
    ctx_notes = []

    # ---- R01 retraction ----
    retracted_srcs = [s for s in cited_srcs if source_is_retracted(s)]
    if ref.get("retracted") or retracted_srcs:
        ev = []
        if cited_srcs and (cited_srcs[0].get("text") or "").strip():
            best0 = ctx.best_evidence_across(claim, cited_srcs)
            if best0:
                src0 = ctx.src_by_id[best0["source_id"]]
                ev.append(_source_quote_verified(src0, best0, "cited source text (status: retracted)"))
        ev.append(_metadata_evidence(source=(retracted_srcs[0] if retracted_srcs else (cited_srcs[0] if cited_srcs else None)),
                                     ref=ref, note="retraction metadata"))
        emit("R01", "factual", "fact_error", "critical",
             "Claim cites a retracted reference",
             f"Reference [{ref.get('ref_id')}] is marked as retracted"
             + (f" (source {retracted_srcs[0]['source_id']} status)" if retracted_srcs else "")
             + f": {ref.get('title') or ref.get('raw', '')[:120]}.",
             "Remove the citation of the retracted work, replace it with a valid source, or explicitly state the retraction and why the claim still holds.",
             status="issue", requires_review=True, confidence="high", evidence=ev, key_extra=f"{link_id}:R01")
        link["verdict"] = "unsupported"
        link["verdict_label"] = VERDICT_ZH.get("unsupported")
        link["evidence"].extend(ev)
        link["notes"].append("retracted reference")
        for f in findings[start_i:]:
            f["judgment"] = "unsupported"
            f["verdict_label"] = VERDICT_ZH["unsupported"]
        return link

    # ---- R02 correction / expression of concern ----
    corrected_srcs = [s for s in cited_srcs if source_is_corrected(s)]
    has_correction = bool(ref.get("corrected") or corrected_srcs)
    if has_correction:
        ev = []
        corr_src = corrected_srcs[0] if corrected_srcs else None
        if corr_src and (corr_src.get("text") or "").strip():
            best0 = ctx.best_evidence_across(claim, corrected_srcs)
            if best0:
                ev.append(_source_quote_verified(corr_src, best0, "correction/erratum record text"))
        else:
            ev.append(_metadata_evidence(source=corr_src, ref=ref, note="correction/erratum metadata"))
        emit("R02", "factual", "insufficient_evidence", "major",
             "Cited reference carries a correction or expression of concern",
             f"Reference [{ref.get('ref_id')}] is flagged with a correction/corrigendum or expression of concern"
             + (f" ({corr_src.get('source_id')})" if corr_src else "")
             + "; the corrected record must be checked before the claim can be treated as supported.",
             "Cite the corrected version and verify the claim against the corrected numbers; if the correction changes the result, revise or remove the claim.",
             status="needs_review", requires_review=True, confidence="high", evidence=ev, key_extra=f"{link_id}:R02")
        link["evidence"].extend(ev)

    # ---- R03 preprint only ----
    published_in_group = bool(group and group.get("published_ref_ids"))
    substantive = bool(strength.get("strong") or strength.get("causal") or strength.get("efficacy") or
                       strength.get("universal") or _named_numbers(claim.get("numbers")) or
                       sk in ("abstract", "conclusion"))
    if (ref.get("is_preprint") or (cited_srcs and all(source_is_preprint(s) for s in cited_srcs))) and not published_in_group:
        source_pre = cited_srcs[0] if cited_srcs else None
        ev0 = None
        if source_pre and (source_pre.get("text") or "").strip():
            best0 = ctx.best_evidence_across(claim, [source_pre])
            if best0:
                ev0 = _source_quote_verified(source_pre, best0, "preprint text")
        if ev0 is None:
            ev0 = _metadata_evidence(source=source_pre, ref=ref, note="preprint metadata; no published version linked")
        emit("R03", "factual", "insufficient_evidence", "major" if substantive else "minor",
             "Claim relies on a preprint with no published version",
             f"Reference [{ref.get('ref_id')}] and its linked source(s) are preprints"
             + (f" ({source_pre.get('source_id')})" if source_pre else "")
             + "; no peer-reviewed version was found in the provided material. The claim should be marked as based on non-peer-reviewed evidence.",
             "Mark the citation as a preprint in the text, check whether a peer-reviewed version exists, and avoid using it as sole support for strong or clinical claims.",
             status="issue", requires_review=not substantive, confidence="high", evidence=[ev0],
             key_extra=f"{link_id}:R03")
        link["evidence"].append(ev0)
        ctx_notes.append("preprint_only")

    # ---- R04 version discrepancy ----
    version_material_diff = False
    pub_best = None
    if group and ref["ref_id"] in group["preprint_ref_ids"] and group["published_ref_ids"]:
        pub_srcs = ctx.sources_for_refs(group["published_ref_ids"])
        pub_refs_txt = ", ".join(f"[{rid}]" for rid in group["published_ref_ids"])
        pub_best = ctx.best_evidence_across(claim, pub_srcs) if pub_srcs else None
        cited_nums = _named_numbers([q for s in cited_srcs for q in source_numbers(ctx, s)])
        pub_nums = _named_numbers([q for s in pub_srcs for q in source_numbers(ctx, s)])
        if cited_nums and pub_nums:
            unmatched = [q for q in cited_nums if not any(num_match(q, p) for p in pub_nums)]
            version_material_diff = len(unmatched) > 0
        else:
            version_material_diff = True
        ev = []
        if pub_best and pub_srcs:
            ev.append(_source_quote_verified(ctx.src_by_id[pub_best["source_id"]], pub_best, "published version text"))
        else:
            ev.append(_metadata_evidence(source=(pub_srcs[0] if pub_srcs else None), ref=ref,
                                         note="published version metadata"))
        cited_vals = ", ".join(sorted({_num_label(q) for q in cited_nums})[:6]) or "no comparable numbers"
        pub_vals = ", ".join(sorted({_num_label(q) for q in pub_nums})[:6]) or "no comparable numbers"
        emit("R04", "factual", "fact_error" if version_material_diff else "insufficient_evidence", "major",
             "Cited preprint version is superseded by a published version",
             f"The claim cites preprint [{ref.get('ref_id')}], but the same work has published version {pub_refs_txt} (group {group['group_id']}). "
             f"Numbers differ: cited version reports {cited_vals}; published version reports {pub_vals}.",
             f"Cite and quote the published version {pub_refs_txt}; if the claim reflects the older preprint, update it to the published result or label the discrepancy explicitly.",
             status="issue", requires_review=False, confidence="high", evidence=ev, key_extra=f"{link_id}:R04")
        link["evidence"].extend(ev)
        link["notes"].append(f"version_group={group['group_id']}; published={pub_refs_txt}")
        ctx_notes.append("version_discrepancy")

    # ---- choose authoritative evidence sources ----
    if explicit_version and (ref.get("is_preprint") or (cited_srcs and all(source_is_preprint(s) for s in cited_srcs))):
        pre_cited = [s for s in cited_srcs if source_is_preprint(s)]
        auth_srcs = pre_cited or cited_srcs or ctx.authoritative_sources(ref["ref_id"])
        judged_against = "cited_preprint_version"
    else:
        auth_srcs = ctx.authoritative_sources(ref["ref_id"])
        cited_ids = sorted(s["source_id"] for s in cited_srcs)
        auth_ids = sorted(s["source_id"] for s in auth_srcs)
        if cited_srcs and auth_ids == cited_ids:
            judged_against = "cited_source"
        else:
            judged_against = "authoritative_version"
    def _usable_text(s):
        # English needs ~20 characters to be a meaningful passage; CJK is denser,
        # so a short Chinese sentence (>= 8 CJK characters) is already usable.
        txt = (s.get("text") or "").strip()
        if not txt:
            return False
        cjk = len(re.findall(r"[\u3400-\u9fff]", txt))
        return len(txt) >= 20 or cjk >= 8

    src_with_text = [s for s in auth_srcs if _usable_text(s)]

    # ---- E01 / E02: no usable source text (consolidated per rule after all links) ----
    if not src_with_text:
        any_source = bool(auth_srcs)
        meta_src = (auth_srcs[0] if auth_srcs else (cited_srcs[0] if cited_srcs else None))
        ev = [_metadata_evidence(source=meta_src, ref=ref,
                                 note=("source record exists but contains no text" if any_source else "no source record linked to this reference"))]
        rule_id = "E01" if any_source else "E02"
        if rule_id not in link["rule_ids"]:
            link["rule_ids"].append(rule_id)
        if missing_src is not None:
            missing_src.append({"rule_id": rule_id, "claim_id": claim["claim_id"], "link_id": link_id,
                                "ref_id": ref["ref_id"], "meta_src": meta_src, "loc": loc, "quote": q,
                                "evidence": ev})
        link["verdict"] = "undetermined"
        link["verdict_label"] = VERDICT_ZH.get("undetermined")
        link["evidence"].extend(ev)
        link["notes"].append("metadata_only" if any_source else "no_source_record")
        return link

    # ---- text-level comparison ----
    best = ctx.best_evidence_across(claim, src_with_text)
    ev_src = ctx.src_by_id[best["source_id"]]
    ev_item = _source_quote_verified(ev_src, best, f"judged against {judged_against}")
    link["source_id"] = best["source_id"]
    link["best_evidence"] = {k: best[k] for k in ("source_id", "locator", "quote", "coverage", "shared_tokens", "numeric_hits")}
    link["coverage"] = best["coverage"]
    link["shared_tokens"] = best["shared_tokens"]
    link["evidence"].append(ev_item)

    claim_tokens = content_set(q)
    ev_tokens = content_set(best["quote"])
    shared = claim_tokens & ev_tokens
    coverage = (len(shared) / min(len(claim_tokens), len(ev_tokens))) if claim_tokens and ev_tokens else 0.0
    ev_strength = strength_features(best["quote"])
    claim_named = _named_numbers(claim.get("numbers"))
    src_all_nums = [x for s in src_with_text for x in source_numbers(ctx, s)]
    src_named = _named_numbers(src_all_nums)
    ev_nums = extract_quantities(best["quote"])
    ev_stmt = statement_features(best["quote"])
    claim_stmt = claim.get("statements") or statement_features(q)
    claim_pvals = [x for x in claim_named if x["class"] == "pvalue"]
    ev_pvals = [x for x in ev_nums if x["class"] == "pvalue"]
    alpha = ctx.alpha

    def side_of(stmt, pvals):
        if stmt.get("positive"):
            return "sig"
        if stmt.get("negative"):
            return "non"
        sides = [p_side(p["value"], p["comparator"], alpha) for p in pvals]
        if sides and all(s == "sig" for s in sides):
            return "sig"
        if sides and all(s == "non" for s in sides):
            return "non"
        return None

    side_claim = side_of(claim_stmt, claim_pvals)
    side_ev = side_of(ev_stmt, ev_pvals)

    issues = {"hard": [], "soft": []}
    evidence_list = [ev_item]

    # S01: no topical overlap -> cited source does not address the claim
    if len(claim_tokens) >= 2 and (len(shared) <= 1 and coverage < 0.25):
        emit("S01", "citation_support", "insufficient_evidence", "major",
             "Cited source does not support the claim (no topical overlap)",
             f"The claim sentence shares {len(shared)} content token(s) with the best-matching sentence of the cited source"
             f" ({', '.join(sorted(shared)) or 'none'}); coverage {coverage:.2f}. Best source sentence: '{best['quote']}'.",
             "Cite a source that actually addresses this claim, or remove the citation/claim; do not rely on a citation that only matches the general topic.",
             status="issue", requires_review=False, confidence="medium", evidence=evidence_list,
             key_extra=f"{link_id}:S01")
        issues["hard"].append("S01")

    # S03: polarity / direction contradiction
    s03 = False
    if len(shared) >= 2 and coverage >= 0.35 and not issues["hard"]:
        neg_mismatch = (negation_count(q) % 2) != (negation_count(best["quote"]) % 2)
        dir_hits = direction_opposites(q, best["quote"])
        if neg_mismatch or dir_hits:
            s03 = True
            detail = []
            if neg_mismatch:
                detail.append("negation polarity differs between claim and source sentence")
            if dir_hits:
                detail.append("direction words indicate opposite effects: " + ", ".join(
                    f"claim '{h['claim_term']}' vs source opposite" for h in dir_hits))
            emit("S03", "citation_support", "fact_error", "major",
                 "Cited source contradicts the claim direction",
                 f"Claim: '{q}' | Source sentence: '{best['quote']}'. " + "; ".join(detail) + ".",
                 "Rewrite the claim to match what the cited source actually reports (direction and polarity), or cite a source that supports the current wording.",
                 status="issue", requires_review=False, confidence="medium", evidence=evidence_list,
                 key_extra=f"{link_id}:S03")
            issues["hard"].append("S03")

    # S04: numeric contradiction with the cited source
    conflict_details = []
    missing_nums = []
    if not issues["hard"] or "S03" in issues["hard"]:
        for qn in claim_named:
            same_class = [sn for sn in src_named if sn["class"] == qn["class"]]
            if not same_class:
                missing_nums.append(qn)
                continue
            if not any(num_match(qn, sn) for sn in same_class):
                conflict_details.append((qn, same_class))
    if conflict_details and "S01" not in issues["hard"]:
        parts = []
        for qn, same in conflict_details:
            src_vals = ", ".join(sorted({_num_label(x) for x in same})[:5])
            parts.append(f"claim {_num_label(qn)} vs source {src_vals}")
        emit("S04", "citation_support", "fact_error", "major",
             "Claim numbers contradict the cited source",
             "The claim reports numbers that do not match the cited source: " + "; ".join(parts) + ".",
             "Correct the numbers to match the cited source (or cite the source reporting these numbers); verify the cited version is the latest one.",
             status="issue", requires_review=False, confidence="high", evidence=evidence_list,
             key_extra=f"{link_id}:S04")
        issues["hard"].append("S04")

    # S08: significance contradiction without a numeric conflict
    if not issues["hard"] and side_claim in ("sig", "non") and side_ev in ("sig", "non") and side_claim != side_ev:
        emit("S08", "citation_support", "fact_error", "major",
             "Significance wording contradicts the cited source",
             f"The claim indicates a {'significant' if side_claim == 'sig' else 'non-significant'} result, while the cited source sentence indicates the opposite "
             f"('{best['quote']}').",
             "Align the significance wording with the cited source or cite a source that reports the stated result.",
             status="issue", requires_review=False, confidence="medium", evidence=evidence_list,
             key_extra=f"{link_id}:S08")
        issues["hard"].append("S08")

    # S05: strength overreach
    overreach_reasons = []
    if not issues["hard"]:
        strong_claim = bool(strength.get("strong"))
        causal_claim = bool(strength.get("causal"))
        ev_soft = bool(ev_strength.get("hedged") or ev_strength.get("limited_scope") or ev_strength.get("observational"))
        if strong_claim and (ev_strength.get("hedged") or ev_strength.get("limited_scope")):
            overreach_reasons.append(
                f"claim uses strong wording ({', '.join(strength.get('strong_words', [])[:4])}) while the source sentence is hedged/limited "
                f"({', '.join((ev_strength.get('hedge_words') or ev_strength.get('limited_scope_words') or [])[:4])})")
        if causal_claim and (ev_strength.get("observational") or ev_strength.get("hedged") or ev_strength.get("limited_scope")):
            overreach_reasons.append(
                f"claim uses causal wording ({', '.join(strength.get('causal_words', [])[:4])}) while the source reports observational/hedged evidence "
                f"({', '.join((ev_strength.get('observational_words') or ev_strength.get('hedge_words') or ev_strength.get('limited_scope_words') or [])[:4])})")
        if overreach_reasons and not issues["hard"]:
            emit("S05", "citation_support", "insufficient_evidence", "major",
                 "Claim strength exceeds what the cited source shows",
                 f"The cited source does not support this strength of wording: {'; '.join(overreach_reasons)}. Source sentence: '{best['quote']}'.",
                 "Soften the claim to the source's own wording (association/pilot/limited scope) or cite stronger evidence.",
                 status="issue", requires_review=False, confidence="medium", evidence=evidence_list,
                 key_extra=f"{link_id}:S05")
            issues["soft"].append("S05")

    # S06: scope / population overreach
    if not issues["hard"]:
        human_vs_preclin = bool(strength.get("human_terms") and ev_strength.get("preclinical_terms")
                                and not ev_strength.get("human_terms"))
        universal_vs_limited = bool(strength.get("universal") and (ev_strength.get("limited_scope")
                                                                   or ev_strength.get("preclinical_terms")))
        if human_vs_preclin or universal_vs_limited:
            why = []
            if human_vs_preclin:
                why.append(f"claim refers to human/clinical subjects ({', '.join(strength.get('human_words', [])[:3])}) "
                           f"but the source sentence reports preclinical work ({', '.join(ev_strength.get('preclinical_words', [])[:3])})")
            if universal_vs_limited:
                why.append(f"claim generalises ({', '.join(strength.get('universal_words', [])[:3])}) beyond limited evidence "
                           f"({', '.join((ev_strength.get('limited_scope_words') or ev_strength.get('preclinical_words') or [])[:3])})")
            emit("S06", "citation_support", "insufficient_evidence", "major",
                 "Claim scope or population exceeds the cited evidence",
                 "; ".join(why) + f". Source sentence: '{best['quote']}'.",
                 "Restrict the claim to the population/scope actually studied by the cited source, or add evidence from the target population.",
                 status="issue", requires_review=False, confidence="medium", evidence=evidence_list,
                 key_extra=f"{link_id}:S06")
            issues["soft"].append("S06")

    # S07: claimed number absent from the whole cited source
    if not issues["hard"] and missing_nums:
        vals = ", ".join(_num_label(x) for x in missing_nums)
        emit("S07", "citation_support", "insufficient_evidence", "major",
             "Claimed number does not appear in the cited source",
             f"The claim reports {vals}, but no value of the same kind appears anywhere in the available text of source(s) "
             f"{', '.join(s['source_id'] for s in src_with_text)}.",
             "Verify the number against the cited source, cite the source that actually reports it, or remove the specific number.",
             status="needs_review", requires_review=True, confidence="medium", evidence=evidence_list,
             key_extra=f"{link_id}:S07")
        issues["soft"].append("S07")

    # S02: partial topical coverage (no other rule fired)
    if not issues["hard"] and not issues["soft"] and coverage < 0.65:
        emit("S02", "citation_support", "insufficient_evidence", "minor",
             "Cited source only partially matches the claim wording",
             f"The claim and the best-matching source sentence share {len(shared)} content token(s) "
             f"({', '.join(sorted(shared)) or 'none'}), coverage {coverage:.2f} < 0.65. Source sentence: '{best['quote']}'.",
             "Check whether the source fully supports every element of the claim; narrow the claim or add the missing source.",
             status="issue", requires_review=False, confidence="low", evidence=evidence_list,
             key_extra=f"{link_id}:S02")
        issues["soft"].append("S02")

    # abstract-only caveat
    abstract_only = all((s.get("text_kind") == "abstract") for s in src_with_text)
    if abstract_only:
        emit("E03", "citation_support", "insufficient_evidence", "minor",
             "Support judged from the abstract only",
             f"Only abstract text was available for {', '.join(s['source_id'] for s in src_with_text)}; full-text context (methods, tables) was not checked.",
             "Add the full text or the relevant results section as a source and rerun before treating the support verdict as final.",
             status="needs_review", requires_review=True, confidence="high", evidence=evidence_list,
             key_extra=f"{link_id}:E03")
        link["notes"].append("abstract_only")

    # ---- final verdict ----
    verdict = "supported"
    if issues["hard"]:
        verdict = "unsupported"
    elif issues["soft"]:
        verdict = "partially_supported"
    if has_correction and verdict == "supported":
        verdict = "partially_supported"
    if ctx_notes and "preprint_only" in ctx_notes and verdict == "supported":
        verdict = "partially_supported"
    if "version_discrepancy" in ctx_notes and explicit_version and verdict == "supported" and version_material_diff:
        verdict = "partially_supported"
        link["notes"].append("cited version matches the claim but is superseded; downgraded to partially_supported")
    if abstract_only and verdict == "supported":
        verdict = "partially_supported"

    link["verdict"] = verdict
    link["verdict_label"] = VERDICT_ZH.get(verdict, verdict)
    for f in findings[start_i:]:
        f["judgment"] = verdict
        f["verdict_label"] = link["verdict_label"]
    if not link["rule_ids"]:
        link["notes"].append("no citation-support issue detected")
    link["notes"].append(f"judged_against={judged_against}")
    return link
