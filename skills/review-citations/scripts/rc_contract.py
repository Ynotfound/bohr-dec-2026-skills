"""Output-contract completion, result verification, and report rendering.

The result JSON always contains the canonical fields below; contract fields
listed in the task's output_contract are mapped onto them (aliases + enum
labels) or derived from the completed result with an explicit note; verify
still flags any contract field that remains null.
"""
from __future__ import annotations

import html as _html
import json
import os
import re

from rc_io import dedupe
from rc_model import (
    FACETS, FACET_ZH, PROBLEM_TYPES, PROBLEM_TYPE_ZH, SEVERITIES, SEVERITY_ZH,
    FINDING_STATUSES, RESULT_STATUSES, VERDICTS, VERDICT_ZH, sha256_text,
)

DEFAULT_FIELDS = [
    "case_id", "status", "summary", "findings", "claims", "citation_links",
    "support_table", "references", "sources", "version_groups", "numeric_checks",
    "norm_checks", "reference_checks", "uncertainties", "not_checked", "method", "run_log",
    "change_records",
]

FIELD_ALIASES = {
    "caseid": "case_id", "id": "case_id", "challengeid": "case_id", "taskid": "case_id",
    "status": "status", "overallstatus": "status", "resultstatus": "status",
    "summary": "summary", "overview": "summary", "statistics": "summary", "stats": "summary",
    "findings": "findings", "issues": "findings", "problems": "findings", "problem_list": "findings",
    "issue_list": "findings", "findings_list": "findings", "detected_issues": "findings",
    "claims": "claims", "claim_checks": "claims", "claim_analysis": "claims",
    "claim_verifications": "claims", "claims_checked": "claims", "claims_reviewed": "claims",
    "citation_links": "citation_links", "citation_checks": "citation_links",
    "citation_support": "citation_links", "support_links": "citation_links",
    "citation_verdicts": "citation_links", "citation_analysis": "citation_links",
    "link_checks": "citation_links", "citation_verification": "citation_links",
    "claim_support": "citation_links", "citation_verifications": "citation_links",
    "support_table": "support_table", "citation_table": "support_table", "verdicts": "support_table",
    "support_verdicts": "support_table", "claim_verdicts": "support_table", "claim_table": "support_table",
    "references": "references", "reference_list": "references", "references_checked": "references",
    "bibliography": "references",
    "sources": "sources", "source_list": "sources", "source_assessments": "sources",
    "sources_checked": "sources", "evidence_sources": "sources",
    "numeric_checks": "numeric_checks", "number_checks": "numeric_checks",
    "numeric_consistency": "numeric_checks", "numeric_audit": "numeric_checks",
    "norm_checks": "norm_checks", "norms": "norm_checks", "norm_audit": "norm_checks",
    "normative_checks": "norm_checks", "normative_issues": "norm_checks", "academic_norm": "norm_checks",
    "reference_checks": "reference_checks", "reference_verification": "reference_checks",
    "reference_metadata_checks": "reference_checks", "bibliographic_checks": "reference_checks",
    "uncertainties": "uncertainties", "uncertainty": "uncertainties", "caveats": "uncertainties",
    "not_checked": "not_checked", "notchecked": "not_checked", "skipped": "not_checked",
    "unchecked": "not_checked", "out_of_scope": "not_checked", "excluded_checks": "not_checked",
    "method": "method", "methodology": "method", "methods": "method", "approach": "method",
    "run_log": "run_log", "runlog": "run_log", "log": "run_log", "execution_log": "run_log",
    "change_records": "change_records", "changes": "change_records", "revision_history": "change_records",
    "patch_records": "change_records", "modification_records": "change_records", "change_log": "change_records",
    "version_groups": "version_groups", "version_audit": "version_groups", "source_versions": "version_groups",
    "task_title": "task_title", "title": "task_title",
}


def _norm_key(k):
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


_NORM_ALIASES = {_norm_key(k): v for k, v in FIELD_ALIASES.items()}
_NORM_DEFAULTS = {_norm_key(k): k for k in DEFAULT_FIELDS}


def canonical_field(name):
    n = _norm_key(name)
    if n in _NORM_DEFAULTS:
        return _NORM_DEFAULTS[n]
    return _NORM_ALIASES.get(n)


_DERIVE_KEYWORDS = (
    (("evidence", "locator", "quote"), "evidence"),
    (("revision", "recommend", "suggest", "remediation", "rewrite", "improve", "advice"), "revisions"),
    (("facet", "coverage", "checklist", "scope"), "facets"),
    (("typedfinding", "findingtype", "problemtype", "bytype"), "typed_findings"),
    (("severity",), "severity"),
    (("claim",), "claims"),
    (("verdict", "support"), "support"),
    (("numeric", "statistic", "statistical", "number", "quantit"), "numeric_checks"),
    (("norm", "ethic"), "norm_checks"),
    (("reference", "bibliograph"), "references"),
    (("citationlink", "citationverif"), "citation_links"),
    (("source",), "sources"),
    (("uncertain", "caveat", "limitation"), "uncertainties"),
    (("notchecked", "unchecked", "skip", "outofscope"), "not_checked"),
    (("method", "approach"), "method"),
    (("log",), "run_log"),
    (("change", "history", "record"), "change_records"),
    (("summary", "overview"), "summary"),
    (("status",), "status"),
    (("finding", "issue", "problem"), "findings"),
)


def _derive_kind(name):
    n = _norm_key(name)
    for keys, kind in _DERIVE_KEYWORDS:
        if any(k in n for k in keys):
            return kind
    return "generic"


def _derive_contract_value(name, result):
    """Honest, deterministic content for a contract field the pipeline does not
    produce natively, built only from the completed result. The agent can still
    override it through `extra` set_fields (applied before fill_contract)."""
    kind = _derive_kind(name)
    findings = [f for f in (result.get("findings") or []) if isinstance(f, dict)]
    summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
    if kind == "evidence":
        rows = []
        for f in findings:
            floc = f.get("loc") if isinstance(f.get("loc"), dict) else {}
            fq = (f.get("quote") or "").strip()
            rows.append({"finding_id": f.get("id"), "rule_id": f.get("rule_id"), "kind": "finding",
                         "facet": f.get("facet"), "locator": f.get("locator"), "quote": f.get("quote"),
                         "quote_sha256": f.get("quote_sha256"),
                         "verified": bool(fq) and not floc.get("synthetic")})
            for e in f.get("evidence") or []:
                if not isinstance(e, dict):
                    continue
                row = {"finding_id": f.get("id"), "rule_id": f.get("rule_id"), "kind": e.get("kind"),
                       "locator": e.get("locator"), "quote": e.get("quote"),
                       "quote_sha256": e.get("quote_sha256"), "verified": e.get("verified") is True}
                for k in ("source_id", "ref_id", "note"):
                    if e.get(k):
                        row[k] = e[k]
                rows.append(row)
        return kind, rows
    if kind == "revisions":
        rows = []
        for f in findings:
            rows.append({"finding_id": f.get("id"), "rule_id": f.get("rule_id"), "facet": f.get("facet"),
                         "problem_type": f.get("problem_type"), "severity": f.get("severity"),
                         "status": f.get("status"), "locator": f.get("locator"),
                         "requires_review": bool(f.get("requires_review")),
                         "suggestion": f.get("suggestion")})
        return kind, rows
    if kind == "facets":
        by_facet = {fc: [x.get("id") for x in findings if x.get("facet") == fc] for fc in FACETS}
        return kind, {"by_facet": summary.get("by_facet"), "facet_findings": by_facet,
                      "facets_with_findings": [fc for fc in FACETS if by_facet.get(fc)],
                      "facets_checked": list(FACETS),
                      "note": "facet coverage derived from findings[].facet"}
    if kind == "typed_findings":
        by_type = {t: [x.get("id") for x in findings if x.get("problem_type") == t] for t in PROBLEM_TYPES}
        return kind, {"by_problem_type": summary.get("by_problem_type"), "findings_by_type": by_type,
                      "note": "typed findings grouped by findings[].problem_type"}
    if kind == "severity":
        by_sev = {s: [x.get("id") for x in findings if x.get("severity") == s] for s in SEVERITIES}
        return kind, {"by_severity": summary.get("by_severity"), "findings_by_severity": by_sev}
    simple = {"claims": "claims", "citation_links": "citation_links", "numeric_checks": "numeric_checks",
              "norm_checks": "norm_checks", "references": "references", "sources": "sources",
              "uncertainties": "uncertainties", "not_checked": "not_checked", "method": "method",
              "run_log": "run_log", "change_records": "change_records", "summary": "summary",
              "findings": "findings"}
    if kind in simple:
        val = result.get(simple[kind])
        if val is not None:
            return kind, val
    if kind == "support":
        return kind, {"support_table": result.get("support_table") or [],
                      "verdict_counts": summary.get("verdict_counts")}
    if kind == "status":
        return kind, result.get("status")
    return "generic", {
        "note": ("This contract field is not produced natively by the review-citations pipeline; "
                 "the content is derived from the standard audit fields (findings, claims, "
                 "citation_links, references, sources, uncertainties). Override it with extra "
                 "set_fields if a specific shape is required."),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "summary": summary,
    }


def fill_contract(result, contract_fields):
    """Ensure default + contract fields exist; alias-map or derive contract names.

    Known aliases are copied from their canonical field; any other contract field
    is derived from the completed result (evidence rows, revision rows, facet or
    typed-finding groupings, or the matching standard field) and recorded as
    `derived:<kind>`; a field supplied through `extra` set_fields is kept as-is.
    """
    mappings = []
    for f in DEFAULT_FIELDS:
        if f not in result:
            result[f] = None
    for raw in contract_fields or []:
        name = str(raw)
        if name in result and result[name] is not None:
            mappings.append({"contract_field": name, "source_field": name, "action": "already_present"})
            continue
        canon = canonical_field(name)
        if canon is not None and result.get(canon) is not None:
            result[name] = result[canon]
            mappings.append({"contract_field": name, "source_field": canon, "action": "aliased"})
        else:
            kind, value = _derive_contract_value(name, result)
            if result.get(name) is None:
                result[name] = value
            mappings.append({"contract_field": name, "source_field": None, "action": "derived:" + kind})
    result["contract_mapping"] = mappings
    derived = [f"{m['contract_field']} ({m['action'].split(':', 1)[1]})"
               for m in mappings if m["action"].startswith("derived:")]
    if derived:
        note = ("Derived contract field(s) not produced natively: " + ", ".join(derived)
                + "; override with extra set_fields if a different shape is required")
        log = result.get("run_log")
        if isinstance(log, dict):
            log.setdefault("notes", [])
            if note not in log["notes"]:
                log["notes"].append(note)
    return mappings


def _check_evidence(ev, ctx, errors, where, allow_sources=True):
    if not isinstance(ev, dict):
        errors.append(f"{where}: evidence item is not an object")
        return
    kind = ev.get("kind")
    quote = ev.get("quote")
    verified = ev.get("verified")
    if not isinstance(quote, str):
        errors.append(f"{where}: evidence quote is not a string")
        return
    qsha = ev.get("quote_sha256")
    if qsha is not None and qsha != sha256_text(quote):
        errors.append(f"{where}: evidence quote_sha256 does not match quote")
    if not isinstance(ev.get("locator"), str) or not ev.get("locator"):
        errors.append(f"{where}: evidence locator missing")
    if verified is True:
        if not quote.strip():
            errors.append(f"{where}: verified evidence has empty quote")
        if kind == "metadata":
            errors.append(f"{where}: metadata evidence must have verified=false")
        elif kind == "source":
            if not allow_sources:
                return
            sid = ev.get("source_id")
            texts = ctx.get("source_texts") or {}
            if sid not in texts:
                errors.append(f"{where}: verified source evidence references unknown source_id {sid!r}")
            elif quote not in texts[sid]:
                errors.append(f"{where}: source evidence quote not found verbatim in source {sid}")
        else:
            loc = ev.get("loc") or {}
            doc = loc.get("doc")
            seg = ctx.get("segs", {}).get(doc)
            if loc.get("synthetic"):
                errors.append(f"{where}: verified evidence cannot use a synthetic locator")
            elif seg is None:
                errors.append(f"{where}: verified evidence references unknown document {doc!r}")
            else:
                text = seg["doc"]["text"]
                s, e = loc.get("char_start"), loc.get("char_end")
                if not isinstance(s, int) or not isinstance(e, int) or not (0 <= s <= e <= len(text)):
                    errors.append(f"{where}: evidence char span out of range")
                elif text[s:e] != quote:
                    errors.append(f"{where}: evidence quote does not equal manuscript span {s}:{e} in {doc}")
    elif verified is False:
        if kind != "metadata" and kind in ("source", "reference") and not quote.strip():
            errors.append(f"{where}: unverified evidence should carry the cited text or a note")
    else:
        errors.append(f"{where}: evidence verified flag must be boolean")


def verify_result(result, bundle, segs):
    errors = []
    warnings = []
    if not isinstance(result, dict):
        return {"ok": False, "errors": ["result is not a JSON object"], "warnings": [], "checks": {}}
    ctx = {"segs": segs, "source_texts": {s["source_id"]: (s.get("text") or "") for s in bundle.get("sources", []) if s.get("source_id")}}

    # basic fields
    if not result.get("case_id"):
        errors.append("case_id is missing or empty")
    elif bundle.get("case_id") and result.get("case_id") != bundle.get("case_id"):
        errors.append(f"case_id mismatch: result={result.get('case_id')!r} input={bundle.get('case_id')!r}")
    status = result.get("status")
    if status not in RESULT_STATUSES:
        errors.append(f"status {status!r} not in {list(RESULT_STATUSES)}")

    for f in DEFAULT_FIELDS:
        if f not in result:
            errors.append(f"required default field missing: {f}")
    for raw in bundle.get("contract_fields") or []:
        if raw not in result:
            errors.append(f"contract field missing: {raw}")
        elif result[raw] is None:
            errors.append(f"contract field is null: {raw}")

    findings = result.get("findings")
    if not isinstance(findings, list):
        errors.append("findings must be a list")
        findings = []
    claims = result.get("claims")
    if not isinstance(claims, list):
        errors.append("claims must be a list")
        claims = []
    citation_links = result.get("citation_links")
    if not isinstance(citation_links, list):
        errors.append("citation_links must be a list")
        citation_links = []
    references = result.get("references")
    if not isinstance(references, list):
        errors.append("references must be a list")
        references = []
    sources = result.get("sources")
    if not isinstance(sources, list):
        errors.append("sources must be a list")
        sources = []

    src_ids = {s.get("source_id") for s in sources if isinstance(s, dict)}
    ref_ids = {r.get("ref_id") for r in references if isinstance(r, dict)}
    claim_ids = {c.get("claim_id") for c in claims if isinstance(c, dict)}

    # summary counts
    summary = result.get("summary")
    if not isinstance(summary, dict):
        errors.append("summary must be an object")
        summary = {}
    else:
        exp = {
            "total_findings": len(findings),
            "claims_total": len(claims),
            "references_total": len(references),
            "sources_total": len(sources),
            "citation_links_total": len(citation_links),
            "by_severity": {s: 0 for s in SEVERITIES},
            "by_facet": {s: 0 for s in FACETS},
            "by_status": {s: 0 for s in FINDING_STATUSES},
            "by_problem_type": {s: 0 for s in PROBLEM_TYPES},
            "verdict_counts": {s: 0 for s in VERDICTS},
        }
        for f in findings:
            if not isinstance(f, dict):
                continue
            if f.get("severity") in exp["by_severity"]:
                exp["by_severity"][f["severity"]] += 1
            if f.get("facet") in exp["by_facet"]:
                exp["by_facet"][f["facet"]] += 1
            if f.get("status") in exp["by_status"]:
                exp["by_status"][f["status"]] += 1
            if f.get("problem_type") in exp["by_problem_type"]:
                exp["by_problem_type"][f["problem_type"]] += 1
        for c in claims:
            if not isinstance(c, dict):
                continue
            v = (c.get("support") or {}).get("verdict")
            if v in exp["verdict_counts"]:
                exp["verdict_counts"][v] += 1
        ref_checks = result.get("reference_checks")
        exp["reference_checks_total"] = len(ref_checks) if isinstance(ref_checks, list) else 0
        exp["reference_checks_mismatched"] = (
            sum(1 for r in ref_checks if isinstance(r, dict) and r.get("status") == "mismatch")
            if isinstance(ref_checks, list) else 0)
        for k, v in exp.items():
            if k not in summary:
                errors.append(f"summary missing key: {k}")
            elif summary[k] != v:
                errors.append(f"summary.{k} does not match recomputed value: {summary[k]!r} != {v!r}")

    # findings
    seen_ids = set()
    for i, f in enumerate(findings):
        where = f"findings[{i}]"
        if not isinstance(f, dict):
            errors.append(f"{where} is not an object")
            continue
        fid = f.get("id")
        if not isinstance(fid, str) or not re.fullmatch(r"F\d{3,}", fid):
            errors.append(f"{where}: id {fid!r} must match Fnnn")
        elif fid in seen_ids:
            errors.append(f"{where}: duplicate finding id {fid}")
        else:
            seen_ids.add(fid)
            if fid != f"F{len(seen_ids):03d}":
                warnings.append(f"{where}: finding ids are not sequential ({fid})")
        where = f"finding {fid or i}"
        for k in ("rule_id", "facet", "problem_type", "severity", "status", "title", "reason", "locator"):
            if not isinstance(f.get(k), str) or not f.get(k):
                errors.append(f"{where}: {k} missing")
        if f.get("facet") not in FACETS:
            errors.append(f"{where}: invalid facet {f.get('facet')!r}")
        if f.get("problem_type") not in PROBLEM_TYPES:
            errors.append(f"{where}: invalid problem_type {f.get('problem_type')!r}")
        if f.get("severity") not in SEVERITIES:
            errors.append(f"{where}: invalid severity {f.get('severity')!r}")
        if f.get("status") not in FINDING_STATUSES:
            errors.append(f"{where}: invalid status {f.get('status')!r}")
        for lk in ("facet_label", "problem_type_label", "severity_label"):
            if not isinstance(f.get(lk), str) or not f.get(lk):
                errors.append(f"{where}: {lk} missing")
        if f.get("facet") in FACET_ZH and f.get("facet_label") != FACET_ZH[f["facet"]]:
            errors.append(f"{where}: facet_label does not match facet")
        if f.get("severity") in SEVERITY_ZH and f.get("severity_label") != SEVERITY_ZH[f["severity"]]:
            errors.append(f"{where}: severity_label does not match severity")
        if f.get("problem_type") in PROBLEM_TYPE_ZH and f.get("problem_type_label") != PROBLEM_TYPE_ZH[f["problem_type"]]:
            errors.append(f"{where}: problem_type_label does not match problem_type")
        if not isinstance(f.get("requires_review"), bool):
            errors.append(f"{where}: requires_review must be boolean")
        quote = f.get("quote")
        if not isinstance(quote, str):
            errors.append(f"{where}: quote must be a string")
            quote = ""
        if f.get("quote_sha256") != sha256_text(quote):
            errors.append(f"{where}: quote_sha256 does not match quote")
        loc = f.get("loc") or {}
        if not isinstance(loc, dict) or not loc.get("doc"):
            errors.append(f"{where}: loc.doc missing")
        else:
            doc = loc.get("doc")
            if doc not in segs and doc != "input_claim":
                errors.append(f"{where}: loc.doc {doc!r} not in input documents")
            elif doc in segs and not loc.get("synthetic"):
                text = segs[doc]["doc"]["text"]
                s, e = loc.get("char_start"), loc.get("char_end")
                if not isinstance(s, int) or not isinstance(e, int) or not (0 <= s <= e <= len(text)):
                    errors.append(f"{where}: loc char span invalid")
                elif text[s:e] != quote:
                    errors.append(f"{where}: finding quote does not equal text span {s}:{e} in {doc}")
        if not isinstance(f.get("locator"), str) or not f.get("locator"):
            errors.append(f"{where}: locator missing")
        elif loc.get("locator") and f["locator"] != loc["locator"]:
            errors.append(f"{where}: locator differs from loc.locator")
        for j, ev in enumerate(f.get("evidence") or []):
            _check_evidence(ev, ctx, errors, f"{where} evidence[{j}]")
            if isinstance(ev, dict) and ev.get("verified") is True and ev.get("kind") == "source":
                if ev.get("source_id") not in src_ids:
                    errors.append(f"{where} evidence[{j}]: source_id not listed in result.sources")
        cid = f.get("claim_id")
        if cid is not None and cid not in claim_ids:
            errors.append(f"{where}: claim_id {cid!r} not in claims")
        rid = f.get("ref_id")
        if rid is not None and rid not in ref_ids:
            errors.append(f"{where}: ref_id {rid!r} not in references")
        for rid2 in f.get("ref_ids") or []:
            if rid2 not in ref_ids:
                errors.append(f"{where}: ref_ids contains unknown {rid2!r}")

    # claims
    seen_c = set()
    for i, c in enumerate(claims):
        where = f"claims[{i}]"
        if not isinstance(c, dict):
            errors.append(f"{where} is not an object")
            continue
        cid = c.get("claim_id")
        if not isinstance(cid, str) or not cid:
            errors.append(f"{where}: claim_id missing")
        elif cid in seen_c:
            errors.append(f"{where}: duplicate claim_id {cid}")
        else:
            seen_c.add(cid)
            where = f"claim {cid}"
        q = c.get("quote")
        if not isinstance(q, str) or not q:
            errors.append(f"{where}: quote missing")
            q = ""
        if c.get("quote_sha256") != sha256_text(q):
            errors.append(f"{where}: quote_sha256 does not match quote")
        loc = c.get("loc") or {}
        if not isinstance(loc, dict):
            errors.append(f"{where}: loc must be object")
            loc = {}
        dname = loc.get("doc")
        if loc.get("synthetic") or c.get("in_source") is False:
            pass  # input-provided claim or unsupported synthetic quote
        elif dname in segs:
            text = segs[dname]["doc"]["text"]
            s, e = loc.get("char_start"), loc.get("char_end")
            if not (isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(text)) or text[s:e] != q:
                errors.append(f"{where}: claim quote does not match manuscript span")
        else:
            errors.append(f"{where}: claim doc {dname!r} unknown")
        sup = c.get("support")
        if not isinstance(sup, dict):
            errors.append(f"{where}: support object missing")
        else:
            links = sup.get("links")
            if not isinstance(links, list):
                errors.append(f"{where}: support.links must be a list")
                links = []
            cited = bool(c.get("cited_ref_ids") or c.get("input_ref_ids") or links)
            if sup.get("verdict") not in VERDICTS:
                if cited or sup.get("verdict") is not None:
                    errors.append(f"{where}: invalid support verdict {sup.get('verdict')!r}")
            if sup.get("verdict_label") != VERDICT_ZH.get(sup.get("verdict")):
                errors.append(f"{where}: verdict_label does not match verdict")

    # citation links
    seen_l = set()
    for i, ln in enumerate(citation_links):
        where = f"citation_links[{i}]"
        if not isinstance(ln, dict):
            errors.append(f"{where} is not an object")
            continue
        lid = ln.get("link_id")
        if not isinstance(lid, str) or not lid:
            errors.append(f"{where}: link_id missing")
        elif lid in seen_l:
            errors.append(f"{where}: duplicate link_id {lid}")
        else:
            seen_l.add(lid)
            where = f"link {lid}"
        if ln.get("claim_id") not in claim_ids:
            errors.append(f"{where}: unknown claim_id {ln.get('claim_id')!r}")
        rid = ln.get("ref_id")
        if rid is not None and rid not in ref_ids:
            errors.append(f"{where}: unknown ref_id {rid!r}")
        if ln.get("verdict") not in VERDICTS:
            errors.append(f"{where}: invalid verdict {ln.get('verdict')!r}")
        if ln.get("verdict_label") != VERDICT_ZH.get(ln.get("verdict")):
            errors.append(f"{where}: verdict_label does not match verdict")
        for j, ev in enumerate(ln.get("evidence") or []):
            _check_evidence(ev, ctx, errors, f"{where} evidence[{j}]")
            if isinstance(ev, dict) and ev.get("verified") is True and ev.get("kind") == "source":
                if ev.get("source_id") not in src_ids:
                    errors.append(f"{where} evidence[{j}]: source_id not listed in result.sources")

    # references / sources
    seen_r = set()
    for i, r in enumerate(references):
        if not isinstance(r, dict):
            errors.append(f"references[{i}] is not an object")
            continue
        rid = r.get("ref_id")
        if rid in seen_r:
            errors.append(f"duplicate ref_id {rid!r}")
        seen_r.add(rid)
        if not isinstance(r.get("cited"), bool):
            errors.append(f"reference {rid}: cited must be boolean")
    seen_s = set()
    for i, s in enumerate(sources):
        if not isinstance(s, dict):
            errors.append(f"sources[{i}] is not an object")
            continue
        sid = s.get("source_id")
        if sid in seen_s:
            errors.append(f"duplicate source_id {sid!r}")
        seen_s.add(sid)

    # support table consistency
    st = result.get("support_table")
    if isinstance(st, list):
        rows_by_claim = {}
        for row in st:
            if isinstance(row, dict) and row.get("claim_id"):
                rows_by_claim.setdefault(row["claim_id"], []).append(row)
        for c in claims:
            if not isinstance(c, dict):
                continue
            cid = c.get("claim_id")
            sup = c.get("support") or {}
            linked = bool(sup.get("links"))
            rows = rows_by_claim.get(cid)
            if rows is None:
                if linked:
                    errors.append(f"support_table missing row for cited claim {cid}")
                continue
            if len(rows) != 1:
                errors.append(f"support_table has {len(rows)} rows for {cid}; expected 1")
            if rows[0].get("aggregate_verdict") != sup.get("verdict"):
                errors.append(f"support_table verdict mismatch for {cid}: {rows[0].get('aggregate_verdict')} != {sup.get('verdict')}")
            for ln in rows[0].get("links") or []:
                if isinstance(ln, dict) and ln.get("verdict") not in VERDICTS:
                    errors.append(f"support_table link {ln.get('link_id')} has invalid verdict {ln.get('verdict')!r}")

    # norm checks / reference checks / uncertainties / not_checked / method / run_log / change_records
    for k in ("norm_checks", "reference_checks", "uncertainties", "not_checked"):
        if not isinstance(result.get(k), list):
            errors.append(f"{k} must be a list")
    ref_checks = result.get("reference_checks")
    if isinstance(ref_checks, list):
        for i, row in enumerate(ref_checks):
            where = f"reference_checks[{i}]"
            if not isinstance(row, dict):
                errors.append(f"{where} is not an object")
                continue
            for k in ("ref_id", "field", "status"):
                if not isinstance(row.get(k), str) or not row.get(k):
                    errors.append(f"{where}: {k} missing")
            if row.get("status") not in ("match", "mismatch", "uncertain", "not_comparable"):
                errors.append(f"{where}: invalid status {row.get('status')!r}")
            if row.get("ref_id") is not None and row.get("ref_id") not in ref_ids:
                errors.append(f"{where}: ref_id {row.get('ref_id')!r} not in references")
            sid = row.get("source_id")
            if sid is not None and sid not in src_ids:
                errors.append(f"{where}: source_id {sid!r} not in sources")
            for k in ("reference_value", "source_value"):
                if k in row and row.get(k) is not None and not isinstance(row.get(k), str):
                    errors.append(f"{where}: {k} must be a string")
    for k in ("method", "run_log"):
        if not isinstance(result.get(k), dict):
            errors.append(f"{k} must be an object")
    if not isinstance(result.get("change_records"), list):
        errors.append("change_records must be a list")

    n_verified = 0
    for coll in (findings, citation_links):
        for item in coll:
            if isinstance(item, dict):
                for ev in item.get("evidence") or []:
                    if isinstance(ev, dict) and ev.get("verified") is True:
                        n_verified += 1
    res = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checks": {
            "findings": len(findings), "claims": len(claims), "citation_links": len(citation_links),
            "references": len(references), "sources": len(sources),
            "reference_checks": len(ref_checks) if isinstance(ref_checks, list) else 0,
            "verified_evidence_items": n_verified,
            "contract_fields": list(bundle.get("contract_fields") or []),
            "documents": {d["name"]: len(d["text"]) for d in bundle.get("docs", [])},
        },
    }
    return res


# ---------------------------------------------------------------------------
# Report rendering (Markdown + HTML), deterministic (no timestamps)
# ---------------------------------------------------------------------------

def _md_cell(v):
    s = "" if v is None else str(v)
    return s.replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(result):
    lines = []
    title = result.get("task_title") or "Citation and Factual Claim Audit"
    lines.append(f"# Citation and Factual Claim Audit Report: {title}")
    lines.append("")
    lines.append(f"- case_id: `{result.get('case_id')}`")
    lines.append(f"- status: `{result.get('status')}`")
    lines.append(f"- tool version: `{(result.get('method') or {}).get('version')}`")
    lines.append("")
    summary = result.get("summary") or {}
    lines.append("## 1. Summary 概览")
    lines.append("")
    lines.append(f"- Findings: {summary.get('total_findings', 0)} "
                 f"(critical {summary.get('by_severity', {}).get('critical', 0)}, "
                 f"major {summary.get('by_severity', {}).get('major', 0)}, "
                 f"minor {summary.get('by_severity', {}).get('minor', 0)}, "
                 f"info {summary.get('by_severity', {}).get('info', 0)})")
    lines.append(f"- Claims checked: {summary.get('claims_total', 0)}; citation links: {summary.get('citation_links_total', 0)}; "
                 f"references: {summary.get('references_total', 0)}; sources: {summary.get('sources_total', 0)}")
    vc = summary.get("verdict_counts") or {}
    lines.append("- Citation-support verdicts: " + ", ".join(
        f"{VERDICT_ZH.get(k, k)} ({k}) {vc.get(k, 0)}" for k in VERDICTS))
    bf = summary.get("by_facet") or {}
    lines.append("- By facet: " + ", ".join(f"{FACET_ZH.get(k, k)} ({k}) {bf.get(k, 0)}" for k in FACETS))
    lines.append("")
    lines.append("## 2. Findings 发现清单")
    lines.append("")
    if not result.get("findings"):
        lines.append("_No findings were emitted._")
    else:
        lines.append("| ID | Severity | Facet | Type | Rule | Title | Locator |")
        lines.append("|---|---|---|---|---|---|---|")
        for f in result["findings"]:
            lines.append("| {id} | {sev} ({sevl}) | {fac} | {pt} | {rule} | {title} | {loc} |".format(
                id=_md_cell(f.get("id")), sev=_md_cell(f.get("severity")), sevl=_md_cell(f.get("severity_label")),
                fac=_md_cell(f.get("facet_label")), pt=_md_cell(f.get("problem_type_label")),
                rule=_md_cell(f.get("rule_id")), title=_md_cell(f.get("title")), loc=_md_cell(f.get("locator"))))
        lines.append("")
        lines.append("### Finding details 发现详情")
        lines.append("")
        for f in result["findings"]:
            lines.append("#### {id} [{rule}] {title}".format(
                id=_md_cell(f.get("id")), rule=_md_cell(f.get("rule_id")), title=_md_cell(f.get("title"))))
            lines.append("")
            lines.append(f"- Claim / quote: \"{_md_cell(f.get('quote'))}\"")
            lines.append(f"- Reason: {_md_cell(f.get('reason'))}")
            lines.append(f"- Suggestion: {_md_cell(f.get('suggestion'))}")
            lines.append(f"- Status: `{f.get('status')}`; requires_review: `{f.get('requires_review')}`; confidence: `{f.get('confidence')}`")
            evs = f.get("evidence") or []
            if evs:
                lines.append("- Evidence:")
                for ev in evs:
                    mark = "verbatim" if ev.get("verified") else "metadata/unverified"
                    lines.append(f"  - [{ev.get('kind')}/{mark}] {ev.get('locator')}: \"{_md_cell(ev.get('quote'))}\""
                                 + (f" ({ev.get('note')})" if ev.get("note") else ""))
            lines.append("")
    lines.append("## 3. Citation-support table 引文支持核查表")
    lines.append("")
    st = result.get("support_table") or []
    if not st:
        lines.append("_No cited claims were extracted._")
    else:
        lines.append("| Claim | Claim text | Ref | Verdict | Key evidence | Note |")
        lines.append("|---|---|---|---|---|---|")
        for row in st:
            lines.append("| {cid} | {q} | {ref} | {v} / {vl} | {ev} | {note} |".format(
                cid=_md_cell(row.get("claim_id")), q=_md_cell(row.get("claim_quote")),
                ref=_md_cell(row.get("ref_id") or "-"),
                v=_md_cell(row.get("aggregate_verdict")), vl=_md_cell(row.get("verdict_label")),
                ev=_md_cell(row.get("best_evidence_quote") or row.get("best_evidence_locator") or ""),
                note=_md_cell(row.get("note") or "")))
        lines.append("")
        lines.append("### Per-link details 引文级判定")
        lines.append("")
        for row in st:
            for ln in row.get("links") or []:
                lines.append(f"- `{ln.get('link_id')}` {row.get('claim_id')} -> ref [{ln.get('ref_id')}] "
                             f"marker `{ln.get('marker')}`: **{ln.get('verdict_label')}** (`{ln.get('verdict')}`)"
                             + (f"; rules: {', '.join(ln.get('rule_ids') or [])}" if ln.get("rule_ids") else ""))
                for ev in ln.get("evidence") or []:
                    mark = "verbatim" if ev.get("verified") else "metadata/unverified"
                    lines.append(f"  - [{ev.get('kind')}/{mark}] {ev.get('locator')}: \"{_md_cell(ev.get('quote'))}\"")
                for nt in ln.get("notes") or []:
                    lines.append(f"  - note: {_md_cell(nt)}")
    lines.append("")
    lines.append("## 4. References and sources 参考文献与来源")
    lines.append("")
    refs = result.get("references") or []
    if refs:
        lines.append("| Ref | Year | Authors | Title | Venue | DOI | Cited | Flags |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for r in refs:
            auth = ", ".join(r.get("authors") or []) if isinstance(r.get("authors"), list) else (r.get("authors") or "")
            flags = []
            if r.get("retracted"):
                flags.append("retracted")
            if r.get("corrected"):
                flags.append("corrected")
            if r.get("is_preprint"):
                flags.append("preprint")
            if r.get("parse_quality"):
                flags.extend(r["parse_quality"])
            lines.append("| {id} | {y} | {a} | {t} | {v} | {d} | {c} | {f} |".format(
                id=_md_cell(r.get("ref_id")), y=_md_cell(r.get("year")), a=_md_cell(auth),
                t=_md_cell(r.get("title")), v=_md_cell(r.get("venue")), d=_md_cell(r.get("doi")),
                c="yes" if r.get("cited") else "**no**", f=_md_cell(", ".join(flags))))
        lines.append("")
    srcs = result.get("sources") or []
    if srcs:
        lines.append("| Source | Year | Type | Text | Ref(s) | Retracted | Corrected |")
        lines.append("|---|---|---|---|---|---|---|")
        for s in srcs:
            lines.append("| {id} | {y} | {t} | {tk} ({tc} chars) | {r} | {ret} | {cor} |".format(
                id=_md_cell(s.get("source_id")), y=_md_cell(s.get("year")), t=_md_cell(s.get("type")),
                tk=_md_cell(s.get("text_kind")), tc=_md_cell(s.get("text_chars")),
                r=_md_cell(", ".join(s.get("ref_ids") or []) or "-"),
                ret="yes" if s.get("retracted") else "no", cor="yes" if s.get("corrected") else "no"))
        lines.append("")
    rcheck = result.get("reference_checks") or []
    if rcheck:
        lines.append("### Reference metadata checks 参考文献元数据核对")
        lines.append("")
        lines.append("| Ref | Source | Field | Reference value | Source value | Status | Note |")
        lines.append("|---|---|---|---|---|---|---|")
        for rc in rcheck:
            lines.append("| {r} | {s} | {f} | {rv} | {sv} | {st} | {nt} |".format(
                r=_md_cell(rc.get("ref_id")), s=_md_cell(rc.get("source_id")), f=_md_cell(rc.get("field")),
                rv=_md_cell(rc.get("reference_value")), sv=_md_cell(rc.get("source_value")),
                st=_md_cell(rc.get("status")), nt=_md_cell(rc.get("note") or "")))
        lines.append("")
    vgs = result.get("version_groups") or []
    if vgs:
        lines.append("### Version groups 版本合并")
        for g in vgs:
            lines.append(f"- {g.get('group_id')}: refs {', '.join(g.get('ref_ids') or [])}; "
                         f"preprint={', '.join(g.get('preprint_ref_ids') or []) or '-'}; "
                         f"published={', '.join(g.get('published_ref_ids') or []) or '-'}; primary={g.get('primary_ref_id')}")
        lines.append("")
    lines.append("## 5. Numeric consistency 数值一致性")
    lines.append("")
    nc = result.get("numeric_checks") or []
    if nc:
        lines.append("| Rule | Check | Status | Claim/Sentence | Locator |")
        lines.append("|---|---|---|---|---|")
        for c in nc:
            lines.append("| {r} | {ck} | {s} | {q} | {d} |".format(
                r=_md_cell(c.get("rule_id")), ck=_md_cell(c.get("check") or c.get("detail")),
                s=_md_cell(c.get("status")), q=_md_cell(c.get("quote")), d=_md_cell(c.get("locator"))))
    else:
        lines.append("_No numeric checks were triggered._")
    lines.append("")
    lines.append("## 6. Academic norms 学术规范")
    lines.append("")
    norms = result.get("norm_checks") or []
    if norms:
        lines.append("| Rule | Item | Status | Severity | Note |")
        lines.append("|---|---|---|---|---|")
        for n in norms:
            lines.append("| {r} | {i} | {s} | {sv} | {nt} |".format(
                r=_md_cell(n.get("id")), i=_md_cell(n.get("item")), s=_md_cell(n.get("status")),
                sv=_md_cell(n.get("severity") or "-"), nt=_md_cell(n.get("note"))))
    lines.append("")
    lines.append("## 7. Uncertainties and not-checked 不确定性与未核查项")
    lines.append("")
    unc = result.get("uncertainties") or []
    ntc = result.get("not_checked") or []
    if unc:
        lines.append("### Uncertainties")
        for u in unc:
            lines.append(f"- {_md_cell(u)}")
        lines.append("")
    if ntc:
        lines.append("### Not checked")
        for n in ntc:
            lines.append(f"- [{n.get('facet')}] {n.get('item')} ({n.get('reason')}): {_md_cell(n.get('detail'))}")
    if not unc and not ntc:
        lines.append("_None recorded._")
    lines.append("")
    lines.append("## 8. Method, run log and change records 方法与变更记录")
    lines.append("")
    method = result.get("method") or {}
    lines.append(f"- version: `{method.get('version')}`; alpha: `{method.get('alpha')}`; rules: {len(method.get('rules') or [])}")
    for lim in method.get("limitations") or []:
        lines.append(f"- limitation: {_md_cell(lim)}")
    rl = result.get("run_log") or {}
    lines.append(f"- run mode: `{rl.get('mode')}`; stages: {', '.join(rl.get('stages') or [])}")
    for nt in rl.get("notes") or []:
        lines.append(f"- run note: {_md_cell(nt)}")
    crs = result.get("change_records") or []
    if crs:
        lines.append("")
        lines.append("| Version | Mode | Previous digest | New digest | Additions | Exclusions | Notes |")
        lines.append("|---|---|---|---|---|---|---|")
        for cr in crs:
            lines.append("| {v} | {m} | {pd} | {nd} | {a} | {e} | {n} |".format(
                v=_md_cell(cr.get("version")), m=_md_cell(cr.get("mode")),
                pd=_md_cell((cr.get("previous_digest") or "")[:12]), nd=_md_cell((cr.get("digest") or "")[:12]),
                a=_md_cell(cr.get("additions")), e=_md_cell(cr.get("exclusions")), n=_md_cell(cr.get("notes"))))
    lines.append("")
    return "\n".join(lines)


def render_html(result):
    def esc(v):
        return _html.escape("" if v is None else str(v))

    title = result.get("task_title") or "Citation and Factual Claim Audit"
    parts = []
    parts.append("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">")
    parts.append(f"<title>{esc(title)} - audit report</title>")
    parts.append("<style>body{font-family:system-ui,Arial,sans-serif;margin:2rem;line-height:1.45;color:#1d232b}"
                 "h1{font-size:1.5rem}h2{border-bottom:1px solid #ccd;padding-bottom:.2rem;margin-top:2rem}"
                 "table{border-collapse:collapse;margin:.6rem 0;width:100%;font-size:.9rem}"
                 "th,td{border:1px solid #ccd;padding:.3rem .45rem;vertical-align:top;text-align:left}"
                 "th{background:#f2f4f8}code{background:#f2f4f8;padding:0 .2rem}"
                 ".sev-critical{color:#a1001a;font-weight:700}.sev-major{color:#b34700;font-weight:600}"
                 ".sev-minor{color:#665200}.sev-info{color:#335}</style></head><body>")
    parts.append(f"<h1>Citation and Factual Claim Audit Report: {esc(title)}</h1>")
    parts.append(f"<p><code>{esc(result.get('case_id'))}</code> status <strong>{esc(result.get('status'))}</strong> "
                 f"&middot; tool v{esc((result.get('method') or {}).get('version'))}</p>")
    summary = result.get("summary") or {}
    parts.append("<h2>1. Summary</h2><ul>")
    parts.append(f"<li>Findings: {summary.get('total_findings', 0)} "
                 + ", ".join(f"{esc(SEVERITY_ZH.get(k, k))} {summary.get('by_severity', {}).get(k, 0)}" for k in SEVERITIES) + "</li>")
    parts.append(f"<li>Claims {summary.get('claims_total', 0)} &middot; citation links {summary.get('citation_links_total', 0)} "
                 f"&middot; references {summary.get('references_total', 0)} &middot; sources {summary.get('sources_total', 0)}</li>")
    vc = summary.get("verdict_counts") or {}
    parts.append("<li>Verdicts: " + ", ".join(f"{esc(VERDICT_ZH.get(k, k))} ({esc(k)}) {vc.get(k, 0)}" for k in VERDICTS) + "</li>")
    parts.append("</ul>")
    parts.append("<h2>2. Findings</h2>")
    if not result.get("findings"):
        parts.append("<p>No findings were emitted.</p>")
    else:
        parts.append("<table><tr><th>ID</th><th>Severity</th><th>Facet</th><th>Type</th><th>Rule</th>"
                     "<th>Title / claim</th><th>Reason / suggestion</th><th>Locator / evidence</th></tr>")
        for f in result["findings"]:
            evs = "<br>".join(
                f"[{esc(ev.get('kind'))}/{'verbatim' if ev.get('verified') else 'unverified'}] {esc(ev.get('locator'))}: {esc(ev.get('quote'))}"
                for ev in (f.get("evidence") or []))
            parts.append(
                f"<tr><td><code>{esc(f.get('id'))}</code></td>"
                f"<td><span class=\"sev-{esc(f.get('severity'))}\">{esc(f.get('severity'))} / {esc(f.get('severity_label'))}</span></td>"
                f"<td>{esc(f.get('facet_label'))}</td><td>{esc(f.get('problem_type_label'))}</td><td><code>{esc(f.get('rule_id'))}</code></td>"
                f"<td><strong>{esc(f.get('title'))}</strong><br><em>{esc(f.get('quote'))}</em></td>"
                f"<td>{esc(f.get('reason'))}<br><strong>Suggestion:</strong> {esc(f.get('suggestion'))}"
                f"<br><small>status {esc(f.get('status'))}; requires_review {esc(f.get('requires_review'))}; confidence {esc(f.get('confidence'))}</small></td>"
                f"<td><code>{esc(f.get('locator'))}</code><br>{evs}</td></tr>")
        parts.append("</table>")
    parts.append("<h2>3. Citation-support table</h2>")
    st = result.get("support_table") or []
    if not st:
        parts.append("<p>No cited claims were extracted.</p>")
    else:
        parts.append("<table><tr><th>Claim</th><th>Claim text</th><th>Ref</th><th>Verdict</th><th>Key evidence</th><th>Note</th></tr>")
        for row in st:
            parts.append(f"<tr><td><code>{esc(row.get('claim_id'))}</code></td><td>{esc(row.get('claim_quote'))}</td>"
                         f"<td>{esc(row.get('ref_id') or '-')}</td><td>{esc(row.get('aggregate_verdict'))} / {esc(row.get('verdict_label'))}</td>"
                         f"<td>{esc(row.get('best_evidence_quote') or '')}<br><code>{esc(row.get('best_evidence_locator') or '')}</code></td>"
                         f"<td>{esc(row.get('note') or '')}</td></tr>")
        parts.append("</table>")
        parts.append("<h3>Per-link details</h3><ul>")
        for row in st:
            for ln in row.get("links") or []:
                evs = "".join(
                    f"<br><small>[{esc(ev.get('kind'))}/{'verbatim' if ev.get('verified') else 'unverified'}] "
                    f"{esc(ev.get('locator'))}: {esc(ev.get('quote'))}</small>" for ev in (ln.get("evidence") or []))
                parts.append(f"<li><code>{esc(ln.get('link_id'))}</code> {esc(row.get('claim_id'))} &rarr; ref [{esc(ln.get('ref_id'))}] "
                             f"marker <code>{esc(ln.get('marker'))}</code>: <strong>{esc(ln.get('verdict_label'))}</strong> "
                             f"(<code>{esc(ln.get('verdict'))}</code>)"
                             + (f"; rules {esc(', '.join(ln.get('rule_ids') or []))}" if ln.get("rule_ids") else "") + evs + "</li>")
        parts.append("</ul>")
    parts.append("<h2>4. References and sources</h2><table><tr><th>Ref</th><th>Year</th><th>Authors</th><th>Title</th>"
                 "<th>Venue</th><th>DOI</th><th>Cited</th><th>Flags</th></tr>")
    for r in result.get("references") or []:
        auth = ", ".join(r.get("authors") or []) if isinstance(r.get("authors"), list) else (r.get("authors") or "")
        flags = [x for x in ("retracted", "corrected", "preprint") if r.get({"retracted": "retracted", "corrected": "corrected", "preprint": "is_preprint"}[x])]
        flags += list(r.get("parse_quality") or [])
        parts.append(f"<tr><td>{esc(r.get('ref_id'))}</td><td>{esc(r.get('year'))}</td><td>{esc(auth)}</td><td>{esc(r.get('title'))}</td>"
                     f"<td>{esc(r.get('venue'))}</td><td>{esc(r.get('doi'))}</td><td>{'yes' if r.get('cited') else 'no'}</td>"
                     f"<td>{esc(', '.join(flags))}</td></tr>")
    parts.append("</table>")
    if result.get("sources"):
        parts.append("<table><tr><th>Source</th><th>Year</th><th>Type</th><th>Text</th><th>Refs</th><th>Retracted</th><th>Corrected</th></tr>")
        for s in result["sources"]:
            parts.append(f"<tr><td>{esc(s.get('source_id'))}</td><td>{esc(s.get('year'))}</td><td>{esc(s.get('type'))}</td>"
                         f"<td>{esc(s.get('text_kind'))} ({esc(s.get('text_chars'))} chars)</td>"
                         f"<td>{esc(', '.join(s.get('ref_ids') or []) or '-')}</td>"
                         f"<td>{'yes' if s.get('retracted') else 'no'}</td><td>{'yes' if s.get('corrected') else 'no'}</td></tr>")
        parts.append("</table>")
    if result.get("reference_checks"):
        parts.append("<h3>Reference metadata checks</h3><table><tr><th>Ref</th><th>Source</th><th>Field</th>"
                     "<th>Reference value</th><th>Source value</th><th>Status</th><th>Note</th></tr>")
        for rc in result["reference_checks"]:
            parts.append(f"<tr><td>{esc(rc.get('ref_id'))}</td><td>{esc(rc.get('source_id'))}</td><td>{esc(rc.get('field'))}</td>"
                         f"<td>{esc(rc.get('reference_value'))}</td><td>{esc(rc.get('source_value'))}</td>"
                         f"<td>{esc(rc.get('status'))}</td><td>{esc(rc.get('note') or '')}</td></tr>")
        parts.append("</table>")
    parts.append("<h2>5. Numeric consistency</h2>")
    if result.get("numeric_checks"):
        parts.append("<table><tr><th>Rule</th><th>Check</th><th>Status</th><th>Quote</th><th>Locator</th></tr>")
        for c in result["numeric_checks"]:
            parts.append(f"<tr><td><code>{esc(c.get('rule_id'))}</code></td><td>{esc(c.get('check') or c.get('detail'))}</td><td>{esc(c.get('status'))}</td>"
                         f"<td>{esc(c.get('quote'))}</td><td><code>{esc(c.get('locator'))}</code></td></tr>")
        parts.append("</table>")
    else:
        parts.append("<p>No numeric checks were triggered.</p>")
    parts.append("<h2>6. Academic norms</h2><table><tr><th>Rule</th><th>Item</th><th>Status</th><th>Severity</th><th>Note</th></tr>")
    for n in result.get("norm_checks") or []:
        parts.append(f"<tr><td><code>{esc(n.get('id'))}</code></td><td>{esc(n.get('item'))}</td><td>{esc(n.get('status'))}</td>"
                     f"<td>{esc(n.get('severity') or '-')}</td><td>{esc(n.get('note'))}</td></tr>")
    parts.append("</table>")
    parts.append("<h2>7. Uncertainties and not-checked</h2>")
    if result.get("uncertainties"):
        parts.append("<ul>" + "".join(f"<li>{esc(u)}</li>" for u in result["uncertainties"]) + "</ul>")
    if result.get("not_checked"):
        parts.append("<ul>" + "".join(
            f"<li><code>{esc(n.get('facet'))}</code> {esc(n.get('item'))} ({esc(n.get('reason'))}): {esc(n.get('detail'))}</li>"
            for n in result["not_checked"]) + "</ul>")
    if not result.get("uncertainties") and not result.get("not_checked"):
        parts.append("<p>None recorded.</p>")
    parts.append("<h2>8. Method, run log and change records</h2>")
    method = result.get("method") or {}
    parts.append(f"<p>version <code>{esc(method.get('version'))}</code>; alpha <code>{esc(method.get('alpha'))}</code>; "
                 f"rules {len(method.get('rules') or [])}</p><ul>")
    for lim in method.get("limitations") or []:
        parts.append(f"<li>{esc(lim)}</li>")
    parts.append("</ul>")
    rl = result.get("run_log") or {}
    parts.append(f"<p>run mode <code>{esc(rl.get('mode'))}</code>; stages {esc(', '.join(rl.get('stages') or []))}</p>")
    for nt in rl.get("notes") or []:
        parts.append(f"<p>run note: {esc(nt)}</p>")
    crs = result.get("change_records") or []
    if crs:
        parts.append("<table><tr><th>Version</th><th>Mode</th><th>Prev digest</th><th>Digest</th><th>Additions</th><th>Exclusions</th><th>Notes</th></tr>")
        for cr in crs:
            parts.append(f"<tr><td>{esc(cr.get('version'))}</td><td>{esc(cr.get('mode'))}</td>"
                         f"<td><code>{esc((cr.get('previous_digest') or '')[:12])}</code></td><td><code>{esc((cr.get('digest') or '')[:12])}</code></td>"
                         f"<td>{esc(cr.get('additions'))}</td><td>{esc(cr.get('exclusions'))}</td><td>{esc(cr.get('notes'))}</td></tr>")
        parts.append("</table>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")


def write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
