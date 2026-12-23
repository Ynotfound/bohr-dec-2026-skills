#!/usr/bin/env python3
"""Offline benchmark for the XRD figure repair skill (synthetic cases only).

Generates synthetic defective packages with scripts/demo_pack.py, runs the
executable fixer (fix_figure.py) on each of them and validates every repair
with the independent verifier scripts/verify_outputs.py.

Metrics:
  * element-level issue precision / recall / F1 (issues.json vs planted faults)
  * repair pass rate (independent verifier on the repaired output)
  * idempotence (re-running the fixer on its own output reports zero issues)
  * determinism (two runs byte-identical figure.svg + issues.json)
  * a deliberately naive text-only baseline for comparison

Usage:
    python -B scripts/demo_bench.py [--workdir DIR] [--json report.json]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import demo_pack  # noqa: E402
import verify_outputs  # noqa: E402

FIX = ROOT / "fix_figure.py"
if not FIX.is_file():
    FIX = HERE / "fix_figure.py"

EXTRA_CASES = [
    ("double4", ["card_sub", "name_color", "tick_pos", "sticks_color", "png_meta"]),
    ("single3", ["overlap", "plabel_value", "font_small"]),
    ("double4", ["formula_flat", "legend_text", "offcanvas", "font_big", "png_lowres"]),
]


def _expected(faults):
    out = set()
    for f in faults:
        out.update(demo_pack.FAULT_SPECS.get(f, []))
    return sorted(out)


def _run_fix(pkg, out):
    shutil.rmtree(out, ignore_errors=True)
    t0 = time.time()
    cp = subprocess.run([sys.executable, "-B", "-X", "utf8", str(FIX), str(pkg), str(out)],
                        capture_output=True, text=True, encoding="utf-8", timeout=120)
    dt = time.time() - t0
    summary = None
    if cp.returncode == 0:
        try:
            summary = json.loads(cp.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            summary = None
    return cp.returncode, summary, dt, cp.stderr


# --------------------------------------------------------------------------
# naive text-only baseline
# --------------------------------------------------------------------------

def _tag(el):
    return el.tag.split("}")[-1] if isinstance(el.tag, str) else ""


def _ids(root):
    return {el.get("id"): el for el in root.iter() if el.get("id")}


def _text_el(g):
    for d in g.iter():
        if _tag(d) == "text":
            return d
    return None


def naive_fix(pkg, out, demo):
    """Baseline: only compares plain text strings; ignores style/colour/font/geometry/PNG."""
    pkg, out = Path(pkg), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = json.loads((pkg / "data.json").read_text(encoding="utf-8-sig"))
    tree = ET.parse(pkg / "figure.svg")
    root = tree.getroot()
    ids = _ids(root)
    issues = []

    def want(eid, expected, problem, fix):
        g = ids.get(eid)
        if g is None:
            return
        t = _text_el(g)
        cur = "".join(t.itertext())
        if cur != expected:
            for c in list(t):
                t.remove(c)
            t.text = expected
            issues.append({"element": eid, "problem": problem, "fix": fix})

    samples = data.get("samples") or []
    panels = data.get("panels") or {}
    for i, s in enumerate(samples, start=1):
        name = s.get("name") or ""
        want(f"name-{i}", demo.formula_text(name), "样品名与 data.json 不一致", "按 data.json 修正样品名")
        want(f"legend-{i}", demo.formula_text(name), "图例文字与 data.json 不一致", "按 data.json 修正图例")
        card = s.get("card") or {}
        if card.get("name"):
            want(f"card-{i}", demo.formula_text(card["name"]), "卡片名称与 data.json 不一致", "按 data.json 修正卡片名称")
        for j, pk in enumerate(s.get("peaks") or [], start=1):
            import math
            want(f"plabel-{i}-{j}", f"{math.floor(float(pk) * 10 + 0.5) / 10:.1f}",
                 "峰位标注与 data.json 不一致", "按 data.json 峰位修正标注")
    for p in ("a", "b"):
        xr = (panels.get(p) or {}).get("x_range")
        if not xr:
            continue
        vals, dec = demo.nice_ticks(float(xr[0]), float(xr[1]))
        for k, v in enumerate(vals, start=1):
            eid = f"xtick-{p}{k}"
            g = ids.get(eid)
            if g is None:
                continue
            cur = "".join(_text_el(g).itertext())
            try:
                same = abs(float(cur) - float(v)) < 1e-6
            except ValueError:
                same = False
            if not same:
                want(eid, f"{v:.{dec}f}", "刻度文字与坐标轴不一致", "按坐标轴刻度修正文字")
        want(f"panel-{p}", f"({p})", "子图编号错误", "改为正确子图编号")
    (out / "figure.svg").write_text(
        "<?xml version='1.0' encoding='utf-8'?>\n" + ET.tostring(root, encoding="unicode") + "\n",
        encoding="utf-8", newline="\n")
    (out / "issues.json").write_text(json.dumps(issues, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8", newline="\n")
    shutil.copyfile(pkg / "figure.png", out / "figure.png")
    return issues


# --------------------------------------------------------------------------
# benchmark driver
# --------------------------------------------------------------------------

def run_bench(workdir=None, keep=False):
    work = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="xrd_bench_"))
    work.mkdir(parents=True, exist_ok=True)
    rows = []
    refs = {}
    for scen in ("single3", "double4"):
        pkg = work / f"ref_pkg_{scen}"
        out = work / f"ref_out_{scen}"
        demo_pack.build_package(pkg, scen, [])
        rc, summ, dt, err = _run_fix(pkg, out)
        assert rc == 0, err[-400:]
        refs[scen] = out / "figure.svg"

    cases = [("single3", []), ("double4", [])]
    cases += [("single3", list(demo_pack.MIXED_FAULTS)), ("double4", list(demo_pack.MIXED_FAULTS))]
    cases += [("single3", [f]) for f in sorted(demo_pack.FAULT_SPECS)]
    cases += [tuple(c) for c in EXTRA_CASES]

    det_tags = set()
    tp = fp = fn = 0
    pass_n = idem_n = det_n = 0
    times = []
    b_tp = b_fp = b_fn = b_pass = 0
    for idx, (scen, faults) in enumerate(cases):
        tag = scen + "_" + ("clean" if not faults else "_".join(faults))
        exp = _expected(faults)
        pkg = work / f"pkg_{idx:02d}"
        out = work / f"out_{idx:02d}"
        demo_pack.build_package(pkg, scen, faults)
        rc, summ, dt, err = _run_fix(pkg, out)
        times.append(dt)
        if rc != 0:
            rows.append({"tag": tag, "ok": False, "errors": [f"fixer exit {rc}: {err[-200:]}"]})
            continue
        rep = verify_outputs.verify(pkg, out, ref_svg=refs[scen], expect_elements=set(exp))
        got = set(rep["stats"].get("issue_elements", []))
        e = set(exp)
        tp += len(got & e)
        fp += len(got - e)
        fn += len(e - got)
        pass_n += 1 if rep["ok"] else 0
        # idempotence
        p2 = work / f"p2_{idx:02d}"
        o2 = work / f"o2_{idx:02d}"
        shutil.rmtree(p2, ignore_errors=True)
        shutil.copytree(pkg, p2)
        shutil.copyfile(out / "figure.svg", p2 / "figure.svg")
        shutil.copyfile(out / "figure.png", p2 / "figure.png")
        rc2, _, _, _ = _run_fix(p2, o2)
        iss2 = json.loads((o2 / "issues.json").read_text(encoding="utf-8")) if rc2 == 0 else None
        idem = rc2 == 0 and iss2 == []
        idem_n += 1 if idem else 0
        # determinism on a subset
        det = None
        if idx < 6 or tag in det_tags or not faults:
            ob = work / f"outb_{idx:02d}"
            rc3, _, _, _ = _run_fix(pkg, ob)
            det = rc3 == 0 and all(
                (out / n).read_bytes() == (ob / n).read_bytes() for n in ("figure.svg", "issues.json"))
            det_n += 1 if det else 0
        rows.append({"tag": tag, "ok": rep["ok"], "errors": rep["errors"][:4], "idem": idem, "det": det})
        # naive baseline on the same case
        bout = work / f"naive_{idx:02d}"
        b_issues = naive_fix(pkg, bout, demo_pack)
        brep = verify_outputs.verify(pkg, bout, ref_svg=refs[scen], expect_elements=set(exp))
        bgot = set(i["element"] for i in b_issues)
        b_tp += len(bgot & e)
        b_fp += len(bgot - e)
        b_fn += len(e - bgot)
        b_pass += 1 if brep["ok"] else 0

    def prf(tp, fp, fn):
        p = tp / (tp + fp) if tp + fp else 1.0
        r = tp / (tp + fn) if tp + fn else 1.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}

    det_cases = sum(1 for r in rows if r.get("det") is not None)
    report = {
        "cases": len(cases),
        "workdir": str(work),
        "our_fixer": dict(prf(tp, fp, fn), **{
            "repair_pass": f"{pass_n}/{len(cases)}",
            "idempotent": f"{idem_n}/{len(cases)}",
            "deterministic": f"{det_n}/{det_cases}",
            "mean_seconds": round(sum(times) / max(1, len(times)), 2),
            "max_seconds": round(max(times), 2) if times else 0.0,
        }),
        "naive_text_only_baseline": dict(prf(b_tp, b_fp, b_fn), **{
            "repair_pass": f"{b_pass}/{len(cases)}",
        }),
        "failed_cases": [r for r in rows if not r["ok"] or r.get("idem") is False],
    }
    if not keep and not workdir:
        shutil.rmtree(work, ignore_errors=True)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Offline benchmark for the XRD figure repair skill.")
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    report = run_bench(args.workdir)
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.json:
        Path(args.json).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0 if not report["failed_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
