#!/usr/bin/env python3
"""Research-novelty CLI: inspect / run / auto / verify / demo / validate-result.

Python 3.10+ standard library only. Deterministic, offline, UTF-8 no BOM.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from nv_audit import audit, compare_with_labels, naive_audit
from nv_model import InputError, load_json, normalize_case
from nv_result import build_result, validate_result_file, verify_result, write_json, write_text

DEMO_NOTE = "虚构合成样例（synthetic），仅用于自测接口与算法，不代表官方固定案例或正式评分。"


def _force_utf8_stdio():
    # Force stdout/stderr to UTF-8 so Chinese JSON is readable under any locale.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass


def cmd_inspect(args):
    case = normalize_case(load_json(args.case))
    payload = {
        "case_id": case["case_id"],
        "mapping": case["mapping"],
        "raw_top_keys": case["raw_top_keys"],
        "sources_total": len(case["sources"]),
        "records_total": case["records_total"],
        "claims_total": len(case["claims"]),
        "premises_total": len(case["premises"]),
        "contract_present": case["contract"]["present"],
        "contract_required_fields": case["contract"]["required_fields"],
        "scope": {"include_keywords": case["scope"]["include_keywords"],
                  "exclude_keywords": case["scope"]["exclude_keywords"],
                  "date_range": case["scope"]["date_range"],
                  "queries": case["scope"].get("queries", []),
                  "databases": case["scope"].get("databases", []),
                  "language": case["scope"].get("language", ""),
                  "protocol_status": case["scope"].get("protocol_status", "")},
        "proposal_boundaries": case["proposal"].get("boundaries", []),
        "source_ids": [s["id"] for s in case["sources"]],
        "claim_ids": [c["id"] for c in case["claims"]],
        "premise_ids": [p["id"] for p in case["premises"]],
        "input_issues": [i["code"] for i in case["issues"]],
        "notice": "inspect 只做规范化与字段映射诊断；请先核对 mapping/source_ids/claim_ids 是否对应真实材料。",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _comparison_digest(comparison):
    c = comparison
    return {
        "claims_accuracy": {"full": c["claims"]["full"]["accuracy"], "naive": c["claims"]["naive"]["accuracy"]},
        "claims_correct": {"full": c["claims"]["full"]["correct"], "naive": c["claims"]["naive"]["correct"],
                           "total": c["claims"]["total"]},
        "novel_without_boundary": c["claims"]["novel_without_boundary"],
        "testability": {"full_testable_correct": c["testability"]["full_testable_correct"],
                        "naive_testable_correct": c["testability"]["naive_testable_correct"],
                        "full_missing_match": c["testability"]["full_missing_match"],
                        "naive_missing_match": c["testability"]["naive_missing_match"]},
        "premises_correct": {"full": c["premises"]["full"]["correct"], "naive": c["premises"]["naive"]["correct"],
                             "total": c["premises"]["total"]},
        "conflicts_recall": {"full": c["conflicts"]["full_recall"], "naive": c["conflicts"]["naive_recall"]},
        "quote_issues_recall": {"full": c["quote_issues"]["full"], "naive": c["quote_issues"]["naive"]},
        "screening_accuracy": {"full": c["screening"]["full"], "naive": c["screening"]["naive"]},
    }


def _attach_verification(result, report):
    result["verification"] = {
        "ok": report["ok"],
        "failed": report["failed"],
        "checks": [{"name": c["name"], "ok": c["ok"]} for c in report["checks"]],
    }
    return result


def cmd_run(args):
    if getattr(args, "input_dir", None):
        if getattr(args, "labels", None):
            print("NOTE: --labels 在 --input 目录模式下被忽略", file=sys.stderr)
        return _run_auto(args.input_dir, args.outdir, None, None)
    if not args.case:
        print("INPUT ERROR: 需要 case 路径，或使用 --input <dir> 进行目录自动发现", file=sys.stderr)
        return 2
    case = normalize_case(load_json(args.case))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    analysis = audit(case)
    result = build_result(case, analysis, case["contract"])
    report = verify_result(case, result, recomputed=analysis)
    _attach_verification(result, report)
    write_json(outdir / "analysis.json", analysis)
    write_json(outdir / "result.json", result)
    write_json(outdir / "verification.json", report)
    write_text(outdir / "report.md", render_brief(case, result, report))
    files = ["analysis.json", "result.json", "verification.json", "report.md"]
    if args.labels:
        labels = load_json(args.labels)
        naive = naive_audit(case)
        comparison = compare_with_labels(case, analysis, naive, labels)
        write_json(outdir / "comparison.json", comparison)
        files.append("comparison.json")
    print(json.dumps({
        "case_id": result["case_id"], "status": result["status"], "outdir": str(outdir), "files": files,
        "verification_ok": report["ok"], "verification_failed": report["failed"],
        "contract_missing": result["contract_check"]["missing"],
        "novelty_summary": result["novelty_assessment"]["summary"],
        "novelty_classes": result["novelty_assessment"]["novelty_classes"],
        "decision": result["decision"]["recommendation"],
        "search_coverage": {"queries": len(result["search_coverage"]["queries"]),
                            "include_terms": len(result["search_coverage"]["criteria"]["include"]),
                            "pool_size": result["search_coverage"]["pool_composition"].get("pool_size")},
        "feasibility_verdict": result["feasibility"]["verdict"],
    }, ensure_ascii=False, indent=2))
    return 0


def _auto_payload_fallback(outdir, exc):
    payload = {"mode": "auto", "status": "insufficient_evidence", "result_written": False,
               "error": type(exc).__name__}
    try:
        from nv_result import build_fallback_result
        res = build_fallback_result(error=type(exc).__name__)
        Path(outdir).mkdir(parents=True, exist_ok=True)
        write_json(Path(outdir) / "result.json", res)
        payload["result_written"] = True
    except Exception:
        pass
    return payload


def _run_auto(input_dir, outdir, work_dir=None, case_path=None):
    try:
        from nv_io import auto_run
        code, summary = auto_run(input_dir, outdir, work_dir, case_path)
    except Exception as exc:
        payload = _auto_payload_fallback(outdir, exc)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["result_written"] else 2
    summary["input_dir"] = str(input_dir)
    summary["outdir"] = str(outdir)
    if work_dir:
        summary["work_dir"] = str(work_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return code


def cmd_auto(args):
    input_dir = args.input_dir or "/input"
    outdir = args.outdir or "/app/output"
    work_dir = args.work_dir
    if work_dir is None and args.outdir is None:
        work_dir = "/app/work"
    return _run_auto(input_dir, outdir, work_dir, args.case_path)


def cmd_verify(args):
    case = normalize_case(load_json(args.case))
    outdir = Path(args.outdir)
    result = load_json(outdir / "result.json")
    analysis = audit(case)
    report = verify_result(case, result, recomputed=analysis)
    write_json(outdir / "verification.json", report)
    print(json.dumps({"ok": report["ok"], "failed": report["failed"],
                      "checks": [{"name": c["name"], "ok": c["ok"], "detail": c["detail"]} for c in report["checks"]]},
                     ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 3


def cmd_validate_result(args):
    case = normalize_case(load_json(args.case))
    result = load_json(args.result)
    report = validate_result_file(case, result)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 3


def render_brief(case, result, verification):
    lines = ["# research-novelty 评估简报（由输入自动生成）", ""]
    lines.append("- case_id: `%s`；status: `%s`；verify: %s" % (
        result["case_id"], result["status"],
        "通过" if verification["ok"] else "未通过：" + ",".join(verification["failed"])))
    dec = result["decision"]
    lines.append("- 立项建议: `%s`（%s）" % (dec["recommendation"], dec["recommendation_zh"]))
    lines.append("- 门槛检查: " + "；".join(
        "%s=%s" % (g["gate"], "pass" if g["ok"] else "fail") for g in dec["gate_checks"]))
    lines.append("- 输出契约缺口: " + ("、".join(result["contract_check"]["missing"]) or "无"))
    rq = result["research_question"]
    lines.append("")
    lines.append("## 研究问题可检验性（%s）" % rq["score"])
    lines.append("")
    lines.append("- 缺失要素: %s；弱线索要素: %s；testable: `%s`" % (
        "、".join(rq["missing"]) or "无", "、".join(rq["weak"]) or "无", str(rq["testable"]).lower()))
    lines.append("- 改写模板: " + rq["rewrite"])
    lines.append("- 边界说明: " + rq.get("boundary_note", ""))
    lines.append("")
    lines.append("## 创新陈述与新颖性类别（仅限给定证据范围）")
    lines.append("")
    lines.append("| claim | type | class | verdict | score | confidence | nearest | contested |")
    lines.append("| --- | --- | --- | --- | ---: | --- | --- | --- |")
    for c in result["novelty_assessment"]["claims"]:
        near = c["nearest_sources"][0]["source_id"] if c["nearest_sources"] else "-"
        conf = c.get("confidence", {})
        lines.append("| %s | %s | %s | %s | %.3f | %s %s | %s | %s |" % (
            c["claim_id"], c["type"], c.get("novelty_class", ""), c["verdict"], c["best_score"],
            conf.get("level", ""), conf.get("score", ""), near, "yes" if c["contested"] else "no"))
    lines.append("")
    for c in result["novelty_assessment"]["claims"]:
        lines.append("- %s 差异说明: %s" % (c["claim_id"], c.get("difference_statement", "")))
        fu = c.get("followup_search", {})
        if fu.get("queries"):
            lines.append("  - 补检方向: " + "；".join(fu["queries"][:2]))
    lines.append("- 类别分布: " + json.dumps(
        result["novelty_assessment"].get("novelty_classes", {}), ensure_ascii=False, sort_keys=True))
    lines.append("")
    lines.append("## 冲突证据与可行性")
    lines.append("")
    if result["conflicts"]:
        for c in result["conflicts"]:
            pos = "；".join("%s/%s(%s)" % (p["source_id"], p["evidence_id"], p["polarity"]) for p in c["positions"])
            lines.append("- 冲突字段 `%s`: %s → 保留双方，不取平均/多数" % (c["field"], pos))
    else:
        lines.append("- 未登记方向相反的冲突字段（仅限给定证据检查范围）")
    feas = result["feasibility"]
    lines.append("- 可行性结论: `%s`；前提状态计数: %s" % (
        feas["verdict"], json.dumps(feas["status_counts"], ensure_ascii=False, sort_keys=True)))
    for cond in feas.get("conditions", []):
        lines.append("- 条件: " + cond)
    for blk in feas.get("blocking_premises", []):
        lines.append("- 阻断/需补证: " + blk)
    for step in feas.get("next_steps", []):
        lines.append("- 后续动作 %s（%s）：%s" % (step["premise_id"], step["category"], step["action"]))
    lines.append("")
    lines.append("## 检索覆盖（仅限输入证据）")
    lines.append("")
    sc = result["search_coverage"]
    lines.append("- 检索式: " + ("；".join(sc["queries"]) or "无显式检索式，已由纳入关键词推导"))
    lines.append("- 数据库/语言/协议状态: %s / %s / %s" % (
        "、".join(sc["databases"]) or "未给出", sc["language"] or "未给出", sc["protocol_status"] or "未给出"))
    dc = sc["date_coverage"]
    lines.append("- 日期覆盖: 目标 %s；来源年份 %s 至 %s；区间外 %s；年份未知 %s" % (
        dc["target"] or "未给出", dc["min_source_year"], dc["max_source_year"],
        "、".join(dc["outside_target"]) or "无", "、".join(dc["unknown_year"]) or "无"))
    lines.append("- 纳排命中: 纳入 %d 词、排除 %d 词；候选池 %d 篇" % (
        len(sc["criteria"]["include"]), len(sc["criteria"]["exclude"]), sc["pool_composition"]["pool_size"]))
    missing_fields = {k: v["missing_sources"] for k, v in sc["field_coverage"].items() if v["missing_sources"]}
    lines.append("- 字段覆盖缺失: " + (json.dumps(missing_fields, ensure_ascii=False, sort_keys=True) if missing_fields else "无"))
    lines.append("")
    lines.append("## 输出校验")
    lines.append("")
    for chk in result.get("verification", {}).get("checks", []):
        lines.append("- %s: %s" % (chk["name"], "ok" if chk["ok"] else "FAILED"))
    lines.append("")
    lines.append("本简报仅依据给定输入证据与确定性规则；不声称全球首创或已完成实验。")
    return "\n".join(lines) + "\n"


def render_report(case, result, comparison, verification):
    lines = ["# research-novelty 演示报告（虚构合成样例）", "", "> " + DEMO_NOTE, ""]
    src = result["input_summary"]
    lines.append("## 输入概览")
    lines.append("")
    lines.append("- case_id: `%s`" % result["case_id"])
    lines.append("- 来源 %d 篇（筛后可用 %d 篇）；证据记录 %d 条；创新陈述 %d 条；可行性前提 %d 条" % (
        src["sources_total"], src["sources_in_pool"], src["evidence_records_total"],
        src["claims_total"], src["premises_total"]))
    lines.append("- 运行状态: `%s`；verify: %s" % (
        result["status"], "通过" if verification["ok"] else "未通过：" + ",".join(verification["failed"])))
    lines.append("- 立项建议: `%s`（%s）；新颖性类别分布: %s" % (
        result["decision"]["recommendation"], result["decision"]["recommendation_zh"],
        json.dumps(result["novelty_assessment"].get("novelty_classes", {}), ensure_ascii=False, sort_keys=True)))
    sc = result["search_coverage"]
    lines.append("- 检索覆盖: 检索式 %d 条；纳入词 %d 个；数据库/语言/协议状态 %s / %s / %s；候选池 %d 篇" % (
        len(sc["queries"]), len(sc["criteria"]["include"]), "、".join(sc["databases"]) or "未给出",
        sc["language"] or "未给出", sc["protocol_status"] or "未给出", sc["pool_composition"]["pool_size"]))
    rq = result["research_question"]
    lines.append("")
    lines.append("## 研究问题拆解（可检验性 %s）" % rq["score"])
    lines.append("")
    lines.append("- testable: `%s`；缺失要素: %s；弱线索要素: %s" % (
        str(rq["testable"]).lower(), "、".join(rq["missing"]) or "无", "、".join(rq["weak"]) or "无"))
    lines.append("- 改写模板: " + rq["rewrite"])
    lines.append("")
    lines.append("## 创新陈述覆盖（仅限给定证据范围）")
    lines.append("")
    lines.append("| claim | type | class | verdict | best_score | confidence | nearest | contested |")
    lines.append("| --- | --- | --- | --- | ---: | --- | --- | --- |")
    for c in result["novelty_assessment"]["claims"]:
        near = c["nearest_sources"][0]["source_id"] if c["nearest_sources"] else "-"
        conf = c.get("confidence", {})
        lines.append("| %s | %s | %s | %s | %.3f | %s %s | %s | %s |" % (
            c["claim_id"], c["type"], c.get("novelty_class", ""), c["verdict"], c["best_score"],
            conf.get("level", ""), conf.get("score", ""), near, "yes" if c["contested"] else "no"))
    lines.append("")
    lines.append("not_found_in_scope 只表示给定证据范围内未见覆盖，不等于全球首创。")
    lines.append("")
    lines.append("## 冲突证据与可行性")
    lines.append("")
    if result["conflicts"]:
        for c in result["conflicts"]:
            pos = "；".join("%s/%s(%s)" % (p["source_id"], p["evidence_id"], p["polarity"]) for p in c["positions"])
            lines.append("- 冲突字段 `%s`: %s → 保留双方，不取平均/多数" % (c["field"], pos))
    else:
        lines.append("- 未登记冲突字段")
    feas = result["feasibility"]
    lines.append("- 可行性结论: `%s`；前提状态计数: %s" % (
        feas["verdict"], json.dumps(feas["status_counts"], ensure_ascii=False, sort_keys=True)))
    for step in feas.get("next_steps", []):
        lines.append("- 后续动作 %s（%s）：%s" % (step["premise_id"], step["category"], step["action"]))
    lines.append("")
    lines.append("## 朴素基线 vs 本方法（同一合成输入与标注）")
    lines.append("")
    lines.append("| 指标 | 朴素基线 | 本方法 |")
    lines.append("| --- | --- | --- |")
    lines.append("| 创新覆盖判定准确 | %d/%d | %d/%d |" % (
        comparison["claims"]["naive"]["correct"], comparison["claims"]["total"],
        comparison["claims"]["full"]["correct"], comparison["claims"]["total"]))
    lines.append("| 未加边界即宣称全新 | %d | %d |" % (
        comparison["claims"]["novel_without_boundary"]["naive"], comparison["claims"]["novel_without_boundary"]["full"]))
    lines.append("| 可检验性判断正确 | %s | %s |" % (
        comparison["testability"]["naive_testable_correct"], comparison["testability"]["full_testable_correct"]))
    lines.append("| 缺失要素识别匹配 | %s | %s |" % (
        comparison["testability"]["naive_missing_match"], comparison["testability"]["full_missing_match"]))
    lines.append("| 前提状态判定正确 | %d/%d | %d/%d |" % (
        comparison["premises"]["naive"]["correct"], comparison["premises"]["total"],
        comparison["premises"]["full"]["correct"], comparison["premises"]["total"]))
    lines.append("| 冲突证据召回 | %d/%d | %d/%d |" % (
        comparison["conflicts"]["naive_recall"]["matched"], comparison["conflicts"]["naive_recall"]["total"],
        comparison["conflicts"]["full_recall"]["matched"], comparison["conflicts"]["full_recall"]["total"]))
    lines.append("| 引文问题召回 | %d/%d | %d/%d |" % (
        0, comparison["quote_issues"]["expected"],
        comparison["quote_issues"]["full"]["matched"], comparison["quote_issues"]["expected"]))
    lines.append("| 筛选状态准确 | %d/%d | %d/%d |" % (
        comparison["screening"]["naive"]["correct"], comparison["screening"]["naive"]["total"],
        comparison["screening"]["full"]["correct"], comparison["screening"]["full"]["total"]))
    lines.append("")
    lines.append("以上数字仅来自随附虚构样例的自测，不代表官方固定案例或评分。")
    lines.append("")
    return "\n".join(lines)


def cmd_demo(args):
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    assets = HERE.parent / "assets"
    case = normalize_case(load_json(assets / "case_demo.json"))
    labels = load_json(assets / "labels_demo.json")
    analysis = audit(case)
    result = build_result(case, analysis, case["contract"])
    report = verify_result(case, result, recomputed=analysis)
    _attach_verification(result, report)
    naive = naive_audit(case)
    comparison = compare_with_labels(case, analysis, naive, labels)
    write_json(outdir / "analysis.json", analysis)
    write_json(outdir / "result.json", result)
    write_json(outdir / "verification.json", report)
    write_json(outdir / "comparison.json", comparison)
    write_text(outdir / "report.md", render_report(case, result, comparison, report))
    print(json.dumps({
        "demo_case": result["case_id"],
        "note": DEMO_NOTE,
        "status": result["status"],
        "verification": {"ok": report["ok"], "failed": report["failed"]},
        "decision": {"recommendation": result["decision"]["recommendation"],
                     "recommendation_zh": result["decision"]["recommendation_zh"]},
        "novelty_classes": result["novelty_assessment"]["novelty_classes"],
        "search_coverage": {"queries": result["search_coverage"]["queries"],
                            "include_terms": len(result["search_coverage"]["criteria"]["include"]),
                            "pool_size": result["search_coverage"]["pool_composition"]["pool_size"]},
        "testability": {"testable": result["research_question"]["testable"],
                        "score": result["research_question"]["score"],
                        "missing": result["research_question"]["missing"],
                        "weak": result["research_question"]["weak"]},
        "novelty_summary": result["novelty_assessment"]["summary"],
        "scores": [{"claim_id": c["claim_id"], "type": c["type"], "verdict": c["verdict"],
                    "novelty_class": c.get("novelty_class", ""),
                    "confidence": c.get("confidence", {}).get("level", ""),
                    "best_score": c["best_score"],
                    "nearest": c["nearest_sources"][0]["source_id"] if c["nearest_sources"] else "",
                    "contested": c["contested"]} for c in result["novelty_assessment"]["claims"]],
        "conflicts": [c["field"] for c in result["conflicts"]],
        "feasibility": {"verdict": result["feasibility"]["verdict"],
                        "status_counts": result["feasibility"]["status_counts"]},
        "comparison": _comparison_digest(comparison),
        "files": sorted(p.name for p in outdir.iterdir() if p.is_file()),
    }, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    _force_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="novelty.py",
        description="Deterministic research topic and novelty assessment (stdlib only)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("inspect", help="normalize case JSON and print detected field mapping")
    p.add_argument("case")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("run", help="run audit and write analysis/result/verification JSON to outdir; use --input DIR for auto discovery")
    p.add_argument("case", nargs="?")
    p.add_argument("outdir")
    p.add_argument("--labels", help="optional synthetic labels JSON for baseline comparison")
    p.add_argument("--input", dest="input_dir", help="directory mode: auto-discover case JSON, task.md and extra materials under DIR")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("verify", help="recompute from input and verify outdir/result.json")
    p.add_argument("case")
    p.add_argument("outdir")
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("demo", help="run bundled synthetic demo into outdir")
    p.add_argument("outdir")
    p.set_defaults(func=cmd_demo)
    p = sub.add_parser("auto", help="zero-argument/directory mode: discover case JSON, task.md and materials, merge, run audit and write result/report")
    p.add_argument("input_dir", nargs="?", default=None)
    p.add_argument("outdir", nargs="?", default=None)
    p.add_argument("--work-dir", default=None)
    p.add_argument("--case", dest="case_path", default=None, help="explicit case JSON path (absolute or relative to input dir)")
    p.set_defaults(func=cmd_auto)
    p = sub.add_parser("validate-result", help="structural/contract validation of a result JSON")
    p.add_argument("result")
    p.add_argument("case")
    p.set_defaults(func=cmd_validate_result)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        sys.stderr.write("INPUT ERROR: %s\n" % exc)
        return 2
    except OSError as exc:
        sys.stderr.write("FILE ERROR: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
