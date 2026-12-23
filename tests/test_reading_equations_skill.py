"""Self-tests for the reading-equations skill (synthetic assets only)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills" / "reading-equations"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
DEMO = ASSETS / "demo-case"
ABSENT = ASSETS / "demo-absent"
CLI = SCRIPTS / "equations.py"

sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))

import eq_core  # noqa: E402
import eq_eval  # noqa: E402
import eq_flow  # noqa: E402
import eq_mathml  # noqa: E402
import eq_symbols  # noqa: E402
import eq_units  # noqa: E402
from eq_core import EqError, canon, load_json, write_json  # noqa: E402


def temp_dir():
    return tempfile.TemporaryDirectory(dir=os.environ.get("PUBLIC_TMP") or None)


def run_cli(*args, cwd=None):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(CLI)] + [str(a) for a in args],
                          capture_output=True, text=True, encoding="utf-8", cwd=cwd, env=env, timeout=120)


def save_formulas(folder, items, name="f.xml"):
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', "<formulas>"]
    for fid, inner in items:
        parts.append('<formula id="' + fid + '"><label>(' + fid + ')</label><math>' + inner + "</math></formula>")
    parts.append("</formulas>")
    p = Path(folder) / name
    p.write_text("\n".join(parts), encoding="utf-8")
    return p


def extract_inline(items):
    with temp_dir() as td:
        p = save_formulas(td, items)
        return eq_mathml.extract_formulas(p, "f.xml")


def demo_formulas():
    return eq_mathml.extract_formulas(DEMO / "artifacts" / "source-formulas.txt", "artifacts/source-formulas.txt")


def codes_of(eq):
    return [d["code"] for d in eq["diagnostics"]]


def demo_checks_doc():
    return load_json(DEMO / "checks.json")


def demo_symbols_doc():
    return load_json(DEMO / "symbols.json")


class ManifestTests(unittest.TestCase):
    def test_manifest_and_public_files(self):
        skill_md = (SKILL / "SKILL.md").read_text("utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        head = skill_md.split("---", 2)[1]
        self.assertIn("name: reading-equations", head)
        self.assertIn("description:", head)
        lic = (SKILL / "LICENSE.txt").read_text("utf-8")
        self.assertIn("MIT", lic)
        self.assertIn("Copyright (c) 2026 Ynotfound", lic)
        gh = (SKILL / "GITHUB_URL.txt").read_text("utf-8").splitlines()
        self.assertEqual(gh, ["https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-equations", "SKILL.md"])
        sub = (SKILL / "SUBMISSION.md").read_text("utf-8")
        for h in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(h, sub)
        self.assertIn("自造样例，不代表官方评分", sub)
        for name in ("references/rules.md", "references/mathml.md", "references/workflow.md",
                     "scripts/equations.py", "scripts/eq_core.py", "scripts/eq_mathml.py", "scripts/eq_units.py",
                     "scripts/eq_eval.py", "scripts/eq_symbols.py", "scripts/eq_flow.py",
                     "assets/demo-case/case.json", "assets/demo-absent/case.json",
                     "assets/demo-case/artifacts/source-formulas.txt",
                     "assets/demo-case/artifacts/publisher-source.txt",
                     "assets/symbols.template.json", "assets/checks.template.json", "agents/openai.yaml"):
            self.assertTrue((SKILL / name).is_file(), name)
        for case_dir in (DEMO, ABSENT):
            case = load_json(case_dir / "case.json")
            self.assertTrue(case["synthetic"])
            self.assertTrue(case["case_id"])

    def test_package_hygiene(self):
        banned_dirs = {"__pycache__", ".pytest_cache"}
        allowed_suffix = {"", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex",
                          ".py", ".sh", ".js", ".html", ".css", ".svg"}
        files = [p for p in SKILL.rglob("*") if p.is_file()]
        self.assertLessEqual(len(files), 50)
        self.assertGreaterEqual(len(files), 10)
        total = 0
        for p in files:
            rel = p.relative_to(SKILL).as_posix()
            self.assertFalse(set(p.relative_to(SKILL).parts) & banned_dirs, rel)
            self.assertIn(p.suffix.lower(), allowed_suffix, rel)
            self.assertFalse(p.is_symlink(), rel)
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, rel)
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), rel)
            data.decode("utf-8")
            total += len(data)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        self.assertTrue((SKILL / "SUBMISSION.md").is_file())


class ExtractionTests(unittest.TestCase):
    def test_demo_formulas(self):
        doc = demo_formulas()
        self.assertEqual(doc["tool"], "reading-equations")
        self.assertEqual(doc["source"]["file"], "artifacts/source-formulas.txt")
        self.assertEqual(len(doc["source"]["sha256"]), 64)
        self.assertEqual(doc["count"], 4)
        eqs = {e["source_id"]: e for e in doc["equations"]}
        self.assertEqual([e["source_id"] for e in doc["equations"]], ["eq-0001", "eq-0002", "eq-0003", "eq-0004"])
        self.assertEqual([e["label"] for e in doc["equations"]], ["(1)", "(2)", "(3)", "(4)"])
        for e in doc["equations"]:
            self.assertTrue(e["eval_ready"], e["source_id"])
            self.assertEqual(e["diagnostics"], [])
            self.assertEqual(len(e["digest"]), 64)
        e1, e2, e3, e4 = (eqs[k] for k in ("eq-0001", "eq-0002", "eq-0003", "eq-0004"))
        self.assertEqual(e1["linear"], "v_rms = sqrt(((3 k_B T)/(m)))")
        self.assertEqual(e1["naive"], "v_rms = sqrt 3 k_B T / m")
        self.assertEqual(e2["linear"], "D = ((k_B T)/(6 π η r))")
        self.assertEqual(e2["naive"], "D = k_B T / 6 π η r")
        self.assertEqual(e3["linear"], "λ = ((k_B T)/(sqrt(2) π d^(2) p))")
        self.assertEqual(e3["naive"], "λ = k_B T / sqrt 2 π d ^ 2 p")
        self.assertEqual(e4["linear"], "F = m a")
        self.assertEqual(e4["naive"], "F = m a")
        for tok in ("sqrt", "frac", "k_{B}", "v_{"):
            self.assertIn(tok, e1["latex"])
        for tok in ("D =", "k_{B}", "frac", "pi", "eta"):
            self.assertIn(tok, e2["latex"])
        for tok in ("lambda", "sqrt{2}", "d^{2}", "pi"):
            self.assertIn(tok, e3["latex"])
        self.assertEqual(e4["latex"], "F = m a")
        self.assertEqual(e1["symbols"], ["T", "k_B", "m", "v_rms"])
        self.assertEqual(e2["symbols"], ["D", "T", "k_B", "r", "η", "π"])
        self.assertEqual(e3["symbols"], ["T", "d", "k_B", "p", "λ", "π"])
        self.assertEqual(e4["symbols"], ["F", "a", "m"])
        self.assertEqual(sorted(doc["symbols"]), ["D", "F", "T", "a", "d", "k_B", "m", "p", "r", "v_rms", "η", "λ", "π"])
        self.assertEqual(doc["symbols"]["k_B"]["occurrences"], 3)
        self.assertEqual(doc["symbols"]["k_B"]["equations"], ["eq-0001", "eq-0002", "eq-0003"])
        self.assertEqual(doc["symbols"]["m"]["occurrences"], 2)

    def test_nesting_precedence_and_symbols(self):
        doc = extract_inline([
            ("f-frac", "<mrow><mi>a</mi><mo>=</mo><mfrac><mrow><mi>b</mi><mo>+</mo><mi>c</mi></mrow><mn>2</mn></mfrac></mrow>"),
            ("f-subsup", "<mrow><msubsup><mi>x</mi><mi>i</mi><mn>2</mn></msubsup><mo>=</mo><mi>a</mi><mo>*</mo><mi>b</mi></mrow>"),
            ("f-root", "<mrow><mi>r</mi><mo>=</mo><mroot><mi>x</mi><mn>3</mn></mroot></mrow>"),
            ("f-fence", "<mrow><mi>y</mi><mo>=</mo><mfenced><mrow><mi>a</mi><mo>+</mo><mi>b</mi></mrow></mfenced></mrow>"),
        ])
        eqs = {e["source_id"]: e for e in doc["equations"]}
        for e in eqs.values():
            self.assertTrue(e["eval_ready"], e["source_id"])
        self.assertEqual(eqs["f-frac"]["linear"], "a = ((b + c)/(2))")
        self.assertEqual(eqs["f-frac"]["naive"], "a = b + c / 2")
        self.assertEqual(eqs["f-subsup"]["symbols"], ["a", "b", "x_i"])
        self.assertIn("x_i", eqs["f-subsup"]["linear"])
        self.assertIn("^", eqs["f-subsup"]["linear"])
        self.assertIn("x_{i}", eqs["f-subsup"]["latex"])
        self.assertEqual(eqs["f-root"]["symbols"], ["r", "x"])
        self.assertEqual(eqs["f-fence"]["linear"], "y = (a + b)")
        rep = eq_eval.run_checks(doc, {"checks": [
            {"source_id": "f-frac", "assignments": {"b": {"value": "1", "unit": "1"}, "c": {"value": "3", "unit": "1"}}, "expected": {"value": "2", "unit": "1"}},
            {"source_id": "f-subsup", "assignments": {"a": {"value": "2", "unit": "1"}, "b": {"value": "3", "unit": "1"}}, "expected": {"value": "6", "unit": "1"}},
            {"source_id": "f-root", "assignments": {"x": {"value": "27", "unit": "1"}}, "expected": {"value": "3", "unit": "1"}, "tolerance": {"rel": "1e-9"}},
            {"source_id": "f-fence", "assignments": {"a": {"value": "2", "unit": "1"}, "b": {"value": "5", "unit": "1"}}, "expected": {"value": "7", "unit": "1"}},
        ]})
        self.assertEqual([c["status"] for c in rep["checks"]], ["pass", "pass", "pass", "pass"])

    def test_structure_only_diagnostics(self):
        cases = [
            ("f-matrix", "<mrow><mi>A</mi><mo>=</mo><mtable><mtr><mtd><mn>1</mn></mtd><mtd><mn>0</mn></mtd></mtr></mtable></mrow>", "E_MATRIX"),
            ("f-accent", "<mover><mi>x</mi><mo>¯</mo></mover>", "E_ACCENT_NOT_EVALUABLE"),
            ("f-limit", "<munder><mo>∑</mo><mi>i</mi></munder>", "E_LIMIT_OPERATOR"),
            ("f-fenced", "<mfenced><mi>a</mi><mi>b</mi></mfenced>", "E_FENCED_MULTI"),
            ("f-text", "<mrow><mi>x</mi><mo>=</mo><mtext>speed</mtext></mrow>", "E_TEXT_IN_EXPRESSION"),
            ("f-multi", "<mrow><mi>a</mi><mo>=</mo><mi>b</mi><mo>=</mo><mi>c</mi></mrow>", "E_MULTI_RELATION"),
            ("f-op", "<mrow><mi>a</mi><mo>⊕</mo><mi>b</mi></mrow>", "E_UNSUPPORTED_OPERATOR"),
            ("f-malformed", "<mfrac><mi>a</mi></mfrac>", "E_MALFORMED"),
            ("f-nonsym", "<msub><mrow><mi>a</mi><mo>+</mo><mi>b</mi></mrow><mi>i</mi></msub>", "E_NON_SYMBOL_SUBSCRIPT"),
        ]
        doc = extract_inline([(fid, inner) for fid, inner, _ in cases])
        eqs = {e["source_id"]: e for e in doc["equations"]}
        for fid, _, code in cases:
            eq = eqs[fid]
            self.assertFalse(eq["eval_ready"], fid)
            self.assertIn(code, codes_of(eq), fid)
            self.assertIsInstance(eq["latex"], str)
            self.assertTrue(eq["latex"], fid)
        rep = eq_eval.run_checks(doc, {"checks": [{"source_id": "f-matrix", "assignments": {}, "expected": {"value": "1", "unit": "1"}}]})
        self.assertEqual(rep["checks"][0]["status"], "not_applicable")
        self.assertEqual(rep["checks"][0]["reason"], "formula_not_evaluable")

    def test_extract_errors_and_no_math(self):
        with temp_dir() as td:
            nomath = Path(td) / "plain.xml"
            nomath.write_text("<article><p>no formulas here</p></article>", encoding="utf-8")
            with self.assertRaises(EqError) as cm:
                eq_mathml.extract_formulas(nomath, "plain.xml")
            self.assertEqual(cm.exception.code, "E_NO_MATH")
            broken = Path(td) / "broken.xml"
            broken.write_text("<article><math><mi>x</mi></article>", encoding="utf-8")
            with self.assertRaises(EqError) as cm:
                eq_mathml.extract_formulas(broken, "broken.xml")
            self.assertEqual(cm.exception.code, "E_XML")
            with self.assertRaises(EqError) as cm:
                eq_mathml.extract_formulas(Path(td) / "missing.xml", "missing.xml")
            self.assertEqual(cm.exception.code, "E_NO_FILE")
            bad = Path(td) / "bad.json"
            bad.write_text('{"a": [1, 2,}', encoding="utf-8")
            with self.assertRaises(EqError) as cm:
                load_json(bad)
            self.assertEqual(cm.exception.code, "E_JSON")
            self.assertIn("line", str(cm.exception))


ADD_XML = "<mrow><mi>y</mi><mo>=</mo><mi>a</mi><mo>+</mo><mi>b</mi><mo>*</mo><msup><mi>c</mi><mn>2</mn></msup></mrow>"
DIV_XML = "<mrow><mi>p</mi><mo>=</mo><mfrac><mi>F</mi><mi>A</mi></mfrac></mrow>"
SQRT_XML = "<mrow><mi>L</mi><mo>=</mo><msqrt><msup><mi>x</mi><mn>2</mn></msup></msqrt></mrow>"
SQRT_ODD_XML = "<mrow><mi>L</mi><mo>=</mo><msqrt><mi>x</mi></msqrt></mrow>"
LT_XML = "<mrow><mi>a</mi><mo>&lt;</mo><mi>b</mi></mrow>"


def run_one(xml, assignments, expected=None, sid="f-1", tolerance=None, symbols=None):
    check = {"source_id": sid, "assignments": assignments}
    if expected is not None:
        check["expected"] = expected
    if tolerance is not None:
        check["tolerance"] = tolerance
    with temp_dir() as td:
        p = save_formulas(td, [(sid, xml)])
        formulas = eq_mathml.extract_formulas(p, "f.xml")
        rep = eq_eval.run_checks(formulas, {"checks": [check]}, symbols)
        return rep["checks"][0]


class UnitTests(unittest.TestCase):
    def test_unit_parsing_and_prefixes(self):
        parse = eq_units.parse_unit
        self.assertEqual(parse("mPa s").factor, Fraction(1, 1000))
        self.assertEqual(eq_units.describe_dims(parse("mPa s").dims), "m^-1 kg s^-1")
        self.assertEqual(parse("nm").factor, Fraction(1, 10 ** 9))
        self.assertEqual(parse("μm²/s").factor, Fraction(1, 10 ** 12))
        self.assertEqual(parse("kPa").factor, 1000)
        self.assertTrue(eq_units.same_dims(parse("J/K").dims, eq_units.d_mul(parse("J").dims, eq_units.d_pow(parse("K").dims, -1))))
        self.assertTrue(eq_units.same_dims(parse("u").dims, parse("kg").dims))
        self.assertEqual(float(parse("u").factor), 1.6605390666e-27)
        self.assertEqual(parse("mL").factor, parse("cm^3").factor)
        self.assertEqual(parse("mL").factor, Fraction(1, 10 ** 6))
        self.assertEqual(parse("N").dims, parse("kg m s^-2").dims)
        self.assertEqual(parse("J").dims, parse("N m").dims)
        self.assertEqual(parse("Pa").dims, parse("N/m^2").dims)
        self.assertEqual(parse("eV").dims, parse("J").dims)
        self.assertEqual(parse("bar").factor, 100000)
        self.assertEqual(parse("h").factor, 3600)
        self.assertEqual(eq_units.describe_dims(parse("1").dims), "1")
        self.assertEqual(parse("m/s").factor, 1)

    def test_unit_errors(self):
        for text, code in (("°C", "E_UNIT_OFFSET"), ("degF", "E_UNIT_OFFSET"), ("frob", "E_UNIT_UNKNOWN"), ("m^1.5", "E_UNIT_SYNTAX"), ("", "E_UNIT_EMPTY")):
            with self.assertRaises(eq_units.UnitError) as cm:
                eq_units.parse_unit(text)
            self.assertEqual(cm.exception.code, code, text)
        with self.assertRaises(eq_units.UnitError):
            eq_units.parse_unit("m/")
        with self.assertRaises(eq_units.UnitError):
            eq_units.parse_unit("(m")


class EvaluatorTests(unittest.TestCase):
    def test_precedence_units_and_uncertainty(self):
        r = run_one(ADD_XML, {"a": {"value": "1", "unit": "1"}, "b": {"value": "2", "unit": "1"}, "c": {"value": "3", "unit": "1"}}, {"value": "19", "unit": "1"})
        self.assertEqual((r["status"], r["computed"]["value"]), ("pass", "19"))
        r = run_one(DIV_XML, {"F": {"value": "10", "unit": "N"}, "A": {"value": "2", "unit": "m^2"}}, {"value": "5", "unit": "Pa"})
        self.assertEqual((r["status"], r["computed"]["value"]), ("pass", "5"))
        self.assertEqual(r["expected"]["si_value"], "5")
        r = run_one(SQRT_XML, {"x": {"value": "3", "unit": "m"}}, {"value": "3", "unit": "m"})
        self.assertEqual((r["status"], r["computed"]["value"]), ("pass", "3"))
        r = run_one(DIV_XML, {"F": {"value": "10", "unit": "N", "uncertainty": "0.2"}, "A": {"value": "2", "unit": "m^2", "uncertainty": "0.1"}}, None)
        self.assertEqual((r["status"], r["reason"]), ("computed", "no_expected_value"))
        self.assertAlmostEqual(float(r["computed"]["sigma"]), 0.2692582404, places=6)
        symbols = {"symbols": [
            {"symbol": "F", "definition": "force", "unit": "N", "range": "F real", "origin": "inferred"},
            {"symbol": "A", "definition": "area", "unit": "m^2", "range": "A > 0", "origin": "inferred"},
        ]}
        r = run_one(DIV_XML, {"F": {"value": "10"}, "A": {"value": "2"}}, {"value": "5", "unit": "Pa"}, symbols=symbols)
        self.assertEqual(r["status"], "pass")
        self.assertEqual(r["unit_sources"], {"A": "symbol_table", "F": "symbol_table"})
        r = run_one(DIV_XML, {"F": {"value": "10", "unit": "N"}, "A": {"value": "2", "unit": "m^2"}, "z": {"value": "1", "unit": "1"}}, None)
        self.assertIn("W_UNUSED_ASSIGNMENT", codes_of(r))
        r = run_one("<mrow><mi>a</mi><mo>+</mo><mi>b</mi><mo>=</mo><mi>c</mi></mrow>", {"a": {"value": "1", "unit": "1"}, "b": {"value": "2", "unit": "1"}, "c": {"value": "3", "unit": "1"}}, {"value": "3", "unit": "1"})
        self.assertEqual(r["status"], "pass")
        self.assertIn("W_LHS_NOT_SYMBOL", codes_of(r))

    def test_evaluation_errors(self):
        r = run_one(DIV_XML, {"F": {"value": "10", "unit": "N"}, "A": {"value": "0", "unit": "m^2"}}, {"value": "0", "unit": "Pa"})
        self.assertEqual((r["status"], r["reason"]), ("error", "E_DIV_ZERO"))
        r = run_one(ADD_XML, {"a": {"value": "1", "unit": "m"}, "b": {"value": "2", "unit": "1"}, "c": {"value": "3", "unit": "1"}}, {"value": "19", "unit": "1"})
        self.assertEqual((r["status"], r["reason"]), ("error", "E_UNIT_ADD_MISMATCH"))
        r = run_one(SQRT_ODD_XML, {"x": {"value": "4", "unit": "m"}}, None)
        self.assertEqual(r["status"], "error")
        self.assertIn(r["reason"], ("E_ARG_DIMENSION", "E_UNIT_FRACTIONAL_POWER"))
        r = run_one(ADD_XML, {"a": {"value": "1"}, "b": {"value": "2", "unit": "1"}, "c": {"value": "3", "unit": "1"}}, {"value": "19", "unit": "1"})
        self.assertEqual((r["status"], r["reason"]), ("error", "E_MISSING_UNIT"))
        r = run_one(ADD_XML, {"a": {"value": "1", "unit": "1", "uncertainty": "-1"}, "b": {"value": "2", "unit": "1"}, "c": {"value": "3", "unit": "1"}}, None)
        self.assertEqual((r["status"], r["reason"]), ("error", "E_NEGATIVE_UNCERTAINTY"))
        with temp_dir() as td:
            p = save_formulas(td, [("f-1", ADD_XML)])
            formulas = eq_mathml.extract_formulas(p, "f.xml")
            rep = eq_eval.run_checks(formulas, {"checks": [{"source_id": "nope", "assignments": {}}]})
            self.assertEqual((rep["checks"][0]["status"], rep["checks"][0]["reason"]), ("error", "E_UNKNOWN_SOURCE"))

    def test_failure_classification_and_probes(self):
        doc = demo_formulas()
        symbols = demo_symbols_doc()
        doc_checks = demo_checks_doc()
        rep = eq_eval.run_checks(doc, {"checks": doc_checks["checks"]}, symbols)
        self.assertEqual(rep["status"], "all_passed")
        self.assertEqual(rep["counts"], {"pass": 4})
        by_id = {c["id"]: c for c in rep["checks"]}
        self.assertIn("m^2", by_id["chk-diffusion-unit"]["computed"]["si_dims"])
        self.assertAlmostEqual(float(by_id["chk-diffusion-unit"]["computed"]["value_in_expected_unit"]), 219.7371, places=3)
        prep = eq_eval.run_checks(doc, {"checks": doc_checks["probes"]}, symbols)
        p = {c["id"]: c for c in prep["checks"]}
        self.assertEqual((p["chk-force-sign"]["status"], p["chk-force-sign"]["reason"]), ("fail", "sign_mismatch"))
        self.assertEqual((p["chk-force-unit-trap"]["status"], p["chk-force-unit-trap"]["reason"]), ("fail", "unit_mismatch"))
        self.assertIn("E_UNIT_MISMATCH", codes_of(p["chk-force-unit-trap"]))
        self.assertEqual((p["chk-force-missing"]["status"], p["chk-force-missing"]["reason"]), ("insufficient_evidence", "missing_symbol_values"))
        self.assertEqual(p["chk-force-missing"]["missing_symbols"], ["a"])
        self.assertNotIn("computed", p["chk-force-missing"])
        self.assertEqual(prep["status"], "partial")
        base = {"F": {"value": "10", "unit": "N"}, "A": {"value": "2", "unit": "m^2"}}
        r = run_one(DIV_XML, base, {"value": "5000", "unit": "Pa"})
        self.assertEqual((r["status"], r["reason"], r.get("magnitude_factor")), ("fail", "order_of_magnitude", "1e-3"))
        r = run_one(DIV_XML, base, {"value": "6", "unit": "Pa"})
        self.assertEqual((r["status"], r["reason"]), ("fail", "value_mismatch"))
        self.assertNotIn("magnitude_factor", r)
        r = run_one(DIV_XML, base, {"value": "-5", "unit": "Pa"})
        self.assertEqual((r["status"], r["reason"]), ("fail", "sign_mismatch"))
        r = run_one(DIV_XML, base, {"value": "5", "unit": "J"})
        self.assertEqual((r["status"], r["reason"]), ("fail", "unit_mismatch"))
        r = run_one(DIV_XML, base, {"value": "4.9999", "unit": "Pa"}, tolerance={"rel": "1e-3"})
        self.assertEqual((r["status"], r["reason"]), ("pass", "within_tolerance"))
        r = run_one(DIV_XML, base, {"value": "5.0000005", "unit": "Pa"})
        self.assertEqual(r["status"], "pass")
        r = run_one(DIV_XML, base, {"value": "5.001", "unit": "Pa"})
        self.assertEqual((r["status"], r["reason"]), ("fail", "value_mismatch"))
        r = run_one(LT_XML, {"a": {"value": "1", "unit": "1"}, "b": {"value": "2", "unit": "1"}}, {"value": "1", "unit": "1"})
        self.assertEqual((r["status"], r["reason"]), ("not_applicable", "relation_not_equality"))


class SymbolTests(unittest.TestCase):
    def test_demo_symbol_table_consistent(self):
        rep = eq_symbols.check_symbols(demo_formulas(), demo_symbols_doc())
        self.assertEqual(rep["status"], "consistent")
        self.assertEqual(rep["counts"], {"error": 0, "warning": 0, "info": 0})
        self.assertEqual((rep["table_count"], rep["used_count"]), (13, 13))
        self.assertEqual(rep["undefined_symbols"], [])
        self.assertEqual(rep["unused_symbols"], [])
        self.assertEqual(rep["constants_not_in_table"], [])
        self.assertEqual(rep["findings"], [])

    def test_incomplete_table_and_constant_handling(self):
        table = demo_symbols_doc()
        table["symbols"] = [s for s in table["symbols"] if s["symbol"] not in ("p", "π")]
        rep = eq_symbols.check_symbols(demo_formulas(), table)
        self.assertEqual(rep["undefined_symbols"], ["p"])
        self.assertEqual(rep["constants_not_in_table"], ["π"])
        self.assertEqual(rep["status"], "errors")
        undefined = [f for f in rep["findings"] if f["code"] == "E_UNDEFINED"]
        self.assertEqual(len(undefined), 1)
        self.assertEqual(undefined[0]["symbol"], "p")
        self.assertEqual(undefined[0]["equations"], ["eq-0003"])

    def test_symbol_findings(self):
        doc = extract_inline([("f-1", "<mrow><mi>y</mi><mo>=</mo><mi>a</mi><mo>+</mo><mi>b</mi><mo>+</mo><mi>π</mi></mrow>")])
        table = {"symbols": [
            {"symbol": "a", "definition": "first term", "unit": "m", "range": "a > 0", "origin": "stated"},
            {"symbol": "a", "definition": "first term changed", "unit": "s", "range": "a > 0", "origin": "inferred"},
            {"symbol": "b", "definition": "second term", "unit": "parsec-ish", "origin": "guessed"},
            {"symbol": "π", "definition": "pi", "unit": "1", "range": "const", "origin": "stated", "locator": {"source_id": "eq-9999"}},
            {"symbol": "zzz", "definition": "unused", "unit": "1", "range": "any", "origin": "inferred"},
        ]}
        rep = eq_symbols.check_symbols(doc, table)
        codes = {f["code"] for f in rep["findings"]}
        for code in ("E_CONFLICT_DEFINITION", "E_STATED_NO_LOCATOR", "E_BAD_UNIT", "E_ORIGIN_INVALID", "W_MISSING_RANGE", "W_CONSTANT_ORIGIN", "W_LOCATOR_SOURCE_UNKNOWN", "W_UNUSED", "W_NO_LOCATOR"):
            self.assertIn(code, codes)
        self.assertEqual(rep["status"], "errors")
        self.assertEqual(rep["unused_symbols"], ["zzz"])
        ranks = [{"error": 0, "warning": 1, "info": 2}[f["severity"]] for f in rep["findings"]]
        self.assertEqual(ranks, sorted(ranks))
        rep2 = eq_symbols.check_symbols(doc, {"symbols": [{"symbol": ""}, "bad"]})
        self.assertEqual(rep2["undefined_symbols"], ["a", "b", "y"])
        self.assertEqual(rep2["constants_not_in_table"], ["π"])
        self.assertEqual(sum(1 for f in rep2["findings"] if f["code"] == "E_BAD_ENTRY"), 2)

    def test_symbol_unit_crosscheck_on_checks(self):
        doc = demo_formulas()
        symbols = demo_symbols_doc()
        for s in symbols["symbols"]:
            if s["symbol"] == "D":
                s["unit"] = "1"
        rep = eq_eval.run_checks(doc, {"checks": [demo_checks_doc()["checks"][1]]}, symbols)
        rec = rep["checks"][0]
        self.assertEqual(rec["status"], "pass")
        self.assertIn("W_UNIT_INCONSISTENT_WITH_TABLE", codes_of(rec))


def demo_run(td, name="run1"):
    out = Path(td) / name
    res = eq_flow.run_demo(out)
    return out, res


class TriageTests(unittest.TestCase):
    def test_inspect_demo_ready(self):
        rep = eq_flow.inspect_input(DEMO)
        av = rep["availability"]
        self.assertTrue(av["formula_representation"])
        self.assertIn("artifacts/source-formulas.txt", av["formula_files"])
        self.assertGreaterEqual(av["recomputable_data_rows"], 4)
        self.assertEqual(av["pdf_files"], 0)
        self.assertEqual(rep["recommended_status"], "ready")
        self.assertEqual(len(rep["forbidden_actions"]), 3)
        self.assertEqual(rep["warnings"], [])
        self.assertEqual(rep["files"][0]["path"], "artifacts/input-values.csv")

    def test_inspect_absent_and_other_branches(self):
        rep = eq_flow.inspect_input(ABSENT)
        self.assertFalse(rep["availability"]["formula_representation"])
        self.assertEqual(rep["availability"]["recomputable_data_rows"], 2)
        self.assertEqual(rep["recommended_status"], "partial_formula_representation_missing")
        with temp_dir() as td:
            (Path(td) / "abstract.txt").write_text("fictional text without formulas or tables", encoding="utf-8")
            rep = eq_flow.inspect_input(td)
            self.assertEqual(rep["recommended_status"], "insufficient_evidence_for_formula_or_recompute")
            self.assertFalse(rep["availability"]["formula_representation"])
            xml = Path(td) / "f.xml"
            xml.write_text("<formulas><formula id='f-1'><math><mi>x</mi></math></formula></formulas>", encoding="utf-8")
            rep = eq_flow.inspect_input(td)
            self.assertEqual(rep["recommended_status"], "partial_numeric_data_missing")
            self.assertEqual(rep["availability"]["formula_nodes"], 1)
            (Path(td) / "paper.pdf").write_bytes(b"%PDF-1.4 synthetic placeholder")
            rep = eq_flow.inspect_input(td)
            self.assertEqual(rep["pdf_files"], ["paper.pdf"])
            rep = eq_flow.inspect_input(xml)
            self.assertEqual(rep["recommended_status"], "partial_numeric_data_missing")
            with self.assertRaises(EqError) as cm:
                eq_flow.inspect_input(Path(td) / "nope")
            self.assertEqual(cm.exception.code, "E_NO_INPUT")


class FlowTests(unittest.TestCase):
    def test_demo_assemble_contract(self):
        with temp_dir() as td:
            out, res = demo_run(td)
            self.assertEqual(res["status"], "success")
            self.assertTrue(res["verification_ok"])
            self.assertEqual(res["check_counts"], {"pass": 4})
            result = load_json(out / "work" / "result.json")
            self.assertEqual(result["case_id"], "synthetic-demo-001")
            self.assertEqual(result["status"], "success")
            cc = result["contract_check"]
            self.assertEqual(cc["required_fields"], ["summary", "equations", "symbols", "checks", "status", "sources"])
            self.assertEqual(cc["missing_fields"], [])
            self.assertEqual(cc["provided_fields"], cc["required_fields"])
            self.assertTrue(cc["case_id_found"])
            self.assertEqual(cc["contract_source"], "output_contract.required_fields")
            for name in cc["required_fields"]:
                self.assertIsNotNone(result[name])
            self.assertEqual(len(result["equations"]), 4)
            self.assertEqual(result["symbols"]["report"]["status"], "consistent")
            self.assertEqual(result["checks"]["status"], "all_passed")
            self.assertTrue(result["provenance"]["synthetic_example"])
            self.assertEqual(len(result["provenance"]["analysis_digest"]), 64)
            self.assertEqual(len(result["provenance"]["inputs_digest"]), 64)
            self.assertEqual(result["sources"], load_json(out / "work" / "inspection.json")["files"])
            kinds = [e["kind"] for e in result["evidence"]]
            self.assertEqual(kinds.count("formula"), 4)
            self.assertEqual(kinds.count("symbol_definition"), 13)
            self.assertEqual(kinds.count("numeric_check"), 4)
            self.assertIn("解析 4 条公式", result["summary"])
            self.assertEqual(result["uncertainty"], [])

    def test_contract_shapes_and_overrides(self):
        with temp_dir() as td:
            td = Path(td)
            work = td / "work"
            write_json(work / "inspection.json", eq_flow.inspect_input(ABSENT))
            case = {"case": {"case_id": "nested-9"}, "output_contract": {"fields": ["summary", "custom_field", "status"]}}
            (td / "case.json").write_text(json.dumps(case), encoding="utf-8")
            res = eq_flow.assemble(td / "case.json", work)
            self.assertEqual(res["case_id"], "nested-9")
            self.assertEqual(res["contract_check"]["case_id_source"], "case.case_id")
            self.assertEqual(res["contract_check"]["missing_fields"], ["custom_field"])
            self.assertIsNone(res["custom_field"])
            self.assertEqual(res["status"], "insufficient_evidence")
            self.assertTrue(res["status_reasons"])
            self.assertEqual(len(res["uncertainty"]), 1)
            self.assertEqual(res["contract_check"]["contract_source"], "output_contract.fields")
            self.assertEqual(res["task"], "")
            case2 = {"caseId": "alt-2", "outputContract": ["summary", "status", "uncertainty", "limitations"]}
            (td / "case2.json").write_text(json.dumps(case2), encoding="utf-8")
            res2 = eq_flow.assemble(td / "case2.json", work)
            self.assertEqual(res2["case_id"], "alt-2")
            self.assertEqual(res2["contract_check"]["missing_fields"], [])
            self.assertIn("no MathML formula representation", " ".join(res2["uncertainty"]))
            self.assertFalse(res2["provenance"]["synthetic_example"])
            self.assertEqual(res2["analysis"]["equations"], [])
            analysis = {"status": "partial", "status_reasons": ["manual review"], "summary": "自定义摘要",
                        "fields": {"custom_field": {"k": 1}}, "uncertainty": ["handoff: missing formula nodes"],
                        "limitations": ["only explicit claims checked"]}
            (td / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
            res3 = eq_flow.assemble(td / "case.json", work, td / "analysis.json")
            self.assertEqual(res3["status"], "partial")
            self.assertEqual(res3["status_reasons"], ["manual review"])
            self.assertEqual(res3["summary"], "自定义摘要")
            self.assertEqual(res3["custom_field"], {"k": 1})
            self.assertEqual(res3["uncertainty"], ["handoff: missing formula nodes"])
            self.assertEqual(res3["limitations"], ["only explicit claims checked"])
            self.assertEqual(res3["contract_check"]["missing_fields"], [])
            self.assertEqual(res3["evidence"], [])
            (td / "bad.json").write_text("[1, 2, 3]", encoding="utf-8")
            with self.assertRaises(EqError) as cm:
                eq_flow.assemble(td / "case.json", work, td / "bad.json")
            self.assertEqual(cm.exception.code, "E_BAD_ANALYSIS")


class VerifyTests(unittest.TestCase):
    def test_verify_ok_and_tamper_detection(self):
        with temp_dir() as td:
            out, res = demo_run(td)
            work = out / "work"
            inp = out / "input"
            self.assertTrue((work / "verification.json").is_file())
            rep = eq_flow.verify_work(work, inp)
            self.assertTrue(rep["ok"], rep["problems"])
            self.assertEqual(rep["problems"], [])
            self.assertEqual(len(rep["checked"]["result_analysis_digest"]), 64)
            result = load_json(work / "result.json")
            result["status"] = "partial"
            write_json(work / "result.json", result)
            rep = eq_flow.verify_work(work, inp)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("result.json" in p and ("differs" in p or "analysis_digest" in p) for p in rep["problems"]), rep["problems"])
            eq_flow.run_pipeline(inp, "artifacts/source-formulas.txt", DEMO / "symbols.json", DEMO / "checks.json", work)
            eq_flow.assemble(inp / "case.json", work)
            write_json(work / "result.json", eq_flow.assemble(inp / "case.json", work))
            rep = eq_flow.verify_work(work, inp)
            self.assertTrue(rep["ok"], rep["problems"])
            cr = load_json(work / "checks_report.json")
            cr["checks"][0]["status"] = "fail"
            write_json(work / "checks_report.json", cr)
            rep = eq_flow.verify_work(work, inp)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("checks_report.json" in p for p in rep["problems"]), rep["problems"])
            eq_flow.run_pipeline(inp, "artifacts/source-formulas.txt", DEMO / "symbols.json", DEMO / "checks.json", work)
            rep = eq_flow.verify_work(work, inp)
            self.assertTrue(rep["ok"], rep["problems"])
            f = load_json(work / "formulas.json")
            f["equations"][0]["latex"] = "v = 0"
            write_json(work / "formulas.json", f)
            rep = eq_flow.verify_work(work, inp)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("formulas.json" in p for p in rep["problems"]), rep["problems"])
            eq_flow.run_pipeline(inp, "artifacts/source-formulas.txt", DEMO / "symbols.json", DEMO / "checks.json", work)
            xml = inp / "artifacts" / "source-formulas.txt"
            xml.write_text(xml.read_text("utf-8").replace("eq-0004", "eq-0009"), encoding="utf-8")
            rep = eq_flow.verify_work(work, inp)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("inspection.json" in p for p in rep["problems"]), rep["problems"])
            self.assertTrue(any("sha256" in p for p in rep["problems"]), rep["problems"])

    def test_demo_determinism_and_existing_outdir(self):
        with temp_dir() as td:
            out1, res1 = demo_run(td, "a")
            out2, res2 = demo_run(td, "b")
            self.assertEqual(res1["status"], res2["status"])
            files1 = sorted(p.relative_to(out1 / "work").as_posix() for p in (out1 / "work").rglob("*") if p.is_file())
            files2 = sorted(p.relative_to(out2 / "work").as_posix() for p in (out2 / "work").rglob("*") if p.is_file())
            self.assertEqual(files1, files2)
            self.assertEqual(files1, ["checks.json", "checks_report.json", "formulas.json", "inspection.json",
                                      "result.json", "symbol_report.json", "symbols.json", "verification.json"])
            for name in files1:
                o1 = load_json(out1 / "work" / name)
                o2 = load_json(out2 / "work" / name)
                if name == "inspection.json":
                    self.assertEqual(o1["files"], o2["files"])
                    self.assertEqual(o1["availability"], o2["availability"])
                    self.assertEqual(o1["recommended_status"], o2["recommended_status"])
                    continue
                b1 = (out1 / "work" / name).read_bytes()
                b2 = (out2 / "work" / name).read_bytes()
                self.assertEqual(b1, b2, name)
                self.assertFalse(b1.startswith(b"\xef\xbb\xbf"), name)
                text = b1.decode("utf-8")
                self.assertEqual(text, json.dumps(json.loads(text), ensure_ascii=False, indent=2, sort_keys=True) + "\n", name)
            with self.assertRaises(EqError) as cm:
                eq_flow.run_demo(out1)
            self.assertEqual(cm.exception.code, "E_OUT_EXISTS")
            with temp_dir() as td3:
                out, _ = demo_run(td3, "c")
                res = load_json(out / "work" / "result.json")
                ver = load_json(out / "work" / "verification.json")
                self.assertTrue(ver["ok"])
                self.assertEqual(res["provenance"]["analysis_digest"], ver["checked"]["result_analysis_digest"])


class BenchTests(unittest.TestCase):
    def test_bench_naive_vs_structured(self):
        rep = eq_flow.bench()
        self.assertTrue(rep["synthetic"])
        self.assertIn("not official", rep["note"])
        s = rep["summary"]
        self.assertEqual(s["numeric"]["total"], 7)
        self.assertEqual(s["numeric"]["structured_matches_label"], 7)
        self.assertEqual(s["numeric"]["naive_matches_label"], 3)
        self.assertEqual(s["numeric"]["unit_sensitive"], {"total": 3, "structured_correct": 3, "naive_correct": 0})
        sym = s["symbols"]
        self.assertEqual(sym["table_symbols"], 13)
        self.assertEqual(sym["structured_inventory"]["precision"], 1.0)
        self.assertEqual(sym["structured_inventory"]["recall"], 1.0)
        self.assertEqual((sym["structured_inventory"]["tp"], sym["structured_inventory"]["fp"], sym["structured_inventory"]["fn"]), (13, 0, 0))
        self.assertEqual((sym["naive_inventory"]["tp"], sym["naive_inventory"]["fp"], sym["naive_inventory"]["fn"]), (10, 1, 3))
        self.assertEqual(sym["naive_inventory"]["precision"], 0.9091)
        self.assertEqual(sym["naive_inventory"]["recall"], 0.7692)
        self.assertEqual(sym["naive_inventory"]["false_positives"], ["sqrt"])
        self.assertEqual(sym["naive_inventory"]["missed"], ["η", "λ", "π"])
        self.assertEqual(sym["incomplete_table_detection"], {"truth": ["p"], "structured_flagged": ["p"], "naive_flagged": ["p", "sqrt"]})
        by_id = {n["id"]: n for n in rep["numeric_checks"]}
        self.assertEqual(len(by_id), 7)
        self.assertEqual(by_id["chk-force-unit-trap"]["structured"], "fail")
        self.assertEqual(by_id["chk-force-unit-trap"]["naive"], "pass")
        self.assertFalse(by_id["chk-force-unit-trap"]["naive_matches_label"])
        self.assertEqual(by_id["chk-force-missing"]["structured"], "insufficient_evidence")
        self.assertEqual(by_id["chk-force-missing"]["naive"], "insufficient_evidence")
        self.assertTrue(by_id["chk-force-missing"]["naive_matches_label"])
        for rec in rep["numeric_checks"]:
            self.assertEqual(rec["structured"] == rec["label"], True, rec["id"])


from decimal import Decimal  # noqa: E402


class CliTests(unittest.TestCase):
    def test_cli_end_to_end(self):
        with temp_dir() as td:
            td = Path(td)
            work = td / "w"
            r = run_cli("inspect", DEMO, "--work", work)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)["recommended_status"], "ready")
            self.assertTrue((work / "inspection.json").is_file())
            r = run_cli("extract", "artifacts/source-formulas.txt", "--work", work, "--input", DEMO)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out = json.loads(r.stdout)
            self.assertEqual(out["count"], 4)
            self.assertEqual(out["source"]["file"], "artifacts/source-formulas.txt")
            self.assertTrue((work / "formulas.json").is_file())
            r = run_cli("symbols", work / "formulas.json", "--table", DEMO / "symbols.json", "--work", work)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)["status"], "consistent")
            self.assertTrue((work / "symbol_report.json").is_file())
            r = run_cli("substitute", work / "formulas.json", "--checks", DEMO / "checks.json", "--symbols", DEMO / "symbols.json", "--work", work)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)["counts"], {"pass": 4})
            result_path = td / "out" / "result.json"
            r = run_cli("assemble", DEMO / "case.json", "--work", work, "--out", result_path)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)["status"], "success")
            r = run_cli("check-result", result_path, "--case", DEMO / "case.json")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(json.loads(r.stdout)["ok"])
            r = run_cli("verify", "--work", work, "--input", DEMO, "--result", result_path)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(json.loads(r.stdout)["ok"])
            self.assertTrue((work / "verification.json").is_file())
            r = run_cli("bench", "--out", td / "bench.json")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads((td / "bench.json").read_text("utf-8"))["summary"]["numeric"]["naive_matches_label"], 3)
            r = run_cli("demo", td / "demo1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(json.loads(r.stdout)["verification_ok"])
            r = run_cli("demo", td / "demo1")
            self.assertEqual(r.returncode, 2)
            self.assertEqual(json.loads(r.stdout)["error"], "E_OUT_EXISTS")
            r = run_cli("extract", "artifacts/missing.xml", "--work", work, "--input", DEMO)
            self.assertEqual(r.returncode, 2)
            self.assertEqual(json.loads(r.stdout)["error"], "E_NO_FILE")
            r = run_cli("inspect", td / "no-such-dir")
            self.assertEqual(r.returncode, 2)
            self.assertEqual(json.loads(r.stdout)["error"], "E_NO_INPUT")
            r = run_cli("symbols", work / "formulas.json", "--table", DEMO / "checks.json")
            self.assertEqual(r.returncode, 2)
            self.assertEqual(json.loads(r.stdout)["error"], "E_BAD_TABLE")
            bad = load_json(result_path)
            bad["status"] = "done"
            bad_path = td / "bad-result.json"
            write_json(bad_path, bad)
            r = run_cli("check-result", bad_path, "--case", DEMO / "case.json")
            self.assertEqual(r.returncode, 1)
            self.assertFalse(json.loads(r.stdout)["ok"])
            write_json(work / "checks_report.json", {"count": 0, "checks": []})
            r = run_cli("verify", "--work", work, "--input", DEMO, "--result", result_path)
            self.assertEqual(r.returncode, 1)
            self.assertFalse(json.loads(r.stdout)["ok"])

    def test_check_result_rules(self):
        with temp_dir() as td:
            td = Path(td)
            case = {"case_id": "c-1", "output_contract": ["summary", "status", "sources", "uncertainty"]}
            (td / "case.json").write_text(json.dumps(case), encoding="utf-8")
            good = {"case_id": "c-1", "status": "success", "summary": "ok", "sources": [], "uncertainty": [], "limitations": []}
            write_json(td / "r.json", good)
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(rep["ok"], rep)
            self.assertEqual(rep["problems"], [])
            r = dict(good)
            del r["case_id"]
            write_json(td / "r.json", r)
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertFalse(rep["ok"])
            self.assertTrue(any("case_id" in p for p in rep["problems"]))
            write_json(td / "r.json", dict(good, case_id="other"))
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(any("mismatch" in p for p in rep["problems"]))
            r = dict(good)
            del r["summary"]
            write_json(td / "r.json", r)
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(any("missing output_contract fields" in p and "summary" in p for p in rep["problems"]))
            write_json(td / "r.json", dict(good, status="done"))
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(any("status" in p for p in rep["problems"]))
            write_json(td / "r.json", dict(good, status="partial", status_reasons=[]))
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(any("status_reasons" in p for p in rep["problems"]))
            write_json(td / "r.json", dict(good, status="insufficient_evidence", status_reasons=["no data"], uncertainty=[], limitations=[]))
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(any("uncertainty or limitations" in p for p in rep["problems"]))
            write_json(td / "r.json", dict(good, summary=None))
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(rep["ok"])
            self.assertTrue(any("null" in w for w in rep["warnings"]))
            write_json(td / "r.json", dict(good, contract_check={"missing_fields": ["x"]}))
            rep = eq_flow.check_result(td / "r.json", td / "case.json")
            self.assertTrue(any("missing_fields" in w for w in rep["warnings"]))

    def test_naive_eval_scope_loss(self):
        doc = demo_formulas()
        eqs = {e["source_id"]: e for e in doc["equations"]}
        env = {"k_B": "1.380649e-23", "T": "300", "m": "4", "D": "1", "η": "0.001", "r": "1",
               "λ": "1", "d": "3.7e-10", "p": "101325", "F": "1", "a": "1"}
        _, v1 = eq_eval.evaluate_naive(eqs["eq-0001"]["naive"], env)
        self.assertLess(abs(float(v1)), 1e-20)
        _, v4 = eq_eval.evaluate_naive(eqs["eq-0004"]["naive"], {"m": "2", "a": "5"})
        self.assertEqual(v4, Decimal("10"))
        with self.assertRaises(EqError) as cm:
            eq_eval.evaluate_naive(eqs["eq-0004"]["naive"], {"m": "2"})
        self.assertEqual(cm.exception.code, "E_MISSING_SYMBOL")


if __name__ == "__main__":
    unittest.main()
