"""Tests for the research-novelty skill (synthetic demo data only)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skills" / "research-novelty"
SCRIPTS = ROOT / "scripts"
ASSETS = ROOT / "assets"
sys.path.insert(0, str(SCRIPTS))

import nv_audit  # noqa: E402
import nv_model  # noqa: E402
import nv_result  # noqa: E402
import nv_text  # noqa: E402


def run_cli(*args):
    cmd = [sys.executable, "-B", str(SCRIPTS / "novelty.py")] + [str(a) for a in args]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")


def load_asset(name):
    return json.loads((ASSETS / name).read_text(encoding="utf-8"))


class DemoMixin:
    def make_demo(self, tmp):
        cp = run_cli("demo", tmp)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        out = Path(tmp)
        data = {"stdout": cp.stdout}
        for name in ("analysis", "result", "verification", "comparison", "report"):
            if name == "report":
                data[name] = (out / "report.md").read_text(encoding="utf-8")
            else:
                data[name] = json.loads((out / (name + ".json")).read_text(encoding="utf-8"))
        return data


class TextLayerTests(unittest.TestCase):
    def test_tokens_and_similarity_bounds(self):
        toks = nv_text.tokens("稀疏注意力 Sparse Attention a v2")
        self.assertIn("稀疏", toks)
        self.assertIn("attention", toks)
        self.assertNotIn("a", toks)
        self.assertNotIn("稀疏注意力", toks)
        idf, n_docs = nv_text.build_idf([nv_text.tokens("稀疏注意力 负荷预测"), nv_text.tokens("图神经网络 负荷")])
        self.assertEqual(n_docs, 2)
        exact = nv_text.similarity("稀疏注意力负荷预测", "稀疏注意力负荷预测方法", "", idf, n_docs)
        other = nv_text.similarity("量子退火组合优化", "稀疏注意力负荷预测方法", "", idf, n_docs)
        self.assertGreater(exact, 0.8)
        self.assertLess(other, 0.2)
        self.assertEqual(nv_text.similarity("", "标题", "正文", idf, n_docs), 0.0)
        self.assertTrue(0.0 <= other <= exact <= 1.0)

    def test_quote_found_normalizes_whitespace_only(self):
        src = "实验显示 pinball loss 相对 LSTM 基线降低 11%。"
        self.assertTrue(nv_text.quote_found(src, "pinball  loss\n相对 LSTM 基线降低 11%"))
        self.assertFalse(nv_text.quote_found(src, "稀疏注意力将 pinball loss 降低 12%"))
        self.assertFalse(nv_text.quote_found("", "任何引文"))
        self.assertFalse(nv_text.quote_found(src, "   "))

    def test_polarity_and_claim_type_rules(self):
        self.assertEqual(nv_text.polarity("pinball loss 改善 9%"), 1)
        self.assertEqual(nv_text.polarity("稀疏注意力相对持久性基线没有显著提升"), -1)
        self.assertEqual(nv_text.polarity("pinball loss 改善 9%", explicit=False), -1)
        self.assertEqual(nv_text.polarity("普通描述文字"), 0)
        self.assertEqual(nv_text.claim_type("提出稀疏注意力模块"), ("method", "cue:提出"))
        self.assertEqual(nv_text.claim_type("构建首个公开数据集"), ("data", "cue:数据集"))
        self.assertEqual(nv_text.claim_type("首次将方法应用于校园场景")[0], "scenario_transfer")
        self.assertEqual(nv_text.claim_type("修正高噪声下必然提升的结论"), ("conclusion_revision", "cue:修正"))
        self.assertEqual(nv_text.claim_type("任意文本", "method"), ("method", "explicit"))
        self.assertEqual(nv_text.claim_type("任意文本"), ("unspecified", "no_cue"))

    def test_screening_and_cue_helpers(self):
        self.assertEqual(nv_text.screen_hit("校园微电网负荷预测", ["微电网", "负荷", "居民楼"]), ["微电网", "负荷"])
        self.assertEqual(nv_text.assumption_cue("假设无需现场传感器即可完成验证"), "假设")
        self.assertEqual(nv_text.assumption_cue("团队直接拥有全部数据"), "")
        self.assertIn("证伪", nv_text.cue_snippet("falsification", "若 pinball loss 不低于 8% 则该设想被证伪"))
        self.assertEqual(nv_text.premise_category("单张 16GB GPU 训练", "compute"), ("compute", "explicit"))
        self.assertEqual(nv_text.premise_category("团队具备开发经验"), ("personnel", "cue:团队"))
        self.assertEqual(nv_text.premise_category("周期覆盖若干阶段"), ("time", "cue:周期"))


class ModelLayerTests(unittest.TestCase):
    def test_normalize_aliases_dict_sources_and_contract(self):
        raw = {
            "caseId": "T-ALIAS",
            "task": "示范",
            "idea": {
                "research_question": "针对校园微电网负荷预测，与 LSTM 基线相比，预期 pinball loss 降低 8%，若不降低则证伪。",
                "components": {"variables": "pinball loss"},
            },
            "papers": {
                "P1": {"title": "稀疏注意力负荷预测", "abstract": "实验显示 pinball loss 降低 11%。",
                       "fields": {"method": "稀疏注意力"}}
            },
            "records": [{"id": "R1", "source": "P1", "quote": "pinball loss 降低 11%", "locator": "sec1", "field": "gain"}],
            "claims": {"C1": {"text": "提出稀疏注意力方法",
                              "refs": [{"source": "P1", "quote": "pinball loss 降低 11%", "locator": "sec1"}]}},
            "premises": ["团队具备概率预测经验"],
            "inclusion_criteria": "微电网, 负荷",
            "output_contract": {"required_fields": ["case_id", "novelty_audit", "summary"]},
        }
        case = nv_model.normalize_case(raw)
        self.assertEqual(case["case_id"], "T-ALIAS")
        self.assertEqual([s["id"] for s in case["sources"]], ["P1"])
        self.assertEqual([c["id"] for c in case["claims"]], ["C1"])
        self.assertEqual(len(case["premises"]), 1)
        self.assertEqual(case["scope"]["include_keywords"], ["微电网", "负荷"])
        self.assertEqual(case["contract"]["required_fields"], ["case_id", "novelty_audit", "summary"])
        self.assertEqual(case["mapping"]["case_id"], "caseId")
        self.assertEqual(case["mapping"]["sources"], "papers")
        self.assertEqual(case["mapping"]["claims"], "claims")
        self.assertEqual(case["mapping"]["proposal"], "idea")
        self.assertIn(len(case["sources"][0]["passages"]), (1, 2))

    def test_normalize_duplicate_ids_missing_fields_and_bad_shapes(self):
        raw = {
            "sources": [{"id": "S1", "text": "负荷预测 稀疏注意力"}],
            "claims": [{"id": "C1", "text": "提出方法"}, {"id": "C1", "text": "提出另一方法"}],
            "premises": [{"id": "P1", "text": "假设可以完成"}],
        }
        case = nv_model.normalize_case(raw)
        self.assertEqual(case["case_id"], "")
        self.assertEqual([c["id"] for c in case["claims"]], ["C1", "C1_2"])
        codes = [i["code"] for i in case["issues"]]
        self.assertIn("MISSING_CASE_ID", codes)
        self.assertIn("MISSING_PROPOSAL", codes)
        self.assertIn("DUPLICATE_CLAIM_ID", codes)
        with self.assertRaises(nv_model.InputError):
            nv_model.normalize_case([])
        with self.assertRaises(nv_model.InputError):
            nv_model.normalize_case({"case_id": "x"})
        with self.assertRaises(nv_model.InputError):
            nv_model.normalize_case({"sources": "not-a-list"})
        self.assertIn("sources must be", str(self._raise_input(lambda: nv_model.normalize_case({"sources": 3}))))

    @staticmethod
    def _raise_input(fn):
        try:
            fn()
        except nv_model.InputError as exc:
            return str(exc)
        return ""

    def test_contract_extraction_from_list_and_load_json_utf8(self):
        raw = {
            "case_id": "T-C",
            "sources": [{"id": "S1", "text": "内容"}],
            "output_contract": ["case_id", "status", "summary"],
        }
        case = nv_model.normalize_case(raw)
        self.assertEqual(case["contract"]["required_fields"], ["case_id", "status", "summary"])
        self.assertTrue(case["contract"]["present"])
        with tempfile.TemporaryDirectory() as tmp:
            bom = Path(tmp) / "bom.json"
            bom.write_bytes(b"\xef\xbb\xbf" + json.dumps({"case_id": "B"}, ensure_ascii=False).encode("utf-8"))
            self.assertEqual(nv_model.load_json(bom)["case_id"], "B")
            bad_utf = Path(tmp) / "bad_utf.json"
            bad_utf.write_bytes(b"\xff\xfe{")
            with self.assertRaises(nv_model.InputError) as ctx:
                nv_model.load_json(bad_utf)
            self.assertIn("not valid UTF-8", str(ctx.exception))
            bad_json = Path(tmp) / "bad.json"
            bad_json.write_text("{broken", encoding="utf-8")
            with self.assertRaises(nv_model.InputError) as ctx2:
                nv_model.load_json(bad_json)
            self.assertIn("invalid JSON", str(ctx2.exception))
            with self.assertRaises(nv_model.InputError):
                nv_model.load_json(Path(tmp) / "missing.json")

class AuditLayerTests(DemoMixin, unittest.TestCase):
    def test_demo_novelty_verdicts_and_scope_caveat(self):
        labels = load_asset("labels_demo.json")
        with tempfile.TemporaryDirectory() as tmp:
            data = self.make_demo(tmp)
        analysis = data["analysis"]
        claims = {c["claim_id"]: c for c in analysis["novelty_assessment"]["claims"]}
        got = {cid: c["verdict"] for cid, c in claims.items()}
        self.assertEqual(got, labels["claims"])
        caveat = analysis["novelty_assessment"]["scope_caveat"]
        self.assertIn("不等于全球首创", caveat)
        for cid in ("C5", "C6"):
            self.assertEqual(claims[cid]["caveat"], caveat)
            self.assertTrue(claims[cid]["boundary_note"])
            self.assertIn("给定", claims[cid]["boundary_note"])
        self.assertTrue(claims["C1"]["contested"])
        self.assertTrue(claims["C4"]["contested"])
        self.assertFalse(claims["C2"]["contested"])
        self.assertFalse(claims["C5"]["contested"])
        self.assertEqual(sorted(g["claim_id"] for g in analysis["research_gaps"]), ["C5", "C6"])
        self.assertEqual(analysis["novelty_assessment"]["summary"],
                         {"covered": 3, "partially_covered": 1, "not_found_in_scope": 2, "cannot_determine": 1})
        self.assertEqual(analysis["status"], "partial")
        self.assertTrue(all(r["caveat"] for r in analysis["novelty_assessment"]["claims"]))

    def test_conflicts_retained_both_without_majority(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = self.make_demo(tmp)["analysis"]
        self.assertEqual(len(analysis["conflicts"]), 1)
        conf = analysis["conflicts"][0]
        self.assertEqual(conf["field"], "pinball_loss_improvement")
        self.assertEqual(conf["resolution"], "retained_both_no_average")
        labels = {p["polarity"] for p in conf["positions"]}
        self.assertEqual(labels, {"supports", "opposes"})
        sources = {p["source_id"] for p in conf["positions"]}
        self.assertEqual(sources, {"S01", "S05", "S06"})
        self.assertTrue(any(u["code"] == "CONFLICTING_EVIDENCE" for u in analysis["uncertainties"]))
        contested_claims = sorted(u["refs"][0] for u in analysis["uncertainties"] if u["code"] == "CONTESTED_CLAIM")
        self.assertEqual(contested_claims, ["C1", "C4"])

    def test_premise_statuses_and_downgrade_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = self.make_demo(tmp)["analysis"]
        premises = {p["premise_id"]: p for p in analysis["feasibility"]["premises"]}
        got = {pid: p["status"] for pid, p in premises.items()}
        self.assertEqual(got, load_asset("labels_demo.json")["premises"])
        self.assertEqual(premises["P6"]["verified_evidence"], [])
        self.assertEqual([e["quote_status"] for e in premises["P6"]["rejected_evidence"]], ["mismatch"])
        self.assertEqual(analysis["feasibility"]["verdict"], "blocked_on_unverified_or_unsupported_premises")
        raw = {
            "case_id": "T-PREM",
            "sources": [{"id": "S1", "text": "实验显示训练时间缩短 30%。"}],
            "proposal": {"question": "示范问题"},
            "premises": [
                {"id": "P1", "category": "data", "status": "supported", "text": "有据但引文错",
                 "evidence": [{"source": "S1", "locator": "sec1", "quote": "缩短 50%"}]},
                {"id": "P2", "category": "data", "status": "supported", "text": "声称有据但无引用"},
                {"id": "P3", "category": "compute", "text": "估计 48 小时可完成训练"},
                {"id": "P4", "category": "time", "text": "周期覆盖若干阶段"},
                {"id": "P5", "category": "personnel", "status": "assumption", "text": "假设无需传感器"},
                {"id": "P6", "category": "data", "text": "有据前提",
                 "evidence": [{"source": "S1", "locator": "sec1", "quote": "训练时间缩短 30%"}]},
            ],
        }
        a2 = nv_audit.audit(nv_model.normalize_case(raw))
        st = {p["premise_id"]: p["status"] for p in a2["feasibility"]["premises"]}
        self.assertEqual(st, {"P1": "unverified", "P2": "unsupported", "P3": "assumption",
                              "P4": "unsupported", "P5": "assumption", "P6": "supported_by_material"})
        codes = [i["code"] for i in a2["issues"]]
        self.assertIn("PREMISE_EVIDENCE_UNVERIFIED", codes)
        self.assertIn("PREMISE_SUPPORT_UNGROUNDED", codes)
        self.assertEqual(a2["feasibility"]["status_counts"],
                         {"supported_by_material": 1, "assumption": 2, "unsupported": 2, "unverified": 1})

    def test_quote_issues_mismatch_and_unknown_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = self.make_demo(tmp)
        analysis = data["analysis"]
        bad = {r["evidence_id"]: r["quote_status"] for r in analysis["evidence_matrix"]
               if r["quote_status"] not in ("verified", "locator_only")}
        self.assertEqual(sorted(bad.values()), ["mismatch", "mismatch", "unknown_source"])
        self.assertEqual(bad["E02"], "mismatch")
        self.assertEqual(bad["E03"], "unknown_source")
        c1 = [c for c in analysis["novelty_assessment"]["claims"] if c["claim_id"] == "C1"][0]
        self.assertEqual(len(c1["ref_issues"]), 2)
        codes = {i["code"] for i in analysis["issues"]}
        self.assertTrue({"QUOTE_NOT_FOUND", "UNKNOWN_SOURCE"} <= codes)
        labels = load_asset("labels_demo.json")
        mismatched_rows = [r for r in analysis["evidence_matrix"] if "mismatch" in r["quote_status"]]
        self.assertEqual(len(mismatched_rows), len(labels["quote_issues"]) - 1)
        self.assertEqual(data["verification"]["ok"], True)

    def test_screening_dispositions_and_explicit_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = self.make_demo(tmp)["analysis"]
        got = {r["source_id"]: r["disposition"] for r in analysis["screening"]["records"]}
        self.assertEqual(got, load_asset("labels_demo.json")["screening"])
        self.assertEqual(analysis["screening"]["pool_size"], 6)
        self.assertEqual(analysis["screening"]["counts"],
                         {"included": 6, "excluded": 1, "unclear": 1, "unclassified": 0})
        raw = {
            "case_id": "T-SCREEN",
            "sources": [
                {"id": "S1", "text": "居民楼负荷预测", "decision": "included"},
                {"id": "S2", "text": "居民楼负荷预测"},
                {"id": "S3", "text": "微电网负荷预测", "decision": "excluded"},
            ],
            "scope": {"include_keywords": ["负荷"], "exclude_keywords": ["居民楼"]},
        }
        a2 = nv_audit.audit(nv_model.normalize_case(raw))
        disp = {r["source_id"]: r["disposition"] for r in a2["screening"]["records"]}
        self.assertEqual(disp, {"S1": "included", "S2": "excluded", "S3": "excluded"})
        self.assertEqual(a2["screening"]["pool_size"], 1)

    def test_research_question_testability_and_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = self.make_demo(tmp)["analysis"]
        rq = analysis["research_question"]
        self.assertFalse(rq["testable"])
        self.assertEqual(rq["missing"], ["falsification"])
        self.assertEqual(rq["score"], "4/5")
        self.assertIn("【待补充：可证伪条件】", rq["rewrite"])
        self.assertEqual(rq["components"]["falsification"]["status"], "missing")
        raw = {
            "case_id": "T-Q",
            "sources": [{"id": "S1", "text": "材料"}],
            "proposal": {"question": "完整问题", "components": {
                "object": "对象", "variables": "变量", "baseline": "基线",
                "expected": "预期", "falsification": "若指标不降则证伪"}},
        }
        a2 = nv_audit.audit(nv_model.normalize_case(raw))
        self.assertTrue(a2["research_question"]["testable"])
        self.assertEqual(a2["research_question"]["missing"], [])
        self.assertEqual(a2["research_question"]["score"], "5/5")
        self.assertNotIn("【待补充", a2["research_question"]["rewrite"])

    def test_empty_sources_and_missing_material_edge_cases(self):
        raw = {"case_id": "T-EMPTY", "sources": [], "proposal": {"question": "稀疏注意力是否提升负荷预测？"},
               "claims": [{"id": "C1", "text": "提出新方法"}]}
        a = nv_audit.audit(nv_model.normalize_case(raw))
        self.assertEqual(a["status"], "insufficient_evidence")
        self.assertEqual(a["research_gaps"], [])
        self.assertEqual(a["novelty_assessment"]["claims"][0]["verdict"], "cannot_determine")
        self.assertEqual(a["feasibility"]["verdict"], "cannot_determine")
        self.assertTrue(any(i["code"] == "NO_SOURCES_IN_SCOPE" for i in a["issues"]))
        self.assertTrue(any(u["code"] == "UNDETERMINED_CLAIM" for u in a["uncertainties"]))
        self.assertTrue(any(i["code"] == "NO_PREMISES" for i in a["issues"]))
        raw2 = {"case_id": "T-NOCLAIM", "sources": [{"id": "S1", "text": "微电网负荷预测材料"}],
                "proposal": {"question": "问题"}, "scope": {"include_keywords": ["不存在的词"]}}
        a2 = nv_audit.audit(nv_model.normalize_case(raw2))
        self.assertEqual(a2["screening"]["records"][0]["disposition"], "unclassified")
        self.assertEqual(a2["novelty_assessment"]["claims"], [])
        self.assertTrue(any(i["code"] == "INCLUDE_CRITERIA_UNMATCHED" for i in a2["issues"]))

class ResultContractTests(DemoMixin, unittest.TestCase):
    def test_result_preserves_contract_fields_and_aliases(self):
        case = load_asset("case_demo.json")
        extra = ["question", "comparison_table", "novelty_audit", "evidence_table",
                 "risks_and_uncertainties", "feasibility_notes"]
        case["output_contract"]["required_fields"] = list(case["output_contract"]["required_fields"]) + extra
        with tempfile.TemporaryDirectory() as tmp:
            cpath = Path(tmp) / "case.json"
            cpath.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "out"
            cp = run_cli("run", cpath, out, "--labels", ASSETS / "labels_demo.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            cc = result["contract_check"]
            self.assertEqual(cc["missing"], [])
            self.assertEqual(cc["aliases"], {
                "question": "research_question",
                "comparison_table": "comparison_matrix",
                "novelty_audit": "novelty_assessment",
                "evidence_table": "evidence_matrix",
                "risks_and_uncertainties": "uncertainties",
                "feasibility_notes": "feasibility",
            })
            for alias, canonical in cc["aliases"].items():
                self.assertEqual(result[alias], result[canonical])
            self.assertEqual(result["case_id"], "SYN-NOVELTY-001")
            self.assertEqual(result["output_contract"], case["output_contract"])
            self.assertTrue(result["verification"]["ok"])
            vr = run_cli("validate-result", out / "result.json", cpath)
            self.assertEqual(vr.returncode, 0, vr.stdout + vr.stderr)
            self.assertTrue(json.loads(vr.stdout)["ok"])

    def test_unmappable_contract_field_is_reported(self):
        case = load_asset("case_demo.json")
        case["output_contract"]["required_fields"] = ["case_id", "summary", "funding_statement_xyz"]
        with tempfile.TemporaryDirectory() as tmp:
            cpath = Path(tmp) / "case.json"
            cpath.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "out"
            cp = run_cli("run", cpath, out)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["contract_check"]["missing"], ["funding_statement_xyz"])
            self.assertFalse(result["verification"]["ok"])
            self.assertIn("contract_fields_present", result["verification"]["failed"])
            vr = run_cli("validate-result", out / "result.json", cpath)
            self.assertEqual(vr.returncode, 3)
            report = json.loads(vr.stdout)
            self.assertFalse(report["ok"])
            self.assertIn("contract field missing: funding_statement_xyz", report["errors"])

    def test_verify_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.make_demo(tmp)
            out = Path(tmp)
            ok = run_cli("verify", ASSETS / "case_demo.json", out)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertTrue(json.loads(ok.stdout)["ok"])
            original = json.loads((out / "result.json").read_text(encoding="utf-8"))
            tampered = json.loads(json.dumps(original))
            tampered["case_id"] = "TAMPERED"
            (out / "result.json").write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
            bad = run_cli("verify", ASSETS / "case_demo.json", out)
            self.assertEqual(bad.returncode, 3)
            report = json.loads(bad.stdout)
            self.assertFalse(report["ok"])
            self.assertIn("case_id_matches_input", report["failed"])
            vr = run_cli("validate-result", out / "result.json", ASSETS / "case_demo.json")
            self.assertEqual(vr.returncode, 3)
            self.assertTrue(any("case_id mismatch" in e for e in json.loads(vr.stdout)["errors"]))
            tampered2 = json.loads(json.dumps(original))
            tampered2["novelty_assessment"]["claims"][0]["verdict"] = "not_found_in_scope"
            (out / "result.json").write_text(json.dumps(tampered2, ensure_ascii=False), encoding="utf-8")
            bad2 = run_cli("verify", ASSETS / "case_demo.json", out)
            self.assertEqual(bad2.returncode, 3)
            self.assertIn("novelty_matches_recomputation", json.loads(bad2.stdout)["failed"])

    def test_demo_deterministic_and_example_matches(self):
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            self.make_demo(t1)
            self.make_demo(t2)
            for name in ("result.json", "analysis.json", "verification.json", "comparison.json", "report.md"):
                self.assertEqual((Path(t1) / name).read_bytes(), (Path(t2) / name).read_bytes(), name)
            example = (ASSETS / "example_result.json").read_bytes()
            self.assertEqual(example, (Path(t1) / "result.json").read_bytes())
            self.assertNotIn(b"\r\n", example)
            self.assertFalse(example.startswith(b"\xef\xbb\xbf"))

    def test_cli_error_diagnostics_are_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bad = tmp / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            cp = run_cli("inspect", bad)
            self.assertEqual(cp.returncode, 2)
            self.assertIn("INPUT ERROR:", cp.stderr)
            self.assertIn("invalid JSON", cp.stderr)
            self.assertNotIn("Traceback", cp.stderr)
            arr = tmp / "array.json"
            arr.write_text("[1, 2]", encoding="utf-8")
            cp = run_cli("run", arr, tmp / "out")
            self.assertEqual(cp.returncode, 2)
            self.assertIn("root must be an object", cp.stderr)
            bad_utf = tmp / "bad_utf.json"
            bad_utf.write_bytes(b"\xff\xfe")
            cp = run_cli("inspect", bad_utf)
            self.assertEqual(cp.returncode, 2)
            self.assertIn("not valid UTF-8", cp.stderr)
            cp = run_cli("run", tmp / "missing.json", tmp / "out")
            self.assertEqual(cp.returncode, 2)
            self.assertIn("cannot read input file", cp.stderr)
            cp = run_cli("validate-result", tmp / "missing.json", ASSETS / "case_demo.json")
            self.assertEqual(cp.returncode, 2)
            self.assertIn("INPUT ERROR:", cp.stderr)
            cp = run_cli("inspect", ASSETS / "case_demo.json")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            payload = json.loads(cp.stdout)
            self.assertEqual(payload["case_id"], "SYN-NOVELTY-001")
            self.assertEqual(payload["mapping"]["sources"], "sources")
            self.assertEqual(payload["contract_required_fields"][0], "case_id")

    def test_naive_baseline_comparison_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmp_ = self.make_demo(tmp)["comparison"]
        claims = cmp_["claims"]
        self.assertEqual(claims["total"], 7)
        self.assertEqual(claims["full"]["correct"], 7)
        self.assertEqual(claims["naive"]["correct"], 2)
        self.assertAlmostEqual(claims["full"]["accuracy"], 1.0)
        self.assertAlmostEqual(claims["naive"]["accuracy"], 0.2857, places=4)
        self.assertEqual(claims["novel_without_boundary"], {"full": 0, "naive": 7})
        t = cmp_["testability"]
        self.assertFalse(t["expected_testable"])
        self.assertTrue(t["full_testable_correct"])
        self.assertFalse(t["naive_testable_correct"])
        self.assertEqual(t["full_missing"], ["falsification"])
        self.assertTrue(t["full_missing_match"])
        self.assertFalse(t["naive_missing_match"])
        self.assertEqual(cmp_["premises"]["total"], 6)
        self.assertEqual(cmp_["premises"]["full"]["correct"], 6)
        self.assertEqual(cmp_["premises"]["naive"]["correct"], 5)
        self.assertEqual(cmp_["conflicts"]["full_recall"]["recall"], 1.0)
        self.assertEqual(cmp_["conflicts"]["naive_recall"]["recall"], 0.0)
        self.assertEqual(cmp_["quote_issues"]["expected"], 3)
        self.assertEqual(cmp_["quote_issues"]["full"]["matched"], 3)
        self.assertEqual(cmp_["quote_issues"]["full"]["recall"], 1.0)
        self.assertEqual(cmp_["quote_issues"]["naive"]["recall"], 0.0)
        self.assertEqual(cmp_["screening"]["full"], {"correct": 8, "total": 8, "accuracy": 1.0})
        self.assertEqual(cmp_["screening"]["naive"], {"correct": 6, "total": 8, "accuracy": 0.75})

    def test_result_validation_and_synthetic_marking(self):
        demo = load_asset("case_demo.json")
        labels = load_asset("labels_demo.json")
        self.assertIn("虚构", demo["task"])
        self.assertIn("synthetic", labels["note"])
        self.assertIn("not official", labels["note"])
        case = nv_model.normalize_case(demo)
        example = json.loads((ASSETS / "example_result.json").read_text(encoding="utf-8"))
        self.assertEqual(example["case_id"], "SYN-NOVELTY-001")
        self.assertEqual(example["contract_check"]["missing"], [])
        self.assertTrue(nv_result.validate_result_file(case, example)["ok"])
        bad = json.loads(json.dumps(example))
        del bad["conflicts"]
        report = nv_result.validate_result_file(case, bad)
        self.assertFalse(report["ok"])
        self.assertIn("missing section: conflicts", report["errors"])
        bad2 = json.loads(json.dumps(example))
        bad2["status"] = "unknown-status"
        self.assertTrue(any("status not in vocabulary" in e for e in nv_result.validate_result_file(case, bad2)["errors"]))
        bad3 = json.loads(json.dumps(example))
        bad3["case_id"] = ""
        self.assertTrue(any("case_id mismatch" in e for e in nv_result.validate_result_file(case, bad3)["errors"]))


class PolicyLayerTests(DemoMixin, unittest.TestCase):
    def test_novelty_classes_confidence_and_alt_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = self.make_demo(tmp)["analysis"]
        dclaims = {c["claim_id"]: c for c in demo["novelty_assessment"]["claims"]}
        self.assertEqual({k: v["novelty_class"] for k, v in dclaims.items()}, {
            "C1": "duplicate", "C2": "cross_domain_transfer", "C3": "duplicate", "C4": "duplicate",
            "C5": "new_in_scope", "C6": "new_in_scope", "C7": "undetermined"})
        self.assertEqual(demo["novelty_assessment"]["novelty_classes"],
                         {"new_in_scope": 2, "incremental": 0, "duplicate": 3,
                          "cross_domain_transfer": 1, "undetermined": 1})
        for c in dclaims.values():
            conf = c["confidence"]
            self.assertIn(conf["level"], ("high", "medium", "low"))
            self.assertGreaterEqual(conf["score"], 0.05)
            self.assertLessEqual(conf["score"], 0.95)
            self.assertTrue(conf["basis"])
            self.assertIn("keywords", c["followup_search"])
            self.assertTrue(c["followup_search"]["queries"])
        self.assertEqual(dclaims["C7"]["confidence"]["level"], "low")
        self.assertLessEqual(dclaims["C1"]["confidence"]["score"], 0.75)
        alt_case = nv_model.normalize_case(load_asset("case_demo_alt.json"))
        alt = nv_audit.audit(alt_case)
        self.assertEqual(alt["status"], "complete")
        self.assertEqual(alt["decision"]["recommendation"], "proceed_conditional")
        self.assertEqual(alt["feasibility"]["verdict"], "feasible_conditional")
        self.assertEqual(alt["conflicts"], [])
        self.assertEqual(alt["novelty_assessment"]["novelty_classes"],
                         {"new_in_scope": 2, "incremental": 0, "duplicate": 2,
                          "cross_domain_transfer": 1, "undetermined": 0})
        aclaims = {c["claim_id"]: c for c in alt["novelty_assessment"]["claims"]}
        self.assertEqual((aclaims["K3"]["type"], aclaims["K3"]["verdict"], aclaims["K3"]["novelty_class"]),
                         ("scenario_transfer", "partially_covered", "cross_domain_transfer"))
        self.assertEqual(aclaims["K4"]["type"], "conclusion_revision")
        self.assertEqual(aclaims["K5"]["type"], "method")
        self.assertEqual(alt["screening"]["counts"],
                         {"included": 4, "excluded": 1, "unclear": 0, "unclassified": 0})
        self.assertTrue(alt["research_question"]["testable"])
        self.assertEqual(len(alt["research_question"]["boundaries"]), 2)
        self.assertNotEqual(demo["summary"], alt["summary"])
        self.assertNotEqual(demo["decision"]["recommendation"], alt["decision"]["recommendation"])


    def test_overlap_differences_and_grounded_backlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = self.make_demo(tmp)["analysis"]
        claims = {c["claim_id"]: c for c in analysis["novelty_assessment"]["claims"]}
        c1 = claims["C1"]
        self.assertEqual(c1["overlap"]["nearest_source_id"], c1["nearest_sources"][0]["source_id"])
        self.assertTrue(c1["overlap"]["evidence"])
        self.assertIn("evidence_id", c1["overlap"]["evidence"][0])
        self.assertIn("matched_field", c1["overlap"]["evidence"][0])
        self.assertTrue(c1["difference_statement"])
        self.assertIn("全球首创", claims["C5"]["difference_statement"])
        self.assertEqual(claims["C7"]["followup_search"]["keywords"], [])
        self.assertIn("补写", " ".join(claims["C7"]["followup_search"]["queries"]))
        raw = {
            "case_id": "T-GROUNDED",
            "proposal": {"question": "问题"},
            "sources": [{"id": "S1", "title": "负荷预测", "body": "实验显示负荷预测误差降低 11%。",
                         "passages": [{"id": "P1", "locator": "sec2", "quote": "实验显示负荷预测误差降低 11%",
                                       "field": "conclusion"}]}],
            "claims": [{"id": "C1", "text": "提出负荷预测新方法",
                        "evidence": [{"source": "S1", "locator": "sec9", "quote": "不存在的引文"}]}],
        }
        a = nv_audit.audit(nv_model.normalize_case(raw))
        c = a["novelty_assessment"]["claims"][0]
        self.assertTrue(c["ref_issues"])
        if c["nearest_sources"]:
            ns = c["nearest_sources"][0]
            self.assertNotEqual(ns["evidence_basis"], "claim_ref")
            self.assertEqual(ns["evidence_id"], "P1")
        self.assertIn("QUOTE_NOT_FOUND", [i["code"] for i in a["issues"]])


    def test_search_coverage_and_nested_protocol_aliases(self):
        alt = nv_audit.audit(nv_model.normalize_case(load_asset("case_demo_alt.json")))
        cov = alt["search_coverage"]
        self.assertEqual(cov["queries"], ["(钙钛矿 AND 稳定性) AND (钝化 OR 老化)"])
        self.assertEqual(cov["databases"], ["Scopus", "Web of Science"])
        self.assertEqual(cov["language"], "English/Chinese")
        self.assertEqual(cov["protocol_status"], "prospective (虚构样例)")
        self.assertEqual(cov["date_coverage"]["target"], "2020-2026")
        self.assertEqual(cov["date_coverage"]["outside_target"], ["A5"])
        self.assertEqual(cov["date_coverage"]["min_source_year"], 2019)
        self.assertEqual(cov["pool_composition"]["pool_size"], 4)
        self.assertEqual(set(cov["field_coverage"].keys()),
                         {"task", "method", "data", "evaluation", "conclusion"})
        self.assertEqual(cov["field_coverage"]["method"]["present"], 5)
        self.assertTrue(cov["reproduce_steps"])
        inc_terms = {x["term"]: x["matched_sources"] for x in cov["criteria"]["include"]}
        self.assertIn("A1", inc_terms["钙钛矿"])
        self.assertEqual(cov["criteria"]["exclude"][0]["matched_sources"], ["A5"])
        raw = {
            "case_id": "T-PROTO",
            "proposal": {"question": "研究校园微电网负荷预测"},
            "search_protocol": {
                "queries": "微电网 AND 负荷预测; 图神经网络",
                "databases": ["Scopus", "CNKI"],
                "language": "zh",
                "status": "prospective",
                "date_range": "2020-2023",
                "screening": [
                    {"type": "include", "criterion": "研究校园微电网负荷预测的论文"},
                    {"type": "exclude", "criterion": "居民楼场景"},
                ],
            },
            "sources": [
                {"id": "S1", "year": "2022", "title": "校园微电网负荷预测",
                 "body": "本文研究校园微电网负荷预测方法。"},
                {"id": "S2", "year": "2018", "title": "居民楼场景负荷分析",
                 "body": "本文分析居民楼场景负荷预测。"},
            ],
        }
        a = nv_audit.audit(nv_model.normalize_case(raw))
        disp = {r["source_id"]: r["disposition"] for r in a["screening"]["records"]}
        self.assertEqual(disp, {"S1": "included", "S2": "excluded"})
        cov2 = a["search_coverage"]
        self.assertEqual(cov2["queries"], ["微电网 AND 负荷预测", "图神经网络"])
        self.assertEqual(cov2["databases"], ["Scopus", "CNKI"])
        self.assertEqual(cov2["protocol_status"], "prospective")
        self.assertIn("S1", cov2["criteria"]["include"][0]["matched_sources"])
        rec2 = {r["source_id"]: r for r in a["screening"]["records"]}
        self.assertEqual(rec2["S1"]["year"], "2022")
        self.assertTrue(rec2["S1"]["date_in_range"])
        self.assertFalse(rec2["S2"]["date_in_range"])


    def test_records_dict_verbatim_false_and_source_aliases(self):
        raw = {
            "case_id": "T-REC",
            "proposal": {
                "question": "在标准场景下考察方法A相对基线的提升，预期指标下降，若不下降则证伪。",
                "boundary": "仅限仿真条件，不声称全球首创",
                "components": {"object": "对象X", "outcome": "指标Y", "comparator": "基线Z",
                               "hypothesis": "预期下降", "falsifier": "若不下降则证伪"},
            },
            "scope": {"screening": {"include": "纳入标准：方法A", "exclude": ["排除：居民楼"]}},
            "papers": [{
                "paper_id": "S1", "title": "方法A研究", "fulltext": "实验显示方法A使指标下降 10%。",
                "fields": [{"field": "method", "value": "方法A"},
                           {"dimension": "evaluation", "text": "指标下降 10%"}],
            }, {"paper_id": "S2", "title": "居民楼方法A", "fulltext": "居民楼场景分析", "excluded": True}],
            "records": {"R1": {"source_id": "S1", "exact_quote": "实验显示方法A使指标下降 10%",
                               "locator": "sec2", "field": "evaluation", "verbatim": False}},
            "claims": [{"id": "C1", "text": "提出方法A"}],
            "premises": {
                "data": {"text": "公开数据可获取",
                         "evidence": [{"source": "S1", "locator": "sec2",
                                       "quote": "实验显示方法A使指标下降 10%"}]},
                "compute": "假设有GPU",
            },
        }
        case = nv_model.normalize_case(raw)
        self.assertEqual([s["id"] for s in case["sources"]], ["S1", "S2"])
        self.assertEqual(case["sources"][0]["fields"]["method"], "方法A")
        self.assertEqual(case["sources"][0]["fields"]["evaluation"], "指标下降 10%")
        self.assertEqual(case["sources"][1]["explicit_disposition"], "excluded")
        self.assertEqual(case["scope"]["include_keywords"], ["方法A"])
        self.assertEqual(case["scope"]["exclude_keywords"], ["居民楼"])
        rec = case["sources"][0]["passages"][0]
        self.assertEqual((rec["id"], rec["source"], rec["quote"], rec["verbatim"], rec["locator"]),
                         ("R1", "S1", "实验显示方法A使指标下降 10%", False, "sec2"))
        self.assertEqual(case["proposal"]["boundaries"], ["仅限仿真条件，不声称全球首创"])
        self.assertEqual({p["category_explicit"] for p in case["premises"]}, {"data", "compute"})
        a = nv_audit.audit(case)
        rq = a["research_question"]
        self.assertTrue(rq["testable"])
        self.assertIn("仅限仿真条件", rq["boundary_note"])
        self.assertEqual([r["disposition"] for r in a["screening"]["records"]], ["included", "excluded"])
        row = [r for r in a["evidence_matrix"] if r["evidence_id"] == "R1"][0]
        self.assertEqual(row["quote_status"], "not_verbatim")
        self.assertTrue(row["grounded"])
        self.assertEqual(sorted((p["category"], p["status"]) for p in a["feasibility"]["premises"]),
                         [("compute", "assumption"), ("data", "supported_by_material")])


    def test_contract_missing_status_decision_and_alias(self):
        case = load_asset("case_demo_alt.json")
        case["output_contract"]["required_fields"] = (
            list(case["output_contract"]["required_fields"]) + ["检索覆盖", "funding_statement_xyz"])
        with tempfile.TemporaryDirectory() as tmp:
            cpath = Path(tmp) / "case.json"
            cpath.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "out"
            cp = run_cli("run", cpath, out)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            ana = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
            cc = res["contract_check"]
            self.assertEqual(cc["missing"], ["funding_statement_xyz"])
            self.assertEqual(cc["aliases"].get("检索覆盖"), "search_coverage")
            self.assertEqual(res["检索覆盖"], res["search_coverage"])
            self.assertEqual(res["status"], "partial")
            self.assertTrue(ana["status_flags"]["contract_missing"])
            self.assertEqual(res["decision"]["recommendation"], "fix_contract")
            gate = {g["gate"]: g for g in res["decision"]["gate_checks"]}
            self.assertFalse(gate["output_contract"]["ok"])
            self.assertTrue(any("funding_statement_xyz" in a for a in res["decision"]["required_actions"]))
            self.assertTrue(any(u["code"] == "CONTRACT_FIELD_UNMAPPED" for u in res["uncertainties"]))
            self.assertTrue(any(i["code"] == "CONTRACT_FIELD_UNMAPPED" for i in res["issues"]))
            self.assertFalse(res["verification"]["ok"])
            self.assertIn("contract_fields_present", res["verification"]["failed"])
            vr = run_cli("validate-result", out / "result.json", cpath)
            self.assertEqual(vr.returncode, 3)
            self.assertIn("contract field missing: funding_statement_xyz", json.loads(vr.stdout)["errors"])

    def test_decision_deliverable_check_and_verify_new_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = self.make_demo(tmp)["analysis"]
        self.assertEqual(demo["decision"]["recommendation"], "revise_question")
        self.assertEqual([g["gate"] for g in demo["decision"]["gate_checks"]],
                         ["evidence_base", "testable_question", "novelty_boundary",
                          "feasibility_premises", "output_contract"])
        self.assertFalse(demo["decision"]["gate_checks"][1]["ok"])
        self.assertTrue(demo["decision"]["rationale"])
        dc = demo["deliverable_check"]
        self.assertTrue(dc["all_four_deliverables_present"])
        self.assertTrue(dc["all_six_content_items_present"])
        self.assertEqual(set(dc["deliverables"]),
                         {"problem_definition", "prior_work_comparison",
                          "innovation_identification", "feasibility_judgment"})
        self.assertEqual(set(dc["content_coverage"]),
                         {"question_decomposition", "search_coverage", "evidence_backlinks",
                          "conflicting_evidence", "synthesis", "research_gaps"})
        self.assertEqual(demo["feasibility"]["next_steps"][0]["premise_id"], "P2")
        self.assertEqual(demo["feasibility"]["premises"][0]["next_step"], "")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            cp = run_cli("run", ASSETS / "case_demo_alt.json", out)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(len(res["verification"]["checks"]), 21)
            names = {c["name"] for c in res["verification"]["checks"]}
            self.assertTrue({"novelty_classes_consistent", "search_coverage_matches_recomputation",
                             "decision_matches_recomputation",
                             "deliverable_check_matches_recomputation"} <= names)
            self.assertTrue((out / "report.md").is_file())
            tamp = json.loads(json.dumps(res))
            tamp["decision"]["recommendation"] = "proceed"
            (out / "result.json").write_text(json.dumps(tamp, ensure_ascii=False), encoding="utf-8")
            bad = run_cli("verify", ASSETS / "case_demo_alt.json", out)
            self.assertEqual(bad.returncode, 3)
            self.assertIn("decision_matches_recomputation", json.loads(bad.stdout)["failed"])
            tamp2 = json.loads(json.dumps(res))
            tamp2["novelty_assessment"]["novelty_classes"]["duplicate"] = 0
            (out / "result.json").write_text(json.dumps(tamp2, ensure_ascii=False), encoding="utf-8")
            bad2 = run_cli("verify", ASSETS / "case_demo_alt.json", out)
            self.assertEqual(bad2.returncode, 3)
            failed2 = json.loads(bad2.stdout)["failed"]
            self.assertIn("novelty_classes_consistent", failed2)
            self.assertIn("novelty_matches_recomputation", failed2)
            tamp3 = json.loads(json.dumps(res))
            tamp3["deliverable_check"]["all_four_deliverables_present"] = False
            (out / "result.json").write_text(json.dumps(tamp3, ensure_ascii=False), encoding="utf-8")
            bad3 = run_cli("verify", ASSETS / "case_demo_alt.json", out)
            self.assertIn("deliverable_check_matches_recomputation", json.loads(bad3.stdout)["failed"])


    def test_two_synthetic_inputs_drive_different_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            outs = {}
            for name in ("case_demo.json", "case_demo_alt.json"):
                out = Path(tmp) / name.replace(".json", "")
                cp = run_cli("run", ASSETS / name, out)
                self.assertEqual(cp.returncode, 0, cp.stderr)
                for fname in ("analysis.json", "result.json", "verification.json", "report.md"):
                    self.assertTrue((out / fname).is_file(), fname)
                res = json.loads((out / "result.json").read_text(encoding="utf-8"))
                self.assertTrue(res["verification"]["ok"])
                outs[name] = (res, (out / "report.md").read_bytes())
            r1, rep1 = outs["case_demo.json"]
            r2, rep2 = outs["case_demo_alt.json"]
            self.assertEqual((r1["case_id"], r2["case_id"]),
                             ("SYN-NOVELTY-001", "SYN-NOVELTY-002"))
            self.assertNotEqual(r1["status"], r2["status"])
            self.assertNotEqual(r1["decision"]["recommendation"], r2["decision"]["recommendation"])
            self.assertNotEqual(r1["novelty_assessment"]["novelty_classes"],
                                r2["novelty_assessment"]["novelty_classes"])
            self.assertNotEqual(r1["search_coverage"]["queries"], r2["search_coverage"]["queries"])
            self.assertNotEqual(r1["summary"], r2["summary"])
            self.assertNotEqual(rep1, rep2)

    def test_match_terms_and_top_terms(self):
        terms = ["研究校园微电网负荷预测的论文"]
        self.assertEqual(nv_text.match_terms("本文研究校园微电网负荷预测方法", terms, {}, 2), terms)
        self.assertEqual(nv_text.match_terms("完全无关的文本", terms, {}, 2), [])
        self.assertEqual(nv_text.match_terms("abc def", ["abc"], {}, 1), ["abc"])
        self.assertEqual(nv_text.match_terms("abc def", ["abcdef"], {}, 1), [])
        idf = {"alpha": 1.0, "beta": 0.5, "gamma": 0.2}
        top = nv_text.top_terms("alpha beta gamma alpha", idf, 2, k=2)
        self.assertEqual(top, ["alpha", "beta"])


    def test_protocol_list_entries_and_long_criteria_fallback(self):
        raw = {
            "case_id": "T-LIST",
            "proposal": {"question": "研究校园微电网负荷预测"},
            "protocol": [
                {"type": "include", "criterion": "研究校园微电网负荷预测的论文"},
                "排除标准：居民楼",
            ],
            "sources": [
                {"id": "S1", "year": "2022", "title": "校园微电网负荷预测",
                 "body": "本文研究校园微电网负荷预测方法。"},
                {"id": "S2", "year": "2022", "title": "居民楼微电网",
                 "body": "分析居民楼负荷预测场景。"},
            ],
        }
        norm = nv_model.normalize_case(raw)
        self.assertEqual(norm["scope"]["include_keywords"], ["研究校园微电网负荷预测的论文"])
        self.assertEqual(norm["scope"]["exclude_keywords"], ["居民楼"])
        a = nv_audit.audit(norm)
        recs = {r["source_id"]: r for r in a["screening"]["records"]}
        self.assertEqual(recs["S1"]["disposition"], "included")
        self.assertEqual(recs["S1"]["matched_terms"], ["研究校园微电网负荷预测的论文"])
        self.assertEqual(recs["S2"]["disposition"], "excluded")
        self.assertEqual(recs["S2"]["matched_terms"], ["居民楼"])
        self.assertEqual(a["search_coverage"]["queries"], ["研究校园微电网负荷预测的论文"])
        self.assertEqual(a["screening"]["counts"],
                         {"included": 1, "excluded": 1, "unclear": 0, "unclassified": 0})

    def test_contract_required_fields_dict_wrapper_names(self):
        raw = {"output_contract": {"required_fields": [
            {"name": "case_id"}, {"field": "decision"}, {"key": "summary"}]}}
        got = nv_model.extract_required_fields(raw)
        self.assertEqual(got, ["case_id", "decision", "summary"])




class InputDiscoveryTests(unittest.TestCase):
    def _write(self, root, rel, text):
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def _mini_case(self):
        return {
            "case_id": "T-AUTO-001",
            "task": "虚构合成目录输入样例，仅用于自测，不代表官方评分。",
            "proposal": {
                "question": "针对校园微电网负荷预测，与 LSTM 基线相比，预期 pinball loss 降低 8%，若不降低则证伪。",
                "components": {"object": "校园微电网", "variables": "pinball loss", "baseline": "LSTM",
                               "expected": "降低 8%", "falsification": "若不降低则证伪"},
                "boundaries": ["仅限仿真条件，不声称全球首创"],
            },
            "sources": [
                {"id": "S1", "title": "稀疏注意力负荷预测",
                 "text": "实验显示 pinball loss 相对 LSTM 基线降低 11%。", "fields": {"method": "稀疏注意力"}},
                {"id": "S2", "title": "图神经网络负荷预测",
                 "text": "图神经网络用于微电网负荷预测。", "fields": {"method": "图神经网络"}},
            ],
            "claims": [{"id": "C1", "text": "提出稀疏注意力负荷预测方法",
                        "evidence": [{"source": "S1", "locator": "sec2",
                                      "quote": "pinball loss 相对 LSTM 基线降低 11%"}]}],
            "premises": [{"id": "P1", "category": "data", "text": "公开负荷数据可获取"}],
            "scope": {"include_keywords": ["负荷预测"], "exclude_keywords": ["居民楼"]},
        }

    def test_auto_discovers_case_task_and_materials(self):
        import nv_io
        task_md = ("案例 case_id: T-AUTO-001\n\n```json\n"
                   "{\"output_contract\": {\"required_fields\": [\"case_id\", \"novelty_assessment\", \"summary\"]}}\n```\n")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            self._write(root, "case.json", json.dumps(self._mini_case(), ensure_ascii=False))
            self._write(root, "task.md", task_md)
            self._write(root, "notes.md", "# 补充材料：校园负荷预测\n\n年度综述：实验显示稀疏注意力将 pinball loss 降低 11%。\n")
            self._write(root, "evidence.csv",
                        "source_id,quote,locator,field\nS1,实验显示 pinball loss 相对 LSTM 基线降低 11%,sec2,evaluation\n")
            self._write(root, "extra.json", json.dumps({"scope": {"include_keywords": ["负荷预测"]}}, ensure_ascii=False))
            effective, scan, info = nv_io.build_effective_case(root)
            self.assertEqual(info, {"case_path": "case.json", "task_path": "task.md"})
            self.assertEqual(effective["case_id"], "T-AUTO-001")
            self.assertIn("output_contract", effective)
            sids = [s["id"] for s in effective["sources"]]
            self.assertEqual(sids[:2], ["S1", "S2"])
            self.assertEqual(len(sids), 3)
            self.assertEqual([s.get("origin") for s in effective["sources"][2:]], ["notes.md"])
            statuses = {e["file"]: e["status"] for e in scan}
            self.assertEqual(statuses["notes.md"], "ingested")
            self.assertEqual(statuses["evidence.csv"], "merged")
            self.assertEqual(statuses["extra.json"], "merged")
            self.assertEqual(len(effective["records"]), 1)
            self.assertEqual(effective["records"][0]["source"], "S1")
            self.assertEqual(effective["records"][0]["locator"], "sec2")
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "input"
            out = Path(tmp) / "out"
            self._write(inp, "case.json", json.dumps(self._mini_case(), ensure_ascii=False))
            self._write(inp, "task.md", task_md)
            self._write(inp, "notes.md", "# 补充材料：校园负荷预测\n\n年度综述：实验显示稀疏注意力将 pinball loss 降低 11%。\n")
            code, summary = nv_io.auto_run(inp, out)
            self.assertEqual(code, 0)
            self.assertEqual(summary["status"], "partial")
            self.assertTrue(summary["verification_ok"])
            self.assertTrue(summary["validate_ok"])
            self.assertEqual(summary["contract_missing"], [])
            self.assertFalse(summary["fallback"])
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["input_discovery"], {"case_path": "case.json", "task_path": "task.md"})
            self.assertTrue(any(m["file"] == "notes.md" for m in res["material_scan"]))
            self.assertTrue((out / "effective_case.json").is_file())
            self.assertTrue((out / "report.md").is_file())

    def test_auto_materials_dedup_binary_and_pdf(self):
        import nv_io
        body = ("实验显示 pinball loss 相对 LSTM 基线降低 11%，并在三个校园微电网数据集上验证了该结论，"
                "误差降低幅度稳定。")
        pdf = (b"%PDF-1.4\n1 0 obj\n<<>>\nstream\n"
               b"BT /F1 12 Tf 72 720 Td (Sparse attention cuts pinball loss by eleven percent) Tj ET\n"
               b"endstream\nendobj\n%%EOF\n")
        self.assertIn("pinball", nv_io.pdf_text(pdf))
        self.assertEqual(nv_io.pdf_text(b"%PDF-1.4\n%%EOF\n"), "")
        self.assertEqual(nv_io.pdf_text(b""), "")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            case = self._mini_case()
            case["sources"][0]["text"] = body
            self._write(root, "case.json", json.dumps(case, ensure_ascii=False))
            self._write(root, "dup.md", body)
            self._write(root, "figure.png", "fake")
            (root / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
            (root / "paper.pdf").write_bytes(pdf)
            effective, scan, info = nv_io.build_effective_case(root)
            by_file = {e["file"]: e for e in scan}
            self.assertEqual(by_file["dup.md"]["status"], "skipped_duplicate")
            self.assertEqual(by_file["figure.png"]["status"], "skipped_binary")
            self.assertEqual(by_file["scan.pdf"]["status"], "unreadable")
            self.assertEqual(by_file["paper.pdf"]["status"], "ingested")
            pdf_sources = [s for s in effective["sources"] if s.get("origin") == "paper.pdf"]
            self.assertEqual(len(pdf_sources), 1)
            self.assertIn("Sparse attention", pdf_sources[0]["text"])
            self.assertEqual(len(effective["sources"]), 3)

    def test_auto_empty_and_broken_inputs_are_honest(self):
        import nv_io
        for label, files, code_name in (("empty", {}, "CASE_JSON_MISSING"),
                                        ("broken", {"case.json": "{broken"}, "CASE_JSON_INVALID")):
            with tempfile.TemporaryDirectory() as tmp:
                inp = Path(tmp) / "input"
                out = Path(tmp) / "out"
                inp.mkdir()
                for rel, text in files.items():
                    self._write(inp, rel, text)
                code, summary = nv_io.auto_run(inp, out)
                self.assertEqual(code, 0, label)
                self.assertEqual(summary["status"], "insufficient_evidence", label)
                self.assertFalse(summary["fallback"], label)
                self.assertTrue(summary["verification_ok"], label)
                self.assertTrue(summary["validate_ok"], label)
                self.assertEqual(summary["verification_failed"], [], label)
                res = json.loads((out / "result.json").read_text(encoding="utf-8"))
                codes = [i.get("code") for i in res.get("issues", [])]
                self.assertIn(code_name, codes, label)
                self.assertEqual(res["decision"]["recommendation"], "insufficient_evidence")
                self.assertNotEqual(summary["decision"], "proceed")

    def test_wrapped_and_list_root_case_files(self):
        import nv_io
        demo = load_asset("case_demo.json")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            self._write(root, "case.json", json.dumps({"version": "1", "case": demo}, ensure_ascii=False))
            effective, scan, info = nv_io.build_effective_case(root)
            self.assertEqual(effective["case_id"], "SYN-NOVELTY-001")
            self.assertEqual(info["case_path"], "case.json")
            self.assertEqual(scan, [])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            self._write(root, "case_list.json", json.dumps([demo], ensure_ascii=False))
            effective, scan, info = nv_io.build_effective_case(root)
            self.assertEqual(effective["case_id"], "SYN-NOVELTY-001")
            self.assertEqual(info["case_path"], "case_list.json")
            codes = [i.get("code") for i in effective.get("_pre_issues", [])]
            self.assertIn("CASE_ROOT_LIST", codes)

    def test_unusable_case_degrades_to_full_schema_fallback(self):
        import nv_io
        case = {"case_id": "T-NOSRC", "proposal": {"question": "问题"},
                "sources": "not-a-list",
                "output_contract": {"required_fields": ["case_id", "summary", "novelty_audit",
                                                        "funding_statement_xyz"]}}
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "input"
            out = Path(tmp) / "out"
            self._write(inp, "case.json", json.dumps(case, ensure_ascii=False))
            code, summary = nv_io.auto_run(inp, out)
            self.assertEqual(code, 0)
            self.assertEqual(summary["status"], "insufficient_evidence")
            self.assertTrue(summary["fallback"])
            self.assertFalse(summary["verification_ok"])
            self.assertEqual(summary["verification_failed"], ["analysis_not_completed"])
            self.assertEqual(summary["contract_missing"], ["funding_statement_xyz"])
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["case_id"], "T-NOSRC")
            self.assertTrue(res["fallback"]["used"])
            self.assertEqual(res["verification"],
                             {"ok": False, "failed": ["analysis_not_completed"], "checks": []})
            cc = res["contract_check"]
            self.assertIn("case_id", cc["present"])
            self.assertIn("summary", cc["present"])
            self.assertIn("novelty_audit", cc["present"])
            self.assertEqual(cc["aliases"], {"novelty_audit": "novelty_assessment"})
            self.assertEqual(cc["missing"], ["funding_statement_xyz"])
            self.assertEqual(res["novelty_audit"], res["novelty_assessment"])
            self.assertEqual(res["input_summary"]["contract_missing_fields"], ["funding_statement_xyz"])
            self.assertEqual(res["deliverable_check"]["contract_missing"], ["funding_statement_xyz"])
            for key in ("input_summary", "research_question", "novelty_assessment", "feasibility",
                        "decision", "deliverable_check", "limitations", "change_log", "issues"):
                self.assertIn(key, res)
            self.assertEqual(res["decision"]["recommendation"], "insufficient_evidence")
            md = (out / "report.md").read_text(encoding="utf-8")
            self.assertIn("评估未完成", md)
            self.assertIn("insufficient_evidence", md)

    def test_auto_deterministic_and_cli_directory_modes(self):
        task_md = "任务：案例 T-AUTO-001（虚构合成，仅自测）。" + chr(10)
        notes_md = "# 补充材料：校园负荷预测" + chr(10) + chr(10) + "综述：实验显示 pinball loss 降低 11%。" + chr(10)
        names = ("result.json", "analysis.json", "verification.json", "report.md", "effective_case.json")
        blobs = []
        payloads = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp:
                inp = Path(tmp) / "input"
                out = Path(tmp) / "out"
                self._write(inp, "case.json", json.dumps(self._mini_case(), ensure_ascii=False))
                self._write(inp, "task.md", task_md)
                self._write(inp, "notes.md", notes_md)
                cp = run_cli("auto", inp, out)
                self.assertEqual(cp.returncode, 0, cp.stderr)
                payload = json.loads(cp.stdout)
                payloads.append(payload)
                blobs.append({name: (out / name).read_bytes() for name in names})
        self.assertEqual(payloads[0]["mode"], "auto")
        self.assertTrue(payloads[0]["result_written"])
        self.assertEqual(payloads[0]["case_id"], "T-AUTO-001")
        for name in names:
            self.assertEqual(blobs[0][name], blobs[1][name], name)
        res = json.loads(blobs[0]["result.json"].decode("utf-8"))
        self.assertEqual(res["input_discovery"], {"case_path": "case.json", "task_path": "task.md"})
        self.assertTrue(any(m["file"] == "notes.md" and m["status"] == "ingested"
                            for m in res["material_scan"]))
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "input"
            out = Path(tmp) / "out"
            self._write(inp, "case.json", json.dumps(self._mini_case(), ensure_ascii=False))
            cp = run_cli("run", "--input", inp, out)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            payload = json.loads(cp.stdout)
            self.assertEqual(payload["mode"], "auto")
            self.assertTrue(payload["result_written"])
            self.assertEqual(payload["case_id"], "T-AUTO-001")
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["case_id"], "T-AUTO-001")
            self.assertEqual(res["input_discovery"]["case_path"], "case.json")
class RobustTextAndContractTests(unittest.TestCase):
    def test_quote_ellipsis_hyphen_and_quotes(self):
        src = "Experiments show the proposed attention module reduces pinball loss by 11% under noise."
        self.assertEqual(nv_text.quote_match(src, "attention module reduces pinball loss"), "exact")
        self.assertEqual(nv_text.quote_match(src, "attention module ... reduces pinball loss"),
                         "ellipsis_fragments")
        self.assertTrue(nv_text.quote_found(src, "attention module ... reduces pinball loss"))
        self.assertFalse(nv_text.quote_found(src, "reduces pinball loss ... attention module"))
        self.assertTrue(nv_text.quote_found("the proposed esti-\nmation module improves accuracy",
                                            "estimation module improves accuracy"))
        self.assertTrue(nv_text.quote_found('the "Sparse Attention" module works',
                                            "the \u201cSparse Attention\u201d module works"))
        self.assertFalse(nv_text.quote_found(src, "   "))
        self.assertFalse(nv_text.quote_found("", "attention module"))
        self.assertIn(nv_text.quote_match("nothing here", "absent phrase"), ("none",))

    def test_claim_type_cues_and_long_term_match(self):
        self.assertEqual(nv_text.claim_type("构建稀疏注意力模块"), ("method", "cue:构建"))
        self.assertEqual(nv_text.claim_type("构建首个公开数据集")[0], "data")
        self.assertEqual(nv_text.claim_type("We release a benchmark for load forecasting")[0], "data")
        self.assertEqual(nv_text.claim_type("提出稀疏注意力模块"), ("method", "cue:提出"))
        term = "papers must be peer-reviewed journal articles about microgrid load forecasting"
        miss = nv_text.match_terms("A study on battery chemistry.", [term], {}, 3)
        self.assertEqual(miss, [])
        low_cover = nv_text.match_terms("A peer-reviewed journal article on microgrid load forecasting.",
                                        [term], {}, 3)
        self.assertEqual(low_cover, [])
        long_en = "peer-reviewed journal articles on microgrid load forecasting"
        hit = nv_text.match_terms("Peer-reviewed journal articles about microgrid load forecasting.",
                                  [long_en], {}, 3)
        self.assertEqual(hit, [long_en])

    def test_components_and_assumption_cues(self):
        raw = {
            "caseId": "T-CAMEL",
            "task": "别名与线索词测试",
            "idea": {
                "research_question": "针对校园微电网，与 LSTM 相比，是否稀疏注意力降低 pinball loss？若不降低则证伪。",
                "object_of_study": "校园微电网负荷预测",
                "outcome_variables": "pinball loss",
                "control_group": "LSTM",
                "research_hypothesis": "We test whether sparse attention reduces pinball loss",
                "falsification_criterion": "若 pinball loss 未下降则反驳",
                "bounded_claims": ["仅仿真数据"],
            },
            "papers": {"S1": {"title": "T", "fullText": "Sparse attention reduces pinball loss."}},
            "record_list": [{"id": "E1", "source_id": "S1", "quote": "Sparse attention reduces pinball loss.",
                             "locator": "sec"}],
            "claim_list": [{"id": "C1", "claim_text": "提出稀疏注意力模块", "type": "method",
                            "evidence_ids": ["E1"]}],
            "feasibility_constraints": [{"id": "P1", "requirement": "团队拥有全部数据",
                                         "status": "assumption"}],
        }
        case = nv_model.normalize_case(raw)
        self.assertEqual(case["claims"][0]["text"], "提出稀疏注意力模块")
        self.assertEqual(case["premises"][0]["text"], "团队拥有全部数据")
        self.assertIn("Sparse attention reduces pinball loss.",
                      nv_audit.source_full_text(case["sources"][0]))
        comp = case["proposal"]["components"]
        self.assertEqual(comp.get("object"), "校园微电网负荷预测")
        self.assertEqual(comp.get("variables"), "pinball loss")
        self.assertEqual(comp.get("baseline"), "LSTM")
        self.assertIn("We test whether", comp.get("expected", ""))
        self.assertIn("反驳", comp.get("falsification", ""))
        self.assertEqual(case["proposal"]["boundaries"], ["仅仿真数据"])
        self.assertEqual(nv_text.assumption_cue("数据获取方式待确认"), "待确认")
        self.assertEqual(nv_text.assumption_cue("Assuming unlimited budget we proceed"), "assuming")
        self.assertEqual(nv_text.assumption_cue("尚未获得算力支持"), "")
        self.assertEqual(nv_text.assumption_cue("数据待核实"), "")
        self.assertEqual(nv_text.cue_snippet(
            "falsification", "Whether sparse attention reduces loss on existing benchmarks?"), "")
        self.assertEqual(nv_text.cue_snippet(
            "baseline", "We study whether existing methods help on more than 30 datasets."), "")
        self.assertEqual(nv_text.cue_snippet(
            "expected", "We study whether sparse attention reduces pinball loss."), "")

    def test_required_field_extraction_shapes(self):
        nested = {"type": "object", "properties": {
            "case_id": {"type": "string"},
            "novelty_assessment": {"type": "object", "properties": {"claims": {"type": "array"}}},
            "summary": {"type": "string"}, "status": {"type": "string"}},
            "required": ["case_id", "summary", "status"]}
        names = nv_model.extract_required_fields(nested)
        self.assertEqual(set(names), {"case_id", "summary", "status", "novelty_assessment"})
        self.assertNotIn("claims", names)
        mapping = {"required_fields": {"case_id": "编号", "检索覆盖": "覆盖情况", "custom_xyz": "说明"}}
        self.assertEqual(nv_model.extract_required_fields(mapping),
                         ["case_id", "检索覆盖", "custom_xyz"])
        text = "Return JSON with `case_id`, `status` and `novelty_assessment`; prose is ignored."
        self.assertEqual(nv_model.extract_required_fields(text),
                         ["case_id", "status", "novelty_assessment"])
        wrapped = {"output_contract": "Return `case_id`, `status` and `custom_xyz`"}
        self.assertEqual(nv_model.extract_required_fields(wrapped),
                         ["case_id", "status", "custom_xyz"])
        prose = "case_id, summary, custom_xyz, check_note"
        self.assertEqual(nv_model.extract_required_fields(prose), ["case_id", "summary"])
        mixed = {"required_fields": "case_id, 检索覆盖, unknown_abc"}
        self.assertEqual(nv_model.extract_required_fields(mixed), ["case_id", "检索覆盖"])

    def test_task_prose_contract_only_keeps_schema_names(self):
        import nv_io
        prose = ("请输出：必须包含 `case_id`、`summary`、`检索覆盖`、`unknown_abc`。\n"
                 "## 其他\n`ignored_field` 不属于契约。")
        self.assertEqual(nv_io._extract_contract_from_prose(prose),
                         {"required_fields": ["case_id", "summary", "检索覆盖"]})
        task = ("任务：x\n```json\r\n"
                "{\"output_contract\": {\"required_fields\": [\"case_id\", \"summary\"]}}\r\n```\n")
        self.assertEqual(nv_io._extract_task_contract(task),
                         {"required_fields": ["case_id", "summary"]})

    def test_result_subalias_payloads_and_unknown_missing(self):
        raw = {
            "caseId": "T-ALIASES",
            "task": "多源材料研究新颖性核查",
            "idea": {
                "research_question": "针对校园微电网负荷预测，与 LSTM 基线相比，是否稀疏注意力能降低 pinball loss？若不降低则证伪。",
                "claims": [{"text": "提出稀疏注意力模块", "type": "method",
                            "refs": [{"source": "S1",
                                      "quote": "the proposed attention module ... reduces pinball loss",
                                      "locator": "sec 4"}]}],
                "constraints": [{"text": "团队拥有全部数据", "status": "assumption"}],
                "bounded_claims": ["仅仿真数据"],
            },
            "sources": [{"id": "S1", "title": "Sparse attention",
                         "text": "We introduce sparse attention. Experiments show the proposed attention module reduces pinball loss by 11 percent under noise."}],
            "records": [{"id": "E1", "source_id": "S1",
                         "quote": "the proposed attention module ... reduces pinball loss", "locator": "sec 4"}],
            "inclusion_criteria": {"include": ["微电网", "负荷"], "exclude": ["居民楼"]},
            "output_contract": {"required_fields": [
                "case_id", "claims", "premises", "boundaries", "records", "核心贡献",
                "search_protocol", "prior_work", "risks_and_mitigations", "custom_xyz"]},
        }
        case = nv_model.normalize_case(raw)
        res = nv_result.build_result(case, nv_audit.audit(case), case["contract"])
        cc = res["contract_check"]
        self.assertEqual(cc["missing"], ["custom_xyz"])
        self.assertEqual(cc["aliases"], {
            "claims": "novelty_assessment", "premises": "feasibility",
            "boundaries": "research_question", "records": "evidence_matrix",
            "核心贡献": "novelty_assessment", "search_protocol": "search_coverage",
            "prior_work": "comparison_matrix", "risks_and_mitigations": "uncertainties"})
        self.assertEqual(res["claims"], res["novelty_assessment"]["claims"])
        self.assertEqual(res["核心贡献"], res["novelty_assessment"]["claims"])
        self.assertEqual(res["premises"], res["feasibility"]["premises"])
        self.assertEqual(res["boundaries"], res["research_question"]["boundaries"])
        self.assertEqual(res["records"], res["evidence_matrix"])
        self.assertEqual(res["search_protocol"], res["search_coverage"])
        self.assertEqual(res["prior_work"], res["comparison_matrix"])
        self.assertEqual(res["risks_and_mitigations"], res["uncertainties"])
        crit = res["screening"]["criteria"]
        self.assertEqual(crit["include_keywords"], ["微电网", "负荷"])
        self.assertEqual(crit["exclude_keywords"], ["居民楼"])
        claims_out = {c["claim_id"]: c for c in res["novelty_assessment"]["claims"]}
        self.assertEqual(claims_out["C1"]["verdict"], "not_found_in_scope")


class CompressedPdfRobustnessTests(unittest.TestCase):
    def _flate_pdf(self, content, extra=b""):
        import zlib
        z = zlib.compress(content)
        return (b"%PDF-1.5\n1 0 obj\n<< /Length " + str(len(z)).encode()
                + b" /Filter /FlateDecode >>\nstream\n" + z
                + b"\nendstream\nendobj\n" + extra + b"%%EOF\n")

    def test_nv_pdf_filters_cmap_and_honest_empty(self):
        import base64
        import zlib
        import nv_pdf
        plain = self._flate_pdf(b"BT /F1 12 Tf 72 720 Td (Sparse attention cuts pinball loss by eleven percent) Tj ET")
        self.assertIn("Sparse attention cuts pinball loss", nv_pdf.extract_text(plain))
        enc = base64.a85encode(zlib.compress(b"BT (Compressed chain works) Tj ET")) + b"~>"
        a85 = (b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(enc)).encode()
               + b" /Filter [ /ASCII85Decode /FlateDecode ] >>\nstream\n" + enc
               + b"\nendstream\nendobj\n%%EOF\n")
        self.assertIn("Compressed chain works", nv_pdf.extract_text(a85))
        cmap = (b"begincmap\n2 beginbfchar\n<0001> <0053>\n<0002> <0070>\nendbfchar\n"
                b"1 beginbfrange\n<0003> <0005> <0061>\nendbfrange\nendcmap")
        content = b"BT /F1 12 Tf 72 720 Td <00010002000300040005> Tj ET"
        zc, zx = zlib.compress(cmap), zlib.compress(content)
        cm = (b"%PDF-1.5\n1 0 obj\n<< /Length " + str(len(zc)).encode() + b" /Filter /FlateDecode >>\nstream\n"
              + zc + b"\nendstream\nendobj\n2 0 obj\n<< /Length " + str(len(zx)).encode()
              + b" /Filter /FlateDecode >>\nstream\n" + zx + b"\nendstream\nendobj\n%%EOF\n")
        self.assertIn("Spabc", nv_pdf.extract_text(cm))
        hy = self._flate_pdf(b"BT (A sparse atten-) Tj 0 -12 Td (tion module improves accu-) Tj ET "
                             b"BT (racy pinball loss) Tj ET")
        self.assertIn("A sparse attention module improves accuracy pinball loss", nv_pdf.extract_text(hy))
        self.assertEqual(nv_pdf.extract_text(plain + b"\n9 0 obj\n<< /Encrypt 10 0 R >>\nendobj\n"), "")
        self.assertEqual(nv_pdf.extract_text(b"%PDF-1.4\nstream\n\x00\x01notzlib\nendstream"), "")
        self.assertEqual(nv_pdf.extract_text(b""), "")

    def test_auto_ingests_compressed_pdf_and_rejects_encrypted(self):
        import nv_io
        pdf = self._flate_pdf(b"BT (Sparse attention cuts pinball loss by eleven percent) Tj ET")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            case = InputDiscoveryTests._mini_case(self)
            InputDiscoveryTests._write(self, root, "case.json", json.dumps(case, ensure_ascii=False))
            (root / "paper.pdf").write_bytes(pdf)
            (root / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
            (root / "locked.pdf").write_bytes(pdf + b"\n9 0 obj\n<< /Encrypt 10 0 R >>\nendobj\n")
            effective, scan, info = nv_io.build_effective_case(root)
            by_file = {e["file"]: e for e in scan}
            self.assertEqual(by_file["paper.pdf"]["status"], "ingested")
            self.assertEqual(by_file["scan.pdf"]["status"], "unreadable")
            self.assertEqual(by_file["locked.pdf"]["status"], "unreadable")
            pdf_sources = [s for s in effective["sources"] if s.get("origin") == "paper.pdf"]
            self.assertEqual(len(pdf_sources), 1)
            self.assertIn("Sparse attention cuts pinball loss", pdf_sources[0]["text"])
            self.assertEqual(len(effective["sources"]), 3)


class VerifiedReferenceScopeTests(unittest.TestCase):
    def test_verified_quote_does_not_imply_coverage(self):
        raw = {
            "caseId": "T-VERIFIED-REF",
            "task": "低词面相似但存在已核实同源引文",
            "proposal": {"question": "针对校园微电网负荷预测，与 LSTM 基线相比，是否稀疏注意力能降低 pinball loss？若不降低则证伪。"},
            "sources": [{"id": "S1", "title": "Sparse attention",
                         "text": "We introduce sparse attention. Experiments show the proposed attention module reduces pinball loss by 11 percent under noise."}],
            "claims": [
                {"id": "C1", "text": "量子退火组合优化加速调度", "type": "method",
                 "refs": [{"source": "S1",
                           "quote": "the proposed attention module ... reduces pinball loss",
                           "locator": "sec 4"}]},
                {"id": "C2", "text": "量子退火组合优化加速调度", "type": "method"},
            ],
        }
        case = nv_model.normalize_case(raw)
        res = nv_result.build_result(case, nv_audit.audit(case), case["contract"])
        rows = {c["claim_id"]: c for c in res["novelty_assessment"]["claims"]}
        self.assertEqual(rows["C1"]["verdict"], "not_found_in_scope")
        self.assertEqual(rows["C2"]["verdict"], "not_found_in_scope")
        self.assertEqual(rows["C1"]["nearest_sources"], [])
        self.assertEqual(rows["C2"]["nearest_sources"], [])
        self.assertEqual(rows["C1"]["novelty_class"], "new_in_scope")
        self.assertIn("在给定 1 篇证据内未发现词面相近的来源", rows["C1"]["boundary_note"])
        self.assertNotIn("逐字核实", rows["C1"]["boundary_note"])
        ev = [e for e in res["evidence_matrix"]
              if e.get("ref_kind") == "claim_ref" and e.get("quote_status") == "verified"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["quote_match"], "ellipsis_fragments")


class ScopeBoundaryAndAliasPriorityTests(unittest.TestCase):
    def test_constraints_are_premises_not_boundaries(self):
        raw = {
            "caseId": "T-BOUND",
            "proposal": {"question": "针对校园微电网，与 LSTM 相比，预期 pinball loss 降低 8%，若不降低则证伪。",
                         "constraints": [{"text": "团队拥有全部数据", "status": "assumption"}]},
            "sources": [{"id": "S1", "title": "T", "text": "Sparse attention reduces pinball loss."}],
        }
        case = nv_model.normalize_case(raw)
        self.assertEqual(case["premises"][0]["text"], "团队拥有全部数据")
        self.assertEqual(case["proposal"]["boundaries"], [])

    def test_alias_priority_keeps_evidence_and_claims(self):
        import nv_policy
        self.assertEqual(nv_policy.alias_canonical("claim_evidence"), "evidence_matrix")
        self.assertEqual(nv_policy.alias_canonical("claim_grounding"), "evidence_matrix")
        self.assertEqual(nv_policy.alias_canonical("claims"), "novelty_assessment")
        self.assertEqual(nv_policy.alias_canonical("research_claim"), "novelty_assessment")
        self.assertEqual(nv_policy.alias_canonical("约束条件"), "feasibility")


if __name__ == "__main__":
    unittest.main()
