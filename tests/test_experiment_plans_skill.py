"""Regression tests for the experiment-plans skill (standard library only).

Run from the repository root:
    python -B -m unittest discover -s tests -p "test_experiment_plans_skill.py" -v
"""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "experiment-plans"
SCRIPTS = SKILL_DIR / "scripts"
ASSETS = SKILL_DIR / "assets"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import planlib as L  # noqa: E402


def load_demo():
    return json.loads((ASSETS / "demo_case.json").read_text(encoding="utf8"))


def base_plan(**overrides):
    plan = {
        "plan_id": "p-base",
        "hypothesis": "Compound X at 10 uM lowers enzyme activity by more than 50% versus vehicle",
        "decision_criteria": ["relative activity below 50 percent of vehicle at 10 uM supports inhibition", "positive control must drop below 40 percent for the plate to be valid"],
        "variables": [
            {"name": "dose", "role": "independent", "unit": "uM", "method": "spike", "range": [0, 10]},
            {"name": "activity", "role": "dependent", "unit": "%", "method": "fluorescence readout", "range": [0, 120]},
            {"name": "protein", "role": "confounder", "unit": "mg/mL", "method": "BCA assay", "range": [0.1, 0.5]},
        ],
        "controls": [
            {"name": "vehicle blank", "type": "negative", "purpose": "solvent and background baseline"},
            {"name": "known inhibitor", "type": "positive", "purpose": "reference response and false-negative check"},
        ],
        "equipment": [{"id": "eq-reader"}],
        "materials": [{"resource_id": "mat-k", "per_sample": True, "qty_per_sample": 1}],
        "steps": [{"id": "S1", "name": "read plate", "duration_min": 5, "per_sample_min": 2, "equipment": "eq-reader"}],
        "parameters": [{"name": "temperature_c", "value": 37, "unit": "degC", "equipment": "eq-inc", "basis": "manual"}],
        "risks": [
            {"mode": "contamination", "criterion": "blank signal above threshold", "action": "repeat plate", "stop_loss": "2 failed plates"},
            {"mode": "no signal", "criterion": "positive control low", "action": "recheck reagents", "stop_loss": "3 failed runs"},
            {"mode": "reproducibility", "criterion": "replicate CV above 20%", "action": "add replicates", "stop_loss": "4 failed plates"},
        ],
        "sample_size": 50,
    }
    plan.update(overrides)
    return plan


def synthetic_resource_contract(stock=10000, budget=100000, hours=500, reader_status=None):
    reader = {
        "id": "eq-reader", "name": "Reader M1", "kind": "equipment", "model": "M1",
        "range": [400, 700], "range_unit": "nm", "price": 1, "price_unit": "per_hour",
        "available_hours": 1000, "booked_hours": 0,
    }
    if reader_status:
        reader["status"] = reader_status
    return {
        "currency": "USD", "budget_cap": budget, "time_cap_hours": hours, "min_samples": 6,
        "resources": [
            reader,
            {"id": "mat-k", "name": "assay kit", "kind": "material", "price": 1, "unit": "reaction", "stock": stock},
            {"id": "eq-inc", "name": "Incubator M2", "kind": "equipment", "model": "M2",
             "range": [25, 45], "range_unit": "degC", "price": 1, "price_unit": "per_hour",
             "available_hours": 1000, "booked_hours": 0},
        ],
    }


def cli(args, cwd=None):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "plan_tool.py")] + list(args),
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf8", timeout=120,
    )


class DemoCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = load_demo()
        cls.result = L.solve_case(cls.case)

    def test_demo_status_and_selection(self):
        r = self.result
        self.assertEqual(r["status"], "complete")
        self.assertEqual(r["case_id"], "demo-enzyme-inhibition-v1")
        self.assertEqual(r["selected_candidate"]["plan_id"], "v2-optimized")
        self.assertEqual([x["plan_id"] for x in r["selected_candidate"]["ranking"]],
                         ["v2-optimized", "v3-long-protocol", "v1-naive"])
        self.assertEqual(len(r["candidate_audits"]), 3)
        self.assertIsNotNone(r["resource_contract"]["budget_cap"])

    def test_demo_candidate_scores_and_defects(self):
        audits = {a["plan_id"]: a for a in self.result["candidate_audits"]}
        self.assertEqual(audits["v1-naive"]["score"], 50)
        self.assertEqual(audits["v2-optimized"]["score"], 90)
        self.assertEqual(audits["v3-long-protocol"]["score"], 82)
        v1_codes = {d["code"] for d in audits["v1-naive"]["defects"]}
        for code in ("V3", "C2", "M2", "P3", "P4", "B1", "K2", "K3"):
            self.assertIn(code, v1_codes)
        v2_codes = {d["code"] for d in audits["v2-optimized"]["defects"]}
        self.assertIn("P3", v2_codes)
        self.assertIn("S2", v2_codes)
        v3_codes = {d["code"] for d in audits["v3-long-protocol"]["defects"]}
        self.assertIn("T2", v3_codes)
        self.assertIn("P3", v3_codes)
        # raw feasibility arithmetic of v1: 480 wells, expensive out-of-stock substrate
        fs1 = audits["v1-naive"]["feasibility_summary"]
        self.assertAlmostEqual(fs1["cost_total"], 3009.25, places=2)
        self.assertEqual(fs1["binding"], ["budget"])
        self.assertFalse(fs1["within_budget"])

    def test_revised_plan_complete_and_rubric(self):
        val = self.result["validation"]
        self.assertEqual(val["rubric_score"], 100)
        self.assertEqual(val["remaining_defects"], [])
        self.assertTrue(all(v == "ok" for v in val["element_status"].values()))
        self.assertEqual(len(val["element_status"]), 6)

    def test_revised_plan_parameter_fix_and_sample_size(self):
        rp = self.result["revised_plan"]
        params = {p["name"]: p for p in rp["parameters"]}
        self.assertEqual(params["reads_per_well"]["value"], 3)
        self.assertEqual(params["reads_per_well"]["unit"], "count")
        self.assertTrue(params["reads_per_well"]["basis"])
        self.assertEqual(rp["sample_size"], 96)
        codes = [c["code"] for c in self.result["changes"]]
        self.assertEqual(codes, ["P3", "S3"])
        p3 = self.result["changes"][0]
        self.assertEqual((p3["before"], p3["after"]), (5, 3))
        self.assertTrue(p3["auto_fixed"])
        self.assertTrue(p3["needs_confirmation"])

    def test_revised_plan_arithmetic(self):
        fe = self.result["validation"]["feasibility"]
        self.assertAlmostEqual(fe["cost"]["fixed"], 3.25, places=4)
        self.assertAlmostEqual(fe["cost"]["per_sample"], 3.1625, places=4)
        self.assertAlmostEqual(fe["cost"]["total"], 306.85, places=2)
        self.assertTrue(fe["cost"]["within_budget"])
        self.assertAlmostEqual(fe["time"]["total_min"], 391.0, places=4)
        self.assertAlmostEqual(fe["time"]["total_hours"], 6.5167, places=3)
        self.assertTrue(fe["time"]["within_cap"])
        self.assertEqual(fe["max_n"], 283)
        self.assertEqual(fe["binding"], ["budget"])
        checks = self.result["validation"]["checks"]
        for key in ("budget_within_cap", "time_within_cap", "equipment_hours_ok", "equipment_available",
                    "stock_ok", "parameters_in_domain", "parameters_in_device_range",
                    "controls_negative", "controls_positive", "risks_have_criterion_and_fallback"):
            self.assertIs(checks[key], True, key)

    def test_contract_fields_and_confirmations(self):
        r = self.result
        for field in self.case["output_contract"]:
            self.assertIn(field, r)
        self.assertEqual(r["selected_plan_id"], "v2-optimized")
        self.assertIsInstance(r["notes"], str)
        self.assertEqual(r["contract_mapping_notes"], [])
        cats = {c["category"] for c in r["confirmations"]}
        self.assertIn("safety", cats)
        self.assertIn("ethics", cats)
        self.assertIn("equipment_availability", cats)
        self.assertIn("expert", cats)
        safety = [c for c in r["confirmations"] if c["category"] == "safety"][0]
        self.assertTrue(safety["blocking_for_execution"])
        self.assertTrue(any("前瞻" in u for u in r["uncertainty"]))

    def test_verify_demo_result_passes(self):
        report = L.verify_result(self.result, self.case)
        self.assertTrue(report["ok"], report["errors"])
        names = {c["name"] for c in report["checks"]}
        for name in ("case_id", "output_contract_fields", "plan_six_elements", "budget", "time",
                     "equipment", "stock", "parameter_domains", "parameter_device_ranges", "status_consistency"):
            self.assertIn(name, names)

    def test_verify_detects_budget_tamper(self):
        tampered = copy.deepcopy(self.result)
        tampered["revised_plan"]["sample_size"] = 384
        report = L.verify_result(tampered, self.case)
        self.assertFalse(report["ok"])
        self.assertTrue(any("exceeds budget" in e for e in report["errors"]))

    def test_verify_detects_missing_contract_field(self):
        tampered = copy.deepcopy(self.result)
        del tampered["notes"]
        report = L.verify_result(tampered, self.case)
        self.assertFalse(report["ok"])
        self.assertTrue(any("notes" in e for e in report["errors"]))

    def test_verify_detects_parameter_domain_violation(self):
        tampered = copy.deepcopy(self.result)
        tampered["revised_plan"]["parameters"][3]["value"] = 9
        report = L.verify_result(tampered, self.case)
        self.assertFalse(report["ok"])
        self.assertTrue(any("domain violation" in e for e in report["errors"]))

    def test_determinism(self):
        again = L.solve_case(self.case)
        a = json.dumps(self.result, ensure_ascii=False, sort_keys=True)
        b = json.dumps(again, ensure_ascii=False, sort_keys=True)
        self.assertEqual(a, b)

    def test_idempotent_revision(self):
        case2 = copy.deepcopy(self.case)
        case2["candidate_plans"] = [copy.deepcopy(self.result["revised_plan"])]
        r2 = L.solve_case(case2)
        self.assertEqual(r2["status"], "complete")
        self.assertEqual(r2["changes"], [])
        self.assertEqual(r2["validation"]["rubric_score"], 100)
        self.assertEqual(r2["validation"]["remaining_defects"], [])

    def test_naive_v1_revision_fixes(self):
        ctx = L.extract_context(self.case)
        raw = self.case["candidate_plans"][0]
        plan = L.normalize_plan(raw, ("candidate_plans", "0"), 0)
        revised, changes, infeasible = L.revise_plan(plan, ctx)
        codes = [c["code"] for c in changes]
        for code in ("M2", "P3", "P1", "C2", "S3"):
            self.assertIn(code, codes)
        params = {p["name"]: p for p in revised["parameters"]}
        # 45 is outside domain [4,25,37,42] and device range [25,40]; intersection -> 37
        self.assertEqual(params["temperature_c"]["value"], 37)
        self.assertEqual(params["incubation_time_min"]["unit"], "min")
        res_ids = {m.get("resource_id") for m in revised["materials"]}
        self.assertIn("mat-bfc-generic", res_ids)
        self.assertNotIn("mat-bfc-brandX", res_ids)
        pos = [c for c in revised["controls"] if c.get("type") == "positive"]
        self.assertEqual(len(pos), 1)
        self.assertEqual(pos[0]["material"], "mat-ketoconazole")
        self.assertTrue(pos[0]["needs_confirmation"])
        self.assertIn("mat-ketoconazole", res_ids)
        self.assertEqual(revised["sample_size"], 192)
        feas = L.feasibility(revised, ctx)
        self.assertAlmostEqual(feas["cost"]["total"], 610.45, places=2)
        self.assertLessEqual(feas["cost"]["total"], 900)
        remaining = {d["code"] for d in L.audit_plan(revised, ctx)}
        # missing variable method and vague risk entries cannot be invented by rules
        self.assertIn("V3", remaining)
        self.assertIn("K2", remaining)
        self.assertIn("K3", remaining)

    def test_unit_inference_table(self):
        self.assertEqual(L.infer_unit("incubation_time_min"), "min")
        self.assertEqual(L.infer_unit("temperature_c"), "degC")
        self.assertEqual(L.infer_unit("detection_wavelength_nm"), "nm")
        self.assertEqual(L.infer_unit("substrate_uM"), "uM")
        self.assertIsNone(L.infer_unit("reads_per_well"))
        self.assertIsNone(L.infer_unit("sample_size"))


class EdgeCaseTests(unittest.TestCase):
    def _case(self, plan, contract, domains=None):
        return {
            "case_id": "edge-1",
            "goal": "Determine whether compound X inhibits enzyme activity under resource limits",
            "resource_contract": contract,
            "domains": domains or {"temperature_c": [4, 25, 37, 42]},
            "plans": [plan],
        }

    def test_time_cap_binding(self):
        contract = synthetic_resource_contract(stock=10000, budget=100000, hours=1)
        case = self._case(base_plan(sample_size=50), contract)
        r = L.solve_case(case)
        # 60 min cap, fixed 5 min, 2 min per sample -> max_n = floor(55/2) = 27
        self.assertEqual(r["validation"]["feasibility"]["max_n"], 27)
        self.assertEqual(r["validation"]["feasibility"]["binding"], ["time_cap"])
        self.assertEqual(r["revised_plan"]["sample_size"], 27)
        self.assertEqual(r["changes"][0]["code"], "S3")
        self.assertIn("time_cap", r["changes"][0]["reason"])
        self.assertEqual(r["status"], "complete")
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_stock_binding(self):
        contract = synthetic_resource_contract(stock=25, budget=100000, hours=500)
        case = self._case(base_plan(sample_size=300), contract)
        r = L.solve_case(case)
        self.assertEqual(r["validation"]["feasibility"]["max_n"], 25)
        self.assertEqual(r["validation"]["feasibility"]["binding"], ["stock:mat-k"])
        self.assertEqual(r["revised_plan"]["sample_size"], 25)
        self.assertEqual(r["status"], "complete")
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_infeasible_below_minimum(self):
        contract = synthetic_resource_contract(stock=3, budget=100000, hours=500)
        case = self._case(base_plan(sample_size=300), contract)
        r = L.solve_case(case)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["revised_plan"]["sample_size"], 300)
        self.assertTrue(r["validation"]["infeasible"])
        self.assertIn("M3", {d["code"] for d in r["validation"]["remaining_defects"]})
        self.assertTrue(any("不可行约束" in u for u in r["uncertainty"]))
        report = L.verify_result(r, case)
        self.assertTrue(report["ok"], report["errors"])
        chk = [c for c in report["checks"] if c["name"] == "stock"][0]
        self.assertIs(chk["ok"], False)
        self.assertIs(chk["advisory"], True)

    def test_equipment_unavailable_blocks_completion(self):
        contract = synthetic_resource_contract(reader_status="unavailable")
        case = self._case(base_plan(sample_size=20), contract)
        r = L.solve_case(case)
        self.assertEqual(r["status"], "partial")
        self.assertIn("E4", {d["code"] for d in r["validation"]["remaining_defects"]})
        self.assertIs(r["validation"]["checks"]["equipment_available"], False)
        report = L.verify_result(r, case)
        self.assertFalse(report["ok"])
        self.assertTrue(any("unavailable" in e for e in report["errors"]))

    def test_budget_binding_uses_domain_snap(self):
        contract = synthetic_resource_contract(stock=10000, budget=10, hours=500)
        case = self._case(base_plan(sample_size=100), contract)
        r = L.solve_case(case)
        # budget 10, fixed equipment 5/60*1=0.0833, per sample 1 -> max_n = floor(9.9166) = 9
        self.assertEqual(r["validation"]["feasibility"]["max_n"], 9)
        self.assertEqual(r["revised_plan"]["sample_size"], 9)
        self.assertEqual(r["status"], "complete")
        self.assertLessEqual(r["validation"]["feasibility"]["cost"]["total"], 10)

    def test_no_candidate_plans_needs_input(self):
        case = {"case_id": "empty-1", "goal": "some objective without any plan",
                "output_contract": {"case_id": "id", "revised_plan": "plan object", "status": "state"}}
        r = L.solve_case(case)
        self.assertEqual(r["status"], "needs_input")
        self.assertTrue(r["revised_plan"]["needs_input"])
        for key in ("hypothesis", "variables", "controls", "equipment", "materials", "steps", "parameters", "risks"):
            self.assertIn(key, r["revised_plan"])
            self.assertIsInstance(r["revised_plan"][key], (list, str))
        self.assertTrue(r["revised_plan"]["needs_input"])
        self.assertTrue(any("未识别到候选方案" in u for u in r["uncertainty"]))
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_missing_resource_contract_is_partial_and_honest(self):
        case = {"case_id": "noc-1", "goal": "objective without any contract",
                "resources": [], "plans": [base_plan(sample_size=20, materials=[
                    {"name": "kit without price", "per_sample": True, "qty_per_sample": 1}])]}
        r = L.solve_case(case)
        self.assertEqual(r["status"], "partial")
        self.assertIsNone(r["validation"]["feasibility"]["cost"]["total"])
        self.assertFalse(r["resource_contract"]["has_resource_contract"])
        self.assertTrue(any("未提供可识别的资源" in u for u in r["uncertainty"]))
        self.assertEqual(r["revised_plan"]["materials"][0]["price"], None)

    def test_dict_mapped_resources_and_plans(self):
        case = {
            "case_id": "map-1",
            "goal": "Temperature effect on signal with dict-mapped contract and plans",
            "resources": {
                "r1": {"name": "Incubator M1", "kind": "equipment", "model": "M1", "range": "25-45",
                       "range_unit": "degC", "price": 10, "price_unit": "per_hour",
                       "available_hours": 5, "booked_hours": 1},
                "r2": {"name": "kit A", "kind": "material", "price": 2, "stock": 100, "unit": "reaction"},
            },
            "budget": {"cap": 200},
            "time_cap_hours": 10,
            "domains": {"temperature_c": [25, 30, 37], "medium": ["DMEM", "RPMI"]},
            "plans": {"p1": base_plan(
                plan_id=None,
                sample_size=30,
                equipment=[{"id": "r1"}],
                materials=[{"resource_id": "r2", "per_sample": True, "qty_per_sample": 1}],
                steps=[{"name": "incubate", "duration_min": 30, "equipment": "r1"},
                       {"name": "read", "duration_min": 5, "per_sample_min": 1}],
                parameters=[{"name": "temperature_c", "value": 45, "unit": "degC", "equipment": "r1", "basis": "manual"},
                            {"name": "medium", "value": "RPMI", "unit": "name", "basis": "SOP"}],
            )},
        }
        ctx = L.extract_context(case)
        self.assertEqual(ctx["budget_cap"], 200.0)
        self.assertEqual(sorted(r["id"] for r in ctx["resources"]), ["r1", "r2"])
        r = L.solve_case(case)
        self.assertEqual(r["selected_candidate"]["plan_id"], "p1")
        self.assertEqual(r["changes"][0]["code"], "P3")
        self.assertEqual(r["changes"][0]["after"], 37)
        self.assertEqual(r["status"], "complete")
        eq_line = r["validation"]["feasibility"]["equipment"][0]
        self.assertEqual(eq_line["id"], "r1")
        self.assertEqual(eq_line["model"], "M1")
        self.assertIs(eq_line["within_hours"], True)
        self.assertAlmostEqual(eq_line["usage_hours_at_n"], 0.5, places=4)
        self.assertAlmostEqual(r["validation"]["feasibility"]["cost"]["total"], 65.0, places=2)
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_unknown_output_contract_field_is_null_with_note(self):
        case = load_demo()
        case = copy.deepcopy(case)
        case["output_contract"] = {"case_id": "id", "mystery_field": "cannot map automatically", "plan": "plan object"}
        r = L.solve_case(case)
        self.assertIn("mystery_field", r)
        self.assertIsNone(r["mystery_field"])
        self.assertTrue(any(n["field"] == "mystery_field" for n in r["contract_mapping_notes"]))
        self.assertEqual(r["plan"], r["revised_plan"])
        self.assertTrue(any("mystery_field" in u for u in r["uncertainty"]))

    def test_list_output_contract(self):
        case = copy.deepcopy(load_demo())
        case["output_contract"] = ["case_id", "revised_plan", "status"]
        r = L.solve_case(case)
        for f in case["output_contract"]:
            self.assertIn(f, r)

    def test_parallel_step_time_uses_max(self):
        plan = base_plan(
            steps=[{"id": "A", "name": "pipette", "duration_min": 10, "per_sample_min": 1, "parallel_group": "g1"},
                   {"id": "B", "name": "incubate", "duration_min": 20, "per_sample_min": 2, "parallel_group": "g1"},
                   {"id": "C", "name": "read", "duration_min": 5, "per_sample_min": 1}],
        )
        case = self._case(plan, synthetic_resource_contract())
        ctx = L.extract_context(case)
        norm = L.normalize_plan(plan, ("plan",), 0)
        feas = L.feasibility(norm, ctx)
        self.assertAlmostEqual(feas["time"]["fixed_min"], 25.0, places=4)
        self.assertAlmostEqual(feas["time"]["per_sample_min"], 3.0, places=4)
        self.assertAlmostEqual(feas["time"]["total_min"], 25.0 + 3.0 * 50, places=4)

    def test_unit_mismatch_minor(self):
        plan = base_plan(parameters=[
            {"name": "temperature_c", "value": 37, "unit": "nm", "equipment": "eq-inc", "basis": "manual"}])
        case = self._case(plan, synthetic_resource_contract())
        ctx = L.extract_context(case)
        norm = L.normalize_plan(plan, ("plan",), 0)
        codes = {d["code"] for d in L.audit_plan(norm, ctx)}
        self.assertIn("P7", codes)
        plan2 = base_plan(parameters=[
            {"name": "temperature_c", "value": 37, "unit": "C", "equipment": "eq-inc", "basis": "manual"}])
        norm2 = L.normalize_plan(plan2, ("plan",), 0)
        codes2 = {d["code"] for d in L.audit_plan(norm2, ctx)}
        self.assertNotIn("P7", codes2)

    def test_parse_helpers(self):
        self.assertEqual(L.parse_range("25-45"), [25.0, 45.0])
        self.assertEqual(L.parse_range("400-700 nm"), [400.0, 700.0])
        self.assertEqual(L.parse_range("25 to 45"), [25.0, 45.0])
        self.assertEqual(L.parse_range({"min": 1, "max": 9}), [1, 9])
        self.assertIsNone(L.parse_range("no range here"))
        self.assertEqual(L.parse_hours("2 days")[0], 16.0)
        self.assertTrue(L.parse_hours("2 days")[1])
        self.assertEqual(L.parse_hours(30)[0], 30.0)
        self.assertEqual(L.parse_minutes("1.5 h"), 90.0)
        self.assertEqual(L.parse_minutes("45 min"), 45.0)

    def test_resource_scan_skips_plan_material_dicts(self):
        ctx = L.extract_context(load_demo())
        self.assertEqual(len(ctx["resources"]), 12)
        ids = {r["id"] for r in ctx["resources"]}
        self.assertIn("mat-bfc-brandX", ids)
        self.assertNotIn("BFC 底物（品牌X 原装）", ids)


class RobustnessTests(unittest.TestCase):
    def _case(self, plan, contract, **extra):
        case = {
            "case_id": "rob-1",
            "goal": "Check robustness of contract table parsing and revisions",
            "resource_contract": contract,
            "domains": extra.pop("domains", {"temperature_c": [4, 25, 37, 42]}),
            "plans": [plan],
        }
        case.update(extra)
        return case

    def test_separate_price_booking_tables_and_max_booking(self):
        contract = {
            "currency": "USD", "budget_cap": 200, "time_cap_hours": 50, "min_samples": 6,
            "resources": [
                {"id": "eq-reader", "name": "Reader M1", "kind": "equipment", "model": "M1",
                 "range": [400, 700], "range_unit": "nm", "available_hours": 60, "booked_hours": 5},
                {"id": "eq-inc", "name": "Incubator M2", "kind": "equipment", "model": "M2",
                 "range": [25, 45], "range_unit": "degC", "available_hours": 100},
                {"id": "mat-k", "name": "assay kit", "kind": "material", "unit": "reaction", "stock": 100},
            ],
            "prices": {"eq-reader": {"price": 2, "unit": "per_hour"}, "mat-k": 1.5},
            "bookings": [{"resource_id": "eq-reader", "hours": 40},
                         {"resource_id": "eq-reader", "start": "09:00", "end": "11:00"}],
        }
        case = self._case(base_plan(sample_size=20), contract)
        ctx = L.extract_context(case)
        res = {r["id"]: r for r in ctx["resources"]}
        self.assertEqual(res["eq-reader"]["price"], 2.0)
        self.assertEqual(res["eq-reader"]["price_unit"], "per_hour")
        self.assertEqual(res["eq-reader"]["booked_hours"], 42.0)
        self.assertEqual(res["eq-reader"]["available_effective_hours"], 18.0)
        self.assertEqual(res["mat-k"]["price"], 1.5)
        self.assertTrue(any("booking" in a for a in ctx["assumptions"]))
        r = L.solve_case(case)
        self.assertEqual(r["status"], "complete")
        eq = r["validation"]["feasibility"]["equipment"][0]
        self.assertEqual(eq["available_effective_hours"], 18.0)
        self.assertIs(eq["within_hours"], True)
        self.assertAlmostEqual(r["validation"]["feasibility"]["cost"]["total"], 31.5, places=2)
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_day_rate_and_day_time_cap_keys(self):
        contract = {
            "currency": "USD", "max_total_cost_usd": 500, "max_lab_days": 2, "min_samples_per_plan": 6,
            "resources": [
                {"id": "eq-reader", "name": "Reader M1", "kind": "equipment", "model": "M1",
                 "range": [400, 700], "range_unit": "nm", "price": 80, "price_unit": "per_day",
                 "hours_per_day": 8, "available_hours": 100},
                {"id": "mat-k", "name": "assay kit", "kind": "material", "price": 1, "unit": "reaction", "stock": 1000},
            ],
        }
        case = self._case(base_plan(sample_size=20, steps=[
            {"id": "S1", "name": "read plate", "duration_min": 30, "per_sample_min": 1, "equipment": "eq-reader"}]), contract)
        ctx = L.extract_context(case)
        res = {r["id"]: r for r in ctx["resources"]}
        self.assertAlmostEqual(res["eq-reader"]["price"], 10.0, places=6)
        self.assertEqual(res["eq-reader"]["price_unit"], "per_hour")
        self.assertEqual(ctx["budget_cap"], 500.0)
        self.assertEqual(ctx["time_cap_hours"], 16.0)
        self.assertEqual(ctx["min_samples"], 6)
        self.assertTrue(any("per day converted" in a for a in ctx["assumptions"]))
        self.assertTrue(any("8 lab hours" in a for a in ctx["assumptions"]))
        r = L.solve_case(case)
        self.assertEqual(r["status"], "complete")
        self.assertAlmostEqual(r["validation"]["feasibility"]["time"]["total_hours"], 50.0 / 60.0, places=4)
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_below_min_sample_size_is_raised(self):
        contract = synthetic_resource_contract(stock=10000, budget=100000, hours=500)
        case = self._case(base_plan(sample_size=3), contract)
        r = L.solve_case(case)
        self.assertEqual(r["revised_plan"]["sample_size"], 6)
        ch = [c for c in r["changes"] if c["code"] == "T0" and c["location"] == "sample_size"]
        self.assertEqual(len(ch), 1)
        self.assertEqual((ch[0]["before"], ch[0]["after"]), (3, 6))
        self.assertTrue(ch[0]["needs_confirmation"])
        self.assertEqual(r["status"], "complete")
        self.assertIs(r["validation"]["checks"]["sample_size_meets_min"], True)
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_out_of_stock_material_uses_available_substitute(self):
        contract = synthetic_resource_contract(stock=10000, budget=100000, hours=500)
        contract["resources"].append({"id": "mat-k2", "name": "kit alt", "kind": "material", "price": 1.2,
                                      "unit": "reaction", "stock": 500, "substitute": "mat-k3"})
        contract["resources"].append({"id": "mat-k3", "name": "kit expired", "kind": "material", "price": 0.9,
                                      "unit": "reaction", "stock": 500, "status": "expired"})
        contract["resources"][1]["status"] = "out_of_stock"
        contract["resources"][1]["substitute"] = ["mat-k3", "mat-k2"]
        plan = base_plan(sample_size=20, materials=[
            {"resource_id": "mat-k", "per_sample": True, "qty_per_sample": 1, "substitute": "mat-k3"}])
        case = self._case(plan, contract)
        ctx = L.extract_context(case)
        p = L.normalize_plan(plan, ("plans", "0"), 0)
        revised, changes, infeasible = L.revise_plan(p, ctx)
        self.assertEqual(revised["materials"][0]["resource_id"], "mat-k2")
        self.assertFalse(infeasible)
        self.assertIn("M2", [c["code"] for c in changes])

    def test_decision_criteria_defect_and_confirmations(self):
        plan = base_plan()
        plan.pop("decision_criteria")
        case = self._case(plan, synthetic_resource_contract())
        ctx = L.extract_context(case)
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        defects = L.audit_plan(norm, ctx)
        self.assertIn("D1", {d["code"] for d in defects if d["severity"] == "minor"})
        self.assertNotIn("D1", {d["code"] for d in defects if d["severity"] in ("major", "blocking")})
        r = L.solve_case(case)
        self.assertEqual(r["status"], "complete")
        self.assertIn("D1", {d["code"] for d in r["validation"]["remaining_defects"]})
        self.assertIs(r["validation"]["checks"]["decision_criteria_present"], False)
        self.assertTrue(any(c.get("category") == "expert" and "判读" in c.get("item", "") for c in r["confirmations"]))
        self.assertTrue(any("decision_criteria" in u for u in r["uncertainty"]))
        report = L.verify_result(r, case)
        self.assertTrue(report["ok"], report["errors"])
        chk = [c for c in report["checks"] if c["name"] == "decision_criteria"][0]
        self.assertFalse(chk["ok"])
        self.assertTrue(chk.get("advisory"))

    def test_non_numeric_parameter_without_domain_is_minor_p6(self):
        plan = base_plan(parameters=[{"name": "medium", "value": "RPMI", "unit": "name", "basis": "SOP"}])
        case = self._case(plan, synthetic_resource_contract(), domains={"temperature_c": [4, 25, 37, 42]})
        ctx = L.extract_context(case)
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        defects = L.audit_plan(norm, ctx)
        self.assertNotIn("P2", {d["code"] for d in defects})
        self.assertIn("P6", {d["code"] for d in defects if d["severity"] == "minor"})
        r = L.solve_case(case)
        self.assertEqual(r["status"], "complete")
        report = L.verify_result(r, case)
        self.assertTrue(report["ok"], report["errors"])
        chk = [c for c in report["checks"] if c["name"] == "parameter_values_numeric_or_domain"][0]
        self.assertIs(chk["ok"], False)
        self.assertIs(chk["advisory"], True)

    def test_chinese_roles_and_domain_lookup(self):
        plan = base_plan(
            variables=[
                {"name": "剂量", "role": "自变量", "unit": "uM", "method": "梯度加样", "range": [0, 10]},
                {"name": "活性", "role": "因变量", "unit": "%", "method": "荧光读数", "range": [0, 120]},
                {"name": "蛋白浓度", "role": "混杂因素", "unit": "mg/mL", "method": "BCA", "range": [0.1, 0.5]},
            ],
            controls=[
                {"name": "空白", "type": "阴性对照", "material": "mat-k"},
                {"name": "抑制剂", "type": "阳性对照", "material": "mat-k"},
            ],
            parameters=[{"name": "温度", "value": 50, "unit": "degC", "equipment": "eq-inc", "basis": "manual"}],
            sample_size=25,
        )
        case = self._case(plan, synthetic_resource_contract(),
                          domains={"温度": [4, 25, 37, 42], "样本量": [6, 12, 24, 48]})
        ctx = L.extract_context(case)
        self.assertEqual(L.lookup_domain(ctx, "温度")["values"], [4, 25, 37, 42])
        self.assertEqual(L.lookup_sample_size_domain(ctx)["values"], [6, 12, 24, 48])
        r = L.solve_case(case)
        self.assertEqual(r["revised_plan"]["sample_size"], 24)
        params = {p["name"]: p for p in r["revised_plan"]["parameters"]}
        self.assertEqual(params["温度"]["value"], 42)
        roles = {v["name"]: v["role"] for v in r["revised_plan"]["variables"]}
        self.assertEqual(roles["剂量"], "independent")
        self.assertEqual(roles["活性"], "dependent")
        self.assertEqual(roles["蛋白浓度"], "confounder")
        self.assertEqual({c["type"] for c in r["revised_plan"]["controls"]}, {"negative", "positive"})
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_extended_output_contract_mappings(self):
        case = copy.deepcopy(load_demo())
        case["output_contract"] = {
            "case_id": "id", "decision_criteria": "criteria", "assumptions": "assumptions",
            "limitations": "limitations", "safety_confirmations": "safety items",
            "version_history": "history", "rationale": "why selected", "plan_id": "id",
            "mystery_field": "still unmapped",
        }
        r = L.solve_case(case)
        self.assertTrue(r["decision_criteria"])
        self.assertTrue(r["safety_confirmations"])
        self.assertTrue(r["version_history"])
        self.assertTrue(r["rationale"])
        self.assertEqual(r["plan_id"], r["revised_plan"]["plan_id"])
        self.assertIsNone(r["mystery_field"])
        self.assertTrue(any(n["field"] == "mystery_field" for n in r["contract_mapping_notes"]))
        self.assertFalse(any(n["field"] in ("decision_criteria", "assumptions", "safety_confirmations")
                             for n in r["contract_mapping_notes"]))
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_verify_requires_uncertainty_and_safety_and_valid_status(self):
        case = load_demo()
        r = L.solve_case(case)
        bad = copy.deepcopy(r)
        bad["uncertainty"] = []
        rep = L.verify_result(bad, case)
        self.assertFalse(rep["ok"])
        self.assertTrue(any("uncertainty" in e for e in rep["errors"]))
        bad2 = copy.deepcopy(r)
        bad2["confirmations"] = [c for c in bad2["confirmations"] if c.get("category") != "safety"]
        rep2 = L.verify_result(bad2, case)
        self.assertFalse(rep2["ok"])
        self.assertTrue(any("safety" in e for e in rep2["errors"]))
        bad3 = copy.deepcopy(r)
        bad3["status"] = "approved"
        rep3 = L.verify_result(bad3, case)
        self.assertFalse(rep3["ok"])
        self.assertTrue(any("invalid status" in e for e in rep3["errors"]))

    def test_inspect_input_files_and_solve_inputs_observed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            case_path = tmp / "case.json"
            case_path.write_text(json.dumps(load_demo(), ensure_ascii=False), encoding="utf8")
            (tmp / "notes.txt").write_text("protocol notes", encoding="utf8")
            ins = cli(["inspect", str(case_path)])
            info = json.loads(ins.stdout)
            names = [f["name"] for f in info["input_files"]]
            self.assertIn("case.json", names)
            self.assertIn("notes.txt", names)
            self.assertEqual(info["candidate_plans"][0]["decision_criteria_count"], 3)
            out = tmp / "out" / "result.json"
            r = cli(["solve", str(case_path), "--out", str(out)])
            self.assertEqual(r.returncode, 0, r.stderr)
            result = json.loads(out.read_text(encoding="utf8"))
            names2 = [f["name"] for f in result["inputs_observed"]["input_files"]]
            self.assertIn("notes.txt", names2)


    def test_output_contract_not_scanned_as_source_and_dict_sources_kept(self):
        case = self._case(base_plan(sample_size=24), synthetic_resource_contract(), sources={
            "S1": {"id": "S1", "title": "Assay SOP", "locator": "SOP p.3", "quote": "incubate at 37 C for 30 min"},
            "S2": {"id": "S2", "title": "Reader manual", "locator": "manual p.4", "quote": "wavelength range 400-700 nm"},
        })
        case["output_contract"] = {"case_id": "id", "summary": "brief summary text", "notes": "free notes"}
        ctx = L.extract_context(case)
        self.assertEqual(sorted(s["id"] for s in ctx["sources"]), ["S1", "S2"])
        self.assertFalse(any("output_contract" in s["locator_path"] for s in ctx["sources"]))
        case2 = self._case(base_plan(sample_size=24), synthetic_resource_contract(), sources=[
            {"id": "S1", "title": "Long source", "locator": "p.1", "quote": "q" * 9000}])
        ctx2 = L.extract_context(case2)
        self.assertEqual(len(ctx2["sources"][0]["quote"]), 4000)

    def test_hypothesis_dict_metadata_not_extracted_as_text(self):
        plan = base_plan(
            sample_size=24,
            hypothesis={"statement_text": "Compound X lowers enzyme activity versus vehicle in a dose dependent manner",
                        "id": "H1", "source": "S1", "locator": "SOP p.2"},
            decision_criteria=[{"id": "D-1", "source": "S1", "text": "positive control below 40 percent"}],
        )
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        self.assertEqual(norm["hypothesis"], ["Compound X lowers enzyme activity versus vehicle in a dose dependent manner"])
        self.assertEqual(norm["decision_criteria"], ["positive control below 40 percent"])

    def test_min_sample_volume_key_is_not_misread_as_min_samples(self):
        contract = synthetic_resource_contract()
        contract.pop("min_samples")
        plan = base_plan(sample_size=24, min_sample_volume_uL=200)
        case = self._case(plan, contract)
        case["min_sample_volume_uL"] = 200
        ctx = L.extract_context(case)
        self.assertIsNone(ctx["min_samples"])
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        self.assertIsNone(norm["min_samples"])

    def test_allowed_list_violation_is_major_p3_and_snapped(self):
        plan = base_plan(
            sample_size=24,
            parameters=[{"name": "temperature_c", "value": 37, "unit": "degC", "equipment": "eq-inc", "basis": "manual"},
                        {"name": "plate_type", "value": "black", "unit": "type", "basis": "SOP",
                         "allowed": ["clear", "white"]}],
        )
        case = self._case(plan, synthetic_resource_contract())
        ctx = L.extract_context(case)
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        defects = L.audit_plan(norm, ctx)
        self.assertIn("P3", {d["code"] for d in defects if d["severity"] == "major"})
        self.assertNotIn("P2", {d["code"] for d in defects})
        r = L.solve_case(case)
        params = {x["name"]: x for x in r["revised_plan"]["parameters"]}
        self.assertIn(params["plate_type"]["value"], ["clear", "white"])
        self.assertEqual(r["status"], "complete")
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_comparison_contract_field_includes_ranking_and_audits(self):
        case = copy.deepcopy(load_demo())
        case["output_contract"] = {"case_id": "id", "comparison": "compare candidates"}
        r = L.solve_case(case)
        self.assertEqual(set(r["comparison"].keys()), {"ranking", "candidate_audits"})
        self.assertEqual(len(r["comparison"]["candidate_audits"]), 3)
        self.assertEqual(len(r["comparison"]["ranking"]), 3)
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_below_min_is_error_only_when_status_complete(self):
        contract = synthetic_resource_contract(stock=3, budget=100000, hours=500)
        case = self._case(base_plan(sample_size=300), contract)
        r = L.solve_case(case)
        self.assertEqual(r["status"], "partial")
        small = copy.deepcopy(r)
        small["revised_plan"]["sample_size"] = 3
        rep = L.verify_result(small, case)
        self.assertTrue(rep["ok"], rep["errors"])
        chk = [c for c in rep["checks"] if c["name"] == "sample_size_min"][0]
        self.assertIs(chk["ok"], False)
        self.assertIs(chk["advisory"], True)
        bad = copy.deepcopy(small)
        bad["status"] = "complete"
        rep2 = L.verify_result(bad, case)
        self.assertFalse(rep2["ok"])
        self.assertTrue(any("below min_samples" in e for e in rep2["errors"]))

    def test_decision_criteria_aliases_and_chinese_keys(self):
        plan = base_plan(sample_size=24)
        plan.pop("decision_criteria")
        plan["判读标准"] = ["阳性对照低于40%时判定实验成立"]
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        self.assertEqual(norm["decision_criteria"], ["阳性对照低于40%时判定实验成立"])
        plan2 = base_plan(sample_size=24)
        plan2.pop("decision_criteria")
        plan2["decision_rules"] = [{"rule": "positive control below 40 percent"}]
        norm2 = L.normalize_plan(plan2, ("plans", "0"), 0)
        self.assertEqual(norm2["decision_criteria"], ["positive control below 40 percent"])

    def test_time_like_parameter_keys_not_misread_as_cap(self):
        contract = {"currency": "USD", "budget_cap": 100000,
                    "max_incubation_time_min": 45, "max_duration_min": 30, "time_limit_sec": 20,
                    "time_cap_hours": 50, "min_samples": 6,
                    "resources": synthetic_resource_contract()["resources"]}
        ctx = L.extract_context(self._case(base_plan(sample_size=24), contract))
        self.assertEqual(ctx["time_cap_hours"], 50.0)
        self.assertEqual(ctx["time_cap_key"], "time_cap_hours")
        contract2 = {"currency": "USD", "budget_cap": 100000,
                     "max_incubation_time_min": 45, "max_duration_min": 30,
                     "min_samples": 6, "resources": synthetic_resource_contract()["resources"]}
        ctx2 = L.extract_context(self._case(base_plan(sample_size=24), contract2))
        self.assertIsNone(ctx2["time_cap_hours"])

    def test_narrative_budget_and_deadline_text_are_not_used_as_caps(self):
        contract = {"currency": "USD",
                    "budget_rationale": "derived from 3 vendor tiers and two pilot runs",
                    "budget_basis": "covers 2 plates only",
                    "deadline": "2026-12-20",
                    "time_budget_note_x": "spread across 2 days",
                    "min_samples": 6, "resources": synthetic_resource_contract()["resources"]}
        ctx = L.extract_context(self._case(base_plan(sample_size=24), contract))
        self.assertIsNone(ctx["budget_cap"])
        self.assertIsNone(ctx["time_cap_hours"])
        contract2 = {"currency": "USD", "budget_cap": "900 USD", "deadline": "2026-12-20",
                     "time_cap_hours": "2 days", "min_samples": "6 replicates",
                     "resources": synthetic_resource_contract()["resources"]}
        ctx2 = L.extract_context(self._case(base_plan(sample_size=24), contract2))
        self.assertEqual(ctx2["budget_cap"], 900.0)
        self.assertEqual(ctx2["time_cap_hours"], 16.0)
        self.assertEqual(ctx2["min_samples"], 6)

    def test_output_contract_budget_and_time_text_not_used(self):
        case = self._case(base_plan(sample_size=24), synthetic_resource_contract())
        case["output_contract"] = {
            "case_id": "id",
            "validation": {
                "budget": "report 900 USD projected spend",
                "time": "deadline 2026-12-20 within 30 days",
                "max_hours": 999,
            },
            "domains": {"temperature_c": [4, 25]},
        }
        ctx = L.extract_context(case)
        self.assertEqual(ctx["budget_cap"], 100000.0)
        self.assertEqual(ctx["time_cap_hours"], 500.0)
        self.assertEqual(ctx["domains"]["temperature_c"]["values"], [4, 25, 37, 42])

    def test_short_decision_criteria_dict_text_is_kept(self):
        plan = base_plan(sample_size=24, decision_criteria=[{"id": "D-1", "text": "n >= 24"}, {"D-2": "CV < 20%"}])
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        self.assertIn("n >= 24", norm["decision_criteria"])
        self.assertIn("CV < 20%", norm["decision_criteria"])

    def test_locator_only_nested_dict_is_not_turned_into_source(self):
        case = self._case(base_plan(sample_size=24), synthetic_resource_contract())
        case["parameter_notes"] = {"temperature_c": {"page": 3, "unit": "degC"}}
        case["evidence"] = {"S1": {"id": "S1", "title": "SOP", "page": 2, "quote": "incubate at 37 C"}}
        ctx = L.extract_context(case)
        ids = sorted(s["id"] for s in ctx["sources"])
        self.assertIn("S1", ids)
        self.assertNotIn("temperature_c", ids)

    def test_step_duration_hour_aliases_are_converted_to_minutes(self):
        plan = base_plan(sample_size=24, steps=[
            {"id": "S1", "name": "incubate", "duration_hours": 1.5, "per_sample_hours": 0.05, "equipment": "eq-reader"},
            {"id": "S2", "name": "read", "duration": "10 min", "per_sample_minutes": 2, "equipment": "eq-reader"},
        ])
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        self.assertAlmostEqual(norm["steps"][0]["duration_min"], 90.0)
        self.assertAlmostEqual(norm["steps"][0]["per_sample_min"], 3.0)
        self.assertAlmostEqual(norm["steps"][1]["duration_min"], 10.0)
        self.assertAlmostEqual(norm["steps"][1]["per_sample_min"], 2.0)

    def test_caps_detected_when_contract_has_bookings(self):
        contract = {
            "currency": "USD", "budget_cap": 200, "time_cap_hours": 50, "min_samples": 6,
            "resources": [
                {"id": "eq-reader", "name": "Reader M1", "kind": "equipment", "model": "M1",
                 "range": [400, 700], "range_unit": "nm", "available_hours": 60, "booked_hours": 5},
                {"id": "mat-k", "name": "assay kit", "kind": "material", "unit": "reaction", "stock": 100},
            ],
            "bookings": [{"resource_id": "eq-reader", "hours": 40}],
        }
        ctx = L.extract_context(self._case(base_plan(sample_size=20), contract))
        self.assertEqual(ctx["budget_cap"], 200.0)
        self.assertEqual(ctx["time_cap_hours"], 50.0)
        self.assertEqual(ctx["min_samples"], 6)
        self.assertEqual(len(ctx["resources"]), 2)
        root = {"case_id": "root-cap", "goal": "Root level caps with a bookings table present",
                "budget_cap": 900, "time_cap_hours": 30, "min_samples": 6,
                "bookings": [{"resource_id": "eq-reader", "hours": 1}]}
        ctx2 = L.extract_context(root)
        self.assertEqual(ctx2["budget_cap"], 900.0)
        self.assertEqual(ctx2["time_cap_hours"], 30.0)
        self.assertEqual(ctx2["resources"], [])

    def test_annotated_and_chinese_cap_forms(self):
        contract = {"currency": "USD", "budget_cap": "不超过 900 USD", "time_cap_hours": "at most 2 days",
                    "min_samples": {"value": 6}, "resources": synthetic_resource_contract()["resources"]}
        ctx = L.extract_context(self._case(base_plan(sample_size=24), contract))
        self.assertEqual(ctx["budget_cap"], 900.0)
        self.assertEqual(ctx["time_cap_hours"], 16.0)
        self.assertEqual(ctx["min_samples"], 6)
        contract2 = {"currency": "USD", "budget_cap": "USD 900 total", "time_cap_hours": {"minutes": 180},
                     "min_samples": "6 replicates", "resources": synthetic_resource_contract()["resources"]}
        ctx2 = L.extract_context(self._case(base_plan(sample_size=24), contract2))
        self.assertEqual(ctx2["budget_cap"], 900.0)
        self.assertEqual(ctx2["time_cap_hours"], 3.0)
        self.assertEqual(ctx2["min_samples"], 6)
        ctx3 = L.extract_context({"case_id": "cn", "goal": "Chinese cap keys for planning case",
                                  "预算上限": 1200, "总时间上限": "3 days", "最少样本量": 8,
                                  "最长孵育时间_分钟": 45, "单次孵育时间上限": 60})
        self.assertEqual(ctx3["budget_cap"], 1200.0)
        self.assertEqual(ctx3["time_cap_hours"], 24.0)
        self.assertEqual(ctx3["min_samples"], 8)
        for bad in ("derived from 3 vendor tiers and two pilot runs", "covers 2 plates only",
                    "spread across 2 days", "report 900 USD projected spend"):
            self.assertFalse(L._value_like_text(bad))
        for good in ("≤ 900 USD", "900 USD (含税)", "at most 6 samples", "不超过 900 元"):
            self.assertTrue(L._value_like_text(good))

    def test_min_samples_forms_and_narratives(self):
        plan = base_plan(sample_size=24)
        plan["min_samples"] = {"value": 6}
        self.assertEqual(L.normalize_plan(plan, ("plans", "0"), 0)["min_samples"], 6)
        plan2 = base_plan(sample_size=24, min_samples="6 samples")
        self.assertEqual(L.normalize_plan(plan2, ("plans", "0"), 0)["min_samples"], 6)
        plan3 = base_plan(sample_size=24, min_samples="covers 2 plates only")
        self.assertIsNone(L.normalize_plan(plan3, ("plans", "0"), 0)["min_samples"])

    def test_plan_owned_allowed_values_do_not_leak_into_global_domains(self):
        plan = base_plan(sample_size=24, parameters=[
            {"name": "temperature_c", "value": 37, "unit": "degC", "equipment": "eq-inc", "basis": "SOP",
             "allowed": [10, 20]}])
        case = self._case(plan, synthetic_resource_contract(),
                          domains={"temperature_c": [4, 25, 37, 42]})
        ctx = L.extract_context(case)
        self.assertEqual(ctx["domains"]["temperature_c"]["values"], [4, 25, 37, 42])
        r = L.solve_case(case)
        self.assertEqual(r["status"], "complete")

    def test_plain_string_sources_are_captured(self):
        case = self._case(base_plan(sample_size=24), synthetic_resource_contract(), sources={
            "S1": "incubate at 37 C for 30 min per assay SOP",
            "S2": "reader manual states 400-700 nm range for this plate",
        }, evidence=["independent pilot note stating background signal below 5 percent"])
        case["output_contract"] = {"case_id": "id", "summary": "free text summary field"}
        ctx = L.extract_context(case)
        ids = sorted(s["id"] for s in ctx["sources"])
        self.assertIn("S1", ids)
        self.assertIn("S2", ids)
        self.assertTrue(any("independent pilot note" in (s["quote"] or "") for s in ctx["sources"]))
        self.assertFalse(any("output_contract" in s["locator_path"] for s in ctx["sources"]))

    def test_step_duration_hour_key_with_minute_text_and_dicts(self):
        plan = base_plan(sample_size=24, steps=[
            {"id": "S1", "name": "inc", "duration_hours": "30 min", "equipment": "eq-reader"},
            {"id": "S2", "name": "inc2", "duration_hours": {"hours": 1.5}, "equipment": "eq-reader"},
            {"id": "S3", "name": "inc3", "duration_hours": {"minutes": 20}, "equipment": "eq-reader"},
        ])
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        self.assertEqual([s["duration_min"] for s in norm["steps"]], [30.0, 90.0, 20.0])
        self.assertEqual(L.parse_minutes({"hours": 2}), 120.0)
        self.assertEqual(L.parse_minutes("0.5 day"), 720.0)

    def test_quantity_strings_in_numeric_domains_and_verify_normalization(self):
        plan = base_plan(sample_size=24, parameters=[
            {"name": "temperature_c", "value": "37 °C", "unit": "degC", "equipment": "eq-inc", "basis": "SOP"}])
        case = self._case(plan, synthetic_resource_contract())
        ctx = L.extract_context(case)
        norm = L.normalize_plan(plan, ("plans", "0"), 0)
        majors = {d["code"] for d in L.audit_plan(norm, ctx) if d["severity"] in ("major", "blocking")}
        self.assertNotIn("P3", majors)
        r = L.solve_case(case)
        self.assertEqual(r["status"], "complete")
        self.assertTrue(L.verify_result(r, case)["ok"])
        relaxed = copy.deepcopy(r)
        relaxed["revised_plan"]["parameters"] = [{"name": "temperature_c", "value": "37 °C", "unit": "degC"}]
        relaxed["revised_plan"]["sample_size"] = "24 samples"
        rep = L.verify_result(relaxed, case)
        self.assertTrue(rep["ok"], rep["errors"])

    def test_plan_branch_contract_fields_and_cjk_fields(self):
        case = copy.deepcopy(load_demo())
        case["output_contract"] = {
            "case_id": "id", "plan_audit": "candidate audit", "plan_validation": "validation",
            "plan_changes": "change log", "revision_plan": "revised plan",
            "最终方案": "final plan", "判读标准": "decision rules", "状态": "status", "未知中文": "mystery",
        }
        r = L.solve_case(case)
        m = r["output_contract_fields"]
        self.assertEqual(m["plan_audit"], r["candidate_audits"])
        self.assertEqual(m["plan_validation"], r["validation"])
        self.assertEqual(m["plan_changes"], r["changes"])
        self.assertEqual(m["revision_plan"], r["revised_plan"])
        self.assertEqual(m["最终方案"], r["revised_plan"])
        self.assertEqual(m["状态"], r["status"])
        self.assertTrue(m["判读标准"])
        self.assertIsNone(m["未知中文"])
        self.assertTrue(any(n["field"] == "未知中文" for n in r["contract_mapping_notes"]))
        self.assertTrue(L.verify_result(r, case)["ok"])

    def test_resource_table_aliases_and_day_rate_key(self):
        contract = {
            "currency": "USD", "budget_cap": 500, "time_cap_hours": 50, "min_samples": 6,
            "resources": [
                {"id": "eq-reader", "name": "Reader M1", "kind": "equipment", "model": "M1",
                 "range": [400, 700], "range_unit": "nm", "day_rate": 80, "hours_per_day": 8,
                 "available_hours": 100},
                {"id": "mat-k", "name": "assay kit", "kind": "material", "unit": "reaction", "stock": 1000},
            ],
            "pricing_table": {"assay kit": {"price": 1.5, "unit": "per_reaction"}},
            "slots": [{"equipment_name": "Reader M1", "hours": 20}],
        }
        case = self._case(base_plan(sample_size=20), contract)
        ctx = L.extract_context(case)
        res = {r["id"]: r for r in ctx["resources"]}
        self.assertAlmostEqual(res["eq-reader"]["price"], 10.0, places=6)
        self.assertEqual(res["eq-reader"]["price_unit"], "per_hour")
        self.assertEqual(res["eq-reader"]["booked_hours"], 20.0)
        self.assertEqual(res["eq-reader"]["available_effective_hours"], 80.0)
        self.assertEqual(res["mat-k"]["price"], 1.5)
        r = L.solve_case(case)
        self.assertTrue(L.verify_result(r, case)["ok"])

class CliTests(unittest.TestCase):
    def test_cli_solve_inspect_audit_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            case_path = tmp / "case.json"
            case_path.write_text(json.dumps(load_demo(), ensure_ascii=False), encoding="utf8")
            out = tmp / "out" / "result.json"
            work = tmp / "work"
            r = cli(["solve", str(case_path), "--out", str(out), "--work", str(work)])
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            summary = json.loads(r.stdout)
            self.assertEqual(summary["status"], "complete")
            self.assertTrue(out.is_file())
            self.assertTrue((tmp / "out" / "revision_notes.md").is_file())
            result = json.loads(out.read_text(encoding="utf8"))
            self.assertEqual(result["case_id"], "demo-enzyme-inhibition-v1")
            v = cli(["verify", str(out), str(case_path)])
            self.assertEqual(v.returncode, 0, v.stdout + v.stderr)
            self.assertTrue(json.loads(v.stdout)["ok"])
            ins = cli(["inspect", str(case_path)])
            self.assertEqual(ins.returncode, 0, ins.stderr)
            info = json.loads(ins.stdout)
            self.assertEqual(len(info["candidate_plans"]), 3)
            self.assertEqual(len(info["resources"]), 12)
            plans_path = tmp / "plans.json"
            plans_path.write_text(json.dumps(load_demo()["candidate_plans"], ensure_ascii=False), encoding="utf8")
            aud = cli(["audit", str(plans_path), str(case_path)])
            self.assertEqual(aud.returncode, 0, aud.stderr)
            self.assertEqual(len(json.loads(aud.stdout)["audits"]), 3)

    def test_cli_malformed_case_writes_failed_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bad = tmp / "bad.json"
            bad.write_text("{not valid json", encoding="utf8")
            out = tmp / "result.json"
            r = cli(["solve", str(bad), "--out", str(out)])
            self.assertEqual(r.returncode, 1)
            result = json.loads(out.read_text(encoding="utf8"))
            self.assertEqual(result["status"], "failed")
            self.assertIn("cannot read case.json", result["error"])
            v = cli(["verify", str(out), str(bad)])
            self.assertEqual(v.returncode, 2)

    def test_cli_missing_case_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out = tmp / "result.json"
            r = cli(["solve", str(tmp / "missing.json"), "--out", str(out)])
            self.assertEqual(r.returncode, 1)
            self.assertEqual(json.loads(out.read_text(encoding="utf8"))["status"], "failed")

    def test_failed_result_with_matching_case_id_verifies(self):
        case = load_demo()
        fr = L.failed_result(case["case_id"], "synthetic failure for test")
        self.assertEqual(fr["status"], "failed")
        self.assertTrue(L.verify_result(fr, case)["ok"])

    def test_demo_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo-out"
            r = cli(["demo", str(out)])
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            comp = json.loads(r.stdout)
            self.assertTrue(comp["verify_ok"])
            self.assertEqual(comp["skill_revised_plan"]["rubric_score"], 100)
            self.assertEqual(comp["naive_first_candidate_verbatim"]["rubric_score"], 50)
            self.assertTrue((out / "result.json").is_file())
            self.assertTrue((out / "revision_notes.md").is_file())
            self.assertTrue((out / "comparison.md").is_file())


if __name__ == "__main__":
    unittest.main()
