"""Shared finding model: canonical enums, severity ordering and finding factory."""
from __future__ import annotations

import hashlib

VERSION = "1.0.0"

FACETS = [
    "factual",
    "citation_support",
    "method_design",
    "statistical_report",
    "argument_chain",
    "academic_norm",
]

FACET_ZH = {
    "factual": "\u4e8b\u5b9e\u6838\u9a8c",
    "citation_support": "\u5f15\u7528\u652f\u6301",
    "method_design": "\u65b9\u6cd5\u8bbe\u8ba1",
    "statistical_report": "\u7edf\u8ba1\u62a5\u544a",
    "argument_chain": "\u8bba\u8bc1\u94fe",
    "academic_norm": "\u5b66\u672f\u89c4\u8303",
}

PROBLEM_TYPES = ["fact_error", "insufficient_evidence", "normative_issue", "suggestion"]
PROBLEM_TYPE_ZH = {
    "fact_error": "\u4e8b\u5b9e\u9519\u8bef",
    "insufficient_evidence": "\u8bc1\u636e\u4e0d\u8db3",
    "normative_issue": "\u89c4\u8303\u95ee\u9898",
    "suggestion": "\u5efa\u8bae\u610f\u89c1",
}

SEVERITIES = ["critical", "major", "minor", "info"]
SEVERITY_ZH = {"critical": "\u4e25\u91cd", "major": "\u91cd\u8981", "minor": "\u6b21\u8981", "info": "\u63d0\u793a"}
SEVERITY_RANK = {"critical": 0, "major": 1, "minor": 2, "info": 3}

FINDING_STATUSES = ["issue", "needs_review", "pass", "not_checked"]
RESULT_STATUSES = ["pass", "issues_found", "needs_review", "partial"]

VERDICTS = ["supported", "partially_supported", "unsupported", "undetermined"]
VERDICT_ZH = {
    "supported": "\u5b8c\u5168\u652f\u6301",
    "partially_supported": "\u90e8\u5206\u652f\u6301",
    "unsupported": "\u4e0d\u652f\u6301",
    "undetermined": "\u65e0\u6cd5\u5224\u5b9a",
}

SEVERITY_ALIASES = {
    "critical": {"critical", "blocker", "fatal", "severe", "high", "very_high", "\u4e25\u91cd", "\u81f4\u547d"},
    "major": {"major", "medium", "moderate", "important", "\u91cd\u8981", "\u4e2d\u7b49", "\u9ad8"},
    "minor": {"minor", "low", "small", "\u6b21\u8981", "\u4f4e", "\u8f7b\u5fae"},
    "info": {"info", "informational", "suggestion", "advisory", "note", "hint", "\u63d0\u793a", "\u5efa\u8bae"},
}

VERDICT_ALIASES = {
    "supported": {"supported", "fully_supported", "full_support", "supported_fully", "complete", "complete_support", "yes", "\u5b8c\u5168\u652f\u6301", "\u652f\u6301"},
    "partially_supported": {"partially_supported", "partial", "partially", "partly_supported", "partial_support", "\u90e8\u5206\u652f\u6301"},
    "unsupported": {"unsupported", "not_supported", "no_support", "contradicted", "refuted", "\u4e0d\u652f\u6301", "\u4e0d\u88ab\u652f\u6301", "\u77db\u76fe"},
    "undetermined": {"undetermined", "cannot_determine", "indeterminate", "unverifiable", "insufficient", "insufficient_evidence", "unknown", "uncertain", "\u65e0\u6cd5\u5224\u5b9a", "\u5f85\u6838", "\u5f85\u590d\u6838"},
}

PROBLEM_TYPE_ALIASES = {
    "fact_error": {"fact_error", "factual_error", "error", "fact", "\u4e8b\u5b9e\u9519\u8bef", "\u4e8b\u5b9e\u6027\u9519\u8bef"},
    "insufficient_evidence": {"insufficient_evidence", "evidence_gap", "insufficient", "under_supported", "\u8bc1\u636e\u4e0d\u8db3", "\u8bc1\u636e\u7f3a\u5931"},
    "normative_issue": {"normative_issue", "normative", "compliance", "standard_issue", "\u89c4\u8303\u95ee\u9898", "\u89c4\u8303"},
    "suggestion": {"suggestion", "advisory", "recommendation", "improvement", "\u5efa\u8bae\u610f\u89c1", "\u5efa\u8bae"},
}


def sha256_text(s: str) -> str:
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


def make_finding(rule_id, facet, problem_type, severity, title, loc, quote, reason, suggestion,
                 confidence="medium", requires_review=False, status="issue", evidence=None,
                 claim=None, judgment=None, key_extra="", rule_group=None):
    f = {
        "rule_id": rule_id,
        "facet": facet,
        "facet_label": FACET_ZH.get(facet, facet),
        "problem_type": problem_type,
        "problem_type_label": PROBLEM_TYPE_ZH.get(problem_type, problem_type),
        "severity": severity,
        "severity_label": SEVERITY_ZH.get(severity, severity),
        "status": status,
        "requires_review": bool(requires_review),
        "title": title,
        "claim": claim if claim is not None else quote,
        "quote": quote,
        "quote_sha256": sha256_text(quote),
        "loc": dict(loc),
        "locator": loc.get("locator", ""),
        "reason": reason,
        "suggestion": suggestion,
        "confidence": confidence,
        "judgment": judgment,
        "evidence": evidence or [],
        "rule_group": rule_group or rule_id,
        "_key": f"{rule_id}|{loc.get('doc')}|{loc.get('char_start')}|{loc.get('char_end')}|{key_extra}",
    }
    return f


def evidence_item(loc, quote, kind="source", source_id=None, ref_id=None, verified=True, note=None):
    item = {
        "kind": kind,
        "locator": loc.get("locator", "") if isinstance(loc, dict) else str(loc),
        "loc": loc if isinstance(loc, dict) else None,
        "quote": quote,
        "quote_sha256": sha256_text(quote),
        "verified": bool(verified),
    }
    if source_id is not None:
        item["source_id"] = source_id
    if ref_id is not None:
        item["ref_id"] = ref_id
    if note:
        item["note"] = note
    return item


def map_enum(value: str, aliases: dict, default=None):
    if value is None:
        return default
    v = str(value).strip().lower()
    for canon, names in aliases.items():
        if v == canon or v in names or v.replace("-", "_") in names or v.replace(" ", "_") in names:
            return canon
    return default
