#!/usr/bin/env python3
"""Independent output verifier for the XRD figure self-check & repair skill.

Validates a repair result directory (figure.svg / figure.png / issues.json)
against the input package and the public contract.  Pure standard library,
offline and deterministic.  Intentionally re-implements the checks instead of
importing fix_figure.py so that bugs in the fixer are not mirrored here.

Usage:
    python -B scripts/verify_outputs.py <pkg_dir> <out_dir>
        [--ref <clean_fixed.svg>] [--expect id1,id2,...]
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

PNG_SIG = b"\x89PNG\r\n\x1a\n"
NUM_ATTRS = {"x", "y", "x1", "y1", "x2", "y2", "width", "height", "font-size",
             "stroke-width", "dx", "dy", "font-size", "opacity"}
POS_ATTRS = {"x", "y", "x1", "y1", "x2", "y2", "width", "height", "dx", "dy"}
FONT_ATTRS = {"font-size", "stroke-width", "opacity"}


def _tag(el):
    return el.tag.split("}")[-1] if isinstance(el.tag, str) else "#comment"


def _ids(root):
    return {el.get("id"): el for el in root.iter() if el.get("id")}


def _text_el(group):
    for d in group.iter():
        if _tag(d) == "text":
            return d
    return None


def _shape_sig(group, tags=("line", "path", "polyline")):
    """Tag + attribute signature for line/path/polyline shapes (e.g. sticks)."""
    out = []
    for x in group.iter():
        tag = _tag(x)
        if tag in tags:
            attrs = tuple(sorted((k, (v or "").strip()) for k, v in x.attrib.items() if k != "id"))
            out.append((tag, attrs))
    return out


# --------------------------------------------------------------------------
# PNG metadata (independent chunk parser)
# --------------------------------------------------------------------------

def png_info(path):
    data = Path(path).read_bytes()
    if not data.startswith(PNG_SIG):
        return None
    pos = 8
    info = {"width": None, "height": None, "ppm_x": None, "ppm_y": None, "unit": None, "dpi": None}
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR" and len(body) >= 8:
            info["width"], info["height"] = struct.unpack(">II", body[:8])
        elif typ == b"pHYs" and len(body) >= 9:
            info["ppm_x"], info["ppm_y"], info["unit"] = struct.unpack(">IIB", body[:9])
            if info["unit"] == 1 and info["ppm_x"]:
                info["dpi"] = info["ppm_x"] * 0.0254
        elif typ == b"IEND":
            break
        pos += 12 + ln
    return info


# --------------------------------------------------------------------------
# element signature comparison
# --------------------------------------------------------------------------

def elem_sig(el):
    attrs = []
    for k, v in el.attrib.items():
        if k == "id":
            continue
        attrs.append((k, v.strip()))
    attrs.sort()
    txt = "".join(el.itertext()) if _tag(el) == "text" else None
    kids = [elem_sig(c) for c in el if isinstance(c.tag, str)]
    return (_tag(el), tuple(attrs), txt, tuple(kids))


def _attr_close(key, a, b, tol_pos):
    if key in NUM_ATTRS:
        try:
            fa, fb = float(a), float(b)
        except ValueError:
            return a == b
        tol = tol_pos if key in POS_ATTRS else 0.05
        return abs(fa - fb) <= tol
    if key in ("fill", "stroke"):
        return a.lower() == b.lower()
    return a == b


def sig_close(a, b, tol_pos, path="root"):
    diffs = []
    if a[0] != b[0]:
        return [f"{path}: tag {a[0]} != {b[0]}"]
    da, db = dict(a[1]), dict(b[1])
    for k in sorted(set(da) | set(db)):
        if k not in da or k not in db:
            diffs.append(f"{path}: attr {k} only in one side")
        elif not _attr_close(k, da[k], db[k], tol_pos):
            diffs.append(f"{path}: attr {k} {da[k]!r} != {db[k]!r}")
    if a[2] != b[2]:
        diffs.append(f"{path}: text {a[2]!r} != {b[2]!r}")
    if len(a[3]) != len(b[3]):
        diffs.append(f"{path}: child count {len(a[3])} != {len(b[3])}")
    else:
        for i, (ca, cb) in enumerate(zip(a[3], b[3])):
            diffs.extend(sig_close(ca, cb, tol_pos, f"{path}/{ca[0]}[{i}]"))
    return diffs


def _canvas(root):
    def nums(s):
        return [float(x) for x in (s or "").replace(",", " ").split()]

    try:
        vb = nums(root.get("viewBox"))
    except ValueError:
        vb = []
    return {"width": (root.get("width") or "").strip(), "height": (root.get("height") or "").strip(),
            "viewBox": [round(v, 4) for v in vb]}


# --------------------------------------------------------------------------
# main verification
# --------------------------------------------------------------------------

def verify(pkg_dir, out_dir, ref_svg=None, expect_elements=None, ref_out_dir=None):
    pkg = Path(pkg_dir)
    out = Path(out_dir)
    errors = []
    stats = {}
    for name in ("figure.svg", "figure.png", "issues.json"):
        if not (out / name).is_file():
            errors.append(f"缺少输出文件 {name}")
    if errors:
        return {"ok": False, "errors": errors, "stats": stats}
    data = json.loads((pkg / "data.json").read_text(encoding="utf-8-sig"))
    width_cm = data.get("width_cm") or (8.3 if data.get("column") == "single" else 17.1)
    in_root = ET.parse(pkg / "figure.svg").getroot()
    out_root = ET.parse(out / "figure.svg").getroot()
    out_ids = _ids(out_root)
    in_ids = _ids(in_root)

    # ---- issues.json contract
    try:
        issues = json.loads((out / "issues.json").read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        issues = None
        errors.append(f"issues.json 不是合法 JSON: {exc}")
    if issues is not None:
        if not isinstance(issues, list):
            errors.append("issues.json 顶层必须为 JSON 数组")
            issues = []
        for k, it in enumerate(issues):
            if not isinstance(it, dict):
                errors.append(f"issues[{k}] 不是对象")
                continue
            for key in ("element", "problem", "fix"):
                if not isinstance(it.get(key), str) or not it.get(key).strip():
                    errors.append(f"issues[{k}].{key} 缺失或为空")
            el = it.get("element")
            if isinstance(el, str) and el not in out_ids and el != "figure.png":
                errors.append(f"issues[{k}].element={el!r} 不是图中元素 id")
        elems = [it.get("element") for it in issues if isinstance(it, dict)]
        stats["issue_elements"] = sorted(set(elems))
        stats["issue_count"] = len(issues)
        if len(elems) != len(set(elems)):
            errors.append("issues.json 同一元素存在重复条目")
        if expect_elements is not None:
            exp = set(expect_elements)
            got = set(elems)
            if exp - got:
                errors.append(f"漏报问题元素: {sorted(exp - got)}")
            if got - exp:
                errors.append(f"误报问题元素: {sorted(got - exp)}")

    # ---- canvas / id / text-count invariants
    if _canvas(in_root) != _canvas(out_root):
        errors.append(f"画布尺寸被修改: {_canvas(in_root)} -> {_canvas(out_root)}")
    if set(in_ids) != set(out_ids):
        errors.append(f"id 集合变化: 增 {sorted(set(out_ids) - set(in_ids))} 删 {sorted(set(in_ids) - set(out_ids))}")
    in_all = [el for el in in_root.iter() if isinstance(el.tag, str)]
    out_all = [el for el in out_root.iter() if isinstance(el.tag, str)]
    stats["svg_elements"] = len(out_all)
    if len(in_all) != len(out_all):
        errors.append(f"SVG 元素总数变化 {len(in_all)} -> {len(out_all)}")
    text_in = len([e for e in in_all if _tag(e) == "text"])
    text_out = len([e for e in out_all if _tag(e) == "text"])
    if text_in != text_out:
        errors.append(f"text 元素数量变化 {text_in} -> {text_out}")
    for eid in in_ids:
        if eid in out_ids and eid not in (expect_elements or set()):
            ti = _text_el(in_ids[eid]) if _tag(in_ids[eid]) != "text" else None
            to = _text_el(out_ids[eid]) if _tag(out_ids[eid]) != "text" else None
            ci = len(list(in_ids[eid].iter())) if ti is not None else 0
            co = len(list(out_ids[eid].iter())) if to is not None else 0
            if ci != co:
                errors.append(f"{eid}: 子节点数变化 {ci} -> {co}")
    # ---- experimental curves & sticks geometry invariants
    if expect_elements is not None:
        stick_change_ok = set(expect_elements)
    else:
        # without ground truth, a sticks group may only change if issues.json documents it
        stick_change_ok = set(it.get("element") for it in (issues or []) if isinstance(it, dict))
    for eid in sorted(in_ids):
        if eid.startswith("curve-a") or eid.startswith("curve-b"):
            pi = [p.get("d") for p in in_ids[eid].iter() if _tag(p) == "path"]
            po = [p.get("d") for p in out_ids[eid].iter() if _tag(p) == "path"] if eid in out_ids else []
            if pi != po:
                errors.append(f"{eid}: 实验曲线数据/位置被改动")
        if eid.startswith("sticks-") and eid in out_ids and eid not in stick_change_ok:
            if _shape_sig(in_ids[eid]) != _shape_sig(out_ids[eid]):
                errors.append(f"{eid}: 原本正确的卡片竖线坐标/形状被改动")
    # ---- reference comparison (clean fixed SVG produced by the same pipeline)
    if ref_svg is not None:
        ref_root = ET.parse(ref_svg).getroot()
        ref_ids = _ids(ref_root)

        def _is_container(el):
            return any(d.get("id") for d in el.iter() if d is not el)

        bad = []
        for eid in sorted(set(out_ids) & set(ref_ids)):
            if _is_container(out_ids[eid]) or _is_container(ref_ids[eid]):
                continue  # wrapper groups: their id-bearing children are compared individually
            tol = 0.75 if eid in (expect_elements or set()) else 0.01
            diffs = sig_close(elem_sig(out_ids[eid]), elem_sig(ref_ids[eid]), tol, eid)
            bad.extend(diffs)
        stats["ref_diffs"] = len(bad)
        for b in bad[:12]:
            errors.append("与规范参考不一致: " + b)
    # ---- PNG conformance (always required for repaired output)
    pinfo = png_info(out / "figure.png")
    stats["png"] = pinfo
    if not pinfo or not pinfo.get("width") or not pinfo.get("height"):
        errors.append("figure.png 无法解析")
    else:
        if pinfo["dpi"] is None:
            errors.append("figure.png 缺少 pHYs dpi 元数据")
        elif pinfo["dpi"] < 299.5:
            errors.append(f"figure.png dpi 低于 300 ({pinfo['dpi']:.2f})")
        if pinfo["dpi"]:
            cm = pinfo["width"] / pinfo["dpi"] * 2.54
            if abs(cm - float(width_cm)) > max(0.06, 0.006 * float(width_cm)):
                errors.append(f"figure.png 宽度 {cm:.3f} cm 与 width_cm={width_cm} 不符")
    return {"ok": not errors, "errors": errors, "stats": stats}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify repaired XRD figure outputs (stdlib only).")
    ap.add_argument("pkg_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--ref", default=None, help="clean reference figure.svg")
    ap.add_argument("--expect", default=None, help="comma separated expected issue element ids")
    args = ap.parse_args(argv)
    expect = [x.strip() for x in args.expect.split(",") if x.strip()] if args.expect is not None else None
    rep = verify(args.pkg_dir, args.out_dir, args.ref, expect)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
