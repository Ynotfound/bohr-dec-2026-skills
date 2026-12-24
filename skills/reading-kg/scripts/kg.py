#!/usr/bin/env python3
"""reading-kg command line: inspect, bind, build, query, verify, emit, compare, demo."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import kgbaseline
import kgbind
import kgbuild
import kgcorpus
import kgquery
import kgverify


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def _require_path(value, default, flag):
    """Use the given path, else the declared default when it exists, else fail readably."""
    if value:
        return value
    if default and Path(default).exists():
        return default
    raise kgcorpus.CorpusError("%s is required and default %s was not found" % (flag, default))


def cmd_inspect(args):
    corpus = kgcorpus.load_corpus(_require_path(args.corpus, "/input", "--corpus"))
    sources = []
    for s in corpus["sources"]:
        row = {k: s.get(k) for k in ("source_id", "role", "doi", "title", "authors", "license", "file", "hash_match")}
        row["paragraphs"] = corpus["stats"]["per_source"].get(s["source_id"], 0)
        row["paragraph_ids"] = [p["paragraph_id"] for p in corpus["paragraphs"] if p["source_id"] == s["source_id"]]
        sources.append(row)
    _print({
        "schema": corpus["schema"],
        "files": corpus["files"],
        "stats": corpus["stats"],
        "sources": sources,
        "acronym_definitions": corpus["acronym_definitions"],
        "acronym_conflicts": corpus["acronym_conflicts"],
        "paragraph_preview": [{"source_id": p["source_id"], "paragraph_id": p["paragraph_id"], "section": p["section"], "chars": len(p["text"]), "head": p["text"][:90]} for p in corpus["paragraphs"]],
        "warnings": corpus["warnings"],
    })
    return 0


def cmd_bind(args):
    corpus = kgcorpus.load_corpus(_require_path(args.corpus, "/input", "--corpus"))
    claims = kgcorpus.read_json(_require_path(args.claims, "/app/work/claims.json", "--claims"))
    view = kgbind.CorpusView(corpus)
    rows = []
    counts = {"verified": 0, "repaired": 0, "unverified": 0}
    for section in ("nodes", "relations"):
        for i, raw in enumerate(claims.get(section) or []):
            if not isinstance(raw, dict):
                continue
            label = kgcorpus.clean_text(raw.get("key") or raw.get("id") or ("%s[%d]" % (section, i)))
            bound, ok, _loc = kgbind.bind_evidence(view, raw)
            counts[bound["status"]] = counts.get(bound["status"], 0) + 1
            row = {"claim": section[:-1], "id": label, "status": bound["status"], "match": bound["match"], "source_id": bound["source_id"], "paragraph_id": bound["paragraph_id"], "diagnostics": bound["diagnostics"]}
            if bound.get("repaired_from"):
                row["repaired_from"] = bound["repaired_from"]
            for k in ("suggested_source", "suggested_paragraph", "fuzzy_suggestion"):
                if k in bound:
                    row[k] = bound[k]
            rows.append(row)
    _print({"counts": counts, "rows": rows})
    return 0


def cmd_build(args):
    case = kgcorpus.read_json(args.case) if args.case else None
    corpus = kgcorpus.load_corpus(_require_path(args.corpus, "/input", "--corpus"), case_data=case)
    claims = kgcorpus.read_json(_require_path(args.claims, "/app/work/claims.json", "--claims"))
    previous = kgcorpus.read_json(args.previous) if args.previous else None
    graph = kgbuild.build_graph(corpus, claims, previous=previous)
    out = args.out or "/app/output"
    files = kgbuild.write_outputs(graph, out)
    _print({"out": str(out), "files": files, "stats": graph["stats"], "update": graph.get("update")})
    return 0


def cmd_query(args):
    graph = kgcorpus.read_json(Path(args.out) / "graph.json")
    text = args.spec.strip()
    if text.startswith("{") or text.startswith("["):
        spec = json.loads(text)
    else:
        spec = kgcorpus.read_json(args.spec)
    specs = spec if isinstance(spec, list) else [spec]
    results = kgquery.run_queries(graph, specs)
    for r in results:
        r["evidence_count"] = len(r.get("evidence") or [])
    _print(results)
    return 0


def cmd_verify(args):
    case_data = kgcorpus.read_json(args.case) if args.case else None
    res = kgverify.verify_directory(args.out, corpus_dir=args.corpus, claims_path=args.claims, case_data=case_data)
    _print(res)
    return 0 if res["ok"] else 1


def cmd_emit(args):
    res = kgverify.emit_result(args.out, args.case, dest=args.dest, corpus_dir=args.corpus, claims_path=args.claims)
    _print(res)
    return 0


def cmd_compare(args):
    corpus = kgcorpus.load_corpus(args.corpus)
    claims = kgcorpus.read_json(args.claims)
    gold = kgcorpus.read_json(args.gold)
    graph = kgbuild.build_graph(corpus, claims)
    naive = kgbaseline.naive_build(corpus, claims)
    doc = kgbaseline.compare(graph, naive, gold, corpus, outdir=args.out)
    if args.out:
        kgbuild.write_outputs(graph, args.out)
        kgbuild.write_outputs(naive, Path(args.out) / "naive")
    print(kgbaseline.render_compare_md(doc))
    return 0


def cmd_demo(args):
    assets = HERE.parent / "assets"
    corpus_dir = assets / "demo_corpus"
    out = Path(args.out)
    corpus = kgcorpus.load_corpus(str(corpus_dir))
    claims = kgcorpus.read_json(assets / "demo_claims.json")
    gold = kgcorpus.read_json(assets / "demo_gold.json")
    graph = kgbuild.build_graph(corpus, claims)
    files = kgbuild.write_outputs(graph, out)
    naive = kgbaseline.naive_build(corpus, claims)
    doc = kgbaseline.compare(graph, naive, gold, corpus, outdir=out)
    case = {
        "case_id": "reading-kg-demo-synthetic",
        "title": "Reading 15 demo on a fictional two-paper corpus",
        "note": "Synthetic self-test case; no official score is implied.",
        "output_contract": ["case_id", "status", "sources", "nodes", "edges", "merges", "non_merges", "conflicts", "cross_paper_candidates", "not_established", "uncertainty", "queries", "evidence", "limitations", "change_record"],
    }
    case_path = out / "case.json"
    case_path.write_text(kgbuild.dumps_json(case), encoding="utf8", newline="\n")
    emitted = kgverify.emit_result(out, case_path, out / "result.json", corpus_dir=corpus_dir, claims_path=assets / "demo_claims.json")
    ver = kgverify.verify_directory(out, corpus_dir=corpus_dir, claims_path=assets / "demo_claims.json")
    summary = {
        "out": str(out), "files": files, "stats": graph["stats"],
        "verify_ok": ver["ok"], "verify_errors": ver["errors"], "verify_warnings": ver["warnings"],
        "result": {"dest": emitted["dest"], "bytes": emitted["bytes"], "case_id": emitted["case_id"], "status": emitted["status"], "unmapped": emitted["unmapped"]},
        "compare": {k: {"pipeline": v["pipeline"], "naive": v["naive"]} for k, v in doc["table"].items()},
    }
    _print(summary)
    return 0 if ver["ok"] else 1


def build_parser():
    p = argparse.ArgumentParser(prog="kg.py", description="reading-kg: evidence-bound literature knowledge graph toolkit (stdlib only).")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("inspect", help="summarise a corpus directory or case file")
    s.add_argument("--corpus", help="corpus directory or case file (defaults to /input when it exists)")
    s.set_defaults(func=cmd_inspect)
    s = sub.add_parser("bind", help="check node/relation quote binding without building a graph")
    s.add_argument("--corpus", help="corpus directory or case file (defaults to /input when it exists)")
    s.add_argument("--claims", help="claims JSON file (defaults to /app/work/claims.json when it exists)")
    s.set_defaults(func=cmd_bind)
    s = sub.add_parser("build", help="validate claims and write graph outputs")
    s.add_argument("--corpus", help="corpus directory or case file (defaults to /input when it exists)")
    s.add_argument("--claims", help="claims JSON file (defaults to /app/work/claims.json when it exists)")
    s.add_argument("--out", default="/app/output")
    s.add_argument("--previous", help="previous graph.json for an incremental id-preserving update")
    s.add_argument("--case", help="case.json whose referenced materials should also be loaded")
    s.set_defaults(func=cmd_build)
    s = sub.add_parser("query", help="run query specs against an existing output directory")
    s.add_argument("--out", required=True)
    s.add_argument("--spec", required=True, help="path to a JSON spec file, or an inline JSON object/array")
    s.set_defaults(func=cmd_query)
    s = sub.add_parser("verify", help="self-check an output directory")
    s.add_argument("--out", default="/app/output")
    s.add_argument("--corpus", help="corpus directory for evidence re-binding and rebuild comparison")
    s.add_argument("--claims", help="claims file for deterministic rebuild comparison")
    s.add_argument("--case", help="case.json whose referenced materials should also be loaded")
    s.set_defaults(func=cmd_verify)
    s = sub.add_parser("emit", help="write result.json carrying case_id and all output_contract fields")
    s.add_argument("--out", default="/app/output")
    s.add_argument("--case", help="case.json with output_contract (auto-detected next to the output or /input when omitted)")
    s.add_argument("--dest", help="destination result.json path (default <out>/result.json, /app/output/result.json for the default out)")
    s.add_argument("--corpus", help="corpus directory used to self-check before writing status (auto-detected when omitted)")
    s.add_argument("--claims", help="claims file used for the rebuild check (auto-detected when omitted)")
    s.set_defaults(func=cmd_emit)
    s = sub.add_parser("compare", help="score guarded pipeline vs naive baseline against a gold set")
    s.add_argument("--corpus", required=True)
    s.add_argument("--claims", required=True)
    s.add_argument("--gold", required=True)
    s.add_argument("--out", help="directory for pipeline/naive outputs and compare.json/compare.md")
    s.set_defaults(func=cmd_compare)
    s = sub.add_parser("demo", help="run the bundled synthetic demo end to end")
    s.add_argument("--out", default="/tmp/reading-kg-demo")
    s.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except kgcorpus.CorpusError as exc:
        print("reading-kg error: %s" % exc, file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print("reading-kg error: %s: %s" % (type(exc).__name__, str(exc)[:300]), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - never leave a raw traceback as the only diagnostic
        print("reading-kg error: unexpected %s: %s" % (type(exc).__name__, str(exc)[:300]), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
