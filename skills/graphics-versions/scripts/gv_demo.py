"""gv_demo.py - deterministic, fully synthetic self-test for the graphics-versions skill.

Everything drawn here is fictional (虚构样例): a 240x160 placeholder figure with a red circle,
a blue rectangle and a scale bar. No real experimental image, data or official case is included.
The demo simulates three consecutive local edits, a naive whole-image regeneration with global
drift (negative control) and a wrong-base run that loses an inherited edit.
"""
import json
from pathlib import Path

from gv_case import build_plan, build_prompt, round_mask
from gv_png import (Image, composite, diff_images, fill_circle, fill_rect, read_png,
                    rect_outline, save_mask, sha256_file, verdicts, write_png)
from gv_verify import finalize_outputs, verify_result, write_json

W, H = 240, 160
BG = (252, 252, 250, 255)
FRAME = (60, 60, 64, 255)
HEADER_A = (96, 100, 110, 255)
HEADER_B = (140, 144, 152, 255)
LEGEND_A = (90, 90, 100, 255)
LEGEND_B = (150, 150, 160, 255)
A_CX, A_CY, A_R = 78, 88, 24
A_OLD = (196, 44, 44)
A_NEW = (40, 150, 72)
B_X0, B_Y0, B_X1, B_Y1 = 142, 62, 200, 116
B_OLD = (44, 72, 176)
B_NEW = (224, 124, 36)
S_X0, S_Y0, S_X1, S_Y1 = 160, 136, 216, 140
S_OLD = (40, 40, 44)
S_NEW = (20, 120, 110)
DRIFT = (6, 4, 3)
EDITS = {"r1": (A_OLD, A_NEW), "r2": (B_OLD, B_NEW), "r3": (S_OLD, S_NEW)}


def build_demo_case():
    """Return a fictional case dict written for self-tests only (虚构样例)."""
    return {
        "case_id": "SYNTH-GV-DEMO-001",
        "note": "虚构样例（synthetic placeholder），仅为自测构造，不代表任何真实实验或官方评分。",
        "original_image": "original.png",
        "rounds": [
            {
                "round_id": "r1",
                "base_version": "原图",
                "target": {"name": "对象A（红色圆点）", "bbox": [50, 60, 106, 116]},
                "change": "将对象A（红色圆点）的填充颜色由红色改为绿色",
                "protect": ["对象B", "比例尺色条", "边框", "标题条", "图例色块"],
                "output_file": "final_r1.png",
            },
            {
                "round_id": "r2",
                "base_version": "上一版",
                "target": {"name": "对象B（蓝色矩形）", "bbox": [138, 58, 204, 120]},
                "change": "将对象B（蓝色矩形）的填充颜色由蓝色改为橙色",
                "protect": ["对象A", "比例尺色条", "边框", "标题条", "图例色块"],
                "output_file": "final_r2.png",
            },
            {
                "round_id": "r3",
                "base_version": "v2",
                "target": {"name": "比例尺色条", "bbox": [156, 132, 220, 144]},
                "change": "将比例尺色条由深灰色改为青绿色，长度与位置不变",
                "protect": ["对象A", "对象B", "边框", "标题条", "图例色块"],
                "output_file": "final_r3.png",
            },
        ],
        "output_contract": {
            "required_fields": ["case_id", "status", "rounds", "changelog", "comparison", "metrics"],
        },
    }


def build_original():
    """Draw the fictional base figure (deterministic pixel art)."""
    img = Image(W, H, fill=BG)
    rect_outline(img, 12, 12, 228, 148, FRAME, width=2)
    fill_rect(img, 22, 22, 90, 30, HEADER_A)
    fill_rect(img, 98, 22, 140, 30, HEADER_B)
    fill_rect(img, 152, 22, 172, 30, LEGEND_A)
    fill_rect(img, 180, 22, 212, 30, LEGEND_B)
    fill_circle(img, A_CX, A_CY, A_R, A_OLD + (255,))
    fill_rect(img, B_X0, B_Y0, B_X1, B_Y1, B_OLD + (255,))
    fill_rect(img, S_X0, S_Y0, S_X1, S_Y1, S_OLD + (255,))
    return img


def simulate_raw(base, old_rgb, new_rgb, mask_bits, drift=DRIFT):
    """Fictional model output: edit applied correctly inside mask, global drift outside mask.

    The outside drift (+6,+4,+3 clamped) models a naive whole-image regeneration that changes
    every protected pixel; composite() is expected to remove it.
    """
    out = base.copy()
    p = out.pixels
    o0, o1, o2 = old_rgb
    n0, n1, n2 = new_rgb
    d0, d1, d2 = drift
    for i in range(base.width * base.height):
        j = i * 4
        if mask_bits[i]:
            if p[j] == o0 and p[j + 1] == o1 and p[j + 2] == o2:
                p[j] = n0
                p[j + 1] = n1
                p[j + 2] = n2
        else:
            r = p[j] + d0
            g = p[j + 1] + d1
            b = p[j + 2] + d2
            p[j] = 255 if r > 255 else r
            p[j + 1] = 255 if g > 255 else g
            p[j + 2] = 255 if b > 255 else b
    return out


def _inherited_mask(prev_bits_list, cur_bits):
    n = len(cur_bits)
    out = bytearray(n)
    for bits in prev_bits_list:
        for i in range(n):
            if bits[i] and not cur_bits[i]:
                out[i] = 1
    return out


def _inherited_check(base_img, final_img, inh_bits, inherited_rounds):
    if not inherited_rounds:
        return {"inherited_rounds": [], "mask_pixels": 0, "changed": 0, "changed_ratio": 0.0, "ok": True}
    st = diff_images(base_img, final_img, inh_bits)
    return {
        "inherited_rounds": list(inherited_rounds),
        "mask_pixels": st["mask_pixels"],
        "changed": st["changed_inside"],
        "changed_ratio": st["inside_changed_ratio"],
        "ok": st["changed_inside"] == 0,
    }


def _wrong_base_experiment(out, orig_img, finals, masks):
    """Negative control: round 2 mistakenly uses original.png instead of final_r1.png."""
    bits_r2 = masks["r2"]
    raw_wrong = simulate_raw(orig_img, B_OLD, B_NEW, bits_r2)
    wrong_final = composite(orig_img, raw_wrong, bits_r2, feather=0)
    write_png(out / "wrong_final_r2.png", wrong_final, with_alpha=False)
    f1 = finals["r1"]
    inh_stats = diff_images(f1, wrong_final, masks["r1"])
    vs_stats = diff_images(f1, wrong_final, bits_r2)
    vs_codes = verdicts(vs_stats, mask_given=True)
    return {
        "description": "反例实验：第2轮误用原图 original.png 当底图（正确底图应为上一版 final_r1.png）。",
        "wrong_base": "original.png",
        "correct_base": "final_r1.png",
        "wrong_final": "wrong_final_r2.png",
        "inherited_mask": "mask_r1.png",
        "inherited_check": {
            "mask_pixels": inh_stats["mask_pixels"],
            "changed": inh_stats["changed_inside"],
            "changed_ratio": inh_stats["inside_changed_ratio"],
            "ok": inh_stats["changed_inside"] == 0,
        },
        "vs_correct_base": vs_stats,
        "verdicts": vs_codes,
    }
import sys


def run_demo(outdir, workdir="/app/work", skill_root="/skills/weekly-skill"):
    """Run the full synthetic pipeline in outdir and return a JSON-serializable report."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    case = build_demo_case()
    write_png(out / "original.png", build_original(), with_alpha=False)
    orig_img = read_png(out / "original.png")
    plan = build_plan(case, case_path=None, search_dirs=[out])
    masks = {}
    finals = {}
    pending = []
    for rp in plan.get("rounds", []):
        rid = rp["round_id"]
        prompt_text = build_prompt(case, plan, rid, workdir=workdir, skill_root=skill_root)
        (out / ("prompt_%s.md" % rid)).write_text(prompt_text, encoding="utf8", newline="\n")
        bits = round_mask(rp, W, H)
        masks[rid] = bits
        save_mask(out / ("mask_%s.png" % rid), bits, W, H)
        base_name = rp.get("base_file")
        base_img = read_png(out / base_name) if (base_name and (out / base_name).is_file()) else orig_img
        old_rgb, new_rgb = EDITS[rid]
        raw = simulate_raw(base_img, old_rgb, new_rgb, bits)
        write_png(out / ("raw_%s.png" % rid), raw, with_alpha=False)
        naive_stats = diff_images(base_img, raw, bits)
        naive_codes = verdicts(naive_stats, mask_given=True)
        final = composite(base_img, raw, bits, feather=0)
        write_png(out / ("final_%s.png" % rid), final, with_alpha=False)
        finals[rid] = final
        pending.append({"round_id": rid, "bits": bits, "naive_stats": naive_stats, "naive_verdicts": naive_codes})
    plan2 = build_plan(case, case_path=None, search_dirs=[out])
    audit_rounds = {}
    for rp, item in zip(plan2.get("rounds", []), pending):
        rid = item["round_id"]
        base_name = rp.get("base_file")
        base_img = read_png(out / base_name) if (base_name and (out / base_name).is_file()) else orig_img
        final = finals[rid]
        final_stats = diff_images(base_img, final, item["bits"])
        final_codes = verdicts(final_stats, mask_given=True)
        inherited = rp.get("inherited_rounds", []) or []
        inh_bits = _inherited_mask([masks[x] for x in inherited if x in masks], item["bits"])
        audit_rounds[rid] = {
            "base_version": rp.get("base_version"),
            "base_file": rp.get("base_file"),
            "base_sha256": rp.get("base_sha256"),
            "final_stats": final_stats,
            "verdicts": final_codes,
            "inherited_check": _inherited_check(base_img, final, inh_bits, inherited),
            "naive_stats": item["naive_stats"],
            "naive_verdicts": item["naive_verdicts"],
        }
    wrong = _wrong_base_experiment(out, orig_img, finals, masks)
    naive_out = [audit_rounds[k]["naive_stats"]["outside_changed_ratio"] for k in audit_rounds]
    ours_out = [audit_rounds[k]["final_stats"]["outside_changed_ratio"] for k in audit_rounds]
    audit_summary = {
        "rounds_audited": len(audit_rounds),
        "rounds_clean": sum(1 for v in audit_rounds.values() if not v["verdicts"]),
        "pixels_per_image": W * H,
        "ours_outside_changed_ratio_max": max(ours_out) if ours_out else None,
        "naive_outside_changed_ratio_max": max(naive_out) if naive_out else None,
        "naive_violations": sum(1 for v in audit_rounds.values() if "PROTECTED_VIOLATION" in v["naive_verdicts"]),
        "inherited_violations_ours": sum(1 for v in audit_rounds.values() if not v["inherited_check"]["ok"]),
        "wrong_base_inherited_changed_ratio": wrong["inherited_check"]["changed_ratio"],
        "wrong_base_verdicts": wrong["verdicts"],
        "note": "虚构样例自测，不代表官方评分",
    }
    audit = {
        "note": "synthetic demo audit（虚构样例），仅用于自测；不代表任何真实实验或官方评分",
        "rounds": audit_rounds,
        "wrong_base": wrong,
        "summary": audit_summary,
    }
    write_json(out / "audit.json", audit)
    result = finalize_outputs(case, plan2, out, audit=audit)
    ver = verify_result(case, result, out, plan=plan2)
    res_by_round = {r.get("round_id"): r for r in result.get("rounds", [])}
    rounds_report = []
    for rp in plan2.get("rounds", []):
        rid = rp["round_id"]
        ar = audit_rounds[rid]
        rrec = res_by_round.get(rid, {})
        rounds_report.append({
            "round_id": rid,
            "base_ref": rp.get("base_ref"),
            "base_ref_how": rp.get("base_ref_how"),
            "base_version": rp.get("base_version"),
            "base_file": rp.get("base_file"),
            "base_file_status": rp.get("base_file_status"),
            "inherited_rounds": rp.get("inherited_rounds"),
            "plan_status": rp.get("status"),
            "result_status": rrec.get("status"),
            "mask_pixels": ar["final_stats"]["mask_pixels"],
            "inside_changed_ratio": ar["final_stats"]["inside_changed_ratio"],
            "outside_changed_ratio": ar["final_stats"]["outside_changed_ratio"],
            "verdicts": ar["verdicts"],
            "naive_outside_changed_ratio": ar["naive_stats"]["outside_changed_ratio"],
            "naive_verdicts": ar["naive_verdicts"],
            "inherited_check": ar["inherited_check"],
            "final_sha256": rrec.get("final_sha256"),
        })
    return {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "outdir": str(out),
        "original_sha256": sha256_file(out / "original.png"),
        "plan_status": plan2.get("status"),
        "rounds": rounds_report,
        "wrong_base": {
            "wrong_final": wrong["wrong_final"],
            "inherited_mask_pixels": wrong["inherited_check"]["mask_pixels"],
            "inherited_changed": wrong["inherited_check"]["changed"],
            "inherited_changed_ratio": wrong["inherited_check"]["changed_ratio"],
            "inherited_ok": wrong["inherited_check"]["ok"],
            "vs_correct_base_outside_changed_ratio": wrong["vs_correct_base"]["outside_changed_ratio"],
            "vs_correct_base_inside_changed_ratio": wrong["vs_correct_base"]["inside_changed_ratio"],
            "verdicts": wrong["verdicts"],
        },
        "audit_summary": audit_summary,
        "verify": {"ok": ver["ok"], "passed": ver["passed"], "total": ver["total"]},
        "outputs": sorted(f.name for f in out.iterdir() if f.is_file()),
    }


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    outdir = args[0] if args else "gv-demo"
    report = run_demo(outdir)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["verify"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
