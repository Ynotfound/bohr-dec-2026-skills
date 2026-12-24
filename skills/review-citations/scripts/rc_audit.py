"""Audit pipeline, result assembly, extra edits, comparison and demo runner."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

from rc_io import (
    CASE_ID_KEYS, Harvester, InputError, segment_document, find_spans, locate_span, sha256_text,
)
from rc_citations import collect_references, analyze_citations
from rc_model import (
    FACETS, FACET_ZH, PROBLEM_TYPES, PROBLEM_TYPE_ZH, SEVERITIES, SEVERITY_ZH,
    FINDING_STATUSES, RESULT_STATUSES, VERDICTS, VERDICT_ZH,
    SEVERITY_ALIASES, VERDICT_ALIASES, PROBLEM_TYPE_ALIASES, map_enum,
    make_finding, evidence_item,
)
import rc_numbers
from rc_support import extract_claims, evaluate_support
from rc_rules import run_rules, VERSION as RULES_VERSION
from rc_contract import (
    DEFAULT_FIELDS, fill_contract, verify_result, render_markdown, render_html,
    write_json, write_text, canonical_field,
)

VERSION = "1.1.0"

RULE_CATALOG = {
    # citations and references
    "C01": "in-text numeric citation target missing from reference list",
    "D01": "duplicate reference entries for the same work",
    "D02": "reference entry never cited in text",
    "D03": "incomplete reference entry",
    "D04": "author-year in-text year differs from reference entry",
    "D05": "duplicate reference number",
    "D06": "author-year in-text citation unresolved",
    "D07": "reference metadata (year/volume/issue/pages/DOI) disagrees with the matched source record",
    "D08": "reference identifier points to or conflicts with a different work",
    "D09": "reference identifier is a placeholder or malformed",
    "D10": "author-year in-text citation matches several distinct reference entries (ambiguous)",
    "D11": "possible duplicate reference entries with near-identical titles",
    # numeric consistency
    "T01": "sample-size totals differ across sections",
    "T02": "significance wording contradicts p-value",
    "T03": "same-direction p-values differ across sections",
    "T04": "significance wording contradicts confidence interval",
    "T05": "effect estimate outside its own confidence interval",
    "T06": "impossible p-value (p <= 0)",
    "T07": "reversed confidence interval bounds",
    "T08": "fraction numerator exceeds denominator",
    "T09": "count does not match reported percentage",
    "T10": "percentage exceeds 100% without a change context",
    "T11": "table N-column sum does not match table total",
    "T12": "table percentage cell conflicts with text percentage",
    "T13": "percentage differs between abstract/conclusion and body",
    "T14": "abstract value not found in body or tables",
    "T15": "p-value at the alpha boundary or borderline wording",
    "T16": "invalid ratio-type effect estimate",
    "T17": "subgroup counts exceed total or sum",
    "T18": "significance conclusion conflicts between abstract and body",
    "T19": "abstract significance claim not traceable in results",
    "T20": "effect estimate differs between sections",
    "A02": "conclusion value absent from Results/Discussion/tables",
    # citation support
    "R01": "claim cites a retracted reference",
    "R02": "cited reference has a correction/erratum",
    "R03": "claim relies on a preprint without a peer-reviewed version",
    "R04": "claim cites a preprint superseded by a published version",
    "E01": "citation support cannot be verified (no source text)",
    "E02": "cited reference has no source record",
    "E03": "citation support is based on abstract only",
    "S01": "cited source is topically unrelated",
    "S02": "cited source covers only part of the claim",
    "S03": "cited source contradicts the claim direction/polarity",
    "S04": "claimed number contradicts the cited source",
    "S05": "claim overstates the strength or causality of the source",
    "S06": "claim overgeneralises population/scope beyond the source",
    "S07": "claimed number absent from the cited source",
    "S08": "significance wording contradicts the cited source",
    "U01": "specific external claim without citation",
    "U02": "attribution phrase without citation",
    # argument chain
    "A01": "causal wording beyond an observational design",
    "A03": "universal claim beyond the study population",
    "A05": "consensus or 'well-known' claim without citation",
    "A07": "limitations of the study not discussed",
    # method design
    "M01": "no control/comparator group for efficacy claims",
    "M02": "primary outcome defined in Methods not reported in Results",
    # academic norms
    "N01": "data availability declaration missing",
    "N02": "code availability declaration missing",
    "N03": "conflict of interest declaration missing",
    "N04": "funding declaration missing",
    "N05": "author contributions declaration missing",
    "N06": "ethics approval declaration missing",
}
RULE_IDS = sorted(RULE_CATALOG)

THRESHOLDS = {
    "topical_overlap_min_shared_tokens": 2,
    "topical_overlap_min_coverage": 0.25,
    "partial_coverage": 0.65,
    "polarity_min_coverage": 0.35,
    "numeric_tolerance_abs_base": 0.01,
    "numeric_tolerance_half_ulp_of_precision": True,
    "default_alpha": 0.05,
    "title_match_jaccard_source": 0.6,
    "title_match_jaccard_version": 0.7,
    "title_jaccard_reference_source_match": 0.6,
    "title_jaccard_reference_source_conflict": 0.25,
    "near_duplicate_title_jaccard": 0.75,
    "full_manuscript_min_chars": 1200,
    "efficacy_small_sample_n": 200,
}

LIMITATIONS = [
    "Offline and deterministic: no network lookup, no DOI resolution, no PDF OCR; PDF text requires pdftotext or a Python PDF library available in the environment.",
    "Claim/source support is judged by lexical overlap, number matching, polarity/strength/scope cues and metadata; paraphrase-heavy or metaphorical claims can be misjudged and are surfaced as needs_review where uncertain.",
    "Numeric checks are pattern based; unusual reporting styles (Bayesian intervals, non-standard effect names, values split across sentences) may be missed and are listed as not_checked where relevant.",
    "Missing-declaration findings (N01-N06) are only emitted for manuscripts with a complete section structure (>= 3 canonical sections or Methods+Results and >= 1200 characters); excerpts are reported as not_checked.",
    "No domain fact database is available, so a claim that is factually wrong but supported by the cited source is not flagged as a world-knowledge error.",
    "Reference parsing supports numeric ([n], (n), n.), parenthetical/narrative author-year (including bare 'Smith et al. 2020', multi-year groups and CJK '等/和/与' forms) and diacritic folding; exotic bibliography formats fall back to heuristic field extraction (flag D03 when fields are missing).",
    "Reference metadata checks (D07/D08) compare the reference entry only against the source records supplied in the input; they cannot confirm which record is correct and never query external registries, so mismatches are marked needs_review.",
]


# ---------------------------------------------------------------------------
# pipeline
# ---------------------------------------------------------------------------

def _sentence_map(bundle, segs):
    out = {}
    for d in bundle["docs"]:
        seg = segs.get(d["name"])
        if not seg:
            continue
        for s in seg["sentences"]:
            out[s["sid"]] = s
    return out


def _naive_reference_findings(bundle, segs, refs, citations):
    """naive_numbering baseline: only reference/citation bookkeeping (C01,D01,D02,D04,D06)."""
    findings = []
    smap = _sentence_map(bundle, segs)
    for occ in citations.get("missing", []):
        s = smap.get(occ.get("sid"))
        if not s:
            continue
        if occ.get("resolution") == "numeric_not_found":
            f = make_finding("C01", "citation_support", "fact_error", "major",
                             "In-text citation target is missing from the reference list",
                             s["loc"], s["quote"],
                             f"The marker '{occ.get('marker')}' cites reference number {occ.get('item_raw')}, but no such entry exists.",
                             "Add the missing reference entry or renumber the marker.",
                             confidence="high", status="issue", key_extra=occ.get("id", ""))
        else:
            f = make_finding("D06", "citation_support", "insufficient_evidence", "major",
                             "Author-year citation could not be matched to a reference entry",
                             s["loc"], s["quote"],
                             f"The marker '{occ.get('marker')}' could not be resolved to a reference entry.",
                             "Check the author-year citation or add the missing reference.",
                             confidence="medium", status="needs_review", requires_review=True,
                             key_extra=occ.get("id", ""))
        f["occurrence_id"] = occ.get("id")
        findings.append(f)
    for occ in citations.get("year_mismatches", []):
        s = smap.get(occ.get("sid"))
        if not s:
            continue
        ref = citations["by_ref_id"].get(occ.get("ref_id"))
        f = make_finding("D04", "factual", "fact_error", "minor",
                         "In-text year does not match the reference entry",
                         s["loc"], s["quote"],
                         f"Marker '{occ.get('marker')}' vs reference year {ref.get('year') if ref else '?'}.",
                         "Correct the year or reference.",
                         confidence="high", status="needs_review", requires_review=True,
                         key_extra=f"{occ.get('id')}:{occ.get('ref_id')}")
        f["occurrence_id"] = occ.get("id")
        f["ref_id"] = occ.get("ref_id")
        findings.append(f)
    for group in citations.get("duplicate_groups", []):
        r0 = group[0]
        loc = r0.get("loc") or {"doc": "references", "section": "References", "section_kind": "references",
                                "char_start": 0, "char_end": 0, "synthetic": True,
                                "locator": f"references:{r0.get('ref_id')}"}
        ids = [str(r.get("ref_id")) for r in group]
        f = make_finding("D01", "academic_norm", "normative_issue", "minor",
                         "Duplicate reference entries for the same work",
                         loc, r0.get("raw") or "",
                         f"References {', '.join(ids)} resolve to the same work (shared DOI/title).",
                         "Keep one entry and update the markers.",
                         confidence="high", status="issue", key_extra="dup:" + ",".join(ids))
        f["ref_ids"] = [r.get("ref_id") for r in group]
        findings.append(f)
    for ref in citations.get("uncited", []):
        loc = ref.get("loc") or {"doc": "references", "section": "References", "section_kind": "references",
                                 "char_start": 0, "char_end": 0, "synthetic": True,
                                 "locator": f"references:{ref.get('ref_id')}"}
        f = make_finding("D02", "academic_norm", "normative_issue", "minor",
                         "Reference entry is never cited in the text",
                         loc, ref.get("raw") or "",
                         f"Reference [{ref.get('ref_id')}] has no matching in-text citation.",
                         "Cite it or remove it.",
                         confidence="medium", status="issue", key_extra=f"uncited:{ref.get('ref_id')}")
        f["ref_id"] = ref.get("ref_id")
        findings.append(f)
    return findings


def run_pipeline(case_path=None, task_path=None, with_dirs=None, case_obj=None, level="full"):
    """Execute the audit pipeline up to a given level.

    level: 'naive_numbering' (references/citations only),
           'numeric_only' (adds numeric, norms, argument/method checks),
           'full' (adds citation-support verification and source authority).
    """
    h = Harvester(case_path=case_path, task_path=task_path, with_dirs=with_dirs, case_obj=case_obj)
    bundle = h.harvest()
    segs = {d["name"]: segment_document(d) for d in bundle["docs"]}
    refs = collect_references(bundle, segs)
    citations = analyze_citations(bundle, segs, refs)
    if level == "naive_numbering":
        findings = _naive_reference_findings(bundle, segs, refs, citations)
        return {
            "bundle": bundle, "segs": segs, "refs": refs, "citations": citations,
            "info": {"alpha": 0.05, "alpha_source": "default", "sentences": [], "by_sid": {}},
            "claims": [], "sup": {"findings": [], "links": [], "sources": [], "version_groups": [],
                                  "source_links": [], "source_conflicts": []},
            "num": {"findings": [], "checks": [], "tables": [], "stats": {}},
            "rules": {"findings": findings, "not_checked": [], "norm_checks": [], "reference_checks": [],
                      "context": {}, "is_full_manuscript": False},
            "levels_used": ["naive_numbering"],
        }
    info = rc_numbers.annotate(bundle, segs)
    claims = extract_claims(bundle, segs, refs, citations)
    if level == "numeric_only":
        for c in claims:
            c["support"] = {"verdict": None, "verdict_label": None, "links": [], "links_detail": [], "notes": []}
            c.pop("_occs", None)
        sup = {"findings": [], "links": [], "sources": [], "version_groups": [], "source_links": [],
               "source_conflicts": []}
        levels_used = ["naive_numbering", "numeric_only"]
    else:
        sup = evaluate_support(bundle, segs, refs, citations, claims, info)
        levels_used = ["naive_numbering", "numeric_only", "full"]
    num = rc_numbers.run_checks(bundle, segs, info)
    rules = run_rules(bundle, segs, refs, citations, claims, sup["links"], info, support=sup)
    return {
        "bundle": bundle, "segs": segs, "refs": refs, "citations": citations, "info": info,
        "claims": claims, "sup": sup, "num": num, "rules": rules, "levels_used": levels_used,
    }


# ---------------------------------------------------------------------------
# helpers on findings
# ---------------------------------------------------------------------------

def _strip_internal(obj):
    if isinstance(obj, dict):
        return {k: _strip_internal(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [_strip_internal(x) for x in obj]
    return obj


def _doc_order(bundle):
    order = {}
    for i, d in enumerate(bundle.get("docs", [])):
        order[d["name"]] = i
    order["input_claim"] = len(order) + 1
    return order


def _sort_and_id(findings, order):
    def key(f):
        loc = f.get("loc") or {}
        doc = loc.get("doc")
        return (
            order.get(doc, 999),
            loc.get("char_start") if isinstance(loc.get("char_start"), int) else 0,
            loc.get("char_end") if isinstance(loc.get("char_end"), int) else 0,
            str(f.get("rule_id") or ""),
            str(f.get("title") or ""),
            str(f.get("quote_sha256") or ""),
        )

    ordered = sorted(findings, key=key)
    out = []
    for i, f in enumerate(ordered, 1):
        g = dict(f)
        g["id"] = f"F{i:03d}"
        out.append(g)
    return out


def _dedupe_findings(findings):
    seen = set()
    out = []
    dup = 0
    for f in findings:
        k = f.get("_key")
        if k is None:
            k = f"{f.get('rule_id')}|{(f.get('loc') or {}).get('doc')}|{(f.get('loc') or {}).get('char_start')}|{f.get('quote_sha256')}"
        if k in seen:
            dup += 1
            continue
        seen.add(k)
        out.append(f)
    return out, dup


def _canon_facet(v):
    if v in FACETS:
        return v
    s = str(v or "").strip().lower().replace("-", "_").replace(" ", "_")
    for k, zh in FACET_ZH.items():
        if s == k or s == zh:
            return k
    alias = {"fact": "factual", "citation": "citation_support", "citations": "citation_support",
             "citation_support_verification": "citation_support", "method": "method_design",
             "methods": "method_design", "statistics": "statistical_report", "stat": "statistical_report",
             "numeric": "statistical_report", "argument": "argument_chain",
             "arguments": "argument_chain", "norm": "academic_norm", "norms": "academic_norm"}
    return alias.get(s)


def _resolve_quote_span(quote, doc_hint, bundle, segs):
    docs = bundle["docs"]
    ordered = []
    if doc_hint:
        ordered.extend([d for d in docs if d["name"] == doc_hint])
    ordered.extend([d for d in docs if d["name"] != doc_hint])
    for d in ordered:
        seg = segs.get(d["name"])
        if not seg:
            continue
        spans = find_spans(d["text"], quote)
        if spans:
            s0, e0, _m = spans[0]
            loc = locate_span(seg, s0, e0, doc_name=d["name"])
            return loc, d["text"][s0:e0], len(spans), d["name"]
    return None, None, 0, None


def _build_extra_finding(spec, bundle, segs, notes):
    if not isinstance(spec, dict):
        raise InputError("extra.add entries must be JSON objects")
    rule_id = str(spec.get("rule_id") or "MANUAL").strip() or "MANUAL"
    facet = _canon_facet(spec.get("facet") or "factual")
    if facet is None:
        raise InputError(f"extra.add[{rule_id}]: unknown facet {spec.get('facet')!r}; use one of {FACETS}")
    ptype = map_enum(spec.get("problem_type"), PROBLEM_TYPE_ALIASES, default="fact_error")
    severity = map_enum(spec.get("severity"), SEVERITY_ALIASES, default="major")
    status = str(spec.get("status") or ("needs_review" if spec.get("requires_review") else "issue"))
    if status not in FINDING_STATUSES:
        raise InputError(f"extra.add[{rule_id}]: invalid status {status!r}; use one of {FINDING_STATUSES}")
    title = str(spec.get("title") or "").strip()
    reason = str(spec.get("reason") or "").strip()
    suggestion = str(spec.get("suggestion") or "").strip()
    if not title or not reason:
        raise InputError(f"extra.add[{rule_id}]: title and reason are required")
    quote_in = spec.get("quote") or ""
    simulated = bool(spec.get("synthetic_loc"))
    if simulated and not quote_in:
        sl = spec.get("synthetic_loc") or {}
        doc_name = sl.get("doc") or (bundle["docs"][0]["name"] if bundle["docs"] else "manuscript")
        section = sl.get("section") or "manual"
        loc = {"doc": doc_name, "section": section, "section_kind": sl.get("section_kind") or "body",
               "paragraph": None, "sentence": None, "line": None, "char_start": 0, "char_end": 0,
               "synthetic": True, "locator": f"{doc_name} \u00a7{section} [0-0]"}
        quote = ""
    else:
        if not quote_in:
            raise InputError(f"extra.add[{rule_id}]: quote is required (or provide synthetic_loc with empty quote)")
        loc, quote, nhits, used_doc = _resolve_quote_span(quote_in, spec.get("doc"), bundle, segs)
        if loc is None:
            raise InputError(f"extra.add[{rule_id}]: quote not found verbatim in input documents: {quote_in[:120]!r}")
        if nhits > 1:
            notes.append(f"extra finding {rule_id}: quote matched {nhits} places in {used_doc}; first occurrence used")
    evs = []
    for j, ev in enumerate(spec.get("evidence") or []):
        if not isinstance(ev, dict):
            raise InputError(f"extra.add[{rule_id}] evidence[{j}] must be an object")
        kind = ev.get("kind") or "source"
        if kind == "metadata" or ev.get("verified") is False:
            sid = ev.get("source_id")
            quote = str(ev.get("quote") or "(metadata only)")
            locs = {"doc": f"source:{sid}" if sid else "metadata", "source_id": sid,
                    "section": "source_metadata", "section_kind": "source",
                    "locator": f"metadata:{sid or ev.get('ref_id') or rule_id}"}
            item = evidence_item(locs, quote, kind="metadata", source_id=sid, ref_id=ev.get("ref_id"),
                                 verified=False, note=ev.get("note") or "metadata evidence supplied in extra JSON")
        elif kind == "source":
            sid = ev.get("source_id")
            src = next((s for s in bundle.get("sources", []) if s.get("source_id") == sid), None)
            if src is None:
                raise InputError(f"extra.add[{rule_id}] evidence[{j}]: unknown source_id {sid!r}")
            q = str(ev.get("quote") or "")
            if not q or q not in (src.get("text") or ""):
                raise InputError(f"extra.add[{rule_id}] evidence[{j}]: quote not found verbatim in source {sid}")
            st = (src.get("text") or "").find(q)
            locs = {"doc": f"source:{sid}", "source_id": sid, "section": "source_text", "section_kind": "source",
                    "char_start": st, "char_end": st + len(q), "locator": f"source:{sid} [{st}-{st + len(q)}]"}
            item = evidence_item(locs, q, kind="source", source_id=sid, ref_id=ev.get("ref_id"),
                                 verified=True, note=ev.get("note"))
        elif kind in ("manuscript", "doc", "document"):
            q = str(ev.get("quote") or "")
            loc2, q2, nh, _ = _resolve_quote_span(q, ev.get("doc"), bundle, segs)
            if loc2 is None:
                raise InputError(f"extra.add[{rule_id}] evidence[{j}]: quote not found verbatim in input documents")
            item = evidence_item(loc2, q2, kind="manuscript", verified=True, note=ev.get("note"))
        else:
            raise InputError(f"extra.add[{rule_id}] evidence[{j}]: unsupported kind {kind!r} "
                             "(use 'source' verbatim, 'manuscript' verbatim, or 'metadata' with verified=false)")
        evs.append(item)
    f = make_finding(
        rule_id, facet, ptype, severity, title, loc, quote, reason, suggestion,
        confidence=str(spec.get("confidence") or "medium"),
        requires_review=bool(spec.get("requires_review", status == "needs_review")),
        status=status, evidence=evs, claim=spec.get("claim") if spec.get("claim") is not None else quote,
        key_extra=f"extra:{rule_id}:{quote[:60]}",
    )
    if spec.get("claim_id"):
        f["claim_id"] = spec["claim_id"]
    if spec.get("ref_id"):
        f["ref_id"] = spec["ref_id"]
    if spec.get("source_extra"):
        f["source"] = "extra"
    return f


def _match_exclusion(f, ex):
    if not isinstance(ex, dict):
        return False
    if ex.get("finding_id") and ex["finding_id"] != f.get("id"):
        return False
    if ex.get("rule_id") and ex["rule_id"] != f.get("rule_id"):
        return False
    if not ex.get("finding_id") and not ex.get("rule_id"):
        return False
    if ex.get("claim_id") and ex["claim_id"] != f.get("claim_id"):
        return False
    if ex.get("quote_contains"):
        probes = [ex["quote_contains"]] if isinstance(ex["quote_contains"], str) else list(ex["quote_contains"])
        hay = " ".join(str(f.get(k) or "") for k in ("quote", "title", "reason", "claim"))
        if not any(str(p) in hay for p in probes):
            return False
    if ex.get("locator_contains") and str(ex["locator_contains"]) not in str(f.get("locator") or ""):
        return False
    if ex.get("title_contains"):
        probes = [ex["title_contains"]] if isinstance(ex["title_contains"], str) else list(ex["title_contains"])
        if not any(str(p) in str(f.get("title") or "") for p in probes):
            return False
    return True


# ---------------------------------------------------------------------------
# result assembly
# ---------------------------------------------------------------------------

def _digest(result):
    payload = {k: v for k, v in result.items() if k not in ("change_records", "result_digest", "run_log")}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _ref_summary(refs, source_flags=None):
    source_flags = source_flags or {}
    out = []
    for r in refs:
        rid = r.get("ref_id")
        sf = source_flags.get(rid) or {}
        out.append({
            "ref_id": rid, "number": r.get("number"),
            "authors": r.get("authors") or [], "year": r.get("year"), "title": r.get("title"),
            "venue": r.get("venue"), "doi": r.get("doi"), "arxiv": r.get("arxiv"),
            "pmid": r.get("pmid"), "url": r.get("url"), "raw": r.get("raw"),
            "volume": r.get("volume") or "", "issue": r.get("issue") or "", "pages": r.get("pages") or "",
            "year_suffix": r.get("year_suffix") or "",
            "identifier_issues": list(r.get("identifier_issues") or []),
            "origin": r.get("origin"), "source_type": r.get("source_type"),
            "is_preprint": bool(r.get("is_preprint")), "retracted": bool(r.get("retracted") or sf.get("retracted")),
            "corrected": bool(r.get("corrected") or sf.get("corrected")), "cited": bool(r.get("cited")),
            "cited_by": list(r.get("cited_by") or []),
            "parse_quality": list(r.get("parse_quality") or []),
            "locator": (r.get("loc") or {}).get("locator"),
        })
    return out


def _support_table(claims, links):
    by_id = {l["link_id"]: l for l in links}
    rows = []
    for c in claims:
        sup = c.get("support") or {}
        link_ids = sup.get("links") or []
        if not link_ids:
            continue
        full_links = []
        union_rules = []
        best_ev = None
        best_ev_link = None
        for lid in link_ids:
            l = by_id.get(lid)
            if not l:
                continue
            full_links.append({
                "link_id": l["link_id"], "ref_id": l.get("ref_id"), "ref_number": l.get("ref_number"),
                "marker": l.get("marker"), "verdict": l.get("verdict"), "verdict_label": l.get("verdict_label"),
                "rule_ids": list(l.get("rule_ids") or []), "evidence": list(l.get("evidence") or []),
                "notes": list(l.get("notes") or []), "coverage": l.get("coverage"),
            })
            for rid in l.get("rule_ids") or []:
                if rid not in union_rules:
                    union_rules.append(rid)
            evs = [e for e in (l.get("evidence") or []) if e.get("verified") is True]
            if evs and best_ev is None:
                best_ev = evs[0]
                best_ev_link = l
        ref_ids = []
        for l in full_links:
            if l.get("ref_id") and l["ref_id"] not in ref_ids:
                ref_ids.append(l["ref_id"])
        rows.append({
            "claim_id": c["claim_id"], "claim_quote": c.get("quote"), "claim_locator": c.get("locator"),
            "claim_type": c.get("claim_type"), "section": c.get("section"), "section_kind": c.get("section_kind"),
            "ref_id": ref_ids[0] if ref_ids else None, "ref_ids": ref_ids,
            "aggregate_verdict": sup.get("verdict"), "verdict_label": sup.get("verdict_label"),
            "citation_rule_ids": union_rules,
            "links": full_links,
            "best_evidence_locator": (best_ev or {}).get("locator") if best_ev else None,
            "best_evidence_quote": (best_ev or {}).get("quote") if best_ev else None,
            "best_evidence_source_id": (best_ev or {}).get("source_id") if best_ev else None,
            "note": "; ".join(sup.get("notes") or []) or None,
        })
    return rows


def _numeric_check_rows(num, info):
    rows = []
    by_sid = info.get("by_sid") or {}
    for c in num.get("checks") or []:
        s = by_sid.get(c.get("sentence"))
        rows.append({
            "id": c.get("id"), "rule_id": c.get("rule_id"), "check": c.get("detail"),
            "detail": c.get("detail"), "status": c.get("status"),
            "sentence_id": c.get("sentence"), "pair": c.get("pair"),
            "quote": s["quote"] if s else "", "locator": s["locator"] if s else "",
        })
    return rows


def _build_uncertainties(findings, claims, links, sources, rules_res):
    out = []
    und = [l["link_id"] for l in links if l.get("verdict") == "undetermined"]
    if und:
        out.append(f"{len(und)} citation link(s) could not be resolved to verifiable source content: {', '.join(und)}.")
    meta_only = []
    for l in links:
        if l.get("verdict") in ("supported", "partially_supported", "unsupported"):
            evs = l.get("evidence") or []
            if evs and not any(e.get("verified") is True for e in evs):
                meta_only.append(l["link_id"])
    if meta_only:
        out.append(f"{len(meta_only)} link(s) are judged from source metadata only (no verbatim source text): {', '.join(meta_only)}.")
    abst = [l["link_id"] for l in links if l.get("abstract_only")]
    if abst:
        out.append(f"{len(abst)} link(s) rely on abstract-only source text: {', '.join(abst)}.")
    low = [f["id"] for f in findings if f.get("confidence") == "low"]
    if low:
        out.append(f"{len(low)} finding(s) have low confidence and should be reviewed by a human: {', '.join(low)}.")
    rc_rows = rules_res.get("reference_checks") or []
    rc_bad = [r for r in rc_rows if r.get("status") == "mismatch"]
    if rc_bad:
        refs_bad = sorted({str(r.get("ref_id")) for r in rc_bad})
        out.append(f"{len(rc_bad)} reference/source metadata check(s) disagree for reference(s) {', '.join(refs_bad)}; "
                   "the correct value must be confirmed against the publisher record (see reference_checks).")
    nr = [f["id"] for f in findings if f.get("requires_review")]
    if nr:
        out.append(f"{len(nr)} finding(s) are marked requires_review: {', '.join(nr)}.")
    if rules_res.get("is_full_manuscript") is False:
        out.append("The manuscript input appears to be an excerpt; full-manuscript norm and cross-section checks were not asserted.")
    nc_reasons = {n.get("reason") for n in (rules_res.get("not_checked") or []) if isinstance(n, dict)}
    if "citation_style_not_detected" in nc_reasons:
        out.append("In-text citation markers could not be detected automatically (numbered reference list present, no markers recognised); citation support and uncited-reference checks require manual matching.")
    return out


def _compute_status(findings, uncertainties, rules_res, bundle, mode, draft):
    if draft:
        return "partial"
    substantive = [f for f in findings if f.get("status") == "issue" and not f.get("advisory")]
    if substantive:
        return "issues_found"
    review = [f for f in findings if f.get("status") == "needs_review" or f.get("requires_review")]
    if review:
        return "needs_review"
    manuscript_docs = [d for d in bundle["docs"] if d["role"] in ("manuscript", "extra")]
    if not manuscript_docs or rules_res.get("is_full_manuscript") is False:
        return "partial"
    if findings or uncertainties:
        # only advisory/info findings remain; uncertainties keep the run in review
        return "needs_review" if uncertainties else "pass"
    return "pass"


def assemble_result(pipe, extra=None, suppress=None, mode="full", previous=None, draft=False, extra_notes=None):
    bundle = pipe["bundle"]
    segs = pipe["segs"]
    refs = pipe["refs"]
    info = pipe["info"]
    claims = pipe["claims"]
    sup = pipe["sup"]
    num = pipe["num"]
    rules_res = pipe["rules"]
    order = _doc_order(bundle)
    notes = list(extra_notes or [])

    # base findings
    base = []
    base.extend(num.get("findings") or [])
    base.extend(sup.get("findings") or [])
    base.extend(rules_res.get("findings") or [])
    base, n_dup = _dedupe_findings(base)
    if n_dup:
        notes.append(f"{n_dup} duplicate internal finding(s) merged by rule/location key")

    suppressed = sorted(set(str(x) for x in (suppress or []) if str(x).strip()))
    suppress_hits = 0
    if suppressed:
        kept = []
        for f in base:
            if f.get("rule_id") in suppressed:
                suppress_hits += 1
            else:
                kept.append(f)
        base = kept
        notes.append(f"suppressed rules: {', '.join(suppressed)} ({suppress_hits} finding(s) removed)")

    # pre-id for finding_id exclusion
    base_with_ids = _sort_and_id(base, order)

    extra = extra or {}
    exclusions = extra.get("exclude") or []
    if isinstance(exclusions, dict):
        exclusions = [exclusions]
    excluded_hits = 0
    survivors = []
    for f in base_with_ids:
        if any(_match_exclusion(f, ex) for ex in exclusions):
            excluded_hits += 1
            continue
        survivors.append(f)
    extra_added = 0
    for spec in extra.get("add") or []:
        survivors.append(_build_extra_finding(spec, bundle, segs, notes))
        extra_added += 1
    if exclusions:
        notes.append(f"extra exclusions applied: {excluded_hits} finding(s) removed")
    if extra_added:
        notes.append(f"manual extra findings added: {extra_added}")
    for nt in extra.get("notes") or []:
        notes.append(str(nt))

    findings = _sort_and_id(survivors, order)
    for f in findings:
        f.pop("_key", None)
        f.pop("_link_id", None)
        f.pop("id", None)
    findings = _sort_and_id(findings, order)
    # recompute advisory flag after ids assigned
    for f in findings:
        f["advisory"] = bool(f.get("problem_type") == "suggestion" or f.get("severity") == "info")
    findings = [_strip_internal(f) for f in findings]

    # references / sources / support table
    src_flags = {}
    for s in sup.get("sources") or []:
        for rid in s.get("ref_ids") or []:
            d = src_flags.setdefault(rid, {"retracted": False, "corrected": False})
            if s.get("retracted"):
                d["retracted"] = True
            if s.get("corrected"):
                d["corrected"] = True
    ref_summary = _ref_summary(refs, src_flags)
    sources_summary = _strip_internal(sup.get("sources") or [])
    version_groups = _strip_internal(sup.get("version_groups") or [])
    support_table = _strip_internal(_support_table(claims, sup.get("links") or []))
    claims_clean = _strip_internal(claims)
    links_clean = _strip_internal(sup.get("links") or [])
    numeric_rows = _numeric_check_rows(num, info)
    norm_checks = rules_res.get("norm_checks") or []
    reference_checks = rules_res.get("reference_checks") or []
    not_checked = rules_res.get("not_checked") or []
    uncertainties = _build_uncertainties(findings, claims_clean, links_clean, sources_summary, rules_res)

    # summary
    by_severity = {s: 0 for s in SEVERITIES}
    by_facet = {s: 0 for s in FACETS}
    by_status = {s: 0 for s in FINDING_STATUSES}
    by_problem_type = {s: 0 for s in PROBLEM_TYPES}
    by_rule = {}
    requires_review = 0
    for f in findings:
        by_severity[f["severity"]] = by_severity.get(f["severity"], 0) + 1
        by_facet[f["facet"]] = by_facet.get(f["facet"], 0) + 1
        by_status[f["status"]] = by_status.get(f["status"], 0) + 1
        by_problem_type[f["problem_type"]] = by_problem_type.get(f["problem_type"], 0) + 1
        by_rule[f["rule_id"]] = by_rule.get(f["rule_id"], 0) + 1
        if f.get("requires_review"):
            requires_review += 1
    verdict_counts = {v: 0 for v in VERDICTS}
    for c in claims_clean:
        v = (c.get("support") or {}).get("verdict")
        if v in verdict_counts:
            verdict_counts[v] += 1
    checks = num.get("checks") or []
    checks_failed = sum(1 for c in checks if c.get("status") == "fail")
    summary = {
        "total_findings": len(findings),
        "by_severity": by_severity,
        "by_facet": by_facet,
        "by_status": by_status,
        "by_problem_type": by_problem_type,
        "by_rule": {k: by_rule[k] for k in sorted(by_rule)},
        "requires_review_total": requires_review,
        "advisory_total": sum(1 for f in findings if f.get("advisory")),
        "claims_total": len(claims_clean),
        "cited_claims": sum(1 for c in claims_clean if (c.get("support") or {}).get("links")),
        "citation_links_total": len(links_clean),
        "verdict_counts": verdict_counts,
        "references_total": len(ref_summary),
        "references_cited": sum(1 for r in ref_summary if r.get("cited")),
        "references_uncited": sum(1 for r in ref_summary if not r.get("cited")),
        "sources_total": len(sources_summary),
        "sources_with_text": sum(1 for s in sources_summary if s.get("text_chars")),
        "version_groups_total": len(version_groups),
        "numeric_checks_total": len(checks),
        "numeric_checks_failed": checks_failed,
        "tables_checked": len(num.get("tables") or []),
        "norm_checks_total": len(norm_checks),
        "norm_checks_missing": sum(1 for n in norm_checks if n.get("status") == "missing"),
        "reference_checks_total": len(reference_checks),
        "reference_checks_mismatched": sum(1 for r in reference_checks if r.get("status") == "mismatch"),
        "not_checked_total": len(not_checked),
        "uncertainties_total": len(uncertainties),
    }

    status = _compute_status(findings, uncertainties, rules_res, bundle, mode, draft)
    if mode == "naive_numbering":
        status = "issues_found" if any(f.get("status") == "issue" and not f.get("advisory") for f in findings) else (
            "needs_review" if findings else "partial")

    manuscript_docs = [d for d in bundle["docs"] if d["role"] in ("manuscript", "extra")]
    method = {
        "name": "review-citations",
        "version": VERSION,
        "mode": mode,
        "levels_used": pipe.get("levels_used") or [],
        "alpha": info.get("alpha"),
        "alpha_source": info.get("alpha_source"),
        "rules": RULE_IDS,
        "thresholds": THRESHOLDS,
        "limitations": LIMITATIONS,
    }
    run_log = {
        "mode": mode,
        "stages": ["harvest", "segment", "references", "citations", "numeric_annotate", "claims",
                   "support_verification", "numeric_checks", "rules_norms", "reference_checks",
                   "extra_edits", "verify"],
        "inputs": {
            "documents": [{"name": d["name"], "role": d["role"], "chars": len(d["text"]),
                           "encoding": d.get("encoding")} for d in bundle["docs"]],
            "case_id": bundle.get("case_id"),
            "input_files": bundle.get("input_files") or [],
            "warnings": bundle.get("warnings") or [],
            "pdf_attempts": bundle.get("pdf_attempts") or [],
        },
        "notes": notes,
        "counts": {
            "documents": len(bundle["docs"]),
            "references": len(ref_summary),
            "citation_occurrences": len(pipe["citations"].get("occurrences") or []),
            "claims": len(claims_clean),
            "citation_links": len(links_clean),
            "findings": len(findings),
            "numeric_checks": len(checks),
        },
    }
    result = {
        "case_id": bundle.get("case_id"),
        "status": status,
        "task_title": bundle.get("task_title"),
        "summary": summary,
        "findings": findings,
        "claims": claims_clean,
        "citation_links": links_clean,
        "support_table": support_table,
        "references": ref_summary,
        "sources": sources_summary,
        "version_groups": version_groups,
        "source_links": _strip_internal(sup.get("source_links") or []),
        "numeric_checks": numeric_rows,
        "norm_checks": norm_checks,
        "reference_checks": reference_checks,
        "uncertainties": uncertainties,
        "not_checked": not_checked,
        "method": method,
        "run_log": run_log,
        "change_records": [],
    }
    # extra set_fields (before contract fill so custom contract fields can be satisfied)
    sf = extra.get("set_fields") or {}
    if isinstance(sf, dict):
        for k, v in sf.items():
            if k in ("case_id", "status", "summary", "findings", "claims", "citation_links",
                     "references", "sources", "change_records", "method", "run_log"):
                notes.append(f"set_fields ignored protected field {k}")
                continue
            result[k] = v
            if k not in DEFAULT_FIELDS:
                notes.append(f"set_fields applied: {k}")

    # digest + change records
    digest = _digest(result)
    result["result_digest"] = digest
    prev_records = []
    prev_digest = None
    prev_mode = None
    prev_ids = set()
    if isinstance(previous, dict):
        prev_records = list(previous.get("change_records") or [])
        prev_digest = previous.get("result_digest")
        prev_mode = ((previous.get("run_log") or {}).get("mode")) if isinstance(previous.get("run_log"), dict) else None
        for f in previous.get("findings") or []:
            if isinstance(f, dict):
                prev_ids.add((f.get("rule_id"), f.get("quote_sha256"), f.get("locator")))
    cur_ids = {(f.get("rule_id"), f.get("quote_sha256"), f.get("locator")) for f in findings}
    if previous is not None:
        additions = len(cur_ids - prev_ids)
        exclusions_n = len(prev_ids - cur_ids)
    else:
        additions = len(cur_ids)
        exclusions_n = 0
    same_as_prev = previous is not None and prev_digest == digest and prev_mode == mode
    if same_as_prev and additions == 0 and exclusions_n == 0 and not draft:
        change_records = prev_records
    else:
        record = {
            "revision": len(prev_records) + 1,
            "version": VERSION,
            "mode": mode,
            "previous_digest": prev_digest,
            "digest": digest,
            "additions": additions,
            "exclusions": exclusions_n,
            "suppressed_rules": suppressed,
            "extra_added": extra_added,
            "extra_excluded": excluded_hits,
            "notes": "; ".join(notes) if notes else ("initial run" if previous is None else "re-run"),
        }
        change_records = prev_records + ([record] if not (same_as_prev and additions == 0 and exclusions_n == 0) else [])
    result["change_records"] = change_records
    fill_contract(result, bundle.get("contract_fields") or [])
    # re-apply notes that fill_contract may have appended to run_log
    result["run_log"]["notes"] = notes
    return result


# ---------------------------------------------------------------------------
# run / write
# ---------------------------------------------------------------------------

def _fallback_audit(case_path, task_path, with_dirs, case_obj, exc, extra=None, suppress=None,
                    draft=False):
    """Honest partial result written when the pipeline raises: status=partial, no invented
    findings, every facet listed in not_checked, and the error recorded in run_log."""
    try:
        bundle = Harvester(case_path=case_path, task_path=task_path, with_dirs=with_dirs,
                           case_obj=case_obj).harvest()
    except Exception:
        bundle = {}
    if not isinstance(bundle, dict):
        bundle = {}
    case_id = bundle.get("case_id")
    if not case_id:
        try:
            if isinstance(case_obj, dict):
                for k in CASE_ID_KEYS:
                    v = case_obj.get(k)
                    if isinstance(v, (str, int)) and str(v).strip():
                        case_id = str(v).strip()
                        break
        except Exception:
            pass
    if not case_id:
        case_id = "unknown-case"
    err_type = type(exc).__name__
    err_msg = str(exc)
    err_msg = re.sub(r"[A-Za-z]:[\\/][^\s,;'\"()]+", "<path>", err_msg)
    err_msg = re.sub(r"/(?:home|users|mnt|tmp|var|opt)/[^\s,;'\"()]+", "<path>", err_msg)
    err_msg = re.sub(r"\s+", " ", err_msg).strip()[:240]
    note_err = f"{err_type}: {err_msg}" if err_msg else err_type
    summary = {
        "total_findings": 0,
        "by_severity": {s: 0 for s in SEVERITIES},
        "by_facet": {s: 0 for s in FACETS},
        "by_status": {s: 0 for s in FINDING_STATUSES},
        "by_problem_type": {s: 0 for s in PROBLEM_TYPES},
        "by_rule": {},
        "requires_review_total": 0,
        "advisory_total": 0,
        "claims_total": 0,
        "cited_claims": 0,
        "citation_links_total": 0,
        "verdict_counts": {v: 0 for v in VERDICTS},
        "references_total": 0,
        "references_cited": 0,
        "references_uncited": 0,
        "sources_total": 0,
        "sources_with_text": 0,
        "version_groups_total": 0,
        "numeric_checks_total": 0,
        "numeric_checks_failed": 0,
        "tables_checked": 0,
        "norm_checks_total": 0,
        "norm_checks_missing": 0,
        "reference_checks_total": 0,
        "reference_checks_mismatched": 0,
        "not_checked_total": len(FACETS),
        "uncertainties_total": 1,
    }
    uncertainties = [
        f"Unexpected internal error ({err_type}) stopped the audit pipeline; no findings were produced "
        f"automatically and no conclusion should be drawn from this partial result. Detail: {err_msg or 'n/a'}."
    ]
    not_checked = [
        {"facet": fc, "item": "automatic_checks", "reason": "pipeline_exception",
         "detail": f"Facet '{fc}' was not checked because the audit pipeline raised {err_type}."}
        for fc in FACETS
    ]
    method = {
        "name": "review-citations",
        "version": VERSION,
        "mode": "fallback_partial",
        "levels_used": [],
        "alpha": None,
        "alpha_source": None,
        "rules": RULE_IDS,
        "thresholds": THRESHOLDS,
        "limitations": list(LIMITATIONS) + [
            "The automatic pipeline raised an unexpected error; this result only records the failure and "
            "the not_checked facets. Re-run the tool or audit the material manually."],
    }
    run_log = {
        "mode": "draft" if draft else ("extra" if (extra or suppress) else "full"),
        "stages": ["harvest", "fallback"],
        "inputs": {
            "documents": [{"name": d.get("name"), "role": d.get("role"),
                           "chars": len(d.get("text") or ""), "encoding": d.get("encoding")}
                          for d in (bundle.get("docs") or []) if isinstance(d, dict)],
            "case_id": case_id,
            "input_files": bundle.get("input_files") or [],
            "warnings": list(bundle.get("warnings") or []) + [f"pipeline_exception: {err_type}"],
            "pdf_attempts": bundle.get("pdf_attempts") or [],
        },
        "notes": [f"Unexpected internal error in the audit pipeline ({note_err}); wrote an honest partial "
                  "result (status=partial, no fabricated findings) so that the failure remains reviewable."],
        "counts": {"documents": len(bundle.get("docs") or []), "references": 0, "citation_occurrences": 0,
                   "claims": 0, "citation_links": 0, "findings": 0, "numeric_checks": 0},
    }
    result = {
        "case_id": case_id,
        "status": "partial",
        "task_title": bundle.get("task_title"),
        "summary": summary,
        "findings": [],
        "claims": [],
        "citation_links": [],
        "support_table": [],
        "references": [],
        "sources": [],
        "version_groups": [],
        "source_links": [],
        "numeric_checks": [],
        "norm_checks": [],
        "reference_checks": [],
        "uncertainties": uncertainties,
        "not_checked": not_checked,
        "method": method,
        "run_log": run_log,
        "change_records": [],
    }
    sf = (extra or {}).get("set_fields") or {}
    if isinstance(sf, dict):
        protected = ("case_id", "status", "summary", "findings", "claims", "citation_links",
                     "references", "sources", "change_records", "method", "run_log")
        for k, v in sf.items():
            if k in protected:
                run_log["notes"].append(f"set_fields ignored protected field {k}")
                continue
            result[k] = v
    fill_contract(result, bundle.get("contract_fields") or [])
    return result, bundle, {}


def run_audit(case_path=None, task_path=None, with_dirs=None, outdir=None, extra_path=None,
              suppress=None, draft=False, fresh=False, case_obj=None):
    if outdir is None:
        raise InputError("output directory is required")
    extra = None
    if extra_path:
        if not os.path.isfile(extra_path):
            raise InputError(f"extra JSON not found: {extra_path}")
        try:
            with open(extra_path, "r", encoding="utf-8-sig") as fh:
                extra = json.load(fh)
        except Exception as exc:
            raise InputError(f"extra JSON is not valid JSON: {exc}")
        if not isinstance(extra, dict):
            raise InputError("extra JSON must be an object")
    mode = "draft" if draft else ("extra" if (extra or suppress) else "full")
    try:
        pipe = run_pipeline(case_path=case_path, task_path=task_path, with_dirs=with_dirs,
                            case_obj=case_obj, level="full")
        previous = None
        if not fresh and os.path.isfile(os.path.join(outdir, "result.json")):
            try:
                with open(os.path.join(outdir, "result.json"), "r", encoding="utf-8-sig") as fh:
                    previous = json.load(fh)
            except Exception:
                previous = None
        result = assemble_result(pipe, extra=extra, suppress=suppress, mode=mode, previous=previous, draft=draft)
        ver_bundle, ver_segs = pipe["bundle"], pipe["segs"]
    except InputError:
        # input validation and extra edit errors stay hard errors (CLI exit 2, nothing written)
        raise
    except Exception as exc:
        # never leave the output directory without an honest, reviewable result
        result, ver_bundle, ver_segs = _fallback_audit(
            case_path, task_path, with_dirs, case_obj, exc, extra=extra, suppress=suppress, draft=draft)
        pipe = {"bundle": ver_bundle, "segs": ver_segs, "refs": [], "citations": {}, "info": {},
                "claims": [], "sup": {}, "num": {}, "rules": {}, "levels_used": []}
    os.makedirs(outdir, exist_ok=True)
    res_path = os.path.join(outdir, "result.json")
    write_json(res_path, result)
    write_text(os.path.join(outdir, "report.md"), render_markdown(result))
    write_text(os.path.join(outdir, "report.html"), render_html(result))
    verification = verify_result(result, ver_bundle, ver_segs)
    write_json(os.path.join(outdir, "verification.json"), verification)
    audit_meta = {
        "tool": "review-citations",
        "version": VERSION,
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "result_digest": result.get("result_digest"),
        "verification_ok": verification["ok"],
        "verification_errors": len(verification["errors"]),
        "summary": result.get("summary"),
    }
    write_json(os.path.join(outdir, "audit.json"), audit_meta)
    return {"result": result, "verification": verification, "pipe": pipe,
            "paths": {"result": res_path, "report_md": os.path.join(outdir, "report.md"),
                      "report_html": os.path.join(outdir, "report.html"),
                      "verification": os.path.join(outdir, "verification.json"),
                      "audit": os.path.join(outdir, "audit.json")}}


# ---------------------------------------------------------------------------
# comparison of audit levels
# ---------------------------------------------------------------------------

def _label_matches(f, label):
    if f.get("rule_id") not in (label.get("rule_ids") or []):
        return False
    probes = label.get("quote_contains")
    if probes:
        probes = [probes] if isinstance(probes, str) else list(probes)
        hay = " ".join(str(f.get(k) or "") for k in ("quote", "title", "reason"))
        if not any(str(p) in hay for p in probes):
            return False
    tprobes = label.get("title_contains")
    if tprobes:
        tprobes = [tprobes] if isinstance(tprobes, str) else list(tprobes)
        if not any(str(p) in str(f.get("title") or "") for p in tprobes):
            return False
    return True


def _level_result(level, case_path, task_path, with_dirs):
    pipe = run_pipeline(case_path=case_path, task_path=task_path, with_dirs=with_dirs, level=level)
    res = assemble_result(pipe, extra=None, suppress=None, mode=level, previous=None, draft=False)
    return res


def compare_audits(case_path, labels_path, outdir=None, task_path=None, with_dirs=None):
    if not os.path.isfile(labels_path):
        raise InputError(f"labels JSON not found: {labels_path}")
    try:
        with open(labels_path, "r", encoding="utf-8-sig") as fh:
            labels_doc = json.load(fh)
    except Exception as exc:
        raise InputError(f"labels JSON is not valid JSON: {exc}")
    if not isinstance(labels_doc, dict):
        raise InputError("labels JSON must be an object")
    labels = labels_doc.get("labels") or []
    verdict_specs = labels_doc.get("verdicts") or []
    levels = labels_doc.get("levels") or ["naive_numbering", "numeric_only", "full"]
    results = {}
    summary = {}
    for level in levels:
        res = _level_result(level, case_path, task_path, with_dirs)
        findings = res.get("findings") or []
        detected, missed = [], []
        for lab in labels:
            hits = [f["id"] for f in findings if _label_matches(f, lab)]
            if hits:
                detected.append(lab.get("id"))
            else:
                missed.append(lab.get("id"))
        label_rules = set()
        for lab in labels:
            label_rules.update(lab.get("rule_ids") or [])
        unmatched = [{"rule_id": f["rule_id"], "title": f.get("title"), "locator": f.get("locator"),
                      "quote": (f.get("quote") or "")[:120]}
                     for f in findings if f["rule_id"] not in label_rules]
        v_total = 0
        v_correct = 0
        v_details = []
        for vs in verdict_specs:
            needle = vs.get("claim_contains") or ""
            expected = vs.get("expected")
            match = None
            for c in res.get("claims") or []:
                if needle and needle in (c.get("quote") or ""):
                    match = c
                    break
            if match is None:
                v_details.append({"claim_contains": needle, "expected": expected, "got": None,
                                  "correct": False, "found": False})
                v_total += 1
                continue
            got = (match.get("support") or {}).get("verdict")
            ok = got == expected
            v_total += 1
            v_correct += 1 if ok else 0
            v_details.append({"claim_id": match.get("claim_id"), "claim_contains": needle,
                              "expected": expected, "got": got, "correct": ok, "found": True})
        lb = len(labels)
        summary[level] = {
            "findings_total": len(findings),
            "labels_total": lb,
            "detected": detected,
            "missed": missed,
            "unmatched_emissions": unmatched,
            "recall": round(len(detected) / lb, 4) if lb else 1.0,
            "emission_matched_ratio": round((len(findings) - len(unmatched)) / len(findings), 4) if findings else 1.0,
            "verdict_total": v_total,
            "verdict_correct": v_correct,
            "verdict_accuracy": round(v_correct / v_total, 4) if v_total else None,
            "verdict_details": v_details,
            "status": res.get("status"),
            "summary": res.get("summary"),
        }
        results[level] = {"status": res.get("status"), "summary": res.get("summary")}
    report = {
        "case_id": labels_doc.get("case_id"),
        "levels": {lv: summary[lv] for lv in levels},
        "level_order": levels,
        "labels_total": len(labels),
        "verdict_specs_total": len(verdict_specs),
    }
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        write_json(os.path.join(outdir, "compare.json"), report)
        write_text(os.path.join(outdir, "compare.md"), render_compare(report))
    return report


def render_compare(report):
    lines = ["# Audit level comparison 核查深度对比", "",
             f"case_id: `{report.get('case_id')}`; labels: {report.get('labels_total')}; verdict specs: {report.get('verdict_specs_total')}", "",
             "| Level | Findings | Labels detected | Labels missed | Recall | Emission matched ratio | Verdict accuracy | Status |",
             "|---|---|---|---|---|---|---|---|"]
    for lv in report.get("level_order") or []:
        s = report["levels"][lv]
        lines.append("| {lv} | {ft} | {d}/{lt} | {m} | {r} | {e} | {vc}/{vt} ({va}) | {st} |".format(
            lv=lv, ft=s["findings_total"], d=len(s["detected"]), lt=s["labels_total"],
            m=len(s["missed"]), r=s["recall"], e=s["emission_matched_ratio"],
            vc=s["verdict_correct"], vt=s["verdict_total"],
            va=("%s" % s["verdict_accuracy"]) if s["verdict_accuracy"] is not None else "n/a",
            st=s["status"]))
    lines.append("")
    for lv in report.get("level_order") or []:
        s = report["levels"][lv]
        lines.append(f"## Level: {lv}")
        lines.append("")
        lines.append(f"- detected labels: {', '.join(s['detected']) or '(none)'}")
        lines.append(f"- missed labels: {', '.join(s['missed']) or '(none)'}")
        if s["unmatched_emissions"]:
            lines.append("- emitted findings not mapped to any label:")
            for u in s["unmatched_emissions"][:25]:
                lines.append(f"  - {u['rule_id']}: {u['title']} ({u['locator']})")
        else:
            lines.append("- emitted findings not mapped to any label: none")
        if s["verdict_details"]:
            lines.append("- verdict checks:")
            for v in s["verdict_details"]:
                mark = "OK" if v["correct"] else "MISS"
                lines.append(f"  - [{mark}] '{v['claim_contains'][:60]}' expected={v['expected']} got={v['got']}")
        lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# demo
# ---------------------------------------------------------------------------

def skill_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def demo(outdir, force=False):
    root = skill_root()
    case_path = os.path.join(root, "assets", "demo_case.json")
    labels_path = os.path.join(root, "assets", "demo_labels.json")
    if not os.path.isfile(case_path):
        raise InputError(f"demo case not found: {case_path}")
    if not os.path.isfile(labels_path):
        raise InputError(f"demo labels not found: {labels_path}")
    if os.path.exists(outdir) and os.listdir(outdir) and not force:
        raise InputError(f"demo output directory is not empty: {outdir} (choose a new/empty directory)")
    os.makedirs(outdir, exist_ok=True)
    run = run_audit(case_path=case_path, outdir=outdir)
    cmp_report = compare_audits(case_path, labels_path, outdir=outdir)
    return {"result": run["result"], "verification": run["verification"], "compare": cmp_report,
            "outdir": outdir}


def draft_from_package(case_obj=None, outdir=None):
    """Convenience for tests: run audit from an in-memory case object."""
    return run_audit(case_obj=case_obj, outdir=outdir)
