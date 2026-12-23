#!/usr/bin/env python3
"""CLI for the fidelity rewrite workbench: inspect, plan, draft, assemble, verify, contract, demo."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rw_io import (CaseError, brief_case, load_case, load_drafts, load_json_file, load_policy, write_json)
from rw_protect import protection_snapshot
from rw_result import GROUP_CODES, GROUP_ORDER, build_result, summarize_result
from rw_rewrite import rewrite_case
from rw_tells import CATALOG_VERSION, analyze, directive_groups
from rw_verify import KEEP_HINT_RE, check_contract, drafts_from_result, verify_case


def _rewrite_steps(ana: dict, can_keep: bool) -> list[str]:
    steps: list[str] = []
    if can_keep and not ana["hits"]:
        steps.append("原稿未检出指定 AI 特征：可原样保留，并在 result 中说明保留理由。")
    for g in directive_groups(ana):
        steps.append(f"[{g['label']}] {'；'.join(g['directives'])}")
    if not steps:
        steps.append("未命中规则特征：只核对事实与表达顺畅度，必要时轻改或原样保留。")
    steps.append("改写时逐项保留 protections.hard 与 protections.soft：数字与单位、引文及其相邻主张、引语、研究状态、限定、否定、方向与范围量词。")
    steps.append("改完运行 verify：无 F_* 失败项才可交付；仍有 W_* 复核项时写入 uncertainties。")
    return steps


def build_plan(case: dict, policy: dict) -> dict:
    lang = case.get("language")
    targets = []
    for t in case["targets"]:
        ana = analyze(t["paragraph"], lang)
        snap = protection_snapshot(t["paragraph"], policy.get("extra_terms", []))
        score = ana["score"]
        keep_hint = bool(t["note"] and KEEP_HINT_RE.search(t["note"]))
        can_keep = (not ana["hits"]) or score <= float(policy.get("keep_threshold", 8.0)) or (keep_hint and score <= float(policy.get("keep_hint_threshold", 18.0)))
        targets.append({
            "id": t["id"],
            "note": t["note"],
            "highlights": t["highlights"],
            "paragraph": t["paragraph"],
            "keep_allowed": can_keep,
            "keep_hint_in_note": keep_hint,
            "tell": {
                "score": score, "units": ana["units"], "by_category": ana["by_category"],
                "hits": [{"rule": h["rule"], "category": h["category"], "match": h["match"], "weight": h["weight"],
                          "deletable": h["deletable"], "swap": h["swap"], "directive": h["directive"]} for h in ana["hits"]],
            },
            "protections": snap,
            "directives": directive_groups(ana),
            "rewrite_steps": _rewrite_steps(ana, can_keep),
        })
    return {
        "case_id": case["case_id"],
        "language": lang,
        "catalog": CATALOG_VERSION,
        "policy_version": policy.get("policy_version", "rw-policy-v1"),
        "source": case["source"],
        "targets": targets,
        "warnings": case.get("warnings", []),
        "note": "本文件是改写计划，不是交付答案。按 targets[].directives 与 protections 逐段撰写替换稿，再用 assemble/verify 核对。",
    }


def make_report(case_id: str, method: str, v: dict) -> dict:
    return {
        "case_id": case_id,
        "method": method,
        "counts": v["counts"],
        "targets": [{
            "id": r["target_id"], "verdict": r["verdict"], "kept": r["kept"],
            "tell_before": r["tell_before"], "tell_after": r["tell_after"],
            "length_ratio": r["length_ratio"], "content_recall": r["content"]["recall"],
            "failures": [f"{x['code']}: {x['detail']}" for x in r["failures"]],
            "warnings": [f"{x['code']}: {x['detail']}" for x in r["warnings"]],
        } for r in v["results"]],
        "notes": v["notes"],
    }


def _row(method: str, v: dict) -> dict:
    rs = v["results"]
    n = len(rs) or 1
    return {
        "method": method,
        "pass": v["counts"]["pass"], "needs_review": v["counts"]["needs_review"],
        "fail": v["counts"]["fail"], "kept": v["counts"]["kept"],
        "fail_items": sum(len(r["failures"]) for r in rs),
        "warn_items": sum(len(r["warnings"]) for r in rs),
        "tell_before_mean": round(sum(r["tell_before"] for r in rs) / n, 1),
        "tell_after_mean": round(sum(r["tell_after"] for r in rs) / n, 1),
        "content_recall_mean": round(sum((r["content"]["recall"] if r["rewrite"].strip() else 0.0) for r in rs) / n, 3),
        "length_ratio_mean": round(sum(r["length_ratio"] for r in rs) / n, 3),
    }


def _print_table(title: str, rows: list[dict]) -> None:
    print(f"== {title} ==")
    print(f"{'方法':<20}{'通过':>4}{'复核':>4}{'失败':>4}  {'tell均值(前→后)':<18}{'内容保持':>8}{'失败项':>6}{'警告项':>6}")
    for r in rows:
        print(f"{r['method']:<20}{r['pass']:>4}{r['needs_review']:>4}{r['fail']:>4}  "
              f"{str(r['tell_before_mean']) + ' → ' + str(r['tell_after_mean']):<18}{r['content_recall_mean']:>8}"
              f"{r['fail_items']:>6}{r['warn_items']:>6}")


def cmd_inspect(args) -> int:
    case = load_case(args.input, notes=args.notes, case_id=args.case_id)
    print(brief_case(case))
    return 0


def cmd_plan(args) -> int:
    policy = load_policy(args.policy)
    case = load_case(args.input, notes=args.notes, case_id=args.case_id)
    plan = build_plan(case, policy)
    path = write_json(plan, args.out)
    print(f"case_id={case['case_id']} 已写改写计划: {path}")
    for t in plan["targets"]:
        p = t["protections"]
        print(f"  {t['id']}: tell={t['tell']['score']} 命中={len(t['tell']['hits'])} 可保留={t['keep_allowed']} | "
              f"数字={len(p['hard']['numbers'])} 引文={len(p['hard']['citations'])} 引语={len(p['hard']['quotes'])} "
              f"术语={len(p['hard']['terms'])} 计划标记={len(p['soft']['modality']['plan'])} 限定={len(p['soft']['hedges'])} 否定={len(p['soft']['negations'])}")
    return 0


def cmd_draft(args) -> int:
    policy = load_policy(args.policy)
    case = load_case(args.input, notes=args.notes, case_id=args.case_id)
    obj = rewrite_case(case, args.mode, policy)
    path = write_json(obj, args.out)
    print(f"case_id={case['case_id']} mode={args.mode} 草稿已写入: {path}")
    for tid, text in obj["drafts"].items():
        print(f"  {tid}: {len(text)} 字 | 操作 {len(obj['operations'][tid])} | 跳过 {len(obj['skipped'][tid])}")
    return 0


def cmd_assemble(args) -> int:
    policy = load_policy(args.policy)
    case = load_case(args.input, notes=args.notes, case_id=args.case_id)
    drafts = load_drafts(args.drafts, case["case_id"])
    obj = build_result(case, drafts, policy, fallback=args.fallback, source_cmd="rewrite.py assemble")
    path = write_json(obj, args.out)
    print(summarize_result(obj))
    print(f"已写: {path}")
    return 0


def cmd_verify(args) -> int:
    policy = load_policy(args.policy)
    case = load_case(args.input, notes=args.notes, case_id=args.case_id)
    raw = load_json_file(args.drafts)
    contract_ok = True
    if isinstance(raw, dict) and "result" in raw and "case_id" in raw:
        problems = check_contract(raw, case, policy)
        if problems:
            contract_ok = False
            print("契约问题:")
            for p in problems:
                print("  - " + p)
        else:
            print("契约自检: 通过")
        drafts = drafts_from_result(raw)
    else:
        drafts = load_drafts(raw, case["case_id"])
    v = verify_case(case, drafts, policy)
    for r in v["results"]:
        fails = "；".join(f"{x['code']}: {x['detail']}" for x in r["failures"]) or "无"
        warns = "；".join(f"{x['code']}: {x['detail']}" for x in r["warnings"]) or "无"
        print(f"  {r['target_id']} [{r['verdict']}] tell {r['tell_before']}→{r['tell_after']} | 失败: {fails} | 警告: {warns}")
    for note in v["notes"]:
        print("  提示: " + note)
    c = v["counts"]
    print(f"合计: targets={c['targets']} pass={c['pass']} needs_review={c['needs_review']} fail={c['fail']} kept={c['kept']}")
    if not contract_ok:
        return 1
    return 0 if (c["fail"] == 0 and c["needs_review"] == 0) else 1


def cmd_contract(args) -> int:
    policy = load_policy(args.policy)
    case = load_case(args.input_path) if args.input_path else None
    obj = load_json_file(args.result)
    problems = check_contract(obj, case, policy)
    if problems:
        print("契约自检未通过:")
        for p in problems:
            print("  - " + p)
        return 1
    print(f"契约自检通过: case_id={obj.get('case_id')} status={obj.get('status')} deliverables={len(obj.get('result', {}).get('deliverables', []))}")
    return 0


def cmd_demo(args) -> int:
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    assets = Path(__file__).resolve().parent.parent / "assets"
    policy = load_policy(assets / "policy.json")
    curated_all = load_json_file(assets / "demo_drafts.json")
    flawed_zh = load_json_file(assets / "demo_drafts_flawed.json")
    summary_rows = []
    ok = True
    for name in ("demo_case_zh.json", "demo_case_en.json"):
        case = load_case(assets / name)
        tag = "zh" if case["language"] == "zh" else "en"
        write_json(case, out / f"case_{tag}.json")
        write_json(build_plan(case, policy), out / f"plan_{tag}.json")
        rows = []
        curated = curated_all.get(case["case_id"], {})
        methods = [("identity", rewrite_case(case, "identity", policy)["drafts"]),
                   ("naive", rewrite_case(case, "naive", policy)["drafts"]),
                   ("guarded", rewrite_case(case, "guarded", policy)["drafts"])]
        for method, drafts in methods:
            v = verify_case(case, drafts, policy)
            write_json(make_report(case["case_id"], method, v), out / f"verify_{tag}_{method}.json")
            obj = build_result(case, drafts, policy, source_cmd=f"rewrite.py assemble <input> <drafts:{method}> <out>")
            write_json(obj, out / f"result_{tag}_{method}.json")
            rows.append(_row(method, v))
        v = verify_case(case, curated, policy)
        write_json(make_report(case["case_id"], "curated", v), out / f"verify_{tag}_curated.json")
        obj = build_result(case, curated, policy, source_cmd="rewrite.py assemble <input> <drafts:curated> <out>")
        write_json(obj, out / f"result_{tag}_curated.json")
        rows.append(_row("curated", v))
        if v["counts"]["fail"] or v["counts"]["needs_review"] or obj["status"] != "成功":
            ok = False
        if tag == "zh":
            fv = verify_case(case, flawed_zh, policy)
            write_json(make_report(case["case_id"], "flawed", fv), out / f"verify_{tag}_flawed.json")
            rows.append(_row("flawed", fv))
            if fv["counts"]["fail"] == 0:
                ok = False
            fb = build_result(case, flawed_zh, policy, fallback="guarded", source_cmd="rewrite.py assemble <input> <drafts:flawed> <out> --fallback guarded")
            write_json(fb, out / f"result_{tag}_fallback.json")
            fb_v = verify_case(case, drafts_from_result(fb), policy)
            write_json(make_report(case["case_id"], "flawed+guarded回退", fb_v), out / f"verify_{tag}_fallback.json")
            rows.append(_row("flawed+guarded回退", fb_v))
            if fb_v["counts"]["fail"] != 0:
                ok = False
        _print_table(f"{case['case_id']}（虚构合成示例，不代表官方评分）", rows)
        summary_rows.append({"case_id": case["case_id"], "rows": rows})
    write_json({"note": "全部为自造虚构合成示例，不代表官方评分。", "cases": summary_rows}, out / "demo_summary.json")
    print(f"输出目录: {out}")
    print("说明: identity=原样不动；naive=无条件删套话+近义词替换；guarded=带保护检查的规则回退稿；curated=按编辑目标撰写并经 verify 的示例稿；flawed=植入缺陷的草稿；flawed+guarded回退=assemble --fallback guarded。")
    return 0 if ok else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="rewrite.py", description="科研写作保真改写工作台：诊断、改写计划、规则草稿、核对与契约检查")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect", help="读取并规范化输入，打印目标与警告")
    p.add_argument("input")
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p = sub.add_parser("plan", help="输出逐段诊断与保护项改写计划")
    p.add_argument("input")
    p.add_argument("out")
    p.add_argument("--policy")
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p = sub.add_parser("draft", help="用确定性规则生成草稿")
    p.add_argument("input")
    p.add_argument("out")
    p.add_argument("--mode", default="guarded", choices=["identity", "naive", "guarded"])
    p.add_argument("--policy")
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p = sub.add_parser("assemble", help="核对草稿并组装 result.json（含全部契约字段）")
    p.add_argument("input")
    p.add_argument("drafts")
    p.add_argument("out")
    p.add_argument("--policy")
    p.add_argument("--fallback", choices=["guarded"], default=None)
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p = sub.add_parser("verify", help="核对草稿或 result.json")
    p.add_argument("input")
    p.add_argument("drafts")
    p.add_argument("--policy")
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p = sub.add_parser("contract", help="只检查 result.json 的契约字段")
    p.add_argument("result")
    p.add_argument("--input", dest="input_path", default=None)
    p.add_argument("--policy")
    p = sub.add_parser("demo", help="在内置虚构样例上运行完整对照")
    p.add_argument("outdir")
    args = parser.parse_args(argv)
    handlers = {
        "inspect": cmd_inspect, "plan": cmd_plan, "draft": cmd_draft, "assemble": cmd_assemble,
        "verify": cmd_verify, "contract": cmd_contract, "demo": cmd_demo,
    }
    try:
        return handlers[args.cmd](args)
    except CaseError as exc:
        print(f"错误[{exc.code}]: {exc.message}")
        return 2
    except ValueError as exc:
        print(f"错误[E_VALUE]: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
