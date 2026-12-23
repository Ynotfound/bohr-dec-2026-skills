#!/usr/bin/env python3
"""paperdraft: evidence-traceable scientific paper drafting toolkit (stdlib only).

Subcommands: inspect, cards, brief, notes-init, build, check, verify, demo.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pd_io
import pd_extract
import pd_check
import pd_build

MANUSCRIPT_KEYS = ["manuscript_md", "manuscript", "draft_md", "draft", "paper",
                   "article", "final_text", "revised_text", "text"]


def cmd_inspect(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    input_dir = Path(args.input_dir) if args.input_dir else case_path.parent
    cards_obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None)
    fields = pd_io.contract_fields(case)
    task_text = pd_io.collect_task_text(case)
    sibs = []
    if input_dir.is_dir():
        sibs = sorted(p.name for p in input_dir.iterdir()
                      if p.is_file() and p.name.lower() not in ("case.json", "task.md"))
    summary = cards_obj["summary"]
    info = {
        "case_file": case_path.name,
        "case_id": pd_io.find_case_id(case),
        "top_level_keys": list(case.keys()) if isinstance(case, dict) else type(case).__name__,
        "contract_path": pd_io.find_contract(case)[1],
        "contract_fields": fields,
        "task_text_excerpt": task_text[:900],
        "detected_sections": pd_io.detect_required_sections(task_text),
        "materials": {"cards": summary["cards"], "by_kind": summary["by_kind"],
                      "numbers": summary["numbers"], "references": summary["references"],
                      "sources": summary["sources"],
                      "material_conflicts": summary["material_conflicts"],
                      "warnings": summary.get("warnings", [])},
        "sibling_files": sibs,
        "next_steps": [
            "cards CASE --out cards.json --list",
            "brief CASE --cards cards.json --out brief.md",
            "write /app/work/draft.md with [E###] / [@refkey] / [[GAP: ...]] markers",
            "build --case CASE --cards cards.json --draft draft.md --notes notes.json --out /app/output",
            "check --case CASE --cards cards.json --result /app/output/result.json",
        ],
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))


def cmd_brief(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    if args.cards:
        cards_obj = pd_io.load_json(args.cards)
    else:
        input_dir = Path(args.input_dir) if args.input_dir else case_path.parent
        cards_obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None,
                                           extras=args.extra or [])
    brief = pd_build.build_brief(case, cards_obj)
    if args.out:
        pd_io.write_text(args.out, brief)
        print(json.dumps({"brief": args.out, "characters": len(brief),
                          "contract_fields": [f["field"] for f in pd_io.contract_fields(case)],
                          "required_sections": pd_io.detect_required_sections(pd_io.collect_task_text(case)),
                          "cards": (cards_obj.get("summary") or {}).get("cards", 0)},
                         ensure_ascii=False, indent=2))
    else:
        print(brief)


def cmd_notes_init(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    fields = pd_io.contract_fields(case)
    values, unmapped = {}, []
    for fld in fields:
        tok = pd_build.token_for_field(fld["field"])
        if tok:
            values[fld["field"]] = tok
        else:
            values[fld["field"]] = "@" + fld["field"]
            unmapped.append(fld["field"])
    detected = pd_io.detect_required_sections(pd_io.collect_task_text(case))
    notes = {
        "contract_values": values,
        "sections_required": detected,
        "cite_style": "numeric",
        "gaps": [],
        "uncertainty": [],
        "changes": [],
    }
    if args.out:
        pd_io.dump_json(args.out, notes)
    print(json.dumps({"notes_out": args.out or "",
                      "contract_values": values,
                      "tokens_to_fill_in_draft": sorted({v for v in values.values() if isinstance(v, str)}),
                      "unmapped_fields": unmapped,
                      "sections_required": detected,
                      "sections_source": "task_text" if detected else "none_detected",
                      "hint": "tokens such as @section:<name>, @gaps_text, @translation, @word_count "
                              "and literal values are also accepted in contract_values"},
                     ensure_ascii=False, indent=2))


def cmd_cards(args):
    case = pd_io.load_json(args.case)
    input_dir = Path(args.input_dir) if args.input_dir else Path(args.case).parent
    obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None,
                                 extras=args.extra or [])
    if args.out:
        pd_io.dump_json(args.out, obj)
    if args.list:
        for card in obj["cards"]:
            if card["kind"] == "reference":
                print("%s ref %s fields=%s missing=%s" % (
                    card["id"], card["ref_key"], sorted((card["fields"] or {}).keys()),
                    ",".join(card.get("missing_fields") or [])))
            elif card.get("value") is not None:
                print("%s %s value=%s unit=%s raw=%r src=%s" % (
                    card["id"], card["kind"], card["value"], card.get("unit") or "-",
                    card["raw"][:50], card["source"]))
            else:
                print("%s %s %r src=%s" % (card["id"], card["kind"],
                                           (card.get("raw") or "")[:70].replace("\n", " "),
                                           card["source"]))
    summary = dict(obj["summary"])
    summary["out"] = args.out or ""
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _load_notes(path):
    return pd_io.load_json(path) if path else {}


def cmd_build(args):
    case = pd_io.load_json(args.case)
    cards_obj = pd_io.load_json(args.cards)
    draft_text = pd_io.read_text(args.draft)
    notes = _load_notes(args.notes)
    comp = pd_build.compile_draft(case, cards_obj, draft_text, notes,
                                  draft_name=Path(args.draft).name)
    files = pd_build.write_outputs(args.out, comp)
    res = comp["result"]
    out = {
        "case_id": res["case_id"],
        "status": res["status"],
        "out": args.out,
        "files": [Path(f).name for f in files],
        "sections": [s["heading"] for s in res["sections"]],
        "findings": res["checks"]["summary"]["counts_by_code"],
        "severity": res["checks"]["summary"]["counts_by_severity"],
        "gaps": len(res["gaps"]),
        "contract_fill": {k: v["source"] for k, v in res["contract_fill"].items()},
        "traceability": res["checks"]["summary"].get("traceability"),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


def _manuscript_from_result(result):
    for key in MANUSCRIPT_KEYS:
        val = result.get(key)
        if isinstance(val, str) and len(val.strip()) > 40 and ("#" in val or "\n" in val):
            return val
    for val in result.values():
        if isinstance(val, str) and len(val) > 120 and ("\n## " in val or val.lstrip().startswith("# ")):
            return val
    return None


def cmd_check(args):
    case = pd_io.load_json(args.case)
    cards_obj = pd_io.load_json(args.cards)
    result = pd_io.load_json(args.result)
    text = pd_io.read_text(args.manuscript) if args.manuscript else _manuscript_from_result(result)
    findings = []
    expected = pd_io.find_case_id(case)
    actual = result.get("case_id")
    if expected is None:
        if actual is None:
            findings.append(pd_check.finding("CASE_ID_MISSING", "medium",
                                             "case id found in neither case.json nor result.json"))
    elif actual != expected:
        findings.append(pd_check.finding("CASE_ID_MISMATCH", "high",
                                         "result case_id %r does not equal case.json %r" % (actual, expected)))
    fields = pd_io.contract_fields(case)
    present, non_empty = 0, 0
    for fld in fields:
        name = fld["field"]
        if not pd_io.has_path(result, name):
            sev = "high" if fld["required"] else "low"
            findings.append(pd_check.finding("CONTRACT_FIELD_MISSING", sev,
                                             "output_contract field %r missing from result.json" % name,
                                             field=name))
            continue
        present += 1
        val = pd_io.get_path(result, name)
        if val is None or val == "" or val == [] or val == {}:
            sev = "high" if fld["required"] else "low"
            findings.append(pd_check.finding("CONTRACT_FIELD_EMPTY", sev,
                                             "output_contract field %r is empty" % name, field=name))
        else:
            non_empty += 1
    status = result.get("status")
    if status not in ("complete", "partial", "needs_review", "failed"):
        findings.append(pd_check.finding("STATUS_INVALID", "medium",
                                         "status %r is not one of complete/partial/needs_review/failed" % status))
    report = None
    if text is None:
        findings.append(pd_check.finding("MANUSCRIPT_UNAVAILABLE", "high",
                                         "no manuscript text found in --manuscript or result.json"))
    else:
        if re.search(r"\[E\d{3,4}\]|\[@[A-Za-z0-9_.:-]+\]|\[\[\s*GAP", text):
            findings.append(pd_check.finding("MARKER_RESIDUAL", "high",
                                             "unprocessed markers remain in the manuscript text"))
        parsed = pd_io.parse_markdown_sections(text)
        claims = result.get("evidence_map") if isinstance(result.get("evidence_map"), list) else []
        checks_meta = result.get("checks") if isinstance(result.get("checks"), dict) else {}
        required = checks_meta.get("required_sections") if isinstance(checks_meta.get("required_sections"), list) else []
        cited = []
        for cl in pd_check.normalize_claims(claims):
            for key in cl["citations"]:
                if key not in cited:
                    cited.append(key)
        gaps = result.get("gaps") if isinstance(result.get("gaps"), list) else []
        report = pd_check.run_all(cards_obj, parsed["sections"], claims, required,
                                  cite_style=args.cite_style, cited_keys=cited, gaps=gaps)
        findings += report["findings"]
    summary = pd_check.summarize(findings, gaps=result.get("gaps"),
                                 traceability=(report or {}).get("traceability"))
    out = {
        "result_file": Path(args.result).name,
        "case_id": actual,
        "contract_fields": {"total": len(fields), "present": present, "non_empty": non_empty},
        "status_in_result": status,
        "checks_summary": summary["counts_by_code"],
        "severity": summary["counts_by_severity"],
        "findings": findings,
        "manuscript_checks": (report or {}).get("summary"),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    raise SystemExit(0 if summary["counts_by_severity"].get("high", 0) == 0 else 1)


def cmd_verify(args):
    case = pd_io.load_json(args.case)
    cards_obj = pd_io.load_json(args.cards)
    draft_text = pd_io.read_text(args.draft)
    notes = _load_notes(args.notes)
    names = ["manuscript.md", "evidence_map.json", "check_report.json", "result.json"]
    out_dir = Path(args.out)
    ok, lines = True, []
    with tempfile.TemporaryDirectory() as tmp:
        comp = pd_build.compile_draft(case, cards_obj, draft_text, notes,
                                      draft_name=Path(args.draft).name)
        pd_build.write_outputs(tmp, comp)
        for name in names:
            fresh = Path(tmp, name).read_bytes()
            have_path = out_dir / name
            if not have_path.is_file():
                ok = False
                lines.append("%s missing in out dir" % name)
                continue
            have = have_path.read_bytes()
            if fresh == have:
                lines.append("%s identical (%d bytes)" % (name, len(have)))
            else:
                ok = False
                lines.append("%s DIFFERS (rebuilt %d bytes vs out %d bytes)" % (name, len(fresh), len(have)))
    print("\n".join(lines))
    raise SystemExit(0 if ok else 1)


def cmd_demo(args):
    import pd_demo
    report = pd_demo.run_demo(args.out, args.assets)
    print(pd_demo.format_report(report))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="paperdraft",
                                 description="Evidence-traceable scientific paper drafting toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect", help="summarize case.json, contract fields, materials and references")
    p.add_argument("case")
    p.add_argument("--input-dir")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("cards", help="extract evidence cards with locators")
    p.add_argument("case")
    p.add_argument("--out")
    p.add_argument("--input-dir")
    p.add_argument("--extra", action="append", default=[])
    p.add_argument("--list", action="store_true")
    p.set_defaults(func=cmd_cards)
    p = sub.add_parser("brief", help="write a compact writer brief from evidence cards")
    p.add_argument("case")
    p.add_argument("--cards")
    p.add_argument("--input-dir")
    p.add_argument("--extra", action="append", default=[])
    p.add_argument("--out")
    p.set_defaults(func=cmd_brief)
    p = sub.add_parser("notes-init", help="write a notes.json skeleton with contract token mapping")
    p.add_argument("case")
    p.add_argument("--out")
    p.set_defaults(func=cmd_notes_init)
    p = sub.add_parser("build", help="compile a marked draft into manuscript.md and result.json")
    p.add_argument("--case", required=True)
    p.add_argument("--cards", required=True)
    p.add_argument("--draft", required=True)
    p.add_argument("--notes")
    p.add_argument("--out", default="/app/output")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("check", help="validate result.json against the contract and re-run checks")
    p.add_argument("--case", required=True)
    p.add_argument("--cards", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--manuscript")
    p.add_argument("--cite-style", choices=["numeric", "author-year"], default="numeric")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("verify", help="rebuild in a temp dir and compare bytes with --out")
    p.add_argument("--case", required=True)
    p.add_argument("--cards", required=True)
    p.add_argument("--draft", required=True)
    p.add_argument("--notes")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("demo", help="run the fictional synthetic demo")
    p.add_argument("out")
    p.add_argument("--assets")
    p.set_defaults(func=cmd_demo)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
