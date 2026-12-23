"""Verification, naive baseline and comparison metrics for reading-nanopubs."""
from __future__ import annotations

import statistics

from nano_io import (
    SKILL, VERSION, RELATION_VOCAB, STATUSES, NanoError, norm_ws, canon, sha12,
    looks_like_workorder, build_workorder,
)
from nano_core import build_result, numbers_in, relation_group

REQUIRED_TOP = [
    "case_id", "status", "task", "paper", "paragraphs", "claims", "nanopublications",
    "evidence_index", "sources", "duplicate_groups", "uncertainties", "checks",
    "summary", "output_contract_fields", "ingestion", "run",
]
REQUIRED_CLAIM = [
    "claim_id", "nanopub_id", "text", "subject", "relation", "relation_group", "object",
    "negation", "qualifiers", "evidence", "evidence_type", "hedges", "split_kind",
    "subject_inherited", "confidence", "checks", "extraction_method",
]
REQUIRED_EVIDENCE = ["snippet", "paragraph_id", "page", "section", "char_start", "char_end", "sentence_index"]


def as_workorder(data, base_dir=None, source_label=None):
    if looks_like_workorder(data):
        return data
    return build_workorder(data, base_dir=base_dir, source_label=source_label)


def projection(claims):
    out = []
    for c in claims:
        if not isinstance(c, dict):
            out.append(None)
            continue
        ev = c.get("evidence") or {}
        out.append([
            c.get("claim_id"), c.get("text"), c.get("relation"), ev.get("paragraph_id"),
            ev.get("char_start"), ev.get("char_end"), c.get("evidence_type"),
            (c.get("confidence") or {}).get("level"),
            [x.get("code") for x in (c.get("checks") or []) if isinstance(x, dict)],
        ])
    return out


def verify(data, result, base_dir=None, source_label=None):
    """Recompute from input and check schema, evidence round-trip, linkage and consistency."""
    problems = []

    def add(code, detail):
        problems.append({"code": code, "detail": detail})

    is_wo = looks_like_workorder(data)
    wo = as_workorder(data, base_dir, source_label)
    expected = build_result(wo, raw=None if is_wo else data, input_label=source_label)
    if not isinstance(result, dict):
        return {"ok": False, "problems": [{"code": "NOT_AN_OBJECT", "detail": "result.json must be a JSON object"}], "stats": {}}
    for key in REQUIRED_TOP:
        if key not in result:
            add("SCHEMA_MISSING_FIELD", "top-level field missing: " + key)
    if result.get("case_id") != expected["case_id"]:
        add("CASE_ID_MISMATCH", "result case_id %r != input case_id %r" % (result.get("case_id"), expected["case_id"]))
    if result.get("status") not in STATUSES:
        add("BAD_STATUS", "status must be one of %s" % (STATUSES,))
    claims = result.get("claims") if isinstance(result.get("claims"), list) else []
    if not isinstance(result.get("claims"), list):
        add("SCHEMA_TYPE", "claims must be a list")
    nanopubs = result.get("nanopublications") if isinstance(result.get("nanopublications"), list) else []
    ev_index = result.get("evidence_index") if isinstance(result.get("evidence_index"), list) else []
    paras = {p.get("id"): p for p in (result.get("paragraphs") or []) if isinstance(p, dict) and p.get("id") is not None}
    exp_paras = {p["id"]: p for p in expected["paragraphs"]}
    if len(claims) != len(nanopubs):
        add("COUNT_MISMATCH", "claims=%d nanopublications=%d" % (len(claims), len(nanopubs)))
    if len(claims) != len(ev_index):
        add("COUNT_MISMATCH", "claims=%d evidence_index=%d" % (len(claims), len(ev_index)))
    claim_ids, np_ids = set(), set()
    for c in claims:
        if not isinstance(c, dict):
            add("SCHEMA_TYPE", "claim entry is not an object")
            continue
        cid = c.get("claim_id")
        for key in REQUIRED_CLAIM:
            if key not in c:
                add("SCHEMA_MISSING_FIELD", "claim %s missing field %s" % (cid, key))
        if cid in claim_ids:
            add("DUPLICATE_ID", "duplicate claim_id %s" % cid)
        claim_ids.add(cid)
        nid = c.get("nanopub_id")
        if nid in np_ids:
            add("DUPLICATE_ID", "duplicate nanopub_id %s" % nid)
        np_ids.add(nid)
        if c.get("relation") not in RELATION_VOCAB:
            add("RELATION_NOT_IN_VOCAB", "claim %s relation %r not in controlled vocabulary" % (cid, c.get("relation")))
        ev = c.get("evidence") or {}
        for key in REQUIRED_EVIDENCE:
            if key not in ev:
                add("SCHEMA_MISSING_FIELD", "claim %s evidence missing %s" % (cid, key))
        pid = ev.get("paragraph_id")
        ptext = (paras.get(pid) or {}).get("text")
        if ptext is None:
            add("EVIDENCE_PARAGRAPH_UNKNOWN", "claim %s references unknown paragraph %r" % (cid, pid))
        else:
            s, e = ev.get("char_start"), ev.get("char_end")
            if not (isinstance(s, int) and isinstance(e, int) and 0 <= s < e <= len(ptext)):
                add("EVIDENCE_OFFSETS_OUT_OF_RANGE", "claim %s offsets %r..%r invalid for paragraph %s" % (cid, s, e, pid))
            elif ptext[s:e] != ev.get("snippet"):
                add("EVIDENCE_ROUNDTRIP_FAILED", "claim %s snippet != paragraph[%d:%d]" % (cid, s, e))
            if not ev.get("snippet"):
                add("EMPTY_EVIDENCE", "claim %s has empty snippet" % cid)
        exp_p = exp_paras.get(pid)
        if exp_p is not None and ptext is not None and ptext != exp_p["text"]:
            add("PARAGRAPH_DRIFT", "paragraph %s text differs from recomputed normalized text" % pid)
    exp_proj, got_proj = projection(expected["claims"]), projection(claims)
    if exp_proj != got_proj:
        for i in range(max(len(exp_proj), len(got_proj))):
            a = exp_proj[i] if i < len(exp_proj) else None
            b = got_proj[i] if i < len(got_proj) else None
            if a != b:
                add("RECOMPUTE_DRIFT", "claim #%d differs from recomputation: expected=%r got=%r" % (
                    i + 1, a[:3] if a else None, b[:3] if b else None))
                break
    summ = result.get("summary") if isinstance(result.get("summary"), dict) else {}
    counts = {
        "claims": len(claims),
        "paragraphs": len(paras),
        "direct": sum(1 for c in claims if isinstance(c, dict) and c.get("evidence_type") == "direct"),
        "indirect": sum(1 for c in claims if isinstance(c, dict) and c.get("evidence_type") == "indirect"),
    }
    for k, v in counts.items():
        if summ.get(k) != v:
            add("SUMMARY_MISMATCH", "summary.%s=%r but actual %d" % (k, summ.get(k), v))
    if isinstance(result.get("uncertainties"), list) and isinstance(summ.get("uncertainties"), dict):
        sev = {"info": 0, "warn": 0, "error": 0}
        for u in result["uncertainties"]:
            if isinstance(u, dict):
                sev[u.get("severity")] = sev.get(u.get("severity"), 0) + 1
        if sev != summ["uncertainties"]:
            add("SUMMARY_MISMATCH", "summary.uncertainties=%r but actual %r" % (summ["uncertainties"], sev))
    if result.get("output_contract") not in (None, {}, []) and not isinstance(result.get("output_contract_fields"), dict):
        add("CONTRACT_FIELDS_MISSING", "output_contract present but output_contract_fields missing")
    for i, np in enumerate(nanopubs):
        want = claims[i].get("nanopub_id") if i < len(claims) and isinstance(claims[i], dict) else None
        if not isinstance(np, dict) or np.get("id") != want:
            add("NANOPUB_LINK_MISMATCH", "nanopublication #%d id does not match claim nanopub_id" % (i + 1))
            break
    stats = {"claims": len(claims), "nanopublications": len(nanopubs), "paragraphs": len(paras),
             "problems": len(problems), "status": result.get("status")}
    return {"ok": not problems, "problems": problems[:80], "stats": stats}


def naive_build(wo):
    """Naive baseline: one claim per paragraph, whole paragraph as evidence, relation states."""
    claims, ev_index, nanopubs = [], [], []
    for i, para in enumerate(wo["paragraphs"], 1):
        text = para["text"]
        snippet = text.strip()
        a = text.find(snippet)
        b = a + len(snippet)
        cid = "NC%03d" % i
        checks = [{"code": "RELATION_GENERIC", "severity": "info", "message": "naive baseline: whole paragraph kept as one claim"}]
        if len(snippet) > 260:
            checks.append({"code": "OVERBROAD_CLAIM", "severity": "warn", "message": "whole paragraph exceeds 260 characters"})
        ev = {"snippet": snippet, "paragraph_id": para["id"], "page": para.get("page"), "section": para.get("section"),
              "char_start": a, "char_end": b, "sentence_index": 0}
        claim = {
            "claim_id": cid,
            "nanopub_id": "urn:nanopub:naive:" + sha12("%s|%s|%d|%d" % (wo["case_id"], para["id"], a, b)),
            "text": snippet, "subject": None, "relation": "states", "relation_group": relation_group("states"),
            "object": None, "negation": False, "qualifiers": [], "evidence": ev, "evidence_type": "direct",
            "hedges": [], "split_kind": "root", "subject_inherited": False, "context_span": None,
            "confidence": {"level": "medium", "basis": ["naive_baseline", "verbatim_evidence", "relation_generic"]},
            "checks": checks, "extraction_method": "naive-one-claim-per-paragraph",
        }
        claims.append(claim)
        ev_index.append({"evidence_id": "NE%03d" % i, "claim_id": cid, "paragraph_id": para["id"], "page": para.get("page"),
                        "section": para.get("section"), "char_start": a, "char_end": b, "snippet": snippet,
                        "length": len(snippet), "verbatim": True, "evidence_type": "direct"})
        nanopubs.append({
            "id": claim["nanopub_id"],
            "assertion": {"claim_id": cid, "text": snippet, "subject": None, "relation": "states",
                          "relation_group": "descriptive", "object": None, "negation": False, "qualifiers": []},
            "provenance": {"evidence": {"snippet": snippet, "evidence_type": "direct",
                                       "locator": {k: ev[k] for k in REQUIRED_EVIDENCE}, "context_span": None},
                           "source": {k: wo["paper"].get(k) for k in ("source_id", "title", "authors", "year", "venue", "doi", "version")},
                           "extraction": {"method": "naive-one-claim-per-paragraph", "skill": "naive-baseline", "version": VERSION}},
            "publication_info": {"generated_by": "naive-baseline", "derived_from_case": wo["case_id"], "created": None},
            "confidence": claim["confidence"], "checks": checks,
        })
    return {
        "case_id": wo["case_id"], "status": "naive_baseline", "claims": claims, "nanopublications": nanopubs,
        "evidence_index": ev_index, "paragraphs": wo["paragraphs"], "paper": wo["paper"],
        "summary": {"paragraphs": len(wo["paragraphs"]), "claims": len(claims), "method": "naive-one-claim-per-paragraph"},
    }


def _median(values):
    return float(statistics.median(values)) if values else 0.0


def metrics(result):
    """Structural quality metrics shared by the skill output and the naive baseline."""
    claims = [c for c in (result.get("claims") or []) if isinstance(c, dict)]
    paras = {p["id"]: p for p in (result.get("paragraphs") or []) if isinstance(p, dict) and p.get("id") is not None}
    total = len(claims)

    def roundtrip_ok(c):
        ev = c.get("evidence") or {}
        pt = (paras.get(ev.get("paragraph_id")) or {}).get("text")
        s, e = ev.get("char_start"), ev.get("char_end")
        if pt is None or not isinstance(s, int) or not isinstance(e, int):
            return False
        return 0 <= s < e <= len(pt) and pt[s:e] == ev.get("snippet") and bool(ev.get("snippet"))

    atomic = [c for c in claims if c.get("relation") != "states" and len(c.get("text") or "") <= 220]
    mapped = [c for c in claims if c.get("relation") in RELATION_VOCAB and c.get("relation") != "states"]
    direct = [c for c in claims if c.get("evidence_type") == "direct"]
    verbatim = [c for c in claims if roundtrip_ok(c)]
    ev_lens, ev_ratios = [], []
    for c in claims:
        ev = c.get("evidence") or {}
        sn = len(ev.get("snippet") or "")
        pt = (paras.get(ev.get("paragraph_id")) or {}).get("text") or ""
        ev_lens.append(sn)
        if pt:
            ev_ratios.append(sn / float(len(pt)))
    with_qual = [c for c in claims if c.get("qualifiers")]
    num_claims, num_ok = 0, 0
    for c in claims:
        nums = numbers_in(c.get("text") or "")
        if not nums:
            continue
        num_claims += 1
        ev = c.get("evidence") or {}
        support = ev.get("snippet") or ""
        ctx = c.get("context_span")
        if c.get("subject_inherited") and isinstance(ctx, dict):
            support = (ctx.get("snippet") or "") + " " + support
        sup = set(numbers_in(support))
        if all(n in sup for n in nums):
            num_ok += 1
    src = result.get("paper") or {}
    if not isinstance(src, dict) or not any(src.get(k) not in (None, "", []) for k in ("title", "authors", "year", "doi")):
        if isinstance(result.get("sources"), list) and result["sources"] and isinstance(result["sources"][0], dict):
            src = result["sources"][0]
    present = sum(1 for k in ("title", "authors", "year", "doi") if src.get(k) not in (None, "", []))
    unc = result.get("uncertainties")
    return {
        "claims_total": total,
        "atomic_claims": len(atomic),
        "atomic_ratio": round(len(atomic) / float(total), 4) if total else 0.0,
        "mapped_relation_ratio": round(len(mapped) / float(total), 4) if total else 0.0,
        "direct_evidence_ratio": round(len(direct) / float(total), 4) if total else 0.0,
        "median_evidence_len": round(_median(ev_lens), 2),
        "median_evidence_ratio": round(_median(ev_ratios), 4),
        "evidence_verbatim_ratio": round(len(verbatim) / float(total), 4) if total else 0.0,
        "locator_valid_ratio": round(len(verbatim) / float(total), 4) if total else 0.0,
        "qualifier_bearing_ratio": round(len(with_qual) / float(total), 4) if total else 0.0,
        "numeric_claims": num_claims,
        "numeric_support_ratio": round(num_ok / float(num_claims), 4) if num_claims else 0.0,
        "source_completeness_ratio": round(present / 4.0, 4),
        "uncertainty_count": len(unc) if isinstance(unc, list) else 0,
    }


def compare(data, skill_result, base_dir=None, source_label=None):
    """Compare the extracted result against the naive one-claim-per-paragraph baseline."""
    wo = as_workorder(data, base_dir, source_label)
    naive = naive_build(wo)
    m_naive = metrics(naive)
    m_skill = metrics(skill_result)
    deltas = {}
    for k, a in m_naive.items():
        b = m_skill.get(k, 0)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            deltas[k] = round(b - a, 4)
    return {
        "skill": SKILL,
        "version": VERSION,
        "case_id": wo["case_id"],
        "methods": {
            "naive": {"description": "one claim per paragraph, whole paragraph as evidence, relation=states", "metrics": m_naive},
            "skill": {"description": "atomic clause split + verbatim minimal evidence + controlled relation + provenance", "metrics": m_skill},
        },
        "deltas": deltas,
        "notes": [
            "metrics are structural (granularity, evidence minimality, traceability), not a truth judgment",
            "naive baseline shares the same input normalization and paragraph text",
            "numbers describe the provided input only; synthetic demo is fictional",
        ],
    }
