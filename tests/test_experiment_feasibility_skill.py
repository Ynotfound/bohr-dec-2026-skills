"""Tests for the experiment-feasibility skill. Standard library only."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1] / "skills" / "experiment-feasibility"
SCRIPTS = ROOT / "scripts"
ASSETS = ROOT / "assets"
sys.path.insert(0, str(SCRIPTS))
import feas_parse as fp  # noqa: E402
import feas_checks as fc  # noqa: E402

TRUTH = json.loads((ASSETS / "demo_truth.json").read_text(encoding="utf-8"))


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "review.py")] + list(args),
        capture_output=True, text=True, encoding="utf-8", timeout=120)


def load_demo():
    case, err = fp.load_case(str(ASSETS / "demo_case.json"))
    if err:
        raise AssertionError(err)
    return case


def by_id(result):
    return {r["plan_id"]: r for r in result["plan_reviews"]}


def keys_of(review):
    return {f["key"] for f in review["findings"]}


def minimal_case():
    return {
        "case_id": "t-partial",
        "sources": [{"id": "S1", "title": "虚构来源", "locator": "synthetic:t/S1", "quote": "虚构说明"}],
        "resource_contract": {
            "currency": "USD", "budget_cap": 1000, "time_cap_hours": 10, "deadline_days": 10,
            "min_samples": 1, "sample_availability": 10, "order_day": 0, "hours_per_day": 8,
            "resources": [
                {"id": "eq-x", "name": "仪器 X", "kind": "equipment", "price": 10, "price_unit": "per_hour", "status": "available"},
                {"id": "mat-a", "name": "试剂 A", "kind": "material", "price": 1, "status": "available"},
                {"id": "mat-b", "name": "标准物质 B", "kind": "material", "price": 2, "stock": 5, "status": "available", "control_role": "positive"},
            ],
        },
        "parameter_domains": {},
        "approvals": [],
        "candidate_plans": [{
            "plan_id": "p1", "version": 1, "title": "缺信息方案",
            "hypothesis": ["处理组地上部镉含量显著高于对照组。"],
            "variables": [
                {"name": "剂量", "role": "independent", "unit": "uM", "method": "按设定加入", "range": "0-10 uM"},
                {"name": "镉含量", "role": "dependent", "unit": "mg/kg", "method": "ICP-MS 测定", "range": "0-100 mg/kg"},
                {"name": "光照", "role": "confounder", "unit": "h/day", "method": "统一记录", "range": "12 h/day"},
            ],
            "controls": [
                {"name": "空白对照", "type": "negative", "purpose": "排除本底", "material": "mat-a"},
                {"name": "阳性对照", "type": "positive", "purpose": "验证回收率", "material": "mat-b"},
            ],
            "equipment": [{"id": "eq-x", "name": "仪器 X"}],
            "materials": [{"resource_id": "mat-a", "qty_per_sample": 1}, {"resource_id": "mat-b", "fixed_qty": 1}],
            "steps": [{"id": "S1", "name": "测定", "duration_min": 60, "per_sample_min": 1, "equipment": ["eq-x"]}],
            "parameters": [{"name": "dose", "value": 1, "unit": "uM", "basis": "S1"}],
            "risks": [
                {"mode": "样品污染导致空白超标", "criterion": "空白信号超阈值", "action": "重新消解", "stop_loss": "连续两次超标则停机"},
                {"mode": "种子发芽率不足导致样本损失", "criterion": "发芽率低于 80%", "action": "补种", "stop_loss": "补种两次仍不足则终止"},
                {"mode": "设备故障导致延期", "criterion": "自检失败", "action": "改用备用设备", "stop_loss": "超期 3 天终止"},
            ],
            "sample_size": 2,
        }],
    }


class TestSkillPackage(unittest.TestCase):
    def test_frontmatter_and_files(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\n"))
        head = skill.split("---", 2)[1]
        self.assertIn("name: experiment-feasibility", head)
        self.assertIn("description:", head)
        self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in head))
        for rel in ("references/schema.md", "references/rules.md", "scripts/feas_parse.py",
                    "scripts/feas_checks.py", "scripts/review.py", "assets/demo_case.json",
                    "assets/demo_truth.json", "assets/case_template.json", "assets/example_output.json",
                    "GITHUB_URL.txt", "LICENSE.txt", "agents/openai.yaml"):
            self.assertTrue((ROOT / rel).is_file(), rel)
        lines = (ROOT / "GITHUB_URL.txt").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(lines, ["https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/experiment-feasibility", "SKILL.md"])
        lic = (ROOT / "LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 Ynotfound", lic)
        yml = (ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn("display_name:", yml)
        self.assertIn("review.py", yml)

    def test_demo_assets_marked_fictional(self):
        case_raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        self.assertIn("虚构", case_raw["scenario_note"])
        self.assertIn("不代表官方评分", case_raw["scenario_note"])
        self.assertTrue(TRUTH["fictional"])
        self.assertIn("虚构", TRUTH["note"])
        self.assertIn("不代表官方评分", TRUTH["note"])
        self.assertEqual(len(case_raw["candidate_plans"]), 3)
        self.assertEqual(len(case_raw["output_contract"]), 11)
        self.assertEqual(TRUTH["expected_selected"], "v2-conditional")
        self.assertEqual(TRUTH["required_findings"]["v2-conditional"], ["A0", "K3:R2", "P5"])
        self.assertEqual(sum(len(v) for v in TRUTH["required_findings"].values()), 30)

    def test_template_and_example_assets_marked(self):
        raw = json.loads((ASSETS / "case_template.json").read_text(encoding="utf-8"))
        self.assertIn("输入模板", raw["scenario_note"])
        self.assertIn("不代表官方评分", raw["scenario_note"])
        case, err = fp.load_case(str(ASSETS / "case_template.json"))
        self.assertIsNone(err)
        self.assertEqual(case["warnings"], [])
        r = fc.review_case(case)
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["selected_version"], "v2-validated")
        self.assertEqual(r["overall_verdict"], "conditionally_feasible")
        self.assertEqual({x["plan_id"]: x["verdict"] for x in r["plan_reviews"]},
                         {"v1-range": "infeasible", "v2-validated": "conditionally_feasible"})
        self.assertEqual(fc.verify_result(r, case), [])
        ex = json.loads((ASSETS / "example_output.json").read_text(encoding="utf-8"))
        self.assertTrue(ex["example_only"])
        self.assertIn("示例输出", ex["example_note"])
        self.assertIn("不代表官方评分", ex["example_note"])
        for key in ("case_id", "status", "overall_verdict", "selected_version", "plan_reviews",
                    "version_comparison", "output_contract_fields_present", "limitations"):
            self.assertIn(key, ex)
        self.assertEqual(ex["case_id"], "demo-hydroponic-cd-001")
        self.assertEqual(ex["overall_verdict"], "conditionally_feasible")
        self.assertEqual([p["plan_id"] for p in ex["plan_reviews"]],
                         ["v1-paper", "v2-conditional", "v3-newer-cheaper"])
        self.assertTrue(all("verdict" in p and "arithmetic_excerpt" in p for p in ex["plan_reviews"]))

    def test_inspect_cli(self):
        cp = run_cli("inspect", str(ASSETS / "demo_case.json"))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        data = json.loads(cp.stdout)
        case_raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["case_id"], "demo-hydroponic-cd-001")
        self.assertEqual(data["counts"]["plans"], 3)
        self.assertEqual(data["counts"]["resources"], 13)
        self.assertEqual(data["counts"]["sources"], 4)
        self.assertEqual(data["counts"]["parameter_domains"], 6)
        self.assertEqual(data["approvals"][0]["id"], "AP-SAFE")
        self.assertEqual(sorted(data["output_contract_fields"]), sorted(case_raw["output_contract"]))
        self.assertEqual(data["warnings"], [])

    def test_demo_cli_metrics_and_determinism(self):
        with tempfile.TemporaryDirectory() as td:
            out1 = Path(td) / "d1"
            out2 = Path(td) / "d2"
            cp1 = run_cli("demo", str(out1))
            self.assertEqual(cp1.returncode, 0, cp1.stderr)
            cmp_data = json.loads(cp1.stdout)
            eng, nai, delta = cmp_data["engine"], cmp_data["naive"], cmp_data["delta"]
            self.assertTrue(cmp_data["fictional"])
            self.assertIn("不代表官方评分", cmp_data["sample"])
            self.assertEqual((eng["verdict_correct"], eng["verdict_total"]), (3, 3))
            self.assertEqual((eng["required_findings_found"], eng["required_findings_total"]), (30, 30))
            self.assertEqual(eng["recall"], 1.0)
            self.assertEqual(eng["missing"], [])
            self.assertEqual(eng["unexpected"], [])
            self.assertTrue(eng["selected_correct"])
            self.assertEqual(eng["selected_version"], "v2-conditional")
            self.assertEqual(eng["regressions_found"], [{"from": "v2-conditional", "to": "v3-newer-cheaper"}])
            self.assertEqual(eng["regressions_expected"], 1)
            self.assertEqual((nai["verdict_correct"], nai["verdict_total"]), (1, 3))
            self.assertEqual((nai["required_findings_found"], nai["required_findings_total"]), (1, 30))
            self.assertEqual(nai["recall"], 0.0333)
            self.assertEqual(nai["missing_count"], 29)
            self.assertFalse(nai["selected_correct"])
            self.assertEqual(nai["selected_version"], "v3-newer-cheaper")
            self.assertEqual(delta, {"extra_verdicts_correct": 2, "extra_required_findings": 29, "selected_fixed": True})
            for rel in ("result.json", "comparison.json", "comparison.md", "work/review_table.md",
                        "work/version_delta.json", "work/evidence_index.json"):
                self.assertTrue((out1 / rel).is_file(), rel)
            md = (out1 / "comparison.md").read_text(encoding="utf-8")
            self.assertIn("自造样例", md)
            self.assertIn("不代表官方评分", md)
            cp2 = run_cli("demo", str(out2))
            self.assertEqual(cp2.returncode, 0, cp2.stderr)
            for rel in ("result.json", "comparison.json", "comparison.md"):
                self.assertEqual((out1 / rel).read_bytes(), (out2 / rel).read_bytes())
            third = run_cli("demo", str(out1))
            self.assertEqual(third.returncode, 2)


class TestEngine(unittest.TestCase):
    def test_verdicts_status_selection_regressions(self):
        r = fc.review_case(load_demo())
        self.assertEqual(r["status"], "complete")
        b = by_id(r)
        self.assertEqual({k: v["verdict"] for k, v in b.items()},
                         {"v1-paper": "infeasible", "v2-conditional": "conditionally_feasible", "v3-newer-cheaper": "infeasible"})
        self.assertEqual(r["selected_version"], "v2-conditional")
        vc = r["version_comparison"]
        self.assertEqual(vc["order"], ["v1-paper", "v2-conditional", "v3-newer-cheaper"])
        self.assertEqual(vc["latest"], "v3-newer-cheaper")
        self.assertFalse(vc["latest_is_best"])
        self.assertEqual(vc["ranking"], ["v2-conditional", "v3-newer-cheaper", "v1-paper"])
        self.assertEqual(len(vc["regressions"]), 1)
        reg = vc["regressions"][0]
        self.assertEqual((reg["from"], reg["to"]), ("v2-conditional", "v3-newer-cheaper"))
        self.assertTrue(any("阻塞项" in x for x in reg["reasons"]))
        self.assertTrue(any("变差" in x for x in reg["reasons"]))
        pair = vc["pairs"][1]
        self.assertTrue(pair["regression"])
        self.assertIn("T3", pair["introduced"])
        self.assertIn("M7", pair["introduced"])
        self.assertIn("A0", pair["persistent"])
        self.assertIn("P5", pair["resolved"])
        self.assertIn("K3:R2", pair["resolved"])
        self.assertEqual(r["selected_version_detail"]["plan_id"], "v2-conditional")
        self.assertFalse(r["selected_version_detail"]["is_latest"])

    def test_required_findings_match_truth_exactly(self):
        r = fc.review_case(load_demo())
        b = by_id(r)
        total = 0
        for pid, exp in TRUTH["required_findings"].items():
            self.assertEqual(keys_of(b[pid]), set(exp), pid)
            total += len(exp)
        self.assertEqual(total, 30)
        self.assertEqual(len(b["v1-paper"]["findings"]), 22)
        self.assertEqual(len(b["v2-conditional"]["findings"]), 3)
        self.assertEqual(len(b["v3-newer-cheaper"]["findings"]), 5)

    def test_v1_arithmetic_and_blockers(self):
        rev = by_id(fc.review_case(load_demo()))["v1-paper"]
        a = rev["arithmetic"]
        cal = a["calendar"]
        self.assertEqual(a["cost_total_exact"], "4159/5")
        self.assertAlmostEqual(a["cost_total"], 831.8)
        self.assertEqual(a["time_hours_exact"], "1319/50")
        self.assertAlmostEqual(a["time_active_hours"], 26.38)
        self.assertEqual(a["finish_day_exact"], "25")
        self.assertEqual(a["slack_days_exact"], "10")
        self.assertEqual(a["max_n"], 72)
        self.assertEqual(a["binding"], ["sample_availability", "stock:mat_seed"])
        self.assertEqual(a["max_n_limits"]["budget"], 90)
        self.assertEqual(a["max_n_limits"]["time_cap"], 83)
        self.assertEqual(a["max_n_limits"]["equipment:eq_icp"], 81)
        self.assertEqual(cal["scheduled_start_exact"], "7")
        self.assertEqual(cal["procurement_ready_exact"], "2")
        self.assertEqual(cal["approval_ready_exact"], "7")
        self.assertEqual(cal["active_days"], 4)
        self.assertEqual(rev["latest_submit_day"], "10")
        blk = {x["key"] for x in rev["blockers"]}
        self.assertEqual(blk, {"E3", "M3:mat_cd", "M3:mat_seed", "T2", "T4", "T7", "P1:ph", "P1:chamber_temp_c", "P2:chamber_temp_c"})
        eq = a["equipment"]["eq-icp"]
        self.assertEqual(eq["occupancy_hours_exact"], "459/50")
        self.assertEqual(eq["over_hours_exact"], "59/50")

    def test_v2_arithmetic_and_conditions(self):
        rev = by_id(fc.review_case(load_demo()))["v2-conditional"]
        a = rev["arithmetic"]
        cal = a["calendar"]
        self.assertEqual(rev["verdict"], "conditionally_feasible")
        self.assertEqual(rev["blockers"], [])
        self.assertEqual(a["cost_total_exact"], "5889/10")
        self.assertAlmostEqual(a["cost_total"], 588.9)
        self.assertEqual(a["time_hours_exact"], "847/50")
        self.assertEqual(a["finish_day_exact"], "24")
        self.assertEqual(a["slack_days_exact"], "11")
        self.assertEqual(a["max_n"], 72)
        self.assertEqual(a["binding"], ["sample_availability", "stock:mat_seed"])
        self.assertEqual(a["max_n_limits"]["budget"], 80)
        self.assertEqual(cal["scheduled_start_exact"], "7")
        self.assertEqual(cal["active_days"], 3)
        self.assertEqual(rev["latest_submit_day"], "11")
        cond = {x["key"] for x in rev["conditions"]}
        self.assertIn("A0", cond)
        a0 = [f for f in rev["findings"] if f["key"] == "A0"][0]
        self.assertEqual((a0["severity"], a0["decision"]), ("major", "conditional"))
        self.assertIn("最晚提交日=第 11 天", a0["message"])

    def test_v3_arithmetic_blockers_and_regression(self):
        rev = by_id(fc.review_case(load_demo()))["v3-newer-cheaper"]
        a = rev["arithmetic"]
        cal = a["calendar"]
        self.assertEqual(rev["verdict"], "infeasible")
        self.assertEqual(a["cost_total_exact"], "7317/10")
        self.assertEqual(a["time_hours_exact"], "1083/50")
        self.assertEqual(a["finish_day_exact"], "37")
        self.assertEqual(a["slack_days_exact"], "-2")
        self.assertEqual(a["max_n"], 0)
        self.assertEqual(a["binding"], ["stock:mat_cd_generic"])
        self.assertEqual(a["max_n_limits"]["stock:mat_cd_generic"], 0)
        self.assertEqual(cal["scheduled_start_exact"], "20")
        self.assertEqual(cal["procurement_lead_days_exact"], "20")
        self.assertEqual(cal["approval_ready_exact"], "7")
        self.assertEqual(cal["active_days"], 3)
        self.assertEqual(rev["latest_submit_day"], "11")
        self.assertEqual({x["key"] for x in rev["blockers"]}, {"M3:mat_cd_generic", "M7", "T3"})
        self.assertEqual(rev["missing_info"], [])
        fk = {f["key"]: f for f in rev["findings"]}
        self.assertEqual((fk["M7"]["severity"], fk["M7"]["decision"]), ("blocking", "fail"))
        self.assertEqual((fk["T3"]["severity"], fk["T3"]["decision"]), ("blocking", "fail"))
        self.assertEqual((fk["T11"]["severity"], fk["T11"]["decision"]), ("major", "fail"))
        self.assertNotIn("A2", fk)

    def test_output_contract_fields_complete(self):
        case = load_demo()
        r = fc.review_case(case)
        fields = list(case["output_contract"]["fields"])
        self.assertEqual(len(fields), 11)
        self.assertEqual(r["case_id"], "demo-hydroponic-cd-001")
        self.assertEqual(sorted(r["output_contract_fields"]), sorted(fields))
        notes = {n["field"]: n for n in r["contract_mapping_notes"]}
        self.assertEqual(set(notes), set(fields))
        for f in fields:
            self.assertIn(f, r)
            self.assertIsNotNone(r[f], f)
            ref = r["output_contract_fields"][f]
            self.assertIsInstance(ref, str, f)
            self.assertEqual(notes[f]["mapped_to"], ref, f)
            self.assertNotIn("未自动映射", notes[f]["note"])
            self.assertEqual(r[f], r[ref], f)
        self.assertEqual(r["output_contract_fields"]["case_id"], "case_id")
        self.assertEqual(r["output_contract_fields"]["selected_version"], "selected_version")
        self.assertEqual(r["output_contract_fields"]["status"], "status")
        self.assertEqual(r["selected_version"], "v2-conditional")
        self.assertEqual(r["status"], "complete")
        self.assertEqual(fc.verify_result(r, case), [])

    def test_run_and_verify_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "result.json"
            work = Path(td) / "work"
            cp = run_cli("run", str(ASSETS / "demo_case.json"), "--out", str(out), "--work", str(work))
            self.assertEqual(cp.returncode, 0, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["status"], "complete")
            self.assertEqual(data["selected_version"], "v2-conditional")
            self.assertTrue(out.is_file())
            for name in ("review_table.md", "version_delta.json", "evidence_index.json"):
                self.assertTrue((work / name).is_file(), name)
            vp = run_cli("verify", str(out), str(ASSETS / "demo_case.json"))
            self.assertEqual(vp.returncode, 0, vp.stdout + vp.stderr)
            vd = json.loads(vp.stdout)
            self.assertTrue(vd["ok"])
            self.assertEqual(vd["errors"], [])
            before = out.read_bytes()
            run_cli("verify", str(out), str(ASSETS / "demo_case.json"))
            self.assertEqual(out.read_bytes(), before)

    def test_verify_detects_verdict_and_selected_tamper(self):
        case = load_demo()
        base = fc.review_case(case)
        tam = copy.deepcopy(base)
        rev = [r for r in tam["plan_reviews"] if r["plan_id"] == "v2-conditional"][0]
        rev["verdict"] = "feasible"
        self.assertTrue(any("verdict mismatch" in e for e in fc.verify_result(tam, case)))
        tam2 = copy.deepcopy(base)
        tam2["selected_version"] = "v3-newer-cheaper"
        self.assertTrue(any("selected_version mismatch" in e for e in fc.verify_result(tam2, case)))
        tam3 = copy.deepcopy(base)
        tam3["version_comparison"]["regressions"] = []
        self.assertTrue(any("version_comparison.regressions mismatch" in e for e in fc.verify_result(tam3, case)))

    def test_verify_detects_arithmetic_tamper(self):
        case = load_demo()
        base = fc.review_case(case)
        for key, val in (("cost_total_exact", "800"), ("time_hours_exact", "24"),
                         ("finish_day_exact", "35"), ("max_n", 99), ("binding", ["budget"])):
            tam = copy.deepcopy(base)
            rev = [r for r in tam["plan_reviews"] if r["plan_id"] == "v1-paper"][0]
            rev["arithmetic"][key] = val
            errs = fc.verify_result(tam, case)
            self.assertTrue(any("arithmetic.%s mismatch" % key in e for e in errs), (key, errs))

    def test_verify_detects_major_finding_tamper(self):
        case = load_demo()
        base = fc.review_case(case)
        tam = copy.deepcopy(base)
        rev = [r for r in tam["plan_reviews"] if r["plan_id"] == "v2-conditional"][0]
        rev["findings"] = [f for f in rev["findings"] if f["key"] != "A0"]
        errs = fc.verify_result(tam, case)
        self.assertTrue(any("major/blocking findings differ" in e for e in errs))
        self.assertTrue(any("'A0'" in e for e in errs))
        tam2 = copy.deepcopy(base)
        rev2 = [r for r in tam2["plan_reviews"] if r["plan_id"] == "v1-paper"][0]
        f = [x for x in rev2["findings"] if x["key"] == "T4"][0]
        f["severity"] = "major"
        self.assertTrue(any("major/blocking findings differ" in e for e in fc.verify_result(tam2, case)))

    def test_verify_detects_contract_tamper(self):
        case = load_demo()
        base = fc.review_case(case)
        tam = copy.deepcopy(base)
        tam["notes"] = "篡改后的说明"
        self.assertTrue(any("output_contract_fields[notes] differs" in e for e in fc.verify_result(tam, case)))
        tam2 = copy.deepcopy(base)
        del tam2["sources"]
        errs2 = fc.verify_result(tam2, case)
        self.assertTrue(any("output_contract field missing from result: sources" in e for e in errs2))
        tam3 = copy.deepcopy(base)
        tam3["contract_mapping_notes"] = []
        tam3["output_contract_fields"]["notes"] = None
        tam3["notes"] = None
        errs3 = fc.verify_result(tam3, case)
        self.assertTrue(any("unmapped contract field notes lacks mapping note" in e for e in errs3))

    def test_unmapped_contract_field_gets_null_and_note(self):
        case = load_demo()
        case["output_contract"]["fields"] = {"case_id": "案例编号", "custom_mystery_metric": "自定义指标"}
        r = fc.review_case(case)
        self.assertIsNone(r["custom_mystery_metric"])
        self.assertIsNone(r["output_contract_fields"]["custom_mystery_metric"])
        note = [n for n in r["contract_mapping_notes"] if n["field"] == "custom_mystery_metric"][0]
        self.assertIsNone(note["mapped_to"])
        self.assertIn("未自动映射", note["note"])
        self.assertEqual(r["output_contract_fields"]["case_id"], "case_id")
        self.assertEqual(r["case_id"], "demo-hydroponic-cd-001")
        self.assertEqual(fc.verify_result(r, case), [])
        case2 = load_demo()
        case2["output_contract"]["fields"] = {"exec_notes": "执行说明", "notes": "总结说明"}
        r2 = fc.review_case(case2)
        self.assertEqual(r2["exec_notes"], r2["notes"])
        self.assertEqual(r2["output_contract_fields"]["exec_notes"], "notes")
        self.assertEqual(fc.verify_result(r2, case2), [])
        tam = copy.deepcopy(r2)
        tam["notes"] = "篡改后的说明"
        self.assertTrue(any("output_contract_fields[notes] differs from recomputed notes value" in e
                            for e in fc.verify_result(tam, case2)))
        tam2 = copy.deepcopy(r2)
        tam2["exec_notes"] = "篡改后的说明"
        self.assertTrue(any("output_contract_fields[exec_notes] differs from result[notes]" in e
                            for e in fc.verify_result(tam2, case2)))
        tam3 = copy.deepcopy(r2)
        tam3["exec_notes"] = "篡改后的说明"
        tam3["notes"] = "篡改后的说明"
        tam3["output_contract_fields"]["exec_notes"] = "篡改后的说明"
        errs3 = fc.verify_result(tam3, case2)
        self.assertTrue(any("differs from recomputed notes value" in e for e in errs3))
        self.assertTrue(any("reference differs from mapped key notes" in e for e in errs3))

    def test_failed_and_needs_input_paths(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            missing_out = t / "missing.json"
            cp = run_cli("run", str(t / "absent.json"), "--out", str(missing_out), "--work", str(t / "w1"))
            self.assertEqual(cp.returncode, 0)
            res = json.loads(missing_out.read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "failed")
            self.assertEqual(res["case_id"], "unknown")
            self.assertIn("missing input file", res["notes"])
            self.assertIn("output_contract_fields", res)
            bad = t / "bad.json"
            bad.write_text("{not-json", encoding="utf-8")
            bad_out = t / "bad_result.json"
            cp2 = run_cli("run", str(bad), "--out", str(bad_out))
            self.assertEqual(cp2.returncode, 0)
            res2 = json.loads(bad_out.read_text(encoding="utf-8"))
            self.assertEqual(res2["status"], "failed")
            self.assertIn("cannot parse JSON", res2["notes"])
            case = load_demo()
            case["plans"] = []
            r = fc.review_case(case)
            self.assertEqual(r["status"], "needs_input")
            self.assertEqual(r["plan_reviews"], [])
            self.assertIsNone(r["selected_version"])
            self.assertIn("未识别出候选方案", r["notes"])
            self.assertEqual(fc.verify_result(r, case), [])

    def test_partial_insufficient_information_case(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(minimal_case(), ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        self.assertEqual(r["status"], "partial")
        rev = r["plan_reviews"][0]
        self.assertEqual(rev["verdict"], "insufficient_information")
        self.assertEqual({f["key"] for f in rev["findings"]}, {"E6", "M8", "P6"})
        self.assertEqual({x["key"] for x in rev["missing_info"]}, {"E6", "M8"})
        self.assertEqual(rev["arithmetic"]["cost_total_exact"], "43/3")
        self.assertEqual(fc.verify_result(r, case), [])

    def test_parameter_domain_and_range_blockers(self):
        case = load_demo()
        v2 = [p for p in case["plans"] if p["plan_id"] == "v2-conditional"][0]
        for prm in v2["parameters"]:
            if prm["name"] == "ph":
                prm["value"] = fp.parse_fraction("4.0")
                prm["raw"] = 4.0
            if prm["name"] == "chamber_temp_c":
                prm["value"] = fp.parse_fraction("40")
                prm["raw"] = 40
        case["plans"] = [v2]
        r = fc.review_case(case)
        rev = r["plan_reviews"][0]
        self.assertEqual(rev["verdict"], "infeasible")
        blk = {x["key"] for x in rev["blockers"]}
        self.assertTrue({"P1:ph", "P1:chamber_temp_c", "P2:chamber_temp_c"} <= blk)
        self.assertIn("P5", keys_of(rev))
        self.assertEqual(fc.verify_result(r, case), [])

    def test_source_gaps_duplicate_contract_and_truncation(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["sources"][0]["quote"] = "长引文" * 1600
        raw["sources"].append({"id": "S9", "title": "缺失页", "file": "missing_pages_3_4.pdf", "pages": "3-4"})
        dup = dict(raw["resource_contract"]["resources"][0])
        dup["price"] = 999
        raw["resource_contract"]["resources"].append(dup)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        self.assertTrue(any("missing or unreadable" in w for w in case["warnings"]))
        self.assertTrue(any("truncated" in w for w in case["warnings"]))
        self.assertTrue(any("duplicate entries conflict" in w for w in case["warnings"]))
        self.assertEqual([g["id"] for g in case["source_gaps"]], ["S9"])
        self.assertEqual(case["contract_conflicts"], ["eq-icp: price: 40 vs 999"])
        self.assertEqual(r["source_gaps"], case["source_gaps"])
        self.assertEqual(r["status"], "complete")
        self.assertTrue(any("S9" in u for u in r["uncertainty"]))
        self.assertEqual([s["id"] for s in r["sources"] if s.get("quote_truncated")], ["S1"])
        self.assertEqual(r["resource_contract"]["duplicate_conflicts"], ["eq-icp: price: 40 vs 999"])
        self.assertEqual(fc.verify_result(r, case), [])

    def test_conflicting_parameters_and_sample_size_x1(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["candidate_plans"][0]["parameters"].append(
            {"name": "sample_size", "value": 24, "unit": "plants", "basis": "子组抽样"})
        raw["candidate_plans"][1]["parameters"].append(
            {"name": "ph", "value": 6.5, "unit": "pH", "basis": "复测设定"})
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        b = by_id(r)
        x1_v1 = [f for f in b["v1-paper"]["findings"] if f["code"] == "X1"]
        self.assertEqual([f["key"] for f in x1_v1], ["X1:sample_size"])
        self.assertEqual((x1_v1[0]["severity"], x1_v1[0]["decision"], x1_v1[0]["category"]),
                         ("major", "fail", "time_cost"))
        self.assertEqual(x1_v1[0]["target"], "sample_size")
        self.assertIn("24", x1_v1[0]["message"])
        self.assertIn("96", x1_v1[0]["message"])
        x1_v2 = [f for f in b["v2-conditional"]["findings"] if f["code"] == "X1"]
        self.assertEqual([f["key"] for f in x1_v2], ["X1:ph"])
        self.assertEqual(x1_v2[0]["category"], "parameter_range")
        self.assertEqual(b["v2-conditional"]["verdict"], "conditionally_feasible")
        self.assertTrue(any(c["key"] == "X1:ph" for c in b["v2-conditional"]["conditions"]))
        self.assertEqual(fc.verify_result(r, case), [])

    def test_contract_field_specificity_and_overall_verdict(self):
        case = load_demo()
        case["output_contract"]["fields"] = {
            "case_id": "案例编号", "risk_assessment": "风险评估", "approval_status": "审批状态",
            "overall_verdict": "总体裁决", "final_verdict": "最终判定",
            "selected_version": "推荐版本", "plan_reviews": "逐版本审查",
        }
        r = fc.review_case(case)
        self.assertEqual(r["risk_assessment"], r["risks"])
        self.assertEqual(r["approval_status"], r["approvals"])
        self.assertEqual(r["overall_verdict"], "conditionally_feasible")
        self.assertEqual(r["final_verdict"], r["overall_verdict"])
        notes = {n["field"]: n["mapped_to"] for n in r["contract_mapping_notes"]}
        self.assertEqual(notes["risk_assessment"], "risks")
        self.assertEqual(notes["approval_status"], "approvals")
        self.assertEqual(notes["overall_verdict"], "overall_verdict")
        self.assertEqual(notes["final_verdict"], "overall_verdict")
        self.assertEqual(fc.verify_result(r, case), [])

    def test_verify_rejects_inconsistent_status(self):
        case = load_demo()
        tam = copy.deepcopy(fc.review_case(case))
        tam["status"] = "failed"
        errs = fc.verify_result(tam, case)
        self.assertTrue(any("status mismatch" in e for e in errs))
        self.assertTrue(any("status=failed but input case is readable/parseable" in e for e in errs))


    def test_source_urls_and_binary_files_are_not_gaps(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["sources"] += [
            {"id": "S7", "title": "在线补充材料", "path": "https://example.org/s7", "kind": "web"},
            {"id": "S8", "title": "DOI 记录", "path": "10.1234/abcd.5678", "kind": "paper"},
            {"id": "S9", "title": "PDF 附件", "file": "protocol.pdf", "pages": "1-2"},
            {"id": "S10", "title": "子目录笔记", "file": "notes" + chr(92) + "sop.md"},
        ]
        with tempfile.TemporaryDirectory() as td:
            Path(td, "attachments").mkdir()
            Path(td, "notes").mkdir()
            Path(td, "notes", "sop.md").write_text("SOP: 样品消解后 ICP-MS 测定。", encoding="utf-8")
            Path(td, "attachments", "protocol.pdf").write_bytes(b"%PDF-1.4\n" + bytes(range(256)) * 8)
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        self.assertEqual(case["source_gaps"], [])
        self.assertEqual(r["source_gaps"], [])
        self.assertEqual(r["status"], "complete")
        self.assertFalse(any("missing or unreadable" in w for w in case["warnings"]))
        self.assertTrue(any("binary source files" in w and "S9" in w for w in case["warnings"]))
        self.assertFalse(any("truncated" in w for w in case["warnings"]))
        s9 = [s for s in r["sources"] if s["id"] == "S9"][0]
        self.assertTrue(s9["file_binary"])
        self.assertFalse(s9["file_missing"])
        self.assertEqual(s9["quote"], "")
        self.assertFalse(s9["quote_truncated"])
        self.assertIn("protocol.pdf", s9["locator"])
        s10 = [s for s in r["sources"] if s["id"] == "S10"][0]
        self.assertTrue(s10["file_read"])
        self.assertFalse(s10["file_missing"])
        self.assertIn("ICP-MS", s10["quote"])
        self.assertEqual(fc.verify_result(r, case), [])

    def test_all_sources_missing_forces_partial(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["sources"] = [
            {"id": "S1", "title": "缺失原文 1", "file": "missing_a.txt"},
            {"id": "S2", "title": "缺失原文 2", "file": "missing_b.pdf"},
        ]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        self.assertEqual([g["id"] for g in case["source_gaps"]], ["S1", "S2"])
        self.assertTrue(all(s["file_missing"] for s in r["sources"]))
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["selected_version"], "v2-conditional")
        self.assertTrue(any("S1" in u and "missing_a.txt" in u for u in r["uncertainty"]))
        self.assertEqual(fc.verify_result(r, case), [])

    def test_x1_ignores_unit_equivalents_and_groups(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["candidate_plans"][0]["parameters"] += [
            {"name": "rinse_time", "value": "30 min", "basis": "a"},
            {"name": "rinse_time", "value": "0.5 h", "basis": "b"},
            {"name": "soak_time", "value": "30 min", "arm": "A"},
            {"name": "soak_time", "value": "2 h", "arm": "B"},
            {"name": "rinse_note", "value": "until clear", "basis": "c"},
            {"name": "rinse_note", "value": 30, "unit": "min", "basis": "d"},
        ]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        v1 = by_id(r)["v1-paper"]
        self.assertEqual([f["key"] for f in v1["findings"] if f["code"] == "X1"], [])
        self.assertEqual(v1["verdict"], "infeasible")
        self.assertEqual(fc.verify_result(r, case), [])
        raw2 = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw2["candidate_plans"][0]["parameters"] += [
            {"name": "rinse_time", "value": "30 min", "arm": "A"},
            {"name": "rinse_time", "value": "2 h", "arm": "A"},
        ]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw2, ensure_ascii=False), encoding="utf-8")
            case2, err2 = fp.load_case(str(p))
            self.assertIsNone(err2)
            r2 = fc.review_case(case2)
        x1 = [f for f in by_id(r2)["v1-paper"]["findings"] if f["code"] == "X1"]
        self.assertEqual([f["key"] for f in x1], ["X1:rinse_time"])
        self.assertEqual(x1[0]["category"], "parameter_range")
        self.assertIn("[A]", x1[0]["message"])
        self.assertEqual(fc.verify_result(r2, case2), [])

    def test_contract_mapping_v3_precedence_and_masks(self):
        case = load_demo()
        case["output_contract"]["fields"] = {
            "case_id": "案例编号", "feasibility_status": "可行性状态",
            "executive_review": "执行审查", "feasibility_summary": "可行性摘要",
            "resource_summary": "资源摘要", "plant_count": "植株数量",
            "review_verdict": "审查裁决", "explanation": "文字说明",
            "tissue_plan": "组织采样计划",
        }
        r = fc.review_case(case)
        notes = {n["field"]: n["mapped_to"] for n in r["contract_mapping_notes"]}
        self.assertEqual(notes["feasibility_status"], "status")
        self.assertEqual(notes["executive_review"], "plan_reviews")
        self.assertEqual(notes["feasibility_summary"], "feasibility_summary")
        self.assertEqual(notes["resource_summary"], "resource_contract")
        self.assertEqual(notes["plant_count"], "resource_contract")
        self.assertEqual(notes["review_verdict"], "overall_verdict")
        self.assertEqual(notes["explanation"], "notes")
        self.assertEqual(notes["tissue_plan"], "plan_reviews")
        self.assertEqual(r["feasibility_status"], r["status"])
        self.assertEqual(r["output_contract_fields"]["feasibility_status"], "status")
        self.assertEqual(fc.verify_result(r, case), [])

    def test_run_output_is_compact_and_reports_unmapped(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["output_contract"]["custom_mystery_metric"] = "自定义指标"
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            cp_in = t / "case.json"
            cp_in.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            out = t / "result.json"
            cp = run_cli("run", str(cp_in), "--out", str(out), "--work", str(t / "w"))
            self.assertEqual(cp.returncode, 0, cp.stderr)
            text = out.read_text(encoding="utf-8")
            self.assertEqual(len(text.strip().splitlines()), 1)
            self.assertNotIn("\n  ", text.strip())
            data = json.loads(cp.stdout)
            self.assertEqual(data["result_bytes"], out.stat().st_size)
            self.assertLess(data["result_bytes"], 120000)
            self.assertEqual(data["unmapped_fields"], ["custom_mystery_metric"])
            res = json.loads(text)
            self.assertIsNone(res["custom_mystery_metric"])
            note = [n for n in res["contract_mapping_notes"] if n["field"] == "custom_mystery_metric"][0]
            self.assertIn("未自动映射", note["note"])
            vp = run_cli("verify", str(out), str(cp_in))
            self.assertEqual(vp.returncode, 0, vp.stdout + vp.stderr)
            self.assertEqual(json.loads(vp.stdout)["errors"], [])
    def test_contract_nested_fields_and_alias_mappings(self):
        raw = minimal_case()
        raw["output_contract"] = {"description": "嵌套契约", "fields": {"case_id": "编号", "validation": "校验"}}
        raw2 = minimal_case()
        raw2["output_contract"] = {"required_fields": ["case_id", "validation", "notes"]}
        raw3 = minimal_case()
        raw3["output_contract"] = {"output_fields": [{"name": "case_id", "desc": "编号"}, {"key": "validation"}]}
        outs = []
        with tempfile.TemporaryDirectory() as td:
            for i, item in enumerate((raw, raw2, raw3)):
                p = Path(td) / ("c%d.json" % i)
                p.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
                case, err = fp.load_case(str(p))
                self.assertIsNone(err)
                outs.append(case["output_contract"]["fields"])
        self.assertEqual(outs[0], {"case_id": "编号", "validation": "校验"})
        self.assertEqual(outs[1], {"case_id": "", "validation": "", "notes": ""})
        self.assertEqual(outs[2], {"case_id": "编号", "validation": ""})
        case = load_demo()
        case["output_contract"]["fields"] = {
            "main_result": "主结果", "validation_summary": "校验摘要", "boundary_notes": "边界声明",
            "resource_constraints": "资源约束", "decision": "决定", "input_id": "输入标识", "open_questions": "待确认",
        }
        r = fc.review_case(case)
        notes = {n["field"]: n["mapped_to"] for n in r["contract_mapping_notes"]}
        self.assertEqual(notes, {
            "main_result": "selected_version_detail", "validation_summary": "validation",
            "boundary_notes": "limitations", "resource_constraints": "resource_contract",
            "decision": "overall_verdict", "input_id": "case_id", "open_questions": "uncertainty",
        })
        self.assertEqual(r["main_result"], r["selected_version_detail"])
        self.assertEqual(r["validation_summary"], r["validation"])
        self.assertEqual(r["boundary_notes"], r["limitations"])
        self.assertEqual(r["resource_constraints"], r["resource_contract"])
        self.assertEqual(r["decision"], r["overall_verdict"])
        self.assertEqual(r["input_id"], r["case_id"])
        self.assertEqual(r["open_questions"], r["uncertainty"])
        self.assertEqual(fc.verify_result(r, case), [])

    def test_validation_summary_hard_constraints(self):
        case = load_demo()
        r = fc.review_case(case)
        val = r["validation"]
        self.assertEqual(val["schema"], "fr.validation.v1")
        self.assertEqual(val["all_hard_constraints_ok"],
                         {"v1-paper": False, "v2-conditional": True, "v3-newer-cheaper": False})
        self.assertEqual(val["per_plan"]["v1-paper"]["budget"]["status"], "fail")
        self.assertEqual(val["per_plan"]["v1-paper"]["budget"]["cost_total_exact"], "4159/5")
        self.assertEqual(val["per_plan"]["v1-paper"]["sample_size"]["status"], "fail")
        self.assertEqual(val["per_plan"]["v2-conditional"]["deadline"]["status"], "pass")
        self.assertEqual(val["per_plan"]["v3-newer-cheaper"]["materials"]["status"], "fail")
        self.assertIn("budget", val["hard_failures"]["v1-paper"])
        self.assertEqual(val["hard_failures"]["v2-conditional"], [])
        self.assertEqual(fc.verify_result(r, case), [])

    def test_verify_allows_additive_enrichment_and_catches_tamper(self):
        case = load_demo()
        base = fc.review_case(case)
        r = copy.deepcopy(base)
        r["sources"][0]["quote"] = (r["sources"][0].get("quote") or "") + "（人工核对补充）"
        r["uncertainty"].append("补充：人工核对原 PDF 后确认温度条件一致。")
        r["limitations"].append("补充限制说明。")
        r["confirmations"].append({"type": "manual_check", "ref": "S1", "detail": "已人工核对"})
        self.assertEqual(fc.verify_result(r, case), [])
        bad_unc = copy.deepcopy(base)
        bad_unc["uncertainty"][0] = "篡改后的不确定性"
        self.assertTrue(any("recomputed uncertainty value" in e for e in fc.verify_result(bad_unc, case)))
        bad_src = copy.deepcopy(base)
        bad_src["sources"][0]["quote"] = "完全不同的引用文本"
        self.assertTrue(any("recomputed sources value" in e for e in fc.verify_result(bad_src, case)))
        bad_conf = copy.deepcopy(base)
        bad_conf["confirmations"][0]["detail"] = "篡改后的确认说明"
        self.assertTrue(any("confirmations" in e for e in fc.verify_result(bad_conf, case)))

    def test_failed_result_includes_validation_stub(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "failed.json"
            cp = run_cli("run", str(Path(td) / "absent.json"), "--out", str(out))
            self.assertEqual(cp.returncode, 0)
            res = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "failed")
            self.assertEqual(res["validation"]["schema"], "fr.validation.v1")
            self.assertEqual(res["validation"]["per_plan"], {})
            self.assertEqual(res["validation"]["hard_failures"], {})

    def test_variant_alias_inputs_and_mapping_ids(self):
        raw = {
            "input_id": "t-alias", "scenario_note": "自造样例，不代表官方评分",
            "resource_contract": {
                "budget_ceiling": 500, "time_budget_hours": {"hours": 10}, "deadline_in_days": 12,
                "min_sample_size": 2, "sample_pool": 20,
                "resources": {
                    "eq-1": {"kind": "equipment", "name": "设备1", "hourly_rate": 20, "operating_hours": 10,
                             "bookings": [{"start_time": "2026-01-01T08:00", "end_time": "2026-01-01T10:00"}],
                             "status": "available"},
                    "mat-1": {"kind": "material", "name": "材料1", "price": 2,
                              "stock": {"quantity": 10}, "status": "available"},
                },
            },
            "sources": {"S1": {"citation": "引用文本", "locator": "synthetic:S1", "title": "来源1"}},
            "approvals": {"AP-1": {"type": "chemical_safety", "status": "pending",
                                  "required_for": "mat-1", "lead_days": 2}},
            "parameter_domains": {},
            "candidate_plans": {"p1": {
                "version": 1, "title": "别名方案", "hypothesis": ["处理组地上部镉含量显著高于对照组。"],
                "variables": [
                    {"name": "剂量", "role": "independent", "unit": "uM", "method": "加入", "range": "0-10 uM"},
                    {"name": "镉含量", "role": "dependent", "unit": "mg/kg", "method": "测定", "range": "0-100 mg/kg"},
                    {"name": "光照", "role": "confounder", "unit": "h/day", "method": "记录", "range": "12 h/day"},
                ],
                "steps": [{"id": "s1", "name": "step", "duration_hours": 1.5,
                           "per_sample_hours": 0.25, "equipment_id": "eq-1"}],
                "materials": [{"resource_id": "mat-1", "quantity_per_sample": 1}],
                "equipment": [{"id": "eq-1", "name": "设备1"}],
                "controls": [{"name": "标准物质对照", "type": "standard", "purpose": "校准", "material": "mat-1"}],
                "parameters": [{"name": "dose", "value": 1, "unit": "uM", "basis": "S1"}],
                "risks": [{"failure_mode": "污染", "criterion": "超标", "mitigation_plan": "重做",
                           "abort_criterion": "两次超标终止"}],
                "sample_size": 4,
            }},
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        self.assertEqual(case["case_id"], "t-alias")
        self.assertEqual(case["warnings"], [])
        self.assertEqual(case["source_gaps"], [])
        contract = case["contract"]
        self.assertEqual(contract["budget_cap"], 500)
        self.assertEqual(contract["time_cap_hours"], 10)
        self.assertEqual(contract["deadline_days"], 12)
        self.assertEqual(contract["min_samples"], 2)
        self.assertEqual(contract["sample_availability"], 20)
        res = {x["id"]: x for x in contract["resources"]}
        self.assertEqual((res["eq-1"]["price"], res["eq-1"]["price_unit"]), (20, "per_hour"))
        self.assertEqual(res["eq-1"]["bookings_hours"], [2])
        self.assertEqual(res["mat-1"]["stock"], 10)
        plan = case["plans"][0]
        self.assertEqual(plan["plan_id"], "p1")
        self.assertEqual(plan["steps"][0]["duration_min"], 90)
        self.assertEqual(plan["steps"][0]["per_sample_min"], 15)
        self.assertEqual(plan["materials"][0]["qty_per_sample"], 1)
        self.assertEqual([s["id"] for s in case["sources"]], ["S1"])
        self.assertEqual(case["sources"][0]["quote"], "引用文本")
        self.assertEqual(case["approvals"][0]["required_for"], ["mat-1"])
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["overall_verdict"], "conditionally_feasible")
        rev = r["plan_reviews"][0]
        a0 = [f for f in rev["findings"] if f["code"] == "A0"]
        self.assertEqual(len(a0), 1)
        self.assertIn("方案直接要求审批", a0[0]["message"])
        self.assertIn("AP-1", a0[0]["message"])
        self.assertEqual(a0[0]["severity"], "major")
        self.assertEqual(a0[0]["decision"], "conditional")
        ar = rev["arithmetic"]
        self.assertEqual(ar["cost_total_exact"], "58")
        self.assertEqual(ar["time_hours_exact"], "5/2")
        self.assertEqual(ar["equipment"]["eq-1"]["booked_hours_exact"], "2")
        self.assertEqual(ar["equipment"]["eq-1"]["occupancy_hours_exact"], "5/2")
        self.assertEqual(ar["max_n"], 10)
        self.assertEqual(ar["scheduled_start_exact"], "2")
        self.assertEqual(ar["finish_day_exact"], "3")
        self.assertEqual(ar["slack_days_exact"], "9")
        self.assertEqual(fc.verify_result(r, case), [])

    def test_domain_range_step_units_and_fuzzy_match(self):
        raw = minimal_case()
        raw["parameter_domains"] = {
            "chamber_temp": {"min": 20, "max": 30, "step": 5, "unit": "C"},
            "duration_min": {"allowed": ["30 min", "60 min"], "unit": "min"},
        }
        raw["candidate_plans"][0]["parameters"] = [
            {"name": "temp", "value": 25, "unit": "C", "basis": "S1"},
            {"name": "duration", "value": "0.5 h", "unit": "h", "basis": "S1"},
        ]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        dom = case["domains"]
        self.assertEqual([v["raw"] for v in dom["chamber_temp"]["values"]], ["20", "25", "30"])
        self.assertEqual(dom["chamber_temp"]["unit"], "C")
        self.assertEqual(dom["duration_min"]["unit"], "min")
        rev = r["plan_reviews"][0]
        self.assertEqual([f["key"] for f in rev["findings"] if f["code"] == "P1"], [])
        self.assertEqual(fc.verify_result(r, case), [])
        raw2 = copy.deepcopy(raw)
        raw2["candidate_plans"][0]["parameters"][0]["value"] = 27
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw2, ensure_ascii=False), encoding="utf-8")
            case2, err2 = fp.load_case(str(p))
            self.assertIsNone(err2)
            r2 = fc.review_case(case2)
        p1 = [f for f in r2["plan_reviews"][0]["findings"] if f["code"] == "P1"]
        self.assertEqual([f["key"] for f in p1], ["P1:temp"])
        self.assertEqual(p1[0]["severity"], "blocking")
        self.assertEqual(r2["plan_reviews"][0]["verdict"], "infeasible")
        self.assertEqual(fc.verify_result(r2, case2), [])

    def test_material_substitute_is_conditional_not_blocking(self):
        raw = minimal_case()
        rc = raw["resource_contract"]
        for res in rc["resources"]:
            if res["id"] == "eq-x":
                res["available_hours"] = 10
            if res["id"] == "mat-a":
                res.update({"status": "out_of_stock", "stock": 0, "substitute": "mat-c", "price": 1})
        rc["resources"].append({"id": "mat-c", "name": "替代试剂 C", "kind": "material",
                                "price": 2, "stock": 10, "status": "available"})
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        rev = r["plan_reviews"][0]
        keys = keys_of(rev)
        self.assertIn("M2:mat_a", keys)
        self.assertNotIn("M3:mat_a", keys)
        self.assertNotIn("M7:mat_a", keys)
        m2 = [f for f in rev["findings"] if f["key"] == "M2:mat_a"][0]
        self.assertEqual((m2["severity"], m2["decision"]), ("major", "conditional"))
        self.assertIn("mat-c", m2["message"])
        self.assertEqual(rev["arithmetic"]["cost_total_exact"], "49/3")
        self.assertEqual(rev["verdict"], "conditionally_feasible")
        self.assertEqual(r["validation"]["all_hard_constraints_ok"]["p1"], True)
        self.assertEqual(fc.verify_result(r, case), [])

    def test_equipment_substitute_is_conditional_and_recomputed(self):
        raw = minimal_case()
        rc = raw["resource_contract"]
        for res in rc["resources"]:
            if res["id"] == "eq-x":
                res.update({"status": "unavailable", "substitute": "eq-y"})
            if res["id"] == "mat-a":
                res["stock"] = 10
        rc["resources"].append({"id": "eq-y", "name": "备用仪器 Y", "kind": "equipment", "price": 5,
                                "price_unit": "per_hour", "available_hours": 10, "status": "available"})
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        rev = r["plan_reviews"][0]
        keys = keys_of(rev)
        self.assertIn("E2:eq_x", keys)
        e2 = [f for f in rev["findings"] if f["key"] == "E2:eq_x"][0]
        self.assertEqual((e2["severity"], e2["decision"]), ("major", "conditional"))
        ar = rev["arithmetic"]
        self.assertEqual(ar["equipment"]["eq-x"]["status"], "unavailable")
        self.assertEqual(ar["equipment"]["eq-x"]["substitute"], "eq-y")
        self.assertEqual(ar["equipment"]["eq-x"]["price"], 5)
        self.assertEqual(ar["equipment"]["eq-x"]["cost_exact"], "31/6")
        self.assertEqual(ar["cost_total_exact"], "55/6")
        self.assertEqual(rev["verdict"], "conditionally_feasible")
        self.assertEqual(fc.verify_result(r, case), [])

    def test_explicit_plan_approval_and_valid_days_note(self):
        raw = json.loads((ASSETS / "demo_case.json").read_text(encoding="utf-8"))
        raw["candidate_plans"][1]["required_approvals"] = ["AP-CUSTOM"]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            case, err = fp.load_case(str(p))
            self.assertIsNone(err)
            r = fc.review_case(case)
        v2 = by_id(r)["v2-conditional"]
        a0 = [f for f in v2["findings"] if f["code"] == "A0"][0]
        self.assertIn("approval:ap_custom", a0["message"])
        self.assertEqual(fc.verify_result(r, case), [])
        raw2 = minimal_case()
        raw2["approvals"] = [{"id": "AP-A", "type": "chemical_safety", "status": "approved",
                              "required_for": "mat-a", "valid_days": 0.5, "lead_days": 1}]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "case2.json"
            p.write_text(json.dumps(raw2, ensure_ascii=False), encoding="utf-8")
            case2, err2 = fp.load_case(str(p))
            self.assertIsNone(err2)
            r2 = fc.review_case(case2)
        rev = r2["plan_reviews"][0]
        self.assertFalse(any(f["code"] == "A0" for f in rev["findings"]))
        self.assertTrue(any("valid_days=1/2" in u and "AP-A" in u for u in rev["uncertainty"]))
        self.assertTrue(any(c["type"] == "approval_validity" and c["ref"] == "AP-A" for c in rev["confirmations"]))
        self.assertEqual(fc.verify_result(r2, case2), [])

    def test_split_price_and_booking_contracts_merge_into_resources(self):
        base = minimal_case()
        for res in base["resource_contract"]["resources"]:
            if res["id"] == "eq-x":
                res.update({"available_hours": 10, "model": "X-1", "range": "0-100 mg/kg",
                            "bookings": [{"start": "08:00", "end": "10:00"}]})
        split = {}
        for k, v in base.items():
            if k != "resource_contract":
                split[k] = copy.deepcopy(v)
                continue
            split["price_contract"] = {"currency": "USD", "items": [
                {"equipment_id": "eq-x", "unit_price": 10, "billing_unit": "per hour"},
                {"material_id": "mat-a", "price": 1, "unit": "per sample"},
                {"material_id": "mat-b", "price": 2, "unit": "per sample"},
            ]}
            split["booking_contract"] = {"items": [
                {"equipment_id": "eq-x", "bookings": [{"start": "08:00", "end": "10:00"}]},
            ]}
            rc = copy.deepcopy(v)
            for res in rc["resources"]:
                res.pop("price", None)
                res.pop("price_unit", None)
                if res["id"] == "eq-x":
                    res.pop("bookings", None)
            split["resource_contract"] = rc

        def run(raw):
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "case.json"
                p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
                case, err = fp.load_case(str(p))
                self.assertIsNone(err)
                return case, fc.review_case(case)

        case_b, res_b = run(base)
        case_s, res_s = run(split)
        rb = {x["id"]: x for x in case_b["contract"]["resources"]}
        rs = {x["id"]: x for x in case_s["contract"]["resources"]}
        self.assertEqual(set(rs), {"eq-x", "mat-a", "mat-b"})
        self.assertEqual(case_s["contract_conflicts"], [])
        self.assertEqual(case_s["warnings"], case_b["warnings"])
        self.assertEqual((rs["eq-x"]["kind"], rs["eq-x"]["name"]), ("equipment", "仪器 X"))
        self.assertEqual((rs["eq-x"]["price"], rs["eq-x"]["price_unit"]), (Fraction(10), "per_hour"))
        self.assertEqual(rs["eq-x"]["bookings_hours"], [Fraction(2)])
        self.assertEqual((rs["mat-a"]["kind"], rs["mat-a"]["name"], rs["mat-a"]["price"]),
                         ("material", "试剂 A", Fraction(1)))
        self.assertEqual((rs["mat-b"]["stock"], rs["mat-b"]["price"]), (Fraction(5), Fraction(2)))
        for rid in ("eq-x", "mat-a", "mat-b"):
            for key in ("kind", "name", "price", "price_unit", "available_hours", "bookings_hours", "stock"):
                if key == "price_unit" and rid != "eq-x":
                    continue
                self.assertEqual(rs[rid].get(key), rb[rid].get(key), (rid, key))
        ab = res_b["plan_reviews"][0]["arithmetic"]
        as_ = res_s["plan_reviews"][0]["arithmetic"]
        for key in ("cost_total_exact", "time_hours_exact", "finish_day_exact", "slack_days_exact", "max_n"):
            self.assertEqual(as_.get(key), ab.get(key), key)
        self.assertEqual(res_s["overall_verdict"], res_b["overall_verdict"])
        self.assertEqual(fc.verify_result(res_s, case_s), [])
        self.assertEqual(fc.verify_result(res_b, case_b), [])
        extra = fp.extract_resources({
            "resource_contract": {"resources": {"eq-1": {"name": "设备1", "available_hours": 10}}},
            "price_contract": {"eq-1": 25, "currency": "USD", "note": "价目"},
            "booking_contract": [{"equipment_id": "eq-1", "duration": "90 min"}],
        })
        ex = {x["id"]: x for x in extra}
        self.assertEqual(set(ex), {"eq-1"})
        self.assertEqual((ex["eq-1"]["price"], ex["eq-1"]["kind"]), (Fraction(25), "equipment"))
        self.assertEqual(ex["eq-1"]["booked_hours"], Fraction(3, 2))


if __name__ == "__main__":
    unittest.main()
