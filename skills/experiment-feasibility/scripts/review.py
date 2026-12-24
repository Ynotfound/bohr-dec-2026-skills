#!/usr/bin/env python3
"""CLI for experiment plan feasibility review (Python 3.10+, stdlib only)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import feas_parse as fp  # noqa: E402
import feas_checks as fc  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
LIMITATIONS = [
    "仅基于输入 JSON 的结构化字段与关键词启发式；不做 OCR、自由文本深度抽取、单位换算推导或人类语义判定。",
    "来源匹配仅建立可核对链接，不新造引文，不裁决跨来源科学冲突。",
    "资源、价格、库存、机时、排期与审批为组织方前瞻性规划契约，不代表真实实验室、供应商报价、设备预订、安全批准或未来实测结果。",
    "缺失信息按未知或条件处理，不默认通过。",
    "超长来源引文与方案文本按固定上限截断并记入 warnings；引用的本地来源文件缺失记入 source_gaps 与 uncertainty，二进制文件（如 PDF）仅保留定位不做文本抽取。",
]


def write_json(path, obj, compact=False):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(obj, ensure_ascii=False, indent=2)
    p.write_text(text + "\n", encoding="utf-8", newline="\n")
    return p


def build_failed_result(error):
    return {
        "schema": "fr.result.v1", "case_id": "unknown", "status": "failed",
        "title": "", "objective": "",
        "inputs_observed": {"top_level_keys": [], "counts": {}, "warnings": [str(error)], "assumptions": []},
        "sources": [], "source_gaps": [], "resource_contract": {"found": False, "resources": []},
        "parameter_domains": {}, "approvals": {"items": []}, "plan_reviews": [],
        "version_comparison": {"order": [], "latest": None, "pairs": [], "regressions": [],
                               "latest_is_best": None, "ranking": [], "selected_version": None,
                               "selection_reason": None},
        "selected_version": None, "overall_verdict": None, "selected_version_detail": None, "feasibility_summary": {},
        "validation": {"schema": "fr.validation.v1", "per_plan": {}, "hard_failures": {}, "all_hard_constraints_ok": {}},
        "findings": [], "blockers": [], "conditions": [], "missing_info": [], "risks": [],
        "confirmations": [], "uncertainty": ["输入无法读取或解析，审查失败：%s" % error],
        "limitations": LIMITATIONS,
        "notes": "输入读取或解析失败：%s" % error,
        "generated_by": fc.TOOL,
        "output_contract_fields": {}, "contract_mapping_notes": [],
    }


def render_review_table(result):
    lines = [
        "# 实验方案可行性审查表",
        "",
        "案例：%s ｜ 状态：%s ｜ 推荐版本：%s" % (
            result.get("case_id"), result.get("status"), result.get("selected_version")),
        "",
        "| 版本 | 结论 | 样本量 | 复算成本 | 活跃工时 | 完成日/截止 | max_n | 阻塞 | 条件 | 缺失 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    rows = 0
    for r in result.get("plan_reviews") or []:
        rows += 1
        ar = r.get("arithmetic") or {}
        cost = "%s/%s" % (ar.get("cost_total"), ar.get("budget_cap")) if ar.get("cost_total") is not None else "未知"
        tm = "%s/%s" % (ar.get("time_active_hours"), ar.get("time_cap_hours")) if ar.get("time_active_hours") is not None else "未知"
        dn = "%s/%s" % (ar.get("finish_day"), ar.get("deadline_days")) if ar.get("finish_day") is not None else "未知"
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %d | %d | %d |" % (
            r.get("plan_id"), r.get("verdict"), ar.get("sample_size"), cost, tm, dn,
            ar.get("max_n"), len(r.get("blockers") or []), len(r.get("conditions") or []),
            len(r.get("missing_info") or [])))
    if not rows:
        lines.append("| - | - | - | - | - | - | - | - | - | - |")
    lines += ["", "## 发现摘要", ""]
    for r in result.get("plan_reviews") or []:
        parts = ["%s[%s/%s/%s]" % (f["key"], f["severity"], f["decision"], f["category"]) for f in r.get("findings") or []]
        lines.append("- **%s**（%s）：%s" % (r.get("plan_id"), r.get("verdict"), "；".join(parts) if parts else "无发现"))
    if not result.get("plan_reviews"):
        lines.append("- 未识别出候选方案。")
    lines += ["", "说明：%s" % fc.BOUNDARY, ""]
    return "\n".join(lines)


def write_artifacts(result, work_dir):
    wd = Path(work_dir)
    wd.mkdir(parents=True, exist_ok=True)
    (wd / "review_table.md").write_text(render_review_table(result), encoding="utf-8", newline="\n")
    write_json(wd / "version_delta.json", {
        "schema": "fr.version_delta.v1", "case_id": result.get("case_id"),
        "version_comparison": result.get("version_comparison"),
    })
    entries = []
    for r in result.get("plan_reviews") or []:
        for f in r.get("findings") or []:
            for e in f.get("evidence") or []:
                entries.append({"plan_id": r.get("plan_id"), "finding_key": f.get("key"), "evidence": e})
    write_json(wd / "evidence_index.json", {
        "schema": "fr.evidence_index.v1", "case_id": result.get("case_id"), "entries": entries,
    })
    return wd


def cmd_inspect(args):
    case, err = fp.load_case(args.case)
    if err:
        print(json.dumps({"ok": False, "error": err}, ensure_ascii=False, indent=2))
        return 2
    summary = {
        "ok": True,
        "case_id": case["case_id"], "title": case["title"],
        "counts": {"sources": len(case["sources"]), "resources": len(case["contract"]["resources"]),
                   "parameter_domains": len(case["domains"]), "plans": len(case["plans"]),
                   "approvals": len(case.get("approvals") or []), "output_contract_fields": len((case.get("output_contract") or {}).get("fields") or {})},
        "plans": [{"plan_id": p["plan_id"], "version": p["version"], "sample_size": str(p["sample_size"]),
                   "steps": len(p["steps"]), "equipment": [e["id"] for e in p["equipment"]],
                   "materials": [m["resource_id"] for m in p["materials"]]} for p in case["plans"]],
        "domains": {k: [str(x) for x in v["raw_values"]] for k, v in case["domains"].items()},
        "contract_found": case["contract"]["found"],
        "contract_budget": str(case["contract"].get("budget_cap")),
        "contract_deadline_days": str(case["contract"].get("deadline_days")),
        "output_contract_fields": sorted((case.get("output_contract") or {}).get("fields") or {}),
        "approvals": [{"id": a.get("id"), "type": a.get("type"), "status": a.get("status"), "lead_days": str(a.get("lead_days"))} for a in case.get("approvals") or []],
        "warnings": case["warnings"], "assumptions": case["assumptions"],
        "source_gaps": case.get("source_gaps") or [],
        "contract_conflicts": case.get("contract_conflicts") or [],
        "input_bytes": case.get("input_bytes"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    out_path = Path(args.out)
    work_dir = Path(args.work) if args.work else (out_path.parent / "work")
    write_json(out_path, {"schema": "fr.result.v1", "case_id": "unknown", "status": "partial",
                          "notes": "review in progress", "generated_by": fc.TOOL}, compact=True)
    case, err = fp.load_case(args.case)
    if err:
        result = build_failed_result(err)
        write_json(out_path, result, compact=True)
        write_artifacts(result, work_dir)
        print(json.dumps({"ok": False, "case_id": "unknown", "status": "failed", "error": err,
                          "output": str(out_path), "work": str(work_dir)}, ensure_ascii=False, indent=2))
        return 0
    try:
        result = fc.review_case(case)
    except Exception as exc:  # noqa: BLE001
        result = build_failed_result("engine error: %s: %s" % (type(exc).__name__, exc))
        result["case_id"] = case.get("case_id") or "unknown"
        write_json(out_path, result, compact=True)
        write_artifacts(result, work_dir)
        print(json.dumps({"ok": False, "case_id": result["case_id"], "status": "failed",
                          "error": str(exc), "output": str(out_path)}, ensure_ascii=False, indent=2))
        return 0
    write_json(out_path, result, compact=True)
    write_artifacts(result, work_dir)
    print(json.dumps({
        "ok": result.get("status") != "failed", "case_id": result.get("case_id"),
        "status": result.get("status"), "selected_version": result.get("selected_version"),
        "verdicts": {r["plan_id"]: r["verdict"] for r in result.get("plan_reviews") or []},
        "output": str(out_path), "work": str(work_dir), "result_bytes": out_path.stat().st_size,
        "output_contract_fields": sorted((result.get("output_contract_fields") or {}).keys()),
        "unmapped_fields": [str(n.get("field")) for n in result.get("contract_mapping_notes") or []
                            if isinstance(n, dict) and n.get("mapped_to") is None],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    errs = []
    case, cerr = fp.load_case(args.case)
    if cerr:
        errs.append("case: %s" % cerr)
    try:
        result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        result = None
        errs.append("result unreadable: %s" % exc)
    if result is not None and not errs:
        errs.extend(fc.verify_result(result, case))
    ok = not errs
    print(json.dumps({"ok": ok, "errors": errs}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def render_comparison_md(cmp):
    eng = cmp.get("engine") or {}
    nai = cmp.get("naive") or {}
    delta = cmp.get("delta") or {}
    lines = [
        "# 自测对照报告（虚构合成样例）", "",
        "样例说明：%s" % cmp.get("sample"), "",
        "| 指标 | 完整引擎 | 朴素基线 |", "| --- | --- | --- |",
        "| 结论正确数/总数 | %s/%s | %s/%s |" % (
            eng.get("verdict_correct"), eng.get("verdict_total"), nai.get("verdict_correct"), nai.get("verdict_total")),
        "| 必需发现召回 | %s/%s | %s/%s |" % (
            eng.get("required_findings_found"), eng.get("required_findings_total"),
            nai.get("required_findings_found"), nai.get("required_findings_total")),
        "| 召回率 | %s | %s |" % (eng.get("recall"), nai.get("recall")),
        "| 推荐版本 | %s（正确=%s） | %s（正确=%s） |" % (
            eng.get("selected_version"), eng.get("selected_correct"), nai.get("selected_version"), nai.get("selected_correct")),
        "", "增量：结论多对 %s 个；多召回必需发现 %s 条；推荐版本纠正=%s。" % (
            delta.get("extra_verdicts_correct"), delta.get("extra_required_findings"), delta.get("selected_fixed")),
        "", "| 方案 | 期望结论 | 引擎 | 朴素基线 |", "| --- | --- | --- | --- |",
    ]
    ev = eng.get("verdicts") or {}
    nv = nai.get("verdicts") or {}
    tv = cmp.get("expected_verdicts") or {}
    for pid in sorted(tv):
        lines.append("| %s | %s | %s | %s |" % (pid, tv.get(pid), ev.get(pid), nv.get(pid)))
    if eng.get("missing"):
        lines.append("")
        lines.append("引擎未命中的必需发现：%s" % ", ".join(eng["missing"]))
    if eng.get("unexpected"):
        lines.append("")
        lines.append("相对真值的额外发现：%s" % ", ".join(eng["unexpected"]))
    lines += ["", "声明：本对照使用自造样例，不代表官方评分。", ""]
    return "\n".join(lines)


def cmd_demo(args):
    out_dir = Path(args.outdir)
    if out_dir.exists() and any(out_dir.iterdir()):
        print(json.dumps({"ok": False, "error": "output directory must be new or empty: %s" % out_dir}, ensure_ascii=False, indent=2))
        return 2
    case_path = ASSETS / "demo_case.json"
    truth_path = ASSETS / "demo_truth.json"
    case, err = fp.load_case(case_path)
    if err:
        print(json.dumps({"ok": False, "error": err}, ensure_ascii=False, indent=2))
        return 2
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    result = fc.review_case(case)
    naive = fc.naive_review(case)
    cmp = fc.compare_with_truth(result, naive, truth)
    cmp["expected_verdicts"] = truth.get("expected_verdicts") or {}
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "result.json", result, compact=True)
    write_json(out_dir / "comparison.json", cmp)
    (out_dir / "comparison.md").write_text(render_comparison_md(cmp), encoding="utf-8", newline="\n")
    write_artifacts(result, out_dir / "work")
    print(json.dumps(cmp, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="review.py", description="Experiment plan feasibility review (deterministic, offline).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("inspect"); p1.add_argument("case"); p1.set_defaults(fn=cmd_inspect)
    p2 = sub.add_parser("run"); p2.add_argument("case"); p2.add_argument("--out", required=True); p2.add_argument("--work", default=None); p2.set_defaults(fn=cmd_run)
    p3 = sub.add_parser("verify"); p3.add_argument("result"); p3.add_argument("case"); p3.set_defaults(fn=cmd_verify)
    p4 = sub.add_parser("demo"); p4.add_argument("outdir"); p4.set_defaults(fn=cmd_demo)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
