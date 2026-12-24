#!/usr/bin/env python3
"""Command line entry for the experiment-plans skill.

Commands:
  inspect <case.json>
  solve <case.json> --out <result.json> [--work <dir>]
  audit <plan.json> <case.json>
  verify <result.json> <case.json>
  demo <output-dir>
  version
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import planlib as L  # noqa: E402

ROOT = HERE.parent


def read_json(path):
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError("input file not found: %s" % path)
    text = p.read_text(encoding="utf-8-sig")
    return json.loads(text)


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")


def _list_input_files(case_path, limit=60):
    try:
        base = Path(case_path).resolve().parent
    except Exception:
        return []
    out = []
    try:
        entries = sorted(base.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return []
    for p in entries:
        if len(out) >= limit:
            break
        if p.name.startswith('.'):
            continue
        try:
            if p.is_file():
                out.append({'name': p.name, 'kind': 'file', 'bytes': p.stat().st_size})
            elif p.is_dir():
                out.append({'name': p.name + '/', 'kind': 'dir'})
        except OSError:
            continue
    return out


def cmd_inspect(args):
    try:
        case = read_json(args.case)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False, indent=2))
        return 2
    ctx = L.extract_context(case)
    found = L.find_candidate_plans(case)
    plans = []
    for idx, (path, raw) in enumerate(found):
        p = L.normalize_plan(raw, path, idx)
        defects = L.audit_plan(p, ctx)
        status, score = L.summarize(defects, p)
        plans.append({
            "plan_id": p["plan_id"], "source_path": "/".join(path), "score": score,
            "element_status": status,
            "keys": sorted(str(k) for k in raw.keys()),
            "sample_size": p.get("sample_size"),
            "counts": {"hypotheses": len(p["hypothesis"]), "variables": len(p["variables"]),
                       "controls": len(p["controls"]), "equipment": len(p["equipment"]),
                       "materials": len(p["materials"]), "steps": len(p["steps"]),
                       "parameters": len(p["parameters"]), "risks": len(p["risks"])},
            "decision_criteria_count": len(p.get("decision_criteria") or []),
        })
    out = {
        "ok": True,
        "input_files": _list_input_files(args.case),
        "context": L._ctx_summary(ctx),
        "resources": [{"id": r["id"], "name": r["name"], "kind": r["kind"], "price": r["price"],
                       "price_unit": r["price_unit"], "stock": r["stock"],
                       "available_effective_hours": r["available_effective_hours"],
                       "range": r["range"], "range_unit": r["range_unit"], "status": r["status"],
                       "control_role": r["control_role"], "substitute": r["substitute"]} for r in ctx["resources"]],
        "sources": [{"id": s["id"], "title": s["title"], "locator": s["locator"]} for s in ctx["sources"]],
        "candidate_plans": plans,
        "notes": [
            "input_files lists sibling files with sizes; read the actual task-relevant files (protocols, price sheets, schedules, papers/PDFs) and extract their real content before finalizing; never invent data",
            "set the actual output_contract fields from the case; solve maps them to result.json top level",
            "write an honest baseline result early, then refine with case materials and rerun verify",
            "status=complete means the revised plan passed rubric audit and arithmetic validation with a resource contract; it is not execution approval",
            "resource/price/booking figures are prospective planning inputs from the organizer, not real lab quotes or reservations",
            "decision_criteria is advisory (D1 minor defect, does not block complete): add it only from actual input materials and rerun verify; never fabricate criteria",
        ],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _revision_markdown(result):
    rp = result.get("revised_plan") or {}
    val = result.get("validation") or {}
    fe = val.get("feasibility") or {}
    lines = []
    lines.append("# 实验方案修订说明（由 plan_tool.py 生成）")
    lines.append("")
    lines.append("- case_id: `%s`" % result.get("case_id"))
    lines.append("- 状态: `%s`" % result.get("status"))
    lines.append("- 选中候选: `%s`" % ((result.get("selected_candidate") or {}).get("plan_id")))
    lines.append("- 修订方案: `%s` v%s，派生自 `%s`" % (rp.get("plan_id"), rp.get("version"), rp.get("derived_from")))
    lines.append("- 摘要: %s" % result.get("summary"))
    lines.append("")
    if rp.get("hypothesis"):
        lines.append("## 假设")
        for h in rp["hypothesis"]:
            lines.append("- %s" % h)
        lines.append("")
    lines.append("## 变量")
    lines.append("| 变量 | 角色 | 单位 | 测量方法 | 范围 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for v in rp.get("variables", []):
        lines.append("| %s | %s | %s | %s | %s |" % (v.get("name"), v.get("role"), v.get("unit"), v.get("method"), v.get("range")))
    lines.append("")
    lines.append("## 对照")
    lines.append("| 对照 | 类型 | 排除的混杂 | 材料 |")
    lines.append("| --- | --- | --- | --- |")
    for c in rp.get("controls", []):
        lines.append("| %s | %s | %s | %s |" % (c.get("name"), c.get("type"), c.get("purpose"), c.get("material")))
    lines.append("")
    lines.append("## 设备与材料")
    for e in fe.get("equipment", []) or []:
        lines.append("- 设备 `%s` %s：型号 %s，量程 %s，费率 %s/h，占用 %s h / 可用 %s h" % (
            e.get("id"), e.get("name"), e.get("model"), e.get("equal_range") or e.get("range"),
            e.get("rate"), e.get("usage_hours_at_n"), e.get("available_effective_hours")))
    for m in (fe.get("cost") or {}).get("materials", []) or []:
        lines.append("- 材料 `%s`：单价 %s，每样本 %s，固定 %s，契约内=%s，状态=%s" % (
            m.get("id"), m.get("price"), m.get("per_sample_qty"), m.get("fixed_qty"), m.get("in_contract"), m.get("status")))
    lines.append("")
    lines.append("## 步骤与排期")
    lines.append("| 步骤 | 固定(min) | 每样本(min) | 设备 | 并行组 |")
    lines.append("| --- | ---: | ---: | --- | --- |")
    for s in rp.get("steps", []):
        lines.append("| %s | %s | %s | %s | %s |" % (s.get("name"), s.get("duration_min"), s.get("per_sample_min"), s.get("equipment"), s.get("parallel_group")))
    lines.append("")
    lines.append("## 参数")
    lines.append("| 参数 | 值 | 单位 | 设备 | 依据 |")
    lines.append("| --- | ---: | --- | --- | --- |")
    for p in rp.get("parameters", []):
        lines.append("| %s | %s | %s | %s | %s |" % (p.get("name"), p.get("value"), p.get("unit"), p.get("equipment"), p.get("basis")))
    lines.append("")
    lines.append("## 风险与异常")
    lines.append("| 失败模式 | 检测判据 | 处置/替代路径 | 止损点 |")
    lines.append("| --- | --- | --- | --- |")
    for r in rp.get("risks", []):
        lines.append("| %s | %s | %s | %s |" % (r.get("mode"), r.get("criterion"), r.get("action"), r.get("stop_loss")))
    lines.append("")
    lines.append("## 变更记录")
    if result.get("changes"):
        lines.append("| 码 | 要素 | 位置 | 修改前 | 修改后 | 原因 | 需确认 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for ch in result["changes"]:
            lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                ch.get("code"), ch.get("element"), ch.get("location"), ch.get("before"), ch.get("after"),
                ch.get("reason"), ch.get("needs_confirmation")))
    else:
        lines.append("无自动变更。")
    lines.append("")
    cost = fe.get("cost") or {}
    tm = fe.get("time") or {}
    lines.append("## 可行性复算")
    lines.append("- 样本量 n = %s（最小 %s）；max_n = %s，绑定约束: %s" % (fe.get("sample_size"), fe.get("min_samples"), fe.get("max_n"), ", ".join(fe.get("binding") or []) or "无"))
    lines.append("- 成本 = 固定 %s + 每样本 %s × n = %s %s；预算上限 %s；完整=%s" % (
        cost.get("fixed"), cost.get("per_sample"), cost.get("total"), cost.get("currency") or "", cost.get("budget_cap"), cost.get("complete")))
    lines.append("- 时长 = 固定 %s min + 每样本 %s min × n = %s h；时间上限 %s h；完整=%s" % (
        tm.get("fixed_min"), tm.get("per_sample_min"), tm.get("total_hours"), tm.get("time_cap_hours"), tm.get("complete")))
    lines.append("- 修订后要素状态: %s；得分 %s；剩余缺陷 %d" % (
        json.dumps(val.get("element_status"), ensure_ascii=False), val.get("rubric_score"), len(val.get("remaining_defects") or [])))
    lines.append("")
    lines.append("## 确认项")
    for c in result.get("confirmations", []):
        lines.append("- [%s] %s（阻塞执行=%s）：%s" % (c.get("category"), c.get("item"), c.get("blocking_for_execution"), c.get("detail")))
    lines.append("")
    lines.append("## 不确定性")
    for u in result.get("uncertainty", []):
        lines.append("- %s" % u)
    lines.append("")
    lines.append("> 本文件由脚本根据输入自动生成；资源/价格/排期契约是组织方前瞻性规划输入，不代表真实实验室报价、预订或安全批准。")
    return "\n".join(lines) + "\n"


def cmd_solve(args):
    work_dir = Path(args.work) if args.work else None
    if work_dir:
        work_dir.mkdir(parents=True, exist_ok=True)
    try:
        case = read_json(args.case)
    except Exception as exc:
        result = L.failed_result(None, "cannot read case.json: %s: %s" % (type(exc).__name__, exc))
        write_json(args.out, result)
        if work_dir:
            (work_dir / "solve_log.txt").write_text(result["error"] + "\n", encoding="utf8", newline="\n")
        print(json.dumps({"ok": False, "status": "failed", "error": result["error"], "out": str(args.out)}, ensure_ascii=False))
        return 1
    cache = work_dir / "case_cache.json" if work_dir else None
    if cache:
        write_json(cache, case)
    try:
        result = L.solve_case(case)
    except Exception as exc:  # defensive: never crash without a result file
        result = L.failed_result(None, "solver error: %s: %s" % (type(exc).__name__, exc))
        write_json(args.out, result)
        print(json.dumps({"ok": False, "status": "failed", "error": result["error"]}, ensure_ascii=False))
        return 1
    try:
        if isinstance(result.get("inputs_observed"), dict):
            result["inputs_observed"]["input_files"] = _list_input_files(args.case)
    except Exception:
        pass
    write_json(args.out, result)
    out_dir = Path(args.out).parent
    md_path = out_dir / "revision_notes.md"
    md_path.write_text(_revision_markdown(result), encoding="utf8", newline="\n")
    summary = {
        "ok": result["status"] != "failed",
        "status": result["status"],
        "case_id": result["case_id"],
        "candidates": len(result.get("candidate_audits") or []),
        "selected": (result.get("selected_candidate") or {}).get("plan_id"),
        "score_after": (result.get("validation") or {}).get("rubric_score"),
        "remaining_defects": len((result.get("validation") or {}).get("remaining_defects") or []),
        "changes": len(result.get("changes") or []),
        "out": str(args.out),
        "notes_md": str(md_path),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_audit(args):
    try:
        plan_obj = read_json(args.plan)
        case = read_json(args.case)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        return 2
    ctx = L.extract_context(case)
    raw_items = []
    if isinstance(plan_obj, list):
        raw_items = [("plan[%d]" % i, x) for i, x in enumerate(plan_obj)]
    elif isinstance(plan_obj, dict) and L.looks_like_plan(plan_obj):
        raw_items = [("plan", plan_obj)]
    elif isinstance(plan_obj, dict):
        for k, v in plan_obj.items():
            if isinstance(v, dict) and L.looks_like_plan(v):
                raw_items.append((str(k), v))
        if not raw_items:
            raw_items = [("plan", plan_obj)]
    else:
        print(json.dumps({"ok": False, "error": "no plan object found in %s" % args.plan}, ensure_ascii=False))
        return 2
    out = []
    for i, (label, raw) in enumerate(raw_items):
        p = L.normalize_plan(raw, (label,), i)
        defects = L.audit_plan(p, ctx)
        status, score = L.summarize(defects, p)
        feas = L.feasibility(p, ctx)
        out.append({"plan_id": p["plan_id"], "score": score, "element_status": status, "defects": defects,
                    "feasibility_summary": {"cost_total": feas["cost"]["total"], "budget_cap": ctx["budget_cap"],
                                            "time_hours": feas["time"]["total_hours"], "time_cap_hours": ctx["time_cap_hours"],
                                            "max_n": feas["max_n"], "binding": feas["binding"]}})
    print(json.dumps({"ok": True, "audits": out}, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    try:
        result = read_json(args.result)
        case = read_json(args.case)
    except Exception as exc:
        print(json.dumps({"ok": False, "errors": ["%s: %s" % (type(exc).__name__, exc)]}, ensure_ascii=False, indent=2))
        return 2
    report = L.verify_result(result, case)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def _naive_metrics(result):
    audits = result.get("candidate_audits") or []
    if not audits:
        return None
    a = audits[0]
    fs = a.get("feasibility_summary") or {}
    cap = fs.get("budget_cap")
    total = fs.get("cost_total")
    over = None
    if cap is not None and total is not None:
        over = round(max(0.0, total - cap), 4)
    return {
        "plan_id": a["plan_id"],
        "rubric_score": a["score"],
        "elements_ok": sum(1 for v in a["element_status"].values() if v == "ok"),
        "elements_ok_of": len(a["element_status"]),
        "major_defects": a["defect_counts"].get("major", 0),
        "minor_defects": a["defect_counts"].get("minor", 0),
        "cost_total": total,
        "budget_cap": cap,
        "budget_overrun": over,
        "time_hours": fs.get("time_hours"),
        "time_cap_hours": fs.get("time_cap_hours"),
        "feasible_max_n": fs.get("max_n"),
        "binding": fs.get("binding"),
    }


def _skill_metrics(result):
    val = result.get("validation") or {}
    fe = val.get("feasibility") or {}
    cost = fe.get("cost") or {}
    tm = fe.get("time") or {}
    cap = cost.get("budget_cap")
    total = cost.get("total")
    over = None
    if cap is not None and total is not None:
        over = round(max(0.0, total - cap), 4)
    return {
        "plan_id": (result.get("revised_plan") or {}).get("plan_id"),
        "rubric_score": val.get("rubric_score"),
        "elements_ok": sum(1 for v in (val.get("element_status") or {}).values() if v == "ok"),
        "elements_ok_of": len(val.get("element_status") or {}),
        "major_defects": sum(1 for d in val.get("remaining_defects") or [] if d["severity"] in ("major", "blocking")),
        "minor_defects": sum(1 for d in val.get("remaining_defects") or [] if d["severity"] == "minor"),
        "cost_total": total,
        "budget_cap": cap,
        "budget_overrun": over,
        "time_hours": tm.get("total_hours"),
        "time_cap_hours": tm.get("time_cap_hours"),
        "sample_size": fe.get("sample_size"),
        "auto_changes": len([c for c in result.get("changes") or [] if c.get("auto_fixed")]),
    }


def cmd_demo(args):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    case_path = ROOT / "assets" / "demo_case.json"
    try:
        case = read_json(case_path)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "cannot read demo case: %s" % exc}, ensure_ascii=False))
        return 2
    result = L.solve_case(case)
    write_json(out_dir / "result.json", result)
    (out_dir / "revision_notes.md").write_text(_revision_markdown(result), encoding="utf8", newline="\n")
    naive = _naive_metrics(result)
    skill = _skill_metrics(result)
    report = L.verify_result(result, case)
    comparison = {
        "case_id": result["case_id"],
        "note": "synthetic demo case; numbers only describe this fictional example, not official scoring",
        "naive_first_candidate_verbatim": naive,
        "skill_revised_plan": skill,
        "verify_ok": report["ok"],
        "verify_errors": report["errors"],
        "candidate_ranking": (result.get("selected_candidate") or {}).get("ranking"),
    }
    write_json(out_dir / "comparison.json", comparison)
    md = ["# Demo comparison (synthetic example)", "",
          "| Metric | Naive: first candidate verbatim | Skill: audited + revised |",
          "| --- | ---: | ---: |"]
    keys = ["plan_id", "rubric_score", "elements_ok", "major_defects", "minor_defects", "cost_total",
            "budget_cap", "budget_overrun", "time_hours", "time_cap_hours", "auto_changes"]
    for k in keys:
        a = naive.get(k, "-") if naive else "-"
        b = skill.get(k, "-") if skill else "-"
        md.append("| %s | %s | %s |" % (k, a, b))
    md.append("")
    md.append("- verify ok: %s" % report["ok"])
    md.append("- candidate ranking: %s" % json.dumps(comparison["candidate_ranking"], ensure_ascii=False))
    md.append("")
    md.append("> 自造合成案例，仅用于演示流程与算术；不代表官方评分。")
    (out_dir / "comparison.md").write_text("\n".join(md) + "\n", encoding="utf8", newline="\n")
    print(json.dumps(comparison, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def cmd_version(args):
    print(json.dumps({"skill": "experiment-plans", "tool": "plan_tool.py", "version": L.TOOL_VERSION,
                      "plan_schema": L.PLAN_SCHEMA, "result_schema": L.RESULT_SCHEMA,
                      "elements": list(L.ELEMENTS), "python": sys.version.split()[0]}, ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="experiment-plans: audit, revise and verify experimental plans")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("inspect")
    p.add_argument("case")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("solve")
    p.add_argument("case")
    p.add_argument("--out", required=True)
    p.add_argument("--work", default=None)
    p.set_defaults(func=cmd_solve)
    p = sub.add_parser("audit")
    p.add_argument("plan")
    p.add_argument("case")
    p.set_defaults(func=cmd_audit)
    p = sub.add_parser("verify")
    p.add_argument("result")
    p.add_argument("case")
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("demo")
    p.add_argument("out")
    p.set_defaults(func=cmd_demo)
    p = sub.add_parser("version")
    p.set_defaults(func=cmd_version)
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
