#!/usr/bin/env python3
"""CLI for reading-nanopubs: inspect, prepare, run, verify, compare, demo."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from nano_io import (  # noqa: E402
    SKILL, VERSION, NanoError, load_json, dump_json, build_workorder, looks_like_workorder,
)
from nano_core import build_result, preserved_fields  # noqa: E402
from nano_check import as_workorder, verify, compare, naive_build  # noqa: E402

SKILL_ROOT = HERE.parent


def _one_line(result):
    s = result.get("summary") or {}
    return "%s: status=%s claims=%d paragraphs=%d uncertainties=%d checks=%d" % (
        result.get("case_id"), result.get("status"), s.get("claims", 0), s.get("paragraphs", 0),
        len(result.get("uncertainties") or []), len(result.get("checks") or []))


def cmd_inspect(args):
    raw = load_json(args.input)
    wo = as_workorder(raw, base_dir=Path(args.input).resolve().parent, source_label=args.input)
    out = {
        "case_id": wo["case_id"],
        "recognized_as": "workorder" if looks_like_workorder(raw) else "case",
        "paper": {k: wo["paper"].get(k) for k in ("title", "authors", "year", "doi", "venue", "version", "missing_fields", "source_id")},
        "paragraphs": len(wo["paragraphs"]),
        "characters": sum(len(p["text"]) for p in wo["paragraphs"]),
        "pages": sorted({p["page"] for p in wo["paragraphs"] if p.get("page") is not None}),
        "sections": sorted({str(p["section"]) for p in wo["paragraphs"] if p.get("section")}),
        "output_contract": wo.get("output_contract"),
        "ingestion": wo.get("ingestion"),
        "uncertainties": wo.get("ingestion_uncertainties", []),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_prepare(args):
    raw = load_json(args.input)
    if looks_like_workorder(raw):
        wo = raw
    else:
        wo = build_workorder(raw, base_dir=Path(args.input).resolve().parent, source_label=args.input)
        wo["preserved"] = preserved_fields(raw)
    dump_json(args.output, wo)
    print(json.dumps({"prepared": str(args.output), "case_id": wo["case_id"], "paragraphs": len(wo["paragraphs"]),
                      "uncertainties": len(wo.get("ingestion_uncertainties", []))}, ensure_ascii=False))
    return 0


def cmd_run(args):
    raw = load_json(args.input)
    command = args.command_label or ("%s %s" % (SKILL, VERSION))
    if looks_like_workorder(raw):
        wo = raw
        result = build_result(wo, input_label=args.input_label or wo.get("source_label") or args.input, command=command)
    else:
        wo = build_workorder(raw, base_dir=Path(args.input).resolve().parent, source_label=args.input)
        result = build_result(wo, raw=raw, input_label=args.input_label or args.input, command=command)
    dump_json(args.output, result)
    print(_one_line(result), "->", str(args.output))
    return 0


def cmd_verify(args):
    raw = load_json(args.input)
    result = load_json(args.result)
    report = verify(raw, result, base_dir=Path(args.input).resolve().parent, source_label=args.input)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def cmd_compare(args):
    raw = load_json(args.input)
    result = load_json(args.result)
    report = compare(raw, result, base_dir=Path(args.input).resolve().parent, source_label=args.input)
    if args.output:
        dump_json(args.output, report)
    print(json.dumps({
        "case_id": report["case_id"],
        "naive": report["methods"]["naive"]["metrics"],
        "skill": report["methods"]["skill"]["metrics"],
        "deltas": report["deltas"],
    }, ensure_ascii=False, indent=2))
    return 0


CSV_COLUMNS = [
    "claim_id", "nanopub_id", "paragraph_id", "page", "section", "char_start", "char_end",
    "relation", "relation_group", "subject", "object", "negation", "evidence_type",
    "confidence", "split_kind", "qualifiers", "claim_text", "evidence_snippet",
]


def write_claims_csv(path, result):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for c in result.get("claims", []):
            ev = c["evidence"]
            writer.writerow([
                c["claim_id"], c["nanopub_id"], ev["paragraph_id"], "" if ev["page"] is None else ev["page"],
                "" if ev["section"] is None else ev["section"], ev["char_start"], ev["char_end"],
                c["relation"], c["relation_group"], c["subject"] or "", c["object"] or "",
                "true" if c["negation"] else "false", c["evidence_type"], c["confidence"]["level"],
                c["split_kind"], "; ".join(q["text"] for q in c["qualifiers"]), c["text"], ev["snippet"],
            ])
    return p


def gold_projection(result):
    return [[c["claim_id"], c["relation"], c["evidence_type"], c["confidence"]["level"], c["text"]]
            for c in result.get("claims", [])]


def write_report_md(path, result, comp, report, gold_status):
    s = result.get("summary") or {}
    m_naive = comp["methods"]["naive"]["metrics"]
    m_skill = comp["methods"]["skill"]["metrics"]
    lines = [
        "# reading-nanopubs synthetic demo report",
        "",
        "Input is the fictional sample `assets/sample-case.json`. Numbers describe this synthetic demo only.",
        "",
        "- case_id: `%s`" % result.get("case_id"),
        "- status: `%s`" % result.get("status"),
        "- paragraphs: %d, sentences: %d, raw clauses: %d, claims: %d, duplicates removed: %d" % (
            s.get("paragraphs", 0), s.get("sentences", 0), s.get("raw_clauses", 0), s.get("claims", 0), s.get("duplicates_removed", 0)),
        "- direct / indirect: %d / %d; confidence: %d high, %d medium, %d low" % (
            s.get("direct", 0), s.get("indirect", 0), s.get("confidence", {}).get("high", 0),
            s.get("confidence", {}).get("medium", 0), s.get("confidence", {}).get("low", 0)),
        "- verify ok: `%s`; problems: %d; gold projection match: `%s`" % (report.get("ok"), len(report.get("problems", [])), gold_status),
        "",
        "## Claims",
        "",
        "| id | relation | type | conf | locator | claim text |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for c in result.get("claims", []):
        ev = c["evidence"]
        text = c["text"].replace("|", "\\|")
        lines.append("| %s | %s | %s | %s | %s p%s %d-%d | %s |" % (
            c["claim_id"], c["relation"], c["evidence_type"], c["confidence"]["level"],
            ev["paragraph_id"], "?" if ev["page"] is None else ev["page"], ev["char_start"], ev["char_end"], text))
    lines += [
        "",
        "## Naive baseline vs skill",
        "",
        "| metric | naive | skill | delta |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in m_naive:
        lines.append("| %s | %s | %s | %s |" % (key, m_naive[key], m_skill.get(key), comp["deltas"].get(key)))
    lines += [
        "",
        "## Uncertainties",
        "",
    ]
    for u in result.get("uncertainties", []):
        lines.append("- `%s` (%s) %s" % (u["code"], u["severity"], u["message"]))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")
    return path


def cmd_demo(args):
    outdir = Path(args.outdir)
    if outdir.exists() and any(outdir.iterdir()):
        raise NanoError("demo output directory must be new or empty: %s" % outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    case_path = SKILL_ROOT / "assets" / "sample-case.json"
    raw = load_json(case_path)
    label = "assets/sample-case.json"
    wo = build_workorder(raw, base_dir=case_path.parent, source_label=label)
    result = build_result(wo, raw=raw, input_label=label, command="%s demo" % SKILL)
    dump_json(outdir / "result.json", result)
    write_claims_csv(outdir / "claims.csv", result)
    naive = naive_build(wo)
    dump_json(outdir / "naive.json", naive)
    comp = compare(raw, result, base_dir=case_path.parent, source_label=label)
    dump_json(outdir / "comparison.json", comp)
    report = verify(raw, result, base_dir=case_path.parent, source_label=label)
    dump_json(outdir / "verify.json", report)
    gold_path = SKILL_ROOT / "assets" / "sample-expected.json"
    gold_status = None
    if gold_path.is_file():
        gold = load_json(gold_path)
        gold_status = gold_projection(result) == gold.get("claims")
    write_report_md(outdir / "report.md", result, comp, report, gold_status)
    m_skill, m_naive = comp["methods"]["skill"]["metrics"], comp["methods"]["naive"]["metrics"]
    print(json.dumps({
        "outdir": str(outdir), "case_id": result["case_id"], "status": result["status"],
        "claims": len(result["claims"]), "naive_claims": len(naive["claims"]),
        "verify_ok": report["ok"], "gold_match": gold_status,
        "skill_atomic_ratio": m_skill["atomic_ratio"], "naive_atomic_ratio": m_naive["atomic_ratio"],
        "skill_median_evidence_ratio": m_skill["median_evidence_ratio"],
        "naive_median_evidence_ratio": m_naive["median_evidence_ratio"],
    }, ensure_ascii=False))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="nanopubs.py",
        description="reading-nanopubs %s: atomic claim extraction with verbatim evidence and nanopublication export" % VERSION)
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("inspect", help="read-only overview of an input case or workorder")
    p.add_argument("input")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("prepare", help="normalize an input case into workorder.json")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=cmd_prepare)
    p = sub.add_parser("run", help="extract claims and write result.json")
    p.add_argument("input")
    p.add_argument("-o", "--output", default="result.json")
    p.add_argument("--input-label", default=None)
    p.add_argument("--command-label", default=None)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("verify", help="recompute from input and verify a result.json")
    p.add_argument("input")
    p.add_argument("result")
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("compare", help="compare a result.json with the naive baseline")
    p.add_argument("input")
    p.add_argument("result")
    p.add_argument("-o", "--output", default=None)
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser("demo", help="run the fictional sample into a new directory")
    p.add_argument("outdir")
    p.set_defaults(func=cmd_demo)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except NanoError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:  # defensive: readable diagnostic instead of a traceback
        print("error: unexpected %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
