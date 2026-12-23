#!/usr/bin/env python3
"""CLI for the fidelity rewrite workbench: inspect, plan, draft, assemble, verify, contract, demo."""
from __future__ import annotations

import argparse
import io
import platform
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rw_io import (CaseError, brief_case, load_case, load_drafts, load_json_file, load_policy, sha256_bytes, write_json)
from rw_protect import protection_snapshot
from rw_result import GROUP_CODES, GROUP_ORDER, build_result, protected_count, summarize_result
from rw_rewrite import rewrite_case
from rw_tells import CATALOG_VERSION, analyze, directive_groups, rhythm_profile
from rw_verify import KEEP_HINT_RE, check_contract, drafts_from_result, verify_case


def _rewrite_steps(ana: dict, can_keep: bool) -> list[str]:
    steps: list[str] = []
    if can_keep and not ana["hits"]:
        steps.append("原稿未检出指定 AI 特征：可原样保留，并在 result 中说明保留理由。")
    for g in directive_groups(ana):
        steps.append(f"[{g['label']}] {'；'.join(g['directives'])}")
    if not steps:
        steps.append("未命中规则特征：只核对事实与表达顺畅度，必要时轻改或原样保留。")
    steps.append("逐项满足 highlights：每个高亮表达都要在改稿中被改写、删除或合并；确需原样保留的必须命中 keep 提示并在 result 中说明理由，否则 verify 报 W_HIGHLIGHT_UNCHANGED。")
    steps.append("改写时逐项保留 protections.hard 与 protections.soft：数字与单位、公式与等式、行内代码、链接/DOI、引文及其相邻主张、引语、定位、缩写/配置术语、研究状态、限定、否定及其类型、方向与范围量词、因果/结果/转折连接、适用边界、条件、比较基准、示例、序次。")
    steps.append("guarded/polish 规则稿只是保真下限与回退稿；必须按 directives 逐段人工重写 drafts.json，不得照抄规则稿，再运行 verify / assemble。")
    steps.append("改完运行 verify：无 F_* 失败项才可交付；仍有 W_* 复核项时写入 uncertainties 并逐条复核。")
    return steps


def build_plan(case: dict, policy: dict) -> dict:
    lang = case.get("language")
    targets = []
    for t in case["targets"]:
        ana = analyze(t["paragraph"], lang)
        snap = protection_snapshot(t["paragraph"], policy.get("extra_terms", []))
        highlight_goals = []
        for hl in t["highlights"]:
            idx = t["paragraph"].find(hl)
            rules: list[str] = []
            if idx >= 0:
                for h in ana["hits"]:
                    if h["start"] < idx + len(hl) and h["end"] > idx and h["rule"] not in rules:
                        rules.append(h["rule"])
            highlight_goals.append({"text": hl, "rules": rules, "matched": bool(rules)})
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
            "highlight_goals": highlight_goals,
            "rhythm": rhythm_profile(t["paragraph"], lang),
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
        "policy_version": policy.get("policy_version", "rw-policy-v3"),
        "source": case["source"],
        "quality_bar": [
            "不新增数字、引文、因果或断言强度；不删限定、否定、边界与比较方向",
            "每个 highlights 表达都在改稿中被处理（改写/删除/合并），原样保留须命中 keep 提示并说明理由",
            "句长与句首有变化（参考 targets[].rhythm），避免连续同构长句与套话开头",
            "长度保持率不低于 policy.length_ratio_min，信息保持率不低于 content_recall_min",
            "交付前运行 rewrite.py verify：F_* 必须为 0，W_* 逐条复核并写入 uncertainties",
        ],
        "targets": targets,
        "warnings": case.get("warnings", []),
        "note": "本文件是改写计划，不是交付答案。按 targets[].directives、highlight_goals 与 protections 逐段撰写替换稿；guarded/polish 规则稿仅为保真下限，再用 assemble/verify 核对。",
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
        "pass_rate": round(v["counts"]["pass"] / n, 3),
        "fail_items": sum(len(r["failures"]) for r in rs),
        "warn_items": sum(len(r["warnings"]) for r in rs),
        "hits_before": sum(len(r["hits_before"]) for r in rs),
        "hits_after": sum(len(r["hits_after"]) for r in rs),
        "tell_before_mean": round(sum(r["tell_before"] for r in rs) / n, 1),
        "tell_after_mean": round(sum(r["tell_after"] for r in rs) / n, 1),
        "protected_total": sum(protected_count(r["facts"], r["claims"]) for r in rs),
        "content_recall_mean": round(sum((r["content"]["recall"] if r["rewrite"].strip() else 0.0) for r in rs) / n, 3),
        "information_recall_mean": round(sum(r["information"]["recall"] for r in rs) / n, 3),
        "highlight_resolved": sum((r.get("highlights") or {}).get("resolved", 0) for r in rs),
        "highlight_total": sum((r.get("highlights") or {}).get("total", 0) for r in rs),
        "length_ratio_mean": round(sum(r["length_ratio"] for r in rs) / n, 3),
        "edits_mean": round(sum(r["edit_map"]["edits_total"] for r in rs) / n, 1),
        "max_protected_touch": max((r["edit_map"]["stats"]["protected_touch_count"] for r in rs), default=0),
    }


def _print_table(title: str, rows: list[dict]) -> None:
    print(f"== {title} ==")
    print(f"{'方法':<20}{'通过':>4}{'复核':>4}{'失败':>4}  {'tell均值(前→后)':<18}{'命中(前→后)':<12}{'信息保持':>8}{'失败项':>6}{'警告项':>6}")
    for r in rows:
        print(f"{r['method']:<20}{r['pass']:>4}{r['needs_review']:>4}{r['fail']:>4}  "
              f"{str(r['tell_before_mean']) + ' → ' + str(r['tell_after_mean']):<18}"
              f"{str(r['hits_before']) + ' → ' + str(r['hits_after']):<12}{r['information_recall_mean']:>8}"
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
        hls = r.get("highlights") or {}
        print(f"  {r['target_id']} [{r['verdict']}] tell {r['tell_before']}→{r['tell_after']} | 高亮 {hls.get('resolved', 0)}/{hls.get('total', 0)} | 失败: {fails} | 警告: {warns}")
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


_INPUT_PRIORITY = {".json": 0, ".docx": 1, ".md": 2, ".markdown": 3, ".txt": 4}
_SKIP_NAME_RE = re.compile(r"(?:^drafts|^notes|notes\.json$|drafts\.json$|^result|^verify_|^plan_|^run_record|^output)", re.I)


def _candidate_files(dirpath: Path) -> list[Path]:
    out = []
    for p in sorted(dirpath.iterdir()):
        if not p.is_file():
            continue
        if p.suffix.lower() not in _INPUT_PRIORITY:
            continue
        if _SKIP_NAME_RE.search(p.name):
            continue
        out.append(p)
    out.sort(key=lambda x: (_INPUT_PRIORITY.get(x.suffix.lower(), 9), x.name.lower()))
    return out


def discover_input(path: Path) -> tuple[Path, list[str]]:
    warns: list[str] = []
    if path.is_file():
        return path, warns
    if not path.is_dir():
        raise CaseError("E_FILE", f"输入路径不存在: {path.name or path}")
    preferred = ("case.json", "input.json", "case.docx", "input.docx", "case.md", "case.txt")
    cands = _candidate_files(path)
    for name in preferred:
        cand = path / name
        if cand.is_file():
            others = [x.name for x in cands if x.name != name]
            if others:
                warns.append(f"W_MULTI_INPUT: 目录中另有候选材料 {', '.join(others[:4])}，已按优先级选择 {name}")
            return cand, warns
    if not cands:
        raise CaseError("E_FILE", f"输入目录 {path.name or '.'} 中没有可识别的 case.json/docx/md/txt 材料")
    if len(cands) > 1:
        warns.append(f"W_MULTI_INPUT: 目录中有 {len(cands)} 个候选材料，已按类型优先级与文件名选择 {cands[0].name}")
    return cands[0], warns


def discover_notes(input_path: Path, workdir: Path) -> Path | None:
    seen = set()
    for base in (workdir, input_path.parent):
        key = str(base.resolve())
        if key in seen:
            continue
        seen.add(key)
        for name in ("notes.json", "case_notes.json", "edit_notes.json"):
            cand = base / name
            if cand.is_file():
                return cand
    return None


def cmd_run(args) -> int:
    policy = load_policy(args.policy)
    workdir = Path(args.work)
    out_path = Path(args.output)
    inp, warns = discover_input(Path(args.input))
    notes_path = Path(args.notes) if args.notes else discover_notes(inp, workdir)
    case = load_case(inp, notes=notes_path, case_id=args.case_id)
    for w in warns:
        if w not in case["warnings"]:
            case["warnings"].append(w)
    plan_path = write_json(build_plan(case, policy), workdir / "plan.json")
    drafts: dict[str, str] = {}
    drafts_path = None
    drafts_source = "none"
    if args.drafts:
        drafts_path = Path(args.drafts)
        drafts = load_drafts(drafts_path, case["case_id"])
        drafts_source = "explicit"
    else:
        for cand in (workdir / "drafts.json", inp.parent / "drafts.json"):
            if cand.is_file():
                try:
                    drafts = load_drafts(cand, case["case_id"])
                    drafts_path = cand
                    drafts_source = "auto"
                    break
                except CaseError as exc:
                    drafts_source = "auto_invalid:" + exc.code
    if not drafts:
        drafts = rewrite_case(case, "polish", policy)["drafts"]
        drafts_source = drafts_source + "+polish_generated" if drafts_source.startswith("auto_invalid") else "polish_generated"
    write_json({"case_id": case["case_id"], "source": drafts_source, "drafts": drafts}, workdir / "drafts_used.json")
    obj = build_result(case, drafts, policy, fallback=args.fallback, source_cmd="rewrite.py run")
    result_path = write_json(obj, out_path)
    result_bytes = out_path.read_bytes()
    summary = obj["result"]["summary"]
    record = {
        "tool": "writing-rewrite",
        "command": "rewrite.py run",
        "case_id": case["case_id"],
        "input": {"name": inp.name, "kind": case["source"]["kind"], "sha256": case["source"]["sha256"]},
        "wrapper": case["source"].get("wrapper"),
        "notes": notes_path.name if notes_path else None,
        "policy_version": policy.get("policy_version"),
        "catalog": CATALOG_VERSION,
        "drafts": {"source": drafts_source, "file": drafts_path.name if drafts_path else None},
        "fallback": args.fallback,
        "config": {"policy_version": policy.get("policy_version"), "catalog": CATALOG_VERSION, "fallback": args.fallback,
                   "input": inp.name, "notes": notes_path.name if notes_path else None},
        "process": {"steps": ["inspect", "plan", "drafts", "assemble", "contract"], "command": "rewrite.py run",
                    "deterministic": True, "randomness": "none (deterministic)", "external_lookup": False},
        "runtime": {"python": platform.python_version(), "implementation": platform.python_implementation(), "platform": sys.platform},
        "model": {"name": None, "note": "脚本不调用模型；由执行代理在复跑记录中填写模型名或人工操作者"},
        "operator": None,
        "output": {
            "name": out_path.name, "sha256": sha256_bytes(result_bytes), "status": obj["status"],
            "counts": obj["status_detail"]["counts"],
            "summary": {k: summary.get(k) for k in ("tell_before_mean", "tell_after_mean", "tell_drop_ratio_mean", "fidelity_pass_rate", "information_recall_mean", "edits_total", "protected_touch_total", "highlight_total", "highlight_resolved", "highlight_unresolved")},
        },
        "evidence": {"plan": "plan.json", "drafts_used": "drafts_used.json", "result": out_path.name, "result_sha256": sha256_bytes(result_bytes), "run_record": "run_record.json"},
        "status": obj["status"],
        "steps": ["inspect", "plan", "drafts", "assemble", "contract"],
        "warnings": case.get("warnings", []),
        "uncertainties": sorted({u["code"] for u in obj.get("uncertainties", [])}),
        "missing": {"human_drafts": bool(drafts_path), "pending_review_targets": [d["id"] for d in obj["result"]["deliverables"] if d["verdict"] != "pass"],
                    "note": "drafts.json 由执行代理按 plan 撰写" if drafts_path else "未提供人工 drafts.json：当前结果使用 polish 规则回退稿，仅为保真下限"},
        "deterministic": True,
        "external_lookup": False,
    }
    record_path = write_json(record, workdir / "run_record.json")
    print(summarize_result(obj))
    print(f"计划: {plan_path}")
    print(f"草稿: {drafts_path.name if drafts_path else '(polish 规则回退稿自动生成)'} [{drafts_source}]")
    print(f"结果: {result_path} ({obj['status']})")
    print(f"运行记录: {record_path}")
    if not drafts_path:
        print("提示: 未找到 drafts.json，已使用 polish 规则回退稿（仅保真下限）；请按 plan.json 撰写 drafts.json 后重跑 run，再用 verify 核对。")
    if summary["fail"] or summary["needs_review"]:
        print("提示: 按 unresolved 修订 drafts.json 后重跑 run；逐处改动见 deliverables[].edit_map。")
    return 0


def _write_docx_bytes(case: dict) -> bytes:
    def run(text: str, hl: bool = False) -> str:
        rpr = '<w:rPr><w:highlight w:val="yellow"/></w:rPr>' if hl else ''
        return f'<w:r>{rpr}<w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r>'
    paras = []
    for t in case["targets"]:
        text = t["paragraph"]
        pieces = [run(t["id"] + ": ")]
        cursor = 0
        for hl in sorted(t["highlights"], key=lambda h: text.find(h)):
            idx = text.find(hl, cursor)
            if idx < 0:
                continue
            if idx > cursor:
                pieces.append(run(text[cursor:idx]))
            pieces.append(run(hl, True))
            cursor = idx + len(hl)
        if cursor < len(text):
            pieces.append(run(text[cursor:]))
        paras.append('<w:p>' + ''.join(pieces) + '</w:p>')
    for lp in case["locked_paragraphs"]:
        paras.append('<w:p>' + run(lp["text"]) + '</w:p>')
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + ''.join(paras) + '</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("word/document.xml", date_time=(2024, 1, 1, 0, 0, 0))
        zf.writestr(info, xml.encode("utf-8"))
    return buf.getvalue()


def _docx_roundtrip(out: Path, src_case: dict, curated: dict, policy: dict) -> tuple[dict, list[str]]:
    problems: list[str] = []
    rt_dir = out / "roundtrip"
    rt_dir.mkdir(parents=True, exist_ok=True)
    docx_file = rt_dir / "manuscript with space.docx"
    docx_file.write_bytes(_write_docx_bytes(src_case))
    wrapper = {
        "docx": docx_file.name, "case_id": src_case["case_id"], "language": src_case["language"],
        "title": src_case["title"], "instructions": src_case["instructions"],
        "notes": {t["id"]: t["note"] for t in src_case["targets"]},
    }
    wrapper_file = write_json(wrapper, rt_dir / "case_wrapper.json")
    rt_case = load_case(wrapper_file)
    checks = {
        "wrapper_resolved": rt_case["source"]["kind"] == "docx" and rt_case["source"].get("wrapper") == "case_wrapper.json",
        "case_id": rt_case["case_id"] == src_case["case_id"],
        "language": rt_case["language"] == src_case["language"],
        "target_ids": [t["id"] for t in rt_case["targets"]] == [t["id"] for t in src_case["targets"]],
        "paragraphs": all(a["paragraph"] == b["paragraph"] for a, b in zip(rt_case["targets"], src_case["targets"])),
        "highlights": all(a["highlights"] == b["highlights"] for a, b in zip(rt_case["targets"], src_case["targets"])),
        "notes": all(a["note"] == b["note"] for a, b in zip(rt_case["targets"], src_case["targets"])),
        "locked": len(rt_case["locked_paragraphs"]) == len(src_case["locked_paragraphs"]) and all(a["text"] == b["text"] for a, b in zip(rt_case["locked_paragraphs"], src_case["locked_paragraphs"])),
    }
    rv = verify_case(rt_case, curated, policy)
    checks["curated_pass"] = rv["counts"]["pass"] == len(src_case["targets"]) and rv["counts"]["fail"] == 0 and rv["counts"]["needs_review"] == 0
    rt_obj = build_result(rt_case, curated, policy, source_cmd="rewrite.py assemble <docx-wrapper> <drafts:curated> <out>")
    checks["contract_ok"] = not check_contract(rt_obj, rt_case, policy) and rt_obj["status"] == "成功"
    for k, val in checks.items():
        if not val:
            problems.append(f"docx_roundtrip.{k}")
    return checks, problems


def cmd_demo(args) -> int:
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    assets = Path(__file__).resolve().parent.parent / "assets"
    policy = load_policy(assets / "policy.json")
    curated_all = load_json_file(assets / "demo_drafts.json")
    flawed_zh = load_json_file(assets / "demo_drafts_flawed.json")
    flawed_more = load_json_file(assets / "demo_drafts_flawed_more.json")
    specs = [
        ("demo_case_zh.json", "zh", flawed_zh, ()),
        ("demo_case_en.json", "en", None, ()),
        ("demo_case_adv.json", "adv", flawed_more.get("SYN-ADV-01"), ("F_EXAMPLE_ERASED", "F_CONDITION_DROPPED", "F_COMPARATOR_DROPPED", "F_ORDER_REVERSED", "F_CITATION_MOVED")),
        ("demo_case_stress.json", "stress", flawed_more.get("SYN-STRESS-01"), ("F_CN_NUM_MISSING", "F_QUOTE_CHANGED", "F_CONDITION_DROPPED", "F_ORDER_REVERSED", "F_DEFINITION_DROPPED", "F_NUMBER_MISSING", "F_CITATION_MOVED")),
    ]
    summary_rows = []
    expected_checks = []
    ok = True
    loaded = {}
    for name, tag, flawed, expected in specs:
        case = load_case(assets / name)
        loaded[tag] = case
        write_json(case, out / f"case_{tag}.json")
        write_json(build_plan(case, policy), out / f"plan_{tag}.json")
        rows = []
        curated = curated_all.get(case["case_id"], {})
        methods = [("identity", rewrite_case(case, "identity", policy)["drafts"]),
                   ("naive", rewrite_case(case, "naive", policy)["drafts"]),
                   ("guarded", rewrite_case(case, "guarded", policy)["drafts"]),
                   ("polish", rewrite_case(case, "polish", policy)["drafts"])]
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
        entry = {"case_id": case["case_id"], "expected": sorted(expected), "observed": [], "missing": []}
        if flawed:
            fv = verify_case(case, flawed, policy)
            write_json(make_report(case["case_id"], "flawed", fv), out / f"verify_{tag}_flawed.json")
            rows.append(_row("flawed", fv))
            observed = sorted({x["code"] for r in fv["results"] for x in r["failures"]})
            missing = sorted(set(expected) - set(observed))
            entry["observed"] = observed
            entry["missing"] = missing
            if fv["counts"]["fail"] == 0 or missing:
                ok = False
            fb = build_result(case, flawed, policy, fallback="guarded", source_cmd="rewrite.py assemble <input> <drafts:flawed> <out> --fallback guarded")
            write_json(fb, out / f"result_{tag}_fallback.json")
            fb_v = verify_case(case, drafts_from_result(fb), policy)
            write_json(make_report(case["case_id"], "flawed+guarded回退", fb_v), out / f"verify_{tag}_fallback.json")
            rows.append(_row("flawed+guarded回退", fb_v))
            if fb_v["counts"]["fail"] != 0:
                ok = False
            expected_checks.append(entry)
        _print_table(f"{case['case_id']}（虚构合成示例，不代表官方评分）", rows)
        summary_rows.append({
            "case_id": case["case_id"], "language": case["language"], "targets": len(case["targets"]),
            "locked_paragraphs": len(case["locked_paragraphs"]), "rows": rows,
        })
    rt_checks, rt_problems = _docx_roundtrip(out, loaded["adv"], curated_all.get(loaded["adv"]["case_id"], {}), policy)
    if rt_problems:
        ok = False
        print("docx 往返检查未通过: " + ", ".join(rt_problems))
    else:
        print("docx 往返检查: 通过（包装 JSON 引用带空格路径的 docx + notes 元数据，目标逐字一致且 curated 全部通过）")
    write_json({
        "note": "全部为自造虚构合成示例，不代表官方评分。",
        "catalog": CATALOG_VERSION,
        "policy_version": policy.get("policy_version"),
        "cases": summary_rows,
        "checks": {"flawed_expected_fail_codes": expected_checks, "docx_roundtrip": rt_checks},
    }, out / "demo_summary.json")
    print(f"输出目录: {out}")
    print("说明: identity=原样不动；naive=无条件删套话+近义词替换；guarded=带保护检查的规则回退稿；polish=在 guarded 上做安全的去冗词润色（仍为下限）；curated=按编辑目标撰写并经 verify 的示例稿；flawed=植入缺陷的草稿；flawed+guarded回退=assemble --fallback guarded。")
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
    p = sub.add_parser("draft", help="用确定性规则生成草稿（polish 为默认的保真下限稿）")
    p.add_argument("input")
    p.add_argument("out")
    p.add_argument("--mode", default="polish", choices=["identity", "naive", "guarded", "polish"])
    p.add_argument("--policy")
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p = sub.add_parser("assemble", help="核对草稿并组装 result.json（含全部契约字段）")
    p.add_argument("input")
    p.add_argument("drafts")
    p.add_argument("out")
    p.add_argument("--policy")
    p.add_argument("--fallback", choices=["guarded", "polish"], default=None)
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
    p = sub.add_parser("run", help="一键运行：自动发现输入、notes 与 drafts，输出计划、结果与运行记录")
    p.add_argument("--input", default="/input")
    p.add_argument("--output", default="/app/output/result.json")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--policy")
    p.add_argument("--notes")
    p.add_argument("--case-id", dest="case_id")
    p.add_argument("--drafts", default=None)
    p.add_argument("--fallback", choices=["guarded", "polish"], default=None)
    p = sub.add_parser("demo", help="在内置虚构样例上运行完整对照")
    p.add_argument("outdir")
    args = parser.parse_args(argv)
    handlers = {
        "inspect": cmd_inspect, "plan": cmd_plan, "draft": cmd_draft, "assemble": cmd_assemble,
        "verify": cmd_verify, "contract": cmd_contract, "run": cmd_run, "demo": cmd_demo,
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
