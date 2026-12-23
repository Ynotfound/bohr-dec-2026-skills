"""gv.py - command line entry for the graphics-versions skill (pure stdlib, deterministic).

Subcommands: inspect, plan, prompt, mask, diff, composite, finalize, verify, demo.
Exit codes: 0 ok; 1 error/verify failure; 3 plan blocked.
"""
import argparse
import json
import sys
from pathlib import Path

from gv_case import (CaseError, build_plan, build_prompt, inspect_case, load_case, parse_rounds,
                     round_mask)
from gv_png import (PNGError, RegionError, composite, diff_images, dilate_mask, load_mask, read_png,
                    save_mask, sha256_file, verdicts, write_png)
from gv_verify import finalize_outputs, verify_result, write_json


def _dump(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True))


def _load_audit(path):
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf8"))


def cmd_inspect(args):
    case = load_case(args.case)
    _dump(inspect_case(case, case_path=args.case))
    return 0


def cmd_plan(args):
    case = load_case(args.case)
    plan = build_plan(case, case_path=args.case, search_dirs=args.search_dir or [])
    if args.out:
        write_json(args.out, plan)
    _dump(plan)
    return 3 if plan.get("status") == "blocked" else 0


def cmd_prompt(args):
    case = load_case(args.case)
    plan = build_plan(case, case_path=args.case, search_dirs=args.search_dir or [])
    text = build_prompt(case, plan, args.round, workdir=args.workdir, skill_root=args.skill_root)
    if args.out:
        p = Path(args.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf8", newline="\n")
        brief = {"round": args.round, "prompt_file": str(p), "bytes": p.stat().st_size,
                 "sha256": sha256_file(p), "plan_status": plan.get("status"),
                 "plan_issues": [e.get("issues") for e in plan.get("rounds", []) if e.get("round_id") == args.round]}
        _dump(brief)
    else:
        print(text, end="")
    return 0


def cmd_mask(args):
    case = load_case(args.case)
    rounds, _key = parse_rounds(case)
    rec = None
    for r in rounds:
        if r["round_id"] == args.round:
            rec = r
            break
    if rec is None:
        raise CaseError("round not found: %s" % args.round)
    if args.base:
        img = read_png(args.base)
        w, h = img.width, img.height
    elif args.width and args.height:
        w, h = args.width, args.height
    else:
        raise CaseError("mask needs --base IMAGE or --width/--height")
    bits = round_mask(rec, w, h)
    if args.dilate:
        bits = dilate_mask(bits, w, h, args.dilate)
    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    save_mask(p, bits, w, h)
    info = {"round": args.round, "mask_file": str(p), "width": w, "height": h,
            "mask_pixels": sum(1 for b in bits if b), "dilate": int(args.dilate or 0),
            "bytes": p.stat().st_size, "sha256": sha256_file(p)}
    _dump(info)
    return 0


def cmd_diff(args):
    base = read_png(args.base)
    edited = read_png(args.edit)
    bits = None
    if args.mask:
        bits, mw, mh = load_mask(args.mask)
        if (mw, mh) != (base.width, base.height):
            raise PNGError("mask size %dx%d does not match base %dx%d" % (mw, mh, base.width, base.height))
    stats = diff_images(base, edited, bits)
    codes = verdicts(stats, mask_given=bits is not None)
    out = {"base": args.base, "edited": args.edit, "mask": args.mask, "stats": stats, "verdicts": codes}
    if args.out:
        write_json(args.out, out)
    _dump(out)
    if not stats.get("same_dimensions"):
        return 1
    if args.strict and codes:
        return 1
    return 0


def cmd_composite(args):
    base = read_png(args.base)
    edited = read_png(args.edited)
    bits, mw, mh = load_mask(args.mask)
    if (mw, mh) != (base.width, base.height):
        raise PNGError("mask size %dx%d does not match base %dx%d" % (mw, mh, base.width, base.height))
    final = composite(base, edited, bits, feather=int(args.feather or 0))
    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_png(p, final, with_alpha=False)
    stats = diff_images(base, final, bits)
    codes = verdicts(stats, mask_given=True)
    out = {"out": args.out, "feather": int(args.feather or 0), "bytes": p.stat().st_size,
           "sha256": sha256_file(p), "stats": stats, "verdicts": codes}
    if args.out_json:
        write_json(args.out_json, out)
    _dump(out)
    return 0


def cmd_finalize(args):
    case = load_case(args.case)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    dirs = [outdir] + list(args.search_dir or [])
    plan = build_plan(case, case_path=args.case, search_dirs=dirs)
    audit = _load_audit(args.audit)
    result = finalize_outputs(case, plan, outdir, audit=audit)
    brief = {
        "outdir": str(outdir),
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "plan_status": plan.get("status"),
        "changelog": result.get("changelog"),
        "comparison": result.get("comparison"),
        "result_file": str(outdir / "result.json"),
        "result_sha256": sha256_file(outdir / "result.json"),
        "summary": result.get("summary"),
        "rounds": [{"round_id": r.get("round_id"), "status": r.get("status"),
                    "final_image": r.get("final_image")} for r in result.get("rounds", [])],
        "uncertainties": result.get("uncertainties"),
        "missing_contract_fields": result.get("missing_contract_fields"),
    }
    if args.out:
        write_json(args.out, result)
    _dump(brief)
    return 0


def cmd_verify(args):
    case = load_case(args.case)
    outdir = Path(args.outdir)
    rp = outdir / "result.json"
    if not rp.is_file():
        raise CaseError("result.json not found in outdir: %s" % outdir)
    result = json.loads(rp.read_text(encoding="utf8"))
    plan = build_plan(case, case_path=args.case, search_dirs=[outdir] + list(args.search_dir or []))
    ver = verify_result(case, result, outdir, plan=plan)
    brief = {"ok": ver["ok"], "passed": ver["passed"], "total": ver["total"], "failed": ver["failed"]}
    if args.full:
        brief["checks"] = ver["checks"]
    _dump(brief)
    return 0 if ver["ok"] else 1


def cmd_demo(args):
    from gv_demo import run_demo
    report = run_demo(args.outdir)
    if args.out:
        write_json(args.out, report)
    _dump(report)
    return 0 if report.get("verify", {}).get("ok") else 1


def build_parser():
    p = argparse.ArgumentParser(prog="gv.py", description="graphics-versions: deterministic helpers for local figure edits and version lineage.")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("inspect", help="summarize detected case structure")
    s.add_argument("case")
    s.set_defaults(func=cmd_inspect)

    s = sub.add_parser("plan", help="resolve version lineage and build the edit plan (exit 3 if blocked)")
    s.add_argument("case")
    s.add_argument("--search-dir", action="append", default=[])
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_plan)

    s = sub.add_parser("prompt", help="build the prompt pack for one round")
    s.add_argument("case")
    s.add_argument("--round", required=True)
    s.add_argument("--workdir", default="/app/work")
    s.add_argument("--skill-root", default="/skills/weekly-skill")
    s.add_argument("--search-dir", action="append", default=[])
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_prompt)

    s = sub.add_parser("mask", help="rasterize a round target region into a mask PNG")
    s.add_argument("case")
    s.add_argument("--round", required=True)
    s.add_argument("--base", default=None)
    s.add_argument("--width", type=int, default=None)
    s.add_argument("--height", type=int, default=None)
    s.add_argument("--dilate", type=int, default=0)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_mask)

    s = sub.add_parser("diff", help="pixel diff and verdict codes (--mask optional)")
    s.add_argument("--base", required=True)
    s.add_argument("--edit", required=True)
    s.add_argument("--mask", default=None)
    s.add_argument("--strict", action="store_true")
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_diff)

    s = sub.add_parser("composite", help="paste edited pixels inside the mask back onto the base")
    s.add_argument("--base", required=True)
    s.add_argument("--edited", required=True)
    s.add_argument("--mask", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--feather", type=int, default=0)
    s.add_argument("--out-json", default=None)
    s.set_defaults(func=cmd_composite)

    s = sub.add_parser("finalize", help="write compare.png, changelog.md and result.json")
    s.add_argument("case")
    s.add_argument("--outdir", required=True)
    s.add_argument("--audit", default=None)
    s.add_argument("--search-dir", action="append", default=[])
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_finalize)

    s = sub.add_parser("verify", help="verify result.json against case files (exit 1 on failure)")
    s.add_argument("case")
    s.add_argument("--outdir", required=True)
    s.add_argument("--search-dir", action="append", default=[])
    s.add_argument("--full", action="store_true")
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("demo", help="run the synthetic self-test")
    s.add_argument("outdir", nargs="?", default="gv-demo")
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_demo)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (CaseError, PNGError, RegionError, OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
