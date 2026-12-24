"""Regression tests for the search-coverage skill (synthetic data only)."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "search-coverage"
CLI = SKILL / "scripts" / "coverage.py"
DEMO = SKILL / "assets" / "demo_case.json"
BAD = SKILL / "assets" / "bad_case.json"

_spec = importlib.util.spec_from_file_location("cov_core", str(SKILL / "scripts" / "cov_core.py"))
core = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(core)


def ref(rid, title="", **kw):
    item = {"ref_id": rid, "title": title}
    item.update(kw)
    return item


def hit(title="", **kw):
    item = {"title": title}
    item.update(kw)
    return item


def query(qid, expr, hits, **kw):
    item = {"query_id": qid, "source": kw.pop("source", "EuropePMC"),
            "fields": kw.pop("fields", ["title", "abstract"]), "query": expr, "hits": hits}
    item.update(kw)
    return item


def make_case(refs, queries, concepts=None, case_id="T-001"):
    data = {"case_id": case_id, "research_question": "synthetic test",
            "reference_set": refs, "queries": queries}
    if concepts is not None:
        data["concepts"] = concepts
    return data


def run_core(data):
    return core.run_case(json.loads(json.dumps(data)))


def miss_map(report):
    return {m["ref_id"]: m for m in report["misses"]}


class SearchCoverageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sc-test-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write_case(self, data, name="case.json"):
        path = self.tmp / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")
        return str(path)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def test_01_demo_run_and_verify(self):
        out = self.tmp / "out"
        proc = self.cli("run", str(DEMO), str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["schema"], "search-coverage-report/1.0")
        self.assertEqual(report["case_id"], "DEMO-SC-001")
        self.assertEqual(report["coverage"]["eligible"], 11)
        self.assertEqual(report["coverage"]["matched"], 8)
        self.assertEqual(report["coverage"]["coverage"], 0.7273)
        self.assertEqual(report["coverage"]["matched_identifier"], 7)
        self.assertEqual(report["coverage"]["matched_fuzzy"], 1)
        self.assertEqual(report["coverage"]["needs_review"], 1)
        self.assertEqual(report["coverage"]["coverage_upper_with_review"], 0.8182)
        self.assertEqual(report["iterations"][0]["coverage"], 0.2727)
        self.assertEqual(len(report["iterations"][0]["newly_matched"]), 3)
        self.assertTrue(report["iterations"][3]["idle"])
        categories = {key: value["category"] for key, value in miss_map(report).items()}
        self.assertEqual(categories, {"R09": "match_review", "R13": "identifier_anomaly",
                                      "R14": "compound_or_unclear"})
        stop = report["supplement"]["recommended_stop"]
        self.assertEqual(stop["decision"], "stop")
        self.assertEqual(stop["iteration_id"], "I4")
        idle_ids = [item["query_id"] for item in report["supplement"]["idle_queries"]]
        self.assertEqual(idle_ids, ["Q7"])
        self.assertEqual(report["supplement"]["duplicate_signatures"][0]["same_as"], "Q6")
        self.assertEqual(report["reference_summary"]["excluded_count"], 3)
        self.assertEqual(report["baseline"]["naive_result_defined"]["unique_returned_records"], 8)
        self.assertEqual(report["baseline"]["naive_result_defined"]["coverage"], 1.0)
        self.assertEqual(report["baseline"]["naive_result_defined"]["misses_reported"], 0)
        self.assertEqual(report["baseline"]["naive_result_defined"]["supplement_queries_claimed_as_gain"], 4)
        verified = report["baseline"]["verified_reference_denominator"]
        self.assertEqual(verified["initial_coverage"], 0.2727)
        self.assertEqual(verified["effective_supplement_queries"], 3)
        self.assertEqual(report["diagnostics"]["extra_candidates_count"], 3)
        self.assertEqual(len(report["diagnostics"]["excluded_record_hits"]), 1)
        verify = self.cli("verify", str(DEMO), str(out))
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
        result = json.loads(verify.stdout)
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(len(result["checks"]), 12)
        summary = (out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("72.73%", summary)
        self.assertIn("朴素基线对照", summary)

    def test_02_identifier_normalization(self):
        refs = [
            ref("R1", "Alpha study", doi="10.5555/abc.001", year=2020, authors=["Lee, Min"]),
            ref("R2", "Beta study", pmid="12345678", year=2021, authors=["Kim, Ho"]),
            ref("R3", "Gamma study", arxiv="2101.00001", year=2021, authors=["Park, Su"]),
        ]
        hits = [
            hit("Alpha study renamed", doi="https://doi.org/10.5555/ABC.001"),
            hit("Beta study renamed", pmid="PMID: 12345678"),
            hit("Gamma study renamed", arxiv="arXiv:2101.00001v3"),
        ]
        report = run_core(make_case(refs, [query("Q1", "study", hits)]))
        self.assertEqual(report["coverage"]["matched_identifier"], 3)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        self.assertEqual(report["misses"], [])

    def test_03_fuzzy_accept_and_below_review(self):
        refs = [
            ref("R1", "Atmospheric deposition of microplastics on alpine glaciers",
                year=2020, authors=["Voss, Lena"]),
            ref("R2", "Sediment transport in glacial streams", year=2020, authors=["Bauer, Felix"]),
        ]
        hits = [
            hit("Atmospheric deposition of microplastic on alpine glacier", year=2021, authors=["Voss, L."]),
            hit("Urban river pollution monitoring", year=2020, authors=["Bauer, F."]),
        ]
        report = run_core(make_case(refs, [query("Q1", "microplastic*", hits)]))
        rows = {row["ref_id"]: row for row in report["references"]}
        self.assertEqual(rows["R1"]["hit_status"], "matched_fuzzy")
        self.assertEqual(rows["R1"]["first_match"]["method"], "title_author_year")
        self.assertGreaterEqual(rows["R1"]["first_match"]["similarity"], 0.86)
        self.assertEqual(rows["R2"]["hit_status"], "missed")

    def test_04_review_band_is_not_counted(self):
        refs = [ref("R1", "Microplastic deposition on glacier surfaces: a field survey",
                    year=2020, authors=["Marek, Ondrej"])]
        hits = [hit("Microplastic deposition on ice surfaces", year=2020, authors=["Marek, O."])]
        report = run_core(make_case(refs, [query("Q1", "microplastic* AND deposition", hits)]))
        self.assertEqual(report["coverage"]["matched"], 0)
        self.assertEqual(report["coverage"]["needs_review"], 1)
        self.assertEqual(report["coverage"]["coverage"], 0.0)
        self.assertEqual(report["coverage"]["coverage_upper_with_review"], 1.0)
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["status"], "needs_review")
        self.assertEqual(miss["category"], "match_review")
        self.assertGreaterEqual(miss["evidence"]["candidate"]["similarity"], 0.75)
        self.assertLess(miss["evidence"]["candidate"]["similarity"], 0.86)

    def test_05_author_and_year_guards(self):
        title_a = "Microplastic deposition on alpine glacier surfaces"
        title_b = "Microplastic deposition on alpine glacier snowfields"
        refs = [
            ref("R1", title_a, year=2020, authors=["Voss, Lena"]),
            ref("R2", title_b, year=2020, authors=["Voss, Lena"]),
        ]
        hits = [
            hit(title_a, year=2020, authors=["Keller, Tomas"]),
            hit(title_b, year=2024, authors=["Voss, L."]),
        ]
        report = run_core(make_case(refs, [query("Q1", "microplastic*", hits)]))
        rows = {row["ref_id"]: row for row in report["references"]}
        self.assertEqual(rows["R1"]["hit_status"], "missed")
        self.assertEqual(rows["R2"]["hit_status"], "missed")
        self.assertEqual(report["coverage"]["matched"], 0)

    def test_06_excluded_and_duplicate_references(self):
        refs = [
            ref("R1", "Microplastic in glacier ice", year=2020, doi="10.5555/x.001", authors=["Voss, Lena"]),
            ref("R2", "Microplastic in glacier ice (preprint)", year=2019, doi="10.5555/X.001", authors=["Voss, Lena"]),
            ref("R3", "Microplastic in glacier snow", year=2020, doi="10.5555/x.003", status="Retracted"),
            ref("R4", "Microplastic in glacier air", year=2020, doi="10.5555/x.004", status="无法获取全文"),
            ref("R5", "Microplastic duplicate pointer", year=2020, doi="10.5555/x.005", duplicate_of="R1"),
            ref("R6", "Microplastic in glacier lakes", year=2020, doi="10.5555/x.006", status="maybe"),
        ]
        hits = [
            hit("Microplastic in glacier snow", doi="10.5555/x.003", year=2020),
            hit("Microplastic in glacier ice", doi="10.5555/x.001", year=2020),
        ]
        report = run_core(make_case(refs, [query("Q1", "microplastic* AND glacier", hits)]))
        self.assertEqual(report["reference_summary"]["eligible"], 2)
        rows = {row["ref_id"]: row for row in report["references"]}
        self.assertEqual(rows["R1"]["hit_status"], "matched_identifier")
        self.assertEqual(rows["R2"]["role"], "excluded")
        self.assertEqual(rows["R2"]["duplicate_of"], "R1")
        self.assertEqual(rows["R2"]["duplicate_reason"], "same_doi")
        self.assertEqual(rows["R3"]["exclusion_reason"], "retracted")
        self.assertEqual(rows["R4"]["exclusion_reason"], "no_fulltext")
        self.assertEqual(rows["R5"]["exclusion_reason"], "duplicate")
        self.assertEqual(rows["R5"]["duplicate_of"], "R1")
        self.assertEqual(rows["R6"]["role"], "eligible")
        self.assertEqual(report["coverage"]["eligible"], 2)
        self.assertEqual(report["coverage"]["matched"], 1)
        excluded_hit = report["diagnostics"]["excluded_record_hits"]
        self.assertEqual(len(excluded_hit), 1)
        self.assertEqual(excluded_hit[0]["ref_id"], "R3")
        self.assertTrue(any("unknown status" in w for w in report["diagnostics"]["warnings"]))

    def test_07_doi_conflict_is_identifier_anomaly(self):
        title = "Microplastic deposition on synthetic glaciers"
        refs = [ref("R1", title, year=2020, doi="10.5555/conf.001", authors=["Voss, Lena"])]
        hits = [hit(title, year=2020, doi="10.5555/conf.999", authors=["Voss, Lena"])]
        report = run_core(make_case(refs, [query("Q1", "microplastic* AND deposition", hits)]))
        self.assertEqual(report["coverage"]["matched"], 0)
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "identifier_anomaly")
        self.assertEqual(miss["evidence"]["conflicts"][0]["hit_doi"], "10.5555/conf.999")
        self.assertEqual(miss["evidence"]["conflicts"][0]["query_id"], "Q1")

    def test_08_miss_date_window(self):
        refs = [ref("R1", "Microplastic transport in snowpack", year=2016,
                    authors=["Bauer, Felix"], indexed_in=["EuropePMC"], abstract="microplastic transport")]
        report = run_core(make_case(refs, [
            query("Q1", "microplastic* AND transport", [], date_from=2018, date_to=2023),
            query("Q2", "microplastic* OR snow", [], date_from=2019, date_to=2024),
        ]))
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "date_window")
        self.assertEqual(len(miss["evidence"]["queries"]), 2)
        self.assertEqual(miss["evidence"]["queries"][0]["ref_year"], 2016)

    def test_09_miss_source_gap(self):
        refs = [ref("R1", "Microplastic in glacier-fed streams", year=2020,
                    authors=["Sun, Wei"], indexed_in=["Scopus"], abstract="microplastic streams")]
        report = run_core(make_case(refs, [
            query("Q1", "microplastic* AND stream*", [], source="EuropePMC"),
            query("Q2", "microplastic*", [], source="Crossref"),
        ]))
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "source_gap")
        self.assertEqual(miss["evidence"]["indexed_in"], ["scopus"])
        self.assertEqual(miss["evidence"]["queried_sources"], ["crossref", "europepmc"])

    def test_10_miss_field_restriction(self):
        refs = [ref("R1", "Ablation-driven release of microplastics from ice cores", year=2021,
                    authors=["Hansen, Ida"], indexed_in=["EuropePMC"],
                    abstract="Meltwater from glacier ice cores releases microplastics during ablation.")]
        report = run_core(make_case(refs, [
            query("Q1", "microplastic* AND glacier*", [], fields=["title"]),
        ]))
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "field_restriction")
        self.assertEqual(miss["evidence"]["query_id"], "Q1")
        self.assertEqual(miss["evidence"]["fields_searched"], ["title"])
        self.assertEqual(miss["evidence"]["fields_satisfied"], ["abstract"])

    def test_11_miss_synonym_gap(self):
        refs = [ref("R1", "Cryoconite holes as sinks for atmospheric microfibres", year=2019,
                    authors=["Ibarra, Nerea"], indexed_in=["EuropePMC"],
                    abstract="Airborne microfibres accumulate in cryoconite holes.")]
        concepts = [{"concept": "microplastic_fibres",
                     "terms": ["microplastic", "microplastics", "microfibre", "microfibres"]}]
        report = run_core(make_case(refs, [query("Q1", "microplastic* AND cryoconite", [])], concepts))
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "synonym_gap")
        pair = miss["evidence"]["pairs"][0]
        self.assertEqual(pair["concept"], "microplastic_fibres")
        self.assertEqual(pair["query_term"], "microplastic")
        self.assertEqual(pair["ref_term"], "microfibres")
        self.assertIn("title", pair["found_in"])

    def test_12_miss_retrieval_gap(self):
        refs = [ref("R1", "Microplastic transport in glacial meltwater ponds", year=2019,
                    authors=["Alvarez, Marta"], indexed_in=["EuropePMC"],
                    abstract="We measured microplastic transport in glacial meltwater ponds.")]
        report = run_core(make_case(refs, [
            query("Q1", "microplastic* AND transport", [], source="EuropePMC",
                  fields=["title", "abstract"], date_from=2018, date_to=2023),
        ]))
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "retrieval_gap")
        self.assertEqual(miss["evidence"]["queries"][0]["query_id"], "Q1")

    def test_13_miss_identifier_anomaly_and_compound(self):
        refs = [
            ref("R1", "Microplastic and sediment transport in glacier caves", year=2020,
                doi="10.5555 gd 2020 113", indexed_in=["EuropePMC"]),
            ref("R2", "Microplastic study without year", indexed_in=["EuropePMC"]),
            ref("R3", "Ice cave sediment dynamics", year=2020, indexed_in=["EuropePMC"],
                abstract="Sediment dynamics in ice caves."),
        ]
        report = run_core(make_case(refs, [query("Q1", "microplastic* AND glacier*", [],
                                                 date_from=2018, date_to=2023)]))
        misses = miss_map(report)
        self.assertEqual(misses["R1"]["category"], "identifier_anomaly")
        self.assertTrue(any("DOI" in reason for reason in misses["R1"]["evidence"]["reasons"]))
        self.assertEqual(misses["R2"]["category"], "identifier_anomaly")
        self.assertTrue(any("年份" in reason for reason in misses["R2"]["evidence"]["reasons"]))
        self.assertEqual(misses["R3"]["category"], "compound_or_unclear")
        self.assertEqual(misses["R3"]["evidence"]["closest_query"], "Q1")
        self.assertIn("microplastic*", misses["R3"]["evidence"]["missing_terms"])
    def test_14_query_replay_boolean_semantics(self):
        ast = core.parse_query("alpha OR beta AND gamma")
        self.assertTrue(core.evaluate_query(ast, "alpha only"))
        self.assertFalse(core.evaluate_query(ast, "beta only"))
        self.assertTrue(core.evaluate_query(ast, "beta gamma"))
        ast = core.parse_query("(alpha OR beta) AND NOT gamma")
        self.assertTrue(core.evaluate_query(ast, "alpha delta"))
        self.assertFalse(core.evaluate_query(ast, "alpha gamma"))
        ast = core.parse_query('"micro plastic" AND micro*')
        self.assertTrue(core.evaluate_query(ast, "Micro-plastic debris in microfibres"))
        self.assertFalse(core.evaluate_query(ast, "micro plastics debris"))
        self.assertTrue(core.evaluate_query(core.parse_query("glacier snow"), "snow on a glacier"))
        for bad in ["", "   ", "microplastic* AND (glacier", '"unbalanced', "AND glacier", "NOT"]:
            with self.assertRaises(core.QueryError) as ctx:
                core.parse_query(bad)
            self.assertTrue(str(ctx.exception))

    def test_15_supplement_effective_idle_and_repeat_signature(self):
        refs = [ref("R1", "Microplastic in synthetic lake", year=2020, doi="10.5555/s.001",
                    authors=["Doe, Jane"])]
        hit_r1 = hit("Microplastic in synthetic lake", doi="10.5555/s.001", year=2020)
        hit_noise = hit("Unrelated river sediment study", year=2019)
        data = make_case(refs, [])
        data["iterations"] = [
            {"iteration_id": "I1", "label": "initial", "queries": [
                query("Q1", "microplastic*", [], fields=["title"]),
            ]},
            {"iteration_id": "I2", "label": "supplement-1", "queries": [
                query("Q2", "microplastic*", [hit_r1], fields=["title"]),
                query("Q3", "microplastic* AND lake", [hit_r1], fields=["title"]),
                query("Q4", "microplastic* OR sediment", [hit_noise], fields=["title"]),
            ]},
            {"iteration_id": "I3", "label": "supplement-2", "queries": [
                query("Q5", "microplastic* OR sediment", [hit_noise], fields=["title"]),
            ]},
        ]
        report = run_core(data)
        self.assertEqual(report["iterations"][0]["marginal_gain"], 0.0)
        self.assertFalse(report["iterations"][1]["idle"])
        self.assertEqual(report["iterations"][1]["marginal_gain"], 1.0)
        self.assertTrue(report["iterations"][2]["idle"])
        self.assertEqual(report["iterations"][2]["marginal_gain"], 0.0)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        effective = [item["query_id"] for item in report["supplement"]["effective_queries"]]
        self.assertEqual(effective, ["Q2"])
        idle = {item["query_id"]: item for item in report["supplement"]["idle_queries"]}
        self.assertEqual(idle["Q3"]["reason"], "no_new_records")
        self.assertEqual(idle["Q3"]["redundant_signature_of"], "Q2")
        self.assertEqual(idle["Q4"]["reason"], "new_records_no_reference_gain")
        self.assertEqual(idle["Q5"]["redundant_signature_of"], "Q4")
        self.assertEqual(report["reference_summary"]["excluded_count"], 0)

    def test_16_stop_rule_variants(self):
        ref_complete = make_case(
            [ref("R1", "Microplastic in synthetic lake", year=2020, doi="10.5555/c.001", authors=["Doe, Jane"])],
            [])
        ref_complete["iterations"] = [
            {"iteration_id": "I1", "label": "initial", "queries": [query("Q1", "microplastic*", [])]},
            {"iteration_id": "I2", "label": "supplement-1", "queries": [
                query("Q2", "microplastic* AND lake",
                      [hit("Microplastic in synthetic lake", doi="10.5555/c.001", year=2020)])]},
        ]
        stop = run_core(ref_complete)["supplement"]["recommended_stop"]
        self.assertEqual(stop["decision"], "stop_complete")
        self.assertEqual(stop["iteration_id"], "I2")
        self.assertEqual(stop["residual_misses"], 0)
        ref_continue = make_case(
            [
                ref("R1", "Microplastic in synthetic lake", year=2020, doi="10.5555/c.002", authors=["Doe, Jane"]),
                ref("R2", "Ice cave sediment dynamics", year=2020, indexed_in=["EuropePMC"]),
            ],
            [])
        ref_continue["iterations"] = [
            {"iteration_id": "I1", "label": "initial", "queries": [query("Q1", "microplastic*", [])]},
            {"iteration_id": "I2", "label": "supplement-1", "queries": [
                query("Q2", "microplastic* AND lake",
                      [hit("Microplastic in synthetic lake", doi="10.5555/c.002", year=2020)])]},
        ]
        stop = run_core(ref_continue)["supplement"]["recommended_stop"]
        self.assertEqual(stop["decision"], "continue")
        self.assertEqual(stop["residual_misses"], 1)
        ref_single = run_core(make_case(
            [ref("R1", "Microplastic in synthetic lake", year=2020, doi="10.5555/c.003")],
            [query("Q1", "microplastic*", [])]))
        self.assertEqual(ref_single["supplement"]["recommended_stop"]["decision"], "no_supplement_rounds")

    def test_17_invalid_query_skipped_with_error(self):
        refs = [ref("R1", "Microplastic synthetic study", year=2020, doi="10.5555/q.001",
                    authors=["Doe, Jane"])]
        report = run_core(make_case(refs, [
            query("Q1", "microplastic* AND (lake", []),
            query("Q2", "microplastic*", [hit("Microplastic synthetic study", doi="10.5555/q.001", year=2020)]),
        ]))
        self.assertEqual(report["coverage"]["matched"], 1)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        errors = report["diagnostics"]["errors"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["query_id"], "Q1")
        self.assertIn("parenthes", errors[0]["error"])
        statuses = {q["query_id"]: q["status"] for q in report["query_stats"]}
        self.assertEqual(statuses["Q1"], "skipped_invalid_query")
        self.assertEqual(statuses["Q2"], "ok")
        self.assertTrue(any("Q1" in w and "skipped" in w for w in report["diagnostics"]["warnings"]))
        result = core.verify_report(make_case(refs, [
            query("Q1", "microplastic* AND (lake", []),
            query("Q2", "microplastic*", [hit("Microplastic synthetic study", doi="10.5555/q.001", year=2020)]),
        ]), report)
        self.assertTrue(result["ok"], [c for c in result["checks"] if not c["ok"]])

    def test_18_cli_error_messages(self):
        missing = self.tmp / "no_refs.json"
        missing.write_text(json.dumps({"case_id": "X", "queries": []}), encoding="utf-8")
        proc = self.cli("run", str(missing), str(self.tmp / "o1"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no reference list found", proc.stderr)
        broken = self.tmp / "broken.json"
        broken.write_text('{"case_id": "X", "reference_set": [', encoding="utf-8")
        proc = self.cli("inspect", str(broken))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("invalid JSON", proc.stderr)
        proc = self.cli("run", str(self.tmp / "absent.json"), str(self.tmp / "o2"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not found", proc.stderr)
        array_file = self.tmp / "array.json"
        array_file.write_text("[1, 2, 3]", encoding="utf-8")
        proc = self.cli("inspect", str(array_file))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("JSON object", proc.stderr)
        proc = self.cli("frobnicate")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown command", proc.stderr)
        proc = self.cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage:", proc.stdout)

    def test_19_bom_input_accepted(self):
        data = make_case([ref("R1", "Microplastic in synthetic ice", year=2020, doi="10.5555/b.001")],
                         [query("Q1", "microplastic*", [
                             hit("Microplastic in synthetic ice", doi="10.5555/b.001", year=2020)])])
        path = self.tmp / "bom.json"
        path.write_bytes(b"\xef\xbb\xbf" + json.dumps(data, ensure_ascii=False).encode("utf-8"))
        out = self.tmp / "out-bom"
        proc = self.cli("run", str(path), str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        self.assertEqual(brief["coverage"], 1.0)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["case_id"], "T-001")

    def test_20_verify_detects_tampering(self):
        out = self.tmp / "out-tamper"
        self.assertEqual(self.cli("run", str(DEMO), str(out)).returncode, 0)
        report_path = out / "report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report["coverage"]["missed"] = 5
        report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        proc = self.cli("verify", str(DEMO), str(out))
        self.assertEqual(proc.returncode, 1)
        result = json.loads(proc.stdout)
        self.assertFalse(result["ok"])
        failed = [check["name"] for check in result["checks"] if not check["ok"]]
        self.assertIn("coverage_arithmetic", failed)
        self.assertIn("report_matches_recomputation", failed)
        report_path.unlink()
        proc = self.cli("verify", str(DEMO), str(out))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("report.json not found", proc.stderr)

    def test_21_determinism_byte_identical(self):
        out1 = self.tmp / "det1"
        out2 = self.tmp / "det2"
        self.assertEqual(self.cli("demo", str(out1)).returncode, 0)
        self.assertEqual(self.cli("demo", str(out2)).returncode, 0)
        self.assertEqual((out1 / "report.json").read_bytes(), (out2 / "report.json").read_bytes())
        self.assertEqual((out1 / "summary.md").read_bytes(), (out2 / "summary.md").read_bytes())
        data = json.loads(BAD.read_text(encoding="utf-8"))
        self.assertEqual(json.dumps(run_core(data), sort_keys=True), json.dumps(run_core(data), sort_keys=True))

    def test_22_inspect_aliases_and_nested_paths(self):
        data = {
            "case_id": "NEST-1",
            "materials": {"gold_set": [{
                "id": "N1", "title": "Microplastic in synthetic ice", "year": 2020,
                "doi": "10.5555/n.001", "authors": ["Doe, Jane"]}]},
            "search_log": [{
                "id": "NQ1", "database": "EuropePMC", "query_string": "microplastic*",
                "results": [{"title": "Microplastic in synthetic ice", "doi": "10.5555/n.001", "year": 2020}]}],
        }
        path = self.write_case(data, "nested.json")
        proc = self.cli("inspect", path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["reference_list_path"], "$.materials.gold_set")
        self.assertEqual(info["query_list_path"], "$.search_log")
        self.assertEqual(info["reference_count"], 1)
        self.assertEqual(info["query_layout"], "flat")
        self.assertEqual(info["query_count"], 1)
        self.assertTrue(info["ready_to_run"])
        report = run_core(data)
        self.assertEqual(report["case_id"], "NEST-1")
        self.assertEqual(report["coverage"]["matched"], 1)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        proc = self.cli("inspect", str(BAD))
        self.assertEqual(proc.returncode, 0)
        bad_info = json.loads(proc.stdout)
        self.assertEqual(len(bad_info["invalid_queries"]), 1)
        self.assertEqual(bad_info["invalid_queries"][0]["query_id"], "BQ1")

    def test_23_bad_case_runs_with_diagnostics(self):
        out = self.tmp / "out-bad"
        proc = self.cli("run", str(BAD), str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["diagnostics"]["errors"]), 1)
        self.assertGreaterEqual(len(report["diagnostics"]["warnings"]), 5)
        rows = {row["ref_id"]: row for row in report["references"]}
        self.assertEqual(rows["B2"]["hit_status"], "missed")
        self.assertEqual(rows["B3"]["exclusion_reason"], "duplicate")
        self.assertEqual(rows["B3"]["duplicate_of"], "B1")
        self.assertEqual(rows["B4"]["role"], "eligible")
        misses = miss_map(report)
        self.assertEqual(misses["B2"]["category"], "identifier_anomaly")
        self.assertEqual(misses["B1"]["category"], "date_window")
        self.assertEqual(report["coverage"]["eligible"], 4)
        self.assertEqual(report["coverage"]["matched"], 0)
        self.assertEqual(report["coverage"]["coverage"], 0.0)
        self.assertEqual(len(report["diagnostics"]["excluded_record_hits"]), 0)
        self.assertEqual(report["diagnostics"]["extra_candidates_count"], 0)
        self.assertTrue(any("summary" in w for w in report["diagnostics"]["warnings"]))
        self.assertTrue(any("not a list" in w for w in report["diagnostics"]["warnings"]))
        self.assertTrue(any("after date_to" in w for w in report["diagnostics"]["warnings"]))
        verify = self.cli("verify", str(BAD), str(out))
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_24_empty_and_all_excluded_reference_set(self):
        data = make_case(
            [ref("R1", "Retracted synthetic paper", year=2020, status="retracted"),
             ref("R2", "Duplicate synthetic pointer", year=2020, duplicate_of="R1")],
            [query("Q1", "microplastic*", [
                hit("Retracted synthetic paper", year=2020),
                hit("Unrelated synthetic record", year=2021)])])
        report = run_core(data)
        self.assertEqual(report["coverage"]["eligible"], 0)
        self.assertEqual(report["coverage"]["matched"], 0)
        self.assertIsNone(report["coverage"]["coverage"])
        self.assertIsNone(report["coverage"]["miss_rate"])
        self.assertEqual(report["misses"], [])
        self.assertEqual(report["supplement"]["recommended_stop"]["decision"], "no_supplement_rounds")
        self.assertEqual(report["diagnostics"]["extra_candidates_count"], 1)
        self.assertEqual(len(report["diagnostics"]["excluded_record_hits"]), 1)
        result = core.verify_report(data, report)
        self.assertTrue(result["ok"], [c for c in result["checks"] if not c["ok"]])

    def test_25_baseline_cli_contrast(self):
        proc = self.cli("baseline", str(DEMO))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        naive = brief["baseline"]["naive_result_defined"]
        verified = brief["baseline"]["verified_reference_denominator"]
        self.assertEqual(naive["coverage"], 1.0)
        self.assertEqual(naive["misses_reported"], 0)
        self.assertEqual(naive["unique_returned_records"], 8)
        self.assertEqual(naive["supplement_queries_claimed_as_gain"], 4)
        self.assertEqual(verified["initial_coverage"], 0.2727)
        self.assertEqual(verified["final_coverage"], 0.7273)
        self.assertEqual(verified["effective_supplement_queries"], 3)
        self.assertEqual(verified["misses_reported"], 3)
        self.assertEqual(brief["stop"]["decision"], "stop")
        self.assertEqual(brief["miss_category_counts"], {
            "identifier_anomaly": 1, "match_review": 1, "compound_or_unclear": 1})


    def test_26_real_api_response_shapes(self):
        data = {
            "case_id": "REAL-API-1",
            "reference_set": [
                {"ref_id": "R1", "titles": ["Microplastic deposition on alpine glaciers"],
                 "DOI": "10.5555/real.001", "author": [{"family": "Voss", "given": "Lena"}],
                 "issued": {"date-parts": [[2020, 3, 1]]}, "indexed_in": ["Europe PMC"]},
                {"ref_id": "R2", "title": "Cryoconite holes as sinks for atmospheric microfibres",
                 "pubYear": 2019, "authorString": "Ibarra N, Keller T", "indexed_in": ["EuropePMC"]},
            ],
            "queries": [
                {"query_id": "Q1", "database": "Europe PMC", "query_string": "microplastic*",
                 "fields": "title,abstract",
                 "response": {"status": "ok", "message": {"items": [
                     {"title": ["Microplastic deposition on alpine glaciers"], "DOI": "10.5555/real.001",
                      "author": [{"family": "Voss", "given": "L."}], "issued": {"date-parts": [[2020]]}}]}}},
                {"query_id": "Q2", "database": "EuropePMC", "query_string": "microfibre*",
                 "fields": ["title", "abstract"], "hits": []},
                {"query_id": "Q3", "database": "EuropePMC", "query_string": "cryoconite*",
                 "fields": ["title"], "hits": {"import_states": [
                     {"stage": "s1", "records": [{"title": "Glacier tourism study", "pubYear": 2018}]},
                     {"stage": "s2", "records": [{"title": "Cryoconite holes as sinks for atmospheric microfibres",
                                                  "authorString": "Ibarra N", "pubYear": 2019}]},
                 ]}},
            ],
        }
        report = run_core(data)
        self.assertEqual(report["coverage"]["eligible"], 2)
        self.assertEqual(report["coverage"]["matched"], 2)
        self.assertEqual(report["coverage"]["matched_identifier"], 1)
        self.assertEqual(report["coverage"]["matched_fuzzy"], 1)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        self.assertFalse(any("no hits list" in w for w in report["diagnostics"]["warnings"]))
        self.assertEqual(report["diagnostics"]["extra_candidates_count"], 1)
        self.assertTrue(core.verify_report(data, report)["ok"])

    def test_27_dict_containers_source_and_rounds(self):
        data = {
            "case_id": "DICT-1",
            "reference_set": {"nodes": [
                {"id": "R1", "title": "Microplastic in glacier snow", "year": 2020,
                 "indexed_in": ["Europe PMC"], "abstract": "microplastic snow"},
            ]},
            "queries": [
                {"id": "Q1", "database": "EuropePMC", "query_string": "microplastic* AND glacier*",
                 "fields": ["title", "abstract"], "round": "Round 1", "hits": []},
                {"id": "Q2", "database": "europepmc", "query_string": "microplastic* AND snow",
                 "fields": ["title", "abstract"], "round": "Round 2", "hits": []},
            ],
        }
        report = run_core(data)
        self.assertEqual(report["coverage"]["eligible"], 1)
        self.assertEqual(len(report["iterations"]), 2)
        self.assertEqual(report["iterations"][0]["phase"], "initial")
        self.assertEqual(report["iterations"][1]["phase"], "supplement")
        self.assertEqual(report["iterations"][1]["iteration_id"], "I2")
        miss = miss_map(report)["R1"]
        self.assertEqual(miss["category"], "retrieval_gap")
        info = core.inspect_case(data)
        self.assertEqual(info["reference_list_path"], "$.reference_set")
        self.assertTrue(info["ready_to_run"])

    def test_28_result_command_contract_mapping(self):
        data = {
            "case_id": "RESULT-1",
            "output_contract": {"required_fields": [
                "case_id", "status", "coverage", "hits", "misses",
                "uncertainties", "change_records", "unprovided_field"]},
            "quality_checks": {"sample": ["R1"], "note": "manual spot check sample"},
            "reference_set": [
                {"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                 "doi": "10.5555/res.001", "authors": ["Doe, Jane"]},
                {"ref_id": "R2", "title": "Unmatched synthetic glacier study", "year": 2020,
                 "indexed_in": ["EuropePMC"], "abstract": "glacier study"},
            ],
            "queries": [{"query_id": "Q1", "source": "EuropePMC", "fields": ["title", "abstract"],
                         "query": "microplastic*", "hits": [
                             {"title": "Microplastic in synthetic ice", "doi": "10.5555/res.001", "year": 2020}]}],
        }
        path = self.write_case(data, "result_case.json")
        out = self.tmp / "out-result"
        proc = self.cli("result", path, str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        self.assertEqual(brief["status"], "partial")
        self.assertEqual(brief["missing_contract_fields"], ["unprovided_field"])
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "RESULT-1")
        self.assertEqual(result["output_contract"], data["output_contract"])
        self.assertEqual(result["change_records"], result["change_log"])
        self.assertIn("quality_checks", result["preserved_input_sections"])
        status = result["contract_fields_status"]
        self.assertIn("unprovided_field", status["missing"])
        self.assertIn("misses", status["present"])
        self.assertTrue(any(u["type"] == "compound_or_unclear" for u in result["uncertainties"]))
        self.assertEqual(result["coverage"]["eligible"], 2)
        self.assertEqual(result["coverage"]["matched"], 1)
        verify = self.cli("verify", path, str(out))
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
        vres = json.loads(verify.stdout)
        self.assertTrue(vres["ok"])
        self.assertTrue(vres.get("result_checked"))
        names = [c["name"] for c in vres["checks"]]
        self.assertIn("result_contract_status_recorded", names)
        result_path = out / "result.json"
        tampered = json.loads(result_path.read_text(encoding="utf-8"))
        tampered["coverage"]["matched"] = 2
        tampered["coverage"]["coverage"] = 1.0
        result_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
        verify2 = self.cli("verify", path, str(out))
        self.assertEqual(verify2.returncode, 1)
        self.assertFalse(json.loads(verify2.stdout)["ok"])

    def test_29_inspect_reports_contract_and_unmapped(self):
        data = {
            "case_id": "INSPECT-1",
            "output_contract": ["case_id", "coverage", {"name": "misses"}],
            "adjudication_notes": {"reviewed_by": "synthetic reviewer"},
            "reference_set": [{"ref_id": "R1", "title": "Synthetic ice study", "year": 2020}],
            "queries": [],
        }
        path = self.write_case(data, "inspect_case.json")
        proc = self.cli("inspect", path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["output_contract_fields"], ["case_id", "coverage", "misses"])
        self.assertEqual(info["unmapped_section_keys"], ["adjudication_notes"])
        self.assertEqual(info["query_layout"], "none")
        report = run_core(data)
        self.assertEqual(report["coverage"]["eligible"], 1)
        self.assertEqual(report["coverage"]["coverage"], 0.0)
        self.assertFalse(any("no query list" in w for w in report["diagnostics"]["warnings"]))
        result = core.build_result(data, report)
        self.assertEqual(result["contract_fields_status"]["missing"], [])
        self.assertIn("adjudication_notes", result["preserved_input_sections"])

    def test_30_material_scan_reference_graph_and_flags(self):
        case = {
            "case_id": "SCAN-1",
            "research_question": "synthetic attachment case",
            "queries": [query("Q1", "microplastic* AND glacier*", [
                hit("Microplastic in synthetic glacier ice", doi="10.5555/scan.001", year=2020)])],
        }
        self.write_case(case, "case.json")
        graph = {
            "nodes": [
                {"id": "R1", "title": "Microplastic in synthetic glacier ice", "year": 2020,
                 "doi": "10.5555/scan.001", "authors": ["Voss, Lena"], "fulltext_available": True},
                {"id": "R2", "title": "Synthetic glacier review without fulltext", "year": 2021,
                 "indexed_in": ["EuropePMC"], "retained": False},
                {"id": "R3", "title": "Synthetic glacier hydrology", "year": 2021,
                 "indexed_in": ["EuropePMC"], "abstract": "hydrology"},
            ],
            "edges": [{"source": "R1", "target": "R3", "type": "cites"}],
        }
        (self.tmp / "reference_graph.json").write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
        path = str(self.tmp / "case.json")
        proc = self.cli("inspect", path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertTrue(info["reference_graph_detected"])
        self.assertEqual(info["eligible_count"], 2)
        self.assertEqual(info["excluded_count"], 1)
        out = self.tmp / "out-scan"
        proc = self.cli("run", path, str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        self.assertEqual(brief["eligible"], 2)
        self.assertEqual(brief["coverage"], 0.5)
        self.assertEqual(brief["input_scan_scanned"], 1)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["reference_graph"]["nodes"], 3)
        self.assertEqual(report["reference_graph"]["edges"], 1)
        self.assertTrue(report["reference_graph"]["used_as_reference_list"])
        self.assertFalse(report["reference_graph"]["applied"])
        excluded = report["reference_summary"]["excluded"][0]
        self.assertEqual(excluded["ref_id"], "R2")
        self.assertEqual(excluded["reason"], "no_fulltext")
        self.assertEqual(excluded["derived_from_flag"], "retained")
        scan = report["input_scan"]
        self.assertEqual(scan["scanned"][0]["name"], "reference_graph.json")
        self.assertEqual(scan["scanned"][0]["role"], "reference_graph")
        verify = self.cli("verify", path, str(out))
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_31_quality_review_agreement_and_adjudicated_coverage(self):
        data = {
            "case_id": "QUAL-1",
            "reference_set": [
                {"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                 "doi": "10.5555/q.001", "authors": ["Doe, Jane"]},
                {"ref_id": "R2", "title": "Microplastic in synthetic glacier snow", "year": 2021,
                 "indexed_in": ["EuropePMC"], "abstract": "microplastic snow"},
                {"ref_id": "R3", "title": "Glacier hydrology baseline study", "year": 2020,
                 "indexed_in": ["EuropePMC"], "abstract": "hydrology only"},
            ],
            "queries": [query("Q1", "microplastic*", [
                hit("Microplastic in synthetic ice", doi="10.5555/q.001", year=2020)])],
            "quality_review": {
                "reviewer": "synthetic reviewer",
                "decisions": [
                    {"ref_id": "R1", "human_hit_status": "hit", "agrees_with_auto": True},
                    {"ref_id": "R2", "human_hit_status": "hit", "agrees_with_auto": False,
                     "note": "screened as relevant"},
                    {"ref_id": "R3", "human_hit_status": "miss", "agrees_with_auto": True},
                    {"ref_id": "R9", "human_hit_status": "hit"},
                ],
            },
        }
        report = run_core(data)
        qr = report["quality_review"]
        self.assertTrue(qr["found"])
        self.assertEqual(qr["adjudication_count"], 3)
        self.assertEqual(qr["agreed"], 2)
        self.assertEqual(qr["disagreed"], 1)
        self.assertEqual(qr["agreement_rate"], 0.6667)
        self.assertEqual(qr["unmatched_ids"], ["R9"])
        self.assertEqual(qr["coverage_adjudicated"], 0.6667)
        self.assertEqual(qr["coverage_adjudicated_delta"], 0.3334)
        self.assertEqual(qr["disagreements"][0]["ref_id"], "R2")
        self.assertEqual(report["coverage"]["matched"], 1)
        self.assertEqual(report["coverage"]["coverage"], 0.3333)
        self.assertEqual(report["workflows"]["sections"][0]["section"], "quality_review")
        result = core.build_result(data, report)
        self.assertTrue(any(u["type"] == "quality_review_disagreement" for u in result["uncertainties"]))
        self.assertTrue(any(u["type"] == "quality_review_unmatched_ids" for u in result["uncertainties"]))
        self.assertIn("quality_review", result["preserved_input_sections"])
        self.assertTrue(core.verify_report(data, report)["ok"])
        self.assertTrue(core.verify_result(data, report, result)["ok"])

    def test_32_source_canonicalization_pubmed_vs_pmc(self):
        self.assertFalse(core.source_matches("PubMed", ["PubMed Central"]))
        self.assertFalse(core.source_matches("PMC", ["PubMed"]))
        self.assertTrue(core.source_matches("Europe PMC", ["europepmc rest"]))
        self.assertTrue(core.source_matches("Web of Science", ["wos"]))
        refs = [{"ref_id": "R1", "title": "Microplastic in synthetic lake", "year": 2020,
                 "authors": ["Doe, Jane"], "indexed_in": ["PubMed Central"], "abstract": "microplastic lake"}]
        report = run_core(make_case(refs, [query("Q1", "microplastic*", [], source="PubMed")]))
        self.assertEqual(miss_map(report)["R1"]["category"], "source_gap")
        refs2 = [{"ref_id": "R1", "title": "Microplastic in synthetic lake", "year": 2020,
                  "authors": ["Doe, Jane"], "indexed_in": ["Europe PMC"], "abstract": "microplastic lake"}]
        report2 = run_core(make_case(refs2, [query("Q1", "microplastic*", [], source="europepmc rest")]))
        self.assertEqual(miss_map(report2)["R1"]["category"], "retrieval_gap")

    def test_33_dict_contract_and_output_budget(self):
        refs = [ref("R0%d" % i, "Microplastic in synthetic site %d" % i, year=2020,
                    doi="10.5555/bud.00%d" % i, authors=["Doe, Jane"], abstract="microplastic")
                for i in (1, 2, 3)]
        hits = [hit("Microplastic in synthetic site %d" % i, doi="10.5555/bud.00%d" % i, year=2020)
                for i in (1, 2, 3)]
        data = make_case(refs, [query("Q1", "microplastic*", hits)], case_id="BUDGET-1")
        data["output_contract"] = {"coverage": "number 0..1", "misses": "list",
                                   "coverage_summary": "object", "quality_review": "object",
                                   "version": "1.0"}
        data["bulk_appendix"] = {"note": "x" * 9000,
                                 "rows": [{"idx": i, "value": "row-%03d" % i} for i in range(200)]}
        path = self.write_case(data, "budget_case.json")
        info = core.inspect_case(json.loads(json.dumps(data)))
        self.assertEqual(sorted(info["output_contract_fields"]),
                         ["coverage", "coverage_summary", "misses", "quality_review"])
        out = self.tmp / "out-budget"
        proc = self.cli("result", path, str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        self.assertEqual(brief["missing_contract_fields"], [])
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        preserved = result["preserved_input_sections"]
        self.assertIs(preserved["bulk_appendix"]["omitted"], True)
        self.assertEqual(preserved["bulk_appendix"]["reason"], "section_too_large_for_result_budget")
        self.assertGreater(preserved["bulk_appendix"]["serialized_chars"], 6000)
        self.assertIn("bulk_appendix", result["preserved_stubbed_sections"])
        budget = result["output_budget"]
        self.assertEqual(budget["limit_chars"], 120000)
        self.assertIs(budget["within_budget"], True)
        self.assertEqual(budget["final_chars"], len(json.dumps(result, ensure_ascii=False)))
        self.assertLessEqual(budget["final_chars"], 120000)
        verify = self.cli("verify", path, str(out))
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
        checks = {c["name"]: c["ok"] for c in json.loads(verify.stdout)["checks"]}
        self.assertTrue(checks["result_output_budget_within"])
        self.assertTrue(checks["result_quality_review_matches_report"])

    def test_34_import_states_as_iterations_and_workflow_echo(self):
        data = {
            "case_id": "IMP-1",
            "reference_set": [
                {"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                 "doi": "10.5555/imp.001", "authors": ["Doe, Jane"]},
                {"ref_id": "R2", "title": "Microplastic in synthetic glacier snow", "year": 2021,
                 "indexed_in": ["EuropePMC"], "abstract": "microplastic snow"},
            ],
            "import_states": [
                {"state_id": "s1", "order": 1, "stage": "initial import", "records": [],
                 "queries": [query("IQ1", "microplastic*", [
                     hit("Microplastic in synthetic ice", doi="10.5555/imp.001", year=2020)])]},
                {"state_id": "s2", "order": 2, "stage": "supplement", "records": [],
                 "queries": [query("IQ2", "glacier* AND snow", [
                     hit("Microplastic in synthetic glacier snow", year=2021)])]},
            ],
            "workflow": {"name": "manual screening workflow", "executed": False,
                         "steps": [{"step": "screen", "executed": False},
                                   {"step": "adjudicate", "executed": False}]},
        }
        report = run_core(data)
        self.assertEqual(len(report["iterations"]), 2)
        self.assertEqual([it["iteration_id"] for it in report["iterations"]], ["s1", "s2"])
        self.assertEqual([it["phase"] for it in report["iterations"]], ["initial", "supplement"])
        self.assertEqual(report["coverage"]["eligible"], 2)
        self.assertEqual(report["coverage"]["matched"], 2)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        self.assertEqual(report["iterations"][1]["newly_matched"], ["R2"])
        imp = report["import_state"]
        self.assertTrue(imp["present"])
        self.assertEqual(imp["scope"], "organizer_local_incremental")
        self.assertEqual(imp["sections"], ["import_states"])
        self.assertEqual([st["state_id"] for st in imp["states"]], ["s1", "s2"])
        self.assertEqual([st["section"] for st in imp["states"]], ["import_states", "import_states"])
        wf = report["workflows"]
        self.assertTrue(wf["found"])
        self.assertIs(wf["executed"], False)
        self.assertEqual(wf["sections"][0]["section"], "workflow")
        self.assertEqual(wf["sections"][0]["step_count"], 2)
        self.assertIs(wf["sections"][0]["declared_executed"], False)
        result = core.build_result(data, report)
        self.assertTrue(any(u["type"] == "organizer_local_import_scope" for u in result["uncertainties"]))
        self.assertTrue(any("organizer_local_incremental" in item for item in result["limitations"]))
        self.assertIs(result["workflows"]["executed"], False)
        rep_checks = {c["name"]: c["ok"] for c in core.verify_report(data, report)["checks"]}
        self.assertTrue(rep_checks["quality_review_reconciles"])
        self.assertTrue(core.verify_result(data, report, result)["ok"])

    def test_35_preserved_budget_no_scan_and_determinism(self):
        data = {
            "case_id": "CAP-1",
            "research_question": "preserved budget case",
            "reference_set": [{"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                               "doi": "10.5555/cap.001", "authors": ["Doe, Jane"]}],
            "queries": [query("Q1", "microplastic*", [
                hit("Microplastic in synthetic ice", doi="10.5555/cap.001", year=2020)])],
            "note_extra": "small note value",
            "small_section": {"alpha": 1},
            "large_section": {"blob": "q" * 8000},
        }
        for i in range(1, 16):
            data["zz_extra_%02d" % i] = {"blob": "z" * (300 + i)}
        report = run_core(data)
        result = core.build_result(data, report)
        preserved = result["preserved_input_sections"]
        self.assertEqual(preserved["small_section"], {"alpha": 1})
        self.assertIs(preserved["large_section"]["omitted"], True)
        self.assertEqual(preserved["large_section"]["reason"], "section_too_large_for_result_budget")
        self.assertTrue(any(isinstance(item, dict) and item.get("omitted") is True
                            and item.get("reason") == "preserved_section_budget_exhausted"
                            for item in preserved.values()))
        self.assertIn("large_section", result["preserved_stubbed_sections"])
        verbatim = sum(len(json.dumps(v, ensure_ascii=False)) for v in preserved.values()
                       if not (isinstance(v, dict) and v.get("omitted") is True))
        self.assertLessEqual(verbatim, core.PRESERVED_TOTAL_CHARS)
        self.assertTrue(core.verify_result(data, report, result)["ok"])
        path = self.write_case(data, "cap_case.json")
        graph = {"nodes": [{"id": "G1", "title": "Synthetic glacier hydrology", "year": 2021,
                            "indexed_in": ["EuropePMC"], "abstract": "hydrology"}],
                 "edges": []}
        (self.tmp / "reference_graph.json").write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
        proc = self.cli("inspect", path, "--no-scan")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["reference_count"], 1)
        self.assertEqual(info["input_scan_scanned"], 0)
        self.assertFalse(info["reference_graph_detected"])
        out = self.tmp / "out-noscan"
        proc = self.cli("run", path, str(out), "--no-scan")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report_ns = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report_ns["input_scan"]["scanned"], [])
        self.assertEqual(report_ns["quality_review"]["sections"], [])
        self.assertFalse(report_ns["reference_graph"]["found"])
        out2 = self.tmp / "out-scan-on"
        proc = self.cli("run", path, str(out2))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        self.assertEqual(brief["input_scan_scanned"], 1)
        report_on = json.loads((out2 / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(report_on["reference_graph"]["found"])
        self.assertEqual(report_on["coverage"]["eligible"], 1)
        self.assertEqual(report_on["coverage"]["coverage"], 1.0)


    def test_36_explicit_pointer_materials_in_place(self):
        base = self.tmp / "ptr"
        (base / "materials").mkdir(parents=True)
        case = {
            "case_id": "PTR-1",
            "note": "see materials/q1_response.json",
            "reference_set": [
                {"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                 "doi": "10.5555/ptr.001", "authors": ["Doe, Jane"], "indexed_in": ["EuropePMC"]},
                {"ref_id": "R2", "title": "Glacier dust and microfibres", "year": 2021,
                 "authors": ["Ibarra, Luis"], "indexed_in": ["EuropePMC"]},
            ],
            "queries": [
                {"query_id": "Q1", "source": "EuropePMC", "query": "microplastic*", "fields": ["title", "abstract"],
                 "response": "materials/q1_response.json"},
                {"query_id": "Q2", "source": "EuropePMC", "query": "glacier* AND dust", "fields": ["title"],
                 "hits_file": "materials/q2_hits.json"},
                {"query_id": "Q3", "source": "EuropePMC", "query": "macroplastic*", "fields": ["title"],
                 "response": "materials/missing.json"},
            ],
        }
        resp1 = {"resultList": {"result": [
            {"id": "P1", "title": "Microplastic in synthetic ice", "doi": "10.5555/ptr.001",
             "pubYear": "2020", "authorString": "Doe J."}]}}
        hits2 = [{"title": "Glacier dust and microfibres", "pubYear": "2021", "authorString": "Ibarra L."}]
        (base / "materials" / "q1_response.json").write_text(json.dumps(resp1, ensure_ascii=False), encoding="utf-8")
        (base / "materials" / "q2_hits.json").write_text(json.dumps(hits2, ensure_ascii=False), encoding="utf-8")
        case_path = base / "case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8", newline="\n")
        proc = self.cli("inspect", str(case_path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["input_scan_scanned"], 2)
        self.assertEqual(info["query_list_path"], "$.queries")
        out = self.tmp / "ptr-out"
        proc = self.cli("run", str(case_path), str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        scanned = report["input_scan"]["scanned"]
        self.assertEqual([s["name"] for s in scanned], ["materials/q1_response.json", "materials/q2_hits.json"])
        self.assertTrue(all(s["in_place"] is True and s["explicit"] is True and s["role"] == "hits" for s in scanned))
        self.assertEqual([s["attached_as"] for s in scanned], ["response", "hits_file"])
        skipped = report["input_scan"]["skipped"]
        self.assertTrue(any(s["name"] == "materials/missing.json" and s["reason"] == "explicit_material_not_found"
                            and s.get("pointer") == "response" for s in skipped))
        cov = report["coverage"]
        self.assertEqual((cov["eligible"], cov["matched"], cov["coverage"]), (2, 2, 1.0))
        qstats = {q["query_id"]: q for q in report["query_stats"]}
        self.assertEqual((qstats["Q1"]["status"], qstats["Q1"]["hits_total"]), ("ok", 1))
        self.assertEqual((qstats["Q2"]["status"], qstats["Q2"]["hits_total"]), ("ok", 1))
        self.assertEqual(qstats["Q3"]["hits_total"], 0)
        self.assertTrue(any("hits is not a list" in w for w in report["diagnostics"]["warnings"]))
        self.assertNotIn("see materials/q1_response.json", json.dumps(scanned, ensure_ascii=False))
        proc = self.cli("verify", str(case_path), str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_37_query_selection_shadow_and_state_hits_merge(self):
        data = {
            "case_id": "SHADOW-1",
            "reference_set": [ref("R1", "Microplastic in synthetic ice", year=2020, doi="10.5555/sh.001",
                                  authors=["Doe, Jane"])],
            "iterations": [
                {"iteration_id": "I1", "label": "initial", "newly_matched": ["R1"], "coverage": 1.0},
                {"iteration_id": "I2", "label": "supplement", "newly_matched": [], "coverage": 1.0},
            ],
            "queries": [query("Q1", "microplastic*", [hit("Microplastic in synthetic ice", doi="10.5555/sh.001", year=2020)],
                              source="Crossref", fields=["title", "abstract"])],
        }
        info = core.inspect_case(data)
        self.assertEqual(info["query_list_path"], "$.queries")
        self.assertEqual(info["query_count"], 1)
        report = run_core(data)
        self.assertEqual(len(report["iterations"]), 1)
        self.assertEqual(report["iterations"][0]["iteration_id"], "I1")
        self.assertEqual(report["coverage"]["matched"], 1)
        self.assertEqual(report["coverage"]["coverage"], 1.0)
        self.assertTrue(core.verify_report(data, report)["ok"])

        merged_case = {
            "case_id": "MERGE-1",
            "reference_set": [ref("R1", "Microplastic in synthetic ice", year=2020, doi="10.5555/mg.001",
                                  authors=["Doe, Jane"])],
            "queries": [
                {"query_id": "Q1", "source": "Crossref", "query": "microplastic*", "fields": ["title", "abstract"]},
                {"query_id": "Q2", "source": "Crossref", "query": "glacier*", "fields": ["title"], "hits": []},
            ],
            "import_states": [
                {"state_id": "s1", "queries": [
                    {"query_id": "Q1", "source": "Crossref", "query": "microplastic*",
                     "hits": [hit("Microplastic in synthetic ice", doi="10.5555/mg.001", year=2020)]}]},
                {"state_id": "s2", "queries": [
                    {"query_id": "Q2", "source": "Crossref", "query": "glacier*",
                     "hits": [hit("Unrelated glacier survey", year=2019)]}]},
            ],
        }
        info2 = core.inspect_case(merged_case)
        self.assertEqual(info2["query_list_path"], "$.queries")
        self.assertEqual(info2["state_hits_merged"], 1)
        report2 = run_core(merged_case)
        self.assertEqual(report2["coverage"]["matched"], 1)
        self.assertEqual(report2["coverage"]["coverage"], 1.0)
        self.assertEqual(len(report2["iterations"]), 1)
        qstats = {q["query_id"]: q for q in report2["query_stats"]}
        self.assertEqual((qstats["Q1"]["status"], qstats["Q1"]["hits_total"]), ("ok", 1))
        self.assertEqual((qstats["Q2"]["status"], qstats["Q2"]["hits_total"]), ("ok", 0))
        self.assertEqual(report2["diagnostics"]["warnings"], [])
        self.assertEqual(report2["diagnostics"]["errors"], [])
        self.assertNotIn("hits", merged_case["queries"][0])
        self.assertEqual(merged_case["queries"][1]["hits"], [])
        self.assertTrue(core.verify_report(merged_case, report2)["ok"])


    def test_38_source_error_timeout_and_stop_rules(self):
        data = {
            "case_id": "SRCERR-1",
            "reference_set": [
                {"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                 "indexed_in": ["EuropePMC"], "abstract": "microplastic ice"},
                {"ref_id": "R2", "title": "Glacier dust records", "year": 2021, "indexed_in": ["EuropePMC"]},
            ],
            "queries": [
                query("Q1", "microplastic*", [], source="EuropePMC", fields=["title", "abstract"]),
                {"query_id": "Q2", "source": "Crossref", "query": "glacier* AND dust", "fields": ["title"],
                 "phase": "supplement", "error": "request timed out"},
                {"query_id": "Q3", "source": "EuropePMC", "query": "microplastic*", "fields": ["title", "abstract"],
                 "phase": "supplement", "response": {"status": "timeout", "http_status": 504, "records": []}},
            ],
        }
        info = core.inspect_case(data)
        self.assertEqual([e["query_id"] for e in info["source_errors"]], ["Q2", "Q3"])
        report = run_core(data)
        errs = report["diagnostics"]["errors"]
        self.assertEqual([(e["type"], e["query_id"]) for e in errs], [("source_error", "Q2"), ("source_error", "Q3")])
        self.assertEqual(errs[0]["error"], "request timed out")
        self.assertEqual(errs[1]["error"], "timeout")
        qstats = {q["query_id"]: q for q in report["query_stats"]}
        self.assertEqual(qstats["Q1"]["status"], "ok")
        self.assertEqual((qstats["Q2"]["status"], qstats["Q2"].get("source_error")), ("source_error", "request timed out"))
        self.assertEqual(qstats["Q3"]["status"], "source_error")
        self.assertEqual(report["diagnostics"]["warnings"], [])
        iters = report["iterations"]
        self.assertEqual([(it["iteration_id"], it["phase"], it["queries_ok"], it["idle"]) for it in iters],
                         [("I1", "initial", 1, False), ("I2", "supplement", 0, False)])
        stop = report["supplement"]["recommended_stop"]
        self.assertEqual(stop["decision"], "continue")
        self.assertEqual(stop["iteration_id"], "I2")
        self.assertIn("来源报错", stop["reason"])
        self.assertIn("不能判定为空转", stop["reason"])
        misses = miss_map(report)
        self.assertEqual(misses["R1"]["category"], "retrieval_gap")
        self.assertEqual(misses["R2"]["category"], "compound_or_unclear")
        result = core.build_result(data, report)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("来源报错" in r for r in result["status_reasons"]))
        err_unc = [u for u in result["uncertainties"] if u.get("type") == "source_error"]
        self.assertEqual([u["query_id"] for u in err_unc], ["Q2", "Q3"])
        self.assertEqual(err_unc[0]["error"], "request timed out")
        self.assertEqual(err_unc[0]["source"], "crossref")
        self.assertTrue(core.verify_report(data, report)["ok"])
        self.assertTrue(core.verify_result(data, report, result)["ok"])

        # A round that still has one successfully executed idle query is judged normally.
        data2 = make_case(
            [ref("R1", "Microplastic in synthetic ice", year=2020, doi="10.5555/se.001", authors=["Doe, Jane"])],
            [
                query("Q1", "microplastic*", [], fields=["title"]),
                query("Q2", "microplastic*", [], fields=["title"], phase="supplement"),
                {"query_id": "Q3", "source": "EuropePMC", "query": "glacier*", "fields": ["title"],
                 "phase": "supplement", "ok": False},
            ],
            case_id="SRCERR-2",
        )
        report2 = run_core(data2)
        errs2 = report2["diagnostics"]["errors"]
        self.assertEqual([(e["type"], e["query_id"], e["error"]) for e in errs2], [("source_error", "Q3", "ok=False")])
        iters2 = report2["iterations"]
        self.assertEqual((iters2[1]["queries_ok"], iters2[1]["idle"]), (1, True))
        self.assertEqual(report2["supplement"]["recommended_stop"]["decision"], "stop")
        self.assertEqual(report2["supplement"]["recommended_stop"]["iteration_id"], "I2")

    def test_39_nested_metadata_aliases_and_import_scope_status(self):
        data = {
            "case_id": "NEST-META-1",
            "reference_set": [
                {"ref_id": "R1", "metadata": {
                    "title": "Microplastic in synthetic ice", "doi": "10.5555/nm.001",
                    "author": [{"family": "Doe", "given": "Jane"}],
                    "issued": {"date-parts": [[2020]]}}},
                {"ref_id": "R2", "metadata": {
                    "dc:title": "Glacier dust records", "prism:doi": "10.5555/nm.002",
                    "pubdate": "2021", "authorList": [{"family": "Ibarra"}]}},
                {"ref_id": "R3", "metadata": {"title": "Retracted fibre note"}, "retained": False},
            ],
            "queries": [
                {"query_id": "Q1",
                 "request": {"database": "EuropePMC", "query_string": "microplastic*", "fields": ["title", "abstract"]},
                 "response": {"records": [{"metadata": {
                     "title": "Microplastic in synthetic ice", "prism:doi": "10.5555/nm.001",
                     "pubdate": "2020", "authorList": [{"family": "Doe"}]}}]}},
                {"query_id": "Q2", "source": "PubMed", "query": "glacier* AND dust", "fields": ["title"],
                 "hits": [{"uid": "31415926", "article-title": "Glacier dust records",
                           "pubdate": "2021", "prism:doi": "10.5555/nm.002"}]},
            ],
        }
        self.assertEqual(core.parse_authors({"author": [{"family": "Voss"}, {"family": "Keller"}]}), ["voss", "keller"])
        info = core.inspect_case(data)
        self.assertEqual(info["query_list_path"], "$.queries")
        report = run_core(data)
        cov = report["coverage"]
        self.assertEqual((cov["eligible"], cov["matched"], cov["matched_identifier"]), (2, 2, 2))
        self.assertEqual(cov["coverage"], 1.0)
        excluded = report["reference_summary"]["excluded"]
        self.assertEqual([(e["ref_id"], e["reason"], e.get("derived_from_flag")) for e in excluded],
                         [("R3", "no_fulltext", "retained")])
        rows = {r["ref_id"]: r for r in report["references"]}
        self.assertEqual((rows["R1"]["title"], rows["R1"]["year"]), ("Microplastic in synthetic ice", 2020))
        self.assertEqual((rows["R2"]["title"], rows["R2"]["doi"], rows["R2"]["year"]),
                         ("Glacier dust records", "10.5555/nm.002", 2021))
        qstats = {q["query_id"]: q for q in report["query_stats"]}
        self.assertEqual((qstats["Q1"]["source"], qstats["Q1"]["hits_total"]), ("europepmc", 1))
        self.assertEqual((qstats["Q2"]["source"], qstats["Q2"]["hits_total"]), ("pubmed", 1))
        self.assertTrue(core.verify_report(data, report)["ok"])

        # Pure import-state case: result status is at least partial with an explicit scope reason.
        imp_data = {
            "case_id": "SCOPE-1",
            "reference_set": [ref("R1", "Microplastic in synthetic ice", year=2020, doi="10.5555/sc.001",
                                  authors=["Doe, Jane"])],
            "import_states": [
                {"state_id": "s1", "queries": [query("IQ1", "microplastic*", [
                    hit("Microplastic in synthetic ice", doi="10.5555/sc.001", year=2020)])]},
            ],
        }
        imp_report = run_core(imp_data)
        self.assertEqual(imp_report["coverage"]["coverage"], 1.0)
        imp_result = core.build_result(imp_data, imp_report)
        self.assertEqual(imp_result["status"], "partial")
        self.assertTrue(any("organizer_local_incremental" in r for r in imp_result["status_reasons"]))
        self.assertTrue(any(u.get("type") == "organizer_local_import_scope" for u in imp_result["uncertainties"]))
        self.assertTrue(core.verify_result(imp_data, imp_report, imp_result)["ok"])


    def test_40_publisher_aliases_concepts_flat_state_hits_and_mixed_iterations(self):
        data = {
            "case_id": "EXT-1",
            "reference_set": [
                {"ref_id": "R1", "metadata": {
                    "dc:title": "Microplastic in synthetic ice",
                    "prism:doi": "10.5555/ext.001",
                    "dc:creator": [{"ce:surname": "Doe"}, {"ce:indexed-name": "Ibarra L"}],
                    "prism:coverDate": "2020-05-01"}},
                {"ref_id": "R2", "title": "Glacier dust and microfibres", "year": 2021,
                 "authors": ["Ibarra, Luis"]},
            ],
            "queries": [
                {"query_id": "Q1", "source": "EuropePMC", "query": "microplastic*",
                 "fields": ["title", "abstract"], "hits": [
                     {"dc:title": "Microplastic in synthetic ice", "prism:doi": "10.5555/ext.001",
                      "prism:coverDate": "2020-05-01", "dc:creator": [{"ce:surname": "Doe"}]}]},
                {"query_id": "Q2", "source": "Crossref", "query": "glacier* AND dust", "fields": ["title"]},
            ],
            "import_states": {
                "s1": {"stage": "initial", "imported": [
                    {"query_id": "Q2", "records": [
                        {"title": "Glacier dust and microfibres", "year": 2021,
                         "authorString": "Ibarra L."}]}]},
            },
            "concepts": [
                {"concept": "microplastic", "synonyms": ["microplastic*", "synthetic particles"]},
                {"concept": "glacier dust", "variants": ["glacier*"]},
            ],
        }
        nh = core.normalize_hit({"dc:title": "Microplastic in synthetic ice", "prism:doi": "10.5555/ext.001",
                                 "prism:coverDate": "2020-05-01",
                                 "dc:creator": [{"ce:surname": "Doe"}, {"ce:indexed-name": "Ibarra L"}]},
                                [], "T")
        self.assertEqual((nh["year"], nh["authors"]), (2020, ["doe", "ibarra"]))
        case = core.normalize_case(json.loads(json.dumps(data)))
        self.assertEqual([item["terms"] for item in case["concepts"]],
                         [["microplastic", "synthetic particles"], ["glacier"]])
        self.assertEqual(case["state_hits_merged"], 1)
        report = run_core(data)
        self.assertEqual((report["coverage"]["eligible"], report["coverage"]["matched"],
                          report["coverage"]["coverage"]), (2, 2, 1.0))
        self.assertEqual(report["diagnostics"]["warnings"], [])
        qstats = {q["query_id"]: q for q in report["query_stats"]}
        self.assertEqual((qstats["Q2"]["status"], qstats["Q2"]["hits_total"]), ("ok", 1))
        self.assertTrue(core.verify_report(data, report)["ok"])

        mixed = {
            "case_id": "MIX-1",
            "reference_set": [{"ref_id": "R1", "title": "Microplastic in synthetic ice", "year": 2020,
                               "doi": "10.5555/mix.001", "authors": ["Doe, Jane"]}],
            "iterations": [
                {"iteration_id": "I1", "label": "summary-only", "coverage": 0.0},
                {"iteration_id": "I2", "queries": [
                    {"query_id": "Q1", "source": "EuropePMC", "query": "microplastic*",
                     "fields": ["title"], "hits": [
                         {"title": "Microplastic in synthetic ice", "doi": "10.5555/mix.001", "year": 2020}]}]},
            ],
        }
        mreport = run_core(mixed)
        self.assertEqual(len(mreport["iterations"]), 1)
        self.assertEqual(mreport["iterations"][0]["iteration_id"], "I2")
        self.assertEqual(mreport["coverage"]["coverage"], 1.0)
        self.assertTrue(any("no queries list; skipped" in w for w in mreport["diagnostics"]["warnings"]))
        info = core.inspect_case(json.loads(json.dumps(mixed)))
        self.assertEqual(info["query_layout"], "iterations")
        self.assertEqual(info["query_count"], 1)
        self.assertTrue(core.verify_report(mixed, mreport)["ok"])

    def test_41_pointer_alias_contract_properties_and_quality_scope(self):
        base = self.tmp / "compat"
        (base / "materials").mkdir(parents=True)
        (base / "materials" / "q1_results.json").write_text(json.dumps([
            {"title": "Microplastic in synthetic ice", "doi": "10.5555/cp.001", "year": 2020}],
            ensure_ascii=False), encoding="utf-8")
        data = {
            "case_id": "COMPAT-1",
            "reference_set": [ref("R1", "Microplastic in synthetic ice", year=2020,
                                  doi="10.5555/cp.001", authors=["Doe, Jane"])],
            "queries": [{"query_id": "Q1", "source": "Elsevier", "query": "microplastic*",
                         "fields": ["title"], "results_file": "materials/q1_results.json"}],
            "query_workflow": [{"id": "QWF1", "ref_id": "R1", "status": "hit", "step": "run workflow"}],
            "reference_workflow": [{"id": "RWF1", "ref_id": "R1", "status": "hit", "step": "link refs"}],
            "workflow": {"steps": [{"step": "screen", "executed": False}],
                         "quality_review": [{"ref_id": "R1", "human_status": "hit"}]},
            "result_contract": {"properties": {
                "coverage": {"type": "number"}, "misses": {"type": "array"},
                "hit_list": {"type": "array"}}},
        }
        case_path = base / "case.json"
        case_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")
        proc = self.cli("inspect", str(case_path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(sorted(info["output_contract_fields"]), ["coverage", "hit_list", "misses"])
        self.assertEqual(info["query_list_path"], "$.queries")
        self.assertEqual(info["quality_review_rows"], 1)
        out = self.tmp / "compat-out"
        proc = self.cli("result", str(case_path), str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        brief = json.loads(proc.stdout)
        self.assertEqual(brief["missing_contract_fields"], [])
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        scanned = report["input_scan"]["scanned"]
        self.assertTrue(any(s["name"] == "materials/q1_results.json" and s["role"] == "hits"
                            and s["attached_as"] == "results_file" and s["in_place"] is True for s in scanned))
        self.assertEqual((report["coverage"]["matched"], report["coverage"]["coverage"]), (1, 1.0))
        qr = report["quality_review"]
        self.assertEqual(qr["sections"], ["workflow.quality_review"])
        self.assertEqual([(r["ref_id"], r["section"], r["auto_status"], r["verdict"])
                          for r in qr["adjudications"]],
                         [("R1", "workflow.quality_review", "hit", "agree")])
        self.assertEqual((qr["adjudication_count"], qr["agreed"], qr["unmatched_ids"]), (1, 1, []))
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["contract_fields_status"]["missing"], [])
        self.assertEqual(result["hit_list"], result["hits"])
        self.assertEqual(sorted(item["section"] for item in report["workflows"]["sections"]),
                         ["query_workflow", "reference_workflow", "workflow"])
        proc = self.cli("verify", str(case_path), str(out))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_42_budget_fallback_and_cli_unexpected_error(self):
        refs = [ref("R%03d" % i, "Microplastic synthetic site %03d " % i + "z" * 80,
                    year=2020, doi="10.5555/bb.%03d" % i, authors=["Doe, Jane"],
                    abstract="microplastic " + "y" * 400) for i in range(1, 201)]
        hits = [hit("Microplastic synthetic site %03d " % i + "z" * 80,
                    doi="10.5555/bb.%03d" % i, year=2020) for i in range(1, 41)]
        extra_hits = [hit("Unrelated synthetic candidate %03d " % i + "q" * 60, year=2019)
                      for i in range(1, 80)]
        queries = [query("Q01", "microplastic*", hits + extra_hits, fields=["title"])]
        for i in range(2, 61):
            queries.append({"query_id": "Q%02d" % i, "source": "EuropePMC",
                            "query": "microplastic* OR glacier*", "fields": ["title"],
                            "phase": "supplement", "hits": []})
        data = make_case(refs, queries, case_id="BIG-1")
        data["output_contract"] = {"properties": {
            "coverage": {"type": "object"}, "references": {"type": "array"},
            "hit_list": {"type": "array"}, "misses": {"type": "array"},
            "quality_review": {"type": "object"}}}
        report = run_core(data)
        result = core.build_result(data, report)
        budget = result["output_budget"]
        self.assertIs(budget["within_budget"], True)
        self.assertLessEqual(budget["final_chars"], core.RESULT_BUDGET_CHARS)
        self.assertEqual(budget["final_chars"], len(json.dumps(result, ensure_ascii=False)))
        self.assertTrue(budget["trims"])
        self.assertEqual(result["hit_list"], result["hits"])
        self.assertEqual(len(result["misses"]), len(report["misses"]))
        self.assertTrue(core.verify_result(data, report, result)["ok"])

        spec = importlib.util.spec_from_file_location("coverage_cli_fallback", str(CLI))
        cli_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli_mod)
        case_path = self.write_case(make_case(
            [ref("R1", "Microplastic in synthetic ice", year=2020, doi="10.5555/f.001")], []),
            "fallback.json")
        out_dir = self.tmp / "fallback-out"
        orig = cli_mod.COMMANDS["result"]

        def boom(args):
            raise RuntimeError("synthetic boom")

        cli_mod.COMMANDS["result"] = boom
        import contextlib
        import io
        buf = io.StringIO()
        try:
            with contextlib.redirect_stderr(buf):
                code = cli_mod.main(["result", case_path, str(out_dir)])
        finally:
            cli_mod.COMMANDS["result"] = orig
        self.assertEqual(code, 2)
        self.assertIn("unexpected RuntimeError", buf.getvalue())
        self.assertNotIn("Traceback", buf.getvalue())
        failed = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual((failed["status"], failed["error"]["type"]), ("failed", "RuntimeError"))
        self.assertEqual(failed["uncertainties"][0]["type"], "script_error")
        self.assertIs(failed["output_budget"]["within_budget"], True)


if __name__ == "__main__":
    unittest.main()
