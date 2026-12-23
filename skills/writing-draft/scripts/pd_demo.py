"""Fictional synthetic demo: template-filling vs evidence-mapped drafting."""
from __future__ import annotations
from pathlib import Path
import pd_io
import pd_extract
import pd_check
import pd_build

NAIVE_MANUSCRIPT = """# Biochar amendment improves nitrate retention in sandy loam soil

## Abstract
Walnut-shell biochar was applied at 0%, 2%, and 5% (w/w) to sandy loam soil in a glasshouse experiment with n = 12 pots per treatment. After 14 d at 22 °C, nitrate retention reached 28.4% in the control, 42.3% at 2% biochar, and 55.6% at 5% biochar. Microbial biomass carbon rose from 112 to 190 mg/kg. The difference between the 2% and 5% treatments was highly significant (p < 0.001). These results demonstrate that walnut-shell biochar is a cost-effective strategy for reducing nitrate leaching from agricultural soils (Smith et al., 2018).

## 1. Introduction
Nitrate leaching from agricultural soils is a widespread environmental problem (Smith et al., 2018). Biochar has been proposed as a soil amendment that can retain anions and improve nutrient use efficiency [1]. However, evidence on walnut-shell biochar in sandy loam soils remains limited [2].

## 2. Materials and Methods
Synthetic sandy loam soil was amended with walnut-shell biochar at 0%, 2%, and 5% (w/w). Each treatment had three pots (n = 3), and leachate was pooled for analysis of n = 12 subsamples. Nitrate retention was measured after 14 d at 22 °C. Leachate nitrate was quantified by ion chromatography.

## 3. Results
Nitrate retention at 14 d was 41.8% under 2% biochar and 55.6% under 5% biochar, compared with 28.4% in the unamended control (p = 0.032). Leachate nitrate concentration was 18.5 mg/L in the 5% treatment and 46.2 mg/L in controls. Retention at 2% amendment was 42.3% in the plotted means.

## 4. Discussion
The higher retention in amended soils is consistent with previous reports [1, 2]. The increase in microbial biomass carbon suggests that biochar stimulated microbial immobilization, which proves that biochar causes long-term nitrate retention.

## References
[1] Smith, J., and Lee, K. (2018). Biochar for nitrate retention in agricultural soils. Nature Soil, 10(2), 1-10. DOI: 10.1234/ns.2018.001
[2] Zhang, L., and Patel, R. (2021). Biochar surface chemistry and anion retention in coarse-textured soils. Synthetic Soil Journal, 12, 101-118.
"""


def naive_result(case, text):
    abstract = ""
    if "## Abstract" in text:
        abstract = text.split("## Abstract", 1)[1].split("##", 1)[0].strip()
    return {
        "case_id": pd_io.find_case_id(case),
        "status": "complete",
        "manuscript_md": text,
        "abstract": abstract,
        "covered_sections": ["Abstract", "Introduction", "Methods", "Results", "Discussion", "References"],
        "cited_references": [
            "[1] Smith, J., and Lee, K. (2018). Biochar for nitrate retention in agricultural soils. Nature Soil, 10(2), 1-10. DOI: 10.1234/ns.2018.001",
            "[2] Zhang, L., and Patel, R. (2021). Biochar surface chemistry and anion retention in coarse-textured soils. Synthetic Soil Journal, 12, 101-118.",
        ],
        "fact_source_map": {},
        "open_questions": [],
    }


METRIC_KEYS = [
    "status_claimed", "contract_fields_present", "contract_fields_non_empty",
    "unsourced_numbers", "unit_mismatches", "abstract_numbers_unsupported",
    "sample_size_variants", "missing_required_sections",
    "unresolved_or_unmatched_citations", "evidence_markers_unresolved",
    "claim_number_mismatches", "material_conflicts_in_materials",
    "material_conflicts_surfaced_in_gaps", "gap_markers_in_manuscript",
    "factual_sentences", "factual_sentences_traced", "traceability_ratio",
]


def _claims_from(parsed, evidence_map):
    lookup = {}
    for cl in pd_check.normalize_claims(evidence_map):
        lookup[(cl["section"], cl["claim"].strip())] = cl
    claims = []
    for sec in parsed["sections"]:
        if "references" in (sec.get("canonical") or []):
            continue
        heading = sec.get("heading") or ""
        text = sec.get("text") or ""
        for a, b in pd_extract.split_sentences(text):
            sent = text[a:b].strip()
            if not sent:
                continue
            hit = lookup.get((heading, sent))
            claims.append({"section": heading, "claim": sent,
                           "evidence": list(hit["evidence"]) if hit else [],
                           "citations": list(hit["citations"]) if hit else []})
    return claims


def evaluate(case, cards_obj, result, text, cite_style="numeric"):
    parsed = pd_io.parse_markdown_sections(text)
    claims = _claims_from(parsed, result.get("evidence_map") if isinstance(result.get("evidence_map"), list) else [])
    checks_meta = result.get("checks") if isinstance(result.get("checks"), dict) else {}
    required = checks_meta.get("required_sections")
    if not isinstance(required, list) or not required:
        required = pd_io.detect_required_sections(pd_io.collect_task_text(case))
    cited = []
    for cl in pd_check.normalize_claims(claims):
        for key in cl["citations"]:
            if key not in cited:
                cited.append(key)
    gaps = result.get("gaps") if isinstance(result.get("gaps"), list) else []
    report = pd_check.run_all(cards_obj, parsed["sections"], claims, required,
                              cite_style=cite_style, cited_keys=cited, gaps=gaps)
    codes = report["summary"]["counts_by_code"]
    conflicts = (cards_obj.get("summary") or {}).get("material_conflicts") or []
    surfaced = sum(1 for g in gaps if isinstance(g, dict) and g.get("origin") == "material_conflict")
    fields, _src = pd_io.resolve_contract(case, pd_io.gather_task_text(case, None))
    present, filled = 0, 0
    for fld in fields:
        if pd_io.has_path(result, fld["field"]):
            present += 1
            val = pd_io.get_path(result, fld["field"])
            if val not in (None, "", [], {}):
                filled += 1
    trace = report["traceability"]
    return {
        "status_claimed": result.get("status"),
        "unsourced_numbers": codes.get("UNSOURCED_NUMBER", 0),
        "unit_mismatches": codes.get("UNIT_MISMATCH", 0),
        "missing_required_sections": len(report["missing_sections"]),
        "abstract_numbers_unsupported": codes.get("ABSTRACT_NUMBER_UNSUPPORTED", 0),
        "sample_size_variants": codes.get("SAMPLE_SIZE_VARIANTS", 0),
        "unresolved_or_unmatched_citations": (
            codes.get("CITATION_UNRESOLVED", 0)
            + codes.get("CITATION_TEXT_UNMATCHED", 0)
            + codes.get("CITATION_INDEX_OUT_OF_RANGE", 0)),
        "evidence_markers_unresolved": codes.get("EVIDENCE_UNRESOLVED", 0),
        "claim_number_mismatches": codes.get("CLAIM_EVIDENCE_MISMATCH", 0),
        "material_conflicts_in_materials": len(conflicts),
        "material_conflicts_surfaced_in_gaps": surfaced,
        "gap_markers_in_manuscript": text.count("[GAP:"),
        "factual_sentences": trace["factual_sentences"],
        "factual_sentences_traced": trace["factual_traced"],
        "traceability_ratio": trace["ratio"],
        "contract_fields_present": "%d/%d" % (present, len(fields)),
        "contract_fields_non_empty": "%d/%d" % (filled, len(fields)),
        "findings_by_code": codes,
    }


def _vals(text):
    return [(t["value"], t["unit"], t["kind"]) for t in pd_extract.extract_numbers(text)]


def _has(vals, value, unit=None, kind=None):
    for v, u, k in vals:
        if v == value and (unit is None or u == unit) and (kind is None or k == kind):
            return True
    return False


def run_conformance():
    """Self-checks for tricky number/unit/reference/contract patterns (all fictional)."""
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "passed": bool(ok), "detail": str(detail)[:120]})

    v = _vals("The dose was 1.2 x 10^3 mg/L.")
    add("scientific_caret", _has(v, "1200", "mg/L"), v)
    v = _vals("Biomass reached 4.2 × 10⁴ CFU/mL.")
    add("scientific_superscript", _has(v, "42000", "CFU/mL"), v)
    v = _vals("Concentration was 2.5e-3 mol/L.")
    add("scientific_e", _has(v, "0.0025", "mol/L"), v)
    v = _vals("Retention was 10-20%.")
    add("range_hyphen_percent", _has(v, "10", "%") and _has(v, "20", "%"), v)
    v = _vals("The dose was 5 to 10 mg/kg.")
    add("range_word_to", _has(v, "5", "mg/kg") and _has(v, "10", "mg/kg"), v)
    v = _vals("Nitrate was 10 mg kg-1.")
    add("compound_unit", bool(v) and pd_extract.norm_unit(v[0][1]) == "mg/kg", v)
    v = _vals("Yield was 15％.")
    add("fullwidth_percent", _has(v, "15", "%"), v)
    v = _vals("Yield was 41,8%.")
    add("comma_decimal", _has(v, "41.8", "%"), v)
    v = _vals("The sample weighed 1,250 mg.")
    add("thousands_separator", _has(v, "1250", "mg"), v)
    v = _vals("Nitrate was 46.2 mg/L (SD 4.7).")
    add("sd_prefix", _has(v, "46.2", "mg/L") and _has(v, "4.7", "sd", "stat"), v)
    sents = pd_extract.split_sentences("Smith et al. reported 40% retention. Fig. 1 shows the trend.")
    add("sentence_abbrev_guard", len(sents) == 2 and "Fig. 1" in
        "Smith et al. reported 40% retention. Fig. 1 shows the trend."[sents[1][0]:sents[1][1]], sents)
    sents = pd_extract.split_sentences("Retention was 41.8% (n = 3). The next value was 55.6%.")
    add("sentence_decimal_no_split", len(sents) == 2, sents)
    req = pd_io.detect_required_sections("请撰写 Abstract、Methods、Results 与 讨论，并附参考文献")
    add("sections_bilingual_cues",
        all(k in req for k in ("abstract", "methods", "results", "discussion", "references")), req)
    req2 = pd_io.detect_required_sections("This helper improves the method for writing papers.")
    add("sections_no_false_positive", "methods" not in req2 and "results" not in req2, req2)
    ref = pd_extract.parse_ref_string(
        "Smith, J., and Lee, K. (2018). Biochar for nitrate retention. Nature Soil, 10(2), 1-10. "
        "https://doi.org/10.1234/ns.2018.001")
    add("reference_string_parse",
        ref.get("year") == "2018" and ref.get("journal") == "Nature Soil" and
        ref.get("volume") == "10" and ref.get("pages") == "1-10" and
        ref.get("doi") == "10.1234/ns.2018.001", ref)
    flds = pd_io.parse_contract({"fields": {"draft": "markdown draft", "notes": "optional notes"}})
    add("contract_wrapper_unwrap",
        [f["field"] for f in flds] == ["draft", "notes"] and
        flds[0]["required"] and not flds[1]["required"], flds)
    add("case_id_nested_meta", pd_io.find_case_id({"meta": {"task_id": "t-9"}}) == "t-9")
    add("gap_marker_optional_colon",
        bool(pd_build.GAP_MARK_RE.search("[[GAP]]")) and
        pd_build.GAP_MARK_RE.search("[[GAP missing n]]").group(1) == "missing n")
    add("evidence_shorthand",
        pd_build.canonical_ev_id("E9") == "E009" and pd_build.canonical_ev_id("E1234") == "E1234")
    cons = pd_io.detect_constraints(
        "Write in English with numbered citations. Abstract must be 150 words or fewer. "
        "The manuscript should be 2000-3000 words.")
    add("constraints_detection",
        cons.get("abstract_word_limit") == 150 and cons.get("min_words") == 2000
        and cons.get("max_words") == 3000 and cons.get("cite_style") == "numeric"
        and cons.get("language") == "en", cons)
    nf = pd_io.parse_contract({"output_contract": {"type": "object",
        "properties": {"result": {"type": "object", "properties": {
            "manuscript": {"type": "string"}, "notes": {"type": "array"}}},
            "case_id": {"type": "string"}}, "required": ["result", "case_id"]}})
    add("contract_nested_flatten",
        sorted(f["field"] for f in nf) == ["case_id", "result", "result.manuscript", "result.notes"],
        [f["field"] for f in nf])
    tf = pd_io.parse_contract_from_text(
        "Output fields:\n\n| Field | Description |\n| --- | --- |\n| manuscript | full draft |\n"
        "| citations | list of refs |\n")
    add("contract_markdown_table",
        sorted(f["field"] for f in tf) == ["citations", "manuscript"],
        [f["field"] for f in tf])
    add("count_words_mixed",
        pd_io.count_words("Draft text [GAP: pending] with 12 numbers.") == 5 and
        pd_io.count_words("\u8349\u7a3f\u6587\u672c with two words") == 7,
        pd_io.count_words("Draft text [GAP: pending] with 12 numbers."))
    caps = pd_check.check_captions([
        {"heading": "Results", "canonical": ["results"],
         "text": "Figure 1. Caption one.\nFigure 2. Caption two.\nSee Figure 1 and Figure 3."}])
    cap_codes = sorted(set(f["code"] for f in caps))
    add("caption_checks",
        "CAPTION_UNCITED" in cap_codes and "CAPTION_UNDEFINED" in cap_codes
        and "CAPTION_SEQUENCE_GAP" not in cap_codes, cap_codes)
    hs = pd_check.check_heading_structure([
        {"heading": "Results", "canonical": ["results"], "text": "Text."},
        {"heading": "Methods", "canonical": ["methods"], "text": ""},
        {"heading": "Results", "canonical": ["results"], "text": "More."}])
    hcodes = sorted(set(f["code"] for f in hs))
    add("heading_structure_checks",
        "EMPTY_SECTION" in hcodes and "DUPLICATE_SECTION" in hcodes and "SECTION_ORDER" in hcodes,
        hcodes)
    wl = pd_check.check_word_limits([
        {"heading": "Abstract", "canonical": ["abstract"], "text": " ".join(["word"] * 30)},
        {"heading": "Body", "canonical": ["methods"], "text": " ".join(["word"] * 60)}],
        {"abstract_word_limit": 20, "max_words": 70})
    add("word_limit_checks", any(f["code"] == "WORD_LIMIT_EXCEEDED" for f in wl),
        sorted(set(f["code"] for f in wl)))
    tl = pd_check.check_terminology([
        {"heading": "Body", "canonical": ["results"], "text": "Nitrate loss fell. nitrate loss stayed low."}],
        {"nitrate loss": ["nitrate loss"]})
    add("terminology_checks", len(tl) == 0, tl)
    tl2 = pd_check.check_terminology([
        {"heading": "Body", "canonical": ["results"], "text": "Nitrate loss fell. N-loss stayed low."}],
        {"nitrate loss": ["N-loss"]})
    add("terminology_variant_detected", any(f["code"] == "TERM_INCONSISTENT" for f in tl2), tl2)
    dt = pd_build.diff_texts("Alpha one. Beta two.\n", "Alpha one. Gamma three.\nDelta four.\n")
    add("diff_tracking",
        dt["summary"] == {"added": 1, "removed": 0, "changed": 1, "unchanged": 1}, dt["summary"])
    failed = [c["name"] for c in checks if not c["passed"]]
    return {"passed": len(checks) - len(failed), "total": len(checks),
            "failed": failed, "checks": checks}


def render_summary(report):
    p = report["evidence_mapped_pipeline"]
    n = report["naive_template_fill"]
    a = report.get("auto_draft_scaffold") or {}
    lines = [
        "# Fictional synthetic demo report",
        "",
        "All study data, references and DOIs below are invented for self-testing.",
        "The baseline column simulates a template-filling answer with typical drift errors.",
        "The auto-draft scaffold column is the deterministic evidence-card baseline (a starting "
        "point for refinement, not finished prose).",
        "",
        "| metric | naive template fill | evidence-mapped pipeline | auto-draft scaffold |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in METRIC_KEYS:
        lines.append("| %s | %s | %s | %s |" % (key, n[key], p[key], a.get(key, "-")))
    conf = report.get("conformance_checks") or {}
    if conf:
        lines += ["", "## Conformance checks", "",
                  "passed: %d/%d (synthetic trap strings for numbers, units, sentences, "
                  "sections, references, contract parsing)" % (conf["passed"], conf["total"])]
        if conf.get("failed"):
            lines.append("failed: " + ", ".join(conf["failed"]))
    return "\n".join(lines) + "\n"


def format_report(report):
    p = report["evidence_mapped_pipeline"]
    n = report["naive_template_fill"]
    card = report["cards_summary"]
    lines = ["fictional demo: cards=%d numbers=%d references=%d conflicts=%d" % (
        card["cards"], card["numbers"], card["references"], len(card["material_conflicts"]))]
    auto = report.get("auto_draft_scaffold")
    for key in METRIC_KEYS:
        extra = (" auto=%s" % auto[key]) if auto else ""
        lines.append("%-40s naive=%-8s pipeline=%s%s" % (key, n[key], p[key], extra))
    conf = report.get("conformance_checks")
    if conf:
        lines.append("conformance checks passed: %d/%d%s" % (
            conf["passed"], conf["total"],
            (" failed=" + ",".join(conf["failed"])) if conf["failed"] else ""))
    return "\n".join(lines)


def run_demo(outdir, assets=None):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    assets_dir = Path(assets) if assets else Path(__file__).resolve().parent.parent / "assets"
    case = pd_io.load_json(assets_dir / "sample_case.json")
    draft = pd_io.read_text(assets_dir / "sample_draft.md")
    notes = pd_io.load_json(assets_dir / "sample_notes.json")
    cards_obj = pd_extract.build_cards(case, input_dir=None)
    pd_io.dump_json(out / "cards.json", cards_obj)
    pd_io.write_text(out / "draft_used.md", draft)
    pd_io.dump_json(out / "notes_used.json", notes)
    task_text = pd_io.gather_task_text(case, assets_dir / "sample_case.json")
    comp = pd_build.compile_draft(case, cards_obj, draft, notes, draft_name="sample_draft.md",
                                  task_text=task_text)
    pd_build.write_outputs(out / "pipeline", comp)
    auto_text = pd_build.compose_auto_draft(case, cards_obj, notes, task_text=task_text)
    pd_io.write_text(out / "auto" / "draft.md", auto_text)
    auto_comp = pd_build.compile_draft(case, cards_obj, auto_text, notes, draft_name="auto_draft.md",
                                       task_text=task_text)
    pd_build.write_outputs(out / "auto" / "pipeline", auto_comp)
    naive_text = NAIVE_MANUSCRIPT
    naive_res = naive_result(case, naive_text)
    pd_io.write_text(out / "naive" / "manuscript.md", naive_text)
    pd_io.dump_json(out / "naive" / "result.json", naive_res)
    naive_metrics = evaluate(case, cards_obj, naive_res, naive_text)
    pipe_metrics = evaluate(case, cards_obj, comp["result"], comp["manuscript_text"])
    auto_metrics = evaluate(case, cards_obj, auto_comp["result"], auto_comp["manuscript_text"])
    report = {
        "note": "All case data are fictional and written for self-testing; not an official benchmark.",
        "cards_summary": cards_obj["summary"],
        "naive_template_fill": naive_metrics,
        "evidence_mapped_pipeline": pipe_metrics,
        "auto_draft_scaffold": auto_metrics,
        "conformance_checks": run_conformance(),
    }
    pd_io.dump_json(out / "demo_report.json", report)
    pd_io.write_text(out / "summary.md", render_summary(report))
    return report
