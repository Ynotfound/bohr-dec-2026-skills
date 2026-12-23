"""Result assembly, output-contract aliasing and independent verification."""
import json

from nv_audit import natural_key, source_full_text
from nv_text import quote_found

VERDICTS = ("covered", "partially_covered", "not_found_in_scope", "cannot_determine")
PREMISE_STATUSES = ("supported_by_material", "assumption", "unsupported", "unverified")

ALIAS_RULES = [
    (("case",), "case_id"),
    (("status", "状态"), "status"),
    (("novel", "创新", "增量", "新颖", "coverage", "覆盖"), "novelty_assessment"),
    (("feasib", "可行", "premise", "前提", "constraint"), "feasibility"),
    (("conflict", "冲突", "contradict"), "conflicts"),
    (("uncertain", "不确定", "limitation", "限制", "bias", "偏倚"), "uncertainties"),
    (("gap", "空白"), "research_gaps"),
    (("screen", "filter", "检索", "筛选", "纳排"), "screening"),
    (("evidence", "证据", "回链", "source", "locator", "citation", "引用"), "evidence_matrix"),
    (("matrix", "compar", "比较", "对比"), "comparison_matrix"),
    (("question", "problem", "定义", "拆解", "testab", "研究问题", "topic", "proposal"), "research_question"),
    (("summary", "conclusion", "主结果", "产物", "结论", "assessment", "verdict", "overview", "摘要"), "summary"),
    (("issue", "diagnos", "问题"), "issues"),
    (("change", "record", "更新", "记录"), "change_log"),
]


def alias_canonical(name, result):
    if name in result:
        return name
    low = str(name).lower()
    for needles, canonical in ALIAS_RULES:
        if any(n in low for n in needles) and canonical in result:
            return canonical
    return None


def build_result(case, analysis, contract):
    result = {
        "case_id": case["case_id"],
        "schema_version": "research-novelty/1.0",
        "skill": {"name": "research-novelty", "version": "1.0.0", "deterministic": True},
        "status": analysis["status"],
        "input_summary": analysis["input_summary"],
        "research_question": analysis["research_question"],
        "screening": analysis["screening"],
        "comparison_matrix": analysis["comparison_matrix"],
        "evidence_matrix": analysis["evidence_matrix"],
        "novelty_assessment": analysis["novelty_assessment"],
        "research_gaps": analysis["research_gaps"],
        "conflicts": analysis["conflicts"],
        "feasibility": analysis["feasibility"],
        "uncertainties": analysis["uncertainties"],
        "issues": analysis["issues"],
        "summary": analysis["summary"],
        "sources": analysis["sources"],
        "method_meta": analysis["method_meta"],
        "change_log": analysis["change_log"],
        "limitations": analysis["limitations"],
        "output_contract": contract["raw"] if contract.get("present") else None,
    }
    required = list(contract.get("required_fields") or [])
    present, missing, aliases = [], [], {}
    for name in required:
        if name in result:
            present.append(name)
            continue
        canonical = alias_canonical(name, result)
        if canonical is not None:
            result[name] = result[canonical]
            aliases[name] = canonical
            present.append(name)
        else:
            missing.append(name)
    result["contract_check"] = {"required": required, "present": present, "aliases": aliases, "missing": missing}
    return result


def validate_result_file(case, result):
    errors = []
    if not isinstance(result, dict):
        return {"ok": False, "errors": ["result root must be a JSON object"]}
    for key in ("case_id", "status", "summary"):
        if key not in result:
            errors.append("missing top-level field: " + key)
    if result.get("case_id") != case.get("case_id"):
        errors.append("case_id mismatch: result=%r input=%r" % (result.get("case_id"), case.get("case_id")))
    if result.get("status") not in ("complete", "partial", "insufficient_evidence"):
        errors.append("status not in vocabulary: %r" % result.get("status"))
    for name in result.get("contract_check", {}).get("missing", []):
        errors.append("contract field missing: " + str(name))
    for key, typ in (("research_question", dict), ("comparison_matrix", list), ("evidence_matrix", list),
                     ("novelty_assessment", dict), ("feasibility", dict), ("conflicts", list), ("uncertainties", list)):
        if key not in result:
            errors.append("missing section: " + key)
        elif not isinstance(result[key], typ):
            errors.append("section %s should be %s" % (key, typ.__name__))
    return {"ok": not errors, "errors": errors}


def verify_result(case, result, recomputed=None):
    checks = []

    def chk(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:200]})

    chk("case_id_matches_input", result.get("case_id") == case.get("case_id"),
        "result=%r input=%r" % (result.get("case_id"), case.get("case_id")))
    src_total = len(case["sources"])
    scr = result.get("screening", {})
    counts = scr.get("counts", {})
    matrix = result.get("comparison_matrix", [])
    ok_scr = (sum(counts.values()) == src_total and len(matrix) == src_total and
              sorted(r.get("source_id", "") for r in scr.get("records", [])) ==
              sorted(s.get("source_id", "") for s in matrix))
    chk("screening_counts_reconcile", ok_scr,
        "sum=%s sources=%d matrix=%d" % (sum(counts.values()), src_total, len(matrix)))
    nov = result.get("novelty_assessment", {})
    claims = nov.get("claims", [])
    summ = nov.get("summary", {})
    ok_part = (sum(summ.values()) == len(claims) and len(claims) == len(case["claims"]) and
               all(c.get("verdict") in VERDICTS for c in claims))
    chk("claim_verdict_partition", ok_part,
        "sum=%s claims=%d input=%d" % (sum(summ.values()), len(claims), len(case["claims"])))
    bad_claims = []
    for c in claims:
        cid = c.get("claim_id", "?")
        if c.get("verdict") in ("covered", "partially_covered") and not c.get("nearest_sources"):
            bad_claims.append(cid + ":no_nearest")
        if c.get("verdict") == "not_found_in_scope" and not str(c.get("caveat", "")).strip():
            bad_claims.append(cid + ":missing_caveat")
        if c.get("verdict") == "cannot_determine" and not str(c.get("caveat", "")).strip():
            bad_claims.append(cid + ":missing_reason")
    chk("claim_verdicts_grounded_and_bounded", not bad_claims, ",".join(bad_claims[:8]))
    not_found_ids = {c.get("claim_id") for c in claims if c.get("verdict") == "not_found_in_scope"}
    unc_absence = set()
    for u in result.get("uncertainties", []):
        if u.get("code") == "SCOPE_BOUNDED_ABSENCE":
            unc_absence.update(u.get("refs", []))
    chk("absence_claims_registered_as_uncertainty", not_found_ids.issubset(unc_absence),
        "missing=" + ",".join(sorted(not_found_ids - unc_absence)))
    bad_conf = [c.get("field") for c in result.get("conflicts", [])
                if not (any(p.get("polarity") == "supports" for p in c.get("positions", [])) and
                        any(p.get("polarity") == "opposes" for p in c.get("positions", [])))]
    chk("conflicts_have_opposing_positions", not bad_conf, ",".join(map(str, bad_conf[:8])))
    bad_prem = []
    for p in result.get("feasibility", {}).get("premises", []):
        pid = p.get("premise_id", "?")
        if p.get("status") not in PREMISE_STATUSES:
            bad_prem.append(pid + ":bad_status")
        if p.get("status") == "supported_by_material" and not p.get("verified_evidence"):
            bad_prem.append(pid + ":supported_without_verified")
        if p.get("status") == "unverified" and p.get("verified_evidence"):
            bad_prem.append(pid + ":unverified_with_grounded")
    chk("premise_status_grounded", not bad_prem, ",".join(bad_prem[:8]))
    source_map = {s["id"]: s for s in case["sources"]}
    bad_q = []
    for row in result.get("evidence_matrix", []):
        sid = row.get("source_id", "")
        q = row.get("quote", "")
        st = row.get("quote_status")
        src = source_map.get(sid)
        eid = row.get("evidence_id", "?")
        if src is None:
            if st != "unknown_source":
                bad_q.append(eid + ":expected_unknown_source")
            continue
        if st == "unknown_source":
            bad_q.append(eid + ":false_unknown_source")
            continue
        hay = source_full_text(src)
        if row.get("verbatim", True) and q:
            if not hay.strip():
                expect = "no_source_text"
            elif quote_found(hay, q):
                expect = "verified"
            else:
                expect = "mismatch"
        elif q:
            expect = "not_verbatim"
        else:
            expect = "locator_only" if row.get("locator") else "no_quote"
        if st != expect:
            bad_q.append("%s:%s!=%s" % (eid, st, expect))
    chk("quote_verification_recomputed", not bad_q, ",".join(bad_q[:8]))
    cc = result.get("contract_check", {})
    chk("contract_fields_present", not cc.get("missing", []), ",".join(map(str, cc.get("missing", []))))
    chk("required_sections_present",
        all(k in result for k in ("research_question", "comparison_matrix", "evidence_matrix",
                                  "novelty_assessment", "feasibility", "conflicts", "uncertainties")),
        "")
    if recomputed is not None:
        chk("status_matches_recomputation", result.get("status") == recomputed.get("status"),
            "%r != %r" % (result.get("status"), recomputed.get("status")))

        def same(key):
            return (json.dumps(result.get(key), sort_keys=True, ensure_ascii=False) ==
                    json.dumps(recomputed.get(key), sort_keys=True, ensure_ascii=False))

        chk("conflicts_match_recomputation", same("conflicts"), "recompute conflicts from input differs")
        chk("novelty_matches_recomputation", same("novelty_assessment"), "recompute novelty from input differs")
        chk("feasibility_matches_recomputation", same("feasibility"), "recompute feasibility from input differs")
        chk("question_matches_recomputation", same("research_question"), "recompute question from input differs")
        chk("evidence_matches_recomputation", same("evidence_matrix"), "recompute evidence matrix from input differs")
        chk("summary_matches_recomputation", result.get("summary") == recomputed.get("summary"),
            "recompute summary differs")
    failed = [c["name"] for c in checks if not c["ok"]]
    return {"ok": not failed, "checks": checks, "failed": failed}


def write_json(path, obj):
    with open(path, "w", encoding="utf8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_text(path, text):
    with open(path, "w", encoding="utf8", newline="\n") as fh:
        fh.write(text)
