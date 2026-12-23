#!/usr/bin/env python3
"""relgraph.py - CLI for arrow audit and layered relayout of relation diagrams.

Commands: inspect, audit, plan, verify, demo. Standard library only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arrowlib as A
import routing as R


def _dump(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")


def _write(path, text):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _fail(msg):
    sys.stderr.write(msg + "\n")
    raise SystemExit(2)


def _load(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except OSError as exc:
        _fail("无法读取输入文件 %s：%s" % (path, exc.__class__.__name__))
    except ValueError as exc:
        _fail("输入不是合法 JSON %s：%s" % (path, str(exc)[:120]))


def _validate(case):
    if not case["nodes"]:
        _fail("输入缺少节点清单（nodes）；请检查 case.json 结构。")
    ids = {n["id"] for n in case["nodes"]}
    labels = {n["label"] for n in case["nodes"]}
    bad = []
    for r in case["relations"]:
        for end in (r["src"], r["tgt"]):
            if end not in ids and end not in labels:
                bad.append("%s: %s" % (r["id"], end))
    if bad:
        _fail("关系引用了不存在的节点：" + "; ".join(bad[:8]))


def _empty_audit(case):
    return {"ok": True, "n_nodes": len(case["nodes"]), "n_expected": len(case["relations"]),
            "n_observed": 0, "issue_counts": {}, "findings": [],
            "missing_relations": [], "unmatched_observed": []}


def _report_text(case, audit_res, doc, comparison, ver):
    lines = []
    lines.append("case_id: %s" % (case["case_id"] or "(未提供)"))
    lines.append("目标版面: %s %dx%d (%s)" % (doc["orientation"], doc["canvas"]["width"],
                                          doc["canvas"]["height"], doc["flows"]))
    real_n = len([b for b in doc["nodes"] if not b.get("dummy")])
    lines.append("节点 %d 个，关系 %d 条，观测连线 %d 条" % (real_n, len(doc["edges"]), len(case["observed"])))
    if not case["observed"]:
        lines.append("箭头核对: 未提供原图观测，仅按关系清单生成版面")
    else:
        lines.append("箭头核对: %s" % ("全部一致" if audit_res["ok"] else "发现 %d 处需修正" % len(audit_res["findings"])))
    labels = {b["id"]: b["label"] for b in doc["nodes"]}
    for f in audit_res["findings"]:
        lines.append("  - [%s] %s" % (f["code"], A._finding_text(f, labels)))
    nm, gm = comparison["naive"], comparison["layered"]
    lines.append("版面指标对照（同输入，naive 为朴素单列直连布局）:")
    lines.append("  %-16s %10s %10s" % ("metric", "naive", "layered"))
    for k in ("node_overlaps", "out_of_bounds", "edge_node_hits", "edge_crossings", "min_box_gap"):
        lines.append("  %-16s %10s %10s" % (k, nm[k], gm[k]))
    lines.append("复核: %s%s" % ("通过" if ver["ok"] else "未通过",
                                "" if ver["ok"] else " -> " + "; ".join(ver["issues"])))
    return "\n".join(lines) + "\n"


def _run_plan(case, outdir, result_path=None, quiet=False):
    _validate(case)
    audit_res = A.audit(case["nodes"], case["relations"], case["observed"]) if case["observed"] else _empty_audit(case)
    spec = case["layout"]
    doc = R.layout(case["nodes"], case["relations"], spec["orientation"], spec["width"], spec["height"], case["title"])
    doc["case_id"] = case["case_id"]
    doc["audit_summary"] = audit_res["issue_counts"]
    ver = A.verify_layout(doc, case)
    comparison = A.compare_layouts(case, doc)
    os.makedirs(outdir, exist_ok=True)
    _dump(os.path.join(outdir, "layout.json"), doc)
    _write(os.path.join(outdir, "diagram.svg"), A.render_svg(doc))
    _write(os.path.join(outdir, "prompt.txt"), A.build_prompt(case, audit_res, doc))
    report = _report_text(case, audit_res, doc, comparison, ver)
    _write(os.path.join(outdir, "report.txt"), report)
    rp = result_path or os.path.join(outdir, "result.json")
    artifacts = ["diagram.svg", "prompt.txt", "layout.json", "report.txt"]
    res = A.build_result(case, audit_res, doc, comparison, artifacts, metrics=ver["metrics"])
    res["verification"] = {"ok": ver["ok"], "issues": ver["issues"]}
    if rp != os.path.join(outdir, "result.json"):
        artifacts.append(os.path.basename(rp))
    _dump(rp, res)
    if not quiet:
        sys.stdout.write(report)
        print("wrote: %s  result: %s" % (outdir, rp))
    return 0 if ver["ok"] else 3


def cmd_inspect(args):
    case = A.load_case(args.case, args.observed)
    _validate(case)
    spec = case["layout"]
    print("case_id: %s" % (case["case_id"] or "(未提供)"))
    print("title: %s" % (case["title"] or "(未提供)"))
    print("nodes: %d  relations: %d  observed_edges: %d" % (
        len(case["nodes"]), len(case["relations"]), len(case["observed"])))
    print("target: orientation=%s width=%s height=%s" % (spec["orientation"], spec["width"], spec["height"]))
    ids = {n["id"] for n in case["nodes"]}
    labels = {n["label"] for n in case["nodes"]}
    for r in case["relations"]:
        flag = "" if (r["src"] in ids and r["tgt"] in ids) else " [alias-by-label]"
        print("  %s  %s -> %s  dir=%s  label=%s%s" % (r["id"], r["src"], r["tgt"], r["dir"], r["label"] or "-", flag))
    if case["observed"]:
        print("observed:")
        for i, o in enumerate(case["observed"]):
            print("  #%d  %s -> %s  arrow=%s  label=%s" % (i, o["src"], o["tgt"], o["arrow"], o["label"] or "-"))
    else:
        print("observed: (none; audit will only restate the authoritative relations)")
    req = A.contract_fields(case["contract"])
    print("output_contract required fields: %s" % (", ".join(req) if req else "(not specified)"))
    return 0


def cmd_audit(args):
    case = A.load_case(args.case, args.observed)
    _validate(case)
    res = A.audit(case["nodes"], case["relations"], case["observed"])
    labels = {n["id"]: n["label"] for n in case["nodes"]}
    for f in res["findings"]:
        print("[%s] (%s) %s -> %s" % (f["code"], f.get("fix"), f.get("relation_id", "-"), A._finding_text(f, labels)))
    print("issues: %d  ok: %s" % (len(res["findings"]), res["ok"]))
    if args.out:
        _dump(args.out, res)
    return 0


def cmd_plan(args):
    case = A.load_case(args.case, args.observed)
    return _run_plan(case, args.outdir, args.result, quiet=args.quiet)


def cmd_verify(args):
    case = A.load_case(args.case, args.observed)
    try:
        doc = _load(args.layout)
    except SystemExit:
        return 2
    res = A.verify_layout(doc, case)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        m = res["metrics"]
        print("verify: %s" % ("PASS" if res["ok"] else "FAIL"))
        print("nodes=%d edges=%d overlaps=%d out_of_bounds=%d edge_node_hits=%d crossings=%d min_gap=%s" % (
            m["nodes"], m["edges"], m["node_overlaps"], m["out_of_bounds"],
            m["edge_node_hits"], m["edge_crossings"], m["min_box_gap"]))
        for issue in res["issues"]:
            print("  issue: " + issue)
    return 0 if res["ok"] else 1


def cmd_demo(args):
    here = os.path.dirname(os.path.abspath(__file__))
    assets = os.path.join(os.path.dirname(here), "assets")
    case_path = os.path.join(assets, "sample_case.json")
    obs_path = os.path.join(assets, "sample_observed.json")
    case = A.load_case(case_path, obs_path)
    outdir = args.outdir
    code = _run_plan(case, outdir, quiet=True)
    with open(os.path.join(outdir, "report.txt"), "r", encoding="utf-8") as f:
        sys.stdout.write(f.read())
    if code != 0:
        print("demo verification failed")
    else:
        print("demo outputs in: %s" % outdir)
    return code


def build_parser():
    p = argparse.ArgumentParser(prog="relgraph", description="Relation diagram arrow audit and layout helper")
    sub = p.add_subparsers(dest="cmd")
    q = sub.add_parser("inspect", help="summarize a case.json")
    q.add_argument("case")
    q.add_argument("--observed", default=None)
    q.set_defaults(func=cmd_inspect)
    q = sub.add_parser("audit", help="compare observed arrows with the authoritative relations")
    q.add_argument("case")
    q.add_argument("--observed", default=None)
    q.add_argument("--out", default=None)
    q.set_defaults(func=cmd_audit)
    q = sub.add_parser("plan", help="audit, lay out, render SVG/prompt and write result.json")
    q.add_argument("case")
    q.add_argument("outdir")
    q.add_argument("--observed", default=None)
    q.add_argument("--result", default=None, help="extra result.json path, e.g. /app/output/result.json")
    q.add_argument("--quiet", action="store_true")
    q.set_defaults(func=cmd_plan)
    q = sub.add_parser("verify", help="re-check a layout.json against the case contract")
    q.add_argument("layout")
    q.add_argument("case")
    q.add_argument("--observed", default=None)
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_verify)
    q = sub.add_parser("demo", help="run the bundled fictional sample into a new directory")
    q.add_argument("outdir")
    q.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
