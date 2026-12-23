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
    fields = pd_io.contract_fields(case)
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


def render_summary(report):
    p = report["evidence_mapped_pipeline"]
    n = report["naive_template_fill"]
    lines = [
        "# Fictional synthetic demo report",
        "",
        "All study data, references and DOIs below are invented for self-testing.",
        "The baseline column simulates a template-filling answer with typical drift errors.",
        "",
        "| metric | naive template fill | evidence-mapped pipeline |",
        "| --- | ---: | ---: |",
    ]
    for key in METRIC_KEYS:
        lines.append("| %s | %s | %s |" % (key, n[key], p[key]))
    return "\n".join(lines) + "\n"


def format_report(report):
    p = report["evidence_mapped_pipeline"]
    n = report["naive_template_fill"]
    card = report["cards_summary"]
    lines = ["fictional demo: cards=%d numbers=%d references=%d conflicts=%d" % (
        card["cards"], card["numbers"], card["references"], len(card["material_conflicts"]))]
    for key in METRIC_KEYS:
        lines.append("%-40s naive=%-8s pipeline=%s" % (key, n[key], p[key]))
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
    comp = pd_build.compile_draft(case, cards_obj, draft, notes, draft_name="sample_draft.md")
    pd_build.write_outputs(out / "pipeline", comp)
    naive_text = NAIVE_MANUSCRIPT
    naive_res = naive_result(case, naive_text)
    pd_io.write_text(out / "naive" / "manuscript.md", naive_text)
    pd_io.dump_json(out / "naive" / "result.json", naive_res)
    naive_metrics = evaluate(case, cards_obj, naive_res, naive_text)
    pipe_metrics = evaluate(case, cards_obj, comp["result"], comp["manuscript_text"])
    report = {
        "note": "All case data are fictional and written for self-testing; not an official benchmark.",
        "cards_summary": cards_obj["summary"],
        "naive_template_fill": naive_metrics,
        "evidence_mapped_pipeline": pipe_metrics,
    }
    pd_io.dump_json(out / "demo_report.json", report)
    pd_io.write_text(out / "summary.md", render_summary(report))
    return report
