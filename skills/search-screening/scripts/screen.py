"""CLI for the search-screening skill: inspect / run / verify / demo / evaluate.

Python 3.10+, standard library only, offline and deterministic.
Usage:
  python3 -B scripts/screen.py inspect <case.json> [--task-md task.md]
  python3 -B scripts/screen.py run <case.json> <out.json|outdir> [--top-k N] [--task-md task.md]
  python3 -B scripts/screen.py verify <case.json> <result.json> [--task-md task.md]
  python3 -B scripts/screen.py demo <outdir>
  python3 -B scripts/screen.py evaluate <result.json> <gold.json>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ss_core as core  # noqa: E402
import ss_verify as verify_mod  # noqa: E402

SKILL_DIR = HERE.parent


def dump_json(obj, path):
    p = Path(path)
    if p.exists() and p.is_dir():
        p = p / "result.json"
    elif str(path).endswith(("/", "\\")) or not str(path).lower().endswith(".json"):
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        p = p / "result.json"
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False)
    p.write_text(text + "\n", encoding="utf-8", newline="\n")
    return p


def load_case_file(path, task_md=None):
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError("input file not found: %s" % path)
    raw_bytes = p.read_bytes()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("input is not valid UTF-8 (%s); convert to UTF-8 JSON first" % exc)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("input is not valid JSON: line %d column %d: %s" % (exc.lineno, exc.colno, exc.msg))
    if isinstance(data, list):
        data = {"candidates": data, "case_id": p.stem}
    if not isinstance(data, dict):
        raise ValueError("top-level JSON must be an object or a candidate list")
    if task_md is not None:
        tp = Path(task_md)
        if not tp.is_file():
            raise FileNotFoundError("task file not found: %s" % task_md)
        try:
            text_md = tp.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError("task markdown is not readable UTF-8: %s" % exc)
        if text_md.strip():
            data["_external_task_text"] = text_md
    else:
        sibling = p.parent / "task.md"
        if sibling.is_file() and not isinstance(data.get("_external_task_text"), str):
            try:
                text_md = sibling.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                text_md = ""
            if text_md.strip():
                data["_external_task_text"] = text_md
    return data, raw_bytes, p


def error_result(case_path, message):
    """Honest minimal result written when the input cannot be read or parsed."""
    return {
        "schema_version": "1.0",
        "skill": "search-screening",
        "skill_version": core.VERSION,
        "case_id": Path(str(case_path)).stem or "unknown",
        "status": "error",
        "status_detail": "输入文件无法读取或解析：%s；未生成筛选结果，未补造文献。" % message,
        "error": message,
        "research_question": "",
        "ranking": [],
        "screened_records": [],
        "pending": [],
        "excluded": [],
        "merged_duplicates": [],
        "top_k": 0,
        "top_k_ids": [],
        "top_k_entries": [],
        "queries": [],
        "summary": {
            "input_records": 0, "unique_records": 0, "merged_duplicates": 0, "kept": 0,
            "core": 0, "method": 0, "background": 0, "pending": 0, "excluded": 0,
            "version_groups": 0, "conflicts": 0, "missing_abstract": 0, "missing_year": 0,
            "preprint_records": 0, "linked_report_groups": 0,
        },
        "limitations": ["输入文件不可读或不是有效的 UTF-8 JSON，未执行任何筛选；需修正输入后重新运行。"],
        "data_access": {
            "mode": "offline_snapshot", "network_used": False, "credentials_required": False,
            "note": "输入解析失败，未读取或处理任何候选记录，也未访问网络。",
        },
        "uncertainty": {
            "level": "unknown",
            "items": [{"record_id": None, "level": "high", "issue": "input_error", "detail": message}],
            "handling": "输入解析失败，未做任何筛选或补造；修正输入后重新运行即可。",
        },
        "criteria_interpretation": {
            "research_question": "", "research_question_source": None, "criteria_keys": {},
            "criteria_missing": True,
            "time_range": {"start": None, "end": None, "sources": []},
            "groups_present": {"topic": False, "population": False, "design": False},
            "term_counts": {"topic": 0, "population": 0, "design": 0},
            "topic_terms": [], "population_terms": [], "design_terms": [], "exclusion_clauses": [],
            "label_rules": "core/method/background -> keep; pending -> human review; excluded -> exclude; duplicate -> merged",
            "question_asks_review": False,
        },
        "input": {"path": None, "filename": None, "sha256": None, "candidate_count": 0,
                  "candidate_container": None, "top_k_source": None, "top_k": 0},
        "sources": [],
        "change_records": [{"seq": 1, "type": "input_error", "target": "result.json",
                            "detail": message}],
        "duplicates": {"policy": "输入解析失败，未执行去重。", "groups": []},
        "conflicts": {"policy": "输入解析失败，未校验标注冲突。", "items": []},
        "linked_reports": [],
        "handoff": {"human_review_ids": [], "review_queue": [], "k": 0, "tie_policy": ""},
        "unmatched_annotations": [],
        "violations": [],
        "evidence_log": {
            "query": "", "query_inputs": [], "criteria_sources": {},
            "time_range": {"start": None, "end": None},
            "steps": [{"step": 1, "action": "input_error", "detail": message}],
            "ruleset": "references/rules.md; references/contract.md",
            "tool": "scripts/screen.py (%s)" % core.VERSION, "deterministic": True,
        },
        "output_contract_check": {
            "contract_key": None, "spec_found": False, "required_fields": [],
            "aliased_fields": [], "missing_from_result": [], "nested_checks": {},
            "note": "输入解析失败，未执行输出契约检查；错误原因见 error 字段。",
        },
        "warnings": [message],
        "pipeline_completed": False,
    }


def cmd_inspect(args):
    case, raw_bytes, path = load_case_file(args.case, task_md=getattr(args, "task_md", None))
    case_id = core.result_of_case_input(case, path)
    terms = core.build_terms(case)
    records, meta = core.normalize_candidates(case)
    annotations, unmatched = core.collect_annotations(case, records)
    query_inputs = core.collect_query_inputs(case, records)
    k, k_source = core.extract_top_k(case)
    contract = core.extract_contract(case)
    field_counts = {}
    for rec in records:
        for f in ("title", "abstract", "year", "venue", "doi", "authors", "type", "keywords"):
            if rec.get(f) not in (None, "", []):
                field_counts[f] = field_counts.get(f, 0) + 1
    record_keys = {}
    for rec in records:
        for key in rec.get("raw_keys", []):
            record_keys[key] = record_keys.get(key, 0) + 1
    out = {
        "case_id": case_id,
        "input_filename": path.name,
        "input_bytes": len(raw_bytes),
        "input_sha256": core.sha256_text(raw_bytes.decode("utf-8-sig")),
        "candidate_container": meta.get("container_key"),
        "candidate_count": len(records),
        "candidate_key_frequencies": dict(sorted(record_keys.items())),
        "field_coverage": dict(sorted(field_counts.items())),
        "research_question": terms["question"],
        "question_source": terms["question_source"],
        "criteria": {
            "keys": terms["criteria_keys"],
            "time_range": {"start": terms["time_range"][0], "end": terms["time_range"][1],
                           "sources": terms["time_sources"]},
            "include_clauses": [c["text"] for c in terms["include_clauses"]],
            "exclude_clauses": [c["text"] for c in terms["exclude_clauses_raw"]],
            "groups_present": {g: len(terms["terms"][g]) > 0 for g in ("topic", "population", "design")},
            "term_counts": {g: len(terms["terms"][g]) for g in ("topic", "population", "design")},
            "exclusion_clause_terms": [c["text"] for c in terms["exclude_clauses"]],
            "criteria_missing": bool(terms.get("no_criteria")),
        },
        "query_inputs": {"count": len(query_inputs), "queries": [q["query"] for q in query_inputs[:10]]},
        "top_k": {"k": k, "source": k_source},
        "annotations": {
            "matched_records": len(annotations),
            "entries": sum(len(v) for v in annotations.values()),
            "unmatched": len(unmatched),
        },
        "output_contract": {
            "found": contract["spec_found"],
            "key": contract["key"],
            "required_fields": contract["required_fields"],
            "nested_sections": sorted(contract["nested"].keys()),
        },
        "warnings": meta.get("warnings", []) + (
            ["no candidates found; check candidate container key"] if not records else []),
        "available_commands": [
            "run <case.json> /app/output/result.json",
            "verify <case.json> <result.json>",
            "demo /tmp/ss-demo",
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    try:
        case, raw_bytes, path = load_case_file(args.case, task_md=getattr(args, "task_md", None))
    except (FileNotFoundError, ValueError, OSError) as exc:
        msg = str(exc)
        try:
            dump_json(error_result(args.case, msg), args.out)
        except OSError:
            pass
        print(json.dumps({"ok": False, "error": msg, "status": "error"}, ensure_ascii=False))
        return 2
    try:
        result = core.run_pipeline(case, case_path=path.name, top_k_override=args.top_k,
                                   input_bytes=raw_bytes.decode("utf-8-sig"))
    except Exception as exc:  # noqa: BLE001 - never crash without an honest artifact
        msg = "screening failed: %s: %s" % (type(exc).__name__, exc)
        try:
            dump_json(error_result(args.case, msg), args.out)
        except OSError:
            pass
        print(json.dumps({"ok": False, "error": msg, "status": "error"}, ensure_ascii=False))
        return 2
    out_path = dump_json(result, args.out)
    brief = {
        "written": str(out_path),
        "case_id": result["case_id"],
        "status": result["status"],
        "summary": result["summary"],
        "top_k_ids": result["top_k_ids"],
        "pending_ids": [p["id"] for p in result["pending"]],
        "contract_missing": result["output_contract_check"]["missing_from_result"],
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    case, _raw, _path = load_case_file(args.case, task_md=getattr(args, "task_md", None))
    p = Path(args.result)
    if not p.is_file():
        print(json.dumps({"ok": False, "errors": ["result file not found: %s" % args.result]}, ensure_ascii=False, indent=2))
        return 2
    try:
        result = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(json.dumps({"ok": False, "errors": ["result is not valid UTF-8 JSON: %s" % exc]}, ensure_ascii=False, indent=2))
        return 2
    top_k_override = None
    if result.get("top_k_source") == "cli_override" and isinstance(result.get("top_k"), int):
        top_k_override = result["top_k"]
    report = verify_mod.verify_result(case, result, top_k_override=top_k_override)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def cmd_evaluate(args):
    rp = Path(args.result)
    gp = Path(args.gold)
    if not rp.is_file() or not gp.is_file():
        print(json.dumps({"error": "missing result or gold file"}, ensure_ascii=False))
        return 2
    result = json.loads(rp.read_text(encoding="utf-8"))
    gold = json.loads(gp.read_text(encoding="utf-8"))
    metrics = core.evaluate(result, gold)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


def naive_baseline(case):
    """Title-keyword baseline used only for the bundled synthetic comparison."""
    question = core.extract_research_question(case)[0]
    kws = []
    for t in core.raw_tokens(question):
        if t["content"] and not t["cjk"]:
            kws.append(t["raw"].lower())
    keywords = sorted(set(kws))
    raw_items, _ = core.find_candidates(case)
    rows = []
    scored = []
    for idx, (raw, ctx) in enumerate(raw_items):
        if not isinstance(raw, dict):
            continue
        rid = raw.get("id") or raw.get("record_id") or raw.get("paper_id") or ("rec-%03d" % (idx + 1))
        title = str(raw.get("title") or raw.get("paper_title") or "")
        title_tokens = {t["raw"].lower() for t in core.raw_tokens(title)}
        score = sum(1 for kw in keywords if kw in title_tokens)
        keep = score >= 2
        scored.append((rid, score, idx))
        rows.append({
            "id": str(rid), "decision": "keep" if keep else "exclude",
            "label": "core" if keep else "excluded",
            "score": float(score * 10), "rank": None, "tie_group": None,
            "merged_into": None, "confidence": 0.5,
            "title": title, "year": raw.get("year"), "doi": raw.get("doi") or "",
            "venue": raw.get("venue") or "", "type": raw.get("type") or "",
            "evidence": [],
            "reasons": [{"rule": "NAIVE", "message": "标题命中关键词 %d 个（%s）" % (score, ", ".join(k for k in keywords if k in title_tokens))}],
            "flags": [], "missing_fields": [], "opinions": [], "exclusion_hits": [],
            "matched_terms": [], "score_components": {}, "coverage": {},
        })
    ranked = sorted([s for s in scored if s[1] >= 2], key=lambda x: (-x[1], x[2]))
    ranking = [{"id": str(rid), "score": float(score * 10)} for rid, score, _ in ranked]
    by_id = {r["id"]: r for r in rows}
    for pos, (rid, _score, _idx) in enumerate(ranked, start=1):
        by_id[str(rid)]["rank"] = pos
    k, _src = core.extract_top_k(case)
    return {
        "screened_records": rows,
        "ranking": ranking,
        "top_k": k,
        "pending": [], "excluded": [],
        "summary": {"input_records": len(rows)},
        "method": "naive title keyword count, keep if >=2 keywords, no stem/variant/dedup/conflict handling",
    }


def cmd_demo(args):
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    assets = SKILL_DIR / "assets"
    case_path = assets / "demo_case.json"
    gold_path = assets / "demo_gold.json"
    if not case_path.is_file() or not gold_path.is_file():
        print(json.dumps({"ok": False, "error": "demo assets missing under %s" % assets}, ensure_ascii=False))
        return 2
    case = json.loads(case_path.read_text(encoding="utf-8"))
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    raw_bytes = case_path.read_bytes()
    result = core.run_pipeline(case, case_path=case_path.name, input_bytes=raw_bytes.decode("utf-8"))
    result_path = outdir / "result.json"
    dump_json(result, result_path)
    report = verify_mod.verify_result(case, result)
    dump_json(report, outdir / "verification.json")
    skill_metrics = core.evaluate(result, gold)
    naive_result = naive_baseline(case)
    naive_metrics = core.evaluate(naive_result, gold)
    delta = {}
    for key in ("decision_accuracy", "label_accuracy", "label_accuracy_screened", "top_k_recall",
                "top_k_precision", "duplicates_resolved", "conflicts_escalated"):
        a, b = naive_metrics.get(key), skill_metrics.get(key)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            delta[key] = round(b - a, 4)
    comparison = {
        "note": "SYNTHETIC self-test on bundled fictional records; not official cases, not official scores.",
        "synthetic": True,
        "k": gold.get("k"),
        "naive_title_keyword_baseline": naive_result,
        "naive_title_keyword_metrics": naive_metrics,
        "skill_metrics": skill_metrics,
        "delta_skill_minus_naive": delta,
        "skill_summary": result["summary"],
        "skill_status": result["status"],
        "verification_ok": report["ok"],
    }
    dump_json(comparison, outdir / "comparison.json")
    dump_json(naive_result, outdir / "naive_result.json")
    lines = []
    lines.append("demo output: %s" % outdir)
    lines.append("case_id: %s  status: %s  verify_ok: %s" % (result["case_id"], result["status"], report["ok"]))
    lines.append("records: input=%d unique=%d merged=%d kept=%d(core=%d,method=%d,background=%d) pending=%d excluded=%d conflicts=%d" % (
        result["summary"]["input_records"], result["summary"]["unique_records"],
        result["summary"]["merged_duplicates"], result["summary"]["kept"], result["summary"]["core"],
        result["summary"]["method"], result["summary"]["background"], result["summary"]["pending"],
        result["summary"]["excluded"], result["summary"]["conflicts"]))
    lines.append("top_k_ids: %s" % ", ".join(result["top_k_ids"]))
    lines.append("%-28s %10s %10s" % ("metric", "naive", "skill"))
    for key in ("decision_accuracy", "label_accuracy", "label_accuracy_screened", "top_k_recall",
                "top_k_precision", "duplicates_resolved", "conflicts_escalated", "pending_rate"):
        lines.append("%-28s %10s %10s" % (key, naive_metrics.get(key), skill_metrics.get(key)))
    print("\n".join(lines))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="screen.py", description="Literature screening and explainable ranking tool")
    sub = p.add_subparsers(dest="cmd")
    pi = sub.add_parser("inspect")
    pi.add_argument("case")
    pi.add_argument("--task-md", default=None, dest="task_md")
    pi.set_defaults(func=cmd_inspect)
    pr = sub.add_parser("run")
    pr.add_argument("case")
    pr.add_argument("out")
    pr.add_argument("--top-k", type=int, default=None, dest="top_k")
    pr.add_argument("--task-md", default=None, dest="task_md")
    pr.set_defaults(func=cmd_run)
    pv = sub.add_parser("verify")
    pv.add_argument("case")
    pv.add_argument("result")
    pv.add_argument("--task-md", default=None, dest="task_md")
    pv.set_defaults(func=cmd_verify)
    pd = sub.add_parser("demo")
    pd.add_argument("out")
    pd.set_defaults(func=cmd_demo)
    pe = sub.add_parser("evaluate")
    pe.add_argument("result")
    pe.add_argument("gold")
    pe.set_defaults(func=cmd_evaluate)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI must fail with JSON, not a traceback
        print(json.dumps({"ok": False, "error": "unexpected error: %s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
