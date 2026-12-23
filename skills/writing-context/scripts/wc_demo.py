"""Synthetic demo: worksheet -> decisions -> result.json -> check, baselines and DOCX roundtrip."""
from __future__ import annotations
import base64
from pathlib import Path

from wc_build import build, VERDICT_KEEP, VERDICT_REVISE
from wc_check import check_result, format_findings
from wc_context import build_worksheet, format_digest
from wc_docx import build_docx_bytes, parse_docx_bytes
from wc_io import dump_json, load_json, write_text

METHOD_NAMES = {
    "all_revise": "朴素：脚本命中即判应修改（formal hit -> revise）",
    "all_keep": "朴素：一律应保留（all keep）",
    "paragraph_protect": "仅按同段保护词判保留（keyword-only）",
    "lens": "规则透镜 lens（规则输出，未经语境复核）",
    "decisions": "本 Skill 决策流程（语境复核后 decisions）",
}


def predictions(ws, decisions):
    out = {"all_revise": {}, "all_keep": {}, "paragraph_protect": {}, "lens": {}, "decisions": {}}
    for e in ws["candidates"]:
        cid = e["id"]
        out["all_revise"][cid] = VERDICT_REVISE
        out["all_keep"][cid] = VERDICT_KEEP
        strong = any(p.get("strength") == "strong" for p in e.get("protective_signals") or [])
        out["paragraph_protect"][cid] = VERDICT_KEEP if strong else VERDICT_REVISE
        out["lens"][cid] = VERDICT_KEEP if e["lens"]["suggested"] == "keep" else VERDICT_REVISE
    for d in decisions.get("decisions", []):
        cid = d.get("id")
        if cid:
            out["decisions"][cid] = d.get("verdict", "")
    return out


def evaluate(ws, labels, prediction_map):
    truth = labels.get("labels", labels)
    ids = [e["id"] for e in ws["candidates"]]
    results = []
    for key in ("all_revise", "all_keep", "paragraph_protect", "lens", "decisions"):
        pred = prediction_map.get(key, {})
        correct, wrong = 0, []
        for cid in ids:
            exp = truth.get(cid, {})
            exp_v = exp.get("verdict") if isinstance(exp, dict) else exp
            if pred.get(cid) == exp_v:
                correct += 1
            else:
                wrong.append(cid)
        results.append({"method": key, "name": METHOD_NAMES[key], "correct": correct,
                        "total": len(ids), "wrong_ids": wrong})
    return results


def docx_roundtrip(case, ws):
    raw = case.get("manuscript_paragraphs") or case.get("paragraphs") or []
    by_p = {}
    for e in ws["candidates"]:
        loc = e["locator"]
        if e["located"] and loc.get("paragraph"):
            by_p.setdefault(loc["paragraph"], []).append([loc["start_in_paragraph"], loc["end_in_paragraph"]])
    paragraphs = []
    for i, item in enumerate(raw, start=1):
        p = dict(item) if isinstance(item, dict) else {"text": item}
        p["highlights"] = by_p.get(i, [])
        paragraphs.append(p)
    data = build_docx_bytes(paragraphs)
    parsed = parse_docx_bytes(data)
    hl_texts = []
    for p in parsed:
        for s, e in p["highlights"]:
            hl_texts.append(p["text"][s:e])
    quotes = [e["quote"] for e in ws["candidates"] if e["located"]]
    matched = sum(1 for q in quotes if q in hl_texts)
    docx_case = {"case_id": ws["case_id"] + "-docx",
                 "docx_base64": base64.b64encode(data).decode("ascii"),
                 "candidates": [{"id": e["id"], "trigger": e["trigger"]} for e in ws["candidates"]],
                 "output_contract": case.get("output_contract")}
    ws2 = build_worksheet(docx_case, base_dir=None)
    agree = sum(1 for a, b in zip(ws["candidates"], ws2["candidates"])
                if a["located"] == b["located"] and a["lens"]["suggested"] == b["lens"]["suggested"])
    return {"docx_bytes": len(data), "paragraphs": len(parsed),
            "highlights_built": sum(len(p["highlights"]) for p in parsed),
            "quotes_matched": matched, "quotes_total": len(quotes),
            "docx_only_located": sum(1 for e in ws2["candidates"] if e["located"]),
            "docx_only_lens_agree": agree, "docx_only_total": len(ws2["candidates"])}


def run_demo(outdir, assets_dir):
    out = Path(outdir)
    assets = Path(assets_dir)
    case = load_json(assets / "sample_case.json")
    labels = load_json(assets / "sample_labels.json")
    decisions = load_json(assets / "sample_decisions.json")
    ws = build_worksheet(case, base_dir=assets)
    dump_json(out / "worksheet.json", ws)
    result_obj, report = build(case, decisions, worksheet=ws)
    dump_json(out / "result.json", result_obj)
    dump_json(out / "build_report.json", report)
    findings, fsum, stats = check_result(case, result_obj, worksheet=ws)
    dump_json(out / "checks.json", {"findings": findings, "summary": fsum, "stats": stats})
    evals = evaluate(ws, labels, predictions(ws, decisions))
    rt = docx_roundtrip(case, ws)
    doc = {"case_id": ws["case_id"], "note": "自造样例，不代表官方评分",
           "labels_total": len(ws["candidates"]), "methods": evals,
           "docx_roundtrip": rt, "check_summary": fsum, "worksheet_summary": ws["summary"],
           "result_status": result_obj.get("status")}
    dump_json(out / "evaluation.json", doc)
    lines = [format_digest(ws), "", "== evaluation (synthetic labels, not an official score) =="]
    for r in evals:
        lines.append("%-28s %2d/%2d wrong=%s" % (r["method"], r["correct"], r["total"],
                                                 ",".join(r["wrong_ids"]) or "-"))
    lines.append("docx roundtrip: %d bytes, %d paragraphs, highlights=%d, quotes matched=%d/%d; "
                 "docx-only located=%d/%d, lens agree=%d/%d"
                 % (rt["docx_bytes"], rt["paragraphs"], rt["highlights_built"], rt["quotes_matched"],
                    rt["quotes_total"], rt["docx_only_located"], rt["docx_only_total"],
                    rt["docx_only_lens_agree"], rt["docx_only_total"]))
    lines.append("")
    lines.append(format_findings(findings, fsum))
    lines.append("result.status = " + str(result_obj.get("status")))
    write_text(out / "demo_digest.txt", "\n".join(lines) + "\n")
    return "\n".join(lines), doc
