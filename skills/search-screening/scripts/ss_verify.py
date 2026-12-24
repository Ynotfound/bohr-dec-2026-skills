"""Verification for search-screening results: recompute and audit invariants."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ss_core as core  # noqa: E402


def _summary_diff(a, b):
    diffs = []
    keys = sorted(set(a.keys()) | set(b.keys()))
    for k in keys:
        if a.get(k) != b.get(k):
            diffs.append({"key": k, "result": a.get(k), "recomputed": b.get(k)})
    return diffs


def verify_result(case, result, top_k_override=None):
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    fresh = core.run_pipeline(case, case_path=None, top_k_override=top_k_override)

    add("case_id", result.get("case_id") is not None and result.get("case_id") == fresh.get("case_id"),
        "result=%r recomputed=%r" % (result.get("case_id"), fresh.get("case_id")))

    res_rows = result.get("screened_records")
    fresh_rows = fresh.get("screened_records")
    if not isinstance(res_rows, list):
        add("screened_records_is_list", False, "missing or not a list")
        return {"ok": False, "checks": checks, "errors": ["screened_records missing"]}
    res_by_id = {str(r.get("id")): r for r in res_rows if isinstance(r, dict)}
    fresh_by_id = {str(r.get("id")): r for r in fresh_rows}
    add("coverage_all_input_records", set(res_by_id) == set(fresh_by_id) and len(res_rows) == len(fresh_rows),
        "result_ids=%d recomputed_ids=%d" % (len(res_rows), len(fresh_rows)))

    mism = []
    for rid, fr in fresh_by_id.items():
        rr = res_by_id.get(rid)
        if rr is None:
            mism.append({"id": rid, "field": "missing"})
            continue
        for field in ("decision", "label", "score", "rank", "tie_group", "merged_into", "confidence"):
            if rr.get(field) != fr.get(field):
                mism.append({"id": rid, "field": field, "result": rr.get(field), "recomputed": fr.get(field)})
        rr_rules = [x.get("rule") for x in rr.get("reasons", [])]
        fr_rules = [x.get("rule") for x in fr.get("reasons", [])]
        if rr_rules != fr_rules:
            mism.append({"id": rid, "field": "reasons", "result": rr_rules, "recomputed": fr_rules})
    add("per_record_labels_scores_reasons_match_recompute", not mism,
        "mismatches=%d first=%s" % (len(mism), mism[0] if mism else None))

    order_res = [r.get("id") for r in result.get("ranking", []) if isinstance(r, dict)]
    order_fresh = [r.get("id") for r in fresh.get("ranking", [])]
    add("ranking_order_matches_recompute", order_res == order_fresh,
        "result=%s recomputed=%s" % (order_res[:5], order_fresh[:5]))

    ranks = [r.get("rank") for r in result.get("ranking", []) if isinstance(r, dict)]
    add("ranks_contiguous_from_1", ranks == list(range(1, len(ranks) + 1)), "ranks=%s" % ranks)
    order_ok = True
    prev = None
    for r in result.get("ranking", []):
        if not isinstance(r, dict):
            order_ok = False
            break
        tier = core.TIER.get(r.get("label"), 9)
        key = (tier, -int(round((r.get("score") or 0) * 100)))
        if prev is not None and key < prev[0]:
            order_ok = False
            break
        prev = (key, r.get("id"))
    add("ranking_tier_and_score_non_increasing", order_ok, "")

    decision_ok = True
    bad = []
    for r in res_rows:
        if not isinstance(r, dict):
            decision_ok = False
            continue
        if r.get("label") not in core.LABELS or r.get("decision") not in core.DECISIONS:
            decision_ok = False
            bad.append(r.get("id"))
        elif core.LABEL_DECISION.get(r.get("label")) != r.get("decision"):
            decision_ok = False
            bad.append(r.get("id"))
    add("labels_and_decisions_valid", decision_ok, "bad=%s" % bad[:5])

    merged_ok = True
    reasons_bad = []
    for r in res_rows:
        if r.get("decision") == "merged":
            if not r.get("merged_into") or r.get("merged_into") not in res_by_id:
                merged_ok = False
            elif res_by_id[r["merged_into"]].get("decision") == "merged":
                merged_ok = False
        if r.get("decision") in ("pending", "exclude") and not r.get("reasons"):
            reasons_bad.append(r.get("id"))
        if r.get("decision") == "keep" and not r.get("reasons"):
            reasons_bad.append(r.get("id"))
    add("merged_records_point_to_canonical", merged_ok, "")
    add("all_decisions_have_reasons", not reasons_bad, "missing_reasons=%s" % reasons_bad[:5])

    handoff = result.get("handoff", {})
    pending_ids = sorted(r.get("id") for r in res_rows if r.get("decision") == "pending")
    add("handoff_matches_pending", sorted(handoff.get("human_review_ids", [])) == pending_ids,
        "handoff=%s pending=%s" % (handoff.get("human_review_ids"), pending_ids))

    consistency_bad = []
    for item in result.get("ranking", []):
        if not isinstance(item, dict):
            consistency_bad.append({"id": None, "issue": "non-object ranking entry"})
            continue
        row = res_by_id.get(str(item.get("id")))
        if row is None:
            consistency_bad.append({"id": item.get("id"), "issue": "ranking id missing from screened_records"})
            continue
        for field in ("rank", "tie_group", "label", "score", "decision", "url"):
            if item.get(field) != row.get(field):
                consistency_bad.append({"id": item.get("id"), "field": field,
                                        "ranking": item.get(field), "screened": row.get(field)})
    add("ranking_entries_consistent_with_screened_records", not consistency_bad,
        "issues=%s" % consistency_bad[:3])

    k_val = result.get("top_k")
    expected_top = [r.get("id") for r in result.get("ranking", [])[:k_val]] if isinstance(k_val, int) else []
    add("top_k_ids_match_ranking_prefix", result.get("top_k_ids") == expected_top,
        "top_k_ids=%s expected=%s" % (result.get("top_k_ids"), expected_top))

    analysis_ok = all(r.get("decision") != "merged" for r in result.get("ranking", []))
    add("ranking_only_kept_unique_records", analysis_ok, "")
    rank_labels_ok = all(r.get("label") in ("core", "method", "background") for r in result.get("ranking", []))
    add("ranking_labels_are_keep_tiers", rank_labels_ok, "")

    summary_diff = _summary_diff(result.get("summary", {}), fresh.get("summary", {}))
    add("summary_counts_match_recompute", not summary_diff, "diffs=%s" % summary_diff[:3])

    # evidence quotes must be exact slices of original fields
    raw_records, _meta = core.normalize_candidates(case)
    rec_map = {r["id"]: r for r in raw_records}
    ev_total = 0
    ev_bad = []
    for r in res_rows:
        for ev in r.get("evidence", []) or []:
            ev_total += 1
            src = rec_map.get(str(ev.get("record_id")))
            if src is None:
                ev_bad.append({"id": r.get("id"), "issue": "unknown evidence_record_id", "record_id": ev.get("record_id")})
                continue
            field = ev.get("field")
            text = src.get(field) or ""
            if isinstance(text, (list, tuple)):
                text = "; ".join(str(x) for x in text)
            s, e = ev.get("start"), ev.get("end")
            if not isinstance(s, int) or not isinstance(e, int) or s < 0 or e > len(text) or e < s:
                ev_bad.append({"id": r.get("id"), "issue": "bad offsets", "field": field})
                continue
            if text[s:e] != ev.get("quote"):
                ev_bad.append({"id": r.get("id"), "issue": "quote mismatch", "field": field})
    add("evidence_quotes_exact_slices", not ev_bad,
        "evidence_items=%d bad=%d first=%s" % (ev_total, len(ev_bad), ev_bad[0] if ev_bad else None))

    # contract fields present (top-level names and nested entry fields)
    spec = core.extract_contract(case)
    missing_contract = []
    for name in spec["required_fields"]:
        if name not in result:
            missing_contract.append(name)
    nested_detail = {}
    for section, fields in spec["nested"].items():
        target = core.CONTRACT_ALIASES.get(section.lower(), section)
        items = result.get(target)
        if not fields or not isinstance(items, list) or not items:
            continue
        absent = [f for f in fields if any(not isinstance(e, dict) or f not in e for e in items)]
        if absent:
            nested_detail[section] = absent
            missing_contract.extend("%s[].%s" % (section, f) for f in absent)
    add("output_contract_fields_present", not missing_contract,
        "required=%s missing=%s nested_missing=%s" % (spec["required_fields"], missing_contract, nested_detail))

    aux_issues = []
    if not isinstance(result.get("queries"), list) or result.get("queries") != fresh.get("queries"):
        aux_issues.append("queries missing or differs from recompute")
    lim = result.get("limitations")
    if not (isinstance(lim, list) and lim and all(isinstance(x, str) and x.strip() for x in lim)):
        aux_issues.append("limitations missing, empty or contains non-strings")
    da = result.get("data_access")
    if not (isinstance(da, dict) and isinstance(da.get("mode"), str) and da.get("mode").strip()):
        aux_issues.append("data_access.mode missing")
    add("queries_limitations_data_access_present", not aux_issues, "; ".join(aux_issues))

    src_issues = []
    src = result.get("sources")
    fresh_src = fresh.get("sources", [])
    if not (isinstance(src, list) and len(src) == len(fresh_src)):
        src_issues.append("sources missing or length differs from recompute")
    else:
        for a, b in zip(src, fresh_src):
            if (not isinstance(a, dict) or a.get("record_id") != b.get("record_id")
                    or a.get("input_id") != b.get("input_id") or a.get("locator") != b.get("locator")):
                src_issues.append("sources entry mismatch for %r" % (b.get("record_id"),))
                break
    chg = result.get("change_records")
    fresh_chg = fresh.get("change_records", [])
    if not (isinstance(chg, list) and len(chg) == len(fresh_chg)):
        src_issues.append("change_records missing or length differs from recompute")
    else:
        for a, b in zip(chg, fresh_chg):
            if (not isinstance(a, dict) or a.get("seq") != b.get("seq")
                    or a.get("type") != b.get("type") or a.get("target") != b.get("target")):
                src_issues.append("change_records entry mismatch at seq=%r" % (b.get("seq"),))
                break
    add("sources_and_change_records_present", not src_issues, "; ".join(src_issues))

    errors = []
    for c in checks:
        if not c["ok"]:
            errors.append(c["name"] + (": " + str(c["detail"])[:200] if c["detail"] else ""))
    return {"ok": not errors, "checks": checks, "errors": errors,
            "recomputed_summary": fresh.get("summary")}
