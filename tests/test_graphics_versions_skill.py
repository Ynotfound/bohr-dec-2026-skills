"""Tests for the graphics-versions skill (stdlib only, deterministic).

All images used here are synthetic (虚构样例) and generated in temporary directories.
Run: python -B -m unittest discover -s tests -p "test_graphics_versions_skill.py" -v
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "graphics-versions"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import gv_case  # noqa: E402
import gv_demo  # noqa: E402
import gv_png  # noqa: E402
import gv_verify  # noqa: E402
from gv_png import (Image, PNGError, RegionError, composite, diff_images, dilate_mask,  # noqa: E402
                    load_mask, read_png, region_mask, save_mask, sha256_file, verdicts, write_png)

GV = str(SCRIPTS / "gv.py")
WHITE = (255, 255, 255, 255)


def run_cli(*args, cwd=None):
    cp = subprocess.run([sys.executable, "-B", "-X", "utf8", GV] + [str(a) for a in args],
                        cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        encoding="utf8")
    return cp.returncode, cp.stdout, cp.stderr


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gvtest-"))

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def work(self, name="work"):
        d = self.tmp / name
        d.mkdir(parents=True, exist_ok=True)
        return d


class PixelToolsTest(TmpCase):
    def test_png_roundtrip_and_errors(self):
        img = Image(8, 6, fill=(10, 20, 30, 255))
        img.set(3, 4, (200, 100, 50, 128))
        p = self.tmp / "a.png"
        write_png(p, img, with_alpha=False)
        self.assertEqual(p.read_bytes()[:8], bytes([137, 80, 78, 71, 13, 10, 26, 10]))
        back = read_png(p)
        self.assertEqual((back.width, back.height), (8, 6))
        self.assertEqual(back.get(3, 4), (200, 100, 50, 255))
        self.assertEqual(back.get(0, 0), (10, 20, 30, 255))
        p2 = self.tmp / "b.png"
        write_png(p2, img, with_alpha=True)
        self.assertEqual(read_png(p2).get(3, 4), (200, 100, 50, 128))
        p3 = self.tmp / "c.png"
        write_png(p3, img, with_alpha=True)
        self.assertEqual(p2.read_bytes(), p3.read_bytes())
        self.assertEqual(sha256_file(p), hashlib.sha256(p.read_bytes()).hexdigest())
        bad = self.tmp / "bad.png"
        bad.write_bytes(b"not a png at all")
        with self.assertRaises(PNGError):
            read_png(bad)
        with self.assertRaises(PNGError):
            Image(0, 5)

    def test_region_mask_shapes_and_units(self):
        bits = region_mask({"bbox": [2, 3, 6, 8]}, 10, 10)
        self.assertEqual(sum(bits), 20)
        self.assertEqual(bits[3 * 10 + 2], 1)
        self.assertEqual(bits[3 * 10 + 6], 0)
        self.assertEqual(bits[8 * 10 + 2], 0)
        tri = region_mask({"polygon": [[0, 0], [8, 0], [0, 8]]}, 10, 10)
        self.assertEqual(tri[1 * 10 + 1], 1)
        self.assertEqual(tri[7 * 10 + 7], 0)
        circ = region_mask({"circle": {"center": [5, 5], "radius": 3}}, 12, 12)
        self.assertEqual(circ[5 * 12 + 5], 1)
        self.assertEqual(circ[5 * 12 + 9], 0)
        ell = region_mask({"ellipse": {"center": [5, 5], "rx": 4, "ry": 2}}, 12, 12)
        self.assertEqual(ell[5 * 12 + 5], 1)
        self.assertEqual(ell[5 * 12 + 9], 0)
        norm = region_mask({"bbox": [0.5, 0.5, 1.0, 1.0], "unit": "normalized"}, 10, 10)
        self.assertEqual(sum(norm), 25)
        self.assertEqual(norm[5 * 10 + 5], 1)
        self.assertEqual(norm[0], 0)
        with self.assertRaises(RegionError):
            region_mask({"bbox": [5, 5, 2, 2]}, 10, 10)
        with self.assertRaises(RegionError):
            region_mask({"bbox": [20, 20, 30, 30]}, 10, 10)

    def test_mask_dilate_and_io(self):
        bits = bytearray(25)
        bits[2 * 5 + 2] = 1
        d1 = dilate_mask(bits, 5, 5, 1)
        self.assertEqual(sum(d1), 9)
        self.assertEqual(d1[1 * 5 + 1], 1)
        self.assertEqual(d1[3 * 5 + 3], 1)
        self.assertEqual(d1[0], 0)
        self.assertEqual(list(dilate_mask(bits, 5, 5, 0)), list(bits))
        corner = bytearray(25)
        corner[0] = 1
        self.assertEqual(sum(dilate_mask(corner, 5, 5, 1)), 4)
        p = self.tmp / "m.png"
        save_mask(p, d1, 5, 5)
        back, w, h = load_mask(p)
        self.assertEqual((w, h), (5, 5))
        self.assertEqual(list(back), list(d1))

    def test_diff_stats_and_verdicts(self):
        base = Image(10, 10, fill=WHITE)
        edited = base.copy()
        edited.set(0, 0, (0, 0, 0, 255))
        mask = bytearray(100)
        for y in range(5):
            for x in range(10):
                mask[y * 10 + x] = 1
        st = diff_images(base, edited, mask)
        self.assertTrue(st["same_dimensions"])
        self.assertEqual(st["changed_pixels"], 1)
        self.assertEqual(st["changed_ratio"], 0.01)
        self.assertEqual(st["max_channel_diff"], 255)
        self.assertEqual(st["mean_abs_diff_all_channels"], 1.9125)
        self.assertEqual(st["mask_pixels"], 50)
        self.assertEqual(st["outside_pixels"], 50)
        self.assertEqual(st["inside_changed_ratio"], 0.02)
        self.assertEqual(st["outside_changed_ratio"], 0.0)
        self.assertEqual(verdicts(st), [])
        for x in (0, 1, 2):
            edited.set(x, 9, (0, 0, 0, 255))
        st2 = diff_images(base, edited, mask)
        self.assertEqual(st2["outside_changed_ratio"], 0.06)
        self.assertEqual(verdicts(st2), ["PROTECTED_VIOLATION"])
        drift = base.copy()
        drift.set(1, 1, (0, 0, 0, 255))
        drift.set(0, 9, (0, 0, 0, 255))
        st3 = diff_images(base, drift, mask)
        self.assertEqual(st3["outside_changed_ratio"], 0.02)
        self.assertEqual(verdicts(st3), ["PROTECTED_DRIFT"])
        same = diff_images(base, base.copy(), mask)
        self.assertTrue(same["identical"])
        self.assertEqual(verdicts(same), ["NO_CHANGE", "EDIT_NO_EFFECT"])
        mask2 = bytearray(mask)
        mask2[0] = 0
        drift_out = base.copy()
        drift_out.set(0, 9, (0, 0, 0, 255))
        st4 = diff_images(base, drift_out, mask2)
        self.assertEqual(st4["inside_changed_ratio"], 0.0)
        self.assertEqual(verdicts(st4), ["EDIT_NO_EFFECT", "PROTECTED_DRIFT"])
        small = Image(5, 5, fill=WHITE)
        stm = diff_images(base, small, mask)
        self.assertFalse(stm["same_dimensions"])
        self.assertEqual(stm["base_size"], [10, 10])
        self.assertEqual(stm["edited_size"], [5, 5])
        self.assertEqual(verdicts(stm), ["DIMENSION_MISMATCH"])

    def test_composite_masking_and_feather(self):
        base = Image(20, 20, fill=WHITE)
        edited = Image(20, 20, fill=(0, 0, 0, 255))
        mask = region_mask({"bbox": [4, 4, 12, 12]}, 20, 20)
        out = composite(base, edited, mask, feather=0)
        self.assertEqual(out.get(0, 0), WHITE)
        self.assertEqual(out.get(4, 4), (0, 0, 0, 255))
        self.assertEqual(out.get(11, 11), (0, 0, 0, 255))
        self.assertEqual(out.get(12, 12), WHITE)
        self.assertEqual(out.get(3, 5), WHITE)
        st = diff_images(base, out, mask)
        self.assertEqual(st["outside_changed_ratio"], 0.0)
        self.assertEqual(st["inside_changed_ratio"], 1.0)
        self.assertEqual(verdicts(st), [])
        soft = composite(base, edited, mask, feather=1)
        self.assertEqual(soft.get(0, 0), WHITE)
        self.assertEqual(soft.get(8, 8), (0, 0, 0, 255))
        edge = soft.get(3, 5)
        self.assertTrue(0 < edge[0] < 255)
        self.assertEqual(edge[3], 255)
        st2 = diff_images(base, soft, mask)
        self.assertGreater(st2["outside_changed_ratio"], 0.0)
        grown = composite(base, edited, dilate_mask(mask, 20, 20, 2), feather=0)
        self.assertEqual(grown.get(2, 2), (0, 0, 0, 255))
        self.assertEqual(grown.get(1, 1), WHITE)
        with self.assertRaises(PNGError):
            composite(base, Image(10, 10, fill=WHITE), mask)
        with self.assertRaises(PNGError):
            composite(base, edited, mask[:-1])


class VerifyDemoCliTest(TmpCase):
    def test_finalize_without_audit_and_missing_contract(self):
        d = self.work()
        orig = Image(16, 16, fill=(250, 250, 250, 255))
        write_png(d / "original.png", orig, with_alpha=False)
        final = orig.copy()
        for y in range(4, 12):
            for x in range(4, 12):
                final.set(x, y, (10, 120, 60, 255))
        write_png(d / "final_r1.png", final, with_alpha=False)
        case = {"case_id": "T-CONTRACT", "original_image": "original.png", "rounds": [
            {"round_id": "r1", "base_version": "原图", "target": {"name": "方块", "bbox": [4, 4, 12, 12]},
             "change": "将方块改为深绿色", "output_file": "final_r1.png"}],
            "output_contract": {"required_fields": ["case_id", "status", "my_custom_xyz"]}}
        plan = gv_case.build_plan(case, None, [d])
        result = gv_verify.finalize_outputs(case, plan, d, audit=None)
        self.assertEqual(result["status"], "ok")
        self.assertIn("metrics", result)
        self.assertIsNone(result["metrics"])
        self.assertIsNone(result["my_custom_xyz"])
        self.assertEqual(result["missing_contract_fields"], ["my_custom_xyz"])
        self.assertEqual(result["changelog"], "changelog.md")
        self.assertEqual(result["comparison"], "compare.png")
        self.assertTrue((d / "changelog.md").is_file())
        self.assertEqual(read_png(d / "compare.png").width, 16 * 2 + 8)
        self.assertIn("未记录 audit", (d / "changelog.md").read_text(encoding="utf8"))
        ver = gv_verify.verify_result(case, result, d, plan=plan)
        names = [c["check"] for c in ver["failed"]]
        self.assertEqual(names, ["contract_field:my_custom_xyz"])
        self.assertFalse(ver["ok"])
        saved = json.loads((d / "result.json").read_text(encoding="utf8"))
        self.assertEqual(saved["missing_contract_fields"], ["my_custom_xyz"])

    def test_audit_verdicts_drive_partial_status(self):
        d = self.work()
        orig = Image(12, 12, fill=WHITE)
        write_png(d / "original.png", orig, with_alpha=False)
        final = orig.copy()
        for y in range(2, 6):
            for x in range(2, 6):
                final.set(x, y, (30, 90, 180, 255))
        for (x, y) in ((10, 10), (10, 11), (11, 10)):
            final.set(x, y, (0, 0, 0, 255))
        write_png(d / "final_r1.png", final, with_alpha=False)
        case = {"case_id": "T-AUDIT", "original_image": "original.png", "rounds": [
            {"round_id": "r1", "base_version": "原图", "target": {"name": "方块", "bbox": [2, 2, 6, 6]},
             "change": "将方块改为蓝色", "output_file": "final_r1.png"}],
            "output_contract": {"required_fields": ["case_id", "status", "rounds", "metrics"]}}
        plan = gv_case.build_plan(case, None, [d])
        bits = region_mask({"bbox": [2, 2, 6, 6]}, 12, 12)
        st = diff_images(orig, final, bits)
        self.assertEqual(st["inside_changed_ratio"], 1.0)
        self.assertEqual(st["outside_changed_ratio"], round(3.0 / 128.0, 6))
        audit = {"rounds": {"r1": {"final_stats": st}}, "summary": {"audit_rounds": 1}}
        result = gv_verify.finalize_outputs(case, plan, d, audit=audit)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["metrics"], {"audit_rounds": 1})
        self.assertEqual(result["rounds"][0]["status"], "done")
        self.assertIn(("r1", "PROTECTED_DRIFT"), [(u["round_id"], u["code"]) for u in result["uncertainties"]])
        self.assertIn("PROTECTED_DRIFT", (d / "changelog.md").read_text(encoding="utf8"))
        ver = gv_verify.verify_result(case, result, d, plan=plan)
        self.assertTrue(ver["ok"])

    def test_plan_missing_file_warnings(self):
        d = self.work()
        write_png(d / "original.png", Image(8, 8, fill=WHITE), with_alpha=False)
        case = {"case_id": "T-MISS", "rounds": [
            {"round_id": "r1", "base_version": "原图", "target": {"name": "A", "bbox": [1, 1, 5, 5]},
             "change": "改色", "output_file": "final_r1.png"},
            {"round_id": "r2", "base_version": "上一版", "target": {"name": "B", "bbox": [2, 2, 6, 6]},
             "change": "改色", "output_file": "final_r2.png"},
        ]}
        plan = gv_case.build_plan(case, None, [d])
        r1, r2 = plan["rounds"]
        self.assertEqual(plan["status"], "ok")
        self.assertEqual(r1["base_file_status"], "found")
        self.assertEqual(r1["base_sha256"], sha256_file(d / "original.png"))
        self.assertEqual((r2["base_file"], r2["base_file_status"]), ("final_r1.png", "expected_from_prior_round"))
        self.assertIn("BASE_EXPECTED_FROM_PRIOR_ROUND", r2["issues"])
        self.assertIsNone(r2["base_sha256"])
        plan_none = gv_case.build_plan(case, None, [])
        r1n = plan_none["rounds"][0]
        self.assertEqual(r1n["base_file_status"], "not_found")
        self.assertIn("BASE_FILE_NOT_FOUND", r1n["issues"])
        self.assertIn(("r1", "BASE_FILE_NOT_FOUND"), [(w["round_id"], w["code"]) for w in plan_none["warnings"]])

    def test_demo_run_deterministic_and_verified(self):
        a = self.tmp / "run1" / "work"
        b = self.tmp / "run2" / "work"
        ra = gv_demo.run_demo(a)
        rb = gv_demo.run_demo(b)
        self.assertTrue(ra["verify"]["ok"])
        self.assertEqual(ra["verify"]["passed"], ra["verify"]["total"])
        self.assertTrue(rb["verify"]["ok"])
        self.assertEqual(ra["status"], "ok")
        self.assertEqual(ra["plan_status"], "ok")
        fa = {p.name: sha256_file(p) for p in sorted(a.iterdir()) if p.is_file()}
        fb = {p.name: sha256_file(p) for p in sorted(b.iterdir()) if p.is_file()}
        self.assertEqual(len(fa), 18)
        self.assertEqual(fa, fb)
        for r in ra["rounds"]:
            self.assertEqual(r["outside_changed_ratio"], 0.0)
            self.assertGreater(r["inside_changed_ratio"], 0.0)
            self.assertEqual(r["verdicts"], [])
            self.assertEqual(r["naive_outside_changed_ratio"], 1.0)
            self.assertEqual(r["naive_verdicts"], ["PROTECTED_VIOLATION"])
            self.assertTrue(r["inherited_check"]["ok"])
            self.assertEqual(r["result_status"], "done")
            self.assertEqual(r["base_file_status"], "found")
        wb = ra["wrong_base"]
        self.assertFalse(wb["inherited_ok"])
        self.assertGreater(wb["inherited_changed_ratio"], 0.5)
        self.assertGreater(wb["vs_correct_base_outside_changed_ratio"], 0.05)
        self.assertEqual(wb["verdicts"], ["PROTECTED_VIOLATION"])
        self.assertEqual(ra["audit_summary"]["naive_violations"], 3)
        self.assertEqual(ra["audit_summary"]["inherited_violations_ours"], 0)
        self.assertEqual(ra["audit_summary"]["ours_outside_changed_ratio_max"], 0.0)

    def test_demo_result_contract_and_artifacts(self):
        out = self.tmp / "demo"
        gv_demo.run_demo(out)
        res = json.loads((out / "result.json").read_text(encoding="utf8"))
        self.assertEqual(res["case_id"], "SYNTH-GV-DEMO-001")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["missing_contract_fields"], [])
        for f in ("case_id", "status", "rounds", "changelog", "comparison", "metrics"):
            self.assertIn(f, res)
        self.assertEqual(res["changelog"], "changelog.md")
        self.assertEqual(res["comparison"], "compare.png")
        self.assertEqual(res["metrics"]["rounds_clean"], 3)
        self.assertEqual(res["metrics"]["wrong_base_verdicts"], ["PROTECTED_VIOLATION"])
        self.assertEqual([r["round_id"] for r in res["rounds"]], ["r1", "r2", "r3"])
        self.assertEqual([r["produced_version"] for r in res["rounds"]], ["v1", "v2", "v3"])
        self.assertEqual([r["inherited_rounds"] for r in res["rounds"]], [[], ["r1"], ["r1", "r2"]])
        self.assertEqual([v["parent_version"] for v in res["versions"]], ["original", "v1", "v2"])
        arts = {a["file"]: a for a in res["artifacts"]}
        self.assertEqual(arts["final_r2.png"]["sha256"], res["rounds"][1]["final_sha256"])
        self.assertEqual(arts["final_r2.png"]["sha256"], sha256_file(out / "final_r2.png"))
        self.assertIn("wrong_final_r2.png", arts)
        self.assertNotIn("result.json", arts)
        on_disk = sorted(p.name for p in out.iterdir() if p.is_file())
        self.assertEqual(sorted(list(arts) + ["result.json"]), on_disk)
        sheet = read_png(out / "compare.png")
        self.assertEqual((sheet.width, sheet.height), (240 * 2 + 8, 160 * 3 + 8 * 2))
        log = (out / "changelog.md").read_text(encoding="utf8")
        self.assertIn("| r1 | original | 对象A（红色圆点） |", log)
        self.assertIn("| r3 | v2 | 比例尺色条 |", log)
        self.assertIn("0.000%", log)
        self.assertIn("PROTECTED_VIOLATION", log)
        self.assertIn("朴素整图重生成对照", log)
        self.assertIn("wrong_final_r2.png", json.dumps(res, ensure_ascii=False))

    def test_verify_detects_tampering(self):
        case = gv_demo.build_demo_case()
        out = self.tmp / "a"
        gv_demo.run_demo(out)
        plan = gv_case.build_plan(case, None, [out])
        res = json.loads((out / "result.json").read_text(encoding="utf8"))
        img = read_png(out / "final_r2.png")
        img.set(0, 0, (1, 2, 3, 255))
        write_png(out / "final_r2.png", img, with_alpha=False)
        ver = gv_verify.verify_result(case, res, out, plan=plan)
        failed = [c["check"] for c in ver["failed"]]
        self.assertFalse(ver["ok"])
        self.assertIn("round_r2_final_sha256", failed)
        self.assertIn("artifact_sha256:final_r2.png", failed)
        (out / "changelog.md").unlink()
        ver = gv_verify.verify_result(case, res, out, plan=plan)
        failed = [c["check"] for c in ver["failed"]]
        self.assertIn("changelog_exists", failed)
        self.assertIn("artifact_exists:changelog.md", failed)
        bad = json.loads(json.dumps(res))
        bad["case_id"] = "OTHER-CASE"
        bad["rounds"] = bad["rounds"][:2]
        ver = gv_verify.verify_result(case, bad, out, plan=plan)
        failed = [c["check"] for c in ver["failed"]]
        self.assertIn("case_id_matches", failed)
        self.assertIn("round_count", failed)
        self.assertIn("round_order", failed)
        bad2 = json.loads(json.dumps(res))
        bad2["rounds"][0]["status"] = "weird"
        bad2["rounds"][0]["final_image"] = None
        ver = gv_verify.verify_result(case, bad2, out, plan=plan)
        failed = [c["check"] for c in ver["failed"]]
        self.assertIn("round_r1_status_valid", failed)

    def test_cli_end_to_end_and_exit_codes(self):
        demo_dir = self.tmp / "demo"
        rc, out, err = run_cli("demo", demo_dir)
        self.assertEqual(rc, 0, err)
        report = json.loads(out)
        self.assertTrue(report["verify"]["ok"])
        self.assertEqual(report["status"], "ok")
        self.assertTrue((demo_dir / "result.json").is_file())
        rc, out, _ = run_cli("inspect", ASSETS / "demo_case.json")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["round_ids"], ["r1", "r2", "r3"])
        plan_file = self.tmp / "plan.json"
        rc, out, _ = run_cli("plan", ASSETS / "demo_case.json", "--search-dir", demo_dir, "--out", plan_file)
        self.assertEqual(rc, 0)
        self.assertTrue(plan_file.is_file())
        self.assertEqual(json.loads(out)["status"], "ok")
        mask_path = self.tmp / "m_r1.png"
        rc, out, _ = run_cli("mask", ASSETS / "demo_case.json", "--round", "r1", "--base", demo_dir / "original.png", "--dilate", 2, "--out", mask_path)
        self.assertEqual(rc, 0)
        info = json.loads(out)
        self.assertGreater(info["mask_pixels"], 3136)
        bits, w, h = load_mask(mask_path)
        self.assertEqual((w, h), (240, 160))
        rc, out, _ = run_cli("prompt", ASSETS / "demo_case.json", "--round", "r1", "--search-dir", demo_dir, "--out", self.tmp / "p1.md")
        self.assertEqual(rc, 0)
        self.assertIn("## 1. 底图版本", (self.tmp / "p1.md").read_text(encoding="utf8"))
        rc, out, _ = run_cli("diff", "--base", demo_dir / "final_r1.png", "--edit", demo_dir / "raw_r2.png", "--mask", demo_dir / "mask_r2.png")
        self.assertEqual(rc, 0)
        d = json.loads(out)
        self.assertEqual(d["verdicts"], ["PROTECTED_VIOLATION"])
        self.assertEqual(d["stats"]["outside_changed_ratio"], 1.0)
        rc, out, _ = run_cli("diff", "--base", demo_dir / "final_r1.png", "--edit", demo_dir / "raw_r2.png", "--mask", demo_dir / "mask_r2.png", "--strict")
        self.assertEqual(rc, 1)
        comp = self.tmp / "comp_r2.png"
        rc, out, _ = run_cli("composite", "--base", demo_dir / "final_r1.png", "--edited", demo_dir / "raw_r2.png", "--mask", demo_dir / "mask_r2.png", "--out", comp)
        self.assertEqual(rc, 0)
        self.assertEqual(sha256_file(comp), sha256_file(demo_dir / "final_r2.png"))
        rc, out, _ = run_cli("finalize", ASSETS / "demo_case.json", "--outdir", demo_dir, "--audit", demo_dir / "audit.json")
        self.assertEqual(rc, 0)
        brief = json.loads(out)
        self.assertEqual(brief["status"], "ok")
        self.assertEqual([r["status"] for r in brief["rounds"]], ["done", "done", "done"])
        rc, out, _ = run_cli("verify", ASSETS / "demo_case.json", "--outdir", demo_dir)
        self.assertEqual(rc, 0)
        v = json.loads(out)
        self.assertTrue(v["ok"])
        self.assertEqual(v["passed"], v["total"])
        rc, out, _ = run_cli("plan", ASSETS / "branch_case.json")
        self.assertEqual(rc, 0)
        bp = json.loads(out)
        self.assertEqual(bp["status"], "partial")
        self.assertEqual([r["status"] for r in bp["rounds"]], ["ok", "ok", "needs_confirmation", "ok_branch"])
        blocked = self.tmp / "blocked.json"
        blocked.write_text(json.dumps({"case_id": "T-BLOCK", "rounds": [
            {"round_id": "r1", "base_version": "v1", "change": "c", "target": "t"}]}), encoding="utf8")
        rc, out, _ = run_cli("plan", blocked)
        self.assertEqual(rc, 3)
        self.assertEqual(json.loads(out)["status"], "blocked")
        rc, out, _ = run_cli("diff", "--base", self.tmp / "missing.png", "--edit", demo_dir / "final_r1.png")
        self.assertEqual(rc, 1)
        self.assertIn("error", json.loads(out))


class CasePlanTest(TmpCase):
    def test_inspect_demo_asset(self):
        path = str(ASSETS / "demo_case.json")
        case = gv_case.load_case(path)
        info = gv_case.inspect_case(case, case_path=path)
        self.assertEqual(info["case_id"], "SYNTH-GV-DEMO-001")
        self.assertEqual(info["round_container_key"], "rounds")
        self.assertEqual(info["round_ids"], ["r1", "r2", "r3"])
        self.assertEqual(info["base_refs"], ["原图", "上一版", "v2"])
        self.assertEqual(info["produced_versions"], ["v1", "v2", "v3"])
        self.assertTrue(info["contract_present"])
        self.assertEqual(info["warnings"], [])

    def test_ref_alias_resolution(self):
        case = {"case_id": "T-ALIAS", "rounds": [
            {"round_id": "r1", "base_version": "原图", "change": "改A", "target": "A"},
            {"round_id": "r2", "base_version": "上一版", "change": "改B", "target": "B"},
            {"round_id": "r3", "base_version": "v2", "change": "改C", "target": "C"},
            {"round_id": "r4", "base_version": "第2版", "change": "改D", "target": "D", "note": "分支"},
        ]}
        plan = gv_case.build_plan(case, None, [])
        by = {r["round_id"]: r for r in plan["rounds"]}
        self.assertEqual((by["r1"]["base_version"], by["r1"]["base_ref_how"]), ("original", "alias"))
        self.assertEqual((by["r2"]["base_version"], by["r2"]["base_ref_how"]), ("v1", "previous-word"))
        self.assertEqual(by["r2"]["inherited_rounds"], ["r1"])
        self.assertEqual((by["r3"]["base_version"], by["r3"]["base_ref_how"]), ("v2", "alias"))
        self.assertEqual(by["r3"]["inherited_rounds"], ["r1", "r2"])
        self.assertEqual((by["r4"]["base_version"], by["r4"]["base_ref_how"]), ("v2", "numeric"))
        self.assertEqual(by["r4"]["inherited_rounds"], ["r1", "r2"])
        self.assertEqual(by["r4"]["status"], "ok_branch")
        self.assertTrue(by["r4"]["is_branch"])
        case2 = {"case_id": "T-ALIAS2", "rounds": [
            {"round_id": "a1", "base_version": "v0", "change": "改", "target": "t"},
            {"round_id": "a2", "base_version": "1", "change": "改", "target": "t", "output_version": "fig2"},
            {"round_id": "a3", "base_version": "fig2.png", "change": "改", "target": "t"},
        ]}
        plan2 = gv_case.build_plan(case2, None, [])
        by2 = {r["round_id"]: r for r in plan2["rounds"]}
        self.assertEqual((by2["a1"]["base_version"], by2["a1"]["base_ref_how"]), ("original", "root-word"))
        self.assertEqual((by2["a2"]["base_version"], by2["a2"]["base_ref_how"]), ("v1", "numeric"))
        self.assertEqual(by2["a2"]["inherited_rounds"], ["a1"])
        self.assertEqual((by2["a3"]["base_version"], by2["a3"]["base_ref_how"]), ("fig2", "file-stem"))
        self.assertEqual(by2["a3"]["inherited_rounds"], ["a1", "a2"])

    def test_plan_chain_and_sha_with_demo_outputs(self):
        out = self.tmp / "demo"
        report = gv_demo.run_demo(out)
        case = gv_demo.build_demo_case()
        plan = gv_case.build_plan(case, None, [out])
        self.assertEqual(plan["status"], "ok")
        rounds = plan["rounds"]
        self.assertEqual([r["base_version"] for r in rounds], ["original", "v1", "v2"])
        self.assertEqual([r["base_file"] for r in rounds], ["original.png", "final_r1.png", "final_r2.png"])
        self.assertEqual([r["base_file_status"] for r in rounds], ["found", "found", "found"])
        self.assertEqual([r["inherited_rounds"] for r in rounds], [[], ["r1"], ["r1", "r2"]])
        fm = {r["round_id"]: r for r in report["rounds"]}
        self.assertEqual(rounds[0]["base_sha256"], report["original_sha256"])
        self.assertEqual(rounds[1]["base_sha256"], fm["r1"]["final_sha256"])
        self.assertEqual(rounds[2]["base_sha256"], fm["r2"]["final_sha256"])
        asset_case = gv_case.load_case(str(ASSETS / "demo_case.json"))
        plan2 = gv_case.build_plan(asset_case, None, [out])
        self.assertEqual(plan2["status"], "ok")
        key = [(r["base_version"], r["base_file"], r["inherited_rounds"]) for r in plan2["rounds"]]
        self.assertEqual(key, [(r["base_version"], r["base_file"], r["inherited_rounds"]) for r in rounds])

    def test_plan_branch_asset(self):
        case = gv_case.load_case(str(ASSETS / "branch_case.json"))
        plan = gv_case.build_plan(case, None, [])
        self.assertEqual(plan["status"], "partial")
        self.assertEqual(plan["blockers"], [])
        by = {r["round_id"]: r for r in plan["rounds"]}
        self.assertEqual(by["r1"]["base_version"], "original")
        self.assertEqual(by["r2"]["inherited_rounds"], ["r1"])
        r3 = by["r3"]
        self.assertEqual(r3["status"], "needs_confirmation")
        self.assertEqual(r3["inherited_rounds"], ["r1"])
        self.assertEqual(r3["inherited_missing_confirmed"], ["r2"])
        self.assertIn("DROPPED_CONFIRMED_EDITS", r3["issues"])
        self.assertTrue(r3["is_branch"])
        r4 = by["r4"]
        self.assertEqual(r4["status"], "ok_branch")
        self.assertEqual(r4["inherited_rounds"], ["r1"])
        self.assertEqual(r4["inherited_missing_confirmed"], ["r2", "r3"])
        self.assertIn("INTENTIONAL_BRANCH", r4["issues"])
        self.assertEqual([(u["round_id"], u["code"]) for u in plan["uncertainties"]],
                         [("r3", "DROPPED_CONFIRMED_EDITS")])
        self.assertIn(("r4", "INTENTIONAL_BRANCH"), [(w["round_id"], w["code"]) for w in plan["warnings"]])

    def test_plan_blocked_errors(self):
        def plan_of(rounds):
            return gv_case.build_plan({"case_id": "T-ERR", "rounds": rounds}, None, [])

        p = plan_of([{"round_id": "r1", "base_version": "v1", "change": "c", "target": "t"}])
        self.assertEqual(p["status"], "blocked")
        self.assertEqual(p["rounds"][0]["base_error"], "SELF_BASE_REF")
        p = plan_of([
            {"round_id": "r1", "base_version": "v2", "change": "c", "target": "t"},
            {"round_id": "r2", "base_version": "v1", "change": "c", "target": "t"},
        ])
        self.assertEqual(p["status"], "blocked")
        self.assertEqual(p["rounds"][0]["base_error"], "FORWARD_BASE_REF")
        self.assertEqual(p["rounds"][1]["base_error"], "CYCLE")
        p = plan_of([{"round_id": "r1", "base_version": "v9", "change": "c", "target": "t"}])
        self.assertEqual(p["rounds"][0]["status"], "blocked")
        self.assertEqual(p["rounds"][0]["base_error"], "UNRESOLVED_BASE_REF")
        self.assertEqual(p["rounds"][0]["suggested_base"], "原图")
        p = plan_of([{"round_id": "r1", "change": "c", "target": "t"}])
        self.assertEqual(p["rounds"][0]["base_error"], "MISSING_BASE_REF")
        p = plan_of([{"round_id": "r1", "base_version": "上一版", "change": "c", "target": "t"}])
        self.assertEqual(p["rounds"][0]["base_error"], "PREVIOUS_WITHOUT_PRIOR")
        p = plan_of([
            {"round_id": "r1", "base_version": "原图", "change": "c", "target": "t", "output_version": "v1"},
            {"round_id": "r2", "base_version": "原图", "change": "c", "target": "t", "output_version": "v1"},
            {"round_id": "r3", "base_version": "v1", "change": "c", "target": "t"},
        ])
        self.assertEqual(p["status"], "blocked")
        self.assertEqual(p["rounds"][2]["base_error"], "AMBIGUOUS_BASE_REF")

    def test_stale_base_and_file_mismatch(self):
        d = self.work()
        write_png(d / "original.png", Image(8, 8, fill=(255, 255, 255, 255)), with_alpha=False)
        write_png(d / "final_r1.png", Image(8, 8, fill=(200, 200, 200, 255)), with_alpha=False)
        write_png(d / "final_r2.png", Image(8, 8, fill=(100, 100, 100, 255)), with_alpha=False)
        write_png(d / "other.png", Image(8, 8, fill=(50, 50, 50, 255)), with_alpha=False)
        case = {"case_id": "T-STALE", "original_image": "original.png", "rounds": [
            {"round_id": "r1", "base_version": "原图", "target": {"name": "A", "bbox": [1, 1, 5, 5]},
             "change": "改色", "output_file": "final_r1.png"},
            {"round_id": "r2", "base_version": "上一版", "base_image": "final_r2.png",
             "target": {"name": "B", "bbox": [2, 2, 6, 6]}, "change": "改色", "output_file": "final_r2.png"},
        ]}
        plan = gv_case.build_plan(case, None, [d])
        r2 = plan["rounds"][1]
        self.assertEqual(r2["status"], "needs_confirmation")
        self.assertIn("STALE_BASE_CONTENT", r2["issues"])
        stale = [w for w in plan["warnings"] if w["code"] == "STALE_BASE_CONTENT"]
        self.assertEqual(len(stale), 1)
        self.assertEqual((stale[0]["round_id"], stale[0]["matches_node"]), ("r2", "round:r2"))
        self.assertEqual(plan["status"], "partial")
        case2 = {"case_id": "T-MISMATCH", "original_image": "original.png", "rounds": [
            {"round_id": "r1", "base_version": "原图", "target": {"name": "A", "bbox": [1, 1, 5, 5]},
             "change": "改色", "output_file": "final_r1.png"},
            {"round_id": "r2", "base_version": "上一版", "base_image": "other.png",
             "target": {"name": "B", "bbox": [2, 2, 6, 6]}, "change": "改色", "output_file": "final_r2.png"},
        ]}
        plan2 = gv_case.build_plan(case2, None, [d])
        r2b = plan2["rounds"][1]
        self.assertEqual(r2b["base_file"], "other.png")
        self.assertEqual(r2b["status"], "ok")
        self.assertEqual(r2b["base_sha256"], sha256_file(d / "other.png"))
        mm = [w for w in plan2["warnings"] if w["code"] == "BASE_FILE_MISMATCH"]
        self.assertEqual(len(mm), 1)
        self.assertEqual((mm[0]["round_id"], mm[0]["canonical_file"], mm[0]["chosen_file"]),
                         ("r2", "final_r1.png", "other.png"))

    def test_prompt_pack_sections(self):
        out = self.tmp / "demo"
        gv_demo.run_demo(out)
        case = gv_demo.build_demo_case()
        plan = gv_case.build_plan(case, None, [out])
        text = gv_case.build_prompt(case, plan, "r2", workdir="/app/work", skill_root="/skills/weekly-skill")
        r1_sha = sha256_file(out / "final_r1.png")
        needles = (
            "# 局部修改提示词包 · r2 · case SYNTH-GV-DEMO-001",
            "## 1. 底图版本（唯一来源）",
            "声明底图引用: `上一版`（解析方式: previous-word）",
            "底图版本: `v1`",
            "底图文件: `final_r1.png`（状态: found）",
            "底图 SHA-256: `%s`" % r1_sha,
            "产出文件预期: `final_r2.png`",
            "## 2. 继承的已确认修改（必须保留）",
            "`r1`（版本 `v1`）: 修改 对象A（红色圆点）",
            "## 3. 目标对象与修改要求",
            "bbox [138, 58, 204, 120]（像素）",
            "## 4. 保护范围（不得改动）",
            "## 5. 模型提示词（整段交给生图工具）",
            "必须原样保留的此前修改",
            "## 6. 推荐调用参数",
            "mask_r2.png",
            "## 7. 后处理与验收",
            'gv.py" diff --base final_r1.png',
            "composite --base final_r1.png",
        )
        for needle in needles:
            self.assertIn(needle, text)
        self.assertIn("对象B（蓝色矩形）", text)
        with self.assertRaises(gv_case.CaseError):
            gv_case.build_prompt(case, plan, "r99")

    def test_contract_fields_shapes(self):
        cf = gv_verify.contract_fields
        self.assertEqual(cf(["a", "b", "a", "description"]), ["a", "b"])
        self.assertEqual(cf({"required_fields": ["x", "y"]}), ["x", "y"])
        self.assertEqual(cf({"fields": {"x": {"type": "string"}, "y": "desc"}}), ["x", "y"])
        self.assertEqual(cf({"type": "object", "required": ["p"], "properties": {"p": {}, "q": {}}}), ["p", "q"])
        self.assertEqual(cf({"zeta": {"type": "string"}, "description": "skip", "alpha": "text"}), ["zeta", "alpha"])
        self.assertEqual(cf(None), [])
        ctx = {"changelog": "changelog.md", "final_images": ["final_r1.png"], "case_id": "X"}
        self.assertEqual(gv_verify.resolve_field("change_log", ctx), ("changelog", "changelog.md"))
        self.assertEqual(gv_verify.resolve_field("final_image", ctx), ("final_images", ["final_r1.png"]))
        self.assertEqual(gv_verify.resolve_field("Case-ID", ctx), ("case_id", "X"))
        self.assertEqual(gv_verify.resolve_field("no_such_field", ctx), (None, None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
