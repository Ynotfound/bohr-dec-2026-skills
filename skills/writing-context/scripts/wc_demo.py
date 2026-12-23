'''Synthetic demo: auto-derived result.json, baselines/metrics over fictional cases, DOCX roundtrip.'''
from __future__ import annotations
import base64
from pathlib import Path

from wc_auto import auto_decisions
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
    "auto": "自动语境引擎 wc_auto（规则推导，无需手写 decisions）",
    "decisions": "本 Skill 决策流程（语境复核后 decisions）",
}
METHOD_KEYS = ("all_revise", "all_keep", "paragraph_protect", "lens", "auto", "decisions")
CASES = [
    ("S01", "sample_case.json", "sample_labels.json"),
    ("S02", "sample_ecology_case.json", "sample_ecology_labels.json"),
    ("S03", "sample_sociology_case.json", "sample_sociology_labels.json"),
    ("S04", "sample_english_case.json", "sample_english_labels.json"),
]


def predictions(ws, decisions, auto=None):
    out = {k: {} for k in METHOD_KEYS}
    for e in ws["candidates"]:
        cid = e["id"]
        out["all_revise"][cid] = VERDICT_REVISE
        out["all_keep"][cid] = VERDICT_KEEP
        strong = any(p.get("strength") == "strong" for p in e.get("protective_signals") or [])
        out["paragraph_protect"][cid] = VERDICT_KEEP if strong else VERDICT_REVISE
        out["lens"][cid] = VERDICT_KEEP if e["lens"]["suggested"] == "keep" else VERDICT_REVISE
    for d in (auto or {}).get("decisions", []):
        if d.get("id"):
            out["auto"][d["id"]] = d.get("verdict", "")
    for d in (decisions or {}).get("decisions", []):
        if d.get("id"):
            out["decisions"][d["id"]] = d.get("verdict", "")
    return out


def _truth_of(labels):
    return labels.get("labels", labels)


def _exp_verdict(truth, cid):
    exp = truth.get(cid, {})
    return exp.get("verdict") if isinstance(exp, dict) else exp


def _metrics(ws, truth, pred):
    tp = fp = fn = tn = 0
    prot_total = prot_wrong = 0
    wrong = []
    for e in ws["candidates"]:
        cid = e["id"]
        exp_v = _exp_verdict(truth, cid)
        p = pred.get(cid)
        if p != exp_v:
            wrong.append(cid)
        if p == VERDICT_REVISE and exp_v == VERDICT_REVISE:
            tp += 1
        elif p == VERDICT_REVISE:
            fp += 1
        elif exp_v == VERDICT_REVISE:
            fn += 1
        else:
            tn += 1
        strong = any(x.get("strength") == "strong" and x.get("relation") == "overlaps_span"
                     for x in e.get("protective_signals") or [])
        if strong:
            prot_total += 1
            if p == VERDICT_REVISE and exp_v != VERDICT_REVISE:
                prot_wrong += 1
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(prec, 4),
            "recall": round(rec, 4), "f1": round(f1, 4), "wrong_ids": wrong,
            "protected_total": prot_total, "protected_false_revise": prot_wrong}


def evaluate(ws, labels, prediction_map, methods=None):
    truth = _truth_of(labels)
    ids = [e["id"] for e in ws["candidates"]]
    results = []
    for key in (methods or METHOD_KEYS):
        pred = prediction_map.get(key, {})
        m = _metrics(ws, truth, pred)
        results.append({"method": key, "name": METHOD_NAMES[key],
                        "correct": len(ids) - len(m["wrong_ids"]), "total": len(ids),
                        "wrong_ids": m["wrong_ids"], "precision": m["precision"],
                        "recall": m["recall"], "f1": m["f1"],
                        "protected_total": m["protected_total"],
                        "protected_false_revise": m["protected_false_revise"]})
    return results


def evaluate_cases(cases, base_dir):
    per_case, agg = [], {}
    for _slug, cfile, lfile in cases:
        case = load_json(Path(base_dir) / cfile)
        labels = load_json(Path(base_dir) / lfile)
        ws = build_worksheet(case, base_dir=Path(base_dir))
        auto = auto_decisions(ws)
        preds = predictions(ws, {"decisions": []}, auto)
        truth = _truth_of(labels)
        methods = {}
        for key in ("all_revise", "all_keep", "paragraph_protect", "lens", "auto"):
            m = _metrics(ws, truth, preds[key])
            methods[key] = {"correct": len(ws["candidates"]) - len(m["wrong_ids"]),
                            "total": len(ws["candidates"]), **m}
            a = agg.setdefault(key, {"correct": 0, "total": 0, "tp": 0, "fp": 0, "fn": 0, "tn": 0,
                                     "protected_total": 0, "protected_false_revise": 0, "wrong_ids": []})
            a["correct"] += len(ws["candidates"]) - len(m["wrong_ids"])
            a["total"] += len(ws["candidates"])
            for k in ("tp", "fp", "fn", "tn", "protected_total", "protected_false_revise"):
                a[k] += m[k]
            a["wrong_ids"].extend(m["wrong_ids"])
        gold_revise = sum(1 for e in ws["candidates"] if _exp_verdict(truth, e["id"]) == VERDICT_REVISE)
        per_case.append({"case_id": ws["case_id"], "file": cfile, "total": len(ws["candidates"]),
                         "gold_revise": gold_revise,
                         "auto_review_flags": sum(1 for d in auto["decisions"] if d.get("review")),
                         "methods": methods})
    for key, a in agg.items():
        tp, fp, fn = a["tp"], a["fp"], a["fn"]
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        a["accuracy"] = round(a["correct"] / a["total"], 4) if a["total"] else 0.0
        a["precision"] = round(prec, 4)
        a["recall"] = round(rec, 4)
        a["f1"] = round(2 * prec * rec / (prec + rec), 4) if (prec + rec) else 0.0
    return per_case, agg


def _docx_with_highlights(case, ws):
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
    return build_docx_bytes(paragraphs)


def docx_roundtrip(case, ws):
    data = _docx_with_highlights(case, ws)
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


def highlight_only_check(case, ws, labels, base_dir):
    data = _docx_with_highlights(case, ws)
    hcase = {"case_id": ws["case_id"] + "-hl",
             "docx_base64": base64.b64encode(data).decode("ascii"),
             "notes": case.get("notes"), "edit_scope": case.get("edit_scope"),
             "locked": case.get("locked")}
    hws = build_worksheet(hcase, base_dir=base_dir)
    auto = auto_decisions(hws)
    truth = _truth_of(labels)
    ids = [e["id"] for e in ws["candidates"]]
    expected = [_exp_verdict(truth, cid) for cid in ids]
    got = [d["verdict"] for d in auto["decisions"]]
    res, _rep = build(hcase, auto, worksheet=hws, base_dir=base_dir)
    _f, fsum, _s = check_result(hcase, res, worksheet=hws, base_dir=base_dir)
    return {"docx_bytes": len(data), "candidates_from_highlights": len(hws["candidates"]),
            "located": sum(1 for e in hws["candidates"] if e["located"]),
            "auto_correct": sum(1 for a, b in zip(got, expected) if a == b),
            "total": len(ids), "check_high": fsum.get("high", 0),
            "candidate_source": hws.get("candidate_source"),
            "first_ids": [e["id"] for e in hws["candidates"][:3]]}


def run_demo(outdir, assets_dir):
    out = Path(outdir)
    assets = Path(assets_dir)
    case = load_json(assets / "sample_case.json")
    labels = load_json(assets / "sample_labels.json")
    decisions = load_json(assets / "sample_decisions.json")
    ws = build_worksheet(case, base_dir=assets)
    dump_json(out / "worksheet.json", ws)
    auto = auto_decisions(ws)
    dump_json(out / "auto_decisions.json", auto)
    result_obj, report = build(case, auto, worksheet=ws, base_dir=assets)
    dump_json(out / "result.json", result_obj)
    dump_json(out / "build_report.json", report)
    findings, fsum, stats = check_result(case, result_obj, worksheet=ws, base_dir=assets)
    dump_json(out / "checks.json", {"findings": findings, "summary": fsum, "stats": stats})
    evals = evaluate(ws, labels, predictions(ws, decisions, auto))
    rt = docx_roundtrip(case, ws)
    hl = highlight_only_check(case, ws, labels, assets)
    cases_eval, aggregate = evaluate_cases(CASES, assets)
    doc = {"case_id": ws["case_id"], "note": "自造样例，不代表官方评分",
           "labels_total": len(ws["candidates"]), "methods": evals,
           "cases": cases_eval, "aggregate": aggregate,
           "docx_roundtrip": rt, "highlight_only": hl, "check_summary": fsum,
           "worksheet_summary": ws["summary"], "result_status": result_obj.get("status"),
           "result_source": "result.json built from wc_auto decisions derived from the worksheet"}
    dump_json(out / "evaluation.json", doc)
    lines = [format_digest(ws), "", "== evaluation (synthetic labels, not an official score) =="]
    for r in evals:
        lines.append("%-22s %2d/%2d precision=%.3f recall=%.3f f1=%.3f wrong=%s"
                     % (r["method"], r["correct"], r["total"], r["precision"], r["recall"], r["f1"],
                        ",".join(r["wrong_ids"]) or "-"))
    lines.append("")
    lines.append("== multi-case aggregate (synthetic) ==")
    for key in ("all_revise", "all_keep", "paragraph_protect", "lens", "auto"):
        a = aggregate[key]
        lines.append("%-18s %3d/%3d accuracy=%.3f precision=%.3f recall=%.3f f1=%.3f protected_false_revise=%d/%d"
                     % (key, a["correct"], a["total"], a["accuracy"], a["precision"], a["recall"], a["f1"],
                        a["protected_false_revise"], a["protected_total"]))
    lines.append("docx roundtrip: %d bytes, %d paragraphs, highlights=%d, quotes matched=%d/%d; "
                 "docx-only located=%d/%d, lens agree=%d/%d"
                 % (rt["docx_bytes"], rt["paragraphs"], rt["highlights_built"], rt["quotes_matched"],
                    rt["quotes_total"], rt["docx_only_located"], rt["docx_only_total"],
                    rt["docx_only_lens_agree"], rt["docx_only_total"]))
    lines.append("highlight-only docx (no candidate list): source=%s candidates=%d located=%d auto=%d/%d check_high=%d"
                 % (hl["candidate_source"], hl["candidates_from_highlights"], hl["located"],
                    hl["auto_correct"], hl["total"], hl["check_high"]))
    lines.append("")
    lines.append(format_findings(findings, fsum))
    lines.append("result.status = " + str(result_obj.get("status")))
    write_text(out / "demo_digest.txt", "\n".join(lines) + "\n")
    return "\n".join(lines), doc
