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

import eq_claims  # noqa: E402
import eq_core  # noqa: E402
import eq_derive  # noqa: E402
import eq_draft  # noqa: E402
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
            rec = eq_mathml.extract_formulas(broken, "broken.xml")
            self.assertEqual((rec["count"], rec["tolerant_parse"], rec["recovered_count"]), (1, True, 1))
            self.assertEqual(rec["equations"][0]["latex"], "x")
            self.assertIn("W_XML_RECOVERED", codes_of(rec["equations"][0]))
            with self.assertRaises(EqError) as cm:
                eq_mathml.extract_formulas(broken, "broken.xml", tolerant=False)
            self.assertEqual(cm.exception.code, "E_XML")
            unrecoverable = Path(td) / "no_math_broken.xml"
            unrecoverable.write_text("<article><p>broken <b>without formulas</article>", encoding="utf-8")
            with self.assertRaises(EqError) as cm:
                eq_mathml.extract_formulas(unrecoverable, "no_math_broken.xml")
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
        self.assertEqual((r["status"], r["reason"]), ("pass", "relation_holds"))
        self.assertEqual(r["relation"], "<")
        self.assertIn("W_EXPECTED_IGNORED", codes_of(r))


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
            self.assertEqual(files1, ["checks.json", "checks_report.json", "derivation.json", "derivation_report.json",
                                      "formulas.json", "inspection.json", "result.json", "symbol_report.json",
                                      "symbols.json", "verification.json"])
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


class MathMLFeatureTests(unittest.TestCase):
    def _one(self, xml):
        from xml.etree import ElementTree as ET
        return eq_mathml.build_formula(ET.fromstring(xml), [], 1)

    def test_invisible_operators_and_functions(self):
        r = self._one("<math><mrow><mi>y</mi><mo>=</mo><mi>sin</mi><mo>&#x2061;</mo><mo>(</mo><mi>x</mi><mo>)</mo></mrow></math>")
        self.assertTrue(r["eval_ready"])
        self.assertEqual(r["symbols"], ["x", "y"])
        self.assertEqual(r["linear"], "y = sin ( x )")
        self.assertIn("\\sin", r["latex"])
        out = run_one("<mrow><mi>y</mi><mo>=</mo><mi>sin</mi><mo>&#x2061;</mo><mo>(</mo><mi>x</mi><mo>)</mo></mrow>",
                      {"x": {"value": "0", "unit": "1"}}, {"value": "0", "unit": "1"})
        self.assertEqual((out["status"], out["reason"]), ("pass", "within_tolerance"))
        out = run_one("<mrow><mi>y</mi><mo>=</mo><mn>2</mn><mo>&#x2062;</mo><mi>x</mi></mrow>",
                      {"x": {"value": "3", "unit": "1"}}, {"value": "6", "unit": "1"})
        self.assertEqual((out["status"], out["reason"]), ("pass", "within_tolerance"))
        plus = self._one("<math><mrow><mi>a</mi><mo>&#x2064;</mo><mi>b</mi></mrow></math>")
        self.assertEqual(plus["latex"], "a + b")
        self.assertEqual(plus["symbols"], ["a", "b"])

    def test_mathvariant_and_wrapped_subscript(self):
        r = self._one('<math><mrow><mi mathvariant="bold">v</mi><mo>=</mo><mfrac><mrow><mi>d</mi><mi mathvariant="bold">x</mi></mrow><mrow><mi>d</mi><mi>t</mi></mrow></mfrac></mrow></math>')
        self.assertIn("\\mathbf{v}", r["latex"])
        self.assertIn("\\mathbf{x}", r["latex"])
        self.assertEqual(sorted(r["symbols"]), ["d", "t", "v", "x"])
        r = self._one('<math><mi mathvariant="double-struck">R</mi></math>')
        self.assertEqual(r["latex"], "\\mathbb{R}")
        r = self._one('<math><mi mathvariant="normal">d</mi></math>')
        self.assertEqual(r["latex"], "\\mathrm{d}")
        r = self._one("<math><msub><mrow><mi>k</mi></mrow><mrow><mi>B</mi></mrow></msub></math>")
        self.assertEqual(r["latex"], "k_{B}")
        self.assertEqual(r["linear"], "k_B")
        self.assertEqual(r["symbols"], ["k_B"])

    def test_tables_binomial_and_degree(self):
        r = self._one("<math><mtable><mtr><mtd><mi>x</mi></mtd></mtr></mtable></math>")
        self.assertEqual((r["latex"], r["linear"], r["eval_ready"]), ("x", "x", True))
        r = self._one("<math><mtable><mtr><mtd><mi>a</mi></mtd><mtd><mi>b</mi></mtd></mtr><mtr><mtd><mi>c</mi></mtd><mtd><mi>d</mi></mtd></mtr></mtable></math>")
        self.assertFalse(r["eval_ready"])
        self.assertIn("E_MATRIX", codes_of(r))
        r = self._one('<math><mfrac linethickness="0"><mi>n</mi><mi>k</mi></mfrac></math>')
        self.assertEqual(r["latex"], "\\binom{n}{k}")
        self.assertEqual(r["linear"], "binom(n, k)")
        self.assertFalse(r["eval_ready"])
        self.assertIn("E_BINOMIAL", codes_of(r))
        r = self._one('<math><mfrac linethickness="1"><mi>n</mi><mi>k</mi></mfrac></math>')
        self.assertEqual(r["latex"], "\\frac{n}{k}")
        self.assertTrue(r["eval_ready"])
        for ch in ("\u00b0", "&#x2218;"):
            r = self._one("<math><msup><mn>90</mn><mo>" + ch + "</mo></msup></math>")
            self.assertEqual(r["latex"], "{90}^{\\circ}")
            self.assertTrue(r["linear"].startswith("90^"))

    def test_depth_guard_and_size_limits(self):
        import time
        depth = 150
        deep = "<math>" + "<mrow>" * depth + "<mi>x</mi>" + "</mrow>" * depth + "</math>"
        r = self._one(deep)
        self.assertTrue(r["truncated"])
        self.assertGreater(r["depth"], eq_mathml.MAX_DEPTH)
        self.assertIn("E_TOO_DEEP", codes_of(r))
        self.assertFalse(r["eval_ready"])
        self.assertEqual((r["latex"], r["symbols"]), ("x", ["x"]))
        shallow = "<math>" + "<mrow>" * 5 + "<mi>x</mi>" + "</mrow>" * 5 + "</math>"
        r = self._one(shallow)
        self.assertFalse(r["truncated"])
        self.assertEqual((r["depth"], r["eval_ready"]), (7, True))
        r = self._one("<math></math>")
        self.assertIn("E_EMPTY", codes_of(r))
        self.assertFalse(r["eval_ready"])
        t0 = time.time()
        big = "<math><mrow>" + "<mo>+</mo>".join("<mi>a%d</mi>" % i for i in range(1, 200)) + "</mrow></math>"
        r = self._one(big)
        self.assertLess(time.time() - t0, 10)
        self.assertEqual(len(r["symbols"]), 199)
        self.assertTrue(r["eval_ready"])

    def test_tolerant_recovery_namespaces_and_inspect(self):
        with temp_dir() as td:
            td = Path(td)
            truncated = ('<?xml version="1.0"?><article><disp-formula id="eq-0007"><label>(7)</label>'
                         '<math xmlns="http://www.w3.org/1998/Math/MathML"><mrow><mi>E</mi><mo>=</mo><mi>m</mi>'
                         '<msup><mi>c</mi><mn>2</mn></msup></mrow></math></disp-formula>'
                         '<disp-formula id="eq-0008"><label>(8)</label><math><mi>a</mi><mo>=</mo>'
                         '<mfrac><mi>b</mi><mi>c')
            xml = td / "artifacts" / "truncated.xml"
            xml.parent.mkdir(parents=True)
            xml.write_text(truncated, encoding="utf-8")
            (td / "artifacts" / "values.csv").write_text("name,value\nx,1\n", encoding="utf-8")
            doc = eq_mathml.extract_formulas(xml, "artifacts/truncated.xml")
            self.assertTrue(doc["tolerant_parse"])
            self.assertEqual((doc["count"], doc["recovered_count"]), (2, 2))
            by_id = {e["source_id"]: e for e in doc["equations"]}
            self.assertEqual(sorted(by_id), ["eq-0007", "eq-0008"])
            self.assertEqual((by_id["eq-0007"]["label"], by_id["eq-0007"]["latex"]), ("(7)", "E = m c^{2}"))
            self.assertEqual((by_id["eq-0008"]["label"], by_id["eq-0008"]["latex"]), ("(8)", "a = \\frac{b}{c}"))
            for eq in doc["equations"]:
                self.assertIn("W_XML_RECOVERED", codes_of(eq))
            rep = eq_flow.inspect_input(td)
            av = rep["availability"]
            self.assertTrue(av["formula_representation"])
            self.assertEqual((av["tolerant_math_blocks"], av["formula_nodes"]), (2, 2))
            self.assertEqual(rep["recommended_status"], "ready")
            self.assertTrue(any("tolerant scan found 2" in w for w in rep["warnings"]))
            prefixed = td / "artifacts" / "prefixed.xml"
            prefixed.write_text('<article xmlns:mml="http://www.w3.org/1998/Math/MathML"><mml:math><mml:mi>q</mml:mi></mml:math></article>', encoding="utf-8")
            doc2 = eq_mathml.extract_formulas(prefixed, "artifacts/prefixed.xml")
            self.assertEqual(doc2["count"], 1)
            self.assertFalse(doc2["tolerant_parse"])
            self.assertEqual(doc2["equations"][0]["latex"], "q")
            pub = eq_mathml.extract_formulas(DEMO / "artifacts" / "publisher-source.txt", "artifacts/publisher-source.txt")
            self.assertGreaterEqual(pub["count"], 4)
            self.assertEqual([e["source_id"] for e in pub["equations"]][:4], ["eq-0001", "eq-0002", "eq-0003", "eq-0004"])


class RelationTests(unittest.TestCase):
    def _one(self, xml, check, symbols=None):
        with temp_dir() as td:
            p = save_formulas(td, [("rel-1", xml)])
            doc = eq_mathml.extract_formulas(p, "rel.xml")
            body = dict(check)
            body.setdefault("source_id", "rel-1")
            return eq_eval.run_checks(doc, {"checks": [body]}, symbols)["checks"][0]

    def test_order_and_approx_relations(self):
        lt = "<mrow><mi>x</mi><mo>&lt;</mo><mi>y</mi></mrow>"
        le = "<mrow><mi>x</mi><mo>&#x2264;</mo><mi>y</mi></mrow>"
        gt = "<mrow><mi>x</mi><mo>&gt;</mo><mi>y</mi></mrow>"
        ge = "<mrow><mi>x</mi><mo>&#x2265;</mo><mi>y</mi></mrow>"
        ne = "<mrow><mi>x</mi><mo>&#x2260;</mo><mi>y</mi></mrow>"
        ap = "<mrow><mi>x</mi><mo>&#x2248;</mo><mi>y</mi></mrow>"
        a1 = {"x": {"value": "1", "unit": "1"}, "y": {"value": "2", "unit": "1"}}
        r = self._one(lt, {"assignments": a1})
        self.assertEqual((r["status"], r["reason"], r["relation"]), ("pass", "relation_holds", "<"))
        self.assertEqual((r["computed"]["lhs_value"], r["computed"]["rhs_value"]), ("1", "2"))
        self.assertEqual(r["equation_label"], "(rel-1)")
        r = self._one(lt, {"assignments": {"x": {"value": "2", "unit": "1"}, "y": {"value": "2", "unit": "1"}}})
        self.assertEqual((r["status"], r["reason"]), ("fail", "boundary_equal"))
        self.assertIn("E_RELATION", codes_of(r))
        r = self._one(lt, {"assignments": {"x": {"value": "3", "unit": "1"}, "y": {"value": "2", "unit": "1"}}})
        self.assertEqual((r["status"], r["reason"]), ("fail", "relation_violated"))
        r = self._one(lt, {"assignments": {"x": {"value": "1", "unit": "m"}, "y": {"value": "2", "unit": "s"}}})
        self.assertEqual((r["status"], r["reason"]), ("fail", "unit_mismatch"))
        self.assertIn("E_UNIT_MISMATCH", codes_of(r))
        eq2 = {"x": {"value": "2", "unit": "1"}, "y": {"value": "2", "unit": "1"}}
        gt3 = {"x": {"value": "3", "unit": "1"}, "y": {"value": "2", "unit": "1"}}
        self.assertEqual(self._one(le, {"assignments": eq2})["status"], "pass")
        self.assertEqual(self._one(le, {"assignments": gt3})["status"], "fail")
        self.assertEqual(self._one(gt, {"assignments": gt3})["status"], "pass")
        self.assertEqual(self._one(ge, {"assignments": eq2})["status"], "pass")
        self.assertEqual(self._one(ap, {"assignments": a1})["status"], "fail")
        r = self._one(ap, {"assignments": {"x": {"value": "1.0000001", "unit": "1"}, "y": {"value": "1", "unit": "1"}}})
        self.assertEqual((r["status"], r["reason"]), ("pass", "relation_holds"))
        r = self._one(ne, {"assignments": a1})
        self.assertEqual((r["status"], r["reason"]), ("pass", "relation_holds"))
        r = self._one(ne, {"assignments": {"x": {"value": "1", "unit": "1"}, "y": {"value": "1.0000000001", "unit": "1"}}})
        self.assertEqual((r["status"], r["reason"]), ("fail", "values_equal_within_tolerance"))
        r = self._one("<mrow><mi>x</mi><mo>&#x221D;</mo><mi>y</mi></mrow>", {"assignments": a1})
        self.assertEqual((r["status"], r["reason"]), ("not_applicable", "relation_not_comparable"))

    def test_identity_mode_and_expected(self):
        comm = "<mrow><mi>x</mi><mo>+</mo><mi>y</mi><mo>=</mo><mi>y</mi><mo>+</mo><mi>x</mi></mrow>"
        a_m = {"x": {"value": "1", "unit": "m"}, "y": {"value": "2", "unit": "m"}}
        r = self._one(comm, {"mode": "identity", "assignments": a_m})
        self.assertEqual((r["status"], r["reason"], r["relation"]), ("pass", "both_sides_equal", "="))
        self.assertIn("lhs_value", r["computed"])
        self.assertNotIn("target_symbol", r)
        r = self._one(comm, {"assignments": a_m})
        self.assertIn("W_LHS_NOT_SYMBOL", codes_of(r))
        self.assertEqual((r["status"], r["computed"]["value"]), ("computed", "3"))
        bad = "<mrow><mi>x</mi><mo>+</mo><mn>1</mn><mo>=</mo><mi>x</mi></mrow>"
        r = self._one(bad, {"mode": "identity", "assignments": {"x": {"value": "1", "unit": "1"}}})
        self.assertEqual(r["status"], "fail")
        self.assertIn("E_RELATION", codes_of(r))
        self.assertEqual(r["ratio_computed_to_expected"], "2")
        mixed = "<mrow><mi>x</mi><mo>=</mo><mi>y</mi></mrow>"
        r = self._one(mixed, {"mode": "identity", "assignments": {"x": {"value": "1", "unit": "m"}, "y": {"value": "1", "unit": "s"}}})
        self.assertEqual((r["status"], r["reason"]), ("fail", "unit_mismatch"))
        self.assertIn("E_UNIT_MISMATCH", codes_of(r))
        r = self._one(mixed, {"mode": "identity", "assignments": {"x": {"value": "1", "unit": "m"}}})
        self.assertEqual((r["status"], r["reason"], r["missing_symbols"]), ("insufficient_evidence", "missing_symbol_values", ["y"]))
        r = self._one(comm, {"mode": "identity", "assignments": a_m, "expected": {"value": "1", "unit": "m"}})
        self.assertEqual(r["status"], "pass")
        self.assertIn("W_EXPECTED_IGNORED", codes_of(r))


class DerivationTests(unittest.TestCase):
    def _formulas(self):
        return extract_inline([
            ("eq-a", "<mrow><mi>a</mi><mo>=</mo><mi>b</mi><mo>+</mo><mn>1</mn></mrow>"),
            ("eq-b", "<mrow><mi>b</mi><mo>=</mo><mn>2</mn><mi>c</mi></mrow>"),
            ("eq-c", "<mrow><mi>z</mi><mo>=</mo><mi>a</mi><mo>*</mo><mi>b</mi></mrow>"),
        ])

    def test_dependency_graph_order_and_cycles(self):
        doc = self._formulas()
        g = eq_derive.build_dependency_graph(doc)
        nodes = {n["source_id"]: n for n in g["nodes"]}
        self.assertEqual(nodes["eq-c"]["defines"], "z")
        self.assertEqual(sorted(nodes["eq-c"]["uses"]), ["a", "b"])
        self.assertEqual([d["source_id"] for d in nodes["eq-c"]["depends_on"]], ["eq-a", "eq-b"])
        self.assertEqual([d["source_id"] for d in nodes["eq-a"]["depends_on"]], ["eq-b"])
        self.assertEqual(g["order"], ["eq-b", "eq-a", "eq-c"])
        self.assertEqual(g["edge_count"], 3)
        self.assertTrue(g["acyclic"])
        self.assertEqual(g["cycles"], [])
        self.assertEqual(g["defines_map"], {"a": "eq-a", "b": "eq-b", "z": "eq-c"})
        cyc = extract_inline([
            ("c1", "<mrow><mi>P</mi><mo>=</mo><mi>Q</mi><mo>+</mo><mn>1</mn></mrow>"),
            ("c2", "<mrow><mi>Q</mi><mo>=</mo><mi>P</mi><mo>+</mo><mn>1</mn></mrow>"),
        ])
        gc = eq_derive.build_dependency_graph(cyc)
        self.assertFalse(gc["acyclic"])
        self.assertEqual(gc["order"], [])
        self.assertEqual(len(gc["cycles"]), 1)
        self.assertEqual(gc["cycles"][0][0], gc["cycles"][0][-1])
        with self.assertRaises(EqError) as cm:
            eq_derive.build_dependency_graph({"equations": "nope"})
        self.assertEqual(cm.exception.code, "E_BAD_FORMULAS")

    def test_check_steps_validation(self):
        doc = self._formulas()
        syms = {"symbols": [{"symbol": k} for k in ("a", "b", "c", "z")]}
        good = {"steps": [
            {"id": "s1", "claim": "b is twice c.", "uses_formulas": ["eq-b"], "symbols": ["b", "c"],
             "justification": "read off equation (b)", "locator": "p. 1", "approximate": False},
            {"id": "s2", "claim": "z follows from a and b.", "uses_formulas": ["eq-a", "eq-b", "eq-c"],
             "symbols": ["z", "a", "b"], "justification": "substitute a and b into z", "locator": "p. 2"},
        ]}
        rep = eq_derive.check_steps(good, doc, syms)
        self.assertEqual((rep["status"], rep["count"], rep["counts"]), ("consistent", 2, {"error": 0, "warning": 0}))
        self.assertEqual(rep["steps"][0]["claim"], "b is twice c.")
        self.assertEqual(len(rep["digest"]), 64)
        bad = [
            {"id": "s1", "claim": "", "uses_formulas": ["eq-missing"], "approximate": True},
            {"id": "s1", "claim": "dup", "uses_formulas": ["eq-b"], "symbols": ["zzz", "c"],
             "justification": "j", "locator": "p"},
            {"id": "s3", "claim": "no formulas cited", "justification": "j", "locator": "p"},
            "not-an-object",
        ]
        rep = eq_derive.check_steps(bad, doc, syms)
        codes = [f["code"] for f in rep["findings"]]
        for code in ("E_MISSING_CLAIM", "E_UNKNOWN_FORMULA", "W_NO_FORMULA_LINK", "W_NO_JUSTIFICATION",
                     "W_NO_LOCATOR", "W_APPROX_NO_ASSUMPTION", "W_DUPLICATE_STEP", "W_STEP_SYMBOL_UNKNOWN",
                     "W_STEP_SYMBOL_UNUSED", "E_STEP_BAD"):
            self.assertIn(code, codes)
        self.assertEqual((rep["status"], rep["count"]), ("errors", 3))
        self.assertEqual(rep["counts"], {"error": 3, "warning": 7})
        self.assertTrue(all(f["step_id"] for f in rep["findings"]))
        with self.assertRaises(EqError) as cm:
            eq_derive.check_steps({"nope": []}, doc, syms)
        self.assertEqual(cm.exception.code, "E_BAD_STEPS")

    def test_run_derive_and_cli_derive(self):
        doc = self._formulas()
        rep = eq_derive.run_derive(doc)
        self.assertEqual((rep["status"], rep["counts"]["step_count"], rep["counts"]["edge_count"]), ("graph_only", 0, 3))
        self.assertEqual(rep["graph"]["order"], ["eq-b", "eq-a", "eq-c"])
        with temp_dir() as td:
            td = Path(td)
            fp = td / "formulas.json"
            write_json(fp, doc)
            steps = td / "steps.json"
            write_json(steps, {"steps": [
                {"id": "s1", "claim": "b equals 2c", "uses_formulas": ["eq-b"], "symbols": ["b", "c"],
                 "justification": "read off", "locator": "synthetic p.1"},
                {"id": "s2", "claim": "a equals b + 1", "uses_formulas": ["eq-a"], "symbols": ["a", "b"],
                 "justification": "read off", "locator": "synthetic p.2"},
            ]})
            work = td / "work"
            out_json = td / "report.json"
            proc = run_cli("derive", fp, "--steps", steps, "--work", work, "--out", out_json)
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertEqual((payload["status"], payload["counts"]["step_count"]), ("consistent", 2))
            self.assertEqual(payload["order"], ["eq-b", "eq-a", "eq-c"])
            self.assertTrue((work / "derivation.json").is_file())
            self.assertTrue((work / "derivation_report.json").is_file())
            self.assertTrue(out_json.is_file())
            stored = load_json(out_json)
            self.assertEqual(stored["steps"]["counts"], {"error": 0, "warning": 0})
            proc = run_cli("derive", fp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "graph_only")

    def test_derivation_in_assemble_and_verify_tamper(self):
        doc = self._formulas()
        with temp_dir() as td:
            td = Path(td)
            work = td / "work"
            write_json(work / "formulas.json", doc)
            case = {"case_id": "derive-1", "output_contract": ["derivation", "formula_dependencies", "steps", "summary", "status"]}
            cp = td / "case.json"
            write_json(cp, case)
            res = eq_flow.assemble(cp, work)
            self.assertEqual(res["case_id"], "derive-1")
            self.assertEqual(res["status"], "partial")
            self.assertEqual(res["derivation"]["graph"]["edge_count"], 3)
            self.assertEqual(len(res["formula_dependencies"]), 3)
            self.assertEqual(res["steps"], [])
            self.assertEqual(res["contract_check"]["missing_fields"], [])
            kinds = [e["kind"] for e in res["evidence"]]
            self.assertEqual(kinds.count("formula_dependency"), 3)
            self.assertEqual(kinds.count("derivation_step"), 0)
            write_json(work / "derivation.json", {"steps": [{"id": "s1", "claim": ""}]})
            res2 = eq_flow.assemble(cp, work)
            self.assertEqual(res2["status"], "partial")
            self.assertTrue(any("derivation step error" in r for r in res2["status_reasons"]))
            kinds = [e["kind"] for e in res2["evidence"]]
            self.assertEqual(kinds.count("derivation_step"), 1)
            self.assertTrue(any("derivation step s1" in u and "E_MISSING_CLAIM" in u for u in res2["uncertainty"]))
            self.assertEqual(res2["analysis"]["derivation"]["steps"]["counts"]["error"], 1)
            self.assertIn("derive", [c["step"] for c in res2["change_log"]])
        with temp_dir() as td:
            out, _ = demo_run(td)
            work = out / "work"
            inp = out / "input"
            rep = eq_flow.verify_work(work, inp)
            self.assertTrue(rep["ok"], rep["problems"])
            self.assertTrue(rep["checked"]["derivation_report"])
            dr = load_json(work / "derivation_report.json")
            self.assertEqual((dr["status"], dr["steps"]["count"]), ("consistent", 4))
            dr["steps"]["steps"][0]["claim"] = "tampered claim"
            write_json(work / "derivation_report.json", dr)
            rep = eq_flow.verify_work(work, inp)
            self.assertFalse(rep["ok"])
            self.assertTrue(any("derivation_report.json" in p for p in rep["problems"]), rep["problems"])
            eq_flow.run_pipeline(inp, "artifacts/source-formulas.txt", DEMO / "symbols.json", DEMO / "checks.json", work)
            write_json(work / "result.json", eq_flow.assemble(inp / "case.json", work))
            rep = eq_flow.verify_work(work, inp)
            self.assertTrue(rep["ok"], rep["problems"])


class ExtrasTests(unittest.TestCase):
    def test_new_units_and_syntax_errors(self):
        u = eq_units.parse_unit
        self.assertEqual((u("M").factor, u("M").dims), (u("mol/L").factor, u("mol/L").dims))
        self.assertEqual((u("mM").factor, u("mM").dims), (u("mol/m^3").factor, u("mol/m^3").dims))
        self.assertEqual(u("ppm").factor, Fraction(1, 10 ** 6))
        self.assertEqual(u("ppb").factor, Fraction(1, 10 ** 9))
        self.assertEqual((u("ppm").dims, u("ppb").dims), (eq_units.ZERO, eq_units.ZERO))
        self.assertEqual(u("amu").dims, u("kg").dims)
        self.assertEqual(u("mmHg").dims, u("Pa").dims)
        self.assertEqual(u("psi").dims, u("Pa").dims)
        self.assertAlmostEqual(float(u("psi").factor) / float(u("Pa").factor), 6894.757293168, places=6)
        for bad in ("m2", "m 2", "kg2"):
            with self.assertRaises(EqError) as cm:
                u(bad)
            self.assertEqual(cm.exception.code, "E_UNIT_SYNTAX")
        self.assertEqual(u("kg m/s^2").dims, u("N").dims)
        out = run_one("<mrow><mi>c</mi><mo>=</mo><mi>n</mi><mo>/</mo><mi>V</mi></mrow>",
                      {"n": {"value": "2", "unit": "mol"}, "V": {"value": "1", "unit": "L"}},
                      {"value": "2", "unit": "M"})
        self.assertEqual((out["status"], out["reason"]), ("pass", "within_tolerance"))

    def test_symbol_table_dict_and_whitespace(self):
        doc = extract_inline([("eq-1", "<mrow><mi>k</mi><mo>=</mo><mn>1</mn></mrow>"),
                              ("eq-2", "<mrow><mi>k B</mi><mo>=</mo><mn>2</mn></mrow>")])
        loc1 = {"source_id": "eq-1", "anchor": "synthetic note"}
        loc2 = {"source_id": "eq-2", "anchor": "synthetic note"}
        as_dict = {"symbols": {
            "k": {"definition": "constant k", "unit": "1", "range": "synthetic", "origin": "stated", "locator": loc1},
            "k B": {"definition": "constant k B", "unit": "1", "range": "synthetic", "origin": "stated", "locator": loc2},
        }}
        rep = eq_symbols.check_symbols(doc, as_dict)
        self.assertEqual((rep["status"], rep["counts"]), ("warnings", {"error": 0, "warning": 1, "info": 0}))
        self.assertEqual([f["code"] for f in rep["findings"]], ["W_SYMBOL_WHITESPACE"])
        self.assertEqual(rep["findings"][0]["symbol"], "k B")
        as_list = {"symbols": [dict(v, symbol=k) for k, v in as_dict["symbols"].items()]}
        rep2 = eq_symbols.check_symbols(doc, as_list)
        self.assertEqual((rep2["status"], rep2["counts"]), (rep["status"], rep["counts"]))
        self.assertEqual([f["code"] for f in rep2["findings"]], ["W_SYMBOL_WHITESPACE"])

    def test_contract_field_aliases(self):
        with temp_dir() as td:
            td = Path(td)
            work = td / "work"
            formulas = extract_inline([("eq-1", "<mrow><mi>y</mi><mo>=</mo><mi>x</mi></mrow>")])
            write_json(work / "formulas.json", formulas)
            syms = {"symbols": [
                {"symbol": "x", "definition": "input", "unit": "1", "range": "synthetic", "origin": "stated", "locator": {"source_id": "eq-1", "anchor": "synthetic"}},
                {"symbol": "y", "definition": "output", "unit": "1", "range": "synthetic", "origin": "stated", "locator": {"source_id": "eq-1", "anchor": "synthetic"}},
            ]}
            write_json(work / "symbols.json", syms)
            checks = {"checks": [{"id": "c1", "source_id": "eq-1", "assignments": {"x": {"value": "2", "unit": "1"}}, "expected": {"value": "2", "unit": "1"}}]}
            write_json(work / "checks.json", checks)
            write_json(work / "checks_report.json", eq_eval.run_checks(formulas, checks, syms))
            case = {"case_id": "alias-1", "output_contract": ["formulas", "variables", "numeric_checks", "steps"]}
            write_json(td / "case.json", case)
            res = eq_flow.assemble(td / "case.json", work)
            self.assertEqual(res["contract_check"]["missing_fields"], [])
            self.assertEqual(len(res["formulas"]), 1)
            self.assertEqual(res["variables"]["table"][0]["symbol"], "x")
            self.assertEqual(res["numeric_checks"]["status"], "all_passed")
            self.assertEqual(res["steps"], [])

    def test_check_result_missing_record_warnings(self):
        with temp_dir() as td:
            td = Path(td)
            write_json(td / "case.json", {"case_id": "warn-1", "output_contract": ["summary", "status"]})
            write_json(td / "res.json", {"case_id": "warn-1", "status": "success", "summary": "ok"})
            rep = eq_flow.check_result(td / "res.json", td / "case.json")
            self.assertTrue(rep["ok"], rep["problems"])
            joined = " ".join(rep["warnings"])
            for key in ("sources", "evidence", "uncertainty", "limitations", "status_reasons"):
                self.assertIn(f"top-level {key} is missing", joined)


class RobustXmlTests(unittest.TestCase):
    def test_doctype_named_entities(self):
        xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<!DOCTYPE article SYSTEM "article.dtd">\n'
               '<article><disp-formula id="f1"><label>(1)</label>'
               '<math xmlns="http://www.w3.org/1998/Math/MathML"><mrow><mi>&alpha;</mi><mo>=</mo>'
               '<mfrac><mi>x</mi><mn>2</mn></mfrac><mtext>&nbsp;m</mtext></mrow></math>'
               '</disp-formula></article>')
        with temp_dir() as td:
            p = Path(td) / "a.xml"
            p.write_text(xml, encoding="utf-8")
            doc = eq_mathml.extract_formulas(p, "a.xml")
        self.assertEqual(doc["count"], 1)
        self.assertEqual(doc["equations"][0]["source_id"], "f1")
        self.assertIn("\\frac{x}{2}", doc["equations"][0]["latex"])

    def test_wrapperless_formula_container(self):
        xml = ('<?xml version="1.0" encoding="UTF-8"?><formulas>'
               '<disp-formula id="f1"><label>(1)</label><mrow><mi>y</mi><mo>=</mo><mi>x</mi></mrow></disp-formula>'
               '</formulas>')
        with temp_dir() as td:
            p = Path(td) / "a.xml"
            p.write_text(xml, encoding="utf-8")
            doc = eq_mathml.extract_formulas(p, "a.xml")
        self.assertEqual(doc["count"], 1)
        eq = doc["equations"][0]
        self.assertEqual(eq["source_id"], "f1")
        self.assertEqual(eq["latex"], "y = x")
        self.assertIn("W_NO_MATH_WRAPPER", codes_of(eq))

    def test_source_id_attributes_and_dedupe(self):
        xml = ('<article><formula xml:id="s1"><math><mi>a</mi></math></formula>'
               '<formula id="s1"><math><mi>b</mi></math></formula>'
               '<formula source-id="s3"><math><mi>c</mi></math></formula></article>')
        with temp_dir() as td:
            p = Path(td) / "a.xml"
            p.write_text(xml, encoding="utf-8")
            doc = eq_mathml.extract_formulas(p, "a.xml")
        self.assertEqual(doc["count"], 3)
        ids = [e["source_id"] for e in doc["equations"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids[0], "s1")
        self.assertEqual(ids[2], "s3")
        all_codes = [c for e in doc["equations"] for c in codes_of(e)]
        self.assertIn("W_DUPLICATE_SOURCE_ID", all_codes)

    def test_mmultiscripts_is_structure_only(self):
        doc = extract_inline([("m1", '<mrow><mmultiscripts><mi>T</mi><mi>i</mi><mi>j</mi><mprescripts/>'
                                      '<mi>k</mi><mi>l</mi></mmultiscripts><mo>=</mo><mn>1</mn></mrow>')])
        eq = doc["equations"][0]
        self.assertFalse(eq["eval_ready"])
        self.assertIn("E_MULTISCRIPTS", codes_of(eq))


class AdvisoryTests(unittest.TestCase):
    def _adv_case(self, td):
        work = td / "work"
        formulas = extract_inline([("eq-1", '<mrow><mi>y</mi><mo>=</mo><mi>x</mi></mrow>')])
        write_json(work / "formulas.json", formulas)
        syms = {"symbols": [
            {"symbol": "x", "definition": "input", "unit": "1", "range": "synthetic", "origin": "stated",
             "locator": {"source_id": "eq-1", "anchor": "synthetic"}},
            {"symbol": "y", "definition": "output", "unit": "1", "range": "synthetic", "origin": "stated",
             "locator": {"source_id": "eq-1", "anchor": "synthetic"}},
        ]}
        write_json(work / "symbols.json", syms)
        checks = {"checks": [{"id": "c1", "source_id": "eq-1", "assignments": {"x": {"value": "2", "unit": "1"}},
                              "expected": {"value": "2", "unit": "1"}}]}
        write_json(work / "checks.json", checks)
        steps = {"steps": [{"id": "s1", "claim": "", "uses_formulas": ["eq-1"]}]}
        write_json(work / "derivation.json", steps)
        write_json(work / "symbol_report.json", eq_symbols.check_symbols(formulas, syms))
        write_json(work / "checks_report.json", eq_eval.run_checks(formulas, checks, syms))
        write_json(work / "derivation_report.json", eq_derive.run_derive(formulas, syms, steps))
        write_json(td / "case.json", {"case_id": "adv-1",
                                       "output_contract": ["summary", "equations", "symbols", "checks", "status", "sources"]})
        return work

    def test_derivation_step_errors_are_advisory(self):
        with temp_dir() as td:
            td = Path(td)
            work = self._adv_case(td)
            res = eq_flow.assemble(td / "case.json", work)
            self.assertEqual(res["status"], "success")
            self.assertTrue(any("derivation step error" in r for r in res["status_reasons"]))
            self.assertTrue(any("derivation step s1" in u for u in res["uncertainty"]))
            self.assertEqual(res["analysis"]["derivation"]["steps"]["counts"]["error"], 1)
            write_json(td / "result.json", res)
            rep = eq_flow.check_result(td / "result.json", td / "case.json")
            self.assertTrue(rep["ok"], rep["problems"])

    def test_derive_formula_alias_leniency(self):
        with temp_dir() as td:
            td = Path(td)
            work = self._adv_case(td)
            formulas = load_json(work / "formulas.json")
            steps = {"steps": [{"id": "s1", "claim": "alias by label", "uses_formulas": ["(eq-1)"], "locator": "section 2"},
                               {"id": "s2", "claim": "alias by case", "uses_formulas": ["EQ-1"], "locator": "section 3"}]}
            report = eq_derive.run_derive(formulas, load_json(work / "symbols.json"), steps)
            self.assertEqual(report["steps"]["counts"].get("error", 0), 0)
            self.assertEqual([st["uses_formulas"] for st in report["steps"]["steps"]], [["eq-1"], ["eq-1"]])
            self.assertNotIn("E_UNKNOWN_FORMULA", [f["code"] for f in report["steps"]["findings"]])


class CheckFieldTests(unittest.TestCase):
    def test_check_records_have_convenience_fields(self):
        report = eq_eval.run_checks(demo_formulas(), demo_checks_doc(), demo_symbols_doc())
        self.assertTrue(report["checks"])
        for rec in report["checks"]:
            self.assertEqual(rec["check_id"], rec["id"])
            self.assertIn(rec["passed"], (True, False, None))
            self.assertIsInstance(rec["detail"], str)
            self.assertIsInstance(rec["evidence"], dict)
            self.assertEqual(rec["evidence"].get("source_id"), rec.get("source_id"))
            if rec["status"] == "pass":
                self.assertIs(rec["passed"], True)
        bad = eq_eval.run_checks(demo_formulas(), {"checks": [{"id": "bad1", "source_id": "missing"}]},
                                 demo_symbols_doc())
        rec = bad["checks"][0]
        self.assertEqual(rec["status"], "error")
        self.assertIs(rec["passed"], False)
        self.assertIn("error", rec["detail"])


class RunAndContextsTests(unittest.TestCase):
    def _copy_case(self, src, dst):
        (dst / "artifacts").mkdir(parents=True, exist_ok=True)
        for item in (src / "artifacts").iterdir():
            if item.is_file():
                (dst / "artifacts" / item.name).write_bytes(item.read_bytes())
        (dst / "case.json").write_bytes((src / "case.json").read_bytes())

    def test_run_case_demo_and_absent_python(self):
        with temp_dir() as td:
            td = Path(td)
            inp = td / "input"
            self._copy_case(DEMO, inp)
            work = td / "work"
            out = td / "out" / "result.json"
            first = eq_flow.run_case(inp, work, out)
            self.assertEqual(first["result"]["status"], "partial")
            self.assertEqual(first["report"]["formula_source"], "artifacts/source-formulas.txt")
            self.assertEqual(first["result"]["contract_check"]["missing_fields"], ["checks"])
            self.assertIsNone(first["result"]["checks"])
            for name in ("symbols.json", "checks.json", "derivation.json"):
                (work / name).write_bytes((DEMO / name).read_bytes())
            second = eq_flow.run_case(inp, work, out)
            self.assertEqual(second["result"]["status"], "success")
            self.assertTrue(second["report"]["check_result"]["ok"], second["report"]["check_result"]["problems"])
            self.assertTrue(out.is_file())
            ctx = eq_flow.collect_symbol_contexts(load_json(work / "formulas.json"), inp, max_contexts=2)
            self.assertGreater(ctx["symbol_count"], 5)
            self.assertTrue(any(ctx["contexts"][s] for s in ("F", "k_B")))
            slim = eq_flow.collect_symbol_contexts(second["result"]["analysis"]["equations"], inp, max_contexts=1)
            self.assertGreater(slim["symbol_count"], 5)
            absent_in = td / "absent-in"
            self._copy_case(ABSENT, absent_in)
            absent = eq_flow.run_case(absent_in, td / "absent-work", td / "absent-out" / "result.json")
            self.assertEqual(absent["result"]["status"], "partial")
            self.assertEqual(absent["result"]["contract_check"]["missing_fields"], [])
            self.assertTrue(absent["result"]["status_reasons"])
            self.assertTrue(absent["result"]["uncertainty"])
            self.assertIsNone(absent["report"]["formula_source"])
            self.assertEqual(absent["report"]["claims_audited"]["total"], 7)
            self.assertTrue((td / "absent-work" / "claims_audit.json").is_file())
            self.assertEqual(absent["result"]["checks"]["status"], "not_applicable_no_formulas")

    def test_run_cli_and_fallback(self):
        with temp_dir() as td:
            td = Path(td)
            inp = td / "input"
            self._copy_case(ABSENT, inp)
            work = td / "work"
            out = td / "out" / "result.json"
            proc = run_cli("run", inp, "--work", work, "--out", out)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "partial")
            self.assertEqual(payload["claims_audited"]["total"], 7)
            self.assertTrue(payload["check_ok"])
            self.assertTrue(out.is_file())
            res = load_json(out)
            self.assertEqual(res["case_id"], "synthetic-absent-002")
            self.assertEqual(res["contract_check"]["missing_fields"], [])
            bad_in = td / "bad"
            bad_in.mkdir()
            (bad_in / "case.json").write_text("{broken", encoding="utf-8")
            bad_out = td / "badout" / "result.json"
            proc2 = run_cli("run", bad_in, "--work", td / "badwork", "--out", bad_out)
            self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
            payload2 = json.loads(proc2.stdout)
            self.assertTrue(payload2["recovered"])
            self.assertEqual(payload2["status"], "error")
            fb = load_json(bad_out)
            self.assertEqual(fb["status"], "error")
            self.assertIn("contract_check", fb)
            self.assertTrue(fb["status_reasons"])

    def test_contexts_cli(self):
        with temp_dir() as td:
            td = Path(td)
            inp = td / "input"
            self._copy_case(DEMO, inp)
            work = td / "work"
            proc = run_cli("contexts", inp, "--symbols", "F,k_B,zzz_missing", "--max", "2", "--work", work)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["symbol_count"], 3)
            self.assertEqual(payload["missing"], ["zzz_missing"])
            self.assertTrue(payload["contexts"]["k_B"])
            self.assertTrue((work / "contexts.json").is_file())
            proc2 = run_cli("contexts", inp)
            self.assertEqual(proc2.returncode, 2)
            self.assertEqual(json.loads(proc2.stdout)["error"], "E_NO_SYMBOLS")


class DraftAndAliasTests(unittest.TestCase):
    def _synthetic_input(self, td):
        inp = Path(td) / "input"
        (inp / "artifacts").mkdir(parents=True, exist_ok=True)
        xml = "\n".join([
            '<?xml version="1.0" encoding="UTF-8"?>',
            "<article>",
            "  <p>Synthetic force note.</p>",
            '  <disp-formula id="eq-0001"><label>(1)</label><math><mrow><mi>F</mi><mo>=</mo><mi>m</mi><mi>a</mi></mrow></math></disp-formula>',
            "</article>",
        ])
        (inp / "artifacts" / "source-formulas.txt").write_text(xml + "\n", encoding="utf-8")
        (inp / "artifacts" / "notes.txt").write_text(
            "The net force follows equation (1), where F is the net force applied to the body.\n"
            "Measured values: m = 2.0 kg, a = 3.0 m/s^2, F = 6.0 N.\n", encoding="utf-8")
        write_json(inp / "case.json", {
            "case_id": 7,
            "output_contract": {"fields": "summary, parsed_equations_latex, symbol_dictionary, "
                                          "substitution_results, change_records, status, sources"}})
        return inp

    def test_draft_symbols_origins_units_and_conflicts(self):
        with temp_dir() as td:
            td = Path(td)
            inp = td / "input"
            (inp / "artifacts").mkdir(parents=True)
            (inp / "artifacts" / "notes.txt").write_text(
                "Equation (1) models the net force, where F is the net force applied to the body.\n"
                "Measured values: m = 2.0 kg, a = 3.0 m/s^2, c = 1 m, c = 2 m, t = 4.0 s, F = 6.0 N.\n", encoding="utf-8")
            formulas = extract_inline([("eq-1", "<mrow><mi>F</mi><mo>=</mo><mi>m</mi><mi>a</mi><mo>+</mo><mi>c</mi><mo>+</mo><mi>t</mi><mo>+</mo><mi>z</mi></mrow>")])
            doc = eq_draft.draft_symbols(formulas, inp)
            self.assertTrue(doc["auto_draft"])
            table = {e["symbol"]: e for e in doc["symbols"]}
            self.assertEqual(table["F"]["origin"], "stated")
            self.assertIn("net force applied to the body", table["F"]["definition"])
            self.assertEqual(table["F"]["unit"], "N")
            self.assertEqual(table["F"]["locator"]["file"], "artifacts/notes.txt")
            self.assertTrue(table["F"]["locator"]["quote"].startswith("Equation (1)"))
            self.assertEqual(table["m"]["origin"], "inferred")
            self.assertIn("not explicitly defined", table["m"]["definition"])
            self.assertEqual(table["m"]["example_value"]["value"], "2.0")
            self.assertEqual(table["t"]["unit"], "s")
            self.assertEqual(table["z"]["origin"], "unspecified")
            self.assertIn("appears in", table["z"]["definition"])
            self.assertEqual(table["z"]["source_ids"], ["eq-1"])
            self.assertIn("conflicting", table["c"]["value_note"])
            self.assertEqual(doc["origin_counts"], {"stated": 1, "inferred": 4, "common_knowledge": 0, "unspecified": 1})
            rep = eq_symbols.check_symbols(formulas, doc)
            self.assertEqual(rep["counts"]["error"], 0)

    def test_draft_checks_from_text_and_csv(self):
        with temp_dir() as td:
            td = Path(td)
            inp = td / "input"
            (inp / "artifacts").mkdir(parents=True)
            formulas = extract_inline([
                ("eq-v", "<mrow><mi>v</mi><mo>=</mo><mfrac><mi>d</mi><mi>t</mi></mfrac></mrow>"),
                ("eq-u", "<mrow><mi>u</mi><mo>=</mo><mn>2</mn><mi>x</mi></mrow>"),
            ])
            (inp / "artifacts" / "values.csv").write_text(
                "symbol,value,unit,note\nd,12.0,m,measured distance\nt,4.0,s,measured time\n", encoding="utf-8")
            doc = eq_draft.draft_checks(formulas, None, inp)
            self.assertTrue(doc["auto_draft"])
            self.assertEqual([c["id"] for c in doc["checks"]], ["auto-eq-v"])
            check = doc["checks"][0]
            self.assertEqual(sorted(check["assignments"]), ["d", "t"])
            self.assertEqual(check["assignments"]["d"], {"value": "12.0", "unit": "m", "evidence": "artifacts/values.csv#row-2"})
            self.assertEqual(check["assignments"]["t"]["evidence"], "artifacts/values.csv#row-3")
            self.assertEqual(doc["skipped"][0]["source_id"], "eq-u")
            self.assertIn("x", doc["skipped"][0]["reason"])
            rep = eq_eval.run_checks(formulas, doc, None)
            self.assertEqual(rep["counts"].get("error", 0), 0)
            rec = rep["checks"][0]
            self.assertEqual(rec["status"], "computed")
            self.assertEqual(rec["computed"]["value"], "3")
            self.assertIsNone(rec["passed"])

    def test_draft_derivation_consistent_and_dependencies(self):
        with temp_dir() as td:
            p = save_formulas(td, [("eq-b", "<mrow><mi>b</mi><mo>=</mo><mn>2</mn><mi>a</mi></mrow>"),
                                   ("eq-c", "<mrow><mi>c</mi><mo>=</mo><mi>b</mi><mo>+</mo><mn>1</mn></mrow>")])
            formulas = eq_mathml.extract_formulas(p, "f.xml")
            doc = eq_draft.draft_derivation(formulas)
            self.assertTrue(doc["auto_draft"])
            self.assertEqual([s["id"] for s in doc["steps"]], ["f01", "f02", "d01"])
            dep = doc["steps"][2]
            self.assertEqual(dep["uses_formulas"], ["eq-b", "eq-c"])
            self.assertEqual(dep["symbols"], ["b"])
            self.assertIn("eq-c", dep["locator"])
            rep = eq_derive.run_derive(formulas, None, doc)
            self.assertEqual((rep["status"], rep["steps"]["counts"]), ("consistent", {"error": 0, "warning": 0}))


class DraftRunAndLocatorTests(unittest.TestCase):
    def _input(self, td):
        inp = Path(td) / "input"
        (inp / "artifacts").mkdir(parents=True, exist_ok=True)
        xml = "\n".join([
            '<?xml version="1.0" encoding="UTF-8"?>',
            "<article>",
            "  <p>Synthetic force note.</p>",
            '  <disp-formula id="eq-0001"><label>(1)</label><math><mrow><mi>F</mi><mo>=</mo><mi>m</mi><mi>a</mi></mrow></math></disp-formula>',
            "</article>",
        ])
        (inp / "artifacts" / "source-formulas.txt").write_text(xml + "\n", encoding="utf-8")
        (inp / "artifacts" / "notes.txt").write_text(
            "The net force follows equation (1), where F is the net force applied to the body.\n"
            "Measured values: m = 2.0 kg, a = 3.0 m/s^2, F = 6.0 N.\n", encoding="utf-8")
        write_json(inp / "case.json", {
            "case_id": 7,
            "output_contract": {"fields": "summary, parsed_equations_latex, symbol_dictionary, "
                                          "substitution_results, change_records, status, sources"}})
        return inp

    def test_run_case_auto_drafts_and_fuzzy_contract(self):
        with temp_dir() as td:
            td = Path(td)
            inp = self._input(td)
            work = td / "work"
            first = eq_flow.run_case(inp, work, work / "result.json")
            res = first["result"]
            self.assertEqual(first["report"]["auto_drafted"], ["symbols.json", "checks.json", "derivation.json"])
            self.assertEqual(res["status"], "success")
            self.assertEqual(res["contract_check"]["missing_fields"], [])
            self.assertIsInstance(res["case_id"], str)
            eqs = res["parsed_equations_latex"]
            self.assertEqual(len(eqs), 1)
            self.assertEqual(eqs, res["equations"])
            self.assertEqual(eqs[0]["line"], 4)
            self.assertEqual(eqs[0]["locator"], {"file": "artifacts/source-formulas.txt", "line": 4,
                                                 "source_id": "eq-0001", "label": "(1)"})
            self.assertEqual(res["evidence"][0]["line"], 4)
            table = {e["symbol"]: e for e in res["symbol_dictionary"]["table"]}
            self.assertEqual(table["F"]["origin"], "stated")
            self.assertEqual(res["symbols"], res["symbol_dictionary"])
            self.assertEqual(res["substitution_results"]["count"], 1)
            self.assertEqual(res["substitution_results"]["checks"][0]["status"], "computed")
            self.assertEqual(res["checks"]["count"], 1)
            self.assertTrue(any("auto-drafted" in c["detail"] for c in res["change_records"] if c["step"] == "symbols"))
            self.assertTrue(any("auto-drafted" in c["detail"] for c in res["change_log"] if c["step"] == "derive"))
            joined = " ".join(res["uncertainty"])
            for token in ("symbol table was auto-drafted", "numeric checks were auto-drafted",
                          "derivation steps were auto-drafted"):
                self.assertIn(token, joined)
            self.assertTrue(first["report"]["check_result"]["ok"], first["report"]["check_result"]["problems"])
            rep = eq_flow.verify_work(work, inp)
            self.assertTrue(rep["ok"], rep["problems"])
            second = eq_flow.run_case(inp, td / "work2", td / "work2" / "result.json")
            self.assertEqual(canon(second["result"]), canon(res))
            proc = run_cli("run", inp, "--work", td / "work3", "--out", td / "out3" / "result.json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["auto_drafted"], ["symbols.json", "checks.json", "derivation.json"])

    def test_contract_fuzzy_aliases_and_unknown_field(self):
        with temp_dir() as td:
            td = Path(td)
            inp = self._input(td)
            work = td / "work"
            eq_flow.run_case(inp, work, work / "result.json")
            case2 = {"case_id": "fuzzy-2",
                     "outputContract": "summary, equation_latex_table, variable_dictionary, "
                                       "substitution_results, change_log_entries, final_verdict, status"}
            write_json(td / "case2.json", case2)
            res = eq_flow.assemble(td / "case2.json", work)
            self.assertEqual(res["contract_check"]["contract_source"], "outputContract")
            self.assertEqual(res["contract_check"]["missing_fields"], ["final_verdict"])
            self.assertIsNone(res["final_verdict"])
            self.assertEqual(len(res["equation_latex_table"]), 1)
            self.assertIn("report", res["variable_dictionary"])
            self.assertEqual(res["substitution_results"]["count"], 1)
            self.assertTrue(any(c["step"] == "derive" for c in res["change_log_entries"]))
            case3 = {"case_id": "fuzzy-3", "result_schema": "summary, status"}
            write_json(td / "case3.json", case3)
            res3 = eq_flow.assemble(td / "case3.json", work)
            self.assertEqual(res3["contract_check"]["required_fields"], ["summary", "status"])
            self.assertEqual(res3["contract_check"]["contract_source"], "result_schema")
            self.assertEqual(res3["contract_check"]["missing_fields"], [])

    def test_extract_line_locators(self):
        with temp_dir() as td:
            td = Path(td)
            p = td / "a.xml"
            p.write_text("\n".join([
                '<?xml version="1.0" encoding="UTF-8"?>',
                "<formulas>",
                '<formula id="f1"><label>(1)</label><math><mi>a</mi></math></formula>',
                '<formula id="f1"><label>(2)</label><math><mi>b</mi></math></formula>',
                '<formula id="f2">',
                '  <label>(3)</label>',
                '  <math><mi>c</mi></math>',
                '</formula>',
                '</formulas>',
            ]) + "\n", encoding="utf-8")
            doc = eq_mathml.extract_formulas(p, "a.xml")
            lines = {e["source_id"]: e.get("line") for e in doc["equations"]}
            self.assertEqual(lines, {"f1": 3, "f1-2": 4, "f2": 5})
            single = td / "b.xml"
            single.write_text('<formulas><formula id="x1"><math><mi>a</mi></math></formula></formulas>', encoding="utf-8")
            doc2 = eq_mathml.extract_formulas(single, "b.xml")
            self.assertEqual(doc2["equations"][0]["line"], 1)


if __name__ == "__main__":
    unittest.main()


class ClaimsAndV6DraftTests(unittest.TestCase):
    def _claims_input(self, td, contract_fields=None):
        inp = Path(td) / "input"
        (inp / "artifacts").mkdir(parents=True, exist_ok=True)
        write_json(inp / "case.json", {
            "case_id": "claims-001",
            "title": "claims probe",
            "output_contract": {"fields": contract_fields or ["summary", "status", "sources",
                                                              "uncertainty", "limitations"]}})
        (inp / "artifacts" / "notes.txt").write_text(
            "Conversion reached 91 % at 350 K after 4 h.\n\n"
            "Conversion reached 88 % at 350 K after 4 h.\n", encoding="utf-8")
        (inp / "artifacts" / "table.csv").write_text(
            "metric,value,unit\nretention,80,%\n", encoding="utf-8")
        (inp / "artifacts" / "values.json").write_text(
            json.dumps({"measurements": {"efficiency": 0.42, "cycles": 10}}), encoding="utf-8")
        return inp

    def test_claims_audit_conflict_conditions_and_kinds(self):
        with temp_dir() as td:
            inp = self._claims_input(td)
            doc = eq_claims.audit_claims(inp)
            self.assertTrue(doc["auto_draft"])
            summary = doc["summary"]
            self.assertEqual((summary["metrics"], summary["conditions"], summary["table_values"],
                              summary["json_values"], summary["conflicts"]), (2, 4, 1, 2, 1))
            self.assertEqual(len(doc["conflicts"]), 1)
            conf = doc["conflicts"][0]
            self.assertEqual(conf["name"], "conversion")
            self.assertEqual(conf["values"], ["88", "91"])
            metric = [c for c in doc["claims"] if c["kind"] == "metric"][0]
            self.assertEqual(metric["name"], "Conversion")
            self.assertEqual(metric["unit"], "%")
            self.assertEqual(sorted(x["phrase"] for x in metric["conditions"]), ["after 4 h", "at 350 K"])
            self.assertEqual(metric["locator"], "artifacts/notes.txt#seg-1")
            self.assertEqual(metric["check"]["status"], "conflict")
            temps = [c for c in doc["claims"] if c["name"] == "temperature"]
            self.assertEqual(temps[0]["check"]["status"], "consistent_across_sources")
            self.assertEqual(temps[0]["unit"], "K")
            retention = [c for c in doc["claims"] if c["name"] == "retention"][0]
            self.assertEqual((retention["kind"], retention["value"], retention["locator"]),
                             ("table_value", "80", "artifacts/table.csv#row-2"))
            json_claims = [c for c in doc["claims"] if c["kind"] == "json_value"]
            self.assertEqual(sorted(c["name"] for c in json_claims),
                             ["measurements.cycles", "measurements.efficiency"])
            for item in doc["claims"]:
                self.assertNotIn(":", item["locator"])

    def test_run_case_claims_aliases_conflict_notes_and_evidence(self):
        with temp_dir() as td:
            td = Path(td)
            inp = self._claims_input(td, ["summary", "status", "sources", "uncertainty", "limitations",
                                          "claims", "metrics", "conditions", "claims_audit",
                                          "symbol_consistency_checks"])
            work = td / "work"
            out = td / "out" / "result.json"
            bundle = eq_flow.run_case(inp, work, out)
            res = bundle["result"]
            rep = bundle["report"]
            self.assertEqual(res["status"], "partial")
            self.assertEqual(res["contract_check"]["missing_fields"], [])
            self.assertTrue(any("explicit metric/condition claim(s)" in r for r in res["status_reasons"]))
            self.assertIn("显式指标/条件核对 9 项（冲突 1）", res["summary"])
            self.assertEqual(res["claims"], res["claims_audit"])
            self.assertEqual(res["symbol_consistency_checks"], res["checks"])
            self.assertEqual(res["checks"]["status"], "not_applicable_no_formulas")
            self.assertEqual(res["equations"], [])
            self.assertEqual(res["symbol_table"], [])
            self.assertEqual(sorted({m["kind"] for m in res["metrics"]}),
                             ["json_value", "metric", "table_value"])
            self.assertEqual(len(res["conditions"]), 4)
            self.assertEqual(rep["claims_audited"],
                             {"total": 9, "metrics": 2, "conditions": 4, "counts": 0, "table_values": 1,
                              "json_values": 2, "stated_numbers": 0, "consistent_across_sources": 4,
                              "conflicts": 1})
            self.assertEqual(rep["auto_drafted"], [])
            self.assertTrue((work / "claims_audit.json").is_file())
            ev_kinds = [e.get("kind") for e in res["evidence"]]
            self.assertIn("explicit_metric", ev_kinds)
            self.assertIn("claim_conflict", ev_kinds)
            self.assertTrue(any(e.get("check_status") == "conflict" for e in res["evidence"]))
            self.assertTrue(any("conflicting explicit values for conversion" in u for u in res["uncertainty"]))
            self.assertTrue(any("without recomputation" in x for x in res["limitations"]))
            self.assertTrue(any(s.get("step") == "claims" for s in res["change_log"]))
            self.assertTrue(rep["check_result"]["ok"], rep["check_result"]["problems"])

    def test_claims_verify_tamper_and_empty_claims(self):
        with temp_dir() as td:
            td = Path(td)
            inp = self._claims_input(td)
            work = td / "work"
            out = td / "out" / "result.json"
            eq_flow.run_case(inp, work, out)
            v = eq_flow.verify_work(work, inp, result_path=out)
            self.assertTrue(v["ok"], v["problems"])
            self.assertTrue(v["checked"]["claims_audit"])
            self.assertTrue(any("claims-only audit" in n for n in v["notes"]))
            doc = load_json(work / "claims_audit.json")
            doc["summary"]["total"] = 99
            write_json(work / "claims_audit.json", doc)
            v2 = eq_flow.verify_work(work, inp, result_path=out)
            self.assertFalse(v2["ok"])
            self.assertTrue(any("claims_audit.json differs from recomputed audit" in p for p in v2["problems"]))
            empty_in = td / "empty"
            (empty_in / "artifacts").mkdir(parents=True)
            write_json(empty_in / "case.json", {
                "case_id": "empty-1",
                "output_contract": {"fields": ["summary", "status", "sources", "uncertainty", "limitations"]}})
            (empty_in / "artifacts" / "notes.txt").write_text(
                "These notes describe the qualitative method without numeric results.\n", encoding="utf-8")
            ework = td / "ework"
            eout = td / "eout" / "result.json"
            ebundle = eq_flow.run_case(empty_in, ework, eout)
            eres = ebundle["result"]
            self.assertEqual(eres["status"], "insufficient_evidence")
            self.assertEqual(ebundle["report"]["claims_audited"]["total"], 0)
            self.assertFalse((ework / "claims_audit.json").is_file())
            self.assertIsNone(eres.get("claims_audit"))
            self.assertTrue(any("no MathML formulas" in r for r in eres["status_reasons"]))
            ev = eq_flow.verify_work(ework, empty_in, result_path=eout)
            self.assertFalse(ev["ok"])
            self.assertTrue(any("formulas.json missing" in p for p in ev["problems"]))

    def test_fuzzy_longest_match_nested_contract_and_metadata_case_id(self):
        names, source = eq_flow.contract_fields(
            {"output_contract": {"result": {"fields": ["summary", "status", "claims"]}}})
        self.assertEqual(names, ["summary", "status", "claims"])
        self.assertEqual(source, "output_contract.result.fields")
        names2, source2 = eq_flow.contract_fields({"output_contract": {"fields": ["a", "b"]}})
        self.assertEqual((names2, source2), (["a", "b"], "output_contract.fields"))
        self.assertEqual(eq_flow.case_id_of({"metadata": {"case_id": "meta-9"}}), ("meta-9", "metadata.case_id"))
        self.assertEqual(eq_flow.fuzzy_field_target("symbol_consistency_checks"), "checks")
        self.assertEqual(eq_flow.fuzzy_field_target("explicit_claims_table"), "claims_audit")
        self.assertEqual(eq_flow.fuzzy_field_target("experiment_metrics_table"), "metrics")
        self.assertEqual(eq_flow.fuzzy_field_target("condition_table"), "conditions")
        self.assertEqual(eq_flow.fuzzy_field_target("substitution_results"), "checks")

    def test_draft_plural_definitions_clause_units_ranges_and_assumptions(self):
        with temp_dir() as td:
            td = Path(td)
            inp = td / "input"
            (inp / "artifacts").mkdir(parents=True)
            xml = "\n".join([
                '<?xml version="1.0" encoding="UTF-8"?>',
                "<article>",
                "  <p>We assume the process is isothermal, neglecting viscous losses.</p>",
                '  <disp-formula id="eq-0001"><label>(1)</label><math><mrow><mi>F</mi><mo>=</mo><mi>m</mi><mi>a</mi></mrow></math></disp-formula>',
                "  <p>This approximation is valid for small displacements near the surface.</p>",
                "</article>",
            ])
            (inp / "artifacts" / "source-formulas.txt").write_text(xml + "\n", encoding="utf-8")
            (inp / "artifacts" / "notes.txt").write_text(
                "In this model the net force F is the product of mass and acceleration (N).\n"
                "where m and a are the mass and acceleration (kg).\n"
                "The mass m ranges from 1 to 10 kg.\n", encoding="utf-8")
            formulas = eq_mathml.extract_formulas(inp / "artifacts" / "source-formulas.txt",
                                                  "artifacts/source-formulas.txt")
            symbols_doc = eq_draft.draft_symbols(formulas, inp)
            table = {e["symbol"]: e for e in symbols_doc["symbols"]}
            self.assertEqual(table["F"]["unit"], "N")
            self.assertEqual(table["F"]["unit_origin"], "definition clause in the materials")
            self.assertEqual(table["m"]["definition"], "the mass and acceleration (kg)")
            self.assertEqual(table["a"]["definition"], "mass and acceleration (kg)")
            self.assertEqual(table["m"]["unit"], "kg")
            self.assertEqual(table["m"]["range"], "m in [1, 10] kg")
            self.assertEqual(table["m"]["range_locator"]["anchor"], "artifacts/notes.txt#seg-3")
            steps_doc = eq_draft.draft_derivation(formulas, symbols_doc, inp)
            self.assertTrue(steps_doc["auto_draft"])
            first = steps_doc["steps"][0]
            self.assertEqual(first["id"], "f01")
            approx = first.get("approximations") or []
            self.assertTrue(any("neglecting viscous losses" in x and "#near-eq-0001-before" in x for x in approx))
            self.assertTrue(any("valid for small displacements" in x and "#near-eq-0001-after" in x for x in approx))
            rep = eq_derive.run_derive(formulas, symbols_doc, steps_doc)
            self.assertEqual(rep["steps"]["counts"]["error"], 0)
