"""Command line entry for the writing-context skill (stdlib only, offline, deterministic)."""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from wc_auto import auto_decisions, format_auto, merge_decisions
from wc_build import build, load_decisions
from wc_check import check_result, format_findings
from wc_context import build_worksheet, format_digest
from wc_demo import run_demo
from wc_io import dump_json, load_json, write_text, read_text
from wc_io_candidates import (contract_top_fields, extract_candidates, extract_notes,
                              extract_scope, find_contract, requirements_doc)

SKILL_DIR = HERE.parent
ASSETS = SKILL_DIR / "assets"


def _fail(msg):
    sys.stderr.write("ERROR: " + msg + "\n")
    return 2


def _read_json(path, label):
    p = Path(path)
    if not p.exists():
        raise ValueError("%s 文件不存在: %s" % (label, path))
    try:
        return load_json(p)
    except Exception as exc:
        raise ValueError("%s 不是合法 JSON (%s): %s" % (label, path, exc))


def _load_case(path):
    obj = _read_json(path, "case")
    if not isinstance(obj, dict):
        raise ValueError("case 顶层必须是 JSON 对象: %s" % path)
    return obj


_SKIP_DIRS = ("common", "output", "outputs", "template", "templates")


def _find_case_files(root):
    for pat in ("*/input.json", "*/case.json", "*/*/input.json", "*/*/case.json",
                "*/*/*/input.json", "*/*/*/case.json", "*/*/*/*/input.json", "*/*/*/*/case.json"):
        try:
            hits = sorted(root.glob(pat))
        except OSError:
            hits = []
        hits = [h for h in hits if h.parent.name.lower() not in _SKIP_DIRS]
        if hits:
            return hits
    return []


def _resolve_case(path):
    p = Path(path)
    if p.is_dir():
        for name in ("case.json", "input.json"):
            if (p / name).is_file():
                return _load_case(p / name), p.resolve()
        hits = _find_case_files(p)
        if hits:
            return _load_case(hits[0]), hits[0].resolve().parent
        raise ValueError("目录中未找到 case.json/input.json: %s" % path)
    return _load_case(p), p.resolve().parent


def inspect_case(case, base_dir):
    import wc_io
    ms = wc_io.load_manuscript(case, base_dir)
    items, cwarn = extract_candidates(case, base_dir)
    scope = extract_scope(case)
    notes = extract_notes(case)
    contract = find_contract(case, base_dir)
    req = requirements_doc(base_dir)
    highlight_count = sum(len(p.get("highlights") or []) for p in ms["paragraphs"])
    lines = ["case_id: " + str(wc_io.find_case_id(case, base_dir)),
             "top-level keys: " + ", ".join(sorted(case.keys()))]
    lines.append("manuscript: source=%s format=%s paragraphs=%d chars=%d highlights=%d"
                 % (ms["source"], ms["format"], len(ms["paragraphs"]), len(ms["text"]), highlight_count))
    lines.append("candidates: %d  ids=%s" % (len(items), ", ".join(c["id"] for c in items) or "-"))
    if not items and highlight_count:
        lines.append("candidates fallback: %d Word highlights -> candidates in document order" % highlight_count)
    lines.append("scope: edit_scope=%d locked=%d" % (len(scope["edit_scope"]), len(scope["locked"])))
    for n in notes:
        lines.append("note[%s]: %s" % (n["key"], n["text"][:120].replace("\n", " ")))
    lines.append("contract: found=%s top_fields=%s" % (bool(contract), ", ".join(contract_top_fields(contract)) or "-"))
    if req:
        lines.append("requirements_doc: %s fields=%s judgment_fields=%s" % (req["file"], ",".join(req["fields"]) or "-", ",".join(req["judgment_fields"]) or "-"))
    for w in list(ms["warnings"]) + list(cwarn):
        lines.append("warning: " + str(w))
    return "\n".join(lines)


def verify_case(case_path, decisions_path, out_dir, worksheet_path=None):
    import tempfile
    case, base_dir = _resolve_case(case_path)
    decisions = _read_json(decisions_path, "decisions")
    ws = _read_json(worksheet_path, "worksheet") if worksheet_path else None
    out = Path(out_dir)
    target = out / "result.json"
    if not target.exists():
        raise ValueError("目标 result.json 不存在，无法核对: %s" % target)
    existing = read_text(target)
    with tempfile.TemporaryDirectory(prefix="wctx_verify_") as td:
        result_obj, report = build(case, decisions, worksheet=ws, base_dir=base_dir)
        dump_json(Path(td) / "result.json", result_obj)
        fresh = read_text(Path(td) / "result.json")
    if fresh == existing:
        return "verify OK: result.json 与重新构建的字节一致 (%d bytes); status=%s; candidates=%d" % (
            len(fresh.encode("utf-8")), result_obj.get("status"), report.get("candidate_total", 0))
    return "verify FAILED: result.json 与重新构建的内容不一致"


def solve_case(case_path, out_dir, work_dir=None, config_path=None, decisions_path=None):
    case, base_dir = _resolve_case(case_path)
    config = _read_json(config_path, "config") if config_path else None
    ws = build_worksheet(case, base_dir=base_dir, config=config)
    auto = auto_decisions(ws, config)
    notes = []
    dec = auto
    if decisions_path:
        try:
            dec = merge_decisions(auto, _read_json(decisions_path, "decisions"))
        except Exception as exc:
            dec = dict(auto)
            msg = "override 文件 %s 无法读取（%s），结果基于自动基线，需复核。" % (
                Path(str(decisions_path)).name or "?", type(exc).__name__)
            dec["uncertainties"] = list(auto.get("uncertainties") or []) + [msg]
            notes.append("warning: " + msg)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if work_dir:
        wd = Path(work_dir)
        wd.mkdir(parents=True, exist_ok=True)
        dump_json(wd / "worksheet.json", ws)
        dump_json(wd / "auto_decisions.json", auto)
        try:
            from wc_review import write_review_packet
            info = write_review_packet(ws, auto, wd / "review_packet.md", wd / "review_template.json")
            notes.extend(info.get("lines", []))
        except Exception as exc:
            notes.append("warning: review packet skipped (%s)" % exc)
    result_obj, report = build(case, dec, worksheet=ws, base_dir=base_dir)
    dump_json(out / "result.json", result_obj)
    dump_json(out / "build_report.json", report)
    findings, fsum, stats = check_result(case, result_obj, worksheet=ws, base_dir=base_dir)
    dump_json(out / "checks.json", {"findings": findings, "summary": fsum, "stats": stats})
    s = report.get("summary", {})
    lines = ["wrote %s (%d bytes)" % (out / "result.json", (out / "result.json").stat().st_size),
             "status=%s candidates=%d revise=%d keep=%d missing=%d unknown=%d uncertainties=%d"
             % (report.get("status"), report.get("candidate_total", 0), s.get("revise", 0), s.get("keep", 0),
                s.get("missing", 0), s.get("unknown_ids", 0), len(result_obj.get("uncertainties") or []))]
    for w in report.get("warnings", []):
        lines.append("warning: " + str(w))
    lines.extend(notes)
    lines.append(format_findings(findings, fsum))
    return "\n".join(lines), fsum


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wctx", description="writing-context skill CLI")
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("inspect", help="summarize case.json structure")
    p.add_argument("case")
    p = sub.add_parser("context", help="build the context worksheet")
    p.add_argument("case")
    p.add_argument("--out")
    p.add_argument("--config")
    p.add_argument("--print", dest="mode", choices=["digest", "json", "none"], default="digest")
    p = sub.add_parser("auto", help="derive per-candidate decisions automatically from context")
    p.add_argument("case")
    p.add_argument("--out")
    p.add_argument("--config")
    p = sub.add_parser("solve", help="auto-derive decisions and write result.json end to end")
    p.add_argument("case")
    p.add_argument("--out", default="/app/output")
    p.add_argument("--work", default=None)
    p.add_argument("--config")
    p.add_argument("--decisions", default=None)
    p = sub.add_parser("review", help="emit a deterministic review packet + override template for contextual review")
    p.add_argument("case")
    p.add_argument("--config")
    p.add_argument("--out", default=None, help="write review_packet.md here (template defaults to sibling review_template.json)")
    p.add_argument("--template", default=None, help="write review_template.json here")
    p.add_argument("--print-packet", action="store_true", help="also print the packet when --out is given")
    p = sub.add_parser("build", help="assemble result.json from decisions")
    p.add_argument("case")
    p.add_argument("--decisions", required=True)
    p.add_argument("--worksheet")
    p.add_argument("--out", default="/app/output")
    p = sub.add_parser("check", help="audit a result.json against the contract and context")
    p.add_argument("case")
    p.add_argument("--result", required=True)
    p.add_argument("--worksheet")
    p.add_argument("--out")
    p = sub.add_parser("verify", help="rebuild deterministically and byte-compare result.json")
    p.add_argument("case")
    p.add_argument("--decisions", required=True)
    p.add_argument("--out", default="/app/output")
    p.add_argument("--worksheet")
    p = sub.add_parser("demo", help="run synthetic demo with baselines")
    p.add_argument("--out", default="/app/work/demo")
    p.add_argument("--assets", default=str(ASSETS))
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0
    try:
        if args.cmd == "inspect":
            case, base_dir = _resolve_case(args.case)
            print(inspect_case(case, base_dir))
            return 0
        if args.cmd == "context":
            case, base_dir = _resolve_case(args.case)
            config = _read_json(args.config, "config") if args.config else None
            ws = build_worksheet(case, base_dir=base_dir, config=config)
            if args.out:
                dump_json(args.out, ws)
            if args.mode == "json":
                print(__import__("json").dumps(ws, ensure_ascii=False, indent=2))
            elif args.mode == "digest":
                print(format_digest(ws))
            return 0
        if args.cmd == "auto":
            case, base_dir = _resolve_case(args.case)
            config = _read_json(args.config, "config") if args.config else None
            ws = build_worksheet(case, base_dir=base_dir, config=config)
            auto = auto_decisions(ws, config)
            if args.out:
                dump_json(args.out, auto)
            print(format_auto(auto))
            return 0
        if args.cmd == "solve":
            text_out, fsum = solve_case(args.case, args.out, work_dir=args.work,
                                        config_path=args.config, decisions_path=args.decisions)
            print(text_out)
            return 1 if fsum.get("high", 0) > 0 else 0
        if args.cmd == "review":
            case, base_dir = _resolve_case(args.case)
            config = _read_json(args.config, "config") if args.config else None
            ws = build_worksheet(case, base_dir=base_dir, config=config)
            auto = auto_decisions(ws, config)
            from wc_review import build_review_packet, write_review_packet
            if args.out:
                tpl = args.template or str(Path(args.out).with_name("review_template.json"))
                info = write_review_packet(ws, auto, args.out, tpl)
                print("\n".join(info.get("lines", [])))
                if args.print_packet:
                    print(build_review_packet(ws, auto)[0])
            elif args.template:
                packet, template = build_review_packet(ws, auto)
                dump_json(args.template, template)
                print("wrote review template: %s (%d candidates)"
                      % (Path(args.template).name, len(template["decisions"])))
            else:
                print(build_review_packet(ws, auto)[0])
            return 0
        if args.cmd == "build":
            case, base_dir = _resolve_case(args.case)
            decisions = _read_json(args.decisions, "decisions")
            ws = _read_json(args.worksheet, "worksheet") if args.worksheet else None
            result_obj, report = build(case, decisions, worksheet=ws, base_dir=base_dir)
            out = Path(args.out)
            dump_json(out / "result.json", result_obj)
            dump_json(out / "build_report.json", report)
            print("wrote %s (%d bytes)" % (out / "result.json", (out / "result.json").stat().st_size))
            print("status=%s candidates=%d missing=%d unknown=%d invalid=%d incomplete=%d warnings=%d"
                  % (report.get("status"), report.get("candidate_total", 0), len(report.get("missing_ids", [])),
                     len(report.get("unknown_ids", [])), len(report.get("invalid_verdict_ids", [])),
                     len(report.get("incomplete_fields", [])), len(report.get("warnings", []))))
            for w in report.get("warnings", []):
                print("warning: " + str(w))
            return 0
        if args.cmd == "check":
            case, base_dir = _resolve_case(args.case)
            result_obj = _read_json(args.result, "result")
            ws = _read_json(args.worksheet, "worksheet") if args.worksheet else None
            findings, fsum, stats = check_result(case, result_obj, worksheet=ws, base_dir=base_dir)
            if args.out:
                dump_json(args.out, {"findings": findings, "summary": fsum, "stats": stats})
            print(format_findings(findings, fsum))
            return 1 if fsum.get("high", 0) > 0 else 0
        if args.cmd == "verify":
            msg = verify_case(args.case, args.decisions, args.out, args.worksheet)
            print(msg)
            return 0 if msg.startswith("verify OK") else 1
        if args.cmd == "demo":
            text_out, doc = run_demo(args.out, args.assets)
            print(text_out)
            return 0
    except ValueError as exc:
        return _fail(str(exc))
    except OSError as exc:
        return _fail("文件读写失败: %s" % exc)
    except Exception as exc:
        return _fail("内部错误: %s: %s" % (type(exc).__name__, exc))
    return 2


if __name__ == "__main__":
    sys.exit(main())
